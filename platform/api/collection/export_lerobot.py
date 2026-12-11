"""把通过质检的采集包导出成 LeRobot 数据集 v3.0 的目录结构。

采集包格式说明见 `docs/specs/rwc-episode-format.zh.md`（特征映射按该格式的第 7.1 节规格实现，映射本身以本文件为准）；目录、路径模板、info.json 的键、episodes / tasks 表的
列名取自 LeRobot 主干代码（2026-12 查阅，`CODEBASE_VERSION = "v3.0"`）。本导出器不依赖 lerobot 库，
与官方写出器的已知差距见 `docs/plans/2026-12-data-collection-transformation.md` 的“导出格式”一节，摘要：

- 视频原样拷贝、每个采集包一个 mp4（官方会把多个采集包拼进同一个文件并默认转成 AV1）；
- 不解码视频，所以没有图像特征的统计量；
- 尚未用官方 `LeRobotDataset` 加载验证过。

LeRobot 只支持单一帧率，`timestamp = frame_index / fps`。所以以视频帧为准：位姿和开度按帧的真实时间戳
插值（四元数做归一化线性插值），力和惯性数据取“上一帧到这一帧”之间的均值，帧的真实时间另存一列
`observation.t_ns`。原始频率的数据放在数据集旁边的 `raw/` 目录里。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Optional

import numpy as np

from . import episode_format as fmt
from .qc import measure_valid_span

CODEBASE_VERSION = "v3.0"
CHUNKS_SIZE = 1000
DATA_FILE_SIZE_MB = 100
VIDEO_FILE_SIZE_MB = 200
DATA_PATH = "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet"
VIDEO_PATH = "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4"
EPISODES_PATH = "meta/episodes/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet"
VIDEO_KEY = "observation.images.wrist"

STATE_NAMES = ["x", "y", "z", "r11", "r21", "r31", "r12", "r22", "r32", "gripper_width_m"]
FORCE_NAMES = ["f_left_n", "f_right_n"]
IMU_NAMES = ["ax", "ay", "az", "gx", "gy", "gz"]

# 状态 = 位置 3 + 姿态 6（旋转矩阵前两列）+ 开度 1（米）；动作 = 下一帧的状态（最后一帧重复自身）
VECTOR_FEATURES = {"observation.state": STATE_NAMES, "observation.force": FORCE_NAMES,
                   "observation.imu": IMU_NAMES, "action": STATE_NAMES}
SCALAR_FEATURES = {"observation.t_ns": "int64", "timestamp": "float32", "frame_index": "int64",
                   "episode_index": "int64", "index": "int64", "task_index": "int64"}
QUANTILES = {"q01": 0.01, "q10": 0.10, "q50": 0.50, "q90": 0.90, "q99": 0.99}
RAW_DIR = "raw"


class ExportError(RuntimeError):
    pass


def _require_pyarrow():
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:  # pragma: no cover - 取决于部署环境
        raise ExportError("pyarrow is required for LeRobot export (pip install pyarrow)") from exc
    return pa, pq


def _interp_columns(t_query: np.ndarray, table: fmt.Table, names: list[str]) -> np.ndarray:
    order = np.argsort(table.t_ns, kind="stable")
    t = table.t_ns[order].astype(np.float64)
    return np.stack([np.interp(t_query, t, table.columns[n][order]) for n in names], axis=1)


def _interp_quaternions(t_query: np.ndarray, table: fmt.Table) -> np.ndarray:
    order = np.argsort(table.t_ns, kind="stable")
    quat = np.stack([table.columns[c][order] for c in ("qx", "qy", "qz", "qw")], axis=1)
    # q 与 -q 表示同一姿态：先把相邻样本翻到同一半球，插值才不会穿过零点
    flips = np.sign(np.sum(quat[1:] * quat[:-1], axis=1))
    flips[flips == 0] = 1.0
    quat[1:] *= np.cumprod(flips)[:, None]
    t = table.t_ns[order].astype(np.float64)
    out = np.stack([np.interp(t_query, t, quat[:, i]) for i in range(4)], axis=1)
    norm = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.where(norm == 0, 1.0, norm)


def _rotation_6d(quat: np.ndarray) -> np.ndarray:
    """旋转矩阵的前两列（按列展开），四元数顺序 (x, y, z, w)。"""
    x, y, z, w = quat[:, 0], quat[:, 1], quat[:, 2], quat[:, 3]
    return np.stack([
        1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w),
        2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w),
    ], axis=1)


def _window_mean(t_query: np.ndarray, period_ns: float, table: fmt.Table, names: list[str]) -> np.ndarray:
    """每一帧取 (t - 帧周期, t] 内样本的均值；窗口里没有样本时退回线性插值。"""
    order = np.argsort(table.t_ns, kind="stable")
    t = table.t_ns[order].astype(np.float64)
    hi = np.searchsorted(t, t_query, side="right")
    lo = np.searchsorted(t, t_query - period_ns, side="right")
    count = hi - lo
    out = np.empty((t_query.size, len(names)))
    for i, name in enumerate(names):
        values = table.columns[name][order]
        csum = np.concatenate([[0.0], np.cumsum(values)])
        mean = (csum[hi] - csum[lo]) / np.maximum(count, 1)
        out[:, i] = np.where(count > 0, mean, np.interp(t_query, t, values))
    return out


def episode_frames(ep: fmt.Episode) -> dict:
    """把一个采集包变成“按视频帧对齐”的数组。只取各路数据都有覆盖的那一段。"""
    span = measure_valid_span(ep)
    frames = ep.tables[fmt.FRAMES_STREAM]
    if span["start_ns"] is None:
        raise ExportError(f"episode {ep.manifest.episode_id} has no common time span")
    keep = np.nonzero((frames.t_ns >= span["start_ns"]) & (frames.t_ns <= span["end_ns"]))[0]
    if keep.size < 2:
        raise ExportError(f"episode {ep.manifest.episode_id} has fewer than 2 usable frames")
    first, last = int(keep[0]), int(keep[-1])
    frame_ns = frames.t_ns[first:last + 1]
    t_query = frame_ns.astype(np.float64)
    period_ns = float(np.median(np.diff(frames.t_ns)))

    position = _interp_columns(t_query, ep.tables["pose"], ["px", "py", "pz"])
    rotation = _rotation_6d(_interp_quaternions(t_query, ep.tables["pose"]))
    width_m = _interp_columns(t_query, ep.tables["gripper"], ["width_mm"]) / 1000.0
    state = np.concatenate([position, rotation, width_m], axis=1).astype(np.float32)
    return {
        "observation.state": state,
        "observation.force": _window_mean(t_query, period_ns, ep.tables["force"], FORCE_NAMES).astype(np.float32),
        "observation.imu": _window_mean(t_query, period_ns, ep.tables["imu"], IMU_NAMES).astype(np.float32),
        "action": np.concatenate([state[1:], state[-1:]], axis=0),
        "observation.t_ns": frame_ns.astype(np.int64),
        "length": int(state.shape[0]), "first_video_frame": first, "last_video_frame": last,
    }


def _stats(values: np.ndarray) -> dict:
    arr = np.asarray(values, dtype=np.float64)
    if arr.ndim == 1:
        arr = arr[:, None]
    out = {"min": arr.min(axis=0), "max": arr.max(axis=0), "mean": arr.mean(axis=0), "std": arr.std(axis=0),
           "count": np.array([arr.shape[0]])}
    for key, q in QUANTILES.items():
        out[key] = np.quantile(arr, q, axis=0)
    return {k: [float(x) for x in np.atleast_1d(v)] for k, v in out.items()}


def export_lerobot_v3(*, out_dir: Path, task: dict, episodes: list[dict], robot_type: Optional[str] = None,
                      raw_dir: Optional[Path] = None) -> dict:
    """写出数据集目录。`episodes` 的每一项需要 id、episode_id、storage_dir、qc_report_digest、operator_id。

    给了 raw_dir 时，把每个采集包的原始文件（原始频率；视频除外，它已经在数据集里）拷到 raw_dir/<episode_id>/。
    返回 {"total_episodes", "total_frames", "total_duration_s", "fps", "items": [...]}。
    """
    pa, pq = _require_pyarrow()
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "meta").mkdir(parents=True)

    loaded: list[tuple[dict, fmt.Episode, dict]] = []
    fps: Optional[int] = None
    video_shape: Optional[tuple[int, int]] = None
    video_codec = ""
    for record in episodes:
        ep = fmt.load_episode(record["storage_dir"])
        if ep.video is None:
            raise ExportError(f"episode {record['episode_id']} has no readable video")
        ep_fps = int(round(ep.manifest.declared_rate_hz(fmt.VIDEO_STREAM) or ep.video.fps))
        shape = (ep.video.height, ep.video.width)
        if fps is None:
            fps, video_shape, video_codec = ep_fps, shape, ep.video.codec
        elif ep_fps != fps or shape != video_shape:
            # LeRobot 一个数据集只有一个 fps 和一种画面尺寸
            raise ExportError(
                f"episode {record['episode_id']} is {shape[1]}x{shape[0]}@{ep_fps}, "
                f"but the batch is {video_shape[1]}x{video_shape[0]}@{fps}")
        loaded.append((record, ep, episode_frames(ep)))
    if not loaded or fps is None or video_shape is None:
        raise ExportError("no episodes to export")

    task_text = task["instruction"]
    data_schema = pa.schema(
        [pa.field(name, pa.list_(pa.float32(), len(names))) for name, names in VECTOR_FEATURES.items()]
        + [pa.field(name, pa.float32() if dtype == "float32" else pa.int64())
           for name, dtype in SCALAR_FEATURES.items()]
    )

    episode_rows: list[dict] = []
    items: list[dict] = []
    all_columns: dict[str, list[np.ndarray]] = {name: [] for name in list(VECTOR_FEATURES) + list(SCALAR_FEATURES)}
    global_index = 0
    data_chunk, data_file, data_bytes = 0, 0, 0
    writer = None
    bytes_per_row = sum(len(n) for n in VECTOR_FEATURES.values()) * 4 + 4 + 8 * 5
    provenance_lines: list[str] = []
    calibrations: dict[str, dict] = {}

    def open_writer():
        path = out_dir / DATA_PATH.format(chunk_index=data_chunk, file_index=data_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        return pq.ParquetWriter(path, data_schema, compression="snappy", use_dictionary=True)

    try:
        for episode_index, (record, ep, frames) in enumerate(loaded):
            length = frames["length"]
            if writer is not None and data_bytes + length * bytes_per_row > DATA_FILE_SIZE_MB * 1024 * 1024:
                writer.close()
                writer, data_bytes = None, 0
                data_file += 1
                if data_file >= CHUNKS_SIZE:
                    data_chunk, data_file = data_chunk + 1, 0
            if writer is None:
                writer = open_writer()

            frame_index = np.arange(length, dtype=np.int64)
            columns = {
                **{name: frames[name] for name in VECTOR_FEATURES},
                "observation.t_ns": frames["observation.t_ns"],
                "timestamp": (frame_index / fps).astype(np.float32),
                "frame_index": frame_index,
                "episode_index": np.full(length, episode_index, dtype=np.int64),
                "index": np.arange(global_index, global_index + length, dtype=np.int64),
                "task_index": np.zeros(length, dtype=np.int64),
            }
            arrays = []
            for field_ in data_schema:
                values = columns[field_.name]
                if field_.name in VECTOR_FEATURES:
                    flat = pa.array(values.reshape(-1), type=pa.float32())
                    arrays.append(pa.FixedSizeListArray.from_arrays(flat, values.shape[1]))
                else:
                    arrays.append(pa.array(values, type=field_.type))
            writer.write_table(pa.Table.from_arrays(arrays, schema=data_schema))   # 一个采集包一个 row group
            data_bytes += length * bytes_per_row
            for name, values in columns.items():
                all_columns[name].append(values)

            # 视频：原样拷贝，一个采集包一个文件
            video_chunk, video_file = divmod(episode_index, CHUNKS_SIZE)
            video_dst = out_dir / VIDEO_PATH.format(video_key=VIDEO_KEY, chunk_index=video_chunk, file_index=video_file)
            video_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ep.root / fmt.VIDEO_FILENAME, video_dst)
            if raw_dir is not None:
                raw_episode = Path(raw_dir) / ep.manifest.episode_id
                for name in [fmt.MANIFEST_NAME, *ep.manifest.files]:
                    if name == fmt.VIDEO_FILENAME or not (ep.root / name).is_file():
                        continue
                    (raw_episode / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(ep.root / name, raw_episode / name)

            row = {
                "episode_index": episode_index,
                "tasks": [task_text],
                "length": length,
                "data/chunk_index": data_chunk,
                "data/file_index": data_file,
                "dataset_from_index": global_index,
                "dataset_to_index": global_index + length,
                f"videos/{VIDEO_KEY}/chunk_index": video_chunk,
                f"videos/{VIDEO_KEY}/file_index": video_file,
                f"videos/{VIDEO_KEY}/from_timestamp": frames["first_video_frame"] / fps,
                f"videos/{VIDEO_KEY}/to_timestamp": (frames["last_video_frame"] + 1) / fps,
                "meta/episodes/chunk_index": 0,
                "meta/episodes/file_index": 0,
            }
            for name, values in columns.items():
                for stat, numbers in _stats(values).items():
                    row[f"stats/{name}/{stat}"] = numbers
            episode_rows.append(row)
            global_index += length

            m = ep.manifest
            if ep.calibration is not None:
                calibrations.setdefault(m.calibration_id, ep.calibration)
            provenance_lines.append(json.dumps({
                "episode_index": episode_index, "episode_id": m.episode_id, "schema_version": m.schema_version,
                "device_model": m.device_model, "device_id": m.device_id, "firmware_version": m.firmware_version,
                "app_version": m.app_version, "operator_id": m.operator_id, "scene_type": m.scene_type,
                "started_at": m.started_at, "calibration_id": m.calibration_id,
                "consent_version": m.consent_version, "privacy": m.privacy, "mode": m.mode,
                "phone": m.phone, "sync": m.sync,
                "package_fingerprint": fmt.package_fingerprint(m), "qc_report_digest": record.get("qc_report_digest"),
                "source_video_frames": [frames["first_video_frame"], frames["last_video_frame"]],
            }, ensure_ascii=False))
            items.append({"episode_pk": record["id"], "episode_index": episode_index, "length": length})
    finally:
        if writer is not None:
            writer.close()

    # meta/episodes
    episodes_path = out_dir / EPISODES_PATH.format(chunk_index=0, file_index=0)
    episodes_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(episode_rows), episodes_path, compression="snappy")

    # meta/tasks.parquet：官方用 pandas 写，任务文本是名为 task 的索引列
    pandas_meta = {
        "index_columns": ["task"],
        "column_indexes": [{"name": None, "field_name": None, "pandas_type": "unicode", "numpy_type": "object",
                            "metadata": {"encoding": "UTF-8"}}],
        "columns": [
            {"name": "task_index", "field_name": "task_index", "pandas_type": "int64", "numpy_type": "int64",
             "metadata": None},
            {"name": "task", "field_name": "task", "pandas_type": "unicode", "numpy_type": "object", "metadata": None},
        ],
        "creator": {"library": "pyarrow", "version": pa.__version__},
        "pandas_version": "2.2.0",
    }
    tasks_table = pa.table({"task_index": pa.array([0], type=pa.int64()), "task": pa.array([task_text])})
    tasks_table = tasks_table.replace_schema_metadata({"pandas": json.dumps(pandas_meta)})
    pq.write_table(tasks_table, out_dir / "meta" / "tasks.parquet")

    # meta/stats.json：对整个数据集的全部帧精确计算
    stats = {name: _stats(np.concatenate(parts)) for name, parts in all_columns.items()}
    (out_dir / "meta" / "stats.json").write_text(json.dumps(stats, indent=4), encoding="utf-8")

    features: dict[str, dict] = {
        name: {"dtype": "float32", "shape": [len(names)], "names": names} for name, names in VECTOR_FEATURES.items()
    }
    features[VIDEO_KEY] = {
        "dtype": "video",
        "shape": [video_shape[0], video_shape[1], 3],
        "names": ["height", "width", "channels"],
        "info": {
            "video.fps": float(fps), "video.height": video_shape[0], "video.width": video_shape[1],
            "video.channels": 3, "video.codec": video_codec, "video.pix_fmt": "yuv420p",
            "video.is_depth_map": False, "has_audio": False,
        },
    }
    for name, dtype in SCALAR_FEATURES.items():
        features[name] = {"dtype": dtype, "shape": [1], "names": None}
    info = {
        "codebase_version": CODEBASE_VERSION,
        "robot_type": robot_type or (loaded[0][1].manifest.device_model or "unknown"),
        "total_episodes": len(loaded),
        "total_frames": global_index,
        "total_tasks": 1,
        "chunks_size": CHUNKS_SIZE,
        "data_files_size_in_mb": DATA_FILE_SIZE_MB,
        "video_files_size_in_mb": VIDEO_FILE_SIZE_MB,
        "fps": fps,
        "splits": {"train": f"0:{len(loaded)}"},
        "data_path": DATA_PATH,
        "video_path": VIDEO_PATH,
        "features": features,
    }
    (out_dir / "meta" / "info.json").write_text(json.dumps(info, indent=4, ensure_ascii=False), encoding="utf-8")

    # 平台自己的溯源信息与标定参数，放在 LeRobot 不会读取的子目录里
    rwc_dir = out_dir / "meta" / "rwc"
    (rwc_dir / "calibration").mkdir(parents=True)
    (rwc_dir / "episodes_provenance.jsonl").write_text("\n".join(provenance_lines) + "\n", encoding="utf-8")
    for calibration_id, payload in calibrations.items():
        if fmt.is_safe_filename(f"{calibration_id}.json"):
            (rwc_dir / "calibration" / f"{calibration_id}.json").write_text(
                json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    return {"total_episodes": len(loaded), "total_frames": global_index, "total_duration_s": global_index / fps,
            "fps": fps, "items": items}
