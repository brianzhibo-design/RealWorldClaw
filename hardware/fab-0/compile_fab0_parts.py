#!/usr/bin/env python3
"""Pure-stdlib parametric watertight binary STL compiler for RWC Fab-0 12-part CoreXY kit.

Deterministically compiles all 12 self-replicating printable CoreXY printer organs from
`hardware/fab-0/fab0_spec.json` into `--out-dir` using a strictly 2-manifold 3D
rectilinear solid mesh builder (zero T-junctions, zero non-manifold edges, zero
degenerate triangles, positive signed volume):
   1. `fab0_corner_gusset_2020.stl` — 2020 frame reinforced corner bracket (42x42x20 mm)
   2. `fab0_xy_motor_mount.stl`     — NEMA-17 CoreXY motor mount plate (62x58x18 mm)
   3. `fab0_mgn12_carriage.stl`     — MGN12H X-carriage adapter (46x38x16 mm)
   4. `fab0_spool_arm.stl`          — Cantilever 1kg spool holder arm (110x34x26 mm)
   5. `fab0_front_idler_left.stl`   — GT2 20T front belt idler tensioner block L (56x36x34 mm)
   6. `fab0_front_idler_right.stl`  — GT2 20T front belt idler tensioner block R (56x36x34 mm)
   7. `fab0_xy_joiner_left.stl`     — MGN12H Y-to-X CoreXY gantry joiner L (64x56x36 mm)
   8. `fab0_xy_joiner_right.stl`    — MGN12H Y-to-X CoreXY gantry joiner R (64x56x36 mm)
   9. `fab0_z_motor_mount.stl`      — NEMA-17 Z-axis bottom motor mount (96x58x22 mm)
  10. `fab0_z_nut_block.stl`        — T8 brass anti-backlash nut carrier + bed arm (102x48x24 mm)
  11. `fab0_toolhead_duct_24v.stl`  — 24V 4010/5015 Stealthburner-inspired shroud (56x48x58 mm)
  12. `fab0_mcu_din_mount.stl`      — SKR Pico / RP2040 / Pi DIN-rail bracket (94x68x18 mm)

Emits `fab0_artifacts_manifest.json` formatted strictly as `rwap.catalog.v1`
(`representation_class: "physical_truth"`, `truth_layer: "stl_3d_cad"`,
`verification_state: "DESIGN_CAD"`), including full-kit printable mass, print-time,
and `Filament-0` 1.5L PET bottle equivalence metrics.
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

EXPECTED_PART_COUNT = 12
DEFAULT_FILAMENT0_PET_G_PER_BOTTLE = 22.0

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


# ---------------------------------------------------------------------------
# Parts 1-4: Existing Starter Structural Organs (geometry preserved verbatim)
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Parts 5-12: Full CoreXY Self-Replication Kit Organs
# ---------------------------------------------------------------------------


def _build_front_idler(*, mirror_x: bool = False) -> tuple[list[Vec3], list[Tri]]:
    """GT2 20T front belt idler tensioner block L/R with M3x5x4 bosses (56x36x34 mm)."""
    width = 56.0
    xs_left = [
        0.0,
        1.6,
        10.0,
        16.0,
        16.65,
        21.35,
        26.0,
        29.5,
        31.0,
        31.3,
        32.3,
        35.7,
        36.7,
        37.0,
        38.5,
        42.0,
        44.65,
        49.35,
        50.0,
        52.0,
        56.0,
    ]
    ys = [
        0.0,
        1.6,
        4.0,
        4.45,
        4.5,
        9.15,
        10.0,
        12.0,
        13.3,
        18.7,
        19.5,
        20.5,
        21.3,
        25.5,
        26.7,
        27.3,
        28.5,
        32.7,
        36.0,
    ]
    zs = [
        0.0,
        5.5,
        8.0,
        14.0,
        14.1,
        14.3,
        15.3,
        18.7,
        19.7,
        19.9,
        20.0,
        26.0,
        28.5,
        31.0,
        34.0,
    ]

    def solid_left(x: float, y: float, z: float) -> bool:
        # 2020 side-rail alignment tabs (5.8mm tall, clear of M5 mounting bores)
        in_side_tab = (
            0.0 < x < 1.6
            and 14.1 < z < 19.9
            and ((4.0 < y < 10.0) or (20.5 < y < 25.5))
        )
        # 2020 vertical side mounting cheek
        in_side_cheek = 1.6 < x < 10.0 and 1.6 < y < 36.0 and 0.0 < z < 34.0
        # 2020 front cross-rail alignment tabs flanking center M3 tensioner screw
        in_front_tab = (
            0.0 < y < 1.6
            and 14.1 < z < 19.9
            and ((16.0 < x < 26.0) or (42.0 < x < 50.0))
        )
        # Front tensioner bulkhead carrying M3 tensioner bolt + 4x Voron M3x5x4 inserts
        in_bulkhead = 10.0 < x < 56.0 and 1.6 < y < 12.0 and 0.0 < z < 34.0
        # Dual clevis plates framing 18.0mm GT2 20T flanged idler pocket (open +Y and +X)
        in_clevis = 10.0 < x < 52.0 and 12.0 < y < 36.0 and (z < 8.0 or z > 26.0)

        if not (in_side_tab or in_side_cheek or in_front_tab or in_bulkhead or in_clevis):
            return False

        # Subtract 2x M5 side frame mounting through-bores (5.4mm, hex-key accessible)
        if 1.6 < x < 10.0 and 14.3 < z < 19.7 and ((13.3 < y < 18.7) or (27.3 < y < 32.7)):
            return False

        # Subtract front M3 belt-tensioner lead-bolt bore (3.4mm) + front socket pocket (6.0mm)
        if 0.0 < y < 12.0 and 32.3 < x < 35.7 and 15.3 < z < 18.7:
            return False
        if 1.6 < y < 4.5 and 31.0 < x < 37.0 and 14.0 < z < 20.0:
            return False

        # Subtract vertical M5 GT2 idler shaft bore (5.4mm) + top washer counterbore (9.0mm)
        if 31.3 < x < 36.7 and 21.3 < y < 26.7 and (z < 8.0 or z > 26.0):
            return False
        if 29.5 < x < 38.5 and 19.5 < y < 28.5 and 31.0 < z < 34.0:
            return False

        # Subtract 4x Voron M3x5x4 heat-set insert pockets (4.70mm bore x 5.5mm depth)
        if (z < 5.5 or z > 28.5) and 4.45 < y < 9.15:
            if (16.65 < x < 21.35) or (44.65 < x < 49.35):
                return False

        return True

    if mirror_x:
        xs = [round(width - v, 4) for v in xs_left]
        return build_rectilinear_solid(xs, ys, zs, lambda x, y, z: solid_left(width - x, y, z))
    return build_rectilinear_solid(xs_left, ys, zs, solid_left)


def _build_front_idler_left() -> tuple[list[Vec3], list[Tri]]:
    return _build_front_idler(mirror_x=False)


def _build_front_idler_right() -> tuple[list[Vec3], list[Tri]]:
    return _build_front_idler(mirror_x=True)


def _build_xy_joiner(*, mirror_x: bool = False) -> tuple[list[Vec3], list[Tri]]:
    """MGN12H Y-to-X CoreXY gantry joiner L/R with dual stacked belt bays (64x56x36 mm)."""
    width = 64.0
    xs_left = [
        0.0,
        2.4,
        3.0,
        4.3,
        7.7,
        9.0,
        23.0,
        24.3,
        27.7,
        29.0,
        29.6,
        30.0,
        32.0,
        38.65,
        39.3,
        43.35,
        44.7,
        52.0,
        55.8,
        56.8,
        62.2,
        64.0,
    ]
    ys = [
        0.0,
        6.0,
        6.3,
        11.7,
        15.0,
        16.3,
        18.0,
        19.7,
        20.15,
        21.0,
        24.85,
        25.1,
        25.3,
        30.7,
        30.9,
        31.15,
        35.0,
        35.85,
        36.3,
        38.0,
        39.7,
        41.0,
        44.3,
        49.7,
        50.0,
        56.0,
    ]
    zs = [
        0.0,
        1.2,
        5.0,
        6.0,
        8.0,
        9.6,
        15.0,
        15.3,
        20.7,
        21.0,
        26.4,
        28.0,
        30.0,
        30.5,
        36.0,
    ]

    mgn_bolts = ((6.0, 18.0), (26.0, 18.0), (6.0, 38.0), (26.0, 38.0))

    def solid_left(x: float, y: float, z: float) -> bool:
        # Outer Y-axis MGN12H linear rail carriage mounting base
        in_y_base = 0.0 < x < 32.0 and 6.0 < y < 50.0 and 0.0 < z < 8.0
        # Central CoreXY gantry bulkhead connecting Y-carriage, idler stacks, and X-beam
        in_spine = 30.0 < x < 52.0 and 18.0 < y < 38.0 and 0.0 < z < 36.0
        # Dual stacked CoreXY GT2 belt clevis plates (lower B-belt z=6..15, upper A-belt z=21..30)
        in_idler_clevis = (
            32.0 < x < 52.0
            and ((0.0 < y < 18.0) or (38.0 < y < 56.0))
            and ((0.0 < z < 6.0) or (15.0 < z < 21.0) or (30.0 < z < 36.0))
        )
        # Inner X-axis 2020 gantry top/bottom clamp saddle (leaves front -Y face clear for MGN12 X-rail)
        in_x_jaws = 52.0 < x < 64.0 and 18.0 < y < 38.0 and (z < 8.0 or z > 28.0)
        # 5.8mm 2020 T-slot alignment ribs protruding into top/bottom slots of X-extrusion
        in_x_ribs = (
            52.0 < x < 55.8
            and 25.1 < y < 30.9
            and ((8.0 < z < 9.6) or (26.4 < z < 28.0))
        )

        if not (in_y_base or in_spine or in_idler_clevis or in_x_jaws or in_x_ribs):
            return False

        # Subtract underside 27.2mm MGN12H carriage block registration channel
        if 0.0 < z < 1.2 and 2.4 < x < 29.6 and 6.0 < y < 50.0:
            return False

        # Subtract 4x MGN12H 20.0x20.0mm M3 through-bores (3.4mm) and counterbores (6.0mm)
        for bx, by in mgn_bolts:
            if abs(x - bx) < 1.7 and abs(y - by) < 1.7 and z < 8.0:
                return False
            if abs(x - bx) < 3.0 and abs(y - by) < 3.0 and 5.0 < z < 8.0:
                return False

        # Subtract front & rear vertical M5 stacked-idler shaft bores (5.4mm)
        if 39.3 < x < 44.7 and ((6.3 < y < 11.7) or (44.3 < y < 49.7)):
            return False

        # Subtract horizontal M5 X-extrusion end-tap blind-joint bore (5.4mm)
        if 30.0 < x < 52.0 and 25.3 < y < 30.7 and 15.3 < z < 20.7:
            return False

        # Subtract vertical M5 X-beam top/bottom T-nut clamping bores (5.4mm)
        if 56.8 < x < 62.2 and 25.3 < y < 30.7 and (z < 8.0 or z > 28.0):
            return False

        # Subtract 2x Voron M3x5x4 heat-set insert pockets (4.70mm x 5.5mm) on top spine
        if 30.5 < z < 36.0 and 38.65 < x < 43.35:
            if (20.15 < y < 24.85) or (31.15 < y < 35.85):
                return False

        return True

    if mirror_x:
        xs = [round(width - v, 4) for v in xs_left]
        return build_rectilinear_solid(xs, ys, zs, lambda x, y, z: solid_left(width - x, y, z))
    return build_rectilinear_solid(xs_left, ys, zs, solid_left)


def _build_xy_joiner_left() -> tuple[list[Vec3], list[Tri]]:
    return _build_xy_joiner(mirror_x=False)


def _build_xy_joiner_right() -> tuple[list[Vec3], list[Tri]]:
    return _build_xy_joiner(mirror_x=True)


def _build_z_motor_mount() -> tuple[list[Vec3], list[Tri]]:
    """NEMA-17 Z-axis bottom motor mount with T8 alignment bore & dual 8mm rod clamps (96x58x22 mm)."""
    cx, cy = 48.0, 34.0
    rod_xs = (11.0, 85.0)
    xs = [
        0.0,
        6.0,
        6.9,
        8.1,
        8.65,
        9.3,
        11.3,
        12.7,
        13.35,
        13.9,
        15.1,
        16.7,
        22.0,
        24.0,
        26.7,
        29.4,
        30.8,
        34.2,
        35.6,
        36.9,
        40.1,
        55.9,
        59.1,
        60.4,
        61.8,
        65.2,
        66.6,
        69.3,
        72.0,
        74.0,
        79.3,
        80.9,
        82.1,
        82.65,
        83.3,
        84.7,
        86.7,
        87.35,
        87.9,
        89.1,
        90.0,
        96.0,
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
        22.0,
        22.9,
        26.1,
        29.9,
        31.1,
        36.9,
        38.1,
        40.5,
        41.9,
        45.1,
        46.0,
        46.4,
        47.8,
        51.2,
        52.6,
        55.3,
        58.0,
    ]
    zs = [
        0.0,
        1.5,
        4.0,
        6.5,
        8.1,
        8.3,
        10.0,
        12.65,
        13.3,
        13.7,
        13.9,
        16.7,
        17.35,
        22.0,
    ]

    bolt_centers = (
        (cx - 15.5, cy - 15.5),
        (cx + 15.5, cy - 15.5),
        (cx - 15.5, cy + 15.5),
        (cx + 15.5, cy + 15.5),
    )

    def solid(x: float, y: float, z: float) -> bool:
        # Rear 2020 bottom-frame 5.8mm T-slot alignment rib
        in_tab = 0.0 < y < 1.6 and 24.0 < x < 72.0 and 8.1 < z < 13.9
        # Rear 2020 mounting flange
        in_flange = 1.6 < y < 10.0 and 0.0 < x < 96.0 and 0.0 < z < 22.0
        # Full-width lower base plate + central NEMA-17 motor deck
        in_base = (
            0.0 < z < 10.0
            and (
                (10.0 < y < 46.0 and 0.0 < x < 96.0)
                or (46.0 < y < 58.0 and 22.0 < x < 74.0)
            )
        )
        # Dual 8mm linear smooth-rod clamp towers (74.0mm spacing matching Z nut block)
        in_rod_tower = (
            10.0 < z < 22.0
            and 22.0 < y < 46.0
            and ((0.0 < x < 22.0) or (74.0 < x < 96.0))
        )
        # Outer side stiffening cheeks tying towers back to 2020 mounting flange
        in_gusset = (
            10.0 < z < 22.0
            and 10.0 < y < 22.0
            and ((0.0 < x < 6.0) or (90.0 < x < 96.0))
        )

        if not (in_tab or in_flange or in_base or in_rod_tower or in_gusset):
            return False

        # Subtract 2x M5 rear 2020 mounting through-bores (5.4mm)
        if 1.6 < y < 10.0 and 8.3 < z < 13.7 and ((11.3 < x < 16.7) or (79.3 < x < 84.7)):
            return False

        # Subtract underside NEMA-17 42.6x42.6mm indexing pocket (1.5mm deep)
        if 0.0 < z < 1.5 and 26.7 < x < 69.3 and 12.7 < y < 55.3:
            return False

        # Subtract central 22.2mm octagonal NEMA-17 pilot & T8 leadscrew alignment bore
        dx = abs(x - cx)
        dy = abs(y - cy)
        if dx < 11.1 and dy < 11.1 and not (dx > 7.9 and dy > 7.9) and z < 10.0:
            return False

        # Subtract 4x 31.0x31.0mm NEMA-17 M3 through-bores (3.4mm) & counterbores (6.2mm)
        for bx, by in bolt_centers:
            if abs(x - bx) < 1.7 and abs(y - by) < 1.7 and z < 10.0:
                return False
            if abs(x - bx) < 3.1 and abs(y - by) < 3.1 and 6.5 < z < 10.0:
                return False

        # Subtract dual 8.2mm octagonal linear-rod blind sockets (4mm floor stop) + M3x5x4 lock bosses
        for rx in rod_xs:
            rdx = abs(x - rx)
            rdy = abs(y - cy)
            if rdx < 4.1 and rdy < 4.1 and not (rdx > 2.9 and rdy > 2.9) and 4.0 < z < 22.0:
                return False
            # M3 clamp screw pass-through into rod socket
            if rdx < 1.7 and 38.1 < y < 40.5 and 13.3 < z < 16.7:
                return False
            # Voron M3x5x4 heat-set insert pocket (4.70mm x 5.5mm) on front of tower
            if rdx < 2.35 and 40.5 < y < 46.0 and 12.65 < z < 17.35:
                return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


def _build_z_nut_block() -> tuple[list[Vec3], list[Tri]]:
    """T8 brass anti-backlash nut carrier + heated-bed arm interface (102x48x24 mm)."""
    cx, cy = 51.0, 15.0
    bearing_xs = (14.0, 88.0)  # Exact 74.0mm rod spacing matching fab0_z_motor_mount
    bed_boss_xs = (31.0, 44.0, 58.0, 71.0)
    xs = [
        0.0,
        6.35,
        8.0,
        8.6,
        9.8,
        18.2,
        19.4,
        20.0,
        21.65,
        24.0,
        28.0,
        28.65,
        33.35,
        39.8,
        40.1,
        41.3,
        41.65,
        43.1,
        44.7,
        45.7,
        45.9,
        46.35,
        47.3,
        48.1,
        49.3,
        52.7,
        53.9,
        54.7,
        55.65,
        56.1,
        56.3,
        57.3,
        58.9,
        60.35,
        60.7,
        61.9,
        62.2,
        68.65,
        73.35,
        74.0,
        78.0,
        80.35,
        82.0,
        82.6,
        83.8,
        92.2,
        93.4,
        94.0,
        95.65,
        102.0,
    ]
    ys = [
        0.0,
        3.8,
        4.1,
        5.3,
        7.1,
        7.35,
        8.7,
        9.0,
        9.6,
        9.7,
        9.9,
        10.8,
        11.3,
        12.1,
        13.3,
        16.7,
        17.9,
        18.7,
        19.2,
        20.1,
        20.3,
        20.4,
        21.0,
        21.3,
        22.65,
        22.9,
        24.7,
        25.9,
        26.2,
        30.0,
        36.65,
        41.35,
        48.0,
    ]
    zs = [0.0, 2.0, 3.0, 10.3, 11.5, 13.7, 14.0, 14.5, 20.0, 24.0]

    t8_bolts = (
        (cx - 8.0, cy),
        (cx + 8.0, cy),
        (cx, cy - 8.0),
        (cx, cy + 8.0),
    )

    def solid(x: float, y: float, z: float) -> bool:
        # Central T8 anti-backlash nut carrier bridge
        in_bridge = 0.0 < x < 102.0 and 0.0 < y < 30.0 and 0.0 < z < 14.0
        # Dual raised LM8UU linear bearing housings (74.0mm spacing)
        in_bearing_housing = (
            0.0 < y < 30.0
            and 14.0 < z < 24.0
            and ((0.0 < x < 28.0) or (74.0 < x < 102.0))
        )
        # Forward heated-bed cantilever arm interface block
        in_bed_arm = 24.0 < x < 78.0 and 30.0 < y < 48.0 and 0.0 < z < 20.0

        if not (in_bridge or in_bearing_housing or in_bed_arm):
            return False

        # Subtract dual LM8UU 15.3mm octagonal bearing bores + 2mm retaining seat lip + M3 side locks
        for bx in bearing_xs:
            bdx = abs(x - bx)
            bdy = abs(y - cy)
            if 2.0 < z < 24.0 and bdx < 7.65 and bdy < 7.65 and not (bdx > 5.4 and bdy > 5.4):
                return False
            if 0.0 < z < 2.0 and bdx < 6.0 and bdy < 6.0 and not (bdx > 4.2 and bdy > 4.2):
                return False
        if (0.0 < x < 6.35 or 95.65 < x < 102.0) and 13.3 < y < 16.7 and 10.3 < z < 13.7:
            return False

        # Subtract central T8 brass nut 10.6mm octagonal barrel bore & 22.4mm flange seat pocket
        tdx = abs(x - cx)
        tdy = abs(y - cy)
        if z < 14.0 and tdx < 5.3 and tdy < 5.3 and not (tdx > 3.7 and tdy > 3.7):
            return False
        if 11.5 < z < 14.0 and tdx < 11.2 and tdy < 11.2 and not (tdx > 7.9 and tdy > 7.9):
            return False

        # Subtract 4x T8 flange M3 through-bores (16.0mm BCD) & underside M3 hex nut pockets
        for mx, my in t8_bolts:
            if z < 11.5 and abs(x - mx) < 1.7 and abs(y - my) < 1.7:
                return False
            if z < 3.0 and abs(x - mx) < 2.9 and abs(y - my) < 2.9:
                return False

        # Subtract 4x Voron M3x5x4 heat-set insert pockets (4.70mm x 5.5mm) on bed-arm deck
        if 14.5 < z < 20.0 and 36.65 < y < 41.35:
            for hx in bed_boss_xs:
                if abs(x - hx) < 2.35:
                    return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


def _build_toolhead_duct_24v() -> tuple[list[Vec3], list[Tri]]:
    """24V 4010/5015 compact Stealthburner-inspired hotend & dual part-cooling shroud (56x48x58 mm)."""
    xs = [
        0.0,
        3.0,
        6.0,
        9.65,
        11.0,
        13.0,
        14.0,
        14.35,
        16.0,
        16.3,
        18.0,
        19.7,
        19.8,
        26.3,
        29.7,
        36.2,
        36.3,
        38.0,
        39.7,
        40.0,
        41.65,
        42.0,
        43.0,
        45.0,
        46.35,
        50.0,
        53.0,
        56.0,
    ]
    ys = [
        0.0,
        6.0,
        10.0,
        13.8,
        18.0,
        21.0,
        27.0,
        30.0,
        30.2,
        31.0,
        32.0,
        34.0,
        35.0,
        36.0,
        38.5,
        44.0,
        45.0,
        48.0,
    ]
    zs = [
        0.0,
        2.5,
        6.0,
        7.5,
        8.65,
        10.0,
        12.0,
        13.35,
        14.0,
        15.3,
        17.0,
        18.7,
        24.0,
        28.3,
        31.7,
        37.0,
        40.65,
        41.3,
        42.0,
        44.0,
        44.7,
        45.35,
        48.0,
        50.0,
        50.5,
        54.0,
        55.5,
        58.0,
    ]

    # Exact diamond bolt pattern matching fab0_mgn12_carriage.stl (+/-10mm X, +/-13mm Z)
    carriage_bolts = ((28.0, 17.0), (28.0, 43.0), (18.0, 30.0), (38.0, 30.0))
    # Standard 4010 hotend fan 32.0x32.0mm M3x5x4 heat-set insert pattern centered at (28, 27)
    fan4010_bosses = ((12.0, 11.0), (44.0, 11.0), (12.0, 43.0), (44.0, 43.0))

    def solid(x: float, y: float, z: float) -> bool:
        # Rear X-carriage mounting plate (mates directly to fab0_mgn12_carriage.stl)
        in_rear_plate = 6.0 < x < 50.0 and 0.0 < y < 6.0 and 10.0 < z < 54.0
        # Central hotend heatsink cooling chamber shell
        in_heatsink_box = 14.0 < x < 42.0 and 6.0 < y < 36.0 and 14.0 < z < 54.0
        # Front 24V 4010 hotend fan bezel (44x42mm frame carrying 32x32mm M3x5x4 bosses)
        in_fan4010_bezel = 6.0 < x < 50.0 and 36.0 < y < 44.0 and 6.0 < z < 48.0
        # Upper 24V 5015 radial blower discharge bifurcation plenum
        in_top_plenum = 0.0 < x < 56.0 and 32.0 < y < 48.0 and 48.0 < z < 58.0
        # Twin vertical side part-cooling duct shells + upper manifold elbows
        on_side_duct_x = (0.0 < x < 14.0) or (42.0 < x < 56.0)
        in_side_ducts = on_side_duct_x and (
            (18.0 < y < 34.0 and 0.0 < z < 58.0)
            or (34.0 < y < 44.0 and 48.0 < z < 58.0)
        )
        # Inward-aimed twin nozzle-tip cooling snouts flanking nozzle zone
        in_nozzle_snouts = (
            ((14.0 < x < 18.0) or (38.0 < x < 42.0))
            and 18.0 < y < 30.0
            and 0.0 < z < 10.0
        )

        if not (
            in_rear_plate
            or in_heatsink_box
            or in_fan4010_bezel
            or in_top_plenum
            or in_side_ducts
            or in_nozzle_snouts
        ):
            return False

        # Subtract rear carriage M3 mounting through-bores (3.4mm)
        if 0.0 < y < 6.0:
            for bx, bz in carriage_bolts:
                if abs(x - bx) < 1.7 and abs(z - bz) < 1.7:
                    return False

        # Subtract central hotend heatsink airflow chamber & top 16.4mm throat collar bore
        if 18.0 < x < 38.0 and 6.0 < y < 36.0 and 14.0 < z < 50.0:
            return False
        if 19.8 < x < 36.2 and 13.8 < y < 30.2 and 50.0 < z < 54.0:
            return False

        # Subtract left/right heatsink exhaust vents (behind side ducts, avoiding part draft)
        if ((14.0 < x < 18.0) or (38.0 < x < 42.0)) and 10.0 < y < 18.0 and 24.0 < z < 44.0:
            return False

        # Subtract 4010 hotend fan 30mm octagonal intake aperture (centered at x=28, z=27)
        fdx = abs(x - 28.0)
        fdz = abs(z - 27.0)
        if 36.0 < y < 44.0 and fdx < 15.0 and fdz < 15.0 and not (fdx > 10.0 and fdz > 10.0):
            return False

        # Subtract 4x Voron M3x5x4 heat-set insert pockets (4.70mm x 5.5mm) on 4010 fan bezel
        if 38.5 < y < 44.0:
            for fx, fz in fan4010_bosses:
                if abs(x - fx) < 2.35 and abs(z - fz) < 2.35:
                    return False

        # Subtract continuous hollow 5015 part-cooling airflow path (intake -> splitter -> twin jets)
        # 1. Top 5015 radial blower discharge intake throat (20x10mm)
        if 18.0 < x < 38.0 and 35.0 < y < 45.0 and 55.5 < z < 58.0:
            return False
        # 2. Horizontal upper bifurcation plenum channel
        if 3.0 < x < 53.0 and 35.0 < y < 45.0 and 50.5 < z < 55.5:
            return False
        # 3. Left & right upper elbow channels connecting plenum to vertical side shafts
        if ((3.0 < x < 11.0) or (45.0 < x < 53.0)) and 21.0 < y < 45.0 and 50.5 < z < 55.5:
            return False
        # 4. Left & right vertical hollow duct shafts
        if ((3.0 < x < 11.0) or (45.0 < x < 53.0)) and 21.0 < y < 31.0 and 2.5 < z < 55.5:
            return False
        # 5. Twin inward nozzle-tip part-cooling jet outlets
        if ((11.0 < x < 18.0) or (38.0 < x < 45.0)) and 21.0 < y < 27.0 and 2.5 < z < 7.5:
            return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


def _build_mcu_din_mount() -> tuple[list[Vec3], list[Tri]]:
    """SKR Pico (77x48mm) / Raspberry Pi Zero 2W (58x23mm) 35mm DIN-rail bracket (94x68x18 mm)."""
    xs = [
        0.0,
        4.0,
        6.15,
        10.85,
        13.0,
        14.0,
        14.5,
        16.6,
        17.3,
        19.4,
        21.5,
        22.7,
        28.0,
        32.0,
        42.0,
        43.0,
        51.0,
        52.0,
        62.0,
        66.0,
        71.3,
        72.5,
        74.6,
        76.7,
        77.4,
        79.5,
        80.0,
        81.0,
        83.15,
        87.85,
        90.0,
        94.0,
    ]
    ys = [
        0.0,
        2.0,
        5.0,
        5.5,
        7.65,
        10.0,
        12.35,
        14.5,
        16.3,
        19.0,
        19.3,
        21.1,
        22.0,
        23.9,
        26.0,
        31.3,
        36.7,
        42.0,
        44.1,
        46.0,
        46.9,
        48.7,
        49.0,
        51.7,
        53.5,
        55.5,
        55.65,
        58.0,
        60.35,
        62.5,
        63.0,
        66.0,
        68.0,
    ]
    zs = [0.0, 2.5, 6.0, 8.0, 12.0, 12.5, 18.0]

    # Exact BTT SKR Pico 77.0x48.0mm M3x5x4 standoff centers
    skr_standoffs = ((8.5, 10.0), (85.5, 10.0), (8.5, 58.0), (85.5, 58.0))
    # Exact Raspberry Pi Zero 2 W / RP2040 SBC 58.0x23.0mm M2.5 standoff centers
    sbc_standoffs = ((18.0, 22.5), (76.0, 22.5), (18.0, 45.5), (76.0, 45.5))

    def solid(x: float, y: float, z: float) -> bool:
        # Underside 35mm IEC 60715 top-hat DIN rail clip saddle (z=0..8mm)
        in_din_fixed_wall = 14.0 < x < 80.0 and 10.0 < y < 16.3 and 0.0 < z < 8.0
        in_din_fixed_lip = 14.0 < x < 80.0 and 16.3 < y < 19.3 and 0.0 < z < 2.5
        in_din_snap_wall = 14.0 < x < 80.0 and 51.7 < y < 58.0 and 0.0 < z < 8.0
        in_din_snap_lip = 14.0 < x < 80.0 and 48.7 < y < 51.7 and 0.0 < z < 2.5
        in_din_roof = 14.0 < x < 80.0 and 16.3 < y < 51.7 and 6.0 < z < 8.0
        # Main ventilated PCB mounting tray deck
        in_tray = 0.0 < x < 94.0 and 0.0 < y < 68.0 and 8.0 < z < 12.0

        # Raised SKR Pico 9.0x9.0mm Voron M3x5x4 standoffs (z=12..18mm)
        in_skr_boss = False
        if 12.0 < z < 18.0:
            for sx, sy in skr_standoffs:
                if abs(x - sx) < 4.5 and abs(y - sy) < 4.5:
                    in_skr_boss = True
                    break

        # Raised SBC (Pi Zero 2 W / RP2040) 7.0x7.0mm standoffs (z=12..18mm)
        in_sbc_boss = False
        if 12.0 < z < 18.0:
            for px, py in sbc_standoffs:
                if abs(x - px) < 3.5 and abs(y - py) < 3.5:
                    in_sbc_boss = True
                    break

        if not (
            in_din_fixed_wall
            or in_din_fixed_lip
            or in_din_snap_wall
            or in_din_snap_lip
            or in_din_roof
            or in_tray
            or in_skr_boss
            or in_sbc_boss
        ):
            return False

        # Subtract 35mm DIN-rail top-hat flange seating grooves & rear snap flex relief
        if 14.0 < x < 80.0 and 2.5 < z < 6.0 and ((14.5 < y < 16.3) or (51.7 < y < 53.5)):
            return False
        if 28.0 < x < 66.0 and 55.5 < y < 58.0 and 0.0 < z < 6.0:
            return False

        # Subtract twin underside TMC2209 / SBC cooling airflow windows
        if 6.0 < z < 12.0 and 22.0 < y < 46.0 and ((28.0 < x < 43.0) or (51.0 < x < 66.0)):
            return False

        # Subtract 2x M5 direct-2020 fallback mounting bores (5.4mm)
        if 6.0 < z < 12.0 and 31.3 < y < 36.7 and ((17.3 < x < 22.7) or (71.3 < x < 76.7)):
            return False

        # Subtract 4x perimeter cable-tie wire-dress slots
        if (
            8.0 < z < 12.0
            and ((32.0 < x < 42.0) or (52.0 < x < 62.0))
            and ((2.0 < y < 5.0) or (63.0 < y < 66.0))
        ):
            return False

        # Subtract 4x SKR Pico Voron M3x5x4 heat-set insert pockets (4.70mm x 5.5mm)
        if 12.5 < z < 18.0:
            for sx, sy in skr_standoffs:
                if abs(x - sx) < 2.35 and abs(y - sy) < 2.35:
                    return False

        # Subtract 4x SBC M2.5 mounting bores (2.8mm)
        if 12.0 < z < 18.0:
            for px, py in sbc_standoffs:
                if abs(x - px) < 1.4 and abs(y - py) < 1.4:
                    return False

        return True

    return build_rectilinear_solid(xs, ys, zs, solid)


PART_BUILDERS: dict[str, Callable[[], tuple[list[Vec3], list[Tri]]]] = {
    "fab0_corner_gusset_2020": _build_corner_gusset_2020,
    "fab0_xy_motor_mount": _build_xy_motor_mount,
    "fab0_mgn12_carriage": _build_mgn12_carriage,
    "fab0_spool_arm": _build_spool_arm,
    "fab0_front_idler_left": _build_front_idler_left,
    "fab0_front_idler_right": _build_front_idler_right,
    "fab0_xy_joiner_left": _build_xy_joiner_left,
    "fab0_xy_joiner_right": _build_xy_joiner_right,
    "fab0_z_motor_mount": _build_z_motor_mount,
    "fab0_z_nut_block": _build_z_nut_block,
    "fab0_toolhead_duct_24v": _build_toolhead_duct_24v,
    "fab0_mcu_din_mount": _build_mcu_din_mount,
}


def compile_fab0_parts(
    out_dir: pathlib.Path,
    *,
    spec_path: pathlib.Path = DEFAULT_SPEC_PATH,
) -> dict[str, Any]:
    """Compile all 12 RWC Fab-0 structural organs to binary STLs + rwap.catalog.v1 manifest."""
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    parts_spec = spec.get("printable_self_replication_parts")
    if not isinstance(parts_spec, list) or len(parts_spec) != EXPECTED_PART_COUNT:
        raise ValueError(
            f"fab0_spec.json must define exactly {EXPECTED_PART_COUNT} printable_self_replication_parts"
        )

    print_settings = spec.get("self_replication_print_settings") or {}
    effective_density = float(print_settings.get("effective_density_factor", 0.65))
    pet_bottle_yield_g = float(
        (spec.get("self_replication_summary") or {}).get(
            "filament0_pet_bottle_yield_g", DEFAULT_FILAMENT0_PET_G_PER_BOTTLE
        )
    )
    if pet_bottle_yield_g <= 0:
        raise ValueError(f"Invalid filament0_pet_bottle_yield_g: {pet_bottle_yield_g}")

    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[dict[str, Any]] = []
    printer_id = str(spec["printer_id"])
    spec_version = str(spec["version"])
    generated_at = str(spec.get("spec_release_utc", "2026-12-30T00:00:00Z"))

    total_printed_pieces = 0
    total_printable_mass_g = 0.0
    total_print_time_min = 0

    for part in parts_spec:
        artifact_id = str(part["artifact_id"])
        filename = str(part["filename"])
        material = str(part["material"])
        qty = int(part["quantity_per_printer"])
        print_time_min = int(part["print_time_min"])
        expected_dims = [float(v) for v in part["dimensions_mm"]]
        builder = PART_BUILDERS.get(artifact_id)
        if builder is None:
            raise ValueError(f"Unknown Fab-0 part artifact_id: {artifact_id}")

        vertices, triangles = builder()
        mesh = verify_watertight_manifold(
            vertices,
            triangles,
            material=material,
            effective_infill_factor=effective_density,
        )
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

        part_mass_total_g = round(float(mesh["estimated_mass_g"]) * qty, 2)
        part_time_total_min = print_time_min * qty
        total_printed_pieces += qty
        total_printable_mass_g = round(total_printable_mass_g + part_mass_total_g, 2)
        total_print_time_min += part_time_total_min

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
                "total_mass_g_per_printer": part_mass_total_g,
                "print_time_min": print_time_min,
                "total_print_time_min_per_printer": part_time_total_min,
                "material": material,
                "quantity_per_printer": qty,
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

    estimated_print_hours = round(total_print_time_min / 60.0, 2)
    pet_bottles_exact = round(total_printable_mass_g / pet_bottle_yield_g, 2)
    pet_bottles_ceil = math.ceil(total_printable_mass_g / pet_bottle_yield_g)

    manifest: dict[str, Any] = {
        "ok": True,
        "schema": "rwap.catalog.v1",
        "catalog_id": "rwc-fab0-self-replication-cad",
        "printer_id": printer_id,
        "spec_version": spec_version,
        "generated_at": generated_at,
        "kit_summary": {
            "unique_printable_parts": len(artifacts),
            "total_printed_pieces": total_printed_pieces,
            "total_printable_mass_g": total_printable_mass_g,
            "total_print_time_min": total_print_time_min,
            "estimated_print_hours": estimated_print_hours,
            "filament0_pet_bottle_yield_g": pet_bottle_yield_g,
            "pet_bottles_equivalent": pet_bottles_exact,
            "pet_bottles_recommended_ceil": pet_bottles_ceil,
        },
        "artifacts": artifacts,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _atomic_write_bytes(out_dir / "fab0_artifacts_manifest.json", manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile all 12 watertight binary STLs and rwap.catalog.v1 manifest for RWC Fab-0."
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
