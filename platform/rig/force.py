"""夹爪力传感器 NAU7802：直接接主机 I²C 的读数通路（后台线程按 80 次/秒读，每个样本带主机单调时钟时间戳）。

- 总线与地址取自配置（`ForceConfig.i2c_bus` / `i2c_address`）；Linux 上用 `LinuxI2C` 经 `/dev/i2c-N` 读写。
- 拔下夹爪时读不到设备（总线无应答）：`present` 变为 False，`poll` 返回空，不抛错；插上后下次 `start()` 重新初始化。
- 零点（空载）每次插上夹爪取一次（`tare`）；量程用砝码标定（`fit_scale`），系数存文件，按夹爪编号区分。

**整个模块没有接过实物。** 寄存器位置与位定义是按 NAU7802 数据手册的记忆写的，没有对照手册原文；
转换滤波带来的采样延迟（约一个转换周期）没有评估，样本时间戳是读到它的主机时刻。
I²C 在长线上的误码率待到货实测（舵机全速往返 10 分钟，错误率超过千分之一就要换接法）。
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Optional, Protocol

from .devices import ForceSample

REG_PU_CTRL, REG_CTRL1, REG_CTRL2, REG_ADCO_B2 = 0x00, 0x01, 0x02, 0x12
PU_RR, PU_PUD, PU_PUA, PU_PUR, PU_CS, PU_CR = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20
GAIN_BITS = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5, 64: 6, 128: 7}
RATE_BITS = {10: 0, 20: 1, 40: 2, 80: 3, 320: 7}


class I2CDevice(Protocol):
    def read_reg(self, reg: int, n: int = 1) -> bytes: ...

    def write_reg(self, reg: int, data: bytes) -> None: ...


class LinuxI2C:                                           # pragma: no cover - 只在 Linux 主机上有意义，未实测
    """用 `/dev/i2c-N` 与一个 7 位地址的器件通信（标准库，无额外依赖）。"""

    I2C_SLAVE = 0x0703

    def __init__(self, bus_path: str, address: int) -> None:
        import fcntl
        import os
        self._os = os
        self.fd = os.open(bus_path, os.O_RDWR)
        fcntl.ioctl(self.fd, self.I2C_SLAVE, address)

    def read_reg(self, reg: int, n: int = 1) -> bytes:
        self._os.write(self.fd, bytes([reg]))
        data = self._os.read(self.fd, n)
        if len(data) != n:
            raise OSError("short i2c read")
        return data

    def write_reg(self, reg: int, data: bytes) -> None:
        self._os.write(self.fd, bytes([reg]) + bytes(data))

    def close(self) -> None:
        self._os.close(self.fd)


def signed24(b: bytes) -> int:
    v = (b[0] << 16) | (b[1] << 8) | b[2]
    return v - (1 << 24) if v & 0x800000 else v


class Nau7802Sensor:
    def __init__(self, i2c: I2CDevice, clock, *, rate_sps: int = 80, pga_gain: int = 128,
                 zero_raw: float = 0.0, scale_n_per_count: float = 1.0) -> None:
        if rate_sps not in RATE_BITS or pga_gain not in GAIN_BITS:
            raise ValueError("不支持的采样率或增益")
        self.i2c, self.clock = i2c, clock
        self.rate_sps, self.pga_gain = rate_sps, pga_gain
        self.zero_raw, self.scale = zero_raw, scale_n_per_count
        self.present = True
        self.read_errors = 0
        self._samples: list[ForceSample] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _init_device(self) -> None:
        w = self.i2c.write_reg
        w(REG_PU_CTRL, bytes([PU_RR]))
        w(REG_PU_CTRL, bytes([PU_PUD]))
        time.sleep(0.001) if not hasattr(self.clock, "advance_ns") else None
        w(REG_PU_CTRL, bytes([PU_PUD | PU_PUA]))
        w(REG_CTRL1, bytes([GAIN_BITS[self.pga_gain]]))
        w(REG_CTRL2, bytes([RATE_BITS[self.rate_sps] << 4]))
        w(REG_PU_CTRL, bytes([PU_PUD | PU_PUA | PU_CS]))

    def start(self) -> None:
        self.read_errors = 0
        try:
            self._init_device()
            self.present = True
        except OSError:
            self.present = False                          # 没有模块：不报错，力通道记为无
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def read_once(self) -> Optional[ForceSample]:
        """读一次：转换好了就返回样本，没好返回 None；总线无应答则标为无模块。"""
        try:
            if not (self.i2c.read_reg(REG_PU_CTRL)[0] & PU_CR):
                return None
            t = self.clock.now_ns()
            raw = signed24(self.i2c.read_reg(REG_ADCO_B2, 3))
        except OSError:
            self.read_errors += 1
            if self.read_errors >= 3:
                self.present = False
            return None
        self.read_errors = 0
        return ForceSample(t, raw, (raw - self.zero_raw) * self.scale)

    def _loop(self) -> None:                              # pragma: no cover - 线程，未实测
        while not self._stop.is_set() and self.present:
            s = self.read_once()
            if s is not None:
                with self._lock:
                    self._samples.append(s)
            else:
                time.sleep(0.001)

    def poll(self, now_ns: int) -> list[ForceSample]:
        with self._lock:
            out, self._samples = self._samples, []
        return out

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1)

    def tare(self, n: int = 40, timeout_s: float = 2.0) -> float:
        """空载取零点：连续读 n 个样本取均值。读不够抛 RuntimeError。"""
        vals = []
        t_end = time.monotonic() + timeout_s
        while len(vals) < n and time.monotonic() < t_end:
            s = self.read_once()
            if s is not None:
                vals.append(s.raw)
        if len(vals) < n:
            raise RuntimeError("取零点时读数不够，检查夹爪是否插好")
        self.zero_raw = sum(vals) / len(vals)
        return self.zero_raw


def fit_scale(points: list[tuple[float, float]], zero_raw: float) -> float:
    """砝码标定：points = [(质量 g, 读数), ...]（读数含零点）。过零点的最小二乘，返回 牛顿/计数。"""
    g = 9.80665e-3
    num = sum((raw - zero_raw) * m * g for m, raw in points)
    den = sum((raw - zero_raw) ** 2 for _, raw in points)
    if den == 0:
        raise ValueError("读数没有变化，无法标定")
    return num / den


def save_calibration(path: str | Path, gripper_id: str, zero_raw: float, scale: float, points: list) -> None:
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    data[gripper_id] = {"zero_raw": zero_raw, "scale_n_per_count": scale, "points_g_raw": points}
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_calibration(path: str | Path, gripper_id: str) -> Optional[dict]:
    p = Path(path)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8")).get(gripper_id)
