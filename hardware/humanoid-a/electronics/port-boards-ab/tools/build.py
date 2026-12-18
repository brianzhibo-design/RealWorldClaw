"""Generate RWC-H1A A/B 15-pin H-Interface Port Boards KiCad 10 draft (stdlib only).

Run:
    python3 -B tools/build.py

Outputs:
    lib/RWC_Port_AB.kicad_sym
    sym-lib-table
    port-boards-ab.kicad_pro
    port-boards-ab.kicad_sch    page 1 (A3): mated-pair overview & provisional 15-pin map
    port_a_host.kicad_sch       page 2 (A3): A-side host port board (4-layer 2 oz ENIG)
    port_b_module.kicad_sch     page 3 (A3): B-side module pad board set (3-piece stack)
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
from schgen import Project, Sheet, SheetSymbol, lint  # noqa: E402

schgen.NS = uuid.UUID("7f31c8b2-9a4e-52d1-8c06-1b4d6e9a2c38")

OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get(
    "CORE_BOARD_DIR",
    os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board")),
)
SYM_LIB_PATH = os.path.join(OUT, "lib", "RWC_Port_AB.kicad_sym")

PROJECT = "port-boards-ab"
SYM_LIB_NAME = "RWC_Port_AB"
DATE = "2026-12-18"
REV = "AB-draft-0.2"
COMPANY = "RealWorldClaw"
TITLE = "RealWorldClaw RWC-H1A A/B 15-Pin Port Boards"
BANNER = (
    "SCHEMATIC ONLY (KiCad 10.0.9 ERC PASS, 0 TBD-PINOUT; 15-pin XY/order provisional) — "
    "NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize."
)

HEAD = 1.9
NOTE = 1.27

CATALOG = {
    "R": ("emb", "Device:R", "0R", "Resistor_SMD:R_0402_1005Metric",
          "verified-core-board-lib", "Resistor / jumper"),
    "TP": ("emb", "Connector:TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm",
           "verified-core-board-lib", "Test pad"),
    "HOLE": ("emb", "Mechanical:MountingHole_Pad", "P05_6mm", "MountingHole:MountingHole_3.2mm_M3_Pad",
             "verified-core-board-lib", "Stop standoff pad (SMTSO3060 6.0 mm, electrically isolated)"),
    "SMF5V": ("emb", "Diode:SMF5V0A", "SMF5.0A", "Diode_SMD:D_SOD-123F",
              "verified-core-board-lib", "5 V TVS diode"),
    "ESD5Z": ("emb", "Diode:ESD5Zxx", "ESD5Z6.0T1G", "Diode_SMD:D_SOD-523",
              "verified-core-board-lib", "Unidirectional 6 V ESD diode (verify 14 V fault requirement)"),
    "TPD4E": ("emb", "Power_Protection:TPD4E05U06DQA", "TPD4E05U06DQAR",
              "Package_SON:USON-10_2.5x1.0mm_P0.5mm", "verified-core-board-lib",
              "4-ch 0.5 pF ESD array (USB D+/D- + I2C SDA/SCL)"),
    # Project-local symbols (lib/RWC_Port_AB.kicad_sym)
    "SMF15": ("loc", "SMF15A", "SMF15A", "Diode_SMD:D_SOD-123F",
              "verified-datasheet", "15 V unidirectional TVS diode (Vishay Doc 85881, VRWM=15 V, VC=24.4 V)"),
    "POGO15": ("loc", "H_Pogo_15P_A", "H_POGO_15P",
               build_lib.FP_LIB + ":" + build_lib.FP_POGO_15P,
               "provisional-mech-interface", "6x Mill-Max 0853-0 + 8x 0907-1 + 1x 0907-0 short DET (provisional XY/numbering)"),
    "PAD15": ("loc", "H_Pad_15P_B", "H_PAD_15P",
              build_lib.FP_LIB + ":" + build_lib.FP_PAD_15P,
              "provisional-mech-interface", "15x ENIG pads + 3x P08 0.5 mm copper target on GND_1..3 (provisional XY/numbering)"),
    "SW_PB": ("loc", "SW_Micro_NC_D2F", "D2F-01F",
              build_lib.FP_LIB + ":" + build_lib.FP_SW_D2F,
              "verified-datasheet", "Omron D2F-01F pre-break NC microswitch (0.1 A 30 VDC gold crossbar, 1=COM 2=NO 3=NC)"),
    "DS28E07": ("loc", "DS28E07", "DS28E07P+", "Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm",
                "verified-datasheet", "Optional 1-Wire 1 Kb EEPROM TSOC-6 (Maxim 19-5788; DNP on active module boards)"),
    "J2X3": ("loc", "Conn_02x03", "PAD_6P_PWR",
             build_lib.FP_LIB + ":" + build_lib.FP_REAR_6P,
             "generic-connector-draft", "6-pin rear power solder-pad bank (matches Mini-Fit Jr. 6P)"),
    "J08": ("loc", "Conn_01x08", "PAD_8P_SIG",
            build_lib.FP_LIB + ":" + build_lib.FP_REAR_8P,
            "generic-connector-draft", "8-pin rear signal solder-pad bank (matches GH1.25-8P)"),
    "J10M": ("loc", "Conn_01x10_MountingPin", "GH1.25-10P",
             "Connector_JST:JST_GH_BM10B-GHS-TBT_1x10-1MP_P1.25mm_Vertical",
             "generic-connector-draft", "GH1.25-10P signal connector (matches Core Board H J10B-J13B)"),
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
        if name == "PWR_FLAG":
            _LIB_CACHE[k] = load_from_embedded(CORE_BOARD_DIR, "power:PWR_FLAG")
        else:
            _LIB_CACHE[k] = load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, name)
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
          in_bom=True, on_board=True, dnp=False):
        return self._add(key, ref, x, y, rot, mirror, value=value, note=note,
                         f=f, in_bom=in_bom, on_board=on_board, dnp=dnp)

    def Rv(self, ref, val, x, ytop, f="r", note=None, dnp=False):
        return self._add("R", ref, x, ytop + 3.81, 0, value=val, note=note, f=f, dnp=dnp)

    def Dv(self, key, ref, x, ytop, f="r", note=None):
        return self._add(key, ref, x, ytop + 3.81, 270, note=note, f=f)

    def pwr(self, name, x, y, rot=0):
        return self.s.power(get_power(name), x, y, rot, True)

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
            self.pwr(net, x, y + 3.81, rot=0 if net.endswith("GND") else 180)
        else:
            self.lab(net, x, y + 3.81, "D")


def build_root(sh, sh_a, sh_b):
    b = SB(sh)
    b.block(15.24, 15.24, 403.86, 236.22, "RWC-H1A A/B 15-Pin H-Interface Port Boards — Mated Pair Overview")
    sa = SheetSymbol(sh, sh_a, "A_Side_Host_Board", 33.02, 50.8, 101.6, 114.3, 2)
    sb = SheetSymbol(sh, sh_b, "B_Side_Module_Board", 284.48, 50.8, 101.6, 114.3, 3)
    sh.sheet_syms.extend([sa, sb])
    b.text("HOST SIDE (1.6 mm, 4L 2 oz ENIG)\n6 pcs/robot + 4 spare\nMatches Core Board H J10A/B-J13A/B\n"
           "W11-W13 (or wrist W36)", 35.56, 175.26)
    b.text("MODULE SIDE (3-piece pad set)\nB1: 1.0 mm signal pad board\nB2: 1.6 mm 2 oz power pad board\n"
           "B3: 0.4 mm ENIG rim (0 nets)", 287.02, 175.26)
    lines = ["AIR GAP — 15-PIN MATING PLANE (PROVISIONAL)", "PR-001 3.1 unnumbered; freeze w/ PCB/CAD:", ""]
    for pnum, pname, note in build_lib.H15_PINS:
        lines.append("  Pin %2s : %-8s (%s)" % (pnum, pname, note))
    lines += [
        "", "Two separate PCBs (A_* and B_* are disjoint nets).",
        "USB_GND is strictly isolated from GND on both PCBs.",
        "Servo BUS = 1-wire 1 Mbps half-duplex TTL (NOT RS485 A/B).",
    ]
    b.text("\n".join(lines), 144.78, 45.72)
    return sa, sb


def build_a_side(sh):
    b = SB(sh)
    # 1: Cable-side headers (JA1 6P power pads, JA2 GH1.25-10P)
    b.block(15.24, 15.24, 127.0, 236.22, "1  Host Cable (JA1/JA2 -> J10A/B-J13A/B)")
    ja1 = b.U("J2X3", "JA1", 40.64, 53.34, mirror="y", value="PAD_6P_W11", f="a",
              note="6 rear solder pads inside Phi14 hole; matches Core Board H J10A-J13A (Mini-Fit 6P)")
    for pin in (1, 2):
        px, py = ja1.P(pin)
        b.w((px, py), (px + 7.62, py))
    b.w((ja1.P(1)[0] + 7.62, ja1.P(1)[1]), (ja1.P(2)[0] + 7.62, ja1.P(2)[1]))
    b.pwr("A_12V", ja1.P(1)[0] + 7.62, ja1.P(1)[1])
    b.flag(ja1.P(1)[0] + 7.62, ja1.P(1)[1] + 1.27)
    b.w(ja1.P(3), (ja1.P(3)[0] + 12.7, ja1.P(3)[1]))
    b.pwr("A_5V", ja1.P(3)[0] + 12.7, ja1.P(3)[1], rot=270)
    b.flag(ja1.P(3)[0] + 10.16, ja1.P(3)[1])
    for pin in (4, 5, 6):
        px, py = ja1.P(pin)
        b.w((px, py), (px + 7.62, py))
    b.w((ja1.P(4)[0] + 7.62, ja1.P(4)[1]), (ja1.P(6)[0] + 7.62, ja1.P(6)[1]))
    b.pwr("A_GND", ja1.P(6)[0] + 7.62, ja1.P(6)[1])
    b.flag(ja1.P(6)[0] + 10.16, ja1.P(6)[1])
    b.w((ja1.P(6)[0] + 7.62, ja1.P(6)[1]), (ja1.P(6)[0] + 10.16, ja1.P(6)[1]))

    ja2 = b.U("J10M", "JA2", 40.64, 137.16, mirror="y", value="GH1.25-10P_W11", f="a",
              note="Matches Core Board H J10B-J13B 1:1 (pin 9 SPARE NC)")
    for pin, net in (
        (1, "A_USB_DP"), (2, "A_USB_DN"), (3, "A_USB_GND"), (4, "A_BUS"),
        (5, "A_ID"), (6, "A_DET"), (7, "A_SDA"), (8, "A_SCL"), (10, "A_PREBREAK"),
    ):
        b.stub_lab(ja2, pin, net, 10.16)
    b.nc(ja2, 9)
    b.pwr("A_GND", *ja2.P("MP"))

    b.text("Wrist W36 uses Mini-Fit 4P\n(1x12V, 2xGND, 1x5V) bridged\nacross same A_12V/A_GND pours.", 20.32, 198.12)

    # 2: Local ESD / TVS & Pre-break microswitch
    b.block(134.62, 15.24, 274.32, 236.22, "2  Local ESD/TVS & Pre-Break Switch (P07)")
    b.Dv("SMF15", "DA1", 154.94, 43.18, f="r")
    b.pwr("A_12V", 154.94, 43.18)
    b.pwr("A_GND", 154.94, 50.8)
    b.Dv("SMF5V", "DA2", 187.96, 43.18, f="r")
    b.pwr("A_5V", 187.96, 43.18)
    b.pwr("A_GND", 187.96, 50.8)

    for i, (ref, net) in enumerate((
        ("DA3", "A_BUS"), ("DA4", "A_ID"), ("DA5", "A_DET"), ("DA6", "A_PREBREAK"),
    )):
        dx = 149.86 + i * 27.94
        b.Dv("ESD5Z", ref, dx, 78.74, f="r")
        b.lab(net, dx, 78.74, "U")
        b.pwr("A_GND", dx, 86.36)

    ua1 = b.U("TPD4E", "UA1", 177.8, 121.92, f="top")
    for pin, net in ((1, "A_USB_DP"), (2, "A_USB_DN"), (4, "A_SDA"), (5, "A_SCL")):
        b.stub_lab(ua1, pin, net, 7.62)
    for pin in (6, 7, 9, 10):
        b.nc(ua1, pin)
    b.pwr("A_GND", *ua1.P(3))
    b.pwr("A_GND", *ua1.P(8), rot=180)

    # Pre-break NC microswitch SWA1 (Omron D2F-01F: 1=COM, 2=NO NC, 3=NC->A_GND) + DNP bypass jumper RA1
    swa = b.U("SW_PB", "SWA1", 167.64, 165.1, f="top",
              note="P07 Omron D2F-01F (1=COM, 2=NO unused, 3=NC): closed when locked, opens BEFORE unlatching")
    b.stub_lab(swa, 1, "A_PREBREAK", 7.62)
    b.nc(swa, 2)
    b.w(swa.P(3), (swa.P(3)[0] + 5.08, swa.P(3)[1]))
    b.pwr("A_GND", swa.P(3)[0] + 5.08, swa.P(3)[1])
    b.Rv("RA1", "0R_DNP", 218.44, 160.02, f="r", dnp=True,
         note="DNP bypass jumper for bench testing without P07 switch")
    b.lab("A_PREBREAK", 218.44, 160.02, "U")
    b.pwr("A_GND", 218.44, 167.64)

    # Stop standoffs HA1-HA4 (isolated NC per design-notes!) + test points TPA1-TPA4
    for i in range(1, 5):
        hx = 149.86 + (i - 1) * 15.24
        h = b.U("HOLE", "HA%d" % i, hx, 198.12, f="a", in_bom=False,
                note="P05 6.0 mm stop standoff; DO NOT connect pad to any net")
        b.nc(h, 1)
    for i, (ref, net, is_r) in enumerate((
        ("TPA1", "A_12V", True), ("TPA2", "A_5V", True),
        ("TPA3", "A_DET", False), ("TPA4", "A_PREBREAK", False),
    )):
        b.tp(ref, net, 213.36 + i * 15.24, 198.12, is_rail=is_r)

    b.text("HA1-HA4 pads intentionally NC (no net).\nA_USB_GND isolated from A_GND.\n"
           "6 V ESD shown; 14 V fault tolerance pending review.", 139.7, 215.9)

    # 3: 15-pin spring-pin array PA1
    b.block(281.94, 15.24, 403.86, 236.22, "3  15-Pin Pogo Array PA1 (PROVISIONAL)")
    pa1 = b.U("POGO15", "PA1", 347.98, 106.68, f="top",
              note="6x 0853-0 (12 A / 9.6 A derated), 8x 0907-1 (long), 1x 0907-0 (short DET)")
    for pin, rail in ((1, "A_12V"), (2, "A_12V"), (3, "A_5V"), (4, "A_GND"), (5, "A_GND"), (6, "A_GND")):
        px, py = pa1.P(pin)
        b.w((px - 10.16, py), (px, py))
        b.pwr(rail, px - 10.16, py, rot=90 if not rail.endswith("GND") else 0)
    for pin, net in (
        (7, "A_BUS"), (9, "A_ID"), (10, "A_DET"), (11, "A_SDA"),
        (12, "A_SCL"), (13, "A_USB_DP"), (14, "A_USB_DN"), (15, "A_USB_GND"),
    ):
        b.stub_lab(pa1, pin, net, 10.16)
    b.nc(pa1, 8)
    b.text("1-6: Mill-Max 0853-0 (5.79-8.08 mm)\n7-9,11-15: 0907-1 (5.60-6.99 mm)\n"
           "10 DET: 0907-0 short (5.08-6.48 mm)\nPin numbering is PROVISIONAL.", 287.02, 198.12)


def build_b_side(sh):
    b = SB(sh)
    # 1: 15-pin ENIG pad array PB1
    b.block(15.24, 15.24, 144.78, 236.22, "1  15-Pin ENIG Pad Array PB1 (PROVISIONAL)")
    pb1 = b.U("PAD15", "PB1", 66.04, 106.68, f="top",
              note="B2 power pads 1-6 (4-6 + P08 0.5 mm target); B1 signal pads 7-15")
    for pin, rail in ((1, "B_12V"), (2, "B_12V"), (3, "B_5V"), (4, "B_GND"), (5, "B_GND"), (6, "B_GND")):
        px, py = pb1.P(pin)
        b.w((px, py), (px + 10.16, py))
        b.pwr(rail, px + 10.16, py, rot=270 if not rail.endswith("GND") else 0)
    b.flag(pb1.P(1)[0] + 7.62, pb1.P(1)[1])
    b.flag(pb1.P(3)[0] + 7.62, pb1.P(3)[1])
    b.flag(pb1.P(6)[0] + 7.62, pb1.P(6)[1])
    for pin, net in (
        (7, "B_BUS"), (9, "B_ID"), (11, "B_SDA"), (12, "B_SCL"),
        (13, "B_USB_DP"), (14, "B_USB_DN"), (15, "B_USB_GND"),
    ):
        b.stub_lab(pb1, pin, net, 10.16)
    b.nc(pb1, 8)
    # PB1.10 DET directly grounded to B_GND (does not exit module cable!)
    b.w(pb1.P(10), (pb1.P(10)[0] + 10.16, pb1.P(10)[1]))
    b.pwr("B_GND", pb1.P(10)[0] + 10.16, pb1.P(10)[1])
    b.text("PB1.10 (DET) tied directly to B_GND\non B1 pad board (no wire in W20).\n"
           "PB1.4-6 carry P08 Phi2.8x0.5 target.", 20.32, 198.12)

    # 2: Local ESD/TVS & optional DS28E07 (DNP)
    b.block(152.4, 15.24, 281.94, 236.22, "2  Local ESD/TVS & Opt DS28E07 (DNP)")
    b.Dv("SMF15", "DB1", 172.72, 43.18, f="r")
    b.pwr("B_12V", 172.72, 43.18)
    b.pwr("B_GND", 172.72, 50.8)
    b.Dv("SMF5V", "DB2", 205.74, 43.18, f="r")
    b.pwr("B_5V", 205.74, 43.18)
    b.pwr("B_GND", 205.74, 50.8)

    b.Dv("ESD5Z", "DB3", 172.72, 78.74, f="r", note="Single-wire servo bus ESD")
    b.lab("B_BUS", 172.72, 78.74, "U")
    b.pwr("B_GND", 172.72, 86.36)
    b.Dv("ESD5Z", "DB4", 205.74, 78.74, f="r", note="1-Wire DS28E07 ESD")
    b.lab("B_ID", 205.74, 78.74, "U")
    b.pwr("B_GND", 205.74, 86.36)

    ub1 = b.U("TPD4E", "UB1", 195.58, 121.92, f="top")
    for pin, net in ((1, "B_USB_DP"), (2, "B_USB_DN"), (4, "B_SDA"), (5, "B_SCL")):
        b.stub_lab(ub1, pin, net, 7.62)
    for pin in (6, 7, 9, 10):
        b.nc(ub1, pin)
    b.pwr("B_GND", *ub1.P(3))
    b.pwr("B_GND", *ub1.P(8), rot=180)

    ub2 = b.U("DS28E07", "UB2", 187.96, 167.64, f="top", dnp=True,
              note="DNP on active modules (head/arm/base/P1/V1 carry DS28E07P+); populate only on standalone plug")
    b.pwr("B_GND", *ub2.P(1))
    b.stub_lab(ub2, 2, "B_ID", 7.62)
    for pin in (3, 4, 5, 6):
        b.nc(ub2, pin)

    for i, (ref, net) in enumerate((("TPB1", "B_12V"), ("TPB2", "B_5V"), ("TPB3", "B_GND"))):
        b.tp(ref, net, 223.52 + i * 17.78, 195.58, is_rail=True)
    b.text("B3 rim/collar PCB (0.4 mm ENIG): 0 nets.\nP10 0.1 mm PI film bonds B1 & B2.\n"
           "B_USB_GND strictly isolated from B_GND.", 157.48, 215.9)

    # 3: Module harness M solder pads (JB1 6P power, JB2 8P signal)
    b.block(289.56, 15.24, 403.86, 236.22, "3  Module Harness M Pads (W20/30/40/50)")
    jb1 = b.U("J2X3", "JB1", 368.3, 53.34, value="PAD_6P_B2", f="a",
              note="6 rear solder pads on B2 power pad board (matches module-end Mini-Fit 6P)")
    for pin in (1, 2):
        px, py = jb1.P(pin)
        b.w((px - 7.62, py), (px, py))
    b.w((jb1.P(1)[0] - 7.62, jb1.P(1)[1]), (jb1.P(2)[0] - 7.62, jb1.P(2)[1]))
    b.pwr("B_12V", jb1.P(1)[0] - 7.62, jb1.P(1)[1])
    b.w((jb1.P(3)[0] - 12.7, jb1.P(3)[1]), jb1.P(3))
    b.pwr("B_5V", jb1.P(3)[0] - 12.7, jb1.P(3)[1], rot=90)
    for pin in (4, 5, 6):
        px, py = jb1.P(pin)
        b.w((px - 7.62, py), (px, py))
    b.w((jb1.P(4)[0] - 7.62, jb1.P(4)[1]), (jb1.P(6)[0] - 7.62, jb1.P(6)[1]))
    b.pwr("B_GND", jb1.P(6)[0] - 7.62, jb1.P(6)[1])

    jb2 = b.U("J08", "JB2", 368.3, 134.62, value="PAD_8P_B1", f="a",
              note="8 rear solder pads on B1 signal pad board (matches module-end GH1.25-8P; pin 8 SPARE NC)")
    for pin, net in (
        (1, "B_USB_DP"), (2, "B_USB_DN"), (3, "B_USB_GND"), (4, "B_BUS"),
        (5, "B_ID"), (6, "B_SDA"), (7, "B_SCL"),
    ):
        b.stub_lab(jb2, pin, net, 10.16)
    b.nc(jb2, 8)
    b.text("JB1: 1-2=12V, 3=5V, 4-6=GND\nJB2: 1-3=USB, 4=BUS, 5=ID,\n6-7=I2C, 8=SPARE (NC).\nDET not routed in harness M.",
           294.64, 195.58)


def renumber_power(sheet, base):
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
            '(descr "RWC-H1A A/B 15-pin port boards symbols (0 TBD-PINOUT; 15-pin XY/order provisional)"))\n'
            ')\n' % (SYM_LIB_NAME, SYM_LIB_NAME)
        )
    with open(os.path.join(OUT, "fp-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write(
            '(fp_lib_table\n'
            '  (version 7)\n'
            '  (lib (name "%s")(type "KiCad")'
            '(uri "${KIPRJMOD}/lib/%s.pretty")(options "")'
            '(descr "RWC-H1A A/B 15-pin port boards original CERN-OHL-W-2.0 footprints"))\n'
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
    root = Sheet(pr, PROJECT + ".kicad_sch", TITLE, "A3", {
        1: BANNER, 2: "Page 1: Mated pair overview & provisional 15-pin H-interface mapping",
    })
    sh_a = Sheet(pr, "port_a_host.kicad_sch", TITLE + " — A-Side Host", "A3", {
        1: BANNER, 2: "Page 2: A-side host port board (1.6 mm, 4-layer 2 oz ENIG)",
    })
    sh_b = Sheet(pr, "port_b_module.kicad_sch", TITLE + " — B-Side Module", "A3", {
        1: BANNER, 2: "Page 3: B-side module 3-piece pad board set (1.0 + 1.6 + 0.4 mm)",
    })
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid
    sa, sb = build_root(root, sh_a, sh_b)
    pr.paths[sh_a.file] = "/%s/%s" % (root.uuid, sa.uuid)
    pr.paths[sh_b.file] = "/%s/%s" % (root.uuid, sb.uuid)

    build_a_side(sh_a)
    build_b_side(sh_b)
    renumber_power(root, 0)
    renumber_power(sh_a, 100)
    renumber_power(sh_b, 200)

    total_lint = 0
    for sheet in (root, sh_a, sh_b):
        with open(os.path.join(OUT, sheet.file), "w", encoding="utf-8", newline="\n") as f:
            f.write(sheet.to_text())
        probs = lint(sheet)
        total_lint += len(probs)
        print("sheet %-26s lint=%d" % (sheet.file, len(probs)))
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
        len(lib_syms), len(p_rows), len(n_rows), len(b_rows), total_lint
    ))
    return 1 if total_lint else 0


if __name__ == "__main__":
    sys.exit(main())
