# RWC v2 草案 2x4 接口错位分析
# 只用规范第 2、3 节给出的数：触点坐标、焊盘直径 1.6 / DET 1.0、伸出量 1.1 / 0.7、下沉 0.3。
# 规范没有给顶针头直径，这里作参数扫描：d_t = 0（球头/尖头，点接触）到 1.5 mm（平头/冠头）。
import math, itertools, sys

P = 2.54
NAMES = {1: "VBUS", 2: "DET", 3: "SDA", 4: "SCL", 5: "GND", 6: "AUX1", 7: "AUX2", 8: "ID"}
# A 面坐标（核心顶针），模块焊盘在正确对接时与之重合
POS = {1: (6.19, 8.73), 2: (8.73, 8.73), 3: (11.27, 8.73), 4: (13.81, 8.73),
       5: (6.19, 11.27), 6: (8.73, 11.27), 7: (11.27, 11.27), 8: (13.81, 11.27)}
PAD_R = {k: 0.8 for k in POS}; PAD_R[2] = 0.5
C = (10.0, 10.0)
MOD_GND_NET = {2, 5}  # 模块 DET 焊盘直接接地

def xf(q, th, t):
    c, s = math.cos(th), math.sin(th)
    x, y = q[0] - C[0], q[1] - C[1]
    return (C[0] + c * x - s * y + t[0], C[1] + s * x + c * y + t[1])

def contacts(th, t, rt):
    """返回 {(核心脚 i, 模块焊盘 j)}，平头顶针（半径 rt）与焊盘圆盘有重叠即接触。"""
    out = set()
    mp = {j: xf(POS[j], th, t) for j in POS}
    for i, p in POS.items():
        for j, q in mp.items():
            if math.dist(p, q) < PAD_R[j] + rt - 1e-9:
                out.add((i, j))
    return out

def det_seated(cs):
    return any(i == 2 and j in MOD_GND_NET for i, j in cs)

def id_ok_loose(cs):  # 草案口径：核心 ID 碰到模块 ID
    return (8, 8) in cs

def id_ok_strict(cs):  # 加上：模块地要回到核心 GND，且核心 ID 不同时碰别的焊盘
    return (8, 8) in cs and any(i == 5 and j in MOD_GND_NET for i, j in cs) \
        and not any(i == 8 and j != 8 for i, j in cs)

def wrong(cs):
    """不同网络之间的接触（核心 DET 碰模块 GND 网络算“到位”，不算错接）"""
    return sorted((i, j) for i, j in cs if i != j and not (i == 2 and j in MOD_GND_NET)
                  and not (i == 5 and j in MOD_GND_NET))

def shorts(cs):
    core_pairs, mod_pairs = set(), set()
    byj, byi = {}, {}
    for i, j in cs:
        byj.setdefault(j, []).append(i); byi.setdefault(i, []).append(j)
    for j, l in byj.items():
        for a, b in itertools.combinations(sorted(l), 2):
            core_pairs.add((a, b, j))
    for i, l in byi.items():
        for a, b in itertools.combinations(sorted(l), 2):
            if not ({a, b} <= MOD_GND_NET):
                mod_pairs.add((a, b, i))
    return core_pairs, mod_pairs

def nm(k): return NAMES[k]

# ---------- 1. 整格复现 ----------
def integer_cases(rt=0.0):
    rows = []
    for deg in (0, 90, 180, 270):
        th = math.radians(deg)
        for dc in range(-8, 9):
            for dr in range(-8, 9):
                if deg == 0 and dc == 0 and dr == 0:
                    continue
                cs = contacts(th, (dc * P, dr * P), rt)
                if cs:
                    rows.append((deg, dc, dr, cs))
    return rows

print("== 1. 整格摆法复现（点接触）==")
rows = integer_cases(0.0)
from collections import Counter
cnt = Counter(r[0] for r in rows)
print("总数", len(rows), dict(cnt))
ds = [r for r in rows if det_seated(r[3])]
il = [r for r in rows if id_ok_loose(r[3])]
ist = [r for r in rows if id_ok_strict(r[3])]
both = [r for r in rows if det_seated(r[3]) and id_ok_loose(r[3])]
print("DET 判到位:", len(ds), [(r[0], r[1], r[2]) for r in ds])
print("ID 碰 ID（草案口径）:", len(il), [(r[0], r[1], r[2]) for r in il])
print("ID 可读（含地回路、无并接）:", len(ist))
print("两者同时:", len(both))
vb = [r for r in rows if any(i == 1 and j not in (1,) for i, j in r[3])]
print("核心 VBUS 碰到非 VBUS 焊盘的整格情形:", len(vb))
# 用平头 1.0 再算整格，看是否多出接触
rows10 = integer_cases(0.5)
print("平头 d_t=1.0 时整格情形数", len(rows10), "（整格时接触集合应与点接触相同）",
      all(contacts(math.radians(r[0]), (r[1]*P, r[2]*P), 0.5) == r[3] for r in rows))

# 1x8 对照
print("\n== 1b. 最初 1x8 顺序对照 ==")
order = ["VBUS", "GND", "DET", "ID", "SDA", "SCL", "AUX1", "AUX2"]
n = len(order)
res = []
for rot in (0, 180):
    for d in range(-7, 8):
        if rot == 0 and d == 0: continue
        cs = []
        for i in range(n):  # 核心位置 i
            j_pos = i - d   # 模块哪个位置落在核心 i 上
            if rot == 180:
                j_pos = (n - 1 - i) - d
            if 0 <= j_pos < n:
                cs.append((order[i], order[j_pos]))
        if cs:
            res.append((rot, d, cs))
detc = [r for r in res if any(a == "DET" and b in ("GND", "DET") for a, b in r[2])]
idc = [r for r in res if ("ID", "ID") in r[2]]
print("情形", len(res), "DET 到位", len(detc), "ID 碰 ID", len(idc),
      "同时", len([r for r in res if r in detc and r in idc]),
      "VBUS 碰信号脚", len([r for r in res if any(a == "VBUS" and b not in ("VBUS", "GND", "DET") for a, b in r[2])]))

# ---------- 2. 一个焊盘同时碰两根顶针 / 一根顶针同时碰两个焊盘 ----------
print("\n== 2. 并接（桥接）门槛 ==")
gap_pad = P - 1.6
print("相邻普通焊盘边缘间隙 %.2f mm；DET 焊盘与相邻普通焊盘间隙 %.2f mm" % (gap_pad, P - 0.8 - 0.5))
print("一根平头顶针跨两个普通焊盘的条件：d_t > %.2f mm；跨普通+DET 焊盘：d_t > %.2f mm" % (gap_pad, P - 0.8 - 0.5))
print("一个普通焊盘跨两根正交相邻顶针：d_t > %.2f mm；对角相邻：d_t > %.2f mm" % (2*(P/2-0.8), 2*(P*math.sqrt(2)/2-0.8)))
adj = []
for a, b in itertools.combinations(POS, 2):
    if abs(math.dist(POS[a], POS[b]) - P) < 1e-6:
        adj.append((a, b))
print("正交相邻的核心网络对（可被一个焊盘短接）：", [(nm(a), nm(b)) for a, b in adj])

# 连续扫描：随机/网格姿态，统计并接
def scan_shorts(rt, step_t=0.1, step_deg=3):
    core_found, mod_found = {}, {}
    rng = [x * step_t for x in range(int(-9 / step_t), int(9 / step_t) + 1)]
    for deg in range(0, 360, step_deg):
        th = math.radians(deg)
        for tx in rng:
            for ty in rng:
                cs = contacts(th, (tx, ty), rt)
                if len(cs) < 2: continue
                cp, mpairs = shorts(cs)
                for a, b, j in cp:
                    core_found.setdefault((a, b), set()).add(j)
                for a, b, i in mpairs:
                    mod_found.setdefault((a, b), set()).add(i)
    return core_found, mod_found

for dt in (0.0, 0.5, 0.9, 1.0):
    cf, mf = scan_shorts(dt / 2, step_t=0.1, step_deg=5)
    print("d_t=%.1f：被短接的核心网络对 %d 种 %s" % (dt, len(cf), sorted((nm(a), nm(b)) for a, b in cf)))
    print("        被短接的模块网络对 %d 种 %s" % (len(mf), sorted((nm(a), nm(b)) for a, b in mf)))
