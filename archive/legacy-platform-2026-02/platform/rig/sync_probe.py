"""实测同步误差：让相机拍屏幕上的毫秒时钟，比对帧时间戳和画面里的读数。

流程：屏幕显示端（`ScreenClockDisplay`，真实实现取决于主机，目前**没有写**）持续把台架时钟的毫秒读数画成格子；
两路相机都对准屏幕拍几秒；这里逐帧解出读数，算“帧时间戳 − 读数”的中位数、离散度。结果原样写进采集包元数据，
没测到的字段就是 None，不用设计值顶替。
"""

from __future__ import annotations

from typing import Callable, Optional, Protocol

from . import screen_clock


class ScreenClockDisplay(Protocol):
    """把当前台架时钟的毫秒读数持续显示在屏幕上（真实实现未写，模拟相机直接生成画面）。"""

    def start(self) -> None: ...

    def stop(self) -> None: ...


def _ensure_locator(locate: bool):
    """locate=True：相机画面是整张图，先找靶标再读（需要 opencv）；False：图里只有那排格子。"""
    if not locate:
        return None
    from .screen_target import find_and_decode
    return find_and_decode


def measure_sync(cameras: dict, clock, *, duration_s: float = 4.0, step_s: float = 0.005,
                 wall_time: Callable[[], str], min_frames: int = 30, locate: bool = False,
                 display: Optional[dict] = None,
                 display_latency_bound_ms: float = screen_clock.DEFAULT_DISPLAY_LATENCY_BOUND_MS) -> dict:
    """采 `duration_s` 秒的帧并汇总。cameras: 名字 → Camera（需要拍得到屏幕）。

    `locate=True`：相机画面是整张图，先找靶标（真相机用）；False：图里只有那排格子（模拟相机）。
    `display`：显示端的统计（刷新率、时钟对齐不确定度），写进不确定度。"""
    decoder = _ensure_locator(locate)
    for cam in cameras.values():
        cam.start()
    frames: dict[str, list] = {name: [] for name in cameras}
    t_end = clock.now_ns() + int(duration_s * 1e9)
    while clock.now_ns() < t_end:
        now = clock.now_ns()
        for name, cam in cameras.items():
            frames[name].extend(cam.poll(now))
        clock.sleep_until(now + int(step_s * 1e9))
    measured_at = clock.now_ns()
    for cam in cameras.values():
        cam.stop()
    results = [screen_clock.measure_camera(name, fr, decoder) for name, fr in frames.items()]
    return screen_clock.summarize(results, measured_at_ns=measured_at, wall_time=wall_time(), min_frames=min_frames,
                                  display=display, display_latency_bound_ms=display_latency_bound_ms)
