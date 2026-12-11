"""RWC-H1 躯干：骨架（肩架、腰座、两根 2020 铝型材）、四块外壳、背部件、内部电子件示意体。世界坐标。设计稿，未实测。"""
from h1_base import *

T_SEC = [(140, 168, 112, 26), (175, 176, 116, 27), (250, 192, 122, 28), (320, 200, 124, 28), (440, 200, 124, 28)]   # (z, 宽, 深, 圆角)
WALL = 2.6
Z_SPLIT = 290.0
RAIL_X, RAIL_Y = 55.0, 18.0
Z_BASE_TOP = 172.0          # 腰座顶面
Z_BRIDGE_BOT = 339.0        # 肩架底面

def _loft(inset=0.0, z0=None, z1=None):
    secs = []
    for z, w, d, r in T_SEC:
        zz = z
        if z0 is not None and z == T_SEC[0][0]: zz = z0
        if z1 is not None and z == T_SEC[-1][0]: zz = z1
        secs.append(Pos(0, 0, zz) * RectangleRounded(w - 2 * inset, d - 2 * inset, r - inset))
    return loft(secs)

def port_loc(name):
    return {
        "neck": loc((0, 0, ZN), (0, 1, 0), (0, 0, 1)),
        "waist": loc((0, 0, ZW), (0, 1, 0), (0, 0, -1)),
        "shoulder_r": loc((PX, 0, ZS), (0, 1, 0), (1, 0, 0)),
        "shoulder_l": loc((-PX, 0, ZS), (0, 1, 0), (-1, 0, 0)),
    }[name]

def torso_solid():
    o = _loft()
    o = try_fillet(o, o.edges().group_by(Axis.Z)[-1], 5.0)
    o = try_fillet(o, o.edges().group_by(Axis.Z)[0], 3.0)
    o += cyl_x(92, PX, 0, ZS, 48) + cyl_x(-PX, -92, 0, ZS, 48)          # 肩部凸台
    return o

def torso_shell_full():
    o = torso_solid()
    inner = _loft(WALL, T_SEC[0][0] + WALL, T_SEC[-1][0] - WALL)
    b = o - inner
    for sx in (1, -1):
        b -= cyl_x(*sorted((sx * 60, sx * 110)), 0, ZS, 44.0)
        b -= box(*sorted((sx * 92.7, sx * 102.1)), 38, 62, ZS - 8.0, ZS + 8.0)        # 肩口释放钮
    b -= cyl(0, 0, ZN - 10, ZN + 1, 44.0)                                   # 颈口
    b -= cyl(0, 0, ZW - 1, ZW + 10, 44.0)                                   # 腰口
    b -= box(-8.0, 8.0, 38, 70, 428.7, 438.1)                               # 颈口释放钮
    b -= box(-8.0, 8.0, 38, 70, 141.9, 151.3)                               # 腰口释放钮
    # 腰线凹槽（上下壳分型处）
    b -= (_loft(-0.1) & box(-200, 200, -200, 200, Z_SPLIT - 0.8, Z_SPLIT + 0.8)) - _loft(1.2)
    # 前胸散热格栅（树莓派风扇）: 腹部前壳
    for k in range(7):
        z = 232 + k * 6.5
        b -= rr(-34, 34, 50, 70, z, z + 3.0, 1.4, None)
    # 胸前状态灯带
    b -= rr(-16, 16, 55, 70, 420.5, 423.5, 1.4, None)
    # 背部：急停、电源键、提手凹槽、出风格栅、电池门、充电口
    b -= cyl_y(56, -70, -50, 398, 11.3)
    b -= cyl_y(-56, -70, -50, 398, 8.1)
    b -= rr(-46, 46, -72, -48, 412, 432, 4, None)
    for k in range(5):
        z = 300 + k * 6.5
        b -= rr(-40, 40, -72, -50, z, z + 3.0, 1.4, None)
    b -= rr(-46, 46, -72, -48, 160, 224, 6, None)
    b -= cyl_y(-66, -70, -48, 192, 4.1)
    # 肩口、颈口端口指示灯导光孔
    for sx in (1, -1):
        b -= cyl_x(*sorted((sx * 95, sx * 106)), 29.6, ZS + 35.3, 1.3)
    b -= cyl(34, 38, ZN - 6, ZN + 1, 1.3)
    return b

SHELL_PTS = {"chest": [(-70, 308.0), (70, 308.0), (-60, 432.0), (60, 432.0)], "belly": [(-70, 160.0), (70, 160.0), (-80, 268.0), (80, 268.0)]}
BELLY_FIX = [(-60, 38), (60, 38), (-60, -44), (60, -44)]
HANDLE_FIX = [(-38, -42.5), (38, -42.5)]
SHELLS = {"chest_front": (0, 1, Z_SPLIT, 999), "chest_back": (-1, 0, Z_SPLIT, 999), "belly_front": (0, 1, 0, Z_SPLIT), "belly_back": (-1, 0, 0, Z_SPLIT)}
_full = None
def torso_shell(name):
    global _full
    if _full is None: _full = torso_shell_full()
    sy0, sy1, z0, z1 = SHELLS[name]
    cut = box(-300, 300, -300 if sy0 < 0 else 0, 300 if sy1 > 0 else 0, z0, z1)
    s = _full & cut
    # 前后壳连接：每对 4 颗 M3x12，从后壳外侧沉孔拧入，穿过后壳深柱，进前壳柱内热熔螺母
    for (x, z) in SHELL_PTS[name.split("_")[0]]:
        if sy1 > 0:
            s += (cyl_y(x, 0, 10, z, 3.6) - cyl_y(x, -1, 9, z, 2.0)) & _loft(0.0)
        else:
            s += cyl_y(x, -90, 0, z, 3.6) & _loft(0.0)
            s -= cyl_y(x, -90, -4, z, 3.0) + cyl_y(x, -5, 1, z, 1.7)
    if z1 < 900:          # 腹部壳底：4 颗 M3x10 从底面沉孔向上拧入腰座热熔螺母
        for (x, y) in BELLY_FIX:
            if (y > 0) == (sy1 > 0):
                s += cyl(x, y, 141.0, 166.0, 3.6) & _loft(0.0)
                s -= cyl(x, y, 130, 162.0, 3.0) + cyl(x, y, 161, 167, 1.7)
    return s

def bridge():
    """肩架：两侧插座座板 + 顶板（颈口座）+ 底横梁，连接两根 2020 型材。PETG，100% 受力路径。"""
    XP = PX - I["sock_d"] - I["cap_t"]                                               # 78：插座后盖贴在座板外侧
    b = box(XP - 4, XP, -46, 46, ZS - 46, ZS + 46) + box(-XP, -XP + 4, -46, 46, ZS - 46, ZS + 46)
    b += box(-XP, XP, -46, 46, 410, ZN - I["sock_d"] - I["cap_t"])                  # 顶板（颈口插座背面）
    b += box(-XP, XP, -12, 30, Z_BRIDGE_BOT, Z_BRIDGE_BOT + 10)                      # 底横梁
    b += box(-XP, -70, -12, 30, Z_BRIDGE_BOT, 410) + box(70, XP, -12, 30, Z_BRIDGE_BOT, 410)
    for sx in (1, -1):                                                                # 型材座
        b += box(sx * RAIL_X - 14, sx * RAIL_X + 14, RAIL_Y - 14, RAIL_Y + 14, Z_BRIDGE_BOT - 8, Z_BRIDGE_BOT + 10)
    b = try_fillet(b, b.edges().filter_by(Axis.Y), 1.5)
    for sx in (1, -1):
        b -= cyl_x(*sorted((sx * 70, sx * 90)), 0, ZS, 12)                            # 走线孔
        for ang in (60, 120, 240, 300):
            t = math.radians(ang); b -= cyl_x(*sorted((sx * 70, sx * 90)), 39.3 * math.cos(t), ZS + 39.3 * math.sin(t), 1.7)
        b -= box(sx * RAIL_X - 10.2, sx * RAIL_X + 10.2, RAIL_Y - 10.2, RAIL_Y + 10.2, Z_BRIDGE_BOT - 9, Z_BRIDGE_BOT + 2)
        b -= cyl(sx * RAIL_X, RAIL_Y, Z_BRIDGE_BOT - 10, Z_BRIDGE_BOT + 11, 2.7)
    b -= cyl(0, 0, 400, 420, 12)
    for (x, y) in HANDLE_FIX: b -= cyl(x, y, 400, 420, 1.7)                          # 提手螺钉
    for ang in (60, 120, 240, 300):
        t = math.radians(ang); b -= cyl(39.3 * math.cos(t), 39.3 * math.sin(t), 400, 420, 1.7)
    b -= rr(-50, 50, -40, 40, Z_BRIDGE_BOT - 1, Z_BRIDGE_BOT + 11, 0, 8) & box(-50, 50, -10, 28, 0, 999)   # 横梁减重
    return b

def waist_base():
    """腰座：腰口插座背板 + 电池托 + 电源板座 + 型材座。PETG。"""
    zt = ZW + I["sock_d"] + I["cap_t"]                     # 166
    b = rr(-78, 78, -52, 50, zt, zt + 6, 1.0, 14)
    for sx in (1, -1):
        b += box(sx * RAIL_X - 14, sx * RAIL_X + 14, RAIL_Y - 14, RAIL_Y + 14, zt, Z_BASE_TOP + 8)
        b -= box(sx * RAIL_X - 10.2, sx * RAIL_X + 10.2, RAIL_Y - 10.2, RAIL_Y + 10.2, Z_BASE_TOP - 2, Z_BASE_TOP + 9)
        b -= cyl(sx * RAIL_X, RAIL_Y, zt - 1, Z_BASE_TOP + 9, 2.7)
    b += box(-42.5, -38.5, -52, -4, zt + 6, zt + 12) + box(38.5, 42.5, -52, -4, zt + 6, zt + 12)   # 电池托边
    b -= cyl(0, 0, zt - 1, zt + 7, 12)
    for ang in (60, 120, 240, 300):
        t = math.radians(ang); b -= cyl(39.3 * math.cos(t), 39.3 * math.sin(t), zt - 1, zt + 7, 1.7)
    for (x, y) in BELLY_FIX: b -= cyl(x, y, zt - 1, zt + 7, 2.0)                                                 # 腹部壳 M3 热熔螺母
    for (x, y) in PWR_HOLES: b -= cyl(x, y, zt + 1.0, zt + 7, 2.0)                                                # 电源板铜柱 M3 热熔螺母（盲孔）
    for sx in (1, -1): b -= box(*sorted((sx * 43.5, sx * 46.5)), -40, -18, zt - 1, zt + 7)                         # 电池绑带槽 22 x 3
    return b

def rail(sx):
    return box(sx * RAIL_X - 10, sx * RAIL_X + 10, RAIL_Y - 10, RAIL_Y + 10, Z_BASE_TOP, Z_BRIDGE_BOT) - (
        box(sx * RAIL_X - 3.1, sx * RAIL_X + 3.1, RAIL_Y - 12, RAIL_Y + 12, Z_BASE_TOP - 1, Z_BRIDGE_BOT + 1) & box(sx * RAIL_X - 3.1, sx * RAIL_X + 3.1, RAIL_Y - 12, RAIL_Y - 7.6, 0, 999)) - (
        box(sx * RAIL_X - 3.1, sx * RAIL_X + 3.1, RAIL_Y + 7.6, RAIL_Y + 12, Z_BASE_TOP - 1, Z_BRIDGE_BOT + 1)) - (
        box(sx * RAIL_X - 12, sx * RAIL_X - 7.6, RAIL_Y - 3.1, RAIL_Y + 3.1, Z_BASE_TOP - 1, Z_BRIDGE_BOT + 1)) - (
        box(sx * RAIL_X + 7.6, sx * RAIL_X + 12, RAIL_Y - 3.1, RAIL_Y + 3.1, Z_BASE_TOP - 1, Z_BRIDGE_BOT + 1)) - cyl(sx * RAIL_X, RAIL_Y, Z_BASE_TOP - 1, Z_BRIDGE_BOT + 1, 2.1)

def battery_door():
    b = rr(-45.6, 45.6, -61.6 - 0.5, -59.0, 160.4, 223.6, 1.0, 5.6)
    b = b & _loft(0.0)
    b = (_loft(0.0) - _loft(WALL)) & rr_axis((-45.6, -80, 160.4), (45.6, -40, 223.6), 0, 5.6, "y")
    for sx in (1, -1): b += box(*sorted((sx * 45.4, sx * 47.0)), -61.0, -58.4, 200, 210)   # 两侧卡扣凸点（卡进壳体开口侧壁）
    b -= rr(-14, 14, -80, -58, 164, 170, 1.0, None)       # 指扣
    return b

def carry_handle():
    """提手：嵌在背部上方凹槽里，两端螺接到肩架顶板。"""
    b = rr(-42, 42, -58, -50, 415, 429, 2.5, 4)
    b += box(-42, -34, -50, -40, 415, 429) + box(34, 42, -50, -40, 415, 429)
    b -= rr(-34, 34, -55, -46, 418, 429.5, 0, 3)
    for (x, y) in HANDLE_FIX: b -= cyl(x, y, 414, 430, 1.7) + cyl(x, y, 426, 430, 3.0)
    return b

def estop():
    """22 mm 急停蘑菇头（外购）。"""
    head = cyl_y(56, -80, -72, 398, 15.0)
    head = try_fillet(head, head.edges(), 3.0)
    return head + cyl_y(56, -72.1, -62.1, 398, 11.2) + cyl_y(56, -62.2, -30, 398, 11.0)
def estop_ring():
    return cyl_y(56, -71.5, -62, 398, 13.5) - cyl_y(56, -80, -50, 398, 11.3)
def power_button():
    return cyl_y(-56, -66, -62.1, 398, 9.5) + cyl_y(-56, -62.2, -40, 398, 8.0)
def charge_port():
    return cyl_y(-66, -64.8, -60, 192, 5.5) - cyl_y(-66, -66, -55, 192, 3.2) + cyl_y(-66, -60, -44, 192, 4.0)
def light_strip():
    return rr(-15.6, 15.6, 54, 62.2, 420.9, 423.1, 0.6, None) & _loft(0.2)

# ---- 内部电子件（示意体） ----
def battery():      # 3S2P 18650，约 75 x 58 x 40（估）
    return rr(-37.5, 37.5, -53, 3, 178, 218, 3, None)
def power_board():  # 电源板：保险丝、急停 MOS、5 V 12 A 降压、电流采样（自制板 90 x 60）
    b = box(-45, 45, 6, 52, 180, 181.6)
    b += box(-30, 4, 12, 46, 181.6, 199) + box(14, 30, 10, 26, 181.6, 192) + box(-42, -32, 20, 40, 181.6, 192)
    return b
def core_board():   # 核心板 H 版 100 x 90（竖装，面朝后）
    b = box(-50, 50, -24, -22.4, 228, 318)
    b += box(-30, 0, -32, -24, 290, 308) + box(10, 30, -28, -24, 250, 268) + box(-44, -36, -28, -24, 240, 300) + box(36, 44, -28, -24, 240, 300)
    return b
def pi5():          # 树莓派 5（85 x 56，竖装，主动散热器朝前）
    b = box(-42.5, 42.5, 34, 35.6, 228, 284) + box(-30, 22, 35.6, 46, 236, 278) + box(-42.5, -24, 24, 34, 236, 276)
    return b
def usb_cables():
    return cyl_y(0, 0, 32, 260, 2.2)

# ---- 电子件安装：电子架挂在两根型材上，树莓派在前、核心板在后；电源板用铜柱立在腰座上 ----
PI_HOLES = [(x, z) for x in (-39.0, 19.0) for z in (231.5, 280.5)]          # 树莓派 5 安装孔 58 x 49
CORE_HOLES = [(x, z) for x in (-46.0, 46.0) for z in (232.0, 314.0)]        # 核心板 100 x 90，孔距 92 x 82
PWR_HOLES = [(x, y) for x in (-41.0, 41.0) for y in (10.0, 48.0)]           # 电源板 90 x 46，孔距 82 x 38
FRAME_Y = (5.0, 8.0)                                                          # 电子架板厚 3，贴型材前槽面 y=8
RAIL_NUT_Z = (245.0, 305.0)

def board_frame():
    """电子架：PETG 3 mm 板，左右各 2 个 M5 孔经 T 型螺母挂在型材槽上；前面 4 个凸台装树莓派铜柱，背面 4 个凸台装核心板铜柱。"""
    y0, y1 = FRAME_Y
    b = rr_axis((-66, y0, 226), (66, y1, 322), 0, 6, "y")
    for (x, z) in PI_HOLES: b += cyl_y(x, y1 - 0.01, y1 + 1.0, z, 3.0)
    for (x, z) in CORE_HOLES: b += cyl_y(x, y0 - 2.4, y0 + 0.01, z, 3.2)
    b -= rr_axis((-30, y0 - 3, 288), (10, y1 + 2, 312), 0, 4, "y")              # 线束过孔（排线、USB）
    b -= rr_axis((-20, y0 - 3, 236), (8, y1 + 2, 262), 0, 4, "y")
    for sx in (1, -1):
        for z in RAIL_NUT_Z: b -= cyl_y(sx * RAIL_X, y0 - 3, y1 + 2, z, 2.75)
    for (x, z) in PI_HOLES: b -= cyl_y(x, y0 - 1, y1 + 2, z, 1.35)
    for (x, z) in CORE_HOLES: b -= cyl_y(x, y0 - 3, y1 + 1, z, 1.6)
    return b

def torso_hw():
    """躯干内固定件示意体：树莓派铜柱 M2.5x25 x4、核心板铜柱 M3x25 x4、电源板铜柱 M3x8 x4、型材 T 型螺母 + M5x10 x4。"""
    y0, y1 = FRAME_Y; out = []
    for (x, z) in PI_HOLES: out.append(cyl_y(x, y1 + 1.0, 34.0, z, 2.5))         # 六角铜柱以圆柱示意
    for (x, z) in CORE_HOLES: out.append(cyl_y(x, -22.4, y0 - 2.4, z, 2.75))
    zt = ZW + I["sock_d"] + I["cap_t"] + 6.0                                           # 腰座板顶面 172
    for (x, y) in PWR_HOLES: out.append(cyl(x, y, zt, 180.0, 2.75))
    for sx in (1, -1):
        for z in RAIL_NUT_Z: out.append(cyl_y(sx * RAIL_X, y0 - 3.0, y0, z, 4.25) + cyl_y(sx * RAIL_X, y0, 10.0, z, 2.5))   # M5 螺钉头 + 杆（T 螺母在槽内）
    b = out[0]
    for s in out[1:]: b += s
    return b
