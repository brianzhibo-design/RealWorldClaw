"""Generate crisp SVG block diagram for RWC-H1A Head Board (stdlib only)."""
import importlib.util
import os
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
_BASE_PATH = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools", "draw_svg.py"))
_SPEC = importlib.util.spec_from_file_location("_core_h_draw_svg", _BASE_PATH)
_BASE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_BASE)
FONT, _arrow, _banner, _box, _svg_open = (
    _BASE.FONT, _BASE._arrow, _BASE._banner, _BASE._box, _BASE._svg_open
)


def write_block_diagram(out_path, banner):
    w, h = 1320, 740
    out = _svg_open(w, h, "RWC-H1A Head Board Block Diagram (Draft)")

    _banner(out, w, banner)
    out.append(
        '<text x="24" y="74" font-family="%s" font-size="18" font-weight="700" fill="#0f172a">'
        'RWC-H1A 头部板原理图方框图（HD-draft-0.2 · KiCad 10.0.9 ERC PASS · 整机 ×1）</text>' % FONT
    )
    out.append(
        '<text x="24" y="94" font-family="%s" font-size="12" fill="#475569">'
        '外形 50×40 mm（F30 4× M2.5×6 PA，孔距布线前取自头内框 CAD） · '
        '颈部舵机为 S7 偏航 / S8 俯仰（单线 1 Mbps 半双工 TTL；S6 为夹爪）</text>' % FONT
    )

    # Left: Neck B-side input (W20)
    _box(out, 20, 128, 224, 152, "颈口 B 面（W20 · 260 mm）", [
        "J1A Mini-Fit Jr. 6P (→JB1):",
        "  1-2: +12 V (2×16 AWG)",
        "  3: +5 V (1×20 AWG)",
        "  4-6: GND (3×16 AWG)",
        "清单输入电容: ≤ 100 µF",
        "*颈口 8 A / 1.2 A eFuse",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 20, 300, 224, 192, "颈口信号（W20 J1B）", [
        "J1B GH1.25-8P (→JB2 1:1):",
        "  1: USB_UP_DP  2: USB_UP_DN",
        "  3: USB_GND (R1 0Ω 单点接)",
        "  4: BUS (单线半双工 TTL)",
        "  5: ID (1-Wire DS28E07)",
        "  6: I2C_SDA    7: I2C_SCL",
        "  8: SPARE (NC 未用)",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    # Main PCB frame
    out.append(
        '<rect x="278" y="118" width="668" height="476" rx="10" fill="#ffffff" '
        'stroke="#2563eb" stroke-width="2" stroke-dasharray="9,5"/>'
    )
    out.append(
        '<text x="294" y="139" font-family="%s" font-size="13" font-weight="700" fill="#1e40af">'
        '头部板 PCB（head-board · 50×40 mm · 无板载 MCU / 屏 / 声卡 IC）</text>' % FONT
    )

    _box(out, 296, 154, 240, 134, "输入滤波 / ESD / ID", [
        "D1 SMF15A + D2 SMF5.0A",
        "C1 47µF + C2 10µF (留裕度)",
        "U1 TPD4E05U06 + D3/D4",
        "U2 DS28E07P+ (TSOC-6)",
        "*port-boards UB2 须留 DNP",
        "2.2 k 上拉在核心板 H",
    ], hdr_fill="#fef3c7", stroke="#d97706", hdr_text="#78350f")

    _box(out, 296, 302, 240, 96, "3.3 V 降压（U3）", [
        "TLV62569DBVR (5V → 3.33V)",
        "2.2 µH · 100k/22k · 最大 2 A",
        "供 USB2514B（同核心板 H）",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    _box(out, 296, 418, 240, 154, "辅助 / 遗留预留口", [
        "J2 PH2.0-3P: S7/S8 舵机总线",
        "J6B↔J6 PH2.0-2P (DNP):",
        "  可选 W25 喇叭直通",
        "J7 GH1.25-3P (DNP):",
        "  遗留 W26 顶灯（无驱动/无BOM）",
        "J8 GH1.25-4P (DNP): 备用 I²C",
    ], hdr_fill="#f1f5f9", stroke="#64748b", hdr_text="#334155")

    _box(out, 570, 154, 356, 224, "USB2514B-AEZC 四口集线器（U4 · 24 MHz）", [
        "Y1 ABM8 24 MHz (27p) + R7 12k 1% + ~OCS1..4 10k PU",
        "上行: 核心板 H USB2514B DN1（经颈口）",
        "*DN1 → U5 USBLC6 → J3 (强制 1 口匹配 udev)",
        "DN2  → U6 USBLC6 → J4 (面部屏模块)",
        "DN3  → U7 USBLC6 → J5 (外置 USB 声卡)",
        "DN4 / PRTPWR1..4: NC 未用 · TEST=GND",
        "每口标准草案线序: 1:+5V 2:D- 3:D+ 4:GND (MP=GND)",
        "!36 脚 SQFN 已按 DS00001692C 锁定；主 BOM 暂未单列",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    _box(out, 570, 404, 356, 168, "外置成品模块说明（不自研 IC）", [
        "1. 面部屏 = 微雪 ESP32-S3-Touch-LCD-2.8",
        "   板载 ESP32-S3 (16M/OCT PSRAM) + ST7789",
        "   SPI2 40 MHz: SCLK40/MOSI45/CS42/DC41/RST39/BL5",
        "   经 W24 USB-C 枚举 'RWC Face' (/dev/rwc-face)",
        "2. 声卡 = 微雪 USB TO AUDIO（板载双麦+功放）",
        "   双麦经 T06 硅胶管对左耳孔；驱动 8Ω 3W 喇叭",
    ], hdr_fill="#f3e8ff", stroke="#7c3aed", hdr_text="#4c1d95")

    # Right: Peripherals
    _box(out, 980, 128, 320, 88, "头部摄像头（W23 · J3）", [
        "OV2735 2 MP 96° (面罩右端)",
        "DN1 → /dev/rwc-cam-head (*.1.1:1.0)",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    _box(out, 980, 232, 320, 88, "面部屏（W24 · J4）", [
        "ESP32-S3-Touch-LCD-2.8 (弯头 USB-C)",
        "DN2 → /dev/rwc-face (320×240 横屏)",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    _box(out, 980, 336, 320, 102, "USB 声卡 + 喇叭（J5 / W25）", [
        "微雪 USB TO AUDIO (DN3, UAC)",
        "!缺 W25b 短 USB 线（cables.csv 未列）",
        "W25 → 8 Ω 3 W Φ40 喇叭（F31）",
    ], hdr_fill="#f3e8ff", stroke="#7c3aed", hdr_text="#4c1d95")

    _box(out, 980, 456, 320, 92, "颈部舵机（W21 → W22 · J2）", [
        "PH2.0-3P (核对 1:GND / 3:BUS):",
        "  S7 偏航 (ID 7) → S8 俯仰 (ID 8)",
    ], hdr_fill="#fef3c7", stroke="#d97706", hdr_text="#78350f")

    # Arrows (orthogonal routing along clean gutters, zero box crossings)
    labels = []
    _arrow(out, [(244, 198), (296, 198)], "#b91c1c", 2.2, "arr-r", False, "6P", 270, 190, "middle", labels)
    _arrow(out, [(244, 388), (262, 388), (262, 248), (296, 248)], "#0284c7", 1.8, "arr-b", False,
           "8P", 262, 322, "middle", labels)
    _arrow(out, [(536, 218), (570, 218)], "#0284c7", 1.8, "arr-b", False, "UP", 553, 210, "middle", labels)
    _arrow(out, [(536, 336), (570, 336)], "#15803d", 1.8, "arr-g", False, "3V3", 553, 328, "middle", labels)
    _arrow(out, [(926, 200), (954, 200), (954, 172), (980, 172)], "#15803d", 2.0, "arr-g", False,
           "DN1", 954, 164, "middle", labels)
    _arrow(out, [(926, 276), (980, 276)], "#0284c7", 2.0, "arr-b", False, "DN2", 954, 268, "middle", labels)
    _arrow(out, [(926, 348), (954, 348), (954, 386), (980, 386)], "#6d28d9", 1.8, "arr", False,
           "DN3", 954, 378, "middle", labels)
    _arrow(out, [(536, 480), (554, 480), (554, 584), (954, 584), (954, 502), (980, 502)],
           "#b45309", 1.8, "arr", False, "3P", 954, 494, "middle", labels)
    out.extend(labels)

    # Bottom notes
    out.append(
        '<rect x="20" y="618" width="1280" height="102" rx="8" fill="#fffbeb" '
        'stroke="#d97706" stroke-width="1.4"/>'
    )
    notes = [
        ("重要澄清：颈部舵机为 S7（偏航）/ S8（俯仰），非 S6/S7（S6 为 P1 夹爪）；面部屏与声卡均为外购成品 USB 模块，非本板直驱。", True),
        ("5 V 功耗提醒：head-h1a 清单 5 V 900 mA 稳态 / 1100 mA 峰值，逼近核心板 H 颈口 1.2 A eFuse（屏满亮 + 3 W 喇叭峰值须首台实测）。", False),
        ("已闭合：0 TBD-PINOUT，KiCad 10.0.9 ERC 0e/0w（SMF15A / DS28E07P+ / USB2514B-AEZC / ABM8）；", False),
        ("仍待补：cables.csv 缺 W25b 短 USB 线；W26 顶灯无 BOM/驱动暂留 DNP；H1–H4 F30 精确孔距待取自头内框 CAD。", False),
    ]
    yy = 640
    for txt, bold in notes:
        out.append(
            '<text x="34" y="%d" font-family="%s" font-size="11.5" font-weight="%s" fill="#78350f">%s</text>'
            % (yy, FONT, "700" if bold else "400", txt)
        )
        yy += 20

    out.append("</svg>\n")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))


if __name__ == "__main__":
    p = os.path.normpath(os.path.join(HERE, "..", "exports", "block-diagram.svg"))
    write_block_diagram(p, "DRAFT — preview")
