"""由三维模型的紧固件登记表生成五金明细 -> ../docs/五金明细.md。"""
import os, collections
import b1, b1_parts as B
HERE = os.path.dirname(os.path.abspath(__file__))
b1.ensure_hw()
KIND = {"shcs": "内六角圆柱头", "csk": "内六角沉头", "pan": "十字盘头"}
rows = collections.defaultdict(lambda: [0, set()])
seen = set()
for tool in ("gripper", "wipe"):
    for (gid, host, kind, size, L, P, Dd, note, k) in b1.hw_world("zero", tool=tool):
        key0 = (gid, host if gid != "B60" else host + tool, tuple(round(float(v), 1) for v in P))
        if key0 in seen: continue
        seen.add(key0)
        key = (size, L, kind)
        rows[key][0] += 1
        rows[key][1].add(f"{gid} {note}")
for h in B.HW:   # 不装在台架上的工具件（LED 同步板盒）单独计
    if h["part"] in ("led_box", "led_lid"):
        key = (h["size"], h["L"], h["kind"]); rows[key][0] += 1; rows[key][1].add(f"{h['gid']} {h['note']}")
lines = ["# 五金明细（螺钉）", "", "由 `cad/hw_list.py` 从三维模型的紧固件登记表生成。热熔螺母、轴承、推力垫见物料清单。数量为一台，未加备品。", "",
         "| 规格 | 种类 | 数量 | 用在哪（组号） |", "|---|---|---|---|"]
tot = 0
for (size, L, kind), (n, where) in sorted(rows.items()):
    lines.append(f"| {size}×{L:g} | {KIND.get(kind, kind)} | {n} | {'；'.join(sorted(where))} |"); tot += n
lines += ["", f"合计 {tot} 颗。下单时每种多买 20%。"]
open(os.path.join(HERE, "..", "docs", "五金明细.md"), "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
