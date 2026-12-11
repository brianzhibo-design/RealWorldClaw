"""RWC-H1 工程图（A3 横向，第一角投影，GB 风格）。视图由三维模型消隐投影生成。
    python draw_h1.py [asm explode iface chassis parts]   -> ../drawings/*.pdf / *.svg，自查图 build/check/*.png
"""
import json, math, os, sys
import numpy as np
from matplotlib.patches import Circle as MCircle, Wedge, Rectangle
from matplotlib.backends.backend_pdf import PdfPages
from shapely.geometry import Polygon as SPoly, box as sbox
from build123d import *
from matplotlib.patches import Circle as MCircle, Wedge, Rectangle
import drawlib as D
import h1
from h1_base import P, I, PIN_XY, MAG_XY, STOP_XY, CODE
from h1_base import PIN_NAMES, PINS, PIN_SPEC

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "drawings"); os.makedirs(OUT, exist_ok=True)
CHK = os.path.join(HERE, "build", "check"); os.makedirs(CHK, exist_ok=True)
META = json.load(open(os.path.join(HERE, "build", "parts.json")))
CALC = json.load(open(os.path.join(HERE, "..", "calc", "calc-results.json")))
BOMS = json.load(open(os.path.join(HERE, "..", "bom", "bom-summary.json")))
INTERNAL = {"battery", "power_board", "core_board", "pi5", "rail", "pcb_a", "pogo", "stops", "dowels", "mags_a", "pcb_b", "pads_b", "mags_b",
            "head_board", "arm_board", "chassis_board", "gripper_pcb", "latch_springs", "predet_switch", "mag_posts", "socket_cap", "head_frame",
            "pivot_bearings", "dampers", "load_cell", "head_display", "head_camera", "speaker", "rods", "S7", "S8", "pinion_g", "carriage_a", "carriage_b",
            "load_cell", "finger_a", "pivot_shaft", "latch_plate", "S7_horn", "S8_horn"}

def world_shapes(pose="rest", explode=0.0, skip=INTERNAL, only_mods=None):
    out = []
    for inst, part, m, mod, ex in META["instances"][pose]:
        if part in skip: continue
        if only_mods and mod not in only_mods: continue
        M = np.array(m); U_, _, Vt = np.linalg.svd(M[:3, :3]); M[:3, :3] = U_ @ Vt      # json 中矩阵四舍五入过，重新正交化
        M[:3, 3] += np.array(ex) * explode
        out.append((inst, part, mod, h1.apply(D.solid(part), M)))
    return out

def cam(origin, up, look=(0, 0, 0)):
    d = np.array(origin, float) - np.array(look, float); d /= np.linalg.norm(d)
    u = np.array(up, float); u = u - u.dot(d) * d; u /= np.linalg.norm(u)
    r = np.cross(u, d)
    return lambda p: (float(np.dot(np.array(p, float) - look, r)), float(np.dot(np.array(p, float) - look, u)))

def cog_mark(ax, x, y, r=1.8):
    ax.add_patch(MCircle((x, y), r, fc="w", ec="k", lw=D.THIN, zorder=5))
    ax.add_patch(Wedge((x, y), r, 0, 90, fc="k", ec="k", lw=0, zorder=6)); ax.add_patch(Wedge((x, y), r, 180, 270, fc="k", ec="k", lw=0, zorder=6))

def notes(ax, x, y, title, lines, h=2.6, dy=4.4):
    D.text(ax, x, y, title, 3.8)
    for i, t in enumerate(lines): D.text(ax, x, y - 5.5 - i * dy, t, h)

def table(ax, x0, y0, rows, widths, rh=5.0, h=2.4, head=True):
    """自上而下的表格；rows 第一行为表头。返回表格底边 y。"""
    W = sum(widths); n = len(rows)
    ax.plot([x0, x0 + W, x0 + W, x0, x0], [y0, y0, y0 - rh * n, y0 - rh * n, y0], "k", lw=D.THICK)
    xs = [x0]
    for w in widths: xs.append(xs[-1] + w)
    for x in xs[1:-1]: ax.plot([x, x], [y0, y0 - rh * n], "k", lw=D.THIN)
    for k in range(1, n): ax.plot([x0, x0 + W], [y0 - rh * k, y0 - rh * k], "k", lw=D.THICK if (k == 1 and head) else D.THIN)
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            s = str(v); em = sum(1.5 if ord(ch) > 0x2e80 else 0.8 for ch in s) + 0.8
            hh = min(h, max(1.5, widths[c] / em))
            t = D.text(ax, xs[c] + 1.2, y0 - rh * (r + 1) + (rh - hh) / 2 + 0.3, s, hh)
            k = D.fit_text(ax, t, widths[c] - 2.0)                      # 按实际字宽再收一次（± ° Φ 等在宋体里是全角，估算会偏小）
            if hh * k < 1.3: print("LAYOUT 表格字过小", f"{hh * k:.2f} mm", s[:40], flush=True)
    return y0 - rh * n

def section(shapes, plane, f2d, kind=None):
    """平面剖切：返回 [(零件名, shapely 多边形(视图 uv 坐标))]。"""
    out = []
    for name, sh in shapes:
        try: fs = (sh & plane).faces()
        except Exception: continue
        for f in fs:
            def ring(w):
                pts = []
                for e in w.order_edges():
                    n = 2 if e.geom_type == GeomType.LINE else int(min(64, max(6, e.length / 0.3)))
                    p = [f2d((q.X, q.Y, q.Z)) for q in e.positions(np.linspace(0, 1, n))]
                    if pts and (abs(pts[-1][0] - p[-1][0]) + abs(pts[-1][1] - p[-1][1])) < (abs(pts[-1][0] - p[0][0]) + abs(pts[-1][1] - p[0][1])): p = p[::-1]
                    pts += p
                return pts
            try:
                pg = SPoly(ring(f.outer_wire()), [ring(w) for w in f.inner_wires()]).buffer(0)
                if not pg.is_empty: out.append((name, pg))
            except Exception: pass
    return out

def draw_sec(ax, view, secs, window=None, metal=(), dens=1.0, skip=()):
    from shapely import affinity
    bx = None
    for k, (name, pg) in enumerate(secs):
        if name in skip: continue
        if window is not None: pg = pg.intersection(window)
        if pg.is_empty: continue
        pg = affinity.translate(affinity.scale(pg, view.s, view.s, origin=(0, 0)), view.ox, view.oy)
        D.hatch(ax, pg, "metal" if name in metal else "plastic", spacing=(1.4, 1.8, 2.2)[k % 3] * dens, phase=k * 0.5)
        b = pg.bounds; bx = b if bx is None else (min(bx[0], b[0]), min(bx[1], b[1]), max(bx[2], b[2]), max(bx[3], b[3]))
    if bx is not None and not getattr(view, "has_proj", True): D.reg_box(ax, "剖视", *bx)      # 单独成图的剖视登记外框；叠在投影视图上的不重复登记
    return bx

def finish(fig, name, pages=None):
    base = os.path.join(OUT, name)
    figs = pages or [fig]
    with PdfPages(base + ".pdf") as pdf:
        for f in figs: pdf.savefig(f)
    for i, f in enumerate(figs):
        suf = "" if len(figs) == 1 else f"_第{i + 1}张"
        f.savefig(base + suf + ".svg"); f.savefig(os.path.join(CHK, name + suf + ".png"), dpi=110)
        D.layout_check(f, name + suf, os.path.join(CHK, "_layout_check.tsv"))
    print("WROTE", base, flush=True)

ZL, YB = P["ZL"], h1.Y_BODY
ZS_W = P["ZS"] + ZL; ZW_W = P["ZW"] + ZL; ZN_W = P["ZN"] + ZL
WX = h1.L.XWS + 4 + P["WHEEL_W"] / 2

# ======================================================== 00-000 总装图
def sheet_asm():
    sh = world_shapes("rest"); shp = [s for *_, s in sh]
    VF, VT, VL, VI = ((0, 1000, 0), (0, 0, 1)), ((0, 0, 1000), (0, -1, 0)), ((1000, 0, 0), (0, 0, 1)), ((900, 1100, 650), (0, 0, 1))
    shp = [s for i_, p_, m_, s in sh if p_ != "wheel_hub"]; hubs = [s for i_, p_, m_, s in sh if p_ == "wheel_hub"]   # 轮毂网格消隐失败，单独精确投影
    def merged(V, key, with_hubs):
        a = D.project_fast(shp, *V, key)
        if not with_hubs: return a
        b = D.project(hubs, *V, key + "_hubs")
        return {"vis": a["vis"] + b["vis"], "hid": a["hid"] + b["hid"]}
    pf = merged(VF, "h1_asm_front_v3", False); pt = merged(VT, "h1_asm_top_v3", False)
    pl = merged(VL, "h1_asm_left_v3", True); pi = merged(VI, "h1_asm_iso_v3", False)
    ff, ft, fl = cam(*VF), cam(*VT), cam(*VL)
    fig, ax = D.sheet(); s = 1 / 6
    mv = D.View(ax, pf, s, 112, 152); lv = D.View(ax, pl, s, 236, 152)
    tu0, tu1, tv0, tv1 = D.extents(pt); tv = D.View(ax, pt, s, 112, 112 - tv1 * s)
    iu0, iu1, iv0, iv1 = D.extents(pi); si = 0.15; D.View(ax, pi, si, 352 - (iu0 + iu1) / 2 * si, 214 - (iv0 + iv1) / 2 * si)
    D.text(ax, 352, 150, "轴测图（不按比例）", 3.0, ha="center")
    F = lambda p: mv(*ff(p)); Lp = lambda p: lv(*fl(p)); Tp = lambda p: tv(*ft(p))
    u0, u1, v0, v1 = D.extents(pf)
    D.text(ax, mv(0, 0)[0], mv(0, v1)[1] + 14, "主视图", 3.5, ha="center")
    D.line(ax, [mv(u0 - 30, 0), mv(u1 + 30, 0)], lw=D.THIN)                                     # 地面线
    D.dim_v(ax, mv(0, 0)[1], mv(0, 720)[1], mv(u0, 0)[0], mv(u0, 720)[0], mv(u0, 0)[0] - 18, "720")
    D.dim_v(ax, mv(0, 0)[1], F((0, 0, ZS_W))[1], mv(u0, 0)[0], mv(u0, 0)[0], mv(u0, 0)[0] - 9, f"{ZS_W:.0f}（肩轴）")
    D.dim_h(ax, mv(u0, 0)[0], mv(u1, 0)[0], mv(u0, v1)[1], mv(u1, v1)[1], mv(0, v1)[1] + 4.5, f"{u1 - u0:.0f}")
    D.dim_h(ax, F((WX, 0, 0))[0], F((-WX, 0, 0))[0], mv(0, 0)[1], mv(0, 0)[1], mv(0, 0)[1] - 8, f"{2 * WX:.0f}")
    D.line(ax, [F((0, 0, -12)), F((0, 0, 730))], ls=D.CENTER)
    for z, lab in ((ZN_W, f"颈口高 {ZN_W:.0f}"), (ZW_W, f"腰口高 {ZW_W:.0f}")):
        x, y = F((-100, 0, z)); D.leader(ax, x, y, mv(u1, 0)[0] + 4, y + 3, lab, 2.6)
    G = CALC["cog_rest_mm"]; gx, gy = F(G); cog_mark(ax, gx, gy)
    sp = D.free_spot(ax, gx, gy, 6.0, 5.0, prefer=(45, 135, 0, 180, 90, 315, 225, 270), radii=(8, 11, 14, 18, 23, 28, 34)) or (gx + 13.5, gy + 10.5)   # 重心代号放到没有图线的地方
    D.leader(ax, gx + (1.3 if sp[0] >= gx else -1.3), gy + (1.3 if sp[1] >= gy else -1.3), sp[0] - (2.0 if sp[0] >= gx else -2.0), sp[1] - 1.8, "G", 3.0)
    D.text(ax, lv(0, 0)[0], mv(0, v1)[1] + 14, "左视图", 3.5, ha="center")
    lu0, lu1, lv0, lv1 = D.extents(pl)
    D.line(ax, [lv(lu0 - 10, 0), lv(lu1 + 10, 0)], lw=D.THIN)
    D.dim_h(ax, Lp((0, -120, 60))[0], Lp((0, 120, 60))[0], Lp((0, -120, 0))[1], Lp((0, 120, 0))[1], lv(0, 0)[1] - 8, "240")
    D.dim_v(ax, Lp((0, 180, 0))[1], Lp((0, 180, 120))[1], Lp((0, 180, 0))[0], Lp((0, 180, 120))[0], lv(lu1, 0)[0] + 7, "Φ120")
    D.dim_h(ax, lv(lu0, 0)[0], lv(lu1, 0)[0], lv(lu0, lv1)[1], lv(lu1, lv1)[1], mv(0, v1)[1] + 4.5, f"{lu1 - lu0:.0f}")
    D.line(ax, [Lp((0, YB, -12)), Lp((0, YB, 730))], ls=D.CENTER)
    gx, gy = Lp(G); cog_mark(ax, gx, gy)
    D.text(ax, tv(0, tv1)[0] - 50, tv(0, tv1)[1] - 4, "俯视图", 3.5, ha="center")
    D.dim_h(ax, Tp((WX, 120, 0))[0], Tp((-WX, 120, 0))[0], Tp((WX, 120, 0))[1], Tp((-WX, 120, 0))[1], tv(0, tv0)[1] - 6, f"轮距 {2 * WX:.0f}")
    D.line(ax, [Tp((0, -230, 0)), Tp((0, 300, 0))], ls=D.CENTER)
    tl = ["1. 未注尺寸公差按 GB/T 1804-c；外壳、骨架、接口件为 PETG 打印，轮胎与握持套为 TPU 95A。",
          "2. 姿态为待机姿态：肩俯仰 12°、肘 48°、腕 22°，夹爪开口 40。",
          f"3. G 为整机重心（含线束估计），坐标 ({G[0]:.0f}, {G[1]:.0f}, {G[2]:.0f})，原点在两前后轮轴中点的地面投影。",
          "4. 四个对外接口（颈、左肩、右肩、腰）与两腕口同一规格，见接口图 RWC-H1-00-002。",
          "5. 底盘结构与越障参数见 RWC-H1-00-003；零件序号与明细栏见爆炸图 RWC-H1-00-001。",
          "6. 重量与重心按切片净重与外购件估计计算，未称重；本图为设计稿，未试制、未实测。"]
    notes(ax, 232, 135, "技术要求", tl, h=2.45, dy=4.3)
    rows = [("参数", "数值", "参数", "数值"),
            ("整机高 / 肩宽（待机）", f"720 / {u1 - u0:.0f} mm", "整机质量", f"约 {CALC['mass_total_g'] / 1000:.1f} kg（估）"),
            ("轮径 / 轮距 / 轴距", f"Φ120 / {2 * WX:.0f} / 240 mm", "最小静态倾覆角", f"{min(CALC['tip_rest_deg'].values()):.1f}°（向前）"),
            ("离地间隙", "轮舱 40 / 车体 70 mm", "设计越障高度", "25 mm（四驱，μ≥0.52）"),
            ("关节数", "头 2 + 臂 2×5 + 夹爪 2×1 + 轮 4", "续航（估）", "0.6–1.2 h（3S2P）")]
    table(ax, 232, 101.5, rows, [38, 52, 30, 60], rh=5.6, h=2.4)
    D.text(ax, 30, 8, "坐标：X 向机器人右侧，Y 向前，Z 向上；单位 mm。", 2.5)
    D.title_block(ax, "RWC-H1 总装图", "RWC-H1-00-000", "1:6", 1, 1, weight=f"{CALC['mass_total_g'] / 1000:.1f} kg")
    finish(fig, "RWC-H1-00-000_总装图")

# ======================================================== 00-001 爆炸图
EXP_ITEMS = [  # 序号, 实例, 代号, 名称, 数量, 材料, 备注
    (1, "head_front", "RWC-H1-02-001", "头壳（前）", 1, "PETG", ""), (2, "head_back", "RWC-H1-02-002", "头壳（后）", 1, "PETG", ""),
    (3, "face_plate", "RWC-H1-02-003", "面罩", 1, "茶色亚克力 2", "激光切割"), (4, "neck_yoke", "RWC-H1-02-004", "颈关节", 1, "PETG", ""),
    (5, "neck_base", "RWC-H1-02-005", "颈座", 1, "PETG", ""), (6, "plug_neck", "RWC-H1-06-002", "插头", 4, "PETG", "颈/肩/腰"),
    (7, "socket_neck", "RWC-H1-06-001", "插座", 6, "PETG", "颈/肩/腰/腕"), (8, "chest_front", "RWC-H1-01-001", "躯干前上壳", 1, "PETG", ""),
    (9, "chest_back", "RWC-H1-01-002", "躯干后上壳", 1, "PETG", ""), (10, "belly_front", "RWC-H1-01-003", "躯干前下壳", 1, "PETG", ""),
    (11, "belly_back", "RWC-H1-01-004", "躯干后下壳", 1, "PETG", ""), (12, "bridge", "RWC-H1-01-005", "肩架", 1, "PETG", "骨架"),
    (13, "battery_door", "RWC-H1-01-006", "电池门", 1, "PETG", ""), (14, "estop", "外购", "急停按钮 22", 1, "", ""),
    (16, "shoulder_case_r", "RWC-H1-03-001", "肩座", 2, "PETG", ""),
    (17, "shoulder_yoke_r", "RWC-H1-03-002", "肩关节", 2, "PETG", ""), (18, "upper_arm_r", "RWC-H1-03-003", "上臂", 2, "PETG", ""),
    (19, "forearm_r", "RWC-H1-03-004", "前臂", 2, "PETG", ""), (20, "grip_sleeve_r", "RWC-H1-03-005", "示教握持套", 2, "TPU 95A", ""),
    (21, "wrist_r", "RWC-H1-03-006", "腕部", 2, "PETG", ""), (22, "wrist_flange_r", "RWC-H1-03-007", "腕法兰", 2, "PETG", "含腕口插座"),
    (23, "S1_r", "外购", "舵机 STS3250 / ST3215", 18, "", "S1 为 STS3250"), (24, "gripper_body_r", "RWC-H1-04-001", "夹爪壳体", 2, "PETG", ""),
    (25, "finger_b_r", "RWC-H1-04-002", "手指", 4, "PETG", "A 指带称重梁"), (26, "waist_riser", "RWC-H1-05-001", "腰座（胯部）", 1, "PETG", ""),
    (27, "base_body", "RWC-H1-05-002", "底盘车体", 1, "PETG", ""), (28, "front_beam", "RWC-H1-05-003", "前桥", 1, "PETG", "雷达预留座"),
    (29, "rear_beam", "RWC-H1-05-004", "后摆桥", 1, "PETG", "±6°"), (30, "pod_fr", "RWC-H1-05-005", "轮舱", 4, "PETG", ""),
    (31, "tire_fr", "RWC-H1-05-007", "轮胎 Φ120×38", 4, "TPU 95A", ""), (32, "hub_fr", "RWC-H1-05-006", "轮毂", 4, "PETG", "6806 轴承"),
]
import csv as _csv
NET = {r["part"]: float(r["net_g"]) for r in _csv.DictReader(open(os.path.join(HERE, "print-estimates.csv"))) if r.get("net_g")}
def sheet_explode():
    E = 90.0
    sh = world_shapes("rest", explode=E, skip=INTERNAL | {"servo_horn"})
    VI = ((900, 1100, 650), (0, 0, 1)); fi = cam(*VI)
    pi = D.project([s for *_, s in sh], *VI, "h1_explode_v3")
    fig, ax = D.sheet()
    u0, u1, v0, v1 = D.extents(pi); s = min(160 / (u1 - u0), 262 / (v1 - v0))
    vw = D.View(ax, pi, s, 128 - (u0 + u1) / 2 * s, 150 - (v0 + v1) / 2 * s)
    inst = {i: (p, np.array(m), ex) for i, p, m, mod, ex in META["instances"]["rest"]}
    items = [(k + 1,) + tuple(it[1:]) for k, it in enumerate(EXP_ITEMS)]
    pts = []
    for n, key, *_ in items:
        p, M, ex = inst[key]; c = M @ np.array(META["parts"][p]["com"] + [1.0]); c = c[:3] + np.array(ex) * E
        pts.append((n, vw(*fi(c))))
    def spread(grp, lo=14.0, hi=284.0, gap=8.0):
        grp = sorted(grp, key=lambda q: -q[1][1]); ys = [min(hi, max(lo, q[1][1])) for q in grp]
        for _ in range(200):
            moved = False
            for i in range(1, len(ys)):
                if ys[i - 1] - ys[i] < gap:
                    d = (gap - (ys[i - 1] - ys[i])) / 2; ys[i - 1] += d; ys[i] -= d; moved = True
            ys = [min(hi - gap * i, max(lo + gap * (len(ys) - 1 - i), y)) for i, y in enumerate(ys)]
            if not moved: break
        return list(zip(grp, ys))
    cx = 120
    for grp, xt in (([q for q in pts if q[1][0] < cx], 34), ([q for q in pts if q[1][0] >= cx], 222)):
        for (n, (x, y)), ty in spread(grp): D.balloon(ax, x, y, xt, ty, n, h=3.6)
    rows = []
    for n, key, code, name, q, mat, rem in items[::-1]:
        p = inst[key][0]; mm = ""
        rows.append((n, code, name, q, mat, mm, "", rem))
    D.parts_list(ax, rows, max_rows=32)
    D.text(ax, 30, 11.5, f"轴测图，不按比例；爆炸距离按模块方向 {E:.0f} mm 示意；舵盘、紧固件、线束和内部电路板本图未画，", 2.5)
    D.text(ax, 30, 7.5, "见各模块剖视图 10-001～008、拆解渲染图 12～17 和五金明细；重量为切片净重（g）。", 2.5)
    D.title_block(ax, "RWC-H1 爆炸图", "RWC-H1-00-001", "—", 1, 1, weight=f"{CALC['mass_total_g'] / 1000:.1f} kg")
    finish(fig, "RWC-H1-00-001_爆炸图")

# ======================================================== 00-002 接口图（2 张）
def iface_shapes(mated=True, dz=0.0):
    """接口局部坐标（z 向外、u=x 按钮方向、v=y 主键方向）。"""
    from h1_base import socket_body, socket_cap, latch_plate, latch_springs, predet_switch, pcb_a, pcb_b, plug_body, mag_posts, latch_button
    A = [("socket", socket_body("shoulder")), ("cap", socket_cap()), ("plate", latch_plate()), ("btn", latch_button(10.5))]
    pa = pcb_a(True); A += [("pcb_a", pa[0]), ("pogo", pa[1]), ("stops", pa[2]), ("dowels", pa[3]), ("mags_a", pa[4]), ("posts", mag_posts()), ("springs", latch_springs()), ("predet", predet_switch())]
    pb = pcb_b(); B = [("plug", plug_body("shoulder")), ("pcb_b", pb[0]), ("pads", pb[1]), ("mags_b", pb[2])]
    if dz: B = [(n, Pos(0, 0, dz) * s) for n, s in B]
    return A, B

def sheet_iface():
    A, B = iface_shapes()
    fig, ax = D.sheet()
    # 视图 1：A 面正视（沿 -z 看进插座），1:1
    VA = ((0, 0, 1000), (0, 1, 0)); fa = cam(*VA)
    pa = D.project([s for n, s in A], *VA, "h1_iface_A_v7")
    va = D.View(ax, pa, 1.0, 80, 228)
    D.text(ax, 80, 283, "A 面（核心侧插座）1:1", 3.5, ha="center")
    D.line(ax, [va(-49, 0), va(57, 0)], ls=D.CENTER); D.line(ax, [va(0, -49), va(0, 49)], ls=D.CENTER)
    D.dim_v(ax, va(0, -43)[1], va(0, 43)[1], va(-43, 0)[0], va(-43, 0)[0], va(-43, 0)[0] - 4.5, "Φ86", ty=va(0, 20)[1])
    for x in (va(-47, 0)[0], va(55, 0)[0]):                       # 剖切位置 A—A（过轴线，向 +y 看）
        y = 228; D.line(ax, [(x - 3, y), (x + 3, y)], lw=D.THICK * 1.4); D.line(ax, [(x, y), (x, y + 6)]); D.arrow(ax, x, y + 6, math.pi / 2)
        D.text(ax, x + (-5.2 if x < 80 else 1.5), y + 2, "A", 3.5)             # 左边的 A 让开 Φ86 的尺寸线
    D.leader(ax, *va(0, 27), 100, 279, "主键槽 8.4", 2.6)
    D.leader(ax, *va(16.4, 16.4), 136, 262, "导向孔 Φ46.4", 2.6)
    D.leader(ax, *va(PIN_XY[1][0], PIN_XY[1][1]), 136, 251, "弹簧顶针 15（大电流 6、信号 9）", 2.6)
    D.leader(ax, *va(15, 0), 140, 240, "定位销 Φ3（主基准）", 2.6)
    D.leader(ax, *va(MAG_XY[3][0], MAG_XY[3][1]), 140, 215, "磁铁 Φ6×5 N42，4 处", 2.6)
    D.leader(ax, *va(47, -3), 140, 203, "释放钮", 2.6)
    D.leader(ax, *va(-15, 0), 64.5, 178, "定位销 Φ2（腰形孔）", 2.6, ha="right")
    # 视图 2：B 面正视（从 -z 看插头端面），1:1
    VB = ((0, 0, -1000), (0, 1, 0)); fb = cam(*VB)
    pb = D.project([s for n, s in B], *VB, "h1_iface_B_v7")
    vb = D.View(ax, pb, 1.0, 80, 118)
    D.text(ax, 80, 158, "B 面（模块侧插头）1:1", 3.5, ha="center")
    D.line(ax, [vb(-37, 0), vb(37, 0)], ls=D.CENTER); D.line(ax, [vb(0, -37), vb(0, 37)], ls=D.CENTER)
    D.dim_v(ax, vb(0, -32)[1], vb(0, 32)[1], vb(-32, 0)[0], vb(-32, 0)[0], vb(-32, 0)[0] - 7, "Φ64")
    B2 = lambda p: vb(*fb(p))
    D.leader(ax, *B2((0, 27, 0)), 118, 150, "主键 8", 2.6)
    ang = math.radians(CODE["shoulder"]); D.leader(ax, *B2((27 * math.cos(ang), 27 * math.sin(ang), 0)), 120, 136, "编码键 6（肩口 180°）", 2.6)
    D.leader(ax, *B2((PIN_XY[0][0], PIN_XY[0][1], 0)), 132, 128, "焊盘 15（电源区下沉 1.0，信号区四周 0.4 凸边）", 2.6)
    D.leader(ax, *B2((MAG_XY[2][0], MAG_XY[2][1], 0)), 88, 76, "磁铁 Φ6×5 N42，4 处", 2.6)                 # 指引点在 x = 91.8：文字放在它左下方、竖中心线下端（y = 81）以下，指引线和中心线都不穿过文字
    # 视图 3：剖视 A—A（锁定状态），1.5:1
    VS = ((0, -1000, 0), (0, 0, 1)); fs = cam(*VS)
    shp = A + B
    ps = D.project([sh & (Pos(0, 500, 0) * Box(1000, 1000, 1000)) for n, sh in shp], *VS, "h1_iface_sec_v7")
    secs = section(shp, Plane.XZ, fs)
    sv = D.View(ax, ps, 1.5, 264.5, 256)
    METAL = ("plate", "pogo", "stops", "dowels", "mags_a", "mags_b", "springs", "pads")
    draw_sec(ax, sv, secs, metal=METAL, skip=("pogo", "dowels"))
    D.text(ax, 270, 283, "A—A（锁定状态）1.5:1", 3.5, ha="center")
    D.line(ax, [sv(0, -30), sv(0, 8)], ls=D.CENTER)
    S2 = lambda p: sv(*fs(p))
    D.leader(ax, *S2((-23, 0, -6.6)), 214, 274, "锁板卡入锁槽", 2.6)
    D.leader(ax, *S2((20, 0, 0)), 312, 274, "对接面", 2.6)
    D.leader(ax, *S2((47, 0, -6)), 344, 268, "释放钮", 2.6)
    D.leader(ax, *S2((10, 0, -15)), 300, 205, "A 面口板（浮动）", 2.6)
    D.leader(ax, *S2((-10, 0, -12)), 236, 205, "B 面焊盘板", 2.6)
    # 局部放大 I（4:1）：锁板与锁槽
    wx0, wx1, wz0, wz1 = -29, -17, -13, 1
    u_a, u_b = sorted((fs((wx0, 0, 0))[0], fs((wx1, 0, 0))[0]))
    dv = D.View(ax, D.clip_proj(ps, u_a, u_b, wz0, wz1), 4.0, 378 - (u_a + u_b) / 2 * 4, 228 - (wz0 + wz1) / 2 * 4)
    draw_sec(ax, dv, secs, window=sbox(u_a, wz0, u_b, wz1), metal=METAL, dens=1.6, skip=("pogo", "dowels"))
    ax.add_patch(Rectangle(dv(u_a, wz0), (u_b - u_a) * 4, (wz1 - wz0) * 4, fc="none", ec="k", lw=D.THIN, ls=D.DASH))
    ax.add_patch(Rectangle(sv(u_a, wz0), (u_b - u_a) * 1.5, (wz1 - wz0) * 1.5, fc="none", ec="k", lw=D.THIN, ls=D.DASH))
    sp = D.free_spot(ax, *sv(u_a, wz1), 3.6, 5.0, prefer=(135, 90, 180, 225, 45), radii=(3.5, 5, 7, 9, 12)) or (sv(u_a, wz1)[0] - 3, sv(u_a, wz1)[1] + 3)   # 局部放大代号放到没有图线的地方
    D.text(ax, sp[0], sp[1] - 1.5, "I", 3.5, ha="center")
    D.text(ax, 378, 262, "I  4:1", 3.5, ha="center")
    e1, e2 = fs((-23.0, 0, 0))[0], fs((-21.8, 0, 0))[0]
    D.dim_h(ax, dv(e1, 0)[0], dv(e2, 0)[0], dv(e1, -7.6)[1], dv(e2, -7.6)[1], 195, "1.2")
    D.text(ax, 378, 187, "啮合深度 1.2，啮合弧约 146°", 2.6, ha="center")
    tl = ["1. 接口为轴向推入、弹簧锁板自锁：推入时导向锥顶开锁板，到位后锁板复位卡入锁槽；",
          "   按住释放钮使锁板平移 4.5 mm 让开锁槽后方可拔出。磁铁只负责对正与把触点板吸合，不承受模块载荷。",
          "2. 主键（8）决定方向；编码键（6）按口位不同角度：肩 180°、颈 225°、腰 270°、腕 315°，",
          "   插错口位时编码键在入口 4 mm 处顶住，触点不接触。左右肩口同一规格，两臂可互换。",
          "3. 触点 15 根：电源区在上（12 V ×2、5 V、地 ×3 用大电流顶针），信号区在下；DET 针短一档，最后接通、最先断开，靠近主定位销。",
          "   按下释放钮先断开串在 DET 上的常闭微动开关，核心板硬件立即关断该口；锁定到位、读 ID 校验后再上电（见第 2 张）。",
          "4. 锁板 304 不锈钢 2 mm 激光切割；其余 PETG 打印。磁铁 Φ6×5 N42 环氧涂层 + 0.1 聚酰亚胺盖片，A 面装在护板里随口板浮动，两面极性相反。",
          "   口板高度由 4 个 6.0 止位铜柱定，位置由 Φ3 圆孔（主）、Φ2 腰孔两根销定；B 面两孔铣削 ±0.05，孔口 0.3×45°；销长 10，高出止位面 2.4。",
          "5. 护板盖住顶针筒身，顶面离 B 面 ≥ 0.6，不当基准；口板 2 导柱 ±0.4、2 压簧，插座 Φ41.6 台阶在插合位上方 1.0。设计稿，未实测。"]
    notes(ax, 140, 103, "技术要求", tl, h=2.35, dy=4.0)
    D.title_block(ax, "H 型模块接口", "RWC-H1-00-002", "1:1", 1, 2, material="PETG / 304")
    # ---------------- 第 2 张：触点定义、电压电流表、上电时序 ----------------
    fig2, ax2 = D.sheet()
    D.text(ax2, 30, 283, "触点排布（B 面焊盘板正视，从对接面看；与第 1 张 A 面左右镜像。u 向左为释放钮方向，v 向上为主键方向）", 3.2)
    cx, cy, k = 85, 212, 2.6                                      # 焊盘板按 2.6:1 绘制
    ax2.add_patch(MCircle((cx, cy), I["pcb_r"] * k, fc="none", ec="k", lw=D.THICK))
    for (x, y) in MAG_XY:
        ax2.add_patch(MCircle((cx - x * k, cy + y * k), 3.1 * k, fc="0.85", ec="k", lw=D.THIN)); D.text(ax2, cx - x * k, cy + y * k - 0.9, "磁铁", 2.0, ha="center")
    for (x, y) in STOP_XY:
        ax2.add_patch(MCircle((cx - x * k, cy + y * k), 2.78 * k, fc="none", ec="k", lw=D.THIN, ls=D.DASH))
    for x, nm in ((-15, "Φ2 腰孔"), (15, "Φ3 圆孔")):
        ax2.add_patch(MCircle((cx - x * k, cy), (1.08 if x < 0 else 1.58) * k, fc="0.55", ec="k", lw=D.THIN)); D.text(ax2, cx - x * k, cy - 7, nm, 2.0, ha="center")
    yb = cy + 3.2 * k                                               # 电源区与信号区分界
    D.line(ax2, [(cx - 19 * k, yb), (cx + 19 * k, yb)], ls=D.DASH)
    D.text(ax2, cx, cy + 16.2 * k, "电源区", 2.6, ha="center"); D.text(ax2, cx, cy - 18.4 * k, "信号区", 2.6, ha="center")   # 放在板内上、下空白处，不压铜柱落点
    for nm, x, y, kd in PINS:
        S_ = PIN_SPEC[kd]; X, Y = cx - x * k, cy + y * k
        ax2.add_patch(MCircle((X, Y), S_["well_d"] / 2 * k, fc="none", ec="k", lw=D.THIN))
        ax2.add_patch(MCircle((X, Y), S_["pad_d"] / 2 * k, fc="0.92" if nm != "DET" else "0.7", ec="k", lw=D.THIN * 1.4))
        D.text(ax2, X, Y - 0.8, nm, 2.2 if kd == "big" else 1.7, ha="center")
    D.line(ax2, [(cx, cy + 22.5 * k), (cx, cy + 25 * k)]); D.arrow(ax2, cx, cy + 25 * k, math.pi / 2); D.text(ax2, cx + 2, cy + 23 * k, "主键方向", 2.4)
    sg, bg = PIN_SPEC["sig"], PIN_SPEC["big"]
    D.text(ax2, 30, cy - 24.5 * k, f"焊盘板按 {k:g}:1 放大绘制。电源区：焊盘 Φ{bg['pad_d']:g} 在井底，井 Φ{bg['well_d']:g} 深 {I['pcb_b_t']:g}（GND 井底加 0.5 铜靶）", 2.3)
    D.text(ax2, 30, cy - 24.5 * k - 4.5, f"信号区：焊盘 Φ{sg['pad_d']:g}（DET Φ{PIN_SPEC['short']['pad_d']:g}）与焊盘板平齐，四周 {I['rim_t']:g} 凸边板，孔 Φ{sg['well_d']:g}", 2.3)
    D.text(ax2, 30, cy - 24.5 * k - 9.0, "虚线圆：止位铜柱落点（直接压在焊盘板上）。DET 涂深色：短针，最后接通、最先断开。两销孔铣削 ±0.05", 2.3)
    rows = [("区", "触点", "数量", "顶针", "定义", "单针额定", "本口最大", "单针电流（含 1.5 不均流）")]
    bm, sm, hm = (PIN_SPEC[x]["model"].split()[1][:6] for x in ("big", "sig", "short"))
    rows += [("电源", "12V", 2, bm + " 长", "电机电源（并联）", f"{bg['rated_A']:g} A", "8.8 A（8 A +10%）", f"8.8/2×1.5 = 6.6 A；断一根 8.8 A ≤ {bg['rated_A']:g} A"),
             ("电源", "GND", 3, bm + " 长+靶", "电源地（12 V、5 V 回流）", f"{bg['rated_A']:g} A", "10 A", "10/3×1.5 = 5.0 A；断一根 10/2×1.5 = 7.5 A"),
             ("电源", "5V", 1, bm + " 长", "逻辑与摄像头电源；邻 12 V、GND、BUS", f"{bg['rated_A']:g} A", "1.2 A", "1.2 A（限流 1.2 A），回流走三根大地针"),
             ("信号", "BUS", 1, sm + " 长", "舵机总线（半双工 UART 1 Mbps）", f"{sg['rated_A']:g} A", "—", "每口独立一路"),
             ("信号", "AUX", 1, sm + " 长", "备用（同步触发 / 唤醒）", f"{sg['rated_A']:g} A", "—", "—"),
             ("信号", "DET", 1, hm + " 短", "在位检测，串预断开关；靠近主销", f"{sg['rated_A']:g} A", "—", "低电平 = 已锁定；最后接通、最先断开"),
             ("信号", "ID", 1, sm + " 长", "单线识别 DS28E07", f"{sg['rated_A']:g} A", "—", "校验通过才上电"),
             ("信号", "SDA/SCL", 2, sm + " 长", "I²C（模块传感器）", f"{sg['rated_A']:g} A", "—", "经 TCA9546A 分口"),
             ("信号", "GND", 1, sm + " 长", "USB 地 / 屏蔽（经 1 Ω//100 nF 接地）", f"{sg['rated_A']:g} A", "—", "在 D+ / D− 正中下方"),
             ("信号", "D+ / D−", 2, sm + " 长", "USB 2.0 高速（头、腕摄像头）", f"{sg['rated_A']:g} A", "—", "差分 90 Ω，口内走线 ≤ 15 mm")]
    y = table(ax2, 150, 278, rows, [10, 16, 10, 24, 66, 16, 36, 82], rh=6.0, h=2.4)
    P_ = CALC["ports"]
    rows2 = [("口位", "所接模块", "12 V 典型", "两舵机堵转", "全部堵转", "eFuse 限流", "5 V 典型", "USB")]
    for kname, v in P_.items():
        usb = "有" if ("颈" in kname or "肩" in kname) else "无"
        rows2.append((kname.split("（")[0], v["note"], f"{v['i12_typ']} A", f"{v['i12_two_stall']} A", f"{v['i12_all_stall']} A", f"{v['efuse_A']:.0f} A", f"{v['i5']} A", usb))
    rows2.append(("腕口 ×2", "夹爪（S6 + 称重）", "0.6 A", "2.7 A", "2.7 A", "4 A（臂板 TPS25982）", "0.05 A", "无"))
    D.text(ax2, 150, y - 8, "各口电压、电流（12 V 来自电池 9.6–12.6 V；5 V 来自电源板降压）", 3.2)
    y2 = table(ax2, 150, y - 11, rows2, [18, 72, 18, 20, 18, 42, 16, 12], rh=6.0, h=2.4)   # “所接模块”写全并加宽
    seq = ["上电与断电时序（核心板 H 版，硬件优先）：",
           "1. 模块插入：地先接触，电源、信号随后，DET 针短一档最后接触；锁板到位 → DET 拉低（预断开关闭合）。此前该口 12 V / 5 V / USB 全部断开。",
           "2. 核心板读 ID（DS28E07），核对型号、口位与编码；不匹配则不上电，指示灯报错。",
           "3. 先开 5 V（TPS2557，限流设 1.2 A），模块板自检；再开 12 V（TPS25982 eFuse 软启动，按口位设定限流，最大 8 A）。",
           "4. 打开该口 USB 模拟开关（TS3USB221）与舵机总线；计算板开始按统一时钟记录该模块数据。",
           "5. 按下释放钮：预断开关先断开 DET → 硬件锁存器立即关断 12 V、5 V、USB（不经软件）→ 拔出时 DET 针也最先离开。运行中 DET 断开按故障记录，锁住到拔出重插。",
           "6. 任一口过流：eFuse 独立断开该口，其他口照常工作；急停按钮切断全部 12 V，5 V 逻辑保持。"]
    for i, t in enumerate(seq): D.text(ax2, 30, 118 - i * 6.0 if i else 118, t, 2.7 if i else 3.2)
    D.title_block(ax2, "H 型模块接口", "RWC-H1-00-002", "—", 2, 2)
    finish(None, "RWC-H1-00-002_接口图", pages=[fig, fig2])

# ======================================================== 00-003 底盘图
def sheet_chassis():
    sh = world_shapes("rest", only_mods=("chassis",), skip=set()); shp = [s for *_, s in sh]
    shc = world_shapes("climb", only_mods=("chassis",), skip=set()); shpc = [s for *_, s in shc]
    VL, VF = ((1000, 0, 0), (0, 0, 1)), ((0, 1000, 0), (0, 0, 1))
    fl, ff = cam(*VL), cam(*VF)
    pl = D.project(shp, *VL, "h1_ch_left_v3"); pf = D.project(shp, *VF, "h1_ch_front_rest_v1"); pc = D.project(shpc, *VF, "h1_ch_front_climb_v6")
    fig, ax = D.sheet(); s = 0.5; G0 = 152
    lv = D.View(ax, pl, s, 129, G0); fv = D.View(ax, pf, s, 318, G0)
    Lp = lambda p: lv(*fl(p)); Fp = lambda p: fv(*ff(p))
    top = G0 + 196 * s
    D.text(ax, 129, top + 12, "左视图", 3.5, ha="center"); D.text(ax, 318, top + 12, "主视图", 3.5, ha="center")
    D.line(ax, [lv(-192, 0), lv(186, 0)]); D.line(ax, [fv(-180, 0), fv(190, 0)])
    # 左视图尺寸
    D.dim_h(ax, Lp((0, -120, 60))[0], Lp((0, 120, 60))[0], Lp((0, -120, 0))[1], Lp((0, 120, 0))[1], G0 - 9, "轴距 240")
    D.dim_v(ax, Lp((0, 0, 0))[1], Lp((0, 0, 176))[1], Lp((0, -180, 0))[0], Lp((0, -180, 176))[0], Lp((0, -180, 0))[0] - 6, "176")
    D.dim_v(ax, Lp((0, 0, 0))[1], Lp((0, 0, 120))[1], Lp((0, 180, 0))[0], Lp((0, 180, 120))[0], Lp((0, 180, 0))[0] + 6, "Φ120")
    D.dim_v(ax, G0, Lp((0, 0, 70))[1], Lp((0, 20, 0))[0], Lp((0, 20, 0))[0], Lp((0, 20, 0))[0], "70")
    D.line(ax, [Lp((0, -120, 85 - 14)), Lp((0, -120, 85 + 14))], ls=D.CENTER); D.line(ax, [Lp((0, -134, 85)), Lp((0, -106, 85))], ls=D.CENTER)
    D.leader(ax, *Lp((0, -120, 85)), Lp((0, -60, 0))[0] - 2, top + 4, "摆桥轴 Φ8", 2.6)
    D.leader(ax, *Lp((0, 128, 98)), Lp((0, 150, 0))[0], top + 4, "雷达预留座", 2.6)
    # 主视图尺寸
    D.dim_h(ax, Fp((WX, 0, 0))[0], Fp((-WX, 0, 0))[0], G0, G0, G0 - 9, f"轮距 {2 * WX:.0f}")
    D.dim_v(ax, G0, Fp((0, 0, 40))[1], Fp((110, 0, 0))[0], Fp((110, 0, 0))[0], Fp((110, 0, 0))[0], "40")
    D.dim_v(ax, G0, Fp((0, 0, 70))[1], Fp((0, 0, 0))[0] + 8, Fp((0, 0, 0))[0] + 8, Fp((0, 0, 0))[0] + 8, "70")
    D.leader(ax, *Fp((WX + 10, 0, 112)), Fp((WX, 0, 0))[0] + 22, top + 4, "TPU 轮胎 Φ120×38", 2.6)
    # 越障示意 1:4（右前轮压上 25 mm 门槛，后桥摆动）
    s4 = 0.25; cv = D.View(ax, pc, s4, 88, 72); Cp = lambda p: cv(*ff(p))
    D.text(ax, 88, 72 + 205 * s4 + 6, "越障示意（右前轮压上 25 门槛）1:4", 3.0, ha="center")
    D.line(ax, [cv(-200, 0), cv(190, 0)])
    bx0, bx1 = Cp((WX + 60, 0, 0))[0], Cp((WX - 50, 0, 0))[0]
    ax.add_patch(Rectangle((min(bx0, bx1), 72), abs(bx1 - bx0), 25 * s4, fc="none", ec="k", lw=D.THIN, hatch="////"))
    D.dim_v(ax, 72, 72 + 25 * s4, min(bx0, bx1), min(bx0, bx1), min(bx0, bx1) - 5, "25", h=2.5)
    D.text(ax, 88, 64, "右前轮在门槛上，其后的右后轮仍着地（摆桥反向摆动）", 2.3, ha="center")
    C = CALC["climb"]
    tl = ["工作原理：四轮均由舵机（轮式模式）驱动。前桥与车体固定；",
          "后桥绕纵轴 Φ8 摆动 ±6°，一侧车轮压上门槛或碎石时后桥反向",
          "摆动，四轮保持着地，驱动力不丢失。压簧 + TPU 缓冲块限位回中。",
          "轮毂由 6806 轴承套在轮舱轴台上承受轮载，舵机只传扭矩。",
          "越障（准静态，四驱）：h_max = r(1 − cos 2·arctan μ)",
          f"  μ = 0.5 / 0.6 / 0.7 → {C['step_max_mm_by_mu']['0.5']:.0f} / {C['step_max_mm_by_mu']['0.6']:.0f} / {C['step_max_mm_by_mu']['0.7']:.0f} mm；设计取 25 mm。",
          f"  μ = 0.6 时单轮需扭矩 {C['wheel_torque_need_Nm_mu06']} N·m，ST3215 额定 {C['ST3215_rated_Nm']} N·m。",
          f"适用地面（设计目标，未实测）：室内地板、门槛 ≤ 25、地毯、",
          "  人行道、草地、碎石（粒径 ≤ 20）。不上楼梯。",
          f"车速约 {CALC['case3_estop']['speed_mps']} m/s；减速度软件限制 ≤ {CALC['case3_estop']['ramp_limit_recommend']} m/s²。"]
    for i, t in enumerate(tl): D.text(ax, 140, 124 - i * 5.6, t, 2.5)
    rows = [("参数", "数值"), ("轮径 / 宽", "Φ120 / 38（TPU 95A）"), ("轮距 / 轴距", f"{2 * WX:.0f} / 240"),
            ("离地间隙", "轮舱 40 / 摆桥 46 / 车体 70"), ("后桥摆角", f"±6°（两后轮高差 {C['rocker_wheel_dz_mm']:.0f}）"), ("设计越障", "25 mm"), ("驱动", "ST3215 ×4，轮式模式")]
    table(ax, 298, 120, rows, [28, 86], rh=6.0, h=2.5)
    D.title_block(ax, "RWC-H1 底盘", "RWC-H1-00-003", "1:2", 1, 1, material="PETG / TPU")
    finish(fig, "RWC-H1-00-003_底盘图")

# ======================================================== 零件图（通用：三视图 + 中面剖视 + 轴测）
PART_DWG = [  # 零件, 代号, 名称, 比例, 剖切面(世界坐标面, 法向)
    ("chest_front", "RWC-H1-01-001", "躯干前上壳", 0.5, "x"), ("chest_back", "RWC-H1-01-002", "躯干后上壳", 0.5, "x"),
    ("belly_front", "RWC-H1-01-003", "躯干前下壳", 0.5, "x"), ("belly_back", "RWC-H1-01-004", "躯干后下壳", 0.5, "x"),
    ("bridge", "RWC-H1-01-005", "肩架", 0.5, "y"), ("head_front", "RWC-H1-02-001", "头壳（前）", 0.5, "x"),
    ("socket_shoulder", "RWC-H1-06-001", "插座（肩）", 1.0, "y"), ("plug_shoulder", "RWC-H1-06-002", "插头（肩）", 1.5, "y"),
    ("latch_plate", "RWC-H1-06-003", "锁板", 1.5, None), ("btn_shoulder", "RWC-H1-06-004", "释放钮", 2.0, "y"), ("shoulder_case", "RWC-H1-03-001", "肩座", 1.0, "y"),
    ("rear_beam", "RWC-H1-05-004", "后摆桥", 0.5, "x"), ("wheel_pod", "RWC-H1-05-005", "轮舱", 1.0, "y"), ("wheel_hub", "RWC-H1-05-006", "轮毂", 1.0, "y"),
]
def sheet_part(part, code, name, s, cut):
    sh = D.solid(part); bb = sh.bounding_box(); c = bb.center()
    look = (c.X, c.Y, c.Z)
    VF = ((c.X, c.Y + 1000, c.Z), (0, 0, 1)); VT = ((c.X, c.Y, c.Z + 1000), (0, -1, 0)); VL = ((c.X + 1000, c.Y, c.Z), (0, 0, 1))
    VI = ((c.X + 800, c.Y + 1000, c.Z + 650), (0, 0, 1))
    PJ = (lambda *a, **k: D.project_fast(*a, defl=0.04, **k)) if part != "wheel_hub" else D.project
    pf = PJ([sh], *VF, f"p_{part}_f_v2", look_at=look); pt = PJ([sh], *VT, f"p_{part}_t_v2", look_at=look)
    pl = PJ([sh], *VL, f"p_{part}_l_v2", look_at=look); pi = PJ([sh], *VI, f"p_{part}_i_v2", look_at=look)
    fig, ax = D.sheet()
    sx, sy, sz = bb.size.X, bb.size.Y, bb.size.Z
    # 布局：主视图左上，俯视图其下，左视图其右
    cxF, cyF = 30 + 12 + sx * s / 2 + 8, 292 - 18 - sz * s / 2
    cxL = cxF + sx * s / 2 + 26 + sy * s / 2
    cyT = cyF - sz * s / 2 - 22 - sy * s / 2
    hidden = part in ("latch_plate", "socket_shoulder", "plug_shoulder", "wheel_hub", "wheel_pod", "shoulder_case")
    fv = D.View(ax, pf, s, cxF, cyF, hidden=hidden); tv = D.View(ax, pt, s, cxF, cyT, hidden=hidden); lv = D.View(ax, pl, s, cxL, cyF, hidden=hidden)
    D.text(ax, cxF, cyF + sz * s / 2 + 12, "主视图", 3.2, ha="center"); D.text(ax, cxL, cyF + sz * s / 2 + 12, "左视图", 3.2, ha="center")
    D.dim_h(ax, cxF - sx * s / 2, cxF + sx * s / 2, cyT - sy * s / 2, cyT - sy * s / 2, cyT - sy * s / 2 - 6, f"{sx:.1f}")
    D.dim_v(ax, cyF - sz * s / 2, cyF + sz * s / 2, cxF - sx * s / 2, cxF - sx * s / 2, cxF - sx * s / 2 - 7, f"{sz:.1f}")
    D.dim_h(ax, cxL - sy * s / 2, cxL + sy * s / 2, cyF + sz * s / 2, cyF + sz * s / 2, cyF + sz * s / 2 + 4.5, f"{sy:.1f}")
    D.dim_v(ax, cyT - sy * s / 2, cyT + sy * s / 2, cxF + sx * s / 2, cxF + sx * s / 2, cxF + sx * s / 2 + 13, f"{sy:.1f}")
    D.text(ax, cxF + sx * s / 2 + 18, cyT + sy * s / 2 + 3, "俯视图", 3.2)
    for v_, cx_, cy_ in ((fv, cxF, cyF), (lv, cxL, cyF), (tv, cxF, cyT)):
        pass
    # 剖视（过包围盒中心）
    if cut:
        if cut == "x":
            pln = Plane(origin=(c.X, c.Y, c.Z), x_dir=(0, 1, 0), z_dir=(1, 0, 0)); Vs = VL
        else:
            pln = Plane(origin=(c.X, c.Y, c.Z), x_dir=(1, 0, 0), z_dir=(0, 1, 0)); Vs = VF
        fsec = cam(*Vs, look=look)
        secs = section([(part, sh)], pln, fsec)
        w_ = sy if cut == "x" else sx
        cxS = min(cxL + sy * s / 2 + 24 + w_ * s / 2, 400 - w_ * s / 2); cyS = cyF
        if cxS + w_ * s / 2 > 410 or cyS - sz * s / 2 < 135: cxS, cyS = cxL, cyT
        sv = D.View(ax, None, s, cxS, cyS)
        draw_sec(ax, sv, secs)
        D.text(ax, cxS, cyS + sz * s / 2 + 12, "A—A", 3.2, ha="center")
        if cut == "x":
            for yy in (cyF + sz * s / 2 + 3, cyF - sz * s / 2 - 3):
                D.line(ax, [(cxF, yy - 2.5), (cxF, yy + 2.5)], lw=D.THICK * 1.4); D.text(ax, cxF + 1.5, yy - 1, "A", 3.2)
        else:
            for yy in (cxF - sx * s / 2 - 3, cxF + sx * s / 2 + 3):
                D.line(ax, [(yy - 2.5, cyT), (yy + 2.5, cyT)], lw=D.THICK * 1.4); D.text(ax, yy - 1, cyT + 1.5, "A", 3.2)
    iu0, iu1, iv0, iv1 = D.extents(pi); si = min(70 / (iu1 - iu0), 55 / (iv1 - iv0))
    D.View(ax, pi, si, 372 - (iu0 + iu1) / 2 * si, 98 - (iv0 + iv1) / 2 * si)
    d = META["parts"][part]
    mass = ""
    try:
        import csv
        for r in csv.DictReader(open(os.path.join(HERE, "print-estimates.csv"))):
            if r["part"] == part: mass = f"{float(r['net_g']):.0f} g"
    except Exception: pass
    if part == "latch_plate": mass = f"{d['volume_cm3'] * 7.93:.0f} g"
    mat = "304 不锈钢 2" if part == "latch_plate" else ("TPU 95A" if part == "tire" else "PETG")
    req = (["1. 2 mm 304 不锈钢激光切割，去毛刺。", "2. 朝对接面一侧的孔沿倒角 C0.3（导入）；", "    背面孔沿是承力棱，只去毛刺、不倒角。", "3. 锁止圆弧 R21.8 与释放圆 R23.5 轮廓度 0.05。", "4. 舌片端粘接释放钮帽（PETG）。"]
           if part == "latch_plate" else
           ["1. FDM 打印，0.4 喷嘴、0.2 层高；按 stl/ 内打印朝向摆放。", "2. 未注尺寸公差按 GB/T 1804-c；配合孔先打印后铰/扩。",
            "3. 热熔螺母孔（如有）Φ4.0（M3），装入后与表面齐平。", "4. 外观面打磨至无明显层纹台阶，不允许缺料、拉丝。"])
    if part.startswith("socket_") and part != "socket_cap":
        req += [f"5. 上限位台阶内孔 Φ{2 * I['lip_r']:g}，口板腔 Φ{2 * I['cav_r']:g}；", f"    台阶底面在口板插合位置上方 {I['lip_gap']:.1f}（首件必量）。"]
    if part.startswith("plug_"):
        lc = CALC["magnet_contact"]["latch_cam"]
        req += [f"5. 导入倒角 1.5×45°；焊盘板座孔 Φ{2 * lc['seat_bore_r']:g}，", f"    座外沿壁最薄 {lc['seat_lip_min_mm']:g}（首件看是否打满）。",
                "6. 【暂勿打印】走线腔在法兰一侧还封着 1 mm 隔膜，待打通；",
                "    改完前首件用台架版插头 RWC-B1-02-003（腔已打通）。"]
    req.append("本图为设计稿，尺寸以三维模型为准，未试制。")
    notes(ax, 238, 132, "技术要求", req, h=2.5, dy=4.4)
    D.title_block(ax, name, code, f"{s:g}:1" if s >= 1 else f"1:{1 / s:g}", 1, 1, material=mat, weight=mass)
    finish(fig, f"{code}_{name}")

if __name__ == "__main__":
    which = sys.argv[1:] or ["asm", "explode", "iface", "chassis", "parts"]
    if "asm" in which: sheet_asm()
    if "explode" in which: sheet_explode()
    if "iface" in which: sheet_iface()
    if "chassis" in which: sheet_chassis()
    if "parts" in which:
        for row in PART_DWG: sheet_part(*row)
