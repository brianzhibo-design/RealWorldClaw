"""Build lib/RWC_Hand_P1.kicad_sym containing only symbols used by RWC-H1A Hand P1 Board (0 TBD-PINOUT).

- +12V and SMF15A are derived from embedded KiCad 10 symbols in hardware/core-board/ (CC BY-SA 4.0).
- DS28E07 (DS28E07P+, Maxim Doc 19-5788, TSOC-6: 1=GND, 2=IO, 3-6=NC) is copied from verified
  port-boards-ab/lib/RWC_Port_AB.kicad_sym.
- NAU7802 (NAU7802SGI, Nuvoton SOP-16 datasheet: 1=REFP, 2=VIN1N, 3=VIN1P, 4=VIN2N, 5=VIN2P,
  6=VBG, 7=REFN, 8=AVSS, 9=DVSS, 10=XIN, 11=XOUT, 12=DRDY, 13=SCLK, 14=SDIO, 15=DVDD, 16=AVDD).
- Connectors carry verified KiCad 10 JST PH, JST GH (with MP shield pin), and Molex Mini-Fit Jr. footprints.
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
    footprint="",
    datasheet="",
    desc="",
    pin_verified="verified-datasheet",
    step=2.54,
    pad_y=2.54,
    pin_len=2.54,
):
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
        _prop("Footprint", footprint, 0, y_bot - 5.08),
        _prop("Datasheet", datasheet, 0, y_bot - 5.08),
        _prop("Description", desc, 0, y_bot - 5.08),
        _prop("Pin_Verified", pin_verified, 0, y_bot - 5.08),
        body,
        pn,
    ]


def _derive(cb, lid, new_name, desc, footprint=None, datasheet=None, pv=None):
    sym = load_from_embedded(cb, lid).node
    old = lid.split(":", 1)[1]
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
        name,
        "J",
        5.08 if with_mp else 3.81,
        [(str(i), "Pin_%d" % i, "passive") for i in range(1, n + 1)],
        (),
        bot_pins=bot,
        footprint=fp,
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
            "P1 hand 12 V rail (derived from power:+5V)",
            pv="verified-core-board-lib",
        ),
        _derive(
            core_board_dir,
            "Diode:SMF5V0A",
            "SMF15A",
            "15 V unidirectional TVS diode (VRWM=15 V, VBR=16.7-18.5 V, VC=24.4 V), SOD-123FL (Vishay Doc 85881)",
            footprint="Diode_SMD:D_SOD-123F",
            datasheet="https://www.vishay.com/docs/85881/smfseries.pdf",
            pv="verified-datasheet",
        ),
        _copy(port_ab, "DS28E07"),
        # Nuvoton NAU7802SGI (SOP-16 datasheet: 9=DVSS, 10=XIN, 11=XOUT, 12=DRDY, 13=SCLK, 14=SDIO, 15=DVDD, 16=AVDD)
        _box_symbol(
            "NAU7802",
            "U",
            11.43,
            left_pins=[
                ("1", "REFP", "input"),
                ("2", "VIN1N", "input"),
                ("3", "VIN1P", "input"),
                ("4", "VIN2N", "input"),
                ("5", "VIN2P", "input"),
                ("6", "VBG", "passive"),
                ("7", "REFN", "input"),
                ("8", "AVSS", "power_in"),
            ],
            right_pins=[
                ("16", "AVDD", "power_out"),
                ("14", "SDIO", "bidirectional"),
                ("13", "SCLK", "input"),
                ("12", "DRDY", "output"),
                ("11", "XOUT", "output"),
                ("10", "XIN", "input"),
            ],
            top_pins=[("15", "DVDD", "power_in")],
            bot_pins=[("9", "DVSS", "power_in")],
            footprint="Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
            datasheet="https://www.nuvoton.com/resource-files/NAU7802%20Data%20Sheet%20V1.7.pdf",
            desc="24-bit dual-ch ADC, I2C 0x2A, internal 3.0 V LDO, SOP-16 (Nuvoton NAU7802SGI)",
            pin_verified="verified-datasheet",
            pad_y=3.81,
        ),
        _conn(
            "Conn_01x03",
            3,
            "Connector_JST:JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical",
            "3-pin JST PH 2.0 mm vertical header (W41 S6 gripper servo; verify pin 1/3 polarity)",
        ),
        _conn(
            "Conn_01x04_MountingPin",
            4,
            "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
            "4-pin JST GH 1.25 mm header with mounting tabs (W42 2 kg load cell bridge)",
            with_mp=True,
        ),
        _conn(
            "Conn_02x03",
            6,
            "Connector_Molex:Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical",
            "Mini-Fit Jr. 6P (2x3) wrist power header (W40; matches JB1, draft order)",
        ),
        _conn(
            "Conn_01x08_MountingPin",
            8,
            "Connector_JST:JST_GH_BM08B-GHS-TBT_1x08-1MP_P1.25mm_Vertical",
            "8-pin JST GH 1.25 mm header with mounting tabs (W40 wrist signal; matches JB2)",
            with_mp=True,
        ),
    ]
    lib = [
        S("kicad_symbol_lib"),
        [S("version"), S(SYM_VERSION)],
        [S("generator"), "rwc_hand_p1_build_lib"],
        [S("generator_version"), "10.0"],
    ] + syms
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(lib) + "\n")
    return [s[1] for s in syms]
