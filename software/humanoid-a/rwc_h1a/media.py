"""摄像头取图和说话。

真机：三只摄像头是同款（OV2735），只能按 USB 口位区分：udev 规则按核心板集线器的口位把它们固定成
/dev/rwc-cam-head、/dev/rwc-cam-rwrist、/dev/rwc-cam-lwrist（deploy/99-rwc.rules；首台用 deploy/probe-usb.sh 核对口位）；
取图用 ffmpeg（一次出 JPEG 和一张 32×18 灰度小图，用小图判断是不是全黑——隐私面的遮板合上了，或镜头被挡）。
说话用 espeak-ng（有就用），声音走头里的 USB 声卡。
模拟：生成一张示意 PNG（纯 Python 编码），不代表真实画面。
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import tempfile
import threading
import zlib

CAMERAS = {"head": "/dev/rwc-cam-head", "right_wrist": "/dev/rwc-cam-rwrist", "left_wrist": "/dev/rwc-cam-lwrist"}
CAMERA_PORT = {"head": 0, "right_wrist": 4, "left_wrist": 5}


class CameraError(Exception):
    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint


def png_encode(w, h, rgb_rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rgb_rows)

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


class Cameras:
    def __init__(self, devices=None, width=1280, height=720):
        self.devices = devices or CAMERAS
        self.size = f"{width}x{height}"

    def snapshot(self, name):
        dev = self.devices.get(name)
        if dev is None:
            raise CameraError("E_UNKNOWN_ITEM", f"没有摄像头 {name}", "可用：" + "、".join(self.devices))
        if not os.path.exists(dev):
            raise CameraError("E_NO_MODULE", f"{name} 摄像头不在（{dev}）", "腕部摄像头在手臂模块上；看 list_modules。")
        ff = shutil.which("ffmpeg")
        if not ff:
            raise CameraError("E_UNSUPPORTED", "机器人上没装 ffmpeg", "运维：sudo apt install ffmpeg")
        with tempfile.TemporaryDirectory() as td:
            jpg, gray = os.path.join(td, "f.jpg"), os.path.join(td, "g.raw")
            cmd = [ff, "-hide_banner", "-loglevel", "error", "-f", "v4l2", "-video_size", self.size, "-i", dev,
                   "-frames:v", "1", "-q:v", "4", jpg,
                   "-frames:v", "1", "-vf", "scale=32:18,format=gray", "-f", "rawvideo", gray]
            try:
                subprocess.run(cmd, check=True, timeout=6, capture_output=True)
            except (subprocess.SubprocessError, OSError) as e:
                raise CameraError("E_INTERNAL", f"{name} 取图失败：{e}", "过几秒再试；一直失败就重新插拔该模块。")
            with open(gray, "rb") as f:
                g = f.read()
            with open(jpg, "rb") as f:
                img = f.read()
        mean = sum(g) / max(1, len(g))
        return img, "image/jpeg", {"mean_luma": round(mean, 1), "dark": mean < 8}


class SimCameras:
    """模拟画面：头部看到桌面和放在夹爪里的东西（色块），腕部是近景。只为把流程跑通。"""

    def __init__(self, sim_core=None):
        self.sim = sim_core
        self.shutter_closed = False

    def snapshot(self, name):
        if name not in CAMERAS:
            raise CameraError("E_UNKNOWN_ITEM", f"没有摄像头 {name}", "可用：" + "、".join(CAMERAS))
        w, h = 160, 120
        if name == "head" and self.shutter_closed:
            rows = [[0, 0, 0] * w for _ in range(h)]
            return png_encode(w, h, rows), "image/png", {"mean_luma": 0.0, "dark": True}
        yaw = 0.0
        if self.sim and self.sim.module_at(0):
            yaw = self.sim.module_at(0).q[0]
        rows = []
        for y in range(h):
            r = []
            for x in range(w):
                if y < 60:
                    c = (200 - y, 205 - y, 215 - y // 2)                  # 墙
                else:
                    c = (150 + (x + int(yaw)) % 40, 120, 90)               # 桌面
                r.extend(c)
            rows.append(r)
        port = CAMERA_PORT[name]
        mod = self.sim.module_at(port) if (self.sim and port) else None
        if mod is not None and getattr(mod, "obj", None):
            for y in range(70, 100):
                for x in range(60, 100):
                    rows[y][3 * x:3 * x + 3] = [40, 110, 200]
        return png_encode(w, h, rows), "image/png", {"mean_luma": 150.0, "dark": False, "simulated": True}


def say(text, sim=False):
    """念出来。返回是否真的发声。"""
    if sim or not isinstance(text, str):
        return False
    clean = "".join(" " if ch in "\r\n\t" else ch for ch in text
                    if ch in "\r\n\t" or (ord(ch) >= 0x20 and ord(ch) != 0x7F)).strip()
    if not clean:
        return False
    tts = shutil.which("espeak-ng")
    if not tts:
        return False
    try:
        proc = subprocess.Popen(
            [tts, "-v", "cmn" if any("一" <= ch <= "鿿" for ch in clean) else "en", "-s", "160", "--", clean],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        threading.Thread(target=proc.wait, name="rwc-tts-reap", daemon=True).start()
        return True
    except OSError:
        return False
