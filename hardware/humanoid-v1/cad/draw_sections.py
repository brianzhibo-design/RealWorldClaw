"""RWC-H1 模块内部结构剖视图（A3，GB 风格）。剖面与剖切面后方的可见轮廓都由三维模型生成；螺钉、热熔螺母、轴承按 fasteners_h1.py 的实际位置画出。
    python draw_sections.py [head torso arm grip chassis]   -> ../drawings/RWC-H1-10-0xx_*.pdf/.svg，自查图 build/check/
外购件（舵机、电路板、电池、摄像头、屏、喇叭）按“不剖”处理：画外形、浅灰填充；打印件为塑料剖面网格线；金属件为 45° 剖面线。
"""
import math, os, sys
import numpy as np
from shapely.geometry import Polygon as SPoly, box as sbox
from shapely import affinity
from matplotlib.collections import LineCollection
from matplotlib.patches import Polygon as MPolygon
import draw_h1 as H
from draw_h1 import D, META, cam, section, table, notes, finish, world_shapes
from build123d import Plane, Pos, Box
import fasteners_h1 as FH

YB, ZL = H.YB, H.ZL
METAL = {"rail", "latch_plate", "rods", "pivot_shaft", "pivot_bearings", "mags_a", "mags_b", "pogo", "dowels", "stops", "latch_springs", "dampers", "torso_hw"}
BUY_KINDS = ("buy", "pcb", "demo")

def kind_of(part):
    if part in METAL: return "metal"
    k = META["parts"].get(part, {}).get("kind", "print")
    return "buy" if k in BUY_KINDS else "plastic"

def spread(vals, lo, hi, gap):
    """把一列标注的纵坐标排开（保持顺序、最小间距 gap、限制在 [lo, hi]）。vals: [(key, y)]"""
    vals = sorted(vals, key=lambda q: -q[1]); ys = [min(hi, max(lo, v[1])) for v in vals]
    for _ in range(300):
        moved = False
        for i in range(1, len(ys)):
            if ys[i - 1] - ys[i] < gap:
                d = (gap - (ys[i - 1] - ys[i])) / 2 + 1e-3; ys[i - 1] += d; ys[i] -= d; moved = True
        ys = [min(hi - gap * i, max(lo + gap * (len(ys) - 1 - i), y)) for i, y in enumerate(ys)]
        if not moved: break
    return [(v[0], v[1], y) for v, y in zip(vals, ys)]

def hw_profile(kind, d, L, D_):
    """螺钉/螺母/热熔螺母/铜柱/轴承在含轴线平面上的剖面外形（局部 (轴向 t, 径向 r) 多边形列表）。"""
    if kind in ("shcs", "bhcs", "pan"):
        dk, k = {"shcs": (1.5 * d + 0.9, d), "bhcs": (1.9 * d, 0.55 * d), "pan": (2.0 * d, 0.7 * d)}[kind]
        return [[(-k, -dk / 2), (0, -dk / 2), (0, -d / 2), (L, -d / 2), (L, d / 2), (0, d / 2), (0, dk / 2), (-k, dk / 2)]]
    if kind == "csk":
        return [[(0, -d), (0.6 * d, -d / 2), (L, -d / 2), (L, d / 2), (0.6 * d, d / 2), (0, d)]]
    if kind == "insert":
        return [[(0, -2.1), (L, -2.1), (L, -d / 2), (0, -d / 2)], [(0, d / 2), (L, d / 2), (L, 2.1), (0, 2.1)]]
    if kind == "nut":
        a = {3: 2.75, 5: 4.0}[d]; return [[(0, -a), (L, -a), (L, -d / 2), (0, -d / 2)], [(0, d / 2), (L, d / 2), (L, a), (0, a)]]
    if kind == "standoff":
        a = {2.5: 2.5, 3: 2.75}[d]; return [[(0, -a), (L, -a), (L, -d / 2 + 0.2), (0, -d / 2 + 0.2)], [(0, d / 2 - 0.2), (L, d / 2 - 0.2), (L, a), (0, a)]]
    if kind == "bearing":
        return [[(0, -D_ / 2), (L, -D_ / 2), (L, -d / 2), (0, -d / 2)], [(0, d / 2), (L, d / 2), (L, D_ / 2), (0, D_ / 2)]]
    return []

def hatch_z(ax, pg, kind, spacing, phase):
    n0, c0 = len(ax.lines), len(ax.collections)
    if kind == "buy":
        for g_ in (pg.geoms if hasattr(pg, "geoms") else [pg]):
            if g_.geom_type != "Polygon": continue
            ax.add_patch(MPolygon(np.array(g_.exterior.coords), closed=True, fc="0.86", ec="k", lw=D.THICK, zorder=3))
            for r in g_.interiors: ax.add_patch(MPolygon(np.array(r.coords), closed=True, fc="w", ec="k", lw=D.THIN, zorder=3.1))
        return
    for g_ in (pg.geoms if hasattr(pg, "geoms") else [pg]):
        if g_.geom_type != "Polygon": continue
        ax.add_patch(MPolygon(np.array(g_.exterior.coords), closed=True, fc="w", ec="none", zorder=2.5))
        for r in g_.interiors: pass
    D.hatch(ax, pg, "metal" if kind == "metal" else "plastic", spacing=spacing, phase=phase)
    for a in ax.lines[n0:]: a.set_zorder(4)
    for c in ax.collections[c0:]: c.set_zorder(4)

def sec_view(ax, insts, pose, origin, n, up, s, area, key, extra_hw=True):
    """一个剖视图：返回 (视图映射 f(p3)->图纸坐标, 每个实例的剖面代表点 {inst: (x,y)}, 剖面上的紧固件 [(组号, x, y)])。"""
    origin = np.array(origin, float); n = np.array(n, float); n /= np.linalg.norm(n)
    eye = tuple(origin + n * 1000); f2 = cam(eye, up, look=origin)
    shp = [(i, p, sh) for i, p, mod, sh in world_shapes(pose, skip={"torso_hw"}) if i in insts]
    r = np.cross(np.array(up, float) - np.dot(up, n) * n, n); r /= np.linalg.norm(r)
    pln = Plane(origin=tuple(origin), x_dir=tuple(r), z_dir=tuple(n))
    far = pln * Pos(0, 0, -1500) * Box(6000, 6000, 3000)
    cut = []
    for i, p, sh in shp:
        try:
            c = sh & far
            if c.volume > 1e-3: cut.append(c)
        except Exception: pass
    try:
        proj = D.project_fast(cut, eye, up, key, look_at=tuple(origin), defl=0.08)
    except Exception:
        proj = {"vis": [], "hid": []}
        for j, c in enumerate(cut):
            try:
                q = D.project_fast([c], eye, up, f"{key}_{j}", look_at=tuple(origin), defl=0.08)
            except Exception:
                try: q = D.project_fast([c], eye, up, f"{key}_{j}b", look_at=tuple(origin), defl=0.2)
                except Exception: continue
            proj["vis"] += q["vis"]; proj["hid"] += q["hid"]
    secs = section([(i, sh) for i, p, sh in shp], pln, f2)
    part_of = {i: p for i, p, _ in shp}
    # 视图定位：以剖面 + 投影的范围居中到 area
    u0, u1, v0, v1 = D.extents(proj)
    x0, x1, y0, y1 = area
    ox = (x0 + x1) / 2 - (u0 + u1) / 2 * s; oy = (y0 + y1) / 2 - (v0 + v1) / 2 * s
    T = lambda uv: (ox + uv[0] * s, oy + uv[1] * s)
    ax.add_collection(LineCollection([np.column_stack([ox + q[:, 0] * s, oy + q[:, 1] * s]) for q in proj["vis"]], colors="k", linewidths=D.THIN * 1.4, zorder=1))
    rep = {}
    for k, (i, pg) in enumerate(secs):
        pgw = affinity.translate(affinity.scale(pg, s, s, origin=(0, 0)), ox, oy)
        kd = kind_of(part_of[i]); hatch_z(ax, pgw, kd, (1.1, 1.5, 1.9)[k % 3], k * 0.4)
        big = max(pgw.geoms, key=lambda q: q.area) if hasattr(pgw, "geoms") else pgw
        if i not in rep or big.area > rep[i][1]: rep[i] = (big.representative_point().coords[0], big.area)
    rep = {i: v[0] for i, v in rep.items()}
    hw_in = []; hw_all = []
    if extra_hw:
        for gid, a, kind, d, L, W, mod, D_ in FH.world_hw(pose):
            if a not in insts: continue
            W = np.array(W); o = W[:3, 3]; ax_ = W[:3, 2]
            hw_all.append((gid, *T(f2(o + ax_ * L / 2)), float(np.dot(o - origin, n))))
            dist = abs(np.dot(o - origin, n)); par = abs(np.dot(ax_, n))
            if par < 0.15 and dist < max(d, D_ or 0) / 2 + 0.3:
                rad = np.cross(n, ax_); rad /= np.linalg.norm(rad)
                for poly in hw_profile(kind, d, L, D_):
                    pts = [T(f2(o + ax_ * t + rad * rr)) for t, rr in poly]
                    pgw = SPoly(pts).buffer(0)
                    hatch_z(ax, pgw, "metal", 0.7, 0)
                c = T(f2(o + ax_ * (L * 0.55 if kind not in ("bearing",) else L / 2) + (rad * ((D_ or d) * 0.3) if kind == "bearing" else 0)))
                hw_in.append((gid, c[0], c[1]))
            elif par > 0.85 and np.dot(o - origin, n) < 0 and dist < 120:          # 轴线朝向观察者、在剖切面后方：画头部圆（细线）
                c = T(f2(o)); rr = (1.5 * d + 0.9) / 2 * s if kind in ("shcs", "bhcs", "pan", "csk") else (D_ or 4.2) / 2 * s
                if kind in ("shcs", "bhcs", "pan", "csk", "bearing"):
                    from matplotlib.patches import Circle
                    ax.add_patch(Circle(c, rr, fc="none", ec="k", lw=D.THIN, zorder=1.5))
                    hw_in.append((gid, c[0], c[1]))
    f3 = lambda p: T(f2(p))
    return f3, rep, hw_in, part_of, hw_all

def com_of(pose, inst):
    for i, p, m, mod, ex in META["instances"][pose]:
        if i == inst:
            return (np.array(m) @ np.array(META["parts"][p]["com"] + [1.0]))[:3]

def sheet_sec(code, title, pose, mods, cut, items, s, notes_lines, sheet_no=1, sheets=1, area=(52, 205, 18, 282)):
    """items: [(锚点, 名称, 规格, 数量, 固定方式)]；锚点 = 实例名 / "hw:组号" / (x,y,z) 世界点。"""
    origin, n, up, label = cut
    fig, ax = D.sheet()
    insts = {i for i, p, m, mod, ex in META["instances"][pose] if mod in mods}
    f3, rep, hw_in, part_of, hw_all = sec_view(ax, insts, pose, origin, n, up, s, area, f"sec_{code}_{pose}_v2")
    xm = (area[0] + area[1]) / 2
    D.text(ax, xm, 286.5, f"{label}（{('1:%g' % (1 / s)) if s < 1 else ('%g:1' % s)}）", 3.5, ha="center")
    anchors = []
    for k, (a, *_rest) in enumerate(items, 1):
        if isinstance(a, str) and a.startswith("hw:"):
            gid = a[3:]; c = [(x, y) for g_, x, y in hw_in if g_ == gid]
            if not c:
                bk = sorted([(-dp, x, y) for g_, x, y, dp in hw_all if g_ == gid and dp <= 0.5])
                if not bk: continue
                c = [(bk[0][1], bk[0][2])]
            pt = min(c, key=lambda q: abs(q[0] - xm))
        elif isinstance(a, str):
            if a in rep: pt = rep[a]
            else:
                cc = com_of(pose, a)
                if cc is None: continue
                pt = f3(cc)
        else:
            pt = f3(a)
        anchors.append((k, pt))
    L_ = [(k, p) for k, p in anchors if p[0] < xm]; R_ = [(k, p) for k, p in anchors if p[0] >= xm]
    for grp, xt in ((L_, area[0] - 18), (R_, area[1] + 12)):
        for k, _y, ty in spread([(k, p[1]) for k, p in grp], 16, 280, 6.4):
            px = dict(grp)[k]
            D.balloon(ax, px[0], px[1], xt, ty, k, h=3.2)
    rows = [("序号", "名称", "规格", "数量", "固定方式")] + [(k, nm, sp, q, fx) for k, (a, nm, sp, q, fx) in enumerate(items, 1)]
    yb = table(ax, 236, 286, rows, [8, 34, 42, 9, 84], rh=5.6, h=2.5)
    notes(ax, 238, min(yb - 7, 118), "说明", notes_lines, h=2.3, dy=4.0)
    D.title_block(ax, title, code, ("1:%g" % (1 / s)) if s < 1 else ("%g:1" % s), sheet_no, sheets)
    finish(fig, f"{code}_{title}")

COMMON = ["1. 剖面与剖切面后方轮廓由三维模型生成；螺钉、热熔螺母、铜柱、轴承按装配位置画出。",
          "2. 外购件（舵机、电路板、电池、摄像头、屏、喇叭）按不剖绘制，灰色填充。",
          "3. 剖切面后方、轴线朝向读者的螺钉画头部圆（细实线）。",
          "4. 规格与数量见物料清单“五金明细”；“待补”孔位按实物补，见设计说明。",
          "5. 设计稿，未试制、未实测。"]

def head():
    p = "zero"; Z = lambda z: z + ZL
    it = [("plug_neck", "颈口插头", "PETG", 1, "4×M3×10 沉头拧入颈座热熔螺母（F01）"),
          ("pcb_b_neck", "B 面焊盘板", "2 层沉金 Φ41.6", 1, "嵌入插头焊盘板座，AB 胶"),
          ("mags_b_neck", "磁铁（B 面）", "Φ6×5 N42", 4, "压入插头磁铁孔 + AB 胶"),
          ("hw:F01i", "热熔铜螺母", "M3×5×Φ4.2", 4, "烙铁压入颈座 Φ4.0 孔"),
          ("neck_base", "颈座", "PETG", 1, "由插头螺钉固定在插头法兰上"),
          ("S7", "偏航舵机 S7", "ST3215", 1, "装入颈座舵机腔，底部 2×M2×8 自攻（待补孔）"),
          ("hw:F06", "舵盘螺钉", "M2×8 内六角", 8, "穿连杆拧入舵盘，螺纹胶 243"),
          ("neck_yoke", "颈轭架", "PETG", 1, "S7 舵盘 4×M2×8"),
          ("S8", "俯仰舵机 S8", "ST3215", 1, "装入轭架腔，底部 2×M2×8 自攻（待补孔）"),
          ("head_frame", "头部骨架", "PETG", 1, "S8 舵盘 4×M2×8；对侧装 6800 轴承"),
          ("hw:B01", "轴承", "6800ZZ 10×19×5", 1, "压入骨架轴承座，套轭架 Φ9.9 轴台"),
          ("head_camera", "头部摄像头", "OV2710 38×38", 1, "4×M2×5 自攻拧入前壳摄像头柱（待补孔）"),
          ("head_display", "屏", "ESP32-S3-Touch-LCD-2.8", 1, "屏座板 4×M2×5 + 尼龙柱（待补孔）"),
          ("head_board", "头部板（USB 集线 + 声卡 + 麦克风）", "50×40", 1, "4×M2×5 自攻拧入后壳板柱（待补孔）"),
          ("head_front", "头壳（前）", "PETG", 1, "3×M2.5×8 自攻拧入骨架（待补孔）"),
          ("head_back", "头壳（后）", "PETG", 1, "3×M2.5×8 自攻拧入骨架（待补孔）"),
          ("face_plate", "面罩", "茶色亚克力 2", 1, "VHB 0.8 双面胶贴入面板凹槽")]
    sheet_sec("RWC-H1-10-001", "头部内部结构", p, ("head",), ((0, YB, 560), (1, 0, 0), (0, 0, 1), "A—A 剖视（过中面 x=0，从右侧看，前方朝右）"), it, 1.0,
              COMMON + ["6. 麦克风在头部板（声卡）上，左耳 2 个 Φ1.8 拾音孔，见 B—B。"], 1, 2)
    it2 = [("neck_base", "颈座", "PETG", 1, "见 A—A"), ("S7", "偏航舵机 S7", "ST3215", 1, "见 A—A"),
           ("neck_yoke", "颈轭架", "PETG", 1, "S7 舵盘 4×M2×8"), ("S8", "俯仰舵机 S8", "ST3215", 1, "轴向 +X，舵盘贴骨架右侧板"),
           ("S8_horn", "舵盘", "舵机原配", 1, "4×M2×8 拧入骨架右侧板"), ("hw:B01", "轴承", "6800ZZ", 1, "左侧板轴承座；俯仰轴两端支承"),
           ("head_frame", "头部骨架", "PETG", 1, "左右侧板 + 顶梁 + 屏座板"), ("speaker", "喇叭", "Φ40", 1, "右耳；压圈压住喇叭边"),
           ((-HDX, YB - 5, Z(598)), "拾音孔（左耳）", "2×Φ1.8", 2, "对准头部板麦克风，硅胶导声管"),
           ("head_display", "屏", "2.8 寸", 1, "见 A—A"), ("head_front", "头壳（前）", "PETG", 1, "见 A—A"), ("head_back", "头壳（后）", "PETG", 1, "见 A—A"),
           ("plug_neck", "颈口插头", "PETG", 1, "见 A—A")]
    sheet_sec("RWC-H1-10-002", "头部内部结构", p, ("head",), ((0, YB + 1, 560), (0, 1, 0), (0, 0, 1), "B—B 剖视（过俯仰轴，从前方看）"), it2, 1.0, COMMON, 2, 2)
HDX = 74.0

def torso():
    p = "rest"; Z = lambda z: z + ZL
    it = [("socket_neck", "颈口插座", "PETG", 1, "4×M3×12 从肩架顶板下方拧入插座热熔螺母（F03）"),
          ("bridge", "肩架", "PETG 100%", 1, "M5×20 半圆头拧入两根型材上端"),
          ("carry_handle", "提手", "PETG", 1, "2×M3×25 穿肩架顶板，下面尼龙螺母"),
          ("chest_front", "前上壳", "PETG", 1, "与后上壳 4×M3×12（后壳沉孔 → 前壳热熔螺母）"),
          ("chest_back", "后上壳", "PETG", 1, "见上；急停、电源键装在后上壳"),
          ("estop", "急停按钮", "22 mm 自锁", 1, "M22 面板螺母从壳内拧紧"),
          ("light_strip", "胸前灯带导光条", "乳白 PC", 1, "卡入胸前槽，灯条 3M 背胶贴背面"),
          ("pi5", "树莓派 5", "85×56 + 主动散热器", 1, "4×M2.5×25 铜柱立在电子架前面"),
          ("board_frame", "电子架", "PETG 3", 1, "4×M5×10 + T 型螺母挂在两根型材上"),
          ("core_board", "核心板 H 版", "100×90 4 层", 1, "4×M3×25 铜柱立在电子架背面"),
          ("belly_front", "前下壳", "PETG", 1, "4×M3×12 连后下壳；底部 2×M3×10 向上拧入腰座"),
          ("belly_back", "后下壳", "PETG", 1, "底部 2×M3×10 向上拧入腰座热熔螺母"),
          ("battery", "电池组", "3S2P 18650 11.1 V 5 Ah", 1, "EVA 垫 + 20 mm 魔术贴绑带穿腰座槽"),
          ("battery_door", "电池门", "PETG", 1, "两侧卡扣，下沿指扣"),
          ("power_board", "电源板", "90×46", 1, "4×M3 公母铜柱拧入腰座热熔螺母"),
          ("waist_base", "腰座", "PETG", 1, "M5×16 拧入型材下端"),
          ("socket_waist", "腰口插座", "PETG", 1, "4×M3×14 从腰座上方拧入插座热熔螺母（F04）"),
          ("pcb_a_waist", "A 面口板（15 顶针）", "4 层 2 oz 沉金", 1, "浮动：2 导柱 ±0.4、2 压簧；4 铜柱定高"),
          ("charge_port", "充电座", "DC5521", 1, "M8 螺母从壳内拧紧")]
    sheet_sec("RWC-H1-10-003", "躯干内部结构", p, ("torso",), ((0, YB, 300), (1, 0, 0), (0, 0, 1), "A—A 剖视（过中面 x=0，从右侧看，前方朝右）"), it, 1 / 1.5, COMMON, 1, 2,
              area=(52, 205, 14, 282))
    it2 = [("socket_sr", "右肩口插座", "PETG", 1, "4×M3×12 从肩架侧板内侧拧入（F03）"), ("socket_sl", "左肩口插座", "PETG", 1, "同上"),
           ("hw:F03", "插座螺钉", "M3×12 内六角", 12, "颈、左肩、右肩各 4"), ("hw:F03i", "热熔铜螺母", "M3×5×Φ4.2", 16, "插座背面"),
           ("latch_plate_sr", "锁板", "304 不锈钢 2", 1, "在插座滑槽内滑动，2 只压簧复位"),
           ("bridge", "肩架", "PETG 100%", 1, "受力路径：插座 → 肩架 → 型材 → 腰座"),
           ("hw:F11", "型材上端螺钉", "M5×20 半圆头", 2, "型材端部攻 M5"),
           ("rail_r", "铝型材", "2020 × 167", 2, "上下端 M5 螺钉"), ("hw:F13", "电子架螺钉", "M5×10 + T 型螺母", 4, "T 型螺母滑入型材槽"),
           ("board_frame", "电子架", "PETG 3", 1, "前装树莓派，后装核心板"),
           ("hw:F12", "型材下端螺钉", "M5×16 半圆头", 2, "从腰座下面拧入"),
           ("waist_base", "腰座", "PETG", 1, "电池托 + 电源板座 + 腰口插座背板"), ("power_board", "电源板", "90×46", 1, "4×M3 铜柱"),
           ("socket_waist", "腰口插座", "PETG", 1, "4×M3×14"), ("chest_front", "前上壳", "PETG", 1, "见 A—A"), ("belly_front", "前下壳", "PETG", 1, "见 A—A")]
    sheet_sec("RWC-H1-10-004", "躯干内部结构", p, ("torso",), ((0, YB + 18, 300), (0, 1, 0), (0, 0, 1), "B—B 剖视（过型材中心 y=18，从前方看）"), it2, 1 / 2.0, COMMON, 2, 2)

def arm():
    p = "zero"
    it = [("plug_sr", "肩口插头", "PETG", 1, "4×M3×10 沉头拧入肩座热熔螺母"), ("shoulder_case_r", "肩座", "PETG", 1, "内装 S1 与臂板"),
          ("arm_board_r", "臂板", "30×56", 1, "2×M2×5 自攻（待补孔）"), ("S1_r", "肩俯仰 S1", "STS3250 50 kg·cm", 1, "肩座舵机腔，2×M2×8 自攻（待补孔）"),
          ("hw:F06", "舵盘螺钉", "M2×8 内六角", 20, "每个关节 4 颗，螺纹胶 243"),
          ("shoulder_yoke_r", "肩关节轭架", "PETG", 1, "S1 舵盘 4×M2×8"), ("S2_r", "肩侧摆 S2", "ST3215", 1, "轭架腔内"),
          ("upper_arm_r", "上臂", "PETG", 1, "S2 舵盘 4×M2×8；对侧 6800"), ("hw:B01", "轴承", "6800ZZ", 3, "肩侧摆、肘、腕俯仰对侧各 1，压入座孔"),
          ("S3_r", "肘 S3", "ST3215", 1, "上臂腔内"), ("forearm_r", "前臂", "PETG", 1, "S3 舵盘 4×M2×8；内侧 6800"),
          ("grip_sleeve_r", "示教握持套", "TPU 95A", 1, "撑开套入，无螺钉"), ("teach_button_r", "示教键", "6×6 轻触开关", 1, "开关小板 2×M2×5"),
          ("S4_r", "腕俯仰 S4", "ST3215", 1, "前臂腔内"), ("wrist_r", "腕部", "PETG", 1, "S4 舵盘 4×M2×8；内侧 6800"),
          ("S5_r", "腕转 S5", "ST3215", 1, "腕部腔内，轴向下"), ("wrist_flange_r", "腕法兰", "PETG", 1, "S5 舵盘 4×M2×8"),
          ("wrist_camera_r", "腕部摄像头", "OV2735 25×25", 1, "2×M2×5 自攻（待补孔）"),
          ("socket_wr", "腕口插座", "PETG", 1, "4×M3×30 从对接面沉孔拧入腕法兰热熔螺母"), ("hw:F05", "插座螺钉", "M3×30 内六角", 4, "见上")]
    sheet_sec("RWC-H1-10-005", "手臂内部结构", p, ("arm_r",), ((176, YB, 280), (0, 1, 0), (0, 0, 1), "A—A 剖视（右臂零位，过舵机轴线平面 y=0，从前方看）"), it, 1 / 1.5, COMMON + ["6. 左臂与右臂镜像，零件通用（肩座 Z 向对称，绕 Y 转 180° 装）。"])

def grip():
    p = "zero"
    R = H.h1.np.eye(3)
    for i, pp, m, mod, ex in META["instances"][p]:
        if i == "plug_wr": M = np.array(m); U, _, Vt = np.linalg.svd(M[:3, :3]); R = U @ Vt; O = M[:3, 3]
    Wp = lambda q: tuple(O + R @ np.array(q, float))
    it = [("plug_wr", "腕口插头", "PETG", 1, "4×M3×10 沉头拧入夹爪壳体热熔螺母"), ("gripper_body_r", "夹爪壳体", "PETG", 1, ""),
          ("S6_r", "夹爪舵机 S6", "ST3215", 1, "壳体内，2×M2×8 自攻（待补孔）"), ("pinion_g_r", "小齿轮 m1 z20", "PETG / POM", 1, "4×M2×8 拧在 S6 舵盘上"),
          ("carriage_a_r", "滑块 A（带齿条）", "PETG", 1, "2 只铜套 Φ4×Φ7×6 压入，套在两根光轴上"), ("carriage_b_r", "滑块 B（带齿条）", "PETG", 1, "同上，与 A 反向运动"),
          ("rods_r", "光轴", "Φ4×85 不锈钢", 2, "两端压入壳体孔，侧盖挡住"),
          ("finger_a_r", "手指 A（力传感）", "PETG", 1, "2×M3×8 拧到滑块 A"), ("load_cell_r", "称重梁", "1 kg 平行梁", 1, "根部 2×M3 进手指 A，远端 2×M3 进指尖"),
          ("fingertip_a_r", "指尖 A", "PETG", 1, "装在称重梁远端"), ("finger_b_r", "手指 B", "PETG", 1, "2×M3×8 拧到滑块 B"),
          ("pad_a_r", "指垫", "TPU 95A", 2, "CA 胶"), ("gripper_pcb_r", "夹爪板（NAU7802）", "52×32", 1, "2×M2×5 自攻（待补孔）"),
          ("gripper_cover_r", "侧盖", "PETG", 1, "4×M2×6 自攻（待补孔）")]
    sheet_sec("RWC-H1-10-006", "夹爪内部结构", p, ("grip_r",), (Wp((0, 21.0, 30)), tuple(R @ np.array((0, 1.0, 0))), tuple(R @ np.array((0, 0, -1.0))),
              "A—A 剖视（过齿轮齿条平面 y=21，从背面看，手指朝下）"), it, 1.0, COMMON, 1, 1)

def chassis():
    p = "rest"
    it = [("plug_waist", "腰口插头", "PETG", 1, "4×M3×10 沉头穿腰座顶板，下面尼龙螺母"), ("waist_riser", "腰座（胯部）", "PETG", 1, "4×M3×10 从车体内向上拧入腰座耳热熔螺母"),
          ("base_body", "车体", "PETG", 1, ""), ("chassis_board", "底盘板", "80×60", 1, "4×M3×6 铜柱立在底板上"),
          ("base_bottom", "底板", "PETG 2.5", 1, "4×M3×10 拧入车体螺钉柱热熔螺母"),
          ("front_beam", "前桥", "PETG", 1, "4×M3×10 从车体内拧，螺母在前桥槽内"), ("lidar_cover", "雷达预留盖", "PETG", 1, "4×M2.5×6 自攻"),
          ("rear_beam", "后摆桥", "PETG", 1, "绕 Φ8 轴摆动 ±6°"), ("pivot_shaft", "摆桥轴", "Φ8×42", 1, "两端 M3×8 + 大垫片限位"),
          ("pivot_bearings", "轴承", "608ZZ", 2, "压入车体后部轴承座"), ("dampers", "减震弹簧 + TPU 块", "Φ10×14", 2, "摆桥座与车体限位座之间"),
          ("pod_fr", "轮舱", "PETG", 4, "4×M3×12 从桥侧板内面拧入轮舱热熔螺母"), ("WS_fr", "轮舵机", "ST3215 轮式模式", 4, "从轮舱内侧装入，2×M2×8 自攻"),
          ("hub_fr", "轮毂", "PETG", 4, "4×M2×12 拧入舵盘；6806 套在轮舱轴台"), ("tire_fr", "轮胎", "TPU 95A Φ120×38", 4, "撑入轮辋两挡边之间")]
    sheet_sec("RWC-H1-10-007", "底盘内部结构", p, ("chassis",), ((0, 0, 90), (1, 0, 0), (0, 0, 1), "A—A 剖视（过中面 x=0，从右侧看，前方朝右）"), it, 1 / 2.0, COMMON, 1, 2)
    it2 = [("pod_fr", "轮舱", "PETG", 4, "4×M3×12 + 热熔螺母"), ("hw:F20", "轮舱螺钉", "M3×12 内六角", 16, "桥侧板内面拧入"),
           ("WS_fr", "轮舵机", "ST3215", 4, "舵机顶面贴轮舱外壁"), ("WS_horn_fr", "舵盘", "舵机原配", 4, "只传扭矩"),
           ("hub_fr", "轮毂", "PETG", 4, "中心芯插入轴台孔贴舵盘"), ("hw:B02", "轴承", "6806ZZ 30×42×7", 4, "外圈压入轮毂，内圈套轮舱 Φ30 轴台：承受轮载"),
           ("hw:F07", "轮毂螺钉", "M2×12 内六角", 16, "拧入舵盘，螺纹胶 243"), ("tire_fr", "轮胎", "TPU 95A", 4, "人字花纹"),
           ("front_beam", "前桥", "PETG", 1, "两侧板夹住轮舱"), ("base_body", "车体", "PETG", 1, ""), ("waist_riser", "腰座（胯部）", "PETG", 1, "")]
    sheet_sec("RWC-H1-10-008", "底盘内部结构", p, ("chassis",), ((0, 120, 60), (0, 1, 0), (0, 0, 1), "B—B 剖视（过前轮轴线 y=120，从前方看）"), it2, 1 / 2.0, COMMON, 2, 2)

if __name__ == "__main__":
    which = sys.argv[1:] or ["head", "torso", "arm", "grip", "chassis"]
    for w in which: globals()[w]()
