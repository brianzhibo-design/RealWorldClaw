"""Build lib/RWC_Guard.kicad_sym and lib/RWC_Guard.pretty/ for the RWC-H1A guard board (stdlib only).

Four different boards share this project, so each one gets its own supply symbols
(RING_*, TOF_*, EDGE_* next to +5V / +3V3 / GND of the main board): the cables between
them are checked by verify_sch.py, not hidden behind a global net.

- Supply symbols are derived from the KiCad symbols embedded in hardware/core-board/*.kicad_sch
  (CC BY-SA 4.0), so the whole .kicad_sym file carries that licence.
- RP2040, W25Q32JVSS, TCA9548APWR, AO3401A, crystal, LED and resistor array are drawn here from
  the pin numbers in the KiCad 10 libraries.
- VL53L5CX and VL53L4CD are not in the KiCad libraries. Pin numbers and pad positions follow the
  ST datasheets DS13754 and DS13812 (see lib/README.md) and are drawn here; nothing is copied.
- Footprints in RWC_Guard.pretty/ are original work under CERN-OHL-W-2.0.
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
LIB = "RWC_Guard"

FP_TOF = "ST_VL53L5CX_LGA-16_6.4x3.0mm"
FP_EDGE = "ST_VL53L4CD_LGA-12_4.4x2.4mm"
FP_PAD5 = "WirePad_1x05_P2.00mm"
FP_PAD4 = "WirePad_1x04_P2.00mm"

# Supply symbols: (KiCad symbol they are derived from, new name, description)
RAILS = (
    ("power:+3V3", "+3V3_C", "Main board: switched 3.3 V for the collar (Q1)"),
    ("power:+3V3", "+3V3_E", "Main board: switched 3.3 V for the edge satellites (Q2)"),
    ("power:+3V3", "RING_3V3", "Collar half ring 3.3 V (from W56)"),
    ("power:GND", "RING_GND", "Collar half ring ground (from W56)"),
    ("power:+3V3", "TOF_3V3", "VL53L5CX satellite 3.3 V"),
    ("power:GND", "TOF_GND", "VL53L5CX satellite ground"),
    ("power:+3V3", "EDGE_3V3", "VL53L4CD edge satellite 3.3 V (from W55)"),
    ("power:GND", "EDGE_GND", "VL53L4CD edge satellite ground (from W55)"),
)

# RP2040: GPIO number -> QFN-56 pin
GPIO_PIN = {**{g: g + 2 for g in range(0, 8)}, **{g: g + 3 for g in range(8, 16)},
            **{g: g + 11 for g in range(16, 22)}, 22: 34, 23: 35, 24: 36, 25: 37,
            26: 38, 27: 39, 28: 40, 29: 41}


def _f(v):
    return S(("%.4f" % v).rstrip("0").rstrip("."))


def _font(hide=False, just=None):
    ef = [S("effects"), [S("font"), [S("size"), S("1.27"), S("1.27")]]]
    if just:
        ef.append([S("justify"), S(just)])
    if hide:
        ef.append([S("hide"), S("yes")])
    return ef


def _prop(name, val, x=0.0, y=0.0, hide=True, just=None):
    return [S("property"), name, val, [S("at"), _f(x), _f(y), S("0")], _font(hide, just)]


def _pin(num, name, etype, x, y, angle, length=2.54):
    return [
        S("pin"), S(etype), S("line"), [S("at"), _f(x), _f(y), S(str(angle))], [S("length"), _f(length)],
        [S("name"), name, _font()], [S("number"), str(num), _font()],
    ]


def _stroke(width=0.254):
    return [S("stroke"), [S("width"), _f(width)], [S("type"), S("default")]]


def _fill(kind="none"):
    return [S("fill"), [S("type"), S(kind)]]


def _rect(x0, y0, x1, y1, fill="background", width=0.254):
    return [S("rectangle"), [S("start"), _f(x0), _f(y0)], [S("end"), _f(x1), _f(y1)], _stroke(width), _fill(fill)]


def _line(*pts, width=0.254, fill="none"):
    return [S("polyline"), [S("pts")] + [[S("xy"), _f(x), _f(y)] for x, y in pts], _stroke(width), _fill(fill)]


def _circle(x, y, r, fill="none", width=0.254):
    return [S("circle"), [S("center"), _f(x), _f(y)], [S("radius"), _f(r)], _stroke(width), _fill(fill)]


def _symbol(name, ref, graphics, pins, footprint="", datasheet="", desc="", pin_verified="verified-kicad-lib",
            hide_names=False, hide_numbers=False, on_board=True):
    head = [S("symbol"), name]
    if hide_numbers:
        head.append([S("pin_numbers"), [S("hide"), S("yes")]])
    pn = [S("pin_names"), [S("offset"), S("1.016")]]
    if hide_names:
        pn.append([S("hide"), S("yes")])
    return head + [
        pn, [S("exclude_from_sim"), S("no")], [S("in_bom"), S("yes")], [S("on_board"), S("yes" if on_board else "no")],
        [S("in_pos_files"), S("yes" if on_board else "no")], [S("duplicate_pin_numbers_are_jumpers"), S("no")],
        _prop("Reference", ref, 0, 0, hide=False), _prop("Value", name, 0, -2.54, hide=False),
        _prop("Footprint", footprint), _prop("Datasheet", datasheet), _prop("Description", desc),
        _prop("Pin_Verified", pin_verified),
        [S("symbol"), name + "_0_1"] + graphics, [S("symbol"), name + "_1_1"] + pins,
    ]


def _box(name, ref, box, pins, **kw):
    """Rectangle with pins at given places. pins: (number, name, type, side L/R/T/B, position along that side)."""
    x0, y0, x1, y1 = box
    out = []
    for num, pname, etype, side, pos in pins:
        x, y, ang = {"L": (x0 - 2.54, pos, 0), "R": (x1 + 2.54, pos, 180),
                     "T": (pos, y1 + 2.54, 270), "B": (pos, y0 - 2.54, 90)}[side]
        out.append(_pin(num, pname, etype, x, y, ang))
    return _symbol(name, ref, [_rect(x0, y0, x1, y1)], out, **kw)


def _conn(name, n, fp, desc, with_mp):
    top = (n - 1) * 1.27
    pins = [(i + 1, "Pin_%d" % (i + 1), "passive", "L", top - 2.54 * i) for i in range(n)]
    half_w = 5.08 if with_mp else 3.81
    if with_mp:
        pins.append(("MP", "MountPin", "passive", "B", 3.81))
    return _box(name, "J", (-half_w, -top - 2.54, half_w, top + 2.54), pins,
                footprint=fp, desc=desc, pin_verified="generic-connector-draft")


def _derive(core_board_dir, lib_id, new_name, desc):
    sym = load_from_embedded(core_board_dir, lib_id).node
    old = lib_id.split(":", 1)[1]
    sym[1] = new_name
    for sub in find_all(sym, "symbol"):
        if sub[1].startswith(old + "_"):
            sub[1] = new_name + sub[1][len(old):]
    for p in find_all(sym, "property"):
        if p[1] == "Value":
            p[2] = new_name
        elif p[1] == "Description":
            p[2] = desc
    return sym


def _rp2040():
    pins = [(p, "GPIO%d" % g + ("/ADC%d" % (g - 26) if g >= 26 else ""), "bidirectional", "R", 35.56 - 2.54 * g)
            for g, p in sorted(GPIO_PIN.items())]
    left = [(56, "~{QSPI_SS}", "output", 35.56), (53, "QSPI_SD0", "bidirectional", 33.02),
            (55, "QSPI_SD1", "bidirectional", 30.48), (54, "QSPI_SD2", "bidirectional", 27.94),
            (51, "QSPI_SD3", "bidirectional", 25.4), (52, "QSPI_SCLK", "output", 22.86),
            (20, "XIN", "input", 10.16), (21, "XOUT", "output", 5.08), (26, "RUN", "input", -5.08),
            (24, "SWCLK", "input", -10.16), (25, "SWDIO", "bidirectional", -12.7),
            (47, "USB_DP", "bidirectional", -20.32), (46, "USB_DM", "bidirectional", -22.86),
            (19, "TESTEN", "input", -33.02)]
    pins += [(n, nm, t, "L", y) for n, nm, t, y in left]
    pins += [(n, "IOVDD", "power_in", "T", -13.97 + 2.54 * i) for i, n in enumerate((1, 10, 22, 33, 42, 49))]
    pins += [(48, "USB_VDD", "power_in", "T", 1.27), (43, "ADC_AVDD", "power_in", "T", 3.81),
             (44, "VREG_VIN", "power_in", "T", 6.35), (45, "VREG_VOUT", "power_out", "T", 11.43),
             (23, "DVDD", "power_in", "T", 13.97), (50, "DVDD", "power_in", "T", 16.51),
             (57, "GND", "power_in", "B", 0.0)]
    return _box("RP2040", "U", (-20.32, -43.18, 20.32, 48.26), pins,
                footprint="Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm",
                datasheet="https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf",
                desc="Dual Cortex-M0+ microcontroller, QFN-56")


def _mux():
    pins = []
    for ch, (sd, sc) in enumerate(((4, 5), (6, 7), (8, 9), (10, 11), (13, 14), (15, 16), (17, 18), (19, 20))):
        pins += [(sd, "SD%d" % ch, "bidirectional", "R", 19.05 - 5.08 * ch),
                 (sc, "SC%d" % ch, "output", "R", 16.51 - 5.08 * ch)]
    pins += [(23, "SDA", "bidirectional", "L", 19.05), (22, "SCL", "input", "L", 16.51),
             (3, "~{RESET}", "input", "L", 8.89), (1, "A0", "input", "L", -11.43), (2, "A1", "input", "L", -13.97),
             (21, "A2", "input", "L", -16.51), (24, "VCC", "power_in", "T", 2.54), (12, "GND", "power_in", "B", 2.54)]
    return _box("TCA9548APWR", "U", (-15.24, -22.86, 15.24, 24.13), pins,
                footprint="Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm",
                datasheet="https://www.ti.com/lit/ds/symlink/tca9548a.pdf",
                desc="8-channel I2C switch with reset, address 0x70 + A2..A0, TSSOP-24")


def _tof():
    pins = [("B1", "AVDD", "power_in", "L", 15.24), ("B7", "AVDD", "power_in", "L", 12.7),
            ("A4", "IOVDD", "power_in", "L", 7.62), ("C2", "RSVD6", "passive", "L", -2.54),
            ("C5", "RSVD5", "no_connect", "L", -7.62),
            ("C3", "SDA", "bidirectional", "R", 15.24), ("C4", "SCL", "input", "R", 12.7),
            ("A5", "LPn", "input", "R", 5.08), ("A3", "INT", "open_collector", "R", 0.0),
            ("A1", "I2C_RST", "input", "R", -5.08)]
    gnd = (("C1", "GND"), ("C7", "GND"), ("B4", "THERMALPAD"), ("A2", "RSVD4"), ("A6", "RSVD1"), ("A7", "RSVD2"),
           ("C6", "RSVD3"))
    pins += [(n, nm, "power_in", "B", -7.62 + 2.54 * i) for i, (n, nm) in enumerate(gnd)]
    return _box("VL53L5CX", "U", (-12.7, -17.78, 12.7, 19.05), pins, footprint=LIB + ":" + FP_TOF,
                datasheet="https://www.st.com/resource/en/datasheet/vl53l5cx.pdf",
                desc="Multizone time-of-flight sensor, I2C 0x29 (8-bit 0x52), LGA-16; RSVD pads at the bottom go to GND",
                pin_verified="verified-datasheet")


def _edge():
    pins = [(1, "AVDDVCSEL", "power_in", "L", 7.62), (11, "AVDD", "power_in", "L", 5.08),
            (8, "DNC", "no_connect", "L", -5.08),
            (9, "SDA", "bidirectional", "R", 7.62), (10, "SCL", "input", "R", 5.08),
            (5, "XSHUT", "input", "R", 0.0), (7, "GPIO1", "open_collector", "R", -5.08)]
    pins += [(n, nm, "power_in", "B", -5.08 + 2.54 * i)
             for i, (n, nm) in enumerate(((2, "AVSSVCSEL"), (3, "GND"), (4, "GND2"), (6, "GND3"), (12, "GND4")))]
    return _box("VL53L4CD", "U", (-12.7, -17.78, 12.7, 11.43), pins, footprint=LIB + ":" + FP_EDGE,
                datasheet="https://www.st.com/resource/en/datasheet/vl53l4cd.pdf",
                desc="Single-zone time-of-flight sensor, I2C 0x29 (8-bit 0x52), LGA-12",
                pin_verified="verified-datasheet")


def _pmos():
    g = [
        _circle(1.27, 0, 2.794),
        _line((-2.54, 0), (-0.508, 0)), _line((-0.508, 1.778), (-0.508, -1.778)),
        _line((0, 2.159), (0, 0.889), width=0.381), _line((0, 0.635), (0, -0.635), width=0.381),
        _line((0, -0.889), (0, -2.159), width=0.381),
        _line((0, 1.524), (2.54, 1.524)), _line((2.54, 2.54), (2.54, 0), (0, 0)), _line((0, -1.524), (2.54, -1.524)),
        _line((2.54, -1.524), (2.54, -2.54)),
        _line((2.159, 0), (1.143, 0.381), (1.143, -0.381), (2.159, 0), fill="outline"),
        _line((2.54, 1.524), (3.302, 1.524), (3.302, -1.524), (2.54, -1.524)),
        _line((2.921, 0.381), (3.683, 0.381)),
        _line((3.302, 0.381), (2.921, -0.254), (3.683, -0.254), (3.302, 0.381), fill="outline"),
    ]
    pins = [_pin(1, "G", "input", -5.08, 0, 0), _pin(2, "S", "passive", 2.54, 5.08, 270),
            _pin(3, "D", "passive", 2.54, -5.08, 90)]
    return _symbol("AO3401A", "Q", g, pins, footprint="Package_TO_SOT_SMD:SOT-23",
                   datasheet="https://www.aosmd.com/res/data_sheets/AO3401A.pdf",
                   desc="30 V 4 A P-channel MOSFET, SOT-23 (1=G, 2=S, 3=D), 85 mOhm max at VGS=-2.5 V", hide_names=True)


def _crystal():
    g = [_rect(-1.143, 0.762, 1.143, -0.762), _line((-1.143, 1.27), (1.143, 1.27), width=0.381),
         _line((-1.143, -1.27), (1.143, -1.27), width=0.381), _line((0, 1.27), (0, 2.54)), _line((0, -1.27), (0, -2.54)),
         _line((-1.524, 2.286), (-2.032, 2.286), (-2.032, -2.286), (-1.524, -2.286), width=0.1524)]
    pins = [_pin(1, "1", "passive", 0, 5.08, 270), _pin(3, "3", "passive", 0, -5.08, 90),
            _pin(2, "2", "passive", -5.08, 1.27, 0, 3.048), _pin(4, "4", "passive", -5.08, -1.27, 0, 3.048)]
    return _symbol("Crystal_12MHz_GND24", "Y", g, pins, footprint="Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
                   datasheet="https://abracon.com/Resonators/abm8.pdf",
                   desc="12 MHz crystal, 3.2 x 2.5 mm, case on pins 2 and 4", hide_names=True)


def _led():
    g = [_line((-1.27, 1.27), (1.27, 1.27), (0, -1.27), (-1.27, 1.27)), _line((-1.27, -1.27), (1.27, -1.27)),
         _line((0, 1.27), (0, 2.54), width=0), _line((0, -1.27), (0, -2.54), width=0),
         _line((1.778, 0.254), (3.048, -1.016)), _line((2.413, -0.889), (3.048, -1.016), (2.921, -0.381)),
         _line((1.778, 1.397), (3.048, 0.127)), _line((2.413, 0.254), (3.048, 0.127), (2.921, 0.762))]
    pins = [_pin(1, "K", "passive", 0, -3.81, 90, 1.27), _pin(2, "A", "passive", 0, 3.81, 270, 1.27)]
    return _symbol("LED", "D", g, pins, footprint="LED_SMD:LED_0603_1608Metric", desc="LED, 1=K 2=A",
                   hide_names=True, hide_numbers=True)


def _rpack():
    g = [_rect(-3.81, -5.08, 3.81, 5.08)]
    pins = []
    for i in range(4):
        y = 3.81 - 2.54 * i
        g += [_rect(-1.905, y - 0.635, 1.905, y + 0.635, fill="none"), _line((-3.81, y), (-1.905, y)),
              _line((1.905, y), (3.81, y))]
        pins += [_pin(i + 1, "R%d.1" % (i + 1), "passive", -6.35, y, 0),
                 _pin(8 - i, "R%d.2" % (i + 1), "passive", 6.35, y, 180)]
    return _symbol("R_Pack04", "RN", g, pins, footprint="Resistor_SMD:R_Array_Convex_4x0402",
                   desc="4 isolated resistors, pairs 1-8 2-7 3-6 4-5", hide_names=True)


def _sw_nc():
    g = [_circle(-2.032, 0, 0.508), _circle(2.032, 0, 0.508), _line((-1.524, 0.127), (2.413, 0.508)),
         _line((0, 0.381), (0, 2.032), width=0.1524), _line((-1.27, 2.032), (1.27, 2.032))]
    pins = [_pin(1, "COM", "passive", -5.08, 0, 0), _pin(2, "NC", "passive", 5.08, 0, 180)]
    return _symbol("SW_Bumper_NC", "SW", g, pins, desc="Bumper micro switch, normally closed contact used",
                   pin_verified="part-not-selected", hide_names=True, hide_numbers=True, on_board=False)


def _splice():
    g = [_rect(-2.54, -2.54, 2.54, 2.54)]
    pins = [_pin(1, "1", "passive", -5.08, 1.27, 0), _pin(2, "2", "passive", -5.08, -1.27, 0)]
    return _symbol("WireJoint_01x02", "J", g, pins, desc="Two crimped or soldered wire joints in the hood (no PCB)",
                   pin_verified="generic-connector-draft", hide_names=True, on_board=False)


def _write_fp(pretty_dir, name, descr, tags, body, pads, ref_y, val_y):
    lines = [
        '(footprint "%s"' % name, '\t(version 20260206)', '\t(generator "rwc_guard_build_lib")',
        '\t(layer "F.Cu")', '\t(descr "%s")' % descr, '\t(tags "%s")' % tags,
        '\t(property "Reference" "REF**"', '\t\t(at 0 %.2f 0)' % ref_y, '\t\t(layer "F.SilkS")',
        '\t\t(effects (font (size 1 1) (thickness 0.15)))', '\t)',
        '\t(property "Value" "%s"' % name, '\t\t(at 0 %.2f 0)' % val_y, '\t\t(layer "F.Fab")',
        '\t\t(effects (font (size 1 1) (thickness 0.15)))', '\t)',
        '\t(attr smd)', '\t(duplicate_pad_numbers_are_jumpers no)',
    ] + body + pads + ['\t(embedded_fonts no)', ')']
    with open(os.path.join(pretty_dir, name + ".kicad_mod"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def _outline(w, h, court):
    """Body outline on Fab, courtyard, and a dot beside pad 1 (bottom right, seen from the top)."""
    x, y = w / 2, h / 2
    return [
        '\t(fp_rect (start %.2f %.2f) (end %.2f %.2f) (stroke (width 0.1) (type solid)) (fill none) (layer "F.Fab"))'
        % (-x, -y, x, y),
        '\t(fp_rect (start %.2f %.2f) (end %.2f %.2f) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))'
        % (-x - court, -y - court, x + court, y + court),
        '\t(fp_circle (center %.2f %.2f) (end %.2f %.2f) (stroke (width 0.15) (type solid)) (fill solid) '
        '(layer "F.SilkS"))' % (x + 0.35, y + 0.35, x + 0.5, y + 0.35),
    ]


def _smd(num, x, y, w, h):
    return '\t(pad "%s" smd rect (at %.3f %.3f) (size %.3f %.3f) (layers "F.Cu" "F.Mask" "F.Paste"))' % (num, x, y, w, h)


def tof_pads():
    """VL53L5CX land pattern, top view, KiCad axes (y down): row A at the bottom, row C at the top."""
    pads = [("A%d" % (i + 1), 2.25 - 0.75 * i, 1.05, 0.5, 0.5) for i in range(7)]
    pads += [("B1", 2.65, 0.0, 0.5, 0.5), ("B4", 0.0, 0.0, 2.316, 1.2), ("B7", -2.65, 0.0, 0.5, 0.5)]
    return pads + [("C%d" % (i + 1), 2.25 - 0.75 * i, -1.05, 0.5, 0.5) for i in range(7)]


def edge_pads():
    """VL53L4CD land pattern, top view, KiCad axes: 1..5 bottom row right to left, 6 left, 7..11 top row, 12 right."""
    pads = [(str(i + 1), 1.6 - 0.8 * i, 0.8, 0.5, 0.5) for i in range(5)] + [("6", -1.6, 0.0, 0.5, 0.5)]
    return pads + [(str(i + 7), -1.6 + 0.8 * i, -0.8, 0.5, 0.5) for i in range(5)] + [("12", 1.6, 0.0, 0.5, 0.5)]


def write_footprints(pretty_dir):
    os.makedirs(pretty_dir, exist_ok=True)
    _write_fp(pretty_dir, FP_TOF,
              "ST VL53L5CX, optical LGA-16, 6.4 x 3.0 x 1.55 mm; keep the cover side free, vias under pad B4 for heat",
              "VL53L5CX time of flight multizone", _outline(6.4, 3.0, 0.25), [_smd(*p) for p in tof_pads()], -2.9, 3.1)
    _write_fp(pretty_dir, FP_EDGE, "ST VL53L4CD, optical LGA-12, 4.4 x 2.4 x 1.0 mm; keep the cover side free",
              "VL53L4CD time of flight", _outline(4.4, 2.4, 0.25), [_smd(*p) for p in edge_pads()], -2.6, 2.8)
    for name, n in ((FP_PAD5, 5), (FP_PAD4, 4)):
        x0 = -(n - 1) * 1.0
        w = (n - 1) * 2.0 + 1.2
        _write_fp(pretty_dir, name, "%d solder pads for wires up to 26 AWG, 2.0 mm pitch (provisional)" % n,
                  "wire solder pads", _outline(w + 0.4, 2.8, 0.25),
                  ['\t(pad "%d" smd rect (at %.2f 0) (size 1.2 2.4) (layers "F.Cu" "F.Mask"))' % (i + 1, x0 + 2.0 * i)
                   for i in range(n)], -2.6, 2.8)


def build(out_path, core_board_dir):
    """Write lib/RWC_Guard.kicad_sym and lib/RWC_Guard.pretty/; return the symbol names."""
    write_footprints(os.path.join(os.path.dirname(out_path), LIB + ".pretty"))
    gh = "Connector_JST:JST_GH_BM%02dB-GHS-TBT_1x%02d-1MP_P1.25mm_Vertical"
    syms = [_derive(core_board_dir, src, name, desc) for src, name, desc in RAILS]
    syms += [
        _rp2040(),
        _box("W25Q32JVSS", "U", (-12.7, -11.43, 12.7, 11.43),
             [(1, "~{CS}", "input", "R", 6.35), (5, "DI/IO0", "bidirectional", "R", 3.81),
              (2, "DO/IO1", "bidirectional", "R", 1.27), (3, "~{WP}/IO2", "bidirectional", "R", -1.27),
              (7, "~{HOLD}/IO3", "bidirectional", "R", -3.81), (6, "CLK", "input", "R", -6.35),
              (8, "VCC", "power_in", "T", -5.08), (4, "GND", "power_in", "B", -5.08)],
             footprint="Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
             datasheet="https://www.winbond.com/resource-files/w25q32jv%20revg%2003272018%20plus.pdf",
             desc="32 Mbit quad SPI flash, SOIC-8 208 mil"),
        _mux(), _tof(), _edge(), _pmos(), _crystal(), _led(), _rpack(), _sw_nc(), _splice(),
        _conn("Conn_01x04_MountingPin", 4, gh % (4, 4), "JST GH 1.25 mm 4-pin header with mounting tabs", True),
        _conn("Conn_01x06_MountingPin", 6, gh % (6, 6), "JST GH 1.25 mm 6-pin header with mounting tabs", True),
        _conn("Conn_01x07_MountingPin", 7, gh % (7, 7), "JST GH 1.25 mm 7-pin header with mounting tabs", True),
        _conn("Conn_01x08_MountingPin", 8, gh % (8, 8), "JST GH 1.25 mm 8-pin header with mounting tabs", True),
        _conn("WirePads_01x04", 4, LIB + ":" + FP_PAD4, "4 wire solder pads", False),
        _conn("WirePads_01x05", 5, LIB + ":" + FP_PAD5, "5 wire solder pads", False),
    ]
    lib = [S("kicad_symbol_lib"), [S("version"), S(SYM_VERSION)], [S("generator"), "rwc_guard_build_lib"],
           [S("generator_version"), "10.0"]] + copy.deepcopy(syms)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(dump(lib) + "\n")
    return [s[1] for s in syms]
