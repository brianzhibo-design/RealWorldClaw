"""底盘的停车规则：周围有东西时最多开多快；碰到东西或踩空以后，只许往哪退。只用标准库。

核心固件（firmware/h-core/src/guard.cpp）照这里写，两边用同一组对照向量核对（tools/gen_vectors.py）。
数值的来历见 hardware/humanoid-a/docs/RWC-H1A-SENSE-001。

感知主板把所有传感器算成一个 32 字节的寄存器块（I²C 0x30），核心只看这个块，不管用的是哪种传感器。三层各管各的：
测距看见东西就减速、提前停；边沿检测发现前面没有地，立刻停；防撞圈碰到了，立刻停。
测距看不见黑色和透明的东西，所以它只能让车更慢，不能用来放行。
"""
from __future__ import annotations

import math
import struct

from .ident import crc16_ccitt_false

ADDR, ID, VER, LEN = 0x30, 0x47, 1, 32
READY, EDGE_OK, BUMP_OK, RANGE_OK, RANGE_FITTED, FAULT = 0x01, 0x02, 0x04, 0x08, 0x10, 0x80   # STATUS 各位
HOOD_DEG = (45.0, 135.0, 225.0, 315.0)      # 轮舱：右前、左前、左后、右后（和轮子顺序一致）
DIR_ZH = ("右边", "右前方", "前面", "左前方", "左边", "左后方", "后面", "右后方")
UNIT_MM = 4.0                                # FREE、NEAR 每格多少毫米
FAR = 1020.0                                 # 量程内没有东西时，“还能走多远”按这个数算

BASE_R = 194.0       # 轮子着地点到中心
STOP_ACC = 560.0     # mm/s²：真要停时的减速度，往哪个方向开都做得到（轮缘，对应 core.cpp 的 WHEEL_STOP_ACC = 73）
CAP_FULL = 120.0     # mm/s：走得最快的那只轮子的上限（平移加旋转合起来算）。黑的、透明的东西测距看不见，全速碰上也要停在防撞圈 25 mm 行程里
CAP_BUMP = 100.0     # 只有边沿和防撞圈、没有测距时：碰上以后要停在防撞圈的行程里
CAP_NONE = 60.0      # 没装感知系统，或检修模式：什么都看不见
ESCAPE = 60.0        # 碰到东西或踩空以后往回退的上限
MARGIN = 30.0        # mm：停在离东西多远
TTC_S = 1.0          # 按现在的速度，至少留这么多秒才会走到停车点
V_STOP = 8.0         # mm/s：许可的速度低于它就算过不去
CREEP = 30.0         # mm/s：人遥控时可以这样慢慢靠上去，直到防撞圈碰到
YAW_MARGIN, YAW_STOP, YAW_CREEP = 3.0, 3.0, 10.0   # 转动时的余量（度）、算过不去的速度、人靠上去的速度（度/秒）
YAW_FREE = 5.0       # 度/秒：退开时允许的航向小修正
STALE_S = 0.2        # 多久没有新的一轮（SEQ 不变、读不到、校验错）就算失联
BOOT_S = 6.0         # 上电后多久还没准备好就算故障（测距芯片每次上电都要重新装程序，约 3 s）

OK, SLOW, BLOCKED, EDGE, BUMP, LIFTED = range(6)   # limit() 的结论


class Block:
    """寄存器块的内容。free、ccw、cw、near 是原始格数，255 = 量程内没有东西。"""
    __slots__ = ("status", "fault", "seq", "edge", "bump", "free", "ccw", "cw", "hard", "near")

    def __init__(self, status=READY | EDGE_OK | BUMP_OK | RANGE_OK | RANGE_FITTED, fault=0, seq=0, edge=0, bump=0, free=None,
                 ccw=255, cw=255, hard=0, near=255):
        self.status, self.fault, self.seq, self.edge, self.bump = status, fault, seq, edge, bump
        self.free = list(free) if free is not None else [255] * 16
        self.ccw, self.cw, self.hard, self.near = ccw, cw, hard, near

    @property
    def usable(self):
        """能不能靠它开车：边沿和防撞圈都要好；测距坏了还能慢慢开。"""
        return self.status & (READY | EDGE_OK | BUMP_OK) == READY | EDGE_OK | BUMP_OK

    @property
    def ranging(self):
        return self.status & (RANGE_OK | RANGE_FITTED) == RANGE_OK | RANGE_FITTED

    def free_mm(self, k):
        """第 k 个方向（k × 22.5°，逆时针，0 = 右）还能平移多少毫米；量程内没有东西、没有测距时是 None。"""
        f = self.free[k % 16] if self.ranging else 255
        return None if f == 255 else f * UNIT_MM

    def pack(self):
        b = struct.pack("<8B16s2BH2B", ID, VER, self.status, self.fault, self.seq & 0xFF, self.edge, self.bump, 0,
                        bytes(self.free), self.ccw, self.cw, self.hard, self.near, 0)
        return b + struct.pack("<H", crc16_ccitt_false(b))


def parse(raw: bytes):
    """32 字节 → Block；编号、版本或校验不对返回 None。"""
    if len(raw) != LEN or raw[0] != ID or raw[1] != VER or crc16_ccitt_false(raw[:30]) != struct.unpack_from("<H", raw, 30)[0]:
        return None
    _, _, st, fault, seq, edge, bump, _, free, ccw, cw, hard, near, _ = struct.unpack("<8B16s2BH2B", raw[:30])
    return Block(st, fault, seq, edge, bump, free, ccw, cw, hard, near)


def limit(b, vx, vy, wz, human=False):
    """想以 (vx, vy) mm/s、wz 度/秒 开，最多能给几成。返回 (比例 0..1, 结论, 方向 0..7 或 -1, 那个方向还有多少毫米)。

    b：感知系统的寄存器块；None = 没装，或检修模式。只减速、停，从不自己拐弯：绕路由上位机决定。
    human：人在遥控，允许以 CREEP 慢慢靠上去；头顶上的东西除外（防撞圈碰不到它），一律停在外面。"""
    v = math.hypot(vx, vy)
    rim = v + BASE_R * math.radians(abs(wz))             # 走得最快的那只轮子不超过它
    if rim < 1e-3:
        return 1.0, OK, -1, FAR
    if b is None:
        cap, side, room = CAP_NONE, -1, FAR
    else:
        cap, side, room = (CAP_FULL if b.ranging else CAP_BUMP), -1, FAR
        # 一、踩空和碰到：只许往反方向退，不许转
        hoods = [k for k in range(4) if (b.bump >> k) & 1 or (b.edge >> (2 * k)) & 3]
        if hoods:
            if b.edge == 0xFF:
                return 0.0, LIFTED, -1, 0.0
            why = BUMP if b.bump else EDGE
            nx = sum(math.cos(math.radians(HOOD_DEG[k])) for k in hoods)
            ny = sum(math.sin(math.radians(HOOD_DEG[k])) for k in hoods)
            n = math.hypot(nx, ny)
            if n < 0.5:                                  # 对角都有：往哪退都不对，要人来
                return 0.0, why, -1, 0.0
            side = _sector(nx, ny, 8)
            away = -(vx * nx + vy * ny) / (v * n) if v >= 1e-3 else -1.0
            if abs(wz) > YAW_FREE or away < (0.70 if len(hoods) == 1 else 0.96):
                return 0.0, why, side, 0.0
            cap = min(cap, ESCAPE)
    scale = min(1.0, cap / rim)
    # 二、测距：离停车点还剩多少毫米，速度就不超过每秒多少毫米
    if b is not None and b.ranging:
        if v >= 1e-3:
            side, x = _sector(vx, vy, 8), math.atan2(vy, vx) / (math.pi / 8)
            lo = math.floor(x)
            for k in {lo if x - lo < 0.85 else lo + 1, lo + 1 if x - lo > 0.15 else lo}:     # 夹在两格之间时，两格都算
                f = b.free[k % 16]
                if f == 255:
                    continue
                room = min(room, f * UNIT_MM)
                ok = max(0.0, (f * UNIT_MM - MARGIN) / TTC_S)
                if human and not (b.hard >> (k % 16)) & 1:
                    ok = max(ok, CREEP)
                scale = min(scale, ok / v if ok >= V_STOP else 0.0)
        f = b.ccw if wz > 0 else b.cw
        if abs(wz) >= 1e-3 and f != 255:
            ok = max(YAW_CREEP if human else 0.0, (f - YAW_MARGIN) / TTC_S)
            s = ok / abs(wz) if ok >= YAW_STOP else 0.0
            if s < scale:
                scale, side = s, -1
    return scale, BLOCKED if scale <= 0.0 else SLOW if scale < 1.0 else OK, side, room


def _sector(x, y, n):
    """方向 (x, y) 落在 n 等分的第几格（0 = 右，逆时针）。"""
    return int(math.floor(math.atan2(y, x) / (2 * math.pi / n) + 0.5)) % n


def text(why, side, room=0.0):
    """给人和 agent 看的原因。"""
    where, back = (DIR_ZH[side], DIR_ZH[(side + 4) % 8]) if side >= 0 else ("", "")
    if why == LIFTED:
        return "八只边沿传感器下面都没有地：底盘被抬起来了？"
    if why == EDGE:
        return f"{where}没有地面（台阶或桌边），只能往{back}退" if where else "底盘对角都踩空了，要人把机器人挪开"
    if why == BUMP:
        return f"{where}碰到东西了，只能往{back}退" if where else "底盘被夹住了，要人把东西挪开"
    return f"{where} {room / 10:.0f} cm 处有东西，过不去" if where else "旁边有东西，转不过去"


def hoods_text(edge, bump):
    """现在踩空、碰到的是哪边；都没有返回空。"""
    names = ("右前", "左前", "左后", "右后")
    e = [n for k, n in enumerate(names) if (edge >> (2 * k)) & 3]
    b = [n for k, n in enumerate(names) if (bump >> k) & 1]
    if len(e) == 4:
        return text(LIFTED, -1)
    return "；".join(([f"{'、'.join(b)}的防撞圈碰到东西"] if b else []) + ([f"{'、'.join(e)}的轮子外侧没有地面"] if e else []))


def fault_text(b):
    """自检没过时，说出是哪只传感器。"""
    f = b.fault
    if 1 <= f <= 8:
        return f"第 {f} 只边沿传感器不对"
    if 9 <= f <= 12:
        return f"第 {f - 8} 段防撞圈不对"
    if 17 <= f <= 28:
        return f"第 {f - 16} 只测距传感器不对"
    return "自检没过"


def approach(left, vmax, acc):
    """离目标还有 left 时的速度：远处按 acc 减速，最后一小段随距离线性减小，不冲过头。单位随 left（毫米或度）。"""
    lin = acc / (KP * KP)
    return min(vmax, KP * left if left <= lin else math.sqrt(2.0 * acc * (left - lin / 2.0)))


KP = 5.0             # 1/s
