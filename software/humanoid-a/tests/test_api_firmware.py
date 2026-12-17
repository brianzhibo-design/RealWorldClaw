"""整套上位机（agent 接口、配对、权限、急停恢复、MCP）接到在电脑上跑的核心固件（C++）上，把 test_api 的用例原样再跑一遍。

先编译：sh firmware/h-core/build.sh
再跑：python3 -I tests/test_api_firmware.py
"""
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import test_api as ta  # noqa: E402
import test_firmware as tf  # noqa: E402


class FwStack(ta.Stack):
    async def _start(self):
        reg = ta.Registry.load_dir(ta.default_dir())
        self.core = tf.FwCore()
        r, w = await ta.open_tcp("127.0.0.1", self.core.frame_port)
        self.client = ta.CoreClient(r, w)
        await self.client.start()
        self.face = ta.SimFace("F1")
        self.robot = ta.Robot(self.client, reg, self.face, ta.SimCameras(None),
                              ta.Audit(os.path.join(self.tmp, "audit.jsonl")), sim=True, name="rwc-h1a-fw")
        await self.robot.start()
        self.auth = ta.Auth(os.path.join(self.tmp, "tokens.json"))
        cert, key = ta.ensure_cert(os.path.join(self.tmp, "tls"), "rwc-h1a-fw.local")
        self.api = ta.ApiServer(self.robot, self.auth, self.loop, "127.0.0.1", 0, cert, key).start()
        ta.wire_pairing(self.robot, self.auth, self.face, self.api, "rwc-h1a-fw")

    def pair(self, role, name):
        self.on_loop(self.core.long_press_confirm)          # 真按键要按住 3 秒
        for _ in range(300):
            if self.face.state.get("code"):
                break
            time.sleep(0.02)
        code = self.face.state["code"]
        self.face.state["code"] = None
        api = ta.RobotAPI(self.url, insecure_no_pin=True)
        api.info()
        api.fingerprint = api.seen_fingerprint
        api.insecure_no_pin = False
        if role == "operator":                               # 操作员令牌：现场的人还要短按一下确认键
            ta.threading.Timer(0.5, lambda: self.on_loop(self.core.press_confirm)).start()
        r = api.request("POST", "/v1/pair", {"code": code, "name": name, "role": role})
        return ta.RobotAPI(self.url, r["token"], api.seen_fingerprint)


class FwApi(ta.TestApi):
    @classmethod
    def setUpClass(cls):
        cls.s = FwStack()
        cls.agent = cls.s.pair("agent", "test-agent")
        cls.observer = cls.s.pair("observer", "test-dashboard")
        cls.operator = cls.s.pair("operator", "test-operator")

    @classmethod
    def tearDownClass(cls):
        cls.s.core.close()                                   # 检查器若报内存或未定义行为，这里失败


if __name__ == "__main__":
    unittest.main()
