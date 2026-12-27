#!/usr/bin/env python3
"""RealWorldClaw Organ Compiler (`hardware/organ-compiler/cad/organ_primitives.py`).

Calm, continuous, organic-geometric sculptural redesign (R2-02 / R2-05 restraint) of the
pure-3D-printed, zero-PCB, zero-loose-magnet quick-change wrist dock for Feetech STS3215 /
SO-101 + 5 compositional mechanical organ primitives + first-principles FDM anisotropy
stress & snap-latch mechanics checker.

Key design guarantees (design stage — unprinted, verified in CAD/PrusaSlicer only):
  - ZERO loose magnets (eliminates 16 CFR Part 1262 magnet ingestion hazard).
  - Universal STS3215 25T horn mount: supports BOTH standard 4x M2 @ Phi 16.0 mm BCD
    (0/90/180/270 deg) AND Waveshare ST3215 4x M2 @ Phi 12.0 mm BCD (45/135/225/315 deg)
    with clean recessed M2 socket-head counterbores + chamfered Phi 6.2 mm center pilot.
  - Sculptural restraint (zero boxy blocks, zero decorative flutes/grooves, zero sharp
    corners): serene capsule wrist dock (`R >= 6 mm` outer corners, smooth rounded top
    perimeter, flush organic curved release paddle with single tactile datum dimple),
    continuously tapered smooth Gen 2 crescent jaw with scalloped sinusoidal anti-slip
    waves (zero external flanges, zero buttress bricks, zero harsh triangular cutouts),
    and fluid filleted silhouettes across all 5 compositional primitives.
  - XY-plane structural fiber alignment: BOTH the dock's compliant cantilever snap-latch
    AND every compiled organ print flat on Z = 0.00 mm so bending loads ride strong XY
    perimeters (PETG 45 MPa) instead of weak Z-layer seams (PETG 20 MPa).
  - 39.8 deg self-supporting dovetail slide (all overhangs < 45 deg -> 0.00 g PrusaSlicer support).
  - Immutable `organ_adapter_root`: guarantees 0.000 mm^3 mated interference across all 5 primitives.

Usage:
    /opt/homebrew/bin/python3.12 -B organ_primitives.py [--out-dir ../stl] [--check]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import struct
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Material & FDM Anisotropy Constants (PETG-CF / PETG desktop FDM, design estimates)
# ---------------------------------------------------------------------------

MATERIALS: dict[str, dict[str, float]] = {
    "PETG": {
        "e_mpa": 2000.0,
        "sigma_xy_mpa": 45.0,       # Conservative XY-plane tensile/flexural strength
        "sigma_z_mpa": 20.0,        # Conservative Z-layer interlayer bond strength
        "strain_elastic_max": 0.020,  # 2.0% cyclic elastic limit for compliant latches
        "mu_friction": 0.25,        # PETG-on-PETG dry sliding friction coefficient
        "density_g_cm3": 1.27,
    },
    "PLA": {
        "e_mpa": 3000.0,
        "sigma_xy_mpa": 50.0,
        "sigma_z_mpa": 18.0,
        "strain_elastic_max": 0.015,
        "mu_friction": 0.22,
        "density_g_cm3": 1.24,
    },
}

# ---------------------------------------------------------------------------
# Immutable Quick-Change Dock & Adapter Root Geometry (mm)
# ---------------------------------------------------------------------------

DOCK_CFG: dict[str, Any] = {
    # STS3215 servo horn base plate (Z = 0.00 .. 4.20 mm; seats full-height M2 socket heads flush!)
    "base_z": 4.20,
    "dock_y_min": -14.50,         # Open front mouth of dovetail
    "dock_y_max": 18.00,          # Smooth capsule rear outer arc (inner stop at Y = +13.75 mm)
    "stop_y_inner": 13.75,
    "dock_half_x": 17.40,         # Symmetric capsule outer width = 34.80 mm (flush latch on +X!)
    "dock_r_front": 6.05,         # Smooth >= 6 mm front outer corner radius (17.40 - 6.05 = 11.35 > 11.20!)
    "dock_r_rear": 11.50,         # Serene pill/capsule rear outer radius
    "rail_z_top": 10.20,          # Top of female dovetail rails (exact 6.00 mm dovetail depth)
    # Dual STS3215 25T horn bolt circles (centered at X=0, Y=0)
    "horn_center_d": 6.20,        # Center M3 horn screw / boss pilot clearance
    "horn_bcd_16_r": 8.00,        # Standard 25T horn: 4x M2 @ Phi 16.0 mm (0/90/180/270 deg)
    "horn_bcd_12_r": 6.00,        # Waveshare ST3215 horn: 4x M2 @ Phi 12.0 mm (45/135/225/315 deg)
    "horn_m2_d": 2.30,            # FDM M2 clearance bore
    "horn_cbore_16_d": 4.10,      # ISO 4762 M2 socket head recess (Phi 3.80 max + 0.30 clr)
    "horn_cbore_12_d": 3.85,      # Compact recess on Phi 12 BCD preserving >= 1.0 mm wall to center
    "horn_cbore_depth": 2.00,     # Seats M2 cap screw flush below Z = base_z (leaves 2.20 mm solid web)
    # Female 39.8 deg dovetail profile in XZ (Z = 4.20 .. 10.20 mm, narrows upward -> 0 support!)
    "dove_bot_hx": 11.20,         # Half-width at Z = 4.20 mm (22.40 mm wide)
    "dove_top_hx": 6.20,          # Half-width at Z = 10.20 mm (12.40 mm mouth -> exact 39.8 deg!)
    "dove_clr_perp": 0.25,        # Perpendicular slip clearance between male & female flanks
    "dove_z_clr": 0.20,           # Vertical floor clearance (organ Z=0 sits at dock Z=4.40 mm)
    "dove_y_clr": 0.25,           # Rear stop clearance (organ rear Y=+13.50 vs dock +13.75 mm)
    # Male adapter root (organ coords: Z = 0.00 .. 5.80 mm, Y = -13.50 .. +13.50 mm)
    "root_y_min": -13.50,
    "root_y_max": 13.50,
    "root_h": 5.80,
    # Flush-integrated XY-plane compliant cantilever snap-latch on +X side (Z = 0.00 .. 6.00 mm!)
    "latch_z_top": 6.00,          # Beam height b = 6.00 mm in Z
    "latch_root_y": 10.0,         # Anchor point blending into rear right capsule wall
    "latch_tip_y": -12.0,         # Tooth center Y -> effective length L = 22.0 mm
    "latch_paddle_y": -17.6,      # Smooth curved organic thumb release paddle tip
    "latch_wall_x": 13.60,        # Inner recessed dock wall on +X (2.40 mm solid rail web!)
    "latch_slot_w": 1.60,         # Clear deflection slot (X = 13.60 .. 15.20 mm)
    "latch_beam_t": 2.20,         # Radial thickness t = 2.20 mm (X = 15.20 .. 17.40 mm flush!)
    "latch_tooth_dx": 1.60,       # Radial engagement depth delta = 1.60 mm into organ detent
    "latch_lead_deg": 30.0,       # Push-in ramp angle (gentle 1-handed click-in)
    "latch_ret_deg": 68.0,        # Pull-out retention angle (>= 15 N pull-out lock!)
    # Single restrained tactile datum dimple on smooth curved latch tab (for cinnabar dot)
    "datum_dot_xy": (17.25, -15.35),
    "datum_dot_d": 2.20,
    # Organ front neck bridge (emerges cleanly past open dock mouth at Y = -14.5 mm)
    "neck_y0": -17.80,
    "neck_y1": -13.00,
    "neck_w": 11.40,
    "cyl_segs": 64,
}


MAX_CAL_OFFSET_MM = 0.60


def load_calibration_offsets(
    cal_file: Path,
    *,
    printer: str,
    material: str = "PLA",
    nozzle_mm: float = 0.4,
) -> dict[str, Any]:
    """Load measured CAD compensation offsets from rwc_metrology PRINTER_CALIBRATION.json."""
    data = json.loads(cal_file.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("profiles"), dict):
        raise ValueError(f"Invalid PRINTER_CALIBRATION.json format: {cal_file}")
    key = f"{printer.strip()} | {material.strip()} | {nozzle_mm:g}mm"
    prof = data["profiles"].get(key)
    if not isinstance(prof, dict):
        return {"calibrated": False, "profile_key": key, "sample_count": 0, "offsets_mm": {}}
    raw_off = prof.get("recommended_cad_offset_mm") or {}
    if not isinstance(raw_off, dict):
        raise ValueError(f"Invalid recommended_cad_offset_mm for {key}")
    offsets: dict[str, float] = {}
    for axis in ("outer_xy_mm", "inner_hole_mm", "z_mm"):
        if axis in raw_off:
            val = float(raw_off[axis])
            if math.isnan(val) or math.isinf(val) or abs(val) > MAX_CAL_OFFSET_MM:
                raise ValueError(
                    f"Calibration offset {axis}={val}mm exceeds safety bound +/-{MAX_CAL_OFFSET_MM}mm"
                )
            offsets[axis] = round(val, 4)
    return {
        "calibrated": bool(offsets),
        "profile_key": key,
        "sample_count": int(prof.get("sample_count", 0)),
        "offsets_mm": offsets,
    }


def apply_dock_calibration(
    base_cfg: dict[str, Any],
    offsets_mm: dict[str, float],
) -> tuple[dict[str, Any], dict[str, dict[str, float]]]:
    """Apply measured per-axis printer shrinkage offsets to DOCK_CFG with physical safety clamps."""
    cfg = copy.deepcopy(base_cfg)
    diff: dict[str, dict[str, float]] = {}

    def _set(key: str, new_val: float) -> None:
        old_val = float(cfg[key])
        rounded = round(new_val, 4)
        if abs(rounded - old_val) > 1e-6:
            cfg[key] = rounded
            diff[key] = {"nominal_mm": old_val, "calibrated_mm": rounded, "delta_mm": round(rounded - old_val, 4)}

    inner = float(offsets_mm.get("inner_hole_mm", 0.0))
    outer = float(offsets_mm.get("outer_xy_mm", 0.0))
    z_off = float(offsets_mm.get("z_mm", 0.0))
    for name, val in (("inner_hole_mm", inner), ("outer_xy_mm", outer), ("z_mm", z_off)):
        if math.isnan(val) or math.isinf(val) or abs(val) > MAX_CAL_OFFSET_MM:
            raise ValueError(f"Calibration offset {name}={val}mm exceeds +/-{MAX_CAL_OFFSET_MM}mm")

    if abs(inner) > 1e-6:
        _set("horn_center_d", max(5.60, min(6.90, float(cfg["horn_center_d"]) + inner)))
        _set("horn_m2_d", max(1.90, min(2.90, float(cfg["horn_m2_d"]) + inner)))
        _set("horn_cbore_16_d", max(3.80, min(4.60, float(cfg["horn_cbore_16_d"]) + inner)))
        _set("horn_cbore_12_d", max(3.60, min(4.30, float(cfg["horn_cbore_12_d"]) + inner)))

    if abs(outer) > 1e-6:
        # Negative outer offset means printed walls over-extrude/expand -> add slip clearance; positive -> tighten slightly
        _set("dove_clr_perp", max(0.15, min(0.55, float(cfg["dove_clr_perp"]) - outer * 0.5)))

    if abs(z_off) > 1e-6:
        _set("root_h", max(5.40, min(6.20, float(cfg["root_h"]) + z_off)))
        _set("rail_z_top", max(9.80, min(10.60, float(cfg["rail_z_top"]) + z_off)))

    return cfg, diff

# Canonical Gen 1 vs Gen 2 Can-Claw Specifications (Phi 66.0 mm aluminum beverage can)
GEN1_CAN_CLAW_PARAMS: dict[str, Any] = {
    "name": "gen1_can_claw_smooth",
    "primitive": "cylindrical_cradle_jaw",
    "generation": 1,
    "target_diam_mm": 66.0,
    "jaw_gap_mm": 3.0,            # Loose baseline clearance -> inner R = 36.0 mm
    "wall_mm": 2.4,               # Thin baseline jaw root (passes 5 N, fails 10 N!)
    "height_mm": 12.0,
    "arm_arc_deg": 102.0,
    "ridge_depth_mm": 0.0,        # Smooth inner face (prone to slip on condensation)
    "ridge_pitch_mm": 0.0,
    "root_gusset_mm": 0.0,
    "spine_taper_mm": 0.0,        # Uniform thin baseline cross-section
    "material": "PETG",
}

GEN2_CAN_CLAW_PARAMS: dict[str, Any] = {
    "name": "gen2_can_claw_ridged",
    "primitive": "cylindrical_cradle_jaw",
    "generation": 2,
    "target_diam_mm": 66.0,
    "jaw_gap_mm": 0.5,            # Tightened -2.5 mm vs Gen 1 -> inner wave crest R = 33.5 mm
    "wall_mm": 3.8,               # Continuously tapered smooth outer crescent spine (3.8 mm nominal, 5.2 mm flared root!)
    "height_mm": 12.0,            # Matches Gen 1 Z height -> stays comfortably < 60 min print gate
    "arm_arc_deg": 112.0,         # Deeper wrap (+20 deg total) around Phi 66 mm can
    "ridge_depth_mm": 1.15,       # Smooth continuous sinusoidal scalloped contact waves (1.15 mm amplitude)
    "ridge_pitch_mm": 6.4,        # Clean smooth rounded wave crests (~18 waves, 0.4 mm nozzle friendly)
    "root_gusset_mm": 2.0,        # Continuous flared organic shoulder fillet (zero boxy ribs/cutouts!)
    "spine_taper_mm": 1.4,        # Smooth crown-to-tip outer crescent thickness taper
    "material": "PETG",
}


# ---------------------------------------------------------------------------
# First-Principles FDM Anisotropy & Snap-Latch Mechanics Checker (pure stdlib)
# ---------------------------------------------------------------------------

def compute_latch_mechanics(material: str = "PETG") -> dict[str, float]:
    """Cantilever beam bending, strain, push-on & pull-off force for XY-printed snap-latch."""
    mat = MATERIALS[material]
    E = mat["e_mpa"]
    mu = mat["mu_friction"]
    L = float(DOCK_CFG["latch_root_y"] - DOCK_CFG["latch_tip_y"])  # 22.0 mm
    b = float(DOCK_CFG["latch_z_top"])                             # 6.0 mm (Z height)
    t = float(DOCK_CFG["latch_beam_t"])                            # 2.2 mm (X thickness)
    delta = float(DOCK_CFG["latch_tooth_dx"])                      # 1.6 mm deflection

    # Rectangular cantilever: I = b*t^3/12, F_n = 3*E*I*delta/L^3, sigma_root = 1.5*E*t*delta/L^2
    eps_root = 1.5 * t * delta / (L * L)
    sigma_root_mpa = E * eps_root
    sf_xy = mat["sigma_xy_mpa"] / sigma_root_mpa
    f_normal_n = (E * b * (t ** 3) * delta) / (4.0 * (L ** 3))

    tan_lead = math.tan(math.radians(DOCK_CFG["latch_lead_deg"]))
    tan_ret = math.tan(math.radians(DOCK_CFG["latch_ret_deg"]))
    f_push_n = f_normal_n * (tan_lead + mu) / max(0.05, 1.0 - mu * tan_lead)
    f_pull_n = f_normal_n * (tan_ret + mu) / max(0.05, 1.0 - mu * tan_ret)
    # Conservative low-friction pull-out estimate (mu = 0.18)
    mu_lo = 0.18
    f_pull_min_n = f_normal_n * (tan_ret + mu_lo) / max(0.05, 1.0 - mu_lo * tan_ret)

    dove_h = DOCK_CFG["rail_z_top"] - DOCK_CFG["base_z"]
    dove_dx = DOCK_CFG["dove_bot_hx"] - DOCK_CFG["dove_top_hx"]
    dove_angle_deg = math.degrees(math.atan2(dove_dx, dove_h))

    return {
        "beam_length_mm": L,
        "beam_thickness_mm": t,
        "beam_height_mm": b,
        "deflection_mm": delta,
        "root_strain_pct": eps_root * 100.0,
        "root_stress_mpa": sigma_root_mpa,
        "sf_xy": sf_xy,
        "normal_force_n": f_normal_n,
        "push_in_force_n": f_push_n,
        "pull_out_force_n": f_pull_n,
        "pull_out_min_mu018_n": f_pull_min_n,
        "dovetail_overhang_deg": dove_angle_deg,
    }


def check_fdm_mechanics(
    params: dict[str, Any],
    load_n: float = 10.0,
    print_orientation: str = "flat_xy",
    min_sf: float = 2.0,
) -> dict[str, Any]:
    """Evaluate FDM anisotropic cantilever bending stress sigma = M*y/I at organ root."""
    mat_name = str(params.get("material", "PETG"))
    mat = MATERIALS[mat_name]
    wall = float(params.get("wall_mm", 3.0))
    height = float(params.get("height_mm", 12.0))
    gusset = float(params.get("root_gusset_mm", 0.0))
    prim = str(params.get("primitive", "cylindrical_cradle_jaw"))

    if prim == "cylindrical_cradle_jaw":
        r_inner = float(params.get("target_diam_mm", 66.0)) / 2.0 + float(params.get("jaw_gap_mm", 1.0))
        l_arm = r_inner + 6.0
    elif prim == "finray_compliant_finger":
        l_arm = float(params.get("finger_len_mm", 55.0)) * 0.70
    elif prim == "thin_object_scoop_wedge":
        l_arm = float(params.get("blade_len_mm", 45.0)) * 0.65
    elif prim == "narrow_gap_hook":
        l_arm = float(params.get("shaft_len_mm", 52.0))
    else:
        l_arm = float(params.get("tip_len_mm", 40.0))

    h_eff = wall + 0.35 * gusset
    section_mod_mm3 = (height * (h_eff ** 2)) / 6.0
    moment_nmm = load_n * l_arm
    sigma_mpa = moment_nmm / max(1e-6, section_mod_mm3)

    sf_xy = mat["sigma_xy_mpa"] / sigma_mpa
    sf_z = mat["sigma_z_mpa"] / sigma_mpa
    active_sf = sf_xy if print_orientation == "flat_xy" else sf_z

    wall_ok = wall >= 1.2
    passed = wall_ok and (active_sf >= min_sf)

    return {
        "primitive": prim,
        "material": mat_name,
        "print_orientation": print_orientation,
        "load_n": load_n,
        "moment_arm_mm": round(l_arm, 3),
        "h_eff_mm": round(h_eff, 3),
        "height_mm": round(height, 3),
        "section_modulus_mm3": round(section_mod_mm3, 3),
        "moment_nmm": round(moment_nmm, 2),
        "bending_stress_mpa": round(sigma_mpa, 3),
        "sf_xy": round(sf_xy, 3),
        "sf_z": round(sf_z, 3),
        "active_sf": round(active_sf, 3),
        "min_sf_required": min_sf,
        "wall_ok": wall_ok,
        "passed": passed,
    }


# ---------------------------------------------------------------------------
# Manifold3D Smooth Organic-Geometric Sculptural Helpers
# ---------------------------------------------------------------------------

def _union(m3d, parts: list):
    if len(parts) == 1:
        return parts[0]
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 64):
    return m3d.Manifold.cylinder(z1 - z0, r, r, segs).translate([x, y, z0])


def _cone(m3d, x: float, y: float, r_bot: float, r_top: float, z0: float, z1: float, segs: int = 64):
    return m3d.Manifold.cylinder(z1 - z0, r_bot, r_top, segs).translate([x, y, z0])


def _ensure_ccw(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    area = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return list(reversed(pts)) if area < 0 else list(pts)


def _prism_z(m3d, pts_xy: list[tuple[float, float]], z0: float, z1: float):
    return m3d.CrossSection([_ensure_ccw(pts_xy)]).extrude(z1 - z0).translate([0.0, 0.0, z0])


def _extrude_xz_along_y(m3d, pts_xz: list[tuple[float, float]], y0: float, y1: float):
    """Extrude a 2D polygon in XZ along Y from y0 to y1."""
    return (
        m3d.CrossSection([_ensure_ccw(pts_xz)])
        .extrude(y1 - y0)
        .rotate([90.0, 0.0, 0.0])
        .translate([0.0, y1, 0.0])
    )


def _smooth_z_profile(
    z0: float,
    z1: float,
    *,
    r_top: float = 1.20,
    r_bot: float = 0.40,
    n_top: int = 5,
) -> list[tuple[float, float]]:
    """Return `(inset_xy, z)` pairs for silky quarter-circle top fillet + <=36 deg bottom taper."""
    h = z1 - z0
    rt = max(0.0, min(r_top, h * 0.42))
    rb = max(0.0, min(r_bot, h * 0.20))
    dz_b = min(rb * 1.40, max(0.0, h - rt - 0.15)) if rb > 1e-4 else 0.0

    prof: list[tuple[float, float]] = []
    if rb > 1e-4 and dz_b > 1e-4:
        prof.append((rb, z0))
        prof.append((0.0, z0 + dz_b))
    else:
        prof.append((0.0, z0))

    if rt > 1e-4 and n_top >= 1:
        z_start = z1 - rt
        if z_start > prof[-1][1] + 1e-4:
            prof.append((0.0, z_start))
        for k in range(1, n_top + 1):
            theta = (math.pi / 2.0) * (k / n_top)
            inset = rt * (1.0 - math.cos(theta))
            z = z_start + rt * math.sin(theta)
            prof.append((inset, z))
    else:
        prof.append((0.0, z1))
    return prof


def _rounded_rect_pts(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    r_bl: float,
    r_br: float,
    r_tr: float,
    r_tl: float,
    arc_segs: int = 10,
) -> list[tuple[float, float]]:
    """Generate smooth CCW 2D rounded rectangle with independent circular arc corners."""
    w = x1 - x0
    h = y1 - y0
    max_r = max(0.05, min(w, h) * 0.48)
    rbl = max(0.05, min(r_bl, max_r))
    rbr = max(0.05, min(r_br, max_r))
    rtr = max(0.05, min(r_tr, max_r))
    rtl = max(0.05, min(r_tl, max_r))
    # Prevent adjacent corner arcs from overlapping along shared edges
    if rbl + rbr > w * 0.96:
        s = (w * 0.96) / (rbl + rbr)
        rbl *= s
        rbr *= s
    if rtl + rtr > w * 0.96:
        s = (w * 0.96) / (rtl + rtr)
        rtl *= s
        rtr *= s
    if rbl + rtl > h * 0.96:
        s = (h * 0.96) / (rbl + rtl)
        rbl *= s
        rtl *= s
    if rbr + rtr > h * 0.96:
        s = (h * 0.96) / (rbr + rtr)
        rbr *= s
        rtr *= s

    corners = [
        (x1 - rbr, y0 + rbr, rbr, -math.pi / 2.0, 0.0),          # bottom-right
        (x1 - rtr, y1 - rtr, rtr, 0.0, math.pi / 2.0),           # top-right
        (x0 + rtl, y1 - rtl, rtl, math.pi / 2.0, math.pi),       # top-left
        (x0 + rbl, y0 + rbl, rbl, math.pi, 1.5 * math.pi),       # bottom-left
    ]
    pts: list[tuple[float, float]] = []
    for cx, cy, rad, a0, a1 in corners:
        for k in range(arc_segs + 1):
            a = a0 + (a1 - a0) * (k / arc_segs)
            px, py = cx + rad * math.cos(a), cy + rad * math.sin(a)
            if not pts or math.hypot(px - pts[-1][0], py - pts[-1][1]) > 1e-4:
                pts.append((px, py))
    if len(pts) > 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 1e-4:
        pts.pop()
    return pts


def _loft_rings_z(m3d, slices: list[tuple[list[tuple[float, float]], float]]):
    """Build exact single-mesh closed watertight loft from equal-length star-shaped CCW rings."""
    import numpy as np

    k_levels = len(slices)
    rings = [_ensure_ccw(pts) for pts, _ in slices]
    n = len(rings[0])
    assert all(len(r) == n for r in rings), "All loft rings must have identical vertex count"

    verts: list[list[float]] = []
    for r_pts, z in zip(rings, [s[1] for s in slices]):
        for x, y in r_pts:
            verts.append([x, y, z])

    c_bot_idx = len(verts)
    bx = sum(p[0] for p in rings[0]) / n
    by = sum(p[1] for p in rings[0]) / n
    verts.append([bx, by, slices[0][1]])

    c_top_idx = len(verts)
    tx = sum(p[0] for p in rings[-1]) / n
    ty = sum(p[1] for p in rings[-1]) / n
    verts.append([tx, ty, slices[-1][1]])

    tris: list[list[int]] = []
    for k in range(k_levels - 1):
        b0 = k * n
        b1 = (k + 1) * n
        for i in range(n):
            j = (i + 1) % n
            tris.append([b0 + i, b0 + j, b1 + j])
            tris.append([b0 + i, b1 + j, b1 + i])

    for i in range(n):
        j = (i + 1) % n
        tris.append([c_bot_idx, j, i])

    bt = (k_levels - 1) * n
    for i in range(n):
        j = (i + 1) % n
        tris.append([c_top_idx, bt + i, bt + j])

    mesh = m3d.Mesh64(
        vert_properties=np.asarray(verts, dtype=np.float64),
        tri_verts=np.asarray(tris, dtype=np.uint32),
    )
    return m3d.Manifold(mesh)


def _rounded_box(
    m3d,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    *,
    r_bl: float = 2.0,
    r_br: float | None = None,
    r_tr: float | None = None,
    r_tl: float | None = None,
    r_top: float = 1.2,
    r_bot: float = 0.35,
    n_top: int = 5,
    arc_segs: int = 10,
):
    """Serene rounded capsule/pill solid with smooth circular XY corners and rounded Z edges."""
    rbr = r_bl if r_br is None else r_br
    rtr = r_bl if r_tr is None else r_tr
    rtl = r_bl if r_tl is None else r_tl
    prof = _smooth_z_profile(z0, z1, r_top=r_top, r_bot=r_bot, n_top=n_top)
    slices = []
    for inset, z in prof:
        ring = _rounded_rect_pts(
            x0 + inset,
            x1 - inset,
            y0 + inset,
            y1 - inset,
            max(0.15, r_bl - inset),
            max(0.15, rbr - inset),
            max(0.15, rtr - inset),
            max(0.15, rtl - inset),
            arc_segs=arc_segs,
        )
        slices.append((ring, z))
    return _loft_rings_z(m3d, slices)


def _rounded_cyl(
    m3d,
    x: float,
    y: float,
    r: float,
    z0: float,
    z1: float,
    *,
    r_top: float = 1.0,
    r_bot: float = 0.35,
    n_top: int = 5,
    segs: int = 48,
):
    """Smooth revolved cylinder with quarter-circle top fillet and <=36 deg bottom taper."""
    h = z1 - z0
    prof_z = _smooth_z_profile(0.0, h, r_top=min(r_top, r * 0.45), r_bot=min(r_bot, r * 0.30), n_top=n_top)
    prof: list[tuple[float, float]] = [(0.0, 0.0)]
    for inset, z in prof_z:
        prof.append((max(0.05, r - inset), z))
    prof.append((0.0, h))
    return m3d.CrossSection([prof]).revolve(segs).translate([x, y, z0])


def _smooth_swept_ribbon_z(
    m3d,
    centerline: list[tuple[float, float]],
    half_widths_l: list[float],
    half_widths_r: list[float] | None,
    z0: float,
    z1: float,
    *,
    r_top: float = 1.2,
    r_bot: float = 0.35,
    n_top: int = 5,
    cap_segs: int = 10,
):
    """Exact single-mesh watertight 3D loft along ANY smooth 2D centerline with variable width.

    Generates semicircular rounded start/end caps, smooth quarter-circle top fillet, and
    <= 36 deg bottom anti-elephant-foot bevel with ZERO overhangs and ZERO concavity limits.
    """
    import numpy as np

    m = len(centerline)
    assert m >= 2
    wr_list = half_widths_l if half_widths_r is None else half_widths_r

    # Smooth unit tangents & left normals (+90 deg CCW from tangent)
    tangents: list[tuple[float, float]] = []
    normals: list[tuple[float, float]] = []
    for i in range(m):
        if i == 0:
            dx = centerline[1][0] - centerline[0][0]
            dy = centerline[1][1] - centerline[0][1]
        elif i == m - 1:
            dx = centerline[-1][0] - centerline[-2][0]
            dy = centerline[-1][1] - centerline[-2][1]
        else:
            dx = centerline[i + 1][0] - centerline[i - 1][0]
            dy = centerline[i + 1][1] - centerline[i - 1][1]
        ln = math.hypot(dx, dy)
        tx, ty = dx / max(1e-9, ln), dy / max(1e-9, ln)
        tangents.append((tx, ty))
        normals.append((-ty, tx))

    min_hw = min(min(half_widths_l), min(wr_list))
    prof = _smooth_z_profile(
        z0,
        z1,
        r_top=min(r_top, min_hw * 0.72),
        r_bot=min(r_bot, min_hw * 0.45),
        n_top=n_top,
    )

    # Ring layout per Z level (CCW):
    #   [0 .. m-1]                     : right rail (0 -> m-1)
    #   [m .. m + cap_segs - 2]        : end semicircle interior points (excluding rails)
    #   [m + cap_segs - 1 .. 2m + cap_segs - 2] : left rail (m-1 -> 0)
    #   [2m + cap_segs - 1 .. 2m + 2*cap_segs - 3] : start semicircle interior points
    n_end_int = cap_segs - 1
    n_start_int = cap_segs - 1
    ring_len = 2 * m + n_end_int + n_start_int

    verts: list[list[float]] = []
    for inset, z in prof:
        r_pts: list[tuple[float, float]] = []
        l_pts: list[tuple[float, float]] = []
        for i in range(m):
            cx, cy = centerline[i]
            nx, ny = normals[i]
            wl = max(0.12, half_widths_l[i] - inset)
            wr = max(0.12, wr_list[i] - inset)
            r_pts.append((cx - wr * nx, cy - wr * ny))
            l_pts.append((cx + wl * nx, cy + wl * ny))

        # End cap center (midway between R[-1] and L[-1] for asymmetric waves!)
        ex = 0.5 * (r_pts[-1][0] + l_pts[-1][0])
        ey = 0.5 * (r_pts[-1][1] + l_pts[-1][1])
        er = 0.5 * math.hypot(l_pts[-1][0] - r_pts[-1][0], l_pts[-1][1] - r_pts[-1][1])
        tx_e, ty_e = tangents[-1]
        nx_e, ny_e = normals[-1]
        end_int: list[tuple[float, float]] = []
        for k in range(1, cap_segs):
            a = -math.pi / 2.0 + math.pi * (k / cap_segs)
            # a=-pi/2 -> -N (right), a=0 -> +T (tip forward), a=+pi/2 -> +N (left)
            px = ex + er * (math.cos(a) * tx_e + math.sin(a) * nx_e)
            py = ey + er * (math.cos(a) * ty_e + math.sin(a) * ny_e)
            end_int.append((px, py))

        sx = 0.5 * (r_pts[0][0] + l_pts[0][0])
        sy = 0.5 * (r_pts[0][1] + l_pts[0][1])
        sr = 0.5 * math.hypot(l_pts[0][0] - r_pts[0][0], l_pts[0][1] - r_pts[0][1])
        tx_s, ty_s = tangents[0]
        nx_s, ny_s = normals[0]
        start_int: list[tuple[float, float]] = []
        for k in range(1, cap_segs):
            a = math.pi / 2.0 + math.pi * (k / cap_segs)
            # a=+pi/2 -> +N (left), a=pi -> -T (tail backward), a=3pi/2 -> -N (right)
            px = sx + sr * (math.cos(a) * tx_s + math.sin(a) * nx_s)
            py = sy + sr * (math.cos(a) * ty_s + math.sin(a) * ny_s)
            start_int.append((px, py))

        ring = r_pts + end_int + list(reversed(l_pts)) + start_int
        for x, y in ring:
            verts.append([x, y, z])

    tris: list[list[int]] = []
    # Side walls across Z levels
    for k in range(len(prof) - 1):
        b0 = k * ring_len
        b1 = (k + 1) * ring_len
        for i in range(ring_len):
            j = (i + 1) % ring_len
            tris.append([b0 + i, b0 + j, b1 + j])
            tris.append([b0 + i, b1 + j, b1 + i])

    def _r_idx(base: int, i: int) -> int:
        return base + i

    def _l_idx(base: int, i: int) -> int:
        return base + m + n_end_int + (m - 1 - i)

    # Bottom cap (level 0, outward -Z): quad strip + convex semicircle fans (zero collinear tris!)
    b0 = 0
    for i in range(m - 1):
        r0, r1 = _r_idx(b0, i), _r_idx(b0, i + 1)
        l0, l1 = _l_idx(b0, i), _l_idx(b0, i + 1)
        tris.append([r0, l0, l1])
        tris.append([r0, l1, r1])
    end_chain_b = [_r_idx(b0, m - 1)] + [b0 + m + k for k in range(n_end_int)] + [_l_idx(b0, m - 1)]
    for k in range(1, len(end_chain_b) - 1):
        tris.append([end_chain_b[0], end_chain_b[k + 1], end_chain_b[k]])
    start_chain_b = (
        [_l_idx(b0, 0)]
        + [b0 + 2 * m + n_end_int + k for k in range(n_start_int)]
        + [_r_idx(b0, 0)]
    )
    for k in range(1, len(start_chain_b) - 1):
        tris.append([start_chain_b[0], start_chain_b[k + 1], start_chain_b[k]])

    # Top cap (level -1, outward +Z)
    bt = (len(prof) - 1) * ring_len
    for i in range(m - 1):
        r0, r1 = _r_idx(bt, i), _r_idx(bt, i + 1)
        l0, l1 = _l_idx(bt, i), _l_idx(bt, i + 1)
        tris.append([r0, r1, l1])
        tris.append([r0, l1, l0])
    end_chain_t = [_r_idx(bt, m - 1)] + [bt + m + k for k in range(n_end_int)] + [_l_idx(bt, m - 1)]
    for k in range(1, len(end_chain_t) - 1):
        tris.append([end_chain_t[0], end_chain_t[k], end_chain_t[k + 1]])
    start_chain_t = (
        [_l_idx(bt, 0)]
        + [bt + 2 * m + n_end_int + k for k in range(n_start_int)]
        + [_r_idx(bt, 0)]
    )
    for k in range(1, len(start_chain_t) - 1):
        tris.append([start_chain_t[0], start_chain_t[k], start_chain_t[k + 1]])

    mesh = m3d.Mesh64(
        vert_properties=np.asarray(verts, dtype=np.float64),
        tri_verts=np.asarray(tris, dtype=np.uint32),
    )
    return m3d.Manifold(mesh)


def _smooth_strut_2d(
    m3d,
    p0: tuple[float, float],
    p1: tuple[float, float],
    w0: float,
    w1: float | None,
    z0: float,
    z1: float,
    *,
    r_top: float = 0.75,
    r_bot: float = 0.30,
    n_top: int = 4,
):
    """Smooth tapered capsule strut connecting p0 -> p1 with rounded ends and rounded top edge."""
    w_end = w0 if w1 is None else w1
    return _smooth_swept_ribbon_z(
        m3d,
        [p0, (0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])), p1],
        [w0 / 2.0, 0.25 * (w0 + w_end), w_end / 2.0],
        None,
        z0,
        z1,
        r_top=r_top,
        r_bot=r_bot,
        n_top=n_top,
        cap_segs=8,
    )


def _male_dovetail_half_widths() -> tuple[float, float]:
    """Compute exact male dovetail (hx_bot, hx_top) with uniform perpendicular flank clearance."""
    dove_h = DOCK_CFG["rail_z_top"] - DOCK_CFG["base_z"]         # 6.00 mm
    dove_dx = DOCK_CFG["dove_bot_hx"] - DOCK_CFG["dove_top_hx"]   # 5.00 mm
    slope = dove_dx / dove_h                                      # 0.8333 (39.8 deg)
    cos_a = dove_h / math.hypot(dove_dx, dove_h)
    dx_clr = DOCK_CFG["dove_clr_perp"] / cos_a
    z_off = DOCK_CFG["dove_z_clr"]
    hx_bot = (DOCK_CFG["dove_bot_hx"] - slope * z_off) - dx_clr
    hx_top = (DOCK_CFG["dove_bot_hx"] - slope * (z_off + DOCK_CFG["root_h"])) - dx_clr
    return (hx_bot, hx_top)


# ---------------------------------------------------------------------------
# 1. Serene Capsule Quick-Change Wrist Dock (`so101_wrist_dock.stl`)
# ---------------------------------------------------------------------------

def build_wrist_dock():
    """Build calm, continuously rounded capsule STS3215 / SO-101 quick-change dovetail dock."""
    import manifold3d as m3d

    zb = DOCK_CFG["base_z"]           # 4.20 mm
    zt = DOCK_CFG["rail_z_top"]       # 10.20 mm
    y0 = DOCK_CFG["dock_y_min"]       # -14.50 mm
    y1 = DOCK_CFG["dock_y_max"]       # +18.00 mm
    ys = DOCK_CFG["stop_y_inner"]     # +13.75 mm
    hx = DOCK_CFG["dock_half_x"]      # 17.40 mm
    rf = DOCK_CFG["dock_r_front"]     # 6.05 mm (>= 6 mm smooth front corner!)
    rr = DOCK_CFG["dock_r_rear"]      # 11.50 mm (serene pill/capsule rear arc!)
    segs = DOCK_CFG["cyl_segs"]

    # Serene continuously rounded capsule housing:
    # - Gentle 35.5 deg bottom anti-elephant-foot taper (0.42 mm -> 0.00 g support)
    # - Clean continuous vertical walls (ZERO side flutes, ZERO horizontal reveal grooves!)
    # - Silky 1.45 mm quarter-circle rounded top perimeter edge
    body = _rounded_box(
        m3d,
        -hx,
        hx,
        y0,
        y1,
        0.0,
        zt,
        r_bl=rf,
        r_br=rf,
        r_tr=rr,
        r_tl=rr,
        r_top=1.45,
        r_bot=0.42,
        n_top=5,
        arc_segs=12,
    )

    # Female 39.8 deg dovetail channel from open front (Y = y0 - 1.5) to inner rear stop (Y = ys)
    hb = DOCK_CFG["dove_bot_hx"]
    ht = DOCK_CFG["dove_top_hx"]
    dove_pts_xz = [(-hb, zb), (hb, zb), (ht, zt + 0.4), (-ht, zt + 0.4)]
    dove_cut = _extrude_xz_along_y(m3d, dove_pts_xz, y0 - 1.5, ys)

    # Gentle 0.8 mm funnel lead-in on front dovetail mouth
    lead_pts_xz = [(-hb - 0.75, zb), (hb + 0.75, zb), (ht + 0.75, zt + 0.4), (-ht - 0.75, zt + 0.4)]
    lead_a = _extrude_xz_along_y(m3d, lead_pts_xz, y0 - 1.5, y0 + 0.1)
    lead_b = _extrude_xz_along_y(m3d, dove_pts_xz, y0 + 0.9, y0 + 1.1)
    lead_funnel = m3d.Manifold.hull(lead_a + lead_b)

    # Carve flush right-side pocket so the XY cantilever arm sits seamlessly inside the capsule width!
    # Right inner wall at X = 13.60 mm (leaves 2.40 mm solid wall outside dove_bot_hx = 11.20 mm!)
    x_wall = DOCK_CFG["latch_wall_x"]      # 13.60 mm
    slot_w = DOCK_CFG["latch_slot_w"]      # 1.60 mm
    beam_t = DOCK_CFG["latch_beam_t"]      # 2.20 mm
    lz = DOCK_CFG["latch_z_top"]           # 6.00 mm
    y_root = DOCK_CFG["latch_root_y"]      # +10.0 mm
    y_tip = DOCK_CFG["latch_tip_y"]        # -12.0 mm
    dx_tooth = DOCK_CFG["latch_tooth_dx"]  # 1.60 mm

    x_beam_in = x_wall + slot_w            # 15.20 mm
    x_beam_out = x_beam_in + beam_t        # 17.40 mm (exact flush with dock_half_x!)

    # Recessed pocket from Y = y0 - 2.0 to Y = y_root - 1.0 with rounded stress-relief root arc
    recess_rect = _box(m3d, x_wall, hx + 2.0, y0 - 2.0, y_root - 1.0, -0.5, zt + 1.0)
    recess_fillet = _cyl(m3d, x_wall + 1.6, y_root - 1.0, 1.6, -0.5, zt + 1.0, segs=32)
    # Trim upper +X rail shoulder cleanly above the cantilever anchor (Z = lz .. zt) so ZERO overhang!
    upper_latch_clear = _box(m3d, x_wall, hx + 2.0, y0 - 2.0, y_root + 3.0, lz, zt + 1.0)
    # Full-height side pass-through window in +X dovetail rail mouth -> ZERO overhanging rail nose!
    rail_win = _box(m3d, ht - 0.5, hx + 2.0, y0 - 2.0, y_tip + 2.2, -0.5, zt + 1.0)

    body = body - _union(m3d, [dove_cut, lead_funnel, recess_rect, recess_fillet, upper_latch_clear, rail_win])

    # Smooth flush-integrated XY compliant cantilever latch + curved Leica-style organic release paddle
    # Centerline runs flush from root anchor (16.3, +10.8) straight down to tooth (16.3, -11.5),
    # then sweeps gently outward into a smooth rounded ergonomic release paddle (17.55, -16.2).
    x_mid = 0.5 * (x_beam_in + x_beam_out)  # 16.30 mm
    latch_pts = [
        (x_wall - 0.6, y_root + 1.2),
        (x_mid - 0.15, y_root + 0.6),
        (x_mid, y_root - 1.2),
        (x_mid, 4.0),
        (x_mid, -2.0),
        (x_mid, -8.0),
        (x_mid, -11.8),
        (x_mid + 0.35, -13.6),
        (x_mid + 0.95, -15.1),
        (x_mid + 1.25, -16.1),
    ]
    latch_hw = [
        1.80,
        1.35,
        beam_t / 2.0,
        beam_t / 2.0,
        beam_t / 2.0,
        beam_t / 2.0,
        beam_t / 2.0,
        1.25,
        1.65,
        1.55,
    ]
    latch_arm = _smooth_swept_ribbon_z(
        m3d,
        latch_pts,
        latch_hw,
        None,
        0.0,
        lz,
        r_top=0.55,
        r_bot=0.30,
        n_top=4,
        cap_segs=10,
    )

    # Anchor fillet bridge smoothly joining cantilever root into right rear capsule wall (Z = 0..lz)
    latch_anchor = _rounded_box(
        m3d,
        x_wall - 2.4,
        x_beam_out,
        y_root - 0.6,
        y_root + 3.0,
        0.0,
        lz,
        r_bl=1.0,
        r_br=1.4,
        r_tr=2.4,
        r_tl=1.0,
        r_top=0.55,
        r_bot=0.30,
        n_top=4,
        arc_segs=8,
    )

    # Smooth full-height Z = 0..6.00 mm retention tooth (30 deg lead-in / 68 deg retention lock!)
    x_tooth_tip = hb - dx_tooth  # 9.60 mm
    tooth_pts = [
        (x_beam_in + 0.35, y_tip - 2.5),
        (x_tooth_tip + 0.25, y_tip - 0.45),
        (x_tooth_tip, y_tip - 0.15),
        (x_tooth_tip, y_tip + 0.45),
        (x_tooth_tip + 0.35, y_tip + 0.72),
        (x_beam_in + 0.35, y_tip + 1.35),
    ]
    tooth_top = [
        (x_beam_in + 0.35, y_tip - 2.1),
        (x_tooth_tip + 0.65, y_tip - 0.35),
        (x_tooth_tip + 0.45, y_tip - 0.10),
        (x_tooth_tip + 0.45, y_tip + 0.40),
        (x_tooth_tip + 0.70, y_tip + 0.62),
        (x_beam_in + 0.35, y_tip + 1.05),
    ]
    latch_tooth = _loft_rings_z(
        m3d,
        [(tooth_pts, 0.0), (tooth_pts, lz - 0.55), (tooth_top, lz)],
    )

    body = _union(m3d, [body, latch_anchor, latch_arm, latch_tooth])

    # Universal STS3215 25T horn bolt pattern + clean recessed M2 counterbores + chamfered center pilot
    cuts = []
    r_pilot = DOCK_CFG["horn_center_d"] / 2.0
    cuts.append(_cyl(m3d, 0.0, 0.0, r_pilot, -1.0, zb + 1.0, segs=segs))
    cuts.append(_cone(m3d, 0.0, 0.0, r_pilot, r_pilot + 0.55, zb - 0.55, zb + 0.1, segs=segs))

    r_m2 = DOCK_CFG["horn_m2_d"] / 2.0
    z_cb0 = zb - DOCK_CFG["horn_cbore_depth"]  # 2.20 mm (leaves 2.20 mm solid flange web!)
    r_cb16 = DOCK_CFG["horn_cbore_16_d"] / 2.0
    r_cb12 = DOCK_CFG["horn_cbore_12_d"] / 2.0

    for deg in (0.0, 90.0, 180.0, 270.0):
        a = math.radians(deg)
        cx, cy = DOCK_CFG["horn_bcd_16_r"] * math.cos(a), DOCK_CFG["horn_bcd_16_r"] * math.sin(a)
        cuts.append(_cyl(m3d, cx, cy, r_m2, -1.0, zb + 1.0, segs=32))
        cuts.append(_cyl(m3d, cx, cy, r_cb16, z_cb0, zb + 0.8, segs=32))

    for deg in (45.0, 135.0, 225.0, 315.0):
        a = math.radians(deg)
        cx, cy = DOCK_CFG["horn_bcd_12_r"] * math.cos(a), DOCK_CFG["horn_bcd_12_r"] * math.sin(a)
        cuts.append(_cyl(m3d, cx, cy, r_m2, -1.0, zb + 1.0, segs=32))
        cuts.append(_cyl(m3d, cx, cy, r_cb12, z_cb0, zb + 0.8, segs=32))

    # Single restrained 0.28 mm shallow circular tactile datum dimple on curved release tab (for cinnabar dot)
    dx_dot, dy_dot = DOCK_CFG["datum_dot_xy"]
    r_dot = DOCK_CFG["datum_dot_d"] / 2.0
    cuts.append(_cyl(m3d, dx_dot, dy_dot, r_dot, lz - 0.28, lz + 0.5, segs=32))

    return body - _union(m3d, cuts)


# ---------------------------------------------------------------------------
# 2. Immutable Male Organ Adapter Root (`build_organ_adapter_root()`)
# ---------------------------------------------------------------------------

def build_organ_adapter_root():
    """Build the immutable male 39.8 deg dovetail + snap-latch detent root (Z = 0..5.80 mm).

    In assembled dock coordinates, the organ sits translated by `(0, 0, base_z + dove_z_clr)`
    = `(0, 0, +4.40 mm)`. Every primitive flows cleanly from its rounded front neck at Y <= -14.8 mm.
    """
    import manifold3d as m3d

    hb_m, ht_m = _male_dovetail_half_widths()
    rh = DOCK_CFG["root_h"]       # 5.80 mm
    ry0 = DOCK_CFG["root_y_min"]  # -13.50 mm
    ry1 = DOCK_CFG["root_y_max"]  # +13.50 mm

    male_xz = [(-hb_m, 0.0), (hb_m, 0.0), (ht_m, rh), (-ht_m, rh)]
    root = _extrude_xz_along_y(m3d, male_xz, ry0, ry1)

    # Gentle rear lead-in bevel for effortless blind insertion
    bevel_cut = (
        m3d.CrossSection([_ensure_ccw([(ry1 - 0.8, rh + 0.5), (ry1 + 0.5, rh + 0.5), (ry1 + 0.5, rh - 0.8)])])
        .extrude(2.0 * hb_m + 2.0)
        .rotate([90.0, 0.0, 90.0])
        .translate([-hb_m - 1.0, 0.0, 0.0])
    )
    root = root - bevel_cut

    # Clean +X snap-latch detent pocket (+0.40 mm clearance from dock tooth -> 0 interference!)
    x_det = DOCK_CFG["dove_bot_hx"] - DOCK_CFG["latch_tooth_dx"] - 0.40  # 9.20 mm
    det_cut = _box(m3d, x_det, hb_m + 1.0, ry0 - 0.5, DOCK_CFG["latch_tip_y"] + 1.8, -0.5, rh + 1.0)
    root = root - det_cut

    # Smooth rounded front neck bridge emerging cleanly past open dock mouth (Y = -14.5 mm)
    nw = min(DOCK_CFG["neck_w"], 2.0 * ht_m - 0.25)
    neck = _rounded_box(
        m3d,
        -nw / 2.0,
        nw / 2.0,
        DOCK_CFG["neck_y0"],
        ry0 + 1.8,
        0.0,
        rh,
        r_bl=1.4,
        r_br=1.4,
        r_tr=0.8,
        r_tl=0.8,
        r_top=0.65,
        r_bot=0.25,
        n_top=4,
        arc_segs=8,
    )
    return _union(m3d, [root, neck])


# ---------------------------------------------------------------------------
# 3. Minimalist Rounded Pill Fit-Check Coupon (`so101_fit_coupon.stl`)
# ---------------------------------------------------------------------------

def build_fit_coupon():
    """Build ~2 g minimalist rounded pill coupon testing BOTH STS3215 horn BCDs AND dovetail slide."""
    import manifold3d as m3d

    hb_m, ht_m = _male_dovetail_half_widths()
    segs = DOCK_CFG["cyl_segs"]

    # Compact 10 mm stub of the exact male 39.8 deg dovetail (Y = 0..10 mm, Z = 0..5.8 mm)
    stub_xz = [(-hb_m, 0.0), (hb_m, 0.0), (ht_m, DOCK_CFG["root_h"]), (-ht_m, DOCK_CFG["root_h"])]
    stub = _extrude_xz_along_y(m3d, stub_xz, 0.0, 10.0)
    stub_bevel = (
        m3d.CrossSection([_ensure_ccw([(9.2, 6.2), (10.5, 6.2), (10.5, 5.0)])])
        .extrude(2.0 * hb_m + 2.0)
        .rotate([90.0, 0.0, 90.0])
        .translate([-hb_m - 1.0, 0.0, 0.0])
    )
    stub = stub - stub_bevel

    # Serene unified rounded pill gauge plate (Z = 0..3.2 mm, R = 11.2 mm smooth front arc)
    yc = -11.0
    pill = _rounded_box(
        m3d,
        -11.2,
        11.2,
        yc - 11.2,
        2.5,
        0.0,
        3.2,
        r_bl=11.0,
        r_br=11.0,
        r_tr=3.2,
        r_tl=3.2,
        r_top=0.75,
        r_bot=0.25,
        n_top=4,
        arc_segs=14,
    )
    body = _union(m3d, [stub, pill])

    r_pilot = DOCK_CFG["horn_center_d"] / 2.0
    cuts = [
        _cyl(m3d, 0.0, yc, r_pilot, -1.0, 4.2, segs=segs),
        _cone(m3d, 0.0, yc, r_pilot, r_pilot + 0.5, 2.7, 3.3, segs=segs),
    ]
    r_m2 = DOCK_CFG["horn_m2_d"] / 2.0
    for deg in (0.0, 90.0, 180.0, 270.0):
        a = math.radians(deg)
        cx, cy = DOCK_CFG["horn_bcd_16_r"] * math.cos(a), yc + DOCK_CFG["horn_bcd_16_r"] * math.sin(a)
        cuts.append(_cyl(m3d, cx, cy, r_m2, -1.0, 4.2, segs=24))
        cuts.append(_cyl(m3d, cx, cy, DOCK_CFG["horn_cbore_16_d"] / 2.0, 2.2, 4.0, segs=24))
    for deg in (45.0, 135.0, 225.0, 315.0):
        a = math.radians(deg)
        cx, cy = DOCK_CFG["horn_bcd_12_r"] * math.cos(a), yc + DOCK_CFG["horn_bcd_12_r"] * math.sin(a)
        cuts.append(_cyl(m3d, cx, cy, r_m2, -1.0, 4.2, segs=24))
        cuts.append(_cyl(m3d, cx, cy, DOCK_CFG["horn_cbore_12_d"] / 2.0, 2.2, 4.0, segs=24))
    return body - _union(m3d, cuts)


# ---------------------------------------------------------------------------
# 4. Five Compositional Sculptural Mechanical Organ Primitives (anchored on root!)
# ---------------------------------------------------------------------------

def _build_smooth_flared_neck(
    m3d,
    y_back: float,
    y_front: float,
    hx_back: float,
    hx_front: float,
    z0: float,
    z1: float,
    *,
    flare_power: float = 1.85,
    r_top: float = 1.35,
    r_bot: float = 0.35,
    n_steps: int = 16,
):
    """Build a serene concave-flared organic transition neck flowing smoothly into an organ body."""
    prof = _smooth_z_profile(z0, z1, r_top=r_top, r_bot=r_bot, n_top=5)
    slices = []
    for inset, z in prof:
        yb = y_back - inset * 0.7
        yf = y_front + inset * 0.4
        left_side: list[tuple[float, float]] = []
        right_side: list[tuple[float, float]] = []
        for k in range(n_steps + 1):
            u = k / n_steps  # 0 at back (adapter) -> 1 at front (organ)
            y = yb + (yf - yb) * u
            # Smooth concave organic shoulder flare
            w = hx_back + (hx_front - hx_back) * (u ** flare_power)
            w = max(0.35, w - inset)
            right_side.append((w, y))
            left_side.append((-w, y))
        ring = right_side + list(reversed(left_side))
        slices.append((ring, z))
    return _loft_rings_z(m3d, slices)


def build_cylindrical_cradle_jaw(params: dict[str, Any]):
    """Primitive 1: Fluid continuously tapered smooth crescent cradle jaw (Gen 1 baseline vs Gen 2)."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    d_target = float(params.get("target_diam_mm", 66.0))
    gap = float(params.get("jaw_gap_mm", 0.5))
    wall = float(params.get("wall_mm", 3.8))
    h = float(params.get("height_mm", 12.0))
    arc_deg = float(params.get("arm_arc_deg", 112.0))
    ridge_d = float(params.get("ridge_depth_mm", 0.0))
    ridge_pitch = float(params.get("ridge_pitch_mm", 6.4))
    gusset = float(params.get("root_gusset_mm", 0.0))
    spine_taper = float(params.get("spine_taper_mm", 0.0))

    r_tip = d_target / 2.0 + gap       # Innermost contact radius (wave crests if scalloped)
    r_in_base = r_tip + ridge_d        # Inner valley radius behind waves
    y_throat = DOCK_CFG["neck_y0"] - 4.0  # -21.8 mm (clears dock front & flush latch cleanly!)
    cy = y_throat - r_in_base

    has_waves = ridge_d > 0.05 and ridge_pitch > 0.5
    # High-resolution smooth arc so sinusoidal scallops & outer crescent curve look sculpted!
    if has_waves:
        arc_len = r_in_base * (2.0 * math.radians(arc_deg - 10.0))
        n_waves = max(8, int(round(arc_len / ridge_pitch)))
        n_seg = max(144, n_waves * 12)
    else:
        n_waves = 0
        n_seg = 96

    a_start = math.radians(90.0 - arc_deg)
    a_end = math.radians(90.0 + arc_deg)

    # Build the ENTIRE crescent jaw as ONE continuous smooth sculptural ribbon!
    # Moving from right tip (a_start) over crown (90 deg) to left tip (a_end), tangent runs CCW:
    #   +Normal points INWARD toward cylinder center `(0, cy)` -> left width = inner half-thickness!
    #   -Normal points OUTWARD away from cylinder center     -> right width = outer half-thickness!
    centerline: list[tuple[float, float]] = []
    hw_in: list[float] = []
    hw_out: list[float] = []

    w_crown = wall + spine_taper           # 5.2 mm at Gen 2 crown, 2.4 mm at Gen 1
    w_tip = max(2.2, wall * 0.72) if spine_taper > 0.05 else wall  # 2.74 mm graceful rounded tips

    for i in range(n_seg + 1):
        s = i / n_seg                      # 0.0 (right tip) -> 0.5 (crown) -> 1.0 (left tip)
        u_sym = abs(2.0 * s - 1.0)         # 0.0 at crown -> 1.0 at both tips
        a = a_start + (a_end - a_start) * s

        # Smooth continuous outer crescent thickness taper (C^2 cosine blend, ZERO boxy ribs!)
        taper_blend = 0.5 * (1.0 + math.cos(math.pi * u_sym))
        w_local = w_tip + (w_crown - w_tip) * (taper_blend ** 1.15)
        r_out = r_in_base + w_local

        # Clean continuous sinusoidal scalloped anti-slip waves on inner jaw face (blended smoothly to 0 at tips!)
        if has_waves:
            # Smooth Hann-style end taper over outer 9% near tips so waves melt organically into rounded tips
            if u_sym < 0.86:
                env = 1.0
            elif u_sym < 0.96:
                et = (u_sym - 0.86) / 0.10
                env = 0.5 * (1.0 + math.cos(math.pi * et))
            else:
                env = 0.0
            # Wave phase anchored symmetrically at crown (s = 0.5 -> trough or crest symmetric!)
            phase = 2.0 * math.pi * n_waves * ((s - 0.5) / 0.88)
            # Cosine wave: 0 at crest (r_tip), ridge_d at valley (r_in_base) -> strictly >= r_tip!
            wave_in = env * ridge_d * 0.5 * (1.0 + math.cos(phase))
            r_in = r_in_base - wave_in
        else:
            r_in = r_in_base

        r_mid = 0.5 * (r_in + r_out)
        hw = 0.5 * (r_out - r_in)
        centerline.append((r_mid * math.cos(a), cy + r_mid * math.sin(a)))
        hw_in.append(hw)
        hw_out.append(hw)

    crescent = _smooth_swept_ribbon_z(
        m3d,
        centerline,
        hw_in,
        hw_out,
        0.0,
        h,
        r_top=1.45 if spine_taper > 0.05 else 0.85,
        r_bot=0.38 if spine_taper > 0.05 else 0.28,
        n_top=5,
        cap_segs=12,
    )

    # Smooth concave-flared organic shoulder neck merging seamlessly from adapter root into crescent crown
    # Kept strictly clear of dock front face (Y = -14.50) & flush latch paddle (X >= 14.5, Y >= -18.5)!
    y_neck_back = DOCK_CFG["root_y_min"] - 1.50  # -15.00 mm (0.50 mm clear of dock front face!)
    y_jaw_crown = cy + r_in_base + w_crown * 0.55
    hx_flare = (14.2 if gusset > 0.5 else 6.8)
    neck_flare = _build_smooth_flared_neck(
        m3d,
        y_back=y_neck_back,
        y_front=y_jaw_crown - 2.6,
        hx_back=5.35,
        hx_front=hx_flare,
        z0=0.0,
        z1=h,
        flare_power=2.1 if gusset > 0.5 else 1.4,
        r_top=1.45 if gusset > 0.5 else 0.85,
        r_bot=0.35,
        n_steps=18,
    )
    # Trim neck cleanly against inner can bore radius so it never encroaches on cylinder clearance!
    neck_trimmed = neck_flare - _cyl(m3d, 0.0, cy, r_in_base + 0.15, -1.0, h + 1.0, segs=96)

    return _union(m3d, [root, neck_trimmed, crescent])


def build_finray_compliant_finger(params: dict[str, Any]):
    """Primitive 2: Fluid organic arched-yoke compliant FinRay gripping fingers (zero boxy blocks!)."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    flen = float(params.get("finger_len_mm", 52.0))
    gap_x = float(params.get("finger_gap_mm", 24.0))
    wall = float(params.get("wall_mm", 2.1))
    h = float(params.get("height_mm", 12.0))
    n_ribs = int(params.get("n_ribs", 4))

    parts = [root]
    y_neck = DOCK_CFG["root_y_min"] - 1.50  # -15.0 mm (clears dock front!)
    y_yoke = DOCK_CFG["latch_paddle_y"] - 2.4  # -20.0 mm (clears curved latch paddle cleanly!)

    # Smooth curved organic arch yoke sweeping out to both finger roots
    hx_yoke = gap_x / 2.0 + 7.2
    yoke_pts: list[tuple[float, float]] = []
    yoke_hw: list[float] = []
    for k in range(25):
        u = -1.0 + 2.0 * (k / 24.0)  # -1 .. +1
        x = hx_yoke * u
        y = y_yoke - 2.4 * (u * u)   # Gentle swept-forward organic arch
        w = 3.2 - 0.7 * (u * u)      # Gently tapers from 6.4 mm center to 5.0 mm shoulders
        yoke_pts.append((x, y))
        yoke_hw.append(w)
    parts.append(_smooth_swept_ribbon_z(m3d, yoke_pts, yoke_hw, None, 0.0, h, r_top=1.25, r_bot=0.35, n_top=5))

    # Flared smooth organic neck joining root to curved yoke
    parts.append(
        _build_smooth_flared_neck(
            m3d,
            y_back=y_neck,
            y_front=y_yoke - 2.2,
            hx_back=5.35,
            hx_front=8.6,
            z0=0.0,
            z1=h,
            flare_power=1.6,
            r_top=1.25,
            r_bot=0.35,
        )
    )

    # Smoothly curved tapering compliant outer & inner flexures + rounded FinRay diagonal ribs
    for sgn in (-1.0, 1.0):
        p_in0 = (sgn * (gap_x / 2.0), y_yoke - 2.4)
        p_out0 = (sgn * (gap_x / 2.0 + 8.6), y_yoke - 3.6)
        p_tip = (sgn * (gap_x / 2.0 + 1.8), y_yoke - 2.4 - flen)

        # Gentle organic inward bow on outer flexure, subtle straight-to-curve inner contact face
        in_pts, out_pts = [], []
        in_hw, out_hw = [], []
        for k in range(15):
            t = k / 14.0
            bow_out = sgn * 1.6 * math.sin(math.pi * t)
            bow_in = -sgn * 0.5 * math.sin(math.pi * t)
            in_pts.append((p_in0[0] + t * (p_tip[0] - p_in0[0]) + bow_in, p_in0[1] + t * (p_tip[1] - p_in0[1])))
            out_pts.append((p_out0[0] + t * (p_tip[0] - p_out0[0]) + bow_out, p_out0[1] + t * (p_tip[1] - p_out0[1])))
            in_hw.append(0.5 * wall * (1.12 - 0.22 * t))
            out_hw.append(0.5 * wall * (1.28 - 0.30 * t))

        parts.append(_smooth_swept_ribbon_z(m3d, in_pts, in_hw, None, 0.0, h, r_top=0.80, r_bot=0.28, n_top=4))
        parts.append(_smooth_swept_ribbon_z(m3d, out_pts, out_hw, None, 0.0, h, r_top=0.85, r_bot=0.28, n_top=4))

        for k in range(1, n_ribs + 1):
            t_in = k / (n_ribs + 1.15)
            t_out = (k - 0.32) / (n_ribs + 1.15)
            qi = (
                p_in0[0] + t_in * (p_tip[0] - p_in0[0]) - sgn * 0.5 * math.sin(math.pi * t_in),
                p_in0[1] + t_in * (p_tip[1] - p_in0[1]),
            )
            qo = (
                p_out0[0] + t_out * (p_tip[0] - p_out0[0]) + sgn * 1.6 * math.sin(math.pi * t_out),
                p_out0[1] + t_out * (p_tip[1] - p_out0[1]),
            )
            parts.append(_smooth_strut_2d(m3d, qi, qo, max(1.5, wall * 0.78), None, 0.0, h - 0.6, r_top=0.55))

    return _union(m3d, parts)


def build_thin_object_scoop_wedge(params: dict[str, Any]):
    """Primitive 3: Fluid minimalist spatula/manta scoop wedge with curved sculpted perimeter guards."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    blen = float(params.get("blade_len_mm", 42.0))
    bw = float(params.get("blade_width_mm", 34.0))
    wall = float(params.get("wall_mm", 3.0))
    h = float(params.get("height_mm", 10.0))

    y_neck = DOCK_CFG["root_y_min"] - 1.50    # -15.0 mm
    y_start = DOCK_CFG["latch_paddle_y"] - 2.4  # -20.0 mm
    y_tip = y_start - blen

    # Smooth curved YZ spatula cross-section (flat on Z=0 -> 0 overhang; graceful top spline!)
    yz_pts = [
        (y_tip, 0.0),
        (y_start, 0.0),
        (y_start, h - 1.2),
        (y_start - 1.2, h),
        (y_start - 4.2, h * 0.92),
        (y_start - 7.8, wall * 1.45),
        (y_start - 13.5, wall),
        (y_start - 26.0, wall * 0.62),
        (y_tip + 4.0, 1.30),
        (y_tip, 0.80),
    ]
    wedge_raw = (
        m3d.CrossSection([_ensure_ccw(yz_pts)])
        .extrude(bw + 2.0)
        .rotate([90.0, 0.0, 90.0])
        .translate([-(bw + 2.0) / 2.0, 0.0, 0.0])
    )
    # Intersect with a serene rounded-shoulder spatula footprint (generous R=8 mm rear shoulders & R=5 mm front corners!)
    footprint = _rounded_box(
        m3d,
        -bw / 2.0,
        bw / 2.0,
        y_tip,
        y_start,
        -0.5,
        h + 1.0,
        r_bl=5.5,
        r_br=5.5,
        r_tr=9.0,
        r_tl=9.0,
        r_top=0.0,
        r_bot=0.0,
        arc_segs=14,
    )
    wedge = wedge_raw ^ footprint

    # Gently rising sculpted perimeter retention rails curving organically along left & right edges
    guards = []
    for sgn in (-1.0, 1.0):
        g_pts = [
            (sgn * (bw / 2.0 - 4.5), y_start - 2.6),
            (sgn * (bw / 2.0 - 1.5), y_start - 6.8),
            (sgn * (bw / 2.0 - 1.3), y_start - 16.0),
            (sgn * (bw / 2.0 - 1.4), y_start - 26.5),
            (sgn * (bw / 2.0 - 2.4), y_tip + 6.5),
        ]
        g_hw = [1.55, 1.35, 1.25, 1.15, 0.95]
        guard_full = _smooth_swept_ribbon_z(m3d, g_pts, g_hw, None, 0.0, h * 0.78, r_top=0.95, r_bot=0.25, n_top=4)
        # Taper guard Z height smoothly toward the tip using a smooth curved roof intersection
        roof_yz = [
            (y_tip, -0.5),
            (y_start + 1.0, -0.5),
            (y_start + 1.0, h),
            (y_start - 7.0, h * 0.84),
            (y_start - 18.0, h * 0.62),
            (y_tip + 9.0, h * 0.34),
            (y_tip + 3.0, 1.8),
        ]
        roof_clip = (
            m3d.CrossSection([_ensure_ccw(roof_yz)])
            .extrude(bw + 4.0)
            .rotate([90.0, 0.0, 90.0])
            .translate([-(bw + 4.0) / 2.0, 0.0, 0.0])
        )
        guards.append(guard_full ^ roof_clip)

    neck = _build_smooth_flared_neck(
        m3d,
        y_back=y_neck,
        y_front=y_start - 4.0,
        hx_back=5.35,
        hx_front=9.2,
        z0=0.0,
        z1=h,
        flare_power=1.6,
        r_top=1.25,
        r_bot=0.30,
    )
    return _union(m3d, [root, neck, wedge, *guards])


def build_narrow_gap_hook(params: dict[str, Any]):
    """Primitive 4: Continuous smoothly curved variable-width swan/J-hook (zero 90 deg corners!)."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    slen = float(params.get("shaft_len_mm", 50.0))
    wall = float(params.get("wall_mm", 4.6))
    hook_w = float(params.get("hook_reach_mm", 14.5))
    h = float(params.get("height_mm", 10.0))

    y_neck = DOCK_CFG["root_y_min"] - 1.50  # -15.0 mm
    y0 = DOCK_CFG["neck_y0"]                # -17.8 mm
    y_bend = y0 - slen + 7.2
    r_bend = hook_w * 0.50                  # Smooth ~7.25 mm circular J-bend radius!

    # Single continuous G1/G2-smooth centerline from flared root down sleek shaft around semicircular J-bend!
    pts: list[tuple[float, float]] = []
    hw: list[float] = []

    # 1. Straight tapering shaft (y0 -> y_bend)
    n_shaft = 14
    for k in range(n_shaft):
        t = k / n_shaft
        y = y0 + (y_bend - y0) * t
        # Smooth organic taper from wide shoulder (5.35 mm half-width) down to sleek spine (wall/2)
        w = (wall / 2.0) + (5.20 - wall / 2.0) * ((1.0 - t) ** 2.6)
        pts.append((0.0, y))
        hw.append(w)

    # 2. Continuous smooth 180 deg circular J-hook curve (centered at (r_bend, y_bend))
    n_arc = 18
    for k in range(n_arc + 1):
        u = k / n_arc
        a = math.pi + math.pi * u  # pi (0, y_bend) -> 3pi/2 (r_bend, y_bend-r_bend) -> 2pi (2*r_bend, y_bend)
        pts.append((r_bend + r_bend * math.cos(a), y_bend + r_bend * math.sin(a)))
        hw.append((wall / 2.0) * (1.0 - 0.14 * u))

    # 3. Gentle rounded upturned hook retention tip
    for k in range(1, 5):
        u = k / 4.0
        pts.append((2.0 * r_bend, y_bend + 4.8 * u))
        hw.append((wall / 2.0) * (0.86 - 0.08 * u))

    hook_body = _smooth_swept_ribbon_z(m3d, pts, hw, None, 0.0, h, r_top=1.30, r_bot=0.35, n_top=5, cap_segs=10)
    neck = _build_smooth_flared_neck(
        m3d,
        y_back=y_neck,
        y_front=y0 - 4.0,
        hx_back=5.35,
        hx_front=5.20,
        z0=0.0,
        z1=h,
        flare_power=1.2,
        r_top=1.30,
        r_bot=0.35,
    )
    return _union(m3d, [root, neck, hook_body])


def build_switch_pusher_tip(params: dict[str, Any]):
    """Primitive 5: Serene continuously tapered ergonomic stylus / rounded dome actuator probe."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    tlen = float(params.get("tip_len_mm", 38.0))
    wall = float(params.get("wall_mm", 6.4))
    h = float(params.get("height_mm", 10.0))

    y_neck = DOCK_CFG["root_y_min"] - 1.50  # -15.0 mm
    y0 = DOCK_CFG["neck_y0"]                # -17.8 mm
    y_tip = y0 - tlen

    # Smooth sculpted stylus profile: gracefully waisted body swelling softly into rounded tactile dome tip!
    n_pts = 24
    pts: list[tuple[float, float]] = []
    hw: list[float] = []
    for k in range(n_pts + 1):
        t = k / n_pts
        y = y_neck - 0.8 + (y_tip - (y_neck - 0.8)) * t
        # Calm organic waist tapering from 5.35 -> 3.10 mm then gently swelling into 4.30 mm rounded stylus dome
        base_taper = 5.35 * ((1.0 - t) ** 1.35) + (wall * 0.46) * (1.0 - (1.0 - t) ** 1.35)
        tip_swell = 1.45 * math.exp(-((t - 0.94) / 0.14) ** 2)
        pts.append((0.0, y))
        hw.append(base_taper + tip_swell)

    stylus = _smooth_swept_ribbon_z(m3d, pts, hw, None, 0.0, h, r_top=1.45, r_bot=0.35, n_top=5, cap_segs=14)
    return _union(m3d, [root, stylus])


PRIMITIVE_BUILDERS = {
    "cylindrical_cradle_jaw": build_cylindrical_cradle_jaw,
    "finray_compliant_finger": build_finray_compliant_finger,
    "thin_object_scoop_wedge": build_thin_object_scoop_wedge,
    "narrow_gap_hook": build_narrow_gap_hook,
    "switch_pusher_tip": build_switch_pusher_tip,
}


def compile_organ(params: dict[str, Any]):
    """Compile any of the 5 compositional mechanical primitives from a parameter dict."""
    prim = str(params["primitive"])
    if prim not in PRIMITIVE_BUILDERS:
        raise ValueError(f"Unknown primitive {prim!r}; allowed: {sorted(PRIMITIVE_BUILDERS)}")
    return PRIMITIVE_BUILDERS[prim](params)


# ---------------------------------------------------------------------------
# 3D Boolean Interference Verification (dock + mated organs + Phi 66 mm can!)
# ---------------------------------------------------------------------------

def run_3d_interference_check() -> dict[str, float]:
    """Verify 0.000 mm^3 3D interference when organs mate onto dock & wrap Phi 66 mm can."""
    import manifold3d as m3d

    dock = build_wrist_dock()
    z_mate = DOCK_CFG["base_z"] + DOCK_CFG["dove_z_clr"]  # +4.40 mm

    gen1 = compile_organ(GEN1_CAN_CLAW_PARAMS).translate([0.0, 0.0, z_mate])
    gen2 = compile_organ(GEN2_CAN_CLAW_PARAMS).translate([0.0, 0.0, z_mate])

    def _can_for(p: dict[str, Any]):
        r_in = float(p["target_diam_mm"]) / 2.0 + float(p["jaw_gap_mm"]) + float(p["ridge_depth_mm"])
        cy = DOCK_CFG["neck_y0"] - 4.0 - r_in
        return _cyl(m3d, 0.0, cy, float(p["target_diam_mm"]) / 2.0, 0.0, 50.0, segs=64)

    can1 = _can_for(GEN1_CAN_CLAW_PARAMS)
    can2 = _can_for(GEN2_CAN_CLAW_PARAMS)

    finray = compile_organ({"primitive": "finray_compliant_finger"}).translate([0.0, 0.0, z_mate])
    scoop = compile_organ({"primitive": "thin_object_scoop_wedge"}).translate([0.0, 0.0, z_mate])
    hook = compile_organ({"primitive": "narrow_gap_hook"}).translate([0.0, 0.0, z_mate])
    pusher = compile_organ({"primitive": "switch_pusher_tip"}).translate([0.0, 0.0, z_mate])

    pairs = [
        ("dock_vs_gen1_mated", dock, gen1),
        ("dock_vs_gen2_mated", dock, gen2),
        ("gen1_vs_66mm_can", gen1, can1),
        ("gen2_vs_66mm_can", gen2, can2),
        ("dock_vs_finray_mated", dock, finray),
        ("dock_vs_scoop_mated", dock, scoop),
        ("dock_vs_hook_mated", dock, hook),
        ("dock_vs_pusher_mated", dock, pusher),
    ]
    return {name: float((a ^ b).volume()) for name, a, b in pairs}


# ---------------------------------------------------------------------------
# Deterministic Binary STL Export
# ---------------------------------------------------------------------------

def _shift_to_print_origin(man):
    man = man.simplify(5e-4)
    bb = man.bounding_box()
    return man.translate([-bb[0], -bb[1], -bb[2]])


def manifold_to_trimesh(man):
    import numpy as np
    import trimesh

    mesh_data = man.to_mesh64()
    verts = np.asarray(mesh_data.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh_data.tri_verts, dtype=np.int64)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    tm.fix_normals()
    return tm


def write_deterministic_stl(tm, out_path: Path, header_text: str) -> bytes:
    """Write bit-for-bit deterministic binary STL (80-byte header, float32, 0 dup-vertex tris)."""
    import numpy as np

    header = header_text.encode("ascii")[:80].ljust(80, b"\x00")
    tris = np.asarray(tm.triangles, dtype=np.float32)
    norms = np.asarray(tm.face_normals, dtype=np.float32)

    keep: list[int] = []
    for i in range(len(tris)):
        v0 = (float(tris[i][0][0]), float(tris[i][0][1]), float(tris[i][0][2]))
        v1 = (float(tris[i][1][0]), float(tris[i][1][1]), float(tris[i][1][2]))
        v2 = (float(tris[i][2][0]), float(tris[i][2][1]), float(tris[i][2][2]))
        if v0 != v1 and v1 != v2 and v2 != v0:
            keep.append(i)

    n = len(keep)
    buf = bytearray(84 + 50 * n)
    buf[0:80] = header
    struct.pack_into("<I", buf, 80, n)
    offset = 84
    for i in keep:
        nx, ny, nz = norms[i]
        v0, v1, v2 = tris[i]
        struct.pack_into(
            "<12fH",
            buf,
            offset,
            float(nx),
            float(ny),
            float(nz),
            float(v0[0]),
            float(v0[1]),
            float(v0[2]),
            float(v1[0]),
            float(v1[1]),
            float(v1[2]),
            float(v2[0]),
            float(v2[1]),
            float(v2[2]),
            0,
        )
        offset += 50
    data = bytes(buf)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    return data


def main(argv: list[str] | None = None) -> int:
    default_dir = Path(__file__).resolve().parent.parent / "stl"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=default_dir, help="Output directory for STLs")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing STLs match deterministic generation and 0.000 mm^3 8-pair interference",
    )
    parser.add_argument(
        "--calibration-file",
        type=Path,
        default=None,
        help="Optional PRINTER_CALIBRATION.json from rwc_metrology.py to auto-compensate CAD dimensions",
    )
    parser.add_argument("--printer", default="Bambu Lab P2S", help="Printer model key in PRINTER_CALIBRATION.json")
    parser.add_argument("--material", default="PLA", help="Filament material key in PRINTER_CALIBRATION.json")
    parser.add_argument("--nozzle-mm", type=float, default=0.4, help="Nozzle diameter key in PRINTER_CALIBRATION.json")
    parser.add_argument(
        "--dry-run-calibration",
        action="store_true",
        help="Print compensated DOCK_CFG JSON without requiring manifold3d/trimesh and exit",
    )
    parser.add_argument(
        "--emit-work-order",
        type=Path,
        default=None,
        help="Optional path to write a pre-registered calibrated WORK_ORDERS JSON manifest",
    )
    args = parser.parse_args(argv)

    cal_report: dict[str, Any] | None = None
    cal_diff: dict[str, dict[str, float]] = {}
    orig_dock_cfg = copy.deepcopy(DOCK_CFG)
    if args.calibration_file is not None:
        cal_report = load_calibration_offsets(
            args.calibration_file,
            printer=args.printer,
            material=args.material,
            nozzle_mm=args.nozzle_mm,
        )
        new_cfg, cal_diff = apply_dock_calibration(orig_dock_cfg, cal_report["offsets_mm"])
        DOCK_CFG.clear()
        DOCK_CFG.update(new_cfg)
        if args.dry_run_calibration:
            out_obj = {
                "calibration": cal_report,
                "dock_cfg_changes": cal_diff,
                "compensated_dock_cfg": {
                    k: DOCK_CFG[k]
                    for k in ("horn_center_d", "horn_m2_d", "horn_cbore_16_d", "horn_cbore_12_d", "dove_clr_perp", "root_h", "rail_z_top")
                },
            }
            if args.emit_work_order is not None:
                args.emit_work_order.parent.mkdir(parents=True, exist_ok=True)
                args.emit_work_order.write_text(json.dumps(out_obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(json.dumps(out_obj, indent=2, ensure_ascii=False))
            DOCK_CFG.clear()
            DOCK_CFG.update(orig_dock_cfg)
            return 0

    inter = run_3d_interference_check()
    max_inter = max(inter.values())
    assert max_inter < 1e-4, f"3D interference detected: {inter}"

    targets = [
        (
            "so101_wrist_dock.stl",
            _shift_to_print_origin(build_wrist_dock()),
            "RWC Organ Compiler R2: SO-101/STS3215 Capsule Quick-Change Dock (0-mag 0-sup)",
        ),
        (
            "so101_fit_coupon.stl",
            _shift_to_print_origin(build_fit_coupon()),
            "RWC Organ Compiler R2: SO-101/STS3215 2g Pill Fit-Check Coupon (0-support)",
        ),
        (
            "gen1_can_claw_smooth.stl",
            _shift_to_print_origin(compile_organ(GEN1_CAN_CLAW_PARAMS)),
            "RWC Organ Compiler R2: Gen 1 Smooth Can Claw (Phi66mm baseline, 0-sup)",
        ),
        (
            "gen2_can_claw_ridged.stl",
            _shift_to_print_origin(compile_organ(GEN2_CAN_CLAW_PARAMS)),
            "RWC Organ Compiler R2: Gen 2 Tapered Scalloped Crescent Can Claw (Phi66mm)",
        ),
    ]

    if args.check:
        import tempfile

        for fname, man, hdr in targets:
            tm = manifold_to_trimesh(man)
            assert tm.is_watertight and tm.is_volume, f"{fname} not watertight/volume"
            assert abs(float(tm.bounds[0][2])) < 1e-4, f"{fname} min_z != 0"
            with tempfile.TemporaryDirectory(prefix="rwc-org-") as tmp:
                expected = write_deterministic_stl(tm, Path(tmp) / fname, hdr)
            target = args.out_dir / fname
            if not target.exists() or target.read_bytes() != expected:
                print(f"MISMATCH: {target}")
                return 1
            print(f"OK deterministic match: {target.name} ({len(expected)} B)")
        print(f"OK 3D boolean interference: max={max_inter:.6f} mm^3 across {len(inter)} pairs")
        return 0

    for fname, man, hdr in targets:
        tm = manifold_to_trimesh(man)
        assert tm.is_watertight, f"{fname} not watertight"
        assert tm.is_volume, f"{fname} not valid volume"
        assert abs(float(tm.bounds[0][2])) < 1e-4, f"{fname} min_z != 0: {tm.bounds[0][2]}"
        out_path = args.out_dir / fname
        data = write_deterministic_stl(tm, out_path, hdr)
        sha = hashlib.sha256(data).hexdigest()
        dims = tm.bounds[1] - tm.bounds[0]
        n_written = (len(data) - 84) // 50
        print(
            f"Wrote {out_path.name} ({len(data)} B, sha256={sha[:12]}) | "
            f"bbox={dims[0]:.2f}x{dims[1]:.2f}x{dims[2]:.2f} mm | "
            f"V={tm.volume / 1000.0:.2f} cm3 | faces={n_written} | "
            f"watertight={tm.is_watertight} | bodies={len(tm.split(only_watertight=False))}"
        )

    lm = compute_latch_mechanics("PETG")
    m1_5 = check_fdm_mechanics(GEN1_CAN_CLAW_PARAMS, load_n=5.0)
    m1_10 = check_fdm_mechanics(GEN1_CAN_CLAW_PARAMS, load_n=10.0)
    m2_10 = check_fdm_mechanics(GEN2_CAN_CLAW_PARAMS, load_n=10.0)
    m2_10_z = check_fdm_mechanics(GEN2_CAN_CLAW_PARAMS, load_n=10.0, print_orientation="upright_z")
    print(
        f"Latch (PETG XY): strain={lm['root_strain_pct']:.2f}%, stress={lm['root_stress_mpa']:.1f} MPa "
        f"(SF_XY={lm['sf_xy']:.2f}), push={lm['push_in_force_n']:.1f} N, "
        f"pull={lm['pull_out_force_n']:.1f} N (min_mu0.18={lm['pull_out_min_mu018_n']:.1f} N), "
        f"dovetail={lm['dovetail_overhang_deg']:.1f} deg"
    )
    print(
        f"Gen1 @5N: stress={m1_5['bending_stress_mpa']:.1f} MPa SF_XY={m1_5['sf_xy']:.2f} | "
        f"Gen1 @10N: stress={m1_10['bending_stress_mpa']:.1f} MPa SF_XY={m1_10['sf_xy']:.2f} (passed={m1_10['passed']})"
    )
    print(
        f"Gen2 @10N (XY): stress={m2_10['bending_stress_mpa']:.1f} MPa SF_XY={m2_10['sf_xy']:.2f} (passed={m2_10['passed']}) | "
        f"Gen2 @10N (upright Z): SF_Z={m2_10_z['sf_z']:.2f} (passed={m2_10_z['passed']})"
    )
    print(f"3D interference max={max_inter:.6f} mm^3 across {len(inter)} pairs")
    if args.emit_work_order is not None:
        coupon_path = args.out_dir / "so101_fit_coupon.stl"
        manifest = {
            "schema_version": "0.1",
            "status": "open",
            "executor_type": "human",
            "printer": {"model": args.printer, "nozzle_mm": args.nozzle_mm, "loaded_filament_material": args.material},
            "calibration_applied": cal_report,
            "dock_cfg_changes": cal_diff,
            "artifact": {
                "stl_path": str(coupon_path),
                "stl_sha256": hashlib.sha256(coupon_path.read_bytes()).hexdigest() if coupon_path.exists() else None,
            },
        }
        args.emit_work_order.parent.mkdir(parents=True, exist_ok=True)
        args.emit_work_order.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.calibration_file is not None:
        DOCK_CFG.clear()
        DOCK_CFG.update(orig_dock_cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
