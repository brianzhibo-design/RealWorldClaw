#!/usr/bin/env python3
"""Deterministic Packager for the RWC Industrial Node-1 AI-Ready Hardware Knowledge Base.

Bundles ``hardware/node-1/ai-kb/*.md``, ``hardware/node-1/specs/pinmap_and_bom.json``,
and ``hardware/node-1/firmware/rwc_node1/board_pins.py`` into a clean, reproducible
``rwc_node1_ai_kb.zip`` archive with an embedded SHA-256 ``MANIFEST.json``.

Usage:
  python3 hardware/node-1/ai-kb/pack_ai_kb.py
  python3 hardware/node-1/ai-kb/pack_ai_kb.py --output /path/to/rwc_node1_ai_kb.zip
  python3 hardware/node-1/ai-kb/pack_ai_kb.py --verify /path/to/rwc_node1_ai_kb.zip
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

AI_KB_DIR = Path(__file__).resolve().parent
NODE1_DIR = AI_KB_DIR.parent
DEFAULT_OUTPUT = AI_KB_DIR / "dist" / "rwc_node1_ai_kb.zip"

REQUIRED_KB_DOCS = (
    "00_INDEX.md",
    "01_ARCHITECTURE_MAP.md",
    "02_CAPABILITY_AND_VERIFICATION_MATRIX.md",
    "03_HARD_LIMITS_AND_PITFALLS.md",
    "04_MICROPYTHON_COOKBOOK.md",
)

# Fixed ZIP timestamp (2026-01-01 00:00:00) for deterministic archive SHA-256
_FIXED_ZIP_DT = (2026, 1, 1, 0, 0, 0)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def collect_bundle_entries(node1_dir: Path = NODE1_DIR) -> list[tuple[str, Path]]:
    """Collect and validate every file included in the Node-1 AI-KB package."""
    ai_kb_dir = node1_dir / "ai-kb"
    entries: list[tuple[str, Path]] = []

    for doc_name in REQUIRED_KB_DOCS:
        doc_path = ai_kb_dir / doc_name
        if not doc_path.is_file():
            raise FileNotFoundError(f"Required AI-KB document missing: {doc_path}")
        entries.append((f"ai-kb/{doc_name}", doc_path))

    spec_path = node1_dir / "specs" / "pinmap_and_bom.json"
    if not spec_path.is_file():
        raise FileNotFoundError(f"Canonical hardware spec missing: {spec_path}")
    entries.append(("specs/pinmap_and_bom.json", spec_path))

    board_pins_path = node1_dir / "firmware" / "rwc_node1" / "board_pins.py"
    if board_pins_path.is_file():
        entries.append(("firmware/rwc_node1/board_pins.py", board_pins_path))

    return entries


def build_ai_kb_zip(
    output_path: Path = DEFAULT_OUTPUT,
    node1_dir: Path = NODE1_DIR,
) -> dict:
    """Build deterministic ``rwc_node1_ai_kb.zip`` with SHA-256 ``MANIFEST.json``."""
    entries = collect_bundle_entries(node1_dir=node1_dir)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    file_records: list[dict] = []
    payloads: list[tuple[str, bytes]] = []
    for arcname, src_path in entries:
        raw = src_path.read_bytes()
        payloads.append((arcname, raw))
        file_records.append(
            {
                "path": arcname,
                "bytes": len(raw),
                "sha256": sha256_bytes(raw),
            }
        )

    manifest = {
        "schema": "rwc.node1.ai_kb_manifest.v1",
        "hardware": "RWC Industrial Node-1",
        "verification_notice": (
            "DESIGN_SPEC_AWAITING_REV_A_SILICON / SIMULATED_UNIT_TESTED only; "
            "zero real-silicon bench test results are claimed in this package."
        ),
        "file_count": len(file_records),
        "files": file_records,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, raw in payloads:
            zi = zipfile.ZipInfo(filename=arcname, date_time=_FIXED_ZIP_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, raw)
        zi_man = zipfile.ZipInfo(filename="MANIFEST.json", date_time=_FIXED_ZIP_DT)
        zi_man.compress_type = zipfile.ZIP_DEFLATED
        zi_man.external_attr = 0o644 << 16
        zf.writestr(zi_man, manifest_bytes)

    archive_sha256 = sha256_bytes(output_path.read_bytes())
    return {
        "ok": True,
        "output": str(output_path),
        "archive_sha256": archive_sha256,
        "file_count": len(file_records),
        "manifest": manifest,
    }


def verify_ai_kb_zip(zip_path: Path) -> tuple[bool, list[str]]:
    """Verify every file inside an ``rwc_node1_ai_kb.zip`` archive against its MANIFEST.json."""
    errors: list[str] = []
    zip_path = Path(zip_path)
    if not zip_path.is_file():
        return False, [f"Archive not found: {zip_path}"]

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        if "MANIFEST.json" not in names:
            return False, ["MANIFEST.json missing from archive"]
        manifest = json.loads(zf.read("MANIFEST.json").decode("utf-8"))
        files = manifest.get("files", [])
        if not isinstance(files, list) or not files:
            errors.append("MANIFEST.json has empty or invalid files list")
        listed_paths = set()
        for entry in files:
            rel = entry.get("path")
            listed_paths.add(rel)
            if rel not in names:
                errors.append(f"Listed file missing from zip: {rel}")
                continue
            raw = zf.read(rel)
            if len(raw) != entry.get("bytes"):
                errors.append(f"Size mismatch for {rel}: got {len(raw)}, expected {entry.get('bytes')}")
            digest = sha256_bytes(raw)
            if digest != entry.get("sha256"):
                errors.append(f"SHA-256 mismatch for {rel}: got {digest}, expected {entry.get('sha256')}")
        expected_all = listed_paths | {"MANIFEST.json"}
        extras = names - expected_all
        if extras:
            errors.append(f"Unlisted files in archive: {sorted(extras)}")
        for req in REQUIRED_KB_DOCS:
            if f"ai-kb/{req}" not in listed_paths:
                errors.append(f"Required doc missing from manifest: ai-kb/{req}")
        if "specs/pinmap_and_bom.json" not in listed_paths:
            errors.append("specs/pinmap_and_bom.json missing from manifest")

    return len(errors) == 0, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Package or verify RWC Node-1 AI-KB archive.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Destination zip archive path (default: ai-kb/dist/rwc_node1_ai_kb.zip)",
    )
    parser.add_argument(
        "--verify",
        type=Path,
        default=None,
        help="Verify an existing zip archive against its embedded SHA-256 MANIFEST.json",
    )
    args = parser.parse_args(argv)

    if args.verify is not None:
        ok, errors = verify_ai_kb_zip(args.verify)
        if not ok:
            for err in errors:
                print(f"[FAIL] {err}", file=sys.stderr)
            return 1
        print(f"[OK] Verified {args.verify} (all SHA-256 digests match MANIFEST.json)")
        return 0

    result = build_ai_kb_zip(output_path=args.output)
    ok, errors = verify_ai_kb_zip(args.output)
    if not ok:
        for err in errors:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "output": result["output"],
                "archive_sha256": result["archive_sha256"],
                "file_count": result["file_count"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
