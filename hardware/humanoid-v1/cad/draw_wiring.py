"""RWC-H1 走线图 RWC-H1-00-007（2 张）：第 1 张在零位主视图上画每根线束的走向、经过的接口与转动关节、关节处余量；第 2 张为线束表。
    python draw_wiring.py
线束数据来自 fasteners_h1.CABLES。设计稿，未试制。
"""
import math, numpy as np
from matplotlib.patches import Circle, FancyArrowPatch
from matplotlib.collections import LineCollection
import draw_h1 as H
from draw_h1 import D, cam, table, notes, finish, world_shapes
import fasteners_h1 as FH

YB, ZL = H.YB, H.ZL
COL = {"p": "#b3261e", "b": "#1f4e9c", "u": "#1b7a3d", "h": "#5b2a86", "s": "#b06000"}
LEG = [("p", "电源线（12 V / 5 V）"), ("h", "端口线束 / 模块线束（电源 + USB + 总线 + 识别）"), ("b", "舵机总线（菊链）"), ("u", "USB"), ("s", "开关、灯、传感器信号")]

def U(x, z, y=0.0):            # 上身（模型坐标 -> 世界）
    return (x, y + YB, z + ZL)
def C(x, z, y=0.0):            # 底盘（不抬高）
    return (x, y, z)
# 线束走向（零位主视图，模型坐标点列）：编号, 类别, 点列, 标注位置序号
ROUTES = [
    ("W01", "p", [U(-20, 205), U(-30, 186)]), ("W02", "p", [U(-66, 192), U(-50, 188), U(-38, 186)]),
    ("W03", "s", [U(56, 398), U(66, 380), U(66, 200), U(40, 188)]), ("W04", "s", [U(-56, 398), U(-66, 380), U(-66, 230), U(-42, 192)]),
    ("W05", "p", [U(10, 192), U(10, 230)]), ("W06", "p", [U(24, 192), U(30, 236)]), ("W08", "u", [U(-30, 250), U(-20, 260)]),
    ("W10", "s", [U(-6, 318), U(-6, 421)]),
    ("W11", "h", [U(6, 318), U(6, 410), U(0, 425)]), ("W12", "h", [U(-12, 230), U(-12, 175), U(0, 160)]),
    ("W13", "h", [U(40, 300), U(70, 360), U(80, 385)]), ("W13", "h", [U(-40, 300), U(-70, 360), U(-80, 385)]),
    ("W20", "h", [U(0, 444), U(0, 462), U(-8, 470), U(0, 478), U(0, 512), U(0, 575)]),
    ("W21", "b", [U(10, 575), U(14, 470)]), ("W22", "b", [U(14, 470), U(17, 505)]),
    ("W23", "u", [U(-6, 580), U(-6, 640)]), ("W25", "s", [U(10, 590), U(50, 598)]),
    # 右臂（世界 x>0）
    ("W30", "h", [U(108, 385), U(128, 395)]), ("W31", "b", [U(132, 395), U(140, 380)]),
    ("W32", "b", [U(145, 378), U(158, 378), U(170, 372)]), ("W33", "b", [U(170, 372), U(166, 330), U(170, 300)]),
    ("W34", "b", [U(170, 300), U(166, 250), U(170, 212)]), ("W35", "b", [U(170, 212), U(168, 150)]),
    ("W36", "h", [U(122, 392), U(150, 392), U(184, 392), U(186, 300), U(188, 280), U(186, 210), U(190, 190), U(186, 150), U(196, 134), U(186, 118), U(176, 110)]),
    ("W37", "u", [U(126, 398), U(190, 398), U(192, 300), U(194, 200), U(196, 150), U(208, 124)]),
    ("W38", "s", [U(124, 400), U(182, 400), U(180, 300), U(196, 238)]),
    ("W40", "h", [U(176, 100), U(176, 80)]), ("W41", "b", [U(176, 80), U(168, 72)]), ("W42", "s", [U(186, 78), U(206, 60), U(206, 30)]),
    # 底盘
    ("W50", "h", [C(0, 176), C(0, 136), C(0, 86)]), ("W51", "b", [C(10, 82), C(110, 76), C(126, 70)]), ("W51", "b", [C(-10, 82), C(-110, 76), C(-126, 70)]),
    ("W52", "b", [C(16, 80), C(60, 90), C(118, 66)]),
]
# 转动关节与余量
JOINTS = [
    ("J1", "颈偏航 S7", "±90°", "W20、W21", "颈座内绕偏航轴盘 U 形，余量 60 mm", U(0, 470)),
    ("J2", "颈俯仰 S8", "−30°~+30°", "W20、W22", "贴俯仰轴心过轭架，S 弯余量 30 mm", U(0, 512)),
    ("J3", "肩俯仰 S1", "−45°~+180°", "W32、W36–W38", "沿 S1 轴心穿肩座 Φ21 孔，绕轴 1 圈，余量 80 mm", U(150, 385)),
    ("J4", "肩侧摆 S2", "0~90°", "W33、W36–W38", "绕 6800 对侧轴外缘，S 弯余量 40 mm", U(176, 385)),
    ("J5", "肘 S3", "0~105°", "W34、W36–W38", "贴肘轴外侧绕过，U 弯余量 50 mm", U(176, 290)),
    ("J6", "腕俯仰 S4", "±90°", "W35、W36、W37", "贴腕轴外侧绕过，U 弯余量 40 mm", U(176, 200)),
    ("J7", "腕转 S5", "±170°", "W36、W37", "腕法兰内绕 S5 盘 1 圈螺旋，余量 90 mm", U(176, 138)),
    ("J8", "夹爪开合", "行程 28 mm", "W42", "沿滑块方向留 60 mm 自由段，卡在侧盖线槽", U(206, 45)),
    ("J9", "后摆桥", "±6°（限位 ±10°）", "W52", "从摆桥轴旁 Φ12 孔进桥，U 弯余量 30 mm", C(0, 85)),
]
SHORT = {"W11": "端口线束 H（注 1）", "W12": "端口线束 H（注 1）", "W13": "端口线束 H（注 1）", "W20": "模块线束 M（注 2）", "W30": "模块线束 M（注 2）",
         "W36": "腕口线束（注 3）", "W40": "模块线束 M（短）", "W50": "模块线束 M（注 2）"}

def sheet1():
    sh = world_shapes("zero", skip=H.INTERNAL | {"wheel_hub"}); shp = [s for *_, s in sh]
    VF = ((0, 1000, 0), (0, 0, 1)); ff = cam(*VF)
    pf = D.project_fast(shp, *VF, "h1_zero_front_wiring_v1")
    fig, ax = D.sheet(); s = 1 / 3.0
    mv = D.View(ax, pf, s, 130, 26, lw=D.THIN, color="0.62")
    F = lambda p: mv(*ff(p))
    D.text(ax, 128, 286, "走线图（零位主视图，1:3；只画右臂与夹爪的线，左侧镜像）", 3.4, ha="center")
    seen = set(); WS = []
    for wid, k, pts in ROUTES:
        xy = np.array([F(p) for p in pts])
        ax.plot(xy[:, 0], xy[:, 1], color=COL[k], lw=(1.4 if k == "h" else 0.9), solid_capstyle="round", zorder=5)
        if wid not in seen: seen.add(wid); WS.append((wid, k, xy))
    # 线号、关节号统一放：先画完所有线，再给每个号找一处不被任何线穿过、也不压别的号的位置。
    S = D.plot_segments(ax); used = []
    for *_, p in JOINTS:
        x, y = F(p); ax.add_patch(Circle((x, y), 3.2, fc="none", ec="k", lw=D.THIN, ls=(0, (2, 1)), zorder=6)); used.append((x - 3.4, y - 3.4, x + 3.4, y + 3.4))
    def along(xy, t):
        """折线上按长度比例 t 取点，返回 (点, 单位切向)。"""
        d = np.hypot(*np.diff(xy, axis=0).T); L = d.sum()
        if L < 1e-6: return xy[0], np.array([1.0, 0.0])
        a = t * L
        for i, di in enumerate(d):
            if a <= di or i == len(d) - 1:
                u = (xy[i + 1] - xy[i]) / max(di, 1e-9); return xy[i] + u * min(a, di), u
            a -= di
    def free(cx, cy, w, h):
        a0, b0, a1, b1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
        if a0 < 27 or a1 > 228 or b0 < 8 or b1 > 280: return False
        if any(a1 > u0 and a0 < u1 and b1 > v0 and b0 < v1 for u0, v0, u1, v1 in used): return False
        return D.segs_hit(S, a0 - 0.3, b0 - 0.3, a1 + 0.3, b1 + 0.3, min_len=0.05) == 0
    for wid, k, xy in WS:
        w, h = len(wid) * 1.75 + 0.6, 2.9; spot = None
        for t in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.12, 0.88):
            p, u = along(xy, t); n = np.array([-u[1], u[0]])
            for off in (0.9, 1.6, 2.6, 4.0):
                for sg in (1, -1):
                    d = off + abs(n[0]) * w / 2 + abs(n[1]) * h / 2; c = p + sg * d * n
                    if free(c[0], c[1], w, h): spot = c; break
                if spot is not None: break
            if spot is not None: break
        if spot is None:
            print("LAYOUT 线号找不到空位", wid, flush=True); m = xy[len(xy) // 2] if len(xy) > 2 else (xy[0] + xy[-1]) / 2; spot = (m[0] + 1.0 + w / 2, m[1] + 1.8)
        D.text(ax, spot[0], spot[1] - 0.85, wid, 2.0, ha="center", color=COL[k]); used.append((spot[0] - w / 2, spot[1] - h / 2, spot[0] + w / 2, spot[1] + h / 2))
    for jid, name, rng, cab, how, p in JOINTS:
        x, y = F(p); w, h = len(jid) * 2.2 + 0.8, 3.6; spot = None
        for r_ in (5.6, 6.8, 8.2, 10.0):
            for a in (135, 45, 225, 315, 180, 0, 90, 270):
                c = (x + r_ * math.cos(math.radians(a)), y + r_ * math.sin(math.radians(a)))
                if free(c[0], c[1], w, h): spot = c; break
            if spot is not None: break
        if spot is None: print("LAYOUT 关节号找不到空位", jid, flush=True); spot = (x - 4.5 - w / 2, y + 4.8)
        D.text(ax, spot[0], spot[1] - 1.1, jid, 2.6, ha="center"); used.append((spot[0] - w / 2, spot[1] - h / 2, spot[0] + w / 2, spot[1] + h / 2))
    # 图例
    lx, ly = 232, 284
    D.text(ax, lx, ly - 2, "图例", 3.4)
    for i, (k, t) in enumerate(LEG):
        y = ly - 9 - i * 5.2; ax.plot([lx, lx + 12], [y + 0.8, y + 0.8], color=COL[k], lw=(1.4 if k == "h" else 0.9)); D.text(ax, lx + 15, y, t, 2.5)
    y = ly - 9 - len(LEG) * 5.2; ax.add_patch(Circle((lx + 6, y + 0.8), 2.4, fc="none", ec="k", lw=D.THIN, ls=(0, (2, 1)))); D.text(ax, lx + 15, y, "转动关节：线束在此处留余量（见下表）", 2.5)
    rows = [("关节", "名称", "转角", "经过的线", "余量做法")] + [(j, n, r, c, h) for j, n, r, c, h, _ in JOINTS]
    yb = table(ax, 232, 244, rows, [9, 20, 36, 30, 84], rh=5.6, h=2.4)
    nl = ["1. 端口线束 H（核心板 → A 面口板）：12 V 2×16、地 3×16、5 V 1×20 AWG",
          "   （每线一针，45750 端子）+ USB 双绞 + 信号 7×28 AWG；核心板端 Mini-Fit Jr. 6P",
          "   + GH1.25-10P；口板端电源焊在背面 Φ14 出线孔范围内（位置待布线定），直下穿后盖。",
          "2. 模块线束 M（B 面两块板 → 模块板）：电源 6 根同上，焊在电源焊盘板背面，",
          "   经插头背撑 Φ4 窗出线；信号 28 AWG 经 18×3 窗出线；Φ6 编织网；",
          "   模块板端 Mini-Fit Jr. 6P + GH1.25-8P。",
          "3. 腕口线束（臂板 → 腕口 A 面口板）与 W37、W38 并走，过 5 个关节，用高柔线（≥ 0.08 绞）。",
          "4. 每根舵机线为 ST3215 同规格 PH2.0-3P，每个模块内菊链；舵机 ID 见设计说明。",
          "5. 过关节的线束在两侧各用扎线座固定，固定点到关节轴心距离 ≥ 15 mm，余量段不扎。",
          "6. 拔出模块时线束随模块走，躯干侧只留插座；所有线不跨接口，接口两侧各自独立。",
          "7. 线长为估计值，试制时按实物截取。设计稿，未试制、未实测。"]
    notes(ax, 232, yb - 7, "说明", nl, h=2.3, dy=4.1)
    D.title_block(ax, "RWC-H1 走线图", "RWC-H1-00-007", "1:3", 1, 2)
    return fig

VIA = {"W20": "偏航 ±90°：颈座内 U 形余量 60；俯仰 ±30°：S 弯余量 30",
       "W36": "同 W32–W35 过肩、肘、腕俯仰；腕转 ±170°：法兰内螺旋 1 圈余量 90",
       "W32": "肩俯仰：沿 S1 轴心穿 Φ21 孔，绕轴 1 圈余量 80", "W52": "后摆桥 ±10°：摆桥轴旁 Φ12 孔进桥，U 弯余量 30"}
def sheet2():
    fig, ax = D.sheet()
    D.text(ax, 220, 286, "线束表（每根线：从哪里到哪里、经过哪个接口和关节、余量怎么留）", 3.6, ha="center")
    rows = [("编号", "起点", "终点", "接口", "经过关节与余量", "线材", "长 mm", "接插件", "数")]
    for c in FH.CABLES:
        if c[8] == 0 and c[6] == 0: continue
        rows.append((c[0], c[1], c[2], c[3], VIA.get(c[0], c[4]), SHORT.get(c[0], c[5]), c[6], c[7], c[8]))
    table(ax, 30, 280, rows, [10, 46, 50, 10, 116, 56, 11, 70, 6], rh=5.8, h=2.3)
    D.text(ax, 30, 62, "注：线束 H / M 与腕口线束的芯线组成见第 1 张说明。W53（轮舵机供电）随舵机线并走；W54 为激光雷达预留，未装。", 2.4)
    D.title_block(ax, "RWC-H1 走线图", "RWC-H1-00-007", "—", 2, 2)
    return fig

if __name__ == "__main__":
    f1 = sheet1(); f2 = sheet2()
    finish(None, "RWC-H1-00-007_走线图", pages=[f1, f2])
