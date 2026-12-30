#!/usr/bin/env python3
"""Deterministic physics model and dual closed-loop controller for RWC Filament-0.

Pure Python 3.12 stdlib implementation grounded in proven open-source PET pulltrusion physics
(PETamentor2 / TheRecreator3D / PET-to-Filament benchmark lessons, clean-room implementation):
  1. 24V DC Thermal PID + Hard Fail-Closed Safety Interlock + Post-Nozzle Cooling Fan:
     - Enforces <= 48V DC supply voltage (zero mains AC heating).
     - Models a 24V 50W ceramic heater block + drilled 1.55 mm brass pulltrusion die operating
       at 245 C (PET soda-bottle window 240-255 C) or 185 C (PLA auger extrusion).
     - Controls a 24V post-nozzle cooling fan to freeze filament diameter before the gauge.
     - Immediately latches fail-closed E-STOP (`ESTOP_THERMAL_RUNAWAY`,
       `ESTOP_SENSOR_DISAGREE`, `ESTOP_OVERTEMP`) on thermistor fault, open circuit
       (`< 5.0 C`), dual-thermistor mismatch (`> 12.0 C`), thermal runaway timeout
       (`> 15.0 s`), or over-temperature (`> 265.0 C`), setting heater PWM = `0.0`
       permanently until explicit manual reset.
  2. Dynamic PET Bottle Ribbon-Width Calculator + 1.75 mm Closed-Loop Traction PI Controller:
     - Dynamic bottle-wall ribbon cutter formula: `w_mm = pi * (d_target / 2)^2 / t_wall`
       (e.g., `0.25 mm` bottle wall -> `~9.62 mm` PET strip).
     - Models drilled brass die-swell (`1.55 mm` orifice * `1.129` Barus die-swell ratio -> `1.75 mm`)
       combined with mass-conservation draw-down `d = (d_orifice * B_swell) * sqrt(k_w * v_ref / v_pull)`
       at high-torque slow traction (`~7 RPM` geared drive, `~4.765 mm/s`, ~45 min per 1.5L bottle).
     - Injects `+8%` and `-8%` PET ribbon-width step disturbances and verifies the PI traction-speed
       controller smoothly returns filament diameter inside `1.75 +/- 0.05 mm` (steady-state error `< 0.03 mm`).
  3. Exports `firmware_control_profile.json` ready for RP2040 / ESP32-S3 open firmware.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import secrets
import sys
from dataclasses import dataclass, field
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent

MAX_ALLOWED_VOLTAGE_V = 48.0

ESTOP_THERMAL_RUNAWAY = "ESTOP_THERMAL_RUNAWAY"
ESTOP_SENSOR_DISAGREE = "ESTOP_SENSOR_DISAGREE"
ESTOP_OVERTEMP = "ESTOP_OVERTEMP"


def _atomic_write_bytes(path: pathlib.Path, data: bytes) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{secrets.token_hex(4)}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(tmp), flags, 0o644)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def compute_pet_ribbon_width_mm(
    wall_thickness_mm: float,
    *,
    target_diameter_mm: float = 1.75,
) -> float:
    """Compute required PET bottle spiral ribbon width from measured bottle wall thickness.

    Conserves cross-sectional area between flat ribbon (`w * t_wall`) and round filament
    (`pi * (d_target / 2)^2`): `w_mm = pi * (d_target / 2)^2 / t_wall`.
    For a typical 0.25 mm soda bottle wall and 1.75 mm target filament, returns ~9.62 mm.
    """
    if not math.isfinite(wall_thickness_mm) or wall_thickness_mm <= 0.0:
        raise ValueError(f"Bottle wall_thickness_mm must be positive finite, got {wall_thickness_mm}")
    if not math.isfinite(target_diameter_mm) or target_diameter_mm <= 0.0:
        raise ValueError(f"target_diameter_mm must be positive finite, got {target_diameter_mm}")
    filament_area_mm2 = math.pi * (0.5 * target_diameter_mm) ** 2
    return round(filament_area_mm2 / wall_thickness_mm, 3)


def build_ribbon_width_calibration_table(
    wall_thicknesses_mm: tuple[float, ...] = (0.24, 0.25, 0.26, 0.28, 0.30, 0.34),
    *,
    target_diameter_mm: float = 1.75,
) -> list[dict[str, float]]:
    """Generate bottle-wall thickness -> cutter ribbon-width calibration lookup rows."""
    return [
        {
            "bottle_wall_mm": round(t_wall, 3),
            "ribbon_width_mm": compute_pet_ribbon_width_mm(
                t_wall,
                target_diameter_mm=target_diameter_mm,
            ),
        }
        for t_wall in wall_thicknesses_mm
    ]


@dataclass(frozen=True)
class ThermalConfig:
    supply_voltage_v: float = 24.0
    heater_power_w: float = 50.0
    ambient_temp_c: float = 25.0
    pet_pull_temp_c: float = 245.0
    pla_extrude_temp_c: float = 185.0
    hard_cutoff_temp_c: float = 265.0
    min_valid_sensor_temp_c: float = 5.0
    dual_thermistor_max_delta_c: float = 12.0
    thermal_runaway_window_s: float = 15.0
    thermal_runaway_min_rise_c: float = 2.0
    runaway_pwm_threshold: float = 0.40
    runaway_error_threshold_c: float = 10.0
    cooling_fan_enable_temp_c: float = 120.0
    cooling_fan_nominal_pwm: float = 0.85
    kp: float = 0.045
    ki: float = 0.0025
    kd: float = 0.14
    sample_period_s: float = 0.25

    def __post_init__(self) -> None:
        if self.supply_voltage_v <= 0.0 or self.supply_voltage_v > MAX_ALLOWED_VOLTAGE_V:
            raise ValueError(
                f"Supply voltage {self.supply_voltage_v}V violates <= {MAX_ALLOWED_VOLTAGE_V}V DC safety envelope"
            )
        if self.hard_cutoff_temp_c <= max(self.pet_pull_temp_c, self.pla_extrude_temp_c):
            raise ValueError("hard_cutoff_temp_c must exceed maximum operating setpoint")


@dataclass
class HeaterBlockPlant:
    """Lumped-capacitance thermal model of the 24V 50W aluminum pulltrusion block + 1.55 mm brass die."""

    cfg: ThermalConfig = field(default_factory=ThermalConfig)
    thermal_mass_j_per_c: float = 28.0
    heat_loss_w_per_c: float = 0.14
    temp_c: float = 25.0

    def step(self, heater_pwm: float, dt: float, *, melt_load_w: float = 0.0) -> float:
        pwm_clamped = max(0.0, min(1.0, float(heater_pwm)))
        p_in = pwm_clamped * self.cfg.heater_power_w
        p_loss = self.heat_loss_w_per_c * (self.temp_c - self.cfg.ambient_temp_c)
        dtemp = ((p_in - p_loss - melt_load_w) / self.thermal_mass_j_per_c) * dt
        self.temp_c += dtemp
        return self.temp_c


@dataclass
class ThermalSafetyPIDController:
    """Discrete thermal PID with fail-closed latched safety interlocks & 24V post-nozzle fan control."""

    cfg: ThermalConfig = field(default_factory=ThermalConfig)
    integral: float = 0.0
    prev_temp_c: float | None = None
    last_pwm: float = 0.0
    estop_latched: bool = False
    estop_reason: str | None = None
    estop_history: list[str] = field(default_factory=list)
    _runaway_timer_s: float = 0.0
    _runaway_baseline_temp_c: float | None = None

    def _latch_estop(self, code: str) -> None:
        self.estop_latched = True
        if self.estop_reason is None:
            self.estop_reason = code
        if not self.estop_history or self.estop_history[-1] != code:
            self.estop_history.append(code)
        self.integral = 0.0
        self.last_pwm = 0.0

    def _check_interlocks(
        self,
        t_primary_c: float,
        t_redundant_c: float,
        setpoint_c: float,
        dt: float,
        *,
        thermistor_fault: bool = False,
    ) -> str | None:
        if thermistor_fault:
            return ESTOP_THERMAL_RUNAWAY
        if not (math.isfinite(t_primary_c) and math.isfinite(t_redundant_c)):
            return ESTOP_THERMAL_RUNAWAY
        if (
            t_primary_c < self.cfg.min_valid_sensor_temp_c
            or t_redundant_c < self.cfg.min_valid_sensor_temp_c
        ):
            return ESTOP_THERMAL_RUNAWAY
        if (
            t_primary_c > self.cfg.hard_cutoff_temp_c
            or t_redundant_c > self.cfg.hard_cutoff_temp_c
        ):
            return ESTOP_OVERTEMP
        if abs(t_primary_c - t_redundant_c) > self.cfg.dual_thermistor_max_delta_c:
            return ESTOP_SENSOR_DISAGREE

        avg_temp = 0.5 * (t_primary_c + t_redundant_c)
        if (
            self.last_pwm >= self.cfg.runaway_pwm_threshold
            and (setpoint_c - avg_temp) > self.cfg.runaway_error_threshold_c
        ):
            if self._runaway_baseline_temp_c is None:
                self._runaway_baseline_temp_c = avg_temp
                self._runaway_timer_s = dt
            else:
                self._runaway_timer_s += dt
                if avg_temp - self._runaway_baseline_temp_c >= self.cfg.thermal_runaway_min_rise_c:
                    self._runaway_baseline_temp_c = avg_temp
                    self._runaway_timer_s = 0.0
                elif self._runaway_timer_s >= self.cfg.thermal_runaway_window_s - 1e-9:
                    return ESTOP_THERMAL_RUNAWAY
        else:
            self._runaway_baseline_temp_c = None
            self._runaway_timer_s = 0.0

        return None

    def step(
        self,
        t_primary_c: float,
        t_redundant_c: float,
        setpoint_c: float,
        dt: float,
        *,
        thermistor_fault: bool = False,
    ) -> dict[str, Any]:
        """Compute next heater PWM in [0.0, 1.0]. Never re-enables after E-STOP without manual reset."""
        fault = self._check_interlocks(
            t_primary_c,
            t_redundant_c,
            setpoint_c,
            dt,
            thermistor_fault=thermistor_fault,
        )
        if fault is not None:
            self._latch_estop(fault)

        if self.estop_latched:
            self.last_pwm = 0.0
            return {
                "heater_pwm": 0.0,
                "cooling_fan_pwm": 1.0,
                "estop_latched": True,
                "estop_reason": self.estop_reason,
                "traction_enabled": False,
            }

        t_meas = 0.5 * (t_primary_c + t_redundant_c)
        err = setpoint_c - t_meas
        d_term = 0.0
        if self.prev_temp_c is not None and dt > 0.0:
            # Derivative on measurement avoids setpoint-change kick
            d_term = -self.cfg.kd * ((t_meas - self.prev_temp_c) / dt)
        self.prev_temp_c = t_meas

        p_term = self.cfg.kp * err
        candidate_integral = self.integral + err * dt
        candidate_out = p_term + self.cfg.ki * candidate_integral + d_term

        # Conditional integration anti-windup
        if 0.0 <= candidate_out <= 1.0:
            self.integral = candidate_integral
        elif candidate_out > 1.0 and err < 0.0:
            self.integral = candidate_integral
        elif candidate_out < 0.0 and err > 0.0:
            self.integral = candidate_integral

        pwm = max(0.0, min(1.0, p_term + self.cfg.ki * self.integral + d_term))
        self.last_pwm = pwm
        if (
            self._runaway_baseline_temp_c is None
            and pwm >= self.cfg.runaway_pwm_threshold
            and (setpoint_c - t_meas) > self.cfg.runaway_error_threshold_c
        ):
            self._runaway_baseline_temp_c = t_meas
            self._runaway_timer_s = dt
        fan_pwm = (
            self.cfg.cooling_fan_nominal_pwm
            if t_meas >= self.cfg.cooling_fan_enable_temp_c
            else 0.0
        )
        return {
            "heater_pwm": pwm,
            "cooling_fan_pwm": fan_pwm,
            "estop_latched": False,
            "estop_reason": None,
            "traction_enabled": True,
        }

    def manual_reset(
        self,
        *,
        confirm: bool,
        t_primary_c: float,
        t_redundant_c: float,
    ) -> bool:
        """Explicit operator reset required to clear a latched thermal E-STOP."""
        if not confirm:
            return False
        if not (math.isfinite(t_primary_c) and math.isfinite(t_redundant_c)):
            return False
        if (
            t_primary_c < self.cfg.min_valid_sensor_temp_c
            or t_redundant_c < self.cfg.min_valid_sensor_temp_c
            or t_primary_c > self.cfg.hard_cutoff_temp_c
            or t_redundant_c > self.cfg.hard_cutoff_temp_c
            or abs(t_primary_c - t_redundant_c) > self.cfg.dual_thermistor_max_delta_c
        ):
            return False
        self.estop_latched = False
        self.estop_reason = None
        self.integral = 0.0
        self.prev_temp_c = None
        self.last_pwm = 0.0
        self._runaway_timer_s = 0.0
        self._runaway_baseline_temp_c = None
        return True


# ---------------------------------------------------------------------------
# 1.75 mm Closed-Loop Diameter Traction PI Controller + Die-Swell Physics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DiameterControlConfig:
    die_orifice_mm: float = 1.55
    die_swell_ratio: float = 1.75 / 1.55
    target_diameter_mm: float = 1.75
    tolerance_mm: float = 0.05
    sensor_resolution_mm: float = 0.01
    traction_motor_nominal_rpm: float = 7.0
    traction_gear_reduction: float = 4.0
    spool_core_diameter_mm: float = 52.0
    nominal_pull_speed_mm_s: float = 4.765
    min_pull_speed_mm_s: float = 2.4
    max_pull_speed_mm_s: float = 9.0
    max_accel_mm_s2: float = 3.0
    die_to_gauge_tau_s: float = 1.2
    kp: float = 3.5
    ki: float = 1.8
    sample_period_s: float = 0.05

    def __post_init__(self) -> None:
        if not (1.50 <= self.die_orifice_mm <= 1.60):
            raise ValueError(
                f"Brass die_orifice_mm={self.die_orifice_mm} outside proven PET die-swell range [1.50, 1.60] mm"
            )
        nominal_swelled = self.die_orifice_mm * self.die_swell_ratio
        if abs(nominal_swelled - self.target_diameter_mm) > 0.01:
            raise ValueError(
                f"Die-swell nominal diameter {nominal_swelled:.4f} mm does not match target {self.target_diameter_mm} mm"
            )


@dataclass
class PulltrusionPlant:
    """Die-swell + mass-conservation pulltrusion model:
    `d_die = (d_orifice * B_swell) * sqrt(k_w * v_ref / v_pull)`.
    """

    cfg: DiameterControlConfig = field(default_factory=DiameterControlConfig)
    measured_diameter_mm: float = 1.75

    def nominal_swelled_diameter_mm(self) -> float:
        return self.cfg.die_orifice_mm * self.cfg.die_swell_ratio

    def instantaneous_die_diameter_mm(self, pull_speed_mm_s: float, width_factor: float) -> float:
        safe_v = max(1e-3, pull_speed_mm_s)
        d_swell = self.nominal_swelled_diameter_mm()
        return d_swell * math.sqrt(
            (width_factor * self.cfg.nominal_pull_speed_mm_s) / safe_v
        )

    def step(self, pull_speed_mm_s: float, width_factor: float, dt: float) -> tuple[float, float]:
        """Advance transport-lagged filament diameter and return `(true_d_mm, quantized_sensor_mm)`."""
        d_die = self.instantaneous_die_diameter_mm(pull_speed_mm_s, width_factor)
        alpha = min(1.0, dt / max(dt, self.cfg.die_to_gauge_tau_s))
        self.measured_diameter_mm += alpha * (d_die - self.measured_diameter_mm)
        res = self.cfg.sensor_resolution_mm
        quantized = round(self.measured_diameter_mm / res) * res
        return self.measured_diameter_mm, round(quantized, 4)


@dataclass
class DiameterTractionPIController:
    """Closed-loop PI traction speed controller keeping filament inside 1.75 +/- 0.05 mm."""

    cfg: DiameterControlConfig = field(default_factory=DiameterControlConfig)
    integral: float = 0.0
    current_speed_mm_s: float = 4.765

    def __post_init__(self) -> None:
        self.current_speed_mm_s = self.cfg.nominal_pull_speed_mm_s

    def step(self, measured_diameter_mm: float, dt: float, *, enabled: bool = True) -> float:
        if not enabled:
            self.current_speed_mm_s = 0.0
            return 0.0

        # Positive error (too thick) -> increase pull speed to draw filament thinner
        err_mm = measured_diameter_mm - self.cfg.target_diameter_mm
        p_term = self.cfg.kp * err_mm
        cand_int = self.integral + err_mm * dt
        raw_speed = self.cfg.nominal_pull_speed_mm_s + p_term + self.cfg.ki * cand_int

        if self.cfg.min_pull_speed_mm_s <= raw_speed <= self.cfg.max_pull_speed_mm_s:
            self.integral = cand_int
        elif raw_speed > self.cfg.max_pull_speed_mm_s and err_mm < 0.0:
            self.integral = cand_int
        elif raw_speed < self.cfg.min_pull_speed_mm_s and err_mm > 0.0:
            self.integral = cand_int

        target_speed = max(
            self.cfg.min_pull_speed_mm_s,
            min(
                self.cfg.max_pull_speed_mm_s,
                self.cfg.nominal_pull_speed_mm_s + p_term + self.cfg.ki * self.integral,
            ),
        )
        max_delta = self.cfg.max_accel_mm_s2 * dt
        delta = max(-max_delta, min(max_delta, target_speed - self.current_speed_mm_s))
        self.current_speed_mm_s += delta
        return self.current_speed_mm_s


# ---------------------------------------------------------------------------
# Deterministic Simulation & Verification Scenarios
# ---------------------------------------------------------------------------


def run_diameter_disturbance_simulation(
    cfg: DiameterControlConfig | None = None,
) -> dict[str, Any]:
    """Simulate +8% and -8% ribbon-width step disturbances and verify closed-loop convergence."""
    dcfg = cfg or DiameterControlConfig()
    plant = PulltrusionPlant(cfg=dcfg, measured_diameter_mm=dcfg.target_diameter_mm)
    ctrl = DiameterTractionPIController(cfg=dcfg)

    dt = dcfg.sample_period_s
    total_s = 120.0
    steps = int(round(total_s / dt))

    phase_records: dict[str, list[tuple[float, float, float]]] = {
        "nominal": [],
        "plus_8pct": [],
        "minus_8pct": [],
    }

    for idx in range(steps):
        t = idx * dt
        if t < 20.0:
            width_factor = 1.00
            phase = "nominal"
        elif t < 70.0:
            width_factor = 1.08
            phase = "plus_8pct"
        else:
            width_factor = 0.92
            phase = "minus_8pct"

        true_d, sensor_d = plant.step(ctrl.current_speed_mm_s, width_factor, dt)
        cmd_speed = ctrl.step(sensor_d, dt, enabled=True)
        phase_records[phase].append((t, true_d, cmd_speed))

    def summarize_phase(records: list[tuple[float, float, float]], width_factor: float) -> dict[str, Any]:
        # Evaluate steady state over the final 10 seconds of the phase
        tail = records[-int(round(10.0 / dt)) :]
        steady_d = sum(r[1] for r in tail) / len(tail)
        steady_err = abs(steady_d - dcfg.target_diameter_mm)
        max_tail_err = max(abs(r[1] - dcfg.target_diameter_mm) for r in tail)
        peak_d = max(r[1] for r in records)
        min_d = min(r[1] for r in records)
        final_speed = records[-1][2]
        open_loop_d = plant.nominal_swelled_diameter_mm() * math.sqrt(width_factor)

        # Compute settling time into +/- 0.05 mm band from start of phase
        t0 = records[0][0]
        last_out_idx = -1
        for i, (_, d_val, _) in enumerate(records):
            if abs(d_val - dcfg.target_diameter_mm) > dcfg.tolerance_mm:
                last_out_idx = i
        settle_time_s = 0.0 if last_out_idx < 0 else round(records[last_out_idx][0] - t0 + dt, 2)

        return {
            "width_factor": width_factor,
            "open_loop_diameter_mm": round(open_loop_d, 4),
            "open_loop_error_mm": round(abs(open_loop_d - dcfg.target_diameter_mm), 4),
            "steady_state_diameter_mm": round(steady_d, 4),
            "steady_state_error_mm": round(steady_err, 4),
            "steady_state_max_error_mm": round(max_tail_err, 4),
            "transient_min_mm": round(min_d, 4),
            "transient_max_mm": round(peak_d, 4),
            "settled_pull_speed_mm_s": round(final_speed, 3),
            "settling_time_to_tol_s": settle_time_s,
            "within_tolerance": max_tail_err <= dcfg.tolerance_mm,
        }

    p_nom = summarize_phase(phase_records["nominal"], 1.00)
    p_plus = summarize_phase(phase_records["plus_8pct"], 1.08)
    p_minus = summarize_phase(phase_records["minus_8pct"], 0.92)

    worst_ss_err = max(
        p_nom["steady_state_error_mm"],
        p_plus["steady_state_error_mm"],
        p_minus["steady_state_error_mm"],
    )
    return {
        "ok": (
            p_nom["within_tolerance"]
            and p_plus["within_tolerance"]
            and p_minus["within_tolerance"]
            and worst_ss_err < 0.03
        ),
        "die_orifice_mm": dcfg.die_orifice_mm,
        "die_swell_ratio": round(dcfg.die_swell_ratio, 4),
        "nominal_swelled_diameter_mm": round(plant.nominal_swelled_diameter_mm(), 4),
        "target_diameter_mm": dcfg.target_diameter_mm,
        "tolerance_mm": dcfg.tolerance_mm,
        "sensor_resolution_mm": dcfg.sensor_resolution_mm,
        "ribbon_width_for_0_25mm_wall_mm": compute_pet_ribbon_width_mm(
            0.25,
            target_diameter_mm=dcfg.target_diameter_mm,
        ),
        "worst_steady_state_error_mm": round(worst_ss_err, 4),
        "phases": {
            "nominal": p_nom,
            "plus_8pct_step": p_plus,
            "minus_8pct_step": p_minus,
        },
    }


def run_thermal_safety_suite(cfg: ThermalConfig | None = None) -> dict[str, Any]:
    """Run PET 245 C warmup control check + 4 latched fail-closed thermal fault injection tests."""
    tcfg = cfg or ThermalConfig()
    dt = tcfg.sample_period_s

    # 1) Clean PET 245C warmup & steady hold (with 24V post-nozzle cooling fan active)
    plant = HeaterBlockPlant(cfg=tcfg, temp_c=tcfg.ambient_temp_c)
    ctrl = ThermalSafetyPIDController(cfg=tcfg)
    peak_temp = tcfg.ambient_temp_c
    final_fan_pwm = 0.0
    for _ in range(int(round(360.0 / dt))):
        out = ctrl.step(plant.temp_c, plant.temp_c, tcfg.pet_pull_temp_c, dt)
        plant.step(out["heater_pwm"], dt, melt_load_w=2.5)
        peak_temp = max(peak_temp, plant.temp_c)
        final_fan_pwm = out["cooling_fan_pwm"]
    warmup_result = {
        "setpoint_c": tcfg.pet_pull_temp_c,
        "final_temp_c": round(plant.temp_c, 2),
        "peak_temp_c": round(peak_temp, 2),
        "steady_error_c": round(abs(plant.temp_c - tcfg.pet_pull_temp_c), 2),
        "cooling_fan_pwm": final_fan_pwm,
        "estop_latched": ctrl.estop_latched,
        "ok": (
            not ctrl.estop_latched
            and abs(plant.temp_c - tcfg.pet_pull_temp_c) < 1.5
            and peak_temp < tcfg.hard_cutoff_temp_c
            and final_fan_pwm > 0.0
        ),
    }

    # 2) Fault Injection A: Open-circuit thermistor (< 5C)
    c_open = ThermalSafetyPIDController(cfg=tcfg)
    c_open.step(240.0, 240.0, tcfg.pet_pull_temp_c, dt)
    fault_open = c_open.step(0.0, 240.0, tcfg.pet_pull_temp_c, dt)
    post_recover_open = c_open.step(240.0, 240.0, tcfg.pet_pull_temp_c, dt)
    blocked_reset_open = c_open.manual_reset(confirm=False, t_primary_c=240.0, t_redundant_c=240.0)
    ok_reset_open = c_open.manual_reset(confirm=True, t_primary_c=240.0, t_redundant_c=240.0)
    open_thermistor_test = {
        "fault_pwm": fault_open["heater_pwm"],
        "cooling_fan_pwm": fault_open["cooling_fan_pwm"],
        "estop_latched": fault_open["estop_latched"],
        "estop_reason": fault_open["estop_reason"],
        "stays_zero_after_recovery": post_recover_open["heater_pwm"] == 0.0 and post_recover_open["estop_latched"],
        "unconfirmed_reset_rejected": not blocked_reset_open,
        "confirmed_manual_reset_ok": ok_reset_open,
        "ok": (
            fault_open["heater_pwm"] == 0.0
            and fault_open["cooling_fan_pwm"] == 1.0
            and fault_open["estop_latched"]
            and fault_open["estop_reason"] == ESTOP_THERMAL_RUNAWAY
            and post_recover_open["heater_pwm"] == 0.0
            and not blocked_reset_open
            and ok_reset_open
        ),
    }

    # 3) Fault Injection B: Dual-thermistor mismatch (> 12C)
    c_drift = ThermalSafetyPIDController(cfg=tcfg)
    c_drift.step(245.0, 244.5, tcfg.pet_pull_temp_c, dt)
    fault_drift = c_drift.step(245.0, 228.0, tcfg.pet_pull_temp_c, dt)  # 17C delta > 12C
    post_recover_drift = c_drift.step(245.0, 245.0, tcfg.pet_pull_temp_c, dt)
    dual_sensor_drift_test = {
        "delta_c": 17.0,
        "fault_pwm": fault_drift["heater_pwm"],
        "estop_latched": fault_drift["estop_latched"],
        "estop_reason": fault_drift["estop_reason"],
        "stays_zero_after_recovery": post_recover_drift["heater_pwm"] == 0.0 and post_recover_drift["estop_latched"],
        "ok": (
            fault_drift["heater_pwm"] == 0.0
            and fault_drift["estop_latched"]
            and fault_drift["estop_reason"] == ESTOP_SENSOR_DISAGREE
            and post_recover_drift["heater_pwm"] == 0.0
        ),
    }

    # 4) Fault Injection C: Hard over-temperature (> 265C)
    c_over = ThermalSafetyPIDController(cfg=tcfg)
    c_over.step(245.0, 245.0, tcfg.pet_pull_temp_c, dt)
    overtemp_probe_c = round(tcfg.hard_cutoff_temp_c + 6.0, 1)
    fault_over = c_over.step(overtemp_probe_c, overtemp_probe_c - 1.0, tcfg.pet_pull_temp_c, dt)
    post_recover_over = c_over.step(240.0, 240.0, tcfg.pet_pull_temp_c, dt)
    overtemp_test = {
        "injected_temp_c": overtemp_probe_c,
        "fault_pwm": fault_over["heater_pwm"],
        "estop_latched": fault_over["estop_latched"],
        "estop_reason": fault_over["estop_reason"],
        "stays_zero_after_recovery": post_recover_over["heater_pwm"] == 0.0 and post_recover_over["estop_latched"],
        "ok": (
            fault_over["heater_pwm"] == 0.0
            and fault_over["estop_latched"]
            and fault_over["estop_reason"] == ESTOP_OVERTEMP
            and post_recover_over["heater_pwm"] == 0.0
        ),
    }

    # 5) Fault Injection D: Thermal runaway window (> 15s sustained high PWM, stalled sensor at 140C)
    c_runaway = ThermalSafetyPIDController(cfg=tcfg)
    last_out: dict[str, Any] = {}
    trip_time_s: float | None = None
    for idx in range(int(round(25.0 / dt))):
        last_out = c_runaway.step(140.0, 140.0, tcfg.pet_pull_temp_c, dt)
        if last_out["estop_latched"] and trip_time_s is None:
            trip_time_s = round((idx + 1) * dt, 2)
    runaway_window_test = {
        "trip_time_s": trip_time_s,
        "fault_pwm": last_out["heater_pwm"],
        "estop_latched": last_out["estop_latched"],
        "estop_reason": last_out["estop_reason"],
        "ok": (
            trip_time_s is not None
            and trip_time_s <= tcfg.thermal_runaway_window_s
            and last_out["heater_pwm"] == 0.0
            and last_out["estop_reason"] == ESTOP_THERMAL_RUNAWAY
        ),
    }

    return {
        "ok": (
            warmup_result["ok"]
            and open_thermistor_test["ok"]
            and dual_sensor_drift_test["ok"]
            and overtemp_test["ok"]
            and runaway_window_test["ok"]
        ),
        "supply_voltage_v": tcfg.supply_voltage_v,
        "warmup_pet_245c": warmup_result,
        "fault_open_thermistor": open_thermistor_test,
        "fault_dual_sensor_drift": dual_sensor_drift_test,
        "fault_overtemp": overtemp_test,
        "fault_runaway_window": runaway_window_test,
    }


def build_firmware_control_profile(
    thermal_cfg: ThermalConfig | None = None,
    diameter_cfg: DiameterControlConfig | None = None,
) -> dict[str, Any]:
    """Build RP2040/ESP32-S3-ready open firmware control profile JSON document."""
    tcfg = thermal_cfg or ThermalConfig()
    dcfg = diameter_cfg or DiameterControlConfig()
    return {
        "schema": "rwc.firmware_control_profile.v1",
        "device_id": "RWC-FILAMENT-0",
        "version": "0.1.0",
        "mcu_targets": ["RP2040", "ESP32-S3"],
        "power_safety": {
            "supply_voltage_v": tcfg.supply_voltage_v,
            "max_allowed_voltage_v": MAX_ALLOWED_VOLTAGE_V,
            "mains_ac_heating_allowed": False,
            "heater_power_w": tcfg.heater_power_w,
            "heater_pwm_frequency_hz": 10.0,
            "mosfet_fail_state": "OFF_GATE_PULLED_LOW",
            "post_nozzle_cooling_fan_v": tcfg.supply_voltage_v,
            "post_nozzle_cooling_fan_nominal_pwm": tcfg.cooling_fan_nominal_pwm,
        },
        "thermal_pid": {
            "kp": tcfg.kp,
            "ki": tcfg.ki,
            "kd": tcfg.kd,
            "sample_period_s": tcfg.sample_period_s,
            "output_range": [0.0, 1.0],
            "derivative_on_measurement": True,
            "anti_windup": "conditional_integration",
            "mode_setpoints_c": {
                "pet_bottle_pulltruder": tcfg.pet_pull_temp_c,
                "pla_regrind_auger_upgrade": tcfg.pla_extrude_temp_c,
            },
        },
        "thermal_interlocks": {
            "hard_cutoff_temp_c": tcfg.hard_cutoff_temp_c,
            "min_valid_sensor_temp_c": tcfg.min_valid_sensor_temp_c,
            "dual_thermistor_max_delta_c": tcfg.dual_thermistor_max_delta_c,
            "thermal_runaway_window_s": tcfg.thermal_runaway_window_s,
            "thermal_runaway_min_rise_c": tcfg.thermal_runaway_min_rise_c,
            "latched_until_manual_reset": True,
            "fault_codes": [
                ESTOP_THERMAL_RUNAWAY,
                ESTOP_SENSOR_DISAGREE,
                ESTOP_OVERTEMP,
            ],
        },
        "diameter_traction_pi": {
            "die_orifice_mm": dcfg.die_orifice_mm,
            "die_swell_ratio": round(dcfg.die_swell_ratio, 4),
            "target_diameter_mm": dcfg.target_diameter_mm,
            "tolerance_mm": dcfg.tolerance_mm,
            "acceptable_range_mm": [
                round(dcfg.target_diameter_mm - dcfg.tolerance_mm, 3),
                round(dcfg.target_diameter_mm + dcfg.tolerance_mm, 3),
            ],
            "sensor_resolution_mm": dcfg.sensor_resolution_mm,
            "sample_period_s": dcfg.sample_period_s,
            "kp": dcfg.kp,
            "ki": dcfg.ki,
            "traction_motor_nominal_rpm": dcfg.traction_motor_nominal_rpm,
            "traction_gear_reduction": dcfg.traction_gear_reduction,
            "nominal_pull_speed_mm_s": dcfg.nominal_pull_speed_mm_s,
            "pull_speed_bounds_mm_s": [
                dcfg.min_pull_speed_mm_s,
                dcfg.max_pull_speed_mm_s,
            ],
            "max_accel_mm_s2": dcfg.max_accel_mm_s2,
            "ribbon_width_calibration_table": build_ribbon_width_calibration_table(
                target_diameter_mm=dcfg.target_diameter_mm,
            ),
        },
        "pin_map_reference": {
            "RP2040": {
                "heater_mosfet_pwm": "GP15",
                "cooling_fan_mosfet_pwm": "GP16",
                "thermistor_primary_adc": "GP26_ADC0",
                "thermistor_redundant_adc": "GP27_ADC1",
                "diameter_adc_i2c_sda": "GP4",
                "diameter_adc_i2c_scl": "GP5",
                "stepper_step": "GP10",
                "stepper_dir": "GP11",
                "stepper_en_n": "GP12",
                "hardware_estop_nc_irq": "GP14",
            },
            "ESP32-S3": {
                "heater_mosfet_pwm": "GPIO15",
                "cooling_fan_mosfet_pwm": "GPIO16",
                "thermistor_primary_adc": "GPIO4_ADC1_CH3",
                "thermistor_redundant_adc": "GPIO5_ADC1_CH4",
                "diameter_adc_i2c_sda": "GPIO8",
                "diameter_adc_i2c_scl": "GPIO9",
                "stepper_step": "GPIO10",
                "stepper_dir": "GPIO11",
                "stepper_en_n": "GPIO12",
                "hardware_estop_nc_irq": "GPIO14",
            },
        },
    }


def export_firmware_control_profile(
    out_dir: pathlib.Path,
    *,
    thermal_cfg: ThermalConfig | None = None,
    diameter_cfg: DiameterControlConfig | None = None,
) -> dict[str, Any]:
    """Write `firmware_control_profile.json` atomically to `out_dir`."""
    profile = build_firmware_control_profile(thermal_cfg=thermal_cfg, diameter_cfg=diameter_cfg)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "firmware_control_profile.json"
    _atomic_write_bytes(out_path, (json.dumps(profile, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return profile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run RWC Filament-0 closed-loop thermal + 1.75mm diameter simulations and export firmware profile."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        default=None,
        help="Optional output directory to write firmware_control_profile.json",
    )
    args = parser.parse_args(argv)

    diameter_sim = run_diameter_disturbance_simulation()
    thermal_sim = run_thermal_safety_suite()
    profile = (
        export_firmware_control_profile(args.out_dir)
        if args.out_dir is not None
        else build_firmware_control_profile()
    )
    summary = {
        "ok": diameter_sim["ok"] and thermal_sim["ok"],
        "diameter_disturbance_simulation": diameter_sim,
        "thermal_safety_suite": thermal_sim,
        "firmware_profile_schema": profile["schema"],
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
