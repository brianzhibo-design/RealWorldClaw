"""避障、踩空、碰撞和安全停机：同一套用例，模拟核心和真固件（core_host）各跑一遍。

世界坐标：x 朝右、y 朝前（mm）；底盘连防撞圈的外形是八边形，前后左右各 225 mm。
"""
import asyncio
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import test_firmware as tf  # noqa: E402
import test_sim as ts  # noqa: E402
from rwc_h1a.core_client import CoreError  # noqa: E402
from rwc_h1a.proto import frame as F  # noqa: E402

SEEN, TOUCH, OVERHEAD = 1, 2, 4
FRONT = 225.0


class GuardCases:
    async def go(self, dx=0.0, dy=0.0, dyaw=0.0, speed=170.0, caller="agent"):
        return (await self.c.run(3, "move_relative", {"dx": dx, "dy": dy, "dyaw": dyaw, "speed": speed, "yaw_rate": 60.0}, caller))[1]

    async def refused(self, code, **kw):
        with self.assertRaises(CoreError) as cm:
            d = await self.go(**kw)
            raise CoreError(d["code"], d.get("detail") or d["result"].get("detail", ""))   # 当场拒绝的没有 result
        self.assertEqual(cm.exception.code, code, cm.exception)
        return str(cm.exception)

    async def settle(self):
        await asyncio.sleep(0.6)
        return self.core.base_pose()

    async def until(self, cond, timeout=3.0):
        for _ in range(int(timeout / 0.02)):
            if cond():
                return
            await asyncio.sleep(0.02)
        self.fail("等的状态没出现")

    # ---------------- 测距
    async def test_agent_stops_before_a_wall(self):
        self.core.thing(0, 600, 100)                                  # 离防撞圈 275 mm
        d = await self.go(dy=600)
        self.assertEqual((d["status"], d["code"]), ("failed", F.E_BLOCKED))
        self.assertIn("前面", d["result"]["detail"])
        self.assertIn("已走", d["result"]["detail"])
        x, y, _ = await self.settle()
        self.assertGreaterEqual(500 - FRONT - y, 25)                  # 没碰到，离它至少 25 mm
        self.assertLessEqual(500 - FRONT - y, 60)
        await self.refused(F.E_BLOCKED, dy=100)
        self.assertEqual((await self.go(dy=-100))["status"], "done")  # 往回走不受影响

    async def test_sudden_obstacle(self):
        """全速时前面 100 mm 处突然冒出东西：碰到之前停住。"""
        t = asyncio.ensure_future(self.go(dy=600))
        await asyncio.sleep(1.5)
        y = self.core.base_pose()[1]
        self.core.thing(0, y + FRONT + 100 + 50, 50)
        self.assertEqual((await t)["code"], F.E_BLOCKED)
        self.assertGreater(y + 100 - (await self.settle())[1], 20)
        self.assertFalse([e for e in self.events if e.get("event") == "bump"])

    async def test_moves_on_when_the_way_clears(self):
        self.core.thing(0, 500, 100)
        t = asyncio.ensure_future(self.go(dy=300))
        await asyncio.sleep(3.5)
        self.core.clear_world()
        self.assertEqual((await t)["status"], "done")
        self.assertAlmostEqual((await self.settle())[1], 300, delta=3)

    # ---------------- 碰撞：黑的、玻璃的，测距看不见
    async def test_unseen_obstacle_trips_the_bumper(self):
        self.core.thing(0, 500, 100, TOUCH)
        d = await self.go(dy=400)
        self.assertEqual((d["status"], d["code"]), ("failed", F.E_BLOCKED))
        self.assertIn("碰到东西", d["result"]["detail"])
        e = await self.wait_event("bump")
        self.assertEqual((e["port"], e["severity"]), (3, "critical"))
        self.assertLess((await self.settle())[1] - (400 - FRONT), 25)      # 压进去不超过防撞圈行程
        await self.refused(F.E_BLOCKED, dy=50)
        await self.refused(F.E_BLOCKED, dyaw=45)

    async def test_unseen_obstacle_on_the_diagonal(self):
        """斜着开时轮子刹得最慢，也要停在防撞圈的行程里。"""
        c = 230 + 245 + 100                                           # 圆心在 45° 方向，离防撞圈 230 mm
        self.core.thing(c * math.sqrt(0.5), c * math.sqrt(0.5), 100, TOUCH)
        d = await self.go(dx=300, dy=300)
        self.assertEqual((d["status"], d["code"]), ("failed", F.E_BLOCKED))
        await self.wait_event("bump")
        x, y, _ = await self.settle()
        self.assertLess(math.hypot(x, y) - 230, 25)

    # ---------------- 踩空
    async def test_table_edge(self):
        self.core.drop(0, 1, 500)
        d = await self.go(dy=600)
        self.assertEqual((d["status"], d["code"]), ("failed", F.E_BLOCKED))
        self.assertIn("没有地面", d["result"]["detail"])
        await self.wait_event("edge")
        wheel = (await self.settle())[1] + 194 * math.sin(math.pi / 4)
        self.assertLess(wheel, 490)                                   # 轮子着地点离边还有 10 mm 以上
        await self.refused(F.E_BLOCKED, dy=50)
        self.assertEqual((await self.go(dy=-200))["status"], "done")

    async def test_lifted_needs_bench_mode(self):
        self.core.drop(0, 0, -1)                                      # 哪里都没有地面：架起来了
        self.assertIn("抬起来", await self.refused(F.E_BLOCKED, dy=50))
        n = len(self.events)
        t = asyncio.ensure_future(self.c.port_ctrl("bench", seconds=30.0))
        await self.until(lambda: t.done() or any(e.get("event") == "confirm_requested" for e in self.events[n:]))
        self.core.press_confirm()
        self.assertEqual((await t)["code"], F.OK)
        self.assertEqual((await self.go(dy=50))["status"], "done")
        await self.c.port_ctrl("bench", seconds=0.0)                  # 关掉不用按键
        await self.refused(F.E_BLOCKED, dy=-50)

    # ---------------- 感知系统自己坏了
    async def test_ring_lost_while_driving(self):
        t = asyncio.ensure_future(self.go(dy=600))
        await asyncio.sleep(1.2)
        self.core.ring_set(alive=False)
        y = self.core.base_pose()[1]
        d = await t
        self.assertEqual((d["status"], d["code"]), ("failed", F.E_NOT_READY))
        await self.wait_event("guard_lost")
        self.assertLess((await self.settle())[1] - y, 80)             # 0.2 s 判定 + 刹车
        await self.refused(F.E_NOT_READY, dy=50)
        self.assertEqual((await self.c.read(3, ["guard"]))["guard"], "fault")

    async def test_broken_edge_sensor_stops_driving(self):
        self.core.ring_set(status=0x1D, fault=3)
        await asyncio.sleep(0.1)
        self.assertIn("第 3 只边沿传感器", await self.refused(F.E_NOT_READY, dy=50))

    async def test_without_ranging_slower(self):
        """测距坏了、整套没装：还能开，但分别限到 100、60 mm/s。"""
        async def top():
            t = asyncio.ensure_future(self.go(dy=250))
            best = 0.0
            while not t.done():
                best = max(best, abs((await self.c.read(3, ["vy"]))["vy"]))
                await asyncio.sleep(0.05)
            self.assertEqual((await t)["status"], "done")
            return best
        self.core.ring_set(status=0x17)
        await asyncio.sleep(0.1)
        v = await self.c.read(3, ["guard", "free_f"])
        self.assertEqual((v["guard"], v["free_f"]), ("limited", None))
        self.assertAlmostEqual(await top(), 100, delta=6)
        self.core.detach(3)
        self.core.attach(3, "base-h1a", guard=False)
        await asyncio.sleep(0.2)
        self.assertEqual((await self.c.read(3, ["guard"]))["guard"], "none")
        self.assertAlmostEqual(await top(), 60, delta=5)

    # ---------------- 轮子
    async def test_stuck_wheels_are_not_a_finished_move(self):
        """轮子没转：不能按指令说“走完了”。"""
        for k in range(4):
            self.core.servo_stuck(3, k)
        d = await self.go(dy=300)
        self.assertEqual((d["status"], d["code"]), ("failed", F.E_BLOCKED))
        self.assertIn("转不动", d["result"]["detail"])
        await self.wait_event("base_blocked")
        self.assertLess(abs((await self.c.read(3, ["odom_y"]))["odom_y"]), 2)

    # ---------------- 手臂碰到东西，底盘一起停
    async def test_arm_contact_stops_the_base(self):
        await self.c.run(1, "move_joints", ts.REST)
        t = asyncio.ensure_future(self.go(dy=600))
        await asyncio.sleep(1.0)
        self.core.servo_stuck(1, 2)
        ack, arm = await self.c.run(1, "move_joints", dict(ts.REST, s3=70.0))
        self.assertEqual((arm["status"], arm["code"]), ("failed", F.E_BLOCKED))
        d = await t
        self.assertEqual((d["status"], d["code"]), ("failed", F.E_BLOCKED))
        self.assertIn("右臂 s3", d["result"]["detail"])

    # ---------------- 急停的两条路
    async def press(self, fault=""):
        self.core.set_estop(True, fault)
        await self.wait_event("estop_pressed")

    async def release(self):
        self.core.set_estop(False)
        await self.wait_event("estop_released")

    async def fault_text(self):
        return (await self.c.list_ports())["core"].get("estop_fault", "")

    async def test_estop_rail_not_cut(self):
        """按下以后 12 V 没断：仍然停，记故障；正常地按一次、旋开一次才许恢复。"""
        await self.press("rail")
        e = await self.wait_event("estop_fault", 4.5)
        self.assertEqual(e["severity"], "critical")
        self.assertIn("12 V", await self.fault_text())
        await self.release()
        with self.assertRaises(CoreError) as cm:
            await self.c.port_ctrl("resume")
        self.assertIn("检修", str(cm.exception))
        self.events.clear()
        await self.press()
        await asyncio.sleep(0.1)
        await self.release()
        self.assertEqual(await self.fault_text(), "")
        self.assertEqual((await self.resume())["code"], F.OK)

    async def test_estop_line_not_opened(self):
        """检测线粘住了：12 V 一没就停，并记故障。"""
        await self.press("line")
        await self.wait_event("estop_fault")
        self.assertIn("estop", self.core.safe_stop)
        self.assertIn("检测线", await self.fault_text())

    async def test_good_estop_reports_no_fault(self):
        await self.press()
        await asyncio.sleep(3.3)
        self.assertEqual(await self.fault_text(), "")
        self.assertFalse([e for e in self.events if e.get("event") == "estop_fault"])

    # ---------------- 低电：先收臂，后断力
    async def test_battery_folds_the_arms_first(self):
        d = (await self.c.run(1, "move_joints", {"s1": 70.0, "s2": -10.0, "s3": 40.0, "s4": -20.0, "s5": 0.0, "speed": 90.0, "duration_ms": 0}))[1]
        self.assertEqual(d["status"], "done", d)
        self.core.set_vbat(9.3)
        await self.wait_event("safe_stop")
        await asyncio.sleep(0.5)
        self.assertGreater((await self.c.read(1, ["q_s1"]))["q_s1"], 10)   # 没有一下子掉下来
        await asyncio.sleep(3.5)
        v = await self.c.read(1, ["q_s1", "q_s3"])
        self.assertAlmostEqual(v["q_s1"], 0, delta=3)
        self.assertAlmostEqual(v["q_s3"], 0, delta=3)

    def arm_powered(self):
        """右臂舵机带不带力：固件读舵机的力矩开关，模拟器看模块。"""
        if hasattr(self.core, "servo_reg"):
            return bool(self.core.servo_reg(1, 0, 0x28) & 0xFF)
        return self.core.ports[1].module.torque

    async def test_broken_voltage_wire_folds_too(self):
        """电压采样线断了（读到 0）：板子还活着就是有电，也要先收臂；真的跌穿 9.0 V 才立刻断力。"""
        for vbat, held in ((0.0, True), (8.5, False)):
            d = (await self.c.run(1, "move_joints", {"s1": 70.0, "s2": -10.0, "s3": 40.0, "s4": -20.0, "s5": 0.0, "speed": 90.0, "duration_ms": 0}))[1]
            self.assertEqual(d["status"], "done", d)
            self.core.set_vbat(vbat)
            await self.wait_event("safe_stop")
            await asyncio.sleep(0.5)
            self.assertEqual(self.arm_powered(), held, vbat)
            await asyncio.sleep(3.5)
            self.assertFalse(self.arm_powered())
            if held:
                self.assertAlmostEqual((await self.c.read(1, ["q_s1"]))["q_s1"], 0, delta=3)
            self.core.set_vbat(12.0)
            await asyncio.sleep(0.1)
            await self.resume()
            self.events.clear()


class TestGuard(GuardCases, ts.SimCase):
    pass


class FwGuard(GuardCases, tf.FwCase):
    async def test_ring_boot_and_reload_after_estop(self):
        """急停会断掉感知板的 5 V：恢复以后要等它重新启动，这期间不许开车。"""
        self.core.ring_set(boot=1.5)
        self.core.set_estop(True)
        await self.wait_event("estop_pressed")
        await asyncio.sleep(0.1)
        self.core.set_estop(False)
        await self.wait_event("estop_released")
        await self.resume()
        self.assertIn("还在启动", await self.refused(F.E_NOT_READY, dy=50))
        await asyncio.sleep(1.8)
        self.assertEqual((await self.go(dy=50))["status"], "done")

    async def test_fast_tilt_stops_but_braking_does_not(self):
        await self.go(dy=300)
        self.assertFalse([e for e in self.events if "tilt" in str(e.get("event"))])
        t = asyncio.ensure_future(self.go(dy=300))
        await asyncio.sleep(0.6)
        self.core.set_tilt(10.0)
        self.assertNotEqual((await t)["status"], "done")


if __name__ == "__main__":
    unittest.main()
