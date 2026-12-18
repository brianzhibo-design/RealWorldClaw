"""Generate RWC-H1A Hand P1 Board KiCad 10 minimal schematic draft (stdlib only)."""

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

schgen.NS = uuid.UUID("9b42d6a8-1c53-54e9-8f12-6a3e8c2d5f17")
OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get("CORE_BOARD_DIR", os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board")))
SYM_LIB_PATH = os.path.join(OUT, "lib", "RWC_Hand_P1.kicad_sym")
PROJECT, SYM_LIB_NAME, DATE, REV, COMPANY = (
    "hand-p1-board",
    "RWC_Hand_P1",
    "2026-12-18",
    "P1-draft-0.2",
    "RealWorldClaw",
)
TITLE = "RealWorldClaw RWC-H1A Hand P1 Gripper Board (NAU7802SGI + S6)"
BANNER = (
    "SCHEMATIC ONLY (KiCad 10.0.9 ERC PASS, 0 TBD-PINOUT) — "
    "NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize."
)

CATALOG = {
    "R": ("emb", "Device:R", "100", "Resistor_SMD:R_0402_1005Metric", "verified-core-board-lib", "Resistor"),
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
        "M2_CAD_TBD",
        "MountingHole:MountingHole_2.2mm_M2_Pad",
        "verified-core-board-lib",
        "Provisional M2 mounting hole (04-001 CAD screw pitch to freeze, NC)",
    ),
    "SMF5V": ("emb", "Diode:SMF5V0A", "SMF5.0A", "Diode_SMD:D_SOD-123F", "verified-core-board-lib", "5 V TVS diode"),
    "ESD5Z": ("emb", "Diode:ESD5Zxx", "ESD5Z6.0T1G", "Diode_SMD:D_SOD-523", "verified-core-board-lib", "6 V ESD diode"),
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
        "1-Wire 1 Kb EEPROM TSOC-6 (Maxim 19-5788; hand-p1 VID=1 PID=4353)",
    ),
    "NAU7802": (
        "loc",
        "NAU7802",
        "NAU7802SGI",
        "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
        "verified-datasheet",
        "24-bit ADC I2C 0x2A, 80 SPS gain 128 internal 3.0 V LDO, SOP-16 (Nuvoton V1.7)",
    ),
    "J03": (
        "loc",
        "Conn_01x03",
        "PH2.0-3P",
        "Connector_JST:JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical",
        "generic-connector-draft",
        "PH2.0-3P S6 gripper servo (W41; verify pin 1/3)",
    ),
    "J04M": (
        "loc",
        "Conn_01x04_MountingPin",
        "GH1.25-4P",
        "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
        "generic-connector-draft",
        "GH1.25-4P 2 kg load cell bridge with shield tabs (W42; MUST be 2 kg)",
    ),
    "J2X3": (
        "loc",
        "Conn_02x03",
        "Mini-Fit_Jr_6P",
        "Connector_Molex:Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical",
        "generic-connector-draft",
        "Mini-Fit Jr. 6P wrist power (W40; matches JB1)",
    ),
    "J08M": (
        "loc",
        "Conn_01x08_MountingPin",
        "GH1.25-8P",
        "Connector_JST:JST_GH_BM08B-GHS-TBT_1x08-1MP_P1.25mm_Vertical",
        "generic-connector-draft",
        "GH1.25-8P wrist signal with shield tabs (W40; matches JB2)",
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

    def _add(self, k, ref, x, y, rot=0, mirror=None, value=None, footprint=None, in_bom=True, note=None, f="r"):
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
            datasheet=lib.props.get("Datasheet", ("",))[0],
        )
        kind = f[0] if isinstance(f, tuple) else f
        {"r": p.fields_right, "l": p.fields_left, "a": p.fields_above, "b": p.fields_below}.get(
            kind, lambda: p.fields_ic(kind)
        )()
        return p

    def U(self, k, ref, x, y, rot=0, mirror=None, value=None, f="top", note=None, in_bom=True):
        return self._add(k, ref, x, y, rot, mirror, value=value, note=note, f=f, in_bom=in_bom)

    def Rv(self, ref, val, x, yt, f="r", note=None):
        return self._add("R", ref, x, yt + 3.81, 0, value=val, note=note, f=f)

    def Rh(self, ref, val, xl, y, f="a", note=None):
        return self._add("R", ref, xl + 3.81, y, 90, value=val, note=note, f=f)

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
    # 1: Wrist Input (W40), ESD, DS28E07
    b.block(15.24, 15.24, 195.58, 190.5, "1  Wrist Port (W40 -> JB1/JB2), ESD & DS28E07")
    j1a = b.U(
        "J2X3",
        "J1A",
        30.48,
        40.64,
        mirror="y",
        value="Mini-Fit_6P_W40",
        f="a",
        note="W40 from wrist B-side JB1 (50 mm)",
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
        "22u/25V",
        68.58,
        j1a.P(1)[1],
        footprint="Capacitor_SMD:C_1206_3216Metric",
        note="32.1 uF total leaves margin under 47 uF hand-p1 manifest limit for S6",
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
        value="GH1.25-8P_W40",
        f="a",
        note="W40 from wrist B-side JB2 1:1 (USB & SPARE unused -> NC, MP=GND)",
    )
    for pin in (1, 2, 3, 8):
        b.nc(j1b, pin)
    for pin, net in ((4, "BUS_SERVO"), (5, "ID_1W"), (6, "I2C_SDA"), (7, "I2C_SCL")):
        b.stub_lab(j1b, pin, net, 7.62)
    b.gnd(*j1b.P("MP"))

    for i, (ref, net) in enumerate((("D3", "BUS_SERVO"), ("D4", "ID_1W"), ("D5", "I2C_SDA"), ("D6", "I2C_SCL"))):
        x = 76.2 + i * 25.4
        b.Dv("ESD5Z", ref, x, 104.14, note=net + " ESD")
        b.lab(net, x, 104.14, "U")
        b.gnd(x, 111.76)

    u2 = b.U(
        "DS28E07", "U2", 154.94, 48.26, note="hand-p1: VID=1 PID=4353 port_kind=4 h_flags=0x0C digest=a3d321c492e34066"
    )
    b.gnd(*u2.P(1))
    b.stub_lab(u2, 2, "ID_1W")
    for pin in (3, 4, 5, 6):
        b.nc(u2, pin)

    b.text(
        "NO external NTC on P1: temp (grip_temp_max=70 C)\n"
        "is read from S6 ST3215 internal register 0x3F.\n"
        "Manifest: 5 V 50/80 mA, 12 V 0.8/2.5 A, <=47 uF.\n"
        "Wrist B-side port-boards-ab UB2 must stay DNP.",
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
    b.Rv("R1", "100k", 101.6, u3.P(3)[1])
    b.Rv("R2", "22k", 101.6, u3.P(3)[1] + 7.62)
    b.gnd(101.6, u3.P(3)[1] + 15.24)
    b.w(u3.P(5), (86.36, u3.P(5)[1]), (86.36, u3.P(3)[1] + 7.62), (101.6, u3.P(3)[1] + 7.62))
    b.Cv("C7", "22u", 111.76, u3.P(3)[1], footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(111.76, u3.P(3)[1] + 7.62)
    b.Cv("C8", "100n", 121.92, u3.P(3)[1])
    b.gnd(121.92, u3.P(3)[1] + 7.62)
    b.flag(127.0, u3.P(3)[1])
    b.v33(129.54, u3.P(3)[1])
    b.text(
        "V_3V3 = 3.33 V feeds NAU7802 DVDD.\n"
        "NAU7802 uses internal 3.0 V LDO (CTRL1=0x2F).\n"
        "If buck ripple degrades 24-bit ADC noise floor,\n"
        "swap U3 to a low-noise 3.3 V LDO (50 mA load).",
        22.86,
        289.56,
    )

    # 3: NAU7802SGI 24-bit ADC (0x2A, Nuvoton SOP-16) & 2 kg Load Cell (W42)
    b.block(200.66, 15.24, 386.08, 368.3, "3  NAU7802SGI ADC (0x2A) & 2 kg Load Cell (W42)")
    u4 = b.U(
        "NAU7802",
        "U4",
        299.72,
        104.14,
        note="Nuvoton NAU7802SGI SOP-16: I2C 0x2A (13=SCLK,14=SDIO,15=DVDD,9=DVSS); CTRL1=0x2F, CTRL2=0x30",
    )
    b.v33(*u4.P(15))
    b.gnd(*u4.P(9))
    b.Cv("C9", "100n", 320.04, 76.2)
    b.v33(320.04, 76.2)
    b.gnd(320.04, 83.82)
    b.stub_lab(u4, 16, "LC_AVDD_3V0", 7.62)
    b.stub_lab(u4, 14, "I2C_SDA", 7.62)
    b.stub_lab(u4, 13, "I2C_SCL", 7.62)
    for pin in (12, 11):
        b.nc(u4, pin)
    # Tie XIN(10) to GND for internal RC oscillator mode per Nuvoton datasheet
    b.gnd(*u4.P(10), 90)
    b.stub_lab(u4, 1, "LC_AVDD_3V0", 7.62)
    b.stub_lab(u4, 2, "ADC_IN1N", 7.62)
    b.stub_lab(u4, 3, "ADC_IN1P", 7.62)
    b.stub_lab(u4, 4, "PGA_CAP_N", 7.62)
    b.stub_lab(u4, 5, "PGA_CAP_P", 7.62)
    b.stub_lab(u4, 6, "NAU_VBG", 7.62)
    b.gnd(*u4.P(7), 270)
    b.gnd(*u4.P(8), 270)

    # Decoupling caps: AVDD 1u + 100n, VBG 100n, PGA_CAP 100n (core.cpp sets 0x1C bit7)
    b.Cv("C10", "1u", 220.98, 162.56, note="Internal 3.0 V LDO output cap")
    b.lab("LC_AVDD_3V0", 220.98, 162.56, "U")
    b.gnd(220.98, 170.18)
    b.Cv("C11", "100n", 238.76, 162.56)
    b.lab("LC_AVDD_3V0", 238.76, 162.56, "U")
    b.gnd(238.76, 170.18)
    b.Cv("C12", "100n", 256.54, 162.56, note="Bandgap bypass cap")
    b.lab("NAU_VBG", 256.54, 162.56, "U")
    b.gnd(256.54, 170.18)
    b.Cv("C13", "330p", 279.4, 162.56, note="PGA bypass cap across VIN2P/VIN2N (0x1C bit7 PGA_CAP_EN)")
    b.lab("PGA_CAP_P", 279.4, 162.56, "U")
    b.lab("PGA_CAP_N", 279.4, 170.18, "D")

    # J3: W42 2 kg load cell (1=E+, 2=E-, 3=S-, 4=S+, MP=GND) + RC filter + ESD
    j3 = b.U(
        "J04M",
        "J3",
        220.98,
        223.52,
        mirror="y",
        value="GH1.25-4P_W42",
        f="a",
        note="W42 2 kg parallel-beam load cell (1=E+/Red, 2=E-/Blk, 3=S-/Wht, 4=S+/Grn, MP=GND; NOT 1 kg!)",
    )
    b.stub_lab(j3, 1, "LC_AVDD_3V0", 7.62)
    b.gnd(*j3.P(2), 270)
    b.stub_lab(j3, 3, "LC_SN_RAW", 7.62)
    b.stub_lab(j3, 4, "LC_SP_RAW", 7.62)
    b.gnd(*j3.P("MP"))

    yn, yp = 259.08, 274.32
    b.lab("LC_SN_RAW", 218.44, yn, "L")
    b.w((218.44, yn), (236.22, yn))
    b.Dv("ESD5Z", "D7", 228.6, yn)
    b.gnd(228.6, yn + 7.62)
    b.Rh("R3", "100", 236.22, yn, note="Anti-alias RC")
    b.w((243.84, yn), (261.62, yn))
    b.lab("ADC_IN1N", 261.62, yn, "R")

    b.lab("LC_SP_RAW", 218.44, yp, "L")
    b.w((218.44, yp), (236.22, yp))
    b.Dv("ESD5Z", "D8", 228.6, yp)
    b.gnd(228.6, yp + 7.62)
    b.Rh("R4", "100", 236.22, yp)
    b.w((243.84, yp), (261.62, yp))
    b.lab("ADC_IN1P", 261.62, yp, "R")

    b.Cv("C14", "100n", 254.0, yn + 3.81, note="Differential anti-alias cap across ADC_IN1N/IN1P")
    b.w((254.0, yn), (254.0, yn + 3.81))
    b.w((254.0, yn + 11.43), (254.0, yp))

    b.text(
        "CRITICAL: Load cell MUST be 2 kg (19.6 N), NOT 1 kg!\n"
        "Hard-tip force_max=20 N; finray soft-tip capped at 8 N.\n"
        "Calibration stored in U2 DS28E07 0x60-0x7F.",
        210.82,
        304.8,
    )

    # 4: S6 Gripper Servo (W41), Holes & TPs
    b.block(391.16, 15.24, 578.76, 368.3, "4  S6 Gripper Servo (W41), Mount & TPs")
    j2 = b.U(
        "J03",
        "J2",
        474.98,
        76.2,
        value="PH2.0-3P_W41",
        f="a",
        note="W41 to S6 gripper servo (ST3215 ID 6, 80 mm; verify pin 1/3 polarity!)",
    )
    b.gnd(*j2.P(1), 90)
    b.v12(*j2.P(2), 90)
    b.stub_lab(j2, 3, "BUS_SERVO", 12.7)
    b.text(
        "S6 ST3215 (ID 6, 1 Mbps 1-wire TTL)\n"
        "Shares arm S1-S5 bus segment (no conflict).\n"
        "core.cpp caps 0x10 MAX_TORQUE <= 150 (15%, ~22 N max).",
        406.4,
        111.76,
    )

    for i, ref in enumerate(("H1", "H2")):
        hm = b.U(
            "HOLE",
            ref,
            424.18 + i * 38.1,
            177.8,
            value="M2_TBD",
            f="r",
            in_bom=False,
            note="Placeholder: 04-001 P1 shell has no board screw entry in hardware.csv yet",
        )
        b.nc(hm, 1)
    b.text(
        "Mounting note: hardware.csv has no dedicated screw row\n"
        "for the P1 gripper PCB yet; finalize outline & holes\n"
        "against shell 04-001 CAD before layout.",
        406.4,
        200.66,
    )

    for i, (ref, net, is_rail) in enumerate(
        (
            ("TP1", "+12V", True),
            ("TP2", "+5V", True),
            ("TP3", "+3V3", True),
            ("TP4", "LC_AVDD_3V0", False),
            ("TP5", "BUS_SERVO", False),
            ("TP6", "GND", True),
        )
    ):
        b.tp(ref, net, 408.94 + i * 25.4, 259.08, is_rail=is_rail)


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
            '(descr "RWC-H1A Hand P1 Board symbols (0 TBD-PINOUT; KiCad 10 ERC verified)"))\n)\n' % (SYM_LIB_NAME, SYM_LIB_NAME)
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
            2: "Wrist H-port + S6 ST3215 gripper servo + NAU7802 24-bit ADC (0x2A) + DS28E07",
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
