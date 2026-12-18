"""Build lib/RWC_Arm_H.kicad_sym and project-local 2-EP footprint for RWC-H1A Arm Board.

- +12V and SMF15A are derived from embedded KiCad 10 symbols in hardware/core-board/ (CC BY-SA 4.0).
- TPS2557DRB, TPS25982, TS3USB221DRC, USB2514B, Crystal_24MHz_GND24 are copied from the
  verified core-board-h/lib/RWC_Core_H.kicad_sym (0 TBD-PINOUT); TPS25982 uses a project-local
  2-EP footprint in lib/RWC_Arm_H.pretty/ (CERN-OHL-W-2.0: Pad 25=IN, Pad 26=GND per TI SLVSEI3D).
- DS28E07 (DS28E07P+, Maxim Doc 19-5788, TSOC-6: 1=GND, 2=IO, 3-6=NC) is copied from verified
  port-boards-ab/lib/RWC_Port_AB.kicad_sym.
- TCA9534PWR is locked to TI SCPS124 (TSSOP-16_4.4x5mm_P0.65mm).
- All 7 connectors carry verified KiCad 10 JST GH (with MP shield pin), JST PH, or Molex
  Mini-Fit Jr. footprints (signal ordering remains draft per PR-001 3.1).
"""
import copy
import importlib.util
import os
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
CORE_H_TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools"))
if CORE_H_TOOLS not in sys.path:
    sys.path.append(CORE_H_TOOLS)

_CORE_BL_SPEC = importlib.util.spec_from_file_location(
    "_core_h_build_lib", os.path.join(CORE_H_TOOLS, "build_lib.py")
)
core_h_build_lib = importlib.util.module_from_spec(_CORE_BL_SPEC)
_CORE_BL_SPEC.loader.exec_module(core_h_build_lib)

from kicadlib import load_from_embedded  # noqa: E402
from sexp import Sym, dump, find_all, parse  # noqa: E402

S = Sym
SYM_VERSION = "20251024"
FP_LIB = "RWC_Arm_H"
TPS25982_FP_NAME = core_h_build_lib.TPS25982_FP_NAME
TPS25982_FP_ID = FP_LIB + ":" + TPS25982_FP_NAME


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


def _copy_from_lib(lib_path, sym_name, override_fp=None):
    tree = parse(open(lib_path, encoding="utf-8").read())
    for sym in find_all(tree, "symbol"):
        if sym[1] == sym_name:
            out = copy.deepcopy(sym)
            if override_fp is not None:
                for p in find_all(out, "property"):
                    if p[1] == "Footprint":
                        p[2] = override_fp
            return out
    raise KeyError("symbol %s not found in %s" % (sym_name, lib_path))


def _conn_1row(name, n, fp, desc, with_mp=False):
    pins = [(str(i), "Pin_%d" % i, "passive") for i in range(1, n + 1)]
    bot = [("MP", "MountPin", "passive")] if with_mp else ()
    return _box_symbol(
        name, "J", 5.08 if with_mp else 3.81, pins, (), bot_pins=bot,
        footprint=fp, desc=desc, pin_verified="generic-connector-draft",
    )


def build(out_path, core_board_dir):
    """Write lib/RWC_Arm_H.kicad_sym (+ local 2-EP footprint) and return list of symbol names."""
    elec_dir = os.path.normpath(os.path.join(HERE, "..", ".."))
    core_h_lib = os.path.join(elec_dir, "core-board-h", "lib", "RWC_Core_H.kicad_sym")
    port_ab_lib = os.path.join(elec_dir, "port-boards-ab", "lib", "RWC_Port_AB.kicad_sym")

    pretty_dir = os.path.join(os.path.dirname(out_path), FP_LIB + ".pretty")
    core_h_build_lib.write_tps25982_footprint(pretty_dir)

    syms = []

    # 1. KiCad-derived symbols (CC BY-SA 4.0)
    syms.append(_derive_from_embedded(
        core_board_dir, "power:+5V", "+12V",
        desc="Arm board 12 V power rail from shoulder port (derived from power:+5V)",
        pin_verified="verified-core-board-lib",
    ))
    syms.append(_derive_from_embedded(
        core_board_dir, "Diode:SMF5V0A", "SMF15A",
        desc="15 V unidirectional TVS diode (VRWM=15 V, VBR=16.7-18.5 V, VC=24.4 V), SOD-123FL (Vishay Doc 85881)",
        footprint="Diode_SMD:D_SOD-123F",
        datasheet="https://www.vishay.com/docs/85881/smfseries.pdf",
        pin_verified="verified-datasheet",
    ))

    # 2. Verified datasheet IC symbols copied from sibling RWC-H1A libraries (0 TBD-PINOUT)
    for name in ("TPS2557DRB", "TS3USB221DRC", "USB2514B", "Crystal_24MHz_GND24"):
        syms.append(_copy_from_lib(core_h_lib, name))
    syms.append(_copy_from_lib(core_h_lib, "TPS25982", override_fp=TPS25982_FP_ID))
    syms.append(_copy_from_lib(port_ab_lib, "DS28E07"))

    # 3. TCA9534PWR 8-bit I2C I/O expander (TI SCPS124, TSSOP-16)
    syms.append(_box_symbol(
        "TCA9534", "U", 10.16,
        left_pins=[
            ("14", "SCL", "input"),
            ("15", "SDA", "bidirectional"),
            ("1", "A0", "input"),
            ("2", "A1", "input"),
            ("3", "A2", "input"),
            ("13", "~{INT}", "open_collector"),
        ],
        right_pins=[
            ("4", "P0", "bidirectional"),
            ("5", "P1", "bidirectional"),
            ("6", "P2", "bidirectional"),
            ("7", "P3", "bidirectional"),
            ("9", "P4", "bidirectional"),
            ("10", "P5", "bidirectional"),
            ("11", "P6", "bidirectional"),
            ("12", "P7", "bidirectional"),
        ],
        top_pins=[("16", "VCC", "power_in")],
        bot_pins=[("8", "GND", "power_in")],
        footprint="Package_SO:TSSOP-16_4.4x5mm_P0.65mm",
        datasheet="https://www.ti.com/lit/ds/symlink/tca9534.pdf",
        desc="8-bit I2C/SMBus I/O expander, addr 0x20 when A2=A1=A0=0, TSSOP-16 (TI SCPS124)",
        pin_verified="verified-datasheet",
        pad_y=3.81,
    ))

    # 4. Connectors with verified KiCad 10 footprints (signal ordering remains draft per PR-001 3.1)
    syms.append(_conn_1row(
        "Conn_01x02_MountingPin", 2,
        "Connector_JST:JST_GH_BM02B-GHS-TBT_1x02-1MP_P1.25mm_Vertical",
        "2-pin JST GH 1.25 mm header with mounting tabs (W38 teach button; draft pin order)",
        with_mp=True,
    ))
    syms.append(_conn_1row(
        "Conn_01x03", 3,
        "Connector_JST:JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical",
        "3-pin JST PH 2.0 mm vertical header (W31 S1-S5 servo bus; verify pin 1/3 polarity)",
        with_mp=False,
    ))
    syms.append(_conn_1row(
        "Conn_01x04_MountingPin", 4,
        "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
        "4-pin JST GH 1.25 mm header with mounting tabs (W37 OV2735 USB; draft pin order)",
        with_mp=True,
    ))
    syms.append(_conn_1row(
        "Conn_02x02", 4,
        "Connector_Molex:Molex_Mini-Fit_Jr_5566-04A2_2x02_P4.20mm_Vertical",
        "Mini-Fit Jr. 4P (2x2) wrist power header (W36; draft cavity order)",
        with_mp=False,
    ))
    syms.append(_conn_1row(
        "Conn_02x03", 6,
        "Connector_Molex:Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical",
        "Mini-Fit Jr. 6P (2x3) shoulder power header (W30; matches JB1, draft order)",
        with_mp=False,
    ))
    syms.append(_conn_1row(
        "Conn_01x08_MountingPin", 8,
        "Connector_JST:JST_GH_BM08B-GHS-TBT_1x08-1MP_P1.25mm_Vertical",
        "8-pin JST GH 1.25 mm header with mounting tabs (W30 shoulder signal; matches JB2)",
        with_mp=True,
    ))
    syms.append(_copy_from_lib(port_ab_lib, "Conn_01x10_MountingPin"))

    lib = [
        S("kicad_symbol_lib"),
        [S("version"), S(SYM_VERSION)],
        [S("generator"), "rwc_arm_h_build_lib"],
        [S("generator_version"), "10.0"],
    ] + syms
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(lib) + "\n")
    return [s[1] for s in syms]


if __name__ == "__main__":
    cb = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", "core-board"))
    out = os.path.normpath(os.path.join(HERE, "..", "lib", "RWC_Arm_H.kicad_sym"))
    names = build(out, cb)
    print("wrote %s (%d symbols)" % (out, len(names)))
