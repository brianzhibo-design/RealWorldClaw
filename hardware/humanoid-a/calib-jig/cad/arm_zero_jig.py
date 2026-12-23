#!/usr/bin/env python3
"""RWC-H1A-04-505 (K2): Arm Mechanical Zeroing & Calibration Jig (0° / 90°).

Standalone, zero-hardcoded-path procedural CAD generator (`manifold3d` + `trimesh`)
for the ODRI-inspired H1A arm mechanical zeroing cradle. Eliminates ±5–10° eyeballed
zeroing offsets (24–48 mm TCP error on the 281 mm arm) prior to running
`rwc-pilot --sim-calibrate-bench --json` / `rwc_core::calib::CalibRunner` (`reg::OFFSET`).

Mechanical ground truth (exact parity with H1A arm CAD `arm_a.py`, `kin.py`, `rwc_h1a.urdf`):
  - L_UPPER = 95.0 mm (ZS=385 -> ZE=290), L_FORE = 90.0 mm (ZE=290 -> ZWP=200),
    L_WRIST = 96.0 mm (ZWP=200 -> ZSP=104), total arm reach = 281.0 mm.
  - Upper arm flat faces (arm_a.py:185-190):
      * Shoulder fork plates (z=343..385, u=-95..-53): y = ±28.00 mm, x = 157.5..196.0
      * Mid-waist flat (z=306.5..317.5, u=-27.5..-16.5): y = ±20.00 mm, flat x = 163..189 (rc=7)
  - Forearm flat faces (arm_a.py:215-228):
      * Main shaft (z=199..250, u=+40..+91): y = ±25.00 mm, flat x = 167..185 (rv=11)
      * Elbow & wrist clevis outer face: x_max = 203.7 mm, R = 22.0 mm around (u=0,v=0) and (u=90,v=0)

Jig coordinate system (printed flat on Z = 0, ZERO supports):
  - u (STL X): arm -Z axis relative to elbow (0 = elbow S3, -95 = shoulder S1/S2, +90 = wrist S4)
  - v (STL Y): arm +Y axis (forward flexion; +v = S3 +90° flexion direction, -v = continuous flat
    reference back rail at v = -38.0 mm for inclinometer / torso square S1/S2 zeroing)
  - Z (STL Z): outer backing web Z = 0..2.8 mm sits at x = 204.5..207.3 mm (+0.8 mm clear of
    elbow/wrist clevis x = 203.7 mm); datum walls rise Z = 0..26.0 mm (reaching x = 181.3 mm,
    engaging 3.7 mm onto the forearm dead-flat x=167..185 strip and 7.7 mm onto the upper arm);
    removable Phi 4 mm steel/M4 indexing pins (P1..P5) ride in Z = 0..7.6 mm bosses (Phi 4.25 mm
    bores, 1.9xD guide length) so pins reach x = 177.3 mm with 0.25 mm total diametral clearance.

Usage:
    /opt/homebrew/bin/python3.12 -B arm_zero_jig.py [--out ../stl/04-505_arm_zero_jig.stl] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import math
import struct
from pathlib import Path

# Canonical H1A arm kinematics (mm; matches kin.py and rwc_h1a.urdf)
L_UPPER = 95.0
L_FORE = 90.0
L_WRIST = 96.0
L_ARM_TOTAL = L_UPPER + L_FORE + L_WRIST  # 281.0 mm

# Exact link half-thicknesses along Y (arm_a.py)
HY_UPPER_FORK = 28.00  # z = 343..385 (u = -95..-53)
HY_UPPER_MID = 20.00   # z = 306.5..317.5 (u = -27.5..-16.5)
HY_FORE_SHAFT = 25.00  # z = 199..250 (u = +40..+91)

# Print clearance and indexing pin geometry (mm)
CLEARANCE_TOTAL = 0.25       # Total diametral slip clearance (0.125 mm per side)
HALF_CLR = CLEARANCE_TOTAL / 2.0
PIN_NOM_D = 4.00             # Standard Phi 4 x 30 mm dowel pin or M4x30 shank
PIN_HOLE_D = 4.25            # Printed slip-fit bore (+0.25 mm FDM compensation)
PIN_BOSS_OD = 9.60           # 2.675 mm radial wall around Phi 4.25 mm bore

CFG = {
    "web_h": 2.8,            # Flat outer backing web (14 layers @ 0.2 mm; x = 204.5..207.3 mm)
    "boss_h": 7.6,           # Indexing pin guide sleeve height (1.9x pin diameter, clears x=196)
    "datum_h": 26.0,         # Datum wall height (Z = 0..26.0 -> x = 181.3 mm; 3.7 mm on forearm flat)
    "spine_v0": -38.0,       # Continuous flat back reference edge (for inclinometer S1 zeroing)
    "spine_v1": -28.125,     # Inner spine edge aligned with upper-arm shoulder fork datum
    "u_min": -88.0,          # Top edge (shoulder side; clears shoulder ball)
    "u_max": 88.0,           # Bottom edge (wrist side; clears R22 wrist clevis)
    # Datum pads (u0, u1, v_contact_face) — all push arm along +v against pins P1..P4
    "u1_pad": (-86.0, -68.0, -(HY_UPPER_FORK + HALF_CLR)),  # center u=-77.0
    "u2_pad": (-26.5, -17.5, -(HY_UPPER_MID + HALF_CLR)),   # center u=-22.0
    "f1_pad": (45.0, 53.0, -(HY_FORE_SHAFT + HALF_CLR)),    # center u=+49.0 (clears collar & teach btn)
    "f2_pad": (78.0, 86.0, -(HY_FORE_SHAFT + HALF_CLR)),    # center u=+82.0 (clears R22 wrist clevis)
    # 90-deg elbow verification shelf (forearm bottom face at u = +25.00 when S3 = +90 deg)
    "shelf90_u": HY_FORE_SHAFT + HALF_CLR,  # +25.125 mm exact contact face
    "shelf90_wall": 4.6,                    # wall occupies u = +25.125 .. +29.725
    "shelf90_v0": 44.0,
    "shelf90_v1": 86.0,                     # 42.0 mm contact span
    # Removable Phi 4 mm indexing pins (name, u, v_center)
    "pins": (
        ("P1", -76.0, HY_UPPER_FORK + HALF_CLR + PIN_NOM_D / 2.0),   # (-76.0, +30.125)
        ("P2", -22.0, HY_UPPER_MID + HALF_CLR + PIN_NOM_D / 2.0),    # (-22.0, +22.125)
        ("P3", 49.0, HY_FORE_SHAFT + HALF_CLR + PIN_NOM_D / 2.0),    # (+49.0, +27.125)
        ("P4", 82.0, HY_FORE_SHAFT + HALF_CLR + PIN_NOM_D / 2.0),    # (+82.0, +27.125)
        ("P5", -(HY_FORE_SHAFT + HALF_CLR + PIN_NOM_D / 2.0), 65.0), # (-27.125, +65.0) 90-deg lock
    ),
    "label_depth": 0.40,
    "cyl_segs": 64,
}


# Compact deterministic 5x7-style vector stroke font (zero font file dependency; stroke 0.65 mm)
# Coordinates in unit box [0..1] x [0..1] (x right, y up)
_STROKES: dict[str, tuple[tuple[tuple[float, float], ...], ...]] = {
    "0": (((0.1, 0.0), (0.9, 0.0), (0.9, 1.0), (0.1, 1.0), (0.1, 0.0)),),
    "4": (((0.15, 1.0), (0.15, 0.45), (0.95, 0.45)), ((0.75, 1.0), (0.75, 0.0))),
    "5": (((0.9, 1.0), (0.1, 1.0), (0.1, 0.52), (0.9, 0.52), (0.9, 0.0), (0.1, 0.0)),),
    "9": (((0.1, 0.0), (0.9, 0.0), (0.9, 1.0), (0.1, 1.0), (0.1, 0.5), (0.9, 0.5)),),
    "R": (
        ((0.1, 0.0), (0.1, 1.0), (0.85, 1.0), (0.85, 0.52), (0.1, 0.52)),
        ((0.45, 0.52), (0.9, 0.0)),
    ),
    "W": (((0.05, 1.0), (0.25, 0.0), (0.5, 0.55), (0.75, 0.0), (0.95, 1.0)),),
    "C": (((0.9, 1.0), (0.1, 1.0), (0.1, 0.0), (0.9, 0.0)),),
    "D": (((0.1, 0.0), (0.1, 1.0), (0.7, 1.0), (0.9, 0.75), (0.9, 0.25), (0.7, 0.0), (0.1, 0.0)),),
    "E": (
        ((0.9, 1.0), (0.1, 1.0), (0.1, 0.0), (0.9, 0.0)),
        ((0.1, 0.5), (0.75, 0.5)),
    ),
    "G": (((0.9, 1.0), (0.1, 1.0), (0.1, 0.0), (0.9, 0.0), (0.9, 0.48), (0.5, 0.48)),),
    "S": (((0.9, 1.0), (0.1, 1.0), (0.1, 0.52), (0.9, 0.52), (0.9, 0.0), (0.1, 0.0)),),
    "H": (((0.1, 0.0), (0.1, 1.0)), ((0.9, 0.0), (0.9, 1.0)), ((0.1, 0.5), (0.9, 0.5))),
    "U": (((0.1, 1.0), (0.1, 0.0), (0.9, 0.0), (0.9, 1.0)),),
    "P": (((0.1, 0.0), (0.1, 1.0), (0.9, 1.0), (0.9, 0.52), (0.1, 0.52)),),
    "-": (((0.15, 0.5), (0.85, 0.5)),),
    "o": (((0.25, 0.68), (0.75, 0.68), (0.75, 1.0), (0.25, 1.0), (0.25, 0.68)),),  # degree mark
}


def compute_angular_metrics() -> dict[str, float]:
    """Compute exact residual angular tolerance (deg) and TCP impact (mm)."""
    u1_lo, u1_hi, _ = CFG["u1_pad"]
    u2_lo, u2_hi, _ = CFG["u2_pad"]
    f1_lo, f1_hi, _ = CFG["f1_pad"]
    f2_lo, f2_hi, _ = CFG["f2_pad"]
    upper_outer_span = u2_hi - u1_lo           # 68.5 mm
    upper_pin_span = 76.0 - 22.0               # 54.0 mm
    fore_outer_span = f2_hi - f1_lo            # 41.0 mm
    fore_pin_span = 82.0 - 49.0                # 33.0 mm
    shelf90_span = CFG["shelf90_v1"] - CFG["shelf90_v0"]  # 42.0 mm

    upper_deg_outer = math.degrees(math.atan2(CLEARANCE_TOTAL, upper_outer_span))
    upper_deg_pin = math.degrees(math.atan2(CLEARANCE_TOTAL, upper_pin_span))
    fore_deg_outer = math.degrees(math.atan2(CLEARANCE_TOTAL, fore_outer_span))
    fore_deg_pin = math.degrees(math.atan2(CLEARANCE_TOTAL, fore_pin_span))
    shelf90_deg = math.degrees(math.atan2(CLEARANCE_TOTAL, shelf90_span))

    rss_outer_deg = math.hypot(upper_deg_outer, fore_deg_outer)
    rss_pin_deg = math.hypot(upper_deg_pin, fore_deg_pin)
    tcp_err_outer_mm = L_ARM_TOTAL * math.radians(rss_outer_deg)
    return {
        "upper_outer_span_mm": upper_outer_span,
        "upper_pin_span_mm": upper_pin_span,
        "fore_outer_span_mm": fore_outer_span,
        "fore_pin_span_mm": fore_pin_span,
        "shelf90_span_mm": shelf90_span,
        "upper_deg_outer": upper_deg_outer,
        "upper_deg_pin": upper_deg_pin,
        "fore_deg_outer": fore_deg_outer,
        "fore_deg_pin": fore_deg_pin,
        "shelf90_deg": shelf90_deg,
        "rss_outer_deg": rss_outer_deg,
        "rss_pin_deg": rss_pin_deg,
        "tcp_err_outer_mm": tcp_err_outer_mm,
    }


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 64):
    return m3d.Manifold.cylinder(z1 - z0, r, r, circular_segments=segs).translate([x, y, z0])


def _prism_z(m3d, pts: list[tuple[float, float]], z0: float, z1: float):
    return m3d.CrossSection([pts]).extrude(z1 - z0).translate([0.0, 0.0, z0])


def _union(m3d, parts: list):
    """Exact boolean union of overlapping manifolds (watertight)."""
    if len(parts) == 1:
        return parts[0]
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add)


def _strut_2d(m3d, p0: tuple[float, float], p1: tuple[float, float], width: float, z0: float, z1: float):
    """Build a rounded-end rectangular strut between p0 and p1 in XY."""
    x0, y0 = p0
    x1, y1 = p1
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return _cyl(m3d, x0, y0, width / 2.0, z0, z1, segs=32)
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
            _cyl(m3d, x0, y0, width / 2.0, z0, z1, segs=32),
            _cyl(m3d, x1, y1, width / 2.0, z0, z1, segs=32),
        ],
    )


def _text_deboss(
    m3d,
    text: str,
    cx: float,
    cy: float,
    z_top: float,
    depth: float,
    char_w: float = 3.2,
    char_h: float = 5.0,
    stroke: float = 0.75,
    gap: float = 1.2,
    rot_deg: float = 0.0,
):
    """Deboss deterministic stroke text centered at (cx, cy) on top surface z_top."""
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


def build_manifold():
    import manifold3d as m3d

    wh = CFG["web_h"]
    bh = CFG["boss_h"]
    dh = CFG["datum_h"]
    sv0 = CFG["spine_v0"]
    sv1 = CFG["spine_v1"]
    u_min = CFG["u_min"]
    u_max = CFG["u_max"]
    pin_r_outer = PIN_BOSS_OD / 2.0
    pin_r_hole = PIN_HOLE_D / 2.0
    segs = CFG["cyl_segs"]

    solids = []

    # 1. Continuous flat back reference spine (v = -38.0..-28.125, u = -88..+88, Z = 0..wh)
    #    The v = -38.0 face is a 176 mm dead-flat reference edge for digital inclinometer S1 zeroing.
    solids.append(_box(m3d, u_min, u_max, sv0, sv1, 0.0, wh))
    # Back stiffener lip along v = -38.0..-33.5 (Z = 0..bh) for bending rigidity + stable inclinometer shelf
    solids.append(_box(m3d, u_min, u_max, sv0, sv0 + 4.5, 0.0, bh))

    # 2. Four precision -v datum walls (Z = 0..26.0 mm -> reach x = 181.3 mm flat link faces)
    #    Each pad uses a rigid 5.2 mm contact face + 4.6 mm back gusset rib to save weight without flexing.
    for pad_key in ("u1_pad", "u2_pad", "f1_pad", "f2_pad"):
        pu0, pu1, pv_face = CFG[pad_key]
        puc = (pu0 + pu1) / 2.0
        wall_t = 5.2
        v_wall_back = max(sv0, pv_face - wall_t)
        solids.append(_box(m3d, pu0, pu1, v_wall_back, pv_face, 0.0, dh))
        if v_wall_back > sv0:
            solids.append(_box(m3d, puc - 2.3, puc + 2.3, sv0, v_wall_back + 0.5, 0.0, dh))
        solids.append(_box(m3d, pu0 - 1.5, pu1 + 1.5, sv0, pv_face, 0.0, wh))

    # 3. Outer backing web truss connecting -v spine to +v pin bosses (P1..P4) and 90-deg shelf (P5)
    #    All lies in Z = 0..2.8 mm (x = 204.5..207.3 mm, +0.8 mm clear of elbow/wrist clevis!).
    pins = {name: (pu, pv) for name, pu, pv in CFG["pins"]}
    web_w = 6.6
    # Transverse webs from spine across to each 0-deg pin boss P1..P4
    solids.append(_strut_2d(m3d, (-76.0, sv0 + 3.5), pins["P1"], 7.5, 0.0, wh))
    solids.append(_strut_2d(m3d, (-22.0, sv0 + 3.5), pins["P2"], 7.0, 0.0, wh))
    solids.append(_strut_2d(m3d, (49.0, sv0 + 3.5), pins["P3"], 7.0, 0.0, wh))
    solids.append(_strut_2d(m3d, (82.0, sv0 + 3.5), pins["P4"], 7.5, 0.0, wh))

    # Front longitudinal chord tying P1 -> P2 -> 90-deg shelf root -> P3 -> P4
    solids.append(_strut_2d(m3d, pins["P1"], pins["P2"], web_w, 0.0, wh))
    solids.append(_strut_2d(m3d, pins["P3"], pins["P4"], web_w, 0.0, wh))
    # Diagonal triangulation struts (keeping central elbow viewing window at (0, 0) wide open!)
    solids.append(_strut_2d(m3d, (-76.0, sv0 + 4.5), pins["P2"], 5.6, 0.0, wh))
    solids.append(_strut_2d(m3d, (82.0, sv0 + 4.5), pins["P3"], 5.6, 0.0, wh))

    # 4. Integrated 90-degree elbow verification arm (shelf at u = +25.125, v = +44..+86, Z = 0..26.0)
    su0 = CFG["shelf90_u"]
    su1 = su0 + CFG["shelf90_wall"]
    sv_a = CFG["shelf90_v0"]
    sv_b = CFG["shelf90_v1"]
    solids.append(_box(m3d, su0, su1, sv_a, sv_b, 0.0, dh))
    # Backing web plate supporting the 90-deg shelf and tying cleanly into P2, P3, and P5
    solids.append(_box(m3d, su0, su1 + 3.2, 26.0, sv_b, 0.0, wh))
    solids.append(_strut_2d(m3d, pins["P3"], (su0 + 2.5, sv_a + 4.0), 7.2, 0.0, wh))
    solids.append(_strut_2d(m3d, pins["P3"], (su0 + 2.5, sv_b - 6.0), 6.2, 0.0, wh))
    solids.append(_strut_2d(m3d, pins["P2"], (su0 + 2.3, sv_a), 6.8, 0.0, wh))
    # Upper 90-deg bridge tying P1 & P2 out to P5 (90-deg lock pin @ u=-27.125, v=+65.0)
    # and tying P5 across to the tip of the 90-deg shelf (closed rigid triangle!)
    solids.append(_strut_2d(m3d, pins["P2"], pins["P5"], 7.0, 0.0, wh))
    solids.append(_strut_2d(m3d, pins["P1"], pins["P5"], 6.0, 0.0, wh))
    solids.append(_strut_2d(m3d, pins["P5"], (su0 + 2.5, sv_b - 3.0), 6.8, 0.0, wh))

    # 5. Five Phi 4 mm indexing pin guide bosses (Z = 0..7.6 mm, Phi 9.6 OD)
    for _, pu, pv in CFG["pins"]:
        solids.append(_cyl(m3d, pu, pv, pin_r_outer, 0.0, bh, segs=segs))

    # 6. Dedicated label pads along spine (Z = 0..bh) for "RWC-04-505" and "0o"
    solids.append(_box(m3d, -62.0, -30.0, sv0, sv0 + 7.5, 0.0, bh))
    solids.append(_box(m3d, 6.0, 34.0, sv0, sv0 + 7.5, 0.0, bh))

    body = _union(m3d, solids)

    # 7. Subtract 5x Phi 4.25 mm indexing pin through-holes + 0.6 mm top lead-in chamfers
    cuts = []
    for _, pu, pv in CFG["pins"]:
        cuts.append(_cyl(m3d, pu, pv, pin_r_hole, -1.0, bh + 1.0, segs=segs))
        ch = m3d.Manifold.cylinder(
            0.8, pin_r_hole, pin_r_hole + 0.8, circular_segments=segs
        ).translate([pu, pv, bh - 0.7])
        cuts.append(ch)

    # 8. Debossed orientation markings (0.40 mm deep on flat top faces)
    ld = CFG["label_depth"]
    cuts.append(
        _text_deboss(
            m3d,
            "RWC-04-505",
            -46.0,
            sv0 + 3.8,
            bh,
            ld,
            char_w=2.1,
            char_h=3.6,
            stroke=0.55,
            gap=0.75,
        )
    )
    cuts.append(
        _text_deboss(
            m3d,
            "0o",
            20.0,
            sv0 + 3.8,
            bh,
            ld,
            char_w=3.2,
            char_h=4.4,
            stroke=0.70,
            gap=0.9,
        )
    )
    body = body + _box(m3d, su1 - 0.5, su1 + 7.2, 52.0, 78.0, 0.0, wh)
    cuts.append(
        _text_deboss(
            m3d,
            "90o",
            su1 + 3.5,
            65.0,
            wh,
            ld,
            char_w=2.8,
            char_h=4.2,
            stroke=0.65,
            gap=0.8,
            rot_deg=90.0,
        )
    )
    # "UP" marker near shoulder datum U1 on its 5.2 mm top wall (centered in u=-86..-68, v=-33.3..-28.1)
    cuts.append(
        _text_deboss(
            m3d,
            "UP",
            -77.0,
            -(HY_UPPER_FORK + HALF_CLR) - 2.6,
            dh,
            ld,
            char_w=2.4,
            char_h=3.2,
            stroke=0.60,
            gap=0.9,
        )
    )

    body = body - _union(m3d, cuts)

    # Shift to clean positive print coordinates starting at (0, 0, 0)
    bb = body.bounding_box()
    body = body.translate([-bb[0], -bb[1], -bb[2]])
    return body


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
    """Write bit-for-bit deterministic binary STL (fixed 80-byte header, float32, 0 dup-vertex tris)."""
    import numpy as np

    header = b"RWC-H1A-04-505 K2 Arm Mechanical Zeroing Jig (0/90 deg) - PETG 0-support"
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
    default_out = Path(__file__).resolve().parent.parent / "stl" / "04-505_arm_zero_jig.stl"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=default_out, help="Output binary STL path")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing STL matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    man = build_manifold()
    tm = manifold_to_trimesh(man)
    assert tm.is_watertight, "Generated mesh is not watertight!"
    assert tm.is_volume, "Generated mesh is not a valid positive volume!"
    assert abs(float(tm.bounds[0][2])) < 1e-4, f"min_z != 0: {tm.bounds[0][2]}"

    metrics = compute_angular_metrics()
    dims = tm.bounds[1] - tm.bounds[0]

    if args.check:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="rwc-04-505-") as tmp:
            tmp_stl = Path(tmp) / "check.stl"
            expected = write_deterministic_stl(tm, tmp_stl)
        if not args.out.exists() or args.out.read_bytes() != expected:
            print(f"MISMATCH: {args.out}")
            return 1
        print(f"OK deterministic match: {args.out} ({len(expected)} B)")
        return 0

    data = write_deterministic_stl(tm, args.out)
    sha = hashlib.sha256(data).hexdigest()
    print(f"Wrote {args.out} ({len(data)} bytes, sha256={sha[:12]})")
    print(
        f"  bbox = {dims[0]:.2f} x {dims[1]:.2f} x {dims[2]:.2f} mm, "
        f"volume = {tm.volume / 1000.0:.2f} cm3, faces = {len(tm.faces)}, "
        f"watertight = {tm.is_watertight}, is_volume = {tm.is_volume}, "
        f"bodies = {len(tm.split(only_watertight=False))}"
    )
    print(
        f"  angular error (0.25 mm clearance): upper={metrics['upper_deg_outer']:.3f} deg "
        f"(pin {metrics['upper_deg_pin']:.3f}), fore={metrics['fore_deg_outer']:.3f} deg "
        f"(pin {metrics['fore_deg_pin']:.3f}), RSS={metrics['rss_outer_deg']:.3f} deg "
        f"(TCP={metrics['tcp_err_outer_mm']:.2f} mm), 90deg_shelf={metrics['shelf90_deg']:.3f} deg"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
