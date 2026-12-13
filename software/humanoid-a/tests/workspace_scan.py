"""手臂工作空间扫描：关节空间均匀取点做正解，只看肩正前方（x 在肩中心 ±25 mm 内）、工具朝向偏差 10° 以内的姿态，
去掉碰机身的，按离地高度每 25 mm 统计工具尖端能到的 y 范围。结果写进 docs/workspace.json；
kin.WORKSPACE（工具说明、够不到时的提示、使用手册、agent 技能里的“够得着的范围”）按这里的结果填。
跑一次约 2 分钟：python3 -I tests/workspace_scan.py"""
import collections
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from rwc_h1a import kin  # noqa: E402

TOOLS = {"gripper": 108.5, "suction": 96.0, "stylus": 124.0}
COS = math.cos(math.radians(10))
X0 = kin.SHOULDER[0]
out = {"method": "s1 −20…120 步 4°，s2 −30…5 步 5°，s3 0…105 步 3°，s4 −90…90 步 3°；|x−176| ≤ 25 mm；朝向偏差 ≤ 10°；去掉碰机身的",
       "summary_in_kin": kin.WORKSPACE}
for tname, off in TOOLS.items():
    rows = {"down": collections.defaultdict(list), "forward": collections.defaultdict(list)}
    for s1 in range(-20, 121, 4):
        for s2 in range(-30, 6, 5):
            for s3 in range(0, 106, 3):
                for s4 in range(-90, 91, 3):
                    q = [s1, s2, s3, s4, 0]
                    c = kin.arm_chain(q, "right", off)
                    p = c["tcp"]
                    if abs(p[0] - X0) > 25:
                        continue
                    z = c["tool_z"]
                    kind = "down" if -z[2] > COS else ("forward" if z[1] > COS else None)
                    if kind and not kin.keep_out_violations(q, "right", off):
                        rows[kind][int(p[2] // 25 * 25)].append(p[1])
    out[tname] = {k: {str(z): [round(min(v)), round(max(v))] for z, v in sorted(r.items())} for k, r in rows.items()}
    for k, r in out[tname].items():
        zs = [int(z) for z in r]
        print(tname, k, "z", min(zs), "…", max(zs) + 25)
        for z, (a, b) in r.items():
            print(f"   z {z}–{int(z) + 25}: y {a}…{b}")
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "workspace.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
