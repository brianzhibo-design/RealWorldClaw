"""RWC-B1 打印计划 + 可制造性规则的自动部分。读 build/parts.json 和 stl/，写 ../docs/打印计划.csv/.md、build/dfm_auto.json。
打印时间是估算：净重 ÷ 出料速率（PETG 约 14 g/h、TPU 约 6 g/h，0.4 喷嘴、0.2 层高、4 圈壁、25% 填充的家用高速机经验值），未切片、未实测。
"""
import csv, json, math, os
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
META = json.load(open(os.path.join(HERE, "build", "parts.json")))
DOCS = os.path.join(HERE, "..", "docs"); os.makedirs(DOCS, exist_ok=True)
FILL, RHO = 0.62, {"PETG": 1.27, "TPU": 1.21}
RATE = {"PETG": 14.0, "TPU": 6.0}
BED = (250.0, 250.0, 250.0)
CODE = {
    "shoulder_body": "RWC-B1-01-001", "shoulder_cap": "RWC-B1-01-002", "shoulder_yoke": "RWC-B1-01-003", "s2_keeper": "RWC-B1-01-004",
    "upper_arm": "RWC-B1-01-005", "ua_horn_plate": "RWC-B1-01-006", "upper_lid": "RWC-B1-01-007", "forearm": "RWC-B1-01-008",
    "fa_horn_plate": "RWC-B1-01-009", "fore_lid": "RWC-B1-01-010", "grip_sleeve": "RWC-B1-01-011", "wrist": "RWC-B1-01-012",
    "wr_bearing_plate": "RWC-B1-01-013", "wrist_floor": "RWC-B1-01-014", "wrist_flange": "RWC-B1-01-015", "teach_button": "RWC-B1-01-016",
    "socket_shoulder": "RWC-B1-02-001", "socket_wrist": "RWC-B1-02-002", "plug_shoulder": "RWC-B1-02-003", "plug_wrist": "RWC-B1-02-004",
    "socket_cap": "RWC-B1-02-005", "mag_posts": "RWC-B1-02-006", "btn_shoulder": "RWC-B1-02-007", "btn_wrist": "RWC-B1-02-008",
    "gripper_body": "RWC-B1-03-001", "gripper_cover": "RWC-B1-03-002", "carriage_a": "RWC-B1-03-003", "carriage_b": "RWC-B1-03-004",
    "finger_a": "RWC-B1-03-005", "finger_sheath_a": "RWC-B1-03-006", "fingertip_a": "RWC-B1-03-007", "finger_b": "RWC-B1-03-008",
    "pad_a": "RWC-B1-03-009", "pad_b": "RWC-B1-03-010", "pinion_g": "RWC-B1-03-012", "wipe_body": "RWC-B1-03-011", "wipe_tpu": "RWC-B1-03-013",
    "bench_block": "RWC-B1-04-001", "scene_cam_housing": "RWC-B1-04-002", "ctrl_box": "RWC-B1-04-003", "ctrl_lid": "RWC-B1-04-006",
    "estop_box": "RWC-B1-04-004", "psu_bracket": "RWC-B1-04-005",
    "led_box": "RWC-B1-04-007", "led_lid": "RWC-B1-04-008",
    "so_cam_clamp": "RWC-B1-05-001", "so_clamp_strap": "RWC-B1-05-002", "so_force_clamp": "RWC-B1-05-003", "so_force_pad": "RWC-B1-05-004", "so_scene_cam": "RWC-B1-05-005",
}
# 第一台数量；批次：0 = 接口试验件（先打先测），1 = 手臂，2 = 夹爪与擦拭模块，3 = 台架
QTY = {"so_clamp_strap": 2, "socket_cap": 2, "mag_posts": 2, "plug_wrist": 2, "psu_bracket": 2}
BATCH0 = {"socket_shoulder": 1, "plug_shoulder": 1, "socket_cap": 1, "mag_posts": 1, "btn_shoulder": 1}   # 试验用一对（拉到破坏），另计
BATCH = {}
for n in CODE:
    if n.startswith("so_"): BATCH[n] = 4
    elif n.startswith(("socket", "plug", "btn", "mag_posts")): BATCH[n] = 1
    elif n in ("bench_block", "scene_cam_housing", "ctrl_box", "ctrl_lid", "estop_box", "psu_bracket", "led_box", "led_lid"): BATCH[n] = 3
    elif n.startswith(("gripper", "carriage", "finger", "fingertip", "pad", "pinion", "wipe")): BATCH[n] = 2
    else: BATCH[n] = 1
SUPPORT = {   # 按打印朝向判断（看 stl/ 与零件图）：外观面是否落在支撑上、是否要支撑
    "shoulder_body": "腔内少量（臂板腔顶）", "shoulder_cap": "无", "shoulder_yoke": "S2 腔顶桥接 25 mm，可不加", "upper_arm": "肩夹板下少量",
    "forearm": "套环下少量", "wrist": "舵盘夹板下少量", "wrist_flange": "摄像头支架下（非外观面）", "socket_shoulder": "锁板槽内（可溶或纸片支撑）",
    "socket_wrist": "锁板槽内", "plug_shoulder": "背撑下方腔内要支撑（从法兰一侧取出）", "plug_wrist": "背撑下方腔内要支撑（从法兰一侧取出）",
    "socket_cap": "无（外平面贴床、导柱朝上）", "mag_posts": "无（贴口板的一面贴床，磁铁窝口朝上）",      # 后按 stl 的朝下面积核过；护板复核后又翻了面
    "gripper_body": "导轨孔、侧盖凸台下", "bench_block": "插座腔底（非外观面）",
    "ctrl_box": "无", "estop_box": "无", "led_box": "正面朝下，无", "led_lid": "无", "so_cam_clamp": "相机板座下少量", "so_clamp_strap": "无", "so_force_clamp": "无", "so_force_pad": "无", "so_scene_cam": "过渡块下少量", "scene_cam_housing": "夹头下",
}

def main():
    rows = []
    for n, code in CODE.items():
        d = META["parts"].get(n)
        if not d: continue
        mat = "TPU" if d["color"] == "tpu" else "PETG"
        q = QTY.get(n, 1)
        g = d["volume_cm3"] * RHO[mat] * FILL
        h = g / RATE[mat] + 0.25                      # +0.25 h 换盘、预热
        pb = d.get("print_bbox") or d["bbox"]
        fit = all(a <= b for a, b in zip(sorted(pb), sorted(BED)))
        rows.append(dict(part=n, code=code, mat=mat, qty=q, batch=BATCH[n], vol=d["volume_cm3"], g=round(g, 1), h=round(h, 2),
                         tot_g=round(g * q, 1), tot_h=round(h * q, 2), bbox="×".join(f"{v:.0f}" for v in pb), fit="是" if fit else "否",
                         support=SUPPORT.get(n, "无或极少"), desc=d["desc"]))
    rows.sort(key=lambda r: (r["batch"], r["code"]))
    b0 = [dict(r, qty=BATCH0[r["part"]], batch=0, tot_g=round(r["g"] * BATCH0[r["part"]], 1), tot_h=round(r["h"] * BATCH0[r["part"]], 2)) for r in rows if r["part"] in BATCH0]
    allr = b0 + rows
    with open(os.path.join(DOCS, "打印计划.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["批次", "代号", "零件", "名称", "材料", "数量", "单件净重 g", "单件时间 h", "合计 g", "合计 h", "打印包络 mm", "能否放进 250 平台", "支撑"])
        for r in allr: w.writerow([r["batch"], r["code"], r["part"], r["desc"], r["mat"], r["qty"], r["g"], r["h"], r["tot_g"], r["tot_h"], r["bbox"], r["fit"], r["support"]])
    tot = {}
    for r in allr:
        t = tot.setdefault(r["batch"], [0, 0, 0, 0.0, 0.0]); t[0] += r["qty"]; t[1 if r["mat"] == "PETG" else 2] += r["tot_g"]; t[3] += r["tot_h"]
    names = {0: "接口试验件（一对肩口，拉到破坏）", 1: "手臂与接口", 2: "夹爪模块与擦拭模块", 3: "台架打印件", 4: "SO-101 转接件"}
    md = "| 批次 | 内容 | 件数 | PETG g | TPU g | 时间 h（估） |\n|---|---|---|---|---|---|\n"
    for k in sorted(tot):
        t = tot[k]; md += f"| {k} | {names[k]} | {t[0]} | {t[1]:.0f} | {t[2]:.0f} | {t[3]:.1f} |\n"
    T = [sum(tot[k][i] for k in tot) for i in range(4)]
    md += f"| 合计 | | {T[0]} | {T[1]:.0f} | {T[2]:.0f} | {T[3]:.1f} |\n"
    det = "| 批次 | 代号 | 名称 | 材料 | 数量 | 单件 g | 单件 h | 包络 mm | 支撑 |\n|---|---|---|---|---|---|---|---|---|\n"
    for r in allr: det += f"| {r['batch']} | {r['code']} | {r['desc']} | {r['mat']} | {r['qty']} | {r['g']} | {r['h']} | {r['bbox']} | {r['support']} |\n"
    json.dump(dict(totals={str(k): v for k, v in tot.items()}, T=T), open(os.path.join(HERE, "build", "print_totals.json"), "w"))
    open(os.path.join(DOCS, "打印计划-表.md"), "w").write("## 汇总\n\n" + md + "\n## 明细\n\n" + det)
    print(md)
    bad = [r for r in allr if r["fit"] == "否"]
    print("不能放进 250 平台：", [(r["part"], r["bbox"]) for r in bad])

if __name__ == "__main__":
    main()
