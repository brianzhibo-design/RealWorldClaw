"""安全检查、端口刷新与主机侧回归用例：禁区离开、订阅不漏、过载计时、审计轮换、say、指尖缓存、FaceLink、MCP 桥与安全加固。"""
import asyncio
import io
import json
import math
import os
import select
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from collections import deque
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import test_sim as ts  # noqa: E402
from rwc_h1a import bringup, cli, doctor, kin, mcp_server, media, robot as robot_mod, robotd, safety  # noqa: E402
from rwc_h1a.auth import Auth, AuthError  # noqa: E402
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


class TestArmSpeed(unittest.TestCase):
    """默认臂速：关节不超过各自的默认值；几个关节一起动时，工具尖端也不超过 arm_tip_speed。"""

    def tip_peak(self, q0, q1, speed, n=100):
        d = max(abs(a - b) for a, b in zip(q0, q1))
        s = [10 * x ** 3 - 15 * x ** 4 + 6 * x ** 5 for x in (i / n for i in range(n + 1))]      # 核心板走的曲线
        p = [kin.arm_chain([a + (b - a) * x for a, b in zip(q0, q1)], "right", GRIPPER)["tcp"] for x in s]
        return max(math.dist(a, b) for a, b in zip(p, p[1:])) * n * speed / (1.875 * d)

    def test_every_pose_change_is_slow_enough(self):
        A = safety.AGENT
        for a, qa in kin.POSES.items():
            for b, qb in kin.POSES.items():
                if a == b:
                    continue
                with self.subTest(a=a, b=b):
                    sp = safety.arm_speed(qa, qb, "right", GRIPPER)
                    d = [abs(x - y) for x, y in zip(qa, qb)]
                    self.assertLessEqual(max(d[:4]) / max(d) * sp, A["arm_speed_default"] + 1e-6)
                    self.assertLessEqual(d[4] / max(d) * sp, A["arm_roll_speed"] + 1e-6)
                    self.assertLess(self.tip_peak(qa, qb, sp), A["arm_tip_speed"] * 1.01)

    def test_tip_limit_matters_and_no_move_is_fine(self):
        rest, ready = kin.POSES["rest"], kin.POSES["ready"]
        self.assertLess(safety.arm_speed(rest, ready, "right", GRIPPER), safety.AGENT["arm_speed_default"])
        self.assertEqual(safety.arm_speed(rest, rest, "right", GRIPPER), safety.AGENT["arm_speed_default"])
        roll = list(rest[:4]) + [rest[4] + 60]                                  # 只转手腕：用手腕自己的速度
        self.assertAlmostEqual(safety.arm_speed(rest, roll, "right", GRIPPER), safety.AGENT["arm_roll_speed"])


class TestManifestSource(unittest.TestCase):
    def test_files_match_the_generator(self):
        """清单只能改 build_manifests.py：直接改生成出来的 .json，下次生成就丢了。"""
        import runpy
        d = default_dir()
        gen = runpy.run_path(os.path.join(d, "build_manifests.py"))
        for fn, name in (("head", "head-h1a"), ("arm", "arm-h1a"), ("base", "base-h1a"), ("hand_p1", "hand-p1"),
                         ("hand_v1", "hand-v1"), ("tool_t1", "tool-t1"), ("tool_g1", "tool-g1")):
            with open(os.path.join(d, name + ".json"), encoding="utf-8") as f:
                self.assertEqual(json.loads(json.dumps(gen[fn]())), json.load(f), name)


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


    def test_stop_all_not_blocked_by_hanging_tool_list(self):
        """取工具表要问机器人，网络卡住时可能很久：期间 stop_all 不排队。"""
        release = threading.Event()
        out_r, out_w = os.pipe()
        in_r, in_w = os.pipe()

        class FakeAPI:
            def info(self):
                return {"boot": "b1"}

            def events(self, _since=0):
                release.wait(3.0)
                return iter(())

            def tools(self):
                release.wait(3.0)
                return {"tools": [{"name": "stop_all", "description": "", "inputSchema": {}}], "version": 1}

            def call(self, name, args):
                return {"ok": True, "stopped": ["base"]}

        bridge = mcp_server.Bridge(FakeAPI(), "test")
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
            t0 = time.monotonic()
            writer.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n")
            writer.write(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                     "params": {"name": "stop_all", "arguments": {}}}) + "\n")
            first = json.loads(reader.readline())
            self.assertLess(time.monotonic() - t0, 1.0)
            self.assertEqual(first["id"], 2)
            self.assertFalse(first["result"]["isError"])
            release.set()
            m = json.loads(reader.readline())
            self.assertEqual((m["id"], m["result"]["tools"][0]["name"]), (1, "stop_all"))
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

    async def _started(self):
        robot = Robot(self.c, REG, SimFace("F1"), SimCameras(self.core), sim=True, name="t")
        await robot.start()
        self.addCleanup(lambda: [t.cancel() for t in robot._bg])
        return robot

    async def _denied(self, robot, code, tool, **args):
        with self.assertRaises(ToolError) as cm:
            await robot.call(tool, args)
        self.assertEqual(cm.exception.code, code, cm.exception)
        return cm.exception

    async def test_hot_arm_takes_no_agent_moves_until_cool(self):
        """手臂 65 °C 报警后、降到 58 °C 前：agent 的手臂动作一律不接（否则收臂和新指令来回打架），收臂和松手照做。"""
        robot = await self._started()
        await robot.call("arm_pose", {"arm": "right", "pose": "ready"})
        for s in self.core.module_at(1).servos:
            s.temp = 66.0
        for _ in range(100):
            if "right" in robot.overload.temp_latched:
                break
            await asyncio.sleep(0.02)
        self.assertIn("right", robot.overload.temp_latched)
        for tool, args in (("arm_pose", {"pose": "ready"}), ("arm_reach", {"x": 176, "y": 331, "z": 605})):
            e = await self._denied(robot, "E_LIMIT", tool, arm="right", **args)
            self.assertIn("右臂过热", e.message)
            self.assertIn("凉下来", e.hint)
        self.assertTrue(any("右臂过热" in w for w in (await robot.call("robot_status", {}))["warnings"]))
        self.assertTrue((await robot.call("arm_pose", {"arm": "left", "pose": "ready"}))["ok"])   # 另一只手臂不受影响
        self.assertTrue((await robot.call("hand_open", {"hand": "right"}))["ok"])
        for _ in range(400):                                       # 自动收臂走完
            if "right" not in robot.retracting:
                break
            await asyncio.sleep(0.02)
        q = robot.arm_q("right")
        for got, want in zip(q, kin.POSES["rest"]):
            self.assertAlmostEqual(got, want, delta=0.5)

    async def test_core_overheat_lock_lets_the_retract_through(self):
        """更热（过了核心板的 70 °C）：核心板拒掉 agent 的动作，自动收臂仍然能把手臂收回来。"""
        robot = await self._started()
        await robot.call("arm_pose", {"arm": "right", "pose": "ready"})
        for s in self.core.module_at(1).servos:
            s.temp = 72.0
        for _ in range(400):
            if any(e["event"] == "auto_retract" for e in robot.events) and "right" not in robot.retracting:
                break
            await asyncio.sleep(0.02)
        self.assertNotIn("auto_retract_failed", [e["event"] for e in robot.events])
        for got, want in zip(robot.arm_q("right"), kin.POSES["rest"]):
            self.assertAlmostEqual(got, want, delta=0.5)

    async def test_lost_servo_reaches_the_agent(self):
        """舵机失联：工具报错说得出是哪个，状态里有警告；恢复后警告消失、又能动。"""
        robot = await self._started()
        self.core.servo_dead(1, 2)
        e = await self._denied(robot, "E_BUS", "arm_pose", arm="right", pose="ready")
        self.assertIn("s3", e.message)
        self.assertIn("warnings", e.hint)                       # 恢复的事件是 info 级，agent 看不到：让它看 warnings
        st = await robot.call("robot_status", {})
        self.assertTrue(any("s3" in w and "没有应答" in w for w in st["warnings"]), st["warnings"])
        self.assertTrue(any(a["event"] == "servo_lost" for a in st["recent_alerts"]))
        self.core.servo_dead(1, 2, False)
        for _ in range(100):
            if any(ev["event"] == "servo_back" for ev in robot.events):
                break
            await asyncio.sleep(0.02)
        self.assertEqual((await robot.call("robot_status", {}))["warnings"], [])
        self.assertTrue((await robot.call("arm_pose", {"arm": "right", "pose": "ready"}))["ok"])

    async def test_lost_wheel_takes_the_base_tool_away(self):
        """行驶中轮舵机失联，核心板切了底盘的电：move_base 随之下架，说明里看得到原因。"""
        robot = await self._started()
        self.assertIn("move_base", {t["name"] for t in robot.tool_specs("agent")})
        moving = asyncio.create_task(robot.call("move_base", {"forward_mm": 400, "left_mm": 0, "turn_deg": 0}))
        await asyncio.sleep(0.4)
        self.core.servo_dead(3, 1)
        with self.assertRaises(ToolError) as cm:
            await asyncio.wait_for(moving, 3.0)
        self.assertEqual(cm.exception.code, "E_BUS")
        for _ in range(100):
            if 3 not in robot.manifests:
                break
            await asyncio.sleep(0.02)
        self.assertNotIn("move_base", {t["name"] for t in robot.tool_specs("agent")})
        st = await robot.call("robot_status", {})
        self.assertTrue(any("已断电" in w for w in st["warnings"]), st["warnings"])

    async def test_tool_g1_status_tcp_and_tools(self):
        """G1 通用腕座：Robot 上报 type=mount、TCP=50.0 mm、tools=[]，不暴露 hand_*/tap_at 且拒绝时提示非触控笔。"""
        reg = Registry.load_dir(default_dir())
        robot = Robot(self.c, reg, SimFace("F1"), SimCameras(self.core), sim=True, name="t")
        await robot.start()
        try:
            self.core.attach(4, "tool-g1")
            await robot.refresh()
            self.assertAlmostEqual(robot.tool_offset("right"), 50.0)
            st = await robot.call("robot_status", {})
            self.assertEqual(st["hands"]["right"], {"type": "mount", "model": "RWC-TOOL-G1"})
            mods = {m["port"]: m for m in (await robot.call("list_modules", {}))["modules"]}
            self.assertEqual(mods[4]["tools"], [])
            self.assertEqual(robot.extra_tools, {})
            # 左侧仍是夹爪时，对右侧 G1 调 hand_open / hand_grasp / hand_release 均报 E_UNSUPPORTED
            for tool, args in (("hand_open", {"hand": "right"}), ("hand_grasp", {"hand": "right"}),
                               ("hand_release", {"hand": "right"})):
                with self.assertRaises(ToolError) as cm:
                    await robot.call(tool, args)
                self.assertEqual(cm.exception.code, "E_UNSUPPORTED")
                self.assertNotIn("触控笔", cm.exception.hint)
            # arm_reach dry_run 按 50.0 mm TCP 解算（hold 姿态 TCP = (176, 331, 605)）
            dr = await robot.call("arm_reach", {"arm": "right", "x": 176, "y": 331, "z": 605,
                                                "approach": "forward", "dry_run": True})
            self.assertTrue(dr["reachable"], dr)
            # 双腕均为 G1 时，工具表不含 hand_* 与 tap_at
            self.core.attach(5, "tool-g1")
            await robot.refresh()
            names = {t["name"] for t in robot.tool_specs("agent")}
            self.assertTrue(names.isdisjoint({"hand_open", "hand_grasp", "hand_release", "tap_at"}))
        finally:
            for t in robot._bg:
                t.cancel()


class TestHostHardening(unittest.IsolatedAsyncioTestCase):
    def test_auth_name_rejects_control_chars_and_fsyncs(self):
        """配对 name 拒绝 ASCII 控制字符与换行（不关闭窗口）；tokens.json 落盘前调用 os.fsync。"""
        with tempfile.TemporaryDirectory(prefix="rwc-auth-") as d:
            auth = Auth(os.path.join(d, "tokens.json"))
            code = auth.start_pairing(60)
            for bad in ("a\nb", "a\rb", "a\x00b", "a\x1fb", "a\x7fb", "\tbad", "", "x" * 41):
                with self.assertRaises(AuthError) as cm:
                    auth.claim(code, bad, "agent")
                self.assertEqual(cm.exception.code, "E_PAYLOAD", repr(bad))
                self.assertTrue(auth.pairing_open(), repr(bad))
            self.assertTrue(auth.claim(code, "laptop-01", "agent"))
            with mock.patch.object(os, "fsync", wraps=os.fsync) as fs:
                _tok, rec = auth.issue("laptop-01", "agent")
                self.assertGreaterEqual(fs.call_count, 1)
                before = fs.call_count
                self.assertTrue(auth.revoke(rec["id"]))
                self.assertGreater(fs.call_count, before)

    async def test_rate_limit_keyed_by_token_id(self):
        """限速按 token id 独立计数，同名不同 id 的令牌各自拥有独立额度。"""
        robot = Robot(types.SimpleNamespace(state={}), REG, SimFace("F1"), SimCameras(None), sim=True, name="t")
        who_a = {"id": "aaa11111", "name": "shared-name", "role": "agent"}
        who_b = {"id": "bbb22222", "name": "shared-name", "role": "agent"}
        for _ in range(safety.RATE["calls"]):
            self.assertTrue((await robot.call("list_modules", {}, who=who_a))["ok"])
        with self.assertRaises(ToolError) as cm:
            await robot.call("list_modules", {}, who=who_a)
        self.assertEqual(cm.exception.code, "E_RATE")
        self.assertTrue((await robot.call("list_modules", {}, who=who_b))["ok"])

        who_noid = {"name": "aaa11111", "role": "agent"}
        self.assertTrue((await robot.call("list_modules", {}, who=who_noid))["ok"])

    def test_ensure_cert_validates_cn(self):
        """ensure_cert 校验 CN 字符集，拒绝 '/'、'='、'\\'、控制字符、空白与超长字符串。"""
        with tempfile.TemporaryDirectory(prefix="rwc-tls-") as d, \
                mock.patch.object(robotd.subprocess, "run") as run:
            for bad in ("bad/O=evil", "a\\b", "a=b", "a\nb", "a\x00b", "", "   ", "a" * 65):
                with self.assertRaises(ValueError, msg=repr(bad)):
                    robotd.ensure_cert(d, bad)
            run.assert_not_called()

    def test_face_history_bounded_and_redacted_wire_intact(self):
        """SimFace/FaceLink.history 有界（maxlen=200）且脱敏 code/qr；state、入参与串口明文不受影响。"""
        f = SimFace("F1")
        self.assertIsInstance(f.history, deque)
        self.assertEqual(f.history.maxlen, 200)
        msg_code = {"cmd": "code", "code": "654321", "s": 120}
        msg_qr = {"cmd": "qr", "data": "rwc://pair?host=x.local&code=654321", "s": 120}
        f.send(msg_code)
        f.send(msg_qr)
        self.assertEqual(msg_code["code"], "654321")
        self.assertEqual(msg_qr["data"], "rwc://pair?host=x.local&code=654321")
        self.assertEqual(f.state["code"], "654321")
        self.assertEqual(f.state["qr"], "rwc://pair?host=x.local&code=654321")
        self.assertEqual(f.history[0]["code"], "<redacted>")
        self.assertEqual(f.history[1]["data"], "<redacted>")
        f.show_pairing("112233", "AA:BB", 60, qr="rwc://pair?host=x.local&code=112233")
        dumped = json.dumps(list(f.history), ensure_ascii=False)
        self.assertNotIn("112233", dumped)
        self.assertNotIn("654321", dumped)
        for i in range(250):
            f.send({"cmd": "expr", "name": "happy", "i": i})
        self.assertEqual(len(f.history), 200)

        scr = _PtyScreen(saved="F1")
        try:
            fl = FaceLink(scr.path, "F1", timeout=0.5, reconnect_cooldown=0.0)
            self.assertTrue(fl.send({"cmd": "code", "code": "778899", "s": 120}))
            self.assertTrue(fl.send({"cmd": "qr", "data": "rwc://pair?host=r.local&code=778899", "s": 120}))
            wire = json.dumps(scr.got, ensure_ascii=False)
            self.assertIn("778899", wire)
            self.assertNotIn("778899", json.dumps(list(fl.history), ensure_ascii=False))
            fl.close()
        finally:
            scr.close()

    def test_media_say_reaps_popen_without_blocking(self):
        """media.say 通过后台守护线程调用 proc.wait() 回收子进程，且不阻塞返回。"""
        release = threading.Event()
        waited = threading.Event()
        thread_info = {}

        class FakeProc:
            def wait(self):
                t = threading.current_thread()
                thread_info["daemon"] = t.daemon
                thread_info["same"] = t is main_t
                release.wait(2.0)
                waited.set()
                return 0

        main_t = threading.current_thread()
        with mock.patch.object(media.shutil, "which", return_value="/usr/bin/espeak-ng"), \
                mock.patch.object(media.subprocess, "Popen", return_value=FakeProc()):
            t0 = time.monotonic()
            self.assertTrue(media.say("hello", sim=False))
            self.assertLess(time.monotonic() - t0, 0.5)
        release.set()
        self.assertTrue(waited.wait(2.0))
        self.assertTrue(thread_info.get("daemon"))
        self.assertFalse(thread_info.get("same"))

    def test_head_look_at_lateral_offset(self):
        """head_look_at 计入 HEAD_CAM[0]=+47 mm 横向偏置，并安全处理 r<=47 mm 退化点。"""
        for pt in ((0, 300, 785), (120, 400, 700), (-150, 350, 820)):
            yaw, _pitch = kin.head_look_at(pt)
            rad = math.radians(yaw)
            self.assertAlmostEqual(pt[0] * math.cos(rad) + pt[1] * math.sin(rad), kin.HEAD_CAM[0], places=6)
        self.assertAlmostEqual(kin.head_look_at((47, 400, 785))[0], 0.0, places=6)
        y2, p2 = kin.head_look_at((0, 400, 720))
        self.assertEqual((round(y2, 1), round(p2, 1)), (6.7, -9.2))
        self.assertEqual(kin.head_look_at((0, 20, 785)), (90.0, 0.0))
        self.assertEqual(kin.head_look_at((0, 0, 785)), (0.0, 0.0))

    def test_parse_pair_uri_and_cli_merge(self):
        """parse_pair_uri 解析并校验 rwc://pair?...（含百分号解码后的控制字符），cmd_pair 合并参数且显式选项优先。"""
        full = "rwc://pair?host=rwc-h1a-1a2b.local&port=9443&code=482913&fp=aabb:ccdd:1122:3344"
        self.assertEqual(cli.parse_pair_uri(full), {
            "host": "rwc-h1a-1a2b.local", "port": 9443, "code": "482913", "fingerprint": "AABBCCDD11223344",
        })
        self.assertEqual(cli.parse_pair_uri("rwc://pair?host=192.168.1.5"), {
            "host": "192.168.1.5", "port": 8443, "code": None, "fingerprint": None,
        })
        for bad in (
            "http://pair?host=a", "rwc://other?host=a", "rwc://pair/extra?host=a",
            "rwc://pair?port=8443", "rwc://pair?host=a&host=b", "rwc://pair?host=a/b",
            "rwc://pair?host=a@b", "rwc://pair?host=a\nb", "rwc://pair?host=evil%0d%0ax",
            "rwc://pair?host=evil%0a", "rwc://pair?host=evil%00x", "rwc://pair?host=a&port=0",
            "rwc://pair?host=a&port=70000", "rwc://pair?host=a&port=abc",
            "rwc://pair?host=a&code=12", "rwc://pair?host=a&code=abcdef",
            "rwc://pair?host=a&fp=deadbeef", "rwc://pair?host=a&fp=zzzzzzzzzzzzzzzz",
            "rwc://pair?host=a&fp=" + "a" * 65,
        ):
            with self.assertRaises(ValueError, msg=repr(bad)):
                cli.parse_pair_uri(bad)

        def ns(**kw):
            base = {"host": None, "uri": None, "port": None, "name": None, "as_name": "me",
                    "role": "agent", "code": None, "fingerprint": None, "http": False}
            base.update(kw)
            return types.SimpleNamespace(**base)

        with self.assertRaises(SystemExit):
            cli.cmd_pair(ns())
        with self.assertRaises(SystemExit):
            cli.cmd_pair(ns(host="other.local", uri=full))

        seen = {}

        class StopEarly(Exception):
            pass

        def fake_api(url, **_kw):
            seen["url"] = url
            raise StopEarly()

        args = ns(uri=full, port=7443, code="999999")
        with mock.patch.object(cli, "RobotAPI", side_effect=fake_api):
            with self.assertRaises(StopEarly):
                cli.cmd_pair(args)
        self.assertEqual(seen["url"], "https://rwc-h1a-1a2b.local:7443")
        self.assertEqual(args.code, "999999")
        self.assertEqual(args.fingerprint, "AABBCCDD11223344")

    def test_estimate_speech_s_bounds(self):
        """estimate_speech_s 按文本长度估算播报时长并钳制在 [min_s, max_s]；空/控制字符返回 0。"""
        self.assertEqual(media.estimate_speech_s(""), 0.0)
        self.assertEqual(media.estimate_speech_s(" \r\n\t\x00 "), 0.0)
        short = media.estimate_speech_s("hi")
        self.assertEqual(short, 0.6)
        mid_en = media.estimate_speech_s("hello world this is a test sentence")
        mid_zh = media.estimate_speech_s("我看到前面桌子上有一个白色的杯子。")
        self.assertGreater(mid_en, short)
        self.assertGreater(mid_zh, short)
        self.assertEqual(media.estimate_speech_s("字" * 200), 30.0)
        self.assertEqual(media.estimate_speech_s("word " * 200), 30.0)

    async def test_say_expression_timing_and_cancellation(self):
        """_t_say 立即返回并按代际守护定时器保持 speaking，被新 say/face/set_face_type/stop_all/close 或早完成可靠取消。"""
        timers = []
        done_cbs = []

        class FakeTimer:
            def __init__(self, interval, fn, args=()):
                self.interval = interval
                self.fn = fn
                self.args = args
                self.daemon = False
                self.name = ""
                self.started = False
                self.cancelled = False
                timers.append(self)

            def start(self):
                self.started = True

            def cancel(self):
                self.cancelled = True

            def fire(self):
                if not self.cancelled:
                    self.fn(*self.args)

        def fake_tts(_text, sim=False, on_done=None):
            done_cbs.append(on_done)
            return not sim

        async def stop_all(_caller="agent"):
            return {"stopped": []}

        face = SimFace("F1")
        robot = Robot(types.SimpleNamespace(state={}, stop_all=stop_all), REG, face, SimCameras(None), sim=False, name="t")
        robot._say_duration = lambda txt: 0.0 if not txt.strip() else 2.5

        with mock.patch.object(robot_mod, "tts_say", side_effect=fake_tts), \
                mock.patch.object(robot_mod.threading, "Timer", FakeTimer):
            # 1) 正常保持 speaking，定时到期回 neutral
            res = await robot.call("say", {"text": "你好"})
            self.assertTrue(res["spoken"])
            self.assertEqual(face.state["expr"], "speaking")
            self.assertEqual(len(timers), 1)
            self.assertTrue(timers[0].daemon and timers[0].started and timers[0].interval == 2.5)
            timers[0].fire()
            self.assertEqual(face.state["expr"], "neutral")

            # 2) 新 say 覆盖旧定时器；即使旧回调竞态触发也不得覆盖新 speaking
            await robot.call("say", {"text": "第一句"})
            t1, cb1 = timers[-1], done_cbs[-1]
            await robot.call("say", {"text": "第二句"})
            t2 = timers[-1]
            self.assertTrue(t1.cancelled)
            t1.fn(*t1.args)
            cb1()
            self.assertEqual(face.state["expr"], "speaking")
            t2.fire()
            self.assertEqual(face.state["expr"], "neutral")

            # 3) 显式 face 切换取消定时器，不覆盖新表情
            await robot.call("say", {"text": "正在说"})
            t3 = timers[-1]
            await robot.call("face", {"expression": "happy"})
            self.assertTrue(t3.cancelled)
            t3.fn(*t3.args)
            self.assertEqual(face.state["expr"], "happy")

            # 4) set_face_type 取消定时器
            await robot.call("say", {"text": "换面"})
            t4 = timers[-1]
            robot.set_face_type("F2")
            self.assertTrue(t4.cancelled)

            # 5) stop_all 取消定时器并把 speaking 归位 neutral
            await robot.call("say", {"text": "急停"})
            t5 = timers[-1]
            await robot.call("stop_all", {})
            self.assertTrue(t5.cancelled)
            self.assertEqual(face.state["expr"], "neutral")

            # 6) espeak-ng 提前退出（on_done）立刻归位并取消定时器
            await robot.call("say", {"text": "早结束"})
            t6, cb6 = timers[-1], done_cbs[-1]
            cb6()
            self.assertTrue(t6.cancelled)
            self.assertEqual(face.state["expr"], "neutral")

            # 7) close() 取消挂起定时器；空文本不启动定时器
            before_blank = len(timers)
            await robot.call("say", {"text": "   "})
            self.assertEqual(len(timers), before_blank)
            self.assertEqual(face.state["expr"], "neutral")
            await robot.call("say", {"text": "关闭前"})
            t7 = timers[-1]
            robot.close()
            self.assertTrue(t7.cancelled)


class TestDoctor(unittest.TestCase):
    PKG_ROOT = os.path.normpath(os.path.join(HERE, ".."))
    REPO_ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))

    def _run_cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(argv)
        return rc, buf.getvalue()

    def _copy_manifests(self, dst_pkg):
        shutil.copytree(os.path.join(self.PKG_ROOT, "manifests"), os.path.join(dst_pkg, "manifests"))
        hpp_dst = os.path.join(dst_pkg, "firmware", "h-core", "src")
        os.makedirs(hpp_dst, exist_ok=True)
        shutil.copy2(os.path.join(self.PKG_ROOT, "firmware", "h-core", "src", "manifest_tables.hpp"), hpp_dst)

    def test_doctor_pass_text_and_json(self):
        """rwc doctor 在正常仓库检出中通过（文本与 JSON），并正确处理合法指纹与 Python 版本分级。"""
        has_pinout = os.path.isfile(os.path.join(
            self.REPO_ROOT, "hardware", "humanoid-a", "electronics", "core-board-h", "exports", "pinout.csv"))
        root = self.REPO_ROOT if has_pinout else self.PKG_ROOT
        rc_txt, out_txt = self._run_cli(["doctor", "--repo-root", root])
        self.assertEqual(rc_txt, 0, out_txt)
        self.assertIn("0 FAIL", out_txt)

        pin = "sha256:" + "aB" * 32
        rc_json, out_json = self._run_cli(["doctor", "--json", "--repo-root", root, "--tls-pin", pin])
        self.assertEqual(rc_json, 0, out_json)
        data = json.loads(out_json)
        self.assertTrue(data["ok"])
        self.assertEqual(data["summary"]["fail"], 0)
        by_name = {c["name"]: c for c in data["checks"]}
        self.assertEqual(set(by_name), {
            "python_version", "stdlib_only", "manifest_digests", "base_radius_parity",
            "sim_safety_smoke", "tls_pin_policy", "electronics_pinout_index",
        })
        for k in ("manifest_digests", "base_radius_parity", "sim_safety_smoke", "tls_pin_policy"):
            self.assertEqual(by_name[k]["status"], "PASS", by_name[k])
        self.assertEqual(by_name["electronics_pinout_index"]["status"], "PASS" if has_pinout else "SKIP")

        colon_pin = ":".join(["0f"] * 32)
        self.assertEqual(doctor.check_tls_pin_policy(tls_pin=colon_pin)["status"], "PASS")
        self.assertEqual(doctor.check_python_version((3, 12, 0))["status"], "PASS")
        self.assertEqual(doctor.check_python_version((3, 10, 12))["status"], "WARN")
        self.assertEqual(doctor.check_python_version((3, 8, 18))["status"], "FAIL")

        with tempfile.TemporaryDirectory(prefix="rwc-doc-pinout-") as tmp:
            pdir = os.path.join(tmp, "hardware", "humanoid-a", "electronics", "core-board-h", "exports")
            os.makedirs(pdir)
            with open(os.path.join(pdir, "pinout.csv"), "w", encoding="utf-8") as f:
                f.write("ref,value\nC1,100n\nC2,10u\n")
            res = doctor.check_electronics_pinout_index(tmp)
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(res["detail"]["rows"], 2)

    def test_doctor_manifest_tamper_fails(self):
        """篡改清单 JSON 或 manifest_tables.hpp 摘要时 rwc doctor 返回 FAIL 与退出码 1。"""
        with tempfile.TemporaryDirectory(prefix="rwc-doc-mf-") as tmp:
            self._copy_manifests(tmp)
            g1_path = os.path.join(tmp, "manifests", "tool-g1.json")
            with open(g1_path, encoding="utf-8") as f:
                orig = f.read()
            with open(g1_path, "w", encoding="utf-8") as f:
                f.write(orig.replace('"mass_g": 82', '"mass_g": 83', 1))
            rc, out = self._run_cli(["doctor", "--json", "--repo-root", tmp])
            self.assertEqual(rc, 1)
            by_name = {c["name"]: c for c in json.loads(out)["checks"]}
            self.assertEqual(by_name["manifest_digests"]["status"], "FAIL")
            self.assertIn("tool-g1", by_name["manifest_digests"]["message"])

            with open(g1_path, "w", encoding="utf-8") as f:
                f.write(orig)
            hpp_path = os.path.join(tmp, "firmware", "h-core", "src", "manifest_tables.hpp")
            with open(hpp_path, encoding="utf-8") as f:
                hpp = f.read()
            with open(hpp_path, "w", encoding="utf-8") as f:
                f.write(hpp.replace("0x41, 0x9E, 0x2D", "0x42, 0x9E, 0x2D", 1))
            rc2, out2 = self._run_cli(["doctor", "--json", "--repo-root", tmp])
            self.assertEqual(rc2, 1)
            by_name2 = {c["name"]: c for c in json.loads(out2)["checks"]}
            self.assertEqual(by_name2["manifest_digests"]["status"], "FAIL")
            self.assertIn("manifest_tables.hpp", by_name2["manifest_digests"]["message"])

    def test_doctor_base_radius_mismatch_fails(self):
        """kin.py / base-h1a.json / core.cpp 的 BASE_R 不一致时返回 FAIL 与退出码 1。"""
        with tempfile.TemporaryDirectory(prefix="rwc-doc-br-") as tmp:
            os.makedirs(os.path.join(tmp, "rwc_h1a"))
            os.makedirs(os.path.join(tmp, "manifests"))
            os.makedirs(os.path.join(tmp, "firmware", "h-core", "src"))
            with open(os.path.join(self.PKG_ROOT, "rwc_h1a", "kin.py"), encoding="utf-8") as f:
                kin_txt = f.read()
            with open(os.path.join(tmp, "rwc_h1a", "kin.py"), "w", encoding="utf-8") as f:
                f.write(kin_txt.replace("BASE_R = 194.0", "BASE_R = 175.0", 1))
            shutil.copy2(os.path.join(self.PKG_ROOT, "manifests", "base-h1a.json"), os.path.join(tmp, "manifests"))
            shutil.copy2(os.path.join(self.PKG_ROOT, "firmware", "h-core", "src", "core.cpp"),
                         os.path.join(tmp, "firmware", "h-core", "src"))
            rc, out = self._run_cli(["doctor", "--json", "--repo-root", tmp])
            self.assertEqual(rc, 1)
            by_name = {c["name"]: c for c in json.loads(out)["checks"]}
            self.assertEqual(by_name["base_radius_parity"]["status"], "FAIL")

    def test_doctor_tls_pin_malformed_fails(self):
        """格式错误的 --tls-pin 返回 FAIL 与退出码 1（即使同时传 --insecure-no-pin）。"""
        with tempfile.TemporaryDirectory(prefix="rwc-doc-pin-") as empty:
            for bad in ("not-hex", "a" * 63, "a" * 65, "sha256:zz" + "0" * 62, "aa::bb", "a" * 63 + "\n"):
                rc, out = self._run_cli(["doctor", "--json", "--repo-root", empty, "--tls-pin", bad, "--insecure-no-pin"])
                self.assertEqual(rc, 1, repr(bad))
                by_name = {c["name"]: c for c in json.loads(out)["checks"]}
                self.assertEqual(by_name["tls_pin_policy"]["status"], "FAIL", repr(bad))

    def test_doctor_insecure_no_pin_warns(self):
        """--insecure-no-pin 输出 WARN 且不导致非零退出。"""
        with tempfile.TemporaryDirectory(prefix="rwc-doc-insec-") as empty:
            rc, out = self._run_cli(["doctor", "--json", "--repo-root", empty, "--insecure-no-pin"])
            self.assertEqual(rc, 0, out)
            data = json.loads(out)
            self.assertTrue(data["ok"])
            self.assertEqual(data["summary"]["fail"], 0)
            by_name = {c["name"]: c for c in data["checks"]}
            self.assertEqual(by_name["tls_pin_policy"]["status"], "WARN")

    def test_doctor_skip_outside_repo(self):
        """在仓库目录外运行 rwc doctor 时，仓库相关项优雅 SKIP 且退出码为 0。"""
        with tempfile.TemporaryDirectory(prefix="rwc-doc-empty-") as empty:
            rc, out = self._run_cli(["doctor", "--json", "--repo-root", empty])
            self.assertEqual(rc, 0, out)
            data = json.loads(out)
            by_name = {c["name"]: c for c in data["checks"]}
            for k in ("manifest_digests", "base_radius_parity", "electronics_pinout_index", "tls_pin_policy"):
                self.assertEqual(by_name[k]["status"], "SKIP", by_name[k])
            rep = doctor.run_checks(cwd=empty)
            by_cwd = {c["name"]: c for c in rep["checks"]}
            for k in ("manifest_digests", "base_radius_parity", "electronics_pinout_index"):
                self.assertEqual(by_cwd[k]["status"], "SKIP", by_cwd[k])


class TestBaseTest(unittest.TestCase):
    """rwc base-test 底盘抬升安全点动自检单元测试（无真实连接）。"""

    @staticmethod
    def _run_cli(argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_base_test_requires_wheels_lifted(self):
        """未传 --wheels-lifted 时拒绝执行、返回 2 且不调用 api_for。"""
        with mock.patch.object(cli, "api_for", side_effect=AssertionError("不应连接机器人")):
            rc, out, err = self._run_cli(["base-test"])
            self.assertEqual(rc, 2)
            self.assertEqual(out, "")
            self.assertIn("--wheels-lifted", err)
            self.assertIn("20 mm", err)
            self.assertIn("M1", err)
            rc_dry, _, err_dry = self._run_cli(["base-test", "--dry-run"])
            self.assertEqual(rc_dry, 2)
            self.assertIn("--wheels-lifted", err_dry)

    def test_base_test_dry_run_prints_six_steps_without_connect(self):
        """--wheels-lifted --dry-run 返回 0，按顺序打印 +x/-x/+y/-y/+yaw/-yaw 且不调用 api_for。"""
        with mock.patch.object(cli, "api_for", side_effect=AssertionError("干跑不应连接机器人")):
            rc, out, err = self._run_cli(["base-test", "--wheels-lifted", "--dry-run"])
        self.assertEqual(rc, 0, err)
        labels = ["+x", "-x", "+y", "-y", "+yaw", "-yaw"]
        positions = [out.index(f" {lb}") for lb in labels]
        self.assertEqual(positions, sorted(positions), out)
        self.assertIn("dry-run", out)

    def test_base_test_clamps_bounds_and_rejects_non_finite(self):
        """speed/yaw/step-s 越界时钳位到允许区间，非有限值拒绝；speed_mm_s 遵守 move_base 下限 20。"""
        lo = bringup.build_base_test_plan(speed=0.001, yaw=0.01, step_s=0.01)
        self.assertEqual((lo["speed_m_s"], lo["yaw_rad_s"], lo["step_s"]), (0.01, 0.05, 0.1))
        self.assertEqual(lo["dist_mm"], 1.0)
        self.assertEqual(lo["cmd_speed_mm_s"], 20.0)
        self.assertEqual(len(lo["clamped"]), 3)
        self.assertEqual(lo["steps"][0]["args"], {"forward_mm": 0.0, "left_mm": -1.0, "turn_deg": 0.0, "speed_mm_s": 20.0})

        hi = bringup.build_base_test_plan(speed=0.5, yaw=2.0, step_s=5.0)
        self.assertEqual((hi["speed_m_s"], hi["yaw_rad_s"], hi["step_s"]), (0.05, 0.20, 1.0))
        self.assertEqual(hi["dist_mm"], 50.0)
        self.assertEqual(hi["cmd_speed_mm_s"], 50.0)
        self.assertAlmostEqual(hi["turn_deg"], round(math.degrees(0.20), 2))
        self.assertEqual(len(hi["clamped"]), 3)
        self.assertEqual(hi["steps"][1]["args"]["left_mm"], 50.0)
        self.assertEqual(hi["steps"][2]["args"]["forward_mm"], 50.0)
        self.assertEqual(hi["steps"][3]["args"]["forward_mm"], -50.0)

        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                bringup.build_base_test_plan(speed=bad)
        with mock.patch.object(cli, "api_for", side_effect=AssertionError("非法参数不应连接")):
            rc, _, err = self._run_cli(["base-test", "--wheels-lifted", "--speed", "nan"])
        self.assertEqual(rc, 2)
        self.assertIn("有限数值", err)

    def test_base_test_connected_and_finally_stop_on_error(self):
        """联机模式顺序执行 6 步并在 finally 调 stop()；中途抛错仍必调 stop() 且不掩盖原异常。"""
        calls = []
        stops = []
        benches = []

        class FakeApi:
            def __init__(self, fail_at=None, fail_stop=False, sensing="none", fail_bench=False):
                self.fail_at = fail_at
                self.fail_stop = fail_stop
                self.sensing = sensing
                self.fail_bench = fail_bench

            def status(self):
                return {"base": {"sensing": self.sensing}}

            def bench(self, seconds):
                benches.append(seconds)
                if self.fail_bench:
                    raise RuntimeError("10 s 内没有按确认键")

            def call(self, name, args=None):
                calls.append((name, args))
                if self.fail_at is not None and len(calls) == self.fail_at:
                    raise RuntimeError("boom at step")
                return {"ok": True}

            def stop(self):
                stops.append("stop")
                if self.fail_stop:
                    raise RuntimeError("stop failed")
                return {"ok": True}

        with mock.patch.object(cli, "api_for", return_value=(FakeApi(), "sim")):
            rc, out, err = self._run_cli(["base-test", "--wheels-lifted", "--speed", "0.03", "--step-s", "0.3"])
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(calls), 6)
        self.assertTrue(all(n == "move_base" for n, _ in calls))
        self.assertEqual(stops, ["stop"])
        self.assertIn("stop_all", out)
        self.assertEqual(benches, [])                                    # 没装感知系统：不用检修模式

        calls.clear()
        stops.clear()
        args = types.SimpleNamespace(wheels_lifted=True, dry_run=False, speed=0.03, yaw=0.10, step_s=0.3, robot=None)
        buf_out, buf_err = io.StringIO(), io.StringIO()
        with self.assertRaisesRegex(RuntimeError, "boom at step"):
            bringup.run_cli(args, api_factory=lambda: FakeApi(fail_at=3, fail_stop=True),
                            stdout=buf_out, stderr=buf_err)
        self.assertEqual(len(calls), 3)
        self.assertEqual(stops, ["stop"])
        self.assertIn("stop_all 失败", buf_err.getvalue())

        for kw, rc_want, ncalls, want in (({}, 0, 6, [bringup.BENCH_S, 0]), ({"fail_at": 2}, None, 2, [bringup.BENCH_S, 0]),
                                          ({"fail_bench": True}, 3, 0, [bringup.BENCH_S])):
            calls.clear()
            benches.clear()
            api = FakeApi(sensing="ok", **kw)
            buf = io.StringIO()
            if rc_want is None:
                with self.assertRaises(RuntimeError):
                    bringup.run_cli(args, api_factory=lambda: api, stdout=io.StringIO(), stderr=buf)
            else:
                self.assertEqual(bringup.run_cli(args, api_factory=lambda: api, stdout=io.StringIO(), stderr=buf), rc_want)
            self.assertEqual((len(calls), benches), (ncalls, want), kw)  # 中途出错也要关掉检修模式


if __name__ == "__main__":
    unittest.main()
