"""Build lib/RWC_Head_H.kicad_sym containing only symbols used by RWC-H1A Head Board.

- +12V is derived from embedded power:+5V in hardware/core-board/ (CC BY-SA 4.0).
- SMF15A is derived from embedded Diode:SMF5V0A in hardware/core-board/ (CC BY-SA 4.0, TBD-PINOUT).
- USB2514B, Crystal_24MHz_GND24, and DS28E07 are copied read-only from sibling RWC-H1A draft
  libraries (all TBD-PINOUT rectangular drafts) for identical pin numbering.
- Conn_* are generic draft connectors (generic-connector-draft).
"""
import copy
import os
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
CORE_H_TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools"))
if CORE_H_TOOLS not in sys.path:
    sys.path.append(CORE_H_TOOLS)

from kicadlib import load_from_embedded  # noqa: E402
from sexp import Sym, dump, find_all, parse  # noqa: E402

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


def _conn_1row(name, n, desc):
    step, pad_y, half_w, pin_len = 2.54, 2.54, 2.54, 2.54
    half_h = round(((n - 1) * step / 2.0 + pad_y) / 1.27) * 1.27
    y_top, y_bot = half_h, -half_h
    pins_node = [S("symbol"), name + "_1_1"]
    l_start = (n - 1) * step / 2.0
    for i in range(n):
        py = round((l_start - i * step) / 1.27) * 1.27
        pins_node.append(_pin(str(i + 1), "Pin_%d" % (i + 1), "passive", -half_w - pin_len, py, 0, pin_len))
    body_node = [
        S("symbol"), name + "_0_1",
        [S("rectangle"),
         [S("start"), S("%.2f" % -half_w), S("%.2f" % y_top)],
         [S("end"), S("%.2f" % half_w), S("%.2f" % y_bot)],
         [S("stroke"), [S("width"), S("0.254")], [S("type"), S("default")]],
         [S("fill"), [S("type"), S("background")]]],
    ]
    return [
        S("symbol"), name,
        [S("pin_names"), [S("offset"), S("1.016")]],
        [S("exclude_from_sim"), S("no")],
        [S("in_bom"), S("yes")],
        [S("on_board"), S("yes")],
        [S("in_pos_files"), S("yes")],
        [S("duplicate_pin_numbers_are_jumpers"), S("no")],
        _prop("Reference", "J", -half_w, y_top + 1.27, hide=False, just="left"),
        _prop("Value", name, -half_w, y_bot - 2.54, hide=False, just="left"),
        _prop("Footprint", "TBD_VERIFY_BEFORE_LAYOUT", 0, y_bot - 5.08, hide=True),
        _prop("Datasheet", "", 0, y_bot - 5.08, hide=True),
        _prop("Description", desc, 0, y_bot - 5.08, hide=True),
        _prop("Pin_Verified", "generic-connector-draft", 0, y_bot - 5.08, hide=True),
        body_node,
        pins_node,
    ]


def _derive_from_embedded(core_board_dir, lib_id, new_name, desc=None, footprint=None, pin_verified=None):
    sym = load_from_embedded(core_board_dir, lib_id).node
    old_name = lib_id.split(":", 1)[1]
    sym[1] = new_name
    for sub in find_all(sym, "symbol"):
        if sub[1].startswith(old_name + "_"):
            sub[1] = new_name + sub[1][len(old_name):]
    for p in find_all(sym, "property"):
        if p[1] == "Value":
            p[2] = new_name
        elif p[1] == "Description" and desc is not None:
            p[2] = desc
        elif p[1] == "Footprint" and footprint is not None:
            p[2] = footprint
    if pin_verified is not None:
        idx = next(i for i, x in enumerate(sym) if isinstance(x, list) and x and x[0] == "symbol")
        sym.insert(idx, _prop("Pin_Verified", pin_verified, 0, 0, hide=True))
    return sym


def _copy_from_lib(lib_path, sym_name):
    tree = parse(open(lib_path, encoding="utf-8").read())
    for sym in find_all(tree, "symbol"):
        if sym[1] == sym_name:
            return copy.deepcopy(sym)
    raise KeyError("symbol %s not found in %s" % (sym_name, lib_path))


def build(out_path, core_board_dir):
    """Write lib/RWC_Head_H.kicad_sym and return list of symbol names."""
    elec_dir = os.path.normpath(os.path.join(HERE, "..", ".."))
    core_h_lib = os.path.join(elec_dir, "core-board-h", "lib", "RWC_Core_H.kicad_sym")
    port_ab_lib = os.path.join(elec_dir, "port-boards-ab", "lib", "RWC_Port_AB.kicad_sym")
    syms = [
        _derive_from_embedded(
            core_board_dir, "power:+5V", "+12V",
            desc="Head board 12 V rail from neck port (derived from power:+5V)",
            pin_verified="verified-core-board-lib",
        ),
        _derive_from_embedded(
            core_board_dir, "Diode:SMF5V0A", "SMF15A",
            desc="15 V TVS diode placeholder (derived from Diode:SMF5V0A; verify PDF)",
            footprint="TBD_VERIFY_BEFORE_LAYOUT",
            pin_verified="TBD-PINOUT",
        ),
        _copy_from_lib(core_h_lib, "USB2514B"),
        _copy_from_lib(core_h_lib, "Crystal_24MHz_GND24"),
        _copy_from_lib(port_ab_lib, "DS28E07"),
        _conn_1row("Conn_01x02", 2, "2-pin generic connector (PH2.0-2P, optional W25 speaker pass-through)"),
        _conn_1row("Conn_01x03", 3, "3-pin generic connector (PH2.0-3P W21 servo / GH1.25-3P W26 LED)"),
        _conn_1row("Conn_01x04", 4, "4-pin generic connector (GH1.25-4P USB / spare I2C)"),
        _conn_1row("Conn_02x03", 6, "6-pin generic power connector (Mini-Fit Jr. 6P, W20 neck)"),
        _conn_1row("Conn_01x08", 8, "8-pin generic signal connector (GH1.25-8P, W20 neck)"),
    ]
    lib = [
        S("kicad_symbol_lib"),
        [S("version"), S(SYM_VERSION)],
        [S("generator"), "rwc_head_h_build_lib"],
        [S("generator_version"), "10.0"],
    ] + syms
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(lib) + "\n")
    return [s[1] for s in syms]


if __name__ == "__main__":
    cb = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", "core-board"))
    out = os.path.normpath(os.path.join(HERE, "..", "lib", "RWC_Head_H.kicad_sym"))
    names = build(out, cb)
    print("wrote %s (%d symbols)" % (out, len(names)))
