"""臂台架采集包 `rwc-arm-episode/0.1` 的唯一解析入口。

与夹爪的 `rwc-episode/0.1`（episode_format.py）并列，采用同样的约定：manifest.json 列出每个文件的
sha256 和大小；表格是带 `t_ns`（int64 纳秒）的 CSV；视频是 MP4 加一张逐帧时间戳表；标定是 calibration.json。
通用的表读取、校验和、文件名规则直接复用 episode_format 里的实现。

目录内容：
- manifest.json
- joints.csv          t_ns, <关节名>_pos, <关节名>_load, <关节名>_temp, …（原始寄存器值，整数）
- <相机名>.mp4、<相机名>_frames.csv（frame_index, t_ns）——相机名取自 manifest.cameras（wrist、overview）
- force.csv           可选：t_ns, raw, force_n（夹爪力传感器）
- events.json         事件列表：关扭矩、开扭矩、示教开始/结束、重放开始/结束、agent 指令……
- calibration.json    关节零位、相机内参、力传感器增益；calibration_id 是其余内容规范化 JSON 的 sha256 前 12 位

所有 t_ns 来自同一个台架时钟（主机单调时钟）。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

from .episode_format import (FormatError, FormatIssue, StreamSpec, Table, _read_table, _SAFE_ID, _SHA256,
                             is_safe_filename, sha256_file)
from .mp4probe import Mp4Error, VideoInfo, probe_mp4

ARM_SCHEMA_VERSION = "rwc-arm-episode/0.1"
SUPPORTED_ARM_SCHEMA_VERSIONS = {ARM_SCHEMA_VERSION}
MANIFEST_NAME = "manifest.json"
CALIBRATION_NAME = "calibration.json"
JOINTS_NAME = "joints.csv"
FORCE_NAME = "force.csv"
EVENTS_NAME = "events.json"
JOINT_FIELDS = ("pos", "load", "temp")
MODES = ("teach", "replay")
REQUIRED_MANIFEST_FIELDS = (
    "schema_version", "episode_id", "task_id", "instruction", "agent", "module_id", "device_model",
    "software_version", "operator_id", "scene_type", "started_at", "duration_s", "mode", "joints", "cameras",
    "calibration_id", "files", "consent_version", "privacy",
)


def joint_columns(name: str) -> tuple[str, str, str]:
    return tuple(f"{name}_{f}" for f in JOINT_FIELDS)        # type: ignore[return-value]


def current_column(name: str) -> str:
    """舵机电流寄存器的原始值（可选列；旧采集包没有）。"""
    return f"{name}_cur"


def goal_column(name: str) -> str:
    """这一路发给舵机的目标位置命令（刻度；可选列；没有命令的行是 -1）。"""
    return f"{name}_goal"


def joints_spec(names: list[str]) -> StreamSpec:
    cols = ["t_ns"] + [c for n in names for c in joint_columns(n)]
    extra = tuple(current_column(n) for n in names) + tuple(goal_column(n) for n in names)
    return StreamSpec("joints", JOINTS_NAME, tuple(cols), int_columns=tuple(cols[1:]) + extra,
                      optional_columns=("bus_read_us",) + extra)


def camera_spec(name: str) -> StreamSpec:
    return StreamSpec(f"{name}_frames", f"{name}_frames.csv", ("frame_index", "t_ns"), int_columns=("frame_index",))


FORCE_SPEC = StreamSpec("force", FORCE_NAME, ("t_ns", "raw", "force_n"), int_columns=("raw",), required=False)


@dataclass
class ArmManifest:
    raw: dict
    schema_version: str
    episode_id: str
    task_id: str
    instruction: str                 # agent 给操作者的指令，同时就是这一条的任务标签
    agent: dict                      # {model_id, instruction_id, ...}
    module_id: str
    device_model: str
    software_version: str
    operator_id: str
    scene_type: str
    started_at: str
    duration_s: float
    mode: str
    joints: list[dict]               # [{name, servo_id, kind}]，顺序即关节顺序
    cameras: dict[str, dict]         # 名字 → {fps, width, height, primary}
    calibration_id: str
    files: dict[str, dict]
    consent_version: str
    privacy: dict
    sync_measured: dict              # 实测同步误差；没测过就是空字典，不填默认值
    recording: dict                  # 录制过程的实测统计：总线读耗时、读失败数、相机丢帧……
    replay_of: Optional[str] = None
    issues: list[FormatIssue] = field(default_factory=list)

    @property
    def joint_names(self) -> list[str]:
        return [j["name"] for j in self.joints]

    def primary_camera(self) -> Optional[str]:
        for name, c in self.cameras.items():
            if c.get("primary"):
                return name
        return next(iter(self.cameras), None)


@dataclass
class ArmEpisode:
    root: Path
    manifest: ArmManifest
    tables: dict[str, Table]
    videos: dict[str, VideoInfo]
    calibration: Optional[dict]
    events: list[dict]
    issues: list[FormatIssue]


def expected_filenames(joint_names: list[str], camera_names: list[str]) -> list[str]:
    out = [JOINTS_NAME, CALIBRATION_NAME, EVENTS_NAME]
    for c in camera_names:
        out += [f"{c}.mp4", f"{c}_frames.csv"]
    return out


def parse_manifest(data: bytes | str | dict) -> ArmManifest:
    if isinstance(data, (bytes, str)):
        try:
            raw = json.loads(data)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise FormatError(f"manifest is not valid JSON: {exc}") from exc
    else:
        raw = data
    if not isinstance(raw, dict):
        raise FormatError("manifest must be a JSON object")
    version = raw.get("schema_version")
    if version not in SUPPORTED_ARM_SCHEMA_VERSIONS:
        raise FormatError(f"unsupported schema_version: {version!r}")

    issues: list[FormatIssue] = []
    for name in REQUIRED_MANIFEST_FIELDS:
        if name in ("consent_version", "instruction"):
            continue                           # 单独判定
        if raw.get(name) in (None, "", {}, []):
            issues.append(FormatIssue("manifest_field_missing", f"manifest 缺少字段 {name}"))
    for id_field in ("episode_id", "task_id"):
        value = raw.get(id_field)
        if value is not None and not (isinstance(value, str) and _SAFE_ID.match(value)):
            raise FormatError(f"{id_field} must be a short identifier string")

    instruction = raw.get("instruction") if isinstance(raw.get("instruction"), str) else ""
    if not instruction.strip():
        issues.append(FormatIssue("instruction_missing", "manifest.instruction 为空：这一条没有任务标签"))
    consent = raw.get("consent_version") if isinstance(raw.get("consent_version"), str) else ""
    if not consent:
        issues.append(FormatIssue("consent_missing", "manifest.consent_version 为空"))
    mode = raw.get("mode")
    if mode not in MODES:
        issues.append(FormatIssue("manifest_field_invalid", f"mode 必须是 {MODES}"))

    files: dict[str, dict] = {}
    for filename, meta in (raw.get("files") if isinstance(raw.get("files"), dict) else {}).items():
        if not is_safe_filename(filename) or filename == MANIFEST_NAME:
            raise FormatError(f"unsafe file name in manifest: {filename!r}")
        sha = (meta or {}).get("sha256") if isinstance(meta, dict) else None
        if not (isinstance(sha, str) and _SHA256.match(sha)):
            raise FormatError(f"file {filename!r} has no valid sha256 in manifest")
        size = meta.get("size_bytes")
        files[filename] = {"sha256": sha, "size_bytes": int(size) if isinstance(size, int) and size >= 0 else None}

    joints = [j for j in (raw.get("joints") if isinstance(raw.get("joints"), list) else [])
              if isinstance(j, dict) and isinstance(j.get("name"), str)]
    cameras = {k: v for k, v in (raw.get("cameras") if isinstance(raw.get("cameras"), dict) else {}).items()
               if isinstance(v, dict)}
    for filename in expected_filenames([j["name"] for j in joints], list(cameras)):
        if filename not in files:
            issues.append(FormatIssue("file_not_listed", f"manifest.files 里没有 {filename}"))
    try:
        duration = float(raw.get("duration_s") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
        issues.append(FormatIssue("manifest_field_invalid", "duration_s 不是数字"))

    def text(name: str) -> str:
        v = raw.get(name)
        return v if isinstance(v, str) else ("" if v is None else str(v))

    def mapping(name: str) -> dict:
        v = raw.get(name)
        return v if isinstance(v, dict) else {}

    return ArmManifest(
        raw=raw, schema_version=version, episode_id=text("episode_id"), task_id=text("task_id"),
        instruction=instruction, agent=mapping("agent"), module_id=text("module_id"),
        device_model=text("device_model"), software_version=text("software_version"),
        operator_id=text("operator_id"), scene_type=text("scene_type"), started_at=text("started_at"),
        duration_s=duration, mode=text("mode"), joints=joints, cameras=cameras,
        calibration_id=text("calibration_id"), files=files, consent_version=consent, privacy=mapping("privacy"),
        sync_measured=mapping("sync_measured"), recording=mapping("recording"),
        replay_of=raw.get("replay_of") if isinstance(raw.get("replay_of"), str) else None, issues=issues,
    )


def load_arm_episode(root: str | Path, *, verify_checksums: bool = False) -> ArmEpisode:
    root = Path(root)
    path = root / MANIFEST_NAME
    if not path.is_file():
        raise FormatError("manifest.json not found")
    manifest = parse_manifest(path.read_bytes())
    issues = list(manifest.issues)

    for filename, meta in manifest.files.items():
        p = root / filename
        if not p.is_file():
            issues.append(FormatIssue("file_missing", f"manifest 列出的文件 {filename} 不存在"))
            continue
        if meta["size_bytes"] is not None and p.stat().st_size != meta["size_bytes"]:
            issues.append(FormatIssue("size_mismatch", f"{filename} 大小与 manifest 不符"))
        if verify_checksums and sha256_file(p) != meta["sha256"]:
            issues.append(FormatIssue("checksum_mismatch", f"{filename} 的 sha256 与 manifest 不符"))

    tables: dict[str, Table] = {}
    specs = [joints_spec(manifest.joint_names)] + [camera_spec(c) for c in manifest.cameras] + [FORCE_SPEC]
    for spec in specs:
        p = root / spec.filename
        if not p.is_file():
            if spec.required and spec.filename not in manifest.files:
                issues.append(FormatIssue("file_missing", f"缺少 {spec.filename}", spec.name))
            continue
        table = _read_table(p, spec, issues)
        if table is not None:
            tables[spec.name] = table

    videos: dict[str, VideoInfo] = {}
    for cam in manifest.cameras:
        p = root / f"{cam}.mp4"
        if p.is_file():
            try:
                videos[cam] = probe_mp4(p)
            except Mp4Error as exc:
                issues.append(FormatIssue("video_unreadable", f"{cam}.mp4 不是可识别的 MP4：{exc}", cam))
        elif f"{cam}.mp4" not in manifest.files:
            issues.append(FormatIssue("file_missing", f"缺少 {cam}.mp4", cam))

    calibration: Optional[dict] = None
    cp = root / CALIBRATION_NAME
    if cp.is_file():
        try:
            loaded = json.loads(cp.read_bytes())
            calibration = loaded if isinstance(loaded, dict) else None
        except (json.JSONDecodeError, UnicodeDecodeError):
            calibration = None
        if calibration is None:
            issues.append(FormatIssue("calibration_unreadable", "calibration.json 不是合法的 JSON 对象"))
        else:
            absent = [k for k in ("calibration_id", "joints", "cameras") if k not in calibration]
            if absent:
                issues.append(FormatIssue("calibration_incomplete", f"calibration.json 缺少 {absent}"))
    elif CALIBRATION_NAME not in manifest.files:
        issues.append(FormatIssue("file_missing", f"缺少 {CALIBRATION_NAME}"))

    events: list[dict] = []
    ep_path = root / EVENTS_NAME
    if ep_path.is_file():
        try:
            loaded = json.loads(ep_path.read_bytes())
            events = [e for e in loaded if isinstance(e, dict)] if isinstance(loaded, list) else []
        except (json.JSONDecodeError, UnicodeDecodeError):
            issues.append(FormatIssue("events_unreadable", "events.json 不是合法的 JSON 列表"))

    return ArmEpisode(root=root, manifest=manifest, tables=tables, videos=videos, calibration=calibration,
                      events=events, issues=issues)


def calibration_id_of(calibration: dict) -> str:
    """按定义重算 calibration_id：其余内容的规范化 JSON 的 sha256 前 12 位（不含 calibration_id 与 module_id）。"""
    body = {k: v for k, v in calibration.items() if k not in ("calibration_id", "module_id")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]


def arm_trajectory_fingerprint(ep: ArmEpisode, *, step_s: float = 0.1, quantum_ticks: float = 4.0) -> Optional[str]:
    """轨迹指纹：各关节读数按相对时间重采样、量化后求哈希，与绝对时间戳和文件字节无关。"""
    table = ep.tables.get("joints")
    if table is None or table.row_count < 3:
        return None
    t = (table.t_ns - table.t_ns[0]) / 1e9
    if t[-1] <= 0 or np.any(np.diff(t) <= 0):
        return None
    grid = np.arange(0.0, t[-1], step_s)
    h = hashlib.sha256()
    for name in ep.manifest.joint_names:
        values = np.interp(grid, t, table.columns[f"{name}_pos"])
        h.update(np.round(values / quantum_ticks).astype(np.int64).tobytes())
    return h.hexdigest()
