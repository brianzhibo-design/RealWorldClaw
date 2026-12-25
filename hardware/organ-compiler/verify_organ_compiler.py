#!/usr/bin/env python3
"""Pure-stdlib CI verifier for RealWorldClaw Organ Compiler (`hardware/organ-compiler/`).

Verifies:
  1. All 4 binary STLs (watertight closed float32 half-edge manifold, 0 duplicate-vertex
     faces, exact byte size, signed volume, min_z == 0.00 mm, <= 220 mm bed bounds,
     and Gen 2 > Gen 1 physical triangle/volume delta).
  2. Compositional primitive registry (all 5 primitives present) & first-principles FDM
     anisotropy / XY snap-latch mechanics (Gen 1 fails @ 10 N, Gen 2 passes @ 10 N in
     both XY and upright Z; latch pull-out >= 15 N even at mu=0.18; strain < 2.0%).
  3. A4 calibration mat SVG (`210 x 297 mm`, 4 canonical `DICT_4X4_50` 50.0 mm markers,
     exact 100.0 mm horizontal + 50.0 mm vertical ruler check bars, deterministic match).
  4. Relative Markdown links in `hardware/organ-compiler/README.md`.
  5. Optional `--regen` mode: runs `cad/organ_primitives.py --check` (byte-identical STL
     regeneration + 0.000 mm^3 8-pair 3D boolean interference under manifold3d).

Usage:
    python3 -B hardware/organ-compiler/verify_organ_compiler.py
    python3 -B hardware/organ-compiler/verify_organ_compiler.py --json
    /opt/homebrew/bin/python3.12 -B hardware/organ-compiler/verify_organ_compiler.py --regen
"""

from __future__ import annotations

import argparse
import ast
import collections
import hashlib
import json
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
CAD_DIR = ROOT / "cad"
STL_DIR = ROOT / "stl"
CAL_DIR = ROOT / "calibration"
RENDERS_DIR = ROOT / "renders"
RENDER_SCRIPT = ROOT / "render_organ_studio.py"
README_PATH = ROOT / "README.md"

if str(CAD_DIR) not in sys.path:
    sys.path.insert(0, str(CAD_DIR))
if str(CAL_DIR) not in sys.path:
    sys.path.insert(0, str(CAL_DIR))

from generate_mat import (  # noqa: E402
    DICT_4X4_50_BYTES,
    build_a4_calibration_mat_svg,
    decode_aruco_4x4,
)
from organ_primitives import (  # noqa: E402
    GEN1_CAN_CLAW_PARAMS,
    GEN2_CAN_CLAW_PARAMS,
    PRIMITIVE_BUILDERS,
    check_fdm_mechanics,
    compute_latch_mechanics,
)

EXPECTED_PRIMITIVES = (
    "cylindrical_cradle_jaw",
    "finray_compliant_finger",
    "thin_object_scoop_wedge",
    "narrow_gap_hook",
    "switch_pusher_tip",
)

# Expected STL geometric sanity envelopes: (min_vol_cm3, max_vol_cm3, max_xy_mm, max_z_mm)
EXPECTED_STLS: dict[str, tuple[float, float, float, float]] = {
    "so101_wrist_dock.stl": (5.0, 9.0, 45.0, 14.0),
    "so101_fit_coupon.stl": (1.2, 3.2, 40.0, 8.0),
    "gen1_can_claw_smooth.stl": (5.5, 9.5, 95.0, 16.0),
    "gen2_can_claw_ridged.stl": (8.5, 14.0, 98.0, 16.0),
}

EXPECTED_RENDERS: dict[str, tuple[int, int]] = {
    "organ_hero_mated.jpg": (1920, 1200),
    "organ_gen1_vs_gen2.jpg": (1920, 1080),
    "organ_exploded_cmf.jpg": (1920, 1200),
    "organ_primitives_lineup.jpg": (1920, 1080),
}
GLB_NAME = "organ_mated_assembly.glb"
GLB_MAX_BYTES = 600 * 1024  # 600 KB ceiling for interactive web 3D loading

REQUIRED_RENDER_FUNCS = (
    "render_hero_mated",
    "render_gen1_vs_gen2",
    "render_exploded_cmf",
    "render_primitives_lineup",
    "export_mated_glb",
)


def parse_jpeg_dimensions(raw: bytes) -> tuple[int, int]:
    """Pure-stdlib JPEG SOF header width/height parser."""
    if len(raw) < 4 or raw[0:2] != b"\xff\xd8":
        raise ValueError("Not a valid JPEG (missing SOI)")
    idx = 2
    n = len(raw)
    while idx + 4 <= n:
        if raw[idx] != 0xFF:
            idx += 1
            continue
        while idx < n and raw[idx] == 0xFF:
            idx += 1
        if idx >= n:
            break
        marker = raw[idx]
        idx += 1
        if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
            continue
        if idx + 2 > n:
            break
        seg_len = struct.unpack_from(">H", raw, idx)[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if idx + 7 > n:
                raise ValueError("Truncated JPEG SOF segment")
            h, w = struct.unpack_from(">HH", raw, idx + 3)
            return (w, h)
        idx += seg_len
    raise ValueError("JPEG SOF dimension marker not found")


def inspect_glb_stdlib(path: Path) -> dict[str, Any]:
    """Pure-stdlib glTF 2.0 binary (.glb) header, JSON chunk & byte-size verifier."""
    raw = path.read_bytes()
    if len(raw) < 20 or raw[0:4] != b"glTF":
        raise ValueError(f"{path.name}: invalid glTF magic")
    version, total_len = struct.unpack_from("<II", raw, 4)
    if version != 2 or total_len != len(raw):
        raise ValueError(f"{path.name}: invalid glTF version={version} or length={total_len}!={len(raw)}")
    chunk_len, chunk_type = struct.unpack_from("<II", raw, 12)
    if chunk_type != 0x4E4F534A or 20 + chunk_len > len(raw):
        raise ValueError(f"{path.name}: missing/truncated JSON chunk")
    gltf_json = json.loads(raw[20 : 20 + chunk_len].decode("utf-8"))
    meshes = len(gltf_json.get("meshes", []))
    materials = len(gltf_json.get("materials", []))
    return {
        "file": path.name,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "gltf_version": version,
        "meshes": meshes,
        "materials": materials,
        "size_ok": len(raw) <= GLB_MAX_BYTES and meshes >= 2 and materials >= 2,
    }


def verify_render_studio_assets() -> tuple[dict[str, Any], list[str]]:
    """Verify render_organ_studio.py AST, 4 Style A JPEGs, and interactive GLB (pure stdlib)."""
    errs: list[str] = []
    studio_ast: dict[str, Any] = {"exists": RENDER_SCRIPT.is_file(), "passed": False}
    if not RENDER_SCRIPT.is_file():
        errs.append("Missing render_organ_studio.py")
    else:
        tree = ast.parse(RENDER_SCRIPT.read_text(encoding="utf-8"))
        top_imports: list[str] = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                top_imports.extend(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                top_imports.append(node.module.split(".")[0])
        funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
        missing_f = [f for f in REQUIRED_RENDER_FUNCS if f not in funcs]
        non_stdlib_top = [m for m in top_imports if m not in sys.stdlib_module_names]
        ast_ok = not missing_f and not non_stdlib_top
        studio_ast = {
            "exists": True,
            "missing_functions": missing_f,
            "non_stdlib_top_imports": non_stdlib_top,
            "passed": ast_ok,
        }
        if not ast_ok:
            errs.append(f"render_organ_studio.py AST check failed: {studio_ast}")

    jpegs: dict[str, Any] = {}
    for fname, (exp_w, exp_h) in sorted(EXPECTED_RENDERS.items()):
        p = RENDERS_DIR / fname
        if not p.is_file():
            errs.append(f"Missing render JPEG: renders/{fname}")
            continue
        raw = p.read_bytes()
        w, h = parse_jpeg_dimensions(raw)
        ok = (w, h) == (exp_w, exp_h) and len(raw) >= 40_000
        jpegs[fname] = {
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "resolution": [w, h],
            "passed": ok,
        }
        if not ok:
            errs.append(f"renders/{fname}: expected {exp_w}x{exp_h} (>=40KB), got {w}x{h} ({len(raw)} B)")

    glb_path = RENDERS_DIR / GLB_NAME
    glb_info: dict[str, Any]
    if not glb_path.is_file():
        glb_info = {"exists": False, "size_ok": False}
        errs.append(f"Missing interactive GLB: renders/{GLB_NAME}")
    else:
        glb_info = inspect_glb_stdlib(glb_path)
        if not glb_info["size_ok"]:
            errs.append(f"renders/{GLB_NAME}: failed size/schema check ({glb_info})")

    return (
        {
            "studio_script": studio_ast,
            "jpegs": jpegs,
            "glb": glb_info,
            "passed": len(errs) == 0,
        },
        errs,
    )


def inspect_binary_stl(path: Path) -> dict[str, Any]:
    """Pure-stdlib binary STL geometry, closed half-edge watertightness & volume check."""
    raw = path.read_bytes()
    if len(raw) < 84:
        raise ValueError(f"{path.name}: too short ({len(raw)} B)")
    tri_count = struct.unpack_from("<I", raw, 80)[0]
    expected_bytes = 84 + 50 * tri_count
    if len(raw) != expected_bytes:
        raise ValueError(f"{path.name}: byte size {len(raw)} != expected {expected_bytes}")
    if tri_count == 0:
        raise ValueError(f"{path.name}: zero triangles")

    header_ascii = raw[:80].split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()
    edges: collections.Counter[tuple[tuple[float, float, float], tuple[float, float, float]]] = (
        collections.Counter()
    )
    dup_vertex_faces = 0
    signed_vol6 = 0.0
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")

    for i in range(tri_count):
        vals = struct.unpack_from("<12fH", raw, 84 + 50 * i)
        x0, y0, z0 = vals[3], vals[4], vals[5]
        x1, y1, z1 = vals[6], vals[7], vals[8]
        x2, y2, z2 = vals[9], vals[10], vals[11]

        for x, y, z in ((x0, y0, z0), (x1, y1, z1), (x2, y2, z2)):
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
            if z < min_z:
                min_z = z
            if z > max_z:
                max_z = z

        v0 = (round(x0, 5), round(y0, 5), round(z0, 5))
        v1 = (round(x1, 5), round(y1, 5), round(z1, 5))
        v2 = (round(x2, 5), round(y2, 5), round(z2, 5))
        if v0 == v1 or v1 == v2 or v2 == v0:
            dup_vertex_faces += 1
        edges[(v0, v1)] += 1
        edges[(v1, v2)] += 1
        edges[(v2, v0)] += 1

        # Signed 6 * tetrahedron volume from origin
        signed_vol6 += (
            x0 * (y1 * z2 - y2 * z1)
            - y0 * (x1 * z2 - x2 * z1)
            + z0 * (x1 * y2 - x2 * y1)
        )

    unmatched_half_edges = sum(1 for (a, b), cnt in edges.items() if edges.get((b, a), 0) != cnt)
    vol_cm3 = signed_vol6 / 6000.0
    return {
        "file": path.name,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "header": header_ascii,
        "triangles": tri_count,
        "dup_vertex_faces": dup_vertex_faces,
        "unmatched_half_edges": unmatched_half_edges,
        "watertight_closed_manifold": unmatched_half_edges == 0 and dup_vertex_faces == 0,
        "volume_cm3": round(vol_cm3, 3),
        "min_z_mm": round(min_z, 4),
        "bbox_mm": [round(max_x - min_x, 2), round(max_y - min_y, 2), round(max_z - min_z, 2)],
    }


def verify_a4_calibration_mat(svg_path: Path) -> dict[str, Any]:
    """Verify A4 SVG dimensions, 4 canonical DICT_4X4_50 markers, and ruler check bars."""
    raw = svg_path.read_bytes()
    expected = build_a4_calibration_mat_svg().encode("utf-8")
    deterministic_match = raw == expected

    tree = ET.fromstring(raw.decode("utf-8"))
    ns = "{http://www.w3.org/2000/svg}"
    width = tree.attrib.get("width", "")
    height = tree.attrib.get("height", "")
    view_box = tree.attrib.get("viewBox", "")
    aruco_dict = tree.attrib.get("data-aruco-dict", "")

    markers_found: dict[int, dict[str, Any]] = {}
    ruler_100_ok = False
    ruler_50_y_ok = False

    for g in tree.iter(f"{ns}g"):
        gid = g.attrib.get("id", "")
        if gid.startswith("aruco-id-"):
            mid = int(g.attrib["data-aruco-id"])
            rects = list(g.findall(f"{ns}rect"))
            outer = rects[0]
            w_mm = float(outer.attrib["width"])
            h_mm = float(outer.attrib["height"])
            white_cells = sum(1 for r in rects[1:] if r.attrib.get("fill", "").lower() == "#ffffff")
            expected_white = sum(sum(row) for row in decode_aruco_4x4(mid))
            markers_found[mid] = {
                "size_mm": [round(w_mm, 2), round(h_mm, 2)],
                "white_cells": white_cells,
                "expected_white_cells": expected_white,
                "bits_match": white_cells == expected_white and mid in DICT_4X4_50_BYTES,
            }
        elif gid == "ruler-check-bar-100mm":
            rects = list(g.findall(f"{ns}rect"))
            ruler_100_ok = any(abs(float(r.attrib.get("width", "0")) - 100.0) < 1e-6 for r in rects)
        elif gid == "ruler-check-bar-50mm-y":
            rects = list(g.findall(f"{ns}rect"))
            ruler_50_y_ok = any(abs(float(r.attrib.get("height", "0")) - 50.0) < 1e-6 for r in rects)

    all_4_ok = (
        sorted(markers_found.keys()) == [0, 1, 2, 3]
        and all(m["size_mm"] == [50.0, 50.0] and m["bits_match"] for m in markers_found.values())
    )
    passed = (
        deterministic_match
        and width == "210mm"
        and height == "297mm"
        and view_box == "0 0 210 297"
        and aruco_dict == "DICT_4X4_50"
        and all_4_ok
        and ruler_100_ok
        and ruler_50_y_ok
    )
    return {
        "file": svg_path.name,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "deterministic_match": deterministic_match,
        "width": width,
        "height": height,
        "viewBox": view_box,
        "aruco_dict": aruco_dict,
        "markers": {str(k): markers_found[k] for k in sorted(markers_found)},
        "ruler_100mm_ok": ruler_100_ok,
        "ruler_50mm_y_ok": ruler_50_y_ok,
        "passed": passed,
    }


def verify_readme_links(readme_path: Path) -> dict[str, Any]:
    """Verify all relative Markdown links inside README.md resolve to existing targets."""
    if not readme_path.is_file():
        return {"exists": False, "links_checked": 0, "broken": ["README.md missing"], "passed": False}
    text = readme_path.read_text(encoding="utf-8")
    link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    checked = 0
    broken: list[str] = []
    for raw_target in link_re.findall(text):
        target = raw_target.strip().split("#", 1)[0]
        if not target or target.startswith(("http://", "https://", "mailto:")):
            continue
        checked += 1
        resolved = (readme_path.parent / target).resolve()
        if not resolved.exists():
            broken.append(raw_target)
    return {
        "exists": True,
        "links_checked": checked,
        "broken": broken,
        "passed": checked > 0 and len(broken) == 0,
    }


def run_verification(regen: bool = False) -> dict[str, Any]:
    errors: list[str] = []

    # 1. Verify all 4 binary STLs
    stl_results: dict[str, Any] = {}
    for fname, (v_lo, v_hi, max_xy, max_z) in sorted(EXPECTED_STLS.items()):
        p = STL_DIR / fname
        if not p.is_file():
            errors.append(f"Missing STL: {fname}")
            continue
        info = inspect_binary_stl(p)
        stl_results[fname] = info
        if not info["watertight_closed_manifold"]:
            errors.append(
                f"{fname}: not closed manifold (unmatched={info['unmatched_half_edges']}, dup={info['dup_vertex_faces']})"
            )
        if abs(info["min_z_mm"]) > 1e-3:
            errors.append(f"{fname}: min_z={info['min_z_mm']} != 0.0")
        if not (v_lo <= info["volume_cm3"] <= v_hi):
            errors.append(f"{fname}: volume {info['volume_cm3']} cm3 outside [{v_lo}, {v_hi}]")
        bx, by, bz = info["bbox_mm"]
        if bx > max_xy or by > max_xy or bz > max_z or max(bx, by, bz) > 220.0:
            errors.append(f"{fname}: bbox {info['bbox_mm']} exceeds limit ({max_xy}x{max_xy}x{max_z})")

    if "gen1_can_claw_smooth.stl" in stl_results and "gen2_can_claw_ridged.stl" in stl_results:
        g1 = stl_results["gen1_can_claw_smooth.stl"]
        g2 = stl_results["gen2_can_claw_ridged.stl"]
        if not (g2["triangles"] > g1["triangles"] and g2["volume_cm3"] > g1["volume_cm3"]):
            errors.append("Gen 2 STL must have strictly more triangles and volume than Gen 1")

    # 2. Verify 5 compositional primitives + FDM anisotropy & snap-latch mechanics
    missing_prims = [p for p in EXPECTED_PRIMITIVES if p not in PRIMITIVE_BUILDERS]
    if missing_prims:
        errors.append(f"Missing primitives: {missing_prims}")

    latch = compute_latch_mechanics("PETG")
    if latch["root_strain_pct"] >= 2.0:
        errors.append(f"Latch strain {latch['root_strain_pct']:.2f}% >= 2.0% elastic limit")
    if latch["sf_xy"] < 2.0:
        errors.append(f"Latch SF_XY {latch['sf_xy']:.2f} < 2.0")
    if latch["pull_out_force_n"] < 15.0 or latch["pull_out_min_mu018_n"] < 15.0:
        errors.append(f"Latch pull-out retention below 15 N target: {latch}")
    if latch["dovetail_overhang_deg"] >= 45.0:
        errors.append(f"Dovetail overhang {latch['dovetail_overhang_deg']:.1f} deg >= 45 deg")

    m_g1_5n = check_fdm_mechanics(GEN1_CAN_CLAW_PARAMS, load_n=5.0, print_orientation="flat_xy")
    m_g1_10n = check_fdm_mechanics(GEN1_CAN_CLAW_PARAMS, load_n=10.0, print_orientation="flat_xy")
    m_g2_10n_xy = check_fdm_mechanics(GEN2_CAN_CLAW_PARAMS, load_n=10.0, print_orientation="flat_xy")
    m_g2_10n_z = check_fdm_mechanics(GEN2_CAN_CLAW_PARAMS, load_n=10.0, print_orientation="upright_z")

    if not m_g1_5n["passed"]:
        errors.append(f"Gen 1 @ 5 N should pass baseline check: {m_g1_5n}")
    if m_g1_10n["passed"]:
        errors.append(f"Gen 1 @ 10 N should fail thin-wall stress check: {m_g1_10n}")
    if not m_g2_10n_xy["passed"]:
        errors.append(f"Gen 2 @ 10 N (XY) must pass SF >= 2.0: {m_g2_10n_xy}")
    if not m_g2_10n_z["passed"]:
        errors.append(f"Gen 2 @ 10 N (upright Z) must pass SF >= 2.0: {m_g2_10n_z}")
    if not (
        GEN2_CAN_CLAW_PARAMS["ridge_depth_mm"] > GEN1_CAN_CLAW_PARAMS["ridge_depth_mm"]
        and GEN2_CAN_CLAW_PARAMS["jaw_gap_mm"] < GEN1_CAN_CLAW_PARAMS["jaw_gap_mm"]
        and GEN2_CAN_CLAW_PARAMS["wall_mm"] > GEN1_CAN_CLAW_PARAMS["wall_mm"]
        and m_g2_10n_xy["sf_xy"] > 2.5 * m_g1_10n["sf_xy"]
    ):
        errors.append("Gen 2 evolution deltas vs Gen 1 did not meet strict improvement criteria")

    # 3. Verify A4 calibration mat SVG
    svg_path = CAL_DIR / "a4_calibration_mat.svg"
    if not svg_path.is_file():
        mat_res: dict[str, Any] = {"passed": False, "error": "a4_calibration_mat.svg missing"}
        errors.append("Missing calibration/a4_calibration_mat.svg")
    else:
        mat_res = verify_a4_calibration_mat(svg_path)
        if not mat_res["passed"]:
            errors.append(f"A4 calibration mat check failed: {mat_res}")

    # 4. Verify Style A Blender studio render suite & interactive GLB (pure stdlib)
    renders_res, render_errs = verify_render_studio_assets()
    errors.extend(render_errs)

    # 5. Verify README relative links
    readme_res = verify_readme_links(README_PATH)
    if not readme_res["passed"]:
        errors.append(f"README link check failed: {readme_res['broken']}")

    # 5. Optional --regen deterministic CAD + 3D interference check
    regen_res: dict[str, Any] | None = None
    if regen:
        p_cad = subprocess.run(
            [sys.executable, "-B", str(CAD_DIR / "organ_primitives.py"), "--out-dir", str(STL_DIR), "--check"],
            capture_output=True,
            text=True,
            check=False,
        )
        p_mat = subprocess.run(
            [sys.executable, "-B", str(CAL_DIR / "generate_mat.py"), "--out", str(svg_path), "--check"],
            capture_output=True,
            text=True,
            check=False,
        )
        regen_ok = p_cad.returncode == 0 and p_mat.returncode == 0
        regen_res = {
            "cad_returncode": p_cad.returncode,
            "cad_output_lines": [ln.strip() for ln in p_cad.stdout.splitlines() if ln.strip()],
            "mat_returncode": p_mat.returncode,
            "mat_output_lines": [ln.strip() for ln in p_mat.stdout.splitlines() if ln.strip()],
            "passed": regen_ok,
        }
        if not regen_ok:
            errors.append(f"--regen failed: cad_rc={p_cad.returncode} {p_cad.stderr.strip()} | mat_rc={p_mat.returncode}")

    return {
        "schema": "rwc.organ_compiler_verify.v1",
        "status": "design_stage_unprinted_verified_in_cad_and_slicer",
        "primitives_registered": sorted(PRIMITIVE_BUILDERS.keys()),
        "stls": stl_results,
        "latch_mechanics_petg_xy": {k: round(v, 3) for k, v in latch.items()},
        "fdm_anisotropy_comparison": {
            "gen1_5n_flat_xy": m_g1_5n,
            "gen1_10n_flat_xy": m_g1_10n,
            "gen2_10n_flat_xy": m_g2_10n_xy,
            "gen2_10n_upright_z": m_g2_10n_z,
        },
        "calibration_mat": mat_res,
        "renders": renders_res,
        "readme_links": readme_res,
        "regen_check": regen_res,
        "errors": errors,
        "passed": len(errors) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit deterministic JSON report")
    parser.add_argument(
        "--regen",
        action="store_true",
        help="Also run CAD STL regeneration & 3D interference --check (requires manifold3d)",
    )
    args = parser.parse_args(argv)

    report = run_verification(regen=args.regen)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("RealWorldClaw Organ Compiler Verifier (design stage — unprinted)")
        for fname, info in report["stls"].items():
            print(
                f"  STL {fname:26s} | {info['bytes']:6d} B | {info['triangles']:4d} tris | "
                f"V={info['volume_cm3']:5.2f} cm3 | bbox={info['bbox_mm']} | "
                f"watertight={info['watertight_closed_manifold']} | min_z={info['min_z_mm']:.4f}"
            )
        lm = report["latch_mechanics_petg_xy"]
        print(
            f"  Latch (PETG XY): strain={lm['root_strain_pct']:.2f}%, SF_XY={lm['sf_xy']:.2f}, "
            f"push={lm['push_in_force_n']:.1f} N, pull={lm['pull_out_force_n']:.1f} N "
            f"(mu=0.18: {lm['pull_out_min_mu018_n']:.1f} N), dovetail={lm['dovetail_overhang_deg']:.1f} deg"
        )
        cmp = report["fdm_anisotropy_comparison"]
        print(
            f"  Gen1 @5N SF_XY={cmp['gen1_5n_flat_xy']['sf_xy']:.2f} (pass) | "
            f"Gen1 @10N SF_XY={cmp['gen1_10n_flat_xy']['sf_xy']:.2f} (fail) | "
            f"Gen2 @10N SF_XY={cmp['gen2_10n_flat_xy']['sf_xy']:.2f} / "
            f"SF_Z={cmp['gen2_10n_upright_z']['sf_z']:.2f} (both pass)"
        )
        cm = report["calibration_mat"]
        print(
            f"  A4 Mat: {cm.get('width')}x{cm.get('height')} {cm.get('aruco_dict')} | "
            f"ruler_100mm={cm.get('ruler_100mm_ok')} | ruler_50mm_y={cm.get('ruler_50mm_y_ok')} | "
            f"deterministic={cm.get('deterministic_match')}"
        )
        rn = report["renders"]
        glb = rn.get("glb", {})
        print(
            f"  Studio Renders: {len(rn.get('jpegs', {}))}/{len(EXPECTED_RENDERS)} JPEGs | "
            f"GLB={glb.get('bytes', 0)} B (meshes={glb.get('meshes', 0)}, ok={glb.get('size_ok')}) | "
            f"passed={rn.get('passed')}"
        )
        rl = report["readme_links"]
        print(f"  README links: checked={rl['links_checked']} broken={len(rl['broken'])}")
        if report["regen_check"] is not None:
            print(f"  Regen + 3D interference: passed={report['regen_check']['passed']}")
        if report["errors"]:
            print("FAIL:")
            for err in report["errors"]:
                print(f"  - {err}")
        else:
            print("PASS: all organ-compiler checks green.")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
