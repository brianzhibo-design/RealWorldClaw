"""Build lib/RWC_Power_H.kicad_sym containing only project-local symbols used by Power Board.

- Power rail symbols (VBAT_PRE, +12V_SW, +5V_PI, +5V_CORE) are derived from embedded
  power:+5V inside hardware/core-board/core-board.kicad_sch (KiCad 10, CC BY-SA 4.0).
- Diode symbols (SMF15A, SS54, BZT52C12, 1N4148W) are derived from embedded KiCad 10 2-pin diode
  symbols and locked to verified manufacturer datasheets (0 TBD-PINOUT).
- Active power symbols (SQJ409EP, TPS568230RJER) use exact package pinouts verified
  against official Vishay/TI datasheets and KiCad 10 standard footprints (0 TBD-PINOUT).
- Generic sequential connectors match KiCad 10 XT60/XT30/XH2.54/PH2.0/GH1.25 footprints.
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
                footprint="", datasheet="", desc="",
                pin_verified="verified-datasheet", step=2.54, pad_y=2.54, pin_len=2.54):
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


def _derive_from_embedded(core_board_dir, lib_id, new_name, desc=None, footprint=None,
                          datasheet=None, pin_verified=None):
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
        elif p[1] == "Datasheet" and datasheet is not None:
            p[2] = datasheet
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
        ("+5V_PI", 'Power symbol for dedicated 5 V / 8 A buck rail to Raspberry Pi 5 (derived from power:+5V)'),
        ("+5V_CORE", 'Power symbol for dedicated 5 V / 8 A buck rail to Core Board H (derived from power:+5V)'),
    ):
        syms.append(_derive_from_embedded(core_sch, "power:+5V", rail, desc=desc))

    # 2. Diode / TVS / Zener symbols derived from embedded 2-pin symbols (CC BY-SA 4.0, verified-datasheet)
    syms.append(_derive_from_embedded(
        core_sch, "Diode:SMF5V0A", "SMF15A",
        desc="15 V unidirectional TVS diode (VRWM=15 V, VBR=16.7-18.5 V, VC=24.4 V), SOD-123FL (Vishay Doc 85881)",
        footprint="Diode_SMD:D_SOD-123F",
        datasheet="https://www.vishay.com/docs/85881/smfseries.pdf",
        pin_verified="verified-datasheet",
    ))
    syms.append(_derive_from_embedded(
        core_sch, "Diode:ESD5Zxx", "SS54",
        desc="40 V 5 A surface-mount Schottky rectifier (1=K, 2=A), DO-214AB SMC (Vishay Doc 88885)",
        footprint="Diode_SMD:D_SMC",
        datasheet="https://www.vishay.com/docs/88885/ssc53l.pdf",
        pin_verified="verified-datasheet",
    ))
    syms.append(_derive_from_embedded(
        core_sch, "Diode:ESD5Zxx", "BZT52C12",
        desc="12 V 500 mW Zener gate-clamp diode (1=K, 2=A), SOD-123 (Vishay Doc 85760)",
        footprint="Diode_SMD:D_SOD-123",
        datasheet="https://www.vishay.com/docs/85760/bzt52ser.pdf",
        pin_verified="verified-datasheet",
    ))

    syms.append(_derive_from_embedded(
        core_sch, "Diode:ESD5Zxx", "1N4148W",
        desc="75 V 150 mA silicon switching diode (1=K, 2=A), SOD-123",
        footprint="Diode_SMD:D_SOD-123",
        datasheet="https://www.vishay.com/docs/85748/1n4148w.pdf",
        pin_verified="verified-datasheet",
    ))
    syms.append(_box_symbol(
        "MMBT3904", "Q", 5.08,
        left_pins=[("1", "B", "passive")],
        right_pins=[],
        top_pins=[("3", "C", "passive")],
        bot_pins=[("2", "E", "passive")],
        footprint="Package_TO_SOT_SMD:SOT-23",
        datasheet="https://www.farnell.com/datasheets/454047.pdf",
        desc="NPN transistor 40 V 200 mA (1=B, 2=E, 3=C), SOT-23",
        pin_verified="verified-datasheet",
    ))

    # 3. Vishay SQJ409EP P-channel power MOSFET (Doc 77707, PowerPAK SO-8L Single)
    #    -40 V VDS, +-20 V VGS, -60 A ID, 7.0 mohm @ -10 V; body diode D(5) -> S(1,2,3).
    #    Left=S(1,2,3), Right=D(5), Bottom=G(4). Mirror horizontally for rev-polarity Q1.
    syms.append(_box_symbol(
        "SQJ409EP", "Q", 6.35,
        left_pins=[("1", "S", "passive"), ("2", "S", "passive"), ("3", "S", "passive")],
        right_pins=[("5", "D", "passive")],
        bot_pins=[("4", "G", "input")],
        footprint="Package_SO:PowerPAK_SO-8L_Single",
        datasheet="https://www.vishay.com/docs/77707/sqj409ep.pdf",
        desc="P-ch MOSFET -40 V, -60 A, +-20 V VGS, 7.0 mohm @ -10 V, PowerPAK SO-8L (Vishay Doc 77707)",
        pin_verified="verified-datasheet",
    ))

    # 4. TI TPS568230RJER synchronous 5 V / 8 A D-CAP3 buck converter (SLVSEY5C, VQFN-20-1EP RJE)
    syms.append(_box_symbol(
        "TPS568230RJER", "U", 12.7,
        left_pins=[
            ("2", "VIN", "power_in"),
            ("3", "VIN", "passive"),
            ("4", "VIN", "passive"),
            ("5", "VIN", "passive"),
            ("12", "EN", "input"),
            ("15", "MODE", "input"),
            ("14", "FB", "input"),
            ("11", "SS", "passive"),
        ],
        right_pins=[
            ("6", "SW", "power_out"),
            ("19", "SW", "passive"),
            ("20", "SW", "passive"),
            ("1", "BST", "passive"),
            ("17", "VCC", "power_out"),
            ("9", "PGOOD", "open_collector"),
            ("10", "NC", "passive"),
            ("16", "NC", "passive"),
        ],
        bot_pins=[
            ("7", "GND", "power_in"),
            ("8", "GND", "passive"),
            ("13", "AGND", "power_in"),
            ("18", "GND", "passive"),
            ("21", "PAD", "passive"),
        ],
        footprint="Package_DFN_QFN:Texas_RJE0020A_VQFN-20-1EP_3x3mm_P0.45mm_EP0.675x0.76mm",
        datasheet="https://www.ti.com/lit/ds/symlink/tps568230.pdf",
        desc="4.5-18 V 8 A synchronous D-CAP3 buck converter, VQFN-20-1EP RJE (TI SLVSEY5C)",
        pin_verified="verified-datasheet",
        step=2.54,
        pad_y=2.54,
    ))

    # 5. Connectors with KiCad 10 footprints
    syms.append(_box_symbol(
        "Conn_01x02", "J", 5.08,
        left_pins=[("1", "Pin_1", "passive"), ("2", "Pin_2", "passive")],
        right_pins=[],
        footprint="Connector_AMASS:AMASS_XT30U-M_1x02_P5.0mm_Vertical",
        desc="2-pin power/switch connector (XT60 / XT30 / XH2.54-2P per instance)",
        pin_verified="generic-connector-draft",
    ))
    syms.append(_box_symbol(
        "Conn_01x04", "J", 5.08,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 5)],
        right_pins=[],
        footprint="Connector_JST:JST_PH_B4B-PH-K_1x04_P2.00mm_Vertical",
        desc="4-pin connector (PH2.0 power button / XH2.54 E-STOP per instance, draft pin order)",
        pin_verified="generic-connector-draft",
    ))
    for n, fp, desc in (
        (3, "Connector_JST:JST_GH_BM03B-GHS-TBT_1x03-1MP_P1.25mm_Vertical",
         "3-pin JST GH 1.25 mm vertical header with MP tabs (W07b, draft pin order)"),
        (4, "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
         "4-pin JST GH 1.25 mm vertical header with MP tabs (W07, draft pin order)"),
    ):
        syms.append(_box_symbol(
            "Conn_01x%02d_MountingPin" % n, "J", 5.08,
            left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, n + 1)],
            right_pins=[],
            bot_pins=[("MP", "MountPin", "passive")],
            footprint=fp,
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
