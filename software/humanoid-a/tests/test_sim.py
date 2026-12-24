"""模拟核心 + 协议客户端：这些用例也是核心固件要满足的行为。"""
import asyncio
import os
import sys
import time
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
        self.assertAlmostEqual(v["yaw"], 30.0, delta=0.1)             # 报的是舵机读数，一步 0.088°
        self.assertAlmostEqual(v["pitch"], -10.0, delta=0.1)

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
        self.assertAlmostEqual(q["q_s1"], 20.0, delta=0.1)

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
        e = await self.wait_event("host_timeout")
        self.assertLess(e["t_us"], self.c.hello["t_us"] - 200_000)    # 补发的旧事件带发生时的时刻，不是补发的时刻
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

    async def test_battery_dip_is_ignored(self):
        """几只舵机同时起动会瞬间跌压：低于 9.9 V 不到 1 s 就回来的，不停机，动作照常做完。"""
        c = await self.c.invoke(1, "move_joints", {"s1": 60.0, "s2": -6.0, "s3": 20.0, "s4": 0.0, "s5": 0.0,
                                                    "speed": 40.0, "duration_ms": 0.0})
        for _ in range(3):
            self.core.set_vbat(9.5)
            await asyncio.sleep(0.4)
            self.core.set_vbat(11.6)
            await asyncio.sleep(0.05)
        self.assertEqual(self.core.safe_stop, set())
        d = await asyncio.wait_for(c.done, 5)
        self.assertEqual(d["status"], "done")
        self.core.set_vbat(9.7)                                       # 一直低：1 s 后停
        e = await self.wait_event("safe_stop")
        self.assertEqual(e["data"]["cause"], "battery")

    async def test_overheat_locks_out_agent_until_cool(self):
        """过热后不能停一下又接着动：降到上限以下 10 °C 之前，agent 的动作一律拒绝；人可以动（收回手臂、取下东西）。"""
        self.core.heat(1, 0, 72.0)
        await self.wait_event("overheat")
        q = {"s1": 10.0, "s2": -6.0, "s3": 20.0, "s4": 0.0, "s5": 0.0, "speed": 60.0, "duration_ms": 0.0}
        c = await self.c.invoke(1, "move_joints", q)
        self.assertEqual((c.ack["status"], c.ack["code"]), ("rejected", F.E_LIMIT))
        self.assertIn("temp_s1 过热", c.ack["detail"])
        self.core.heat(1, 0, 65.0)                                    # 只降了一点：还锁着
        await asyncio.sleep(0.3)
        c = await self.c.invoke(1, "move_joints", q)
        self.assertEqual(c.ack["code"], F.E_LIMIT)
        ack, done = await self.c.run(1, "move_joints", q, caller="human")
        self.assertEqual(done["status"], "done")
        self.core.heat(1, 0, 58.0)
        await asyncio.sleep(0.3)
        ack, done = await self.c.run(1, "move_joints", dict(q, s1=20.0))
        self.assertEqual(done["status"], "done")

    async def test_hot_gripper_still_lets_go(self):
        """夹爪过热：agent 不能再夹，但随时能张开。"""
        await self.c.run(4, "open", {"width": 30.0, "speed": 40.0})
        self.core.heat(4, 0, 72.0)
        await self.wait_event("overheat")
        c = await self.c.invoke(4, "close_to_force", {"force": 5.0, "speed": 20.0})
        self.assertEqual(c.ack["code"], F.E_LIMIT)
        ack, done = await self.c.run(4, "open", {"width": 50.0, "speed": 40.0})
        self.assertEqual(done["status"], "done")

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


REST = {"s1": 0.0, "s2": -6.0, "s3": 20.0, "s4": 0.0, "s5": 0.0, "speed": 60.0, "duration_ms": 0.0}


class TestServoFaults(SimCase):
    """舵机不应答、有应答但转不动：不能报“动作完成”，也不能接着顶。"""

    async def port(self, pid):
        return next(p for p in (await self.c.list_ports())["ports"] if p["port"] == pid)

    async def ready(self, pid):
        for _ in range(100):
            if (await self.port(pid))["state"] == "ready":
                return
            await asyncio.sleep(0.03)
        self.fail(f"{pid} 号口没有就绪：{await self.port(pid)}")

    def power_is_off(self, pid):
        return self.core.module_at(pid) is None

    def sag(self, servos):
        """这几只舵机一起断电重启，手臂垂到 servos 里的角度，然后又开始应答。"""
        for k, deg in servos.items():
            self.core.servo_reboot(1, k)
            self.core.servo_at(1, k, deg)
            self.core.servo_dead(1, k, False)

    async def test_lost_while_moving(self):
        """手臂动到一半 S3 掉线：动作马上失败，写明是哪只；之后谁都不能再动这个口；舵机回来就能接着用。"""
        c = await self.c.invoke(1, "move_joints", dict(REST, s1=80.0, s3=60.0, speed=30.0))
        await asyncio.sleep(0.3)
        self.core.servo_dead(1, 2)
        d = await asyncio.wait_for(c.done, 2)
        self.assertEqual((d["status"], d["code"]), ("failed", F.E_BUS))
        self.assertIn("舵机 3（s3）没有应答", d["result"]["detail"])
        e = await self.wait_event("servo_lost")
        self.assertEqual((e["port"], e["severity"], e["source"]), (1, "critical", "core"))
        self.assertEqual(e["data"], {"servo": 3, "joint": "s3", "cause": "no_reply", "power_off": False})
        for who in ("agent", "human"):
            c = await self.c.invoke(1, "move_joints", REST, caller=who)
            self.assertEqual((c.ack["status"], c.ack["code"]), ("rejected", F.E_BUS))
        p = await self.port(1)
        self.assertEqual((p["state"], p["detail"]), ("ready", "舵机 3（s3）没有应答"))
        ack, done = await self.c.run(0, "look", {"yaw": 5.0, "pitch": 0.0, "speed": 60.0})   # 别的口不受影响
        self.assertEqual(done["status"], "done")
        self.core.servo_dead(1, 2, False)
        e = await self.wait_event("servo_back")
        self.assertEqual((e["severity"], e["data"]["servo"], e["data"]["joint"]), ("info", 3, "s3"))
        self.assertEqual((await self.port(1)).get("detail", ""), "")
        ack, done = await self.c.run(1, "move_joints", REST)
        self.assertEqual(done["status"], "done")

    async def test_lost_while_idle_and_short_dropouts(self):
        """没在动也要查出来；只丢 0.1 s 的不算。"""
        for _ in range(3):
            self.core.servo_dead(0, 1)
            await asyncio.sleep(0.08)
            self.core.servo_dead(0, 1, False)
            await asyncio.sleep(0.1)
        self.assertFalse([e for e in self.events if e.get("event") == "servo_lost"])
        self.core.servo_dead(0, 1)
        e = await self.wait_event("servo_lost")
        self.assertEqual((e["port"], e["data"]["servo"], e["data"]["joint"]), (0, 8, "pitch"))

    async def test_reboot_is_noticed(self):
        """舵机因为跌压自己重启：马上又应答，但力矩没了，手臂会往下掉、轮子不出力。要立刻重新上力，动作报失败，不能装作没事。"""
        moves = {1: (2, 3, "s3", "move_joints", dict(REST, s1=80.0, s3=60.0, speed=30.0), dict(REST, s3=30.0)),
                 3: (1, 12, "w2", "move_relative", {"dx": 0.0, "dy": 900.0, "dyaw": 0.0, "speed": 100.0, "yaw_rate": 30.0},
                     {"dx": 0.0, "dy": 50.0, "dyaw": 0.0, "speed": 100.0, "yaw_rate": 30.0})}
        for port, (idx, sid, joint, act, far, near) in moves.items():
            self.events.clear()
            c = await self.c.invoke(port, act, far)
            await asyncio.sleep(0.4)
            self.core.servo_reboot(port, idx)
            d = await asyncio.wait_for(c.done, 1)
            self.assertEqual((d["status"], d["code"]), ("failed", F.E_BUS))
            self.assertIn(f"舵机 {sid}（{joint}）重启过", d["result"]["detail"])
            e = await self.wait_event("servo_lost")
            self.assertEqual(e["data"], {"servo": sid, "joint": joint, "cause": "reboot", "power_off": False})
            await self.wait_event("servo_back")
            p = await self.port(port)
            self.assertEqual((p["state"], p.get("detail", "")), ("ready", ""))
            ack, done = await self.c.run(port, act, near)
            self.assertEqual(done["status"], "done")

    async def test_blocked_joint_is_not_done(self):
        """S3 转不动（被挡住、齿轮打滑）：报失败，写明目标和实际；停在实际位置，不再顶着。"""
        await self.c.run(1, "move_joints", REST)
        self.core.servo_stuck(1, 2)
        ack, done = await self.c.run(1, "move_joints", dict(REST, s1=20.0, s3=60.0))
        self.assertEqual((done["status"], done["code"]), ("failed", F.E_BLOCKED))
        self.assertRegex(done["result"]["detail"], r"^s3 碰到东西或卡住了：该到 \d+\.\d°，实际 20\.0°$")
        v = await self.c.read(1, ["q_s1", "q_s3"])
        self.assertTrue(3.0 <= v["q_s1"] < 17.0, v)                  # 一碰到就全臂停下，S1 也不接着走
        self.assertAlmostEqual(v["q_s3"], 20.0, delta=0.1)
        self.core.servo_stuck(1, 2, False)                            # 挡的东西拿开：手臂不能自己接着往 60° 走
        await asyncio.sleep(0.3)
        self.assertAlmostEqual((await self.c.read(1, ["q_s3"]))["q_s3"], 20.0, delta=0.1)
        ack, done = await self.c.run(1, "move_joints", dict(REST, s3=60.0))
        self.assertEqual(done["status"], "done")

    async def test_stop_lets_go_of_a_blocked_joint(self):
        """手臂顶着东西时喊停：0.8 s 后不再顶着。"""
        await self.c.run(1, "move_joints", REST)
        self.core.servo_stuck(1, 2)
        c = await self.c.invoke(1, "move_joints", dict(REST, s3=90.0, speed=60.0))
        await asyncio.sleep(0.6)
        await self.c.stop_all("agent")
        self.assertEqual((await asyncio.wait_for(c.done, 2))["status"], "aborted")
        await asyncio.sleep(1.1)
        self.core.servo_stuck(1, 2, False)
        await asyncio.sleep(0.3)
        self.assertAlmostEqual((await self.c.read(1, ["q_s3"]))["q_s3"], 20.0, delta=0.1)

    async def test_gripper_that_did_not_move(self):
        """夹爪转不动：张开不能报“完成”（会以为东西已经放下），合拢也不能说“没夹到东西”。"""
        self.core.place_object(4)
        await self.c.run(4, "open", {"width": 20.0, "speed": 40.0})
        self.core.servo_stuck(4, 0)
        ack, done = await self.c.run(4, "open", {"width": 50.0, "speed": 40.0})
        self.assertEqual((done["status"], done["code"]), ("failed", F.E_TIMEOUT))
        self.assertIn("没张开到位", done["result"]["detail"])
        self.assertAlmostEqual((await self.c.read(4, ["opening"]))["opening"], 20.0, delta=0.1)
        ack, done = await self.c.run(4, "close_to_force", {"force": 5.0, "speed": 40.0})
        self.assertEqual((done["status"], done["code"]), ("failed", F.E_TIMEOUT))
        self.assertIn("没合拢到位", done["result"]["detail"])
        self.core.servo_stuck(4, 0, False)
        ack, done = await self.c.run(4, "open", {"width": 50.0, "speed": 40.0})
        self.assertEqual(done["status"], "done")

    async def test_lost_wheel_while_driving_cuts_power(self):
        """行进中一只轮舵机掉线：它收不到停的命令，会按最后的速度一直转，所以切掉腰口的电。reset 后恢复。"""
        c = await self.c.invoke(3, "move_relative", {"dx": 0.0, "dy": 900.0, "dyaw": 0.0, "speed": 100.0, "yaw_rate": 30.0})
        await asyncio.sleep(0.5)
        self.core.servo_dead(3, 1)
        d = await asyncio.wait_for(c.done, 2)
        self.assertEqual((d["status"], d["code"]), ("failed", F.E_BUS))
        e = await self.wait_event("servo_lost")
        self.assertEqual((e["data"]["servo"], e["data"]["joint"], e["data"]["power_off"]), (12, "w2", True))
        p = await self.port(3)
        self.assertEqual((p["state"], p["detail"]), ("fault", "舵机 12（w2）没有应答，已断电"))
        self.core.servo_dead(3, 1, False)
        await self.c.port_ctrl("reset", port=3)
        await self.ready(3)
        ack, done = await self.c.run(3, "move_relative", {"dx": 0.0, "dy": 50.0, "dyaw": 0.0, "speed": 100.0, "yaw_rate": 30.0})
        self.assertEqual(done["status"], "done")

    async def test_lost_wheel_while_parked_keeps_brakes(self):
        """停着时一只轮舵机掉线：不断电（断电后轮子会自由滚动，坡上会溜车），只是不让再动。"""
        self.core.servo_dead(3, 1)
        e = await self.wait_event("servo_lost")
        self.assertFalse(e["data"]["power_off"])
        self.assertEqual((await self.port(3))["state"], "ready")
        c = await self.c.invoke(3, "move_relative", {"dx": 0.0, "dy": 50.0, "dyaw": 0.0, "speed": 100.0, "yaw_rate": 30.0})
        self.assertEqual((c.ack["status"], c.ack["code"]), ("rejected", F.E_BUS))

    async def test_supply_dip_keeps_the_sagged_pose(self):
        """一条臂的 12 V 跌一下，五只舵机一起重启，手臂垂下一截：要停在垂下的地方，不能弹回原来的姿势。
        0.1 s 就回来的还没算失联，0.4 s 的已经算了，都不能弹。"""
        low = {0: 25.0, 1: -6.0, 2: 40.0, 3: -12.0, 4: 0.0}
        for gap in (0.1, 0.4):
            ack, done = await self.c.run(1, "move_joints", dict(REST, s1=40.0, s3=60.0))
            self.assertEqual(done["status"], "done")
            self.events.clear()
            for k in low:
                self.core.servo_dead(1, k)
            await asyncio.sleep(gap)
            self.sag(low)
            await asyncio.sleep(1.3)
            v = await self.c.read(1, [f"q_s{k + 1}" for k in low])
            for k, deg in low.items():
                self.assertAlmostEqual(v[f"q_s{k + 1}"], deg, delta=0.1, msg=f"断 {gap} s，s{k + 1}")
            seen = [e["event"] for e in self.events]
            self.assertEqual(seen.count("servo_lost"), seen.count("servo_back"))
            self.assertEqual((await self.port(1)).get("detail", ""), "")

    async def test_stop_while_servos_come_back(self):
        """菊花链中间的插头松了：后三只一起断电、垂下。刚又开始应答、还没算恢复时喊停，也不能把手臂拉回旧角度。"""
        low = {2: 0.0, 3: 0.0, 4: 0.0}
        await self.c.run(1, "move_joints", dict(REST, s1=20.0, s3=60.0, s4=-40.0, s5=50.0))
        for k in low:
            self.core.servo_dead(1, k)
        for _ in range(100):
            if sum(e.get("event") == "servo_lost" for e in self.events) == 3:
                break
            await asyncio.sleep(0.02)
        self.sag(low)
        await asyncio.sleep(0.15)
        await self.c.stop_all("agent")
        for _ in range(100):
            if sum(e.get("event") == "servo_back" for e in self.events) == 3:
                break
            await asyncio.sleep(0.02)
        v = await self.c.read(1, ["q_s1", "q_s3", "q_s4", "q_s5"])
        for q, want in {"q_s1": 20.0, "q_s3": 0.0, "q_s4": 0.0, "q_s5": 0.0}.items():
            self.assertAlmostEqual(v[q], want, delta=0.1, msg=q)
        ack, done = await self.c.run(1, "move_joints", REST)
        self.assertEqual(done["status"], "done")

    async def test_look_after_relax(self):
        """头放松后垂下来了：下一次转头先在现在的位置上力，再走到目标。"""
        await self.c.run(0, "look", {"yaw": 0.0, "pitch": 10.0, "speed": 120.0})
        ack, done = await self.c.run(0, "relax", {}, caller="human")
        self.assertEqual(done["status"], "done")
        self.core.servo_at(0, 1, -10.0)
        await asyncio.sleep(0.1)
        ack, done = await self.c.run(0, "look", {"yaw": 20.0, "pitch": 5.0, "speed": 120.0})
        self.assertEqual(done["status"], "done")
        v = await self.c.read(0, ["yaw", "pitch"])
        self.assertAlmostEqual(v["yaw"], 20.0, delta=0.1)
        self.assertAlmostEqual(v["pitch"], 5.0, delta=0.1)

    async def test_loose_data_wire_keeps_the_grip(self):
        """夹着东西时只是数据线断了一会儿（舵机没断电）：恢复后还夹着，不松劲。"""
        self.core.place_object(4, width=30.0, stiff=4.0, mass_g=50.0)
        ack, done = await self.c.run(4, "close_to_force", {"force": 8.0, "speed": 30.0})
        self.assertTrue(done["result"]["holding"])
        f0 = (await self.c.read(4, ["grip_force"]))["grip_force"]
        self.core.servo_dead(4, 0)
        await self.wait_event("servo_lost")
        self.core.servo_dead(4, 0, False)
        await self.wait_event("servo_back")
        await asyncio.sleep(0.3)
        v = await self.c.read(4, ["grip_force", "holding"])
        self.assertTrue(v["holding"])
        self.assertAlmostEqual(v["grip_force"], f0, delta=0.5)

    async def test_dead_servo_at_resume_cuts_only_that_port(self):
        """急停恢复时有舵机不应答：不知道手臂在哪、轮子听不听话，就不上力，只把这个口断电；其余口照常恢复。"""
        self.core.set_estop(True)
        await self.wait_event("estop_pressed")
        self.core.servo_dead(1, 2)
        self.core.servo_dead(3, 1)
        self.core.set_estop(False)
        await self.wait_event("estop_released")
        await self.resume()
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual((ports[1]["state"], ports[1]["detail"]), ("fault", "舵机 3（s3）没有应答，已断电"))
        self.assertEqual((ports[3]["state"], ports[3]["detail"]), ("fault", "舵机 12（w2）没有应答，已断电"))
        self.assertTrue(self.power_is_off(1) and self.power_is_off(3))
        cut = {e["port"]: e["data"] for e in self.events if e.get("event") == "servo_lost" and e["data"]["power_off"]}
        self.assertEqual({p: (d["joint"], d["cause"]) for p, d in cut.items()}, {1: ("s3", "no_reply"), 3: ("w2", "no_reply")})
        self.assertEqual([ports[p]["state"] for p in (0, 2, 5)], ["ready"] * 3)
        ack, done = await self.c.run(2, "move_joints", REST)
        self.assertEqual(done["status"], "done")
        self.core.servo_dead(1, 2, False)
        self.core.servo_dead(3, 1, False)
        for port in (1, 3):
            await self.c.port_ctrl("reset", port=port)
            await self.ready(port)
        await self.ready(4)

    async def test_repaired_servo_at_resume(self):
        """舵机坏了，按急停、修好、再恢复：不再显示“没有应答”，能接着用。"""
        self.core.servo_dead(1, 2)
        await self.wait_event("servo_lost")
        self.core.set_estop(True)
        await self.wait_event("estop_pressed")
        self.core.servo_dead(1, 2, False)
        self.core.set_estop(False)
        await self.wait_event("estop_released")
        await self.resume()
        await self.wait_event("servo_back")
        p = await self.port(1)
        self.assertEqual((p["state"], p.get("detail", "")), ("ready", ""))
        ack, done = await self.c.run(1, "move_joints", REST)
        self.assertEqual(done["status"], "done")

    async def test_dead_servo_after_battery_stop(self):
        """低电停机不断 12 V：恢复时有舵机不应答，口不切电，但不许动，等它回来。"""
        self.core.set_vbat(8.8)
        await self.wait_event("safe_stop")
        self.core.servo_dead(1, 2)
        await self.wait_event("servo_lost")
        self.core.set_vbat(12.0)
        await asyncio.sleep(0.1)
        await self.resume()
        p = await self.port(1)
        self.assertEqual((p["state"], p["detail"]), ("ready", "舵机 3（s3）没有应答"))
        c = await self.c.invoke(1, "move_joints", REST)
        self.assertEqual((c.ack["status"], c.ack["code"]), ("rejected", F.E_BUS))
        self.core.servo_dead(1, 2, False)
        await self.wait_event("servo_back")
        ack, done = await self.c.run(1, "move_joints", REST)
        self.assertEqual(done["status"], "done")

    async def test_no_battery_reading_blocks_resume(self):
        """曾经有电压、后来读数掉到 0（采样线断了）：停机，而且不许恢复。"""
        await asyncio.sleep(0.05)
        self.core.set_vbat(0.0)
        await self.wait_event("safe_stop")
        with self.assertRaises(CoreError) as cm:
            await self.resume()
        self.assertEqual(cm.exception.code, F.E_SAFE_STOP)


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

    async def test_power_current_15a_derate_and_25a_cap(self):
        """POWER-001 模拟器对齐：15 A/5 s 热降速（50% 速度 + 13 A 滞回解除）与 25 A 峰值立即保护停及 < 20 A 恢复门禁。"""
        async def step(n):
            for k in range(n):
                now = time.monotonic()
                self.core.last_rx = now
                self.core.tick(0.01, now=now)
                if (k + 1) % 50 == 0:
                    await asyncio.sleep(0)

        self.events.clear()
        self.core.set_ina219(True, 11800, 18000)
        await step(90)                                       # 0.9 s 瞬态不误报
        self.assertFalse(self.core.power_derated)
        self.assertEqual(self.core.safe_stop, set())

        # 先回落到正常电流清零持续计时器，再验证完整 5.0 s 稳态门槛
        self.core.set_ina219(True, 11800, 4000)
        await step(2)

        self.core.set_ina219(True, 11800, 15000)
        await step(450)                                      # 4.5 s < 5.0 s 尚未触发
        self.assertFalse(self.core.power_derated)
        await step(60)                                       # >= 5.1 s 持续 >= 15 A -> 热降速
        self.assertTrue(self.core.power_derated)
        self.assertEqual(self.core.safe_stop, set())
        c_der = (await self.c.list_ports())["core"]
        self.assertTrue(c_der.get("power_derated"))
        self.assertEqual(c_der.get("ibat_ma"), 15000)
        await self.wait_event("power_thermal_warn")

        # 热降速下底盘指令 120 mm/s（ttl_max 钳至 500 ms，400 ms 内稳定匀速）应被限制到 60 mm/s
        await self.c.invoke(3, "set_velocity", {"vx": 120.0, "vy": 0.0, "wz": 0.0, "accel": 400.0, "ttl_ms": 500})
        await step(40)
        self.assertAlmostEqual(self.core.module_at(3).v[0], 60.0, delta=2.0)

        # 滞回：14 A 保持降速，13 A 解除
        self.core.set_ina219(True, 11800, 14000)
        await step(100)
        self.assertTrue(self.core.power_derated)
        self.core.set_ina219(True, 11800, 13000)
        await step(1)
        self.assertFalse(self.core.power_derated)
        await self.wait_event("power_thermal_clear")

        # 25 A 峰值立即进 safe_stop(overcurrent)
        self.core.set_ina219(True, 10200, 25000)
        await step(1)
        self.assertIn("overcurrent", self.core.safe_stop)
        await self.wait_event("overcurrent")
        with self.assertRaises(CoreError) as cm:
            await self.c.port_ctrl("resume")
        self.assertEqual(cm.exception.code, F.E_SAFE_STOP)

        self.core.set_ina219(True, 11800, 4000)
        await self.resume()
        self.assertEqual(self.core.safe_stop, set())


if __name__ == "__main__":
    unittest.main()
