"""机器人高层接口：agent 用的工具都在这里定义和执行。

一条工具调用的路：参数检查（JSON schema 的范围）→ 安全监督（几何禁区、两臂、倾斜、降速、限频）→
协议客户端 INVOKE（caller 一律 agent）→ 核心板再按清单查一次 → 动作做完才返回结果。
任何一层拒绝，都返回“错在哪、怎么办”（code、message、hint）。
"""
from __future__ import annotations

import asyncio
import logging
import math
import secrets
import threading
import time
from collections import deque
from contextlib import contextmanager

from . import guard, kin
from .core_client import CoreClient, CoreError, LinkDown
from .manifest import Registry, module_tools
from .media import CameraError, estimate_speech_s, say as tts_say
from .proto import frame as F
from .safety import AGENT, Audit, Overload, RateLimiter, SafetyError, arm_speed, path_check, tcp_radius, escaping
from .face import EXPRESSIONS

log = logging.getLogger("rwc.robot")

PORT_NAMES = {0: "head", 1: "right_arm", 2: "left_arm", 3: "base", 4: "right_hand", 5: "left_hand"}
ARM_PORT = {"right": 1, "left": 2}
HAND_PORT = {"right": 4, "left": 5}
CAMERA_MODULE = {"head": 0, "right_wrist": 1, "left_wrist": 2}   # 头部摄像头在头上；腕部摄像头装在手臂模块上
PART_ZH = {"upper": "上臂", "fore": "前臂", "wrist": "腕段", "tool": "手（工具）", "arm": "这只手臂"}
ZONE_ZH = {"torso": "躯干", "head": "头", "base": "底盘", "spine": "腰柱", "floor": "地面", "other_arm": "另一只手臂"}
KNOWN = {"head-h1a", "arm-h1a", "base-h1a", "hand-p1", "hand-v1", "tool-t1", "tool-g1"}
ROLES = {"observer": 0, "agent": 1, "operator": 2}
BATTERY = {"warn_v": 10.8, "cutoff_v": 9.9}      # 3S 18650：3.6 V / 3.3 V 每节


class ToolError(Exception):
    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint

    def as_dict(self):
        return {"ok": False, "code": self.code, "message": self.message, "hint": self.hint}


HINTS = {
    F.E_LIMIT: "参数超出这个模块的上限；把数改小（看工具说明里的范围），或者分几步做。",
    F.E_SAFE_STOP: "机器人处在保护停止：先请人到现场检查；急停要人工旋开，再由操作员恢复（rwc resume，"
                   "并在 10 秒内按一下背部确认键）。只是 host_timeout（链路刚断过）的话，重新连上会自己解除。",
    F.E_BUSY: "这个模块正在做一个不能打断的动作；等它做完，或先 stop_all。",
    F.E_NO_MODULE: "这个口上没有模块或模块没就绪；用 list_modules 看现在装了什么。",
    F.E_NOT_READY: "模块还在上电、有故障，或缺标定（称重梁没标定、称重芯片没起来或夹爪力矩上限没核实时不能按力合拢；"
                   "力矩上限没核实时 hand_open 也禁止合拢，仅允许张开或保持；仅缺称重标定时仍可用 hand_open 按宽度张合）；"
                   "用 list_modules 看 detail。",
    F.E_PERMISSION: "这个操作只允许人在现场做。",
    F.E_TIMEOUT: "没按时做完，或没走到目标就停住了：多半是被东西挡住、负载太重或舵机没力。看一眼摄像头，绕开或放下东西再试。",
    F.E_CONFIRM: "要人在机器人跟前 10 秒内按一下背部确认键；没人按就不生效。",
    F.E_BLOCKED: "碰到东西、被挡住，或者前面没有地面，已经停下。message 里写了是哪边、还能往哪走。先 camera_snapshot 看一眼，"
                 "再往反方向退或绕开；不要原样重试。防撞圈一直报碰到、附近却没有东西，就请人检查。",
    F.E_BUS: "舵机没有应答或刚重启过（线松了、掉电、烧了）：动作已停，这个部位不能再动。看 robot_status 的 warnings："
             "关于它的那条没了再试，一直都在就请人检查接线和供电。",
}
HOT_HINT = "等它凉下来再动（robot_status 里看 temp_max_c）；急着放下东西可以 hand_open。反复过热说明负载太大或保持太久。"
FREE_DIRS = {"forward": "f", "forward_left": "fl", "left": "l", "back_left": "bl", "back": "b", "back_right": "br", "right": "r",
             "forward_right": "fr"}
SENSING_ZH = {
    "none": "没装感知系统：前面有没有东西、有没有台阶，机器人都不知道；车速限到 60 mm/s，要有人看着。",
    "starting": "感知系统正在启动（约 3 s），这期间不能开车。",
    "limited": "测距不能用：只剩防跌落和防撞圈，车速限到 100 mm/s；它要碰到东西才知道停。",
    "fault": "感知系统有故障，不能开车；请人检查。要把它挪开，由操作员开检修模式（rwc bench）。",
}
OFFLINE_OK = {"robot_status", "face", "say", "camera_snapshot"}      # 核心板断线时照样能用的工具
LINK_HINT = ("机器人电脑和核心板之间的线松了、核心板没电或在重启；后台每隔几秒自动重连。链路断开 1 秒，核心板会自己停下所有动作。"
             "过几秒再看 robot_status；一直连不上就请人检查。")


def _num(desc, lo=None, hi=None):
    s = {"type": "number", "description": desc}
    if lo is not None:
        s["minimum"] = lo
    if hi is not None:
        s["maximum"] = hi
    return s


def _obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


SIDE = {"type": "string", "enum": ["right", "left"], "description": "哪一侧（机器人自己的左右）/ robot's own side"}
XYZ = {"x": _num("mm，向机器人右为正 / + = robot's right", -700, 700),
       "y": _num("mm，向前为正 / + = forward", -700, 900),
       "z": _num("mm，离地高度 / height above the floor", 0, 1200)}

# 名字、说明、输入、最低角色、是否运动
TOOLS = [
    ("robot_status", "Robot state in one call: modules, battery, e-stop, arm/hand/base state, warnings. "
                     "一次看全机器人状态。", _obj({}), "observer", False),
    ("list_modules", "What is attached on each port and which tools it gives. 现在装了哪些模块、各有哪些工具。",
     _obj({}), "observer", False),
    ("look", "Turn the head. yaw + = to the robot's left, pitch + = up. 转头。",
     _obj({"yaw": _num("deg", -90, 90), "pitch": _num("deg", -35, 35)}, ["yaw", "pitch"]), "agent", True),
    ("look_at", "Point the head camera at a point (robot frame: origin on the floor under the robot, x right, y forward, "
                "z up, mm). 让头部摄像头对准一个点。", _obj(dict(XYZ), ["x", "y", "z"]), "agent", True),
    ("camera_snapshot", "Take one picture. 拍一张照片。",
     _obj({"camera": {"type": "string", "enum": ["head", "right_wrist", "left_wrist"]}}, ["camera"]), "agent", False),
    ("move_base", "Drive the base relative to where it is now; forward/left/turn happen together. "
                  "Max 1000 mm and 180° per call. It slows down and stops by itself for obstacles, drops and contact (E_BLOCKED); "
                  "black or clear objects may go unseen until touched. "
                  "底盘相对移动，一次最多 1 m、180°。遇到东西、台阶会自己减速停下并报 E_BLOCKED；黑色和透明的东西可能碰到才知道。",
     _obj({"forward_mm": _num("mm", -1000, 1000), "left_mm": _num("mm", -1000, 1000), "turn_deg": _num("deg，+ = 左转 / CCW", -180, 180),
           "speed_mm_s": _num("mm/s，默认 120", 20, AGENT["base_speed_max"])}, ["forward_mm", "left_mm", "turn_deg"]), "agent", True),
    ("arm_pose", "Move an arm to a named pose. 手臂到命名姿态。rest=收起 ready=准备 reach=前伸 table=够桌面 "
                 "handover=递东西 hold=平举 wave=挥手 down=下垂",
     _obj({"arm": SIDE, "pose": {"type": "string", "enum": list(kin.POSES)}}, ["arm", "pose"]), "agent", True),
    ("arm_reach", "Move the tool tip (fingertip center / suction cup / stylus tip / mount face) to a point in the robot frame. "
                  + kin.WORKSPACE_EN + " dry_run=true only checks (reach, collisions, the other arm, tilt) and moves nothing. "
                  "工具尖端到一个点；dry_run 只检查不动。" + kin.WORKSPACE_ZH,
     _obj(dict(XYZ, arm=SIDE, approach={"type": "string", "enum": ["down", "forward", "any"]}, dry_run={"type": "boolean"}),
          ["arm", "x", "y", "z"]), "agent", True),
    ("arm_joints", "Set the five joint angles directly (deg). s1 shoulder pitch, s2 shoulder roll, s3 elbow, s4 wrist pitch, "
                   "s5 wrist roll. 直接给五个关节角。",
     _obj({"arm": SIDE, **{j: _num(f"deg {lo:g}…{hi:g}", lo, hi) for j, (lo, hi) in kin.ARM_LIMITS.items()}},
          ["arm", *kin.JOINTS]), "agent", True),
    ("hand_open", "Open the gripper to a width (default fully open) or stop suction. 张开手 / 停吸。",
     _obj({"hand": SIDE, "width_mm": _num("mm", 0, 56)}, ["hand"]), "agent", True),
    ("hand_grasp", "Close until the grip force is reached (gripper) or suck until sealed (suction hand). Reports whether it "
                   "is holding something. 抓：夹到设定力，或吸到密封。",
     _obj({"hand": SIDE, "force_n": _num("N，默认 8", 1, AGENT["grip_force_max"])}, ["hand"]), "agent", True),
    ("hand_release", "Let go: open the gripper by 20 mm / release vacuum. 松手。", _obj({"hand": SIDE}, ["hand"]), "agent", True),
    ("tap_at", "Tap a touchscreen point with the stylus tool (only when the stylus is on that wrist). surface=upright: a "
               "screen standing up facing the robot, straight in front of that arm, 500-700 mm high and 350-380 mm in front "
               "(y); surface=flat: a phone lying on a stand 250-320 mm high, 120-170 mm in front of that shoulder, beside the "
               "base. Comes in from 15 mm away and presses 3 mm into the spring tip. 用触控笔点一下：竖放的屏幕离地 50–70 cm、"
               "在该臂正前方 35–38 cm；平放的手机要在 25–32 cm 高的小台上、肩前 12–17 cm。",
     _obj(dict(XYZ, arm=SIDE, surface={"type": "string", "enum": ["upright", "flat"]},
               hold_ms=_num("ms，默认 80；长按给 600", 40, 1500)), ["arm", "x", "y", "z"]), "agent", True),
    ("face", "Show an expression and/or a short text on the face screen. 面部表情和短字。",
     _obj({"expression": {"type": "string", "enum": list(EXPRESSIONS)}, "text": {"type": "string", "maxLength": 64}}), "agent", False),
    ("say", "Speak a sentence through the head speaker. 说一句话。", _obj({"text": {"type": "string", "maxLength": 200}}, ["text"]),
     "agent", False),
    ("stop_all", "Stop every motion now. Always allowed. 立刻停下所有动作（任何时候都可用）。", _obj({}), "observer", False),
]
TOOL_INDEX = {t[0]: t for t in TOOLS}


class Robot:
    def __init__(self, client: CoreClient, registry: Registry, face, cameras, audit: Audit | None = None,
                 sim=False, name="rwc-h1a"):
        self.c = client
        self.reg = registry
        self.face = face
        self.cameras = cameras
        self.audit = audit or Audit(None)
        self.sim = sim
        self.name = name
        self.ports = {}
        self.core = {}
        self.manifests = {}
        self.extra_tools = {}           # 生成的 v2 工具：name -> (port, kind, action, schema, desc)
        self.events = deque(maxlen=500)
        self.ev_seq = 0
        self.cond = threading.Condition()
        self.rate = RateLimiter()
        self.overload = Overload()
        self.retracting = set()
        self.on_long_press = None
        self.is_pairing = lambda: False          # robotd 接到 auth.pairing_open：配对窗口开着时不给 agent 拍照，并锁定 face
        self._confirm_lock = threading.Lock()
        self._confirming = 0                     # 正在等待物理确认（physical_confirm / resume / operator 配对）的计数
        self._confirm_until = 0.0                # 来自外部直连的 confirm_requested 兜底锁定期
        self.boot_id = secrets.token_hex(4)      # 每次启动换一个：事件流据此知道机器人重启过
        self._seen = {}                          # 调用者 → 已经带给它的最后一个告警事件号
        self.tools_version = 0
        self.loop = None
        self._subs = []
        self._bg = []
        self._refresh_lock = asyncio.Lock()     # 插拔事件会连着来：刷新一次只跑一个，否则旧订阅会漏退
        self._arm_lock = asyncio.Lock()         # 保护双臂运动“路径检查 + 目标登记”临界区（不跨 await _run 持有）
        self._arm_plans = {}                    # side -> (token, q_start, q_target)：活动目标，防双臂并发空中相撞
        self._offline = False                   # 核心板断着
        self._say_lock = threading.Lock()
        self._say_gen = 0                       # 说话表情代际号，防止旧定时器或旧回收回调覆盖新表情
        self._say_timer = None
        self._say_duration = estimate_speech_s  # 可注入时长估算函数，便于单测确定性验证

    def close(self):
        """取消后台任务与说话表情回退定时器。"""
        self._cancel_say_timer()
        for t in self._bg:
            t.cancel()
        self._bg.clear()

    def _cancel_say_timer(self):
        with self._say_lock:
            self._say_gen += 1
            gen = self._say_gen
            t = self._say_timer
            self._say_timer = None
        if t is not None:
            t.cancel()
        return gen

    def _finish_say(self, gen):
        with self._say_lock:
            if gen != self._say_gen:
                return
            self._say_gen += 1
            t = self._say_timer
            self._say_timer = None
        if t is not None:
            t.cancel()
        if not self.is_pairing() and not self.is_confirming() and getattr(self.face, "state", {}).get("expr") == "speaking":
            self.face.expression("neutral")

    # ------------------------------------------------------------ 启动和状态
    async def start(self):
        self.loop = asyncio.get_running_loop()
        self.c.on_event(self._on_core_event)
        self.c.on_hello(self._after_hello)
        self.c.on_down(self._on_core_down)
        if self.c.ready:
            await self._refresh_until_done()        # 刷新到一半断了的话，_on_core_down 已经报过
        else:
            self._on_core_down()                    # 核心板还没连上：接口先开着，连上后 _after_hello 会刷新
        self._bg.append(asyncio.ensure_future(self._supervise()))
        self.face.expression("neutral")

    async def _after_hello(self, hello):
        await self._refresh_and_notify()            # 重新握手后模块可能变了：通知 agent 重新取工具表
        if not self.c.ready:                        # 刷新到一半又断了：下次连上再说
            return
        if self._offline:
            self._offline = False
            self._push_event({"event": "core_online", "source": "robot", "severity": "info", "data": {}})
        if not (hello or {}).get("safe_stop") and not self._face_locked():
            self.face.expression("neutral")         # 断线、失联保护停止都已解除

    def _on_core_down(self):
        if self._offline:                           # 口打得开、核心板不回话时，每次重试都会走到这里：只报一次
            return
        self._offline = True
        self._cancel_say_timer()
        self.face.expression("error")
        self._push_event({"event": "core_offline", "source": "robot", "severity": "critical", "data": {}})

    async def refresh(self):
        async with self._refresh_lock:
            await self._refresh_locked()

    async def _refresh_locked(self):
        prev_keys = {pid: m.key for pid, m in self.manifests.items()}
        r = await self.c.list_ports()
        self.core = r.get("core", {})
        self.ports = {p["port"]: p for p in r["ports"]}
        self.manifests, self.extra_tools = {}, {}
        for pid, p in self.ports.items():
            if p.get("state") == "ready":
                m, _ = self.reg.find(p["vid"], p["pid"], p.get("digest"))
                if m:
                    self.manifests[pid] = m
                    if m.key not in KNOWN:
                        for name, desc, schema, (kind, aid) in module_tools(pid, m):
                            self.extra_tools[name] = (pid, kind, aid, schema, desc)
        for sid in self._subs:                       # 同一会话里重订前先退订旧的（新会话核心已清空，退订无害）
            try:
                await self.c.unsubscribe(sid)
            except (CoreError, asyncio.TimeoutError):
                pass
        self.c.subs.clear()
        self._subs = []
        for pid in set(prev_keys) | set(self.manifests):
            cur = self.manifests[pid].key if pid in self.manifests else None
            if prev_keys.get(pid) != cur:
                self.c.state.pop(pid, None)
        for pid, m in self.manifests.items():
            if m.props:
                try:
                    self._subs.append(await self.c.subscribe(pid, None, rate_hz=10.0, caller="agent"))
                    if not self.c.state.get(pid):                     # 新来的、刚连上的先读一次：不等第一条遥测，刷新完就有各关节的角度
                        await self.c.read(pid, None, caller="agent")
                except CoreError as e:
                    log.warning("订阅或读口 %s 失败：%s", pid, e)
        self.tools_version += 1

    def _push_event(self, ev):
        with self.cond:
            self.ev_seq += 1
            ev = dict(ev, id=self.ev_seq, ts=time.time(), boot=self.boot_id)
            if isinstance(ev.get("port"), int) and ev["port"] >= 0:
                ev["module"] = PORT_NAMES.get(ev["port"], f"port{ev['port']}")
            self.events.append(ev)
            self.cond.notify_all()

    def _on_core_event(self, ev):
        self._push_event(ev)
        name = ev.get("event")
        if name in ("port_attached", "port_detached", "resumed", "overcurrent") or (ev.get("data") or {}).get("power_off"):
            asyncio.ensure_future(self._refresh_and_notify())
        if name == "confirm_long_press" and self.on_long_press:
            self._cancel_say_timer()
            with self._confirm_lock:
                self._confirm_until = 0.0
            self.on_long_press()
        elif name in ("estop_pressed", "safe_stop"):
            self._cancel_say_timer()
            self.face.expression("error")
        elif name == "resumed":
            self._cancel_say_timer()
            with self._confirm_lock:
                self._confirm_until = 0.0
            self.face.expression("neutral")
        elif name == "confirm_requested":
            with self._confirm_lock:
                if self._confirming == 0:
                    self._confirm_until = time.monotonic() + 10.0
            self.face.text((ev.get("data") or {}).get("note") or "请按背部确认键", 10)

    async def _refresh_until_done(self):
        """刷新模块表和订阅。丢了一条应答就隔 0.5 s 再来，否则没订上的口会一直没有角度和温度；
        链路断了就不再试（返回 False），重新连上时会从头刷新。"""
        while True:
            try:
                await self.refresh()
                return True
            except (CoreError, asyncio.TimeoutError) as e:
                log.warning("刷新模块表没做完：%s", e or type(e).__name__)
                if not self.c.ready:
                    return False
                await asyncio.sleep(0.5)

    async def _refresh_and_notify(self):
        if not await self._refresh_until_done():
            return
        self._push_event({"event": "tools_changed", "source": "robot", "severity": "info", "data": {"version": self.tools_version}})

    def events_since(self, last_id, timeout=15.0):
        with self.cond:
            if not any(e["id"] > last_id for e in self.events):
                self.cond.wait(timeout)
            return [e for e in self.events if e["id"] > last_id]

    def state(self, port):
        return self.c.state.get(port, {})

    def arm_q(self, side):
        st = self.state(ARM_PORT[side])
        try:
            return [float(st[f"q_{j}"]) for j in kin.JOINTS]
        except KeyError:
            return list(kin.POSES["rest"])

    def tool_of(self, side):
        m = self.manifests.get(HAND_PORT[side])
        return m

    def tool_offset(self, side):
        """工具中心点到腕口对接面的距离。手部清单有 tcp_by_kit 时，按手上报的 fingertip_kit 取（夹爪换软指后抓取中心外移）。"""
        m = self.tool_of(side)
        if not m:
            return 0.0
        by_kit = m.x_tool.get("tcp_by_kit") or {}
        kit = self.state(HAND_PORT[side]).get("fingertip_kit") if by_kit else None
        if kit in by_kit:
            return float(by_kit[kit][2])
        return float(m.x_tool.get("tcp_offset_mm", [0, 0, 0])[2])

    def holding(self, side):
        return bool(self.state(HAND_PORT[side]).get("holding"))

    def tilt(self):
        return float(self.state(3).get("tilt", 0.0) or 0.0)

    # ------------------------------------------------------------ 工具表
    def tool_specs(self, role="agent"):
        lvl = ROLES.get(role, 0)
        out = []
        for name, desc, schema, need, _motion in TOOLS:
            if ROLES[need] > lvl or not self._tool_available(name):
                continue
            out.append({"name": name, "description": desc, "inputSchema": schema})
        if lvl >= ROLES["agent"]:
            for name, (pid, kind, aid, schema, desc) in self.extra_tools.items():
                out.append({"name": name, "description": f"[{PORT_NAMES.get(pid)}] {desc}", "inputSchema": schema})
        return out

    def _tool_available(self, name):
        if name in ("look", "look_at"):
            return 0 in self.manifests
        if name == "move_base":
            return 3 in self.manifests
        if name.startswith("arm_"):
            return 1 in self.manifests or 2 in self.manifests
        if name.startswith("hand_"):
            return any(self.manifests.get(p) and self.manifests[p].key in ("hand-p1", "hand-v1") for p in (4, 5))
        if name == "tap_at":
            return any(self.manifests.get(p) and self.manifests[p].key == "tool-t1" for p in (4, 5))
        return True

    # ------------------------------------------------------------ 调用入口
    async def call(self, name, args, who=None):
        who = who or {"name": "local", "role": "agent"}
        t0 = time.monotonic()
        args = dict(args or {})
        try:
            spec = TOOL_INDEX.get(name)
            if spec is None and name not in self.extra_tools:
                raise ToolError("E_UNKNOWN_TOOL", f"没有工具 {name}", "先调 list_modules 或重新获取工具列表。")
            need = spec[3] if spec else "agent"
            if ROLES.get(who.get("role"), 0) < ROLES[need]:
                raise ToolError("E_PERMISSION", f"{who.get('role')} 角色不能调用 {name}", "需要 agent 角色的令牌。")
            if name == "camera_snapshot" and self.is_pairing() and ROLES.get(who.get("role"), 0) < ROLES["operator"]:
                raise ToolError("E_BUSY", "配对窗口开着，这期间不能拍照", "配对码显示在面部屏上；等配对结束（最多 120 秒）再拍。")
            if name not in OFFLINE_OK and not getattr(self.c, "ready", True):
                raise LinkDown()
            if name != "stop_all":
                self.rate.check(who.get("id") or f"name:{who.get('name', '?')}", name)
            if spec:
                _validate(spec[2], args)
                res = await getattr(self, "_t_" + name)(**args)
            else:
                res = await self._extra(name, args)
            res = dict({"ok": True}, **(res or {}))
            alerts = self._alerts_for(who.get("name", "?"))
            if alerts:
                res["alerts"] = alerts
            self.audit.write(who=who.get("name"), role=who.get("role"), tool=name, args=args, ok=True,
                             ms=int((time.monotonic() - t0) * 1000))
            return res
        except (ToolError, SafetyError, CameraError) as e:
            err = ToolError(e.code, e.message, e.hint)
        except LinkDown:
            err = ToolError("E_LINK", "机器人电脑和核心板之间的链路断着", LINK_HINT)
        except CoreError as e:
            err = ToolError(F.ERR_NAMES.get(e.code, str(e.code)), str(e), HINTS.get(e.code, ""))
        except asyncio.TimeoutError:
            err = ToolError("E_TIMEOUT", "等核心板回应超时", "看 robot_status；如果链路断了，机器人会自己保护停止。")
        self.audit.write(who=who.get("name"), role=who.get("role"), tool=name, args=args, ok=False, code=err.code,
                         ms=int((time.monotonic() - t0) * 1000))
        raise err

    def _alerts_for(self, caller):
        """这个调用者上次调用以来新出的告警（warning/critical），最多 5 条：不看事件流的 agent 也能在下一个结果里看到。"""
        with self.cond:
            last = self._seen.get(caller, self.ev_seq if caller not in self._seen else 0)
            new = [e for e in self.events if e["id"] > last and e.get("severity") in ("warning", "critical")]
            self._seen[caller] = self.ev_seq
        return [{"event": e.get("event"), "module": e.get("module"), "severity": e.get("severity"), "data": e.get("data", {}),
                 "age_s": round(time.time() - e["ts"])} for e in new[-5:]]

    async def _run(self, port, action, args, timeout=None, caller="agent"):
        m = self.manifests.get(port)
        if m is None:
            raise ToolError("E_NO_MODULE", f"{PORT_NAMES.get(port)} 没有就绪的模块", HINTS[F.E_NO_MODULE])
        to = timeout or (m.actions.get(action, {}).get("timeout_ms", 10000) / 1000.0 + 2.0)
        call = await self.c.invoke(port, action, args, caller=caller)
        done = await asyncio.wait_for(call.done, to)
        if done.get("status") == "rejected":
            code, why = done.get("code", F.E_INTERNAL), done.get("detail") or "核心板拒绝"
            raise ToolError(F.ERR_NAMES.get(code, str(code)), why, HOT_HINT if "过热" in why else HINTS.get(code, ""))
        if done.get("status") != "done":
            r = done.get("result") or {}
            code = done.get("code", F.OK)
            reason = r.get("reason") or r.get("detail") or r.get("note") or F.ERR_NAMES.get(code, "")
            if done.get("status") == "failed" and code not in (F.OK, None):       # 核心按条件拒绝（缺标定等）：给原因和对应提示
                raise ToolError(F.ERR_NAMES.get(code, str(code)), f"{action} 没做成：{reason}", HINTS.get(code, ""))
            raise ToolError("E_ABORTED" if done.get("status") == "aborted" else "E_FAILED",
                            f"{action} 没做完（{done.get('status')}：{reason}）",
                            "被 stop_all 或新指令打断就重新下；被保护停止就先看 robot_status。")
        out = {"result": done.get("result", {})}
        if call.ack.get("status") == "clamped":
            out["note"] = "部分参数超过上限，已按上限执行：" + call.ack.get("detail", "")
        return out

    # ------------------------------------------------------------ 各工具
    async def _t_robot_status(self):
        st = {"robot": self.name, "simulated": self.sim, "battery_v": self.core.get("vbat"),
              "estop": self.core.get("estop", False), "safe_stop": self.core.get("safe_stop", []),
              "face": getattr(self.face, "face_type", None), "core_connected": getattr(self.c, "ready", True),
              "modules": {}, "warnings": []}
        r = None
        if st["core_connected"]:
            try:
                r = await self.c.list_ports()
            except LinkDown:                             # 正问着，线断了：和没连上一样回
                st["core_connected"] = False
        if r is None:
            st.update(battery_v=None, estop=None, safe_stop=[], arms={}, hands={})
            st["warnings"].append("核心板没连上，看不到各部位的状态，也动不了。" + LINK_HINT)
            st["recent_alerts"] = self._recent_alerts()
            return st
        self.core = r.get("core", self.core)
        st.update(battery_v=self.core.get("vbat"), estop=self.core.get("estop"), safe_stop=self.core.get("safe_stop", []))
        for k in ("estop_fault", "bench_s"):                                    # 平时没有这两项
            if self.core.get(k):
                st[k] = self.core[k]
        if "ibat_ma" in self.core:
            st["battery_current_ma"] = self.core["ibat_ma"]
        if self.core.get("power_derated"):
            st["power_derated"] = True
        for p in r["ports"]:
            st["modules"][PORT_NAMES[p["port"]]] = {"model": p.get("model"), "state": p["state"]}
            if p.get("detail"):
                st["modules"][PORT_NAMES[p["port"]]]["detail"] = p["detail"]
                st["warnings"].append(f"{PORT_NAMES[p['port']]}：{p['detail']}")
        if 0 in self.manifests:
            h = self.state(0)
            st["head"] = {"yaw": _r(h.get("yaw")), "pitch": _r(h.get("pitch"))}
        st["arms"], st["hands"] = {}, {}
        for side, port in ARM_PORT.items():
            if port in self.manifests:
                q = self.arm_q(side)
                s = self.state(port)
                tcp = kin.arm_chain(q, side, self.tool_offset(side))["tcp"]
                st["arms"][side] = {"joints": dict(zip(kin.JOINTS, map(_r, q))), "tool_tip_mm": [round(v) for v in tcp],
                                    "load_max_pct": _r(max(abs(s.get(f"load_{j}", 0) or 0) for j in kin.JOINTS)),
                                    "temp_max_c": _r(max(s.get(f"temp_{j}", 0) or 0 for j in kin.JOINTS))}
            hp = HAND_PORT[side]
            if hp in self.manifests:
                m, s = self.manifests[hp], self.state(hp)
                kind = {"hand-p1": "gripper", "hand-v1": "suction", "tool-t1": "stylus", "tool-g1": "mount"}.get(m.key, m.model)
                h = {"type": kind, "model": m.model}
                for k in ("opening", "grip_force", "holding", "fingertip_kit", "vacuum"):
                    if k in s and k in m.props:
                        h[k] = _r(s[k]) if isinstance(s[k], float) else s[k]
                st["hands"][side] = h
        if 3 in self.manifests:
            b = self.state(3)
            st["base"] = {"odom": {"x_mm": _r(b.get("odom_x")), "y_mm": _r(b.get("odom_y")), "yaw_deg": _r(b.get("odom_yaw"))},
                          "tilt_deg": _r(b.get("tilt")), "moving": bool(b.get("busy"))}
            self._sensing_status(st, b)
        if st.get("estop_fault"):
            st["warnings"].append(f"急停要检修：{st['estop_fault']}。修好并完整地按一次、旋开一次急停之前，不能恢复。")
        if st["estop"]:
            st["warnings"].append("急停被按下：所有动作不可用，需要人到现场处理。")
        elif list(st["safe_stop"]) == ["host_timeout"]:
            st["warnings"].append("链路刚断过（host_timeout）：重新连上后会自己解除，稍等再查。")
        elif st["safe_stop"]:
            st["warnings"].append("保护停止中（" + ",".join(st["safe_stop"]) + "）：要人到现场检查，再由操作员恢复"
                                  "（rwc resume，并在 10 秒内按背部确认键）。")
        v = st.get("battery_v") or 0
        if v and v < BATTERY["warn_v"]:
            st["warnings"].append(f"电量低（{v:.1f} V）：低于 {BATTERY['cutoff_v']:.1f} V 会自动保护停止，请尽快充电。")
        if st.get("power_derated"):
            st["warnings"].append("母线持续电流偏高（≥ 15 A）：核心板已启动热降速保护（50% 速度）。")
        for side in sorted(self.overload.temp_latched):
            st["warnings"].append(self._hot_text(side))
        if self.tilt() > AGENT["tilt_no_reach"]:
            st["warnings"].append(f"机身倾斜 {self.tilt():.1f}°：不许伸臂。")
        if self.is_pairing():
            st["warnings"].append("配对窗口开着：这期间 agent 不能拍照，face 工具已锁定。")
        st["recent_alerts"] = self._recent_alerts()
        return st

    def _sensing_status(self, st, b):
        """底盘周围有什么、感知系统好不好。"""
        g = b.get("guard")
        if g is None:
            return
        st["base"]["sensing"] = g
        if g == "ok":                                    # 1020 = 约 1 m 内没看到东西
            st["base"]["free_mm"] = {k: _r(b.get(f"free_{p}")) for k, p in FREE_DIRS.items()}
        if st.get("bench_s"):
            st["warnings"].append(f"检修模式还剩 {st['bench_s']} s：避障、防跌落、防撞都不起作用，车速限到 60 mm/s，要有人看着。")
        elif g != "ok":
            st["warnings"].append(SENSING_ZH.get(g, f"感知系统：{g}"))
        hit = guard.hoods_text(int(b.get("edge") or 0), int(b.get("bump") or 0)) if g in ("ok", "limited") else ""
        if hit:
            st["warnings"].append(f"底盘：{hit}。只能往反方向退。")

    def _recent_alerts(self):
        with self.cond:
            evs = [e for e in self.events if e.get("severity") in ("warning", "critical") and time.time() - e["ts"] < 600]
        return [{"event": e.get("event"), "module": e.get("module"), "severity": e.get("severity"),
                 "data": e.get("data", {}), "age_s": round(time.time() - e["ts"])} for e in evs[-5:]]

    def _hot_text(self, side):
        t = max(self.state(ARM_PORT[side]).get(f"temp_{j}", 0) or 0 for j in kin.JOINTS)
        return f"{'右' if side == 'right' else '左'}臂过热（{t:.0f} °C），降到 {AGENT['temp_retract_clear']:.0f} °C 以下才接受动作"

    async def _t_list_modules(self):
        out = []
        for pid in sorted(self.ports):
            p = self.ports[pid]
            m = self.manifests.get(pid)
            d = {"port": pid, "slot": PORT_NAMES[pid], "state": p["state"], "model": p.get("model")}
            if p.get("detail"):
                d["detail"] = p["detail"]
            if m:
                d["name"] = m.name.get("zh")
                d["manifest_version"] = m.version
                d["tools"] = [n for n, v in self.extra_tools.items() if v[0] == pid] if m.key not in KNOWN else \
                    {"head-h1a": ["look", "look_at", "camera_snapshot"], "arm-h1a": ["arm_pose", "arm_reach", "arm_joints"],
                     "base-h1a": ["move_base"], "hand-p1": ["hand_open", "hand_grasp", "hand_release"],
                     "hand-v1": ["hand_open", "hand_grasp", "hand_release"], "tool-t1": ["tap_at"], "tool-g1": []}[m.key]
                if m.key == "hand-p1":
                    d["fingertip_kit"] = self.state(pid).get("fingertip_kit", "hard")
            out.append(d)
        return {"modules": out}

    async def _t_look(self, yaw, pitch):
        return await self._run(0, "look", {"yaw": float(yaw), "pitch": float(pitch), "speed": AGENT["head_speed"]})

    async def _t_look_at(self, x, y, z):
        yaw, pitch = kin.head_look_at((x, y, z))
        r = await self._t_look(yaw, pitch)
        r["head"] = {"yaw": round(yaw, 1), "pitch": round(pitch, 1)}
        return r

    async def _t_camera_snapshot(self, camera):
        if CAMERA_MODULE[camera] not in self.manifests:
            where = {"head": "头部模块", "right_wrist": "右臂模块", "left_wrist": "左臂模块"}[camera]
            raise ToolError("E_NO_MODULE", f"{camera} 摄像头不在：{where}没装或没就绪", HINTS[F.E_NO_MODULE])
        img, mime, info = await asyncio.get_running_loop().run_in_executor(None, self.cameras.snapshot, camera)
        out = {"camera": camera, "mime": mime, "image": img, "info": info}
        if info.get("dark"):
            out["note"] = ("画面几乎全黑：隐私面的遮板可能合上了，或镜头被挡。" if getattr(self.face, "face_type", "") == "F2"
                           else "画面几乎全黑：镜头可能被挡，或环境太暗。")
        return out

    async def _t_move_base(self, forward_mm, left_mm, turn_deg, speed_mm_s=None):
        if math.hypot(forward_mm, left_mm) > 1000:
            raise ToolError("E_LIMIT", "一次最多走 1000 mm", "分几次走，每次之间看一眼摄像头。")
        if self.tilt() > AGENT["tilt_no_drive"]:
            raise ToolError("E_TILT", f"机身倾斜 {self.tilt():.1f}°，不许开车", "请人检查地面和机器人。")
        v = float(speed_mm_s or AGENT["base_speed_default"])
        note = None
        loaded = [s for s in ARM_PORT if ARM_PORT[s] in self.manifests and
                  (tcp_radius(self.arm_q(s), s, self.tool_offset(s)) > AGENT["reach_radius"] or self.holding(s))]
        if loaded and v > AGENT["base_speed_loaded"]:
            v = AGENT["base_speed_loaded"]
            note = f"{'、'.join(loaded)} 臂伸出或拿着东西，车速降到 {v:.0f} mm/s。"
        r = await self._run(3, "move_relative", {"dx": -float(left_mm), "dy": float(forward_mm), "dyaw": float(turn_deg),
                                                  "speed": v, "yaw_rate": AGENT["base_yaw_rate"]})
        if note:
            r["note"] = note
        return r

    def _arm_check(self, side, q1, protective=False):
        """动之前的全部检查：模块在不在、过热、关节范围、一路上的禁区和另一只手臂（含活动目标轨迹）、倾斜。有问题抛 ToolError。
        protective：自动收臂，过热时也要能收。"""
        port = ARM_PORT[side]
        if port not in self.manifests:
            raise ToolError("E_NO_MODULE", f"{side} 臂不在", HINTS[F.E_NO_MODULE])
        if any(f"q_{j}" not in self.state(port) for j in kin.JOINTS):
            raise ToolError("E_NOT_READY", f"还没收到 {side} 臂的关节角，不知道它现在在哪", "过一秒再试。")
        if side in self.overload.temp_latched and not protective:
            raise ToolError("E_LIMIT", self._hot_text(side), HOT_HINT)
        if not kin.within_limits(q1):
            raise ToolError("E_LIMIT", "关节角超出范围",
                            "范围（度）：" + "，".join(f"{j} {lo:g}…{hi:g}" for j, (lo, hi) in kin.ARM_LIMITS.items()))
        tool = self.tool_offset(side)
        other = "left" if side == "right" else "right"
        other_q = self.arm_q(other) if ARM_PORT[other] in self.manifests else None
        plan = self._arm_plans.get(other)
        other_target = plan[2] if (other_q is not None and plan is not None) else None
        hit = path_check(self.arm_q(side), q1, side, tool, other_q, self.tool_offset(other),
                         other_target=other_target)
        if hit:
            raise ToolError("E_KEEP_OUT", f"这一步会碰到：{_hits_text(hit[1])}", "换一个中间姿态（先 arm_pose ready），或换个目标点。")
        if tcp_radius(q1, side, tool) > AGENT["reach_radius"] and self.tilt() > AGENT["tilt_no_reach"]:
            raise ToolError("E_TILT", f"机身倾斜 {self.tilt():.1f}°，不许伸臂", "先让底盘回到平地。")
        return port, tool

    async def _arm_to(self, side, q1, speed=None, protective=False):
        q1 = [float(v) for v in q1]
        tok = object()
        async with self._arm_lock:
            port, tool = self._arm_check(side, q1, protective)
            q0 = self.arm_q(side)
            sp = min(float(speed or arm_speed(q0, q1, side, tool)), AGENT["arm_speed_max"])
            if self.holding(side):
                sp = min(sp, AGENT["arm_speed_loaded"])
            slow = escaping(q0, side, tool)
            if slow:
                sp = min(sp, AGENT["arm_speed_escape"])
            self._arm_plans[side] = (tok, list(q0), list(q1))
        try:
            # 自动收臂是上位机自己的保护动作，不是 agent 的指令，以 human 身份发：核心板的过热锁定只拦 agent
            r = await self._run(port, "move_joints", dict(zip(kin.JOINTS, q1), speed=sp, duration_ms=200.0),
                                caller="human" if protective else "agent")
        finally:
            cur = self._arm_plans.get(side)
            if cur is not None and cur[0] is tok:
                self._arm_plans.pop(side, None)
        if slow:
            r["note"] = (r.get("note", "") + " " if r.get("note") else "") + "起步时臂贴着机身，先慢速离开。"
        return r

    async def _t_arm_pose(self, arm, pose):
        return await self._arm_to(arm, list(kin.POSES[pose]))

    async def _t_arm_joints(self, arm, **q):
        return await self._arm_to(arm, [float(q[j]) for j in kin.JOINTS])

    async def _t_arm_reach(self, arm, x, y, z, approach="any", dry_run=False):
        d = {"down": (0.0, 0.0, -1.0), "forward": (0.0, 1.0, 0.0)}.get(approach)
        q, pe, ae = await asyncio.get_running_loop().run_in_executor(
            None, lambda: kin.arm_ik((x, y, z), arm, d, self.arm_q(arm), self.tool_offset(arm)))
        joints = dict(zip(kin.JOINTS, map(_r, q)))
        if pe > 5.0 or (d and ae > 10.0):
            c = kin.arm_chain(q, arm, self.tool_offset(arm))["tcp"]
            err = ToolError("E_UNREACHABLE", f"够不到（差 {pe:.0f} mm，朝向差 {ae:.0f}°）",
                            f"最近能到 {[round(v) for v in c]}。{kin.WORKSPACE_ZH}把底盘挪近（move_base），或改 approach。")
            if dry_run:
                return {"reachable": False, "code": err.code, "problem": err.message, "hint": err.hint}
            raise err
        if dry_run:                                  # 和真动一样的检查，只是不动
            try:
                async with self._arm_lock:
                    self._arm_check(arm, list(q))
            except ToolError as e:
                return {"reachable": False, "joints": joints, "code": e.code, "problem": e.message, "hint": e.hint}
            return {"reachable": True, "joints": joints}
        r = await self._arm_to(arm, list(q))
        r["joints"] = joints
        return r

    def _hand(self, side):
        port = HAND_PORT[side]
        m = self.manifests.get(port)
        if m is None:
            raise ToolError("E_NO_MODULE", f"{side} 腕口没有手", HINTS[F.E_NO_MODULE])
        return port, m

    async def _t_hand_open(self, hand, width_mm=56.0):
        port, m = self._hand(hand)
        if m.key == "hand-p1":
            return await self._run(port, "open", {"width": float(width_mm), "speed": 30.0})
        if m.key == "hand-v1":
            return await self._run(port, "release", {})
        hint = "腕上是触控笔：用 tap_at。" if m.key == "tool-t1" else "这个腕上工具没有张合动作；用 list_modules 查看。"
        raise ToolError("E_UNSUPPORTED", f"{m.model} 不是手", hint)

    async def _t_hand_grasp(self, hand, force_n=None):
        port, m = self._hand(hand)
        if m.key == "hand-p1":
            f = float(force_n or AGENT["grip_force_default"])
            note = None
            if self.state(port).get("fingertip_kit") == "finray" and f > AGENT["finray_force_max"]:
                f, note = AGENT["finray_force_max"], "装的是软指，夹持力按 8 N 封顶。"
            r = await self._run(port, "close_to_force", {"force": f, "speed": 20.0})
            if not r["result"].get("holding"):
                r["note"] = "合拢到底也没碰到东西：没抓到。看一眼腕部摄像头再调位置。"
            elif note:
                r["note"] = note
            return r
        if m.key == "hand-v1":
            return await self._run(port, "grip", {"target": -40000.0, "hold_s": 60.0})
        hint = "腕上是触控笔：用 tap_at。" if m.key == "tool-t1" else "这个腕上工具没有抓取动作；用 list_modules 查看。"
        raise ToolError("E_UNSUPPORTED", f"{m.model} 不能抓", hint)

    async def _t_hand_release(self, hand):
        port, m = self._hand(hand)
        if m.key == "hand-p1":
            w = float(self.state(port).get("opening", 0.0) or 0.0)
            return await self._run(port, "open", {"width": min(56.0, w + 20.0), "speed": 30.0})
        return await self._t_hand_open(hand)

    async def _t_tap_at(self, arm, x, y, z, surface="upright", hold_ms=80.0):
        port, m = self._hand(arm)
        if m.key != "tool-t1":
            raise ToolError("E_UNSUPPORTED", f"{arm} 腕上不是触控笔（是 {m.model}）", "请人把触控笔装到这一侧腕口。")
        press, standoff = 3.0, 15.0                    # 压进弹簧笔头 3 mm（行程 6 mm，约 2.11 N = 0.33 N/mm × (3.4 + 3.0) mm）；从 15 mm 外进来
        if surface == "flat":
            d, off = (0.0, 0.0, -1.0), (0.0, 0.0, 1.0)   # 从上往下点
        else:
            d, off = (0.0, 1.0, 0.0), (0.0, -1.0, 0.0)   # 从屏幕前面往前点
        start = tuple(p + standoff * o for p, o in zip((x, y, z), off))
        touch = tuple(p - press * o for p, o in zip((x, y, z), off))
        await self._reach_slow(arm, start, d, speed=None)
        r = await self._reach_slow(arm, touch, d, speed=20.0)
        await asyncio.sleep(float(hold_ms) / 1000.0)
        await self._reach_slow(arm, start, d, speed=20.0)
        return {"tapped": [x, y, z], "surface": surface, "press_mm": press, "result": r.get("result")}

    async def _reach_slow(self, arm, p, d, speed=20.0):
        q, pe, ae = await asyncio.get_running_loop().run_in_executor(
            None, lambda: kin.arm_ik(p, arm, d, self.arm_q(arm), self.tool_offset(arm)))
        if pe > 3.0 or ae > 8.0:
            where = "竖着放、离地 50–70 cm、在该臂正前方 35–38 cm" if d[1] > 0 else "平放在 25–32 cm 高的小台上、肩前 12–17 cm"
            raise ToolError("E_UNREACHABLE", f"点不到这个位置（差 {pe:.0f} mm，朝向差 {ae:.0f}°）",
                            f"屏幕要{where}；可以 move_base 挪近一点。")
        return await self._arm_to(arm, list(q), speed=speed)

    @contextmanager
    def confirm_guard(self):
        """标记正在等待背部确认键：期间锁定外部 face 工具，防止覆盖屏上提示。"""
        with self._confirm_lock:
            self._confirming += 1
        try:
            yield
        finally:
            with self._confirm_lock:
                self._confirming -= 1

    def is_confirming(self):
        with self._confirm_lock:
            return self._confirming > 0 or time.monotonic() < self._confirm_until

    def _face_locked(self):
        if self.is_pairing():
            return "配对窗口开着，这期间不能调用 face"
        if self.is_confirming():
            return "正在等待背部确认键，这期间不能调用 face"
        return None

    async def _t_face(self, expression=None, text=None):
        why = self._face_locked()
        if why:
            raise ToolError("E_BUSY", why, "屏上正在显示配对码或确认提示；等配对或确认结束后再调用。")
        if expression:
            self._cancel_say_timer()
            self.face.expression(expression)
        if text is not None:
            self.face.text(text, 8)
        return {"face": self.face.public_state()}

    async def _t_say(self, text):
        gen = self._cancel_say_timer()
        self.face.expression("speaking")
        try:
            spoken = await asyncio.get_running_loop().run_in_executor(
                None, lambda: tts_say(text, sim=self.sim, on_done=lambda: self._finish_say(gen)))
        except Exception:
            self._finish_say(gen)
            raise
        dur = float(self._say_duration(text))
        if dur <= 0.0:
            self._finish_say(gen)
        else:
            t = None
            with self._say_lock:
                if self._say_gen == gen:
                    t = threading.Timer(dur, self._finish_say, args=(gen,))
                    t.daemon = True
                    t.name = "rwc-say-face"
                    self._say_timer = t
            if t is not None:
                t.start()
        return {"spoken": spoken, "text": text, "note": None if spoken else "没有发声（模拟或没装 espeak-ng），只显示了表情。"}

    async def _t_stop_all(self):
        self._cancel_say_timer()
        if not self.is_pairing() and not self.is_confirming() and getattr(self.face, "state", {}).get("expr") == "speaking":
            self.face.expression("neutral")
        r = await self.c.stop_all("agent")
        return {"stopped": [PORT_NAMES.get(p, p) for p in r.get("stopped", [])]}

    async def _extra(self, name, args):
        pid, kind, aid, schema, _ = self.extra_tools[name]
        _validate(schema, args)
        if kind == "read":
            return {"values": await self.c.read(pid, args.get("props"), caller="agent")}
        return await self._run(pid, aid, args)

    # ------------------------------------------------------------ 操作员（人）
    async def resume(self):
        """恢复保护停止：核心板检查过后要人在 10 s 内按一下背部确认键（面部屏会提示）。"""
        with self.confirm_guard():
            return await self.c.port_ctrl("resume", timeout=13.0)

    async def bench(self, seconds):
        """检修模式：感知系统不参与，限速 60 mm/s，到时自己关。架起来试轮子、感知系统坏了要挪开时用。
        打开要人在跟前按一下确认键；关掉（seconds=0）不用。"""
        if seconds <= 0:
            return await self.c.port_ctrl("bench", seconds=0.0)
        with self.confirm_guard():
            return await self.c.port_ctrl("bench", seconds=float(seconds), timeout=13.0)

    async def physical_confirm(self, text):
        """请机器人跟前的人短按一下背部确认键（例如发操作员令牌前）。10 s 没按抛 CoreError(E_CONFIRM)。"""
        with self.confirm_guard():
            self.face.text(text, 10)
            return await self.c.port_ctrl("confirm", note=text[:40], timeout=13.0)

    async def set_fingertip_kit(self, hand, kit):
        """换了 P1 的指尖后告诉机器人（操作员）：以 human 身份调夹爪的 set_fingertip_kit（agent 调不了），
        手把套件记在自己的状态 fingertip_kit 里；抓取中心（硬指 108.5 / 软指 120 mm）和软指 8 N 封顶都按它换算。"""
        port = HAND_PORT[hand]
        m = self.manifests.get(port)
        if m is None or "set_fingertip_kit" not in m.actions:
            raise ToolError("E_NO_MODULE", f"{PORT_NAMES.get(port)} 没有就绪的 P1 夹爪",
                            "先插上 P1，等 rwc modules 里这个腕口 ready 再设。")
        await self._run(port, "set_fingertip_kit", {"kit": kit}, caller="human")
        self.c.state.setdefault(port, {})["fingertip_kit"] = kit
        self._push_event({"event": "fingertip_kit_changed", "source": "robot", "severity": "info", "port": port,
                          "data": {"hand": hand, "kit": kit}})
        return {"hand": hand, "kit": kit}

    def set_face_type(self, face_type):
        """换了前壳后告诉机器人（操作员）：存到屏板闪存，排版跟着变。未连接或写入失败时抛 ToolError。"""
        self._cancel_say_timer()
        if not self.face.set_face(face_type):
            detail = getattr(self.face, "last_error", None)
            code = "E_NO_MODULE" if getattr(self.face, "fd", 0) is None else "E_FAILED"
            msg = f"面部屏未保存 {face_type}：{detail or '屏未连接或未应答'}"
            raise ToolError(code, msg, "检查头部面部屏串口（/dev/rwc-face）连接与日志后重试。")
        self._push_event({"event": "face_changed", "source": "robot", "severity": "info", "data": {"face": face_type}})
        return {"face": face_type, "persisted": True}

    # ------------------------------------------------------------ 后台监督
    async def _supervise(self):
        while True:
            await asyncio.sleep(0.5)
            if not self.c.ready:
                continue
            for side, port in ARM_PORT.items():
                if port not in self.manifests or side in self.retracting:
                    continue
                s = self.state(port)
                loads = [s.get(f"load_{j}", 0) or 0 for j in kin.JOINTS]
                temps = [s.get(f"temp_{j}", 0) or 0 for j in kin.JOINTS]
                why = self.overload.update(side, loads, temps)
                if why:
                    self.retracting.add(side)
                    asyncio.ensure_future(self._retract(side, why))

    async def _retract(self, side, why=""):
        """过载/过温保护：先停臂并发告警，再走 _arm_check/path_check；路径受阻则保持停止并发告警，安全时慢速收回 rest。"""
        port = ARM_PORT[side]
        try:
            if port in self.manifests:
                try:
                    await self._run(port, "stop", {}, timeout=2.0)
                except Exception as e:
                    log.warning("自动收臂前停止失败（%s）：%s", side, e)
            self._push_event({"event": "auto_retract", "source": "robot", "severity": "warning", "port": port,
                              "data": {"arm": side, "why": why}})
            try:
                await self._arm_to(side, list(kin.POSES["rest"]), speed=AGENT["arm_speed_escape"], protective=True)
            except ToolError as e:
                log.warning("自动收臂路径受阻，已保持停止（%s）：%s", side, e.message)
                self._push_event({"event": "auto_retract_blocked", "source": "robot", "severity": "warning", "port": port,
                                  "data": {"arm": side, "why": why, "code": e.code, "reason": e.message,
                                           "hint": "自动收臂路径受阻，手臂已保持停止；请人工检查周围环境后手动处理。"}})
            except Exception as e:                       # 收不回去也要记下来并发告警
                log.warning("自动收臂失败，已保持停止（%s）：%s", side, e)
                self._push_event({"event": "auto_retract_blocked", "source": "robot", "severity": "warning", "port": port,
                                  "data": {"arm": side, "why": why, "code": "E_FAILED", "reason": str(e),
                                           "hint": "自动收臂未完成，手臂已保持停止；请人工检查后手动处理。"}})
        finally:
            self.retracting.discard(side)


def _hits_text(hits):
    return "、".join(f"{PART_ZH.get(a, a)}碰到{ZONE_ZH.get(b, b)}" for a, b in hits)


def _r(v):
    return round(v, 1) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def _validate(schema, args):
    """按工具的 JSON schema 查参数（只用到 type/enum/minimum/maximum/required/maxLength）。"""
    props = schema.get("properties", {})
    for k in schema.get("required", []):
        if k not in args:
            raise ToolError("E_PAYLOAD", f"缺参数 {k}", "看工具说明里的参数表。")
    for k, v in args.items():
        s = props.get(k)
        if s is None:
            raise ToolError("E_PAYLOAD", f"没有参数 {k}", "可用参数：" + "、".join(props))
        t = s.get("type")
        if t in ("number", "integer"):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
                raise ToolError("E_PAYLOAD", f"{k} 必须是数", "")
            if "minimum" in s and v < s["minimum"] or "maximum" in s and v > s["maximum"]:
                raise ToolError("E_LIMIT", f"{k}={v} 超出 {s.get('minimum')}…{s.get('maximum')}", "改到范围内。")
        elif t == "string":
            if not isinstance(v, str):
                raise ToolError("E_PAYLOAD", f"{k} 必须是字符串", "")
            if "enum" in s and v not in s["enum"]:
                raise ToolError("E_PAYLOAD", f"{k} 只能是 {s['enum']}", "")
            if "maxLength" in s and len(v) > s["maxLength"]:
                raise ToolError("E_PAYLOAD", f"{k} 太长（最多 {s['maxLength']} 字）", "")
        elif t == "boolean" and not isinstance(v, bool):
            raise ToolError("E_PAYLOAD", f"{k} 必须是 true/false", "")
        elif t == "array" and not isinstance(v, list):
            raise ToolError("E_PAYLOAD", f"{k} 必须是数组", "")
