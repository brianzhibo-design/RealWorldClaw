"""Generate crisp SVG block diagram for RWC-H1A Base Board A (stdlib only)."""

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
    w, h = 1280, 680
    out = _svg_open(w, h, "RWC-H1A Base Board A Block Diagram (Draft)")
    labels = []
    _banner(out, w, banner)
    out.append(
        '<text x="24" y="74" font-family="%s" font-size="18" font-weight="700" fill="#0f172a">'
        "RWC-H1A 底盘板 A 原理图方框图（BA-draft-0.3 · KiCad 10.0.9 ERC PASS · 整机 ×1）</text>" % FONT
    )
    out.append(
        '<text x="24" y="94" font-family="%s" font-size="12" fill="#475569">'
        "外形 60×56 mm（A12 4× M3×6，孔距取自 CAD） · 四轮舵机 S11–S14 星形并联（单线 1 Mbps TTL，不菊链）</text>"
        % FONT
    )

    _box(
        out,
        20,
        130,
        224,
        150,
        "腰口 B 面（W50 · 350 mm）",
        [
            "J1A Mini-Fit Jr. 6P (→JB1):",
            "  1-2: +12 V (2×16 AWG)",
            "  3: +5 V (1×20 AWG)",
            "  4-6: GND (3×16 AWG)",
            "清单输入电容: ≤ 220 µF",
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
        192,
        "腰口信号（W50 J1B）",
        [
            "J1B GH1.25-8P (→JB2 1:1):",
            "  1-2: WAIST_USB DP/DN",
            "  3: WAIST_USB_GND (隔离)",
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
        '<rect x="278" y="120" width="644" height="416" rx="10" fill="#ffffff" '
        'stroke="#2563eb" stroke-width="2" stroke-dasharray="9,5"/>'
    )
    out.append(
        '<text x="294" y="141" font-family="%s" font-size="13" font-weight="700" fill="#1e40af">'
        "底盘板 A PCB（base-board-a · 60×56 mm）</text>" % FONT
    )

    _box(
        out,
        296,
        158,
        286,
        128,
        "输入滤波 / ESD / 识别",
        [
            "D1 SMF15A + D2 SMF5.0A",
            "C1 100µF + C2 10µF (留裕度)",
            "U1 TPD4E05U06 + D3/D4",
            "U2 DS28E07P+ (TSOC-6, 0x1003)",
            "*port-boards UB2 须留 DNP",
        ],
        hdr_fill="#fef3c7",
        stroke="#d97706",
        hdr_text="#78350f",
    )

    _box(
        out,
        296,
        308,
        286,
        100,
        "3.3 V 降压（U3）",
        [
            "TLV62569DBVR (5V → 3.33V)",
            "2.2 µH · 100k/22k · 最大 2 A",
            "供 IMU（同核心板 H U2）",
        ],
        hdr_fill="#dcfce7",
        stroke="#16a34a",
        hdr_text="#14532d",
    )

    _box(
        out,
        296,
        428,
        286,
        90,
        "可选 DN4 USB（J4 · DNP）",
        [
            "GH1.25-4P (1:+5V 2:D- 3:D+ 4:UGND)",
            "R1 0Ω (DNP 单点接 GND)",
            "对应 99-rwc.rules rwc-cam-waist",
        ],
        hdr_fill="#f1f5f9",
        stroke="#64748b",
        hdr_text="#334155",
    )

    _box(
        out,
        614,
        158,
        290,
        154,
        "6 轴 I²C IMU LSM6DSLTR（U4 · 0x6A）",
        [
            "ST DS11475 LGA-14L · SA0=GND (0x6A)",
            "CS=+3V3 (I²C) · SDX/SCX=GND (Mode 1)",
            "core.cpp:1102-1103,1287-1289:",
            "  0x0F WHO_AM_I=0x6A (兼容 6A/6C/69)",
            "  0x10=0x40 (104 Hz, ±2 g), 0x28 读",
            "2.2 kΩ 上拉在核心板 H · C9/C10 去耦",
        ],
        hdr_fill="#f3e8ff",
        stroke="#7c3aed",
        hdr_text="#4c1d95",
    )

    _box(
        out,
        614,
        336,
        290,
        182,
        "四路并联总线母排",
        [
            "4× PH2.0-3P 直接并联 (不菊链):",
            "  +12V / GND / BUS_SERVO",
            "  J2A: S11 右前 (W51, 420 mm)",
            "  J2B: S12 左前 (W51, 420 mm)",
            "  J3A: S13 左后 (W52, 470 mm)",
            "  J3B: S14 右后 (W52, 470 mm)",
            "*单线断不影响其余三轮",
        ],
        hdr_fill="#fef3c7",
        stroke="#d97706",
        hdr_text="#78350f",
    )

    _box(
        out,
        960,
        130,
        300,
        160,
        "前两轮（W51 · 各 420 mm）",
        [
            "ST3215 轮式模式 (12 V):",
            "  J2A → w1_fr 右前 (ID 11, 45°)",
            "  J2B → w2_fl 左前 (ID 12, 135°)",
            "核对 PH2.0-3P 1:GND / 3:BUS",
            "*sign 首台逐轮核对",
        ],
        hdr_fill="#fee2e2",
        stroke="#dc2626",
        hdr_text="#7f1d1d",
    )

    _box(
        out,
        960,
        314,
        300,
        132,
        "后两轮（W52 · 各 470 mm）",
        [
            "ST3215 轮式模式 (12 V):",
            "  J3A → w3_rl 左后 (ID 13, 225°)",
            "  J3B → w4_rr 右后 (ID 14, 315°)",
            "经摆梁留 30 mm U 弯",
        ],
        hdr_fill="#fee2e2",
        stroke="#dc2626",
        hdr_text="#7f1d1d",
    )

    _box(
        out,
        960,
        460,
        300,
        90,
        "感知主板 guard-board（J5 · W54）",
        [
            "GH1.25-7P：1-2 +5V  3-4、7 GND  5-6 I²C",
            "从机 0x30；5 V 最大约 0.93 A",
            "*H1–H4 安装孔 A12：4× M3×6，NC",
        ],
        hdr_fill="#e0f2fe",
        stroke="#0284c7",
        hdr_text="#0c4a6e",
    )

    _arrow(out, [(244, 204), (296, 204)], "#b91c1c", 2.2, "arr-r", False, "6P", 270, 196, "middle", labels)
    _arrow(
        out,
        [(244, 400), (262, 400), (262, 248), (296, 248)],
        "#0284c7",
        1.8,
        "arr-b",
        False,
        "8P",
        262,
        326,
        "middle",
        labels,
    )
    _arrow(out, [(582, 218), (614, 218)], "#6d28d9", 1.8, "arr", False, "I2C", 598, 210, "middle", labels)
    _arrow(out, [(582, 358), (614, 358)], "#15803d", 1.6, "arr-g", False, "3V3", 598, 350, "middle", labels)
    _arrow(
        out,
        [(904, 386), (938, 386), (938, 210), (960, 210)],
        "#b91c1c",
        2.0,
        "arr-r",
        False,
        "W51",
        940,
        200,
        "middle",
        labels,
    )
    _arrow(
        out,
        [(904, 420), (938, 420), (938, 380), (960, 380)],
        "#b91c1c",
        2.0,
        "arr-r",
        False,
        "W52",
        940,
        370,
        "middle",
        labels,
    )
    out.extend(labels)

    out.append(
        '<rect x="20" y="562" width="1240" height="96" rx="8" fill="#fffbeb" stroke="#d97706" stroke-width="1.4"/>'
    )
    for i, (txt, bold) in enumerate(
        (
            (
                "重要澄清：cables.csv 将 W51/W52 俗称“总线 A/B”，实际 4 路共享同一根腰口 BUS_SERVO（核心板 UART1 总线 A），非双路 UART 亦非 RS485。",
                True,
            ),
            (
                "信号完整性：4 支 420/470 mm 星形并联支线在 1 Mbps 下的反射与振铃须在首台用示波器实测；W53 数量为 0（已含于 W51/W52）。",
                False,
            ),
            (
                "已闭合：0 TBD-PINOUT，KiCad 10.0.9 ERC 0e/0w（SMF15A / DS28E07P+ / LSM6DSLTR）；H1–H4 孔距待从底盘板仓 CAD 提取。",
                False,
            ),
        )
    ):
        out.append(
            '<text x="34" y="%d" font-family="%s" font-size="11.5" font-weight="%s" fill="#78350f">%s</text>'
            % (588 + i * 22, FONT, "700" if bold else "400", txt)
        )
    out.append("</svg>\n")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))
