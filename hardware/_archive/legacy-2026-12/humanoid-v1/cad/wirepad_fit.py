"""A 面口板背面：6 个 Φ2.6 电源焊线盘在后盖 Φ14 出线孔范围内放不放得下（粗算，不代替布线）。

说明：以中心为圆心 r 4.5 排一圈，转到哪个角度都和信号针焊盘的投影重叠。
所以这里用散排，找“最小余量最大”的 6 个位置，只回答“几何上放不放得下、余量多少”。
取值（都是设计值，没有画板）：大针背面焊盘 Φ3.3，信号针焊盘 Φ1.8，焊线盘 Φ2.6；
线直下穿 Φ14 孔，线外径分两种算（UL1007 约 2.4，硅胶线约 3.0）。
余量 = min(盘到大针焊盘净距, 盘到信号针焊盘净距, 盘心距 - max(线外径, 盘径), (7 - 线外径/2 - 0.5) - 盘心半径)。
其中 0.5 = 口板横移 0.4 + 后盖对中游隙 0.1（口板带着线动，后盖不动）。
这个结果只说明“6 个盘彼此之间、对针焊盘几何上不重叠”，**不等于排得下**。没有算进去的（复核逐条列出）：
  1. 9 根信号线自己的焊点和走线：散排的解把 6 个盘塞在 6 根信号针中间，针旁放不下 Φ1.2 的焊点；
  2. 网络：解里没有区分 12 V、地、5 V，12 V 盘如果落在信号区一侧，铺铜要穿过信号针之间，“三条缝”的电流估算就不成立；
  3. 16 AWG 手焊时和 0.35 mm 外的信号焊盘连锡。
结果打印到屏幕，不写文件。
"""
import math, random, sys
sys.dont_write_bytecode = True
from h1_base import PINS
BIG = [(x, y) for n, x, y, k in PINS if k == "big"]; SIG = [(x, y) for n, x, y, k in PINS if k != "big"]
RW, R_BIG, R_SIG, R_HOLE = 1.3, 1.65, 0.9, 7.0
FLOAT = 0.4 + 0.1                      # 口板横移 + 后盖对中游隙

def margin(P, od):
    m = []
    for i, (x, y) in enumerate(P):
        m.append((min(math.hypot(x - px, y - py) for px, py in BIG) - RW - R_BIG, "大针焊盘"))
        m.append((min(math.hypot(x - px, y - py) for px, py in SIG) - RW - R_SIG, "信号针焊盘"))
        m.append(((R_HOLE - od / 2 - FLOAT) - math.hypot(x, y), "出线孔边"))
        for j in range(i): m.append((math.hypot(x - P[j][0], y - P[j][1]) - max(od, 2 * RW), "线与线"))
    return min(m)

def ring(n=6, r=4.5):
    """圆周排法：r 4.5 一圈，转一周找最好的角度。"""
    best = None
    for a0 in range(0, 360 // n):
        P = [(r * math.cos(math.radians(a0 + 360 / n * k)), r * math.sin(math.radians(a0 + 360 / n * k))) for k in range(n)]
        v = margin(P, 2.4)
        if best is None or v[0] > best[0][0]: best = (v, a0)
    return best

def scatter(n, od, seed=7):
    rnd = random.Random(seed); best = None
    for _ in range(60):
        P = [(rnd.uniform(-5.5, 5.5), rnd.uniform(-5.5, 5.5)) for _ in range(n)]; cur = margin(P, od)[0]; T = 1.0
        for _ in range(6000):
            k = rnd.randrange(n); Q = list(P); Q[k] = (P[k][0] + rnd.gauss(0, 0.4 * T + 0.03), P[k][1] + rnd.gauss(0, 0.4 * T + 0.03))
            v = margin(Q, od)[0]
            if v > cur or rnd.random() < math.exp((v - cur) / (0.05 * T + 1e-4)): P, cur = Q, v
            T *= 0.9992
            if best is None or cur > best[0]: best = (cur, list(P))
    return best

if __name__ == "__main__":
    (v, why), a0 = ring()
    print(f"r 4.5 一圈 6 个：最好的起始角 {a0}°，最小余量 {v:+.2f} mm（卡在{why}）——{'放得下' if v >= 0 else '放不下'}")
    for od, name in ((2.4, "UL1007 16 AWG，外径约 2.4"), (3.0, "硅胶线 16 AWG，外径约 3.0")):
        v, P = scatter(6, od)
        near = [min(math.hypot(x - px, y - py) for x, y in P) - RW for px, py in SIG if math.hypot(px, py) < R_HOLE]
        print(f"散排 6 个（{name}）：最小余量 {v:+.2f} mm（卡在{margin(P, od)[1]}）；位置 " + " ".join(f"({x:.1f}, {y:.1f})" for x, y in sorted(P)))
        print(f"    孔内 {len(near)} 根信号针的圆心到最近电源盘铜边 {min(near):.2f}–{max(near):.2f} mm（针焊盘半径 {R_SIG}，剩下的地方要放信号焊点和走线）")
