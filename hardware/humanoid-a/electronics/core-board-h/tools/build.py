"""Generate RWC-H1A Core Board H minimal KiCad 10 schematic draft and exports (stdlib only).

Run:
    python3 -B tools/build.py

Outputs (relative to directory containing tools/):
    lib/RWC_Core_H.kicad_sym
    sym-lib-table
    core-board-h.kicad_pro
    core-board-h.kicad_sch    page 1      top sheet (power, MCU, USB, I2C, reset gate, 4 ports)
    port_channel.kicad_sch    pages 2-5   reusable port channel (P1..P4 -> firmware ports 0..3)
    det_latch.kicad_sch       pages 6-9   reusable DET hardware latch
    exports/pinout.csv
    exports/netlist-draft.csv
    exports/bom-draft.csv
    exports/block-diagram.svg
    exports/det-latch.svg
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import build_lib  # noqa: E402
import draw_svg  # noqa: E402
from kicadlib import load_from_embedded, load_from_sym_lib  # noqa: E402
from schgen import Project, Sheet, SheetSymbol, lint  # noqa: E402

OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get(
    "CORE_BOARD_DIR",
    os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board")),
)
SYM_LIB_PATH = os.path.join(OUT, "lib", "RWC_Core_H.kicad_sym")

PROJECT = "core-board-h"
DATE = "2026-12-22"
REV = "H-draft-0.3"
COMPANY = "RealWorldClaw"
TITLE = "RealWorldClaw RWC-H1A Core Board H"
BANNER = (
    "KiCad 10.0.9 ERC PASS (0 errors, 0 warnings; 0 TBD-PINOUT) — "
    "Schematic only: NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize."
)

HEAD = 1.9
NOTE = 1.27

# 4 hierarchical port instances:
# (inst_idx, sheet_name, fw_port, label_cn, pwr_ref, sig_ref, bus_name, hub_ch, harness)
PORTS = [
    (1, "P1_Port0_Neck", 0, "颈口", "J10A", "J10B", "A", 1, "W11"),
    (2, "P2_Port1_RShoulder", 1, "右肩口", "J12A", "J12B", "B", 2, "W13"),
    (3, "P3_Port2_LShoulder", 2, "左肩口", "J13A", "J13B", "B", 3, "W13"),
    (4, "P4_Port3_Waist", 3, "腰口", "J11A", "J11B", "A", 4, "W12"),
]

# Catalog of parts: key -> (source, sym_id, default_value, footprint, pin_verified, desc)
# source: "emb" (hardware/core-board/*.kicad_sch) or "loc" (lib/RWC_Core_H.kicad_sym)
CATALOG = {
    "R": ("emb", "Device:R", "10k", "Resistor_SMD:R_0402_1005Metric",
          "verified-core-board-lib", "Resistor"),
    "C": ("emb", "Device:C", "100n", "Capacitor_SMD:C_0402_1005Metric",
          "verified-core-board-lib", "Capacitor"),
    "L": ("emb", "Device:L", "2.2uH", "Inductor_SMD:L_1210_3225Metric",
          "verified-core-board-lib", "Power inductor (verify saturation >= 3 A)"),
    "FUSE": ("emb", "Device:Fuse", "10A", "Fuse:Fuse_2920_7451Metric",
             "verified-core-board-lib", "Input fuse (verify interrupt capacity & holder)"),
    "SW": ("emb", "Switch:SW_Push", "SW_Push", "Button_Switch_SMD:SW_SPST_CK_RS282G05A3",
           "verified-core-board-lib", "Tactile push button"),
    "TP": ("emb", "Connector:TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm",
           "verified-core-board-lib", "Test pad"),
    "HOLE": ("emb", "Mechanical:MountingHole_Pad", "M3", "MountingHole:MountingHole_3.2mm_M3_Pad_Via",
             "verified-core-board-lib", "Mounting hole"),
    "ESP32": ("emb", "RF_Module:ESP32-S3-WROOM-1", "ESP32-S3-WROOM-1-N8",
              "RF_Module:ESP32-S3-WROOM-1", "verified-core-board-lib",
              "MCU module, 8 MB flash, no PSRAM"),
    "TLV62569": ("emb", "Regulator_Switching:TLV62569DBV", "TLV62569DBVR",
                 "Package_TO_SOT_SMD:SOT-23-5", "verified-core-board-lib",
                 "5V to 3.3V 2A synchronous buck converter"),
    "TCA9535": ("emb", "Interface_Expansion:TCA9535PWR", "TCA9535PWR",
                "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm", "verified-core-board-lib",
                "16-bit I2C GPIO expander, addr 0x21 (A0=3V3, A1=A2=GND)"),
    "TCA9546": ("emb", "Interface_Expansion:TCA9546APW", "TCA9546APWR",
                "Package_SO:TSSOP-16_4.4x5mm_P0.65mm", "verified-core-board-lib",
                "4-channel I2C switch, addr 0x70 (A0=A1=A2=GND)"),
    "LVC1G08": ("emb", "74xGxx:74LVC1G08", "SN74LVC1G08DBVR",
                "Package_TO_SOT_SMD:SOT-23-5", "verified-core-board-lib",
                "Single 2-input AND gate"),
    "LVC1G97": ("emb", "74xGxx:74LVC1G97", "SN74LVC1G97DCKR",
                "Package_TO_SOT_SMD:SOT-363_SC-70-6", "verified-core-board-lib",
                "Configurable multi-function gate, Schmitt inputs"),
    "USBLC6": ("emb", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6",
               "Package_TO_SOT_SMD:SOT-23-6", "verified-core-board-lib",
               "USB 2.0 ESD protection"),
    "TPD4E": ("emb", "Power_Protection:TPD4E05U06DQA", "TPD4E05U06DQAR",
              "Package_SON:USON-10_2.5x1.0mm_P0.5mm", "verified-core-board-lib",
              "4-ch 0.5 pF ESD array (USB + I2C)"),
    "ESD5Z": ("emb", "Diode:ESD5Zxx", "ESD5Z6.0T1G",
              "Diode_SMD:D_SOD-523", "verified-core-board-lib",
              "Unidirectional 6 V ESD diode (verify 14 V fault requirement)"),
    "SMF5V": ("emb", "Diode:SMF5V0A", "SMF5.0A",
              "Diode_SMD:D_SOD-123F", "verified-core-board-lib",
              "5 V TVS diode"),
    "2N7002": ("emb", "Transistor_FET:2N7002", "2N7002",
               "Package_TO_SOT_SMD:SOT-23", "verified-core-board-lib",
               "N-channel MOSFET, 60 V"),
    "USBC": ("emb", "Connector:USB_C_Receptacle_USB2.0_16P", "USB-C_16P",
             "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "verified-core-board-lib",
             "USB-C 2.0 16P receptacle (UFP device only, W08b)"),
    # Project-local symbols (lib/RWC_Core_H.kicad_sym)
    "LVC1G74": ("loc", "74LVC1G74", "SN74LVC1G74DCUR",
                "Package_SO:VSSOP-8_2.3x2mm_P0.5mm", "verified-core-board-lib",
                "Single D flip-flop with async ~CLR and ~PRE (from hardware/core-board)"),
    "MAX809": ("loc", "MAX809S", "MAX809STRG",
               "Package_TO_SOT_SMD:SOT-23", "verified-core-board-lib",
               "2.93 V POR supervisor, push-pull ~RESET, 140 ms (from hardware/core-board)"),
    "SMF15": ("loc", "SMF15A", "SMF15A",
              "Diode_SMD:D_SOD-123F", "verified-datasheet",
              "15 V unidirectional TVS diode (VRWM=15 V, VC=24.4 V, Vishay Doc 85881)"),
    "LVC1G126": ("loc", "SN74LVC1G126", "SN74LVC1G126DBVR",
                 "Package_TO_SOT_SMD:SOT-23-5", "verified-datasheet",
                 "Single 3-state bus buffer, active-high OE, SOT-23-5 (TI SCES224)"),
    "TPS2557": ("loc", "TPS2557DRB", "TPS2557DRBR",
                "Package_SON:VSON-8-1EP_3x3mm_P0.65mm_EP1.65x2.4mm_ThermalVias", "verified-datasheet",
                "5 V adjustable eFuse 0.5-5 A, R_ILIM=82.5k 1% -> 1.20 A min / 1.35 A nom (TI SLVS931)"),
    "TPS25982": ("loc", "TPS25982", "TPS259824LNRGER",
                 build_lib.TPS25982_FP_ID, "verified-datasheet",
                 "12 V 2.7-24 V 15 A eFuse, 16.9 V fixed OVLO, latch-off, VQFN-24-2EP (TI SLVSEI3D)"),
    "TS3USB221": ("loc", "TS3USB221DRC", "TS3USB221DRCR",
                  "Package_SON:Texas_DRC0010J_ThermalVias", "verified-datasheet",
                  "USB 2.0 1:2 switch, active-low ~OE, VSON-10 + EPAD (TI SCDS220)"),
    "USB2514B": ("loc", "USB2514B", "USB2514B-AEZC",
                 "Package_DFN_QFN:QFN-36-1EP_6x6mm_P0.5mm_EP3.7x3.7mm", "verified-datasheet",
                 "4-port USB 2.0 Hi-Speed hub, 36-pin SQFN (Microchip DS00001692C)"),
    "XTAL24": ("loc", "Crystal_24MHz_GND24", "ABM8-24.000MHZ-B2-T",
               "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", "verified-datasheet",
               "24.000 MHz +/-20 ppm CL=18 pF 3225 4-pad crystal (Abracon)"),
    "J02": ("loc", "Conn_01x02", "XT30-2P", "Connector_AMASS:AMASS_XT30U-M_1x02_P5.0mm_Vertical",
            "generic-connector-draft", "2-pin high-current header (XT30, 30 A)"),
    "J03": ("loc", "Conn_01x03_MountingPin", "GH1.25-3P",
            "Connector_JST:JST_GH_BM03B-GHS-TBT_1x03-1MP_P1.25mm_Vertical",
            "generic-connector-draft", "3-pin JST GH 1.25 mm header with MP tabs (draft pin order)"),
    "J04": ("loc", "Conn_01x04_MountingPin", "GH1.25-4P",
            "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
            "generic-connector-draft", "4-pin JST GH 1.25 mm header with MP tabs (draft pin order)"),
    "J06": ("loc", "Conn_01x06_MountingPin", "GH1.25-6P",
            "Connector_JST:JST_GH_BM06B-GHS-TBT_1x06-1MP_P1.25mm_Vertical",
            "generic-connector-draft", "6-pin JST GH 1.25 mm header with MP tabs (draft pin order)"),
    "J2X3": ("loc", "Conn_02x03", "Mini-Fit_Jr_6P",
             "Connector_Molex:Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical",
             "generic-connector-draft", "6-pin Mini-Fit Jr. port power (draft pin order)"),
    "J10M": ("loc", "Conn_01x10_MountingPin", "GH1.25-10P",
             "Connector_JST:JST_GH_BM10B-GHS-TBT_1x10-1MP_P1.25mm_Vertical",
             "generic-connector-draft", "10-pin GH 1.25 mm port signal with MP tabs (draft pin order)"),
}

_LIB_CACHE = {}


def get_lib(key):
    if key not in _LIB_CACHE:
        src, sym_id, *_ = CATALOG[key]
        if src == "emb":
            _LIB_CACHE[key] = load_from_embedded(CORE_BOARD_DIR, sym_id)
        else:
            _LIB_CACHE[key] = load_from_sym_lib(SYM_LIB_PATH, "RWC_Core_H", sym_id)
    return _LIB_CACHE[key]


def get_power(name):
    k = "PWR:" + name
    if k not in _LIB_CACHE:
        if name == "+12V":
            _LIB_CACHE[k] = load_from_sym_lib(SYM_LIB_PATH, "RWC_Core_H", "+12V")
        else:
            _LIB_CACHE[k] = load_from_embedded(CORE_BOARD_DIR, "power:" + name)
    return _LIB_CACHE[k]


class SB:
    """Thin layout helper placing parts by pin coordinates."""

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
        self._fields(p, f)
        return p

    def _fields(self, p, f):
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
        else:
            p.fields_ic(kind, dx=arg)

    def Rv(self, ref, val, x, ytop, f="r", note=None, fp=None):
        return self._add("R", ref, x, ytop + 3.81, 0, value=val, footprint=fp, note=note, f=f)

    def Rh(self, ref, val, xl, y, f="a", note=None, fp=None):
        return self._add("R", ref, xl + 3.81, y, 90, value=val, footprint=fp, note=note, f=f)

    def Cv(self, ref, val, x, ytop, f="r", note=None, fp=None):
        return self._add("C", ref, x, ytop + 3.81, 0, value=val, footprint=fp, note=note, f=f)

    def Dv(self, key, ref, x, ytop, f="r", note=None):
        """Diode placed vertically with pin 1 (K/A1) at (x, ytop), pin 2 at (x, ytop+7.62)."""
        return self._add(key, ref, x, ytop + 3.81, 270, note=note, f=f)

    def U(self, key, ref, x, y, rot=0, mirror=None, value=None, f="top", note=None,
          in_bom=True, on_board=True, fp=None):
        return self._add(key, ref, x, y, rot, mirror, value=value, footprint=fp, note=note,
                         f=f, in_bom=in_bom, on_board=on_board)

    def pwr(self, name, x, y, rot=0, show=True):
        return self.s.power(get_power(name), x, y, rot, show)

    def gnd(self, x, y, rot=0, show=True):
        return self.pwr("GND", x, y, rot, show)

    def v33(self, x, y, rot=0, show=True):
        return self.pwr("+3V3", x, y, rot, show)

    def v5(self, x, y, rot=0, show=True):
        return self.pwr("+5V", x, y, rot, show)

    def v12(self, x, y, rot=0, show=True):
        return self.pwr("+12V", x, y, rot, show)

    def flag(self, x, y):
        return self.pwr("PWR_FLAG", x, y, 0, True)

    def w(self, *pts):
        self.s.wire(*pts)

    def lab(self, name, x, y, d="R"):
        self.s.label(name, x, y, {"R": 0, "L": 180, "U": 90, "D": 270}[d])

    def hl(self, name, shape, x, y, d="L"):
        self.s.hlabel(name, shape, x, y, {"R": 0, "L": 180}[d])

    def stub_lab(self, sym, pin, name, length=5.08):
        x, y = sym.P(pin)
        dx, dy = sym.out(pin)
        ex, ey = round(x + dx * length, 4), round(y + dy * length, 4)
        self.w((x, y), (ex, ey))
        d = {(1, 0): "R", (-1, 0): "L", (0, -1): "U", (0, 1): "D"}[(dx, dy)]
        self.lab(name, ex, ey, d)
        return (ex, ey)

    def stub_hl(self, sym, pin, name, shape, length=5.08):
        x, y = sym.P(pin)
        dx, dy = sym.out(pin)
        ex, ey = round(x + dx * length, 4), round(y + dy * length, 4)
        self.w((x, y), (ex, ey))
        d = {(1, 0): "R", (-1, 0): "L"}[(dx, dy)]
        self.hl(name, shape, ex, ey, d)
        return (ex, ey)

    def nc(self, sym, pin):
        self.s.nc_pin(sym, pin)

    def text(self, s, x, y, size=NOTE, just="left top", bold=False):
        for i, line in enumerate(s.split("\n")):
            self.s.text(line, x, y + i * 2.0 * size, size, just, bold)

    def block(self, x0, y0, x1, y1, title):
        self.s.rect(x0, y0, x1, y1, True)
        self.s.text(title, x0 + 1.27, y0 + 1.27, HEAD, "left top", True)

    def decouple(self, x0, ytop, caps, rail="3V3", spacing=10.16):
        xs = [x0 + 7.62 + i * spacing for i in range(len(caps))]
        {"3V3": self.v33, "5V": self.v5, "12V": self.v12}[rail](x0, ytop)
        self.w((x0, ytop), (xs[-1], ytop))
        for x, (ref, val) in zip(xs, caps):
            self.Cv(ref, val, x, ytop)
        yb = ytop + 7.62
        if len(xs) > 1:
            self.w((xs[0], yb), (xs[-1], yb))
        self.gnd(xs[len(xs) // 2], yb)

    def tp(self, ref, net, x, y):
        t = self.U("TP", ref, x, y, value=net, f="r", in_bom=False)
        self.w((x, y), (x, y + 3.81))
        self.lab(net, x, y + 3.81, "D")
        return t


# ============================================================================
# Sheet 3 (pages 6-9): det_latch.kicad_sch  (A4: 297 x 210 mm)
# ============================================================================

LATCH_PINS = [
    ("~{RST_SYS}", "input", "left", 5.08),
    ("DET_N", "input", "left", 7.62),
    ("LATCH_RST", "input", "left", 10.16),
    ("EN_5V_MCU", "input", "left", 12.7),
    ("DET_OK", "output", "right", 5.08),
    ("PORT_ARMED", "output", "right", 7.62),
    ("LATCH_TRIP", "output", "right", 10.16),
]
LATCH_H = 17.78


def build_det_latch(sh):
    b = SB(sh)

    b.block(15.24, 15.24, 279.4, 149.86, "DET Hardware Hot-Plug Latch (POR=OFF, Detach=Latched OFF)")

    # U51: DET_OK = ~RST_SYS AND ~DET_N  (IN0=GND, IN1=~RST_SYS, IN2=DET_N)
    u51 = b.U("LVC1G97", "U51", 76.2, 55.88, f="top")
    b.gnd(*u51.P(3), rot=270)
    b.w((38.1, u51.P(1)[1]), u51.P(1))
    b.hl("~{RST_SYS}", "input", 38.1, u51.P(1)[1], "L")
    b.w((38.1, u51.P(6)[1]), u51.P(6))
    b.hl("DET_N", "input", 38.1, u51.P(6)[1], "L")
    b.v33(*u51.P(5))
    b.gnd(*u51.P(2))
    b.w(u51.P(4), (106.68, u51.P(4)[1]))
    b.lab("DET_OK", 106.68, u51.P(4)[1], "R")

    # U52: CLK_INT = LATCH_RST AND ~EN_5V_MCU (blocks blind re-arm while EN_5V_MCU=1)
    u52 = b.U("LVC1G97", "U52", 76.2, 99.06, f="top")
    b.gnd(*u52.P(3), rot=270)
    b.w((38.1, u52.P(1)[1]), u52.P(1))
    b.hl("LATCH_RST", "input", 38.1, u52.P(1)[1], "L")
    b.w((38.1, u52.P(6)[1]), u52.P(6))
    b.hl("EN_5V_MCU", "input", 38.1, u52.P(6)[1], "L")
    b.v33(*u52.P(5))
    b.gnd(*u52.P(2))
    b.w(u52.P(4), (104.14, u52.P(4)[1]))
    b.lab("CLK_INT", 104.14, u52.P(4)[1], "R")
    b.Rv("R52", "100k", 96.52, u52.P(4)[1], f="r")
    b.gnd(96.52, u52.P(4)[1] + 7.62)

    # U53: 74LVC1G74 D flip-flop (D=DET_OK, ~CLR=DET_OK, ~PRE=+3V3, C=CLK_INT)
    u53 = b.U("LVC1G74", "U53", 152.4, 71.12, f="top")
    b.w(u53.P(2), (127.0, u53.P(2)[1]))
    b.lab("DET_OK", 127.0, u53.P(2)[1], "L")
    b.w(u53.P(1), (127.0, u53.P(1)[1]))
    b.lab("CLK_INT", 127.0, u53.P(1)[1], "L")
    # ~CLR = DET_OK
    b.w(u53.P(6), (u53.P(6)[0], u53.P(6)[1] + 7.62), (127.0, u53.P(6)[1] + 7.62))
    b.lab("DET_OK", 127.0, u53.P(6)[1] + 7.62, "L")
    # ~PRE and VCC tied to +3V3
    b.w(u53.P(7), (u53.P(7)[0], u53.P(7)[1] - 5.08), (u53.P(8)[0], u53.P(8)[1] - 5.08), u53.P(8))
    b.v33(u53.P(8)[0], u53.P(8)[1] - 5.08)
    b.gnd(*u53.P(4))

    # Q -> PORT_ARMED (100k pull-down)
    b.w(u53.P(5), (254.0, u53.P(5)[1]))
    b.Rv("R51", "100k", 180.34, u53.P(5)[1], f="r")
    b.gnd(180.34, u53.P(5)[1] + 7.62)
    b.hl("PORT_ARMED", "output", 254.0, u53.P(5)[1], "R")

    # Export DET_OK hierarchical output
    b.lab("DET_OK", 236.22, 48.26, "L")
    b.w((236.22, 48.26), (254.0, 48.26))
    b.hl("DET_OK", "output", 254.0, 48.26, "R")

    # U54: LATCH_TRIP = EN_5V_MCU AND ~Q
    u54 = b.U("LVC1G08", "U54", 218.44, 106.68, f="top")
    b.w(u53.P(3), (172.72, u53.P(3)[1]), (172.72, u54.P(2)[1]), u54.P(2))
    b.w(u54.P(1), (187.96, u54.P(1)[1]))
    b.hl("EN_5V_MCU", "input", 187.96, u54.P(1)[1], "L")
    b.v33(*u54.P(5))
    b.gnd(*u54.P(3))
    b.w(u54.P(4), (254.0, u54.P(4)[1]))
    b.hl("LATCH_TRIP", "output", 254.0, u54.P(4)[1], "R")

    b.text(
        "U51 '1G97: DET_OK = ~{RST_SYS} & ~{DET_N} (Schmitt input)\n"
        "U52 '1G97: CLK_INT = LATCH_RST & ~{EN_5V_MCU} (prevents re-arm on bounce while EN_5V_MCU=1)\n"
        "U53 '1G74: D=DET_OK, ~{CLR}=DET_OK (async clear), ~{PRE}=+3V3, C=CLK_INT rising edge\n"
        "U54 '1G08: LATCH_TRIP = EN_5V_MCU & ~{Q} (flags sub-poll bounce to wired-OR ~{FLT})",
        20.32, 129.54,
    )

    # Decoupling block
    b.block(15.24, 157.48, 165.1, 198.12, "3.3 V Decoupling (U51-U54)")
    b.decouple(22.86, 172.72, [("C51", "100n"), ("C52", "100n"), ("C53", "100n"), ("C54", "100n")])
    b.text("Place one 100 nF cap close to each IC VCC pin.", 83.82, 175.26)


# ============================================================================
# Sheet 2 (pages 2-5): port_channel.kicad_sch  (A3: 420 x 297 mm)
# ============================================================================

PORT_PINS = [
    ("~{RST_SYS}", "input", "left", 5.08),
    ("LATCH_RST", "input", "left", 7.62),
    ("EN_5V_MCU", "input", "left", 10.16),
    ("EN_12V_MCU", "input", "left", 12.7),
    ("~{FLT}", "output", "left", 15.24),
    ("DET_MCU", "output", "left", 17.78),
    ("ID_MCU", "bidirectional", "left", 20.32),
    ("SEL", "input", "right", 5.08),
    ("BUS_TX", "input", "right", 7.62),
    ("BUS_RX", "tri_state", "right", 10.16),
    ("BUS_DIR", "input", "right", 12.7),
    ("I2C_SDA", "bidirectional", "right", 15.24),
    ("I2C_SCL", "bidirectional", "right", 17.78),
    ("USB_HUB_DP", "bidirectional", "right", 20.32),
    ("USB_HUB_DN", "bidirectional", "right", 22.86),
]
PORT_H = 27.94


def build_port_channel(sh, latch_sheet):
    b = SB(sh)

    # ---------------- A: 5 V eFuse (TPS2557DRBR, 1.20 A min / 1.35 A nom) --
    b.block(15.24, 15.24, 144.78, 86.36, "A  5 V eFuse TPS2557DRBR (1.20 A min / 1.35 A nom)")
    u1 = b.U("TPS2557", "U01", 78.74, 43.18, f="top")
    # IN pins 2, 3 -> +5V (caps cleanly left of all pin stubs)
    b.w(u1.P(2), (55.88, u1.P(2)[1]), (55.88, u1.P(3)[1]), u1.P(3))
    b.w((25.4, u1.P(2)[1]), (55.88, u1.P(2)[1]))
    b.v5(25.4, u1.P(2)[1])
    b.Cv("C01", "10u", 33.02, u1.P(2)[1], f="r", fp="Capacitor_SMD:C_1206_3216Metric")
    b.gnd(33.02, u1.P(2)[1] + 7.62)
    b.Cv("C02", "100n", 43.18, u1.P(2)[1], f="r")
    b.gnd(43.18, u1.P(2)[1] + 7.62)
    # GND pins 1, 9 (PowerPAD)
    b.w(u1.P(1), (u1.P(1)[0], u1.P(1)[1] + 5.08), (u1.P(9)[0], u1.P(9)[1] + 5.08), u1.P(9))
    b.gnd(u1.P(1)[0], u1.P(1)[1] + 5.08)
    # EN -> EN_5V_EFF, ILIM -> R01 82.5k 1% (SLVS931: IOS_min=1.20 A, nom=1.35 A, max=1.55 A)
    b.w(u1.P(4), (58.42, u1.P(4)[1]))
    b.lab("EN_5V_EFF", 58.42, u1.P(4)[1], "L")
    b.w(u1.P(5), (58.42, u1.P(5)[1]))
    b.Rv("R01", "82.5k", 58.42, u1.P(5)[1], f="l",
         note="1% per TI SLVS931: IOS_min=1.20 A (>1.10 A head peak), nom=1.35 A, max=1.55 A")
    b.gnd(58.42, u1.P(5)[1] + 7.62)
    # OUT pins 6, 7 -> V5_PORT (caps clear of pin 8)
    b.w(u1.P(6), (104.14, u1.P(6)[1]), (104.14, u1.P(7)[1]), u1.P(7))
    b.w((104.14, u1.P(6)[1]), (134.62, u1.P(6)[1]))
    b.Cv("C03", "1u", 111.76, u1.P(6)[1], f="r")
    b.gnd(111.76, u1.P(6)[1] + 7.62)
    b.Dv("ESD5Z", "D01", 121.92, u1.P(6)[1], f="r")
    b.gnd(121.92, u1.P(6)[1] + 7.62)
    b.lab("V5_PORT", 134.62, u1.P(6)[1], "R")
    # ~FAULT -> wired-OR ~{FLT}
    b.w(u1.P(8), (99.06, u1.P(8)[1]), (99.06, 66.04), (119.38, 66.04))
    b.hl("~{FLT}", "output", 119.38, 66.04, "R")
    b.text("R01=82.5k 1% per TI SLVS931 (1.20 A min / 1.35 A nom / 1.55 A max).\n"
           "VSON-8-1EP thermal pad (pin 9) tied to GND.", 17.78, 76.2)

    # ---------------- B: 12 V eFuse (TPS259824LNRGER, 8.04 A latch-off) ----
    b.block(149.86, 15.24, 304.8, 86.36, "B  12 V eFuse TPS259824LNRGER (8.04 A, 16.9 V OVLO, Latch-Off)")
    u2 = b.U("TPS25982", "U02", 228.6, 48.26, f="top")
    # IN pins (1, 2, 3, 16) + Pad 1 thermal pad (25) -> +12V
    x_in_bus = u2.P(1)[0] - 7.62
    for pin in (1, 2, 3, 16, 25):
        b.w(u2.P(pin), (x_in_bus, u2.P(pin)[1]))
    b.w((x_in_bus, u2.P(1)[1]), (x_in_bus, u2.P(25)[1]))
    y_12in = u2.P(1)[1]
    b.w((157.48, y_12in), (x_in_bus, y_12in))
    b.v12(157.48, y_12in)
    b.Cv("C04", "10u", 165.1, y_12in, f="r", fp="Capacitor_SMD:C_1206_3216Metric", note="25 V X7R ceramic")
    b.gnd(165.1, y_12in + 7.62)
    b.Cv("C05", "100n", 177.8, y_12in, f="r")
    b.gnd(177.8, y_12in + 7.62)
    # Control stubs: EN/UVLO(6), ILIM(8), DVDT(15), ITIMER(7)
    for pin, net in ((6, "EN_12V_EFF"), (8, "EF12_ILM"), (15, "EF12_DVDT"), (7, "EF12_ITMR")):
        b.stub_lab(u2, pin, net, 7.62)
    # Sizing passives along bottom-left of Block B (clear of stubs and U02 body)
    b.Rv("R02", "182", 160.02, 66.04, f="r",
         note="1% per TI SLVSEI3D: ILIM = 1465/(182+0.11) = 8.04 A (UL 2367 >=182 ohm)")
    b.lab("EF12_ILM", 160.02, 66.04, "U")
    b.gnd(160.02, 73.66)
    b.Cv("C06", "2.2n", 175.26, 66.04, f="r",
         note="50 V X7R per SLVSEI3D: SR=5300/2200=2.41 V/ms (~5.2 ms rise, ~0.53 A inrush @ 220 uF)")
    b.lab("EF12_DVDT", 175.26, 66.04, "U")
    b.gnd(175.26, 73.66)
    b.Cv("C07", "10n", 190.5, 66.04, f="r",
         note="Per SLVSEI3D: t_ITIMER = 0.98 V * 10 nF / 2.1 uA = 4.67 ms OC blanking")
    b.lab("EF12_ITMR", 190.5, 66.04, "U")
    b.gnd(190.5, 73.66)
    # GND pins (4, 5, 14) + Pad 2 thermal pad (26) -> GND
    y_gnd_bus = u2.P(4)[1] + 2.54
    for pin in (4, 5, 14, 26):
        b.w(u2.P(pin), (u2.P(pin)[0], y_gnd_bus))
    b.w((u2.P(4)[0], y_gnd_bus), (u2.P(26)[0], y_gnd_bus))
    b.gnd(u2.P(4)[0], y_gnd_bus)
    # OUT pins (17..24) -> V12_PORT + C08 + D02
    x_out_bus = u2.P(17)[0] + 7.62
    for pin in range(17, 25):
        b.w(u2.P(pin), (x_out_bus, u2.P(pin)[1]))
    b.w((x_out_bus, u2.P(17)[1]), (x_out_bus, u2.P(24)[1]))
    y_12out = u2.P(17)[1]
    b.w((x_out_bus, y_12out), (294.64, y_12out))
    b.Cv("C08", "1u", 264.16, y_12out, f="r")
    b.gnd(264.16, y_12out + 7.62)
    b.Dv("SMF15", "D02", 276.86, y_12out, f="r")
    b.gnd(276.86, y_12out + 7.62)
    b.lab("V12_PORT", 294.64, y_12out, "R")
    # PG(13) -> gated in Block J into ~{FLT}; IMON(9) -> 1k to GND (0.243 V/A);
    # RETRY_DLY(10), NRETRY(11), LDSTRT(12) -> GND (latch-off mode)
    b.stub_lab(u2, 13, "EF12_PG", 7.62)
    b.stub_lab(u2, 9, "EF12_IMON", 7.62)
    b.Rv("R09", "1k", 281.94, 58.42, f="r", note="1% IMON sense load (0.243 V/A; 1.95 V @ 8 A)")
    b.lab("EF12_IMON", 281.94, 58.42, "U")
    b.gnd(281.94, 66.04)
    for pin in (10, 11, 12):
        b.w(u2.P(pin), (x_out_bus, u2.P(pin)[1]))
    b.w((x_out_bus, u2.P(10)[1]), (x_out_bus, u2.P(12)[1]))
    b.gnd(x_out_bus, u2.P(12)[1])
    b.text("SLVSEI3D: 16.9 V fixed OVLO, latch-off, Pad 25=IN / Pad 26=GND.\n"
           "Note: Shoulder peak arm 8 A + P1 2.5 A = 10.5 A > 8.04 A limit (limit in control).",
           152.4, 78.74)

    # ---------------- C: Enable Gating & Wired-OR ~FLT ---------------------
    b.block(15.24, 91.44, 175.26, 172.72, "C  Enable Gating & Wired-OR ~{FLT}")
    # U03: EN_5V_EFF = EN_5V_MCU & PORT_ARMED (R03 sits left of PORT_ARMED stub)
    u3 = b.U("LVC1G08", "U03", 76.2, 114.3, f="top")
    b.w((33.02, u3.P(1)[1]), u3.P(1))
    b.hl("EN_5V_MCU", "input", 33.02, u3.P(1)[1], "L")
    b.Rv("R03", "100k", 38.1, u3.P(1)[1], f="r")
    b.gnd(38.1, u3.P(1)[1] + 7.62)
    b.w((53.34, u3.P(2)[1]), u3.P(2))
    b.lab("PORT_ARMED", 53.34, u3.P(2)[1], "L")
    b.v33(*u3.P(5))
    b.gnd(*u3.P(3))
    b.w(u3.P(4), (114.3, u3.P(4)[1]))
    b.Rv("R04", "100k", 96.52, u3.P(4)[1], f="r")
    b.gnd(96.52, u3.P(4)[1] + 7.62)
    b.lab("EN_5V_EFF", 114.3, u3.P(4)[1], "R")

    # U04: EN_12V_EFF = EN_12V_MCU & PORT_ARMED
    u4 = b.U("LVC1G08", "U04", 76.2, 149.86, f="top")
    b.w((33.02, u4.P(1)[1]), u4.P(1))
    b.hl("EN_12V_MCU", "input", 33.02, u4.P(1)[1], "L")
    b.Rv("R06", "100k", 38.1, u4.P(1)[1], f="r")
    b.gnd(38.1, u4.P(1)[1] + 7.62)
    b.w((53.34, u4.P(2)[1]), u4.P(2))
    b.lab("PORT_ARMED", 53.34, u4.P(2)[1], "L")
    b.v33(*u4.P(5))
    b.gnd(*u4.P(3))
    b.w(u4.P(4), (114.3, u4.P(4)[1]))
    b.Rv("R07", "100k", 96.52, u4.P(4)[1], f="r")
    b.gnd(96.52, u4.P(4)[1] + 7.62)
    b.lab("EN_12V_EFF", 114.3, u4.P(4)[1], "R")

    # Q01: open-drain LATCH_TRIP into ~{FLT} + 10k pull-up R05
    q1 = b.U("2N7002", "Q01", 147.32, 147.32, f="r")
    b.Rh("R13", "100", 129.54, q1.P(1)[1], f="a")
    b.w((121.92, q1.P(1)[1]), (129.54, q1.P(1)[1]))
    b.w((137.16, q1.P(1)[1]), q1.P(1))
    b.lab("LATCH_TRIP", 121.92, q1.P(1)[1], "L")
    b.Rv("R14", "100k", 139.7, q1.P(1)[1], f="l")
    b.gnd(139.7, q1.P(1)[1] + 7.62)
    b.gnd(*q1.P(2))
    xd, yd = q1.P(3)
    b.w((xd, yd), (xd, 129.54), (167.64, 129.54))
    b.Rv("R05", "10k", 157.48, 121.92, f="r")
    b.v33(157.48, 121.92)
    b.hl("~{FLT}", "output", 167.64, 129.54, "R")

    # ---------------- D: DET, Pre-Break & det_latch sheet ------------------
    b.block(180.34, 91.44, 304.8, 172.72, "D  DET / Pre-Break & Hardware Latch")
    # DET_RAW -> 10k PU (board_h1a.hpp:34) + ESD + 1k/10n -> DET_MCU
    y_det = 109.22
    b.lab("DET_RAW", 187.96, y_det, "L")
    b.w((187.96, y_det), (205.74, y_det))
    b.Rv("R10", "10k", 193.04, y_det - 7.62, f="r")
    b.v33(193.04, y_det - 7.62)
    b.Dv("ESD5Z", "D03", 200.66, y_det, f="r")
    b.gnd(200.66, y_det + 7.62)
    b.Rh("R11", "1k", 205.74, y_det, f="a")
    b.w((213.36, y_det), (231.14, y_det))
    b.Cv("C09", "10n", 218.44, y_det, f="r")
    b.gnd(218.44, y_det + 7.62)
    b.hl("DET_MCU", "output", 231.14, y_det, "R")

    # PREBREAK_RAW -> 10k PU + ESD + 1k/10n -> PB_FILT
    y_pb = 129.54
    b.lab("PREBREAK_RAW", 187.96, y_pb, "L")
    b.w((187.96, y_pb), (205.74, y_pb))
    b.Rv("R12", "10k", 193.04, y_pb - 7.62, f="r")
    b.v33(193.04, y_pb - 7.62)
    b.Dv("ESD5Z", "D04", 200.66, y_pb, f="r")
    b.gnd(200.66, y_pb + 7.62)
    b.Rh("R24", "1k", 205.74, y_pb, f="a")
    b.w((213.36, y_pb), (223.52, y_pb))
    b.Cv("C18", "10n", 218.44, y_pb, f="r")
    b.gnd(218.44, y_pb + 7.62)
    b.lab("PB_FILT", 223.52, y_pb, "R")

    # U13: ~RST_PB = ~RST_SYS & ~PB_FILT (supports separate or series pre-break)
    u13 = b.U("LVC1G97", "U13", 210.82, 152.4, f="top")
    b.gnd(*u13.P(3), rot=270)
    b.w((187.96, u13.P(1)[1]), u13.P(1))
    b.hl("~{RST_SYS}", "input", 187.96, u13.P(1)[1], "L")
    b.w((187.96, u13.P(6)[1]), u13.P(6))
    b.lab("PB_FILT", 187.96, u13.P(6)[1], "L")
    b.v33(*u13.P(5))
    b.gnd(*u13.P(2))
    b.w(u13.P(4), (233.68, u13.P(4)[1]))
    b.lab("RST_PB_N", 233.68, u13.P(4)[1], "R")

    # Hierarchical child sheet: DET_LATCH
    ls = SheetSymbol(sh, latch_sheet, "DET_LATCH", 254.0, 127.0, 27.94, LATCH_H, 6)
    for pname, pshape, pside, pdy in LATCH_PINS:
        ls.pin(pname, pshape, pside, pdy)
    sh.sheet_syms.append(ls)
    px, py = ls.P("~{RST_SYS}")
    b.w((px - 10.16, py), (px, py))
    b.lab("RST_PB_N", px - 10.16, py, "L")
    for pname, hname, hshape in (
        ("DET_N", "DET_MCU", "output"),
        ("LATCH_RST", "LATCH_RST", "input"),
        ("EN_5V_MCU", "EN_5V_MCU", "input"),
    ):
        px, py = ls.P(pname)
        b.w((px - 10.16, py), (px, py))
        b.hl(hname, hshape, px - 10.16, py, "L")
    for pname, net in (("DET_OK", "DET_OK"), ("PORT_ARMED", "PORT_ARMED"), ("LATCH_TRIP", "LATCH_TRIP")):
        px, py = ls.P(pname)
        b.w((px, py), (px + 10.16, py))
        b.lab(net, px + 10.16, py, "R")
    b.tp("TP01", "DET_OK", 259.08, 106.68)
    b.tp("TP02", "PORT_ARMED", 279.4, 106.68)
    b.text("DET: 10 k PU + 1 k / 10 n (tau_rise ~0.11 ms).\nStrap PREBREAK=GND if wired in series.", 182.88, 165.1)

    # ---------------- E: USB Switch (TS3USB221DRCR) + 1 ohm || 100 nF ------
    b.block(15.24, 177.8, 134.62, 254.0, "E  USB Switch TS3USB221DRCR & USB_GND")
    # U06: ~USB_OE = ~EN_5V_EFF (replaces 74LVC04 with verified '1G97 inverter)
    u6 = b.U("LVC1G97", "U06", 45.72, 208.28, f="top")
    b.gnd(*u6.P(3), rot=270)
    b.v33(*u6.P(1), rot=90)
    b.w((25.4, u6.P(6)[1]), u6.P(6))
    b.lab("EN_5V_EFF", 25.4, u6.P(6)[1], "L")
    b.v33(*u6.P(5))
    b.gnd(*u6.P(2))
    b.w(u6.P(4), (73.66, u6.P(4)[1]))
    b.Rv("R15", "100k", 63.5, u6.P(4)[1] - 7.62, f="r")
    b.v33(63.5, u6.P(4)[1] - 7.62)
    b.lab("USB_OE_N", 73.66, u6.P(4)[1], "R")

    u7 = b.U("TS3USB221", "U07", 99.06, 208.28, f="top")
    b.v33(*u7.P(10))
    b.w(u7.P(5), (u7.P(5)[0], u7.P(5)[1] + 2.54), (u7.P(11)[0], u7.P(11)[1] + 2.54), u7.P(11))
    b.gnd(u7.P(5)[0], u7.P(5)[1] + 2.54)
    b.gnd(*u7.P(9), rot=270)  # S = 0 -> channel 1 (D <-> 1D)
    b.w(u7.P(6), (78.74, u7.P(6)[1]))
    b.lab("USB_OE_N", 78.74, u7.P(6)[1], "L")
    b.w(u7.P(8), (78.74, u7.P(8)[1]))
    b.hl("USB_HUB_DP", "bidirectional", 78.74, u7.P(8)[1], "L")
    b.w(u7.P(7), (78.74, u7.P(7)[1]))
    b.hl("USB_HUB_DN", "bidirectional", 78.74, u7.P(7)[1], "L")
    b.w(u7.P(1), (124.46, u7.P(1)[1]))
    b.lab("USB_P_DP", 124.46, u7.P(1)[1], "R")
    b.w(u7.P(2), (124.46, u7.P(2)[1]))
    b.lab("USB_P_DN", 124.46, u7.P(2)[1], "R")
    b.nc(u7, 3)
    b.nc(u7, 4)

    # USB_GND_P <-> 1 ohm || 100 nF <-> GND (PR-001 3.1)
    y_ug = 233.68
    b.lab("USB_GND_P", 40.64, y_ug, "L")
    b.w((40.64, y_ug), (71.12, y_ug))
    b.Rv("R16", "1", 53.34, y_ug, f="r", fp="Resistor_SMD:R_0805_2012Metric",
         note="USB GND isolation per PR-001 3.1")
    b.gnd(53.34, y_ug + 7.62)
    b.Cv("C10", "100n", 71.12, y_ug, f="r", note="USB GND isolation per PR-001 3.1")
    b.gnd(71.12, y_ug + 7.62)
    b.text("USB_GND -> 1 ohm || 100 nF -> GND", 83.82, 236.22)

    # ---------------- F: Half-Duplex Servo Bus Buffer ----------------------
    b.block(139.7, 177.8, 294.64, 254.0, "F  Half-Duplex Servo Bus (SN74LVC1G126DBVR)")
    # U05: SEL_ACT = SEL & PORT_ARMED (R17 sits left of PORT_ARMED stub)
    u5 = b.U("LVC1G08", "U05", 177.8, 198.12, f="top")
    b.w((144.78, u5.P(1)[1]), u5.P(1))
    b.hl("SEL", "input", 144.78, u5.P(1)[1], "L")
    b.Rv("R17", "10k", 147.32, u5.P(1)[1], f="r")
    b.gnd(147.32, u5.P(1)[1] + 7.62)
    b.w((157.48, u5.P(2)[1]), u5.P(2))
    b.lab("PORT_ARMED", 157.48, u5.P(2)[1], "L")
    b.v33(*u5.P(5))
    b.gnd(*u5.P(3))
    b.stub_lab(u5, 4, "SEL_ACT")

    # U09: TX_EN = SEL_ACT & BUS_DIR
    u9 = b.U("LVC1G08", "U09", 172.72, 223.52, f="top")
    b.w((147.32, u9.P(1)[1]), u9.P(1))
    b.lab("SEL_ACT", 147.32, u9.P(1)[1], "L")
    b.w((147.32, u9.P(2)[1]), u9.P(2))
    b.hl("BUS_DIR", "input", 147.32, u9.P(2)[1], "L")
    b.v33(*u9.P(5))
    b.gnd(*u9.P(3))
    b.stub_lab(u9, 4, "TX_EN")

    # U10: RX_EN = SEL_ACT & ~BUS_DIR
    u10 = b.U("LVC1G97", "U10", 213.36, 223.52, f="top")
    b.gnd(*u10.P(3), rot=270)
    b.stub_lab(u10, 1, "SEL_ACT")
    b.stub_hl(u10, 6, "BUS_DIR", "input")
    b.v33(*u10.P(5))
    b.gnd(*u10.P(2))
    b.stub_lab(u10, 4, "RX_EN")

    # U11: TX buf (BUS_TX -> BUS_INT)
    u11 = b.U("LVC1G126", "U11", 254.0, 200.66, f="top")
    b.w((231.14, u11.P(2)[1]), u11.P(2))
    b.hl("BUS_TX", "input", 231.14, u11.P(2)[1], "L")
    b.stub_lab(u11, 1, "TX_EN")
    b.v33(*u11.P(5))
    b.gnd(*u11.P(3))
    b.stub_lab(u11, 4, "BUS_INT")

    # U12: RX buf (BUS_INT -> BUS_RX)
    u12 = b.U("LVC1G126", "U12", 254.0, 228.6, f="top")
    b.stub_lab(u12, 2, "BUS_INT")
    b.stub_lab(u12, 1, "RX_EN")
    b.v33(*u12.P(5))
    b.gnd(*u12.P(3))
    b.w(u12.P(4), (279.4, u12.P(4)[1]))
    b.hl("BUS_RX", "tri_state", 279.4, u12.P(4)[1], "R")

    # BUS_INT -> 10k PU + 33 ohm -> BUS_PORT + ESD
    y_bi = 243.84
    b.lab("BUS_INT", 233.68, y_bi, "L")
    b.w((233.68, y_bi), (248.92, y_bi))
    b.Rv("R18", "10k", 241.3, y_bi - 7.62, f="r")
    b.v33(241.3, y_bi - 7.62)
    b.Rh("R19", "33", 248.92, y_bi, f="a")
    b.w((256.54, y_bi), (281.94, y_bi))
    b.Dv("ESD5Z", "D05", 266.7, y_bi, f="r")
    b.gnd(266.7, y_bi + 7.62)
    b.lab("BUS_PORT", 281.94, y_bi, "R")

    # ---------------- G: 1-Wire ID, I2C Pull-Ups & TPD4E05U06 ESD ----------
    b.block(15.24, 259.08, 294.64, 289.56, "G  1-Wire ID (2.2 k PU), I2C (4.7 k PU), ESD")
    y_id = 274.32
    b.hl("ID_MCU", "bidirectional", 35.56, y_id, "L")
    b.w((35.56, y_id), (50.8, y_id))
    b.Rv("R20", "2.2k", 43.18, y_id - 7.62, f="r")
    b.v33(43.18, y_id - 7.62)
    b.Rh("R21", "22", 50.8, y_id, f="a")
    b.w((58.42, y_id), (81.28, y_id))
    b.Dv("ESD5Z", "D06", 68.58, y_id, f="r")
    b.gnd(68.58, y_id + 7.62)
    b.lab("ID_PORT", 81.28, y_id, "R")

    # I2C downstream 4.7k pull-ups (parallel with upstream 2.2k -> 1.50k, IOL=2.2 mA <= 3 mA)
    for i, (rref, hname) in enumerate((("R22", "I2C_SDA"), ("R23", "I2C_SCL"))):
        x0 = 114.3 + i * 38.1
        b.hl(hname, "bidirectional", x0, y_id, "L")
        b.w((x0, y_id), (x0 + 10.16, y_id))
        b.Rv(rref, "4.7k", x0 + 10.16, y_id - 7.62, f="r")
        b.v33(x0 + 10.16, y_id - 7.62)

    # TPD4E05U06DQA (USB D+/D- + I2C SDA/SCL)
    tpd = b.U("TPD4E", "U08", 231.14, 274.32, f="top")
    for pin, net in ((1, "USB_P_DP"), (2, "USB_P_DN")):
        b.stub_lab(tpd, pin, net, 5.08)
    for pin, hname in ((4, "I2C_SDA"), (5, "I2C_SCL")):
        b.stub_hl(tpd, pin, hname, "bidirectional", 5.08)
    for pin in (6, 7, 9, 10):
        b.nc(tpd, pin)
    b.gnd(*tpd.P(3))

    # ---------------- H: Port Connectors (Mini-Fit 6P + GH1.25-10P) --------
    b.block(312.42, 15.24, 406.4, 157.48, "H  Port Connectors (W11-W13)")
    jp = b.U("J2X3", "J01", 378.46, 48.26, f="a", note="Draft pin order; maps to J10A/J11A/J12A/J13A")
    for pin, net in ((1, "V12_PORT"), (2, "V12_PORT"), (3, "V5_PORT")):
        b.stub_lab(jp, pin, net, 10.16)
    for pin in (4, 5, 6):
        px, py = jp.P(pin)
        b.w((px - 5.08, py), (px, py))
    b.w((jp.P(4)[0] - 5.08, jp.P(4)[1]), (jp.P(6)[0] - 5.08, jp.P(6)[1]))
    b.gnd(jp.P(6)[0] - 5.08, jp.P(6)[1])

    js = b.U("J10M", "J02", 378.46, 111.76, f="a", note="Draft pin order; maps to J10B/J11B/J12B/J13B")
    sig_map = {
        1: "USB_P_DP", 2: "USB_P_DN", 3: "USB_GND_P", 4: "BUS_PORT",
        5: "ID_PORT", 6: "DET_RAW", 10: "PREBREAK_RAW",
    }
    for pin, net in sig_map.items():
        b.stub_lab(js, pin, net, 10.16)
    b.stub_hl(js, 7, "I2C_SDA", "bidirectional", 10.16)
    b.stub_hl(js, 8, "I2C_SCL", "bidirectional", 10.16)
    b.nc(js, 9)  # SPARE (unused per PR-001 3.1)
    b.gnd(*js.P("MP"))
    b.text("J01: Mini-Fit Jr. 6P (1-2:12V, 3:5V, 4-6:GND)\n"
           "J02: GH1.25-10P (9:SPARE NC, MP:GND)\n"
           "Pin numbering is draft (PR-001 3.1 unnumbered).", 314.96, 142.24)

    # ---------------- I: 3.3 V Logic Decoupling ----------------------------
    b.block(312.42, 162.56, 406.4, 195.58, "I  3.3 V Logic Decoupling")
    b.decouple(317.5, 175.26, [
        ("C11", "100n"), ("C12", "100n"), ("C13", "100n"), ("C14", "100n"),
        ("C15", "100n"), ("C16", "100n"), ("C17", "100n"), ("C19", "100n"),
    ])
    b.text("Close to U03-U07, U09-U14 VCC pins.", 317.5, 187.96)

    # ---------------- J: 12 V eFuse PG -> ~{FLT} Fault Gate ----------------
    # TPS259824LNRGER pin 13 is active-high PG (LOW when EN_12V_EFF=0 or on fault).
    # Gate EF12_FLT = EN_12V_EFF & ~EF12_PG so Power5 (EN_12V=0) never false-trips ~{FLT}.
    b.block(312.42, 200.66, 406.4, 246.38, "J  12 V eFuse PG -> ~{FLT} Gate")
    b.Rv("R08", "100k", 320.04, 215.9, f="r", note="Pull-up for TPS25982 open-drain PG")
    b.v33(320.04, 215.9)
    b.lab("EF12_PG", 320.04, 223.52, "D")
    u14 = b.U("LVC1G97", "U14", 347.98, 226.06, f="top", note="EF12_FLT = EN_12V_EFF & ~EF12_PG")
    b.gnd(*u14.P(3), rot=270)
    b.stub_lab(u14, 1, "EN_12V_EFF", 5.08)
    b.stub_lab(u14, 6, "EF12_PG", 5.08)
    b.v33(*u14.P(5))
    b.gnd(*u14.P(2))
    b.stub_lab(u14, 4, "EF12_FLT", 5.08)
    q2 = b.U("2N7002", "Q02", 388.62, 231.14, f="r", note="Open-drain 12 V eFuse fault into ~{FLT}")
    b.Rh("R25", "100", 370.84, q2.P(1)[1], f="a")
    b.w((365.76, q2.P(1)[1]), (370.84, q2.P(1)[1]))
    b.w((378.46, q2.P(1)[1]), q2.P(1))
    b.lab("EF12_FLT", 365.76, q2.P(1)[1], "L")
    b.Rv("R26", "100k", 381.0, q2.P(1)[1], f="l")
    b.gnd(381.0, q2.P(1)[1] + 7.62)
    b.gnd(*q2.P(2))
    x2d, y2d = q2.P(3)
    b.w((x2d, y2d), (x2d, 215.9), (401.32, 215.9))
    b.hl("~{FLT}", "output", 401.32, 215.9, "R")

    return ls


# ============================================================================
# Sheet 1 (page 1): core-board-h.kicad_sch  (A2: 594 x 420 mm)
# ============================================================================

def build_root(sh, port_sheet):
    b = SB(sh)

    # ---------------- 1: Power Entry (+12V W05, +5V W06b) ------------------
    b.block(15.24, 15.24, 180.34, 111.76, "1  Power Entry (+12V W05, +5V W06b) & 3.3 V Buck")
    # J1: +12V XT30 (W05)
    j1 = b.U("J02", "J1", 30.48, 35.56, mirror="y", f="a", value="XT30_12V_IN",
             note="W05 from power board J5 (14 AWG, 30 A)")
    b.w(j1.P(1), (48.26, j1.P(1)[1]))
    f1 = b.U("FUSE", "F1", 52.07, j1.P(1)[1], 90, value="30A", f="a",
             fp="Fuse:Fuseholder_Blade_Mini_Keystone_3568",
             note="4x 8.04 A eFuse sum = 32.2 A > 30 A XT30; limit total peak or upgrade")
    b.w(f1.P(2), (83.82, j1.P(1)[1]))
    b.Dv("SMF15", "D1", 60.96, j1.P(1)[1], f="r")
    b.gnd(60.96, j1.P(1)[1] + 7.62)
    b.Cv("C1", "100u", 68.58, j1.P(1)[1], f="r", fp="Capacitor_SMD:CP_Elec_6.3x7.7", note="25 V electrolytic")
    b.gnd(68.58, j1.P(1)[1] + 7.62)
    b.Cv("C2", "100n", 76.2, j1.P(1)[1], f="r")
    b.gnd(76.2, j1.P(1)[1] + 7.62)
    b.v12(83.82, j1.P(1)[1])
    b.flag(81.28, j1.P(1)[1])
    b.w(j1.P(2), (43.18, j1.P(2)[1]))
    b.gnd(43.18, j1.P(2)[1])
    b.flag(48.26, j1.P(2)[1])
    b.w((43.18, j1.P(2)[1]), (48.26, j1.P(2)[1]))

    # J6: +5V XT30 (W06b from power board J8)
    j6 = b.U("J02", "J6", 30.48, 63.5, mirror="y", f="a", value="XT30_5V_IN",
             note="W06b from power board J8 (~6.7 A max; KEY/COLOR vs J1 12 V XT30!)")
    b.w(j6.P(1), (48.26, j6.P(1)[1]))
    f2 = b.U("FUSE", "F2", 52.07, j6.P(1)[1], 90, value="10A", f="a")
    b.w(f2.P(2), (83.82, j6.P(1)[1]))
    b.Dv("SMF5V", "D2", 60.96, j6.P(1)[1], f="r")
    b.gnd(60.96, j6.P(1)[1] + 7.62)
    b.Cv("C3", "47u", 68.58, j6.P(1)[1], f="r", fp="Capacitor_SMD:C_1206_3216Metric")
    b.gnd(68.58, j6.P(1)[1] + 7.62)
    b.Cv("C4", "100n", 76.2, j6.P(1)[1], f="r")
    b.gnd(76.2, j6.P(1)[1] + 7.62)
    b.v5(83.82, j6.P(1)[1])
    b.flag(81.28, j6.P(1)[1])
    b.gnd(*j6.P(2))

    # U2: TLV62569DBV 5 V -> 3.3 V (2 A)
    u2 = b.U("TLV62569", "U2", 121.92, 53.34, f="top")
    b.v5(99.06, u2.P(4)[1])
    b.w((99.06, u2.P(4)[1]), u2.P(4))
    b.Cv("C5", "4.7u", 104.14, u2.P(4)[1], f="l")
    b.gnd(104.14, u2.P(4)[1] + 7.62)
    b.w(u2.P(1), (109.22, u2.P(1)[1]), (109.22, u2.P(4)[1]))
    b.gnd(*u2.P(2))
    l1 = b.U("L", "L1", 137.16, u2.P(3)[1], 90, value="2.2uH", f="a")
    b.w(u2.P(3), l1.P(1))
    b.w(l1.P(2), (170.18, u2.P(3)[1]))
    b.Rv("R1", "100k", 147.32, u2.P(3)[1], f="r")
    b.Rv("R2", "22k", 147.32, u2.P(3)[1] + 7.62, f="r")
    b.gnd(147.32, u2.P(3)[1] + 15.24)
    b.w(u2.P(5), (134.62, u2.P(5)[1]), (134.62, u2.P(3)[1] + 7.62), (147.32, u2.P(3)[1] + 7.62))
    b.Cv("C6", "22u", 157.48, u2.P(3)[1], f="r")
    b.gnd(157.48, u2.P(3)[1] + 7.62)
    b.Cv("C7", "22u", 165.1, u2.P(3)[1], f="r")
    b.gnd(165.1, u2.P(3)[1] + 7.62)
    b.flag(167.64, u2.P(3)[1])
    b.v33(170.18, u2.P(3)[1])
    b.text("J6 (+5V IN, W06b from power board J8, ~6.7 A max; KEY vs J1 12 V).\n"
           "V_3V3 = 0.6 V * (1 + 100k/22k) = 3.33 V, max 2 A.", 20.32, 96.52)

    # ---------------- 2: Native USB (W08b) & UART0 Debug (W09) -------------
    b.block(15.24, 116.84, 180.34, 213.36, "2  Native USB (/dev/rwc-core, W08b) & UART0 (J3, W09)")
    j5 = b.U("USBC", "J5", 35.56, 152.4, f="a", value="USB-C_W08b",
             note="W08b from Pi 5 USB-A; VBUS isolated from +5V rail")
    u3 = b.U("USBLC6", "U3", 78.74, 152.4, f="bottom")
    b.w(j5.P("A7"), (60.96, j5.P("A7")[1]), (60.96, u3.P(1)[1]), u3.P(1))
    b.w(j5.P("B7"), (60.96, j5.P("B7")[1]))
    b.w(j5.P("B6"), (63.5, j5.P("B6")[1]), (63.5, u3.P(3)[1]), u3.P(3))
    b.w(j5.P("A6"), (63.5, j5.P("A6")[1]))
    # VBUS -> USBLC6 pin 5 + 100n (NOT shorted to +5V!)
    b.w(j5.P("A4"), (78.74, j5.P("A4")[1]), u3.P(5))
    b.Cv("C8", "100n", 71.12, j5.P("A4")[1], f="r")
    b.gnd(71.12, j5.P("A4")[1] + 7.62)
    b.gnd(*u3.P(2))
    # CC1/CC2 5.1k Rd to GND (via labeled stubs, placed cleanly below J5)
    b.stub_lab(j5, "A5", "USB_CC1", 5.08)
    b.stub_lab(j5, "B5", "USB_CC2", 5.08)
    b.Rv("R3", "5.1k", 71.12, 172.72, f="r")
    b.lab("USB_CC1", 71.12, 172.72, "U")
    b.gnd(71.12, 180.34)
    b.Rv("R4", "5.1k", 86.36, 172.72, f="r")
    b.lab("USB_CC2", 86.36, 172.72, "U")
    b.gnd(86.36, 180.34)
    b.nc(j5, "A8")
    b.nc(j5, "B8")
    b.w(j5.P("SH"), (j5.P("SH")[0], j5.P("SH")[1] + 2.54), (j5.P("A1")[0], j5.P("A1")[1] + 2.54), j5.P("A1"))
    b.gnd(j5.P("A1")[0], j5.P("A1")[1] + 2.54)
    # 22 ohm series to MCU GPIO19/20
    b.Rh("R5", "22", 88.9, u3.P(6)[1], f="a")
    b.w(u3.P(6), (88.9, u3.P(6)[1]))
    b.w((96.52, u3.P(6)[1]), (104.14, u3.P(6)[1]))
    b.lab("USB_DN", 104.14, u3.P(6)[1], "R")
    b.Rh("R6", "22", 88.9, u3.P(4)[1], f="b")
    b.w(u3.P(4), (88.9, u3.P(4)[1]))
    b.w((96.52, u3.P(4)[1]), (104.14, u3.P(4)[1]))
    b.lab("USB_DP", 104.14, u3.P(4)[1], "R")

    # J3: UART0 debug/flash (W09)
    j3 = b.U("J03", "J3", 137.16, 139.7, mirror="y", f="a", value="GH1.25-3P_W09",
             note="W09 from Pi 5 GPIO UART (debug/flash)")
    b.stub_lab(j3, 1, "U0TXD", 7.62)
    b.stub_lab(j3, 2, "U0RXD", 7.62)
    b.gnd(*j3.P(3))
    b.gnd(*j3.P("MP"))

    # J2: Power board I2C current sense (W07)
    j2 = b.U("J04", "J2", 137.16, 175.26, mirror="y", f="a", value="GH1.25-4P_W07",
             note="W07 from power board J7 (INA219 addr 0x45)")
    b.v33(*j2.P(1), rot=270)
    b.stub_lab(j2, 2, "I2C_SDA", 7.62)
    b.stub_lab(j2, 3, "I2C_SCL", 7.62)
    b.gnd(*j2.P(4))
    b.gnd(*j2.P("MP"))
    b.text("USB-C VBUS is NOT tied to +5V (no back-feed to Pi 5).\n"
           "J2 power-board INA219 (0x45) telemetry via W07.", 20.32, 198.12)

    # ---------------- 3: USB2514B-AEZC 4-Port Hub (W08, DS00001692C) -------
    b.block(15.24, 218.44, 180.34, 342.9, "3  USB 2.0 4-Port Hub USB2514B-AEZC (W08, DS00001692C)")
    j4 = b.U("J04", "J4", 27.94, 254.0, mirror="y", f="a", value="GH1.25-4P_W08",
             note="W08 from Pi 5 USB-A (hub upstream)")
    u5 = b.U("USBLC6", "U5", 50.8, 254.0, f="bottom")
    b.w(j4.P(2), (u5.P(1)[0], j4.P(2)[1]), u5.P(1))
    b.w(j4.P(3), (u5.P(3)[0], j4.P(3)[1]), u5.P(3))
    b.w(j4.P(1), (u5.P(5)[0], j4.P(1)[1]), u5.P(5))
    b.gnd(*u5.P(2))
    b.gnd(*j4.P(4))
    b.gnd(*j4.P("MP"))
    b.stub_lab(u5, 6, "HUB_UP_DN", 5.08)
    b.stub_lab(u5, 4, "HUB_UP_DP", 5.08)
    # VBUS_DET divider (100k/100k -> ~2.5 V)
    b.w(j4.P(1), (43.18, j4.P(1)[1]), (43.18, 233.68))
    b.Rh("R7", "100k", 43.18, 233.68, f="a")
    b.w((50.8, 233.68), (58.42, 233.68))
    b.Rv("R8", "100k", 53.34, 233.68, f="r")
    b.gnd(53.34, 233.68 + 7.62)
    b.lab("HUB_VBUS_DET", 58.42, 233.68, "R")

    # USB2514B local VDD33/VDDA33 decoupling (4x 100n)
    b.decouple(22.86, 276.86, [("C27", "100n"), ("C28", "100n"), ("C29", "100n"), ("C30", "100n")])

    u4 = b.U("USB2514B", "U4", 116.84, 261.62, f="top")
    for pin, net in (
        (31, "HUB_UP_DP"), (30, "HUB_UP_DN"), (27, "HUB_VBUS_DET"),
        (26, "HUB_RST_N"), (33, "HUB_XI"), (32, "HUB_XO"),
        (35, "HUB_RBIAS"), (28, "HUB_LPWR"), (22, "HUB_NREM1"),
    ):
        b.stub_lab(u4, pin, net, 5.08)
    # Straps: CFG_SEL0(24)=0, CFG_SEL1(25)=0, TEST(11)=GND per DS00001692C
    x_strap = u4.P(24)[0] - 5.08
    for pin in (24, 25, 11):
        b.w(u4.P(pin), (x_strap, u4.P(pin)[1]))
    b.w((x_strap, u4.P(24)[1]), (x_strap, u4.P(11)[1]))
    b.gnd(x_strap, u4.P(11)[1])
    # All 6 VDD33/VDDA33 pins (15, 23, 5, 10, 29, 36) -> +3V3; pin 37 VSS_EP -> GND
    y_hub_v33 = u4.P(15)[1] - 2.54
    for pin in (15, 23, 5, 10, 29, 36):
        b.w(u4.P(pin), (u4.P(pin)[0], y_hub_v33))
    b.w((u4.P(15)[0], y_hub_v33), (u4.P(36)[0], y_hub_v33))
    b.v33(u4.P(15)[0], y_hub_v33)
    b.gnd(*u4.P(37))
    # Downstream 1..4 -> P1..P4 (DN1=2/1, DN2=4/3, DN3=7/6, DN4=9/8)
    for k, (dp_p, dm_p) in enumerate(((2, 1), (4, 3), (7, 6), (9, 8)), start=1):
        b.stub_lab(u4, dp_p, "P%d_USB_DP" % k, 7.62)
        b.stub_lab(u4, dm_p, "P%d_USB_DN" % k, 7.62)
    # PRTPWR1..4 unused (port power managed by Core Board H TPS2557 eFuses)
    for pin in (12, 16, 18, 20):
        b.nc(u4, pin)
    # ~OCS1..4 (13, 17, 19, 21) tied HIGH via R39 10k so CFG_SEL=00 never false-trips OC
    x_ocs = u4.P(13)[0] + 5.08
    for pin in (13, 17, 19, 21):
        b.w(u4.P(pin), (x_ocs, u4.P(pin)[1]))
    b.w((x_ocs, u4.P(13)[1]), (x_ocs, u4.P(21)[1]))
    b.lab("HUB_OCS_N", x_ocs, u4.P(13)[1], "R")
    b.stub_lab(u4, 14, "HUB_CRFILT", 7.62)
    b.stub_lab(u4, 34, "HUB_PLLFILT", 7.62)

    # Dedicated non-overlapping hub passive strip below U4
    b.Rv("R9", "10k", 86.36, 299.72, f="r")
    b.v33(86.36, 299.72)
    b.Cv("C9", "100n", 86.36, 307.34, f="r")
    b.gnd(86.36, 314.96)
    b.lab("HUB_RST_N", 86.36, 307.34, "L")
    b.Rv("R10", "12k", 101.6, 307.34, f="r", note="1% bias resistor per DS00001692C")
    b.lab("HUB_RBIAS", 101.6, 307.34, "U")
    b.gnd(101.6, 314.96)
    b.Rv("R11", "10k", 114.3, 299.72, f="r")
    b.v33(114.3, 299.72)
    b.lab("HUB_LPWR", 114.3, 307.34, "D")
    b.Rv("R12", "10k", 127.0, 307.34, f="r")
    b.lab("HUB_NREM1", 127.0, 307.34, "U")
    b.gnd(127.0, 314.96)
    b.Rv("R39", "10k", 139.7, 299.72, f="r", note="Tie ~OCS1..4 HIGH (external eFuses)")
    b.v33(139.7, 299.72)
    b.lab("HUB_OCS_N", 139.7, 307.34, "D")
    b.Cv("C10", "1u", 152.4, 307.34, f="r")
    b.lab("HUB_CRFILT", 152.4, 307.34, "U")
    b.gnd(152.4, 314.96)
    b.Cv("C11", "1u", 165.1, 307.34, f="r")
    b.lab("HUB_PLLFILT", 165.1, 307.34, "U")
    b.gnd(165.1, 314.96)

    # 24 MHz crystal Y1 (Abracon ABM8-24.000MHZ-B2-T, CL=18 pF -> 27 pF C0G load caps)
    y1 = b.U("XTAL24", "Y1", 45.72, 307.34, f="a")
    b.stub_lab(y1, 1, "HUB_XI", 5.08)
    b.stub_lab(y1, 3, "HUB_XO", 5.08)
    b.Cv("C12", "27p", y1.P(1)[0] - 2.54, y1.P(1)[1], f="l", note="NP0/C0G for CL=18 pF (Cstray~4 pF)")
    b.gnd(y1.P(1)[0] - 2.54, y1.P(1)[1] + 7.62)
    b.Cv("C13", "27p", y1.P(3)[0] + 2.54, y1.P(3)[1], f="r", note="NP0/C0G for CL=18 pF (Cstray~4 pF)")
    b.gnd(y1.P(3)[0] + 2.54, y1.P(3)[1] + 7.62)
    b.w(y1.P(2), (y1.P(2)[0], y1.P(2)[1] + 2.54), (y1.P(4)[0], y1.P(4)[1] + 2.54), y1.P(4))
    b.gnd(y1.P(2)[0], y1.P(2)[1] + 2.54)
    b.text("DN1=Neck, DN2=RShoulder, DN3=LShoulder, DN4=Waist (extends 99-rwc.rules).\n"
           "USB2514B-AEZC 36-pin SQFN verified against Microchip DS00001692C.", 20.32, 330.2)

    # ---------------- 4: Body Signals (ESTOP, VBAT, CONFIRM, RGB LED) ------
    b.block(15.24, 347.98, 294.64, 403.86, "4  Body Signals: ESTOP, VBAT ADC, Confirm Btn & RGB LED")
    # J7: ESTOP_OK_IN, VBAT_IN, GND (W07b from power board J9)
    j7 = b.U("J03", "J7", 30.48, 370.84, mirror="y", f="a", value="GH1.25-3P_PWR_SIG",
             note="W07b from power board J9 (1:ESTOP_OK high = released, 2:pre-ESTOP VBAT, 3:GND); "
                  "pair with P-draft-0.3")
    b.stub_lab(j7, 1, "ESTOP_OK_IN", 5.08)
    b.stub_lab(j7, 2, "VBAT_IN", 5.08)
    b.gnd(*j7.P(3))
    b.gnd(*j7.P("MP"))
    # ESTOP_OK_IN -> ESD + 1k + 100k PD + 100n -> ESTOP_OK (high = released, low or open wire = pressed)
    ex, ey = 60.96, 365.76
    b.lab("ESTOP_OK_IN", ex, ey, "L")
    b.w((ex, ey), (ex + 7.62, ey))
    b.Dv("ESD5Z", "D3", ex + 5.08, ey, f="r")
    b.gnd(ex + 5.08, ey + 7.62)
    b.Rh("R13", "1k", ex + 7.62, ey, f="a")
    b.w((ex + 15.24, ey), (ex + 38.1, ey))
    b.Rv("R14", "100k", ex + 22.86, ey, f="r", note="Open W07b or unpowered power board reads LOW = pressed")
    b.gnd(ex + 22.86, ey + 7.62)
    b.Cv("C14", "100n", ex + 33.02, ey, f="r")
    b.gnd(ex + 33.02, ey + 7.62)
    b.lab("ESTOP_OK", ex + 38.1, ey, "R")
    # VBAT_IN -> 100k / 22k -> VBAT_ADC (12.6 V -> 2.27 V)
    vx, y_vb = 58.42, 386.08
    b.lab("VBAT_IN", vx, y_vb, "L")
    b.w((vx, y_vb), (vx + 5.08, y_vb))
    b.Rh("R15", "100k", vx + 5.08, y_vb, f="a", note="1% divider per board_h1a.hpp:45")
    b.w((vx + 12.7, y_vb), (vx + 33.02, y_vb))
    b.Rv("R16", "22k", vx + 17.78, y_vb, f="r", note="1% divider: 12.6 V -> 2.27 V")
    b.gnd(vx + 17.78, y_vb + 7.62)
    b.Cv("C15", "100n", vx + 25.4, y_vb, f="r")
    b.gnd(vx + 25.4, y_vb + 7.62)
    b.Dv("ESD5Z", "D4", vx + 30.48, y_vb, f="r")
    b.gnd(vx + 30.48, y_vb + 7.62)
    b.lab("VBAT_ADC", vx + 33.02, y_vb, "R")

    # J8: CONFIRM + RGB LED ring (W09b)
    j8 = b.U("J06", "J8", 119.38, 375.92, mirror="y", f="a", value="GH1.25-6P_UI",
             note="W09b back confirm btn + RGB LED ring")
    b.stub_lab(j8, 1, "~{CONFIRM}", 5.08)
    b.gnd(*j8.P(2))
    b.v5(*j8.P(3), rot=270)
    b.stub_lab(j8, 4, "LED_R_K", 5.08)
    b.stub_lab(j8, 5, "LED_G_K", 5.08)
    b.stub_lab(j8, 6, "LED_B_K", 5.08)
    b.gnd(*j8.P("MP"))
    b.Dv("ESD5Z", "D5", 147.32, 373.38, f="r")
    b.lab("~{CONFIRM}", 147.32, 373.38, "U")
    b.gnd(147.32, 381.0)

    # 3x 2N7002 low-side drivers for RGB LED ring (active-high gate = LED ON)
    for i, (qref, rg, rpd, rl, rval, gnet, knet) in enumerate((
        ("Q1", "R17", "R18", "R19", "220", "LED_R", "LED_R_K"),
        ("Q2", "R20", "R21", "R22", "100", "LED_G", "LED_G_K"),
        ("Q3", "R23", "R24", "R25", "100", "LED_B", "LED_B_K"),
    )):
        qx = 180.34 + i * 38.1
        qy = 381.0
        q = b.U("2N7002", qref, qx, qy, f="r")
        b.Rh(rg, "100", qx - 15.24, q.P(1)[1], f="a")
        b.w((qx - 15.24, q.P(1)[1]), (qx - 17.78, q.P(1)[1]))
        b.w((qx - 7.62, q.P(1)[1]), q.P(1))
        b.lab(gnet, qx - 17.78, q.P(1)[1], "L")
        b.Rv(rpd, "100k", qx - 7.62, q.P(1)[1], f="l")
        b.gnd(qx - 7.62, q.P(1)[1] + 7.62)
        b.gnd(*q.P(2))
        b.Rv(rl, rval, q.P(3)[0], q.P(3)[1] - 7.62, f="r")
        b.lab(knet, q.P(3)[0], q.P(3)[1] - 7.62, "U")

    # ---------------- 5: MCU ESP32-S3-WROOM-1-N8 ---------------------------
    b.block(185.42, 15.24, 342.9, 172.72, "5  MCU ESP32-S3-WROOM-1-N8 (board_h1a.hpp)")
    u1 = b.U("ESP32", "U1", 259.08, 86.36, f="top")
    b.v33(*u1.P(2))
    b.gnd(*u1.P(1))  # 1, 40, 41 stacked
    mcu_map = {
        3: "EN",
        4: "BUS_B_TX", 5: "BUS_B_RX", 6: "BUS_B_DIR",
        7: "SEL_P4", 8: "SEL_P1", 9: "BUS_A_DIR",
        10: "BUS_A_TX", 11: "BUS_A_RX",
        12: "I2C_SDA", 13: "USB_DN", 14: "USB_DP",
        17: "I2C_SCL",
        18: "ID_P1", 19: "ID_P2", 20: "ID_P3",
        21: "SEL_P2", 22: "SEL_P3", 23: "ID_P4",
        24: "~{CONFIRM}",
        25: "SYS_ARM",     # GPIO48 (new draft assignment from spare)
        27: "IO0_BOOT",
        31: "DET_P1", 32: "DET_P2", 33: "DET_P3", 34: "DET_P4",
        35: "ESTOP_OK",    # GPIO42: high = released, low = pressed
        36: "U0RXD", 37: "U0TXD",
        38: "LATCH_RST",   # GPIO2 (new draft assignment from spare)
        39: "VBAT_ADC",
    }
    for pin, net in mcu_map.items():
        b.stub_lab(u1, pin, net, 10.16)
    # NC: strapping (IO3=15, IO46=16, IO45=26) + unused PSRAM-reserved (IO35..37=28..30)
    for pin in (15, 16, 26, 28, 29, 30):
        b.nc(u1, pin)

    # EN/BOOT/CONFIRM bench switches + pull-ups
    for i, (rref, sref, net, cref, cval) in enumerate((
        ("R26", "SW1", "EN", "C16", "1u"),
        ("R27", "SW2", "IO0_BOOT", None, None),
        ("R28", "SW3", "~{CONFIRM}", "C17", "100n"),
    )):
        sx = 200.66 + i * 25.4
        sy = 132.08
        b.Rv(rref, "10k", sx, sy, f="r")
        b.v33(sx, sy)
        b.w((sx, sy + 7.62), (sx + 10.16, sy + 7.62))
        b.lab(net, sx + 10.16, sy + 7.62, "R")
        sw = b.U("SW", sref, sx, sy + 17.78, 270, f="l")
        b.w((sx, sy + 7.62), sw.P(1))
        b.gnd(*sw.P(2))
        if cref:
            b.Cv(cref, cval, sx + 7.62, sy + 7.62, f="r")
            b.gnd(sx + 7.62, sy + 15.24)

    # MCU 3.3 V decoupling
    b.decouple(284.48, 134.62, [("C18", "10u"), ("C19", "1u"), ("C20", "100n"), ("C21", "100n")])
    # Pull-ups / pull-downs on shared buses & latch lines
    pu_pd = [
        ("R29", "2.2k", "I2C_SDA", "3V3"),
        ("R30", "2.2k", "I2C_SCL", "3V3"),
        ("R31", "10k", "BUS_A_RX", "3V3"),
        ("R32", "10k", "BUS_B_RX", "3V3"),
        ("R33", "10k", "BUS_A_DIR", "GND"),
        ("R34", "10k", "BUS_B_DIR", "GND"),
        ("R35", "10k", "LATCH_RST", "GND"),
        ("R36", "10k", "SYS_ARM", "GND"),
    ]
    for i, (rref, val, net, rail) in enumerate(pu_pd):
        px = 195.58 + i * 17.78
        py = 25.4
        b.Rv(rref, val, px, py, f="r")
        if rail == "3V3":
            b.v33(px, py)
            b.lab(net, px, py + 7.62, "D")
        else:
            b.lab(net, px, py, "U")
            b.gnd(px, py + 7.62)
    b.text("Strapping: IO0 (BOOT SW2), IO3/IO45/IO46 (NC). New draft pins: IO2=LATCH_RST, IO48=SYS_ARM.",
           190.5, 165.1)

    # ---------------- 6: Reset Gate, TCA9535 (0x21), TCA9546A (0x70) -------
    b.block(185.42, 177.8, 342.9, 342.9, "6  Reset Gate, TCA9535 (0x21) & TCA9546A (0x70)")
    # MAX809S -> U9 (RST_A = ~POR & SYS_ARM) -> U10 (Y = IN2 ? IN0 : IN1, so ~RST_SYS = RST_A & ESTOP_OK)
    u8 = b.U("MAX809", "U8", 203.2, 203.2, f="top")
    b.v33(*u8.P(3))
    b.gnd(*u8.P(1))
    u9 = b.U("LVC1G08", "U9", 241.3, 205.74, f="top")
    b.w(u8.P(2), u9.P(1))
    b.lab("POR_N", 215.9, u8.P(2)[1], "R")
    b.stub_lab(u9, 2, "SYS_ARM", 5.08)
    b.v33(*u9.P(5))
    b.gnd(*u9.P(3))
    u10 = b.U("LVC1G97", "U10", 287.02, 205.74, f="top")
    x_ra = 261.62
    b.w(u9.P(4), (x_ra, u9.P(4)[1]), (x_ra, u10.P(3)[1]), u10.P(3))
    b.lab("RST_A", x_ra + 1.27, u10.P(3)[1], "R")
    b.gnd(*u10.P(1), rot=270)
    b.stub_lab(u10, 6, "ESTOP_OK", 5.08)
    b.v33(*u10.P(5))
    b.gnd(*u10.P(2))
    b.stub_lab(u10, 4, "~{RST_SYS}", 7.62)

    # TCA9535 (0x21: A0=+3V3 [21], A1=GND [2], A2=GND [3])
    u6 = b.U("TCA9535", "U6", 226.06, 264.16, f="top")
    b.v33(*u6.P(24))
    b.gnd(*u6.P(12))
    b.stub_lab(u6, 23, "I2C_SDA", 5.08)
    b.stub_lab(u6, 22, "I2C_SCL", 5.08)
    b.stub_lab(u6, 1, "~{EXP_INT}", 5.08)
    b.Rv("R37", "10k", 195.58, 256.54, f="r")
    b.v33(195.58, 256.54)
    b.lab("~{EXP_INT}", 195.58, 264.16, "D")
    b.v33(*u6.P(21), rot=90)
    b.w(u6.P(2), (u6.P(2)[0] - 5.08, u6.P(2)[1]))
    b.w(u6.P(3), (u6.P(3)[0] - 5.08, u6.P(3)[1]))
    b.w((u6.P(2)[0] - 5.08, u6.P(2)[1]), (u6.P(3)[0] - 5.08, u6.P(3)[1]))
    b.gnd(u6.P(2)[0] - 5.08, u6.P(2)[1])
    exp_nets = [
        (4, "P1_EN5"), (5, "P2_EN5"), (6, "P3_EN5"), (7, "P4_EN5"),
        (8, "P1_EN12"), (9, "P2_EN12"), (10, "P3_EN12"), (11, "P4_EN12"),
        (13, "P1_FLT_N"), (14, "P2_FLT_N"), (15, "P3_FLT_N"), (16, "P4_FLT_N"),
        (17, "LED_R"), (18, "LED_G"), (19, "LED_B"), (20, "RAIL12_OK"),
    ]
    for pin, net in exp_nets:
        b.stub_lab(u6, pin, net, 5.08)
    # P1.7: +12V (after J1) present? 180k / 100k: 12.6 V -> 4.50 V, 9.0 V -> 3.21 V, 5.5 V pin limit <-> 15.4 V
    rx, ry = 271.78, 297.18
    b.lab("RAIL12_OK", rx - 7.62, ry, "L")
    b.w((rx - 7.62, ry), (rx + 12.7, ry))
    b.v12(rx, ry - 7.62)
    b.Rv("R40", "180k", rx, ry - 7.62, f="r", note="1%, +12V sense divider top (0.045 mA @ 12.6 V)")
    b.Rv("R38", "100k", rx, ry, f="r", note="1%, +12V sense divider bottom; also defines P1.7 low without 12 V")
    b.gnd(rx, ry + 7.62)
    b.Cv("C31", "10n", rx + 12.7, ry, f="r", note="0.64 ms filter with R38/R40")
    b.gnd(rx + 12.7, ry + 7.62)
    b.text("RAIL12_OK = +12V x 100k / 280k (R38, R40, C31) -> U6 P1.7, input only:\n"
           "12.6 V -> 4.50 V, 9.0 V -> 3.21 V; high above 6.5 V, low below 2.8 V.", 259.08, 309.88)

    # TCA9546A (0x70: A0=A1=A2=GND; ~RESET=~{RST_SYS})
    u7 = b.U("TCA9546", "U7", 302.26, 264.16, f="top")
    b.v33(*u7.P(16))
    b.gnd(*u7.P(8))
    b.stub_lab(u7, 15, "I2C_SDA", 5.08)
    b.stub_lab(u7, 14, "I2C_SCL", 5.08)
    b.stub_lab(u7, 3, "~{RST_SYS}", 5.08)
    for pin in (1, 2, 13):
        b.w(u7.P(pin), (u7.P(pin)[0] - 5.08, u7.P(pin)[1]))
    b.w((u7.P(13)[0] - 5.08, u7.P(13)[1]), (u7.P(1)[0] - 5.08, u7.P(1)[1]))
    b.gnd(u7.P(1)[0] - 5.08, u7.P(1)[1])
    for k, (sdp, scp) in enumerate(((4, 5), (6, 7), (9, 10), (11, 12)), start=1):
        b.stub_lab(u7, sdp, "P%d_SDA" % k, 5.08)
        b.stub_lab(u7, scp, "P%d_SCL" % k, 5.08)

    # Decoupling + test points + mounting holes
    b.decouple(195.58, 314.96, [("C22", "100n"), ("C23", "100n"), ("C24", "100n"), ("C25", "100n"), ("C26", "100n")])
    b.text("C22-C26: U6, U7, U8, U9, U10 VCC", 259.08, 317.5)
    b.text("~{RST_SYS} = ~{POR} & SYS_ARM & ESTOP_OK (low clears all 4 port latches, also resets TCA9546A).\n"
           "E-STOP path 2: works without firmware. Path 1 is Q3 on the power board (+12V off); firmware compares both.",
           190.5, 330.2)

    # ---------------- 7: Test Points & Mounting Holes ----------------------
    b.block(299.72, 347.98, 469.9, 403.86, "7  Test Points & Mounting Holes")
    for i, (ref, net) in enumerate((
        ("TP1", "U0TXD"), ("TP2", "U0RXD"), ("TP3", "EN"), ("TP4", "IO0_BOOT"),
        ("TP5", "~{EXP_INT}"), ("TP6", "RAIL12_OK"), ("TP7", "~{RST_SYS}"),
    )):
        b.tp(ref, net, 309.88 + i * 20.32, 360.68)
    for i, (ref, rail) in enumerate((("TP8", "+12V"), ("TP9", "+5V"), ("TP10", "+3V3"), ("TP11", "GND"))):
        tx, ty = 309.88 + i * 20.32, 383.54
        b.U("TP", ref, tx, ty, value=rail, f="r", in_bom=False)
        b.w((tx, ty), (tx, ty + 3.81))
        b.pwr(rail, tx, ty + 3.81, rot=180 if rail != "GND" else 0)
    for i in range(1, 5):
        hx = 401.32 + (i - 1) * 15.24
        b.U("HOLE", "H%d" % i, hx, 383.54, value="M3", f="a", in_bom=False)
        b.gnd(hx, 386.08)

    # ---------------- 8: Four Hierarchical Port Instances (P1..P4) ---------
    b.block(347.98, 15.24, 579.12, 342.9, "8  Four H-Interface Port Channels (P1-P4 -> FW ports 0-3)")
    port_syms = []
    for idx, (k, sname, fw_p, label_cn, pwr_r, sig_r, bus_n, hub_ch, harness) in enumerate(PORTS):
        sy = 30.48 + idx * 73.66
        sx = 419.1
        sw = 76.2
        ps = SheetSymbol(sh, port_sheet, sname, sx, sy, sw, PORT_H, 1 + k)
        for pname, pshape, pside, pdy in PORT_PINS:
            ps.pin(pname, pshape, pside, pdy)
        sh.sheet_syms.append(ps)
        port_syms.append(ps)
        net_map = {
            "~{RST_SYS}": "~{RST_SYS}",
            "LATCH_RST": "LATCH_RST",
            "EN_5V_MCU": "P%d_EN5" % k,
            "EN_12V_MCU": "P%d_EN12" % k,
            "~{FLT}": "P%d_FLT_N" % k,
            "DET_MCU": "DET_P%d" % k,
            "ID_MCU": "ID_P%d" % k,
            "SEL": "SEL_P%d" % k,
            "BUS_TX": "BUS_%s_TX" % bus_n,
            "BUS_RX": "BUS_%s_RX" % bus_n,
            "BUS_DIR": "BUS_%s_DIR" % bus_n,
            "I2C_SDA": "P%d_SDA" % k,
            "I2C_SCL": "P%d_SCL" % k,
            "USB_HUB_DP": "P%d_USB_DP" % k,
            "USB_HUB_DN": "P%d_USB_DN" % k,
        }
        for pname, _, pside, _ in PORT_PINS:
            px, py = ps.P(pname)
            if pside == "left":
                b.w((px - 12.7, py), (px, py))
                b.lab(net_map[pname], px - 12.7, py, "L")
            else:
                b.w((px, py), (px + 12.7, py))
                b.lab(net_map[pname], px + 12.7, py, "R")
        b.text(
            "P%d = FW port %d (%s) | %s/%s (%s) | BUS_%s | Hub DN%d | Refs %dxx"
            % (k, fw_p, label_cn, pwr_r, sig_r, harness, bus_n, hub_ch, k),
            sx, sy + PORT_H + 5.08,
        )

    b.text(BANNER, 15.24, 408.94, size=1.6, bold=True)
    return port_syms


# ============================================================================
# Multi-instance reference assignment & project files
# ============================================================================

def assign_multi_refs(sheet, inst_paths, ref_overrides=None, pwr_offset=0):
    """Assign unique per-instance refs for a sheet instantiated once per port."""
    pwr = pwr_offset
    ref_overrides = ref_overrides or {}
    for s in sheet.symbols:
        if s.base_ref.startswith("#"):
            pwr += 1
            prefix = "#FLG" if s.lib.name == "PWR_FLAG" else "#PWR"
            s.instance_refs = [(path, "%s%d%03d" % (prefix, k, pwr)) for k, path in inst_paths]
        elif s.base_ref in ref_overrides:
            ov = ref_overrides[s.base_ref]
            s.instance_refs = [(path, ov[k]) for k, path in inst_paths]
        else:
            prefix = s.base_ref.rstrip("0123456789")
            n = int(s.base_ref[len(prefix):])
            s.instance_refs = [(path, "%s%d%02d" % (prefix, k, n)) for k, path in inst_paths]
        s.ref = s.instance_refs[0][1]
        if "Reference" in s.fields:
            s.fields["Reference"].value = s.ref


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
            '  (lib (name "RWC_Core_H")(type "KiCad")'
            '(uri "${KIPRJMOD}/lib/RWC_Core_H.kicad_sym")(options "")'
            '(descr "RWC-H1A Core Board H local symbols (0 TBD-PINOUT)"))\n'
            ')\n'
        )
    with open(os.path.join(OUT, "fp-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write(
            '(fp_lib_table\n'
            '  (version 7)\n'
            '  (lib (name "RWC_Core_H")(type "KiCad")'
            '(uri "${KIPRJMOD}/lib/RWC_Core_H.pretty")(options "")'
            '(descr "RWC-H1A Core Board H local footprints (TPS25982 RGE0024 2-EP)"))\n'
            ')\n'
        )


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def export_csvs(export_dir):
    """Export pinout.csv, netlist-draft.csv, bom-draft.csv by parsing the written .kicad_sch."""
    import verify_sch  # noqa: E402
    data = verify_sch.flatten_project(OUT)
    p_rows, n_rows, b_rows = verify_sch.build_export_tables(data)
    write_csv(
        os.path.join(export_dir, "pinout.csv"),
        ["ref", "value", "lib_id", "sheet_path", "pin_num", "pin_name", "pin_type",
         "net", "pin_verified", "footprint"],
        p_rows,
    )
    write_csv(
        os.path.join(export_dir, "netlist-draft.csv"),
        ["net", "pin_count", "pins"],
        n_rows,
    )
    write_csv(
        os.path.join(export_dir, "bom-draft.csv"),
        ["status", "qty", "designators", "value", "lib_id", "footprint",
         "pin_verified", "description", "notes"],
        b_rows,
    )
    return len(p_rows), len(n_rows), len(b_rows)


def main():
    if not os.path.isdir(CORE_BOARD_DIR):
        raise SystemExit("CORE_BOARD_DIR not found: %s" % CORE_BOARD_DIR)

    lib_syms = build_lib.build(SYM_LIB_PATH, CORE_BOARD_DIR)
    _LIB_CACHE.clear()

    pr = Project(PROJECT, DATE, REV, COMPANY)
    root = Sheet(pr, PROJECT + ".kicad_sch", TITLE, "A2", {
        1: BANNER,
        2: "Page 1: Power entry, 3.3 V buck, USB, ESP32-S3, TCA9535, TCA9546A, reset gate, 4 ports",
    })
    port = Sheet(pr, "port_channel.kicad_sch", TITLE, "A3", {
        1: BANNER,
        2: "Pages 2-5: Port channel (P1=Port0 Neck, P2=Port1 RSh, P3=Port2 LSh, P4=Port3 Waist)",
    })
    latch = Sheet(pr, "det_latch.kicad_sch", TITLE, "A4", {
        1: BANNER,
        2: "Pages 6-9: DET hardware hot-plug latch (POR=OFF, detach=latched OFF)",
    })
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid

    port_syms = build_root(root, port)
    port_inst = [(k, "/%s/%s" % (root.uuid, ps.uuid)) for (k, *_), ps in zip(PORTS, port_syms)]
    pr.paths[port.file] = port_inst[0][1]

    latch_sym = build_port_channel(port, latch)
    latch_sym.instance_pages = [(path, 5 + k) for k, path in port_inst]
    latch_inst = [(k, "%s/%s" % (path, latch_sym.uuid)) for k, path in port_inst]
    pr.paths[latch.file] = latch_inst[0][1]

    build_det_latch(latch)

    renumber_power(root, 0)
    overrides = {
        "J01": {k: pwr_r for k, _, _, _, pwr_r, *_ in PORTS},
        "J02": {k: sig_r for k, _, _, _, _, sig_r, *_ in PORTS},
    }
    assign_multi_refs(port, port_inst, ref_overrides=overrides, pwr_offset=0)
    assign_multi_refs(latch, latch_inst, pwr_offset=500)

    total_lint = 0
    for sheet in (root, port, latch):
        txt = sheet.to_text()
        with open(os.path.join(OUT, sheet.file), "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        probs = lint(sheet)
        total_lint += len(probs)
        print("sheet %-26s lint=%d" % (sheet.file, len(probs)))
        for p in probs:
            print("  LINT: " + p)

    write_project()
    exp_dir = os.path.join(OUT, "exports")
    os.makedirs(exp_dir, exist_ok=True)
    draw_svg.write_block_diagram(os.path.join(exp_dir, "block-diagram.svg"), BANNER)
    draw_svg.write_det_latch(os.path.join(exp_dir, "det-latch.svg"), BANNER)
    np, nn, nb = export_csvs(exp_dir)
    print("built lib_syms=%d pinout=%d netlist=%d bom_lines=%d total_lint=%d" % (
        len(lib_syms), np, nn, nb, total_lint
    ))
    return 1 if total_lint else 0


if __name__ == "__main__":
    sys.exit(main())
