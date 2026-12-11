"""RWC-H1 头颈模块、手臂模块（右臂零位，世界坐标）、夹爪模块、多地形底盘。设计稿，未实测。"""
from h1_base import *

# ============================== 头颈模块 ==============================
ZNB = ZN + I["flange_t"]        # 颈座底面 444
Z_YAW_TOP = 481.0               # 偏航舵机顶面
Z_PITCH = 512.0                 # 俯仰轴
HEAD = dict(x=74.0, y0=-56.0, y1=64.0, z0=520.0, z1=680.0)

def neck_servos():
    a = servo_at((0, 0, Z_YAW_TOP), (0, 0, 1), (0, -1, 0))           # S7 偏航，长边朝后
    b = servo_at((17.5, 0, Z_PITCH), (1, 0, 0), (0, -1, 0))          # S8 俯仰，舵盘朝 +X
    return a, b

def neck_base():
    b = rr(-31, 31, -40, 31, ZNB, Z_YAW_TOP + 1.0, 4.0, 14)
    b -= box(-12.8, 12.8, -35.7, 10.6, Z_YAW_TOP - 35.4, Z_YAW_TOP + 2)               # 舵机腔
    b -= cyl(0, 0, Z_YAW_TOP - 1, Z_YAW_TOP + 3, 6.0)
    b -= cyl(0, 0, ZNB - 1, ZNB + 4, 16.0)                                           # 走线
    b -= box(-12, 12, -33, -26, ZNB - 1, Z_YAW_TOP - 30)
    for ang in (45, 135, 225, 315):                                                  # 插头固定（热熔螺母）
        t = math.radians(ang); b -= cyl(27.5 * math.cos(t), 27.5 * math.sin(t), ZNB - 1, ZNB + 8, 2.0)
    # 侧面散热/装配孔，装饰分型线
    b -= (rr(-31.6, 31.6, -40.6, 31.6, ZNB + 18.6, ZNB + 19.6, 0, 14.6) - rr(-30.4, 30.4, -39.4, 30.4, ZNB + 18, ZNB + 20, 0, 13.4))
    return b

def neck_yoke():
    zb = Z_YAW_TOP + SV["horn_z1"]                                   # 486
    b = cyl(0, 0, zb, zb + 5, 24)
    b += rr(-21.0, 16.5, -38, 14, zb + 3, Z_PITCH + 15.5, 2.0, 6)
    b -= box(-17.9, 18.0, -35.6, 11.2, Z_PITCH - 12.6, Z_PITCH + 12.6)               # S8 腔（-X 侧留 3 mm 背板）
    b += cyl_x(-27.0, -20.9, 0, Z_PITCH, 4.95)                                       # 对侧轴（6800 轴承）
    for a in range(4):
        t = math.radians(45 + 90 * a); b -= cyl(6 * math.cos(t), 6 * math.sin(t), zb - 1, zb + 8, 1.1)
    return b

def head_frame():
    """头部骨架：两块侧板（舵盘侧、轴承侧）+ 顶梁，承载头壳、屏、摄像头。"""
    b = None
    for x0, x1 in ((22.5, 26.5), (-26.5, -22.5)):
        p = cyl_x(x0, x1, 0, Z_PITCH, 13) + box(x0, x1, -13, 13, Z_PITCH, 600)
        b = p if b is None else b + p
    b += box(-26.5, 26.5, -13, 13, 596, 604)
    b += box(-40, 40, 20, 26, 560, 640)                              # 屏座板
    b += box(-26.5, 26.5, -13, 26, 596, 604)
    b -= cyl_x(-30, -22, 0, Z_PITCH, 9.55)                          # 6800 轴承座
    b -= box(-33, 33, 18, 30, 576, 624) & box(-29, 29, 0, 99, 0, 999)
    for a in range(4):
        t = math.radians(45 + 90 * a); b -= cyl_x(20, 30, 6 * math.cos(t), Z_PITCH + 6 * math.sin(t), 1.1)
    return b

def head_solid():
    H = HEAD
    b = rr(-H["x"], H["x"], H["y0"], H["y1"], H["z0"], H["z1"], 0, 34)
    b = try_fillet(b, b.edges().group_by(Axis.Z)[-1], 24.0)
    b = try_fillet(b, b.edges().group_by(Axis.Z)[0], 12.0)
    return b
def head_shell_full():
    H = HEAD
    o = head_solid()
    inner = rr(-H["x"] + 2.6, H["x"] - 2.6, H["y0"] + 2.6, H["y1"] - 2.6, H["z0"] + 2.6, H["z1"] - 2.6, 0, 31.4)
    inner = try_fillet(inner, inner.edges().group_by(Axis.Z)[-1], 21.4)
    inner = try_fillet(inner, inner.edges().group_by(Axis.Z)[0], 9.4)
    b = o - inner
    b -= rr(-34, 34, -46, 26, H["z0"] - 1, H["z0"] + 4, 0, 14)                      # 底部颈口
    # 面板凹槽（深色面罩），摄像头窗，耳部（右喇叭、左麦克风）
    b -= rr(-60, 60, H["y1"] - 2.4, H["y1"] + 5, 556, 654, 0, 18)
    for sx in (1, -1):
        b += cyl_x(*sorted((sx * (H["x"] - 3), sx * (H["x"] + 2.5))), 2, 598, 22)
    for k in range(-3, 4):
        b -= box(H["x"] - 1, H["x"] + 3, 2 + k * 5 - 1.1, 2 + k * 5 + 1.1, 586, 610)        # 右耳喇叭栅
    for (y, z) in ((-5, 598), (9, 598)):
        b -= cyl_x(-H["x"] - 3, -H["x"] + 6, y, z, 0.9)                              # 左耳双麦克风孔
    b -= rr(-24, 24, -40, -30, H["z1"] - 4, H["z1"] + 1, 0, 4)                        # 顶部指示灯导光槽
    b -= cyl_y(0, H["y1"] - 4, H["y1"] + 1, 640, 4.2)                                 # 摄像头窗
    return b
_head = None
def head_shell(front):
    global _head
    if _head is None: _head = head_shell_full()
    yb = 4.0
    return _head & (box(-200, 200, yb, 200, 0, 999) if front else box(-200, 200, -200, yb, 0, 999))
def face_plate():
    H = HEAD
    b = rr(-59.6, 59.6, H["y1"] - 2.4, H["y1"] - 0.4, 556.4, 653.6, 0, 17.6)
    b -= cyl_y(0, H["y1"] - 3, H["y1"] + 1, 640, 4.2)                                 # 摄像头孔
    return b
def head_camera():  # 微雪 OV2710 38 x 38（示意）
    return box(-19, 19, 28, 31, 621, 659) + cyl_y(0, 31, 59, 640, 7.5)
def head_lens():
    return cyl_y(0, 59, 61.5, 640, 3.6)
def head_display():  # ESP32-S3-Touch-LCD-2.8，69 x 49.9（横置）
    return box(-34.5, 34.5, 50, 60, 575, 625) + box(-25, 25, 44, 50, 580, 620)
def head_screen():
    return box(-29.5, 29.5, 60.0, 60.3, 578, 622)
def speaker():
    return cyl_x(52, 70, 2, 598, 20) + cyl_x(45, 52, 2, 598, 12)
def head_board():   # 头部板：USB 集线器 + USB 声卡 + ID（50 x 40）
    return box(-25, 25, -46, -44.4, 560, 600) + box(-15, 15, -44.4, -40, 570, 590)

# ============================== 右臂（零位：下垂） ==============================
X0 = PX + I["flange_t"]          # 108 肩座内侧
XS1 = 145.0                      # S1 顶面
def arm_servos():
    """S1 肩俯仰 / S2 肩侧摆 / S3 肘 / S4 腕俯仰 / S5 腕转。返回 [(本体, 舵盘)...]"""
    return [
        servo_at((XS1, 0, ZS), (1, 0, 0), (0, -1, 0)),                  # S1：轴 +X，长边朝后
        servo_at((XA, 17.5, ZS), (0, 1, 0), (0, 0, -1)),                 # S2：轴 +Y，长边朝下
        servo_at((XA + 17.5, 0, ZE), (1, 0, 0), (0, 0, 1)),              # S3：轴 +X，长边朝上
        servo_at((XA + 17.5, 0, ZWP), (1, 0, 0), (0, 0, 1)),             # S4：轴 +X，长边朝上
        servo_at((XA, 0, ZWP - 62.0), (0, 0, -1), (1, 0, 0)),            # S5：轴 -Z，长边朝外
    ]

def shoulder_case():
    """肩座：前端接插头，内装 S1 与臂板。Z 向对称（左右臂互换时绕 Y 转 180°）。"""
    b = rr(X0, XS1 + 2.0, -40, 32, ZS - 32, ZS + 32, 3.0, 12)
    b -= box(X0 + 1.9, XS1 + 0.2, -35.6, 11.0, ZS - 12.7, ZS + 12.7)                 # S1 腔
    b -= box(X0 + 1.9, XS1 + 0.2, 13.5, 29.5, ZS - 29, ZS + 29)                      # 臂板腔
    b -= box(X0 + 1.9, XS1 - 8, -37.5, 29.5, ZS - 29, ZS + 29) & cyl_x(X0, XS1, 0, ZS, 99)   # 走线腔
    b -= cyl_x(XS1 - 1, XS1 + 3, 0, ZS, 10.6)                                         # 舵盘孔
    b -= cyl_x(X0 - 1, X0 + 3, 0, ZS, 18.0)
    for ang in (45, 135, 225, 315):
        t = math.radians(ang); b -= cyl_x(X0 - 1, X0 + 8, 27.5 * math.cos(t), ZS + 27.5 * math.sin(t), 2.0)
    b -= (rr(XS1 - 9.5, XS1 - 8.5, -41, 33, ZS - 33, ZS + 33, 0, 12.5) - rr(XS1 - 10, XS1 - 8, -39.6, 31.6, ZS - 31.6, ZS + 31.6, 0, 11.6))   # 装饰分型
    return b

def shoulder_yoke():
    x0 = XS1 + SV["horn_z1"]                                         # 150
    b = cyl_x(x0, x0 + 5, 0, ZS, 26)
    b += rr(x0 + 3, XA + 15.5, -22.0, 17.0, ZS - 38, ZS + 15, 2.0, None)
    b -= box(XA - 12.8, XA + 12.8, -17.9, 17.6, ZS - 35.4, ZS + 10.6)                 # S2 腔（-Y 侧留背板）
    b += cyl_y(XA, -28.0, -21.9, ZS, 4.95)                                            # 对侧轴（6800）
    for a in range(4):
        t = math.radians(45 + 90 * a); b -= cyl_x(x0 - 1, x0 + 8, 6 * math.cos(t), ZS + 6 * math.sin(t), 1.1)
    return b

PL = ((150.5, 155.5), (198.7, 203.7))      # 肘/腕夹板 x 范围：内侧（轴承）、外侧（贴舵盘，舵盘顶面 x=198.5）
def _arm_tube(z0, z1, wx=(156.0, 196.0), wy=28.0, r=9.0):
    return rr_axis((wx[0], -wy, z0), (wx[1], wy, z1), 3.0, r, "z")
def upper_arm():
    b = _arm_tube(ZE - 22, ZS - 40)
    for y0, y1 in ((23.2, 28.0), (-28.0, -23.2)):                                     # 肩部夹板
        b += (cyl_y(XA, y0, y1, ZS, 24.0) + box(XA - 20, XA + 20, y0, y1, ZS - 42, ZS)) & box(157.5, 999, -99, 99, 0, 999)
    b += cyl_x(156, 196, 0, ZE, 22.0) & box(0, 999, -22, 22, ZE - 30, ZE)           # 肘端圆头
    b -= box(158.0, 194.0, -12.8, 12.8, ZE - 11.0, ZE + 35.4)                         # S3 腔
    b -= box(160, 192, -18, 18, ZE + 30, ZS - 41)                                      # 走线腔
    b -= cyl_x(193, 198, 0, ZE, 10.6)
    b += cyl_x(150.5, 156.1, 0, ZE, 4.95)                                              # 肘对侧轴
    b -= cyl_y(XA, -30, -22, ZS, 9.55)                                                # 肩对侧 6800 座
    for a in range(4):
        t = math.radians(45 + 90 * a); b -= cyl_y(XA + 6 * math.cos(t), 20, 30, ZS + 6 * math.sin(t), 1.1)
    return b

def forearm():
    """前臂：肘部两侧夹板（外侧接 S3 舵盘，内侧 6800 轴承）+ 管身，内装 S4。肘部套环离肘轴 ≥37 mm，屈肘 0~105° 不碰上臂。"""
    ZC = ZE - 37.0
    b = _arm_tube(ZWP - 4, ZC, wy=25.0, r=8.0)
    for x0, x1 in PL:                                                                  # 肘部夹板
        b += cyl_x(x0, x1, 0, ZE, 22.0) + box(x0, x1, -22, 22, ZE - 44, ZE)
    b += rr_axis((PL[0][0], -22, ZE - 44), (PL[1][1], 22, ZC), 0, 5, "z")           # 套环
    b += cyl_x(156, 196, 0, ZWP, 21.0) & box(0, 999, -22, 22, ZWP - 30, ZWP)
    b -= box(158.0, 194.0, -12.8, 12.8, ZWP - 11.0, ZWP + 35.4)                       # S4 腔
    b -= box(160, 192, -16, 16, ZWP + 30, ZC - 2)
    b -= cyl_x(193, 198, 0, ZWP, 10.6)
    b += cyl_x(PL[0][0], 156.1, 0, ZWP, 4.95)
    b -= cyl_x(PL[0][0] - 1, PL[0][1] + 1.5, 0, ZE, 9.55)                             # 肘对侧 6800 座
    for a in range(4):
        t = math.radians(45 + 90 * a); b -= cyl_x(PL[1][0] - 3, PL[1][1] + 1, 6 * math.cos(t), ZE + 6 * math.sin(t), 1.1)
    b -= box(193.0, 200, -5, 5, ZT0, ZT1)                                              # 示教键孔
    return b

ZG0, ZG1 = ZWP + 23.0, ZE - 45.5                     # 示教握持区 223~244.5
ZT0, ZT1 = ZWP + 29.0, ZWP + 37.0                    # 示教键 229~237
def grip_sleeve():
    """示教握持套（TPU 95A）：前臂下段，人手握住这里拖动手臂。"""
    z0, z1 = ZG0, ZG1
    o = rr_axis((153.0, -28.0, z0), (199.0, 28.0, z1), 2.0, 11.0, "z")
    i = rr_axis((155.9, -25.1, z0 - 1), (196.1, 25.1, z1 + 1), 0, 8.0, "z")
    b = o - i
    for k in range(4):
        z = z0 + 3 + k * 4.6
        b -= (rr_axis((150, -31, z), (202, 31, z + 1.6), 0, 13, "z") - rr_axis((153.8, -27.0, z - 1), (198.2, 27.0, z + 3), 0, 10.0, "z"))
    b -= box(193, 205, -6, 6, ZT0 - 1, ZT1 + 1)
    return b
def teach_button():
    return rr(198.2, 201.2, -4.4, 4.4, ZT0 + 0.4, ZT1 - 0.4, 0.8, 2) + box(194.0, 198.2, -3, 3, ZT0 + 1.5, ZT1 - 1.5)

def wrist():
    """腕部：夹在前臂下端（腕俯仰），内装 S5（腕转）。"""
    b = rr_axis((PL[0][0], -26, ZWP - 64), (213.0, 26, ZWP - 26), 3.0, 9, "z")
    for x0, x1 in PL:
        b += cyl_x(x0, x1, 0, ZWP, 22.0) + box(x0, x1, -22, 22, ZWP - 30, ZWP)
    b -= box(XA - 10.6, XA + 35.6, -12.8, 12.8, ZWP - 62.2, ZWP - 26.6)               # S5 腔
    b -= cyl(XA, 0, ZWP - 66, ZWP - 60, 10.6)
    b -= cyl_x(PL[0][0] - 1, PL[0][1] + 1.5, 0, ZWP, 9.55)
    for a in range(4):
        t = math.radians(45 + 90 * a); b -= cyl_x(PL[1][0] - 3, PL[1][1] + 1, 6 * math.cos(t), ZWP + 6 * math.sin(t), 1.1)
    return b

def wrist_loc():
    return loc((XA, 0, ZSP), (1, 0, 0), (0, 0, -1))
def wrist_flange():
    """腕法兰：装在 S5 舵盘上，内嵌腕口插座；前侧带腕部摄像头座。"""
    zt = ZWP - 62 - SV["horn_z1"]                                     # 133
    b = cyl(XA, 0, ZSP + 0.2, zt, 46.0)
    b = try_fillet(b, b.edges().group_by(Axis.Z)[-1], 3.0)
    b += rr(XA - 13, XA + 13, 42, 62, ZSP + 2, ZSP + 26, 2.0, 4)                       # 摄像头座
    b -= cyl(XA, 0, ZSP - 1, ZSP + I["sock_d"] + I["cap_t"] + 0.2, 43.3)             # 插座腔
    b -= cyl(XA, 0, ZSP + 20, zt - 3, 16)
    b -= wrist_loc() * box(-41.5, -35.5, -27, -18, -I["sock_d"] - 1, -5.5)              # 预断开关让位
    b -= box(XA - 12.6, XA + 12.6, 47, 51.5, ZSP + 4, ZSP + 27)
    b -= cyl_y(XA, 50, 63, ZSP + 14, 5.0)
    b -= box(XA + 41, XA + 50, -8.3, 8.3, ZSP + 2.0, ZSP + 12.0)                      # 释放钮出口
    for a in range(4):
        t = math.radians(45 + 90 * a); b -= cyl(XA + 6 * math.cos(t), 6 * math.sin(t), zt - 6, zt + 1, 1.1)
    for ang in (60, 120, 240, 300):                                   # 插座固定：4 x M3 热熔螺母
        t = math.radians(ang); b -= wrist_loc() * cyl(39.3 * math.cos(t), 39.3 * math.sin(t), -33.0, -26.0, 2.0)
    return b
def wrist_camera():   # 微雪 OV2735 25 x 25（示意）
    return box(XA - 12.5, XA + 12.5, 47.3, 49.3, ZSP + 4.5, ZSP + 26) + cyl_y(XA, 49.3, 57.5, ZSP + 14, 4.6)
def wrist_lens():
    return cyl_y(XA, 57.5, 61.0, ZSP + 14, 3.6)

def arm_board():     # 臂板：总线转接、腕口保护、USB 集线、ID（30 x 56）
    return box(X0 + 4, X0 + 34, 14.2, 15.8, ZS - 28, ZS + 28) + box(X0 + 8, X0 + 24, 15.8, 20, ZS - 18, ZS + 2)

# ============================== 夹爪模块（局部坐标后放到腕口） ==============================
G = dict(body_z1=52.0, open_w=40.0, open_max=56.0, bx=45.0)
def gripper_parts(open_w=None):
    """局部坐标：z_l 向下（远离腕口），x_l 为开合方向，y_l = z × x。对接面 z_l=0。返回 dict。"""
    w = G["open_w"] if open_w is None else open_w
    zb = G["body_z1"]
    out = {}
    bx = G["bx"]; bi = bx - 2.5
    body = rr(-bx, bx, -27, 27, I["flange_t"], zb, 3.0, 10)
    body -= box(-bi, bi, -24.5, 24.5, I["flange_t"] + 2.5, zb - 2.5)
    body -= box(-bi, bi, -9, 9, zb - 3, zb + 1)                                        # 手指出口槽
    body -= box(-bi + 1.0, bi - 1.0, -28, -24.4, I["flange_t"] + 3, zb - 3)           # 侧盖窗口
    body -= cyl(0, 0, -1, I["flange_t"] + 3, 18)
    for ang in (45, 135, 225, 315):
        t = math.radians(ang); body -= cyl(27.5 * math.cos(t), 27.5 * math.sin(t), I["flange_t"] - 1, I["flange_t"] + 8, 2.0)
    out["gripper_body"] = body
    cover = rr(-bi + 1.1, bi - 1.1, -27.0, -24.5, I["flange_t"] + 3.1, zb - 3.1, 0.6, 6)
    out["gripper_cover"] = cover
    # S6：轴 +y_l
    sb, sh = servo_at((-8.0, 13.0, 30.0), (0, 1, 0), (1, 0, 0))
    out["S6"] = sb; out["S6_horn"] = sh
    pin = cyl_y(-8, 18.2, 24, 30, 10.5)                                                # 小齿轮 m1 z20（示意）
    out["pinion_g"] = pin
    rods = cyl_x(-bi, bi, -14, zb - 7, 2.0) + cyl_x(-bi, bi, 14, zb - 7, 2.0)
    out["rods"] = rods
    for s, name in ((1, "a"), (-1, "b")):
        xc = s * (w / 2 + 6.0)
        car = rr(xc - 7, xc + 7, -19, 19, zb - 9.4, zb - 2.6, 1.0, None)
        car -= cyl_x(xc - 8, xc + 8, -14, zb - 7, 2.2) + cyl_x(xc - 8, xc + 8, 14, zb - 7, 2.2)
        zr = 30 - 10.5 - 3.0 if s > 0 else 30 + 10.5
        arm = box(xc - 5, xc + 5, 18.0, 24.4, min(zr, zb - 9.4), max(zr + 3, zb - 6)) if s < 0 else box(xc - 5, xc + 5, 18.0, 24.4, zr, zb - 6)
        rack = box(xc - 44 if s > 0 else xc - 6, xc + 6 if s > 0 else xc + 44, 18.4, 24.0, zr, zr + 3.0)   # 齿条 50 长，全行程与小齿轮啮合
        out[f"carriage_{name}"] = car + arm + rack
        fx0, fx1 = (xc - 6, xc + 6)
        fin = rr(fx0, fx1, -8, 8, zb - 2.6, zb + 22, 1.0, 2.5)
        tip_in = xc - s * 6
        if name == "a":           # 力传感手指：指套包着称重梁，梁根固定在滑块上，指尖装在梁远端
            fin = rr(fx0, fx1, -8, 8, zb - 2.6, zb + 14, 1.0, 2.5) - box(xc - 3.1, xc + 3.1, -6.1, 6.1, zb + 3.9, zb + 15)   # 称重梁根部插槽
            sheath = rr(fx0, fx1, -8, 8, zb + 14.6, zb + 44, 1.0, 2.5) - box(fx0 + 1.8, fx1 - 1.8, -6.2, 6.2, zb + 14, zb + 45)
            out["finger_sheath_a"] = sheath
            out["load_cell"] = box(xc - 3, xc + 3, -6, 6, zb + 4, zb + 51)
            tip = rr(min(tip_in, xc + s * 7), max(tip_in, xc + s * 7), -8, 8, zb + 45, zb + 68, 1.2, 2.5)
            tip = tip + rr(min(tip_in, xc), max(tip_in, xc), -8, 8, zb + 44.6, zb + 52, 0.8, None)
            out["fingertip_a"] = tip - box(xc - 3.2, xc + 3.2, -6.2, 6.2, zb + 44, zb + 51.2)
        else:
            fin = rr(fx0, fx1, -8, 8, zb - 2.6, zb + 68, 1.2, 2.5)
            fin = fin - (Pos(xc + s * 10, 0, zb + 68) * Rot(0, s * 20, 0) * Box(10, 20, 30))
        out[f"finger_{name}"] = fin
        out[f"pad_{name}"] = rr(min(tip_in, tip_in - s * 2.0), max(tip_in, tip_in - s * 2.0), -7.0, 7.0, zb + 46, zb + 67, 0.6, 2)
    out["gripper_pcb"] = box(-26, 26, -24.0, -22.4, 8, 40)
    return out

# ============================== 底盘 ==============================
ZAX = P["WHEEL_D"] / 2           # 轮轴高 60
XWS = 130.0                       # 轮舱外侧面（舵机舵盘侧）
def wheel_servo_fr():
    return servo_at((XWS - 2.0, 120, ZAX), (1, 0, 0), (0, 0, 1))      # 右前：轴 +X，长边朝上，舵机顶面在舱壁内侧
def base_body():
    b = rr(-90, 90, -100, 100, 70, 136, 4.0, 18)
    b -= rr(-87.4, 87.4, -97.4, 97.4, 66, 133.4, 0, 15.4)
    b += cyl(0, 0, 133, 136.01, 34)
    b -= cyl(0, 0, 120, 140, 18.0)
    for ang in (45, 135, 225, 315):
        t = math.radians(ang); b -= cyl(27.5 * math.cos(t), 27.5 * math.sin(t), 128, 137, 2.0)
    for y in (-60, 60):                                               # 内部加强筋
        b += box(-87.4, 87.4, y - 1.2, y + 1.2, 100, 133.4) - box(-30, 30, y - 2, y + 2, 99, 130)
    b += cyl_y(0, -101, -84, 85, 12.5)                                # 后摆桥轴承座（608 x2）
    b -= cyl_y(0, -110, -80, 85, 11.0)
    b += box(-34, 34, 97.4, 100.1, 72, 110)                            # 前桥安装面加厚
    for x in (-24, 24):
        for z in (80, 100): b -= cyl_y(x, 90, 110, z, 1.7)
    for x in (-60, 60):                                                # 后摆桥限位/减震座
        b += box(x - 9, x + 9, -112, -100, 112, 122)
    for x in (-70, 70):                                                # 底板螺钉柱（M3 热熔螺母）
        for y in (-80, 80): b += cyl(x, y, 72.5, 86, 4.0) - cyl(x, y, 72, 80, 2.0)
    for (x, y) in RISER_FIX: b -= cyl(x, y, 130, 137, 1.7)              # 腰座固定：M3 从车体内向上拧入腰座耳的热熔螺母
    # 侧面装饰槽
    for sx in (1, -1):
        b -= box(*sorted((sx * 89, sx * 91)), -70, 70, 112, 114)
    return b
def base_bottom():
    b = rr(-87.0, 87.0, -97.0, 97.0, 70, 72.5, 0.6, 15)
    for x in (-70, 70):
        for y in (-80, 80): b -= cyl(x, y, 69, 74, 1.7)
    for k in range(6):
        b -= rr(-50, 50, -40 + k * 16, -34 + k * 16, 69, 74, 0, 2.5)
    for (x, y) in CB_HOLES: b -= cyl(x, y, 69, 74, 1.7)                 # 底盘板铜柱
    return b

def wheel_pod():
    """轮舱（右前，零件四只通用：其余三只为平移或绕 Z 转 180°）。舵机从内侧（-X）装入，装到前/后桥侧板上后封闭。"""
    b = rr_axis((90.0, 98, 40), (XWS, 142, 102), 3.0, 10, "x")
    b -= box(89, XWS - 1.8, 107.4, 132.6, ZAX - 10.4 - 0.4, ZAX + 35.4)                  # 舵机腔（舵机顶面贴 1.8 mm 外壁）
    b += cyl_x(XWS - 2.0, XWS + 7.5, 120, ZAX, 15.0)                                     # 6806 轴承轴台 Φ30
    b -= cyl_x(XWS - 3, XWS + 8, 120, ZAX, 11.5)                                         # 舵盘/轮毂芯通孔
    for z in (52, 92):
        for y in (106, 134): b -= cyl_x(88, 97, y, z, 2.0)                                  # 热熔螺母
    b -= box(88, 96, 112, 128, 92, 103)                                                  # 出线
    return b
RISER_FIX = [(-74.0, 0.0), (74.0, 0.0), (0.0, -64.0), (0.0, 64.0)]       # 腰座底部 4 个 M3 固定点
def waist_riser():
    """腰座（底盘上的胯部）：从车体顶面过渡到躯干底面截面，顶板装底盘侧腰口插头。PETG。"""
    zb, zt = 136.0, ZW + P["ZL"] - I["flange_t"]                       # 136 -> 176
    secs = [Pos(0, 0, zb) * RectangleRounded(170, 150, 30), Pos(0, 0, zt) * RectangleRounded(168, 112, 26)]
    o = loft(secs)
    o = try_fillet(o, o.edges().group_by(Axis.Z)[-1], 3.0)
    i = loft([Pos(0, 0, zb - 0.1) * RectangleRounded(170 - 5.2, 150 - 5.2, 27.4), Pos(0, 0, zt - 4) * RectangleRounded(168 - 5.2, 112 - 5.2, 23.4)])
    b = o - i
    b -= cyl(0, 0, zt - 5, zt + 1, 18.0)                                # 走线孔
    for ang in (45, 135, 225, 315):                                    # 腰口插头 4 x M3
        t = math.radians(ang); b -= cyl(27.5 * math.cos(t), 27.5 * math.sin(t), zt - 5, zt + 1, 1.7)
    b -= (loft([Pos(0, 0, zb + 13.4) * RectangleRounded(171, 151, 30.5), Pos(0, 0, zb + 14.6) * RectangleRounded(171, 151, 30.5)])
          - loft([Pos(0, 0, zb + 13) * RectangleRounded(166, 146, 28), Pos(0, 0, zb + 15) * RectangleRounded(166, 146, 28)]))   # 装饰分型线
    for (x, y) in RISER_FIX:                                            # 底部固定耳 8 mm 厚，内嵌 M3 热熔螺母
        ex = box(x - 7, x + 7, y - 7, y + 7, zb, zb + 8)
        reach = box(*sorted((x, x + (11 if x > 0 else -11))), y - 7, y + 7, zb, zb + 8) if abs(x) > 1 else box(x - 7, x + 7, *sorted((y, y + (11 if y > 0 else -11))), zb, zb + 8)
        b += (ex + reach) & o
        b -= cyl(x, y, zb - 1, zb + 6, 2.0)
    for k in range(4):                                                  # 前侧散热槽（底盘板）
        x = -21 + k * 14
        b -= rr(x - 2.5, x + 2.5, 50, 80, zb + 20, zb + 32, 1.2, None)
    return b

def front_beam():
    b = rr_axis((-90.0, 100.2, 70), (90.0, 116, 100), 2.0, 8, "x")
    b += rr_axis((-90.0, 100.2, 46), (-84.0, 142, 100), 1.5, 6, "y") + rr_axis((84.0, 100.2, 46), (90.0, 142, 100), 1.5, 6, "y")
    b -= box(-60, 60, 104, 116.1, 74, 96)
    b += box(-26, 26, 116, 140, 92, 100) - box(-20, 20, 120, 136, 91, 101)                # 雷达预留座
    for x in (-24, 24):
        for z in (80, 100): b -= cyl_y(x, 99, 118, z, 1.7)
    for (x, y) in ((-17, 122), (17, 122), (-17, 134), (17, 134)): b -= cyl(x, y, 90, 101, 1.3)
    for sx in (1, -1):
        for z in (52, 92):
            for y in (106, 134): b -= cyl_x(*sorted((sx * 82, sx * 92)), y, z, 1.7)
    return b
def rear_beam():
    """后摆桥：绕 Y 轴（z=82）摆动 ±10°，两端装轮舱。"""
    b = rr_axis((-90.0, -142, 46), (90.0, -102.6, 70), 2.0, 8, "x")
    b = rr_axis((-90.0, -126, 64), (90.0, -112, 90), 2.0, 6, "x")
    b += rr_axis((-90.0, -142, 46), (-84.0, -100.2, 100), 1.5, 6, "y") + rr_axis((84.0, -142, 46), (90.0, -100.2, 100), 1.5, 6, "y")
    b += cyl_y(0, -126, -102.6, 85, 16.0)
    b -= cyl_y(0, -130, -100, 85, 4.05)
    for sx in (1, -1):
        b += box(sx * 60 - 8, sx * 60 + 8, -118, -104, 90, 100)
        for z in (52, 92):
            for y in (-134, -106): b -= cyl_x(*sorted((sx * 82, sx * 92)), y, z, 1.7)
    return b
def pivot_shaft():
    return cyl_y(0, -128, -86, 85, 4.0)
def pivot_bearings():
    return (cyl_y(0, -99, -92, 85, 11.0) - cyl_y(0, -100, -90, 85, 4.0)) + (cyl_y(0, -91, -84, 85, 11.0) - cyl_y(0, -92, -83, 85, 4.0))
def dampers():
    """后摆桥减震：两组压簧 + TPU 缓冲块（示意）。"""
    out = None
    for x in (-60, 60):
        s = cyl(x, -111, 100, 112, 5.0) - cyl(x, -111, 99, 113, 3.8)
        out = s if out is None else out + s
    return out
def wheel_hub():
    """轮毂：6806 轴承套在轮舱轴台上承受轮载，舵盘只经中心芯传扭矩。"""
    b = cyl_x(XWS + 8.5, XWS + 12.0, 120, ZAX, 41.0)                  # 轮盘
    b += cyl_x(XWS + 0.5, XWS + 8.6, 120, ZAX, 24.0) - cyl_x(XWS, XWS + 9, 120, ZAX, 21.0)        # 轴承套（6806 外径 42）
    b += cyl_x(XWS + 0.5, XWS + 4 + P["WHEEL_W"] + 1.0, 120, ZAX, 45.0) - cyl_x(XWS, XWS + 44, 120, ZAX, 41.5)   # 轮辋
    b += (cyl_x(XWS + 0.5, XWS + 1.9, 120, ZAX, 48.0) + cyl_x(XWS + 4 + P["WHEEL_W"] - 0.4, XWS + 4 + P["WHEEL_W"] + 1.0, 120, ZAX, 48.0)) - cyl_x(XWS, XWS + 44, 120, ZAX, 41.5)   # 轮缘挡边
    b += cyl_x(XWS + 3.1, XWS + 8.6, 120, ZAX, 11.0)                  # 中心芯：插入轴台孔，端面贴舵盘
    for k in range(6):                                                # 辐条减重孔
        t = math.radians(k * 60 + 30); b -= cyl_x(XWS + 7, XWS + 13, 120 + 31 * math.cos(t), ZAX + 31 * math.sin(t), 7.0)
    for a in range(4):
        t = math.radians(45 + 90 * a); b -= cyl_x(XWS + 2, XWS + 14, 120 + 6 * math.cos(t), ZAX + 6 * math.sin(t), 1.1)
    b += cyl_x(XWS + 12.0, XWS + 13.5, 120, ZAX, 16) - cyl_x(XWS + 11.5, XWS + 14, 120, ZAX, 12)
    return b
def tire():
    """TPU 95A 轮胎，Φ120 x 38，人字花纹。"""
    x0, x1 = XWS + 3.5, XWS + 4 + P["WHEEL_W"] - 0.5
    b = cyl_x(x0, x1, 120, ZAX, 56.5) - cyl_x(x0 - 1, x1 + 1, 120, ZAX, 45.0)
    lug = None
    n = 24
    xm = (x0 + x1) / 2
    for k in range(n):
        t = 360.0 / n * k
        for side in (-1, 1):
            blk = Pos(xm + side * 8.5, 0, 0) * Rot(side * 18, 0, 0) * Box(15, 7.0, 3.5)
            blk = Pos(0, 120, ZAX) * Rot(t, 0, 0) * Pos(0, 0, 56.5 + 1.5) * blk
            lug = blk if lug is None else lug + blk
    b += lug
    b &= cyl_x(x0, x1, 120, ZAX, 60.0)
    return b
def lidar_cover():
    b = rr(-25.4, 25.4, 116.4, 139.6, 100, 106, 1.5, 4)
    b -= box(-12, 12, 124, 132, 105, 107)
    return b
CB_HOLES = [(-36.0, -26.0), (36.0, -26.0), (-36.0, 26.0), (36.0, 26.0)]
def chassis_board():   # 底盘板 80 x 60，立在 4 根 M3x6 铜柱上
    return box(-40, 40, -30, 30, 78.5, 80.1) + box(-20, 0, -10, 10, 80.1, 86.5)
