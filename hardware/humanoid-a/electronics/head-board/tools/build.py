"""Generate RWC-H1A Head Board KiCad 10 schematic (0 TBD-PINOUT, ERC-ready; stdlib only).

Run:
    python3 -B tools/build.py

Outputs:
    lib/RWC_Head_H.kicad_sym
    sym-lib-table
    head-board.kicad_pro
    head-board.kicad_sch        single page (A2): 594 x 420 mm
    exports/{pinout.csv,netlist-draft.csv,bom-draft.csv,block-diagram.svg}
"""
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

schgen.NS = uuid.UUID("8d54f1c9-2a73-5e84-b106-4c9e2a7f5b13")

OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get(
    "CORE_BOARD_DIR",
    os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board")),
)
SYM_LIB_PATH = os.path.join(OUT, "lib", "RWC_Head_H.kicad_sym")

PROJECT = "head-board"
SYM_LIB_NAME = "RWC_Head_H"
DATE = "2026-12-18"
REV = "HD-draft-0.2"
COMPANY = "RealWorldClaw"
TITLE = "RealWorldClaw RWC-H1A Head Board (50x40 mm, F30)"
BANNER = (
    "SCHEMATIC ONLY (KiCad 10.0.9 ERC PASS, 0 TBD-PINOUT) — "
    "NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize."
)

HEAD = 1.9
NOTE = 1.27

CATALOG = {
    "R": ("emb", "Device:R", "10k", "Resistor_SMD:R_0402_1005Metric",
          "verified-core-board-lib", "Resistor"),
    "C": ("emb", "Device:C", "100n", "Capacitor_SMD:C_0402_1005Metric",
          "verified-core-board-lib", "Capacitor"),
    "L": ("emb", "Device:L", "2.2uH", "Inductor_SMD:L_1008_2520Metric",
          "verified-core-board-lib", "Power inductor for 3.3 V buck"),
    "TP": ("emb", "Connector:TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm",
           "verified-core-board-lib", "Test pad"),
    "HOLE": ("emb", "Mechanical:MountingHole_Pad", "M2.5_F30", "MountingHole:MountingHole_2.7mm_M2.5_Pad",
             "verified-core-board-lib", "F30 mounting hole (M2.5x6 PA, pitch from CAD, NC)"),
    "SMF5V": ("emb", "Diode:SMF5V0A", "SMF5.0A", "Diode_SMD:D_SOD-123F",
              "verified-core-board-lib", "5 V TVS diode"),
    "ESD5Z": ("emb", "Diode:ESD5Zxx", "ESD5Z6.0T1G", "Diode_SMD:D_SOD-523",
              "verified-core-board-lib", "Unidirectional 6 V ESD diode (verify 14 V fault requirement)"),
    "TPD4E": ("emb", "Power_Protection:TPD4E05U06DQA", "TPD4E05U06DQAR",
              "Package_SON:USON-10_2.5x1.0mm_P0.5mm", "verified-core-board-lib",
              "4-ch 0.5 pF ESD array (USB D+/D- + I2C SDA/SCL)"),
    "USBLC6": ("emb", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6",
               "Package_TO_SOT_SMD:SOT-23-6", "verified-core-board-lib",
               "USB 2.0 ESD protection array"),
    "TLV62569": ("emb", "Regulator_Switching:TLV62569DBV", "TLV62569DBVR",
                 "Package_TO_SOT_SMD:SOT-23-5", "verified-core-board-lib",
                 "5 V to 3.33 V 2 A synchronous buck regulator"),
    # Project-local symbols (lib/RWC_Head_H.kicad_sym) — 0 TBD-PINOUT
    "SMF15": ("loc", "SMF15A", "SMF15A", "Diode_SMD:D_SOD-123F",
              "verified-datasheet", "15 V unidirectional TVS diode (Vishay Doc 85881, VRWM=15 V, VC=24.4 V)"),
    "DS28E07": ("loc", "DS28E07", "DS28E07P+", "Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm",
                "verified-datasheet", "1-Wire 1 Kb EEPROM TSOC-6 (Maxim 19-5788; head-h1a VID=1 PID=4097)"),
    "USB2514B": ("loc", "USB2514B", "USB2514B-AEZC",
                 "Package_DFN_QFN:QFN-36-1EP_6x6mm_P0.5mm_EP3.7x3.7mm",
                 "verified-datasheet", "4-port USB 2.0 hub, 36-pin SQFN (Microchip DS00001692C; not in main BOM)"),
    "XTAL24": ("loc", "Crystal_24MHz_GND24", "ABM8-24.000MHZ-B2-T",
               "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
               "verified-datasheet", "24 MHz +/-20 ppm CL=18 pF 3225 crystal (Abracon)"),
    "J02": ("loc", "Conn_01x02", "PH2.0-2P",
            "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical",
            "generic-connector-draft", "PH2.0-2P optional speaker pass-through (W25)"),
    "J03": ("loc", "Conn_01x03", "PH2.0-3P",
            "Connector_JST:JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical",
            "generic-connector-draft", "PH2.0-3P neck servo connector (W21 S7/S8; verify pin 1/3)"),
    "J03M": ("loc", "Conn_01x03_MountingPin", "GH1.25-3P",
             "Connector_JST:JST_GH_BM03B-GHS-TBT_1x03-1MP_P1.25mm_Vertical",
             "generic-connector-draft", "GH1.25-3P connector with shield tabs (DNP legacy W26 LED)"),
    "J04M": ("loc", "Conn_01x04_MountingPin", "GH1.25-4P",
             "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
             "generic-connector-draft", "GH1.25-4P USB / spare I2C connector with shield tabs"),
    "J2X3": ("loc", "Conn_02x03", "Mini-Fit_Jr_6P",
             "Connector_Molex:Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical",
             "generic-connector-draft", "Mini-Fit Jr. 6P neck power connector (W20; matches JB1)"),
    "J08M": ("loc", "Conn_01x08_MountingPin", "GH1.25-8P",
             "Connector_JST:JST_GH_BM08B-GHS-TBT_1x08-1MP_P1.25mm_Vertical",
             "generic-connector-draft", "GH1.25-8P neck signal connector with shield tabs (W20; matches JB2)"),
}

_LIB_CACHE = {}


def get_lib(key):
    if key not in _LIB_CACHE:
        src, sym_id, *_ = CATALOG[key]
        if src == "emb":
            _LIB_CACHE[key] = load_from_embedded(CORE_BOARD_DIR, sym_id)
        else:
            _LIB_CACHE[key] = load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, sym_id)
    return _LIB_CACHE[key]


def get_power(name):
    k = "PWR:" + name
    if k not in _LIB_CACHE:
        if name == "+12V":
            _LIB_CACHE[k] = load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, "+12V")
        else:
            _LIB_CACHE[k] = load_from_embedded(CORE_BOARD_DIR, "power:" + name)
    return _LIB_CACHE[k]


class SB:
    def __init__(self, sheet):
        self.s = sheet

    def _add(self, key, ref, x, y, rot=0, mirror=None, value=None, footprint=None,
             in_bom=True, on_board=True, dnp=False, note=None, f="r"):
        _, _, dval, dfp, pv, desc = CATALOG[key]
        lib = get_lib(key)
        ds = lib.props.get("Datasheet", ("",))[0]
        props = {"Pin_Verified": pv, "Description": desc}
        if note:
            props["Notes"] = note
        p = self.s.add(
            lib, ref, value if value is not None else dval, x, y, rot, mirror,
            footprint=footprint if footprint is not None else dfp,
            props=props, in_bom=in_bom, on_board=on_board, dnp=dnp, datasheet=ds,
        )
        kind = f[0] if isinstance(f, tuple) else f
        arg = f[1] if isinstance(f, tuple) else 0.0
        {"r": p.fields_right, "l": p.fields_left, "a": p.fields_above, "b": p.fields_below}.get(
            kind, lambda **kw: p.fields_ic(kind, **kw)
        )(**({"dy": arg} if kind in ("r", "l") else {"dx": arg}))
        return p

    def U(self, key, ref, x, y, rot=0, mirror=None, value=None, f="top", note=None,
          in_bom=True, on_board=True, dnp=False, footprint=None):
        return self._add(key, ref, x, y, rot, mirror, value=value, footprint=footprint,
                         note=note, f=f, in_bom=in_bom, on_board=on_board, dnp=dnp)

    def Rv(self, ref, val, x, ytop, f="r", note=None, dnp=False):
        return self._add("R", ref, x, ytop + 3.81, 0, value=val, note=note, f=f, dnp=dnp)

    def Cv(self, ref, val, x, ytop, f="r", note=None, dnp=False, footprint=None):
        return self._add("C", ref, x, ytop + 3.81, 0, value=val, footprint=footprint,
                         note=note, f=f, dnp=dnp)

    def Dv(self, key, ref, x, ytop, f="r", note=None):
        return self._add(key, ref, x, ytop + 3.81, 270, note=note, f=f)

    def pwr(self, name, x, y, rot=0):
        return self.s.power(get_power(name), x, y, rot, True)

    def v12(self, x, y, rot=0):
        return self.pwr("+12V", x, y, rot)

    def v5(self, x, y, rot=0):
        return self.pwr("+5V", x, y, rot)

    def v33(self, x, y, rot=0):
        return self.pwr("+3V3", x, y, rot)

    def gnd(self, x, y, rot=0):
        return self.pwr("GND", x, y, rot)

    def flag(self, x, y):
        return self.pwr("PWR_FLAG", x, y, 0)

    def w(self, *pts):
        self.s.wire(*pts)

    def lab(self, name, x, y, d="R"):
        self.s.label(name, x, y, {"R": 0, "L": 180, "U": 90, "D": 270}[d])

    def stub_lab(self, sym, pin, name, length=5.08):
        x, y = sym.P(pin)
        dx, dy = sym.out(pin)
        ex, ey = round(x + dx * length, 4), round(y + dy * length, 4)
        self.w((x, y), (ex, ey))
        self.lab(name, ex, ey, {(1, 0): "R", (-1, 0): "L", (0, -1): "U", (0, 1): "D"}[(dx, dy)])

    def nc(self, sym, pin):
        self.s.nc_pin(sym, pin)

    def text(self, s, x, y, size=NOTE, just="left top", bold=False):
        for i, line in enumerate(s.split("\n")):
            self.s.text(line, x, y + i * 2.0 * size, size, just, bold)

    def block(self, x0, y0, x1, y1, title):
        self.s.rect(x0, y0, x1, y1, True)
        self.s.text(title, x0 + 1.27, y0 + 1.27, HEAD, "left top", True)

    def tp(self, ref, net, x, y, is_rail=False):
        self.U("TP", ref, x, y, value=net, f="a", in_bom=False)
        self.w((x, y), (x, y + 3.81))
        if is_rail:
            self.pwr(net, x, y + 3.81, rot=0 if net == "GND" else 180)
        else:
            self.lab(net, x, y + 3.81, "D")


def _usb_port(b, u_ref, j_ref, j_val, x_esd, y_mid, dp_net, dn_net, note):
    """Place a USBLC6-2SC6 + GH1.25-4P+MP downstream USB 2.0 port (1=+5V,2=D-,3=D+,4=GND,MP=GND)."""
    ue = b.U("USBLC6", u_ref, x_esd, y_mid, f="bottom", note=j_ref + " USB ESD")
    b.stub_lab(ue, 1, dn_net, 5.08)
    b.stub_lab(ue, 3, dp_net, 5.08)
    b.gnd(*ue.P(2))
    b.v5(*ue.P(5))
    j = b.U("J04M", j_ref, x_esd + 35.56, y_mid, value=j_val, f="a", note=note)
    b.v5(*j.P(1), rot=90)
    b.w(ue.P(6), (ue.P(6)[0] + 5.08, ue.P(6)[1]), (ue.P(6)[0] + 5.08, j.P(2)[1]), j.P(2))
    b.w(ue.P(4), (ue.P(4)[0] + 7.62, ue.P(4)[1]), (ue.P(4)[0] + 7.62, j.P(3)[1]), j.P(3))
    b.gnd(*j.P(4), rot=90)
    b.gnd(*j.P("MP"))
    return ue, j


def build_head_board(sh):
    b = SB(sh)

    # ============== BLOCK 1: Neck Input (W20), ESD & DS28E07P+ =============
    b.block(15.24, 15.24, 195.58, 190.5, "1  Neck Port (W20 -> JB1/JB2), ESD & DS28E07P+")
    j1a = b.U("J2X3", "J1A", 30.48, 40.64, mirror="y", value="Mini-Fit_6P_W20", f="a",
              note="W20 from neck B-side JB1 (2x16 AWG 12V, 1x20 AWG 5V, 3x16 AWG GND)")
    for pin in (1, 2):
        px, py = j1a.P(pin)
        b.w((px, py), (px + 7.62, py))
    b.w((j1a.P(1)[0] + 7.62, j1a.P(1)[1]), (j1a.P(2)[0] + 7.62, j1a.P(2)[1]))
    b.w((j1a.P(1)[0] + 7.62, j1a.P(1)[1]), (91.44, j1a.P(1)[1]))
    b.v12(48.26, j1a.P(1)[1])
    b.flag(50.8, j1a.P(1)[1])
    b.Dv("SMF15", "D1", 55.88, j1a.P(1)[1], f="r")
    b.gnd(55.88, j1a.P(1)[1] + 7.62)
    b.Cv("C1", "47u/25V", 68.58, j1a.P(1)[1], f="r",
         footprint="Capacitor_SMD:CP_Elec_6.3x5.4",
         note="Bulk cap; 57.1 uF total leaves margin under 100 uF head-h1a manifest limit for S7/S8")
    b.gnd(68.58, j1a.P(1)[1] + 7.62)
    b.Cv("C2", "10u/25V", 81.28, j1a.P(1)[1], f="r", footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(81.28, j1a.P(1)[1] + 7.62)
    b.Cv("C3", "100n", 91.44, j1a.P(1)[1], f="r")
    b.gnd(91.44, j1a.P(1)[1] + 7.62)

    # +5V rail terminates cleanly at C5 x=83.82 (zero stub)
    y5 = 60.96
    b.w(j1a.P(3), (48.26, j1a.P(3)[1]), (48.26, y5), (83.82, y5))
    b.v5(50.8, y5)
    b.flag(53.34, y5)
    b.Dv("SMF5V", "D2", 58.42, y5, f="r")
    b.gnd(58.42, y5 + 7.62)
    b.Cv("C4", "10u", 71.12, y5, f="r", footprint="Capacitor_SMD:C_0603_1608Metric")
    b.gnd(71.12, y5 + 7.62)
    b.Cv("C5", "100n", 83.82, y5, f="r")
    b.gnd(83.82, y5 + 7.62)

    for pin in (4, 5, 6):
        px, py = j1a.P(pin)
        b.w((px, py), (px + 7.62, py))
    b.w((j1a.P(4)[0] + 7.62, j1a.P(4)[1]), (j1a.P(6)[0] + 7.62, j1a.P(6)[1]))
    b.gnd(j1a.P(6)[0] + 7.62, j1a.P(6)[1])
    b.w((j1a.P(6)[0] + 7.62, j1a.P(6)[1]), (j1a.P(6)[0] + 10.16, j1a.P(6)[1]))
    b.flag(j1a.P(6)[0] + 10.16, j1a.P(6)[1])

    j1b = b.U("J08M", "J1B", 30.48, 104.14, mirror="y", value="GH1.25-8P_W20", f="a",
              note="W20 from neck B-side JB2 1:1 (pin 8 SPARE NC, MP=GND)")
    for pin, net in (
        (1, "USB_UP_DP_IN"), (2, "USB_UP_DN_IN"), (3, "USB_GND_IN"),
        (4, "BUS_SERVO"), (5, "ID_1W"), (6, "I2C_SDA"), (7, "I2C_SCL"),
    ):
        b.stub_lab(j1b, pin, net, 7.62)
    b.nc(j1b, 8)
    b.gnd(*j1b.P("MP"))

    # Single-point 0R star tie for upstream USB_GND_IN (1 ohm || 100 nF is on Core Board H)
    b.lab("USB_GND_IN", 25.4, 134.62, "U")
    b.Rv("R1", "0R", 25.4, 134.62, f="r",
         note="Single-point star tie at USB2514B VSS_EP; 1 ohm || 100 nF is on Core Board H")
    b.gnd(25.4, 142.24)

    u1 = b.U("TPD4E", "U1", 104.14, 106.68, f="top", note="Neck port USB + I2C ESD")
    b.stub_lab(u1, 1, "USB_UP_DP_IN", 5.08)
    b.stub_lab(u1, 2, "USB_UP_DN_IN", 5.08)
    b.stub_lab(u1, 4, "I2C_SDA", 5.08)
    b.stub_lab(u1, 5, "I2C_SCL", 5.08)
    b.gnd(*u1.P(3))
    for pin in (6, 7, 9, 10):
        b.nc(u1, pin)

    b.Dv("ESD5Z", "D3", 55.88, 134.62, f="r", note="Neck BUS_SERVO ESD")
    b.lab("BUS_SERVO", 55.88, 134.62, "U")
    b.gnd(55.88, 142.24)
    b.Dv("ESD5Z", "D4", 78.74, 134.62, f="r", note="Neck ID_1W ESD")
    b.lab("ID_1W", 78.74, 134.62, "U")
    b.gnd(78.74, 142.24)

    # U2: DS28E07P+ 1-Wire ID (Maxim 19-5788 TSOC-6: 1=GND, 2=IO, 3-6=NC)
    u2 = b.U("DS28E07", "U2", 154.94, 48.26, f="top",
             note="head-h1a: VID=1 PID=4097 port_kind=1 h_flags=0x06 digest=671028aecb188fac")
    b.gnd(*u2.P(1))
    b.stub_lab(u2, 2, "ID_1W", 5.08)
    for pin in (3, 4, 5, 6):
        b.nc(u2, pin)

    b.text("PCB envelope: 50x40 mm (bom.md F30, 4x M2.5x6 PA).\n"
           "Manifest limits: 5 V 900/1100 mA, 12 V 1500/3000 mA, <=100 uF.\n"
           "Neck B-side port-boards-ab UB2 must stay DNP.\n"
           "2.2 k 1-Wire & I2C pull-ups reside on Core Board H (do not duplicate).",
           20.32, 160.02)

    # ============== BLOCK 2: 5 V -> 3.3 V Buck (TLV62569) ==================
    b.block(15.24, 195.58, 195.58, 368.3, "2  5 V -> 3.3 V Buck (TLV62569) & Power Note")
    u3 = b.U("TLV62569", "U3", 73.66, 241.3, f="top")
    b.v5(40.64, u3.P(4)[1])
    b.w((40.64, u3.P(4)[1]), u3.P(4))
    b.Cv("C6", "4.7u", 48.26, u3.P(4)[1], f="r", footprint="Capacitor_SMD:C_0603_1608Metric")
    b.gnd(48.26, u3.P(4)[1] + 7.62)
    b.w(u3.P(1), (60.96, u3.P(1)[1]), (60.96, u3.P(4)[1]))
    b.gnd(*u3.P(2))
    l1 = b.U("L", "L1", 88.9, u3.P(3)[1], 90, value="2.2uH", f="a")
    b.w(u3.P(3), l1.P(1))
    b.w(l1.P(2), (129.54, u3.P(3)[1]))
    b.Rv("R2", "100k", 101.6, u3.P(3)[1], f="r")
    b.Rv("R3", "22k", 101.6, u3.P(3)[1] + 7.62, f="r")
    b.gnd(101.6, u3.P(3)[1] + 15.24)
    b.w(u3.P(5), (86.36, u3.P(5)[1]), (86.36, u3.P(3)[1] + 7.62), (101.6, u3.P(3)[1] + 7.62))
    b.Cv("C7", "22u", 111.76, u3.P(3)[1], f="r", footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(111.76, u3.P(3)[1] + 7.62)
    b.Cv("C8", "100n", 121.92, u3.P(3)[1], f="r")
    b.gnd(121.92, u3.P(3)[1] + 7.62)
    b.flag(127.0, u3.P(3)[1])
    b.v33(129.54, u3.P(3)[1])

    b.text("V_3V3 = 0.6 V * (1 + 100k / 22k) = 3.33 V, max 2 A\n"
           "(reuses exact core-board-h U2 TLV62569DBVR circuit).\n\n"
           "5 V budget warning (head-h1a: 900 mA typ / 1100 mA peak):\n"
           "  - ESP32-S3-Touch-LCD-2.8 (W24, backlight + Wi-Fi off)\n"
           "  - OV2735 2 MP camera (W23)\n"
           "  - Waveshare USB TO AUDIO + 8 ohm 3 W speaker (J5)\n"
           "  - USB2514B-AEZC hub (~150 mA at 3.3 V -> ~110 mA at 5 V)\n"
           "Peak speaker volume + 100% backlight may approach Core Board H\n"
           "1.2 A neck 5 V eFuse limit; verify current on first article!",
           22.86, 287.02)

    # ============== BLOCK 3: USB2514B-AEZC 4-Port Hub & 24 MHz Crystal =====
    b.block(200.66, 15.24, 386.08, 190.5, "3  USB 2.0 4-Port Hub USB2514B-AEZC & 24 MHz Crystal")
    u4 = b.U("USB2514B", "U4", 279.4, 71.12, f="top",
             note="DN1=OV2735 (99-rwc.rules *.1.1), DN2=LCD-2.8, DN3=USB TO AUDIO, DN4=NC; DS00001692C")
    for pin, net in (
        (31, "USB_UP_DP_IN"), (30, "USB_UP_DN_IN"), (27, "HUB_VBUS_DET"),
        (26, "HUB_RST_N"), (33, "HUB_XI"), (32, "HUB_XO"),
        (35, "HUB_RBIAS"), (28, "HUB_LPWR"), (22, "HUB_NREM1"),
    ):
        b.stub_lab(u4, pin, net, 5.08)
    # CFG_SEL0(24), CFG_SEL1(25), TEST(11) -> GND
    x_cfg = u4.P(24)[0] - 5.08
    for pin in (24, 25, 11):
        b.w(u4.P(pin), (x_cfg, u4.P(pin)[1]))
    b.w((x_cfg, u4.P(24)[1]), (x_cfg, u4.P(11)[1]))
    b.gnd(x_cfg, u4.P(11)[1])
    # All 6 VDD33/VDDA33 pins (15, 23, 5, 10, 29, 36) -> +3V3 rail + decoupling
    y_vdd = u4.P(15)[1] - 2.54
    for pin in (15, 23, 5, 10, 29, 36):
        b.w(u4.P(pin), (u4.P(pin)[0], y_vdd))
    b.w((u4.P(15)[0], y_vdd), (u4.P(36)[0], y_vdd))
    b.v33(u4.P(15)[0], y_vdd)
    b.Cv("C10", "100n", 220.98, 38.1, f="r", note="USB2514B VDD33 decoupling")
    b.v33(220.98, 38.1)
    b.gnd(220.98, 45.72)
    b.Cv("C15", "100n", 233.68, 38.1, f="r", note="USB2514B VDDA33 decoupling")
    b.v33(233.68, 38.1)
    b.gnd(233.68, 45.72)
    b.gnd(*u4.P(37))

    # Downstream 1..3; DN4 & PRTPWR1..4 NC; ~OCS1..4 tied HIGH via R12 10k
    b.stub_lab(u4, 2, "CAM_USB_DP", 7.62)
    b.stub_lab(u4, 1, "CAM_USB_DN", 7.62)
    b.stub_lab(u4, 4, "LCD_USB_DP", 7.62)
    b.stub_lab(u4, 3, "LCD_USB_DN", 7.62)
    b.stub_lab(u4, 7, "AUD_USB_DP", 7.62)
    b.stub_lab(u4, 6, "AUD_USB_DN", 7.62)
    for pin in (9, 8, 12, 16, 18, 20):
        b.nc(u4, pin)
    x_ocs = u4.P(13)[0] + 5.08
    for pin in (13, 17, 19, 21):
        b.w(u4.P(pin), (x_ocs, u4.P(pin)[1]))
    b.w((x_ocs, u4.P(13)[1]), (x_ocs, u4.P(21)[1]))
    b.lab("HUB_OCS_N", x_ocs, u4.P(13)[1], "R")
    b.stub_lab(u4, 14, "HUB_CRFILT", 7.62)
    b.stub_lab(u4, 34, "HUB_PLLFILT", 7.62)

    # Hub passive strip
    b.Rv("R4", "100k", 213.36, 119.38, f="r")
    b.v5(213.36, 119.38)
    b.Rv("R5", "100k", 213.36, 127.0, f="r")
    b.gnd(213.36, 134.62)
    b.lab("HUB_VBUS_DET", 213.36, 127.0, "L")

    b.Rv("R6", "10k", 231.14, 119.38, f="r")
    b.v33(231.14, 119.38)
    b.Cv("C11", "100n", 231.14, 127.0, f="r")
    b.gnd(231.14, 134.62)
    b.lab("HUB_RST_N", 231.14, 127.0, "L")

    b.Rv("R7", "12k", 246.38, 127.0, f="r", note="1% bias resistor per DS00001692C")
    b.lab("HUB_RBIAS", 246.38, 127.0, "U")
    b.gnd(246.38, 134.62)

    b.Rv("R8", "10k", 259.08, 119.38, f="r")
    b.v33(259.08, 119.38)
    b.lab("HUB_LPWR", 259.08, 127.0, "D")

    b.Rv("R9", "10k", 271.78, 127.0, f="r")
    b.lab("HUB_NREM1", 271.78, 127.0, "U")
    b.gnd(271.78, 134.62)

    b.Rv("R12", "10k", 284.48, 119.38, f="r", note="Tie ~OCS1..4 HIGH (external neck eFuse)")
    b.v33(284.48, 119.38)
    b.lab("HUB_OCS_N", 284.48, 127.0, "D")

    b.Cv("C12", "1u", 297.18, 127.0, f="r")
    b.lab("HUB_CRFILT", 297.18, 127.0, "U")
    b.gnd(297.18, 134.62)

    b.Cv("C9", "1u", 309.88, 127.0, f="r")
    b.lab("HUB_PLLFILT", 309.88, 127.0, "U")
    b.gnd(309.88, 134.62)

    # 24 MHz crystal Y1 (Abracon ABM8-24.000MHZ-B2-T, CL=18 pF -> 27 pF C0G load caps)
    y1 = b.U("XTAL24", "Y1", 347.98, 127.0, f="a")
    b.stub_lab(y1, 1, "HUB_XI", 5.08)
    b.stub_lab(y1, 3, "HUB_XO", 5.08)
    b.Cv("C13", "27p", y1.P(1)[0] - 2.54, y1.P(1)[1], f="l", note="NP0/C0G for CL=18 pF (Cstray~4 pF)")
    b.gnd(y1.P(1)[0] - 2.54, y1.P(1)[1] + 7.62)
    b.Cv("C14", "27p", y1.P(3)[0] + 2.54, y1.P(3)[1], f="r", note="NP0/C0G for CL=18 pF (Cstray~4 pF)")
    b.gnd(y1.P(3)[0] + 2.54, y1.P(3)[1] + 7.62)
    b.w(y1.P(2), (y1.P(2)[0], y1.P(2)[1] + 2.54), (y1.P(4)[0], y1.P(4)[1] + 2.54), y1.P(4))
    b.gnd(y1.P(2)[0], y1.P(2)[1] + 2.54)

    b.text("DN1 = OV2735 (mandatory per deploy/99-rwc.rules *-usb-0:*.1.1:1.0).\n"
           "DN2 = ESP32-S3-Touch-LCD-2.8; DN3 = USB TO AUDIO; DN4 = NC.\n"
           "USB2514B-AEZC 36-pin SQFN verified vs DS00001692C; not yet in main BOM.",
           205.74, 162.56)

    # ============== BLOCK 4: External Face Display Reference Note ==========
    b.block(200.66, 195.58, 386.08, 368.3, "4  External Face Display & COTS Audio Reference")
    b.text("NO MCU, ST7789 LCD, or audio codec IC sits on this PCB!\n"
           "Per bom.md (#8, #9), cables.csv (W24), and PR-001 2.1 / 11.2,\n"
           "both are self-contained off-the-shelf USB modules:\n\n"
           "1) Face Display: Waveshare ESP32-S3-Touch-LCD-2.8 (via J4 / W24)\n"
           "   - Connected over USB-C (angled plug) -> TinyUSB CDC-ACM\n"
           "   - USB product: 'RWC Face' -> /dev/rwc-face (deploy/99-rwc.rules)\n"
           "   - Firmware: software/humanoid-a/firmware/head-display/ (v0.2.0)\n"
           "   - On-module ESP32-S3 (16 MB flash, OCT PSRAM, sdkconfig.defaults)\n"
           "   - On-module ST7789 (240x320 native, rotated 320x240, SPI2 40 MHz):\n"
           "       SCLK=GPIO40  MOSI=GPIO45  CS=GPIO42  DC=GPIO41  RST=GPIO39\n"
           "       Backlight(LEDC)=GPIO5   CST328 touch=unused\n"
           "   - Mounted on head inner frame via F28 (4x M2.5, 63x42 mm pitch).\n\n"
           "2) Audio Module: Waveshare USB TO AUDIO (via J5, DN3)\n"
           "   - Onboard dual mics (aligned to left-ear holes via T06 tubes)\n"
           "   - Onboard speaker driver for 8 ohm 3 W Phi40 speaker (F31)\n"
           "   - NOTE: Short USB jumper W25b (J5 -> USB TO AUDIO) is NOT yet\n"
           "     listed in bom/cables.csv; add when freezing head harness!\n\n"
           "3) Neck Servos (via J2 / W21 -> W22):\n"
           "   - S7 = yaw (ID 7, ST3215), S8 = pitch (ID 8, ST3215)\n"
           "   - Single-wire 1 Mbps half-duplex TTL (NOT S6/S7; S6 is P1 gripper!)",
           210.82, 213.36)

    # ============== BLOCK 5: Downstream USB Ports (J3, J4, J5) =============
    b.block(391.16, 15.24, 578.76, 190.5, "5  Downstream USB 2.0 Ports (J3/J4/J5 + USBLC6)")
    _usb_port(b, "U5", "J3", "GH1.25-4P_W23", 441.96, 48.26, "CAM_USB_DP", "CAM_USB_DN",
              "W23 head OV2735 camera (DN1 -> /dev/rwc-cam-head; 1=+5V,2=D-,3=D+,4=GND,MP=GND)")
    _usb_port(b, "U6", "J4", "GH1.25-4P_W24", 441.96, 99.06, "LCD_USB_DP", "LCD_USB_DN",
              "W24 ESP32-S3-Touch-LCD-2.8 (DN2 -> /dev/rwc-face; 1=+5V,2=D-,3=D+,4=GND,MP=GND)")
    _usb_port(b, "U7", "J5", "GH1.25-4P_AUD", 441.96, 149.86, "AUD_USB_DP", "AUD_USB_DN",
              "Internal USB to Waveshare USB TO AUDIO (DN3; W25b missing from cables.csv!)")
    b.text("DN1: OV2735\n(/dev/rwc-cam-head)\n1:+5V 2:D- 3:D+ 4:GND", 500.38, 40.64)
    b.text("DN2: LCD-2.8\n(/dev/rwc-face)\nW24 -> angled USB-C", 500.38, 91.44)
    b.text("DN3: USB TO AUDIO\n(UAC dual-mic + spk)\nAdd W25b to cables.csv", 500.38, 142.24)

    # ============== BLOCK 6: Servo (J2), W25, W26, Spare I2C, Holes, TPs ===
    b.block(391.16, 195.58, 578.76, 368.3, "6  Neck Servos (W21), Audio/LED, I2C & F30 Holes")
    # J2: W21 S7 yaw -> W22 S8 pitch
    j2 = b.U("J03", "J2", 424.18, 226.06, mirror="y", value="PH2.0-3P_W21", f="a",
             note="W21 to S7 yaw (ID 7) -> W22 S8 pitch (ID 8). Verify pin 1(GND)/3(BUS) vs ST3215!")
    b.gnd(*j2.P(1), rot=270)
    b.v12(*j2.P(2), rot=270)
    b.stub_lab(j2, 3, "BUS_SERVO", 7.62)

    # J6B <-> J6: optional DNP speaker pass-through for W25 (8 ohm 3 W)
    j6b = b.U("J02", "J6B", 495.3, 226.06, mirror="y", value="PH2.0-2P_AUD_IN", f="a", dnp=True,
              note="DNP optional pass-through from Waveshare USB TO AUDIO speaker output")
    j6 = b.U("J02", "J6", 548.64, 226.06, value="PH2.0-2P_W25", f="a", dnp=True,
             note="DNP optional pass-through for W25 8 ohm 3 W speaker (or plug into USB TO AUDIO)")
    b.w(j6b.P(1), j6.P(1))
    b.w(j6b.P(2), j6.P(2))
    b.lab("SPK_P", 520.7, j6b.P(1)[1], "R")
    b.lab("SPK_N", 520.7, j6b.P(2)[1], "R")

    # J7: W26 legacy top ID LED (GH1.25-3P+MP, DNP — no BOM part or firmware driver!)
    j7 = b.U("J03M", "J7", 424.18, 271.78, mirror="y", value="GH1.25-3P_W26", f="a", dnp=True,
             note="DNP legacy W26 top ID LED: NO BOM part, NO firmware driver; cancel or assign GPIO")
    b.v5(*j7.P(1), rot=270)
    b.w(j7.P(2), (457.2, j7.P(2)[1]))
    b.Rv("R10", "100k", 447.04, j7.P(2)[1], f="r", note="Keep J7.2 defined low when unpopulated")
    b.gnd(447.04, j7.P(2)[1] + 7.62)
    b.Rv("R11", "1k", 457.2, j7.P(2)[1] - 7.62, f="r", dnp=True,
         note="DNP: populate only if J7 drives a passive 5 V power-on indicator LED")
    b.v5(457.2, j7.P(2)[1] - 7.62)
    b.gnd(*j7.P(3), rot=270)
    b.gnd(*j7.P("MP"))

    # J8: spare I2C debug header (GH1.25-4P+MP, DNP; avoid reserved 0x21 / 0x70)
    j8 = b.U("J04M", "J8", 548.64, 271.78, value="GH1.25-4P_I2C", f="a", dnp=True,
             note="DNP spare neck I2C ch0 header (1=+3V3,2=SDA,3=SCL,4=GND,MP=GND; avoid 0x21/0x70)")
    b.v33(*j8.P(1), rot=90)
    b.stub_lab(j8, 2, "I2C_SDA", 7.62)
    b.stub_lab(j8, 3, "I2C_SCL", 7.62)
    b.gnd(*j8.P(4), rot=90)
    b.gnd(*j8.P("MP"))

    # F30 4x M2.5 mounting holes (NC; exact pitch extracted from head inner frame CAD)
    for i, ref in enumerate(("H1", "H2", "H3", "H4")):
        hx = 408.94 + i * 33.02
        hm = b.U("HOLE", ref, hx, 304.8, value="M2.5_F30", f="r", in_bom=False,
                 note="F30 M2.5x6 PA into head inner frame boss (Phi2.2x5.5; pitch from CAD)")
        b.nc(hm, 1)

    # Test points
    for i, (ref, net, is_rail) in enumerate((
        ("TP1", "+12V", True), ("TP2", "+5V", True), ("TP3", "+3V3", True),
        ("TP4", "BUS_SERVO", False), ("TP5", "ID_1W", False), ("TP6", "GND", True),
    )):
        b.tp(ref, net, 408.94 + i * 25.4, 327.66, is_rail=is_rail)

    b.text("W26 (top ID LED) has no BOM item and no MCU/firmware driver; kept DNP.\n"
           "J6/J6B (W25 speaker) are DNP pass-throughs for COTS USB TO AUDIO module.\n"
           "Extract exact 4-hole F30 pitch on 50x40 mm outline from head CAD before layout.",
           396.24, 347.98)


def renumber_power(sheet, base=0):
    n = 0
    for s in sheet.symbols:
        if s.base_ref.startswith("#"):
            n += 1
            prefix = "#FLG" if s.lib.name == "PWR_FLAG" else "#PWR"
            s.ref = "%s%04d" % (prefix, base + n)
            s.fields["Reference"].value = s.ref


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
    with open(os.path.join(OUT, PROJECT + ".kicad_pro"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(pro, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(OUT, "sym-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write(
            '(sym_lib_table\n'
            '  (version 7)\n'
            '  (lib (name "%s")(type "KiCad")'
            '(uri "${KIPRJMOD}/lib/%s.kicad_sym")(options "")'
            '(descr "RWC-H1A Head Board symbols (0 TBD-PINOUT; KiCad 10 ERC verified)"))\n'
            ')\n' % (SYM_LIB_NAME, SYM_LIB_NAME)
        )


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def main():
    if not os.path.isdir(CORE_BOARD_DIR):
        raise SystemExit("CORE_BOARD_DIR not found: %s" % CORE_BOARD_DIR)
    lib_syms = build_lib.build(SYM_LIB_PATH, CORE_BOARD_DIR)
    _LIB_CACHE.clear()

    pr = Project(PROJECT, DATE, REV, COMPANY)
    root = Sheet(pr, PROJECT + ".kicad_sch", TITLE, "A2", {
        1: BANNER,
        2: "Neck USB hub (USB2514B-AEZC) + S7/S8 servo bus + DS28E07P+ (head-h1a) + 3.3 V buck",
        3: "Face display (ESP32-S3-Touch-LCD-2.8) & USB TO AUDIO are external COTS USB modules",
    })
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid
    build_head_board(root)
    renumber_power(root, 0)

    with open(os.path.join(OUT, root.file), "w", encoding="utf-8", newline="\n") as f:
        f.write(root.to_text())
    probs = lint(root)
    print("sheet %-26s lint=%d" % (root.file, len(probs)))
    for p in probs:
        print("  LINT: " + p)

    write_project()
    exp_dir = os.path.join(OUT, "exports")
    os.makedirs(exp_dir, exist_ok=True)
    draw_svg.write_block_diagram(os.path.join(exp_dir, "block-diagram.svg"), BANNER)

    import verify_sch  # noqa: E402
    data = verify_sch.flatten_project(OUT)
    p_rows, n_rows, b_rows = verify_sch.build_export_tables(data)
    write_csv(
        os.path.join(exp_dir, "pinout.csv"),
        ["ref", "value", "lib_id", "sheet_path", "pin_num", "pin_name", "pin_type",
         "net", "pin_verified", "footprint"],
        p_rows,
    )
    write_csv(os.path.join(exp_dir, "netlist-draft.csv"), ["net", "pin_count", "pins"], n_rows)
    write_csv(
        os.path.join(exp_dir, "bom-draft.csv"),
        ["status", "qty", "designators", "value", "lib_id", "footprint",
         "pin_verified", "description", "notes"],
        b_rows,
    )
    print("built lib_syms=%d pinout=%d netlist=%d bom_lines=%d total_lint=%d" % (
        len(lib_syms), len(p_rows), len(n_rows), len(b_rows), len(probs)
    ))
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
