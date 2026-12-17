"""模拟核心 + 协议客户端：这些用例也是核心固件要满足的行为。"""
import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from rwc_h1a.core_client import CoreClient, CoreError, open_tcp  # noqa: E402
from rwc_h1a.proto import frame as F  # noqa: E402
from rwc_h1a.sim.core_sim import SimCore  # noqa: E402


class SimCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.core = SimCore()
        self.srv = await self.core.serve("127.0.0.1", 0)
        port = self.srv.sockets[0].getsockname()[1]
        r, w = await open_tcp("127.0.0.1", port)
        self.c = CoreClient(r, w)
        self.events = []
        self.c.on_event(self.events.append)
        await self.c.start()

    async def asyncTearDown(self):
        await self.c.close()
        self.srv.close()
        self.core._task.cancel()

    async def wait_event(self, name, timeout=3.0):
        t = 0.0
        while t < timeout:
            for e in self.events:
                if e.get("event") == name:
                    return e
            await asyncio.sleep(0.02)
            t += 0.02
        self.fail(f"没等到事件 {name}；收到 {[e.get('event') for e in self.events]}")

    async def resume(self):
        """恢复保护停止：发 resume，等核心要求按键（confirm_requested），再按一下背部确认键。"""
        n = len(self.events)
        task = asyncio.ensure_future(self.c.port_ctrl("resume"))
        for _ in range(150):
            if task.done() or any(e.get("event") == "confirm_requested" for e in self.events[n:]):
                break
            await asyncio.sleep(0.02)
        if not task.done():
            self.core.press_confirm()
        return await task


class TestBasics(SimCase):
    async def test_unplug_emits_disconnected(self):
        """拔掉模块：核心代模块发清单里的 disconnected（255 号），再发系统事件 port_detached。"""
        self.core.detach(4)
        e = await self.wait_event("disconnected")
        self.assertEqual((e["port"], e["source"], e["severity"]), (4, "core", "warning"))
        self.assertEqual(e["data"]["reason"], "模块被拔出")
        await self.wait_event("port_detached")

    async def test_unplug_arm_takes_hand_along(self):
        """拔臂：手随臂离开。先报腕口的 disconnected、port_detached，再报臂自己的；两个口都回 empty。
        臂插回去（手还装在臂上）：臂先就绪，腕口再识别，各发各的 port_attached。"""
        self.core.detach(1)
        for _ in range(150):
            if sum(1 for e in self.events if e.get("event") == "port_detached") >= 2:
                break
            await asyncio.sleep(0.02)
        seq = [(e["event"], e["port"]) for e in self.events if e.get("event") in ("disconnected", "port_detached")]
        self.assertEqual(seq, [("disconnected", 4), ("port_detached", 4), ("disconnected", 1), ("port_detached", 1)])
        reasons = [e["data"]["reason"] for e in self.events if e.get("event") == "disconnected"]
        self.assertEqual(reasons, ["上级口断开", "模块被拔出"])
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual((ports[1]["state"], ports[4]["state"]), ("empty", "empty"))
        n = len(self.events)
        self.core.attach(1, "arm-h1a")
        for _ in range(150):
            ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
            if ports[4]["state"] == "ready":
                break
            await asyncio.sleep(0.02)
        self.assertEqual((ports[1]["state"], ports[4]["state"]), ("ready", "ready"))
        for _ in range(50):
            att = [e["port"] for e in self.events[n:] if e.get("event") == "port_attached" and e["data"].get("state") == "ready"]
            if len(att) >= 2:
                break
            await asyncio.sleep(0.02)
        self.assertEqual(att, [1, 4])

    async def test_more_than_8_subscriptions(self):
        """订阅槽 16 个：第 9 个以后的订阅也要收到遥测。"""
        got = set()
        sids = [await self.c.subscribe(0, ["yaw"], 20.0, cb=lambda t: got.add(t["sub_id"])) for _ in range(10)]
        await asyncio.sleep(0.6)
        self.assertEqual(got, set(sids))
        for sid in sids:
            await self.c.unsubscribe(sid)

    async def test_hello_and_ports(self):
        self.assertEqual(self.c.hello["version"], "2.1")
        ports = await self.c.list_ports()
        states = {p["port"]: (p["state"], p["model"]) for p in ports["ports"]}
        self.assertEqual(states[1], ("ready", "RWC-H1A-ARM"))
        self.assertEqual(states[4], ("ready", "RWC-HAND-P1"))
        self.assertFalse(ports["core"]["estop"])
        idn = await self.c.identity(1)
        self.assertEqual((idn["decoded"]["port_kind"], idn["decoded"]["servo_ids"]), ("shoulder", [1, 2, 3, 4, 5]))
        self.assertEqual(len(idn["raw"]), 96)

    async def test_head_look_and_read(self):
        ack, done = await self.c.run(0, "look", {"yaw": 30.0, "pitch": -10.0, "speed": 120.0})
        self.assertEqual(ack["status"], "accepted")
        self.assertEqual(done["status"], "done")
        v = await self.c.read(0, ["yaw", "pitch"], caller="agent")
        self.assertAlmostEqual(v["yaw"], 30.0, places=3)
        self.assertAlmostEqual(v["pitch"], -10.0, places=3)

    async def test_clamp_and_reject(self):
        ack, done = await self.c.run(0, "look", {"yaw": 30.0, "pitch": 0.0, "speed": 175.0})
        self.assertEqual((ack["status"], ack["code"], ack["applied"]["speed"]), ("clamped", F.W_CLAMPED, 120.0))
        c = await self.c.invoke(3, "move_relative", {"dx": 0.0, "dy": 1000.0, "dyaw": 0.0, "speed": 150.0, "yaw_rate": 30.0})
        self.assertEqual(c.ack["status"], "accepted")
        await self.c.run(3, "stop", {})
        c = await self.c.invoke(4, "close_to_force", {"force": 35.0, "speed": 20.0})
        self.assertEqual((c.ack["status"], c.ack["code"]), ("rejected", F.E_LIMIT))

    async def test_permission(self):
        c = await self.c.invoke(1, "teach_mode", {"on": True}, caller="agent")
        self.assertEqual(c.ack["code"], F.E_PERMISSION)
        c = await self.c.invoke(1, "teach_mode", {"on": True}, caller="human")
        self.assertEqual(c.ack["status"], "accepted")

    async def test_arm_move_and_supersede(self):
        c1 = await self.c.invoke(1, "move_joints", {"s1": 60.0, "s2": -6.0, "s3": 30.0, "s4": 0.0, "s5": 0.0,
                                                     "speed": 60.0, "duration_ms": 0.0})
        await asyncio.sleep(0.2)
        c2 = await self.c.invoke(1, "move_joints", {"s1": 20.0, "s2": -6.0, "s3": 40.0, "s4": 10.0, "s5": 0.0,
                                                     "speed": 90.0, "duration_ms": 500.0})
        d1 = await asyncio.wait_for(c1.done, 2)
        self.assertEqual((d1["status"], d1["result"].get("reason")), ("aborted", "superseded"))
        d2 = await asyncio.wait_for(c2.done, 5)
        self.assertEqual(d2["status"], "done")
        q = await self.c.read(1, ["q_s1", "q_s3"])
        self.assertAlmostEqual(q["q_s1"], 20.0, places=2)

    async def test_joint_at_limit_is_not_a_fault(self):
        """关节转到上限本身不算越限：舵机读数有量化（0.088°）和跟随误差，超过上限 + monitor_margin（3°）才停。
        （原来余量是 0，触控笔点平放屏幕时 s4 正好到 -90°，偶尔读回 -90.09° 就被核心停掉。）"""
        targets = {1: {"s1": 120.0, "s2": 5.0, "s3": 0.0, "s4": -90.0, "s5": 150.0},
                   2: {"s1": -20.0, "s2": -70.0, "s3": 105.0, "s4": 90.0, "s5": -150.0}}
        for port, q in targets.items():
            ack, done = await self.c.run(port, "move_joints", dict(q, speed=90.0, duration_ms=0.0), timeout=10)
            self.assertEqual(done["status"], "done", done)
            got = await self.c.read(port, [f"q_{j}" for j in q])
            for j, v in q.items():
                self.assertAlmostEqual(got[f"q_{j}"], v, delta=0.1)
        self.assertEqual([e["event"] for e in self.events if e.get("event") in ("limit_exceeded", "overheat")], [])

    async def test_gripper_grasp(self):
        self.core.place_object(4, width=30.0, mass_g=150.0, stiff=4.0)
        await self.c.run(4, "open", {"width": 50.0, "speed": 40.0})
        ack, done = await self.c.run(4, "close_to_force", {"force": 8.0, "speed": 30.0}, timeout=10)
        self.assertEqual(done["status"], "done")
        self.assertTrue(done["result"]["holding"])
        self.assertGreaterEqual(done["result"]["force"], 8.0)
        self.core.place_object(5)                                   # 左手没东西：合到底
        ack, done = await self.c.run(5, "close_to_force", {"force": 5.0, "speed": 40.0}, timeout=10)
        self.assertFalse(done["result"]["holding"])

    async def test_base_move_relative(self):
        ack, done = await self.c.run(3, "move_relative", {"dx": 0.0, "dy": 300.0, "dyaw": 90.0, "speed": 150.0, "yaw_rate": 60.0},
                                     timeout=15)
        self.assertEqual(done["status"], "done")
        v = await self.c.read(3, ["odom_x", "odom_y", "odom_yaw"])
        self.assertAlmostEqual(v["odom_y"], 300.0, delta=1.0)
        self.assertAlmostEqual(v["odom_yaw"], 90.0, delta=0.5)
        c = await self.c.invoke(3, "move_relative", {"dx": 0.0, "dy": 1500.0, "dyaw": 0.0, "speed": 100.0, "yaw_rate": 30.0})
        self.assertEqual(c.ack["code"], F.E_LIMIT)                    # 单次超过 1000 mm：器件范围外，拒绝

    async def test_velocity_ttl_deadman(self):
        c = await self.c.invoke(3, "set_velocity", {"vx": 0.0, "vy": 100.0, "wz": 0.0, "accel": 400.0, "ttl_ms": 200.0}, caller="human")
        d = await asyncio.wait_for(c.done, 3)
        self.assertEqual((d["status"], d["result"].get("reason")), ("done", "ttl"))   # 不续指令，到期自己停

    async def test_subscribe(self):
        got = []
        sid = await self.c.subscribe(1, ["q_s1", "temp_s1"], rate_hz=20, cb=got.append)
        await asyncio.sleep(0.4)
        self.assertGreaterEqual(len(got), 4)
        self.assertIn("q_s1", self.c.state[1])
        await self.c.unsubscribe(sid)


class TestSafety(SimCase):
    async def test_resume_needs_button(self):
        """恢复要人在现场按键：不按不生效；第二个请求顶掉第一个，第一个马上收到 E_CONFIRM。"""
        self.core.set_estop(True)
        await self.wait_event("estop_pressed")
        self.core.set_estop(False)
        await self.wait_event("estop_released")
        first = asyncio.ensure_future(self.c.port_ctrl("resume"))
        await self.wait_event("confirm_requested")
        await asyncio.sleep(0.1)
        self.assertFalse(first.done())                               # 没按：还在等
        c = await self.c.invoke(0, "look", {"yaw": 5.0, "pitch": 0.0, "speed": 60.0})
        self.assertEqual(c.ack["code"], F.E_SAFE_STOP)                # 等按键期间仍是保护停止
        second = asyncio.ensure_future(self.c.port_ctrl("resume"))
        with self.assertRaises(CoreError) as cm:
            await asyncio.wait_for(first, 2)
        self.assertEqual(cm.exception.code, F.E_CONFIRM)
        await asyncio.sleep(0.1)
        self.core.press_confirm()
        r = await asyncio.wait_for(second, 3)
        self.assertEqual(r["code"], F.OK)
        await self.wait_event("resumed")
        ack, done = await self.c.run(0, "look", {"yaw": 5.0, "pitch": 0.0, "speed": 60.0})
        self.assertEqual(done["status"], "done")

    async def test_keepalive_rehellos_after_host_timeout(self):
        """上位机卡住超时后，心跳一恢复，核心回“先发 HELLO”，上位机自己重新握手，保护停止解除。"""
        self.c._tasks[1].cancel()
        await asyncio.sleep(1.4)
        self.assertIn("host_timeout", self.core.safe_stop)
        self.c._tasks[1] = asyncio.ensure_future(self.c._keepalive())
        for _ in range(100):
            if "host_timeout" not in self.core.safe_stop:
                break
            await asyncio.sleep(0.05)
        self.assertNotIn("host_timeout", self.core.safe_stop)
        ack, done = await self.c.run(0, "look", {"yaw": 5.0, "pitch": 0.0, "speed": 60.0})
        self.assertEqual(done["status"], "done")

    async def test_battery_cutoff(self):
        self.core.set_vbat(10.5)
        e = await self.wait_event("battery_low")
        self.assertEqual(e["severity"], "warning")
        self.core.set_vbat(9.6)
        e = await self.wait_event("safe_stop")
        self.assertEqual(e["data"]["cause"], "battery")
        with self.assertRaises(CoreError):
            await self.resume()                                       # 电量太低：不许恢复
        self.core.set_vbat(12.1)
        await self.resume()
        ack, done = await self.c.run(0, "look", {"yaw": 5.0, "pitch": 0.0, "speed": 60.0})
        self.assertEqual(done["status"], "done")

    async def test_stop_all(self):
        c = await self.c.invoke(3, "move_relative", {"dx": 0.0, "dy": 800.0, "dyaw": 0.0, "speed": 150.0, "yaw_rate": 30.0})
        await asyncio.sleep(0.2)
        r = await self.c.stop_all("agent")
        self.assertIn(3, r["stopped"])
        d = await asyncio.wait_for(c.done, 2)
        self.assertEqual(d["status"], "aborted")

    async def test_host_timeout_then_recover(self):
        c = await self.c.invoke(1, "move_joints", {"s1": 80.0, "s2": -6.0, "s3": 20.0, "s4": 0.0, "s5": 0.0,
                                                    "speed": 20.0, "duration_ms": 0.0})
        self.c._tasks[1].cancel()                                     # 停掉心跳：模拟上位机卡死
        await asyncio.sleep(1.4)
        self.assertIn("host_timeout", self.core.safe_stop)
        d = await asyncio.wait_for(c.done, 1)                        # 断链期间的结果在重新握手后补发
        # 重新握手：保护停止解除，已中止的动作不会自己继续
        await self.c._do_hello()
        self.assertNotIn("host_timeout", self.core.safe_stop)
        self.assertEqual(d["status"], "aborted")
        await self.wait_event("host_timeout")
        ack, done = await self.c.run(0, "look", {"yaw": 10.0, "pitch": 0.0, "speed": 120.0})
        self.assertEqual(done["status"], "done")

    async def test_estop_requires_human_resume(self):
        self.core.set_estop(True)
        await self.wait_event("estop_pressed")
        c = await self.c.invoke(0, "look", {"yaw": 10.0, "pitch": 0.0, "speed": 60.0})
        self.assertEqual(c.ack["code"], F.E_SAFE_STOP)
        with self.assertRaises(CoreError):
            await self.resume()                         # 急停还按着
        self.core.set_estop(False)
        await self.wait_event("estop_released")
        c = await self.c.invoke(0, "look", {"yaw": 10.0, "pitch": 0.0, "speed": 60.0})
        self.assertEqual(c.ack["code"], F.E_SAFE_STOP)                # 松开急停也不会自己恢复
        await self.resume()
        ack, done = await self.c.run(0, "look", {"yaw": 10.0, "pitch": 0.0, "speed": 60.0})
        self.assertEqual(done["status"], "done")

    async def test_limits_lower_needs_button(self):
        task = asyncio.ensure_future(self.c.limits_lower(4, "force_max", max_=8.0, timeout=3.0))
        await asyncio.sleep(0.2)
        self.core.press_confirm()
        r = await task
        lim = {lm["id"]: lm for lm in r["limits"]}
        self.assertEqual((lim["force_max"]["max"], lim["force_max"]["source"]), (8.0, "lowered"))
        c = await self.c.invoke(4, "close_to_force", {"force": 10.0, "speed": 20.0})
        self.assertEqual(c.ack["code"], F.E_LIMIT)
        with self.assertRaises(asyncio.TimeoutError):                 # 不按键：不生效
            await self.c.limits_lower(4, "speed_max", max_=10.0, timeout=0.5)
        with self.assertRaises(CoreError):                            # 不许人工调的上限
            await self.c.limits_lower(1, "arm_temp_max", max_=60.0, timeout=1.0)

    async def test_overheat_stops(self):
        c = await self.c.invoke(1, "move_joints", {"s1": 90.0, "s2": -6.0, "s3": 0.0, "s4": 0.0, "s5": 0.0,
                                                    "speed": 10.0, "duration_ms": 0.0})
        await asyncio.sleep(0.1)
        self.core.heat(1, 0, 72.0)
        e = await self.wait_event("overheat")
        self.assertEqual(e["data"]["property"], "temp_s1")
        d = await asyncio.wait_for(c.done, 2)
        self.assertEqual(d["status"], "aborted")

    async def test_wrong_port_and_unknown_module(self):
        self.core.attach(1, "hand-p1")                                 # 手插到肩口：口位不符
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[1]["state"], "fault")
        self.assertEqual(ports[4]["state"], "fault")                   # 上级口不就绪，腕口也不上电
        self.core.attach(1, "arm-h1a", tamper_digest=True)             # 清单摘要不符
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[1]["state"], "mismatch")
        self.core.attach(1, "arm-h1a")
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual((ports[1]["state"], ports[4]["state"]), ("ready", "ready"))


class TestSimOnly(SimCase):
    async def test_fingertip_kit_moves_tcp(self):
        arm = self.core.module_at(1)                                 # 右臂；手在 4 号口（模拟器才有 module_at：真固件不算工具中心，按上位机算）
        self.assertAlmostEqual(arm.tool_offset(), 108.5)
        ack, done = await self.c.run(4, "set_fingertip_kit", {"kit": "finray"}, caller="human")
        self.assertEqual(done["status"], "done")
        self.assertAlmostEqual(arm.tool_offset(), 120.0)             # 软指：抓取中心外移到 120
        ack, done = await self.c.run(4, "set_fingertip_kit", {"kit": "hard"}, caller="human")
        self.assertAlmostEqual(arm.tool_offset(), 108.5)

    async def test_confirm_times_out(self):
        """10 s 内没人按：核心回 E_CONFIRM（这里把时限调短测）。"""
        self.core.CONFIRM_S = 0.3
        task = asyncio.ensure_future(self.c.limits_lower(4, "force_max", max_=8.0, timeout=3.0))
        with self.assertRaises(CoreError) as cm:
            await task
        self.assertEqual(cm.exception.code, F.E_CONFIRM)

    async def test_tool_g1_attach_and_tcp(self):
        """G1 通用腕座（tool-g1）可作为无源腕口模块识别，TCP z=50.0 mm，且不能插到肩口。"""
        self.core.attach(4, "tool-g1")
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[4]["state"], "ready")
        self.assertAlmostEqual(self.core.module_at(1).tool_offset(), 50.0)
        self.core.attach(1, "tool-g1")
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[1]["state"], "fault")
        self.core.attach(1, "arm-h1a")
        self.core.attach(4, "hand-p1")


if __name__ == "__main__":
    unittest.main()
