#!/usr/bin/env python3
"""Pure-stdlib parametric watertight binary STL compiler for RWC Mill-0 structural parts.

Deterministically compiles all 4 clean-room desktop CNC structural parts from
`hardware/mill-0/mill0_spec.json` into `--out-dir` using a strictly 2-manifold 3D
rectilinear solid mesh builder (zero T-junctions, zero non-manifold edges, zero
degenerate triangles, positive signed volume):
  1. `mill0_spindle_clamp_52mm.stl` — Split 52mm BLDC spindle clamp block (74x68x26 mm)
  2. `mill0_z_carrier_plate.stl`    — Z-axis carriage & anti-backlash nut plate (72x90x14 mm)
  3. `mill0_gantry_side_plate.stl`  — Reinforced triangular X-gantry upright side plate (110x130x14 mm)
  4. `mill0_spoilboard_clamp.stl`   — Low-profile T-slot spoilboard toe clamp (56x22x16 mm)

Emits `mill0_artifacts_manifest.json` formatted strictly as `rwap.catalog.v1`
(`representation_class: "physical_truth"`, `truth_layer: "stl_3d_cad"`,
`verification_state: "DESIGN_CAD"`).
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
from collections import Counter
from collections.abc import Callable
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_SPEC_PATH = HERE / "mill0_spec.json"

Vec3 = tuple[float, float, float]
Tri = tuple[int, int, int]

MATERIAL_DENSITY_G_CM3: dict[str, float] = {
    "6061-T6": 2.70,
    "PETG-CF": 1.32,
    "PETG": 1.27,
    "ABS": 1.04,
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


def build_rectilinear_solid(
    xs: list[float],
    ys: list[float],
    zs: list[float],
    is_solid: Callable[[float, float, float], bool],
) -> tuple[list[Vec3], list[Tri]]:
    """Build a strictly watertight 2-manifold triangle mesh from a 3D rectilinear grid.

    Adjacent cells share exact `(ix, iy, iz)` vertices with zero T-junctions.
    Every exposed boundary face is emitted with right-handed outward CCW winding.
    """
    xs_s = sorted({round(v, 4) for v in xs})
    ys_s = sorted({round(v, 4) for v in ys})
    zs_s = sorted({round(v, 4) for v in zs})
    nx, ny, nz = len(xs_s) - 1, len(ys_s) - 1, len(zs_s) - 1
    if nx <= 0 or ny <= 0 or nz <= 0:
        raise ValueError("Grid axes must each have at least 2 distinct coordinates")

    occ: list[list[list[bool]]] = [
        [
            [
                bool(
                    is_solid(
                        0.5 * (xs_s[ix] + xs_s[ix + 1]),
                        0.5 * (ys_s[iy] + ys_s[iy + 1]),
                        0.5 * (zs_s[iz] + zs_s[iz + 1]),
                    )
                )
                for iz in range(nz)
            ]
            for iy in range(ny)
        ]
        for ix in range(nx)
    ]

    vert_index: dict[tuple[int, int, int], int] = {}
    vertices: list[Vec3] = []

    def vid(i: int, j: int, k: int) -> int:
        key = (i, j, k)
        idx = vert_index.get(key)
        if idx is None:
            idx = len(vertices)
            vertices.append((xs_s[i], ys_s[j], zs_s[k]))
            vert_index[key] = idx
        return idx

    triangles: list[Tri] = []

    def add_quad(v0: int, v1: int, v2: int, v3: int) -> None:
        triangles.append((v0, v1, v2))
        triangles.append((v0, v2, v3))

    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                if not occ[ix][iy][iz]:
                    continue
                # -X face (outward normal -1, 0, 0)
                if ix == 0 or not occ[ix - 1][iy][iz]:
                    add_quad(
                        vid(ix, iy, iz),
                        vid(ix, iy, iz + 1),
                        vid(ix, iy + 1, iz + 1),
                        vid(ix, iy + 1, iz),
                    )
                # +X face (outward normal +1, 0, 0)
                if ix == nx - 1 or not occ[ix + 1][iy][iz]:
                    add_quad(
                        vid(ix + 1, iy, iz),
                        vid(ix + 1, iy + 1, iz),
                        vid(ix + 1, iy + 1, iz + 1),
                        vid(ix + 1, iy, iz + 1),
                    )
                # -Y face (outward normal 0, -1, 0)
                if iy == 0 or not occ[ix][iy - 1][iz]:
                    add_quad(
                        vid(ix, iy, iz),
                        vid(ix + 1, iy, iz),
                        vid(ix + 1, iy, iz + 1),
                        vid(ix, iy, iz + 1),
                    )
                # +Y face (outward normal 0, +1, 0)
                if iy == ny - 1 or not occ[ix][iy + 1][iz]:
                    add_quad(
                        vid(ix, iy + 1, iz),
                        vid(ix, iy + 1, iz + 1),
                        vid(ix + 1, iy + 1, iz + 1),
                        vid(ix + 1, iy + 1, iz),
                    )
                # -Z face (outward normal 0, 0, -1)
                if iz == 0 or not occ[ix][iy][iz - 1]:
                    add_quad(
                        vid(ix, iy, iz),
                        vid(ix, iy + 1, iz),
                        vid(ix + 1, iy + 1, iz),
                        vid(ix + 1, iy, iz),
                    )
                # +Z face (outward normal 0, 0, +1)
                if iz == nz - 1 or not occ[ix][iy][iz + 1]:
                    add_quad(
                        vid(ix, iy, iz + 1),
                        vid(ix + 1, iy, iz + 1),
                        vid(ix + 1, iy + 1, iz + 1),
                        vid(ix, iy + 1, iz + 1),
                    )

    return vertices, triangles


def verify_watertight_manifold(
    vertices: list[Vec3],
    triangles: list[Tri],
    *,
    material: str = "6061-T6",
) -> dict[str, Any]:
    """Verify strict 2-manifold watertightness, non-degenerate triangles, bbox, and volume."""
    if not vertices or not triangles:
        return {
            "watertight": False,
            "non_manifold_directed_edges": 0,
            "degenerate_triangles": 0,
            "vertex_count": len(vertices),
            "triangle_count": len(triangles),
            "volume_cm3": 0.0,
            "estimated_mass_g": 0.0,
            "estimated_mass_alu_6061_g": 0.0,
            "estimated_mass_petg_cf_g": 0.0,
            "bounds_mm": [0.0, 0.0, 0.0],
        }

    directed_edges: Counter[tuple[int, int]] = Counter()
    signed_vol_6 = 0.0
    degenerate_count = 0

    xs = [v[0] for v in vertices]
    ys = [v[1] for v in vertices]
    zs = [v[2] for v in vertices]

    for a, b, c in triangles:
        directed_edges[(a, b)] += 1
        directed_edges[(b, c)] += 1
        directed_edges[(c, a)] += 1
        va, vb, vc = vertices[a], vertices[b], vertices[c]
        ux, uy, uz = vb[0] - va[0], vb[1] - va[1], vb[2] - va[2]
        wx, wy, wz = vc[0] - va[0], vc[1] - va[1], vc[2] - va[2]
        cx = uy * wz - uz * wy
        cy = uz * wx - ux * wz
        cz = ux * wy - uy * wx
        if math.sqrt(cx * cx + cy * cy + cz * cz) <= 1e-9:
            degenerate_count += 1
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
    density = MATERIAL_DENSITY_G_CM3.get(material.upper(), 2.70)
    bounds_mm = [
        round(max(xs) - min(xs), 4),
        round(max(ys) - min(ys), 4),
        round(max(zs) - min(zs), 4),
    ]
    return {
        "watertight": bad_edges == 0 and degenerate_count == 0 and volume_mm3 > 0.0,
        "non_manifold_directed_edges": bad_edges,
        "degenerate_triangles": degenerate_count,
        "vertex_count": len(vertices),
        "triangle_count": len(triangles),
        "volume_cm3": round(volume_cm3, 3),
        "estimated_mass_g": round(volume_cm3 * density, 2),
        "estimated_mass_alu_6061_g": round(volume_cm3 * MATERIAL_DENSITY_G_CM3["6061-T6"], 2),
        "estimated_mass_petg_cf_g": round(volume_cm3 * MATERIAL_DENSITY_G_CM3["PETG-CF"] * 0.72, 2),
        "bounds_mm": bounds_mm,
    }


def write_binary_stl(
    path: pathlib.Path,
    vertices: list[Vec3],
    triangles: list[Tri],
    header_text: str,
) -> bytes:
    """Serialize mesh to deterministic IEEE-754 little-endian binary STL."""
    safe_header = header_text.encode("ascii", errors="ignore")[:80]
    if safe_header.lower().startswith(b"solid"):
        safe_header = b"RWC " + safe_header[:76]
    header = safe_header.ljust(80, b" ")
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
                nx,
                ny,
                nz,
                va[0],
                va[1],
                va[2],
                vb[0],
                vb[1],
                vb[2],
                vc[0],
                vc[1],
                vc[2],
                0,
            )
        )
    data = b"".join(chunks)
    _atomic_write_bytes(path, data)
    return data


def _build_spindle_clamp_52mm() -> tuple[list[Vec3], list[Tri]]:
    """Split 52mm BLDC spindle clamp block with pinch-bolt ears & MGN12/Z-carrier backplate (74x68x26 mm)."""
    cx, cy = 37.0, 34.0
    r_in = 26.0  # 52.0 mm spindle bore
    r_out = 31.0  # 62.0 mm OD clamp ring

    # Symmetric radial grid lines around (cx, cy) for smooth circular bore and outer collar
    radial_offsets = [1.5, 4.5, 8.5, 12.0, 15.5, 18.5, 21.5, 24.0, 26.0, 28.5, 31.0]
    xs_set: set[float] = {
        0.0,
        2.4,
        4.3,
        9.7,
        11.6,
        25.0,
        28.5,
        35.5,
        38.5,
        45.5,
        49.0,
        62.4,
        64.3,
        69.7,
        71.6,
        74.0,
    }
    ys_set: set[float] = {
        0.0,
        6.0,
        10.0,
        56.0,
        58.1,
        59.8,
        65.2,
        66.9,
        68.0,
    }
    for d in radial_offsets:
        if 0.0 <= cx - d <= 74.0:
            xs_set.add(round(cx - d, 4))
        if 0.0 <= cx + d <= 74.0:
            xs_set.add(round(cx + d, 4))
        if 0.0 <= cy - d <= 68.0:
            ys_set.add(round(cy - d, 4))
        if 0.0 <= cy + d <= 68.0:
            ys_set.add(round(cy + d, 4))

    xs = sorted(xs_set)
    ys = sorted(ys_set)
    zs = [0.0, 2.4, 4.3, 9.7, 11.6, 14.4, 16.3, 21.7, 23.6, 26.0]

    def solid(x: float, y: float, z: float) -> bool:
        dx = x - cx
        dy = y - cy
        dist_sq = dx * dx + dy * dy

        # 1) Rear MGN12 / Z-carrier mounting backplate (74x10x26 mm)
        in_backplate = 0.0 < x < 74.0 and 0.0 < y < 10.0
        # 2) Circular 62mm OD spindle clamp collar
        in_ring = dist_sq < (r_out * r_out)
        # 3) Reinforced front pinch-bolt clamping ears extending to Y=68.0 mm
        in_ears = 25.0 < x < 49.0 and 56.0 < y < 68.0

        if not (in_backplate or in_ring or in_ears):
            return False

        # Subtract central 52.0mm BLDC spindle bore (R=26.0mm)
        if dist_sq < (r_in * r_in):
            return False

        # Subtract 3.0mm front split clamping kerf (X=35.5..38.5, Y > 56.0)
        if 35.5 < x < 38.5 and y > 56.0:
            return False

        # Subtract 4x M5 backplate mounting bores (5.4mm) & front counterbores (9.2mm) at X=7 & 67, Z=7 & 19
        for bx in (7.0, 67.0):
            for bz in (7.0, 19.0):
                if 0.0 < y < 10.0 and abs(x - bx) < 2.7 and abs(z - bz) < 2.7:
                    return False
                if 6.0 < y < 10.0 and abs(x - bx) < 4.6 and abs(z - bz) < 4.6:
                    return False

        # Subtract 2x horizontal M5 pinch-bolt bores across both ears (Y=62.5, Z=7 & 19)
        for bz in (7.0, 19.0):
            if 25.0 < x < 49.0 and abs(y - 62.5) < 2.7 and abs(z - bz) < 2.7:
                return False
            # Outer socket-head / hex-nut clamping recesses on left/right ear faces
            if (25.0 < x < 28.5 or 45.5 < x < 49.0) and abs(y - 62.5) < 4.4 and abs(z - bz) < 4.4:
                return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


def _build_z_carrier_plate() -> tuple[list[Vec3], list[Tri]]:
    """Z-axis carriage plate with anti-backlash nut pocket & dual MGN12H grids (72x90x14 mm)."""
    xs = sorted(
        {
            0.0,
            3.3,
            8.7,
            14.0,
            21.0,
            23.0,
            24.0,
            24.3,
            25.3,
            27.7,
            28.7,
            29.0,
            30.6,
            34.3,
            37.7,
            41.4,
            43.0,
            43.3,
            44.3,
            46.7,
            47.7,
            48.0,
            49.0,
            51.0,
            58.0,
            63.3,
            68.7,
            72.0,
        }
    )
    ys = sorted(
        {
            0.0,
            3.0,
            4.3,
            7.7,
            8.0,
            9.0,
            13.3,
            18.7,
            23.0,
            24.3,
            25.3,
            27.7,
            29.0,
            30.7,
            33.0,
            34.3,
            37.7,
            39.6,
            43.3,
            46.7,
            50.4,
            52.3,
            55.7,
            57.0,
            59.3,
            61.0,
            62.3,
            64.7,
            65.7,
            67.0,
            71.3,
            76.7,
            81.0,
            82.0,
            82.3,
            85.7,
            87.0,
            90.0,
        }
    )
    zs = [0.0, 1.5, 5.5, 7.0, 10.0, 14.0]

    # Dual HIWIN MGN12H 20.0x20.0mm bolt patterns (lower block centered at Y=16, upper at Y=74)
    mgn_bolts = (
        (26.0, 6.0),
        (46.0, 6.0),
        (26.0, 26.0),
        (46.0, 26.0),
        (26.0, 64.0),
        (46.0, 64.0),
        (26.0, 84.0),
        (46.0, 84.0),
    )
    # 4x M3 anti-backlash nut flange holes on 18.0mm BCD around center (36.0, 45.0)
    nut_flange_bolts = (
        (27.0, 45.0),
        (45.0, 45.0),
        (36.0, 36.0),
        (36.0, 54.0),
    )
    # 8x M5 spindle-clamp mounting holes (60.0mm X spacing, twin 12.0mm Y pairs matching 52mm clamp)
    clamp_bolts = (
        (6.0, 16.0),
        (66.0, 16.0),
        (6.0, 28.0),
        (66.0, 28.0),
        (6.0, 62.0),
        (66.0, 62.0),
        (6.0, 74.0),
        (66.0, 74.0),
    )

    def solid(x: float, y: float, z: float) -> bool:
        # Base 10.0mm carriage plate
        in_base = 0.0 < z < 10.0
        # Raised 4.0mm front stiffening rails & spindle clamp mounting pads (Z=10..14)
        in_front_rails = 10.0 < z < 14.0 and (
            x < 14.0 or x > 58.0 or y < 8.0 or y > 82.0
        )
        if not (in_base or in_front_rails):
            return False

        # Rear MGN12H carriage block registration channels (1.5mm deep, 30mm wide x 26mm tall)
        if 0.0 < z < 1.5 and 21.0 < x < 51.0 and ((3.0 < y < 29.0) or (61.0 < y < 87.0)):
            return False

        # Central rear recessed 24.0x24.0mm T8/SFU1204 anti-backlash nut pocket (5.5mm deep)
        if 0.0 < z < 5.5 and 24.0 < x < 48.0 and 33.0 < y < 57.0:
            return False

        # Central leadscrew neck clearance through-bore (10.8x10.8mm)
        if 30.6 < x < 41.4 and 39.6 < y < 50.4 and z < 10.0:
            return False

        # 4x M3 anti-backlash nut flange through-holes (3.4mm)
        for bx, by in nut_flange_bolts:
            if abs(x - bx) < 1.7 and abs(y - by) < 1.7 and z < 10.0:
                return False

        # 8x MGN12H M3 through-holes (3.4mm) and front counterbores (6.0mm)
        for bx, by in mgn_bolts:
            if abs(x - bx) < 1.7 and abs(y - by) < 1.7:
                return False
            if abs(x - bx) < 3.0 and abs(y - by) < 3.0 and z > 7.0:
                return False

        # 8x M5 spindle clamp mounting through-holes (5.4mm)
        for bx, by in clamp_bolts:
            if abs(x - bx) < 2.7 and abs(y - by) < 2.7:
                return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


def _build_gantry_side_plate() -> tuple[list[Vec3], list[Tri]]:
    """Reinforced triangular X-gantry upright side plate with 2040 bolt bosses (110x130x14 mm)."""
    xs = sorted(
        {
            0.0,
            6.0,
            12.0,
            15.4,
            17.3,
            18.0,
            22.7,
            24.0,
            24.6,
            30.0,
            34.4,
            36.0,
            36.3,
            40.0,
            41.7,
            43.6,
            50.4,
            52.3,
            54.4,
            56.3,
            57.7,
            59.6,
            60.0,
            61.7,
            62.0,
            63.6,
            71.0,
            74.0,
            80.0,
            83.0,
            85.4,
            87.3,
            89.0,
            92.0,
            92.7,
            94.6,
            101.0,
            110.0,
        }
    )
    ys = sorted(
        {
            0.0,
            5.4,
            7.3,
            12.7,
            14.6,
            25.4,
            27.3,
            32.7,
            34.6,
            40.0,
            52.0,
            64.0,
            76.0,
            86.0,
            93.4,
            95.3,
            100.7,
            102.6,
            113.4,
            115.3,
            120.7,
            122.6,
            130.0,
        }
    )
    zs = [0.0, 3.0, 9.0, 11.0, 14.0]

    # 6x M5 base mounting bolts on 2040 T-slot rail (20.0mm vertical pitch)
    base_bolts = (
        (20.0, 10.0),
        (20.0, 30.0),
        (55.0, 10.0),
        (55.0, 30.0),
        (90.0, 10.0),
        (90.0, 30.0),
    )
    # 4x M5 fixed X-gantry 2040 beam end-mounting bolts (20x20mm grid)
    gantry_bolts = (
        (39.0, 98.0),
        (59.0, 98.0),
        (39.0, 118.0),
        (59.0, 118.0),
    )

    def _x_bounds_at_y(y: float) -> tuple[float, float]:
        """Monotone stepped triangular upright profile tapering from 110mm base to 50mm gantry head."""
        if y < 40.0:
            return (0.0, 110.0)
        if y < 52.0:
            return (6.0, 101.0)
        if y < 64.0:
            return (12.0, 92.0)
        if y < 76.0:
            return (18.0, 83.0)
        return (24.0, 74.0)

    def solid(x: float, y: float, z: float) -> bool:
        x_lo, x_hi = _x_bounds_at_y(y)
        if not (x_lo < x < x_hi):
            return False

        # Full 14.0mm thickness across 2040 base foot, upper gantry beam head, and outer 12mm perimeter ribs
        in_foot_or_head = (y < 40.0) or (y > 86.0)
        in_perimeter_rib = (x < x_lo + 12.0) or (x > x_hi - 12.0)
        in_center_web = 3.0 < z < 11.0

        if not (in_foot_or_head or in_perimeter_rib or in_center_web):
            return False

        # Central truss lightening & stepper/limit cable-routing window (40..60 x 52..76)
        if 40.0 < x < 60.0 and 52.0 < y < 76.0:
            return False

        # Subtract 6x M5 2040 base-rail bores (5.4mm) and counterbores (9.2mm on Z=9..14)
        for bx, by in base_bolts:
            if abs(x - bx) < 2.7 and abs(y - by) < 2.7:
                return False
            if abs(x - bx) < 4.6 and abs(y - by) < 4.6 and z > 9.0:
                return False

        # Subtract 4x M5 2040 X-gantry beam end-mount bores (5.4mm) and counterbores (9.2mm)
        for bx, by in gantry_bolts:
            if abs(x - bx) < 2.7 and abs(y - by) < 2.7:
                return False
            if abs(x - bx) < 4.6 and abs(y - by) < 4.6 and z > 9.0:
                return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


def _build_spoilboard_clamp() -> tuple[list[Vec3], list[Tri]]:
    """Low-profile T-slot MDF/aluminum workholding toe clamp (56x22x16 mm)."""
    xs = [0.0, 6.0, 12.0, 14.0, 16.0, 38.0, 40.0, 42.0, 46.0, 52.0, 56.0]
    ys = [0.0, 4.5, 7.7, 8.0, 14.0, 14.3, 17.5, 22.0]
    zs = [0.0, 4.0, 6.0, 11.0, 13.5, 14.0, 16.0]

    def solid(x: float, y: float, z: float) -> bool:
        # 1) Low-profile stepped clamping toe biting PCB/6061-T6 workpieces
        in_toe_tip = 0.0 < x < 6.0 and 4.0 < z < 11.0
        in_toe_neck = 6.0 < x < 12.0 and 6.0 < z < 14.0
        # 2) Main slotted clamping beam
        in_beam = 12.0 < x < 42.0 and 6.0 < z < 16.0
        # 3) Rear spoilboard fulcrum heel resting on Z=0
        in_heel = 42.0 < x < 56.0 and 0.0 < z < 16.0

        if not (in_toe_tip or in_toe_neck or in_beam or in_heel):
            return False

        # Elongated M6 T-slot bolt channel (6.6mm wide x 22.0mm travel)
        if 16.0 < x < 38.0 and 7.7 < y < 14.3:
            return False

        # Recessed top M6 washer channel so bolt head sits low-profile below Z=16.0
        if 14.0 < x < 40.0 and 4.5 < y < 17.5 and z > 13.5:
            return False

        # Rear M6 height-leveling fulcrum screw bore (6.0mm)
        if 46.0 < x < 52.0 and 8.0 < y < 14.0:
            return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


PART_BUILDERS: dict[str, Callable[[], tuple[list[Vec3], list[Tri]]]] = {
    "mill0_spindle_clamp_52mm": _build_spindle_clamp_52mm,
    "mill0_z_carrier_plate": _build_z_carrier_plate,
    "mill0_gantry_side_plate": _build_gantry_side_plate,
    "mill0_spoilboard_clamp": _build_spoilboard_clamp,
}


def compile_mill0_parts(
    out_dir: pathlib.Path,
    *,
    spec_path: pathlib.Path = DEFAULT_SPEC_PATH,
) -> dict[str, Any]:
    """Compile all 4 RWC Mill-0 structural parts to binary STLs + rwap.catalog.v1 manifest."""
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    parts_spec = spec.get("printable_or_machinable_parts")
    if not isinstance(parts_spec, list) or len(parts_spec) != 4:
        raise ValueError("mill0_spec.json must define exactly 4 printable_or_machinable_parts")

    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[dict[str, Any]] = []
    machine_id = str(spec["machine_id"])
    spec_version = str(spec["version"])
    generated_at = str(spec.get("spec_release_utc", "2026-12-30T00:00:00Z"))

    for part in parts_spec:
        artifact_id = str(part["artifact_id"])
        filename = str(part["filename"])
        material = str(part["material"])
        expected_dims = [float(v) for v in part["dimensions_mm"]]
        builder = PART_BUILDERS.get(artifact_id)
        if builder is None:
            raise ValueError(f"Unknown Mill-0 part artifact_id: {artifact_id}")

        vertices, triangles = builder()
        mesh = verify_watertight_manifold(vertices, triangles, material=material)
        if not mesh["watertight"]:
            raise RuntimeError(f"Part {artifact_id} failed watertight manifold check: {mesh}")
        for idx, (got, exp) in enumerate(zip(mesh["bounds_mm"], expected_dims, strict=True)):
            if abs(got - exp) > 1e-3:
                raise RuntimeError(
                    f"Part {artifact_id} axis {idx} mismatch: got {got}mm, expected {exp}mm"
                )

        stl_path = out_dir / filename
        stl_bytes = write_binary_stl(
            stl_path,
            vertices,
            triangles,
            f"RealWorldClaw Mill-0 CAD {artifact_id} v{spec_version} (mm, watertight)",
        )
        digest = hashlib.sha256(stl_bytes).hexdigest()

        artifacts.append(
            {
                "schema": "rwap.physical_artifact.v1",
                "artifact_id": artifact_id,
                "display_name": str(part["display_name"]),
                "representation_class": "physical_truth",
                "truth_layer": "stl_3d_cad",
                "is_non_physical_metaphor": False,
                "verification_state": "DESIGN_CAD",
                "filename": filename,
                "content_type": "model/stl",
                "bytes": len(stl_bytes),
                "sha256": digest,
                "bounds_mm": mesh["bounds_mm"],
                "triangle_count": mesh["triangle_count"],
                "vertex_count": mesh["vertex_count"],
                "watertight": True,
                "non_manifold_directed_edges": mesh["non_manifold_directed_edges"],
                "volume_cm3": mesh["volume_cm3"],
                "estimated_mass_g": mesh["estimated_mass_g"],
                "estimated_mass_alu_6061_g": mesh["estimated_mass_alu_6061_g"],
                "estimated_mass_petg_cf_g": mesh["estimated_mass_petg_cf_g"],
                "material": material,
                "bootstrap_printable_material": str(part.get("bootstrap_printable_material", "PETG")),
                "quantity_per_machine": int(part["quantity_per_machine"]),
                "mating_tolerance_mm": float(part["mating_tolerance_mm"]),
                "provenance": {
                    "source": "hardware/mill-0/mill0_spec.json",
                    "generator": "hardware/mill-0/compile_mill0_parts.py",
                    "generator_version": spec_version,
                    "node_id": machine_id,
                    "watertight": True,
                    "work_order_id": None,
                    "metrology_evidence_sha256": None,
                },
            }
        )

    manifest: dict[str, Any] = {
        "ok": True,
        "schema": "rwap.catalog.v1",
        "catalog_id": "rwc-mill0-structural-cad",
        "machine_id": machine_id,
        "spec_version": spec_version,
        "generated_at": generated_at,
        "artifacts": artifacts,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _atomic_write_bytes(out_dir / "mill0_artifacts_manifest.json", manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile watertight binary STLs and rwap.catalog.v1 manifest for RWC Mill-0."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        required=True,
        help="Output directory for STL files and mill0_artifacts_manifest.json",
    )
    parser.add_argument(
        "--spec",
        type=pathlib.Path,
        default=DEFAULT_SPEC_PATH,
        help="Path to mill0_spec.json",
    )
    args = parser.parse_args(argv)
    manifest = compile_mill0_parts(args.out_dir, spec_path=args.spec)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
