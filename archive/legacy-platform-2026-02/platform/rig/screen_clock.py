"""屏幕毫秒时钟：把台架时钟的毫秒读数画成一排黑白格，相机拍到后再读出来，与帧时间戳比对。

不用 OCR：32 位毫秒计数（格雷码，相邻毫秒只差一位）+ 8 位校验 + 4 个参考格，纯 numpy 即可编解码。
画到真实屏幕上的那一层（窗口、刷新）取决于主机，这里只管编码、解码和比对。

已知的局限（都**未实测**）：
- 屏幕自己的显示延迟（从“指令画上去”到“像素真亮起来”）没有计入，需要另测；
- 屏幕按固定刷新率更新（60 Hz 约 16.7 ms 一格），所以单帧读数的分辨率受刷新限制，靠多帧中位数压低；
- 相机的曝光时间内数值若发生变化，格子会糊，校验不过的帧被丢弃，并计入“解不出的帧”比例。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

REF_CELLS = (0, 255, 0, 255)           # 4 个参考格：黑白黑白，用来定阈值
DATA_BITS = 32
CHECK_BITS = 8
N_CELLS = len(REF_CELLS) + DATA_BITS + CHECK_BITS
MODULUS = 1 << DATA_BITS


def _gray(n: int) -> int:
    return n ^ (n >> 1)


def _ungray(g: int) -> int:
    n = 0
    while g:
        n ^= g
        g >>= 1
    return n


def _check(value: int) -> int:
    return (sum((value >> s) & 0xFF for s in (0, 8, 16, 24)) ^ 0xA5) & 0xFF


def encode_cells(value_ms: int) -> list[int]:
    """返回 N_CELLS 个 0/255 的格子值。"""
    v = int(value_ms) % MODULUS
    g = _gray(v)
    bits = [(g >> (DATA_BITS - 1 - i)) & 1 for i in range(DATA_BITS)]
    c = _check(v)
    bits += [(c >> (CHECK_BITS - 1 - i)) & 1 for i in range(CHECK_BITS)]
    return list(REF_CELLS) + [255 if b else 0 for b in bits]


def render(value_ms: int, cell_px: int = 6) -> np.ndarray:
    """画成 (cell_px, cell_px × N_CELLS) 的灰度图。"""
    cells = np.array(encode_cells(value_ms), dtype=np.uint8)
    return np.repeat(cells[None, :], cell_px, axis=0).repeat(cell_px, axis=1)


def decode(image: np.ndarray) -> Optional[int]:
    """从只含这排格子的图里读出毫秒读数；校验不过返回 None。图像宽度按 N_CELLS 等分。"""
    img = np.asarray(image, dtype=np.float64)
    if img.ndim == 3:
        img = img.mean(axis=2)
    h, w = img.shape
    if h < 1 or w < N_CELLS:
        return None
    centers = ((np.arange(N_CELLS) + 0.5) * w / N_CELLS).astype(int)
    row = img[h // 2]
    values = row[centers]
    dark, bright = (values[0] + values[2]) / 2, (values[1] + values[3]) / 2
    if bright - dark < 40:             # 对比度太低，读不出来
        return None
    bits = (values[len(REF_CELLS):] > (dark + bright) / 2).astype(int)
    g = 0
    for b in bits[:DATA_BITS]:
        g = (g << 1) | int(b)
    c = 0
    for b in bits[DATA_BITS:]:
        c = (c << 1) | int(b)
    value = _ungray(g)
    return value if c == _check(value) else None


def wrapped_diff_ms(a: int, b: int) -> int:
    """a - b，按 32 位毫秒计数回绕。"""
    return ((int(a) - int(b) + MODULUS // 2) % MODULUS) - MODULUS // 2


@dataclass
class CameraSyncResult:
    camera: str
    frames_total: int
    frames_decoded: int
    offset_ms: Optional[float]         # 中位数：帧时间戳 − 画面里的时钟读数；正数 = 时间戳比真实拍摄晚
    p95_abs_deviation_ms: Optional[float]
    std_ms: Optional[float]
    samples_ms: list
    outliers_rejected: int = 0

    def to_dict(self) -> dict:
        return {
            "camera": self.camera, "frames_total": self.frames_total, "frames_decoded": self.frames_decoded,
            "decoded_ratio": round(self.frames_decoded / self.frames_total, 4) if self.frames_total else 0.0,
            "offset_ms": self.offset_ms, "p95_abs_deviation_ms": self.p95_abs_deviation_ms, "std_ms": self.std_ms,
            "outliers_rejected": self.outliers_rejected,
        }


OUTLIER_GATE_MS = 100.0      # 偏离中位数这么多的读数当作误读丢弃（8 位校验偶尔会放过一个错的）


def measure_camera(camera: str, frames: list, decoder=None) -> CameraSyncResult:
    """frames: 带 t_ns 与 image 的帧。`decoder` 默认 `decode`（图里只有那排格子）；真相机画面用
    `screen_target.find_and_decode`（先在整张图里找靶标）。返回这一路相机的实测偏差。"""
    decoder = decoder or decode
    diffs: list[float] = []
    for f in frames:
        if f.image is None:
            continue
        shown = decoder(f.image)
        if shown is None:
            continue
        # 屏幕读数是向下取整的毫秒计数，真实时刻平均落在读数之后半毫秒，所以比对时加 0.5 ms 的区间中点修正
        t_ms = f.t_ns / 1e6
        diffs.append(wrapped_diff_ms(int(t_ms), shown) + (t_ms - int(t_ms)) - 0.5)
    if not diffs:
        return CameraSyncResult(camera, len(frames), 0, None, None, None, [])
    arr = np.asarray(diffs)
    med = float(np.median(arr))
    keep = np.abs(arr - med) <= OUTLIER_GATE_MS
    rejected = int((~keep).sum())
    arr = arr[keep]
    med = float(np.median(arr))
    return CameraSyncResult(camera, len(frames), len(arr), round(med, 3),
                            round(float(np.quantile(np.abs(arr - med), 0.95)), 3), round(float(arr.std()), 3),
                            [round(float(x), 3) for x in arr[:200]], rejected)


DEFAULT_DISPLAY_LATENCY_BOUND_MS = 35.0     # 占位假设：屏幕自身延迟不超过约两个 60 Hz 刷新周期；**未实测**


def summarize(results: list[CameraSyncResult], *, measured_at_ns: int, wall_time: str, min_frames: int = 30,
              min_decoded_ratio: float = 0.5, display: Optional[dict] = None,
              display_latency_bound_ms: float = DEFAULT_DISPLAY_LATENCY_BOUND_MS) -> dict:
    """汇总成写进采集包元数据的字典。只写实测值；没测到的字段为 None，不填默认。

    `display`：显示端自己报告的 {"refresh_hz": 估计的刷新率, "link_uncertainty_ms": 页面时钟与台架时钟对齐的不确定度}，
    没有就是 None（模拟里没有）。

    不确定度（`uncertainty_ms`）把已知的和假设的分开写，不合成一个看上去很精确的数：
    - statistical：中位数的 95% 区间（1.96·σ/√n，各相机取最大）——实测；
    - refresh_quantization：显示更新周期的一半——来自 `display.refresh_hz`，没有就是 None；
    - display_link：页面时钟与台架时钟对齐的不确定度——来自显示端，没有就是 None；
    - display_latency_bound：屏幕自身延迟的上界，**假设值、没有实测**。屏幕读数总是比真实时刻旧，所以
      测得的偏差 = 时间戳真偏差 + 显示延迟；真偏差落在 [测得 − 上界, 测得]（`bias_range_ms`）。
    两路相机看同一块屏幕，共有的显示延迟在相机之间互相抵消，所以 `inter_camera_ms` 不受它影响
    （仍受屏幕扫描位置和卷帘效应影响，未评估）。
    """
    cams = {r.camera: r.to_dict() for r in results}
    usable = [r for r in results if r.offset_ms is not None and r.frames_decoded >= min_frames
              and r.frames_decoded / max(r.frames_total, 1) >= min_decoded_ratio]
    offsets = {r.camera: r.offset_ms for r in usable}
    pair = None
    if len(offsets) >= 2:
        vals = list(offsets.values())
        pair = round(max(vals) - min(vals), 3)
    stat = None
    if usable:
        stat = round(max(1.96 * (r.std_ms or 0.0) / (r.frames_decoded ** 0.5) for r in usable), 3)
    refresh_hz = (display or {}).get("refresh_hz")
    link = (display or {}).get("link_uncertainty_ms")
    quant = round(500.0 / refresh_hz, 3) if refresh_hz else None
    ranges = {r.camera: [round(r.offset_ms - display_latency_bound_ms, 3), r.offset_ms] for r in usable}
    return {
        "method": "screen_ms_clock", "measured_at_wall": wall_time, "measured_at_ns": measured_at_ns,
        "cameras": cams,
        "max_abs_offset_ms": round(max(abs(v) for v in offsets.values()), 3) if offsets else None,
        "inter_camera_ms": pair,
        "usable": bool(usable) and len(usable) == len(results),
        "display_latency_included": False,
        "uncertainty_ms": {
            "statistical": stat, "refresh_quantization": quant, "display_link": link,
            "display_latency_bound": display_latency_bound_ms, "display_latency_bound_is_assumed": True,
            "bias_range_ms": ranges,
        },
        "display": display or None,
        "note": "offset_ms = 帧时间戳 − 画面里的时钟读数，含屏幕显示延迟（未测，见 uncertainty_ms）；"
                "舵机读数的时间戳误差未用此法测量。",
    }
