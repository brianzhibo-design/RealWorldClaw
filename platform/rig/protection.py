"""重放时的保护：负载或电流超限就停并关扭矩，另有软件停止键。

- 判据：任一舵机的负载读数超过 `load_limit_fraction × load_mask`，或总线电流（INA226）超过 `current_limit_ma`，
  **连续** `consecutive_samples` 个采样都超限才触发（挡掉单次读数噪声）。
- 触发后：关掉所有舵机扭矩（臂会失去支撑，可能下垂）、结束这一条重放录制，并写入事件 `protection_stop`。
- 软件停止键：`SoftStop.trigger()` 任何线程都能调用；终端里输入 s 回车也能触发（`rig.console.StdinCommands`）。
- 阈值是保守的占位值：负载寄存器的单位和符号位**没有核实**（按 10 位幅值假设），电流上限没有对照电源和舵机手册。
  **这不能代替物理急停：重放时旁边要有人，手放在断电开关上。**
- INA226 的寄存器换算按数据手册的约定写（分流电压 2.5 µV/LSB、总线电压 1.25 mV/LSB），
  **没有对照手册原文，也没有接过实物**；
  读寄存器走 `/dev/i2c-N`（`Ina226Sensor.from_i2c`）；接在哪条总线要到货时在配置里填，没填就不读总电流。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

from .config import ProtectionConfig

INA226_REG_SHUNT, INA226_REG_BUS = 0x01, 0x02
INA226_SHUNT_LSB_V = 2.5e-6
INA226_BUS_LSB_V = 1.25e-3


def _signed16(x: int) -> int:
    x &= 0xFFFF
    return x - 0x10000 if x & 0x8000 else x


def ina226_current_ma(shunt_reg: int, shunt_ohm: float) -> float:
    """分流电压寄存器 → 电流（mA，带符号）。"""
    return _signed16(shunt_reg) * INA226_SHUNT_LSB_V / shunt_ohm * 1000.0


def ina226_bus_voltage_v(bus_reg: int) -> float:
    return (bus_reg & 0xFFFF) * INA226_BUS_LSB_V


class CurrentSensor(Protocol):
    def poll_ma(self) -> Optional[float]:
        """当前总线电流（mA）；读不到返回 None。"""


class Ina226Sensor:
    """INA226 电流读数。`read_register(reg) -> int` 由 I²C 通路提供（未实现，见模块说明）。"""

    def __init__(self, read_register: Callable[[int], int], shunt_ohm: float) -> None:
        self.read_register, self.shunt_ohm = read_register, shunt_ohm

    def poll_ma(self) -> Optional[float]:
        try:
            return abs(ina226_current_ma(self.read_register(INA226_REG_SHUNT), self.shunt_ohm))
        except Exception:                                   # 读不到就当作没有读数，由调用方决定怎么办
            return None

    def bus_voltage_v(self) -> Optional[float]:
        try:
            return ina226_bus_voltage_v(self.read_register(INA226_REG_BUS))
        except Exception:
            return None

    @classmethod
    def from_i2c(cls, bus_path: str, address: int, shunt_ohm: float, *, device=None) -> "Ina226Sensor":
        """经 Linux 的 `/dev/i2c-N` 读（标准库，复用力传感器的 `LinuxI2C`）。寄存器是 16 位、高字节在前。
        `device` 只给测试用（要有 `read_reg(reg, n) -> bytes`）。**没接过实物，未实测。**"""
        if device is None:                                  # pragma: no cover - 需要真实 I²C 设备
            from .force import LinuxI2C
            device = LinuxI2C(bus_path, address)
        return cls(lambda reg: int.from_bytes(device.read_reg(reg, 2), "big"), shunt_ohm)


class SoftStop:
    """软件停止键。"""

    def __init__(self) -> None:
        self._event = threading.Event()
        self.reason: Optional[str] = None

    def trigger(self, reason: str = "operator") -> None:
        self.reason = self.reason or reason
        self._event.set()

    def is_set(self) -> bool:
        return self._event.is_set()

    def clear(self) -> None:
        self._event.clear()
        self.reason = None


class ScriptedStop:
    """到了台架时钟的某个时刻就“按下”停止键。模拟与测试用。"""

    def __init__(self, clock, at_ns: int) -> None:
        self.clock, self.at_ns = clock, at_ns
        self.reason = "scripted"

    def is_set(self) -> bool:
        return self.clock.now_ns() >= self.at_ns


@dataclass
class Trip:
    cause: str                    # load | current | soft_stop | sensor_missing
    detail: dict

    def to_dict(self) -> dict:
        return {"cause": self.cause, **self.detail}


class ReplayGuard:
    """每个采样调用一次 `check`；返回 None 表示没事，返回 `Trip` 表示应当立刻停。"""

    def __init__(self, cfg: ProtectionConfig, load_mask: int, joints: list, *, soft_stop=None,
                 current: Optional[CurrentSensor] = None, current_ma_per_lsb: float = 6.5) -> None:
        self.cfg = cfg
        self.load_mask = load_mask
        self.ma_per_lsb = current_ma_per_lsb
        self._servo_current_count: dict[int, int] = {}
        self.max_servo_current_ma = 0.0
        self.load_limit = int(cfg.load_limit_fraction * load_mask)
        self.names = {j.servo_id: j.name for j in joints}
        # 按关节的阈值（没单独写的关节用默认）：负载上限（原始值）与单舵机电流上限（mA）
        self.load_limits = {j.servo_id: int(cfg.load_fraction_for(j.name) * load_mask) for j in joints}
        self.current_limits = {j.servo_id: cfg.servo_current_limit_for(j.name, j.kind) for j in joints}
        self.soft_stop, self.current = soft_stop, current
        self._load_count: dict[int, int] = {}
        self._current_count = 0
        self._missing = 0
        self.max_load = 0
        self.max_current_ma: Optional[float] = None
        self.samples = 0

    def limits(self) -> dict:
        return {"load_limit_raw": self.load_limit, "load_limit_fraction": self.cfg.load_limit_fraction,
                "current_limit_ma": self.cfg.current_limit_ma if self.current is not None else None,
                "servo_current_limit_ma": self.cfg.servo_current_limit_ma,
                "gripper_servo_current_limit_ma": self.cfg.gripper_servo_current_limit_ma,
                "current_unit_verified": False,
                "per_joint": {self.names[i]: {"load_limit_raw": self.load_limits[i],
                                              "servo_current_limit_ma": self.current_limits[i]}
                              for i in self.names},
                "consecutive_samples": self.cfg.consecutive_samples, "load_unit_verified": False}

    def check(self, states: list) -> Optional[Trip]:
        if self.soft_stop is not None and self.soft_stop.is_set():
            return Trip("soft_stop", {"reason": getattr(self.soft_stop, "reason", None)})
        if not self.cfg.enabled:
            return None
        self.samples += 1
        n = self.cfg.consecutive_samples
        for s in states:
            # 负载寄存器的第 10 位是方向位：反向出力时读数 ≥ 1024。和质检、导出一样先去掉方向位再比阈值，
            # 否则朝某个方向用力时会被误判为超限而关掉全部扭矩。
            load = s.load & self.load_mask
            self.max_load = max(self.max_load, load)
            load_limit = self.load_limits.get(s.servo_id, self.load_limit)
            if load > load_limit:
                self._load_count[s.servo_id] = self._load_count.get(s.servo_id, 0) + 1
                if self._load_count[s.servo_id] >= n:
                    return Trip("load", {"joint": self.names.get(s.servo_id, str(s.servo_id)), "servo_id": s.servo_id,
                                         "value": load, "raw": s.load, "limit": load_limit})
            else:
                self._load_count[s.servo_id] = 0
            ma = s.current_raw * self.ma_per_lsb
            self.max_servo_current_ma = max(self.max_servo_current_ma, ma)
            ma_limit = self.current_limits.get(s.servo_id, self.cfg.servo_current_limit_ma)
            if ma > ma_limit:
                self._servo_current_count[s.servo_id] = self._servo_current_count.get(s.servo_id, 0) + 1
                if self._servo_current_count[s.servo_id] >= n:
                    return Trip("servo_current", {"joint": self.names.get(s.servo_id, str(s.servo_id)),
                                                  "servo_id": s.servo_id, "value_ma": round(ma, 1),
                                                  "limit_ma": ma_limit})
            else:
                self._servo_current_count[s.servo_id] = 0
        if self.current is not None:
            ma = self.current.poll_ma()
            if ma is None:
                self._missing += 1
                if self._missing >= max(n, 10):
                    return Trip("sensor_missing", {"sensor": "ina226", "missed_samples": self._missing})
            else:
                self._missing = 0
                self.max_current_ma = ma if self.max_current_ma is None else max(self.max_current_ma, ma)
                if ma > self.cfg.current_limit_ma:
                    self._current_count += 1
                    if self._current_count >= n:
                        return Trip("current", {"value_ma": round(ma, 1), "limit_ma": self.cfg.current_limit_ma})
                else:
                    self._current_count = 0
        return None

    def summary(self) -> dict:
        return {**self.limits(), "samples_checked": self.samples, "max_load_seen": self.max_load,
                "max_servo_current_ma_seen": round(self.max_servo_current_ma, 1),
                "max_current_ma_seen": self.max_current_ma}
