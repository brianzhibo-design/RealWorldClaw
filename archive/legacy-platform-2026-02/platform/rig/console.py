"""终端输入：同一个后台线程读标准输入，按行分发给三个来源（示教键、夹爪键、软件停止键）。

终端只能整行读，所以“按键”是输入一个字符再回车：回车（空行）= 示教键；`g` = 夹爪开合；`s` = 软件停止。
只开一个读标准输入的线程，避免几个来源抢同一个输入。没有实体按键时的替代；**没有在真终端上测过。**
"""

from __future__ import annotations

import sys
import threading

from .protection import SoftStop


class _Flag:
    def __init__(self) -> None:
        self._n = 0
        self._lock = threading.Lock()

    def add(self) -> None:
        with self._lock:
            self._n += 1

    def take(self) -> bool:
        with self._lock:
            if self._n:
                self._n -= 1
                return True
            return False


class StdinCommands:
    def __init__(self, stream=None) -> None:
        self.stream = stream or sys.stdin
        self._teach, self._grip = _Flag(), _Flag()
        self.soft_stop = SoftStop()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def dispatch(self, line: str) -> None:
        cmd = line.strip().lower()
        if cmd == "":
            self._teach.add()
        elif cmd.startswith("g"):
            self._grip.add()
        elif cmd.startswith("s"):
            self.soft_stop.trigger("stdin")

    def _run(self) -> None:                                 # pragma: no cover - 读终端输入，未实测
        for line in self.stream:
            self.dispatch(line)

    def consume_press(self) -> bool:                        # 示教键（ButtonSource）
        return self._teach.take()

    def consume_toggle(self) -> bool:                       # 夹爪键（GripperInput）
        return self._grip.take()
