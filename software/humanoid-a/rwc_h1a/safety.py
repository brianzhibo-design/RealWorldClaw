"""上位机安全监督：在核心板的硬保护之外，再对 agent 的指令加一层更保守的检查。

两层分工（见 RWC-H1A-API-001 第 5 节）：
- 核心板（固件）：清单上限、钳制/拒绝、心跳超时停、急停、过温停。上位机挂了也有效。
- 本层（树莓派）：几何禁区、两臂互碰、倾斜时不许伸臂、伸臂或持物时底盘降速、过载自动收臂、限频、审计。
本层不放宽任何核心上限；本层的数不会比清单更松（更严或相等）。
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
from collections import deque

from . import kin

# agent 的默认值和上限（比清单硬上限保守）
AGENT = {
    "base_speed_max": 120.0,        # mm/s（清单 170；装了感知系统时核心板也只许 120）
    "base_speed_default": 120.0,
    "base_speed_loaded": 80.0,      # 伸臂或持物时
    "base_yaw_rate": 45.0,          # deg/s
    "arm_speed_max": 60.0,          # deg/s（清单 90）
    "arm_speed_default": 24.0,      # S1–S4 的默认速度
    "arm_roll_speed": 45.0,         # S5 手腕自转的默认速度：几乎不带动手移动
    "arm_tip_speed": 280.0,         # mm/s：默认速度下工具尖端最快多少。287 以内打到脸不超过 65 N（RWC-H1A-SENSE-001 第 9 节）
    "arm_speed_loaded": 30.0,       # 拿着东西时任何关节都不超过这个
    "arm_speed_escape": 20.0,       # 起步就贴着禁区（断电后自然下垂）时，慢慢离开
    "head_speed": 90.0,
    "grip_force_max": 15.0,         # N（清单 20）
    "grip_force_default": 8.0,
    "finray_force_max": 8.0,
    "tilt_no_reach": 5.0,           # deg：超过就不许伸臂（清单 tilt_max = 6°）
    "tilt_no_drive": 6.0,           # deg：超过就不许开车（与清单 tilt_max = 6° 一致；6.8° 时急刹会歪向一边）
    "reach_radius": 260.0,          # mm：工具中心离机身轴线超过这个算“伸出”
    "overload_pct": 150.0,          # 负载超过额定的 1.5 倍（与计算书一致：150% 持续 5 s 收臂；前伸/水平持 300 g 时 S1/S3 达额定 2.0–2.1 倍，靠时间窗和温度兜底）
    "overload_s": 5.0,              # 持续多久自动收臂
    "temp_retract": 65.0,           # °C 自动收臂（核心 70 °C 停）
    "temp_retract_clear": 58.0,     # °C 过温锁存解除门槛（滞回 7 °C，防 0.5 s 反复触发收臂）
}

RATE = {"window_s": 10.0, "calls": 40, "motion_per_s": 5}
MOTION_TOOLS = {"look", "look_at", "move_base", "arm_pose", "arm_reach", "arm_joints", "hand_open", "hand_grasp",
                "hand_release", "tap_at"}


class SafetyError(Exception):
    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint


def arm_speed(q0, q1, side, tool_offset, steps=24):
    """默认速度下交给核心板的 speed（转得最多的那个关节的峰值，度/秒）。

    三条都要满足：S1–S4 不超过 arm_speed_default，S5 不超过 arm_roll_speed，工具尖端不超过 arm_tip_speed。
    几个关节一起动时尖端的速度会叠加，所以沿整条路径算尖端走得最快的那一段。"""
    d = [abs(a - b) for a, b in zip(q0, q1)]
    p = [kin.arm_chain([a + (b - a) * i / steps for a, b in zip(q0, q1)], side, tool_offset)["tcp"] for i in range(steps + 1)]
    tip = max(math.dist(a, b) for a, b in zip(p, p[1:])) * steps
    t = max(max(d[:4]) / AGENT["arm_speed_default"], d[4] / AGENT["arm_roll_speed"], tip / AGENT["arm_tip_speed"])
    return max(d) / t if t > 0 else AGENT["arm_speed_default"]


def path_check(q0, q1, side, tool_offset, other_q=None, other_tool=0.0, steps=12, other_target=None):
    """关节空间直线插值，逐点查禁区和两臂距离。返回 None 或 (步序, 违例列表)。

    起点本来就在禁区余量里（例如断电或急停断力后手臂自然下垂，夹爪挨着底盘上沿）时只许“离开”：
    路上不能碰到起点没碰的区域；起点碰着的区域一旦离开就不许再进去；终点必须完全不碰。
    当另一条臂正在运动（给出 other_target）时，逐点检查本臂路径与另一臂当前姿态、目标姿态及
    整段插值轨迹的最小间距（复核 kin.arms_too_close），防止双臂异步并发运动空中相撞。"""
    other_qs = []
    if other_q is not None:
        other_qs.append(other_q)
        if other_target is not None and list(other_target) != list(other_q):
            for j in range(1, steps + 1):
                t = j / steps
                other_qs.append([a + (b - a) * t for a, b in zip(other_q, other_target)])
    elif other_target is not None:
        other_qs.append(other_target)
    start = set(kin.keep_out_violations(q0, side, tool_offset))
    for i in range(1, steps + 1):
        s = i / steps
        q = [a + (b - a) * s for a, b in zip(q0, q1)]
        v = set(kin.keep_out_violations(q, side, tool_offset))
        if (v - start) or (i == steps and v):
            return i, sorted(v)
        start &= v
        for oq in other_qs:
            qr, ql = (q, oq) if side == "right" else (oq, q)
            tr, tl = (tool_offset, other_tool) if side == "right" else (other_tool, tool_offset)
            if kin.arms_too_close(qr, ql, tr, tl):
                return i, [("arm", "other_arm")]
    return None


def escaping(q0, side, tool_offset):
    """起点是否已经在禁区余量里（这时只许慢速离开）。"""
    return bool(kin.keep_out_violations(q0, side, tool_offset))


def tcp_radius(q, side, tool_offset):
    p = kin.arm_chain(q, side, tool_offset)["tcp"]
    return math.hypot(p[0], p[1])


class RateLimiter:
    def __init__(self):
        self.calls = {}
        self.lock = threading.Lock()

    def check(self, who, tool):
        """按调用方键（由 Robot 传入令牌 id）限速；超出抛 SafetyError(E_RATE)。"""
        now = time.monotonic()
        with self.lock:
            dq = self.calls.setdefault(who, deque())
            while dq and now - dq[0][0] > RATE["window_s"]:
                dq.popleft()
            if len(dq) >= RATE["calls"]:
                raise SafetyError("E_RATE", f"调用太频繁：{RATE['window_s']:.0f} s 内最多 {RATE['calls']} 次",
                                  "等结果回来再发下一条；不要轮询，用 robot_status 一次看全。")
            if tool in MOTION_TOOLS:
                recent = sum(1 for t, n in dq if n in MOTION_TOOLS and now - t < 1.0)
                if recent >= RATE["motion_per_s"]:
                    raise SafetyError("E_RATE", "运动指令每秒最多 5 条", "运动类工具会等动作做完才返回，逐条调用即可。")
            dq.append((now, tool))


class Audit:
    """审计日志：一行一个 JSON。记录谁、什么时候、调了什么、结果如何。不记令牌、配对码，不记图像。
    满 5 MB 换一个文件（留 audit.jsonl.1 一份旧的），SD 卡不会被写满。"""

    MAX_BYTES = 5 * 1024 * 1024

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        if path:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    def write(self, **rec):
        rec.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        if not self.path:
            return
        line = json.dumps(rec, ensure_ascii=False, default=str)
        with self.lock:
            try:
                if os.path.getsize(self.path) > self.MAX_BYTES:
                    os.replace(self.path, self.path + ".1")
            except OSError:
                pass
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def tail(self, n=100):
        """最后 n 条：从文件尾往前读，不把整个文件读进内存。"""
        if not self.path or not os.path.exists(self.path):
            return []
        with self.lock, open(self.path, "rb") as f:
            f.seek(0, os.SEEK_END)
            pos = f.tell()
            buf = b""
            while pos > 0 and buf.count(b"\n") <= n:
                step = min(65536, pos)
                pos -= step
                f.seek(pos)
                buf = f.read(step) + buf
        lines = buf.decode("utf-8", "replace").splitlines()[-n:]
        out = []
        for x in lines:
            try:
                out.append(json.loads(x))
            except ValueError:
                continue                     # 读到的第一行可能是半行
        return out


class Overload:
    """过载计时与过温单次锁存：某臂任一舵机负载超过额定的 overload_pct（150%）持续 overload_s（5 s），或温度到
    temp_retract（65 °C），就要求停止并检查后收臂；过温触发后单次锁存，须降至 temp_retract_clear（58 °C）及以下
    才解除，避免 0.5 s 反复刷收臂。
    负载是核心板报的“额定的百分之几”（ST3215 额定 0.98 N·m，肩部 STS3250 额定 1.57 N·m）。按计算书（RWC-H1A-JS-001），
    前伸或水平持 300 g 时 S1/S3 静载达额定的 2.0–2.1 倍（S1 2.02–2.12 倍、S3 2.08 倍），仅适合短时保持；另直臂
    s2=-70° 持 300 g 时 S2 达 31.69 kg·cm（超 ST3215 30 kg·cm 堵转，见 §6.1）。门槛保持 150% 持续 5 s 自动收臂，
    短时更大的力（抓起、碰到东西）靠 5 s 时间窗放过，长时间靠温度兜底。"""

    def __init__(self):
        self.since = {}
        self.temp_latched = set()            # 这些臂还没凉下来：agent 的手臂动作先不接（robot._arm_check）

    def update(self, arm, loads, temps, now=None):
        now = time.monotonic() if now is None else now
        if temps:
            hi = max(temps)
            if arm in self.temp_latched:
                if hi <= AGENT["temp_retract_clear"]:
                    self.temp_latched.discard(arm)
            elif hi >= AGENT["temp_retract"]:
                self.temp_latched.add(arm)
                self.since.pop(arm, None)
                return f"温度 {hi:.0f} °C"
        if loads and max(abs(x) for x in loads) > AGENT["overload_pct"]:
            t0 = self.since.setdefault(arm, now)
            if now - t0 >= AGENT["overload_s"]:
                self.since.pop(arm, None)
                return f"负载超过额定的 {AGENT['overload_pct']:.0f}% 已 {AGENT['overload_s']:.0f} s"
        else:
            self.since.pop(arm, None)
        return None
