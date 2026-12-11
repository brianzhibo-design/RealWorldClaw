"""示教时夹爪的开合：一个键（或外接按键）在“开”和“合”之间切换，命令带速度斜坡，命令录进数据。

- 夹爪在示教时保持扭矩（锁在当前位置）；按一次切换目标（开 ↔ 合），目标位置命令按 `ramp_ticks_s`
  的速度向目标推进（不是一步跳过去），每个采样发一次，并记进 joints.csv 的 `<夹爪名>_goal` 列。
- 导出时夹爪那一维的 action 用这列命令，其余关节仍用“下一帧实测位置”；重放时夹爪按录下的命令动。
- 输入源是接口 `GripperInput.consume_toggle()`：终端按键（`rig.console`）、定时脚本（测试用）、外接按键
  （`ExternalButton`，以后可换脚踏或手柄扳机，具体用哪种待定）。

开、合对应的刻度（`open_ticks` / `closed_ticks`）是**占位值，没有标定**；刻度和开口毫米数的换算也没有。
**没有在真机上跑过。**
"""

from __future__ import annotations

from typing import Callable, Optional, Protocol


class GripperInput(Protocol):
    def consume_toggle(self) -> bool:
        """自上次调用以来有没有新的一次“切换开合”；消耗掉它。"""


class ScriptedGripperToggle:
    """按预定的台架时钟时刻“按下”。模拟与测试用。"""

    def __init__(self, clock, times_ns: list[int]) -> None:
        self.clock, self.pending = clock, sorted(times_ns)

    def consume_toggle(self) -> bool:
        if self.pending and self.clock.now_ns() >= self.pending[0]:
            self.pending.pop(0)
            return True
        return False


class ExternalButton:
    """外接按键：`read_level()` 返回当前是否按下（True = 按下）。上升沿算一次切换，带去抖。
    换成脚踏或手柄扳机时只需要提供另一个 `read_level`。"""

    def __init__(self, read_level: Callable[[], bool], clock, *, debounce_ms: float = 30.0) -> None:
        self.read_level, self.clock = read_level, clock
        self.debounce_ns = int(debounce_ms * 1e6)
        self._last_level = False
        self._last_edge_ns = -10**18

    def consume_toggle(self) -> bool:
        level = bool(self.read_level())
        now = self.clock.now_ns()
        fired = False
        if level and not self._last_level and now - self._last_edge_ns >= self.debounce_ns:
            fired = True
            self._last_edge_ns = now
        self._last_level = level
        return fired


class GripperController:
    def __init__(self, joint, bus, clock, recorder, gripper_input: GripperInput, *, start_ticks: int) -> None:
        if joint.open_ticks is None or joint.closed_ticks is None:
            raise ValueError("夹爪没有配置 open_ticks / closed_ticks")
        self.joint, self.bus, self.clock, self.recorder, self.input = joint, bus, clock, recorder, gripper_input
        self.goal = float(start_ticks)
        self.target = float(start_ticks)
        near_open = abs(start_ticks - joint.open_ticks) <= abs(start_ticks - joint.closed_ticks)
        self.state = "open" if near_open else "closed"
        self._last_ns: Optional[int] = None
        recorder.goal_ids = [joint.servo_id]
        recorder.goal_cmd[joint.servo_id] = int(round(self.goal))

    def tick(self, now_ns: int) -> None:
        dt = 0.0 if self._last_ns is None else (now_ns - self._last_ns) / 1e9
        self._last_ns = now_ns
        if self.input.consume_toggle():
            self.state = "closed" if self.state == "open" else "open"
            self.target = float(self.joint.closed_ticks if self.state == "closed" else self.joint.open_ticks)
            self.recorder.add_event("gripper_toggle", {"to": self.state, "target_ticks": int(self.target)})
        step = self.joint.ramp_ticks_s * dt
        self.goal += max(-step, min(step, self.target - self.goal))
        cmd = int(round(max(self.joint.min_ticks, min(self.joint.max_ticks, self.goal))))
        self.bus.write_positions({self.joint.servo_id: cmd})
        self.recorder.goal_cmd[self.joint.servo_id] = cmd
