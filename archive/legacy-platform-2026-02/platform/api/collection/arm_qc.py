"""臂台架采集包的自动质检：每录完一条就跑，结论是 通过 / 拒收 / 待复核，每一项都带实测值和原因。

报告结构与夹爪的 qc.run_qc 一致（rules_version、verdict、failed_checks、warned_checks、checks……），
同一套台账、复核、导出代码可以直接用。阈值都在 `ArmQCConfig`，任务可以覆盖。
**阈值是占位值，没有用真机数据校准过。**
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from typing import Any, Optional

import numpy as np

from . import arm_format as af
from .qc import FAIL, PASS, SKIPPED, WARN, Check, _json_safe, report_digest  # noqa: F401  (report_digest 对外转出)

ARM_RULES_VERSION = "arm-qc-rules/0.1.0"
VERDICT_PASSED, VERDICT_REVIEW, VERDICT_REJECTED = "passed", "needs_review", "rejected"


@dataclass
class ArmQCConfig:
    joint_rate_tolerance: float = 0.10        # 关节实测频率允许比声明的低 10%
    camera_rate_tolerance: float = 0.05
    gap_factor: float = 1.5                   # 间隔超过标称周期的 1.5 倍算丢样
    joint_gap_warn_ms: float = 50.0           # 关节数据断档：最大间隔
    joint_gap_fail_ms: float = 150.0
    joint_drop_warn: float = 0.005
    joint_drop_fail: float = 0.03
    camera_drop_warn: float = 0.005           # 丢帧比例
    camera_drop_fail: float = 0.03
    camera_gap_fail_ms: float = 250.0
    sync_warn_ms: float = 5.0                 # 实测同步误差（相机时间戳 vs 屏幕时钟）
    sync_fail_ms: float = 10.0
    sync_inter_camera_fail_ms: float = 10.0
    sync_min_decoded_ratio: float = 0.5
    sync_max_age_s: float = 4 * 3600.0        # 距上次实测超过这么久就提示重测
    require_sync_measurement: bool = True     # 没有实测值：True → 待复核；False → 只记为未评估
    min_duration_s: float = 3.0
    max_duration_s: float = 300.0
    coverage_min_ratio: float = 0.9
    min_motion_ticks: float = 150.0           # 至少有一个关节动过这么多刻度（约 13°），否则没有动作
    max_jump_ticks: float = 600.0             # 相邻两次读数之间的最大跳变（读数错乱的特征）
    load_saturation_value: int = 950
    load_saturation_warn_ratio: float = 0.05
    temperature_warn_c: float = 60.0
    temperature_fail_c: float = 75.0

    @classmethod
    def from_overrides(cls, overrides: Optional[dict]) -> "ArmQCConfig":
        cfg = cls()
        known = {f.name: f for f in fields(cls)}
        for key, value in (overrides or {}).items():
            if key in known and isinstance(value, (int, float)) and not isinstance(value, bool):
                setattr(cfg, key, type(getattr(cfg, key))(value))
            elif key in known and isinstance(value, bool):
                setattr(cfg, key, value)
        return cfg

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ArmQCContext:
    task_id: Optional[str] = None
    operator_id: Optional[str] = None
    expected_duration_s: Optional[tuple] = None       # 这个任务合理的时长范围
    duplicate_hits: list = field(default_factory=list)
    episode_wall_time: Optional[str] = None


def _ms(ns: float) -> float:
    return float(ns) / 1e6


def _check_completeness(ep: af.ArmEpisode) -> Check:
    problems = [i.message for i in ep.issues
                if i.code not in ("consent_missing", "instruction_missing", "events_unreadable")]
    streams = ["joints"] + [f"{c}_frames" for c in ep.manifest.cameras]
    for s in streams:
        if s not in ep.tables:
            problems.append(f"没有读到 {s}")
    if not ep.manifest.cameras:
        problems.append("manifest 里没有相机")
    if not ep.manifest.joints:
        problems.append("manifest 里没有关节")
    if ep.calibration is not None:
        recomputed = af.calibration_id_of(ep.calibration)
        if ep.calibration.get("calibration_id") != recomputed:
            problems.append("calibration.json 的 calibration_id 与内容不符")
        if ep.manifest.calibration_id != ep.calibration.get("calibration_id"):
            problems.append("manifest 与 calibration.json 的 calibration_id 不一致")
        cal_names = [j.get("name") for j in ep.calibration.get("joints", [])]
        if cal_names != ep.manifest.joint_names:
            problems.append("manifest 与 calibration.json 的关节顺序不一致")
    if not ep.manifest.instruction.strip():
        problems.append("这一条没有任务标签（agent 指令为空）")
    if problems:
        return Check("completeness", "文件与元数据齐全", FAIL, "；".join(problems[:6]),
                     {"issue_count": len(problems)})
    return Check("completeness", "文件与元数据齐全", PASS, "", {"streams": streams})


def _check_consent(ep: af.ArmEpisode) -> Check:
    m = ep.manifest
    if not m.consent_version:
        return Check("consent", "同意书与隐私", FAIL, "没有同意书版本", {})
    if m.privacy.get("audio") not in (False, None):
        return Check("consent", "同意书与隐私", FAIL, "采集包声明了录音", {"privacy": m.privacy})
    return Check("consent", "同意书与隐私", PASS, "", {"consent_version": m.consent_version, "privacy": m.privacy})


def _check_consistency(ep: af.ArmEpisode, ctx: ArmQCContext) -> Check:
    m = ep.manifest
    fails, warns = [], []
    if ctx.task_id and m.task_id != ctx.task_id:
        fails.append(f"task_id 是 {m.task_id}，期望 {ctx.task_id}")
    if ctx.operator_id and m.operator_id != ctx.operator_id:
        fails.append("operator_id 与登记不符")
    if m.module_id in ("", "UNSET"):
        warns.append("模块编号还没有设置（以后从接口上的 ID 芯片读取）")
    if m.mode == "replay" and not m.replay_of:
        fails.append("重放记录没有指明重放的是哪一条")
    measured = {"module_id": m.module_id, "mode": m.mode, "operator_id": m.operator_id}
    if fails:
        return Check("consistency", "与登记信息一致", FAIL, "；".join(fails + warns), measured)
    if warns:
        return Check("consistency", "与登记信息一致", WARN, "；".join(warns), measured)
    return Check("consistency", "与登记信息一致", PASS, "", measured)


def _check_monotonic(ep: af.ArmEpisode) -> Check:
    measured, bad = {}, []
    for name, table in ep.tables.items():
        if table.row_count < 2:
            continue
        v = int(np.count_nonzero(np.diff(table.t_ns) <= 0))
        measured[name] = v
        if v:
            bad.append(f"{name} 有 {v} 处时间戳不递增")
        if name.endswith("_frames"):
            ok = bool(np.array_equal(table.columns["frame_index"], np.arange(table.row_count)))
            measured[f"{name}_index_contiguous"] = ok
            if not ok:
                bad.append(f"{name} 的 frame_index 不连续")
    if bad:
        return Check("timestamps_monotonic", "时间戳单调", FAIL, "；".join(bad), measured)
    return Check("timestamps_monotonic", "时间戳单调", PASS, "", measured)


def _gap_stats(t: np.ndarray, nominal_ns: float, factor: float) -> dict:
    gaps = np.diff(np.sort(t))
    long_gaps = gaps[gaps > factor * nominal_ns]
    drops = int(np.sum(np.round(long_gaps / nominal_ns) - 1)) if long_gaps.size else 0
    return {"samples": int(t.size), "missing_samples": drops, "drop_ratio": drops / (t.size + drops),
            "max_gap_ms": _ms(gaps.max()) if gaps.size else 0.0,
            "rate_hz": (t.size - 1) / ((t.max() - t.min()) / 1e9) if t.size > 1 and t.max() > t.min() else 0.0}


def _check_rates(ep: af.ArmEpisode, cfg: ArmQCConfig) -> Check:
    measured, fails, warns = {}, [], []
    for name, table in ep.tables.items():
        if name == "force" or table.row_count < 3:
            if name != "force":
                fails.append(f"{name} 样本不足")
            continue
        is_joint = name == "joints"
        stream = "joints" if is_joint else name.removesuffix("_frames")
        declared = (ep.manifest.raw.get("streams", {}).get(stream) or {}).get("rate_hz")
        if not declared:
            fails.append(f"manifest.streams 没有声明 {stream} 的频率")
            continue
        s = _gap_stats(table.t_ns, 1e9 / declared, cfg.gap_factor)
        s["declared_hz"] = declared
        measured[name] = {k: round(v, 5) if isinstance(v, float) else v for k, v in s.items()}
        tol = cfg.joint_rate_tolerance if is_joint else cfg.camera_rate_tolerance
        if s["rate_hz"] < declared * (1 - tol):
            fails.append(f"{name} 实测 {s['rate_hz']:.1f} Hz，低于声明的 {declared:g} Hz")
        dw, df = ((cfg.joint_drop_warn, cfg.joint_drop_fail) if is_joint
                  else (cfg.camera_drop_warn, cfg.camera_drop_fail))
        if s["drop_ratio"] > df and not is_joint:
            fails.append(f"{name} 丢帧 {s['drop_ratio']:.2%}")
        elif s["drop_ratio"] > dw and not is_joint:
            warns.append(f"{name} 丢帧 {s['drop_ratio']:.2%}")
        if not is_joint and s["max_gap_ms"] > cfg.camera_gap_fail_ms:
            fails.append(f"{name} 最大间隔 {s['max_gap_ms']:.0f} ms")
    if fails:
        return Check("rates", "采样频率与丢帧", FAIL, "；".join(fails + warns), measured)
    if warns:
        return Check("rates", "采样频率与丢帧", WARN, "；".join(warns), measured)
    return Check("rates", "采样频率与丢帧", PASS, "", measured)


def _check_joint_gaps(ep: af.ArmEpisode, cfg: ArmQCConfig) -> Check:
    table = ep.tables.get("joints")
    if table is None or table.row_count < 3:
        return Check("joint_gaps", "关节数据断档", FAIL, "没有关节数据", {})
    declared = (ep.manifest.raw.get("streams", {}).get("joints") or {}).get("rate_hz") or 100.0
    s = _gap_stats(table.t_ns, 1e9 / declared, cfg.gap_factor)
    gaps = np.diff(np.sort(table.t_ns))
    long_idx = np.nonzero(gaps > cfg.joint_gap_warn_ms * 1e6)[0]
    measured = {"max_gap_ms": round(s["max_gap_ms"], 3), "missing_samples": s["missing_samples"],
                "drop_ratio": round(s["drop_ratio"], 5), "gaps_over_warn": int(long_idx.size),
                "incomplete_reads": (ep.manifest.recording or {}).get("incomplete_reads"),
                "bus_errors": (ep.manifest.recording or {}).get("bus_errors")}
    if s["max_gap_ms"] > cfg.joint_gap_fail_ms or s["drop_ratio"] > cfg.joint_drop_fail:
        return Check("joint_gaps", "关节数据断档", FAIL,
                     f"关节数据最大间隔 {s['max_gap_ms']:.0f} ms，丢样 {s['drop_ratio']:.2%}", measured)
    if s["max_gap_ms"] > cfg.joint_gap_warn_ms or s["drop_ratio"] > cfg.joint_drop_warn:
        return Check("joint_gaps", "关节数据断档", WARN,
                     f"关节数据最大间隔 {s['max_gap_ms']:.0f} ms，丢样 {s['drop_ratio']:.2%}", measured)
    return Check("joint_gaps", "关节数据断档", PASS, "", measured)


def _check_joint_values(ep: af.ArmEpisode, cfg: ArmQCConfig) -> Check:
    table = ep.tables.get("joints")
    if table is None or table.row_count < 3:
        return Check("joint_values", "关节读数", SKIPPED, "没有关节数据", {})
    fails, warns, measured = [], [], {}
    travel, max_jump, sat, temp_max = {}, 0.0, 0, 0.0
    mask = int((ep.calibration or {}).get("load_mask", 0x3FF))
    for n in ep.manifest.joint_names:
        pos = table.columns[f"{n}_pos"]
        travel[n] = float(pos.max() - pos.min())
        max_jump = max(max_jump, float(np.max(np.abs(np.diff(pos)))))
        if f"{n}_load" in table.int_exact:               # 公开数据没有负载和温度：这两项不评估，不当作 0
            load = (table.int_exact[f"{n}_load"] & mask)
            sat = max(sat, int(np.count_nonzero(load >= cfg.load_saturation_value)))
        if f"{n}_temp" in table.columns:
            temp_max = max(temp_max, float(table.columns[f"{n}_temp"].max()))
    sat_ratio = sat / table.row_count
    measured = {"travel_ticks": {k: round(v, 1) for k, v in travel.items()}, "max_jump_ticks": round(max_jump, 1),
                "load_saturation_ratio": round(sat_ratio, 4), "temperature_max_c": temp_max}
    if max(travel.values()) < cfg.min_motion_ticks:
        fails.append(f"几乎没有动作（最大关节行程 {max(travel.values()):.0f} 刻度）")
    if max_jump > cfg.max_jump_ticks:
        fails.append(f"相邻读数最大跳变 {max_jump:.0f} 刻度，读数可能错乱")
    if temp_max >= cfg.temperature_fail_c:
        fails.append(f"舵机温度 {temp_max:.0f} °C")
    elif temp_max >= cfg.temperature_warn_c:
        warns.append(f"舵机温度 {temp_max:.0f} °C")
    if sat_ratio > cfg.load_saturation_warn_ratio:
        warns.append(f"负载顶到上限的样本占 {sat_ratio:.1%}")
    if fails:
        return Check("joint_values", "关节读数", FAIL, "；".join(fails + warns), measured)
    if warns:
        return Check("joint_values", "关节读数", WARN, "；".join(warns), measured)
    return Check("joint_values", "关节读数", PASS, "", measured)


def _check_video(ep: af.ArmEpisode) -> Check:
    fails, measured = [], {}
    for cam, meta in ep.manifest.cameras.items():
        video, frames = ep.videos.get(cam), ep.tables.get(f"{cam}_frames")
        if video is None or frames is None:
            fails.append(f"{cam} 没有可读的视频或帧表")
            continue
        measured[cam] = {"width": video.width, "height": video.height, "fps": round(video.fps, 3),
                         "frame_count": video.frame_count, "frame_rows": frames.row_count}
        if video.frame_count != frames.row_count:
            fails.append(f"{cam} 视频 {video.frame_count} 帧，帧表 {frames.row_count} 行")
        if (video.width, video.height) != (meta.get("width"), meta.get("height")):
            fails.append(f"{cam} 画面尺寸 {video.width}x{video.height} 与声明不符")
        if meta.get("fps") and abs(video.fps - meta["fps"]) > 0.5:
            fails.append(f"{cam} 视频帧率 {video.fps:.1f} 与声明的 {meta['fps']} 不符")
    if fails:
        return Check("video", "视频", FAIL, "；".join(fails), measured)
    return Check("video", "视频", PASS, "", measured)


def _wall_seconds(text: Optional[str]) -> Optional[float]:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() if text else None
    except ValueError:
        return None


def _check_sync(ep: af.ArmEpisode, cfg: ArmQCConfig, ctx: ArmQCContext) -> Check:
    s = ep.manifest.sync_measured
    if not s or s.get("max_abs_offset_ms") is None:
        status = WARN if cfg.require_sync_measurement else SKIPPED
        return Check("sync", "同步误差（实测）", status, "没有实测的同步误差，无法确认相机与关节数据是否对齐", {})
    offsets = {c: v.get("offset_ms") for c, v in (s.get("cameras") or {}).items()}
    measured = {"max_abs_offset_ms": s["max_abs_offset_ms"], "inter_camera_ms": s.get("inter_camera_ms"),
                "offsets_ms": offsets, "measured_at": s.get("measured_at_wall"),
                "display_latency_included": s.get("display_latency_included"),
                "uncertainty_ms": s.get("uncertainty_ms"), "method": s.get("method"),
                "absolute": bool(s.get("absolute"))}
    fails, warns = [], []
    effective = s["max_abs_offset_ms"]
    if s.get("absolute"):
        # 绝对基准（LED）：相机时间戳相对主机时钟的偏差已经是实测，再加上关节时间戳自身的不确定度
        # （一次总线读耗时的一半，取 95 分位）才是相机与关节之间可能的最大偏差。
        p95 = ((ep.manifest.recording or {}).get("bus_read_us") or {}).get("p95")
        joint_bound = round(float(p95) / 2000.0, 3) if p95 else None
        measured["joint_timestamp_bound_ms"] = joint_bound
        effective = round(s["max_abs_offset_ms"] + (joint_bound or 0.0), 3)
        measured["camera_to_joint_abs_ms"] = effective
    if not s.get("usable"):
        warns.append("同步实测里有相机没有解出足够的屏幕读数")
    for c, v in (s.get("cameras") or {}).items():
        if (v.get("decoded_ratio") or 0) < cfg.sync_min_decoded_ratio:
            warns.append(f"{c} 只解出 {v.get('decoded_ratio', 0):.0%} 的屏幕读数")
    what = "LED 基准" if s.get("absolute") else "屏幕时钟"
    if effective > cfg.sync_fail_ms:
        fails.append(f"相机与关节之间的偏差 {effective:.1f} ms（{what}），超过 {cfg.sync_fail_ms:g} ms")
    elif effective > cfg.sync_warn_ms:
        warns.append(f"相机与关节之间的偏差 {effective:.1f} ms（{what}）")
    if (s.get("inter_camera_ms") or 0) > cfg.sync_inter_camera_fail_ms:
        fails.append(f"两路相机之间相差 {s['inter_camera_ms']:.1f} ms")
    t_meas = _wall_seconds(s.get("measured_at_wall"))
    t_ep = _wall_seconds(ctx.episode_wall_time or ep.manifest.started_at)
    if t_meas is not None and t_ep is not None:
        age = t_ep - t_meas
        measured["measurement_age_s"] = round(age, 1)
        if age > cfg.sync_max_age_s or age < -60:
            warns.append(f"同步实测距这一条已有 {age / 3600:.1f} 小时，建议重测")
    if fails:
        return Check("sync", "同步误差（实测）", FAIL, "；".join(fails + warns), measured)
    if warns:
        return Check("sync", "同步误差（实测）", WARN, "；".join(warns), measured)
    return Check("sync", "同步误差（实测）", PASS, "", measured)


def _check_protection(ep: af.ArmEpisode) -> Check:
    """重放被负载/电流保护或软件停止键打断的记录不能用。"""
    hits = [e for e in ep.events if e.get("kind") in ("protection_stop", "soft_stop")]
    if not hits:
        return Check("protection", "重放没有被保护打断", PASS, "", {})
    d = hits[0].get("detail") or {}
    why = {"load": "舵机负载超限", "current": "总线电流超限",
           "servo_current": "单个舵机电流超限", "soft_stop": "软件停止键",
           "sensor_missing": "电流传感器没有读数"}.get(d.get("cause"), "保护触发")
    return Check("protection", "重放没有被保护打断", FAIL, f"重放在中途被打断：{why}", {"event": d})


def measure_valid_span(ep: af.ArmEpisode) -> dict:
    """关节数据与所有相机都有覆盖的时间交集。"""
    names = ["joints"] + [f"{c}_frames" for c in ep.manifest.cameras]
    starts, ends = [], []
    for n in names:
        t = ep.tables.get(n)
        if t is None or t.row_count < 2:
            return {"valid_duration_s": 0.0, "joint_duration_s": 0.0, "start_ns": None, "end_ns": None}
        starts.append(int(t.t_ns.min()))
        ends.append(int(t.t_ns.max()))
    j = ep.tables["joints"]
    start, end = max(starts), min(ends)
    return {"valid_duration_s": max(0.0, (end - start) / 1e9),
            "joint_duration_s": (int(j.t_ns.max()) - int(j.t_ns.min())) / 1e9, "start_ns": start, "end_ns": end}


def _check_duration(ep: af.ArmEpisode, cfg: ArmQCConfig, ctx: ArmQCContext, span: dict) -> Check:
    valid, joint = span["valid_duration_s"], span["joint_duration_s"]
    lo, hi = ctx.expected_duration_s or (cfg.min_duration_s, cfg.max_duration_s)
    lo, hi = max(lo, cfg.min_duration_s), min(hi, cfg.max_duration_s)
    measured = {"valid_duration_s": round(valid, 3), "joint_duration_s": round(joint, 3),
                "allowed_range_s": [lo, hi], "manifest_duration_s": ep.manifest.duration_s}
    if valid < lo:
        return Check("duration", "时长", FAIL, f"有效时长 {valid:.1f} s，短于 {lo:g} s", measured)
    if valid > hi:
        return Check("duration", "时长", FAIL, f"有效时长 {valid:.1f} s，长于 {hi:g} s", measured)
    if joint > 0 and valid / joint < cfg.coverage_min_ratio:
        return Check("duration", "时长", FAIL, f"各路数据共同覆盖只占关节时长的 {valid / joint:.0%}", measured)
    return Check("duration", "时长", PASS, "", measured)


def _check_duplicates(ctx: ArmQCContext) -> Check:
    if not ctx.duplicate_hits:
        return Check("duplicate", "重复检测", PASS, "", {"hits": []})
    return Check("duplicate", "重复检测", FAIL, "与已有采集包重复", {"hits": ctx.duplicate_hits})


def run_arm_qc(ep: af.ArmEpisode, config: Optional[ArmQCConfig] = None,
               context: Optional[ArmQCContext] = None, skip: Optional[dict] = None) -> dict:
    """`skip`：{检查 id: 原因}。这些检查不跑，在报告里记为“不适用”（用于离线跑公开数据：没有 manifest、同意书、
    同步实测、保护事件等）。默认不跳过，现场采集的行为不变。"""
    cfg = config or ArmQCConfig()
    ctx = context or ArmQCContext()
    span = measure_valid_span(ep)
    checks = [
        _check_completeness(ep), _check_consent(ep), _check_consistency(ep, ctx), _check_monotonic(ep),
        _check_rates(ep, cfg), _check_joint_gaps(ep, cfg), _check_joint_values(ep, cfg), _check_video(ep),
        _check_sync(ep, cfg, ctx), _check_duration(ep, cfg, ctx, span), _check_duplicates(ctx),
        _check_protection(ep),
    ]
    if skip:
        checks = [Check(c.id, c.title, SKIPPED, f"不适用：{skip[c.id]}", {}) if c.id in skip else c for c in checks]
    statuses = {c.status for c in checks}
    verdict = VERDICT_REJECTED if FAIL in statuses else VERDICT_REVIEW if WARN in statuses else VERDICT_PASSED
    report: dict[str, Any] = {
        "rules_version": ARM_RULES_VERSION, "schema_version": ep.manifest.schema_version,
        "episode_id": ep.manifest.episode_id, "verdict": verdict,
        "valid_duration_s": round(span["valid_duration_s"], 3) if verdict == VERDICT_PASSED else 0.0,
        "measured_duration_s": round(span["valid_duration_s"], 3),
        "failed_checks": [c.id for c in checks if c.status == FAIL],
        "warned_checks": [c.id for c in checks if c.status == WARN],
        "checks": [c.to_dict() for c in checks], "thresholds": cfg.to_dict(),
    }
    return _json_safe(report)
