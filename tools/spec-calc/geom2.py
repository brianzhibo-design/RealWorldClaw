# 连续位置：授权条件、带电滑动/扭转、剥离顺序、凸台误入孔
import math, itertools, sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geom_core import *

def disc_intersection_point(discs):
    """discs: [(cx,cy,r)]，返回交集中的一点或 None（候选点：圆心 + 两两圆交点）"""
    cands = [(d[0], d[1]) for d in discs]
    for (x1, y1, r1), (x2, y2, r2) in itertools.combinations(discs, 2):
        d = math.hypot(x2 - x1, y2 - y1)
        if d == 0 or d > r1 + r2 or d < abs(r1 - r2): continue
        a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
        h = math.sqrt(max(r1 * r1 - a * a, 0))
        xm, ym = x1 + a * (x2 - x1) / d, y1 + a * (y2 - y1) / d
        for sgn in (1, -1):
            cands.append((xm + sgn * h * (y2 - y1) / d, ym - sgn * h * (x2 - x1) / d))
    for p in cands:
        if all(math.hypot(p[0] - x, p[1] - y) <= r + 1e-6 for x, y, r in discs):
            return p
    return None

def req_discs(th, req, rt):
    out = []
    for i, j in req:
        q = xf(POS[j], th, (0, 0))
        out.append((POS[i][0] - q[0], POS[i][1] - q[1], PAD_R[j] + rt))
    return out

print("== 3a. 连续姿态下“DET 到位 + ID 可读(含地回路)”的组合 ==")
for dt in (0.0, 1.0, 1.2):
    rt = dt / 2
    for name, req in [("正确族 DET→DET垫, GND→GND垫", [(2, 2), (8, 8), (5, 5)]),
                      ("交换 DET→GND垫, GND→DET垫", [(2, 5), (8, 8), (5, 2)])]:
        hits = []
        for k in range(0, 3600):
            th = math.radians(k / 10)
            p = disc_intersection_point(req_discs(th, req, rt))
            if p: hits.append((k / 10, p))
        if not hits:
            print("d_t=%.1f %s：无可行姿态" % (dt, name)); continue
        angs = [h[0] if h[0] <= 180 else h[0] - 360 for h in hits]
        print("d_t=%.1f %s：可行角度范围 %.1f° 至 %.1f°" % (dt, name, min(angs), max(angs)))
    # 正确族里，可行姿态中是否同时有错接（会被授权上电而又有错位接触）
    worst = None
    for k in range(-300, 301, 5):
        th = math.radians(k / 10)
        discs = req_discs(th, [(2, 2), (8, 8), (5, 5)], rt)
        # 在交集里取网格点
        x0, y0, r0 = min(discs, key=lambda d: d[2])
        n = 20
        for a in range(-n, n + 1):
            for b in range(-n, n + 1):
                t = (x0 + r0 * a / n, y0 + r0 * b / n)
                if not all(math.hypot(t[0] - x, t[1] - y) <= r for x, y, r in discs): continue
                cs = contacts(th, t, rt)
                w = wrong(cs)
                if w and id_ok_strict(cs):
                    if worst is None or len(w) > len(worst[2]):
                        worst = (k / 10, t, w)
    if worst:
        print("  d_t=%.1f：存在“已可授权且有错接”的姿态，例：转 %.1f°、平移 (%.2f, %.2f)，错接 %s" % (
            dt, worst[0], worst[1][0], worst[1][1], [(nm(i), nm(j)) for i, j in worst[2]]))
    else:
        print("  d_t=%.1f：正确族内未发现可授权且有错接的姿态" % dt)

print("\n== 3b. VBUS(断开,经放电电阻接地) 与 DET 被同一焊盘短接，同时 ID 可读 ==")
for dt in (1.0, 1.2, 1.5):
    rt = dt / 2
    found = []
    for x in POS:  # 搭桥焊盘
        for g in MOD_GND_NET:
            req = [(2, x), (1, x), (8, 8), (5, g)]
            for k in range(0, 3600, 2):
                th = math.radians(k / 10)
                p = disc_intersection_point(req_discs(th, req, rt))
                if p:
                    found.append((nm(x), nm(g), k / 10)); break
    print("d_t=%.1f：%s" % (dt, found if found else "无"))

print("\n== 3c. 带电直线滑出（从正确位置沿方向 φ 平移 s）==")
def slide_events(rt, phi_deg, smax=3.2, ds=0.005):
    phi = math.radians(phi_deg)
    ev = {}
    s = 0.0
    while s <= smax:
        t = (s * math.cos(phi), s * math.sin(phi))
        cs = contacts(0.0, t, rt)
        if "det_break" not in ev and not det_seated(cs): ev["det_break"] = s
        if "gnd_break" not in ev and not any(i == 5 and j in MOD_GND_NET for i, j in cs): ev["gnd_break"] = s
        if "vbus_break" not in ev and (1, 1) not in cs: ev["vbus_break"] = s
        w = [(i, j) for i, j in wrong(cs)]
        if "first_wrong" not in ev and w: ev["first_wrong"] = (s, [(nm(i), nm(j)) for i, j in w])
        s += ds
    return ev
for dt in (0.0, 1.0, 1.2, 1.3):
    rt = dt / 2
    worst_gap = 9
    out = []
    for phi in range(0, 360, 15):
        ev = slide_events(rt, phi)
        fw = ev.get("first_wrong", (9, []))[0]
        gap = fw - ev["det_break"]
        worst_gap = min(worst_gap, gap)
        out.append((phi, round(ev["det_break"], 3), round(fw, 3)))
    print("d_t=%.1f：DET 断开到第一次错接的最小滑动距离 %.3f mm（负值=错接先于 DET 断开）" % (dt, worst_gap))
    print("   φ, DET断开s, 首次错接s：", out[:7])
ev = slide_events(0.5, 0)
print("d_t=1.0 φ=0° 事件：", ev)

print("\n== 3d. 带电扭转（凸台缺失/手持线头时）：绕任意点转动，DET 仍到位时的错接与掉地 ==")
def twist(rt, center, sign):
    ev = {}
    for k in range(1, 1201):
        th = sign * math.radians(k * 0.1)
        # 绕 center 转：模块点 q -> center + R(q-center)；换算成绕 C 转 + 平移
        c, s = math.cos(th), math.sin(th)
        cx, cy = center
        # 绕 C 转后 C 点映射到 C；绕 center 转时 C 映射到：
        X = cx + c * (C[0] - cx) - s * (C[1] - cy)
        Y = cy + s * (C[0] - cx) + c * (C[1] - cy)
        t = (X - C[0], Y - C[1])
        cs = contacts(th, t, rt)
        seated = det_seated(cs)
        if not seated:
            ev.setdefault("det_break", k * 0.1); break
        if "gnd_lost" not in ev and not any(i == 5 and j in MOD_GND_NET for i, j in cs):
            ev["gnd_lost"] = k * 0.1
        if "id_lost" not in ev and (8, 8) not in cs:
            ev["id_lost"] = k * 0.1
        if "vbus_lost" not in ev and (1, 1) not in cs:
            ev["vbus_lost"] = k * 0.1
        w = wrong(cs)
        if w and "first_wrong" not in ev:
            ev["first_wrong"] = (k * 0.1, [(nm(i), nm(j)) for i, j in w])
    return ev
for dt in (0.0, 1.0):
    rt = dt / 2
    ev = twist(rt, POS[2], +1); ev2 = twist(rt, POS[2], -1)
    print("d_t=%.1f 绕 DET 顶针顺转：%s" % (dt, ev))
    print("d_t=%.1f 绕 DET 顶针逆转：%s" % (dt, ev2))
# 统计：在阵列区内取转动中心，多少中心会出现“DET 仍到位而 GND 先于 VBUS 掉”或“DET 仍到位出现错接”
cnt = tot = cnt_w = 0
for cx10 in range(0, 201, 10):
    for cy10 in range(0, 201, 10):
        for sg in (1, -1):
            ev = twist(0.5, (cx10 / 10, cy10 / 10), sg)
            tot += 1
            if "gnd_lost" in ev and ev["gnd_lost"] < ev.get("vbus_lost", 999): cnt += 1
            if "first_wrong" in ev: cnt_w += 1
print("d_t=1.0，接口区 21x21 个转动中心 × 两个方向 = %d 种扭转：DET 仍到位时 GND 先于 VBUS 断开 %d 种；DET 仍到位时出现错接 %d 种" % (tot, cnt, cnt_w))

print("\n== 3e. 剥离（绕外形边翻转）各触点断开角度与顺序 ==")
for name, dist in [("左边 x=0", lambda p: p[0]), ("右边 x=20", lambda p: 20 - p[0]),
                   ("上边 y=0", lambda p: p[1]), ("下边 y=20", lambda p: 20 - p[1])]:
    ang = {nm(k): (0.4 if k == 2 else 0.8) / dist(POS[k]) for k in POS}
    order = sorted(ang.items(), key=lambda kv: kv[1])
    det = ang["DET"]
    nxt = min(v for k, v in ang.items() if k != "DET")
    print("%s：DET %.4f rad；下一触点 %.4f rad（差 %.4f rad，按 20 rad/s 剥离约 %.2f ms）；GND %.4f vs VBUS %.4f → %s" % (
        name, det, nxt, nxt - det, (nxt - det) / 20 * 1000, ang["GND"], ang["VBUS"],
        "GND 先断" if ang["GND"] < ang["VBUS"] - 1e-9 else ("同时" if abs(ang["GND"] - ang["VBUS"]) < 1e-9 else "VBUS 先断")))

print("\n== 3f. 凸台进错孔 ==")
boss = {"小凸台d2.0": ((3.0, 10.0), 2.0), "大凸台d3.0": ((17.0, 10.0), 3.0)}
holes = {"小孔d2.2": ((3.0, 10.0), 2.2), "大孔d3.2": ((17.0, 10.0), 3.2),
         "M3过孔A(3.5,3.5)": ((3.5, 3.5), 3.2), "M3过孔B(16.5,16.5)": ((16.5, 16.5), 3.2)}
bd = math.dist(boss["小凸台d2.0"][0], boss["大凸台d3.0"][0])
for (h1, (p1, d1)), (h2, (p2, d2)) in itertools.permutations(holes.items(), 2):
    if d1 < 2.0 or d2 < 3.0: continue
    hd = math.dist(p1, p2)
    play = (d1 - 2.0) / 2 + (d2 - 3.0) / 2
    print("小凸台进%s、大凸台进%s：孔距 %.2f vs 凸台距 %.2f，差 %.2f，名义间隙和 %.2f → %s" % (
        h1, h2, hd, bd, abs(hd - bd), play, "可同时进入" if abs(hd - bd) <= play else "名义尺寸下进不去"))
# 只有一个凸台进孔、另一个顶在面上时的倾斜间隙
for x in (6.19, 8.73, 11.27, 13.81):
    g = 3.0 * (x - 3.0) / 14.0
    print("小凸台进孔、大凸台顶在面上：x=%.2f 列的两面间隙约 %.2f mm（普通顶针碰焊盘需 <0.8，DET 需 <0.4）" % (x, g))
