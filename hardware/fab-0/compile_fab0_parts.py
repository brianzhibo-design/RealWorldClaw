#!/usr/bin/env python3
"""Pure-stdlib parametric watertight binary STL compiler for RWC Fab-0 structural organs.

Deterministically compiles all 4 self-replicating printable CoreXY printer parts from
`hardware/fab-0/fab0_spec.json` into `--out-dir` using a strictly 2-manifold 3D
rectilinear solid mesh builder (zero T-junctions, zero non-manifold edges, zero
degenerate triangles, positive signed volume):
  1. `fab0_corner_gusset_2020.stl` — 2020 frame reinforced corner bracket (42x42x20 mm)
  2. `fab0_xy_motor_mount.stl`     — NEMA-17 CoreXY motor mount plate (62x58x18 mm)
  3. `fab0_mgn12_carriage.stl`     — MGN12H X-carriage adapter (46x38x16 mm)
  4. `fab0_spool_arm.stl`          — Cantilever 1kg spool holder arm (110x34x26 mm)

Emits `fab0_artifacts_manifest.json` formatted strictly as `rwap.catalog.v1`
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
from typing import Any, Callable

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_SPEC_PATH = HERE / "fab0_spec.json"

Vec3 = tuple[float, float, float]
Tri = tuple[int, int, int]

MATERIAL_DENSITY_G_CM3: dict[str, float] = {
    "PETG": 1.27,
    "ABS": 1.04,
    "ASA": 1.07,
    "PLA": 1.24,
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
    material: str = "PETG",
    effective_infill_factor: float = 0.65,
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
    density = MATERIAL_DENSITY_G_CM3.get(material.upper(), 1.24)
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
        "estimated_mass_g": round(volume_cm3 * density * effective_infill_factor, 2),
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


def _build_corner_gusset_2020() -> tuple[list[Vec3], list[Tri]]:
    """2020 frame reinforced corner gusset with T-slot tabs and M5 bosses (42x42x20 mm)."""
    axis = [
        0.0,
        1.6,
        9.6,
        12.0,
        15.5,
        17.3,
        22.7,
        24.5,
        29.5,
        31.3,
        36.7,
        38.5,
        42.0,
    ]
    zs = [0.0, 3.6, 7.1, 7.3, 12.7, 12.9, 16.4, 20.0]

    def solid(x: float, y: float, z: float) -> bool:
        # Main L-frame arms seated against perpendicular 2020 extrusions
        in_x_arm = 1.6 < x < 42.0 and 1.6 < y < 9.6
        in_y_arm = 1.6 < x < 9.6 and 1.6 < y < 42.0
        # 2020 T-slot alignment tabs (5.8mm tall in Z, placed cleanly between M5 bolts)
        in_x_tab = (
            0.0 < y < 1.6
            and 7.1 < z < 12.9
            and ((12.0 < x < 15.5) or (24.5 < x < 29.5))
        )
        in_y_tab = (
            0.0 < x < 1.6
            and 7.1 < z < 12.9
            and ((12.0 < y < 15.5) or (24.5 < y < 29.5))
        )
        # Raised M5 mounting bosses on inner arm faces
        in_x_boss = (
            9.6 < y < 12.0
            and 3.6 < z < 16.4
            and ((15.5 < x < 24.5) or (29.5 < x < 38.5))
        )
        in_y_boss = (
            9.6 < x < 12.0
            and 3.6 < z < 16.4
            and ((15.5 < y < 24.5) or (29.5 < y < 38.5))
        )
        # Monotone top & bottom triangular gusset webs (leaves center open for M5 hex key)
        in_web = (
            x > 1.6
            and y > 1.6
            and (x + y) < 42.0
            and (z < 3.6 or z > 16.4)
        )
        filled = in_x_arm or in_y_arm or in_x_tab or in_y_tab or in_x_boss or in_y_boss or in_web
        if not filled:
            return False

        # Subtract 4x M5 through-bolt clearance bores (5.4mm)
        in_x_bolt = (
            1.6 < y < 12.0
            and 7.3 < z < 12.7
            and ((17.3 < x < 22.7) or (31.3 < x < 36.7))
        )
        in_y_bolt = (
            1.6 < x < 12.0
            and 7.3 < z < 12.7
            and ((17.3 < y < 22.7) or (31.3 < y < 36.7))
        )
        return not (in_x_bolt or in_y_bolt)

    return build_rectilinear_solid(axis, axis, zs, solid)


def _build_xy_motor_mount() -> tuple[list[Vec3], list[Tri]]:
    """NEMA-17 CoreXY motor mount plate with 31mm bolt recess & 22mm pilot bore (62x58x18 mm)."""
    cx, cy = 31.0, 34.0
    xs = [
        0.0,
        6.0,
        8.3,
        9.7,
        12.4,
        13.7,
        13.8,
        17.2,
        18.6,
        19.9,
        20.0,
        23.1,
        38.9,
        42.0,
        42.1,
        43.4,
        44.8,
        48.2,
        48.3,
        49.6,
        52.3,
        53.7,
        56.0,
        62.0,
    ]
    ys = [
        0.0,
        1.6,
        10.0,
        12.7,
        15.4,
        16.8,
        20.2,
        21.6,
        22.9,
        26.1,
        34.0,
        41.9,
        45.1,
        46.4,
        47.8,
        50.0,
        51.2,
        52.6,
        55.3,
        58.0,
    ]
    zs = [0.0, 1.5, 5.5, 6.1, 6.3, 9.0, 11.7, 11.9, 13.5, 18.0]

    bolt_centers = (
        (cx - 15.5, cy - 15.5),
        (cx + 15.5, cy - 15.5),
        (cx - 15.5, cy + 15.5),
        (cx + 15.5, cy + 15.5),
    )

    def solid(x: float, y: float, z: float) -> bool:
        # 2020 alignment tab on -Y face
        in_tab = 0.0 < y < 1.6 and 20.0 < x < 42.0 and 6.1 < z < 11.9
        # Vertical 2020 mounting flange
        in_flange = 1.6 < y < 10.0 and 0.0 < x < 62.0 and 0.0 < z < 18.0
        # Horizontal NEMA-17 motor plate
        in_plate = 10.0 < y < 58.0 and 0.0 < x < 62.0 and 0.0 < z < 9.0
        # Side gusset stiffening cheeks (resist CoreXY belt tension)
        on_side_rib = x < 6.0 or x > 56.0
        in_cheek = on_side_rib and (
            (10.0 < y < 34.0 and 9.0 < z < 18.0) or (34.0 < y < 50.0 and 9.0 < z < 13.5)
        )
        filled = in_tab or in_flange or in_plate or in_cheek
        if not filled:
            return False

        # Subtract 2x M5 frame mounting through-bores on flange
        if 1.6 < y < 10.0 and 6.3 < z < 11.7 and ((8.3 < x < 13.7) or (48.3 < x < 53.7)):
            return False

        # Subtract underside NEMA-17 42.6x42.6mm indexing pocket (1.5mm deep)
        if 0.0 < z < 1.5 and 9.7 < x < 52.3 and 12.7 < y < 55.3:
            return False

        # Subtract central 22.2mm octagonal pilot bore (22.0mm nominal + 0.20mm tolerance)
        dx = abs(x - cx)
        dy = abs(y - cy)
        if dx < 11.1 and dy < 11.1 and not (dx > 7.9 and dy > 7.9) and z < 9.0:
            return False

        # Subtract 4x 31.0mm-spaced M3 through-bores (3.4mm) and top counterbore recesses (6.2mm)
        for bx, by in bolt_centers:
            if abs(x - bx) < 1.7 and abs(y - by) < 1.7 and z < 9.0:
                return False
            if abs(x - bx) < 3.1 and abs(y - by) < 3.1 and 5.5 < z < 9.0:
                return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


def _build_mgn12_carriage() -> tuple[list[Vec3], list[Tri]]:
    """MGN12H X-carriage adapter with belt clamp ribs & Voron M3x5x4 bosses (46x38x16 mm)."""
    # 4x Voron-standard M3x5x4 heat-set insert bosses: 9.0x9.0mm outer, 4.70mm (+/-2.35mm) bore, 5.5mm deep
    xs = [
        0.0,
        2.5,
        5.5,
        8.0,
        8.5,
        10.0,
        10.65,
        11.3,
        14.7,
        15.35,
        16.0,
        17.5,
        18.5,
        20.65,
        25.35,
        27.5,
        28.5,
        30.0,
        30.65,
        31.3,
        34.7,
        35.35,
        36.0,
        37.5,
        38.0,
        40.5,
        43.5,
        46.0,
    ]
    ys = [
        0.0,
        1.5,
        2.0,
        3.65,
        5.0,
        5.5,
        6.0,
        7.3,
        8.35,
        10.5,
        10.7,
        12.0,
        13.0,
        14.5,
        16.0,
        16.65,
        21.35,
        22.0,
        23.5,
        25.0,
        26.0,
        27.3,
        27.5,
        29.65,
        30.7,
        32.0,
        32.5,
        33.0,
        34.35,
        36.0,
        36.5,
        38.0,
    ]
    zs = [0.0, 1.2, 5.0, 8.0, 10.5, 14.5, 16.0]

    mgn_bolts = ((13.0, 9.0), (33.0, 9.0), (13.0, 29.0), (33.0, 29.0))
    # Voron-standard M3x5x4 heat-set insert bosses: (x0, x1, y0, y1, bore_half_w=2.35mm -> 4.70mm)
    toolhead_bosses = (
        (18.5, 27.5, 1.5, 10.5, 2.35),
        (18.5, 27.5, 27.5, 36.5, 2.35),
        (8.5, 17.5, 14.5, 23.5, 2.35),
        (28.5, 37.5, 14.5, 23.5, 2.35),
    )

    def solid(x: float, y: float, z: float) -> bool:
        # Base carriage plate
        in_base = 0.0 < z < 8.0
        # GT2 6mm CoreXY belt clamp ribs on left & right ends
        on_belt_end = (0.0 < x < 8.0) or (38.0 < x < 46.0)
        on_clamp_wall = (
            (2.0 < y < 5.0)
            or (13.0 < y < 16.0)
            or (22.0 < y < 25.0)
            or (33.0 < y < 36.0)
        )
        on_belt_lug = (
            ((2.5 < x < 5.5) or (40.5 < x < 43.5))
            and ((7.3 < y < 10.7) or (27.3 < y < 30.7))
        )
        in_belt_clamp = 8.0 < z < 14.5 and ((on_belt_end and on_clamp_wall) or on_belt_lug)

        # Raised Voron M3x5x4 toolhead mounting bosses (Z up to 16.0mm)
        in_boss = False
        if 8.0 < z < 16.0:
            for x0, x1, y0, y1, _ in toolhead_bosses:
                if x0 < x < x1 and y0 < y < y1:
                    in_boss = True
                    break

        if not (in_base or in_belt_clamp or in_boss):
            return False

        # Underside 27.0mm MGN12H rail block registration channel (leaves front/rear lips)
        if 0.0 < z < 1.2 and 5.5 < y < 32.5:
            return False

        # Subtract 4x MGN12H 20x20mm M3 through-holes (3.4mm) and counterbores (6.0mm)
        for bx, by in mgn_bolts:
            if abs(x - bx) < 1.7 and abs(y - by) < 1.7 and z < 8.0:
                return False
            if abs(x - bx) < 3.0 and abs(y - by) < 3.0 and 5.0 < z < 8.0:
                return False

        # Subtract Voron M3x5x4 heat-set insert bores (4.70mm wide x 5.5mm deep)
        if 10.5 < z < 16.0:
            for x0, x1, y0, y1, hw in toolhead_bosses:
                bcx = 0.5 * (x0 + x1)
                bcy = 0.5 * (y0 + y1)
                if abs(x - bcx) < hw and abs(y - bcy) < hw:
                    return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


def _build_spool_arm() -> tuple[list[Vec3], list[Tri]]:
    """Cantilever 1kg spool holder arm with 2020 slot rib & retention lip (110x34x26 mm)."""
    xs = [0.0, 1.8, 7.5, 12.0, 18.0, 25.0, 32.0, 102.0, 104.0, 110.0]
    ys = [
        0.0,
        2.4,
        4.3,
        7.5,
        9.7,
        10.5,
        11.6,
        12.0,
        14.1,
        19.9,
        22.0,
        22.4,
        23.5,
        24.3,
        26.5,
        29.7,
        31.6,
        34.0,
    ]
    zs = [0.0, 1.5, 2.0, 4.0, 8.4, 10.3, 15.7, 16.0, 17.6, 18.5, 20.0, 22.5, 24.0, 26.0]

    def solid(x: float, y: float, z: float) -> bool:
        # 2020 T-slot alignment rib on -X mounting face (5.8mm wide)
        in_rib = 0.0 < x < 1.8 and 14.1 < y < 19.9 and 2.0 < z < 24.0
        # 2020 vertical mounting flange
        in_flange = 1.8 < x < 12.0 and 0.0 < y < 34.0 and 0.0 < z < 26.0
        # Chamfered/octagonal cantilever spindle barrel (12..110mm)
        in_barrel_wide = 12.0 < x < 110.0 and 7.5 < y < 26.5 and 4.0 < z < 16.0
        in_barrel_tall = 12.0 < x < 110.0 and 10.5 < y < 23.5 and 1.5 < z < 18.5
        # Stepped root gusset web (centered between the two M5 bolts)
        in_gusset = 12.0 < y < 22.0 and (
            (12.0 < x < 18.0 and 0.0 < z < 26.0)
            or (18.0 < x < 25.0 and 0.0 < z < 22.5)
            or (25.0 < x < 32.0 and 0.0 < z < 20.0)
        )
        # Raised end retention lip to retain 1kg spool during retractions
        in_lip = 10.5 < y < 23.5 and (
            (102.0 < x < 110.0 and 18.5 < z < 22.5)
            or (104.0 < x < 110.0 and 22.5 < z < 26.0)
        )
        filled = in_rib or in_flange or in_barrel_wide or in_barrel_tall or in_gusset or in_lip
        if not filled:
            return False

        # Subtract 2x M5 frame mounting bores (5.4mm) and counterbores (9.2mm)
        for by in (7.0, 27.0):
            if 1.8 < x < 12.0 and abs(y - by) < 2.7 and abs(z - 13.0) < 2.7:
                return False
            if 7.5 < x < 12.0 and abs(y - by) < 4.6 and abs(z - 13.0) < 4.6:
                return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


PART_BUILDERS: dict[str, Callable[[], tuple[list[Vec3], list[Tri]]]] = {
    "fab0_corner_gusset_2020": _build_corner_gusset_2020,
    "fab0_xy_motor_mount": _build_xy_motor_mount,
    "fab0_mgn12_carriage": _build_mgn12_carriage,
    "fab0_spool_arm": _build_spool_arm,
}


def compile_fab0_parts(
    out_dir: pathlib.Path,
    *,
    spec_path: pathlib.Path = DEFAULT_SPEC_PATH,
) -> dict[str, Any]:
    """Compile all 4 RWC Fab-0 structural organs to binary STLs + rwap.catalog.v1 manifest."""
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    parts_spec = spec.get("printable_self_replication_parts")
    if not isinstance(parts_spec, list) or len(parts_spec) != 4:
        raise ValueError("fab0_spec.json must define exactly 4 printable_self_replication_parts")

    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[dict[str, Any]] = []
    printer_id = str(spec["printer_id"])
    spec_version = str(spec["version"])
    generated_at = str(spec.get("spec_release_utc", "2026-12-30T00:00:00Z"))

    for part in parts_spec:
        artifact_id = str(part["artifact_id"])
        filename = str(part["filename"])
        material = str(part["material"])
        expected_dims = [float(v) for v in part["dimensions_mm"]]
        builder = PART_BUILDERS.get(artifact_id)
        if builder is None:
            raise ValueError(f"Unknown Fab-0 part artifact_id: {artifact_id}")

        vertices, triangles = builder()
        mesh = verify_watertight_manifold(vertices, triangles, material=material)
        if not mesh["watertight"]:
            raise RuntimeError(f"Part {artifact_id} failed watertight manifold check: {mesh}")
        for idx, (got, exp) in enumerate(zip(mesh["bounds_mm"], expected_dims)):
            if abs(got - exp) > 1e-3:
                raise RuntimeError(
                    f"Part {artifact_id} axis {idx} mismatch: got {got}mm, expected {exp}mm"
                )

        stl_path = out_dir / filename
        stl_bytes = write_binary_stl(
            stl_path,
            vertices,
            triangles,
            f"RealWorldClaw Fab-0 CAD {artifact_id} v{spec_version} (mm, watertight)",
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
                "volume_cm3": mesh["volume_cm3"],
                "estimated_mass_g": mesh["estimated_mass_g"],
                "material": material,
                "quantity_per_printer": int(part["quantity_per_printer"]),
                "mating_tolerance_mm": float(part["mating_tolerance_mm"]),
                "provenance": {
                    "source": "hardware/fab-0/fab0_spec.json",
                    "generator": "hardware/fab-0/compile_fab0_parts.py",
                    "generator_version": spec_version,
                    "node_id": printer_id,
                    "watertight": True,
                    "work_order_id": None,
                    "metrology_evidence_sha256": None,
                },
            }
        )

    manifest: dict[str, Any] = {
        "ok": True,
        "schema": "rwap.catalog.v1",
        "catalog_id": "rwc-fab0-self-replication-cad",
        "printer_id": printer_id,
        "spec_version": spec_version,
        "generated_at": generated_at,
        "artifacts": artifacts,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _atomic_write_bytes(out_dir / "fab0_artifacts_manifest.json", manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile watertight binary STLs and rwap.catalog.v1 manifest for RWC Fab-0."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        required=True,
        help="Output directory for STL files and fab0_artifacts_manifest.json",
    )
    parser.add_argument(
        "--spec",
        type=pathlib.Path,
        default=DEFAULT_SPEC_PATH,
        help="Path to fab0_spec.json",
    )
    args = parser.parse_args(argv)
    manifest = compile_fab0_parts(args.out_dir, spec_path=args.spec)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
