"""RWC-H1 第一版人形：零件表、装配（运动学姿态、爆炸）、导出。设计稿，未试制、未实测。
    python h1.py            -> build/asm/*.stl（建模坐标）、build/parts.json（实例变换）、stl/（打印朝向）、step/
零件只建一次，按实例矩阵放到各处：左臂 = 右臂零件绕 Y 轴转 180° 安装（插座同一零件，按钮仍朝前），左右轮舱同一零件。
"""
import json, math, os, sys
import numpy as np
from build123d import *
from h1_base import *
import h1_torso as T
import h1_limbs as L

# ---------------- 4x4 变换 ----------------
def M_t(x=0, y=0, z=0):
    m = np.eye(4); m[:3, 3] = (x, y, z); return m
def M_rot(axis, ang, origin=(0, 0, 0)):
    a = np.array(axis, float); a /= np.linalg.norm(a); t = math.radians(ang)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    R = np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * K @ K
    m = np.eye(4); m[:3, :3] = R; o = np.array(origin, float); m[:3, 3] = o - R @ o; return m
def M_frame(origin, xdir, zdir):
    x = np.array(xdir, float); z = np.array(zdir, float); y = np.cross(z, x)
    m = np.eye(4); m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, y, z, origin; return m
def to_b3d(m):
    return Matrix([list(map(float, r)) for r in m])
def apply(shape, m):
    return shape.transform_shape(to_b3d(m))

PORT = {
    "neck": M_frame((0, 0, ZN), (0, 1, 0), (0, 0, 1)),
    "waist": M_frame((0, 0, ZW), (0, 1, 0), (0, 0, -1)),
    "shoulder_r": M_frame((PX, 0, ZS), (0, 1, 0), (1, 0, 0)),
}
ZL = P["ZL"]
Y_BODY = -20.0
CLIMB_H = 25.0                                   # 越障示意：右前轮压上 25 mm 门槛                                   # 上身相对底盘中心后移量
M_LEFT = M_rot((0, 1, 0), 180, (0, 0, ZS))                     # 左臂安装：绕过肩轴高度的 Y 轴转 180°
PORT["shoulder_l"] = M_LEFT @ PORT["shoulder_r"]
M_WRIST = M_frame((XA, 0, ZSP), (1, 0, 0), (0, 0, -1))

# ---------------- 运动学 ----------------
ARM_AX = [((1, 0, 0), (0, 0, ZS)), ((0, 1, 0), (XA, 0, ZS)), ((1, 0, 0), (0, 0, ZE)), ((1, 0, 0), (0, 0, ZWP)), ((0, 0, 1), (XA, 0, 0))]
def arm_links(q):
    """q: 右臂约定的 5 个关节角（度）。返回 link0..5 的变换（右臂零位坐标 -> 世界）。"""
    Ts = [np.eye(4)]
    m = np.eye(4)
    for (ax, o), a in zip(ARM_AX, q):
        m = m @ M_rot(ax, a, o); Ts.append(m)
    return Ts
def left_q(q):
    return [180 - q[0], q[1], -q[2], -q[3], q[4] + 180]
NECK_AX = [((0, 0, 1), (0, 0, 0)), ((1, 0, 0), (0, 0, L.Z_PITCH))]
ROCK_AX = ((0, 1, 0), (0, 0, 85))

GRIP_MAX = L.G["open_max"]
POSES = {
    "zero":  dict(r=[0, 0, 0, 0, 0], l=[0, 0, 0, 0, 0], neck=[0, 0], rock=0, grip=40),
    "rest":  dict(r=[12, -4, 48, 22, 0], l=[12, -4, 48, 22, 0], neck=[0, -4], rock=0, grip=30),
    "reach": dict(r=[62, -6, 28, 0, 0], l=[18, -4, 52, 20, 0], neck=[-12, -14], rock=0, grip=50),
    "hold":  dict(r=[90, 0, 0, 0, 0], l=[12, -4, 48, 22, 0], neck=[0, -10], rock=0, grip=50),
    "climb": dict(r=[12, -4, 48, 22, 0], l=[12, -4, 48, 22, 0], neck=[0, -8], rock="climb", grip=30),
    "step":  dict(r=[12, -4, 48, 22, 0], l=[12, -4, 48, 22, 0], neck=[0, -8], rock=6, grip=30),
}

def climb_solution(h=25.0):
    """右前轮压上高 h 的门槛、其余三轮着地时的车体姿态（准静态几何）。返回 (整机变换, 摆桥相对角)。"""
    X = L.XWS + 4 + P["WHEEL_W"] / 2
    A = np.array([-X, 120.0, 0.0]); B = np.array([0.0, -120.0, 0.0])          # 左前接地点、后桥中点（摆桥中点不动）
    def Mg(t): return M_rot(B - A, t, A)
    lo, hi = -20.0, 20.0
    for _ in range(60):
        t = (lo + hi) / 2; z = (Mg(t) @ np.array([X, 120.0, 0, 1]))[2]
        if (z > h) == ((Mg(hi) @ np.array([X, 120.0, 0, 1]))[2] > h): hi = t
        else: lo = t
    G = Mg(t)
    def zr(phi):
        R = M_rot(ROCK_AX[0], phi, ROCK_AX[1])
        return [(G @ R @ np.array([sx * X, -120.0, 0, 1]))[2] for sx in (1, -1)]
    lo, hi = -15.0, 15.0
    for _ in range(60):
        f = (lo + hi) / 2; a, b = zr(f)
        if (a - b) * ((zr(hi)[0] - zr(hi)[1])) > 0: hi = f
        else: lo = f
    return G, f, zr(f)

# ---------------- 零件表 ----------------
# 每个零件: 建模函数, 类型(print/buy/cut/pcb), 材料/颜色键, 模块, 说明, 打印朝向(Rot 角度) —— 打印朝向只对 print 有效
_gp_cache = {}
def gp(name, w=None):
    k = w
    if k not in _gp_cache: _gp_cache[k] = L.gripper_parts(w)
    return _gp_cache[k][name]
_srv = {}
def srv(group, k, which):
    key = (group, k)
    if key not in _srv:
        if group == "arm": _srv[key] = L.arm_servos()[k]
        elif group == "neck": _srv[key] = L.neck_servos()[k]
        elif group == "wheel": _srv[key] = L.wheel_servo_fr()
    return _srv[key][0 if which == "body" else 1]
_pa = {}
def pa(i):
    if "a" not in _pa: _pa["a"] = pcb_a()
    return _pa["a"][i]
_pb = {}
def pb(i):
    if "b" not in _pb: _pb["b"] = pcb_b()
    return _pb["b"][i]

PARTS = {
    # 躯干
    "chest_front": (lambda: T.torso_shell("chest_front"), "print", "body", "torso", "躯干前上壳", (-90, 0, 0)),
    "chest_back": (lambda: T.torso_shell("chest_back"), "print", "body", "torso", "躯干后上壳", (90, 0, 0)),
    "belly_front": (lambda: T.torso_shell("belly_front"), "print", "body", "torso", "躯干前下壳", (-90, 0, 0)),
    "belly_back": (lambda: T.torso_shell("belly_back"), "print", "body", "torso", "躯干后下壳", (90, 0, 0)),
    "bridge": (T.bridge, "print", "frame", "torso", "肩架（骨架）", (0, 0, 0)),
    "waist_base": (T.waist_base, "print", "frame", "torso", "腰座（骨架）", (0, 0, 0)),
    "battery_door": (T.battery_door, "print", "body", "torso", "电池门", (90, 0, 0)),
    "carry_handle": (T.carry_handle, "print", "accent2", "torso", "提手", (90, 0, 0)),
    "light_strip": (T.light_strip, "print", "clear", "torso", "状态灯导光条（透明 PETG）", (-90, 0, 0)),
    "rail": (lambda: T.rail(1), "buy", "alu", "torso", "2020 铝型材 167 mm", None),
    "estop": (T.estop, "buy", "red", "torso", "急停按钮 22 mm", None),
    "estop_ring": (T.estop_ring, "buy", "yellow", "torso", "急停标识环", None),
    "power_button": (T.power_button, "buy", "steel", "torso", "电源键 16 mm 带灯", None),
    "charge_port": (T.charge_port, "buy", "steel", "torso", "DC5521 充电座", None),
    "battery": (T.battery, "buy", "battery", "torso", "3S2P 18650 电池组", None),
    "power_board": (T.power_board, "pcb", "pcb", "torso", "电源板", None),
    "core_board": (T.core_board, "pcb", "pcb", "torso", "核心板 H 版", None),
    "pi5": (T.pi5, "buy", "pcb2", "torso", "树莓派 5 4 GB + 主动散热器", None),
    "board_frame": (T.board_frame, "print", "frame", "torso", "电子架", (90, 0, 0)),
    "torso_hw": (T.torso_hw, "buy", "steel", "torso", "铜柱与型材螺钉（示意）", None),
    # 接口（局部坐标）
    "socket_shoulder": (lambda: socket_body("shoulder"), "print", "frame", "port", "插座（肩）", (180, 0, 0)),
    "socket_neck": (lambda: socket_body("neck"), "print", "frame", "port", "插座（颈）", (180, 0, 0)),
    "socket_waist": (lambda: socket_body("waist"), "print", "frame", "port", "插座（腰）", (180, 0, 0)),
    "socket_wrist": (lambda: socket_body("wrist"), "print", "frame", "port", "插座（腕）", (180, 0, 0)),
    "socket_cap": (socket_cap, "print", "frame", "port", "插座后盖", (0, 0, 0)),
    "mag_posts": (mag_posts, "print", "frame", "port", "A 面护板（兼磁铁座）", (0, 0, 0)),
    "latch_plate": (latch_plate, "cut", "steel", "port", "锁板 2 mm 304 激光切割", None),
    "latch_springs": (latch_springs, "buy", "steel", "port", "锁板复位弹簧", None),
    "predet_switch": (predet_switch, "buy", "dark", "port", "释放预断开关", None),
    "pcb_a": (lambda: pa(0), "pcb", "pcb", "port", "A 面口板", None),
    "pogo": (lambda: pa(1), "buy", "gold", "port", "弹簧顶针 x15", None),
    "stops": (lambda: pa(2), "buy", "gold", "port", "止位铜柱 x4", None),
    "dowels": (lambda: pa(3), "buy", "steel", "port", "定位销 Φ2/Φ3", None),
    "mags_a": (lambda: pa(4), "buy", "steel", "port", "磁铁 Φ6x5 x4", None),
    "plug_shoulder": (lambda: plug_body("shoulder"), "print", "frame", "port", "插头（肩）", (180, 0, 0)),
    "plug_neck": (lambda: plug_body("neck"), "print", "frame", "port", "插头（颈）", (180, 0, 0)),
    "plug_waist": (lambda: plug_body("waist"), "print", "frame", "port", "插头（腰）", (180, 0, 0)),
    "plug_wrist": (lambda: plug_body("wrist"), "print", "frame", "port", "插头（腕）", (180, 0, 0)),
    "pcb_b": (lambda: pb(0), "pcb", "pcb", "port", "B 面焊盘板", None),
    "pads_b": (lambda: pb(1), "buy", "gold", "port", "焊盘（沉金）", None),
    "mags_b": (lambda: pb(2), "buy", "steel", "port", "磁铁 Φ6x5 x4", None),
    "btn_shoulder": (lambda: latch_button(10.5), "print", "accent", "port", "释放钮（肩）", (0, 0, 0)),
    "btn_neck": (lambda: latch_button(24.0), "print", "accent", "port", "释放钮（颈）", (0, 0, 0)),
    "btn_waist": (lambda: latch_button(18.0), "print", "accent", "port", "释放钮（腰）", (0, 0, 0)),
    "latch_plate_p": (lambda: latch_plate(True), "demo", "steel", "port", "锁板（按下位置，演示用）", None),
    "btn_shoulder_p": (lambda: latch_button(10.5, True), "demo", "accent", "port", "释放钮（按下位置，演示用）", None),
    "btn_wrist": (lambda: latch_button(8.5), "print", "accent", "port", "释放钮（腕）", (0, 0, 0)),
    # 头颈
    "neck_base": (L.neck_base, "print", "body", "head", "颈座", (0, 0, 0)),
    "neck_yoke": (L.neck_yoke, "print", "frame", "head", "颈关节", (0, 0, 0)),
    "head_frame": (L.head_frame, "print", "frame", "head", "头部骨架", (0, 90, 0)),
    "head_front": (lambda: L.head_shell(True), "print", "body", "head", "头壳前", (90, 0, 0)),
    "head_back": (lambda: L.head_shell(False), "print", "body", "head", "头壳后", (-90, 0, 0)),
    "face_plate": (L.face_plate, "cut", "face", "head", "面罩 2 mm 茶色亚克力", None),
    "head_camera": (L.head_camera, "buy", "pcb2", "head", "头部摄像头 OV2710", None),
    "head_lens": (L.head_lens, "buy", "lens", "head", "镜头", None),
    "head_display": (L.head_display, "buy", "pcb2", "head", "ESP32-S3 2.8 寸屏板", None),
    "head_screen": (L.head_screen, "buy", "screen", "head", "屏幕显示区", None),
    "speaker": (L.speaker, "buy", "dark", "head", "喇叭 8 Ω 3 W", None),
    "head_board": (L.head_board, "pcb", "pcb", "head", "头部板", None),
    # 手臂
    "shoulder_case": (L.shoulder_case, "print", "body", "arm", "肩座", (0, 90, 0)),
    "shoulder_yoke": (L.shoulder_yoke, "print", "frame", "arm", "肩关节", (0, -90, 0)),
    "upper_arm": (L.upper_arm, "print", "body", "arm", "上臂", (0, 0, 0)),
    "forearm": (L.forearm, "print", "body", "arm", "前臂", (0, 0, 0)),
    "grip_sleeve": (L.grip_sleeve, "print", "tpu", "arm", "示教握持套 TPU", (0, 0, 0)),
    "teach_button": (L.teach_button, "print", "accent", "arm", "示教键帽", (0, 90, 0)),
    "wrist": (L.wrist, "print", "body", "arm", "腕部", (0, 0, 0)),
    "wrist_flange": (L.wrist_flange, "print", "frame", "arm", "腕法兰", (180, 0, 0)),
    "wrist_camera": (L.wrist_camera, "buy", "pcb2", "arm", "腕部摄像头 OV2735", None),
    "wrist_lens": (L.wrist_lens, "buy", "lens", "arm", "镜头", None),
    "arm_board": (L.arm_board, "pcb", "pcb", "arm", "臂板", None),
    "servo": (lambda: servo_body(), "buy", "servo", "arm", "ST3215 舵机", None),
    "servo_horn": (lambda: servo_horn(), "buy", "alu", "arm", "舵盘", None),
    # 夹爪
    "gripper_body": (lambda: gp("gripper_body"), "print", "body", "gripper", "夹爪壳体", (180, 0, 0)),
    "gripper_cover": (lambda: gp("gripper_cover"), "print", "body", "gripper", "夹爪侧盖", (90, 0, 0)),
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
    # 底盘
    "base_body": (L.base_body, "print", "body", "chassis", "底盘车体", (180, 0, 0)),
    "base_bottom": (L.base_bottom, "print", "frame", "chassis", "底盘底板", (0, 0, 0)),
    "front_beam": (L.front_beam, "print", "frame", "chassis", "前桥", (90, 0, 0)),
    "rear_beam": (L.rear_beam, "print", "frame", "chassis", "后摆桥", (-90, 0, 0)),
    "wheel_pod": (L.wheel_pod, "print", "body", "chassis", "轮舱", (0, 90, 0)),
    "wheel_hub": (L.wheel_hub, "print", "frame", "chassis", "轮毂", (0, -90, 0)),
    "tire": (L.tire, "print", "rubber", "chassis", "轮胎 TPU 95A", (0, 90, 0)),
    "waist_riser": (L.waist_riser, "print", "frame", "chassis", "腰座（胯部）", (0, 0, 0)),
    "lidar_cover": (L.lidar_cover, "print", "accent2", "chassis", "雷达预留位盖板", (180, 0, 0)),
    "pivot_shaft": (L.pivot_shaft, "buy", "steel", "chassis", "摆桥轴 Φ8", None),
    "pivot_bearings": (L.pivot_bearings, "buy", "steel", "chassis", "608ZZ x2", None),
    "dampers": (L.dampers, "buy", "steel", "chassis", "减震压簧", None),
    "chassis_board": (L.chassis_board, "pcb", "pcb", "chassis", "底盘板", None),
}

# ---------------- 实例 ----------------
def instances(pose="rest", explode=0.0):
    """返回 [(实例名, 零件名, 4x4 世界变换, 模块, 爆炸方向)]。"""
    Pz = POSES[pose]
    out = []
    def add(inst, part, m, mod, ex=(0, 0, 0)):
        out.append((inst, part, m, mod, ex))
    I_ = np.eye(4)
    # 躯干
    for n, ex in (("chest_front", (0, 1.0, 0.3)), ("chest_back", (0, -1.0, 0.3)), ("belly_front", (0, 1.0, -0.3)), ("belly_back", (0, -1.0, -0.3))):
        add(n, n, I_, "torso", ex)
    for n in ("bridge", "waist_base", "power_board", "core_board", "pi5", "battery", "board_frame", "torso_hw"): add(n, n, I_, "torso")
    add("battery_door", "battery_door", I_, "torso", (0, -1.4, 0)); add("carry_handle", "carry_handle", I_, "torso", (0, -1.2, 0.4))
    add("light_strip", "light_strip", I_, "torso", (0, 1.2, 0.3))
    for n in ("estop", "estop_ring", "power_button"): add(n, n, I_, "torso", (0, -1.4, 0.3))
    add("charge_port", "charge_port", I_, "torso", (0, -1.4, -0.3))
    add("rail_r", "rail", I_, "torso"); add("rail_l", "rail", M_t(-2 * T.RAIL_X, 0, 0), "torso")
    # 接口：插座侧随躯干（或腕），插头侧随模块
    def port_set(tag, code, Mp, sock_mod, btn):
        add(f"socket_{tag}", f"socket_{code}", Mp, sock_mod)
        add(f"socket_cap_{tag}", "socket_cap", Mp, sock_mod); add(f"mag_posts_{tag}", "mag_posts", Mp, sock_mod)
        add(f"latch_plate_{tag}", "latch_plate", Mp, sock_mod); add(f"latch_springs_{tag}", "latch_springs", Mp, sock_mod)
        add(f"predet_{tag}", "predet_switch", Mp, sock_mod); add(f"btn_{tag}", btn, Mp, sock_mod)
        for p in ("pcb_a", "pogo", "stops", "dowels", "mags_a"): add(f"{p}_{tag}", p, Mp, sock_mod)
    def plug_set(tag, code, Mp, mod, ex):
        add(f"plug_{tag}", f"plug_{code}", Mp, mod, ex)
        for p in ("pcb_b", "pads_b", "mags_b"): add(f"{p}_{tag}", p, Mp, mod, ex)
    port_set("neck", "neck", PORT["neck"], "torso", "btn_neck")
    port_set("waist", "waist", PORT["waist"], "torso", "btn_waist")
    port_set("sr", "shoulder", PORT["shoulder_r"], "torso", "btn_shoulder")
    port_set("sl", "shoulder", PORT["shoulder_l"], "torso", "btn_shoulder")
    # 头颈
    yaw, pit = Pz["neck"]
    Mh7 = M_rot(*NECK_AX[0][:1], yaw, NECK_AX[0][1]) if False else M_rot(NECK_AX[0][0], yaw, NECK_AX[0][1])
    Mh8 = Mh7 @ M_rot(NECK_AX[1][0], pit, NECK_AX[1][1])
    EXH = (0, 0, 1.6)
    plug_set("neck", "neck", PORT["neck"], "head", EXH)
    add("neck_base", "neck_base", I_, "head", EXH)
    nsv = L.neck_servos()
    add("S7", "servo", M_frame((0, 0, L.Z_YAW_TOP), (0, -1, 0), (0, 0, 1)), "head", EXH)
    add("S7_horn", "servo_horn", Mh7 @ M_frame((0, 0, L.Z_YAW_TOP), (0, -1, 0), (0, 0, 1)), "head", EXH)
    add("neck_yoke", "neck_yoke", Mh7, "head", EXH)
    add("S8", "servo", Mh7 @ M_frame((17.5, 0, L.Z_PITCH), (0, -1, 0), (1, 0, 0)), "head", EXH)
    add("S8_horn", "servo_horn", Mh8 @ M_frame((17.5, 0, L.Z_PITCH), (0, -1, 0), (1, 0, 0)), "head", EXH)
    for n in ("head_frame", "head_camera", "head_lens", "head_display", "head_screen", "speaker", "head_board"): add(n, n, Mh8, "head", EXH)
    add("head_front", "head_front", Mh8, "head", (0, 0.7, 1.9)); add("head_back", "head_back", Mh8, "head", (0, -0.7, 1.9))
    add("face_plate", "face_plate", Mh8, "head", (0, 1.3, 1.9))
    # 手臂
    SVF = [((L.XS1, 0, ZS), (0, -1, 0), (1, 0, 0)), ((XA, 17.5, ZS), (0, 0, -1), (0, 1, 0)), ((XA + 17.5, 0, ZE), (0, 0, 1), (1, 0, 0)),
           ((XA + 17.5, 0, ZWP), (0, 0, 1), (1, 0, 0)), ((XA, 0, ZWP - 62.0), (1, 0, 0), (0, 0, -1))]
    LINK_OF = {"shoulder_case": 0, "arm_board": 0, "shoulder_yoke": 1, "upper_arm": 2, "forearm": 3, "grip_sleeve": 3, "teach_button": 3, "wrist": 4,
               "wrist_flange": 5, "wrist_camera": 5, "wrist_lens": 5}
    for side, Ms, qq, sx in (("r", np.eye(4), Pz["r"], 1), ("l", M_LEFT, left_q(Pz["l"]), -1)):
        Ts = arm_links(qq)
        EXA = (sx * 1.2, 0, 0)
        plug_set("s" + side, "shoulder", PORT["shoulder_" + side], "arm_" + side, EXA)
        for n, k in LINK_OF.items(): add(f"{n}_{side}", n, Ms @ Ts[k], "arm_" + side, EXA)
        for k, (o, xd, zd) in enumerate(SVF):
            F = M_frame(o, xd, zd)
            add(f"S{k + 1}_{side}", "servo", Ms @ Ts[k] @ F, "arm_" + side, EXA)
            add(f"S{k + 1}_horn_{side}", "servo_horn", Ms @ Ts[k + 1] @ F, "arm_" + side, EXA)
        Mw = Ms @ Ts[5] @ M_WRIST
        port_set("w" + side, "wrist", Mw, "arm_" + side, "btn_wrist")
        EXG = (sx * 1.2, 0, -1.6)
        plug_set("w" + side, "wrist", Mw, "grip_" + side, EXG)
        for n in ("gripper_body", "gripper_cover", "pinion_g", "rods", "gripper_pcb", "carriage_a", "carriage_b", "finger_a", "finger_sheath_a", "fingertip_a", "load_cell", "finger_b", "pad_a", "pad_b"):
            add(f"{n}_{side}", n, Mw, "grip_" + side, EXG)
        add(f"S6_{side}", "servo", Mw @ M_frame((-8.0, 13.0, 30.0), (1, 0, 0), (0, 1, 0)), "grip_" + side, EXG)
        add(f"S6_horn_{side}", "servo_horn", Mw @ M_frame((-8.0, 13.0, 30.0), (1, 0, 0), (0, 1, 0)), "grip_" + side, EXG)
    # 底盘
    EXC = (0, 0, -1.4)
    plug_set("waist", "waist", PORT["waist"], "chassis", EXC)
    for n in ("base_body", "base_bottom", "waist_riser", "front_beam", "lidar_cover", "chassis_board", "pivot_shaft", "pivot_bearings", "dampers"):
        add(n, n, I_, "chassis", EXC)
    GLOBAL = np.eye(4)
    if Pz["rock"] == "climb":
        GLOBAL, rk, _ = climb_solution(CLIMB_H)
    else: rk = Pz["rock"]
    Mr = M_rot(ROCK_AX[0], rk, ROCK_AX[1])
    add("rear_beam", "rear_beam", Mr, "chassis", EXC)
    R180 = M_rot((0, 0, 1), 180)
    WP = {"fr": np.eye(4), "rr": Mr @ M_t(0, -240, 0), "rl": Mr @ R180, "fl": R180 @ M_t(0, -240, 0)}
    WSF = M_frame((L.XWS - 2.0, 120, L.ZAX), (0, 0, 1), (1, 0, 0))
    for k, Mk in WP.items():
        add(f"pod_{k}", "wheel_pod", Mk, "chassis", EXC)
        add(f"WS_{k}", "servo", Mk @ WSF, "chassis", EXC); add(f"WS_horn_{k}", "servo_horn", Mk @ WSF, "chassis", EXC)
        add(f"hub_{k}", "wheel_hub", Mk, "chassis", EXC); add(f"tire_{k}", "tire", Mk, "chassis", EXC)
    # 腰部抬高：底盘以外（含底盘侧腰口插头）整体上移 ZL
    LIFT = M_t(0, Y_BODY, ZL)                     # 并后移 20 mm：上身重心落在前后轮之间的中部
    keep = {"plug_waist", "pcb_b_waist", "pads_b_waist", "mags_b_waist"}
    out = [(i, p, (LIFT @ m if (mod != "chassis" or i in keep) else M_t(0, Y_BODY, 0) @ m if i == "waist_riser" else m), mod, ex) for i, p, m, mod, ex in out]
    out = [(i, p, GLOBAL @ m, mod, ex) for i, p, m, mod, ex in out]
    return out

def build_part(name):
    return PARTS[name][0]()

def main():
    os.makedirs(os.path.join(HERE, "build", "asm"), exist_ok=True)
    os.makedirs(os.path.join(HERE, "stl"), exist_ok=True); os.makedirs(os.path.join(HERE, "step"), exist_ok=True)
    only = sys.argv[1:]
    meta = {"parts": {}, "poses": POSES}
    mp = os.path.join(HERE, "build", "parts.json")
    if os.path.exists(mp) and only: meta = json.load(open(mp))
    for name, (fn, kind, col, mod, desc, prot) in PARTS.items():
        if only and name not in only: continue
        s = fn()
        export_stl(s, os.path.join(HERE, "build", "asm", name + ".stl"), tolerance=0.03, angular_tolerance=0.08)
        c = s.center(CenterOf.MASS); bb = s.bounding_box()
        d = dict(kind=kind, color=col, module=mod, desc=desc, volume_cm3=round(s.volume / 1000, 2), com=[round(c.X, 1), round(c.Y, 1), round(c.Z, 1)],
                 bbox=[round(bb.size.X, 1), round(bb.size.Y, 1), round(bb.size.Z, 1)], valid=bool(s.is_valid))
        if kind == "print":
            pr = Rot(*prot) * s; b2 = pr.bounding_box()
            pr = Pos(-(b2.min.X + b2.max.X) / 2, -(b2.min.Y + b2.max.Y) / 2, -b2.min.Z) * pr
            export_stl(pr, os.path.join(HERE, "stl", name + ".stl"), tolerance=0.02, angular_tolerance=0.1)
            export_step(pr, os.path.join(HERE, "step", name + ".step"))
            d["print_bbox"] = [round(b2.size.X, 1), round(b2.size.Y, 1), round(b2.size.Z, 1)]
        meta["parts"][name] = d
        print(f"{name:18s} {kind:5s} vol={s.volume/1000:8.2f} cm3 bbox={bb.size.X:.0f}x{bb.size.Y:.0f}x{bb.size.Z:.0f} valid={s.is_valid}", flush=True)
    meta["instances"] = {}
    for pose in POSES:
        meta["instances"][pose] = [(i, p, m.round(4).tolist(), mod, ex) for i, p, m, mod, ex in instances(pose)]
    json.dump(meta, open(mp, "w"), ensure_ascii=False)
    print("WROTE", mp)

if __name__ == "__main__":
    main()
