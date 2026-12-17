"""Build lib/RWC_Port_AB.kicad_sym containing only symbols used by A/B 15-pin Port Boards.

- Isolated power symbols (A_12V, A_5V, A_GND, B_12V, B_5V, B_GND) are derived from
  embedded power:+5V / power:GND inside hardware/core-board/*.kicad_sch (CC BY-SA 4.0)
  so A-side (host PCB) and B-side (module PCB) remain electrically separate net domains.
- SMF15A is derived from embedded Diode:SMF5V0A (TBD-PINOUT / TBD_VERIFY_BEFORE_LAYOUT).
- H_Pogo_15P_A, H_Pad_15P_B, SW_Micro_NC_D2F, and DS28E07 are clean rectangular functional
  drafts marked Pin_Verified="TBD-PINOUT" and Footprint="TBD_VERIFY_BEFORE_LAYOUT".
- Conn_02x03, Conn_01x08, and Conn_01x10_MountingPin are generic draft connectors.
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

# Provisional 15-pin H-interface mapping (PR-001 3.1 leaves pins unnumbered; freeze w/ CAD/PCB).
# (pin_num, pin_name, tier_note)
H15_PINS = [
    ("1", "P12V_1", "Tier2 mid-mate, Mill-Max 0853-0"),
    ("2", "P12V_2", "Tier2 mid-mate, Mill-Max 0853-0"),
    ("3", "P5V", "Tier2 mid-mate, Mill-Max 0853-0"),
    ("4", "GND_1", "Tier1 first-mate, 0853-0 + P08 0.5 mm target"),
    ("5", "GND_2", "Tier1 first-mate, 0853-0 + P08 0.5 mm target"),
    ("6", "GND_3", "Tier1 first-mate, 0853-0 + P08 0.5 mm target"),
    ("7", "BUS", "Tier2, 0907-1 long (1-wire 1 Mbps TTL servo bus)"),
    ("8", "SPARE", "Tier2, 0907-1 long (unused NC per PR-001 3.1)"),
    ("9", "ID", "Tier2, 0907-1 long (1-Wire DS28E07)"),
    ("10", "DET", "Tier3 last-mate/first-break, 0907-0 short"),
    ("11", "I2C_SDA", "Tier2, 0907-1 long"),
    ("12", "I2C_SCL", "Tier2, 0907-1 long"),
    ("13", "USB_DP", "Tier2, 0907-1 long"),
    ("14", "USB_DN", "Tier2, 0907-1 long"),
    ("15", "USB_GND", "Tier2, 0907-1 long (isolated from GND)"),
]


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
    n_side = max(len(left_pins), len(right_pins), 1)
    span_y = (n_side - 1) * step
    half_h = round((span_y / 2.0 + pad_y) / 1.27) * 1.27
    if top_pins or bot_pins:
        half_h = max(half_h, 5.08)
    y_top, y_bot = half_h, -half_h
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
    """Write lib/RWC_Port_AB.kicad_sym and return list of symbol names."""
    syms = []

    # 1. Separate A-side and B-side global power symbols (CC BY-SA 4.0)
    for base, name, desc in (
        ("power:+5V", "A_12V", "A-side host port board 12 V rail (derived from power:+5V)"),
        ("power:+5V", "A_5V", "A-side host port board 5 V rail (derived from power:+5V)"),
        ("power:GND", "A_GND", "A-side host port board power GND (derived from power:GND)"),
        ("power:+5V", "B_12V", "B-side module pad board 12 V rail (derived from power:+5V)"),
        ("power:+5V", "B_5V", "B-side module pad board 5 V rail (derived from power:+5V)"),
        ("power:GND", "B_GND", "B-side module pad board power GND (derived from power:GND)"),
    ):
        syms.append(_derive_from_embedded(core_board_dir, base, name, desc=desc))

    # 2. SMF15A TVS (CC BY-SA 4.0, TBD-PINOUT)
    syms.append(_derive_from_embedded(
        core_board_dir, "Diode:SMF5V0A", "SMF15A",
        desc="15 V unidirectional TVS diode placeholder (TBD-PINOUT: verify standoff/clamping & polarity)",
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        pin_verified="TBD-PINOUT",
    ))

    # 3. 15-pin H-interface spring-pin array (A-side) and mating ENIG pad array (B-side)
    pin_tuples = [(n, nm, "passive") for n, nm, _ in H15_PINS]
    syms.append(_box_symbol(
        "H_Pogo_15P_A", "PA", 10.16,
        left_pins=pin_tuples, right_pins=[],
        desc="A-side 15-pin H-interface pogo array (6x 0853-0 + 8x 0907-1 + 1x 0907-0; PROVISIONAL pinout)",
        pin_verified="TBD-PINOUT", step=3.81, pad_y=2.54,
    ))
    syms.append(_box_symbol(
        "H_Pad_15P_B", "PB", 10.16,
        left_pins=[], right_pins=pin_tuples,
        desc="B-side 15-pin H-interface ENIG pad array (+0.5 mm P08 copper target on GND_1..3; PROVISIONAL)",
        pin_verified="TBD-PINOUT", step=3.81, pad_y=2.54,
    ))

    # 4. Pre-break NC microswitch (P07 D2F class, TBD-PINOUT)
    syms.append(_box_symbol(
        "SW_Micro_NC_D2F", "SW", 6.35,
        left_pins=[("1", "COM", "passive")],
        right_pins=[("2", "NC", "passive"), ("3", "NO", "passive")],
        desc="Subminiature NC pre-break microswitch (P07 D2F 5.8x12.8 class; TBD-PINOUT: verify terminal order)",
        pin_verified="TBD-PINOUT", step=5.08, pad_y=2.54,
    ))

    # 5. DS28E07 1-Wire 1 Kb EEPROM (optional on-plug ID footprint, TBD-PINOUT)
    syms.append(_box_symbol(
        "DS28E07", "U", 6.35,
        left_pins=[("1", "IO", "bidirectional")],
        right_pins=[],
        bot_pins=[("2", "GND", "power_in")],
        desc="1-Wire 1 Kb EEPROM functional placeholder (TBD-PINOUT: select TSOC-6/TDFN-6/TO-92 PDF)",
        pin_verified="TBD-PINOUT",
    ))

    # 6. Generic cable-side connectors / solder-pad headers (draft pin order)
    syms.append(_box_symbol(
        "Conn_02x03", "J", 6.35,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 7)],
        right_pins=[],
        desc="6-pin power solder-pad bank matching Mini-Fit Jr. 6P (draft pin order; PR-001 3.1 unnumbered)",
        pin_verified="generic-connector-draft",
    ))
    syms.append(_box_symbol(
        "Conn_01x08", "J", 6.35,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 9)],
        right_pins=[],
        desc="8-pin signal solder-pad bank matching GH1.25-8P module harness M (draft pin order)",
        pin_verified="generic-connector-draft",
    ))
    syms.append(_box_symbol(
        "Conn_01x10_MountingPin", "J", 6.35,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 11)],
        right_pins=[],
        bot_pins=[("MP", "MountPin", "passive")],
        desc="GH1.25-10P signal connector with shield tabs matching Core Board H J10B-J13B (draft pin order)",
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
