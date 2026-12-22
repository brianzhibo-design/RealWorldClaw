"""生成本地符号库 lib/RWC_Taste_P1.kicad_sym 和 8 触点焊盘封装。图形全部自己画，引脚号按 build.py 里写的数据手册编号。"""
import importlib.util
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ELEC = os.path.normpath(os.path.join(HERE, "..", "..", "..", "humanoid-a", "electronics"))
CORE_H_TOOLS = os.path.join(ELEC, "core-board-h", "tools")
LIB = "RWC_Taste_P1"
PAD_FP = "RWC_8Pad_ModuleB_P2.54mm"
# 引脚从哪里核对来的。数据手册 PDF 没能直接打开，见 设计说明.md
PINS_FROM = "kicad10 official symbol + datasheet excerpt"
PINS_EXCERPT = "datasheet excerpt only, check PDF before layout"
EXCERPT_ONLY = ("TMUX1109PW", "INA826AIDGK")


def load(path, name):
    """按路径导入别的板子的工具，不改它们。"""
    if CORE_H_TOOLS not in sys.path:
        sys.path.append(CORE_H_TOOLS)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


hv = load(os.path.join(ELEC, "hand-v1-board", "tools", "build_lib.py"), "hv1_build_lib")
S = hv.S


def _line(pts, fill="none", width="0.254"):
    return [S("polyline"), [S("pts")] + [[S("xy"), S("%.3f" % x), S("%.3f" % y)] for x, y in pts],
            [S("stroke"), [S("width"), S(width)], [S("type"), S("default")]], [S("fill"), [S("type"), S(fill)]]]


def _two_pin(name, ref, shapes, top, bottom, footprint, datasheet, desc):
    sym = hv._box_symbol(name, ref, 1.27, [], [], top_pins=[top], bot_pins=[bottom], footprint=footprint, datasheet=datasheet, desc=desc)
    sym[-2] = [S("symbol"), name + "_0_1"] + shapes
    pins = [x for x in sym[-1] if isinstance(x, list)]
    sym[-1] = [S("symbol"), name + "_1_1"] + pins
    for pin, y in zip(pins, (3.81, -3.81)):
        for item in pin:
            if isinstance(item, list) and item[0] == "at":
                item[1], item[2] = S("0"), S("%.2f" % y)
            if isinstance(item, list) and item[0] == "length":
                item[1] = S("2.54")
    sym.insert(2, [S("pin_numbers"), [S("hide"), S("yes")]])
    for item in sym:
        if isinstance(item, list) and item[0] == "pin_names":
            item.append([S("hide"), S("yes")])
    return sym


TRI = _line([(-1.27, -1.27), (1.27, -1.27), (0, 1.27), (-1.27, -1.27)])
BAR = _line([(-1.27, 1.27), (1.27, 1.27)])
DOWN = _line([(-1.27, 1.27), (1.27, 1.27), (0, -1.27), (-1.27, 1.27)])
FLOOR = _line([(-1.27, -1.27), (1.27, -1.27)])
ZENER = _line([(-1.27, 0.76), (-1.27, 1.27), (1.27, 1.27), (1.27, 1.78)])
BIDIR = [_line([(-1.27, -1.27), (1.27, -1.27), (0, 0), (-1.27, -1.27)]), _line([(-1.27, 1.27), (1.27, 1.27), (0, 0), (-1.27, 1.27)]),
         _line([(-1.27, -0.4), (-1.27, 0), (1.27, 0), (1.27, 0.4)])]
ARROWS = [_line([(1.9, 0.3), (3.0, -0.8)]), _line([(2.4, -0.8), (3.0, -0.8), (3.0, -0.2)]), _line([(1.9, 1.5), (3.0, 0.4)]),
          _line([(2.4, 0.4), (3.0, 0.4), (3.0, 1.0)])]
THERM = [_line([(-1.0, -1.27), (1.0, -1.27), (1.0, 1.27), (-1.0, 1.27), (-1.0, -1.27)]), _line([(-1.9, -1.5), (-1.3, -1.5), (1.6, 1.5)])]


def _pads(out_dir):
    """统一模块接口 v2：模块侧 B 面，自身视图（x = 20 − A 面的 x），原点取接口中心 (10, 10)。"""
    spec = [("1", 13.81, 8.73), ("2", 11.27, 8.73), ("3", 8.73, 8.73), ("4", 6.19, 8.73),
            ("5", 13.81, 11.27), ("6", 11.27, 11.27), ("7", 8.73, 11.27), ("8", 6.19, 11.27)]
    head = [
        '(footprint "%s"' % PAD_FP, '\t(version 20260206)', '\t(generator "rwc_taste_p1_symbols")', '\t(layer "F.Cu")',
        '\t(descr "RWC module standard v2 draft, module-side B face, 8 flat pads, own view, origin = interface centre")',
        '\t(tags "RWC module interface pads")',
    ]
    for key, y, layer in (("Reference", -4, "F.SilkS"), ("Value", 4, "F.Fab")):
        head += ['\t(property "%s" "%s"' % (key, "REF**" if key == "Reference" else PAD_FP), '\t\t(at 0 %d 0)' % y, '\t\t(layer "%s")' % layer,
                 '\t\t(effects (font (size 1 1) (thickness 0.15)))', '\t)']
    head += ['\t(attr smd exclude_from_pos_files exclude_from_bom)', '\t(duplicate_pad_numbers_are_jumpers no)',
             '\t(fp_rect (start -5.2 -2.6) (end 5.2 2.6) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))']
    for num, x, y in spec:
        dia = 1.0 if num == "2" else 1.6
        head.append('\t(pad "%s" smd circle (at %.2f %.2f) (size %.1f %.1f) (layers "F.Cu" "F.Mask") (solder_mask_margin 0.05))' % (
            num, x - 10, y - 10, dia, dia))
    head += ['\t(embedded_fonts no)', ')']
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, PAD_FP + ".kicad_mod"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(head) + "\n")


def build(out_path):
    port_ab = os.path.join(ELEC, "port-boards-ab", "lib", "RWC_Port_AB.kicad_sym")
    box = hv._box_symbol
    sot = "Package_TO_SOT_SMD:SOT-23-5"
    bi, pas, inp, pin_, pout, out = "bidirectional", "passive", "input", "power_in", "power_out", "output"
    syms = [
        hv._copy(port_ab, "DS28E07"),
        box("RWC_8Pad_B", "J", 7.62, [], [
            ("1", "VBUS", pas), ("5", "GND", pas), ("2", "DET", pas), ("3", "SDA", pas), ("4", "SCL", pas), ("8", "ID", pas),
            ("6", "AUX1", pas), ("7", "AUX2", pas)], footprint=LIB + ":" + PAD_FP, datasheet="docs/specs/rwc-module-standard-v2-draft.zh.md",
            desc="RWC module interface v2 draft, module-side B face pads", pin_verified="rwc-module-standard-v2-draft", step=5.08),
        box("LP2985-33", "U", 10.16, [("1", "VIN", pin_), ("3", "ON/OFF", inp)], [("5", "VOUT", pout), ("4", "BP", pas)],
            bot_pins=[("2", "GND", pin_)], footprint=sot, datasheet="https://www.ti.com/lit/ds/symlink/lp2985.pdf",
            desc="3.3 V 150 mA LDO, 16 V input, SOT-23-5 (TI LP2985)", step=5.08, pad_y=5.08),
        box("STM32G030F6Px", "U", 20.32, [
            ("1", "PB7/I2C1_SDA", bi), ("20", "PB6/I2C1_SCL", bi), ("6", "NRST", inp), ("18", "PA13/SWDIO", bi), ("19", "PA14/SWCLK/BOOT0", bi),
            ("11", "PA4", bi), ("8", "PA1/ADC_IN1", bi), ("2", "PB9/PC14", bi), ("3", "PC15", bi)], [
            ("7", "PA0/ADC_IN0", bi), ("13", "PA6/TIM3_CH1", bi), ("14", "PA7/TIM14_CH1", bi), ("16", "PA11", bi), ("17", "PA12", bi),
            ("15", "PB0", bi), ("12", "PA5", bi), ("9", "PA2/USART2_TX", bi), ("10", "PA3", bi)],
            top_pins=[("4", "VDD", pin_)], bot_pins=[("5", "VSS", pin_)], footprint="Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm",
            datasheet="https://www.st.com/resource/en/datasheet/stm32g030f6.pdf",
            desc="Cortex-M0+ MCU, TSSOP-20 (ST DS12991)", step=5.08, pad_y=3.81),
        box("TMUX1109PW", "U", 12.7, [
            ("4", "S1A", pas), ("5", "S2A", pas), ("6", "S3A", pas), ("7", "S4A", pas), ("13", "S1B", pas), ("12", "S2B", pas),
            ("11", "S3B", pas), ("10", "S4B", pas)], [("8", "DA", pas), ("9", "DB", pas), ("2", "EN", inp), ("1", "A0", inp), ("16", "A1", inp)],
            top_pins=[("14", "VDD", pin_)], bot_pins=[("3", "VSS", pin_), ("15", "GND", pin_)], footprint="Package_SO:TSSOP-16_4.4x5mm_P0.65mm",
            datasheet="https://www.ti.com/lit/ds/symlink/tmux1109.pdf", desc="Dual 4:1 low-leakage analog mux, TSSOP-16 (TI TMUX1109)", step=5.08),
        box("INA826AIDGK", "U", 10.16, [("4", "+IN", inp), ("2", "RG", pas), ("3", "RG", pas), ("1", "-IN", inp)],
            [("7", "VOUT", out), ("6", "REF", inp)], top_pins=[("8", "+VS", pin_)], bot_pins=[("5", "-VS", pin_)],
            footprint="Package_SO:VSSOP-8_3x3mm_P0.65mm", datasheet="https://www.ti.com/lit/ds/symlink/ina826.pdf",
            desc="Instrumentation amplifier, gain = 1 + 49.4k/RG, VSSOP-8 (TI INA826)", step=5.08),
        box("TS5A3166DBV", "U", 7.62, [("1", "NO", pas), ("4", "IN", inp)], [("2", "COM", pas)], top_pins=[("5", "V+", pin_)],
            bot_pins=[("3", "GND", pin_)], footprint=sot, datasheet="https://www.ti.com/lit/ds/symlink/ts5a3166.pdf",
            desc="0.9 ohm SPST analog switch, SOT-23-5 (TI TS5A3166)", step=5.08, pad_y=5.08),
        box("MCP6001T-OT", "U", 7.62, [("3", "+IN", inp), ("4", "-IN", inp)], [("1", "OUT", out)], top_pins=[("5", "VDD", pin_)],
            bot_pins=[("2", "VSS", pin_)], footprint=sot, datasheet="https://ww1.microchip.com/downloads/en/DeviceDoc/20001733L.pdf",
            desc="1 MHz rail-to-rail op amp, SOT-23-5 (Microchip MCP6001)", step=5.08, pad_y=5.08),
        box("BSS138", "Q", 5.08, [("2", "S", pas)], [("3", "D", pas)], top_pins=[("1", "G", inp)], footprint="Package_TO_SOT_SMD:SOT-23",
            datasheet="https://www.onsemi.com/pdf/datasheet/bss138-d.pdf", desc="50 V N-MOSFET, SOT-23 1=G 2=S 3=D (onsemi BSS138)"),
        _two_pin("SMF6V0A", "D", [TRI, ZENER], ("1", "K", pas), ("2", "A", pas), "Diode_SMD:D_SMF",
                 "https://www.vishay.com/docs/85881/smfseries.pdf", "6.0 V unidirectional TVS, SMF (Vishay SMF6V0A)"),
        _two_pin("MBR0520", "D", [TRI, BAR], ("1", "K", pas), ("2", "A", pas), "Diode_SMD:D_SOD-123",
                 "https://www.onsemi.com/pdf/datasheet/mbr0520lt1-d.pdf", "20 V 0.5 A Schottky, SOD-123 (onsemi MBR0520L)"),
        _two_pin("TPD1E10B06", "D", BIDIR, ("1", "IO", pas), ("2", "GND", pas), "Package_SON:Texas_DPY0002A_0.6x1mm_P0.65mm",
                 "https://www.ti.com/lit/ds/symlink/tpd1e10b06.pdf", "Bidirectional 5.5 V 12 pF ESD diode, X1SON-2 (TI TPD1E10B06)"),
        _two_pin("LED", "D", [DOWN, FLOOR] + ARROWS, ("2", "A", pas), ("1", "K", pas), "LED_SMD:LED_0603_1608Metric", "", "Green LED 0603"),
        _two_pin("NTC", "TH", THERM, ("1", "1", pas), ("2", "2", pas), "Resistor_SMD:R_0603_1608Metric",
                 "https://www.murata.com/en-global/products/productdetail?partno=NCP18XH103F03RB", "NTC 10k 1% 0603 (Murata NCP18XH103F03RB)"),
        box("Probe_JST_GH_8", "J", 7.62, [(str(i), n, pas) for i, n in enumerate(("I", "V1+", "V1-", "V2+", "V2-", "G", "GND", "DQ"), 1)], [],
            bot_pins=[("MP", "MP", pas)], footprint="Connector_JST:JST_GH_BM08B-GHS-TBT_1x08-1MP_P1.25mm_Vertical",
            desc="JST GH 8-pin to panel M8 socket", pin_verified="kicad-footprint", pad_y=5.08),
        box("TC2030_SWD", "J", 7.62, [("1", "VCC", pas), ("2", "SWDIO", pas), ("4", "SWCLK", pas), ("3", "nRESET", pas), ("5", "GND", pas),
                                      ("6", "SWO", pas)],
            [], footprint="Connector:Tag-Connect_TC2030-IDC-NL_2x03_P1.27mm_Vertical", datasheet="https://www.tag-connect.com/product/tc2030-idc-nl",
            desc="Tag-Connect TC2030 pads, no part fitted", pin_verified="kicad-footprint", step=2.54),
    ]
    for sym in syms[1:]:
        for item in sym:
            if isinstance(item, list) and item[:2] == ["property", "Pin_Verified"] and item[2] == "verified-datasheet":
                item[2] = PINS_EXCERPT if sym[1] in EXCERPT_ONLY else PINS_FROM
    lib = [S("kicad_symbol_lib"), [S("version"), S(hv.SYM_VERSION)], [S("generator"), "rwc_taste_p1_symbols"], [S("generator_version"), "10.0"]] + syms
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(hv.dump(lib) + "\n")
    _pads(os.path.join(os.path.dirname(out_path), LIB + ".pretty"))
    return [s[1] for s in syms]
