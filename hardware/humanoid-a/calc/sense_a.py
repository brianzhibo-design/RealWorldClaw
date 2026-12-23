"""RWC-H1A 避障与安全停机的计算（设计文档 RWC-H1A-SENSE-001 里的数都从这里来）。

    python3 -B hardware/humanoid-a/calc/sense_a.py

只用标准库和 numpy，约 20 秒。常数从实际在用的代码和清单里读：rwc_h1a/guard.py、sim/world.py、sim/core_sim.py、
固件 guard.cpp、guard.hpp、core.cpp、清单 base-h1a.json、计算书 calc-results.json。算出来的和常数对不上，就列出来并以 1 退出。
“[不够]”是设计本身的短处，不算对不上，但每次都会打印，文档第 9 节照列并给出改法。

全部是设计计算，没有任何实测。单位：mm、s、N、度，另有说明的除外。
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "software/humanoid-a"))
from rwc_h1a import guard as g, kin  # noqa: E402
from rwc_h1a.safety import AGENT, arm_speed  # noqa: E402
from rwc_h1a.sim import world as W  # noqa: E402
from rwc_h1a.sim.core_sim import SimCore  # noqa: E402
from rwc_h1a.sim.modules import ArmSim  # noqa: E402

G = 9.81
D = math.pi / 180.0
CALC = json.loads((ROOT / "hardware/humanoid-a/calc/calc-results.json").read_text("utf-8"))
BASE = json.loads((ROOT / "software/humanoid-a/manifests/base-h1a.json").read_text("utf-8"))
ARM = json.loads((ROOT / "software/humanoid-a/manifests/arm-h1a.json").read_text("utf-8"))
SRC = "".join((ROOT / "software/humanoid-a/firmware/h-core/src" / f).read_text("utf-8") for f in ("guard.hpp", "guard.cpp", "core.cpp"))

# ---- 输入。来源：[规格] 设计定的；[文献] 见文档第 12 节；[假设] 没有依据，要实测
SENSOR_Z, SENSOR_TILT, SENSOR_U, SENSOR_V, SENSOR_FOV = 70.0, 40.0, 217.6, 63.0, 18.0   # 边沿传感器：高、外倾、离中心、偏轮舱中线、视场角 [规格]；视场角 [文献]
T_TOF, T_RING, T_POLL, T_TICK = 0.033, 0.010, 0.020, 0.010              # 测距周期、感知主板一轮 [规格，world.py]；核心读一次、核心一拍 [core.cpp]
T_SERVO = 0.010                                                        # 舵机收到指令到真的开始减速 [假设]
POD_AXIS, POD_DIAG = 200.0, 220.0                                      # 轮舱外形：前后左右、斜角 [三维模型量的约数]
HANG = 114.0                                                           # 边沿传感器读数超过它就算下面没有地 [目标]
TRIP = 5.0                                                             # 防撞圈压进去多少，开关才动 [目标]（扫地机约 2 mm 以上 [文献]）
LOAD_BYTES, I2C_HZ = 86016, 400e3                                      # VL53L5CX 每次上电要装的程序 [文献]；总线速度 [规格]
C_RR = 0.04                                                            # 滚动阻力系数 [假设，同计算书]
MU = 0.5                                                               # 轮子对地面的摩擦系数 [假设]
STALL = {"S1": 4.90, "其他": 2.94}                                      # N·m，12 V 堵转：STS3250 50 kg·cm、ST3215 30 kg·cm [文献，厂家标称]
NOLOAD = {"S1": 75 / 60 * 2 * math.pi, "其他": 45 / 60 * 2 * math.pi}      # rad/s，12 V 空载 [文献，厂家标称]
FRIC = 0.20                                                            # N·m，断电后输出轴的摩擦 [文献：12 V STS3215 台架拟合 0.20–0.27]；STS3250 查不到，按同样取 [假设]
PAD = 20e3                                                             # N/m，手和前臂包的软垫 [假设]
RING = 10.0                                                            # 防撞圈压扁以后还有多厚 [假设]
ROTOR = 0.0235                                                         # kg·m²，转子折到输出轴的惯量 [文献，同上]；STS3250 按同样取 [假设]
LIMIT = {"脸": 65.0, "头骨、前额": 130.0, "手、手指": 140.0, "胸": 140.0, "小腿": 130.0}   # N，慢慢夹住时的上限（ISO/TS 15066，成人）[文献，转引]
BODY = {"脸": (75e3, 4.4), "头骨、前额": (150e3, 4.4), "手、手指": (75e3, 0.6), "小腿": (60e3, 75.0)}   # N/m、kg，同上 [文献，转引]

def limit(m, name):
    return next(x["max"] for x in m["limits"] if x["id"] == name)


FULL, MODULE = g.CAP_FULL, limit(BASE, "speed_max")                    # 开车的上限；清单里模块的绝对上限（只用来对比“不降速会怎样”）
SPEEDS = tuple(dict.fromkeys((MODULE, FULL, g.CAP_BUMP, g.CAP_NONE)))

bad: list[str] = []
short: list[str] = []
R: dict = {}                                                           # 给画图脚本用


def head(t):
    print(f"\n== {t}")


def same(what, a, b, tol=1e-9):
    """两个常数必须一样。"""
    ok = abs(a - b) <= tol
    print(f"  {'一致' if ok else '不一致'}：{what}  {a:g} / {b:g}")
    if not ok:
        bad.append(f"{what}：{a:g} ≠ {b:g}")


def hold(what, ok, fatal=True):
    """常数要满足的条件。fatal=False：设计的短处，列出来，不算错。"""
    print(f"  {'成立' if ok else '不成立' if fatal else '[不够]'}：{what}")
    if not ok:
        (bad if fatal else short).append(what)


def cpp(name):
    m = re.search(rf"\b{name}\s*=\s*([-+0-9.]+)f?\b", SRC)
    if not m:
        raise SystemExit(f"固件里找不到常数 {name}")
    return float(m[1])


# ------------------------------------------------------------------ 刹车
RIM = cpp("WHEEL_STOP_ACC") * 100.0 / 4096 * 2 * math.pi * kin.WHEEL_R        # 轮缘减速度：寄存器 1 单位 = 100 步/s²
LAG = {"踩空": 2 * T_TOF + T_RING + T_POLL + T_TICK + T_SERVO,                 # 最坏：刚开始测的那一次还没看全，要等下一次测完
       "碰到": T_RING + T_POLL + T_TICK + T_SERVO,
       "失联": g.STALE_S + T_TICK + T_SERVO}


def slide(v, deg):
    """从 v 刹到停的位移（沿两个轮轴方向的分量）。每只轮子各按 RIM 减速；deg = 行进方向，0 = 右。"""
    b = (deg - 45.0) * D
    return v * v / (2 * RIM) * np.array([math.cos(b) * abs(math.cos(b)), math.sin(b) * abs(math.sin(b))])


def brake(v, deg=90.0):
    return float(np.hypot(*slide(v, deg)))


def stop(v, why, deg=45.0):
    return v * LAG[why] + brake(v, deg)


def braking():
    head("1 刹车距离")
    fwd, diag = 0.5 / brake(1.0), 0.5 / brake(1.0, 45)
    print(f"  轮舵机减速度寄存器 {cpp('WHEEL_STOP_ACC'):.0f} → 轮缘 {RIM:.0f} mm/s²；正前后左右开 {fwd:.0f}，斜 45° 开只有 {diag:.0f} mm/s²")
    hold(f"STOP_ACC = {g.STOP_ACC:.0f}：斜着开也能按它减速（误差 1% 以内）", diag >= g.STOP_ACC * 0.99)
    hold("STOP_ACC 没有白白放低（不低于最慢方向的 95%）", g.STOP_ACC >= diag * 0.95)
    print(f"  延时（最坏，ms）：测距 2×{T_TOF * 1e3:.0f}、感知主板一轮 {T_RING * 1e3:.0f}、核心读一次 {T_POLL * 1e3:.0f}、核心一拍 {T_TICK * 1e3:.0f}、"
          f"舵机 {T_SERVO * 1e3:.0f} → 踩空 {LAG['踩空'] * 1e3:.0f}，碰到 {LAG['碰到'] * 1e3:.0f}，失联 {LAG['失联'] * 1e3:.0f}")
    print("  速度   原因   延时里走的 + 刹车（正 / 斜）= 合计（正 / 斜） mm")
    R["stop"] = {}
    for v in SPEEDS:
        for why, lag in LAG.items():
            a, b, c = v * lag, brake(v), brake(v, 45)
            R["stop"][v, why] = (a, b, c)
            print(f"  {v:4.0f}   {why}   {a:5.1f} + {b:4.1f} / {c:4.1f} = {a + b:5.1f} / {a + c:5.1f}")
    print(f"  其中 0.2 s 失联判定占 {FULL * g.STALE_S:.0f} mm，测距周期 2×33 ms 占 {FULL * 2 * T_TOF:.1f} mm，感知主板 10 ms 一轮占 {FULL * T_RING:.1f} mm（都按 {FULL:.0f} mm/s）")
    coast = {v: v * v / 2 / (C_RR * G * 1e3) for v in SPEEDS}
    R["coast"] = coast
    print("  急停（轮子断电滑行，平地）：" + "，".join(f"{v:.0f} mm/s 滑 {s:.0f} mm" for v, s in coast.items()))
    same("计算书的滑行距离", round((CALC["estop_coast"]["v_ms"] * 1e3) ** 2 / 2 / (C_RR * G * 1e3)), CALC["estop_coast"]["dist_mm"])
    noload = NOLOAD["其他"] * kin.WHEEL_R
    top = noload / max(abs(x) for x in kin.wheel_speeds(0, 1, 0))
    R["top"] = top
    print(f"  轮舵机空载轮缘 {noload:.0f} mm/s → 正着开的机械极限 {top:.0f} mm/s（计算书写的 {CALC['wheel']['speed_noload_ms'] * 1e3:.0f} 是错的：X 形底盘正着开比轮缘快，不是慢）")
    print(f"  所以 {FULL:.0f} mm/s 全靠软件限住，不是机械上开不快")
    print(f"  原地转：轮缘不超过 {FULL:.0f} / {g.CAP_BUMP:.0f} / {g.CAP_NONE:.0f} mm/s 时最快 " + " / ".join(f"{c / g.BASE_R / D:.0f}" for c in (g.CAP_FULL, g.CAP_BUMP, g.CAP_NONE))
          + f" 度/秒（清单写的上限是 {limit(BASE, 'yaw_rate_max'):.0f}）")


# ------------------------------------------------------------------ 踩空
def look(tilt, aim=SENSOR_V):
    """边沿传感器外倾 tilt 度、两只的落点各偏轮舱中线 aim：看地面多远、光斑（沿轮舱方向近端、远端，半宽）。"""
    land, near, far = (SENSOR_U + SENSOR_Z * math.tan((tilt + a) * D) for a in (0, -SENSOR_FOV / 2, SENSOR_FOV / 2))
    slant = math.hypot(SENSOR_Z, land - SENSOR_U, SENSOR_V - aim)
    return near, land, far, slant * math.tan(SENSOR_FOV / 2 * D), slant


def straight(tilt, aim, v):
    """开向一条直边，停下时轮子离边最少还有多少。返回 (余量, 边的朝向, 行进方向)。光斑全部离开地面才算悬空。"""
    near, land, _, wide, _ = look(tilt, aim)
    H = np.array([[g.BASE_R * math.cos(a * D), g.BASE_R * math.sin(a * D)] for a in g.HOOD_DEG])
    ax = np.array([[math.cos(a * D), math.sin(a * D)] for a in g.HOOD_DEG]).repeat(2, 0)
    tn = np.stack([-ax[:, 1], ax[:, 0]], 1)
    P = ax * land + tn * (np.tile([-1.0, 1.0], 4) * aim)[:, None]
    out = (1e9, 0, 0)
    for q in np.arange(0, 90, 2.5):                                            # 边的朝向（四个轮舱对称，扫 90° 就够）
        n = np.array([math.cos(q * D), math.sin(q * D)])
        room = (P @ n - np.hypot((ax @ n) * (land - near), (tn @ n) * wide)).max() - (H @ n).max()
        for a in np.arange(q - 85, q + 86, 5.0):                               # 行进方向
            s, c = slide(v, a), math.cos(45 * D)
            s = np.array([(s[0] - s[1]) * c, (s[0] + s[1]) * c])
            out = min(out, (room - v * LAG["踩空"] * math.cos((a - q) * D) - s @ n, q, a))
    return out


def pit(tilt, aim, v, mid=False, half=45.0):
    """地面缺一个尖角（张角 2 × half 度），从任意方向、任意偏移开过去：停下时轮子着地点最深进去多少。
    返回 (深度, 行进方向, 尖角朝哪边张开, 传感器看见没有)；一次都没进去时深度是 0。mid = 每个轮舱中间再加一只。"""
    near, land, *_ = look(tilt, aim)
    ax = np.array([[math.cos(a * D), math.sin(a * D)] for a in g.HOOD_DEG])
    tn = np.stack([-ax[:, 1], ax[:, 0]], 1)
    side = [-aim, aim] + [0.0] * mid
    P = np.concatenate([ax * land + tn * s for s in side])
    wide = np.repeat([look(tilt, abs(s))[3] for s in side], 4)
    A, T = np.tile(ax, (len(side), 1)), np.tile(tn, (len(side), 1))
    H, off = ax * g.BASE_R, np.arange(-330.0, 331.0, 2.0)                       # 尖角相对行进方向偏多少
    worst = (0.0, 0.0, 0.0, True)
    for a in np.arange(0.0, 46.0, 5.0):                                        # 行进方向（四个轮舱对称，0–45° 就够）
        u = np.array([math.cos(a * D), math.sin(a * D)])
        apex = u * 600 + off[:, None] * np.array([-u[1], u[0]])
        for q in np.arange(-180.0, 180.0, 5.0):                                # 尖角朝哪边张开
            N = [np.array([math.cos(b * D), math.sin(b * D)]) for b in (a + q - 90 + half, a + q + 90 - half)]

            def inside(X, spot):                                               # 走到 lo … hi 之间，整个点（光斑）都在洞上
                lo, hi = np.zeros((len(off), len(X))), np.full((len(off), len(X)), 2000.0)
                for n, sp in zip(N, spot):
                    need, r = (apex @ n)[:, None] + sp - X @ n, float(n @ u)
                    if abs(r) < 1e-9:
                        hi = np.where(need > 0, -1.0, hi)
                    elif r > 0:
                        lo = np.maximum(lo, need / r)
                    else:
                        hi = np.minimum(hi, need / r)
                return lo, hi
            lo, hi = inside(P, [np.hypot((A @ n) * (land - near), (T @ n) * wide) for n in N])
            seen = np.where(hi - lo > 2 * T_TOF * v, lo, 1e9).min(1)            # 悬空够久，两次测量才抓得到
            end = (seen + stop(v, "踩空"))[:, None]
            lo, hi = inside(H, [0.0, 0.0])
            hi = np.minimum(hi, end)
            deep = np.full(len(off), 0.0)
            for f in np.linspace(0, 1, 21):
                s = lo + f * np.maximum(hi - lo, 0)
                d = np.min([H @ n + s * (n @ u) - (apex @ n)[:, None] for n in N], 0)
                deep = np.maximum(deep, np.where(hi > lo, d, 0.0).max(1))
            for X in (H, P):                                                   # 一开始就停在洞边上的不算
                deep[np.min([X @ n - (apex @ n)[:, None] for n in N], 0).max(1) > -5] = 0.0
            i = int(deep.argmax())
            if deep[i] > worst[0]:
                worst = (float(deep[i]), float(a), float(q), bool(seen[i] < 1e8))
    return worst


def edges():
    head("2 踩空")
    near, land, far, wide, slant = look(SENSOR_TILT)
    R["spot"] = (near, land, far, wide)
    print(f"  传感器离地 {SENSOR_Z:.0f}、外倾 {SENSOR_TILT:.0f}° → 看地面 {land:.0f} mm 处；光斑从 {near:.0f} 到 {far:.0f}，宽 {2 * wide:.0f} mm；轮子着地在 {g.BASE_R:.0f} mm")
    same("world.py 的落点", W.EDGE_U, land, 1.0)
    same("world.py 的落点，偏中线", W.EDGE_V, SENSOR_V)
    black = 450 * math.sqrt(0.04 / 0.17)
    hold(f"黑地板（反射 4%）还看得见：估算能看 {black:.0f} mm，要 {slant:.0f} mm", black > slant)
    drop_mm = HANG * math.cos(SENSOR_TILT * D) - SENSOR_Z
    print(f"  读数超过 {HANG:.0f} mm 或读不到就算没有地 → 低 {drop_mm:.0f} mm 以上的台阶都算（轮子最多能过 {CALC['dims']['max_threshold_mm']} mm 的坎）")
    worst = {v: straight(SENSOR_TILT, SENSOR_V, v) for v in SPEEDS}
    R["edge"] = dict(plain=land - g.BASE_R, worst={v: w[0] for v, w in worst.items()})
    print(f"  直边：落点比轮子靠外，最少 {land - g.BASE_R:.0f} mm（斜 45° 开）")
    for v, (m, q, a) in worst.items():
        print(f"  {v:3.0f} mm/s，光斑和延时都按最坏：停下时轮子离边最少还有 {m:.0f} mm（边朝 {q:.0f}°、车往 {a:.0f}° 开）")
    hold(f"CAP_FULL = {FULL:.0f}：遇到直边，轮子停在边以内", worst[FULL][0] > 0)
    hold("余量有 15 mm 以上（双排滚子的着地点会在 194 ± 10 mm 间跳 [假设]，还有地面打滑）", worst[FULL][0] > 15, False)
    print(f"  比 {2 * (SENSOR_V - wide):.0f} mm 窄的缺口可能整个从两只传感器中间漏过去")
    print("  地面缺一个 90° 尖角，从任意方向开过去，停下时轮子最深进去多少（几种装法比较）：")
    print("    装法                     直边余量   60 / 100 / 120 mm/s 时进去多少   60° 尖角，120 mm/s")
    R["pit"] = {}
    for name, tilt, aim, mid in (("外倾 30°、偏 63（原来）", 30.0, 63.0, False), ("外倾 40°、偏 63（现在）", SENSOR_TILT, SENSOR_V, False),
                                 ("外倾 40°、收到 30", 40.0, 30.0, False), ("外倾 40°、偏 85，中间加一只", 40.0, 85.0, True)):
        deep = [pit(tilt, aim, v, mid) for v in (60.0, 100.0, FULL)]
        R["pit"][tilt, aim, mid] = m = (straight(tilt, aim, FULL)[0], [x[0] for x in deep], pit(tilt, aim, FULL, mid, 30.0)[0])
        print(f"    {name}：{m[0]:.0f}；{' / '.join(f'{x:.0f}' for x in m[1])}；{m[2]:.0f} mm"
              + f"（{FULL:.0f} mm/s 最坏：往 {deep[2][1]:.0f}° 开，{'看见了，但太晚' if deep[2][3] else '一直没看见'}）" * (deep[2][0] > 0))
    deep = R["pit"][SENSOR_TILT, SENSOR_V, False][1][2]
    hold(f"90° 尖角从任意方向过来，轮子都停在边以内（最深进去 {deep:.0f} mm）", deep <= 0, False)


# ------------------------------------------------------------------ 防撞圈
def bumper():
    head("3 防撞圈")
    gap = W.AXIS - POD_AXIS
    hold(f"外圈离轮舱正着、斜着都是 {gap:.0f} mm", abs(W.DIAG - POD_DIAG - gap) < 0.5)
    print(f"  最多能压 {gap:.0f} mm（圈本身的厚度还没扣，三维图还没画），其中开关 {TRIP:.0f} mm 才动")
    R["bump"] = (gap, {})
    win = [SENSOR_Z - (W.DIAG - t - SENSOR_U) / math.tan((SENSOR_TILT + SENSOR_FOV / 2) * D) for t in (10.0, gap)]
    R["window"] = win
    print(f"  边沿传感器的视线要从圈下面穿过去：圈厚按 10 mm [假设]，轮舱那两段的下沿要高于 {win[0]:.0f} mm，压到底时要高于 {win[1]:.0f} mm，不然就得开窗口")
    for v in SPEEDS:
        need = [TRIP + v * LAG["碰到"] + brake(v, a) for a in (90, 45)]
        left = gap - TRIP - v * LAG["碰到"]
        rest = math.sqrt(max(0.0, v * v - 2 * left * v * v / (2 * brake(v, 45))))
        R["bump"][1][v] = (need[0], need[1], rest)
        print(f"  {v:3.0f} mm/s 碰上：要 {need[0]:.0f}（正）/ {need[1]:.0f} mm（斜）" + (f"；斜着压到底时还有 {rest:.0f} mm/s" if rest > 1 else ""))
    hold(f"CAP_BUMP = {g.CAP_BUMP:.0f}：测距坏了时，碰上能停在行程里", R["bump"][1][100.0][1] <= gap)
    hold(f"CAP_FULL = {FULL:.0f}：看不见的东西（黑、玻璃）全速碰上，也能停在行程里（斜着只余 {gap - R['bump'][1][FULL][1]:.0f} mm）", R["bump"][1][FULL][1] <= gap)
    vmax = {}
    for a in (90, 45):
        k = brake(1.0, a)
        vmax[a] = (-LAG["碰到"] + math.sqrt(LAG["碰到"] ** 2 + 4 * k * (gap - TRIP))) / 2 / k
    R["bump_v"] = vmax
    print(f"  {gap:.0f} mm 行程最多接得住：正着 {vmax[90]:.0f}，斜着 {vmax[45]:.0f} mm/s；想开到 {MODULE:.0f}，行程至少 {R['bump'][1][MODULE][1]:.0f} mm")
    real = gap - RING
    v = (-LAG["碰到"] + math.sqrt(LAG["碰到"] ** 2 + 4 * brake(1.0, 45) * (real - TRIP))) / 2 / brake(1.0, 45)
    R["ring_v"] = (real, v)
    hold(f"圈压扁后自己还占 {RING:.0f} mm [假设]，只剩 {real:.0f} mm 可压，{FULL:.0f} mm/s 也停得住（其实只接得住 {v:.0f} mm/s，外形要再加大 {RING:.0f} mm）", v >= FULL, False)
    m = CALC["poses"]["rest"]["mass_g"] / 1e3
    k, mh = BODY["小腿"]
    mu = 1 / (1 / m + 1 / mh)
    print(f"  整车 {m:.1f} kg 硬撞小腿（不算防撞圈）：" + "，".join(f"{v:.0f} mm/s 约 {v / 1e3 * math.sqrt(mu * k):.0f} N" for v in SPEEDS)
          + f"（慢夹上限 {LIMIT['小腿']:.0f} N，短碰加倍）")
    push = min(MU * m * G, 4 * STALL["其他"] / (kin.WHEEL_R / 1e3) * math.cos(45 * D))
    R["push"] = push
    print(f"  顶着人推：轮子打滑前最多约 {push:.0f} N（摩擦系数按 {MU}），轮子转不动 0.3 s 后停")


# ------------------------------------------------------------------ 失联、启动、测距规则
def ranging():
    head("4 测距规则、失联、启动")
    lost = stop(FULL, "失联")
    hold(f"STALE_S = {g.STALE_S}：{FULL:.0f} mm/s 时失联后最多再走 {lost:.0f} mm，80 mm 以内", lost <= 80)
    hold(f"失联时正好到边也来得及停（要 {lost:.0f} mm，只有 {R['edge']['plain']:.0f}）", lost <= R["edge"]["plain"], False)
    hold("STALE_S 至少够核心读 5 次、测距测 3 次", g.STALE_S >= max(5 * T_POLL, 3 * 2 * T_TOF))
    hold(f"MARGIN = {g.MARGIN:.0f} ≥ 近处测距误差 15 [文献] + 一格 {g.UNIT_MM:.0f} + 延时 {g.V_STOP * LAG['踩空']:.0f}", g.MARGIN >= 15 + g.UNIT_MM + g.V_STOP * LAG["踩空"])
    hold(f"TTC_S = {g.TTC_S}：按规则减速只要 {g.CAP_FULL / g.TTC_S:.0f} mm/s²，斜着开也刹得住", g.CAP_FULL / g.TTC_S < RIM)
    hold("TTC_S 比延时长 3 倍以上，不会冲过停车点", g.TTC_S > 3 * LAG["踩空"])
    # 对着墙开：真按 guard.limit() 走一遍
    for name, deg, human in (("正着", 90.0, False), ("斜着", 45.0, False), ("人遥控", 90.0, True)):
        x, v, t, hist = 400.0, 0.0, 0.0, [255] * 40
        u = math.cos(deg * D), math.sin(deg * D)
        while t < 30:
            hist.append(min(255, max(0, int(x // g.UNIT_MM))))
            f = [255] * 16
            for k in range(16):
                f[k] = hist[-1 - round(LAG["踩空"] / 0.01)] if abs((k * 22.5 - deg + 180) % 360 - 180) < 46 else 255
            want = min(FULL, v + 4.0)
            s, why, *_ = g.limit(g.Block(free=f), want * u[0], want * u[1], 0.0, human)
            v = max(want * s, v - 0.01 * 0.5 / brake(1.0, deg))
            x, t = x - v * 0.01, t + 0.01
            if x <= 0:
                break
        print(f"  {name}对着墙开 400 mm：停在离墙 {max(x, 0):.0f} mm" + ("（慢慢靠上去，碰到防撞圈才停）" if human else ""))
        if not human:
            R["wall"] = min(R.get("wall", 1e9), x)
            hold(f"{name}不碰墙，也不离得太远", 20 < x < 60)
    print(f"  突然冒出来的东西：离防撞圈 {stop(FULL, '踩空', 90):.0f} mm（正）/ {stop(FULL, '踩空'):.0f} mm（斜）以外才来得及停，再近就靠防撞圈")
    one = LOAD_BYTES * 9 / I2C_HZ
    print(f"  VL53L5CX 装程序：一只 {one:.1f} s；一个半环 6 只，一起写 {one:.1f} s，一只只写 {6 * one:.1f} s")
    hold(f"BOOT_S = {g.BOOT_S}：6 只一起写来得及", one + 1.5 < g.BOOT_S)
    hold("BOOT_S：一只只写也来得及", 6 * one < g.BOOT_S, False)


# ------------------------------------------------------------------ 测距看不看得见：光线投射
INF = 1e9


def _cyl(o, d, p0, p1, r):
    a = np.subtract(p1, p0, dtype=float)
    L = np.linalg.norm(a)
    a /= L
    oc = o - np.asarray(p0, float)
    da, oa = d @ a, oc @ a
    dp, op = d - da[..., None] * a, oc - oa[..., None] * a
    A, B, C = (dp * dp).sum(-1), (dp * op).sum(-1), (op * op).sum(-1) - r * r
    disc = B * B - A * C
    t = (-B - np.sqrt(np.maximum(disc, 0))) / np.maximum(A, 1e-12)
    h = oa + t * da
    t = np.where((disc > 0) & (t > 1e-3) & (h >= 0) & (h <= L) & (A > 1e-12), t, INF)
    c = np.where(t < INF, np.abs(((op + np.minimum(t, 1e5)[..., None] * dp) / r * d).sum(-1)), 0)
    for h0 in (0.0, L):
        tc = (h0 - oa) / np.where(np.abs(da) < 1e-12, 1e-12, da)
        q = op + np.clip(tc, -1e5, 1e5)[..., None] * dp
        ok = (tc > 1e-3) & ((q * q).sum(-1) <= r * r) & (tc < t)
        t, c = np.where(ok, tc, t), np.where(ok, np.abs(da), c)
    return t, c


def _box(o, d, mid, half, yaw=0.0):
    c, s = math.cos(yaw), math.sin(yaw)
    M = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])
    oc, dd = (o - np.asarray(mid, float)) @ M.T, d @ M.T
    inv = 1 / np.where(np.abs(dd) < 1e-12, 1e-12, dd)
    a, b = (-np.asarray(half) - oc) * inv, (np.asarray(half) - oc) * inv
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    tn, k = lo.max(-1), lo.argmax(-1)
    return np.where((tn <= hi.min(-1)) & (tn > 1e-3), tn, INF), np.abs(np.take_along_axis(dd, k[..., None], -1)[..., 0])


def _cast(o, d, solids):
    t, c = np.full(o.shape[:-1], INF), np.zeros(o.shape[:-1])
    for f, *a in solids:
        tt, cc = f(o, d, *a)
        m = tt < t
        t, c = np.where(m, tt, t), np.where(m, cc, c)
    return t, c


def _body():
    """机身的粗外形（待机姿态）。"""
    def at(u, z, a):
        return u * math.cos(a * D), u * math.sin(a * D), z
    b = [(_cyl, (0, 0, 206), (0, 0, 219), 79), (_cyl, (0, 0, 219), (0, 0, 356), 33), (_box, (0, 6.5, 515.5), (114, 87.5, 155.5))]
    for a in g.HOOD_DEG:
        b += [(_cyl, at(141, 50, a), at(220, 50, a), 66), (_cyl, at(99, 70, a), at(151, 70, a), 40)]
        leg = [(62, 180), (86, 170), (110, 160), (132, 143), (150, 125)]
        b += [(_cyl, at(*p, a), at(*q, a), 18.5) for p, q in zip(leg, leg[1:])]
    for side in ("right", "left"):
        ch = kin.arm_chain(kin.POSES["rest"], side, 108.5)
        pts = [ch[k] for k in ("shoulder", "elbow", "wrist", "port", "tcp")]
        b += [(_cyl, p, q, r) for p, q, r in zip(pts, pts[1:], (30, 28, 30, 26))]
    return b


def coverage():
    head("5 测距看不看得见（领圈 8 只朝下 20°、4 只朝上 52°，4×4 区；亮处 17% 灰板 900 mm、暗处 1900 mm [文献]）")
    N, sub, half = 4, 4, math.tan(22.5 * D)
    e = ((np.arange(N * sub) + 0.5) / (N * sub) * 2 - 1) * half
    X, Y = np.meshgrid(e, e)
    X, Y = (m.reshape(N, sub, N, sub).transpose(0, 2, 1, 3).reshape(N * N, sub * sub) for m in (X, Y))
    org, V = [], []
    for n, z, el in ((8, 236.0, -20.0), (4, 240.0, 52.0)):
        for k in range(n):
            a = 2 * math.pi * k / n
            f = np.array([math.cos(el * D) * math.cos(a), math.cos(el * D) * math.sin(a), math.sin(el * D)])
            r = np.array([math.sin(a), -math.cos(a), 0.0])
            d = f + X[..., None] * r + Y[..., None] * np.cross(r, f)
            V.append(d / np.linalg.norm(d, axis=-1, keepdims=True))
            org.append(np.broadcast_to([60 * math.cos(a), 60 * math.sin(a), z], d.shape))
    org, V = np.array(org), np.array(V)
    tb, cb = _cast(org, V, _body())
    tf = np.where(V[..., 2] < -1e-6, -org[..., 2] / np.minimum(V[..., 2], -1e-6), INF)
    floor = tf < tb
    back = np.where(floor, tf, tb)
    own = ((tb < tf) & (tb < 400)).mean(-1) > 0.5                               # 这一格主要被自己的机身占住

    def seen(solids, rho, reach):
        t, c = _cast(org, V, solids)
        hit = t < back
        sig = np.where(hit, rho * c / np.maximum(t, 20) ** 2, 0).mean(-1)
        bg = np.where(~hit & (back < 3000), 0.3 * np.where(floor, np.abs(V[..., 2]), cb) / np.maximum(back, 20) ** 2, 0).mean(-1)
        return bool(((sig >= 0.17 / reach ** 2) & (sig >= 0.5 * bg) & ~own).any())

    def ring(k):
        """防撞圈外形上均匀的 k 个点和朝外的方向。"""
        P = np.array(W.OUTLINE)
        seg = np.roll(P, -1, 0) - P
        L = np.hypot(*seg.T)
        for s in (np.arange(k) + 0.5) * L.sum() / k:
            i = 0
            while s > L[i]:
                s, i = s - L[i], i + 1
            u = seg[i] / L[i]
            yield P[i] + u * s, np.array([u[1], -u[0]])

    def post(r, z0, z1):
        return lambda p, n, c: [(_cyl, (*(p + n * (c + r)), z0), (*(p + n * (c + r)), z1), r)]

    def block(a, b, h):
        return lambda p, n, c: [(_box, (*(p + n * (c + a)), h / 2), (a, b, h / 2), math.atan2(n[1], n[0]))]

    def slab(z0, z1):
        return lambda p, n, c: [(_box, (*(n * (p @ n + c + 300)), (z0 + z1) / 2), (300, 500, (z1 - z0) / 2), math.atan2(n[1], n[0]))]
    things = (("小腿 Φ100", post(50, 60, 480), .17), ("椅子腿 Φ30", post(15, 0, 420), .35), ("细腿 Φ10", post(5, 0, 420), .35), ("鞋，高 70", block(50, 50, 70), .17),
              ("玩具，60 见方", block(30, 30, 60), .35), ("拖鞋，高 30", block(50, 50, 30), .17), ("书桌沿，高 72 cm", slab(695, 720), .35), ("茶几沿，高 45 cm", slab(420, 450), .35))
    dist = (40, 100, 200, 300)
    pts = list(ring(48))
    print(f"  绕车一圈取 48 个方向，看得见的比例（%）。离防撞圈 {' / '.join(map(str, dist))} mm")
    R["see"] = {}
    for name, f, rho in things:
        row = {}
        for lab, r, reach in (("亮处", rho, 900.0), ("亮处，黑的 4%", 0.04, 900.0), ("暗处，黑的 4%", 0.04, 1900.0)):
            row[lab] = [round(100 * float(np.mean([seen(f(p, n, c), r, reach) for p, n in pts]))) for c in dist]
        R["see"][name] = row
        print(f"  {name:<12s}" + "   ".join(f"{k} " + " / ".join(f"{x:3d}" for x in v) for k, v in row.items()))
    hold("平常颜色的小腿、椅子腿、桌沿在 40–300 mm 全看得见（CAP_FULL、MARGIN 靠它）",
         all(min(R["see"][k]["亮处"]) == 100 for k in ("小腿 Φ100", "椅子腿 Φ30")) and min(R["see"]["书桌沿，高 72 cm"]["亮处"][:3]) == 100)
    lo = 42.5 * D
    R["low"] = 236 - (W.AXIS - 60) * math.tan(lo)
    print(f"  贴着防撞圈时，矮于 {R['low']:.0f} mm 的东西在视线下面：60 mm 高的在 {60 + (236 - 60) / math.tan(lo) - W.AXIS:.0f} mm 处消失，30 mm 高的在 {60 + (236 - 30) / math.tan(lo) - W.AXIS:.0f} mm 处消失")
    up = [240 + (W.AXIS - 60) * math.tan(a * D) for a in (2.5, 29.5)]
    print(f"  两排之间有一条缝：在防撞圈的位置，离地 {up[0]:.0f}–{up[1]:.0f} mm 高、不往下延伸的东西看不见；朝上只有 4 只，斜角方向的窄东西也看不见")


# ------------------------------------------------------------------ 翻倒
def tipping():
    head("6 刹车会不会翻")
    w = CALC["support"]["wheels_xy"]
    four = np.array([w[k] for k in ("fr", "fl", "rl", "rr")])
    three = np.array([w["fr"], w["fl"], [0.0, CALC["support"]["rear_axle_mid_y"]]])
    same("计算书的轮子到中心", round(float(np.hypot(*(four[0] - four.mean(0)))), 1), g.BASE_R, 0.1)
    cases = [(n, p) for n, p in CALC["poses"].items()] + [(n + " 持 300 g", p["with_payload"]) for n, p in CALC["poses"].items() if "with_payload" in p]
    out = {}
    for lab, poly in (("四只轮都着地", four), ("后摆梁没到限位（三点）", three)):
        best, slope = (9e9, ""), (90.0, "")
        for name, p in cases:
            x, y, h = p["cog_mm"]
            e = np.roll(poly, -1, 0) - poly
            n = np.stack([e[:, 1], -e[:, 0]], 1) / np.hypot(*e.T)[:, None]
            d = ((poly - [x, y]) * n).sum(1)
            for a in range(0, 360, 5):
                u = np.array([math.cos(a * D), math.sin(a * D)])
                dec = 0.5 / brake(1.0, a)
                lean = n @ u
                for di, li in zip(d, lean):
                    if li > 1e-6:
                        best = min(best, (G * 1e3 * di / h / li / dec, f"{name}，往 {a}° 刹"))
                        r = di / h / li                                        # g·sinθ + a = r·g·cosθ
                        k = dec / (G * 1e3)
                        th = math.degrees(math.atan(r) - math.asin(min(1.0, k / math.sqrt(1 + r * r))))
                        slope = min(slope, (th, f"{name}，往 {a}°"))
        out[lab] = best[0], slope[0]
        print(f"  {lab}：平地上最差还有 {best[0]:.1f} 倍余量（{best[1]}）；下坡刹车，坡到 {slope[0]:.1f}° 才翻（{slope[1]}）")
    R["tip"] = out
    lim = limit(BASE, "tilt_max")
    hold("平地刹车不翻（余量 1.5 倍以上）", min(v[0] for v in out.values()) > 1.5)
    lift = min(p["a_crit_E60_ms2"] for p in CALC["braking_and_push"]["by_pose"].values()) * 1e3
    hold(f"往前刹 {0.5 / brake(1.0):.0f} mm/s² 不抬后轮（临界 {lift:.0f}，计算书 3.1）", 0.5 / brake(1.0) < lift)
    hold(f"倾角到 {lim:.0f}°（清单 tilt_max）才急刹，也不翻（三点最差 {out['后摆梁没到限位（三点）'][1]:.1f}°）", min(v[1] for v in out.values()) > lim, False)
    x = []
    for name, p in cases:
        for _, d, _, _ in p["tip_triangle"]:
            h = p["cog_mm"][2]
            dh = math.hypot(d, h) - h
            x.append(math.sqrt(2 * G * 1e3 * dh * (h * h + d * d)) / h)
    print(f"  底盘撞上绊住轮子的东西（门槛）：{min(x):.0f} mm/s 以上才会翻过去")
    hold("CAP_FULL 绊住不翻", min(x) > 1.5 * g.CAP_FULL)
    q = CALC["braking_and_push"]["by_pose"]
    m, h = CALC["poses"]["rest"]["mass_g"] / 1e3, CALC["poses"]["rest"]["cog_mm"][2]
    R["push_head"] = min(p["head_push_tri_N"] for p in q.values())
    R["fall_J"] = m * G * (h - 114) / 1e3
    R["stair_J"] = m * G * 0.18
    print(f"  但是在头顶推 {R['push_head']:.0f} N（约 {R['push_head'] / G:.1f} kg）就倒；倒下来约 {R['fall_J']:.0f} J，从一级 18 cm 台阶掉下去约 {R['stair_J']:.0f} J")
    hold("孩子扶一把也不倒（头顶推 50 N [假设]）", R["push_head"] > 50, False)
    p, top = CALC["poses"]["rest"], CALC["dims"]["height_z"]

    def tip_push(poly, extra=0.0):
        """头顶水平推多大才倒；extra：在四轮中心压多少 kg 配重。"""
        c = (np.array(p["cog_mm"][:2]) * m + four.mean(0) * extra) / (m + extra)
        e = np.roll(poly, -1, 0) - poly
        n = np.stack([e[:, 1], -e[:, 0]], 1) / np.hypot(*e.T)[:, None]
        return float((((poly - c) * n).sum(1)).min() * (m + extra) * G / top)
    R["ballast"] = [tip_push(three), tip_push(four), tip_push(four, 5.0)]
    print("  待机时头顶推多大才倒：" + "，".join(f"{t} {v:.0f} N" for t, v in zip(("现在", "后摆梁锁死", "锁死再加 5 kg 配重"), R["ballast"])))


# ------------------------------------------------------------------ 手臂
L_TCP = kin.L_UPPER + kin.L_FORE + kin.L_WRIST + 108.5                          # P1 夹爪指尖


def arm_model():
    """从计算书的扭矩反推两段的质量分布（空手，含夹爪）。单位 kg、m。"""
    c = CALC["arm_joints"]["cases"]["hold"]
    lt, lf = L_TCP / 1e3, (L_TCP - kin.L_UPPER) / 1e3
    m2 = c["forearm_moving_g"] / 1e3 - 0.3
    M2 = c["S3_Nm"] / G - 0.3 * lf                                              # 前臂对肘的质量矩
    m1 = c["arm_moving_g"] / 1e3 - 0.3 - m2
    M1 = c["S1_Nm"] / G - 0.3 * lt - M2                                         # 上臂（带着前臂的质量）对肩的质量矩
    L1 = kin.L_UPPER / 1e3
    c1 = (M1 - L1 * m2) / m1
    return dict(M1=M1, M2=M2, I1=m1 * (c1 ** 2 + 0.03 ** 2) + L1 * L1 * m2, I2=1.21 * M2 ** 2 / m2, L1=L1, lf=lf)


def drop(q1, q3, spring=0.0, short=False, load=0.0, T=1.6, dt=2e-4, track=False):
    """断电后手臂自己掉（肩 S1、肘 S3，竖直平面；不算电机发电的阻力，偏坏）。q1、q3 是数组（度）。
    spring：肩上平衡弹簧在上臂水平时的力矩（N·m），随 sin(上臂角) 变，垂下时为 0。
    short：断电后把 12 V 线短接，舵机被拖着转时自己发电刹车（驱动桥的二极管要吃掉约 2.2 V [假设]）。返回指尖最快速度、砸到头的力等。"""
    a = arm_model()
    L1, lf = a["L1"], a["lf"]
    M1, M2, I1, I2 = a["M1"] + load * L1, a["M2"] + load * lf, a["I1"] + load * L1 * L1, a["I2"] + load * lf * lf
    t1, t3 = np.radians(np.asarray(q1, float)), np.radians(np.asarray(q3, float))
    k = np.broadcast_to(np.asarray(spring, float), t1.shape)
    w1, w3 = np.zeros_like(t1), np.zeros_like(t1)
    top, when, force, log = np.zeros_like(t1), np.zeros_like(t1), np.zeros_like(t1), []
    kh, mh = BODY["头骨、前额"]
    for i in range(int(T / dt)):
        A, B = t1, t1 + t3                                                      # 上臂、前臂离竖直的角
        wa, wb = w1, w1 + w3
        f1, f3 = -FRIC * np.tanh(w1 / 0.02), -FRIC * np.tanh(w3 / 0.02)
        if short:
            f1 = f1 - np.sign(w1) * STALL["S1"] * np.maximum(np.abs(w1) / NOLOAD["S1"] - 2.2 / 12, 0)
            f3 = f3 - np.sign(w3) * STALL["其他"] * np.maximum(np.abs(w3) / NOLOAD["其他"] - 2.2 / 12, 0)
        s, c = L1 * M2 * np.sin(A - B), L1 * M2 * np.cos(A - B)
        ra = -M1 * G * np.sin(A) + k * np.sin(A) + f1 - f3 - s * wb * wb
        rb = -M2 * G * np.sin(B) + f3 + s * wa * wa
        a11, a12, a22 = I1 + 2 * ROTOR, c - ROTOR, I2 + ROTOR
        det = a11 * a22 - a12 * a12
        w1, wb = w1 + (ra * a22 - rb * a12) / det * dt, wb + (a11 * rb - a12 * ra) / det * dt
        lo, hi = np.radians(kin.ARM_LIMITS["s3"])                                # 肘到限位：两段合成一根一起转，角动量不变
        stop3 = ((t3 <= lo) & (wb < w1)) | ((t3 >= hi) & (wb > w1))
        one = ((a11 + a12) * w1 + (a12 + a22) * wb) / (a11 + 2 * a12 + a22)
        w1, wb = np.where(stop3, one, w1), np.where(stop3, one, wb)
        lo, hi = np.radians(kin.ARM_LIMITS["s1"])                                # 肩到限位：上臂停，前臂接着甩
        stop1 = ((t1 <= lo) & (w1 < 0)) | ((t1 >= hi) & (w1 > 0))
        wb = np.where(stop1, wb + a12 / a22 * w1, wb)
        w1 = np.where(stop1, 0.0, w1)
        w3 = wb - w1
        t1, t3 = t1 + w1 * dt, t3 + w3 * dt
        if i % 10 == 0:
            A, B, wa, wb = t1, t1 + t3, w1, w1 + w3
            vx, vz = L1 * np.cos(A) * wa + lf * np.cos(B) * wb, L1 * np.sin(A) * wa + lf * np.sin(B) * wb
            v = np.hypot(vx, vz)
            ux, uz = vx / np.maximum(v, 1e-6), vz / np.maximum(v, 1e-6)
            ja, jb = L1 * (np.cos(A) * ux + np.sin(A) * uz), lf * (np.cos(B) * ux + np.sin(B) * uz)
            inv = (ja * ja * a22 - 2 * ja * jb * a12 + jb * jb * a11) / det      # 指尖沿运动方向的等效质量的倒数
            F = v * np.sqrt(kh / (inv + 1 / mh))
            m = v > top
            top, when = np.where(m, v, top), np.where(m, i * dt, when)
            force = np.maximum(force, F)
            if track:
                log.append((i * dt, *v))
    return dict(v=top, t=when, F=force, end=(np.degrees(t1), np.degrees(t3)), log=log)


def arms():
    head("7 手臂碰人、夹手")
    print("  关节在堵转扭矩下，离转轴多远以内力会超过上限（慢慢夹住，成人）：")
    R["reach"] = {}
    for s, T in STALL.items():
        R["reach"][s] = {b: T / F * 1e3 for b, F in LIMIT.items()}
        print(f"    {s}（{T} N·m）：" + "，".join(f"{b} {T / F * 1e3:.0f} mm" for b, F in (("脸", 65), ("手、手指", 140))))
    F = {"肩 S1 推，指尖": STALL["S1"] / L_TCP * 1e3, "肘 S3 推，指尖": 2.94 / (L_TCP - kin.L_UPPER) * 1e3, "肩 S2 夹，肘和躯干之间": 2.94 / kin.L_UPPER * 1e3,
         "肘窝，离轴 35 mm": 2.94 / 35 * 1e3, "肩球旁，离轴 35 mm": STALL["S1"] / 35 * 1e3}
    R["force"] = F
    for k, v in F.items():
        print(f"    {k}：{v:.0f} N")
    print("    夹爪：软件上限 20 N，舵机力矩上限折合 22 N")
    hold("手指夹在任何离轴 35 mm 以外的地方都不超过 140 N", max(F.values()) <= 140.5)
    print("  多久发现碰到：落后规划 8° + 0.2 s × 角速度，再加轮流读 5 只舵机的 50 ms")
    print("  （同类舵机的公开仿真模型里落后 4° 就出满力 [文献]，所以碰到以后、停下以前，力都按堵转算）")
    same("固件和模拟器的碰到判定（度）", cpp("TOUCH_DEG"), ArmSim.TOUCH_DEG)
    same("固件和模拟器的碰到判定（s）", round(cpp("TOUCH_LAG"), 3), ArmSim.TOUCH_LAG)
    for w in (90, 60, 45, 30):
        lag = cpp("TOUCH_DEG") + cpp("TOUCH_LAG") * w
        print(f"    {w} 度/秒：落后 {lag:.0f}°，{lag / w + 0.05:.2f} s")
    print("  底盘开着时，右手指尖比防撞圈多伸出多少（负数 = 在圈里面）：")
    R["out"] = {}
    for n, z in (("rest", "待机"), ("ready", "准备抓取"), ("handover", "递东西"), ("reach", "前伸"), ("down", "垂下")):
        t = kin.arm_chain(kin.POSES[n], "right", 108.5)["tcp"]
        R["out"][z] = (W.gap(t[0], t[1]), t[2])
    print("    " + "，".join(f"{z} {d:.0f} mm（高 {h:.0f}）" for z, (d, h) in R["out"].items()))
    k, mh = BODY["脸"]
    mb = CALC["poses"]["rest"]["mass_g"] / 1e3
    R["poke"] = {v: v / 1e3 * math.sqrt(k / (1 / mb + 1 / mh)) for v in (AGENT["base_speed_loaded"], FULL)}
    print("  伸直的手随车顶到脸（整车的重量都在后面）：" + "，".join(f"{v:.0f} mm/s 约 {f:.0f} N" for v, f in R["poke"].items()) + f"；之后最多再推 {R['push']:.0f} N")
    hold(f"伸着手开车顶到脸不超过 {LIMIT['脸']:.0f} N", max(*R["poke"].values(), R["push"]) <= LIMIT["脸"], False)
    mR = CALC["arm_joints"]["cases"]["hold"]["arm_moving_g"] / 1e3
    mR = (mR - 0.3) / 2 + 0.3                                                   # 标准的简化：运动部分的一半 + 负载
    R["v_ok"] = {}
    for b, k2 in (("脸", 1), ("头骨、前额", 1), ("手、手指", 2)):                 # 短碰：头和脸不加倍，手加倍
        k, mh = BODY[b]
        R["v_ok"][b] = k2 * LIMIT[b] / math.sqrt(k / (1 / mh + 1 / mR))
    print(f"  指尖碰上去（等效质量 {mR:.2f} kg）不超上限的速度：" + "，".join(f"{b} {v * 1e3:.0f} mm/s" for b, v in R["v_ok"].items()))
    for w, who in ((limit(ARM, "joint_speed_max"), "清单上限"), (AGENT["arm_speed_max"], "agent 上限"), (AGENT["arm_speed_default"], "agent 默认")):
        one, two = w * D * L_TCP, w * D * (2 * L_TCP - kin.L_UPPER)
        print(f"    {who} {w:.0f} 度/秒：直臂指尖 {one:.0f} mm/s，肩肘同向一起动 {two:.0f} mm/s")
    k, mh = BODY["脸"]
    R["v_pad"] = LIMIT["脸"] / math.sqrt(1 / (1 / k + 1 / PAD) / (1 / mh + 1 / mR)) * 1e3
    slow = R["v_ok"]["脸"] / (2 * L_TCP - kin.L_UPPER) / D * 1e3
    R["slow"] = slow
    print(f"  两种改法：手和前臂包软垫（{PAD / 1e3:.0f} N/mm [假设]），打脸不超的速度变成 {R['v_pad']:.0f} mm/s；或者把关节速度降到 {slow:.0f} 度/秒，抬 90° 要 {1.875 * 90 / slow:.0f} s（45 度/秒时 {1.875 * 90 / 45:.1f} s）")
    # 真按路径算：起停平滑（最小加加速度），取指尖最快的一刻
    rng, lim = np.random.default_rng(1), np.array(list(kin.ARM_LIMITS.values()))
    moves = [(kin.POSES[a], kin.POSES[b], a, b) for a in kin.POSES for b in kin.POSES if a != b]
    while len(moves) < 356:
        a, b = rng.uniform(lim[:, 0], lim[:, 1]), rng.uniform(lim[:, 0], lim[:, 1])
        if not (kin.keep_out_violations(list(a), "right", 108.5) or kin.keep_out_violations(list(b), "right", 108.5)):
            moves.append((a, b, "随机", "随机"))
    s = np.linspace(0, 1, 41)
    s = 10 * s**3 - 15 * s**4 + 6 * s**5

    def tip(a, b, w):
        """关节峰值 w 度/秒 时，指尖最快多少 mm/s。"""
        p = np.array([kin.arm_chain([x + (y - x) * t for x, y in zip(a, b)], "right", 108.5)["tcp"] for t in s])
        return float(np.linalg.norm(np.diff(p, axis=0), axis=1).max()) * 40 * w / (1.875 * max(abs(x - y) for x, y in zip(a, b)))
    plain = max((tip(a, b, AGENT["arm_speed_default"]), x, y) for a, b, x, y in moves[:56])
    real = max(tip(a, b, arm_speed(a, b, "right", 108.5)) for a, b, *_ in moves)
    R["tip_speed"] = plain[0], real
    print(f"  只限关节 {AGENT['arm_speed_default']:.0f} 度/秒不够：{plain[1]} → {plain[2]} 时几个关节一起动，指尖有 {plain[0]:.0f} mm/s；所以再限指尖 {AGENT['arm_tip_speed']:.0f} mm/s")
    hold(f"agent 默认速度，56 种姿态切换和 300 次随机动作，打到脸都不超（指尖最快 {real:.0f} mm/s）", real < R["v_ok"]["脸"] * 1e3)

    head("8 断电后手臂自己掉")
    m = arm_model()
    print(f"  空手平举时肩要 {(m['M1'] + m['M2']) * G:.2f} N·m、肘要 {m['M2'] * G:.2f} N·m，断电后摩擦只有约 {FRIC} N·m：一定会掉")
    pose = ("hold", "reach", "handover", "ready", "rest")
    zh = dict(hold="平举", reach="前伸", handover="递东西", ready="准备抓取", rest="待机")
    q = np.array([(kin.POSES[p][0], kin.POSES[p][2]) for p in pose]).T
    r, rl = drop(*q, track=True), drop(*q, load=0.3)
    R["drop"] = dict(names=[zh[p] for p in pose], log=r["log"], v=r["v"], t=r["t"])
    for i, p in enumerate(pose):
        print(f"    {zh[p]}：{r['t'][i]:.2f} s 时最快 {r['v'][i]:.1f} m/s，砸到头约 {r['F'][i]:.0f} N；拿着 300 g 时 {rl['v'][i]:.1f} m/s、{rl['F'][i]:.0f} N")
    hold(f"断电掉下来砸到头不超过 {LIMIT['头骨、前额']:.0f} N", max(r["F"]) <= LIMIT["头骨、前额"], False)

    head("9 肩上要不要弹簧")
    top = m["M1"] * G
    print(f"  弹簧只能用平衡式的（手臂垂下时力矩为 0，水平时最大）。水平时超过 {top:.2f} N·m，空手垂着的手臂就站不住，会自己往后翘，所以最多 {top * 0.8:.1f}")
    R["spring"], s1 = [], CALC["arm_joints"]["cases"]["hold"]["S1_Nm"]
    for k, sh in ((0.0, False), (0.4, False), (0.8, False), (0.0, True), (0.8, True)):
        a = drop(*q, spring=k, short=sh)
        R["spring"].append((k, sh, a["v"], a["F"]))
        print(f"    弹簧 {k:.1f} N·m{'，12 V 线短接' if sh else ''}：" + "，".join(f"{zh[p]} {v:.1f} m/s {f:.0f} N" for p, v, f in zip(pose, a["v"], a["F"]))
              + ("" if sh else f"；平举 300 g 时肩舵机 {s1 - k:.2f} N·m"))
    soft = math.sqrt(PAD / (PAD + BODY["头骨、前额"][0]))
    R["pad"] = [(max(f) * soft, max(f) * soft / PAD * 1e3) for _, _, _, f in R["spring"]]
    print(f"  再包 {PAD / 1e3:.0f} N/mm 的软垫 [假设]，最坏姿态：" + "，".join(f"{n} {f:.0f} N（垫子压 {x:.0f} mm）" for n, (f, x) in zip(("什么都不加", "弹簧 0.4", "弹簧 0.8", "短接", "弹簧 0.8 加短接"), R["pad"])))
    hold(f"最硬的弹簧（{top * 0.8:.1f} N·m）能让砸到头的力降到 {LIMIT['头骨、前额']:.0f} N 以内", max(R["spring"][2][3]) <= LIMIT["头骨、前额"], False)

    head("10 低电收臂 8 s 够不够")
    acc = cpp("FOLD_DEG_S")
    far = max((max(abs(lo - t), abs(hi - t)), j) for (j, (lo, hi)), t in zip(list(kin.ARM_LIMITS.items())[:4], kin.POSES["down"]))
    T = 1.875 * far[0] / acc
    R["fold"] = T
    print(f"  最远的关节 {far[1]} 要转 {far[0]:.0f}°，峰值 {acc:.0f} 度/秒 → {T:.1f} s，加到位检查 0.8 s = {T + 0.8:.1f} s")
    hold(f"FOLD_MS = {cpp('FOLD_MS'):.0f}：任何姿态都收得完", T + 0.8 <= cpp("FOLD_MS") / 1e3)
    rng = np.random.default_rng(1)
    n = hit = 0
    while n < 300:
        a = [rng.uniform(*kin.ARM_LIMITS[j]) for j in kin.JOINTS]
        if kin.keep_out_violations(a, "right", 108.5):
            continue
        b = list(kin.POSES["down"][:4]) + [a[4]]
        n += 1
        hit += any(kin.keep_out_violations([x + (y - x) * i / 20 for x, y in zip(a, b)], "right", 108.5) for i in range(1, 21))
    print(f"  随机 {n} 个姿态直接收下来，{hit} 个路上会蹭到自己的机身（碰到就停在那里，8 s 到了断力）")


# ------------------------------------------------------------------ 常数逐个核对
def constants():
    head("11 三处代码和清单的常数")
    for n in ("CAP_FULL", "CAP_BUMP", "CAP_NONE", "ESCAPE", "MARGIN", "TTC_S", "V_STOP", "CREEP", "YAW_MARGIN", "YAW_STOP", "YAW_CREEP", "YAW_FREE", "KP"):
        same(f"guard.py / guard.cpp {n}", getattr(g, n), cpp(n))
    for a, b, k in (("BASE_R", "WHEEL_ARM", 1), ("STOP_ACC", "GUARD_STOP_ACC", 1), ("UNIT_MM", "GUARD_UNIT_MM", 1), ("FAR", "GUARD_FAR", 1),
                    ("STALE_S", "GUARD_STALE_MS", 1e-3), ("BOOT_S", "GUARD_BOOT_MS", 1e-3), ("LEN", "GUARD_LEN", 1)):
        same(f"guard.py {a} / 固件 {b}", getattr(g, a), cpp(b) * k, 1e-9)
    same("guard.py / kin.py BASE_R", g.BASE_R, kin.BASE_R)
    x = BASE["x_h"]["guard"]
    for a, b in ((g.CAP_FULL, x["speed_mm_s"]["ok"]), (g.CAP_BUMP, x["speed_mm_s"]["limited"]), (g.CAP_NONE, x["speed_mm_s"]["none"]), 
                 (g.MARGIN, x["stop_margin_mm"]), (g.TTC_S, x["ttc_s"]), (W.AXIS, x["outline_mm"]["axis"]), (W.DIAG, x["outline_mm"]["diagonal"])):
        same("代码 / 底盘清单", a, b)
    hold(f"CAP_FULL 不超过清单的绝对上限 {MODULE:.0f}", FULL <= MODULE)
    hold(f"agent 的上限 {AGENT['base_speed_max']:.0f}、默认 {AGENT['base_speed_default']:.0f} 都不超过 CAP_FULL", max(AGENT["base_speed_max"], AGENT["base_speed_default"]) <= FULL)
    for a, b, k in (("FOLD_S", "FOLD_MS", 1e-3), ("RAIL_OFF_S", "RAIL_OFF_MS", 1e-3), ("RAIL_GONE_S", "RAIL_GONE_MS", 1e-3), ("BENCH_S", "BENCH_S", 1),
                    ("BATT_CUT", "BATT_CUT", 1), ("BATT_FLOOR", "BATT_FLOOR", 1)):
        same(f"模拟器 {a} / 固件 {b}", getattr(SimCore, a), round(cpp(b) * k, 4))


if __name__ == "__main__":
    t0 = time.time()
    print("RWC-H1A 避障与安全停机计算。全部是设计计算，没有实测。")
    for f in (braking, edges, bumper, ranging, coverage, tipping, arms, constants):
        f()
    print(f"\n设计的短处（{len(short)} 条，不算对不上）：")
    for s in short:
        print("  - " + s)
    if bad:
        print(f"\n对不上（{len(bad)} 条）：")
        for s in bad:
            print("  - " + s)
    print(f"\n{'失败' if bad else '常数全部对得上'}，用时 {time.time() - t0:.0f} s")
    sys.exit(1 if bad else 0)
