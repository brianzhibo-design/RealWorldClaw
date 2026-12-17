"""面部屏幕。头里的屏幕控制板（ESP32-S3）经颈口 USB 接到树莓派，是一个 USB 虚拟串口（/dev/rwc-face）。

协议（RWC-H1A-PR-001 第 8 节）：一行一个 JSON，UTF-8，\n 结尾，115200（USB 虚拟串口里这个数无所谓）。
上位机 → 屏：{"cmd":"expr","name":"happy"} / {"cmd":"text","text":"…","s":5} / {"cmd":"code","code":"123456","s":120}
             {"cmd":"qr","data":"…","s":120} / {"cmd":"clear"} / {"cmd":"bright","v":0.6} / {"cmd":"hello"}
             {"cmd":"set_face","face":"F2"}（屏记住面型号，存在屏的闪存里）
屏 → 上位机：{"hello":"rwc-face","face":"F1","w":320,"h":240,"caps":["qr","text"],"safe":[8,18,304,176],"fw":"0.2.0"}
             / {"ok":true} / {"err":"…"}
             "face" 只有用 set_face 设过才有；caps、safe（能看见的矩形）随面型号变：F0/F2 没有 "qr"（屏也拒收 qr 命令）。

面部可换（见 RWC-H1A-FH-001《可换面部与手部》）：F0 标准面罩、F1 全屏面、F2 隐私面（摄像头手动遮板）、F3 开放面（无面罩，开发用）。
换面不换屏：四种面都用同一块屏（ESP32-S3-Touch-LCD-2.8，2.8 英寸触摸屏，屏和控制板是一块板），横装，逻辑分辨率 320×240。
F0、F2 的面罩只露屏中间一条，F1 露 304×176，F3 整屏；屏自己按面型号排版（配对码出现时眼睛让位，最下面一行留给证书指纹）。
面型号存在屏板闪存里：换前壳后 `rwc face-type F2`（操作员令牌）设一次，重启也记得。/etc/rwc/robot.json 里写了 face_type 的话，
每次启动以它为准（和屏里记的不一样就改写屏里的）。以后可在前壳里放两颗编码磁铁、屏板上加两只霍尔开关自动识别。
"""
from __future__ import annotations

import json
import logging
import os
import select
import threading
import time
from collections import deque

log = logging.getLogger("rwc.face")
HISTORY_MAX = 200

EXPRESSIONS = ("neutral", "happy", "thinking", "surprised", "sad", "listening", "speaking", "sleep", "error")
FACE_TYPES = {
    "F0": {"name": "标准面罩", "caps": ["text"], "camera_window": "pc_visor"},
    "F1": {"name": "全屏面", "caps": ["text", "qr"], "camera_window": "pc_visor"},
    "F2": {"name": "隐私面", "caps": ["text"], "camera_window": "shutter"},
    "F3": {"name": "开放面", "caps": ["text", "qr"], "camera_window": "open"},
}


def _redact_history(msg):
    if not isinstance(msg, dict):
        return msg
    c = msg.get("cmd")
    if c == "code" and "code" in msg:
        return dict(msg, code="<redacted>")
    if c == "qr" and "data" in msg:
        return dict(msg, data="<redacted>")
    return dict(msg)


class SimFace:
    def __init__(self, face_type="F0"):
        self.face_type = face_type
        self.state = {"expr": "neutral", "text": "", "code": None, "qr": None}
        self.history = deque(maxlen=HISTORY_MAX)
        self.secret_until = 0.0          # 配对窗口开着到什么时候：这期间屏上的码和字不给 agent 看

    @property
    def caps(self):
        return FACE_TYPES.get(self.face_type, FACE_TYPES["F0"])["caps"]

    def send(self, msg):
        self.history.append(_redact_history(msg))
        c = msg.get("cmd")
        if c == "expr":
            self.state["expr"] = msg["name"]
        elif c == "text":
            self.state["text"] = msg["text"]
        elif c == "code":
            self.state["code"] = msg["code"]
        elif c == "qr":
            self.state["qr"] = msg["data"]
        elif c == "clear":
            self.state.update(text="", code=None, qr=None)
        return True

    def expression(self, name):
        return self.send({"cmd": "expr", "name": name})

    def text(self, text, seconds=5):
        return self.send({"cmd": "text", "text": text[:64], "s": seconds})

    def show_code(self, code, seconds=120, qr=None):
        self.send({"cmd": "code", "code": code, "s": seconds})
        if qr and "qr" in self.caps:
            self.send({"cmd": "qr", "data": qr, "s": seconds})

    def clear(self):
        return self.send({"cmd": "clear"})

    def show_pairing(self, code, fingerprint16, seconds=120, qr=None):
        """配对：屏上显示配对码、证书指纹前 16 位（F1/F3 再加二维码）。"""
        self.secret_until = time.monotonic() + seconds
        self.show_code(code, seconds, qr=qr)
        self.text(f"指纹 {fingerprint16}" if fingerprint16 else "本机开发：无证书", seconds)

    def end_pairing(self):
        self.secret_until = 0.0
        self.clear()

    def public_state(self):
        """给 agent 看的面部状态：配对码、二维码永远不给；配对期间屏上的字也不给（防 agent 借配对码给自己升权限）。"""
        s = {"expr": self.state.get("expr"), "text": self.state.get("text", ""), "face_type": self.face_type}
        if time.monotonic() < self.secret_until:
            s["text"], s["pairing"] = "", True
        return s

    def set_face(self, face_type):
        if face_type not in FACE_TYPES:
            raise ValueError(f"面型号只能是 {list(FACE_TYPES)}")
        prev = self.face_type
        self.face_type = face_type
        if not self.send({"cmd": "set_face", "face": face_type}):
            self.face_type = prev
            return False
        self.face_type = face_type
        return True


class FaceLink(SimFace):
    """真屏：写 JSON 行并读回一行应答；断线时关闭并尝试重连。屏不在时只记日志，不影响其他功能。"""

    def __init__(self, path="/dev/rwc-face", face_type=None, timeout=0.5, reconnect_cooldown=1.0):
        super().__init__(face_type or "F0")
        self.path = path
        self._configured = face_type
        self.timeout = timeout
        self.reconnect_cooldown = reconnect_cooldown
        self.lock = threading.Lock()
        self.fd = None
        self.hello = {}
        self.last_error = None
        self._rx = b""
        self._last_open = -1e9
        self._open(face_type)

    def close(self):
        with self.lock:
            self._close_locked()

    def _close_locked(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        self._rx = b""

    def _drain_locked(self):
        self._rx = b""
        if self.fd is None:
            return
        for _ in range(16):
            r, _, _ = select.select([self.fd], [], [], 0)
            if not r:
                break
            try:
                chunk = os.read(self.fd, 1024)
            except BlockingIOError:
                break
            if not chunk:
                raise OSError("面部屏已断开")

    def _write_all_locked(self, data: bytes):
        view = memoryview(data)
        deadline = time.monotonic() + self.timeout
        while view:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise OSError("写屏超时")
            _, w, _ = select.select([], [self.fd], [], rem)
            if not w:
                raise OSError("写屏超时")
            try:
                n = os.write(self.fd, view)
            except BlockingIOError:
                continue
            if n <= 0:
                raise OSError("写屏返回 0 字节")
            view = view[n:]

    def _readline_locked(self, timeout):
        deadline = time.monotonic() + timeout
        while b"\n" not in self._rx:
            rem = deadline - time.monotonic()
            if rem <= 0:
                return None
            r, _, _ = select.select([self.fd], [], [], rem)
            if not r:
                return None
            try:
                chunk = os.read(self.fd, 1024)
            except BlockingIOError:
                continue
            if not chunk:
                raise OSError("面部屏已断开")
            self._rx += chunk
            if len(self._rx) > 4096:
                self._rx = b""
                raise ValueError("面部屏应答行过长")
        raw, self._rx = self._rx.split(b"\n", 1)
        return raw.rstrip(b"\r").decode("utf-8", "replace")

    def _open(self, configured=None):
        with self.lock:
            return self._open_locked(configured)

    def _open_locked(self, configured=None):
        self._last_open = time.monotonic()
        self._close_locked()
        try:
            import termios
            import tty
        except ImportError as e:
            self.last_error = str(e)
            log.warning("面部屏幕不可用（%s）：%s", self.path, e)
            return False
        fd = None
        try:
            fd = os.open(self.path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            tty.setraw(fd)
            attrs = termios.tcgetattr(fd)
            attrs[6][termios.VMIN], attrs[6][termios.VTIME] = 0, 0
            termios.tcsetattr(fd, termios.TCSANOW, attrs)
            self.fd = fd
            fd = None
            self._drain_locked()
            self._write_all_locked(b'{"cmd":"hello"}\n')
            deadline = time.monotonic() + self.timeout
            hello = None
            while time.monotonic() < deadline:
                line = self._readline_locked(max(0.0, deadline - time.monotonic()))
                if line is None:
                    break
                s = line.strip()
                if not s.startswith("{"):
                    continue
                h = json.loads(s)
                if isinstance(h, dict) and h.get("hello") == "rwc-face":
                    hello = h
                    break
            if hello is None:
                raise OSError("握手超时")
            self.hello = hello
            self.last_error = None
        except (OSError, ValueError, termios.error) as e:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            self._close_locked()
            self.last_error = str(e)
            log.warning("面部屏幕不可用（%s）：%s", self.path, e)
            return False
        on_screen = self.hello.get("face")
        if configured and configured != on_screen:          # 配置文件写了面型号：以它为准，改写屏里记的
            log.info("面型号：配置 %s，屏里记的 %s，改成 %s", configured, on_screen or "（没设过）", configured)
            try:
                ok = self._send_once_locked({"cmd": "set_face", "face": configured})
            except OSError as e:
                self.last_error = str(e)
                ok = False
            if ok:
                self.face_type = configured
                self.history.append({"cmd": "set_face", "face": configured})
            elif on_screen in FACE_TYPES:
                self.face_type = on_screen
        elif on_screen in FACE_TYPES:
            self.face_type = on_screen
        return True

    def _send_once_locked(self, msg):
        self._drain_locked()
        self._write_all_locked((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        try:
            line = self._readline_locked(self.timeout)
        except ValueError as e:
            self.last_error = str(e)
            log.warning("%s", self.last_error)
            return False
        if line is None:
            self.last_error = "面部屏应答超时"
            log.warning("写屏后等应答超时（%s）", msg.get("cmd"))
            return False
        try:
            resp = json.loads(line)
        except ValueError as e:
            self.last_error = f"面部屏应答不是 JSON：{line[:80]}"
            log.warning("%s（%s）", self.last_error, e)
            return False
        if not isinstance(resp, dict):
            self.last_error = f"面部屏应答格式错误：{line[:80]}"
            log.warning("%s", self.last_error)
            return False
        if "err" in resp:
            self.last_error = str(resp["err"])
            log.warning("面部屏拒绝 %s：%s", msg.get("cmd"), self.last_error)
            return False
        if resp.get("ok") is True or (msg.get("cmd") == "hello" and resp.get("hello") == "rwc-face"):
            if msg.get("cmd") == "hello":
                self.hello = resp
            self.last_error = None
            return True
        self.last_error = f"面部屏应答异常：{line[:80]}"
        log.warning("%s", self.last_error)
        return False

    def _restore_expr_locked(self, cmd):
        if cmd != "expr" and self.state.get("expr"):
            self._send_once_locked({"cmd": "expr", "name": self.state["expr"]})

    def send(self, msg):
        super().send(msg)
        cmd = msg.get("cmd")
        cfg = None if cmd == "set_face" else self._configured
        with self.lock:
            if self.fd is None:
                if cmd != "set_face" and time.monotonic() - self._last_open < self.reconnect_cooldown:
                    return False
                if not self._open_locked(cfg):
                    return False
                try:
                    self._restore_expr_locked(cmd)
                    return self._send_once_locked(msg)
                except OSError as e:
                    self.last_error = str(e)
                    log.warning("重连后写屏失败：%s", e)
                    self._close_locked()
                    return False
            try:
                return self._send_once_locked(msg)
            except OSError as e:
                log.warning("面部屏通信断开，尝试重连：%s", e)
                self.last_error = str(e)
                self._close_locked()
                if not self._open_locked(cfg):
                    return False
                try:
                    self._restore_expr_locked(cmd)
                    return self._send_once_locked(msg)
                except OSError as e2:
                    self.last_error = str(e2)
                    log.warning("重连后写屏仍失败：%s", e2)
                    self._close_locked()
                    return False

    def set_face(self, face_type):
        if not super().set_face(face_type):
            return False
        if self._configured is not None:
            self._configured = face_type
        return True
