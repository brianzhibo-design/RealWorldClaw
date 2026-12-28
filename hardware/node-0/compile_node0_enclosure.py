#!/usr/bin/env python3
"""Pure-stdlib parametric watertight STL + 3MF mesh compiler for RWC Node-0 Enclosure.

Compiles a slicer-ready, manifold-verified (`every edge shared by 2 opposite-winding
triangles`, positive volume, zero non-manifold seams) 3D-printable shell for the
`RWC Node-0` 1-DOF smart bus-servo & ESP32-S3 controller module:
  - Nominal envelope from `hardware/node-0/node0_spec.json` (`64.0 x 46.0 x 28.0 mm`)
  - Stepped internal electronics & servo bay (`2.8 mm` perimeter walls, `3.0 mm` base floor)
  - Four raised corner M2.5 PCB mounting standoffs (`+5.0 mm` above internal floor)
  - Open USB-C / servo harness pass-through notch on the `-X` end wall
  - Live `PRINTER_CALIBRATION.json` per-axis shrinkage compensation (`outer_xy_mm`,
    `inner_hole_mm`, `z_mm`, clamped to +/-0.60 mm safety bound)
  - Exports BOTH binary `.stl` AND OPC ZIP `.3mf` (`unit="millimeter"`) ready for
    Bambu Studio, PrusaSlicer, or OrcaSlicer with zero external dependencies.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pathlib
import secrets
import struct
import sys
import zipfile
from collections import Counter
from typing import Any
from xml.sax.saxutils import escape as xml_escape

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
MAX_CAL_OFFSET_MM = 0.60

Vec3 = tuple[float, float, float]
Tri = tuple[int, int, int]


def load_calibration_offsets(
    cal_file: pathlib.Path | None,
    *,
    printer_model: str = "Bambu Lab P2S",
    material: str = "PLA",
    nozzle_mm: float = 0.4,
) -> dict[str, Any]:
    """Read measured shrinkage offsets from PRINTER_CALIBRATION.json with safety clamps."""
    key = f"{printer_model.strip()} | {material.strip()} | {nozzle_mm:g}mm"
    if cal_file is None or not cal_file.is_file() or cal_file.is_symlink():
        return {"calibrated": False, "profile_key": key, "offsets_mm": {"outer_xy_mm": 0.0, "inner_hole_mm": 0.0, "z_mm": 0.0}}
    doc = json.loads(cal_file.read_text(encoding="utf-8"))
    prof = (doc.get("profiles") or {}).get(key) if isinstance(doc, dict) else None
    if not isinstance(prof, dict):
        return {"calibrated": False, "profile_key": key, "offsets_mm": {"outer_xy_mm": 0.0, "inner_hole_mm": 0.0, "z_mm": 0.0}}
    raw_off = prof.get("recommended_cad_offset_mm")
    if not isinstance(raw_off, dict):
        raw_off = {}
    offsets = {"outer_xy_mm": 0.0, "inner_hole_mm": 0.0, "z_mm": 0.0}
    for axis in ("outer_xy_mm", "inner_hole_mm", "z_mm"):
        if axis in raw_off:
            raw_v = raw_off[axis]
            if isinstance(raw_v, bool) or not isinstance(raw_v, (int, float)):
                raise ValueError(f"Calibration offset {axis} must be numeric")
            val = float(raw_v)
            if not math.isfinite(val) or abs(val) > MAX_CAL_OFFSET_MM:
                raise ValueError(f"Calibration offset {axis}={val}mm exceeds +/-{MAX_CAL_OFFSET_MM}mm bound")
            offsets[axis] = round(val, 4)
    return {"calibrated": True, "profile_key": key, "offsets_mm": offsets}


def build_voxel_heightfield_solid(
    xs: list[float],
    ys: list[float],
    z_top: list[list[float]],
) -> tuple[list[Vec3], list[Tri]]:
    """Build a strictly watertight 2-manifold triangle mesh from a stepped XY heightfield solid on Z=0.

    Every non-zero cell `(ix, iy)` spans `[xs[ix], xs[ix+1]] x [ys[iy], ys[iy+1]] x [0, z_top[ix][iy]]`.
    Shared grid vertices across neighboring steps guarantee watertight edge pairing with zero T-junctions.
    """
    nx = len(xs) - 1
    ny = len(ys) - 1

    # Use the global sorted set of Z levels so every vertical wall shares identical Z-slices at every pillar.
    global_zs = sorted({0.0} | {round(h, 6) for row in z_top for h in row if h > 0.0})

    vert_index: dict[tuple[int, int, float], int] = {}
    vertices: list[Vec3] = []

    def vid(i: int, j: int, z: float) -> int:
        zr = round(z, 6)
        k = (i, j, zr)
        idx = vert_index.get(k)
        if idx is None:
            idx = len(vertices)
            vertices.append((round(xs[i], 6), round(ys[j], 6), zr))
            vert_index[k] = idx
        return idx

    triangles: list[Tri] = []

    def add_quad(v0: int, v1: int, v2: int, v3: int) -> None:
        # CCW quad -> two CCW triangles
        triangles.append((v0, v1, v2))
        triangles.append((v0, v2, v3))

    # 1) Top (+Z) and Bottom (-Z) faces for every occupied cell
    for ix in range(nx):
        for iy in range(ny):
            h = round(z_top[ix][iy], 6)
            if h <= 0.0:
                continue
            # Bottom face at z = 0 (outward normal -Z: clockwise when viewed from +Z)
            b00 = vid(ix, iy, 0.0)
            b10 = vid(ix + 1, iy, 0.0)
            b11 = vid(ix + 1, iy + 1, 0.0)
            b01 = vid(ix, iy + 1, 0.0)
            add_quad(b00, b01, b11, b10)

            # Top face at z = h (outward normal +Z: CCW when viewed from +Z)
            t00 = vid(ix, iy, h)
            t10 = vid(ix + 1, iy, h)
            t11 = vid(ix + 1, iy + 1, h)
            t01 = vid(ix, iy + 1, h)
            add_quad(t00, t10, t11, t01)

    # 2) Vertical walls along X-gridlines (faces perpendicular to X, normal +X or -X)
    for i in range(nx + 1):
        for iy in range(ny):
            h_left = round(z_top[i - 1][iy], 6) if i > 0 else 0.0
            h_right = round(z_top[i][iy], 6) if i < nx else 0.0
            if abs(h_left - h_right) < 1e-9:
                continue
            z_lo = min(h_left, h_right)
            z_hi = max(h_left, h_right)
            splits = [z for z in global_zs if z_lo - 1e-9 <= z <= z_hi + 1e-9]
            for s in range(len(splits) - 1):
                za, zb = splits[s], splits[s + 1]
                if zb - za < 1e-9:
                    continue
                p00 = vid(i, iy, za)
                p01 = vid(i, iy + 1, za)
                p11 = vid(i, iy + 1, zb)
                p10 = vid(i, iy, zb)
                if h_left > h_right:
                    # Solid on -X side -> outward normal +X
                    add_quad(p00, p01, p11, p10)
                else:
                    # Solid on +X side -> outward normal -X
                    add_quad(p00, p10, p11, p01)

    # 3) Vertical walls along Y-gridlines (faces perpendicular to Y, normal +Y or -Y)
    for ix in range(nx):
        for j in range(ny + 1):
            h_front = round(z_top[ix][j - 1], 6) if j > 0 else 0.0
            h_back = round(z_top[ix][j], 6) if j < ny else 0.0
            if abs(h_front - h_back) < 1e-9:
                continue
            z_lo = min(h_front, h_back)
            z_hi = max(h_front, h_back)
            splits = [z for z in global_zs if z_lo - 1e-9 <= z <= z_hi + 1e-9]
            for s in range(len(splits) - 1):
                za, zb = splits[s], splits[s + 1]
                if zb - za < 1e-9:
                    continue
                p00 = vid(ix, j, za)
                p10 = vid(ix + 1, j, za)
                p11 = vid(ix + 1, j, zb)
                p01 = vid(ix, j, zb)
                if h_front > h_back:
                    # Solid on -Y side -> outward normal +Y
                    add_quad(p00, p01, p11, p10)
                else:
                    # Solid on +Y side -> outward normal -Y
                    add_quad(p00, p10, p11, p01)

    return vertices, triangles


def verify_watertight_manifold(vertices: list[Vec3], triangles: list[Tri]) -> dict[str, Any]:
    """Verify 2-manifold watertightness, consistent outward winding, bbox, and volume."""
    if not vertices or not triangles:
        return {
            "watertight": False,
            "non_manifold_directed_edges": 0,
            "vertex_count": len(vertices),
            "triangle_count": len(triangles),
            "volume_cm3": 0.0,
            "estimated_pla_mass_g": 0.0,
            "bbox_mm": [0.0, 0.0, 0.0],
        }
    directed_edges: Counter[tuple[int, int]] = Counter()
    signed_vol_6 = 0.0

    xs = [v[0] for v in vertices]
    ys = [v[1] for v in vertices]
    zs = [v[2] for v in vertices]

    for a, b, c in triangles:
        directed_edges[(a, b)] += 1
        directed_edges[(b, c)] += 1
        directed_edges[(c, a)] += 1
        va, vb, vc = vertices[a], vertices[b], vertices[c]
        signed_vol_6 += (
            va[0] * (vb[1] * vc[2] - vb[2] * vc[1])
            + va[1] * (vb[2] * vc[0] - vb[0] * vc[2])
            + va[2] * (vb[0] * vc[1] - vb[1] * vc[0])
        )

    bad_edges = 0
    for (u, v), cnt in directed_edges.items():
        if cnt != 1 or directed_edges.get((v, u), 0) != 1:
            bad_edges += 1

    volume_mm3 = signed_vol_6 / 6.0
    volume_cm3 = volume_mm3 / 1000.0
    bbox_mm = [
        round(max(xs) - min(xs), 4),
        round(max(ys) - min(ys), 4),
        round(max(zs) - min(zs), 4),
    ]
    return {
        "watertight": bad_edges == 0 and volume_mm3 > 0.0,
        "non_manifold_directed_edges": bad_edges,
        "vertex_count": len(vertices),
        "triangle_count": len(triangles),
        "volume_cm3": round(volume_cm3, 3),
        "estimated_pla_mass_g": round(volume_cm3 * 1.24, 2),
        "bbox_mm": bbox_mm,
    }


def _atomic_write_bytes(path: pathlib.Path, data: bytes) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{secrets.token_hex(4)}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(tmp), flags, 0o644)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def write_binary_stl(path: pathlib.Path, vertices: list[Vec3], triangles: list[Tri], header_text: str) -> bytes:
    header = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b" ")
    chunks = [header, struct.pack("<I", len(triangles))]
    for a, b, c in triangles:
        va, vb, vc = vertices[a], vertices[b], vertices[c]
        ux, uy, uz = vb[0] - va[0], vb[1] - va[1], vb[2] - va[2]
        wx, wy, wz = vc[0] - va[0], vc[1] - va[1], vc[2] - va[2]
        nx = uy * wz - uz * wy
        ny = uz * wx - ux * wz
        nz = ux * wy - uy * wx
        norm = math.sqrt(nx * nx + ny * ny + nz * nz)
        if norm > 1e-12:
            nx, ny, nz = nx / norm, ny / norm, nz / norm
        else:
            nx, ny, nz = 0.0, 0.0, 0.0
        chunks.append(
            struct.pack(
                "<12fH",
                nx, ny, nz,
                va[0], va[1], va[2],
                vb[0], vb[1], vb[2],
                vc[0], vc[1], vc[2],
                0,
            )
        )
    data = b"".join(chunks)
    _atomic_write_bytes(path, data)
    return data


def write_3mf(path: pathlib.Path, vertices: list[Vec3], triangles: list[Tri], *, title: str) -> bytes:
    """Write a standards-compliant OPC ZIP `.3mf` archive (unit=millimeter)."""
    safe_title = xml_escape(str(title or "RWC Enclosure"))
    v_lines = [f'          <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}" />' for x, y, z in vertices]
    t_lines = [f'          <triangle v1="{a}" v2="{b}" v3="{c}" />' for a, b, c in triangles]
    model_xml = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">',
            f'  <metadata name="Title">{safe_title}</metadata>',
            '  <metadata name="Designer">RealWorldClaw Node-0 Compiler</metadata>',
            "  <resources>",
            '    <object id="1" type="model">',
            "      <mesh>",
            "        <vertices>",
            *v_lines,
            "        </vertices>",
            "        <triangles>",
            *t_lines,
            "        </triangles>",
            "      </mesh>",
            "    </object>",
            "  </resources>",
            "  <build>",
            '    <item objectid="1" />',
            "  </build>",
            "</model>",
        ]
    )
    content_types_xml = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
            '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml" />',
            '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml" />',
            "</Types>",
        ]
    )
    rels_xml = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
            '  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" />',
            "</Relationships>",
        ]
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("3D/3dmodel.model", model_xml)
    return path.read_bytes()


def compile_node0_enclosure(
    out_dir: pathlib.Path,
    *,
    calibration_file: pathlib.Path | None = None,
    printer_model: str = "Bambu Lab P2S",
    material: str = "PLA",
) -> dict[str, Any]:
    """Compile calibrated watertight STL + 3MF for RWC Node-0 64x46x28mm enclosure."""
    spec = json.loads((HERE / "node0_spec.json").read_text(encoding="utf-8"))
    nom_x, nom_y, nom_z = (float(v) for v in spec["enclosure"]["dimensions_mm"])
    cal = load_calibration_offsets(calibration_file, printer_model=printer_model, material=material)
    off = cal["offsets_mm"]

    # Apply shrinkage compensation to outer envelope and calibrated center pilot through-hole
    outer_x = round(nom_x + off["outer_xy_mm"], 3)
    outer_y = round(nom_y + off["outer_xy_mm"], 3)
    outer_z = round(nom_z + off["z_mm"], 3)
    wall = 2.8
    floor_z = round(3.0 + off["z_mm"] * 0.25, 3)
    standoff_z = round(floor_z + 5.0, 3)
    standoff_w = 5.0
    usb_notch_z = round(floor_z + 10.0, 3)
    usb_y0 = round(outer_y / 2.0 - 7.0 - off["inner_hole_mm"] * 0.5, 3)
    usb_y1 = round(outer_y / 2.0 + 7.0 + off["inner_hole_mm"] * 0.5, 3)

    # Calibrated center pilot through-hole matching node0_spec.json critical_pilot_hole_nominal_mm
    pilot_nom = float(spec["enclosure"].get("critical_pilot_hole_nominal_mm", 6.2))
    pilot_comp = round(pilot_nom + off["inner_hole_mm"], 3)
    pilot_x0 = round(outer_x / 2.0 - pilot_comp / 2.0, 3)
    pilot_x1 = round(outer_x / 2.0 + pilot_comp / 2.0, 3)
    pilot_y0 = round(outer_y / 2.0 - pilot_comp / 2.0, 3)
    pilot_y1 = round(outer_y / 2.0 + pilot_comp / 2.0, 3)

    # Exact rectilinear partition grid along X and Y (includes center pilot aperture!)
    xs = sorted(
        {
            0.0,
            wall,
            round(wall + standoff_w, 3),
            pilot_x0,
            pilot_x1,
            round(outer_x - wall - standoff_w, 3),
            round(outer_x - wall, 3),
            outer_x,
        }
    )
    ys = sorted(
        {
            0.0,
            wall,
            round(wall + standoff_w, 3),
            usb_y0,
            pilot_y0,
            pilot_y1,
            usb_y1,
            round(outer_y - wall - standoff_w, 3),
            round(outer_y - wall, 3),
            outer_y,
        }
    )

    nx, ny = len(xs) - 1, len(ys) - 1
    z_top: list[list[float]] = [[floor_z for _ in range(ny)] for _ in range(nx)]

    for ix in range(nx):
        cx = 0.5 * (xs[ix] + xs[ix + 1])
        for iy in range(ny):
            cy = 0.5 * (ys[iy] + ys[iy + 1])
            on_x_wall = cx < wall or cx > outer_x - wall
            on_y_wall = cy < wall or cy > outer_y - wall
            if on_x_wall or on_y_wall:
                # USB-C + harness pass-through cutout on -X end wall
                if cx < wall and usb_y0 < cy < usb_y1:
                    z_top[ix][iy] = usb_notch_z
                else:
                    z_top[ix][iy] = outer_z
            elif pilot_x0 < cx < pilot_x1 and pilot_y0 < cy < pilot_y1:
                # Calibrated center pilot through-hole (z = 0.0 -> true open aperture through floor)
                z_top[ix][iy] = 0.0
            else:
                # Four corner M2.5 PCB mounting standoffs
                near_x_corner = cx < wall + standoff_w or cx > outer_x - wall - standoff_w
                near_y_corner = cy < wall + standoff_w or cy > outer_y - wall - standoff_w
                if near_x_corner and near_y_corner:
                    z_top[ix][iy] = standoff_z
                else:
                    z_top[ix][iy] = floor_z

    vertices, triangles = build_voxel_heightfield_solid(xs, ys, z_top)
    mesh_check = verify_watertight_manifold(vertices, triangles)
    if not mesh_check["watertight"]:
        raise RuntimeError(f"Generated Node-0 enclosure mesh failed watertight check: {mesh_check}")

    out_dir.mkdir(parents=True, exist_ok=True)
    stl_path = out_dir / "rwc_node0_enclosure.stl"
    mf3_path = out_dir / "rwc_node0_enclosure.3mf"
    stl_bytes = write_binary_stl(stl_path, vertices, triangles, "RealWorldClaw Node-0 Calibrated Enclosure v0.1")
    mf3_bytes = write_3mf(mf3_path, vertices, triangles, title="RWC Node-0 Enclosure v0.1")

    report = {
        "ok": True,
        "node_id": spec["node_id"],
        "nominal_mm": [nom_x, nom_y, nom_z],
        "compensated_mm": [outer_x, outer_y, outer_z],
        "pilot_hole_aperture_mm": [round(pilot_x1 - pilot_x0, 3), round(pilot_y1 - pilot_y0, 3)],
        "calibration": cal,
        "mesh": mesh_check,
        "artifacts": {
            "stl": {"filename": stl_path.name, "bytes": len(stl_bytes), "sha256": hashlib.sha256(stl_bytes).hexdigest()},
            "3mf": {"filename": mf3_path.name, "bytes": len(mf3_bytes), "sha256": hashlib.sha256(mf3_bytes).hexdigest()},
        },
    }
    _atomic_write_bytes(out_dir / "compile_report.json", (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile calibrated watertight STL + 3MF for RWC Node-0 enclosure.")
    parser.add_argument("--out-dir", type=pathlib.Path, required=True, help="Directory to write STL, 3MF & compile_report.json")
    parser.add_argument("--calibration-file", type=pathlib.Path, default=None, help="Optional PRINTER_CALIBRATION.json path")
    parser.add_argument("--printer", default="Bambu Lab P2S")
    parser.add_argument("--material", default="PLA")
    args = parser.parse_args(argv)
    report = compile_node0_enclosure(
        args.out_dir,
        calibration_file=args.calibration_file,
        printer_model=args.printer,
        material=args.material,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
