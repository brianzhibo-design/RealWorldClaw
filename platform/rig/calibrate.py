"""到货第一天的标定：零位、行程、方向，结果写成标定文件，再应用到配置。

流程（真机上都要人在旁边）：
1. 关掉所有关节的扭矩，把臂摆到“零位姿态”（设计图里的自然下垂）；`capture_zero` 读各关节当前刻度当零位。
2. 逐关节慢速手动掰到两端；`sweep_range` 在这段时间里记最小、最大刻度。
3. `detect_direction`：按设计图规定的“正方向”掰一下，看刻度是增还是减，决定 `invert`。
4. `build_calibration` 汇总，`apply_calibration` 把零位、方向写回配置并按软件限位（度）重算限位刻度。
若 1:345 的舵机断扭矩后掰不动，行程会明显小于设计限位——`warnings` 里会写出来，这是到货当天要看的一项。
**没有在真机上跑过。**
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Callable, Optional

from .config import RigConfig

SCHEMA = "rwc-rig-calibration/0.1"


def capture_zero(bus, config: RigConfig, *, torque_off: bool = True) -> dict[str, int]:
    if torque_off:
        bus.set_torque(False)
    states = {s.servo_id: s for s in bus.read_states()}
    missing = [j.name for j in config.joints if j.servo_id not in states]
    if missing:
        raise RuntimeError(f"读不到这些关节：{missing}")
    return {j.name: states[j.servo_id].position for j in config.joints}


def sweep_range(bus, config: RigConfig, clock, *, duration_s: float = 20.0, step_s: float = 0.02,
                on_tick: Optional[Callable[[int], None]] = None) -> dict[str, tuple]:
    """在 duration_s 内反复读位置，返回每个关节见到的 (最小, 最大) 刻度。期间人手把关节掰到两端。"""
    bus.set_torque(False)
    lo: dict[int, int] = {}
    hi: dict[int, int] = {}
    t_end = clock.now_ns() + int(duration_s * 1e9)
    while clock.now_ns() < t_end:
        for s in bus.read_states():
            lo[s.servo_id] = min(lo.get(s.servo_id, s.position), s.position)
            hi[s.servo_id] = max(hi.get(s.servo_id, s.position), s.position)
        if on_tick:
            on_tick(clock.now_ns())
        clock.sleep_until(clock.now_ns() + int(step_s * 1e9))
    return {j.name: (lo[j.servo_id], hi[j.servo_id]) for j in config.joints if j.servo_id in lo}


def detect_direction(before: int, after: int, min_move_ticks: int = 50) -> Optional[bool]:
    """按设计图规定的正方向掰一下之后：刻度增大 → invert=False；减小 → invert=True；没动够 → None。"""
    d = after - before
    if abs(d) < min_move_ticks:
        return None
    return d < 0


def build_calibration(config: RigConfig, zero: dict, ranges: dict, *, invert: Optional[dict] = None,
                      operator: str = "", note: str = "") -> dict:
    invert = invert or {}
    joints, warnings = [], []
    for j in config.joints:
        if j.name not in zero:
            continue
        lo, hi = ranges.get(j.name, (None, None))
        span_deg = None if lo is None else round((hi - lo) * 360.0 / 4096.0, 1)
        design_span = None if not j.limit_deg else j.limit_deg[1] - j.limit_deg[0]
        if span_deg is not None and design_span and span_deg < 0.8 * design_span:
            warnings.append(f"{j.name}：手动掰到的行程只有 {span_deg}°，不到设计限位 {design_span}° 的 80%"
                            f"（掰不动，或者没掰到头）")
        if j.name in invert and invert[j.name] is None:
            warnings.append(f"{j.name}：方向没有判断出来（动得太少）")
        joints.append({"name": j.name, "servo_id": j.servo_id, "zero_ticks": int(zero[j.name]),
                       "invert": bool(invert[j.name]) if invert.get(j.name) is not None else j.invert,
                       "observed_min_ticks": lo, "observed_max_ticks": hi, "observed_span_deg": span_deg,
                       "design_limit_deg": j.limit_deg})
    return {"schema": SCHEMA, "joints": joints, "warnings": warnings, "operator": operator, "note": note,
            "config_status_before": config.config_status}


def apply_calibration(config: RigConfig, cal: dict) -> RigConfig:
    """零位、方向写回配置，并按软件限位（度）重算限位刻度；标定过的配置状态改为 calibrated_unverified_limits。"""
    cfg = copy.deepcopy(config)
    by_name = {j["name"]: j for j in cal["joints"]}
    for j in cfg.joints:
        c = by_name.get(j.name)
        if c is None:
            continue
        j.zero_ticks, j.invert = int(c["zero_ticks"]), bool(c["invert"])
        j.apply_limit_deg()
    cfg.config_status = "calibrated_limits_not_hardware_checked"
    return cfg


def save_calibration(cal: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(cal, indent=2, ensure_ascii=False), encoding="utf-8")


def load_calibration(path: str | Path) -> dict:
    cal = json.loads(Path(path).read_text(encoding="utf-8"))
    if cal.get("schema") not in (SCHEMA, PAIR_SCHEMA):
        raise ValueError("不是 rwc-rig-calibration/0.1 或 rwc-teleop-calibration/0.1 标定文件")
    return cal


# ───────── 主从臂成对标定（SO-101） ─────────
PAIR_SCHEMA = "rwc-teleop-calibration/0.1"


class _Joints:
    """让主臂的关节表也能传给 `capture_zero` / `sweep_range`（它们只用 `.joints`）。"""

    def __init__(self, joints) -> None:
        self.joints = joints


def build_pair_calibration(config: RigConfig, zero_f: dict, zero_l: dict, range_f: dict, range_l: dict,
                           pose_b_f: dict, pose_b_l: dict, *, operator: str = "", note: str = "",
                           inset_ticks: int = 20) -> dict:
    """成对标定。流程（两条臂都断扭矩、人手摆姿态）：
    1. 两臂摆到同一个“零位姿态”（设计图规定），各读一次刻度 → `zero_*`；
    2. 逐个关节掰到两端 → `range_*`（先从臂、再主臂）；
    3. 两臂都摆到同一个“姿态 B”（每个关节离开零位至少约 30°，方向按设计图规定的正方向）→ `pose_b_*`，
       由零位到姿态 B 的刻度变化判定各自的方向（`invert`），这样两臂的“正方向”一致。
    夹爪没有可比的角度：只用 `range_*` 的 [min, max]，按行程比例映射。"""
    assert config.leader is not None
    warnings: list[str] = []
    joints = []
    lead = {j.name: j for j in config.leader.joints}
    for fj in config.joints:
        lj = lead[fj.name]
        row = {"name": fj.name, "follower_servo_id": fj.servo_id, "leader_servo_id": lj.servo_id,
               "leader_reduction": lj.reduction, "follower_reduction": fj.reduction}
        for side, jc, zero, rng, pose in (("follower", fj, zero_f, range_f, pose_b_f),
                                          ("leader", lj, zero_l, range_l, pose_b_l)):
            lo, hi = rng.get(fj.name, (None, None))
            inv = None if fj.kind == "gripper" else detect_direction(zero[fj.name], pose[fj.name])
            if fj.kind != "gripper" and inv is None:
                warnings.append(f"{fj.name}（{side}）：零位到姿态 B 动得太少，方向没有判断出来")
            row[side] = {"zero_ticks": int(zero[fj.name]), "invert": jc.invert if inv is None else inv,
                         "observed_min_ticks": lo, "observed_max_ticks": hi,
                         "observed_span_deg": None if lo is None else round((hi - lo) * 360.0 / 4096.0, 1)}
        if fj.kind != "gripper":
            span_f = abs(pose_b_f[fj.name] - zero_f[fj.name])
            span_l = abs(pose_b_l[fj.name] - zero_l[fj.name])
            if abs(span_f - span_l) * 360.0 / 4096.0 > 15.0:
                warnings.append(f"{fj.name}：两臂的姿态 B 相差 {abs(span_f - span_l) * 360.0 / 4096.0:.0f}° 以上，"
                                f"两臂摆的姿态可能不一致，重做")
        design = None if not fj.limit_deg else fj.limit_deg[1] - fj.limit_deg[0]
        s = row["follower"]["observed_span_deg"]
        if s is not None and design and s < 0.8 * design:
            warnings.append(f"{fj.name}（follower）：掰到的行程 {s}° 不到资料值 {design}° 的 80%")
        joints.append(row)
    return {"schema": PAIR_SCHEMA, "joints": joints, "warnings": warnings, "inset_ticks": inset_ticks,
            "operator": operator, "note": note, "config_status_before": config.config_status}


def apply_pair_calibration(config: RigConfig, cal: dict) -> RigConfig:
    """零位、方向写回主从两条臂；从臂限位 = 实测行程向内缩 `inset_ticks`；主臂 [min, max] = 实测行程。"""
    cfg = copy.deepcopy(config)
    by = {j["name"]: j for j in cal["joints"]}
    inset = int(cal.get("inset_ticks", 20))
    for jc, side in [(j, "follower") for j in cfg.joints] + [(j, "leader") for j in cfg.leader.joints]:
        c = by.get(jc.name)
        if c is None:
            continue
        s = c[side]
        jc.zero_ticks, jc.invert = int(s["zero_ticks"]), bool(s["invert"])
        if s["observed_min_ticks"] is not None:
            lo, hi = int(s["observed_min_ticks"]), int(s["observed_max_ticks"])
            if side == "follower":
                jc.min_ticks, jc.max_ticks = min(lo + inset, hi), max(hi - inset, lo)
                if jc.hard_limit and jc.limit_deg:           # 必须守的限位：只能再收窄，不能被实测行程放宽
                    soft = copy.deepcopy(jc)
                    soft.apply_limit_deg()                   # 按新的零位和方向重算 limit_deg 对应的刻度
                    jc.min_ticks, jc.max_ticks = max(jc.min_ticks, soft.min_ticks), min(jc.max_ticks, soft.max_ticks)
                    if jc.min_ticks > jc.max_ticks:          # 实测行程和限位没有交集：只认限位
                        jc.min_ticks, jc.max_ticks = soft.min_ticks, soft.max_ticks
                if jc.kind == "gripper":
                    jc.closed_ticks, jc.open_ticks = jc.min_ticks, jc.max_ticks
            else:
                jc.min_ticks, jc.max_ticks = lo, hi
    cfg.config_status = "calibrated_limits_not_hardware_checked"
    return cfg


def apply_any(config: RigConfig, cal: dict) -> RigConfig:
    return apply_pair_calibration(config, cal) if cal.get("schema") == PAIR_SCHEMA else apply_calibration(config, cal)
