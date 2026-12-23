"""模拟世界：障碍物、没有地面的地方，以及感知主板会因此报出什么。只给模拟和测试用。

核心固件的假硬件（firmware/h-core/test/sim_hal.cpp）里有同样的一份。真的感知主板怎么从传感器读数算出这个块，见 RWC-H1A-SENSE-001。
"""
from __future__ import annotations

import math

from .. import guard as g

AXIS, DIAG = 225.0, 245.0            # 底盘连防撞圈的外形：八边形，前后左右各 225 mm，四个斜角 245 mm
_K = DIAG * math.sqrt(2.0) - AXIS
OUTLINE = [(AXIS, -_K), (AXIS, _K), (_K, AXIS), (-_K, AXIS), (-AXIS, _K), (-AXIS, -_K), (-_K, -AXIS), (_K, -AXIS)]   # 逆时针
NORMALS = [(math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)) for k in range(8)]    # 第 k 条边从 OUTLINE[k] 到下一个点
SUPPORT = [AXIS if k % 2 == 0 else DIAG for k in range(8)]
EDGE_U, EDGE_V = 276.0, 63.0         # 边沿传感器（外倾 40°）看地面的落点（沿轮舱方向、切向）
SEEN, TOUCH, OVERHEAD = 1, 2, 4      # 障碍物：测距看得见、防撞圈碰得到、在头顶上（桌沿）


def edge_points():
    """八个落点，从右前轮舱的右侧起逆时针，对应 EDGE 的位 0–7。"""
    out = []
    for deg in g.HOOD_DEG:
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        out += [(EDGE_U * c - v * s, EDGE_U * s + v * c) for v in (-EDGE_V, EDGE_V)]
    return out


def gap(x, y):
    """点到底盘外形的距离；在里面为负。"""
    best = max(n[0] * x + n[1] * y - h for n, h in zip(NORMALS, SUPPORT))
    if best <= 0.0:
        return best
    d2 = 1e18
    for k in range(8):
        (ax, ay), (bx, by) = OUTLINE[k], OUTLINE[(k + 1) % 8]
        ex, ey = bx - ax, by - ay
        t = min(1.0, max(0.0, ((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey)))
        d2 = min(d2, (x - ax - t * ex) ** 2 + (y - ay - t * ey) ** 2)
    return math.sqrt(d2)


def travel(cx, cy, r, ux, uy):
    """底盘沿 (ux, uy) 平移多远会碰到圆（cx, cy, r）；碰不到返回 None。"""
    if gap(cx, cy) <= r:
        return 0.0
    best = None
    for k in range(8):                                   # 八条边
        (nx, ny), (ax, ay), (bx, by) = NORMALS[k], OUTLINE[k], OUTLINE[(k + 1) % 8]
        c = nx * ux + ny * uy
        if c > 1e-9:
            t = (nx * cx + ny * cy - SUPPORT[k] - r) / c
            px, py = cx - t * ux, cy - t * uy
            s = -ny * px + nx * py                       # 沿边的坐标，要落在两个端点之间
            if t >= 0.0 and -ny * ax + nx * ay <= s <= -ny * bx + nx * by and (best is None or t < best):
                best = t
    for ax, ay in OUTLINE:                               # 八个角
        dx, dy = cx - ax, cy - ay
        b = dx * ux + dy * uy
        q = b * b - (dx * dx + dy * dy - r * r)
        if q >= 0.0:
            t = b - math.sqrt(q)
            if t >= 0.0 and (best is None or t < best):
                best = t
    return best


class World:
    def __init__(self):
        self.things = []             # (x, y, 半径, SEEN | TOUCH | OVERHEAD)
        self.voids = []              # (nx, ny, c)：nx·x + ny·y > c 的地方没有地面
        self.boot_s = 0.0            # 感知系统上电后多久准备好（真机约 3 s；默认 0，让别的测试不用等）

    def local(self, pose):
        """障碍物换到车体坐标。pose：x、y（mm）、航向（度）。"""
        c, s = math.cos(math.radians(pose[2])), math.sin(math.radians(pose[2]))
        for x, y, r, kind in self.things:
            dx, dy = x - pose[0], y - pose[1]
            yield c * dx + s * dy, -s * dx + c * dy, r, kind

    def edge(self, pose):
        if not self.voids:
            return 0
        c, s = math.cos(math.radians(pose[2])), math.sin(math.radians(pose[2]))
        bits = 0
        for k, (px, py) in enumerate(edge_points()):
            x, y = pose[0] + c * px - s * py, pose[1] + s * px + c * py
            if any(nx * x + ny * y > lim for nx, ny, lim in self.voids):
                bits |= 1 << k
        return bits

    def bump(self, pose):
        bits = 0
        for x, y, r, kind in self.local(pose):
            if kind & TOUCH and gap(x, y) <= r:
                bits |= 1 << (int(math.floor(math.degrees(math.atan2(y, x)) / 90.0)) % 4)
        return bits

    def ranges(self, pose):
        """(FREE[16], FREE_CCW, FREE_CW, HARD, NEAR)。"""
        free, hard, turn, near = [255] * 16, 0, [255, 255], 255
        for x, y, r, kind in self.local(pose):
            if not kind & SEEN:
                continue
            near = min(near, max(0, int(math.floor((gap(x, y) - r) / g.UNIT_MM))))
            for k in range(16):
                t = travel(x, y, r, math.cos(k * math.pi / 8), math.sin(k * math.pi / 8))
                if t is not None and t < 255 * g.UNIT_MM and int(t // g.UNIT_MM) < free[k]:
                    free[k] = int(t // g.UNIT_MM)
                    hard = hard | 1 << k if kind & OVERHEAD else hard & ~(1 << k)
            if math.hypot(x, y) - r < 256.0:             # 够得着才可能转着碰到
                for j, sign in ((0, -1.0), (1, 1.0)):    # 车逆时针转 = 东西顺时针转
                    for a in range(61):
                        c, s = math.cos(math.radians(a)), sign * math.sin(math.radians(a))
                        if gap(c * x - s * y, s * x + c * y) <= r:
                            turn[j] = min(turn[j], a)
                            break
        return free, turn[0], turn[1], hard, near


class Ring:
    """装在底盘上的感知系统：每 10 ms 一轮，测距每 33 ms 更新一次。"""

    def __init__(self, world):
        self.world = world
        self.status = g.READY | g.EDGE_OK | g.BUMP_OK | g.RANGE_OK | g.RANGE_FITTED
        self.fault = 0
        self.alive = True
        self.on_s = 0.0              # 上电多久了
        self.t, self.t_range = 0.01, 0.0
        self.b = g.Block(status=0)

    def restart(self):
        """断过 5 V。"""
        self.on_s = 0.0
        self.b = g.Block(status=0)

    def step(self, dt, pose):
        self.on_s += dt
        self.t += dt
        if self.t < 0.01:
            return
        self.t = 0.0
        self.t_range -= 0.01
        b = self.b
        b.seq = (b.seq + 1) & 0xFF
        b.status, b.fault = (self.status if self.on_s >= self.world.boot_s else self.status & ~g.READY), self.fault
        b.edge, b.bump = self.world.edge(pose), self.world.bump(pose)
        if self.t_range <= 0.0:
            self.t_range = 0.033
            b.free, b.ccw, b.cw, b.hard, b.near = self.world.ranges(pose)

    def read(self):
        return self.b.pack() if self.alive else None
