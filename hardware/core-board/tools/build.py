"""Generate the RealWorldClaw core board schematic (KiCad 10).

Run:  python3 tools/build.py        (writes the .kicad_sch/.kicad_pro files one level up)

Sheets
  core-board.kicad_sch    page 1  USB-C input, protection, 3.3 V buck, ESP32-S3, keys, LEDs
  latch_reset.kicad_sch   page 2  reset gate, port expander, I2C mux, three port instances
  port_channel.kicad_sch  page 3-5 one port: power switch, latch, DET, I2C/AUX/ID, connector
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import customlib  # noqa: E402
import parts as P  # noqa: E402
from schgen import Project, Sheet, SheetSymbol, lint  # noqa: E402

OUT = os.path.normpath(os.path.join(HERE, ".."))
PROJECT = "core-board"
DATE = "2026-12-09"
REV = "A-draft"
COMPANY = "RealWorldClaw"
TITLE = "RealWorldClaw Core Board"
DRAFT = "草案，未打样、未实测 / Draft, not fabricated or tested"

GND = P.power("GND")
V33 = P.power("+3V3")
V5 = P.power("+5V")
FLAG = P.power("PWR_FLAG")

HEAD = 1.8   # block heading text size
NOTE = 1.27  # note text size


class SB:
    """Thin layout helper around Sheet: parts are placed by pin position."""

    def __init__(self, sheet):
        self.s = sheet

    # ---- passives --------------------------------------------------------
    def _place(self, lib, ref, value, fp, props, x, y, rot, fields):
        p = self.s.add(lib, ref, value, x, y, rot, footprint=fp, props=props)
        self.fields(p, fields)
        return p

    def fields(self, p, f):
        if f is None:
            return
        kind = f[0] if isinstance(f, tuple) else f
        arg = f[1] if isinstance(f, tuple) else 0.0
        if kind == "r":
            p.fields_right(dy=arg)
        elif kind == "l":
            p.fields_left(dy=arg)
        elif kind == "a":
            p.fields_above(dx=arg)
        elif kind == "b":
            p.fields_below(dx=arg)
        elif kind in ("top", "bottom", "topright", "bottomright", "split", "splitright"):
            p.fields_ic(kind, dx=arg)

    def Rv(self, ref, val, x, ytop, f="r"):
        """Vertical resistor, pin 1 at (x, ytop), pin 2 at (x, ytop + 7.62)."""
        lib, value, fp, props = P.res(val)
        return self._place(lib, ref, value, fp, props, x, ytop + 3.81, 0, f)

    def Rh(self, ref, val, xl, y, f="a"):
        """Horizontal resistor, pin 1 at (xl, y), pin 2 at (xl + 7.62, y)."""
        lib, value, fp, props = P.res(val)
        return self._place(lib, ref, value, fp, props, xl + 3.81, y, 90, f)

    def Cv(self, ref, val, x, ytop, f="r"):
        lib, value, fp, props = P.cap(val)
        return self._place(lib, ref, value, fp, props, x, ytop + 3.81, 0, f)

    def Dv(self, key, ref, x, ytop, f="r"):
        """Unidirectional TVS/ESD diode, cathode (pin 1) at the top."""
        lib, value, fp, props = P.ic(key)
        return self._place(lib, ref, value, fp, props, x, ytop + 3.81, 270, f)

    def U(self, key, ref, x, y, rot=0, mirror=None, f="top", value=None):
        lib, val, fp, props = P.ic(key)
        ds = lib.props.get("Datasheet", ("",))[0]
        p = self.s.add(lib, ref, value or val, x, y, rot, mirror, footprint=fp, props=props, datasheet=ds)
        self.fields(p, f)
        return p

    # ---- power, wires, labels -------------------------------------------
    def gnd(self, x, y, rot=0, show=True):
        return self.s.power(GND, x, y, rot, show)

    def v33(self, x, y, rot=0, show=True):
        return self.s.power(V33, x, y, rot, show)

    def v5(self, x, y, rot=0, show=True):
        return self.s.power(V5, x, y, rot, show)

    def flag(self, x, y):
        return self.s.power(FLAG, x, y, 0, True)

    def w(self, *pts):
        self.s.wire(*pts)

    def lab(self, name, x, y, d="R"):
        self.s.label(name, x, y, {"R": 0, "L": 180, "U": 90, "D": 270}[d])

    def hl(self, name, shape, x, y, d="L"):
        self.s.hlabel(name, shape, x, y, {"R": 0, "L": 180}[d])

    def nc(self, sym, pin):
        self.s.nc_pin(sym, pin)

    def text(self, s, x, y, size=NOTE, just="left top", bold=False):
        # one text item per line at a 2 x size pitch: KiCad's own line pitch puts the
        # overline of ~{...} on the next line right under the line above
        for i, line in enumerate(s.split("\n")):
            self.s.text(line, x, y + i * 2.0 * size, size, just, bold)

    def block(self, x0, y0, x1, y1, title):
        self.s.rect(x0, y0, x1, y1, True)
        self.s.text(title, x0 + 1.27, y0 + 1.27, HEAD, "left top", True)

    def decouple(self, x0, ytop, caps, rail="3V3", gnd_at=None, spacing=10.16):
        """Row of decoupling caps between a supply rail and a ground rail."""
        xs = [x0 + 7.62 + i * spacing for i in range(len(caps))]
        if rail == "3V3":
            self.v33(x0, ytop)
        else:
            self.v5(x0, ytop)
        self.w((x0, ytop), (xs[-1], ytop))
        out = []
        for x, (ref, val) in zip(xs, caps):
            out.append(self.Cv(ref, val, x, ytop))
        yb = ytop + 7.62
        if len(xs) > 1:
            self.w((xs[0], yb), (xs[-1], yb))
        gx = xs[gnd_at if gnd_at is not None else len(xs) // 2]
        self.gnd(gx, yb)
        return out


# ============================================================================
# Port channel sheet (one module port; instantiated three times)
# ============================================================================

def build_port(sh):
    b = SB(sh)

    # ---------------- A: power switch, current limit, current monitor ------
    b.block(20.32, 17.78, 172.72, 92.71, "A  口电源开关、硬件限流与电流监测 (R-C2, R-C10, R-C11)")
    yP = 60.96
    b.v5(35.56, yP)
    u1 = b.U("TPS2553", "U01", 81.28, 63.5, f="top")
    b.w((35.56, yP), u1.P(1))
    b.Cv("C01", "1u", 45.72, yP, f="l")
    b.gnd(45.72, yP + 7.62)
    b.gnd(*u1.P(2))
    xi, yi = u1.P(5)
    b.Rv("R01", "30.1k", xi, yi)
    b.gnd(xi, yi + 7.62)
    # EN <- latch Q (PWR_ON), 100k pull-down
    xe, ye = u1.P(3)
    b.w((xe, ye), (58.42, ye))
    b.lab("PWR_ON", 58.42, ye, "L")
    b.Rv("R02", "100k", 63.5, ye)
    b.gnd(63.5, ye + 7.62)
    # ~FAULT -> 10k pull-up -> ~FLT (to expander)
    xf, yf = u1.P(4)
    b.w((xf, yf), (96.52, yf), (96.52, 81.28), (124.46, 81.28))
    b.Rv("R03", "10k", 111.76, 73.66)
    b.v33(111.76, 73.66)
    b.hl("~{FLT}", "output", 124.46, 81.28, "R")
    # OUT -> 470n -> shunt -> VBUS_P
    b.w(u1.P(6), (113.03, yP))
    b.w((120.65, yP), (162.56, yP))
    b.Cv("C02", "470n", 101.6, yP)
    b.gnd(101.6, yP + 7.62)
    sh_r = b.Rh("R04", "50m", 113.03, yP)
    # INA219 above the line, Kelvin taps either side of the shunt
    ina = b.U("INA219", "U02", 144.78, 40.64, f=("top", 8.89))
    b.w((109.22, yP), (109.22, 38.1), ina.P(1))
    b.w((124.46, yP), (124.46, 43.18), ina.P(2))
    b.v33(*ina.P(4))
    b.gnd(*ina.P(3))
    for pin, name in ((6, "I2C_SDA"), (5, "I2C_SCL"), (8, "INA_A1"), (7, "INA_A0")):
        x, y = ina.P(pin)
        b.w((x, y), (160.02, y))
        b.hl(name, "bidirectional" if name.startswith("I2C") else "input", 160.02, y, "R")
    b.Rv("R05", "2.2k", 137.16, yP)
    b.gnd(137.16, yP + 7.62)
    b.Dv("ESD5Z", "D01", 149.86, yP)
    b.gnd(149.86, yP + 7.62)
    b.lab("VBUS_P", 162.56, yP, "R")
    b.text("R_ILIM 30.1 kΩ 1%：限流 0.786 / 0.860 / 0.945 A（最小 / 典型 / 最大）\n"
           "开关之后、触点之前电容 470 nF ≤ 1 µF；断电后经 2.2 kΩ 放电\n"
           "INA219 地址由 INA_A0、INA_A1 决定（P1 0x40，P2 0x41，P3 0x44）",
           22.86, 25.4)
    _ = sh_r

    # ---------------- B: DET front end -------------------------------------
    b.block(182.88, 17.78, 274.32, 92.71, "B  DET 到位检测 (R-C3, R-C5)")
    b.Rv("R06", "1.0k", 198.12, 53.34)
    b.v33(198.12, 53.34)
    b.w((198.12, yP), (246.38, yP))
    b.Cv("C03", "10n", 213.36, yP)
    b.gnd(213.36, yP + 7.62)
    b.Dv("ESD5Z", "D02", 228.6, yP)
    b.gnd(228.6, yP + 7.62)
    b.lab("DET", 246.38, yP, "R")
    b.text("1.0 kΩ 上拉、10 nF 对地（τ = 10 µs）、单向 ESD\n"
           "到位：模块把 DET 直接接地，≤ 0.5 V\n"
           "VBUS 桥接 DET 时 ≥ 2.19 V，不会误判到位",
           185.42, 76.2)

    # ---------------- C: connector to the port board -----------------------
    b.block(330.2, 17.78, 406.4, 92.71, "C  至口板连接器")
    j = b.U("GH8", "J01", 391.16, 53.34, f="a")
    names = {1: "VBUS_P", 2: "DET", 6: "AUX1_C", 7: "AUX2_C", 8: "ID"}
    for pin in range(1, 9):
        x, y = j.P(pin)
        if pin in names:
            b.w((x, y), (375.92, y))
            b.lab(names[pin], 375.92, y, "L")
        elif pin in (3, 4):
            b.w((x, y), (375.92, y))
            b.hl("SDA" if pin == 3 else "SCL", "bidirectional", 375.92, y, "L")
        else:
            b.w((x, y), (381.0, y))
            b.gnd(381.0, y, rot=270, show=False)
    b.gnd(*j.P("MP"))
    b.text("1 VBUS_P  2 DET  3 SDA  4 SCL\n5 GND  6 AUX1  7 AUX2  8 ID\n"
           "1.25 mm 间距 8 芯线对板（JST GH 或同规格件），封装待核对",
           332.74, 76.2)

    # ---------------- D: latch --------------------------------------------
    b.block(20.32, 100.33, 172.72, 190.5, "D  识别后上电硬件锁存 (R-C3, R-C4)")
    yD = 127.0
    g97 = b.U("LVC1G97", "U04", 66.04, yD, f=("top", 8.89))
    b.gnd(*g97.P(3), rot=270)
    b.w((38.1, yD), g97.P(1))
    b.hl("~{RST}", "input", 38.1, yD, "L")
    x6, y6 = g97.P(6)
    b.w((45.72, y6), (x6, y6))
    b.lab("DET", 45.72, y6, "L")
    b.v33(*g97.P(5))
    b.gnd(*g97.P(2))
    ff = b.U("LVC1G74", "U05", 132.08, yD + 5.08, f=("top", 11.43))
    b.w(g97.P(4), ff.P(2))
    xp, yp = ff.P(7)
    xv, yv = ff.P(8)
    b.w((xp, yp), (xp, yp - 2.54), (xv, yp - 2.54))
    b.w((xv, yv), (xv, yv - 5.08))
    b.v33(xv, yv - 5.08)
    b.gnd(*ff.P(4))
    # SET -> CLK with 100k pull-down
    xc, yc = ff.P(1)
    b.hl("SET", "input", 96.52, yc, "L")
    b.w((96.52, yc), (xc, yc))
    b.Rv("R08", "100k", 104.14, yc)
    b.gnd(104.14, yc + 7.62)
    # KEEP gate: ~CLR = DET_OK AND KEEP
    g08 = b.U("LVC1G08", "U03", 111.76, 160.02, f=("bottom", 8.89))
    xa, ya = g08.P(1)
    b.w((86.36, yD), (86.36, ya), (xa, ya))
    b.w((86.36, 149.86), (76.2, 149.86))
    b.hl("DET_OK", "output", 76.2, 149.86, "L")
    xb, yb = g08.P(2)
    b.hl("KEEP", "input", 38.1, yb, "L")
    b.w((38.1, yb), (xb, yb))
    b.Rv("R07", "100k", 55.88, yb)
    b.gnd(55.88, yb + 7.62)
    b.v33(*g08.P(5))
    b.gnd(*g08.P(3))
    xy, yy = g08.P(4)
    xr, yr = ff.P(6)
    b.w((xy, yy), (xr, yy), (xr, yr))
    # outputs
    xq, yq = ff.P(5)
    b.w((xq, yq), (157.48, yq))
    b.hl("PWR_ON", "output", 157.48, yq, "R")
    xn, yn = ff.P(3)
    b.w((xn, yn), (154.94, yn))
    b.lab("~{AUX_OE}", 154.94, yn, "R")
    b.text("DET_OK = ~{RST} · ~{DET}（'1G97：IN0 接地，IN1 = ~{RST}，IN2 = DET）\n"
           "~{CLR} = DET_OK · KEEP（与门 '1G08，固件可单独清本口）\n"
           "D = DET_OK；CLK = SET 上升沿；~{PRE} 接 3.3 V\n"
           "Q → 电源开关 EN；~{Q} → AUX 隔离开关 ~{OE}\n"
           "DET 断开 → 锁存清零 → 开关关断 ≤ 3 ms，不经软件",
           22.86, 177.8)

    # ---------------- E: AUX isolation -------------------------------------
    b.block(182.88, 100.33, 300.99, 190.5, "E  AUX 隔离开关 (R-C7)")
    for ref, rref, net, y0, out in (("U06", "R09", "AUX1", 127.0, "AUX1_C"), ("U07", "R10", "AUX2", 165.1, "AUX2_C")):
        sw = b.U("CB3T", ref, 241.3, y0, f=("top", 8.89))
        ya = y0 - 5.08
        b.hl(net, "bidirectional", 200.66, ya, "L")
        b.w((200.66, ya), (210.82, ya))
        b.Rh(rref, "100", 210.82, ya)
        b.w((218.44, ya), sw.P(2))
        b.w(sw.P(1), (220.98, y0 + 5.08))
        b.lab("~{AUX_OE}", 220.98, y0 + 5.08, "L")
        b.w(sw.P(4), (264.16, ya))
        b.lab(out, 264.16, ya, "R")
        b.v33(*sw.P(5))
        b.gnd(*sw.P(3))
    b.text("锁存 ~{Q} 直接控制：未授权时断开，两侧耐 5.5 V\n"
           "串联 100 Ω：核心输出短路电流 ≤ 33 mA",
           185.42, 179.07)

    # ---------------- F: ID driver and read-back ----------------------------
    b.block(20.32, 198.12, 172.72, 254.0, "F  ID 单线驱动与读回 (R-C8)")
    yI, yG = 213.36, 228.6
    b.hl("ID_TX", "input", 38.1, yG, "L")
    b.w((38.1, yG), (45.72, yG))
    b.Rh("R11", "100", 45.72, yG)
    q = b.U("2N7002", "Q01", 73.66, yG, f="r")
    b.w((53.34, yG), q.P(1))
    b.Rv("R12", "100k", 63.5, yG)
    b.gnd(63.5, yG + 7.62)
    b.gnd(*q.P(2))
    xd, yd = q.P(3)
    b.w((xd, yd), (xd, yI), (160.02, yI))
    b.lab("ID", 160.02, yI, "R")
    b.Rv("R13", "2.2k", 88.9, yI - 7.62)
    b.v33(88.9, yI - 7.62)
    b.Dv("ESD5Z", "D03", 101.6, yI)
    b.gnd(101.6, yI + 7.62)
    buf = b.U("LVC1G17", "U08", 137.16, 231.14, f=("top", 3.81))
    xin, yin = buf.P(2)
    b.w((119.38, yI), (119.38, yin), (xin, yin))
    b.v33(*buf.P(5))
    b.gnd(*buf.P(3))
    xo, yo = buf.P(4)
    b.w((xo, yo), (160.02, yo))
    b.hl("ID_RX", "output", 160.02, yo, "R")
    b.text("ID_TX 为高时 2N7002 导通、ID 被拉低（固件发送须取反）\n"
           "2.2 kΩ 上拉到 3.3 V；读回经 74LVC1G17（输入耐 5.5 V）",
           22.86, 245.11)

    # ---------------- G: ESD on I2C and AUX --------------------------------
    b.block(182.88, 198.12, 297.18, 254.0, "G  I2C / AUX 静电保护 (R-C9)")
    tpd = b.U("TPD4E", "U09", 241.3, 223.52, f=None)
    tpd.fields_ic("top", gap=3.81)
    for pin, name, d in ((1, "SDA", "L"), (2, "SCL", "L"), (4, "AUX1_C", "R"), (5, "AUX2_C", "R")):
        x, y = tpd.P(pin)
        xe = x - 10.16 if d == "L" else x + 10.16
        b.w((x, y), (xe, y))
        b.lab(name, xe, y, d)
    for pin in (6, 7, 9, 10):
        b.nc(tpd, pin)
    b.gnd(*tpd.P(3))
    b.text("4 路对地单向 ESD，V_RWM 5.5 V，0.5 pF / 路\n"
           "核心侧 I2C 电容预算 ≤ 40 pF（规格 5.1）；NC 脚不接",
           185.42, 245.11)

    # ---------------- H: decoupling ----------------------------------------
    b.block(309.88, 100.33, 406.4, 160.02, "H  3.3 V 去耦")
    caps = [("C04", "100n"), ("C05", "100n"), ("C06", "100n"), ("C07", "100n"),
            ("C08", "100n"), ("C09", "100n"), ("C10", "100n")]
    b.decouple(314.96, 119.38, caps, spacing=11.43, gnd_at=3)
    b.text("从左到右依次贴近 INA219、'1G08、'1G97、'1G74、\n"
           "两只 CB3T（AUX1、AUX2）、'1G17 的 VCC 脚",
           312.42, 142.24)


PORT_PINS = [
    ("~{RST}", "input", 5.08), ("SET", "input", 7.62), ("KEEP", "input", 10.16),
    ("DET_OK", "output", 12.7), ("PWR_ON", "output", 15.24), ("~{FLT}", "output", 17.78),
    ("I2C_SDA", "bidirectional", 22.86), ("I2C_SCL", "bidirectional", 25.4),
    ("INA_A0", "input", 27.94), ("INA_A1", "input", 30.48),
    ("SDA", "bidirectional", 35.56), ("SCL", "bidirectional", 38.1),
    ("AUX1", "bidirectional", 43.18), ("AUX2", "bidirectional", 45.72),
    ("ID_TX", "input", 48.26), ("ID_RX", "output", 50.8),
]
PORT_H = 55.88

# ============================================================================
# Latch & reset control sheet
# ============================================================================


def build_control(sh, port_sheet):
    b = SB(sh)

    # ---------------- 1: reset gate ----------------------------------------
    b.block(20.32, 17.78, 172.72, 88.9, "1  上电复位与锁存允许 (R-C3)")
    sup = b.U("MAX809", "U11", 38.1, 50.8, f=("top", 6.35))
    b.v33(*sup.P(3))
    b.gnd(*sup.P(1))
    g = b.U("LVC1G08", "U12", 91.44, 53.34, f=("top", 8.89))
    b.w(sup.P(2), g.P(1))
    b.lab("~{POR}", 55.88, 50.8, "R")
    b.hl("ARM", "input", 55.88, 55.88, "L")
    b.w((55.88, 55.88), g.P(2))
    b.Rv("R41", "10k", 66.04, 55.88)
    b.gnd(66.04, 63.5)
    b.v33(*g.P(5))
    b.gnd(*g.P(3))
    b.w(g.P(4), (119.38, 53.34))
    b.lab("~{RST}", 119.38, 53.34, "R")
    b.text("~{RST} = ~{POR} · ARM，送到三个口的锁存\n"
           "MAX809S：2.93 V 门槛，推挽低有效，140 ms\n"
           "ARM（GPIO39）10 kΩ 下拉：主控任何复位期间为低，各口锁存全部清零",
           22.86, 72.39)

    # ---------------- 2: port expander --------------------------------------
    b.block(20.32, 96.52, 172.72, 190.5, "2  端口扩展口 TCA9535（内部 I2C 0x20）")
    ex = b.U("TCA9535", "U13", 76.2, 147.32, f=("top", 13.97))
    for pin, name, shape in ((23, "I2C_SDA", "bidirectional"), (22, "I2C_SCL", "bidirectional"),
                             (1, "~{EXP_INT}", "output")):
        x, y = ex.P(pin)
        b.w((x, y), (38.1, y))
        b.hl(name, shape, 38.1, y, "L")
    for pin in (3, 2, 21):
        x, y = ex.P(pin)
        b.w((x, y), (53.34, y))
    b.w((53.34, 162.56), (53.34, 170.18))
    b.gnd(53.34, 170.18)
    b.v33(*ex.P(24))
    b.gnd(*ex.P(12))
    bits = []
    for k in (1, 2, 3):
        bits += ["P%d_SET" % k, "P%d_KEEP" % k, "P%d_DET_OK" % k, "P%d_PWR_ON" % k, "P%d_~{FLT}" % k]
    exp_pins = [str(n) for n in range(4, 12)] + [str(n) for n in range(13, 21)]
    for pnum, name in zip(exp_pins, bits):
        x, y = ex.P(pnum)
        b.w((x, y), (104.14, y))
        b.lab(name, 104.14, y, "R")
    x, y = ex.P(20)
    b.w((x, y), (104.14, y))
    b.hl("~{CC_INT}", "input", 104.14, y, "R")
    b.text("上电默认为输入：SET、KEEP 经口内 100 kΩ 下拉为低 (R-C4)\n"
           "置位：ARM = 1、KEEP = 1，DET_OK = 1 且身份校验通过后，SET 打一个上升沿\n"
           "清某一口：KEEP 置低，硬件立即清锁存",
           22.86, 181.61)

    # ---------------- 3: I2C mux ---------------------------------------------
    b.block(20.32, 198.12, 172.72, 276.86, "3  口 I2C 多路开关 TCA9546A（0x70，独立 I2C 控制器）")
    mx = b.U("TCA9546", "U14", 76.2, 241.3, f=("top", 10.16))
    for pin, name, shape in ((15, "MUX_SDA", "bidirectional"), (14, "MUX_SCL", "bidirectional"),
                             (3, "~{MUX_RST}", "input")):
        x, y = mx.P(pin)
        b.w((x, y), (43.18, y))
        b.hl(name, shape, 43.18, y, "L")
    for pin in (13, 2, 1):
        x, y = mx.P(pin)
        b.w((x, y), (58.42, y))
    b.w((58.42, 254.0), (58.42, 261.62))
    b.gnd(58.42, 261.62)
    b.v33(*mx.P(16))
    b.gnd(*mx.P(8))
    for pin, name in ((4, "P1_SDA"), (5, "P1_SCL"), (6, "P2_SDA"), (7, "P2_SCL"), (9, "P3_SDA"), (10, "P3_SCL")):
        x, y = mx.P(pin)
        b.w((x, y), (99.06, y))
        b.lab(name, 99.06, y, "R")
    b.nc(mx, 11)
    b.nc(mx, 12)
    b.text("上电及 ~{MUX_RST} 为低时全部通道断开\n上拉 4.7 kΩ 在开关上游（规格 3.2）\n通道 3 不用",
           111.76, 228.6)

    # ---------------- 4: pull-ups / pull-downs ------------------------------
    b.block(182.88, 223.52, 297.18, 276.86, "4  上拉与下拉")
    for i, (ref, val, net) in enumerate((("R42", "10k", "~{EXP_INT}"), ("R43", "10k", "~{CC_INT}"),
                                         ("R44", "4.7k", "MUX_SDA"), ("R45", "4.7k", "MUX_SCL"))):
        x = 193.04 + i * 12.7
        b.Rv(ref, val, x, 236.22, f="r")
        b.v33(x, 236.22)
        b.w((x, 243.84), (x, 248.92))
        b.lab(net, x, 248.92, "D")
    b.Rv("R46", "10k", 251.46, 241.3)
    b.w((251.46, 241.3), (251.46, 236.22))
    b.lab("~{MUX_RST}", 251.46, 236.22, "R")
    b.gnd(251.46, 248.92)
    b.text("~{MUX_RST} 下拉：主控未驱动时多路开关保持复位", 185.42, 266.7)

    # ---------------- 5: decoupling -------------------------------------------
    b.block(309.88, 220.98, 406.4, 250.19, "5  3.3 V 去耦")
    b.decouple(314.96, 231.14, [("C41", "100n"), ("C42", "100n"), ("C43", "100n"), ("C44", "100n")],
               spacing=12.7, gnd_at=1)
    b.text("从左到右贴近 U11、U12、U13、U14 的 VCC 脚", 312.42, 246.38)

    # ---------------- 6: three port instances -------------------------------
    b.block(182.88, 17.78, 406.4, 215.9, "6  三个模块口（每口一份同样电路，见第 3 至 5 页）")
    syms = []
    straps = {1: ("GND", "GND"), 2: ("+3V3", "GND"), 3: ("GND", "+3V3")}
    addrs = {1: "0x40", 2: "0x41", 3: "0x44"}
    for k in (1, 2, 3):
        y0 = 27.94 + (k - 1) * 63.5
        ss = SheetSymbol(sh, port_sheet, "Port_P%d" % k, 266.7, y0, 50.8, PORT_H, 2 + k)
        for name, shape, dy in PORT_PINS:
            ss.pin(name, shape, "left", dy)
        sh.sheet_syms.append(ss)
        syms.append(ss)
        for name, shape, dy in PORT_PINS:
            x, y = ss.P(name)
            if name in ("INA_A0", "INA_A1"):
                lvl = straps[k][0 if name == "INA_A0" else 1]
                b.w((x, y), (x - 7.62, y))
                if lvl == "GND":
                    b.gnd(x - 7.62, y, rot=270)
                else:
                    b.v33(x - 7.62, y, rot=90)
                continue
            b.w((x, y), (x - 12.7, y))
            if name in ("~{RST}", "I2C_SDA", "I2C_SCL"):
                b.lab(name, x - 12.7, y, "L")
            elif name in ("SET", "KEEP", "DET_OK", "PWR_ON"):
                b.lab("P%d_%s" % (k, name), x - 12.7, y, "L")
            elif name == "~{FLT}":
                b.lab("P%d_~{FLT}" % k, x - 12.7, y, "L")
            elif name in ("SDA", "SCL"):
                b.lab("P%d_%s" % (k, name), x - 12.7, y, "L")
            else:
                b.hl("P%d_%s" % (k, name), "input" if name == "ID_TX" else
                     "output" if name == "ID_RX" else "bidirectional", x - 12.7, y, "L")
        b.text("口 P%d\n连接器 J%d01\nINA219 %s\nI2C 通道 %d" % (k, k, addrs[k], k - 1),
               322.58, y0 + 5.08, NOTE)
    return syms


ROOT_PINS = [
    ("I2C_SDA", "bidirectional", 5.08), ("I2C_SCL", "bidirectional", 7.62),
    ("~{EXP_INT}", "output", 10.16), ("~{CC_INT}", "input", 12.7),
    ("MUX_SDA", "bidirectional", 17.78), ("MUX_SCL", "bidirectional", 20.32),
    ("~{MUX_RST}", "input", 22.86), ("ARM", "input", 27.94),
]
for _k, _dy in ((1, 33.02), (2, 45.72), (3, 58.42)):
    ROOT_PINS += [("P%d_AUX1" % _k, "bidirectional", _dy), ("P%d_AUX2" % _k, "bidirectional", _dy + 2.54),
                  ("P%d_ID_TX" % _k, "input", _dy + 5.08), ("P%d_ID_RX" % _k, "output", _dy + 7.62)]
CTRL_H = 71.12

# ============================================================================
# Root sheet
# ============================================================================


GPIO_ROWS = [
    ("GPIO0", "IO0_BOOT", "启动键，10 kΩ 上拉"),
    ("GPIO1", "P1_AUX2", "ADC1_CH0"),
    ("GPIO2", "P2_AUX2", "ADC1_CH1"),
    ("GPIO3", "—", "启动配置脚，悬空"),
    ("GPIO4", "P1_AUX1", "ADC1_CH3"),
    ("GPIO5", "P2_AUX1", "ADC1_CH4"),
    ("GPIO6", "P3_AUX1", "ADC1_CH5"),
    ("GPIO7", "P3_AUX2", "ADC1_CH6"),
    ("GPIO8", "I2C_SDA", "内部 I2C"),
    ("GPIO9", "I2C_SCL", "内部 I2C"),
    ("GPIO10", "~{EXP_INT}", "扩展口中断"),
    ("GPIO11", "P1_ID_RX", "ID 读回"),
    ("GPIO12", "P2_ID_RX", "ID 读回"),
    ("GPIO13", "P3_ID_RX", "ID 读回"),
    ("GPIO14", "~{CONFIRM}", "确认键"),
    ("GPIO15", "P1_ID_TX", "ID 发送（取反）"),
    ("GPIO16", "P2_ID_TX", "ID 发送（取反）"),
    ("GPIO17", "P3_ID_TX", "ID 发送（取反）"),
    ("GPIO18", "—", "预留"),
    ("GPIO19", "USB_DN", "原生 USB"),
    ("GPIO20", "USB_DP", "原生 USB"),
    ("GPIO21", "~{MUX_RST}", "多路开关复位，10 kΩ 下拉"),
    ("GPIO35–37", "—", "八线 PSRAM 占用"),
    ("GPIO38", "LED_DIN", "状态灯数据"),
    ("GPIO39", "ARM", "锁存允许，10 kΩ 下拉"),
    ("GPIO40–42", "—", "预留"),
    ("GPIO43", "U0TXD", "测试焊盘"),
    ("GPIO44", "U0RXD", "测试焊盘"),
    ("GPIO45/46", "—", "启动配置脚，悬空"),
    ("GPIO47", "MUX_SDA", "口 I2C（经多路开关）"),
    ("GPIO48", "MUX_SCL", "口 I2C（经多路开关）"),
]


def build_root(sh, ctrl_sheet):
    b = SB(sh)

    # ---------------- USB-C input, protection, CC detection, input monitor --------
    b.block(15.24, 17.78, 162.56, 140.97, "USB-C 输入：保护、CC 检测、输入电流与电压监测 (R-B9, R-B11)")
    yV = 53.34
    j = b.U("USBC", "J1", 33.02, 68.58, f="a")
    b.w(j.P("A4"), (57.15, yV))
    b.lab("VBUS", 50.8, yV, "R")
    fuse_lib, fv, ffp, fprops = P.ic("FUSE")
    f1 = sh.add(fuse_lib, "F1", fv, 60.96, yV, 90, footprint=ffp, props=fprops)
    f1.fields_above()
    b.w((64.77, yV), (104.14, yV))
    b.Dv("SMF5", "D1", 72.39, yV, f="l")
    b.gnd(72.39, yV + 7.62)
    for pin, name in (("A5", "CC1"), ("B5", "CC2")):
        x, y = j.P(pin)
        b.w((x, y), (53.34, y))
        b.lab(name, 53.34, y, "R")
    # D-/D+ pairs joined, through USBLC6 and 22 ohm to the module
    esd = b.U("USBLC6", "U2", 78.74, 68.58, f=("bottom", 5.08))
    b.w(j.P("A7"), (50.8, 66.04), (50.8, 68.58))
    b.w(j.P("B7"), esd.P(1))
    b.w(j.P("B6"), (50.8, 73.66), (50.8, 71.12))
    b.w(j.P("A6"), esd.P(3))
    b.w(esd.P(5), (78.74, yV))
    b.gnd(*esd.P(2))
    b.w(esd.P(6), (88.9, 68.58))
    b.Rh("R1", "22", 88.9, 68.58)
    b.w((96.52, 68.58), (104.14, 68.58))
    b.lab("USB_DN", 104.14, 68.58, "R")
    b.w(esd.P(4), (99.06, 71.12))
    b.Rh("R2", "22", 99.06, 71.12, f="b")
    b.w((106.68, 71.12), (111.76, 71.12))
    b.lab("USB_DP", 111.76, 71.12, "R")
    b.nc(j, "A8")
    b.nc(j, "B8")
    b.w(j.P("SH"), (25.4, 93.98), (33.02, 93.98))
    b.w(j.P("A1"), (33.02, 93.98))
    b.gnd(33.02, 93.98)
    b.flag(40.64, 93.98)
    b.w((33.02, 93.98), (40.64, 93.98))
    # CC detector
    cc = b.U("TUSB320", "U3", 45.72, 119.38, f=("top", 13.97), value="TUSB320LAIRWBR")
    for pin, name in ((7, "I2C_SDA"), (8, "I2C_SCL"), (6, "~{CC_INT}")):
        x, y = cc.P(pin)
        b.w((x, y), (25.4, y))
        b.lab(name, 25.4, y, "L")
    b.nc(cc, 9)
    b.w(cc.P(11), (27.94, 124.46), (27.94, 127.0))
    b.gnd(27.94, 127.0)
    b.w(cc.P(4), (66.04, 111.76))
    b.Rh("R3", "909k", 66.04, 111.76)
    b.w((73.66, 111.76), (78.74, 111.76))
    b.lab("VBUS", 78.74, 111.76, "R")
    for pin, name in ((1, "CC1"), (2, "CC2")):
        x, y = cc.P(pin)
        b.w((x, y), (66.04, y))
        b.lab(name, 66.04, y, "R")
    b.w(cc.P(3), (63.5, 124.46))
    b.w(cc.P(5), (63.5, 127.0))
    b.w((63.5, 124.46), (63.5, 129.54))
    b.gnd(63.5, 129.54)
    b.v33(*cc.P(12))
    b.gnd(*cc.P(10))
    b.text("保险丝 4 A；TVS 对地；外壳直接接 GND\n"
           "TUSB320LAI：PORT 接地 = 受电方 UFP，ADDR 接地 = I2C 0x47\n"
           "未上电时也呈现 Rd，不需外接 5.1 kΩ",
           83.82, 119.38)
    # input current / voltage monitor (Kelvin taps either side of R4)
    b.Rh("R4", "10m", 104.14, yV)
    b.w((111.76, yV), (132.08, yV))
    ina = b.U("INA219", "U4", 137.16, 35.56, f=("top", 8.89))
    xp, yp = ina.P(1)
    xm, ym = ina.P(2)
    b.w((99.06, yV), (99.06, yp), (xp, yp))
    b.w((116.84, yV), (116.84, ym), (xm, ym))
    b.v33(*ina.P(4))
    b.gnd(*ina.P(3))
    for pin, name in ((6, "I2C_SDA"), (5, "I2C_SCL")):
        x, y = ina.P(pin)
        b.w((x, y), (152.4, y))
        b.lab(name, 152.4, y, "R")
    x8, y8 = ina.P(8)
    x7, y7 = ina.P(7)
    b.w((x8, y8), (149.86, y8), (149.86, y7))
    b.w((x7, y7), (152.4, y7))
    b.v33(152.4, y7, rot=270)
    b.v5(132.08, yV)
    b.flag(124.46, yV)
    b.text("输入监测 INA219，地址 0x45", 88.9, 25.4)

    # ---------------- 3.3 V buck ---------------------------------------------
    b.block(167.64, 17.78, 284.48, 85.09, "3.3 V 降压 (R-B10)")
    reg = b.U("TLV62569", "U5", 205.74, 55.88, f="top")
    b.v5(172.72, yV)
    b.w((172.72, yV), reg.P(4))
    b.Cv("C1", "4.7u", 182.88, yV)
    b.gnd(182.88, yV + 7.62)
    b.w(reg.P(1), (193.04, 55.88), (193.04, yV))
    b.gnd(*reg.P(2))
    lib, lv, lfp, lprops = P.ic("L2U2")
    l1 = sh.add(lib, "L1", lv, 222.25, yV, 90, footprint=lfp, props=lprops)
    l1.fields_above()
    b.w(reg.P(3), (218.44, yV))
    b.w((226.06, yV), (274.32, yV))
    b.Rv("R5", "100k", 236.22, yV)
    b.Rv("R6", "22k", 236.22, yV + 7.62)
    b.gnd(236.22, yV + 15.24)
    b.w(reg.P(5), (215.9, 55.88), (215.9, 60.96), (236.22, 60.96))
    b.Cv("C2", "22u", 248.92, yV)
    b.gnd(248.92, yV + 7.62)
    b.Cv("C3", "22u", 259.08, yV)
    b.gnd(259.08, yV + 7.62)
    b.flag(266.7, yV)
    b.v33(274.32, yV)
    b.text("V_OUT = 0.6 V × (1 + R5 / R6) = 3.33 V，最大 2 A（规格要求 ≥ 1 A）",
           170.18, 74.93)

    # ---------------- keys --------------------------------------------------
    b.block(292.1, 17.78, 406.4, 85.09, "按键 (R-B3, 规格 13.5)")
    keys = (("R7", "SW1", 309.88, "EN", "C8", "1u"),
            ("R8", "SW2", 345.44, "IO0_BOOT", None, None),
            ("R9", "SW3", 381.0, "~{CONFIRM}", "C9", "100n"))
    sw_lib, swv, swfp, swprops = P.ic("SW")
    for rref, sref, x, net, cref, cval in keys:
        b.Rv(rref, "10k", x, 27.94)
        b.v33(x, 27.94)
        b.w((x, 35.56), (x + 15.24, 35.56))
        b.lab(net, x + 15.24, 35.56, "R")
        sw = sh.add(sw_lib, sref, swv, x, 45.72, 270, footprint=swfp, props=swprops)
        sw.fields_left()
        b.w((x, 35.56), sw.P(1))
        b.gnd(*sw.P(2))
        if cref:
            b.Cv(cref, cval, x + 7.62, 35.56)
            b.gnd(x + 7.62, 43.18)
    b.text("SW1 复位：EN，10 kΩ / 1 µF 上电延时\n"
           "SW2 启动：IO0，按住 SW2 再按 SW1 进入下载模式\n"
           "SW3 确认：GPIO14，10 kΩ 上拉、100 nF 去抖（规格 13.5 把确认并在启动键上，这里单设）",
           294.64, 64.77)

    # ---------------- ESP32-S3 module --------------------------------------------
    b.block(167.64, 92.71, 284.48, 186.69, "主控 ESP32-S3-WROOM-1-N16R8 (R-B1 至 R-B5)")
    m = b.U("ESP32", "U1", 231.14, 142.24, f=("top", 13.97))
    left = {3: "EN", 27: "IO0_BOOT", 39: "P1_AUX2", 38: "P2_AUX2", 4: "P1_AUX1", 5: "P2_AUX1",
            6: "P3_AUX1", 7: "P3_AUX2", 12: "I2C_SDA", 17: "I2C_SCL", 18: "~{EXP_INT}",
            19: "P1_ID_RX", 20: "P2_ID_RX", 21: "P3_ID_RX", 22: "~{CONFIRM}", 8: "P1_ID_TX", 9: "P2_ID_TX"}
    right = {37: "U0TXD", 36: "U0RXD", 10: "P3_ID_TX", 13: "USB_DN", 14: "USB_DP", 23: "~{MUX_RST}",
             31: "LED_DIN", 32: "ARM", 24: "MUX_SDA", 25: "MUX_SCL"}
    for pin, name in left.items():
        x, y = m.P(pin)
        b.w((x, y), (x - 5.08, y))
        b.lab(name, x - 5.08, y, "L")
    for pin, name in right.items():
        x, y = m.P(pin)
        b.w((x, y), (x + 5.08, y))
        b.lab(name, x + 5.08, y, "R")
    for pin in (15, 11, 28, 29, 30, 33, 34, 35, 26, 16):
        b.nc(m, pin)
    b.v33(*m.P(2))
    b.gnd(*m.P(1))
    b.decouple(172.72, 104.14, [("C6", "10u"), ("C7", "100n"), ("C4", "100n"), ("C5", "100n")],
               spacing=10.16, gnd_at=1)
    b.text("IO35–37 接八线 PSRAM，不得使用；IO3、IO45、IO46 为启动配置脚，悬空\n"
           "IO43 / IO44 只接测试焊盘；IO18、IO40–42 预留\n"
           "去耦：C6、C7 贴近 U1 的 3V3 脚；C4 贴近 U3，C5 贴近 U4",
           170.18, 177.8)

    # ---------------- GPIO table --------------------------------------------------
    b.block(167.64, 194.31, 284.48, 256.54, "ESP32-S3 引脚分配（与 P0 固件的差异见设计说明）")
    half = (len(GPIO_ROWS) + 1) // 2
    for g, rows in enumerate((GPIO_ROWS[:half], GPIO_ROWS[half:])):
        x0 = 170.18 + g * 57.15
        for dx, head in ((0, "GPIO"), (13.97, "网络"), (27.94, "说明")):
            b.text(head, x0 + dx, 201.93, NOTE, "left top", True)
        for i, (gpio, net, note) in enumerate(rows):
            y = 205.74 + i * 3.048
            b.text(gpio, x0, y)
            b.text(net, x0 + 13.97, y)
            b.text(note, x0 + 27.94, y)

    # ---------------- control sheet --------------------------------------------
    b.block(292.1, 92.71, 406.4, 182.88, "口控制与三个模块口（第 2 页）")
    cs = SheetSymbol(sh, ctrl_sheet, "Latch_Reset", 330.2, 101.6, 50.8, CTRL_H, 2)
    for name, shape, dy in ROOT_PINS:
        cs.pin(name, shape, "left", dy)
    sh.sheet_syms.append(cs)
    for name, shape, dy in ROOT_PINS:
        x, y = cs.P(name)
        b.w((x, y), (x - 12.7, y))
        b.lab(name, x - 12.7, y, "L")

    # ---------------- status LEDs ---------------------------------------------------
    b.block(15.24, 148.59, 162.56, 218.44, "状态灯：1 颗系统灯 + 每口 1 颗 (R-B12)")
    yL = 175.26
    bufu = b.U("AHCT125", "U6", 50.8, yL, f=("bottom", 6.35))
    xi, yi = bufu.P(2)
    b.w((xi, yi), (25.4, yi))
    b.lab("LED_DIN", 25.4, yi, "L")
    b.Rv("R12", "100k", 30.48, yi)
    b.gnd(30.48, yi + 7.62)
    xo, yo = bufu.P(1)
    b.w((xo, yo), (xo, yo - 2.54), (xo + 7.62, yo - 2.54), (xo + 7.62, yo))
    b.gnd(xo + 7.62, yo, show=False)
    b.v5(*bufu.P(5))
    b.gnd(*bufu.P(3))
    xq, yq = bufu.P(4)
    b.Rh("R13", "100", xq + 2.54, yq)
    b.w((xq, yq), (xq + 2.54, yq))
    prev = (xq + 10.16, yq)
    leds = []
    for i, (ref, tag) in enumerate((("D2", "系统"), ("D3", "口 P1"), ("D4", "口 P2"), ("D5", "口 P3"))):
        x = 83.82 + i * 22.86
        led = b.U("LED", ref, x, yL, f=("topright", -7.62))
        b.w(prev, led.P(3))
        prev = led.P(1)
        b.v5(*led.P(4))
        b.gnd(*led.P(2))
        b.text(tag, x, 189.23, NOTE, "center top")
        leds.append(led)
    b.nc(leds[-1], 1)
    b.decouple(22.86, 199.39, [("C10", "100n"), ("C11", "100n"), ("C12", "100n"), ("C13", "100n"),
                               ("C14", "100n")], rail="5V", spacing=12.7, gnd_at=2)
    b.text("C10 贴近 U6，C11–C14 依次贴近 D2–D5 的 VDD\n"
           "GPIO38 经 AHCT 缓冲升到 5 V 电平；D5 的 DOUT 不接",
           96.52, 201.93)

    # ---------------- I2C pull-ups, test pads, holes ----------------------------------
    b.block(15.24, 226.06, 162.56, 284.48, "内部 I2C 上拉、测试焊盘、安装孔")
    for i, (ref, net) in enumerate((("R10", "I2C_SDA"), ("R11", "I2C_SCL"))):
        x = 22.86 + i * 15.24
        b.Rv(ref, "2.2k", x, 237.49)
        b.v33(x, 237.49)
        b.w((x, 245.11), (x, 250.19))
        b.lab(net, x, 250.19, "D")
    tp_lib, tpv, tpfp, tpprops = P.ic("TP")
    tps = (("TP1", "U0TXD"), ("TP2", "U0RXD"), ("TP3", "EN"), ("TP4", "IO0_BOOT"))
    for i, (ref, net) in enumerate(tps):
        x = 63.5 + i * 12.7
        t = sh.add(tp_lib, ref, net, x, 240.03, 0, footprint=tpfp, props=tpprops, in_bom=False)
        t.fields_right(dy=-1.0)
        b.w((x, 240.03), (x, 245.11))
        b.lab(net, x, 245.11, "D")
    for i, (ref, rail) in enumerate((("TP5", "+3V3"), ("TP6", "+5V"), ("TP7", "GND"))):
        x, y = 63.5 + i * 12.7, 262.89
        t = sh.add(tp_lib, ref, rail, x, y, 0, footprint=tpfp, props=tpprops, in_bom=False)
        t.fields_right(dy=-1.0)
        b.w((x, y), (x, y + 5.08))
        if rail == "GND":
            b.gnd(x, y + 5.08)
        else:
            b.w((x, y + 5.08), (x + 5.08, y + 5.08))
            (b.v33 if rail == "+3V3" else b.v5)(x + 5.08, y + 5.08)
    h_lib, hv, hfp, hprops = P.ic("HOLE")
    for i in range(4):
        x = 116.84 + i * 10.16
        hh = sh.add(h_lib, "H%d" % (i + 1), hv, x, 260.35, 0, footprint=hfp, props=hprops, in_bom=False)
        hh.fields_above()
        b.gnd(x, 262.89)
    b.text("安装孔位置待定，等产品设计", 109.22, 271.78)

    # ---------------- notes ---------------------------------------------------------
    b.block(292.1, 190.5, 406.4, 248.92, "I2C 地址与说明")
    b.text("内部 I2C（GPIO8 SDA / GPIO9 SCL，2.2 kΩ 上拉）\n"
           "  TCA9535 0x20；INA219：P1 0x40、P2 0x41、P3 0x44、输入 0x45\n"
           "  TUSB320LAI 0x47\n"
           "口 I2C（GPIO47 SDA / GPIO48 SCL，4.7 kΩ 上拉）\n"
           "  TCA9546A 0x70：通道 0、1、2 = P1、P2、P3\n"
           "每口 AUX1、AUX2 都接 ADC1，Wi-Fi 工作时可做模拟输入\n"
           "外形、口的位置和安装孔：待定，等产品设计",
           294.64, 196.85)


# ============================================================================


def write_project():
    pro = {
        "board": {"design_settings": {"defaults": {}, "diff_pair_dimensions": [], "drc_exclusions": [],
                                      "rules": {}, "track_widths": [], "via_dimensions": []}},
        "boards": [],
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": PROJECT + ".kicad_pro", "version": 1},
        "net_settings": {"classes": [], "meta": {"version": 0}},
        "pcbnew": {"page_layout_descr_file": ""},
        "sheets": [],
        "text_variables": {},
    }
    with open(os.path.join(OUT, PROJECT + ".kicad_pro"), "w", encoding="utf-8") as f:
        json.dump(pro, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(OUT, "sym-lib-table"), "w", encoding="utf-8") as f:
        f.write('(sym_lib_table\n  (version 7)\n  (lib (name "RWC_Core")(type "KiCad")'
                '(uri "${KIPRJMOD}/lib/RWC_Core.kicad_sym")(options "")'
                '(descr "RealWorldClaw core board project symbols"))\n)\n')


def assign_port_refs(port, proj_paths):
    """Per-instance references for the multi-instance port sheet: U01 -> U101/U201/U301."""
    pwr = 0
    for s in port.symbols:
        if s.ref.startswith("#"):
            pwr += 1
            s.instance_refs = [(path, "#PWR%d%03d" % (k, pwr)) for k, path in proj_paths]
            s.ref = s.instance_refs[0][1]
            s.fields["Reference"].value = s.ref
        else:
            prefix = s.ref.rstrip("0123456789")
            n = int(s.ref[len(prefix):])
            s.instance_refs = [(path, "%s%d%02d" % (prefix, k, n)) for k, path in proj_paths]
            s.ref = s.instance_refs[0][1]
            if "Reference" in s.fields:
                s.fields["Reference"].value = s.ref


def renumber_power(sheet, base):
    n = 0
    for s in sheet.symbols:
        if s.ref.startswith("#"):
            n += 1
            prefix = "#FLG" if s.lib.name == "PWR_FLAG" else "#PWR"
            s.ref = "%s%04d" % (prefix, base + n)
            s.fields["Reference"].value = s.ref


def main():
    customlib.build(os.path.join(OUT, "lib", "RWC_Core.kicad_sym"))
    comments = {1: DRAFT}
    pr = Project(PROJECT, DATE, REV, COMPANY)
    root = Sheet(pr, PROJECT + ".kicad_sch", TITLE, "A3",
                 {1: DRAFT, 2: "第 1 页：USB-C 输入、电源、主控、按键、状态灯 / Power, MCU, keys, LEDs"})
    ctrl = Sheet(pr, "latch_reset.kicad_sch", TITLE, "A3",
                 {1: DRAFT, 2: "第 2 页：复位门、端口扩展口、I2C 多路开关 / Latch & reset control"})
    port = Sheet(pr, "port_channel.kicad_sch", TITLE, "A3",
                 {1: DRAFT, 2: "第 3–5 页：模块口通道（每口一份）/ Port channel, one per port"})
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid

    build_root(root, ctrl)
    cs = root.sheet_syms[0]
    pr.paths[ctrl.file] = "/%s/%s" % (root.uuid, cs.uuid)
    port_syms = build_control(ctrl, port)
    build_port(port)
    inst = [(k + 1, "/%s/%s/%s" % (root.uuid, cs.uuid, ps.uuid)) for k, ps in enumerate(port_syms)]
    pr.paths[port.file] = inst[0][1]
    assign_port_refs(port, inst)
    renumber_power(root, 0)
    renumber_power(ctrl, 500)

    problems = {}
    for sheet in (root, ctrl, port):
        problems[sheet.file] = lint(sheet)
        with open(os.path.join(OUT, sheet.file), "w", encoding="utf-8") as f:
            f.write(sheet.to_text())
    write_project()
    for k, v in problems.items():
        print("== lint %s: %d" % (k, len(v)))
        for p in v:
            print("   " + p)


if __name__ == "__main__":
    main()
