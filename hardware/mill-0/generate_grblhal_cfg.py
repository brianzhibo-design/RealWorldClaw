#!/usr/bin/env python3
"""Deterministic grblHAL safety settings & machining profiles generator for RWC Mill-0.

Generates ready-to-audit, 100% open-source CNC motion & feeds-and-speeds profiles
strictly governed by `hardware/mill-0/mill0_spec.json`:
  1. `grblhal_mill0.settings`:
     - Soft limits (`$20=1`), hard limits (`$21=1`), homing enabled (`$22=1`)
     - Spindle RPM ceiling (`$30=12000`), laser mode disabled (`$32=0`)
     - Exact work-envelope travel limits (`$130=180.000`, `$131=150.000`, `$132=65.000`)
     - Hardware E-STOP (bit 0, NC) & enclosure safety door interlock (bit 3, NC) via `$14=9`
     - Feed-rate ceilings (`$110=1500.000`, `$111=1500.000`, `$112=400.000`)
     - Tool-length Z-probe (`G38.2`) active-low configuration (`$6=1`)
  2. `pcb_isolation_profile.json`:
     - Safe feeds-and-speeds for single/double-sided FR4 copper-clad prototype PCBs
       (including RWC Node-0 54x38mm 2-layer PCB) with G38.2 height-map auto-leveling.
  3. `alu_6061_profile.json`:
     - Safe feeds-and-speeds for 6061-T6 aluminum milling (including RWC Node-0 64x46x28mm
       servo bracket) using single-flute carbide endmills, helical entry, and chip clearing.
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
DEFAULT_SPEC_PATH = HERE / "mill0_spec.json"

MAX_ALLOWED_VOLTAGE_V = 48.0
MAX_ALLOWED_SPINDLE_RPM = 12000
MAX_ALLOWED_FEED_MM_MIN = 1500.0
MAX_ALLOWED_Z_FEED_MM_MIN = 500.0

# grblHAL $14 control pin invert mask: bit 0 = Reset/E-STOP (NC), bit 3 = Safety Door (NC)
GRBLHAL_ESTOP_AND_DOOR_MASK = (1 << 0) | (1 << 3)  # 9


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


def validate_mill0_safety(spec: dict[str, Any]) -> dict[str, Any]:
    """Fail-closed electrical, mechanical, firmware, and motion safety validation."""
    firmware = str(spec.get("firmware", "")).strip()
    if firmware != "grblHAL":
        raise ValueError(f"Unsupported firmware {firmware!r}; RWC Mill-0 requires 'grblHAL'")

    env = spec.get("work_envelope_mm")
    if not isinstance(env, list) or len(env) != 3 or any(float(v) <= 0 for v in env):
        raise ValueError(f"Invalid work_envelope_mm: {env!r}")
    ex, ey, ez = (float(v) for v in env)

    power_v = float(spec.get("power_supply_v", 999.0))
    spindle_v = float(spec.get("spindle_max_voltage_v", 999.0))
    safety = spec.get("safety_limits") or {}
    max_v = float(safety.get("max_voltage_v", 999.0))

    if power_v <= 0.0 or power_v > MAX_ALLOWED_VOLTAGE_V:
        raise ValueError(
            f"power_supply_v={power_v}V violates <={MAX_ALLOWED_VOLTAGE_V}V DC safety envelope"
        )
    if spindle_v <= 0.0 or spindle_v > MAX_ALLOWED_VOLTAGE_V:
        raise ValueError(
            f"spindle_max_voltage_v={spindle_v}V violates <={MAX_ALLOWED_VOLTAGE_V}V DC safety envelope"
        )
    if max_v <= 0.0 or max_v > MAX_ALLOWED_VOLTAGE_V or max(power_v, spindle_v) > max_v:
        raise ValueError(
            f"safety_limits.max_voltage_v={max_v}V invalid for logic={power_v}V, spindle={spindle_v}V"
        )
    if safety.get("mains_ac_spindle_allowed", True) is not False:
        raise ValueError("safety_limits.mains_ac_spindle_allowed must be explicitly false")

    spindle_cfg = spec.get("spindle") or {}
    if spindle_cfg.get("mains_ac_spindle_forbidden", False) is not True:
        raise ValueError("spindle.mains_ac_spindle_forbidden must be explicitly true")

    max_rpm = int(round(float(safety.get("max_spindle_rpm", 0))))
    if max_rpm <= 0 or max_rpm > MAX_ALLOWED_SPINDLE_RPM:
        raise ValueError(
            f"max_spindle_rpm={max_rpm} violates safety ceiling (0, {MAX_ALLOWED_SPINDLE_RPM}]"
        )

    max_feed = float(safety.get("max_feed_mm_min", 0.0))
    if max_feed <= 0.0 or max_feed > MAX_ALLOWED_FEED_MM_MIN:
        raise ValueError(
            f"max_feed_mm_min={max_feed} violates safety ceiling (0, {MAX_ALLOWED_FEED_MM_MIN}]"
        )

    max_z_feed = float(safety.get("max_z_feed_mm_min", 400.0))
    if max_z_feed <= 0.0 or max_z_feed > min(max_feed, MAX_ALLOWED_Z_FEED_MM_MIN):
        raise ValueError(
            f"max_z_feed_mm_min={max_z_feed} violates safety ceiling (0, {min(max_feed, MAX_ALLOWED_Z_FEED_MM_MIN)}]"
        )

    if safety.get("require_enclosure_interlock") is not True:
        raise ValueError("safety_limits.require_enclosure_interlock must be explicitly true")
    if safety.get("require_soft_limits", True) is not True:
        raise ValueError("safety_limits.require_soft_limits must be true")
    if safety.get("require_hard_limits", True) is not True:
        raise ValueError("safety_limits.require_hard_limits must be true")
    if safety.get("require_homing_cycle", True) is not True:
        raise ValueError("safety_limits.require_homing_cycle must be true")
    if safety.get("require_hardware_estop", True) is not True:
        raise ValueError("safety_limits.require_hardware_estop must be true")

    structure = spec.get("structure") or {}
    steppers = structure.get("steppers") or {}
    steps_per_mm = float(steppers.get("steps_per_mm", 800.0))
    if steps_per_mm <= 0.0:
        raise ValueError(f"Invalid steps_per_mm: {steps_per_mm}")

    return {
        "machine_id": str(spec.get("machine_id", "RWC-MILL-0")),
        "version": str(spec.get("version", "0.1.0")),
        "firmware": firmware,
        "work_envelope_mm": [round(ex, 3), round(ey, 3), round(ez, 3)],
        "power_supply_v": int(round(power_v)),
        "spindle_max_voltage_v": int(round(spindle_v)),
        "max_spindle_rpm": max_rpm,
        "max_feed_mm_min": round(max_feed, 3),
        "max_z_feed_mm_min": round(max_z_feed, 3),
        "steps_per_mm": round(steps_per_mm, 3),
        "control_invert_mask": GRBLHAL_ESTOP_AND_DOOR_MASK,
    }


def render_grblhal_settings(spec: dict[str, Any]) -> str:
    """Render deterministic safety-interlocked grblHAL `grblhal_mill0.settings` file."""
    cfg = validate_mill0_safety(spec)
    ex, ey, ez = cfg["work_envelope_mm"]
    rpm_max = cfg["max_spindle_rpm"]
    feed_xy = cfg["max_feed_mm_min"]
    feed_z = cfg["max_z_feed_mm_min"]
    spm = cfg["steps_per_mm"]
    ctrl_mask = cfg["control_invert_mask"]

    return (
        f"# ============================================================================\n"
        f"# {cfg['machine_id']} Open-Source Desktop Mini-CNC — grblHAL Settings\n"
        f"# Spec Version: {cfg['version']} | Firmware: {cfg['firmware']} (RP2040 / STM32 / ESP32)\n"
        f"# Work Envelope: {ex:.1f} x {ey:.1f} x {ez:.1f} mm\n"
        f"# Safety Envelope: {cfg['power_supply_v']}V DC Logic / <= {cfg['spindle_max_voltage_v']}V DC BLDC Spindle (Zero Mains AC)\n"
        f"# Safety Interlocks: Soft Limits ($20=1), Hard Limits ($21=1), Homing ($22=1),\n"
        f"#   NC Hardware E-STOP (bit 0) + NC Enclosure Safety Door (bit 3) => $14={ctrl_mask}\n"
        f"# Spindle Ceiling: $30={rpm_max} RPM | Feed Ceiling: XY <= {feed_xy:.0f} mm/min, Z <= {feed_z:.0f} mm/min\n"
        f"# Tool-Length Z-Probe: G38.2 active-low ($6=1) | Zero Proprietary Software\n"
        f"# ============================================================================\n"
        f"$0=10\n"
        f"$1=255\n"
        f"$2=0\n"
        f"$3=0\n"
        f"$4=0\n"
        f"$5=7\n"
        f"$6=1\n"
        f"$10=511\n"
        f"$11=0.010\n"
        f"$12=0.002\n"
        f"$13=0\n"
        f"$14={ctrl_mask}\n"
        f"$20=1\n"
        f"$21=1\n"
        f"$22=1\n"
        f"$23=0\n"
        f"$24=50.000\n"
        f"$25=400.000\n"
        f"$26=250\n"
        f"$27=2.000\n"
        f"$30={rpm_max}\n"
        f"$31=1000\n"
        f"$32=0\n"
        f"$100={spm:.3f}\n"
        f"$101={spm:.3f}\n"
        f"$102={spm:.3f}\n"
        f"$110={feed_xy:.3f}\n"
        f"$111={feed_xy:.3f}\n"
        f"$112={feed_z:.3f}\n"
        f"$120=150.000\n"
        f"$121=150.000\n"
        f"$122=80.000\n"
        f"$130={ex:.3f}\n"
        f"$131={ey:.3f}\n"
        f"$132={ez:.3f}\n"
        f"$341=0\n"
        f"$384=0\n"
    )


def build_pcb_isolation_profile(spec: dict[str, Any]) -> dict[str, Any]:
    """Build deterministic safe FR4 PCB isolation-milling feeds-and-speeds profile."""
    cfg = validate_mill0_safety(spec)
    rpm_iso = min(12000, cfg["max_spindle_rpm"])
    rpm_cutout = min(11000, cfg["max_spindle_rpm"])
    feed_iso = min(180.0, cfg["max_feed_mm_min"])
    feed_cutout = min(140.0, cfg["max_feed_mm_min"])
    plunge_iso = min(45.0, cfg["max_z_feed_mm_min"])
    plunge_drill = min(90.0, cfg["max_z_feed_mm_min"])

    return {
        "schema": "rwc.cnc_machining_profile.v1",
        "profile_id": "mill0_pcb_isolation_fr4",
        "machine_id": cfg["machine_id"],
        "spec_version": cfg["version"],
        "firmware": cfg["firmware"],
        "material": "FR4_copper_clad_1oz_1.6mm",
        "target_reference_job": "RWC Node-0 54x38mm 2-layer prototype PCB",
        "work_envelope_mm": cfg["work_envelope_mm"],
        "safety_gates": {
            "enclosure_interlock_required": True,
            "dust_extraction_required": True,
            "max_spindle_rpm": cfg["max_spindle_rpm"],
            "max_feed_mm_min": cfg["max_feed_mm_min"],
            "spindle_max_voltage_v": cfg["spindle_max_voltage_v"],
            "ppe_note": "Wear P100/FFP3 respirator and run vacuum extraction when milling FR4 fiberglass.",
        },
        "z_probe_auto_level": {
            "enabled": True,
            "gcode": "G38.2 Z-15.0 F60",
            "retract_gcode": "G0 Z2.0",
            "grid_spacing_mm": 8.0,
            "probe_mode": "copper_continuity_clip",
        },
        "operations": {
            "isolation_routing": {
                "tool": "30-deg 0.1mm carbide V-bit (3.175mm shank)",
                "flutes": 1,
                "spindle_rpm": rpm_iso,
                "feed_mm_min": feed_iso,
                "plunge_mm_min": plunge_iso,
                "depth_of_cut_mm": 0.06,
                "isolation_passes": 2,
                "stepover_mm": 0.12,
                "min_trace_width_mm": 0.25,
                "min_clearance_mm": 0.20,
                "safe_z_mm": 2.0,
            },
            "through_hole_drilling": {
                "tool": "0.8mm carbide PCB twist drill (3.175mm shank)",
                "flutes": 2,
                "spindle_rpm": rpm_iso,
                "feed_mm_min": plunge_drill,
                "plunge_mm_min": plunge_drill,
                "peck_depth_mm": 0.8,
                "final_depth_mm": 1.9,
                "safe_z_mm": 3.0,
            },
            "board_edge_cutout": {
                "tool": "1.5mm carbide diamond-cut PCB burr mill (3.175mm shank)",
                "flutes": 1,
                "spindle_rpm": rpm_cutout,
                "feed_mm_min": feed_cutout,
                "plunge_mm_min": min(40.0, cfg["max_z_feed_mm_min"]),
                "stepdown_mm": 0.55,
                "final_depth_mm": 1.75,
                "holding_tabs_count": 4,
                "holding_tab_width_mm": 2.0,
                "safe_z_mm": 3.0,
            },
        },
    }


def build_alu_6061_profile(spec: dict[str, Any]) -> dict[str, Any]:
    """Build deterministic safe 6061-T6 aluminum milling feeds-and-speeds profile."""
    cfg = validate_mill0_safety(spec)
    rpm_rough = min(11000, cfg["max_spindle_rpm"])
    rpm_finish = min(12000, cfg["max_spindle_rpm"])
    feed_rough = min(320.0, cfg["max_feed_mm_min"])
    feed_finish = min(280.0, cfg["max_feed_mm_min"])
    feed_helix = min(180.0, cfg["max_feed_mm_min"])

    return {
        "schema": "rwc.cnc_machining_profile.v1",
        "profile_id": "mill0_alu_6061_t6",
        "machine_id": cfg["machine_id"],
        "spec_version": cfg["version"],
        "firmware": cfg["firmware"],
        "material": "Aluminum_6061_T6",
        "target_reference_job": "RWC Node-0 64x46x28mm 6061-T6 CNC servo bracket",
        "work_envelope_mm": cfg["work_envelope_mm"],
        "safety_gates": {
            "enclosure_interlock_required": True,
            "chip_evacuation_required": True,
            "max_spindle_rpm": cfg["max_spindle_rpm"],
            "max_feed_mm_min": cfg["max_feed_mm_min"],
            "spindle_max_voltage_v": cfg["spindle_max_voltage_v"],
            "lubrication_policy": "Air blast + minimal-quantity isopropyl alcohol or ethanol mist (never dry-rub).",
        },
        "z_probe_sequence": {
            "enabled": True,
            "gcode": "G38.2 Z-25.0 F50",
            "touch_plate_thickness_mm": 1.6,
            "safe_retract_z_mm": 5.0,
        },
        "operations": {
            "adaptive_roughing": {
                "tool": "3.175mm (1/8 in) single-flute uncoated/ZrN carbide endmill",
                "tool_diameter_mm": 3.175,
                "flutes": 1,
                "spindle_rpm": rpm_rough,
                "feed_mm_min": feed_rough,
                "plunge_mm_min": min(60.0, cfg["max_z_feed_mm_min"]),
                "entry_strategy": "helical_ramp_2deg",
                "axial_depth_of_cut_mm": 0.35,
                "radial_stepover_mm": 0.80,
                "chipload_mm_tooth": round(feed_rough / (rpm_rough * 1), 4),
                "surface_speed_m_min": round(3.14159265 * 3.175 * rpm_rough / 1000.0, 2),
                "mrr_cm3_min": round((0.35 * 0.80 * feed_rough) / 1000.0, 4),
                "climb_milling": True,
            },
            "contour_finishing": {
                "tool": "3.175mm (1/8 in) single-flute uncoated/ZrN carbide endmill",
                "tool_diameter_mm": 3.175,
                "flutes": 1,
                "spindle_rpm": rpm_finish,
                "feed_mm_min": feed_finish,
                "plunge_mm_min": min(50.0, cfg["max_z_feed_mm_min"]),
                "entry_strategy": "lead_in_arc_1.5mm",
                "axial_depth_of_cut_mm": 1.0,
                "radial_stepover_mm": 0.15,
                "chipload_mm_tooth": round(feed_finish / (rpm_finish * 1), 4),
                "surface_speed_m_min": round(3.14159265 * 3.175 * rpm_finish / 1000.0, 2),
                "spring_pass": True,
            },
            "helical_hole_interpolation": {
                "tool": "2.0mm single-flute carbide endmill (3.175mm shank)",
                "tool_diameter_mm": 2.0,
                "flutes": 1,
                "spindle_rpm": rpm_finish,
                "feed_mm_min": feed_helix,
                "plunge_mm_min": min(45.0, cfg["max_z_feed_mm_min"]),
                "entry_strategy": "continuous_helix",
                "helix_pitch_mm": 0.25,
                "chipload_mm_tooth": round(feed_helix / (rpm_finish * 1), 4),
                "surface_speed_m_min": round(3.14159265 * 2.0 * rpm_finish / 1000.0, 2),
            },
        },
    }


def generate_grblhal_configs(
    out_dir: pathlib.Path,
    *,
    spec_path: pathlib.Path = DEFAULT_SPEC_PATH,
) -> dict[str, Any]:
    """Generate deterministic grblhal_mill0.settings, pcb_isolation_profile.json & alu_6061_profile.json."""
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    validated = validate_mill0_safety(spec)

    settings_text = render_grblhal_settings(spec)
    pcb_profile = build_pcb_isolation_profile(spec)
    alu_profile = build_alu_6061_profile(spec)

    out_dir.mkdir(parents=True, exist_ok=True)
    settings_path = out_dir / "grblhal_mill0.settings"
    pcb_path = out_dir / "pcb_isolation_profile.json"
    alu_path = out_dir / "alu_6061_profile.json"

    settings_bytes = _atomic_write_text(settings_path, settings_text)
    pcb_bytes = _atomic_write_text(pcb_path, json.dumps(pcb_profile, indent=2, ensure_ascii=False) + "\n")
    alu_bytes = _atomic_write_text(alu_path, json.dumps(alu_profile, indent=2, ensure_ascii=False) + "\n")

    return {
        "ok": True,
        "machine_id": validated["machine_id"],
        "spec_version": validated["version"],
        "firmware": validated["firmware"],
        "safety_summary": {
            "work_envelope_mm": validated["work_envelope_mm"],
            "power_supply_v": validated["power_supply_v"],
            "spindle_max_voltage_v": validated["spindle_max_voltage_v"],
            "max_spindle_rpm": validated["max_spindle_rpm"],
            "max_feed_mm_min": validated["max_feed_mm_min"],
            "soft_limits_enabled": True,
            "hard_limits_enabled": True,
            "homing_enabled": True,
            "estop_and_door_interlock_mask": validated["control_invert_mask"],
        },
        "files": {
            "grblhal_mill0.settings": {
                "path": settings_path.name,
                "bytes": len(settings_bytes),
                "sha256": hashlib.sha256(settings_bytes).hexdigest(),
            },
            "pcb_isolation_profile.json": {
                "path": pcb_path.name,
                "bytes": len(pcb_bytes),
                "sha256": hashlib.sha256(pcb_bytes).hexdigest(),
            },
            "alu_6061_profile.json": {
                "path": alu_path.name,
                "bytes": len(alu_bytes),
                "sha256": hashlib.sha256(alu_bytes).hexdigest(),
            },
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate deterministic grblHAL settings and PCB/6061-T6 feeds-and-speeds profiles for RWC Mill-0."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        required=True,
        help="Output directory for grblhal_mill0.settings, pcb_isolation_profile.json, and alu_6061_profile.json",
    )
    parser.add_argument(
        "--spec",
        type=pathlib.Path,
        default=DEFAULT_SPEC_PATH,
        help="Path to mill0_spec.json",
    )
    args = parser.parse_args(argv)
    report = generate_grblhal_configs(args.out_dir, spec_path=args.spec)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
