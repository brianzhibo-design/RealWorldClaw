"""Generate RWC-H1A Base Board A KiCad 10 minimal schematic draft (stdlib only)."""

import csv
import json
import os
import sys
import uuid

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
CORE_H_TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools"))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if CORE_H_TOOLS not in sys.path:
    sys.path.append(CORE_H_TOOLS)

import build_lib  # noqa: E402
import draw_svg  # noqa: E402
import schgen  # noqa: E402
from kicadlib import load_from_embedded, load_from_sym_lib  # noqa: E402
from schgen import Project, Sheet, lint  # noqa: E402

schgen.NS = uuid.UUID("5a17e3c4-8f29-51b6-a403-2d7f9b1c4e82")
OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get("CORE_BOARD_DIR", os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board")))
SYM_LIB_PATH = os.path.join(OUT, "lib", "RWC_Base_A.kicad_sym")
PROJECT, SYM_LIB_NAME, DATE, REV, COMPANY = "base-board-a", "RWC_Base_A", "2026-12-22", "BA-draft-0.3", "RealWorldClaw"
TITLE = "RealWorldClaw RWC-H1A Base Board A (60x56 mm, A12)"
BANNER = (
    "SCHEMATIC ONLY (KiCad 10.0.9 ERC PASS, 0 TBD-PINOUT) — "
    "NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize."
)

CATALOG = {
    "R": ("emb", "Device:R", "10k", "Resistor_SMD:R_0402_1005Metric", "verified-core-board-lib", "Resistor"),
    "C": ("emb", "Device:C", "100n", "Capacitor_SMD:C_0402_1005Metric", "verified-core-board-lib", "Capacitor"),
    "L": (
        "emb",
        "Device:L",
        "2.2uH",
        "Inductor_SMD:L_1008_2520Metric",
        "verified-core-board-lib",
        "3.3 V buck inductor",
    ),
    "TP": ("emb", "Connector:TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm", "verified-core-board-lib", "Test pad"),
    "HOLE": (
        "emb",
        "Mechanical:MountingHole_Pad",
        "M3_A12",
        "MountingHole:MountingHole_3.2mm_M3_Pad",
        "verified-core-board-lib",
        "A12 mounting hole (M3x6, pitch from CAD, NC)",
    ),
    "SMF5V": ("emb", "Diode:SMF5V0A", "SMF5.0A", "Diode_SMD:D_SOD-123F", "verified-core-board-lib", "5 V TVS diode"),
    "ESD5Z": ("emb", "Diode:ESD5Zxx", "ESD5Z6.0T1G", "Diode_SMD:D_SOD-523", "verified-core-board-lib", "6 V ESD diode"),
    "TPD4E": (
        "emb",
        "Power_Protection:TPD4E05U06DQA",
        "TPD4E05U06DQAR",
        "Package_SON:USON-10_2.5x1.0mm_P0.5mm",
        "verified-core-board-lib",
        "4-ch ESD (USB + I2C)",
    ),
    "TLV62569": (
        "emb",
        "Regulator_Switching:TLV62569DBV",
        "TLV62569DBVR",
        "Package_TO_SOT_SMD:SOT-23-5",
        "verified-core-board-lib",
        "5 V to 3.33 V 2 A buck",
    ),
    "SMF15": (
        "loc",
        "SMF15A",
        "SMF15A",
        "Diode_SMD:D_SOD-123F",
        "verified-datasheet",
        "15 V unidirectional TVS diode (Vishay Doc 85881, VRWM=15 V, VC=24.4 V)",
    ),
    "DS28E07": (
        "loc",
        "DS28E07",
        "DS28E07P+",
        "Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm",
        "verified-datasheet",
        "1-Wire 1 Kb EEPROM TSOC-6 (Maxim 19-5788; base-h1a VID=1 PID=4099)",
    ),
    "IMU": (
        "loc",
        "LSM6DSL",
        "LSM6DSLTR",
        "Package_LGA:LGA-14_3x2.5mm_P0.5mm_LayoutBorder3x4y",
        "verified-datasheet",
        "6-axis I2C IMU 0x6A, WHO_AM_I=0x6A, LGA-14L (ST DS11475; core.cpp:1102-1103)",
    ),
    "J03": (
        "loc",
        "Conn_01x03",
        "PH2.0-3P",
        "Connector_JST:JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical",
        "generic-connector-draft",
        "PH2.0-3P parallel wheel servo connector (verify pin 1/3)",
    ),
    "J04M": (
        "loc",
        "Conn_01x04_MountingPin",
        "GH1.25-4P",
        "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
        "generic-connector-draft",
        "GH1.25-4P optional DN4 waist USB passthrough with shield tabs",
    ),
    "J07M": (
        "loc",
        "Conn_01x07_MountingPin",
        "GH1.25-7P",
        "Connector_JST:JST_GH_BM07B-GHS-TBT_1x07-1MP_P1.25mm_Vertical",
        "generic-connector-draft",
        "GH1.25-7P guard board supply and I2C (W54)",
    ),
    "J2X3": (
        "loc",
        "Conn_02x03",
        "Mini-Fit_Jr_6P",
        "Connector_Molex:Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical",
        "generic-connector-draft",
        "Mini-Fit Jr. 6P waist power (W50; matches JB1)",
    ),
    "J08M": (
        "loc",
        "Conn_01x08_MountingPin",
        "GH1.25-8P",
        "Connector_JST:JST_GH_BM08B-GHS-TBT_1x08-1MP_P1.25mm_Vertical",
        "generic-connector-draft",
        "GH1.25-8P waist signal with shield tabs (W50; matches JB2)",
    ),
}
_CACHE = {}


def get_lib(k):
    if k not in _CACHE:
        src, sid, *_ = CATALOG[k]
        _CACHE[k] = (
            load_from_embedded(CORE_BOARD_DIR, sid)
            if src == "emb"
            else load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, sid)
        )
    return _CACHE[k]


def get_power(name):
    k = "P:" + name
    if k not in _CACHE:
        _CACHE[k] = (
            load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, "+12V")
            if name == "+12V"
            else load_from_embedded(CORE_BOARD_DIR, "power:" + name)
        )
    return _CACHE[k]


class SB:
    def __init__(self, sh):
        self.s = sh

    def _add(
        self, k, ref, x, y, rot=0, mirror=None, value=None, footprint=None, in_bom=True, dnp=False, note=None, f="r"
    ):
        _, _, dval, dfp, pv, desc = CATALOG[k]
        lib = get_lib(k)
        props = {"Pin_Verified": pv, "Description": desc}
        if note:
            props["Notes"] = note
        p = self.s.add(
            lib,
            ref,
            value or dval,
            x,
            y,
            rot,
            mirror,
            footprint=footprint or dfp,
            props=props,
            in_bom=in_bom,
            on_board=True,
            dnp=dnp,
            datasheet=lib.props.get("Datasheet", ("",))[0],
        )
        kind = f[0] if isinstance(f, tuple) else f
        {"r": p.fields_right, "l": p.fields_left, "a": p.fields_above, "b": p.fields_below}.get(
            kind, lambda: p.fields_ic(kind)
        )()
        return p

    def U(self, k, ref, x, y, rot=0, mirror=None, value=None, f="top", note=None, in_bom=True, dnp=False):
        return self._add(k, ref, x, y, rot, mirror, value=value, note=note, f=f, in_bom=in_bom, dnp=dnp)

    def Rv(self, ref, val, x, yt, f="r", note=None, dnp=False):
        return self._add("R", ref, x, yt + 3.81, 0, value=val, note=note, f=f, dnp=dnp)

    def Cv(self, ref, val, x, yt, f="r", note=None, footprint=None):
        return self._add("C", ref, x, yt + 3.81, 0, value=val, footprint=footprint, note=note, f=f)

    def Dv(self, k, ref, x, yt, f="r", note=None):
        return self._add(k, ref, x, yt + 3.81, 270, note=note, f=f)

    def pwr(self, name, x, y, rot=0):
        return self.s.power(get_power(name), x, y, rot, True)

    def v12(self, x, y, r=0):
        return self.pwr("+12V", x, y, r)

    def v5(self, x, y, r=0):
        return self.pwr("+5V", x, y, r)

    def v33(self, x, y, r=0):
        return self.pwr("+3V3", x, y, r)

    def gnd(self, x, y, r=0):
        return self.pwr("GND", x, y, r)

    def flag(self, x, y):
        return self.pwr("PWR_FLAG", x, y, 0)

    def w(self, *pts):
        self.s.wire(*pts)

    def lab(self, n, x, y, d="R"):
        self.s.label(n, x, y, {"R": 0, "L": 180, "U": 90, "D": 270}[d])

    def nc(self, sym, pin):
        self.s.nc_pin(sym, pin)

    def stub_lab(self, sym, pin, n, ln=5.08):
        x, y = sym.P(pin)
        dx, dy = sym.out(pin)
        ex, ey = round(x + dx * ln, 4), round(y + dy * ln, 4)
        self.w((x, y), (ex, ey))
        self.lab(n, ex, ey, {(1, 0): "R", (-1, 0): "L", (0, -1): "U", (0, 1): "D"}[(dx, dy)])

    def text(self, s, x, y, sz=1.27):
        for i, ln in enumerate(s.split("\n")):
            self.s.text(ln, x, y + i * 2.0 * sz, sz, "left top", False)

    def block(self, x0, y0, x1, y1, title):
        self.s.rect(x0, y0, x1, y1, True)
        self.s.text(title, x0 + 1.27, y0 + 1.27, 1.9, "left top", True)

    def tp(self, ref, net, x, y, is_rail=False):
        self.U("TP", ref, x, y, value=net, f="a", in_bom=False)
        self.w((x, y), (x, y + 3.81))
        if is_rail:
            self.pwr(net, x, y + 3.81, rot=0 if net == "GND" else 180)
        else:
            self.lab(net, x, y + 3.81, "D")


def build_sheet(sh):
    b = SB(sh)
    # 1: Waist Input (W50), ESD, DS28E07
    b.block(15.24, 15.24, 195.58, 190.5, "1  Waist Port (W50 -> JB1/JB2), ESD & DS28E07")
    j1a = b.U(
        "J2X3",
        "J1A",
        30.48,
        40.64,
        mirror="y",
        value="Mini-Fit_6P_W50",
        f="a",
        note="W50 from waist B-side JB1 (2x16 AWG 12V, 1x20 AWG 5V, 3x16 AWG GND)",
    )
    for pin in (1, 2):
        b.w(j1a.P(pin), (j1a.P(pin)[0] + 7.62, j1a.P(pin)[1]))
    b.w((j1a.P(1)[0] + 7.62, j1a.P(1)[1]), (j1a.P(2)[0] + 7.62, j1a.P(2)[1]))
    b.w((j1a.P(1)[0] + 7.62, j1a.P(1)[1]), (91.44, j1a.P(1)[1]))
    b.v12(48.26, j1a.P(1)[1])
    b.flag(50.8, j1a.P(1)[1])
    b.Dv("SMF15", "D1", 55.88, j1a.P(1)[1])
    b.gnd(55.88, j1a.P(1)[1] + 7.62)
    b.Cv(
        "C1",
        "100u/25V",
        68.58,
        j1a.P(1)[1],
        footprint="Capacitor_SMD:CP_Elec_6.3x7.7",
        note="110.1 uF total leaves margin under 220 uF base-h1a manifest limit for S11-S14",
    )
    b.gnd(68.58, j1a.P(1)[1] + 7.62)
    b.Cv("C2", "10u/25V", 81.28, j1a.P(1)[1], footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(81.28, j1a.P(1)[1] + 7.62)
    b.Cv("C3", "100n", 91.44, j1a.P(1)[1])
    b.gnd(91.44, j1a.P(1)[1] + 7.62)

    y5 = 60.96
    b.w(j1a.P(3), (48.26, j1a.P(3)[1]), (48.26, y5), (83.82, y5))
    b.v5(50.8, y5)
    b.flag(53.34, y5)
    b.Dv("SMF5V", "D2", 58.42, y5)
    b.gnd(58.42, y5 + 7.62)
    b.Cv("C4", "10u", 71.12, y5, footprint="Capacitor_SMD:C_0603_1608Metric")
    b.gnd(71.12, y5 + 7.62)
    b.Cv("C5", "100n", 83.82, y5)
    b.gnd(83.82, y5 + 7.62)

    for pin in (4, 5, 6):
        b.w(j1a.P(pin), (j1a.P(pin)[0] + 7.62, j1a.P(pin)[1]))
    b.w((j1a.P(4)[0] + 7.62, j1a.P(4)[1]), (j1a.P(6)[0] + 7.62, j1a.P(6)[1]))
    b.gnd(j1a.P(6)[0] + 7.62, j1a.P(6)[1])
    b.w((j1a.P(6)[0] + 7.62, j1a.P(6)[1]), (j1a.P(6)[0] + 10.16, j1a.P(6)[1]))
    b.flag(j1a.P(6)[0] + 10.16, j1a.P(6)[1])

    j1b = b.U(
        "J08M",
        "J1B",
        30.48,
        104.14,
        mirror="y",
        value="GH1.25-8P_W50",
        f="a",
        note="W50 from waist B-side JB2 1:1 (pin 8 SPARE NC, MP=GND)",
    )
    for pin, net in (
        (1, "WAIST_USB_DP"),
        (2, "WAIST_USB_DN"),
        (3, "WAIST_USB_GND"),
        (4, "BUS_SERVO"),
        (5, "ID_1W"),
        (6, "I2C_SDA"),
        (7, "I2C_SCL"),
    ):
        b.stub_lab(j1b, pin, net, 7.62)
    b.nc(j1b, 8)
    b.gnd(*j1b.P("MP"))

    u1 = b.U("TPD4E", "U1", 104.14, 106.68, note="Waist USB (DN4) + I2C ESD")
    for pin, net in ((1, "WAIST_USB_DP"), (2, "WAIST_USB_DN"), (4, "I2C_SDA"), (5, "I2C_SCL")):
        b.stub_lab(u1, pin, net)
    b.gnd(*u1.P(3))
    for pin in (6, 7, 9, 10):
        b.nc(u1, pin)

    b.Dv("ESD5Z", "D3", 55.88, 134.62, note="BUS_SERVO ESD")
    b.lab("BUS_SERVO", 55.88, 134.62, "U")
    b.gnd(55.88, 142.24)
    b.Dv("ESD5Z", "D4", 78.74, 134.62, note="ID_1W ESD")
    b.lab("ID_1W", 78.74, 134.62, "U")
    b.gnd(78.74, 142.24)

    u2 = b.U(
        "DS28E07", "U2", 154.94, 48.26, note="base-h1a: VID=1 PID=4099 port_kind=3 h_flags=0x1C digest=91b97bb462bc60e3"
    )
    b.gnd(*u2.P(1))
    b.stub_lab(u2, 2, "ID_1W")
    for pin in (3, 4, 5, 6):
        b.nc(u2, pin)

    b.text(
        "PCB outline: 60x56 mm (bom.md #20, A12 4x M3x6).\n"
        "Budget: 5 V 800/1100 mA (incl. guard board on J5), 12 V 3/8 A, <=220 uF.\n"
        "Waist B-side port-boards-ab UB2 must stay DNP.\n"
        "2.2 k 1-Wire & I2C pull-ups reside on Core Board H.\n"
        "U2 h_flags: 0x1C with the guard board on J5, 0x0C without it.",
        20.32,
        160.02,
    )

    # 2: 5 V -> 3.3 V Buck (TLV62569)
    b.block(15.24, 195.58, 195.58, 368.3, "2  5 V -> 3.3 V Buck (TLV62569)")
    u3 = b.U("TLV62569", "U3", 73.66, 241.3)
    b.v5(40.64, u3.P(4)[1])
    b.w((40.64, u3.P(4)[1]), u3.P(4))
    b.Cv("C6", "4.7u", 48.26, u3.P(4)[1], footprint="Capacitor_SMD:C_0603_1608Metric")
    b.gnd(48.26, u3.P(4)[1] + 7.62)
    b.w(u3.P(1), (60.96, u3.P(1)[1]), (60.96, u3.P(4)[1]))
    b.gnd(*u3.P(2))
    l1 = b.U("L", "L1", 88.9, u3.P(3)[1], 90, value="2.2uH", f="a")
    b.w(u3.P(3), l1.P(1))
    b.w(l1.P(2), (129.54, u3.P(3)[1]))
    b.Rv("R2", "100k", 101.6, u3.P(3)[1])
    b.Rv("R3", "22k", 101.6, u3.P(3)[1] + 7.62)
    b.gnd(101.6, u3.P(3)[1] + 15.24)
    b.w(u3.P(5), (86.36, u3.P(5)[1]), (86.36, u3.P(3)[1] + 7.62), (101.6, u3.P(3)[1] + 7.62))
    b.Cv("C7", "22u", 111.76, u3.P(3)[1], footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(111.76, u3.P(3)[1] + 7.62)
    b.Cv("C8", "100n", 121.92, u3.P(3)[1])
    b.gnd(121.92, u3.P(3)[1] + 7.62)
    b.flag(127.0, u3.P(3)[1])
    b.v33(129.54, u3.P(3)[1])
    b.text("V_3V3 = 0.6 V * (1 + 100k/22k) = 3.33 V, max 2 A\n(same BOM circuit as core-board-h U2).", 22.86, 289.56)

    # 3: 6-Axis I2C IMU LSM6DSLTR (0x6A, ST DS11475) & Optional DN4 USB
    b.block(200.66, 15.24, 386.08, 368.3, "3  6-Axis I2C IMU LSM6DSLTR (0x6A) & Optional DN4 USB")
    u4 = b.U(
        "IMU",
        "U4",
        292.1,
        76.2,
        note="ST LSM6DSLTR (DS11475, LGA-14L): WHO_AM_I=0x6A, addr 0x6A (SA0=GND); core.cpp:1102-1103,1287-1289",
    )
    b.stub_lab(u4, 13, "I2C_SCL", 7.62)
    b.stub_lab(u4, 14, "I2C_SDA", 7.62)
    b.gnd(*u4.P(1), 270)  # SDO/SA0 = 0 -> I2C addr 0x6A
    b.v33(*u4.P(12), 90)  # CS = 1 -> I2C mode
    # Mode 1 (I2C slave): tie unused auxiliary master SDX(2)/SCX(3) to GND per ST DS11475 Table 3
    x_aux = u4.P(2)[0] - 5.08
    b.w(u4.P(2), (x_aux, u4.P(2)[1]), (x_aux, u4.P(3)[1]), u4.P(3))
    b.gnd(x_aux, u4.P(3)[1])
    for pin in (4, 9, 10, 11):
        b.nc(u4, pin)
    b.w(u4.P(5), (u4.P(5)[0], u4.P(5)[1] - 2.54), (u4.P(8)[0], u4.P(8)[1] - 2.54), u4.P(8))
    b.v33(u4.P(5)[0], u4.P(5)[1] - 2.54)
    b.Cv("C9", "100n", 317.5, 45.72, note="LSM6DSL VDD decoupling")
    b.v33(317.5, 45.72)
    b.gnd(317.5, 53.34)
    b.Cv("C10", "100n", 332.74, 45.72, note="LSM6DSL VDDIO decoupling")
    b.v33(332.74, 45.72)
    b.gnd(332.74, 53.34)
    b.w(u4.P(6), (u4.P(6)[0], u4.P(6)[1] + 2.54), (u4.P(7)[0], u4.P(7)[1] + 2.54), u4.P(7))
    b.gnd(u4.P(6)[0], u4.P(6)[1] + 2.54)
    b.text(
        "LSM6DSLTR (ST DS11475, LGA-14L) vs core.cpp:1102-1103,1287-1289:\n"
        "  0x0F WHO_AM_I = 0x6A (firmware accepts {0x6A, 0x6C, 0x69})\n"
        "  0x10 CTRL1_XL = 0x40 (104 Hz, +/-2 g; restored in rearm_step)\n"
        "  0x28..0x2D 6-byte accel @ 10 Hz (core.cpp:1924-1927)\n"
        "Tilt limits: warn > 5 deg, stop > 8 deg.",
        213.36,
        121.92,
    )

    # Optional DN4 waist USB passthrough (J4, DNP — 99-rwc.rules *-usb-0:*.4:1.0)
    j4 = b.U(
        "J04M",
        "J4",
        317.5,
        223.52,
        value="GH1.25-4P_DN4",
        f="a",
        dnp=True,
        note="DNP optional waist DN4 USB passthrough (core-board-h DN4 -> rwc-cam-waist; MP=GND)",
    )
    b.v5(*j4.P(1), 90)
    b.stub_lab(j4, 2, "WAIST_USB_DN", 10.16)
    b.stub_lab(j4, 3, "WAIST_USB_DP", 10.16)
    b.stub_lab(j4, 4, "WAIST_USB_GND", 10.16)
    b.gnd(*j4.P("MP"))
    b.Rv(
        "R1",
        "0R",
        264.16,
        226.06,
        dnp=True,
        note="DNP star tie: populate only if DN4 USB device shares board GND; 1R||100n on core",
    )
    b.lab("WAIST_USB_GND", 264.16, 226.06, "U")
    b.gnd(264.16, 233.68)
    b.text(
        "DN4 USB passthrough (J4, DNP):\n"
        "  No standard USB device in base-h1a.json.\n"
        "  Reserved for future waist sensor/LiDAR\n"
        "  (shares waist 1.2 A 5 V eFuse).\n"
        "  Verify ID_PATH via deploy/probe-usb.sh.",
        213.36,
        259.08,
    )

    # Guard board (W54): 5 V and the waist I2C, pin for pin to guard-board J1
    j5 = b.U(
        "J07M",
        "J5",
        317.5,
        309.88,
        value="GH1.25-7P_W54",
        f="a",
        note="W54 (120 mm) to guard-board J1, pin for pin",
    )
    x5 = j5.P(1)[0] - 5.08
    b.w(j5.P(1), (x5, j5.P(1)[1]))
    b.w(j5.P(2), (x5, j5.P(2)[1]), (x5, j5.P(1)[1]))
    b.v5(x5, j5.P(1)[1])
    b.w(j5.P(3), (x5, j5.P(3)[1]), (x5, j5.P(4)[1]))
    b.w(j5.P(4), (x5, j5.P(4)[1]))
    b.gnd(x5, j5.P(4)[1], 270)
    b.stub_lab(j5, 5, "I2C_SDA", 15.24)
    b.stub_lab(j5, 6, "I2C_SCL", 15.24)
    b.w(j5.P(7), (x5, j5.P(7)[1]))
    b.gnd(x5, j5.P(7)[1], 270)
    b.gnd(*j5.P("MP"))
    b.text(
        "Guard board (J5, W54): range, edge and bumper sensing.\n"
        "  I2C 0x30, next to the IMU at 0x6A; no pull-ups here.\n"
        "  7 pins on purpose: the 3.3 V collar cable W56 has 6 and must not fit.\n"
        "  5 V: 0.60 A typical, 0.93 A maximum of the 800/1100 mA budget.\n"
        "  The waist eFuse trips at 1.20 A or more and then cuts\n"
        "  this board too: the guard firmware must stagger ranging.",
        213.36,
        335.28,
    )

    # 4: 4x Parallel Omni-Wheel Servo Ports (W51/W52) + Holes + TPs
    b.block(391.16, 15.24, 578.76, 368.3, "4  4x Parallel Wheel Servos (W51/W52), A12 & TPs")
    for ref, val, y, note in (
        ("J2A", "PH2.0-3P_S11_FR", 55.88, "W51 front-right w1_fr (ST3215 ID 11, wheel mode, 420 mm)"),
        ("J2B", "PH2.0-3P_S12_FL", 101.6, "W51 front-left w2_fl (ST3215 ID 12, wheel mode, 420 mm)"),
        ("J3A", "PH2.0-3P_S13_RL", 147.32, "W52 rear-left w3_rl (ST3215 ID 13, wheel mode, 470 mm)"),
        ("J3B", "PH2.0-3P_S14_RR", 193.04, "W52 rear-right w4_rr (ST3215 ID 14, wheel mode, 470 mm)"),
    ):
        j = b.U("J03", ref, 495.3, y, value=val, f="a", note=note)
        b.gnd(*j.P(1), 90)
        b.v12(*j.P(2), 90)
        b.stub_lab(j, 3, "BUS_SERVO", 12.7)
        b.text(note.split("(")[0].strip() + "\n" + "(" + note.split("(")[1], 510.54, y - 5.08)

    b.text(
        "Star-parallel topology (NOT daisy-chained, bom.md #57).\n"
        "All 4 ports share single waist BUS_SERVO (1 Mbps TTL,\n"
        "core UART1 Bus A; NOT RS485 A/B). Verify ST3215 pin 1/3!\n"
        "Check 420/470 mm 4-branch stub reflections on first bring-up.",
        401.32,
        223.52,
    )

    for i, ref in enumerate(("H1", "H2", "H3", "H4")):
        hm = b.U(
            "HOLE",
            ref,
            408.94 + i * 33.02,
            274.32,
            value="M3_A12",
            f="r",
            in_bom=False,
            note="A12 M3x6 into bay insert A12i (exact pitch from CAD before layout)",
        )
        b.nc(hm, 1)

    for i, (ref, net, is_rail) in enumerate(
        (
            ("TP1", "+12V", True),
            ("TP2", "+5V", True),
            ("TP3", "+3V3", True),
            ("TP4", "BUS_SERVO", False),
            ("TP5", "ID_1W", False),
            ("TP6", "GND", True),
        )
    ):
        b.tp(ref, net, 408.94 + i * 25.4, 314.96, is_rail=is_rail)


def renumber_power(sh):
    n = 0
    for s in sh.symbols:
        if s.base_ref.startswith("#"):
            n += 1
            s.ref = "%s%04d" % ("#FLG" if s.lib.name == "PWR_FLAG" else "#PWR", n)
            s.fields["Reference"].value = s.ref


def write_project():
    pro = {
        "board": {
            "design_settings": {
                "defaults": {},
                "diff_pair_dimensions": [],
                "drc_exclusions": [],
                "rules": {},
                "track_widths": [],
                "via_dimensions": [],
            }
        },
        "boards": [],
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": PROJECT + ".kicad_pro", "version": 1},
        "net_settings": {"classes": [], "meta": {"version": 0}},
        "pcbnew": {"page_layout_descr_file": ""},
        "sheets": [],
        "text_variables": {},
    }
    with open(os.path.join(OUT, PROJECT + ".kicad_pro"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(pro, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(OUT, "sym-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write(
            '(sym_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")'
            '(uri "${KIPRJMOD}/lib/%s.kicad_sym")(options "")'
            '(descr "RWC-H1A Base Board A symbols (0 TBD-PINOUT; KiCad 10 ERC verified)"))\n)\n' % (SYM_LIB_NAME, SYM_LIB_NAME)
        )


def write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def main():
    lib_syms = build_lib.build(SYM_LIB_PATH, CORE_BOARD_DIR)
    _CACHE.clear()
    pr = Project(PROJECT, DATE, REV, COMPANY)
    root = Sheet(
        pr,
        PROJECT + ".kicad_sch",
        TITLE,
        "A2",
        {
            1: BANNER,
            2: "Waist H-port + 4x parallel ST3215 wheel servos (S11-S14) + I2C IMU 0x6A + DS28E07",
        },
    )
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid
    build_sheet(root)
    renumber_power(root)
    with open(os.path.join(OUT, root.file), "w", encoding="utf-8", newline="\n") as f:
        f.write(root.to_text())
    probs = lint(root)
    print("sheet %-26s lint=%d" % (root.file, len(probs)))
    for p in probs:
        print("  LINT: " + p)
    write_project()
    exp = os.path.join(OUT, "exports")
    os.makedirs(exp, exist_ok=True)
    draw_svg.write_block_diagram(os.path.join(exp, "block-diagram.svg"), BANNER)
    import verify_sch  # noqa: E402

    data = verify_sch.flatten_project(OUT)
    pr_, nr_, br_ = verify_sch.build_export_tables(data)
    write_csv(
        os.path.join(exp, "pinout.csv"),
        ["ref", "value", "lib_id", "sheet_path", "pin_num", "pin_name", "pin_type", "net", "pin_verified", "footprint"],
        pr_,
    )
    write_csv(os.path.join(exp, "netlist-draft.csv"), ["net", "pin_count", "pins"], nr_)
    write_csv(
        os.path.join(exp, "bom-draft.csv"),
        ["status", "qty", "designators", "value", "lib_id", "footprint", "pin_verified", "description", "notes"],
        br_,
    )
    print(
        "built lib_syms=%d pinout=%d netlist=%d bom_lines=%d total_lint=%d"
        % (len(lib_syms), len(pr_), len(nr_), len(br_), len(probs))
    )
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
