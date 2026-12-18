"""Build lib/RWC_Passive_ID.kicad_sym and local edge-pad footprint for Passive ID Board (0 TBD-PINOUT).

All 4 symbols and the 6-pad edge footprint are original drafts generated directly by this script
(zero KiCad library derivatives), so RWC_Passive_ID.kicad_sym and RWC_Passive_ID.pretty/ are both
released under CERN-OHL-W-2.0.
- DS28E07 (DS28E07P+, Maxim/ADI Doc 19-5788, TSOC-6: 1=GND, 2=IO, 3-6=NC) is verified-datasheet.
- Conn_01x01 uses KiCad TestPoint_Pad_D1.5mm, Conn_01x04_MountingPin uses JST GH 4P+MP,
  and Conn_01x06 uses original RWC_Passive_ID:PassiveID_EdgePad_6P for the 10x10 mm PCB edge.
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
EDGE6_FP_NAME = "PassiveID_EdgePad_6P"
EDGE6_FP_ID = "RWC_Passive_ID:" + EDGE6_FP_NAME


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


def _conn(name, n, fp, desc, with_mp=False):
    step, pad_y, half_w, pin_len = 2.54, 2.54, 5.08 if with_mp else 3.81, 2.54
    half_h = round(((n - 1) * step / 2.0 + pad_y) / 1.27) * 1.27
    if with_mp:
        half_h = max(half_h, 5.08)
    y_top, y_bot = half_h, -half_h
    pn = [S("symbol"), name + "_1_1"]
    ls = (n - 1) * step / 2.0
    for i in range(n):
        pn.append(_pin(str(i + 1), "Pin_%d" % (i + 1), "passive", -half_w - pin_len, round((ls - i * step) / 1.27) * 1.27, 0))
    if with_mp:
        pn.append(_pin("MP", "MountPin", "passive", 0.0, y_bot - pin_len, 90))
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
        _prop("Footprint", fp, 0, y_bot - 5.08),
        _prop("Datasheet", "", 0, y_bot - 5.08),
        _prop("Description", desc, 0, y_bot - 5.08),
        _prop("Pin_Verified", "generic-connector-draft", 0, y_bot - 5.08),
        body, pn,
    ]


def _ds28e07():
    """Original CERN-OHL-W-2.0 box symbol for Maxim DS28E07P+ TSOC-6 (Doc 19-5788: 1=GND, 2=IO, 3-6=NC)."""
    body = [
        S("symbol"), "DS28E07_0_1",
        [S("rectangle"), [S("start"), S("-7.62"), S("6.35")],
         [S("end"), S("7.62"), S("-6.35")],
         [S("stroke"), [S("width"), S("0.254")], [S("type"), S("default")]],
         [S("fill"), [S("type"), S("background")]]],
    ]
    pn = [
        S("symbol"), "DS28E07_1_1",
        _pin("2", "IO", "bidirectional", -10.16, 0.0, 0),
        _pin("1", "GND", "power_in", 0.0, -8.89, 90),
        _pin("3", "NC", "no_connect", 10.16, 3.81, 180),
        _pin("4", "NC", "no_connect", 10.16, 1.27, 180),
        _pin("5", "NC", "no_connect", 10.16, -1.27, 180),
        _pin("6", "NC", "no_connect", 10.16, -3.81, 180),
    ]
    return [
        S("symbol"), "DS28E07", [S("pin_names"), [S("offset"), S("1.016")]],
        [S("exclude_from_sim"), S("no")], [S("in_bom"), S("yes")],
        [S("on_board"), S("yes")], [S("in_pos_files"), S("yes")],
        [S("duplicate_pin_numbers_are_jumpers"), S("no")],
        _prop("Reference", "U", -7.62, 7.62, hide=False, just="left"),
        _prop("Value", "DS28E07P+", -7.62, -8.89, hide=False, just="left"),
        _prop("Footprint", "Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm", 0, -11.43),
        _prop("Datasheet", "https://www.analog.com/media/en/technical-documentation/data-sheets/DS28E07.pdf", 0, -11.43),
        _prop("Description", "1-Wire 1 Kb EEPROM, TSOC-6 (1=GND, 2=IO, 3-6=NC; Maxim Doc 19-5788)", 0, -11.43),
        _prop("Pin_Verified", "verified-datasheet", 0, -11.43),
        body, pn,
    ]


def write_edge6_footprint(pretty_dir):
    """Write an original CERN-OHL-W-2.0 6-pad edge solder bank footprint (1.27 mm pitch, fits 10x10 mm PCB)."""
    os.makedirs(pretty_dir, exist_ok=True)
    fp_path = os.path.join(pretty_dir, EDGE6_FP_NAME + ".kicad_mod")
    lines = [
        '(footprint "%s"' % EDGE6_FP_NAME,
        '\t(version 20260206)',
        '\t(generator "rwc_passive_id_build_lib")',
        '\t(layer "F.Cu")',
        '\t(descr "6-pad SMD edge solder bank at 1.27 mm pitch for 10x10 mm passive-id-board (CERN-OHL-W-2.0)")',
        '\t(tags "solder pad edge 6P 1.27mm")',
        '\t(property "Reference" "REF**"',
        '\t\t(at 0 -2.4 0)',
        '\t\t(layer "F.SilkS")',
        '\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))',
        '\t)',
        '\t(property "Value" "%s"' % EDGE6_FP_NAME,
        '\t\t(at 0 2.4 0)',
        '\t\t(layer "F.Fab")',
        '\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))',
        '\t)',
        '\t(attr smd)',
        '\t(duplicate_pad_numbers_are_jumpers no)',
        '\t(fp_rect (start -4.0 -1.3) (end 4.0 1.3) (stroke (width 0.1) (type solid)) (fill none) (layer "F.Fab"))',
        '\t(fp_rect (start -4.4 -1.6) (end 4.4 1.6) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))',
        '\t(fp_circle (center -3.7 -1.1) (end -3.55 -1.1) (stroke (width 0.12) (type solid)) (fill solid) (layer "F.SilkS"))',
    ]
    for i in range(6):
        x = -3.175 + i * 1.27
        lines.append('\t(pad "%d" smd rect (at %.3f 0) (size 0.85 1.8) (layers "F.Cu" "F.Paste" "F.Mask"))' % (i + 1, x))
    lines.append('\t(embedded_fonts no)')
    lines.append(')')
    with open(fp_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return fp_path


def build(out_path, core_board_dir=None):
    pretty_dir = os.path.join(os.path.dirname(out_path), "RWC_Passive_ID.pretty")
    write_edge6_footprint(pretty_dir)
    syms = [
        _ds28e07(),
        _conn("Conn_01x01", 1, "TestPoint:TestPoint_Pad_D1.5mm",
              "Single 1.5 mm solder pad (T1 stylus conductive tip wire -> USB_GND)"),
        _conn("Conn_01x04_MountingPin", 4, "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
              "4-pin JST GH 1.25 mm header with shield tabs (G1 optional USB 2.0 passthrough, DNP on T1)", with_mp=True),
        _conn("Conn_01x06", 6, EDGE6_FP_ID,
              "6-pad edge solder bank to wrist B-side JB1/JB2 (1.27 mm pitch, fits 10x10 mm)"),
    ]
    lib = [
        S("kicad_symbol_lib"), [S("version"), S(SYM_VERSION)],
        [S("generator"), "rwc_passive_id_build_lib"], [S("generator_version"), "10.0"],
    ] + syms
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(lib) + "\n")
    return [s[1] for s in syms]
