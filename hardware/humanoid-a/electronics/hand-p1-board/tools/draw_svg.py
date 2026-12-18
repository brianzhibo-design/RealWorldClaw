"""Generate crisp SVG block diagram for RWC-H1A Hand P1 Board (stdlib only)."""

import importlib.util
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
_SPEC = importlib.util.spec_from_file_location(
    "_core_h_draw_svg", os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools", "draw_svg.py"))
)
_BASE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_BASE)
FONT, _arrow, _banner, _box, _svg_open = _BASE.FONT, _BASE._arrow, _BASE._banner, _BASE._box, _BASE._svg_open


def write_block_diagram(out_path, banner):
    w, h = 1240, 620
    out = _svg_open(w, h, "RWC-H1A Hand P1 Board Block Diagram (Draft)")
    labels = []
    _banner(out, w, banner)
    out.append(
        '<text x="24" y="74" font-family="%s" font-size="18" font-weight="700" fill="#0f172a">'
        "RWC-H1A 夹爪板 P1 原理图方框图（P1-draft-0.2 · KiCad 10.0.9 ERC PASS · 整机 ×2）</text>" % FONT
    )
    out.append(
        '<text x="24" y="94" font-family="%s" font-size="12" fill="#475569">'
        "装于 P1 壳体 04-001 · S6 夹爪舵机（ID 6，1 Mbps TTL） + NAU7802（I²C 0x2A） + 2 kg 称重梁</text>" % FONT
    )

    _box(
        out,
        20,
        130,
        224,
        150,
        "腕口 B 面（W40 · 50 mm）",
        [
            "J1A Mini-Fit Jr. 6P (→JB1):",
            "  1-2: +12 V (臂板 4 A eFuse)",
            "  3: +5 V (臂板 1.2 A eFuse)",
            "  4-6: GND",
            "清单输入电容: ≤ 47 µF",
        ],
        hdr_fill="#fee2e2",
        stroke="#dc2626",
        hdr_text="#7f1d1d",
    )

    _box(
        out,
        20,
        304,
        224,
        174,
        "腕口信号（W40 J1B）",
        [
            "J1B GH1.25-8P (→JB2 1:1):",
            "  1-3: USB (NC 未用)",
            "  4: BUS_SERVO (单线 TTL)",
            "  5: ID_1W (DS28E07)",
            "  6-7: I2C_SDA / SCL",
            "  8: SPARE (NC 未用)",
        ],
        hdr_fill="#e0f2fe",
        stroke="#0284c7",
        hdr_text="#0c4a6e",
    )

    out.append(
        '<rect x="278" y="120" width="600" height="366" rx="10" fill="#ffffff" '
        'stroke="#2563eb" stroke-width="2" stroke-dasharray="9,5"/>'
    )
    out.append(
        '<text x="294" y="141" font-family="%s" font-size="13" font-weight="700" fill="#1e40af">'
        "夹爪板 P1 PCB（hand-p1-board · 无独立 NTC）</text>" % FONT
    )

    _box(
        out,
        296,
        158,
        260,
        134,
        "输入滤波 / ESD / 识别",
        [
            "D1 SMF15A + D2 SMF5.0A",
            "C1 22µF + C2 10µF (32.1 µF)",
            "D3–D6 ESD5Z6.0 (BUS/ID/I²C)",
            "U2 DS28E07P+ (TSOC-6, 0x1101)",
            "*含 0x60–0x7F 称重标定区",
            "*port-boards UB2 须留 DNP",
        ],
        hdr_fill="#fef3c7",
        stroke="#d97706",
        hdr_text="#78350f",
    )

    _box(
        out,
        296,
        316,
        260,
        108,
        "3.3 V 降压（U3）",
        [
            "TLV62569DBVR (5V → 3.33V)",
            "2.2 µH · 100k/22k",
            "供 NAU7802 DVDD（内部 3.0 V",
            "LDO 再为模拟与电桥供电）",
        ],
        hdr_fill="#dcfce7",
        stroke="#16a34a",
        hdr_text="#14532d",
    )

    _box(
        out,
        588,
        158,
        272,
        198,
        "NAU7802SGI 24 位 ADC（U4）",
        [
            "Nuvoton SOP-16 · I²C 0x2A (13/14)",
            "15=DVDD(+3V3), 9=DVSS, 10=XIN(GND)",
            "CTRL1=0x2F: 3.0 V LDO, 增益 128",
            "CTRL2=0x30: 80 SPS · 0x1C PGA_CAP",
            "  C13 330 pF 跨 VIN2P/VIN2N",
            "AVDD=REFP (C10 1µF + C11 100n)",
            "R3/R4 100Ω + C14 100n 差分滤波",
            "D7/D8 ESD5Z6.0 保护电桥输入",
        ],
        hdr_fill="#f3e8ff",
        stroke="#7c3aed",
        hdr_text="#4c1d95",
    )

    _box(
        out,
        588,
        376,
        272,
        90,
        "舵机总线与温度来源",
        [
            "J2 PH2.0-3P: S6 (ID 6, 12 V)",
            "与臂 S1–S5 同段（无独立缓冲）",
            "温度取自 S6 0x3F，无外接 NTC",
        ],
        hdr_fill="#f1f5f9",
        stroke="#64748b",
        hdr_text="#334155",
    )

    _box(
        out,
        916,
        148,
        304,
        134,
        "2 kg 称重梁（W42 · 160 mm）",
        [
            "J3 GH1.25-4P (A 指 6×12×47):",
            "  1: E+ (3.0 V 红)  2: E- (GND 黑)",
            "  3: S- (白)        4: S+ (绿)",
            "!严禁改用 1 kg（上限 20 N 过载）",
            "留 60 mm 自由段适配 28 mm 行程",
        ],
        hdr_fill="#f3e8ff",
        stroke="#7c3aed",
        hdr_text="#4c1d95",
    )

    _box(
        out,
        916,
        336,
        304,
        118,
        "S6 夹爪舵机（W41 · 80 mm）",
        [
            "J2 PH2.0-3P (ST3215, ID 6):",
            "  核对 1:GND / 2:+12V / 3:BUS",
            "  0x10 力矩上限 ≤ 150 (15%, ~22 N)",
            "  软指上限 8 N / 硬指 20 N",
        ],
        hdr_fill="#fef3c7",
        stroke="#d97706",
        hdr_text="#78350f",
    )

    _arrow(out, [(244, 204), (296, 204)], "#b91c1c", 2.2, "arr-r", False, "6P", 270, 196, "middle", labels)
    _arrow(
        out,
        [(244, 390), (262, 390), (262, 248), (296, 248)],
        "#0284c7",
        1.8,
        "arr-b",
        False,
        "8P",
        262,
        320,
        "middle",
        labels,
    )
    _arrow(out, [(556, 224), (588, 224)], "#6d28d9", 1.8, "arr", False, "I2C", 572, 216, "middle", labels)
    _arrow(out, [(556, 340), (588, 340)], "#15803d", 1.6, "arr-g", False, "3V3", 572, 332, "middle", labels)
    _arrow(out, [(860, 218), (916, 218)], "#6d28d9", 2.0, "arr", False, "W42", 888, 210, "middle", labels)
    _arrow(out, [(860, 412), (916, 412)], "#b45309", 2.0, "arr", False, "W41", 888, 404, "middle", labels)
    out.extend(labels)

    out.append(
        '<rect x="20" y="512" width="1200" height="84" rx="8" fill="#fffbeb" stroke="#d97706" stroke-width="1.4"/>'
    )
    for i, (txt, bold) in enumerate(
        (
            (
                "温度与量程：P1 无外接 NTC（grip_temp_max=70 °C 读 S6 内部寄存器 0x3F）；称重梁必须选 2 kg，严禁 1 kg。",
                True,
            ),
            (
                "已闭合：0 TBD-PINOUT，KiCad 10.0.9 ERC 0e/0w（SMF15A / DS28E07P+ / NAU7802SGI SOP-16）；04-001 固定螺钉孔距待 CAD 冻结。",
                False,
            ),
            ("若 TLV62569 开关纹波影响 24 位 ADC 零点噪声，首台可替换为低噪声 3.3 V LDO（5 V 稳态仅 50 mA）。", False),
        )
    ):
        out.append(
            '<text x="34" y="%d" font-family="%s" font-size="11.5" font-weight="%s" fill="#78350f">%s</text>'
            % (536 + i * 21, FONT, "700" if bold else "400", txt)
        )
    out.append("</svg>\n")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))
