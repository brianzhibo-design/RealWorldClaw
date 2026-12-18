"""Generate crisp SVG block & mating-sequence diagram for A/B 15-pin Port Boards (stdlib only)."""
import importlib.util
import os
import sys
from xml.sax.saxutils import escape

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
_BASE_PATH = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools", "draw_svg.py"))
_SPEC = importlib.util.spec_from_file_location("_core_h_draw_svg", _BASE_PATH)
_BASE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_BASE)
FONT, MONO, _arrow, _banner, _box, _svg_open = (
    _BASE.FONT, _BASE.MONO, _BASE._arrow, _BASE._banner, _BASE._box, _BASE._svg_open
)


def write_block_diagram(out_path, banner):
    w, h = 1320, 740
    out = _svg_open(w, h, "RWC-H1A A/B 15-Pin H-Interface Port Boards (Draft)")
    labels = []

    _banner(out, w, banner)
    out.append(
        '<text x="24" y="74" font-family="%s" font-size="18" font-weight="700" fill="#0f172a">'
        'RWC-H1A A/B 面 15 针 H 型接口板方框图与插合时序（AB-draft-0.2 · KiCad 10.0.9 ERC PASS）</text>' % FONT
    )
    out.append(
        '<text x="24" y="94" font-family="%s" font-size="12" fill="#475569">'
        'A 面主机口板（4 层 2 oz 沉金，6 片/机）↔ B 面模块三件套（1.0 mm 信号 + 1.6 mm 2 oz 电源 + 0.4 mm 凸边） · '
        '注：1–15 脚位编号为临时草案（PR-001 第 3.1 节未编号）</text>' % FONT
    )

    # Left: Core Board H harness (W11-W13)
    _box(out, 20, 128, 224, 152, "核心板 H（W11–W13）", [
        "J10A–J13A (Mini-Fit 6P):",
        "  1-2: 12 V (2×16 AWG)",
        "  3: 5 V (1×20 AWG)",
        "  4-6: GND (3×16 AWG)",
        "腕口 W36: Mini-Fit 4P",
        "*12 V 4 口 eFuse 各限 8 A",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 20, 298, 224, 210, "核心板 H（信号 J10B）", [
        "GH1.25-10P (10 芯+MP):",
        "  1: USB_DP   2: USB_DN",
        "  3: USB_GND (1Ω||100nF)",
        "  4: BUS (单线半双工 TTL)",
        "  5: ID (1-Wire DS28E07)",
        "  6: DET_RAW (短针)",
        "  7: I2C_SDA  8: I2C_SCL",
        "  9: SPARE (NC 未用)",
        "  10: PREBREAK_RAW",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    # A-side board frame
    out.append(
        '<rect x="276" y="118" width="290" height="444" rx="10" fill="#ffffff" '
        'stroke="#2563eb" stroke-width="2" stroke-dasharray="9,5"/>'
    )
    out.append(
        '<text x="290" y="139" font-family="%s" font-size="13" font-weight="700" fill="#1e40af">'
        'A 面口板（port_a_host · 4L 2 oz）</text>' % FONT
    )

    _box(out, 294, 152, 254, 86, "JA1 背面 6 焊线盘", [
        "对应 J10A–J13A（Φ14 出线孔）",
        "A_12V (1-2), A_5V (3), A_GND (4-6)",
        "DA1 SMF15A + DA2 SMF5.0A",
    ], hdr_fill="#fef3c7", stroke="#d97706", hdr_text="#78350f")

    _box(out, 294, 250, 254, 116, "JA2 GH1.25-10P + 本地 ESD", [
        "UA1 TPD4E05U06 (USB+I²C)",
        "DA3 BUS / DA4 ID / DA5 DET",
        "DA6 PREBREAK (ESD5Z6.0)",
        "*A_USB_GND 与 A_GND 严格隔离",
        "JA2.9 SPARE = NC",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    _box(out, 294, 378, 254, 100, "预断微动开关 SWA1 (P07)", [
        "Omron D2F-01F (1:COM 2:NO 3:NC)",
        "锁定: NC(3) 闭合→A_GND",
        "按释放钮: 先断开→U13 撤防",
        "RA1 0Ω (DNP 调试短接跳线)",
    ], hdr_fill="#fce7f3", stroke="#be185d", hdr_text="#831843")

    _box(out, 294, 488, 254, 66, "止位铜柱 HA1–HA4 (P05)", [
        "4× 6.0 mm (SMTSO3060 类)",
        "!焊盘悬空 NC，不接任何网络",
    ], hdr_fill="#f1f5f9", stroke="#64748b", hdr_text="#334155")

    # Center: 15-pin mating plane (air gap!)
    out.append(
        '<rect x="594" y="118" width="132" height="444" rx="8" fill="#fffbeb" '
        'stroke="#d97706" stroke-width="1.8" stroke-dasharray="5,4"/>'
    )
    out.append(
        '<text x="660" y="139" text-anchor="middle" font-family="%s" font-size="12" font-weight="700" fill="#92400e">'
        '15 针对接面</text>' % FONT
    )
    out.append(
        '<text x="660" y="154" text-anchor="middle" font-family="%s" font-size="10.2" fill="#78350f">'
        'PA1 ↔ PB1（临时）</text>' % FONT
    )
    rows = [
        ("1–2  12 V ×2", "#dc2626", "T2 0853-0"),
        ("3    5 V ×1", "#16a34a", "T2 0853-0"),
        ("4–6  GND ×3", "#0f172a", "T1 +0.5mm"),
        ("7    BUS (TTL)", "#2563eb", "T2 0907-1"),
        ("8    SPARE (NC)", "#94a3b8", "T2 0907-1"),
        ("9    ID (1-Wire)", "#7c3aed", "T2 0907-1"),
        ("10   DET (短针)", "#be185d", "T3 0907-0"),
        ("11   I2C_SDA", "#0284c7", "T2 0907-1"),
        ("12   I2C_SCL", "#0284c7", "T2 0907-1"),
        ("13   USB_DP", "#0d9488", "T2 0907-1"),
        ("14   USB_DN", "#0d9488", "T2 0907-1"),
        ("15   USB_GND", "#475569", "T2 隔离地"),
    ]
    yy = 176
    for txt, col, tag in rows:
        out.append('<line x1="566" y1="%d" x2="754" y2="%d" stroke="%s" stroke-width="1.6"/>' % (yy, yy, col))
        out.append('<rect x="602" y="%d" width="116" height="23" rx="4" fill="#ffffff" stroke="%s" stroke-width="1.1"/>' % (yy - 11, col))
        out.append('<text x="607" y="%d" font-family="%s" font-size="9.5" font-weight="700" fill="%s">%s</text>' % (yy - 1, MONO, col, escape(txt)))
        out.append('<text x="607" y="%d" font-family="%s" font-size="8.6" fill="#475569">%s</text>' % (yy + 9, FONT, escape(tag)))
        yy += 32

    # B-side board frame
    out.append(
        '<rect x="754" y="118" width="290" height="444" rx="10" fill="#ffffff" '
        'stroke="#16a34a" stroke-width="2" stroke-dasharray="9,5"/>'
    )
    out.append(
        '<text x="768" y="139" font-family="%s" font-size="13" font-weight="700" fill="#166534">'
        'B 面三件套（port_b_module）</text>' % FONT
    )

    _box(out, 772, 152, 254, 102, "B2 电源焊盘板 (1.6 mm 2 oz)", [
        "PB1.1–6 沉金焊盘 (4–6 加 P08 铜靶)",
        "JB1 背面 6 焊线点 (B_12V/5V/GND)",
        "DB1 SMF15A + DB2 SMF5.0A",
        "P10 0.1 mm PI 绝缘膜隔离 B1/B2",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    _box(out, 772, 264, 254, 118, "B1 信号焊盘板 (1.0 mm)", [
        "PB1.7–15 沉金焊盘 (8: SPARE NC)",
        "PB1.10 DET 直接接地 B_GND（不出线）",
        "JB2 背面 8 焊线点 (对 GH1.25-8P)",
        "UB1 TPD4E + DB3 BUS / DB4 ID",
        "*B_USB_GND 与 B_GND 严格隔离",
    ], hdr_fill="#dcfce7", stroke="#15803d", hdr_text="#14532d")

    _box(out, 772, 394, 254, 88, "UB2 DS28E07P+ (可选 DNP)", [
        "1-Wire TSOC-6 (1:GND 2:IO)",
        "独立试装/无源插头时贴装",
        "!带主板的模块留 DNP 防重复挂接",
    ], hdr_fill="#ede9fe", stroke="#7c3aed", hdr_text="#4c1d95")

    _box(out, 772, 494, 254, 58, "B3 凸边板 (0.4 mm ENIG)", [
        "纯机械定心/防呆凸边（0 电气网络）",
    ], hdr_fill="#f1f5f9", stroke="#64748b", hdr_text="#334155")

    # Right: Module harness M
    _box(out, 1074, 152, 224, 146, "模块线束 M（W20/30/40/50）", [
        "模块板端 Mini-Fit 6P:",
        "  1-2: 12 V (2×16 AWG)",
        "  3: 5 V (1×20 AWG)",
        "  4-6: GND (3×16 AWG)",
        "B 面直焊至 B2 背面 6 焊点",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    _box(out, 1074, 316, 224, 186, "模块信号线（GH1.25-8P）", [
        "1: USB_DP   2: USB_DN",
        "3: USB_GND (隔离地)",
        "4: BUS (单线半双工 TTL)",
        "5: ID (接模块板 DS28E07)",
        "6: I2C_SDA  7: I2C_SCL",
        "8: SPARE (NC 未用)",
        "*DET 已在 B1 接地，不出线",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    # Arrows
    _arrow(out, [(244, 194), (294, 194)], "#b91c1c", 2.2, "arr-r", False, "6P", 268, 186, "middle", labels)
    _arrow(out, [(244, 312), (294, 312)], "#0284c7", 2.0, "arr-b", False, "10P", 268, 304, "middle", labels)
    _arrow(out, [(1026, 200), (1074, 200)], "#15803d", 2.2, "arr-g", False, "6P", 1050, 192, "middle", labels)
    _arrow(out, [(1026, 336), (1074, 336)], "#0284c7", 2.0, "arr-b", False, "8P", 1050, 328, "middle", labels)

    # Bottom: 4-tier mate / break sequence strip
    _box(out, 20, 580, 1278, 86, "插合 / 拔出四级保护顺序（拔出方向自右向左；插入相反）", [
        "T1 最先接通/最后断开: GND ×3（0853-0 + B 面 0.5 mm 镀金铜靶 P08）  →  "
        "T2 中段接通: 12 V ×2、5 V ×1（0853-0）与 8 根信号针（0907-1，5.60–6.99 mm）  →  "
        "T3 最后接通/最先断开: DET ×1（0907-0 短针，5.08–6.48 mm）",
        "T0 释放预断（早于触点分离）: 按下释放钮先断开 SWA1（P07 D2F 常闭微动）→ PREBREAK_RAW 拉高 → "
        "核心板 H 硬件锁存（U13/U53）立即关断 12 V / 5 V / USB / BUS，再由短针 DET 构成第二道硬件保护。",
    ], hdr_fill="#fef2f2", stroke="#dc2626", hdr_text="#7f1d1d", body_size=11.0, line_h=19.0)

    out.append(
        '<rect x="20" y="680" width="1278" height="44" rx="6" fill="#fffbeb" stroke="#d97706" stroke-width="1.5"/>'
    )
    out.append(
        '<text x="36" y="700" font-family="%s" font-size="11.8" font-weight="700" fill="#92400e">'
        '首台打样最高优先级：建议先制作 1 对 A/B 面口板实测 15 针同轴对中、磁吸锁止力、8 A 连续温升（4 层 2 oz）与 1 Mbps 总线 / USB 信号完整性。</text>' % FONT
    )
    out.append(
        '<text x="36" y="717" font-family="%s" font-size="11.0" fill="#78350f">'
        '重要澄清：PR-001 第 3.1 节舵机总线为单线 1 Mbps 半双工 TTL（非双线差分 RS485 A/B）；6 V 级 ESD 对 12 V/14 V 故障耐压要求仍待评审。'
        '</text>' % FONT
    )

    out.extend(labels)
    out.append("</svg>\n")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))
