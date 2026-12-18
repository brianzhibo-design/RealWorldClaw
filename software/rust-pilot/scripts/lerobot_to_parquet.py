#!/usr/bin/env python3
"""Convert a JSONL LeRobot v2 dataset exported by `rwc-pilot --export-lerobot` to Parquet.

Zero third-party imports at module load time:
- `--check` validates the LeRobot v2 metadata, episode JSONL files, stats, and optional JPEGs
  using only the Python 3 standard library.
- Default conversion lazily imports `pyarrow` and writes `episode_XXXXXX.parquet` files
  (ready for direct Hugging Face Hub upload), exiting cleanly with install instructions if
  `pyarrow` is not installed.

Note: Datasets exported via `rwc-pilot --export-lerobot` are host-simulated (`--sim`);
zero physical RWC-H1A hardware has been built or tested.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
from pathlib import Path
from typing import Any


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            text = raw.strip()
            if not text:
                continue
            obj = json.loads(text)
            if not isinstance(obj, dict):
                raise ValueError(f"{path}:{line_no}: expected JSON object")
            rows.append(obj)
    return rows


def validate_dataset(dataset_dir: Path) -> dict[str, Any]:
    """Validate LeRobot v2 layout, metadata, finite stats, and optional JPEG markers (stdlib-only)."""
    meta_dir = dataset_dir / "meta"
    for name in ("info.json", "tasks.jsonl", "episodes.jsonl", "stats.json"):
        p = meta_dir / name
        if not p.is_file():
            raise FileNotFoundError(f"missing required metadata file: {p}")

    info = json.loads((meta_dir / "info.json").read_text(encoding="utf-8"))
    tasks = _load_jsonl(meta_dir / "tasks.jsonl")
    episodes = _load_jsonl(meta_dir / "episodes.jsonl")
    stats = json.loads((meta_dir / "stats.json").read_text(encoding="utf-8"))

    if info.get("codebase_version") != "v2.0":
        raise ValueError(f"unexpected codebase_version: {info.get('codebase_version')!r}")
    if info.get("robot_type") != "rwc_h1a":
        raise ValueError(f"unexpected robot_type: {info.get('robot_type')!r}")
    if len(episodes) != info.get("total_episodes"):
        raise ValueError(
            f"episodes.jsonl count ({len(episodes)}) != info.total_episodes ({info.get('total_episodes')})"
        )
    if len(tasks) != info.get("total_tasks"):
        raise ValueError(
            f"tasks.jsonl count ({len(tasks)}) != info.total_tasks ({info.get('total_tasks')})"
        )

    for feat_name, feat_stats in stats.items():
        for key in ("min", "max", "mean", "std"):
            vals = feat_stats.get(key)
            if not isinstance(vals, list) or not all(
                isinstance(v, (int, float)) and math.isfinite(v) for v in vals
            ):
                raise ValueError(f"non-finite stats in {feat_name}.{key}")

    chunks_size = int(info.get("chunks_size", 1000))
    total_rows = 0
    checked_jpegs = 0
    for ep in episodes:
        ep_idx = int(ep["episode_index"])
        chunk = ep_idx // chunks_size
        ep_path = dataset_dir / "data" / f"chunk-{chunk:03d}" / f"episode_{ep_idx:06d}.jsonl"
        if not ep_path.is_file():
            raise FileNotFoundError(f"missing episode data file: {ep_path}")
        rows = _load_jsonl(ep_path)
        if len(rows) != int(ep["length"]):
            raise ValueError(f"{ep_path}: row count {len(rows)} != episode length {ep['length']}")
        if not rows or rows[-1].get("next.done") is not True:
            raise ValueError(f"{ep_path}: final row must set next.done=true")
        total_rows += len(rows)
        first_img = rows[0].get("observation.images.head_rgb")
        if isinstance(first_img, str):
            img_path = dataset_dir / first_img
            raw = img_path.read_bytes()
            if len(raw) < 4 or raw[:2] != b"\xff\xd8" or raw[-2:] != b"\xff\xd9":
                raise ValueError(f"{img_path}: invalid JPEG SOI/EOI markers")
            checked_jpegs += 1

    if total_rows != int(info["total_frames"]):
        raise ValueError(f"total rows ({total_rows}) != info.total_frames ({info['total_frames']})")

    return {
        "valid": True,
        "dataset_dir": str(dataset_dir),
        "total_episodes": len(episodes),
        "total_frames": total_rows,
        "total_tasks": len(tasks),
        "checked_jpegs": checked_jpegs,
    }


def convert_to_parquet(dataset_dir: Path, out_dir: Path | None, in_place: bool) -> dict[str, Any]:
    """Convert `data/chunk-*/episode_*.jsonl` into `.parquet` files using `pyarrow`."""
    summary = validate_dataset(dataset_dir)
    try:
        import pyarrow as pa  # type: ignore[import-not-found]
        import pyarrow.parquet as pq  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "pyarrow is required to write Parquet files. Install it with:\n"
            "  python3 -m pip install pyarrow\n"
            "Or run with `--check` to validate the JSONL LeRobot v2 dataset using stdlib only."
        ) from exc

    target_dir = dataset_dir if in_place else (out_dir or dataset_dir.with_name(f"{dataset_dir.name}-parquet"))
    if target_dir.resolve() != dataset_dir.resolve():
        if target_dir.exists():
            shutil.rmtree(target_dir)
        shutil.copytree(dataset_dir, target_dir)

    jsonl_files = sorted((target_dir / "data").glob("chunk-*/episode_*.jsonl"))
    converted = 0
    for jf in jsonl_files:
        rows = _load_jsonl(jf)
        table = pa.Table.from_pylist(rows)
        pq_path = jf.with_suffix(".parquet")
        pq.write_table(table, pq_path, compression="snappy")
        if in_place or target_dir.resolve() != dataset_dir.resolve():
            jf.unlink()
        converted += 1

    info_path = target_dir / "meta" / "info.json"
    info = json.loads(info_path.read_text(encoding="utf-8"))
    if isinstance(info.get("data_path"), str) and info["data_path"].endswith(".jsonl"):
        info["data_path"] = info["data_path"][:-6] + ".parquet"
        info_path.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")

    return {
        **summary,
        "out_dir": str(target_dir),
        "parquet_files_written": converted,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate or convert a `rwc-pilot --export-lerobot` JSONL dataset to LeRobot v2 Parquet."
    )
    parser.add_argument("dataset_dir", type=Path, help="Path to exported LeRobot v2 directory")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output directory for Parquet copy (default: <dataset_dir>-parquet)",
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Replace episode JSONL files with Parquet files inside dataset_dir",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate dataset layout, stats, and JPEG markers using stdlib only (no pyarrow required)",
    )
    args = parser.parse_args(argv)

    try:
        if args.check:
            result = validate_dataset(args.dataset_dir)
        else:
            result = convert_to_parquet(args.dataset_dir, args.out, args.in_place)
    except Exception as exc:  # noqa: BLE001
        print(f"lerobot_to_parquet: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
