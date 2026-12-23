#!/usr/bin/env python3
"""Validate or convert a `rwc-pilot --export-lerobot` dataset (v3.0 or v2.0) to Parquet/MP4.

Zero third-party imports at module load time:
- `--check` validates LeRobot v3.0 (consolidated `data/chunk-XXX/file-YYY.jsonl` +
  `meta/episodes/chunk-XXX/file-YYY.jsonl`) AND legacy v2.0 (`data/chunk-XXX/episode_YYYYYY.jsonl`
  + `meta/episodes.jsonl`) metadata, finite stats, monotonic indices, and optional JPEG markers
  using only the Python 3 standard library.
- Default conversion lazily imports `pyarrow` and writes `.parquet` files (ready for Hugging Face
  Hub upload), exiting cleanly with install instructions if `pyarrow` is not installed.
- Optional `--encode-video` encodes exported JPEG frames to `videos/.../file-000.mp4` via `ffmpeg`
  when available on `PATH`.

Note: Datasets exported via `rwc-pilot --export-lerobot` are host-simulated (`--sim`);
zero physical RWC-H1A hardware has been built or tested.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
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


def _check_jpeg(img_path: Path) -> None:
    raw = img_path.read_bytes()
    if len(raw) < 4 or raw[:2] != b"\xff\xd8" or raw[-2:] != b"\xff\xd9":
        raise ValueError(f"{img_path}: invalid JPEG SOI/EOI markers")


def _validate_stats(stats: dict[str, Any]) -> None:
    if not isinstance(stats, dict) or not stats:
        raise ValueError("meta/stats.json must be a non-empty object")
    for feat_name, feat_stats in stats.items():
        for key in ("min", "max", "mean", "std"):
            vals = feat_stats.get(key)
            if not isinstance(vals, list) or not all(
                isinstance(v, (int, float)) and math.isfinite(v) for v in vals
            ):
                raise ValueError(f"non-finite stats in {feat_name}.{key}")
    obs_std = stats.get("observation.state", {}).get("std", [])
    if not any(isinstance(v, (int, float)) and v > 0.0 for v in obs_std):
        raise ValueError("observation.state stats must have std > 0 on active dimensions")


def _validate_v2(
    dataset_dir: Path,
    info: dict[str, Any],
    tasks: list[dict[str, Any]],
) -> dict[str, Any]:
    ep_meta_path = dataset_dir / "meta" / "episodes.jsonl"
    if not ep_meta_path.is_file():
        raise FileNotFoundError(f"missing required metadata file: {ep_meta_path}")
    episodes = _load_jsonl(ep_meta_path)
    if len(episodes) != info.get("total_episodes"):
        raise ValueError(
            f"episodes.jsonl count ({len(episodes)}) != info.total_episodes ({info.get('total_episodes')})"
        )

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
            _check_jpeg(dataset_dir / first_img)
            checked_jpegs += 1

    if total_rows != int(info["total_frames"]):
        raise ValueError(f"total rows ({total_rows}) != info.total_frames ({info['total_frames']})")

    return {
        "valid": True,
        "codebase_version": "v2.0",
        "dataset_dir": str(dataset_dir),
        "total_episodes": len(episodes),
        "total_frames": total_rows,
        "total_tasks": len(tasks),
        "checked_jpegs": checked_jpegs,
    }


def _validate_v3(
    dataset_dir: Path,
    info: dict[str, Any],
    tasks: list[dict[str, Any]],
) -> dict[str, Any]:
    for req_key in ("data_files_size_in_mb", "video_files_size_in_mb", "chunks_size", "data_path"):
        if req_key not in info:
            raise ValueError(f"v3.0 meta/info.json missing required key: {req_key}")

    ep_files = sorted((dataset_dir / "meta" / "episodes").glob("chunk-*/file-*.jsonl"))
    if not ep_files:
        raise FileNotFoundError(
            f"missing v3.0 episode metadata under {dataset_dir / 'meta' / 'episodes'}"
        )
    episodes: list[dict[str, Any]] = []
    for ef in ep_files:
        episodes.extend(_load_jsonl(ef))

    if len(episodes) != info.get("total_episodes"):
        raise ValueError(
            f"v3.0 episode metadata count ({len(episodes)}) != info.total_episodes ({info.get('total_episodes')})"
        )

    chunk_cache: dict[tuple[int, int], list[dict[str, Any]]] = {}
    expected_from = 0
    checked_jpegs = 0
    seen_indices: set[int] = set()

    for ep in episodes:
        ep_idx = int(ep["episode_index"])
        ep_len = int(ep["length"])
        ds_from = int(ep["dataset_from_index"])
        ds_to = int(ep["dataset_to_index"])
        chunk_idx = int(ep["data/chunk_index"])
        file_idx = int(ep["data/file_index"])

        if ds_from != expected_from or ds_to != ds_from + ep_len:
            raise ValueError(
                f"episode {ep_idx}: invalid index range [{ds_from}, {ds_to}) for length {ep_len} (expected start {expected_from})"
            )
        expected_from = ds_to

        key = (chunk_idx, file_idx)
        if key not in chunk_cache:
            data_file = dataset_dir / "data" / f"chunk-{chunk_idx:03d}" / f"file-{file_idx:03d}.jsonl"
            if not data_file.is_file():
                raise FileNotFoundError(f"missing v3.0 chunk data file: {data_file}")
            chunk_cache[key] = _load_jsonl(data_file)

        ep_rows = [r for r in chunk_cache[key] if int(r["episode_index"]) == ep_idx]
        if len(ep_rows) != ep_len:
            raise ValueError(
                f"episode {ep_idx}: found {len(ep_rows)} rows in chunk-{chunk_idx:03d}/file-{file_idx:03d}, expected {ep_len}"
            )
        if not ep_rows or ep_rows[-1].get("next.done") is not True:
            raise ValueError(f"episode {ep_idx}: final row must set next.done=true")

        for offset, row in enumerate(ep_rows):
            g_idx = int(row["index"])
            if g_idx != ds_from + offset:
                raise ValueError(f"episode {ep_idx}: non-monotonic index {g_idx} != {ds_from + offset}")
            seen_indices.add(g_idx)
            if int(row["task_index"]) < 0 or int(row["task_index"]) >= len(tasks):
                raise ValueError(f"episode {ep_idx}: out-of-range task_index {row['task_index']}")

        first_img = ep_rows[0].get("observation.images.head_rgb")
        if isinstance(first_img, str):
            _check_jpeg(dataset_dir / first_img)
            checked_jpegs += 1

    total_rows = sum(len(rows) for rows in chunk_cache.values())
    if total_rows != int(info["total_frames"]) or expected_from != total_rows or len(seen_indices) != total_rows:
        raise ValueError(
            f"v3.0 total frame mismatch: rows={total_rows}, range_end={expected_from}, info={info['total_frames']}"
        )

    return {
        "valid": True,
        "codebase_version": "v3.0",
        "dataset_dir": str(dataset_dir),
        "total_episodes": len(episodes),
        "total_frames": total_rows,
        "total_tasks": len(tasks),
        "checked_jpegs": checked_jpegs,
    }


def validate_dataset(dataset_dir: Path) -> dict[str, Any]:
    """Validate LeRobot v3.0 or v2.0 layout, metadata, finite stats, and optional JPEG markers."""
    meta_dir = dataset_dir / "meta"
    for name in ("info.json", "tasks.jsonl", "stats.json"):
        p = meta_dir / name
        if not p.is_file():
            raise FileNotFoundError(f"missing required metadata file: {p}")

    info = json.loads((meta_dir / "info.json").read_text(encoding="utf-8"))
    tasks = _load_jsonl(meta_dir / "tasks.jsonl")
    stats = json.loads((meta_dir / "stats.json").read_text(encoding="utf-8"))

    if info.get("robot_type") != "rwc_h1a":
        raise ValueError(f"unexpected robot_type: {info.get('robot_type')!r}")
    if len(tasks) != info.get("total_tasks"):
        raise ValueError(
            f"tasks.jsonl count ({len(tasks)}) != info.total_tasks ({info.get('total_tasks')})"
        )
    _validate_stats(stats)

    version = info.get("codebase_version")
    if version == "v3.0":
        return _validate_v3(dataset_dir, info, tasks)
    if version == "v2.0":
        return _validate_v2(dataset_dir, info, tasks)
    raise ValueError(f"unsupported codebase_version: {version!r} (expected 'v3.0' or 'v2.0')")


def _maybe_encode_v3_mp4(target_dir: Path, fps: int) -> list[str]:
    """Encode exported JPEG frames into `videos/<image_key>/chunk-000/file-000.mp4` via ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return []
    frames_root = target_dir / "frames" / "chunk-000" / "observation.images.head_rgb"
    if not frames_root.is_dir():
        return []
    jpgs = sorted(frames_root.glob("episode_*/frame_*.jpg"))
    if not jpgs:
        return []
    out_video = target_dir / "videos" / "observation.images.head_rgb" / "chunk-000" / "file-000.mp4"
    out_video.parent.mkdir(parents=True, exist_ok=True)
    concat_list = out_video.parent / ".frames_concat.txt"
    frame_dur = 1.0 / max(1, fps)
    lines: list[str] = []
    for jp in jpgs:
        lines.append(f"file '{jp.resolve()}'")
        lines.append(f"duration {frame_dur:.6f}")
    lines.append(f"file '{jpgs[-1].resolve()}'")
    concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(out_video),
            ],
            check=True,
        )
    finally:
        concat_list.unlink(missing_ok=True)
    return [str(out_video.relative_to(target_dir))]


def convert_to_parquet(
    dataset_dir: Path,
    out_dir: Path | None,
    in_place: bool,
    encode_video: bool = False,
) -> dict[str, Any]:
    """Convert LeRobot v3.0 or v2.0 JSONL files into `.parquet` using `pyarrow`."""
    summary = validate_dataset(dataset_dir)
    try:
        import pyarrow as pa  # type: ignore[import-not-found]
        import pyarrow.parquet as pq  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "pyarrow is required to write Parquet files. Install it with:\n"
            "  python3 -m pip install pyarrow\n"
            "Or run with `--check` to validate the JSONL LeRobot dataset using stdlib only."
        ) from exc

    target_dir = dataset_dir if in_place else (out_dir or dataset_dir.with_name(f"{dataset_dir.name}-parquet"))
    if target_dir.resolve() != dataset_dir.resolve():
        if target_dir.exists():
            shutil.rmtree(target_dir)
        shutil.copytree(dataset_dir, target_dir)

    version = summary["codebase_version"]
    converted = 0

    if version == "v3.0":
        targets = (
            sorted((target_dir / "data").glob("chunk-*/file-*.jsonl"))
            + sorted((target_dir / "meta" / "episodes").glob("chunk-*/file-*.jsonl"))
            + [target_dir / "meta" / "tasks.jsonl"]
        )
    else:
        targets = sorted((target_dir / "data").glob("chunk-*/episode_*.jsonl"))

    for jf in targets:
        if not jf.is_file():
            continue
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
    if isinstance(info.get("episodes_path"), str) and info["episodes_path"].endswith(".jsonl"):
        info["episodes_path"] = info["episodes_path"][:-6] + ".parquet"
    info_path.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")

    videos: list[str] = []
    if encode_video and version == "v3.0":
        videos = _maybe_encode_v3_mp4(target_dir, int(info.get("fps", 20)))

    return {
        **summary,
        "out_dir": str(target_dir),
        "parquet_files_written": converted,
        "videos_encoded": videos,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate or convert a `rwc-pilot --export-lerobot` dataset (v3.0 or v2.0) to Parquet."
    )
    parser.add_argument("dataset_dir", type=Path, help="Path to exported LeRobot dataset directory")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output directory for Parquet copy (default: <dataset_dir>-parquet)",
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Replace JSONL files with Parquet files inside dataset_dir",
    )
    parser.add_argument(
        "--encode-video",
        action="store_true",
        help="For v3.0 datasets with exported JPEGs, also encode MP4 via ffmpeg when installed",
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
            result = convert_to_parquet(
                args.dataset_dir,
                args.out,
                args.in_place,
                encode_video=args.encode_video,
            )
    except Exception as exc:  # noqa: BLE001
        print(f"lerobot_to_parquet: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
