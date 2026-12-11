"""RWC-B1 单臂台架第一台：零件表、实例（姿态）、导出、干涉检查。设计值，未试制。
    python b1.py build        # 建全部零件 -> build/brep、stl（打印朝向）、step、build/parts.json
    python b1.py interfere    # 各姿态干涉检查 -> build/interference.csv
"""
import json, math, os, sys, itertools
import numpy as np
from build123d import *
import b1_parts as B
from b1_parts import *          # noqa
import h1                       # 人形装配里的变换与运动学（只读用）

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build"); os.makedirs(os.path.join(BUILD, "brep"), exist_ok=True)
apply, M_frame, M_rot = h1.apply, h1.M_frame, h1.M_rot
PORT_S = h1.PORT["shoulder_r"]
M_WRIST = h1.M_WRIST
M_IDENT = np.eye(4)

# ---------------- 零件表：名称 -> (建模函数, 类型, 颜色, 模块, 名称, 打印朝向) ----------------
_g = {}
def gp(n):
    if "g" not in _g: _g["g"] = B.gripper_parts()
    return _g["g"][n]
_w = {}
def wp(n):
    if "w" not in _w: _w["w"] = B.wipe_parts()
    return _w["w"][n]
_s = {}
def sv(k, which):
    if "s" not in _s: _s["s"] = L.arm_servos()
    return _s["s"][k][0 if which == "body" else 1]
_pa = {}
def pa(i):
    if "a" not in _pa: _pa["a"] = pcb_a()
    return _pa["a"][i]
_pb = {}
def pb(i):
    if "b" not in _pb: _pb["b"] = pcb_b()
    return _pb["b"][i]
def bearing_x(x0, zc):
    return cyl_x(x0, x0 + 5, 0, zc, 9.5) - cyl_x(x0 - 1, x0 + 6, 0, zc, 5.0)
def bearing_y(y0, zc):
    return cyl_y(L.XA, y0, y0 + 5, zc, 9.5) - cyl_y(L.XA, y0 - 1, y0 + 6, zc, 5.0)

PARTS = {
    # 手臂模块
    "shoulder_body": (B.shoulder_body, "print", "body", "arm", "肩座本体", (0, 90, 0)),
    "shoulder_cap": (B.shoulder_cap, "print", "body", "arm", "肩座前盖", (0, -90, 0)),
    "ptfe_s1": (lambda: B.ptfe_ring(17.5, 22.5, x=XS1 + 2.0 + 2.4), "buy", "white", "arm", "推力垫 Φ45/Φ35 x0.5 聚四氟乙烯", None),
    "arm_board": (B.arm_board, "pcb", "pcb", "arm", "臂板（星形供电、总线、识别）", None),
    "shoulder_yoke": (B.shoulder_yoke, "print", "frame", "arm", "肩关节轭架", (0, -90, 0)),
    "s2_keeper": (B.s2_keeper, "print", "frame", "arm", "S2 挡板", (90, 0, 0)),
    "upper_arm": (B.upper_arm, "print", "body", "arm", "上臂", (0, -90, 0)),
    "ua_horn_plate": (B.ua_horn_plate, "print", "frame", "arm", "上臂舵盘夹板", (90, 0, 0)),
    "upper_lid": (lambda: B.lid(ZE, "upper"), "print", "frame", "arm", "上臂内侧盖（带肘被动轴）", (0, 90, 0)),
    "forearm": (B.forearm, "print", "body", "arm", "前臂", (0, -90, 0)),
    "fa_horn_plate": (B.fa_horn_plate, "print", "frame", "arm", "肘舵盘夹板", (0, 90, 0)),
    "fore_lid": (lambda: B.lid(ZWP, "fore"), "print", "frame", "arm", "前臂内侧盖（带腕被动轴）", (0, 90, 0)),
    "grip_sleeve": (B.grip_sleeve_b1, "print", "tpu", "arm", "示教握持套 TPU（背面开口，侧向扣上）", (0, 0, 0)),
    "teach_button": (L.teach_button, "print", "accent", "arm", "示教键帽", (0, 90, 0)),
    "wrist": (B.wrist, "print", "body", "arm", "腕部", (0, 0, 0)),
    "wr_bearing_plate": (B.wr_bearing_plate, "print", "frame", "arm", "腕轴承夹板", (0, 90, 0)),
    "wrist_floor": (B.wrist_floor, "print", "frame", "arm", "腕底板", (180, 0, 0)),
    "ptfe_s5": (lambda: B.ptfe_ring(12.0, 20.0, z=FLOOR[0] - 2.4 - 0.5, axis="z"), "buy", "white", "arm", "推力垫 Φ40/Φ24 x0.5 聚四氟乙烯", None),
    "wrist_flange": (B.wrist_flange, "print", "frame", "arm", "腕法兰", (180, 0, 0)),
    "wrist_camera": (B.wrist_camera, "buy", "pcb2", "arm", "腕部摄像头 OV2735", None),
    "wrist_lens": (B.wrist_lens, "buy", "lens", "arm", "镜头", None),
    "brg_shoulder": (lambda: bearing_y(-28.2, ZS), "buy", "steel", "arm", "6800ZZ 轴承", None),
    "brg_elbow": (lambda: bearing_x(PL[0][0], ZE), "buy", "steel", "arm", "6800ZZ 轴承", None),
    "brg_wrist": (lambda: bearing_x(PL[0][0], ZWP), "buy", "steel", "arm", "6800ZZ 轴承", None),
    # 舵机（S1、S3 为 STS3250，同外形）
    "S1": (lambda: sv(0, "body"), "buy", "servo", "arm", "S1 肩俯仰 STS3250", None),
    "S2": (lambda: sv(1, "body"), "buy", "servo", "arm", "S2 肩侧摆 ST3215", None),
    "S3": (lambda: sv(2, "body"), "buy", "servo", "arm", "S3 肘 STS3250", None),
    "S4": (lambda: sv(3, "body"), "buy", "servo", "arm", "S4 腕俯仰 ST3215", None),
    "S5": (lambda: sv(4, "body"), "buy", "servo", "arm", "S5 腕转 ST3215", None),
    "S1_horn": (lambda: sv(0, "horn"), "buy", "alu", "arm", "舵盘", None),
    "S2_horn": (lambda: sv(1, "horn"), "buy", "alu", "arm", "舵盘", None),
    "S3_horn": (lambda: sv(2, "horn"), "buy", "alu", "arm", "舵盘", None),
    "S4_horn": (lambda: sv(3, "horn"), "buy", "alu", "arm", "舵盘", None),
    "S5_horn": (lambda: sv(4, "horn"), "buy", "alu", "arm", "舵盘", None),
    # 接口（局部坐标）
    "socket_shoulder": (lambda: B.socket_b1("shoulder"), "print", "frame", "port", "插座（肩，编码 180°）", (180, 0, 0)),
    "socket_wrist": (lambda: B.socket_b1("wrist", radial=True), "print", "frame", "port", "插座（腕，编码 315°，径向固定）", (180, 0, 0)),
    "socket_cap": (socket_cap, "print", "frame", "port", "插座后盖", (0, 0, 0)),          # 外平面贴床、导柱朝上；原 (180,0,0) 是导柱尖朝下
    "latch_plate": (latch_plate, "cut", "steel", "port", "锁板 2 mm 304 激光切割", None),
    "latch_springs": (latch_springs, "buy", "steel", "port", "锁板复位压簧", None),
    "predet_switch": (predet_switch, "buy", "dark", "port", "释放预断开关", None),
    "pcb_a": (lambda: pa(0), "pcb", "pcb", "port", "A 面口板", None),
    "pogo": (lambda: pa(1), "buy", "gold", "port", "弹簧顶针 x15（大电流 6、信号 9，长短两种）", None),
    "stops": (lambda: pa(2), "buy", "gold", "port", "止位铜柱 x4", None),
    "dowels": (lambda: pa(3), "buy", "steel", "port", "定位销 Φ2/Φ3", None),
    "mags_a": (lambda: pa(4), "buy", "steel", "port", "磁铁 Φ6x5 N42 x4", None),
    "mag_posts": (mag_posts, "print", "frame", "port", "A 面护板（兼磁铁座）", (0, 0, 0)),          # 贴口板的一面贴床，磁铁窝口和信号区台阶朝上；原 (180,0,0) 窝底成了搭桥
    "plug_shoulder": (lambda: B.plug_b1("shoulder"), "print", "frame", "port", "插头（肩）", (180, 0, 0)),
    "plug_wrist": (lambda: B.plug_b1("wrist"), "print", "frame", "port", "插头（腕）", (180, 0, 0)),
    "pcb_b": (lambda: pb(0), "pcb", "pcb", "port", "B 面焊盘板", None),
    "pads_b": (lambda: pb(1), "buy", "gold", "port", "焊盘", None),
    "mags_b": (lambda: pb(2), "buy", "steel", "port", "磁铁 Φ6x5 N42 x4", None),
    "btn_shoulder": (lambda: latch_button(10.5), "print", "accent", "port", "释放钮（肩）", (0, 0, 0)),
    "btn_wrist": (lambda: latch_button(8.5), "print", "accent", "port", "释放钮（腕）", (0, 0, 0)),
    # 夹爪模块（局部）
    "gripper_body": (lambda: gp("gripper_body"), "print", "body", "gripper", "夹爪壳体", (180, 0, 0)),
    "gripper_cover": (lambda: gp("gripper_cover"), "print", "body", "gripper", "夹爪侧盖（带 S6 压块）", (90, 0, 0)),
    "carriage_a": (lambda: gp("carriage_a"), "print", "frame", "gripper", "滑块 A（带齿条）", (0, 0, 0)),
    "carriage_b": (lambda: gp("carriage_b"), "print", "frame", "gripper", "滑块 B（带齿条）", (0, 0, 0)),
    "finger_a": (lambda: gp("finger_a"), "print", "body", "gripper", "力传感手指根", (0, 90, 0)),
    "finger_sheath_a": (lambda: gp("finger_sheath_a"), "print", "body", "gripper", "力传感手指指套", (0, 0, 0)),
    "fingertip_a": (lambda: gp("fingertip_a"), "print", "body", "gripper", "力传感手指指尖", (0, 90, 0)),
    "finger_b": (lambda: gp("finger_b"), "print", "body", "gripper", "手指 B", (0, 90, 0)),
    "pad_a": (lambda: gp("pad_a"), "print", "tpu", "gripper", "指垫 TPU", (0, 90, 0)),
    "pad_b": (lambda: gp("pad_b"), "print", "tpu", "gripper", "指垫 TPU", (0, 90, 0)),
    "pinion_g": (lambda: gp("pinion_g"), "print", "frame", "gripper", "小齿轮 m1 z20", (90, 0, 0)),
    "rods": (lambda: gp("rods"), "buy", "steel", "gripper", "Φ4 光轴 x2", None),
    "load_cell": (lambda: gp("load_cell"), "buy", "alu", "gripper", "称重梁 1 kg", None),
    "gripper_pcb": (lambda: gp("gripper_pcb"), "pcb", "pcb", "gripper", "夹爪板", None),
    "S6": (lambda: gp("S6"), "buy", "servo", "gripper", "S6 夹爪 ST3215", None),
    "S6_horn": (lambda: gp("S6_horn"), "buy", "alu", "gripper", "舵盘", None),
    # 擦拭模块（局部）
    "wipe_body": (lambda: wp("wipe_body"), "print", "body", "wipe", "擦拭模块壳体", (180, 0, 0)),
    "wipe_tpu": (lambda: wp("wipe_tpu"), "print", "tpu", "wipe", "顺应软层 TPU", (0, 0, 0)),
    "wipe_pad": (lambda: wp("wipe_pad"), "buy", "pad", "wipe", "擦拭垫（魔术贴）", None),
    "wipe_pcb": (lambda: wp("wipe_pcb"), "pcb", "pcb", "wipe", "识别小板", None),
    # 台架
    "bench_block": (B.bench_block, "print", "frame", "bench", "肩口座", (0, 90, 0)),
    "beam_A": (lambda: B.extrusion("A"), "buy", "alu", "bench", "2040 型材 300（底梁 A）", None),
    "beam_B": (lambda: B.extrusion("B"), "buy", "alu", "bench", "2040 型材 260（底梁 B）", None),
    "beam_T": (lambda: B.extrusion("T"), "buy", "alu", "bench", "2040 型材 475（立柱）", None),
    "beam_M": (lambda: B.extrusion("M"), "buy", "alu", "bench", "2020 型材 650（摄像头立杆）", None),
    "beam_C": (lambda: B.extrusion("C"), "buy", "alu", "bench", "2020 型材 300（摄像头横杆）", None),
    "scene_cam_housing": (B.scene_cam_housing, "print", "frame", "bench", "场景摄像头壳", (0, 0, 0)),
    "scene_camera": (B.scene_camera, "buy", "pcb2", "bench", "场景摄像头 OV2710", None),
    "ctrl_box": (B.ctrl_box, "print", "frame", "bench", "电控盒", (0, 0, 0)),
    "ctrl_lid": (B.ctrl_lid, "print", "frame", "bench", "电控盒盖", (0, 0, 0)),
    "pi5": (B.pi5_dummy, "buy", "pcb2", "bench", "树莓派 5（示意）", None),
    "psu": (B.psu_dummy, "buy", "steel", "bench", "开关电源 LRS-350-12（示意）", None),
    "psu_bracket": (lambda: B.psu_bracket(-150.0), "print", "frame", "bench", "电源压板", (0, 0, 0)),
    "estop_box": (B.estop_box, "print", "yellow", "bench", "急停盒", (180, 0, 0)),
    "led_box": (B.led_box, "print", "body", "tool", "LED 同步板盒（正面即靶标黑框）", (0, 0, 0)),
    "led_lid": (B.led_lid, "print", "body", "tool", "LED 同步板盒盖", (180, 0, 0)),
    "so_cam_clamp": (B.so_cam_clamp, "print", "body", "tool", "转接件：腕部相机座（SO-101）", (0, 0, 0)),
    "so_clamp_strap": (B.so_clamp_strap, "print", "body", "tool", "转接件：夹箍压条（SO-101）", (0, 0, 0)),
    "so_force_clamp": (B.so_force_clamp, "print", "body", "tool", "转接件：力觉指座（SO-101）", (0, 0, 0)),
    "so_force_pad": (B.so_force_pad, "print", "tpu", "tool", "转接件：指垫（SO-101）", (0, 0, 0)),
    "so_scene_cam": (B.so_scene_cam, "print", "body", "tool", "场景相机壳和 45° 座（SO-101 台架）", (0, 0, 0)),
    "led_pcb": (B.led_pcb_dummy, "buy", "pcb", "tool", "LED 同步板（洞洞板：44 LED + 6 x 74HCT595）", None),
    "estop": (B.estop_button, "buy", "red", "bench", "急停按钮 22 mm", None),
    "reset_btn": (B.reset_button, "buy", "green", "bench", "复位按钮 22 mm", None),
    "g_clamp": (lambda: B.g_clamp(-60.0), "buy", "dark", "bench", "G 字夹 75 mm", None),
    "table": (B.table_slab, "ref", "wood", "ref", "桌面（参考）", None),
    "work_platform": (B.work_platform, "ref", "wood", "ref", "工作台面（自备，参考）", None),
}

# ---------------- 实例 ----------------
LINK_PARTS = [
    ["shoulder_body", "shoulder_cap", "ptfe_s1", "arm_board", "S1"],
    ["S1_horn", "shoulder_yoke", "s2_keeper", "S2"],
    ["S2_horn", "upper_arm", "ua_horn_plate", "upper_lid", "S3", "brg_shoulder"],
    ["S3_horn", "forearm", "fa_horn_plate", "fore_lid", "S4", "grip_sleeve", "teach_button", "brg_elbow"],
    ["S4_horn", "wrist", "wr_bearing_plate", "wrist_floor", "S5", "ptfe_s5", "brg_wrist"],
    ["S5_horn", "wrist_flange", "wrist_camera", "wrist_lens"],
]
PORT_A = ["socket_cap", "latch_plate", "latch_springs", "predet_switch", "pcb_a", "pogo", "stops", "dowels", "mags_a", "mag_posts"]
PORT_B = ["pcb_b", "pads_b", "mags_b"]
GRIP = ["gripper_body", "gripper_cover", "carriage_a", "carriage_b", "finger_a", "finger_sheath_a", "fingertip_a", "finger_b",
        "pad_a", "pad_b", "pinion_g", "rods", "load_cell", "gripper_pcb", "S6", "S6_horn"]
WIPE = ["wipe_body", "wipe_tpu", "wipe_pad", "wipe_pcb"]
BENCH = ["bench_block", "beam_A", "beam_B", "beam_T", "beam_M", "beam_C", "scene_cam_housing", "scene_camera", "ctrl_box", "ctrl_lid", "pi5",
         "psu", "estop_box", "estop", "reset_btn"]
SV_GRIP = {"open": 40}
LIMITS = {"S1": (-30, 120), "S2": (-20, 10), "S3": (0, 105), "S4": (-70, 70), "S5": (-90, 90)}   # 软件限位（度），由干涉扫描确定
POSES = {   # q: S1..S5（度，右臂约定：S1 正 = 向前抬；S3 正 = 屈肘；S4 正 = 腕向前；S5 腕转）
    "zero":   dict(q=[0, 0, 0, 0, 0], tool="gripper"),
    "ready":  dict(q=[35, 0, 85, 40, 0], tool="gripper"),
    "reach":  dict(q=[62, 0, 70, 38, 0], tool="gripper"),
    "wipe":   dict(q=[50, 0, 90, 30, 0], tool="wipe"),
    "hold":   dict(q=[90, 0, 0, 0, 0], tool="gripper"),
    "s1_hi":  dict(q=[120, 0, 0, 0, 0], tool="gripper"),
    "s1_lo":  dict(q=[-30, 0, 0, 0, 0], tool="gripper"),
    "s2_out": dict(q=[0, -20, 0, 0, 0], tool="gripper"),
    "s2_out_up": dict(q=[90, -20, 0, 0, 0], tool="gripper"),
    "s3_hi":  dict(q=[30, 0, 105, 0, 0], tool="gripper"),
    "s4_hi":  dict(q=[30, 0, 60, 70, 0], tool="gripper"),
    "s4_lo":  dict(q=[60, 0, 40, -70, 0], tool="gripper"),
    "s5_hi":  dict(q=[35, 0, 85, 40, 90], tool="gripper"),
    "s5_lo":  dict(q=[35, 0, 85, 40, -90], tool="gripper"),
    "floor":  dict(q=[48, 0, 62, 60, 0], tool="gripper"),
}
def instances(pose="zero", explode=0.0, tool=None):
    """返回 [(实例名, 零件名, 4x4, 模块, 关节号)]。"""
    P_ = POSES[pose]; q = P_["q"]; tool = tool or P_["tool"]
    Ts = h1.arm_links(q)
    out = []
    for k, names in enumerate(LINK_PARTS):
        for n in names: out.append((n, n, Ts[k], "arm", k))
    out.append(("plug_shoulder", "plug_shoulder", Ts[0] @ PORT_S, "arm", 0))
    for n in PORT_B: out.append((n + "_sh", n, Ts[0] @ PORT_S, "arm", 0))
    Wl = Ts[5] @ h1.M_frame((L.XA, 0, ZSP), (1, 0, 0), (0, 0, -1))
    out.append(("socket_wrist", "socket_wrist", Wl, "arm", 5))
    for n in PORT_A: out.append((n + "_wr", n, Wl, "arm", 5))
    out.append(("btn_wrist", "btn_wrist", Wl, "arm", 5))
    Mt = Ts[5] @ M_WRIST
    if tool == "gripper":
        out.append(("plug_wrist_g", "plug_wrist", Mt, "gripper", 6))
        for n in PORT_B: out.append((n + "_g", n, Mt, "gripper", 6))
        for n in GRIP: out.append((n, n, Mt, "gripper", 6))
    elif tool == "wipe":
        out.append(("plug_wrist_w", "plug_wrist", Mt, "wipe", 6))
        for n in PORT_B: out.append((n + "_w", n, Mt, "wipe", 6))
        for n in WIPE: out.append((n, n, Mt, "wipe", 6))
    # 台架一侧肩口
    out.append(("socket_shoulder", "socket_shoulder", PORT_S, "bench", -1))
    for n in PORT_A: out.append((n + "_sh", n, PORT_S, "bench", -1))
    out.append(("btn_shoulder", "btn_shoulder", PORT_S, "bench", -1))
    for n in BENCH: out.append((n, n, M_IDENT, "bench", -1))
    out.append(("psu_bracket_1", "psu_bracket", M_IDENT, "bench", -1))
    out.append(("psu_bracket_2", "psu_bracket", h1.M_t(120.0, 0, 0), "bench", -1))
    out.append(("g_clamp_1", "g_clamp", M_IDENT, "bench", -1))
    out.append(("g_clamp_2", "g_clamp", h1.M_t(130.0, 0, 0), "bench", -1))
    out.append(("table", "table", M_IDENT, "ref", -1))
    out.append(("work_platform", "work_platform", M_IDENT, "ref", -1))
    return out

_solid = {}
def solid(name):
    if name in _solid: return _solid[name]
    f = os.path.join(BUILD, "brep", name + ".brep")
    if os.path.exists(f):
        s = import_brep(f)
    else:
        s = PARTS[name][0]()
        export_brep(s, f)
    _solid[name] = s
    return s
def world(pose="zero", tool=None, skip=()):
    return [(i, p, mod, apply(solid(p), M)) for i, p, M, mod, k in instances(pose, tool=tool) if p not in skip]

# ---------------- 紧固件（世界坐标，零位） ----------------
PORT_SCR = [(27.5 * math.cos(math.radians(a)), 27.5 * math.sin(math.radians(a))) for a in B.PSCR_ANG]
def ensure_hw():
    """紧固件登记表由零件函数运行时填写；零件走缓存时表是空的，这里把全部零件函数跑一遍补齐（去重）。"""
    if B.HW: return
    done = set()
    for name, row in PARTS.items():
        fn = row[0]
        if fn in done: continue
        done.add(fn)
        try: fn()
        except Exception as e: print("ensure_hw 跳过", name, repr(e)[:80])
    seen, uniq = set(), []
    for h in B.HW:
        k = (h["gid"], h["part"], tuple(round(v, 2) for v in h["p"]))
        if k in seen: continue
        seen.add(k); uniq.append(h)
    B.HW[:] = uniq
    if not B.HW: raise RuntimeError("紧固件登记表为空")
def hw_world(pose="zero", tool=None):
    """返回 [(组号, 宿主实例, 种类, 规格, 长度, 头部点, 方向, 说明, 关节号)]。"""
    ensure_hw()
    inst = {i: (p, M, k) for i, p, M, mod, k in instances(pose, tool=tool)}
    hosts_of = {}
    for i, (p, M, k) in inst.items(): hosts_of.setdefault(p, []).append(i)   # 同一零件装多件（如电源压板 x2）时逐件列出
    out = []
    for h in B.HW:
        for i in hosts_of.get(h["part"], []):
            p, M, k = inst[i]
            P = (M @ np.array([*h["p"], 1.0]))[:3]; D = M[:3, :3] @ np.array(h["d"])
            out.append((h["gid"], i, h["kind"], h["size"], h["L"], P, D, h["note"], k))
    # 插头 4 x M3 沉头（插头法兰 -> 模块壳热熔螺母）、插座后盖（台架侧 4 x M3 从后盖穿到插座热熔螺母；腕口后盖不需螺钉）
    for tag, Mi, gid, note, k in (("plug_shoulder", inst["plug_shoulder"][1], "B01", "肩口插头 → 肩座本体", 0),
                                  ("plug_wrist", inst.get("plug_wrist_g", inst.get("plug_wrist_w", (None, None, 6)))[1], "B60", "腕口插头 → 模块壳体", 6)):
        if Mi is None: continue
        for (u, v) in PORT_SCR:
            P = (Mi @ np.array([u, v, 0.0, 1]))[:3]; D = Mi[:3, :3] @ np.array([0, 0, 1.0])
            out.append((gid, tag, "csk", "M3", 10, P, D, note, k))
    return out

# ---------------- 建模 / 导出 ----------------
def build():
    os.makedirs(os.path.join(HERE, "..", "stl"), exist_ok=True); os.makedirs(os.path.join(HERE, "..", "step"), exist_ok=True)
    meta = {"parts": {}, "instances": {}}
    for n, (fn, kind, color, mod, desc, rot) in PARTS.items():
        s = solid(n)
        bb = s.bounding_box()
        meta["parts"][n] = dict(kind=kind, color=color, module=mod, desc=desc, volume_cm3=round(s.volume / 1000, 2),
                                bbox=[round(bb.size.X, 1), round(bb.size.Y, 1), round(bb.size.Z, 1)], print_rot=rot)
        if kind == "print":
            sp = s.rotate(Axis.X, rot[0]).rotate(Axis.Y, rot[1]).rotate(Axis.Z, rot[2])
            b2 = sp.bounding_box(); sp = sp.moved(Location((-b2.min.X, -b2.min.Y, -b2.min.Z)))
            export_stl(sp, os.path.join(HERE, "..", "stl", f"{n}.stl"), tolerance=0.02, angular_tolerance=0.15)
            export_step(s, os.path.join(HERE, "..", "step", f"{n}.step"))
            b3 = sp.bounding_box(); meta["parts"][n]["print_bbox"] = [round(b3.size.X, 1), round(b3.size.Y, 1), round(b3.size.Z, 1)]
    for pose in POSES:
        meta["instances"][pose] = [(i, p, M.tolist(), mod, k) for i, p, M, mod, k in instances(pose)]
    meta["instances"]["wipe_zero"] = [(i, p, M.tolist(), mod, k) for i, p, M, mod, k in instances("zero", tool="wipe")]
    json.dump(meta, open(os.path.join(BUILD, "parts.json"), "w"), ensure_ascii=False, indent=0)
    # 待机姿态总装 STEP
    shp = [s for i, p, mod, s in world("ready") if mod != "ref"]
    export_step(Compound(children=shp), os.path.join(HERE, "..", "step", "B1_assembly_ready.step"))
    print("parts", len(PARTS))

# ---------------- 干涉 ----------------
CONTACT_OK = {("wrist_camera", "wrist_lens"), ("scene_camera", "scene_cam_housing")}   # 外购件自身组合
def common_vol(a, b):
    try:
        c = a & b
        return c.volume if c else 0.0
    except Exception:
        return -1.0
def interfere(pose, tool=None, thr=1.0):
    W = [(i, p, mod, s, s.bounding_box()) for i, p, mod, s in world(pose, tool=tool) if mod != "ref" or p == "work_platform"]
    rows = []
    for (i1, p1, m1, s1, b1), (i2, p2, m2, s2, b2) in itertools.combinations(W, 2):
        if b1.max.X < b2.min.X or b2.max.X < b1.min.X or b1.max.Y < b2.min.Y or b2.max.Y < b1.min.Y or b1.max.Z < b2.min.Z or b2.max.Z < b1.min.Z: continue
        if (i1, i2) in CONTACT_OK or (i2, i1) in CONTACT_OK: continue
        v = common_vol(s1, s2)
        if v > thr or v < 0: rows.append((pose, i1, i2, round(v, 1)))
    return rows

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "build": build()
    elif cmd == "interfere":
        import csv
        poses = sys.argv[2:] or list(POSES)
        allr = []
        for ps in poses:
            r = interfere(ps); allr += r
            print(ps, len(r)); [print("   ", x) for x in r[:40]]
        with open(os.path.join(BUILD, "interference.csv"), "w", newline="") as f:
            csv.writer(f).writerows([("姿态", "零件 1", "零件 2", "重叠 mm3")] + allr)
