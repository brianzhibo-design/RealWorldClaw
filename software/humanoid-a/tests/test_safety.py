"""安全检查和端口刷新的回归用例：起步贴着禁区时只许慢速离开；连续插拔时订阅不漏；过载计时；审计日志轮换。"""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import test_sim as ts  # noqa: E402
from rwc_h1a import kin, media, safety  # noqa: E402
from rwc_h1a.core_client import CoreError  # noqa: E402
from rwc_h1a.face import SimFace  # noqa: E402
from rwc_h1a.manifest import Registry, default_dir  # noqa: E402
from rwc_h1a.media import SimCameras  # noqa: E402
from rwc_h1a.proto import frame as F  # noqa: E402
from rwc_h1a.robot import Robot  # noqa: E402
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
        self.assertIsNone(o.update("right", [pct - 1, 20], [40, 40], now=0.0))          # 1.2 倍额定的姿态不算过载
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


if __name__ == "__main__":
    unittest.main()
