"""RWC-H1A 运动学：手臂正逆解、头部朝向、X 形全向底盘。只用标准库。

坐标（“机器人坐标”）：原点在底盘中心正下方的地面；x 向右、y 向前、z 向上；单位 mm、度。
它和工程图的整机坐标只差一个平移：机器人坐标 = 整机坐标 + (0, 20, 0)。

手臂关节角是“语义角”，左右臂含义相同：
  s1 肩俯仰，向前为正；s2 肩侧摆，向外为负；s3 肘，屈肘为正；s4 腕俯仰；s5 腕转。
零位：手臂自然下垂。右臂的运动链照 H1 设计稿（h1.py 的 ARM_AX）：
  s1 绕 x（过肩中心）→ s2 绕 y（过肩中心）→ s3 绕 x（肘）→ s4 绕 x（腕）→ s5 绕臂轴 → 腕口。
左臂是右臂关于 x=0 的镜像（同一语义角，见 tests/verify_kin_vs_h1.py 对 H1 原代码的核对）。
"""
from __future__ import annotations

import math

# ---- 尺寸（机器人坐标，mm；出处：H1 h1_base/h1_limbs + A 版总装 asm_a.json） ----
SHOULDER = (176.0, 0.0, 605.0)     # 右肩中心：s1 轴与 s2 轴的交点（左肩 x 取负）
L_UPPER = 95.0                      # 肩中心 → 肘轴
L_FORE = 90.0                       # 肘轴 → 腕俯仰轴
L_WRIST = 96.0                      # 腕俯仰轴 → 腕口对接面
HEAD_PITCH_Z = 785.0                # 头俯仰轴高（偏航轴在 x=0, y=0）
HEAD_CAM = (47.0, 46.0, -6.0)       # 头部摄像头镜头相对俯仰轴中心（偏航、俯仰为 0 时）
BASE_R = 194.0                      # 轮心到底盘中心
WHEEL_R = 50.0                      # 轮半径
WHEEL_PHI = (45.0, 135.0, 225.0, 315.0)   # 右前、左前、左后、右后

ARM_LIMITS = {"s1": (-20.0, 120.0), "s2": (-70.0, 5.0), "s3": (0.0, 105.0), "s4": (-90.0, 90.0), "s5": (-150.0, 150.0)}
# 机械/清单限位暂保持不变；注意计算书（RWC-H1A-JS-001 §6.1）示警：直臂（s1=s3=s4=s5=0）外展至 s2=-70° 持 300 g 时，
# S2（默认 ST3215，标称堵转 30 kg·cm）静力矩达 31.69 kg·cm（超堵转），首台持重请避免直臂大角度外展。
JOINTS = ("s1", "s2", "s3", "s4", "s5")

# 命名姿态（语义角，左右通用）。reach/hold 沿用 H1 设计稿；其余为 A 版新增（未上机）。
# rest 按“三种手都不碰机身、各关节负载最小”从关节空间里挑：肘部约 0.5–0.6 倍额定（旧的胸前平端姿态肘部 1.08 倍）。
POSES = {
    "rest": (10.0, -6.0, 40.0, -40.0, 0.0),       # 待机：前臂斜向前下、手朝下，离机身轴线约 25 cm
    "down": (0.0, -6.0, 0.0, 0.0, 0.0),           # 自然下垂（行进中最稳）
    "ready": (35.0, -8.0, 70.0, -15.0, 0.0),      # 准备抓取：手在胸前、手指朝前下
    "reach": (62.0, -6.0, 28.0, 0.0, 0.0),        # 向前伸
    "table": (100.0, -8.0, 20.0, -30.0, 0.0),     # 够桌面（手在肩前上方）
    "handover": (70.0, -10.0, 40.0, -20.0, 0.0),  # 递东西给人：手在身前偏高
    "hold": (90.0, 0.0, 0.0, 0.0, 0.0),           # 水平前伸（只用于短时，S1 扭矩大）
    "wave": (110.0, -35.0, 60.0, 0.0, 0.0),       # 打招呼
}

# 手臂能够到的范围（P1 夹爪；吸盘手、触控笔差不到 2 cm）。肩正前方（x 在肩中心 ±25 mm 内）、工具朝向偏差 10° 以内，
# 关节空间按 4°/5°/3°/3° 扫一遍，去掉碰机身的姿态得出（2026-12-14）。y 从机器人中心（也是肩所在平面）往前量。
WORKSPACE = {
    "down": {"z": (230.0, 430.0), "low_z": (230.0, 330.0), "low_y": (10.0, 200.0), "high_y": (130.0, 220.0)},
    "forward": {"z": (390.0, 770.0), "best_z": (500.0, 700.0), "best_y": (250.0, 390.0), "desk_y": (270.0, 370.0)},
}
WORKSPACE_EN = ("approach: down = tool points straight down; the tip reaches z 230-430 (z 230-330: y 10-200; higher: only "
                "y 130-220). forward = tool points forward; z 390-770, best at z 500-700 with y 250-390. any = don't care "
                "(largest reach). Each arm works in front of its own shoulder (x about +/-176). A 720-760 mm desk is above the "
                "shoulders (605 mm): from the front only, things at least 60 mm tall, tip at y 270-370 (about 15 cm past the "
                "desk edge when the base can't go under it; about 25 cm when it can, until the head (radius 10 cm) meets the edge).")
WORKSPACE_ZH = ("朝下（down）尖端离地 23–43 cm：23–33 cm 时可在肩前 1–20 cm，再高只在肩前 13–22 cm；朝前（forward）离地 39–77 cm，"
                "50–70 cm 高、肩前 25–39 cm 最顺手。两臂各在自己肩膀正前方（x 约 ±176 mm）。72–76 cm 的书桌比肩（60.5 cm）高："
                "只能从正面夹至少 6 cm 高的东西，尖端在肩前 27–37 cm（底盘进不了桌下时最多够到桌边往里约 15 cm；能进去时约 25 cm，"
                "到头碰桌沿为止，头半径 10 cm）。")


# ------------------------------------------------------------------ 4x4 矩阵小工具
def mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def ident():
    return [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]


def trans(x, y, z):
    m = ident()
    m[0][3], m[1][3], m[2][3] = x, y, z
    return m


def rot_axis(axis, deg, origin=(0.0, 0.0, 0.0)):
    """绕过 origin、方向 axis 的轴转 deg 度（右手定则）。"""
    ux, uy, uz = axis
    n = math.sqrt(ux * ux + uy * uy + uz * uz)
    ux, uy, uz = ux / n, uy / n, uz / n
    t = math.radians(deg)
    c, s, C = math.cos(t), math.sin(t), 1 - math.cos(t)
    r = [[c + ux * ux * C, ux * uy * C - uz * s, ux * uz * C + uy * s],
         [uy * ux * C + uz * s, c + uy * uy * C, uy * uz * C - ux * s],
         [uz * ux * C - uy * s, uz * uy * C + ux * s, c + uz * uz * C]]
    ox, oy, oz = origin
    m = ident()
    for i in range(3):
        for j in range(3):
            m[i][j] = r[i][j]
    # p' = R (p - o) + o
    m[0][3] = ox - (r[0][0] * ox + r[0][1] * oy + r[0][2] * oz)
    m[1][3] = oy - (r[1][0] * ox + r[1][1] * oy + r[1][2] * oz)
    m[2][3] = oz - (r[2][0] * ox + r[2][1] * oy + r[2][2] * oz)
    return m


def apply(m, p):
    x, y, z = p
    return (m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
            m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
            m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3])


def col(m, j):
    return (m[0][j], m[1][j], m[2][j])


def sub3(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def norm3(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def solve(a, b):
    """高斯消元解 a x = b（a: n×n 列表，b: n）。奇异时抛 ZeroDivisionError。"""
    n = len(b)
    m = [list(a[i]) + [b[i]] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            raise ZeroDivisionError("奇异矩阵")
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    return [m[i][n] / m[i][i] for i in range(n)]


# ------------------------------------------------------------------ 手臂
def arm_chain(q, side="right", tool_offset=0.0):
    """返回各关节和工具的位置：dict(shoulder, elbow, wrist, port, tcp, tool_z)，机器人坐标。
    tool_offset：工具中心点到腕口对接面的距离（手部清单 x_tool.tcp_offset_mm 的 z）。"""
    sx, sy, sz = SHOULDER
    a1, a2, a3, a4, a5 = q
    ze, zw, zp = sz - L_UPPER, sz - L_UPPER - L_FORE, sz - L_UPPER - L_FORE - L_WRIST
    m1 = rot_axis((1, 0, 0), a1, (0, sy, sz))
    m2 = mat_mul(m1, rot_axis((0, 1, 0), a2, (sx, sy, sz)))
    m3 = mat_mul(m2, rot_axis((1, 0, 0), a3, (0, sy, ze)))
    m4 = mat_mul(m3, rot_axis((1, 0, 0), a4, (0, sy, zw)))
    m5 = mat_mul(m4, rot_axis((0, 0, 1), a5, (sx, sy, 0)))
    # 腕口坐标：原点在对接面中心，z 朝外（零位时朝下），x 为夹爪开合方向
    port = mat_mul(m5, [[1, 0, 0, sx], [0, -1, 0, sy], [0, 0, -1, zp], [0, 0, 0, 1]])
    tcp = mat_mul(port, trans(0, 0, tool_offset))
    out = {"shoulder": (sx, sy, sz), "elbow": apply(m2, (sx, sy, ze)), "wrist": apply(m4, (sx, sy, zw)),
           "port": apply(port, (0, 0, 0)), "tcp": apply(tcp, (0, 0, 0)), "tool_z": col(tcp, 2), "tool_x": col(tcp, 0),
           "frame": tcp}
    if side == "left":
        out = {k: _mirror(k, v) for k, v in out.items()}
    return out


def _mirror(key, v):
    if key == "frame":
        # 关于 x=0 的镜像：M' = S M S，S = diag(-1, 1, 1)
        s = [-1.0, 1.0, 1.0, 1.0]
        return [[v[i][j] * s[i] * s[j] for j in range(4)] for i in range(4)]
    if key == "tool_x":          # 镜像后保持右手系：x 轴取反方向
        return (v[0], -v[1], -v[2])
    return (-v[0], v[1], v[2])


def clamp_q(q):
    return tuple(min(max(v, ARM_LIMITS[j][0]), ARM_LIMITS[j][1]) for v, j in zip(q, JOINTS))


def within_limits(q, tol=1e-6):
    return all(ARM_LIMITS[j][0] - tol <= v <= ARM_LIMITS[j][1] + tol for v, j in zip(q, JOINTS))


def arm_ik(target, side="right", approach=None, seed=None, tool_offset=0.0, roll=None, iters=150):
    """数值逆解（阻尼最小二乘，带关节限位）。
    target：工具中心点（机器人坐标，mm）；approach：工具朝向（单位向量，例如 (0,1,0) 朝前、(0,0,-1) 朝下），None = 不管朝向；
    roll：腕转角（度），None = 尽量不动。返回 (q, 位置误差 mm, 朝向误差 度)；够不到时误差会大，调用方自己判断。"""
    seeds = [seed] if seed else []
    seeds += [POSES["ready"], POSES["reach"], POSES["rest"], POSES["table"], (60.0, -30.0, 60.0, 0.0, 0.0)]
    best = None
    for s in seeds:
        if s is None:
            continue
        q, pe, ae = _ik_from(tuple(s), target, side, approach, tool_offset, roll, iters)
        score = pe + (ae * 2.0 if approach else 0.0) + 0.002 * sum(abs(a - b) for a, b in zip(q, s))
        if best is None or score < best[0]:
            best = (score, q, pe, ae)
        if pe < 0.5 and (approach is None or ae < 0.5):
            break
    return best[1], best[2], best[3]


def _err(q, target, side, approach, tool_offset, roll, w_dir=150.0, w_roll=0.3):
    c = arm_chain(q, side, tool_offset)
    e = list(sub3(target, c["tcp"]))
    if approach:
        z = c["tool_z"]
        e += [w_dir * (approach[i] - z[i]) for i in range(3)]
    if roll is not None:
        e.append(w_roll * (roll - q[4]))
    return e, c


def _ik_from(q, target, side, approach, tool_offset, roll, iters):
    q = list(clamp_q(q))
    lam = 5.0
    e, c = _err(q, target, side, approach, tool_offset, roll)
    cost = sum(v * v for v in e)
    for _ in range(iters):
        if cost < 1e-4:
            break
        # 数值雅可比（中心差分）
        J = []
        for j in range(5):
            dq = 1e-3 * 180.0 / math.pi
            qp, qm = list(q), list(q)
            qp[j] += dq
            qm[j] -= dq
            ep, _ = _err(qp, target, side, approach, tool_offset, roll)
            em, _ = _err(qm, target, side, approach, tool_offset, roll)
            J.append([-(a - b) / (2 * dq) for a, b in zip(ep, em)])        # d(tcp)/dq = -de/dq
        Jt = J                                                              # 5 × m（每行一个关节）
        m = len(e)
        # Δq = (JᵀJ + λ² I)⁻¹ Jᵀ e（5×5）
        A = [[sum(Jt[i][k] * Jt[j][k] for k in range(m)) + (lam * lam if i == j else 0.0) for j in range(5)] for i in range(5)]
        g = [sum(Jt[i][k] * e[k] for k in range(m)) for i in range(5)]
        try:
            dq = solve(A, g)
        except ZeroDivisionError:
            break
        step = max(abs(v) for v in dq)
        if step > 15.0:
            dq = [v * 15.0 / step for v in dq]
        qn = list(clamp_q([a + b for a, b in zip(q, dq)]))
        en, _ = _err(qn, target, side, approach, tool_offset, roll)
        cn = sum(v * v for v in en)
        if cn < cost:
            q, e, cost = qn, en, cn
            lam = max(lam * 0.5, 0.05)
        else:
            lam = min(lam * 4.0, 1e4)
            if lam >= 1e4:
                break
    c = arm_chain(q, side, tool_offset)
    pe = norm3(sub3(target, c["tcp"]))
    ae = 0.0
    if approach:
        z = c["tool_z"]
        dot = max(-1.0, min(1.0, sum(a * b for a, b in zip(z, approach)) / (norm3(approach) or 1)))
        ae = math.degrees(math.acos(dot))
    return tuple(round(v, 3) for v in q), pe, ae


# 不许进去的区域（机器人坐标）。尺寸是从 A 版总装网格量的包络（待机姿态），再外扩 10 mm（另加各段外形半径）：
#   躯干（含外骨）x ±114、y −101…74、z 360…671；头绕偏航轴半径 101、z 647…846；
#   底盘按高度分段的最大半径（轮、轮罩、环梁、腿、骨盆、腰椎）。
MARGIN = 10.0
KEEP_OUT_BOXES = {"torso": ((-114.0, -101.0, 360.0), (114.0, 74.0, 671.0))}
KEEP_OUT_CYL = [  # (名字, 半径, z0, z1)，轴为 x=0, y=0
    ("head", 101.0, 647.0, 846.0),
    ("base", 209.0, 0.0, 120.0), ("base", 179.0, 120.0, 140.0), ("base", 162.0, 140.0, 160.0),
    ("base", 145.0, 160.0, 180.0), ("base", 123.0, 180.0, 200.0), ("base", 66.0, 200.0, 240.0),
    ("spine", 33.0, 240.0, 380.0),
]
LINK_RADIUS = {"upper": 30.0, "fore": 28.0, "wrist": 30.0, "tool": 45.0}   # 各段外形的半径（夹爪按半宽 45）


def _point_hits(p, extra):
    hits = []
    if p[2] - extra < 15.0:
        hits.append("floor")
    m = MARGIN + extra
    for name, (lo, hi) in KEEP_OUT_BOXES.items():
        if all(lo[i] - m <= p[i] <= hi[i] + m for i in range(3)):
            hits.append(name)
    r = math.hypot(p[0], p[1])
    for name, rad, z0, z1 in KEEP_OUT_CYL:
        if r <= rad + m and z0 - m <= p[2] <= z1 + m:
            hits.append(name)
    return hits


def keep_out_violations(q, side="right", tool_offset=0.0, step=15.0):
    """沿上臂、前臂、腕段、工具四段每 15 mm 取点，按各段半径检查有没有碰到躯干、头、底盘、地面。
    返回违规列表 [(段, 区域)]，空列表 = 不碰。粗检查：不代替首台低速试走。"""
    c = arm_chain(q, side, tool_offset)
    segs = (("upper", c["shoulder"], c["elbow"]), ("fore", c["elbow"], c["wrist"]),
            ("wrist", c["wrist"], c["port"]), ("tool", c["port"], c["tcp"]))
    bad = set()
    for name, a, b in segs:
        L = norm3(sub3(b, a))
        n = max(1, int(L // step))
        t0 = 0.35 if name == "upper" else 0.0          # 上臂根部贴着肩口，本来就挨着躯干，不查
        for k in range(n + 1):
            t = k / n
            if t < t0:
                continue
            p = tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
            for h in _point_hits(p, LINK_RADIUS[name]):
                bad.add((name, h))
    return sorted(bad)


def arms_too_close(q_right, q_left, tool_right=0.0, tool_left=0.0, min_gap=90.0):
    """两臂的腕、腕口、工具中心点之间的最小距离小于 min_gap 时返回 True。"""
    a = arm_chain(q_right, "right", tool_right)
    b = arm_chain(q_left, "left", tool_left)
    pa = [a["wrist"], a["port"], a["tcp"]]
    pb = [b["wrist"], b["port"], b["tcp"]]
    return min(norm3(sub3(x, y)) for x in pa for y in pb) < min_gap


# ------------------------------------------------------------------ 头
def head_look_at(point):
    """让头部摄像头对准 point（机器人坐标）。返回 (yaw, pitch) 度，已按清单范围钳制。

    计入摄像头相对颈部偏航轴的横向偏置 HEAD_CAM[0]（+47 mm，在机器人右侧）：
    偏航角 yaw（左转为正，绕 +z 右手转）满足 x*cos(yaw) + y*sin(yaw) = cx，
    解得 yaw = atan2(-x, y) + asin(cx / r)；pitch 相对头俯仰轴高 HEAD_PITCH_Z（785 mm）计算。"""
    x, y, z = point
    r = math.hypot(x, y)
    if r > 1e-6:
        ratio = max(-1.0, min(1.0, HEAD_CAM[0] / r))
        yaw = math.degrees(math.atan2(-x, y) + math.asin(ratio))
        if yaw > 180.0:
            yaw -= 360.0
        elif yaw < -180.0:
            yaw += 360.0
    else:
        yaw = 0.0
    pitch = math.degrees(math.atan2(z - HEAD_PITCH_Z, max(r, 1.0)))
    return max(-90.0, min(90.0, yaw)), max(-35.0, min(35.0, pitch))


# ------------------------------------------------------------------ 底盘（X 形全向）
def wheel_speeds(vx, vy, wz_deg):
    """车体速度（mm/s, mm/s, deg/s，车体坐标）→ 四轮轮缘切向速度（mm/s，沿逆时针切向为正）。"""
    wz = math.radians(wz_deg)
    out = []
    for phi in WHEEL_PHI:
        p = math.radians(phi)
        tx, ty = -math.sin(p), math.cos(p)
        out.append(tx * vx + ty * vy + BASE_R * wz)
    return out


def body_velocity(ws):
    """四轮轮缘速度 → 车体速度（最小二乘；四轮配置下就是平均）。"""
    vx = vy = w = 0.0
    for v, phi in zip(ws, WHEEL_PHI):
        p = math.radians(phi)
        vx += -math.sin(p) * v
        vy += math.cos(p) * v
        w += v
    return vx / 2.0, vy / 2.0, math.degrees(w / (4.0 * BASE_R))


def wheel_steps_per_s(rim_mm_s, sign=-1, steps_per_rev=4096):
    """轮缘速度 → 舵机速度（步/秒）。sign：舵机正转时车体沿切向的方向（首台逐轮核对）。"""
    return sign * rim_mm_s / (2 * math.pi * WHEEL_R) * steps_per_rev
