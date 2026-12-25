#!/usr/bin/env python3
"""RealWorldClaw Organ Compiler (`hardware/organ-compiler/cad/organ_primitives.py`).

Style A (Cold Charcoal Industrial Hardware) pure-3D-printed, zero-PCB, zero-loose-magnet
quick-change wrist dock for Feetech STS3215 / SO-101 + 5 compositional mechanical organ
primitives + first-principles FDM anisotropy stress & snap-latch mechanics checker.

Key design guarantees (design stage — unprinted, verified in CAD/PrusaSlicer only):
  - ZERO loose magnets (eliminates 16 CFR Part 1262 magnet ingestion hazard).
  - Universal STS3215 25T horn mount: supports BOTH standard 4x M2 @ Phi 16.0 mm BCD
    (0/90/180/270 deg) AND Waveshare ST3215 4x M2 @ Phi 12.0 mm BCD (45/135/225/315 deg)
    with recessed M2 socket-head counterbores + chamfered Phi 6.2 mm center pilot.
  - Style A anti-toy industrial geometry: true 3D 45 deg top chamfers, self-supporting
    <= 40 deg lower bevels, 0.55 mm V-groove shadow reveal parting line, tactile serrated
    knurling on the thumb release paddle, debossed zero-index datum notches, and stepped
    aerospace stiffening ribs + chamfered weight-relief truss cutouts on Gen 2.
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
import hashlib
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
    "dock_y_min": -14.0,          # Open front mouth of dovetail
    "dock_y_max": 17.5,           # Rear stop wall outer face (inner stop at Y = +13.75 mm)
    "stop_y_inner": 13.75,
    "dock_half_x": 15.2,          # Outer width = 30.4 mm (left -15.2..+15.2 right; latch sits on +X)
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
    # XY-plane compliant cantilever snap-latch on +X side of dock (Z = 0.00 .. 6.00 mm!)
    "latch_z_top": 6.00,          # Beam height b = 6.00 mm in Z
    "latch_root_y": 10.0,         # Anchor point on right outer wall (+X)
    "latch_tip_y": -12.0,         # Tooth center Y -> effective length L = 22.0 mm
    "latch_paddle_y": -18.0,      # One-handed serrated thumb release paddle extension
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
    "spine_flange_mm": 0.0,       # Plain baseline outer spine (no aerospace stiffening rib)
    "truss_pockets": False,
    "material": "PETG",
}

GEN2_CAN_CLAW_PARAMS: dict[str, Any] = {
    "name": "gen2_can_claw_ridged",
    "primitive": "cylindrical_cradle_jaw",
    "generation": 2,
    "target_diam_mm": 66.0,
    "jaw_gap_mm": 0.5,            # Tightened -2.5 mm vs Gen 1 -> inner ridge tip R = 33.5 mm
    "wall_mm": 3.8,               # Thickened root 2.4 -> 3.8 mm (2.51x base section modulus!)
    "height_mm": 12.0,            # Matches Gen 1 Z height -> stays < 60 min print-time gate!
    "arm_arc_deg": 112.0,         # Deeper wrap (+20 deg total) around Phi 66 mm can
    "ridge_depth_mm": 1.2,        # +1.2 mm bold sawtooth anti-slip micro-ridges
    "ridge_pitch_mm": 4.8,        # Clean 0.4 mm nozzle tooth pitch (~2.4 mm base width)
    "root_gusset_mm": 2.0,
    "spine_flange_mm": 1.0,       # Chamfered external circumferential aerospace stiffening flange
    "truss_pockets": True,        # Chamfered triangular weight-relief pockets in gusset web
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
# Manifold3D Style A Industrial Geometry Helpers
# ---------------------------------------------------------------------------

def _union(m3d, parts: list):
    if len(parts) == 1:
        return parts[0]
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 48):
    return m3d.Manifold.cylinder(z1 - z0, r, r, circular_segments=segs).translate([x, y, z0])


def _cone(m3d, x: float, y: float, r_bot: float, r_top: float, z0: float, z1: float, segs: int = 48):
    return m3d.Manifold.cylinder(z1 - z0, r_bot, r_top, circular_segments=segs).translate([x, y, z0])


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


def _oct_rect_pts(
    x0: float, x1: float, y0: float, y1: float, ch: float
) -> list[tuple[float, float]]:
    """Crisp industrial 45 deg corner-chamfered rectangle (CCW)."""
    c = max(0.0, min(ch, (x1 - x0) * 0.45, (y1 - y0) * 0.45))
    if c <= 1e-5:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [
        (x0 + c, y0),
        (x1 - c, y0),
        (x1, y0 + c),
        (x1, y1 - c),
        (x1 - c, y1),
        (x0 + c, y1),
        (x0, y1 - c),
        (x0, y0 + c),
    ]


def _loft_rings_z(m3d, slices: list[tuple[list[tuple[float, float]], float]]):
    """Build an exact single-mesh closed watertight loft from equal-length CCW 2D rings."""
    import numpy as np

    k_levels = len(slices)
    rings = [_ensure_ccw(pts) for pts, _ in slices]
    n = len(rings[0])
    assert all(len(r) == n for r in rings), "All loft rings must have identical vertex count"

    verts: list[list[float]] = []
    for r_pts, z in zip(rings, [s[1] for s in slices]):
        for x, y in r_pts:
            verts.append([x, y, z])

    # Add exact centroid vertices for bottom & top fans (valid for star-shaped / convex rings)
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

    # Bottom cap (outward normal -Z)
    for i in range(n):
        j = (i + 1) % n
        tris.append([c_bot_idx, j, i])

    # Top cap (outward normal +Z)
    bt = (k_levels - 1) * n
    for i in range(n):
        j = (i + 1) % n
        tris.append([c_top_idx, bt + i, bt + j])

    mesh = m3d.Mesh(
        vert_properties=np.asarray(verts, dtype=np.float32),
        tri_verts=np.asarray(tris, dtype=np.uint32),
    )
    return m3d.Manifold(mesh)


def _loft_convex_z(m3d, slices: list[tuple[list[tuple[float, float]], float]]):
    """Build exact multi-level chamfered solid (single closed mesh when ring lengths match)."""
    if len({len(s[0]) for s in slices}) == 1:
        return _loft_rings_z(m3d, slices)
    import numpy as np

    frustums = []
    for k in range(len(slices) - 1):
        pts_a, za = slices[k]
        pts_b, zb = slices[k + 1]
        if zb - za < 1e-6:
            continue
        cloud = np.array(
            [[x, y, za] for x, y in pts_a] + [[x, y, zb] for x, y in pts_b],
            dtype=np.float64,
        )
        frustums.append(m3d.Manifold.hull_points(cloud))
    return _union(m3d, frustums)


def _chamfered_box(
    m3d,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    *,
    ch_xy: float = 0.0,
    ch_top: float = 0.8,
    ch_bot: float = 0.0,
    bot_dz: float | None = None,
):
    """Crisp industrial box with optional 45 deg XY corners, 45 deg top bevel & <= 38 deg bottom bevel."""
    h = z1 - z0
    ct = max(0.0, min(ch_top, h * 0.4, (x1 - x0) * 0.35, (y1 - y0) * 0.35))
    cb = max(0.0, min(ch_bot, (x1 - x0) * 0.3, (y1 - y0) * 0.3))
    dz_b = (cb * 1.30 if bot_dz is None else bot_dz) if cb > 1e-5 else 0.0
    dz_b = min(dz_b, max(0.0, h - ct - 0.1))

    slices: list[tuple[list[tuple[float, float]], float]] = []
    if cb > 1e-5 and dz_b > 1e-5:
        slices.append((_oct_rect_pts(x0 + cb, x1 - cb, y0 + cb, y1 - cb, max(0.0, ch_xy - cb * 0.5)), z0))
        slices.append((_oct_rect_pts(x0, x1, y0, y1, ch_xy), z0 + dz_b))
    else:
        slices.append((_oct_rect_pts(x0, x1, y0, y1, ch_xy), z0))

    if ct > 1e-5:
        slices.append((_oct_rect_pts(x0, x1, y0, y1, ch_xy), z1 - ct))
        slices.append((_oct_rect_pts(x0 + ct, x1 - ct, y0 + ct, y1 - ct, max(0.0, ch_xy - ct * 0.4)), z1))
    else:
        slices.append((_oct_rect_pts(x0, x1, y0, y1, ch_xy), z1))
    return _loft_convex_z(m3d, slices)


def _chamfered_cyl(
    m3d,
    x: float,
    y: float,
    r: float,
    z0: float,
    z1: float,
    *,
    ch_top: float = 0.7,
    ch_bot: float = 0.0,
    segs: int = 32,
):
    """Industrial cylinder via exact single-mesh revolve (45 deg top chamfer & <= 38 deg bottom bevel)."""
    h = z1 - z0
    ct = max(0.0, min(ch_top, h * 0.4, r * 0.45))
    cb = max(0.0, min(ch_bot, r * 0.35))
    dz_b = min(cb * 1.30, max(0.0, h - ct - 0.1)) if cb > 1e-5 else 0.0

    prof: list[tuple[float, float]] = [(0.0, 0.0)]
    if cb > 1e-5 and dz_b > 1e-5:
        prof.append((r - cb, 0.0))
        prof.append((r, dz_b))
    else:
        prof.append((r, 0.0))
    if ct > 1e-5:
        prof.append((r, h - ct))
        prof.append((r - ct, h))
    else:
        prof.append((r, h))
    prof.append((0.0, h))
    return m3d.CrossSection([prof]).revolve(circular_segments=segs).translate([x, y, z0])


def _chamfered_strut_2d(
    m3d,
    p0: tuple[float, float],
    p1: tuple[float, float],
    width: float,
    z0: float,
    z1: float,
    *,
    ch_top: float = 0.6,
    ch_bot: float = 0.0,
):
    """2D structural strut with true 3D top/bottom chamfers (convex hull of end cylinders!)."""
    c0 = _chamfered_cyl(m3d, p0[0], p0[1], width / 2.0, z0, z1, ch_top=ch_top, ch_bot=ch_bot, segs=24)
    c1 = _chamfered_cyl(m3d, p1[0], p1[1], width / 2.0, z0, z1, ch_top=ch_top, ch_bot=ch_bot, segs=24)
    return m3d.Manifold.hull(c0 + c1)


def _loft_c_ring(
    m3d,
    cy: float,
    a_start: float,
    a_end: float,
    n_seg: int,
    profile_rz: list[tuple[float, float, float]],
):
    """Build exact closed watertight 3D lofted C-jaw with arbitrary outer/inner radial Z profile.

    `profile_rz`: list of `(r_in, r_out, z)` ordered strictly increasing in `z`.
    Produces true 45 deg top chamfers, <= 38 deg bottom bevels, and external aerospace
    stiffening flanges with ZERO mesh defects and ZERO self-intersections.
    """
    import numpy as np

    k_levels = len(profile_rz)
    m_pts = n_seg + 1
    angles = [a_start + (a_end - a_start) * (i / n_seg) for i in range(m_pts)]

    # Vertex indexing: for each level k, loop has 2*m_pts vertices:
    # 0 .. m_pts-1 = outer arc (a_start -> a_end), m_pts .. 2*m_pts-1 = inner arc (a_end -> a_start)
    ring_len = 2 * m_pts
    verts: list[list[float]] = []
    for r_in, r_out, z in profile_rz:
        for a in angles:
            verts.append([r_out * math.cos(a), cy + r_out * math.sin(a), z])
        for a in reversed(angles):
            verts.append([r_in * math.cos(a), cy + r_in * math.sin(a), z])

    tris: list[list[int]] = []
    # Side walls connecting level k to level k+1 (outward CCW normal)
    for k in range(k_levels - 1):
        b0 = k * ring_len
        b1 = (k + 1) * ring_len
        for i in range(ring_len):
            j = (i + 1) % ring_len
            v00, v01 = b0 + i, b0 + j
            v10, v11 = b1 + i, b1 + j
            tris.append([v00, v01, v11])
            tris.append([v00, v11, v10])

    # Bottom cap (level 0, outward normal -Z)
    for i in range(n_seg):
        o0, o1 = i, i + 1
        i0 = ring_len - 1 - i
        i1 = ring_len - 1 - (i + 1)
        tris.append([o0, i0, i1])
        tris.append([o0, i1, o1])

    # Top cap (level k_levels - 1, outward normal +Z)
    bt = (k_levels - 1) * ring_len
    for i in range(n_seg):
        o0, o1 = bt + i, bt + i + 1
        i0 = bt + ring_len - 1 - i
        i1 = bt + ring_len - 1 - (i + 1)
        tris.append([o0, o1, i1])
        tris.append([o0, i1, i0])

    mesh = m3d.Mesh(
        vert_properties=np.asarray(verts, dtype=np.float32),
        tri_verts=np.asarray(tris, dtype=np.uint32),
    )
    return m3d.Manifold(mesh)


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
# 1. Immutable Style A Quick-Change Wrist Dock (`so101_wrist_dock.stl`)
# ---------------------------------------------------------------------------

def build_wrist_dock():
    """Build Style A industrial STS3215 / SO-101 pure-3DP quick-change dovetail dock."""
    import manifold3d as m3d

    zb = DOCK_CFG["base_z"]          # 4.20 mm
    zt = DOCK_CFG["rail_z_top"]      # 10.20 mm
    y0 = DOCK_CFG["dock_y_min"]      # -14.0 mm
    y1 = DOCK_CFG["dock_y_max"]      # +17.5 mm
    ys = DOCK_CFG["stop_y_inner"]    # +13.75 mm
    hx = DOCK_CFG["dock_half_x"]     # 15.2 mm
    segs = DOCK_CFG["cyl_segs"]

    # Main faceted octagonal industrial housing with:
    # - 38 deg bottom anti-elephant-foot bevel (0.45 mm over 0.60 mm Z -> 0 support)
    # - 0.55 mm V-groove shadow reveal parting line at Z = 3.20 .. 4.60 mm (<= 38 deg -> 0 support!)
    # - 1.00 mm 45 deg crisp top perimeter chamfer catching studio rim highlights
    ch_xy = 3.2
    gro_d = 0.55
    body = _loft_convex_z(
        m3d,
        [
            (_oct_rect_pts(-hx + 0.45, hx - 0.45, y0 + 0.45, y1 - 0.45, ch_xy - 0.25), 0.0),
            (_oct_rect_pts(-hx, hx, y0, y1, ch_xy), 0.60),
            (_oct_rect_pts(-hx, hx, y0, y1, ch_xy), 3.15),
            (_oct_rect_pts(-hx + gro_d, hx - gro_d, y0 + gro_d, y1 - gro_d, ch_xy - 0.30), 3.85),
            (_oct_rect_pts(-hx, hx, y0, y1, ch_xy), 4.60),
            (_oct_rect_pts(-hx, hx, y0, y1, ch_xy), zt - 1.00),
            (_oct_rect_pts(-hx + 1.00, hx - 1.00, y0 + 1.00, y1 - 1.00, ch_xy - 0.45), zt),
        ],
    )

    # Subtract female 39.8 deg dovetail channel from open front (Y = y0 - 1) to inner rear stop (Y = ys)
    hb = DOCK_CFG["dove_bot_hx"]
    ht = DOCK_CFG["dove_top_hx"]
    dove_pts_xz = [
        (-hb, zb),
        (hb, zb),
        (ht, zt + 0.3),
        (-ht, zt + 0.3),
    ]
    dove_cut = _extrude_xz_along_y(m3d, dove_pts_xz, y0 - 1.5, ys)

    # Subtle 1.0 mm 45 deg funnel lead-in chamfers on the front dovetail entry mouth (Y = y0 .. y0 + 1.2)
    lead_pts_xz = [
        (-hb - 0.9, zb),
        (hb + 0.9, zb),
        (ht + 0.9, zt + 0.3),
        (-ht - 0.9, zt + 0.3),
    ]
    lead_in_a = _extrude_xz_along_y(m3d, lead_pts_xz, y0 - 1.5, y0 + 0.1)
    lead_in_b = _extrude_xz_along_y(m3d, dove_pts_xz, y0 + 1.0, y0 + 1.2)
    lead_funnel = m3d.Manifold.hull(lead_in_a + lead_in_b)

    # 3 crisp CNC-style vertical grip flutes on the -X outer housing flank (Z = 4.6..9.6 mm -> 0 overhang!)
    flutes = []
    for fy in (-5.0, 1.5, 8.0):
        flute_pts = [
            (-hx - 0.5, fy - 1.5),
            (-hx + 0.65, fy - 0.65),
            (-hx + 0.65, fy + 0.65),
            (-hx - 0.5, fy + 1.5),
        ]
        flutes.append(_prism_z(m3d, flute_pts, 4.7, zt + 0.5))

    # Debossed Leica-style zero-index alignment V-notches (center rear X=0 & front left datum)
    v_rear = _prism_z(m3d, [(-0.9, y1 + 0.4), (0.9, y1 + 0.4), (0.0, y1 - 1.1)], zt - 1.6, zt + 0.5)
    v_front = _prism_z(m3d, [(-11.2, y0 - 0.4), (-9.4, y0 - 0.4), (-10.3, y0 + 1.1)], zt - 1.6, zt + 0.5)

    body = body - _union(m3d, [dove_cut, lead_funnel, v_rear, v_front, *flutes])

    # XY-plane compliant cantilever snap-latch on +X side wall (Z = 0.00 .. 6.00 mm -> pure XY bending!)
    slot_w = DOCK_CFG["latch_slot_w"]      # 1.60 mm
    beam_t = DOCK_CFG["latch_beam_t"]      # 2.20 mm
    lz = DOCK_CFG["latch_z_top"]           # 6.00 mm
    y_root = DOCK_CFG["latch_root_y"]      # +10.0 mm
    y_tip = DOCK_CFG["latch_tip_y"]        # -12.0 mm
    y_pad = DOCK_CFG["latch_paddle_y"]     # -18.0 mm
    dx_tooth = DOCK_CFG["latch_tooth_dx"]  # 1.60 mm

    x_beam_in = hx + slot_w
    x_beam_out = x_beam_in + beam_t

    # Anchor bridge tying cantilever root into +X rear wall (with 0.65 mm top chamfer)
    latch_anchor = _chamfered_box(
        m3d, hx - 1.8, x_beam_out, y_root, y1 - 1.8, 0.0, lz, ch_xy=0.8, ch_top=0.65
    )
    # Cantilever beam running forward along -Y (exact t=2.2, b=6.0 -> preserves latch stiffness!)
    latch_beam = _chamfered_box(
        m3d, x_beam_in, x_beam_out, y_pad, y_root + 1.2, 0.0, lz, ch_xy=0.0, ch_top=0.55
    )

    # Industrial faceted thumb release paddle (painted Signal Orange #FF4D00 in CMF!)
    # with 5 crisp vertical tactile serrated knurling teeth along outer +X face
    x_pad_out = x_beam_out + 3.4
    paddle_base = _loft_convex_z(
        m3d,
        [
            (
                [
                    (x_beam_out - 0.25, y_pad),
                    (x_pad_out, y_pad + 1.0),
                    (x_pad_out, y_pad + 5.6),
                    (x_beam_out - 0.25, y_pad + 6.6),
                ],
                0.0,
            ),
            (
                [
                    (x_beam_out - 0.25, y_pad),
                    (x_pad_out, y_pad + 1.0),
                    (x_pad_out, y_pad + 5.6),
                    (x_beam_out - 0.25, y_pad + 6.6),
                ],
                lz - 0.70,
            ),
            (
                [
                    (x_beam_out - 0.25, y_pad + 0.5),
                    (x_pad_out - 0.65, y_pad + 1.3),
                    (x_pad_out - 0.65, y_pad + 5.3),
                    (x_beam_out - 0.25, y_pad + 6.1),
                ],
                lz,
            ),
        ],
    )
    # Subtract 4 sharp vertical V-grooves on the outer +X thumb face -> 5 tactile knurling ridges!
    knurl_cuts = []
    for k in range(4):
        ky = (y_pad + 1.55) + k * 1.15
        knurl_cuts.append(
            _prism_z(
                m3d,
                [
                    (x_pad_out + 0.5, ky - 0.45),
                    (x_pad_out - 0.55, ky),
                    (x_pad_out + 0.5, ky + 0.45),
                ],
                -0.2,
                lz + 0.4,
            )
        )
    latch_paddle = paddle_base - _union(m3d, knurl_cuts)

    # Full-height Z = 0..6.00 mm retention tooth (prints flat on bed -> 0.00 g support!)
    x_tooth_tip = hb - dx_tooth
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
    tooth_top_pts = [
        (x_beam_in + 0.2, y_t_front - 0.4),
        (x_tooth_tip + 0.45, y_t_peak_lo + 0.1),
        (x_tooth_tip + 0.45, y_t_peak_hi - 0.1),
        (x_beam_in + 0.2, y_t_back - 0.3),
    ]
    latch_tooth = _loft_convex_z(m3d, [(tooth_pts, 0.0), (tooth_pts, lz - 0.50), (tooth_top_pts, lz)])

    # Full-height side pass-through window in +X dock rail -> ZERO overhanging rail nose!
    rail_win = _box(m3d, ht - 0.5, hx + 0.6, y0 - 1.0, y_tip + 2.2, -0.5, zt + 0.6)
    body = body - rail_win
    body = _union(m3d, [body, latch_anchor, latch_beam, latch_paddle, latch_tooth])

    # Universal STS3215 25T horn bolt pattern + recessed M2 socket counterbores + chamfered center pilot
    cuts = []
    r_pilot = DOCK_CFG["horn_center_d"] / 2.0
    cuts.append(_cyl(m3d, 0.0, 0.0, r_pilot, -1.0, zb + 1.0, segs=segs))
    # 45 deg top chamfer on center pilot bore (seats M3 horn boss cleanly)
    cuts.append(_cone(m3d, 0.0, 0.0, r_pilot, r_pilot + 0.55, zb - 0.55, zb + 0.1, segs=segs))

    r_m2 = DOCK_CFG["horn_m2_d"] / 2.0
    z_cb0 = zb - DOCK_CFG["horn_cbore_depth"]  # 2.20 mm (leaves 2.20 mm solid flange web below!)
    r_cb16 = DOCK_CFG["horn_cbore_16_d"] / 2.0
    r_cb12 = DOCK_CFG["horn_cbore_12_d"] / 2.0

    # 4x M2 @ Phi 16.0 mm BCD (0, 90, 180, 270 deg) + ISO 4762 socket-head counterbores
    for deg in (0.0, 90.0, 180.0, 270.0):
        a = math.radians(deg)
        cx, cy = DOCK_CFG["horn_bcd_16_r"] * math.cos(a), DOCK_CFG["horn_bcd_16_r"] * math.sin(a)
        cuts.append(_cyl(m3d, cx, cy, r_m2, -1.0, zb + 1.0, segs=32))
        cuts.append(_cyl(m3d, cx, cy, r_cb16, z_cb0, zb + 0.8, segs=32))

    # 4x M2 @ Phi 12.0 mm BCD (45, 135, 225, 315 deg — Waveshare ST3215 horn parity) + counterbores
    for deg in (45.0, 135.0, 225.0, 315.0):
        a = math.radians(deg)
        cx, cy = DOCK_CFG["horn_bcd_12_r"] * math.cos(a), DOCK_CFG["horn_bcd_12_r"] * math.sin(a)
        cuts.append(_cyl(m3d, cx, cy, r_m2, -1.0, zb + 1.0, segs=32))
        cuts.append(_cyl(m3d, cx, cy, r_cb12, z_cb0, zb + 0.8, segs=32))

    return body - _union(m3d, cuts)


# ---------------------------------------------------------------------------
# 2. Immutable Male Organ Adapter Root (`build_organ_adapter_root()`)
# ---------------------------------------------------------------------------

def build_organ_adapter_root():
    """Build the immutable male 39.8 deg dovetail + snap-latch detent root (Z = 0..5.80 mm).

    In assembled dock coordinates, the organ sits translated by `(0, 0, base_z + dove_z_clr)`
    = `(0, 0, +4.40 mm)`. Every primitive attaches cleanly to its front neck at `Y = -13.5..-17.5 mm`.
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

    bevel_cut = (
        m3d.CrossSection([_ensure_ccw([(ry1 - 0.8, rh + 0.5), (ry1 + 0.5, rh + 0.5), (ry1 + 0.5, rh - 0.8)])])
        .extrude(2.0 * hb_m + 2.0)
        .rotate([90.0, 0.0, 90.0])
        .translate([-hb_m - 1.0, 0.0, 0.0])
    )
    root = root - bevel_cut

    # Subtract crisp +X snap-latch detent pocket (+0.40 mm clearance from dock tooth -> 0 interference!)
    x_det = DOCK_CFG["dove_bot_hx"] - DOCK_CFG["latch_tooth_dx"] - 0.40  # 9.20 mm
    det_cut = _box(m3d, x_det, hb_m + 1.0, ry0 - 0.5, DOCK_CFG["latch_tip_y"] + 1.8, -0.5, rh + 1.0)
    root = root - det_cut

    # Front chamfered neck bridge emerging cleanly from open dock mouth
    nw = min(DOCK_CFG["neck_w"], 2.0 * ht_m - 0.2)
    neck = _chamfered_box(m3d, -nw / 2.0, nw / 2.0, DOCK_CFG["neck_y0"], ry0 + 1.5, 0.0, rh, ch_top=0.5)
    return _union(m3d, [root, neck])


# ---------------------------------------------------------------------------
# 3. 2 g Quick-Print Style A Fit-Check Coupon (`so101_fit_coupon.stl`)
# ---------------------------------------------------------------------------

def build_fit_coupon():
    """Build ~2 g Style A fit coupon testing BOTH STS3215 horn BCDs AND dovetail slide."""
    import manifold3d as m3d

    hb_m, ht_m = _male_dovetail_half_widths()
    segs = DOCK_CFG["cyl_segs"]

    # Compact 10 mm stub of the exact male 39.8 deg dovetail (Y = 0..10 mm, Z = 0..5.8 mm)
    stub_xz = [(-hb_m, 0.0), (hb_m, 0.0), (ht_m, DOCK_CFG["root_h"]), (-ht_m, DOCK_CFG["root_h"])]
    stub = _extrude_xz_along_y(m3d, stub_xz, 0.0, 10.0)
    # Rear top lead-in bevel + zero-index datum V-notch
    stub_bevel = (
        m3d.CrossSection([_ensure_ccw([(9.2, 6.2), (10.5, 6.2), (10.5, 5.0)])])
        .extrude(2.0 * hb_m + 2.0)
        .rotate([90.0, 0.0, 90.0])
        .translate([-hb_m - 1.0, 0.0, 0.0])
    )
    stub = stub - stub_bevel

    # Joined chamfered STS3215 dual-BCD horn test disc (centered at X=0, Y=-11.0, Z=0..3.2 mm, Phi 22.4 mm)
    yc = -11.0
    disc = _chamfered_cyl(m3d, 0.0, yc, 11.2, 0.0, 3.2, ch_top=0.65, ch_bot=0.0, segs=segs)
    bridge = _chamfered_box(m3d, -8.0, 8.0, yc, 2.5, 0.0, 3.2, ch_xy=0.0, ch_top=0.65, ch_bot=0.0)
    body = _union(m3d, [stub, disc, bridge])

    # Subtract center pilot (chamfered) + dual BCD M2 bores + subtle counterbore seats + datum V-notch
    r_pilot = DOCK_CFG["horn_center_d"] / 2.0
    cuts = [
        _cyl(m3d, 0.0, yc, r_pilot, -1.0, 4.2, segs=segs),
        _cone(m3d, 0.0, yc, r_pilot, r_pilot + 0.5, 2.7, 3.3, segs=segs),
        _prism_z(m3d, [(-0.8, yc - 11.6), (0.8, yc - 11.6), (0.0, yc - 10.1)], 1.6, 3.6),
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
# 4. Five Compositional Style A Mechanical Organ Primitives (all anchored on root!)
# ---------------------------------------------------------------------------

def build_cylindrical_cradle_jaw(params: dict[str, Any]):
    """Primitive 1: Twin-arm cylindrical cradle jaw (plain Gen 1 baseline vs Style A aerospace Gen 2)."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    d_target = float(params.get("target_diam_mm", 66.0))
    gap = float(params.get("jaw_gap_mm", 0.5))
    wall = float(params.get("wall_mm", 3.8))
    h = float(params.get("height_mm", 12.0))
    arc_deg = float(params.get("arm_arc_deg", 114.0))
    ridge_d = float(params.get("ridge_depth_mm", 0.0))
    ridge_pitch = float(params.get("ridge_pitch_mm", 4.0))
    gusset = float(params.get("root_gusset_mm", 0.0))
    flange = float(params.get("spine_flange_mm", 0.0))
    truss_pockets = bool(params.get("truss_pockets", False))

    r_tip = d_target / 2.0 + gap       # Innermost contact radius (ridge tips if ridged)
    r_in = r_tip + ridge_d             # Smooth inner shell radius behind ridges
    r_out = r_in + wall                # Outer structural radius
    y_throat = DOCK_CFG["neck_y0"] - 4.0  # -21.5 mm
    cy = y_throat - r_in

    parts = [root]
    n_seg = max(56, int(round(arc_deg * 1.2)))
    a_start = math.radians(90.0 - arc_deg)
    a_end = math.radians(90.0 + arc_deg)

    # True 3D chamfered C-ring profile!
    # Gen 2 adds a self-supporting <= 38 deg external aerospace mid-spine stiffening flange!
    if flange > 0.1:
        r_fl = r_out + flange
        profile_rz = [
            (r_in + 0.35, r_out - 0.35, 0.0),
            (r_in, r_out, 0.50),
            (r_in, r_out, 2.80),
            (r_in, r_fl, 4.40),       # 1.2 mm over 1.6 mm Z = 36.9 deg -> 0.00 g support!
            (r_in, r_fl, 7.80),
            (r_in, r_out, 9.00),      # 45 deg upper step-in catching studio rim highlight!
            (r_in, r_out, h - 1.00),
            (r_in + 0.85, r_out - 0.95, h),  # Crisp 45 deg top industrial chamfer!
        ]
    else:
        # Baseline Gen 1: clean thin wall with modest 0.6 mm top edge chamfer
        profile_rz = [
            (r_in + 0.25, r_out - 0.25, 0.0),
            (r_in, r_out, 0.40),
            (r_in, r_out, h - 0.60),
            (r_in + 0.55, r_out - 0.55, h),
        ]

    parts.append(_loft_c_ring(m3d, cy, a_start, a_end, n_seg, profile_rz))

    # Chamfered rounded jaw tip caps (zero sharp edges, matches outer profile cleanly!)
    r_cap = wall / 2.0
    r_mid = (r_in + r_out) / 2.0
    for a in (a_start, a_end):
        parts.append(
            _chamfered_cyl(
                m3d,
                r_mid * math.cos(a),
                cy + r_mid * math.sin(a),
                r_cap,
                0.0,
                h,
                ch_top=0.85 if flange > 0.1 else 0.55,
                ch_bot=0.35 if flange > 0.1 else 0.25,
                segs=24,
            )
        )

    # Sculpted radial aerospace buttress ribs along Gen 2 outer spine (100% vertical -> 0 overhang!)
    if flange > 0.1:
        for deg_off in (-84.0, -56.0, -28.0, 28.0, 56.0, 84.0):
            ab = math.radians(90.0 + deg_off)
            p_in = ((r_out - 0.8) * math.cos(ab), cy + (r_out - 0.8) * math.sin(ab))
            p_out = ((r_out + flange - 0.15) * math.cos(ab), cy + (r_out + flange - 0.15) * math.sin(ab))
            parts.append(_chamfered_strut_2d(m3d, p_in, p_out, 2.2, 0.0, h - 0.4, ch_top=0.8, ch_bot=0.35))

    # Chamfered industrial neck-to-jaw transition bolster & optional flared truss root gusset
    # Strictly kept at Y <= -14.5 mm so ZERO interference with dock front face (Y = -14.0 mm)!
    if truss_pockets and gusset > 0.5:
        # Wide sculpted triangular aerospace shoulder gusset bridging neck to both jaw shoulders
        y_jaw_top = cy + r_out - 1.0
        y_neck_front = DOCK_CFG["neck_y0"] + 1.5  # -16.0 mm
        gus_pts_bot = [
            (-5.8, y_neck_front),
            (5.8, y_neck_front),
            (18.5, y_jaw_top - 5.5),
            (14.5, y_jaw_top - 7.0),
            (-14.5, y_jaw_top - 7.0),
            (-18.5, y_jaw_top - 5.5),
        ]
        gus_pts_top = [
            (-5.0, y_neck_front - 0.7),
            (5.0, y_neck_front - 0.7),
            (17.2, y_jaw_top - 5.2),
            (13.8, y_jaw_top - 6.6),
            (-13.8, y_jaw_top - 6.6),
            (-17.2, y_jaw_top - 5.2),
        ]
        gus_raw = _loft_convex_z(m3d, [(gus_pts_bot, 0.0), (gus_pts_bot, h - 1.0), (gus_pts_top, h)])
        # Trim cleanly to outer shell boundary r_in so gusset never protrudes into can bore!
        gus_trimmed = gus_raw - _cyl(m3d, 0.0, cy, r_in + 0.05, -1.0, h + 1.0, segs=72)
        parts.append(gus_trimmed)
    else:
        nw = 11.4 + 2.0 * gusset
        parts.append(
            _chamfered_box(m3d, -nw / 2.0, nw / 2.0, cy + r_in + 0.5, DOCK_CFG["neck_y0"] + 1.5, 0.0, h, ch_xy=1.5, ch_top=0.8)
        )

    # Neck bridge transition block (flat on Z=0 -> 0 overhang, crisp 0.9 mm top chamfer)
    parts.append(
        _chamfered_box(
            m3d, -5.6, 5.6, DOCK_CFG["neck_y0"] - 1.2, DOCK_CFG["root_y_min"] - 1.0, 0.0, h, ch_xy=0.8, ch_top=0.9
        )
    )

    # Sawtooth anti-slip micro-ridges on inner cylindrical surface (Gen 2+) with crisp top bevel!
    if ridge_d > 0.05 and ridge_pitch > 0.5:
        arc_len = r_in * (2.0 * math.radians(arc_deg - 8.0))
        n_ridges = max(4, int(round(arc_len / ridge_pitch)))
        a_lo = math.radians(90.0 - (arc_deg - 8.0))
        a_hi = math.radians(90.0 + (arc_deg - 8.0))
        da_tooth = math.radians(min(4.5, (2.0 * (arc_deg - 8.0)) / (n_ridges * 1.4)))
        for k in range(n_ridges):
            ac = a_lo + (a_hi - a_lo) * ((k + 0.5) / n_ridges)
            p_base1 = ((r_in + 0.6) * math.cos(ac - da_tooth), cy + (r_in + 0.6) * math.sin(ac - da_tooth))
            p_base2 = ((r_in + 0.6) * math.cos(ac + da_tooth), cy + (r_in + 0.6) * math.sin(ac + da_tooth))
            p_tip = (r_tip * math.cos(ac), cy + r_tip * math.sin(ac))
            p_tip_top = ((r_tip + 0.75) * math.cos(ac), cy + (r_tip + 0.75) * math.sin(ac))
            parts.append(
                _loft_convex_z(
                    m3d,
                    [
                        ([p_base1, p_base2, p_tip], 0.0),
                        ([p_base1, p_base2, p_tip], h - 0.9),
                        ([p_base1, p_base2, p_tip_top], h),
                    ],
                )
            )

    body = _union(m3d, parts)

    # Carve 2 symmetric chamfered triangular weight-relief truss cutouts in Gen 2 gusset web
    # (strictly in low-stress triangular pocket between neck & jaw outer shell -> preserves 3.8 mm root!)
    if truss_pockets and gusset > 0.5:
        y_jaw_top = cy + r_out - 1.5
        pocket_cuts = []
        for sgn in (-1.0, 1.0):
            tri_core = [
                (sgn * 5.2, y_jaw_top + 1.0),
                (sgn * 11.4, y_jaw_top - 2.6),
                (sgn * 5.2, y_jaw_top - 2.9),
            ]
            tri_flare = [
                (sgn * 4.5, y_jaw_top + 2.0),
                (sgn * 12.8, y_jaw_top - 3.1),
                (sgn * 4.5, y_jaw_top - 3.6),
            ]
            # Through vertical cutout + crisp 45 deg upper chamfer mouth!
            pocket_cuts.append(_prism_z(m3d, tri_core, -0.5, h + 0.5))
            pocket_cuts.append(_loft_convex_z(m3d, [(tri_core, h - 1.0), (tri_flare, h + 0.4)]))
        body = body - _union(m3d, pocket_cuts)

    return body


def build_finray_compliant_finger(params: dict[str, Any]):
    """Primitive 2: Style A dual V-rib compliant FinRay gripping fingers with chamfered truss bridge."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    flen = float(params.get("finger_len_mm", 52.0))
    gap_x = float(params.get("finger_gap_mm", 24.0))
    wall = float(params.get("wall_mm", 2.0))
    h = float(params.get("height_mm", 12.0))
    n_ribs = int(params.get("n_ribs", 4))

    parts = [root]
    y_base = DOCK_CFG["latch_paddle_y"] - 1.2  # -19.2 mm (clears thumb paddle at Y=-18.0 mm!)
    # Sculpted chamfered industrial crossbar
    parts.append(
        _chamfered_box(
            m3d, -gap_x / 2.0 - 9.5, gap_x / 2.0 + 9.5, y_base - 5.2, y_base, 0.0, h, ch_xy=2.2, ch_top=0.9, ch_bot=0.35
        )
    )
    parts.append(
        _chamfered_box(m3d, -5.6, 5.6, y_base - 1.5, DOCK_CFG["root_y_min"] - 1.0, 0.0, h, ch_xy=0.8, ch_top=0.85)
    )

    for sgn in (-1.0, 1.0):
        p_in_root = (sgn * (gap_x / 2.0), y_base - 3.2)
        p_out_root = (sgn * (gap_x / 2.0 + 9.0), y_base - 3.2)
        p_tip = (sgn * (gap_x / 2.0 + 2.0), y_base - 3.2 - flen)
        parts.append(_chamfered_strut_2d(m3d, p_in_root, p_tip, wall, 0.0, h, ch_top=0.65, ch_bot=0.25))
        parts.append(_chamfered_strut_2d(m3d, p_out_root, p_tip, wall * 1.15, 0.0, h, ch_top=0.65, ch_bot=0.25))
        for k in range(1, n_ribs + 1):
            t_in = k / (n_ribs + 1.2)
            t_out = (k - 0.35) / (n_ribs + 1.2)
            q_in = (p_in_root[0] + t_in * (p_tip[0] - p_in_root[0]), p_in_root[1] + t_in * (p_tip[1] - p_in_root[1]))
            q_out = (p_out_root[0] + t_out * (p_tip[0] - p_out_root[0]), p_out_root[1] + t_out * (p_tip[1] - p_out_root[1]))
            parts.append(_chamfered_strut_2d(m3d, q_in, q_out, max(1.4, wall * 0.78), 0.0, h - 0.6, ch_top=0.5))
    body = _union(m3d, parts)

    # 2 clean chamfered weight-relief slots in the crossbar flanking the central neck
    slot_cuts = []
    for sgn in (-1.0, 1.0):
        slot_cuts.append(_box(m3d, min(sgn * 7.2, sgn * 10.6), max(sgn * 7.2, sgn * 10.6), y_base - 3.6, y_base - 1.6, -0.5, h + 0.5))
    return body - _union(m3d, slot_cuts)


def build_thin_object_scoop_wedge(params: dict[str, Any]):
    """Primitive 3: Style A beveled industrial scoop wedge with tapered side guards & stiffening ribs."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    blen = float(params.get("blade_len_mm", 42.0))
    bw = float(params.get("blade_width_mm", 34.0))
    wall = float(params.get("wall_mm", 3.0))
    h = float(params.get("height_mm", 10.0))

    y_start = DOCK_CFG["latch_paddle_y"] - 1.2  # -19.2 mm
    y_tip = y_start - blen
    # Main tapered low-angle wedge flat on Z = 0.00 mm (0 overhang!)
    yz_pts = [
        (y_tip, 0.0),
        (y_start, 0.0),
        (y_start, h),
        (y_start - 3.6, h),
        (y_start - 8.5, wall),
        (y_tip, 0.8),
    ]
    wedge = (
        m3d.CrossSection([_ensure_ccw(yz_pts)])
        .extrude(bw)
        .rotate([90.0, 0.0, 90.0])
        .translate([-bw / 2.0, 0.0, 0.0])
    )
    # Tapered aerospace side retention guards (sloped leading nose -> sharp DJI/Leica silhouette!)
    guard_yz = [
        (y_tip + 5.0, 0.0),
        (y_start, 0.0),
        (y_start, h * 0.82),
        (y_start - 6.0, h * 0.82),
        (y_tip + 11.0, h * 0.48),
        (y_tip + 5.0, 1.4),
    ]
    guard_l = (
        m3d.CrossSection([_ensure_ccw(guard_yz)])
        .extrude(2.4)
        .rotate([90.0, 0.0, 90.0])
        .translate([-bw / 2.0, 0.0, 0.0])
    )
    guard_r = (
        m3d.CrossSection([_ensure_ccw(guard_yz)])
        .extrude(2.4)
        .rotate([90.0, 0.0, 90.0])
        .translate([bw / 2.0 - 2.4, 0.0, 0.0])
    )
    # 2 low-profile dorsal stiffening strakes on the rear wedge heel
    strakes = [
        _chamfered_box(m3d, sx - 1.0, sx + 1.0, y_start - 18.0, y_start - 1.0, 0.0, wall + 1.6, ch_top=0.6)
        for sx in (-6.5, 6.5)
    ]
    neck = _chamfered_box(m3d, -5.6, 5.6, y_start - 1.2, DOCK_CFG["root_y_min"] - 1.0, 0.0, h, ch_xy=0.8, ch_top=0.85)
    body = _union(m3d, [root, neck, wedge, guard_l, guard_r, *strakes])

    # Crisp 45 deg corner bevels on rear outer bolster corners
    bevel_cuts = []
    for sgn in (-1.0, 1.0):
        bevel_cuts.append(
            _prism_z(
                m3d,
                [
                    (sgn * (bw / 2.0 + 0.5), y_start + 0.5),
                    (sgn * (bw / 2.0 - 3.5), y_start + 0.5),
                    (sgn * (bw / 2.0 + 0.5), y_start - 3.5),
                ],
                -0.5,
                h + 0.5,
            )
        )
    return body - _union(m3d, bevel_cuts)


def build_narrow_gap_hook(params: dict[str, Any]):
    """Primitive 4: Style A chamfered industrial J-hook with truss-lightened gusseted root."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    slen = float(params.get("shaft_len_mm", 50.0))
    wall = float(params.get("wall_mm", 4.6))
    hook_w = float(params.get("hook_reach_mm", 14.5))
    h = float(params.get("height_mm", 10.0))

    y0 = DOCK_CFG["neck_y0"]
    y_tip = y0 - slen
    pts_gus_bot = [(-5.6, y0 + 2.0), (5.6, y0 + 2.0), (wall / 2.0, y0 - 16.0), (-wall / 2.0, y0 - 16.0)]
    pts_gus_top = [(-4.8, y0 + 1.4), (4.8, y0 + 1.4), (wall / 2.0 - 0.7, y0 - 16.0), (-wall / 2.0 + 0.7, y0 - 16.0)]
    gusset = _loft_convex_z(m3d, [(pts_gus_bot, 0.0), (pts_gus_bot, h - 0.85), (pts_gus_top, h)])

    shaft = _chamfered_strut_2d(m3d, (0.0, y0), (0.0, y_tip), wall, 0.0, h, ch_top=0.8, ch_bot=0.35)
    hook_leg = _chamfered_strut_2d(m3d, (0.0, y_tip), (hook_w, y_tip), wall, 0.0, h, ch_top=0.8, ch_bot=0.35)
    hook_lip = _chamfered_strut_2d(m3d, (hook_w, y_tip), (hook_w, y_tip + 9.5), wall * 0.9, 0.0, h, ch_top=0.75, ch_bot=0.35)
    neck = _chamfered_box(m3d, -5.6, 5.6, y0 - 1.2, DOCK_CFG["root_y_min"] - 1.0, 0.0, h, ch_xy=0.8, ch_top=0.85)
    body = _union(m3d, [root, neck, gusset, shaft, hook_leg, hook_lip])

    # Chamfered triangular weight-relief cutout in root gusset
    tri_cut = _prism_z(m3d, [(-2.0, y0 - 1.2), (2.0, y0 - 1.2), (0.0, y0 - 7.8)], -0.5, h + 0.5)
    return body - tri_cut


def build_switch_pusher_tip(params: dict[str, Any]):
    """Primitive 5: Style A industrial faceted switch pusher with lightened spine & tactile nose."""
    import manifold3d as m3d

    root = build_organ_adapter_root()
    tlen = float(params.get("tip_len_mm", 38.0))
    wall = float(params.get("wall_mm", 6.4))
    h = float(params.get("height_mm", 10.0))

    y0 = DOCK_CFG["neck_y0"]
    y_tip = y0 - tlen
    taper_bot = [(-5.6, y0 + 2.0), (5.6, y0 + 2.0), (wall / 2.0, y_tip), (-wall / 2.0, y_tip)]
    taper_top = [(-4.7, y0 + 1.4), (4.7, y0 + 1.4), (wall / 2.0 - 0.85, y_tip + 0.4), (-wall / 2.0 + 0.85, y_tip + 0.4)]
    spine = _loft_convex_z(m3d, [(taper_bot, 0.0), (taper_bot, h - 0.9), (taper_top, h)])
    # Faceted octagonal precision tip head
    tip_pad = _chamfered_box(
        m3d, -wall * 0.72, wall * 0.72, y_tip - wall * 0.65, y_tip + wall * 0.65, 0.0, h, ch_xy=2.0, ch_top=0.9, ch_bot=0.35
    )
    neck = _chamfered_box(m3d, -5.6, 5.6, y0 - 1.2, DOCK_CFG["root_y_min"] - 1.0, 0.0, h, ch_xy=0.8, ch_top=0.85)
    body = _union(m3d, [root, neck, spine, tip_pad])

    # Recessed weight-relief slot along mid-spine + crisp front tactile cross-notch
    cuts = [
        _chamfered_box(m3d, -1.3, 1.3, y_tip + 8.5, y0 - 6.0, 3.0, h + 0.5, ch_xy=0.6, ch_top=0.0),
        _prism_z(
            m3d,
            [(-0.7, y_tip - wall * 0.75), (0.7, y_tip - wall * 0.75), (0.0, y_tip - wall * 0.65 + 0.8)],
            -0.2,
            h + 0.4,
        ),
    ]
    return body - _union(m3d, cuts)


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
            "RWC Organ Compiler Style-A: SO-101/STS3215 Quick-Change Dock (0-magnet 0-sup)",
        ),
        (
            "so101_fit_coupon.stl",
            _shift_to_print_origin(build_fit_coupon()),
            "RWC Organ Compiler Style-A: SO-101/STS3215 2g Fit-Check Coupon (0-support)",
        ),
        (
            "gen1_can_claw_smooth.stl",
            _shift_to_print_origin(compile_organ(GEN1_CAN_CLAW_PARAMS)),
            "RWC Organ Compiler Style-A: Gen 1 Smooth Can Claw (Phi66mm baseline, 0-sup)",
        ),
        (
            "gen2_can_claw_ridged.stl",
            _shift_to_print_origin(compile_organ(GEN2_CAN_CLAW_PARAMS)),
            "RWC Organ Compiler Style-A: Gen 2 Truss+Ridged Can Claw (Phi66mm, 0-sup)",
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
