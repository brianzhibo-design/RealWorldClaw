"""采集包自动质检。

输入是 `episode_format.load_episode` 的结果加上平台侧上下文（任务、设备、重复命中），
输出一份可序列化的质检报告。规则本身不访问数据库。

判定：任何一项 fail → rejected；没有 fail 但有 warn → needs_review；否则 passed。
有效时长 = 各路数据都有覆盖的时间交集，只有判定为 passed 的采集包才会记入台账。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Optional

import numpy as np

from .episode_format import (
    BOARD_STREAMS,
    FRAMES_STREAM,
    PHONE_IMU_STREAM,
    RATE_STREAMS,
    TRACKING_OK,
    VIDEO_STREAM,
    Episode,
    finite_or_none,
)

RULES_VERSION = "qc-rules/0.2.0"

PASS, WARN, FAIL, SKIPPED = "pass", "warn", "fail", "skipped"
VERDICT_PASSED, VERDICT_REJECTED, VERDICT_REVIEW = "passed", "rejected", "needs_review"


@dataclass
class QCConfig:
    """质检阈值。默认值取自买家要求；任务可以在 requirements.qc 里逐项覆盖。"""

    video_min_width: int = 1920
    video_min_height: int = 1080
    min_rate_hz: dict = field(default_factory=lambda: {
        FRAMES_STREAM: 60.0, "pose": 60.0, "gripper": 100.0, "force": 100.0, "imu": 100.0,
    })
    rate_tolerance: float = 0.02          # 实测频率允许比要求低 2%
    gap_factor: float = 1.5               # 间隔超过标称周期的 1.5 倍算一次丢样
    drop_ratio_warn: float = 0.001        # 规格建议的掉帧合格线 0.1%
    drop_ratio_fail: float = 0.02
    max_gap_warn_ms: float = 50.0
    max_gap_fail_ms: float = 200.0
    sync_max_error_ms: float = 10.0       # 各路数据同步误差上限（买家要求）
    sync_review_error_ms: float = 15.0    # 超过上限但不超过此值 → 人工复核；再大直接拒收
    sync_residual_warn_ms: float = 2.0    # 时钟拟合残差（均方根）的建议合格线
    sync_residual_fail_ms: float = 5.0
    sync_disagreement_warn_ms: float = 5.0   # 三种对时方法互相之间的最大差，超过即“同步存疑”
    clock_fit_max_error_ms: float = 1.0   # t_ns 与 a × t_mcu_us × 1000 + b 的最大允许偏差
    sync_min_events: int = 3              # 至少要有这么多次同步灯点亮
    pose_max_jump_warn_mm: float = 20.0   # 相邻帧位置跳变
    device_quality_limits: dict = field(default_factory=lambda: {
        # 采集端 quality.json 里平台无法自行复算的指标：键 → (比较方式, 建议合格线)
        "pose_board_residual_mm": ("max", 5.0),
        "sync_disagreement_ms": ("max", 5.0),
        "sync_residual_ms_rms": ("max", 2.0),
        "width_visual_residual_mm": ("max", 1.0),
        "force_zero_drift_n": ("max", 0.1),
        "force_saturated_ratio": ("max", 0.01),
        "mcu_lost_samples": ("max", 0),
    })
    min_duration_s: float = 5.0
    max_duration_s: float = 900.0
    duration_mismatch_warn_s: float = 0.5
    coverage_min_ratio: float = 0.9       # 各路数据的时间交集至少占视频时长的 90%
    tracking_lost_warn: float = 0.01      # 规格建议：跟踪正常的帧占比 ≥ 99%
    tracking_lost_fail: float = 0.10

    @classmethod
    def from_overrides(cls, overrides: Optional[dict]) -> "QCConfig":
        config = cls()
        if not isinstance(overrides, dict):
            return config
        known = {f.name for f in fields(cls)}
        for key, value in overrides.items():
            if key not in known:
                continue
            if key == "min_rate_hz":
                if isinstance(value, dict):
                    config.min_rate_hz.update({k: float(v) for k, v in value.items() if k in config.min_rate_hz})
            elif key == "device_quality_limits":
                continue                  # 结构化配置，暂不开放按任务覆盖
            elif isinstance(value, (int, float)) and not isinstance(value, bool) \
                    and isinstance(getattr(config, key), (int, float)):
                setattr(config, key, type(getattr(config, key))(value))
        return config

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class QCContext:
    """平台侧事实：这个采集包声称属于谁、对应哪个任务和设备，以及查重结果。"""

    task: Optional[dict] = None
    device: Optional[dict] = None
    operator_id: Optional[str] = None
    duplicate_hits: list[dict] = field(default_factory=list)


@dataclass
class Check:
    id: str
    title: str
    status: str
    message: str = ""
    measured: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _ms(ns: float) -> float:
    return float(ns) / 1e6


def _check_completeness(ep: Episode) -> Check:
    problems = [i.to_dict() for i in ep.issues if i.code != "consent_missing"]
    if problems:
        return Check("completeness", "数据齐全", FAIL, f"发现 {len(problems)} 处缺失或损坏",
                     {"issues": problems})
    return Check("completeness", "数据齐全", PASS, "各路文件、列和元数据齐全",
                 {"streams": sorted(ep.tables), "has_video": ep.video is not None})


def _check_consent(ep: Episode) -> Check:
    title = "同意书与隐私"
    privacy = ep.manifest.privacy
    measured = {"consent_version": ep.manifest.consent_version or None, "privacy": privacy,
                "video_has_audio": bool(ep.video and ep.video.has_audio)}
    if not ep.manifest.consent_version:
        return Check("consent", title, FAIL, "没有同意书版本，数据不能交付", measured)
    if measured["video_has_audio"] or privacy.get("audio"):
        return Check("consent", title, FAIL, "视频带音轨（规格要求不录音）", measured)
    if privacy.get("location"):
        return Check("consent", title, FAIL, "采集包带位置信息（规格要求不采位置）", measured)
    if not privacy:
        return Check("consent", title, WARN, "没有隐私标记，需要人工确认", measured)
    if privacy.get("face_detected") and not privacy.get("face_blurred"):
        return Check("consent", title, WARN, "检出人脸但未打码，需要人工确认", measured)
    if privacy.get("screen_detected"):
        return Check("consent", title, WARN, "画面里检出屏幕，需要人工确认", measured)
    return Check("consent", title, PASS, "", measured)


def _check_consistency(ep: Episode, ctx: QCContext) -> Check:
    m = ep.manifest
    fails: list[str] = []
    warns: list[str] = []
    measured: dict[str, Any] = {"firmware_version": m.firmware_version, "calibration_id": m.calibration_id,
                                "mode": m.mode, "phone_tier": m.phone.get("tier")}
    if m.phone.get("tier") == "C":
        fails.append("C 级手机（30 Hz）的数据不进入对外交付的批次")
    if ctx.task is not None:
        if m.task_id != ctx.task["id"]:
            fails.append("manifest.task_id 与上传时声明的任务不一致")
        if ctx.task.get("scene_type") and m.scene_type != ctx.task["scene_type"]:
            fails.append(f"场景类型 {m.scene_type!r} 与任务要求 {ctx.task['scene_type']!r} 不一致")
        allowed = ctx.task.get("device_models") or []
        if allowed and m.device_model not in allowed:
            fails.append(f"设备型号 {m.device_model!r} 不在任务允许的型号内")
    if ctx.device is not None:
        if m.device_id != ctx.device["serial"]:
            fails.append("manifest.device_id 与登记设备的序列号不一致")
        if m.device_model != ctx.device["model"]:
            fails.append("manifest.device_model 与登记设备的型号不一致")
        # 相机外参每次开工都会重标，calibration_id 随之变化，所以这里只记录、不比对
        measured["registered_calibration_id"] = ctx.device.get("calibration_id")
        measured["registered_firmware_version"] = ctx.device.get("firmware_version")
    if ctx.operator_id is not None and m.operator_id != ctx.operator_id:
        fails.append("manifest.operator_id 不是上传者的采集员假名")
    if ep.calibration is not None:
        if ep.calibration.get("calibration_id") != m.calibration_id:
            fails.append("calibration.json 里的 calibration_id 与 manifest 不一致")
        if ep.calibration.get("device_id") not in (None, m.device_id):
            fails.append("calibration.json 是另一台设备的标定")
    if fails:
        return Check("consistency", "归属与元数据一致", FAIL, "；".join(fails + warns), measured)
    if warns:
        return Check("consistency", "归属与元数据一致", WARN, "；".join(warns), measured)
    return Check("consistency", "归属与元数据一致", PASS, "", measured)


def _check_monotonic(ep: Episode) -> Check:
    measured: dict[str, Any] = {}
    bad: list[str] = []
    for name in RATE_STREAMS:
        table = ep.tables.get(name)
        if table is None or table.row_count < 2:
            continue
        violations = int(np.count_nonzero(np.diff(table.t_ns) <= 0))
        measured[name] = violations
        if violations:
            bad.append(f"{name} 有 {violations} 处时间戳不递增")
    frames = ep.tables.get(FRAMES_STREAM)
    if frames is not None and frames.row_count:
        idx = frames.columns["frame_index"]
        contiguous = bool(np.array_equal(idx, np.arange(frames.row_count)))
        measured["frame_index_contiguous"] = contiguous
        if not contiguous:
            bad.append("wrist_frames 的 frame_index 不是从 0 连续递增")
    if bad:
        return Check("timestamps_monotonic", "时间戳单调", FAIL, "；".join(bad), measured)
    return Check("timestamps_monotonic", "时间戳单调", PASS, "", measured)


def _check_rates(ep: Episode, cfg: QCConfig) -> Check:
    measured: dict[str, Any] = {}
    fails: list[str] = []
    warns: list[str] = []
    for name in RATE_STREAMS:
        table = ep.tables.get(name)
        required = cfg.min_rate_hz[name]
        if table is None or table.row_count < 3:
            fails.append(f"{name} 样本不足，无法计算频率")
            continue
        t = np.sort(table.t_ns)
        span_s = (t[-1] - t[0]) / 1e9
        if span_s <= 0:
            fails.append(f"{name} 时间跨度为 0")
            continue
        rate = (table.row_count - 1) / span_s
        declared = ep.manifest.declared_rate_hz(VIDEO_STREAM if name == FRAMES_STREAM else name)
        nominal_period_ns = 1e9 / (declared or required)
        gaps = np.diff(t)
        long_gaps = gaps[gaps > cfg.gap_factor * nominal_period_ns]
        # 每个过长的间隔里缺了多少个样本：间隔 / 标称周期 - 1
        drops = int(np.sum(np.round(long_gaps / nominal_period_ns) - 1)) if long_gaps.size else 0
        drop_ratio = drops / (table.row_count + drops)
        max_gap_ms = _ms(gaps.max())
        measured[name] = {
            "rate_hz": round(rate, 3), "required_hz": required, "declared_hz": declared,
            "samples": table.row_count, "missing_samples": drops, "drop_ratio": round(drop_ratio, 5),
            "max_gap_ms": round(max_gap_ms, 3),
        }
        if rate < required * (1 - cfg.rate_tolerance):
            fails.append(f"{name} 实测 {rate:.1f} Hz，低于要求的 {required:g} Hz")
        if drop_ratio > cfg.drop_ratio_fail or max_gap_ms > cfg.max_gap_fail_ms:
            fails.append(f"{name} 丢样 {drop_ratio:.2%}，最大间隔 {max_gap_ms:.1f} ms")
        elif drop_ratio > cfg.drop_ratio_warn or max_gap_ms > cfg.max_gap_warn_ms:
            warns.append(f"{name} 丢样 {drop_ratio:.2%}，最大间隔 {max_gap_ms:.1f} ms")
    if fails:
        return Check("rates", "帧率与采样频率", FAIL, "；".join(fails + warns), measured)
    if warns:
        return Check("rates", "帧率与采样频率", WARN, "；".join(warns), measured)
    return Check("rates", "帧率与采样频率", PASS, "", measured)


def _check_video(ep: Episode, cfg: QCConfig) -> Check:
    video = ep.video
    frames = ep.tables.get(FRAMES_STREAM)
    if video is None:
        return Check("video", "腕部视频", FAIL, "没有可识别的视频文件")
    measured = video.to_dict()
    measured["frame_rows"] = frames.row_count if frames is not None else None
    fails: list[str] = []
    if video.width < cfg.video_min_width or video.height < cfg.video_min_height:
        # 竖屏拍摄时宽高对调也算达标
        if not (video.height >= cfg.video_min_width and video.width >= cfg.video_min_height):
            fails.append(f"分辨率 {video.width}x{video.height} 低于 {cfg.video_min_width}x{cfg.video_min_height}")
    if frames is not None and video.frame_count != frames.row_count:
        fails.append(f"视频有 {video.frame_count} 帧，但 wrist_frames.csv 有 {frames.row_count} 行")
    if fails:
        return Check("video", "腕部视频", FAIL, "；".join(fails), measured)
    return Check("video", "腕部视频", PASS, "", measured)


def _check_sync(ep: Episode, cfg: QCConfig) -> Check:
    """采集端声明的对时结果是否自洽、是否在合格线内。

    传感板数据的 t_ns 由 `t_ns = a × t_mcu_us × 1000 + b` 换算而来。这里做三件事：
    1) 用保留下来的 t_mcu_us 复算一遍，确认 t_ns 确实是这样换算的；
    2) 看拟合残差和三种对时方法（惯性互相关 / 同步灯 / 夹爪运动）之间的分歧；
    3) 确认 sync.csv 里确实有同步灯事件。
    服务端自己重新估计偏移的部分在 clock_alignment 一项里。
    """
    title = "对时结果（采集端声明）"
    sync = ep.manifest.sync
    a, b = sync.get("a"), sync.get("b")
    measured: dict[str, Any] = {"a": a, "b": b, "residual_ms_rms": sync.get("residual_ms_rms")}
    fails: list[str] = []
    warns: list[str] = []

    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        fails.append("manifest.sync 里没有时钟拟合参数 a、b，无法证明各路数据同步")
    else:
        worst = None
        for name in BOARD_STREAMS:
            table = ep.tables.get(name)
            if table is None or "t_mcu_us" not in table.int_exact:
                continue
            predicted = a * (table.int_exact["t_mcu_us"].astype(np.float64) * 1000.0) + b
            error = float(np.max(np.abs(table.t_ns.astype(np.float64) - predicted))) if table.row_count else 0.0
            worst = error if worst is None else max(worst, error)
        if worst is None:
            warns.append("没有 t_mcu_us 列，无法复核时钟换算")
        else:
            measured["clock_fit_max_error_ms"] = round(_ms(worst), 4)
            if _ms(worst) > cfg.clock_fit_max_error_ms:
                fails.append(f"t_ns 与声明的时钟拟合最大相差 {_ms(worst):.2f} ms")

    residual = sync.get("residual_ms_rms")
    if not isinstance(residual, (int, float)):
        warns.append("没有时钟拟合残差")
    elif residual > cfg.sync_residual_fail_ms:
        fails.append(f"时钟拟合残差 {residual:.2f} ms")
    elif residual > cfg.sync_residual_warn_ms:
        warns.append(f"时钟拟合残差 {residual:.2f} ms，超过建议值 {cfg.sync_residual_warn_ms:g} ms")

    methods = {k: sync[k] for k in ("method_a_ms", "method_b_ms", "method_c_ms")
               if isinstance(sync.get(k), (int, float))}
    measured["methods"] = methods
    if len(methods) < 2:
        warns.append("对时方法少于两种，无法互相校验")
    else:
        disagreement = max(methods.values()) - min(methods.values())
        measured["disagreement_ms"] = round(disagreement, 3)
        if disagreement > cfg.sync_max_error_ms:
            fails.append(f"各对时方法之间相差 {disagreement:.1f} ms，超过 {cfg.sync_max_error_ms:g} ms")
        elif disagreement > cfg.sync_disagreement_warn_ms:
            warns.append(f"各对时方法之间相差 {disagreement:.1f} ms，同步存疑")

    events = ep.tables.get("sync")
    led_on = int(np.count_nonzero(events.columns["state"] == 1)) if events is not None else 0
    measured["led_on_events"] = led_on
    if led_on == 0:
        fails.append("没有同步灯事件")
    elif led_on < cfg.sync_min_events:
        warns.append(f"同步灯只亮了 {led_on} 次")

    if fails:
        return Check("sync", title, FAIL, "；".join(fails + warns), measured)
    if warns:
        return Check("sync", title, WARN, "；".join(warns), measured)
    return Check("sync", title, PASS, "", measured)


def _angular_speed_from_pose(t_s: np.ndarray, quat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    norm = np.linalg.norm(quat, axis=1, keepdims=True)
    q = quat / np.where(norm == 0, 1.0, norm)
    dots = np.clip(np.abs(np.sum(q[:-1] * q[1:], axis=1)), 0.0, 1.0)
    dt = np.diff(t_s)
    ok = dt > 0
    speed = 2.0 * np.arccos(dots[ok]) / dt[ok]
    mid = (t_s[:-1][ok] + t_s[1:][ok]) / 2
    return mid, speed


def _lag_ms(t_a: np.ndarray, speed_a: np.ndarray, t_b: np.ndarray, speed_b: np.ndarray, *,
            max_lag_ms: float = 150.0, grid_hz: float = 1000.0) -> Optional[dict]:
    """两条角速度大小曲线的互相关。返回 a 相对 b 的滞后（正值 = a 的时间戳偏晚）。

    运动太少或两者不相关时返回 None（不评估，而不是给出不可靠的数）。
    """
    if t_a.size < 20 or t_b.size < 20:
        return None
    max_lag_s = max_lag_ms / 1000.0
    start = max(t_a[0], t_b[0]) + max_lag_s
    end = min(t_a[-1], t_b[-1]) - max_lag_s
    if end - start < 2.0:
        return None
    end = min(end, start + 120.0)           # 最多分析前 120 秒，够用且省时
    grid = np.arange(start, end, 1.0 / grid_hz)
    a = np.interp(grid, t_a, speed_a)
    a = a - a.mean()
    if a.std() < 0.05:                      # 角速度起伏不到 0.05 rad/s：运动太少
        return None
    lags = np.arange(-int(max_lag_ms), int(max_lag_ms) + 1) / 1000.0     # 以 1 ms 为步长搜索
    scores = np.empty(lags.size)
    a_norm = np.linalg.norm(a)
    for k, lag in enumerate(lags):
        # a 偏晚 lag 秒：a(t) 对应 b(t - lag)
        b = np.interp(grid - lag, t_b, speed_b)
        b = b - b.mean()
        denom = a_norm * np.linalg.norm(b)
        scores[k] = float(a @ b / denom) if denom > 0 else 0.0
    best = int(np.argmax(scores))
    peak = float(scores[best])
    if peak < 0.6:
        return None
    lag_ms = float(lags[best] * 1000.0)
    if 0 < best < lags.size - 1:            # 抛物线插值求亚毫秒峰值
        y0, y1, y2 = scores[best - 1], scores[best], scores[best + 1]
        denom = y0 - 2 * y1 + y2
        if denom != 0:
            lag_ms += float(0.5 * (y0 - y2) / denom)
    return {"lag_ms": lag_ms, "correlation": peak, "at_search_edge": best in (0, lags.size - 1)}


def _gyro_speed(table, t0: int) -> tuple[np.ndarray, np.ndarray]:
    order = np.argsort(table.t_ns, kind="stable")
    t = (table.t_ns[order] - t0) / 1e9
    speed = np.linalg.norm(np.stack([table.columns[c][order] for c in ("gx", "gy", "gz")], axis=1), axis=1)
    return t, speed


def estimate_clock_alignment(ep: Episode) -> dict:
    """服务端独立估计“手机时钟上的数据”相对“传感板惯性数据”的滞后，不依赖采集端自报的对时结果。

    - pose_lag_ms：由位姿四元数差分得到的角速度 对 传感板陀螺仪。位姿与视频同帧，
      所以它同时回答“视觉 / 位姿与传感器是否对齐”；
    - phone_imu_lag_ms：手机自带陀螺仪 对 传感板陀螺仪（有 phone_imu.csv 时）。
    """
    out: dict[str, Any] = {"pose": None, "phone_imu": None}
    board = ep.tables.get("imu")
    if board is None or board.row_count < 50:
        return out
    t0 = int(board.t_ns.min())
    t_board, speed_board = _gyro_speed(board, t0)

    pose = ep.tables.get("pose")
    if pose is not None and pose.row_count >= 30:
        order = np.argsort(pose.t_ns, kind="stable")
        tp = (pose.t_ns[order] - t0) / 1e9
        quat = np.stack([pose.columns[c][order] for c in ("qx", "qy", "qz", "qw")], axis=1)
        out["pose"] = _lag_ms(*_angular_speed_from_pose(tp, quat), t_board, speed_board)

    phone = ep.tables.get(PHONE_IMU_STREAM)
    if phone is not None and phone.row_count >= 50:
        out["phone_imu"] = _lag_ms(*_gyro_speed(phone, t0), t_board, speed_board)
    return out


def _check_clock_alignment(ep: Episode, cfg: QCConfig) -> Check:
    title = "手机与传感板时钟对齐（服务端复核）"
    estimates = {k: v for k, v in estimate_clock_alignment(ep).items() if v is not None}
    if not estimates:
        return Check("clock_alignment", title, SKIPPED, "运动不足或相关性太低，本项未评估")
    measured: dict[str, Any] = {"limit_ms": cfg.sync_max_error_ms}
    worst, at_edge = 0.0, False
    for name, est in estimates.items():
        measured[f"{name}_lag_ms"] = round(est["lag_ms"], 3)
        measured[f"{name}_correlation"] = round(est["correlation"], 4)
        worst = max(worst, abs(est["lag_ms"]))
        at_edge = at_edge or est["at_search_edge"]
    measured["error_ms"] = round(worst, 3)
    if worst > cfg.sync_review_error_ms or at_edge:
        return Check("clock_alignment", title, FAIL, f"手机侧数据与传感板数据错开约 {worst:.1f} ms", measured)
    if worst > cfg.sync_max_error_ms:
        return Check("clock_alignment", title, WARN, f"手机侧数据与传感板数据错开约 {worst:.1f} ms", measured)
    return Check("clock_alignment", title, PASS, "", measured)


def _check_device_quality(ep: Episode, cfg: QCConfig) -> Check:
    """采集端自带的 quality.json 里、平台无法自行复算的指标，按规格的建议合格线过一遍。"""
    title = "采集端质量自报"
    quality = ep.device_quality
    if quality is None:
        return Check("device_quality", title, SKIPPED, "采集包没有 quality.json")
    measured: dict[str, Any] = {}
    over: list[str] = []
    for key, (_, limit) in cfg.device_quality_limits.items():
        value = quality.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        measured[key] = value
        if value > limit:
            over.append(f"{key}={value:g}（建议 ≤{limit:g}）")
    if over:
        return Check("device_quality", title, WARN, "；".join(over), measured)
    return Check("device_quality", title, PASS, "", measured)


def measure_valid_span(ep: Episode) -> dict:
    """各路数据都有覆盖的时间交集。有效时长以它为准，而不是 manifest 自报的 duration_s。"""
    starts, ends = [], []
    for name in RATE_STREAMS:
        table = ep.tables.get(name)
        if table is None or table.row_count < 2:
            return {"valid_duration_s": 0.0, "video_duration_s": 0.0, "start_ns": None, "end_ns": None}
        starts.append(int(table.t_ns.min()))
        ends.append(int(table.t_ns.max()))
    frames = ep.tables[FRAMES_STREAM]
    start, end = max(starts), min(ends)
    return {
        "valid_duration_s": max(0.0, (end - start) / 1e9),
        "video_duration_s": max(0.0, (int(frames.t_ns.max()) - int(frames.t_ns.min())) / 1e9),
        "start_ns": start, "end_ns": end,
    }


def _check_duration(ep: Episode, cfg: QCConfig, span: dict) -> Check:
    valid, video = span["valid_duration_s"], span["video_duration_s"]
    measured = {"valid_duration_s": round(valid, 3), "video_duration_s": round(video, 3),
                "manifest_duration_s": ep.manifest.duration_s}
    if valid < cfg.min_duration_s:
        return Check("duration", "时长", FAIL, f"有效时长 {valid:.1f} s，短于下限 {cfg.min_duration_s:g} s", measured)
    if valid > cfg.max_duration_s:
        return Check("duration", "时长", FAIL, f"有效时长 {valid:.1f} s，超过上限 {cfg.max_duration_s:g} s", measured)
    if video > 0 and valid / video < cfg.coverage_min_ratio:
        return Check("duration", "时长", FAIL,
                     f"各路数据的共同覆盖只占视频时长的 {valid / video:.0%}", measured)
    if abs(ep.manifest.duration_s - video) > cfg.duration_mismatch_warn_s:
        return Check("duration", "时长", WARN, "manifest 自报时长与实测不符", measured)
    return Check("duration", "时长", PASS, "", measured)


def _check_tracking(ep: Episode, cfg: QCConfig) -> Check:
    title = "位姿跟踪质量"
    pose = ep.tables.get("pose")
    if pose is None or pose.row_count == 0:
        return Check("tracking", title, FAIL, "没有位姿数据")
    lost = float(np.mean(pose.columns["tracking_state"] != TRACKING_OK))
    quat = np.stack([pose.columns[c] for c in ("qx", "qy", "qz", "qw")], axis=1)
    bad_quat = float(np.mean(np.abs(np.linalg.norm(quat, axis=1) - 1.0) > 0.01))
    position = np.stack([pose.columns[c] for c in ("px", "py", "pz")], axis=1)
    max_jump_mm = float(np.linalg.norm(np.diff(position, axis=0), axis=1).max() * 1000.0) if pose.row_count > 1 else 0.0
    measured = {"tracking_lost_ratio": round(lost, 5), "non_unit_quaternion_ratio": round(bad_quat, 5),
                "pose_max_jump_mm": round(max_jump_mm, 3)}
    if lost > cfg.tracking_lost_fail or bad_quat > 0.01:
        return Check("tracking", title, FAIL, f"跟踪丢失占 {lost:.1%}", measured)
    if lost > cfg.tracking_lost_warn:
        return Check("tracking", title, WARN, f"跟踪丢失占 {lost:.1%}", measured)
    if max_jump_mm > cfg.pose_max_jump_warn_mm:
        return Check("tracking", title, WARN, f"相邻帧位置跳变 {max_jump_mm:.1f} mm", measured)
    return Check("tracking", title, PASS, "", measured)


def _check_duplicates(ctx: QCContext) -> Check:
    hits = ctx.duplicate_hits
    if not hits:
        return Check("duplicate", "重复检测", PASS, "", {"hits": []})
    kinds = sorted({h["kind"] for h in hits})
    return Check("duplicate", "重复检测", FAIL, f"与已有采集包重复（{', '.join(kinds)}）", {"hits": hits})


def run_qc(ep: Episode, config: Optional[QCConfig] = None, context: Optional[QCContext] = None) -> dict:
    """对一个采集包跑全部规则，返回质检报告（纯 dict，可直接存 JSON）。"""
    cfg = config or QCConfig()
    ctx = context or QCContext()
    span = measure_valid_span(ep)
    checks = [
        _check_completeness(ep),
        _check_consent(ep),
        _check_consistency(ep, ctx),
        _check_monotonic(ep),
        _check_rates(ep, cfg),
        _check_video(ep, cfg),
        _check_sync(ep, cfg),
        _check_clock_alignment(ep, cfg),
        _check_duration(ep, cfg, span),
        _check_tracking(ep, cfg),
        _check_device_quality(ep, cfg),
        _check_duplicates(ctx),
    ]
    statuses = {c.status for c in checks}
    verdict = VERDICT_REJECTED if FAIL in statuses else VERDICT_REVIEW if WARN in statuses else VERDICT_PASSED
    report = {
        "rules_version": RULES_VERSION,
        "schema_version": ep.manifest.schema_version,
        "episode_id": ep.manifest.episode_id,
        "verdict": verdict,
        "valid_duration_s": round(span["valid_duration_s"], 3) if verdict == VERDICT_PASSED else 0.0,
        "measured_duration_s": round(span["valid_duration_s"], 3),
        "video_duration_s": round(span["video_duration_s"], 3),
        "failed_checks": [c.id for c in checks if c.status == FAIL],
        "warned_checks": [c.id for c in checks if c.status == WARN],
        "checks": [c.to_dict() for c in checks],
        "thresholds": cfg.to_dict(),
    }
    return _json_safe(report)


def report_digest(report: dict) -> str:
    """质检报告的稳定摘要，台账条目用它指回“当时依据的是哪份报告”。"""
    return hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return finite_or_none(value)
    return value
