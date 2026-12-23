"""RWC-H1A-05-412: Rear Torso Confirm Button & RGB Status LED Ring Bezel.

Standalone, zero-hardcoded-path procedural CAD generator (`manifold3d` +
`trimesh`) closing `STATUS-001 #12` (Confirm Button & Status LED Ring Mount):

  - Designed for a standard Phi 16 mm panel-mount illuminated momentary
    pushbutton with 5 V common-anode RGB status ring (directly matching
    `core-board-h` `J8` / `W09b` `GH1.25-6P`: Pin 1 `~CONFIRM` -> ESP32-S3
    GPIO47 active-low, Pin 2 `GND`, Pin 3 `+5V`, Pins 4-6 `LED_R/G/B_K` via
    low-side `2N7002` + `220/100/100 Ohm` on `TCA9535` `P1.4-P1.6`, supporting
    PR-001 amber-blink confirm-to-resume, solid-amber bench mode, blue 1 s
    pairing hold, red fault/E-STOP, and green ready indicators).
  - Mounts on the H1A rear torso backplate (Y_BK = -92.0, T_BK = 6.0 mm,
    recommended z ~ 545 mm, >= 40 mm below the red E-STOP mushroom at z = 616
    so operators never confuse Confirm with E-STOP).
  - Features (1 watertight body, printed flange-down on Z = 0, 0.00 g support,
    < 15 g PETG):
      * Anti-accidental-bump recessed shroud (Phi 32 mm outer collar, Phi 22 mm
        finger well, 9.5 mm guard depth with wide 38.7-deg LED-ring visibility
        bevel [Phi 26.8 mm rim] and -Y tactile blind-feel index notch).
      * Phi 16.30 mm switch bore with 15.10 mm anti-rotation D-flat in a 3.0 mm
        rigid mounting web (total stack with H1A 6.0 mm backplate = 9.0 mm <=
        standard M16x1.0 13-15 mm threaded barrel; rear backplate / bench panel
        provides >= Phi 24 mm hex locknut clearance behind the web).
      * Rounded 52 x 36 mm mounting flange with 2x M3 (Phi 3.40 mm) holes at
        42.0 mm horizontal pitch (completely clear of shroud fillet & M3 screw
        heads); every horizontal seat faces +Z -> 0.00 g support!

Usage:
    python3 -B confirm_button_mount.py [--out ../stl/05-412_confirm_button_bezel.stl] [--check]
"""

from __future__ import annotations

import argparse
import math
import struct
from pathlib import Path

CFG = {
    "flange_x": 52.0,         # Mounting flange width (2x M3 @ 42 mm pitch clears Phi 35.6 shroud base!)
    "flange_y": 36.0,         # Mounting flange height (encloses shroud + base fillet cleanly)
    "flange_r": 5.0,          # Corner radius of mounting flange
    "flange_h": 3.0,          # Rigid switch seating web + flange thickness (Z = 0..3.0)
    "shroud_od": 32.0,        # Outer shroud cylinder diameter
    "shroud_h": 12.5,         # Overall height -> 9.5 mm anti-bump finger recess depth
    "well_id": 22.0,          # Anti-bump finger recess diameter (clears Phi 18-19 mm button head)
    "well_bevel_d": 26.8,     # Wide 38.7-deg rim bevel for wide RGB ring visibility (0 support!)
    "sw_bore_d": 16.30,       # Phi 16 mm switch clearance bore
    "sw_dflat_across": 15.10,  # Anti-rotation D-flat width across flat
    "mnt_pitch_x": 42.0,      # 2x M3 mounting holes at x = +/-21.0 mm (clears shroud + M3 head!)
    "mnt_hole_d": 3.40,
    "cyl_segs": 64,
}


def _rounded_rect_pts(lx: float, ly: float, r: float, segs_corner: int = 12) -> list[tuple[float, float]]:
    hx = lx / 2.0 - r
    hy = ly / 2.0 - r
    pts = []
    corners = [(hx, hy, 0.0), (-hx, hy, 90.0), (-hx, -hy, 180.0), (hx, -hy, 270.0)]
    for cx, cy, a0 in corners:
        for i in range(segs_corner + 1):
            ang = math.radians(a0 + 90.0 * i / segs_corner)
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return pts


def _box(m3d, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def _cyl_z(m3d, x: float, y: float, r: float, z0: float, z1: float, segs: int = 64):
    return m3d.Manifold.cylinder(z1 - z0, r, r, circular_segments=segs).translate([x, y, z0])


def build_bezel_flange_down():
    """Build 05-412 flange-down zero-support confirm button shroud bezel (Z = 0..12.5 mm).

    Orientation: rear mounting face flat on Z = 0; anti-bump protective shroud
    rises upward to Z = 12.5 mm. Every horizontal seat faces +Z -> 0.00 g support!
    Compatible with both direct mounting onto H1A's 6.0 mm backplate (total clamp
    stack 3.0 + 6.0 = 9.0 mm within standard M16x1.0 13-15 mm barrel) and thin
    1-3 mm bench panels (M16 locknut tightens flush onto Z = 0 or behind panel).
    """
    import manifold3d as m3d

    c = CFG
    segs = c["cyl_segs"]
    fl_h = c["flange_h"]
    shroud_h = c["shroud_h"]

    flange_cs = m3d.CrossSection([_rounded_rect_pts(c["flange_x"], c["flange_y"], c["flange_r"])])
    flange = flange_cs.extrude(fl_h)

    # Outer protective shroud rising smoothly from flange (slight 6-deg draft for sleek look)
    shroud = m3d.Manifold.cylinder(
        shroud_h, c["shroud_od"] / 2.0 + 1.0, c["shroud_od"] / 2.0, circular_segments=segs
    )
    # 45-deg fillet ring at flange-to-shroud base (R=17.8 < flange_y/2=18.0 -> 100% supported on flange!)
    fillet_ring = m3d.Manifold.cylinder(
        1.8, c["shroud_od"] / 2.0 + 1.8, c["shroud_od"] / 2.0 + 0.6, circular_segments=segs
    ).translate([0.0, 0.0, fl_h - 0.1])

    outer = m3d.Manifold.batch_boolean([flange, shroud, fillet_ring], m3d.OpType.Add)

    # 1. Central Phi 16.30 mm switch bore with anti-rotation D-flat (15.10 mm across flat)
    r_sw = c["sw_bore_d"] / 2.0  # 8.15 mm
    # D-flat clipped at +X = 15.10 - 8.15 = +6.95 mm
    d_cut = _cyl_z(m3d, 0.0, 0.0, r_sw, -1.0, shroud_h + 2.0, segs) - _box(
        m3d, 6.95, r_sw + 2.0, -r_sw - 2.0, r_sw + 2.0, -2.0, shroud_h + 3.0
    )

    # 2. Front anti-bump finger recess (Z = fl_h = 3.0 upward to Z = shroud_h = 12.5 -> 100% FLAT +Z seat!)
    well_cyl = _cyl_z(m3d, 0.0, 0.0, c["well_id"] / 2.0, fl_h, shroud_h + 1.0, segs)
    # Wide 38.7-deg top visibility chamfer (Z = 9.6..12.6, Phi 22.0 -> Phi 26.8) for wide RGB ring visibility
    well_bevel = m3d.Manifold.cylinder(
        3.0, c["well_id"] / 2.0, c["well_bevel_d"] / 2.0, circular_segments=segs
    ).translate([0.0, 0.0, shroud_h - 2.9])

    # 3. 2x M3 mounting holes at x = +/-21.0 mm (42.0 mm pitch) through flange
    mnt_l = _cyl_z(m3d, -c["mnt_pitch_x"] / 2.0, 0.0, c["mnt_hole_d"] / 2.0, -1.0, fl_h + 3.0, segs)
    mnt_r = _cyl_z(m3d, c["mnt_pitch_x"] / 2.0, 0.0, c["mnt_hole_d"] / 2.0, -1.0, fl_h + 3.0, segs)

    # 4. Small indexing orientation notch at -Y top shroud edge (tactile blind-feel index + drainage)
    tactile_notch = _box(m3d, -2.0, 2.0, -c["shroud_od"] / 2.0 - 2.0, -c["well_id"] / 2.0 + 1.0, shroud_h - 1.4, shroud_h + 1.0)

    cuts = m3d.Manifold.batch_boolean(
        [d_cut, well_cyl, well_bevel, mnt_l, mnt_r, tactile_notch], m3d.OpType.Add
    )
    result = outer - cuts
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
    """Verify watertightness, single body, Z=0 seating, and ray-cast bore/M3 dimensions."""
    import numpy as np
    import trimesh

    mesh = trimesh.load(str(stl_path), force="mesh")
    assert mesh.is_watertight, "05-412: NOT watertight"
    assert mesh.is_volume, "05-412: NOT a valid volume"
    parts = mesh.split(only_watertight=False)
    assert len(parts) == 1, f"05-412: expected 1 body, got {len(parts)}"
    bmin, bmax = mesh.bounds
    assert abs(bmin[2]) < 1e-4, f"05-412: min_z={bmin[2]} != 0"
    ext = bmax - bmin
    assert all(e <= 220.0 for e in ext), f"05-412: exceeds 220 mm bed ({ext})"

    # Ray-cast Phi 16.30 mm bore along Y and D-flat along X at z = 1.5 mm
    cx, cy = (bmin[0] + bmax[0]) / 2.0, (bmin[1] + bmax[1]) / 2.0
    inter = trimesh.ray.ray_triangle.RayMeshIntersector(mesh)
    origins = np.array([[cx, cy, 1.5]] * 4)
    dirs = np.array([[0, 1, 0], [0, -1, 0], [1, 0, 0], [-1, 0, 0]], float)
    locs, idx, _ = inter.intersects_location(origins, dirs, multiple_hits=False)
    assert len(idx) == 4, "05-412 bore ray miss"
    bore_y = abs(locs[idx == 0][0][1] - locs[idx == 1][0][1])
    dflat_x = abs(locs[idx == 2][0][0] - locs[idx == 3][0][0])
    assert abs(bore_y - CFG["sw_bore_d"]) < 0.02, f"bore_y={bore_y:.4f} vs {CFG['sw_bore_d']}"
    assert abs(dflat_x - 15.10) < 0.02, f"dflat_x={dflat_x:.4f} vs 15.10"

    print(
        f"PASS 05-412: faces={len(mesh.faces)}, vol={mesh.volume / 1000.0:.3f} cm^3, "
        f"bbox={ext[0]:.2f}x{ext[1]:.2f}x{ext[2]:.2f} mm, bore={bore_y:.3f} mm, dflat={dflat_x:.3f} mm"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build RWC-H1A-05-412 confirm button shroud bezel")
    default_out = Path(__file__).resolve().parent.parent / "stl" / "05-412_confirm_button_bezel.stl"
    parser.add_argument("--out", type=Path, default=default_out, help="Output STL path")
    parser.add_argument("--check", action="store_true", help="Run trimesh & ray-cast verification")
    args = parser.parse_args()

    solid = build_bezel_flange_down()
    write_binary_stl(
        solid, args.out, "RWC-H1A-05-412 confirm_button_bezel Phi16_RGB_shroud PETG"
    )
    print(f"Wrote {args.out} ({args.out.stat().st_size} B)")
    if args.check:
        verify_stl(args.out)


if __name__ == "__main__":
    main()
