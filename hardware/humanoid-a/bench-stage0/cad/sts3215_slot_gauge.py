"""RWC-H1A-04-504: K1 STS3215/STS3250 Servo Slot & Mounting-Ear Tolerance Gauge.

Standalone, zero-hardcoded-path procedural CAD generator (`manifold3d` +
`trimesh`) for the Stage-0 Zero-PCB Bench kit. Catches desktop FDM XY shrinkage
traps (e.g., Bambu P1S / Creality K1C where a nominal 24.72 mm STS3215 body
jams in tight pockets) BEFORE committing 507 h to full H1A printing.

Features (1 watertight solid, flat Z=0 base, 0.00 g support, < 20 g PETG, < 1 h):
  - Four independent open-top, open-side U-slots above a rigid 1.4 mm floor
    (eliminating both jaw splay and first-layer elephant's foot):
      +0.15 mm -> 24.87 mm (debossed "15")
      +0.25 mm -> 24.97 mm (debossed "25")
      +0.35 mm -> 25.07 mm (debossed "35")
      +0.45 mm -> 25.17 mm (debossed "45")
    against nominal ST3215 / STS3250 body width W = 24.72 mm (h1_base.py SV).
  - R1.1 mm inner corner dog-bone reliefs so 0.4 mm nozzle corner filleting
    never falsely pinches the servo body edges.
  - Integrated +X mounting-ear & horn boss gauge wing (Z = 0..4.0 mm):
      * 4x M2 horn bolt-circle pattern (Phi 2.20 mm @ R6.0, 45/135/225/315 deg)
        + Phi 6.20 mm center shaft pilot (matches ST3215 Phi 19.2 round horn).
      * M2 / M2.5 mounting-ear holes:
          Phi 1.65 mm (M2 PA self-tap pilot, F24),
          Phi 2.20 mm (M2 through / M2.5 PA pilot, F06/F30),
          2x Phi 2.70 mm @ 10.0 mm pitch (M2.5 ear through-holes),
          Phi 3.15 mm (M2.5x4 heat-set insert bore, A52i/F28).

Usage:
    python3 -B sts3215_slot_gauge.py [--out ../stl/04-504_sts3215_slot_gauge.stl] [--check]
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

# Four stepped total clearances on servo body width (mm)
SLOT_CLEARANCES = (0.15, 0.25, 0.35, 0.45)

# Compact coupon geometry (all mm, Z=0 print bed; < 10 g PETG, < 1 h print)
CFG = {
    "floor_h": 1.4,       # Rigid floor removes elephant's foot & jaw splay
    "pocket_h": 5.0,      # 25 layers @ 0.2 mm LH -> total slot height 6.4 mm (< 1 h even at 4p/30%)
    "slot_depth": 10.5,   # Engagement depth along Y for square body insertion
    "wall_outer": 2.8,    # Left/right outer wall thickness
    "wall_mid": 3.2,      # Wall between left & right slots
    "spine_y": 6.2,       # Center spine carrying 7-segment debossed labels
    "dogbone_r": 1.1,     # Corner relief radius at slot inner corners
    "wing_w": 17.0,       # +X mounting-ear & horn gauge wing width
    "wing_h": 4.0,        # Wing height (matches M2.5x4 heat-set insert length)
    "horn_bcd_r": 6.0,    # ST3215 round horn M2 bolt-circle radius
    "horn_hole_d": 2.20,  # M2 clearance (F06)
    "horn_ctr_d": 6.20,   # Horn center screw / spline access pilot
    "ear_holes": (
        # (dx_from_wing_x0, y, diameter_mm, tag)
        (3.8, -11.0, 1.65, "M2_PA"),
        (9.0, -11.0, 2.20, "M2_CLR"),
        (14.0, -11.0, 3.15, "M25_INS"),
        (3.8, 11.0, 2.70, "M25_EAR_A"),
        (13.8, 11.0, 2.70, "M25_EAR_B"),  # 10.0 mm pitch M2.5 mounting ear pair
    ),
    "label_depth": 0.40,  # 2 layers @ 0.2 mm LH
    "corner_chamfer": 1.2,
    "cyl_segs": 64,
}

# Deterministic 7-segment numerals (zero font dependency, 0.55 mm stroke for 0.4 mm nozzle)
_SEG7 = {
    "1": ("b", "c"),
    "2": ("a", "b", "g", "e", "d"),
    "3": ("a", "b", "g", "c", "d"),
    "4": ("f", "g", "b", "c"),
    "5": ("a", "f", "g", "c", "d"),
}


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 64):
    return m3d.Manifold.cylinder(z1 - z0, r, r, circular_segments=segs).translate([x, y, z0])


def _prism_z(m3d, pts: list[tuple[float, float]], z0: float, z1: float):
    return m3d.CrossSection([pts]).extrude(z1 - z0).translate([0.0, 0.0, z0])


def _digit_cut(m3d, text: str, cx: float, cy: float, z_top: float, depth: float):
    """Build union of 7-segment deboss boxes centered at (cx, cy)."""
    w, h, t, gap = 2.0, 3.2, 0.55, 0.70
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


def slot_layout() -> dict:
    """Compute deterministic slot coordinates and overall coupon dimensions."""
    w_left = max(SERVO_W + SLOT_CLEARANCES[0], SERVO_W + SLOT_CLEARANCES[2])
    w_right = max(SERVO_W + SLOT_CLEARANCES[1], SERVO_W + SLOT_CLEARANCES[3])
    wo, wm = CFG["wall_outer"], CFG["wall_mid"]
    half_y = CFG["spine_y"] / 2.0 + CFG["slot_depth"]
    slot_block_x = wo + w_left + wm + w_right + wo
    total_x = slot_block_x + CFG["wing_w"]
    total_y = 2.0 * half_y
    total_z = CFG["floor_h"] + CFG["pocket_h"]

    cx_l = wo + w_left / 2.0
    cx_r = wo + w_left + wm + w_right / 2.0
    slots = [
        {
            "label": "15",
            "clearance": 0.15,
            "width": round(SERVO_W + 0.15, 3),
            "cx": cx_l,
            "side": +1,
            "y_in": CFG["spine_y"] / 2.0,
            "y_out": half_y,
        },
        {
            "label": "25",
            "clearance": 0.25,
            "width": round(SERVO_W + 0.25, 3),
            "cx": cx_r,
            "side": +1,
            "y_in": CFG["spine_y"] / 2.0,
            "y_out": half_y,
        },
        {
            "label": "35",
            "clearance": 0.35,
            "width": round(SERVO_W + 0.35, 3),
            "cx": cx_l,
            "side": -1,
            "y_in": -CFG["spine_y"] / 2.0,
            "y_out": -half_y,
        },
        {
            "label": "45",
            "clearance": 0.45,
            "width": round(SERVO_W + 0.45, 3),
            "cx": cx_r,
            "side": -1,
            "y_in": -CFG["spine_y"] / 2.0,
            "y_out": -half_y,
        },
    ]
    return {
        "slot_block_x": slot_block_x,
        "total_x": total_x,
        "total_y": total_y,
        "half_y": half_y,
        "total_z": total_z,
        "slots": slots,
        "wing_x0": slot_block_x,
        "horn_cx": slot_block_x + CFG["wing_w"] / 2.0,
        "horn_cy": 0.0,
    }


def build_manifold():
    """Return a single watertight Manifold resting on Z = 0."""
    import manifold3d as m3d

    lay = slot_layout()
    sbx = lay["slot_block_x"]
    hy = lay["half_y"]
    tz = lay["total_z"]
    fh = CFG["floor_h"]
    wh = CFG["wing_h"]
    tx = lay["total_x"]
    segs = CFG["cyl_segs"]

    body = _box(m3d, 0.0, sbx, -hy, hy, 0.0, tz) + _box(m3d, sbx - 1.0, tx, -hy, hy, 0.0, wh)

    cc = CFG["corner_chamfer"]
    cuts = []
    for cx, cy in ((0.0, -hy), (0.0, hy), (tx, -hy), (tx, hy)):
        sx = 1.0 if cx == 0.0 else -1.0
        sy = 1.0 if cy == -hy else -1.0
        p0 = (cx - sx * 1.0, cy - sy * 1.0)
        p1 = (cx + sx * cc, cy - sy * 1.0)
        p2 = (cx - sx * 1.0, cy + sy * cc)
        area2 = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])
        pts = [p0, p1, p2] if area2 > 0 else [p0, p2, p1]
        cuts.append(_prism_z(m3d, pts, -1.0, tz + 1.0))

    dr = CFG["dogbone_r"]
    for sl in lay["slots"]:
        hw = sl["width"] / 2.0
        x0 = sl["cx"] - hw
        x1 = sl["cx"] + hw
        if sl["side"] > 0:
            y0, y1 = sl["y_in"], sl["y_out"] + 2.0
            y_corner = sl["y_in"]
        else:
            y0, y1 = sl["y_out"] - 2.0, sl["y_in"]
            y_corner = sl["y_in"]
        cuts.append(_box(m3d, x0, x1, y0, y1, fh, tz + 1.0))
        for dx_sign in (-1.0, 1.0):
            bx_c = sl["cx"] + dx_sign * (hw - dr * 0.45)
            by_c = y_corner - sl["side"] * (dr * 0.45)
            cuts.append(_cyl(m3d, bx_c, by_c, dr, fh, tz + 1.0, segs=32))
        for dx_sign in (-1.0, 1.0):
            mx = sl["cx"] + dx_sign * hw
            my = sl["y_out"]
            p0 = (mx - dx_sign * 0.5, my + sl["side"] * 0.8)
            p1 = (mx + dx_sign * 0.8, my + sl["side"] * 0.8)
            p2 = (mx + dx_sign * 0.8, my - sl["side"] * 0.5)
            area2 = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])
            pts = [p0, p1, p2] if area2 > 0 else [p0, p2, p1]
            cuts.append(_prism_z(m3d, pts, fh, tz + 1.0))
        ly = sl["side"] * 1.15
        lx = sl["cx"] + (-5.0 if sl["side"] > 0 else 5.0)
        cuts.append(_digit_cut(m3d, sl["label"], lx, ly, tz, CFG["label_depth"]))

    hcx, hcy = lay["horn_cx"], lay["horn_cy"]
    cuts.append(_cyl(m3d, hcx, hcy, CFG["horn_ctr_d"] / 2.0, -1.0, wh + 1.0, segs=segs))
    for ang in (45.0, 135.0, 225.0, 315.0):
        rad = math.radians(ang)
        hx = hcx + CFG["horn_bcd_r"] * math.cos(rad)
        hy_p = hcy + CFG["horn_bcd_r"] * math.sin(rad)
        cuts.append(_cyl(m3d, hx, hy_p, CFG["horn_hole_d"] / 2.0, -1.0, wh + 1.0, segs=segs))

    wx0 = lay["wing_x0"]
    for dx, ey, diam, _tag in CFG["ear_holes"]:
        cuts.append(_cyl(m3d, wx0 + dx, ey, diam / 2.0, -1.0, wh + 1.0, segs=segs))

    result = body - m3d.Manifold.batch_boolean(cuts, m3d.OpType.Add)
    x_min, y_min, z_min, *_ = result.bounding_box()
    return result.translate([-x_min, -y_min, -z_min])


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


def verify_stl(stl_path: Path) -> None:
    """Verify watertightness, single body, bounding box, and ray-cast slot widths/holes."""
    import numpy as np
    import trimesh

    mesh = trimesh.load(str(stl_path), force="mesh")
    assert mesh.is_watertight, "Mesh is NOT watertight"
    assert mesh.is_volume, "Mesh is NOT a valid volume"
    parts = mesh.split(only_watertight=False)
    assert len(parts) == 1, f"Expected 1 body, got {len(parts)}"
    bmin, bmax = mesh.bounds
    assert abs(bmin[2]) < 1e-4, f"min_z={bmin[2]} != 0.0"
    ext = bmax - bmin
    assert all(e <= 220.0 for e in ext), f"Exceeds 220 mm bed: {ext}"

    lay = slot_layout()
    y_shift = lay["half_y"]
    inter = trimesh.ray.ray_triangle.RayMeshIntersector(mesh)
    z_mid = CFG["floor_h"] + CFG["pocket_h"] / 2.0
    max_err = 0.0
    for sl in lay["slots"]:
        y_probe = sl["y_in"] + sl["side"] * (CFG["slot_depth"] / 2.0) + y_shift
        origins = np.array([[sl["cx"], y_probe, z_mid], [sl["cx"], y_probe, z_mid]])
        dirs = np.array([[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0]])
        locs, idx_ray, _ = inter.intersects_location(origins, dirs, multiple_hits=False)
        assert len(idx_ray) == 2, f"Slot {sl['label']} ray miss"
        d_pos = abs(locs[idx_ray == 0][0][0] - sl["cx"])
        d_neg = abs(locs[idx_ray == 1][0][0] - sl["cx"])
        meas = d_pos + d_neg
        err = abs(meas - sl["width"])
        max_err = max(max_err, err)
        print(
            f"  slot +{sl['clearance']:.2f} ({sl['label']}): "
            f"measured={meas:.4f} mm vs nominal={sl['width']:.3f} mm (err={err:.4f} mm)"
        )
        assert err < 0.015, f"Slot {sl['label']} width error {err:.4f} mm"

    z_wing = CFG["wing_h"] / 2.0
    wx0 = lay["wing_x0"]
    hole_checks = [
        (lay["horn_cx"], lay["horn_cy"] + y_shift, CFG["horn_ctr_d"], "horn_ctr"),
    ] + [
        (
            lay["horn_cx"] + CFG["horn_bcd_r"] * math.cos(math.radians(a)),
            lay["horn_cy"] + CFG["horn_bcd_r"] * math.sin(math.radians(a)) + y_shift,
            CFG["horn_hole_d"],
            f"horn_m2_{int(a)}",
        )
        for a in (45.0, 135.0, 225.0, 315.0)
    ] + [(wx0 + dx, ey + y_shift, d, tag) for dx, ey, d, tag in CFG["ear_holes"]]

    for hx, hy_p, nom_d, tag in hole_checks:
        origins = np.array([[hx, hy_p, z_wing]] * 4)
        dirs = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0]], float)
        locs, idx_ray, _ = inter.intersects_location(origins, dirs, multiple_hits=False)
        assert len(idx_ray) == 4, f"Hole {tag} ray miss"
        dx_m = abs(locs[idx_ray == 0][0][0] - locs[idx_ray == 1][0][0])
        dy_m = abs(locs[idx_ray == 2][0][1] - locs[idx_ray == 3][0][1])
        meas = 0.5 * (dx_m + dy_m)
        err = abs(meas - nom_d)
        max_err = max(max_err, err)
        assert err < 0.015, f"Hole {tag}: {meas:.4f} vs {nom_d:.3f}"

    print(
        f"PASS 04-504: faces={len(mesh.faces)}, vol={mesh.volume / 1000.0:.3f} cm^3, "
        f"bbox={ext[0]:.2f}x{ext[1]:.2f}x{ext[2]:.2f} mm, max_ray_err={max_err:.4f} mm"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build RWC-H1A-04-504 STS3215 slot gauge STL")
    default_out = Path(__file__).resolve().parent.parent / "stl" / "04-504_sts3215_slot_gauge.stl"
    parser.add_argument("--out", type=Path, default=default_out, help="Output STL path")
    parser.add_argument("--check", action="store_true", help="Run trimesh ray-cast verification")
    args = parser.parse_args()

    solid = build_manifold()
    write_binary_stl(
        solid, args.out, "RWC-H1A-04-504 sts3215_slot_gauge +0.15/+0.25/+0.35/+0.45mm PETG"
    )
    print(f"Wrote {args.out} ({args.out.stat().st_size} B)")
    if args.check:
        verify_stl(args.out)


if __name__ == "__main__":
    main()
