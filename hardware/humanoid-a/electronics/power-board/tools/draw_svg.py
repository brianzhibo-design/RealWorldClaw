"""Generate crisp SVG block diagram for RWC-H1A Power Board (stdlib only)."""
import importlib.util
import os
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
_BASE_PATH = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools", "draw_svg.py"))
_SPEC = importlib.util.spec_from_file_location("_core_h_draw_svg", _BASE_PATH)
_BASE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_BASE)
FONT, _arrow, _banner, _box, _svg_open = _BASE.FONT, _BASE._arrow, _BASE._banner, _BASE._box, _BASE._svg_open


def write_block_diagram(out_path, banner):
    w, h = 1320, 766
    out = _svg_open(w, h, "RWC-H1A Power Board Block Diagram (Draft)")
    labels = []

    _banner(out, w, banner)
    out.append(
        '<text x="24" y="74" font-family="%s" font-size="18" font-weight="700" fill="#0f172a">'
        'RWC-H1A 电源板（Power Board）方框图（P-draft-0.3 · 0 TBD-PINOUT · ERC 0e/0w）</text>' % FONT
    )
    out.append(
        '<text x="24" y="94" font-family="%s" font-size="12" fill="#475569">'
        '3S3P 18650 (9.0–12.6 V, 83.25 Wh) · 急停触点 1 切断 +12V_SW，触点 2 送出 ESTOP_OK；VBAT_PRE / 5 V / VBAT_IN 不断电 · '
        '双路独立 5 V 降压（Pi 5 + 核心板 H）</text>' % FONT
    )

    # Outer board frame
    out.append(
        '<rect x="240" y="114" width="800" height="538" rx="12" fill="#ffffff" '
        'stroke="#64748b" stroke-width="2" stroke-dasharray="10,6"/>'
    )
    out.append(
        '<text x="256" y="135" font-family="%s" font-size="13" font-weight="700" fill="#334155">'
        'Power Board（电源板，4× M3×8+6 铜柱 F16s 装于腰座）</text>' % FONT
    )

    # Left: external inputs & switches
    _box(out, 20, 148, 190, 102, "电池组 3S3P 18650", [
        "11.1 V 7.5 Ah (83.25 Wh)",
        "≥10C 电芯 + 25–30 A BMS",
        "W01: 14 AWG, 150 mm",
        "  J1: XT60 (1:BAT 2:GND)",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 20, 268, 190, 86, "充电座 DC5521", [
        "12.6 V 2 A 充电器",
        "W02: 18 AWG, 200 mm",
        "  J2: XH2.54-2P",
    ], hdr_fill="#ffedd5", stroke="#ea580c", hdr_text="#7c2d12")

    _box(out, 20, 374, 190, 88, "电源键（带灯 16 mm）", [
        "自锁常开（闭合=开机）",
        "W04: 26 AWG 4c, 260 mm",
        "  J4: PH2.0-4P",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    _box(out, 20, 484, 190, 102, "急停按钮（22 mm 自锁）", [
        "2 组常闭触点（断开=急停）",
        "W03: 22 AWG 4c, 260 mm",
        "  J3: XH2.54-4P",
        "*拔掉 W03 = 两路都按下",
    ], hdr_fill="#fee2e2", stroke="#b91c1c", hdr_text="#7f1d1d")

    # Inside board: Row 1 — Input protection & main switch & shunt
    _box(out, 268, 154, 210, 118, "输入保险 & 防反接", [
        "F1: 30 A 主保险",
        "Q1: SQJ409EP (-40V/-60A/7mΩ)",
        "  D(5)朝电池, S(1..3)朝板内",
        "  R2 100k PD + D10 BZT52C12",
        "D1: SMF15A TVS + C1/C2",
    ], hdr_fill="#fef3c7", stroke="#d97706", hdr_text="#78350f")

    _box(out, 268, 286, 210, 68, "充电隔离（共口 BMS）", [
        "F2: 3 A + D2 SS54 (40V/5A)",
        "关机可充；压降约 0.4 V",
    ], hdr_fill="#ffedd5", stroke="#ea580c", hdr_text="#7c2d12")

    _box(out, 514, 154, 195, 118, "主电源开关 Q2", [
        "Q2: SQJ409EP (±20V VGS)",
        "  S(1..3)=VBAT_RAW, D(5)→R1",
        "  R3 100k PU + D11 BZT52C12",
        "J4 闭合拉低栅极导通",
        "待机漏电约 0.13 mA",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    _box(out, 744, 154, 268, 118, "总电流采样 INA219 (U1)", [
        "R1: 2 mΩ 1% ≥2 W (2512 开尔文)",
        "U1: INA219AIDCNR (已核对)",
        "  I²C 地址 0x45 (A0=A1=+3V3)",
        "  输出节点: VBAT_PRE",
        "W07 经 J7 直连核心板主 I²C",
    ], hdr_fill="#ede9fe", stroke="#7c3aed", hdr_text="#4c1d95")

    # Inside board: Row 2 — E-STOP cutoff & sense
    _box(out, 268, 396, 360, 110, "急停触点 1：高边切断（VBAT_PRE → +12V_SW）", [
        "Q3: SQJ409EP（触点 1 闭合才导通，中间没有逻辑和固件）",
        "R4 8.2 kΩ 触点电流 1.5 mA @ 12.6 V + D3 BZT52C12",
        "D4 SMF15A + D5 SS54 续流 + R6 1 kΩ (1206) + F4 30 A",
        "!单管非安全认证级（非 PL d / SIL 2）",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 268, 526, 360, 102, "急停触点 2：ESTOP_OK 3.3 V 电平；VBAT_IN 保护", [
        "R31 560 Ω → 触点 2 → R32 470 Ω → Q4/Q5 2N7002（同相）",
        "闭合→约 3.0 V；按下、断线、+3V3 掉电→0 V（低=按下）",
        "VBAT_PRE → F3 (0.2 A) → VBAT_IN（急停不断电）",
        "!低时核心板硬件复位四口锁存（第 2 条切断路）",
    ], hdr_fill="#fce7f3", stroke="#be185d", hdr_text="#831843")

    # Inside board: Row 2 right — Dual 5 V buck stages
    _box(out, 666, 314, 346, 148, "5 V 路 A：树莓派 5（U2）", [
        "总输入 F5 15 A + D9 SMF15A（取自 VBAT_PRE）",
        "U2: TPS568230RJER (8 A, 600 kHz FCCM)",
        "  220k/30k→5.00 V · UVLO 10.04/8.51 V (100k/15k)",
        "L1 2.2µH (SRP1038C) + D7 SMF5.0A + F6 7.5 A",
        "5 A 损耗：2.78 W (η=0.90) / 4.41 W (η=0.85)",
        "  输出: +5V_PI → J6 (W06, XT30)",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    _box(out, 666, 478, 346, 144, "5 V 路 B：核心板 H（U3）", [
        "U3: TPS568230RJER (8 A, 600 kHz FCCM)",
        "  220k/30k→5.00 V · 与 Pi 5 隔离防拉垮",
        "L2 2.2µH (SRP1038C) + D8 SMF5.0A + F7 10 A",
        "6.7 A 损耗：3.72 W (η=0.90) / 5.91 W (η=0.85)",
        "  输出: +5V_CORE → J8 (W06b, XT30)",
        "  另接 J4.3 电源灯 (1 kΩ) 与 J10 风扇口 (DNP)",
    ], hdr_fill="#dcfce7", stroke="#15803d", hdr_text="#14532d")

    # Right: external outputs (Core Board H & Pi 5 & Fan)
    _box(out, 1074, 144, 224, 102, "核心板 H · I²C（J2）", [
        "W07: GH1.25-4P (150 mm)",
        "  1:+3V3  2:I2C_SDA",
        "  3:I2C_SCL  4:GND",
        "  电源板端: J7（无重复上拉）",
    ], hdr_fill="#ede9fe", stroke="#7c3aed", hdr_text="#4c1d95")

    _box(out, 1074, 260, 224, 102, "树莓派 5（USB-C）", [
        "W06: 18 AWG, 180 mm",
        "  电源板端: J6 (XT30)",
        "  1:+5V_PI (5 A)  2:GND",
        "需 USB-PD 5V/5A 或配置开启",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    _box(out, 1074, 376, 224, 102, "核心板 H · 12 V（J1）", [
        "W05: 14 AWG, 150 mm",
        "  电源板端: J5 (XT30, 30 A)",
        "  1:+12V_SW  2:GND",
        "!注意与 J6/J8 5V XT30 防呆",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 1074, 492, 224, 88, "核心板 H · 5 V（J6）", [
        "W06b: 16 AWG, 150 mm",
        "  电源板端: J8 (XT30, 6.7 A)",
        "  1:+5V_CORE  2:GND",
    ], hdr_fill="#dcfce7", stroke="#15803d", hdr_text="#14532d")

    _box(out, 1074, 594, 224, 88, "核心板 H · 信号（J7）", [
        "W07b: GH1.25-3P (150 mm)",
        "  电源板端: J9",
        "  1:ESTOP_OK 2:VBAT_IN 3:GND",
    ], hdr_fill="#fce7f3", stroke="#be185d", hdr_text="#831843")

    # Arrows
    _arrow(out, [(210, 198), (268, 198)], "#b91c1c", 2.4, "arr-r", False, "W01", 239, 190, "middle", labels)
    _arrow(out, [(210, 310), (268, 310)], "#c2410c", 1.8, "arr-o", False, "W02", 239, 302, "middle", labels)
    _arrow(out, [(373, 286), (373, 272)], "#c2410c", 1.8, "arr-o")
    _arrow(out, [(210, 412), (252, 412), (252, 376), (558, 376), (558, 272)], "#1d4ed8", 1.8, "arr-b",
           False, "W04 GATE", 412, 371, "middle", labels)
    _arrow(out, [(210, 530), (252, 530), (252, 456), (268, 456)], "#b91c1c", 1.8, "arr-r",
           False, "W03", 230, 522, "middle", labels)
    _arrow(out, [(252, 530), (252, 562), (268, 562)], "#be185d", 1.6, "arr-m")

    _arrow(out, [(478, 206), (514, 206)], "#b91c1c", 2.4, "arr-r")
    _arrow(out, [(709, 206), (744, 206)], "#b91c1c", 2.4, "arr-r")

    # VBAT_PRE fan-out trunk
    _arrow(out, [(878, 272), (878, 294), (646, 294), (646, 424), (628, 424)], "#b91c1c", 2.2, "arr-r",
           False, "VBAT_PRE", 756, 288, "middle", labels)
    _arrow(out, [(646, 424), (646, 560), (628, 560)], "#be185d", 1.6, "arr-m")
    _arrow(out, [(878, 294), (878, 314)], "#15803d", 2.0, "arr-g")
    _arrow(out, [(839, 462), (839, 478)], "#15803d", 2.0, "arr-g")

    # Outputs (routed cleanly inside right corridor x=1012..1074)
    _arrow(out, [(1012, 195), (1074, 195)], "#6d28d9", 1.8, "arr-b", False, "W07", 1043, 187, "middle", labels)
    _arrow(out, [(1012, 356), (1032, 356), (1032, 311), (1074, 311)], "#15803d", 2.2, "arr-g",
           False, "W06", 1052, 303, "middle", labels)
    _arrow(out, [(628, 476), (650, 476), (650, 640), (1048, 640), (1048, 427), (1074, 427)], "#b91c1c", 2.2, "arr-r",
           False, "W05 +12V_SW", 840, 636, "middle", labels)
    _arrow(out, [(1012, 535), (1074, 535)], "#15803d", 2.2, "arr-g", False, "W06b", 1043, 527, "middle", labels)
    _arrow(out, [(448, 628), (448, 668), (1060, 668), (1060, 638), (1074, 638)], "#be185d", 1.8, "arr-m",
           False, "W07b", 760, 664, "middle", labels)

    # Bottom warning strip (2 lines so nothing clips)
    out.append(
        '<rect x="20" y="698" width="1278" height="48" rx="6" fill="#fffbeb" stroke="#d97706" stroke-width="1.5"/>'
    )
    out.append(
        '<text x="36" y="717" font-family="%s" font-size="12" font-weight="700" fill="#92400e">'
        'XT30 防混插警告：J5（+12V_SW, W05）与 J6（+5V_PI, W06）、J8（+5V_CORE, W06b）均为 XT30，'
        '必须使用不同颜色/键位标识严禁互插！</text>' % FONT
    )
    out.append(
        '<text x="36" y="736" font-family="%s" font-size="11.5" font-weight="400" fill="#78350f">'
        '总 5 V 峰值 11.7 A（损耗 6.50 / 10.32 W @ η=0.90/0.85；典型 1.11 / 1.76 W；持续 3.33 / 5.29 W）；'
        '双路 TPS568230RJER 合计 16 A；可选 J10（DNP）预留 5 V 后背排气风扇。</text>' % FONT
    )

    out.extend(labels)
    out.append("</svg>\n")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))
