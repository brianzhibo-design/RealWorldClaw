"""屏幕时钟的显示端：本机起一个小网页服务，用浏览器全屏显示靶标（黑框 + 毫秒格），相机对着屏幕拍。

做法：
- 页面里的 JavaScript 先向本机 `/now` 取台架时钟（`Clock.now_ns()`），多次往返、取往返最短的一次来估计
  “页面时间 → 台架时钟”的偏移，不确定度记为半个往返；每 5 秒重估一次。
- 每个刷新周期（`requestAnimationFrame`）按偏移算出此刻的台架毫秒数，画成靶标；编码与 `screen_clock.encode_cells`
  一一对应（测试里用 node 对过）。
- 页面每 2 秒把估计的刷新率和时钟对齐不确定度 POST 回 `/report`，服务端汇总后写进同步实测的不确定度。

局限（**都没有在真机上测过**）：浏览器把画面真正亮到屏幕上有延迟（`requestAnimationFrame` 到像素亮起），这个办法测不出，
只能在不确定度里写成“假设上界”；浏览器在后台/被遮挡时会降刷新率，页面要保持在前台全屏。
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from . import screen_clock as sc
from . import screen_target as st

JS_ENCODE = """
function encodeCells(v) {
  v = v >>> 0;
  const g = (v ^ (v >>> 1)) >>> 0;
  const c = ((((v & 255) + ((v >>> 8) & 255) + ((v >>> 16) & 255) + ((v >>> 24) & 255)) ^ 0xA5) & 255);
  const cells = [0, 255, 0, 255];
  for (let i = 31; i >= 0; i--) cells.push(((g >>> i) & 1) ? 255 : 0);
  for (let i = 7; i >= 0; i--) cells.push(((c >>> i) & 1) ? 255 : 0);
  return cells;
}
"""

PAGE = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8"><title>台架屏幕时钟</title>
<style>html,body{margin:0;background:#fff;overflow:hidden}canvas{display:block}
#msg{position:fixed;left:8px;bottom:6px;font:12px sans-serif;color:#888}</style></head>
<body><canvas id="c"></canvas><div id="msg">连接台架时钟…（全屏显示，保持在前台）</div>
<script>
%(js_encode)s
const N_CELLS = %(n_cells)d, FRAME = %(frame)d, STRIP_ROWS = %(strip_rows)d, QUIET = %(quiet)d;
const OUTER_W = N_CELLS + 2 * FRAME, OUTER_H = STRIP_ROWS + 2 * FRAME;
const cv = document.getElementById('c'), ctx = cv.getContext('2d');
let offset = null, linkUnc = null, best = null, lastSync = -1e9, deltas = [], lastT = null;
async function now() { const r = await fetch('/now', {cache: 'no-store'}); return Number(await r.text()) / 1e6; }
async function sync() {
  let bestRtt = 1e9, off = null;
  for (let i = 0; i < 15; i++) {
    const t0 = performance.now(), s = await now(), t1 = performance.now();
    if (t1 - t0 < bestRtt) { bestRtt = t1 - t0; off = s - (t0 + t1) / 2; }
  }
  offset = off; linkUnc = bestRtt / 2; lastSync = performance.now();
}
function draw() {
  const W = innerWidth, H = innerHeight;
  const cell = Math.max(2, Math.floor(Math.min(W / (OUTER_W + 2 * QUIET), H / (OUTER_H + 2 * QUIET))));
  if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, W, H);
  const x0 = Math.floor((W - OUTER_W * cell) / 2), y0 = Math.floor((H - OUTER_H * cell) / 2);
  ctx.fillStyle = '#000'; ctx.fillRect(x0, y0, OUTER_W * cell, OUTER_H * cell);
  if (offset === null) return;
  const v = Math.floor(performance.now() + offset) %% 4294967296;
  const cells = encodeCells(v);
  for (let i = 0; i < N_CELLS; i++) {
    ctx.fillStyle = cells[i] ? '#fff' : '#000';
    ctx.fillRect(x0 + (FRAME + i) * cell, y0 + FRAME * cell, cell, STRIP_ROWS * cell);
  }
}
function frame(t) {
  if (lastT !== null) { deltas.push(t - lastT); if (deltas.length > 120) deltas.shift(); }
  lastT = t; draw(); requestAnimationFrame(frame);
}
async function report() {
  if (offset === null || deltas.length < 30) return;
  const d = deltas.slice().sort((a, b) => a - b), med = d[Math.floor(d.length / 2)];
  fetch('/report', {method: 'POST', body: JSON.stringify({refresh_hz: 1000 / med, link_uncertainty_ms: linkUnc,
    width: innerWidth, height: innerHeight, dpr: devicePixelRatio})});
  document.getElementById('msg').textContent =
    '刷新约 ' + (1000 / med).toFixed(1) + ' Hz，时钟对齐 ±' + linkUnc.toFixed(2) + ' ms';
}
(async () => { await sync(); requestAnimationFrame(frame);
  setInterval(report, 2000);
  setInterval(() => { if (performance.now() - lastSync > 5000) sync(); }, 1000); })();
</script></body></html>
"""


def page_html() -> str:
    return PAGE % {"js_encode": JS_ENCODE, "n_cells": sc.N_CELLS, "frame": st.FRAME_CELLS,
                   "strip_rows": st.STRIP_ROWS, "quiet": st.QUIET_CELLS}


class ScreenClockServer:
    """`start()` 后在浏览器里打开 `url`，全屏、保持前台；`display_stats()` 给出页面报告的刷新率和对齐不确定度。"""

    def __init__(self, clock, *, host: str = "127.0.0.1", port: int = 0, stale_s: float = 10.0) -> None:
        self.clock, self.host, self.port, self.stale_s = clock, host, port, stale_s
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._last: Optional[dict] = None
        self._last_at: float = 0.0
        self._reports = 0
        self._lock = threading.Lock()

    @property
    def url(self) -> str:
        assert self._server is not None, "server not started"
        return f"http://{self.host}:{self._server.server_address[1]}/"

    def start(self) -> None:
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:           # 不往终端刷日志
                pass

            def _send(self, body: bytes, ctype: str) -> None:
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path.split("?")[0] == "/now":
                    self._send(str(outer.clock.now_ns()).encode(), "text/plain")
                elif self.path.split("?")[0] in ("/", "/index.html"):
                    self._send(page_html().encode("utf-8"), "text/html; charset=utf-8")
                else:
                    self.send_error(404)

            def do_POST(self) -> None:
                if self.path != "/report":
                    self.send_error(404)
                    return
                import time
                try:
                    data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                except ValueError:
                    self.send_error(400)
                    return
                with outer._lock:
                    outer._last, outer._last_at = data, time.monotonic()
                    outer._reports += 1
                self._send(b"ok", "text/plain")

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def display_stats(self) -> Optional[dict]:
        """页面最近一次报告；页面超过 `stale_s` 秒没报告（没打开、在后台）就返回 None。"""
        import time
        with self._lock:
            if self._last is None or time.monotonic() - self._last_at > self.stale_s:
                return None
            d = self._last
            return {"refresh_hz": round(float(d["refresh_hz"]), 2),
                    "link_uncertainty_ms": round(float(d["link_uncertainty_ms"]), 3),
                    "screen_px": [d.get("width"), d.get("height")], "device_pixel_ratio": d.get("dpr"),
                    "reports": self._reports, "source": "browser requestAnimationFrame"}

    def wait_for_page(self, timeout_s: float = 60.0) -> bool:
        import time
        t_end = time.monotonic() + timeout_s
        while time.monotonic() < t_end:
            if self.display_stats() is not None:
                return True
            time.sleep(0.2)
        return False
