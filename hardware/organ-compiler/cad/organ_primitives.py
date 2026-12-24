#!/usr/bin/env python3
"""RealWorldClaw Organ Compiler (`hardware/organ-compiler/cad/organ_primitives.py`).

Pure-3D-printed, zero-PCB, zero-loose-magnet quick-change wrist dock for Feetech STS3215 /
SO-101 + 5 compositional mechanical organ primitives + first-principles FDM anisotropy
stress & snap-latch mechanics checker.

Key design guarantees (design stage — unprinted, verified in CAD/PrusaSlicer only):
  - ZERO loose magnets (eliminates 16 CFR Part 1262 magnet ingestion hazard).
  - Universal STS3215 25T horn mount: supports BOTH standard 4x M2 @ Phi 16.0 mm BCD (0/90/180/270 deg)
    AND Waveshare ST3215 4x M2 @ Phi 12.0 mm BCD (45/135/225/315 deg) + Phi 6.2 mm center pilot.
  - XY-plane structural fiber alignment: BOTH the dock's compliant cantilever snap-latch AND every
    compiled organ jaw/finger/hook print flat on Z = 0.00 mm so bending loads ride strong XY
    perimeters (PETG 45 MPa) instead of weak Z-layer seams (PETG 20 MPa).
  - 39.8 deg self-supporting dovetail slide (all overhangs < 45 deg -> 0.00 g PrusaSlicer support).
  - Immutable `organ_adapter_root`: guarantees 0.000 mm^3 mated interference across all 5 primitives.

Usage:
    /opt/homebrew/bin/python3.12 -B organ_primitives.py [--out-dir ../stl] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import math
import struct
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Material & FDM Anisotropy Constants (PETG desktop FDM, design estimates)
# ---------------------------------------------------------------------------

MATERIALS: dict[str, dict[str, float]] = {
    "PETG": {
        "e_mpa": 2000.0,
        "sigma_xy_mpa": 45.0,     # Conservative XY-plane tensile/flexural strength
        "sigma_z_mpa": 20.0,      # Conservative Z-layer interlayer bond strength
        "strain_elastic_max": 0.020,  # 2.0% cyclic elastic limit for compliant latches
        "mu_friction": 0.25,      # PETG-on-PETG dry sliding friction coefficient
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
    # STS3215 servo horn base plate (Z = 0.00 .. 4.00 mm)
    "base_z": 4.00,
    "dock_y_min": -14.0,          # Open front mouth of dovetail
    "dock_y_max": 17.0,           # Rear stop wall outer face (inner stop at Y = +13.75 mm)
    "stop_y_inner": 13.75,
    "dock_half_x": 15.0,          # Outer width = 30.0 mm (left -15..+15 right; latch sits on +X)
    "rail_z_top": 10.00,          # Top of female dovetail rails (6.00 mm dovetail depth)
    # Dual STS3215 25T horn bolt circles (centered at X=0, Y=0)
    "horn_center_d": 6.20,        # Center M3 horn screw / boss pilot clearance
    "horn_bcd_16_r": 8.00,        # Standard 25T horn: 4x M2 @ Phi 16.0 mm (0/90/180/270 deg)
    "horn_bcd_12_r": 6.00,        # Waveshare ST3215 horn: 4x M2 @ Phi 12.0 mm (45/135/225/315 deg)
    "horn_m2_d": 2.30,            # FDM M2 clearance bore
    # Female 39.8 deg dovetail profile in XZ (Z = 4.00 .. 10.00 mm, narrows upward -> 0 support!)
    "dove_bot_hx": 11.20,         # Half-width at Z = 4.00 mm (22.40 mm wide)
    "dove_top_hx": 6.20,          # Half-width at Z = 10.00 mm (12.40 mm mouth -> slope 39.8 deg!)
    "dove_clr_perp": 0.25,        # Perpendicular slip clearance between male & female flanks
    "dove_z_clr": 0.20,           # Vertical floor clearance (organ Z=0 sits at dock Z=4.20 mm)
    "dove_y_clr": 0.25,           # Rear stop clearance (organ rear Y=+13.50 vs dock +13.75 mm)
    # Male adapter root (organ coords: Z = 0.00 .. 5.80 mm, Y = -13.50 .. +13.50 mm)
    "root_y_min": -13.50,
    "root_y_max": 13.50,
    "root_h": 5.80,
    # XY-plane compliant cantilever snap-latch on +X side of dock (Z = 0.00 .. 6.00 mm!)
    "latch_z_top": 6.00,          # Beam height b = 6.00 mm in Z
    "latch_root_y": 10.0,         # Anchor point on right outer wall (+X)
    "latch_tip_y": -12.0,         # Tooth center Y -> effective length L = 22.0 mm
    "latch_paddle_y": -18.0,      # One-handed thumb release paddle extension
    "latch_beam_t": 2.20,         # Radial thickness t = 2.20 mm in X
    "latch_slot_w": 1.60,         # Clear deflection slot behind cantilever
    "latch_tooth_dx": 1.60,       # Radial engagement depth delta = 1.60 mm into organ detent
    "latch_lead_deg": 30.0,       # Push-in ramp angle (gentle 1-handed click-in)
    "latch_ret_deg": 68.0,        # Pull-out retention angle (>= 15 N pull-out lock!)
    # Organ front neck bridge (starts cleanly past open dock mouth at Y = -14.5 mm)
    "neck_y0": -17.50,
    "neck_y1": -13.00,
    "neck_w": 12.00,
    "cyl_segs": 48,
}

# Canonical Gen 1 vs Gen 2 Can-Claw Specifications (Ø66.0 mm aluminum beverage can)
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
    "material": "PETG",
}

GEN2_CAN_CLAW_PARAMS: dict[str, Any] = {
    "name": "gen2_can_claw_ridged",
    "primitive": "cylindrical_cradle_jaw",
    "generation": 2,
    "target_diam_mm": 66.0,
    "jaw_gap_mm": 0.5,            # Tightened -2.5 mm vs Gen 1 -> inner ridge tip R = 33.5 mm
    "wall_mm": 3.8,               # Thickened root 2.4 -> 3.8 mm (2.51x base section modulus!)
    "height_mm": 12.0,            # Same Z height as Gen 1 -> stays < 60 min print-time safety gate!
    "arm_arc_deg": 114.0,         # Deeper wrap (+24 deg total) around Ø66 mm can
    "ridge_depth_mm": 1.2,        # +1.2 mm sawtooth anti-slip micro-ridges
    "ridge_pitch_mm": 4.0,
    "root_gusset_mm": 2.0,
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
    """Evaluate FDM anisotropic cantilever bending stress sigma = M*y/I at organ root.

    Args:
        params: Primitive parameter dictionary (`wall_mm`, `height_mm`, `target_diam_mm`, etc.).
        load_n: Normal gripping / tip force per arm (N; default 10 N, tested at 5 N and 10 N).
        print_orientation: `"flat_xy"` (layers parallel to bending plane -> XY 45 MPa) or
            `"upright_z"` (bending across Z-layer seams -> Z 20 MPa).
        min_sf: Minimum required safety factor (default 2.0).
    """
    mat_name = str(params.get("material", "PETG"))
    mat = MATERIALS[mat_name]
    wall = float(params.get("wall_mm", 3.0))
    height = float(params.get("height_mm", 12.0))
    gusset = float(params.get("root_gusset_mm", 0.0))
    prim = str(params.get("primitive", "cylindrical_cradle_jaw"))

    # Effective cantilever moment arm L_arm (mm) from jaw root to contact centroid
    if prim == "cylindrical_cradle_jaw":
        r_inner = float(params.get("target_diam_mm", 66.0)) / 2.0 + float(params.get("jaw_gap_mm", 1.0))
        l_arm = r_inner + 6.0  # Distance from throat root to mid-can contact
    elif prim == "finray_compliant_finger":
        l_arm = float(params.get("finger_len_mm", 55.0)) * 0.70
    elif prim == "thin_object_scoop_wedge":
        l_arm = float(params.get("blade_len_mm", 45.0)) * 0.65
    elif prim == "narrow_gap_hook":
        l_arm = float(params.get("shaft_len_mm", 52.0))
    else:
        l_arm = float(params.get("tip_len_mm", 40.0))

    # Effective bending depth at root (includes local root gusset fillet contribution)
    h_eff = wall + 0.35 * gusset
    # Rectangular section modulus S = b * h^2 / 6 (b = Z height, h = in-plane bending thickness)
    section_mod_mm3 = (height * (h_eff ** 2)) / 6.0
    moment_nmm = load_n * l_arm
    sigma_mpa = moment_nmm / max(1e-6, section_mod_mm3)

    sf_xy = mat["sigma_xy_mpa"] / sigma_mpa
    sf_z = mat["sigma_z_mpa"] / sigma_mpa
    active_sf = sf_xy if print_orientation == "flat_xy" else sf_z

    # Printability wall check (>= 1.2 mm structural minimum for 0.4 mm nozzle)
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
# Manifold3D Geometry Helpers
# ---------------------------------------------------------------------------

def _union(m3d, parts: list):
    if len(parts) == 1:
        return parts[0]
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 48):
    return m3d.Manifold.cylinder(z1 - z0, r, r, circular_segments=segs).translate([x, y, z0])


def _prism_z(m3d, pts_xy: list[tuple[float, float]], z0: float, z1: float):
    # Ensure CCW winding
    area = 0.0
    for i in range(len(pts_xy)):
        x0, y0 = pts_xy[i]
        x1, y1 = pts_xy[(i + 1) % len(pts_xy)]
        area += x0 * y1 - x1 * y0
    if area < 0:
        pts_xy = list(reversed(pts_xy))
    return m3d.CrossSection([pts_xy]).extrude(z1 - z0).translate([0.0, 0.0, z0])


def _extrude_xz_along_y(m3d, pts_xz: list[tuple[float, float]], y0: float, y1: float):
    """Extrude a 2D polygon in XZ along Y from y0 to y1."""
    area = 0.0
    for i in range(len(pts_xz)):
        x0, z0 = pts_xz[i]
        x1, z1 = pts_xz[(i + 1) % len(pts_xz)]
        area += x0 * z1 - x1 * z0
    if area < 0:
        pts_xz = list(reversed(pts_xz))
    # CrossSection in XY -> rotate +90 deg around X maps (x, y, z) -> (x, -z, y)
    # So extrude along +Z by (y1 - y0), rotate +90 around X -> spans Y in [-(y1-y0), 0], translate Y by y1!
    return (
        m3d.CrossSection([pts_xz])
        .extrude(y1 - y0)
        .rotate([90.0, 0.0, 0.0])
        .translate([0.0, y1, 0.0])
    )


def _rounded_rect_pts(
    x0: float, x1: float, y0: float, y1: float, r: float, segs: int = 12
) -> list[tuple[float, float]]:
    r = max(0.0, min(r, (x1 - x0) / 2.0 - 1e-4, (y1 - y0) / 2.0 - 1e-4))
    if r <= 1e-5:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    corners = [
        (x1 - r, y0 + r, -math.pi / 2.0, 0.0),
        (x1 - r, y1 - r, 0.0, math.pi / 2.0),
        (x0 + r, y1 - r, math.pi / 2.0, math.pi),
        (x0 + r, y0 + r, math.pi, 1.5 * math.pi),
    ]
    pts: list[tuple[float, float]] = []
    for cx, cy, a0, a1 in corners:
        for i in range(segs + 1):
            a = a0 + (a1 - a0) * (i / segs)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _strut_2d(m3d, p0: tuple[float, float], p1: tuple[float, float], width: float, z0: float, z1: float):
    x0, y0 = p0
    x1, y1 = p1
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return _cyl(m3d, x0, y0, width / 2.0, z0, z1, segs=24)
    nx, ny = -dy / length * (width / 2.0), dx / length * (width / 2.0)
    quad = [
        (x0 - nx, y0 - ny),
        (x1 - nx, y1 - ny),
        (x1 + nx, y1 + ny),
        (x0 + nx, y0 + ny),
    ]
    return _union(
        m3d,
        [
            _prism_z(m3d, quad, z0, z1),
            _cyl(m3d, x0, y0, width / 2.0, z0, z1, segs=24),
            _cyl(m3d, x1, y1, width / 2.0, z0, z1, segs=24),
        ],
    )


def _male_dovetail_half_widths() -> tuple[float, float]:
    """Compute exact male dovetail (hx_bot, hx_top) with uniform perpendicular flank clearance."""
    dove_h = DOCK_CFG["rail_z_top"] - DOCK_CFG["base_z"]        # 6.00 mm
    dove_dx = DOCK_CFG["dove_bot_hx"] - DOCK_CFG["dove_top_hx"]  # 5.00 mm
    slope = dove_dx / dove_h                                     # 0.8333 (39.8 deg)
    cos_a = dove_h / math.hypot(dove_dx, dove_h)
    dx_clr = DOCK_CFG["dove_clr_perp"] / cos_a                   # horizontal clearance offset
    # Male bottom sits at Z_dock = base_z + dove_z_clr = 4.20 mm; male top at Z_dock = 10.00 mm
    z_off = DOCK_CFG["dove_z_clr"]
    hx_bot = (DOCK_CFG["dove_bot_hx"] - slope * z_off) - dx_clr
    hx_top = (DOCK_CFG["dove_bot_hx"] - slope * (z_off + DOCK_CFG["root_h"])) - dx_clr
    return (hx_bot, hx_top)


# ---------------------------------------------------------------------------
# 1. Immutable Quick-Change Wrist Dock (`so101_wrist_dock.stl`)
# ---------------------------------------------------------------------------

def build_wrist_dock():
    """Build STS3215 / SO-101 pure-3D-printed quick-change dovetail dock with XY snap-latch."""
    import manifold3d as m3d

    zb = DOCK_CFG["base_z"]          # 4.00 mm
    zt = DOCK_CFG["rail_z_top"]      # 10.00 mm
    y0 = DOCK_CFG["dock_y_min"]      # -14.0 mm
    y1 = DOCK_CFG["dock_y_max"]      # +17.0 mm
    ys = DOCK_CFG["stop_y_inner"]    # +13.75 mm
    hx = DOCK_CFG["dock_half_x"]     # 15.0 mm
    segs = DOCK_CFG["cyl_segs"]

    # Main dock block (Z = 0.00 .. 10.00 mm, rounded outer corners)
    base_pts = _rounded_rect_pts(-hx, hx, y0, y1, 2.5)
    body = _prism_z(m3d, base_pts, 0.0, zt)

    # Subtract female 39.8 deg dovetail channel from open front (Y = y0 - 1) to inner rear stop (Y = ys)
    # Channel narrows upward (bot ±11.20 -> top ±6.20), so slope = 39.8 deg < 45 deg -> 0.00 g support!
    hb = DOCK_CFG["dove_bot_hx"]
    ht = DOCK_CFG["dove_top_hx"]
    dove_pts_xz = [
        (-hb, zb),
        (hb, zb),
        (ht, zt + 0.2),
        (-ht, zt + 0.2),
    ]
    dove_cut = _extrude_xz_along_y(m3d, dove_pts_xz, y0 - 1.0, ys)
    body = body - dove_cut

    # Carve XY-plane compliant snap-latch slot on the +X side wall!
    # The latch cantilever lives at X = hx .. hx + slot + beam_t (external side cantilever -> zero
    # interference with the dovetail rail, full 22 mm beam length, prints 100% flat on Z = 0.00 mm!)
    slot_w = DOCK_CFG["latch_slot_w"]      # 1.60 mm
    beam_t = DOCK_CFG["latch_beam_t"]      # 2.20 mm
    lz = DOCK_CFG["latch_z_top"]           # 6.00 mm (Z = 0.0 .. 6.0 mm)
    y_root = DOCK_CFG["latch_root_y"]      # +10.0 mm
    y_tip = DOCK_CFG["latch_tip_y"]        # -12.0 mm
    y_pad = DOCK_CFG["latch_paddle_y"]     # -18.0 mm
    dx_tooth = DOCK_CFG["latch_tooth_dx"]  # 1.60 mm

    # Anchor bridge tying cantilever root into +X rear wall (Y = +10.0 .. +15.0, Z = 0..6.0)
    x_beam_in = hx + slot_w
    x_beam_out = x_beam_in + beam_t
    latch_anchor = _box(m3d, hx - 1.5, x_beam_out, y_root, y1 - 1.5, 0.0, lz)
    # Cantilever beam running forward along -Y from y_root to y_pad (Z = 0..6.0 mm -> pure XY bending!)
    latch_beam = _box(m3d, x_beam_in, x_beam_out, y_pad, y_root + 1.0, 0.0, lz)
    # One-handed textured thumb paddle flare at front tip (Y = y_pad .. y_tip - 1.5)
    paddle_pts = [
        (x_beam_out - 0.2, y_pad),
        (x_beam_out + 3.2, y_pad + 1.0),
        (x_beam_out + 3.2, y_pad + 5.2),
        (x_beam_out - 0.2, y_pad + 6.2),
    ]
    latch_paddle = _prism_z(m3d, paddle_pts, 0.0, lz)

    # Retention tooth projecting INWARD (-X) through a clean side window in the +X dock rail!
    # Window in +X dock rail: Y = -14.5 .. -9.0 mm, Z = 0..lz -> opens into the male organ detent notch!
    # Tooth tip reaches X = hb - dx_tooth = 11.20 - 1.60 = 9.60 mm (engages organ detent cleanly!)
    x_tooth_tip = hb - dx_tooth
    # Lead-in ramp (facing -Y, 30 deg) + steep retention face (facing +Y, 68 deg)
    y_t_front = y_tip - 1.8
    y_t_peak_lo = y_tip - 0.3
    y_t_peak_hi = y_tip + 0.5
    y_t_back = y_tip + 1.2
    tooth_pts = [
        (x_beam_in + 0.2, y_t_front - 0.8),
        (x_tooth_tip, y_t_peak_lo),
        (x_tooth_tip, y_t_peak_hi),
        (x_beam_in + 0.2, y_t_back),
    ]
    latch_tooth = _prism_z(m3d, tooth_pts, zb + 0.20, lz)  # Engages organ at Z = 4.2..6.0 (wait: Z_print!)
    # WAIT: tooth starting at Z = 4.20 mm would overhang at Z = 4.20 mm if empty underneath!
    # Make latch_tooth full height Z = 0.00 .. lz (6.00 mm) so it prints 100% FLAT on Z = 0.00 mm
    # with ZERO overhang (0.00 g support!), and cut a matching full-height Z = 0..6.5 mm pass-through
    # slot in the +X dock wall at Y = -14.5 .. -9.5 mm!
    latch_tooth = _prism_z(m3d, tooth_pts, 0.0, lz)

    # Cut full-height side pass-through window in +X dock rail from inside mouth edge (ht - 0.5) to outer wall
    # across Y = y0..y_tip+2.2 so ZERO overhanging upper rail nose floats above the snap-latch tooth!
    rail_win = _box(m3d, ht - 0.5, hx + 0.5, y0 - 1.0, y_tip + 2.2, -0.5, zt + 0.5)
    body = body - rail_win
    body = _union(m3d, [body, latch_anchor, latch_beam, latch_paddle, latch_tooth])

    # Subtract universal STS3215 25T horn bolt pattern (all vertical through-holes -> 0 overhang!)
    cuts = []
    # Center Phi 6.20 mm pilot / M3 screw bore
    cuts.append(_cyl(m3d, 0.0, 0.0, DOCK_CFG["horn_center_d"] / 2.0, -1.0, zb + 1.0, segs=segs))
    # 4x M2 @ Phi 16.0 mm BCD (0, 90, 180, 270 deg)
    r_m2 = DOCK_CFG["horn_m2_d"] / 2.0
    for deg in (0.0, 90.0, 180.0, 270.0):
        a = math.radians(deg)
        cuts.append(
            _cyl(
                m3d,
                DOCK_CFG["horn_bcd_16_r"] * math.cos(a),
                DOCK_CFG["horn_bcd_16_r"] * math.sin(a),
                r_m2,
                -1.0,
                zb + 1.0,
                segs=32,
            )
        )
    # 4x M2 @ Phi 12.0 mm BCD (45, 135, 225, 315 deg — Waveshare ST3215 metal round horn parity!)
    for deg in (45.0, 135.0, 225.0, 315.0):
        a = math.radians(deg)
        cuts.append(
            _cyl(
                m3d,
                DOCK_CFG["horn_bcd_12_r"] * math.cos(a),
                DOCK_CFG["horn_bcd_12_r"] * math.sin(a),
                r_m2,
                -1.0,
                zb + 1.0,
                segs=32,
            )
        )

    body = body - _union(m3d, cuts)
    return body


# ---------------------------------------------------------------------------
# 2. Immutable Male Organ Adapter Root (`build_organ_adapter_root()`)
# ---------------------------------------------------------------------------

def build_organ_adapter_root():
    """Build the immutable male 39.8 deg dovetail + snap-latch detent root (Z = 0..5.80 mm).

    In assembled dock coordinates, the organ sits translated by `(0, 0, DOCK_CFG['base_z'] + DOCK_CFG['dove_z_clr'])`
    = `(0, 0, +4.20 mm)`. Every primitive attaches cleanly to its front neck at `Y = -13.5..-17.5 mm`.
    """
    import manifold3d as m3d

    hb_m, ht_m = _male_dovetail_half_widths()
    rh = DOCK_CFG["root_h"]       # 5.80 mm
    ry0 = DOCK_CFG["root_y_min"]  # -13.50 mm
    ry1 = DOCK_CFG["root_y_max"]  # +13.50 mm

    # Male 39.8 deg dovetail prism (wide at Z=0 -> narrow at Z=5.80 -> ZERO overhang!)
    male_xz = [
        (-hb_m, 0.0),
        (hb_m, 0.0),
        (ht_m, rh),
        (-ht_m, rh),
    ]
    root = _extrude_xz_along_y(m3d, male_xz, ry0, ry1)

    # Subtract crisp +X snap-latch detent pocket matching dock's retention tooth with +0.25 mm clearance!
    # Dock tooth tip reaches X = hb - dx_tooth = 9.60 mm (Y = -13.8 .. -10.8 mm).
    # Cut detent pocket cleanly down to X = 9.20 mm (+0.40 mm clearance!) across Y = -14.0 .. -10.2 mm
    # so the tooth snaps right behind the front shoulder of the organ root with 0.000 mm^3 interference!
    x_det = DOCK_CFG["dove_bot_hx"] - DOCK_CFG["latch_tooth_dx"] - 0.40  # 9.20 mm
    det_cut = _box(m3d, x_det, hb_m + 1.0, ry0 - 0.5, DOCK_CFG["latch_tip_y"] + 1.8, -0.5, rh + 1.0)
    root = root - det_cut

    # Front neck bridge emerging cleanly from open dock mouth (Y = -17.5 .. -13.0, width 11.6 mm -> clears rails!)
    nw = min(DOCK_CFG["neck_w"], 2.0 * ht_m - 0.2)
    neck = _box(m3d, -nw / 2.0, nw / 2.0, DOCK_CFG["neck_y0"], ry0 + 1.5, 0.0, rh)
    return _union(m3d, [root, neck])


# ---------------------------------------------------------------------------
# 3. 5-Minute 3 g Fit-Check Coupon (`so101_fit_coupon.stl`)
# ---------------------------------------------------------------------------

def build_fit_coupon():
    """Build ~3 g quick-print fit coupon testing BOTH STS3215 horn BCDs AND dovetail slide."""
    import manifold3d as m3d

    hb_m, ht_m = _male_dovetail_half_widths()
    segs = DOCK_CFG["cyl_segs"]

    # Compact 10 mm stub of the exact male 39.8 deg dovetail (Y = 0..10 mm, Z = 0..5.8 mm)
    stub_xz = [(-hb_m, 0.0), (hb_m, 0.0), (ht_m, DOCK_CFG["root_h"]), (-ht_m, DOCK_CFG["root_h"])]
    stub = _extrude_xz_along_y(m3d, stub_xz, 0.0, 10.0)

    # Joined STS3215 dual-BCD horn test disc (centered at X=0, Y=-11.0, Z=0..3.0 mm, Phi 21 mm)
    yc = -11.0
    disc = _cyl(m3d, 0.0, yc, 10.5, 0.0, 3.0, segs=segs)
    bridge = _box(m3d, -8.5, 8.5, yc, 2.0, 0.0, 3.0)
    body = _union(m3d, [stub, disc, bridge])

    # Subtract center pilot + 4x M2 @ Phi 16 mm + 4x M2 @ Phi 12 mm
    cuts = [_cyl(m3d, 0.0, yc, DOCK_CFG["horn_center_d"] / 2.0, -1.0, 4.0, segs=segs)]
    r_m2 = DOCK_CFG["horn_m2_d"] / 2.0
    for deg in (0.0, 90.0, 180.0, 270.0):
        a = math.radians(deg)
        cuts.append(_cyl(m3d, DOCK_CFG["horn_bcd_16_r"] * math.cos(a), yc + DOCK_CFG["horn_bcd_16_r"] * math.sin(a), r_m2, -1.0, 4.0, segs=24))
    for deg in (45.0, 135.0, 225.0, 315.0):
        a = math.radians(deg)
        cuts.append(_cyl(m3d, DOCK_CFG["horn_bcd_12_r"] * math.cos(a), yc + DOCK_CFG["horn_bcd_12_r"] * math.sin(a), r_m2, -1.0, 4.0, segs=24))
    return body - _union(m3d, cuts)


# ---------------------------------------------------------------------------
# 4. Five Compositional Mechanical Organ Primitives (all anchored on root!)
# ---------------------------------------------------------------------------

def build_cylindrical_cradle_jaw(params: dict[str, Any]):
    """Primitive 1: Twin-arm cylindrical enveloping cradle jaw (supports smooth Gen 1 & micro-ridged Gen 2)."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    d_target = float(params.get("target_diam_mm", 66.0))
    gap = float(params.get("jaw_gap_mm", 0.5))
    wall = float(params.get("wall_mm", 3.6))
    h = float(params.get("height_mm", 14.0))
    arc_deg = float(params.get("arm_arc_deg", 116.0))
    ridge_d = float(params.get("ridge_depth_mm", 0.0))
    ridge_pitch = float(params.get("ridge_pitch_mm", 4.0))
    gusset = float(params.get("root_gusset_mm", 0.0))

    r_tip = d_target / 2.0 + gap       # Innermost contact radius (ridge tips if ridged)
    r_in = r_tip + ridge_d             # Smooth inner shell radius behind ridges
    r_out = r_in + wall                # Outer structural radius
    # Center the target cylinder cleanly forward of the neck bridge (Y_neck = -17.5 mm)
    y_throat = DOCK_CFG["neck_y0"] - 4.0  # -21.5 mm
    cy = y_throat - r_in                  # e.g. -56.2 mm for Gen 2

    parts = [root]

    # Build continuous C-ring spanning from +90 deg - arc_deg to +90 deg + arc_deg (centered at +Y root!)
    # Angles around (0, cy): +90 deg is toward the neck (+Y); symmetric arms sweep +/- arc_deg from +90!
    n_seg = max(48, int(round(arc_deg * 1.2)))
    a_start = math.radians(90.0 - arc_deg)
    a_end = math.radians(90.0 + arc_deg)
    outer_pts: list[tuple[float, float]] = []
    inner_pts: list[tuple[float, float]] = []
    for i in range(n_seg + 1):
        a = a_start + (a_end - a_start) * (i / n_seg)
        outer_pts.append((r_out * math.cos(a), cy + r_out * math.sin(a)))
    for i in range(n_seg, -1, -1):
        a = a_start + (a_end - a_start) * (i / n_seg)
        inner_pts.append((r_in * math.cos(a), cy + r_in * math.sin(a)))

    jaw_ring = _prism_z(m3d, outer_pts + inner_pts, 0.0, h)
    parts.append(jaw_ring)

    # Rounded jaw tip caps (smooth lead-in at both arm tips -> zero sharp edges)
    r_cap = wall / 2.0
    for a in (a_start, a_end):
        r_mid = (r_in + r_out) / 2.0
        parts.append(_cyl(m3d, r_mid * math.cos(a), cy + r_mid * math.sin(a), r_cap, 0.0, h, segs=24))

    # Thickened neck-to-jaw transition boss & optional root gusset ribs (strictly Y <= -14.8 mm -> clears dock!)
    nw = 11.4 + 2.0 * gusset
    parts.append(_box(m3d, -nw / 2.0, nw / 2.0, cy + r_in + 0.5, DOCK_CFG["neck_y0"] + 1.5, 0.0, h))
    # Smooth 45 deg ramp transition from root_h (5.8 mm) up to h (12..14 mm) stays flat on Z=0 -> 0 overhang!
    parts.append(_box(m3d, -5.6, 5.6, DOCK_CFG["neck_y0"] - 1.0, DOCK_CFG["root_y_min"] - 1.0, 0.0, h))

    # Sawtooth anti-slip micro-ridges on inner cylindrical surface (Gen 2+)
    if ridge_d > 0.05 and ridge_pitch > 0.5:
        arc_len = r_in * (2.0 * math.radians(arc_deg - 8.0))
        n_ridges = max(4, int(round(arc_len / ridge_pitch)))
        a_lo = math.radians(90.0 - (arc_deg - 8.0))
        a_hi = math.radians(90.0 + (arc_deg - 8.0))
        da_tooth = math.radians(min(4.5, (2.0 * (arc_deg - 8.0)) / (n_ridges * 1.4)))
        for k in range(n_ridges):
            ac = a_lo + (a_hi - a_lo) * ((k + 0.5) / n_ridges)
            # Sawtooth triangle pointing radially inward to r_tip (strictly > d_target/2!)
            p_base1 = ((r_in + 0.5) * math.cos(ac - da_tooth), cy + (r_in + 0.5) * math.sin(ac - da_tooth))
            p_base2 = ((r_in + 0.5) * math.cos(ac + da_tooth), cy + (r_in + 0.5) * math.sin(ac + da_tooth))
            p_tip = (r_tip * math.cos(ac), cy + r_tip * math.sin(ac))
            parts.append(_prism_z(m3d, [p_base1, p_base2, p_tip], 0.0, h))

    return _union(m3d, parts)


def build_finray_compliant_finger(params: dict[str, Any]):
    """Primitive 2: Dual V-rib compliant FinRay gripping fingers anchored on immutable root."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    flen = float(params.get("finger_len_mm", 52.0))
    gap_x = float(params.get("finger_gap_mm", 24.0))
    wall = float(params.get("wall_mm", 2.0))
    h = float(params.get("height_mm", 12.0))
    n_ribs = int(params.get("n_ribs", 4))

    parts = [root]
    y_base = DOCK_CFG["latch_paddle_y"] - 1.2  # -19.2 mm (clears thumb paddle at Y=-18.0 mm!)
    # Crossbar connecting neck to both finger roots
    parts.append(_box(m3d, -gap_x / 2.0 - 9.0, gap_x / 2.0 + 9.0, y_base - 4.5, y_base, 0.0, h))
    parts.append(_box(m3d, -5.6, 5.6, y_base - 1.0, DOCK_CFG["root_y_min"] - 1.0, 0.0, h))

    for sgn in (-1.0, 1.0):
        p_in_root = (sgn * (gap_x / 2.0), y_base - 3.0)
        p_out_root = (sgn * (gap_x / 2.0 + 8.5), y_base - 3.0)
        p_tip = (sgn * (gap_x / 2.0 + 2.0), y_base - 3.0 - flen)
        parts.append(_strut_2d(m3d, p_in_root, p_tip, wall, 0.0, h))
        parts.append(_strut_2d(m3d, p_out_root, p_tip, wall, 0.0, h))
        for k in range(1, n_ribs + 1):
            t_in = k / (n_ribs + 1.2)
            t_out = (k - 0.35) / (n_ribs + 1.2)
            q_in = (p_in_root[0] + t_in * (p_tip[0] - p_in_root[0]), p_in_root[1] + t_in * (p_tip[1] - p_in_root[1]))
            q_out = (p_out_root[0] + t_out * (p_tip[0] - p_out_root[0]), p_out_root[1] + t_out * (p_tip[1] - p_out_root[1]))
            parts.append(_strut_2d(m3d, q_in, q_out, max(1.4, wall * 0.75), 0.0, h))
    return _union(m3d, parts)


def build_thin_object_scoop_wedge(params: dict[str, Any]):
    """Primitive 3: Low-angle beveled scoop wedge for sliding under flat coins/cards."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    blen = float(params.get("blade_len_mm", 42.0))
    bw = float(params.get("blade_width_mm", 34.0))
    wall = float(params.get("wall_mm", 3.0))
    h = float(params.get("height_mm", 10.0))

    # Flat-bottom wedge profile in YZ (starts at Y = -19.2 mm to clear thumb paddle at Y = -18.0 mm!)
    y_start = DOCK_CFG["latch_paddle_y"] - 1.2  # -19.2 mm
    y_tip = y_start - blen
    # Build main wedge slab flat on Z = 0.00 mm (0 overhang!)
    yz_pts = [
        (y_tip, 0.0),
        (y_start, 0.0),
        (y_start, h),
        (y_start - 4.0, h),
        (y_start - 8.0, wall),
        (y_tip, 0.8),
    ]
    wedge = (
        m3d.CrossSection([yz_pts])
        .extrude(bw)
        .rotate([90.0, 0.0, 90.0])
        .translate([-bw / 2.0, 0.0, 0.0])
    )
    # Side retention rails preventing coins/cards from sliding off laterally
    rail_l = _box(m3d, -bw / 2.0, -bw / 2.0 + 2.0, y_tip + 6.0, y_start, 0.0, h * 0.65)
    rail_r = _box(m3d, bw / 2.0 - 2.0, bw / 2.0, y_tip + 6.0, y_start, 0.0, h * 0.65)
    neck = _box(m3d, -5.6, 5.6, y_start - 1.0, DOCK_CFG["root_y_min"] - 1.0, 0.0, h)
    return _union(m3d, [root, neck, wedge, rail_l, rail_r])


def build_narrow_gap_hook(params: dict[str, Any]):
    """Primitive 4: Narrow-gap retriever J-hook with gusseted root for keys/handles."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    slen = float(params.get("shaft_len_mm", 50.0))
    wall = float(params.get("wall_mm", 4.5))
    hook_w = float(params.get("hook_reach_mm", 14.0))
    h = float(params.get("height_mm", 10.0))

    y0 = DOCK_CFG["neck_y0"]
    y_tip = y0 - slen
    pts_gusset = [(-5.6, y0 + 2.0), (5.6, y0 + 2.0), (wall / 2.0, y0 - 14.0), (-wall / 2.0, y0 - 14.0)]
    shaft = _strut_2d(m3d, (0.0, y0), (0.0, y_tip), wall, 0.0, h)
    hook_leg = _strut_2d(m3d, (0.0, y_tip), (hook_w, y_tip), wall, 0.0, h)
    hook_lip = _strut_2d(m3d, (hook_w, y_tip), (hook_w, y_tip + 9.0), wall * 0.9, 0.0, h)
    neck = _box(m3d, -5.6, 5.6, y0 - 1.0, DOCK_CFG["root_y_min"] - 1.0, 0.0, h)
    return _union(m3d, [root, neck, _prism_z(m3d, pts_gusset, 0.0, h), shaft, hook_leg, hook_lip])


def build_switch_pusher_tip(params: dict[str, Any]):
    """Primitive 5: Curved tactile button / rocker switch pusher with stiffened spine."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    tlen = float(params.get("tip_len_mm", 38.0))
    wall = float(params.get("wall_mm", 6.0))
    h = float(params.get("height_mm", 10.0))

    y0 = DOCK_CFG["neck_y0"]
    y_tip = y0 - tlen
    taper = [(-5.6, y0 + 2.0), (5.6, y0 + 2.0), (wall / 2.0, y_tip), (-wall / 2.0, y_tip)]
    tip_pad = _cyl(m3d, 0.0, y_tip, wall * 0.72, 0.0, h, segs=32)
    neck = _box(m3d, -5.6, 5.6, y0 - 1.0, DOCK_CFG["root_y_min"] - 1.0, 0.0, h)
    return _union(m3d, [root, neck, _prism_z(m3d, taper, 0.0, h), tip_pad])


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
# 3D Boolean Interference Verification (dock + mated organs + Ø66 mm can!)
# ---------------------------------------------------------------------------

def run_3d_interference_check() -> dict[str, float]:
    """Verify 0.000 mm^3 3D interference when organs mate onto dock & wrap Ø66 mm can."""
    import manifold3d as m3d

    dock = build_wrist_dock()
    z_mate = DOCK_CFG["base_z"] + DOCK_CFG["dove_z_clr"]  # +4.20 mm

    gen1 = compile_organ(GEN1_CAN_CLAW_PARAMS).translate([0.0, 0.0, z_mate])
    gen2 = compile_organ(GEN2_CAN_CLAW_PARAMS).translate([0.0, 0.0, z_mate])

    # Target Ø66.0 mm aluminum beverage can centered inside each mated claw
    def _can_for(p: dict[str, Any]):
        r_in = float(p["target_diam_mm"]) / 2.0 + float(p["jaw_gap_mm"]) + float(p["ridge_depth_mm"])
        cy = DOCK_CFG["neck_y0"] - 4.0 - r_in
        return _cyl(m3d, 0.0, cy, float(p["target_diam_mm"]) / 2.0, 0.0, 50.0, segs=64)

    can1 = _can_for(GEN1_CAN_CLAW_PARAMS)
    can2 = _can_for(GEN2_CAN_CLAW_PARAMS)

    # Also verify all other 3 compositional primitives mate with 0.000 mm^3 interference!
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
    bb = man.bounding_box()
    return man.translate([-bb[0], -bb[1], -bb[2]])


def manifold_to_trimesh(man):
    import numpy as np
    import trimesh

    mesh_data = man.to_mesh()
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
    args = parser.parse_args(argv)

    inter = run_3d_interference_check()
    max_inter = max(inter.values())
    assert max_inter < 1e-4, f"3D interference detected: {inter}"

    targets = [
        (
            "so101_wrist_dock.stl",
            _shift_to_print_origin(build_wrist_dock()),
            "RWC Organ Compiler: SO-101/STS3215 Pure-3DP Quick-Change Dock (0-magnet 0-sup)",
        ),
        (
            "so101_fit_coupon.stl",
            _shift_to_print_origin(build_fit_coupon()),
            "RWC Organ Compiler: SO-101/STS3215 3g Fit-Check Coupon (0-support)",
        ),
        (
            "gen1_can_claw_smooth.stl",
            _shift_to_print_origin(compile_organ(GEN1_CAN_CLAW_PARAMS)),
            "RWC Organ Compiler: Gen 1 Smooth Can Claw (Phi66mm baseline, PETG 0-support)",
        ),
        (
            "gen2_can_claw_ridged.stl",
            _shift_to_print_origin(compile_organ(GEN2_CAN_CLAW_PARAMS)),
            "RWC Organ Compiler: Gen 2 Micro-Ridged Can Claw (Phi66mm evolved, PETG 0-sup)",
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
