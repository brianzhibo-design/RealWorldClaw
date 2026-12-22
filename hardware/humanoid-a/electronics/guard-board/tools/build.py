"""Generate the RWC-H1A guard board (sensing) KiCad 10 schematic draft (stdlib only).

Run:
    python3 -B tools/build.py

One project, one page per kind of board (same idea as port-boards-ab):
    guard-board.kicad_sch        page 1 (A2): sensing main board, x1 per robot
    collar_half_ring.kicad_sch   page 2 (A3): collar half ring x2 and VL53L5CX satellite x12
    edge_satellite.kicad_sch     page 3 (A4): VL53L4CD edge satellite x8 and bumper loop wiring x4
plus lib/, sym-lib-table, fp-lib-table, guard-board.kicad_pro and exports/.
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
from schgen import Project, Sheet, SheetSymbol, lint, text_width  # noqa: E402

schgen.NS = uuid.UUID("c2d84a10-6f3b-5e97-9d41-70b5e8a3f612")

OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get("CORE_BOARD_DIR", os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board")))
PROJECT, SYM_LIB_NAME = "guard-board", build_lib.LIB
SYM_LIB_PATH = os.path.join(OUT, "lib", SYM_LIB_NAME + ".kicad_sym")
DATE, REV, COMPANY = "2026-12-22", "G-draft-0.1", "RealWorldClaw"
TITLE = "RWC-H1A Guard Board (edge, bumper, range sensing)"
BANNER = (
    "SCHEMATIC ONLY (KiCad 10.0.9 ERC PASS, 0 TBD-PINOUT) — NO PCB layout, NO Gerber, NO PnP, NO firmware; "
    "DO NOT manufacture or energize."
)

NOTICE = {1: "DO NOT manufacture or energize. NO PCB layout, NO Gerber, NO PnP, NO firmware.",
          2: "SCHEMATIC ONLY (KiCad 10.0.9 ERC PASS, 0 TBD-PINOUT)"}

LOC = build_lib.LIB + ":"
_GH = "Connector_JST:JST_GH_BM%02dB-GHS-TBT_1x%02d-1MP_P1.25mm_Vertical"
_CORE, _KLIB, _DS, _DRAFT = "verified-core-board-lib", "verified-kicad-lib", "verified-datasheet", "generic-connector-draft"

# key: (source, symbol, default value, footprint, pin_verified, description)
CATALOG = {
    "R": ("emb", "Device:R", "10k", "Resistor_SMD:R_0402_1005Metric", _CORE, "Resistor"),
    "C": ("emb", "Device:C", "100n", "Capacitor_SMD:C_0402_1005Metric", _CORE, "Capacitor"),
    "L": ("emb", "Device:L", "2.2uH", "Inductor_SMD:L_1008_2520Metric", _CORE, "3.3 V buck inductor"),
    "TP": ("emb", "Connector:TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm", _CORE, "Test pad"),
    "HOLE": ("emb", "Mechanical:MountingHole_Pad", "M3", "MountingHole:MountingHole_3.2mm_M3_Pad", _CORE,
             "Mounting hole (size and pitch from CAD, NC)"),
    "SMF5V": ("emb", "Diode:SMF5V0A", "SMF5.0A", "Diode_SMD:D_SOD-123F", _CORE, "5 V TVS diode"),
    "TPD4E": ("emb", "Power_Protection:TPD4E05U06DQA", "TPD4E05U06DQAR", "Package_SON:USON-10_2.5x1.0mm_P0.5mm",
              _CORE, "4-channel ESD array"),
    "TLV62569": ("emb", "Regulator_Switching:TLV62569DBV", "TLV62569DBVR", "Package_TO_SOT_SMD:SOT-23-5", _CORE,
                 "5 V to 3.33 V 2 A buck"),
    "SW": ("emb", "Switch:SW_Push", "BOOTSEL", "Button_Switch_SMD:SW_SPST_CK_RS282G05A3", _CORE, "Push button"),
    "RP2040": ("loc", "RP2040", "RP2040", "Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm", _KLIB,
               "Microcontroller, waist I2C target 0x30 (firmware not written yet)"),
    "FLASH": ("loc", "W25Q32JVSS", "W25Q32JVSSIQ", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm", _KLIB, "32 Mbit QSPI flash"),
    "MUX": ("loc", "TCA9548APWR", "TCA9548APWR", "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm", _KLIB,
            "8-channel I2C switch with reset"),
    "PMOS": ("loc", "AO3401A", "AO3401A", "Package_TO_SOT_SMD:SOT-23", _KLIB, "30 V 4 A P-channel MOSFET, 3.3 V switch"),
    "XTAL": ("loc", "Crystal_12MHz_GND24", "ABM8-272-T3", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", _KLIB,
             "12 MHz crystal, CL 10 pF"),
    "LED": ("loc", "LED", "GREEN", "LED_SMD:LED_0603_1608Metric", _KLIB, "Indicator LED 0603"),
    "RN": ("loc", "R_Pack04", "4x4.7k", "Resistor_SMD:R_Array_Convex_4x0402", _KLIB, "4 x 4.7k resistor array"),
    "TOF": ("loc", "VL53L5CX", "VL53L5CXV0GC/1", LOC + build_lib.FP_TOF, _DS,
            "Multizone time-of-flight sensor, I2C 0x29"),
    "EDGE": ("loc", "VL53L4CD", "VL53L4CDV0DH/1", LOC + build_lib.FP_EDGE, _DS, "Single-zone time-of-flight sensor, I2C 0x29"),
    "J04": ("loc", "Conn_01x04_MountingPin", "GH1.25-4P", _GH % (4, 4), _DRAFT, "GH1.25-4P header"),
    "J06": ("loc", "Conn_01x06_MountingPin", "GH1.25-6P", _GH % (6, 6), _DRAFT, "GH1.25-6P header"),
    "J07": ("loc", "Conn_01x07_MountingPin", "GH1.25-7P", _GH % (7, 7), _DRAFT, "GH1.25-7P header"),
    "J08": ("loc", "Conn_01x08_MountingPin", "GH1.25-8P", _GH % (8, 8), _DRAFT, "GH1.25-8P header"),
    "PAD4": ("loc", "WirePads_01x04", "PAD_4P", LOC + build_lib.FP_PAD4, _DRAFT, "4 wire solder pads"),
    "PAD5": ("loc", "WirePads_01x05", "PAD_5P", LOC + build_lib.FP_PAD5, _DRAFT, "5 wire solder pads"),
    "SWNC": ("loc", "SW_Bumper_NC", "NC_MICROSWITCH", "", "part-not-selected",
             "Bumper micro switch, NC contact, gold contacts for micro loads (type and number from CAD)"),
    "JOINT": ("loc", "WireJoint_01x02", "W55_7-8", "", _DRAFT, "Wire joints in the hood"),
}

C0603, C0805 = "Capacitor_SMD:C_0603_1608Metric", "Capacitor_SMD:C_0805_2012Metric"
GROUNDS = {"GND", "RING_GND", "TOF_GND", "EDGE_GND"}
LOCAL_RAILS = {name for _, name, _ in build_lib.RAILS}
HOODS = ("FR", "FL", "RL", "RR")

_LIB_CACHE = {}


def get_lib(key):
    if key not in _LIB_CACHE:
        src, sym_id, *_ = CATALOG[key]
        _LIB_CACHE[key] = (load_from_embedded(CORE_BOARD_DIR, sym_id) if src == "emb"
                           else load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, sym_id))
    return _LIB_CACHE[key]


def get_power(name):
    k = "PWR:" + name
    if k not in _LIB_CACHE:
        _LIB_CACHE[k] = (load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, name) if name in LOCAL_RAILS
                         else load_from_embedded(CORE_BOARD_DIR, "power:" + name))
    return _LIB_CACHE[k]


class SB:
    """Small helpers on top of schgen.Sheet; coordinates in mm on the 1.27 mm grid."""

    def __init__(self, sheet):
        self.s = sheet

    def U(self, key, ref, x, y, rot=0, mirror=None, value=None, f="r", note=None, dnp=False, in_bom=True,
          footprint=None, on_board=True):
        _, _, dval, dfp, pv, desc = CATALOG[key]
        lib = get_lib(key)
        props = {"Pin_Verified": pv, "Description": desc}
        if note:
            props["Notes"] = note
        p = self.s.add(lib, ref, value or dval, x, y, rot, mirror, footprint=footprint or dfp, props=props,
                       in_bom=in_bom, on_board=on_board, dnp=dnp, datasheet=lib.props.get("Datasheet", ("",))[0])
        {"r": p.fields_right, "l": p.fields_left, "a": p.fields_above, "b": p.fields_below,
         "high": lambda: p.fields_above(gap=2.54)}.get(f, lambda: p.fields_ic(f))()
        if mirror == "y" and f in ("top", "topright"):  # KiCad flips the justification of a mirrored symbol
            for fld in p.fields.values():
                fld.justify = " ".join({"left": "right", "right": "left"}.get(j, j) for j in fld.justify.split())
        if f in ("a", "high", "top", "topright"):      # schgen puts the two lines 1.6 mm apart: too tight to read
            p.fields["Reference"].y = round(p.fields["Reference"].y - 0.5, 4)
        elif f == "b":
            p.fields["Value"].y = round(p.fields["Value"].y + 0.5, 4)
        return p

    def Rv(self, ref, val, x, y, **kw):
        """Vertical resistor, upper pin at (x, y), lower pin 7.62 below."""
        return self.U("R", ref, x, y + 3.81, value=val, **kw)

    def Rh(self, ref, val, x, y, **kw):
        """Horizontal resistor, left pin at (x, y), right pin 7.62 to the right."""
        kw.setdefault("f", "a")
        return self.U("R", ref, x + 3.81, y, 90, value=val, **kw)

    def Cv(self, ref, val, x, y, **kw):
        return self.U("C", ref, x, y + 3.81, value=val, **kw)

    def pwr(self, name, x, y, rot=0):
        p = self.s.power(get_power(name), x, y, rot, True)
        if name in GROUNDS and name != "GND":   # schgen only knows GND: put the name on the ground side
            vx, vy = {0: (0, 1), 90: (1, 0), 180: (0, -1), 270: (-1, 0)}[rot]
            fld = p.fields["Value"]
            fld.x, fld.y = round(x + vx * (3.44 + text_width(name) / 2), 4), round(y + vy * 3.81, 4)
        return p

    def gnd(self, x, y, rot=0):
        return self.pwr("GND", x, y, rot)

    def flag(self, x, y):
        return self.pwr("PWR_FLAG", x, y)

    def w(self, *pts):
        self.s.wire(*pts)

    def lab(self, name, x, y, d="R"):
        self.s.label(name, x, y, {"R": 0, "L": 180, "U": 90, "D": 270}[d])

    def stub(self, sym, pin, name, length=5.08):
        x, y = sym.P(pin)
        dx, dy = sym.out(pin)
        ex, ey = round(x + dx * length, 4), round(y + dy * length, 4)
        self.w((x, y), (ex, ey))
        self.lab(name, ex, ey, {(1, 0): "R", (-1, 0): "L", (0, -1): "U", (0, 1): "D"}[(dx, dy)])

    def nc(self, sym, *pins):
        for pin in pins:
            self.s.nc_pin(sym, pin)

    def text(self, s, x, y, size=1.27, bold=False):
        for i, line in enumerate(s.split("\n")):
            self.s.text(line, x, y + i * 2.0 * size, size, "left top", bold)

    def block(self, x0, y0, x1, y1, title):
        self.s.rect(x0, y0, x1, y1, True)
        self.s.text(title, x0 + 1.27, y0 + 1.27, 1.9, "left top", True)

    def pull(self, ref, val, x, y, rail, net, **kw):
        """Pull-up: supply on top at (x, y), label below."""
        self.Rv(ref, val, x, y, **kw)
        self.pwr(rail, x, y)
        self.lab(net, x, y + 7.62, "D")

    def decap(self, ref, val, x, y, rail, gnd="GND", **kw):
        self.Cv(ref, val, x, y, **kw)
        self.pwr(rail, x, y)
        self.pwr(gnd, x, y + 7.62)

    def port(self, conn, rail, gnd, rail_pins, gnd_pins, side):
        """Tie supply pins of a connector together and put one supply and one ground symbol there.

        side -1: pins point left, 1: pins point right."""
        x0 = conn.P(rail_pins[0])[0]
        xr, xg = round(x0 + side * 5.08, 4), round(x0 + side * 5.08, 4)
        for pins, x, name in ((rail_pins, xr, rail), (gnd_pins, xg, gnd)):
            for p in pins:
                self.w(conn.P(p), (x, conn.P(p)[1]))
            self.w((x, conn.P(pins[0])[1]), (x, conn.P(pins[-1])[1]))
            y = conn.P(pins[0])[1] if name == rail else conn.P(pins[-1])[1]
            self.pwr(name, x, y, 0 if name == rail else (90 if side > 0 else 270))
        return xr


# ---------------------------------------------------------------- page 1: main board
def build_main(sh, sub_sheets):
    b = SB(sh)
    main_power(b)
    main_switches(b)
    main_waist(b)
    main_mcu(b)
    main_bumper(b)
    main_edge(b)
    main_misc(b, sub_sheets)


def main_power(b):
    b.block(15.24, 15.24, 190.5, 142.24, "1  Supply from base board A (W54) and 3.33 V buck")
    j1 = b.U("J07", "J1", 30.48, 50.8, mirror="y", value="GH1.25-7P_W54", f="topright",
             note="W54 (120 mm) from base-board-a J5, pin for pin")
    b.w(j1.P(2), (43.18, j1.P(2)[1]), (43.18, j1.P(1)[1]))
    y5 = j1.P(1)[1]
    b.w(j1.P(1), (91.44, y5))
    b.pwr("+5V", 48.26, y5)
    b.flag(55.88, y5)
    b.U("SMF5V", "D1", 64.77, y5 + 3.81, 270)
    b.gnd(64.77, y5 + 7.62)
    b.Cv("C1", "22u", 78.74, y5, footprint=C0805)
    b.gnd(78.74, y5 + 7.62)
    b.Cv("C2", "100n", 91.44, y5)
    b.w((91.44, y5 + 7.62), (107.95, y5 + 7.62))
    b.gnd(91.44, y5 + 7.62)
    b.flag(107.95, y5 + 7.62)
    b.w(j1.P(3), (43.18, j1.P(3)[1]), (43.18, j1.P(4)[1]))
    b.w(j1.P(4), (43.18, j1.P(4)[1]))
    b.gnd(43.18, j1.P(4)[1], 90)
    b.stub(j1, 5, "WAIST_SDA", 12.7)
    b.stub(j1, 6, "WAIST_SCL", 12.7)
    b.w(j1.P(7), (43.18, j1.P(7)[1]))
    b.gnd(43.18, j1.P(7)[1], 90)
    b.gnd(*j1.P("MP"))
    b.text("5 V current on J1: 0.60 A typical, 0.93 A maximum (tools/verify_sch.py),\n"
           "only while the firmware keeps the two half rings from ranging at the\n"
           "same time. All 12 multizone sensors at once need up to 1.35 A: the waist\n"
           "eFuse (1.20 A minimum) can trip and take base board A down with it.", 109.22, 27.94)

    u1 = b.U("TLV62569", "U1", 73.66, 99.06, f="top")
    yv, ys, yf = u1.P(4)[1], u1.P(3)[1], u1.P(5)[1]
    b.w((40.64, yv), u1.P(4))
    b.pwr("+5V", 40.64, yv)
    b.Cv("C3", "4.7u", 48.26, yv, footprint=C0603, note="Decoupling U1 pin 4 (VIN)")
    b.gnd(48.26, yv + 7.62)
    b.w(u1.P(1), (62.23, u1.P(1)[1]), (62.23, yv))
    b.gnd(*u1.P(2))
    l1 = b.U("L", "L1", 88.9, ys, 90, f="a")
    b.w(u1.P(3), l1.P(1))
    b.w(l1.P(2), (147.32, ys))
    b.Rv("R1", "100k 1%", 101.6, ys)
    b.Rv("R2", "22k 1%", 101.6, ys + 7.62)
    b.gnd(101.6, ys + 15.24)
    b.w(u1.P(5), (85.09, yf), (85.09, ys + 7.62), (101.6, ys + 7.62))
    b.Cv("C4", "22u", 114.3, ys, footprint=C0805)
    b.gnd(114.3, ys + 7.62)
    b.Cv("C5", "100n", 127.0, ys)
    b.gnd(127.0, ys + 7.62)
    b.flag(137.16, ys)
    b.pwr("+3V3", 147.32, ys)
    b.Rv("R8", "1k", 170.18, 88.9)
    b.pwr("+3V3", 170.18, 88.9)
    b.U("LED", "D2", 170.18, 100.33, note="Power LED")
    b.gnd(170.18, 104.14)
    b.text("VOUT = 0.6 V x (1 + 100k/22k) = 3.33 V, 2 A max; same circuit as base-board-a U3.\n"
           "J1 <-> base-board-a J5: 1-2 +5V, 3-4 GND, 5 I2C_SDA, 6 I2C_SCL, 7 GND, MP GND.\n"
           "7 pins on purpose: the 3.3 V collar cable W56 has 6, so 5 V cannot reach the sensors.", 20.32, 129.54)


def main_switches(b):
    b.block(15.24, 147.32, 190.5, 289.56, "2  Switched 3.3 V rails and collar ports (W56)")
    for i, (q, rpu, rs, cgs, cgd, rb, en, rail) in enumerate((
        ("Q1", "R17", "R18", "C22", "C28", "R19", "EN_COLLAR_N", "+3V3_C"),
        ("Q2", "R20", "R21", "C23", "C29", "R22", "EN_EDGE_N", "+3V3_E"),
    )):
        y = 182.88 + 58.42 * i
        t = b.U("PMOS", q, 73.66, y, f="r", note="High-side switch, off while the gate is not driven low")
        top = y - 10.16
        b.w((48.26, top), (t.P(2)[0], top), t.P(2))
        b.pwr("+3V3", t.P(2)[0], top)
        b.w((48.26, top), (48.26, y - 7.62))
        b.Rv(rpu, "10k", 48.26, y - 7.62, note="Gate pull-up: switch is off by default")
        b.w((60.96, top), (60.96, y - 7.62))
        b.Cv(cgs, "150n", 60.96, y - 7.62, note="Gate-source: keeps the switch off while 3.3 V comes up")
        b.Rh(rs, "2.2k", 34.29, y, f="b")
        b.w((41.91, y), t.P(1))
        b.w((31.75, y), (34.29, y))
        b.lab(en, 31.75, y, "L")
        yd = y + 10.16
        b.w(t.P(3), (t.P(3)[0], yd), (109.22, yd))
        b.Cv(cgd, "33n", 60.96, y, note="Gate-drain: sets the rise of the switched rail, see the note in this block")
        b.w((60.96, y + 7.62), (60.96, yd), (t.P(3)[0], yd))
        b.Rv(rb, "1k", 86.36, yd, note="Discharges the sensor capacitors when the switch opens")
        b.gnd(86.36, yd + 7.62)
        b.flag(97.79, yd)
        b.pwr(rail, 109.22, yd)
    b.text("GPIO9 / GPIO10 low = on. Off at reset: 10k to the source.\n"
           "The rail must rise faster than 12 V/ms (VL53L5CX datasheet, Table 6) but not at once: about 60 uF hang on it.\n"
           "33n gate-drain gives about 23 V/ms and 1.5 A for 0.15 ms (calculated). Switch on one rail at a time.\n"
           "To restart the sensors keep a rail off for 300 ms: 1k has to empty the capacitors.", 20.32, 270.51)
    for ref, y, half, gp in (("JC1", 182.88, "FRONT", "4/5"), ("JC2", 241.3, "REAR", "6/7")):
        j = b.U("J06", ref, 172.72, y, value="GH1.25-6P_W56", f="top", note="W56 to the %s collar half" % half.lower())
        b.port(j, "+3V3_C", "GND", (1, 2), (3, 4), -1)
        b.stub(j, 5, half + "_SDA", 13.97)
        b.stub(j, 6, half + "_SCL", 13.97)
        b.gnd(*j.P("MP"))
        b.text("%s half ring, GPIO%s (PIO I2C, 400 kHz)" % (half.capitalize(), gp), 129.54, y - 15.24)
    for i, (ref, net) in enumerate((("R13", "FRONT_SDA"), ("R14", "FRONT_SCL"), ("R15", "REAR_SDA"), ("R16", "REAR_SCL"))):
        b.pull(ref, "2.2k", 119.38 + 11.43 * i, 203.2, "+3V3_C", net,
               note="Pull-up on the switched rail: an unpowered sensor is not fed through its bus pins")


def main_waist(b):
    b.block(15.24, 294.64, 190.5, 403.86, "3  Waist I2C (target 0x30) and USB for flashing (DNP)")
    u5 = b.U("TPD4E", "U5", 63.5, 330.2, f="high", note="ESD for the waist I2C and the USB port")
    for pin, net in ((1, "USB_CON_DP"), (2, "USB_CON_DM"), (4, "WAIST_SDA"), (5, "WAIST_SCL")):
        b.stub(u5, pin, net)
    b.nc(u5, 6, 7, 9, 10)
    b.gnd(*u5.P(3))
    j2 = b.U("J04", "J2", 172.72, 332.74, value="GH1.25-4P_USB", f="a", dnp=True,
             note="DNP. Bench only: USB for flashing in BOOTSEL mode; pin 1 VBUS is not used, power comes from J1")
    b.nc(j2, 1)
    for ref, pin, net in (("R6", 2, "DM"), ("R7", 3, "DP")):
        x, y = j2.P(pin)
        b.w((149.86, y), (x, y))
        b.Rh(ref, "27", 142.24, y, f="a" if pin == 2 else "b")
        b.w((139.7, y), (142.24, y))
        b.lab("USB_" + net, 139.7, y, "L")
        b.lab("USB_CON_" + net, 151.13, y)
    b.w(j2.P(4), (j2.P(4)[0] - 2.54, j2.P(4)[1]))
    b.gnd(j2.P(4)[0] - 2.54, j2.P(4)[1], 270)
    b.gnd(*j2.P("MP"))
    b.text("The core board only reads one 32-byte block from address 0x30 on this bus (layout in the design notes).\n"
           "Other targets on the same bus: IMU 0x6A on base board A. Pull-ups sit on core board H (2.2k and 4.7k): none here.\n"
           "If this board loses 3.3 V while the bus stays up, its pins pull the waist bus low.\n"
           "USB: hold BOOTSEL while 5 V comes up. J2 is not fitted on the robot.", 20.32, 373.38)


def main_mcu(b):
    b.block(195.58, 15.24, 388.62, 289.56, "4  RP2040, flash, crystal (minimal system of the hardware design guide)")
    # Decoupling: one capacitor per supply pin
    caps = [("C%d" % (8 + i), "100n", "Decoupling U2 pin %d (IOVDD)" % p) for i, p in enumerate((1, 10, 22, 33, 42, 49))]
    caps += [("C14", "100n", "Decoupling U2 pin 48 (USB_VDD)"), ("C15", "100n", "Decoupling U2 pin 43 (ADC_AVDD)"), ("C16", "1u", "Decoupling U2 pin 44 (VREG_VIN)")]
    b.w((205.74, 30.48), (307.34, 30.48))
    b.w((205.74, 38.1), (307.34, 38.1))
    b.pwr("+3V3", 205.74, 30.48)
    b.gnd(205.74, 38.1)
    for i, (ref, val, note) in enumerate(caps):
        b.Cv(ref, val, 205.74 + 12.7 * i, 30.48, note=note)
    b.w((335.28, 30.48), (360.68, 30.48))
    b.w((335.28, 38.1), (360.68, 38.1))
    b.lab("DVDD_1V1", 335.28, 30.48, "L")
    b.gnd(335.28, 38.1)
    for i, (ref, val, note) in enumerate((("C17", "1u", "Decoupling U2 pin 45 (VREG_VOUT)"), ("C18", "100n", "Decoupling U2 pin 23 (DVDD)"),
                                          ("C19", "100n", "Decoupling U2 pin 50 (DVDD)"))):
        b.Cv(ref, val, 335.28 + 12.7 * i, 30.48, note=note)

    u2 = b.U("RP2040", "U2", 302.26, 127.0, f="split")
    ybar = u2.P(1)[1] - 2.54
    for pin in (1, 10, 22, 33, 42, 49, 48, 43, 44):
        b.w(u2.P(pin), (u2.P(pin)[0], ybar))
    b.w((u2.P(1)[0], ybar), (u2.P(44)[0], ybar))
    b.pwr("+3V3", u2.P(1)[0], ybar)
    for pin in (45, 23, 50):
        b.w(u2.P(pin), (u2.P(pin)[0], ybar))
    b.w((u2.P(45)[0], ybar), (u2.P(50)[0] + 5.08, ybar))
    b.lab("DVDD_1V1", u2.P(50)[0] + 5.08, ybar)
    b.gnd(*u2.P(57))
    b.gnd(*u2.P(19), 270)

    used = {0: "WAIST_SDA", 1: "WAIST_SCL", 2: "EDGE_SDA", 3: "EDGE_SCL", 4: "FRONT_SDA", 5: "FRONT_SCL",
            6: "REAR_SDA", 7: "REAR_SCL", 8: "MUX_RST_N", 9: "EN_COLLAR_N", 10: "EN_EDGE_N", 16: "DBG_TX", 17: "DBG_RX",
            25: "LED_STAT", 26: "ADC_FR", 27: "ADC_FL", 28: "ADC_RL", 29: "ADC_RR"}
    for g, p in sorted(build_lib.GPIO_PIN.items()):
        if g in used:
            b.stub(u2, p, used[g])
        else:
            b.nc(u2, p)
    for y, s in ((u2.P(2)[1], "I2C0 target 0x30"), (u2.P(4)[1], "I2C1, edge bus"),
                 (u2.P(6)[1], "PIO, front half"), (u2.P(8)[1], "PIO, rear half")):
        b.text(s, 345.44, y + 0.3)

    # Flash next to the QSPI pins
    u3 = b.U("FLASH", "U3", 228.6, u2.P(54)[1] - 1.27, f="topright")
    for fp, mp, net in ((1, 56, "QSPI_SS"), (5, 53, "QSPI_SD0"), (2, 55, "QSPI_SD1"), (3, 54, "QSPI_SD2"),
                        (7, 51, "QSPI_SD3"), (6, 52, "QSPI_SCLK")):
        b.w(u3.P(fp), u2.P(mp))
        b.lab(net, 250.19, u3.P(fp)[1])
    b.pwr("+3V3", *u3.P(8))
    b.gnd(*u3.P(4))
    b.decap("C20", "100n", 203.2, u3.P(8)[1] + 5.08, "+3V3", note="Decoupling U3 pin 8 (VCC)")

    # Crystal: XIN direct, XOUT through 1k
    xi, xo = u2.P(20), u2.P(21)
    y1 = b.U("XTAL", "Y1", 248.92, xi[1] + 10.16, f="r")
    b.w(xi, (231.14, xi[1]))
    b.w(y1.P(1), (248.92, xi[1]))
    b.Rh("R3", "1k", 267.97, xo[1], f="b", note="Limits the crystal drive level")
    b.w((275.59, xo[1]), xo)
    b.w((267.97, xo[1]), (266.7, xo[1]), (266.7, y1.P(3)[1] + 1.27), (248.92, y1.P(3)[1] + 1.27))
    b.w(y1.P(3), (248.92, y1.P(3)[1] + 1.27))
    b.Cv("C6", "15p", 231.14, xi[1], f="l", note="C0G")
    b.gnd(231.14, xi[1] + 7.62)
    b.Cv("C7", "15p", 248.92, y1.P(3)[1] + 1.27, f="r", note="C0G")
    b.gnd(248.92, y1.P(3)[1] + 8.89)
    b.w(y1.P(2), (y1.P(2)[0], y1.P(4)[1] + 2.54))
    b.gnd(y1.P(4)[0], y1.P(4)[1] + 2.54)

    for pin, net in ((26, "RUN"), (24, "SWCLK"), (25, "SWDIO"), (47, "USB_DP"), (46, "USB_DM")):
        b.stub(u2, pin, net)

    # Boot button, RUN pull-up, status LED
    b.Rh("R4", "1k", 215.9, 203.2)
    b.w((213.36, 203.2), (215.9, 203.2))
    b.lab("QSPI_SS", 213.36, 203.2, "L")
    sw = b.U("SW", "SW1", 233.68, 203.2, f="a", note="Hold while power comes up: the boot ROM starts as USB drive")
    b.w((223.52, 203.2), sw.P(1))
    b.w(sw.P(2), (243.84, 203.2), (243.84, 205.74))
    b.gnd(243.84, 205.74)
    b.pull("R5", "10k", 266.7, 195.58, "+3V3", "RUN")
    b.Rv("R9", "1k", 292.1, 195.58)
    b.lab("LED_STAT", 292.1, 195.58, "U")
    b.U("LED", "D3", 292.1, 207.01, value="BLUE", note="Status LED, driven by firmware")
    b.gnd(292.1, 210.82)

    b.text("I2C buses of this board (7-bit addresses):\n"
           "  waist   I2C0 target   0x30 (this board), IMU 0x6A on base board A\n"
           "  edge    I2C1          0x70 U4; one VL53L4CD 0x29 behind each of its 8 channels\n"
           "  front   PIO           0x71 on the ring; one VL53L5CX 0x29 behind each of 6 channels\n"
           "  rear    PIO           same as front, on its own bus\n"
           "Read with one channel open at a time: every open channel adds 4.7k pull-ups to the bus.\n"
           "Exception: load the VL53L5CX program (86 kB after every power-up) with all 6 channels open,\n"
           "both halves in parallel. One sensor after the other takes about 12 s; the core board waits 6 s.\n"
           "All open: 580 ohm, 5.8 mA; set the bus pins to 12 mA drive.\n"
           "\n"
           "Unused: GPIO11-15 and GPIO18-24. Firmware is not written yet.", 205.74, 233.68)


def main_bumper(b):
    b.block(195.58, 294.64, 388.62, 403.86, "5  Bumper loops FR / FL / RL / RR (ADC0-3)")
    for i, h in enumerate(HOODS):
        x, y = 208.28 + 45.72 * i, 320.04
        b.Rv("R%d" % (23 + i), "10k 1%", x, y - 7.62, note="Loop pull-up; the loop ends in 10k 1% to ground")
        b.pwr("+3V3", x, y - 7.62)
        b.w((x, y), (x + 10.16, y))
        b.lab("BUMP_" + h, x, y, "D")
        b.Rh("R%d" % (27 + i), "1k", x + 10.16, y)
        b.w((x + 17.78, y), (x + 25.4, y))
        b.Cv("C%d" % (24 + i), "100n", x + 22.86, y)
        b.gnd(x + 22.86, y + 7.62)
        b.lab("ADC_" + h, x + 25.4, y)
    u6 = b.U("TPD4E", "U6", 236.22, 361.95, f="high", note="ESD for the four bumper lines")
    for pin, h in ((1, "FR"), (2, "FL"), (4, "RL"), (5, "RR")):
        b.stub(u6, pin, "BUMP_" + h)
    b.nc(u6, 6, 7, 9, 10)
    b.gnd(*u6.P(3))
    b.text("Closed-circuit loop (page 3): normally closed switches in series, 10k at the far end.\n"
           "  untouched         3.3 V x 10k / 20k = 1.65 V\n"
           "  pressed or cut    3.3 V\n"
           "  shorted           0 V\n"
           "Anything outside 1.65 V counts as a hit. The ADC measures against\n"
           "the same 3.3 V, so the supply tolerance cancels out.\n"
           "Loop current 0.165 mA: switches need gold contacts.", 279.4, 350.52)


def main_edge(b):
    b.block(393.7, 15.24, 578.76, 289.56, "6  Edge bus: TCA9548A and hood ports (W55)")
    u4 = b.U("MUX", "U4", 431.8, 76.2, f="split")
    b.stub(u4, 23, "EDGE_SDA")
    b.stub(u4, 22, "EDGE_SCL")
    b.stub(u4, 3, "MUX_RST_N")
    b.w(u4.P(1), (u4.P(1)[0] - 2.54, u4.P(1)[1]), (u4.P(21)[0] - 2.54, u4.P(21)[1]), u4.P(21))
    b.w(u4.P(2), (u4.P(2)[0] - 2.54, u4.P(2)[1]))
    b.gnd(u4.P(2)[0] - 2.54, u4.P(2)[1], 270)
    b.pwr("+3V3", *u4.P(24))
    b.gnd(*u4.P(12))
    sd, sc = (4, 6, 8, 10, 13, 15, 17, 19), (5, 7, 9, 11, 14, 16, 18, 20)
    nets = ["%s_%s" % (h, s) for h in HOODS for s in "AB"]
    for ch, net in enumerate(nets):
        b.stub(u4, sd[ch], net + "_SDA")
        b.stub(u4, sc[ch], net + "_SCL")
    for i, h in enumerate(HOODS):
        rn = b.U("RN", "RN%d" % (1 + i), 505.46, 45.72 + 22.86 * i, f="a",
                 note="Channel pull-ups on the switched rail")
        for pin, net in ((1, "A_SDA"), (2, "A_SCL"), (3, "B_SDA"), (4, "B_SCL")):
            b.stub(rn, pin, "%s_%s" % (h, net), 2.54)
        xr = rn.P(8)[0] + 2.54
        for pin in (8, 7, 6, 5):
            b.w(rn.P(pin), (xr, rn.P(pin)[1]))
        b.w((xr, rn.P(8)[1]), (xr, rn.P(5)[1]))
        b.pwr("+3V3_E", xr, rn.P(8)[1])
        j = b.U("J08", "JH%d" % (1 + i), 561.34, 48.26 + 58.42 * i, value="GH1.25-8P_W55", f="top",
                note="W55 to hood %s: two edge satellites and the bumper loop" % h)
        x = j.P(1)[0]
        b.w(j.P(1), (x - 5.08, j.P(1)[1]))
        b.pwr("+3V3_E", x - 5.08, j.P(1)[1])
        for pin in (2, 8):
            b.w(j.P(pin), (x - 5.08, j.P(pin)[1]))
            b.gnd(x - 5.08, j.P(pin)[1], 270)
        for pin, net in ((3, h + "_A_SDA"), (4, h + "_A_SCL"), (5, h + "_B_SDA"), (6, h + "_B_SCL"), (7, "BUMP_" + h)):
            b.stub(j, pin, net, 13.97)
        b.gnd(*j.P("MP"))
    for i, (ref, val, net) in enumerate((("R10", "2.2k", "EDGE_SDA"), ("R11", "2.2k", "EDGE_SCL"), ("R12", "10k", "MUX_RST_N"))):
        b.pull(ref, val, 406.4 + 12.7 * i, 129.54, "+3V3", net)
    b.decap("C21", "100n", 444.5, 129.54, "+3V3", note="Decoupling U4 pin 24 (VCC)")
    b.text("Channel  sensor               EDGE bit\n"
           "   0     front right hood, a     0\n"
           "   1     front right hood, b     1\n"
           "   2     front left hood, a      2\n"
           "   3     front left hood, b      3\n"
           "   4     rear left hood, a       4\n"
           "   5     rear left hood, b       5\n"
           "   6     rear right hood, a      6\n"
           "   7     rear right hood, b      7\n"
           "a = clockwise side of the hood, b = counter-clockwise side,\n"
           "seen from above; looking out from the centre a is on the right.\n"
           "\n"
           "Channel pull-ups hang on +3V3_E: with Q2 off nothing feeds\n"
           "a stuck sensor. Close all channels (MUX_RST_N low) first.", 401.32, 167.64)


def main_misc(b, sub_sheets):
    b.block(393.7, 294.64, 578.76, 369.57, "7  Test points, holes and the other boards")
    tps = [("+5V", True), ("+3V3", True), ("+3V3_C", True), ("+3V3_E", True), ("GND", True), ("SWCLK", False),
           ("SWDIO", False), ("GND", True), ("RUN", False), ("DBG_TX", False), ("DBG_RX", False)]
    for i, (net, rail) in enumerate(tps):
        x = 403.86 + 16.51 * i
        note = {5: "SWD clock", 6: "SWD data", 7: "SWD ground", 9: "UART0 TX", 10: "UART0 RX"}.get(i)
        b.U("TP", "TP%d" % (i + 1), x, 309.88, value=net, f="a", in_bom=False, note=note)
        b.w((x, 309.88), (x, 313.69))
        if rail:
            b.pwr(net, x, 313.69, 0 if net == "GND" else 180)
        else:
            b.lab(net, x, 313.69, "D")
    for i in range(4):
        h = b.U("HOLE", "H%d" % (i + 1), 406.4 + 19.05 * i, 340.36, f="r", in_bom=False,
                note="Outline, hole size and pitch come from CAD before layout")
        b.nc(h, 1)
    for i, (child, name, page) in enumerate(sub_sheets):
        b.s.sheet_syms.append(SheetSymbol(b.s, child, name, 485.14 + 46.99 * i, 334.01, 40.64, 15.24, page))
    b.text("Main board x1. Page 2: half ring x2 and multizone satellite x12.\n"
           "Page 3: edge satellite x8 and bumper loop x4. Each is its own PCB\n"
           "or harness; the pages share no nets, only cables W55 and W56.", 401.32, 355.6)


# ---------------------------------------------------------------- page 2: collar
def build_collar(sh):
    b = SB(sh)
    b.block(15.24, 15.24, 281.94, 246.38, "1  Collar half ring (x2 per robot, the same board front and rear)")
    j = b.U("J06", "J201", 30.48, 50.8, mirror="y", value="GH1.25-6P_W56", f="topright", note="W56 from JC1 or JC2, pin for pin")
    b.port(j, "RING_3V3", "RING_GND", (1, 2), (3, 4), 1)
    b.stub(j, 5, "RING_SDA", 20.32)
    b.stub(j, 6, "RING_SCL", 20.32)
    b.w(j.P("MP"), (j.P("MP")[0], j.P("MP")[1] + 2.54))
    b.pwr("RING_GND", j.P("MP")[0], j.P("MP")[1] + 2.54)
    # Supply flags
    b.w((86.36, 45.72), (96.52, 45.72))
    b.pwr("RING_3V3", 86.36, 45.72)
    b.flag(96.52, 45.72)
    b.w((86.36, 55.88), (96.52, 55.88))
    b.pwr("RING_GND", 86.36, 55.88)
    b.flag(96.52, 55.88)

    u = b.U("MUX", "U201", 66.04, 106.68, f="split")
    b.stub(u, 23, "RING_SDA")
    b.stub(u, 22, "RING_SCL")
    b.stub(u, 3, "RING_RST_N")
    b.w(u.P(1), (u.P(1)[0] - 2.54, u.P(1)[1]))
    b.pwr("RING_3V3", u.P(1)[0] - 2.54, u.P(1)[1], 90)
    b.w(u.P(2), (u.P(2)[0] - 2.54, u.P(2)[1]), (u.P(21)[0] - 2.54, u.P(21)[1]), u.P(21))
    b.pwr("RING_GND", u.P(21)[0] - 2.54, u.P(21)[1], 270)
    b.pwr("RING_3V3", *u.P(24))
    b.pwr("RING_GND", *u.P(12))
    sd, sc = (4, 6, 8, 10, 13, 15), (5, 7, 9, 11, 14, 16)
    for ch in range(6):
        b.stub(u, sd[ch], "C%d_SDA" % ch)
        b.stub(u, sc[ch], "C%d_SCL" % ch)
    b.nc(u, 17, 18, 19, 20)
    b.pull("R201", "10k", 33.02, 149.86, "RING_3V3", "RING_RST_N", note="Mux reset is not used: power-cycle with Q1 instead")
    b.decap("C201", "100n", 55.88, 149.86, "RING_3V3", "RING_GND", note="Decoupling U201 pin 24 (VCC)")

    for i in range(3):
        rn = b.U("RN", "RN%d" % (201 + i), 134.62, 60.96 + 30.48 * i, f="a")
        a, c = 2 * i, 2 * i + 1
        for pin, net in ((1, "C%d_SDA" % a), (2, "C%d_SCL" % a), (3, "C%d_SDA" % c), (4, "C%d_SCL" % c)):
            b.stub(rn, pin, net, 2.54)
        xr = rn.P(8)[0] + 2.54
        for pin in (8, 7, 6, 5):
            b.w(rn.P(pin), (xr, rn.P(pin)[1]))
        b.w((xr, rn.P(8)[1]), (xr, rn.P(5)[1]))
        b.pwr("RING_3V3", xr, rn.P(8)[1])

    where = ("lower 1", "lower 2", "lower 3", "lower 4", "upper 1", "upper 2")
    for ch in range(6):
        y = 45.72 + 35.56 * ch
        p = b.U("PAD5", "J%d" % (202 + ch), 256.54, y, value="PAD_5P", f="a",
                note="Wires to satellite %d (%s row), pads in the order of J251" % (ch + 1, where[ch].split()[0]))
        x = p.P(1)[0]
        b.w(p.P(1), (x - 5.08, p.P(1)[1]))
        b.pwr("RING_3V3", x - 5.08, p.P(1)[1])
        b.w(p.P(2), (x - 5.08, p.P(2)[1]))
        b.pwr("RING_GND", x - 5.08, p.P(2)[1], 270)
        b.stub(p, 3, "C%d_SDA" % ch, 19.05)
        b.stub(p, 4, "C%d_SCL" % ch, 19.05)
        b.w((x - 27.94, p.P(5)[1]), p.P(5))
        b.Rh("R%d" % (202 + ch), "10k", x - 35.56, p.P(5)[1], f="b", note="LPn high: I2C enabled")
        b.pwr("RING_3V3", x - 35.56, p.P(5)[1], 90)
        b.text("ch %d, %s" % (ch, where[ch]), 264.16, y - 1.27)
    b.text("Address 0x71 (A0 high, A1 and A2 low). Front and rear half sit on separate buses,\n"
           "so both boards are identical.\n"
           "Channels 0-3: lower row, one sensor every 45 deg, about 20 deg down.\n"
           "Channels 4-5: upper row, one every 90 deg, about 52 deg up.\n"
           "Channels run counter-clockwise; exact angles come from CAD. Channels 6-7 unused.\n"
           "Do not range both half rings at the same time (5 V budget on page 1).", 20.32, 190.5)

    b.block(287.02, 15.24, 403.86, 246.38, "2  VL53L5CX satellite (x12 per robot)")
    p = b.U("PAD5", "J251", 299.72, 53.34, mirror="y", value="PAD_5P", f="a", note="Wires to J202-J207 of the half ring")
    x = p.P(1)[0]
    b.w(p.P(1), (x + 5.08, p.P(1)[1]))
    b.pwr("TOF_3V3", x + 5.08, p.P(1)[1])
    b.w(p.P(2), (x + 5.08, p.P(2)[1]))
    b.pwr("TOF_GND", x + 5.08, p.P(2)[1], 90)
    for pin, net in ((3, "TOF_SDA"), (4, "TOF_SCL"), (5, "TOF_LPN")):
        b.stub(p, pin, net, 19.05)
    b.w((345.44, 48.26), (355.6, 48.26))
    b.pwr("TOF_3V3", 345.44, 48.26)
    b.flag(355.6, 48.26)
    b.w((345.44, 58.42), (355.6, 58.42))
    b.pwr("TOF_GND", 345.44, 58.42)
    b.flag(355.6, 58.42)

    u = b.U("TOF", "U251", 345.44, 116.84, f="topright", note="x12 per robot. Exposed pad B4 needs thermal vias")
    xl = u.P("B1")[0] - 2.54
    for pin in ("B1", "B7", "A4"):
        b.w(u.P(pin), (xl, u.P(pin)[1]))
    b.w((xl, u.P("B1")[1]), (xl, u.P("A4")[1]))
    b.pwr("TOF_3V3", xl, u.P("B1")[1])
    b.stub(u, "C2", "TOF_RSVD6", 2.54)
    b.nc(u, "C5")
    for pin, net in (("C3", "TOF_SDA"), ("C4", "TOF_SCL"), ("A5", "TOF_LPN"), ("A3", "TOF_INT"), ("A1", "TOF_RST")):
        b.stub(u, pin, net)
    yg = u.P("B4")[1] + 2.54
    for pin in ("C1", "C7", "B4", "A2", "A6", "A7", "C6"):
        b.w(u.P(pin), (u.P(pin)[0], yg))
    b.w((u.P("C1")[0], yg), (u.P("C6")[0], yg))
    b.pwr("TOF_GND", u.P("B4")[0], yg)
    for i, (ref, val, fp, note) in enumerate((("C251", "4.7u", C0603, "Decoupling U251 pin B1 (AVDD), also pad B7"), ("C252", "100n", None, "Decoupling U251 pin B7 (AVDD), also pad B1"),
                                              ("C253", "100n", None, "Decoupling U251 pin A4 (IOVDD)"))):
        b.decap(ref, val, 299.72 + 20.32 * i, 167.64, "TOF_3V3", "TOF_GND", footprint=fp, note=note)
    b.pull("R251", "47k", 299.72, 195.58, "TOF_3V3", "TOF_LPN", note="Keeps LPn high if its wire breaks")
    b.pull("R252", "47k", 320.04, 195.58, "TOF_3V3", "TOF_INT", note="Open-drain output, not used by the board")
    b.pull("R253", "47k", 340.36, 195.58, "TOF_3V3", "TOF_RSVD6")
    b.Rv("R254", "47k", 360.68, 195.58, note="I2C_RST is active high: low = running")
    b.lab("TOF_RST", 360.68, 195.58, "U")
    b.pwr("TOF_GND", 360.68, 203.2)
    b.text("AVDD and IOVDD both on 3.3 V (3.0 V minimum at the pins). While ranging\n"
           "95 mA typical, 130 mA maximum per sensor (ST DS13754 Rev 2, Table 12).\n"
           "Address 0x29 after power-up; the mux channel tells the sensors apart.", 292.1, 228.6)


# ---------------------------------------------------------------- page 3: edge satellite and bumper loop
def build_edge(sh):
    b = SB(sh)
    b.block(12.7, 12.7, 172.72, 157.48, "1  Edge satellite VL53L4CD (x8 per robot, two in each wheel hood)")
    p = b.U("PAD4", "J301", 27.94, 45.72, mirror="y", value="PAD_4P", f="a",
            note="Wires from W55: satellite a uses cores 1-4, satellite b cores 1, 2, 5, 6")
    x = p.P(1)[0]
    b.w(p.P(1), (55.88, p.P(1)[1]))
    b.pwr("EDGE_3V3", x + 5.08, p.P(1)[1])
    b.flag(55.88, p.P(1)[1])
    b.w(p.P(2), (55.88, p.P(2)[1]))
    b.w((55.88, p.P(2)[1]), (55.88, 58.42), (66.04, 58.42))
    b.pwr("EDGE_GND", 55.88, 58.42)
    b.flag(66.04, 58.42)
    b.stub(p, 3, "SAT_SDA")
    b.stub(p, 4, "SAT_SCL")

    u = b.U("EDGE", "U301", 114.3, 60.96, f="topright", note="x8 per robot")
    xl = u.P(1)[0] - 2.54
    b.w(u.P(1), (xl, u.P(1)[1]), (xl, u.P(11)[1]), u.P(11))
    b.pwr("EDGE_3V3", xl, u.P(1)[1])
    b.nc(u, 8, 7)
    b.stub(u, 9, "SAT_SDA")
    b.stub(u, 10, "SAT_SCL")
    b.stub(u, 5, "SAT_XSHUT")
    yg = u.P(4)[1] + 2.54
    for pin in (2, 3, 4, 6, 12):
        b.w(u.P(pin), (u.P(pin)[0], yg))
    b.w((u.P(2)[0], yg), (u.P(12)[0], yg))
    b.pwr("EDGE_GND", u.P(4)[0], yg)
    b.decap("C301", "4.7u", 25.4, 88.9, "EDGE_3V3", "EDGE_GND", footprint=C0603, note="Decoupling U301 pin 11 (AVDD), bulk for pin 1")
    b.decap("C302", "100n", 45.72, 88.9, "EDGE_3V3", "EDGE_GND", note="Decoupling U301 pin 1 (AVDDVCSEL)")
    b.pull("R301", "10k", 66.04, 88.9, "EDGE_3V3", "SAT_XSHUT", note="Sensor on whenever it has power")
    b.text("Two satellites per hood at v = +/-63 mm, z about 70 mm, tilted 30 deg outward; they look at the\n"
           "floor about 258 mm from the robot centre, outside the wheels.\n"
           "Main board JH1-JH4: 1 3.3 V, 2 GND, 3-4 SDA/SCL of satellite a, 5-6 SDA/SCL of satellite b,\n"
           "7 bumper loop, 8 ground of the loop.\n"
           "Address 0x29 after power-up; each satellite has its own channel of U4.\n"
           "While ranging 22 mA typical, 24 mA maximum, 40 mA peak (ST DS13812 Rev 8, Table 14).\n"
           "GPIO1 is an open-drain output and stays open: the main board polls.", 17.78, 121.92)

    b.block(177.8, 12.7, 284.48, 157.48, "2  Bumper loop (x4 per robot, wiring in the hood)")
    j = b.U("JOINT", "J351", 193.04, 45.72, mirror="y", f="topright", on_board=False, note="Cores 7 and 8 of W55")
    b.w(j.P(1), (208.28, j.P(1)[1]))
    s1 = b.U("SWNC", "SW351", 213.36, j.P(1)[1], f="a", on_board=False)
    s2 = b.U("SWNC", "SW352", 238.76, j.P(1)[1], f="a", on_board=False, note="Number of switches from CAD; all in series")
    b.w(j.P(1), s1.P(1))
    b.w(s1.P(2), s2.P(1))
    b.w(s2.P(2), (259.08, j.P(1)[1]))
    b.U("R", "R351", 259.08, j.P(1)[1] + 3.81, value="10k 1%", f="r", on_board=False, footprint="",
        note="End resistor at the far end of the loop, leaded, in heat-shrink")
    b.w((259.08, j.P(1)[1] + 7.62), (259.08, 58.42), (200.66, 58.42), (200.66, j.P(2)[1]), j.P(2))
    b.text("No PCB: the parts sit in the hood wiring. The drawing\n"
           "shows two switches as an example.\n"
           "\n"
           "The resistor must be behind the last switch. Then a cut\n"
           "wire, an open switch or a pulled plug all read 3.3 V, and\n"
           "a pinched cable reads 0 V: every fault looks like a hit,\n"
           "never like a free path.\n"
           "\n"
           "Loop current is 0.165 mA, below the 1 mA reference\n"
           "minimum of typical gold-contact micro switches. A dirty\n"
           "contact reads high and stops the robot, so it fails to\n"
           "the safe side; check it on the first hood.", 182.88, 76.2)


def renumber_power(sheet, base):
    n = 0
    for s in sheet.symbols:
        if s.base_ref.startswith("#"):
            n += 1
            s.ref = "%s%04d" % ("#FLG" if s.lib.name == "PWR_FLAG" else "#PWR", base + n)
            s.fields["Reference"].value = s.ref


def _write(name, text):
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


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
    _write(PROJECT + ".kicad_pro", json.dumps(pro, indent=2, ensure_ascii=False) + "\n")
    row = '(%s_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/lib/%s")(options "")(descr "%s"))\n)\n'
    _write("sym-lib-table", row % ("sym", SYM_LIB_NAME, SYM_LIB_NAME + ".kicad_sym",
                                   "RWC-H1A guard board symbols (0 TBD-PINOUT)"))
    _write("fp-lib-table", row % ("fp", SYM_LIB_NAME, SYM_LIB_NAME + ".pretty",
                                  "RWC-H1A guard board original CERN-OHL-W-2.0 footprints"))


def write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def main():
    lib_syms = build_lib.build(SYM_LIB_PATH, CORE_BOARD_DIR)
    _LIB_CACHE.clear()
    pr = Project(PROJECT, DATE, REV, COMPANY)
    root = Sheet(pr, PROJECT + ".kicad_sch", TITLE, "A2",
                 {**NOTICE, 3: "Page 1: sensing main board (x1), next to base board A"})
    collar = Sheet(pr, "collar_half_ring.kicad_sch", "Collar half ring and VL53L5CX satellite", "A3",
                   {**NOTICE, 3: "Page 2: half ring (x2) and multizone satellite (x12)"})
    edge = Sheet(pr, "edge_satellite.kicad_sch", "Edge satellite and bumper loop", "A4",
                 {**NOTICE, 3: "Page 3: VL53L4CD satellite (x8) and bumper loop wiring (x4)"})
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid
    build_main(root, ((collar, "Collar_Half_Ring", 2), (edge, "Edge_Satellite", 3)))
    for child, sym in zip((collar, edge), root.sheet_syms):
        pr.paths[child.file] = "/%s/%s" % (root.uuid, sym.uuid)
    build_collar(collar)
    build_edge(edge)

    total_lint = 0
    for i, sheet in enumerate((root, collar, edge)):
        renumber_power(sheet, 200 * i)
        _write(sheet.file, sheet.to_text())
        probs = lint(sheet)
        total_lint += len(probs)
        print("sheet %-28s lint=%d" % (sheet.file, len(probs)))
        for p in probs:
            print("  LINT: " + p)
    write_project()

    exp = os.path.join(OUT, "exports")
    os.makedirs(exp, exist_ok=True)
    draw_svg.write_block_diagram(os.path.join(exp, "block-diagram.svg"), BANNER, REV)
    import verify_sch  # noqa: E402

    data = verify_sch.flatten_project(OUT)
    tables = verify_sch.build_export_tables(data)
    for name, header, rows in zip(verify_sch.EXPORT_FILES, verify_sch.EXPORT_HEADERS, tables):
        write_csv(os.path.join(exp, name), header, rows)
    print("built lib_syms=%d pinout=%d netlist=%d bom_lines=%d total_lint=%d"
          % (len(lib_syms), len(tables[0]), len(tables[1]), len(tables[2]), total_lint))
    return 1 if total_lint else 0


if __name__ == "__main__":
    sys.exit(main())
