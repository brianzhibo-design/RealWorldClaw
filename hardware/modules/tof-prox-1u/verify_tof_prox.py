#!/usr/bin/env python3
"""Verify RWC-MOD-TOF-1U reference 1U ToF proximity module (`hardware/modules/tof-prox-1u/`).

Pure Python standard-library CI verifier (no manifold3d/trimesh required unless `--regen` is passed).
Checks performed:
  1. Official template validator (`hardware/modules/_template/verify_module.py hardware/modules/tof-prox-1u`):
     must pass with `ok=True`, `template_only=False`, `0` errors, and valid 96-byte EEPROM record.
  2. Live cross-check of the packed 96-byte binary EEPROM record through
     `software/humanoid-a/rwc_h1a/ident.py::parse_record()` (layout=0x20, class='sense',
     model='RWC-MOD-TOF-1U', flags bit 4 IRQ set, I2C address 0x29, 40/60 mA, and digest parity).
  3. Binary STL structural integrity for `stl/tof_prox_1u_shell.stl`: 80-byte header, exact size,
     0 duplicate-vertex faces, closed float32 half-edge watertightness, signed volume (~2.48 cm^3),
     min_z == 0.0 mm, bbox == 20.00 x 20.00 x 13.40 mm, mechanical parity with `module.json`,
     and optical FoV clearance (>= 25.0 deg half-cone margin above VL53L4CD 18 deg full FoV).
  4. `bom.csv` schema & subtotal arithmetic check + all relative Markdown links in `README.md`.
  5. Optional `--regen` runs `cad/tof_prox_1u.py --check` to verify bit-for-bit deterministic STL
     regeneration and exact 0.000 mm^3 3D boolean interference across all 6 pairs (incl. 25 deg FoV cone).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import struct
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent.parent
TEMPLATE_VERIFY = REPO_ROOT / "hardware" / "modules" / "_template" / "verify_module.py"
IDENT_PY_DIR = REPO_ROOT / "software" / "humanoid-a" / "rwc_h1a"
MANIFEST_PATH = HERE / "module.json"
BOM_PATH = HERE / "bom.csv"
README_PATH = HERE / "README.md"
CAD_SCRIPT = HERE / "cad" / "tof_prox_1u.py"
STL_PATH = HERE / "stl" / "tof_prox_1u_shell.stl"

EXPECTED_STL_DIMS = (20.00, 20.00, 13.40)
EXPECTED_STL_VOL_CM3 = 2.48
BED_LIMIT_MM = 220.0


def inspect_binary_stl_stdlib(path: Path) -> dict[str, Any]:
    """Parse binary STL in pure stdlib and verify watertightness + signed volume."""
    data = path.read_bytes()
    if len(data) < 84:
        raise ValueError(f"STL too small: {len(data)} bytes")
    tri_count = struct.unpack_from("<I", data, 80)[0]
    expected_bytes = 84 + 50 * tri_count
    if len(data) != expected_bytes:
        raise ValueError(f"STL size {len(data)} != 84 + 50*{tri_count} ({expected_bytes})")
    if tri_count == 0:
        raise ValueError("STL has 0 triangles")

    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    vol6 = 0.0
    edge_counts: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = defaultdict(int)
    directed_edges: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = defaultdict(int)
    dup_vert_tris = 0

    offset = 84
    for _ in range(tri_count):
        vals = struct.unpack_from("<12fH", data, offset)
        offset += 50
        v0 = (vals[3], vals[4], vals[5])
        v1 = (vals[6], vals[7], vals[8])
        v2 = (vals[9], vals[10], vals[11])
        if v0 == v1 or v1 == v2 or v2 == v0:
            dup_vert_tris += 1
            continue
        for x, y, z in (v0, v1, v2):
            min_x = min(min_x, x)
            max_x = max(max_x, x)
            min_y = min(min_y, y)
            max_y = max(max_y, y)
            min_z = min(min_z, z)
            max_z = max(max_z, z)
        cx = v1[1] * v2[2] - v1[2] * v2[1]
        cy = v1[2] * v2[0] - v1[0] * v2[2]
        cz = v1[0] * v2[1] - v1[1] * v2[0]
        vol6 += v0[0] * cx + v0[1] * cy + v0[2] * cz
        for a, b in ((v0, v1), (v1, v2), (v2, v0)):
            directed_edges[(a, b)] += 1
            und = (a, b) if a < b else (b, a)
            edge_counts[und] += 1

    non_manifold_edges = sum(1 for c in edge_counts.values() if c != 2)
    orientation_mismatches = sum(
        1 for (a, b), c in directed_edges.items() if c != 1 or directed_edges.get((b, a), 0) != 1
    )
    return {
        "file": path.name,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "triangles": tri_count,
        "dup_vert_tris": dup_vert_tris,
        "bounds_min": [round(min_x, 4), round(min_y, 4), round(min_z, 4)],
        "bounds_max": [round(max_x, 4), round(max_y, 4), round(max_z, 4)],
        "dims": [round(max_x - min_x, 4), round(max_y - min_y, 4), round(max_z - min_z, 4)],
        "volume_cm3": round((vol6 / 6.0) / 1000.0, 4),
        "watertight": dup_vert_tris == 0 and non_manifold_edges == 0 and orientation_mismatches == 0,
        "non_manifold_edges": non_manifold_edges,
        "orientation_mismatches": orientation_mismatches,
    }


def check_bom_csv(path: Path, errs: list[str]) -> dict[str, Any]:
    rows = 0
    total_rmb = 0.0
    required_cols = {"item_id", "category", "part_name", "qty", "unit_price_rmb", "subtotal_rmb", "status"}
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not required_cols.issubset(set(reader.fieldnames)):
            errs.append(f"bom.csv missing required columns: {sorted(required_cols)}")
            return {"rows": 0, "total_rmb": 0.0}
        seen_ids: set[str] = set()
        for r in reader:
            rows += 1
            iid = (r.get("item_id") or "").strip()
            if not iid or iid in seen_ids:
                errs.append(f"bom.csv duplicate or empty item_id: {iid!r}")
            seen_ids.add(iid)
            qty = float(r["qty"])
            unit = float(r["unit_price_rmb"])
            sub = float(r["subtotal_rmb"])
            if qty <= 0 or unit < 0 or abs(qty * unit - sub) > 0.05:
                errs.append(f"bom.csv arithmetic mismatch on {iid}: {qty}*{unit} != {sub}")
            total_rmb += sub
    if rows < 8:
        errs.append(f"bom.csv unexpectedly short ({rows} rows)")
    return {"rows": rows, "total_rmb": round(total_rmb, 2)}


def check_readme_links(path: Path, errs: list[str]) -> int:
    txt = path.read_text(encoding="utf-8")
    links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", txt)
    checked = 0
    for target in links:
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        clean = target.split("#", 1)[0]
        if not clean:
            continue
        checked += 1
        if not (path.parent / clean).resolve().exists():
            errs.append(f"Broken relative link in {path.name}: {target!r}")
    return checked


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--regen",
        action="store_true",
        help="Run cad/tof_prox_1u.py --check to verify deterministic STL & 0.000 mm^3 6-pair interference",
    )
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="Python interpreter with manifold3d+trimesh for --regen",
    )
    parser.add_argument("--json", action="store_true", help="Emit deterministic JSON report")
    args = parser.parse_args(argv)

    errs: list[str] = []
    for req in (TEMPLATE_VERIFY, MANIFEST_PATH, BOM_PATH, README_PATH, CAD_SCRIPT, STL_PATH):
        if not req.exists():
            errs.append(f"Missing required file: {req}")
    if errs:
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1

    # 1. Official hardware/modules/_template/verify_module.py
    vm_proc = subprocess.run(
        [sys.executable, "-B", str(TEMPLATE_VERIFY), str(HERE), "--json"],
        capture_output=True,
        text=True,
    )
    vm_res: dict[str, Any] = {}
    if vm_proc.returncode != 0:
        errs.append(f"verify_module.py failed (rc={vm_proc.returncode}): {vm_proc.stderr.strip() or vm_proc.stdout.strip()}")
    else:
        vm_res = json.loads(vm_proc.stdout)
        if not vm_res.get("ok") or vm_res.get("template_only") is not False:
            errs.append(f"verify_module.py invalid state: ok={vm_res.get('ok')}, template_only={vm_res.get('template_only')}")

    # 2. Live cross-check of 96-byte binary EEPROM record through ident.py::parse_record()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    ident_parsed: dict[str, Any] = {}
    rec_hex = vm_res.get("eeprom_record_hex", "")
    if rec_hex:
        sys.path.insert(0, str(IDENT_PY_DIR))
        import ident as ident_mod  # type: ignore[import-not-found]

        rec_bytes = bytes.fromhex(rec_hex)
        try:
            ident_parsed = ident_mod.parse_record(rec_bytes)
        except Exception as exc:
            errs.append(f"ident.py::parse_record failed: {exc}")
        else:
            if ident_parsed.get("layout") != ident_mod.LAYOUT_V2:
                errs.append(f"ident.py layout 0x{ident_parsed.get('layout', 0):02X} != 0x20")
            if ident_parsed.get("model") != manifest["identity"]["model"]:
                errs.append(f"ident.py model mismatch: {ident_parsed.get('model')}")
            if ident_parsed.get("class") != manifest["identity"]["class"]:
                errs.append(f"ident.py class mismatch: {ident_parsed.get('class')}")
            if (int(ident_parsed.get("flags", 0)) & 0x10) == 0:
                errs.append("ident.py flags bit 4 (0x10 IRQ) expected set for aux1.mode='IRQ'")
            if ident_parsed.get("i2c_addr") != manifest["interface"]["i2c_address"]:
                errs.append(f"ident.py i2c_addr mismatch: {ident_parsed.get('i2c_addr')}")
            if ident_parsed.get("v5_max_ma") != manifest["power"]["vbus_max_ma"]:
                errs.append(f"ident.py vbus_max_ma mismatch: {ident_parsed.get('v5_max_ma')}")
            if ident_parsed.get("v5_peak_ma") != manifest["power"]["vbus_peak_ma"]:
                errs.append(f"ident.py vbus_peak_ma mismatch: {ident_parsed.get('v5_peak_ma')}")
            if ident_parsed.get("manifest_digest") != vm_res.get("manifest_digest_hex"):
                errs.append("ident.py manifest_digest != verify_module.py digest")
    else:
        errs.append("verify_module.py did not return eeprom_record_hex")

    # 3. Binary STL stdlib verification & mechanical + optical FoV parity
    stl_info = inspect_binary_stl_stdlib(STL_PATH)
    if not stl_info["watertight"]:
        errs.append(
            f"STL not watertight: dup={stl_info['dup_vert_tris']}, "
            f"non_manifold={stl_info['non_manifold_edges']}, orient={stl_info['orientation_mismatches']}"
        )
    if abs(float(stl_info["volume_cm3"]) - EXPECTED_STL_VOL_CM3) > 0.20:
        errs.append(f"STL volume {stl_info['volume_cm3']} != expected {EXPECTED_STL_VOL_CM3}")
    if abs(float(stl_info["bounds_min"][2])) > 1e-3:
        errs.append(f"STL min_z={stl_info['bounds_min'][2]} != 0.0")
    for ax, got, exp in zip(("X", "Y", "Z"), stl_info["dims"], EXPECTED_STL_DIMS):
        if got > BED_LIMIT_MM:
            errs.append(f"STL {ax}={got} exceeds {BED_LIMIT_MM} mm bed")
        if abs(got - exp) > 0.10:
            errs.append(f"STL {ax}={got} != expected {exp}")

    sys.path.insert(0, str(CAD_SCRIPT.parent))
    import tof_prox_1u as cad_mod  # type: ignore[import-not-found]

    eng = cad_mod.compute_engineering_checks()
    mech = manifest["mechanical"]
    if abs(float(mech["housing_recess_mm"]) - float(eng["recess_mm"])) > 1e-3:
        errs.append(f"module.json housing_recess_mm={mech['housing_recess_mm']} != CAD {eng['recess_mm']}")
    if mech["dimensions_mm"] != [20.0, 20.0, 15.0]:
        errs.append(f"module.json dimensions_mm={mech['dimensions_mm']} != [20.0, 20.0, 15.0]")
    if float(mech["fdm_supports_g"]) != 0.0:
        errs.append(f"module.json fdm_supports_g={mech['fdm_supports_g']} != 0.0")
    for key, op, lim in (
        ("recess_mm", ">=", 0.10),
        ("dowel_depth_mm", ">=", 3.00),
        ("slot_relief_depth_mm", ">=", 3.00),
        ("mag_axial_clr_mm", ">=", 0.20),
        ("opt_air_gap_mm", ">=", 0.40),
        ("min_clear_half_cone_deg", ">=", 25.0),
        ("win_flare_deg", "<", 45.0),
        ("max_overhang_deg", "<", 45.0),
        ("plus_x_web_mm", ">=", 1.50),
        ("sensor_lat_clr_mm", ">=", 1.00),
        ("m3_edge_to_wall_mm", ">=", 0.40),
    ):
        val = float(eng[key])
        if not ((val >= lim) if op == ">=" else (val < lim)):
            errs.append(f"CAD/optical invariant failed: {key}={val:.3f} must be {op} {lim}")

    # 4. BOM CSV + README relative links
    bom_info = check_bom_csv(BOM_PATH, errs)
    n_links = check_readme_links(README_PATH, errs)

    # 5. Optional deterministic regen & 6-pair 3D boolean interference check (incl. 25 deg FoV cone)
    regen_status = "skipped (pass --regen)"
    if args.regen:
        proc = subprocess.run(
            [args.python, "-B", str(CAD_SCRIPT), "--check"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            errs.append(f"CAD regen/interference failed: {proc.stderr.strip() or proc.stdout.strip()}")
            regen_status = "FAIL"
        else:
            regen_status = "PASS (bit-identical + 0.000 mm^3 6-pair 3D & FoV interference)"

    report = {
        "model": manifest["identity"]["model"],
        "status": "PASS" if not errs else "FAIL",
        "verify_module_ok": bool(vm_res.get("ok")),
        "manifest_digest_hex": vm_res.get("manifest_digest_hex", ""),
        "ident_py_parsed": {
            "layout": ident_parsed.get("layout"),
            "class": ident_parsed.get("class"),
            "flags": ident_parsed.get("flags"),
            "model": ident_parsed.get("model"),
            "i2c_addr": ident_parsed.get("i2c_addr"),
            "v5_max_ma": ident_parsed.get("v5_max_ma"),
            "v5_peak_ma": ident_parsed.get("v5_peak_ma"),
            "manifest_digest": ident_parsed.get("manifest_digest"),
        },
        "stl": stl_info,
        "engineering": {k: round(float(v), 4) for k, v in eng.items()},
        "bom": bom_info,
        "readme_links": n_links,
        "regen": regen_status,
        "errors": errs,
    }

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        d = stl_info["dims"]
        print(
            f"Manifest: {report['model']} | verify_module=PASS | "
            f"digest={report['manifest_digest_hex']} | ident.py=PASS (0x{ident_parsed.get('layout', 0):02X}, "
            f"flags=0x{int(ident_parsed.get('flags', 0)):02X}, i2c=0x{ident_parsed.get('i2c_addr', 0):02X}, "
            f"{ident_parsed.get('v5_max_ma')}/{ident_parsed.get('v5_peak_ma')} mA)"
        )
        print(
            f"STL: {stl_info['file']} | {stl_info['bytes']} B | sha256={stl_info['sha256'][:12]} | "
            f"{stl_info['triangles']} tris | bbox={d[0]:.2f}x{d[1]:.2f}x{d[2]:.2f} mm | "
            f"V={stl_info['volume_cm3']:.2f} cm3 | watertight={stl_info['watertight']}"
        )
        print(
            f"Optics/Mech: FoV clear half-cone={eng['min_clear_half_cone_deg']:.1f} deg (>=25.0) | "
            f"win_flare={eng['win_flare_deg']:.1f} deg | R-X20 recess={eng['recess_mm']:.2f} mm | "
            f"R-X15 depth={eng['dowel_depth_mm']:.2f} mm | max_overhang={eng['max_overhang_deg']:.1f} deg | "
            f"BOM={bom_info['rows']} rows (¥{bom_info['total_rmb']:.1f}) | links={n_links} | regen={regen_status}"
        )
        if errs:
            for e in errs:
                print(f"FAIL: {e}", file=sys.stderr)
        else:
            print("ALL CHECKS PASSED (RWC-MOD-TOF-1U reference module).")

    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
