# 由 hardware/claw-1/cad/drawlib.py 复制（未改动原文件）；仅改缓存与字体路径。
"""工程图绘制库（matplotlib 矢量输出，A3 横向，单位 mm）。视图由 build123d 的消隐投影生成，不是手画。
依据: 第一角投影 GB/T 4458.1; 图线 GB/T 4457.4(粗 0.5 / 细 0.25); 尺寸 GB/T 4458.4; 标题栏 GB/T 10609.1; 明细栏 GB/T 10609.2; 剖面符号 GB/T 4457.5。
字体: macOS 没有自带仿宋体, 用宋体(Songti SC)代替。"""
import os, pickle, math, hashlib
import numpy as np
import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["pdf.fonttype"] = 42; matplotlib.rcParams["svg.fonttype"] = "path"
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Polygon as MPoly, PathPatch, Circle as MCircle
from matplotlib.path import Path
from build123d import *

HERE = os.path.dirname(os.path.abspath(__file__))
BREP = os.path.join(HERE, "build", "brep"); CACHE = os.path.join(HERE, "build", "proj"); os.makedirs(CACHE, exist_ok=True)
_ttf = os.path.join(HERE, "build", "fonts", "songti.ttf")
if not os.path.exists(_ttf):
    from fontTools.ttLib import TTCollection
    os.makedirs(os.path.dirname(_ttf), exist_ok=True)
    tc = TTCollection("/System/Library/Fonts/Supplemental/Songti.ttc")
    [f for f in tc.fonts if f["name"].getDebugName(4) == "Songti SC Regular"][0].save(_ttf)
FONT = FontProperties(fname=_ttf)
PT = 72 / 25.4
THICK, THIN = 0.5 * PT, 0.25 * PT
ORG, DATE, STATUS = "RealWorldClaw", "2026-12", "设计稿，未试制"

_solids = {}
def solid(name):
    if name not in _solids: _solids[name] = import_brep(os.path.join(BREP, name + ".brep"))
    return _solids[name]

def _sample(e):
    try:
        if e.geom_type == GeomType.LINE:
            a, b = e.position_at(0), e.position_at(1); return np.array([[a.X, a.Y], [b.X, b.Y]])
        n = int(min(64, max(8, e.length / 0.7)))
        return np.array([[p.X, p.Y] for p in e.positions(np.linspace(0, 1, n))])
    except Exception:
        return None

def project(shapes, origin, up, key, look_at=(0, 0, 0)):
    """消隐投影。返回 {'vis': [Nx2], 'hid': [Nx2]}，坐标为视平面内 mm(以 look_at 为原点)。按 key 缓存。"""
    f = os.path.join(CACHE, hashlib.md5(key.encode()).hexdigest()[:16] + ".pkl")
    if os.path.exists(f): return pickle.load(open(f, "rb"))
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            vis, hid = Compound(children=list(shapes)).project_to_viewport(origin, up, look_at)
        except Exception:
            vis = None
        if vis is None:
          try:
            vis, hid = Compound(children=list(shapes)).project_to_viewport((origin[0] + 0.37, origin[1] + 0.61, origin[2] + 0.29), up, look_at)
          except Exception:
            # 整体消隐失败时退回逐零件投影（零件之间不再相互遮挡），只在少数几何异常时发生
            vis, hid = [], []
            for sh in shapes:
                for eps in (0.0, 0.7, -1.3, 2.9):          # 视向微扰(<0.2°)以避开 OCC 消隐的退化情况
                    o = (origin[0] + eps * 0.37, origin[1] + eps * 0.61, origin[2] + eps * 0.29)
                    try:
                        a, b = sh.project_to_viewport(o, up, look_at); vis += list(a); hid += list(b); break
                    except Exception:
                        continue
                else:
                    print("project skip one shape", key, flush=True)
    out = {"vis": [p for p in map(_sample, vis) if p is not None], "hid": [p for p in map(_sample, hid) if p is not None]}
    pickle.dump(out, open(f, "wb")); return out

def extents(proj):
    a = np.vstack(proj["vis"]); return a[:, 0].min(), a[:, 0].max(), a[:, 1].min(), a[:, 1].max()

class View:
    def __init__(self, ax, proj, scale, ox, oy, hidden=False, lw=THICK, color="k", ls="-", overlay=False):
        self.s, self.ox, self.oy = scale, ox, oy; self.has_proj = proj is not None
        tr = lambda p: np.column_stack([ox + p[:, 0] * scale, oy + p[:, 1] * scale])
        if proj is None: return
        if proj["vis"] and not overlay:                                # 记下视图外框，版面自检用（overlay=True：有意叠在别的视图上的，不记）
            A = np.vstack([tr(p) for p in proj["vis"]]); reg_box(ax, "视图", A[:, 0].min(), A[:, 1].min(), A[:, 0].max(), A[:, 1].max())
        ax.add_collection(LineCollection([tr(p) for p in proj["vis"]], colors=color, linewidths=lw, linestyles=ls, capstyle="round"))
        if hidden and proj["hid"]:
            ax.add_collection(LineCollection([tr(p) for p in proj["hid"]], colors=color, linewidths=THIN, linestyles=(0, (4, 1.5))))
    def __call__(self, u, v): return (self.ox + u * self.s, self.oy + v * self.s)

def reg_box(ax, kind, x0, y0, x1, y1):
    """登记一个视图或剖视的外框（图纸坐标 mm）。layout_check 用它查视图外框互相重叠。"""
    f = ax.figure
    if not hasattr(f, "_vboxes"): f._vboxes = []
    f._vboxes.append((kind, float(x0), float(y0), float(x1), float(y1)))

def sheet(title=None):
    fig = plt.figure(figsize=(420 / 25.4, 297 / 25.4)); ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 420); ax.set_ylim(0, 297); ax.set_aspect("equal"); ax.axis("off")
    ax.plot([0, 420, 420, 0, 0], [0, 0, 297, 297, 0], "k", lw=THIN, gid="frame")
    ax.plot([25, 415, 415, 25, 25], [5, 5, 292, 292, 5], "k", lw=THICK * 1.4, gid="frame")              # 图框(留装订边 a=25, c=5)
    for x, y, dx, dy in ((220, 5, 0, -5), (220, 292, 0, 5), (25, 148.5, -5, 0), (415, 148.5, 5, 0)): ax.plot([x, x + dx], [y, y + dy], "k", lw=THICK, gid="frame")   # 对中符号
    return fig, ax

def fit_text(ax, t, max_w):
    """量出文字实际宽度（mm），超过 max_w 就按比例缩小字号。返回缩小后的字高比例（1 = 没缩）。"""
    r = ax.figure.canvas.get_renderer(); inv = ax.transData.inverted()
    bb = t.get_window_extent(r); w = inv.transform((bb.x1, 0))[0] - inv.transform((bb.x0, 0))[0]
    if w <= max_w or w <= 0: return 1.0
    f0 = t.get_fontsize()
    for _ in range(4):                                                 # 小字号下字宽不严格按比例缩（字形取整），量了再收，最多 4 次
        t.set_fontsize(t.get_fontsize() * max_w / w * 0.995)
        bb = t.get_window_extent(r); w = inv.transform((bb.x1, 0))[0] - inv.transform((bb.x0, 0))[0]
        if w <= max_w: break
    return t.get_fontsize() / f0

def text_w(ax, t):
    """文字沿书写方向的实际长度（mm）。"""
    r = ax.figure.canvas.get_renderer(); inv = ax.transData.inverted(); bb = t.get_window_extent(r)
    (x0, y0), (x1, y1) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
    return (y1 - y0) if abs(t.get_rotation() % 180 - 90) < 1 else (x1 - x0)

_TB = [False]                                # 正在画标题栏：其中的文字不参加“压标题栏”检查
def text(ax, x, y, s, h=3.5, ha="left", va="baseline", rot=0, color="k", bold=False):
    t = ax.text(x, y, s, fontproperties=FONT, fontsize=h * PT * 1.42, ha=ha, va=va, rotation=rot, color=color, rotation_mode="anchor", fontweight="bold" if bold else None)
    if _TB[0]: t.set_gid("tb")
    return t

def line(ax, pts, lw=THIN, ls="-", color="k"):
    p = np.array(pts); ax.plot(p[:, 0], p[:, 1], color=color, lw=lw, ls=ls, solid_capstyle="butt")
CENTER = (0, (12, 2, 1.5, 2)); PHANTOM = (0, (12, 2, 1.5, 2, 1.5, 2)); DASH = (0, (4, 1.5))

def arrow(ax, x, y, ang, L=3.0, w=0.5):
    c, s = math.cos(ang), math.sin(ang)
    ax.add_patch(MPoly([(x, y), (x - L * c + w * s, y - L * s - w * c), (x - L * c - w * s, y - L * s + w * c)], closed=True, fc="k", ec="k", lw=0.1))

def dim_h(ax, xa, xb, ya, yb, yl, s, h=3.5, tx=None):
    """水平尺寸: 被测点 (xa,ya),(xb,yb), 尺寸线在 y=yl。
    两条界线之间放不下数字时（且没有指定 tx），数字写到右侧界线外，尺寸线延长到数字下面。"""
    sg = 1 if yl > max(ya, yb) else -1; lo, hi = min(xa, xb), max(xa, xb)
    line(ax, [(xa, ya + sg * 1), (xa, yl + sg * 2)]); line(ax, [(xb, yb + sg * 1), (xb, yl + sg * 2)])
    t = text(ax, (xa + xb) / 2 if tx is None else tx, yl + 0.9, s, h, ha="center")
    out = tx is None and bool(s) and text_w(ax, t) + 1.0 > hi - lo; ext = 0.0
    if hi - lo > 9:
        if out: ext = 3.0
        line(ax, [(lo, yl), (hi, yl)]); arrow(ax, lo, yl, math.pi); arrow(ax, hi, yl, 0)
    else:
        if out: ext = 7.0
        line(ax, [(lo - 6, yl), (hi + 6, yl)]); arrow(ax, lo, yl, 0); arrow(ax, hi, yl, math.pi)
    if out:
        w = text_w(ax, t); t.set_x(hi + ext + w / 2); line(ax, [(hi, yl), (hi + ext + w + 0.5, yl)])
def dim_v(ax, ya, yb, xa, xb, xl, s, h=3.5, ty=None):
    """竖直尺寸: 被测点 (xa,ya),(xb,yb), 尺寸线在 x=xl。
    两条界线之间放不下数字时（且没有指定 ty），数字写到上方界线外，尺寸线延长到数字旁。"""
    sg = 1 if xl > max(xa, xb) else -1; lo, hi = min(ya, yb), max(ya, yb)
    line(ax, [(xa + sg * 1, ya), (xl + sg * 2, ya)]); line(ax, [(xb + sg * 1, yb), (xl + sg * 2, yb)])
    t = text(ax, xl - 0.9, (ya + yb) / 2 if ty is None else ty, s, h, ha="center", rot=90)
    out = ty is None and bool(s) and text_w(ax, t) + 1.0 > hi - lo; ext = 0.0
    if hi - lo > 9:
        if out: ext = 3.0
        line(ax, [(xl, lo), (xl, hi)]); arrow(ax, xl, lo, -math.pi / 2); arrow(ax, xl, hi, math.pi / 2)
    else:
        if out: ext = 7.0
        line(ax, [(xl, lo - 6), (xl, hi + 6)]); arrow(ax, xl, lo, math.pi / 2); arrow(ax, xl, hi, -math.pi / 2)
    if out:
        w = text_w(ax, t); t.set_y(hi + ext + w / 2); line(ax, [(xl, hi), (xl, hi + ext + w + 0.5)])
def dim_ang(ax, cx, cy, r, a0, a1, s, h=3.5, tr=None):
    """角度尺寸: 圆心 (cx,cy), 半径 r, 起止角(度)。数字水平书写。"""
    t = np.radians(np.linspace(a0, a1, 40)); ax.plot(cx + r * np.cos(t), cy + r * np.sin(t), "k", lw=THIN)
    arrow(ax, cx + r * math.cos(t[0]), cy + r * math.sin(t[0]), t[0] - math.pi / 2); arrow(ax, cx + r * math.cos(t[-1]), cy + r * math.sin(t[-1]), t[-1] + math.pi / 2)
    m = math.radians((a0 + a1) / 2); rr = tr or (r + 3.5); text(ax, cx + rr * math.cos(m), cy + rr * math.sin(m), s, h, ha="center", va="center")
def leader(ax, x, y, tx, ty, s, h=3.5, dot=False, ha=None):
    """指引线 + 水平基准线上的文字。基准线长度按文字实际宽度定
    。"""
    ha = ha or ("left" if tx >= x else "right")
    t = text(ax, tx, ty + 0.9, s, h, ha="center"); w = text_w(ax, t) + 1.0; x2 = tx + (w if ha == "left" else -w)
    t.set_x((tx + x2) / 2)
    line(ax, [(x, y), (tx, ty), (x2, ty)])
    if dot: ax.add_patch(MCircle((x, y), 0.5, fc="k", ec="k", lw=0.1))
    else: arrow(ax, x, y, math.atan2(y - ty, x - tx), L=2.5, w=0.4)
    return t
def balloon(ax, x, y, tx, ty, n, h=5.0):
    """零件序号: 指引线末端圆点, 序号写在水平细实线上方(GB/T 4458.2)。"""
    ha = 1 if tx >= x else -1
    line(ax, [(x, y), (tx, ty), (tx + ha * 7, ty)]); ax.add_patch(MCircle((x, y), 0.55, fc="k", ec="k", lw=0.1))
    text(ax, tx + ha * 3.5, ty + 0.9, str(n), h, ha="center")

def title_block(ax, name, number, scale, sheet_no=1, sheets=1, material="", weight="", x0=235.0, y0=5.0):
    """标题栏 180 x 56（GB/T 10609.1 的分区布局）。"""
    _TB[0] = True; ax.figure._tb_rect = (x0, y0, x0 + 180, y0 + 56)
    L = lambda a, b, c, d, lw=THIN: ax.plot([x0 + a, x0 + c], [y0 + b, y0 + d], "k", lw=lw)
    for a, b, c, d in ((0, 0, 180, 0), (180, 0, 180, 56), (180, 56, 0, 56), (0, 56, 0, 0), (80, 0, 80, 56), (130, 0, 130, 56), (80, 28, 130, 28), (130, 18, 180, 18), (130, 38, 180, 38), (0, 28, 80, 28)): L(a, b, c, d, THICK)
    for k in range(1, 8): L(0, 7 * k, 80, 7 * k)
    for x in (10, 20, 36, 52, 64): L(x, 28, x, 56)                    # 更改区: 标记 处数 分区 更改文件号 签名 年月日
    for x in (12, 34, 46, 58, 70): L(x, 0, x, 28)                     # 签字区: 职务 | 签名 | 年月日 || 职务 | 签名 | 年月日
    for i, s_ in enumerate(("标记", "处数", "分区", "更改文件号", "签名", "年月日")):
        xa = (0, 10, 20, 36, 52, 64, 80); text(ax, x0 + (xa[i] + xa[i + 1]) / 2, y0 + 29.6, s_, 2.4, ha="center")
    for r, (a_, b_) in enumerate((("设计", "标准化"), ("审核", ""), ("工艺", "批准"), ("", ""))):
        y = y0 + 21 - 7 * r + 1.8
        if a_: text(ax, x0 + 6, y, a_, 2.8, ha="center")
        if b_: text(ax, x0 + 52, y, b_, 2.6, ha="center")
    text(ax, x0 + 23, y0 + 23.0, ORG, 1.9, ha="center"); text(ax, x0 + 40, y0 + 23.0, DATE, 1.9, ha="center")
    L(80, 16, 130, 16); L(80, 9, 130, 9, THIN); L(106, 9, 106, 28); L(118, 9, 118, 28)      # 阶段标记 | 重量 | 比例 ; 共 张 第 张
    for x in (86.5, 93, 99.5): L(x, 9, x, 16)
    text(ax, x0 + 93, y0 + 22.5, "阶段标记", 2.8, ha="center"); text(ax, x0 + 112, y0 + 22.5, "重量", 2.8, ha="center"); text(ax, x0 + 124, y0 + 22.5, "比例", 2.8, ha="center")
    text(ax, x0 + 83.2, y0 + 10.8, "S", 3.0, ha="center"); text(ax, x0 + 112, y0 + 10.8, weight, 2.6, ha="center"); text(ax, x0 + 124, y0 + 10.8, scale, 3.0, ha="center")
    text(ax, x0 + 105, y0 + 2.6, f"共 {sheets} 张    第 {sheet_no} 张", 3.0, ha="center")
    text(ax, x0 + 105, y0 + 44, material or "—", 3.5, ha="center"); text(ax, x0 + 105, y0 + 51, "（材料标记）", 2.2, ha="center", color="0.4")
    text(ax, x0 + 105, y0 + 31, STATUS, 2.8, ha="center")
    text(ax, x0 + 155, y0 + 44.5, ORG, 4.2, ha="center"); fit_text(ax, text(ax, x0 + 155, y0 + 24.5, name, 5.0 if len(name) < 9 else 3.8, ha="center"), 47.0); text(ax, x0 + 155, y0 + 6.5, number, 4.0, ha="center")
    _TB[0] = False

COLS = [("序号", 8), ("代号", 40), ("名称", 44), ("数量", 8), ("材料", 38), ("单件", 10), ("总计", 12), ("备注", 20)]
def parts_list(ax, rows, x0=235.0, y0=61.0, max_rows=32):
    """明细栏(GB/T 10609.2): 自下而上填写; 超出部分续在左侧。rows: (序号, 代号, 名称, 数量, 材料, 单件重, 总重, 备注)"""
    col = 0
    while rows:
        chunk, rows = rows[:max_rows], rows[max_rows:]; xb = x0 - 180 * col; yb = y0 if col == 0 else 5.0
        n = len(chunk) + 1; xs = [xb]
        for _, w in COLS: xs.append(xs[-1] + w)
        ax.plot([xb, xb + 180, xb + 180, xb, xb], [yb, yb, yb + 7 * n, yb + 7 * n, yb], "k", lw=THICK)
        for x in xs[1:-1]: ax.plot([x, x], [yb, yb + 7 * n], "k", lw=THICK if x != xs[6] else THIN)
        ax.plot([xb, xb + 180], [yb + 7, yb + 7], "k", lw=THICK)
        for k in range(2, n): ax.plot([xb, xb + 180], [yb + 7 * k, yb + 7 * k], "k", lw=THIN)
        for i, (nm, w) in enumerate(COLS): text(ax, (xs[i] + xs[i + 1]) / 2, yb + 2.0, nm if nm not in ("单件", "总计") else nm + "g", 2.8, ha="center")
        for r, row in enumerate(chunk):
            for i, v in enumerate(row):
                s = str(v); em = sum(1.5 if ord(ch) > 0x2e80 else 0.78 for ch in s) + 1.0; hh = min(2.6, max(1.5, COLS[i][1] / em))
                text(ax, (xs[i] + xs[i + 1]) / 2, yb + 7 * (r + 1) + 2.1, s, hh, ha="center")
        col += 1

def hatch(ax, geom, kind="plastic", spacing=2.0, phase=0.0, outline=True):
    """剖面符号(GB/T 4457.5): 金属 = 45 度细实线; 非金属(塑料) = 正交网格细实线。geom: 图纸坐标下的 shapely 多边形, 剖面线按几何求交裁剪(不用绘图裁剪)。"""
    from shapely.geometry import LineString, MultiLineString
    polys = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
    for pg in polys:
        if pg.is_empty or pg.geom_type != "Polygon": continue
        if outline:
            for r in [pg.exterior] + list(pg.interiors): ax.plot(*np.array(r.coords).T, color="k", lw=THICK)
        x0, y0, x1, y1 = pg.bounds; d = (x1 - x0) + (y1 - y0); segs = []
        for sgn in ((1,) if kind == "metal" else (1, -1)):
            cc = -d + phase % (spacing * 1.414)
            while cc < d:
                ln = LineString([(x0 + cc, y0), (x0 + cc + d, y0 + d)] if sgn > 0 else [(x1 - cc, y0), (x1 - cc - d, y0 + d)])
                it = pg.intersection(ln)
                for g_ in (it.geoms if hasattr(it, "geoms") else [it]):
                    if g_.geom_type == "LineString" and g_.length > 0.05: segs.append(np.array(g_.coords))
                cc += spacing * 1.414
        if segs: ax.add_collection(LineCollection(segs, colors="k", linewidths=THIN * 0.8))

def clip_proj(proj, u0, u1, v0, v1):
    """把投影线裁到模型坐标窗口内(局部放大图用)。"""
    from shapely.geometry import LineString, box as sbox
    w = sbox(u0, v0, u1, v1); out = {"vis": [], "hid": []}
    for k in ("vis", "hid"):
        for p in proj[k]:
            if len(p) < 2: continue
            it = LineString(p).intersection(w)
            for g_ in (it.geoms if hasattr(it, "geoms") else [it]):
                if g_.geom_type == "LineString" and g_.length > 0.01: out[k].append(np.array(g_.coords))
    return out

def view_segments(ax):
    """黑色视图线和剖面线的全部线段（N×4：x0, y0, x1, y1，图纸坐标 mm）。灰色底图不算。版面自检和找空位共用。"""
    segs = []
    for c in ax.collections:
        if not isinstance(c, LineCollection) or not c.get_visible(): continue
        col = c.get_colors()
        if len(col) and float(np.max(col[0][:3])) > 0.35: continue
        for p in c.get_segments():
            p = np.asarray(p, float)
            if len(p) >= 2: segs.append(np.column_stack([p[:-1], p[1:]]))
    return np.vstack(segs) if segs else np.zeros((0, 4))

def plot_segments(ax):
    """ax.plot 画的线（尺寸线、指引线、中心线、表格线等）的全部线段（N×4）。图框和对中符号不算。"""
    segs = []
    for l in ax.lines:
        if l.get_gid() == "frame" or not l.get_visible(): continue
        p = np.column_stack([np.asarray(l.get_xdata(), float), np.asarray(l.get_ydata(), float)])
        p = p[np.isfinite(p).all(axis=1)]
        if len(p) >= 2: segs.append(np.column_stack([p[:-1], p[1:]]))
    return np.vstack(segs) if segs else np.zeros((0, 4))

def segs_hit(S, a0, b0, a1, b1, min_len=0.15, cap=4000):
    """穿过矩形 [a0, a1] × [b0, b1] 的线段数：先按包围盒筛，再逐条精确裁剪（Liang–Barsky），矩形内长度 > min_len 才算。"""
    if not len(S): return 0
    sx0, sx1 = np.minimum(S[:, 0], S[:, 2]), np.maximum(S[:, 0], S[:, 2]); sy0, sy1 = np.minimum(S[:, 1], S[:, 3]), np.maximum(S[:, 1], S[:, 3])
    hit = 0
    for i in np.nonzero((sx1 > a0) & (sx0 < a1) & (sy1 > b0) & (sy0 < b1))[0][:cap]:
        px, py, qx, qy = S[i]; dx, dy = qx - px, qy - py; t0, t1 = 0.0, 1.0; ok = True
        for pp, qq in ((-dx, px - a0), (dx, a1 - px), (-dy, py - b0), (dy, b1 - py)):
            if abs(pp) < 1e-12:
                if qq < 0: ok = False; break
            else:
                t = qq / pp
                if pp < 0: t0 = max(t0, t)
                else: t1 = min(t1, t)
                if t0 > t1: ok = False; break
        if ok and (t1 - t0) * math.hypot(dx, dy) > min_len: hit += 1
    return hit

def text_boxes(ax, pad=0.6):
    """图上已有文字的外框列表 [(x0, y0, x1, y1)]（图纸坐标 mm，四周各放 pad）。"""
    r = ax.figure.canvas.get_renderer(); inv = ax.transData.inverted(); out = []
    for t in ax.texts:
        if not t.get_text().strip() or not t.get_visible(): continue
        bb = t.get_window_extent(r); (x0, y0), (x1, y1) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
        out.append((x0 - pad, y0 - pad, x1 + pad, y1 + pad))
    return out

def free_spot(ax, x, y, w, h, used=(), prefer=(0, 180, 90, 270, 45, 135, 225, 315), radii=(10, 14, 18, 23, 28, 34, 41, 50, 60),
              bounds=(27.0, 413.0, 7.0, 290.0), S=None):
    """在 (x, y) 附近找一块 w × h 的空位，返回它的中心：里面没有视图线，不压已有文字和 used 里的矩形，不出 bounds。
    先近后远，同一距离按 prefer 的方向顺序（度，0 = 右，90 = 上）。找不到返回 None。"""
    S = view_segments(ax) if S is None else S; occ = list(text_boxes(ax)) + list(used)
    for r_ in radii:
        for a in prefer:
            cx, cy = x + r_ * math.cos(math.radians(a)), y + r_ * math.sin(math.radians(a))
            a0, b0, a1, b1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
            if a0 < bounds[0] or a1 > bounds[1] or b0 < bounds[2] or b1 > bounds[3]: continue
            if any(a1 > u0 and a0 < u1 and b1 > v0 and b0 < v1 for u0, v0, u1, v1 in occ): continue
            if segs_hit(S, a0 - 0.6, b0 - 0.6, a1 + 0.6, b1 + 0.6, min_len=0.05): continue
            return cx, cy
    return None

def layout_check(fig, label, log=None):
    """版面自检：逐张图检查 ① 文字出图框 ② 文字压标题栏 ③ 图线出图框 ④ 文字互相重叠
    ⑤ 文字压在视图的图线上（黑色视图线和剖面线；灰色底图不算）
    ⑥ 文字被细线穿过（尺寸线、指引线、中心线、表格线、标题栏格线、剖面轮廓线；图框不算）
    ⑦ 视图外框互相重叠（按每个视图、剖视的包围盒算；只是包围盒，L 形视图嵌套时会多报，要人看）。
    只报事实，不改图。结果打印为 LAYOUT 行；log 给了就追加写入。返回问题列表。"""
    r = fig.canvas.get_renderer(); out = []; FX0, FX1, FY0, FY1 = 25.0, 415.0, 5.0, 292.0
    tb = getattr(fig, "_tb_rect", None)
    for ax in fig.axes:
        inv = ax.transData.inverted(); items = []
        for t in ax.texts:
            s_ = t.get_text().strip()
            if not s_ or not t.get_visible(): continue
            bb = t.get_window_extent(r); (x0, y0), (x1, y1) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
            dy = (y1 - y0) * 0.14; items.append((s_, x0, y0 + dy, x1, y1 - dy, t.get_gid() == "tb"))     # 上下各收 14%：字框含行距，墨迹更小
        for s_, x0, y0, x1, y1, is_tb in items:
            if x0 < FX0 - 0.1 or x1 > FX1 + 0.1 or y0 < FY0 - 0.1 or y1 > FY1 + 0.1:
                out.append(("文字出框", s_, f"x {x0:.1f}–{x1:.1f}, y {y0:.1f}–{y1:.1f}"))
            elif tb and not is_tb and x1 > tb[0] + 0.2 and x0 < tb[2] - 0.2 and y0 < tb[3] - 0.2 and y1 > tb[1] + 0.2:
                out.append(("文字压标题栏", s_, f"x {x0:.1f}–{x1:.1f}, y {y0:.1f}–{y1:.1f}"))
        for l in ax.lines:
            if l.get_gid() == "frame" or not l.get_visible(): continue
            xs, ys = np.asarray(l.get_xdata(), float), np.asarray(l.get_ydata(), float)
            if len(xs) and (np.nanmin(xs) < FX0 - 0.3 or np.nanmax(xs) > FX1 + 0.3 or np.nanmin(ys) < FY0 - 0.3 or np.nanmax(ys) > FY1 + 0.3):
                out.append(("图线出框", "line", f"x {np.nanmin(xs):.1f}–{np.nanmax(xs):.1f}, y {np.nanmin(ys):.1f}–{np.nanmax(ys):.1f}"))
        for p in list(ax.patches) + list(ax.collections):
            try:
                bb = p.get_window_extent(r) if not hasattr(p, "get_datalim") else None
                if bb is None:
                    d = p.get_datalim(ax.transData); x0, y0, x1, y1 = d.x0, d.y0, d.x1, d.y1
                else: (x0, y0), (x1, y1) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
            except Exception: continue
            if not all(map(np.isfinite, (x0, y0, x1, y1))): continue
            if x0 < FX0 - 0.3 or x1 > FX1 + 0.3 or y0 < FY0 - 0.3 or y1 > FY1 + 0.3:
                out.append(("图线出框", type(p).__name__, f"x {x0:.1f}–{x1:.1f}, y {y0:.1f}–{y1:.1f}"))
        body = [it for it in items if not it[5]]
        S = view_segments(ax)                                          # ⑤ 视图图线（LineCollection，黑色）
        if len(S):
            for s_, x0, y0, x1, y1, _ in body:
                m = 0.25
                if x1 - x0 <= 2 * m or y1 - y0 <= 2 * m: continue
                hit = segs_hit(S, x0 + m, y0 + m, x1 - m, y1 - m)
                if hit: out.append(("文字压图线", s_, f"{hit} 段图线穿过文字 x {x0:.1f}–{x1:.1f}, y {y0:.1f}–{y1:.1f}"))
        Lw = plot_segments(ax)                                         # ⑥ ax.plot 画的细线
        if len(Lw):
            for s_, x0, y0, x1, y1, _ in items:
                m = 0.3
                if x1 - x0 <= 2 * m or y1 - y0 <= 2 * m: continue
                hit = segs_hit(Lw, x0 + m, y0 + m, x1 - m, y1 - m, min_len=0.3)
                if hit: out.append(("文字压细线", s_, f"{hit} 段细线穿过文字 x {x0:.1f}–{x1:.1f}, y {y0:.1f}–{y1:.1f}"))
        for i in range(len(body)):
            a = body[i]
            for j in range(i + 1, len(body)):
                b = body[j]; w = min(a[3], b[3]) - max(a[1], b[1]); h = min(a[4], b[4]) - max(a[2], b[2])
                if w > 0.3 and h > 0.3 and w * h > 0.12 * min((a[3] - a[1]) * (a[4] - a[2]), (b[3] - b[1]) * (b[4] - b[2])):
                    out.append(("文字重叠", f"{a[0][:24]} × {b[0][:24]}", f"重叠 {w:.1f}×{h:.1f} at x {max(a[1], b[1]):.0f}, y {max(a[2], b[2]):.0f}"))
    vb = getattr(fig, "_vboxes", [])
    for i in range(len(vb)):
        for j in range(i + 1, len(vb)):
            a, b = vb[i], vb[j]; w = min(a[3], b[3]) - max(a[1], b[1]); h = min(a[4], b[4]) - max(a[2], b[2])
            if w > 1.5 and h > 1.5: out.append(("视图外框重叠", f"{a[0]}{i + 1} × {b[0]}{j + 1}", f"重叠 {w:.1f}×{h:.1f} at x {max(a[1], b[1]):.0f}, y {max(a[2], b[2]):.0f}"))
    for k, s_, d in out: print("LAYOUT", label, k, s_[:60], d, flush=True)
    if log:
        with open(log, "a") as f:
            for k, s_, d in out: f.write(f"{label}\t{k}\t{s_}\t{d}\n")
            if not out: f.write(f"{label}\t通过\t\t\n")
    return out

def save(fig, path_no_ext):
    os.makedirs(os.path.dirname(path_no_ext), exist_ok=True)
    fig.savefig(path_no_ext + ".pdf"); fig.savefig(path_no_ext + ".svg"); print("WROTE", path_no_ext + ".pdf/.svg", flush=True)

def project_fast(shapes, origin, up, key, look_at=(0, 0, 0), defl=0.15):
    """多边形消隐（HLRBRep_PolyAlgo）：大装配体用，比精确消隐快一个数量级；曲面轮廓为折线近似（弦高 defl mm）。"""
    f = os.path.join(CACHE, hashlib.md5(("fast2" + key).encode()).hexdigest()[:16] + ".pkl")
    if os.path.exists(f): return pickle.load(open(f, "rb"))
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.HLRBRep import HLRBRep_PolyAlgo, HLRBRep_PolyHLRToShape
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
    look = np.array(look_at, float); d = np.array(origin, float) - look; d /= np.linalg.norm(d)
    u = np.array(up, float); u = u - u.dot(d) * d; u /= np.linalg.norm(u); r = np.cross(u, d)
    comp = Compound(children=list(shapes)).wrapped
    BRepMesh_IncrementalMesh(comp, defl, False, 0.35, True)
    algo = HLRBRep_PolyAlgo(); algo.Load(comp)
    algo.Projector(HLRAlgo_Projector(gp_Ax2(gp_Pnt(*look), gp_Dir(*d), gp_Dir(*r)))); algo.Update()
    h = HLRBRep_PolyHLRToShape(); h.Update(algo)
    def edges(c):
        if c is None or c.IsNull(): return []
        return [e for e in Compound(c).edges()]
    vis = edges(h.VCompound()) + edges(h.OutLineVCompound()) + edges(h.Rg1LineVCompound())
    hid = edges(h.HCompound()) + edges(h.OutLineHCompound())
    off = np.array([look.dot(r), look.dot(u)])            # PolyAlgo 输出为绝对坐标，换成以 look_at 为原点
    out = {"vis": [p - off for p in map(_sample, vis) if p is not None], "hid": [p - off for p in map(_sample, hid) if p is not None]}
    pickle.dump(out, open(f, "wb")); return out
