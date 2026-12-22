"""Generate RWC-H1A Power Board minimal KiCad 10 schematic and exports (stdlib only).

Run:
    python3 -B tools/build.py

Outputs (relative to directory containing tools/):
    lib/RWC_Power_H.kicad_sym
    sym-lib-table
    power-board.kicad_pro
    power-board.kicad_sch       page 1 (A2): full power board schematic
    exports/pinout.csv
    exports/netlist-draft.csv
    exports/bom-draft.csv
    exports/block-diagram.svg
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

# Dedicated deterministic UUID namespace (disjoint from core-board-h)
schgen.NS = uuid.UUID("4c7a91e3-6b20-58d4-9f12-3e8b5c0d7a61")

OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get(
    "CORE_BOARD_DIR",
    os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board")),
)
SYM_LIB_PATH = os.path.join(OUT, "lib", "RWC_Power_H.kicad_sym")

PROJECT = "power-board"
SYM_LIB_NAME = "RWC_Power_H"
DATE = "2026-12-22"
REV = "P-draft-0.3"
COMPANY = "RealWorldClaw"
TITLE = "RealWorldClaw RWC-H1A Power Board"
BANNER = (
    "KiCad 10.0.9 ERC PASS (0 errors, 0 warnings; 0 TBD-PINOUT) — KiCad 10+ required; "
    "Schematic only: NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize."
)

HEAD = 1.9
NOTE = 1.27

# key -> (source, sym_id, default_value, footprint, pin_verified, desc)
CATALOG = {
    "R": ("emb", "Device:R", "10k", "Resistor_SMD:R_0402_1005Metric",
          "verified-core-board-lib", "Resistor"),
    "C": ("emb", "Device:C", "100n", "Capacitor_SMD:C_0402_1005Metric",
          "verified-core-board-lib", "Capacitor"),
    "L": ("emb", "Device:L", "2.2uH", "Inductor_SMD:L_Bourns_SRP1038C_10.0x10.0mm",
          "verified-datasheet", "2.2 uH shielded power inductor, Isat=22 A, Irms=14 A (Bourns SRP1038C-2R2M)"),
    "FUSE": ("emb", "Device:Fuse", "10A", "Fuse:Fuse_2920_7451Metric",
             "verified-core-board-lib", "Fuse (verify interrupt capacity & holder)"),
    "TP": ("emb", "Connector:TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm",
           "verified-core-board-lib", "Test pad"),
    "HOLE": ("emb", "Mechanical:MountingHole_Pad", "M3", "MountingHole:MountingHole_3.2mm_M3_Pad_Via",
             "verified-core-board-lib", "M3 mounting hole (F16s M3x8+6 standoff on waist seat)"),
    "SMF5V": ("emb", "Diode:SMF5V0A", "SMF5.0A", "Diode_SMD:D_SOD-123F",
              "verified-core-board-lib", "5 V TVS diode"),
    "ESD5Z": ("emb", "Diode:ESD5Zxx", "ESD5Z6.0T1G", "Diode_SMD:D_SOD-523",
              "verified-core-board-lib", "Unidirectional 6 V ESD diode (1=K, 2=A)"),
    "2N7002": ("emb", "Transistor_FET:2N7002", "2N7002", "Package_TO_SOT_SMD:SOT-23",
               "verified-core-board-lib", "N-channel MOSFET, 60 V (verify VGS(th) at 3.3 V; BSS138 alt)"),
    "INA219": ("emb", "Sensor_Energy:INA219AxDCN", "INA219AIDCNR", "Package_TO_SOT_SMD:SOT-23-8",
               "verified-core-board-lib", "High-side I2C current/voltage monitor, 0-26 V, addr 0x45"),
    # Project-local symbols (lib/RWC_Power_H.kicad_sym) — 0 TBD-PINOUT
    "SMF15": ("loc", "SMF15A", "SMF15A", "Diode_SMD:D_SOD-123F",
              "verified-datasheet", "15 V unidirectional TVS diode (VRWM=15 V, VC=24.4 V, Vishay Doc 85881)"),
    "DSCH": ("loc", "SS54", "SS54", "Diode_SMD:D_SMC",
             "verified-datasheet", "40 V 5 A Schottky rectifier (1=K, 2=A), DO-214AB SMC (Vishay Doc 88885)"),
    "DZ12": ("loc", "BZT52C12", "BZT52C12", "Diode_SMD:D_SOD-123",
             "verified-datasheet", "12 V 500 mW Zener gate-clamp diode (1=K, 2=A), SOD-123 (Vishay Doc 85760)"),
    "DSW": ("loc", "1N4148W", "1N4148W", "Diode_SMD:D_SOD-123",
            "verified-datasheet", "75 V 150 mA silicon switching diode (1=K, 2=A), SOD-123"),
    "NPN": ("loc", "MMBT3904", "MMBT3904", "Package_TO_SOT_SMD:SOT-23",
            "verified-datasheet", "NPN transistor 40 V 200 mA (1=B, 2=E, 3=C), SOT-23"),
    "PMOS": ("loc", "SQJ409EP", "SQJ409EP", "Package_SO:PowerPAK_SO-8L_Single",
             "verified-datasheet", "P-ch MOSFET -40 V, -60 A, +-20 V VGS, 7.0 mohm @ -10 V (Vishay Doc 77707)"),
    "BUCK5": ("loc", "TPS568230RJER", "TPS568230RJER",
              "Package_DFN_QFN:Texas_RJE0020A_VQFN-20-1EP_3x3mm_P0.45mm_EP0.675x0.76mm",
              "verified-datasheet", "4.5-18 V 8 A synchronous D-CAP3 buck converter, VQFN-20-1EP (TI SLVSEY5C)"),
    "J02": ("loc", "Conn_01x02", "Conn_01x02", "Connector_AMASS:AMASS_XT30U-M_1x02_P5.0mm_Vertical",
            "generic-connector-draft", "2-pin power/switch connector (XT60/XT30/XH2.54 per instance)"),
    "J03M": ("loc", "Conn_01x03_MountingPin", "GH1.25-3P",
             "Connector_JST:JST_GH_BM03B-GHS-TBT_1x03-1MP_P1.25mm_Vertical",
             "generic-connector-draft", "3-pin JST GH 1.25 mm header with MP tabs (W07b, draft pin order)"),
    "J04": ("loc", "Conn_01x04", "PH2.0-4P", "Connector_JST:JST_PH_B4B-PH-K_1x04_P2.00mm_Vertical",
            "generic-connector-draft", "4-pin JST PH 2.0 mm power-button header (draft pin order)"),
    "J04X": ("loc", "Conn_01x04", "XH2.54-4P", "Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical",
             "generic-connector-draft", "4-pin JST XH 2.5 mm E-STOP header, two NC contacts (W03, draft pin order)"),
    "J04M": ("loc", "Conn_01x04_MountingPin", "GH1.25-4P",
             "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
             "generic-connector-draft", "4-pin JST GH 1.25 mm header with MP tabs (W07, draft pin order)"),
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
        if name in ("VBAT_PRE", "+12V_SW", "+5V_PI", "+5V_CORE"):
            _LIB_CACHE[k] = load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, name)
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

    def Ch(self, ref, val, xl, y, f="a", note=None, fp=None):
        return self._add("C", ref, xl + 3.81, y, 90, value=val, footprint=fp, note=note, f=f)

    def Dv(self, key, ref, x, ytop, f="r", value=None, note=None):
        """Diode vertical: pin 1 (K/A1) at (x, ytop), pin 2 at (x, ytop+7.62)."""
        return self._add(key, ref, x, ytop + 3.81, 270, value=value, note=note, f=f)

    def Dh(self, key, ref, xl, y, f="a", value=None, note=None):
        """Diode horizontal: pin 2 (A) at (xl, y), pin 1 (K) at (xl+7.62, y)."""
        return self._add(key, ref, xl + 3.81, y, 180, value=value, note=note, f=f)

    def U(self, key, ref, x, y, rot=0, mirror=None, value=None, f="top", note=None,
          in_bom=True, on_board=True, dnp=False, fp=None):
        return self._add(key, ref, x, y, rot, mirror, value=value, footprint=fp, note=note,
                         f=f, in_bom=in_bom, on_board=on_board, dnp=dnp)

    def nc(self, sym, pin):
        self.s.nc_pin(sym, pin)

    def pwr(self, name, x, y, rot=0, show=True):
        return self.s.power(get_power(name), x, y, rot, show)

    def gnd(self, x, y, rot=0):
        return self.pwr("GND", x, y, rot)

    def v33(self, x, y, rot=0):
        return self.pwr("+3V3", x, y, rot)

    def vpre(self, x, y, rot=0):
        return self.pwr("VBAT_PRE", x, y, rot)

    def v12sw(self, x, y, rot=0):
        return self.pwr("+12V_SW", x, y, rot)

    def v5pi(self, x, y, rot=0):
        return self.pwr("+5V_PI", x, y, rot)

    def v5core(self, x, y, rot=0):
        return self.pwr("+5V_CORE", x, y, rot)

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
        d = {(1, 0): "R", (-1, 0): "L", (0, -1): "U", (0, 1): "D"}[(dx, dy)]
        self.lab(name, ex, ey, d)
        return (ex, ey)

    def stub_lab_at(self, name, x, y, d, length=5.08):
        ex = x + (length if d == "R" else -length)
        self.w((x, y), (ex, y))
        self.lab(name, ex, y, d)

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


def _build_buck(b, x0, y0, title, uref, uval, lref, lval, dref, fref, fval, ffp, jref, jval, jnote,
                out_rail, out_net, pfx, rrefs, crefs):
    """Place one independent TI TPS568230RJER 5 V / 8 A D-CAP3 buck stage inside [x0, x0+248.92] x [y0, y0+152.4]."""
    b.block(x0, y0, x0 + 248.92, y0 + 152.4, title)
    r_ut, r_ub, r_mh, r_ml, r_ft, r_fb, r_pg = rrefs
    c_i1, c_i2, c_vcc, c_bt, c_o1, c_o2, c_o3 = crefs

    ux, uy = x0 + 114.3, y0 + 54.61
    u = b.U("BUCK5", uref, ux, uy, value=uval, f="top")

    # Input feed (VBAT_5V_IN) -> VIN pins (2, 3, 4, 5) + ceramic bypass
    x_vin_bus = u.P(2)[0] - 7.62
    for pin in (2, 3, 4, 5):
        b.w(u.P(pin), (x_vin_bus, u.P(pin)[1]))
    b.w((x_vin_bus, u.P(2)[1]), (x_vin_bus, u.P(5)[1]))
    y_in = u.P(2)[1]
    b.lab("VBAT_5V_IN", x0 + 22.86, y_in, "L")
    b.w((x0 + 22.86, y_in), (x_vin_bus, y_in))
    b.Cv(c_i1, "22u", x0 + 40.64, y_in, f="r", fp="Capacitor_SMD:C_1206_3216Metric", note="25 V X7R ceramic")
    b.gnd(x0 + 40.64, y_in + 7.62)
    b.Cv(c_i2, "100n", x0 + 58.42, y_in, f="r")
    b.gnd(x0 + 58.42, y_in + 7.62)

    # Control stubs: EN(12), MODE(15), FB(14); SS(11) left NC for 1.3 ms internal soft-start
    b.stub_lab(u, 12, pfx + "_EN", 7.62)
    b.stub_lab(u, 15, pfx + "_MODE", 7.62)
    b.stub_lab(u, 14, pfx + "_FB", 7.62)
    b.nc(u, 11)

    # EN UVLO divider (SLVSEY5C: VENH=1.31 V, VENL=1.11 V; 100k/15k 1% -> VSTART~10.04 V, VSTOP~8.51 V)
    b.Rv(r_ut, "100k", x0 + 27.94, y0 + 83.82, f="r",
         note="1% UVLO per SLVSEY5C: VSTART~10.04 V, VSTOP~8.51 V (1.53 V hyst)")
    b.lab("VBAT_5V_IN", x0 + 27.94, y0 + 83.82, "U")
    b.Rv(r_ub, "15k", x0 + 27.94, y0 + 91.44, f="r", note="1% UVLO bottom")
    b.gnd(x0 + 27.94, y0 + 99.06)
    b.lab(pfx + "_EN", x0 + 27.94, y0 + 91.44, "L")

    # MODE divider (SLVSEY5C Table: 75k / 51k 1% between VCC & AGND -> 600 kHz FCCM)
    b.Rv(r_mh, "75k", x0 + 60.96, y0 + 83.82, f="r",
         note="1% per SLVSEY5C MODE table: 75k/51k -> 600 kHz FCCM")
    b.lab(pfx + "_VCC", x0 + 60.96, y0 + 83.82, "U")
    b.Rv(r_ml, "51k", x0 + 60.96, y0 + 91.44, f="r", note="1% MODE bottom")
    b.gnd(x0 + 60.96, y0 + 99.06)
    b.lab(pfx + "_MODE", x0 + 60.96, y0 + 91.44, "L")

    # Internal 5 V LDO VCC bypass cap (1 uF ceramic to GND)
    b.Cv(c_vcc, "1u", x0 + 86.36, y0 + 91.44, f="r", note="Internal 5 V VCC LDO bypass per SLVSEY5C")
    b.lab(pfx + "_VCC", x0 + 86.36, y0 + 91.44, "U")
    b.gnd(x0 + 86.36, y0 + 99.06)

    # FB divider (SLVSEY5C: VFB=0.600 V; 220k / 30k 1% -> 5.00 V, within SMF5.0A VRWM=5.0 V)
    b.Rv(r_ft, "220k", x0 + 111.76, y0 + 99.06, f="r",
         note="1% per SLVSEY5C: VOUT = 0.6 V * (1 + 220k/30k) = 5.00 V")
    b.pwr(out_rail, x0 + 111.76, y0 + 99.06)
    b.Rv(r_fb, "30k", x0 + 111.76, y0 + 106.68, f="r", note="1% FB bottom")
    b.gnd(x0 + 111.76, y0 + 114.3)
    b.lab(pfx + "_FB", x0 + 111.76, y0 + 106.68, "L")

    # GND / AGND / PAD pins (7, 8, 13, 18, 21) -> GND
    y_gnd = u.P(7)[1] + 2.54
    for pin in (7, 8, 13, 18, 21):
        b.w(u.P(pin), (u.P(pin)[0], y_gnd))
    b.w((u.P(7)[0], y_gnd), (u.P(21)[0], y_gnd))
    b.gnd(u.P(7)[0], y_gnd)

    # SW pins (6, 19, 20) -> 2.2 uH Inductor -> out_rail; BST(1) -> 100n -> SW; VCC(17), PGOOD(9), NC(10, 16)
    x_sw_bus = u.P(6)[0] + 7.62
    for pin in (6, 19, 20):
        b.w(u.P(pin), (x_sw_bus, u.P(pin)[1]))
    b.w((x_sw_bus, u.P(6)[1]), (x_sw_bus, u.P(20)[1]))
    y_sw = u.P(6)[1]
    b.w((x_sw_bus, y_sw), (x0 + 144.78, y_sw))
    b.lab(pfx + "_SW", x0 + 139.7, y_sw, "U")
    ind = b.U("L", lref, x0 + 148.59, y_sw, 90, value=lval, f="a",
              note="Bourns SRP1038C-2R2M (2.2 uH, Isat=22 A, Irms=14 A)")
    b.w(ind.P(2), (x0 + 210.82, y_sw))
    b.stub_lab(u, 1, pfx + "_BOOT", 7.62)
    b.stub_lab(u, 17, pfx + "_VCC", 7.62)
    b.stub_lab(u, 9, pfx + "_PG", 7.62)
    b.nc(u, 10)
    b.nc(u, 16)

    b.Ch(c_bt, "100n", x0 + 149.86, y0 + 101.6, f="a")
    b.lab(pfx + "_BOOT", x0 + 149.86, y0 + 101.6, "L")
    b.lab(pfx + "_SW", x0 + 157.48, y0 + 101.6, "R")

    # PGOOD open-collector pull-up
    b.Rv(r_pg, "100k", x0 + 185.42, y0 + 99.06, f="r")
    b.pwr(out_rail, x0 + 185.42, y0 + 99.06)
    b.lab(pfx + "_PG", x0 + 185.42, y0 + 106.68, "D")

    # Output caps + TVS + PWR_FLAG + branch fuse + XT30
    b.Cv(c_o1, "100u", x0 + 162.56, y_sw, f="r", fp="Capacitor_SMD:CP_Elec_6.3x7.7",
         note="Low-ESR polymer/electrolytic")
    b.gnd(x0 + 162.56, y_sw + 7.62)
    b.Cv(c_o2, "22u", x0 + 177.8, y_sw, f="r", fp="Capacitor_SMD:C_1206_3216Metric")
    b.gnd(x0 + 177.8, y_sw + 7.62)
    b.Cv(c_o3, "100n", x0 + 190.5, y_sw, f="r")
    b.gnd(x0 + 190.5, y_sw + 7.62)
    b.Dv("SMF5V", dref, x0 + 203.2, y_sw, f="r")
    b.gnd(x0 + 203.2, y_sw + 7.62)
    b.pwr(out_rail, x0 + 210.82, y_sw, rot=270)
    b.flag(x0 + 208.28, y_sw)

    # Branch fuse + XT30 output connector
    y_out = y0 + 127.0
    b.pwr(out_rail, x0 + 190.5, y_out, rot=90)
    b.w((x0 + 190.5, y_out), (x0 + 198.12, y_out))
    fu = b.U("FUSE", fref, x0 + 201.93, y_out, 90, value=fval, f="a", fp=ffp)
    b.w(fu.P(2), (x0 + 218.44, y_out))
    b.lab(out_net, x0 + 218.44, y_out, "R")
    conn = b.U("J02", jref, x0 + 236.22, y_out, value=jval, f="a", note=jnote)
    b.stub_lab(conn, 1, out_net, 5.08)
    b.gnd(*conn.P(2))


def build_root(sh):
    b = SB(sh)

    # ---------------- 1: Battery Input (W01), Charger (W02), Rev-Pol Q1 ----
    b.block(15.24, 15.24, 309.88, 134.62, "1  Battery Input (W01 XT60), Charger (W02) & Reverse-Polarity Q1 (SQJ409EP)")
    j1 = b.U("J02", "J1", 30.48, 43.18, mirror="y", value="XT60_BAT_IN", f="a",
             fp="Connector_AMASS:AMASS_XT60-M_1x02_P7.20mm_Vertical",
             note="W01: 3S3P 18650 (9.0-12.6 V, 83.25 Wh, >=10C, 25-30 A BMS)")
    y_bat = j1.P(1)[1]
    b.w(j1.P(1), (45.72, y_bat))
    b.lab("BAT_IN", 43.18, y_bat, "U")
    f1 = b.U("FUSE", "F1", 49.53, y_bat, 90, value="30A", f="a",
             fp="Fuse:Fuseholder_Blade_Mini_Keystone_3568",
             note="Matches XT60/XT30 30 A & BMS 25-30 A rating (4x 8.04 A eFuse sum = 32.2 A)")
    b.w(f1.P(2), (83.82, y_bat))
    b.lab("VBAT_FUSED", 68.58, y_bat, "U")
    b.gnd(*j1.P(2))
    b.flag(j1.P(2)[0] + 5.08, j1.P(2)[1])
    b.w(j1.P(2), (j1.P(2)[0] + 5.08, j1.P(2)[1]))

    # Q1: Reverse-polarity SQJ409EP mirrored so D(5) faces left (VBAT_FUSED), S(1,2,3) face right (VBAT_RAW)
    q1 = b.U("PMOS", "Q1", 96.52, y_bat, mirror="y", f="top",
             note="Rev-polarity protection: D(5)=VBAT_FUSED, S(1..3)=VBAT_RAW (body diode D->S)")
    b.w((83.82, y_bat), q1.P(5))
    x_q1s = q1.P(1)[0] + 2.54
    for sp in (1, 2, 3):
        b.w(q1.P(sp), (x_q1s, q1.P(sp)[1]))
    b.w((x_q1s, q1.P(1)[1]), (x_q1s, q1.P(3)[1]))
    b.w((x_q1s, y_bat), (154.94, y_bat))
    b.lab("VBAT_RAW", 121.92, y_bat, "U")
    # Q1 gate pull-down (100k -> ~0.126 mA standby) + 12 V Zener G-S clamp (K=VBAT_RAW, A=Q1_G)
    b.w(q1.P(4), (q1.P(4)[0], q1.P(4)[1] + 5.08))
    b.lab("Q1_G", q1.P(4)[0], q1.P(4)[1] + 5.08, "L")
    b.Rv("R2", "100k", 96.52, 60.96, f="l", note="~0.126 mA standby at 12.6 V")
    b.lab("Q1_G", 96.52, 60.96, "U")
    b.gnd(96.52, 68.58)
    b.Dv("DZ12", "D10", 111.76, y_bat, f="r", note="Clamp |VGS| <= 12 V (SQJ409EP max +-20 V)")
    b.lab("Q1_G", 111.76, y_bat + 7.62, "D")

    # D1 TVS + C1/C2 bulk on VBAT_RAW
    b.Dv("SMF15", "D1", 129.54, y_bat, f="r")
    b.gnd(129.54, y_bat + 7.62)
    b.Cv("C1", "470u", 142.24, y_bat, f="r", fp="Capacitor_SMD:CP_Elec_10x10", note="25 V electrolytic bulk")
    b.gnd(142.24, y_bat + 7.62)
    b.Cv("C2", "100n", 152.4, y_bat, f="r")
    b.gnd(152.4, y_bat + 7.62)

    # J2: Charger input (W02, XH2.54-2P) -> F2 3 A -> D2 SS54 Schottky -> VBAT_FUSED (common-port BMS)
    j2 = b.U("J02", "J2", 30.48, 86.36, mirror="y", value="XH2.54-2P_CHG", f="a",
             fp="Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical",
             note="W02: DC5521 12.6 V 2 A charger (assumes common-port BMS; charges when Q2 OFF)")
    y_chg = j2.P(1)[1]
    b.w(j2.P(1), (45.72, y_chg))
    b.lab("CHG_IN", 43.18, y_chg, "U")
    f2 = b.U("FUSE", "F2", 49.53, y_chg, 90, value="3A", f="a", fp="Fuse:Fuse_1206_3216Metric")
    b.w(f2.P(2), (63.5, y_chg))
    b.Dh("DSCH", "D2", 63.5, y_chg, f="a", note="SS54 blocks battery back-feed to DC5521 (~0.4 V drop)")
    b.w((71.12, y_chg), (81.28, y_chg))
    b.lab("VBAT_FUSED", 81.28, y_chg, "R")
    b.gnd(*j2.P(2))

    # Q2: Main high-side power switch SQJ409EP (S=VBAT_RAW, D=VBAT_PRE_IN) controlled by J4 (W04)
    q2 = b.U("PMOS", "Q2", 180.34, y_bat, f="top",
             note="Main power switch: S(1..3)=VBAT_RAW, D(5)=VBAT_PRE_IN (body diode blocks when OFF)")
    x_q2s = q2.P(1)[0] - 2.54
    for sp in (1, 2, 3):
        b.w((x_q2s, q2.P(sp)[1]), q2.P(sp))
    b.w((x_q2s, q2.P(1)[1]), (x_q2s, q2.P(3)[1]))
    b.w((154.94, y_bat), (x_q2s, y_bat))
    b.w(q2.P(5), (205.74, y_bat))
    b.lab("VBAT_PRE_IN", 205.74, y_bat, "R")
    b.stub_lab(q2, 4, "PWR_GATE", 5.08)
    b.Rv("R3", "100k", 162.56, y_bat, f="r")
    b.lab("PWR_GATE", 162.56, y_bat + 7.62, "D")
    b.Dv("DZ12", "D11", 198.12, 60.96, f="r", note="Clamp Q2 |VGS| <= 12 V (SQJ409EP max +-20 V)")
    b.lab("VBAT_RAW", 198.12, 60.96, "U")
    b.lab("PWR_GATE", 198.12, 68.58, "D")

    # J4: Illuminated 16 mm latching power button (W04, PH2.0-4P)
    j4 = b.U("J04", "J4", 160.02, 88.9, mirror="y", value="PH2.0-4P_PWRBTN", f="a",
             note="W04: 16 mm latching switch (1:SW_N 2:GND 3:LED_A 4:LED_K/GND)")
    b.stub_lab(j4, 1, "PWR_SW_N", 5.08)
    b.gnd(*j4.P(2))
    b.stub_lab(j4, 3, "PWR_LED_A", 5.08)
    b.gnd(*j4.P(4))
    b.Rh("R13", "100", 190.5, 81.28, f="a")
    b.lab("PWR_SW_N", 190.5, 81.28, "L")
    b.lab("PWR_GATE", 198.12, 81.28, "R")
    b.Rv("R12", "1k", 215.9, 86.36, f="r", note="~3 mA power button LED from +5V_CORE")
    b.v5core(215.9, 86.36)
    b.lab("PWR_LED_A", 215.9, 93.98, "D")

    # Main shunt R1 (2 mohm) -> VBAT_PRE + U1 INA219 (0x45)
    y_sh = 41.91
    b.lab("VBAT_PRE_IN", 226.06, y_sh, "L")
    b.w((226.06, y_sh), (241.3, y_sh))
    b.Rh("R1", "2m", 241.3, y_sh, f="a", fp="Resistor_SMD:R_2512_6332Metric",
         note="1% >=2 W Kelvin shunt (60 mV @ 30 A, 0.45 W @ 15 A, 1.8 W @ 30 A)")
    b.w((248.92, y_sh), (271.78, y_sh))
    b.vpre(271.78, y_sh, rot=270)
    b.flag(266.7, y_sh)

    u1 = b.U("INA219", "U1", 264.16, 86.36, f="top",
             note="Total bus monitor addr 0x45 (A0=A1=+3V3)")
    b.stub_lab(u1, 1, "VBAT_PRE_IN", 5.08)
    b.w(u1.P(2), (u1.P(2)[0] - 5.08, u1.P(2)[1]))
    b.vpre(u1.P(2)[0] - 5.08, u1.P(2)[1], rot=90)
    b.v33(*u1.P(4))
    b.gnd(*u1.P(3))
    b.stub_lab(u1, 5, "I2C_SCL", 7.62)
    b.stub_lab(u1, 6, "I2C_SDA", 7.62)
    b.w(u1.P(7), (u1.P(7)[0] + 5.08, u1.P(7)[1]), (u1.P(8)[0] + 5.08, u1.P(8)[1]), u1.P(8))
    b.v33(u1.P(8)[0] + 5.08, u1.P(8)[1], rot=270)
    b.Cv("C5", "100n", 241.3, 106.68, f="r", note="U1 VS decoupling")
    b.v33(241.3, 106.68)
    b.gnd(241.3, 114.3)
    b.Ch("C6", "100n", 264.16, 111.76, f="b", note="Differential filter across R1 shunt")
    b.lab("VBAT_PRE_IN", 264.16, 111.76, "L")
    b.vpre(271.78, 111.76, rot=270)

    b.text("F1=30 A / J1=XT60 (3S3P 18650 83.25 Wh). Q1/Q2/Q3=SQJ409EP (-40 V, +-20 V VGS, 7 mohm).\n"
           "U1 INA219 addr 0x45 avoids Core Board H 0x21 (TCA9535) & 0x70 (TCA9546A).",
           20.32, 121.92)

    # ---------------- 2: E-STOP Contact 1 -> Q3, Contact 2 -> ESTOP_OK, W05 -
    b.block(15.24, 142.24, 309.88, 281.94,
            "2  E-STOP: Contact 1 -> Q3 Cutoff (VBAT_PRE -> +12V_SW), Contact 2 -> ESTOP_OK Sense, & W05 (J5)")
    y_es = 175.26
    b.vpre(30.48, y_es, rot=90)
    q3 = b.U("PMOS", "Q3", 81.28, y_es, f="top",
             note="E-STOP high-side cutoff: S(1..3)=VBAT_PRE, D(5)=+12V_SW (single FET, NOT PL d / SIL 2)")
    x_q3s = q3.P(1)[0] - 2.54
    for sp in (1, 2, 3):
        b.w((x_q3s, q3.P(sp)[1]), q3.P(sp))
    b.w((x_q3s, q3.P(1)[1]), (x_q3s, q3.P(3)[1]))
    b.w((30.48, y_es), (x_q3s, y_es))
    b.w(q3.P(5), (177.8, y_es))
    b.v12sw(177.8, y_es, rot=270)
    b.flag(172.72, y_es)
    b.stub_lab(q3, 4, "ES_GATE", 5.08)

    # ES_PULL follows contact 1: R4 pulls it up, C7 filters contact bounce. Q6/D16 switch Q3 off quickly, R33 lets it
    # on slowly (no inrush into C3, see q3_switching.py). R4 must stay weak against R32: with J3.1 shorted to J3.4 and
    # the button pressed, ES_DIV then stays below the 2N7002 minimum threshold and ESTOP_OK still goes low.
    b.Rv("R4", "8.2k", 43.18, y_es, f="r", fp="Resistor_SMD:R_0805_2012Metric",
         note="0805, contact 1 current 1.5 mA @ 12.6 V, 1.1 mA @ 9.0 V (with R5): low-level (gold) contact needed")
    b.lab("ES_PULL", 43.18, y_es + 7.62, "D")
    b.Dv("DZ12", "D3", 58.42, y_es, f="r", note="Clamp Q3 |VGS| <= 12 V (SQJ409EP max +-20 V)")
    b.lab("ES_GATE", 58.42, y_es + 7.62, "D")
    b.Cv("C7", "10n", 99.06, 195.58, f="r", note="Contact bounce filter, 0.08 ms with R4")
    b.vpre(99.06, 195.58)
    b.lab("ES_PULL", 99.06, 203.2, "D")
    q6 = b.U("NPN", "Q6", 142.24, 203.2, f="r", note="Fast Q3 turn-off when contact 1 opens")
    b.stub_lab(q6, 1, "ES_PULL", 5.08)
    b.vpre(*q6.P(3))
    b.stub_lab(q6, 2, "ES_BOOST", 5.08)
    b.Dh("DSW", "D16", 114.3, 214.63, f="a", note="Protects the Q6 base-emitter junction (reverse limit ~6 V)")
    b.stub_lab_at("ES_BOOST", 114.3, 214.63, "L")
    b.stub_lab_at("ES_GATE", 121.92, 214.63, "R")
    b.Rh("R33", "330k", 114.3, 224.79, f="a", note="Slow Q3 turn-on: about 21 A peak into C3 instead of 142 A")
    b.stub_lab_at("ES_PULL", 114.3, 224.79, "L")
    b.stub_lab_at("ES_GATE", 121.92, 224.79, "R")

    # J3: 22 mm E-STOP button, two separate NC contacts (W03, XH2.54-4P). Contact 1 (pins 1-2):
    # J3.1 -> D14 SMF15A -> R5 100 -> ES_PULL -> R33 -> ES_GATE, i.e. it holds Q3 on without any logic in between.
    j3 = b.U("J04X", "J3", 30.48, 214.63, mirror="y", value="XH2.54-4P_ESTOP", f="a",
             note="W03: 22 mm E-STOP, 2 NC contacts (1-2: holds Q3 on; 3-4: ESTOP_OK sense); "
                  "open/unplugged = pressed on both")
    y_c1 = j3.P(1)[1]
    b.w(j3.P(1), (76.2, y_c1))
    b.lab("ESTOP_SW_N", 40.64, y_c1, "R")
    b.gnd(*j3.P(2), rot=90)
    b.stub_lab(j3, 3, "ES2_FEED", 7.62)
    b.stub_lab(j3, 4, "ES2_LINE", 7.62)
    b.Dv("SMF15", "D14", 63.5, y_c1, f="r", note="ESD protection on 260 mm W03 cable (contact 1)")
    b.gnd(63.5, y_c1 + 7.62)
    b.Rh("R5", "100", 76.2, y_c1, f="a")
    b.lab("ES_PULL", 83.82, y_c1, "R")

    # +12V_SW clamp / freewheel / bleed / bulk / F4 30 A / J5 XT30 (W05)
    b.Dv("SMF15", "D4", 104.14, y_es, f="r", note="Inductive turn-off clamp on +12V_SW")
    b.gnd(104.14, y_es + 7.62)
    b.Dv("DSCH", "D5", 119.38, y_es, f="r", note="SS54 freewheel clamping negative undershoot (K=+12V_SW)")
    b.gnd(119.38, y_es + 7.62)
    b.Rv("R6", "1k", 134.62, y_es, f="r", fp="Resistor_SMD:R_1206_3216Metric",
         note="1206 >=0.5 W bleed resistor to discharge +12V_SW on E-STOP (0.16 W @ 12.6 V)")
    b.gnd(134.62, y_es + 7.62)
    b.Cv("C3", "470u", 149.86, y_es, f="r", fp="Capacitor_SMD:CP_Elec_10x10", note="25 V bulk")
    b.gnd(149.86, y_es + 7.62)
    b.Cv("C4", "100n", 162.56, y_es, f="r")
    b.gnd(162.56, y_es + 7.62)

    b.v12sw(208.28, y_es, rot=90)
    b.w((208.28, y_es), (218.44, y_es))
    f4 = b.U("FUSE", "F4", 222.25, y_es, 90, value="30A", f="a",
             fp="Fuse:Fuseholder_Blade_Mini_Keystone_3568",
             note="Matches W05 XT30 30 A rating (4x 8.04 A eFuse sum = 32.2 A)")
    b.w(f4.P(2), (241.3, y_es))
    b.lab("V12_OUT", 241.3, y_es, "R")
    j5 = b.U("J02", "J5", 279.4, y_es, value="XT30_12V_OUT", f="a",
             note="W05 -> Core Board H J1 (1:+12V_SW 2:GND); KEY/COLOR vs J6/J8 5 V XT30!")
    b.stub_lab(j5, 1, "V12_OUT", 5.08)
    b.gnd(*j5.P(2))

    # Contact 2 (J3 pins 3-4): VBAT_PRE -> R31 -> ES2_FEED -> contact -> ES2_LINE -> R32/D15 to GND,
    # then R7/R8/C24 -> ES_DIV. High = contact closed; open wire, short to GND or no supply = low.
    y_c2 = 238.76
    b.vpre(30.48, y_c2, rot=90)
    b.Rh("R31", "560", 30.48, y_c2, f="a", fp="Resistor_SMD:R_2010_5025Metric",
         note="2010 >=0.75 W, limits a short of the contact-2 wires to GND to 22.5 mA (0.28 W @ 12.6 V)")
    b.lab("ES2_FEED", 38.1, y_c2, "R")
    b.lab("ES2_LINE", 60.96, y_c2, "L")
    b.w((60.96, y_c2), (95.25, y_c2))
    b.Dv("SMF15", "D15", 66.04, y_c2, f="r", note="ESD protection on 260 mm W03 cable (contact 2)")
    b.gnd(66.04, y_c2 + 7.62)
    b.Rv("R32", "470", 82.55, y_c2, f="r", fp="Resistor_SMD:R_1206_3216Metric",
         note="1206 >=0.25 W, contact 2 current 12.3 mA @ 12.6 V, 8.8 mA @ 9.0 V (with R31)")
    b.gnd(82.55, y_c2 + 7.62)
    b.Rh("R7", "10k", 95.25, y_c2, f="a", note="ES2_LINE 5.74/4.10 V @ 12.6/9.0 V -> ES_DIV 5.21/3.72 V")
    b.w((102.87, y_c2), (124.46, y_c2))
    b.Rv("R8", "100k", 107.95, y_c2, f="r", note="Pulls ES_DIV low when contact 2 or its wires are open")
    b.gnd(107.95, y_c2 + 7.62)
    b.Cv("C24", "10n", 121.92, y_c2, f="r", note="ES_DIV filter, 0.09 ms with R7/R8")
    b.gnd(121.92, y_c2 + 7.62)
    b.lab("ES_DIV", 124.46, y_c2, "R")

    # 3.3 V ESTOP_OK level shifter (Q4/Q5 2N7002, non-inverting, pull-ups on +3V3 from Core Board H)
    q4 = b.U("2N7002", "Q4", 160.02, 226.06, f="r")
    b.stub_lab(q4, 1, "ES_DIV", 5.08)
    b.gnd(*q4.P(2))
    b.stub_lab(q4, 3, "ES_INV_N", 5.08)
    b.Rv("R9", "10k", 177.8, 213.36, f="r")
    b.v33(177.8, 213.36)
    b.lab("ES_INV_N", 177.8, 220.98, "D")

    q5 = b.U("2N7002", "Q5", 205.74, 226.06, f="r")
    b.stub_lab(q5, 1, "ES_INV_N", 5.08)
    b.gnd(*q5.P(2))
    b.stub_lab(q5, 3, "ESTOP_OK_INT", 5.08)
    b.Rv("R10", "10k", 223.52, 213.36, f="r", note="High = ~3.0 V at Core Board H GPIO42 (1k series, 100k PD)")
    b.v33(223.52, 213.36)
    b.lab("ESTOP_OK_INT", 223.52, 220.98, "D")

    b.Rh("R11", "100", 248.92, 218.44, f="a")
    b.lab("ESTOP_OK_INT", 248.92, 218.44, "L")
    b.w((256.54, 218.44), (269.24, 218.44))
    b.lab("ESTOP_OK", 269.24, 218.44, "R")
    b.Dv("ESD5Z", "D6", 261.62, 218.44, f="r")
    b.gnd(261.62, 226.06)

    # Pre-E-STOP VBAT_IN fuse F3 (0.2 A)
    b.vpre(208.28, 246.38, rot=90)
    b.w((208.28, 246.38), (218.44, 246.38))
    f3 = b.U("FUSE", "F3", 222.25, 246.38, 90, value="0.2A", f="a",
             fp="Fuse:Fuse_1206_3216Metric",
             note="Protects 28 AWG W07b while keeping VBAT_IN alive during E-STOP (<0.01% error)")
    b.w(f3.P(2), (241.3, 246.38))
    b.lab("VBAT_IN", 241.3, 246.38, "R")

    b.text("CONTACT 1 (J3.1-2) closed holds Q3 on; open or unplugged cuts +12V_SW without any logic or firmware (Q6/D16: fast off, R33: slow on).\n"
           "CONTACT 2 (J3.3-4) closed gives ESTOP_OK = high (~3.0 V, released) to Core Board H J7.1 / GPIO42; Core Board H\n"
           "resets all port latches in hardware while ESTOP_OK is low. Low = pressed, W03/W07b/W07 open, contact-2 wires\n"
           "shorted to GND or to contact 1 (button released), or +3V3 missing. Firmware must compare both paths.\n"
           "J3.1 shorted to J3.4: Q3 stays on when pressed, but R4 >> R32 keeps ES_DIV < 1 V, so ESTOP_OK is still low.\n"
           "VBAT_IN taps VBAT_PRE (upstream of Q3) via F3 so Core Board H ADC does not read 0 V on E-STOP.",
           20.32, 260.35)

    # ---------------- 3: Core Board H Interconnects & Optional Fan ---------
    b.block(15.24, 289.56, 309.88, 398.78, "3  Core Board H Signal Headers (W07, W07b), Opt Fan (J10) & TPs")
    # J7: W07 I2C -> Core Board H J2 (1:+3V3, 2:I2C_SDA, 3:I2C_SCL, 4:GND, MP:GND)
    j7 = b.U("J04M", "J7", 35.56, 317.5, mirror="y", value="GH1.25-4P_W07", f="a",
             note="W07 -> Core Board H J2 (1:+3V3 2:I2C_SDA 3:I2C_SCL 4:GND); no extra I2C pull-ups")
    b.w(j7.P(1), (j7.P(1)[0] + 5.08, j7.P(1)[1]))
    b.v33(j7.P(1)[0] + 5.08, j7.P(1)[1])
    b.flag(j7.P(1)[0] + 2.54, j7.P(1)[1])
    b.stub_lab(j7, 2, "I2C_SDA", 7.62)
    b.stub_lab(j7, 3, "I2C_SCL", 7.62)
    b.gnd(*j7.P(4))
    b.gnd(*j7.P("MP"))
    b.Dv("ESD5Z", "D12", 71.12, 312.42, f="r", note="ESD on I2C_SCL")
    b.lab("I2C_SCL", 71.12, 312.42, "U")
    b.gnd(71.12, 320.04)
    b.Dv("ESD5Z", "D13", 86.36, 312.42, f="r", note="ESD on I2C_SDA")
    b.lab("I2C_SDA", 86.36, 312.42, "U")
    b.gnd(86.36, 320.04)

    # J9: W07b pre-E-STOP VBAT + ESTOP_OK -> Core Board H J7 (1:ESTOP_OK, 2:VBAT_IN, 3:GND, MP:GND)
    j9 = b.U("J03M", "J9", 124.46, 317.5, mirror="y", value="GH1.25-3P_W07b", f="a",
             note="W07b -> Core Board H J7 (1:ESTOP_OK 2:VBAT_IN 3:GND)")
    b.stub_lab(j9, 1, "ESTOP_OK", 7.62)
    b.stub_lab(j9, 2, "VBAT_IN", 7.62)
    b.gnd(*j9.P(3))
    b.gnd(*j9.P("MP"))

    # J10: Optional rear-exhaust fan header (DNP — does NOT alter main BOM)
    j10 = b.U("J02", "J10", 172.72, 317.5, mirror="y", value="XH2.54-2P_FAN_DNP", f="a", dnp=True,
              fp="Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical",
              note="DNP optional 5 V rear-exhaust fan header (thermal upgrade option; not in main BOM)")
    b.v5core(*j10.P(1), rot=270)
    b.gnd(*j10.P(2))

    # Shared 5 V buck input feed (VBAT_PRE -> F5 15 A -> VBAT_5V_IN + PWR_FLAG + D9 + C8/C9)
    y_5in = 314.96
    b.vpre(205.74, y_5in, rot=90)
    b.w((205.74, y_5in), (215.9, y_5in))
    f5 = b.U("FUSE", "F5", 219.71, y_5in, 90, value="15A", f="a",
             fp="Fuse:Fuseholder_Blade_Mini_Keystone_3568",
             note="Max 5 V buck input ~7.65 A @ 11.7 A, 9.0 V, eta=0.85")
    b.w(f5.P(2), (269.24, y_5in))
    b.Dv("SMF15", "D9", 233.68, y_5in, f="r")
    b.gnd(233.68, y_5in + 7.62)
    b.Cv("C8", "220u", 248.92, y_5in, f="r", fp="Capacitor_SMD:CP_Elec_10x10",
         note="25 V electrolytic input bulk for 5 V bucks")
    b.gnd(248.92, y_5in + 7.62)
    b.Cv("C9", "100n", 261.62, y_5in, f="r")
    b.gnd(261.62, y_5in + 7.62)
    b.flag(266.7, y_5in)
    b.lab("VBAT_5V_IN", 269.24, y_5in, "R")

    # Test points TP1..TP10 & 4x M3 mounting holes H1..H4
    tps = [
        ("TP1", "VBAT_PRE", True), ("TP2", "+12V_SW", True), ("TP3", "+5V_PI", True),
        ("TP4", "+5V_CORE", True), ("TP5", "+3V3", True), ("TP6", "GND", True),
        ("TP7", "ESTOP_OK", False), ("TP8", "VBAT_IN", False),
        ("TP9", "PI_PG", False), ("TP10", "CORE_PG", False),
    ]
    for i, (ref, net, is_rail) in enumerate(tps):
        b.tp(ref, net, 25.4 + i * 20.32, 355.6, is_rail=is_rail)
    for i in range(1, 5):
        hx = 236.22 + (i - 1) * 15.24
        b.U("HOLE", "H%d" % i, hx, 358.14, value="M3", f="a", in_bom=False)
        b.gnd(hx, 360.68)

    b.text("H1-H4: M3 mounting holes matching F16s (M3x8+6 standoffs on waist seat). Board outline/pitch TBD per CAD.\n"
           "Main I2C pull-ups (2.2 k) live on Core Board H (R29/R30); do not duplicate on power board.",
           20.32, 383.54)

    # ---------------- 4: 5 V Buck A — Raspberry Pi 5 (W06, J6) -------------
    _build_buck(
        b, 320.04, 15.24,
        "4  5 V Buck A: Raspberry Pi 5 (TPS568230RJER, 8 A) -> J6 (W06 XT30)",
        "U2", "TPS568230RJER", "L1", "2.2uH", "D7", "F6", "7.5A", "Fuse:Fuse_2920_7451Metric",
        "J6", "XT30_5V_PI", "W06 -> Pi 5 USB-C (5 A; needs PD 5V/5A or usb_max_current_enable=1); KEY vs J5 12 V!",
        "+5V_PI", "V5_PI_OUT", "PI",
        ("R16", "R17", "R18", "R28", "R19", "R20", "R21"),
        ("C10", "C11", "C12", "C13", "C14", "C15", "C16"),
    )

    # ---------------- 5: 5 V Buck B — Core Board H (W06b, J8) --------------
    _build_buck(
        b, 320.04, 175.26,
        "5  5 V Buck B: Core Board H (TPS568230RJER, 8 A) -> J8 (W06b XT30)",
        "U3", "TPS568230RJER", "L2", "2.2uH", "D8", "F7", "10A", "Fuse:Fuse_2920_7451Metric",
        "J8", "XT30_5V_CORE", "W06b -> Core Board H J6 (~6.7 A max); KEY vs J5 12 V!",
        "+5V_CORE", "V5_CORE_OUT", "CORE",
        ("R22", "R23", "R24", "R29", "R25", "R26", "R27"),
        ("C17", "C18", "C19", "C20", "C21", "C22", "C23"),
    )

    # ---------------- 6: Notes & Thermal / Harness Summary -----------------
    b.block(320.04, 335.28, 469.9, 398.78, "6  Design Notes & Warnings")
    b.text("1. XT30 KEYING: J5 (+12V_SW), J6 (+5V_PI), J8 (+5V_CORE)\n"
           "   all use XT30 — color-code/key to prevent cross-plugging!\n"
           "2. 5 V loss @ 2.0/6.0/11.7 A:\n"
           "   eta=0.90: 1.11 / 3.33 / 6.50 W\n"
           "   eta=0.85: 1.76 / 5.29 / 10.32 W\n"
           "3. Dual TPS568230RJER (8 A + 8 A = 16 A, 600 kHz FCCM);\n"
           "   VOUT=5.00 V (220k/30k), UVLO 10.04/8.51 V (100k/15k).\n"
           "4. Schematic-only: NO PCB layout, Gerber, or PnP yet.\n"
           "5. PAIR with Core Board H rev H-draft-0.3 only: ESTOP_OK is high when\n"
           "   released; H-draft-0.2 reads the same pin as high = pressed.",
           325.12, 345.44)


def renumber_power(sheet):
    n = 0
    for s in sheet.symbols:
        if s.base_ref.startswith("#"):
            n += 1
            prefix = "#FLG" if s.lib.name == "PWR_FLAG" else "#PWR"
            s.ref = "%s%04d" % (prefix, n)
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
            '(descr "RWC-H1A Power Board local symbols (0 TBD-PINOUT)"))\n'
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
        2: "Page 1: Battery/charger, rev-pol Q1, switch Q2, INA219 (0x45), E-STOP Q3, dual 5 V bucks, headers",
    })
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid

    build_root(root)
    renumber_power(root)

    txt = root.to_text()
    with open(os.path.join(OUT, root.file), "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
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
