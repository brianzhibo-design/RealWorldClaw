"""Build lib/RWC_Core_H.kicad_sym and project-local 2-EP footprint for Core Board H.

- 74LVC1G74 and MAX809S are copied verbatim from hardware/core-board/lib/RWC_Core.kicad_sym
  (originally derived from KiCad 10 symbol libraries, CC BY-SA 4.0).
- +12V power symbol and SMF15A are derived from embedded KiCad 10 symbols in
  hardware/core-board/core-board.kicad_sch (CC BY-SA 4.0).
- All 7 previously TBD-PINOUT parts are locked to verified manufacturer datasheets with
  complete package pinouts and KiCad 10 footprints (0 TBD-PINOUT):
    * SMF15A (Vishay Doc 85881, SOD-123FL)
    * SN74LVC1G126DBVR (TI SCES224, SOT-23-5)
    * TPS2557DRBR (TI SLVS931, VSON-8 + PowerPAD)
    * TPS259824LNRGER (TI SLVSEI3D, VQFN-24-2EP: Pad 25=IN, Pad 26=GND)
    * TS3USB221DRCR (TI SCDS220, VSON-10 + EPAD)
    * USB2514B-AEZC (Microchip DS00001692C, 36-pin SQFN + VSS EPAD)
    * ABM8-24.000MHZ-B2-T (Abracon 24 MHz CL=18 pF, 3225 4-pad)
- Generic connectors match KiCad 10 JST GH (with MP anchor pin), XT30, and Mini-Fit Jr. 6P
  footprints; H-interface 15-pin signal order remains draft pending A-side port-board freeze.
"""
import copy
import os
import sys

sys.dont_write_bytecode = True

from sexp import Sym, dump, find, find_all, parse  # noqa: E402

S = Sym
SYM_VERSION = "20251024"
TPS25982_FP_NAME = "Texas_RGE0024_TPS25982_VQFN-24-2EP_4x4mm"
TPS25982_FP_ID = "RWC_Core_H:" + TPS25982_FP_NAME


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
                footprint="", datasheet="", desc="", pin_verified="verified-datasheet",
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


def _derive_from_embedded(sch_path, lib_id, new_name, desc=None, footprint=None,
                          datasheet=None, pin_verified=None):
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
        elif p[1] == "Datasheet" and datasheet is not None:
            p[2] = datasheet
    if pin_verified is not None:
        idx = next(i for i, x in enumerate(sym) if isinstance(x, list) and x and x[0] == "symbol")
        sym.insert(idx, _prop("Pin_Verified", pin_verified, 0, 0, hide=True))
    return sym


def write_tps25982_footprint(pretty_dir):
    """Write an original CERN-OHL-W-2.0 KiCad 10 VQFN-24-2EP footprint for TPS25982.

    TI SLVSEI3D specifies TWO isolated exposed pads on the 4x4 mm RGE0024 package:
      - Pad 25 (Thermal Pad 1): tied to IN (pins 1, 2, 3, 16)
      - Pad 26 (Thermal Pad 2): tied to GND (pins 4, 5, 14)
    Using a single-EP GND footprint would dead-short +12V IN to GND. Exact land-pattern
    copper/paste geometry must still be verified against TI SLVSEI3D before PCB layout.
    """
    os.makedirs(pretty_dir, exist_ok=True)
    fp_path = os.path.join(pretty_dir, TPS25982_FP_NAME + ".kicad_mod")
    lines = [
        '(footprint "%s"' % TPS25982_FP_NAME,
        '\t(version 20260206)',
        '\t(generator "rwc_core_h_build_lib")',
        '\t(layer "F.Cu")',
        '\t(descr "TI TPS25982 RGE0024 VQFN-24-2EP 4x4mm P0.5mm (Pad 25=IN, Pad 26=GND per SLVSEI3D; verify exact land pattern and stencil against TI SLVSEI3D before PCB layout)")',
        '\t(tags "VQFN-24-2EP 4x4mm P0.5mm TPS25982")',
        '\t(property "Reference" "REF**"',
        '\t\t(at 0 -3.2 0)',
        '\t\t(layer "F.SilkS")',
        '\t\t(effects (font (size 1 1) (thickness 0.15)))',
        '\t)',
        '\t(property "Value" "%s"' % TPS25982_FP_NAME,
        '\t\t(at 0 3.2 0)',
        '\t\t(layer "F.Fab")',
        '\t\t(effects (font (size 1 1) (thickness 0.15)))',
        '\t)',
        '\t(attr smd)',
        '\t(duplicate_pad_numbers_are_jumpers no)',
        '\t(fp_rect (start -2 -2) (end 2 2) (stroke (width 0.1) (type solid)) (fill none) (layer "F.Fab"))',
        '\t(fp_rect (start -2.65 -2.65) (end 2.65 2.65) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))',
        '\t(fp_circle (center -2.35 -1.65) (end -2.2 -1.65) (stroke (width 0.15) (type solid)) (fill solid) (layer "F.SilkS"))',
    ]
    # 24 perimeter leads: 4x4 mm body, 0.5 mm pitch (6 leads per side, centered at +-1.95 mm)
    # Left (1..6, top to bottom), Bottom (7..12, left to right), Right (13..18, bottom to top), Top (19..24, right to left)
    for i in range(6):
        y = -1.25 + i * 0.5
        lines.append('\t(pad "%d" smd roundrect (at -1.95 %.2f) (size 0.8 0.25) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25))' % (i + 1, y))
    for i in range(6):
        x = -1.25 + i * 0.5
        lines.append('\t(pad "%d" smd roundrect (at %.2f 1.95) (size 0.25 0.8) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25))' % (i + 7, x))
    for i in range(6):
        y = 1.25 - i * 0.5
        lines.append('\t(pad "%d" smd roundrect (at 1.95 %.2f) (size 0.8 0.25) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25))' % (i + 13, y))
    for i in range(6):
        x = 1.25 - i * 0.5
        lines.append('\t(pad "%d" smd roundrect (at %.2f -1.95) (size 0.25 0.8) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25))' % (i + 19, x))
    # Split exposed thermal pads per SLVSEI3D: Pad 25 = IN (upper), Pad 26 = GND (lower)
    lines.append('\t(pad "25" smd rect (at 0 -0.6) (size 2.4 1.0) (layers "F.Cu" "F.Paste" "F.Mask"))')
    lines.append('\t(pad "26" smd rect (at 0 0.65) (size 2.4 0.9) (layers "F.Cu" "F.Paste" "F.Mask"))')
    lines.append('\t(embedded_fonts no)')
    lines.append(')')
    with open(fp_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return fp_path


def build(out_path, core_board_dir):
    """Write lib/RWC_Core_H.kicad_sym (+ 2-EP footprint) and return list of symbol names."""
    rwc_core_sym = os.path.join(core_board_dir, "lib", "RWC_Core.kicad_sym")
    core_sch = os.path.join(core_board_dir, "core-board.kicad_sch")

    pretty_dir = os.path.join(os.path.dirname(out_path), "RWC_Core_H.pretty")
    write_tps25982_footprint(pretty_dir)

    syms = []

    # 1. Copied verbatim from hardware/core-board/lib/RWC_Core.kicad_sym (CC BY-SA 4.0)
    for name in ("74LVC1G74", "MAX809S"):
        syms.append(_extract_sym(rwc_core_sym, name))

    # 2. +12V power symbol derived from power:+5V, SMF15A derived from Diode:SMF5V0A (CC BY-SA 4.0)
    syms.append(_derive_from_embedded(
        core_sch, "power:+5V", "+12V",
        desc="Power symbol creates a global label with name \"+12V\" (derived from power:+5V)",
    ))
    syms.append(_derive_from_embedded(
        core_sch, "Diode:SMF5V0A", "SMF15A",
        desc="15 V unidirectional TVS diode (VRWM=15 V, VBR=16.7-18.5 V, VC=24.4 V), SOD-123FL (Vishay Doc 85881)",
        footprint="Diode_SMD:D_SOD-123F",
        datasheet="https://www.vishay.com/docs/85881/smfseries.pdf",
        pin_verified="verified-datasheet",
    ))

    # 3. SN74LVC1G126DBVR (TI SCES224, SOT-23-5, active-high OE)
    syms.append(_box_symbol(
        "SN74LVC1G126", "U", 7.62,
        left_pins=[("2", "A", "input"), ("1", "OE", "input")],
        right_pins=[("4", "Y", "tri_state")],
        top_pins=[("5", "VCC", "power_in")],
        bot_pins=[("3", "GND", "power_in")],
        footprint="Package_TO_SOT_SMD:SOT-23-5",
        datasheet="https://www.ti.com/lit/ds/symlink/sn74lvc1g126.pdf",
        desc="Single bus buffer gate with 3-state output, active-high OE, SOT-23-5 (TI SCES224)",
        pin_verified="verified-datasheet",
    ))

    # 4. TPS2557DRBR (TI SLVS931, 5 V 0.5-5 A adjustable current-limit switch, VSON-8 + PowerPAD)
    syms.append(_box_symbol(
        "TPS2557DRB", "U", 10.16,
        left_pins=[("2", "IN", "power_in"), ("3", "IN", "passive"),
                   ("4", "EN", "input"), ("5", "ILIM", "passive")],
        right_pins=[("6", "OUT", "power_out"), ("7", "OUT", "passive"),
                    ("8", "~{FAULT}", "open_collector")],
        bot_pins=[("1", "GND", "power_in"), ("9", "PAD", "passive")],
        footprint="Package_SON:VSON-8-1EP_3x3mm_P0.65mm_EP1.65x2.4mm_ThermalVias",
        datasheet="https://www.ti.com/lit/ds/symlink/tps2557.pdf",
        desc="5V 0.5-5A adjustable current-limit power switch, active-high EN, VSON-8 (TI SLVS931)",
        pin_verified="verified-datasheet",
    ))

    # 5. TPS259824LNRGER (TI SLVSEI3D, 2.7-24 V 15 A eFuse, fixed 16.9 V OVLO, latch-off circuit breaker,
    #    24-pin VQFN-RGE with 2 isolated thermal pads: Pad 25=IN, Pad 26=GND)
    syms.append(_box_symbol(
        "TPS25982", "U", 12.7,
        left_pins=[
            ("1", "IN", "power_in"),
            ("2", "IN", "passive"),
            ("3", "IN", "passive"),
            ("16", "IN", "passive"),
            ("25", "PAD1_IN", "passive"),
            ("6", "EN/UVLO", "input"),
            ("8", "ILIM", "passive"),
            ("15", "DVDT", "passive"),
            ("7", "ITIMER", "passive"),
        ],
        right_pins=[
            ("17", "OUT", "power_out"),
            ("18", "OUT", "passive"),
            ("19", "OUT", "passive"),
            ("20", "OUT", "passive"),
            ("21", "OUT", "passive"),
            ("22", "OUT", "passive"),
            ("23", "OUT", "passive"),
            ("24", "OUT", "passive"),
            ("13", "PG", "open_collector"),
            ("9", "IMON", "output"),
            ("10", "RETRY_DLY", "input"),
            ("11", "NRETRY", "input"),
            ("12", "LDSTRT", "input"),
        ],
        bot_pins=[
            ("4", "GND", "power_in"),
            ("5", "GND", "passive"),
            ("14", "GND", "passive"),
            ("26", "PAD2_GND", "passive"),
        ],
        footprint=TPS25982_FP_ID,
        datasheet="https://www.ti.com/lit/ds/symlink/tps25982.pdf",
        desc="2.7-24V 15A eFuse, fixed 16.9V OVLO, latch-off circuit breaker, VQFN-24-2EP (TI SLVSEI3D)",
        pin_verified="verified-datasheet",
    ))

    # 6. TS3USB221DRCR (TI SCDS220, high-speed USB 2.0 1:2 switch, VSON-10 + EPAD)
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
        bot_pins=[("5", "GND", "power_in"), ("11", "EPAD", "passive")],
        footprint="Package_SON:Texas_DRC0010J_ThermalVias",
        datasheet="https://www.ti.com/lit/ds/symlink/ts3usb221.pdf",
        desc="High-speed USB 2.0 1:2 switch, active-low ~OE, VSON-10 + EPAD (TI SCDS220)",
        pin_verified="verified-datasheet",
    ))

    # 7. USB2514B-AEZC (Microchip DS00001692C, 4-port USB 2.0 hub, full 36-pin SQFN + VSS EPAD)
    syms.append(_box_symbol(
        "USB2514B", "U", 15.24,
        left_pins=[
            ("31", "USBDP_UP", "bidirectional"),
            ("30", "USBDM_UP", "bidirectional"),
            ("27", "VBUS_DET", "input"),
            ("26", "~{RESET}", "input"),
            ("33", "XTALIN", "input"),
            ("32", "XTALOUT", "output"),
            ("35", "RBIAS", "passive"),
            ("28", "LOCAL_PWR", "input"),
            ("22", "NON_REM1", "input"),
            ("24", "CFG_SEL0", "input"),
            ("25", "CFG_SEL1", "input"),
            ("11", "TEST", "input"),
        ],
        right_pins=[
            ("2", "USBDP_DN1", "bidirectional"),
            ("1", "USBDM_DN1", "bidirectional"),
            ("4", "USBDP_DN2", "bidirectional"),
            ("3", "USBDM_DN2", "bidirectional"),
            ("7", "USBDP_DN3", "bidirectional"),
            ("6", "USBDM_DN3", "bidirectional"),
            ("9", "USBDP_DN4", "bidirectional"),
            ("8", "USBDM_DN4", "bidirectional"),
            ("12", "PRTPWR1", "output"),
            ("16", "PRTPWR2", "output"),
            ("18", "PRTPWR3", "output"),
            ("20", "PRTPWR4", "output"),
            ("13", "~{OCS1}", "input"),
            ("17", "~{OCS2}", "input"),
            ("19", "~{OCS3}", "input"),
            ("21", "~{OCS4}", "input"),
            ("14", "CRFILT", "passive"),
            ("34", "PLLFILT", "passive"),
        ],
        top_pins=[
            ("15", "VDD33", "power_in"),
            ("23", "VDD33", "passive"),
            ("5", "VDDA33", "power_in"),
            ("10", "VDDA33", "passive"),
            ("29", "VDDA33", "passive"),
            ("36", "VDDA33", "passive"),
        ],
        bot_pins=[("37", "VSS_EP", "power_in")],
        footprint="Package_DFN_QFN:QFN-36-1EP_6x6mm_P0.5mm_EP3.7x3.7mm",
        datasheet="https://ww1.microchip.com/downloads/en/DeviceDoc/00001692C.pdf",
        desc="4-port USB 2.0 Hi-Speed hub controller, 36-pin SQFN (Microchip DS00001692C)",
        pin_verified="verified-datasheet",
    ))

    # 8. ABM8-24.000MHZ-B2-T (Abracon 24 MHz CL=18 pF, 3225 4-pad SMD crystal)
    syms.append(_box_symbol(
        "Crystal_24MHz_GND24", "Y", 6.35,
        left_pins=[("1", "X1", "passive")],
        right_pins=[("3", "X2", "passive")],
        bot_pins=[("2", "GND", "passive"), ("4", "GND", "passive")],
        footprint="Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
        datasheet="https://abracon.com/Resonators/abm8.pdf",
        desc="24.000 MHz +/-20 ppm CL=18 pF 3225 4-pad crystal (Abracon ABM8-24.000MHZ-B2-T)",
        pin_verified="verified-datasheet",
    ))

    # 9. Connectors with verified KiCad 10 footprints (signal numbering remains draft per PR-001 3.1)
    syms.append(_box_symbol(
        "Conn_01x02", "J", 5.08,
        left_pins=[("1", "Pin_1", "passive"), ("2", "Pin_2", "passive")],
        right_pins=[],
        footprint="Connector_AMASS:AMASS_XT30U-M_1x02_P5.0mm_Vertical",
        desc="2-pin XT30 high-current header (30 A)",
        pin_verified="generic-connector-draft",
    ))

    for n, fp, desc in (
        (3, "Connector_JST:JST_GH_BM03B-GHS-TBT_1x03-1MP_P1.25mm_Vertical",
         "3-pin JST GH 1.25 mm vertical header with mounting tabs (draft pin order)"),
        (4, "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
         "4-pin JST GH 1.25 mm vertical header with mounting tabs (draft pin order)"),
        (6, "Connector_JST:JST_GH_BM06B-GHS-TBT_1x06-1MP_P1.25mm_Vertical",
         "6-pin JST GH 1.25 mm vertical header with mounting tabs (draft pin order)"),
        (10, "Connector_JST:JST_GH_BM10B-GHS-TBT_1x10-1MP_P1.25mm_Vertical",
         "10-pin JST GH 1.25 mm port signal header with mounting tabs (draft pin order; PR-001 3.1)"),
    ):
        syms.append(_box_symbol(
            "Conn_01x%02d_MountingPin" % n, "J", 6.35 if n >= 10 else 5.08,
            left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, n + 1)],
            right_pins=[],
            bot_pins=[("MP", "MountPin", "passive")],
            footprint=fp,
            desc=desc,
            pin_verified="generic-connector-draft",
        ))

    syms.append(_box_symbol(
        "Conn_02x03", "J", 6.35,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 7)],
        right_pins=[],
        footprint="Connector_Molex:Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical",
        desc="Mini-Fit Jr. 6P (2x3) port power header (draft pin order; PR-001 3.1 unnumbered)",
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
