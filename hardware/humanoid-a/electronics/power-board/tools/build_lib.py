"""Build lib/RWC_Power_H.kicad_sym containing only project-local symbols used by Power Board.

- Power rail symbols (VBAT_PRE, +12V_SW, +5V_PI, +5V_CORE) are derived from embedded
  power:+5V inside hardware/core-board/core-board.kicad_sch (KiCad 10, CC BY-SA 4.0).
- Diode draft symbols (SMF15A, D_Schottky_Power, D_Zener_12V) are derived from embedded
  Diode:SMF5V0A / Diode:ESD5Zxx and tagged TBD-PINOUT / TBD_VERIFY_BEFORE_LAYOUT.
- New active symbols (PMOS_PWR, BUCK_5V_SYNC) are clean rectangular functional drafts
  with Pin_Verified="TBD-PINOUT" and Footprint="TBD_VERIFY_BEFORE_LAYOUT" so nobody can
  fabricate a PCB from unverified package pin numbers.
- Generic sequential connectors (Conn_01x02, Conn_01x03, Conn_01x04) use draft pin order.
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
from sexp import Sym, dump, find_all  # noqa: E402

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
                footprint="TBD_VERIFY_BEFORE_LAYOUT", datasheet="", desc="",
                pin_verified="TBD-PINOUT", step=2.54, pad_y=2.54, pin_len=2.54):
    """Build a crisp rectangular KiCad 10 symbol with pins on a 1.27/2.54 mm grid."""
    n_side = max(len(left_pins), len(right_pins), 1)
    span_y = (n_side - 1) * step
    half_h = round((span_y / 2.0 + pad_y) / 1.27) * 1.27
    if top_pins or bot_pins:
        half_h = max(half_h, 5.08)
    y_top = half_h
    y_bot = -half_h
    pins_node = [S("symbol"), name + "_1_1"]
    l_start = (len(left_pins) - 1) * step / 2.0
    for i, (pnum, pname, etype) in enumerate(left_pins):
        py = round((l_start - i * step) / 1.27) * 1.27
        pins_node.append(_pin(pnum, pname, etype, -half_w - pin_len, py, 0, pin_len))
    r_start = (len(right_pins) - 1) * step / 2.0
    for i, (pnum, pname, etype) in enumerate(right_pins):
        py = round((r_start - i * step) / 1.27) * 1.27
        pins_node.append(_pin(pnum, pname, etype, half_w + pin_len, py, 180, pin_len))
    t_start = -(len(top_pins) - 1) * step / 2.0
    for i, (pnum, pname, etype) in enumerate(top_pins):
        px = round((t_start + i * step) / 1.27) * 1.27
        pins_node.append(_pin(pnum, pname, etype, px, y_top + pin_len, 270, pin_len))
    b_start = -(len(bot_pins) - 1) * step / 2.0
    for i, (pnum, pname, etype) in enumerate(bot_pins):
        px = round((b_start + i * step) / 1.27) * 1.27
        pins_node.append(_pin(pnum, pname, etype, px, y_bot - pin_len, 90, pin_len))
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
        _prop("Reference", ref, -half_w, y_top + 1.27, hide=False, just="left"),
        _prop("Value", name, -half_w, y_bot - 2.54, hide=False, just="left"),
        _prop("Footprint", footprint, 0, y_bot - 5.08, hide=True),
        _prop("Datasheet", datasheet, 0, y_bot - 5.08, hide=True),
        _prop("Description", desc, 0, y_bot - 5.08, hide=True),
        _prop("Pin_Verified", pin_verified, 0, y_bot - 5.08, hide=True),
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


def build(out_path, core_board_dir):
    """Write lib/RWC_Power_H.kicad_sym and return list of symbol names."""
    core_sch = core_board_dir
    syms = []

    # 1. Global power symbols derived from power:+5V (CC BY-SA 4.0)
    for rail, desc in (
        ("VBAT_PRE", 'Power symbol for pre-E-STOP switched battery rail (9.0-12.6 V, derived from power:+5V)'),
        ("+12V_SW", 'Power symbol for post-E-STOP switched 12 V rail to Core Board H (derived from power:+5V)'),
        ("+5V_PI", 'Power symbol for dedicated 5 V / >=6 A buck rail to Raspberry Pi 5 (derived from power:+5V)'),
        ("+5V_CORE", 'Power symbol for dedicated 5 V / >=8 A buck rail to Core Board H (derived from power:+5V)'),
    ):
        syms.append(_derive_from_embedded(core_sch, "power:+5V", rail, desc=desc))

    # 2. Diode / TVS / Zener symbols derived from embedded 2-pin symbols (CC BY-SA 4.0, TBD-PINOUT)
    syms.append(_derive_from_embedded(
        core_sch, "Diode:SMF5V0A", "SMF15A",
        desc="15 V unidirectional TVS diode placeholder (TBD-PINOUT: verify standoff/clamping & polarity)",
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        pin_verified="TBD-PINOUT",
    ))
    syms.append(_derive_from_embedded(
        core_sch, "Diode:ESD5Zxx", "D_Schottky_Power",
        desc="High-current Schottky blocking/freewheel diode (1=K, 2=A; TBD-PINOUT: select part & package)",
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        pin_verified="TBD-PINOUT",
    ))
    syms.append(_derive_from_embedded(
        core_sch, "Diode:ESD5Zxx", "D_Zener_12V",
        desc="12 V Zener gate-clamp diode (1=K, 2=A; TBD-PINOUT: verify Vz & package against PDF)",
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        pin_verified="TBD-PINOUT",
    ))

    # 3. High-current P-channel MOSFET functional draft (1=S, 2=G, 3=D; TBD-PINOUT)
    #    Body diode points D -> S. Left=S (1), Right=D (3), Bottom=G (2).
    #    For reverse-polarity protection (Q1), mirror horizontally so D faces battery input.
    syms.append(_box_symbol(
        "PMOS_PWR", "Q", 6.35,
        left_pins=[("1", "S", "passive")],
        right_pins=[("3", "D", "passive")],
        bot_pins=[("2", "G", "input")],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        desc="High-current P-ch MOSFET functional placeholder (>=40 V, >=60 A, RDS(on)<=5 mohm; TBD-PINOUT)",
        pin_verified="TBD-PINOUT",
    ))

    # 4. High-current synchronous 5 V buck converter functional draft (TBD-PINOUT)
    syms.append(_box_symbol(
        "BUCK_5V_SYNC", "U", 11.43,
        left_pins=[
            ("1", "VIN", "power_in"),
            ("2", "EN", "input"),
            ("3", "COMP", "passive"),
            ("4", "FB", "input"),
        ],
        right_pins=[
            ("5", "SW", "power_out"),
            ("6", "BOOT", "passive"),
            ("7", "PG", "open_collector"),
        ],
        bot_pins=[
            ("8", "GND", "power_in"),
            ("9", "EPAD", "passive"),
        ],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        desc="Synchronous buck converter functional placeholder (9-12.6 V to 5 V; TBD-PINOUT: select IC & PDF)",
        pin_verified="TBD-PINOUT",
        step=5.08,
        pad_y=2.54,
    ))

    # 5. Generic sequential connectors actually used (draft pin order)
    for n, desc in (
        (2, "Generic 1x02 connector (draft pin order)"),
        (3, "Generic 1x03 connector (draft pin order)"),
        (4, "Generic 1x04 connector (draft pin order)"),
    ):
        syms.append(_box_symbol(
            "Conn_01x%02d" % n, "J", 5.08,
            left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, n + 1)],
            right_pins=[],
            footprint="TBD_VERIFY_BEFORE_LAYOUT",
            desc=desc,
            pin_verified="generic-connector-draft",
        ))

    root = [
        S("kicad_symbol_lib"),
        [S("version"), S(SYM_VERSION)],
        [S("generator"), "kicad_symbol_editor"],
        [S("generator_version"), "10.0"],
    ] + syms

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(root) + "\n")
    return [s[1] for s in syms]
