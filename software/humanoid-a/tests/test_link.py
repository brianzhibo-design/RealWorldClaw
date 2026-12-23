"""上位机和核心板之间的链路：断线马上报错、自动重连、没有核心板也能起、核心板卡死或重启、报文号回绕、串口拔插。"""
import asyncio
import itertools
import os
import socket
import subprocess
import sys
import tempfile
import time
import tty
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from rwc_h1a import kin  # noqa: E402
from rwc_h1a.auth import Auth  # noqa: E402
from rwc_h1a.client import ApiError, RobotAPI  # noqa: E402
from rwc_h1a.core_client import CoreClient, LinkDown, open_serial, open_tcp  # noqa: E402
from rwc_h1a.face import SimFace  # noqa: E402
from rwc_h1a.manifest import Registry, default_dir  # noqa: E402
from rwc_h1a.media import SimCameras  # noqa: E402
from rwc_h1a.proto import frame as F  # noqa: E402
from rwc_h1a.robot import Robot, ToolError  # noqa: E402
from rwc_h1a.sim.core_sim import SimCore  # noqa: E402

REG = Registry.load_dir(default_dir())


class LinkCase(unittest.IsolatedAsyncioTestCase):
    """模拟核心 + 会自己重连的客户端 + 机器人层；plugged 设成 False 就是把线拔了。"""

    async def asyncSetUp(self):
        self.core = SimCore()
        self.srv = await self.core.serve("127.0.0.1", 0)
        self.port = self.srv.sockets[0].getsockname()[1]
        self.plugged = True
        self.robot = None
        self.c = CoreClient(opener=self.opener)

    async def asyncTearDown(self):
        for t in (self.robot._bg if self.robot else []):
            t.cancel()
        await self.c.close()
        self.srv.close()
        self.core._task.cancel()

    async def opener(self):
        if not self.plugged:
            raise ConnectionRefusedError("线拔了")
        return await open_tcp("127.0.0.1", self.port)

    def unplug(self):
        self.plugged = False
        self.core.writer.close()

    async def start(self, wait_s=3.0):
        await self.c.start(wait_s)
        self.robot = Robot(self.c, REG, SimFace("F1"), SimCameras(self.core), sim=True, name="t")
        await self.robot.start()
        return self.robot

    async def until(self, cond, timeout, what):
        t0 = time.monotonic()
        while not cond():
            if time.monotonic() - t0 > timeout:
                self.fail(f"{timeout} 秒内没等到：{what}")
            await asyncio.sleep(0.02)

    def names(self):
        return [e["event"] for e in self.robot.events]

    async def denied(self, code, tool, **args):
        with self.assertRaises(ToolError) as cm:
            await self.robot.call(tool, args)
        self.assertEqual(cm.exception.code, code, cm.exception)
        return cm.exception


class TestReconnect(LinkCase):
    async def test_unplug_fails_at_once_and_recovers(self):
        """拔线：正在等的动作马上报 E_LINK，状态照样能查；插回来自己连上，订阅不多不少，照常能动。"""
        robot = await self.start()
        subs = len(self.core.subs)
        moving = asyncio.ensure_future(robot.call("arm_pose", {"arm": "right", "pose": "ready"}))
        await asyncio.sleep(0.2)
        t0 = time.monotonic()
        self.unplug()
        with self.assertRaises(ToolError) as cm:
            await moving
        self.assertEqual(cm.exception.code, "E_LINK")
        self.assertIn("自动重连", cm.exception.hint)
        self.assertLess(time.monotonic() - t0, 0.5)
        st = await robot.call("robot_status", {})
        self.assertFalse(st["core_connected"])
        self.assertIsNone(st["battery_v"])                          # 不拿断线前的旧数充数
        self.assertEqual(st["arms"], {})
        self.assertIn("核心板没连上", st["warnings"][0])
        self.assertEqual(st["recent_alerts"][-1]["event"], "core_offline")
        for tool, args in (("look", {"yaw": 10, "pitch": 0}), ("stop_all", {}), ("list_modules", {}),
                           ("arm_pose", {"arm": "left", "pose": "ready"})):
            await self.denied("E_LINK", tool, **args)
        await self.until(lambda: "host_timeout" in self.core.safe_stop, 2.0, "核心自己保护停止")
        self.plugged = True
        await self.until(lambda: "core_online" in self.names(), 6.0, "自动重连")
        self.assertEqual(self.core.safe_stop, set())
        self.assertEqual(len(self.core.subs), subs)
        st = await robot.call("robot_status", {})
        self.assertTrue(st["core_connected"])
        self.assertGreater(st["battery_v"], 11.0)
        self.assertTrue((await robot.call("arm_pose", {"arm": "right", "pose": "ready"}))["ok"])
        ev = self.names()
        self.assertLess(ev.index("core_offline"), ev.index("core_online"))

    async def test_quick_replug_stops_the_orphaned_move(self):
        """线碰了一下，1 秒内就接上：核心还在走断线前的动作，而调用方已经收到失败——重连后先停。"""
        robot = await self.start()
        speed = {j: v for j, v in zip(kin.JOINTS, kin.POSES["ready"])}
        moving = asyncio.ensure_future(robot._run(1, "move_joints", dict(speed, speed=10.0, duration_ms=200.0)))
        await asyncio.sleep(0.3)
        self.core.writer.close()
        with self.assertRaises(LinkDown):
            await moving
        await self.until(lambda: "core_online" in self.names(), 1.5, "重连")
        self.assertEqual(self.core.runs, {})
        a = (await self.c.read(1, ["q_s1"]))["q_s1"]
        await asyncio.sleep(0.3)
        b = (await self.c.read(1, ["q_s1"]))["q_s1"]
        self.assertAlmostEqual(a, b, delta=0.1)
        self.assertGreater(abs(b - kin.POSES["ready"][0]), 5.0)

    async def test_lost_reply_is_asked_again(self):
        """重连后刷新到一半丢了一条应答：接着重试，直到每个口都订上，不能有一条手臂一直没有角度和温度。"""
        robot = await self.start()
        real, dropped = self.core._subscribe, []

        def lossy(fr):
            if fr.payload.get("port") == 1 and not dropped:
                dropped.append(fr)
                return None
            return real(fr)
        self.core._subscribe = lossy
        self.unplug()
        await asyncio.sleep(0.1)
        self.plugged = True
        await self.until(lambda: "core_online" in self.names(), 8.0, "刷新做完")
        self.assertTrue(dropped)
        self.assertEqual(sorted(v["port"] for v in self.core.subs.values()), sorted(self.robot.manifests))
        self.assertIn("q_s1", self.c.state[1])
        self.assertTrue((await robot.call("arm_pose", {"arm": "right", "pose": "ready"}))["ok"])

    async def test_silent_core_is_reported_once(self):
        """口打得开，核心板一声不吭（固件跑飞、插错了设备）：每次重试都失败，但“断开”只报一次，不把别的告警挤掉。"""
        real, self.core._handle = self.core._handle, lambda fr: asyncio.sleep(0)
        opened = []

        async def opener():
            opened.append(1)
            return await self.opener()
        self.c.opener = opener
        real_request = self.c.request
        self.c.request = lambda typ, payload, timeout=2.0: real_request(typ, payload, timeout=min(timeout, 0.2))
        await self.start(wait_s=0.1)
        await self.until(lambda: len(opened) >= 4, 6.0, "重试了几次")
        self.assertEqual(self.names().count("core_offline"), 1)
        self.core._handle = real
        await self.until(lambda: "core_online" in self.names(), 8.0, "核心板恢复后连上")

    async def test_new_hello_stops_old_moves(self):
        """上位机卡了一下（线没断），核心板已经保护停止：重新握手后要像重新连上一样先发 STOP_ALL，
        否则失联期间插上的模块一直没有力，动作却报“完成”。"""
        await self.start()
        seen = []
        real = self.core._handle

        async def spy(fr):
            seen.append(fr.type)
            await real(fr)
        self.core._handle = spy
        self.core.host_timeout = 0.05                                # 下一次 PING 之前就超时
        await self.until(lambda: F.HELLO in seen, 2.0, "重新握手")
        self.core.host_timeout = 1.0
        await self.until(lambda: F.STOP_ALL in seen, 2.0, "重新握手后先停")
        i = seen.index(F.HELLO)
        self.assertEqual([t for t in seen[i:] if t != F.PING][1], F.STOP_ALL)

    async def test_start_without_core(self):
        """核心板没插也能起：接口照常应答，插上以后工具和模块自己出来。"""
        self.plugged = False
        robot = await self.start(wait_s=0.1)
        self.assertFalse((await robot.call("robot_status", {}))["core_connected"])
        await self.denied("E_LINK", "look", yaw=10, pitch=0)
        n = len(robot.tool_specs("agent"))
        self.plugged = True
        await self.until(lambda: "core_online" in self.names(), 6.0, "插上后连上")
        self.assertGreater(len(robot.tool_specs("agent")), n)
        self.assertIn("tools_changed", self.names())
        self.assertTrue((await robot.call("look", {"yaw": 10, "pitch": 0}))["ok"])

    async def test_frozen_core_is_reopened(self):
        """核心板卡死：线还在但不回话。几次 PING 没回音就关掉重开。"""
        self.c.PING_MISS_MAX = 1
        robot = await self.start()
        real, self.core._handle = self.core._handle, lambda fr: asyncio.sleep(0)
        await self.until(lambda: "core_offline" in self.names(), 3.0, "发现核心板不回话")
        self.core._handle = real
        await self.until(lambda: "core_online" in self.names(), 6.0, "重新打开后连上")
        self.assertTrue((await robot.call("look", {"yaw": 5, "pitch": 0}))["ok"])

    async def test_core_reboot_fails_the_waiting_call(self):
        """核心板重启但线没断：重新握手后，重启前的动作不会再有结果，马上报错，不等到超时。"""
        robot = await self.start()
        moving = asyncio.ensure_future(robot.call("arm_pose", {"arm": "right", "pose": "ready"}))
        await asyncio.sleep(0.2)
        self.core.hello_done = False                                 # 重启后的核心：不认得这个上位机，也没有在跑的动作
        self.core.runs.clear()
        self.core.subs.clear()
        self.core.ports[1].module.run = None
        with self.assertRaises(ToolError) as cm:
            await asyncio.wait_for(moving, 2.0)
        self.assertEqual(cm.exception.code, "E_LINK")
        await self.until(lambda: len(self.core.subs) > 0, 2.0, "重新订阅")


class TestSequence(LinkCase):
    async def test_zero_is_never_used(self):
        """报文号 0 表示“不是应答”。计数满 65535 后要跳过它，否则每 65536 条里有一条收不到应答。"""
        await self.c.start()
        self.c.seq = itertools.count(0xFFFC)
        seen = []
        real = self.core._handle

        async def spy(fr):
            seen.append(fr.seq)
            await real(fr)
        self.core._handle = spy
        for _ in range(8):
            await self.c.request(F.LIST_PORTS, {}, timeout=0.5)
        self.assertIn(0xFFFF, seen)
        self.assertIn(1, seen)
        self.assertNotIn(0, seen)

    async def test_waiting_number_is_skipped(self):
        """回绕一圈后碰上还在等应答的号（例如等人按确认键）：跳过，不然两个请求抢一个应答。"""
        await self.c.start()
        self.c.pending[7] = asyncio.get_running_loop().create_future()
        self.c.seq = itertools.count(7)
        self.assertEqual(self.c._next_seq(), 8)
        del self.c.pending[7]


class PtyCable:
    """用伪终端当 USB 线：一头是 open_serial 打开的串口，另一头接到模拟核心的 TCP 口。"""

    def __init__(self, path, port):
        self.path, self.port = path, port
        self.tasks = []

    async def plug(self):
        self.master, slave = os.openpty()
        tty.setraw(slave)
        if os.path.lexists(self.path):
            os.unlink(self.path)
        os.symlink(os.ttyname(slave), self.path)
        self.slave = slave                                           # 留着，等 open_serial 打开了再关
        r, self.w = await open_tcp("127.0.0.1", self.port)
        os.set_blocking(self.master, False)
        asyncio.get_running_loop().add_reader(self.master, self._up)
        self.tasks = [asyncio.ensure_future(self._down(r))]

    def _up(self):
        try:
            data = os.read(self.master, 4096)
        except OSError:
            return
        self.w.write(data)

    async def _down(self, r):
        while True:
            data = await r.read(4096)
            if not data:
                return
            view = memoryview(data)
            while view:
                try:
                    n = os.write(self.master, view)
                    view = view[n:]
                except BlockingIOError:
                    await asyncio.sleep(0.002)

    def opened(self):
        """对方打开串口后关掉自己手里的从端：这样拔线（关主端）时对方才看得到挂断。"""
        if self.slave is not None:
            os.close(self.slave)
            self.slave = None

    def unplug(self):
        asyncio.get_running_loop().remove_reader(self.master)
        for t in self.tasks:
            t.cancel()
        self.w.close()
        os.unlink(self.path)
        os.close(self.master)


class TestSerial(LinkCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.dir = tempfile.TemporaryDirectory(prefix="rwc-core-")
        self.dev = os.path.join(self.dir.name, "rwc-core")
        self.cable = PtyCable(self.dev, self.port)

    async def asyncTearDown(self):
        await super().asyncTearDown()
        self.dir.cleanup()

    async def opener(self):
        got = await open_serial(self.dev)
        self.cable.opened()
        return got

    async def test_unplug_replug_without_leaking(self):
        """真串口的走法：空闲时不误判断线；拔掉能发现；插回来接着用；反复几次不漏文件句柄。"""
        await self.cable.plug()
        robot = await self.start()
        await asyncio.sleep(0.6)                                     # 只有 PING 在跑：不能把“暂时没数据”当成断线
        self.assertNotIn("core_offline", self.names())
        self.assertTrue((await robot.call("look", {"yaw": 5, "pitch": 0}))["ok"])
        fd_dir = "/proc/self/fd" if os.path.isdir("/proc/self/fd") else "/dev/fd"
        n = len(os.listdir(fd_dir))
        for k in range(2):
            robot.events.clear()
            self.cable.unplug()
            await self.until(lambda: "core_offline" in self.names(), 1.0, "发现拔线")
            await self.denied("E_LINK", "look", yaw=0, pitch=0)
            await self.cable.plug()
            await self.until(lambda: "core_online" in self.names(), 6.0, "插回来连上")
            self.assertTrue((await robot.call("look", {"yaw": 5.0 * k, "pitch": 0}))["ok"])
        await self.until(lambda: len(os.listdir(fd_dir)) <= n, 2.0, f"文件句柄回到 {n} 个")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestDaemon(unittest.TestCase):
    """真的守护进程（子进程）+ 模拟核心（另一个子进程）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="rwc-daemon-")
        self.core_port, api_port = free_port(), free_port()
        token, _ = Auth(os.path.join(self.tmp.name, "tokens.json")).issue("t", "agent")
        self.api = RobotAPI(f"http://127.0.0.1:{api_port}", token)
        self.procs = []
        self.run_module("rwc_h1a.robotd", "--http", "--port", str(api_port), "--core", f"tcp:127.0.0.1:{self.core_port}",
                        "--state-dir", self.tmp.name, "--face-dev", os.path.join(self.tmp.name, "no-face"), "--name", "t")

    def tearDown(self):
        for p in self.procs:
            p.kill()
            p.wait()
        self.tmp.cleanup()

    def run_module(self, *args):
        p = subprocess.Popen([sys.executable, "-P", "-m", *args] if sys.version_info >= (3, 11) else
                             [sys.executable, "-m", *args], cwd=self.tmp.name, env=dict(os.environ, PYTHONPATH=os.path.abspath(ROOT)),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs.append(p)
        return p

    def status_when(self, connected, timeout, what):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            self.assertIsNone(self.procs[0].poll(), "守护进程退出了")
            try:
                st = self.api.status()
                if st["core_connected"] == connected:
                    return st
            except OSError:                                          # 接口还没起来
                pass
            time.sleep(0.1)
        self.fail(f"{timeout} 秒内没等到：{what}")

    def test_core_comes_and_goes(self):
        """核心板没接，守护进程也起得来、接口能查；核心板出现、消失、再出现，都不用人管。"""
        self.status_when(False, 10.0, "没有核心板也能查状态")
        with self.assertRaises(ApiError) as cm:
            self.api.call("look", {"yaw": 5, "pitch": 0})
        self.assertEqual(cm.exception.body["code"], "E_LINK")
        for yaw in (5, 8):
            core = self.run_module("rwc_h1a.sim.core_sim", "--port", str(self.core_port))
            st = self.status_when(True, 10.0, "核心板出现后连上")
            self.assertEqual(sorted(st["arms"]), ["left", "right"])
            self.assertTrue(self.api.call("look", {"yaw": yaw, "pitch": 0})["ok"])
            core.kill()
            core.wait()
            self.status_when(False, 3.0, "发现核心板没了")


if __name__ == "__main__":
    unittest.main()
