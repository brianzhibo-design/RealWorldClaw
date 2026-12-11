"""RWC-H1 公用：参数、基本体、H 型接口（插座 A 面 / 插头 B 面）。  设计稿，未实测。
坐标系（整机）：X 向机器人右侧，Y 向前，Z 向上，原点在地面、躯干中轴下方。单位 mm。
接口局部坐标：z_l 沿口的轴线由核心一侧指向模块一侧，对接面 z_l = 0；u = 释放按钮方向，v = z_l × u（主键方向）。
"""
import math, os
from build123d import *

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------- 总体参数 ----------------
P = dict(
    ZW=140.0,     # 腰口对接面（躯干底面）
    ZN=440.0,     # 颈口对接面（躯干顶面）
    ZS=385.0,     # 肩关节轴线高度
    PX=104.0,     # 肩口对接面 x
    XA=176.0,     # 手臂中轴 x（右臂，零位）
    L_UP=95.0,    # 上臂：肩侧摆轴 -> 肘轴
    L_FO=90.0,    # 前臂：肘轴 -> 腕俯仰轴
    WHEEL_D=120.0, WHEEL_W=38.0, TRACK=300.0, WBASE=240.0,
    ZL=40.0,      # 腰部抬高：底盘腰座把躯干以上整体抬高 40 mm（手臂断电下垂时指尖离地；整机高 720）
)
ZS, ZW, ZN, PX, XA = P["ZS"], P["ZW"], P["ZN"], P["PX"], P["XA"]
ZE = ZS - P["L_UP"]           # 肘轴 290
ZWP = ZE - P["L_FO"]          # 腕俯仰轴 200
ZSP = ZWP - 96.0              # 腕口对接面 104

# ST3215（微雪页：45.22 x 24.72 x 35，舵盘 Φ19.2，69 g；输出轴距端面 10.1 为读图估计，需按官方 STEP 核对）
SV = dict(L=45.22, W=24.72, H=35.0, sx=10.1, horn_d=19.2, horn_z0=1.2, horn_z1=5.0)

# H 型接口
I = dict(
    bore_r=23.2, spig_r=23.0, groove_r=20.7, groove_z=(-7.8, -4.8), spig_len=12.4,
    sock_r=43.0, sock_d=22.5, cap_t=3.5,
    plate_t=2.0, plate_z=(-7.6, -5.6), plate_slot=(-7.75, -5.45), plate_dx=4.5, lock_r=21.8, rel_r=23.5,
    pcb_r=20.8, pcb_t=1.6, stop_h=6.0, pcb_b_t=1.0, pwr_t=1.6, rim_t=0.4, guard_top=5.4, guard_low=5.0, pcb_a_r=21.8, cav_r=22.2, lip_r=20.8, lip_gap=1.0, guard_r=20.2, mag_L=5.0, dowel_L=10.0, dowel_ch=0.5, hole_ch=0.3,
    flange_r=32.0, flange_t=4.0,
    key_w=8.0, key_r=25.4, key_len=4.0, code_w=6.0,
    pitch=2.54,
)
CODE = {"shoulder": 180.0, "neck": 225.0, "waist": 270.0, "wrist": 315.0}   # 编码键角度（自 +u 逆时针）

# ---------------- 基本体 ----------------
def box(x0, x1, y0, y1, z0, z1):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)
def cyl(x, y, z0, z1, r):
    return Pos(x, y, (z0 + z1) / 2) * Cylinder(r, z1 - z0)
def cyl_x(x0, x1, y, z, r):
    return Pos((x0 + x1) / 2, y, z) * Rot(0, 90, 0) * Cylinder(r, x1 - x0)
def cyl_y(x, y0, y1, z, r):
    return Pos(x, (y0 + y1) / 2, z) * Rot(90, 0, 0) * Cylinder(r, y1 - y0)
def prism(pts, z0, z1):
    return Pos(0, 0, z0) * extrude(make_face(Polyline(*pts, close=True)), z1 - z0)
def try_fillet(s, edges, r):
    try:
        out = fillet(edges, r)
        return out if out.is_valid else s
    except Exception:
        return s
def try_chamfer(s, edges, r):
    try:
        out = chamfer(edges, r)
        return out if out.is_valid else s
    except Exception:
        return s
def rr(x0, x1, y0, y1, z0, z1, r=3.0, rv=None):
    """圆角长方体: 先竖直棱 rv，再全部棱 r。"""
    b = box(x0, x1, y0, y1, z0, z1)
    if rv:
        b = try_fillet(b, b.edges().filter_by(Axis.Z), rv)
    if r:
        b = try_fillet(b, b.edges(), r)
    return b
def rr_axis(lo, hi, r, rv, axis):
    """沿任意坐标轴的圆角长方体: axis = 'x'|'y'|'z' 为“竖直棱”方向。"""
    b = box(lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])
    A = {"x": Axis.X, "y": Axis.Y, "z": Axis.Z}[axis]
    if rv:
        b = try_fillet(b, b.edges().filter_by(A), rv)
    if r:
        b = try_fillet(b, b.edges(), r)
    return b
def loc(origin, x_dir, z_dir):
    return Location(Plane(origin=origin, x_dir=x_dir, z_dir=z_dir))
def rot_about(shape, origin, axis, ang):
    return shape.rotate(Axis(origin, axis), ang)

# ---------------- ST3215 示意体（局部：输出轴 +z，顶面 z=0，长边方向 +x） ----------------
def servo_body():
    L, W, H, sx = SV["L"], SV["W"], SV["H"], SV["sx"]
    b = rr(-sx, L - sx, -W / 2, W / 2, -H, 0, 1.0, 2.0)
    b += cyl(0, 0, -0.1, SV["horn_z0"], 4.5)                     # 输出轴凸台
    b -= box(L - sx - 6, L - sx + 1, -5, 5, -H + 4, -H + 10)          # 出线口凹槽（示意）
    return b
def servo_horn():
    h = cyl(0, 0, SV["horn_z0"], SV["horn_z1"], SV["horn_d"] / 2)
    for a in range(4):
        t = math.radians(45 + 90 * a); h -= cyl(6 * math.cos(t), 6 * math.sin(t), SV["horn_z0"] - 0.1, SV["horn_z1"] + 0.1, 1.05)
    return h
def servo_at(origin, zdir, xdir):
    """返回 (舵机本体, 舵盘) 放到 origin（输出轴与顶面交点），输出轴方向 zdir，长边方向 xdir。"""
    L_ = loc(origin, xdir, zdir)
    return L_ * servo_body(), L_ * servo_horn()

# ---------------- H 型接口：局部坐标下的零件 ----------------
def socket_body(code, mount=None):
    """插座（A 面，核心一侧）。PETG 打印。对接面 z=0，本体在 z<0。
    mount：固定孔做法（函数 b -> b）；不给时用人形版背面 4 x M3（腕口从对接面装）。台架版只换这一项，其余全部共用。"""
    R = I
    b = cyl(0, 0, -R["sock_d"], 0, R["sock_r"])
    b = try_chamfer(b, b.edges().group_by(Axis.Z)[-1], 1.2)
    b -= cyl(0, 0, -13.2, 0.1, R["bore_r"])                           # 导向孔 Φ46.4
    b -= Pos(0, 0, -1.0) * Cone(R["bore_r"], R["bore_r"] + 1.2, 2.2)  # 入口倒角
    for ang, w in ((90.0, R["key_w"] + 0.4), (CODE[code], R["code_w"] + 0.4)):   # 主键槽 + 编码键槽
        t = math.radians(ang)
        kb = Pos(0, 0, -(R["key_len"] + 0.8) / 2 + 0.05) * Box(6.0, w, R["key_len"] + 0.9)
        b -= Rot(0, 0, ang) * Pos(R["bore_r"] + 1.5, 0, 0) * kb
    zl = -12.5 - R["stop_h"] + R["lip_gap"]                           # 上限位台阶底面：口板插合位置上方 1.0
    b -= cyl(0, 0, -R["sock_d"] - 0.1, zl, R["cav_r"])                # 浮动口板腔 Φ44.4
    b -= cyl(0, 0, zl - 0.01, -13.1, R["lip_r"])                      # 上限位台阶（内孔 Φ41.6，口板 Φ43.6 挡在下面；拔出时磁铁拉不走口板）
    b -= Pos(0, 0, -13.2 - 2.4) * Cone(R["lip_r"], R["bore_r"], 2.4, align=(Align.CENTER, Align.CENTER, Align.MIN))   # 台阶上沿 45° 倒角，端面朝下打印不悬垂
    b -= box(-36.5, 50, -28.2, 28.2, *R["plate_slot"])                # 锁板滑槽（+u 端开口）
    for v in (-16, 16):                                               # 复位弹簧孔
        b -= Pos(-36.5 + 4.5, v, sum(R["plate_slot"]) / 2) * Rot(0, 90, 0) * Cylinder(2.7, 10)
    if mount is not None: b = mount(b)
    else:
        for ang in (60, 120, 240, 300):                                   # 4 x M3 固定孔（热熔螺母）
            t = math.radians(ang); b -= cyl(39.3 * math.cos(t), 39.3 * math.sin(t), -R["sock_d"] - 0.1, -2.0, 2.0)
        if code == "wrist":                                               # 腕口插座从对接面一侧装：孔打通 + 前端沉孔
            for ang in (60, 120, 240, 300):
                t = math.radians(ang); b -= cyl(39.3 * math.cos(t), 39.3 * math.sin(t), -R["sock_d"] - 0.1, 0.1, 1.7) + cyl(39.3 * math.cos(t), 39.3 * math.sin(t), -3.2, 0.1, 3.0)
    b -= box(-41, -36.0, -26, -19, -R["sock_d"] - 0.1, -6.5)          # 预断开关槽
    b -= box(-37.1, -35.3, -23.1, -21.9, -8.7, -6.9)                  # 预断开关柄让位（原与插座重叠 0.51 mm3）
    b -= box(39.5, 50, -8.3, 8.3, R["plate_z"][0] - 3.7, R["plate_z"][1] + 3.7)   # 按钮帽让位
    return b
def socket_cap():
    b = cyl(0, 0, -I["sock_d"] - I["cap_t"], -I["sock_d"], I["sock_r"])
    b -= cyl(0, 0, -30, -20, 7.0)                                     # 出线孔
    for ang in (60, 120, 240, 300):
        t = math.radians(ang); b -= cyl(39.3 * math.cos(t), 39.3 * math.sin(t), -30, -20, 1.7)
    b += cyl(0, 0, -I["sock_d"], -I["sock_d"] + 0.5, I["cav_r"] - 0.1) - cyl(0, 0, -I["sock_d"] - 1, -I["sock_d"] + 1, I["lip_r"])   # 止口环：后盖在插座腔里定心
    for (x, y) in FLOAT_POST_XY:                                      # 2 x 浮动导柱 Φ2.8（穿过口板 Φ3.6 孔，横向 ±0.4；簧端垫 Φ6 垫片）
        b += cyl(x, y, -I["sock_d"] - 2.5, -16.0, 1.4)
        b -= cyl(x, y, -I["sock_d"] - 2.5, -I["sock_d"] + 0.6, 2.3) - cyl(x, y, -I["sock_d"] - 3, -I["sock_d"] + 1, 1.4)   # 压簧窝 Φ4.6 深 2.5
    return b
def plate_shape():
    """锁板外形（板局部坐标，释放位置时孔心在原点）。2 mm 304 不锈钢激光切割。"""
    o = (Pos(1, 0) * RectangleRounded(65, 55, 3) & Pos(-2.25, 0) * Circle(40.0)) + Pos(36.8, 0) * RectangleRounded(9.2, 12, 1.5)   # 外形限制在 R40 内，锁定/释放两位都不超出插座
    hole = Circle(I["rel_r"]) + Pos(-I["plate_dx"], 0) * Circle(I["lock_r"])
    return o - hole
def latch_plate(pressed=False):
    dx = 0.0 if pressed else I["plate_dx"]
    return Pos(dx, 0, I["plate_z"][0]) * extrude(plate_shape(), I["plate_t"])
def latch_springs(pressed=False):
    dx = 0.0 if pressed else I["plate_dx"]
    x0, x1 = -36.5, -31.5 + dx
    out = None
    for v in (-16, 16):
        s = Pos((x0 + x1) / 2, v, sum(I["plate_z"]) / 2) * Rot(0, 90, 0) * (Cylinder(2.2, x1 - x0) - Cylinder(1.7, x1 - x0))
        out = s if out is None else out + s
    return out
def predet_switch():
    return box(-40.5, -36.6, -25.5, -19.5, -20, -10) + box(-37, -35.4, -23, -22, -8.6, -7.0)
def pcb_a(seated=True):
    """A 面口板（浮动），含 15 根顶针（6 根大电流 + 9 根信号）、4 个止位铜柱、2 根定位销、4 块磁铁（分开返回以便上色）。
    止位铜柱穿过 B 面凸边板的孔，直接顶在焊盘板正面（电路板和金属件定高度，打印件不当基准）。
    磁铁装在 A 面护板（兼磁铁座，见 mag_posts）里，护板用 2 颗 M2 固定在浮动口板上，磁铁随口板一起动；
    磁力把口板拉向 B 面，铜柱压紧，顶针反力在两块板之间闭合。"""
    zt = -12.5                                     # B 面焊盘板正面 = 止位面
    dz = 0 if seated else I["lip_gap"]             # 未插合：压簧把口板顶到插座上限位台阶（上移 0.6）
    zf = zt - I["stop_h"] + dz
    pcb = cyl(0, 0, zf - I["pcb_t"], zf, I["pcb_a_r"])
    pcb -= cyl(-15, 0, zf - 2, zf + 1, 1.03) + cyl(15, 0, zf - 2, zf + 1, 1.53)    # 定位销孔（间隙 +0.03~0.06；台肩销从正面装，台肩压在口板正面、被护板沉台压住）
    for (x, y) in GUARD_SCREW_XY: pcb -= cyl(x, y, zf - 2, zf + 1, 1.1)
    for (x, y) in FLOAT_POST_XY: pcb -= cyl(x, y, zf - 3, zf + 1, 1.8)
    for _, x, y, k in PINS:
        if k == "big": pcb -= cyl(x, y, zf - 3, zf + 0.01, 2.31 / 2)     # 0853 安装孔 Φ2.31（金属化）
    pins = None
    for nm, x, y, k in PINS:
        S = PIN_SPEC[k]
        tip_z = -12.55 + pad_depth(nm, k) + dz
        p = cyl(x, y, zf, zf + S["barrel_h"], S["body_d"] / 2) + cyl(x, y, zf + S["barrel_h"], tip_z, S["tip_d"] / 2)
        if k == "big": p += cyl(x, y, zf - I["pcb_t"] - 1.53, zf, 2.21 / 2) + cyl(x, y, zf, zf + 0.76, 3.18 / 2) - cyl(x, y, zf - 0.001, zf + 0.001, 0.1)
        pins = p if pins is None else pins + p
    stops = None
    for (x, y) in STOP_XY:
        s_ = cyl(x, y, zf, zt - 0.05 + dz, 2.78) - cyl(x, y, zf, zt + 0.1, 1.25)
        stops = s_ if stops is None else stops + s_
    L, c = I["dowel_L"], I["dowel_ch"]
    dowels = None
    for (x, r) in ((-15, 1.0), (15, 1.5)):
        z0 = zf - I["pcb_t"]; z1 = z0 + L
        d = cyl(x, 0, z0, z1 - c, r) + Pos(x, 0, z1 - c) * Cone(r, r - c, c, align=(Align.CENTER, Align.CENTER, Align.MIN))
        d += cyl(x, 0, zf, zf + 0.8, r + 0.6)                         # 台肩 0.8，在口板正面，上面由护板沉台压住：两个方向都有实体挡
        dowels = d if dowels is None else dowels + d
    mags = None
    for (x, y) in MAG_XY:
        m = cyl(x, y, -13.1 - I["mag_L"] + dz, -13.1 + dz, 3.0)       # 顶面与护板顶齐平（离 B 面 0.6）
        mags = m if mags is None else mags + m
    return pcb, pins, stops, dowels, mags
def mag_posts(seated=True):
    """A 面护板（兼磁铁座）。PETG 打印，非基准件，用 2 颗 M2x5 自攻（盲孔）固定在浮动口板上。
    顶面离口板 5.4（离 B 面焊盘板 0.6）；信号区（B 面凸边板投影外放 0.6）降到 5.0（离凸边板 0.6）；
    下方两块磁铁处留 Φ6.8 凸台到 5.4，凸台正对凸边板 Φ8 孔。磁铁 Φ6x5 N42 环氧涂层，顶面贴 Φ6.8x0.1 聚酰亚胺盖片。"""
    zt = -12.5; dz = 0 if seated else I["lip_gap"]
    zf = zt - I["stop_h"] + dz; zg = zf + I["guard_top"]; zl = zf + I["guard_low"]
    LOW = box(-13.6, 13.6, -17.1, 3.6, zl, zg + 1)
    g = cyl(0, 0, zf, zg, I["guard_r"])
    low = LOW
    for (x, y) in MAG_XY:
        if y < 0: low = low - cyl(x, y, zl - 1, zg + 2, 3.4)
    g -= low
    for nm, x, y, k in PINS:
        S = PIN_SPEC[k]
        if k == "big":
            g -= cyl(x, y, zf, zf + 0.9, 3.18 / 2 + 0.2) + cyl(x, y, zf, zg + 1, S["body_d"] / 2 + 0.2)
        else:   # 阶梯孔：下段让筒身，上段只让柱塞
            top = zf + S["barrel_h"] + 0.1
            g -= cyl(x, y, zf, min(top, zl - 0.4), S["body_d"] / 2 + 0.15) + cyl(x, y, zf, zg + 1, S["tip_d"] / 2 + 0.25)
    for (x, y) in STOP_XY: g -= cyl(x, y, zf, zg + 1, 3.0)
    g -= cyl(-15, 0, zf - 1, zg + 1, 1.05) + cyl(15, 0, zf - 1, zg + 1, 1.55)
    g -= cyl(-15, 0, zf - 1, zf + 0.85, 1.7) + cyl(15, 0, zf - 1, zf + 0.85, 2.2)          # 台肩沉台（台肩 0.8 + 0.05）
    for (x, y) in MAG_XY: g -= cyl(x, y, zg - I["mag_L"] - 0.05, zg + 1, 3.08)
    for (x, y) in GUARD_SCREW_XY: g -= cyl(x, y, zf - 1, zf + 3.9, 0.8)      # M2x5 自攻盲孔，钉尖在 zf+3.4
    for (x, y) in FLOAT_POST_XY: g -= cyl(x, y, zf - 1, zf + 3.9, 1.9)       # 导柱盲孔（导柱顶在 zf+2.5，留 1.4）
    return g
def plug_body(code, screw_angs=(45, 135, 225, 315), nose=(1.5, 1.5), cavity_top=3.0):
    """插头（B 面，模块一侧）。PETG 打印。法兰 z∈[0,4]（模块侧），导向柱 z∈[-12.4,0] 伸入插座。
    台架版只改 screw_angs、cavity_top（走线腔打通），导入倒角、背撑、出线窗、磁铁孔全部共用。
    导入倒角 1.5×45°：前端半径 21.5，比锁板锁止圆弧 R21.8 小 0.3，推入时由锥面顶开锁板；
    焊盘板座孔 R21.05（焊盘板 Φ41.6 + 0.25），座外沿最薄 0.45。原人形版 1.7×2.6 把座外沿削到 0.05；
    原台架版 1.0×1.0 前端半径 22.0，比锁板 R21.8 大，平端面会压在锁板上、顶不开。"""
    R = I
    b = cyl(0, 0, 0, R["flange_t"], R["flange_r"])
    b = try_chamfer(b, b.edges().group_by(Axis.Z)[-1], 0.8)
    s = cyl(0, 0, -R["spig_len"], 0.01, R["spig_r"])
    nose_ = Pos(0, 0, -R["spig_len"]) * Cone(R["spig_r"] - nose[0], R["spig_r"], nose[1], align=(Align.CENTER, Align.CENTER, Align.MIN))
    s = (s - cyl(0, 0, -R["spig_len"] - 0.1, -R["spig_len"] + nose[1], R["spig_r"] + 1)) + nose_
    b += s
    g0, g1 = R["groove_z"]
    b -= cyl(0, 0, g0, g1, R["spig_r"] + 1) - cyl(0, 0, g0 - 1, g1 + 1, R["groove_r"])     # 锁槽
    for ang, w in ((90.0, R["key_w"]), (CODE[code], R["code_w"])):                        # 主键 + 编码键
        kb = Pos(0, 0, -R["key_len"] / 2) * Box(5.0, w, R["key_len"])
        b += Rot(0, 0, ang) * Pos(R["spig_r"] - 0.5 + 2.5, 0, 0) * kb
    tb = R["pcb_b_t"] + R["pwr_t"]                                                               # 焊盘板 + 电源焊盘板
    b -= cyl(0, 0, -R["spig_len"] - 0.2, -R["spig_len"] + tb + 0.1, R["pcb_r"] + 0.25)          # B 面焊盘板座
    b -= cyl(0, 0, -R["spig_len"] + tb, cavity_top, 18.0)                                        # 走线腔
    zA, zP = -12.5 + R["pcb_b_t"], -12.5 + R["pcb_b_t"] + R["pwr_t"]                            # 焊盘板背面、电源焊盘板背面
    back = cyl(0, 0, zA, -7.8, R["pcb_r"] + 0.25)                                                # 背撑：焊盘板背面整面压住
    back -= box(-11.1, 11.1, 3.3, 9.8, zA - 0.1, zP) + box(-8.1, 8.1, 3.3, 15.9, zA - 0.1, zP)   # 电源焊盘板让位（背撑压在它背面）
    back -= box(-9.0, 9.0, -8.8, -5.8, zA - 1, 0)                                                 # 信号出线窗：焊盘板背面 10 个焊线点（28 AWG）
    for (x, y) in PWR_WIRE_XY: back -= cyl(x, y, zP - 0.1, 0, 2.0)                               # 电源出线窗 Φ4.0：电源焊盘板背面 16 AWG 焊线点
    back -= cyl(0, 0, -7.8 - 0.01, 3, 18.0) - cyl(0, 0, -9.0, 3, 0.1)
    for (x, y) in MAG_XY: back -= cyl(x, y, zA - 1, 0, 3.15)
    back -= cyl(-15, 0, zA - 1, 0, 1.6) + cyl(15, 0, zA - 1, 0, 2.1)
    b += back
    b -= cyl(-15, 0, -12, -7.5, 1.6) + cyl(15, 0, -12, -7.5, 2.1)                                 # 定位销让位
    for (x, y) in MAG_XY: b -= cyl(x, y, -12.5, -12.4 + I["mag_L"] + 0.1, 3.15)
    for ang in screw_angs:                                                                        # 4 x M3 沉头
        t = math.radians(ang); x, y = 27.5 * math.cos(t), 27.5 * math.sin(t)
        b -= cyl(x, y, -1, 5, 1.7) + Pos(x, y, -0.01) * Cone(3.2, 1.7, 1.6, align=(Align.CENTER, Align.CENTER, Align.MIN))
    return b
def pcb_b():
    """B 面三层（从对接面往里）：信号区凸边板 FR4 0.4（只盖信号区）、焊盘板 FR4 1.0（信号焊盘在正面，与板面平齐；
    大电流焊盘处开 Φ3.4 井，井壁不金属化）、电源焊盘板 FR4 1.6（2 oz 铜，大电流焊盘在正面，从井底露出，下沉 1.0）。
    电源焊盘板和焊盘板之间垫 0.1 绝缘胶膜粘接，背面由插头背撑压住。止位铜柱顶在焊盘板正面。
    GND 大针焊盘上焊 0.5 mm 镀金铜靶片（比 12 V、5 V 高 0.5，最先接通、最后断开）。
    定位销孔：Φ3 圆孔（主销）、Φ2 腰孔，正面倒角 0.3 导入。磁铁环氧涂层，低于板面 0.1。"""
    z0 = -12.5; t1, t2, tr = I["pcb_b_t"], I["pwr_t"], I["rim_t"]; hc = I["hole_ch"]
    def holes(z_a, z_b, extra=()):
        h = cyl(15, 0, z_a, z_b, 1.58) + Pos(-15, 0, (z_a + z_b) / 2) * Box(3.9, 2.15, z_b - z_a)
        for (x, y) in MAG_XY: h += cyl(x, y, z_a, z_b, 3.1)
        for (x, y, r) in extra: h += cyl(x, y, z_a, z_b, r)
        return h
    pcb = cyl(0, 0, z0, z0 + t1, I["pcb_r"]) - holes(z0 - 1, z0 + t1 + 1, [(x, y, PIN_SPEC[k]["well_d"] / 2) for _, x, y, k in PINS if k == "big"])
    pcb -= Pos(15, 0, z0) * Cone(1.58 + hc, 1.58, hc, align=(Align.CENTER, Align.CENTER, Align.MIN))
    pwr = (box(-11.0, 11.0, 3.4, 9.7, z0 + t1, z0 + t1 + t2) + box(-8.0, 8.0, 3.4, 15.8, z0 + t1, z0 + t1 + t2)) - holes(z0, z0 + t1 + t2 + 1)
    rim = box(-13.0, 13.0, -16.5, 3.0, z0 - tr, z0) & cyl(0, 0, z0 - tr, z0, I["pcb_r"])
    rim -= holes(z0 - 1, z0 + 1, [(x, y, PIN_SPEC[k]["well_d"] / 2) for _, x, y, k in PINS if k != "big"] + [(x, y, 3.1) for (x, y) in STOP_XY] + [(x, y, 4.0) for (x, y) in MAG_XY])
    pcb = pcb + pwr + rim
    pads = None
    for nm, x, y, k in PINS:
        S = PIN_SPEC[k]; zp = z0 + pad_depth(nm, k)
        p = cyl(x, y, zp - 0.04, zp + 0.01, S["pad_d"] / 2)
        if nm == "GND" and k == "big": p = cyl(x, y, zp - 0.04, z0 + t1 + 0.01, S["pad_d"] / 2)      # 铜靶片
        pads = p if pads is None else pads + p
    mags = None
    for (x, y) in MAG_XY:
        m = cyl(x, y, z0 + 0.1, z0 + 0.1 + I["mag_L"], 3.0)
        mags = m if mags is None else mags + m
    return pcb, pads, mags

def pad_depth(nm, k):
    """焊盘面相对 B 面对接面（焊盘板正面）的下沉量，mm。"""
    if k != "big": return 0.0
    return I["pcb_b_t"] - (0.5 if nm == "GND" else 0.0)

# 触点。
# A 面正视：u 向右（释放钮方向），v 向上（主键方向）。电源区在上（v > 4），信号区在下。主定位销 Φ3 在 (+15, 0)。
PIN_SPEC = {   # 型号与出处见计算书第 6 节；0853 尺寸按 Mill-Max 0853 产品页图
    "big":   dict(model="Mill-Max 0853-0-15-20-82-14-11-0", tip_d=1.26, body_d=2.41, barrel_h=5.79, pad_d=2.8, well_d=3.6,
                  rated_A=9.6, h_min=5.79, h_rec=6.94, h_max=8.08, f_init_N=0.245, f_mid_N=1.18, stroke_mid=1.14),
    "sig":   dict(model="Mill-Max 0907-1-15-20-75-14-11-0", tip_d=1.07, body_d=1.83, barrel_h=4.6, pad_d=1.8, well_d=2.4,
                  rated_A=2.0, h_min=5.60, h_rec=6.29, h_max=6.99, f_init_N=0.098, f_mid_N=0.59, stroke_mid=0.70),
    "short": dict(model="Mill-Max 0907-0-15-20-75-14-11-0", tip_d=1.07, body_d=1.83, barrel_h=4.1, pad_d=1.6, well_d=2.4,
                  rated_A=2.0, h_min=5.08, h_rec=5.78, h_max=6.48, f_init_N=0.098, f_mid_N=0.59, stroke_mid=0.70),
}
def pin_force(k, h):
    """按初始力与行程中点力线性外推（推断，待实测）。h = 工作高度。"""
    S = PIN_SPEC[k]; c = S["h_max"] - h
    return S["f_init_N"] + (S["f_mid_N"] - S["f_init_N"]) * c / S["stroke_mid"]
PINS = [  # (名称, u, v, 种类)
    ("12V", -2.6, 12.0, "big"), ("12V", 2.6, 12.0, "big"),
    ("5V", -7.6, 6.4, "big"), ("GND", -2.6, 6.4, "big"), ("GND", 2.6, 6.4, "big"), ("GND", 7.6, 6.4, "big"),
    ("BUS", -4.5, 1.0, "sig"), ("AUX", -1.5, 1.0, "sig"), ("ID", 1.5, 1.0, "sig"), ("DET", 4.5, 1.0, "short"),
    ("SDA", -1.5, -4.5, "sig"), ("SCL", 1.5, -4.5, "sig"),
    ("D+", -1.5, -10.0, "sig"), ("D−", 1.5, -10.0, "sig"), ("GND", 0.0, -13.0, "sig"),
]
PIN_XY = [(x, y) for _, x, y, _ in PINS]
PIN_NAMES = [n for n, *_ in PINS]
MAG_XY = [(-11.8, 11.8), (11.8, 11.8), (-11.8, -11.8), (11.8, -11.8)]
STOP_XY = [(-16.0, 6.0), (16.0, 6.0), (-16.0, -6.0), (16.0, -6.0)]
GUARD_SCREW_XY = [(-8.0, -6.0), (8.0, -6.0)]
FLOAT_POST_XY = [(0.0, 18.0), (0.0, -18.0)]
PWR_WIRE_XY = [(-5.0, 13.8), (5.0, 13.8), (-5.1, 9.0), (0.0, 9.0), (5.1, 9.0), (0.0, 13.8)]   # 12V a/b、5V、GND a/b/c 焊线点 Φ2.6：离板边 ≥ 2.0，离焊盘投影 ≥ 0.2

def latch_button(length, pressed=False):
    """按钮帽：粘在锁板 +u 端的舌片上，伸出宿主外壳 length。局部：舌片端面在 u = 44.5（未按下）。"""
    dx = 0.0 if pressed else I["plate_dx"]
    u0 = 36.0 + dx
    b = rr(u0, u0 + length, -7.5, 7.5, I["plate_z"][0] - 3.2, I["plate_z"][1] + 3.2, 1.2, 3.0)
    b -= box(u0 - 0.1, u0 + 5.6, -6.2, 6.2, I["plate_z"][0] - 0.1, I["plate_z"][1] + 0.1)   # 舌片插槽
    return b
