"""Generate RWC-H1A Arm Board KiCad 10 minimal schematic draft (stdlib only).

Run:
    python3 -B tools/build.py

Outputs:
    lib/RWC_Arm_H.kicad_sym
    sym-lib-table
    arm-board.kicad_pro
    arm-board.kicad_sch         single page (A2): 594 x 420 mm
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

schgen.NS = uuid.UUID("3c92a4e1-6b18-50d7-9f42-8e1a3c5b7d09")

OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get(
    "CORE_BOARD_DIR",
    os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board")),
)
SYM_LIB_PATH = os.path.join(OUT, "lib", "RWC_Arm_H.kicad_sym")

PROJECT = "arm-board"
SYM_LIB_NAME = "RWC_Arm_H"
DATE = "2026-12-18"
REV = "A-draft-0.1"
COMPANY = "RealWorldClaw"
TITLE = "RealWorldClaw RWC-H1A Arm Board (30x56 mm, F32 48.0 mm)"
BANNER = (
    "DRAFT — KiCad ERC NOT RUN; KiCad 10+ required; "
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
    "HOLE": ("emb", "Mechanical:MountingHole_Pad", "M2_F32", "TBD_VERIFY_BEFORE_LAYOUT",
             "verified-core-board-lib", "F32 frozen mounting hole (M2x5 PA, 48.0 mm pitch, NC)"),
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
    "LVC1G08": ("emb", "74xGxx:74LVC1G08", "74LVC1G08DBVR",
                "Package_TO_SOT_SMD:SOT-23-5", "verified-core-board-lib",
                "Single 2-input AND gate"),
    "LVC1G97": ("emb", "74xGxx:74LVC1G97", "74LVC1G97DBVR",
                "Package_TO_SOT_SMD:SOT-23-6", "verified-core-board-lib",
                "Configurable 2:1 mux gate (used as inverter / NOR stage)"),
    # Project-local symbols (lib/RWC_Arm_H.kicad_sym)
    "SMF15": ("loc", "SMF15A", "SMF15A (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
              "TBD-PINOUT", "15 V TVS diode (verify standoff/clamping vs 12.6 V max)"),
    "DS28E07": ("loc", "DS28E07", "DS28E07 (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
                "TBD-PINOUT", "1-Wire 1 Kb EEPROM (arm-h1a VID=1 PID=4098, port_kind=2)"),
    "TCA9534": ("loc", "TCA9534", "TCA9534 (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
                "TBD-PINOUT", "8-bit I2C I/O expander, addr 0x20 (A2=A1=A0=0; verify SCPS124)"),
    "TPS2557": ("loc", "TPS2557DRB", "TPS2557DRB (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
                "TBD-PINOUT", "Wrist 5 V eFuse, 1.2 A target (verify SLVS845)"),
    "TPS25982": ("loc", "TPS25982", "TPS25982 (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
                 "TBD-PINOUT", "Wrist 12 V eFuse, 4 A target (24-pin draft; verify SLVSEW5)"),
    "TS3USB221": ("loc", "TS3USB221DRC", "TS3USB221DRC (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
                  "TBD-PINOUT", "Wrist USB 2.0 1:2 switch (verify TI PDF)"),
    "USB2514B": ("loc", "USB2514B", "USB2514B (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
                 "TBD-PINOUT", "4-port USB 2.0 hub (36-pin draft; verify DS00001692; not in main BOM)"),
    "XTAL24": ("loc", "Crystal_24MHz_GND24", "24MHz (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
               "TBD-PINOUT", "24 MHz 4-pad crystal for USB2514B"),
    "J02": ("loc", "Conn_01x02", "GH1.25-2P", "TBD_VERIFY_BEFORE_LAYOUT",
            "generic-connector-draft", "GH1.25-2P connector (W38 teach button)"),
    "J03": ("loc", "Conn_01x03", "PH2.0-3P", "TBD_VERIFY_BEFORE_LAYOUT",
            "generic-connector-draft", "PH2.0-3P servo bus connector (W31 S1-S5; verify pin 1/3)"),
    "J04": ("loc", "Conn_01x04", "GH1.25-4P", "TBD_VERIFY_BEFORE_LAYOUT",
            "generic-connector-draft", "GH1.25-4P USB connector (W37 OV2735)"),
    "J2X2": ("loc", "Conn_02x02", "Mini-Fit_Jr_4P", "TBD_VERIFY_BEFORE_LAYOUT",
             "generic-connector-draft", "Mini-Fit Jr. 4P wrist power connector (W36; 1x12V/1x5V/2xGND)"),
    "J2X3": ("loc", "Conn_02x03", "Mini-Fit_Jr_6P", "TBD_VERIFY_BEFORE_LAYOUT",
             "generic-connector-draft", "Mini-Fit Jr. 6P shoulder power connector (W30; matches JB1)"),
    "J08": ("loc", "Conn_01x08", "GH1.25-8P", "TBD_VERIFY_BEFORE_LAYOUT",
            "generic-connector-draft", "GH1.25-8P shoulder signal connector (W30; matches JB2)"),
    "J10M": ("loc", "Conn_01x10_MountingPin", "GH1.25-10P", "TBD_VERIFY_BEFORE_LAYOUT",
             "generic-connector-draft", "GH1.25-10P wrist signal connector (W36; matches JA2)"),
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

    def Rh(self, ref, val, xleft, y, f="a", note=None, dnp=False):
        return self._add("R", ref, xleft + 3.81, y, 90, value=val, note=note, f=f, dnp=dnp)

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


def build_arm_board(sh):
    b = SB(sh)

    # ============== BLOCK 1: Shoulder Input (W30), ESD, DS28E07, S1-S5 =====
    b.block(15.24, 15.24, 195.58, 190.5, "1  Shoulder Port (W30 -> JB1/JB2), ID & Servos (W31)")
    j1a = b.U("J2X3", "J1A", 30.48, 40.64, mirror="y", value="Mini-Fit_6P_W30", f="a",
              note="W30 from shoulder B-side JB1 (2x16 AWG 12V, 1x20 AWG 5V, 3x16 AWG GND)")
    for pin in (1, 2):
        px, py = j1a.P(pin)
        b.w((px, py), (px + 7.62, py))
    b.w((j1a.P(1)[0] + 7.62, j1a.P(1)[1]), (j1a.P(2)[0] + 7.62, j1a.P(2)[1]))
    b.w((j1a.P(1)[0] + 7.62, j1a.P(1)[1]), (91.44, j1a.P(1)[1]))
    b.v12(48.26, j1a.P(1)[1])
    b.flag(50.8, j1a.P(1)[1])
    b.Dv("SMF15", "D1", 55.88, j1a.P(1)[1], f="r")
    b.gnd(55.88, j1a.P(1)[1] + 7.62)
    b.Cv("C1", "100u/25V", 68.58, j1a.P(1)[1], f="r",
         footprint="Capacitor_SMD:CP_Elec_6.3x7.7",
         note="Bulk cap; total board +12V cap kept well under 220 uF manifest limit for S1-S5 margin")
    b.gnd(68.58, j1a.P(1)[1] + 7.62)
    b.Cv("C2", "10u/25V", 81.28, j1a.P(1)[1], f="r", footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(81.28, j1a.P(1)[1] + 7.62)
    b.Cv("C3", "100n", 91.44, j1a.P(1)[1], f="r")
    b.gnd(91.44, j1a.P(1)[1] + 7.62)

    # +5V rail from J1A.3 (x=48.26 stays right of GND flag at x=45.72)
    y5 = 60.96
    b.w(j1a.P(3), (48.26, j1a.P(3)[1]), (48.26, y5), (86.36, y5))
    b.v5(50.8, y5)
    b.flag(53.34, y5)
    b.Dv("SMF5V", "D2", 58.42, y5, f="r")
    b.gnd(58.42, y5 + 7.62)
    b.Cv("C4", "10u", 71.12, y5, f="r", footprint="Capacitor_SMD:C_0603_1608Metric")
    b.gnd(71.12, y5 + 7.62)
    b.Cv("C5", "100n", 83.82, y5, f="r")
    b.gnd(83.82, y5 + 7.62)

    # GND pins 4-6
    for pin in (4, 5, 6):
        px, py = j1a.P(pin)
        b.w((px, py), (px + 7.62, py))
    b.w((j1a.P(4)[0] + 7.62, j1a.P(4)[1]), (j1a.P(6)[0] + 7.62, j1a.P(6)[1]))
    b.gnd(j1a.P(6)[0] + 7.62, j1a.P(6)[1])
    b.w((j1a.P(6)[0] + 7.62, j1a.P(6)[1]), (j1a.P(6)[0] + 10.16, j1a.P(6)[1]))
    b.flag(j1a.P(6)[0] + 10.16, j1a.P(6)[1])

    # J1B: GH1.25-8P shoulder signal (W30 -> JB2 1:1)
    j1b = b.U("J08", "J1B", 30.48, 104.14, mirror="y", value="GH1.25-8P_W30", f="a",
              note="W30 from shoulder B-side JB2 1:1 (pin 8 SPARE NC)")
    for pin, net in (
        (1, "USB_UP_DP_IN"), (2, "USB_UP_DN_IN"), (3, "USB_GND_IN"),
        (4, "BUS_SERVO"), (5, "ID_1W"), (6, "I2C_SDA"), (7, "I2C_SCL"),
    ):
        b.stub_lab(j1b, pin, net, 7.62)
    b.nc(j1b, 8)

    # Single-point 0 ohm tie for upstream USB_GND_IN (host-side 1 ohm || 100 nF lives on Core Board H)
    b.lab("USB_GND_IN", 25.4, 134.62, "U")
    b.Rv("R1", "0R", 25.4, 134.62, f="r",
         note="Single-point star tie at USB2514B VSS_EP; 1 ohm || 100 nF is on Core Board H")
    b.gnd(25.4, 142.24)

    # Upstream ESD on J1B (TPD4E05U06 for USB + I2C, ESD5Z6.0 for BUS & ID)
    u_esd1 = b.U("TPD4E", "U1", 99.06, 106.68, f="top", note="Shoulder port USB + I2C ESD")
    b.stub_lab(u_esd1, 1, "USB_UP_DP_IN", 5.08)
    b.stub_lab(u_esd1, 2, "USB_UP_DN_IN", 5.08)
    b.stub_lab(u_esd1, 4, "I2C_SDA", 5.08)
    b.stub_lab(u_esd1, 5, "I2C_SCL", 5.08)
    b.gnd(*u_esd1.P(3))
    for pin in (6, 7, 9, 10):
        b.nc(u_esd1, pin)

    b.Dv("ESD5Z", "D3", 55.88, 134.62, f="r", note="Shoulder BUS_SERVO ESD")
    b.lab("BUS_SERVO", 55.88, 134.62, "U")
    b.gnd(55.88, 142.24)
    b.Dv("ESD5Z", "D4", 78.74, 134.62, f="r", note="Shoulder ID_1W ESD")
    b.lab("ID_1W", 78.74, 134.62, "U")
    b.gnd(78.74, 142.24)

    # Optional DNP I2C pull-ups (Core Board H already has 2.2 k; keep DNP unless 640 mm bus needs tuning)
    b.Rv("R2", "4.7k", 104.14, 134.62, f="r", dnp=True,
         note="DNP: Core Board H owns 2.2 k pull-up; populate only if ~640 mm arm/wrist bus is slow")
    b.v33(104.14, 134.62)
    b.lab("I2C_SDA", 104.14, 142.24, "D")
    b.Rv("R3", "4.7k", 121.92, 134.62, f="r", dnp=True,
         note="DNP: Core Board H owns 2.2 k pull-up")
    b.v33(121.92, 134.62)
    b.lab("I2C_SCL", 121.92, 142.24, "D")

    # U2: DS28E07 1-Wire ID (arm-h1a)
    u_id = b.U("DS28E07", "U2", 157.48, 43.18, f="top",
               note="arm-h1a: VID=1 PID=4098 port_kind=2 h_flags=0x0F digest=55cdc8bef1746d0e")
    b.stub_lab(u_id, 1, "ID_1W", 5.08)
    b.gnd(*u_id.P(2))

    # J2: PH2.0-3P servo bus (W31 -> S1 STS3250, daisy-chain S2-S5 ST3215)
    j2 = b.U("J03", "J2", 170.18, 93.98, value="PH2.0-3P_W31", f="a",
             note="W31 to S1-S5 (1 Mbps 1-wire TTL, NOT RS485). Verify pin 1(GND)/3(BUS) vs ST3215!")
    b.gnd(*j2.P(1), rot=90)
    b.v12(*j2.P(2), rot=90)
    b.stub_lab(j2, 3, "BUS_SERVO", 7.62)

    b.text("F32 frozen mounting: 2x M2x5 PA (48.0 mm pitch)\n"
           "H1/H2: 6.0 mm from -x edge, 4.0 mm from +/-z edges\n"
           "(30x56 mm PCB inside shoulder sphere 03-001).\n"
           "Shoulder B-side port-boards-ab UB2 must stay DNP.\n"
           "Shared ID_1W carries arm (0x42=2) + wrist (0x42=4).", 20.32, 160.02)

    # ============== BLOCK 2: 5 V -> 3.3 V Buck (TLV62569) & USB2514B =======
    b.block(15.24, 195.58, 195.58, 368.3, "2  3.3 V Buck (TLV62569) & USB 2.0 Hub (USB2514B)")
    u3 = b.U("TLV62569", "U3", 58.42, 223.52, f="top")
    b.v5(27.94, u3.P(4)[1])
    b.w((27.94, u3.P(4)[1]), u3.P(4))
    b.Cv("C6", "4.7u", 35.56, u3.P(4)[1], f="r", footprint="Capacitor_SMD:C_0603_1608Metric")
    b.gnd(35.56, u3.P(4)[1] + 7.62)
    b.w(u3.P(1), (45.72, u3.P(1)[1]), (45.72, u3.P(4)[1]))
    b.gnd(*u3.P(2))
    l1 = b.U("L", "L1", 73.66, u3.P(3)[1], 90, value="2.2uH", f="a")
    b.w(u3.P(3), l1.P(1))
    b.w(l1.P(2), (114.3, u3.P(3)[1]))
    b.Rv("R4", "100k", 86.36, u3.P(3)[1], f="r")
    b.Rv("R5", "22k", 86.36, u3.P(3)[1] + 7.62, f="r")
    b.gnd(86.36, u3.P(3)[1] + 15.24)
    b.w(u3.P(5), (71.12, u3.P(5)[1]), (71.12, u3.P(3)[1] + 7.62), (86.36, u3.P(3)[1] + 7.62))
    b.Cv("C7", "22u", 96.52, u3.P(3)[1], f="r", footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(96.52, u3.P(3)[1] + 7.62)
    b.Cv("C8", "100n", 106.68, u3.P(3)[1], f="r")
    b.gnd(106.68, u3.P(3)[1] + 7.62)
    b.flag(111.76, u3.P(3)[1])
    b.v33(114.3, u3.P(3)[1])
    b.text("V_3V3 = 0.6*(1+100k/22k) = 3.33 V\n(max 2 A, same as core-board-h U2).", 121.92, 220.98)

    # U4: USB2514B 4-port hub (DN1=OV2735 W37, DN2=wrist port, DN3/4=NC)
    u4 = b.U("USB2514B", "U4", 71.12, 279.4, f="top",
             note="DN1=OV2735 (99-rwc.rules *.2.1 / *.3.1), DN2=wrist TS3USB221, DN3/4=NC")
    for pin, net in (
        (1, "USB_UP_DP_IN"), (2, "USB_UP_DN_IN"), (3, "HUB_VBUS_DET"),
        (4, "HUB_RST_N"), (5, "HUB_XI"), (6, "HUB_XO"),
        (7, "HUB_RBIAS"), (10, "HUB_LPWR"),
        (19, "HUB_NREM1"), (20, "HUB_CRFILT"),
    ):
        b.stub_lab(u4, pin, net, 5.08)
    b.w(u4.P(8), (u4.P(8)[0] - 5.08, u4.P(8)[1]))
    b.w(u4.P(9), (u4.P(9)[0] - 5.08, u4.P(9)[1]))
    b.w((u4.P(8)[0] - 5.08, u4.P(8)[1]), (u4.P(9)[0] - 5.08, u4.P(9)[1]))
    b.gnd(u4.P(9)[0] - 5.08, u4.P(9)[1])
    b.w(u4.P(21), (u4.P(21)[0], u4.P(21)[1] - 2.54), (u4.P(22)[0], u4.P(22)[1] - 2.54), u4.P(22))
    b.v33(u4.P(21)[0], u4.P(21)[1] - 2.54)
    b.w(u4.P(23), (u4.P(23)[0], u4.P(23)[1] - 5.08), (u4.P(23)[0] + 15.24, u4.P(23)[1] - 5.08))
    b.Cv("C9", "1u", u4.P(23)[0] + 15.24, u4.P(23)[1] - 5.08, f="r")
    b.gnd(u4.P(23)[0] + 15.24, u4.P(23)[1] + 2.54)
    b.gnd(*u4.P(24))
    # Decoupling cap near VDD33
    b.Cv("C10", "100n", 58.42, 254.0, f="l")
    b.v33(58.42, 254.0)
    b.gnd(58.42, 261.62)

    # Downstream 1 & 2
    b.stub_lab(u4, 11, "CAM_USB_DP", 5.08)
    b.stub_lab(u4, 12, "CAM_USB_DN", 5.08)
    b.stub_lab(u4, 13, "W_HUB_DP", 5.08)
    b.stub_lab(u4, 14, "W_HUB_DN", 5.08)
    for pin in (15, 16, 17, 18):
        b.nc(u4, pin)

    # Hub strap / bias / reset / filter passive strip (bottom of Block 2)
    b.Rv("R6", "100k", 25.4, 314.96, f="r")
    b.v5(25.4, 314.96)
    b.Rv("R7", "100k", 25.4, 322.58, f="r")
    b.gnd(25.4, 330.2)
    b.lab("HUB_VBUS_DET", 25.4, 322.58, "L")

    b.Rv("R8", "10k", 43.18, 314.96, f="r")
    b.v33(43.18, 314.96)
    b.Cv("C11", "100n", 43.18, 322.58, f="r")
    b.gnd(43.18, 330.2)
    b.lab("HUB_RST_N", 43.18, 322.58, "L")

    b.Rv("R9", "12k", 60.96, 322.58, f="r", note="1% bias resistor per DS00001692")
    b.lab("HUB_RBIAS", 60.96, 322.58, "U")
    b.gnd(60.96, 330.2)

    b.Rv("R10", "10k", 76.2, 314.96, f="r")
    b.v33(76.2, 314.96)
    b.lab("HUB_LPWR", 76.2, 322.58, "D")

    b.Rv("R11", "10k", 91.44, 322.58, f="r")
    b.lab("HUB_NREM1", 91.44, 322.58, "U")
    b.gnd(91.44, 330.2)

    b.Cv("C12", "1u", 106.68, 322.58, f="r")
    b.lab("HUB_CRFILT", 106.68, 322.58, "U")
    b.gnd(106.68, 330.2)

    # 24 MHz crystal Y1
    y1 = b.U("XTAL24", "Y1", 152.4, 322.58, f="a")
    b.stub_lab(y1, 1, "HUB_XI", 5.08)
    b.stub_lab(y1, 3, "HUB_XO", 5.08)
    b.Cv("C13", "18p", y1.P(1)[0] - 2.54, y1.P(1)[1], f="l")
    b.gnd(y1.P(1)[0] - 2.54, y1.P(1)[1] + 7.62)
    b.Cv("C14", "18p", y1.P(3)[0] + 2.54, y1.P(3)[1], f="r")
    b.gnd(y1.P(3)[0] + 2.54, y1.P(3)[1] + 7.62)
    b.w(y1.P(2), (y1.P(2)[0], y1.P(2)[1] + 2.54), (y1.P(4)[0], y1.P(4)[1] + 2.54), y1.P(4))
    b.gnd(y1.P(2)[0], y1.P(2)[1] + 2.54)

    # J5: W37 Wrist camera OV2735 (DN1 -> 99-rwc.rules *.2.1 / *.3.1)
    u_esd2 = b.U("USBLC6", "U5", 139.7, 274.32, f="bottom", note="W37 OV2735 USB ESD")
    b.stub_lab(u_esd2, 1, "CAM_USB_DN", 5.08)
    b.stub_lab(u_esd2, 3, "CAM_USB_DP", 5.08)
    b.gnd(*u_esd2.P(2))
    b.v5(*u_esd2.P(5))
    j5 = b.U("J04", "J5", 172.72, 274.32, value="GH1.25-4P_W37", f="a",
             note="W37 wrist OV2735 camera (DN1 for udev *.2.1/*.3.1; 1=+5V,2=D-,3=D+,4=GND)")
    b.v5(*j5.P(1), rot=90)
    b.w(u_esd2.P(6), (u_esd2.P(6)[0] + 5.08, u_esd2.P(6)[1]),
        (u_esd2.P(6)[0] + 5.08, j5.P(2)[1]), j5.P(2))
    b.w(u_esd2.P(4), (u_esd2.P(4)[0] + 7.62, u_esd2.P(4)[1]),
        (u_esd2.P(4)[0] + 7.62, j5.P(3)[1]), j5.P(3))
    b.gnd(*j5.P(4), rot=90)
    b.text("DN1 = OV2735 (mandatory per 99-rwc.rules).\n"
           "36-pin SQFN draft; USB2514B not yet in main BOM.", 20.32, 353.06)

    # ============== BLOCK 3: TCA9534 (0x20) & Teach Button (W38) ===========
    b.block(200.66, 15.24, 386.08, 190.5, "3  I2C Expander TCA9534 (0x20) & Teach Button (W38)")
    u6 = b.U("TCA9534", "U6", 264.16, 66.04, f="top",
             note="Addr 0x20 (A2=A1=A0=GND); core.cpp writes cfg=0xEE (P0,P4 out), out=0x00")
    b.stub_lab(u6, 14, "I2C_SCL", 7.62)
    b.stub_lab(u6, 15, "I2C_SDA", 7.62)
    # A0, A1, A2 -> GND (0x20)
    for pin in (1, 2, 3):
        px, py = u6.P(pin)
        b.w((px, py), (px - 5.08, py))
    b.w((u6.P(1)[0] - 5.08, u6.P(1)[1]), (u6.P(3)[0] - 5.08, u6.P(3)[1]))
    b.gnd(u6.P(3)[0] - 5.08, u6.P(3)[1])
    b.stub_lab(u6, 13, "TCA_INT_N", 5.08)
    b.Rv("R12", "10k", 220.98, 93.98, f="r", note="Open-drain ~INT pull-up (unused by firmware)")
    b.v33(220.98, 93.98)
    b.lab("TCA_INT_N", 220.98, 101.6, "D")
    b.v33(*u6.P(16))
    b.Cv("C15", "100n", 254.0, 40.64, f="l")
    b.v33(254.0, 40.64)
    b.gnd(254.0, 48.26)
    b.gnd(*u6.P(8))

    # P0..P4 labels (per PR-001 6.3.3 & arm-h1a.json)
    b.stub_lab(u6, 4, "W_EN_5V_MCU", 7.62)
    b.stub_lab(u6, 5, "W_DET_FILT", 7.62)
    b.stub_lab(u6, 6, "TEACH_BTN_N", 7.62)
    b.stub_lab(u6, 7, "W_FLT_N", 7.62)
    b.stub_lab(u6, 9, "W_EN_12V_MCU", 7.62)
    # P5..P7 unused inputs -> individual 100 k pulldowns (prevent floating CMOS inputs)
    for pin, rref, lx in ((10, "R13", 309.88), (11, "R14", 322.58), (12, "R15", 335.28)):
        net = "TCA_P%d" % (pin - 5)
        b.stub_lab(u6, pin, net, 5.08)
        b.Rv(rref, "100k", lx, 93.98, f="r", note="Prevent floating unused TCA9534 input")
        b.lab(net, lx, 93.98, "U")
        b.gnd(lx, 101.6)

    # Mandatory 100 k pulldowns on P0 (W_EN_5V_MCU) & P4 (W_EN_12V_MCU) — off during POR/reset
    b.Rv("R16", "100k", 347.98, 43.18, f="r", note="Keep wrist 5 V OFF during POR/reset")
    b.lab("W_EN_5V_MCU", 347.98, 43.18, "U")
    b.gnd(347.98, 50.8)
    b.Rv("R17", "100k", 347.98, 66.04, f="r",
         note="Mandatory per arm-h1a.json & PR-001 6.3.3: keep wrist 12 V OFF during POR")
    b.lab("W_EN_12V_MCU", 347.98, 66.04, "U")
    b.gnd(347.98, 73.66)

    # W_FLT_N 10 k pull-up (wired-OR from TPS2557 ~FAULT + TPS25982 ~FLT)
    b.Rv("R18", "10k", 347.98, 93.98, f="r", note="Wrist wired-OR ~FLT pull-up")
    b.v33(347.98, 93.98)
    b.lab("W_FLT_N", 347.98, 101.6, "D")

    # J4: W38 Teach button (GH1.25-2P, low = pressed, polled at 20 Hz on P2)
    j4 = b.U("J02", "J4", 218.44, 139.7, mirror="y", value="GH1.25-2P_W38", f="a",
             note="W38 teach button (T07 6x6x5 tact; 1=SIG low-active, 2=GND)")
    yt = j4.P(1)[1]
    b.w(j4.P(1), (256.54, yt))
    b.Rv("R19", "10k", 236.22, yt - 7.62, f="r")
    b.v33(236.22, yt - 7.62)
    b.Dv("ESD5Z", "D5", 246.38, yt, f="r", note="Teach button ESD")
    b.gnd(246.38, yt + 7.62)
    b.Rh("R20", "1k", 256.54, yt, f="a", note="Debounce RC (tau ~0.1 ms)")
    b.w((264.16, yt), (281.94, yt))
    b.Cv("C16", "100n", 271.78, yt, f="r")
    b.gnd(271.78, yt + 7.62)
    b.lab("TEACH_BTN_N", 281.94, yt, "R")
    b.gnd(*j4.P(2), rot=270)

    b.text("TCA9534 (0x20) pin map (PR-001 6.3.3):\n"
           "  P0 out: W_EN_5V_MCU (100k PD)   P4 out: W_EN_12V_MCU (100k PD)\n"
           "  P1 in:  W_DET_FILT (low=seated) P2 in:  TEACH_BTN_N (low=pressed)\n"
           "  P3 in:  W_FLT_N (low=fault)     P5-P7:  unused inputs (100k PD)\n"
           "Note: No hardware DFF latch on wrist yet (core.cpp lacks LATCH_RST pin).",
           205.74, 162.56)

    # ============== BLOCK 4: Wrist DET/PREBREAK Gate & TS3USB221 ===========
    b.block(200.66, 195.58, 386.08, 368.3, "4  Wrist Pre-Break / DET Gate & USB Switch")
    # DET_RAW -> 10k PU + ESD + 1k/10n -> W_DET_FILT
    yd = 218.44
    b.lab("W_DET_RAW", 213.36, yd, "L")
    b.w((213.36, yd), (233.68, yd))
    b.Rv("R21", "10k", 218.44, yd - 7.62, f="r")
    b.v33(218.44, yd - 7.62)
    b.Dv("ESD5Z", "D6", 226.06, yd, f="r", note="Wrist DET ESD")
    b.gnd(226.06, yd + 7.62)
    b.Rh("R22", "1k", 233.68, yd, f="a")
    b.w((241.3, yd), (256.54, yd))
    b.Cv("C17", "10n", 246.38, yd, f="r")
    b.gnd(246.38, yd + 7.62)
    b.lab("W_DET_FILT", 256.54, yd, "R")

    # W_PB_RAW -> 10k PU + ESD + optional DNP bypass R23 + 1k/10n -> W_PB_FILT
    yp = 241.3
    b.lab("W_PB_RAW", 213.36, yp, "L")
    b.w((213.36, yp), (241.3, yp))
    b.Rv("R23", "10k", 218.44, yp - 7.62, f="r")
    b.v33(218.44, yp - 7.62)
    b.Dv("ESD5Z", "D7", 226.06, yp, f="r", note="Wrist PREBREAK ESD")
    b.gnd(226.06, yp + 7.62)
    b.Rv("R24", "0R", 233.68, yp, f="r", dnp=True,
         note="DNP bypass: populate only if wrist pre-break switch is wired in series on DET")
    b.gnd(233.68, yp + 7.62)
    b.Rh("R25", "1k", 241.3, yp, f="a")
    b.w((248.92, yp), (264.16, yp))
    b.Cv("C18", "10n", 254.0, yp, f="r")
    b.gnd(254.0, yp + 7.62)
    b.lab("W_PB_FILT", 264.16, yp, "R")

    # U7 ('1G97): W_DET_ACT = ~W_DET_FILT  (IN0=GND, IN1=+3V3, IN2=W_DET_FILT)
    u7 = b.U("LVC1G97", "U7", 304.8, 223.52, f="top")
    b.gnd(*u7.P(3), rot=270)
    b.v33(*u7.P(1), rot=90)
    b.stub_lab(u7, 6, "W_DET_FILT", 5.08)
    b.v33(*u7.P(5))
    b.gnd(*u7.P(2))
    b.stub_lab(u7, 4, "W_DET_ACT", 5.08)

    # U8 ('1G97): W_OK = W_DET_ACT & ~W_PB_FILT  (IN0=GND, IN1=W_DET_ACT, IN2=W_PB_FILT)
    u8 = b.U("LVC1G97", "U8", 353.06, 223.52, f="top")
    b.gnd(*u8.P(3), rot=270)
    b.stub_lab(u8, 1, "W_DET_ACT", 5.08)
    b.stub_lab(u8, 6, "W_PB_FILT", 5.08)
    b.v33(*u8.P(5))
    b.gnd(*u8.P(2))
    b.stub_lab(u8, 4, "W_OK", 5.08)

    # U9 ('1G08): W_EN_5V_EFF = W_EN_5V_MCU & W_OK
    u9 = b.U("LVC1G08", "U9", 243.84, 274.32, f="top")
    b.stub_lab(u9, 1, "W_EN_5V_MCU", 5.08)
    b.stub_lab(u9, 2, "W_OK", 5.08)
    b.v33(*u9.P(5))
    b.gnd(*u9.P(3))
    b.w(u9.P(4), (274.32, u9.P(4)[1]))
    b.Rv("R26", "100k", 264.16, u9.P(4)[1], f="r")
    b.gnd(264.16, u9.P(4)[1] + 7.62)
    b.lab("W_EN_5V_EFF", 274.32, u9.P(4)[1], "R")

    # U10 ('1G08): W_EN_12V_EFF = W_EN_12V_MCU & W_OK
    u10 = b.U("LVC1G08", "U10", 332.74, 274.32, f="top")
    b.stub_lab(u10, 1, "W_EN_12V_MCU", 5.08)
    b.stub_lab(u10, 2, "W_OK", 5.08)
    b.v33(*u10.P(5))
    b.gnd(*u10.P(3))
    b.w(u10.P(4), (363.22, u10.P(4)[1]))
    b.Rv("R27", "100k", 353.06, u10.P(4)[1], f="r")
    b.gnd(353.06, u10.P(4)[1] + 7.62)
    b.lab("W_EN_12V_EFF", 363.22, u10.P(4)[1], "R")

    # U11 ('1G97): W_USB_OE_N = ~W_EN_5V_EFF (100k PU so high-Z during reset)
    u11 = b.U("LVC1G97", "U11", 238.76, 320.04, f="top")
    b.gnd(*u11.P(3), rot=270)
    b.v33(*u11.P(1), rot=90)
    b.stub_lab(u11, 6, "W_EN_5V_EFF", 5.08)
    b.v33(*u11.P(5))
    b.gnd(*u11.P(2))
    b.w(u11.P(4), (266.7, u11.P(4)[1]))
    b.Rv("R28", "100k", 259.08, u11.P(4)[1] - 7.62, f="r")
    b.v33(259.08, u11.P(4)[1] - 7.62)
    b.lab("W_USB_OE_N", 266.7, u11.P(4)[1], "R")

    # U12: TS3USB221 wrist USB switch (DN2 -> J3B.1/2, optional G1 passthrough)
    u12 = b.U("TS3USB221", "U12", 307.34, 320.04, f="top")
    b.v33(*u12.P(10))
    b.gnd(*u12.P(5))
    b.gnd(*u12.P(9), rot=270)  # S = 0 -> channel 1 (D <-> 1D)
    b.stub_lab(u12, 8, "W_HUB_DP", 5.08)
    b.stub_lab(u12, 7, "W_HUB_DN", 5.08)
    b.stub_lab(u12, 6, "W_USB_OE_N", 5.08)
    b.stub_lab(u12, 1, "W_USB_DP", 5.08)
    b.stub_lab(u12, 2, "W_USB_DN", 5.08)
    b.nc(u12, 3)
    b.nc(u12, 4)

    # W_USB_GND <-> 1 ohm || 100 nF <-> GND (host side of wrist port, cables.csv W36)
    yug = 345.44
    b.lab("W_USB_GND", 220.98, yug, "L")
    b.w((220.98, yug), (254.0, yug))
    b.Rv("R29", "1", 233.68, yug, f="r", note="Wrist-port USB_GND isolation per PR-001 3.1 / W36")
    b.gnd(233.68, yug + 7.62)
    b.Cv("C19", "100n", 248.92, yug, f="r", note="Wrist-port USB_GND isolation per PR-001 3.1 / W36")
    b.gnd(248.92, yug + 7.62)
    b.text("W_USB_GND -> 1 ohm || 100 nF -> GND\n"
           "Combinational cutoff: W_OK = ~DET & ~PB\n"
           "(cuts 5V/12V/USB before pins separate).", 264.16, 342.9)

    # ============== BLOCK 5: Wrist eFuses (TPS2557 1.2A & TPS25982 4A) =====
    b.block(391.16, 15.24, 578.76, 190.5, "5  Wrist eFuses: TPS2557 (1.2 A) & TPS25982 (4 A)")
    # U13: TPS2557 (5 V, 1.2 A target)
    u13 = b.U("TPS2557", "U13", 459.74, 48.26, f="top")
    b.w(u13.P(2), (436.88, u13.P(2)[1]), (436.88, u13.P(3)[1]), u13.P(3))
    b.w((406.4, u13.P(2)[1]), (436.88, u13.P(2)[1]))
    b.v5(406.4, u13.P(2)[1])
    b.Cv("C20", "10u", 414.02, u13.P(2)[1], f="r", footprint="Capacitor_SMD:C_0603_1608Metric")
    b.gnd(414.02, u13.P(2)[1] + 7.62)
    b.Cv("C21", "100n", 424.18, u13.P(2)[1], f="r")
    b.gnd(424.18, u13.P(2)[1] + 7.62)
    b.w(u13.P(1), (u13.P(1)[0], u13.P(1)[1] + 5.08), (u13.P(9)[0], u13.P(9)[1] + 5.08), u13.P(9))
    b.gnd(u13.P(1)[0], u13.P(1)[1] + 5.08)
    b.stub_lab(u13, 4, "W_EN_5V_EFF", 7.62)
    b.w(u13.P(5), (436.88, u13.P(5)[1]))
    b.Rv("R30", "TBD-1.2A", 436.88, u13.P(5)[1], f="l", note="Size 1.2 A limit per TPS2557 SLVS845")
    b.gnd(436.88, u13.P(5)[1] + 7.62)
    b.w(u13.P(6), (485.14, u13.P(6)[1]), (485.14, u13.P(7)[1]), u13.P(7))
    b.w((485.14, u13.P(6)[1]), (515.62, u13.P(6)[1]))
    b.Cv("C22", "1u", 495.3, u13.P(6)[1], f="r")
    b.gnd(495.3, u13.P(6)[1] + 7.62)
    b.Dv("ESD5Z", "D8", 505.46, u13.P(6)[1], f="r")
    b.gnd(505.46, u13.P(6)[1] + 7.62)
    b.lab("W_5V", 515.62, u13.P(6)[1], "R")
    b.w(u13.P(8), (480.06, u13.P(8)[1]), (480.06, 66.04), (500.38, 66.04))
    b.lab("W_FLT_N", 500.38, 66.04, "R")

    # U14: TPS25982 (12 V, 4 A target per PR-001 3.2 & W36)
    u14 = b.U("TPS25982", "U14", 464.82, 114.3, f="top")
    b.w(u14.P(1), (406.4, u14.P(1)[1]))
    b.v12(406.4, u14.P(1)[1])
    b.Cv("C23", "10u/25V", 414.02, u14.P(1)[1], f="r", footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(414.02, u14.P(1)[1] + 7.62)
    b.Cv("C24", "100n", 424.18, u14.P(1)[1], f="r")
    b.gnd(424.18, u14.P(1)[1] + 7.62)
    for pin, net in ((2, "W_EN_12V_EFF"), (3, "WEF_OVP"), (4, "WEF_ILM"), (5, "WEF_DVDT"), (6, "WEF_ITMR")):
        b.stub_lab(u14, pin, net, 7.62)
    b.Rv("R31", "TBD-OVP1", 406.4, 134.62, f="r", note="Verify ~14.5 V OVP per SLVSEW5")
    b.v12(406.4, 134.62)
    b.Rv("R32", "TBD-OVP2", 406.4, 142.24, f="r", note="Verify ~14.5 V OVP per SLVSEW5")
    b.gnd(406.4, 149.86)
    b.lab("WEF_OVP", 406.4, 142.24, "L")
    b.Rv("R33", "TBD-4A", 424.18, 142.24, f="r", note="Size 4 A wrist limit per TPS25982 SLVSEW5")
    b.lab("WEF_ILM", 424.18, 142.24, "U")
    b.gnd(424.18, 149.86)
    b.Cv("C25", "TBD-10n", 439.42, 142.24, f="r", note="Soft-start slew for <=47 uF P1/V1 load")
    b.lab("WEF_DVDT", 439.42, 142.24, "U")
    b.gnd(439.42, 149.86)
    b.Cv("C26", "TBD-100n", 454.66, 142.24, f="r", note="Overcurrent blanking timer")
    b.lab("WEF_ITMR", 454.66, 142.24, "U")
    b.gnd(454.66, 149.86)
    b.w(u14.P(13), (u14.P(13)[0], u14.P(13)[1] + 5.08), (u14.P(14)[0], u14.P(14)[1] + 5.08), u14.P(14))
    b.gnd(u14.P(13)[0], u14.P(13)[1] + 5.08)
    b.w(u14.P(7), (533.4, u14.P(7)[1]))
    b.Cv("C27", "1u/25V", 500.38, u14.P(7)[1], f="r")
    b.gnd(500.38, u14.P(7)[1] + 7.62)
    b.Dv("SMF15", "D9", 513.08, u14.P(7)[1], f="r")
    b.gnd(513.08, u14.P(7)[1] + 7.62)
    b.lab("W_12V", 533.4, u14.P(7)[1], "R")
    b.w(u14.P(8), (492.76, u14.P(8)[1]), (492.76, 134.62), (513.08, 134.62))
    b.lab("W_FLT_N", 513.08, 134.62, "R")
    for pin in (9, 10, 11, 12):
        b.nc(u14, pin)
    b.text("Wrist eFuse limits: 5 V 1.2 A (shared w/ shoulder 1.2 A!), 12 V 4 A.\n"
           "Note: arm peak 8 A + P1 2.5 A = 10.5 A > shoulder 8 A eFuse (limit in control).",
           396.24, 170.18)

    # ============== BLOCK 6: Wrist Output (W36 -> JA1/JA2), Holes, TPs =====
    b.block(391.16, 195.58, 578.76, 368.3, "6  Wrist Port (W36 -> JA1/JA2), F32 Holes & TPs")
    # J3A: Mini-Fit Jr. 4P wrist power (W36: 1x20 AWG 12V, 1x22 AWG 5V, 2x20 AWG GND)
    j3a = b.U("J2X2", "J3A", 548.64, 226.06, value="Mini-Fit_4P_W36", f="a",
              note="W36 wrist power (1=12V, 2=5V, 3-4=GND); bridges onto wrist A-side JA1 6 pads")
    b.stub_lab(j3a, 1, "W_12V", 10.16)
    b.stub_lab(j3a, 2, "W_5V", 10.16)
    b.w(j3a.P(3), (j3a.P(3)[0] - 5.08, j3a.P(3)[1]),
        (j3a.P(4)[0] - 5.08, j3a.P(4)[1]), j3a.P(4))
    b.gnd(j3a.P(4)[0] - 5.08, j3a.P(4)[1])

    # J3B: GH1.25-10P wrist signal (W36 -> port-boards-ab JA2 1:1)
    j3b = b.U("J10M", "J3B", 548.64, 279.4, value="GH1.25-10P_W36", f="a",
              note="W36 to wrist A-side JA2 1:1 (pin 9 SPARE NC)")
    for pin, net in (
        (1, "W_USB_DP"), (2, "W_USB_DN"), (3, "W_USB_GND"), (4, "BUS_SERVO"),
        (5, "ID_1W"), (6, "W_DET_RAW"), (7, "I2C_SDA"), (8, "I2C_SCL"), (10, "W_PB_RAW"),
    ):
        b.stub_lab(j3b, pin, net, 10.16)
    b.nc(j3b, 9)
    b.gnd(*j3b.P("MP"))

    # Wrist-port ESD (TPD4E05U06 for W_USB + I2C, ESD5Z6.0 for BUS/ID already near harness)
    u_esd3 = b.U("TPD4E", "U15", 452.12, 236.22, f="top", note="Wrist port USB + I2C ESD")
    b.stub_lab(u_esd3, 1, "W_USB_DP", 5.08)
    b.stub_lab(u_esd3, 2, "W_USB_DN", 5.08)
    b.stub_lab(u_esd3, 4, "I2C_SDA", 5.08)
    b.stub_lab(u_esd3, 5, "I2C_SCL", 5.08)
    b.gnd(*u_esd3.P(3))
    for pin in (6, 7, 9, 10):
        b.nc(u_esd3, pin)

    # F32 frozen mounting holes (H1, H2) — electrically isolated NC
    h1 = b.U("HOLE", "H1", 408.94, 287.02, value="M2_F32_TOP", f="r", in_bom=False,
             note="Frozen F32 hole: 6.0 mm from -x edge, 4.0 mm from +z edge (48.0 mm pitch)")
    b.nc(h1, 1)
    h2 = b.U("HOLE", "H2", 408.94, 304.8, value="M2_F32_BOT", f="r", in_bom=False,
             note="Frozen F32 hole: 6.0 mm from -x edge, 4.0 mm from -z edge (48.0 mm pitch)")
    b.nc(h2, 1)

    # Test points
    for i, (ref, net, is_rail) in enumerate((
        ("TP1", "+12V", True), ("TP2", "+5V", True), ("TP3", "+3V3", True),
        ("TP4", "W_12V", False), ("TP5", "W_5V", False), ("TP6", "W_OK", False),
        ("TP7", "W_FLT_N", False), ("TP8", "GND", True),
    )):
        b.tp(ref, net, 403.86 + i * 20.32, 327.66, is_rail=is_rail)

    b.text("Wrist BUS_SERVO shares shoulder segment (S1-S5 + S6; unbuffered stub, 520 mm W36).\n"
           "Wrist ID_1W & I2C pass through; do not duplicate 2.2 k pull-ups from Core Board H.\n"
           "Verify J3A 2x2 cavity numbering vs W36 Mini-Fit Jr. 4P harness before layout.",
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
            '(descr "RWC-H1A Arm Board draft symbols (contains TBD-PINOUT placeholders)"))\n'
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
        2: "5-DOF arm (S1-S5) + wrist H-port (4 A 12 V / 1.2 A 5 V) + TCA9534 (0x20) + USB2514B",
        3: "F32 frozen holes: 2x M2x5 PA, 48.0 mm pitch, 6.0 mm from -x, 4.0 mm from +/-z",
    })
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid
    build_arm_board(root)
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
