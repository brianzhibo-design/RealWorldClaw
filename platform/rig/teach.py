"""拖动示教与重放。

按一次示教键：关掉所有舵机的扭矩（人可以直接拖臂）并开始录制；再按一次：打开扭矩（臂锁在当前位置）、
结束录制，随后按记录下来的关节位置重放。重放时先用不超过速度上限的斜坡走到起点，再按记录的时间走轨迹，
所有目标位置按配置里的 `min_ticks / max_ticks` 限幅。

“再按一次”是否应当同时触发重放，设计上没有写明；这里默认触发（`auto_replay=True`），可以关掉。
**真机上的扭矩切换、重放跟随精度都未实测。**
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol

import numpy as np

from api.collection import arm_format as af

from .gripper import GripperController, GripperInput
from .protection import CurrentSensor, ReplayGuard
from .recorder import EpisodeMeta, EpisodeRecorder


class ButtonSource(Protocol):
    def consume_press(self) -> bool:
        """自上次调用以来有没有新的一次按下；消耗掉它。"""


class ScriptedButton:
    """按预定的台架时钟时刻“按下”。模拟与测试用。"""

    def __init__(self, clock, press_times_ns: list[int]) -> None:
        self.clock = clock
        self.pending = sorted(press_times_ns)

    def consume_press(self) -> bool:
        if self.pending and self.clock.now_ns() >= self.pending[0]:
            self.pending.pop(0)
            return True
        return False


class TeachTimeout(RuntimeError):
    pass


@dataclass
class ReplayResult:
    path: Path
    rms_error_ticks: dict            # 每个关节：重放读数与示教读数的均方根差（刻度）
    max_error_ticks: float
    aborted: Optional[dict] = None   # 被保护或软件停止键打断时：{"cause": ..., ...}；否则 None


def _trajectory(ep: af.ArmEpisode, use_goals: bool = False) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """关节轨迹（刻度）。`use_goals=True` 时，有命令列的关节（夹爪）用录下的命令而不是实测位置。"""
    table = ep.tables["joints"]
    t = (table.t_ns - table.t_ns[0]) / 1e9
    out = {}
    for n in ep.manifest.joint_names:
        pos = table.columns[f"{n}_pos"]
        goal = table.columns.get(af.goal_column(n)) if use_goals else None
        if goal is not None and (goal >= 0).any():
            ok = goal >= 0
            pos = np.interp(t, t[ok], goal[ok])
        out[n] = pos
    return t, out


class TeachController:
    def __init__(self, recorder: EpisodeRecorder, bus, config, clock, *, max_speed_ticks_s: float = 1500.0) -> None:
        self.recorder, self.bus, self.config, self.clock = recorder, bus, config, clock
        self.max_speed = max_speed_ticks_s

    def teach(self, out_dir: Path, meta: EpisodeMeta, button: ButtonSource, *, wait_timeout_s: float = 30.0,
              max_duration_s: float = 120.0, gripper: Optional[GripperInput] = None) -> Path:
        """等第一次按下 → 关扭矩并录制 → 第二次按下时开扭矩并结束。返回示教采集包目录。"""
        deadline = self.clock.now_ns() + int(wait_timeout_s * 1e9)
        while not button.consume_press():
            if self.clock.now_ns() > deadline:
                raise TeachTimeout("没有等到示教键")
            self.clock.sleep_until(self.clock.now_ns() + 10_000_000)
        off_ids = [j.servo_id for j in self.config.joints if j.teach_torque_off]
        hold_ids = [j.servo_id for j in self.config.joints if not j.teach_torque_off]
        if hold_ids:                                  # 夹爪等：保持扭矩（锁在当前位置）
            self.bus.set_torque(True, hold_ids)
        self.bus.set_torque(False, off_ids)
        self.recorder.add_event("torque_off", {"ids": off_ids, "held": hold_ids})
        self.recorder.add_event("teach_start")
        t_limit = self.clock.now_ns() + int(max_duration_s * 1e9)
        state = {"ended": False}
        on_tick = None
        held = [j for j in self.config.joints if not j.teach_torque_off and j.kind == "gripper"]
        if held and gripper is not None:                  # 夹爪开合：命令带斜坡、记进数据
            start = {s.servo_id: s.position for s in self.bus.read_states()}.get(held[0].servo_id)
            if start is not None:
                on_tick = GripperController(held[0], self.bus, self.clock, self.recorder, gripper,
                                            start_ticks=start).tick

        def stop() -> bool:
            if button.consume_press() or self.clock.now_ns() >= t_limit:
                self.bus.set_torque(True, off_ids)      # 先锁住当前位置，再结束录制
                self.recorder.add_event("torque_on", {"ids": off_ids})
                self.recorder.add_event("teach_end")
                state["ended"] = True
                return True
            return False

        return self.recorder.record(out_dir, meta, stop=stop, on_tick=on_tick)

    def replay(self, out_dir: Path, meta: EpisodeMeta, taught: af.ArmEpisode, *, speed: float = 1.0,
               approach_s: float = 2.0, settle_s: float = 0.4, soft_stop=None,
               current: Optional[CurrentSensor] = None) -> ReplayResult:
        """按示教采集包里的关节位置重放，并把重放过程也录成一条（mode = replay）。

        每个采样检查保护：负载或电流连续超限、或软件停止键被按下，就立刻关扭矩并结束这一条
        （`aborted` 记录原因，事件 `protection_stop` / `soft_stop`）。"""
        cfg = self.config
        guard = ReplayGuard(cfg.protection, cfg.load_mask, cfg.joints, soft_stop=soft_stop, current=current,
                            current_ma_per_lsb=cfg.current_ma_per_lsb)
        tripped: dict = {}
        t_traj, traj = _trajectory(taught, use_goals=True)       # 夹爪按录下的命令动
        by_name = {j.name: j for j in cfg.joints}
        start = {n: float(traj[n][0]) for n in traj}
        current = {s.servo_id: s.position for s in self.bus.read_states()}
        delta = max(abs(start[n] - current.get(by_name[n].servo_id, start[n])) for n in traj)
        approach_s = max(approach_s, delta / self.max_speed)
        move_s = float(t_traj[-1]) / speed
        total_s = approach_s + move_s + settle_s
        t0_holder: dict = {}

        def clamp(name: str, ticks: float) -> int:
            j = by_name[name]
            return int(round(max(j.min_ticks, min(j.max_ticks, ticks))))

        def on_tick(now_ns: int) -> None:
            if tripped:
                return
            trip = guard.check(self.recorder.last_states)
            if trip is not None:
                if trip.cause == "soft_stop":              # 人按的软件停止：保持扭矩、停在原位，不让臂掉下去
                    try:
                        self.bus.write_positions({s.servo_id: s.position for s in self.recorder.last_states})
                    except Exception as exc:
                        trip.detail["hold_error"] = str(exc)
                    trip.detail["torque_off"] = False
                    tripped.update(trip.to_dict())
                    self.recorder.add_event("soft_stop", trip.to_dict())
                    return
                try:
                    self.bus.set_torque(False)             # 保护触发：先关扭矩，再记录
                except Exception as exc:                   # 关不掉也要把事实写下来
                    trip.detail["torque_off_error"] = str(exc)
                trip.detail["torque_off"] = True
                tripped.update(trip.to_dict())
                self.recorder.add_event("protection_stop", trip.to_dict())
                self.recorder.add_event("torque_off")
                return
            t0 = t0_holder.setdefault("t0", now_ns)
            t = (now_ns - t0) / 1e9
            targets = {}
            for n in traj:
                sid = by_name[n].servo_id
                if t < approach_s:
                    a = t / approach_s
                    targets[sid] = clamp(n, current.get(sid, start[n]) * (1 - a) + start[n] * a)
                else:
                    tt = min((t - approach_s) * speed, float(t_traj[-1]))
                    targets[sid] = clamp(n, float(np.interp(tt, t_traj, traj[n])))
            self.bus.write_positions(targets)
            self.recorder.goal_cmd = dict(targets)
            if t >= approach_s and "approach_done" not in t0_holder:
                t0_holder["approach_done"] = True
                self.recorder.add_event("approach_done")

        self.bus.set_torque(True)
        self.recorder.goal_ids = [j.servo_id for j in cfg.joints]
        self.recorder.add_event("torque_on")
        self.recorder.add_event("replay_start", {"speed": speed, "replay_of": taught.manifest.episode_id})
        meta.mode, meta.replay_of = "replay", taught.manifest.episode_id
        path = self.recorder.record(out_dir, meta, duration_s=total_s, on_tick=on_tick, stop=lambda: bool(tripped))
        mp = path / af.MANIFEST_NAME                   # 保护的最终统计（含是否触发）写进这一条的 manifest.recording
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["recording"]["protection"] = {**guard.summary(), "tripped": dict(tripped) or None}
        mp.write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
        rep = af.load_arm_episode(path)
        rms, worst = _tracking_error(taught, rep, approach_s, speed)
        return ReplayResult(path, rms, worst, dict(tripped) or None)


def _tracking_error(taught: af.ArmEpisode, replayed: af.ArmEpisode, approach_s: float,
                    speed: float) -> tuple[dict, float]:
    t_a, a = _trajectory(taught)
    t_b, b = _trajectory(replayed)
    rms, worst = {}, 0.0
    mask = (t_b >= approach_s) & (t_b <= approach_s + t_a[-1] / speed)
    if not mask.any():                                       # 在接近阶段就被打断：没有可比较的区段
        return {n: None for n in a}, None
    for n in a:
        ref = np.interp((t_b[mask] - approach_s) * speed, t_a, a[n])
        err = b[n][mask] - ref
        rms[n] = round(float(np.sqrt(np.mean(err ** 2))), 2)
        worst = max(worst, float(np.max(np.abs(err))))
    return rms, round(worst, 2)
