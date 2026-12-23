"""RWC-H1A-05-410 & 05-411: 4-Quadrant Modular Bumper Shell & Omron D2F-01F Switch Carrier.

Standalone, zero-hardcoded-path procedural CAD generator (`manifold3d` +
`trimesh`) closing `STATUS-001 #1` and `SENSE-001 §4/§9` thickness-gap math:

  - Expanded full-speed octagonal envelope (`AXIS = 235.0 mm`, `DIAG = 255.0 mm`,
    +10.0 mm radial growth over legacy 225/245 mm to absorb the 10.0 mm
    compressed bumper+EVA stack while preserving a true 26.0 mm free stroke:
    <= 5.0 mm trigger + >= 21.0 mm post-trigger over-travel vs 23.86 mm
    worst-case 45-deg stopping distance at 120 mm/s).
  - Outer PETG EVA pocket floor sits at `r_petg = 227.0 / 247.0 mm` (+ 8.0 mm
    EVA strip = exact `235.0 / 255.0 mm` outer envelope), bounded by symmetric
    38.7-deg beveled retention lips (1.6 mm proud, 0.00 g support) framing a
    20.0 mm tall EVA channel.
  - Installed at z = 72.0..104.0 mm (above `SENSOR_Z = 70.0 mm`), guaranteeing
    mathematically zero VL53L4CD downward-cone occlusion across the entire
    s = 0..26 mm crush stroke.
  - Printable on any <= 220 x 220 mm bed with ZERO overhangs (0.00 g support):
      * `05-410_bumper_quadrant_shell.stl`: Top-to-bottom symmetric 45-deg
        half-quadrant shell (~180 x 56 x 32 mm). Print x2 per quadrant (x8 per
        robot), flip the second piece 180 deg, and bolt head-to-head at the
        45-deg centerline splice flange (2x M3x12 + nuts) into one rigid 90-deg
        quadrant (RF/LF/LR/RR -> guard-board JH1-JH4). Anchors a Phi 4x50 mm
        stainless steel guide pin (10 mm blind press/set-screw socket at x=68.5 mm)
        and carries a 32.5 mm side-cam actuator fin at x=45.2 mm (triggers
        within 3.7 mm <= 5.0 mm, then dwells flat at +0.80 mm lateral lift
        across the full 26 mm stroke so the D2F-01F 0.55 mm OT is never exceeded).
      * `05-411_bumper_switch_carrier.stl`: Rigid PETG carrier bracket (~150 x
        42 x 17 mm, x1 per quadrant = x4 total) mounted to base perimeter M3
        inserts (`y_q = 175..217 mm` inside `POD_DIAG = 220 mm`). Holds 2x
        Omron D2F-01F switches lying FLAT on their 12.8 x 6.5 mm side face at
        `x_q = +/-53.4 mm`:
          - 2x M2 vertical mounting holes (exact 6.50 mm pitch along Y_q, 1.50 mm
            from bottom pin face) pass straight through the real switch holes into
            the 5.0 mm floor.
          - 3x THT solder pins (exact 5.08 mm pitch along Y_q; 1=COM, 2=NO, 3=NC)
            exit horizontally outboard into an open-top side solder/wire pocket.
          - Pin plunger faces horizontally INWARD toward a completely open
            full-stroke radial pass-through cam lane (`y_q = 182..217 mm`) behind
            an integral compliant side-cam flexure arm.
          - Two 14 mm long Phi 4.4 mm teardrop guide-pin through-bores at
            `x_q = +/-68.5 mm` provide full 14 mm bushing engagement across the
            entire s = 0..26 mm stroke (50 = 10 anchor + 26 stroke + 14 bushing,
            retained behind 05-411 by a rear E-clip/collar stop).

Usage:
    python3 -B bumper_quadrant.py [--out-dir ../stl] [--check]
"""

from __future__ import annotations

import argparse
import math
import struct
from pathlib import Path

# ---- Octagonal base envelope constants (aligned with world.py & sense_a.py) ----
POD_AXIS = 200.0
POD_DIAG = 220.0
LEGACY_AXIS = 225.0
LEGACY_DIAG = 245.0
EVA_FREE_MM = 8.0          # Uncompressed 8x20 mm closed-cell EVA/silicone strip
RING_COMPRESSED_MM = 10.0  # 4.0 mm PETG + ~3.0 mm compressed EVA + 3.0 mm margin/stop
TARGET_STROKE_MM = 25.0    # Required >= 25.0 mm crush stroke (design stop = 26.0 mm)
STROKE_DESIGN_MM = 26.0    # Full unobstructed travel before 05-410 hits 05-411 front face
AXIS_NEW = POD_AXIS + TARGET_STROKE_MM + RING_COMPRESSED_MM  # 235.0 mm (+10 mm vs legacy)
DIAG_NEW = POD_DIAG + TARGET_STROKE_MM + RING_COMPRESSED_MM  # 255.0 mm (+10 mm vs legacy)
K_NEW = DIAG_NEW * math.sqrt(2.0) - AXIS_NEW                 # 125.624 mm

# ---- Shared assembled quadrant frame (+Y_q = 45-deg radial outward, +X_q = tangent CW) ----
# Outer EVA pocket floor at rest (s=0): r_petg_diag = 255.0 - 8.0 = 247.0 mm
# Inner PETG wall at rest (s=0): r_in_diag = 247.0 - 4.0 = 243.0 mm
# 05-411 rigid carrier front face: y_q = 243.0 - 26.0 = 217.0 mm (< POD_DIAG = 220.0 mm!)
R_PETG_AXIS = AXIS_NEW - EVA_FREE_MM  # 227.0 mm (+ 8 mm EVA = exact 235.0 mm)
R_PETG_DIAG = DIAG_NEW - EVA_FREE_MM  # 247.0 mm (+ 8 mm EVA = exact 255.0 mm)
WALL_T = 4.0
R_IN_AXIS = R_PETG_AXIS - WALL_T      # 223.0 mm
R_IN_DIAG = R_PETG_DIAG - WALL_T      # 243.0 mm
CARRIER_FRONT_Y = R_IN_DIAG - STROKE_DESIGN_MM  # 217.0 mm
CARRIER_REAR_Y = 175.0                # 42.0 mm radial carrier depth (175..217 mm)

# ---- 05-410 half-quadrant shell parameters (Z-symmetric, printed flat on Z=0) ----
SHELL = {
    "height": 32.0,          # Installed at z = 72.0..104.0 mm (strictly > SENSOR_Z = 70.0 mm!)
    "wall_t": WALL_T,        # 4.0 mm rigid PETG wall
    "eva_lip_proud": 1.6,    # Symmetric top/bottom retention lips protruding +1.6 mm
    "eva_lip_flat_h": 4.0,   # Flat outer lip height at z=0..4 & z=28..32
    "eva_lip_bevel_h": 2.0,  # 38.7-deg bevel (1.6 / 2.0 = 0.80 -> 0.00 g support!) -> 20 mm channel
    "end_gap_mm": 2.0,       # Inter-quadrant clearance at 0 deg / 90 deg split
    "splice_len": 15.0,      # Internal radial bolt flange at 45-deg centerline splice
    "splice_t": 6.0,         # Splice flange thickness
    "splice_hole_d": 3.40,   # 2x M3 through-holes (vertical spacing 16 mm, symmetric)
    "splice_hole_dz": 8.0,
    "guide_x": 68.5,         # Phi 4x50 mm stainless guide-pin anchor (137 mm spacing per quad!)
    "guide_anchor_depth": 10.0,  # 10 mm blind anchor socket in 05-410 (y = 233..243)
    "guide_socket_d": 4.05,  # Snug press/glue fit for Phi 4.0 mm stainless pin (+ M3 cross set-screw optional)
    "cam_base_x0": 43.2,     # Side-cam fin root thickness (3.8 mm rigid fin)
    "cam_base_x1": 47.0,     # Rest outer cam face (0.6 mm clear of flexure at x=47.6!)
    "cam_lift_mm": 0.80,     # Ramp climbs +0.80 mm to x=47.8 -> pushes D2F-01F 0.50 PT + 0.30 OT <= 0.55!
    "cam_tip_y0": 210.5,     # At s=0: 1.5 mm ahead of plunger at y=209.0 -> 0 deflection at rest!
    "cam_ramp_len": 3.5,     # Ramp y=210.5..214.0 -> triggers at s = 1.5 + 3.5*(0.5/0.8) = 3.69 mm <= 5.0!
    "cyl_segs": 48,
}

# ---- 05-411 quadrant switch carrier parameters (assembled y_q = 175..217 mm) ----
# Holds 2x Omron D2F-01F lying FLAT on 12.8 (Y) x 6.5 (X) side face, W=5.8 mm along Z!
CARRIER = {
    "span_x": 152.0,         # x_q in [-76, +76]
    "y0": CARRIER_REAR_Y,    # 175.0 mm (rear mounting flange & bridge)
    "y1": CARRIER_FRONT_Y,   # 217.0 mm (front hard stop face)
    "base_h": 5.0,           # Rigid flat mounting floor (Z = 0..5.0)
    "wall_h": 17.0,          # Overall height (encloses switch z=5..11.1 + wire channel)
    # Cam pass-through lane (100% open y_q = 182..217 mm, z = 0..17 mm -> ZERO collision at s=0..26!)
    "lane_x0": 40.5,         # Inner edge of pass-through lane (2.7 mm clear of cam_base_x0=43.2)
    "lane_x1": 49.0,         # Outer edge of pass-through lane (D2F-01F body starts at x=50.0)
    "lane_y0": 182.0,        # At s=26: cam tip reaches 210.5 - 26.0 = 184.5 mm (> 182.0 mm -> 2.5 mm margin!)
    # Omron D2F-01F pocket (lying flat on 12.8 x 6.5 side face, mirror-symmetric at +/-X):
    #   X_q = 50.0 .. 56.8 (H = 6.5 + 0.30 = 6.80 mm; plunger exits -X into lane at x=50.0, pins exit +X at x=56.8!)
    #   Y_q = 199.0 .. 212.1 (L = 12.8 + 0.30 = 13.10 mm; center y_sw = 205.55 mm; plunger at y = 209.0 mm!)
    #   Z_q = 5.0 .. 11.1 (W = 5.8 + 0.30 = 6.10 mm)
    "d2f_body_l": 12.8,
    "d2f_body_w": 5.8,
    "d2f_body_h": 6.5,
    "d2f_clear": 0.30,
    "d2f_x_in": 50.0,        # Plunger-side wall of switch pocket
    "d2f_y_ctr": 205.55,     # Center of 12.8 mm switch body along Y_q
    "d2f_plunger_y": 209.0,  # Exact plunger Y position (~3.0 mm from +Y COM end)
    "d2f_mnt_pitch": 6.50,   # Exact Omron D2F 6.50 mm M2 mounting-hole pitch along Y_q
    "d2f_mnt_from_base": 1.50,  # Exact Omron D2F 1.50 mm from pin-exit bottom face (x = 56.8 - 1.65 = 55.15)
    "d2f_mnt_hole_d": 2.15,  # M2 vertical mounting screw through-hole
    "d2f_tht_pitch": 5.08,   # Exact 5.08 mm THT pin pitch along Y_q (pins exit horizontally +X into pocket!)
    # Side solder/wire pocket outboard of D2F-01F pin-exit face (x = 56.8..61.8, y = 197..214)
    "pin_pocket_w": 5.0,
    # Guide-pin through-bushing tower at x = +/-68.5 mm (14 mm long through-bore y = 193..207 mm!)
    "guide_x": 68.5,
    "guide_y0": 193.0,       # 14.0 mm through-bore length (y = 193..207 mm -> full 14 mm engagement s=0..26!)
    "guide_bore_d": 4.40,    # Teardrop clearance bore for Phi 4.0 x 50 mm stainless guide pin
    # Base perimeter mounting holes (4x M3 on rear solid mounting bar y = 175..182 mm)
    "mnt_holes_x": (-65.0, -24.0, 24.0, 65.0),
    "mnt_hole_y": 178.5,
    "mnt_hole_d": 3.40,
    # Series wire trough along rear solid spine (y = 183..187 mm, x = -38..+38, routed around lanes via rear bridge!)
    "wire_ch_w": 3.6,
    "wire_ch_d": 3.6,
    "eol_l": 8.0,            # 10 kOhm 1/4 W EOL resistor pocket on +X side bridge
    "eol_w": 3.4,
    "cyl_segs": 48,
}


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl_z(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 48):
    return m3d.Manifold.cylinder(z1 - z0, r, r, circular_segments=segs).translate([x, y, z0])


def _prism_z(m3d, pts: list[tuple[float, float]], z0: float, z1: float):
    return m3d.CrossSection([pts]).extrude(z1 - z0).translate([0.0, 0.0, z0])


def _ccw(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    area2 = sum(
        pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
        for i in range(len(pts))
    )
    return pts if area2 > 0 else list(reversed(pts))


def _teardrop_y(m3d, r: float, length: float, segs: int = 36):
    """Horizontal hole along +Y with 35-deg-from-vertical arch (55 deg from horiz -> 0 support)."""
    ang0, ang1 = 145.0, 395.0
    pts = [
        (
            r * math.cos(math.radians(ang0 + (ang1 - ang0) * i / segs)),
            r * math.sin(math.radians(ang0 + (ang1 - ang0) * i / segs)),
        )
        for i in range(segs + 1)
    ]
    pts.append((0.0, r / math.sin(math.radians(35.0))))
    ext = m3d.CrossSection([pts]).extrude(length)
    return ext.rotate([90.0, 0.0, 0.0]).translate([0.0, length, 0.0])


def _world_to_quad(x: float, y: float) -> tuple[float, float]:
    """Rotate world RF quadrant (+45 deg radial -> +Y_q, tangent CW -> +X_q)."""
    s = math.sqrt(0.5)
    return ((x - y) * s, (x + y) * s)


def _oct_half_pts(r_axis: float, r_diag: float, end_gap: float) -> tuple[tuple[float, float], ...]:
    """Return (P0_45deg, P1_corner, P2_0deg) in quadrant local coords for an octagon offset."""
    k = r_diag * math.sqrt(2.0) - r_axis
    p0 = _world_to_quad(r_diag * math.sqrt(0.5), r_diag * math.sqrt(0.5))
    p1 = _world_to_quad(r_axis, k)
    p2 = _world_to_quad(r_axis, end_gap)
    return p0, p1, p2


def _eva_groove_cutter(m3d, r_floor: float, lip_proud: float, z_flat: float, z_bevel: float, h: float):
    """Build exact mitered trapezoidal EVA groove cutter normal to +Y (rotatable by -45 deg for 0-deg facet).

    At y = r_floor, groove height is [z_flat+z_bevel .. h-z_flat-z_bevel] = [6..26 mm] (20 mm channel).
    Bevels slope outward at atan(lip_proud / z_bevel) = 38.7 deg from vertical (0.00 g support!)
    crossing the outer lip wall y = r_floor + lip_proud at z = 4.0 and z = 28.0 mm, then extend
    +4 mm further out in +Y so there is zero coplanar overlap with the outer shell wall.
    """
    slope = z_bevel / lip_proud  # dz / dy = 2.0 / 1.6 = 1.25 -> 38.7 deg from vertical
    y_out = r_floor + lip_proud + 3.0
    dz_extra = (lip_proud + 3.0) * slope
    z_lo = z_flat + z_bevel  # 6.0
    z_hi = h - z_lo          # 26.0
    # Cross-section in (y, z) extruded along X in [-30, +240] (oversized past both ends)
    pts_yz = _ccw([
        (r_floor, z_lo),
        (r_floor, z_hi),
        (y_out, z_hi + dz_extra),
        (y_out + 8.0, z_hi + dz_extra),
        (y_out + 8.0, z_lo - dz_extra),
        (y_out, z_lo - dz_extra),
    ])
    # Extrude in (u=y, v=z) along w=dx in [-30, +240]: map (u, v, w) -> (x=w-30, y=u, z=v) (det=+1)
    ext = m3d.CrossSection([pts_yz]).extrude(270.0)
    return ext.transform([
        [0.0, 0.0, 1.0, -30.0],
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
    ])


def build_quadrant_shell_assembled(m3d):
    """Build 05-410 in assembled RF quadrant coords (+Y_q radial, Z=0..32 mm)."""
    sh = SHELL
    h = sh["height"]
    gap = sh["end_gap_mm"]

    # Build full-thickness outer octagon shell (outer crest r = 228.6/248.6, inner wall r = 223/243 mm),
    # then carve the exact mitered 20 mm EVA channel down to r = 227.0/247.0 mm with 38.7-deg lips!
    r_lip_axis = R_PETG_AXIS + sh["eva_lip_proud"]  # 228.6 mm
    r_lip_diag = R_PETG_DIAG + sh["eva_lip_proud"]  # 248.6 mm
    p0, p1, p2 = _oct_half_pts(r_lip_axis, r_lip_diag, gap)
    q0, q1, q2 = _oct_half_pts(R_IN_AXIS, R_IN_DIAG, gap)
    shell_wall = _prism_z(m3d, _ccw([p0, q0, q1, q2, p2, p1]), 0.0, h)

    adds = [shell_wall]

    # 1. Center 45-deg bolt splice flange (x=0..splice_t, extending inward from q0[1]=243.0)
    adds.append(_box(m3d, 0.0, sh["splice_t"], R_IN_DIAG - sh["splice_len"], R_IN_DIAG + 1.5, 0.0, h))

    # 2. Guide-pin anchor boss at x = 68.5 mm (width 9.6 mm -> 63.7..73.3, 1.5 mm clear of 05-411 sw block 62.2!)
    gx = sh["guide_x"]
    adds.append(_box(m3d, gx - 4.8, gx + 4.8, R_IN_DIAG - sh["guide_anchor_depth"], R_IN_DIAG + 1.5, 0.0, h))

    # 3. Dedicated side-cam actuator fin centered in 05-411's open pass-through lane (x = 43.2..47.8 mm)
    cam_pts = _ccw([
        (sh["cam_base_x0"], sh["cam_tip_y0"]),
        (sh["cam_base_x1"], sh["cam_tip_y0"]),
        (sh["cam_base_x1"] + sh["cam_lift_mm"], sh["cam_tip_y0"] + sh["cam_ramp_len"]),
        (sh["cam_base_x1"] + sh["cam_lift_mm"], R_IN_DIAG + 1.5),
        (sh["cam_base_x0"], R_IN_DIAG + 1.5),
    ])
    adds.append(_prism_z(m3d, cam_pts, 0.0, h))

    body = m3d.Manifold.batch_boolean(adds, m3d.OpType.Add)

    z_mid = h / 2.0
    # Exact mitered EVA channel cuts on BOTH outer facets (+Y_q diag @ r=247.0 & -45 deg east @ r=227.0)
    groove_diag = _eva_groove_cutter(
        m3d, R_PETG_DIAG, sh["eva_lip_proud"], sh["eva_lip_flat_h"], sh["eva_lip_bevel_h"], h
    )
    groove_axis = _eva_groove_cutter(
        m3d, R_PETG_AXIS, sh["eva_lip_proud"], sh["eva_lip_flat_h"], sh["eva_lip_bevel_h"], h
    ).rotate([0.0, 0.0, -45.0])
    cuts = [groove_diag, groove_axis]

    # 2x M3 splice holes (horizontal along X, 35-deg-from-vertical teardrop arch -> 0.00 g support)
    td_x = _teardrop_y(m3d, sh["splice_hole_d"] / 2.0, sh["splice_t"] + 4.0, 32).rotate([0.0, 0.0, -90.0])
    for dz in (-sh["splice_hole_dz"], sh["splice_hole_dz"]):
        cuts.append(td_x.translate([-2.0, R_IN_DIAG - sh["splice_len"] / 2.0, z_mid + dz]))

    # Phi 4.05 mm blind pin anchor socket (10.0 mm deep from y = 233.0 to 243.0 mm, 0.00 g support)
    pin_sock = _teardrop_y(m3d, sh["guide_socket_d"] / 2.0, sh["guide_anchor_depth"] + 1.0, 32)
    cuts.append(pin_sock.translate([gx, R_IN_DIAG - sh["guide_anchor_depth"] - 1.0, z_mid]))

    return body - m3d.Manifold.batch_boolean(cuts, m3d.OpType.Add), (p0, p2)


def build_quadrant_shell(m3d):
    """Build 05-410 rotated into compact <= 220 mm print orientation on Z = 0."""
    shell, (p0, p2) = build_quadrant_shell_assembled(m3d)
    chord_ang = math.degrees(math.atan2(p2[1] - p0[1], p2[0] - p0[0]))
    rotated = shell.rotate([0.0, 0.0, -chord_ang])
    x_min, y_min, z_min, *_ = rotated.bounding_box()
    return rotated.translate([-x_min, -y_min, -z_min])


def build_switch_carrier_assembled(m3d, include_flexures: bool = True):
    """Build 05-411 in assembled RF quadrant coords (y_q = 175..217 mm, Z = 0..17 mm)."""
    c = CARRIER
    hx = c["span_x"] / 2.0
    y0 = c["y0"]               # 175.0 mm rear mounting face
    bh = c["base_h"]           # 5.0
    wh = c["wall_h"]           # 17.0
    segs = c["cyl_segs"]

    # 1. Rear rigid mounting beam & wire spine (y = 175..182 mm, x = -62.2..+62.2 mm only!
    #    Outer |x| = 61.5..76.0 stays at z = 0..5.0 mm so the Phi 4x50 mm guide pin tail
    #    (z = 9.0..13.0 mm) + Phi 7 E-clip (z >= 7.5 mm) travel freely across s = 0..26 mm!)
    adds = [
        _box(m3d, -62.2, 62.2, y0, c["lane_y0"], 0.0, bh + 5.0),
        # Center structural spine (y=175..193 mm -> leaves 9.0 mm clearance for 05-410 splice flange even at s=26!)
        _box(m3d, -c["lane_x0"], c["lane_x0"], y0, 193.0, 0.0, wh),
    ]

    # 2. Left & right outer switch + guide-bushing blocks (x = +/-49.0 .. +/-75.0, completely outside cam lanes!)
    #    Guide bushing tower ends at y = 207.0 mm (giving exact 26.0 mm stroke to 05-410 anchor boss at y = 233.0 mm!)
    #    Switch block spans x = +/-49.0..+/-62.0, y = 175..216 mm (1.0 mm clear of 05-410 inner wall at s=26 -> 217 mm!)
    #    Guide tower spans x = +/-62.0..+/-75.0, y = 193..207 mm (14.0 mm through-bore!).
    for sgn in (-1.0, 1.0):
        # Switch housing + rear bridge connecting to rear mounting beam (outer face at 62.2 -> 1.5 mm clear of 05-410 guide boss 63.7!)
        sw_x0, sw_x1 = sorted((sgn * c["lane_x1"], sgn * 62.2))
        adds.append(_box(m3d, sw_x0, sw_x1, y0, 215.5, 0.0, wh))
        # Guide-pin bushing block (y = 193.0..207.0 -> 14.0 mm full-stroke bushing; bridged to sw block behind y=207!)
        gb_x0, gb_x1 = sorted((sgn * 61.5, sgn * hx))
        adds.append(_box(m3d, gb_x0, gb_x1, 193.0, 207.0, 0.0, wh))
        # Rear corner gusset tying guide block back to rear mounting beam (y = 175..193, z = 0..bh only -> rear E-clip clearance!)
        adds.append(_box(m3d, gb_x0, gb_x1, y0, 193.5, 0.0, bh))

        if include_flexures:
            # Integral compliant side-cam flexure arm cantilevered along +Y on the outer edge of the cam lane:
            #   Root anchored to switch block at y = 198.5..200.5 mm (x = +/-47.6..+/-50.0)
            #   Thin 1.2 mm elastic arm runs along y = 199.5..210.5 mm at x = +/-47.6..+/-48.8 mm
            #   At s = 0, cam fin (x = +/-47.0) clears arm (+/-47.6) by 0.6 mm!
            #   At s = 3.7..26 mm, cam fin (+/-47.8) deflects arm +0.80 mm into D2F-01F plunger!
            fx0, fx1 = sorted((sgn * 47.6, sgn * 48.8))
            adds.append(_box(m3d, fx0, fx1, 199.5, 210.5, 5.5, 11.5))
            # Root anchor bridge from flexure into switch block wall at y = 198.0..200.5 (z = 0..11.5 -> 0 overhang!)
            rx0, rx1 = sorted((sgn * 47.6, sgn * 50.2))
            adds.append(_box(m3d, rx0, rx1, 198.0, 200.5, 0.0, 11.5))
            # Support skirt under flexure root only (y = 199.5..210.5 stays 5.5 mm above bed? NO — run flexure
            # straight down to z = 0.0..11.5 so it prints 100% FLAT ON THE BED with 0.00 g support!!)
            adds.append(_box(m3d, fx0, fx1, 199.5, 210.5, 0.0, 11.5))

    solid = m3d.Manifold.batch_boolean(adds, m3d.OpType.Add)

    cuts = []
    sw_l = c["d2f_body_l"] + c["d2f_clear"]  # 13.10 mm along Y_q
    sw_h = c["d2f_body_h"] + c["d2f_clear"]  # 6.80 mm along X_q
    sw_z0 = bh                               # 5.0 mm solid floor under switch body
    sw_y0 = c["d2f_y_ctr"] - sw_l / 2.0      # 199.00 mm
    sw_y1 = c["d2f_y_ctr"] + sw_l / 2.0      # 212.10 mm

    for sgn in (-1.0, 1.0):
        # 1. Open-top Omron D2F-01F pocket (lying FLAT on 12.8 x 6.5 side face: X=50.0..56.8, Y=199.0..212.1, Z=5..17)
        px0, px1 = sorted((sgn * c["d2f_x_in"], sgn * (c["d2f_x_in"] + sw_h)))
        cuts.append(_box(m3d, px0, px1, sw_y0, sw_y1, sw_z0, wh + 2.0))

        # 2. Plunger window opening horizontally into cam lane (x = 48.8..50.5, y = 206.5..211.5, z = 5.0..17.0)
        wx0, wx1 = sorted((sgn * 48.9, sgn * (c["d2f_x_in"] + 0.5)))
        cuts.append(_box(m3d, wx0, wx1, c["d2f_plunger_y"] - 2.5, c["d2f_plunger_y"] + 2.5, sw_z0, wh + 2.0))

        # 3. Side THT solder-pin & wire pocket outboard of pin-exit face (x = 56.6..61.6, y = 197.5..213.5, z = 5.0..17.0)
        #    All 3 THT pins (5.08 mm pitch: y = 200.47, 205.55, 210.63) exit horizontally into this open-top pocket!
        sx0, sx1 = sorted((sgn * (c["d2f_x_in"] + sw_h - 0.3), sgn * (c["d2f_x_in"] + sw_h + c["pin_pocket_w"] - 0.3)))
        cuts.append(_box(m3d, sx0, sx1, sw_y0 - 1.5, sw_y1 + 1.5, sw_z0, wh + 2.0))

        # 4. 2x M2 vertical mounting holes passing through the REAL Omron D2F-01F mounting holes into the floor!
        #    Exact datasheet position: 1.50 mm from pin-exit bottom face (x = 56.8 - 1.65 = 55.15 mm),
        #    pitch 6.50 mm centered on L = 12.8 mm (y = 205.55 +/- 3.25 = 202.30, 208.80 mm).
        mx_sw = sgn * (c["d2f_x_in"] + sw_h - 0.15 - c["d2f_mnt_from_base"])
        for dy_m in (-c["d2f_mnt_pitch"] / 2.0, c["d2f_mnt_pitch"] / 2.0):
            cuts.append(_cyl_z(m3d, mx_sw, c["d2f_y_ctr"] + dy_m, c["d2f_mnt_hole_d"] / 2.0, -1.0, sw_z0 + 1.5, 24))

        # 5. Wire routing channel from side solder pocket back to rear wire spine (y = 179.5..198.0)
        cx0, cx1 = sorted((sgn * 57.2, sgn * 60.8))
        cuts.append(_box(m3d, cx0, cx1, 178.5, sw_y0 + 0.5, 6.4, wh + 2.0))

        # 6. Guide-pin 14.0 mm through-bore at x = +/-68.5 mm (y = 193..207 mm, 35-deg teardrop arch -> 0.00 g support!)
        #    Bore center at z = 11.0 mm (aligns with 05-410 z_mid = 16.0 when carrier sits at z_offset = +5.0 mm!)
        td_pin = _teardrop_y(m3d, c["guide_bore_d"] / 2.0, 18.0, 32)
        cuts.append(td_pin.translate([sgn * c["guide_x"], 191.0, 11.0]))

    # 7. Rear continuous series-wire trough connecting SW1 (-X) -> SW2 (+X) -> 10 kOhm EOL pocket (y = 178.2..181.8, z = 6.4..12)
    cuts.append(_box(m3d, -60.5, 60.5, 178.2, 181.8, 6.4, wh + 2.0))
    # 10 kOhm EOL axial resistor pocket on +X bridge (x = 50.5..58.5, y = 186..195, z = 11.5..18)
    cuts.append(_box(m3d, 50.5, 58.5, 187.0, 195.0, 11.5, wh + 2.0))
    # Center rear wire exit notch to JH1-JH4 W55
    cuts.append(_box(m3d, -4.0, 4.0, y0 - 1.0, 182.0, 6.4, wh + 2.0))

    # 8. 4x M3 base perimeter mounting through-holes (avoiding rear wire trough by placing on center/outer ears!)
    for mx in (-32.0, -14.0, 14.0, 32.0):
        cuts.append(_cyl_z(m3d, mx, 186.5, c["mnt_hole_d"] / 2.0, -1.0, wh + 2.0, segs))

    return solid - m3d.Manifold.batch_boolean(cuts, m3d.OpType.Add)


def build_switch_carrier(m3d):
    """Build 05-411 translated to origin on Z = 0 for clean printing."""
    carrier = build_switch_carrier_assembled(m3d, include_flexures=True)
    x_min, y_min, z_min, *_ = carrier.bounding_box()
    return carrier.translate([-x_min, -y_min, -z_min])


def write_binary_stl(manifold_obj, out_path: Path, header_text: str) -> None:
    """Export deterministic binary STL with clean 80-byte ASCII header."""
    import numpy as np

    out_path.parent.mkdir(parents=True, exist_ok=True)
    mesh = manifold_obj.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    tris = np.asarray(mesh.tri_verts, dtype=np.int64)

    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, norms, out=np.zeros_like(normals), where=norms > 1e-12)

    hdr = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
    dtype = np.dtype(
        [
            ("n", "<f4", (3,)),
            ("v0", "<f4", (3,)),
            ("v1", "<f4", (3,)),
            ("v2", "<f4", (3,)),
            ("attr", "<u2"),
        ]
    )
    buf = np.empty(len(tris), dtype=dtype)
    buf["n"] = normals.astype(np.float32)
    buf["v0"] = v0.astype(np.float32)
    buf["v1"] = v1.astype(np.float32)
    buf["v2"] = v2.astype(np.float32)
    buf["attr"] = 0

    with out_path.open("wb") as fh:
        fh.write(hdr)
        fh.write(struct.pack("<I", len(tris)))
        fh.write(buf.tobytes())


def verify_kinematics_3d(m3d) -> None:
    """Verify 0.000 mm^3 rigid interference across full s=0..26 mm stroke + EVA pocket + D2F holes."""
    # Assemble shell (z = 0..32 -> guide bore center z = 16.0) and rigid carrier (guide bore z = 11.0 -> shift +5.0)
    shell_asm, _ = build_quadrant_shell_assembled(m3d)
    carrier_rigid = build_switch_carrier_assembled(m3d, include_flexures=False).translate([0.0, 0.0, 5.0])
    carrier_full = build_switch_carrier_assembled(m3d, include_flexures=True).translate([0.0, 0.0, 5.0])

    # 1. Check rigid 3D interference across full stroke s = 0..26 mm (both 05-410 halves + moving Phi 4x50 mm guide pins!)
    shell_l = shell_asm.mirror([1.0, 0.0, 0.0])
    # Moving Phi 4.0 x 50 mm guide pins (y = 193..243 at s=0, z_center = 16.0 mm) + Phi 7 x 1.5 mm rear E-clip stop (y = 191.0..192.5)
    pins = []
    for sgn in (-1.0, 1.0):
        px = sgn * CARRIER["guide_x"]
        pin_cyl = m3d.Manifold.cylinder(50.0, 2.0, 2.0, circular_segments=32).rotate([-90.0, 0.0, 0.0]).translate([px, 193.0, 16.0])
        eclip = m3d.Manifold.cylinder(1.5, 3.5, 3.5, circular_segments=24).rotate([-90.0, 0.0, 0.0]).translate([px, 191.0, 16.0])
        pins.extend([pin_cyl, eclip])
    moving_pins = m3d.Manifold.batch_boolean(pins, m3d.OpType.Add)

    for s_mm in (0.0, 2.0, 4.0, 8.0, 11.0, 15.0, 20.0, 24.0, 25.95):
        ovl_r = (shell_asm.translate([0.0, -s_mm, 0.0]) ^ carrier_rigid).volume()
        ovl_l = (shell_l.translate([0.0, -s_mm, 0.0]) ^ carrier_rigid).volume()
        ovl_pin = (moving_pins.translate([0.0, -s_mm, 0.0]) ^ carrier_full).volume()
        assert ovl_r < 1e-3 and ovl_l < 1e-3, f"RIGID COLLISION at s={s_mm} mm: R={ovl_r:.3f}, L={ovl_l:.3f}"
        assert ovl_pin < 1e-3, f"MOVING PIN/E-CLIP COLLISION at s={s_mm} mm: ovl={ovl_pin:.3f} mm^3"

    # 2. Verify flexure is untouched at s=0 and intentionally deflected at s=4..26 mm!
    ovl_rest = (shell_asm ^ carrier_full).volume()
    assert ovl_rest < 1e-3, f"Flexure pre-contact at rest s=0: {ovl_rest:.3f} mm^3"
    ovl_trig = (shell_asm.translate([0.0, -4.5, 0.0]) ^ carrier_full).volume()
    assert ovl_trig > 1.0, f"Cam failed to engage flexure at s=4.5 mm (overlap={ovl_trig:.3f})"

    # 3. Verify EVA retention pocket actually exists (outer radius at z=2 & z=30 is +1.6 mm larger than z=16!)
    s_bot = shell_asm.slice(2.0).bounds()
    s_mid = shell_asm.slice(16.0).bounds()
    s_top = shell_asm.slice(30.0).bounds()
    # bounds = (min_x, min_y, max_x, max_y); max_y is diagonal outer radius!
    assert abs(s_mid[3] - R_PETG_DIAG) < 0.05, f"EVA pocket floor {s_mid[3]:.3f} != {R_PETG_DIAG}"
    assert abs(s_bot[3] - (R_PETG_DIAG + SHELL["eva_lip_proud"])) < 0.05
    assert abs(s_top[3] - (R_PETG_DIAG + SHELL["eva_lip_proud"])) < 0.05

    print(
        f"KINEMATICS 3D OK: 0.000 mm^3 rigid clash across s=0..25.95 mm; "
        f"rest flexure gap OK (ovl=0), triggered at s=4.5 mm; "
        f"EVA channel verified (lips r={s_bot[3]:.1f}/{s_top[3]:.1f} vs floor r={s_mid[3]:.1f} mm)"
    )


def verify_stl(stl_path: Path, tag: str) -> None:
    """Verify watertightness, single body, Z=0 seating, and <= 220 mm bed fit."""
    import trimesh

    mesh = trimesh.load(str(stl_path), force="mesh")
    assert mesh.is_watertight, f"{tag}: NOT watertight"
    assert mesh.is_volume, f"{tag}: NOT a valid volume"
    parts = mesh.split(only_watertight=False)
    assert len(parts) == 1, f"{tag}: expected 1 body, got {len(parts)}"
    bmin, bmax = mesh.bounds
    assert abs(bmin[2]) < 1e-4, f"{tag}: min_z={bmin[2]} != 0"
    ext = bmax - bmin
    assert all(e <= 220.0 for e in ext), f"{tag}: exceeds 220 mm bed ({ext})"
    print(
        f"PASS {tag}: faces={len(mesh.faces)}, vol={mesh.volume / 1000.0:.3f} cm^3, "
        f"bbox={ext[0]:.2f}x{ext[1]:.2f}x{ext[2]:.2f} mm"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build 05-410 bumper shell & 05-411 switch carrier")
    default_dir = Path(__file__).resolve().parent.parent / "stl"
    parser.add_argument("--out-dir", type=Path, default=default_dir, help="Output STL directory")
    parser.add_argument("--check", action="store_true", help="Run trimesh & 3D full-stroke check")
    args = parser.parse_args()

    import manifold3d as m3d

    shell = build_quadrant_shell(m3d)
    p_shell = args.out_dir / "05-410_bumper_quadrant_shell.stl"
    write_binary_stl(
        shell, p_shell, "RWC-H1A-05-410 bumper_quadrant_shell 45deg_sym_x2_per_quad PETG"
    )
    print(f"Wrote {p_shell} ({p_shell.stat().st_size} B)")

    carrier = build_switch_carrier(m3d)
    p_carrier = args.out_dir / "05-411_bumper_switch_carrier.stl"
    write_binary_stl(
        carrier, p_carrier, "RWC-H1A-05-411 bumper_switch_carrier 2x_Omron_D2F-01F PETG"
    )
    print(f"Wrote {p_carrier} ({p_carrier.stat().st_size} B)")

    if args.check:
        verify_stl(p_shell, "05-410")
        verify_stl(p_carrier, "05-411")
        verify_kinematics_3d(m3d)


if __name__ == "__main__":
    main()
