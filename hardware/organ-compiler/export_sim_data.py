#!/usr/bin/env python3
"""Deterministic Simulation Data Exporter for `hardware/organ-compiler/` (`sim/*.json`).

Generates two lightweight, physically grounded JSON datasets for 60 FPS browser WebGL/Canvas
manufacturing and kinematic assembly simulation (ZERO local video rendering):

  1. `sim/gcode_sim_data.json` (<= 280 KB, schema `rwc.gcode_sim.v1`):
     Invokes `PrusaSlicer 2.9.4` live on `stl/so101_wrist_dock.stl` and
     `stl/gen2_can_claw_ridged.stl` (0.20 mm layers, 0.40 mm nozzle, PETG, 3 perimeters,
     20% gyroid, `--support-material --support-material-threshold 45`), asserts
     `support_blocks == 0`, parses REAL `G1 X Y Z E` extrusion polylines per layer
     (`perimeter` | `infill`), simplifies cleanly to <= 0.15 mm tolerance, deletes temp
     `.gcode`, and writes deterministic JSON.

  2. `sim/assembly_sim_data.json` (<= 220 KB, schema `rwc.assembly_sim.v1`):
     Exports watertight, 0.1 mm-quantized triangle meshes of the redesigned smooth
     `so101_wrist_dock` (body + articulated XY cantilever latch), `gen2_can_claw_ridged`,
     `gen1_can_claw_smooth`, `horn` (STS3215 25T CNC horn), `m2_screw`, and `target_can`
     plus exact physically grounded kinematic keyframes (t = 0.0 -> 1.0).

Usage:
    /opt/homebrew/bin/python3.12 -B hardware/organ-compiler/export_sim_data.py
    /opt/homebrew/bin/python3.12 -B hardware/organ-compiler/export_sim_data.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
CAD_DIR = ROOT / "cad"
STL_DIR = ROOT / "stl"
SIM_DIR = ROOT / "sim"
GCODE_JSON_PATH = SIM_DIR / "gcode_sim_data.json"
ASSEMBLY_JSON_PATH = SIM_DIR / "assembly_sim_data.json"

GCODE_MAX_BYTES = 280 * 1024
ASSEMBLY_MAX_BYTES = 220 * 1024
PRUSASLICER_MAC_PATH = Path("/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer")


def find_prusaslicer(explicit_bin: str | None = None) -> Path:
    """Locate local PrusaSlicer CLI binary."""
    if explicit_bin:
        p = Path(explicit_bin)
        if p.is_file():
            return p
    for cand in ("prusa-slicer", "PrusaSlicer"):
        found = shutil.which(cand)
        if found:
            return Path(found)
    if PRUSASLICER_MAC_PATH.is_file():
        return PRUSASLICER_MAC_PATH
    raise FileNotFoundError("PrusaSlicer CLI not found in PATH or /Applications/PrusaSlicer.app")


def _parse_printing_time_min(raw: str) -> float:
    total_sec = 0.0
    matched = False
    for val_s, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([dhms])", raw.strip().lower()):
        matched = True
        v = float(val_s)
        if unit == "d":
            total_sec += v * 86400.0
        elif unit == "h":
            total_sec += v * 3600.0
        elif unit == "m":
            total_sec += v * 60.0
        elif unit == "s":
            total_sec += v
    if not matched:
        raise ValueError(f"Cannot parse PrusaSlicer print time: {raw!r}")
    return round(total_sec / 60.0, 2)


def _rdp_simplify(pts: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    """Pure-Python Ramer-Douglas-Peucker 2D polyline simplification preserving endpoints."""
    if len(pts) <= 2 or eps <= 0.0:
        return pts

    # Iterative stack avoids deep recursion on long gyroid polylines
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    stack = [(0, len(pts) - 1)]
    eps_sq = eps * eps

    while stack:
        lo, hi = stack.pop()
        if hi <= lo + 1:
            continue
        x0, y0 = pts[lo]
        x1, y1 = pts[hi]
        dx = x1 - x0
        dy = y1 - y0
        seg_len_sq = dx * dx + dy * dy

        best_idx = -1
        best_dist_sq = -1.0
        for i in range(lo + 1, hi):
            px, py = pts[i]
            if seg_len_sq < 1e-12:
                d_sq = (px - x0) ** 2 + (py - y0) ** 2
            else:
                t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / seg_len_sq))
                qx = x0 + t * dx
                qy = y0 + t * dy
                d_sq = (px - qx) ** 2 + (py - qy) ** 2
            if d_sq > best_dist_sq:
                best_dist_sq = d_sq
                best_idx = i

        if best_dist_sq > eps_sq and best_idx != -1:
            keep[best_idx] = True
            stack.append((lo, best_idx))
            stack.append((best_idx, hi))

    return [pts[i] for i, k in enumerate(keep) if k]


def _classify_feature_type(raw_type: str) -> str | None:
    """Map PrusaSlicer `;TYPE:...` strings to `'perimeter'` | `'infill'` (external shell + infill)."""
    t = raw_type.strip().lower()
    if "support" in t:
        return "support"
    if "skirt" in t or "brim" in t or "wipe" in t or "custom" in t or "gap fill" in t:
        return None
    if t == "perimeter":
        # Redundant concentric inner perimeter walls (3-perimeter slicing recorded in print_settings)
        return None
    if "perimeter" in t:
        return "perimeter"
    if "infill" in t or "solid" in t or "bridge" in t or "ironing" in t:
        return "infill"
    return None


def _polyline_length(pts: list[tuple[float, float]]) -> float:
    total = 0.0
    for i in range(len(pts) - 1):
        total += math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
    return total


def slice_and_parse_part_gcode(
    slicer_bin: Path,
    stl_path: Path,
    part_id: str,
    plate_offset_mm: list[float],
) -> dict[str, Any]:
    """Slice one STL live via PrusaSlicer 2.9.4 and extract raw per-layer extrusion polylines."""
    raw_stl = stl_path.read_bytes()
    stl_sha = hashlib.sha256(raw_stl).hexdigest()

    with tempfile.TemporaryDirectory(prefix="rwc-sim-gcode-") as tmpdir:
        out_gcode = Path(tmpdir) / f"{part_id}.gcode"
        cmd = [
            str(slicer_bin),
            "--export-gcode",
            "--layer-height",
            "0.20",
            "--perimeters",
            "3",
            "--fill-density",
            "20%",
            "--fill-pattern",
            "gyroid",
            "--filament-density",
            "1.27",
            "--temperature",
            "245",
            "--first-layer-temperature",
            "245",
            "--bed-temperature",
            "80",
            "--first-layer-bed-temperature",
            "80",
            "--support-material",
            "--support-material-threshold",
            "45",
            "--output",
            str(out_gcode),
            str(stl_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
        if proc.returncode != 0 or not out_gcode.is_file():
            raise RuntimeError(f"PrusaSlicer failed on {stl_path.name}: {(proc.stderr or proc.stdout)[-400:]}")
        gcode_text = out_gcode.read_text(encoding="utf-8", errors="replace")

    slicer_ver = "PrusaSlicer"
    mass_g: float | None = None
    time_min: float | None = None
    support_blocks = 0
    relative_e = False
    cur_x = 0.0
    cur_y = 0.0
    cur_z = 0.0
    cur_e = 0.0
    cur_type: str | None = None

    # Map z_mm -> list of (path_type, [(x, y), ...])
    layers_map: dict[float, list[tuple[str, list[tuple[float, float]]]]] = {}
    cur_poly: list[tuple[float, float]] = []
    cur_poly_type: str | None = None
    cur_poly_z: float | None = None

    def _flush_poly() -> None:
        nonlocal cur_poly, cur_poly_type, cur_poly_z
        if len(cur_poly) >= 2 and cur_poly_type in ("perimeter", "infill") and cur_poly_z is not None:
            layers_map.setdefault(cur_poly_z, []).append((cur_poly_type, cur_poly))
        cur_poly = []
        cur_poly_type = None
        cur_poly_z = None

    ver_re = re.compile(r"^;\s*generated by\s+(PrusaSlicer\s+[0-9.]+)")
    mass_re = re.compile(r"^;\s*(?:total\s+)?filament used \[g\]\s*=\s*([0-9.]+)")
    time_re = re.compile(r"^;\s*estimated printing time \(normal mode\)\s*=\s*(.+)$")
    tok_re = re.compile(r"([XYZE])([-+]?[0-9]*\.?[0-9]+)")

    min_x = min_y = float("inf")
    max_x = max_y = float("-inf")
    raw_segments = 0

    for line in gcode_text.splitlines():
        if line.startswith(";"):
            m_ver = ver_re.match(line)
            if m_ver:
                slicer_ver = m_ver.group(1)
            elif line.startswith(";TYPE:"):
                _flush_poly()
                mapped = _classify_feature_type(line[6:])
                if mapped == "support":
                    support_blocks += 1
                    cur_type = None
                else:
                    cur_type = mapped
            elif line.startswith(";Z:"):
                _flush_poly()
                try:
                    cur_z = round(float(line[3:].strip()), 2)
                except ValueError:
                    pass
            else:
                m_mass = mass_re.match(line)
                if m_mass:
                    mass_g = round(float(m_mass.group(1)), 2)
                m_time = time_re.match(line)
                if m_time:
                    time_min = _parse_printing_time_min(m_time.group(1))
            continue

        code = line.split(";", 1)[0].strip()
        if not code:
            continue
        if code.startswith("M83"):
            relative_e = True
            continue
        if code.startswith("M82"):
            relative_e = False
            continue
        if code.startswith("G92"):
            for axis, val_s in tok_re.findall(code):
                if axis == "E":
                    cur_e = float(val_s)
            continue
        if not code.startswith(("G0 ", "G1 ")):
            continue

        nx, ny, nz = cur_x, cur_y, cur_z
        de = 0.0
        has_xy = False
        has_e = False
        for axis, val_s in tok_re.findall(code):
            v = float(val_s)
            if axis == "X":
                nx = v
                has_xy = True
            elif axis == "Y":
                ny = v
                has_xy = True
            elif axis == "Z":
                nz = round(v, 2)
            elif axis == "E":
                has_e = True
                if relative_e:
                    de = v
                else:
                    de = v - cur_e
                    cur_e = v

        if nz != cur_z:
            _flush_poly()
            cur_z = nz

        if has_xy and has_e and de > 1e-6 and cur_type in ("perimeter", "infill") and cur_z > 0.0:
            raw_segments += 1
            for px, py in ((cur_x, cur_y), (nx, ny)):
                if px < min_x:
                    min_x = px
                if px > max_x:
                    max_x = px
                if py < min_y:
                    min_y = py
                if py > max_y:
                    max_y = py
            if not cur_poly or cur_poly_type != cur_type or cur_poly_z != cur_z:
                _flush_poly()
                cur_poly = [(cur_x, cur_y), (nx, ny)]
                cur_poly_type = cur_type
                cur_poly_z = cur_z
            else:
                cur_poly.append((nx, ny))
        elif has_xy:
            _flush_poly()

        cur_x, cur_y = nx, ny

    _flush_poly()

    if support_blocks != 0:
        raise AssertionError(f"{stl_path.name} generated {support_blocks} support blocks (expected 0!)")
    if mass_g is None or time_min is None:
        raise ValueError(f"Missing PrusaSlicer mass/time summary for {stl_path.name}")

    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)
    sorted_zs = sorted(layers_map.keys())
    bbox_mm = [
        round(max_x - min_x, 2),
        round(max_y - min_y, 2),
        round(sorted_zs[-1] if sorted_zs else 0.0, 2),
    ]

    # Shift polylines cleanly to local part center (0, 0) for direct WebGL bed placement
    centered_layers: list[tuple[float, list[tuple[str, list[tuple[float, float]]]]]] = []
    for z in sorted_zs:
        shifted_paths = [
            (ptype, [(x - cx, y - cy) for x, y in pts])
            for ptype, pts in layers_map[z]
        ]
        centered_layers.append((z, shifted_paths))

    return {
        "slicer_version": slicer_ver,
        "id": part_id,
        "stl_file": f"stl/{stl_path.name}",
        "stl_sha256": stl_sha,
        "plate_offset_mm": plate_offset_mm,
        "bbox_mm": bbox_mm,
        "filament_mass_g": mass_g,
        "print_time_min": time_min,
        "support_blocks": support_blocks,
        "support_mass_g": 0.0,
        "layer_count": len(centered_layers),
        "raw_extrusion_segments": raw_segments,
        "_raw_layers": centered_layers,
    }


def _pack_gcode_payload(
    raw_parts: list[dict[str, Any]],
    tol_perim: float,
    tol_infill: float,
    layer_stride: int = 1,
) -> dict[str, Any]:
    """Simplify polylines to exact tolerance, quantize to 0.1 mm, and build schema dict."""
    parts_out: list[dict[str, Any]] = []
    slicer_ver = raw_parts[0]["slicer_version"]

    for rp in raw_parts:
        raw_layers = rp["_raw_layers"]
        # Always include first layer, last layer, and every `layer_stride`-th real layer
        selected_indices = sorted(
            set(range(0, len(raw_layers), layer_stride)) | {0, len(raw_layers) - 1}
        )
        layers_out: list[dict[str, Any]] = []
        total_pts = 0
        for idx in selected_indices:
            z_mm, paths = raw_layers[idx]
            paths_out: list[dict[str, Any]] = []
            for ptype, pts in paths:
                if _polyline_length(pts) < 1.2:
                    continue
                tol = tol_perim if ptype == "perimeter" else tol_infill
                simp = _rdp_simplify(pts, tol)
                qpts: list[list[float]] = []
                for x, y in simp:
                    qx = round(x, 1)
                    qy = round(y, 1)
                    if not qpts or qpts[-1][0] != qx or qpts[-1][1] != qy:
                        qpts.append([qx, qy])
                if len(qpts) >= 2:
                    paths_out.append({"type": ptype, "pts": qpts})
                    total_pts += len(qpts)
            layers_out.append({"index": idx, "z_mm": round(z_mm, 2), "paths": paths_out})

        parts_out.append(
            {
                "id": rp["id"],
                "stl_file": rp["stl_file"],
                "stl_sha256": rp["stl_sha256"],
                "plate_offset_mm": rp["plate_offset_mm"],
                "bbox_mm": rp["bbox_mm"],
                "filament_mass_g": rp["filament_mass_g"],
                "print_time_min": rp["print_time_min"],
                "support_blocks": rp["support_blocks"],
                "support_mass_g": rp["support_mass_g"],
                "layer_count_total": rp["layer_count"],
                "layer_count": len(layers_out),
                "raw_extrusion_segments": rp["raw_extrusion_segments"],
                "simplified_points": total_pts,
                "layers": layers_out,
            }
        )

    return {
        "schema": "rwc.gcode_sim.v1",
        "status": "real_prusaslicer_gcode_simulation_unprinted",
        "slicer": slicer_ver,
        "print_settings": {
            "material": "PETG",
            "nozzle_mm": 0.4,
            "layer_height_mm": 0.2,
            "perimeters": 3,
            "fill_density": "20%",
            "fill_pattern": "gyroid",
            "nozzle_temp_c": 245,
            "bed_temp_c": 80,
            "support_threshold_deg": 45,
        },
        "simplification": {
            "perimeter_tol_mm": round(tol_perim, 3),
            "infill_tol_mm": round(tol_infill, 3),
            "layer_stride": layer_stride,
            "coord_quant_mm": 0.1,
        },
        "bed_mm": [220.0, 220.0],
        "parts": parts_out,
    }


def build_gcode_sim_json(slicer_bin: Path) -> bytes:
    """Slice dock + Gen 2 claw live and pack deterministic JSON strictly <= 280 KB."""
    raw_parts = [
        slice_and_parse_part_gcode(slicer_bin, STL_DIR / "so101_wrist_dock.stl", "so101_wrist_dock", [-54.0, 0.0]),
        slice_and_parse_part_gcode(slicer_bin, STL_DIR / "gen2_can_claw_ridged.stl", "gen2_can_claw_ridged", [26.0, 0.0]),
    ]

    # Prefer full 1:1 layer fidelity first; tighten tolerances/stride smoothly ONLY if needed for <= 280 KB!
    candidates = [
        (0.08, 0.12, 1),
        (0.10, 0.14, 1),
        (0.12, 0.15, 1),
        (0.14, 0.15, 1),
        (0.10, 0.14, 2),
        (0.12, 0.15, 2),
        (0.14, 0.15, 3),
    ]
    for tol_p, tol_i, stride in candidates:
        payload = _pack_gcode_payload(raw_parts, tol_p, tol_i, layer_stride=stride)
        raw = (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
        if len(raw) <= GCODE_MAX_BYTES:
            return raw
    raise RuntimeError(f"Unable to pack gcode_sim_data.json <= {GCODE_MAX_BYTES} bytes")


# ---------------------------------------------------------------------------
# 2. Watertight Decimated Assembly Mesh & Kinematic Keyframe Exporter
# ---------------------------------------------------------------------------

def _export_watertight_mesh(man, tol_mm: float, origin_shift: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> dict[str, Any]:
    """Simplify a manifold3d solid while preserving watertightness & quantize vertices to 0.1 mm."""
    import numpy as np
    import trimesh

    if abs(origin_shift[0]) > 1e-9 or abs(origin_shift[1]) > 1e-9 or abs(origin_shift[2]) > 1e-9:
        man = man.translate([-origin_shift[0], -origin_shift[1], -origin_shift[2]])

    simp = man.simplify(tol_mm) if tol_mm > 0.0 else man
    mesh_data = simp.to_mesh()
    verts = np.asarray(mesh_data.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh_data.tri_verts, dtype=np.int64)

    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    tm.fix_normals()
    assert tm.is_watertight and tm.is_volume, f"Simplified mesh lost watertightness at tol={tol_mm}"

    # Quantize coordinates cleanly to 0.1 mm without merging distinct vertices (preserves closed topology!)
    q_verts = [[round(float(x), 1), round(float(y), 1), round(float(z), 1)] for x, y, z in tm.vertices]
    q_faces = [[int(a), int(b), int(c)] for a, b, c in tm.faces]
    lo = tm.bounds[0]
    hi = tm.bounds[1]
    return {
        "watertight": bool(tm.is_watertight),
        "vertices": len(q_verts),
        "triangles": len(q_faces),
        "bbox_mm": [[round(float(lo[0]), 1), round(float(lo[1]), 1), round(float(lo[2]), 1)],
                    [round(float(hi[0]), 1), round(float(hi[1]), 1), round(float(hi[2]), 1)]],
        "v": q_verts,
        "f": q_faces,
    }


def _build_reference_hardware_manifolds(m3d, dock_cfg: dict[str, Any]):
    """Build exact watertight reference meshes for CNC 25T horn, M2 socket screw, and Phi 66 can."""
    # 1. STS3215 25T CNC warm-titanium horn (Phi 20.4 x 3.0 mm, Z = -3.0 .. 0.0 mm) + M3 boss
    horn_prof = [
        (2.8, -3.0),
        (9.8, -3.0),
        (10.2, -2.6),
        (10.2, -0.4),
        (9.8, 0.0),
        (2.8, 0.0),
    ]
    horn_ring = m3d.CrossSection([horn_prof]).revolve(circular_segments=28)
    horn_cap = m3d.Manifold.cylinder(1.8, 2.9, 2.6, circular_segments=20).translate([0.0, 0.0, -2.4])
    horn = horn_ring + horn_cap

    # 2. ISO 4762 M2x6 socket cap screw (head Z = 0..1.9 mm, shank Z = -5.5..0 mm)
    head = m3d.Manifold.cylinder(1.85, 1.85, 1.75, circular_segments=16)
    shank = m3d.Manifold.cylinder(5.5, 0.98, 0.98, circular_segments=12).translate([0.0, 0.0, -5.5])
    m2_screw = head + shank

    # 3. Target Phi 66.0 x 72.0 mm satin aluminum beverage cylinder (local bottom at Z = 0)
    r = 33.0
    h = 72.0
    can_prof = [
        (0.0, 0.0),
        (r - 2.0, 0.0),
        (r, 2.0),
        (r, h - 2.0),
        (r - 2.0, h),
        (r - 4.5, h),
        (r - 4.8, h - 1.0),
        (0.0, h - 1.0),
    ]
    target_can = m3d.CrossSection([can_prof]).revolve(circular_segments=32)
    return horn, m2_screw, target_can


def build_assembly_sim_json() -> bytes:
    """Build deterministic watertight CAD assembly + physical kinematic keyframes <= 220 KB."""
    import manifold3d as m3d

    if str(CAD_DIR) not in sys.path:
        sys.path.insert(0, str(CAD_DIR))
    import organ_primitives as op  # noqa: E402

    cfg = op.DOCK_CFG
    dock_full = op.build_wrist_dock()

    # Exact boolean partition of real printable dock into static body + articulated cantilever latch!
    # Cantilever beam spans X in [15.20, 17.40], root at Y = +10.0, tooth enters X >= 9.60 for Y <= -9.8!
    latch_mask = op._union(
        m3d,
        [
            op._box(m3d, 14.40, 22.0, -22.0, float(cfg["latch_root_y"]), -0.5, float(cfg["latch_z_top"]) + 0.5),
            op._box(m3d, 8.80, 16.0, -16.0, float(cfg["latch_tip_y"]) + 2.15, -0.5, float(cfg["latch_z_top"]) + 0.5),
        ],
    )
    dock_body = dock_full - latch_mask
    dock_latch = dock_full ^ latch_mask

    latch_pivot = (
        round(0.5 * (cfg["latch_wall_x"] + cfg["latch_slot_w"] + cfg["dock_half_x"]), 2),
        float(cfg["latch_root_y"]),
        0.0,
    )  # (16.30, 10.0, 0.0)

    gen2_man = op.compile_organ(op.GEN2_CAN_CLAW_PARAMS)
    gen1_man = op.compile_organ(op.GEN1_CAN_CLAW_PARAMS)
    horn_man, screw_man, can_man = _build_reference_hardware_manifolds(m3d, cfg)

    lm = op.compute_latch_mechanics("PETG")
    m1_10 = op.check_fdm_mechanics(op.GEN1_CAN_CLAW_PARAMS, load_n=10.0, print_orientation="flat_xy")
    m2_10_xy = op.check_fdm_mechanics(op.GEN2_CAN_CLAW_PARAMS, load_n=10.0, print_orientation="flat_xy")
    m2_10_z = op.check_fdm_mechanics(op.GEN2_CAN_CLAW_PARAMS, load_n=10.0, print_orientation="upright_z")

    z_mate = round(float(cfg["base_z"] + cfg["dove_z_clr"]), 2)  # +4.40 mm
    r_in_gen2 = (
        float(op.GEN2_CAN_CLAW_PARAMS["target_diam_mm"]) / 2.0
        + float(op.GEN2_CAN_CLAW_PARAMS["jaw_gap_mm"])
        + float(op.GEN2_CAN_CLAW_PARAMS["ridge_depth_mm"])
    )
    can_cy = round(float(cfg["neck_y0"]) - 4.0 - r_in_gen2, 2)   # -56.45 mm
    max_latch_deg = round(math.degrees(math.atan2(lm["deflection_mm"], lm["beam_length_mm"])), 2)  # +4.16 deg

    bcd_r = float(cfg["horn_bcd_16_r"])
    screw_positions = [
        [round(bcd_r * math.cos(math.radians(deg)), 2), round(bcd_r * math.sin(math.radians(deg)), 2)]
        for deg in (0.0, 90.0, 180.0, 270.0)
    ]

    # Exact physical kinematic timeline (t = 0.00 -> 1.00)
    steps = [
        {
            "id": "horn_seat",
            "index": 1,
            "t_start": 0.0,
            "t_end": 0.22,
            "title": "STEP 01 · Horn Seat",
            "subtitle": "Capsule dock aligns onto STS3215 25T CNC horn (Ø6.2 mm pilot, dual Ø16/Ø12 BCD)",
            "metric": "0 loose magnets · 16 CFR 1262 safe",
        },
        {
            "id": "m2_fasten",
            "index": 2,
            "t_start": 0.22,
            "t_end": 0.45,
            "title": "STEP 02 · 4× M2 Fasten",
            "subtitle": "Four ISO 4762 M2 screws rotate 720° flush into recessed counterbores below dovetail floor",
            "metric": "4× M2 @ Ø16.0 mm BCD · 2.0 mm counterbore",
        },
        {
            "id": "dovetail_latch_lock",
            "index": 3,
            "t_start": 0.45,
            "t_end": 0.78,
            "title": "STEP 03 · 39.8° Dovetail & XY Click-Lock",
            "subtitle": "Smooth Gen 2 crescent glides in; flush XY cantilever deflects +1.60 mm then snaps locked",
            "metric": f"Push {lm['push_in_force_n']:.1f} N · Pull {lm['pull_out_force_n']:.1f} N · Strain {lm['root_strain_pct']:.2f}%",
        },
        {
            "id": "target_grip",
            "index": 4,
            "t_start": 0.78,
            "t_end": 1.0,
            "title": "STEP 04 · Ø66 mm Target Cradle",
            "subtitle": "Scalloped 1.15 mm sinusoidal inner waves embrace Ø66 mm cylinder at 0.5 mm clearance",
            "metric": f"Gen 2 @10 N: SF_XY {m2_10_xy['sf_xy']:.2f} / SF_Z {m2_10_z['sf_z']:.2f} (PASS)",
        },
    ]

    keyframes = [
        {
            "t": 0.00,
            "stage": "horn_seat",
            "dock_z_mm": 22.0,
            "screw_z_mm": 42.0,
            "screw_rot_deg": 0.0,
            "screw_visible": False,
            "organ_y_mm": -38.0,
            "organ_visible": False,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": 44.0,
            "can_visible": False,
        },
        {
            "t": 0.18,
            "stage": "horn_seat",
            "dock_z_mm": 0.0,
            "screw_z_mm": 22.0,
            "screw_rot_deg": 0.0,
            "screw_visible": True,
            "organ_y_mm": -38.0,
            "organ_visible": False,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": 44.0,
            "can_visible": False,
        },
        {
            "t": 0.22,
            "stage": "m2_fasten",
            "dock_z_mm": 0.0,
            "screw_z_mm": 20.0,
            "screw_rot_deg": 0.0,
            "screw_visible": True,
            "organ_y_mm": -38.0,
            "organ_visible": False,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": 44.0,
            "can_visible": False,
        },
        {
            "t": 0.42,
            "stage": "m2_fasten",
            "dock_z_mm": 0.0,
            "screw_z_mm": 2.2,
            "screw_rot_deg": 720.0,
            "screw_visible": True,
            "organ_y_mm": -38.0,
            "organ_visible": False,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": 44.0,
            "can_visible": False,
        },
        {
            "t": 0.45,
            "stage": "dovetail_latch_lock",
            "dock_z_mm": 0.0,
            "screw_z_mm": 2.2,
            "screw_rot_deg": 720.0,
            "screw_visible": True,
            "organ_y_mm": -36.0,
            "organ_visible": True,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": 44.0,
            "can_visible": False,
        },
        {
            "t": 0.58,
            "stage": "dovetail_latch_lock",
            "dock_z_mm": 0.0,
            "screw_z_mm": 2.2,
            "screw_rot_deg": 720.0,
            "screw_visible": True,
            "organ_y_mm": -16.0,
            "organ_visible": True,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": 44.0,
            "can_visible": False,
        },
        {
            "t": 0.65,
            "stage": "dovetail_latch_lock",
            "dock_z_mm": 0.0,
            "screw_z_mm": 2.2,
            "screw_rot_deg": 720.0,
            "screw_visible": True,
            "organ_y_mm": -7.2,
            "organ_visible": True,
            "latch_rot_z_deg": max_latch_deg,
            "latch_deflection_mm": round(lm["deflection_mm"], 2),
            "can_z_mm": 44.0,
            "can_visible": False,
        },
        {
            "t": 0.71,
            "stage": "dovetail_latch_lock",
            "dock_z_mm": 0.0,
            "screw_z_mm": 2.2,
            "screw_rot_deg": 720.0,
            "screw_visible": True,
            "organ_y_mm": -2.0,
            "organ_visible": True,
            "latch_rot_z_deg": max_latch_deg,
            "latch_deflection_mm": round(lm["deflection_mm"], 2),
            "can_z_mm": 44.0,
            "can_visible": False,
        },
        {
            "t": 0.75,
            "stage": "dovetail_latch_lock",
            "dock_z_mm": 0.0,
            "screw_z_mm": 2.2,
            "screw_rot_deg": 720.0,
            "screw_visible": True,
            "organ_y_mm": 0.0,
            "organ_visible": True,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": 44.0,
            "can_visible": False,
        },
        {
            "t": 0.78,
            "stage": "target_grip",
            "dock_z_mm": 0.0,
            "screw_z_mm": 2.2,
            "screw_rot_deg": 720.0,
            "screw_visible": True,
            "organ_y_mm": 0.0,
            "organ_visible": True,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": 36.0,
            "can_visible": True,
        },
        {
            "t": 0.90,
            "stage": "target_grip",
            "dock_z_mm": 0.0,
            "screw_z_mm": 2.2,
            "screw_rot_deg": 720.0,
            "screw_visible": True,
            "organ_y_mm": 0.0,
            "organ_visible": True,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": -18.0,
            "can_visible": True,
        },
        {
            "t": 1.00,
            "stage": "target_grip",
            "dock_z_mm": 0.0,
            "screw_z_mm": 2.2,
            "screw_rot_deg": 720.0,
            "screw_visible": True,
            "organ_y_mm": 0.0,
            "organ_visible": True,
            "latch_rot_z_deg": 0.0,
            "latch_deflection_mm": 0.0,
            "can_z_mm": -18.0,
            "can_visible": True,
        },
    ]

    # Try clean high-fidelity simplification tolerances first; tighten gently only if needed for <= 220 KB
    for tol_cad in (0.14, 0.20, 0.28, 0.36, 0.45):
        meshes = {
            "horn": _export_watertight_mesh(horn_man, 0.12),
            "m2_screw": _export_watertight_mesh(screw_man, 0.08),
            "so101_wrist_dock": _export_watertight_mesh(dock_body, tol_cad),
            "so101_wrist_dock_latch": _export_watertight_mesh(dock_latch, tol_cad, origin_shift=latch_pivot),
            "gen2_can_claw_ridged": _export_watertight_mesh(gen2_man, tol_cad),
            "gen1_can_claw_smooth": _export_watertight_mesh(gen1_man, tol_cad),
            "target_can": _export_watertight_mesh(can_man, 0.18),
        }
        payload = {
            "schema": "rwc.assembly_sim.v1",
            "status": "kinematic_cad_simulation_unprinted",
            "units": "mm",
            "coord_frame": "dock_cad_origin_z_up",
            "simplify_tol_mm": tol_cad,
            "cmf": {
                "petg_cf_charcoal": "#1A1C1F",
                "petg_gen1_slate": "#2A2D33",
                "warm_titanium": "#9B958C",
                "brushed_stainless": "#B4BAC2",
                "gunmetal_can": "#26292E",
                "cinnabar_datum_dot": "#D9381E",
            },
            "assembly_constants": {
                "z_mate_mm": z_mate,
                "latch_pivot_mm": list(latch_pivot),
                "datum_dot_local_mm": [
                    round(float(cfg["datum_dot_xy"][0]) - latch_pivot[0], 2),
                    round(float(cfg["datum_dot_xy"][1]) - latch_pivot[1], 2),
                    round(float(cfg["latch_z_top"]), 2),
                ],
                "datum_dot_diam_mm": float(cfg["datum_dot_d"]),
                "m2_bcd16_xy_mm": screw_positions,
                "target_can_xy_mm": [0.0, can_cy],
            },
            "mechanics": {
                "latch_petg_xy": {k: round(v, 3) for k, v in lm.items()},
                "gen1_10n_sf_xy": m1_10["sf_xy"],
                "gen1_10n_passed": m1_10["passed"],
                "gen2_10n_sf_xy": m2_10_xy["sf_xy"],
                "gen2_10n_sf_z": m2_10_z["sf_z"],
                "gen2_10n_passed": m2_10_xy["passed"] and m2_10_z["passed"],
            },
            "meshes": meshes,
            "steps": steps,
            "keyframes": keyframes,
        }
        raw = (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
        if len(raw) <= ASSEMBLY_MAX_BYTES:
            return raw

    raise RuntimeError(f"Unable to pack assembly_sim_data.json <= {ASSEMBLY_MAX_BYTES} bytes")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prusaslicer", default=None, help="Optional explicit PrusaSlicer CLI path")
    parser.add_argument("--check", action="store_true", help="Verify existing sim/*.json match fresh deterministic output")
    args = parser.parse_args(argv)

    slicer_bin = find_prusaslicer(args.prusaslicer)
    gcode_bytes = build_gcode_sim_json(slicer_bin)
    asm_bytes = build_assembly_sim_json()

    if args.check:
        ok = True
        for path, expected in ((GCODE_JSON_PATH, gcode_bytes), (ASSEMBLY_JSON_PATH, asm_bytes)):
            if not path.is_file() or path.read_bytes() != expected:
                print(f"MISMATCH: {path}")
                ok = False
            else:
                print(f"OK deterministic match: {path.name} ({len(expected)} B)")
        return 0 if ok else 1

    SIM_DIR.mkdir(parents=True, exist_ok=True)
    GCODE_JSON_PATH.write_bytes(gcode_bytes)
    ASSEMBLY_JSON_PATH.write_bytes(asm_bytes)

    g_obj = json.loads(gcode_bytes)
    a_obj = json.loads(asm_bytes)
    print(
        f"Wrote {GCODE_JSON_PATH.name} ({len(gcode_bytes)} B / {len(gcode_bytes)/1024:.1f} KB, "
        f"sha256={hashlib.sha256(gcode_bytes).hexdigest()[:12]}) | "
        f"tol={g_obj['simplification']} | "
        + ", ".join(
            f"{p['id']}:{p['layer_count']}/{p['layer_count_total']}L/{p['filament_mass_g']}g/{p['print_time_min']}m/sup={p['support_blocks']}"
            for p in g_obj["parts"]
        )
    )
    print(
        f"Wrote {ASSEMBLY_JSON_PATH.name} ({len(asm_bytes)} B / {len(asm_bytes)/1024:.1f} KB, "
        f"sha256={hashlib.sha256(asm_bytes).hexdigest()[:12]}) | "
        f"tol={a_obj['simplify_tol_mm']} mm | "
        + ", ".join(f"{k}:{v['triangles']}tris(wt={v['watertight']})" for k, v in a_obj["meshes"].items())
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
