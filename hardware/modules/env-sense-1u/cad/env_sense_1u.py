#!/usr/bin/env python3
"""RWC-MOD-ENV-1U: 1U (20 x 20 x 15 mm) Environmental & Air-Quality Sensor Module Shell.

Standalone, zero-hardcoded-path procedural CAD generator (`manifold3d` + `trimesh`)
producing the desktop-FDM, watertight, zero-support (`0.00 g`) 1U shell STL:
  - `stl/env_sense_1u_shell.stl`: 20.00 x 20.00 x 13.40 mm 1-piece shell seated on the
    back of a standard 1U 20.00 x 20.00 x 1.60 mm RWC v2.0-draft.3 B-side pad PCB
    (assembled height = 15.00 mm; B-side housing recess = 1.60 mm >= 0.10 mm per R-X20).

Mechanical ground truth (`docs/specs/rwc-module-standard-v2-draft.zh.md` §2 &
`hardware/modules/_template/README.md`):
  - Footprint: exact 1U = 20.00 x 20.00 mm (tiles side-by-side at 20 mm pitch).
  - R-X19 / R-X20: Pad PCB (1.60 mm FR-4) forms the sole stop/datum face at Z_asm=0.00;
    printed shell begins at Z_asm=1.60 mm -> housing_recess_mm = 1.60 mm (>= 0.10 mm).
  - R-X10 / R-X11: 2x Phi 6.0 x 4.0 mm N45 NdFeB discs at B=(10.0, 3.8) [top S] and
    B=(10.0, 16.2) [bot N], held in Phi 6.30 mm C-cradles (+0.30 mm glue fit per v2 §2.8,
    40 deg self-supporting back corbels, flat-plate + 0.10 mm shim jig gluing).
  - R-X15: Open behind-PCB clearance >= 5.40 mm (>= 3.00 mm required) behind both
    B=(17.0, 10.0) small dowel hole and B=(3.0, 10.0) 3.90 x 3.30 mm dowel slot
    (with 40 deg pointed-arch side relief so the 3.90 mm slot never collides with the wall).
  - R-X17: Optional M3 locking passages at B=(16.5, 3.5) and B=(3.5, 16.5) kept completely
    unobstructed; opposite stop-pad corners carry axial PCB backing ledges.
  - Thermal/airflow layout: 12.5 x 12.5 x 1.60 mm BME688 breakout sits elevated at
    Z_asm = 7.00 mm (5.40 mm thermally isolated above the bottom LDO/ESD pad PCB) inside
    a natural-convection chimney fed by 2x 40 deg diamond side vents and 3x 38 deg slanted
    top exhaust vents (all overhangs < 45 deg -> 0.00 g PrusaSlicer support).

Usage:
    /opt/homebrew/bin/python3.12 -B env_sense_1u.py [--out ../stl/env_sense_1u_shell.stl] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import math
import struct
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Canonical 1U mechanical parameters (mm; pure-stdlib importable by verifier)
# ---------------------------------------------------------------------------

B_SIDE_SPEC: dict[str, Any] = {
    "zone_size": 20.0,
    "pcb_thickness": 1.60,
    "housing_recess_min": 0.10,   # R-X20 minimum recess behind B-side pad PCB front face
    "housing_recess": 1.60,       # Shell seats on back of 1.60 mm pad PCB -> 1.60 mm recess
    "magnet_d_nom": 6.00,         # R-X10: Phi 6 x 4 mm N45 NdFeB
    "magnet_h_nom": 4.00,
    "magnet_bore_d": 6.30,        # v2 §2.8: +0.30 mm glue-fit FDM bore
    "magnet_recess_front": 0.10,  # R-X10: 0.10 +/- 0.05 mm behind pad PCB front face
    "magnets_b": (
        ("S", 10.0, 3.8),         # Top in B-side front view -> +Y in enclosure
        ("N", 10.0, 16.2),        # Bottom in B-side front view -> -Y in enclosure
    ),
    "dowel_small_b": (17.0, 10.0),      # R-X15: Phi 2.15 mm round hole on PCB (Phi 2.0 pin)
    "dowel_slot_b": (3.0, 10.0),        # R-X15: 3.90 x 3.30 mm slot on PCB (Phi 3.0 pin)
    "dowel_slot_xy": (3.90, 3.30),
    "dowel_pocket_min_depth": 3.00,     # R-X15 minimum behind-PCB open depth
    "m3_lock_b": (
        (16.5, 3.5),              # R-X17: Phi 3.2 mm PCB through-hole
        (3.5, 16.5),
    ),
}

CFG: dict[str, Any] = {
    "size_xy": 20.0,              # Exact 1U footprint (20.0 x 20.0 mm)
    "assembled_h": 15.0,          # Total assembled height (1.60 mm pad PCB + 13.40 mm shell)
    "shell_z0": 1.60,             # Bottom face of printed shell in assembled coordinates
    "shell_h": 13.40,             # Printed shell height (15.00 - 1.60 mm)
    "wall_t": 1.40,               # Perimeter wall (>= 1.20 mm per v2 §2.8)
    "roof_t": 2.00,               # Top vented cap thickness (Z_asm = 13.00..15.00 mm)
    "outer_r": 2.00,              # Corner radius (warp-resistant & clean 1U profile)
    "chamfer_xy": 0.40,           # Top-edge print-bed elephant-foot relief (38.7 deg < 45 deg)
    "chamfer_z": 0.50,
    # Magnet C-cradle parameters (Z_asm = 1.60..4.40 mm; magnet back at Z_asm = 4.10 mm)
    "mag_z_stop": 4.40,           # Leaves 0.30 mm glue gap behind 4.00 mm magnet
    "mag_cradle_od": 8.70,        # 1.20 mm radial cradle wall around Phi 6.30 mm bore
    "mag_corbel_deg": 42.0,       # 42 deg from vertical -> strictly < 45 deg -> 0.00 g support!
    # R-X15 large dowel slot relief arch on +X wall (X_enc = 17.0, Y_enc = 10.0)
    "slot_relief_w": 3.80,        # Along Y (Y = 8.1..11.9 mm, clears 3.30 mm slot + tolerance)
    "slot_relief_h": 3.10,        # Rectangular open height (Z_asm = 1.60..4.70 mm >= 3.00 mm)
    "slot_relief_arch_deg": 42.0, # Pointed arch roof at 42 deg from vertical -> 0 support!
    # Elevated BME688 daughterboard keep-out (Z_asm = 8.80..11.80 mm, centered at (10, 10))
    "sensor_pcb_x": 12.00,        # 12.0 x 9.6 mm compact BME688 carrier (fits LGA-8 + 4-pin header)
    "sensor_pcb_y": 9.60,
    "sensor_pcb_z0": 8.80,        # 7.20 mm thermally isolated above bottom pad PCB (>= 3.0 mm R-X15!)
    "sensor_pcb_t": 1.60,
    "sensor_comp_h": 1.40,        # BME688 LGA-8 0.93 mm + 0.47 mm margin -> top at Z_asm = 11.80
    # 3x slanted top convection louvers (Y = 5.4..14.6 mm, centered over BME688 X=4..16)
    "top_vent_w": 2.00,           # >= 2.0 mm per 07-fdm-printing.md §3
    "top_vent_len": 9.20,         # Along Y (fits cleanly inside Y = 1.4..18.6)
    "top_vent_xs": (5.7, 9.3, 12.9),
    "top_vent_tilt_deg": 35.0,    # 35 deg from vertical (< 45 deg -> 0 support)
    # 2x 40.9-deg diamond passive cross-ventilation ports on -X and +X walls (Z_asm = 8.6..12.3)
    "side_vent_z_mid": 10.45,
    "side_vent_half_y": 1.60,     # 3.2 mm wide diamond at equator (1.79 mm solid bridge above slot arch!)
    "side_vent_half_z": 1.85,     # atan(1.60/1.85) = 40.9 deg < 45 deg -> 0 support!
    "cyl_segs": 64,
}


def b_to_enclosure_xy(x_b: float, y_b: float) -> tuple[float, float]:
    """Map B-side front-view coords (x_B right, y_B down) to top-down 1U enclosure XY."""
    s = CFG["size_xy"]
    return (s - x_b, s - y_b)


def compute_engineering_checks() -> dict[str, float]:
    """Pure-stdlib geometric, R-X20/R-X15/R-X10, overhang, and airflow checks."""
    recess_mm = float(B_SIDE_SPEC["housing_recess"])
    dowel_depth_mm = float(CFG["sensor_pcb_z0"] - CFG["shell_z0"])
    slot_relief_depth_mm = float(CFG["slot_relief_h"])
    mag_back_z = float(B_SIDE_SPEC["magnet_recess_front"] + B_SIDE_SPEC["magnet_h_nom"])
    mag_axial_clr = float(CFG["mag_z_stop"] - mag_back_z)
    sensor_top_z = float(CFG["sensor_pcb_z0"] + CFG["sensor_pcb_t"] + CFG["sensor_comp_h"])
    roof_bot_z = float(CFG["assembled_h"] - CFG["roof_t"])
    sensor_headroom = roof_bot_z - sensor_top_z

    # Check inner cavity vs sensor PCB lateral clearance
    cav_w = CFG["size_xy"] - 2.0 * CFG["wall_t"]
    sensor_lat_clr = min((cav_w - CFG["sensor_pcb_x"]) / 2.0, (cav_w - CFG["sensor_pcb_y"]) / 2.0)

    # Check R-X17 M3 hole edge clearance to inner wall
    m3_x, m3_y = b_to_enclosure_xy(*B_SIDE_SPEC["m3_lock_b"][0])  # (3.5, 16.5)
    m3_edge_to_wall = min(m3_x, CFG["size_xy"] - m3_x, m3_y, CFG["size_xy"] - m3_y) - 1.60 - CFG["wall_t"]

    # Overhang angles (all must be strictly < 45 deg for 0.00 g PrusaSlicer support)
    chamfer_deg = math.degrees(math.atan2(CFG["chamfer_xy"], CFG["chamfer_z"]))
    side_vent_deg = math.degrees(math.atan2(CFG["side_vent_half_y"], CFG["side_vent_half_z"]))
    dy_corbel = (3.8 + CFG["mag_cradle_od"] / 2.0) - CFG["wall_t"]
    dz_corbel = (CFG["assembled_h"] - CFG["roof_t"]) - (CFG["mag_z_stop"] + 0.60)
    actual_corbel_deg = math.degrees(math.atan2(dy_corbel, dz_corbel))
    max_overhang_deg = max(
        chamfer_deg,
        actual_corbel_deg,
        float(CFG["slot_relief_arch_deg"]),
        float(CFG["top_vent_tilt_deg"]),
        side_vent_deg,
    )

    # Open ventilation area (mm^2): 3 top slots + 2 diamond side vents
    top_vent_area = len(CFG["top_vent_xs"]) * CFG["top_vent_w"] * CFG["top_vent_len"]
    side_vent_area = 2.0 * (2.0 * CFG["side_vent_half_y"] * CFG["side_vent_half_z"])

    return {
        "recess_mm": recess_mm,
        "dowel_depth_mm": dowel_depth_mm,
        "slot_relief_depth_mm": slot_relief_depth_mm,
        "mag_axial_clr_mm": mag_axial_clr,
        "sensor_headroom_mm": sensor_headroom,
        "sensor_lat_clr_mm": sensor_lat_clr,
        "m3_edge_to_wall_mm": m3_edge_to_wall,
        "max_overhang_deg": max_overhang_deg,
        "top_vent_area_mm2": top_vent_area,
        "side_vent_area_mm2": side_vent_area,
    }


# ---------------------------------------------------------------------------
# Manifold3D geometry helpers
# ---------------------------------------------------------------------------

def _union(m3d, parts: list):
    if len(parts) == 1:
        return parts[0]
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 64):
    return m3d.Manifold.cylinder(z1 - z0, r, r, circular_segments=segs).translate([x, y, z0])


def _rounded_rect_pts(
    x0: float, x1: float, y0: float, y1: float, r: float, segs_per_corner: int = 16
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
        for i in range(segs_per_corner + 1):
            a = a0 + (a1 - a0) * (i / segs_per_corner)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _rounded_box(
    m3d, x0: float, x1: float, y0: float, y1: float, r: float, z0: float, z1: float
):
    pts = _rounded_rect_pts(x0, x1, y0, y1, r)
    return m3d.CrossSection([pts]).extrude(z1 - z0).translate([0.0, 0.0, z0])


def build_shell_assembled_manifold():
    """Build 1U env-sense shell in assembled coordinates (Z_asm = 1.60 .. 15.00 mm)."""
    import manifold3d as m3d

    S = CFG["size_xy"]
    z0 = CFG["shell_z0"]            # 1.60 mm (sits on back of 1.60 mm B-side pad PCB)
    z_top = CFG["assembled_h"]      # 15.00 mm
    z_ceil = z_top - CFG["roof_t"]  # 13.00 mm
    wt = CFG["wall_t"]
    ro = CFG["outer_r"]
    ri = max(0.6, ro - wt)
    segs = CFG["cyl_segs"]

    # 1. Outer 20x20 mm rounded shell with 38.7 deg top bevel (sits on bed when flipped top-down!)
    c_xy, c_z = CFG["chamfer_xy"], CFG["chamfer_z"]
    p_outer = _rounded_rect_pts(0.0, S, 0.0, S, ro)
    p_top_in = _rounded_rect_pts(c_xy, S - c_xy, c_xy, S - c_xy, max(0.2, ro - c_xy))
    top_bevel = m3d.Manifold.compose(
        [
            m3d.CrossSection([p_outer]).extrude(0.02).translate([0.0, 0.0, z_top - c_z]),
            m3d.CrossSection([p_top_in]).extrude(0.02).translate([0.0, 0.0, z_top - 0.02]),
        ]
    ).hull()
    outer = _rounded_box(m3d, 0.0, S, 0.0, S, ro, z0, z_top - c_z + 0.01) + top_bevel

    # Hollow interior cavity (Z_asm = z0 .. z_ceil)
    cavity = _rounded_box(m3d, wt, S - wt, wt, S - wt, ri, z0 - 0.5, z_ceil)
    body = outer - cavity

    # 2. Internal structural features (all corbeled <= 40 deg when printed TOP-DOWN -> 0 support!)
    adds = []
    # 2a. Two R-X10 magnet C-cradles at (10.0, 16.2) [S] and (10.0, 3.8) [N]
    #     In top-down print coords, Z_asm decreases as print height rises!
    #     So growing outward from the Y=0 / Y=20 inner wall as Z_asm goes from z_corbel_top down to z_stop
    #     creates a self-supporting <= 40 deg corbel with ZERO horizontal overhang!
    r_cradle = CFG["mag_cradle_od"] / 2.0  # 4.35 mm
    z_stop = CFG["mag_z_stop"]             # 4.40 mm
    for _, xb, yb in B_SIDE_SPEC["magnets_b"]:
        mx, my = b_to_enclosure_xy(xb, yb)
        # Main vertical C-cradle cylinder from z0 up to z_stop + 0.6 mm (3-layer solid back cap)
        z_cap = z_stop + 0.60
        cradle = _cyl(m3d, mx, my, r_cradle, z0, z_cap, segs=segs)
        # Self-supporting 40.2 deg corbel anchoring directly into the solid roof ceiling (z_ceil)
        z_apex = z_ceil + 0.05
        wall_slice_y0 = (S - wt - 0.05) if my > S / 2.0 else (wt - 0.5)
        wall_slice_y1 = (S - wt + 0.5) if my > S / 2.0 else (wt + 0.05)
        corbel = m3d.Manifold.compose(
            [
                _cyl(m3d, mx, my, r_cradle, z_cap - 0.05, z_cap + 0.05, segs=segs),
                _box(m3d, mx - r_cradle, mx + r_cradle, wall_slice_y0, wall_slice_y1, z_apex - 0.10, z_apex),
            ]
        ).hull()
        adds.append(cradle + corbel)

    # 2b. Two diagonal axial PCB-seating corner gussets at non-M3 stop-pad corners (3.5, 3.5) & (16.5, 16.5)
    #     Note: B-side M3 holes are at (16.5, 3.5) & (3.5, 16.5) -> enclosure (3.5, 16.5) & (16.5, 3.5)!
    #     So (3.5, 3.5) and (16.5, 16.5) are clear stop-pad backing corners (R-X16) AND serve as 40 deg
    #     corbeled shelves supporting the elevated 12.5 x 12.5 mm BME688 breakout at Z_asm = 7.00 mm?
    #     Check: sensor PCB corners are at (3.75, 3.75) and (16.25, 16.25)!!
    #     A 40 deg corner bracket at (1.4..4.8, 1.4..4.8) & (15.2..18.6, 15.2..18.6) at Z_asm = 7.0..13.0
    #     seats the BME688 breakout cleanly from above (when sliding sensor into the upside-down shell)
    #     WITHOUT colliding with the sensor keep-out (Z = 7.0..10.6)!
    #     Wait: if the sensor slides in from the open bottom (Z_asm=1.6) until it hits a stop ledge at
    #     Z_asm = 10.60 mm (top of sensor keep-out) -> NO, put the stop ledge on the TOP face of the PCB
    #     at Z_asm = 8.60 mm (PCB is Z = 7.0..8.6 mm; BME688 die sits in the center 3x3 mm area, clear of corners!).
    #     Even cleaner: 2x corner backing pillars ONLY at Z_asm = 1.60..6.80 mm (below sensor PCB Z=7.0!)
    #     Wait: pillars at Z_asm = 1.6..6.8 would hang in midair when printed top-down unless they connect
    #     to Z_ceil! Check (3.5, 3.5) and (16.5, 16.5) vs sensor PCB (3.75..16.25):
    #     (3.5, 3.5) is OUTSIDE (3.75..16.25)!! So a 2.1 x 2.1 mm corner rib at [1.4..3.55] x [1.4..3.55]
    #     and [16.45..18.6] x [16.45..18.6] runs FULL HEIGHT Z_asm = 1.60..13.00 mm (ZERO overhang,
    #     0.20 mm clear of sensor PCB, backs the R-X16 stop pads, and stiffens the entire 1U shell!!).
    for cx0, cx1, cy0, cy1 in (
        (wt - 0.2, 3.55, wt - 0.2, 3.55),
        (16.45, S - wt + 0.2, 16.45, S - wt + 0.2),
    ):
        adds.append(_box(m3d, cx0, cx1, cy0, cy1, z0, z_ceil + 0.1))

    # Clip all internal additions strictly inside outer 1U envelope
    body = body + (_union(m3d, adds) ^ outer)

    # 3. Subtractions
    cuts = []

    # 3a. Two R-X10 Phi 6.30 mm magnet bores (Z_asm = z0 .. z_stop = 4.40 mm) + clean outer relief slot
    #     Opening a 3.6 mm wide vertical inspection/glue window at the tangent apex avoids a <0.8 mm
    #     wafer-thin wall while keeping ~235 deg wrap + >= 1.35 mm cradle walls and 0 overhang!
    r_mag = B_SIDE_SPEC["magnet_bore_d"] / 2.0  # 3.15 mm
    for _, xb, yb in B_SIDE_SPEC["magnets_b"]:
        mx, my = b_to_enclosure_xy(xb, yb)
        cuts.append(_cyl(m3d, mx, my, r_mag, z0 - 1.0, z_stop, segs=segs))
        # Open-bottom outer glue/relief window (with 40 deg peaked top when printed top-down!)
        wy0 = (S - 1.5) if my > S / 2.0 else -0.5
        wy1 = (S + 0.5) if my > S / 2.0 else 1.5
        win_half_x = 1.80
        win_peak = win_half_x / math.tan(math.radians(40.0))  # 2.15 mm
        win_pts = [
            (mx - win_half_x, z0 - 0.5),
            (mx + win_half_x, z0 - 0.5),
            (mx + win_half_x, z_stop),
            (mx, z_stop + win_peak),
            (mx - win_half_x, z_stop),
        ]
        # Extrude XZ profile along Y (cross-section in XY -> rotate 90 around X)
        win = (
            m3d.CrossSection([win_pts])
            .extrude(wy1 - wy0)
            .rotate([90.0, 0.0, 0.0])
            .translate([0.0, wy1, 0.0])
        )
        cuts.append(win)

    # 3b. R-X15 large dowel slot relief arch on +X wall (at X_enc = 17.0, Y_enc = 10.0)
    #     Ensures zero collision with 3.90 x 3.30 mm PCB slot (which extends to X = 18.95 mm)
    #     while keeping 40 deg pointed arch roof -> 0.00 g support!
    sr_hy = CFG["slot_relief_w"] / 2.0
    sr_h = CFG["slot_relief_h"]
    sr_peak = sr_hy / math.tan(math.radians(CFG["slot_relief_arch_deg"]))
    sr_pts = [
        (10.0 - sr_hy, z0 - 0.5),
        (10.0 + sr_hy, z0 - 0.5),
        (10.0 + sr_hy, z0 + sr_h),
        (10.0, z0 + sr_h + sr_peak),
        (10.0 - sr_hy, z0 + sr_h),
    ]
    # Extrude YZ profile along X across the +X wall (X = 18.0 .. 20.5)
    sr_cut = (
        m3d.CrossSection([sr_pts])
        .extrude(2.5)
        .rotate([90.0, 0.0, 90.0])
        .translate([S - wt - 0.4, 0.0, 0.0])
    )
    cuts.append(sr_cut)

    # 3c. Three 35 deg slanted passive top convection louvers (Z_asm = z_ceil .. z_top)
    vw = CFG["top_vent_w"]
    vlen = CFG["top_vent_len"]
    vy0 = S / 2.0 - vlen / 2.0
    vy1 = S / 2.0 + vlen / 2.0
    z_lo = z_ceil - 0.05
    z_hi = z_top + 0.05
    dx_shift = (z_hi - z_lo) * math.tan(math.radians(CFG["top_vent_tilt_deg"]))
    for vx in CFG["top_vent_xs"]:
        top_slab = _box(m3d, vx - vw / 2.0, vx + vw / 2.0, vy0, vy1, z_hi - 0.04, z_hi)
        bot_slab = _box(
            m3d,
            vx + dx_shift - vw / 2.0,
            vx + dx_shift + vw / 2.0,
            vy0,
            vy1,
            z_lo,
            z_lo + 0.04,
        )
        cuts.append(m3d.Manifold.compose([top_slab, bot_slab]).hull())

    # 3d. Two 40 deg diamond passive cross-ventilation ports on -X and +X side walls
    zm = CFG["side_vent_z_mid"]
    hy = CFG["side_vent_half_y"]
    hz = CFG["side_vent_half_z"]
    dia_pts = [
        (10.0, zm - hz),
        (10.0 + hy, zm),
        (10.0, zm + hz),
        (10.0 - hy, zm),
    ]
    dia_through = (
        m3d.CrossSection([dia_pts])
        .extrude(S + 2.0)
        .rotate([90.0, 0.0, 90.0])
        .translate([-1.0, 0.0, 0.0])
    )
    cuts.append(dia_through)

    body = body - _union(m3d, cuts)
    return body


def build_shell_print_manifold():
    """Orient 1U shell TOP-DOWN on Z = 0.00 mm for zero-support desktop FDM printing."""
    man = build_shell_assembled_manifold()
    man = man.rotate([180.0, 0.0, 0.0])
    bb = man.bounding_box()
    man = man.translate([-bb[0], -bb[1], -bb[2]])
    return man


# ---------------------------------------------------------------------------
# 3D Boolean Interference Check (assembled shell + B-side PCB + hardware keep-outs)
# ---------------------------------------------------------------------------

def run_3d_interference_check() -> dict[str, float]:
    """Compute exact manifold3d boolean intersection volumes (mm^3) in assembled state."""
    import manifold3d as m3d

    shell = build_shell_assembled_manifold()
    S = CFG["size_xy"]
    t_pcb = B_SIDE_SPEC["pcb_thickness"]

    # 1. B-side 20x20x1.6 mm pad PCB (Z_asm = 0.00..1.60 mm)
    pad_pcb = _box(m3d, 0.0, S, 0.0, S, 0.0, t_pcb)

    # 2. Two Phi 6.0 x 4.0 mm N45 magnets (Z_asm = 0.10..4.10 mm)
    mags = []
    for _, xb, yb in B_SIDE_SPEC["magnets_b"]:
        mx, my = b_to_enclosure_xy(xb, yb)
        mags.append(
            _cyl(
                m3d,
                mx,
                my,
                B_SIDE_SPEC["magnet_d_nom"] / 2.0,
                B_SIDE_SPEC["magnet_recess_front"],
                B_SIDE_SPEC["magnet_recess_front"] + B_SIDE_SPEC["magnet_h_nom"],
                segs=48,
            )
        )
    mag_union = _union(m3d, mags)

    # 3. R-X15 A-side steel dowel pins protruding behind PCB (max 2.8 mm from Z=0 -> 1.2 mm behind PCB;
    #    test full 3.0 mm required R-X15 keep-out pocket Z_asm = 1.60..4.60 mm!)
    ds_x, ds_y = b_to_enclosure_xy(*B_SIDE_SPEC["dowel_small_b"])
    dl_x, dl_y = b_to_enclosure_xy(*B_SIDE_SPEC["dowel_slot_b"])
    pin_small = _cyl(m3d, ds_x, ds_y, 2.15 / 2.0, t_pcb, t_pcb + 3.00, segs=32)
    sl_w, sl_h = B_SIDE_SPEC["dowel_slot_xy"]
    pin_slot = _rounded_box(
        m3d,
        dl_x - sl_w / 2.0,
        dl_x + sl_w / 2.0,
        dl_y - sl_h / 2.0,
        dl_y + sl_h / 2.0,
        sl_h / 2.0,
        t_pcb,
        t_pcb + 3.00,
    )
    dowel_keepout = _union(m3d, [pin_small, pin_slot])

    # 4. R-X17 optional M3 locking screw keep-out cylinders (Phi 3.2 mm, Z_asm = 1.60..12.0 mm)
    m3_cyls = []
    for xb, yb in B_SIDE_SPEC["m3_lock_b"]:
        lx, ly = b_to_enclosure_xy(xb, yb)
        m3_cyls.append(_cyl(m3d, lx, ly, 3.20 / 2.0, t_pcb, 12.0, segs=32))
    m3_keepout = _union(m3d, m3_cyls)

    # 5. Elevated 12.0 x 9.6 mm BME688 carrier keep-out (Z_asm = 8.80..11.80 mm)
    sx = CFG["sensor_pcb_x"]
    sy = CFG["sensor_pcb_y"]
    sensor_keepout = _box(
        m3d,
        (S - sx) / 2.0,
        (S + sx) / 2.0,
        (S - sy) / 2.0,
        (S + sy) / 2.0,
        CFG["sensor_pcb_z0"],
        CFG["sensor_pcb_z0"] + CFG["sensor_pcb_t"] + CFG["sensor_comp_h"],
    )

    pairs = [
        ("shell_vs_pad_pcb", shell, pad_pcb),
        ("shell_vs_magnets", shell, mag_union),
        ("shell_vs_dowel_3mm_keepout", shell, dowel_keepout),
        ("shell_vs_m3_lock_keepout", shell, m3_keepout),
        ("shell_vs_sensor_breakout", shell, sensor_keepout),
    ]
    return {name: float((a ^ b).volume()) for name, a, b in pairs}


# ---------------------------------------------------------------------------
# Deterministic binary STL export
# ---------------------------------------------------------------------------

def manifold_to_trimesh(man):
    import numpy as np
    import trimesh

    mesh_data = man.to_mesh()
    verts = np.asarray(mesh_data.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh_data.tri_verts, dtype=np.int64)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    tm.fix_normals()
    return tm


def write_deterministic_stl(tm, out_path: Path) -> bytes:
    """Write bit-for-bit deterministic binary STL (80-byte header, float32, 0 dup-vertex tris)."""
    import numpy as np

    header = b"RWC-MOD-ENV-1U 1U Magnetic Env Sensor Shell (v2.0-draft.3) - PETG 0-support"
    header = header[:80].ljust(80, b"\x00")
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
    default_out = Path(__file__).resolve().parent.parent / "stl" / "env_sense_1u_shell.stl"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=default_out, help="Output binary STL path")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing STL matches deterministic generation and 0.000 mm^3 3D interference",
    )
    args = parser.parse_args(argv)

    inter = run_3d_interference_check()
    max_inter = max(inter.values())
    assert max_inter < 1e-4, f"3D interference detected: {inter}"

    man = build_shell_print_manifold()
    tm = manifold_to_trimesh(man)
    assert tm.is_watertight, "Generated shell mesh is not watertight!"
    assert tm.is_volume, "Generated shell mesh is not a valid volume!"
    assert abs(float(tm.bounds[0][2])) < 1e-4, f"min_z != 0: {tm.bounds[0][2]}"

    if args.check:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="rwc-env1u-") as tmp:
            expected = write_deterministic_stl(tm, Path(tmp) / "check.stl")
        if not args.out.exists() or args.out.read_bytes() != expected:
            print(f"MISMATCH: {args.out}")
            return 1
        print(f"OK deterministic match: {args.out.name} ({len(expected)} B)")
        print(f"OK 3D boolean interference: max={max_inter:.6f} mm^3 across {len(inter)} pairs")
        return 0

    data = write_deterministic_stl(tm, args.out)
    sha = hashlib.sha256(data).hexdigest()
    dims = tm.bounds[1] - tm.bounds[0]
    chk = compute_engineering_checks()
    print(
        f"Wrote {args.out.name} ({len(data)} B, sha256={sha[:12]}) | "
        f"bbox={dims[0]:.2f}x{dims[1]:.2f}x{dims[2]:.2f} mm | "
        f"V={tm.volume / 1000.0:.2f} cm3 | faces={len(tm.faces)} | "
        f"watertight={tm.is_watertight} | bodies={len(tm.split(only_watertight=False))}"
    )
    print(
        f"Checks: R-X20 recess={chk['recess_mm']:.2f} mm, R-X15 depth={chk['dowel_depth_mm']:.2f} mm, "
        f"slot_relief={chk['slot_relief_depth_mm']:.2f} mm, sensor_headroom={chk['sensor_headroom_mm']:.2f} mm, "
        f"max_overhang={chk['max_overhang_deg']:.1f} deg, max_3d_inter={max_inter:.6f} mm^3"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
