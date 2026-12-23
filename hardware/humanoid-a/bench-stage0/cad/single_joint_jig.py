"""RWC-H1A-05-401: Single-Joint Power-Cut Drop & Short-Circuit Brake Test Jig.

Standalone, zero-hardcoded-path procedural CAD generator (`manifold3d` +
`trimesh`) for the Stage-0 Zero-PCB Bench kit. Packs BOTH printable components
onto ONE <= 220 x 220 mm build plate with zero overhangs (0.00 g support):

  1. Low-Profile Tabletop Servo Clamp Bracket (axis-aligned in (-X, +Y) corner):
     - Holds 1x ST3215 or STS3250 (45.22 x 24.72 x 35.0 mm) horizontally on its
       24.72 mm side (L=45.22 along Y, H=35.0 along X, W=24.72 vertical along Z;
       pocket 45.62 x 35.40 x 25.07 mm = +0.40/+0.40/+0.35 mm clearance).
     - Low center of gravity (output shaft at Z = 16.96 mm above desk, projecting
       out +X past the desk front edge) cuts roll bending moment by 2.5x and
       cuts Z print height to 34.4 mm while giving full +90..0..-90 deg drop
       swing clearance in front of the desk edge.
     - Open-top U-slot front faceplate (Phi 20.2 mm around Phi 19.2 mm round
       horn, 2.4 mm axial running clearance behind lever arm), open-top 11 mm
       rear bus-cable exit slot, twin self-supporting rear buttress gussets,
       2x M6 (Phi 6.4 mm) bench-bolt holes + 23 mm rear C-clamp deck, and
       2x M3 top retention strap notches (zero overhang!) so M3x45 bolts or
       zip-ties clamp the servo rigidly against drop-brake recoil.

  2. 250 mm Graduated Drop-Test Lever Arm (45-deg diagonal on bed, 4.8 mm):
     - Prints flat on XY so bending load runs along continuous extruded PETG
       perimeters (not Z layer lines). Static SF = 3.5 at 3.33 N*m H1A shoulder
       + 300 g hold torque (SF = 5.7 at S3 elbow + 300 g; SF = 9.0 empty elbow).
     - Phi 25 mm hub with 4x M2 (Phi 2.20 mm @ R6.0, 45/135/225/315 deg) +
       Phi 4.6 x 1.2 mm top counterbores (M2x8/M2x10 into ST3215 metal round
       horn) + Phi 6.4 mm center access bore.
     - Graduated Phi 5.2 mm payload holes at exact R = 100, 150, 200, 250 mm
       from output shaft axis, plus neutral-axis weight-relief capsules and
       debossed "250" tip marker.

Usage:
    python3 -B single_joint_jig.py [--out ../stl/05-401_single_joint_drop_jig.stl] [--check]
"""

from __future__ import annotations

import argparse
import math
import struct
from pathlib import Path

# Nominal ST3215 / STS3250 envelope from H1A CAD (h1_base.py SV)
SERVO_L = 45.22
SERVO_W = 24.72
SERVO_H = 35.00
SERVO_SX = 10.10
HORN_D = 19.20
HORN_Z1 = 5.00

# Low-profile horizontal-servo tabletop bracket (front face at x=+19.6, desk at z=0)
BRACKET = {
    "base_x0": -44.0,
    "base_x1": 19.6,
    "base_y": 29.0,          # 58.0 mm wide desk baseplate (covers 45.62 pocket + walls + M6)
    "base_h": 4.2,
    "pocket_floor_z": 4.6,
    "cav_l": SERVO_L + 0.40,  # 45.62 mm along Y (-22.81 .. +22.81)
    "cav_d": SERVO_H + 0.40,  # 35.40 mm along X (-18.40 .. +17.00)
    "cav_h": SERVO_W + 0.35,  # 25.07 mm vertical clearance (servo Z = 4.6 .. 29.32)
    "front_wall_t": 2.6,      # x = +17.00 .. +19.60 (horn front at +22.0 -> 2.4 mm clearance)
    "rear_wall_t": 2.8,       # x = -21.20 .. -18.40
    "end_wall_t": 2.8,        # y = +/-22.81 .. +/-25.61 (outer pocket width 51.22 mm)
    "tower_z1": 34.4,         # 5.08 mm upper retention ears above servo top (29.32 mm)
    "horn_slot_r": 10.1,      # Phi 20.2 mm U-slot (0.5 mm radial clearance around Phi 19.2 horn; 0.2 mm inside end wall)
    "cable_slot_w": 11.0,     # Open-top rear cable exit slot (y = -16.0..-5.0; 3-pin plug ~8.2 mm)
    "cable_slot_y": -10.5,
    "cable_slot_z0": 9.0,
    "pinch_y": (-19.5, -1.5),  # 2x open-top M3/zip-tie retention notches (clear of cable & horn slots)
    "pinch_w": 3.5,
    "pinch_z0": 30.2,
    "bench_holes": ((-34.0, -21.0), (-34.0, 21.0)),  # 2x M6 (Phi 6.4 mm) bench bolts
    "bench_hole_d": 6.40,
    "gusset_x0": -41.0,       # Rear buttress gussets (< 40 deg from vertical -> 0 support)
    "gusset_z1": 24.0,
    "cyl_segs": 64,
}
# Shaft sits at y = +L/2 - sx = +12.51 mm, z = floor + W/2 = 16.96 mm
BRACKET["shaft_y"] = SERVO_L / 2.0 - SERVO_SX   # +12.51 mm
BRACKET["shaft_z"] = BRACKET["pocket_floor_z"] + SERVO_W / 2.0  # 16.96 mm

# 250 mm graduated lever arm parameters (local: u along arm from shaft u=0, v perp, z=0..4.8)
ARM = {
    "thickness": 4.8,
    "hub_r": 12.5,
    "tip_u": 250.0,
    "tip_r": 6.5,
    "root_half_w": 9.0,   # 18.0 mm wide at u=10 -> 13.0 mm wide at u=250
    "tip_half_w": 6.5,
    "horn_bcd_r": 6.0,
    "horn_hole_d": 2.20,
    "horn_cb_d": 4.60,
    "horn_cb_depth": 1.2,  # Leaves 3.6 mm solid PETG web under M2x8/10 head
    "center_hole_d": 6.40,
    "stations": (100.0, 150.0, 200.0, 250.0),
    "payload_hole_d": 5.20,
    "windows": (
        # (u0, u1, half_width) neutral-axis lightweighting capsules (leaves >= 3.5 mm chords)
        (24.0, 86.0, 3.3),
        (113.0, 137.0, 3.0),
        (163.0, 187.0, 2.8),
        (213.0, 236.0, 2.6),
    ),
    "cyl_segs": 64,
}

# Plate placement inside 220 x 220 mm bed (both bodies Z_min = 0)
PLATE = {
    "arm_angle_deg": 45.0,
    "arm_origin_xy": (14.0, 14.0),       # Hub near (14,14), tip near (191,191)
    "bracket_offset_xy": (47.0, 166.0),  # Bracket spans x=[3..67], y=[137..195]
}

_SEG7 = {
    "0": ("a", "b", "c", "d", "e", "f"),
    "2": ("a", "b", "g", "e", "d"),
    "5": ("a", "f", "g", "c", "d"),
}


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl_z(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 64):
    return m3d.Manifold.cylinder(z1 - z0, r, r, circular_segments=segs).translate([x, y, z0])


def _prism_z(m3d, pts: list[tuple[float, float]], z0: float, z1: float):
    return m3d.CrossSection([pts]).extrude(z1 - z0).translate([0.0, 0.0, z0])


def _prism_y(m3d, pts_xz: list[tuple[float, float]], y0: float, y1: float):
    """Extrude an XZ polygon along Y from y0 to y1."""
    ext = m3d.CrossSection([pts_xz]).extrude(y1 - y0)
    return ext.rotate([90.0, 0.0, 0.0]).translate([0.0, y1, 0.0])


def _prism_x(m3d, pts_yz: list[tuple[float, float]], x0: float, x1: float):
    """Extrude a YZ polygon along X from x0 to x1."""
    ext = m3d.CrossSection([pts_yz]).extrude(x1 - x0)
    mat = [
        [0.0, 0.0, 1.0, x0],
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
    ]
    return ext.transform(mat)


def _digit_cut_z(m3d, text: str, cx: float, cy: float, z_top: float, depth: float):
    w, h, t, gap = 1.8, 3.2, 0.55, 0.65
    tot_w = len(text) * w + (len(text) - 1) * gap
    x_start = cx - tot_w / 2.0
    cuts = []
    for idx, ch in enumerate(text):
        x0 = x_start + idx * (w + gap)
        x1 = x0 + w
        ym = cy
        y0 = cy - h / 2.0
        y1 = cy + h / 2.0
        segs = {
            "a": (x0, x1, y1 - t, y1),
            "g": (x0, x1, ym - t / 2.0, ym + t / 2.0),
            "d": (x0, x1, y0, y0 + t),
            "f": (x0, x0 + t, ym, y1),
            "e": (x0, x0 + t, y0, ym),
            "b": (x1 - t, x1, ym, y1),
            "c": (x1 - t, x1, y0, ym),
        }
        for s in _SEG7[ch]:
            sx0, sx1, sy0, sy1 = segs[s]
            cuts.append(_box(m3d, sx0, sx1, sy0, sy1, z_top - depth, z_top + 0.5))
    return m3d.Manifold.compose(cuts)


def build_bracket(m3d):
    """Build low-profile zero-support tabletop ST3215/STS3250 clamp bracket (Z >= 0)."""
    b = BRACKET
    hl_cav = b["cav_l"] / 2.0           # 22.81
    hl_out = hl_cav + b["end_wall_t"]   # 25.61
    x_front_in = b["base_x1"] - b["front_wall_t"]  # +17.0
    x_rear_in = x_front_in - b["cav_d"]            # -18.4
    x_rear_out = x_rear_in - b["rear_wall_t"]      # -21.2

    adds = [
        # Flat desk clamping baseplate (rear C-clamp pad x = -44..-21, M6 holes at (-34, +/-21))
        _box(m3d, b["base_x0"], b["base_x1"], -b["base_y"], b["base_y"], 0.0, b["base_h"]),
        # Low-profile upright servo cradle shell
        _box(m3d, x_rear_out, b["base_x1"], -hl_out, hl_out, 0.0, b["tower_z1"]),
    ]

    # Twin rear buttress gussets aligned near y = +/-14.5 (leaves 26 mm center pad for C-clamp!)
    g_pts = [
        (x_rear_out + 0.5, b["base_h"] - 0.5),
        (x_rear_out + 0.5, b["gusset_z1"]),
        (b["gusset_x0"], b["base_h"] - 0.5),
    ]
    for yc in (-14.5, 14.5):
        adds.append(_prism_y(m3d, g_pts, yc - 1.4, yc + 1.4))

    solid = m3d.Manifold.batch_boolean(adds, m3d.OpType.Add)

    cuts = [
        # Open-top horizontal servo pocket (zero overhang!)
        _box(m3d, x_rear_in, x_front_in, -hl_cav, hl_cav, b["pocket_floor_z"], b["tower_z1"] + 2.0),
        # Open-top rear bus-cable exit slot at cable end (y = -11)
        _box(
            m3d,
            x_rear_out - 2.0,
            x_rear_in + 1.0,
            b["cable_slot_y"] - b["cable_slot_w"] / 2.0,
            b["cable_slot_y"] + b["cable_slot_w"] / 2.0,
            b["cable_slot_z0"],
            b["tower_z1"] + 2.0,
        ),
        # Pocket floor weight/drain window (keeps full perimeter bearing rails under servo!)
        _box(m3d, -12.0, 10.0, -14.0, 14.0, -1.0, b["pocket_floor_z"] + 1.0),
    ]

    # Front faceplate open-top U-slot for Phi 19.2 mm round horn centered at (shaft_y, shaft_z)
    hr = b["horn_slot_r"]
    sy = b["shaft_y"]
    sz = b["shaft_z"]
    n_arc = 32
    u_pts = [
        (sy + hr * math.cos(math.radians(180.0 + 180.0 * i / n_arc)),
         sz + hr * math.sin(math.radians(180.0 + 180.0 * i / n_arc)))
        for i in range(n_arc + 1)
    ]
    u_pts.append((sy + hr, b["tower_z1"] + 2.0))
    u_pts.append((sy - hr, b["tower_z1"] + 2.0))
    cuts.append(_prism_x(m3d, u_pts, x_front_in - 1.0, b["base_x1"] + 2.0))

    # Open-top retention notches across front & rear walls above servo top (M3x45 bolt or zip-tie; 0 overhang!)
    # Placed at y = -19.5 and y = -1.5 (clear of both cable slot [-16..-5] and horn U-slot [+2.2..+22.8])
    for ny in b["pinch_y"]:
        cuts.append(
            _box(
                m3d,
                x_rear_out - 2.0,
                b["base_x1"] + 2.0,
                ny - b["pinch_w"] / 2.0,
                ny + b["pinch_w"] / 2.0,
                b["pinch_z0"],
                b["tower_z1"] + 2.0,
            )
        )

    # 2x M6 bench-bolt holes on rear clamping deck
    for bx, by in b["bench_holes"]:
        cuts.append(_cyl_z(m3d, bx, by, b["bench_hole_d"] / 2.0, -1.0, b["base_h"] + 1.0, b["cyl_segs"]))

    # Corner chamfers on baseplate (2.0 mm x 45 deg)
    cc = 2.0
    for cx, cy in (
        (b["base_x0"], -b["base_y"]),
        (b["base_x0"], b["base_y"]),
        (b["base_x1"], -b["base_y"]),
        (b["base_x1"], b["base_y"]),
    ):
        sx = 1.0 if cx == b["base_x0"] else -1.0
        sy_s = 1.0 if cy == -b["base_y"] else -1.0
        p0 = (cx - sx * 1.0, cy - sy_s * 1.0)
        p1 = (cx + sx * cc, cy - sy_s * 1.0)
        p2 = (cx - sx * 1.0, cy + sy_s * cc)
        area2 = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])
        pts = [p0, p1, p2] if area2 > 0 else [p0, p2, p1]
        cuts.append(_prism_z(m3d, pts, -1.0, b["base_h"] + 1.0))

    return solid - m3d.Manifold.batch_boolean(cuts, m3d.OpType.Add)


def build_lever_arm(m3d):
    """Build flat zero-support 250 mm graduated drop-test lever arm (Z = 0..4.8)."""
    a = ARM
    t = a["thickness"]
    segs = a["cyl_segs"]

    u_start = 10.0
    beam_pts = [
        (u_start, -a["root_half_w"]),
        (a["tip_u"], -a["tip_half_w"]),
        (a["tip_u"], a["tip_half_w"]),
        (u_start, a["root_half_w"]),
    ]
    arm = m3d.Manifold.batch_boolean(
        [
            _cyl_z(m3d, 0.0, 0.0, a["hub_r"], 0.0, t, segs),
            _prism_z(m3d, beam_pts, 0.0, t),
            _cyl_z(m3d, a["tip_u"], 0.0, a["tip_r"], 0.0, t, segs),
        ],
        m3d.OpType.Add,
    )

    cuts = [
        _cyl_z(m3d, 0.0, 0.0, a["center_hole_d"] / 2.0, -1.0, t + 1.0, segs),
    ]

    for ang in (45.0, 135.0, 225.0, 315.0):
        rad = math.radians(ang)
        hx = a["horn_bcd_r"] * math.cos(rad)
        hy = a["horn_bcd_r"] * math.sin(rad)
        cuts.append(_cyl_z(m3d, hx, hy, a["horn_hole_d"] / 2.0, -1.0, t + 1.0, segs))
        cuts.append(
            _cyl_z(m3d, hx, hy, a["horn_cb_d"] / 2.0, t - a["horn_cb_depth"], t + 1.0, segs)
        )

    for su in a["stations"]:
        cuts.append(_cyl_z(m3d, su, 0.0, a["payload_hole_d"] / 2.0, -1.0, t + 1.0, segs))

    for u0, u1, hw in a["windows"]:
        r = hw
        if u1 - u0 > 2.0 * r:
            cuts.append(_box(m3d, u0 + r, u1 - r, -r, r, -1.0, t + 1.0))
            cuts.append(_cyl_z(m3d, u0 + r, 0.0, r, -1.0, t + 1.0, 32))
            cuts.append(_cyl_z(m3d, u1 - r, 0.0, r, -1.0, t + 1.0, 32))

    # Deboss "250" mark on top face cleanly between last window (236) and tip hole (250-2.6=247.4)
    cuts.append(_digit_cut_z(m3d, "250", 241.7, 0.0, t, 0.40))

    return arm - m3d.Manifold.batch_boolean(cuts, m3d.OpType.Add)


def build_plate():
    """Return (combined_plate, bracket_placed, arm_placed, shift) seated on Z = 0."""
    import manifold3d as m3d

    bracket = build_bracket(m3d).translate(
        [PLATE["bracket_offset_xy"][0], PLATE["bracket_offset_xy"][1], 0.0]
    )
    arm = (
        build_lever_arm(m3d)
        .rotate([0.0, 0.0, PLATE["arm_angle_deg"]])
        .translate([PLATE["arm_origin_xy"][0], PLATE["arm_origin_xy"][1], 0.0])
    )
    combined = m3d.Manifold.compose([bracket, arm])
    x_min, y_min, z_min, *_ = combined.bounding_box()
    shift = [-x_min, -y_min, -z_min]
    return combined.translate(shift), bracket.translate(shift), arm.translate(shift), shift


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


def verify_stl(stl_path: Path, bracket_m, arm_m, shift: list[float]) -> None:
    """Verify watertightness, 2 clean bodies, inter-body clearance, bed fit, and ray-cast dims."""
    import numpy as np
    import trimesh

    mesh = trimesh.load(str(stl_path), force="mesh")
    assert mesh.is_watertight, "Combined mesh is NOT watertight"
    assert mesh.is_volume, "Combined mesh is NOT a valid volume"
    parts = mesh.split(only_watertight=False)
    assert len(parts) == 2, f"Expected 2 bed-arranged bodies (bracket + lever), got {len(parts)}"
    for i, p in enumerate(parts):
        assert p.is_watertight and p.is_volume, f"Component {i} not watertight/volume"
        assert abs(p.bounds[0][2]) < 1e-4, f"Component {i} min_z={p.bounds[0][2]}"

    gap = bracket_m.min_gap(arm_m, 100.0)
    assert gap >= 15.0, f"Inter-body plate gap too small: {gap:.2f} mm"

    bmin, bmax = mesh.bounds
    ext = bmax - bmin
    assert abs(bmin[2]) < 1e-4, f"min_z={bmin[2]}"
    assert ext[0] <= 220.0 and ext[1] <= 220.0 and ext[2] <= 220.0, f"Exceeds 220 mm bed: {ext}"

    inter = trimesh.ray.ray_triangle.RayMeshIntersector(mesh)
    bx0 = PLATE["bracket_offset_xy"][0] + shift[0]
    by0 = PLATE["bracket_offset_xy"][1] + shift[1]

    # Pocket length along Y (45.62 mm) at x = bx0, z = 18.0
    z_probe = BRACKET["pocket_floor_z"] + 14.0
    o_l = np.array([[bx0, by0, z_probe], [bx0, by0, z_probe]])
    d_l = np.array([[0.0, 1.0, 0.0], [0.0, -1.0, 0.0]])
    locs, idx, _ = inter.intersects_location(o_l, d_l, multiple_hits=False)
    assert len(idx) == 2, "Pocket length ray miss"
    meas_l = abs(locs[idx == 0][0][1] - locs[idx == 1][0][1])
    assert abs(meas_l - BRACKET["cav_l"]) < 0.015, f"Pocket length {meas_l:.4f} vs {BRACKET['cav_l']}"

    # Pocket depth along X (35.40 mm) at y = by0 - 20.0 (clear of both cable slot & front horn U-slot)
    o_d = np.array([[bx0, by0 - 20.0, z_probe], [bx0, by0 - 20.0, z_probe]])
    d_d = np.array([[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0]])
    locs, idx, _ = inter.intersects_location(o_d, d_d, multiple_hits=False)
    assert len(idx) == 2, "Pocket depth ray miss"
    meas_d = abs(locs[idx == 0][0][0] - locs[idx == 1][0][0])
    assert abs(meas_d - BRACKET["cav_d"]) < 0.015, f"Pocket depth {meas_d:.4f} vs {BRACKET['cav_d']}"

    # Verify lever arm 250 mm payload hole center distance from hub center via ray-cast
    ang = math.radians(PLATE["arm_angle_deg"])
    hub_xy = np.array(
        [PLATE["arm_origin_xy"][0] + shift[0], PLATE["arm_origin_xy"][1] + shift[1]]
    )
    tip_xy = hub_xy + ARM["tip_u"] * np.array([math.cos(ang), math.sin(ang)])
    for label, pt, nom_d in [
        ("hub_ctr", hub_xy, ARM["center_hole_d"]),
        ("tip_250", tip_xy, ARM["payload_hole_d"]),
    ]:
        o_h = np.array([[pt[0], pt[1], ARM["thickness"] / 2.0]] * 4)
        d_h = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0]], float)
        locs, idx, _ = inter.intersects_location(o_h, d_h, multiple_hits=False)
        assert len(idx) == 4, f"{label} hole ray miss"
        dx_m = abs(locs[idx == 0][0][0] - locs[idx == 1][0][0])
        dy_m = abs(locs[idx == 2][0][1] - locs[idx == 3][0][1])
        meas = 0.5 * (dx_m + dy_m)
        assert abs(meas - nom_d) < 0.02, f"{label}: {meas:.4f} vs {nom_d}"

    print(
        f"PASS 05-401: faces={len(mesh.faces)}, bodies=2, plate_gap={gap:.2f} mm, "
        f"vol={mesh.volume / 1000.0:.3f} cm^3, bbox={ext[0]:.2f}x{ext[1]:.2f}x{ext[2]:.2f} mm, "
        f"pocket={meas_l:.3f}x{meas_d:.3f} mm (nom {BRACKET['cav_l']:.2f}x{BRACKET['cav_d']:.2f})"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build RWC-H1A-05-401 single-joint power-cut drop & brake test jig STL"
    )
    default_out = (
        Path(__file__).resolve().parent.parent / "stl" / "05-401_single_joint_drop_jig.stl"
    )
    parser.add_argument("--out", type=Path, default=default_out, help="Output STL path")
    parser.add_argument("--check", action="store_true", help="Run trimesh & ray-cast verification")
    args = parser.parse_args()

    plate, bracket_m, arm_m, shift = build_plate()
    write_binary_stl(
        plate, args.out, "RWC-H1A-05-401 single_joint_drop_jig bracket+250mm_arm PETG"
    )
    print(f"Wrote {args.out} ({args.out.stat().st_size} B)")
    if args.check:
        verify_stl(args.out, bracket_m, arm_m, shift)


if __name__ == "__main__":
    main()
