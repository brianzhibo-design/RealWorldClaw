"""核心固件（C++）在电脑上跑，上位机的协议客户端直接连它：模拟器那套行为用例原样再跑一遍，再加固件特有的硬件保护用例。

先编译：sh firmware/h-core/build.sh（生成 firmware/h-core/build-host/core_host）
再跑：python3 -I tests/test_firmware.py
"""
import asyncio
import os
import socket
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import test_sim as ts  # noqa: E402
from rwc_h1a import ident  # noqa: E402
from rwc_h1a.core_client import CoreClient, CoreError, open_tcp  # noqa: E402
from rwc_h1a.manifest import Registry, default_dir  # noqa: E402
from rwc_h1a.proto import frame as F  # noqa: E402

BIN = os.path.join(ROOT, "firmware", "h-core", "build-host", "core_host")
LAYOUT = {0: "head-h1a", 1: "arm-h1a", 2: "arm-h1a", 3: "base-h1a", 4: "hand-p1", 5: "hand-p1"}
SERVOS = {"head-h1a": [7, 8], "arm-h1a": [1, 2, 3, 4, 5], "base-h1a": [11, 12, 13, 14], "hand-p1": [6]}
SAFE = {1: "host_timeout", 2: "estop", 4: "battery", 8: "overcurrent"}
REG = Registry.load_dir(default_dir())


def bus_of(port):
    return port if port < 4 else {4: 1, 5: 2}[port]


class FwCore:
    """和 SimCore 一样的“动手”接口（插拔、急停、按键、放物体、加热），背后是跑着真固件的 core_host。"""

    def __init__(self, layout=None, calibrated=True):
        if not os.path.exists(BIN):
            raise unittest.SkipTest("没有 build-host/core_host：先跑 sh firmware/h-core/build.sh")
        self.p = subprocess.Popen([BIN], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        head = self.p.stdout.readline().split()
        if len(head) != 3 or head[0] != "RWC-FW-HOST":
            raise RuntimeError(f"core_host 没起来：{head}")
        self.frame_port, ctl = int(head[1]), int(head[2])
        self.ctl = socket.create_connection(("127.0.0.1", ctl), timeout=5)
        self.rf = self.ctl.makefile("r", encoding="utf-8")
        self.calibrated = calibrated
        self.grip_cap = 150                     # 标定区里这只夹爪的力矩上限（0.1 %）
        self.keys = {}
        for pid, key in (layout or LAYOUT).items():
            self.attach(pid, key, wait=False)
        self.wait_settled()

    # ------------------------------------------------------------ 控制口
    def cmd(self, line):
        self.ctl.sendall((line + "\n").encode())
        r = self.rf.readline().strip()
        if r == "err":
            raise RuntimeError(f"控制命令失败：{line}")
        return r

    def state(self):
        kv = dict(x.split("=", 1) for x in self.cmd("state").split())
        return {"safe": int(kv["safe"]), "hello": kv["hello"] == "1", "ferr": int(kv["ferr"]), "led": int(kv["led"]),
                "ports": kv["ports"].split(","), "out": kv["out"]}

    def wait_settled(self, timeout=3.0):
        t = time.monotonic() + timeout
        last = None
        while time.monotonic() < t:
            st = self.state()["ports"]
            busy = any(s == "powering" for s in st) or any(
                self.keys.get(p) and st[p] == "empty" and (p < 4 or st[{4: 1, 5: 2}[p]] == "ready") for p in range(6))
            if not busy and st == last:
                return st
            last = st
            time.sleep(0.06)
        return last

    # ------------------------------------------------------------ 和 SimCore 同名的“动手”接口
    def attach(self, pid, key, tamper_digest=False, wait=True, guard=True):
        m = REG.by_key[key]
        rec = bytearray(ident.build_record(m, serial=100 + pid, guard=guard))
        if tamper_digest:
            rec[0x30] ^= 0xFF
            rec[0x5E:0x60] = ident.crc16_ccitt_false(bytes(rec[:0x5E])).to_bytes(2, "little")
        cal = (ident.build_calib(2.28e-5, -1200, (2048,) * 5, self.grip_cap)
               if (key == "hand-p1" and self.calibrated) else bytes(32))
        self.keys[pid] = key
        self.cmd(f"attach {pid} {key} {(bytes(rec) + cal).hex()}")
        if wait:
            time.sleep(0.12)
            self.wait_settled()

    def detach(self, pid):
        self.keys.pop(pid, None)
        self.cmd(f"detach {pid}")
        time.sleep(0.05)

    def press_confirm(self):
        self.cmd("confirm")

    def long_press_confirm(self):
        self.cmd("long_press")

    def set_estop(self, pressed, fault=""):
        self.cmd(f"estop {1 if pressed else 0} {fault}".strip())

    def thing(self, x, y, r, kind=3):
        self.cmd(f"thing {x} {y} {r} {kind}")

    def drop(self, nx, ny, c):
        self.cmd(f"drop {nx} {ny} {c}")

    def clear_world(self):
        self.cmd("clear")

    def base_pose(self):
        return tuple(float(x) for x in self.cmd("pose").split())

    def ring_set(self, alive=True, status=0x1F, fault=0, boot=0.0):
        self.cmd(f"ring {1 if alive else 0} {status} {fault} {boot}")

    def press_teach(self, pid, down=True):
        self.cmd(f"teach {pid} {1 if down else 0}")

    def place_object(self, pid, **obj):
        if obj:
            self.cmd(f"object {pid} {obj.get('width', 30.0)} {obj.get('stiff', 4.0)}")
        else:
            self.cmd(f"object {pid} none")

    def set_tilt(self, deg, direction=0.0):
        self.cmd(f"tilt {deg} {direction}")

    def heat(self, pid, idx, temp):
        self.cmd(f"heat {bus_of(pid)} {SERVOS[self.keys[pid]][idx]} {temp}")

    def servo_dead(self, pid, idx, dead=True):
        self.cmd(f"servodead {bus_of(pid)} {SERVOS[self.keys[pid]][idx]} {1 if dead else 0}")

    def servo_stuck(self, pid, idx, stuck=True):
        self.cmd(f"servostuck {bus_of(pid)} {SERVOS[self.keys[pid]][idx]} {1 if stuck else 0}")

    def servo_pos(self, pid, idx, steps):
        """把舵机的实际位置掰到某一步（断力时手臂垂下、被人掰动）。"""
        self.cmd(f"servopos {bus_of(pid)} {SERVOS[self.keys[pid]][idx]} {steps}")

    def servo_at(self, pid, idx, deg):
        s = REG.by_key[self.keys[pid]].x_h["servos"][idx]
        sign = s.get("sign") or s["sign_left" if pid == 2 else "sign_right"]
        self.servo_pos(pid, idx, 2048 + round(sign * deg * 4096 / 360))

    def servo_reboot(self, pid, idx):
        """舵机自己重启：内存回到出厂值，力矩关。"""
        self.cmd(f"servoreset {bus_of(pid)} {SERVOS[self.keys[pid]][idx]}")

    def set_vbat(self, v):
        self.cmd(f"vbat {v}")

    def nau_dead(self, pid, dead=True):
        self.cmd(f"nau {pid} {1 if dead else 0}")

    def efuse(self, pid, on=True):
        self.cmd(f"efuse {pid} {1 if on else 0}")

    def servo_reg(self, pid, idx, reg, eeprom=False):
        return int(self.cmd(f"{'eeprom' if eeprom else 'reg'} {bus_of(pid)} {SERVOS[self.keys[pid]][idx]} {reg}"))

    @property
    def safe_stop(self):
        b = self.state()["safe"]
        return {n for bit, n in SAFE.items() if b & bit}

    def close(self):
        try:
            self.cmd("quit")
        except Exception:
            pass
        try:
            self.p.wait(3)
        except subprocess.TimeoutExpired:
            self.p.kill()
        self.ctl.close()
        self.rf.close()
        err = self.p.stderr.read()
        self.p.stdout.close()
        self.p.stderr.close()
        if "runtime error" in err or "AddressSanitizer" in err:      # 检查器报了内存或未定义行为
            raise AssertionError("固件运行时检查器报错：\n" + err[-3000:])


class FwCase(ts.SimCase):
    calibrated = True

    async def asyncSetUp(self):
        loop = asyncio.get_running_loop()
        loop.slow_callback_duration = 2.0          # “动手”接口是同步的（插拔要等核心板识别完），不算慢回调
        self.core = await loop.run_in_executor(None, lambda: FwCore(calibrated=self.calibrated))
        r, w = await open_tcp("127.0.0.1", self.core.frame_port)
        self.c = CoreClient(r, w)
        self.events = []
        self.c.on_event(self.events.append)
        await self.c.start()

    async def asyncTearDown(self):
        await self.c.close()
        jumps = self.core.cmd("jumps")
        self.core.close()
        self.assertEqual(jumps, "0", "有舵机一上力就猛甩（目标离实际位置超过 5°）")


# ------------------------------------------------------------------ 模拟器的用例，原样对固件再跑一遍
class FwBasics(FwCase, ts.TestBasics):
    pass


class FwServoFaults(FwCase, ts.TestServoFaults):
    def power_is_off(self, pid):
        return self.core.cmd(f"pwr {pid}") == "0"


class FwSafety(FwCase, ts.TestSafety):
    async def test_wrong_port_and_unknown_module(self):
        """和模拟器一处不同：手插到肩口时，原来挂在臂上的手跟着臂一起离开，腕口显示 empty（模拟器显示 fault）。"""
        self.core.attach(1, "hand-p1")
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[1]["state"], "fault")
        self.assertIn("口位", ports[1]["detail"])
        self.assertEqual(ports[4]["state"], "empty")
        self.core.attach(1, "arm-h1a", tamper_digest=True)
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[1]["state"], "mismatch")
        self.core.attach(1, "arm-h1a")
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual((ports[1]["state"], ports[4]["state"]), ("ready", "ready"))


# ------------------------------------------------------------------ 固件特有：真硬件那一层的保护
class FwHardware(FwCase):
    async def test_gripper_torque_cap_written_and_locked(self):
        """夹爪舵机 EEPROM 最大力矩被写成 15.0 %（≈22 N），而且是解锁写、再锁上：断电重上电还在。"""
        self.assertEqual(self.core.servo_reg(4, 0, 0x10), 150)
        self.assertEqual(self.core.servo_reg(4, 0, 0x10, eeprom=True), 150)
        self.assertEqual(self.core.servo_reg(4, 0, 0x37) & 0xFF, 1)          # 写完重新上锁
        self.assertEqual(self.core.servo_reg(4, 0, 0x30), 150)               # 运行时力矩限制也跟上

    async def test_gripper_cap_from_calibration_only_lowers(self):
        """标定区里写了这只夹爪自己的上限：比默认低就用它；比默认高不放宽。"""
        for cap, want in ((100, 100), (400, 150), (0, 150)):
            self.core.grip_cap = cap
            self.core.detach(4)
            await asyncio.sleep(0.1)
            self.core.attach(4, "hand-p1")
            await asyncio.sleep(0.2)
            self.assertEqual(self.core.servo_reg(4, 0, 0x10, eeprom=True), want, cap)
            self.assertEqual(self.core.servo_reg(4, 0, 0x30), want, cap)
        self.core.grip_cap = 150

    async def test_stiff_object_force_never_exceeds_cap(self):
        self.core.place_object(4, width=30.0, stiff=60.0)                    # 很硬的东西
        await self.c.run(4, "open", {"width": 50.0, "speed": 40.0})
        ack, done = await self.c.run(4, "close_to_force", {"force": 15.0, "speed": 30.0}, timeout=10)
        self.assertTrue(done["result"]["holding"])
        v = await self.c.read(4, ["grip_force"])
        self.assertLess(v["grip_force"], 22.5)

    async def test_estop_relaxes_and_host_timeout_holds(self):
        await self.c.run(1, "move_joints", {"s1": 30.0, "s2": -6.0, "s3": 20.0, "s4": 0.0, "s5": 0.0, "speed": 60.0,
                                            "duration_ms": 200.0})
        self.c._tasks[1].cancel()                                             # 上位机卡死：保持力矩停住
        await asyncio.sleep(1.3)
        self.assertIn("host_timeout", self.core.safe_stop)
        self.assertEqual(self.core.servo_reg(1, 0, 0x28), 1)
        self.assertEqual(self.core.state()["led"], 1)                          # 保护停止：灯环红（在重新握手清 S_HOST 前检查）
        await self.c._do_hello()
        self.core.set_estop(True)                                             # 急停：断力且硬件锁存立即撤防
        await self.wait_event("estop_pressed")
        self.assertEqual([self.core.servo_reg(1, k, 0x28) for k in range(5)], [0] * 5)
        self.assertEqual(self.core.cmd("pwr 1"), "0")
        self.core.set_estop(False)
        await self.wait_event("estop_released")
        self.assertEqual(self.core.cmd("pwr 1"), "0")                         # 松开急停后锁存保持撤防，直到人工 resume
        self.assertFalse(any(e.get("event") == "overcurrent" for e in self.events))
        await self.resume()
        self.assertEqual(self.core.cmd("pwr 1"), "3")
        self.assertEqual(self.core.servo_reg(1, 0, 0x28), 1)
        await asyncio.sleep(0.05)
        self.assertEqual(self.core.state()["led"], 2)                          # 恢复后：绿

    async def test_host_timeout_stops_moving_wheels(self):
        """A-01 回归：底盘行进中触发 1 s host_timeout，四轮 GOAL_SPEED (0x2E) 必须清零且 p.output 关闭。"""
        await self.c.invoke(3, "move_relative", {"dx": 0.0, "dy": 800.0, "dyaw": 0.0, "speed": 100.0, "yaw_rate": 30.0},
                            caller="human")
        for _ in range(50):
            if all(self.core.servo_reg(3, k, 0x2E) != 0 for k in range(4)):
                break
            await asyncio.sleep(0.02)
        self.assertTrue(all(self.core.servo_reg(3, k, 0x2E) != 0 for k in range(4)))
        self.assertEqual(self.core.state()["out"][3], "1")
        self.c._tasks[1].cancel()
        await asyncio.sleep(1.3)
        st = self.core.state()
        self.assertIn("host_timeout", self.core.safe_stop)
        self.assertEqual(st["out"], "000000")
        self.assertEqual([self.core.servo_reg(3, k, 0x2E) for k in range(4)], [0, 0, 0, 0])
        self.assertEqual([self.core.servo_reg(3, k, 0x28) & 0xFF for k in range(4)], [1, 1, 1, 1])
        self.assertEqual([self.core.servo_reg(3, k, 0x29) & 0xFF for k in range(4)], [73, 73, 73, 73])
        self.core.set_estop(True)                                              # 急停仍断力
        await asyncio.sleep(0.05)
        self.assertEqual([self.core.servo_reg(3, k, 0x28) & 0xFF for k in range(4)], [0, 0, 0, 0])
        self.assertEqual(self.core.state()["out"], "000000")

    async def test_host_timeout_after_estop_stays_relaxed(self):
        """A-01 边界：已在急停断力状态（p.output=false）时，随后触发 host_timeout 不得重新上力。"""
        self.core.set_estop(True)
        await self.wait_event("estop_pressed")
        self.assertEqual([self.core.servo_reg(1, k, 0x28) for k in range(5)], [0] * 5)
        self.assertEqual([self.core.servo_reg(3, k, 0x28) & 0xFF for k in range(4)], [0] * 4)
        self.c._tasks[1].cancel()
        await asyncio.sleep(1.3)
        self.assertEqual(self.core.safe_stop, {"estop", "host_timeout"})
        self.assertEqual(self.core.state()["out"], "000000")
        self.assertEqual([self.core.servo_reg(1, k, 0x28) for k in range(5)], [0] * 5)
        self.assertEqual([self.core.servo_reg(3, k, 0x28) & 0xFF for k in range(4)], [0] * 4)

    async def test_tilt_warning_then_stop(self):
        self.core.set_tilt(5.5)
        e = await self.wait_event("tilt_warning")                            # 5° 以上：提醒
        self.assertEqual(e["source"], "module")
        await asyncio.sleep(0.25)                                            # 5.5° 低于 6°：不触发 tilt_stop
        self.assertFalse(any(ev.get("event") == "tilt_stop" for ev in self.events))
        c = await self.c.invoke(3, "set_velocity", {"vx": 0.0, "vy": 80.0, "wz": 0.0, "accel": 400.0, "ttl_ms": 500.0},
                                caller="human")
        self.core.set_tilt(6.6)                                              # 清单 tilt_max = 6°：停车
        e = await self.wait_event("tilt_stop")
        self.assertEqual(e["data"]["property"], "tilt")
        self.assertEqual(e["data"]["limit"], 6.0)
        d = await asyncio.wait_for(c.done, 2)
        self.assertEqual(d["status"], "aborted")

    async def test_overcurrent_and_unplug(self):
        self.core.efuse(3, True)
        e = await self.wait_event("overcurrent")
        self.assertEqual(e["port"], 3)
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[3]["state"], "fault")
        self.core.detach(1)                                                    # 拔右臂：手跟着走
        await asyncio.sleep(0.3)
        gone = {e["port"] for e in self.events if e.get("event") == "port_detached"}
        self.assertTrue({1, 4} <= gone)

    async def test_long_press_starts_pairing(self):
        self.core.long_press_confirm()
        e = await self.wait_event("confirm_long_press", timeout=5)
        self.assertEqual(e["port"], -1)

    async def test_garbage_on_the_wire(self):
        self.c.writer.write(b"\x13\x37\x00\xff\xfe\x00" + bytes(300) + b"\x05\x05\x05\x00")
        await self.c.writer.drain()
        ports = await self.c.list_ports()                                       # 链路照常
        self.assertGreaterEqual(ports["core"]["frame_errors"], 1)

    async def test_wheel_mode_unlocks_and_faults_on_failure(self):
        """B-09：出厂 MODE=0 且 LOCK=1 的轮舵机须解锁写入 MODE=1、重锁并读回；写失败时底盘报 fault 且不上力。"""
        self.core.detach(3)
        await asyncio.sleep(0.12)
        self.core.cmd("wheelmode 0")
        self.core.attach(3, "base-h1a")
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[3]["state"], "ready")
        for k in range(4):
            self.assertEqual(self.core.servo_reg(3, k, 0x21) & 0xFF, 1)
            self.assertEqual(self.core.servo_reg(3, k, 0x21, eeprom=True) & 0xFF, 1)
            self.assertEqual(self.core.servo_reg(3, k, 0x37) & 0xFF, 1)
        self.core.detach(3)
        await asyncio.sleep(0.12)
        self.core.cmd("lockstuck 3 12 1")
        self.core.attach(3, "base-h1a")
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[3]["state"], "fault")
        self.assertIn("轮式模式", ports[3]["detail"])
        self.assertEqual([self.core.servo_reg(3, k, 0x28) & 0xFF for k in range(4)], [0] * 4)

    async def test_gripper_open_closing_requires_cap_ok_and_finray_caps_at_8n(self):
        """B-08 / B-12：未核实力矩上限时 open 禁止合拢（仍许张开）；软指固件侧 force_max=8 N 且 open 合拢停在 8 N。"""
        self.core.detach(4)
        await asyncio.sleep(0.1)
        self.core.cmd("lockstuck 1 6 1")
        self.core.attach(4, "hand-p1")
        await asyncio.sleep(0.15)
        self.assertEqual(self.core.servo_reg(4, 0, 0x10), 1000)
        ack, done = await self.c.run(4, "open", {"width": 40.0, "speed": 20.0})
        self.assertEqual((done["status"], done["code"]), ("failed", F.E_NOT_READY))
        ack, done = await self.c.run(4, "open", {"width": 56.0, "speed": 20.0})
        self.assertEqual(done["status"], "done")
        self.core.cmd("lockstuck 1 6 0")
        self.core.detach(4)
        await asyncio.sleep(0.1)
        self.core.attach(4, "hand-p1")
        await asyncio.sleep(0.15)
        ack, done = await self.c.run(4, "set_fingertip_kit", {"kit": "finray"}, caller="human")
        self.assertEqual(done["status"], "done")
        lims = {x["id"]: x for x in (await self.c.limits(4))["limits"]}
        self.assertEqual(lims["force_max"]["max"], 8.0)
        ack, done = await self.c.run(4, "close_to_force", {"force": 10.0, "speed": 20.0}, caller="human")
        self.assertEqual((done["status"], done["code"]), ("rejected", F.E_LIMIT))
        self.core.place_object(4, width=40.0, stiff=4.0)
        ack, done = await self.c.run(4, "open", {"width": 10.0, "speed": 20.0})
        self.assertEqual((done["status"], done["code"]), ("aborted", F.E_LIMIT))
        v = await self.c.read(4, ["opening"])
        self.assertGreater(v["opening"], 35.0)

    async def test_vbat_drop_to_zero_triggers_safe_stop(self):
        """B-12：曾见有效电池电压后跌至 0 V（采样断线/异常），应触发 S_BATT，垂好手臂后断力，并拦截 resume 直到恢复。"""
        self.core.set_vbat(0.0)
        await asyncio.sleep(0.08)
        self.assertEqual(self.core.safe_stop, set())                         # 断 0.1 s 不算
        await asyncio.sleep(0.3)
        self.assertIn("battery", self.core.safe_stop)
        def torque():
            return [self.core.servo_reg(1, k, 0x28) & 0xFF for k in range(5)]
        t0 = asyncio.get_running_loop().time()
        while any(torque()) and asyncio.get_running_loop().time() - t0 < 8.5:    # 先把手臂垂好，最多 8 s
            await asyncio.sleep(0.05)
        self.assertEqual(torque(), [0] * 5)
        with self.assertRaises(CoreError) as cm:
            await self.c.port_ctrl("resume")
        self.assertEqual(cm.exception.code, F.E_SAFE_STOP)
        self.core.set_vbat(12.0)
        await asyncio.sleep(0.05)
        await self.resume()
        self.assertEqual(self.core.safe_stop, set())

    async def test_resume_rechecks_vbat_and_preserves_host_timeout(self):
        """B-20：按确认键时复查电压（跌压拒恢复）；且只清 S_ESTOP|S_BATT，不误清并发的 S_HOST。"""
        self.core.set_estop(True)
        await self.wait_event("estop_pressed")
        self.core.set_estop(False)
        await self.wait_event("estop_released")
        t1 = asyncio.create_task(self.c.port_ctrl("resume"))
        await self.wait_event("confirm_requested")
        self.core.set_vbat(9.5)
        await asyncio.sleep(0.05)
        self.core.press_confirm()
        with self.assertRaises(CoreError) as cm:
            await t1
        self.assertEqual(cm.exception.code, F.E_SAFE_STOP)
        self.assertEqual(self.core.state()["out"], "000000")
        self.core.set_vbat(12.0)
        await asyncio.sleep(0.05)
        n_before = len(self.events)
        t2 = asyncio.create_task(self.c.port_ctrl("resume"))
        while not any(e.get("event") == "confirm_requested" for e in self.events[n_before:]):
            await asyncio.sleep(0.02)
        self.c._tasks[1].cancel()
        await asyncio.sleep(1.3)
        self.assertIn("host_timeout", self.core.safe_stop)
        self.core.press_confirm()
        with self.assertRaises(CoreError) as cm2:
            await asyncio.wait_for(t2, 2.0)
        self.assertEqual(cm2.exception.code, F.E_SAFE_STOP)
        self.assertEqual(self.core.safe_stop, {"host_timeout"})
        self.assertEqual(self.core.state()["out"], "000000")

    async def test_subscribe_rejects_nonfinite_rate_hz(self):
        """B-20：SUBSCRIBE 传入 NaN/Inf 的 rate_hz 返回 E_PAYLOAD，不触发 UBSan。"""
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(CoreError) as cm:
                await self.c.subscribe(1, ["q_s1"], rate_hz=bad)
            self.assertEqual(cm.exception.code, F.E_PAYLOAD)

    async def test_attach_faults_when_present_pos_unreadable(self):
        """B-20：就绪前任一关节舵机读 PRESENT_POS 失败，口置 fault 且禁止上力。"""
        self.core.detach(1)
        await asyncio.sleep(0.12)
        self.core.cmd("servodead 1 1 1")
        # 要等舵机启动（最多 1 s）；放到线程里等，别把心跳卡住
        await asyncio.get_running_loop().run_in_executor(None, self.core.attach, 1, "arm-h1a")
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[1]["state"], "fault")
        self.assertIn("读位置", ports[1]["detail"])
        self.assertEqual(self.core.state()["out"][1], "0")
        self.assertEqual([self.core.servo_reg(1, k, 0x28) & 0xFF for k in range(5)], [0] * 5)


    async def test_resume_holds_where_the_arm_fell(self):
        """急停、低电停机都会放掉力矩，手臂垂下来。恢复时按实际位置上力，不能猛地弹回停机前的姿势（左右臂方向相反，都要对）。"""
        up = dict(ts.REST, s1=60.0, s3=60.0, speed=90.0)
        for cause in ("estop", "battery"):
            for port in (1, 2):
                ack, done = await self.c.run(port, "move_joints", up)
                self.assertEqual(done["status"], "done")
            self.events.clear()
            if cause == "estop":
                self.core.set_estop(True)
                await self.wait_event("estop_pressed")
            else:
                self.core.set_vbat(8.8)
                await self.wait_event("safe_stop")
            for port in (1, 2):
                for k in (0, 2):
                    self.core.servo_pos(port, k, 2048)                       # 垂到 0°
            await asyncio.sleep(0.3)
            if cause == "estop":
                self.core.set_estop(False)
                await self.wait_event("estop_released")
            else:
                self.core.set_vbat(12.0)
                await asyncio.sleep(0.1)
            await self.resume()
            for port in (1, 2):
                v = await self.c.read(port, ["q_s1", "q_s3"])
                self.assertAlmostEqual(v["q_s1"], 0.0, delta=0.1, msg=cause)
                self.assertAlmostEqual(v["q_s3"], 0.0, delta=0.1, msg=cause)
                for k in (0, 2):
                    self.assertEqual([self.core.servo_reg(port, k, r) for r in (0x2A, 0x38)], [2048, 2048], cause)
                    self.assertEqual(self.core.servo_reg(port, k, 0x28) & 0xFF, 1, cause)

    async def test_slow_servo_boot(self):
        """舵机上电后要先启动：头 0.5 s 不应答，口照样能就绪。"""
        self.core.detach(1)
        await asyncio.sleep(0.12)
        self.core.cmd("servodead 1 1 1")
        self.core.attach(1, "arm-h1a", wait=False)
        await asyncio.sleep(0.6)
        self.assertEqual({p["port"]: p for p in (await self.c.list_ports())["ports"]}[1]["state"], "powering")
        self.core.cmd("servodead 1 1 0")
        await asyncio.get_running_loop().run_in_executor(None, self.core.wait_settled)
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual((ports[1]["state"], ports[4]["state"]), ("ready", "ready"))

    async def test_servo_moved_while_silent(self):
        """舵机失联期间重启过、又被人掰动过：回来以后按现在的位置上力，不弹回去。"""
        await self.c.run(1, "move_joints", ts.REST)
        self.core.servo_dead(1, 2)
        await self.wait_event("servo_lost")
        self.core.servo_reboot(1, 2)
        self.core.servo_pos(1, 2, 2500)
        self.core.servo_dead(1, 2, False)
        await self.wait_event("servo_back")
        self.assertEqual([self.core.servo_reg(1, 2, r) for r in (0x2A, 0x38)], [2500, 2500])
        self.assertEqual(self.core.servo_reg(1, 2, 0x28) & 0xFF, 1)

    async def test_teach_release_with_a_lost_servo(self):
        """示教时一只舵机失联、又被人掰动：松开按键后别的关节上力，它回来时从现在的位置上力。"""
        await self.c.run(1, "move_joints", dict(ts.REST, s3=60.0))
        await self.c.run(1, "teach_mode", {"on": True}, caller="human")
        self.core.press_teach(1, True)
        await asyncio.sleep(0.1)
        self.core.servo_dead(1, 2)
        await self.wait_event("servo_lost")
        self.core.servo_at(1, 2, 30.0)
        self.core.press_teach(1, False)
        await asyncio.sleep(0.1)
        self.assertEqual([self.core.servo_reg(1, k, 0x28) & 0xFF for k in range(5)], [1, 1, 0, 1, 1])
        self.core.servo_dead(1, 2, False)
        await asyncio.sleep(0.15)
        await self.c.stop_all()                                              # 还没算恢复就喊停：也不能写旧角度
        await self.wait_event("servo_back")
        self.assertAlmostEqual((await self.c.read(1, ["q_s3"]))["q_s3"], 30.0, delta=0.1)
        self.assertEqual(self.core.servo_reg(1, 2, 0x28) & 0xFF, 1)

    async def test_gripper_servo_reboot_restores_cap(self):
        """夹爪舵机重启后：力矩上限重新核对，按实际开口重新上力，接着能用。"""
        await self.c.run(4, "open", {"width": 30.0, "speed": 40.0})
        self.core.servo_reboot(4, 0)
        await self.wait_event("servo_back")
        self.assertEqual(self.core.servo_reg(4, 0, 0x28) & 0xFF, 1)
        self.assertEqual(self.core.servo_reg(4, 0, 0x30), 150)
        self.assertEqual(self.core.servo_reg(4, 0, 0x2A), self.core.servo_reg(4, 0, 0x38))
        self.assertAlmostEqual((await self.c.read(4, ["opening"]))["opening"], 30.0, delta=0.1)
        ack, done = await self.c.run(4, "open", {"width": 45.0, "speed": 40.0})
        self.assertEqual(done["status"], "done")

    async def test_halt_writes_wheel_stop_acc(self):
        """B-20：底盘 halt 时写入轮舵机 ACC (0x29) 限制减速度（非 0）。"""
        await self.c.stop_all()
        self.assertEqual([self.core.servo_reg(3, k, 0x29) & 0xFF for k in range(4)], [73, 73, 73, 73])

    async def test_v1_power_off_cuts_wrist_power(self):
        """B-04：V1 泵过流触发 P_POWER_OFF 时不仅 relax，还切断腕口 5 V/12 V 并置 fault；reset 可恢复。"""
        self.core.detach(4)
        await asyncio.sleep(0.1)
        self.core.attach(4, "hand-v1")
        self.assertEqual(self.core.cmd("pwr 4"), "3")                        # 5 V + 12 V 均开
        n_before = len(self.events)
        self.core.cmd("sregf 4 144 1200.0")                                  # 0x80 + 4*4 = 0x90 (pump_current > 900 mA)
        t_end = time.monotonic() + 2.0
        ev = None
        while time.monotonic() < t_end and ev is None:
            for e in self.events[n_before:]:
                if e.get("event") == "limit_exceeded" and e.get("data", {}).get("property") == "pump_current":
                    ev = e
                    break
            await asyncio.sleep(0.02)
        self.assertIsNotNone(ev)
        self.assertEqual(self.core.cmd("pwr 4"), "0")                        # 5 V 与 12 V 均已切断
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[4]["state"], "fault")
        self.assertIn("已断电", ports[4]["detail"])
        self.core.cmd("sregf 4 144 0.0")
        await self.c.port_ctrl("reset", port=4)
        self.core.wait_settled()
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[4]["state"], "ready")
        self.assertEqual(self.core.cmd("pwr 4"), "3")

    async def test_v1_smart_evt_deduplicates_until_cleared(self):
        """B-04：V1 STATUS.EVT 持续置位时同序号事件只报一次；换序号或清除后再置位可再次上报。"""
        self.core.detach(4)
        await asyncio.sleep(0.1)
        self.core.attach(4, "hand-v1")
        self.core.cmd("sregb 4 64 0")                                        # 0x40 = 0 (no_seal)
        self.core.cmd("sregb 4 3 17")                                        # 0x03 = READY | EVT (0x10)
        await asyncio.sleep(0.45)
        self.assertEqual(sum(1 for e in self.events if e.get("event") == "no_seal"), 1)
        self.core.cmd("sregb 4 64 1")                                        # 切换事件序号 → seal_lost
        await asyncio.sleep(0.25)
        self.assertEqual(sum(1 for e in self.events if e.get("event") == "seal_lost"), 1)
        self.core.cmd("sregb 4 3 1")                                         # 清除 EVT 位
        await asyncio.sleep(0.25)
        self.core.cmd("sregb 4 64 0")
        self.core.cmd("sregb 4 3 17")                                        # 重新置位：应再次上报
        await asyncio.sleep(0.45)
        self.assertEqual(sum(1 for e in self.events if e.get("event") == "no_seal"), 2)

    async def test_four_ports_identify_staggered_no_host_timeout(self):
        """4 个主口同时插入时单线分片识别错拍执行（每拍 ≤ 1 步），全部就绪且不触发 host_timeout。"""
        for pid in (0, 1, 2, 3):
            self.core.detach(pid)
        await asyncio.sleep(0.15)
        self.core.cmd("idstats reset")
        for pid in (0, 1, 2, 3):
            self.core.attach(pid, LAYOUT[pid], wait=False)
        await asyncio.get_running_loop().run_in_executor(None, self.core.wait_settled, 5.0)
        mx, total = (int(x) for x in self.core.cmd("idstats").split())
        self.assertEqual(mx, 1)
        self.assertGreaterEqual(total, 60)
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        for pid in (0, 1, 2, 3):
            self.assertEqual(ports[pid]["state"], "ready", pid)
        self.assertEqual(self.core.safe_stop, set())

    async def test_arm_p4_and_v1_manifest_digests(self):
        """B-03 / B-04：arm-h1a P4 与固件一致，hand-v1 safe_state 只写 0x05=0x02，摘要与固件表同步。"""
        import json
        with open(os.path.join(default_dir(), "arm-h1a.json"), encoding="utf-8") as f:
            arm = json.load(f)
        with open(os.path.join(default_dir(), "hand-v1.json"), encoding="utf-8") as f:
            v1 = json.load(f)
        with open(os.path.join(default_dir(), "digests.json"), encoding="utf-8") as f:
            dg = json.load(f)
        p4_use = arm["x_h"]["i2c"][0]["use"]
        self.assertIn("腕口 12 V 使能", p4_use)
        self.assertNotIn("指示灯", p4_use)
        self.assertEqual(v1["safe_state"]["registers"], [{"reg": 5, "write": 2}])
        self.assertIn("单向阀+常闭泄气阀", v1["safe_state"]["description"]["zh"])
        self.assertEqual(dg["arm-h1a"]["manifest_digest"], "55cdc8bef1746d0e")
        self.assertEqual(dg["hand-v1"]["manifest_digest"], "228e08cb658bbc21")
        arm_id = await self.c.identity(1)
        self.assertEqual(arm_id["decoded"]["manifest_digest"], "55cdc8bef1746d0e")

    async def test_gripper_overheat_and_repeated_over_force_backoff(self):
        """hand-p1 过温发 overheat（不再回退 limit_exceeded）；持续过力按 200 ms 重复回退 2 mm 直到力回落。"""
        await self.c.run(4, "open", {"width": 40.0, "speed": 40.0})
        self.core.place_object(4, width=48.0, stiff=60.0)                    # 22.05 N > 20 N，需多次 +2 mm 退到 ≥ 48 mm
        await self.wait_event("over_force", timeout=2.0)
        await asyncio.sleep(1.1)
        v = await self.c.read(4, ["opening", "grip_force"])
        self.assertGreaterEqual(v["opening"], 47.9)
        self.assertLessEqual(v["grip_force"], 20.0)
        self.assertEqual(sum(1 for e in self.events if e.get("event") == "over_force"), 1)
        self.core.heat(4, 0, 75)                                             # grip_temp_max = 70 °C
        ev = await self.wait_event("overheat", timeout=2.0)
        self.assertEqual((ev["port"], ev["data"]["property"], ev["data"]["limit"]), (4, "temp", 70.0))

    async def test_tool_g1_attach_and_digest(self):
        """tool-g1（第 7 个内置模块）可在腕口正常识别、就绪与拔出，摘要与 digests.json / hand-p1 一致。"""
        import json
        with open(os.path.join(default_dir(), "digests.json"), encoding="utf-8") as f:
            dg = json.load(f)
        self.assertEqual(len(dg), 7)
        self.assertEqual(dg["hand-p1"]["manifest_digest"], "a3d321c492e34066")
        self.assertEqual(dg["tool-g1"]["manifest_digest"], "419e2daafe61b644")
        with open(os.path.join(default_dir(), "tool-g1.json"), encoding="utf-8") as f:
            g1 = json.load(f)
        self.assertEqual(g1["identity"]["model"], "RWC-TOOL-G1")
        self.assertEqual(g1["x_tool"]["tcp_offset_mm"], [0.0, 0.0, 50.0])
        self.assertEqual((g1["x_tool"]["mass_g"], g1["x_tool"]["payload_max_g"]), (82, 300))
        self.core.detach(4)
        await asyncio.sleep(0.1)
        self.core.attach(4, "tool-g1")
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual((ports[4]["state"], ports[4]["model"]), ("ready", "RWC-TOOL-G1"))
        self.assertEqual(self.core.cmd("pwr 4"), "1")  # 无源工具：腕口仅开 5 V，12 V 保持断开
        gid = await self.c.identity(4)
        self.assertEqual(gid["decoded"]["product_id"], 0x1104)
        self.assertEqual(gid["decoded"]["manifest_digest"], "419e2daafe61b644")
        self.assertEqual(await self.c.read(4, []), {})
        self.core.detach(4)
        await asyncio.sleep(0.12)
        self.assertTrue(any(e.get("event") == "disconnected" and e.get("port") == 4 for e in self.events))

    async def test_ina219_list_ports_and_adc_fallback(self):
        """电源板 INA219（0x45，2 mΩ）在线时经 LIST_PORTS 上报总线电压与 ibat_ma，掉线 NACK 自动回退 ADC。"""
        self.core.set_vbat(11.3)
        self.core.cmd("ina219 1 12280 3450")
        await asyncio.sleep(0.15)
        c_on = (await self.c.list_ports())["core"]
        self.assertAlmostEqual(c_on["vbat"], 12.28, places=2)
        self.assertEqual(c_on.get("ibat_ma"), 3450)
        self.assertEqual(self.core.cmd("ina219").strip(), "1 12280 3450")
        self.core.cmd("ina219 0")
        await asyncio.sleep(0.15)
        c_off = (await self.c.list_ports())["core"]
        self.assertAlmostEqual(c_off["vbat"], 11.3, places=1)
        self.assertNotIn("ibat_ma", c_off)
        self.assertEqual(self.core.safe_stop, set())

    async def test_power_current_25a_peak_safe_stop_and_resume(self):
        """POWER-001：18 A 短时瞬态不误停；25.5 A 峰值立即保护停（中止在飞动作并保持力矩），降到 < 20 A 且确认后恢复。"""
        self.core.cmd("ina219 1 11800 18000")
        await asyncio.sleep(0.25)
        self.assertEqual(self.core.safe_stop, set())

        call = await self.c.invoke(1, "move_joints", dict(ts.REST, s1=90.0, speed=15.0))
        await asyncio.sleep(0.08)
        self.events.clear()
        self.core.cmd("ina219 1 10200 25500")
        done = await asyncio.wait_for(call.done, 1.0)
        self.assertEqual((done["status"], done["code"]), ("aborted", F.E_OVERCURRENT))
        self.assertIn("overcurrent", self.core.safe_stop)
        self.assertEqual([self.core.servo_reg(1, k, 0x28) & 0xFF for k in range(5)], [1] * 5)
        self.assertTrue(any(e.get("event") == "overcurrent" and e.get("port") == -1 for e in self.events))
        self.assertTrue(
            any(e.get("event") == "safe_stop" and (e.get("data") or {}).get("cause") == "overcurrent" for e in self.events)
        )
        c_oc = (await self.c.list_ports())["core"]
        self.assertIn("overcurrent", c_oc["safe_stop"])

        # 电流仍在 21 A（>= 20 A 门槛）：禁止 resume
        self.core.cmd("ina219 1 11500 21000")
        await asyncio.sleep(0.12)
        with self.assertRaises(CoreError) as cm:
            await self.c.port_ctrl("resume")
        self.assertEqual(cm.exception.code, F.E_SAFE_STOP)

        # 降至 4 A 后按确认键恢复
        self.core.cmd("ina219 1 11800 4000")
        await asyncio.sleep(0.12)
        await self.resume()
        self.assertEqual(self.core.safe_stop, set())
        self.assertEqual(self.core.state()["out"], "111111")


class FwLoadCell(FwCase):
    async def test_load_cell_chip_dead(self):
        """称重芯片不应答：手照常就绪、能按宽度张合；按力合拢失败，原因写明“称重芯片没起来”。"""
        self.core.detach(4)
        self.core.attach(4, "hand-p1", wait=False)
        self.core.nau_dead(4)
        self.core.wait_settled()
        ports = {p["port"]: p for p in (await self.c.list_ports())["ports"]}
        self.assertEqual(ports[4]["state"], "ready")
        ack, done = await self.c.run(4, "open", {"width": 40.0, "speed": 40.0})
        self.assertEqual(done["status"], "done")
        ack, done = await self.c.run(4, "close_to_force", {"force": 8.0, "speed": 20.0})
        self.assertEqual((done["status"], done["code"]), ("failed", F.E_NOT_READY))
        self.assertIn("称重芯片", done["result"]["detail"])

    async def test_load_cell_init_and_grasp(self):
        """称重芯片按数据手册上电、做过一次内部校准，之后按力合拢正常停在目标力。"""
        self.core.place_object(4, width=30.0, stiff=4.0)
        ack, done = await self.c.run(4, "close_to_force", {"force": 8.0, "speed": 20.0})
        self.assertEqual(done["status"], "done")
        self.assertEqual(self.core.cmd("naucal 4").strip(), "1")

    async def test_load_cell_mid_grasp_failure_aborts_close_to_force(self):
        """B-12：按力合拢中途 NAU7802 连续 3 次读失败，应中止并报 E_NOT_READY，不得继续压到 0 mm。"""
        self.core.place_object(4, width=30.0, stiff=4.0)
        c = await self.c.invoke(4, "close_to_force", {"force": 8.0, "speed": 10.0})
        await asyncio.sleep(0.1)
        self.core.nau_dead(4, True)
        done = await asyncio.wait_for(c.done, 2.0)
        self.assertEqual((done["status"], done["code"]), ("failed", F.E_NOT_READY))
        v = await self.c.read(4, ["opening"])
        self.assertGreater(v["opening"], 40.0)
        ack, done2 = await self.c.run(4, "close_to_force", {"force": 8.0, "speed": 10.0})
        self.assertEqual((done2["status"], done2["code"]), ("failed", F.E_NOT_READY))

    async def test_fingertip_kit_human_only_and_reset_on_reattach(self):
        """指尖套件只许人设；设成软指后拔下再插上，回到硬指（换了另一只夹爪也不沿用旧设置）。"""
        ack, done = await self.c.run(4, "set_fingertip_kit", {"kit": "finray"}, caller="agent")
        self.assertNotEqual(done.get("status"), "done")
        ack, done = await self.c.run(4, "set_fingertip_kit", {"kit": "finray"}, caller="human")
        self.assertEqual(done["status"], "done")
        self.assertEqual((await self.c.read(4, ["fingertip_kit"]))["fingertip_kit"], "finray")
        self.core.detach(4)
        await asyncio.sleep(0.1)
        self.core.attach(4, "hand-p1")
        await asyncio.sleep(0.2)
        self.assertEqual((await self.c.read(4, ["fingertip_kit"]))["fingertip_kit"], "hard")


class FwUncalibrated(FwCase):
    calibrated = False

    async def test_close_to_force_refused_without_calibration(self):
        """称重梁没标定：按力合拢直接失败（不会夹到上限才停）。张开照常。"""
        ack, done = await self.c.run(4, "open", {"width": 40.0, "speed": 40.0})
        self.assertEqual(done["status"], "done")
        ack, done = await self.c.run(4, "close_to_force", {"force": 8.0, "speed": 20.0})
        self.assertEqual((done["status"], done["code"]), ("failed", F.E_NOT_READY))


if __name__ == "__main__":
    unittest.main()
