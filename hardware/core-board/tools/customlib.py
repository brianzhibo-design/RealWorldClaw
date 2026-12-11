"""Project symbol library RWC_Core: parts missing from the KiCad 10 libraries."""
import copy
import os

from kicadlib import KICAD_SYMBOL_DIR, _load_lib, _symbols_by_name
from sexp import Sym, dump

S = Sym


def _font():
    return [S("effects"), [S("font"), [S("size"), S("1.27"), S("1.27")]]]


def _prop(name, value, x, y, hide=False, justify=None):
    e = _font()
    if justify:
        e.append([S("justify")] + [S(j) for j in justify.split()])
    if hide:
        e.append([S("hide"), S("yes")])
    return [S("property"), name, value, [S("at"), S(str(x)), S(str(y)), S("0")], e]


def _pin(etype, x, y, angle, length, name, number, hidden=False):
    node = [S("pin"), S(etype), S("line"), [S("at"), S(str(x)), S(str(y)), S(str(angle))],
            [S("length"), S(str(length))]]
    if hidden:
        node.append([S("hide"), S("yes")])
    node += [[S("name"), name, _font()], [S("number"), str(number), _font()]]
    return node


def _rect(x0, y0, x1, y1):
    return [S("rectangle"), [S("start"), S(str(x0)), S(str(y0))], [S("end"), S(str(x1)), S(str(y1))],
            [S("stroke"), [S("width"), S("0.254")], [S("type"), S("default")]],
            [S("fill"), [S("type"), S("background")]]]


def _poly(pts, width="0.1524", fill="none"):
    return [S("polyline"), [S("pts")] + [[S("xy"), S(str(x)), S(str(y))] for x, y in pts],
            [S("stroke"), [S("width"), S(width)], [S("type"), S("default")]],
            [S("fill"), [S("type"), S(fill)]]]


def _text(s, x, y):
    return [S("text"), s, [S("at"), S(str(x)), S(str(y)), S("0")], _font()]


def _header(name, pin_offset="1.016", hide_names=False):
    pn = [S("pin_names"), [S("offset"), S(pin_offset)]]
    if hide_names:
        pn.append([S("hide"), S("yes")])
    return [S("symbol"), name, pn, [S("exclude_from_sim"), S("no")], [S("in_bom"), S("yes")],
            [S("on_board"), S("yes")], [S("in_pos_files"), S("yes")],
            [S("duplicate_pin_numbers_are_jumpers"), S("no")]]


def tps2553():
    n = "TPS2553DBV"
    s = _header(n)
    s += [_prop("Reference", "U", -10.16, 6.35, justify="left"),
          _prop("Value", "TPS2553DBV", -10.16, -12.7, justify="left"),
          _prop("Footprint", "Package_TO_SOT_SMD:SOT-23-6", 0, -12.7, hide=True),
          _prop("Datasheet", "https://www.ti.com/lit/ds/symlink/tps2553.pdf", 0, -12.7, hide=True),
          _prop("Description", "Current-limited power distribution switch, adjustable ILIM, active-high EN, SOT-23-6", 0, -12.7, hide=True),
          _prop("ki_keywords", "power switch current limit USB", 0, 0, hide=True),
          _prop("ki_fp_filters", "SOT?23*", 0, 0, hide=True)]
    s.append([S("symbol"), n + "_0_1", _rect(-10.16, 5.08, 10.16, -7.62)])
    s.append([S("symbol"), n + "_1_1",
              _pin("power_in", -12.7, 2.54, 0, 2.54, "IN", 1),
              _pin("power_in", -2.54, -10.16, 90, 2.54, "GND", 2),
              _pin("input", -12.7, 0, 0, 2.54, "EN", 3),
              _pin("open_collector", 12.7, 0, 180, 2.54, "~{FAULT}", 4),
              _pin("passive", 2.54, -10.16, 90, 2.54, "ILIM", 5),
              _pin("power_out", 12.7, 2.54, 180, 2.54, "OUT", 6)])
    s.append([S("embedded_fonts"), S("no")])
    return s


def _copy_lib_symbol(lib, src, dst, value, desc, footprint, datasheet):
    syms = _symbols_by_name(_load_lib(os.path.join(KICAD_SYMBOL_DIR, lib + ".kicad_sym")))
    node = copy.deepcopy(syms[src])
    node[1] = dst
    for sub in node:
        if isinstance(sub, list) and sub and sub[0] == "symbol" and sub[1].startswith(src + "_"):
            sub[1] = dst + sub[1][len(src):]
        if isinstance(sub, list) and sub and sub[0] == "property":
            if sub[1] == "Value":
                sub[2] = value
            elif sub[1] == "Description":
                sub[2] = desc
            elif sub[1] == "Footprint":
                sub[2] = footprint
            elif sub[1] == "Datasheet":
                sub[2] = datasheet
    return node


def build(path):
    syms = [
        tps2553(),
        _copy_lib_symbol("74xGxx", "74AUC1G74", "74LVC1G74", "74LVC1G74",
                         "Single D flip-flop with preset and clear, 5.5 V tolerant inputs, VSSOP-8 (DCU)",
                         "Package_SO:VSSOP-8_2.3x2mm_P0.5mm",
                         "https://www.ti.com/lit/ds/symlink/sn74lvc1g74.pdf"),
        _copy_lib_symbol("Power_Supervisor", "LM809", "MAX809S", "MAX809S",
                         "Voltage supervisor 2.93 V, push-pull active-low reset, 140 ms min timeout, SOT-23",
                         "Package_TO_SOT_SMD:SOT-23",
                         "https://www.onsemi.com/products/power-management/supervisory-circuits/max809"),
    ]
    lib = [S("kicad_symbol_lib"), [S("version"), S("20251024")], [S("generator"), "kicad_symbol_editor"],
           [S("generator_version"), "10.0"]] + syms
    with open(path, "w", encoding="utf-8") as f:
        f.write(dump(lib) + "\n")
