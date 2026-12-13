"""上位机和面部屏的连接（用伪终端扮屏）：面型号以配置为准时改写屏里记的；没配置时用屏里记的；屏不在时不影响别的。"""
import json
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from rwc_h1a.face import FaceLink  # noqa: E402


class FakeScreen:
    """只懂 hello 和 set_face 的假屏（回复格式同固件 0.2.0）。"""

    def __init__(self, saved=""):
        self.saved, self.got = saved, []
        self.master, slave = os.openpty()
        self.path = os.ttyname(slave)
        self._slave = slave
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        buf = b""
        while True:
            try:
                d = os.read(self.master, 1024)
            except OSError:
                return
            if not d:
                return
            buf += d
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                m = json.loads(line)
                self.got.append(m)
                if m["cmd"] == "hello":
                    face = f',"face":"{self.saved}"' if self.saved else ""
                    qr = '["qr","text"]' if self.saved in ("F1", "F3") else '["text"]'
                    os.write(self.master, f'{{"hello":"rwc-face"{face},"w":320,"h":240,"caps":{qr},"fw":"0.2.0"}}\n'.encode())
                elif m["cmd"] == "set_face":
                    self.saved = m["face"]
                    os.write(self.master, b'{"ok":true}\n')
                else:
                    os.write(self.master, b'{"ok":true}\n')


def settle(s, n):
    """等假屏读完 n 条（写进伪终端和对面读出来之间有一点时差）。"""
    t = time.monotonic() + 2.0
    while len(s.got) < n and time.monotonic() < t:
        time.sleep(0.01)
    time.sleep(0.05)


class TestFaceLink(unittest.TestCase):
    def test_config_overrides_screen(self):
        s = FakeScreen(saved="F0")
        f = FaceLink(s.path, "F1")
        settle(s, 2)
        self.assertEqual(f.face_type, "F1")
        self.assertIn({"cmd": "set_face", "face": "F1"}, s.got)
        self.assertIn("qr", f.caps)

    def test_screen_remembers_when_no_config(self):
        s = FakeScreen(saved="F2")
        f = FaceLink(s.path, None)
        self.assertEqual(f.face_type, "F2")
        self.assertFalse(any(m["cmd"] == "set_face" for m in s.got))
        f.show_pairing("482913", "9F:3A:77:C2:10:5B:AA:01", 120, qr="rwc://pair?x")
        settle(s, 3)
        self.assertEqual([m["cmd"] for m in s.got], ["hello", "code", "text"])
        self.assertFalse(any(m["cmd"] == "qr" for m in s.got))                # 隐私面不发二维码

    def test_never_set_defaults_to_f0(self):
        s = FakeScreen(saved="")
        f = FaceLink(s.path, None)
        self.assertEqual(f.face_type, "F0")

    def test_screen_missing(self):
        f = FaceLink("/nonexistent/rwc-face", "F1")
        self.assertIsNone(f.fd)
        self.assertFalse(f.text("x"))                                         # 只记日志，不抛


if __name__ == "__main__":
    unittest.main()
