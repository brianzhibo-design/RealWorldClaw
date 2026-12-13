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
import threading
import time

log = logging.getLogger("rwc.face")

EXPRESSIONS = ("neutral", "happy", "thinking", "surprised", "sad", "listening", "speaking", "sleep", "error")
FACE_TYPES = {
    "F0": {"name": "标准面罩", "caps": ["text"], "camera_window": "pc_visor"},
    "F1": {"name": "全屏面", "caps": ["text", "qr"], "camera_window": "pc_visor"},
    "F2": {"name": "隐私面", "caps": ["text"], "camera_window": "shutter"},
    "F3": {"name": "开放面", "caps": ["text", "qr"], "camera_window": "open"},
}


class SimFace:
    def __init__(self, face_type="F0"):
        self.face_type = face_type
        self.state = {"expr": "neutral", "text": "", "code": None, "qr": None}
        self.history = []
        self.secret_until = 0.0          # 配对窗口开着到什么时候：这期间屏上的码和字不给 agent 看

    @property
    def caps(self):
        return FACE_TYPES.get(self.face_type, FACE_TYPES["F0"])["caps"]

    def send(self, msg):
        self.history.append(msg)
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
        self.face_type = face_type
        return self.send({"cmd": "set_face", "face": face_type})


class FaceLink(SimFace):
    """真屏：写 JSON 行。屏不在（没插头、F3 拆了屏线）时只记日志，不影响其他功能。"""

    def __init__(self, path="/dev/rwc-face", face_type=None):
        super().__init__(face_type or "F0")
        self.path = path
        self.lock = threading.Lock()
        self.fd = None
        self.hello = {}
        self._open(face_type)

    def _open(self, configured=None):
        try:
            import termios
            import tty
            self.fd = os.open(self.path, os.O_RDWR | os.O_NOCTTY)
            tty.setraw(self.fd)
            attrs = termios.tcgetattr(self.fd)
            attrs[6][termios.VMIN], attrs[6][termios.VTIME] = 0, 5
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
            os.write(self.fd, b'{"cmd":"hello"}\n')
            buf = os.read(self.fd, 512).decode("utf-8", "replace")
            for line in buf.splitlines():
                if line.startswith("{"):
                    h = json.loads(line)
                    if h.get("hello") == "rwc-face":
                        self.hello = h
        except (OSError, ValueError) as e:
            log.warning("面部屏幕不可用（%s）：%s", self.path, e)
            self.fd = None
            return
        on_screen = self.hello.get("face")
        if configured and configured != on_screen:          # 配置文件写了面型号：以它为准，改写屏里记的
            log.info("面型号：配置 %s，屏里记的 %s，改成 %s", configured, on_screen or "（没设过）", configured)
            self.set_face(configured)
        elif on_screen in FACE_TYPES:
            self.face_type = on_screen

    def send(self, msg):
        super().send(msg)
        if self.fd is None:
            return False
        with self.lock:
            try:
                os.write(self.fd, (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
                return True
            except OSError as e:
                log.warning("写屏失败：%s", e)
                return False
