"""干涉检查：python check_h1.py [pose ...]  -> build/interference_<pose>.csv
对每个姿态的全部实例两两检查：包围盒相交 -> 布尔求交体积；> 1 mm³ 记为干涉。
已知的设计接触（舵盘与零件螺钉面贴合、弹簧顶针压在焊盘上、磁铁吸合面等）体积为 0 或在白名单里注明理由。
"""
import csv, os, sys, time
from multiprocessing import Pool
import numpy as np
from build123d import *
import h1

HERE = os.path.dirname(os.path.abspath(__file__))
_shapes = {}
def part_shape(p):
    if p not in _shapes:
        f = os.path.join(HERE, "build", "brep", p + ".brep")
        if os.path.exists(f): _shapes[p] = import_brep(f)
        else:
            s = h1.build_part(p); os.makedirs(os.path.dirname(f), exist_ok=True); export_brep(s, f); _shapes[p] = s
    return _shapes[p]

def world(inst):
    i, p, m = inst
    return h1.apply(part_shape(p), np.array(m))

def bbox(inst):
    s = world(inst); b = s.bounding_box()
    return (b.min.X, b.min.Y, b.min.Z, b.max.X, b.max.Y, b.max.Z)

def inter(pair):
    a, b = pair
    try:
        v = (world(a) & world(b)).volume
    except Exception as e:
        v = -1.0
    return a[0], b[0], v

# 设计上相连的零件（同一刚体上的螺钉/胶接/压配合面），布尔交体积应为 0；若 > 0 也逐条列出，不在这里跳过。
def main():
    poses = sys.argv[1:] or ["rest"]
    for p in h1.PARTS: part_shape(p)
    for pose in poses:
        t0 = time.time()
        insts = [(i, p, m.tolist()) for i, p, m, mod, ex in h1.instances(pose)]
        with Pool(10) as pool: bbs = pool.map(bbox, insts)
        cand = []
        for x in range(len(insts)):
            for y in range(x + 1, len(insts)):
                A, B = bbs[x], bbs[y]
                if all(A[k] < B[k + 3] - 0.01 and B[k] < A[k + 3] - 0.01 for k in range(3)): cand.append((insts[x], insts[y]))
        with Pool(10) as pool: res = pool.map(inter, cand, chunksize=4)
        COMPLIANT = {"dampers"}       # 减震压簧：摆桥摆动时被压缩，交叠量即压缩量，单独列出
        soft = [r for r in res if r[2] > 1.0 and (r[0] in COMPLIANT or r[1] in COMPLIANT)]
        hits = sorted([r for r in res if (r[2] > 1.0 or r[2] < 0) and r not in soft], key=lambda r: -r[2])
        out = os.path.join(HERE, "build", f"interference_{pose}.csv")
        with open(out, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["实例 A", "实例 B", "交叠体积 mm3"])
            for r in hits: w.writerow([r[0], r[1], round(r[2], 2)])
            for r in soft: w.writerow([r[0], r[1], round(r[2], 2), "弹簧压缩（设计内）"])
        print(f"{pose}: {len(insts)} 实例, {len(cand)} 对包围盒相交, {len(hits)} 对体积>1 mm3, 弹簧压缩 {len(soft)} 处  ({time.time()-t0:.0f}s) -> {out}", flush=True)
        for r in hits[:60]: print(f"  {r[0]:24s} {r[1]:24s} {r[2]:10.1f}")

if __name__ == "__main__":
    main()
