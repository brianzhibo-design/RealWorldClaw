"""RWC-B1 单臂台架第一台：零件几何。坐标与人形右臂相同（X 向右、Y 向前、Z 向上，单位 mm），台面 z = ZT。
相对人形第一版的修改（见 docs/设计说明.md）：
  * 每个舵机腔改为一面开口 + 盖板压紧（S1 肩座分成本体 + 前盖；上臂、前臂加内侧盖；腕部加底板；S2 加挡板；S6 侧盖带压块）。
  * 被动侧不再与零件做成一体的轴：改成“轴帽”从外侧穿过 6800 轴承插入，M3 轴向锁紧（叉臂先套上再装轴）。
  * S1 舵盘螺钉：从 S2 腔一侧沉孔拧入，轭架外壁开工具孔。
  * 所有热熔螺母孔都有 ≥2 mm 壁厚的凸台；腕口插座改 3 颗径向 M3 固定。
  * S1、S5 加聚四氟乙烯推力垫；走线改外部 + 关节余量；腕转 ±90°，S1 −30°~+120°。
  * 腕部摄像头改为斜看指尖。
设计值，未试制、未实测。
"""
import math, os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
H1 = os.path.normpath(os.path.join(HERE, "..", "..", "cad"))
sys.path.insert(0, H1)
from h1_base import *                     # noqa  基本体、接口
import h1_limbs as L
import h1 as _H

X0, XS1 = L.X0, L.XS1                     # 108 肩座内侧（插头法兰后面）；145 S1 顶面
PL = L.PL                                 # 叉臂夹板 x 范围
ZT = -50.0                                # 桌面高度（肩轴高于桌面 435 mm：断电下垂时指尖离桌 34 mm）
ZW = 105.0                                # 工作台面（肩轴高于工作台面 280 mm）
XSPLIT = 136.0                            # 肩座本体 / 前盖分型面（原装饰分型线）
CL = 0.2                                  # 舵机腔单边间隙
PAD = 0.5                                 # 腔底硅胶垫
SVH = SV["W"] / 2                         # 12.36

# ---------------- 紧固件孔 ----------------
INS = {"M2": (3.2, 4.5, 7.0), "M3": (4.0, 6.0, 8.0)}          # 热熔螺母：孔径、孔深、凸台外径
CLR = {"M2": 2.4, "M3": 3.4, "M5": 5.5}                         # 过孔
CB = {"M2": (4.2, 2.2), "M3": (6.2, 3.2), "M5": (9.5, 5.2)}      # 沉孔（内六角圆柱头）直径、深
def hole_axis(p, d, r, L_, back=0.0):
    """沿单位向量 d 从点 p 开始、长 L_ 的圆柱（可向后多切 back）。"""
    d = np.array(d, float); d /= np.linalg.norm(d)
    c = np.array(p, float) + d * (L_ - back) / 2
    z = Vector(*d)
    return Location(Plane(origin=tuple(c), z_dir=z)) * Cylinder(r, L_ + back)

# 每个紧固件位置登记在 HW 里：(组号, 所属零件, 头部支承面中心, 指向(头→尾), 种类, 规格, 长度)，装配检查和五金明细都用它
HW = []
def reg(gid, part, p, d, kind, size, length, note=""):
    HW.append(dict(gid=gid, part=part, p=tuple(map(float, p)), d=tuple(map(float, d)), kind=kind, size=size, L=length, note=note))

# ============================== 肩座（本体 + 前盖） ==============================
Y0S, Y1S, ZHS = -40.0, 32.0, 32.0
PSCR_ANG = (35.0, 145.0, 205.0, 335.0)    # 插头 4 x M3：离主键 90° 和全部编码键 180/225/270/315° 都 ≥20°（人形版 45° 起的孔位被 225°、315° 编码键挡住）；|y| ≤ 20，凸台留在 54 宽的模块壳内
S1_POCKET = (X0 + 1.5, XSPLIT + 0.1, -SV["L"] + SV["sx"] - CL, SV["sx"] + CL, ZS - SVH - CL, ZS + SVH + CL)   # x 109.5–136
PLUG_SCR = [(27.5 * math.cos(math.radians(a)), 27.5 * math.sin(math.radians(a))) for a in PSCR_ANG]   # 接口局部 (u,v) -> 世界 (y,z-ZS)
CAP_SCR = [(-35.0, ZS - 26.0), (-35.0, ZS + 26.0), (26.5, ZS - 26.0), (26.5, ZS + 26.0)]
BX_SCR = 127.0
BOARD = dict(x0=117.0, x1=142.0, y0=20.0, y1=21.6, z0=ZS - 27.0, z1=ZS + 27.0)
def shoulder_body():
    b = rr(X0, XSPLIT, Y0S, Y1S, ZS - ZHS, ZS + ZHS, 1.5, 2.0)      # 圆角小于最薄壁（S1 腔离前面 1.5、离侧面 4.7），角上不破
    b -= box(*S1_POCKET)                                                              # S1 腔（+X 开口，S1 由前方推入）
    b -= box(X0 + 2.5, XSPLIT + 0.1, 13.6, Y1S - 2.5, ZS - ZHS + 2.5, ZS + ZHS - 2.5)  # 臂板 / 走线腔
    b -= box(X0 + 2.5, XSPLIT + 0.1, Y0S + 2.5, S1_POCKET[2] + 0.01, ZS - ZHS + 2.5, ZS + ZHS - 2.5) & box(0, 999, -99, 99, ZS + 14, 999)   # S1 出线侧走线空间（上）
    b -= cyl_x(X0 - 1, X0 + 3, 0, ZS, 18.0)                                           # 插头走线孔 Φ36
    b -= box(X0 - 1, X0 + 6, 0, 14.0, ZS - 9, ZS + 9)                                 # 插头线 -> 臂板腔
    b -= box(112, 134, S1_POCKET[2] - 0.01, 14.0, ZS - 18, ZS - SVH - CL + 0.01)      # S1 舵机线槽（下侧）
    for (u, v) in PLUG_SCR:                                                           # 插头 4 x M3 热熔螺母：内侧凸台
        y, z = u, ZS + v
        b += cyl_x(X0 + 1, X0 + 1 + INS["M3"][1] + 2.0, y, z, INS["M3"][2] / 2) & box(X0, XSPLIT, Y0S + 1, Y1S - 1, ZS - ZHS + 1, ZS + ZHS - 1)
        b -= cyl_x(X0 - 0.1, X0 + INS["M3"][1], y, z, INS["M3"][0] / 2)
    b -= box(*S1_POCKET)
    for (y, z) in CAP_SCR:                                                            # 前盖 4 x M3：本体角上凸台（热熔螺母从分型面压入）
        b += cyl_x(XSPLIT - 10, XSPLIT, y, z, INS["M3"][2] / 2)
        b -= cyl_x(XSPLIT - INS["M3"][1], XSPLIT + 0.1, y, z, INS["M3"][0] / 2)
    for z in (ZS - 22.0, ZS + 22.0):                                                  # 臂板 2 x M2：+Y 内壁凸台
        b += cyl_y(BX_SCR, BOARD["y1"], Y1S - 2.0, z, INS["M2"][2] / 2)
        b -= cyl_y(BX_SCR, BOARD["y1"] - 0.1, BOARD["y1"] + INS["M2"][1], z, INS["M2"][0] / 2)
        b -= cyl_y(BX_SCR, Y0S - 0.1, 13.7, z, 1.75)                                  # 扳手通孔 Φ3.5：S1 装入前从 −Y 外侧穿过 S1 腔拧臂板螺钉
    return b

def shoulder_cap():
    """前盖：压紧 S1 顶面，带推力环台（配 0.5 mm 聚四氟乙烯垫）和出线孔。"""
    x1 = XS1 + 2.0
    b = rr(XSPLIT, x1, Y0S, Y1S, ZS - ZHS, ZS + ZHS, 1.5, 2.0)
    b -= box(XSPLIT - 0.1, XS1, S1_POCKET[2], S1_POCKET[3], S1_POCKET[4], S1_POCKET[5])   # 套住 S1 头部，内面压在 S1 顶面（隔 0.5 mm 垫）
    b -= box(XSPLIT - 0.1, XS1 - 1.5, 13.6, Y1S - 2.5, ZS - ZHS + 2.5, ZS + ZHS - 2.5)
    b -= cyl_x(XS1 - 3, x1 + 0.1, 0, ZS, 10.8)                                        # 舵盘孔 Φ21.6
    b += cyl_x(x1 - 0.1, x1 + 2.4, 0, ZS, 22.5) - cyl_x(x1 - 1, x1 + 3, 0, ZS, 17.5)  # 推力环台 r17.5–22.5，高 2.4（加 0.5 垫到轭架盘 0.1）
    for (y, z) in CAP_SCR:
        b -= cyl_x(XSPLIT - 0.1, x1 + 0.1, y, z, CLR["M3"] / 2) + cyl_x(x1 - CB["M3"][1], x1 + 0.1, y, z, CB["M3"][0] / 2)
        reg("B10", "shoulder_cap", (x1 - CB["M3"][1], y, z), (-1, 0, 0), "shcs", "M3", 12, "前盖 → 肩座本体")
    for (y, z) in CAP_SCR:                                                            # 螺钉穿过臂板腔的一段加管状凸台
        if y > 0: b += cyl_x(XSPLIT, x1, y, z, 4.0)
    for (y, z) in CAP_SCR:
        b -= cyl_x(XSPLIT - 0.1, x1 + 0.1, y, z, CLR["M3"] / 2) + cyl_x(x1 - CB["M3"][1], x1 + 0.1, y, z, CB["M3"][0] / 2)
    b -= cyl_x(XS1 - 3, x1 + 0.1, 21.0, ZS + 19.0, 5.0)                               # 出线孔 Φ10（在轭架盘外）
    return b

def ptfe_ring(r0, r1, x=None, z=None, axis="x"):
    if axis == "x": return cyl_x(x, x + 0.5, 0, ZS, r1) - cyl_x(x - 1, x + 2, 0, ZS, r0)
    return cyl(L.XA, 0, z, z + 0.5, r1) - cyl(L.XA, 0, z - 1, z + 2, r0)

def arm_board():
    b = box(BOARD["x0"], BOARD["x1"], BOARD["y0"], BOARD["y1"], BOARD["z0"], BOARD["z1"])
    b += box(BOARD["x0"] + 4, BOARD["x0"] + 16, BOARD["y0"] - 4, BOARD["y0"], ZS - 10, ZS + 10)    # 接插件（示意）
    for z in (ZS - 22.0, ZS + 22.0):
        reg("B11", "arm_board", (BX_SCR, BOARD["y0"], z), (0, 1, 0), "pan", "M2", 5, "臂板 → 肩座本体热熔螺母")
    return b

# ============================== 肩关节轭架（S1 输出，装 S2） ==============================
XY0 = XS1 + SV["horn_z1"]                 # 150 舵盘顶面
S2_POCKET = (L.XA - SVH - CL, L.XA + SVH + CL, -17.5 - CL, 17.7, ZS - SV["L"] + SV["sx"] - CL, ZS + SV["sx"] + CL)
YOKE_SHAFT_Y = -21.9
YOKE_ENV = cyl_y(L.XA, -40, 40, ZS, 39.5)        # 轭架与挡板都收在绕 S2 轴 R39.5 以内，上臂（R≥40）侧摆时不碰
def shoulder_yoke():
    x0 = XY0
    b = cyl_x(x0, x0 + 5, 0, ZS, 22.8)
    b += rr(x0 + 3, L.XA + 15.5, -22.0, 17.0, ZS - 38, ZS + 15, 2.0, None)
    b &= YOKE_ENV
    b -= box(*S2_POCKET)                                                              # S2 腔：+Y 开口，S2 向 −Y 推入
    b -= cyl_x(L.XA + 10, L.XA + 17, 0, ZS, 9.0)                                      # 外壁工具孔 Φ18：起子由此直达 S1 舵盘螺钉
    for a in range(4):                                                                # S1 舵盘 4 x M2：通孔 + S2 腔侧沉孔
        t = math.radians(45 + 90 * a); y, z = 6 * math.cos(t), ZS + 6 * math.sin(t)
        b -= cyl_x(x0 - 1, S2_POCKET[0] + 0.1, y, z, CLR["M2"] / 2)
        b -= cyl_x(x0 + 7.0, S2_POCKET[0] + 0.1, y, z, CB["M2"][0] / 2)
        reg("B20", "shoulder_yoke", (x0 + 7.0, y, z), (-1, 0, 0), "shcs", "M2", 10, "轭架 → S1 舵盘（先拧，再装 S2）")
    b -= cyl_x(x0 - 1, x0 + 7.1, 0, ZS, 3.8)                                          # 舵盘中心螺钉头让位
    b += cyl_y(L.XA, -28.0, YOKE_SHAFT_Y + 0.1, ZS, 4.95)                         # 被动侧轴 Φ9.9（6800 内圈），与轭架一体
    # S2 挡板 2 x M2 热熔螺母（舵盘一侧壁）
    for z in (ZS - 30.0, ZS - 19.0):
        b -= cyl_y(158.0, 17.0 - INS["M2"][1], 17.1, z, INS["M2"][0] / 2)
    return b

def s2_keeper():
    """S2 挡板：挡住 S2 不从 +Y 口退出（舵盘下方，不碰上臂夹板）。"""
    b = rr(155.0, 190.0, 17.0, 19.6, ZS - 35.0, ZS - 14.0, 0.8, 2.0)
    b -= box(163.2, 188.8, 16.9, 17.8, ZS - 36.0, ZS - 13.0)                           # 让开 S2 端面（隔 0.3 mm）
    b &= YOKE_ENV
    for z in (ZS - 30.0, ZS - 19.0):
        b -= cyl_y(158.0, 17.0, 20.0, z, CLR["M2"] / 2)
        reg("B21", "s2_keeper", (158.0, 19.6, z), (0, -1, 0), "pan", "M2", 6, "S2 挡板 → 轭架")
    return b

# ============================== 上臂（壳 + 内侧盖 + 肩部舵盘夹板） ==============================
# 叉臂装配：被动侧夹板（带 6800）与本体一体，先沿轴向套上对方的一体轴；舵盘侧夹板单独打印，最后拧到舵盘和本体上。
def _tube(z0, z1, wy=28.0, r=9.0):
    return rr_axis((156.0, -wy, z0), (196.0, wy, z1), 3.0, r, "z")
def _pocket_x(zc):                         # 关节舵机腔（轴 +X，顶面 x=193.5，长边朝上）
    return box(193.5 - SV["H"] - PAD, 194.0, -SVH - CL, SVH + CL, zc - SV["sx"] - CL, zc + SV["L"] - SV["sx"] + CL)
def _open_x(zc):                           # 内侧推入口
    return box(155.9, 158.1, -SVH - CL, SVH + CL, zc - SV["sx"] - CL, zc + SV["L"] - SV["sx"] + CL)
LID_SCR = lambda zc: [(0.0, zc - 14.5), (-10.0, zc + 40.0), (10.0, zc + 40.0)]     # 3 x M2：一颗在关节圆下方，两颗在舵机上方
def _lid_outline(zc, c):
    """内侧盖外形（c = 单边放大量，用于壳上的沉槽）：下端随关节圆 R18，上端方形。"""
    o = box(156.0 - (0.1 if c else 0), 158.0, -19.0 - c, 19.0 + c, zc, zc + 45.0 + c) + cyl_x(156.0 - (0.1 if c else 0), 158.0, 0, zc, 19.0 + c)   # 外缘离关节圆 ≥1.8
    return o
def _lid_holes(b, zc):
    for (y, z) in LID_SCR(zc):
        if z > zc:
            b += cyl_x(158.0, 158.0 + INS["M2"][1] + 1.0, y, z, INS["M2"][2] / 2)
        b -= cyl_x(158.0 - 0.1, 158.0 + INS["M2"][1], y, z, INS["M2"][0] / 2)
    return b
def _shell_outer(zc):
    if zc == ZE: return _tube(ZE - 22, ZS - 40) + cyl_x(156, 196, 0, ZE, 22.0)
    return _tube(ZWP - 4, ZE - 37.0, wy=25.0, r=8.0) + cyl_x(156, 196, 0, ZWP, 21.0)
def _horn_holes_x(b, xa, xb, zc, gid, part, note):
    for a in range(4):
        t = math.radians(45 + 90 * a); y, z = 6 * math.cos(t), zc + 6 * math.sin(t)
        b -= cyl_x(xa, xb + 0.1, y, z, CLR["M2"] / 2) + cyl_x(xb - 1.6, xb + 0.1, y, z, 2.1)
        reg(gid, part, (xb - 1.6, y, z), (-1, 0, 0), "shcs", "M2", 6, note)
    b -= cyl_x(xa, xb + 0.1, 0, zc, 3.8)
    return b
def _cable_groove(b, z0, z1):
    """背面（−Y）外部走线槽 8 x 5。"""
    return b - box(172.0, 180.0, -28.1, -23.0, z0, z1)
UA_TAB = [(166.0, ZS - 51.0), (186.0, ZS - 51.0)]
def upper_arm():
    b = _tube(ZE - 22, ZS - 40)
    y0, y1 = -28.2, -23.2                                                             # 被动侧夹板（−Y），一体
    b += (cyl_y(L.XA, y0, y1, ZS, 24.0) + box(L.XA - 20, L.XA + 20, y0, y1, ZS - 42, ZS)) & box(157.5, 999, -99, 99, 0, 999)
    b += cyl_x(156, 196, 0, ZE, 22.0) & box(0, 999, -22, 22, ZE - 30, ZE)
    b -= _pocket_x(ZE); b -= _open_x(ZE); b -= _lid_outline(ZE, 0.15)
    b -= cyl_x(193, 198, 0, ZE, 10.8)
    b -= cyl_y(L.XA, -28.3, -23.1, ZS, 9.52)                                          # 6800 座 Φ19.04
    b -= box(156.0, 196.0, 23.1, 28.1, ZS - 42.1, ZS - 39.9)                          # 舵盘夹板唇口槽
    for (x, z) in UA_TAB:                                                             # 舵盘夹板 2 x M3 热熔螺母（+Y 面）
        b -= cyl_y(x, 28.0 - INS["M3"][1], 28.1, z, INS["M3"][0] / 2)
    b -= box(160, 192, -18, 18, ZE + 30, ZS - 43)                                     # S3 出线腔（顶壁 3 mm）
    b -= box(170, 182, -28.1, -18, ZS - 48, ZS - 43.5)
    b = _cable_groove(b, ZE + 26, ZS - 43.5)
    b = _lid_holes(b, ZE)
    return b
def ua_horn_plate():
    """上臂舵盘夹板（+Y）：4 x M2 拧到 S2 舵盘，2 x M3 拧到上臂本体。"""
    b = (cyl_y(L.XA, 23.2, 28.0, ZS, 24.0) + box(L.XA - 20, L.XA + 20, 23.2, 28.0, ZS - 42, ZS)) & box(157.5, 999, -99, 99, 0, 999)
    b += box(158.0, 194.0, 28.0, 32.0, ZS - 58, ZS - 40)                              # 下伸舌板（贴上臂 +Y 面外）
    for a in range(4):
        t = math.radians(45 + 90 * a); x, z = L.XA + 6 * math.cos(t), ZS + 6 * math.sin(t)
        b -= cyl_y(x, 22, 28.1, z, CLR["M2"] / 2) + cyl_y(x, 26.4, 28.1, z, 2.1)
        reg("B22", "ua_horn_plate", (x, 26.4, z), (0, -1, 0), "shcs", "M2", 6, "上臂舵盘夹板 → S2 舵盘")
    b -= cyl_y(L.XA, 22, 28.1, ZS, 3.8)
    for (x, z) in UA_TAB:
        b -= cyl_y(x, 27.9, 32.1, z, CLR["M3"] / 2) + cyl_y(x, 30.0, 32.1, z, CB["M3"][0] / 2)
        reg("B23", "ua_horn_plate", (x, 30.0, z), (0, -1, 0), "shcs", "M3", 8, "上臂舵盘夹板 → 上臂")
    return b
def lid(zc, name):
    """内侧盖 2 mm：盖住舵机推入口，压住舵机底面（隔 0.5 mm 垫）；外侧一体被动轴 Φ9.9（穿下一节的 6800）。4 x M2 沉头。"""
    b = _lid_outline(zc, 0.0) & _shell_outer(zc)
    b += cyl_x(PL[0][0], 156.05, 0, zc, 4.95)                                         # 被动轴
    b += cyl_x(PL[0][1] + 0.1, 156.05, 0, zc, 7.0)                                    # 轴肩（顶住轴承内圈）
    for (y, z) in LID_SCR(zc):
        b -= cyl_x(155.9, 158.1, y, z, CLR["M2"] / 2) + Pos(155.9, y, z) * Rot(0, 90, 0) * Cone(2.2, 1.2, 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        reg("B31" if name == "upper" else "B41", f"{name}_lid", (156.0, y, z), (1, 0, 0), "csk", "M2", 6, f"{'上臂' if name == 'upper' else '前臂'}内侧盖 → 壳")
    return b

# ============================== 前臂（壳 + 内侧盖 + 肘部舵盘夹板） ==============================
ZC = ZE - 37.0
FA_TAB = [(-14.0, ZE - 40.5), (14.0, ZE - 40.5)]
def forearm():
    b = _tube(ZWP - 4, ZC, wy=25.0, r=8.0)
    x0, x1 = PL[0]
    b += cyl_x(x0, x1, 0, ZE, 22.0) + box(x0, x1, -22, 22, ZE - 44, ZE)               # 被动侧夹板（内侧），一体
    b += rr_axis((PL[0][0], -22, ZE - 44), (198.5, 22, ZC), 0, 5, "z")                # 套环
    b += cyl_x(156, 196, 0, ZWP, 21.0) & box(0, 999, -22, 22, ZWP - 30, ZWP)
    b -= _pocket_x(ZWP); b -= _open_x(ZWP); b -= _lid_outline(ZWP, 0.15)
    b -= cyl_x(193, 198, 0, ZWP, 10.8)
    b -= box(160, 192, -16, 16, ZWP + 30, ZC - 2)
    b -= cyl_x(PL[0][0] - 1, PL[0][1] + 0.5, 0, ZE, 9.52)                             # 6800 座
    b -= cyl_x(PL[0][0] - 1, PL[0][1] + 1, 0, ZE, 6.0)
    b -= box(196.0, 198.6, -4.1, 4.1, ZE - 44.1, ZC + 0.1)                            # 舵盘夹板定位舌槽
    for (y, z) in FA_TAB:
        b -= cyl_x(198.5 - INS["M3"][1], 198.6, y, z, INS["M3"][0] / 2)
    b -= box(193.0, 200, -5, 5, L.ZT0, L.ZT1)                                         # 示教键孔
    b = _cable_groove(b, ZWP + 26, ZC - 2)
    b = _lid_holes(b, ZWP)
    return b
def fa_horn_plate():
    """肘部舵盘夹板（外侧）：4 x M2 到 S3 舵盘，2 x M3 + 定位舌到前臂套环。"""
    x0, x1 = PL[1]
    b = cyl_x(x0, x1, 0, ZE, 22.0) + box(x0, x1, -22, 22, ZE - 44, ZE)
    b += box(196.2, x0 + 0.1, -4.0, 4.0, ZE - 44.0, ZC)                               # 定位舌
    b = _horn_holes_x(b, x0 - 0.1, x1, ZE, "B32", "fa_horn_plate", "肘舵盘夹板 → S3 舵盘")
    for (y, z) in FA_TAB:
        b -= cyl_x(x0 - 0.1, x1 + 0.1, y, z, CLR["M3"] / 2) + cyl_x(x1 - CB["M3"][1], x1 + 0.1, y, z, CB["M3"][0] / 2)
        reg("B33", "fa_horn_plate", (x1 - CB["M3"][1], y, z), (-1, 0, 0), "shcs", "M3", 8, "肘舵盘夹板 → 前臂套环")
    return b

# ============================== 腕部（壳 + 底板 + 腕俯仰舵盘夹板） ==============================
S5_POCKET = (L.XA - SV["sx"] - CL, L.XA + SV["L"] - SV["sx"] + CL, -SVH - CL, SVH + CL, ZWP - 62.0, ZWP - 62.0 + SV["H"] + PAD)
FLOOR = (ZWP - 64.0, ZWP - 62.0)            # 底板 z 136–138
FLOOR_SCR = [(163.0, -19.0), (163.0, 19.0), (205.0, -19.0), (205.0, 19.0)]
WR_TAB = [(-16.0, ZWP - 40.0), (16.0, ZWP - 40.0)]
def wrist():
    b = rr_axis((PL[0][0], -26, FLOOR[1]), (213.0, 26, ZWP - 26), 3.0, 9, "z")
    b += rr_axis((156.0, -24.0, ZWP - 27.0), (213.0, 24.0, ZWP - 24.0), 1.0, 6, "z")   # S5 腔顶加厚到 2.5（离腕俯仰轴 24，前臂关节圆 R21 外）
    x0, x1 = PL[1]
    b += cyl_x(x0, x1, 0, ZWP, 22.0) + box(x0, x1, -22, 22, ZWP - 30, ZWP)               # 舵盘侧夹板（外侧），一体
    b -= box(*S5_POCKET[:4], S5_POCKET[4] - 0.1, S5_POCKET[5])                       # S5 腔：底面开口，S5 由下向上推入
    b = _horn_holes_x(b, x0 - 0.1, x1, ZWP, "B42", "wrist", "腕部 → S4 舵盘")
    for (y, z) in WR_TAB:                                                             # 轴承夹板 2 x M3 热熔螺母（−X 面）
        b -= cyl_x(PL[0][0] - 0.1, PL[0][0] + INS["M3"][1], y, z, INS["M3"][0] / 2)
    for (x, y) in FLOOR_SCR:
        b -= cyl(x, y, FLOOR[1] - 0.1, FLOOR[1] + INS["M2"][1], INS["M2"][0] / 2)
    b -= box(196.0, 213.1, -6.0, 6.0, FLOOR[1] + 6, ZWP - 26.1)                       # S5 出线口
    return b
def wr_bearing_plate():
    """腕俯仰被动侧夹板（内侧，带 6800）：腕部先从下方装上并拧好舵盘，再把本件沿 +X 套上前臂盖的轴，2 x M3 拧到腕部 −X 面。"""
    x0, x1 = PL[0]
    b = cyl_x(x0, x1, 0, ZWP, 22.0) + box(x0, x1, -22, 22, ZWP - 26.0, ZWP)
    b += box(x0 - 5.0, x0, -24.0, 24.0, ZWP - 48.0, ZWP - 22.0)                         # 下伸板（贴腕部 −X 面外）
    b -= cyl_x(x0 - 6, x1 + 0.5, 0, ZWP, 9.52)
    b -= cyl_x(x0 - 6, x1 + 1, 0, ZWP, 6.0) - cyl_x(x0 + 0.8, x1 + 1, 0, ZWP, 9.6)
    for (y, z) in WR_TAB:
        b -= cyl_x(x0 - 5.1, x0 + 0.1, y, z, CLR["M3"] / 2) + cyl_x(x0 - 5.1, x0 - 5.0 + CB["M3"][1], y, z, CB["M3"][0] / 2)
        reg("B44", "wr_bearing_plate", (x0 - 5.0 + CB["M3"][1], y, z), (1, 0, 0), "shcs", "M3", 8, "腕轴承夹板 → 腕部")
    return b
def wrist_floor():
    b = rr(PL[0][0] + 1, 212.0, -25.0, 25.0, *FLOOR, 0.5, 8)
    b -= cyl(L.XA, 0, FLOOR[0] - 1, FLOOR[1] + 1, 10.8)
    b += cyl(L.XA, 0, FLOOR[0] - 2.4, FLOOR[0] + 0.1, 20.0) - cyl(L.XA, 0, FLOOR[0] - 3, FLOOR[0] + 1, 12.0)   # 推力环台 r12–20
    for (x, y) in FLOOR_SCR:
        b -= cyl(x, y, FLOOR[0] - 0.1, FLOOR[1] + 0.1, CLR["M2"] / 2) + Pos(x, y, FLOOR[0] - 0.01) * Cone(2.2, 1.2, 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        reg("B43", "wrist_floor", (x, y, FLOOR[0]), (0, 0, 1), "csk", "M2", 6, "腕底板 → 腕部")
    b -= box(196.0, 212.1, -6.0, 6.0, FLOOR[0] - 0.1, FLOOR[1] + 0.1)
    return b

# ============================== 腕法兰（S5 输出，装腕口插座） ==============================
ZFT = ZWP - 62 - SV["horn_z1"]              # 133 法兰顶面
RAD_ANG = (30.0, 130.0, 270.0)              # 腕口插座 3 x M3 径向螺钉（世界角，自 +X 逆时针；150° 处是预断开关，改 130°）
CAM_C = np.array([L.XA, 66.0, ZSP - 4.0])   # 摄像头光心
CAM_D = np.array([0.0, -0.508, -0.861])     # 光轴：斜看指尖
def wrist_flange():
    b = cyl(L.XA, 0, ZSP + 0.2, ZFT, 46.0)
    b = try_fillet(b, b.edges().group_by(Axis.Z)[-1], 3.0)
    b -= cyl(L.XA, 0, ZSP - 1, ZSP + I["sock_d"] + I["cap_t"] + 0.2, 43.3)            # 插座腔
    b -= cyl(L.XA, 0, ZSP + 20, ZFT - 2.8, 16)
    b -= box(L.XA + 41, L.XA + 50, -8.3, 8.3, ZSP + 2.0, ZSP + 12.0)                  # 释放钮出口
    b += (cyl(L.XA, 0, ZSP + 0.2, ZSP + 13.0, 51.5) - cyl(L.XA, 0, ZSP - 1, ZSP + 14, 45.8)) & box(L.XA + 38, L.XA + 60, -12.5, 12.5, 0, 999)   # 释放钮护圈
    b -= box(L.XA + 44, L.XA + 52, -8.3, 8.3, ZSP + 2.0, ZSP + 12.0)                  # 护圈窗口打通到外面
    b -= box(L.XA + 41, L.XA + 47, -6.5, 6.5, ZSP - 1, ZSP + 2.1)                     # 锁板凸耳随插座由下推入的让位槽
    for a in range(4):                                                                # S5 舵盘 4 x M2：从法兰腔内向上拧（先于插座）
        t = math.radians(45 + 90 * a); x, y = L.XA + 6 * math.cos(t), 6 * math.sin(t)
        b -= cyl(x, y, ZFT - 3.5, ZFT + 1, CLR["M2"] / 2) + cyl(x, y, ZFT - 5, ZFT - 2.8 + 0.6, 2.1)
        reg("B50", "wrist_flange", (x, y, ZFT - 2.2), (0, 0, 1), "shcs", "M2", 6, "腕法兰 → S5 舵盘（先拧，再装插座）")
    b -= cyl(L.XA, 0, ZFT - 3.5, ZFT + 1, 3.8)
    for ang in RAD_ANG:                                                               # 径向 M3：过孔 + 沉台
        t = math.radians(ang); ux, uy = math.cos(t), math.sin(t)
        p_out = (L.XA + 46.0 * ux, 46.0 * uy, ZSP + 12.0)
        b -= hole_axis(p_out, (-ux, -uy, 0), CLR["M3"] / 2, 5.0, back=1.0)
        b -= hole_axis((L.XA + 47.5 * ux, 47.5 * uy, ZSP + 12.0), (-ux, -uy, 0), CB["M3"][0] / 2, 2.0, back=2)
        reg("B51", "wrist_flange", (L.XA + 45.5 * ux, 45.5 * uy, ZSP + 12.0), (-ux, -uy, 0), "shcs", "M3", 8, "腕口插座 → 腕法兰（径向）")
    # 摄像头支架：从法兰 +Y 侧伸出，斜向下
    arm_ = box(L.XA - 8, L.XA + 8, 40.0, 60.0, ZSP + 2.0, ZSP + 10.0)
    seat = Location(Plane(origin=tuple(CAM_C - CAM_D * 4.0), x_dir=(1, 0, 0), z_dir=tuple(-CAM_D))) * Box(31, 31, 6)
    hole = Location(Plane(origin=tuple(CAM_C - CAM_D * 1.0), x_dir=(1, 0, 0), z_dir=tuple(-CAM_D))) * Box(25.6, 25.6, 6.2)
    b += (arm_ + seat) - cyl(L.XA, 0, ZSP - 1, ZSP + I["sock_d"] + I["cap_t"] + 0.2, 43.3)
    b -= hole
    b -= Location(Plane(origin=tuple(CAM_C), x_dir=(1, 0, 0), z_dir=tuple(-CAM_D))) * Cylinder(5.0, 30)
    for sx in (-1, 1):
        q = CAM_C - CAM_D * 5.5 + np.array([sx * 10.5, 0, 0])
        b -= Location(Plane(origin=tuple(q), x_dir=(1, 0, 0), z_dir=tuple(-CAM_D))) * Cylinder(CLR["M2"] / 2, 12)
        reg("B52", "wrist_flange", tuple(q - CAM_D * 4.0), tuple(CAM_D), "pan", "M2", 8, "腕摄像头 → 法兰（M2 螺母）")
    b -= box(L.XA - 4, L.XA + 4, 38, 47, ZSP + 2, ZFT - 6)                            # USB 线槽
    b -= _predet_clear(_H.M_frame((L.XA, 0, ZSP), (1, 0, 0), (0, 0, -1)), open_to=(2, ZSP - 0.1))
    return b
def wrist_camera():
    pl = Location(Plane(origin=tuple(CAM_C), x_dir=(1, 0, 0), z_dir=tuple(-CAM_D)))
    return pl * (Pos(0, 0, -1.0) * Box(25, 25, 1.6) + Pos(0, 0, -5.0) * Cylinder(4.6, 7.0))
def wrist_lens():
    pl = Location(Plane(origin=tuple(CAM_C), x_dir=(1, 0, 0), z_dir=tuple(-CAM_D)))
    return pl * (Pos(0, 0, -9.5) * Cylinder(3.6, 3.0))

def _predet_clear(M, c=0.6, open_to=None):
    """插座外侧的释放预断开关：在宿主件上让出 0.6 mm 间隙的方腔；open_to=(轴, 坐标) 把腔一直开到装入面，插座连开关一起推入。"""
    bb = _H.apply(predet_switch(), M).bounding_box()
    lo = [bb.min.X - c, bb.min.Y - c, bb.min.Z - c]; hi = [bb.max.X + c, bb.max.Y + c, bb.max.Z + c]
    if open_to:
        k, v = open_to
        if v < lo[k]: lo[k] = v
        else: hi[k] = v
    return box(lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])

def plug_b1(code):
    """插头：直接调用 h1_base.plug_body（导入倒角、背撑、出线窗、磁铁孔、销孔与人形版完全一致），只改两项：
    4 x M3 沉头孔改到 PSCR_ANG；走线腔打通到模块一侧。导入倒角与人形版共用 1.5×45°（原因见 plug_body 说明）。"""
    return plug_body(code, screw_angs=PSCR_ANG, cavity_top=I["flange_t"] + 0.1)

def grip_sleeve_b1():
    """握持套：TPU，背面（−Y）在走线槽位置开 8 mm 口，侧向扣上前臂（不必从下往上套过 S4 舵盘），外部线缆从开口进出。"""
    return L.grip_sleeve() - box(172.0, 180.0, -29.0, -24.0, 200.0, 260.0)

def socket_b1(code, radial=False):
    """插座：直接调用 h1_base.socket_body（锁、键、口板腔、上限位台阶与人形版完全一致），只换固定孔：
    （a）背面 4 x M3 热熔螺母，或（b）radial：腕口 3 x M3 径向热熔螺母。"""
    R = I
    def mount(b):
        if radial:
            for ang in RAD_ANG:
                a = math.radians(ang); ux, uy = math.cos(a), math.sin(a)
                b -= hole_axis((R["sock_r"] * ux, R["sock_r"] * uy, -12.0), (-ux, -uy, 0), INS["M3"][0] / 2, INS["M3"][1], back=0.5)
        else:
            for ang in (60, 120, 240, 300):
                t = math.radians(ang); b -= cyl(39.3 * math.cos(t), 39.3 * math.sin(t), -R["sock_d"] - 0.1, -R["sock_d"] + INS["M3"][1], INS["M3"][0] / 2)
        return b
    return socket_body(code, mount=mount)

def socket_cap_b1(radial=False):
    b = socket_cap()
    if radial:                                  # 腕口：后盖不需要螺钉孔
        pass
    return b

# ============================== 夹爪：在人形夹爪上补凸台、孔、S6 压块 ==============================
def gripper_parts():
    g = dict(L.gripper_parts())
    body = g["gripper_body"]
    for (x, y) in [(27.5 * math.cos(math.radians(a)), 27.5 * math.sin(math.radians(a))) for a in PSCR_ANG]:
        body += cyl(x, y, I["flange_t"] + 2.0, I["flange_t"] + 2.0 + INS["M3"][1] + 1.5, INS["M3"][2] / 2)   # 插头 M3 热熔螺母凸台
        body -= cyl(x, y, I["flange_t"] - 0.1, I["flange_t"] + INS["M3"][1] + 0.5, INS["M3"][0] / 2)
    for x in (-20.4, 29.4):                                                          # S6 定位肋
        body += box(x - 1.0, x + 1.0, -22.0, 13.0, 17.4, 42.6) & box(-45, 45, -24.5, 24.5, 0, 99)
    for (x, z) in ((-35.0, 12.0), (35.0, 12.0), (-35.0, 46.0), (35.0, 46.0)):          # 侧盖 4 x M2 热熔螺母凸台
        body += box(x - 3.5, x + 3.5, -24.5, -19.1, z - 3.5, z + 3.5)
        body -= cyl_y(x, -24.6, -24.5 + INS["M2"][1], z, INS["M2"][0] / 2)
    for (x, z) in ((-10.0, 26.0), (10.0, 26.0)):                                       # 夹爪板 2 x M2 热熔螺母：板贴侧盖内侧，改到壳体内肋
        pass
    g["gripper_body"] = body
    cov = g["gripper_cover"]
    cov += box(-8.0, 18.0, -24.5, -22.5, 24.0, 36.0)                                  # S6 压块：穿过夹爪板窗口，隔 0.5 mm 垫压住 S6 底面
    g["gripper_pcb"] = box(-26, 26, -24.0, -22.4, 14.5, 46.0) - box(-10.0, 20.0, -25, -22, 22.0, 38.0)   # 夹爪板改为带窗口（让压块穿过）、上移让开插头螺母凸台
    for (x, z) in ((-35.0, 12.0), (35.0, 12.0), (-35.0, 46.0), (35.0, 46.0)):
        cov -= cyl_y(x, -28, -24, z, CLR["M2"] / 2) + cyl_y(x, -28, -26.0, z, 2.1)
        reg("B61", "gripper_cover", (x, -26.0, z), (0, 1, 0), "shcs", "M2", 6, "夹爪侧盖 → 壳体")
    g["gripper_cover"] = cov
    for s, name in ((1, "a"), (-1, "b")):                                            # 手指 → 滑块 2 x M2（自上而下）
        car = g[f"carriage_{name}"]
        xc = s * (L.G["open_w"] / 2 + 6.0); zb = L.G["body_z1"]
        # 2 x M2，y ±4.5（M3 在 y ±9 会有一半在手指外；外侧 y ±14 是导杆孔，放不下）。
        # 先拧手指，再装称重传感器和指套；沉孔向上打通，扳手从顶上下去。
        seat = zb + 1.0
        for y in (-4.5, 4.5):
            car -= cyl(xc, y, zb - 2.6 - INS["M2"][1] - 0.4, zb - 2.5, INS["M2"][0] / 2)
            g[f"finger_{name}"] = g[f"finger_{name}"] - cyl(xc, y, zb - 3, seat + 0.1, CLR["M2"] / 2) - cyl(xc, y, seat, seat + 24.0, 2.1)   # 扳手孔深 24：短 L 形扳手够得着，手指 B 的指尖不打穿
            reg("B62", f"finger_{name}", (xc, y, seat), (0, 0, -1), "shcs", "M2", 8, "手指 → 滑块")
        g[f"carriage_{name}"] = car
    return g

# ============================== 擦拭模块（第二种腕部模块） ==============================
def wipe_parts():
    """局部坐标同夹爪（z_l 向下）。识别板 + 软垫，无舵机。"""
    out = {}
    body = cyl(0, 0, I["flange_t"], 30.0, 32.0) + rr(-34, 34, -24, 24, 30.0, 40.0, 2.0, 6)
    body -= cyl(0, 0, I["flange_t"] + 2.0, 28.0, 27.0) - cyl(0, 0, 0, 99, 0.01)
    body -= cyl(0, 0, -1, I["flange_t"] + 3, 18)
    for (x, y) in [(27.5 * math.cos(math.radians(a)), 27.5 * math.sin(math.radians(a))) for a in PSCR_ANG]:
        body += cyl(x, y, I["flange_t"] + 1.0, I["flange_t"] + 8.0, 4.0)
        body -= cyl(x, y, I["flange_t"] - 0.1, I["flange_t"] + INS["M3"][1] + 0.5, INS["M3"][0] / 2)
    out["wipe_body"] = body
    out["wipe_tpu"] = rr(-32, 32, -22, 22, 40.0, 46.0, 1.0, 5)                        # TPU 软层 6 mm（顺应桌面）
    out["wipe_pad"] = rr(-32, 32, -22, 22, 46.0, 52.0, 1.5, 5)                        # 擦拭垫（魔术贴粘）
    out["wipe_pcb"] = box(-12, 12, -8, 8, 20.0, 21.6)
    return out

# ============================== 台架 ==============================
BEAM = dict(A=((-100.0, 200.0), (-170.0, -130.0), (ZT, ZT + 20.0)),        # 2040 平放，沿 X，夹在桌后沿
            B=((46.0, 86.0), (-130.0, 130.0), (ZT, ZT + 20.0)),            # 2040 平放，沿 Y
            T=((46.0, 66.0), (-20.0, 20.0), (ZT + 20.0, ZS + 60.0)),       # 2040 立柱 475
            M=((-90.0, -70.0), (-160.0, -140.0), (ZT + 20.0, ZT + 670.0)), # 2020 摄像头立杆 650
            C=((-90.0, -70.0), (-140.0, 160.0), (ZT + 670.0, ZT + 690.0))) # 2020 横杆 300
def extrusion(key):
    (x0, x1), (y0, y1), (z0, z1) = BEAM[key]
    b = box(x0, x1, y0, y1, z0, z1)
    # 槽（示意）：长边各面中间 6 mm 槽
    ax = int(np.argmax([x1 - x0, y1 - y0, z1 - z0]))
    for k in range(3):
        if k == ax: continue
        lo, hi = [(x0, x1), (y0, y1), (z0, z1)][k]
        n = int(round((hi - lo) / 20))
        for i in range(n):
            c = lo + 10 + 20 * i
            for side in (0, 1):
                o = [k2 for k2 in range(3) if k2 not in (ax, k)][0]
                olo, ohi = [(x0, x1), (y0, y1), (z0, z1)][o]
                sl = [None, None, None]
                sl[ax] = [(x0, x1), (y0, y1), (z0, z1)][ax]
                sl[k] = (c - 3.1, c + 3.1)
                sl[o] = (olo - 0.1, olo + 1.8) if side == 0 else (ohi - 1.8, ohi + 0.1)
                b -= box(sl[0][0], sl[0][1], sl[1][0], sl[1][1], sl[2][0], sl[2][1])
    return b

BLK = dict(x0=66.0, x1=PX, y0=-56.0, y1=56.0, z0=ZS - 56.0, z1=ZS + 56.0)
BLK_SCR = [(-10.0, ZS - 48.0), (10.0, ZS + 48.0), (-10.0, ZS + 48.0), (10.0, ZS - 48.0)]
def bench_block():
    """肩口座：台架一侧的肩口插座安装座（核心一侧）。背面 4 x M5 + T 型螺母挂在立柱前槽；插座 4 x M3 从背面拧入插座热熔螺母。"""
    b = rr(BLK["x0"], BLK["x1"], BLK["y0"], BLK["y1"], BLK["z0"], BLK["z1"], 2.0, 8)
    b -= cyl_x(PX - I["sock_d"] - I["cap_t"] - 0.2, PX + 0.1, 0, ZS, 43.4)            # 插座腔
    b -= cyl_x(BLK["x0"] - 0.1, PX, 0, ZS, 8.0)                                       # 后出线孔 Φ16
    b -= box(PX - 12.5, PX + 0.1, 36.0, BLK["y1"] + 0.1, ZS - 9.0, ZS + 9.0)           # 释放钮窗口（钮帽缩进外表面 5 mm）
    for ang in (60, 120, 240, 300):                                                   # 插座 4 x M3（插座侧为热熔螺母）
        t = math.radians(ang); y, z = 39.3 * math.cos(t), ZS + 39.3 * math.sin(t)
        b -= cyl_x(BLK["x0"] - 0.1, PX, y, z, CLR["M3"] / 2) + cyl_x(BLK["x0"] - 0.1, BLK["x0"] + CB["M3"][1], y, z, CB["M3"][0] / 2)
        reg("B70", "bench_block", (BLK["x0"] + CB["M3"][1], y, z), (1, 0, 0), "shcs", "M3", 16, "肩口插座 → 肩口座（从背面）")
    # 背面挂在立柱上：立柱占 y −20..20，块背面贴立柱前面 x=66；M5 从块前面深沉孔拧入 T 型螺母
    for (y, z) in BLK_SCR:
        b -= cyl_x(BLK["x0"] - 0.1, PX + 0.1, y, z, CLR["M5"] / 2)
        b -= cyl_x(BLK["x0"] + 8.0, PX + 0.1, y, z, CB["M5"][0] / 2)
        reg("B71", "bench_block", (BLK["x0"] + 8.0, y, z), (-1, 0, 0), "shcs", "M5", 16, "肩口座 → 立柱 T 型螺母")
    b -= box(BLK["x0"] - 0.1, BLK["x0"] + 6.0, -21.0, 21.0, BLK["z0"] - 1, BLK["z0"] + 14)
    b -= _predet_clear(_H.PORT["shoulder_r"], open_to=(0, PX + 0.1))   # 立柱让位（立柱顶在块下段之上）
    return b

CAM_SC = np.array([-80.0, 190.0, ZT + 655.0])
CAM_SD = np.array([256.0, 40.0, ZW - (ZT + 655.0)]); CAM_SD = CAM_SD / np.linalg.norm(CAM_SD)
def scene_cam_housing():
    pl = Location(Plane(origin=tuple(CAM_SC), x_dir=(1, 0, 0), z_dir=tuple(-CAM_SD)))
    b = pl * (Pos(0, 0, 3.0) * Box(46, 46, 18))
    b -= pl * (Pos(0, 0, 5.0) * Box(38.6, 38.6, 16))
    b -= pl * (Pos(0, 0, -4) * Cylinder(8.0, 10))
    b += box(-93, -67, 140.0, 176.0, ZT + 667.0, ZT + 693.0) - box(-90.15, -69.85, 139, 160.15, ZT + 669.85, ZT + 690.15)   # 套在横杆端头，M5 顶丝
    b += box(-93, -67, 160.0, 176.0, ZT + 655.0, ZT + 667.0)
    b -= pl * (Pos(0, 0, 5.0) * Box(38.6, 38.6, 16))
    return b
def scene_camera():
    pl = Location(Plane(origin=tuple(CAM_SC), x_dir=(1, 0, 0), z_dir=tuple(-CAM_SD)))
    return pl * (Pos(0, 0, -2.0) * Box(38, 38, 2) + Pos(0, 0, -6) * Cylinder(7.0, 6))

EBOX = dict(x0=90.0, x1=230.0, y0=-170.0, y1=-80.0, z0=ZT + 20.0, z1=ZT + 70.0)
def ctrl_box():
    """电控盒（底 + 盖分开打印）：树莓派 5、舵机转接板、INA226、继电器、保险座。挂在 A 梁上。"""
    e = EBOX
    b = rr(e["x0"], e["x1"], e["y0"], e["y1"], e["z0"], e["z1"] - 2.0, 1.0, 6)
    b -= rr(e["x0"] + 2.5, e["x1"] - 2.5, e["y0"] + 2.5, e["y1"] - 2.5, e["z0"] + 2.5, e["z1"] + 5, 0, 3.5)
    b -= box(e["x0"] + 20, e["x0"] + 60, e["y1"] - 3, e["y1"] + 1, e["z0"] + 10, e["z0"] + 30)   # 前面线口
    for i in range(6): b -= box(e["x1"] - 3, e["x1"] + 1, e["y0"] + 12 + 11 * i, e["y0"] + 18 + 11 * i, e["z0"] + 12, e["z1"] - 10)  # 散热槽
    return b
def ctrl_lid():
    e = EBOX
    return rr(e["x0"], e["x1"], e["y0"], e["y1"], e["z1"] - 2.0, e["z1"], 0.6, 6)
def pi5_dummy():
    e = EBOX
    return box(e["x0"] + 8, e["x0"] + 93, e["y0"] + 10, e["y0"] + 66, e["z0"] + 8, e["z0"] + 10) + box(e["x0"] + 30, e["x0"] + 70, e["y0"] + 20, e["y0"] + 56, e["z0"] + 10, e["z0"] + 22)
PSU = dict(x0=-200.0, x1=15.0, y0=-125.0, y1=-10.0, z0=ZT, z1=ZT + 30.0)
def psu_dummy():
    p = PSU
    return box(p["x0"], p["x1"], p["y0"], p["y1"], p["z0"], p["z1"])
def psu_bracket(x):
    """开关电源压板 x2：L 形，M5 + T 型螺母挂在 A 梁前槽上，压住电源边沿。"""
    b = box(x - 10, x + 10, -130.0, -105.0, ZT + 30.0, ZT + 34.0) + box(x - 10, x + 10, -130.0, -126.0, ZT + 20.0, ZT + 34.0)
    b += box(x - 10, x + 10, -150.0, -126.0, ZT + 20.0, ZT + 25.0)                     # 搭在 A 梁顶面的耳片，M5 竖直拧进顶面槽（水平螺钉会被电源挡住）
    b -= cyl(x, -140.0, ZT + 19.9, ZT + 25.1, CLR["M5"] / 2)
    reg("B72", f"psu_bracket", (x, -140.0, ZT + 25.0), (0, 0, -1), "shcs", "M5", 10, "电源压板 → A 梁顶面 T 型螺母")
    return b
ESTOP = dict(x=-150.0, y=110.0)
def estop_box():
    x, y = ESTOP["x"], ESTOP["y"]
    b = rr(x - 40, x + 40, y - 35, y + 35, ZT, ZT + 55.0, 1.0, 8)
    b -= rr(x - 37.5, x + 37.5, y - 32.5, y + 32.5, ZT - 5, ZT + 52.5, 0, 5.5)
    b -= cyl(x - 12, y, ZT + 52, ZT + 56, 11.2) + cyl_y(x + 20, y + 34, y + 36, ZT + 28, 11.2)
    return b
def estop_button():
    x, y = ESTOP["x"] - 12, ESTOP["y"]
    return cyl(x, y, ZT + 55, ZT + 62, 13.0) + cyl(x, y, ZT + 62, ZT + 74, 20.0)
def reset_button():
    x, y = ESTOP["x"] + 20, ESTOP["y"] + 35
    return cyl_y(x, y, y + 8, ZT + 28, 11.0)
def table_slab():
    return box(-400, 520, -170, 480, ZT - 25, ZT)
WORK = dict(x0=40.0, x1=340.0, y0=135.0, y1=435.0)
def work_platform():
    """工作台面（自备：面 300 x 300、高 155 的硬质箱或木台），模型只示意。"""
    w = WORK
    return box(w["x0"], w["x1"], w["y0"], w["y1"], ZW - 12, ZW) + box(w["x0"] + 10, w["x0"] + 30, w["y0"] + 10, w["y1"] - 10, ZT, ZW - 12) + box(w["x1"] - 30, w["x1"] - 10, w["y0"] + 10, w["y1"] - 10, ZT, ZW - 12)
def g_clamp(x):
    return box(x - 8, x + 8, -195, -125, ZT + 20, ZT + 28) + box(x - 8, x + 8, -195, -185, ZT - 60, ZT + 28) + box(x - 8, x + 8, -195, -150, ZT - 60, ZT - 52) + cyl(x, -140, ZT - 52, ZT - 25, 4)

# ============================== LED 同步板（测相机真实延迟用，不装在台架上） ==============================
# 格子排布与录制软件的屏幕靶标一致：一格宽的黑框 + 2 格高的编码带，44 格（4 参考 + 32 数据 + 8 校验）；
# 白边（2 格）用白卡纸贴在盒子正面。格距 5.08 = 洞洞板 2 个孔距，LED 直接按洞洞板孔位排。
LED_P, LED_N = 5.08, 44
LED_W = (LED_N + 2) * LED_P                 # 233.68 黑框外宽
LED_H = 4 * LED_P                           # 20.32 黑框外高
LED_BOX = dict(x0=-6.0, x1=LED_W + 6.0, y0=-24.0, y1=LED_H + 24.0, z0=0.0, z1=26.0)
LED_PCB = dict(x0=0.92, x1=232.76, y0=-17.0, y1=39.0, z=12.0)   # 洞洞板 232 × 56（20 × 30 cm 板裁）
LED_BOSS = [(3.5, -14.5), (230.2, -14.5), (3.5, 36.5), (230.2, 36.5)]
LED_LID_SCR = [(-2.5, -20.5), (LED_W + 2.5, -20.5), (-2.5, LED_H + 20.5), (LED_W + 2.5, LED_H + 20.5)]
def led_box():
    """正面朝下打印（z=0 为正面）。正面 3.8 mm 厚：44 个格窗（格间黑墙 0.8），窗后是放茶色亚克力 + 硫酸纸的凹槽。"""
    b = LED_BOX
    s = rr(b["x0"], b["x1"], b["y0"], b["y1"], b["z0"], b["z1"], 1.0, 4)
    s -= rr(b["x0"] + 2.5, b["x1"] - 2.5, b["y0"] + 2.5, b["y1"] - 2.5, 3.8, b["z1"] + 1, 0, 2.5)
    for i in range(LED_N):                                                         # 格窗
        x0 = LED_P * (1 + i) + 0.4
        s -= box(x0, x0 + LED_P - 0.8, LED_P, 3 * LED_P, -0.1, 3.9)
    s += box(LED_P - 2.0, LED_W - LED_P + 2.0, LED_P - 2.0, 3 * LED_P + 2.0, 3.7, 6.5) - box(LED_P - 0.1, LED_W - LED_P + 0.1, LED_P - 0.1, 3 * LED_P + 0.1, 3.7, 6.6)   # 散光片挡圈（2.5 深）
    for (x, y) in LED_BOSS:                                                        # 洞洞板 4 x M2：凸台到板面
        s += cyl(x, y, 3.7, LED_PCB["z"], INS["M2"][2] / 2)
        s -= cyl(x, y, LED_PCB["z"] - INS["M2"][1], LED_PCB["z"] + 0.1, INS["M2"][0] / 2)
        reg("B80", "led_box", (x, y, LED_PCB["z"] + 1.6), (0, 0, -1), "pan", "M2", 6, "洞洞板 → LED 盒")
    for (x, y) in LED_LID_SCR:                                                     # 盒盖 4 x M2：角柱
        s += cyl(x, y, 3.7, b["z1"], 3.6) & box(b["x0"], b["x1"], b["y0"], b["y1"], 0, b["z1"])
        s -= cyl(x, y, b["z1"] - INS["M2"][1], b["z1"] + 0.1, INS["M2"][0] / 2)
    s -= cyl_y(LED_W / 2, b["y0"] - 0.1, b["y0"] + 2.6, 16.0, 4.0)               # 杜邦线出口 Φ8（下侧）
    return s
def led_lid():
    b = LED_BOX
    s = rr(b["x0"], b["x1"], b["y0"], b["y1"], b["z1"], b["z1"] + 2.0, 0.6, 4)
    for (x, y) in LED_LID_SCR:
        s -= cyl(x, y, b["z1"] - 0.1, b["z1"] + 2.1, CLR["M2"] / 2)
        reg("B81", "led_lid", (x, y, b["z1"] + 2.0), (0, 0, -1), "pan", "M2", 6, "盒盖 → LED 盒")
    return s
def led_pcb_dummy():
    p = LED_PCB
    s = box(p["x0"], p["x1"], p["y0"], p["y1"], p["z"], p["z"] + 1.6)
    for i in range(LED_N):
        s += cyl(LED_P * (1.5 + i), 2 * LED_P, 7.0, p["z"], 1.5)
    for k in range(6):
        s += box(12 + 38 * k, 12 + 38 * k + 20, -12.0, -5.0, p["z"] + 1.6, p["z"] + 5.0)
    return s

# ============================== SO-101 转接件 ==============================
# SO-101 夹爪的外形没公布，转接件先按舵机外壳 STS3215 45.22 × 24.72 × 35 画，夹箍套在舵机中段。到货按实物改。
# 局部坐标：舵机外壳中心为原点，X 沿 45.22 长边，Y 沿 24.72，Z 沿 35；夹箍开口朝 −Z，由压条 + 2 × M3 收紧。
SOB = dict(w=12.0, t=3.0, cy=SV["W"] / 2 + 0.2, cz=SV["H"] / 2 + 0.2)     # 夹箍宽、壁厚，内腔半宽（含 0.2 间隙）
SO_LEG_Y = SOB["cy"] + SOB["t"] + 4.0                                      # 压条螺钉中心 y = ±19.56
def _so_band():
    w, t, cy, cz = SOB["w"] / 2, SOB["t"], SOB["cy"], SOB["cz"]
    s = box(-w, w, -cy - t, cy + t, -cz, cz + t) - box(-w - 1, w + 1, -cy, cy, -cz - 1, cz)     # U 形：顶 + 两侧
    for sg in (1, -1):                                                                         # 两只脚：M3 热熔螺母凸台（从下拧）
        y0, y1 = sorted((sg * (cy + t - 0.01), sg * (SO_LEG_Y + 4.0)))
        s += box(-w, w, y0, y1, -cz, -cz + 9.0)
        s -= cyl(0, sg * SO_LEG_Y, -cz - 0.1, -cz + INS["M3"][1], INS["M3"][0] / 2)
    s -= box(-w - 1, w + 1, -cy + 1.0, cy - 1.0, cz - 0.6, cz + 0.01)                          # 顶内侧 0.6 凹槽：贴 0.5 硅胶垫
    return s
SO_CAM = dict(tilt=30.0, x=36.0, z=SOB["cz"] + SOB["t"] + 6.0, hole=28.0, plate=36.0)          # 32×32 相机板：孔距 28（待核实）
def so_cam_clamp():
    """腕部相机座：夹箍 + 前伸臂 + 斜 30° 的 32×32 相机板座。"""
    s = _so_band()
    zt = SOB["cz"] + SOB["t"]
    s += box(-SOB["w"] / 2, SO_CAM["x"] - 6, -8, 8, zt - 0.01, zt + 4.0)                            # 前伸臂
    p = SO_CAM["plate"] / 2
    pl = box(-p, p, -p, p, 0, 3.0) - cyl(0, 0, -1, 4, 8.0)                                            # 板座：镜头孔 Φ16
    for i in (1, -1):
        for j in (1, -1):
            pl += cyl(i * SO_CAM["hole"] / 2, j * SO_CAM["hole"] / 2, 3.0, 6.0, 2.6)                   # M2 凸台高 3（板背面元件让位）
            pl -= cyl(i * SO_CAM["hole"] / 2, j * SO_CAM["hole"] / 2, 6.0 - INS["M2"][1], 6.1, INS["M2"][0] / 2)
            pl -= cyl(i * SO_CAM["hole"] / 2, j * SO_CAM["hole"] / 2, -0.1, 6.0 - INS["M2"][1] + 0.01, 1.2)
    pl = Pos(SO_CAM["x"], 0, zt + 4.0 + p * math.sin(math.radians(90 - SO_CAM["tilt"])) - 3.0) * Rot(0, -(90 - SO_CAM["tilt"]), 0) * pl   # 镜头轴：+X 向下斜 30°
    s += pl
    s += box(SO_CAM["x"] - 8, SO_CAM["x"] + 2, -8, 8, zt - 0.01, zt + 4.0 + 6.0)                     # 板座根部筋
    return s
def so_clamp_strap():
    w, t, cz = SOB["w"] / 2, SOB["t"], SOB["cz"]
    s = box(-w, w, -SO_LEG_Y - 4.0, SO_LEG_Y + 4.0, -cz - t, -cz)
    for sg in (1, -1):
        s -= cyl(0, sg * SO_LEG_Y, -cz - t - 0.1, -cz + 0.1, CLR["M3"] / 2)
    return s
SO_LC = dict(L=47.0, W=12.0, T=6.0, x0=-4.0, pitch=10.0)                   # 1 kg 称重梁（47×12×6，孔距待核实）
def so_force_clamp():
    """力觉指座：夹箍顶上一块座，称重梁固定端 2 × M3 压在座上，自由端向 +X 伸出，外端装指垫。"""
    s = _so_band()
    zt = SOB["cz"] + SOB["t"]
    s += box(-SOB["w"] / 2, SOB["w"] / 2, -8, 8, zt - 0.01, zt + 7.0)
    for dx in (-SO_LC["pitch"] / 2, SO_LC["pitch"] / 2):
        s -= cyl(dx, 0, zt + 7.0 - INS["M3"][1], zt + 7.1, INS["M3"][0] / 2)
    return s
def so_force_pad():
    """指垫（TPU 95A）：套在称重梁自由端，2 × M3 固定；接触面 20 × 14，带 1 mm 横纹。"""
    s = box(0, 20, -7, 7, 0, 4.0)
    for k in range(5):
        s -= box(2 + 4 * k, 3 + 4 * k, -7.1, 7.1, 3.0, 4.1)
    for dx in (5.0, 15.0):
        s -= cyl(dx, 0, -0.1, 4.1, CLR["M3"] / 2)
    return s
# 场景相机壳（OV2735 25×25 板，视场 96°）+ 45° 座：套在 2020 横杆端头，M3 顶丝锁紧。坐标：横杆沿 X，端头在 x=0，相机向 +X 斜下 45°。
SO_SC = dict(C=np.array([30.0, 0.0, -10.0]), D=np.array([math.sqrt(0.5), 0.0, -math.sqrt(0.5)]))
def so_scene_cam():
    s = box(-24.0, 0.0, -13.0, 13.0, -13.0, 13.0) - box(-25.0, -2.0, -10.2, 10.2, -10.2, 10.2)      # 套筒：内 20.4 方，端壁 2
    s += cyl(-12.0, 0, 13.0 - 0.01, 15.0, 4.0)
    s -= cyl(-12.0, 0, 13.0 - 6.0, 15.1, INS["M3"][0] / 2)                                          # M3 热熔螺母 + 顶丝
    s += box(-0.01, 20.0, -13.0, 13.0, -13.0, 4.0)                                                    # 过渡块
    pl = Location(Plane(origin=tuple(SO_SC["C"]), x_dir=(0, 1, 0), z_dir=tuple(SO_SC["D"])))
    h = pl * (Pos(0, 0, -4.0) * Box(31.0, 31.0, 11.0))
    s += h
    s -= pl * (Pos(0, 0, -6.4) * Box(25.6, 25.6, 6.2))                                                # 板腔（背面开口方向 −D）
    s -= pl * (Pos(0, 0, -15.0) * Box(25.6, 25.6, 18.0))
    s -= pl * Cylinder(5.0, 20.0)                                                                     # 镜头孔 Φ10
    for sx in (-10.5, 10.5):
        s -= pl * (Pos(sx, 0, 0) * Cylinder(CLR["M2"] / 2, 12.0))
    return s
