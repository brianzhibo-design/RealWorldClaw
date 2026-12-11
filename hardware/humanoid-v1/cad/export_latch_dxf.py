"""锁板 RWC-H1-06-003：从现有模型导出 1:1 切割文件（DXF，单位 mm）和 2 mm 塑料替身 STL，
再把 DXF 读回来和模型比对，结果写进同一文件夹的说明。
    python export_latch_dxf.py        # -> cad/dxf/：DXF、替身 STL、说明
只读 h1_base 的锁板模型（plate_shape / latch_plate），不改任何零件形状。设计值，未试制。
"""
import math, os, sys
import ezdxf
from build123d import *
import h1_base as HB

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "dxf"); os.makedirs(OUT, exist_ok=True)
F_DXF, F_STL, F_MD = "RWC-H1-06-003_latch_plate_304_2mm.dxf", "latch_plate_standin_PETG_2mm.stl", "先读-锁板切割文件说明.md"
I = HB.I; T = I["plate_t"]; TAU = 2 * math.pi
dist = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1])
xy = lambda v: (v.X, v.Y)

# ---------------- 导出 ----------------
def export():
    prof = HB.plate_shape()                      # 板局部坐标：释放圆圆心在原点，舌片朝 +X
    exp = ExportDXF(version=ezdxf.DXF2000, unit=Unit.MM)
    exp.add_shape(prof)
    exp.write(os.path.join(OUT, F_DXF))
    s = extrude(prof, T); bb = s.bounding_box()  # 替身：同一外形拉伸 2 mm，一个大面贴床
    s = Pos(-(bb.min.X + bb.max.X) / 2, -(bb.min.Y + bb.max.Y) / 2, -bb.min.Z) * s
    export_stl(s, os.path.join(OUT, F_STL), tolerance=0.02, angular_tolerance=0.1)

# ---------------- 模型一侧：装配里用的那个实体 ----------------
def arc(c, r, a, b, m):
    """由圆心、两端点和弧上中点，定出逆时针的起始角和张角。"""
    ang = lambda p: math.atan2(p[1] - c[1], p[0] - c[0])
    ta, tb, tm = ang(a), ang(b), ang(m)
    if (tm - ta) % TAU <= (tb - ta) % TAU: return ta, (tb - ta) % TAU
    return tb, (ta - tb) % TAU
def model():
    s = HB.latch_plate(True)                     # 释放位置：板局部坐标的原点（释放圆圆心）在插座轴线上
    top = s.faces().sort_by(Axis.Z)[-1]
    segs = []
    for e in top.edges():
        d = dict(a=xy(e.position_at(0)), b=xy(e.position_at(1)), m=xy(e.position_at(0.5)))
        if e.geom_type == GeomType.LINE: d["k"] = "L"
        elif e.geom_type == GeomType.CIRCLE:
            d.update(k="A", c=xy(e.arc_center), r=e.radius); d["a0"], d["sw"] = arc(d["c"], d["r"], d["a"], d["b"], d["m"])
        else: raise SystemExit(f"模型里有直线、圆弧以外的边：{e.geom_type}")
        segs.append(d)
    bb = s.bounding_box()
    return dict(segs=segs, area=top.area, vol=s.volume, bbox=(bb.min.X, bb.max.X, bb.min.Y, bb.max.Y), t=bb.max.Z - bb.min.Z)

# ---------------- DXF 一侧：只用 ezdxf 读文件 ----------------
def read_dxf(path):
    doc = ezdxf.readfile(path); segs, other = [], []
    for e in doc.modelspace():
        t = e.dxftype()
        if t == "LINE":
            a, b = e.dxf.start, e.dxf.end
            segs.append(dict(k="L", a=(a.x, a.y), b=(b.x, b.y), m=((a.x + b.x) / 2, (a.y + b.y) / 2), z=max(abs(a.z), abs(b.z))))
        elif t == "ARC":                         # DXF 圆弧一律逆时针，从 start_angle 到 end_angle
            c, r = e.dxf.center, e.dxf.radius; a0 = math.radians(e.dxf.start_angle); sw = (math.radians(e.dxf.end_angle) - a0) % TAU
            P = lambda q, c=c, r=r: (c.x + r * math.cos(q), c.y + r * math.sin(q)); ex = e.dxf.extrusion
            segs.append(dict(k="A", c=(c.x, c.y), r=r, a0=a0, sw=sw, a=P(a0), b=P(a0 + sw), m=P(a0 + sw / 2),
                             z=abs(c.z) + abs(ex.x) + abs(ex.y) + abs(ex.z - 1)))
        else: other.append(t)
    hdr = {k: doc.header.get(k) for k in ("$ACADVER", "$INSUNITS", "$MEASUREMENT")}
    return segs, other, hdr, sorted({e.dxf.layer for e in doc.modelspace()})

def seg_len(s): return dist(s["a"], s["b"]) if s["k"] == "L" else s["r"] * s["sw"]
def pt_at(s, t):
    if s["k"] == "L": return (s["a"][0] + t * (s["b"][0] - s["a"][0]), s["a"][1] + t * (s["b"][1] - s["a"][1]))
    q = s["a0"] + t * s["sw"]; return (s["c"][0] + s["r"] * math.cos(q), s["c"][1] + s["r"] * math.sin(q))
def d_pt_seg(p, s):
    if s["k"] == "L":
        (ax, ay), (bx, by) = s["a"], s["b"]; vx, vy = bx - ax, by - ay; L2 = vx * vx + vy * vy
        t = max(0.0, min(1.0, ((p[0] - ax) * vx + (p[1] - ay) * vy) / L2)) if L2 > 0 else 0.0
        return math.hypot(p[0] - ax - t * vx, p[1] - ay - t * vy)
    cx, cy = s["c"]
    if (math.atan2(p[1] - cy, p[0] - cx) - s["a0"]) % TAU <= s["sw"]: return abs(math.hypot(p[0] - cx, p[1] - cy) - s["r"])
    return min(dist(p, s["a"]), dist(p, s["b"]))
def bbox(segs):
    pts = []
    for s in segs:
        pts += [s["a"], s["b"]]
        if s["k"] == "A":
            for q in range(4):
                if (q * math.pi / 2 - s["a0"]) % TAU <= s["sw"]: pts.append((s["c"][0] + s["r"] * math.cos(q * math.pi / 2), s["c"][1] + s["r"] * math.sin(q * math.pi / 2)))
    return (min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts))

def chains(segs):
    """把首尾相接的线段串成轮廓。返回 [(走法, 是否闭合)]、接头最大缝隙、接法不对的端点数。"""
    ends = [(i, w, s[w]) for i, s in enumerate(segs) for w in ("a", "b")]
    nxt, gap, bad = {}, 0.0, 0
    for i, w, p in ends:
        near = [(dist(p, q), j, v) for j, v, q in ends if (j, v) != (i, w) and dist(p, q) < 1e-3]
        if len(near) != 1: bad += 1; continue    # 每个端点应当恰好接着另一段的一个端点
        gap = max(gap, near[0][0]); nxt[(i, w)] = (near[0][1], near[0][2])
    seen, out = set(), []
    for i0 in range(len(segs)):
        if i0 in seen: continue
        ch, i, win, closed = [], i0, "a", False
        while True:
            seen.add(i); ch.append((i, win)); wout = "b" if win == "a" else "a"
            if (i, wout) not in nxt: break
            j, v = nxt[(i, wout)]
            if j == i0 and v == "a": closed = True; break
            if j in seen: break
            i, win = j, v
        out.append((ch, closed))
    return out, gap, bad
def area(segs, ch):
    """格林公式，圆弧按解析式积分（不是折线近似）。"""
    A = 0.0
    for i, win in ch:
        s = segs[i]; fwd = win == "a"
        if s["k"] == "L":
            p, q = (s["a"], s["b"]) if fwd else (s["b"], s["a"]); A += 0.5 * (p[0] * q[1] - q[0] * p[1])
        else:
            (cx, cy), r, t0 = s["c"], s["r"], s["a0"]; t1 = t0 + s["sw"]
            v = 0.5 * (r * r * s["sw"] + r * cx * (math.sin(t1) - math.sin(t0)) - r * cy * (math.cos(t1) - math.cos(t0)))
            A += v if fwd else -v
    return A
def match(dsegs, msegs):
    """DXF 的每一段在模型里找同类型、同端点、同中点（圆弧再加同圆心、同半径）的那条边。"""
    used, worst, miss = set(), 0.0, 0
    for d in dsegs:
        best = None
        for j, m in enumerate(msegs):
            if j in used or m["k"] != d["k"]: continue
            e = max(min(max(dist(d["a"], m["a"]), dist(d["b"], m["b"])), max(dist(d["a"], m["b"]), dist(d["b"], m["a"]))), dist(d["m"], m["m"]))
            if d["k"] == "A": e = max(e, dist(d["c"], m["c"]), abs(d["r"] - m["r"]))
            if best is None or e < best[0]: best = (e, j)
        if best is None or best[0] > 1e-4: miss += 1; continue
        used.add(best[1]); worst = max(worst, best[0])
    return worst, miss, len(msegs) - len(used)
def arcs_of(segs, r):
    return sorted([(s["c"][0], s["c"][1], s["r"]) for s in segs if s["k"] == "A" and abs(s["r"] - r) < 1e-3], key=lambda v: (round(v[0], 3), round(v[1], 3)))

def check_stl(path):
    import trimesh
    m = trimesh.load(path); n, a, zc = m.face_normals, m.area_faces, m.triangles_center[:, 2]; z0 = m.bounds[0][2]
    return dict(watertight=bool(m.is_watertight), vol=float(m.volume), ext=[float(v) for v in m.extents],
                bed=float(a[(n[:, 2] < -0.99) & (zc < z0 + 1e-6)].sum()), over=float(a[(n[:, 2] < -0.5) & (zc > z0 + 1e-6)].sum()), tris=len(m.faces))

def main():
    export()
    M = model(); D, other, hdr, layers = read_dxf(os.path.join(OUT, F_DXF))
    ch, gap, bad = chains(D)
    loops = sorted([(abs(area(D, c)), c, closed) for c, closed in ch], key=lambda v: -v[0])
    n_closed = sum(1 for _, _, c in loops if c)
    A = loops[0][0] - sum(v[0] for v in loops[1:])
    outer = [D[i] for i, _ in loops[0][1]]; inner = [D[i] for i, _ in loops[1][1]] if len(loops) > 1 else []
    # 重线：完全相同的两段；一段内部的点落在另一段上（重叠或交叉）；零长度
    key = lambda s: (s["k"], tuple(sorted((round(s["a"][0], 5), round(s["a"][1], 5), round(s["b"][0], 5), round(s["b"][1], 5)))), round(s["m"][0], 5), round(s["m"][1], 5))
    dup = len(D) - len({key(s) for s in D})
    clear = min(d_pt_seg(pt_at(s, t), o) for i, s in enumerate(D) for t in (0.25, 0.5, 0.75) for j, o in enumerate(D) if j != i)
    sh_ = min(D, key=seg_len); shortest = (seg_len(sh_), sh_)
    from shapely.geometry import Polygon
    flat = lambda segs_, c: [pt_at(segs_[i], (k / 60 if w == "a" else 1 - k / 60)) for i, w in c for k in range(60)]
    poly = Polygon(flat(D, loops[0][1]), [flat(D, l[1]) for l in loops[1:]])
    worst, miss, left = match(D, M["segs"])
    db, mb = bbox(D), M["bbox"]
    # 孔：两段圆弧
    rel, lock = arcs_of(inner, I["rel_r"]), arcs_of(inner, I["lock_r"])
    d0 = I["plate_dx"]; xi = -(I["rel_r"] ** 2 - I["lock_r"] ** 2 + d0 ** 2) / (2 * d0); yi = math.sqrt(I["rel_r"] ** 2 - xi ** 2)
    cross = sorted({(round(s[w][0], 6), round(s[w][1], 6)) for s in inner for w in ("a", "b")})
    cross_err = max(min(dist(p, q) for q in ((xi, yi), (xi, -yi))) for p in cross) if cross else 9
    exp_arcs = {40.0: [(-2.25, 0.0)], 3.0: [(-28.5, -24.5), (-28.5, 24.5)], 1.5: [(33.7, -4.5), (33.7, 4.5), (39.9, -4.5), (39.9, 4.5)]}   # 按 plate_shape() 里写的数另算
    arc_rows, arc_err = [], 0.0
    for r, cs in exp_arcs.items():
        got = arcs_of(outer, r); cg = sorted({(round(g[0], 4), round(g[1], 4)) for g in got})
        e = max([min(dist(g[:2], c) for c in cs) for g in got] + [abs(g[2] - r) for g in got] + [0 if len(cg) == len(cs) else 9])
        arc_err = max(arc_err, e); arc_rows.append((r, len(got), cs, cg, e))
    st = check_stl(os.path.join(OUT, F_STL)); per = sum(seg_len(s) for s in D)
    ok = dict(
        only_line_arc=not other, flat=max(s["z"] for s in D) < 1e-9, two_closed=len(loops) == 2 and n_closed == 2, ends=bad == 0, gap=gap < 1e-6,
        no_dup=dup == 0 and clear > 1e-3 and shortest[0] > 1e-3, simple=poly.is_valid, units=hdr["$INSUNITS"] == 4,
        bbox=max(abs(a - b) for a, b in zip(db, mb)) < 1e-6, area=abs(A - M["area"]) < 1e-6 and abs(A - M["vol"] / T) < 1e-6,
        seg=miss == 0 and left == 0 and worst < 1e-6 and len(D) == len(M["segs"]),
        hole=len(rel) == 1 and len(lock) == 1 and dist(rel[0][:2], (0, 0)) < 1e-6 and dist(lock[0][:2], (-d0, 0)) < 1e-6 and abs(rel[0][2] - I["rel_r"]) < 1e-6 and abs(lock[0][2] - I["lock_r"]) < 1e-6 and cross_err < 1e-5,
        arcs=arc_err < 1e-6, thick=abs(M["t"] - T) < 1e-9,
        stl=st["watertight"] and abs(st["vol"] - M["vol"]) < per * 0.02 * T and abs(st["ext"][2] - T) < 1e-6 and abs(st["bed"] - M["area"]) < per * 0.02 and st["over"] < 1e-6)   # 网格把圆弧化成折线，弦差 ≤0.02：面积最多差 周长 × 0.02
    nl = sum(1 for s in outer if s["k"] == "L"); na = len(outer) - nl
    f3 = lambda v: f"{v:.3f}".replace("-", "−"); f6 = lambda v: f"{abs(v):.6f}"
    pt = lambda p: f"({f3(p[0])}, {f3(p[1])})"
    rows = [
        ("外形长 × 宽", f"{f3(mb[1] - mb[0])} × {f3(mb[3] - mb[2])}", f"{f3(db[1] - db[0])} × {f3(db[3] - db[2])}", max(abs((mb[1] - mb[0]) - (db[1] - db[0])), abs((mb[3] - mb[2]) - (db[3] - db[2])))),
        ("X 范围（原点在释放圆圆心）", f"{f3(mb[0])} … {f3(mb[1])}", f"{f3(db[0])} … {f3(db[1])}", max(abs(mb[0] - db[0]), abs(mb[1] - db[1]))),
        ("Y 范围", f"{f3(mb[2])} … {f3(mb[3])}", f"{f3(db[2])} … {f3(db[3])}", max(abs(mb[2] - db[2]), abs(mb[3] - db[3]))),
        ("面积（外形减孔）mm²", f3(M["area"]), f3(A), abs(A - M["area"])),
        ("释放圆", f"圆心 (0, 0)，R{I['rel_r']:g}", f"圆心 {pt(rel[0])}，R{f3(rel[0][2])}" if rel else "没找到", max(dist(rel[0][:2], (0, 0)), abs(rel[0][2] - I["rel_r"])) if rel else 9),
        ("锁止圆弧", f"圆心 ({f3(-d0)}, 0)，R{I['lock_r']:g}", f"圆心 {pt(lock[0])}，R{f3(lock[0][2])}" if lock else "没找到", max(dist(lock[0][:2], (-d0, 0)), abs(lock[0][2] - I["lock_r"])) if lock else 9),
        ("两段圆弧的交点", f"({f3(xi)}, ±{f3(yi)})", "、".join(pt(p) for p in cross), cross_err)]
    for r, n, cs, cg, e in arc_rows:
        rows.append((f"外形圆弧 R{r:g} × {len([s for s in M['segs'] if s['k'] == 'A' and abs(s['r'] - r) < 1e-3])}", "圆心 " + "、".join(pt(c) for c in cs), f"{n} 段，圆心 " + "、".join(pt(c) for c in cg), e))
    rows.append((f"逐段对应（端点、中点、圆心、半径）", f"{len(M['segs'])} 条边", f"{len(D)} 段，对上 {len(D) - miss} 段", worst))
    sh = shortest[1]
    md = f"""# 锁板切割文件说明（图 RWC-H1-06-003）

从现有模型导出，零件形状没有改。设计值，未试制、未实测。

| 文件 | 用途 |
|---|---|
| `{F_DXF}` | 激光切割用，1:1，单位 mm |
| `{F_STL}` | 塑料替身，等钢板期间顶替用；STL 在发布附件 `RWC-H1-cad-exports.zip` 里（`assets/MANIFEST.md`），不在仓库里 |

## 钢板

- 材料和厚度：304 不锈钢板，厚 {T:g} mm，激光切割，去毛刺。
- 数量：第一对接口用 1 片。台架整台 2 片（物料清单另列 2 片备用），人形整机 6 片。试制数量另行确定。
- 倒角：孔沿 C{I['hole_ch']:g} 是切完另做的工序，DXF 里表达不了。只倒孔的一面：朝对接面（插头插进来的那一面）的孔沿倒 C{I['hole_ch']:g}；背面的孔沿是承力棱，只去毛刺、不倒角；外形不倒。板的外形关于舌片中线对称，切的时候不分正反；倒了角的那一面，装的时候朝对接面。
- 公差：按图 RWC-H1-06-003。图上只对孔的两段圆弧（锁止圆弧 R{I['lock_r']:g}、释放圆 R{I['rel_r']:g}）写了轮廓度 0.05，没有另写未注公差。
- DXF 里只有两条闭合轮廓（外形和孔），是零件的名义尺寸，没有加割缝补偿；没有标注、文字、图框。坐标原点在释放圆圆心，舌片朝 +X；图 06-003 的俯视图是它转 180° 的样子。
- 建议（图上没有，是判断）：孔的起割点放在 R{I['rel_r']:g} 靠舌片的一侧，离锁止圆弧远一些。

## 塑料替身

- 平放打印，一个大面贴床，不用支撑；PETG，打实心。{st['ext'][0]:.1f} × {st['ext'][1]:.0f} × {st['ext'][2]:.0f} mm，约 {st['vol'] / 1000 * 1.27:.1f} g（按体积估，没有切片）。
- 只能用来试推入和释放的手感，不能用来量拔出力：塑料的棱边比钢软得多，受力会变形，量出来的数不代表钢板。手感也会和钢板有些出入。
- 替身没有倒角（模型里也没有）。自查：封闭网格，体积 {st['vol'] / 1000:.2f} cm³（模型 {M['vol'] / 1000:.2f}）；贴床的是整个板面，{st['bed'] / 100:.2f} cm²（模型 {M['area'] / 100:.2f}，差在网格把圆弧化成折线，弦差 0.02 mm 以内）；离床的朝下面 {st['over']:.1f} mm²。

## DXF 自查（导出后用 ezdxf 读回，和模型比）

- 闭合：共 {len(loops)} 条轮廓，闭合的 {n_closed} 条。外形 {len(outer)} 段（{nl} 段直线、{na} 段圆弧），孔 {len(inner)} 段圆弧。每个端点都恰好接着另一段的一个端点，接头最大缝隙 {gap:.6f} mm。
- 重线：{len(D)} 段里重复的 {dup} 段，没有一段压在另一段上，两条轮廓不自交、孔在外形里面；没有零长度的线。最短的一段长 {shortest[0]:.2f} mm，是舌片根部一小段 R{sh.get('r', 0):g} 圆弧（模型原样；舌片根部是尖的内角）。
- 内容：只有直线和圆弧（{'没有' if not other else '有'}样条、文字、标注、块），都在 z = 0 的平面上，图层 {"、".join(layers)}。
- 比例：文件单位是毫米（$INSUNITS = {hdr['$INSUNITS']}，格式 {hdr['$ACADVER']} 即 DXF 2000）；外形尺寸和面积与模型相同，是 1:1。

模型一栏取自装配里用的锁板实体（厚 {M['t']:g} mm，体积 {M['vol'] / 1000:.3f} cm³）和接口参数表；单位 mm，“差”是两栏的最大偏差。

| 比对项 | 模型 | DXF 读回 | 差 |
|---|---|---|---|
""" + "\n".join(f"| {a} | {b} | {c} | {f6(d)} |" for a, b, c, d in rows) + f"""

结论：{'DXF 与模型一致，可以用来切割。' if all(ok.values()) else '有不一致的项：' + '、'.join(k for k, v in ok.items() if not v) + '，这份 DXF 先不要用。'}这是文件和模型之间的比对，不是对零件本身的验证；锁板和插头能不能配上，要等第一对打出来试。

重新导出和自查：仓库 `hardware/humanoid-v1/cad/export_latch_dxf.py`。
"""
    open(os.path.join(OUT, F_MD), "w", encoding="utf-8").write(md)
    print("header", hdr, "layers", layers, "other", other)
    print(f"loops {len(loops)} closed {n_closed} outer {len(outer)} ({nl}L+{na}A) inner {len(inner)} gap {gap:.3e} bad_ends {bad}")
    print(f"dup {dup} clear {clear:.4f} shortest {shortest[0]:.4f} valid {poly.is_valid}")
    print(f"bbox dxf {db} model {mb}")
    print(f"area dxf {A:.6f} model {M['area']:.6f} vol/t {M['vol'] / T:.6f}")
    print(f"match worst {worst:.3e} miss {miss} left {left}; cross_err {cross_err:.3e}; arc_err {arc_err:.3e}")
    print("stl", st)
    for r in rows: print("  ", r[0], "|", r[1], "|", r[2], "|", f"{r[3]:.2e}")
    print("OK" if all(ok.values()) else "FAIL: " + ", ".join(k for k, v in ok.items() if not v))
    sys.exit(0 if all(ok.values()) else 1)

if __name__ == "__main__":
    main()
