"""Build lib/RWC_Hand_V1.kicad_sym and project-local XGZP6847A footprint for Hand V1 Board (0 TBD-PINOUT).

- +12V and SMF15A are derived from embedded KiCad 10 symbols in hardware/core-board/ (CC BY-SA 4.0).
- DS28E07 (DS28E07P+, Maxim Doc 19-5788, TSOC-6: 1=GND, 2=IO, 3-6=NC) is copied from verified
  port-boards-ab/lib/RWC_Port_AB.kicad_sym.
- STM32G030F6Px (ST DS12991, TSSOP-20) provides host I2C1 slave (PB6/PB7, 0x40) and private I2C2
  master (PA11/PA12 AF6 -> INA219 0x45), ADC inputs (PA0 vacuum, PA1 NTC), and SWD (PA13/PA14).
- XGZP6847A (CFSensor -100..0 kPa 3.3 V gauge vacuum sensor, DIP-6: 1=NC, 2/4=VDD, 3/6=GND, 5=OUT)
  uses an original CERN-OHL-W-2.0 footprint in lib/RWC_Hand_V1.pretty/.
- AO3400A (Alpha & Omega, SOT-23: 1=G, 2=S, 3=D) and SS34 (Vishay Doc 88751, SMA: 1=K, 2=A) lock
  the pump and normally-open valve low-side power stages.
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
XGZP_FP_NAME = "CFSensor_XGZP6847A_DIP-6_P2.54mm"
XGZP_FP_ID = "RWC_Hand_V1:" + XGZP_FP_NAME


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
        _prop("Footprint", footprint, 0, y_bot - 5.08),
        _prop("Datasheet", datasheet, 0, y_bot - 5.08),
        _prop("Description", desc, 0, y_bot - 5.08),
        _prop("Pin_Verified", pin_verified, 0, y_bot - 5.08),
        body, pn,
    ]


def _derive(cb, lid, new_name, desc, footprint=None, datasheet=None, pv=None):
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
        elif p[1] == "Datasheet" and datasheet is not None:
            p[2] = datasheet
    if pv is not None:
        idx = next(i for i, x in enumerate(sym) if isinstance(x, list) and x and x[0] == "symbol")
        sym.insert(idx, _prop("Pin_Verified", pv))
    return sym


def _copy(path, name):
    for s in find_all(parse(open(path, encoding="utf-8").read()), "symbol"):
        if s[1] == name:
            return copy.deepcopy(s)
    raise KeyError(name)


def _conn(name, n, fp, desc, with_mp=False):
    bot = [("MP", "MountPin", "passive")] if with_mp else ()
    return _box_symbol(
        name, "J", 5.08 if with_mp else 3.81,
        [(str(i), "Pin_%d" % i, "passive") for i in range(1, n + 1)],
        (), bot_pins=bot, footprint=fp, desc=desc, pin_verified="generic-connector-draft",
    )


def write_xgzp6847a_footprint(pretty_dir):
    """Write an original CERN-OHL-W-2.0 KiCad 10 DIP-6 THT footprint for CFSensor XGZP6847A.

    Pinout per CFSensor XGZP6847A datasheet (DIP-6, 2.54 mm pitch, 10.0 mm row spacing):
      Row 1 (top, left->right): 1=NC, 2=VDD, 3=GND
      Row 2 (bottom, left->right): 4=VDD, 5=OUT, 6=GND
    Verify exact row spacing and air-nozzle keepout against the purchased -100..0 kPa 3.3 V lot
    before PCB layout.
    """
    os.makedirs(pretty_dir, exist_ok=True)
    fp_path = os.path.join(pretty_dir, XGZP_FP_NAME + ".kicad_mod")
    lines = [
        '(footprint "%s"' % XGZP_FP_NAME,
        '\t(version 20260206)',
        '\t(generator "rwc_hand_v1_build_lib")',
        '\t(layer "F.Cu")',
        '\t(descr "CFSensor XGZP6847A DIP-6 gauge vacuum sensor (-100..0 kPa, 3.3 V, 2.54 mm pitch; verify exact row spacing & nozzle keepout against purchased lot before PCB layout)")',
        '\t(tags "DIP-6 pressure vacuum sensor XGZP6847A")',
        '\t(property "Reference" "REF**"',
        '\t\t(at 0 -7.2 0)',
        '\t\t(layer "F.SilkS")',
        '\t\t(effects (font (size 1 1) (thickness 0.15)))',
        '\t)',
        '\t(property "Value" "%s"' % XGZP_FP_NAME,
        '\t\t(at 0 7.2 0)',
        '\t\t(layer "F.Fab")',
        '\t\t(effects (font (size 1 1) (thickness 0.15)))',
        '\t)',
        '\t(attr through_hole)',
        '\t(duplicate_pad_numbers_are_jumpers no)',
        '\t(fp_rect (start -4.5 -5.8) (end 4.5 5.8) (stroke (width 0.1) (type solid)) (fill none) (layer "F.Fab"))',
        '\t(fp_rect (start -5.2 -6.4) (end 5.2 6.4) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))',
        '\t(fp_circle (center 0 0) (end 1.8 0) (stroke (width 0.12) (type solid)) (fill none) (layer "F.Fab"))',
        '\t(fp_circle (center -4.0 -5.0) (end -3.85 -5.0) (stroke (width 0.15) (type solid)) (fill solid) (layer "F.SilkS"))',
        '\t(pad "1" thru_hole rect (at -2.54 -5.0) (size 1.6 1.6) (drill 0.9) (layers "*.Cu" "*.Mask"))',
        '\t(pad "2" thru_hole circle (at 0.0 -5.0) (size 1.6 1.6) (drill 0.9) (layers "*.Cu" "*.Mask"))',
        '\t(pad "3" thru_hole circle (at 2.54 -5.0) (size 1.6 1.6) (drill 0.9) (layers "*.Cu" "*.Mask"))',
        '\t(pad "4" thru_hole circle (at -2.54 5.0) (size 1.6 1.6) (drill 0.9) (layers "*.Cu" "*.Mask"))',
        '\t(pad "5" thru_hole circle (at 0.0 5.0) (size 1.6 1.6) (drill 0.9) (layers "*.Cu" "*.Mask"))',
        '\t(pad "6" thru_hole circle (at 2.54 5.0) (size 1.6 1.6) (drill 0.9) (layers "*.Cu" "*.Mask"))',
        '\t(embedded_fonts no)',
        ')',
    ]
    with open(fp_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return fp_path


def build(out_path, core_board_dir):
    port_ab = os.path.normpath(os.path.join(HERE, "..", "..", "port-boards-ab", "lib", "RWC_Port_AB.kicad_sym"))
    pretty_dir = os.path.join(os.path.dirname(out_path), "RWC_Hand_V1.pretty")
    write_xgzp6847a_footprint(pretty_dir)
    syms = [
        _derive(core_board_dir, "power:+5V", "+12V",
                "V1 hand 12 V rail (derived from power:+5V)", pv="verified-core-board-lib"),
        _derive(core_board_dir, "Diode:SMF5V0A", "SMF15A",
                "15 V unidirectional TVS diode (VRWM=15 V, VBR=16.7-18.5 V, VC=24.4 V), SOD-123FL (Vishay Doc 85881)",
                footprint="Diode_SMD:D_SOD-123F",
                datasheet="https://www.vishay.com/docs/85881/smfseries.pdf",
                pv="verified-datasheet"),
        _copy(port_ab, "DS28E07"),
        # ST STM32G030F6P6 (ST DS12991, TSSOP-20): I2C1 slave 0x40 on PB6/PB7 (pins 20/1),
        # private I2C2 master (AF6) on PA11/PA12 (pins 16/17) -> INA219 0x45.
        _box_symbol(
            "STM32G030F6Px", "U", 16.51,
            left_pins=[
                ("20", "PB3..6/I2C1_SCL", "bidirectional"),
                ("1", "PB7/8/I2C1_SDA", "bidirectional"),
                ("6", "NRST", "input"),
                ("18", "PA13/SWDIO", "bidirectional"),
                ("19", "PA14/BOOT0/SWCLK", "bidirectional"),
                ("7", "PA0/ADC0", "bidirectional"),
                ("8", "PA1/ADC1", "bidirectional"),
                ("2", "PB9/PC14", "bidirectional"),
                ("3", "PC15", "bidirectional"),
                ("15", "PA8/PB0..2", "bidirectional"),
            ],
            right_pins=[
                ("9", "PA2/PUMP_EN", "bidirectional"),
                ("10", "PA3/VALVE_EN", "bidirectional"),
                ("16", "PA11/I2C2_SCL", "bidirectional"),
                ("17", "PA12/I2C2_SDA", "bidirectional"),
                ("11", "PA4/STAT_LED", "bidirectional"),
                ("12", "PA5", "bidirectional"),
                ("13", "PA6", "bidirectional"),
                ("14", "PA7", "bidirectional"),
            ],
            top_pins=[("4", "VDD/VDDA", "power_in")],
            bot_pins=[("5", "VSS/VSSA", "power_in")],
            footprint="Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm",
            datasheet="https://www.st.com/resource/en/datasheet/stm32g030f6.pdf",
            desc="Arm Cortex-M0+ 32 KB Flash 8 KB RAM MCU, TSSOP-20 (ST DS12991; V1 firmware not yet written)",
            pin_verified="verified-datasheet", pad_y=3.81,
        ),
        # CFSensor XGZP6847A (-100..0 kPa, 3.3 V supply, 0.2-2.7 V analog output, DIP-6)
        _box_symbol(
            "XGZP6847A", "U", 10.16,
            left_pins=[
                ("2", "VDD", "power_in"),
                ("4", "VDD", "passive"),
                ("3", "GND", "power_in"),
                ("6", "GND", "passive"),
            ],
            right_pins=[
                ("5", "OUT", "output"),
                ("1", "NC", "no_connect"),
            ],
            footprint=XGZP_FP_ID,
            datasheet="https://www.cfsensor.com/product/XGZP6847A.html",
            desc="Gauge vacuum pressure sensor -100..0 kPa, 3.3 V, 0.2-2.7 V out, DIP-6 (CFSensor XGZP6847A)",
            pin_verified="verified-datasheet", pad_y=2.54,
        ),
        # Alpha & Omega AO3400A (SOT-23: 1=G, 2=S, 3=D; 30 V / 5.7 A / <=33 mOhm @ VGS=2.5 V)
        _box_symbol(
            "AO3400A", "Q", 5.08,
            left_pins=[("1", "G", "input")],
            right_pins=[],
            top_pins=[("3", "D", "passive")],
            bot_pins=[("2", "S", "passive")],
            footprint="Package_TO_SOT_SMD:SOT-23",
            datasheet="https://www.aosmd.com/res/datasheets/AO3400A.pdf",
            desc="30 V 5.7 A logic-level N-MOSFET, SOT-23 (1=G, 2=S, 3=D; Alpha & Omega AO3400A)",
            pin_verified="verified-datasheet", pad_y=2.54,
        ),
        # Vishay SS34 (SMA / DO-214AC: 1=K, 2=A; 40 V / 3 A Schottky flyback diode)
        _box_symbol(
            "SS34", "D", 3.81,
            left_pins=[], right_pins=[],
            top_pins=[("1", "K", "passive")],
            bot_pins=[("2", "A", "passive")],
            footprint="Diode_SMD:D_SMA",
            datasheet="https://www.vishay.com/docs/88751/ss32.pdf",
            desc="40 V 3 A Schottky barrier rectifier, SMA (1=K, 2=A; Vishay Doc 88751)",
            pin_verified="verified-datasheet", pad_y=2.54,
        ),
        _conn("Conn_01x02", 2, "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical",
              "2-pin JST PH 2.0 mm vertical header (12 V pump / NO valve)"),
        _conn("Conn_01x02_MountingPin", 2, "Connector_JST:JST_GH_BM02B-GHS-TBT_1x02-1MP_P1.25mm_Vertical",
              "2-pin JST GH 1.25 mm vertical header with mounting tabs (pump NTC)", with_mp=True),
        _conn("Conn_01x04_MountingPin", 4, "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
              "4-pin JST GH 1.25 mm vertical header with mounting tabs (SWD debug/flash)", with_mp=True),
        _conn("Conn_02x03", 6, "Connector_Molex:Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical",
              "Mini-Fit Jr. 6P (2x3) wrist power header (matches JB1, draft order)"),
        _conn("Conn_01x08_MountingPin", 8, "Connector_JST:JST_GH_BM08B-GHS-TBT_1x08-1MP_P1.25mm_Vertical",
              "8-pin JST GH 1.25 mm wrist signal header with mounting tabs (matches JB2)", with_mp=True),
    ]
    lib = [
        S("kicad_symbol_lib"), [S("version"), S(SYM_VERSION)],
        [S("generator"), "rwc_hand_v1_build_lib"], [S("generator_version"), "10.0"],
    ] + syms
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(lib) + "\n")
    return [s[1] for s in syms]
