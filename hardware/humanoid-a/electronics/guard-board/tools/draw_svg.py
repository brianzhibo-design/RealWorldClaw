"""Block diagram of the RWC-H1A guard board and its satellites (stdlib only)."""
import importlib.util
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
_SPEC = importlib.util.spec_from_file_location(
    "_core_h_draw_svg", os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools", "draw_svg.py")))
_BASE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_BASE)
FONT, _arrow, _banner, _box, _svg_open = _BASE.FONT, _BASE._arrow, _BASE._banner, _BASE._box, _BASE._svg_open

RED = {"hdr_fill": "#fee2e2", "stroke": "#dc2626", "hdr_text": "#7f1d1d"}
BLUE = {"hdr_fill": "#e0f2fe", "stroke": "#0284c7", "hdr_text": "#0c4a6e"}
AMBER = {"hdr_fill": "#fef3c7", "stroke": "#d97706", "hdr_text": "#78350f"}
GREEN = {"hdr_fill": "#dcfce7", "stroke": "#16a34a", "hdr_text": "#14532d"}
PINK = {"hdr_fill": "#fce7f3", "stroke": "#be185d", "hdr_text": "#831843"}


def _text(out, x, y, size, s, bold=False, color="#0f172a"):
    out.append('<text x="%d" y="%d" font-family="%s" font-size="%s" font-weight="%d" fill="%s">%s</text>'
               % (x, y, FONT, size, 700 if bold else 400, color, s))


def _frame(out, x, y, w, h, title, color):
    out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="10" fill="#ffffff" stroke="%s" stroke-width="2" '
               'stroke-dasharray="9,5"/>' % (x, y, w, h, color))
    _text(out, x + 14, y + 21, 13, title, True, color)


def write_block_diagram(out_path, banner, rev):
    w, h = 1320, 740
    out = _svg_open(w, h, "RWC-H1A Guard Board Block Diagram (%s)" % rev)
    labels = []
    _banner(out, w, banner)
    _text(out, 24, 74, 18, "RWC-H1A 感知系统方框图（原理图版 %s）" % rev, True)
    _text(out, 24, 94, 12, "感知主板 ×1 · 领圈半环 ×2 · 多区测距小板 ×12 · 边沿小板 ×8 · 防撞圈回路 ×4 · 固件尚未编写", color="#475569")

    _box(out, 20, 130, 220, 134, "底盘板 A（J5，W54）", [
        "1-2: +5 V  3-4、7: GND",
        "5-6: I2C_SDA / SCL",
        "同一条腰口 I²C 上还有",
        "IMU 0x6A；上拉在核心板",
        "!腰口 5 V eFuse ≥ 1.20 A",
    ], **RED)

    _frame(out, 290, 116, 620, 600, "感知主板（guard-board.kicad_sch，第 1 页）", "#2563eb")
    _box(out, 310, 150, 260, 104, "输入与 3.33 V", [
        "D1 SMF5.0A · C1 22 µF",
        "U1 TLV62569（2 A）",
        "只允许一个半环在测距：",
        "全部同时测最多 1.35 A，可能跳闸",
    ], **AMBER)
    _box(out, 310, 286, 260, 186, "U2 RP2040", [
        "GP0/1: 腰口从机 0x30",
        "GP2/3: 边沿总线（I2C1）",
        "GP4/5、GP6/7: 领圈前、后（PIO）",
        "GP8: U4 复位",
        "GP9/10: 传感器电源开关",
        "GP26-29: 防撞圈 FR FL RL RR",
        "U3 W25Q32 · Y1 12 MHz",
        "*对核心板只露 32 字节寄存器块",
    ], **BLUE)
    _box(out, 310, 504, 260, 88, "J2 USB（DNP，只在桌面刷机用）", [
        "按住 SW1 BOOTSEL 上电",
        "SWD: TP6-TP8",
    ], **GREEN)
    _box(out, 640, 150, 250, 104, "Q1 / Q2 AO3401A 电源开关", [
        "+3V3_C: 领圈  +3V3_E: 边沿",
        "默认关，低电平开",
        "约 23 V/ms 上升；卡死时断电重启",
    ], **AMBER)
    _box(out, 640, 286, 250, 88, "JC1 / JC2（W56 ×2）", [
        "1-2: +3V3_C  3-4: GND",
        "5-6: SDA / SCL（400 kHz）",
    ], **BLUE)
    _box(out, 640, 406, 250, 88, "U4 TCA9548A（0x70）", [
        "通道 0-7 = EDGE 位 0-7",
        "每路上拉 4.7 kΩ 到 +3V3_E",
    ], **BLUE)
    _box(out, 640, 526, 250, 172, "JH1-JH4（W55 ×4）", [
        "1: +3V3_E  2: GND",
        "3-4: 小板 a SDA / SCL",
        "5-6: 小板 b SDA / SCL",
        "7: BUMP  8: GND",
        "BUMP: 10 kΩ 上拉 + 1 kΩ / 100 nF",
        "到 ADC，U6 ESD",
    ], **PINK)

    _frame(out, 960, 116, 340, 300, "领圈（第 2 页）", "#0284c7")
    _box(out, 978, 150, 304, 104, "领圈半环 ×2", [
        "U201 TCA9548A（0x71）",
        "通道 0-3 下排，4-5 上排，6-7 空",
        "两半环在两条总线上，板子相同",
    ], **BLUE)
    _box(out, 978, 294, 304, 104, "VL53L5CX 小板 ×12", [
        "5 线：3V3 GND SDA SCL LPn",
        "0x29，由通道区分",
        "3.3 V 约 95 mA 典型，130 mA 最大",
    ], **GREEN)
    _frame(out, 960, 436, 340, 280, "轮舱 ×4（第 3 页）", "#be185d")
    _box(out, 978, 470, 304, 88, "VL53L4CD 边沿小板 ×8", [
        "4 线：3V3 GND SDA SCL（0x29）",
        "朝下看轮子外侧的地面",
    ], **GREEN)
    _box(out, 978, 578, 304, 122, "防撞圈回路 ×4", [
        "常闭微动开关串联，远端 10 kΩ",
        "没碰到 1.65 V",
        "碰到、断线、没插 3.3 V",
        "短路 0 V",
    ], **PINK)

    _arrow(out, [(240, 197), (310, 197)], "#b91c1c", 2.4, "arr-r")
    _arrow(out, [(130, 264), (130, 340), (310, 340)], "#1d4ed8", 1.8, "arr-b", label="I²C 0x30", lx=170, ly=334, label_layer=labels)
    _arrow(out, [(440, 254), (440, 286)], "#b91c1c", 2.0, "arr-r")
    _arrow(out, [(570, 202), (640, 202)], "#b91c1c", 2.4, "arr-r")
    _arrow(out, [(570, 330), (640, 330)], "#1d4ed8", 1.8, "arr-b")
    _arrow(out, [(570, 440), (640, 440)], "#1d4ed8", 1.8, "arr-b")
    _arrow(out, [(765, 494), (765, 526)], "#1d4ed8", 1.8, "arr-b")
    _arrow(out, [(640, 630), (600, 630), (600, 460), (570, 460)], "#be185d", 1.8, "arr-m")
    _arrow(out, [(440, 504), (440, 472)], "#15803d", 1.8, "arr-g", dash=True)
    _arrow(out, [(890, 330), (935, 330), (935, 202), (978, 202)], "#1d4ed8", 2.0, "arr-b")
    _arrow(out, [(1130, 254), (1130, 294)], "#1d4ed8", 1.8, "arr-b")
    _arrow(out, [(890, 580), (935, 580), (935, 514), (978, 514)], "#1d4ed8", 2.0, "arr-b")
    _arrow(out, [(978, 640), (890, 640)], "#be185d", 1.8, "arr-m")
    out += labels + ["</svg>"]
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
