#!/usr/bin/env python3
"""Verify RWC-TM-01 2-Piece 3D-Printable Enclosure CAD (`hardware/taste-module/`).

Pure Python standard-library verifier (CI-ready without manifold3d/trimesh installed).
When `--regen` is passed (with an interpreter that has manifold3d + trimesh), also runs
`cad/taste_enclosure.py --check` to verify bit-for-bit deterministic STL regeneration
and exact 0.000 mm^3 3D boolean interference across all 9 assembled hardware pairs.

Checks performed:
  1. Binary STL structural integrity for both `stl/taste_base.stl` and `stl/taste_lid.stl`:
     80-byte header, exact 84 + 50*N byte size, 0 duplicate-vertex faces, exact closed
     float32 half-edge watertightness, positive signed volume, min_z == 0.0 mm, and
     bounding box <= 220 x 220 x 220 mm matching expected CAD dimensions.
  2. RWC v2.0-draft.3 8-contact magnetic interface parity (`R-X10`/`R-X15`/`R-X17`/`R-X20`)
     against `docs/specs/rwc-module-standard-v2-draft.zh.md` and
     `hardware/modules/_template/README.md`.
  3. Analytical clearance, wall thickness, zero-support overhang (< 45 deg), splash-blocking
     louver non-line-of-sight overlap, PCB headroom, M8 locknut clearance, and catch sump invariants.
  4. All relative Markdown links in `CAD_README.md` and `README.md` resolve to existing files.
"""

from __future__ import annotations

import argparse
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
REPO_ROOT = HERE.parent.parent
CAD_SCRIPT = HERE / "cad" / "taste_enclosure.py"
STL_DIR = HERE / "stl"
CAD_README = HERE / "CAD_README.md"
MOD_README = HERE / "README.md"
V2_SPEC = REPO_ROOT / "docs" / "specs" / "rwc-module-standard-v2-draft.zh.md"
TEMPLATE_README = REPO_ROOT / "hardware" / "modules" / "_template" / "README.md"

BED_LIMIT_MM = 220.0
EXPECTED_STLS: dict[str, dict[str, Any]] = {
    "taste_base.stl": {
        "dims": (68.00, 42.00, 20.00),
        "vol_cm3": 19.29,
    },
    "taste_lid.stl": {
        "dims": (68.00, 42.00, 8.50),
        "vol_cm3": 11.89,
    },
}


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


def check_v2_spec_parity(cad_mod: Any, errs: list[str]) -> None:
    """Cross-check B-side magnetic coordinates & R-X20 rules against repo specs."""
    spec_tokens = [
        ("R-X10", "(10.0, 3.8)", "(10.0, 16.2)"),
        ("R-X15", "(17.0, 10.0)", "(3.0, 10.0)"),
        ("R-X17", "(16.5, 3.5)", "(3.5, 16.5)"),
        ("R-X20", "0.1 mm"),
    ]
    for path in (V2_SPEC, TEMPLATE_README):
        if not path.exists():
            errs.append(f"Missing reference spec: {path}")
            continue
        txt = path.read_text(encoding="utf-8")
        for group in spec_tokens:
            for tok in group:
                if tok not in txt:
                    errs.append(f"{path.name} missing expected v2 token {tok!r}")

    bspec = cad_mod.B_SIDE_SPEC
    if float(bspec["housing_recess"]) < float(bspec["housing_recess_min"]):
        errs.append(
            f"R-X20 violation: housing_recess={bspec['housing_recess']} < {bspec['housing_recess_min']} mm"
        )
    if float(bspec["zone_size"]) != 20.0:
        errs.append(f"Expected 1U 20.0 mm zone_size, got {bspec['zone_size']}")
    if tuple(bspec["magnets_b"]) != (("S", 10.0, 3.8), ("N", 10.0, 16.2)):
        errs.append(f"R-X10/R-X11 magnet parity mismatch: {bspec['magnets_b']}")
    if tuple(bspec["dowel_small_b"]) != (17.0, 10.0) or tuple(bspec["dowel_slot_b"]) != (3.0, 10.0):
        errs.append("R-X15 alignment hole parity mismatch")
    if tuple(bspec["m3_lock_b"]) != ((16.5, 3.5), (3.5, 16.5)):
        errs.append("R-X17 M3 lock hole parity mismatch")


def check_markdown_links(md_path: Path, errs: list[str]) -> int:
    if not md_path.exists():
        errs.append(f"Missing Markdown doc: {md_path}")
        return 0
    txt = md_path.read_text(encoding="utf-8")
    links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", txt)
    checked = 0
    for target in links:
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        clean = target.split("#", 1)[0]
        if not clean:
            continue
        checked += 1
        resolved = (md_path.parent / clean).resolve()
        if not resolved.exists():
            errs.append(f"Broken relative link in {md_path.name}: {target!r}")
    return checked


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--regen",
        action="store_true",
        help="Run cad/taste_enclosure.py --check to verify bit-for-bit STL regen & 0.000 mm^3 3D interference",
    )
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="Python interpreter with manifold3d+trimesh for --regen",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit deterministic JSON report",
    )
    args = parser.parse_args(argv)

    errs: list[str] = []
    for req in (CAD_SCRIPT, CAD_README, MOD_README, *(STL_DIR / k for k in EXPECTED_STLS)):
        if not req.exists():
            errs.append(f"Missing required file: {req}")
    if errs:
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1

    sys.path.insert(0, str(CAD_SCRIPT.parent))
    import taste_enclosure as cad_mod  # type: ignore[import-not-found]

    # 1. Binary STL stdlib verification
    stl_reports: dict[str, dict[str, Any]] = {}
    for fname, exp in EXPECTED_STLS.items():
        info = inspect_binary_stl_stdlib(STL_DIR / fname)
        stl_reports[fname] = info
        if not info["watertight"]:
            errs.append(
                f"{fname} not watertight: dup={info['dup_vert_tris']}, "
                f"non_manifold={info['non_manifold_edges']}, orient={info['orientation_mismatches']}"
            )
        vol = float(info["volume_cm3"])
        if vol <= 0.0 or abs(vol - float(exp["vol_cm3"])) > 0.25:
            errs.append(f"{fname} volume {vol:.2f} cm3 != expected {exp['vol_cm3']:.2f} cm3")
        if abs(float(info["bounds_min"][2])) > 1e-3:
            errs.append(f"{fname} min_z={info['bounds_min'][2]:.4f} mm != 0.0 mm")
        for ax, got, target in zip(("X", "Y", "Z"), info["dims"], exp["dims"]):
            if got > BED_LIMIT_MM:
                errs.append(f"{fname} {ax}={got:.2f} mm exceeds {BED_LIMIT_MM} mm bed")
            if abs(got - target) > 0.10:
                errs.append(f"{fname} {ax}={got:.2f} mm != expected {target:.2f} mm")

    # 2. v2.0-draft.3 magnetic interface parity
    check_v2_spec_parity(cad_mod, errs)

    # 3. Engineering clearance, wall thickness, overhang & splash-blocking invariants
    eng = cad_mod.compute_engineering_checks()
    thresholds = [
        ("recess_mm", ">=", 0.10),
        ("dowel_depth_mm", ">=", 3.00),
        ("min_bside_wall_mm", ">=", 1.20),
        ("louver_splash_overlap_mm", ">", 0.00),
        ("louver_tilt_deg", "<", 45.0),
        ("csk_angle_deg", "<", 45.0),
        ("elephant_angle_deg", "<", 45.0),
        ("probe_headroom_mm", ">=", 3.00),
        ("under_probe_mag_clr_mm", ">=", 1.50),
        ("m8_min_clr_mm", ">=", 1.00),
        ("sump_vol_ml", ">=", 4.00),
    ]
    for key, op, limit in thresholds:
        val = float(eng[key])
        ok = (val >= limit) if op == ">=" else (val > limit) if op == ">" else (val < limit)
        if not ok:
            errs.append(f"Invariant failed: {key}={val:.3f} must be {op} {limit}")

    # 4. Relative Markdown link integrity
    cad_links = check_markdown_links(CAD_README, errs)
    mod_links = check_markdown_links(MOD_README, errs)

    # 5. Optional deterministic regeneration & 3D boolean interference check
    regen_status = "skipped (pass --regen)"
    if args.regen:
        proc = subprocess.run(
            [args.python, "-B", str(CAD_SCRIPT), "--check"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            errs.append(f"Regen/interference check failed: {proc.stderr.strip() or proc.stdout.strip()}")
            regen_status = "FAIL"
        else:
            regen_status = "PASS (bit-identical + 0.000 mm^3 3D interference)"

    report = {
        "module": "RWC-TM-01",
        "status": "PASS" if not errs else "FAIL",
        "stls": stl_reports,
        "engineering": {k: round(float(v), 4) for k, v in eng.items()},
        "links_checked": {"CAD_README.md": cad_links, "README.md": mod_links},
        "regen": regen_status,
        "errors": errs,
    }

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for fname, info in stl_reports.items():
            d = info["dims"]
            print(
                f"STL: {fname} | {info['bytes']} B | sha256={info['sha256'][:12]} | "
                f"{info['triangles']} tris | bbox={d[0]:.2f}x{d[1]:.2f}x{d[2]:.2f} mm | "
                f"V={info['volume_cm3']:.2f} cm3 | watertight={info['watertight']}"
            )
        print(
            f"Mechanics: R-X20 recess={eng['recess_mm']:.2f} mm (>=0.10) | "
            f"R-X15 depth={eng['dowel_depth_mm']:.2f} mm (>=3.00) | "
            f"min_bside_wall={eng['min_bside_wall_mm']:.2f} mm (>=1.20) | "
            f"louver_overlap=+{eng['louver_splash_overlap_mm']:.2f} mm ({eng['louver_tilt_deg']:.1f} deg) | "
            f"csk={eng['csk_angle_deg']:.1f} deg | sump={eng['sump_vol_ml']:.2f} mL"
        )
        print(
            f"Parity: v2.0-draft.3 (R-X10/15/17/20) | "
            f"links: CAD_README={cad_links}, README={mod_links} | regen={regen_status}"
        )
        if errs:
            for e in errs:
                print(f"FAIL: {e}", file=sys.stderr)
        else:
            print("ALL CHECKS PASSED (RWC-TM-01 taste-module enclosure CAD).")

    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
