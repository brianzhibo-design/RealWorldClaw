"""采集包格式 `rwc-episode/0.1` 的唯一解析入口。

全系统（上传校验、质检、导出、合成脚本、CLI）都只通过本模块认识采集包。
格式变化时只改这里：
- 字段、文件名、列名在本文件顶部的常量里；
- `parse_manifest` 把 manifest.json 变成 `Manifest`；
- `load_episode` 把一个采集包目录读成 `Episode`（numpy 数组 + 视频容器信息）。

格式说明见 `docs/specs/rwc-episode-format.zh.md`；本文件按 2026-12-08 版的采集包规格第 6 节实现，两者不一致时以本文件为准：
- 所有 `t_ns` 都在手机单调时钟上；传感板数据由 `t_ns = a × t_mcu_us × 1000 + b` 换算而来，
  `a`、`b` 和残差在 manifest 的 `sync` 键里，原始的 `t_mcu_us` 作为附加列保留；
- 规格只在行尾加列，所以这里一律按列名读取，多出来的列不影响解析；
- `quality.json`、`phone_imu.csv`、`pose_camera_raw.csv`、`depth/`、`servo.csv` 是可选文件，缺少不算错。
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np

from .mp4probe import Mp4Error, VideoInfo, probe_mp4

SCHEMA_VERSION = "rwc-episode/0.1"
SUPPORTED_SCHEMA_VERSIONS = {SCHEMA_VERSION}

MANIFEST_NAME = "manifest.json"
CALIBRATION_NAME = "calibration.json"
VIDEO_STREAM = "wrist_video"
FRAMES_STREAM = "wrist_frames"

# 位姿跟踪状态：0 不可用，1 受限，2 正常（对应 ARKit 的三种状态）
TRACKING_OK = 2
QUALITY_NAME = "quality.json"
PHONE_IMU_STREAM = "phone_imu"


@dataclass(frozen=True)
class StreamSpec:
    name: str
    filename: str
    columns: tuple[str, ...]
    time_column: str = "t_ns"
    int_columns: tuple[str, ...] = ()
    text_columns: tuple[str, ...] = ()
    optional_columns: tuple[str, ...] = ()      # 有就读、没有不报错（例如规格后加的列）
    required: bool = True


# 各路表格数据：名字 → 文件名与列（列顺序即 CSV 表头顺序）
TABLE_STREAMS: dict[str, StreamSpec] = {
    FRAMES_STREAM: StreamSpec(FRAMES_STREAM, "wrist_frames.csv", ("frame_index", "t_ns"),
                              int_columns=("frame_index", "exposure_ns"),
                              optional_columns=("exposure_ns", "fx", "fy", "cx", "cy")),
    "pose": StreamSpec("pose", "pose.csv", ("t_ns", "px", "py", "pz", "qx", "qy", "qz", "qw", "tracking_state"),
                       int_columns=("tracking_state",)),
    "gripper": StreamSpec("gripper", "gripper.csv", ("t_ns", "width_mm", "encoder_raw"),
                          int_columns=("encoder_raw", "t_mcu_us"), optional_columns=("t_mcu_us",)),
    "force": StreamSpec("force", "force.csv", ("t_ns", "f_left_n", "f_right_n"),
                        int_columns=("raw_left", "raw_right", "t_mcu_us"),
                        optional_columns=("raw_left", "raw_right", "t_mcu_us")),
    "imu": StreamSpec("imu", "imu.csv", ("t_ns", "ax", "ay", "az", "gx", "gy", "gz"),
                      int_columns=("t_mcu_us",), optional_columns=("t_mcu_us",)),
    # 同步灯事件：传感板点亮 / 熄灭 LED 的时刻。led 取 A 或 B；state 1 = 亮，0 = 灭；
    # seq 是闪烁序号（开头的编码段为 0–15，之后每秒加 1）。
    "sync": StreamSpec("sync", "sync.csv", ("t_ns", "t_mcu_us", "led", "state", "seq"),
                       int_columns=("t_mcu_us", "state", "seq"), text_columns=("led",)),
    # 手机自带的惯性数据（可选）：与视频、位姿同在手机时钟上，用来独立复核手机与传感板的对时
    PHONE_IMU_STREAM: StreamSpec(PHONE_IMU_STREAM, "phone_imu.csv", ("t_ns", "ax", "ay", "az", "gx", "gy", "gz"),
                                 required=False),
}
VIDEO_FILENAME = "wrist.mp4"
# 经传感板时钟换算而来的数据路（带 t_mcu_us 列）
BOARD_STREAMS = ("gripper", "force", "imu")
# calibration.json 里平台用得到、必须存在的键
REQUIRED_CALIBRATION_KEYS = ("calibration_id", "device_id", "width_lut", "force_gain", "force_offset", "T_G_C",
                             "camera")

# 带固定采样率、需要做频率检查的数据路（名字 → manifest 里 streams 的键）
RATE_STREAMS = (FRAMES_STREAM, "pose", "gripper", "force", "imu")

REQUIRED_MANIFEST_FIELDS = (
    "schema_version", "episode_id", "task_id", "device_id", "device_model", "firmware_version",
    "app_version", "operator_id", "scene_type", "started_at", "duration_s", "streams",
    "calibration_id", "files", "consent_version", "privacy",
)

_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_MAX_PATH_DEPTH = 2             # 允许一层子目录，例如 depth/000000.png
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class FormatError(ValueError):
    """采集包无法解析（不是合法的 manifest，或版本不支持）。"""


@dataclass
class FormatIssue:
    """解析时发现、但不妨碍继续读取的问题；由质检决定严重程度。"""

    code: str
    message: str
    stream: Optional[str] = None

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "stream": self.stream}


@dataclass
class Manifest:
    raw: dict
    schema_version: str
    episode_id: str
    task_id: str
    device_id: str
    device_model: str
    firmware_version: str
    app_version: str
    operator_id: str
    scene_type: str
    started_at: str
    duration_s: float
    calibration_id: str
    streams: dict[str, dict]
    files: dict[str, dict]          # 文件名 → {"sha256": ..., "size_bytes": ...}
    consent_version: str
    privacy: dict
    sync: dict                      # 手机时钟 ↔ 传感板时钟的拟合：a、b、残差、三种方法各自的估计
    mode: str                       # handheld / robot_replay / teleop
    phone: dict
    issues: list[FormatIssue] = field(default_factory=list)

    def declared_rate_hz(self, stream: str) -> Optional[float]:
        value = (self.streams.get(stream) or {}).get("rate_hz")
        return float(value) if isinstance(value, (int, float)) and value > 0 else None


@dataclass
class Table:
    """一路表格数据。t_ns 是 int64 纳秒；数值列是 float64；文本列是字符串列表；int_exact 保留整数原值。"""

    name: str
    t_ns: np.ndarray
    columns: dict[str, np.ndarray]
    row_count: int
    text: dict[str, list] = field(default_factory=dict)
    int_exact: dict[str, np.ndarray] = field(default_factory=dict)


@dataclass
class Episode:
    root: Path
    manifest: Manifest
    tables: dict[str, Table]
    video: Optional[VideoInfo]
    calibration: Optional[dict]
    issues: list[FormatIssue]
    device_quality: Optional[dict] = None      # 采集端自带的 quality.json（可选）


def is_safe_filename(name: str) -> bool:
    """采集包内的文件路径：普通文件名，或带至多一层子目录的相对路径；不允许 `..`、绝对路径和隐藏文件。"""
    parts = name.split("/")
    return 0 < len(parts) <= _MAX_PATH_DEPTH and all(_SAFE_NAME.match(p) and ".." not in p for p in parts)


def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def expected_filenames() -> list[str]:
    """一个完整采集包里除 manifest 之外必须有的文件。"""
    return [VIDEO_FILENAME] + [s.filename for s in TABLE_STREAMS.values() if s.required] + [CALIBRATION_NAME]


def parse_manifest(data: bytes | str | dict) -> Manifest:
    """解析 manifest。结构不可用时抛 FormatError；字段缺失等问题记在 `issues` 里。"""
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
    if version not in SUPPORTED_SCHEMA_VERSIONS:
        raise FormatError(f"unsupported schema_version: {version!r} (supported: {sorted(SUPPORTED_SCHEMA_VERSIONS)})")

    issues: list[FormatIssue] = []
    for name in REQUIRED_MANIFEST_FIELDS:
        if name == "consent_version":
            continue                      # 同意书单独判定，见下方 consent_missing
        if raw.get(name) in (None, "", {}, []):
            issues.append(FormatIssue("manifest_field_missing", f"manifest 缺少字段 {name}"))

    for id_field in ("episode_id", "task_id", "device_id"):
        value = raw.get(id_field)
        if value is not None and not (isinstance(value, str) and _SAFE_ID.match(value)):
            raise FormatError(f"{id_field} must be a short identifier string")

    files_raw = raw.get("files") if isinstance(raw.get("files"), dict) else {}
    files: dict[str, dict] = {}
    for filename, meta in files_raw.items():
        if not is_safe_filename(filename) or filename == MANIFEST_NAME:
            raise FormatError(f"unsafe file name in manifest: {filename!r}")
        sha = (meta or {}).get("sha256") if isinstance(meta, dict) else None
        if not (isinstance(sha, str) and _SHA256.match(sha)):
            raise FormatError(f"file {filename!r} has no valid sha256 in manifest")
        size = meta.get("size_bytes")
        files[filename] = {"sha256": sha, "size_bytes": int(size) if isinstance(size, int) and size >= 0 else None}

    for filename in expected_filenames():
        if filename not in files:
            issues.append(FormatIssue("file_not_listed", f"manifest.files 里没有 {filename}"))

    streams = raw.get("streams") if isinstance(raw.get("streams"), dict) else {}
    for stream in (VIDEO_STREAM, "pose", "gripper", "force", "imu"):
        if not isinstance(streams.get(stream), dict):
            issues.append(FormatIssue("stream_not_described", f"manifest.streams 里没有 {stream}", stream))

    consent_version = raw.get("consent_version")
    if not (isinstance(consent_version, str) and consent_version):
        consent_version = ""
        issues.append(FormatIssue("consent_missing", "manifest.consent_version 为空"))
    privacy = raw.get("privacy") if isinstance(raw.get("privacy"), dict) else {}
    sync = raw.get("sync") if isinstance(raw.get("sync"), dict) else {}
    phone = raw.get("phone") if isinstance(raw.get("phone"), dict) else {}

    try:
        duration = float(raw.get("duration_s") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
        issues.append(FormatIssue("manifest_field_invalid", "duration_s 不是数字"))

    def text(name: str) -> str:
        value = raw.get(name)
        return value if isinstance(value, str) else ("" if value is None else str(value))

    return Manifest(
        raw=raw, schema_version=version, episode_id=text("episode_id"), task_id=text("task_id"),
        device_id=text("device_id"), device_model=text("device_model"), firmware_version=text("firmware_version"),
        app_version=text("app_version"), operator_id=text("operator_id"), scene_type=text("scene_type"),
        started_at=text("started_at"), duration_s=duration, calibration_id=text("calibration_id"),
        streams=streams, files=files, consent_version=consent_version, privacy=privacy, sync=sync,
        mode=text("mode") or "handheld", phone=phone, issues=issues,
    )


def _read_table(path: Path, spec: StreamSpec, issues: list[FormatIssue]) -> Optional[Table]:
    try:
        with path.open("r", newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if header is None:
                issues.append(FormatIssue("stream_empty", f"{spec.filename} 是空文件", spec.name))
                return None
            header = [h.strip() for h in header]
            missing = [c for c in spec.columns if c not in header]
            if missing:
                issues.append(FormatIssue("columns_missing", f"{spec.filename} 缺少列 {missing}", spec.name))
                return None
            wanted = list(spec.columns) + [c for c in spec.optional_columns if c in header]
            idx = {c: header.index(c) for c in wanted}
            int_cols = set(spec.int_columns) | {spec.time_column}
            text_cols = set(spec.text_columns)
            data: dict[str, list] = {c: [] for c in wanted}
            bad_rows = 0
            for row in reader:
                if not row:
                    continue
                try:
                    values = {}
                    for c in wanted:
                        cell = row[idx[c]].strip()
                        values[c] = cell if c in text_cols else int(cell) if c in int_cols else float(cell)
                except (ValueError, IndexError):
                    bad_rows += 1
                    continue
                for c, v in values.items():
                    data[c].append(v)
    except (OSError, UnicodeDecodeError) as exc:
        issues.append(FormatIssue("stream_unreadable", f"{spec.filename} 读不出来：{exc}", spec.name))
        return None

    if bad_rows:
        issues.append(FormatIssue("rows_unparseable", f"{spec.filename} 有 {bad_rows} 行无法解析", spec.name))
    t_ns = np.asarray(data[spec.time_column], dtype=np.int64)
    columns = {c: np.asarray(data[c], dtype=np.float64)
               for c in wanted if c != spec.time_column and c not in text_cols}
    for c, arr in columns.items():
        if arr.size and not np.all(np.isfinite(arr)):
            issues.append(FormatIssue("non_finite_values", f"{spec.filename} 的列 {c} 含 NaN 或无穷", spec.name))
    return Table(
        name=spec.name, t_ns=t_ns, columns=columns, row_count=int(t_ns.size),
        text={c: data[c] for c in wanted if c in text_cols},
        # 大整数（例如微秒计数）转成 float64 会丢精度，另存一份 int64
        int_exact={c: np.asarray(data[c], dtype=np.int64) for c in wanted if c in int_cols and c != spec.time_column},
    )


def load_episode(root: str | Path, *, verify_checksums: bool = False) -> Episode:
    """把采集包目录读进内存。目录里必须有 manifest.json。

    verify_checksums=True 时会重新计算每个文件的 sha256 并与 manifest 比对（上传端校验用；
    服务端在收文件时已经逐个校验过）。
    """
    root = Path(root)
    manifest_path = root / MANIFEST_NAME
    if not manifest_path.is_file():
        raise FormatError("manifest.json not found")
    manifest = parse_manifest(manifest_path.read_bytes())
    issues = list(manifest.issues)

    for filename, meta in manifest.files.items():
        path = root / filename
        if not path.is_file():
            issues.append(FormatIssue("file_missing", f"manifest 列出的文件 {filename} 不存在"))
            continue
        if meta["size_bytes"] is not None and path.stat().st_size != meta["size_bytes"]:
            issues.append(FormatIssue("size_mismatch", f"{filename} 大小与 manifest 不符"))
        if verify_checksums and sha256_file(path) != meta["sha256"]:
            issues.append(FormatIssue("checksum_mismatch", f"{filename} 的 sha256 与 manifest 不符"))

    tables: dict[str, Table] = {}
    for spec in TABLE_STREAMS.values():
        path = root / spec.filename
        if not path.is_file():
            if spec.filename in manifest.files or not spec.required:
                continue  # 已经报过 file_missing，或本来就是可选文件
            issues.append(FormatIssue("file_missing", f"缺少 {spec.filename}", spec.name))
            continue
        table = _read_table(path, spec, issues)
        if table is not None:
            tables[spec.name] = table

    video: Optional[VideoInfo] = None
    video_path = root / VIDEO_FILENAME
    if video_path.is_file():
        try:
            video = probe_mp4(video_path)
        except Mp4Error as exc:
            issues.append(FormatIssue("video_unreadable", f"{VIDEO_FILENAME} 不是可识别的 MP4：{exc}", VIDEO_STREAM))
    elif VIDEO_FILENAME not in manifest.files:
        issues.append(FormatIssue("file_missing", f"缺少 {VIDEO_FILENAME}", VIDEO_STREAM))

    calibration: Optional[dict] = None
    calibration_path = root / CALIBRATION_NAME
    if calibration_path.is_file():
        try:
            loaded = json.loads(calibration_path.read_bytes())
            calibration = loaded if isinstance(loaded, dict) else None
        except (json.JSONDecodeError, UnicodeDecodeError):
            calibration = None
        if calibration is None:
            issues.append(FormatIssue("calibration_unreadable", "calibration.json 不是合法的 JSON 对象"))
        else:
            absent = [k for k in REQUIRED_CALIBRATION_KEYS if k not in calibration]
            if absent:
                issues.append(FormatIssue("calibration_incomplete", f"calibration.json 缺少 {absent}"))
    elif CALIBRATION_NAME not in manifest.files:
        issues.append(FormatIssue("file_missing", f"缺少 {CALIBRATION_NAME}"))

    device_quality: Optional[dict] = None
    quality_path = root / QUALITY_NAME
    if quality_path.is_file():
        try:
            loaded = json.loads(quality_path.read_bytes())
            device_quality = loaded if isinstance(loaded, dict) else None
        except (json.JSONDecodeError, UnicodeDecodeError):
            device_quality = None
        if device_quality is None:
            issues.append(FormatIssue("quality_unreadable", "quality.json 不是合法的 JSON 对象"))

    return Episode(root=root, manifest=manifest, tables=tables, video=video, calibration=calibration, issues=issues,
                   device_quality=device_quality)


def package_fingerprint(manifest: Manifest) -> str:
    """整包指纹：对除 manifest 外所有文件的 (文件名, sha256) 排序后再求 sha256。

    同一批文件换一个 episode_id 重新打包，指纹不变。
    """
    h = hashlib.sha256()
    for filename in sorted(manifest.files):
        h.update(filename.encode())
        h.update(b"\0")
        h.update(manifest.files[filename]["sha256"].encode())
        h.update(b"\n")
    return h.hexdigest()


def trajectory_fingerprint(episode: Episode, *, step_s: float = 0.1, position_quantum_m: float = 0.001,
                           width_quantum_mm: float = 0.5) -> Optional[str]:
    """轨迹指纹：把位姿和夹爪开合按相对时间重采样、量化后求哈希。

    与绝对时间戳、文件字节无关，所以“改时间戳 / 重新导出 CSV / 换视频封装”的重复包也能认出来。
    对叠加了噪声的重复包无效（见计划文档）。
    """
    pose = episode.tables.get("pose")
    gripper = episode.tables.get("gripper")
    if pose is None or gripper is None or pose.row_count < 2 or gripper.row_count < 2:
        return None
    order = np.argsort(pose.t_ns, kind="stable")
    t = (pose.t_ns[order] - pose.t_ns[order][0]) / 1e9
    if t[-1] <= 0:
        return None
    grid = np.arange(0.0, t[-1], step_s)
    h = hashlib.sha256()
    for name in ("px", "py", "pz"):
        values = np.interp(grid, t, pose.columns[name][order])
        values = values - values[0]
        h.update(np.round(values / position_quantum_m).astype(np.int64).tobytes())
    g_order = np.argsort(gripper.t_ns, kind="stable")
    g_t = (gripper.t_ns[g_order] - pose.t_ns[order][0]) / 1e9
    width = np.interp(grid, g_t, gripper.columns["width_mm"][g_order])
    h.update(np.round(width / width_quantum_mm).astype(np.int64).tobytes())
    return h.hexdigest()


def finite_or_none(value: Any) -> Optional[float]:
    """把 numpy 标量变成可以进 JSON 的 float；NaN / 无穷变成 None。"""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None
