"""Build lib/RWC_Core_H.kicad_sym containing only project-local symbols used by Core Board H.

- 74LVC1G74 and MAX809S are copied verbatim from hardware/core-board/lib/RWC_Core.kicad_sym
  (originally derived from KiCad 10 symbol libraries, CC BY-SA 4.0).
- New IC symbols not present in hardware/core-board/ are built as clean rectangular draft
  symbols with Pin_Verified="TBD-PINOUT" and Footprint="TBD_VERIFY_BEFORE_LAYOUT" so nobody
  can fabricate a PCB from unverified package pin numbers.
- Generic connectors, SMF15A (derived from SMF5V0A), and +12V power symbol (derived from +5V)
  use standard sequential passive/power geometry.
"""
import copy
import os

from sexp import Sym, dump, find, find_all, parse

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
                footprint="", datasheet="", desc="", pin_verified="TBD-PINOUT",
                step=2.54, pad_y=2.54, pin_len=2.54):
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


def _extract_sym(path, target):
    with open(path, encoding="utf-8") as f:
        tree = parse(f.read())
    ls = find(tree, "lib_symbols") or tree
    for sym in find_all(ls, "symbol"):
        if sym[1] == target:
            return copy.deepcopy(sym)
    raise KeyError("%s not in %s" % (target, path))


def _derive_from_embedded(sch_path, lib_id, new_name, desc=None, footprint=None, pin_verified=None):
    sym = _extract_sym(sch_path, lib_id)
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
    """Write lib/RWC_Core_H.kicad_sym and return list of symbol names."""
    rwc_core_sym = os.path.join(core_board_dir, "lib", "RWC_Core.kicad_sym")
    core_sch = os.path.join(core_board_dir, "core-board.kicad_sch")

    syms = []

    # 1. Copied verbatim from hardware/core-board/lib/RWC_Core.kicad_sym (CC BY-SA 4.0)
    for name in ("74LVC1G74", "MAX809S"):
        syms.append(_extract_sym(rwc_core_sym, name))

    # 2. +12V power symbol derived from power:+5V, SMF15A derived from Diode:SMF5V0A
    syms.append(_derive_from_embedded(
        core_sch, "power:+5V", "+12V",
        desc="Power symbol creates a global label with name \"+12V\" (derived from power:+5V)",
    ))
    syms.append(_derive_from_embedded(
        core_sch, "Diode:SMF5V0A", "SMF15A",
        desc="15V unidirectional TVS diode, SOD-123FL (verify standoff/clamping before layout)",
        footprint="Diode_SMD:D_SOD-123F",
        pin_verified="TBD-PINOUT",
    ))

    # 3. Single tri-state buffer (matches SN74LVC1G126DBV / TI SOT-23-5; mark TBD-PINOUT
    #    until primary PDF pinout is checked directly)
    syms.append(_box_symbol(
        "SN74LVC1G126", "U", 7.62,
        left_pins=[("2", "A", "input"), ("1", "OE", "input")],
        right_pins=[("4", "Y", "tri_state")],
        top_pins=[("5", "VCC", "power_in")],
        bot_pins=[("3", "GND", "power_in")],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        datasheet="https://www.ti.com/lit/ds/symlink/sn74lvc1g126.pdf",
        desc="Single bus buffer gate with 3-state output, active-high OE (TBD-PINOUT: verify PDF)",
        pin_verified="TBD-PINOUT",
    ))

    # 4. TPS2557DRB (5 V 1.2 A adjustable eFuse, SON-8 + PowerPAD; TBD-PINOUT)
    syms.append(_box_symbol(
        "TPS2557DRB", "U", 10.16,
        left_pins=[("2", "IN", "power_in"), ("3", "IN", "passive"),
                   ("4", "EN", "input"), ("5", "ILIM", "passive")],
        right_pins=[("6", "OUT", "power_out"), ("7", "OUT", "passive"),
                    ("8", "~{FAULT}", "open_collector")],
        bot_pins=[("1", "GND", "power_in"), ("9", "PAD", "passive")],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        datasheet="https://www.ti.com/lit/ds/symlink/tps2557.pdf",
        desc="5V adjustable current-limit switch 0.5-5A, active-high EN, SON-8 (TBD-PINOUT: verify SLVS845)",
        pin_verified="TBD-PINOUT",
    ))

    # 5. TPS25982RGE (12 V 8 A eFuse, 24-pin VQFN-RGE; functional draft pins, TBD-PINOUT)
    syms.append(_box_symbol(
        "TPS25982", "U", 12.7,
        left_pins=[
            ("1", "IN", "power_in"),
            ("2", "EN/UVLO", "input"),
            ("3", "OVP", "input"),
            ("4", "ILM", "passive"),
            ("5", "DVDT", "passive"),
            ("6", "ITIMER", "passive"),
        ],
        right_pins=[
            ("7", "OUT", "power_out"),
            ("8", "~{FLT}", "open_collector"),
            ("9", "PGTH", "input"),
            ("10", "IMON", "output"),
            ("11", "SWEN", "input"),
            ("12", "TMP", "passive"),
        ],
        bot_pins=[("13", "GND", "power_in"), ("14", "EPAD", "passive")],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        datasheet="https://www.ti.com/lit/ds/symlink/tps25982.pdf",
        desc="12V 2.7-24V 15A eFuse functional placeholder (TBD-PINOUT: 24-pin VQFN-RGE, verify SLVSEW5)",
        pin_verified="TBD-PINOUT",
    ))

    # 6. TS3USB221DRC (USB 2.0 1:2 switch, 10-pin VSON; TBD-PINOUT)
    syms.append(_box_symbol(
        "TS3USB221DRC", "U", 10.16,
        left_pins=[
            ("8", "D+", "bidirectional"),
            ("7", "D-", "bidirectional"),
            ("9", "S", "input"),
            ("6", "~{OE}", "input"),
        ],
        right_pins=[
            ("1", "1D+", "bidirectional"),
            ("2", "1D-", "bidirectional"),
            ("3", "2D+", "bidirectional"),
            ("4", "2D-", "bidirectional"),
        ],
        top_pins=[("10", "VCC", "power_in")],
        bot_pins=[("5", "GND", "power_in")],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        datasheet="https://www.ti.com/lit/ds/symlink/ts3usb221.pdf",
        desc="High-speed USB 2.0 1:2 switch, active-low ~OE, VSON-10 (TBD-PINOUT: verify PDF)",
        pin_verified="TBD-PINOUT",
    ))

    # 7. USB2514B (4-port USB 2.0 hub, 36-pin SQFN; functional draft pins, TBD-PINOUT)
    syms.append(_box_symbol(
        "USB2514B", "U", 15.24,
        left_pins=[
            ("1", "USBDP_UP", "bidirectional"),
            ("2", "USBDM_UP", "bidirectional"),
            ("3", "VBUS_DET", "input"),
            ("4", "~{RESET}", "input"),
            ("5", "XTALIN", "input"),
            ("6", "XTALOUT", "output"),
            ("7", "RBIAS", "passive"),
            ("8", "CFG_SEL0", "input"),
            ("9", "CFG_SEL1", "input"),
            ("10", "LOCAL_PWR", "input"),
        ],
        right_pins=[
            ("11", "USBDP_DN1", "bidirectional"),
            ("12", "USBDM_DN1", "bidirectional"),
            ("13", "USBDP_DN2", "bidirectional"),
            ("14", "USBDM_DN2", "bidirectional"),
            ("15", "USBDP_DN3", "bidirectional"),
            ("16", "USBDM_DN3", "bidirectional"),
            ("17", "USBDP_DN4", "bidirectional"),
            ("18", "USBDM_DN4", "bidirectional"),
            ("19", "NON_REM1", "input"),
            ("20", "CRFILT", "passive"),
        ],
        top_pins=[("21", "VDD33", "power_in"), ("22", "VDDA33", "power_in"),
                  ("23", "PLLFILT", "passive")],
        bot_pins=[("24", "VSS_EP", "power_in")],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        datasheet="https://www.microchip.com/en-us/product/usb2514b",
        desc="4-port USB 2.0 hub functional placeholder (TBD-PINOUT: 36-pin SQFN, verify DS00001692)",
        pin_verified="TBD-PINOUT",
    ))

    # 8. 24 MHz crystal (4-pad SMD, TBD-PINOUT)
    syms.append(_box_symbol(
        "Crystal_24MHz_GND24", "Y", 6.35,
        left_pins=[("1", "X1", "passive")],
        right_pins=[("3", "X2", "passive")],
        bot_pins=[("2", "GND", "passive"), ("4", "GND", "passive")],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        desc="24 MHz 4-pad SMD crystal for USB2514B (verify padout and load cap against part)",
        pin_verified="TBD-PINOUT",
    ))

    # 9. Generic connectors actually used
    for n, desc in (
        (2, "Generic 1x02 connector (draft pin order)"),
        (3, "Generic 1x03 connector (draft pin order)"),
        (4, "Generic 1x04 connector (draft pin order)"),
        (6, "Generic 1x06 connector (draft pin order)"),
    ):
        syms.append(_box_symbol(
            "Conn_01x%02d" % n, "J", 5.08,
            left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, n + 1)],
            right_pins=[],
            footprint="TBD_VERIFY_BEFORE_LAYOUT",
            desc=desc,
            pin_verified="generic-connector-draft",
        ))

    syms.append(_box_symbol(
        "Conn_02x03", "J", 6.35,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 7)],
        right_pins=[],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        desc="Mini-Fit Jr. 6P (2x3) port power connector (draft pin order; PR-001 3.1 unnumbered)",
        pin_verified="generic-connector-draft",
    ))

    syms.append(_box_symbol(
        "Conn_01x10_MountingPin", "J", 6.35,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 11)],
        right_pins=[],
        bot_pins=[("MP", "MountPin", "passive")],
        footprint="TBD_VERIFY_BEFORE_LAYOUT",
        desc="GH1.25-10P port signal connector with shield tabs (draft pin order; PR-001 3.1 unnumbered)",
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
