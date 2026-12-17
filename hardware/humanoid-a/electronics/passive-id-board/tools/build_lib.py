"""Build lib/RWC_Passive_ID.kicad_sym for RWC-H1A Passive ID Board (T1 & G1, 10x10 mm).

All 4 symbols are original rectangular drafts generated directly by this script
(zero KiCad library derivatives), so RWC_Passive_ID.kicad_sym is released under CERN-OHL-W-2.0.
- DS28E07 is a 2-pin functional placeholder (TBD-PINOUT; matching port-boards-ab pin geometry).
- Conn_01x01, Conn_01x04, Conn_01x06 are generic draft connectors.
"""
import copy
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
CORE_H_TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools"))
if CORE_H_TOOLS not in sys.path:
    sys.path.append(CORE_H_TOOLS)

from sexp import Sym, dump  # noqa: E402

S = Sym
SYM_VERSION = "20251024"


def _prop(name, val, x=0.0, y=0.0, hide=True, just=None):
    ef = [S("effects"), [S("font"), [S("size"), S("1.27"), S("1.27")]]]
    if just:
        ef.append([S("justify"), S(just)])
    if hide:
        ef.append([S("hide"), S("yes")])
    return [S("property"), name, val, [S("at"), S("%g" % x), S("%g" % y), S("0")], ef]


def _pin(num, name, etype, x, y, angle, length=2.54):
    ef = [S("effects"), [S("font"), [S("size"), S("1.27"), S("1.27")]]]
    return [
        S("pin"), S(etype), S("line"),
        [S("at"), S("%.2f" % x), S("%.2f" % y), S(str(angle))],
        [S("length"), S("%.2f" % length)],
        [S("name"), name, copy.deepcopy(ef)],
        [S("number"), str(num), copy.deepcopy(ef)],
    ]


def _conn(name, n, desc):
    step, pad_y, half_w, pin_len = 2.54, 2.54, 2.54, 2.54
    half_h = round(((n - 1) * step / 2.0 + pad_y) / 1.27) * 1.27
    y_top, y_bot = half_h, -half_h
    pn = [S("symbol"), name + "_1_1"]
    ls = (n - 1) * step / 2.0
    for i in range(n):
        pn.append(_pin(str(i + 1), "Pin_%d" % (i + 1), "passive", -half_w - pin_len, round((ls - i * step) / 1.27) * 1.27, 0))
    body = [
        S("symbol"), name + "_0_1",
        [S("rectangle"), [S("start"), S("%.2f" % -half_w), S("%.2f" % y_top)],
         [S("end"), S("%.2f" % half_w), S("%.2f" % y_bot)],
         [S("stroke"), [S("width"), S("0.254")], [S("type"), S("default")]],
         [S("fill"), [S("type"), S("background")]]],
    ]
    return [
        S("symbol"), name, [S("pin_names"), [S("offset"), S("1.016")]],
        [S("exclude_from_sim"), S("no")], [S("in_bom"), S("yes")],
        [S("on_board"), S("yes")], [S("in_pos_files"), S("yes")],
        [S("duplicate_pin_numbers_are_jumpers"), S("no")],
        _prop("Reference", "J", -half_w, y_top + 1.27, hide=False, just="left"),
        _prop("Value", name, -half_w, y_bot - 2.54, hide=False, just="left"),
        _prop("Footprint", "TBD_VERIFY_BEFORE_LAYOUT", 0, y_bot - 5.08),
        _prop("Datasheet", "", 0, y_bot - 5.08),
        _prop("Description", desc, 0, y_bot - 5.08),
        _prop("Pin_Verified", "generic-connector-draft", 0, y_bot - 5.08),
        body, pn,
    ]


def _ds28e07():
    body = [
        S("symbol"), "DS28E07_0_1",
        [S("rectangle"), [S("start"), S("-6.35"), S("5.08")],
         [S("end"), S("6.35"), S("-5.08")],
         [S("stroke"), [S("width"), S("0.254")], [S("type"), S("default")]],
         [S("fill"), [S("type"), S("background")]]],
    ]
    pn = [
        S("symbol"), "DS28E07_1_1",
        _pin("1", "IO", "bidirectional", -8.89, 0.0, 0),
        _pin("2", "GND", "power_in", 0.0, -7.62, 90),
    ]
    return [
        S("symbol"), "DS28E07", [S("pin_names"), [S("offset"), S("1.016")]],
        [S("exclude_from_sim"), S("no")], [S("in_bom"), S("yes")],
        [S("on_board"), S("yes")], [S("in_pos_files"), S("yes")],
        [S("duplicate_pin_numbers_are_jumpers"), S("no")],
        _prop("Reference", "U", -6.35, 6.35, hide=False, just="left"),
        _prop("Value", "DS28E07", -6.35, -7.62, hide=False, just="left"),
        _prop("Footprint", "TBD_VERIFY_BEFORE_LAYOUT", 0, -10.16),
        _prop("Datasheet", "", 0, -10.16),
        _prop("Description", "1-Wire 1 Kb EEPROM functional placeholder (TBD-PINOUT: select TSOC-6/TDFN-6/TO-92 PDF)", 0, -10.16),
        _prop("Pin_Verified", "TBD-PINOUT", 0, -10.16),
        body, pn,
    ]


def build(out_path, core_board_dir=None):
    syms = [
        _ds28e07(),
        _conn("Conn_01x01", 1, "Single solder pad (T1 stylus conductive tip wire -> USB_GND)"),
        _conn("Conn_01x04", 4, "4-pin generic connector (G1 optional USB 2.0 passthrough, DNP on T1)"),
        _conn("Conn_01x06", 6, "6-pad solder bank to wrist B-side JB1/JB2 (fits 10x10 mm)"),
    ]
    lib = [
        S("kicad_symbol_lib"), [S("version"), S(SYM_VERSION)],
        [S("generator"), "rwc_passive_id_build_lib"], [S("generator_version"), "10.0"],
    ] + syms
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(lib) + "\n")
    return [s[1] for s in syms]
