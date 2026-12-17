"""安全检查、端口刷新与 B 类主机侧回归用例：禁区离开、订阅不漏、过载计时、审计轮换、say、指尖缓存、FaceLink 与 MCP 桥。"""
import asyncio
import json
import os
import select
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import test_sim as ts  # noqa: E402
from rwc_h1a import kin, mcp_server, media, safety  # noqa: E402
from rwc_h1a.client import PinError, RobotAPI  # noqa: E402
from rwc_h1a.core_client import CoreError  # noqa: E402
from rwc_h1a.face import FaceLink, SimFace  # noqa: E402
from rwc_h1a.manifest import Registry, default_dir  # noqa: E402
from rwc_h1a.media import SimCameras  # noqa: E402
from rwc_h1a.proto import frame as F  # noqa: E402
from rwc_h1a.robot import Robot, ToolError  # noqa: E402
from rwc_h1a.sim.core_sim import MAX_SUBS  # noqa: E402

T, B = ("tool", "base"), ("fore", "base")
REG = Registry.load_dir(default_dir())
GRIPPER = float(REG.by_key["hand-p1"].x_tool["tcp_offset_mm"][2])      # 夹爪工具中心到腕口的距离


class TestPathCheck(unittest.TestCase):
    def run_with(self, table, steps=12):
        """table：第 i 步（0 = 起点）碰到的区域。用第一个关节角当步号。"""
        fake = lambda q, side, tool: sorted(table.get(round(q[0]), set()))   # noqa: E731
        with mock.patch.object(safety.kin, "keep_out_violations", fake):
            return safety.path_check([0, 0, 0, 0, 0], [steps, 0, 0, 0, 0], "right", 0.0, steps=steps)

    def test_escape_allowed(self):
        self.assertIsNone(self.run_with({0: {T}, 1: {T}, 2: {T}, 3: {T}}))

    def test_new_zone_on_the_way_rejected(self):
        self.assertEqual(self.run_with({0: {T}, 1: {T}, 2: {T, B}})[0], 2)

    def test_reentry_rejected(self):
        self.assertEqual(self.run_with({0: {T}, 1: {T}, 2: set(), 5: {T}})[0], 5)

    def test_target_must_be_clear(self):
        self.assertEqual(self.run_with({0: {T}, 12: {T}})[0], 12)
        self.assertEqual(self.run_with({12: {B}})[0], 12)

    def test_real_rest_pose(self):
        """断电后自然下垂（全 0）：模型认为夹爪挨着底盘上沿（余量内），但抬到 ready 是在离开，允许。"""
        hang, ready = [0.0] * 5, [35.0, -8.0, 70.0, -15.0, 0.0]
        self.assertTrue(safety.escaping(hang, "right", GRIPPER))
        self.assertIsNone(safety.path_check(hang, ready, "right", GRIPPER))
        self.assertIsNotNone(safety.path_check(ready, hang, "right", GRIPPER))      # 反过来放下去不行
        self.assertFalse(kin.keep_out_violations(ready, "right", GRIPPER))

    def test_other_target_catches_async_crossing(self):
        """B-11 回归：other_target 参与插值检查，可拦截两臂异步交叉（i != j）与目标姿态碰撞。"""
        with mock.patch.object(safety.kin, "keep_out_violations", return_value=[]):
            # 仅当右臂 x≈2 且左臂 x≈8（异步交叉点）时判定过近
            fake_close = lambda qr, ql, _tr, _tl: abs(qr[0] - 2.0) < 0.1 and abs(ql[0] - 8.0) < 0.1  # noqa: E731
            with mock.patch.object(safety.kin, "arms_too_close", fake_close):
                q0, q1 = [0, 0, 0, 0, 0], [10, 0, 0, 0, 0]
                self.assertIsNone(safety.path_check(q0, q1, "right", 0.0, other_q=[0, 0, 0, 0, 0], steps=10))
                self.assertIsNone(safety.path_check(q0, q1, "right", 0.0, other_q=[0, 0, 0, 0, 0],
                                                    other_target=[5, 0, 0, 0, 0], steps=10))
                hit = safety.path_check(q0, q1, "right", 0.0, other_q=[0, 0, 0, 0, 0],
                                        other_target=[10, 0, 0, 0, 0], steps=10)
                self.assertEqual(hit, (2, [("arm", "other_arm")]))


class TestRefresh(ts.SimCase):
    async def test_concurrent_refresh_does_not_leak_subscriptions(self):
        robot = Robot(self.c, REG, SimFace("F1"), SimCameras(self.core), sim=True, name="t")
        await robot.refresh()
        n = len(self.core.subs)
        await asyncio.gather(*(robot.refresh() for _ in range(6)))   # 插拔事件连着来
        self.assertEqual(len(self.core.subs), n)
        self.assertEqual(n, sum(1 for m in robot.manifests.values() if m.props))

    async def test_subscription_cap(self):
        for _ in range(MAX_SUBS - len(self.core.subs)):
            await self.c.subscribe(0, ["yaw"], rate_hz=1.0)
        with self.assertRaises(CoreError) as cm:
            await self.c.subscribe(0, ["yaw"], rate_hz=1.0)
        self.assertEqual(cm.exception.code, F.E_RESOURCE)


class TestOverload(unittest.TestCase):
    def test_threshold_and_window(self):
        o = safety.Overload()
        pct, win = safety.AGENT["overload_pct"], safety.AGENT["overload_s"]
        self.assertIsNone(o.update("right", [pct - 1, 20], [40, 40], now=0.0))          # 低于 150% 门槛不算过载
        self.assertIsNone(o.update("right", [pct + 10, 20], [40, 40], now=1.0))
        self.assertIsNone(o.update("right", [-(pct + 10), 20], [40, 40], now=1.0 + win - 0.1))   # 反方向也算，但还没到时间
        why = o.update("right", [pct + 10, 20], [40, 40], now=1.0 + win)
        self.assertIn("150%", why)
        self.assertIsNone(o.update("right", [pct + 10], [40], now=10.0))                 # 报过一次就重新计时
        self.assertIsNone(o.update("right", [50], [40], now=12.0))                      # 掉下来也重新计时
        self.assertIsNone(o.update("right", [pct + 10], [40], now=13.0))
        self.assertIsNone(o.update("right", [pct + 10], [40], now=13.0 + win - 0.5))
        self.assertIsNone(o.update("left", [pct + 10], [40], now=13.0))                 # 左右臂各算各的
        self.assertIn("°C", o.update("left", [10], [safety.AGENT["temp_retract"]], now=14.0))

    def test_temp_hysteresis_single_latch(self):
        """B-11 回归：temp >= 65 °C 单次锁存，66/65/60/58.1 °C 不重复触发，降至 <= 58 °C 才解除；过载仍正常。"""
        o = safety.Overload()
        hi, lo = safety.AGENT["temp_retract"], safety.AGENT["temp_retract_clear"]
        self.assertEqual((hi, lo), (65.0, 58.0))
        self.assertIn("65 °C", o.update("right", [10], [65.0], now=0.0))
        for i, t in enumerate((66.0, 65.0, 62.0, 60.0, 58.1), start=1):
            self.assertIsNone(o.update("right", [10], [t], now=i * 0.5), t)
        self.assertIn("right", o.temp_latched)
        self.assertIn("65 °C", o.update("left", [10], [65.0], now=3.0))              # 左臂独立
        self.assertIsNone(o.update("right", [10], [58.0], now=3.5))                  # 降至 <= 58 °C 解除锁存
        self.assertNotIn("right", o.temp_latched)
        self.assertIn("66 °C", o.update("right", [10], [66.0], now=4.0))             # 再次超温可重新触发
        # 锁存期间持续过载仍能按 5 s 窗口触发；now=0.0 不被当作 falsy
        self.assertIsNone(o.update("right", [160.0], [62.0], now=10.0))
        self.assertIn("150%", o.update("right", [160.0], [62.0], now=15.0))
        o2 = safety.Overload()
        self.assertIsNone(o2.update("right", [160.0], [40.0], now=0.0))
        self.assertIn("150%", o2.update("right", [160.0], [40.0], now=5.0))


class TestAudit(unittest.TestCase):
    def test_rotation_and_tail(self):
        d = tempfile.mkdtemp(prefix="rwc-audit-")
        a = safety.Audit(os.path.join(d, "audit.jsonl"))
        a.MAX_BYTES = 4000
        for i in range(200):
            a.write(who="t", tool="look", i=i, ok=True)
        self.assertTrue(os.path.exists(a.path + ".1"))                                 # 满了换文件，只留一份旧的
        self.assertLessEqual(os.path.getsize(a.path), a.MAX_BYTES + 200)
        self.assertFalse(os.path.exists(a.path + ".2"))
        self.assertEqual(oct(os.stat(a.path).st_mode & 0o777), "0o600")
        last = a.tail(5)
        self.assertEqual([r["i"] for r in last], [195, 196, 197, 198, 199])
        self.assertEqual(a.tail(1000)[-1]["i"], 199)
        with open(a.path, "ab") as f:                                                  # 写到一半断电：尾巴上半行
            f.write(b'{"who": "t", "tool": "lo')
        self.assertEqual(a.tail(3)[-1]["i"], 199)
        big = safety.Audit(os.path.join(d, "big.jsonl"))
        for i in range(3000):                                                          # 超过一次读的 64 KB：往前多读几块
            big.write(who="t", tool="x" * 40, i=i)
        self.assertEqual([r["i"] for r in big.tail(2000)][:2], [1000, 1001])
        self.assertEqual(json.loads(json.dumps(big.tail(1)))[0]["i"], 2999)


class TestMediaSay(unittest.TestCase):
    def test_dash_prefix_and_control_chars(self):
        """A-02 回归：espeak-ng 参数前必须有 "--"，且过滤 ASCII 控制字符、保留正常中文与标点。"""
        with mock.patch.object(media.shutil, "which", return_value="/usr/bin/espeak-ng"), \
                mock.patch.object(media.subprocess, "Popen") as popen:
            for payload in ("-w/var/lib/rwc/pwn.wav", "-f/var/lib/rwc/tokens.json", "--stdin"):
                popen.reset_mock()
                self.assertTrue(media.say(payload, sim=False))
                argv = popen.call_args.args[0]
                self.assertEqual(argv[-2:], ["--", payload])
                self.assertEqual(popen.call_args.kwargs.get("stdin"), media.subprocess.DEVNULL)

            popen.reset_mock()
            self.assertTrue(media.say("你好，\n世界\t！\x00\x07\x1b\x7f", sim=False))
            argv = popen.call_args.args[0]
            self.assertEqual(argv[2], "cmn")
            self.assertEqual(argv[-2:], ["--", "你好， 世界 ！"])

            popen.reset_mock()
            self.assertFalse(media.say(" \x00\x07\x1b\r\n\t\x7f ", sim=False))
            popen.assert_not_called()


class TestFingertipCache(unittest.IsolatedAsyncioTestCase):
    async def test_set_fingertip_kit_syncs_cache_immediately(self):
        """B-12 回归：set_fingertip_kit 成功后无需等待 10 Hz 遥测即更新本地缓存；失败则不改写。"""
        stub = types.SimpleNamespace(state={4: {"fingertip_kit": "hard"}})
        robot = Robot(stub, REG, SimFace("F1"), SimCameras(None), sim=True, name="t")
        robot.manifests = {1: REG.by_key["arm-h1a"], 4: REG.by_key["hand-p1"]}
        seen = []

        async def fake_run(port, action, args, timeout=None, caller="agent"):
            seen.append((port, action, dict(args), caller))
            if action == "close_to_force":
                return {"result": {"holding": True, "force": args["force"]}}
            return {"result": {}}

        robot._run = fake_run
        await robot.set_fingertip_kit("right", "finray")
        self.assertEqual(robot.state(4)["fingertip_kit"], "finray")
        self.assertEqual(robot.tool_offset("right"), 120.0)
        r = await robot.call("hand_grasp", {"hand": "right", "force_n": 15.0})
        self.assertEqual(seen[-1][2]["force"], 8.0)
        self.assertIn("8 N", r.get("note", ""))

        async def fail_run(*_a, **_kw):
            raise CoreError(F.E_BUS, "fail")

        robot._run = fail_run
        with self.assertRaises(CoreError):
            await robot.set_fingertip_kit("right", "hard")
        self.assertEqual(robot.state(4)["fingertip_kit"], "finray")


class TestFaceLockConfirm(ts.SimCase):
    async def test_face_locked_during_physical_confirm_and_resume(self):
        """B-13 回归：等待物理确认（physical_confirm / resume）期间，agent 与 operator 调 face 均返回 E_BUSY。"""
        face = SimFace("F1")
        robot = Robot(self.c, REG, face, SimCameras(self.core), sim=True, name="t")
        await robot.start()
        self.core.CONFIRM_S = 2.0
        task = asyncio.ensure_future(robot.physical_confirm("「x」要当操作员？"))
        await asyncio.sleep(0.05)
        for role in ("agent", "operator"):
            with self.assertRaises(ToolError) as cm:
                await robot.call("face", {"text": "伪造提示"}, who={"name": role, "role": role})
            self.assertEqual(cm.exception.code, "E_BUSY")
        self.assertEqual(face.state["text"], "「x」要当操作员？")
        self.core.press_confirm()
        await asyncio.wait_for(task, 2.0)
        self.assertTrue((await robot.call("face", {"text": "正常"}))["ok"])

        # resume 确认期间同样锁定 face
        self.core.set_estop(True)
        await self.wait_event("estop_pressed")
        self.core.set_estop(False)
        await self.wait_event("estop_released")
        self.events.clear()
        rtask = asyncio.ensure_future(robot.resume())
        await self.wait_event("confirm_requested")
        with self.assertRaises(ToolError) as cm:
            await robot.call("face", {"text": "spoof"}, who={"name": "op", "role": "operator"})
        self.assertEqual(cm.exception.code, "E_BUSY")
        self.core.press_confirm()
        await asyncio.wait_for(rtask, 2.0)
        self.assertTrue((await robot.call("face", {"expression": "happy"}))["ok"])


class _PtyScreen:
    def __init__(self, saved="F0", mode="ok"):
        self.saved = saved
        self.mode = mode
        self.got = []
        self.master, self.slave = os.openpty()
        self.path = os.ttyname(self.slave)
        self._closed = False
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        buf = b""
        while not self._stop.is_set():
            try:
                r, _, _ = select.select([self.master], [], [], 0.05)
                if not r:
                    continue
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
                    os.write(self.master, f'{{"hello":"rwc-face","face":"{self.saved}","fw":"0.2.0"}}\n'.encode())
                elif self.mode == "silent":
                    continue
                elif self.mode == "nvs_err" and m["cmd"] == "set_face":
                    os.write(self.master, b'{"err":"nvs write failed"}\n')
                else:
                    if m["cmd"] == "set_face":
                        self.saved = m["face"]
                    os.write(self.master, b'{"ok":true}\n')

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._stop.set()
        self._t.join(1.0)
        for fd in (self.master, self.slave):
            try:
                os.close(fd)
            except OSError:
                pass


class TestFaceLinkIO(unittest.TestCase):
    def test_readback_drains_stale_error_and_timeout(self):
        """B-14 回归：FaceLink 丢弃残留字节、识别 err 应答并回滚 face_type，且超时返回 False。"""
        scr = _PtyScreen(saved="F0")
        link = FaceLink(scr.path, None, timeout=0.15, reconnect_cooldown=0.05)
        try:
            os.write(scr.master, b'{"ok":true}\n{"err":"stale"}\n')
            time.sleep(0.03)
            self.assertTrue(link.text("hello"))
            scr.mode = "nvs_err"
            self.assertFalse(link.set_face("F2"))
            self.assertEqual(link.last_error, "nvs write failed")
            self.assertEqual(link.face_type, "F0")
            self.assertIsNotNone(link.fd)
            scr.mode = "silent"
            t0 = time.monotonic()
            self.assertFalse(link.text("slow"))
            self.assertLess(time.monotonic() - t0, 1.0)
            self.assertIn("超时", link.last_error)
        finally:
            link.close()
            scr.close()

    def test_reconnect_after_disconnect_and_no_fd_leak(self):
        """B-14 回归：断线后关闭旧 fd 并自动重连、恢复表情；初始化失败不泄漏 fd。"""
        import tty

        with tempfile.TemporaryDirectory(prefix="rwc-face-") as d:
            dev = os.path.join(d, "rwc-face")
            s1 = _PtyScreen(saved="F0")
            s2 = _PtyScreen(saved="F0")
            os.symlink(s1.path, dev)
            link = FaceLink(dev, None, timeout=0.2, reconnect_cooldown=0.02)
            try:
                self.assertTrue(link.expression("happy"))
                s1.close()
                tmp = dev + ".new"
                os.symlink(s2.path, tmp)
                os.replace(tmp, dev)
                self.assertTrue(link.text("back"))
                cmds = [m["cmd"] for m in s2.got]
                self.assertEqual(cmds, ["hello", "expr", "text"])
                self.assertEqual(s2.got[1]["name"], "happy")
                # 切面在重连时也不被屏上旧 F0 覆盖
                s2.close()
                s3 = _PtyScreen(saved="F0")
                try:
                    os.symlink(s3.path, tmp)
                    os.replace(tmp, dev)
                    self.assertTrue(link.set_face("F2"))
                    self.assertEqual(link.face_type, "F2")
                finally:
                    s3.close()
            finally:
                link.close()
                s1.close()
                s2.close()

        closed = []
        real_open, real_close = os.open, os.close
        with mock.patch.object(tty, "setraw", side_effect=OSError("bad tty")), \
                mock.patch.object(os, "close", side_effect=lambda fd: (closed.append(fd), real_close(fd))):
            s4 = _PtyScreen(saved="F0")
            try:
                opened = []

                def track_open(p, fl):
                    fd = real_open(p, fl)
                    opened.append(fd)
                    return fd

                with mock.patch.object(os, "open", side_effect=track_open):
                    bad = FaceLink(s4.path, None, timeout=0.1)
                self.assertIsNone(bad.fd)
                self.assertEqual(len(opened), 1)
                self.assertIn(opened[0], closed)
            finally:
                s4.close()


class TestMcpSecurityAndConcurrency(unittest.TestCase):
    def test_https_pin_required_and_token_sources(self):
        """B-19 回归：HTTPS 缺指纹拒绝连接，--insecure-no-pin / http / --robot 保留，支持 --token-file 与 RWC_TOKEN。"""
        with self.assertRaises(SystemExit) as cm:
            mcp_server.main(["--url", "https://127.0.0.1:8443"])
        self.assertIn("--fingerprint", str(cm.exception))
        with self.assertRaises(SystemExit):
            mcp_server.main(["--url", "https://127.0.0.1:8443", "--fingerprint", "   "])
        with mock.patch("http.client.HTTPSConnection") as hc:
            with self.assertRaises(PinError):
                RobotAPI("https://127.0.0.1:8443").info()
            hc.assert_not_called()

        with tempfile.TemporaryDirectory(prefix="rwc-tok-") as d:
            tf = os.path.join(d, "tok")
            with open(tf, "w", encoding="utf-8") as f:
                f.write("  rwc_from_file  \n")
            empty = os.path.join(d, "empty")
            open(empty, "w", encoding="utf-8").close()

            with mock.patch.object(mcp_server.Bridge, "serve", return_value=None), \
                    mock.patch.object(mcp_server, "RobotAPI", wraps=RobotAPI) as ra:
                with mock.patch.dict(os.environ, {"RWC_TOKEN": "rwc_from_env"}, clear=False):
                    mcp_server.main(["--url", "https://127.0.0.1:8443", "--fingerprint", "AA", "--token-file", tf])
                    self.assertEqual(ra.call_args.args[1], "rwc_from_file")
                    mcp_server.main(["--url", "https://127.0.0.1:8443", "--fingerprint", "AA"])
                    self.assertEqual(ra.call_args.args[1], "rwc_from_env")
                    mcp_server.main(["--url", "https://127.0.0.1:8443", "--insecure-no-pin"])
                    self.assertTrue(ra.call_args.kwargs["insecure_no_pin"])
                    mcp_server.main(["--url", "http://127.0.0.1:8765"])
                    self.assertIsNone(ra.call_args.args[2])

            with self.assertRaises(SystemExit):
                mcp_server.main(["--url", "http://127.0.0.1:8765", "--token", "rwc_a", "--token-file", tf])
            with self.assertRaises(SystemExit):
                mcp_server.main(["--url", "http://127.0.0.1:8765", "--token-file", empty])
            with self.assertRaises(SystemExit):
                mcp_server.main(["--url", "http://127.0.0.1:8765", "--token-file", os.path.join(d, "nope")])

    def test_concurrent_stop_all_not_blocked_when_pool_full(self):
        """B-19 回归：慢速 tools/call 占满并发槽时，stop_all 仍立刻派发并返回，且 stdout 按行串行无交错。"""
        entered = threading.Event()
        release = threading.Event()
        out_r, out_w = os.pipe()
        in_r, in_w = os.pipe()

        class FakeAPI:
            def info(self):
                return {"boot": "b1"}

            def events(self, _since=0):
                release.wait(2.0)
                return iter(())

            def call(self, name, args):
                if name == "move_base":
                    entered.set()
                    release.wait(3.0)
                    return {"ok": True, "aborted": True}
                if name == "stop_all":
                    return {"ok": True, "stopped": ["base"]}
                return {"ok": True}

        bridge = mcp_server.Bridge(FakeAPI(), "test", max_workers=1)
        out_f = os.fdopen(out_w, "w", encoding="utf-8", buffering=1)
        in_f = os.fdopen(in_r, "r", encoding="utf-8")
        writer = os.fdopen(in_w, "w", encoding="utf-8", buffering=1)
        reader = os.fdopen(out_r, "r", encoding="utf-8")

        def run_serve():
            with mock.patch.object(sys, "stdin", in_f), mock.patch.object(sys, "stdout", out_f):
                bridge.serve()

        t = threading.Thread(target=run_serve, daemon=True)
        t.start()
        try:
            writer.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": "move_base", "arguments": {}}}) + "\n")
            self.assertTrue(entered.wait(1.0))
            writer.write(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                     "params": {"name": "look", "arguments": {}}}) + "\n")
            t0 = time.monotonic()
            writer.write(json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                     "params": {"name": "stop_all", "arguments": {}}}) + "\n")
            got = {}
            for _ in range(2):
                m = json.loads(reader.readline())
                got[m["id"]] = m["result"]
            self.assertLess(time.monotonic() - t0, 1.0)
            self.assertTrue(got[2]["isError"])
            self.assertEqual(json.loads(got[2]["content"][0]["text"])["code"], "E_BUSY")
            self.assertFalse(got[3]["isError"])
            self.assertEqual(json.loads(got[3]["content"][0]["text"])["stopped"], ["base"])
            release.set()
            m1 = json.loads(reader.readline())
            self.assertEqual(m1["id"], 1)
            self.assertFalse(m1["result"]["isError"])
        finally:
            release.set()
            writer.close()
            t.join(1.0)
            in_f.close()
            out_f.close()
            reader.close()


class TestRetractAndDualArmLock(unittest.IsolatedAsyncioTestCase):
    def _make_robot(self, qr=None, ql=None):
        qr = list(kin.POSES["ready"] if qr is None else qr)
        ql = list(kin.POSES["ready"] if ql is None else ql)
        st = {1: {f"q_{j}": v for j, v in zip(kin.JOINTS, qr)},
              2: {f"q_{j}": v for j, v in zip(kin.JOINTS, ql)}}

        async def stop_all(_caller="agent"):
            return {"stopped": [1, 2]}

        stub = types.SimpleNamespace(state=st, stop_all=stop_all)
        robot = Robot(stub, REG, SimFace("F1"), SimCameras(None), sim=True, name="t")
        robot.manifests = {1: REG.by_key["arm-h1a"], 2: REG.by_key["arm-h1a"]}
        return robot

    async def test_retract_blocked_stays_halted_and_warns_clear_retracts(self):
        """B-11 回归：_retract 先 stop + 发 auto_retract，再查路径；受阻保持停止并发 auto_retract_blocked，畅通则慢速收回 rest。"""
        robot = self._make_robot()
        calls = []

        async def fake_run(port, action, args, timeout=None, caller="agent"):
            calls.append((port, action, dict(args)))
            return {"result": {}}

        robot._run = fake_run
        robot.retracting.add("right")
        # 路径受阻（中段碰躯干）
        with mock.patch.object(safety.kin, "keep_out_violations",
                               side_effect=lambda q, _s, _t: [("fore", "torso")] if 15 < q[0] < 30 else []):
            await robot._retract("right", "温度 66 °C")
        self.assertEqual([(p, a) for p, a, _ in calls], [(1, "stop")])
        self.assertNotIn("right", robot.retracting)
        evs = list(robot.events)
        self.assertEqual([e["event"] for e in evs], ["auto_retract", "auto_retract_blocked"])
        self.assertEqual((evs[1]["severity"], evs[1]["data"]["code"], evs[1]["data"]["arm"]),
                         ("warning", "E_KEEP_OUT", "right"))

        # 另一臂在途目标与 rest 冲突时同样保持停止
        calls.clear()
        robot.events.clear()
        robot._arm_plans["left"] = (object(), list(kin.POSES["ready"]), list(kin.POSES["reach"]))
        with mock.patch.object(safety.kin, "arms_too_close",
                               side_effect=lambda qr, ql, _tr, _tl: abs(qr[0] - 10.0) < 1.0 and ql[0] > 50.0):
            await robot._retract("right", "负载超过额定的 150% 已 5 s")
        self.assertEqual([(p, a) for p, a, _ in calls], [(1, "stop")])
        self.assertEqual([e["event"] for e in robot.events], ["auto_retract", "auto_retract_blocked"])
        robot._arm_plans.clear()

        # 路径畅通：先 stop，再以 arm_speed_escape (20 deg/s) 慢速收回 rest
        calls.clear()
        robot.events.clear()
        await robot._retract("right", "温度 66 °C")
        self.assertEqual([(p, a) for p, a, _ in calls], [(1, "stop"), (1, "move_joints")])
        self.assertEqual(calls[1][2]["speed"], safety.AGENT["arm_speed_escape"])
        self.assertEqual([calls[1][2][j] for j in kin.JOINTS], list(kin.POSES["rest"]))
        self.assertEqual([e["event"] for e in robot.events], ["auto_retract"])
        self.assertEqual(robot._arm_plans, {})

    async def test_dual_arm_concurrent_reservation_and_cleanup(self):
        """B-11 回归：双臂并发规划串行登记目标；碰撞目标被拒，无碰撞可并发执行且不阻塞 stop_all，结束/异常/顶替正确清理。"""
        robot = self._make_robot()
        entered = {}
        release = {}
        fail_with = {}
        dispatched = []

        async def fake_run(port, action, args, timeout=None, caller="agent"):
            key = (port, round(args["s1"]))
            dispatched.append(key)
            entered.setdefault(key, asyncio.Event()).set()
            ev = release.setdefault(key, asyncio.Event())
            await ev.wait()
            if key in fail_with:
                raise fail_with[key]
            return {"result": {"q": [args[j] for j in kin.JOINTS]}}

        robot._run = fake_run
        # 仅当两臂同时接近 reach (s1 >= 55) 时判定过近
        fake_close = lambda qr, ql, _tr, _tl: qr[0] >= 55.0 and ql[0] >= 55.0  # noqa: E731
        with mock.patch.object(safety.kin, "arms_too_close", fake_close):
            tr = asyncio.create_task(robot.call("arm_pose", {"arm": "right", "pose": "reach"}))
            await asyncio.wait_for(entered.setdefault((1, 62), asyncio.Event()).wait(), 1.0)
            self.assertFalse(robot._arm_lock.locked())                               # 锁不跨 await _run 持有
            self.assertIn("right", robot._arm_plans)

            # 左臂并发去 colliding target reach → 被 E_KEEP_OUT 拒掉且不下发
            with self.assertRaises(ToolError) as cm:
                await robot.call("arm_pose", {"arm": "left", "pose": "reach"})
            self.assertEqual(cm.exception.code, "E_KEEP_OUT")
            self.assertNotIn((2, 62), dispatched)
            self.assertNotIn("left", robot._arm_plans)

            # 左臂去无碰撞的 ready → 与右臂并发进入 _run
            tl1 = asyncio.create_task(robot.call("arm_pose", {"arm": "left", "pose": "ready"}))
            await asyncio.wait_for(entered.setdefault((2, 35), asyncio.Event()).wait(), 1.0)
            self.assertIn("left", robot._arm_plans)

            # stop_all 不被阻塞
            self.assertTrue((await asyncio.wait_for(robot.call("stop_all", {}), 1.0))["ok"])

            # 同臂被新指令顶替（left -> rest）：旧指令 E_ABORTED 退出不得误清新目标登记
            tl2 = asyncio.create_task(robot.call("arm_pose", {"arm": "left", "pose": "rest"}))
            await asyncio.wait_for(entered.setdefault((2, 10), asyncio.Event()).wait(), 1.0)
            fail_with[(2, 35)] = ToolError("E_ABORTED", "superseded")
            release[(2, 35)].set()
            with self.assertRaises(ToolError):
                await tl1
            self.assertEqual(robot._arm_plans["left"][2], list(kin.POSES["rest"]))

            # 新指令失败 + 右臂完成 → 所有登记清空
            fail_with[(2, 10)] = CoreError(F.E_BUS, "err")
            release[(2, 10)].set()
            release[(1, 62)].set()
            with self.assertRaises(ToolError):
                await tl2
            self.assertTrue((await tr)["ok"])
            self.assertEqual(robot._arm_plans, {})

            # 清空后左臂去 reach 成功
            release[(2, 62)] = asyncio.Event()
            release[(2, 62)].set()
            self.assertTrue((await robot.call("arm_pose", {"arm": "left", "pose": "reach"}))["ok"])
            self.assertEqual(robot._arm_plans, {})


class TestRetractSimCore(ts.SimCase):
    async def test_retract_halts_active_move_and_returns_to_rest(self):
        """B-11 回归（SimCore）：运动中触发 _retract 先中止原动作，再平滑回到 rest。"""
        robot = Robot(self.c, REG, SimFace("F1"), SimCameras(self.core), sim=True, name="t")
        await robot.start()
        try:
            await robot.call("arm_pose", {"arm": "right", "pose": "ready"})
            moving = asyncio.create_task(robot.call("arm_pose", {"arm": "right", "pose": "hold"}))
            await asyncio.sleep(0.15)
            await robot._retract("right", "温度 65 °C")
            with self.assertRaises(ToolError) as cm:
                await asyncio.wait_for(moving, 2.0)
            self.assertEqual(cm.exception.code, "E_ABORTED")
            q = await self.c.read(1, [f"q_{j}" for j in kin.JOINTS])
            for j, want in zip(kin.JOINTS, kin.POSES["rest"]):
                self.assertAlmostEqual(q[f"q_{j}"], want, delta=0.5)
        finally:
            for t in robot._bg:
                t.cancel()


if __name__ == "__main__":
    unittest.main()
