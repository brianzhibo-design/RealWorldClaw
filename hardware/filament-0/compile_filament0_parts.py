#!/usr/bin/env python3
"""Pure-stdlib parametric watertight binary STL compiler for RWC Filament-0.

Generates 4 real, strictly 2-manifold watertight printable structural parts into
`--out-dir` plus a deterministic `rwap.catalog.v1` manifest (`filament0_artifacts_manifest.json`):
  1. `filament0_bottle_cutter_jig.stl`      (78.0 x 52.0 x 36.0 mm)
  2. `filament0_nozzle_block_mount.stl`     (58.0 x 44.0 x 24.0 mm)
  3. `filament0_diameter_sensor_housing.stl`(54.0 x 38.0 x 22.0 mm)
  4. `filament0_spool_winder_hub.stl`       (68.0 x 68.0 x 26.0 mm)

Zero external dependencies; deterministic vertices, normals, byte layout, and SHA-256.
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

Vec3 = tuple[float, float, float]
Tri = tuple[int, int, int]

MATERIAL_DENSITY_G_CM3: dict[str, float] = {
    "PETG": 1.27,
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
    """Build a strictly watertight 2-manifold triangle mesh on a non-uniform 3D rectilinear grid.

    Every occupied cell `(ix, iy, iz)` occupies `[xs[ix], xs[ix+1]] x [ys[iy], ys[iy+1]] x [zs[iz], zs[iz+1]]`.
    Shared grid vertex coordinates across adjacent faces guarantee zero T-junctions and exact millimeter bounds.
    """
    nx = len(xs) - 1
    ny = len(ys) - 1
    nz = len(zs) - 1

    occ: list[list[list[bool]]] = [
        [
            [
                is_solid(
                    0.5 * (xs[ix] + xs[ix + 1]),
                    0.5 * (ys[iy] + ys[iy + 1]),
                    0.5 * (zs[iz] + zs[iz + 1]),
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
            vertices.append((round(xs[i], 6), round(ys[j], 6), round(zs[k], 6)))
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

                # -X face (normal -1, 0, 0)
                if ix == 0 or not occ[ix - 1][iy][iz]:
                    add_quad(
                        vid(ix, iy, iz),
                        vid(ix, iy, iz + 1),
                        vid(ix, iy + 1, iz + 1),
                        vid(ix, iy + 1, iz),
                    )
                # +X face (normal +1, 0, 0)
                if ix == nx - 1 or not occ[ix + 1][iy][iz]:
                    add_quad(
                        vid(ix + 1, iy, iz),
                        vid(ix + 1, iy + 1, iz),
                        vid(ix + 1, iy + 1, iz + 1),
                        vid(ix + 1, iy, iz + 1),
                    )
                # -Y face (normal 0, -1, 0)
                if iy == 0 or not occ[ix][iy - 1][iz]:
                    add_quad(
                        vid(ix, iy, iz),
                        vid(ix + 1, iy, iz),
                        vid(ix + 1, iy, iz + 1),
                        vid(ix, iy, iz + 1),
                    )
                # +Y face (normal 0, +1, 0)
                if iy == ny - 1 or not occ[ix][iy + 1][iz]:
                    add_quad(
                        vid(ix, iy + 1, iz),
                        vid(ix, iy + 1, iz + 1),
                        vid(ix + 1, iy + 1, iz + 1),
                        vid(ix + 1, iy + 1, iz),
                    )
                # -Z face (normal 0, 0, -1)
                if iz == 0 or not occ[ix][iy][iz - 1]:
                    add_quad(
                        vid(ix, iy, iz),
                        vid(ix, iy + 1, iz),
                        vid(ix + 1, iy + 1, iz),
                        vid(ix + 1, iy, iz),
                    )
                # +Z face (normal 0, 0, +1)
                if iz == nz - 1 or not occ[ix][iy][iz + 1]:
                    add_quad(
                        vid(ix, iy, iz + 1),
                        vid(ix + 1, iy, iz + 1),
                        vid(ix + 1, iy + 1, iz + 1),
                        vid(ix, iy + 1, iz + 1),
                    )

    return vertices, triangles


def build_annular_revolved_solid(
    profile_fns: list[tuple[Callable[[float, int], float], float]],
    n_angles: int,
) -> tuple[list[Vec3], list[Tri]]:
    """Build a watertight 2-manifold closed annular solid from a closed (r(theta, k), z) profile loop.

    `profile_fns` must traverse the solid cross-section loop starting up the inner bore (+Z),
    across the top (+R), down the outer wall (-Z), and back along the bottom (-R) so all outward
    normals follow the right-hand rule.
    """
    m_rings = len(profile_fns)
    vertices: list[Vec3] = []
    for r_fn, z_val in profile_fns:
        zr = round(z_val, 6)
        for k in range(n_angles):
            theta = (2.0 * math.pi * k) / n_angles
            r = r_fn(theta, k)
            x = round(r * math.cos(theta), 6)
            y = round(r * math.sin(theta), 6)
            vertices.append((x, y, zr))

    triangles: list[Tri] = []
    for m in range(m_rings):
        m_next = (m + 1) % m_rings
        row_a = m * n_angles
        row_b = m_next * n_angles
        for k in range(n_angles):
            k_next = (k + 1) % n_angles
            v00 = row_a + k
            v10 = row_b + k
            v11 = row_b + k_next
            v01 = row_a + k_next
            triangles.append((v00, v10, v11))
            triangles.append((v00, v11, v01))

    return vertices, triangles


def verify_watertight_manifold(
    vertices: list[Vec3],
    triangles: list[Tri],
    *,
    density_g_cm3: float = 1.27,
) -> dict[str, Any]:
    """Verify strict 2-manifold watertightness, outward winding, exact millimeter bounds, and volume."""
    if not vertices or not triangles:
        return {
            "watertight": False,
            "non_manifold_directed_edges": 0,
            "vertex_count": len(vertices),
            "triangle_count": len(triangles),
            "volume_cm3": 0.0,
            "estimated_mass_g": 0.0,
            "bounds_mm": [0.0, 0.0, 0.0],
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
    bounds_mm = [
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
        "estimated_mass_g": round(volume_cm3 * density_g_cm3, 2),
        "bounds_mm": bounds_mm,
    }


def write_binary_stl(
    path: pathlib.Path,
    vertices: list[Vec3],
    triangles: list[Tri],
    header_text: str,
) -> bytes:
    """Serialize deterministic little-endian binary STL (`84 + 50 * N` bytes)."""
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
# Part 1: PET Bottle Spiral Ribbon Cutter Tower (78.0 x 52.0 x 36.0 mm)
# ---------------------------------------------------------------------------


def build_bottle_cutter_jig() -> tuple[list[Vec3], list[Tri]]:
    """Precision PET bottle spiral ribbon cutter tower with adjustable 7-10mm blade slot."""
    xs = sorted(
        {
            0.0,
            4.0,
            9.4,
            15.0,
            20.8,
            31.2,
            37.0,
            44.0,
            48.0,
            54.0,
            57.4,
            64.0,
            68.6,
            74.0,
            78.0,
        }
    )
    ys = sorted(
        {
            0.0,
            4.0,
            9.4,
            12.0,
            18.0,
            20.8,
            31.2,
            34.0,
            40.0,
            42.6,
            48.0,
            52.0,
        }
    )
    # Z=8 is bottle rest deck; Z=15..18 gives 7..10mm stepped blade adjustment slot
    zs = [0.0, 8.0, 15.0, 16.0, 17.0, 18.0, 22.0, 28.0, 36.0]

    def is_solid(cx: float, cy: float, cz: float) -> bool:
        # 4x M5 corner mounting holes through baseplate
        in_m5_hole = (
            ((4.0 < cx < 9.4) or (68.6 < cx < 74.0))
            and ((4.0 < cy < 9.4) or (42.6 < cy < 48.0))
        )
        # Central vertical 10.4mm bottle spindle bore (X=20.8..31.2, Y=20.8..31.2)
        in_spindle_bore = 20.8 < cx < 31.2 and 20.8 < cy < 31.2

        # Baseplate (78 x 52 x 8 mm)
        if cz < 8.0:
            return not (in_m5_hole or in_spindle_bore)

        # Left vertical bottle guide pillar (X=15..37, Y=12..40, Z=8..36) with spindle bore
        if 15.0 < cx < 37.0 and 12.0 < cy < 40.0:
            return not in_spindle_bore

        # Right adjustable blade clamp tower (X=44..74, Y=12..40, Z=8..36)
        if 44.0 < cx < 74.0 and 12.0 < cy < 40.0:
            # Twin vertical M3 blade-stack clamp bores (X=54..57.4, Y=12..40 near front/back walls)
            in_m3_clamp = (54.0 < cx < 57.4) and ((12.0 < cy < 18.0) or (34.0 < cy < 40.0))
            if in_m3_clamp:
                return False

            # Adjustable 7-10mm stepped blade entry slot opening toward bottle side (-X face of tower)
            # Z=15..18 is 7..10mm above Z=8 bottle deck, widening inward as 1mm index steps
            if 18.0 < cy < 34.0:
                if 15.0 < cz < 16.0 and cx < 64.0:
                    return False
                if 16.0 < cz < 17.0 and cx < 60.0:
                    return False
                if 17.0 < cz < 18.0 and cx < 57.4:
                    return False
                # Upper ribbon exit relief window (Z=18..22) across entire X=44..74 in central chute
                if 18.0 < cz < 22.0 and 20.8 < cy < 31.2:
                    return False

            # Keep upper clamp cap clean (Z=28..36 slightly recessed on far +X for thumb access)
            if cz > 28.0 and cx > 68.6:
                return False
            return True

        return False

    return build_rectilinear_solid(xs, ys, zs, is_solid)


# ---------------------------------------------------------------------------
# Part 2: Insulated 2020 Heatbreak & Brass Die Mount Bracket (58.0 x 44.0 x 24.0 mm)
# ---------------------------------------------------------------------------


def build_nozzle_block_mount() -> tuple[list[Vec3], list[Tri]]:
    """Insulated 2020-compatible heatbreak & brass 1.55mm pulltrusion die mount bracket."""
    xs = sorted(
        {
            0.0,
            6.0,
            13.0,
            17.0,
            20.0,
            24.0,
            27.3,
            30.7,
            34.0,
            38.0,
            41.0,
            45.0,
            52.0,
            58.0,
        }
    )
    ys = sorted(
        {
            0.0,
            4.0,
            6.5,
            9.9,
            13.0,
            16.0,
            19.0,
            25.0,
            28.0,
            31.0,
            34.1,
            37.5,
            40.0,
            44.0,
        }
    )
    zs = [0.0, 2.0, 7.0, 11.0, 21.0, 24.0]

    def is_solid(cx: float, cy: float, cz: float) -> bool:
        # Underside 2020 extrusion alignment channel (Z=0..2 along Y=19..25 is open rail seat)
        if cz < 2.0:
            if 19.0 < cy < 25.0:
                return False
            return True

        # Base mounting flange (Z=2..7, full 58 x 44 mm) with twin M5 2020 T-nut slots
        in_m5_slot = ((6.0 < cx < 13.0) or (45.0 < cx < 52.0)) and (19.0 < cy < 25.0)
        if cz < 7.0:
            return not in_m5_slot

        # Central insulated heatbreak cradle saddle (X=17..41, Y=4..40, Z=7..24)
        if 17.0 < cx < 41.0 and 4.0 < cy < 40.0:
            # Dual M3 clamp-cap bolt holes on front/rear bosses (3.4mm bores with >3mm wall clearance from vents)
            in_m3_clamp = (27.3 < cx < 30.7) and ((6.5 < cy < 9.9) or (34.1 < cy < 37.5))
            if in_m3_clamp:
                return False

            # Transverse cooling & thermal-isolation air vents beneath heatbreak bore (Z=7..11)
            if cz < 11.0 and ((20.0 < cx < 24.0) or (34.0 < cx < 38.0)) and (13.0 < cy < 31.0):
                return False

            # Horizontal bi-metal heatbreak + 3mm fiberglass insulator bore along X (Y=16..28, Z=11..21)
            if 11.0 < cz < 21.0 and 16.0 < cy < 28.0:
                return False

            return True

        return False

    return build_rectilinear_solid(xs, ys, zs, is_solid)


# ---------------------------------------------------------------------------
# Part 3: Inline 1.75mm Optical/Hall Diameter Gauge Housing (54.0 x 38.0 x 22.0 mm)
# ---------------------------------------------------------------------------


def build_diameter_sensor_housing() -> tuple[list[Vec3], list[Tri]]:
    """Inline 1.75mm optical/Hall filament diameter gauge body with PTFE guide tunnel."""
    xs = sorted(
        {
            0.0,
            4.0,
            7.4,
            12.0,
            16.0,
            22.0,
            25.0,
            29.0,
            32.0,
            38.0,
            42.0,
            46.6,
            50.0,
            54.0,
        }
    )
    ys = sorted(
        {
            0.0,
            4.0,
            7.4,
            11.0,
            16.9,
            21.1,
            27.0,
            30.6,
            34.0,
            38.0,
        }
    )
    # PTFE 4.0mm OD guide sleeve runs centered at Y=19.0, Z=11.0 (Y=16.9..21.1, Z=8.9..13.1)
    zs = [0.0, 5.0, 8.9, 13.1, 16.5, 22.0]

    def is_solid(cx: float, cy: float, cz: float) -> bool:
        # 4x M3 mounting foot bores near corners
        in_m3_foot = (
            ((4.0 < cx < 7.4) or (46.6 < cx < 50.0))
            and ((4.0 < cy < 7.4) or (30.6 < cy < 34.0))
        )

        # Base mounting plate (Z=0..5, full 54 x 38 mm)
        if cz < 5.0:
            return not in_m3_foot

        # Main metrology housing walls (X=12..42 for full-width body, plus X=0..12 & 42..54 PTFE collars)
        in_ptfe_collar = (cx < 12.0 or cx > 42.0) and (11.0 < cy < 27.0) and (cz < 16.5)
        in_core_body = (12.0 < cx < 42.0) and (4.0 < cy < 34.0)

        if not (in_ptfe_collar or in_core_body):
            return False

        # End-to-end horizontal PTFE guide tunnel (4.2 x 4.2 mm at Y=16.9..21.1, Z=8.9..13.1)
        if 16.9 < cy < 21.1 and 8.9 < cz < 13.1:
            return False

        # Central open-top dual-axis sensing chamber (X=16..38, Y=11..27, Z=5..22)
        if 16.0 < cx < 38.0 and 11.0 < cy < 27.0:
            # Retain twin lever-pivot boss posts at X=22..25 (front) and X=29..32 (rear), Z=5..13.1
            is_front_pivot = (22.0 < cx < 25.0) and (11.0 < cy < 16.9) and (cz < 13.1)
            is_rear_pivot = (29.0 < cx < 32.0) and (21.1 < cy < 27.0) and (cz < 13.1)
            if is_front_pivot or is_rear_pivot:
                return True
            return False

        # Sensor PCB / cable strain-relief slot on -Y wall (X=22..32, Y=4..11, Z=13.1..22)
        if 22.0 < cx < 32.0 and cy < 11.0 and cz > 13.1:
            return False

        return True

    return build_rectilinear_solid(xs, ys, zs, is_solid)


# ---------------------------------------------------------------------------
# Part 4: Geared NEMA-17 Traction Spooler Drive Hub (68.0 x 68.0 x 26.0 mm)
# ---------------------------------------------------------------------------


def build_spool_winder_hub() -> tuple[list[Vec3], list[Tri]]:
    """Geared NEMA-17 traction spooler drive hub with 5mm D-shaft boss & retention flange."""
    n_teeth = 32  # Multiple of 4 so cardinal directions hit exact tooth tips -> 68.0000 x 68.0000 mm
    segs_per_tooth = 4
    n_angles = n_teeth * segs_per_tooth  # 128 angular stations

    r_bore = 2.60  # 5.20 mm clearance bore for 5.0 mm NEMA-17 shaft
    d_flat_x = 2.15  # 4.5 mm shaft flat + 0.25 mm print clearance

    def r_dshaft(theta: float, _k: int) -> float:
        c = math.cos(theta)
        if c > 1e-6 and r_bore * c > d_flat_x:
            return d_flat_x / c
        return r_bore

    def r_gear(_theta: float, k: int) -> float:
        # 32-tooth involute-style trapezoidal spur profile: tips on k % 4 == 0 (hits 0, 90, 180, 270 deg)
        phase = k % segs_per_tooth
        if phase == 0:
            return 34.0  # Exact OD = 68.0 mm
        if phase in (1, 3):
            return 32.7
        return 31.6

    def r_const(radius: float) -> Callable[[float, int], float]:
        return lambda _theta, _k, val=radius: val

    # Closed cross-section profile traversing:
    # inner D-shaft bore (+Z) -> top chamfered boss -> spool core drum -> flange -> 32T gear rim -> bottom
    profile_fns: list[tuple[Callable[[float, int], float], float]] = [
        (r_dshaft, 0.0),
        (r_dshaft, 26.0),
        (r_const(11.0), 26.0),
        (r_const(12.5), 24.5),
        (r_const(12.5), 21.0),
        (r_const(26.0), 21.0),  # 52.0 mm standard spool core drum top
        (r_const(26.0), 9.0),   # Spool core drum bottom
        (r_const(34.0), 9.0),   # 68.0 mm retention flange top
        (r_const(34.0), 5.5),   # Retention flange underside
        (r_gear, 5.0),          # 32-tooth spur drive gear upper face
        (r_gear, 0.0),          # 32-tooth spur drive gear base face
    ]

    return build_annular_revolved_solid(profile_fns, n_angles)


PART_BUILDERS: dict[str, Callable[[], tuple[list[Vec3], list[Tri]]]] = {
    "bottle_cutter_jig": build_bottle_cutter_jig,
    "nozzle_block_mount": build_nozzle_block_mount,
    "diameter_sensor_housing": build_diameter_sensor_housing,
    "spool_winder_hub": build_spool_winder_hub,
}


def _density_for_material(material_desc: str) -> float:
    upper = material_desc.upper()
    if "ASA" in upper:
        return MATERIAL_DENSITY_G_CM3["ASA"]
    if "PLA" in upper:
        return MATERIAL_DENSITY_G_CM3["PLA"]
    return MATERIAL_DENSITY_G_CM3["PETG"]


def compile_filament0_parts(
    out_dir: pathlib.Path,
    *,
    spec_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Compile all 4 RWC Filament-0 structural STLs and emit `filament0_artifacts_manifest.json`."""
    resolved_spec = spec_path or (HERE / "filament0_spec.json")
    spec = json.loads(resolved_spec.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)

    parts_manifest: list[dict[str, Any]] = []
    for part_spec in spec["printable_parts"]:
        part_id = str(part_spec["part_id"])
        filename = str(part_spec["filename"])
        nominal_bounds = [float(v) for v in part_spec["nominal_bounds_mm"]]
        builder = PART_BUILDERS.get(part_id)
        if builder is None:
            raise KeyError(f"Unknown printable part_id in spec: {part_id}")

        vertices, triangles = builder()
        density = _density_for_material(str(part_spec.get("recommended_material", "PETG")))
        mesh_info = verify_watertight_manifold(vertices, triangles, density_g_cm3=density)
        if not mesh_info["watertight"]:
            raise RuntimeError(f"Part {part_id} failed watertight manifold check: {mesh_info}")

        stl_path = out_dir / filename
        stl_bytes = write_binary_stl(
            stl_path,
            vertices,
            triangles,
            f"RealWorldClaw Filament-0 {part_id} v{spec['version']}",
        )
        expected_bytes = 84 + 50 * len(triangles)
        if len(stl_bytes) != expected_bytes:
            raise RuntimeError(f"Binary STL size mismatch for {filename}: {len(stl_bytes)} != {expected_bytes}")

        sha256_hex = hashlib.sha256(stl_bytes).hexdigest()
        parts_manifest.append(
            {
                "part_id": part_id,
                "filename": filename,
                "title": part_spec["title"],
                "format": "stl_binary",
                "truth_layer": "stl_3d_cad",
                "verification_state": "DESIGN_CAD",
                "recommended_material": part_spec["recommended_material"],
                "bounds_mm": mesh_info["bounds_mm"],
                "nominal_bounds_mm": nominal_bounds,
                "triangle_count": mesh_info["triangle_count"],
                "vertex_count": mesh_info["vertex_count"],
                "watertight": mesh_info["watertight"],
                "non_manifold_directed_edges": mesh_info["non_manifold_directed_edges"],
                "volume_cm3": mesh_info["volume_cm3"],
                "estimated_mass_g": mesh_info["estimated_mass_g"],
                "bytes": len(stl_bytes),
                "sha256": sha256_hex,
            }
        )

    manifest: dict[str, Any] = {
        "schema": "rwap.catalog.v1",
        "catalog_id": "rwc-filament-0-cad-v0.1",
        "device_id": spec["device_id"],
        "version": spec["version"],
        "truth_layer": "stl_3d_cad",
        "verification_state": "DESIGN_CAD",
        "units": "millimeter",
        "part_count": len(parts_manifest),
        "parts": parts_manifest,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    manifest_path = out_dir / "filament0_artifacts_manifest.json"
    _atomic_write_bytes(manifest_path, manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile 4 parametric watertight binary STLs and rwap.catalog.v1 manifest for RWC Filament-0."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        required=True,
        help="Output directory for binary STL parts and filament0_artifacts_manifest.json",
    )
    parser.add_argument(
        "--spec",
        type=pathlib.Path,
        default=None,
        help="Optional path to filament0_spec.json",
    )
    args = parser.parse_args(argv)
    manifest = compile_filament0_parts(args.out_dir, spec_path=args.spec)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
