#!/usr/bin/env python3
"""Pure-stdlib watertight 3D rectilinear CAD kernel, STL I/O, and manifold verifier.

Designed for RWC Industrial Node-1 mechanical deliverables:
  - Zero external Python dependencies (runs cleanly on stock CPython 3.11+)
  - Exact rectilinear CSG solid builder with built-in 2x2 pinch-edge rejection
  - Deterministic little-endian binary STL writer and independent STL parser
  - 7-invariant topological manifold verifier (boundary edges, non-manifold edges,
    orientation pairing, non-manifold vertices, degenerate triangles, connected
    components, signed volume & bounding box)
  - Standards-based builders for EN 60715 35mm DIN-rail clip and PCI-SIG Full-Size
    Mini-PCIe (50.95 x 30.0 mm) carrier fit-check volume + M2 standoffs.
"""
from __future__ import annotations

import hashlib
import math
import os
import pathlib
import secrets
import struct
from collections import Counter, defaultdict, deque
from collections.abc import Callable
from typing import Any

Vec3 = tuple[float, float, float]
Tri = tuple[int, int, int]


def atomic_write_bytes(path: pathlib.Path, data: bytes) -> None:
    """Atomically write bytes to disk without following symlinks."""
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


def atomic_write_text(path: pathlib.Path, text: str) -> None:
    """Atomically write UTF-8 text to disk."""
    atomic_write_bytes(path, text.encode("utf-8"))


def clean_axis_coords(coords: list[float], min_step_mm: float = 0.005) -> list[float]:
    """Sort and deduplicate axis split coordinates while preventing degenerate slivers."""
    rounded = sorted({round(float(v), 4) for v in coords})
    if len(rounded) < 2:
        raise ValueError("Axis coordinate list must have at least 2 distinct values")
    cleaned = [rounded[0]]
    for val in rounded[1:]:
        if val - cleaned[-1] >= min_step_mm:
            cleaned.append(val)
    if cleaned[-1] != rounded[-1]:
        cleaned[-1] = rounded[-1]
    return cleaned


def _check_no_pinch_edges(
    occ: list[list[list[bool]]],
    xs: list[float],
    ys: list[float],
    zs: list[float],
) -> None:
    """Reject 2x2 diagonal checkerboard pinch edges that would create non-manifold seams."""
    nx = len(xs) - 1
    ny = len(ys) - 1
    nz = len(zs) - 1

    # Z-aligned edges: check XY 2x2 neighborhoods
    for ix in range(nx - 1):
        for iy in range(ny - 1):
            for iz in range(nz):
                a = occ[ix][iy][iz]
                b = occ[ix + 1][iy][iz]
                c = occ[ix][iy + 1][iz]
                d = occ[ix + 1][iy + 1][iz]
                if a == d and b == c and a != b:
                    raise ValueError(
                        f"Non-manifold Z-edge pinch detected at x={xs[ix + 1]}, y={ys[iy + 1]}, "
                        f"z=[{zs[iz]}, {zs[iz + 1]}]"
                    )

    # Y-aligned edges: check XZ 2x2 neighborhoods
    for ix in range(nx - 1):
        for iz in range(nz - 1):
            for iy in range(ny):
                a = occ[ix][iy][iz]
                b = occ[ix + 1][iy][iz]
                c = occ[ix][iy][iz + 1]
                d = occ[ix + 1][iy][iz + 1]
                if a == d and b == c and a != b:
                    raise ValueError(
                        f"Non-manifold Y-edge pinch detected at x={xs[ix + 1]}, "
                        f"y=[{ys[iy]}, {ys[iy + 1]}], z={zs[iz + 1]}"
                    )

    # X-aligned edges: check YZ 2x2 neighborhoods
    for iy in range(ny - 1):
        for iz in range(nz - 1):
            for ix in range(nx):
                a = occ[ix][iy][iz]
                b = occ[ix][iy + 1][iz]
                c = occ[ix][iy][iz + 1]
                d = occ[ix][iy + 1][iz + 1]
                if a == d and b == c and a != b:
                    raise ValueError(
                        f"Non-manifold X-edge pinch detected at x=[{xs[ix]}, {xs[ix + 1]}], "
                        f"y={ys[iy + 1]}, z={zs[iz + 1]}"
                    )


def build_rectilinear_solid(
    xs: list[float],
    ys: list[float],
    zs: list[float],
    is_solid: Callable[[float, float, float], bool],
) -> tuple[list[Vec3], list[Tri]]:
    """Build a strictly watertight 2-manifold triangle mesh from a 3D rectilinear grid.

    Every exposed boundary face is emitted with right-handed outward CCW winding,
    sharing exact grid vertices so there are zero T-junctions and zero cracks.
    """
    xs_s = clean_axis_coords(xs)
    ys_s = clean_axis_coords(ys)
    zs_s = clean_axis_coords(zs)
    nx, ny, nz = len(xs_s) - 1, len(ys_s) - 1, len(zs_s) - 1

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

    _check_no_pinch_edges(occ, xs_s, ys_s, zs_s)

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


def write_binary_stl(
    path: pathlib.Path,
    vertices: list[Vec3],
    triangles: list[Tri],
    header_text: str,
) -> tuple[bytes, str]:
    """Write deterministic IEEE-754 little-endian binary STL and return (bytes, sha256)."""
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
    atomic_write_bytes(path, data)
    return data, hashlib.sha256(data).hexdigest()


def read_binary_stl(path: pathlib.Path) -> tuple[str, list[Vec3], list[Tri]]:
    """Read and weld vertices from a binary STL file on disk."""
    raw = path.read_bytes()
    if len(raw) < 84:
        raise ValueError(f"{path.name}: STL file too small ({len(raw)} bytes)")
    header = raw[:80].decode("ascii", errors="replace").strip()
    (tri_count,) = struct.unpack_from("<I", raw, 80)
    expected_len = 84 + 50 * tri_count
    if len(raw) != expected_len:
        raise ValueError(
            f"{path.name}: binary STL size mismatch ({len(raw)} != {expected_len} for {tri_count} tris)"
        )

    vert_map: dict[tuple[float, float, float], int] = {}
    vertices: list[Vec3] = []
    triangles: list[Tri] = []

    def get_vid(x: float, y: float, z: float) -> int:
        key = (round(x, 4), round(y, 4), round(z, 4))
        idx = vert_map.get(key)
        if idx is None:
            idx = len(vertices)
            vertices.append(key)
            vert_map[key] = idx
        return idx

    offset = 84
    for _ in range(tri_count):
        vals = struct.unpack_from("<12fH", raw, offset)
        offset += 50
        v0 = get_vid(vals[3], vals[4], vals[5])
        v1 = get_vid(vals[6], vals[7], vals[8])
        v2 = get_vid(vals[9], vals[10], vals[11])
        triangles.append((v0, v1, v2))

    return header, vertices, triangles


def verify_manifold_mesh(vertices: list[Vec3], triangles: list[Tri]) -> dict[str, Any]:
    """Run strict 7-invariant topological & geometric manifold verification."""
    if not vertices or not triangles:
        return {
            "watertight": False,
            "vertex_count": len(vertices),
            "triangle_count": len(triangles),
            "boundary_edges": 0,
            "non_manifold_edges": 0,
            "orientation_errors": 0,
            "non_manifold_vertices": 0,
            "degenerate_triangles": 0,
            "connected_components": 0,
            "signed_volume_mm3": 0.0,
            "volume_cm3": 0.0,
            "bbox_min_mm": [0.0, 0.0, 0.0],
            "bbox_max_mm": [0.0, 0.0, 0.0],
            "bbox_size_mm": [0.0, 0.0, 0.0],
        }

    directed_edges: Counter[tuple[int, int]] = Counter()
    undirected_tris: dict[tuple[int, int], list[int]] = defaultdict(list)
    vertex_tris: dict[int, list[int]] = defaultdict(list)
    signed_vol_6 = 0.0
    degenerate = 0

    for t_idx, (a, b, c) in enumerate(triangles):
        directed_edges[(a, b)] += 1
        directed_edges[(b, c)] += 1
        directed_edges[(c, a)] += 1
        for u, v in ((a, b), (b, c), (c, a)):
            ek = (u, v) if u < v else (v, u)
            undirected_tris[ek].append(t_idx)
        vertex_tris[a].append(t_idx)
        vertex_tris[b].append(t_idx)
        vertex_tris[c].append(t_idx)

        va, vb, vc = vertices[a], vertices[b], vertices[c]
        ux, uy, uz = vb[0] - va[0], vb[1] - va[1], vb[2] - va[2]
        wx, wy, wz = vc[0] - va[0], vc[1] - va[1], vc[2] - va[2]
        cx = uy * wz - uz * wy
        cy = uz * wx - ux * wz
        cz = ux * wy - uy * wx
        if math.sqrt(cx * cx + cy * cy + cz * cz) <= 1e-9:
            degenerate += 1

        signed_vol_6 += (
            va[0] * (vb[1] * vc[2] - vb[2] * vc[1])
            + va[1] * (vb[2] * vc[0] - vb[0] * vc[2])
            + va[2] * (vb[0] * vc[1] - vb[1] * vc[0])
        )

    boundary_edges = sum(1 for tris in undirected_tris.values() if len(tris) == 1)
    non_manifold_edges = sum(1 for tris in undirected_tris.values() if len(tris) > 2)
    orientation_errors = sum(
        1
        for (u, v), cnt in directed_edges.items()
        if cnt != 1 or directed_edges.get((v, u), 0) != 1
    )

    # Check single topological umbrella at every vertex (no pinched vertices)
    non_manifold_vertices = 0
    for v_idx, inc_tris in vertex_tris.items():
        if not inc_tris:
            continue
        link_adj: dict[int, list[int]] = defaultdict(list)
        for t_idx in inc_tris:
            a, b, c = triangles[t_idx]
            others = [x for x in (a, b, c) if x != v_idx]
            if len(others) != 2:
                non_manifold_vertices += 1
                break
            link_adj[others[0]].append(others[1])
            link_adj[others[1]].append(others[0])
        else:
            if any(len(nbs) != 2 for nbs in link_adj.values()):
                non_manifold_vertices += 1
                continue
            start = next(iter(link_adj))
            visited = {start}
            q = deque([start])
            while q:
                cur = q.popleft()
                for nb in link_adj[cur]:
                    if nb not in visited:
                        visited.add(nb)
                        q.append(nb)
            if len(visited) != len(link_adj):
                non_manifold_vertices += 1

    # Connected components across edge-sharing triangles
    seen_tris = [False] * len(triangles)
    components = 0
    tri_adj: list[list[int]] = [[] for _ in range(len(triangles))]
    for tris in undirected_tris.values():
        if len(tris) == 2:
            t0, t1 = tris
            tri_adj[t0].append(t1)
            tri_adj[t1].append(t0)

    for start_t in range(len(triangles)):
        if seen_tris[start_t]:
            continue
        components += 1
        seen_tris[start_t] = True
        q_t = deque([start_t])
        while q_t:
            cur_t = q_t.popleft()
            for nb_t in tri_adj[cur_t]:
                if not seen_tris[nb_t]:
                    seen_tris[nb_t] = True
                    q_t.append(nb_t)

    xs = [v[0] for v in vertices]
    ys = [v[1] for v in vertices]
    zs = [v[2] for v in vertices]
    bmin = [round(min(xs), 4), round(min(ys), 4), round(min(zs), 4)]
    bmax = [round(max(xs), 4), round(max(ys), 4), round(max(zs), 4)]
    bsize = [round(bmax[i] - bmin[i], 4) for i in range(3)]
    vol_mm3 = signed_vol_6 / 6.0

    watertight = (
        len(triangles) > 0
        and boundary_edges == 0
        and non_manifold_edges == 0
        and orientation_errors == 0
        and non_manifold_vertices == 0
        and degenerate == 0
        and components == 1
        and vol_mm3 > 0.0
    )
    return {
        "watertight": watertight,
        "vertex_count": len(vertices),
        "triangle_count": len(triangles),
        "boundary_edges": boundary_edges,
        "non_manifold_edges": non_manifold_edges,
        "orientation_errors": orientation_errors,
        "non_manifold_vertices": non_manifold_vertices,
        "degenerate_triangles": degenerate,
        "connected_components": components,
        "signed_volume_mm3": round(vol_mm3, 3),
        "volume_cm3": round(vol_mm3 / 1000.0, 3),
        "bbox_min_mm": bmin,
        "bbox_max_mm": bmax,
        "bbox_size_mm": bsize,
    }


def build_din_rail_clip_mesh(
    *,
    width_x_mm: float = 44.0,
    height_y_mm: float = 52.0,
    depth_z_mm: float = 12.0,
    mount_hole_pitch_x_mm: float = 30.0,
) -> tuple[list[Vec3], list[Tri], dict[str, Any]]:
    """Build EN 60715 (TS-35) 35mm DIN-rail mounting clip with spring-retention latch.

    Coordinate frame:
      X: [0, 44.0] mm  — parallel to DIN rail longitudinal axis
      Y: [0, 52.0] mm  — across 35mm DIN rail height (rail throat Y in [8.3, 43.7] = 35.4mm)
      Z: [0, 12.0] mm  — chassis mounting face at Z=0, rail rear plane at Z=4.0, hook depth to Z=12.0
    """
    cx = width_x_mm / 2.0
    hx_l = round(cx - mount_hole_pitch_x_mm / 2.0, 4)
    hx_r = round(cx + mount_hole_pitch_x_mm / 2.0, 4)
    hy_mount = 26.0

    hole_half = 1.7  # 3.4mm M3 clearance bore
    cbore_half = 3.2  # 6.4mm M3 screw head counterbore

    # Relief slots separating the central compliant spring-retention arm from rigid side wings
    slot_l0, slot_l1 = 11.0, 14.0
    slot_r0, slot_r1 = 30.0, 33.0
    pry_x0, pry_x1 = 19.0, 25.0

    # EN 60715 TS-35 nominal 35.0mm + 0.4mm clearance = 35.4mm throat centered at Y=26.0
    rail_y_lo = 8.3
    rail_y_hi = 43.7
    upper_hook_tip_y = 41.2  # 2.5mm engagement over top rail flange
    lower_barb_tip_y = 10.6  # 2.3mm spring-retention overlap over bottom rail flange

    xs = [
        0.0,
        hx_l - cbore_half,
        hx_l - hole_half,
        hx_l + hole_half,
        hx_l + cbore_half,
        slot_l0,
        slot_l1,
        pry_x0,
        pry_x1,
        slot_r0,
        slot_r1,
        hx_r - cbore_half,
        hx_r - hole_half,
        hx_r + hole_half,
        hx_r + cbore_half,
        width_x_mm,
    ]
    ys = [
        0.0,
        4.0,
        5.0,
        rail_y_lo,
        lower_barb_tip_y,
        16.0,
        hy_mount - cbore_half,
        hy_mount - hole_half,
        hy_mount + hole_half,
        hy_mount + cbore_half,
        upper_hook_tip_y,
        rail_y_hi,
        48.0,
        height_y_mm,
    ]
    zs = [
        0.0,
        2.0,
        2.4,
        4.0,
        4.8,
        7.2,
        8.0,
        11.2,
        depth_z_mm,
    ]

    def is_solid(x: float, y: float, z: float) -> bool:
        # 1) Upper main backplate spanning full width (Y in [16.0, 48.0], Z in [0, 4.0])
        in_main_plate = (16.0 < y < 48.0) and (0.0 < z < 4.0)
        if in_main_plate:
            # Subtract twin M3 counterbored mounting holes
            for hx in (hx_l, hx_r):
                if abs(x - hx) < hole_half and abs(y - hy_mount) < hole_half:
                    return False
                if abs(x - hx) < cbore_half and abs(y - hy_mount) < cbore_half and z > 2.0:
                    return False
            return True

        # 2) Upper rigid TS-35 fixed hook jaw (Y in [41.2, 52.0])
        if 48.0 < y < height_y_mm and 0.0 < z < depth_z_mm:
            return True
        if rail_y_hi < y < 48.0 and 4.0 < z < depth_z_mm:
            return True
        if upper_hook_tip_y < y < rail_y_hi and 7.2 < z < depth_z_mm:
            return True

        # 3) Lower rigid side guide wings (X outside [11, 33], Y in [4.0, 16.0])
        in_side_wing = x < slot_l0 or x > slot_r1
        if in_side_wing:
            if 4.0 < y < 16.0 and 0.0 < z < 4.0:
                return True
            if 4.0 < y < rail_y_lo and 4.0 < z < 7.2:
                return True
            return False

        # 4) Central compliant spring-retention latch arm (X in [14.0, 30.0])
        in_spring_x = slot_l1 < x < slot_r0
        if in_spring_x:
            # Compliant flex beam from main plate down to pull tab
            if 0.0 < y < 16.0 and 0.0 < z < 2.4:
                return True
            # Lower pull-tab body with central flathead screwdriver pry slot
            if 0.0 < y < 5.0 and 2.4 < z < 11.2:
                if pry_x0 < x < pry_x1 and 4.8 < z < 8.0:
                    return False
                return True
            # Latch riser backing the lower rail edge
            if 5.0 < y < rail_y_lo and 2.4 < z < 11.2:
                return True
            # Snap-retention barb overhanging lower TS-35 rail flange
            if rail_y_lo < y < lower_barb_tip_y and 7.2 < z < 11.2:
                return True

        return False

    verts, tris = build_rectilinear_solid(xs, ys, zs, is_solid)
    meta = {
        "standard": "EN 60715 / IEC 60715 TS-35 (35x7.5mm & 35x15mm)",
        "envelope_mm": [width_x_mm, height_y_mm, depth_z_mm],
        "rail_throat_mm": round(rail_y_hi - rail_y_lo, 3),
        "upper_hook_overlap_mm": round(rail_y_hi - upper_hook_tip_y, 3),
        "lower_spring_barb_overlap_mm": round(lower_barb_tip_y - rail_y_lo, 3),
        "rail_flange_pocket_z_mm": 3.2,
        "mount_holes_m3_centers_xy_mm": [[hx_l, hy_mount], [hx_r, hy_mount]],
        "mount_hole_pitch_x_mm": mount_hole_pitch_x_mm,
        "pry_slot_mm": [round(pry_x1 - pry_x0, 2), 3.2],
    }
    return verts, tris, meta


def build_minipcie_carrier_mock_mesh(
    *,
    length_x_mm: float = 50.95,
    width_y_mm: float = 30.0,
    standoff_h_mm: float = 5.2,
    pcb_thick_mm: float = 1.0,
    shield_h_mm: float = 3.2,
) -> tuple[list[Vec3], list[Tri], dict[str, Any]]:
    """Build PCI-SIG Full-Size Mini-PCIe (50.95 x 30.0 mm) daughterboard mock + M2 standoffs.

    Coordinate frame:
      X: [0, 50.95] mm — 52-pin gold-finger edge at X=0 (with asymmetric keyway notch),
                         twin M2 mounting holes at X=48.05 mm
      Y: [0, 30.00] mm — M2 mounting hole centers at Y=2.90 mm & Y=27.10 mm (24.20 mm pitch)
      Z: [0,  9.40] mm — Z=0..5.20 socket & M2 standoff stack height, Z=5.20..6.20 card PCB,
                         Z=6.20..9.40 RF shield / component fit-check volume.
    """
    z_pcb_lo = round(standoff_h_mm, 4)
    z_pcb_hi = round(standoff_h_mm + pcb_thick_mm, 4)
    z_top = round(z_pcb_hi + shield_h_mm, 4)

    # PCI-SIG Mini-PCIe asymmetric card-edge keyway notch
    key_x_end = 4.0
    key_y0, key_y1 = 9.4, 10.9

    # Twin M2 retention holes & standoff bosses
    m2_x = 48.05
    m2_y_lo, m2_y_hi = 2.90, 27.10
    m2_hole_half = 1.1  # 2.2mm M2 clearance bore
    boss_x0 = 45.05
    boss_w_y = 5.8

    # Connector seating block under card edge (5.2H 52-pin socket envelope)
    conn_x_end = 6.0

    # Top RF module shield keepout envelope
    sh_x0, sh_x1 = 8.0, 44.0
    sh_y0, sh_y1 = 2.0, 28.0

    xs = [
        0.0,
        key_x_end,
        conn_x_end,
        sh_x0,
        sh_x1,
        boss_x0,
        m2_x - m2_hole_half,
        m2_x + m2_hole_half,
        length_x_mm,
    ]
    ys = [
        0.0,
        m2_y_lo - m2_hole_half,
        sh_y0,
        m2_y_lo + m2_hole_half,
        boss_w_y,
        key_y0,
        key_y1,
        round(width_y_mm - boss_w_y, 4),
        m2_y_hi - m2_hole_half,
        sh_y1,
        m2_y_hi + m2_hole_half,
        width_y_mm,
    ]
    zs = [0.0, z_pcb_lo, z_pcb_hi, z_top]

    def in_m2_hole(x: float, y: float) -> bool:
        return (
            abs(x - m2_x) < m2_hole_half
            and (abs(y - m2_y_lo) < m2_hole_half or abs(y - m2_y_hi) < m2_hole_half)
        )

    def in_keyway(x: float, y: float) -> bool:
        return x < key_x_end and key_y0 < y < key_y1

    def is_solid(x: float, y: float, z: float) -> bool:
        # 1) Full-size Mini-PCIe daughterboard PCB (Z in [5.2, 6.2])
        if z_pcb_lo < z < z_pcb_hi:
            if in_keyway(x, y) or in_m2_hole(x, y):
                return False
            return True

        # 2) Socket seat block + twin M2 standoffs beneath PCB (Z in [0, 5.2])
        if 0.0 < z < z_pcb_lo:
            if x < conn_x_end and not in_keyway(x, y):
                return True
            if x > boss_x0 and (y < boss_w_y or y > width_y_mm - boss_w_y):
                if in_m2_hole(x, y):
                    return False
                return True
            return False

        # 3) Top RF shield / component fit-check volume (Z in [6.2, 9.4])
        if z_pcb_hi < z < z_top:
            return sh_x0 < x < sh_x1 and sh_y0 < y < sh_y1

        return False

    verts, tris = build_rectilinear_solid(xs, ys, zs, is_solid)
    meta = {
        "standard": "PCI-SIG PCI Express Mini Card Full-Size (F1)",
        "envelope_mm": [length_x_mm, width_y_mm, z_top],
        "card_pcb_mm": [length_x_mm, width_y_mm, pcb_thick_mm],
        "standoff_height_mm": standoff_h_mm,
        "shield_envelope_mm": [round(sh_x1 - sh_x0, 2), round(sh_y1 - sh_y0, 2), shield_h_mm],
        "m2_mounting_holes_xy_mm": [[m2_x, m2_y_lo], [m2_x, m2_y_hi]],
        "m2_pitch_y_mm": round(m2_y_hi - m2_y_lo, 2),
        "keyway_notch_mm": {"x_depth_mm": key_x_end, "y_range_mm": [key_y0, key_y1]},
    }
    return verts, tris, meta
