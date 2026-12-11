"""公开 LeRobot 数据集离线体检：用同一套质检规则（arm_qc）加几条“离线新增”的规则，逐条给出结论。

做法：把每条 episode 搭成内存里的 `ArmEpisode`（关节读数换成“刻度”，相机帧表用 parquet 的时间戳），
调用现成的 `run_arm_qc`——时间戳单调、频率与断档、关节读数（几乎不动、跳变）、视频帧数、时长、轨迹重复这几项照用；
公开数据没有的东西（同意书、校准文件、实测同步、保护事件、负载、温度、电流、力）对应的检查记为“不适用”，不当作通过。
再加上只有公开数据才需要的规则，在报告里标 `offline_new`，以后搬到现场实时跑：

| 规则 id | 查什么 | 来源 |
|---|---|---|
| timestamps_monotonic | 时间戳倒退、重复、帧序号不连续 | 现有 |
| rates / joint_gaps | 间隔超过标称周期 1.5 倍（丢样），实测频率低于声明 | 现有 |
| joint_values | 整条几乎不动（非夹爪关节最大行程 < `min_motion_deg`）；相邻帧跳变超速度上限 | 现有（阈值换算后传入） |
| duration | 时长短于下限或长于上限 | 现有 |
| duplicate | 与同数据集里另一条的轨迹指纹相同 | 现有（指纹） |
| video | 视频帧数与数据帧数对不上（v2 逐条；v3 看时间窗长度） | 现有 + 离线新增（v3 时间窗） |
| state_stuck | 动作在变、关节状态连续多帧一模一样 | 离线新增 |
| tracking | 动作与状态对不上：滞后或跟随误差过大 | 离线新增 |
| length_outlier | 条长在整个数据集里离群 | 离线新增 |
| gripper_closed_empty | 夹爪闭到底还在动：疑似空抓 | 离线新增 |
| video_freeze / video_dark / video_overexposed | 画面冻帧、黑帧、过曝 | 离线新增 |

单位：公开数据的关节读数单位不一（度、−100..100 的归一化、弧度）。统一按“1 个单位 ≈ 1°”换算（弧度按 57.3），
归一化数据的这个近似有 ±50% 的误差，所以所有以“度”给的阈值在归一化数据上只是量级；报告里每个数据集会写明按哪种处理。
**阈值是第一版，按公开数据的分布粗定，没有用真机数据校准。**
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional

import numpy as np

from . import arm_format as af
from .arm_qc import ArmQCConfig, ArmQCContext, run_arm_qc
from .episode_format import Table
from .lerobot_read import EpisodeRef, LeRobotData, LeRobotReadError, read_video_frames
from .mp4probe import Mp4Error, VideoInfo, probe_mp4
from .qc import FAIL, PASS, SKIPPED, WARN, Check, _json_safe

SCAN_RULES_VERSION = "arm-qc-rules/0.1.0+offline-0.1"
TICKS_PER_DEG = 4096.0 / 360.0

# 公开数据里没有的东西：对应的现有检查记为“不适用”
SKIP_NO_FIELD = {
    "completeness": "公开数据没有 manifest、校准文件、同意书等",
    "consent": "公开数据没有同意书",
    "consistency": "公开数据没有登记信息可对",
    "sync": "公开数据没有实测同步误差",
    "protection": "公开数据没有保护事件",
}


@dataclass
class ScanConfig:
    max_speed_deg_s: float = 800.0  # 关节速度物理上限：STS3215 约 270°/s、XL330 约 680°/s 空载，再留余量
    min_motion_deg: float = 13.0  # 与 ArmQCConfig 的 150 刻度同量级
    min_duration_s: float = 2.0
    max_duration_s: float = 300.0
    stuck_min_s: float = 0.5  # 状态连续不变的最短时长
    stuck_action_move_deg: float = 10.0  # 这段时间里动作至少变了这么多才算“卡住”
    stuck_lag_s: float = 0.3  # 段尾扣掉的跟随滞后：起步时状态晚一点才动不算卡住
    stuck_fail_s: float = 2.0  # 单段超过这个时长或总占比超过 10% 记不合格，否则记疑似
    lag_warn_s: float = 0.4
    lag_fail_s: float = 0.8
    follow_warn_deg: float = 15.0  # 去掉恒定偏差、对齐滞后之后的跟随误差（RMS）
    follow_fail_deg: float = 30.0
    min_corr: float = 0.5  # 动作与状态相关系数中位数低于它：不在同一空间，规则不适用
    length_z: float = 3.5  # 条长（取对数）的稳健 z 值
    length_min_episodes: int = 20
    grip_closed_frac: float = 0.05  # 夹爪读数落在数据集行程底部这个比例以内算“闭到底”
    grip_open_frac: float = 0.4
    grip_hold_s: float = 0.5
    grip_other_travel_deg: float = 20.0
    video_sample_fps: float = 5.0
    video_freeze_s: float = 1.0
    video_freeze_diff: float = 0.2  # 相邻抽样帧的灰度平均绝对差（0–255），低于它算没变
    video_freeze_move_deg: float = 5.0  # 冻帧期间关节动了这么多才算“画面没跟着动”
    video_black_luma: float = 12.0
    video_over_pixel: float = 245.0
    video_over_frac: float = 0.4
    video_flag_ratio: float = 0.2  # 抽样帧里坏帧占比 ≥ 它：疑似；≥ 0.5：不合格

    def to_dict(self) -> dict:
        return asdict(self)


# ───────── 单位与信号准备 ─────────
def detect_unit(state_samples: np.ndarray) -> dict:
    """按取值范围判断单位：99 分位绝对值 < 6.5 → 弧度；否则按“度或 −100..100 归一化”处理（1 单位 ≈ 1°）。"""
    p99 = float(np.quantile(np.abs(state_samples), 0.99)) if state_samples.size else 0.0
    if p99 < 6.5:
        return {"unit": "radian", "deg_per_unit": 180.0 / math.pi, "p99_abs": round(p99, 3)}
    normalized = p99 <= 101.0
    return {
        "unit": "normalized_±100" if normalized else "degree",
        "deg_per_unit": 1.0,
        "p99_abs": round(p99, 2),
        "approximate": bool(normalized),
    }


def joint_index(names: list[str]) -> tuple[list[int], Optional[int]]:
    """(手臂关节序号, 夹爪序号)。名字含 gripper/grip 的都不算手臂关节，夹爪取第一个；
    关节名是通用的 motor_0…motor_N（如官方 Koch 数据集）时，按 Koch 的约定把最后一个当夹爪（**假设**）。"""
    grips = [i for i, n in enumerate(names) if "grip" in n.lower()]
    if not grips and names and all(n.startswith("motor_") for n in names) and len(names) in (6, 7):
        grips = [len(names) - 1]
    return [i for i in range(len(names)) if i not in grips], (grips[0] if grips else None)


@dataclass
class Prepared:
    dataset: str
    episode: EpisodeRef
    t: np.ndarray  # 秒，从 0 起
    fps: float
    names: list[str]
    state_deg: np.ndarray  # (T, N)，单位 ≈ 度
    action_deg: np.ndarray
    arm_idx: list[int]
    grip_idx: Optional[int]
    unit: dict


def prepare(ds: LeRobotData, ep: EpisodeRef, unit: dict, label: str = "") -> Prepared:
    a = ds.arrays(ep)
    names = ds.state_names or [f"j{i}" for i in range(a["state"].shape[1])]
    k = unit["deg_per_unit"]
    arm, grip = joint_index(names)
    t = a["timestamp"] - a["timestamp"][0] if len(a["timestamp"]) else a["timestamp"]
    return Prepared(label or ds.root.name, ep, t, ds.fps, names, a["state"] * k, a["action"] * k, arm, grip, unit)


def build_arm_episode(p: Prepared, videos: Optional[dict[str, VideoInfo]] = None) -> af.ArmEpisode:
    """把一条公开数据搭成 ArmEpisode：状态换成刻度，所有相机共用 parquet 的时间戳。"""
    n = len(p.t)
    t_ns = np.round(p.t * 1e9).astype(np.int64)
    use = p.arm_idx  # 夹爪不进跳变和运动量判定（夹爪动得快、会卡在物体上都是正常的）
    names = [p.names[i] for i in use]
    cols = {f"{nm}_pos": p.state_deg[:, i] * TICKS_PER_DEG for nm, i in zip(names, use)}
    joints = Table("joints", t_ns, cols, n)
    cams = {
        c: {"fps": p.fps, "width": (v.width if v else 0), "height": (v.height if v else 0)}
        for c, v in (videos or {}).items()
    }
    tables = {"joints": joints}
    for c in cams:
        tables[f"{c}_frames"] = Table(f"{c}_frames", t_ns, {"frame_index": np.arange(n, dtype=np.float64)}, n)
    raw = {"streams": {"joints": {"rate_hz": p.fps}, **{c: {"rate_hz": p.fps} for c in cams}}, "recording": {}}
    manifest = af.ArmManifest(
        raw=raw,
        schema_version=af.ARM_SCHEMA_VERSION,
        episode_id=f"{p.dataset}:{p.episode.index}",
        task_id="public",
        instruction=" / ".join(p.episode.tasks),
        agent={},
        module_id="public",
        device_model="public",
        software_version="",
        operator_id="",
        scene_type="",
        started_at="",
        duration_s=float(p.t[-1]) if n else 0.0,
        mode="teach",
        joints=[{"name": nm, "kind": "joint"} for nm in names],
        cameras=cams,
        calibration_id="",
        files={},
        consent_version="",
        privacy={},
        sync_measured={},
        recording={},
    )
    return af.ArmEpisode(Path("."), manifest, tables, dict(videos or {}), None, [], [])


# ───────── 离线新增规则 ─────────
def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """布尔数组里连续为 True 的区间 [a, b)。"""
    if not mask.size:
        return []
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist()))


def rule_state_stuck(p: Prepared, cfg: ScanConfig) -> Check:
    n = len(p.t)
    L = max(3, int(math.ceil(cfg.stuck_min_s * p.fps)))
    if n < L + 2:
        return Check("state_stuck", "关节状态卡住", SKIPPED, "太短", {})
    hits = []
    for i in p.arm_idx:
        same = np.abs(np.diff(p.state_deg[:, i])) <= 1e-9
        for a, b in _runs(same):
            # 段尾去掉一个跟随滞后（stuck_lag_s）：起步时状态总要晚一点才动，那不是卡住
            e = b - int(math.ceil(cfg.stuck_lag_s * p.fps))
            if e - a >= L and np.ptp(p.action_deg[a : e + 1, i]) >= cfg.stuck_action_move_deg:
                hits.append(
                    {
                        "joint": p.names[i],
                        "start": int(a),
                        "end": int(b),
                        "seconds": round((b - a) / p.fps, 2),
                        "action_move_deg": round(float(np.ptp(p.action_deg[a : e + 1, i])), 1),
                    }
                )
    if not hits:
        return Check("state_stuck", "关节状态卡住", PASS, "", {"runs": 0})
    longest = max(h["seconds"] for h in hits)
    frames = len({(h["joint"], f) for h in hits for f in range(h["start"], h["end"])})
    ratio = frames / max(1, n * len(p.arm_idx))
    status = FAIL if (longest >= cfg.stuck_fail_s or ratio > 0.10) else WARN
    return Check(
        "state_stuck",
        "关节状态卡住",
        status,
        f"{len(hits)} 段：动作在变而状态一动不动，最长 {longest:.1f} s",
        {"runs": hits[:8], "longest_s": longest, "frame_ratio": round(ratio, 4)},
    )


def _best_lag(state: np.ndarray, action: np.ndarray, max_lag: int) -> tuple[int, float, float]:
    """状态跟随动作：找让 |state[t+k] − action[t] − 偏差| 最小的 k；返回 (k, RMS 误差, 偏差)。"""
    best = (0, float("inf"), 0.0)
    for k in range(0, max_lag + 1):
        s = state[k:] if k else state
        a = action[: len(s)]
        off = float(np.median(s - a))
        rms = float(np.sqrt(np.mean((s - a - off) ** 2)))
        if rms < best[1]:
            best = (k, rms, off)
    return best


def rule_tracking(p: Prepared, cfg: ScanConfig) -> Check:
    n = len(p.t)
    if n < 20 or not p.arm_idx or p.action_deg.shape != p.state_deg.shape:
        return Check("tracking", "动作与状态跟随", SKIPPED, "动作与状态维数不同或太短", {})
    moving = [i for i in p.arm_idx if np.ptp(p.action_deg[:, i]) >= 5.0 and np.ptp(p.state_deg[:, i]) >= 2.0]
    if len(moving) < 1:
        return Check("tracking", "动作与状态跟随", SKIPPED, "没有动起来的关节", {})
    corr = [float(np.corrcoef(p.state_deg[:, i], p.action_deg[:, i])[0, 1]) for i in moving]
    if float(np.median(corr)) < cfg.min_corr:
        return Check(
            "tracking",
            "动作与状态跟随",
            SKIPPED,
            "不适用：动作与状态不在同一空间（相关系数中位数过低）",
            {"median_corr": round(float(np.median(corr)), 3)},
        )
    max_lag = max(2, int(1.5 * p.fps))
    per = {}
    for i in moving:
        k, rms, off = _best_lag(p.state_deg[:, i], p.action_deg[:, i], max_lag)
        per[p.names[i]] = {"lag_s": round(k / p.fps, 3), "rms_deg": round(rms, 2), "offset_deg": round(off, 2)}
    w = np.array([np.ptp(p.action_deg[:, i]) for i in moving])
    lag = float(np.average([per[p.names[i]]["lag_s"] for i in moving], weights=w))
    rms = float(np.average([per[p.names[i]]["rms_deg"] for i in moving], weights=w))
    meas = {
        "lag_s": round(lag, 3),
        "rms_deg": round(rms, 2),
        "median_corr": round(float(np.median(corr)), 3),
        "per_joint": per,
    }
    msgs, status = [], PASS
    if lag > cfg.lag_fail_s or rms > cfg.follow_fail_deg:
        status = FAIL
    elif lag > cfg.lag_warn_s or rms > cfg.follow_warn_deg:
        status = WARN
    if status != PASS:
        msgs.append(f"滞后 {lag:.2f} s、跟随误差 {rms:.1f}°")
    return Check("tracking", "动作与状态跟随", status, "；".join(msgs), meas)


def rule_gripper_closed_empty(p: Prepared, cfg: ScanConfig, grip_range: Optional[tuple]) -> Check:
    """夹爪闭到底（读数落在数据集行程底部）——前后都张开过——期间手臂还移动了：携带的是空气，疑似空抓。
    开头和结尾夹爪本来就闭着，不算；夹住东西时夹爪停在中间位置，不会闭到底。"""
    cid, title = "gripper_closed_empty", "夹爪闭到底（疑似空抓）"
    if p.grip_idx is None or grip_range is None:
        return Check(cid, title, SKIPPED, "没有夹爪关节", {})
    lo, hi, flip = grip_range
    if hi - lo < 1e-6:
        return Check(cid, title, SKIPPED, "夹爪读数没有行程", {})
    g = p.state_deg[:, p.grip_idx]
    if flip:                                   # 这个数据集里“闭合”对应读数大的一端：翻转后统一按“小 = 闭”处理
        g = lo + hi - g
    closed = g <= lo + cfg.grip_closed_frac * (hi - lo)
    opened = g >= lo + cfg.grip_open_frac * (hi - lo)
    L = int(math.ceil(cfg.grip_hold_s * p.fps))
    hits = []
    for a, b in _runs(closed):
        if b - a < L or not opened[:a].any() or not opened[b:].any():     # 前后都要张开过
            continue
        other = max((float(np.ptp(p.state_deg[a:b, i])) for i in p.arm_idx), default=0.0)
        if other >= cfg.grip_other_travel_deg:
            hits.append({"start": int(a), "end": int(b), "seconds": round((b - a) / p.fps, 2),
                         "other_travel_deg": round(other, 1)})
    if hits:
        return Check(cid, title, WARN, f"{len(hits)} 段：夹爪闭到底、前后都张开过，期间手臂移动 "
                     f"≥ {cfg.grip_other_travel_deg:g}°", {"runs": hits[:6]})
    return Check(cid, title, PASS, "", {})


def rule_length_outlier(lengths: list[int], idx: int, cfg: ScanConfig) -> Check:
    if len(lengths) < cfg.length_min_episodes:
        return Check("length_outlier", "条长离群", SKIPPED, f"数据集条数不足 {cfg.length_min_episodes}", {})
    x = np.log(np.maximum(np.asarray(lengths, dtype=np.float64), 1.0))
    med = float(np.median(x))
    mad = float(np.median(np.abs(x - med))) * 1.4826
    if mad < 1e-9:
        return Check("length_outlier", "条长离群", PASS, "", {"median_len": int(np.exp(med))})
    z = float((x[idx] - med) / mad)
    meas = {"length": int(lengths[idx]), "median_len": int(round(math.exp(med))), "robust_z": round(z, 2)}
    if abs(z) > cfg.length_z:
        return Check(
            "length_outlier",
            "条长离群",
            WARN,
            f"条长 {lengths[idx]} 帧，数据集中位数 {meas['median_len']} 帧（稳健 z = {z:.1f}）",
            meas,
        )
    return Check("length_outlier", "条长离群", PASS, "", meas)


def video_signals(frames: list[np.ndarray]) -> dict:
    """每个抽样帧的平均亮度、过曝像素占比、与上一帧的灰度平均绝对差。"""
    import cv2

    luma, over, diff, prev = [], [], [], None
    for fr in frames:
        g = cv2.cvtColor(cv2.resize(fr, (80, 60), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
        luma.append(float(g.mean()))
        over.append(float((g >= 245.0).mean()))
        diff.append(0.0 if prev is None else float(np.abs(g - prev).mean()))
        prev = g
    return {"luma": np.asarray(luma), "over": np.asarray(over), "diff": np.asarray(diff)}


def rules_video(p: Prepared, cam: str, times: list[float], sig: dict, cfg: ScanConfig) -> list[Check]:
    t = np.asarray(times)
    out = []
    # 冻帧：相邻抽样帧几乎一样，持续 ≥ freeze_s，且这期间关节在动
    still = sig["diff"] < cfg.video_freeze_diff
    still[0] = False
    hits = []
    for a, b in _runs(still):
        dur = float(t[min(b, len(t) - 1)] - t[max(a - 1, 0)])
        lo, hi = int(t[max(a - 1, 0)] * p.fps), min(len(p.t) - 1, int(t[min(b, len(t) - 1)] * p.fps) + 1)
        move = max((float(np.ptp(p.state_deg[lo : hi + 1, i])) for i in p.arm_idx), default=0.0)
        if dur >= cfg.video_freeze_s and move >= cfg.video_freeze_move_deg:
            hits.append(
                {
                    "camera": cam,
                    "start_s": round(float(t[max(a - 1, 0)]), 2),
                    "seconds": round(dur, 2),
                    "joint_move_deg": round(move, 1),
                    "start": lo,
                    "end": hi,
                }
            )
    if hits:
        st = FAIL if max(h["seconds"] for h in hits) >= 2.0 else WARN
        out.append(
            Check(
                "video_freeze",
                "画面冻帧",
                st,
                f"{cam}：{len(hits)} 段画面不变（最长 {max(h['seconds'] for h in hits):.1f} s）而关节在动",
                {"runs": hits[:6]},
            )
        )
    else:
        out.append(Check("video_freeze", "画面冻帧", PASS, "", {"camera": cam}))
    for rid, title, bad, label in (
        ("video_dark", "画面黑帧", sig["luma"] < cfg.video_black_luma, "黑帧"),
        ("video_overexposed", "画面过曝", sig["over"] >= cfg.video_over_frac, "过曝帧"),
    ):
        ratio = float(bad.mean())
        meas = {
            "camera": cam,
            "ratio": round(ratio, 3),
            "samples": int(bad.size),
            "runs": [
                {
                    "start_s": round(float(t[a]), 2),
                    "seconds": round(float(t[min(b, len(t)) - 1] - t[a]) + 1 / cfg.video_sample_fps, 2),
                }
                for a, b in _runs(bad)[:6]
            ],
        }
        if ratio >= 0.5:
            out.append(Check(rid, title, FAIL, f"{cam}：{ratio:.0%} 的抽样帧是{label}", meas))
        elif ratio >= cfg.video_flag_ratio:
            out.append(Check(rid, title, WARN, f"{cam}：{ratio:.0%} 的抽样帧是{label}", meas))
        else:
            out.append(Check(rid, title, PASS, "", meas))
    return out


def rule_video_window(ds: LeRobotData, ep: EpisodeRef, cam: str) -> Optional[Check]:
    """v3：视频时间窗长度应约等于条长。v2 由现成的 video 检查按帧数核对，这里不重复。"""
    ref = ep.videos.get(cam)
    if not ds.v3 or ref is None or ref.to_ts is None:
        return None
    expect = ep.length / ds.fps
    got = ref.to_ts - ref.from_ts
    if abs(got - expect) > 1.5 / ds.fps:
        return Check(
            "video_window",
            "视频时间窗与数据帧数",
            FAIL,
            f"{cam}：视频窗 {got:.2f} s，数据 {ep.length} 帧 = {expect:.2f} s",
            {"camera": cam},
        )
    return Check("video_window", "视频时间窗与数据帧数", PASS, "", {"camera": cam})


# ───────── 单条体检 ─────────
OFFLINE_NEW = {
    "state_stuck",
    "tracking",
    "length_outlier",
    "gripper_closed_empty",
    "video_freeze",
    "video_dark",
    "video_overexposed",
    "video_window",
}


def qc_config_for(fps: float, scan: ScanConfig) -> ArmQCConfig:
    c = ArmQCConfig()
    c.min_motion_ticks = scan.min_motion_deg * TICKS_PER_DEG
    c.max_jump_ticks = scan.max_speed_deg_s / fps * TICKS_PER_DEG
    c.min_duration_s, c.max_duration_s = scan.min_duration_s, scan.max_duration_s
    c.joint_rate_tolerance = 0.10
    return c


def scan_episode(
    ds: LeRobotData,
    p: Prepared,
    *,
    scan: ScanConfig,
    lengths: list[int],
    idx: int,
    grip_range: Optional[tuple],
    fingerprints: dict,
    video_samples: Optional[dict] = None,
) -> dict:
    """返回与 `run_arm_qc` 同形状的报告，外加每条检查的 `offline_new` 标记。
    `video_samples`：{相机名: (抽样时间, 帧)}，没下载视频就是 None（视频相关规则记“未评估”）。"""
    videos: dict[str, VideoInfo] = {}
    skip = dict(SKIP_NO_FIELD)
    if not ds.v3:
        for cam, ref in p.episode.videos.items():
            if ds.has_video(ref):
                try:
                    v = probe_mp4(ds.video_path(ref))
                    videos[cam] = v
                except Mp4Error:
                    pass
    ep = build_arm_episode(p, videos)
    fp = af.arm_trajectory_fingerprint(ep)
    hits = [{"kind": "trajectory", "episode_id": fingerprints[fp]}] if fp and fp in fingerprints else []
    if fp:
        fingerprints.setdefault(fp, ep.manifest.episode_id)
    if not videos:
        skip["video"] = "没有下载这一条的视频" if not ds.v3 else "v3 视频合并存放，改用时间窗核对"
    rep = run_arm_qc(ep, qc_config_for(p.fps, scan), ArmQCContext(duplicate_hits=hits), skip=skip)
    extra = [
        rule_state_stuck(p, scan),
        rule_tracking(p, scan),
        rule_length_outlier(lengths, idx, scan),
        rule_gripper_closed_empty(p, scan, grip_range),
    ]
    if ds.v3:
        for cam in p.episode.videos:
            c = rule_video_window(ds, p.episode, cam)
            if c is not None:
                extra.append(c)
    if video_samples:
        for cam, (times, frames) in video_samples.items():
            extra += rules_video(p, cam, times, video_signals(frames), scan)
    else:
        for rid, title in (("video_freeze", "画面冻帧"), ("video_dark", "画面黑帧"), ("video_overexposed", "画面过曝")):
            extra.append(Check(rid, title, SKIPPED, "没有下载这一条的视频，未评估", {}))
    rep["checks"] += [c.to_dict() for c in extra]
    merged: dict[str, Any] = {}
    for c in rep["checks"]:  # 同一规则多路相机：取最坏的一路
        old = merged.get(c["id"])
        rank = {FAIL: 3, WARN: 2, PASS: 1, SKIPPED: 0}
        if old is None or rank[c["status"]] > rank[old["status"]]:
            merged[c["id"]] = c
    rep["checks"] = list(merged.values())
    for c in rep["checks"]:
        c["offline_new"] = c["id"] in OFFLINE_NEW
    st = {c["status"] for c in rep["checks"]}
    rep["verdict"] = "rejected" if FAIL in st else "needs_review" if WARN in st else "passed"
    rep["failed_checks"] = [c["id"] for c in rep["checks"] if c["status"] == FAIL]
    rep["warned_checks"] = [c["id"] for c in rep["checks"] if c["status"] == WARN]
    rep["rules_version"] = SCAN_RULES_VERSION
    rep["episode_id"] = ep.manifest.episode_id
    rep["thresholds"] = {**rep.get("thresholds", {}), "scan": scan.to_dict()}
    return _json_safe(rep)


def grip_range_of(ds: LeRobotData, prepared: list[Prepared]) -> Optional[tuple]:
    """(行程下端, 上端, 是否翻转)。夹爪方向因机器人而异，用“每条开头夹爪所在的一端 = 闭合”来判断。"""
    gi = prepared[0].grip_idx if prepared else None
    if gi is None:
        return None
    vals = np.concatenate([q.state_deg[:, gi] for q in prepared])
    lo, hi = float(np.quantile(vals, 0.01)), float(np.quantile(vals, 0.99))
    starts = float(np.median([q.state_deg[:5, gi].mean() for q in prepared]))
    return lo, hi, abs(starts - hi) < abs(starts - lo)


def scan_dataset(
    ds: LeRobotData,
    *,
    label: str,
    scan: Optional[ScanConfig] = None,
    episodes: Optional[list[int]] = None,
    video_provider=None,
    max_unit_samples: int = 60,
) -> dict:
    """体检一个数据集。`episodes`：只查这些条（序号）；`video_provider(ds, ep, cam)` → (times, frames) 或 None。"""
    scan = scan or ScanConfig()
    refs = [e for e in ds.episodes if episodes is None or e.index in set(episodes)]
    if not refs:
        raise LeRobotReadError("没有可查的条")
    # 单位：用前若干条的状态判断
    samp = np.concatenate([ds.arrays(e)["state"][::5] for e in refs[:max_unit_samples]])
    unit = detect_unit(samp)
    prepared = [prepare(ds, e, unit, label) for e in refs]
    all_len = [e.length for e in ds.episodes]
    len_idx = {e.index: i for i, e in enumerate(ds.episodes)}
    grip_range = grip_range_of(ds, prepared)
    fps_set = fingerprints = {}
    reports = []
    for q in prepared:
        vs = None
        if video_provider is not None:
            vs = {}
            for cam in q.episode.videos:
                got = video_provider(ds, q.episode, cam)
                if got is not None:
                    vs[cam] = got
            vs = vs or None
        reports.append(
            scan_episode(
                ds,
                q,
                scan=scan,
                lengths=all_len,
                idx=len_idx[q.episode.index],
                grip_range=grip_range,
                fingerprints=fingerprints,
                video_samples=vs,
            )
        )
    del fps_set
    return {
        "dataset": label,
        "version": ds.version,
        "fps": ds.fps,
        "robot_type": ds.robot_type,
        "unit": unit,
        "joint_names": ds.state_names,
        "episodes_total": len(ds.episodes),
        "episodes_scanned": len(reports),
        "frames_scanned": int(sum(q.episode.length for q in prepared)),
        "grip_range": grip_range,
        "reports": reports,
    }


def decode_samples(ds: LeRobotData, ep: EpisodeRef, cam: str, scan: ScanConfig) -> Optional[tuple]:
    """抽样解一条的一路视频：返回 (抽样时间, 帧)；视频没下载返回 None；OpenCV 解不了抛 LeRobotReadError。"""
    ref = ep.videos.get(cam)
    if ref is None or not ds.has_video(ref):
        return None
    step = max(1, int(round(ds.fps / scan.video_sample_fps)))
    end = None if ref.to_ts is None else ref.to_ts
    return read_video_frames(ds.video_path(ref), ref.from_ts, end, step_frames=step, size=(160, 120))
