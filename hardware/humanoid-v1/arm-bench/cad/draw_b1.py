"""RWC-B1 单臂台架第一台 工程图（A3 横向，第一角投影，GB 风格）。视图由三维模型消隐投影生成，不是手画。
    python draw_b1.py [asm arm parts]  -> ../drawings/*.pdf / *.svg，自查图 build/check/*.png
设计稿，未试制、未实测。
"""
import json, math, os, sys
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from build123d import *
HERE = os.path.dirname(os.path.abspath(__file__))
H1 = os.path.normpath(os.path.join(HERE, "..", "..", "cad")); sys.path.insert(0, H1)
import drawlib as D
D.BREP = os.path.join(HERE, "build", "brep"); D.CACHE = os.path.join(HERE, "build", "proj"); os.makedirs(D.CACHE, exist_ok=True)
import draw_h1 as DH                                   # 复用 cam、notes、table、section、draw_sec（只读）
import b1, b1_parts as B

OUT = os.path.join(HERE, "..", "drawings"); os.makedirs(OUT, exist_ok=True)
CHK = os.path.join(HERE, "build", "check"); os.makedirs(CHK, exist_ok=True)
META = json.load(open(os.path.join(HERE, "build", "parts.json")))
cam, notes, table, section, draw_sec = DH.cam, DH.notes, DH.table, DH.section, DH.draw_sec
PETG = 1.27; FILL = 0.62                                # 估算净重：PETG 密度 × 打印实体率（4 圈壁、25% 填充，估）

def finish(fig, name):
    base = os.path.join(OUT, name)
    with PdfPages(base + ".pdf") as pdf: pdf.savefig(fig)
    fig.savefig(base + ".svg"); fig.savefig(os.path.join(CHK, name + ".png"), dpi=110)
    D.layout_check(fig, name, os.path.join(CHK, "_layout_check.tsv"))
    import matplotlib.pyplot as plt; plt.close(fig)
    print("WROTE", name, flush=True)

INTERNAL = {"pcb_a", "pogo", "stops", "dowels", "mags_a", "pcb_b", "pads_b", "mags_b", "latch_springs", "predet_switch", "mag_posts", "socket_cap",
            "latch_plate", "load_cell", "rods", "pinion_g", "carriage_a", "carriage_b", "gripper_pcb", "arm_board", "ptfe_s1", "ptfe_s5", "pi5"}
def shapes(pose="ready", tool=None, mods=None, skip=INTERNAL, ref=False):
    out = []
    for i, p, M, mod, k in b1.instances(pose, tool=tool):
        if p in skip: continue
        if mods and mod not in mods: continue
        if mod == "ref" and not ref: continue
        out.append((i, p, mod, b1.apply(b1.solid(p), M)))
    return out

# ============================================================ 00-000 台架总装图
def callouts(ax, items, h=3.5):
    """序号指引：每个序号放在指引点附近的空位上（不压视图线、尺寸线和已有文字），指引线末端是圆点。
    items: [(序号, (x, y), 优先方向列表)]。找不到空位就打印 LAYOUT 行，并按第一个方向硬放。"""
    S = np.vstack([D.view_segments(ax), D.plot_segments(ax)]); used = []
    for n, (x, y), prefer in items:
        spot = D.free_spot(ax, x, y, 9.0, 6.5, used=used, prefer=prefer, S=S)
        if spot is None:
            print("LAYOUT 序号找不到空位", n, flush=True); a = math.radians(prefer[0]); spot = (x + 16 * math.cos(a), y + 16 * math.sin(a))
        cx, cy = spot; ys = cy - 2.2; xe = cx - 3.5 if x < cx else cx + 3.5          # 指引线接到横线靠近指引点的一端
        D.line(ax, [(x, y), (xe, ys), (2 * cx - xe, ys)]); ax.add_patch(D.MCircle((x, y), 0.55, fc="k", ec="k", lw=0.1))
        D.text(ax, cx, ys + 0.9, str(n), h, ha="center"); used.append((cx - 5.0, cy - 3.6, cx + 5.0, cy + 3.6))

def sheet_asm():
    sh = shapes("ready"); shp = [s for *_, s in sh]
    LOOK = (40.0, 0.0, 280.0); lx, ly, lz = LOOK
    # 三个视图都是正投影：视线分别沿 Y、X、Z，俯视图在主视图正下方并与它左右对齐（第一角画法）。
    # 前相机从 (0,1000,0) 等位置对着 LOOK 斜着看，竖向尺寸在图上被压短约 4%，俯视图左右也是反的；已改正。
    VF, VL, VT = ((lx, ly + 1000, lz), (0, 0, 1)), ((lx + 1000, ly, lz), (0, 0, 1)), ((lx, ly, lz + 1000), (0, -1, 0))
    VI = ((900, 1000, 700), (0, 0, 1))
    pf = D.project_fast(shp, *VF, "b1_asm_f_v2", look_at=LOOK); pl = D.project_fast(shp, *VL, "b1_asm_l_v2", look_at=LOOK)
    pt = D.project_fast(shp, *VT, "b1_asm_t_v2", look_at=LOOK); pi = D.project_fast(shp, *VI, "b1_asm_i_v1", look_at=LOOK)
    ff, fl, ft = cam(*VF, look=LOOK), cam(*VL, look=LOOK), cam(*VT, look=LOOK)
    fig, ax = D.sheet(); s = 1 / 5
    u0, u1, v0, v1 = D.extents(pf); lu0, lu1, lv0, lv1 = D.extents(pl); tu0, tu1, tv0, tv1 = D.extents(pt)
    xF0 = 44.0; cxF = xF0 - u0 * s; cyF = 277 - v1 * s; xF1 = cxF + u1 * s; yF0 = cyF + v0 * s
    mv = D.View(ax, pf, s, cxF, cyF)
    xL0 = xF1 + 24; cxL = xL0 - lu0 * s; lv = D.View(ax, pl, s, cxL, cyF)
    yT1 = yF0 - 16; cyT = yT1 - tv1 * s; tv = D.View(ax, pt, s, cxF, cyT)
    F = lambda p: mv(*ff(p)); Lp = lambda p: lv(*fl(p)); T = lambda p: tv(*ft(p))
    D.text(ax, (xF0 + xF1) / 2, 281.5, "主视图（从工作台一侧看）", 3.2, ha="center")
    D.text(ax, cxL + (lu0 + lu1) / 2 * s, 281.5, "左视图", 3.2, ha="center")
    D.text(ax, xF0, yT1 + 2.0, "俯视图", 3.2)
    ZT, ZW, ZS = B.ZT, B.ZW, b1.ZS; yT, yW, yS = F((0, 0, ZT))[1], F((0, 0, ZW))[1], F((0, 0, ZS))[1]
    # 桌面、工作台面（双点画线，参考）
    D.line(ax, [(xF0 - 4, yT), (xF1 + 6, yT)], ls=D.PHANTOM)
    D.line(ax, [F((B.WORK["x0"], 0, ZW)), (xF0 - 11, yW)], ls=D.PHANTOM)        # 工作台面在主视图里向左伸出图外，截断
    xa, xb = Lp((0, -200, ZT))[0], Lp((0, 430, ZT))[0]
    D.line(ax, [(xa, yT), (xb, yT)], ls=D.PHANTOM); D.text(ax, xb, yT + 1.0, "桌面（参考）", 2.4, ha="right")
    xa, xb = Lp((0, B.WORK["y0"], ZW))[0], Lp((0, B.WORK["y1"], ZW))[0]
    D.line(ax, [(xa, yW), (xb, yW)], ls=D.PHANTOM); D.text(ax, xb, yW + 1.0, "工作台面（参考）", 2.4, ha="right")
    # 轴线
    D.line(ax, [(xF0 - 3, yS), (xF1 + 2, yS)], ls=D.CENTER)                       # 肩轴高度线
    D.line(ax, [F((b1.L.XA, 0, ZS + 80)), F((b1.L.XA, 0, ZT - 20))], ls=D.CENTER)
    # 尺寸：竖向的放主视图两侧，底梁长度放视图下方
    D.dim_v(ax, yT, yS, xF1 + 6, xF1 + 2, xF1 + 9, f"{ZS - ZT:.0f}（肩轴高于桌面）", h=2.6)
    D.dim_v(ax, yT, F((0, 0, ZT + 690))[1], xF1 + 6, F((-106, 0, 0))[0], xF1 + 17, "690（横梁顶面高于桌面）", h=2.6)
    D.dim_v(ax, yW, yS, xF0 - 2, xF0 - 2, xF0 - 8, f"{ZS - ZW:.0f}", h=2.6)
    D.dim_h(ax, F((200, 0, 0))[0], F((-100, 0, 0))[0], yT, yT, yF0 - 6, "300（2040 底梁 A）", h=2.6)
    D.dim_h(ax, Lp((0, -130, 0))[0], Lp((0, 130, 0))[0], yT, yT, yF0 - 6, "260（2040 底梁 B）", h=2.6)
    iu0, iu1, iv0, iv1 = D.extents(pi); si = min(92 / (iu1 - iu0), 70 / (iv1 - iv0))
    D.View(ax, pi, si, 360 - (iu0 + iu1) / 2 * si, 246 - (iv0 + iv1) / 2 * si); D.text(ax, 360, 206, "轴测图（不按比例）", 2.8, ha="center")
    tl = ["1. 姿态为待机姿态：S1 35°、S3 85°、S4 40°（软件限位见设计说明）。",
          "2. 台架用两只 G 字夹夹在桌子后沿；工作台面自备，面 300×300、高 155。",
          "3. 肩口一侧为台架（核心一侧），手臂可整体拔下；腕口可换夹爪或擦拭模块。",
          "4. 舵机 12 V 由封闭式桌面电源适配器供电，主保险 15 A、臂路 7.5 A；",
          "   急停切断舵机 12 V 并锁存，按复位键才恢复。树莓派单独供电。",
          "5. 型材槽、T 型螺母、线缆未全部画出；桌面与工作台面为参考件。",
          "6. 坐标：X 向右，Y 向工作台面，Z 向上；原点在肩轴线上。单位 mm。",
          "   主视图从 +Y 一侧看，所以图上 X 向左。",
          "7. 本图为设计稿，尺寸以三维模型为准，未试制、未实测。"]
    notes(ax, 288, 196, "技术要求", [t for t0 in tl for t in wrap_cn(t0, 50)], h=2.3, dy=3.9)
    CALL = [(1, "肩口", "台架一侧为插座，手臂可整体拔下", F((B.PX, 0, ZS + 30)), (0, 45, 315)),
            (2, "腕口、夹爪模块", "腕口可换夹爪或擦拭模块", Lp((b1.L.XA, 165.8, 440.0)), (0, 45, 315, 90, 270, 180)),
            (3, "急停与复位", "急停锁存，切断舵机 12 V；按复位键恢复", F((-162, 110, 14.5)), (90, 45, 135, 0, 180)),
            (4, "电控盒", "树莓派 5、舵机转接板", F((160, -125, 8)), (90, 135, 45, 180, 0)),
            (5, "场景摄像头", "装在横梁靠工作台面的一端", Lp((-79, 190, 603)), (0, 45, 315, 90, 270)),
            (6, "12 V 电源适配器", "封闭式，给舵机供电", T((-150, -67.5, -20)), (0, 315, 45, 270, 90)),
            (7, "G 字夹", "2 只，把底梁夹在桌子后沿", Lp((-60, -190, -70)), (180, 225, 135, 270))]
    callouts(ax, [(n, xy, pr) for n, _, _, xy, pr in CALL])
    table(ax, 288, 150, [("序号", "名称", "说明")] + [(n, nm, d) for n, nm, d, *_ in CALL], [12, 38, 74], rh=4.6, h=2.3)
    r5 = lambda v: 5 * round(v / 5)
    rows = [("项目", "数值"), ("肩轴高于桌面 / 工作台面", f"{ZS - ZT:.0f} / {ZS - ZW:.0f} mm"), ("手臂自由度", "5 + 夹爪 1（ID 1–6）"),
            ("台架外形（不含桌面，高度从桌面算）", f"约 {r5(u1 - u0):.0f} × {r5(lu1 - lu0):.0f} × {r5(v1 + lz - ZT):.0f} mm"), ("持物限值（第一台）", "150 g，保持动作限时")]
    table(ax, 288, 107, rows, [58, 66], rh=5.4, h=2.3)
    D.title_block(ax, "RWC-B1 台架总装图", "RWC-B1-00-000", "1:5", 1, 1)
    finish(fig, "RWC-B1-00-000_台架总装图")

# ============================================================ 00-001 手臂装配图（含 A—A 剖视、明细栏）
ARM_ITEMS = [  # 序号, 零件, 代号, 名称, 数量, 材料, 备注
    (1, "shoulder_body", "RWC-B1-01-001", "肩座本体", 1, "PETG", ""), (2, "shoulder_cap", "RWC-B1-01-002", "肩座前盖", 1, "PETG", ""),
    (3, "shoulder_yoke", "RWC-B1-01-003", "肩关节轭架", 1, "PETG", ""), (4, "s2_keeper", "RWC-B1-01-004", "S2 挡板", 1, "PETG", ""),
    (5, "upper_arm", "RWC-B1-01-005", "上臂", 1, "PETG", ""), (6, "ua_horn_plate", "RWC-B1-01-006", "上臂舵盘夹板", 1, "PETG", ""),
    (7, "upper_lid", "RWC-B1-01-007", "上臂内侧盖", 1, "PETG", "带肘被动轴"), (8, "forearm", "RWC-B1-01-008", "前臂", 1, "PETG", ""),
    (9, "fa_horn_plate", "RWC-B1-01-009", "肘舵盘夹板", 1, "PETG", ""), (10, "fore_lid", "RWC-B1-01-010", "前臂内侧盖", 1, "PETG", "带腕被动轴"),
    (11, "grip_sleeve", "RWC-B1-01-011", "握持套", 1, "TPU 95A", "背面开口"), (12, "wrist", "RWC-B1-01-012", "腕部", 1, "PETG", ""),
    (13, "wr_bearing_plate", "RWC-B1-01-013", "腕轴承夹板", 1, "PETG", ""), (14, "wrist_floor", "RWC-B1-01-014", "腕底板", 1, "PETG", ""),
    (15, "wrist_flange", "RWC-B1-01-015", "腕法兰", 1, "PETG", "带摄像头支架"), (16, "socket_wrist", "RWC-B1-02-002", "腕口插座", 1, "PETG", "径向固定"),
    (17, "plug_shoulder", "RWC-B1-02-003", "肩口插头", 1, "PETG", ""), (18, "S1", "外购", "舵机 STS3250 12 V", 2, "", "S1、S3"),
    (19, "S2", "外购", "舵机 ST3215 12 V", 3, "", "S2、S4、S5"), (20, "brg_elbow", "GB/T 276", "深沟球轴承 6800ZZ", 3, "", "肩、肘、腕"),
    (21, "ptfe_s1", "外购", "聚四氟乙烯推力垫 0.5", 2, "PTFE", "S1、S5"), (22, "wrist_camera", "外购", "USB 摄像头 OV2735", 1, "", "腕部"),
    (23, "teach_button", "RWC-B1-01-016", "示教键帽", 1, "PETG", ""),
]
def sheet_arm():
    sh = shapes("zero", mods={"arm"}, skip={"pcb_a", "pogo", "stops", "dowels", "mags_a", "pads_b", "mags_b", "latch_springs", "mag_posts"})
    shp = [s for *_, s in sh]
    LOOK = (165.0, 0.0, 210.0)
    VF, VL = ((165, 1000, 210), (0, 0, 1)), ((1165, 0, 210), (0, 0, 1))
    VI = ((165 + 800, 900, 210 + 500), (0, 0, 1))
    pf = D.project_fast(shp, *VF, "b1_arm_f_v1", look_at=LOOK); pl = D.project_fast(shp, *VL, "b1_arm_l_v1", look_at=LOOK)
    pi = D.project_fast(shp, *VI, "b1_arm_i_v1", look_at=LOOK)
    ff = cam(*VF, look=LOOK); fl = cam(*VL, look=LOOK)
    fig, ax = D.sheet(); s = 0.4                                          # 1:2.5
    u0, u1, v0, v1 = D.extents(pf); lu0, lu1, lv0, lv1 = D.extents(pl)
    cyF = 270 - v1 * s; yTop = cyF + v1 * s
    cxF = 38 - u0 * s; mv = D.View(ax, pf, s, cxF, cyF)
    # A—A：过 y = 0 的剖面，从 +Y 看
    pln = Plane(origin=(0, 0, 0), x_dir=(1, 0, 0), z_dir=(0, 1, 0))
    secs = section([(p, s_) for i, p, m, s_ in sh], pln, ff)
    su0 = min(pg.bounds[0] for _, pg in secs if not pg.is_empty); su1 = max(pg.bounds[2] for _, pg in secs if not pg.is_empty)
    cxS = cxF + u1 * s + 17 - su0 * s; sv = D.View(ax, None, s, cxS, cyF)      # 剖视左缘离主视图右缘 17，中间放关节间距尺寸
    draw_sec(ax, sv, secs, metal=("S1", "S2", "S3", "S4", "S5", "S1_horn", "S2_horn", "S3_horn", "S4_horn", "S5_horn", "brg_shoulder", "brg_elbow", "brg_wrist"), dens=0.8)
    cxL = cxS + su1 * s + 10 - lu0 * s; lv = D.View(ax, pl, s, cxL, cyF)        # 左视图左缘离剖视右缘 10，不再嵌进剖视里
    if cxL + lu1 * s > 232: print(f"LAYOUT RWC-B1-00-001 左视图右缘 {cxL + lu1 * s:.0f} 超过 232，压明细栏", flush=True)
    D.text(ax, cxF + (u0 + u1) / 2 * s, yTop + 11, "主视图", 3.2, ha="center")
    D.text(ax, cxS + (su0 + su1) / 2 * s, yTop + 11, "A—A", 3.2, ha="center")
    D.text(ax, cxL + (lu0 + lu1) / 2 * s, yTop + 11, "左视图", 3.2, ha="center")
    for yy in (lv(0, lv1)[1] + 2, lv(0, lv0)[1] - 2):
        D.line(ax, [(lv(0, 0)[0], yy - 2.5), (lv(0, 0)[0], yy + 2.5)], lw=D.THICK * 1.4); D.text(ax, lv(0, 0)[0] + 1.5, yy - 1, "A", 3.0)
    F = lambda p: mv(*ff(p)); S_ = lambda p: sv(*ff(p))
    for z, lab in ((b1.ZS, "肩"), (b1.ZE, "肘"), (b1.ZWP, "腕俯仰")):
        D.line(ax, [S_((140, 0, z)), S_((220, 0, z))], ls=D.CENTER)
    D.line(ax, [S_((b1.L.XA, 0, b1.ZS + 40)), S_((b1.L.XA, 0, b1.ZSP - 10))], ls=D.CENTER)
    xJ = cxS + su0 * s - 5                                              # 关节间距尺寸线：放在剖视外框左边
    D.dim_v(ax, S_((0, 0, b1.ZE))[1], S_((0, 0, b1.ZS))[1], S_((220, 0, 0))[0], S_((220, 0, 0))[0], xJ, f"{b1.ZS - b1.ZE:.0f}", h=2.6)
    D.dim_v(ax, S_((0, 0, b1.ZWP))[1], S_((0, 0, b1.ZE))[1], S_((220, 0, 0))[0], S_((220, 0, 0))[0], xJ, f"{b1.ZE - b1.ZWP:.0f}", h=2.6)
    D.dim_v(ax, S_((0, 0, b1.ZSP))[1], S_((0, 0, b1.ZWP))[1], S_((220, 0, 0))[0], S_((220, 0, 0))[0], xJ, f"{b1.ZWP - b1.ZSP:.0f}", h=2.6)
    D.dim_h(ax, F((B.PX, 0, 0))[0], F((b1.L.XA, 0, 0))[0], F((0, 0, b1.ZS + 32))[1], F((0, 0, b1.ZS + 32))[1], yTop + 3.5, f"{b1.L.XA - B.PX:.0f}", h=2.6)
    # 序号：按零件在主视图中的中心，引到左侧两列
    pts = []
    for n, part, *_ in ARM_ITEMS:
        hit = [s_ for i, p, m, s_ in sh if p == part]
        if not hit: continue
        c = hit[0].bounding_box().center(); pts.append((n, F((c.X, c.Y, c.Z))))
    pts.sort(key=lambda t: -t[1][1])
    ys = np.linspace(cyF + v1 * s - 4, cyF + v0 * s + 4, len(pts))
    for (n, (x, y)), ty in zip(pts, ys):
        D.balloon(ax, x, y, cxF + u0 * s - 4, ty, n, h=3.2)
    iu0, iu1, iv0, iv1 = D.extents(pi); si = min(60 / (iu1 - iu0), 70 / (iv1 - iv0))
    D.View(ax, pi, si, 75 - (iu0 + iu1) / 2 * si, 52 - (iv0 + iv1) / 2 * si); D.text(ax, 75, 12, "轴测图（不按比例）", 2.6, ha="center")
    tl = ["1. 零位：手臂自然下垂（S1–S5 均 0°）。剖面 A—A 过 y = 0。",
          "2. 每个舵机由一面开口的腔体卡住，盖板隔 0.5 mm 硅胶垫压紧。",
          "3. 被动侧为 6800ZZ 轴承 + 打印轴（与盖板或轭架一体）。",
          "4. 线缆外走（背面走线槽 + 关节余量），软件限位：S1 −30～120，",
          "   S2 −20～10，S3 0～105，S4 ±70，S5 ±90（度，设计值）。",
          "5. 装配顺序与每颗螺钉的工具通道见设计说明（装配检查）。",
          "6. 本图为设计稿，未试制、未实测。"]
    notes(ax, 128, 70, "技术要求", tl, h=2.3, dy=4.0)
    def _g(part, q):
        d = META["parts"].get(part)
        if not d or d.get("kind") != "print": return "", ""
        g = d["volume_cm3"] * (1.27 if "TPU" not in d.get("desc", "") else 1.21) * 0.62
        return (f"{g:.0f}", f"{g * q:.0f}") if g >= 1 else (f"{g:.1f}", f"{g * q:.1f}")
    rows = [(n, code, name, q, mat, *_g(part, q), note) for n, part, code, name, q, mat, note in ARM_ITEMS]
    D.parts_list(ax, rows[::-1] if False else rows, x0=235.0, y0=61.0, max_rows=24)
    D.title_block(ax, "RWC-B1 手臂装配图", "RWC-B1-00-001", "1:2.5", 1, 1)
    finish(fig, "RWC-B1-00-001_手臂装配图")

# ============================================================ 零件图
PART_DWG = [  # 零件, 代号, 名称, 比例, 剖切方向
    ("shoulder_body", "RWC-B1-01-001", "肩座本体", 1.0, "z"), ("shoulder_cap", "RWC-B1-01-002", "肩座前盖", 1.0, "z"),
    ("shoulder_yoke", "RWC-B1-01-003", "肩关节轭架", 1.0, "z"), ("s2_keeper", "RWC-B1-01-004", "S2 挡板", 2.0, None),
    ("upper_arm", "RWC-B1-01-005", "上臂", 1.0, "y"), ("ua_horn_plate", "RWC-B1-01-006", "上臂舵盘夹板", 1.0, None),
    ("upper_lid", "RWC-B1-01-007", "上臂内侧盖", 1.0, "y"), ("forearm", "RWC-B1-01-008", "前臂", 1.0, "y"),
    ("fa_horn_plate", "RWC-B1-01-009", "肘舵盘夹板", 1.0, None), ("fore_lid", "RWC-B1-01-010", "前臂内侧盖", 1.0, "y"),
    ("grip_sleeve", "RWC-B1-01-011", "握持套", 1.0, None), ("wrist", "RWC-B1-01-012", "腕部", 1.0, "y"),
    ("wr_bearing_plate", "RWC-B1-01-013", "腕轴承夹板", 1.0, None), ("wrist_floor", "RWC-B1-01-014", "腕底板", 1.0, None),
    ("wrist_flange", "RWC-B1-01-015", "腕法兰", 1.0, "y"), ("teach_button", "RWC-B1-01-016", "示教键帽", 4.0, None),
    ("socket_shoulder", "RWC-B1-02-001", "肩口插座", 1.0, "y"), ("socket_wrist", "RWC-B1-02-002", "腕口插座", 1.0, "y"),
    ("plug_shoulder", "RWC-B1-02-003", "肩口插头", 1.0, "y"), ("plug_wrist", "RWC-B1-02-004", "腕口插头", 1.0, "y"),
    ("gripper_body", "RWC-B1-03-001", "夹爪壳体", 1.0, "y"), ("gripper_cover", "RWC-B1-03-002", "夹爪侧盖", 1.0, None),
    ("wipe_body", "RWC-B1-03-011", "擦拭模块壳体", 1.0, "y"),
    ("bench_block", "RWC-B1-04-001", "肩口座", 1.0, "z"), ("scene_cam_housing", "RWC-B1-04-002", "场景摄像头壳", 1.0, None),
    ("ctrl_box", "RWC-B1-04-003", "电控盒", 0.5, None), ("estop_box", "RWC-B1-04-004", "急停盒", 1.0, None),
    ("psu_bracket", "RWC-B1-04-005", "电源压板", 2.0, None),
    ("led_box", "RWC-B1-04-007", "LED 同步板盒", 0.5, "x"),
    ("so_cam_clamp", "RWC-B1-05-001", "转接件：腕部相机座", 1.0, "x"), ("so_clamp_strap", "RWC-B1-05-002", "转接件：夹箍压条", 2.0, None),
    ("so_force_clamp", "RWC-B1-05-003", "转接件：力觉指座", 1.0, "x"), ("so_force_pad", "RWC-B1-05-004", "转接件：指垫", 2.0, None),
    ("so_scene_cam", "RWC-B1-05-005", "场景相机座", 1.0, "y"),
]
INSERT_NOTE = {   # 每件的热熔螺母（个数 x 规格），按模型登记
    "led_box": "M2 x 8（洞洞板 4、盒盖 4）",
    "so_scene_cam": "M3 x 1（顶丝锁横杆）",
    "so_cam_clamp": "M3 x 2（压条），M2 x 4（相机板，孔距 28 待核实）", "so_force_clamp": "M3 x 2（压条），M3 x 2（称重梁，孔距 10 待核实）",
    "shoulder_body": "M3 x 8（插头 4、前盖 4），M2 x 2（臂板）", "shoulder_yoke": "M2 x 2（S2 挡板）", "upper_arm": "M2 x 3（内侧盖），M3 x 2（舵盘夹板）",
    "forearm": "M2 x 3（内侧盖），M3 x 2（舵盘夹板）", "wrist": "M2 x 4（底板），M3 x 2（轴承夹板）", "socket_shoulder": "M3 x 4（背面）",
    "socket_wrist": "M3 x 3（径向）", "gripper_body": "M3 x 4（插头），M2 x 4（侧盖）", "wipe_body": "M3 x 4（插头）",
}
NO_SERVO_BRG = {"socket_shoulder", "socket_wrist", "plug_shoulder", "plug_wrist", "teach_button", "grip_sleeve", "bench_block", "scene_cam_housing",      # 没有舵机腔、也没有轴承座的件：
                "ctrl_box", "estop_box", "psu_bracket", "led_box", "so_cam_clamp", "so_clamp_strap", "so_force_clamp", "so_force_pad", "so_scene_cam"}   # 技术要求里不写这两句
HOLE_KIND = [(1.2, "M2 过孔 Φ2.4"), (1.6, "M2 热熔螺母孔 Φ3.2"), (1.7, "M3 过孔 Φ3.4"), (2.0, "M3 热熔螺母孔 Φ4.0"), (2.1, "M2 沉孔 Φ4.2"),
             (2.75, "M5 过孔 Φ5.5"), (3.1, "M3 沉孔 Φ6.2"), (3.15, "磁铁孔 Φ6.3"), (3.8, "舵盘中心螺钉让位 Φ7.6"), (4.75, "M5 沉孔 Φ9.5"),
             (4.95, "被动轴 Φ9.9"), (5.05, "轴定位孔 Φ10.1"), (9.0, "工具孔 Φ18"), (9.52, "6800 轴承座 Φ19.04"), (10.8, "舵盘孔 Φ21.6")]
PLUG_HOLE_NAME = {"M3 热熔螺母孔 Φ4.0": "电源出线窗 Φ4.0（穿 16 AWG 线）", "M2 热熔螺母孔 Φ3.2": "定位销让位孔 Φ3.2", "M2 沉孔 Φ4.2": "定位销让位孔 Φ4.2"}
def wrap_cn(t, n=50):
    """按字数折行；不在英文单词、文件名、数字、× Φ ± 之间断开，标点不落在行首。续行缩进 3 格。"""
    out = []
    stick_prev = "×Φ±（“/_.-"; stick_next = "×"; no_head = "，。；、）)：”"
    while len(t) > n + 3:                                              # 只多出两三个字时不另起一行
        k = n
        while k > n - 16:
            p, q = t[k - 1], t[k]
            glued = ((p.isascii() and p != " ") or p in stick_prev) and ((q.isascii() and q != " ") or q in stick_next)
            if glued or q in no_head: k -= 1
            else: break
        out.append(t[:k].rstrip()); t = "   " + t[k:].lstrip()
    out.append(t); return out
def hole_table(sh, origin):
    """从模型的内凹圆柱面提取孔：(说明, 直径, 方向, 中心坐标相对 origin, 深度)。"""
    out = {}
    for f in sh.faces():
        if f.geom_type != GeomType.CYLINDER: continue
        try:
            r = f.radius; ax = f.axis_of_rotation
        except Exception: continue
        kind = next((k for rr_, k in HOLE_KIND if abs(rr_ - r) < 0.03), None)
        if not kind: continue
        c = f.center(); d = np.array([ax.direction.X, ax.direction.Y, ax.direction.Z]); o = np.array([ax.position.X, ax.position.Y, ax.position.Z])
        pc = np.array([c.X, c.Y, c.Z]); foot = o + d * np.dot(pc - o, d); n = f.normal_at(c); nv = np.array([n.X, n.Y, n.Z])
        if np.dot(nv, pc - foot) > 0: continue                 # 外凸面（圆角、轴）不算孔
        bb = f.bounding_box(); ext = np.array([bb.size.X, bb.size.Y, bb.size.Z]); depth = float(abs(ext @ np.abs(d)))
        dk = "XYZ"[int(np.argmax(np.abs(d)))]
        if np.max(np.abs(d)) < 0.985:                           # 斜孔（如腕口插座的径向固定孔）：写所在平面和与第一根轴的夹角
            i2, j2 = sorted(np.argsort(-np.abs(d))[:2]); ang = math.degrees(math.atan2(d[j2], d[i2])) % 180
            dk = f"{'XYZ'[i2]}{'XYZ'[j2]} {ang:.0f}°"
        centre = foot - np.array(origin)
        key = (kind, dk, tuple(np.round(np.delete(centre, int(np.argmax(np.abs(d)))), 1)))
        if key in out: out[key][4] = max(out[key][4], depth)
        else: out[key] = [kind, 2 * r, dk, centre, depth]
    rows = sorted(out.values(), key=lambda v: (v[0], v[2], round(v[3][0], 1), round(v[3][1], 1), round(v[3][2], 1)))
    return rows

def sheet_part(part, code, name, s, cut):
    sh = b1.solid(part); bb = sh.bounding_box(); c = bb.center(); look = (c.X, c.Y, c.Z)
    VF = ((c.X, c.Y + 1000, c.Z), (0, 0, 1)); VT = ((c.X, c.Y, c.Z + 1000), (0, -1, 0)); VL = ((c.X + 1000, c.Y, c.Z), (0, 0, 1))
    VI = ((c.X + 800, c.Y + 1000, c.Z + 650), (0, 0, 1))
    PJ = lambda *a, **k: D.project_fast(*a, defl=0.04, **k)
    pf = PJ([sh], *VF, f"b1p_{part}_f", look_at=look); pt = PJ([sh], *VT, f"b1p_{part}_t", look_at=look)
    pl = PJ([sh], *VL, f"b1p_{part}_l", look_at=look); pi = PJ([sh], *VI, f"b1p_{part}_i", look_at=look)
    fig, ax = D.sheet()
    sx, sy, sz = bb.size.X, bb.size.Y, bb.size.Z
    # 视图过大时自动缩小比例（标准比例系列）
    for s_try in (s, 1.0, 0.5, 1 / 3, 0.25, 0.2):
        if s_try > s: continue
        if 30 + 12 + sx * s_try + 26 + sy * s_try + 30 < 400 and 18 + sz * s_try + 22 + sy * s_try + 16 < 205: s = s_try; break
    cxF, cyF = 30 + 14 + sx * s / 2 + 8, 292 - 18 - sz * s / 2
    cxL = cxF + sx * s / 2 + 26 + sy * s / 2
    cyT = cyF - sz * s / 2 - 22 - sy * s / 2
    hidden = part.startswith(("socket", "plug"))
    D.View(ax, pf, s, cxF, cyF, hidden=hidden); D.View(ax, pt, s, cxF, cyT, hidden=hidden); D.View(ax, pl, s, cxL, cyF, hidden=hidden)
    D.text(ax, cxF, cyF + sz * s / 2 + 12.5, "主视图", 3.2, ha="center"); D.text(ax, cxL, cyF + sz * s / 2 + 12.5, "左视图", 3.2, ha="center")
    if cut == "x": D.text(ax, cxF - sx * s / 2 - 4, cyT - 1.2, "俯视图", 3.2, ha="right")   # 剖切符号标在俯视图上下两头时，图名写在左侧
    else: D.text(ax, cxF - sx * s / 2, cyT + sy * s / 2 + 3, "俯视图", 3.2)               # 写在俯视图左上角上方
    sec_box = None
    D.dim_h(ax, cxF - sx * s / 2, cxF + sx * s / 2, cyT - sy * s / 2, cyT - sy * s / 2, cyT - sy * s / 2 - 6, f"{sx:.1f}")
    D.dim_v(ax, cyF - sz * s / 2, cyF + sz * s / 2, cxF - sx * s / 2, cxF - sx * s / 2, cxF - sx * s / 2 - 7, f"{sz:.1f}")
    D.dim_h(ax, cxL - sy * s / 2, cxL + sy * s / 2, cyF + sz * s / 2, cyF + sz * s / 2, cyF + sz * s / 2 + 4.5, f"{sy:.1f}")
    if cut:
        if cut == "x": pln = Plane(origin=look, x_dir=(0, 1, 0), z_dir=(1, 0, 0)); Vs = VL; w_ = sy
        elif cut == "y": pln = Plane(origin=look, x_dir=(1, 0, 0), z_dir=(0, 1, 0)); Vs = VF; w_ = sx
        else: pln = Plane(origin=look, x_dir=(1, 0, 0), z_dir=(0, 1, 0)); Vs = VF; w_ = sx
        if cut == "z":                                    # 过中心的 x–z 剖面（与主视图同向）
            pass
        secs = section([(part, sh)], pln, cam(*Vs, look=look))
        cxS = cxL + sy * s / 2 + 22 + w_ * s / 2; cyS = cyF; dyl = 12.5
        if cxS + w_ * s / 2 > 233:                                       # 右上留给孔表：剖视改放到左视图正下方，顶边离左视图底边 18
            cxS = max(cxL, cxF + sx * s / 2 + 12 + w_ * s / 2); cyS = cyF - sz * s - 18; dyl = 5.0
            if cyS - sz * s / 2 < 8: print(f"LAYOUT {code}_{name} 剖视放不下：底 {cyS - sz * s / 2:.0f}", flush=True)
        sv = D.View(ax, None, s, cxS, cyS); sec_box = draw_sec(ax, sv, secs)
        D.text(ax, cxS, cyS + sz * s / 2 + dyl, "A—A", 3.2, ha="center")
        if cut == "x":                                                   # 剖切面垂直于 X：在俯视图上是过中心的竖线，标在上下两头
            for yy in (cyT + sy * s / 2 + 3, cyT - sy * s / 2 - 12):
                D.line(ax, [(cxF, yy - 2.5), (cxF, yy + 2.5)], lw=D.THICK * 1.4); D.text(ax, cxF + 1.5, yy - 1, "A", 3.0)
        else:
            for yy in (cxF - sx * s / 2 - 3, cxF + sx * s / 2 + 3):
                D.line(ax, [(yy - 2.5, cyT), (yy + 2.5, cyT)], lw=D.THICK * 1.4); D.text(ax, yy - 1, cyT + 1.5, "A", 3.0)
    iu0, iu1, iv0, iv1 = D.extents(pi); si = min(48 / (iu1 - iu0), 40 / (iv1 - iv0))
    D.View(ax, pi, si, 388 - (iu0 + iu1) / 2 * si, 160 - (iv0 + iv1) / 2 * si)
    # 孔表（坐标孔表，基准 = 零件包围盒最小角，见主视图左下角）
    org = (bb.min.X, bb.min.Y, bb.min.Z)
    holes = hole_table(sh, org)
    if part.startswith("plug"):                                         # 插头没有热熔螺母；Φ4.0 是电源出线窗，Φ3.2/Φ4.2 是定位销让位孔
        holes = sorted(([PLUG_HOLE_NAME.get(h[0], h[0])] + list(h[1:]) for h in holes), key=lambda v: (v[0], v[2], round(v[3][0], 1), round(v[3][1], 1), round(v[3][2], 1)))
    if holes:
        hr = [("孔", "类型", "轴向", "X", "Y", "Z", "深")]
        for k, (kind, dia, dk, cc, dep) in enumerate(holes[:26]):
            hr.append((f"H{k + 1}", kind, dk, f"{cc[0]:.1f}", f"{cc[1]:.1f}", f"{cc[2]:.1f}", f"{dep:.1f}"))
        ytop = 286
        xt = max(238.0, cxL + sy * s / 2 + 6.0)                        # 左视图宽的零件（插座 86）会伸到 238 以右，孔表跟着右移，不压视图
        if xt + 106 > 413: print(f"LAYOUT {code}_{name} 孔表放不下：左视图右缘 {cxL + sy * s / 2:.0f}")
        obl = any("°" in r_[2] for r_ in hr[1:])                       # 有斜孔时在表头说明“轴向”一栏的写法，并加宽这一栏
        D.text(ax, xt, ytop - 1, f"孔表（基准：包围盒最小角；共 {len(holes)} 处{'，只列前 26 处' if len(holes) > 26 else ''}{'；斜孔轴向 = 所在平面 + 与前一轴夹角' if obl else ''}）", 2.6)
        table(ax, xt, ytop - 3, hr, [8, 40, 14, 11, 11, 11, 11] if obl else [8, 44, 8, 12, 12, 12, 10], rh=3.9, h=2.0)
    if sec_box:                                                          # 剖视不能压孔表、技术要求、轴测图
        occ = [("技术要求", (237.0, 61.0, 413.0, 145.0)), ("轴测图", (362.0, 138.0, 413.0, 182.0))]
        if holes: occ.append(("孔表", (xt - 1.0, ytop - 3 - 3.9 * len(hr) - 1.0, xt + 107.0, ytop + 3.0)))
        for nm_, (qx0, qy0, qx1, qy1) in occ:
            if sec_box[2] > qx0 and sec_box[0] < qx1 and sec_box[3] > qy0 and sec_box[1] < qy1: print(f"LAYOUT {code}_{name} 剖视压住{nm_}", flush=True)
    d = META["parts"][part]
    tpu = d["color"] == "tpu"
    mass = f"{d['volume_cm3'] * (1.21 if tpu else PETG) * FILL:.0f} g"
    rot = d.get("print_rot"); pb = d.get("print_bbox")
    req = [f"1. FDM 打印，{'TPU 95A' if tpu else 'PETG'}，0.4 喷嘴、0.2 层高，4 圈壁、25% 填充；按 stl/{part}.stl 的朝向摆放（打印包络 {pb[0]:.0f}×{pb[1]:.0f}×{pb[2]:.0f}）。" if pb else "1. FDM 打印。",
           ("2. 未注尺寸公差按 GB/T 1804-c；配合尺寸先打一件量实际尺寸，再按偏差修模型。" if part in NO_SERVO_BRG else
            "2. 未注尺寸公差按 GB/T 1804-c；舵机腔、轴承座（如有）先打一件量实际尺寸，再按偏差修模型。"),
           *(["2a. 黑色哑光 PETG，正面（贴床面）不打磨；格窗 44 个、格距 5.08 与洞洞板孔距一致，格间黑墙 0.8。"] if part == "led_box" else []),
           *(["2b. 转接件：按 STS3215 舵机外壳 45.22×24.72×35 画，夹箍套在舵机中段；SO-101 夹爪外形未公布，到货按实物改。顶内侧贴 0.5 硅胶垫。"] if part.startswith("so_") and part != "so_scene_cam" else []),
           *(["2c. 套在 2020 横杆端头（内腔 20.4 方），M3×8 顶丝锁紧；OV2735 板 2 × M2×8 从正面穿过，背面螺母。镜头轴向下 45°。"] if part == "so_scene_cam" else []),
           (f"3. 热熔螺母：{INSERT_NOTE[part]}；M3 孔 Φ{B.INS['M3'][0]} 深 {B.INS['M3'][1]}（外径 Φ{B.INS['M3'][2]:.0f} 凸台，螺母 M3×5.7），M2 孔 Φ{B.INS['M2'][0]} 深 {B.INS['M2'][1]}（Φ{B.INS['M2'][2]:.0f} 凸台，螺母 M2×4），压入后与表面齐平。"
            if part in INSERT_NOTE else "3. 热熔螺母：无。"),                      # 没有热熔螺母的件不再接着写螺母孔尺寸
           ("4. 外观面不加支撑；螺钉过孔 M2 Φ2.4、M3 Φ3.4、M5 Φ5.5。" if part in NO_SERVO_BRG else
            "4. 外观面不加支撑；螺钉过孔 M2 Φ2.4、M3 Φ3.4、M5 Φ5.5；轴承座（如有）Φ19.04 过盈 0.02（按试件调）。")]
    req.append("5. 本图为设计稿，尺寸以三维模型（step/）为准，未试制。")
    lines = []
    for t in req: lines += wrap_cn(t, 50)
    notes(ax, 238, 132 if len(lines) <= 9 else 140, "技术要求", lines, h=2.3, dy=3.8)
    D.title_block(ax, name, code, f"{s:g}:1" if s >= 1 else f"1:{1 / s:g}", 1, 1, material="TPU 95A" if tpu else "PETG", weight=mass)
    finish(fig, f"{code}_{name}")

if __name__ == "__main__":
    which = sys.argv[1:] or ["asm", "arm", "parts"]
    if "asm" in which: sheet_asm()
    if "arm" in which: sheet_arm()
    if "parts" in which:
        for row in PART_DWG:
            try: sheet_part(*row)
            except Exception as e: print("FAIL", row[0], repr(e)[:200], flush=True)
