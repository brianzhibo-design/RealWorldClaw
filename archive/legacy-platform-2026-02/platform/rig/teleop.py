"""主从遥操作：读主臂位置，写到从臂当目标位置；主臂记成动作，从臂记成状态。

- **映射**：普通关节按角度映射（主臂刻度 → 弧度（用主臂的零位和方向）→ 从臂刻度（用从臂的零位和方向））。
  两条总线上的舵机都是读输出轴的编码器（每圈 4096 刻度，**未在实物上核对**），所以主臂各关节减速比不同
  **不影响映射**，减速比只影响主臂拖起来的手感和保持力；配置里照实记下，标定文件和采集包里都带上。
  夹爪按“行程比例”映射：主臂夹爪的 [min, max] 刻度 → 从臂夹爪的 [min, max] 刻度（两边夹爪机构不同，角度没有可比性）。
- **启动**：开始前主从位置差超过 `max_start_gap_ticks` 就拒绝启动（先把主臂摆到从臂旁边）；开始后
  `soft_start_s` 内从臂从当前位置缓慢过渡到主臂位置；之后每个周期目标最多变化 `max_step_ticks`（限速），
  并限在从臂的限位刻度内。
- **记录**：从臂的读数照旧记在 joints.csv（状态）；主臂映射到从臂刻度后的位置记在 `<关节>_goal` 列（动作，
  只限在 0–4095 内，不做限速和限位，所以动作就是主臂实际位置）。这一列记的是“读这一行状态时正在生效的上一周期命令”，
  与状态相差一个采样周期（50 Hz 时 20 ms），导出时没有再对齐（未处理）。
- **保护**：每个周期用 `ReplayGuard` 检查从臂的负载和单舵机电流（阈值按关节分开设）和软件停止键；
  触发就关从臂扭矩并结束这一条。读不到主臂连续 `lost_samples` 个周期：保持从臂扭矩、结束这一条、记 `protection_stop`。
- 示教键、夹爪键（给了 `gripper` 输入时从臂夹爪改由键盘开合，不跟主臂）、软件停止键的用法与拖动示教相同。

**没有在真机上跑过**；总线耗时是按字节数算的估算，真机未实测。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from api.collection import arm_format as af

from . import feetech as ft
from .config import JointConfig
from .gripper import GripperController, GripperInput
from .protection import ReplayGuard
from .recorder import EpisodeMeta
from .teach import ButtonSource, TeachTimeout


class TeleopError(RuntimeError):
    pass


def map_leader_to_follower(leader: JointConfig, follower: JointConfig, leader_ticks: float) -> float:
    """主臂刻度 → 从臂刻度（未限幅）。"""
    if follower.kind == "gripper":
        span = leader.max_ticks - leader.min_ticks
        frac = 0.0 if span <= 0 else (leader_ticks - leader.min_ticks) / span
        return follower.min_ticks + frac * (follower.max_ticks - follower.min_ticks)
    return follower.from_rad(leader.to_rad(leader_ticks))


def map_follower_to_leader(leader: JointConfig, follower: JointConfig, follower_ticks: float) -> float:
    """`map_leader_to_follower` 的反函数（模拟里把主臂摆到从臂旁边用）。"""
    if follower.kind == "gripper":
        span = follower.max_ticks - follower.min_ticks
        frac = 0.0 if span <= 0 else (follower_ticks - follower.min_ticks) / span
        return leader.min_ticks + frac * (leader.max_ticks - leader.min_ticks)
    return leader.from_rad(follower.to_rad(follower_ticks))


class TeleopController:
    def __init__(self, recorder, follower_bus, leader_bus, config, clock, *, lost_samples: int = 10) -> None:
        if config.leader is None:
            raise TeleopError("配置里没有主臂")
        self.recorder, self.bus, self.leader_bus, self.config, self.clock = (
            recorder,
            follower_bus,
            leader_bus,
            config,
            clock,
        )
        self.lost_samples = lost_samples
        by_name = {j.name: j for j in config.leader.joints}
        missing = [j.name for j in config.joints if j.name not in by_name]
        if missing:
            raise TeleopError(f"主臂缺少这些关节：{missing}")
        self.pairs = [(by_name[j.name], j) for j in config.joints]  # (主臂关节, 从臂关节)

    # —— 映射与启动检查 ——
    def leader_goals(self, leader_states: list) -> Optional[dict]:
        """{从臂舵机 ID: 映射后的从臂刻度（只限在 0–4095）}；主臂有关节没读到返回 None。"""
        pos = {s.servo_id: s.position for s in leader_states}
        out = {}
        for lj, fj in self.pairs:
            if lj.servo_id not in pos:
                return None
            out[fj.servo_id] = max(0, min(4095, int(round(map_leader_to_follower(lj, fj, pos[lj.servo_id])))))
        return out

    def start_gap(self) -> dict:
        goals = self.leader_goals(self.leader_bus.read_states())
        if goals is None:
            raise TeleopError("读不到主臂的全部关节")
        cur = {s.servo_id: s.position for s in self.bus.read_states()}
        names = {j.servo_id: j.name for j in self.config.joints}
        return {names[i]: int(goals[i] - cur[i]) for i in goals if i in cur}

    # —— 一条遥操作采集 ——
    def teleop(
        self,
        out_dir: Path,
        meta: EpisodeMeta,
        button: ButtonSource,
        *,
        wait_timeout_s: float = 30.0,
        max_duration_s: float = 120.0,
        gripper: Optional[GripperInput] = None,
        soft_stop=None,
        current=None,
        dry_run: bool = False,
    ) -> Path:
        cfg, tc = self.config, self.config.teleop
        self.leader_bus.set_torque(False)       # 主臂不带电机出力，操作者才掰得动（LeRobot so_leader 连上后也先关）
        deadline = self.clock.now_ns() + int(wait_timeout_s * 1e9)
        while not button.consume_press():
            if self.clock.now_ns() > deadline:
                raise TeachTimeout("没有等到示教键")
            self.clock.sleep_until(self.clock.now_ns() + 10_000_000)
        gap = self.start_gap()
        worst = max(abs(v) for v in gap.values())
        if worst > tc.max_start_gap_ticks and not dry_run:
            raise TeleopError(
                f"主从位置差太大（最大 {worst} 刻度 > {tc.max_start_gap_ticks}）：先把主臂摆到从臂旁边 {gap}"
            )
        guard = ReplayGuard(
            cfg.protection,
            cfg.load_mask,
            cfg.joints,
            soft_stop=soft_stop,
            current=current,
            current_ma_per_lsb=cfg.current_ma_per_lsb,
        )
        start = {s.servo_id: s.position for s in self.bus.read_states()}
        by_id = {fj.servo_id: fj for _, fj in self.pairs}
        grip = None
        grip_joint = next((fj for _, fj in self.pairs if fj.kind == "gripper"), None)
        if gripper is not None and grip_joint is not None and not dry_run:
            grip = GripperController(
                grip_joint, self.bus, self.clock, self.recorder, gripper, start_ticks=start[grip_joint.servo_id]
            )
        sent = {i: float(v) for i, v in start.items()}
        state = {"t0": None, "lost": 0, "follower_lost": 0, "clamped": 0, "tripped": None, "stopped": False}
        t_limit = self.clock.now_ns() + int(max_duration_s * 1e9)
        self.recorder.goal_ids = [j.servo_id for j in cfg.joints]
        if not dry_run:
            self.bus.set_torque(True)  # 先锁住从臂当前位置（目标位置 = 当前位置）
        self.recorder.add_event("torque_on", {"ids": [j.servo_id for j in cfg.joints]})
        self.recorder.add_event("leader_torque_off", {"ids": [j.servo_id for j in cfg.leader.joints]})
        self.recorder.add_event("teach_start", {"mode": "teleop", "dry_run": dry_run, "start_gap_ticks": gap})
        self.recorder.recording_extra["teleop"] = {
            "max_step_ticks": tc.max_step_ticks,
            "soft_start_s": tc.soft_start_s,
            "dry_run": dry_run,
            "start_gap_ticks": gap,
            "leader_reduction": {lj.name: lj.reduction for lj, _ in self.pairs},
            "leader_zero_ticks": {lj.name: lj.zero_ticks for lj, _ in self.pairs},
            "placeholder_thresholds": True,
        }

        def trip(cause: str, detail: dict, torque_off: bool) -> None:
            if torque_off and not dry_run:
                try:
                    self.bus.set_torque(False)
                except Exception as exc:
                    detail["torque_off_error"] = str(exc)
            elif not torque_off and cause == "soft_stop" and not dry_run:    # 软件停止：停在当前位置，保持扭矩
                try:
                    self.bus.write_positions({s.servo_id: s.position for s in self.recorder.last_states})
                except Exception as exc:
                    detail["hold_error"] = str(exc)
            detail["torque_off"] = torque_off
            state["tripped"] = {"cause": cause, "detail": detail}
            kind = "soft_stop" if cause == "soft_stop" else "protection_stop"
            self.recorder.add_event(kind, {"cause": cause, "detail": detail})
            if torque_off:
                self.recorder.add_event("torque_off")

        follower_ids = {j.servo_id for j in cfg.joints}

        def on_tick(now_ns: int) -> None:
            if state["tripped"]:
                return
            if {s.servo_id for s in self.recorder.last_states} != follower_ids:
                # 读不到从臂（断电急停后、线松了）：连续这么多个周期就结束这一条，别再给一块断电的臂写目标位置——
                # 重新上电时舵机若一收到目标就上扭矩，从臂会直接冲到主臂的姿态。
                state["follower_lost"] += 1
                if state["follower_lost"] >= self.lost_samples:
                    trip("follower_lost", {"missed_samples": state["follower_lost"]}, False)
                return
            state["follower_lost"] = 0
            t = guard.check(self.recorder.last_states)
            if t is not None:
                trip(t.cause, dict(t.detail), t.cause != "soft_stop")
                return
            leader = self.leader_goals(self.leader_bus.read_states())
            if leader is None:
                state["lost"] += 1
                if state["lost"] >= self.lost_samples:
                    trip("leader_lost", {"missed_samples": state["lost"]}, False)
                return
            state["lost"] = 0
            if state["t0"] is None:
                state["t0"] = now_ns
            ramp = 1.0 if tc.soft_start_s <= 0 else min(1.0, (now_ns - state["t0"]) / 1e9 / tc.soft_start_s)
            targets = {}
            for sid, fj in by_id.items():
                if grip is not None and fj is grip_joint:
                    continue
                want = start[sid] * (1 - ramp) + leader[sid] * ramp
                lim = max(-tc.max_step_ticks, min(tc.max_step_ticks, want - sent[sid]))
                new = max(fj.min_ticks, min(fj.max_ticks, sent[sid] + lim))
                if new != sent[sid] + lim:
                    state["clamped"] += 1
                sent[sid] = new
                targets[sid] = int(round(new))
            if grip is not None:
                grip.tick(now_ns)
            if targets and not dry_run:
                self.bus.write_positions(targets)
            for sid, v in leader.items():  # 动作 = 主臂位置；键盘接管的夹爪记键盘命令
                if not (grip is not None and by_id[sid] is grip_joint):
                    self.recorder.goal_cmd[sid] = v

        def stop() -> bool:
            if state["tripped"]:
                return True
            if button.consume_press() or self.clock.now_ns() >= t_limit:
                self.recorder.add_event("teach_end")
                state["stopped"] = True
                return True
            return False

        path = self.recorder.record(out_dir, meta, stop=stop, on_tick=on_tick)
        mp = path / af.MANIFEST_NAME
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["recording"]["protection"] = {**guard.summary(), "tripped": state["tripped"]}
        m["recording"]["teleop"]["clamped_samples"] = state["clamped"]
        mp.write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
        return path


def bus_budget(config, *, address_len: int = ft.STATE_BLOCK_LEN, per_servo_turnaround_us: float = 100.0) -> dict:
    """按字节数估算一个周期里总线上要花的时间（微秒）：读主臂 + 读从臂 + 写从臂目标。
    两条总线是两个独立串口，但这里按顺序相加（保守）。`per_servo_turnaround_us` 是每个舵机应答前的延迟，
    **假设值**；真机上要用 `bus_read_us` 实测核对。"""

    def read_us(ids, baud):
        req = len(ft.build_sync_read(ids, ft.ADDR_PRESENT_POSITION, address_len))
        resp = len(ids) * (6 + address_len)
        return (req + resp) * 10 / baud * 1e6 + len(ids) * per_servo_turnaround_us

    ids_f = [j.servo_id for j in config.joints]
    ids_l = [j.servo_id for j in config.leader.joints] if config.leader else []
    w = len(ft.build_sync_write(ft.ADDR_GOAL_POSITION, [(i, b"\0\0") for i in ids_f])) * 10 / config.bus.baudrate * 1e6
    lead = read_us(ids_l, config.leader.bus.baudrate) if ids_l else 0.0
    out = {
        "leader_read_us": round(lead, 1),
        "follower_read_us": round(read_us(ids_f, config.bus.baudrate), 1),
        "follower_write_us": round(w, 1),
    }
    out["total_us"] = round(sum(out.values()), 1)
    out["period_us"] = round(1e6 / config.sample_hz, 1)
    out["duty"] = round(out["total_us"] / out["period_us"], 3)
    out["assumed_turnaround_us_per_servo"] = per_servo_turnaround_us
    out["max_rate_hz_estimate"] = int(1e6 / out["total_us"]) if out["total_us"] else None
    return out


def dry_run_table(
    controller: "TeleopController", clock, *, duration_s: float = 10.0, step_s: float = 0.2
) -> list[dict]:
    """只读：每隔 `step_s` 读一次主臂和从臂，给出映射后的目标位置与差值，**不写从臂**。
    用来在通电前核对方向和映射：动一个主臂关节，看对应的从臂目标是不是朝期望的方向变。"""
    rows, t_end = [], clock.now_ns() + int(duration_s * 1e9)
    names = {j.servo_id: j.name for j in controller.config.joints}
    while clock.now_ns() < t_end:
        goals = controller.leader_goals(controller.leader_bus.read_states())
        cur = {s.servo_id: s.position for s in controller.bus.read_states()}
        if goals is not None:
            rows.append(
                {
                    "t_s": round(clock.now_ns() / 1e9, 2),
                    **{
                        names[i]: {"target": goals[i], "follower": cur.get(i), "diff": goals[i] - cur.get(i, goals[i])}
                        for i in goals
                    },
                }
            )
        clock.sleep_until(clock.now_ns() + int(step_s * 1e9))
    return rows
