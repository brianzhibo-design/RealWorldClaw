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

