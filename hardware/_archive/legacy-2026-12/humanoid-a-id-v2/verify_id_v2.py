#!/usr/bin/env python3
"""Pure-stdlib deterministic CI verifier for RWC-H1A ID-v2 industrial exterior study.

Zero external dependencies (no Blender, no Pillow, no NumPy required in CI).
Verifies:
  1. All 5 required studio render JPEGs exist, match minimum/exact resolutions via
     pure-stdlib JPEG SOF parsing, pass SOI/EOI integrity, and pass non-blank
     Shannon entropy + scan-density contrast gates.
  2. `build_h1a_id_v2.py` compiles cleanly via `ast.parse`, contains required
     parametric geometry builders, Style A CMF palette anchors, AgX/OIDN/METAL
     Cycles setup, and exact `ID v2 Concept CAD Render · Unbuilt` footer string.
  3. `README.md` exists, references all 5 renders, has 0 broken relative links,
     and carries explicit `ID v2 Concept CAD Render · Unbuilt` + `STATUS-001`
     non-physical honesty disclaimers.

Usage:
  python3 -B hardware/humanoid-a/id-v2/verify_id_v2.py
  python3 -B hardware/humanoid-a/id-v2/verify_id_v2.py --json
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import re
import struct
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

SCHEMA_ID = "rwc.h1a_id_v2_verify.v1"
REQUIRED_DISCLAIMER = "ID v2 Concept CAD Render · Unbuilt"

EXPECTED_RENDERS: tuple[tuple[str, int, int], ...] = (
    ("idv2_00_hero.jpg", 1920, 1280),
    ("idv2_01_front34.jpg", 1600, 1200),
    ("idv2_02_rear34.jpg", 1600, 1200),
    ("idv2_03_head_torso_macro.jpg", 1920, 1200),
    ("idv2_04_wrist_base_detail.jpg", 1920, 1200),
)

MIN_JPEG_BYTES = 40_000
MIN_BYTES_PER_MP = 22_000.0
MIN_SCAN_ENTROPY_BITS = 7.20

REQUIRED_FUNCTIONS: tuple[str, ...] = (
    "build_materials",
    "build_amr_base",
    "build_twin_rail_spine",
    "build_torso",
    "build_head_gimbal",
    "build_arm",
    "build_studio",
    "configure_cycles",
    "render_footer_overlay",
    "render_shots",
)

MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def parse_jpeg_metrics(path: Path) -> dict[str, Any]:
    """Parse JPEG dimensions, SOI/EOI markers, and SOS scan entropy using stdlib only."""
    raw = path.read_bytes()
    size_bytes = len(raw)
    sha256 = hashlib.sha256(raw).hexdigest()

    if size_bytes < 4 or raw[0:2] != b"\xff\xd8":
        return {
            "ok": False,
            "error": "invalid JPEG SOI header",
            "size_bytes": size_bytes,
            "sha256": sha256,
        }

    has_eoi = b"\xff\xd9" in raw[-64:]
    width = 0
    height = 0
    sos_offset = -1
    idx = 2

    while idx + 4 <= size_bytes:
        if raw[idx] != 0xFF:
            break
        while idx < size_bytes and raw[idx] == 0xFF:
            idx += 1
        if idx >= size_bytes:
            break
        marker = raw[idx]
        idx += 1

        if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
            continue
        if idx + 2 > size_bytes:
            break
        seg_len = struct.unpack(">H", raw[idx : idx + 2])[0]
        if seg_len < 2 or idx + seg_len > size_bytes:
            break

        # SOF0, SOF1, SOF2 (baseline, extended sequential, progressive)
        if marker in (0xC0, 0xC1, 0xC2) and seg_len >= 7:
            _precision, height, width = struct.unpack(">BHH", raw[idx + 2 : idx + 7])

        if marker == 0xDA:  # Start of Scan (SOS)
            sos_offset = idx + seg_len
            break

        idx += seg_len

    if width <= 0 or height <= 0:
        return {
            "ok": False,
            "error": "unable to parse JPEG SOF dimensions",
            "size_bytes": size_bytes,
            "sha256": sha256,
        }

    scan_payload = raw[sos_offset:-2] if (sos_offset > 0 and size_bytes > sos_offset + 2) else raw
    scan_len = len(scan_payload)
    if scan_len > 0:
        counts = Counter(scan_payload)
        entropy = -sum((c / scan_len) * math.log2(c / scan_len) for c in counts.values())
    else:
        entropy = 0.0

    megapixels = (width * height) / 1_000_000.0
    bytes_per_mp = size_bytes / megapixels if megapixels > 0 else 0.0

    return {
        "ok": True,
        "width": width,
        "height": height,
        "has_eoi": has_eoi,
        "size_bytes": size_bytes,
        "scan_bytes": scan_len,
        "scan_entropy_bits": round(entropy, 4),
        "bytes_per_mp": round(bytes_per_mp, 1),
        "sha256": sha256,
    }


def verify_renders(idv2_dir: Path) -> dict[str, Any]:
    renders_dir = idv2_dir / "renders"
    items: list[dict[str, Any]] = []
    errors: list[str] = []

    for filename, min_w, min_h in EXPECTED_RENDERS:
        fpath = renders_dir / filename
        entry: dict[str, Any] = {
            "file": f"renders/{filename}",
            "expected_min_width": min_w,
            "expected_min_height": min_h,
        }
        if not fpath.is_file():
            entry["ok"] = False
            entry["error"] = "missing render file"
            errors.append(f"renders/{filename}: missing")
            items.append(entry)
            continue

        metrics = parse_jpeg_metrics(fpath)
        entry.update(metrics)
        file_errors: list[str] = []

        if not metrics.get("ok"):
            file_errors.append(str(metrics.get("error", "corrupt JPEG")))
        else:
            if not metrics["has_eoi"]:
                file_errors.append("missing JPEG EOI marker (truncated)")
            if metrics["width"] < min_w or metrics["height"] < min_h:
                file_errors.append(f"resolution {metrics['width']}x{metrics['height']} below minimum {min_w}x{min_h}")
            if metrics["size_bytes"] < MIN_JPEG_BYTES:
                file_errors.append(f"size {metrics['size_bytes']} B < {MIN_JPEG_BYTES} B (likely blank/flat)")
            if metrics["bytes_per_mp"] < MIN_BYTES_PER_MP:
                file_errors.append(
                    f"scan density {metrics['bytes_per_mp']} B/MP < {MIN_BYTES_PER_MP} B/MP (low contrast/blank)"
                )
            if metrics["scan_entropy_bits"] < MIN_SCAN_ENTROPY_BITS:
                file_errors.append(
                    f"scan entropy {metrics['scan_entropy_bits']} bits < {MIN_SCAN_ENTROPY_BITS} bits (likely blank)"
                )

        entry["ok"] = len(file_errors) == 0
        if file_errors:
            entry["errors"] = file_errors
            errors.extend(f"renders/{filename}: {e}" for e in file_errors)
        items.append(entry)

    return {
        "ok": len(errors) == 0,
        "count_expected": len(EXPECTED_RENDERS),
        "count_passed": sum(1 for it in items if it.get("ok")),
        "renders": items,
        "errors": errors,
    }


def verify_builder_script(idv2_dir: Path) -> dict[str, Any]:
    script_path = idv2_dir / "build_h1a_id_v2.py"
    errors: list[str] = []

    if not script_path.is_file():
        return {"ok": False, "file": "build_h1a_id_v2.py", "errors": ["missing build_h1a_id_v2.py"]}

    source = script_path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=script_path.name)
    except SyntaxError as exc:
        return {
            "ok": False,
            "file": "build_h1a_id_v2.py",
            "errors": [f"syntax error at line {exc.lineno}: {exc.msg}"],
        }

    defined_funcs = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    missing_funcs = [fn for fn in REQUIRED_FUNCTIONS if fn not in defined_funcs]
    if missing_funcs:
        errors.append(f"missing required builder functions: {', '.join(missing_funcs)}")

    if REQUIRED_DISCLAIMER not in source:
        errors.append(f"missing footer disclaimer constant: {REQUIRED_DISCLAIMER!r}")

    for filename, _w, _h in EXPECTED_RENDERS:
        if filename not in source:
            errors.append(f"shot filename {filename!r} not declared in build_h1a_id_v2.py")

    for required_token in ("AgX", "Medium High Contrast", "OPENIMAGEDENOISE", "METAL", "#FF4D00"):
        if required_token not in source:
            errors.append(f"missing required Style A / Cycles token: {required_token!r}")

    return {
        "ok": len(errors) == 0,
        "file": "build_h1a_id_v2.py",
        "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "function_count": len(defined_funcs),
        "errors": errors,
    }


def verify_readme(idv2_dir: Path) -> dict[str, Any]:
    readme_path = idv2_dir / "README.md"
    errors: list[str] = []

    if not readme_path.is_file():
        return {"ok": False, "file": "README.md", "errors": ["missing README.md"]}

    text = readme_path.read_text(encoding="utf-8")
    if REQUIRED_DISCLAIMER not in text:
        errors.append(f"README.md missing exact honesty disclaimer {REQUIRED_DISCLAIMER!r}")
    if "STATUS-001" not in text:
        errors.append("README.md missing STATUS-001 tolerance-stack clarification")

    for filename, _w, _h in EXPECTED_RENDERS:
        if f"renders/{filename}" not in text:
            errors.append(f"README.md does not reference renders/{filename}")

    checked_links = 0
    broken_links: list[str] = []
    for match in MD_LINK_RE.finditer(text):
        raw_target = match.group(1).strip().strip("<>")
        if not raw_target or raw_target.startswith(("#", "http://", "https://", "mailto:")):
            continue
        target_path_str = raw_target.split("#", 1)[0].split("?", 1)[0]
        if not target_path_str:
            continue
        checked_links += 1
        resolved = (idv2_dir / target_path_str).resolve()
        if not resolved.exists():
            broken_links.append(raw_target)

    if broken_links:
        errors.append(f"broken relative links in README.md: {', '.join(sorted(set(broken_links)))}")

    return {
        "ok": len(errors) == 0,
        "file": "README.md",
        "checked_links": checked_links,
        "broken_links": sorted(set(broken_links)),
        "errors": errors,
    }


def run_verification(idv2_dir: Path) -> dict[str, Any]:
    renders_res = verify_renders(idv2_dir)
    script_res = verify_builder_script(idv2_dir)
    readme_res = verify_readme(idv2_dir)
    overall_ok = bool(renders_res["ok"] and script_res["ok"] and readme_res["ok"])
    return {
        "schema": SCHEMA_ID,
        "ok": overall_ok,
        "disclaimer": REQUIRED_DISCLAIMER,
        "checks": {
            "renders": renders_res,
            "builder_script": script_res,
            "readme": readme_res,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic stdlib CI verifier for RWC-H1A ID-v2.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit deterministic JSON report.")
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Path to hardware/humanoid-a/id-v2 directory.",
    )
    args = parser.parse_args(argv)

    report = run_verification(args.dir.resolve())

    if args.as_json:
        print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        r = report["checks"]["renders"]
        s = report["checks"]["builder_script"]
        d = report["checks"]["readme"]
        print(f"RWC-H1A ID-v2 verification: {status}")
        print(f"  renders: {r['count_passed']}/{r['count_expected']} ok")
        for item in r["renders"]:
            dims = f"{item.get('width', 0)}x{item.get('height', 0)}"
            mark = "OK" if item.get("ok") else "FAIL"
            print(
                f"    [{mark}] {item['file']} ({dims}, {item.get('size_bytes', 0):,} B, "
                f"H={item.get('scan_entropy_bits', 0):.3f} b/B)"
            )
        print(f"  builder_script: {'OK' if s['ok'] else 'FAIL'} ({s.get('function_count', 0)} functions)")
        print(f"  readme: {'OK' if d['ok'] else 'FAIL'} ({d.get('checked_links', 0)} relative links checked)")
        for check_name, section in report["checks"].items():
            for err in section.get("errors", []):
                print(f"  ERROR [{check_name}]: {err}")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
