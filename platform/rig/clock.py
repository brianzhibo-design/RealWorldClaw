"""同一个时钟：整个台架的时间戳都来自 `Clock.now_ns()`（单调时钟，纳秒，不随系统校时跳变）。"""

from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    def now_ns(self) -> int: ...

    def sleep_until(self, t_ns: int) -> None: ...


class RealClock:
    """主机的单调时钟。`origin_ns` 之前的时间不会出现在数据里，只是让数值小一点。"""

    def __init__(self) -> None:
        self._origin = time.monotonic_ns()

    def now_ns(self) -> int:
        return time.monotonic_ns() - self._origin

    def sleep_until(self, t_ns: int) -> None:
        remaining = t_ns - self.now_ns()
        if remaining > 2_000_000:
            time.sleep((remaining - 1_000_000) / 1e9)
        while self.now_ns() < t_ns:      # 最后一毫秒忙等，减少抖动
            pass


class SimClock:
    """模拟时钟：时间只在被推进时前进。传输、休眠都会推进它，所以测试不用真的等。"""

    def __init__(self, start_ns: int = 1_000_000_000) -> None:
        self._t = int(start_ns)

    def now_ns(self) -> int:
        return self._t

    def advance_ns(self, dt_ns: int) -> None:
        self._t += int(dt_ns)

    def sleep_until(self, t_ns: int) -> None:
        if t_ns > self._t:
            self._t = int(t_ns)
