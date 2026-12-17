"""Build lib/RWC_Base_A.kicad_sym containing only symbols used by RWC-H1A Base Board A.

- +12V is derived from embedded power:+5V in hardware/core-board/ (CC BY-SA 4.0).
- SMF15A is derived from embedded Diode:SMF5V0A in hardware/core-board/ (CC BY-SA 4.0, TBD-PINOUT).
- DS28E07 is copied read-only from port-boards-ab/lib/RWC_Port_AB.kicad_sym (TBD-PINOUT).
- IMU_6AXIS_LSM6DSX is a 14-pin LGA functional placeholder (addr 0x6A when SA0=GND; TBD-PINOUT).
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
        S("pin"),
        S(etype),
        S("line"),
        [S("at"), S("%.2f" % x), S("%.2f" % y), S(str(angle))],
        [S("length"), S("%.2f" % length)],
        [S("name"), name, copy.deepcopy(ef)],
        [S("number"), str(num), copy.deepcopy(ef)],
    ]


def _box_symbol(
    name,
    ref,
    half_w,
    left_pins,
    right_pins,
    top_pins=(),
    bot_pins=(),
    desc="",
    pin_verified="TBD-PINOUT",
    step=2.54,
    pad_y=2.54,
    pin_len=2.54,
):
    n_side = max(len(left_pins), len(right_pins), 1)
    half_h = round(((n_side - 1) * step / 2.0 + pad_y) / 1.27) * 1.27
    if top_pins or bot_pins:
        half_h = max(half_h, 5.08)
    y_top, y_bot = half_h, -half_h
    pins_node = [S("symbol"), name + "_1_1"]
    l_start = (len(left_pins) - 1) * step / 2.0
    for i, (pnum, pname, etype) in enumerate(left_pins):
        pins_node.append(_pin(pnum, pname, etype, -half_w - pin_len, round((l_start - i * step) / 1.27) * 1.27, 0))
    r_start = (len(right_pins) - 1) * step / 2.0
    for i, (pnum, pname, etype) in enumerate(right_pins):
        pins_node.append(_pin(pnum, pname, etype, half_w + pin_len, round((r_start - i * step) / 1.27) * 1.27, 180))
    t_start = -(len(top_pins) - 1) * step / 2.0
    for i, (pnum, pname, etype) in enumerate(top_pins):
        pins_node.append(_pin(pnum, pname, etype, round((t_start + i * step) / 1.27) * 1.27, y_top + pin_len, 270))
    b_start = -(len(bot_pins) - 1) * step / 2.0
    for i, (pnum, pname, etype) in enumerate(bot_pins):
        pins_node.append(_pin(pnum, pname, etype, round((b_start + i * step) / 1.27) * 1.27, y_bot - pin_len, 90))
    body_node = [
        S("symbol"),
        name + "_0_1",
        [
            S("rectangle"),
            [S("start"), S("%.2f" % -half_w), S("%.2f" % y_top)],
            [S("end"), S("%.2f" % half_w), S("%.2f" % y_bot)],
            [S("stroke"), [S("width"), S("0.254")], [S("type"), S("default")]],
            [S("fill"), [S("type"), S("background")]],
        ],
    ]
    return [
        S("symbol"),
        name,
        [S("pin_names"), [S("offset"), S("1.016")]],
        [S("exclude_from_sim"), S("no")],
        [S("in_bom"), S("yes")],
        [S("on_board"), S("yes")],
        [S("in_pos_files"), S("yes")],
        [S("duplicate_pin_numbers_are_jumpers"), S("no")],
        _prop("Reference", ref, -half_w, y_top + 1.27, hide=False, just="left"),
        _prop("Value", name, -half_w, y_bot - 2.54, hide=False, just="left"),
        _prop("Footprint", "TBD_VERIFY_BEFORE_LAYOUT", 0, y_bot - 5.08),
        _prop("Datasheet", "", 0, y_bot - 5.08),
        _prop("Description", desc, 0, y_bot - 5.08),
        _prop("Pin_Verified", pin_verified, 0, y_bot - 5.08),
        body_node,
        pins_node,
    ]


def _derive(core_board_dir, lib_id, new_name, desc, footprint=None, pin_verified=None):
    sym = load_from_embedded(core_board_dir, lib_id).node
    old = lib_id.split(":", 1)[1]
    sym[1] = new_name
    for sub in find_all(sym, "symbol"):
        if sub[1].startswith(old + "_"):
            sub[1] = new_name + sub[1][len(old) :]
    for p in find_all(sym, "property"):
        if p[1] == "Value":
            p[2] = new_name
        elif p[1] == "Description":
            p[2] = desc
        elif p[1] == "Footprint" and footprint is not None:
            p[2] = footprint
    if pin_verified is not None:
        idx = next(i for i, x in enumerate(sym) if isinstance(x, list) and x and x[0] == "symbol")
        sym.insert(idx, _prop("Pin_Verified", pin_verified))
    return sym


def _copy_from_lib(lib_path, sym_name):
    tree = parse(open(lib_path, encoding="utf-8").read())
    for sym in find_all(tree, "symbol"):
        if sym[1] == sym_name:
            return copy.deepcopy(sym)
    raise KeyError("symbol %s not found in %s" % (sym_name, lib_path))


def _conn(name, n, desc):
    return _box_symbol(
        name,
        "J",
        2.54,
        [(str(i), "Pin_%d" % i, "passive") for i in range(1, n + 1)],
        (),
        desc=desc,
        pin_verified="generic-connector-draft",
    )


def build(out_path, core_board_dir):
    port_ab = os.path.normpath(os.path.join(HERE, "..", "..", "port-boards-ab", "lib", "RWC_Port_AB.kicad_sym"))
    syms = [
        _derive(
            core_board_dir,
            "power:+5V",
            "+12V",
            "Base board 12 V rail (derived from power:+5V)",
            pin_verified="verified-core-board-lib",
        ),
        _derive(
            core_board_dir,
            "Diode:SMF5V0A",
            "SMF15A",
            "15 V TVS diode placeholder (derived from Diode:SMF5V0A)",
            footprint="TBD_VERIFY_BEFORE_LAYOUT",
            pin_verified="TBD-PINOUT",
        ),
        _copy_from_lib(port_ab, "DS28E07"),
        _box_symbol(
            "IMU_6AXIS_LSM6DSX",
            "U",
            10.16,
            left_pins=[
                ("1", "SCL", "input"),
                ("2", "SDA", "bidirectional"),
                ("3", "SA0", "input"),
                ("4", "CS", "input"),
            ],
            right_pins=[
                ("5", "INT1", "output"),
                ("6", "INT2", "output"),
                ("7", "SDx", "passive"),
                ("8", "SCx", "passive"),
            ],
            top_pins=[("9", "VDD", "power_in"), ("10", "VDDIO", "power_in")],
            bot_pins=[("11", "GND", "power_in")],
            desc="6-axis I2C IMU placeholder (addr 0x6A SA0=GND; LSM6DS3/L/O reg map; model TBD)",
            pin_verified="TBD-PINOUT",
            pad_y=3.81,
        ),
        _conn("Conn_01x03", 3, "3-pin generic connector (PH2.0-3P wheel servo, W51/W52)"),
        _conn("Conn_01x04", 4, "4-pin generic connector (GH1.25-4P optional DN4 waist USB)"),
        _conn("Conn_02x03", 6, "6-pin generic power connector (Mini-Fit Jr. 6P, W50 waist)"),
        _conn("Conn_01x08", 8, "8-pin generic signal connector (GH1.25-8P, W50 waist)"),
    ]
    lib = [
        S("kicad_symbol_lib"),
        [S("version"), S(SYM_VERSION)],
        [S("generator"), "rwc_base_a_build_lib"],
        [S("generator_version"), "10.0"],
    ] + syms
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(lib) + "\n")
    return [s[1] for s in syms]
