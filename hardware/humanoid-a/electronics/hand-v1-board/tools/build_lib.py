"""Build lib/RWC_Hand_V1.kicad_sym containing only symbols used by RWC-H1A Hand V1 Board.

- +12V is derived from embedded power:+5V in hardware/core-board/ (CC BY-SA 4.0).
- SMF15A is derived from embedded Diode:SMF5V0A in hardware/core-board/ (CC BY-SA 4.0, TBD-PINOUT).
- DS28E07 is copied read-only from port-boards-ab/lib/RWC_Port_AB.kicad_sym (TBD-PINOUT).
- MCU_SMART_I2C, PRESS_VAC_SENSOR, NMOS_PWR, D_FLYBACK are clean functional placeholders
  marked TBD-PINOUT (bom.md leaves V1 MCU, vacuum sensor, MOSFET, and diode models un-frozen).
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


def _box_symbol(name, ref, half_w, left_pins, right_pins, top_pins=(), bot_pins=(),
                desc="", pin_verified="TBD-PINOUT", step=2.54, pad_y=2.54, pin_len=2.54):
    n_side = max(len(left_pins), len(right_pins), 1)
    half_h = round(((n_side - 1) * step / 2.0 + pad_y) / 1.27) * 1.27
    if top_pins or bot_pins:
        half_h = max(half_h, 5.08)
    y_top, y_bot = half_h, -half_h
    pn = [S("symbol"), name + "_1_1"]
    ls = (len(left_pins) - 1) * step / 2.0
    for i, (a, b, c) in enumerate(left_pins):
        pn.append(_pin(a, b, c, -half_w - pin_len, round((ls - i * step) / 1.27) * 1.27, 0))
    rs = (len(right_pins) - 1) * step / 2.0
    for i, (a, b, c) in enumerate(right_pins):
        pn.append(_pin(a, b, c, half_w + pin_len, round((rs - i * step) / 1.27) * 1.27, 180))
    ts = -(len(top_pins) - 1) * step / 2.0
    for i, (a, b, c) in enumerate(top_pins):
        pn.append(_pin(a, b, c, round((ts + i * step) / 1.27) * 1.27, y_top + pin_len, 270))
    bs = -(len(bot_pins) - 1) * step / 2.0
    for i, (a, b, c) in enumerate(bot_pins):
        pn.append(_pin(a, b, c, round((bs + i * step) / 1.27) * 1.27, y_bot - pin_len, 90))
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
        _prop("Reference", ref, -half_w, y_top + 1.27, hide=False, just="left"),
        _prop("Value", name, -half_w, y_bot - 2.54, hide=False, just="left"),
        _prop("Footprint", "TBD_VERIFY_BEFORE_LAYOUT", 0, y_bot - 5.08),
        _prop("Datasheet", "", 0, y_bot - 5.08),
        _prop("Description", desc, 0, y_bot - 5.08),
        _prop("Pin_Verified", pin_verified, 0, y_bot - 5.08),
        body, pn,
    ]


def _derive(cb, lid, new_name, desc, footprint=None, pv=None):
    sym = load_from_embedded(cb, lid).node
    old = lid.split(":", 1)[1]
    sym[1] = new_name
    for sub in find_all(sym, "symbol"):
        if sub[1].startswith(old + "_"):
            sub[1] = new_name + sub[1][len(old):]
    for p in find_all(sym, "property"):
        if p[1] == "Value":
            p[2] = new_name
        elif p[1] == "Description":
            p[2] = desc
        elif p[1] == "Footprint" and footprint is not None:
            p[2] = footprint
    if pv is not None:
        idx = next(i for i, x in enumerate(sym) if isinstance(x, list) and x and x[0] == "symbol")
        sym.insert(idx, _prop("Pin_Verified", pv))
    return sym


def _copy(path, name):
    for s in find_all(parse(open(path, encoding="utf-8").read()), "symbol"):
        if s[1] == name:
            return copy.deepcopy(s)
    raise KeyError(name)


def _conn(name, n, desc):
    return _box_symbol(
        name, "J", 2.54,
        [(str(i), "Pin_%d" % i, "passive") for i in range(1, n + 1)],
        (), desc=desc, pin_verified="generic-connector-draft",
    )


def build(out_path, core_board_dir):
    port_ab = os.path.normpath(os.path.join(HERE, "..", "..", "port-boards-ab", "lib", "RWC_Port_AB.kicad_sym"))
    syms = [
        _derive(core_board_dir, "power:+5V", "+12V",
                "V1 hand 12 V rail (derived from power:+5V)", pv="verified-core-board-lib"),
        _derive(core_board_dir, "Diode:SMF5V0A", "SMF15A",
                "15 V TVS placeholder (derived from Diode:SMF5V0A)",
                footprint="TBD_VERIFY_BEFORE_LAYOUT", pv="TBD-PINOUT"),
        _copy(port_ab, "DS28E07"),
        _box_symbol(
            "MCU_SMART_I2C", "U", 12.7,
            left_pins=[
                ("1", "SCL_HOST", "input"), ("2", "SDA_HOST", "bidirectional"),
                ("3", "NRST", "input"), ("4", "SWDIO", "bidirectional"),
                ("5", "SWCLK", "input"), ("6", "ADC_VAC", "input"),
                ("7", "ADC_NTC", "input"),
            ],
            right_pins=[
                ("8", "PUMP_EN", "output"), ("9", "VALVE_EN", "output"),
                ("10", "LOC_SCL", "output"), ("11", "LOC_SDA", "bidirectional"),
                ("12", "STAT_LED", "output"),
            ],
            top_pins=[("13", "VDD", "power_in")],
            bot_pins=[("14", "GND", "power_in")],
            desc="Smart-module MCU placeholder (I2C slave 0x40, STM32G030-class; model/fw TBD)",
            pin_verified="TBD-PINOUT", pad_y=3.81,
        ),
        _box_symbol(
            "PRESS_VAC_SENSOR", "U", 10.16,
            left_pins=[("1", "VDD", "power_in"), ("2", "GND", "power_in")],
            right_pins=[("3", "VOUT", "output")],
            desc="Gauge vacuum sensor placeholder (-100..0 kPa, XGZP6847A-class; model TBD)",
            pin_verified="TBD-PINOUT", pad_y=2.54,
        ),
        _box_symbol(
            "NMOS_PWR", "Q", 5.08,
            left_pins=[("1", "G", "input")],
            right_pins=[],
            top_pins=[("2", "D", "passive")],
            bot_pins=[("3", "S", "passive")],
            desc="Logic-level N-MOSFET placeholder (>=3 A, >=30 V, e.g. AO3400A; verify PDF)",
            pin_verified="TBD-PINOUT", pad_y=2.54,
        ),
        _box_symbol(
            "D_FLYBACK", "D", 3.81,
            left_pins=[], right_pins=[],
            top_pins=[("1", "K", "passive")],
            bot_pins=[("2", "A", "passive")],
            desc="Schottky flyback diode placeholder (>=3 A, >=40 V, e.g. SS34; verify PDF)",
            pin_verified="TBD-PINOUT", pad_y=2.54,
        ),
        _conn("Conn_01x02", 2, "2-pin generic connector (pump / NO valve / NTC)"),
        _conn("Conn_01x04", 4, "4-pin generic connector (GH1.25-4P SWD debug)"),
        _conn("Conn_02x03", 6, "6-pin generic power connector (Mini-Fit Jr. 6P wrist)"),
        _conn("Conn_01x08", 8, "8-pin generic signal connector (GH1.25-8P wrist)"),
    ]
    lib = [
        S("kicad_symbol_lib"), [S("version"), S(SYM_VERSION)],
        [S("generator"), "rwc_hand_v1_build_lib"], [S("generator_version"), "10.0"],
    ] + syms
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(lib) + "\n")
    return [s[1] for s in syms]
