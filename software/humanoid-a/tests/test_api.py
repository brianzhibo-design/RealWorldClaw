"""端到端：模拟核心 → 机器人守护进程 → HTTPS 局域网接口（证书钉扎、配对、角色）→ MCP 桥（子进程）。"""
import asyncio
import base64
import json
import math
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from rwc_h1a.auth import Auth  # noqa: E402
from rwc_h1a.client import ApiError, PinError, RobotAPI  # noqa: E402
from rwc_h1a.core_client import CoreClient, open_tcp  # noqa: E402
from rwc_h1a.face import FaceLink, SimFace  # noqa: E402
from rwc_h1a.manifest import Registry, default_dir  # noqa: E402
from rwc_h1a.media import SimCameras  # noqa: E402
from rwc_h1a.robot import Robot  # noqa: E402
from rwc_h1a.robotd import ensure_cert, wire_pairing  # noqa: E402
from rwc_h1a.safety import Audit  # noqa: E402
from rwc_h1a.server import ApiServer  # noqa: E402
from rwc_h1a.sim.core_sim import SimCore  # noqa: E402


class Stack:
    """在后台线程里起一整套（和 robotd --sim 一样，只是能从测试里摸到内部）。"""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="rwc-test-")
        self.ready = threading.Event()
        self.t = threading.Thread(target=self._run, daemon=True)
        self.t.start()
        if not self.ready.wait(20):
            raise RuntimeError("起不来")

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._start())
        self.ready.set()
        self.loop.run_forever()

    async def _start(self):
        reg = Registry.load_dir(default_dir())
        self.core = SimCore(reg)
        srv = await self.core.serve("127.0.0.1", 0)
        r, w = await open_tcp("127.0.0.1", srv.sockets[0].getsockname()[1])
        self.client = CoreClient(r, w)
        await self.client.start()
        self.face = SimFace("F1")
        self.robot = Robot(self.client, reg, self.face, SimCameras(self.core), Audit(os.path.join(self.tmp, "audit.jsonl")),
                           sim=True, name="rwc-h1a-test")
        await self.robot.start()
        self.auth = Auth(os.path.join(self.tmp, "tokens.json"))
        cert, key = ensure_cert(os.path.join(self.tmp, "tls"), "rwc-h1a-test.local")
        self.api = ApiServer(self.robot, self.auth, self.loop, "127.0.0.1", 0, cert, key).start()
        wire_pairing(self.robot, self.auth, self.face, self.api, "rwc-h1a-test")

    def on_loop(self, fn, *a, **kw):
        async def go():
            return fn(*a, **kw)
        return asyncio.run_coroutine_threadsafe(go(), self.loop).result(5)

    @property
    def url(self):
        return f"https://127.0.0.1:{self.api.port}"

    def pair(self, role, name):
        self.on_loop(self.core.long_press_confirm)
        for _ in range(100):
            if self.face.state.get("code"):
                break
            time.sleep(0.02)
        code = self.face.state["code"]
        self.face.state["code"] = None
        api = RobotAPI(self.url, insecure_no_pin=True)
        api.info()
        api.fingerprint = api.seen_fingerprint
        api.insecure_no_pin = False
        if role == "operator":                               # 操作员令牌：输完配对码后，现场的人还要短按一下确认键
            threading.Timer(0.5, lambda: self.on_loop(self.core.press_confirm)).start()
        r = api.request("POST", "/v1/pair", {"code": code, "name": name, "role": role})
        return RobotAPI(self.url, r["token"], api.seen_fingerprint)


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Stack()
        cls.agent = cls.s.pair("agent", "test-agent")
        cls.observer = cls.s.pair("observer", "test-dashboard")
        cls.operator = cls.s.pair("operator", "test-operator")

    def test_01_info_pinning_and_auth(self):
        with self.assertRaises(PinError):                         # B-19：HTTPS 缺指纹拒绝静默跳过校验
            RobotAPI(self.s.url).info()
        info = RobotAPI(self.s.url, insecure_no_pin=True).info()
        self.assertEqual(info["fingerprint"], self.agent.fingerprint)
        with self.assertRaises(ApiError) as cm:
            RobotAPI(self.s.url, None, self.agent.fingerprint).status()
        self.assertEqual(cm.exception.status, 401)
        bad = "AA:" * 31 + "AA"
        with self.assertRaises(PinError):
            RobotAPI(self.s.url, self.agent.token, bad).status()
        with self.assertRaises(ApiError) as cm:                  # 窗口没开
            RobotAPI(self.s.url, None, self.agent.fingerprint).request("POST", "/v1/pair", {"code": "000000", "name": "x"})
        self.assertEqual(cm.exception.body["code"], "E_PAIRING_CLOSED")
        with open(os.path.join(self.s.tmp, "tokens.json"), encoding="utf-8") as f:
            stored = f.read()
        self.assertNotIn(self.agent.token, stored)                # 只存哈希
        self.assertEqual(oct(os.stat(os.path.join(self.s.tmp, "tokens.json")).st_mode & 0o777), "0o600")

    def test_02_roles(self):
        st = self.observer.status()
        self.assertEqual(st["modules"]["right_arm"]["model"], "RWC-H1A-ARM")
        with self.assertRaises(ApiError) as cm:
            self.observer.call("look", {"yaw": 10, "pitch": 0})
        self.assertEqual(cm.exception.status, 422)
        self.assertEqual(cm.exception.body["code"], "E_PERMISSION")
        self.assertTrue(self.observer.stop()["ok"])               # 停止谁都能按
        names = {t["name"] for t in self.observer.tools()["tools"]}
        self.assertEqual(names, {"robot_status", "list_modules", "stop_all"})
        with self.assertRaises(ApiError):
            self.agent.request("GET", "/v1/audit")
        self.assertTrue(len(self.operator.request("GET", "/v1/audit?n=5")["audit"]) > 0)

    def test_03_look_reach_grasp(self):
        r = self.agent.call("look_at", {"x": 0, "y": 400, "z": 720})
        self.assertLess(r["head"]["pitch"], 0)
        self.agent.call("arm_pose", {"arm": "right", "pose": "ready"})
        d = self.agent.call("arm_reach", {"arm": "right", "x": 176, "y": 330, "z": 740, "approach": "forward", "dry_run": True})
        self.assertTrue(d["reachable"])                                     # 72 cm 桌沿上 60 mm 高的杯子：从前面够得到
        self.assertNotIn("result", d)
        r = self.agent.call("arm_reach", {"arm": "right", "x": 180, "y": 260, "z": 520, "approach": "any"})
        self.assertIn("joints", r)
        tip = self.agent.status()["arms"]["right"]["tool_tip_mm"]
        self.assertLess(sum((a - b) ** 2 for a, b in zip(tip, (180, 260, 520))) ** 0.5, 6.0)
        with self.assertRaises(ApiError) as cm:
            self.agent.call("arm_reach", {"arm": "right", "x": 176, "y": 850, "z": 600})
        self.assertEqual(cm.exception.body["code"], "E_UNREACHABLE")
        with self.assertRaises(ApiError) as cm:
            self.agent.call("arm_joints", {"arm": "right", "s1": 0, "s2": 5, "s3": 0, "s4": 0, "s5": 0})
        self.assertEqual(cm.exception.body["code"], "E_KEEP_OUT")
        self.s.on_loop(self.s.core.place_object, 4, width=30.0, mass_g=150.0, stiff=4.0)
        self.agent.call("hand_open", {"hand": "right"})
        r = self.agent.call("hand_grasp", {"hand": "right", "force_n": 8})
        self.assertTrue(r["result"]["holding"])
        r = self.agent.call("hand_grasp", {"hand": "left"})
        self.assertIn("没抓到", r["note"])
        self.agent.call("hand_release", {"hand": "right"})

    def test_04_base_and_camera(self):
        r = self.agent.call("move_base", {"forward_mm": 300, "left_mm": 0, "turn_deg": 30})
        self.assertTrue(r["ok"])
        odom = self.agent.status()["base"]["odom"]
        self.assertAlmostEqual(odom["yaw_deg"], 30.0, delta=1.0)
        r = self.agent.call("camera_snapshot", {"camera": "head"})
        self.assertTrue(base64.b64decode(r["image_base64"]).startswith(b"\x89PNG"))
        raw, ctype = self.agent.request("GET", "/v1/camera/head.png", raw=True)
        self.assertEqual(ctype, "image/png")
        with self.assertRaises(ApiError) as cm:
            self.agent.call("move_base", {"forward_mm": 900, "left_mm": 900, "turn_deg": 0})
        self.assertEqual(cm.exception.body["code"], "E_LIMIT")

    def _confirm_soon(self):
        t = threading.Timer(0.5, lambda: self.s.on_loop(self.s.core.press_confirm))
        t.start()
        return t

    def test_04b_obstacle_and_maintenance_mode(self):
        """有东西挡着、被架起来、检修模式：agent 从状态和错误里看得懂。"""
        core, step = self.s.core, {"forward_mm": 50, "left_mm": 0, "turn_deg": 0}
        x, y, yaw = self.s.on_loop(core.base_pose)
        b = self.agent.status()["base"]
        self.assertEqual((b["sensing"], b["free_mm"]["forward"]), ("ok", 1020))
        try:
            a = math.radians(yaw)
            self.s.on_loop(core.thing, x - 300 * math.sin(a), y + 300 * math.cos(a), 60)    # 车头前面 15 mm
            time.sleep(0.4)
            self.assertLess(self.agent.status()["base"]["free_mm"]["forward"], 20)
            with self.assertRaises(ApiError) as cm:
                self.agent.call("move_base", step)
            self.assertEqual(cm.exception.body["code"], "E_BLOCKED")
            self.assertIn("前面", cm.exception.body["message"])
            self.assertIn("反方向", cm.exception.body["hint"])
            self.s.on_loop(core.clear_world)
            self.s.on_loop(core.drop, 0, 0, -1)                                            # 架起来了
            time.sleep(0.4)
            self.assertTrue(any("抬起来" in w for w in self.agent.status()["warnings"]))
            with self.assertRaises(ApiError):
                self.agent.call("move_base", step)
            with self.assertRaises(ApiError):
                self.agent.bench(30)                                                       # agent 开不了检修模式
            with self.assertRaises(ApiError) as cm:
                self.operator.bench(601)
            self.assertEqual(cm.exception.body["code"], "E_PAYLOAD")
            t = self._confirm_soon()
            self.assertEqual(self.operator.bench(30)["result"]["seconds"], 30)
            t.join()
            st = self.agent.status()
            self.assertTrue(20 <= st["bench_s"] <= 30, st)
            self.assertTrue(any("检修模式" in w for w in st["warnings"]))
            self.assertTrue(self.agent.call("move_base", step)["ok"])
            self.operator.bench(0)                                                         # 关掉不用按键
            self.assertNotIn("bench_s", self.agent.status())
            with self.assertRaises(ApiError):
                self.agent.call("move_base", step)
        finally:
            self.s.on_loop(core.clear_world)
            time.sleep(0.4)
        self.assertTrue(self.agent.call("move_base", step)["ok"])

    def test_05b_broken_estop_needs_repair(self):
        """急停按下了 12 V 却没断：状态里说清楚，修好并完整按一次之前不能恢复。"""
        core = self.s.core
        self.s.on_loop(core.set_estop, True, "rail")
        time.sleep(3.6)
        st = self.agent.status()
        self.assertIn("12 V", st["estop_fault"])
        self.assertTrue(any("检修" in w for w in st["warnings"]))
        self.s.on_loop(core.set_estop, False)
        time.sleep(0.2)
        with self.assertRaises(ApiError) as cm:
            self.operator.request("POST", "/v1/resume", {})
        self.assertEqual(cm.exception.body["code"], "E_SAFE_STOP")
        self.s.on_loop(core.set_estop, True)
        time.sleep(0.4)
        self.s.on_loop(core.set_estop, False)
        time.sleep(0.2)
        t = self._confirm_soon()
        self.operator.request("POST", "/v1/resume", {})
        t.join()
        self.assertNotIn("estop_fault", self.agent.status())
        self.assertTrue(self.agent.call("look", {"yaw": 0, "pitch": 0})["ok"])

    def test_05_estop_and_resume(self):
        self.s.on_loop(self.s.core.set_estop, True)
        time.sleep(0.2)
        st = self.agent.status()
        self.assertTrue(st["estop"])
        with self.assertRaises(ApiError) as cm:
            self.agent.call("look", {"yaw": 5, "pitch": 0})
        self.assertEqual(cm.exception.body["code"], "E_SAFE_STOP")
        self.s.on_loop(self.s.core.set_estop, False)
        with self.assertRaises(ApiError):
            self.agent.request("POST", "/v1/resume", {})               # agent 不能恢复
        if hasattr(self.s.core, "CONFIRM_S"):                           # 不按确认键：不恢复（模拟器把 10 s 调短测）
            self.s.core.CONFIRM_S = 0.3
            try:
                with self.assertRaises(ApiError) as cm:
                    self.operator.request("POST", "/v1/resume", {})
                self.assertEqual(cm.exception.body["code"], "E_CONFIRM")
            finally:
                self.s.core.CONFIRM_S = 10.0
        t = threading.Timer(0.5, lambda: self.s.on_loop(self.s.core.press_confirm))
        t.start()
        self.operator.request("POST", "/v1/resume", {})                 # 操作员发恢复，现场的人按一下
        t.join()
        self.assertTrue(self.agent.call("look", {"yaw": 5, "pitch": 0})["ok"])
        audit = self.operator.request("GET", "/v1/audit?n=20")["audit"]
        self.assertTrue(any(a["tool"] == "resume" and a["ok"] for a in audit))

    def test_06_mcp_bridge(self):
        code = ("import sys; sys.path.insert(0, %r); from rwc_h1a.mcp_server import main; "
                "main(['--url', %r, '--token', %r, '--fingerprint', %r])") % (ROOT, self.s.url, self.agent.token, self.agent.fingerprint)
        p = subprocess.Popen([sys.executable, "-I", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        def rpc(obj):
            p.stdin.write(json.dumps(obj) + "\n")
            p.stdin.flush()

        def read_until(pred, timeout=20):
            t0 = time.time()
            while time.time() - t0 < timeout:
                line = p.stdout.readline()
                if not line:
                    break
                m = json.loads(line)
                if pred(m):
                    return m
            self.fail("MCP 没回")
        try:
            rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}})
            m = read_until(lambda m: m.get("id") == 1)
            self.assertEqual(m["result"]["protocolVersion"], "2025-06-18")
            self.assertIn("REAL robot", m["result"]["instructions"])
            rpc({"jsonrpc": "2.0", "method": "notifications/initialized"})
            rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            names = {t["name"] for t in read_until(lambda m: m.get("id") == 2)["result"]["tools"]}
            self.assertTrue({"look", "arm_reach", "hand_grasp", "move_base", "stop_all"} <= names)
            rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "look", "arguments": {"yaw": 15, "pitch": -5}}})
            r = read_until(lambda m: m.get("id") == 3)["result"]
            self.assertFalse(r["isError"])
            rpc({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "camera_snapshot", "arguments": {"camera": "head"}}})
            r = read_until(lambda m: m.get("id") == 4)["result"]
            self.assertEqual(r["content"][1]["type"], "image")
            rpc({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "look", "arguments": {"yaw": 150, "pitch": 0}}})
            r = read_until(lambda m: m.get("id") == 5)["result"]
            self.assertTrue(r["isError"])
            time.sleep(1.0)                                            # 等事件流连上
            self.s.on_loop(self.s.core.detach, 5)                      # 拔掉左手 → 工具表变了
            read_until(lambda m: m.get("method") == "notifications/tools/list_changed")
            self.s.on_loop(self.s.core.attach, 5, "tool-t1")          # 换上触控笔
            read_until(lambda m: m.get("method") == "notifications/tools/list_changed")
            rpc({"jsonrpc": "2.0", "id": 6, "method": "tools/list"})
            names = {t["name"] for t in read_until(lambda m: m.get("id") == 6)["result"]["tools"]}
            self.assertIn("tap_at", names)
        finally:
            p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()

    def test_07_tap_with_stylus(self):
        self.s.on_loop(self.s.core.attach, 5, "tool-t1")
        time.sleep(0.5)
        self.agent.call("arm_pose", {"arm": "left", "pose": "ready"})
        r = self.agent.call("tap_at", {"arm": "left", "x": -176, "y": 370, "z": 600, "surface": "upright"})
        self.assertEqual(r["press_mm"], 3.0)
        tip = self.agent.status()["arms"]["left"]["tool_tip_mm"]
        self.assertLess(abs(tip[1] - 355), 6)                              # 点完退回屏幕前 15 mm
        r = self.agent.call("tap_at", {"arm": "left", "x": -176, "y": 150, "z": 300, "surface": "flat"})
        self.assertEqual(r["surface"], "flat")
        with self.assertRaises(ApiError) as cm:                             # 桌面上平放的手机：够不到
            self.agent.call("tap_at", {"arm": "left", "x": -176, "y": 350, "z": 730, "surface": "flat"})
        self.assertEqual(cm.exception.body["code"], "E_UNREACHABLE")
        with self.assertRaises(ApiError) as cm:
            self.agent.call("tap_at", {"arm": "right", "x": 150, "y": 300, "z": 450})
        self.assertEqual(cm.exception.body["code"], "E_UNSUPPORTED")


    def test_08_pairing_privacy(self):
        """配对窗口开着时：agent 从接口拿不到配对码、不能拍照；配操作员不按键就不发令牌；审计不记配对码。"""
        self.s.on_loop(self.s.core.long_press_confirm)
        for _ in range(300):
            if self.s.face.state.get("code"):
                break
            time.sleep(0.02)
        code, orig_text = self.s.on_loop(lambda: (self.s.face.state["code"], self.s.face.state["text"]))
        for caller, args in ((self.agent, {}), (self.agent, {"text": "伪造"}), (self.operator, {"text": "伪造"})):
            with self.assertRaises(ApiError) as cm:
                caller.call("face", args)
            self.assertEqual((cm.exception.status, cm.exception.body["code"]), (422, "E_BUSY"))
        self.assertEqual(self.s.face.state["text"], orig_text)
        f = self.s.face.public_state()
        self.assertNotIn("code", f)
        self.assertTrue(f.get("pairing"))
        self.assertNotIn(code, json.dumps(f))
        self.assertNotIn(code, json.dumps(self.agent.status(), ensure_ascii=False))
        with self.assertRaises(ApiError) as cm:
            self.agent.call("camera_snapshot", {"camera": "head"})
        self.assertEqual(cm.exception.body["code"], "E_BUSY")
        self.assertTrue(RobotAPI(self.s.url, None, self.agent.fingerprint).info()["pairing_open"])
        quick = hasattr(self.s.core, "CONFIRM_S")
        if quick:
            self.s.core.CONFIRM_S = 0.3
        try:
            api = RobotAPI(self.s.url, None, self.agent.fingerprint)
            with self.assertRaises(ApiError) as cm:                  # 码对了，但现场没人按：不给操作员令牌
                api.request("POST", "/v1/pair", {"code": code, "name": "sneaky", "role": "operator"}, timeout=30)
            self.assertEqual(cm.exception.body["code"], "E_CONFIRM")
        finally:
            if quick:
                self.s.core.CONFIRM_S = 10.0
        self.assertFalse(RobotAPI(self.s.url, None, self.agent.fingerprint).info()["pairing_open"])   # 一次长按只配一次
        self.assertTrue(self.agent.call("camera_snapshot", {"camera": "head"})["ok"])
        self.assertTrue(self.agent.call("face", {"expression": "happy"})["ok"])
        with open(os.path.join(self.s.tmp, "audit.jsonl"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn('"tool": "pair"', text)
        self.assertNotIn(code, text)
        self.assertFalse(any(t["name"] == "sneaky" for t in self.operator.request("GET", "/v1/tokens")["tokens"]))

    def test_09_params_and_face_type(self):
        with self.assertRaises(ApiError) as cm:
            self.operator.request("GET", "/v1/audit?n=0")
        self.assertEqual(cm.exception.status, 400)
        with self.assertRaises(ApiError) as cm:
            self.observer.request("GET", "/v1/events?since=-1")
        self.assertEqual(cm.exception.status, 400)
        with self.assertRaises(ApiError) as cm:
            self.agent.request("POST", "/v1/face_type", {"face": "F2"})
        self.assertEqual(cm.exception.status, 403)
        self.assertEqual(self.operator.request("POST", "/v1/face_type", {"face": "F2"})["face"], "F2")
        self.assertEqual(self.agent.status()["face"], "F2")
        self.operator.request("POST", "/v1/face_type", {"face": "F1"})

    def test_09b_fingertip_kit(self):
        with self.assertRaises(ApiError) as cm:
            self.agent.request("POST", "/v1/fingertip_kit", {"hand": "right", "kit": "finray"})
        self.assertEqual(cm.exception.status, 403)                  # agent 不能改
        with self.assertRaises(ApiError) as cm:
            self.operator.request("POST", "/v1/fingertip_kit", {"hand": "right", "kit": "soft"})
        self.assertEqual(cm.exception.status, 400)

        def kit_now():
            for _ in range(30):
                k = self.agent.status()["hands"]["right"].get("fingertip_kit")
                if k == want:
                    return k
                time.sleep(0.1)
            return k
        tip0 = self.agent.status()["arms"]["right"]["tool_tip_mm"]
        r = self.operator.request("POST", "/v1/fingertip_kit", {"hand": "right", "kit": "finray"})
        self.assertEqual((r["hand"], r["kit"]), ("right", "finray"))
        want = "finray"
        self.assertEqual(kit_now(), "finray")
        tip1 = self.agent.status()["arms"]["right"]["tool_tip_mm"]
        moved = sum((a - b) ** 2 for a, b in zip(tip1, tip0)) ** 0.5
        self.assertAlmostEqual(moved, 11.5, delta=1.0)              # 抓取中心外移 120 - 108.5（坐标取整到 mm）
        self.operator.request("POST", "/v1/fingertip_kit", {"hand": "right", "kit": "hard"})
        want = "hard"
        self.assertEqual(kit_now(), "hard")

    def test_10_dry_run_checks_everything(self):
        far = self.agent.call("arm_reach", {"arm": "right", "x": 176, "y": 850, "z": 600, "dry_run": True})
        self.assertEqual((far["reachable"], far["code"]), (False, "E_UNREACHABLE"))
        ok = self.agent.call("arm_reach", {"arm": "right", "x": 176, "y": 150, "z": 280, "approach": "down", "dry_run": True})
        self.assertTrue(ok["reachable"], ok)
        before = self.agent.status()["arms"]["right"]["tool_tip_mm"]
        self.assertEqual(self.agent.status()["arms"]["right"]["tool_tip_mm"], before)     # dry_run 不动

    def test_11_fingertip_kit_moves_tcp(self):
        s = self.s

        def kit(k):
            fut = asyncio.run_coroutine_threadsafe(s.client.run(4, "set_fingertip_kit", {"kit": k}, caller="human"), s.loop)
            self.assertEqual(fut.result(5)[1]["status"], "done")
            for _ in range(150):                                     # fingertip_kit 每秒报一次
                if s.on_loop(lambda: s.robot.state(4).get("fingertip_kit")) == k:
                    return
                time.sleep(0.02)
            self.fail("核心没报新的 fingertip_kit")
        self.assertEqual(s.on_loop(s.robot.tool_offset, "right"), 108.5)
        kit("finray")
        self.assertEqual(s.on_loop(s.robot.tool_offset, "right"), 120.0)   # 软指：抓取中心外移到前缘中段
        kit("hard")
        self.assertEqual(s.on_loop(s.robot.tool_offset, "right"), 108.5)

    def _raw_tls_post(self, port, path, headers):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in headers) + "\r\n"
        with socket.create_connection(("127.0.0.1", port), timeout=2.0) as raw:
            with ctx.wrap_socket(raw, server_hostname="127.0.0.1") as sock:
                sock.settimeout(2.0)
                sock.sendall(req.encode("ascii"))
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                head, _, rest = data.partition(b"\r\n\r\n")
                status = int(head.split(b"\r\n", 1)[0].split(b" ")[1])
                while not rest or not rest.rstrip().endswith(b"}"):
                    chunk = sock.recv(4096)
                    if not chunk:
                        break
                    rest += chunk
                return status, json.loads(rest) if rest else {}

    def test_12_content_length_and_auth_order(self):
        """A-03 回归：负数/非整数/重复 Content-Length 回 400 且不挂起，超限回 413，受保护端点先鉴权后读体。"""
        port = self.s.api.port
        agent_h = [("Authorization", "Bearer " + self.agent.token)]
        for bad in ("-1", "abc", "+5", "1_0"):
            st, body = self._raw_tls_post(port, "/v1/pair", [("Content-Length", bad)])
            self.assertEqual((st, body.get("code")), (400, "E_PAYLOAD"), bad)
            st, body = self._raw_tls_post(port, "/v1/tools/look", agent_h + [("Content-Length", bad)])
            self.assertEqual((st, body.get("code")), (400, "E_PAYLOAD"), bad)
        st, body = self._raw_tls_post(port, "/v1/pair", [("Content-Length", "2"), ("Content-Length", "2")])
        self.assertEqual((st, body.get("code")), (400, "E_PAYLOAD"))
        st, body = self._raw_tls_post(port, "/v1/pair", [("Content-Length", "70000")])
        self.assertEqual((st, body.get("code")), (413, "E_PAYLOAD"))
        st, body = self._raw_tls_post(port, "/v1/tools/look", agent_h + [("Content-Length", "70000")])
        self.assertEqual((st, body.get("code")), (413, "E_PAYLOAD"))
        st, body = self._raw_tls_post(port, "/v1/stop", [("Content-Length", "70000")])
        self.assertEqual((st, body.get("code")), (401, "E_AUTH"))
        st, body = self._raw_tls_post(port, "/v1/stop", [("Content-Length", "-1")])
        self.assertEqual((st, body.get("code")), (401, "E_AUTH"))
        st, body = self._raw_tls_post(port, "/v1/face_type", agent_h + [("Content-Length", "-1")])
        self.assertEqual((st, body.get("code")), (403, "E_PERMISSION"))

    def test_13_tls_silent_client_does_not_block(self):
        """A-03 回归：静默 TCP 连接不得卡死 accept 或阻塞 POST /v1/stop，且握手超时后释放连接槽。"""
        cert = os.path.join(self.s.tmp, "tls", "cert.pem")
        key = os.path.join(self.s.tmp, "tls", "key.pem")
        srv = ApiServer(self.s.robot, self.s.auth, self.s.loop, "127.0.0.1", 0, cert, key,
                        handshake_timeout=0.8, max_workers=3).start()
        try:
            url = f"https://127.0.0.1:{srv.port}"
            with socket.create_connection(("127.0.0.1", srv.port), timeout=2.0) as silent:
                t0 = time.monotonic()
                res = RobotAPI(url, self.operator.token, self.operator.fingerprint, timeout=2.0).stop()
                elapsed = time.monotonic() - t0
                self.assertTrue(res["ok"])
                self.assertLess(elapsed, 0.6)
                silent.settimeout(2.5)
                try:
                    self.assertEqual(silent.recv(16), b"")
                except (ConnectionResetError, BrokenPipeError):
                    pass
            # 槽位占满时立刻关闭多余连接，超时释放后可恢复正常请求
            hogs = [socket.create_connection(("127.0.0.1", srv.port), timeout=2.0) for _ in range(3)]
            try:
                time.sleep(0.05)
                with socket.create_connection(("127.0.0.1", srv.port), timeout=1.0) as extra:
                    extra.settimeout(0.5)
                    try:
                        self.assertEqual(extra.recv(16), b"")
                    except (ConnectionResetError, BrokenPipeError):
                        pass
            finally:
                for s in hogs:
                    s.close()
            time.sleep(1.0)
            self.assertTrue(RobotAPI(url, self.operator.token, self.operator.fingerprint, timeout=2.0).stop()["ok"])
        finally:
            srv.stop()

    def test_14_pair_rate_limit_and_audit_throttle(self):
        """B-13 回归：/v1/pair 按 IP 限流（并发不关窗、保留 5 次错码关窗、超限 429），失败审计 60 s 合并为 1 条。"""
        cert = os.path.join(self.s.tmp, "tls", "cert.pem")
        key = os.path.join(self.s.tmp, "tls", "key.pem")
        auth = Auth(None)
        srv = ApiServer(self.s.robot, auth, self.s.loop, "127.0.0.1", 0, cert, key,
                        pair_rate_max=5, pair_rate_window=60.0, pair_fail_delay=0.4).start()
        audit_path = os.path.join(self.s.tmp, "audit.jsonl")
        with open(audit_path, encoding="utf-8") as fh:
            before = len(fh.readlines())
        try:
            url = f"https://127.0.0.1:{srv.port}"
            code = auth.start_pairing(120)
            wrong = "000000" if code != "000000" else "999999"
            bar = threading.Barrier(8)
            results = []
            lock = threading.Lock()

            def attack():
                bar.wait()
                try:
                    RobotAPI(url, None, srv.fingerprint, timeout=5.0).request(
                        "POST", "/v1/pair", {"code": wrong, "name": "spam"})
                    res = (200, None)
                except ApiError as e:
                    res = (e.status, e.body.get("code"))
                with lock:
                    results.append(res)

            threads = [threading.Thread(target=attack) for _ in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(5.0)
            self.assertEqual(results.count((403, "E_PAIRING_CODE")), 1, results)
            self.assertEqual(results.count((429, "E_RATE")), 7, results)
            self.assertTrue(auth.pairing_open())                      # 并发突发未关停配对窗

            cli = RobotAPI(url, None, srv.fingerprint, timeout=5.0)
            seq_codes = []
            for _ in range(4):
                with self.assertRaises(ApiError) as cm:
                    cli.request("POST", "/v1/pair", {"code": wrong, "name": "spam"})
                seq_codes.append((cm.exception.status, cm.exception.body["code"]))
            self.assertEqual(seq_codes, [(403, "E_PAIRING_CODE")] * 3 + [(403, "E_PAIRING_CLOSED")])
            self.assertFalse(auth.pairing_open())                     # 5 次错码关窗契约保留

            auth.start_pairing(120)                                   # 重开窗口后，已超限 IP 仍被 429 挡住
            with self.assertRaises(ApiError) as cm:
                cli.request("POST", "/v1/pair", {"code": wrong, "name": "spam"})
            self.assertEqual((cm.exception.status, cm.exception.body["code"]), (429, "E_RATE"))
            self.assertTrue(auth.pairing_open())
        finally:
            srv.stop()
        with open(audit_path, encoding="utf-8") as fh:
            added = [json.loads(ln) for ln in fh.readlines()[before:]]
        pair_fails = [r for r in added if r.get("tool") == "pair" and not r.get("ok")]
        self.assertEqual(len(pair_fails), 1, pair_fails)

    def test_15_face_type_error_and_kit_cache(self):
        """B-12/B-14 回归：/v1/face_type 断屏或写入失败回 503（非静默 200）；/v1/fingertip_kit 立即更新本地缓存。"""
        class FailFace(SimFace):
            last_error = "nvs write failed"

            def send(self, msg):
                return False

        orig = self.s.robot.face
        try:
            self.s.robot.face = FaceLink("/nonexistent/rwc-face", "F1")
            with self.assertRaises(ApiError) as cm:
                self.operator.request("POST", "/v1/face_type", {"face": "F2"})
            self.assertEqual(cm.exception.status, 503)
            self.assertEqual(cm.exception.body["code"], "E_NO_MODULE")
            self.assertIs(cm.exception.body["persisted"], False)
            self.assertEqual(self.agent.status()["face"], "F1")

            self.s.robot.face = FailFace("F1")
            with self.assertRaises(ApiError) as cm:
                self.operator.request("POST", "/v1/face_type", {"face": "F3"})
            self.assertEqual(cm.exception.status, 503)
            self.assertEqual(cm.exception.body["code"], "E_FAILED")
            self.assertIs(cm.exception.body["persisted"], False)
            self.assertIn("nvs write failed", cm.exception.body["message"])
            self.assertEqual(self.agent.status()["face"], "F1")
        finally:
            self.s.robot.face = orig

        r = self.operator.request("POST", "/v1/fingertip_kit", {"hand": "right", "kit": "finray"})
        self.assertEqual(r["kit"], "finray")
        self.assertEqual(self.s.on_loop(lambda: self.s.robot.state(4).get("fingertip_kit")), "finray")
        self.assertEqual(self.s.on_loop(self.s.robot.tool_offset, "right"), 120.0)
        self.operator.request("POST", "/v1/fingertip_kit", {"hand": "right", "kit": "hard"})
        self.assertEqual(self.s.on_loop(lambda: self.s.robot.state(4).get("fingertip_kit")), "hard")

    def test_16_mcp_token_file_pin_and_stop_all(self):
        """B-19 回归：MCP 桥缺指纹拒连 HTTPS；支持 --token-file；慢动作进行中 stop_all 不被阻塞。"""
        bad_code = f"import sys; sys.path.insert(0, {ROOT!r}); from rwc_h1a.mcp_server import main; main(['--url', {self.s.url!r}])"
        bad = subprocess.run([sys.executable, "-I", "-c", bad_code], capture_output=True, text=True, timeout=10)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("--fingerprint", bad.stderr)

        tok_file = os.path.join(self.s.tmp, "mcp.token")
        with open(tok_file, "w", encoding="utf-8") as fh:
            fh.write(self.agent.token + "\n")
        code = ("import sys; sys.path.insert(0, %r); from rwc_h1a.mcp_server import main; "
                "main(['--url', %r, '--token-file', %r, '--fingerprint', %r])") % (
            ROOT, self.s.url, tok_file, self.agent.fingerprint)
        p = subprocess.Popen([sys.executable, "-I", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                                      "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                 "clientInfo": {"name": "t", "version": "0"}}}) + "\n")
            p.stdin.flush()
            while json.loads(p.stdout.readline()).get("id") != 0:
                pass
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": "move_base",
                                                 "arguments": {"forward_mm": 800, "left_mm": 0, "turn_deg": 0, "speed_mm_s": 50}}}) + "\n")
            p.stdin.flush()
            for _ in range(250):                                      # 等核心确实开始移动，再发 stop_all（避免启动竞态）
                if self.s.on_loop(lambda: bool(self.s.robot.state(3).get("busy"))):
                    break
                time.sleep(0.02)
            t0 = time.monotonic()
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                      "params": {"name": "stop_all", "arguments": {}}}) + "\n")
            p.stdin.flush()
            got = {}
            while 1 not in got or 2 not in got:
                line = p.stdout.readline()
                if not line:
                    self.fail(f"MCP 提前退出，已收 {got}")
                m = json.loads(line)
                if m.get("id") in (1, 2):
                    got[m["id"]] = (time.monotonic() - t0, m["result"])
            stop_dt, stop_res = got[2]
            move_res = got[1][1]
            self.assertLess(stop_dt, 3.0)
            self.assertFalse(stop_res["isError"], stop_res)
            self.assertTrue(move_res["isError"], move_res)
            self.assertEqual(json.loads(move_res["content"][0]["text"])["code"], "E_ABORTED")
        finally:
            p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()


    def test_17_sse_revoke_and_cap(self):
        """SSE 并发数受 max_sse 上限约束（503 E_BUSY 且不阻塞 /v1/stop），吊销令牌后立即断开并释放槽位。"""
        srv = ApiServer(self.s.robot, self.s.auth, self.s.loop, "127.0.0.1", 0,
                        allow_http_localhost=True, max_sse=2, sse_heartbeat=0.15).start()
        t1, r1 = self.s.auth.issue("sse-1", "observer")
        t2, r2 = self.s.auth.issue("sse-2", "observer")
        socks = []

        def open_sse(tok, since):
            sk = socket.create_connection(("127.0.0.1", srv.port), timeout=3.0)
            sk.sendall(f"GET /v1/events?since={since} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                       f"Authorization: Bearer {tok}\r\n\r\n".encode())
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = sk.recv(4096)
                if not chunk:
                    break
                buf += chunk
            hdr, _, rest = buf.partition(b"\r\n\r\n")
            status = int(hdr.split(b"\r\n", 1)[0].split()[1])
            return sk, status, hdr, rest

        try:
            since = self.s.robot.ev_seq
            s1, st1, _h1, _b1 = open_sse(t1, since)
            socks.append(s1)
            self.assertEqual(st1, 200)
            s2, st2, _h2, _b2 = open_sse(t2, since)
            socks.append(s2)
            self.assertEqual(st2, 200)

            s3, st3, _h3, b3 = open_sse(t2, since)
            try:
                while True:
                    chunk = s3.recv(4096)
                    if not chunk:
                        break
                    b3 += chunk
            finally:
                s3.close()
            self.assertEqual(st3, 503)
            self.assertEqual(json.loads(b3)["code"], "E_BUSY")

            # 槽位占满时 /v1/stop 仍立即可用
            self.assertTrue(RobotAPI(f"http://127.0.0.1:{srv.port}", t2).stop()["ok"])

            # 吊销 t1 后，s1 立即收到 EOF 且不收到吊销后事件
            self.assertTrue(self.operator.request("DELETE", f"/v1/tokens/{r1['id']}")["ok"])
            self.s.on_loop(lambda: self.s.robot._push_event({"event": "after_revoke", "source": "robot"}))
            s1.settimeout(2.0)
            tail = b""
            while True:
                chunk = s1.recv(4096)
                if not chunk:
                    break
                tail += chunk
            self.assertNotIn(b"after_revoke", tail)

            # 槽位释放后新 SSE 可重新接入
            opened = False
            for _ in range(30):
                s4, st4, _h4, _b4 = open_sse(t2, self.s.robot.ev_seq)
                if st4 == 200:
                    socks.append(s4)
                    opened = True
                    break
                s4.close()
                time.sleep(0.05)
            self.assertTrue(opened, "吊销 SSE 后未释放并发槽位")
        finally:
            for sk in socks:
                try:
                    sk.close()
                except OSError:
                    pass
            with self.s.robot.cond:
                self.s.robot.cond.notify_all()
            srv.stop()
            self.s.auth.revoke(r1["id"])
            self.s.auth.revoke(r2["id"])

    def test_18_error_500_sanitized(self):
        """GET/POST 未捕获异常返回 500 E_INTERNAL 时脱敏，原始异常仅记服务端日志；CoreError 仍回 422 E_CORE。"""
        async def boom(name, _args, _who=None):
            if name == "core_boom":
                e = RuntimeError("core detail")
                e.code = 23
                raise e
            raise RuntimeError(f"SECRET_{name}_LEAK")

        with mock.patch.object(self.s.robot, "call", boom), \
                self.assertLogs("rwc.api", level="ERROR") as logs:
            with self.assertRaises(ApiError) as cm_get:
                self.agent.request("GET", "/v1/status")
            with self.assertRaises(ApiError) as cm_post:
                self.agent.request("POST", "/v1/tools/list_modules", {"args": {}})
            with self.assertRaises(ApiError) as cm_core:
                self.agent.request("POST", "/v1/tools/core_boom", {"args": {}})

        for cm in (cm_get, cm_post):
            self.assertEqual(cm.exception.status, 500)
            self.assertEqual(cm.exception.body["code"], "E_INTERNAL")
            self.assertEqual(cm.exception.body["message"], "服务器内部错误")
            self.assertNotIn("SECRET_", json.dumps(cm.exception.body, ensure_ascii=False))
        self.assertEqual(cm_core.exception.status, 422)
        self.assertEqual(cm_core.exception.body["code"], "E_CORE")
        joined = "\n".join(logs.output)
        self.assertIn("SECRET_robot_status_LEAK", joined)
        self.assertIn("SECRET_list_modules_LEAK", joined)


if __name__ == "__main__":
    unittest.main()
