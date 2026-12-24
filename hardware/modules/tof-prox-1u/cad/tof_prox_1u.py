#!/usr/bin/env python3
"""RWC-MOD-TOF-1U: 1U (20 x 20 x 15 mm) Short-Range ToF Proximity Module Shell (VL53L4CD).

Standalone, zero-hardcoded-path procedural CAD generator (`manifold3d` + `trimesh`)
producing the desktop-FDM, watertight, zero-support (`0.00 g`) 1U optical-window shell:
  - `stl/tof_prox_1u_shell.stl`: 20.00 x 20.00 x 13.40 mm 1-piece shell seated on the
    back of a standard 1U 20.00 x 20.00 x 1.60 mm RWC v2.0-draft.3 B-side pad PCB
    (assembled height = 15.00 mm; B-side housing recess = 1.60 mm >= 0.10 mm per R-X20).

Mechanical & optical ground truth:
  - RWC v2.0-draft.3 8-contact magnetic interface (`docs/specs/rwc-module-standard-v2-draft.zh.md` §2,
    `hardware/modules/_template/README.md`):
      * Exact 1U footprint: 20.00 x 20.00 mm (tiles cleanly at 20 mm pitch).
      * R-X19 / R-X20: 1.60 mm pad PCB forms the sole stop/datum face at Z_asm = 0.00 mm;
        printed shell begins at Z_asm = 1.60 mm -> housing_recess_mm = 1.60 mm (>= 0.10 mm).
      * R-X10 / R-X11: 2x Phi 6.0 x 4.0 mm N45 NdFeB discs at B=(10.0, 3.8) [top S] and
        B=(10.0, 16.2) [bot N], held in Phi 6.30 mm C-cradles (+0.30 mm glue fit, 40.2 deg
        self-supporting back corbels, flat-plate + 0.10 mm shim jig gluing).
      * R-X15: Open behind-PCB clearance = 8.20 mm (>= 3.00 mm required) behind B=(17.0, 10.0)
        small dowel hole and B=(3.0, 10.0) 3.90 x 3.30 mm slot (with 42 deg pointed-arch
        side relief deep 3.10 mm >= 3.00 mm).
      * R-X17: Optional M3 locking passages at B=(16.5, 3.5) and B=(3.5, 16.5) kept clear.
  - ST VL53L4CD optical clearance (`DS13812` Rev 8; `hardware/humanoid-a/electronics/guard-board/`):
      * VL53L4CD LGA-12 package (4.4 x 2.4 x 1.0 mm) centered on a 12.0 x 9.6 x 1.6 mm carrier
        at Z_asm = 9.80 mm -> optical emitter/SPAD top surface at Z_opt = 12.40 mm (0.60 mm
        below inner ceiling Z_ceil = 13.00 mm, 2.60 mm below outer roof Z_top = 15.00 mm).
      * Open cover-glass-free flared optical window (inner 6.40 x 4.40 mm -> outer 9.00 x 7.00 mm,
        parallel-offset flare slope = 33.0 deg everywhere < 45 deg -> 0.00 g support) clears
        >= 41.5 deg half-cone (83.0 deg full cone) from the outer edges of the full 4.4 x 2.4 mm
        package — well above the 18 deg full FoV (9 deg half-angle) and >= 25 deg exclusion cone
        margin, eliminating emitter/SPAD crosstalk (print in matte-black PETG per ST AN5694).

Usage:
    /opt/homebrew/bin/python3.12 -B tof_prox_1u.py [--out ../stl/tof_prox_1u_shell.stl] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import math
import struct
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Canonical 1U mechanical & optical parameters (mm; pure-stdlib importable)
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
    "dowel_small_b": (17.0, 10.0),      # R-X15: Phi 2.15 mm round hole on PCB
    "dowel_slot_b": (3.0, 10.0),        # R-X15: 3.90 x 3.30 mm slot on PCB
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
    "roof_t": 2.00,               # Top optical baffle roof thickness (Z_asm = 13.00..15.00 mm)
    "outer_r": 2.00,              # Corner fillet radius
    "chamfer_xy": 0.40,           # Top-edge elephant-foot bevel (38.7 deg < 45 deg -> 0 support)
    "chamfer_z": 0.50,
    # Magnet C-cradle parameters (Z_asm = 1.60..4.40 mm; magnet back at Z_asm = 4.10 mm)
    "mag_z_stop": 4.40,           # 0.30 mm glue gap behind 4.00 mm magnet
    "mag_cradle_od": 8.70,        # 1.20 mm radial cradle wall around Phi 6.30 mm bore
    # R-X15 large dowel slot relief arch on +X wall (X_enc = 17.0, Y_enc = 10.0)
    "slot_relief_w": 3.80,        # Along Y (Y = 8.1..11.9 mm)
    "slot_relief_h": 3.10,        # Rectangular open height (Z_asm = 1.60..4.70 mm >= 3.00 mm)
    "slot_relief_arch_deg": 42.0, # Pointed arch roof at 42 deg from vertical -> 0 support!
    # VL53L4CD carrier PCB & LGA-12 optical package (centered at X=10.0, Y=10.0)
    "sensor_pcb_x": 12.00,        # 12.0 x 9.6 mm carrier PCB (I2C + XSHUT + GPIO1 header)
    "sensor_pcb_y": 9.60,
    "sensor_pcb_z0": 9.80,        # 8.20 mm clear above B-side pad PCB (>= 3.0 mm R-X15!)
    "sensor_pcb_t": 1.60,         # Carrier PCB top at Z_asm = 11.40 mm
    "tof_pkg_x": 4.40,            # ST DS13812 LGA-12 package length (emitter + SPAD axis)
    "tof_pkg_y": 2.40,            # ST DS13812 LGA-12 package width
    "tof_pkg_h": 1.00,            # ST DS13812 LGA-12 package height -> Z_opt = 12.40 mm
    "tof_fov_full_deg": 18.0,     # Nominal VL53L4CD full FoV (9.0 deg half-angle)
    "fov_margin_half_deg": 25.0,  # Mandatory conservative half-cone exclusion check (>= 25 deg)
    # Recessed flared optical aperture (Z_ceil = 13.00 -> Z_top = 15.00 mm, open cover-glass-free)
    # Parallel-offset rounded flare (d=1.30 mm, r_out = r_in + d) keeps uniform 33.0 deg slope
    # everywhere including corners (< 45 deg -> 0.00 g support) while clearing >= 41.5 deg half-cone!
    "win_in_x": 6.40,             # Inner window at Z_ceil = 13.00 mm (1.00 mm/side past 4.4 mm pkg)
    "win_in_y": 4.40,             # Inner window at Z_ceil = 13.00 mm (1.00 mm/side past 2.4 mm pkg)
    "win_out_x": 9.00,            # Outer window at Z_top = 15.00 mm (uniform 33.0 deg parallel flare)
    "win_out_y": 7.00,            # Outer window at Z_top = 15.00 mm (uniform 33.0 deg parallel flare)
    "win_corner_r": 0.80,         # Inner rounded corner radius (outer = 0.80 + 1.30 = 2.10 mm)
    # Small side pressure-equalization / thermal slots (40 deg diamond on -X wall only, clears +X arch)
    "side_vent_z_mid": 10.60,
    "side_vent_half_y": 1.40,     # 2.8 mm wide diamond on -X & +X walls (Z = 8.95..12.25)
    "side_vent_half_z": 1.65,     # atan(1.40/1.65) = 40.3 deg < 45 deg -> 0 support!
    "cyl_segs": 64,
}


def b_to_enclosure_xy(x_b: float, y_b: float) -> tuple[float, float]:
    """Map B-side front-view coords (x_B right, y_B down) to top-down 1U enclosure XY."""
    s = CFG["size_xy"]
    return (s - x_b, s - y_b)


def compute_engineering_checks() -> dict[str, float]:
    """Pure-stdlib geometric, R-X20/R-X15/R-X10, optical FoV clearance, and overhang checks."""
    recess_mm = float(B_SIDE_SPEC["housing_recess"])
    dowel_depth_mm = float(CFG["sensor_pcb_z0"] - CFG["shell_z0"])
    slot_relief_depth_mm = float(CFG["slot_relief_h"])
    mag_back_z = float(B_SIDE_SPEC["magnet_recess_front"] + B_SIDE_SPEC["magnet_h_nom"])
    mag_axial_clr = float(CFG["mag_z_stop"] - mag_back_z)

    # Optical FoV clearance math from outer edges of the full 4.4 x 2.4 mm VL53L4CD package
    z_opt = float(CFG["sensor_pcb_z0"] + CFG["sensor_pcb_t"] + CFG["tof_pkg_h"])  # 12.40 mm
    z_ceil = float(CFG["assembled_h"] - CFG["roof_t"])                            # 13.00 mm
    z_top = float(CFG["assembled_h"])                                             # 15.00 mm
    dz_in = z_ceil - z_opt                                                        # 0.60 mm
    dz_out = z_top - z_opt                                                        # 2.60 mm

    in_margin_x = (CFG["win_in_x"] - CFG["tof_pkg_x"]) / 2.0
    in_margin_y = (CFG["win_in_y"] - CFG["tof_pkg_y"]) / 2.0
    out_margin_x = (CFG["win_out_x"] - CFG["tof_pkg_x"]) / 2.0
    out_margin_y = (CFG["win_out_y"] - CFG["tof_pkg_y"]) / 2.0

    half_cone_in_deg = math.degrees(math.atan2(min(in_margin_x, in_margin_y), dz_in))
    half_cone_out_deg = math.degrees(math.atan2(min(out_margin_x, out_margin_y), dz_out))
    min_clear_half_cone_deg = min(half_cone_in_deg, half_cone_out_deg)

    # Flare slope of optical window (from vertical; must be < 45 deg for 0.00 g support!)
    flare_dx = (CFG["win_out_x"] - CFG["win_in_x"]) / 2.0
    flare_dy = (CFG["win_out_y"] - CFG["win_in_y"]) / 2.0
    win_flare_deg = math.degrees(math.atan2(max(flare_dx, flare_dy), CFG["roof_t"]))

    # Overhang angles across all features
    chamfer_deg = math.degrees(math.atan2(CFG["chamfer_xy"], CFG["chamfer_z"]))
    side_vent_deg = math.degrees(math.atan2(CFG["side_vent_half_y"], CFG["side_vent_half_z"]))
    dy_corbel = (3.8 + CFG["mag_cradle_od"] / 2.0) - CFG["wall_t"]
    dz_corbel = z_ceil - (CFG["mag_z_stop"] + 0.60)
    corbel_deg = math.degrees(math.atan2(dy_corbel, dz_corbel))
    max_overhang_deg = max(
        chamfer_deg,
        corbel_deg,
        float(CFG["slot_relief_arch_deg"]),
        win_flare_deg,
        side_vent_deg,
    )

    # Solid wall web between +X R-X15 slot arch peak and +X diamond vent bottom
    sr_peak_z = CFG["shell_z0"] + CFG["slot_relief_h"] + (CFG["slot_relief_w"] / 2.0) / math.tan(
        math.radians(CFG["slot_relief_arch_deg"])
    )
    side_vent_bot_z = CFG["side_vent_z_mid"] - CFG["side_vent_half_z"]
    plus_x_web_mm = side_vent_bot_z - sr_peak_z

    # Lateral & M3 clearances
    cav_w = CFG["size_xy"] - 2.0 * CFG["wall_t"]
    sensor_lat_clr = min((cav_w - CFG["sensor_pcb_x"]) / 2.0, (cav_w - CFG["sensor_pcb_y"]) / 2.0)
    m3_x, m3_y = b_to_enclosure_xy(*B_SIDE_SPEC["m3_lock_b"][0])
    m3_edge_to_wall = min(m3_x, CFG["size_xy"] - m3_x, m3_y, CFG["size_xy"] - m3_y) - 1.60 - CFG["wall_t"]

    return {
        "recess_mm": recess_mm,
        "dowel_depth_mm": dowel_depth_mm,
        "slot_relief_depth_mm": slot_relief_depth_mm,
        "mag_axial_clr_mm": mag_axial_clr,
        "z_opt_mm": z_opt,
        "opt_air_gap_mm": dz_in,
        "half_cone_in_deg": half_cone_in_deg,
        "half_cone_out_deg": half_cone_out_deg,
        "min_clear_half_cone_deg": min_clear_half_cone_deg,
        "win_flare_deg": win_flare_deg,
        "max_overhang_deg": max_overhang_deg,
        "plus_x_web_mm": plus_x_web_mm,
        "sensor_lat_clr_mm": sensor_lat_clr,
        "m3_edge_to_wall_mm": m3_edge_to_wall,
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
    """Build 1U VL53L4CD ToF shell in assembled coordinates (Z_asm = 1.60 .. 15.00 mm)."""
    import manifold3d as m3d

    S = CFG["size_xy"]
    z0 = CFG["shell_z0"]            # 1.60 mm (sits on back of 1.60 mm B-side pad PCB)
    z_top = CFG["assembled_h"]      # 15.00 mm
    z_ceil = z_top - CFG["roof_t"]  # 13.00 mm
    wt = CFG["wall_t"]
    ro = CFG["outer_r"]
    ri = max(0.6, ro - wt)
    segs = CFG["cyl_segs"]

    # 1. Outer 20x20 mm rounded shell with 38.7 deg top bevel (flat on bed when printed top-down!)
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

    # Hollow interior cavity
    cavity = _rounded_box(m3d, wt, S - wt, wt, S - wt, ri, z0 - 0.5, z_ceil)
    body = outer - cavity

    # 2. Internal structural additions (all self-supporting <= 40.2 deg when printed top-down!)
    adds = []
    r_cradle = CFG["mag_cradle_od"] / 2.0  # 4.35 mm
    z_stop = CFG["mag_z_stop"]             # 4.40 mm
    for _, xb, yb in B_SIDE_SPEC["magnets_b"]:
        mx, my = b_to_enclosure_xy(xb, yb)
        z_cap = z_stop + 0.60
        cradle = _cyl(m3d, mx, my, r_cradle, z0, z_cap, segs=segs)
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

    # Full-height diagonal PCB axial backing ribs behind the two non-M3 R-X16 stop-pad corners
    for cx0, cx1, cy0, cy1 in (
        (wt - 0.2, 3.55, wt - 0.2, 3.55),
        (16.45, S - wt + 0.2, 16.45, S - wt + 0.2),
    ):
        adds.append(_box(m3d, cx0, cx1, cy0, cy1, z0, z_ceil + 0.1))

    body = body + (_union(m3d, adds) ^ outer)

    # 3. Subtractions
    cuts = []

    # 3a. Two R-X10 Phi 6.30 mm magnet bores + outer 40 deg peaked glue/relief windows
    r_mag = B_SIDE_SPEC["magnet_bore_d"] / 2.0
    for _, xb, yb in B_SIDE_SPEC["magnets_b"]:
        mx, my = b_to_enclosure_xy(xb, yb)
        cuts.append(_cyl(m3d, mx, my, r_mag, z0 - 1.0, z_stop, segs=segs))
        wy0 = (S - 1.5) if my > S / 2.0 else -0.5
        wy1 = (S + 0.5) if my > S / 2.0 else 1.5
        win_half_x = 1.80
        win_peak = win_half_x / math.tan(math.radians(40.0))
        win_pts = [
            (mx - win_half_x, z0 - 0.5),
            (mx + win_half_x, z0 - 0.5),
            (mx + win_half_x, z_stop),
            (mx, z_stop + win_peak),
            (mx - win_half_x, z_stop),
        ]
        win = (
            m3d.CrossSection([win_pts])
            .extrude(wy1 - wy0)
            .rotate([90.0, 0.0, 0.0])
            .translate([0.0, wy1, 0.0])
        )
        cuts.append(win)

    # 3b. R-X15 large dowel slot relief arch on +X wall (X_enc = 17.0, Y_enc = 10.0)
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
    sr_cut = (
        m3d.CrossSection([sr_pts])
        .extrude(2.5)
        .rotate([90.0, 0.0, 90.0])
        .translate([S - wt - 0.4, 0.0, 0.0])
    )
    cuts.append(sr_cut)

    # 3c. Recessed flared optical aperture (uniform 33.0 deg parallel-offset slope -> 0.00 g support!)
    #     Using r_out = r_in + d guarantees constant 33.0 deg overhang even at all 4 rounded corners.
    ext = 0.08
    flare_d = (CFG["win_out_x"] - CFG["win_in_x"]) / 2.0  # 1.30 mm
    slope = flare_d / CFG["roof_t"]
    in_x = CFG["win_in_x"] - 2.0 * slope * ext
    in_y = CFG["win_in_y"] - 2.0 * slope * ext
    out_x = CFG["win_out_x"] + 2.0 * slope * ext
    out_y = CFG["win_out_y"] + 2.0 * slope * ext
    wr_in = max(0.2, CFG["win_corner_r"] - slope * ext)
    wr_out = CFG["win_corner_r"] + flare_d + slope * ext
    p_in = _rounded_rect_pts(10.0 - in_x / 2.0, 10.0 + in_x / 2.0, 10.0 - in_y / 2.0, 10.0 + in_y / 2.0, wr_in)
    p_out = _rounded_rect_pts(10.0 - out_x / 2.0, 10.0 + out_x / 2.0, 10.0 - out_y / 2.0, 10.0 + out_y / 2.0, wr_out)
    opt_cut = m3d.Manifold.compose(
        [
            m3d.CrossSection([p_in]).extrude(0.02).translate([0.0, 0.0, z_ceil - ext]),
            m3d.CrossSection([p_out]).extrude(0.02).translate([0.0, 0.0, z_top + ext - 0.02]),
        ]
    ).hull()
    cuts.append(opt_cut)

    # 3d. Side pressure-equalization / thermal diamond vents on -X and +X walls (40.3 deg < 45 deg)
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
    """Orient 1U ToF shell TOP-DOWN on Z = 0.00 mm for zero-support desktop FDM printing."""
    man = build_shell_assembled_manifold()
    man = man.rotate([180.0, 0.0, 0.0])
    bb = man.bounding_box()
    man = man.translate([-bb[0], -bb[1], -bb[2]])
    return man


# ---------------------------------------------------------------------------
# 3D Boolean Interference Check (assembled shell + hardware + 25 deg FoV cone!)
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

    # 3. R-X15 behind-PCB 3.0 mm dowel pin keep-outs (Z_asm = 1.60..4.60 mm)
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

    # 4. R-X17 optional M3 locking screw keep-outs (Phi 3.2 mm, Z_asm = 1.60..12.0 mm)
    m3_cyls = []
    for xb, yb in B_SIDE_SPEC["m3_lock_b"]:
        lx, ly = b_to_enclosure_xy(xb, yb)
        m3_cyls.append(_cyl(m3d, lx, ly, 3.20 / 2.0, t_pcb, 12.0, segs=32))
    m3_keepout = _union(m3d, m3_cyls)

    # 5. VL53L4CD carrier PCB + LGA-12 package keep-out (Z_asm = 9.80..12.40 mm)
    sx, sy = CFG["sensor_pcb_x"], CFG["sensor_pcb_y"]
    z_pcb0 = CFG["sensor_pcb_z0"]
    z_pcb1 = z_pcb0 + CFG["sensor_pcb_t"]
    z_opt = z_pcb1 + CFG["tof_pkg_h"]
    px, py = CFG["tof_pkg_x"], CFG["tof_pkg_y"]
    sensor_keepout = _union(
        m3d,
        [
            _box(m3d, (S - sx) / 2.0, (S + sx) / 2.0, (S - sy) / 2.0, (S + sy) / 2.0, z_pcb0, z_pcb1),
            _box(m3d, (S - px) / 2.0, (S + px) / 2.0, (S - py) / 2.0, (S + py) / 2.0, z_pcb1, z_opt),
        ],
    )

    # 6. 25 deg half-cone (50 deg full cone!) optical exclusion frustum emanating from full 4.4 x 2.4 mm package top
    #    Extended 6.0 mm upward past Z_opt (through and well above Z_top = 15.00 mm)
    h_cone = 6.00
    exp_xy = h_cone * math.tan(math.radians(CFG["fov_margin_half_deg"]))
    fov_frustum = m3d.Manifold.compose(
        [
            _box(m3d, 10.0 - px / 2.0, 10.0 + px / 2.0, 10.0 - py / 2.0, 10.0 + py / 2.0, z_opt, z_opt + 0.02),
            _box(
                m3d,
                10.0 - px / 2.0 - exp_xy,
                10.0 + px / 2.0 + exp_xy,
                10.0 - py / 2.0 - exp_xy,
                10.0 + py / 2.0 + exp_xy,
                z_opt + h_cone - 0.02,
                z_opt + h_cone,
            ),
        ]
    ).hull()

    pairs = [
        ("shell_vs_pad_pcb", shell, pad_pcb),
        ("shell_vs_magnets", shell, mag_union),
        ("shell_vs_dowel_3mm_keepout", shell, dowel_keepout),
        ("shell_vs_m3_lock_keepout", shell, m3_keepout),
        ("shell_vs_vl53l4cd_carrier", shell, sensor_keepout),
        ("shell_vs_25deg_fov_cone", shell, fov_frustum),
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

    header = b"RWC-MOD-TOF-1U 1U VL53L4CD ToF Proximity Shell (v2.0-draft.3) - PETG 0-sup"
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
    default_out = Path(__file__).resolve().parent.parent / "stl" / "tof_prox_1u_shell.stl"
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

        with tempfile.TemporaryDirectory(prefix="rwc-tof1u-") as tmp:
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
        f"FoV clear half-cone={chk['min_clear_half_cone_deg']:.1f} deg (>=25.0), "
        f"win_flare={chk['win_flare_deg']:.1f} deg, max_overhang={chk['max_overhang_deg']:.1f} deg, "
        f"+X_web={chk['plus_x_web_mm']:.2f} mm, max_3d_inter={max_inter:.6f} mm^3"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
