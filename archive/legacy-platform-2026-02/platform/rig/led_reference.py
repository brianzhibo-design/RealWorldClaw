"""LED 基准：测相机时间戳的绝对延迟，不含屏幕那一段显示延迟。

做法：树莓派用 GPIO 点亮一块小 LED 板，格子排布与屏幕靶标一样（黑框 + 4 个参考格 + 32 位序号 + 8 位校验），
所以 `screen_target.find_and_decode` 可以直接用来找靶标、读序号。每隔 `hold_ms` 把序号加 1 并点亮新图案，
同时用台架的同一个单调时钟记下点亮前后各一次的时刻。相机拍到某个序号时，真实拍摄时刻就落在这个序号的
点亮时刻到下一个序号点亮时刻之间；取这段的中点，与帧时间戳相减，得到相机时间戳的偏差。

测量条件要和正式录制一致：分辨率、帧率相同，**曝光固定得短一些**（短到一帧里 LED 图案不会换两次以上）。

不确定度分开写：统计（中位数的 95% 区间）、点亮保持时间的量化、GPIO 写入耗时的一半，以及 LED 自身点亮延迟的
假设上界（**没有实测**，默认 1 ms）。LED 点亮延迟比屏幕小得多，但不是零。

GPIO 这一层现在只有接口和模拟：`GpioLedBoard` 要在树莓派上装 GPIO 库后才能用，引脚号从仓库外的配置文件读，
**没有接过实物**。
"""

from __future__ import annotations

from typing import Callable, Optional, Protocol, Sequence

import numpy as np

from . import screen_clock as sc
from .sync_probe import _ensure_locator

DEFAULT_LED_LATENCY_BOUND_MS = 1.0         # 假设值，未实测


class LedBoard(Protocol):
    def set_value(self, value: int) -> None:
        """点亮对应图案（`screen_clock.encode_cells(value)` 的 0/255 格子）。返回时 LED 已写出。"""

    def off(self) -> None: ...


class GpioLedBoard:
    """用树莓派 GPIO 驱动 LED 板。`outputs` 是一组可以 `.on()/.off()` 的输出对象（如 gpiozero 的 LED），
    顺序对应格子顺序；引脚号由调用方从仓库外的配置里读出来，不写在代码里。"""

    def __init__(self, outputs: Sequence) -> None:
        if len(outputs) != sc.N_CELLS:
            raise ValueError(f"需要 {sc.N_CELLS} 路输出，得到 {len(outputs)}")
        self.outputs = list(outputs)

    @classmethod
    def from_pin_file(cls, path: str) -> "GpioLedBoard":                      # pragma: no cover - 需要树莓派
        import json
        try:
            from gpiozero import LED          # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("没有安装 GPIO 库（树莓派上才需要，请自行安装）") from exc
        pins = json.loads(open(path, encoding="utf-8").read())["pins"]
        return cls([LED(p) for p in pins])

    def set_value(self, value: int) -> None:
        for out, cell in zip(self.outputs, sc.encode_cells(value)):
            out.on() if cell else out.off()

    def off(self) -> None:
        for out in self.outputs:
            out.off()


class SimLedBoard:
    """模拟 LED 板：记录每次点亮的真实时刻；`value_at(t)` 给出 t 时刻 LED 上显示的序号。"""

    def __init__(self, clock, *, write_cost_us: float = 120.0, latency_ms: float = 0.05) -> None:
        self.clock, self.write_cost_us, self.latency_ns = clock, write_cost_us, int(latency_ms * 1e6)
        self._history: list[tuple[int, int]] = []        # (真实点亮时刻 ns, 序号)

    def set_value(self, value: int) -> None:
        t0 = self.clock.now_ns()
        self.clock.advance_ns(int(self.write_cost_us * 1000))      # 写一遍所有格子要花的时间
        self._history.append((t0 + int(self.write_cost_us * 1000 / 2) + self.latency_ns, int(value)))

    def off(self) -> None:
        self._history.append((self.clock.now_ns(), -1))

    def value_at(self, t_ns: int) -> Optional[int]:
        val = None
        for t, v in self._history:
            if t <= t_ns:
                val = v
            else:
                break
        return None if val is None or val < 0 else val


def measure_sync_led(cameras: dict, clock, board: LedBoard, *, duration_s: float = 6.0, hold_ms: float = 5.0,
                     step_s: float = 0.0005, wall_time: Callable[[], str], min_frames: int = 30, locate: bool = False,
                     setup: Optional[dict] = None, led_latency_bound_ms: float = DEFAULT_LED_LATENCY_BOUND_MS) -> dict:
    """相机拍 LED 板 `duration_s` 秒，返回与屏幕法同结构的汇总（`method = "led_reference"`，`absolute = True`）。
    `setup` 原样记录测量条件（分辨率、帧率、曝光），与正式录制是否一致由调用方保证。"""
    decoder = _ensure_locator(locate)
    for cam in cameras.values():
        cam.start()
    frames: dict[str, list] = {name: [] for name in cameras}
    schedule: list[tuple[int, int, int]] = []              # (序号, 点亮前, 点亮后)
    seq = 0
    next_change = clock.now_ns()
    t_end = clock.now_ns() + int(duration_s * 1e9)
    while clock.now_ns() < t_end:
        now = clock.now_ns()
        if now >= next_change:
            seq += 1
            t_before = clock.now_ns()
            board.set_value(seq)
            t_after = clock.now_ns()
            schedule.append((seq, t_before, t_after))
            next_change = t_before + int(hold_ms * 1e6)
        for name, cam in cameras.items():
            frames[name].extend(cam.poll(clock.now_ns()))
        clock.sleep_until(clock.now_ns() + int(step_s * 1e9))
    measured_at = clock.now_ns()
    board.off()
    for cam in cameras.values():
        cam.stop()
    return summarize_led(frames, schedule, hold_ms=hold_ms, measured_at_ns=measured_at, wall_time=wall_time(),
                         min_frames=min_frames, decoder=decoder, setup=setup,
                         led_latency_bound_ms=led_latency_bound_ms)


def summarize_led(frames: dict, schedule: list, *, hold_ms: float, measured_at_ns: int, wall_time: str,
                  min_frames: int = 30, min_decoded_ratio: float = 0.5, decoder=None, setup: Optional[dict] = None,
                  led_latency_bound_ms: float = DEFAULT_LED_LATENCY_BOUND_MS) -> dict:
    decoder = decoder or sc.decode
    lit = {seq: ((b + a) / 2.0) for seq, b, a in schedule}           # 点亮时刻 = 写入前后的中点
    order = [seq for seq, _, _ in schedule]
    nxt = {order[i]: lit[order[i + 1]] for i in range(len(order) - 1)}   # 下一个序号点亮的时刻
    write_ms = [(a - b) / 1e6 for _, b, a in schedule]
    gpio_bound = round(max(write_ms) / 2.0, 3) if write_ms else None
    cams, usable_offsets, stats = {}, {}, {}
    for name, fr in frames.items():
        diffs = []
        for f in fr:
            if f.image is None:
                continue
            seq = decoder(f.image)
            if seq is None or seq not in nxt:
                continue
            mid = (lit[seq] + nxt[seq]) / 2.0
            diffs.append((f.t_ns - mid) / 1e6)
        decoded = len(diffs)
        if diffs:
            arr = np.asarray(diffs)
            med = float(np.median(arr))
            keep = np.abs(arr - med) <= 100.0
            rejected = int((~keep).sum())
            arr = arr[keep]
            med = float(np.median(arr))
            std = float(arr.std())
            cams[name] = {"camera": name, "frames_total": len(fr), "frames_decoded": len(arr),
                          "decoded_ratio": round(len(arr) / len(fr), 4) if fr else 0.0, "offset_ms": round(med, 3),
                          "p95_abs_deviation_ms": round(float(np.quantile(np.abs(arr - med), 0.95)), 3),
                          "std_ms": round(std, 3), "outliers_rejected": rejected}
            stats[name] = 1.96 * std / (len(arr) ** 0.5)
            if len(arr) >= min_frames and len(arr) / len(fr) >= min_decoded_ratio:
                usable_offsets[name] = round(med, 3)
        else:
            cams[name] = {"camera": name, "frames_total": len(fr), "frames_decoded": 0, "decoded_ratio": 0.0,
                          "offset_ms": None, "p95_abs_deviation_ms": None, "std_ms": None, "outliers_rejected": 0}
        del decoded
    bound = round((gpio_bound or 0.0) + led_latency_bound_ms, 3)
    pair = None
    if len(usable_offsets) >= 2:
        v = list(usable_offsets.values())
        pair = round(max(v) - min(v), 3)
    return {
        "method": "led_reference", "absolute": True, "measured_at_wall": wall_time, "measured_at_ns": measured_at_ns,
        "cameras": cams,
        "max_abs_offset_ms": round(max(abs(v) for v in usable_offsets.values()), 3) if usable_offsets else None,
        "inter_camera_ms": pair,
        "usable": bool(usable_offsets) and len(usable_offsets) == len(frames),
        "display_latency_included": False,
        "uncertainty_ms": {
            "statistical": round(max(stats.values()), 3) if stats else None,
            "hold_quantization": round(hold_ms / 2.0, 3), "gpio_write": gpio_bound,
            "led_latency_bound": led_latency_bound_ms, "led_latency_bound_is_assumed": True,
            "bias_bound_ms": bound,
            "bias_range_ms": {c: [round(o - bound, 3), round(o + bound, 3)] for c, o in usable_offsets.items()},
        },
        "setup": setup or {}, "hold_ms": hold_ms, "led_changes": len(schedule),
        "note": "offset_ms = 帧时间戳 − LED 点亮时刻（取保持时间中点）；不含屏幕显示延迟；"
                "LED 点亮延迟用假设上界；舵机读数的时间戳误差未用此法测量。",
    }


def merge_sync(primary: dict, cross_check: Optional[dict]) -> dict:
    """主结果（LED）加一份交叉核对（屏幕法）。屏幕法的偏差含显示延迟，只作参考，不进判定。"""
    out = dict(primary)
    if cross_check:
        out["screen_cross_check"] = {k: cross_check.get(k) for k in (
            "method", "measured_at_wall", "cameras", "max_abs_offset_ms", "inter_camera_ms", "uncertainty_ms")}
    return out
