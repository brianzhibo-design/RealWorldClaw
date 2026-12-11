"""RWC-H1 装配顺序图 RWC-H1-00-008（多张 A3）。每一步一格：已装好的零件画细灰线，本步新装的零件（含螺钉）沿装入方向拉开画粗黑线，箭头表示装入方向。
视图由三维模型消隐投影生成（轴测，不按比例）。    python draw_assembly.py
设计稿，未试制。
"""
import numpy as np
from matplotlib.patches import FancyArrowPatch
from matplotlib.collections import LineCollection
from build123d import Cylinder, Pos, Location, Matrix as BMatrix
import draw_h1 as H
from draw_h1 import D, META, cam, finish, world_shapes
import fasteners_h1 as FH
import h1

YB, ZL = H.YB, H.ZL
PORT = ("socket_", "socket_cap_", "mag_posts_", "latch_plate_", "latch_springs_", "predet_", "btn_", "pcb_a_", "pogo_", "stops_", "dowels_", "mags_a_")
def port(tag): return [p + tag for p in PORT]
def plug(tag): return ["plug_" + tag, "pcb_b_" + tag, "pads_b_" + tag, "mags_b_" + tag]
def sfx(names, s): return [f"{n}_{s}" for n in names]

# (标题, 姿态, 组, 本步新零件, 拉开方向(世界 mm), 本步螺钉组号, 说明, 视向)
ISO_F = (900, 1100, 650); ISO_B = (-900, -1100, 650); ISO_R = (1100, 700, 600)
STEPS = [
    ("1 插座组件（6 个相同）", "rest", "P", ["socket_sr", "latch_plate_sr", "latch_springs_sr", "btn_sr", "predet_sr"], (0, 0, 0), [],
     ["锁板插入插座滑槽，2 只压簧装入弹簧孔；", "释放钮帽粘在锁板舌片；预断开关嵌入开关槽。"], ISO_R),
    ("2 口板与后盖", "rest", "P", ["pcb_a_sr", "pogo_sr", "stops_sr", "dowels_sr", "mags_a_sr", "mag_posts_sr", "socket_cap_sr"], (-40, 0, 0), ["F03i"],
     ["压 M3 热熔螺母；口板组件从背面放入插座腔；", "后盖导柱套压簧和垫片，止口对正盖上。"], ISO_R),
    ("3 腰座与腰口插座", "rest", "T", ["waist_base"] + port("waist"), (0, 0, -40), ["F04", "F09i"],
     ["腰座压入热熔螺母（腹部壳 4、电源板 4）；", "腰口插座组件 4×M3×14 从上方拧紧。"], ISO_F),
    ("4 型材与电子架", "rest", "T", ["rail_r", "rail_l", "board_frame", "pi5", "core_board"], (0, 0, 60), ["F12", "F13", "F14s", "F15s"],
     ["两根 2020 型材 M5×16 拧到腰座；电子架 4×M5×10 + T 型", "螺母挂上型材；树莓派、核心板装 25 mm 铜柱。"], ISO_F),
    ("5 肩架与三个插座", "rest", "T", ["bridge"] + port("neck") + port("sr") + port("sl"), (0, 0, 70), ["F11", "F03"],
     ["肩架套在型材上端，M5×20 拧紧；颈口、左右肩口", "插座组件各 4×M3×12 从肩架内侧拧紧。"], ISO_F),
    ("6 电源板、电池、接线", "rest", "T", ["power_board", "battery"], (0, -50, 0), ["F16s", "F16"],
     ["电源板装 4 根公母铜柱；电池垫 EVA、绑带固定；", "按走线图接 W01–W13，线束扎在型材上。"], ISO_B),
    ("7 前壳", "rest", "T", ["chest_front", "belly_front", "light_strip"], (0, 90, 0), ["F08i"],
     ["前壳柱内压入热熔螺母；灯带导光条卡入胸前槽；", "前上壳、前下壳从前方合上。"], ISO_F),
    ("8 后壳与背部件", "rest", "T", ["chest_back", "belly_back", "carry_handle", "estop", "estop_ring", "power_button", "charge_port", "battery_door"], (0, -90, 0),
     ["F08", "F09", "F10"], ["急停、电源键、充电座先装在后壳；后壳合上，8×M3×12、", "底部 4×M3×10、提手 2×M3×25；最后扣上电池门。"], ISO_B),
    ("9 颈座与偏航舵机", "zero", "H", plug("neck") + ["neck_base", "S7"], (0, 0, -40), ["F01", "F01i"],
     ["颈座压入 4 个热熔螺母，颈口插头 4×M3×10 沉头拧紧；", "S7 装入舵机腔（舵机 ID 预先设为 7）。"], ISO_F),
    ("10 轭架与俯仰舵机", "zero", "H", ["S7_horn", "neck_yoke", "S8"], (0, 0, 50), [],
     ["S7 回零后装舵盘，轭架 4×M2×8 拧到舵盘；", "S8 装入轭架腔（ID 8）。"], ISO_F),
    ("11 头部骨架", "zero", "H", ["S8_horn", "head_frame", "head_camera", "head_display", "head_screen", "head_board", "speaker"], (0, 0, 60), ["F06", "B01"],
     ["骨架左侧板压入 6800 轴承，套上轭架轴台；右侧板 4×M2×8", "拧到 S8 舵盘。装屏、摄像头、头部板、喇叭，接 W20–W26。"], ISO_F),
    ("12 头壳与面罩", "zero", "H", ["head_front", "head_back", "face_plate"], (0, 70, 0), [],
     ["前后壳合上，各 3×M2.5×8 拧入骨架；", "面罩贴 VHB 胶压入面板凹槽。"], ISO_F),
    ("13 肩座", "zero", "A", plug("sr") + ["shoulder_case_r", "arm_board_r", "S1_r"], (-40, 0, 0), ["F01", "F01i"],
     ["肩座压入热熔螺母，肩口插头 4×M3×10 拧紧；", "臂板 2×M2×5；S1（STS3250，ID 1）装入舵机腔。"], ISO_F),
    ("14 肩关节", "zero", "A", ["S1_horn_r", "shoulder_yoke_r", "S2_r"], (50, 0, 0), [],
     ["S1 回零装舵盘，轭架 4×M2×8 拧到舵盘；", "S2（ID 2）装入轭架腔。"], ISO_F),
    ("15 上臂与肘", "zero", "A", ["S2_horn_r", "upper_arm_r", "S3_r"], (0, 0, -60), ["B01"],
     ["上臂对侧压入 6800，套轭架轴台；另一侧 4×M2×8", "拧到 S2 舵盘。S3（ID 3）装入上臂腔。"], ISO_F),
    ("16 前臂", "zero", "A", ["S3_horn_r", "forearm_r", "S4_r", "grip_sleeve_r", "teach_button_r"], (0, 0, -60), ["B01"],
     ["前臂内侧压入 6800 套上臂轴台，外侧拧到 S3 舵盘；", "S4（ID 4）装入；示教键装好后套上 TPU 握持套。"], ISO_F),
    ("17 腕部", "zero", "A", ["S4_horn_r", "wrist_r", "S5_r"], (0, 0, -60), ["B01"],
     ["腕部内侧压入 6800 套前臂轴台，外侧拧到 S4 舵盘；", "S5（ID 5）轴向下装入腕部。"], ISO_F),
    ("18 腕法兰与腕口插座", "zero", "A", ["S5_horn_r", "wrist_flange_r", "wrist_camera_r", "wrist_lens_r"] + port("wr"), (0, 0, -60), ["F05", "F05i"],
     ["腕法兰 4×M2×8 拧到 S5 舵盘，装腕部摄像头；腕口插座", "组件从对接面 4×M3×30 拧入法兰热熔螺母。走 W36–W38。"], ISO_F),
    ("19 夹爪壳体与舵机", "zero", "G", plug("wr") + ["gripper_body_r", "S6_r", "S6_horn_r", "pinion_g_r"], (0, 0, 40), ["F01", "F01i"],
     ["壳体压入热熔螺母，腕口插头 4×M3×10 拧紧；", "S6（ID 6）装入，小齿轮 4×M2×8 拧到舵盘。"], ISO_F),
    ("20 滑轨、滑块与手指", "zero", "G", ["rods_r", "carriage_a_r", "carriage_b_r", "finger_a_r", "load_cell_r", "finger_sheath_a_r", "fingertip_a_r", "finger_b_r", "pad_a_r", "pad_b_r"],
     (0, 0, -50), [], ["滑块压入铜套，光轴穿过滑块压入壳体；两齿条同时啮合", "小齿轮（开口 40 对中）；手指、称重梁、指尖、指垫装好。"], ISO_F),
    ("21 夹爪板与侧盖", "zero", "G", ["gripper_pcb_r", "gripper_cover_r"], (0, -50, 0), [],
     ["夹爪板 2×M2×5，接 W40–W42（称重梁线留 60 mm 自由段）；", "侧盖 4×M2×6 拧紧。"], ISO_B),
    ("22 车体与前桥", "rest", "C", ["base_body", "front_beam", "lidar_cover", "pivot_bearings"], (0, 50, 0), ["F19", "F19n", "F17i"],
     ["车体压入热熔螺母、两只 608；前桥 4×M3×10 从车体内拧，", "螺母在前桥槽内；雷达预留盖 4×M2.5×6。"], ISO_F),
    ("23 后摆桥", "rest", "C", ["rear_beam", "pivot_shaft", "dampers"], (0, -60, 0), ["F23"],
     ["后摆桥对准轴承座，穿 Φ8 轴，两端 M3×8 + 垫片；", "两组减震弹簧 + TPU 块放入限位座。"], ISO_B),
    ("24 轮舱与轮舵机（4 组相同）", "rest", "C", ["pod_fr", "WS_fr", "pod_rr", "WS_rr", "pod_rl", "WS_rl", "pod_fl", "WS_fl"], (60, 0, 0), ["F20", "F20i"],
     ["轮舵机（ID 11–14，轮式模式）从内侧装入轮舱；", "轮舱 4×M3×12 从桥侧板内面拧入。走 W51、W52。"], ISO_F),
    ("25 轮毂与轮胎", "rest", "C", ["WS_horn_fr", "hub_fr", "tire_fr", "WS_horn_rr", "hub_rr", "tire_rr", "WS_horn_rl", "hub_rl", "tire_rl", "WS_horn_fl", "hub_fl", "tire_fl"],
     (60, 0, 0), ["F07", "B02"], ["轮毂压入 6806，套上轮舱轴台，4×M2×12 拧到舵盘；", "TPU 轮胎撑入轮辋两挡边之间。"], ISO_F),
    ("26 底盘板、底板、腰座", "rest", "C", ["chassis_board", "base_bottom", "waist_riser"] + plug("waist"), (0, 0, 50), ["F17", "F18", "F18i", "F02", "F02n"],
     ["底盘板装铜柱，接 W50–W52；底板 4×M3×10；腰座从车体内", "4×M3×10 向上拧；腰口插头 4×M3×10 + 尼龙螺母。"], ISO_F),
    ("27 总装：躯干装上底盘", "rest", "F", "TORSO", (0, 0, 80), [],
     ["躯干腰口对准底盘腰口插头（主键朝前），垂直压下", "听到“咔嗒”锁住；拆时按住腰口释放钮再抬起。"], ISO_F),
    ("28 总装：头部", "rest", "F", "HEAD", (0, 0, 80), [],
     ["头部颈口插头对准颈口，主键朝前压入锁住。", "上电后核心板识别模块、校验后再给模块供电。"], ISO_F),
    ("29 总装：双臂与夹爪", "rest", "F", "ARMS", (80, 0, 0), [],
     ["夹爪先插入腕口；手臂肩口插头对准肩口推入锁住，", "左右臂相同。上电自检：每个关节回零、夹爪开合一次。"], ISO_F),
]
GROUP_MODS = {"P": None, "T": ("torso",), "H": ("head",), "A": ("arm_r",), "G": ("grip_r",), "C": ("chassis",)}
BIG = {"TORSO": ("torso",), "HEAD": ("head",), "ARMS": ("arm_r", "arm_l", "grip_r", "grip_l")}

def hw_solids(pose, gids, insts):
    out = []
    for gid, a, kind, d, L, W, mod, D_ in FH.world_hw(pose):
        if gid not in gids or a not in insts: continue
        W = np.array(W)
        if kind in ("shcs", "bhcs", "pan"):
            dk, k = {"shcs": (1.5 * d + 0.9, d), "bhcs": (1.9 * d, 0.55 * d), "pan": (2.0 * d, 0.7 * d)}[kind]
            s = Pos(0, 0, -k / 2) * Cylinder(dk / 2, k) + Pos(0, 0, L / 2) * Cylinder(d / 2, L)
        elif kind == "csk": s = Pos(0, 0, L / 2) * Cylinder(d / 2, L) + Pos(0, 0, 0.6 * d / 2) * Cylinder(d, 0.6 * d)
        elif kind == "bearing": s = Pos(0, 0, L / 2) * (Cylinder(D_ / 2, L) - Cylinder(d / 2, L))
        elif kind in ("insert", "nut", "standoff"):
            ro = {"insert": 2.1, "nut": 2.9, "standoff": 2.8}[kind]; s = Pos(0, 0, L / 2) * (Cylinder(ro, L) - Cylinder(d / 2, L))
        else: continue
        out.append(h1.apply(s, W))
    return out

def pf_safe(shs, eye, up, key, look, defl):
    try: return D.project_fast(shs, eye, up, key, look_at=look, defl=defl)
    except Exception:
        out = {"vis": [], "hid": []}
        for j, c in enumerate(shs):
            for dd in (defl, defl * 2.5, 0.6):
                try:
                    q = D.project_fast([c], eye, up, f"{key}_{j}_{dd}", look_at=look, defl=dd); out["vis"] += q["vis"]; out["hid"] += q["hid"]; break
                except Exception: pass
        return out

def shapes_of(pose, names):
    return [sh for i, p, mod, sh in world_shapes(pose, skip={"torso_hw"}) if i in names]

def mod_insts(pose, mods):
    return [i for i, p, m, mod, ex in META["instances"][pose] if mod in mods]

def panel(ax, x0, y0, w, h, k, step, done):
    title, pose, grp, new, off, gids, txt, V = step
    if isinstance(new, str):
        newset = mod_insts(pose, BIG[new])
        old = [i for i, p, m, mod, ex in META["instances"][pose] if mod not in BIG[new] and not (new == "ARMS" and mod in ())]
        if new == "TORSO": old = mod_insts(pose, ("chassis",))
        if new == "HEAD": old = mod_insts(pose, ("chassis", "torso"))
        if new == "ARMS": old = mod_insts(pose, ("chassis", "torso", "head"))
    else:
        newset = list(new); old = list(done)
    off = np.array(off, float)
    sh_new = shapes_of(pose, set(newset)) + hw_solids(pose, set(gids), set(newset) | set(old))
    if new == "ARMS":
        R_ = set(mod_insts(pose, ("arm_r", "grip_r")))
        sh_new = [sh.moved(Location(tuple(off if i in R_ else off * np.array([-1, 1, 1])))) for i, p, mod, sh in world_shapes(pose, skip={"torso_hw"}) if i in set(newset)]
    else:
        sh_new = [s.moved(Location(tuple(off))) for s in sh_new]
    sh_old = shapes_of(pose, set(old))
    look = np.mean([[s.center().X, s.center().Y, s.center().Z] for s in (sh_new + sh_old)], axis=0)
    eye = tuple(look + np.array(V, float)); up = (0, 0, 1)
    key = f"asm_step{k:02d}_v2" + ("b" if new == "ARMS" else "")
    pn = pf_safe(sh_new, eye, up, key + "n", tuple(look), 0.15) if sh_new else {"vis": [], "hid": []}
    po = pf_safe(sh_old, eye, up, key + "o", tuple(look), 0.2) if sh_old else {"vis": [], "hid": []}
    allp = pn["vis"] + po["vis"]
    pts = np.vstack([q for q in allp]) if allp else np.zeros((2, 2))
    u0, v0 = pts.min(axis=0); u1, v1 = pts.max(axis=0)
    aw, ah = w - 8, h - 24
    s = min(aw / max(u1 - u0, 1), ah / max(v1 - v0, 1))
    ox = x0 + w / 2 - (u0 + u1) / 2 * s; oy = y0 + 16 + ah / 2 - (v0 + v1) / 2 * s
    tr = lambda q: np.column_stack([ox + q[:, 0] * s, oy + q[:, 1] * s])
    ax.add_collection(LineCollection([tr(q) for q in po["vis"]], colors="0.6", linewidths=D.THIN * 0.8))
    ax.add_collection(LineCollection([tr(q) for q in pn["vis"]], colors="k", linewidths=D.THIN * 1.5))
    if np.linalg.norm(off) > 0 and sh_new:
        f2 = cam(eye, up, look=tuple(look))
        c = np.mean([[q.center().X, q.center().Y, q.center().Z] for q in sh_new], axis=0)
        a = np.array(f2(c)); b = np.array(f2(c - off * 0.75))
        A = (ox + a[0] * s, oy + a[1] * s); B = (ox + b[0] * s, oy + b[1] * s)
        ax.add_patch(FancyArrowPatch(A, B, arrowstyle="-|>", mutation_scale=9, lw=0.9, color="#b3261e", zorder=6))
    ax.plot([x0, x0 + w, x0 + w, x0, x0], [y0, y0, y0 + h, y0 + h, y0], "k", lw=D.THIN)
    D.text(ax, x0 + 2.5, y0 + h - 5.5, title, 3.2)
    for i, t in enumerate(txt): D.fit_text(ax, D.text(ax, x0 + 2.5, y0 + 8.8 - i * 4.4, t, 2.35), w - 5.0)      # 字比框宽时缩小，不压框线
    return newset

def main():
    W_, H_ = 97.0, 90.0
    slots = [(28 + c * W_, 200 - r * H_) for r in range(3) for c in range(4)]
    slots = [p for p in slots if not (p[0] + W_ > 236 and p[1] < 60)]    # 右下角给标题栏
    per = len(slots)
    pages = []; done = {}; nsheet = (len(STEPS) + per - 1) // per
    for pg in range(nsheet):
        fig, ax = D.sheet()
        for j, st in enumerate(STEPS[pg * per:(pg + 1) * per]):
            k = pg * per + j + 1; grp = st[2]
            x0, y0 = slots[j]
            new = panel(ax, x0, y0 + 2, W_ - 2, H_ - 2, k, st, done.get(grp, []))
            done.setdefault(grp, []); done[grp] = done[grp] + list(new)
        D.text(ax, 236, 96, "粗黑线：本步装入的零件与螺钉（沿红色箭头方向装入）；", 2.4)
        D.text(ax, 236, 91, "细灰线：已装好的部分。轴测图，不按比例；紧固件规格见物料清单“五金明细”。", 2.4)
        D.text(ax, 236, 86, "舵机装入前先用调试板设好 ID 并回零（ID：头 7/8，臂 1–5，夹爪 6，轮 11–14）。", 2.4)
        D.text(ax, 236, 81, "设计稿，未试制；装配顺序待首台试装后修订。", 2.4)
        D.title_block(ax, "RWC-H1 装配顺序图", "RWC-H1-00-008", "—", pg + 1, nsheet)
        pages.append(fig)
    finish(None, "RWC-H1-00-008_装配顺序图", pages=pages)

if __name__ == "__main__":
    main()
