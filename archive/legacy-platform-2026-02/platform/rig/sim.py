"""模拟台架：字节级模拟的舵机总线、模拟相机、模拟力传感器。没有硬件时用它们把整条流程跑通。

模拟只代表“按设计应该这样”，不代表真机行为——真机上的丢包、延迟、抖动、读数噪声都**未实测**。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

from . import feetech as ft
from . import screen_clock
from .clock import SimClock
from .devices import Frame, ForceSample

HandMotion = Callable[[float], list[float]]     # 示教时人手拖动的轨迹：秒 → 各舵机读数


# —— 人手动作（示教时用）——

def wipe_motion(n: int, *, seed: int = 0, speed: float = 1.0) -> HandMotion:
    """擦拭：肩和肘来回摆，其余小幅跟随，夹爪不动。"""
    rng = np.random.default_rng(seed)
    phases = rng.uniform(0, 2 * math.pi, n)

    def f(t: float) -> list[float]:
        out = []
        for i in range(n):
            amp = 380.0 if i < 2 else 90.0
            out.append(2048 + amp * math.sin(2 * math.pi * 0.5 * speed * t + phases[i] + 0.4 * i))
        if n >= 6:
            out[-1] = 2300.0
        return out

    return f


def pick_place_motion(n: int, *, seed: int = 0, speed: float = 1.0) -> HandMotion:
    """抓放：先伸出，夹爪合上，抬起，移动，松开。"""
    rng = np.random.default_rng(seed)
    offs = rng.uniform(-60, 60, n)

    def smooth(x: float) -> float:
        x = max(0.0, min(1.0, x))
        return x * x * (3 - 2 * x)

    def f(t: float) -> list[float]:
        u = t * speed
        out = []
        for i in range(n):
            base = 2048 + offs[i]
            reach = smooth(u / 2.0) - smooth((u - 4.0) / 2.0)
            out.append(base + (420.0 if i % 2 == 0 else -300.0) * reach + 120.0 * smooth((u - 4.0) / 2.0))
        if n >= 6:
            grip = 2600.0 - 900.0 * smooth((u - 2.0) / 1.0) + 900.0 * smooth((u - 6.0) / 1.0)
            out[-1] = grip
        return out

    return f


class SimArm:
    """模拟臂的物理状态：关扭矩时跟着人手走，开扭矩时按速度限制追目标。"""

    def __init__(self, clock: SimClock, servo_ids: list[int], *, start_ticks: Optional[list[float]] = None,
                 max_speed_ticks_s: float = 2500.0, seed: int = 0) -> None:
        self.clock = clock
        self.ids = list(servo_ids)
        n = len(self.ids)
        self.pos = {sid: float((start_ticks or [2048.0] * n)[i]) for i, sid in enumerate(self.ids)}
        self.goal = dict(self.pos)
        self.torque_by_id = {sid: False for sid in self.ids}
        self.max_speed = max_speed_ticks_s
        self.temp = {sid: 31.0 for sid in self.ids}
        self.load_raw = {sid: 0 for sid in self.ids}
        self._hand: Optional[HandMotion] = None
        self._hand_t0 = 0
        self._last = clock.now_ns()
        self._rng = np.random.default_rng(seed)
        self.stalled: set[int] = set()           # 模拟卡死的舵机：位置不再变化
        self.overheat: dict[int, float] = {}     # 模拟过热：温度固定为该值
        self.models: dict[int, int] = {}         # 模拟读到的型号号码；默认 777
        self.obstruct: dict[int, tuple] = {}     # 模拟被挡住：{舵机: (起ns, 止ns)}，这段时间位置不动、负载顶高

    def rename(self, old: int, new: int) -> None:
        """模拟改 ID：这只舵机在总线上换了名字。"""
        if new in self.ids:
            return
        self.ids = [new if i == old else i for i in self.ids]
        for table in (self.pos, self.goal, self.temp, self.load_raw, self.torque_by_id):
            table[new] = table.pop(old)
        if old in self.models:
            self.models[new] = self.models.pop(old)

    @property
    def torque(self) -> bool:
        return all(self.torque_by_id.values())

    @torque.setter
    def torque(self, value: bool) -> None:
        for sid in self.ids:
            self.torque_by_id[sid] = bool(value)

    def start_hand(self, motion: Optional[HandMotion]) -> None:
        self._update()
        self._hand, self._hand_t0 = motion, self.clock.now_ns()

    def _update(self) -> None:
        now = self.clock.now_ns()
        dt = max(0.0, (now - self._last) / 1e9)
        self._last = now
        target = self._hand((now - self._hand_t0) / 1e9) if self._hand is not None else None
        for i, sid in enumerate(self.ids):
            if self.torque_by_id[sid]:
                win = self.obstruct.get(sid)
                if win and win[0] <= now < win[1]:
                    self.load_raw[sid] = 900
                    continue
                if sid in self.stalled:
                    continue
                delta = self.goal[sid] - self.pos[sid]
                step = max(-self.max_speed * dt, min(self.max_speed * dt, delta))
                self.pos[sid] += step
                self.load_raw[sid] = int(min(1000, abs(delta) * 0.8 + abs(step) / max(dt, 1e-6) * 0.02))
            elif target is not None:
                if sid not in self.stalled:
                    self.pos[sid] = float(target[i])
                self.load_raw[sid] = int(abs(self._rng.normal(25, 6)))
        for sid in self.ids:
            self.temp[sid] = min(70.0, self.temp[sid] + 0.0004 * dt * (1 + self.load_raw[sid] / 100))
            if sid in self.overheat:
                self.temp[sid] = self.overheat[sid]

    def snapshot(self) -> dict[int, tuple[int, int, int, int]]:
        self._update()
        # 模拟的电流：随负载变化的原始值（约 0.9 倍）；真舵机的关系未实测
        return {sid: (int(round(self.pos[sid])) % 4096, int(self.load_raw[sid]), int(round(self.temp[sid])),
                      int(self.load_raw[sid] * 0.9) + 12) for sid in self.ids}


class SimArmTransport:
    """在字节层模拟总线上的舵机：收到 READ / SYNC_READ / WRITE / SYNC_WRITE 包，按协议回状态包。"""

    def __init__(self, arm: SimArm, *, baudrate: int = 1_000_000, turnaround_us: float = 150.0,
                 outage: Optional[Callable[[int], bool]] = None, corrupt_every: int = 0) -> None:
        self.arm = arm
        self.baudrate = baudrate
        self.turnaround_us = turnaround_us
        self.outage = outage                  # 给定时间(ns)是否整段无应答（模拟断档）
        self.corrupt_every = corrupt_every    # 每 N 个应答包坏一个校验和（模拟总线噪声）
        self._rx = bytearray()
        self._n_replies = 0
        self.bytes_written = 0
        self.torque_log: list[tuple[int, bool]] = []
        self.regs: dict[tuple[int, int], int] = {}    # 没有专门建模的寄存器：写进去，读得回

    def _cost(self, nbytes: int) -> None:
        self.arm.clock.advance_ns(int(nbytes * 10 / self.baudrate * 1e9))

    def reset_input(self) -> None:
        self._rx.clear()

    def read(self, n: int) -> bytes:
        out = bytes(self._rx[:n])
        del self._rx[:n]
        return out

    def _reply(self, servo_id: int, params: bytes) -> None:
        pkt = bytearray(ft.build_packet(servo_id, 0, params))     # 状态包：第 5 字节是错误码 0
        self._n_replies += 1
        if self.corrupt_every and self._n_replies % self.corrupt_every == 0:
            pkt[-1] ^= 0x5A
        self._cost(len(pkt))
        self._rx.extend(pkt)

    def _state_block(self, sid: int, snap: dict) -> bytes:
        pos, load, temp, cur = snap[sid]
        block = (ft.to_u16_bytes(pos) + ft.to_u16_bytes(0) + ft.to_u16_bytes(load) + bytes([72, temp]))
        return block + bytes(ft.CURRENT_OFFSET - len(block)) + ft.to_u16_bytes(cur)

    def write(self, data: bytes) -> None:
        self.bytes_written += len(data)
        self._cost(len(data))
        self.arm.clock.advance_ns(int(self.turnaround_us * 1000))
        if self.outage and self.outage(self.arm.clock.now_ns()):
            return
        if len(data) < 6 or data[:2] != ft.HEADER or ft.checksum(data[2:-1]) != data[-1]:
            return
        sid, _length, inst = data[2], data[3], data[4]
        params = data[5:-1]
        if inst == ft.INST_READ:
            addr, nbytes = params[0], params[1]
            if addr == ft.ADDR_PRESENT_POSITION and nbytes == ft.STATE_BLOCK_LEN and sid in self.arm.ids:
                self._reply(sid, self._state_block(sid, self.arm.snapshot()))
            elif addr == ft.ADDR_MODEL_NUMBER and nbytes == 2 and sid in self.arm.ids:
                self._reply(sid, ft.to_u16_bytes(self.arm.models.get(sid, 777)))
            elif sid in self.arm.ids and all((sid, addr + k) in self.regs for k in range(nbytes)):
                self._reply(sid, bytes(self.regs[(sid, addr + k)] for k in range(nbytes)))
        elif inst == ft.INST_PING:
            if sid in self.arm.ids:
                self._reply(sid, b"")
        elif inst == ft.INST_SYNC_READ:
            addr, nbytes, ids = params[0], params[1], list(params[2:])
            if addr == ft.ADDR_PRESENT_POSITION and nbytes == ft.STATE_BLOCK_LEN:
                snap = self.arm.snapshot()
                for i in ids:
                    if i in self.arm.ids:
                        self._reply(i, self._state_block(i, snap))
        elif inst == ft.INST_WRITE:
            addr, payload = params[0], params[1:]
            if addr == ft.ADDR_ID and sid in self.arm.ids and len(payload) == 1:
                self.arm.rename(sid, payload[0])
                self._reply(payload[0], b"")
                return
            if addr == ft.ADDR_LOCK:
                self._reply(sid, b"") if sid in self.arm.ids else None
                return
            if addr == ft.ADDR_TORQUE_ENABLE and sid in self.arm.ids:
                self.arm._update()
                self.arm.torque_by_id[sid] = bool(payload[0])   # 目标位置保持旧值：和最坏情况的真舵机一样
                self.torque_log.append((self.arm.clock.now_ns(), bool(payload[0])))
            elif sid in self.arm.ids:
                for k, b in enumerate(payload):                 # 其余寄存器：存下来，读得回
                    self.regs[(sid, addr + k)] = b
            self._reply(sid, b"")
        elif inst == ft.INST_SYNC_WRITE:
            addr, nbytes = params[0], params[1]
            rest = params[2:]
            if addr == ft.ADDR_GOAL_POSITION and nbytes == 2:
                for k in range(0, len(rest), 3):
                    i = rest[k]
                    if i in self.arm.goal:
                        self.arm.goal[i] = float(ft.u16(rest[k + 1:k + 3]))


@dataclass
class SimCameraDefects:
    bias_ms: float = 0.0              # 帧时间戳比真实拍摄时刻晚多少（正数）——这是同步测量应当测出来的东西
    jitter_ms: float = 0.0            # 时间戳的随机抖动（标准差）
    drop_ratio: float = 0.0           # 随机丢帧
    drop_windows_s: list = field(default_factory=list)   # [(起, 止)] 这段时间内全部丢帧（相对录制起点之外的绝对秒）
    screen_visible: bool = True       # 相机是否拍到了屏幕时钟
    display_latency_ms: float = 0.0   # 屏幕自身的显示延迟（测同步时测不出来）
    blur_ratio: float = 0.0           # 有这么大比例的帧，屏幕读数因曝光糊掉（解不出）


class SimCamera:
    """按固定帧率产生帧；帧里的“画面”只有屏幕时钟那一排格子，值是真实拍摄时刻的台架时钟。"""

    def __init__(self, name: str, clock: SimClock, *, fps: int = 30, width: int = 640, height: int = 480,
                 defects: Optional[SimCameraDefects] = None, seed: int = 0,
                 scene: Optional[Callable[[int], Optional[int]]] = None) -> None:
        self.scene = scene          # 真实拍摄时刻(ns) → 画面里那排格子显示的数值；None = 屏幕毫秒时钟
        self.name, self.fps, self.width, self.height = name, fps, width, height
        self.clock = clock
        self.defects = defects or SimCameraDefects()
        self._rng = np.random.default_rng(seed)
        self._next_capture: Optional[int] = None
        self._index = 0
        self.dropped = 0

    def start(self) -> None:
        self._next_capture = self.clock.now_ns()
        self._index = 0                       # 每次录制帧号从 0 重新开始，和真相机一致

    def stop(self) -> None:
        pass

    def poll(self, now_ns: int) -> list[Frame]:
        d = self.defects
        period = int(1e9 / self.fps)
        out: list[Frame] = []
        assert self._next_capture is not None, "camera not started"
        # 帧在“拍摄时刻 + 传输延迟”才到达；这里把延迟折进时间戳偏差
        while self._next_capture + int(d.bias_ms * 1e6) <= now_ns:
            true_t = self._next_capture
            self._next_capture += period
            t_s = true_t / 1e9
            if self._rng.random() < d.drop_ratio or any(a <= t_s < b for a, b in d.drop_windows_s):
                self.dropped += 1
                continue
            stamp = true_t + int((d.bias_ms + self._rng.normal(0, d.jitter_ms)) * 1e6) if d.jitter_ms else \
                true_t + int(d.bias_ms * 1e6)
            image = None
            if d.screen_visible and self._rng.random() >= d.blur_ratio:
                if self.scene is not None:
                    value = self.scene(true_t)
                    image = screen_clock.render(value) if value is not None else np.zeros(
                        (6, 6 * screen_clock.N_CELLS), dtype=np.uint8)
                else:
                    shown_ms = int((true_t - d.display_latency_ms * 1e6) // 1_000_000)
                    image = screen_clock.render(shown_ms)
            elif d.screen_visible:
                image = np.full((6, 6 * screen_clock.N_CELLS), 128, dtype=np.uint8)
            out.append(Frame(self.name, self._index, stamp, image))
            self._index += 1
        return out


class SimCurrentSensor:
    """模拟总线电流：随各舵机负载变化；`surge` 窗口内（台架时钟 ns）电流冲高。"""

    def __init__(self, arm: SimArm, surge: Optional[tuple] = None, surge_ma: float = 3500.0) -> None:
        self.arm, self.surge, self.surge_ma = arm, surge, surge_ma

    def poll_ma(self) -> Optional[float]:
        now = self.arm.clock.now_ns()
        if self.surge and self.surge[0] <= now < self.surge[1]:
            return self.surge_ma
        return 250.0 + 0.6 * sum(self.arm.load_raw.values())


class SimForceSensor:
    """模拟夹爪力传感器：按夹爪开合给出一个随动的读数。"""

    def __init__(self, clock: SimClock, *, rate_hz: float = 80.0, gain: float = 1.0, offset: float = 0.0,
                 seed: int = 0) -> None:
        self.clock, self.rate_hz, self.gain, self.offset = clock, rate_hz, gain, offset
        self._rng = np.random.default_rng(seed)
        self._next: Optional[int] = None

    def start(self) -> None:
        self._next = self.clock.now_ns()

    def stop(self) -> None:
        pass

    def poll(self, now_ns: int) -> list[ForceSample]:
        out = []
        period = int(1e9 / self.rate_hz)
        while self._next is not None and self._next <= now_ns:
            raw = int(8000 + 2000 * math.sin(self._next / 1e9) + self._rng.normal(0, 20))
            out.append(ForceSample(self._next, raw, (raw - self.offset) * self.gain))
            self._next += period
        return out
