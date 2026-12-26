"""RWC-B1 装配检查：按装配顺序逐步检查
  1. 每个零件沿装入方向推进时，是否碰到已经装好的零件（每 2 mm 取一个位置）；
  3. 接口零件两两求交（插合状态），有干涉即不通过；
  2. 每颗螺钉的工具通道：从螺钉头沿轴线向外，头部段 3 mm（沉孔直径）+ 扳手杆 60 mm，是否碰到当时已装好的零件；
     直杆不通时再试短 L 形扳手 18 mm（结果标“短扳手”）。
输出 build/asm_check.csv 和 build/asm_check.md。设计值，按三维模型检查，未试装。
"""
import csv, math, os, sys
import numpy as np
from build123d import *
import b1
from b1_parts import CB, CLR

HERE = os.path.dirname(os.path.abspath(__file__))
PORT_A_WR = [n + "_wr" for n in b1.PORT_A]
PORT_A_SH = [n + "_sh" for n in b1.PORT_A]
PORT_B_SH = [n + "_sh" for n in b1.PORT_B]
PORT_B_G = [n + "_g" for n in b1.PORT_B]
WRIST_GRP = ["wrist", "S5", "S5_horn", "wrist_floor", "ptfe_s5", "wrist_flange", "socket_wrist", "btn_wrist", "wrist_camera", "wrist_lens"] + PORT_A_WR
GRIP_GRP = ["plug_wrist_g"] + PORT_B_G + b1.GRIP
GRIP_LATE = [g for g in GRIP_GRP if g.startswith(("finger_sheath", "fingertip", "pad_", "load_cell"))]

X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
def neg(v): return tuple(-a for a in v)
# (编号, 说明, 本步加入的实例, 移动的实例, 装入方向（零件前进方向）, 行程 mm, 本步拧的螺钉组, 所在装配体)
# 螺钉组在模型里的键是 B01、B10…，和物料清单 B01–B14 重名；输出时改写成 S01、S10…
STEPS = [
    ("A1", "肩座本体压入热熔螺母（插头 4、前盖 4、臂板 2）", ["shoulder_body"], [], None, 0, [], "arm"),
    ("A2", "臂板装进肩座 +Y 腔", ["arm_board"], ["arm_board"], neg(X), 30, ["B11"], "arm"),
    ("A3", "S1（已装舵盘、已写 ID 1）从前方推入肩座", ["S1", "S1_horn"], ["S1", "S1_horn"], neg(X), 40, [], "arm"),
    ("A4", "前盖套上 S1 头部，4 x M3 拧紧", ["shoulder_cap"], ["shoulder_cap"], neg(X), 15, ["B10"], "arm"),
    ("A5", "放推力垫，轭架对上 S1 舵盘，4 x M2 从 S2 腔内拧入", ["ptfe_s1", "shoulder_yoke"], ["ptfe_s1", "shoulder_yoke"], neg(X), 12, ["B20"], "arm"),
    ("A6", "S2（已装舵盘、ID 2）从 +Y 推入轭架", ["S2", "S2_horn"], ["S2", "S2_horn"], neg(Y), 40, [], "arm"),
    ("A7", "S2 挡板 2 x M2", ["s2_keeper"], ["s2_keeper"], neg(Y), 10, ["B21"], "arm"),
    ("A8", "上臂（被动侧已压 6800 轴承）沿 +Y 套上轭架的轴", ["upper_arm", "brg_shoulder"], ["upper_arm", "brg_shoulder"], Y, 10, [], "arm"),
    ("A9", "上臂舵盘夹板：4 x M2 到 S2 舵盘、2 x M3 到上臂", ["ua_horn_plate"], ["ua_horn_plate"], neg(Y), 10, ["B22", "B23"], "arm"),
    ("A10", "S3（ID 3）从内侧推入上臂", ["S3", "S3_horn"], ["S3", "S3_horn"], X, 40, [], "arm"),
    ("A11", "上臂内侧盖（带肘被动轴）3 x M2 沉头", ["upper_lid"], ["upper_lid"], X, 15, ["B31"], "arm"),
    ("A12", "前臂（内侧夹板已压 6800）沿 +X 套上肘被动轴", ["forearm", "brg_elbow"], ["forearm", "brg_elbow"], X, 8, [], "arm"),
    ("A13", "肘舵盘夹板：4 x M2 到 S3 舵盘、2 x M3 到前臂套环", ["fa_horn_plate"], ["fa_horn_plate"], neg(X), 10, ["B32", "B33"], "arm"),
    ("A14", "S4（ID 4）从内侧推入前臂", ["S4", "S4_horn"], ["S4", "S4_horn"], X, 40, [], "arm"),
    ("A15", "前臂内侧盖（带腕被动轴）3 x M2 沉头", ["fore_lid"], ["fore_lid"], X, 15, ["B41"], "arm"),
    ("A16", "示教键装进前臂；TPU 握持套从背面开口侧向扣上（不从下往上套，避开 S4 舵盘）", ["teach_button", "grip_sleeve"], ["teach_button"], neg(X), 10, [], "arm"),
    ("W1", "腕部：S5（ID 5）从底面推入", ["wrist", "S5", "S5_horn"], ["S5", "S5_horn"], Z, 40, [], "wrist"),
    ("W2", "推力垫、腕底板 4 x M2 沉头", ["ptfe_s5", "wrist_floor"], ["ptfe_s5", "wrist_floor"], Z, 10, ["B43"], "wrist"),
    ("W3", "腕法兰对上 S5 舵盘，4 x M2 从法兰腔内向上拧", ["wrist_flange"], ["wrist_flange"], Z, 10, ["B50"], "wrist"),
    ("W4", "腕口插座（已装锁板、弹簧、预断开关、口板、磁铁）从下推入法兰，3 x M3 径向", ["socket_wrist"] + PORT_A_WR, ["socket_wrist"] + PORT_A_WR, Z, 30, ["B51"], "wrist"),
    ("W4b", "释放钮从护圈窗口沿径向插入，卡到锁板上", ["btn_wrist"], ["btn_wrist"], neg(X), 15, [], "wrist"),
    ("W5", "腕部摄像头 2 x M2", ["wrist_camera", "wrist_lens"], ["wrist_camera", "wrist_lens"], (0.0, 0.508, 0.861), 10, ["B52"], "wrist"),
    ("A17", "腕部总成从下往上靠到 S4 舵盘，4 x M2 从外侧拧", WRIST_GRP, WRIST_GRP, Z, 30, ["B42"], "arm"),
    ("A18", "腕轴承夹板（已压 6800）沿 +X 套上腕被动轴，2 x M3", ["wr_bearing_plate", "brg_wrist"], ["wr_bearing_plate", "brg_wrist"], X, 10, ["B44"], "arm"),
    ("A19", "肩口插头（已装焊盘板、磁铁）4 x M3 沉头到肩座本体", ["plug_shoulder"] + PORT_B_SH, ["plug_shoulder"] + PORT_B_SH, X, 15, ["B01"], "arm"),
    ("G1", "夹爪模块：侧盖 4 x M2、手指 4 x M2（先拧手指，再装称重传感器和指套）、插头 4 x M3", [g for g in GRIP_GRP if g not in GRIP_LATE], [], None, 0, ["B61", "B62", "B60"], "grip"),
    ("G2", "称重传感器、力传感手指指套、指尖、两片 TPU 指垫", GRIP_LATE, [], None, 0, [], "grip"),
    ("T1", "肩口插座（已装锁板等）从背面 4 x M3 固定到肩口座", ["bench_block", "socket_shoulder", "btn_shoulder"] + PORT_A_SH, ["socket_shoulder", "btn_shoulder"] + PORT_A_SH, neg(X), 30, ["B70"], "block"),
    ("T2", "型材框架；肩口座 4 x M5 + T 型螺母挂到立柱前槽", ["beam_A", "beam_B", "beam_T", "beam_M", "beam_C", "g_clamp_1", "g_clamp_2"] + ["bench_block", "socket_shoulder", "btn_shoulder"] + PORT_A_SH,
     ["bench_block", "socket_shoulder", "btn_shoulder"] + PORT_A_SH, neg(X), 20, ["B71"], "bench"),
    ("T3", "开关电源（现为适配器）、压板 2 x M5；电控盒、急停盒、场景摄像头", ["psu", "psu_bracket_1", "psu_bracket_2", "ctrl_box", "ctrl_lid", "pi5", "estop_box", "estop", "reset_btn", "scene_cam_housing", "scene_camera"],
     [], None, 0, ["B72"], "bench"),
    ("F1", "手臂（肩座本体、前盖、插头）沿 −X 插进台架肩口（磁吸 + 锁板）", None, ["plug_shoulder", "shoulder_body", "shoulder_cap"] + PORT_B_SH, neg(X), 20, [], "final"),
]
KEY_R = {"M2": 0.9, "M3": 1.4, "M5": 2.3}     # 内六角扳手外接圆半径（1.5 / 2.5 / 4 mm）
HEAD_R = {"M2": CB["M2"][0] / 2 - 0.1, "M3": CB["M3"][0] / 2 - 0.1, "M5": CB["M5"][0] / 2 - 0.1}
CSK_R = {"M2": 2.0, "M3": 3.0}

def translate(s, v):
    return s.moved(Location(tuple(float(a) for a in v)))

def tool_solid(P, D, size, kind, L_key):
    D = np.array(D, float); D /= np.linalg.norm(D); P = np.array(P, float)
    back = -D                                           # 工具从螺钉头向外
    rh = CSK_R[size] if kind == "csk" else HEAD_R[size]
    def seg(p0, l, r):
        c = p0 + back * l / 2
        return Location(Plane(origin=tuple(c), z_dir=tuple(back))) * Cylinder(r, l)
    head = seg(P + back * 0.2, 3.0, rh)                 # 螺钉头上方 3 mm（离开头部 0.2 起算）
    key = seg(P + back * 3.2, L_key, KEY_R[size])
    return head + key

# 弹簧件：装入时被导入斜面推开、到位后回弹（设计动作），该步不算碰撞；行程是否够，第 0 批实测
YIELD = {"F1": {"latch_plate_sh": "锁板受弹簧顶住，插头导入斜面把它沿 +Y 推开约 1.2 mm，到位后回弹卡进插头卡槽"}}

def run():
    W = {i: s for i, p, mod, s in b1.world("zero", tool="gripper")}
    HW = b1.hw_world("zero", tool="gripper")
    placed = {"arm": [], "wrist": [], "grip": [], "block": [], "bench": [], "final": []}
    rows = []
    for sid, desc, add, mv, d, dist, screws, grp in STEPS:
        if grp == "final":
            present = [i for g in ("arm", "bench") for i in placed[g]]
        else:
            if add:
                for a in add:
                    if a not in placed[grp]: placed[grp].append(a)
            if grp == "arm" and sid == "A17":
                pass
            present = list(placed[grp])
        if sid == "A17":
            present = [i for i in placed["arm"]]
        # 1. 装入路径
        if mv and d:
            moving = [m for m in mv]
            others = [i for i in (placed["bench"] if grp == "final" else present) if i not in moving]
            others = [i for i in others if i not in YIELD.get(sid, {})]
            worst, where = 0.0, ""
            for m in moving:
                s = W[m]
                for k in range(1, int(dist / 2) + 1):
                    off = np.array(d, float) * (-2.0 * k)    # 从装入前的位置（逆着前进方向）
                    sm = translate(s, off)
                    bm = sm.bounding_box()
                    for o in others:
                        bo = W[o].bounding_box()
                        if bm.max.X < bo.min.X or bo.max.X < bm.min.X or bm.max.Y < bo.min.Y or bo.max.Y < bm.min.Y or bm.max.Z < bo.min.Z or bo.max.Z < bm.min.Z: continue
                        v = b1.common_vol(sm, W[o])
                        if v > 0.5 and v > worst: worst, where = v, f"{m} 在退后 {2 * k} mm 处碰 {o}"
            rows.append((sid, desc, "装入路径", f"方向 {tuple(round(a, 2) for a in d)}，行程 {dist} mm", "通过" if worst <= 0.5 else "不通过", (where if worst > 0.5 else "") + ("；".join(YIELD.get(sid, {}).values()) and ("（弹簧件让位：" + "；".join(YIELD.get(sid, {}).values()) + "）")), round(worst, 1)))
        if grp == "final": continue
        # 2. 螺钉工具通道
        for gid in screws:
            hs = [h for h in HW if h[0] == gid]
            res, note, n_short = [], [], 0
            for (g, host, kind, size, Ln, P, D, nt, k) in hs:
                ok = None
                for L_key, tag in ((60.0, "直杆"), (18.0, "短扳手")):
                    t = tool_solid(P, D, size, kind, L_key)
                    hit, hv = "", 0.0
                    bt = t.bounding_box()
                    for o in present:
                        bo = W[o].bounding_box()
                        if bt.max.X < bo.min.X or bo.max.X < bt.min.X or bt.max.Y < bo.min.Y or bo.max.Y < bt.min.Y or bt.max.Z < bo.min.Z or bo.max.Z < bt.min.Z: continue
                        v = b1.common_vol(t, W[o])
                        if v > 0.3 and v > hv: hit, hv = o, v
                    if not hit:
                        ok = tag; break
                    last = (hit, hv)
                if ok == "短扳手": n_short += 1
                if ok is None: note.append(f"{tuple(round(a, 1) for a in P)} 碰 {last[0]}（{last[1]:.1f}）")
                res.append(ok)
            verdict = "通过" if (hs and all(res)) else "不通过"
            msg = f"{len(hs)} 颗 {hs[0][3]}x{hs[0][4]} {'沉头' if hs[0][2] == 'csk' else ('盘头' if hs[0][2] == 'pan' else '内六角圆柱头')}" if hs else "没有登记的螺钉（按不通过处理）"
            if n_short: msg += f"；其中 {n_short} 颗要用短 L 形扳手"
            rows.append((sid, desc, f"螺钉组 {'S' + gid[1:] if gid.startswith('B') else gid}", msg, verdict, "；".join(note), ""))
    # 3. 接口零件两两求交（插合状态，）：口板、护板、磁铁、销、铜柱、后盖、插座、插头、B 面三层逐对求交，> 0.05 mm3 判不通过
    ALLOW = {("pcb_b", "pads_b")}                 # 焊盘按设计嵌入焊盘板 0.04，不算干涉
    def base(n): return n.rsplit("_", 1)[0] if n.endswith(("_sh", "_wr", "_g")) else n
    IFACE = [("I1", "肩口接口零件两两求交（插合状态）", ["socket_shoulder", "btn_shoulder", "plug_shoulder"] + PORT_A_SH + PORT_B_SH),
             ("I2", "腕口接口零件两两求交（插合状态）", ["socket_wrist", "btn_wrist", "plug_wrist_g"] + PORT_A_WR + PORT_B_G)]
    for sid, desc, names in IFACE:
        names = [n for n in names if n in W]; hits = []
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a_, b_ = names[i], names[j]
                if (base(a_), base(b_)) in ALLOW or (base(b_), base(a_)) in ALLOW: continue
                try: v = (W[a_] & W[b_]).volume
                except Exception: v = -1.0
                if v > 0.05 or v < 0: hits.append((a_, b_, round(v, 2)))
        rows.append((sid, desc, "接口干涉", f"{len(names)} 个零件，{len(names) * (len(names) - 1) // 2} 对", "通过" if not hits else "不通过",
                     "；".join(f"{a_} × {b_} {v} mm3" for a_, b_, v in hits), round(sum(max(v, 0) for *_, v in hits), 2) if hits else ""))
    with open(os.path.join(HERE, "build", "asm_check.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["步骤", "内容", "检查", "说明", "结果", "问题", "重叠 mm3"]); w.writerows(rows)
    md = "| 步骤 | 内容 | 检查 | 说明 | 结果 | 问题 |\n|---|---|---|---|---|---|\n"
    for r in rows: md += f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} |\n"
    open(os.path.join(HERE, "build", "asm_check.md"), "w").write(md)
    bad = [r for r in rows if r[4] != "通过"]
    print(len(rows), "checks,", len(bad), "fail")
    for r in bad: print(r)

if __name__ == "__main__":
    run()
