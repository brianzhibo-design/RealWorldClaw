#!/usr/bin/env python3
"""Stage-0A Single-Joint Drop & Short-Circuit Brake Test Analyzer.

Pure Python 3 standard library (zero third-party dependencies).
Uses the exact ISO/TS 15066 skull-impact contact stiffness model and H1A arm-drop
constants from `hardware/humanoid-a/calc/arm_tradeoff.py` and `calc/sense_a.py`.

Modes:
  1. Validate template schema (CI gate):
       python3 -B hardware/humanoid-a/bench-stage0/analyze_drop_test.py --template-check
  2. Run explicitly labeled synthetic pipeline demo (NOT real hardware data):
       python3 -B hardware/humanoid-a/bench-stage0/analyze_drop_test.py --synthetic-demo [--json]
  3. Analyze a real recorded desk test log:
       python3 -B hardware/humanoid-a/bench-stage0/analyze_drop_test.py <my_drop_log.json> [--json]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
SENSE_PY = REPO_ROOT / "hardware" / "humanoid-a" / "calc" / "sense_a.py"
TEMPLATE_JSON = HERE / "bench_log_template.json"

SCHEMA_ID = "rwc.stage0a_drop_log.v1"
G = 9.81
DEG = math.pi / 180.0

# Canonical ISO/TS 15066 & H1A constants (cross-checked against calc/sense_a.py)
HEAD_STIFFNESS_N_PER_M = 150_000.0  # 150 N/mm skull/forehead equivalent stiffness
HEAD_MASS_KG = 4.4                  # ISO/TS 15066 adult head effective mass
ISO_HEAD_LIMIT_N = 130.0            # ISO/TS 15066 skull/forehead transient pain onset ceiling
PASS_MARGIN_RATIO = 0.80            # PASS requires < 104.0 N (20% safety margin below 130 N)
PAD_STIFFNESS_20_N_PER_M = 20_000.0 # 20 N/mm EVA cushion reference [assumed]
PAD_STIFFNESS_10_N_PER_M = 10_000.0 # 10 N/mm soft EVA cushion reference [assumed]
ASSUMED_ROTOR_KGM2 = 0.0235         # Reflected servo rotor inertia [assumed from ST3215]
ASSUMED_FRIC_NM = 0.20              # Unpowered back-drive friction [assumed from ST3215]
DIODE_DROP_V = 2.2                  # H-bridge body-diode drop [assumed in sense_a.py::drop]
STALL_NM = {"ST3215": 2.94, "STS3215": 2.94, "STS3250": 4.90}
NOLOAD_RAD_S = {
    "ST3215": 45.0 / 60.0 * 2.0 * math.pi,
    "STS3215": 45.0 / 60.0 * 2.0 * math.pi,
    "STS3250": 75.0 / 60.0 * 2.0 * math.pi,
}
H1A_BASELINE_EMPTY_N = 704.0        # arm_tradeoff.py B0 unbraked empty arm drop peak
H1A_BASELINE_300G_N = 907.7         # arm_tradeoff.py B0 unbraked 300 g arm drop peak
H1A_BASELINE_EMPTY_V_MS = 2.95      # arm_tradeoff.py B0 empty handover tip speed

EXPECTED_RUN_IDS = (
    "run_a_open",
    "run_b_short_0r0",
    "run_c_res_0r5",
    "run_d_res_1r0",
    "run_e_res_2r2",
)
ALLOWED_BRAKE_MODES = {"open_circuit", "direct_short", "resistor_brake"}


def _verify_sense_py_parity() -> dict[str, Any]:
    """Verify our ISO/TS 15066 constants match live hardware/humanoid-a/calc/sense_a.py."""
    if not SENSE_PY.is_file():
        return {"checked": False, "reason": "sense_a.py not found"}
    txt = SENSE_PY.read_text(encoding="utf-8")
    m_head = re.search(r'"头骨、前额":\s*\(([0-9.eE+-]+),\s*([0-9.eE+-]+)\)', txt)
    m_lim = re.search(r'"头骨、前额":\s*([0-9.]+)', txt)
    m_fric = re.search(r"\bFRIC\s*=\s*([0-9.]+)", txt)
    m_rotor = re.search(r"\bROTOR\s*=\s*([0-9.]+)", txt)
    m_pad = re.search(r"\bPAD\s*=\s*([0-9.eE+-]+)", txt)
    m_stall = re.search(r'\bSTALL\s*=\s*\{"S1":\s*([0-9.]+),\s*"其他":\s*([0-9.]+)\}', txt)
    m_diode = re.search(r"-\s*([0-9.]+)\s*/\s*12", txt)
    if not (m_head and m_lim and m_fric and m_rotor and m_pad and m_stall and m_diode):
        raise AssertionError("Failed to parse canonical constants from sense_a.py")

    checks = {
        "head_stiffness_n_per_m": (float(m_head.group(1)), HEAD_STIFFNESS_N_PER_M),
        "head_mass_kg": (float(m_head.group(2)), HEAD_MASS_KG),
        "head_limit_n": (float(m_lim.group(1)), ISO_HEAD_LIMIT_N),
        "fric_nm": (float(m_fric.group(1)), ASSUMED_FRIC_NM),
        "rotor_kgm2": (float(m_rotor.group(1)), ASSUMED_ROTOR_KGM2),
        "pad_n_per_m": (float(m_pad.group(1)), PAD_STIFFNESS_20_N_PER_M),
        "stall_sts3250_nm": (float(m_stall.group(1)), STALL_NM["STS3250"]),
        "stall_st3215_nm": (float(m_stall.group(2)), STALL_NM["ST3215"]),
        "diode_drop_v": (float(m_diode.group(1)), DIODE_DROP_V),
    }
    for name, (src_val, local_val) in checks.items():
        if abs(src_val - local_val) > 1e-9:
            raise AssertionError(f"Constant drift vs sense_a.py for {name}: {src_val} != {local_val}")
    return {"checked": True, "source": "hardware/humanoid-a/calc/sense_a.py", "parity": "OK"}


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _diode_omega_thresh(servo_model: str, servo_voltage_v: float) -> float:
    """Back-EMF speed threshold below which H-bridge body diodes do not conduct (sense_a.py::drop)."""
    noload = NOLOAD_RAD_S.get(servo_model.upper(), NOLOAD_RAD_S["ST3215"])
    v_nom = servo_voltage_v if servo_voltage_v > DIODE_DROP_V else 12.0
    return (DIODE_DROP_V / v_nom) * noload


def _integrate_1dof_drop(
    i_total: float,
    m_grav_kgm: float,
    theta_rad: float,
    tau_fric_nm: float,
    c_visc_nm_s_per_rad: float = 0.0,
    omega_diode_rad_s: float = 0.0,
    dt: float = 2e-4,
    t_max: float = 8.0,
) -> tuple[float | None, float, float]:
    """Integrate 1-DOF pendulum drop from horizontal (phi=0) through theta_rad.

    Exact 1-DOF counterpart of `sense_a.py::drop`:
      I_total * d(omega)/dt = M_grav*g*cos(phi) - tau_fric*tanh(omega/0.02)
                              - c_visc * max(0, omega - omega_diode)

    Returns (elapsed_s_or_None_if_stalled, peak_omega_rad_s, final_omega_rad_s).
    """
    phi = 0.0
    omega = 0.0
    peak_w = 0.0
    t = 0.0
    steps = int(t_max / dt)
    for _ in range(steps):
        tau_g = m_grav_kgm * G * math.cos(phi)
        if omega <= 1e-6 and tau_g <= tau_fric_nm:
            return None, peak_w, 0.0
        tau_dry = (
            tau_fric_nm * math.tanh(omega / 0.02)
            if omega > 0.0
            else min(tau_fric_nm, max(0.0, tau_g))
        )
        tau_brake = c_visc_nm_s_per_rad * max(0.0, omega - omega_diode_rad_s)
        alpha = (tau_g - tau_dry - tau_brake) / i_total
        omega = max(0.0, omega + alpha * dt)
        phi += omega * dt
        t += dt
        if omega > peak_w:
            peak_w = omega
        if phi >= theta_rad:
            return t, peak_w, omega
    return None, peak_w, omega


def _infer_effective_braking_from_dt(
    i_total: float,
    m_grav_kgm: float,
    theta_rad: float,
    dt_obs_s: float,
    *,
    brake_mode: str,
    base_fric_nm: float,
    omega_diode_rad_s: float,
) -> dict[str, Any]:
    """Invert 1-DOF pendulum ODE via deterministic bisection to match observed drop duration.

    - For `open_circuit`: fits Coulomb back-drive friction `tau_fric_nm` (`c_visc = 0`).
    - For `direct_short` / `resistor_brake`: holds `tau_fric_nm = base_fric_nm` and fits
      diode-threshold dynamic-braking damping `c_visc_nm_s_per_rad` (matching `sense_a.py::drop`).
    """
    t_zero, w_zero, _ = _integrate_1dof_drop(i_total, m_grav_kgm, theta_rad, 0.0, 0.0, 0.0)
    if t_zero is None:
        raise ValueError("Invalid rig geometry: zero-friction gravity drop failed to move")

    if dt_obs_s <= t_zero:
        return {
            "tau_fric_fit_nm": 0.0,
            "c_visc_fit_nm_s_per_rad": 0.0,
            "tau_resist_peak_nm": 0.0,
            "omega_ode_peak_rad_s": w_zero,
            "t_frictionless_s": t_zero,
            "faster_than_frictionless_gravity": True,
            "near_stall_boundary": False,
        }

    if brake_mode == "open_circuit":
        tau_max = (m_grav_kgm * G * math.sin(theta_rad) / theta_rad) * 0.96
        lo, hi = 0.0, max(0.0, tau_max)
        best_tau, best_w = 0.0, w_zero
        for _ in range(36):
            mid = 0.5 * (lo + hi)
            t_mid, w_mid, _ = _integrate_1dof_drop(i_total, m_grav_kgm, theta_rad, mid, 0.0, 0.0)
            if t_mid is None or t_mid > dt_obs_s:
                hi = mid
            else:
                lo = mid
                best_tau = mid
                best_w = w_mid
        return {
            "tau_fric_fit_nm": best_tau,
            "c_visc_fit_nm_s_per_rad": 0.0,
            "tau_resist_peak_nm": best_tau,
            "omega_ode_peak_rad_s": best_w,
            "t_frictionless_s": t_zero,
            "faster_than_frictionless_gravity": False,
            "near_stall_boundary": False,
        }

    safe_fric = min(base_fric_nm, (m_grav_kgm * G * math.sin(theta_rad) / theta_rad) * 0.85)
    t_base, w_base, _ = _integrate_1dof_drop(i_total, m_grav_kgm, theta_rad, safe_fric, 0.0, omega_diode_rad_s)
    if t_base is None or dt_obs_s <= t_base:
        return {
            "tau_fric_fit_nm": safe_fric,
            "c_visc_fit_nm_s_per_rad": 0.0,
            "tau_resist_peak_nm": safe_fric,
            "omega_ode_peak_rad_s": w_base if t_base is not None else w_zero,
            "t_frictionless_s": t_zero,
            "faster_than_frictionless_gravity": False,
            "near_stall_boundary": False,
        }

    lo, hi = 0.0, 4.0
    best_c, best_w, best_t = 0.0, w_base, t_base
    for _ in range(36):
        mid = 0.5 * (lo + hi)
        t_mid, w_mid, _ = _integrate_1dof_drop(
            i_total, m_grav_kgm, theta_rad, safe_fric, mid, omega_diode_rad_s
        )
        if t_mid is None or t_mid > dt_obs_s:
            hi = mid
        else:
            lo = mid
            best_c = mid
            best_w = w_mid
            best_t = t_mid
    near_stall = best_t < 0.92 * dt_obs_s
    tau_peak = safe_fric + best_c * max(0.0, best_w - omega_diode_rad_s)
    return {
        "tau_fric_fit_nm": safe_fric,
        "c_visc_fit_nm_s_per_rad": best_c,
        "tau_resist_peak_nm": tau_peak,
        "omega_ode_peak_rad_s": best_w,
        "t_frictionless_s": t_zero,
        "faster_than_frictionless_gravity": False,
        "near_stall_boundary": near_stall,
    }


def _skull_impact_force(v_m_s: float, m_arm_eff_kg: float, pad_n_per_m: float | None = None) -> tuple[float, float]:
    """ISO/TS 15066 conservative impact force F = v * sqrt(k_eff / (1/m_arm + 1/m_head)).

    Exact single-DOF equivalent of arm_tradeoff.py:774 / sense_a.py::drop().
    Returns (peak_force_n, pad_compression_mm).
    """
    k_eff = (
        HEAD_STIFFNESS_N_PER_M
        if pad_n_per_m is None
        else 1.0 / (1.0 / HEAD_STIFFNESS_N_PER_M + 1.0 / pad_n_per_m)
    )
    m_red = 1.0 / (1.0 / m_arm_eff_kg + 1.0 / HEAD_MASS_KG)
    force_n = v_m_s * math.sqrt(k_eff * m_red)
    comp_mm = (force_n / pad_n_per_m * 1e3) if pad_n_per_m is not None else 0.0
    return force_n, comp_mm


def _classify_force(force_n: float) -> str:
    """Classify peak impact force against ISO/TS 15066 130 N skull ceiling."""
    if force_n < ISO_HEAD_LIMIT_N * PASS_MARGIN_RATIO:
        return "PASS"
    if force_n < ISO_HEAD_LIMIT_N:
        return "BORDERLINE"
    return "FAIL"


def validate_log_schema(doc: dict[str, Any], *, expect_template: bool = False, allow_partial: bool = False) -> list[str]:
    errs: list[str] = []
    if not isinstance(doc, dict):
        return ["Top-level JSON must be an object"]
    if doc.get("schema") != SCHEMA_ID:
        errs.append(f"schema must be {SCHEMA_ID!r}, got {doc.get('schema')!r}")

    status = doc.get("status")
    if expect_template:
        if status != "unmeasured_template":
            errs.append(f"Template status must be 'unmeasured_template', got {status!r}")
    else:
        if status not in ("measured", "synthetic_demo"):
            errs.append(
                f"Log status must be 'measured' (or 'synthetic_demo' via --synthetic-demo), got {status!r}"
            )

    rig = doc.get("rig_config")
    if not isinstance(rig, dict):
        errs.append("Missing rig_config object")
    else:
        for key in ("lever_radius_mm", "lever_self_mass_g", "lever_self_com_mm", "payload_mass_g", "drop_angle_deg", "camera_fps"):
            val = rig.get(key)
            if not _is_num(val) or float(val) <= 0.0:
                errs.append(f"rig_config.{key} must be a positive number, got {val!r}")
        if _is_num(rig.get("drop_angle_deg")) and not (15.0 <= float(rig["drop_angle_deg"]) <= 120.0):
            errs.append("rig_config.drop_angle_deg must be in [15, 120] deg")
        cpad = rig.get("custom_pad_stiffness_n_per_mm")
        if cpad is not None and (not _is_num(cpad) or float(cpad) <= 0.0):
            errs.append("rig_config.custom_pad_stiffness_n_per_mm must be null or positive")

    pre = doc.get("pre_checks")
    if not isinstance(pre, dict):
        errs.append("Missing pre_checks object")
    else:
        if expect_template:
            if pre.get("spdt_bbm_verified") is not False:
                errs.append("Template pre_checks.spdt_bbm_verified must default to false")
        elif status == "measured":
            if pre.get("spdt_bbm_verified") is not True:
                errs.append("Safety gate: measured logs require pre_checks.spdt_bbm_verified=true")
            if pre.get("psu_disconnected_before_brake") is not True:
                errs.append("Safety gate: measured logs require pre_checks.psu_disconnected_before_brake=true")

    runs = doc.get("runs")
    if not isinstance(runs, list) or not runs:
        errs.append("runs must be a non-empty list")
        return errs

    seen_ids: set[str] = set()
    total_trials = 0
    for idx, run in enumerate(runs):
        if not isinstance(run, dict):
            errs.append(f"runs[{idx}] must be an object")
            continue
        rid = run.get("run_id")
        if not isinstance(rid, str) or not rid:
            errs.append(f"runs[{idx}] missing run_id")
            continue
        if rid in seen_ids:
            errs.append(f"Duplicate run_id {rid!r}")
        seen_ids.add(rid)
        bmode = run.get("brake_mode")
        if bmode not in ALLOWED_BRAKE_MODES:
            errs.append(f"Run {rid}: invalid brake_mode {bmode!r}")
        r_ohm = run.get("brake_resistance_ohm")
        if bmode == "open_circuit" and r_ohm is not None:
            errs.append(f"Run {rid}: open_circuit must have brake_resistance_ohm=null")
        elif bmode == "direct_short" and (not _is_num(r_ohm) or float(r_ohm) != 0.0):
            errs.append(f"Run {rid}: direct_short must have brake_resistance_ohm=0.0")
        elif bmode == "resistor_brake" and (not _is_num(r_ohm) or float(r_ohm) <= 0.0):
            errs.append(f"Run {rid}: resistor_brake must have positive brake_resistance_ohm")

        trials = run.get("trials")
        if not isinstance(trials, list):
            errs.append(f"Run {rid}: trials must be a list")
            continue
        if expect_template:
            if trials:
                errs.append(f"Template run {rid} must have empty trials=[] (zero fabricated measurements)")
        else:
            min_tr = int(run.get("min_required_trials", 3))
            if not allow_partial and len(trials) < min_tr:
                errs.append(f"Run {rid}: expected >= {min_tr} trials, found {len(trials)}")
            total_trials += len(trials)
            for t_idx, tr in enumerate(trials):
                if not isinstance(tr, dict):
                    errs.append(f"Run {rid} trial[{t_idx}] must be an object")
                    continue
                dt_val = tr.get("dt_ms")
                dt_provided = dt_val is not None
                dt_valid = _is_num(dt_val) and float(dt_val) > 0.0
                if dt_provided and not dt_valid:
                    errs.append(f"Run {rid} trial[{t_idx}] dt_ms must be null or > 0, got {dt_val!r}")

                fs_val = tr.get("frame_start")
                fe_val = tr.get("frame_end")
                frames_any = (fs_val is not None) or (fe_val is not None)
                frames_valid = (
                    _is_num(fs_val)
                    and _is_num(fe_val)
                    and float(fe_val) > float(fs_val)
                )
                if frames_any and not frames_valid:
                    errs.append(
                        f"Run {rid} trial[{t_idx}] frame_start/frame_end must both be numbers with frame_end > frame_start"
                    )

                if not (dt_valid or frames_valid):
                    errs.append(
                        f"Run {rid} trial[{t_idx}] must provide positive dt_ms or frame_end > frame_start"
                    )
                if tr.get("terminal_omega_rad_s") is not None and (
                    not _is_num(tr["terminal_omega_rad_s"]) or float(tr["terminal_omega_rad_s"]) <= 0.0
                ):
                    errs.append(f"Run {rid} trial[{t_idx}] terminal_omega_rad_s must be null or > 0")
                if tr.get("scale_peak_force_n") is not None and (
                    not _is_num(tr["scale_peak_force_n"]) or float(tr["scale_peak_force_n"]) <= 0.0
                ):
                    errs.append(f"Run {rid} trial[{t_idx}] scale_peak_force_n must be null or > 0")

    if expect_template:
        missing = [r for r in EXPECTED_RUN_IDS if r not in seen_ids]
        if missing:
            errs.append(f"Template missing canonical runs: {missing}")
    elif total_trials == 0:
        errs.append("Log must contain at least 1 recorded trial across runs (even with --allow-partial)")

    return errs


def analyze_drop_log(doc: dict[str, Any], *, allow_partial: bool = False) -> dict[str, Any]:
    errs = validate_log_schema(doc, expect_template=False, allow_partial=allow_partial)
    if errs:
        raise ValueError("Invalid drop log:\n  - " + "\n  - ".join(errs))

    parity = _verify_sense_py_parity()
    rig = doc["rig_config"]
    r_m = float(rig["lever_radius_mm"]) * 1e-3
    m_arm_kg = float(rig["lever_self_mass_g"]) * 1e-3
    com_arm_m = float(rig["lever_self_com_mm"]) * 1e-3
    m_pay_kg = float(rig["payload_mass_g"]) * 1e-3
    theta_rad = float(rig["drop_angle_deg"]) * DEG
    fps = float(rig["camera_fps"])
    servo_model = str(rig.get("servo_model", "ST3215"))
    servo_voltage_v = float(rig.get("servo_voltage_v", 12.0))
    omega_diode = _diode_omega_thresh(servo_model, servo_voltage_v)
    i_rotor = float(rig.get("assumed_rotor_inertia_kgm2", ASSUMED_ROTOR_KGM2))
    custom_pad_npm = (
        float(rig["custom_pad_stiffness_n_per_mm"]) * 1e3
        if rig.get("custom_pad_stiffness_n_per_mm") is not None
        else None
    )

    # Lever arm rotational inertia about pivot (slender rod approx + parallel axis)
    i_arm_kgm2 = m_arm_kg * (com_arm_m * com_arm_m + (r_m * r_m) / 12.0)
    i_payload_kgm2 = m_pay_kg * r_m * r_m
    i_total_kgm2 = i_arm_kgm2 + i_payload_kgm2 + i_rotor
    m_grav_kgm = m_arm_kg * com_arm_m + m_pay_kg * r_m
    m_arm_eff_kg = i_total_kgm2 / (r_m * r_m)

    # Static back-drive friction check if operator recorded pull-scale test
    pre = doc.get("pre_checks", {})
    static_fric_nm = None
    if _is_num(pre.get("static_backdrive_pull_n")):
        pull_r = float(pre.get("static_backdrive_radius_mm", rig["lever_radius_mm"])) * 1e-3
        static_fric_nm = round(float(pre["static_backdrive_pull_n"]) * pull_r, 4)

    run_reports: list[dict[str, Any]] = []
    open_v_ref: float | None = None
    inferred_base_fric_nm = static_fric_nm if static_fric_nm is not None else ASSUMED_FRIC_NM

    for run in doc["runs"]:
        trials = run["trials"]
        if not trials:
            continue
        dts_ms: list[float] = []
        direct_omegas: list[float] = []
        scale_forces: list[float] = []
        warnings: list[str] = []

        for tr in trials:
            dt_from_frames = None
            if _is_num(tr.get("frame_start")) and _is_num(tr.get("frame_end")):
                dt_from_frames = (float(tr["frame_end"]) - float(tr["frame_start"])) / fps * 1000.0
            dt_ms = float(tr["dt_ms"]) if _is_num(tr.get("dt_ms")) else float(dt_from_frames)
            if dt_from_frames is not None and _is_num(tr.get("dt_ms")):
                if abs(dt_ms - dt_from_frames) > max(5.0, 0.05 * dt_from_frames):
                    warnings.append(
                        f"trial {tr.get('trial_id')}: dt_ms ({dt_ms:.1f}) differs >5% from frames ({dt_from_frames:.1f})"
                    )
            dts_ms.append(dt_ms)
            if _is_num(tr.get("terminal_omega_rad_s")):
                direct_omegas.append(float(tr["terminal_omega_rad_s"]))
            if _is_num(tr.get("scale_peak_force_n")):
                scale_forces.append(float(tr["scale_peak_force_n"]))

        dt_median_ms = statistics.median(dts_ms)
        dt_mean_ms = statistics.mean(dts_ms)
        dt_min_ms = min(dts_ms)
        dt_s = dt_median_ms / 1000.0

        ode = _infer_effective_braking_from_dt(
            i_total_kgm2,
            m_grav_kgm,
            theta_rad,
            dt_s,
            brake_mode=run["brake_mode"],
            base_fric_nm=inferred_base_fric_nm,
            omega_diode_rad_s=omega_diode,
        )
        if run["run_id"] == "run_a_open" and not ode["faster_than_frictionless_gravity"]:
            inferred_base_fric_nm = ode["tau_fric_fit_nm"]
        if ode["faster_than_frictionless_gravity"]:
            warnings.append(
                f"Median drop {dt_median_ms:.1f} ms is faster than frictionless 1-DOF gravity "
                f"({ode['t_frictionless_s'] * 1000.0:.1f} ms); check release push or frame count"
            )
        if ode["near_stall_boundary"]:
            warnings.append(
                f"Median drop {dt_median_ms:.1f} ms is slower than fixed-friction 90 deg stall limit; "
                "using safety-conservative peak omega at stall boundary (add direct terminal_omega_rad_s for tighter fit)"
            )

        omega_avg = theta_rad / dt_s
        omega_const_acc = 2.0 * theta_rad / dt_s
        omega_ode = ode["omega_ode_peak_rad_s"]
        if direct_omegas:
            omega_direct_med = statistics.median(direct_omegas)
            omega_used = max(omega_direct_med, omega_ode)
            omega_source = "max(direct_ruler_omega, ode_inferred)"
            if abs(omega_direct_med - omega_ode) / max(omega_ode, 1e-6) > 0.25:
                warnings.append(
                    f"Direct ruler omega ({omega_direct_med:.2f} rad/s) differs >25% from ODE fit ({omega_ode:.2f} rad/s)"
                )
        else:
            omega_used = omega_ode
            omega_source = "1dof_pendulum_ode_fit"

        v_tip = omega_used * r_m
        ke_j = 0.5 * i_total_kgm2 * omega_used * omega_used

        f_bare, _ = _skull_impact_force(v_tip, m_arm_eff_kg, None)
        f_pad20, dx_pad20 = _skull_impact_force(v_tip, m_arm_eff_kg, PAD_STIFFNESS_20_N_PER_M)
        f_pad10, dx_pad10 = _skull_impact_force(v_tip, m_arm_eff_kg, PAD_STIFFNESS_10_N_PER_M)
        f_custom = None
        dx_custom = None
        if custom_pad_npm is not None:
            f_custom, dx_custom = _skull_impact_force(v_tip, m_arm_eff_kg, custom_pad_npm)

        if run["run_id"] == "run_a_open":
            open_v_ref = v_tip

        run_reports.append(
            {
                "run_id": run["run_id"],
                "label": run.get("label", run["run_id"]),
                "brake_mode": run["brake_mode"],
                "brake_resistance_ohm": run["brake_resistance_ohm"],
                "trial_count": len(trials),
                "dt_median_ms": round(dt_median_ms, 2),
                "dt_mean_ms": round(dt_mean_ms, 2),
                "dt_min_ms": round(dt_min_ms, 2),
                "omega_avg_rad_s": round(omega_avg, 3),
                "omega_const_acc_rad_s": round(omega_const_acc, 3),
                "omega_peak_rad_s": round(omega_used, 3),
                "omega_source": omega_source,
                "inferred_dry_fric_nm": round(ode["tau_fric_fit_nm"], 3),
                "inferred_visc_damping_nm_s_per_rad": round(ode["c_visc_fit_nm_s_per_rad"], 3),
                "inferred_resist_torque_nm": round(ode["tau_resist_peak_nm"], 3),
                "tip_velocity_m_s": round(v_tip, 3),
                "kinetic_energy_j": round(ke_j, 3),
                "bare_petg_impact_n": round(f_bare, 1),
                "bare_verdict": _classify_force(f_bare),
                "pad_20n_mm_impact_n": round(f_pad20, 1),
                "pad_20n_mm_compression_mm": round(dx_pad20, 2),
                "pad_20n_mm_verdict": _classify_force(f_pad20),
                "pad_10n_mm_impact_n": round(f_pad10, 1),
                "pad_10n_mm_compression_mm": round(dx_pad10, 2),
                "pad_10n_mm_verdict": _classify_force(f_pad10),
                "custom_pad_impact_n": round(f_custom, 1) if f_custom is not None else None,
                "custom_pad_compression_mm": round(dx_custom, 2) if dx_custom is not None else None,
                "scale_peak_force_median_n": round(statistics.median(scale_forces), 1) if scale_forces else None,
                "warnings": warnings,
            }
        )

    # Add relative braking reduction vs Run A open-circuit & H1A 2-DOF full-arm scaling
    for rr in run_reports:
        if open_v_ref and open_v_ref > 0.0:
            ratio = rr["tip_velocity_m_s"] / open_v_ref
            rr["speed_ratio_vs_open"] = round(ratio, 3)
            rr["speed_reduction_pct"] = round((1.0 - ratio) * 100.0, 1)
            # First-order velocity scaling against arm_tradeoff.py B0 baseline (704.0 N empty bare)
            proj_bare_empty = H1A_BASELINE_EMPTY_N * ratio
            pad20_scale = math.sqrt((1.0 / (1.0 / HEAD_STIFFNESS_N_PER_M + 1.0 / PAD_STIFFNESS_20_N_PER_M)) / HEAD_STIFFNESS_N_PER_M)
            proj_pad20_empty = proj_bare_empty * pad20_scale
            rr["projected_h1a_empty_bare_n"] = round(proj_bare_empty, 1)
            rr["projected_h1a_empty_pad20_n"] = round(proj_pad20_empty, 1)
            rr["projected_h1a_pad20_verdict"] = _classify_force(proj_pad20_empty)
        else:
            rr["speed_ratio_vs_open"] = None
            rr["speed_reduction_pct"] = None
            rr["projected_h1a_empty_bare_n"] = None
            rr["projected_h1a_empty_pad20_n"] = None
            rr["projected_h1a_pad20_verdict"] = None

    best_bare = min(run_reports, key=lambda x: x["bare_petg_impact_n"])
    best_pad20 = min(run_reports, key=lambda x: x["pad_20n_mm_impact_n"])
    if best_bare["bare_verdict"] == "PASS":
        overall = "PASS_BARE_SHORT_BRAKE"
        recommendation = (
            f"{best_bare['run_id']} achieves {best_bare['bare_petg_impact_n']} N bare "
            f"(< {ISO_HEAD_LIMIT_N * PASS_MARGIN_RATIO:.0f} N with >=20% margin)."
        )
    elif best_pad20["pad_20n_mm_verdict"] == "PASS":
        overall = "PASS_WITH_20NMM_PAD"
        recommendation = (
            f"{best_pad20['run_id']} with 20 N/mm EVA pad achieves {best_pad20['pad_20n_mm_impact_n']} N "
            f"(compression {best_pad20['pad_20n_mm_compression_mm']} mm); verify 300 g payload & pad bottom-out."
        )
    elif best_pad20["pad_20n_mm_verdict"] == "BORDERLINE":
        overall = "BORDERLINE_NEEDS_SOFTER_PAD_OR_SPRING"
        recommendation = (
            f"Best 20 N/mm padded drop ({best_pad20['run_id']}: {best_pad20['pad_20n_mm_impact_n']} N) "
            "is under 130 N with <20% margin; add 10 N/mm pad (>=15 mm stroke) + 0.8 N*m shoulder spring or adopt B3 EM brake."
        )
    else:
        overall = "FAIL_REQUIRES_MECHANICAL_BRAKE_B3"
        recommendation = (
            f"Even best braked run ({best_pad20['run_id']}: {best_pad20['pad_20n_mm_impact_n']} N padded) "
            f">= {ISO_HEAD_LIMIT_N:.0f} N ceiling; adopt B3 fail-safe electromagnetic brake or reduce forearm mass."
        )

    return {
        "schema": "rwc.stage0a_drop_analysis.v1",
        "data_provenance": (
            "SYNTHETIC_DEMO_NOT_REAL_HARDWARE"
            if doc.get("status") == "synthetic_demo"
            else "MEASURED_BENCH_LOG"
        ),
        "sense_py_parity": parity,
        "iso_head_limit_n": ISO_HEAD_LIMIT_N,
        "pass_margin_threshold_n": round(ISO_HEAD_LIMIT_N * PASS_MARGIN_RATIO, 1),
        "rig_derived": {
            "lever_radius_m": round(r_m, 4),
            "payload_mass_kg": round(m_pay_kg, 4),
            "lever_inertia_kgm2": round(i_arm_kgm2, 6),
            "payload_inertia_kgm2": round(i_payload_kgm2, 6),
            "rotor_inertia_kgm2": round(i_rotor, 6),
            "total_inertia_kgm2": round(i_total_kgm2, 6),
            "gravity_moment_kgm": round(m_grav_kgm, 5),
            "gravity_torque_horiz_nm": round(m_grav_kgm * G, 3),
            "effective_tip_mass_kg": round(m_arm_eff_kg, 4),
            "static_backdrive_fric_nm": static_fric_nm,
        },
        "runs": run_reports,
        "overall_verdict": overall,
        "recommendation": recommendation,
    }


def build_synthetic_demo_log() -> dict[str, Any]:
    """Generate a deterministic, explicitly labeled synthetic demo log from 1-DOF physics (NOT bench data)."""
    base = json.loads(TEMPLATE_JSON.read_text(encoding="utf-8"))
    base["status"] = "synthetic_demo"
    base["honesty_notice"] = (
        "SYNTHETIC PHYSICS DEMO ONLY — generated offline from 1-DOF pendulum equations to verify "
        "analyze_drop_test.py pipeline. Zero physical hardware measured."
    )
    base["pre_checks"]["spdt_bbm_verified"] = True
    base["pre_checks"]["psu_disconnected_before_brake"] = True
    base["pre_checks"]["static_backdrive_pull_n"] = 0.80

    rig = base["rig_config"]
    r_m = float(rig["lever_radius_mm"]) * 1e-3
    m_arm = float(rig["lever_self_mass_g"]) * 1e-3
    com_arm = float(rig["lever_self_com_mm"]) * 1e-3
    m_pay = float(rig["payload_mass_g"]) * 1e-3
    theta = float(rig["drop_angle_deg"]) * DEG
    fps = float(rig["camera_fps"])
    omega_diode = _diode_omega_thresh(
        str(rig.get("servo_model", "ST3215")),
        float(rig.get("servo_voltage_v", 12.0)),
    )
    i_tot = m_arm * (com_arm * com_arm + r_m * r_m / 12.0) + m_pay * r_m * r_m + ASSUMED_ROTOR_KGM2
    m_grav = m_arm * com_arm + m_pay * r_m

    # Hypothetical diode-threshold dynamic-braking damping c_visc (N*m*s/rad) over base 0.20 N*m dry friction
    # solely to exercise the full analyzer & FAIL/BORDERLINE/PASS verdict pipeline offline.
    demo_damping = {
        "run_a_open": 0.00,      # open-circuit free drop (0.20 N*m dry friction only)
        "run_b_short_0r0": 0.42, # strong direct short dynamic braking (below ideal 0.624 due to wire/gear loss)
        "run_c_res_0r5": 0.28,   # moderate 0.5 Ohm dump-resistor braking
        "run_d_res_1r0": 0.16,   # medium 1.0 Ohm dump-resistor braking
        "run_e_res_2r2": 0.06,   # light 2.2 Ohm dump-resistor braking (exercises BORDERLINE band)
    }
    for run in base["runs"]:
        c_visc = demo_damping[run["run_id"]]
        t_s, _, _ = _integrate_1dof_drop(
            i_tot, m_grav, theta, ASSUMED_FRIC_NM, c_visc, omega_diode
        )
        assert t_s is not None
        frames = round(t_s * fps)
        run["trials"] = [
            {"trial_id": 1, "frame_start": 100, "frame_end": 100 + frames - 1, "dt_ms": None, "terminal_omega_rad_s": None, "scale_peak_force_n": None, "servo_temp_c": None, "notes": "synthetic"},
            {"trial_id": 2, "frame_start": 100, "frame_end": 100 + frames, "dt_ms": None, "terminal_omega_rad_s": None, "scale_peak_force_n": None, "servo_temp_c": None, "notes": "synthetic"},
            {"trial_id": 3, "frame_start": 100, "frame_end": 100 + frames + 1, "dt_ms": None, "terminal_omega_rad_s": None, "scale_peak_force_n": None, "servo_temp_c": None, "notes": "synthetic"},
        ]
    return base


def _run_template_check() -> dict[str, Any]:
    parity = _verify_sense_py_parity()
    tpl = json.loads(TEMPLATE_JSON.read_text(encoding="utf-8"))
    tpl_errs = validate_log_schema(tpl, expect_template=True)

    # Negative guard 1: status='measured' with empty trials MUST be rejected (even with --allow-partial)!
    bad = json.loads(TEMPLATE_JSON.read_text(encoding="utf-8"))
    bad["status"] = "measured"
    bad["pre_checks"]["spdt_bbm_verified"] = True
    bad["pre_checks"]["psu_disconnected_before_brake"] = True
    guard_empty_strict = len(validate_log_schema(bad, expect_template=False, allow_partial=False)) > 0
    guard_empty_partial = len(validate_log_schema(bad, expect_template=False, allow_partial=True)) > 0

    # Negative guard 2: non-positive dt_ms alongside valid frames MUST be rejected!
    bad_dt_zero = build_synthetic_demo_log()
    bad_dt_zero["runs"][0]["trials"][0]["dt_ms"] = 0.0
    bad_dt_neg = build_synthetic_demo_log()
    bad_dt_neg["runs"][0]["trials"][0]["dt_ms"] = -5.0
    guard_nonpos_dt = (
        len(validate_log_schema(bad_dt_zero, expect_template=False)) > 0
        and len(validate_log_schema(bad_dt_neg, expect_template=False)) > 0
    )

    # Negative guard 3: malformed or half-populated frames alongside valid dt_ms MUST be rejected!
    bad_frames_rev = build_synthetic_demo_log()
    bad_frames_rev["runs"][0]["trials"][0]["dt_ms"] = 500.0
    bad_frames_rev["runs"][0]["trials"][0]["frame_start"] = 200
    bad_frames_rev["runs"][0]["trials"][0]["frame_end"] = 150
    bad_frames_half = build_synthetic_demo_log()
    bad_frames_half["runs"][0]["trials"][0]["dt_ms"] = 500.0
    bad_frames_half["runs"][0]["trials"][0]["frame_end"] = None
    guard_bad_frames = (
        len(validate_log_schema(bad_frames_rev, expect_template=False)) > 0
        and len(validate_log_schema(bad_frames_half, expect_template=False)) > 0
    )

    guard_ok = guard_empty_strict and guard_empty_partial and guard_nonpos_dt and guard_bad_frames
    guard_errs: list[str] = []
    if not guard_empty_strict:
        guard_errs.append("Guard failed to reject empty measured log (strict)")
    if not guard_empty_partial:
        guard_errs.append("Guard failed to reject empty measured log (--allow-partial)")
    if not guard_nonpos_dt:
        guard_errs.append("Guard failed to reject dt_ms <= 0 with valid frames")
    if not guard_bad_frames:
        guard_errs.append("Guard failed to reject malformed/partial frames with valid dt_ms")

    ok = (len(tpl_errs) == 0) and guard_ok
    return {
        "ok": ok,
        "template_file": str(TEMPLATE_JSON.relative_to(REPO_ROOT)),
        "schema": tpl.get("schema"),
        "status": tpl.get("status"),
        "canonical_runs": len(tpl.get("runs", [])),
        "sense_py_parity": parity,
        "empty_measured_guard_rejected": guard_empty_strict and guard_empty_partial,
        "nonpositive_dt_guard_rejected": guard_nonpos_dt,
        "malformed_frames_guard_rejected": guard_bad_frames,
        "errors": tpl_errs + guard_errs,
    }


def _print_human_report(rep: dict[str, Any]) -> None:
    print(f"Stage-0A Drop & Brake Analysis [{rep['data_provenance']}]")
    rd = rep["rig_derived"]
    print(
        f"  Rig: R={rd['lever_radius_m']*1000:.1f} mm, payload={rd['payload_mass_kg']*1000:.0f} g, "
        f"I_tot={rd['total_inertia_kgm2']:.5f} kg*m^2, tau_horiz={rd['gravity_torque_horiz_nm']:.3f} N*m, "
        f"m_eff_tip={rd['effective_tip_mass_kg']:.3f} kg"
    )
    print(
        f"  ISO/TS 15066 skull ceiling: {rep['iso_head_limit_n']:.0f} N "
        f"(PASS < {rep['pass_margin_threshold_n']:.0f} N, BORDERLINE < {rep['iso_head_limit_n']:.0f} N, FAIL >= {rep['iso_head_limit_n']:.0f} N)"
    )
    print()
    hdr = f"{'Run':<16s} {'dt(ms)':>7s} {'w_pk':>6s} {'v_tip':>6s} {'KE(J)':>6s} {'tau_r':>6s} {'Bare(N)':>8s} {'Pad20(N)':>9s} {'Pad10(N)':>9s} {'Verdict(Pad20)':>14s}"
    print(hdr)
    print("-" * len(hdr))
    for r in rep["runs"]:
        print(
            f"{r['run_id']:<16s} {r['dt_median_ms']:7.1f} {r['omega_peak_rad_s']:6.2f} "
            f"{r['tip_velocity_m_s']:6.2f} {r['kinetic_energy_j']:6.3f} {r['inferred_resist_torque_nm']:6.3f} "
            f"{r['bare_petg_impact_n']:8.1f} {r['pad_20n_mm_impact_n']:9.1f} {r['pad_10n_mm_impact_n']:9.1f} "
            f"{r['pad_20n_mm_verdict']:>14s}"
        )
    print()
    print(f"Overall Verdict: {rep['overall_verdict']}")
    print(f"Recommendation : {rep['recommendation']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log_file", nargs="?", type=Path, default=None, help="Path to recorded Stage-0A drop log JSON")
    parser.add_argument("--template-check", action="store_true", help="Validate bench_log_template.json schema & guards")
    parser.add_argument("--synthetic-demo", action="store_true", help="Run deterministic synthetic 1-DOF demo (NOT bench data)")
    parser.add_argument("--allow-partial", action="store_true", help="Allow < 3 trials per run when analyzing partial bench logs")
    parser.add_argument("--json", action="store_true", help="Emit deterministic JSON report")
    args = parser.parse_args(argv)

    modes = sum(bool(x) for x in (args.template_check, args.synthetic_demo, args.log_file is not None))
    if modes != 1:
        parser.error("Specify exactly one of: --template-check, --synthetic-demo, or <log_file>")

    if args.template_check:
        res = _run_template_check()
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            st = "PASS" if res["ok"] else "FAIL"
            print(
                f"analyze_drop_test --template-check [{st}]: {res['template_file']} "
                f"(schema={res['schema']}, runs={res['canonical_runs']}, "
                f"sense_py={res['sense_py_parity'].get('parity')}, "
                f"empty_measured_guard_rejected={res['empty_measured_guard_rejected']})"
            )
            for e in res["errors"]:
                print(f"  ERROR: {e}", file=sys.stderr)
        return 0 if res["ok"] else 1

    if args.synthetic_demo:
        doc = build_synthetic_demo_log()
    else:
        assert args.log_file is not None
        doc = json.loads(args.log_file.read_text(encoding="utf-8"))

    rep = analyze_drop_log(doc, allow_partial=args.allow_partial)
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        _print_human_report(rep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
