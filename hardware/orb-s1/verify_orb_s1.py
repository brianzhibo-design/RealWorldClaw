#!/usr/bin/env python3
"""Pure-stdlib CI verifier for `RWC-ORB S1` (`hardware/orb-s1/`).

Verifies:
  1. All 4 desktop-printable binary STLs (closed half-edge watertight manifold, 0 dup-vertex
     faces, min_z == 0.0000 mm, <= 220 x 220 x 200 mm printer bed bounds, volume envelopes).
  2. First-principles physics proofs from `cad/orb_kinematics.py` (STS3215 worst-case shoulder
     holding torque <= 30.0% of 3.0 N*m stall; static tipping SF_tip >= 2.2 on Ø104 mm foot).
  3. Browser simulation JSONs (`sim/orb_fold_sim_data.json` <= 280 KB, 9 watertight meshes +
     monotonic fold/unfold keyframes; `sim/orb_gcode_sim_data.json` <= 260 KB, `support_blocks == 0`,
     layers > 20, matching STL SHA-256) and AST stdlib top-level purity of helper scripts.
  4. All 3 serene `BLENDER_EEVEE` studio JPEGs (`1920 x 1200`, >= 40 KB) & `render_orb_studio.py` AST.
  5. `bom.csv` schema integrity & relative Markdown links in `README.md`.
  6. Optional `--regen` mode: runs `cad/orb_s1.py --check`, `cad/orb_kinematics.py --check-3d`
     (16-pair 0.000000 mm^3 boolean containment & R <= 92.0 mm), and `export_orb_sim_data.py --check`.

Usage:
    python3 -B hardware/orb-s1/verify_orb_s1.py
    python3 -B hardware/orb-s1/verify_orb_s1.py --json
    /opt/homebrew/bin/python3.12 -B hardware/orb-s1/verify_orb_s1.py --regen
"""

from __future__ import annotations

import argparse
import ast
import collections
import csv
import hashlib
import json
import re
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
CAD_DIR = ROOT / "cad"
STL_DIR = ROOT / "stl"
SIM_DIR = ROOT / "sim"
RENDERS_DIR = ROOT / "renders"
BOM_PATH = ROOT / "bom.csv"
README_PATH = ROOT / "README.md"
RENDER_SCRIPT = ROOT / "render_orb_studio.py"
SIM_SCRIPT = ROOT / "export_orb_sim_data.py"

if str(CAD_DIR) not in sys.path:
    sys.path.insert(0, str(CAD_DIR))

from orb_kinematics import compute_torque_and_tipping  # noqa: E402

# Expected STL geometric sanity envelopes: (min_vol_cm3, max_vol_cm3, max_xy_mm, max_z_mm)
EXPECTED_STLS: dict[str, tuple[float, float, float, float]] = {
    "orb_base_hemisphere.stl": (250.0, 520.0, 220.0, 110.0),
    "orb_shell_petal.stl": (200.0, 480.0, 220.0, 120.0),
    "orb_arm_link1.stl": (12.0, 45.0, 140.0, 25.0),
    "orb_arm_link2.stl": (10.0, 38.0, 130.0, 25.0),
}

EXPECTED_RENDERS: dict[str, tuple[int, int]] = {
    "orb_closed_sphere.jpg": (1920, 1200),
    "orb_unfolding_mid.jpg": (1920, 1200),
    "orb_open_active.jpg": (1920, 1200),
}

FOLD_SIM_MAX_BYTES = 280 * 1024
GCODE_SIM_MAX_BYTES = 260 * 1024

REQUIRED_FOLD_MESHES = (
    "base_hemisphere",
    "shell_petal_left",
    "shell_petal_right",
    "yaw_turret",
    "arm_link1",
    "arm_link2",
    "wrist_dock",
    "organ_claw",
    "target_glass",
)


def parse_jpeg_dimensions(raw: bytes) -> tuple[int, int]:
    if len(raw) < 4 or raw[0:2] != b"\xff\xd8":
        raise ValueError("Not a valid JPEG")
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
            h, w = struct.unpack_from(">HH", raw, idx + 3)
            return (w, h)
        idx += seg_len
    raise ValueError("JPEG SOF marker not found")


def inspect_binary_stl(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if len(raw) < 84:
        raise ValueError(f"{path.name}: truncated STL")
    tri_count = struct.unpack_from("<I", raw, 80)[0]
    if len(raw) != 84 + 50 * tri_count or tri_count == 0:
        raise ValueError(f"{path.name}: invalid STL byte size or 0 tris")

    edges: collections.Counter[tuple[tuple[float, float, float], tuple[float, float, float]]] = collections.Counter()
    dup_vertex_faces = 0
    signed_vol6 = 0.0
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")

    for i in range(tri_count):
        vals = struct.unpack_from("<12fH", raw, 84 + 50 * i)
        x0, y0, z0, x1, y1, z1, x2, y2, z2 = vals[3:12]
        for x, y, z in ((x0, y0, z0), (x1, y1, z1), (x2, y2, z2)):
            min_x, max_x = min(min_x, x), max(max_x, x)
            min_y, max_y = min(min_y, y), max(max_y, y)
            min_z, max_z = min(min_z, z), max(max_z, z)
        v0 = (round(x0, 5), round(y0, 5), round(z0, 5))
        v1 = (round(x1, 5), round(y1, 5), round(z1, 5))
        v2 = (round(x2, 5), round(y2, 5), round(z2, 5))
        if v0 == v1 or v1 == v2 or v2 == v0:
            dup_vertex_faces += 1
        edges[(v0, v1)] += 1
        edges[(v1, v2)] += 1
        edges[(v2, v0)] += 1
        signed_vol6 += (
            x0 * (y1 * z2 - y2 * z1)
            - y0 * (x1 * z2 - x2 * z1)
            + z0 * (x1 * y2 - x2 * y1)
        )

    unmatched = sum(1 for (a, b), c in edges.items() if edges.get((b, a), 0) != c)
    return {
        "file": path.name,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "triangles": tri_count,
        "dup_vertex_faces": dup_vertex_faces,
        "unmatched_half_edges": unmatched,
        "watertight_closed_manifold": unmatched == 0 and dup_vertex_faces == 0,
        "volume_cm3": round(signed_vol6 / 6000.0, 2),
        "min_z_mm": round(min_z, 4),
        "bbox_mm": [round(max_x - min_x, 2), round(max_y - min_y, 2), round(max_z - min_z, 2)],
    }


def _check_script_ast(path: Path, req_funcs: tuple[str, ...]) -> tuple[dict[str, Any], list[str]]:
    if not path.is_file():
        return {"exists": False, "passed": False}, [f"Missing {path.name}"]
    tree = ast.parse(path.read_text(encoding="utf-8"))
    top_imports: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            top_imports.extend(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            top_imports.append(node.module.split(".")[0])
    funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    missing = [f for f in req_funcs if f not in funcs]
    non_std = [m for m in top_imports if m not in sys.stdlib_module_names]
    ok = not missing and not non_std
    info = {"exists": True, "missing_functions": missing, "non_stdlib_top_imports": non_std, "passed": ok}
    return info, ([] if ok else [f"{path.name} AST check failed: {info}"])


def verify_sim_datasets(stl_results: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    sim_ast, errs = _check_script_ast(SIM_SCRIPT, ("build_orb_fold_sim_json", "build_orb_gcode_sim_json"))

    # 1. sim/orb_fold_sim_data.json
    fold_p = SIM_DIR / "orb_fold_sim_data.json"
    fold_info: dict[str, Any] = {"exists": fold_p.is_file(), "passed": False}
    if not fold_p.is_file():
        errs.append("Missing sim/orb_fold_sim_data.json")
    else:
        raw = fold_p.read_bytes()
        obj = json.loads(raw.decode("utf-8"))
        ferrs: list[str] = []
        if obj.get("schema") != "rwc.orb_fold_sim.v1":
            ferrs.append(f"unexpected schema {obj.get('schema')!r}")
        if len(raw) > FOLD_SIM_MAX_BYTES:
            ferrs.append(f"size {len(raw)} B > {FOLD_SIM_MAX_BYTES} B")
        meshes = obj.get("meshes", {})
        msum: dict[str, Any] = {}
        for mname in REQUIRED_FOLD_MESHES:
            m = meshes.get(mname)
            if not isinstance(m, dict):
                ferrs.append(f"missing mesh {mname!r}")
                continue
            vs, fs = m.get("v", []), m.get("f", [])
            nv, nf = len(vs), len(fs)
            ok_idx = nv > 0 and nf > 0 and all(len(t) == 3 and 0 <= t[0] < nv and 0 <= t[1] < nv and 0 <= t[2] < nv for t in fs)
            wt = bool(m.get("watertight", False))
            if not wt or not ok_idx:
                ferrs.append(f"mesh {mname}: watertight={wt} ok_idx={ok_idx}")
            msum[mname] = {"vertices": nv, "triangles": nf, "watertight": wt}
        kfs = obj.get("keyframes", [])
        ts = [float(k.get("t", -1.0)) for k in kfs]
        t_ok = len(kfs) >= 8 and abs(ts[0]) < 1e-6 and abs(ts[-1] - 1.0) < 1e-6 and all(ts[i] < ts[i + 1] for i in range(len(ts) - 1))
        max_shell = max((float(k.get("shell_open_deg", 0.0)) for k in kfs), default=0.0)
        if not t_ok:
            ferrs.append("keyframes not monotonic 0.0 -> 1.0")
        if max_shell < 110.0:
            ferrs.append(f"max shell_open_deg {max_shell} < 110")
        c3d = obj.get("proofs", {}).get("containment_3d", {})
        if not c3d.get("passed") or float(c3d.get("max_intersection_mm3", 1.0)) > 1e-4 or float(c3d.get("max_folded_radius_mm", 999.0)) > 92.0:
            ferrs.append(f"embedded containment_3d proof invalid: {c3d}")
        fold_info = {
            "exists": True,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "schema": obj.get("schema"),
            "meshes": msum,
            "keyframes": len(kfs),
            "max_shell_open_deg": max_shell,
            "passed": len(ferrs) == 0,
        }
        errs.extend(f"sim/orb_fold_sim_data.json: {e}" for e in ferrs)

    # 2. sim/orb_gcode_sim_data.json
    gc_p = SIM_DIR / "orb_gcode_sim_data.json"
    gc_info: dict[str, Any] = {"exists": gc_p.is_file(), "passed": False}
    if not gc_p.is_file():
        errs.append("Missing sim/orb_gcode_sim_data.json")
    else:
        raw = gc_p.read_bytes()
        obj = json.loads(raw.decode("utf-8"))
        gerrs: list[str] = []
        if obj.get("schema") != "rwc.gcode_sim.v1":
            gerrs.append(f"unexpected schema {obj.get('schema')!r}")
        if len(raw) > GCODE_SIM_MAX_BYTES:
            gerrs.append(f"size {len(raw)} B > {GCODE_SIM_MAX_BYTES} B")
        parts = obj.get("parts", [])
        if len(parts) != 2:
            gerrs.append(f"expected 2 parts, got {len(parts)}")
        psum: dict[str, Any] = {}
        for p in parts:
            pid = str(p.get("id", ""))
            layers = p.get("layers", [])
            sup = int(p.get("support_blocks", -1))
            stl_name = Path(str(p.get("stl_file", ""))).name
            sha_ok = stl_name in stl_results and stl_results[stl_name]["sha256"] == p.get("stl_sha256")
            zs = [float(ly.get("z_mm", 0.0)) for ly in layers]
            z_mono = len(zs) > 20 and zs[0] > 0.0 and all(zs[i] < zs[i + 1] for i in range(len(zs) - 1))
            n_paths = sum(
                1 for ly in layers for pa in ly.get("paths", [])
                if pa.get("type") in ("perimeter", "infill") and len(pa.get("pts", [])) >= 2
            )
            if sup != 0 or float(p.get("support_mass_g", 1.0)) != 0.0:
                gerrs.append(f"{pid}: non-zero support ({sup})")
            if not z_mono:
                gerrs.append(f"{pid}: layers ({len(layers)}) not > 20 monotonic")
            if n_paths < 40:
                gerrs.append(f"{pid}: too few polylines ({n_paths})")
            if not sha_ok:
                gerrs.append(f"{pid}: stl_sha256 mismatch")
            psum[pid] = {
                "layers": len(layers),
                "layers_total": int(p.get("layer_count_total", 0)),
                "filament_mass_g": float(p.get("filament_mass_g", 0.0)),
                "support_blocks": sup,
                "paths": n_paths,
                "stl_sha_ok": sha_ok,
            }
        gc_info = {
            "exists": True,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "schema": obj.get("schema"),
            "parts": psum,
            "passed": len(gerrs) == 0,
        }
        errs.extend(f"sim/orb_gcode_sim_data.json: {e}" for e in gerrs)

    return {"sim_script": sim_ast, "fold_sim": fold_info, "gcode_sim": gc_info, "passed": len(errs) == 0}, errs


def verify_renders() -> tuple[dict[str, Any], list[str]]:
    ast_info, errs = _check_script_ast(
        RENDER_SCRIPT, ("render_closed_sphere", "render_unfolding_mid", "render_open_active")
    )
    jpegs: dict[str, Any] = {}
    for fname, (ew, eh) in sorted(EXPECTED_RENDERS.items()):
        p = RENDERS_DIR / fname
        if not p.is_file():
            errs.append(f"Missing render: renders/{fname}")
            continue
        raw = p.read_bytes()
        w, h = parse_jpeg_dimensions(raw)
        ok = (w, h) == (ew, eh) and len(raw) >= 40_000
        jpegs[fname] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "resolution": [w, h], "passed": ok}
        if not ok:
            errs.append(f"renders/{fname}: expected {ew}x{eh} (>=40KB), got {w}x{h} ({len(raw)} B)")
    return {"render_script": ast_info, "jpegs": jpegs, "passed": len(errs) == 0}, errs


def verify_bom(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"exists": False, "rows": 0, "passed": False}
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    req_cols = {"item_id", "part_name", "category", "qty", "total_mass_g", "est_total_usd", "status"}
    cols_ok = len(rows) >= 10 and req_cols.issubset(rows[0].keys())
    tot_usd = round(sum(float(r["est_total_usd"]) for r in rows), 2) if cols_ok else 0.0
    tot_g = round(sum(float(r["total_mass_g"]) for r in rows), 1) if cols_ok else 0.0
    return {"exists": True, "rows": len(rows), "total_mass_g": tot_g, "est_total_usd": tot_usd, "passed": cols_ok}


def verify_readme_links(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"exists": False, "links_checked": 0, "broken": ["README.md missing"], "passed": False}
    text = path.read_text(encoding="utf-8")
    checked = 0
    broken: list[str] = []
    for raw_t in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
        t = raw_t.strip().split("#", 1)[0]
        if not t or t.startswith(("http://", "https://", "mailto:")):
            continue
        checked += 1
        if not (path.parent / t).resolve().exists():
            broken.append(raw_t)
    return {"exists": True, "links_checked": checked, "broken": broken, "passed": checked > 0 and not broken}


def run_verification(regen: bool = False) -> dict[str, Any]:
    errors: list[str] = []

    # 1. Verify all 4 desktop-printable STLs
    stl_res: dict[str, Any] = {}
    for fname, (v_lo, v_hi, max_xy, max_z) in sorted(EXPECTED_STLS.items()):
        p = STL_DIR / fname
        if not p.is_file():
            errors.append(f"Missing STL: {fname}")
            continue
        info = inspect_binary_stl(p)
        stl_res[fname] = info
        if not info["watertight_closed_manifold"]:
            errors.append(f"{fname}: not closed manifold (unm={info['unmatched_half_edges']}, dup={info['dup_vertex_faces']})")
        if abs(info["min_z_mm"]) > 1e-3:
            errors.append(f"{fname}: min_z={info['min_z_mm']} != 0.0")
        if not (v_lo <= info["volume_cm3"] <= v_hi):
            errors.append(f"{fname}: volume {info['volume_cm3']} outside [{v_lo}, {v_hi}]")
        bx, by, bz = info["bbox_mm"]
        if bx > max_xy or by > max_xy or bz > max_z or bx > 220.0 or by > 220.0 or bz > 200.0:
            errors.append(f"{fname}: bbox {info['bbox_mm']} exceeds printer bed limits")

    # 2. Pure-stdlib physics (torque <= 30% stall, SF_tip >= 2.2)
    mech = compute_torque_and_tipping(payload_g=150.0)
    if not mech["passed"]:
        errors.append(f"Mechanics check failed: {mech}")

    # 3. Sim datasets & renders
    sim_res, sim_errs = verify_sim_datasets(stl_res)
    errors.extend(sim_errs)
    ren_res, ren_errs = verify_renders()
    errors.extend(ren_errs)

    # 4. BOM & README links
    bom_res = verify_bom(BOM_PATH)
    if not bom_res["passed"]:
        errors.append(f"BOM check failed: {bom_res}")
    rdm_res = verify_readme_links(README_PATH)
    if not rdm_res["passed"]:
        errors.append(f"README broken links: {rdm_res['broken']}")

    # 5. Optional --regen: deterministic STL regen + 16-pair 3D boolean containment + sim JSON check
    regen_res: dict[str, Any] | None = None
    if regen:
        p_cad = subprocess.run([sys.executable, "-B", str(CAD_DIR / "orb_s1.py"), "--check"], capture_output=True, text=True, check=False)
        p_kin = subprocess.run([sys.executable, "-B", str(CAD_DIR / "orb_kinematics.py"), "--check-3d"], capture_output=True, text=True, check=False)
        p_sim = subprocess.run([sys.executable, "-B", str(SIM_SCRIPT), "--check"], capture_output=True, text=True, check=False)
        ok = p_cad.returncode == 0 and p_kin.returncode == 0 and p_sim.returncode == 0
        regen_res = {
            "cad_rc": p_cad.returncode,
            "kin_3d_rc": p_kin.returncode,
            "sim_rc": p_sim.returncode,
            "kin_output": [ln.strip() for ln in p_kin.stdout.splitlines() if ln.strip()],
            "passed": ok,
        }
        if not ok:
            errors.append(f"--regen failed: cad={p_cad.returncode} kin3d={p_kin.returncode} sim={p_sim.returncode}")

    return {
        "schema": "rwc.orb_s1_verify.v1",
        "status": "design_stage_unprinted_verified_in_cad_and_slicer",
        "stls": stl_res,
        "mechanics": mech,
        "sim_data": sim_res,
        "renders": ren_res,
        "bom": bom_res,
        "readme_links": rdm_res,
        "regen_check": regen_res,
        "errors": errors,
        "passed": len(errors) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit deterministic JSON report")
    parser.add_argument("--regen", action="store_true", help="Verify deterministic STL, 3D containment & sim JSON regen")
    args = parser.parse_args(argv)

    rep = run_verification(regen=args.regen)
    if args.json:
        print(json.dumps(rep, indent=2, sort_keys=True))
    else:
        print("RealWorldClaw RWC-ORB S1 Verifier (design stage — unprinted)")
        for fn, info in rep["stls"].items():
            print(
                f"  STL {fn:24s} | {info['bytes']:6d} B | {info['triangles']:4d} tris | "
                f"V={info['volume_cm3']:6.2f} cm3 | bbox={info['bbox_mm']} | wt={info['watertight_closed_manifold']} | min_z={info['min_z_mm']:.4f}"
            )
        m = rep["mechanics"]
        print(
            f"  Mechanics: reach={m['active_reach_from_shoulder_mm']} mm (max {m['worst_case_horizontal_reach_mm']} mm) | "
            f"T_sh={m['shoulder_torque_worst_nm']} N*m ({m['shoulder_stall_utilization_pct']}% <= 30%) | "
            f"SF_tip={m['tipping_sf']} (>= 2.2) | passed={m['passed']}"
        )
        sd = rep["sim_data"]
        print(
            f"  Sim Data: fold={sd['fold_sim'].get('bytes', 0)} B (ok={sd['fold_sim'].get('passed')}) | "
            f"gcode={sd['gcode_sim'].get('bytes', 0)} B (ok={sd['gcode_sim'].get('passed')})"
        )
        rn = rep["renders"]
        print(f"  Studio Renders: {len(rn.get('jpegs', {}))}/{len(EXPECTED_RENDERS)} JPEGs | passed={rn.get('passed')}")
        print(
            f"  BOM: rows={rep['bom']['rows']} mass={rep['bom'].get('total_mass_g', 0)} g "
            f"est=${rep['bom'].get('est_total_usd', 0)} | README links: checked={rep['readme_links']['links_checked']} broken={len(rep['readme_links']['broken'])}"
        )
        if rep["regen_check"] is not None:
            print(f"  Regen + 16-pair 3D containment + sim check: passed={rep['regen_check']['passed']}")
        if rep["errors"]:
            print("FAIL:")
            for e in rep["errors"]:
                print(f"  - {e}")
        else:
            print("PASS: all RWC-ORB S1 checks green.")
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
