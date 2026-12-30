#!/usr/bin/env python3
"""Deterministic Klipper (`printer.cfg`) & Moonraker (`moonraker.conf`) generator for RWC Fab-0.

Generates ready-to-audit, 100% open-source printer firmware & local API configurations
strictly governed by `hardware/fab-0/fab0_spec.json`:
  - CoreXY kinematics with exact `220x220x220 mm` bounds & centered `[safe_z_home]`
  - Fail-closed DC electrical safety ceiling (`<= 48V` DC, nominal `24V`)
  - Thermal caps (`extruder max_temp <= 260C`, `heater_bed max_temp <= 100C`)
  - Mandatory `[verify_heater extruder]` and `[verify_heater heater_bed]` thermal-runaway guards
  - Local-only Moonraker trusted LAN/loopback ACL, native local MJPEG chamber stream,
    and zero cloud telemetry / zero vendor lock-in.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import secrets
import sys
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_SPEC_PATH = HERE / "fab0_spec.json"

MAX_ALLOWED_VOLTAGE_V = 48.0
MAX_ALLOWED_NOZZLE_TEMP_C = 260.0
MAX_ALLOWED_BED_TEMP_C = 100.0


def _atomic_write_text(path: pathlib.Path, content: str) -> bytes:
    if path.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode("utf-8")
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
    return data


def validate_spec_safety(spec: dict[str, Any]) -> dict[str, Any]:
    """Fail-closed validation of electrical, kinematic, and thermal safety bounds."""
    kinematics = str(spec.get("kinematics", "")).strip().lower()
    if kinematics != "corexy":
        raise ValueError(f"Unsupported kinematics '{kinematics}'; RWC Fab-0 requires 'corexy'")

    vol = spec.get("build_volume_mm")
    if not isinstance(vol, list) or len(vol) != 3 or any(float(v) <= 0 for v in vol):
        raise ValueError(f"Invalid build_volume_mm: {vol!r}")
    bx, by, bz = (int(round(float(v))) for v in vol)

    power_v = float(spec.get("power_supply_v", 999))
    safety = spec.get("safety_limits") or {}
    max_v = float(safety.get("max_voltage_v", 999))
    if power_v <= 0 or power_v > MAX_ALLOWED_VOLTAGE_V:
        raise ValueError(
            f"power_supply_v={power_v}V violates <={MAX_ALLOWED_VOLTAGE_V}V DC safety envelope"
        )
    if max_v <= 0 or max_v > MAX_ALLOWED_VOLTAGE_V or power_v > max_v:
        raise ValueError(
            f"safety_limits.max_voltage_v={max_v}V invalid for power_supply_v={power_v}V"
        )
    if safety.get("mains_ac_on_moving_gantry", True) is not False:
        raise ValueError("mains_ac_on_moving_gantry must be explicitly false")

    max_nozzle = int(round(float(safety.get("max_nozzle_temp_c", 999))))
    max_bed = int(round(float(safety.get("max_bed_temp_c", 999))))
    gain_time_s = int(round(float(safety.get("thermal_runaway_check_gain_time_s", 0))))

    if max_nozzle <= 0 or max_nozzle > MAX_ALLOWED_NOZZLE_TEMP_C:
        raise ValueError(
            f"max_nozzle_temp_c={max_nozzle}C exceeds safety ceiling {int(MAX_ALLOWED_NOZZLE_TEMP_C)}C"
        )
    if max_bed <= 0 or max_bed > MAX_ALLOWED_BED_TEMP_C:
        raise ValueError(
            f"max_bed_temp_c={max_bed}C exceeds safety ceiling {int(MAX_ALLOWED_BED_TEMP_C)}C"
        )
    if gain_time_s <= 0 or gain_time_s > 60:
        raise ValueError(
            f"thermal_runaway_check_gain_time_s={gain_time_s}s must be within (0, 60]"
        )

    return {
        "printer_id": str(spec.get("printer_id", "RWC-FAB-0")),
        "version": str(spec.get("version", "0.1.0")),
        "kinematics": kinematics,
        "build_volume_mm": [bx, by, bz],
        "power_supply_v": int(round(power_v)),
        "max_nozzle_temp_c": max_nozzle,
        "max_bed_temp_c": max_bed,
        "thermal_runaway_check_gain_time_s": gain_time_s,
    }


def render_printer_cfg(spec: dict[str, Any]) -> str:
    """Render deterministic Klipper `printer.cfg` text from validated Fab-0 spec."""
    cfg = validate_spec_safety(spec)
    bx, by, bz = cfg["build_volume_mm"]
    home_x = round(bx / 2.0, 1)
    home_y = round(by / 2.0, 1)
    max_nozzle = cfg["max_nozzle_temp_c"]
    max_bed = cfg["max_bed_temp_c"]
    gain_s = cfg["thermal_runaway_check_gain_time_s"]

    return (
        f"# ============================================================================\n"
        f"# {cfg['printer_id']} Open-Source CoreXY 3D Printer — Klipper printer.cfg\n"
        f"# Spec Version: {cfg['version']} | Build Volume: {bx}x{by}x{bz} mm\n"
        f"# Safety Envelope: {cfg['power_supply_v']}V DC only (<=48V, zero mains AC on gantry)\n"
        f"# Thermal Caps: Nozzle <= {max_nozzle}C | Bed <= {max_bed}C | Gain Check: {gain_s}s\n"
        f"# Pin map targets open RP2040/STM32 4-driver boards (SKR Pico class); audit\n"
        f"# pin assignments and replace [mcu] serial before first bench power-on.\n"
        f"# ============================================================================\n\n"
        f"[mcu]\n"
        f"# Replace with output of `ls /dev/serial/by-id/*` after flashing Klipper MCU:\n"
        f"serial: /dev/serial/by-id/usb-Klipper_rp2040_REPLACE_WITH_ACTUAL_SERIAL-if00\n"
        f"restart_method: command\n\n"
        f"[printer]\n"
        f"kinematics: {cfg['kinematics']}\n"
        f"max_velocity: 250\n"
        f"max_accel: 3000\n"
        f"max_z_velocity: 12\n"
        f"max_z_accel: 100\n"
        f"square_corner_velocity: 5.0\n\n"
        f"[stepper_x]\n"
        f"step_pin: gpio11\n"
        f"dir_pin: !gpio10\n"
        f"enable_pin: !gpio12\n"
        f"microsteps: 16\n"
        f"rotation_distance: 40\n"
        f"endstop_pin: ^gpio4\n"
        f"position_endstop: 0\n"
        f"position_min: 0\n"
        f"position_max: {bx}\n"
        f"homing_speed: 50\n"
        f"homing_retract_dist: 5\n\n"
        f"[tmc2209 stepper_x]\n"
        f"uart_pin: gpio9\n"
        f"tx_pin: gpio8\n"
        f"uart_address: 0\n"
        f"run_current: 0.800\n"
        f"stealthchop_threshold: 0\n\n"
        f"[stepper_y]\n"
        f"step_pin: gpio6\n"
        f"dir_pin: !gpio5\n"
        f"enable_pin: !gpio7\n"
        f"microsteps: 16\n"
        f"rotation_distance: 40\n"
        f"endstop_pin: ^gpio3\n"
        f"position_endstop: 0\n"
        f"position_min: 0\n"
        f"position_max: {by}\n"
        f"homing_speed: 50\n"
        f"homing_retract_dist: 5\n\n"
        f"[tmc2209 stepper_y]\n"
        f"uart_pin: gpio9\n"
        f"tx_pin: gpio8\n"
        f"uart_address: 2\n"
        f"run_current: 0.800\n"
        f"stealthchop_threshold: 0\n\n"
        f"[stepper_z]\n"
        f"step_pin: gpio19\n"
        f"dir_pin: gpio28\n"
        f"enable_pin: !gpio2\n"
        f"microsteps: 16\n"
        f"rotation_distance: 8\n"
        f"endstop_pin: probe:z_virtual_endstop\n"
        f"position_min: 0\n"
        f"position_max: {bz}\n"
        f"homing_speed: 8\n"
        f"second_homing_speed: 3\n\n"
        f"[tmc2209 stepper_z]\n"
        f"uart_pin: gpio9\n"
        f"tx_pin: gpio8\n"
        f"uart_address: 1\n"
        f"run_current: 0.650\n"
        f"stealthchop_threshold: 999999\n\n"
        f"[probe]\n"
        f"pin: ^gpio25\n"
        f"x_offset: 0.0\n"
        f"y_offset: 24.0\n"
        f"z_offset: 1.200\n"
        f"speed: 5.0\n"
        f"samples: 2\n"
        f"samples_tolerance: 0.025\n\n"
        f"[safe_z_home]\n"
        f"home_xy_position: {home_x}, {home_y}\n"
        f"speed: 60.0\n"
        f"z_hop: 10.0\n"
        f"z_hop_speed: 8.0\n\n"
        f"[extruder]\n"
        f"step_pin: gpio14\n"
        f"dir_pin: !gpio13\n"
        f"enable_pin: !gpio15\n"
        f"microsteps: 16\n"
        f"rotation_distance: 7.71\n"
        f"nozzle_diameter: 0.400\n"
        f"filament_diameter: 1.750\n"
        f"heater_pin: gpio23\n"
        f"sensor_type: Generic 3950\n"
        f"sensor_pin: gpio27\n"
        f"control: pid\n"
        f"pid_Kp: 21.527\n"
        f"pid_Ki: 1.063\n"
        f"pid_Kd: 108.982\n"
        f"min_temp: 0\n"
        f"max_temp: {max_nozzle}\n"
        f"min_extrude_temp: 170\n"
        f"max_extrude_only_distance: 100.0\n\n"
        f"[tmc2209 extruder]\n"
        f"uart_pin: gpio9\n"
        f"tx_pin: gpio8\n"
        f"uart_address: 3\n"
        f"run_current: 0.550\n"
        f"stealthchop_threshold: 0\n\n"
        f"[verify_heater extruder]\n"
        f"max_error: 120\n"
        f"check_gain_time: {gain_s}\n"
        f"hysteresis: 5\n"
        f"heating_gain: 2\n\n"
        f"[heater_bed]\n"
        f"heater_pin: gpio21\n"
        f"sensor_type: Generic 3950\n"
        f"sensor_pin: gpio26\n"
        f"control: pid\n"
        f"pid_Kp: 54.027\n"
        f"pid_Ki: 0.770\n"
        f"pid_Kd: 948.182\n"
        f"min_temp: 0\n"
        f"max_temp: {max_bed}\n"
        f"max_power: 1.0\n\n"
        f"[verify_heater heater_bed]\n"
        f"max_error: 120\n"
        f"check_gain_time: {gain_s}\n"
        f"hysteresis: 5\n"
        f"heating_gain: 2\n\n"
        f"[fan]\n"
        f"pin: gpio17\n\n"
        f"[heater_fan hotend_fan]\n"
        f"pin: gpio18\n"
        f"heater: extruder\n"
        f"heater_temp: 50.0\n\n"
        f"[idle_timeout]\n"
        f"timeout: 600\n\n"
        f"[virtual_sdcard]\n"
        f"path: ~/printer_data/gcodes\n\n"
        f"[pause_resume]\n\n"
        f"[display_status]\n\n"
        f"[gcode_macro EMERGENCY_COOLDOWN]\n"
        f"description: Immediately cut all 24V heaters and disable steppers\n"
        f"gcode:\n"
        f"    TURN_OFF_HEATERS\n"
        f"    M106 S0\n"
        f"    M84\n"
    )


def render_moonraker_conf(spec: dict[str, Any]) -> str:
    """Render deterministic local-only Moonraker `moonraker.conf` with MJPEG webcam."""
    cfg = validate_spec_safety(spec)
    return (
        f"# ============================================================================\n"
        f"# {cfg['printer_id']} Moonraker Local API Configuration\n"
        f"# Spec Version: {cfg['version']} | Policy: Loopback/LAN Only | Zero Cloud Telemetry\n"
        f"# ============================================================================\n\n"
        f"[server]\n"
        f"host: 0.0.0.0\n"
        f"port: 7125\n"
        f"klippy_uds_address: ~/printer_data/comms/klippy.sock\n"
        f"max_upload_size: 1024\n\n"
        f"[file_manager]\n"
        f"enable_object_processing: True\n\n"
        f"[authorization]\n"
        f"force_logins: False\n"
        f"trusted_clients:\n"
        f"    127.0.0.0/8\n"
        f"    ::1/128\n"
        f"    10.0.0.0/8\n"
        f"    172.16.0.0/12\n"
        f"    192.168.0.0/16\n"
        f"    FE80::/10\n"
        f"cors_domains:\n"
        f"    http://localhost:*\n"
        f"    http://127.0.0.1:*\n"
        f"    http://*.local\n\n"
        f"[history]\n\n"
        f"[octoprint_compat]\n\n"
        f"[webcam fab0_chamber]\n"
        f"location: printer\n"
        f"service: mjpegstreamer-adaptive\n"
        f"stream_url: http://127.0.0.1:8080/webcam/?action=stream\n"
        f"snapshot_url: http://127.0.0.1:8080/webcam/?action=snapshot\n"
        f"target_fps: 15\n"
        f"target_fps_idle: 5\n"
        f"flip_horizontal: False\n"
        f"flip_vertical: False\n"
        f"rotation: 0\n"
    )


def generate_klipper_configs(
    out_dir: pathlib.Path,
    *,
    spec_path: pathlib.Path = DEFAULT_SPEC_PATH,
) -> dict[str, Any]:
    """Generate deterministic `printer.cfg` and `moonraker.conf` into `out_dir`."""
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    validated = validate_spec_safety(spec)
    printer_cfg_text = render_printer_cfg(spec)
    moonraker_conf_text = render_moonraker_conf(spec)

    out_dir.mkdir(parents=True, exist_ok=True)
    printer_cfg_path = out_dir / "printer.cfg"
    moonraker_conf_path = out_dir / "moonraker.conf"
    printer_bytes = _atomic_write_text(printer_cfg_path, printer_cfg_text)
    moonraker_bytes = _atomic_write_text(moonraker_conf_path, moonraker_conf_text)

    return {
        "ok": True,
        "printer_id": validated["printer_id"],
        "spec_version": validated["version"],
        "safety_summary": {
            "kinematics": validated["kinematics"],
            "build_volume_mm": validated["build_volume_mm"],
            "power_supply_v": validated["power_supply_v"],
            "max_nozzle_temp_c": validated["max_nozzle_temp_c"],
            "max_bed_temp_c": validated["max_bed_temp_c"],
            "thermal_runaway_check_gain_time_s": validated["thermal_runaway_check_gain_time_s"],
        },
        "files": {
            "printer.cfg": {
                "path": printer_cfg_path.name,
                "bytes": len(printer_bytes),
                "sha256": hashlib.sha256(printer_bytes).hexdigest(),
            },
            "moonraker.conf": {
                "path": moonraker_conf_path.name,
                "bytes": len(moonraker_bytes),
                "sha256": hashlib.sha256(moonraker_bytes).hexdigest(),
            },
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate deterministic Klipper printer.cfg and Moonraker moonraker.conf for RWC Fab-0."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        required=True,
        help="Output directory for printer.cfg and moonraker.conf",
    )
    parser.add_argument(
        "--spec",
        type=pathlib.Path,
        default=DEFAULT_SPEC_PATH,
        help="Path to fab0_spec.json",
    )
    args = parser.parse_args(argv)
    report = generate_klipper_configs(args.out_dir, spec_path=args.spec)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
