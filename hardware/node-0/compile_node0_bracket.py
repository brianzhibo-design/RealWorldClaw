#!/usr/bin/env python3
"""Pure-stdlib parametric watertight STL CAD compiler for RWC Node-0 6061-T6 CNC Servo Bracket.

Compiles a deterministic, manifold-verified (`every edge shared by 2 opposite-winding
triangles`, positive volume, zero non-manifold seams) 3-axis CNC billet part matching the
Node-0 `64.0 x 46.0 x 28.0 mm` CNC routing preset:
  - Stock envelope: `64.0 x 46.0 x 28.0 mm` Aluminum `6061-T6` billet (`2.70 g/cm^3`)
  - Base mounting plate (`64.0 x 46.0 x 6.0 mm`) mating 1:1 with the Node-0 enclosure base
  - Upright servo mounting flange (`64.0 x 6.0 x 28.0 mm` along `+Y`) with central
    servo-horn / cable relief saddle (`20.0 x 4.0 mm` step to `Z = 24.0 mm`)
  - Twin symmetrical 45-degree reinforced cheek gusset webs (`5.0 mm` thick, `18.0 mm` run
    x `18.0 mm` rise) bracing the base-to-flange 90-degree L-channel junction
  - Machined base clearance pocket (`35.6 x 22.0 x 3.0 mm` deep, `3.0 mm` remaining floor)
  - Coaxial central shaft / pilot clearance through-bore (`7.0 x 7.0 mm` at `(32.0, 23.0)`)
    aligning with the Node-0 enclosure center pilot aperture (`6.20 mm` nominal)
  - Four symmetrical M3 base mounting through-holes (`3.2 x 3.2 mm` clearance apertures)
  - Built-in CNC DFM verifier (`min_wall_mm >= 2.0`, `max_aspect_ratio <= 4.0`,
    `stock_envelope_mm == [64.0, 46.0, 28.0]`, `material == "6061-T6"`,
    `sheet_metal_laser_eligible == False` when thickness `> 12.7 mm`).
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
from dataclasses import dataclass
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent

ALUMINUM_6061_T6_DENSITY_G_CM3 = 2.70
SHEET_METAL_LASER_MAX_THICKNESS_MM = 12.7
MIN_CNC_WALL_MM = 2.0
MAX_CNC_ASPECT_RATIO = 4.0
DEFAULT_ENDMILL_RADIUS_MM = 1.5  # 3.0 mm nominal flat endmill

Vec3 = tuple[float, float, float]
Tri = tuple[int, int, int]
CellZ = tuple[float, float]  # (z_at_y_front, z_at_y_back)


@dataclass(frozen=True)
class BracketParams:
    """Parametric dimensions for the RWC Node-0 6061-T6 L-channel CNC servo bracket."""

    length_x_mm: float = 64.0
    width_y_mm: float = 46.0
    height_z_mm: float = 28.0
    base_thickness_mm: float = 6.0
    flange_thickness_mm: float = 6.0
    saddle_width_mm: float = 20.0
    saddle_depth_mm: float = 4.0
    gusset_thickness_mm: float = 5.0
    gusset_run_mm: float = 18.0
    gusset_rise_mm: float = 18.0
    pocket_x0_mm: float = 14.2
    pocket_x1_mm: float = 49.8
    pocket_y0_mm: float = 12.0
    pocket_y1_mm: float = 34.0
    pocket_depth_mm: float = 3.0
    pilot_bore_mm: float = 7.0
    mount_hole_mm: float = 3.2
    mount_hole_x_inset_mm: float = 9.6
    mount_hole_y_front_mm: float = 6.0
    mount_hole_y_rear_mm: float = 34.0
    min_internal_radius_mm: float = DEFAULT_ENDMILL_RADIUS_MM
    material: str = "6061-T6"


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


def build_ramped_heightfield_solid(
    xs: list[float],
    ys: list[float],
    z_cells: list[list[CellZ]],
) -> tuple[list[Vec3], list[Tri]]:
    """Build a strictly watertight 2-manifold mesh from a Y-ramped rectilinear heightfield on Z=0.

    Each cell `(ix, iy)` has `(z_front, z_back)` giving its top elevation at `y = ys[iy]` and
    `y = ys[iy+1]`. Flat cells have `z_front == z_back`; through-holes have `(0.0, 0.0)`;
    gusset ramps have `0 < z_front < z_back` with flat neighbors at height `<= z_front` along X.
    Shared vertices across all Z splits guarantee 0 non-manifold edges and 0 T-junctions.
    """
    nx = len(xs) - 1
    ny = len(ys) - 1

    global_zs = sorted(
        {0.0}
        | {round(z, 6) for row in z_cells for (zf, zb) in row for z in (zf, zb) if z > 0.0}
    )

    vert_index: dict[tuple[int, int, float], int] = {}
    vertices: list[Vec3] = []

    def vid(i: int, j: int, z: float) -> int:
        zr = round(z, 6)
        key = (i, j, zr)
        idx = vert_index.get(key)
        if idx is None:
            idx = len(vertices)
            vertices.append((round(xs[i], 6), round(ys[j], 6), zr))
            vert_index[key] = idx
        return idx

    triangles: list[Tri] = []

    def add_quad(v0: int, v1: int, v2: int, v3: int) -> None:
        triangles.append((v0, v1, v2))
        triangles.append((v0, v2, v3))

    # 1) Bottom (-Z) and Top (+Z / sloped) faces for every occupied cell
    for ix in range(nx):
        for iy in range(ny):
            zf, zb = round(z_cells[ix][iy][0], 6), round(z_cells[ix][iy][1], 6)
            if zf <= 0.0 and zb <= 0.0:
                continue
            b00 = vid(ix, iy, 0.0)
            b10 = vid(ix + 1, iy, 0.0)
            b11 = vid(ix + 1, iy + 1, 0.0)
            b01 = vid(ix, iy + 1, 0.0)
            add_quad(b00, b01, b11, b10)

            t00 = vid(ix, iy, zf)
            t10 = vid(ix + 1, iy, zf)
            t11 = vid(ix + 1, iy + 1, zb)
            t01 = vid(ix, iy + 1, zb)
            add_quad(t00, t10, t11, t01)

    # 2) Vertical walls along X-gridlines (faces perpendicular to X, normal +X or -X)
    for i in range(nx + 1):
        for iy in range(ny):
            lf, lb = (round(z_cells[i - 1][iy][0], 6), round(z_cells[i - 1][iy][1], 6)) if i > 0 else (0.0, 0.0)
            rf, rb = (round(z_cells[i][iy][0], 6), round(z_cells[i][iy][1], 6)) if i < nx else (0.0, 0.0)

            left_sloped = abs(lb - lf) >= 1e-9
            right_sloped = abs(rb - rf) >= 1e-9

            if not left_sloped and not right_sloped:
                if abs(lf - rf) < 1e-9:
                    continue
                z_lo, z_hi = min(lf, rf), max(lf, rf)
                splits = [z for z in global_zs if z_lo - 1e-9 <= z <= z_hi + 1e-9]
                for s in range(len(splits) - 1):
                    za, zb_s = splits[s], splits[s + 1]
                    if zb_s - za < 1e-9:
                        continue
                    p00 = vid(i, iy, za)
                    p01 = vid(i, iy + 1, za)
                    p11 = vid(i, iy + 1, zb_s)
                    p10 = vid(i, iy, zb_s)
                    if lf > rf:
                        add_quad(p00, p01, p11, p10)
                    else:
                        add_quad(p00, p10, p11, p01)
            elif left_sloped and not right_sloped:
                if not (rf <= lf + 1e-9 and lf < lb):
                    raise ValueError(f"Unsupported ramp neighbor transition on X-gridline {i}: L={(lf, lb)}, R={(rf, rb)}")
                # Lower rectangular skirt between rf and lf
                if lf - rf >= 1e-9:
                    splits = [z for z in global_zs if rf - 1e-9 <= z <= lf + 1e-9]
                    for s in range(len(splits) - 1):
                        za, zb_s = splits[s], splits[s + 1]
                        if zb_s - za < 1e-9:
                            continue
                        add_quad(vid(i, iy, za), vid(i, iy + 1, za), vid(i, iy + 1, zb_s), vid(i, iy, zb_s))
                # Upper triangular gusset cheek (outward normal +X) fanned to match back-wall Z splits
                apex = vid(i, iy, lf)
                ramp_splits = [z for z in global_zs if lf - 1e-9 <= z <= lb + 1e-9]
                for s in range(len(ramp_splits) - 1):
                    za, zb_s = ramp_splits[s], ramp_splits[s + 1]
                    if zb_s - za < 1e-9:
                        continue
                    triangles.append((apex, vid(i, iy + 1, za), vid(i, iy + 1, zb_s)))
            elif right_sloped and not left_sloped:
                if not (lf <= rf + 1e-9 and rf < rb):
                    raise ValueError(f"Unsupported ramp neighbor transition on X-gridline {i}: L={(lf, lb)}, R={(rf, rb)}")
                if rf - lf >= 1e-9:
                    splits = [z for z in global_zs if lf - 1e-9 <= z <= rf + 1e-9]
                    for s in range(len(splits) - 1):
                        za, zb_s = splits[s], splits[s + 1]
                        if zb_s - za < 1e-9:
                            continue
                        add_quad(vid(i, iy, za), vid(i, iy, zb_s), vid(i, iy + 1, zb_s), vid(i, iy + 1, za))
                # Upper triangular gusset cheek (outward normal -X)
                apex = vid(i, iy, rf)
                ramp_splits = [z for z in global_zs if rf - 1e-9 <= z <= rb + 1e-9]
                for s in range(len(ramp_splits) - 1):
                    za, zb_s = ramp_splits[s], ramp_splits[s + 1]
                    if zb_s - za < 1e-9:
                        continue
                    triangles.append((apex, vid(i, iy + 1, zb_s), vid(i, iy + 1, za)))
            else:
                if abs(lf - rf) >= 1e-9 or abs(lb - rb) >= 1e-9:
                    raise ValueError(f"Adjacent mismatched ramps at X-gridline {i}: L={(lf, lb)}, R={(rf, rb)}")

    # 3) Vertical walls along Y-gridlines (faces perpendicular to Y, normal +Y or -Y)
    for ix in range(nx):
        for j in range(ny + 1):
            h_front = round(z_cells[ix][j - 1][1], 6) if j > 0 else 0.0
            h_back = round(z_cells[ix][j][0], 6) if j < ny else 0.0
            if abs(h_front - h_back) < 1e-9:
                continue
            z_lo, z_hi = min(h_front, h_back), max(h_front, h_back)
            splits = [z for z in global_zs if z_lo - 1e-9 <= z <= z_hi + 1e-9]
            for s in range(len(splits) - 1):
                za, zb_s = splits[s], splits[s + 1]
                if zb_s - za < 1e-9:
                    continue
                p00 = vid(ix, j, za)
                p10 = vid(ix + 1, j, za)
                p11 = vid(ix + 1, j, zb_s)
                p01 = vid(ix, j, zb_s)
                if h_front > h_back:
                    add_quad(p00, p01, p11, p10)
                else:
                    add_quad(p00, p10, p11, p01)

    return vertices, triangles


def verify_watertight_manifold(vertices: list[Vec3], triangles: list[Tri]) -> dict[str, Any]:
    """Verify 2-manifold watertightness, consistent outward winding, bbox, volume, and 6061-T6 mass."""
    if not vertices or not triangles:
        return {
            "watertight": False,
            "non_manifold_directed_edges": 0,
            "vertex_count": len(vertices),
            "triangle_count": len(triangles),
            "volume_cm3": 0.0,
            "estimated_mass_g": 0.0,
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
        "estimated_mass_g": round(volume_cm3 * ALUMINUM_6061_T6_DENSITY_G_CM3, 2),
        "bbox_mm": bbox_mm,
    }


def write_binary_stl(path: pathlib.Path, vertices: list[Vec3], triangles: list[Tri], header_text: str) -> bytes:
    """Write deterministic IEEE-754 little-endian binary STL."""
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


def verify_bracket_dfm(
    params: BracketParams,
    *,
    bbox_mm: list[float] | None = None,
) -> dict[str, Any]:
    """Run deterministic 3-axis CNC billet DFM checks against 6061-T6 machining rules."""
    flange_y0 = round(params.width_y_mm - params.flange_thickness_mm, 4)
    pocket_floor_mm = round(params.base_thickness_mm - params.pocket_depth_mm, 4)
    pocket_w_mm = round(params.pocket_x1_mm - params.pocket_x0_mm, 4)
    pocket_l_mm = round(params.pocket_y1_mm - params.pocket_y0_mm, 4)

    cx = params.length_x_mm / 2.0
    cy = params.width_y_mm / 2.0
    half_bore = params.pilot_bore_mm / 2.0
    bore_margin_x_mm = round(min((cx - half_bore) - params.pocket_x0_mm, params.pocket_x1_mm - (cx + half_bore)), 4)
    bore_margin_y_mm = round(min((cy - half_bore) - params.pocket_y0_mm, params.pocket_y1_mm - (cy + half_bore)), 4)

    half_hole = params.mount_hole_mm / 2.0
    hole_to_gusset_mm = round((params.mount_hole_x_inset_mm - half_hole) - params.gusset_thickness_mm, 4)
    hole_to_pocket_x_mm = round(params.pocket_x0_mm - (params.mount_hole_x_inset_mm + half_hole), 4)
    hole_to_front_edge_mm = round(params.mount_hole_y_front_mm - half_hole, 4)
    hole_to_pocket_front_mm = round(params.pocket_y0_mm - (params.mount_hole_y_front_mm + half_hole), 4)
    hole_to_flange_mm = round(flange_y0 - (params.mount_hole_y_rear_mm + half_hole), 4)

    wall_measurements_mm = {
        "base_thickness_mm": round(params.base_thickness_mm, 4),
        "flange_thickness_mm": round(params.flange_thickness_mm, 4),
        "gusset_thickness_mm": round(params.gusset_thickness_mm, 4),
        "pocket_floor_mm": pocket_floor_mm,
        "hole_to_gusset_mm": hole_to_gusset_mm,
        "hole_to_pocket_x_mm": hole_to_pocket_x_mm,
        "hole_to_front_edge_mm": hole_to_front_edge_mm,
        "hole_to_pocket_front_mm": hole_to_pocket_front_mm,
        "hole_to_flange_mm": hole_to_flange_mm,
        "bore_margin_x_mm": bore_margin_x_mm,
        "bore_margin_y_mm": bore_margin_y_mm,
    }
    min_wall_mm = round(min(wall_measurements_mm.values()), 4)

    flange_free_height_mm = round(params.height_z_mm - params.base_thickness_mm, 4)
    aspect_ratios = {
        "upright_flange_height_to_thickness": round(flange_free_height_mm / max(params.flange_thickness_mm, 1e-6), 4),
        "gusset_rise_to_thickness": round(params.gusset_rise_mm / max(params.gusset_thickness_mm, 1e-6), 4),
        "pocket_depth_to_min_span": round(params.pocket_depth_mm / max(min(pocket_w_mm, pocket_l_mm), 1e-6), 4),
        "mount_hole_depth_to_width": round(params.base_thickness_mm / max(params.mount_hole_mm, 1e-6), 4),
        "pilot_bore_depth_to_width": round(pocket_floor_mm / max(params.pilot_bore_mm, 1e-6), 4),
    }
    max_aspect_ratio = round(max(aspect_ratios.values()), 4)

    stock_envelope_mm = [
        round(params.length_x_mm, 4),
        round(params.width_y_mm, 4),
        round(params.height_z_mm, 4),
    ]

    sheet_metal_laser_eligible = params.height_z_mm <= SHEET_METAL_LASER_MAX_THICKNESS_MM
    if sheet_metal_laser_eligible:
        sheet_metal_reason = (
            f"Thickness {params.height_z_mm:.1f} mm <= {SHEET_METAL_LASER_MAX_THICKNESS_MM:.1f} mm "
            "laser-cut sheet stock ceiling."
        )
    else:
        sheet_metal_reason = (
            f"Thickness {params.height_z_mm:.1f} mm > {SHEET_METAL_LASER_MAX_THICKNESS_MM:.1f} mm "
            "laser-cut sheet stock ceiling; requires 3-axis CNC billet milling in 6061-T6."
        )

    issues: list[str] = []
    if min_wall_mm < MIN_CNC_WALL_MM:
        issues.append(f"min_wall_mm {min_wall_mm:.3f}mm below CNC minimum {MIN_CNC_WALL_MM:.1f}mm.")
    if max_aspect_ratio > MAX_CNC_ASPECT_RATIO:
        issues.append(f"max_aspect_ratio {max_aspect_ratio:.3f} exceeds CNC ceiling {MAX_CNC_ASPECT_RATIO:.1f}.")
    if params.min_internal_radius_mm < 0.5:
        issues.append(f"min_internal_radius_mm {params.min_internal_radius_mm:.3f}mm below 0.5mm endmill floor.")
    if params.material.strip().upper() != "6061-T6":
        issues.append(f"Expected material 6061-T6, got {params.material!r}.")
    if bbox_mm is not None and [round(v, 4) for v in bbox_mm] != stock_envelope_mm:
        issues.append(f"Compiled mesh bbox {bbox_mm} does not match stock_envelope_mm {stock_envelope_mm}.")

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "material": params.material.strip().upper(),
        "process": "cnc_milling_3axis",
        "jlc_process": "jlc_cnc",
        "tolerance_mm": 0.05,
        "min_wall_mm": min_wall_mm,
        "min_wall_limit_mm": MIN_CNC_WALL_MM,
        "max_aspect_ratio": max_aspect_ratio,
        "max_aspect_ratio_limit": MAX_CNC_ASPECT_RATIO,
        "min_internal_radius_mm": round(params.min_internal_radius_mm, 4),
        "stock_envelope_mm": stock_envelope_mm,
        "sheet_metal_laser_eligible": sheet_metal_laser_eligible,
        "sheet_metal_laser_max_thickness_mm": SHEET_METAL_LASER_MAX_THICKNESS_MM,
        "sheet_metal_laser_reason": sheet_metal_reason,
        "wall_measurements_mm": wall_measurements_mm,
        "aspect_ratios": aspect_ratios,
    }


def _build_bracket_grid(params: BracketParams) -> tuple[list[float], list[float], list[list[CellZ]]]:
    """Construct the rectilinear XY grid and Y-ramped elevation matrix for the L-channel bracket."""
    lx, wy, hz = params.length_x_mm, params.width_y_mm, params.height_z_mm
    base_z = params.base_thickness_mm
    flange_y0 = round(wy - params.flange_thickness_mm, 4)
    gusset_y0 = round(flange_y0 - params.gusset_run_mm, 4)
    gusset_z_top = round(base_z + params.gusset_rise_mm, 4)
    pocket_z = round(base_z - params.pocket_depth_mm, 4)
    saddle_z = round(hz - params.saddle_depth_mm, 4)
    saddle_x0 = round(lx / 2.0 - params.saddle_width_mm / 2.0, 4)
    saddle_x1 = round(lx / 2.0 + params.saddle_width_mm / 2.0, 4)

    cx, cy = lx / 2.0, wy / 2.0
    bore_half = params.pilot_bore_mm / 2.0
    bore_x0, bore_x1 = round(cx - bore_half, 4), round(cx + bore_half, 4)
    bore_y0, bore_y1 = round(cy - bore_half, 4), round(cy + bore_half, 4)

    h_half = params.mount_hole_mm / 2.0
    hl_x0 = round(params.mount_hole_x_inset_mm - h_half, 4)
    hl_x1 = round(params.mount_hole_x_inset_mm + h_half, 4)
    hr_x0 = round(lx - params.mount_hole_x_inset_mm - h_half, 4)
    hr_x1 = round(lx - params.mount_hole_x_inset_mm + h_half, 4)
    hf_y0 = round(params.mount_hole_y_front_mm - h_half, 4)
    hf_y1 = round(params.mount_hole_y_front_mm + h_half, 4)
    hrear_y0 = round(params.mount_hole_y_rear_mm - h_half, 4)
    hrear_y1 = round(params.mount_hole_y_rear_mm + h_half, 4)

    xs = sorted(
        {
            0.0,
            round(params.gusset_thickness_mm, 4),
            hl_x0,
            hl_x1,
            round(params.pocket_x0_mm, 4),
            saddle_x0,
            bore_x0,
            bore_x1,
            saddle_x1,
            round(params.pocket_x1_mm, 4),
            hr_x0,
            hr_x1,
            round(lx - params.gusset_thickness_mm, 4),
            round(lx, 4),
        }
    )
    ys = sorted(
        {
            0.0,
            hf_y0,
            hf_y1,
            round(params.pocket_y0_mm, 4),
            bore_y0,
            gusset_y0,
            bore_y1,
            hrear_y0,
            round(params.pocket_y1_mm, 4),
            hrear_y1,
            flange_y0,
            round(wy, 4),
        }
    )

    nx, ny = len(xs) - 1, len(ys) - 1
    z_cells: list[list[CellZ]] = [[(base_z, base_z) for _ in range(ny)] for _ in range(nx)]

    def gusset_z_at(y: float) -> float:
        t = (y - gusset_y0) / max(flange_y0 - gusset_y0, 1e-9)
        t = max(0.0, min(1.0, t))
        return round(base_z + t * (gusset_z_top - base_z), 4)

    for ix in range(nx):
        x_mid = 0.5 * (xs[ix] + xs[ix + 1])
        for iy in range(ny):
            y0, y1 = ys[iy], ys[iy + 1]
            y_mid = 0.5 * (y0 + y1)

            # 1) Upright servo mounting flange along +Y (Y in [flange_y0, wy])
            if y_mid > flange_y0:
                if saddle_x0 < x_mid < saddle_x1:
                    z_cells[ix][iy] = (saddle_z, saddle_z)
                else:
                    z_cells[ix][iy] = (hz, hz)
                continue

            # 2) Twin reinforced 45-degree cheek gusset webs along -X and +X flanks
            on_gusset_x = x_mid < params.gusset_thickness_mm or x_mid > (lx - params.gusset_thickness_mm)
            if on_gusset_x and y_mid > gusset_y0:
                z_cells[ix][iy] = (gusset_z_at(y0), gusset_z_at(y1))
                continue

            # 3) Central coaxial shaft / pilot clearance through-bore (open aperture Z=0)
            if bore_x0 < x_mid < bore_x1 and bore_y0 < y_mid < bore_y1:
                z_cells[ix][iy] = (0.0, 0.0)
                continue

            # 4) Four symmetrical M3 base mounting through-holes (open aperture Z=0)
            in_hole_x = (hl_x0 < x_mid < hl_x1) or (hr_x0 < x_mid < hr_x1)
            in_hole_y = (hf_y0 < y_mid < hf_y1) or (hrear_y0 < y_mid < hrear_y1)
            if in_hole_x and in_hole_y:
                z_cells[ix][iy] = (0.0, 0.0)
                continue

            # 5) Machined clearance pocket in central base bay
            if params.pocket_x0_mm < x_mid < params.pocket_x1_mm and params.pocket_y0_mm < y_mid < params.pocket_y1_mm:
                z_cells[ix][iy] = (pocket_z, pocket_z)
                continue

            # 6) Solid 6061-T6 base mounting plate
            z_cells[ix][iy] = (base_z, base_z)

    return xs, ys, z_cells


def compile_node0_bracket(
    out_dir: pathlib.Path,
    *,
    params: BracketParams | None = None,
    strict_dfm: bool = True,
) -> dict[str, Any]:
    """Compile watertight binary STL + DFM report for RWC Node-0 6061-T6 CNC servo bracket."""
    p = params or BracketParams()
    xs, ys, z_cells = _build_bracket_grid(p)
    vertices, triangles = build_ramped_heightfield_solid(xs, ys, z_cells)
    mesh_check = verify_watertight_manifold(vertices, triangles)
    if not mesh_check["watertight"]:
        raise RuntimeError(f"Generated Node-0 CNC bracket mesh failed watertight check: {mesh_check}")

    dfm = verify_bracket_dfm(p, bbox_mm=mesh_check["bbox_mm"])
    if strict_dfm and not dfm["passed"]:
        raise ValueError("Node-0 CNC bracket DFM check failed: " + "; ".join(dfm["issues"]))

    stock_vol_cm3 = round((p.length_x_mm * p.width_y_mm * p.height_z_mm) / 1000.0, 3)
    removal_ratio = round(1.0 - (mesh_check["volume_cm3"] / max(stock_vol_cm3, 1e-6)), 4)

    out_dir.mkdir(parents=True, exist_ok=True)
    stl_path = out_dir / "rwc_node0_cnc_bracket.stl"
    stl_bytes = write_binary_stl(
        stl_path,
        vertices,
        triangles,
        "RealWorldClaw Node-0 6061-T6 CNC Servo Bracket v0.1",
    )

    report: dict[str, Any] = {
        "ok": True,
        "schema": "rwc.cnc_bracket_cad.v1",
        "node_id": "RWC-NODE-0",
        "version": "0.1.0",
        "material": dfm["material"],
        "stock_envelope_mm": dfm["stock_envelope_mm"],
        "stock_volume_cm3": stock_vol_cm3,
        "material_removal_ratio": removal_ratio,
        "features": {
            "base_mounting_plate_mm": [p.length_x_mm, p.width_y_mm, p.base_thickness_mm],
            "upright_servo_flange_mm": [p.length_x_mm, p.flange_thickness_mm, p.height_z_mm],
            "servo_relief_saddle_mm": [p.saddle_width_mm, p.flange_thickness_mm, p.saddle_depth_mm],
            "reinforced_gusset_webs": {
                "count": 2,
                "thickness_mm": p.gusset_thickness_mm,
                "run_mm": p.gusset_run_mm,
                "rise_mm": p.gusset_rise_mm,
                "angle_deg": round(math.degrees(math.atan2(p.gusset_rise_mm, p.gusset_run_mm)), 2),
            },
            "machined_clearance_pocket_mm": [
                round(p.pocket_x1_mm - p.pocket_x0_mm, 4),
                round(p.pocket_y1_mm - p.pocket_y0_mm, 4),
                p.pocket_depth_mm,
            ],
            "central_pilot_bore": {
                "center_xy_mm": [round(p.length_x_mm / 2.0, 4), round(p.width_y_mm / 2.0, 4)],
                "aperture_mm": [p.pilot_bore_mm, p.pilot_bore_mm],
            },
            "base_mount_holes": {
                "count": 4,
                "fastener": "M3",
                "aperture_mm": p.mount_hole_mm,
                "centers_xy_mm": [
                    [p.mount_hole_x_inset_mm, p.mount_hole_y_front_mm],
                    [round(p.length_x_mm - p.mount_hole_x_inset_mm, 4), p.mount_hole_y_front_mm],
                    [p.mount_hole_x_inset_mm, p.mount_hole_y_rear_mm],
                    [round(p.length_x_mm - p.mount_hole_x_inset_mm, 4), p.mount_hole_y_rear_mm],
                ],
            },
        },
        "dfm": dfm,
        "mesh": mesh_check,
        "artifacts": {
            "stl": {
                "filename": stl_path.name,
                "bytes": len(stl_bytes),
                "sha256": hashlib.sha256(stl_bytes).hexdigest(),
            }
        },
    }
    _atomic_write_bytes(
        out_dir / "bracket_dfm_report.json",
        (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile watertight binary STL + CNC DFM report for RWC Node-0 6061-T6 servo bracket."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        required=True,
        help="Output directory for rwc_node0_cnc_bracket.stl and bracket_dfm_report.json",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report to stdout",
    )
    args = parser.parse_args(argv)
    report = compile_node0_bracket(args.out_dir)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(
            f"Compiled {report['artifacts']['stl']['filename']} "
            f"({report['stock_envelope_mm']} mm, {report['material']}, "
            f"{report['mesh']['triangle_count']} tris, "
            f"sha256={report['artifacts']['stl']['sha256'][:16]}...)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
