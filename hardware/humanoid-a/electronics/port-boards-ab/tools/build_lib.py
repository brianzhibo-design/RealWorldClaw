"""Build lib/RWC_Port_AB.kicad_sym and original CERN-OHL-W-2.0 footprints for A/B Port Boards.

- Isolated power symbols (A_12V, A_5V, A_GND, B_12V, B_5V, B_GND) and SMF15A are derived
  from embedded KiCad 10 symbols inside hardware/core-board/*.kicad_sch (CC BY-SA 4.0).
- All previously TBD-PINOUT parts are locked to verified manufacturer datasheets or
  project-local footprints (0 TBD-PINOUT):
    * SMF15A (Vishay Doc 85881, SOD-123FL -> Diode_SMD:D_SOD-123F)
    * DS28E07P+ (Analog Devices / Maxim Doc 19-5788, TSOC-6: 1=GND, 2=IO, 3-6=NC)
    * Omron D2F-01F (Omron D2F datasheet, 5.08 mm THT: 1=COM, 2=NO, 3=NC; 0.1 A gold contacts)
    * H_Pogo_15P_A / H_Pad_15P_B (Mill-Max 0853-0 / 0907-1 / 0907-0; provisional 1-15 XY &
      numbering lock during PCB/CAD layout)
- Original footprints in lib/RWC_Port_AB.pretty/ are licensed under CERN-OHL-W-2.0.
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
FP_LIB = "RWC_Port_AB"

FP_POGO_15P = "H_Pogo_15P_A_Provisional"
FP_PAD_15P = "H_Pad_15P_B_Provisional"
FP_SW_D2F = "SW_Micro_Omron_D2F-01F_THT"
FP_REAR_6P = "H_RearPad_6P_PWR"
FP_REAR_8P = "H_RearPad_8P_SIG"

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
                footprint="", datasheet="", desc="",
                pin_verified="verified-datasheet", step=2.54, pad_y=2.54, pin_len=2.54):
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


def _write_fp(pretty_dir, name, descr, tags, attr, body_lines, pad_lines, ref_y=-4.0, val_y=4.0):
    os.makedirs(pretty_dir, exist_ok=True)
    path = os.path.join(pretty_dir, name + ".kicad_mod")
    lines = [
        '(footprint "%s"' % name,
        '\t(version 20260206)',
        '\t(generator "rwc_port_ab_build_lib")',
        '\t(layer "F.Cu")',
        '\t(descr "%s")' % descr,
        '\t(tags "%s")' % tags,
        '\t(property "Reference" "REF**"',
        '\t\t(at 0 %.2f 0)' % ref_y,
        '\t\t(layer "F.SilkS")',
        '\t\t(effects (font (size 1 1) (thickness 0.15)))',
        '\t)',
        '\t(property "Value" "%s"' % name,
        '\t\t(at 0 %.2f 0)' % val_y,
        '\t\t(layer "F.Fab")',
        '\t\t(effects (font (size 1 1) (thickness 0.15)))',
        '\t)',
        '\t(attr %s)' % attr,
        '\t(duplicate_pad_numbers_are_jumpers no)',
    ] + body_lines + pad_lines + ['\t(embedded_fonts no)', ')']
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return path


def write_local_footprints(pretty_dir):
    """Write original CERN-OHL-W-2.0 KiCad 10 footprints for A/B Port Boards."""
    paths = []

    # 1. Omron D2F-01F straight PCB-terminal SPDT microswitch (12.8 x 5.8 mm body,
    #    3x 1.2 mm holes at 5.08 mm pitch: 1=COM closest to plunger, 2=NO center, 3=NC far).
    paths.append(_write_fp(
        pretty_dir, FP_SW_D2F,
        "Omron D2F-01F SPDT subminiature microswitch, 12.8x5.8 mm body, 5.08 mm THT pitch "
        "(1=COM plunger-side, 2=NO center, 3=NC far; 0.1 A 30 VDC gold crossbar contacts; Omron D2F datasheet)",
        "Omron D2F-01F microswitch SPDT THT 5.08mm",
        "through_hole",
        [
            '\t(fp_rect (start -1.32 -2.9) (end 11.48 2.9) (stroke (width 0.12) (type solid)) (fill none) (layer "F.Fab"))',
            '\t(fp_rect (start -1.42 -3.0) (end 11.58 3.0) (stroke (width 0.15) (type solid)) (fill none) (layer "F.SilkS"))',
            '\t(fp_rect (start -1.82 -3.4) (end 11.98 3.4) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))',
            '\t(fp_circle (center 0 -3.5) (end 0.25 -3.5) (stroke (width 0.15) (type solid)) (fill solid) (layer "F.SilkS"))',
        ],
        [
            '\t(pad "1" thru_hole rect (at 0 0) (size 2.2 2.2) (drill 1.2) (layers "*.Cu" "*.Mask"))',
            '\t(pad "2" thru_hole circle (at 5.08 0) (size 2.2 2.2) (drill 1.2) (layers "*.Cu" "*.Mask"))',
            '\t(pad "3" thru_hole circle (at 10.16 0) (size 2.2 2.2) (drill 1.2) (layers "*.Cu" "*.Mask"))',
        ],
        ref_y=-4.5, val_y=4.5,
    ))

    # 2. A-side 15-pin H-interface pogo array (PROVISIONAL XY inside Phi41.6 mm envelope;
    #    6x Mill-Max 0853-0 power pins 1-6 + 8x 0907-1 signal pins 7-9,11-15 + 1x 0907-0 short DET pin 10).
    pogo_xy = [
        # Power cluster (pins 1-6, 4.0 mm provisional pitch)
        ("1", -10.0, -5.0, 2.8, 1.8), ("2", -6.0, -5.0, 2.8, 1.8), ("3", -2.0, -5.0, 2.8, 1.8),
        ("4", -10.0, 5.0, 2.8, 1.8), ("5", -6.0, 5.0, 2.8, 1.8), ("6", -2.0, 5.0, 2.8, 1.8),
        # Signal cluster (pins 7-15, 2.54 mm provisional pitch)
        ("7", 4.0, -6.35, 1.9, 1.0), ("8", 4.0, -3.81, 1.9, 1.0), ("9", 4.0, -1.27, 1.9, 1.0),
        ("10", 4.0, 1.27, 1.9, 1.0), ("11", 4.0, 3.81, 1.9, 1.0), ("12", 4.0, 6.35, 1.9, 1.0),
        ("13", 9.08, -2.54, 1.9, 1.0), ("14", 9.08, 0.0, 1.9, 1.0), ("15", 9.08, 2.54, 1.9, 1.0),
    ]
    paths.append(_write_fp(
        pretty_dir, FP_POGO_15P,
        "RWC-H1A A-side 15-pin H-interface pogo array (6x Mill-Max 0853-0 + 8x 0907-1 + 1x 0907-0 short DET). "
        "PROVISIONAL XY & 1-15 numbering: lock exact coordinates to mechanical CAD during PCB layout.",
        "RWC-H1A H-interface 15-pin pogo provisional",
        "through_hole",
        [
            '\t(fp_circle (center 0 0) (end 20.8 0) (stroke (width 0.12) (type solid)) (fill none) (layer "F.Fab"))',
            '\t(fp_circle (center 0 0) (end 21.3 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))',
        ],
        [
            '\t(pad "%s" thru_hole circle (at %.2f %.2f) (size %.2f %.2f) (drill %.2f) (layers "*.Cu" "*.Mask"))'
            % (n, x, y, sz, sz, dr)
            for n, x, y, sz, dr in pogo_xy
        ],
        ref_y=-22.5, val_y=22.5,
    ))

    # 3. B-side 15-pin ENIG mating pad array (mirrored X to mate A-side; PROVISIONAL XY;
    #    pins 4-6 carry P08 Phi2.8x0.5 mm gold-plated copper target discs).
    paths.append(_write_fp(
        pretty_dir, FP_PAD_15P,
        "RWC-H1A B-side 15-pin H-interface ENIG target pad array (pins 4-6 carry P08 0.5 mm copper target). "
        "PROVISIONAL XY & 1-15 numbering: lock exact mirrored coordinates to mechanical CAD during PCB layout.",
        "RWC-H1A H-interface 15-pin ENIG pad provisional",
        "smd",
        [
            '\t(fp_circle (center 0 0) (end 20.8 0) (stroke (width 0.12) (type solid)) (fill none) (layer "F.Fab"))',
            '\t(fp_circle (center 0 0) (end 21.3 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))',
        ],
        [
            '\t(pad "%s" smd circle (at %.2f %.2f) (size %.2f %.2f) (layers "F.Cu" "F.Mask"))'
            % (n, -x, y, 3.0 if int(n) <= 6 else 2.0, 3.0 if int(n) <= 6 else 2.0)
            for n, x, y, _, _ in pogo_xy
        ],
        ref_y=-22.5, val_y=22.5,
    ))

    # 4. Rear 6-pad high-current wire-solder bank (JA1 inside A-side Phi14 exit / JB1 on B2 power board)
    paths.append(_write_fp(
        pretty_dir, FP_REAR_6P,
        "RWC-H1A 6-pad rear power wire-solder bank (Phi2.6 mm ENIG pads for 16/20 AWG harness; "
        "provisional pitch, lock to Phi14 exit hole during PCB layout)",
        "RWC-H1A rear power solder pads 6P",
        "smd",
        [
            '\t(fp_rect (start -5.5 -4.0) (end 5.5 4.0) (stroke (width 0.12) (type solid)) (fill none) (layer "F.Fab"))',
            '\t(fp_rect (start -6.0 -4.5) (end 6.0 4.5) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))',
        ],
        [
            '\t(pad "1" smd circle (at -3.6 -1.8) (size 2.6 2.6) (layers "F.Cu" "F.Mask"))',
            '\t(pad "2" smd circle (at 0.0 -1.8) (size 2.6 2.6) (layers "F.Cu" "F.Mask"))',
            '\t(pad "3" smd circle (at 3.6 -1.8) (size 2.6 2.6) (layers "F.Cu" "F.Mask"))',
            '\t(pad "4" smd circle (at -3.6 1.8) (size 2.6 2.6) (layers "F.Cu" "F.Mask"))',
            '\t(pad "5" smd circle (at 0.0 1.8) (size 2.6 2.6) (layers "F.Cu" "F.Mask"))',
            '\t(pad "6" smd circle (at 3.6 1.8) (size 2.6 2.6) (layers "F.Cu" "F.Mask"))',
        ],
        ref_y=-5.5, val_y=5.5,
    ))

    # 5. Rear 8-pad signal wire-solder bank (JB2 on B1 signal board for GH1.25-8P module harness)
    paths.append(_write_fp(
        pretty_dir, FP_REAR_8P,
        "RWC-H1A 8-pad rear signal wire-solder bank on B1 signal pad board (28/30 AWG harness M; "
        "provisional pitch, lock during PCB layout)",
        "RWC-H1A rear signal solder pads 8P",
        "smd",
        [
            '\t(fp_rect (start -7.8 -1.6) (end 7.8 1.6) (stroke (width 0.12) (type solid)) (fill none) (layer "F.Fab"))',
            '\t(fp_rect (start -8.3 -2.1) (end 8.3 2.1) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))',
        ],
        [
            '\t(pad "%d" smd rect (at %.2f 0) (size 1.2 2.0) (layers "F.Cu" "F.Mask"))'
            % (i + 1, -7.0 + i * 2.0)
            for i in range(8)
        ],
        ref_y=-3.2, val_y=3.2,
    ))

    return paths


def build(out_path, core_board_dir):
    """Write lib/RWC_Port_AB.kicad_sym (+ local footprints) and return list of symbol names."""
    pretty_dir = os.path.join(os.path.dirname(out_path), FP_LIB + ".pretty")
    write_local_footprints(pretty_dir)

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

    # 2. SMF15A TVS (CC BY-SA 4.0, Vishay Doc 85881, SOD-123FL)
    syms.append(_derive_from_embedded(
        core_board_dir, "Diode:SMF5V0A", "SMF15A",
        desc="15 V unidirectional TVS diode (VRWM=15 V, VBR=16.7-18.5 V, VC=24.4 V), SOD-123FL (Vishay Doc 85881)",
        footprint="Diode_SMD:D_SOD-123F",
        datasheet="https://www.vishay.com/docs/85881/smfseries.pdf",
        pin_verified="verified-datasheet",
    ))

    # 3. 15-pin H-interface spring-pin array (A-side) and mating ENIG pad array (B-side)
    pin_tuples = [(n, nm, "passive") for n, nm, _ in H15_PINS]
    syms.append(_box_symbol(
        "H_Pogo_15P_A", "PA", 10.16,
        left_pins=pin_tuples, right_pins=[],
        footprint=FP_LIB + ":" + FP_POGO_15P,
        datasheet="https://www.mill-max.com/products/new/spring-loaded-pins",
        desc="A-side 15-pin H-interface pogo array (6x Mill-Max 0853-0 + 8x 0907-1 + 1x 0907-0 short DET; provisional XY/numbering)",
        pin_verified="provisional-mech-interface", step=3.81, pad_y=2.54,
    ))
    syms.append(_box_symbol(
        "H_Pad_15P_B", "PB", 10.16,
        left_pins=[], right_pins=pin_tuples,
        footprint=FP_LIB + ":" + FP_PAD_15P,
        desc="B-side 15-pin H-interface ENIG pad array (+0.5 mm P08 copper target on GND_1..3; provisional XY/numbering)",
        pin_verified="provisional-mech-interface", step=3.81, pad_y=2.54,
    ))

    # 4. Omron D2F-01F pre-break SPDT microswitch (5.08 mm THT: 1=COM plunger-side, 2=NO center, 3=NC far)
    syms.append(_box_symbol(
        "SW_Micro_NC_D2F", "SW", 6.35,
        left_pins=[("1", "COM", "passive")],
        right_pins=[("2", "NO", "passive"), ("3", "NC", "passive")],
        footprint=FP_LIB + ":" + FP_SW_D2F,
        datasheet="https://omronfs.omron.com/en_US/ecb/products/pdf/en-d2f.pdf",
        desc="Omron D2F-01F SPDT subminiature microswitch (0.1 A 30 VDC gold crossbar, 0.74 N, 1=COM 2=NO 3=NC)",
        pin_verified="verified-datasheet", step=5.08, pad_y=2.54,
    ))

    # 5. DS28E07P+ 1-Wire 1 Kb EEPROM (Analog Devices / Maxim Doc 19-5788, TSOC-6: 1=GND, 2=IO, 3-6=NC)
    syms.append(_box_symbol(
        "DS28E07", "U", 7.62,
        left_pins=[("2", "IO", "bidirectional")],
        right_pins=[("3", "NC", "no_connect"), ("4", "NC", "no_connect"),
                    ("5", "NC", "no_connect"), ("6", "NC", "no_connect")],
        bot_pins=[("1", "GND", "power_in")],
        footprint="Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm",
        datasheet="https://www.analog.com/media/en/technical-documentation/data-sheets/DS28E07.pdf",
        desc="1024-bit 1-Wire EEPROM, TSOC-6 (Analog Devices / Maxim DS28E07P+, Doc 19-5788: 1=GND, 2=IO, 3-6=NC)",
        pin_verified="verified-datasheet",
    ))

    # 6. Cable-side solder-pad banks & GH1.25-10P header (signal order remains draft per PR-001 3.1)
    syms.append(_box_symbol(
        "Conn_02x03", "J", 6.35,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 7)],
        right_pins=[],
        footprint=FP_LIB + ":" + FP_REAR_6P,
        desc="6-pin rear power solder-pad bank matching Mini-Fit Jr. 6P (draft pin order; PR-001 3.1 unnumbered)",
        pin_verified="generic-connector-draft",
    ))
    syms.append(_box_symbol(
        "Conn_01x08", "J", 6.35,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 9)],
        right_pins=[],
        footprint=FP_LIB + ":" + FP_REAR_8P,
        desc="8-pin rear signal solder-pad bank matching GH1.25-8P module harness M (draft pin order)",
        pin_verified="generic-connector-draft",
    ))
    syms.append(_box_symbol(
        "Conn_01x10_MountingPin", "J", 6.35,
        left_pins=[(str(i), "Pin_%d" % i, "passive") for i in range(1, 11)],
        right_pins=[],
        bot_pins=[("MP", "MountPin", "passive")],
        footprint="Connector_JST:JST_GH_BM10B-GHS-TBT_1x10-1MP_P1.25mm_Vertical",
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
