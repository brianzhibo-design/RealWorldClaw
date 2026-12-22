"""模拟的模块：头、手臂、底盘、平行夹爪、吸盘手、触控笔、通用腕座。物理模型很粗，只为把软件和 agent 跑通，不代表真机性能。"""
from __future__ import annotations

import math

from .. import kin
from ..proto import frame as F

G = 9.81


def min_jerk(s):
    s = min(max(s, 0.0), 1.0)
    return s * s * s * (10 - 15 * s + 6 * s * s)


class Run:
    """一个正在执行的动作。"""

    def __init__(self, call_id, action, deadline_t):
        self.call_id = call_id
        self.action = action
        self.deadline_t = deadline_t
        self.status = None          # done / aborted / failed
        self.code = F.OK
        self.result = {}

    def finish(self, status, code=F.OK, **result):
        if self.status is None:
            self.status, self.code = status, code
            self.result.update(result)


class Servo:
    """总线舵机：热模型、负载、有没有应答。"""

    def __init__(self, sid, rated_nm, joint):
        self.id = sid
        self.joint = joint           # 关节名，事件和报错里用：yaw、pitch、s1–s5、w1–w4、grip
        self.rated = rated_nm
        self.temp = 28.0
        self.load = 0.0              # % 额定
        self.torque_on = True        # 这一只实际有没有力；自己重启过（跌压）就没了，而模块的 torque 还是真
        self.dead = False            # 测试、演示用：不应答总线，停在原处
        self.stuck = False           # 测试、演示用：有应答，但转不动（被挡住、齿轮打滑）
        self.lost = False            # 核心已判定失联
        self.rebooted = False        # 其中是自己重启过的
        self.watch_s = 0.0           # 应答情况和 lost 不符已有多久

    @property
    def text(self):
        return f"舵机 {self.id}（{self.joint}）{'重启过' if self.rebooted else '没有应答'}"

    def step(self, dt, torque_nm):
        self.load = 100.0 * torque_nm / self.rated if self.torque_on else 0.0
        target = 25.0 + 45.0 * (abs(self.load) / 100.0) ** 2
        self.temp += (target - self.temp) * min(1.0, dt / 240.0)


class ModSim:
    def __init__(self, core, port, m):
        self.core = core
        self.port = port
        self.m = m
        self.run: Run | None = None
        self.output_enabled = True
        self.torque = True           # 核心让这个口上着力
        self.events = []             # (event_id, data)
        self.servos: list[Servo] = []

    def emit(self, eid, **data):
        self.events.append((eid, data))

    # 子类实现
    def props(self) -> dict:
        return {}

    def begin(self, action, args, run):
        """开始动作；返回 None 表示接受，或 (code, detail) 表示执行失败。"""
        return F.E_UNKNOWN_ITEM, action

    def halt(self):
        """停在当前状态（保持）。"""

    def hold(self):
        """上力并停住（同固件 servos_hold）：没力的先从实测位置接着，不弹回旧位置；没应答的这次不写。"""
        self.torque = True
        for k, s in enumerate(self.servos):
            if not s.dead and not s.torque_on:
                self.from_measured(k)
                s.torque_on = True

    def from_measured(self, k):
        """第 k 个舵机的规划值改成实测值。"""

    def relax(self):
        """12 V 断电：舵机没力。"""
        self.torque = False
        for s in self.servos:
            s.torque_on = False

    def step(self, dt):
        pass

    def payload_g(self):
        return 0.0


class JointSim(ModSim):
    """头和手臂共用。q 是发给舵机的规划角，qm 是读回的实测角，对外上报的是 qm。

    规划走完只说明目标都发出去了：实测离目标 5° 以内才算完成；0.8 s 后还差得多就停在实测位置，报 failed（同固件 settle_step）。"""
    TOL, WAIT_S = 5.0, 0.8

    def __init__(self, core, port, m, q, servos):
        super().__init__(core, port, m)
        self.q, self.qm, self.q0, self.q1 = list(q), list(q), list(q), list(q)
        self.t = 0.0
        self.T = 0.0
        self.servos = servos
        self.settle = ""             # "arrive"：等到位；"hold"：刚停住，看有没有顶着东西
        self.t_settle = 0.0

    def start_settle(self, kind):
        self.settle, self.t_settle = kind, 0.0

    def from_measured(self, k):
        self.q[k] = self.q1[k] = self.qm[k]

    def follow(self, dt, done):
        """舵机跟着规划角走，然后做到位检查。done()：完成时带回的结果。"""
        for k, s in enumerate(self.servos):
            if s.torque_on and not s.dead and not s.stuck:
                self.qm[k] = self.q[k]
        if not self.settle:
            return
        self.t_settle += dt
        off = [k for k, s in enumerate(self.servos) if not s.lost and abs(self.q[k] - self.qm[k]) > self.TOL]
        arrive = self.settle == "arrive" and self.run and self.run.status is None
        if not off:
            if self.t_settle >= 0.05:                    # 固件要等每个关节都有一次新读数
                self.settle = ""
                if arrive:
                    self.run.finish("done", **done())
        elif self.t_settle >= self.WAIT_S:
            self.settle = ""
            k = max(off, key=lambda i: abs(self.q[i] - self.qm[i]))
            why = f"{self.servos[k].joint} 没到位：目标 {self.q[k]:.1f}°，实际 {self.qm[k]:.1f}°"
            for i in off:
                self.q[i] = self.q1[i] = self.qm[i]
            if arrive:
                self.run.finish("failed", F.E_TIMEOUT, detail=why)


# ------------------------------------------------------------------ 头
class HeadSim(JointSim):
    def __init__(self, core, port, m):
        super().__init__(core, port, m, [0.0, 0.0], [Servo(7, 0.98, "yaw"), Servo(8, 0.98, "pitch")])

    def props(self):
        return {"yaw": self.qm[0], "pitch": self.qm[1], "temp_yaw": self.servos[0].temp, "temp_pitch": self.servos[1].temp,
                "load_yaw": self.servos[0].load, "load_pitch": self.servos[1].load}

    def begin(self, action, a, run):
        if action == "look":
            if not self.torque:
                self.hold()
            self.q0 = list(self.q)
            self.q1 = [a["yaw"], a["pitch"]]
            d = max(abs(self.q1[0] - self.q0[0]), abs(self.q1[1] - self.q0[1]))
            self.T = max(0.15, 1.875 * d / max(a["speed"], 1.0))
            self.t = 0.0
            self.settle = ""
            return None
        if action == "relax":
            self.relax()
            run.finish("done")
            return None
        return F.E_UNKNOWN_ITEM, action

    def halt(self):
        self.q1 = list(self.q)
        self.T = 0.0
        self.hold()
        self.start_settle("hold")

    def relax(self):
        super().relax()
        self.settle = ""

    def step(self, dt):
        if self.run and self.run.action == "look" and self.run.status is None and not self.settle:
            self.t += dt
            s = min_jerk(self.t / self.T)
            self.q = [a + (b - a) * s for a, b in zip(self.q0, self.q1)]
            if self.t >= self.T:
                self.start_settle("arrive")
        self.follow(dt, lambda: {"yaw": self.qm[0], "pitch": self.qm[1]})
        for s in self.servos:
            s.step(dt, 0.05)


# ------------------------------------------------------------------ 手臂
SEG_MASS = (0.26, 0.16, 0.33)      # S1 带动的上臂段、前臂段、腕段（含腕口插座）kg，按计算书 calc_a 分段；臂模块合计 0.98 kg 里另有 0.22 kg 不随 S1 动
RATED = (1.57, 0.98, 0.98, 0.98, 0.98)   # S1 用 STS3250（16 kg·cm 标称），其余 ST3215（按堵转 30 kg·cm 的 1/3 估），N·m；和计算书一致


class ArmSim(JointSim):
    def __init__(self, core, port, m, side):
        super().__init__(core, port, m, kin.POSES["rest"], [Servo(i + 1, RATED[i], j) for i, j in enumerate(kin.JOINTS)])
        self.side = side
        self.dq = [0.0] * 5
        self.teach_on = False
        self.teach_button = False

    def props(self):
        p = {}
        for k, j in enumerate(kin.JOINTS):
            p[f"q_{j}"] = self.qm[k]
            p[f"dq_{j}"] = self.dq[k]
            p[f"load_{j}"] = self.servos[k].load
            p[f"temp_{j}"] = self.servos[k].temp
        p["teach_button"] = self.teach_button
        p["busy"] = bool(self.run and self.run.status is None)
        return p

    def child(self):
        return self.core.module_at(self.port + 3)

    def tool_offset(self):
        c = self.child()
        if not c:
            return 0.0
        by_kit = c.m.x_tool.get("tcp_by_kit") or {}
        kit = getattr(c, "kit", None)
        if kit in by_kit:
            return float(by_kit[kit][2])
        return float(c.m.x_tool.get("tcp_offset_mm", [0, 0, 0])[2])

    def begin(self, action, a, run):
        if action == "move_joints":
            if not self.torque:
                self.hold()
            self.q0 = list(self.q)
            self.q1 = [a[j] for j in kin.JOINTS]
            d = max(abs(x - y) for x, y in zip(self.q0, self.q1))
            self.T = max(a["duration_ms"] / 1000.0, 1.875 * d / max(a["speed"], 1.0), 0.2)
            self.t = 0.0
            self.settle = ""
            return None
        if action == "teach_mode":
            self.teach_on = bool(a["on"])
            run.finish("done", teach=self.teach_on)
            return None
        return F.E_UNKNOWN_ITEM, action

    def halt(self):
        self.q1 = list(self.q)
        self.T = 0.0
        self.dq = [0.0] * 5
        if not self.teach_button:
            self.hold()
            self.start_settle("hold")

    def relax(self):
        super().relax()
        self.settle = ""

    def press_teach(self, down: bool):
        self.teach_button = down
        self.emit("teach_pressed" if down else "teach_released")
        if self.teach_on and down:
            if self.run and self.run.status is None:
                self.run.finish("aborted", F.OK, reason="teach")
            self.relax()
        elif self.teach_on and not down:
            self.halt()

    def torques(self):
        """粗算 S1、S3、S4 的重力矩（N·m）；S2、S5 取小值。"""
        c = kin.arm_chain(self.qm, self.side, self.tool_offset())
        sh, el, wr, po, tc = c["shoulder"], c["elbow"], c["wrist"], c["port"], c["tcp"]
        def mid(a, b):
            return tuple((x + y) / 2 for x, y in zip(a, b))
        hand = self.child()
        mh = (hand.m.x_tool.get("mass_g", 0) / 1000.0) if hand else 0.0
        mp = (hand.payload_g() / 1000.0) if hand else 0.0
        pts = [(SEG_MASS[0], mid(sh, el)), (SEG_MASS[1], mid(el, wr)), (SEG_MASS[2], mid(wr, po)), (mh, mid(po, tc)), (mp, tc)]

        def tau(origin, from_k):
            return G * sum(m * (p[1] - origin[1]) / 1000.0 for m, p in pts[from_k:])
        return [abs(tau(sh, 0)), 0.08, abs(tau(el, 1)), abs(tau(wr, 2)), 0.03]

    def step(self, dt):
        if not self.torque:
            # 没力：慢慢垂下（模拟），角速度跟着
            qn = [v * (1 - min(1.0, dt * 0.8)) if k in (0, 2, 3) else v for k, v in enumerate(self.qm)]
            self.dq = [(b - a) / dt for a, b in zip(self.qm, qn)]
            self.qm = qn
        elif self.run and self.run.action == "move_joints" and self.run.status is None and not self.settle:
            self.t += dt
            s = min_jerk(self.t / self.T)
            qn = [a + (b - a) * s for a, b in zip(self.q0, self.q1)]
            self.dq = [(b - a) / dt for a, b in zip(self.q, qn)]
            self.q = qn
            if self.t >= self.T:
                self.dq = [0.0] * 5
                self.start_settle("arrive")
        else:
            self.dq = [0.0] * 5
        self.follow(dt, lambda: {"q": list(self.qm)})
        for s, t in zip(self.servos, self.torques()):
            s.step(dt, t)


# ------------------------------------------------------------------ 底盘
class BaseSim(ModSim):
    def __init__(self, core, port, m):
        super().__init__(core, port, m)
        self.pose = [0.0, 0.0, 0.0]        # 里程计 x, y（mm）, yaw（度）
        self.v = [0.0, 0.0, 0.0]           # 车体系 vx, vy, wz
        self.cmd = [0.0, 0.0, 0.0]
        self.accel = 400.0
        self.ttl = 0.0
        self.plan = None
        self.servos = [Servo(11 + k, 0.98, f"w{k + 1}") for k in range(4)]
        self.still_s = 1e9                 # 轮子停住多久了
        self.tilt = 0.0
        self.tilt_dir = 0.0
        self.imu = True
        self.braked = True
        self.warned = False

    def props(self):
        p = {"odom_x": self.pose[0], "odom_y": self.pose[1], "odom_yaw": self.pose[2], "vx": self.v[0], "vy": self.v[1],
             "wz": self.v[2], "tilt": self.tilt if self.imu else 0.0, "tilt_dir": self.tilt_dir, "imu_present": self.imu,
             "busy": bool(self.run and self.run.status is None)}
        for k, s in enumerate(self.servos):
            p[f"temp_w{k + 1}"] = s.temp
            p[f"load_w{k + 1}"] = s.load
        return p

    def begin(self, action, a, run):
        if action == "move_relative":
            dist = math.hypot(a["dx"], a["dy"])
            acc = min(self.core.limit_value(self.port, "accel_max", 800.0), 800.0) * 0.5
            vmax = a["speed"]
            wmax = a["yaw_rate"]
            T = max(_trap_time(dist, vmax, acc), _trap_time(abs(a["dyaw"]), wmax, acc / kin.BASE_R * 180 / math.pi), 0.3)
            self.plan = {"t": 0.0, "T": T, "dx": a["dx"], "dy": a["dy"], "dyaw": a["dyaw"], "start": list(self.pose),
                         "s_prev": 0.0}
            self.braked = False
            return None
        if action == "set_velocity":
            self.plan = None
            self.cmd = [a["vx"], a["vy"], a["wz"]]
            self.accel = a["accel"]
            self.ttl = a["ttl_ms"] / 1000.0
            self.braked = False
            return None
        return F.E_UNKNOWN_ITEM, action

    def halt(self):
        self.plan = None
        self.cmd = [0.0, 0.0, 0.0]
        self.v = [0.0, 0.0, 0.0]       # 舵机上力刹住（模拟里直接停）
        self.braked = True
        self.hold()

    def relax(self):
        super().relax()
        self.plan = None
        self.cmd = [0.0, 0.0, 0.0]
        self.braked = False            # 断电：自由轮，靠滚动阻力停（计算书第 11 节：0.39 m/s²）

    def step(self, dt):
        if self.plan is not None:
            pl = self.plan
            pl["t"] += dt
            s = _trap_s(pl["t"] / pl["T"])
            ds = s - pl["s_prev"]
            pl["s_prev"] = s
            y0 = math.radians(pl["start"][2])
            wx = pl["dx"] * math.cos(y0) - pl["dy"] * math.sin(y0)
            wy = pl["dx"] * math.sin(y0) + pl["dy"] * math.cos(y0)
            self.pose[0] += wx * ds
            self.pose[1] += wy * ds
            self.pose[2] += pl["dyaw"] * ds
            yaw = math.radians(self.pose[2])
            vxw, vyw = wx * ds / dt, wy * ds / dt
            self.v = [vxw * math.cos(yaw) + vyw * math.sin(yaw), -vxw * math.sin(yaw) + vyw * math.cos(yaw), pl["dyaw"] * ds / dt]
            if pl["t"] >= pl["T"]:
                self.plan = None
                self.v = [0.0, 0.0, 0.0]
                if self.run and self.run.status is None:
                    self.run.finish("done", odom=list(self.pose))
        else:
            if self.run and self.run.action == "set_velocity" and self.run.status is None:
                self.ttl -= dt
                if self.ttl <= 0:
                    self.cmd = [0.0, 0.0, 0.0]
            a_lin = self.accel * dt
            a_ang = self.accel / kin.BASE_R * 180 / math.pi * dt
            if not self.braked and self.cmd == [0.0, 0.0, 0.0] and not (self.run and self.run.status is None):
                a_lin = 390.0 * dt                         # 自由轮滑行减速度
            for k, step in enumerate((a_lin, a_lin, a_ang)):
                d = self.cmd[k] - self.v[k]
                self.v[k] += max(-step, min(step, d))
            yaw = math.radians(self.pose[2])
            self.pose[0] += (self.v[0] * math.cos(yaw) - self.v[1] * math.sin(yaw)) * dt
            self.pose[1] += (self.v[0] * math.sin(yaw) + self.v[1] * math.cos(yaw)) * dt
            self.pose[2] += self.v[2] * dt
            if self.run and self.run.action == "set_velocity" and self.run.status is None and self.ttl <= 0 \
                    and all(abs(v) < 1e-6 for v in self.v):
                self.run.finish("done", reason="ttl")
        self.still_s = 0.0 if any(self.v) else self.still_s + dt
        ws = kin.wheel_speeds(*self.v)
        for s, w in zip(self.servos, ws):
            s.step(dt, 0.08 + 0.0004 * abs(w))
        if self.imu and self.tilt > 5.0 and not self.warned:
            self.warned = True
            self.emit("tilt_warning", tilt=self.tilt)
        if self.tilt <= 4.0:
            self.warned = False


def _trap_time(dist, vmax, acc):
    """配合 _trap_s 的时间：峰值速度 = 4/3·D/T ≤ vmax，峰值加速度 = 16D/(3T²) ≤ acc。"""
    if dist <= 0:
        return 0.0
    return max(4.0 * dist / (3.0 * vmax), math.sqrt(16.0 * dist / (3.0 * acc)))


def _trap_s(u):
    """归一化梯形：加速、匀速、减速各占 1/4、1/2、1/4（时间），返回走过的比例。"""
    u = min(max(u, 0.0), 1.0)
    a = 1 / 4
    vm = 1 / (1 - a)                       # 曲线下面积为 1
    if u < a:
        return 0.5 * vm / a * u * u
    if u < 1 - a:
        return 0.5 * vm * a + vm * (u - a)
    r = 1 - u
    return 1 - 0.5 * vm / a * r * r


# ------------------------------------------------------------------ 平行夹爪
class GripperSim(ModSim):
    def __init__(self, core, port, m):
        super().__init__(core, port, m)
        self.w = 30.0                       # 实测开口
        self.plan = 30.0                    # 发给舵机的开口
        self.widen = False
        self.t_settle = 0.0
        self.target = 30.0
        self.speed = 20.0
        self.force = 0.0
        self.mode = "idle"                  # idle / open / close；走完等实测：settle（按宽度）/ shut（合拢到底）
        self.f_target = 0.0
        self.obj = None                     # {"width":, "mass_g":, "stiff": N/mm}
        self.kit = "hard"
        self.servos = [Servo(6, 0.98, "grip")]
        self.held = False

    def payload_g(self):
        return self.obj["mass_g"] if (self.obj and self.held) else 0.0

    def props(self):
        return {"opening": self.w, "grip_force": self.force, "temp": self.servos[0].temp, "load": self.servos[0].load,
                "holding": self.held, "fingertip_kit": self.kit}

    def begin(self, action, a, run):
        if action == "open":
            self.mode, self.target, self.speed = "open", a["width"], a["speed"]
            self.widen = self.target >= self.plan
            return None
        if action == "close_to_force":
            self.mode, self.f_target, self.speed = "close", a["force"], a["speed"]
            return None
        if action == "set_fingertip_kit":
            self.kit = a["kit"]
            run.finish("done", kit=self.kit)
            return None
        return F.E_UNKNOWN_ITEM, action

    def halt(self):
        self.mode = "idle"
        self.hold()

    def from_measured(self, k):
        self.plan = self.w

    def relax(self):
        super().relax()
        self.mode = "idle"
        self.force = 0.0
        if self.held:
            self.held = False
            self.emit("grasp_lost", force=0.0)

    def _force(self):
        if not self.obj:
            return 0.0
        k = self.obj.get("stiff", 4.0) * (0.15 if self.kit == "finray" else 1.0)
        return max(0.0, k * (self.obj["width"] - self.w))

    def step(self, dt):
        if self.mode == "open":
            d = self.target - self.plan
            self.plan += max(-self.speed * dt, min(self.speed * dt, d))
            if abs(self.target - self.plan) < 1e-6:
                self.mode, self.t_settle = "settle", 0.0
        elif self.mode in ("settle", "shut"):
            # 目标走完了，看实测（同固件 gmode 3、4）：没张开就说没张开；没合拢又没夹到力，不能说“没夹到东西”。
            # 按宽度合拢碰到东西停住是正常的，不查。
            self.t_settle += dt
            shut = self.mode == "shut"
            want = 0.0 if shut else self.target
            there = (self.w <= 3.0 or self.force > 0.5) if shut else (not self.widen or self.w >= want - 3.0)
            run = self.run if self.run and self.run.status is None else None
            if self.t_settle >= 0.02 and there:
                self.mode = "idle"
                if run and shut:
                    held = self.force > 0.5
                    run.finish("done", holding=held, opening=self.w, force=self.force,
                               **({} if held else {"note": "合拢到底，没夹到东西"}))
                elif run:
                    run.finish("done", opening=self.w)
            elif self.t_settle >= JointSim.WAIT_S:
                self.mode, self.plan = "idle", self.w
                if run:
                    run.finish("failed", F.E_TIMEOUT, detail=f"夹爪没{'合拢' if shut else '张开'}到位："
                                                             f"目标 {want:.1f} mm，实际 {self.w:.1f} mm")
        elif self.mode == "close":
            if self.force >= self.f_target:
                self.mode = "idle"
                if self.run and self.run.status is None:
                    self.run.finish("done", holding=True, opening=self.w, force=self.force)
            elif self.plan <= 0.0:
                self.mode, self.t_settle = "shut", 0.0
            else:
                step = self.speed * dt
                if self.obj and self.w <= self.obj["width"]:
                    step = min(step, 3.0 * dt)             # 接触后放慢到 3 mm/s
                self.plan = max(0.0, self.plan - step)
        s = self.servos[0]
        if s.torque_on and not s.dead and not s.stuck:
            self.w = self.plan
        was = self.held
        self.force = self._force()
        self.held = self.force > 0.5
        if was and not self.held and self.mode not in ("open", "settle"):
            self.emit("grasp_lost", force=self.force)
        self.servos[0].step(dt, 0.02 + 0.012 * self.force)


# ------------------------------------------------------------------ 吸盘手（智能型）
class SuctionSim(ModSim):
    def __init__(self, core, port, m):
        super().__init__(core, port, m)
        self.p = 0.0                        # 表压 Pa
        self.pump = False
        self.target = -40000.0
        self.t_seal = 0.0
        self.t_try = 0.0
        self.hold_left = 0.0
        self.obj = None                     # {"flat": bool, "mass_g":}
        self.temp = 28.0
        self.held = False

    def payload_g(self):
        return self.obj["mass_g"] if (self.obj and self.held) else 0.0

    def props(self):
        return {"vacuum": self.p, "holding": self.held, "pump_on": self.pump, "temp": self.temp,
                "pump_current": 420.0 if self.pump else 0.0}

    def begin(self, action, a, run):
        if action == "grip":
            self.pump, self.target, self.t_try, self.hold_left = True, a["target"], 0.0, a["hold_s"]
            return None
        if action == "release":
            self.pump = False
            self.p = 0.0
            if self.held:
                self.held = False
            run.finish("done")
            return None
        return F.E_UNKNOWN_ITEM, action

    def halt(self):
        self.pump = False                   # 保护状态：泵停、阀关，真空慢慢泄

    def relax(self):
        self.halt()

    def step(self, dt):
        sealed = bool(self.obj and self.obj.get("flat", True))
        if self.pump:
            self.t_try += dt
            goal = self.target if sealed else -2000.0
            self.p += (goal - self.p) * min(1.0, dt / 0.25)
            self.temp += dt * 0.02
            self.hold_left -= dt
            if self.hold_left <= 0 and self.run is None:
                self.pump = False
        else:
            self.p *= (1 - min(1.0, dt / (8.0 if sealed else 0.1)))
            self.temp += (28.0 - self.temp) * min(1.0, dt / 120.0)
        if self.p < -15000.0:
            self.t_seal += dt
        else:
            self.t_seal = 0.0
        was = self.held
        self.held = self.t_seal >= 0.3
        if self.run and self.run.status is None and self.run.action == "grip":
            if self.held:
                self.run.finish("done", holding=True, vacuum=self.p)
            elif self.t_try > 2.0:
                self.pump = False
                self.emit("no_seal")
                self.run.finish("failed", F.OK, holding=False, note="2 s 内没吸住")
        if was and not self.held:
            self.emit("seal_lost", vacuum=self.p)


class PassiveSim(ModSim):
    """无源工具（触控笔、通用腕座等）：没有动作和属性。"""
    pass
