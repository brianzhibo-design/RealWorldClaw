#!/usr/bin/env python3
"""RWC-TM-01: First 3D-Printable 2-Piece Enclosure for the RWC Smell & Taste Module.

Standalone, zero-hardcoded-path procedural CAD generator (`manifold3d` + `trimesh`)
producing two watertight, zero-support (`0.00 g`) desktop-FDM STLs:
  - `stl/taste_base.stl`: Dry electronics bay with RWC v2.0-draft.3 8-contact magnetic
    B-side interface mount (`R-X10`/`R-X15`/`R-X17`/`R-X19`/`R-X20`), M2.5 standoffs
    for `probe-board` and `BME688`, full-height liquid-isolation bulkheads, and M3
    heat-set insert corner bosses.
  - `stl/taste_lid.stl`: Interlocking drip-lip lid with zero-line-of-sight 40 deg
    ventilated smell intake/exhaust louvers + internal airflow baffle over the gas bay,
    and an isolated panel-mount M8 8-pin waterproof probe/swab port over the wet catch bay.

Mechanical ground truth:
  - RWC 8-contact magnetic interface (`docs/specs/rwc-module-standard-v2-draft.zh.md` §2,
    `hardware/modules/_template/README.md`):
      * 1U B-side pad PCB: 20.0 x 20.0 x 1.60 mm seated flat on outer bottom face Z = 0.00 mm
        -> B-side printed housing recessed 1.60 mm behind pad PCB front face (R-X20 >= 0.10 mm).
      * Magnets (R-X10): 2x Phi 6.0 x 4.0 mm N45 discs at B=(10.0, 3.8) [top S] and
        B=(10.0, 16.2) [bot N], passing into Phi 6.30 mm printed bores (+0.30 mm glue fit,
        v2 §2.8) for flat-plate + 0.10 mm shim jig gluing from inside the dry bay.
      * Alignment pin pockets (R-X15): Phi 3.00 mm bore at B=(17.0, 10.0) and 4.40 x 3.80 mm
        slot at B=(3.0, 10.0), opening into a 6.00 mm deep dry plenum (>= 3.0 mm required).
      * Optional M3 locking passages (R-X17): Phi 3.50 mm through-bores at B=(16.5, 3.5) and
        B=(3.5, 16.5), kept clear of internal PCB and standoffs.
  - P1 reader electronics (`hardware/taste-module/probe-board/设计说明.md`):
      * 32.0 x 28.0 x 1.60 mm PCB keep-out on 4x M2.5 standoffs (Z = 6.0 mm) + JST GH 8-pin
        pigtail over 15.5 mm bulkhead weir to panel-mount M8 8-pin probe socket (Phi 8.4 mm
        bore with 7.4 mm anti-rotation D-flat).
  - Smell channel (`hardware/taste-module/docs/smell-head_zh.md`, `docs/stages_zh.md`):
      * Isolated gas chamber housing a 12.5 x 15.0 x 1.60 mm BME688 breakout on 2x M2.5
        standoffs (Z = 6.0 mm) below 4x 40 deg slanted louvers (no direct vertical splash path).

Usage:
    /opt/homebrew/bin/python3.12 -B taste_enclosure.py [--out-dir ../stl] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import math
import struct
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Canonical mechanical parameters (mm; pure-stdlib importable by verifier)
# ---------------------------------------------------------------------------

# RWC v2.0-draft.3 8-contact magnetic interface (B-side front view: x_B right, y_B down)
B_SIDE_SPEC: dict[str, Any] = {
    "zone_size": 20.0,
    "pcb_thickness": 1.60,
    "housing_recess_min": 0.10,   # R-X20 minimum recess behind B-side pad PCB front face
    "housing_recess": 1.60,       # Pad PCB sits flat on Z=0.00 -> 1.60 mm recess (>= 0.10 mm)
    "magnet_d_nom": 6.00,         # R-X10: Phi 6 x 4 mm N45 NdFeB
    "magnet_h_nom": 4.00,
    "magnet_bore_d": 6.30,        # v2 §2.8: +0.30 mm glue-fit FDM bore
    "magnet_recess_front": 0.10,  # R-X10: recessed 0.10 +/- 0.05 mm behind pad PCB front face
    "magnets_b": (
        ("S", 10.0, 3.8),         # Top (B-side front view, +Y in enclosure)
        ("N", 10.0, 16.2),        # Bottom (B-side front view, -Y in enclosure)
    ),
    "dowel_small_b": (17.0, 10.0),      # R-X15: Phi 2.15 mm round hole on PCB (Phi 2.0 pin)
    "dowel_small_pocket_d": 3.00,       # Printed clearance bore in housing
    "dowel_slot_b": (3.0, 10.0),        # R-X15: 3.90 x 3.30 mm slot on PCB (Phi 3.0 pin)
    "dowel_slot_pocket_xy": (4.40, 3.80),
    "dowel_pocket_min_depth": 3.00,     # R-X15 minimum behind-PCB open depth
    "m3_lock_b": (
        (16.5, 3.5),              # R-X17: Phi 3.2 mm PCB through-hole
        (3.5, 16.5),
    ),
    "m3_lock_bore_d": 3.50,       # FDM M3 clearance through housing floor
}

CFG: dict[str, Any] = {
    # Outer assembled envelope (mm): X=0..68, Y=0..42, Z=0..26
    "length": 68.0,
    "width": 42.0,
    "base_h": 20.0,
    "lid_total_h": 8.5,           # Exposed lid 6.0 mm (Z=20..26) + internal baffle down to Z=17.5 mm
    "lid_cap_h": 6.0,             # Exposed above base split Z=20.0 -> total assembled height 26.0 mm
    "lid_roof_t": 3.2,            # Solid roof thickness (Z_asm=22.8..26.0; louver baffle depth)
    "lid_lip_h": 1.8,             # Internal drip-lip engagement depth (Z_asm=18.2..20.0)
    "lid_lip_t": 1.6,             # Internal drip-lip wall thickness
    "lid_lip_clr": 0.25,          # Slip-fit radial clearance between lid lip and base inner wall
    "outer_r": 4.0,               # Corner fillet radius (matches probe.py & FDM warp guidance)
    "wall_t": 2.4,                # Outer perimeter wall (>= 2.0 mm per 07-fdm-printing.md)
    "floor_t": 2.4,               # Base floor thickness (12 layers @ 0.2 mm)
    "elephant_chamfer_xy": 0.40,  # Bottom-edge elephant-foot chamfer (38.7 deg < 45 deg -> 0 support)
    "elephant_chamfer_z": 0.50,
    # B-side 20x20 mm magnetic interface center in enclosure XY (looking down from +Z)
    # Mapping from B-side front view (x_B right, y_B down, +Y up): X = if_x + (10 - x_B), Y = if_y + (10 - y_B)
    "if_center": (21.0, 21.0),
    "mag_boss_od": 9.0,           # 1.35 mm radial wall around Phi 6.30 mm bore (clears wire slot cleanly)
    "mag_boss_h": 4.0,            # Magnet protrudes 2.50 mm into base -> full 2.50 mm + 1.50 mm glue rim
    "wire_slot_xy": (6.8, 3.4),   # Central 8-wire pass-through behind 2x4 pad array (20.6 mm^2, >=1.35 mm walls)
    # Primary & secondary liquid-isolation bulkheads (full height Z=0..20.0 mm)
    "bulkhead_x": (43.0, 45.0),   # Separates dry Zone 1 (X<43) from front bays (X>45)
    "divider_y": (20.0, 22.0),    # Separates wet probe bay Zone 2B (Y<20) from smell bay Zone 2A (Y>22)
    "weir_z": 15.5,               # High cable-pass weir height (keeps condensate 15.5 mm below notch)
    "notch_w": 3.2,               # Bulkhead top U-notch width (sealed by lid gland plug)
    "notch_gas_y": 30.8,          # 4-wire I2C notch into Zone 2A (smell bay)
    "notch_wet_y": 11.2,          # 8-wire probe notch into Zone 2B (M8 probe bay)
    # Corner M3 fastening bosses (4x M3x10 DIN 7991 flat-head + M3x5 heat-set inserts)
    "corner_bosses": (
        (4.8, 4.8),
        (63.2, 4.8),
        (4.8, 37.2),
        (63.2, 37.2),
    ),
    "corner_boss_od": 6.8,
    "insert_bore_d": 4.00,        # 07-fdm-printing.md §7: M3 heat-set insert Phi 4.0 mm
    "insert_bore_depth": 6.0,     # >= 5.0 mm insert depth
    "lid_m3_bore_d": 3.25,        # 07-fdm-printing.md §7: M3 clearance bore
    "lid_csk_top_d": 6.20,        # DIN 7991 M3 flat-head countersink (head ~5.8 mm)
    "lid_csk_depth": 1.60,        # Half-angle atan(1.475/1.60) = 42.7 deg < 45 deg -> 0 support!
    # Zone 1: probe-board PCB keep-out & 4x M2.5 standoffs
    "probe_pcb_xy": (9.5, 41.5, 6.5, 35.5),   # 32.0 x 29.0 mm
    "probe_pcb_z0": 6.0,                      # Elevated 6.0 mm above floor (>= 3.0 mm R-X15 plenum!)
    "probe_pcb_t": 1.6,
    "probe_pcb_comp_h": 11.0,                 # Max component + JST GH 8-pin mated plug envelope
    "probe_standoffs": (
        (12.0, 9.0),
        (39.0, 9.0),
        (12.0, 33.0),
        (39.0, 33.0),
    ),
    # Zone 2A: BME688 smell sensor breakout keep-out & 2x M2.5 standoffs
    "gas_pcb_xy": (46.2, 58.7, 22.7, 37.7),   # 12.5 x 15.0 mm compact BME688 breakout
    "gas_pcb_z0": 6.0,
    "gas_pcb_t": 1.6,
    "gas_pcb_comp_h": 4.0,
    "gas_standoffs": (
        (52.45, 25.0),
        (52.45, 35.4),
    ),
    "m25_standoff_od": 4.8,
    "m25_pilot_d": 2.15,          # M2.5 self-tapping pilot bore (depth 4.5 mm)
    "m25_pilot_depth": 4.5,
    # Zone 2A lid: 4x slanted 38-deg splash-blocking smell louvers (3 intake + 1 exhaust)
    "louver_slot_w": 2.00,        # >= 2.0 mm per 07-fdm-printing.md §3
    "louver_slot_len": 8.6,       # Along Y (Y = 24.7..33.3 mm, clear of corner boss Y_min=33.8 mm)
    "louver_y_center": 29.0,
    "louver_tilt_deg": 38.0,      # 38 deg from vertical (52 deg from horizontal -> <45 deg -> 0 support)
    "louver_intake_xs": (46.2, 49.6, 53.0),   # 3x slanted +X downward (blocks vertical drops)
    "louver_exhaust_x": 60.0,                 # 1x slanted +X downward on far side of airflow baffle
    "gas_baffle_x": 58.0,                     # Internal downward airflow diverter rib between intake/exhaust
    "gas_baffle_z_bot": 17.5,                 # 5.9 mm above BME688 top envelope (Z=11.6 mm)
    # Zone 2B lid: Isolated M8 8-pin panel-mount waterproof probe/swab port
    "m8_center": (54.0, 11.2),
    "m8_bore_d": 8.40,            # M8 thread + 0.4 mm FDM clearance
    "m8_dflat_w": 7.40,           # Standard M8 anti-rotation D-flat (+0.3 mm FDM clearance)
    "m8_boss_od": 14.6,           # Internal flat seat for M8 bulkhead locknut
    "m8_boss_h": 5.2,             # Total bulkhead engagement thickness (Z_asm = 20.8..26.0 mm)
    "m8_nut_keepout_d": 13.0,     # Nominal M8 panel locknut envelope
    "m8_body_z_bot": 10.0,        # Rear solder-cup / wire bend keep-out inside Zone 2B
    "cyl_segs": 64,
    "label_depth": 0.40,
}

# Compact deterministic vector stroke font (zero font file dependency)
_STROKES: dict[str, tuple[tuple[tuple[float, float], ...], ...]] = {
    "0": (((0.1, 0.0), (0.9, 0.0), (0.9, 1.0), (0.1, 1.0), (0.1, 0.0)),),
    "1": (((0.5, 0.0), (0.5, 1.0)), ((0.2, 0.8), (0.5, 1.0))),
    "R": (
        ((0.1, 0.0), (0.1, 1.0), (0.85, 1.0), (0.85, 0.52), (0.1, 0.52)),
        ((0.45, 0.52), (0.9, 0.0)),
    ),
    "W": (((0.05, 1.0), (0.25, 0.0), (0.5, 0.55), (0.75, 0.0), (0.95, 1.0)),),
    "C": (((0.9, 1.0), (0.1, 1.0), (0.1, 0.0), (0.9, 0.0)),),
    "T": (((0.05, 1.0), (0.95, 1.0)), ((0.5, 1.0), (0.5, 0.0))),
    "M": (((0.1, 0.0), (0.1, 1.0), (0.5, 0.45), (0.9, 1.0), (0.9, 0.0)),),
    "S": (((0.9, 1.0), (0.1, 1.0), (0.1, 0.52), (0.9, 0.52), (0.9, 0.0), (0.1, 0.0)),),
    "N": (((0.1, 0.0), (0.1, 1.0), (0.9, 0.0), (0.9, 1.0)),),
    "U": (((0.1, 1.0), (0.1, 0.0), (0.9, 0.0), (0.9, 1.0)),),
    "P": (((0.1, 0.0), (0.1, 1.0), (0.9, 1.0), (0.9, 0.52), (0.1, 0.52)),),
    "-": (((0.15, 0.5), (0.85, 0.5)),),
}


def b_to_enclosure_xy(x_b: float, y_b: float) -> tuple[float, float]:
    """Map B-side front-view coords (x_B right, y_B down) to top-down enclosure XY."""
    ix, iy = CFG["if_center"]
    return (ix + (10.0 - x_b), iy + (10.0 - y_b))


def compute_engineering_checks() -> dict[str, float]:
    """Pure-stdlib geometric clearance, recess, and splash-baffle metrics."""
    # 1. R-X20 recess behind B-side pad PCB front face
    recess_mm = float(B_SIDE_SPEC["housing_recess"])

    # 2. R-X15 behind-PCB dowel pocket depth (= probe-board standoff height)
    dowel_depth_mm = float(CFG["probe_pcb_z0"])

    # 3. Minimum solid wall inside 20x20 mm B-side zone
    ix, iy = CFG["if_center"]
    w_x, w_y = CFG["wire_slot_xy"]
    mag_r = B_SIDE_SPEC["magnet_bore_d"] / 2.0
    m3_r = B_SIDE_SPEC["m3_lock_bore_d"] / 2.0
    ds_r = B_SIDE_SPEC["dowel_small_pocket_d"] / 2.0
    dl_rx, dl_ry = B_SIDE_SPEC["dowel_slot_pocket_xy"][0] / 2.0, B_SIDE_SPEC["dowel_slot_pocket_xy"][1] / 2.0

    mag_s_xy = b_to_enclosure_xy(*B_SIDE_SPEC["magnets_b"][0][1:])
    m3_1_xy = b_to_enclosure_xy(*B_SIDE_SPEC["m3_lock_b"][0])
    ds_xy = b_to_enclosure_xy(*B_SIDE_SPEC["dowel_small_b"])
    dl_xy = b_to_enclosure_xy(*B_SIDE_SPEC["dowel_slot_b"])

    wall_mag_to_wire = (mag_s_xy[1] - mag_r) - (iy + w_y / 2.0)
    wall_ds_to_wire = (ix - w_x / 2.0) - (ds_xy[0] + ds_r)
    wall_dl_to_wire = (dl_xy[0] - dl_rx) - (ix + w_x / 2.0)
    wall_mag_to_m3 = math.hypot(mag_s_xy[0] - m3_1_xy[0], mag_s_xy[1] - m3_1_xy[1]) - mag_r - m3_r
    wall_ds_to_m3 = math.hypot(ds_xy[0] - m3_1_xy[0], ds_xy[1] - m3_1_xy[1]) - ds_r - m3_r
    wall_dl_to_m3 = math.hypot(dl_xy[0] - (ix + 6.5), dl_xy[1] - (iy - 6.5)) - dl_ry - m3_r
    min_bside_wall = min(
        wall_mag_to_wire,
        wall_ds_to_wire,
        wall_dl_to_wire,
        wall_mag_to_m3,
        wall_ds_to_m3,
        wall_dl_to_m3,
    )

    # 4. Louver splash-blocking overlap (horizontal shift across roof thickness minus slot width)
    tilt_rad = math.radians(CFG["louver_tilt_deg"])
    louver_horiz_shift = CFG["lid_roof_t"] * math.tan(tilt_rad)
    louver_splash_overlap = louver_horiz_shift - CFG["louver_slot_w"]

    # 5. Assembled PCB headroom & under-board clearances
    probe_top = CFG["probe_pcb_z0"] + CFG["probe_pcb_t"] + CFG["probe_pcb_comp_h"]
    lid_ceiling = CFG["base_h"] + CFG["lid_cap_h"] - CFG["lid_roof_t"]
    probe_headroom = lid_ceiling - probe_top
    under_probe_mag_clr = CFG["probe_pcb_z0"] - CFG["mag_boss_h"]

    # 6. M8 locknut radial clearance to nearest walls and corner boss
    mx, my = CFG["m8_center"]
    m8_nut_r = CFG["m8_nut_keepout_d"] / 2.0
    m8_clr_bulkhead = (mx - CFG["bulkhead_x"][1]) - m8_nut_r
    m8_clr_divider = (CFG["divider_y"][0] - my) - m8_nut_r
    m8_clr_corner = (
        math.hypot(mx - CFG["corner_bosses"][1][0], my - CFG["corner_bosses"][1][1])
        - m8_nut_r
        - CFG["corner_boss_od"] / 2.0
    )

    # 7. Wet catch sump volume below bulkhead weir (Zone 2B, mL)
    sump_x = (CFG["length"] - CFG["wall_t"]) - CFG["bulkhead_x"][1]
    sump_y = CFG["divider_y"][0] - CFG["wall_t"]
    sump_h = CFG["weir_z"] - CFG["floor_t"]
    sump_vol_ml = (sump_x * sump_y * sump_h) / 1000.0

    # 8. Counter-sunk M3 screw overhang angle (from vertical; must be < 45 deg for 0 support)
    csk_angle_deg = math.degrees(
        math.atan2((CFG["lid_csk_top_d"] - CFG["lid_m3_bore_d"]) / 2.0, CFG["lid_csk_depth"])
    )
    elephant_angle_deg = math.degrees(
        math.atan2(CFG["elephant_chamfer_xy"], CFG["elephant_chamfer_z"])
    )

    return {
        "recess_mm": recess_mm,
        "dowel_depth_mm": dowel_depth_mm,
        "min_bside_wall_mm": min_bside_wall,
        "louver_horiz_shift_mm": louver_horiz_shift,
        "louver_splash_overlap_mm": louver_splash_overlap,
        "louver_tilt_deg": float(CFG["louver_tilt_deg"]),
        "csk_angle_deg": csk_angle_deg,
        "elephant_angle_deg": elephant_angle_deg,
        "probe_headroom_mm": probe_headroom,
        "under_probe_mag_clr_mm": under_probe_mag_clr,
        "m8_min_clr_mm": min(m8_clr_bulkhead, m8_clr_divider, m8_clr_corner),
        "sump_vol_ml": sump_vol_ml,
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
    """Counter-clockwise 2D polygon for a rounded rectangle."""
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


def _chamfered_bottom_shell(
    m3d, x0: float, x1: float, y0: float, y1: float, r: float, z0: float, z1: float, c_xy: float, c_z: float
):
    """Rounded box with a 38.7 deg bottom-edge elephant-foot chamfer (zero overhang)."""
    # Build chamfered lower prism using lofted hull of bottom inset & main footprint
    p_bot = _rounded_rect_pts(x0 + c_xy, x1 - c_xy, y0 + c_xy, y1 - c_xy, max(0.2, r - c_xy))
    p_top = _rounded_rect_pts(x0, x1, y0, y1, r)
    lower = m3d.Manifold.compose(
        [
            m3d.CrossSection([p_bot]).extrude(0.02).translate([0.0, 0.0, z0]),
            m3d.CrossSection([p_top]).extrude(0.02).translate([0.0, 0.0, z0 + c_z - 0.02]),
        ]
    ).hull()
    upper = _rounded_box(m3d, x0, x1, y0, y1, r, z0 + c_z - 0.01, z1)
    return lower + upper


def _slot_z(m3d, cx: float, cy: float, lx: float, ly: float, z0: float, z1: float):
    """Stadium/obround slot along X (or Y) extruded along Z."""
    r = min(lx, ly) / 2.0
    return _rounded_box(m3d, cx - lx / 2.0, cx + lx / 2.0, cy - ly / 2.0, cy + ly / 2.0, r, z0, z1)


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
            m3d.CrossSection([quad]).extrude(z1 - z0).translate([0.0, 0.0, z0]),
            _cyl(m3d, x0, y0, width / 2.0, z0, z1, segs=24),
            _cyl(m3d, x1, y1, width / 2.0, z0, z1, segs=24),
        ],
    )


def _text_deboss(
    m3d,
    text: str,
    cx: float,
    cy: float,
    z_top: float,
    depth: float,
    char_w: float = 2.0,
    char_h: float = 3.2,
    stroke: float = 0.55,
    gap: float = 0.70,
    rot_deg: float = 0.0,
):
    tot_w = len(text) * char_w + max(0, len(text) - 1) * gap
    x_start = -tot_w / 2.0
    parts = []
    for idx, ch in enumerate(text):
        if ch == " ":
            continue
        ox = x_start + idx * (char_w + gap)
        oy = -char_h / 2.0
        for poly in _STROKES[ch]:
            for i in range(len(poly) - 1):
                p0 = (ox + poly[i][0] * char_w, oy + poly[i][1] * char_h)
                p1 = (ox + poly[i + 1][0] * char_w, oy + poly[i + 1][1] * char_h)
                parts.append(_strut_2d(m3d, p0, p1, stroke, z_top - depth, z_top + 0.4))
    solid = _union(m3d, parts)
    if abs(rot_deg) > 1e-6:
        solid = solid.rotate([0.0, 0.0, rot_deg])
    return solid.translate([cx, cy, 0.0])


# ---------------------------------------------------------------------------
# Part 1: taste_base (printed upright: Z = 0..20.0 mm, ZERO supports)
# ---------------------------------------------------------------------------

def build_base_manifold():
    import manifold3d as m3d

    L = CFG["length"]
    W = CFG["width"]
    H = CFG["base_h"]
    wt = CFG["wall_t"]
    ft = CFG["floor_t"]
    ro = CFG["outer_r"]
    ri = max(1.0, ro - wt)
    segs = CFG["cyl_segs"]

    # 1. Outer rounded shell with bottom elephant-foot chamfer
    outer = _chamfered_bottom_shell(
        m3d,
        0.0,
        L,
        0.0,
        W,
        ro,
        0.0,
        H,
        CFG["elephant_chamfer_xy"],
        CFG["elephant_chamfer_z"],
    )
    # Hollow interior above floor
    cavity = _rounded_box(m3d, wt, L - wt, wt, W - wt, ri, ft, H + 1.0)
    body = outer - cavity

    # 2. Internal structural additions (all built strictly upward from floor -> 0 overhang!)
    adds = []
    bx0, bx1 = CFG["bulkhead_x"]
    dy0, dy1 = CFG["divider_y"]

    # Primary liquid-isolation bulkhead (full height Z=0..20.0 mm)
    adds.append(_box(m3d, bx0, bx1, wt - 0.5, W - wt + 0.5, 0.0, H))
    # Secondary longitudinal divider between smell chamber (Zone 2A) and wet probe bay (Zone 2B)
    adds.append(_box(m3d, bx1 - 0.5, L - wt + 0.5, dy0, dy1, 0.0, H))

    # 4x corner M3 heat-set insert bosses (Z=0..20.0 mm, blended into outer perimeter)
    cb_r = CFG["corner_boss_od"] / 2.0
    for cx, cy in CFG["corner_bosses"]:
        adds.append(_cyl(m3d, cx, cy, cb_r, 0.0, H, segs=segs))
        # Short web tying corner boss cleanly to nearest walls
        sx = 0.0 if cx < L / 2.0 else L
        sy = 0.0 if cy < W / 2.0 else W
        adds.append(_box(m3d, min(cx, sx + (wt if sx == 0 else -wt)), max(cx, sx + (wt if sx == 0 else -wt)), cy - cb_r * 0.7, cy + cb_r * 0.7, 0.0, H))
        adds.append(_box(m3d, cx - cb_r * 0.7, cx + cb_r * 0.7, min(cy, sy + (wt if sy == 0 else -wt)), max(cy, sy + (wt if sy == 0 else -wt)), 0.0, H))

    # 2x B-side magnet cradle bosses (Z=0..4.0 mm, Phi 9.8 mm OD around Phi 6.30 mm bore)
    for _, xb, yb in B_SIDE_SPEC["magnets_b"]:
        mx, my = b_to_enclosure_xy(xb, yb)
        adds.append(_cyl(m3d, mx, my, CFG["mag_boss_od"] / 2.0, 0.0, CFG["mag_boss_h"], segs=segs))

    # 4x probe-board M2.5 standoffs (Z=0..6.0 mm) + 2x BME688 M2.5 standoffs (Z=0..6.0 mm)
    st_r = CFG["m25_standoff_od"] / 2.0
    for sx, sy in CFG["probe_standoffs"]:
        adds.append(_cyl(m3d, sx, sy, st_r, 0.0, CFG["probe_pcb_z0"], segs=segs))
    for sx, sy in CFG["gas_standoffs"]:
        adds.append(_cyl(m3d, sx, sy, st_r, 0.0, CFG["gas_pcb_z0"], segs=segs))

    # Clip boss webs strictly inside outer rounded envelope
    body = body + (_union(m3d, adds) ^ outer)

    # 3. Subtractions (through-bores & top-open bores/notches -> ZERO overhang!)
    cuts = []
    # 2x Phi 6.30 mm magnet through-bores (R-X10, +0.30 mm glue fit per v2 §2.8)
    for _, xb, yb in B_SIDE_SPEC["magnets_b"]:
        mx, my = b_to_enclosure_xy(xb, yb)
        cuts.append(_cyl(m3d, mx, my, B_SIDE_SPEC["magnet_bore_d"] / 2.0, -1.0, CFG["mag_boss_h"] + 1.0, segs=segs))

    # 2x R-X15 alignment dowel pin clearance through-pockets (open into 6.0 mm deep dry plenum)
    cut_top = max(ft, CFG["mag_boss_h"]) + 1.0
    ds_x, ds_y = b_to_enclosure_xy(*B_SIDE_SPEC["dowel_small_b"])
    cuts.append(_cyl(m3d, ds_x, ds_y, B_SIDE_SPEC["dowel_small_pocket_d"] / 2.0, -1.0, cut_top, segs=segs))
    dl_x, dl_y = b_to_enclosure_xy(*B_SIDE_SPEC["dowel_slot_b"])
    sl_x, sl_y = B_SIDE_SPEC["dowel_slot_pocket_xy"]
    cuts.append(_slot_z(m3d, dl_x, dl_y, sl_x, sl_y, -1.0, cut_top))

    # 2x R-X17 optional M3 locking clearance through-bores
    for xb, yb in B_SIDE_SPEC["m3_lock_b"]:
        lx, ly = b_to_enclosure_xy(xb, yb)
        cuts.append(_cyl(m3d, lx, ly, B_SIDE_SPEC["m3_lock_bore_d"] / 2.0, -1.0, cut_top, segs=segs))

    # Central 8-wire pass-through window behind the 2x4 contact array
    ix, iy = CFG["if_center"]
    wx, wy = CFG["wire_slot_xy"]
    cuts.append(_slot_z(m3d, ix, iy, wx, wy, -1.0, cut_top))

    # 4x M3 heat-set insert top-open bores + 0.5 mm lead-in chamfers
    ins_r = CFG["insert_bore_d"] / 2.0
    ins_d = CFG["insert_bore_depth"]
    for cx, cy in CFG["corner_bosses"]:
        cuts.append(_cyl(m3d, cx, cy, ins_r, H - ins_d, H + 1.0, segs=segs))
        ch = m3d.Manifold.cylinder(0.6, ins_r, ins_r + 0.6, circular_segments=segs).translate(
            [cx, cy, H - 0.5]
        )
        cuts.append(ch)

    # 6x M2.5 self-tapping top-open pilot bores in PCB standoffs
    p_r = CFG["m25_pilot_d"] / 2.0
    p_d = CFG["m25_pilot_depth"]
    for sx, sy in (*CFG["probe_standoffs"], *CFG["gas_standoffs"]):
        cuts.append(_cyl(m3d, sx, sy, p_r, CFG["probe_pcb_z0"] - p_d, CFG["probe_pcb_z0"] + 1.0, segs=32))

    # 2x High-weir cable routing U-notches at top of primary bulkhead (Z = 15.5..20.0 mm)
    nw = CFG["notch_w"]
    for ny in (CFG["notch_gas_y"], CFG["notch_wet_y"]):
        cuts.append(_box(m3d, bx0 - 0.5, bx1 + 0.5, ny - nw / 2.0, ny + nw / 2.0, CFG["weir_z"], H + 1.0))

    # Interior floor debossed magnet polarity & part ID markers (Z = floor top -> 0 overhang!)
    ld = CFG["label_depth"]
    cuts.append(_text_deboss(m3d, "S", 21.0, 34.8, ft, ld, char_w=2.4, char_h=3.4, stroke=0.55))
    cuts.append(_text_deboss(m3d, "N", 21.0, 7.2, ft, ld, char_w=2.4, char_h=3.4, stroke=0.55))
    cuts.append(_text_deboss(m3d, "RWC-TM-01", 33.8, 21.0, ft, ld, char_w=1.8, char_h=2.8, stroke=0.50, gap=0.55, rot_deg=90.0))

    body = body - _union(m3d, cuts)
    return body


# ---------------------------------------------------------------------------
# Part 2: taste_lid (built in assembled coords Z = 18.2..26.0, exported flipped
#         TOP-DOWN on Z_print = 0.00..7.80 mm -> ZERO supports!)
# ---------------------------------------------------------------------------

def build_lid_assembled_manifold():
    """Build taste_lid in assembled coordinates (Z = 18.2..26.0 mm)."""
    import manifold3d as m3d

    L = CFG["length"]
    W = CFG["width"]
    z_split = CFG["base_h"]             # 20.0 mm
    z_top = z_split + CFG["lid_cap_h"]  # 26.0 mm
    z_ceil = z_top - CFG["lid_roof_t"]  # 22.8 mm
    z_lip = z_split - CFG["lid_lip_h"]  # 18.2 mm
    wt = CFG["wall_t"]
    ro = CFG["outer_r"]
    clr = CFG["lid_lip_clr"]
    lt = CFG["lid_lip_t"]
    segs = CFG["cyl_segs"]

    # 1. Outer cap + perimeter skirt (Z = 20.0..26.0 mm) with subtle top-edge chamfer (0.4x0.5 mm)
    #    Note: when flipped top-down for printing, the top chamfer sits at Z_print=0 -> 38.7 deg -> 0 support!
    p_outer = _rounded_rect_pts(0.0, L, 0.0, W, ro)
    c_xy, c_z = CFG["elephant_chamfer_xy"], CFG["elephant_chamfer_z"]
    p_top_in = _rounded_rect_pts(c_xy, L - c_xy, c_xy, W - c_xy, max(0.2, ro - c_xy))
    top_bevel = m3d.Manifold.compose(
        [
            m3d.CrossSection([p_outer]).extrude(0.02).translate([0.0, 0.0, z_top - c_z]),
            m3d.CrossSection([p_top_in]).extrude(0.02).translate([0.0, 0.0, z_top - 0.02]),
        ]
    ).hull()
    cap_main = _rounded_box(m3d, 0.0, L, 0.0, W, ro, z_split, z_top - c_z + 0.01) + top_bevel

    # Hollow underside of skirt (Z = 20.0..22.8 mm) matching base inner perimeter
    ri = max(1.0, ro - wt)
    skirt_cav = _rounded_box(m3d, wt, L - wt, wt, W - wt, ri, z_split - 0.5, z_ceil)
    body = cap_main - skirt_cav

    # 2. Downward internal features (all build UPWARD when flipped top-down for printing -> 0 overhang!)
    adds = []
    # Continuous interlocking drip-lip inset `clr` inside base inner wall (Z = 18.2..22.8 mm)
    lip_out_x0, lip_out_x1 = wt + clr, L - wt - clr
    lip_out_y0, lip_out_y1 = wt + clr, W - wt - clr
    lip_r_out = max(0.8, ri - clr)
    lip_r_in = max(0.4, lip_r_out - lt)
    lip_ring = _rounded_box(m3d, lip_out_x0, lip_out_x1, lip_out_y0, lip_out_y1, lip_r_out, z_lip, z_ceil + 0.2) - _rounded_box(
        m3d,
        lip_out_x0 + lt,
        lip_out_x1 - lt,
        lip_out_y0 + lt,
        lip_out_y1 - lt,
        lip_r_in,
        z_lip - 0.5,
        z_ceil + 0.5,
    )

    # Trim lip cleanly away from the 4 corner M3 bosses & bulkhead walls (with +0.35 mm slip clearance)
    trim_cuts = []
    cb_clr_r = CFG["corner_boss_od"] / 2.0 + 0.35
    for cx, cy in CFG["corner_bosses"]:
        trim_cuts.append(_cyl(m3d, cx, cy, cb_clr_r, z_lip - 1.0, z_split + 0.05, segs=segs))
    bx0, bx1 = CFG["bulkhead_x"]
    dy0, dy1 = CFG["divider_y"]
    trim_cuts.append(_box(m3d, bx0 - 0.35, bx1 + 0.35, 0.0, W, z_lip - 1.0, z_split + 0.05))
    trim_cuts.append(_box(m3d, bx1 - 0.5, L, dy0 - 0.35, dy1 + 0.35, z_lip - 1.0, z_split + 0.05))
    adds.append(lip_ring - _union(m3d, trim_cuts))

    # 4x solid corner M3 boss pads under lid roof (Z = 20.0..22.8 mm) resting flush on base corner bosses
    for cx, cy in CFG["corner_bosses"]:
        adds.append(_cyl(m3d, cx, cy, CFG["corner_boss_od"] / 2.0, z_split, z_ceil + 0.2, segs=segs))

    # Bulkhead top-seat sealing rails (Z = 20.0..22.8 mm) matching base bulkheads cleanly
    adds.append(_box(m3d, bx0, bx1, wt, W - wt, z_split, z_ceil + 0.2))
    adds.append(_box(m3d, bx1 - 0.5, L - wt, dy0, dy1, z_split, z_ceil + 0.2))

    # 2x Bulkhead wire-gland pinch tongues descending into top of base U-notches (Z = 18.2..20.2 mm)
    # Leaves clean 2.7 mm vertical wire pass-through window (Z = 15.5..18.2 mm) above the 15.5 mm weir!
    nw_plug = CFG["notch_w"] - 0.40  # 0.20 mm per-side slip clearance
    for ny in (CFG["notch_gas_y"], CFG["notch_wet_y"]):
        adds.append(_box(m3d, bx0 + 0.15, bx1 - 0.15, ny - nw_plug / 2.0, ny + nw_plug / 2.0, z_lip, z_split + 0.2))

    # Zone 2A internal downward airflow-diverter baffle rib (forces intake air down past BME688)
    bx_baf = CFG["gas_baffle_x"]
    adds.append(
        _box(
            m3d,
            bx_baf - 0.8,
            bx_baf + 0.8,
            dy1 + 0.4,
            W - wt - clr - lt - 0.3,
            CFG["gas_baffle_z_bot"],
            z_ceil + 0.2,
        )
    )

    # Zone 2B internal reinforced boss for panel-mount M8 8-pin probe socket locknut (Z = 20.8..22.8 mm)
    mx, my = CFG["m8_center"]
    z_m8_bot = z_top - CFG["m8_boss_h"]
    adds.append(_cyl(m3d, mx, my, CFG["m8_boss_od"] / 2.0, z_m8_bot, z_ceil + 0.2, segs=segs))

    # Clip additions strictly inside outer silhouette
    z_clip_lo = min(z_lip, CFG["gas_baffle_z_bot"]) - 1.0
    env_clip = _rounded_box(m3d, 0.0, L, 0.0, W, ro, z_clip_lo, z_top + 1.0)
    body = body + (_union(m3d, adds) ^ env_clip)

    # 3. Subtractions
    cuts = []
    # 4x M3 clearance bores + 42.7 deg DIN 7991 flush countersinks (zero overhang when printed top-down!)
    r_m3 = CFG["lid_m3_bore_d"] / 2.0
    r_csk = CFG["lid_csk_top_d"] / 2.0
    d_csk = CFG["lid_csk_depth"]
    for cx, cy in CFG["corner_bosses"]:
        cuts.append(_cyl(m3d, cx, cy, r_m3, z_split - 1.0, z_top + 1.0, segs=segs))
        # Conical countersink tapering from r_csk at z_top down to r_m3 at z_top - d_csk
        cone = m3d.Manifold.cylinder(d_csk + 0.2, r_m3, r_csk + 0.2 * (r_csk - r_m3) / d_csk, circular_segments=segs).translate(
            [cx, cy, z_top - d_csk]
        )
        cuts.append(cone)

    # Zone 2A: 4x slanted 40-deg splash-blocking smell louvers (3 intake + 1 exhaust)
    # Constructed as sheared rectangular prisms tilted by +/-40 deg from vertical across z_ceil..z_top
    lw = CFG["louver_slot_w"]
    llen = CFG["louver_slot_len"]
    ly0 = CFG["louver_y_center"] - llen / 2.0
    ly1 = CFG["louver_y_center"] + llen / 2.0
    tilt_tan = math.tan(math.radians(CFG["louver_tilt_deg"]))
    z_lo = z_ceil - 0.05
    z_hi = z_top + 0.05
    dz = z_hi - z_lo

    def _slanted_louver(x_top_center: float, direction: float):
        # direction = +1: bottom shifts +X relative to top; direction = -1: shifts -X
        dx_bot = direction * tilt_tan * dz
        # Build sheared louver via convex hull of two thin end-slabs in XZ extruded along Y
        top_slab = _box(m3d, x_top_center - lw / 2.0, x_top_center + lw / 2.0, ly0, ly1, z_hi - 0.05, z_hi)
        bot_slab = _box(
            m3d,
            x_top_center + dx_bot - lw / 2.0,
            x_top_center + dx_bot + lw / 2.0,
            ly0,
            ly1,
            z_lo,
            z_lo + 0.05,
        )
        return m3d.Manifold.compose([top_slab, bot_slab]).hull()

    for lx in CFG["louver_intake_xs"]:
        cuts.append(_slanted_louver(lx, +1.0))
    cuts.append(_slanted_louver(CFG["louver_exhaust_x"], +1.0))

    # Zone 2B: Panel-mount M8 8-pin socket bore (Phi 8.40 mm with 7.40 mm anti-rotation D-flat)
    m8_cyl = _cyl(m3d, mx, my, CFG["m8_bore_d"] / 2.0, z_m8_bot - 1.0, z_top + 1.0, segs=segs)
    m8_clip = _box(
        m3d,
        mx - CFG["m8_bore_d"],
        mx + CFG["m8_bore_d"],
        my - CFG["m8_bore_d"],
        my + CFG["m8_dflat_w"] - CFG["m8_bore_d"] / 2.0,
        z_m8_bot - 1.0,
        z_top + 1.0,
    )
    cuts.append(m8_cyl ^ m8_clip)

    # Interior ceiling debossed part ID (facing UP when printed top-down -> 0 overhang!)
    txt_up = _text_deboss(
        m3d,
        "RWC-TM-01",
        22.5,
        21.0,
        z_ceil + CFG["label_depth"],
        CFG["label_depth"] + 0.4,
        char_w=2.4,
        char_h=3.8,
        stroke=0.55,
        gap=0.75,
    )
    # Mirror in Y so it reads upright when inspecting the open lid upside-down
    txt_up = txt_up.translate([-22.5, -21.0, 0.0]).mirror([0.0, 1.0, 0.0]).translate([22.5, 21.0, 0.0])
    cuts.append(txt_up)

    body = body - _union(m3d, cuts)
    return body


def build_lid_print_manifold():
    """Orient taste_lid TOP-DOWN on Z = 0.00 mm for zero-support desktop FDM printing."""
    man = build_lid_assembled_manifold()
    # Rotate 180 deg around X (flips Z_top=26.0 -> Z=0.0, keeps right-handed chirality!)
    man = man.rotate([180.0, 0.0, 0.0])
    bb = man.bounding_box()
    man = man.translate([-bb[0], -bb[1], -bb[2]])
    return man


# ---------------------------------------------------------------------------
# 3D Boolean Interference Check (assembled base + lid + internal keep-outs)
# ---------------------------------------------------------------------------

def run_3d_interference_check() -> dict[str, float]:
    """Compute exact manifold3d boolean intersection volumes (mm^3) in assembled state."""
    import manifold3d as m3d

    base = build_base_manifold()
    lid = build_lid_assembled_manifold()

    # Virtual hardware keep-out solids in exact assembled coordinates
    ix, iy = CFG["if_center"]
    z_p = B_SIDE_SPEC["pcb_thickness"]
    # 1. B-side 20x20x1.6 mm pad PCB seated flat on Z = -1.60..0.00 (R-X20 recess = 1.60 mm)
    pad_pcb = _box(m3d, ix - 10.0, ix + 10.0, iy - 10.0, iy + 10.0, -z_p, 0.0)
    # 2. probe-board PCB + component keep-out (Z = 6.0..18.6 mm)
    px0, px1, py0, py1 = CFG["probe_pcb_xy"]
    probe_pcb = _box(
        m3d,
        px0,
        px1,
        py0,
        py1,
        CFG["probe_pcb_z0"],
        CFG["probe_pcb_z0"] + CFG["probe_pcb_t"] + CFG["probe_pcb_comp_h"],
    )
    # 3. BME688 gas sensor breakout keep-out (Z = 6.0..11.6 mm)
    gx0, gx1, gy0, gy1 = CFG["gas_pcb_xy"]
    gas_pcb = _box(
        m3d,
        gx0,
        gx1,
        gy0,
        gy1,
        CFG["gas_pcb_z0"],
        CFG["gas_pcb_z0"] + CFG["gas_pcb_t"] + CFG["gas_pcb_comp_h"],
    )
    # 4. M8 8-pin panel socket rear body + locknut keep-out (Z = 10.0..20.8 mm)
    mx, my = CFG["m8_center"]
    z_top = CFG["base_h"] + CFG["lid_cap_h"]
    m8_keepout = _cyl(
        m3d,
        mx,
        my,
        CFG["m8_nut_keepout_d"] / 2.0,
        CFG["m8_body_z_bot"],
        z_top - CFG["m8_boss_h"],
        segs=48,
    )

    pairs = [
        ("base_vs_lid", base, lid),
        ("base_vs_pad_pcb", base, pad_pcb),
        ("lid_vs_pad_pcb", lid, pad_pcb),
        ("base_vs_probe_pcb", base, probe_pcb),
        ("lid_vs_probe_pcb", lid, probe_pcb),
        ("base_vs_gas_pcb", base, gas_pcb),
        ("lid_vs_gas_pcb", lid, gas_pcb),
        ("base_vs_m8_socket", base, m8_keepout),
        ("lid_vs_m8_socket", lid, m8_keepout),
    ]
    out: dict[str, float] = {}
    for name, a, b in pairs:
        inter = a ^ b
        out[name] = float(inter.volume())
    return out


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
        help="Verify existing STLs match deterministic generation and 0.000 mm^3 3D interference",
    )
    args = parser.parse_args(argv)

    parts = [
        (
            "taste_base.stl",
            build_base_manifold(),
            "RWC-TM-01 Taste/Smell Module Base - v2 8-contact B-side - PETG 0-support",
        ),
        (
            "taste_lid.stl",
            build_lid_print_manifold(),
            "RWC-TM-01 Taste/Smell Module Lid - Louver + M8 Port - PETG 0-support",
        ),
    ]

    inter = run_3d_interference_check()
    max_inter = max(inter.values())
    assert max_inter < 1e-4, f"3D interference detected: {inter}"

    if args.check:
        import tempfile

        for fname, man, hdr in parts:
            tm = manifold_to_trimesh(man)
            assert tm.is_watertight and tm.is_volume, f"{fname} not watertight/volume"
            assert abs(float(tm.bounds[0][2])) < 1e-4, f"{fname} min_z != 0"
            with tempfile.TemporaryDirectory(prefix="rwc-tm-") as tmp:
                expected = write_deterministic_stl(tm, Path(tmp) / fname, hdr)
            target = args.out_dir / fname
            if not target.exists() or target.read_bytes() != expected:
                print(f"MISMATCH: {target}")
                return 1
            print(f"OK deterministic match: {target.name} ({len(expected)} B)")
        print(f"OK 3D boolean interference: max={max_inter:.6f} mm^3 across {len(inter)} pairs")
        return 0

    for fname, man, hdr in parts:
        tm = manifold_to_trimesh(man)
        assert tm.is_watertight, f"{fname} not watertight"
        assert tm.is_volume, f"{fname} not valid volume"
        assert abs(float(tm.bounds[0][2])) < 1e-4, f"{fname} min_z != 0: {tm.bounds[0][2]}"
        out_path = args.out_dir / fname
        data = write_deterministic_stl(tm, out_path, hdr)
        sha = hashlib.sha256(data).hexdigest()
        dims = tm.bounds[1] - tm.bounds[0]
        print(
            f"Wrote {out_path.name} ({len(data)} B, sha256={sha[:12]}) | "
            f"bbox={dims[0]:.2f}x{dims[1]:.2f}x{dims[2]:.2f} mm | "
            f"V={tm.volume / 1000.0:.2f} cm3 | faces={len(tm.faces)} | "
            f"watertight={tm.is_watertight} | bodies={len(tm.split(only_watertight=False))}"
        )

    chk = compute_engineering_checks()
    print(
        f"Checks: R-X20 recess={chk['recess_mm']:.2f} mm, R-X15 depth={chk['dowel_depth_mm']:.2f} mm, "
        f"min_bside_wall={chk['min_bside_wall_mm']:.2f} mm, louver_overlap={chk['louver_splash_overlap_mm']:.2f} mm "
        f"(tilt={chk['louver_tilt_deg']:.1f} deg), csk={chk['csk_angle_deg']:.1f} deg, "
        f"probe_headroom={chk['probe_headroom_mm']:.2f} mm, m8_clr={chk['m8_min_clr_mm']:.2f} mm, "
        f"sump={chk['sump_vol_ml']:.2f} mL, max_3d_inter={max_inter:.6f} mm^3"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
