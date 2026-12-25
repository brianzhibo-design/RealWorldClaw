#!/usr/bin/env python3
"""Deterministic Browser Simulation Data Exporter for `hardware/orb-s1/` (`sim/*.json`).

Generates two lightweight, physically grounded JSON datasets for 60 FPS browser WebGL/Canvas
simulation (ZERO local video rendering):

  1. `sim/orb_fold_sim_data.json` (<= 280 KB, schema `rwc.orb_fold_sim.v1`):
     Watertight, 0.1 mm-quantized 3D indexed meshes (`base_hemisphere`, `shell_petal_left`,
     `shell_petal_right`, `yaw_turret`, `arm_link1`, `arm_link2`, `wrist_dock`, `organ_claw`,
     `target_glass`) + smooth multi-stage fold/unfold kinematic keyframes (`t = 0.0 -> 1.0`)
     carrying exact joint angles, clamshell angle, reach, shoulder torque, and containment!

  2. `sim/orb_gcode_sim_data.json` (<= 260 KB, schema `rwc.gcode_sim.v1`):
     Live `PrusaSlicer 2.9.4` slicing of `stl/orb_shell_petal.stl` and
     `stl/orb_base_hemisphere.stl` (0.20 mm layers, 0.40 mm nozzle, PETG, 3p/20% gyroid,
     `--support-material --support-material-threshold 45`), asserting `support_blocks == 0`,
     parsing REAL `G1 X Y Z E` extrusion polylines per layer, deleting temp `.gcode`.

Usage:
    /opt/homebrew/bin/python3.12 -B hardware/orb-s1/export_orb_sim_data.py
    /opt/homebrew/bin/python3.12 -B hardware/orb-s1/export_orb_sim_data.py --check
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
FOLD_JSON_PATH = SIM_DIR / "orb_fold_sim_data.json"
GCODE_JSON_PATH = SIM_DIR / "orb_gcode_sim_data.json"

FOLD_MAX_BYTES = 280 * 1024
GCODE_MAX_BYTES = 260 * 1024
PRUSASLICER_MAC_PATH = Path("/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer")


def find_prusaslicer(explicit_bin: str | None = None) -> Path:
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
        raise ValueError(f"Cannot parse print time: {raw!r}")
    return round(total_sec / 60.0, 2)


def _rdp_simplify(pts: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    if len(pts) <= 2 or eps <= 0.0:
        return pts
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
        seg_sq = dx * dx + dy * dy
        best_idx = -1
        best_d2 = -1.0
        for i in range(lo + 1, hi):
            px, py = pts[i]
            if seg_sq < 1e-12:
                d2 = (px - x0) ** 2 + (py - y0) ** 2
            else:
                t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / seg_sq))
                d2 = (px - (x0 + t * dx)) ** 2 + (py - (y0 + t * dy)) ** 2
            if d2 > best_d2:
                best_d2 = d2
                best_idx = i
        if best_d2 > eps_sq and best_idx != -1:
            keep[best_idx] = True
            stack.append((lo, best_idx))
            stack.append((best_idx, hi))
    return [pts[i] for i, k in enumerate(keep) if k]


def _polyline_len(pts: list[tuple[float, float]]) -> float:
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))


def _classify_feature_type(raw_type: str) -> str | None:
    t = raw_type.strip().lower()
    if "support" in t:
        return "support"
    if "skirt" in t or "brim" in t or "wipe" in t or "custom" in t or "gap fill" in t or t == "perimeter":
        return None
    if "perimeter" in t:
        return "perimeter"
    if "infill" in t or "solid" in t or "bridge" in t or "ironing" in t:
        return "infill"
    return None


def _slice_and_parse(slicer_bin: Path, stl_path: Path, part_id: str) -> dict[str, Any]:
    stl_sha = hashlib.sha256(stl_path.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="rwc-orb-gcode-") as tmpdir:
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
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
        if proc.returncode != 0 or not out_gcode.is_file():
            raise RuntimeError(f"PrusaSlicer failed on {stl_path.name}: {(proc.stderr or proc.stdout)[-400:]}")
        gcode_text = out_gcode.read_text(encoding="utf-8", errors="replace")

    slicer_ver = "PrusaSlicer"
    mass_g: float | None = None
    time_min: float | None = None
    support_blocks = 0
    relative_e = False
    cur_x = cur_y = cur_z = cur_e = 0.0
    cur_type: str | None = None

    layers_map: dict[float, list[tuple[str, list[tuple[float, float]]]]] = {}
    cur_poly: list[tuple[float, float]] = []
    cur_poly_type: str | None = None
    cur_poly_z: float | None = None

    def _flush() -> None:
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
    raw_segs = 0

    for line in gcode_text.splitlines():
        if line.startswith(";"):
            m_ver = ver_re.match(line)
            if m_ver:
                slicer_ver = m_ver.group(1)
            elif line.startswith(";TYPE:"):
                _flush()
                mapped = _classify_feature_type(line[6:])
                if mapped == "support":
                    support_blocks += 1
                    cur_type = None
                else:
                    cur_type = mapped
            elif line.startswith(";Z:"):
                _flush()
                try:
                    cur_z = round(float(line[3:].strip()), 2)
                except ValueError:
                    pass
            else:
                m_m = mass_re.match(line)
                if m_m:
                    mass_g = round(float(m_m.group(1)), 2)
                m_t = time_re.match(line)
                if m_t:
                    time_min = _parse_printing_time_min(m_t.group(1))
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
            for ax, vs in tok_re.findall(code):
                if ax == "E":
                    cur_e = float(vs)
            continue
        if not code.startswith(("G0 ", "G1 ")):
            continue

        nx, ny, nz = cur_x, cur_y, cur_z
        de = 0.0
        has_xy = False
        has_e = False
        for ax, vs in tok_re.findall(code):
            v = float(vs)
            if ax == "X":
                nx = v
                has_xy = True
            elif ax == "Y":
                ny = v
                has_xy = True
            elif ax == "Z":
                nz = round(v, 2)
            elif ax == "E":
                has_e = True
                if relative_e:
                    de = v
                else:
                    de = v - cur_e
                    cur_e = v
        if nz != cur_z:
            _flush()
            cur_z = nz

        if has_xy and has_e and de > 1e-6 and cur_type in ("perimeter", "infill") and cur_z > 0.0:
            raw_segs += 1
            for px, py in ((cur_x, cur_y), (nx, ny)):
                min_x = min(min_x, px)
                max_x = max(max_x, px)
                min_y = min(min_y, py)
                max_y = max(max_y, py)
            if not cur_poly or cur_poly_type != cur_type or cur_poly_z != cur_z:
                _flush()
                cur_poly = [(cur_x, cur_y), (nx, ny)]
                cur_poly_type = cur_type
                cur_poly_z = cur_z
            else:
                cur_poly.append((nx, ny))
        elif has_xy:
            _flush()
        cur_x, cur_y = nx, ny

    _flush()
    if support_blocks != 0:
        raise AssertionError(f"{stl_path.name} generated {support_blocks} support blocks (expected 0!)")
    if mass_g is None or time_min is None:
        raise ValueError(f"Missing mass/time summary for {stl_path.name}")

    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)
    sorted_zs = sorted(layers_map.keys())
    centered = [
        (z, [(pt, [(x - cx, y - cy) for x, y in pts]) for pt, pts in layers_map[z]])
        for z in sorted_zs
    ]
    return {
        "slicer_version": slicer_ver,
        "id": part_id,
        "stl_file": f"stl/{stl_path.name}",
        "stl_sha256": stl_sha,
        "bbox_mm": [round(max_x - min_x, 2), round(max_y - min_y, 2), round(sorted_zs[-1], 2)],
        "filament_mass_g": mass_g,
        "print_time_min": time_min,
        "support_blocks": 0,
        "support_mass_g": 0.0,
        "layer_count_total": len(centered),
        "raw_extrusion_segments": raw_segs,
        "_raw_layers": centered,
    }


def build_orb_gcode_sim_json(slicer_bin: Path) -> bytes:
    """Slice orb_shell_petal.stl + orb_base_hemisphere.stl live & pack <= 260 KB JSON."""
    raw_parts = [
        _slice_and_parse(slicer_bin, STL_DIR / "orb_shell_petal.stl", "orb_shell_petal"),
        _slice_and_parse(slicer_bin, STL_DIR / "orb_base_hemisphere.stl", "orb_base_hemisphere"),
    ]

    # Sample evenly across all ~420-470 real 0.20 mm layers to capture complete 3D dome build <= 260 KB!
    for target_layers, tol_p, tol_i, min_len in (
        (36, 0.40, 0.70, 3.0),
        (32, 0.50, 0.85, 3.5),
        (28, 0.60, 1.00, 4.0),
        (24, 0.75, 1.20, 4.5),
        (22, 0.90, 1.50, 5.5),
    ):
        parts_out = []
        for rp in raw_parts:
            rl = rp["_raw_layers"]
            n_tot = len(rl)
            indices = sorted({int(round(k * (n_tot - 1) / (target_layers - 1))) for k in range(target_layers)})
            layers_out = []
            tot_pts = 0
            for idx in indices:
                z_mm, paths = rl[idx]
                paths_out = []
                for ptype, pts in paths:
                    if _polyline_len(pts) < min_len:
                        continue
                    simp = _rdp_simplify(pts, tol_p if ptype == "perimeter" else tol_i)
                    qpts: list[list[float]] = []
                    for x, y in simp:
                        qx, qy = round(x, 1), round(y, 1)
                        if not qpts or qpts[-1][0] != qx or qpts[-1][1] != qy:
                            qpts.append([qx, qy])
                    if len(qpts) >= 2:
                        paths_out.append({"type": ptype, "pts": qpts})
                        tot_pts += len(qpts)
                layers_out.append({"index": idx, "z_mm": round(z_mm, 2), "paths": paths_out})

            parts_out.append(
                {
                    "id": rp["id"],
                    "stl_file": rp["stl_file"],
                    "stl_sha256": rp["stl_sha256"],
                    "bbox_mm": rp["bbox_mm"],
                    "filament_mass_g": rp["filament_mass_g"],
                    "print_time_min": rp["print_time_min"],
                    "support_blocks": rp["support_blocks"],
                    "support_mass_g": rp["support_mass_g"],
                    "layer_count_total": rp["layer_count_total"],
                    "layer_count": len(layers_out),
                    "raw_extrusion_segments": rp["raw_extrusion_segments"],
                    "simplified_points": tot_pts,
                    "layers": layers_out,
                }
            )
        payload = {
            "schema": "rwc.gcode_sim.v1",
            "status": "real_prusaslicer_gcode_simulation_unprinted",
            "slicer": raw_parts[0]["slicer_version"],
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
                "perimeter_tol_mm": tol_p,
                "infill_tol_mm": tol_i,
                "coord_quant_mm": 0.1,
            },
            "bed_mm": [220.0, 220.0],
            "parts": parts_out,
        }
        raw = (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
        if len(raw) <= GCODE_MAX_BYTES:
            return raw

    raise RuntimeError(f"Unable to pack orb_gcode_sim_data.json <= {GCODE_MAX_BYTES} bytes")


# ---------------------------------------------------------------------------
# 2. Watertight Decimated 9-Mesh Fold/Unfold Kinematic Simulation Dataset
# ---------------------------------------------------------------------------

def _export_watertight_mesh(man, tol_mm: float, origin_shift: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> dict[str, Any]:
    import numpy as np
    import trimesh

    if any(abs(c) > 1e-9 for c in origin_shift):
        man = man.translate([-origin_shift[0], -origin_shift[1], -origin_shift[2]])
    simp = man.simplify(tol_mm) if tol_mm > 0.0 else man
    md = simp.to_mesh64()
    verts = np.asarray(md.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(md.tri_verts, dtype=np.int64)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    tm.fix_normals()
    assert tm.is_watertight and tm.is_volume, f"Mesh not watertight at tol={tol_mm}"

    q_verts = [[round(float(x), 1), round(float(y), 1), round(float(z), 1)] for x, y, z in tm.vertices]
    q_faces = [[int(a), int(b), int(c)] for a, b, c in tm.faces]
    lo, hi = tm.bounds[0], tm.bounds[1]
    return {
        "watertight": True,
        "vertices": len(q_verts),
        "triangles": len(q_faces),
        "bbox_mm": [
            [round(float(lo[0]), 1), round(float(lo[1]), 1), round(float(lo[2]), 1)],
            [round(float(hi[0]), 1), round(float(hi[1]), 1), round(float(hi[2]), 1)],
        ],
        "v": q_verts,
        "f": q_faces,
    }


def _build_compact_organ_meshes(m3d, cfg: dict[str, Any]):
    """Build sleek self-contained watertight meshes for yaw_turret, wrist_dock, organ_claw & target_glass."""
    # 1. Yaw turret + shoulder clevis pedestal (sphere coords: Z = -46..-24 mm)
    turret_disc = m3d.Manifold.cylinder(7.0, 34.0, 34.0, circular_segments=28).translate([0.0, 0.0, -45.0])
    clevis = m3d.Manifold.cube([26.0, 34.0, 24.0]).translate([-13.0, 4.0, -40.0])
    yaw_turret = turret_disc + clevis

    # 2. Smooth capsule wrist dock matching hardware/organ-compiler so101_wrist_dock (local origin at wrist pivot!)
    dock_box = m3d.Manifold.cube([34.0, 32.0, 10.2]).translate([-17.0, -14.5, -5.1])
    dock_cap = m3d.Manifold.cylinder(10.2, 16.0, 16.0, circular_segments=24).translate([0.0, 1.5, -5.1])
    wrist_dock = m3d.Manifold.hull(dock_box + dock_cap)

    # 3. Smooth tapered crescent Gen 2 claw (local origin at wrist pivot, reaching forward along -Y!)
    r_in, r_out, h = 34.0, 38.6, 12.0
    cy = -56.4
    pts_outer = []
    pts_inner = []
    n_arc = 28
    for k in range(n_arc + 1):
        a = math.radians(90.0 - 110.0 + 220.0 * (k / n_arc))
        # Subtle sinusoidal inner wave modulation
        wave = 0.9 * (0.5 * (1.0 + math.cos(2.0 * math.pi * 12.0 * (k / n_arc))))
        pts_outer.append((r_out * math.cos(a), cy + r_out * math.sin(a)))
        pts_inner.append(((r_in - wave) * math.cos(a), cy + (r_in - wave) * math.sin(a)))
    ring_2d = pts_outer + list(reversed(pts_inner))
    claw_arc = m3d.CrossSection([ring_2d]).extrude(h).translate([0.0, 0.0, -h / 2.0])
    claw_neck = m3d.Manifold.cube([12.0, 18.0, 10.0]).translate([-6.0, -24.0, -5.0])
    organ_claw = claw_arc + claw_neck

    # 4. Target dark-smoked glass cylinder (Phi 66.0 x 116.0 mm, local bottom at Z = 0)
    r_g, h_g = 33.0, 116.0
    glass_prof = [
        (0.0, 0.0),
        (r_g - 2.0, 0.0),
        (r_g, 2.0),
        (r_g, h_g - 1.5),
        (r_g - 2.5, h_g),
        (r_g - 4.5, h_g - 1.0),
        (r_g - 4.5, 10.0),
        (0.0, 10.0),
    ]
    target_glass = m3d.CrossSection([glass_prof]).revolve(circular_segments=28)
    return yaw_turret, wrist_dock, organ_claw, target_glass


def build_orb_fold_sim_json() -> bytes:
    """Build deterministic 9-mesh fold/unfold simulation JSON <= 280 KB."""
    import manifold3d as m3d

    if str(CAD_DIR) not in sys.path:
        sys.path.insert(0, str(CAD_DIR))
    import orb_kinematics as ok  # noqa: E402
    import orb_s1 as os1  # noqa: E402

    cfg = os1.ORB_CFG
    base_m = os1.build_base_hemisphere_sphere()
    petal_r_m = os1.build_shell_petal_sphere("right")
    petal_l_m = os1.build_shell_petal_sphere("left")

    # Arm links oriented cleanly in local joint frames (origin at joint pivot, extending along +Z!)
    link1_local = os1.build_arm_link1_print().translate([0.0, 0.0, -cfg["link1_thick"] / 2.0]).rotate([0.0, -90.0, 0.0]).translate([18.5, 0.0, 0.0])
    link2_local = os1.build_arm_link2_print().translate([0.0, 0.0, -cfg["link2_thick"] / 2.0]).rotate([0.0, -90.0, 0.0]).translate([-18.0, 0.0, 0.0])
    yaw_turret_m, wrist_dock_m, organ_claw_m, target_glass_m = _build_compact_organ_meshes(m3d, cfg)

    px = float(cfg["pivot_pin_x"])
    pz = float(cfg["pivot_pin_z"])
    pivot_l = (-px, 0.0, pz)
    pivot_r = (px, 0.0, pz)

    mech = ok.compute_torque_and_tipping(payload_g=150.0)
    cont = ok.run_folded_containment_check()
    assert mech["passed"] and cont["passed"], f"Physics/containment failed: {mech}, {cont}"

    # Smooth multi-stage fold/unfold timeline (t = 0.00 -> 1.00)
    raw_kfs = [
        # (t, stage, shell_deg, q_sh, q_el_abs, q_wr_abs, claw_visible, payload_g)
        (0.00, "closed_sphere", 0.0, -6.0, 140.0, 130.0, False, 0.0),
        (0.10, "petals_open", 32.0, -6.0, 140.0, 130.0, False, 0.0),
        (0.20, "petals_open", 78.0, -6.0, 140.0, 130.0, False, 0.0),
        (0.30, "petals_open", 115.0, -6.0, 140.0, 130.0, False, 0.0),
        (0.42, "arm_rise", 115.0, 6.0, 118.0, 110.0, True, 0.0),
        (0.55, "arm_rise", 115.0, 24.0, 96.0, 96.0, True, 0.0),
        (0.70, "arm_extend", 115.0, 44.0, 90.0, 90.0, True, 0.0),
        (0.84, "wrist_align", 115.0, 50.0, 92.0, 90.0, True, 0.0),
        (0.92, "target_engage", 115.0, 52.0, 92.0, 90.0, True, 75.0),
        (1.00, "target_engage", 115.0, 52.0, 92.0, 90.0, True, 150.0),
    ]

    keyframes = []
    sy = float(cfg["shoulder_xyz"][1])
    for t, stage, sh_deg, q1, q2, q3, claw_vis, pay_g in raw_kfs:
        fk = ok.forward_kinematics(q1, q2, q3)
        # Instantaneous shoulder torque at current pose
        y_el = fk["p_elbow_mm"][1]
        y_wr = fk["p_wrist_mm"][1]
        y_gr = fk["p_grip_mm"][1]
        t_inst = 9.81 * (
            (ok.MASS_BUDGET_G["arm_link1_petg"] / 1000.0) * abs(sy - 0.5 * (sy + y_el)) / 1000.0
            + (ok.MASS_BUDGET_G["sts3215_servo_each"] / 1000.0) * abs(sy - y_el) / 1000.0
            + (ok.MASS_BUDGET_G["arm_link2_petg"] / 1000.0) * abs(sy - 0.5 * (y_el + y_wr)) / 1000.0
            + (2.0 * ok.MASS_BUDGET_G["sts3215_servo_each"] / 1000.0) * abs(sy - y_wr) / 1000.0
            + (ok.MASS_BUDGET_G["organ_wrist_and_claw"] / 1000.0) * abs(sy - 0.5 * (y_wr + y_gr)) / 1000.0
            + (pay_g / 1000.0) * abs(sy - y_gr) / 1000.0
        )
        keyframes.append(
            {
                "t": t,
                "stage": stage,
                "shell_open_deg": sh_deg,
                "joint_angles_deg": {
                    "yaw": 0.0,
                    "shoulder": q1,
                    "elbow_abs": q2,
                    "wrist_abs": q3,
                },
                "p_shoulder_mm": fk["p_shoulder_mm"],
                "p_elbow_mm": fk["p_elbow_mm"],
                "p_wrist_mm": fk["p_wrist_mm"],
                "p_grip_mm": fk["p_grip_mm"],
                "reach_from_shoulder_mm": fk["reach_from_shoulder_mm"],
                "shoulder_torque_nm": round(t_inst, 3),
                "contained_in_sphere": stage == "closed_sphere",
                "organ_claw_visible": claw_vis,
                "payload_g": pay_g,
            }
        )

    steps = [
        {
            "id": "closed_sphere",
            "index": 1,
            "t_start": 0.0,
            "t_end": 0.08,
            "title": "STATE 01 · Closed Ø200 mm Sphere",
            "subtitle": "All 5-DOF joints & wrist dock tucked strictly within R <= 86.8 mm (0.000 mm³ shell collision)",
        },
        {
            "id": "petals_open",
            "index": 2,
            "t_start": 0.08,
            "t_end": 0.30,
            "title": "STATE 02 · Clamshell Petals Open 115°",
            "subtitle": "Symmetric upper hemispheres part cleanly around satin warm-titanium equatorial pivots",
        },
        {
            "id": "arm_rise",
            "index": 3,
            "t_start": 0.30,
            "t_end": 0.70,
            "title": "STATE 03 · 5-DOF Arm Unfolds",
            "subtitle": "STS3215 shoulder & elbow lift smooth capsule links L1=92 mm + L2=84 mm clear of equator",
        },
        {
            "id": "target_engage",
            "index": 4,
            "t_start": 0.70,
            "t_end": 1.0,
            "title": "STATE 04 · Organ-Compiler Wrist Engages Target",
            "subtitle": "232.5 mm active reach (252 mm max) · 23.1% STS3215 stall · SF_tip = 2.52 on Ø104 mm foot",
        },
    ]

    fk_open = ok.forward_kinematics(cfg["open_q_sh_deg"], cfg["open_q_el_abs_deg"], 90.0)
    target_xy = [0.0, round(fk_open["p_grip_mm"][1], 1)]

    # Pick cleanest watertight mesh tolerance that fits strictly <= 280 KB
    for tol_shell, tol_link in ((0.45, 0.25), (0.65, 0.35), (0.90, 0.45), (1.20, 0.55)):
        meshes = {
            "base_hemisphere": _export_watertight_mesh(base_m, tol_shell),
            "shell_petal_left": _export_watertight_mesh(petal_l_m, tol_shell, origin_shift=pivot_l),
            "shell_petal_right": _export_watertight_mesh(petal_r_m, tol_shell, origin_shift=pivot_r),
            "yaw_turret": _export_watertight_mesh(yaw_turret_m, 0.30),
            "arm_link1": _export_watertight_mesh(link1_local, tol_link),
            "arm_link2": _export_watertight_mesh(link2_local, tol_link),
            "wrist_dock": _export_watertight_mesh(wrist_dock_m, 0.35),
            "organ_claw": _export_watertight_mesh(organ_claw_m, 0.35),
            "target_glass": _export_watertight_mesh(target_glass_m, 0.40),
        }
        payload = {
            "schema": "rwc.orb_fold_sim.v1",
            "status": "kinematic_cad_simulation_unprinted",
            "units": "mm",
            "coord_frame": "sphere_center_origin_z_up",
            "cmf": {
                "volcanic_charcoal": "#1A1C1F",
                "warm_titanium": "#9B958C",
                "smoked_optical": "#101216",
                "amber_hairline": "#D48A3B",
                "cinnabar_datum_dot": "#D9381E",
                "smoked_glass": "#38414C",
            },
            "constants": {
                "sphere_diam_mm": 200.0,
                "desk_z_mm": float(cfg["desk_z"]),
                "foot_diam_mm": round(2.0 * float(cfg["foot_r"]), 2),
                "seam_gap_mm": float(cfg["seam_gap"]),
                "petal_pivot_left_mm": list(pivot_l),
                "petal_pivot_right_mm": list(pivot_r),
                "shoulder_pivot_mm": list(cfg["shoulder_xyz"]),
                "target_glass_xy_mm": target_xy,
            },
            "proofs": {
                "mechanics": mech,
                "containment_3d": {
                    "pack_radius_limit_mm": cont["pack_radius_limit_mm"],
                    "max_folded_radius_mm": cont["max_folded_radius_mm"],
                    "max_intersection_mm3": cont["max_intersection_mm3"],
                    "pairs_checked": len(cont["boolean_intersections_mm3"]),
                    "passed": cont["passed"],
                },
            },
            "meshes": meshes,
            "steps": steps,
            "keyframes": keyframes,
        }
        raw = (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
        if len(raw) <= FOLD_MAX_BYTES:
            return raw

    raise RuntimeError(f"Unable to pack orb_fold_sim_data.json <= {FOLD_MAX_BYTES} bytes")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prusaslicer", default=None, help="Explicit PrusaSlicer CLI path")
    parser.add_argument("--check", action="store_true", help="Verify existing sim/*.json match fresh deterministic output")
    args = parser.parse_args(argv)

    slicer_bin = find_prusaslicer(args.prusaslicer)
    fold_bytes = build_orb_fold_sim_json()
    gcode_bytes = build_orb_gcode_sim_json(slicer_bin)

    if args.check:
        ok = True
        for path, exp in ((FOLD_JSON_PATH, fold_bytes), (GCODE_JSON_PATH, gcode_bytes)):
            if not path.is_file() or path.read_bytes() != exp:
                print(f"MISMATCH: {path}")
                ok = False
            else:
                print(f"OK deterministic match: {path.name} ({len(exp)} B)")
        return 0 if ok else 1

    SIM_DIR.mkdir(parents=True, exist_ok=True)
    FOLD_JSON_PATH.write_bytes(fold_bytes)
    GCODE_JSON_PATH.write_bytes(gcode_bytes)

    f_obj = json.loads(fold_bytes)
    g_obj = json.loads(gcode_bytes)
    print(
        f"Wrote {FOLD_JSON_PATH.name} ({len(fold_bytes)} B / {len(fold_bytes)/1024:.1f} KB, "
        f"sha256={hashlib.sha256(fold_bytes).hexdigest()[:12]}) | "
        f"meshes={len(f_obj['meshes'])} kfs={len(f_obj['keyframes'])} | "
        + ", ".join(f"{k}:{v['triangles']}t" for k, v in f_obj["meshes"].items())
    )
    print(
        f"Wrote {GCODE_JSON_PATH.name} ({len(gcode_bytes)} B / {len(gcode_bytes)/1024:.1f} KB, "
        f"sha256={hashlib.sha256(gcode_bytes).hexdigest()[:12]}) | "
        + ", ".join(
            f"{p['id']}:{p['layer_count']}/{p['layer_count_total']}L/{p['filament_mass_g']}g/sup={p['support_blocks']}"
            for p in g_obj["parts"]
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
