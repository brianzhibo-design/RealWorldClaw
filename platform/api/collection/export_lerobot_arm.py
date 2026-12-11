"""把臂台架的采集包导出成 LeRobot 数据集 v3.0 目录结构（对照 LeRobot 0.7.0 的发布版源码，codebase_version "v3.0"）。

特征：
- observation.state  [N]  各关节角度（弧度），由原始读数按标定里的零位、方向、4096 刻度/圈换算，按帧时间线性插值；
- observation.joint_load [N]  负载寄存器的幅值位（原始值，**单位未核实**），observation.joint_temp [N] 温度（°C）；
- observation.gripper_force [1]  夹爪力（牛），仅当这批所有采集包都有力传感器数据时才出现；
- action [N]  下一帧的 observation.state（拖动示教没有主臂，用“下一时刻的实测位置”当动作）；最后一帧重复自身；
  有命令列的关节（夹爪）改用录下的目标位置命令；
- observation.joint_current [N]  舵机电流寄存器的原始值（单位约 6.5 mA/LSB，**未核对**），旧采集包没有这一列时不出现；
- observation.images.<相机名>  每路相机一个视频键，原样拷贝每个采集包的 mp4；
- observation.t_ns  主相机帧的时间戳（台架时钟，纳秒），timestamp = frame_index / fps。

同步误差修正：采集包元数据里有“相机时间戳 − 屏幕时钟读数”的实测值时，默认按它把关节数据对到相机真实拍摄时刻
（`apply_sync_correction`），并把用了哪个值写进溯源文件；没有实测值就不修正。
只在同步实测是绝对基准（LED，`absolute = true`）时才修正；屏幕法的偏差含屏幕自身的显示延迟（未测），
直接修正会多修，默认不用（`allow_screen_method=True` 才用，仅供对比）。

与官方写出器的差距、验证状态同 export_lerobot.py：视频不转码不合并；**未用官方 LeRobotDataset 加载验证**。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Optional

import numpy as np

from . import arm_format as af
from .arm_qc import measure_valid_span
from .episode_format import package_fingerprint
from .export_lerobot import (CHUNKS_SIZE, CODEBASE_VERSION, DATA_FILE_SIZE_MB, DATA_PATH, EPISODES_PATH,
                             VIDEO_FILE_SIZE_MB, VIDEO_PATH, ExportError, _require_pyarrow, _stats)

TICKS_PER_REV = 4096


def _joint_cal(ep: af.ArmEpisode) -> dict[str, dict]:
    return {j["name"]: j for j in (ep.calibration or {}).get("joints", [])}


def episode_frames(ep: af.ArmEpisode, *, apply_sync_correction: bool = True, allow_screen_method: bool = False) -> dict:
    span = measure_valid_span(ep)
    primary = ep.manifest.primary_camera()
    frames = ep.tables.get(f"{primary}_frames")
    if span["start_ns"] is None or frames is None:
        raise ExportError(f"episode {ep.manifest.episode_id} has no common time span")
    keep = np.nonzero((frames.t_ns >= span["start_ns"]) & (frames.t_ns <= span["end_ns"]))[0]
    if keep.size < 2:
        raise ExportError(f"episode {ep.manifest.episode_id} has fewer than 2 usable frames")
    first, last = int(keep[0]), int(keep[-1])
    frame_ns = frames.t_ns[first:last + 1]

    offsets = {c: (v or {}).get("offset_ms")
               for c, v in (ep.manifest.sync_measured.get("cameras") or {}).items()}
    sm = ep.manifest.sync_measured
    # 只有绝对基准（LED）测得的偏差才拿来修正：屏幕法的偏差含屏幕自身的显示延迟（未测），直接修正会多修
    absolute = bool(sm.get("absolute"))
    use = apply_sync_correction and sm.get("usable") and (absolute or allow_screen_method)
    correction_ms = offsets.get(primary) if use else None
    # 帧真实拍摄时刻 = 时间戳 − 实测偏差；关节数据按这个时刻取值
    t_query = frame_ns.astype(np.float64) - (correction_ms or 0.0) * 1e6

    table = ep.tables["joints"]
    cal = _joint_cal(ep)
    names = ep.manifest.joint_names
    mask = int((ep.calibration or {}).get("load_mask", 0x3FF))
    t_joint = table.t_ns.astype(np.float64)
    order = np.argsort(t_joint, kind="stable")
    t_joint = t_joint[order]
    state = np.empty((t_query.size, len(names)), dtype=np.float64)
    load = np.empty_like(state)
    temp = np.empty_like(state)
    for i, n in enumerate(names):
        c = cal.get(n, {})
        sign = -1.0 if c.get("invert") else 1.0
        ticks = np.interp(t_query, t_joint, table.columns[f"{n}_pos"][order])
        state[:, i] = sign * (ticks - float(c.get("zero_ticks", 2048))) * 2.0 * np.pi / float(
            (ep.calibration or {}).get("ticks_per_rev", TICKS_PER_REV))
        load[:, i] = np.interp(t_query, t_joint, (table.int_exact[f"{n}_load"][order] & mask).astype(np.float64))
        temp[:, i] = np.interp(t_query, t_joint, table.columns[f"{n}_temp"][order])
    action = np.concatenate([state[1:], state[-1:]], axis=0)
    cmd_joints = []
    for i, n in enumerate(names):                      # 有命令列的关节（夹爪）：action 用录下的命令，不用“下一帧位置”
        goal = table.columns.get(af.goal_column(n))
        if goal is not None and (goal >= 0).any():
            c, ok = cal.get(n, {}), (goal >= 0)[order]
            sign = -1.0 if c.get("invert") else 1.0
            ticks = np.interp(t_query, t_joint[ok], goal[order][ok])
            action[:, i] = sign * (ticks - float(c.get("zero_ticks", 2048))) * 2.0 * np.pi / float(
                (ep.calibration or {}).get("ticks_per_rev", TICKS_PER_REV))
            cmd_joints.append(n)
    current = None
    if all(af.current_column(n) in table.columns for n in names):
        current = np.stack([np.interp(t_query, t_joint, table.int_exact[af.current_column(n)][order]
                                      .astype(np.float64)) for n in names], axis=1)
    out = {
        "observation.state": state.astype(np.float32), "observation.joint_load": load.astype(np.float32),
        "observation.joint_temp": temp.astype(np.float32), "action": action.astype(np.float32),
        "command_joints": cmd_joints,
        "observation.t_ns": frame_ns.astype(np.int64), "length": int(t_query.size),
        "first_frame": first, "last_frame": last, "sync_correction_ms": correction_ms,
        "start_ns": int(frame_ns[0]),
    }
    if current is not None:
        out["observation.joint_current"] = current.astype(np.float32)
    force = ep.tables.get("force")
    if force is not None and force.row_count >= 2:
        fo = np.argsort(force.t_ns, kind="stable")
        out["observation.gripper_force"] = np.interp(
            t_query, force.t_ns[fo].astype(np.float64), force.columns["force_n"][fo]).astype(np.float32)[:, None]
    return out


def _video_info(ep: af.ArmEpisode, cam: str) -> dict:
    v = ep.videos[cam]
    return {"video.fps": float(ep.manifest.cameras[cam].get("fps") or v.fps), "video.height": v.height,
            "video.width": v.width, "video.channels": 3, "video.codec": v.codec, "video.pix_fmt": "yuv420p",
            "video.is_depth_map": False, "has_audio": False}


def export_lerobot_arm(*, out_dir: Path, episodes: list[dict], robot_type: Optional[str] = None,
                       raw_dir: Optional[Path] = None, include_replays: bool = False,
                       apply_sync_correction: bool = True, allow_screen_method: bool = False) -> dict:
    """`episodes` 每项至少有 storage_dir；可选 qc_report_digest。默认不导出重放记录（mode = replay）。"""
    pa, pq = _require_pyarrow()
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "meta").mkdir(parents=True)

    loaded = []
    for rec in episodes:
        ep = af.load_arm_episode(rec["storage_dir"])
        if ep.manifest.mode == "replay" and not include_replays:
            continue
        loaded.append((rec, ep))
    if not loaded:
        raise ExportError("no episodes to export")
    ref = loaded[0][1]
    cams = list(ref.manifest.cameras)
    primary = ref.manifest.primary_camera()
    fps = int(ref.manifest.cameras[primary]["fps"])
    names = ref.manifest.joint_names
    for rec, ep in loaded[1:]:
        if list(ep.manifest.cameras) != cams or ep.manifest.joint_names != names or \
                int(ep.manifest.cameras[primary]["fps"]) != fps:
            raise ExportError(f"episode {ep.manifest.episode_id} 的关节或相机配置与这批不一致")
        if any((ep.videos[c].width, ep.videos[c].height) != (ref.videos[c].width, ref.videos[c].height)
               for c in cams):
            raise ExportError(f"episode {ep.manifest.episode_id} 的画面尺寸与这批不一致")

    frames_all = [(rec, ep, episode_frames(ep, apply_sync_correction=apply_sync_correction,
                                                         allow_screen_method=allow_screen_method))
                  for rec, ep in loaded]
    with_force = all("observation.gripper_force" in f for _, _, f in frames_all)
    vector = {"observation.state": names, "observation.joint_load": names, "observation.joint_temp": names,
              "action": names}
    if all("observation.joint_current" in f for _, _, f in frames_all):
        vector["observation.joint_current"] = names
    if with_force:
        vector["observation.gripper_force"] = ["force_n"]
    scalar = {"observation.t_ns": "int64", "timestamp": "float32", "frame_index": "int64", "episode_index": "int64",
              "index": "int64", "task_index": "int64"}

    tasks: dict[str, int] = {}
    for _, ep, _ in frames_all:
        tasks.setdefault(ep.manifest.instruction, len(tasks))

    schema = pa.schema([pa.field(n, pa.list_(pa.float32(), len(c))) for n, c in vector.items()]
                       + [pa.field(n, pa.float32() if d == "float32" else pa.int64()) for n, d in scalar.items()])
    bytes_per_row = sum(len(c) for c in vector.values()) * 4 + 4 + 8 * 5
    episode_rows, items, prov, calibrations = [], [], [], {}
    all_columns: dict[str, list] = {n: [] for n in list(vector) + list(scalar)}
    global_index, data_chunk, data_file, data_bytes = 0, 0, 0, 0
    writer = None

    def open_writer():
        p = out_dir / DATA_PATH.format(chunk_index=data_chunk, file_index=data_file)
        p.parent.mkdir(parents=True, exist_ok=True)
        return pq.ParquetWriter(p, schema, compression="snappy", use_dictionary=True)

    try:
        for episode_index, (rec, ep, fr) in enumerate(frames_all):
            length = fr["length"]
            if writer is not None and data_bytes + length * bytes_per_row > DATA_FILE_SIZE_MB * 1024 * 1024:
                writer.close()
                writer, data_bytes = None, 0
                data_file += 1
                if data_file >= CHUNKS_SIZE:
                    data_chunk, data_file = data_chunk + 1, 0
            if writer is None:
                writer = open_writer()
            frame_index = np.arange(length, dtype=np.int64)
            columns = {**{n: fr[n] for n in vector}, "observation.t_ns": fr["observation.t_ns"],
                       "timestamp": (frame_index / fps).astype(np.float32), "frame_index": frame_index,
                       "episode_index": np.full(length, episode_index, dtype=np.int64),
                       "index": np.arange(global_index, global_index + length, dtype=np.int64),
                       "task_index": np.full(length, tasks[ep.manifest.instruction], dtype=np.int64)}
            arrays = []
            for f_ in schema:
                v = columns[f_.name]
                if f_.name in vector:
                    arrays.append(pa.FixedSizeListArray.from_arrays(pa.array(v.reshape(-1), type=pa.float32()),
                                                                    v.shape[1]))
                else:
                    arrays.append(pa.array(v, type=f_.type))
            writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
            data_bytes += length * bytes_per_row
            for n, v in columns.items():
                all_columns[n].append(v)

            row = {"episode_index": episode_index, "tasks": [ep.manifest.instruction], "length": length,
                   "data/chunk_index": data_chunk, "data/file_index": data_file,
                   "dataset_from_index": global_index, "dataset_to_index": global_index + length,
                   "meta/episodes/chunk_index": 0, "meta/episodes/file_index": 0}
            video_chunk, video_file = divmod(episode_index, CHUNKS_SIZE)
            for cam in cams:
                dst = out_dir / VIDEO_PATH.format(video_key=f"observation.images.{cam}", chunk_index=video_chunk,
                                                  file_index=video_file)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ep.root / f"{cam}.mp4", dst)
                cam_frames = ep.tables[f"{cam}_frames"]
                # 视频从自己的第 0 帧起算；导出的第一帧对应该相机时间线上的哪一刻，就是 from_timestamp
                first_t = fr["start_ns"]
                offset_s = (first_t - int(cam_frames.t_ns[0])) / 1e9
                cam_fps = float(ep.manifest.cameras[cam].get("fps") or fps)
                row[f"videos/observation.images.{cam}/chunk_index"] = video_chunk
                row[f"videos/observation.images.{cam}/file_index"] = video_file
                row[f"videos/observation.images.{cam}/from_timestamp"] = max(0.0, offset_s)
                row[f"videos/observation.images.{cam}/to_timestamp"] = max(0.0, offset_s) + length / fps
                del cam_fps
            if raw_dir is not None:
                for name in [af.MANIFEST_NAME, *ep.manifest.files]:
                    if name.endswith(".mp4") or not (ep.root / name).is_file():
                        continue
                    target = Path(raw_dir) / ep.manifest.episode_id / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(ep.root / name, target)
            for n, v in columns.items():
                for stat, numbers in _stats(v).items():
                    row[f"stats/{n}/{stat}"] = numbers
            episode_rows.append(row)
            global_index += length

            m = ep.manifest
            if ep.calibration is not None:
                calibrations.setdefault(m.calibration_id, ep.calibration)
            prov.append(json.dumps({
                "episode_index": episode_index, "episode_id": m.episode_id, "schema_version": m.schema_version,
                "module_id": m.module_id, "device_model": m.device_model, "software_version": m.software_version,
                "operator_id": m.operator_id, "scene_type": m.scene_type, "started_at": m.started_at,
                "calibration_id": m.calibration_id, "instruction": m.instruction, "agent": m.agent, "mode": m.mode,
                "replay_of": m.replay_of, "sync_measured": m.sync_measured,
                "sync_correction_applied_ms": fr["sync_correction_ms"],
                "sync_method": (m.sync_measured or {}).get("method"),
                "command_joints": fr["command_joints"], "recording": m.recording,
                "consent_version": m.consent_version, "privacy": m.privacy,
                "package_fingerprint": package_fingerprint(m), "qc_report_digest": rec.get("qc_report_digest"),
                "source_frames": [fr["first_frame"], fr["last_frame"]],
            }, ensure_ascii=False))
            items.append({"episode_index": episode_index, "episode_id": m.episode_id, "length": length})
    finally:
        if writer is not None:
            writer.close()

    ep_path = out_dir / EPISODES_PATH.format(chunk_index=0, file_index=0)
    ep_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(episode_rows), ep_path, compression="snappy")

    pandas_meta = {"index_columns": ["task"],
                   "column_indexes": [{"name": None, "field_name": None, "pandas_type": "unicode",
                                       "numpy_type": "object", "metadata": {"encoding": "UTF-8"}}],
                   "columns": [{"name": "task_index", "field_name": "task_index", "pandas_type": "int64",
                                "numpy_type": "int64", "metadata": None},
                               {"name": "task", "field_name": "task", "pandas_type": "unicode",
                                "numpy_type": "object", "metadata": None}],
                   "creator": {"library": "pyarrow", "version": pa.__version__}, "pandas_version": "2.2.0"}
    ordered = sorted(tasks.items(), key=lambda kv: kv[1])
    tt = pa.table({"task_index": pa.array([i for _, i in ordered], type=pa.int64()),
                   "task": pa.array([t for t, _ in ordered])})
    pq.write_table(tt.replace_schema_metadata({"pandas": json.dumps(pandas_meta)}), out_dir / "meta" / "tasks.parquet")
    stats = {n: _stats(np.concatenate(parts)) for n, parts in all_columns.items()}
    (out_dir / "meta" / "stats.json").write_text(json.dumps(stats, indent=4), encoding="utf-8")

    features = {n: {"dtype": "float32", "shape": [len(c)], "names": c} for n, c in vector.items()}
    for cam in cams:
        v = ref.videos[cam]
        features[f"observation.images.{cam}"] = {
            "dtype": "video", "shape": [v.height, v.width, 3], "names": ["height", "width", "channels"],
            "info": _video_info(ref, cam)}
    for n, d in scalar.items():
        features[n] = {"dtype": d, "shape": [1], "names": None}
    info = {"codebase_version": CODEBASE_VERSION, "robot_type": robot_type or ref.manifest.device_model,
            "total_episodes": len(frames_all), "total_frames": global_index, "total_tasks": len(tasks),
            "chunks_size": CHUNKS_SIZE, "data_files_size_in_mb": DATA_FILE_SIZE_MB,
            "video_files_size_in_mb": VIDEO_FILE_SIZE_MB, "fps": fps, "splits": {"train": f"0:{len(frames_all)}"},
            "data_path": DATA_PATH, "video_path": VIDEO_PATH, "features": features}
    (out_dir / "meta" / "info.json").write_text(json.dumps(info, indent=4, ensure_ascii=False), encoding="utf-8")

    rwc = out_dir / "meta" / "rwc"
    (rwc / "calibration").mkdir(parents=True)
    (rwc / "episodes_provenance.jsonl").write_text("\n".join(prov) + "\n", encoding="utf-8")
    for cid, payload in calibrations.items():
        (rwc / "calibration" / f"{cid}.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                                                         encoding="utf-8")
    return {"total_episodes": len(frames_all), "total_frames": global_index, "fps": fps,
            "total_duration_s": global_index / fps, "total_tasks": len(tasks), "items": items,
            "with_force": with_force}
