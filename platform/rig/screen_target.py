"""屏幕时钟的“靶标”：在那排编码格子外面加一圈黑框和白边，相机拍到整张画面后能把它找出来。

- `render_target(value_ms)`：整块靶标（白边 + 一格宽的黑框 + 2 格高的编码带），
  显示端用同一套编码（浏览器版见 `screen_display.py`）。
- `find_and_decode(image)`：在任意相机画面里找黑框四边形，透视矫正后读出毫秒读数；找不到或校验不过返回 None。

只假设：靶标在画面里完整可见、没有镜像。允许缩放、旋转、透视。**没有拿真相机拍的画面测过**，
测试用的是合成画面（缩放、旋转、透视、噪声、对比度下降）。依赖 opencv（没装时 `find_and_decode` 报错）。
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from . import screen_clock as sc

FRAME_CELLS = 1                      # 黑框厚度（格）
STRIP_ROWS = 2                       # 编码带高度（格）
QUIET_CELLS = 2                      # 白边（格）
OUTER_W_CELLS = sc.N_CELLS + 2 * FRAME_CELLS
OUTER_H_CELLS = STRIP_ROWS + 2 * FRAME_CELLS
ASPECT = OUTER_W_CELLS / OUTER_H_CELLS
_WARP_CELL = 8


def render_target(value_ms: int, cell_px: int = 8) -> np.ndarray:
    """灰度图：白底，中间是黑框围住的编码带。"""
    c = cell_px
    q = QUIET_CELLS
    h = (OUTER_H_CELLS + 2 * q) * c
    w = (OUTER_W_CELLS + 2 * q) * c
    img = np.full((h, w), 255, dtype=np.uint8)
    y0, x0 = q * c, q * c
    img[y0:y0 + OUTER_H_CELLS * c, x0:x0 + OUTER_W_CELLS * c] = 0
    cells = np.array(sc.encode_cells(value_ms), dtype=np.uint8)
    strip = np.repeat(np.repeat(cells[None, :], STRIP_ROWS * c, axis=0), c, axis=1)
    ys = slice(y0 + FRAME_CELLS * c, y0 + (FRAME_CELLS + STRIP_ROWS) * c)
    xs = slice(x0 + FRAME_CELLS * c, x0 + (FRAME_CELLS + sc.N_CELLS) * c)
    img[ys, xs] = strip
    return img


def _cv2():
    try:
        import cv2
    except ImportError as exc:                           # pragma: no cover
        raise RuntimeError("opencv 没有安装；在相机画面里定位靶标需要 opencv-python(-headless)") from exc
    return cv2


def _order_corners(pts: np.ndarray) -> np.ndarray:
    """按 左上、右上、右下、左下 排序。"""
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype=np.float32)


THRESHOLDS = (None, 40, 70, 100, 130)           # None = Otsu；其余是固定阈值：黑框比周围任何背景都暗


def _candidates(gray: np.ndarray, cv2) -> list:
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    min_area = (gray.shape[0] * gray.shape[1]) * 1e-4
    out = []
    for th in THRESHOLDS:
        if th is None:
            _, binary = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        else:
            _, binary = cv2.threshold(blur, th, 255, cv2.THRESH_BINARY_INV)
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:12]:
            if cv2.contourArea(cnt) < min_area:
                break
            peri = cv2.arcLength(cnt, True)
            approx = None
            for eps in (0.006, 0.01, 0.015, 0.02, 0.03):      # 靶标又扁又长，拟合精度太松会把短边吃掉
                a = cv2.approxPolyDP(cnt, eps * peri, True)
                if len(a) == 4:
                    approx = a
                    break
                if len(a) < 4:
                    break
            if approx is None or not cv2.isContourConvex(approx):
                continue
            quad = _order_corners(approx.reshape(4, 2).astype(np.float32))
            w = (np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2
            h = (np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2
            long_, short = max(w, h), max(min(w, h), 1e-6)
            if 0.6 * ASPECT <= long_ / short <= 1.6 * ASPECT:
                out.append((quad, w >= h))
    return out


def find_and_decode(image: np.ndarray) -> Optional[int]:
    """在整张相机画面里找靶标并读出毫秒读数。"""
    cv2 = _cv2()
    img = np.asarray(image)
    gray = img if img.ndim == 2 else cv2.cvtColor(img.astype(np.uint8), cv2.COLOR_BGR2GRAY)
    gray = gray.astype(np.uint8)
    dst_w, dst_h = OUTER_W_CELLS * _WARP_CELL, OUTER_H_CELLS * _WARP_CELL
    dst = np.array([[0, 0], [dst_w, 0], [dst_w, dst_h], [0, dst_h]], dtype=np.float32)
    for quad, horizontal in _candidates(gray, cv2):
        # 长边竖着时把四个角循环一位；180° 翻转由校验判断
        base = quad if horizontal else np.roll(quad, -1, axis=0)
        for rot in (0, 2):
            src = np.roll(base, -rot, axis=0)
            m = cv2.getPerspectiveTransform(src, dst)
            warped = cv2.warpPerspective(gray, m, (dst_w, dst_h), flags=cv2.INTER_LINEAR)
            y0 = (FRAME_CELLS * _WARP_CELL) + _WARP_CELL // 2
            y1 = (FRAME_CELLS + STRIP_ROWS) * _WARP_CELL - _WARP_CELL // 2
            x0, x1 = FRAME_CELLS * _WARP_CELL, (FRAME_CELLS + sc.N_CELLS) * _WARP_CELL
            value = sc.decode(warped[y0:y1, x0:x1])
            if value is not None:
                return value
    return None
