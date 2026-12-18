"""Generate crisp SVG block diagram for RWC-H1A Arm Board (stdlib only)."""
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
    w, h = 1360, 760
    out = _svg_open(w, h, "RWC-H1A Arm Board Block Diagram (Draft)")

    _banner(out, w, banner)
    out.append(
        '<text x="24" y="74" font-family="%s" font-size="18" font-weight="700" fill="#0f172a">'
        'RWC-H1A 臂板原理图方框图（A-draft-0.2 · KiCad 10.0.9 ERC PASS · 整机 ×2 左右通用）</text>' % FONT
    )
    out.append(
        '<text x="24" y="94" font-family="%s" font-size="12" fill="#475569">'
        '肩球内腔 30×56 mm · 冻结 F32 孔距 48.0 mm（H1/H2 2× M2×5 PA，距 −x 边 6.0 mm，距 ±z 边 4.0 mm） · '
        '舵机总线为单线 1 Mbps 半双工 TTL（非 RS485 A/B）</text>' % FONT
    )

    # Left: Shoulder B-side input (W30)
    _box(out, 20, 128, 224, 152, "肩口 B 面（W30 · 70 mm）", [
        "J1A Mini-Fit Jr. 6P (→JB1):",
        "  1-2: +12 V (2×16 AWG)",
        "  3: +5 V (1×20 AWG)",
        "  4-6: GND (3×16 AWG)",
        "清单输入电容: ≤ 220 µF",
        "*肩口 8 A / 1.2 A eFuse",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 20, 300, 224, 186, "肩口信号（W30 J1B）", [
        "J1B GH1.25-8P (→JB2 1:1):",
        "  1: USB_UP_DP  2: USB_UP_DN",
        "  3: USB_GND (R1 0Ω 单点接)",
        "  4: BUS (单线半双工 TTL)",
        "  5: ID (1-Wire 双芯共用)",
        "  6: I2C_SDA    7: I2C_SCL",
        "  8: SPARE (NC 未用)",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    _box(out, 20, 506, 224, 92, "示教键（W38 · 330 mm）", [
        "J4 GH1.25-2P (T07 轻触)",
        "  1: TEACH_BTN_N (低有效)",
        "  2: GND · 1k/100n + ESD",
    ], hdr_fill="#f3e8ff", stroke="#7c3aed", hdr_text="#4c1d95")

    # Main PCB dashed frame
    out.append(
        '<rect x="276" y="118" width="760" height="504" rx="10" fill="#ffffff" '
        'stroke="#2563eb" stroke-width="2" stroke-dasharray="9,5"/>'
    )
    out.append(
        '<text x="292" y="139" font-family="%s" font-size="13" font-weight="700" fill="#1e40af">'
        '臂板 PCB（arm-board · 30×56 mm · F32 48.0 mm）</text>' % FONT
    )

    # Top row inside PCB
    _box(out, 294, 154, 224, 120, "输入滤波 / ESD / ID", [
        "D1 SMF15A + D2 SMF5.0A",
        "C1 100µF + C2 10µF (留裕度)",
        "U1 TPD4E05U06 + D3/D4",
        "U2 DS28E07P+ (TSOC-6)",
        "*port-boards UB2 须留 DNP",
    ], hdr_fill="#fef3c7", stroke="#d97706", hdr_text="#78350f")

    _box(out, 540, 154, 232, 120, "腕口 12 V / 5 V eFuse", [
        "U14 TPS259824LNRGER (2-EP)",
        "  R33=365Ω(4.01A) C25=2.2n",
        "U13 TPS2557DRBR (R30=82.5k)",
        "  1.20 A min / 1.35 A nom",
        "U16/Q1 门控 PG → W_FLT_N",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 794, 154, 224, 120, "硬件预断门控（非锁存）", [
        "W_DET / W_PB 10k PU + RC",
        "U7/U8 '1G97: W_OK=~DET·~PB",
        "U9/U10 '1G08: 门控 EN 脚",
        "R16/R17 100k PD (上电断电)",
        "!缺 LATCH_RST 暂无 DFF",
    ], hdr_fill="#fce7f3", stroke="#be185d", hdr_text="#831843")

    # Middle row inside PCB
    _box(out, 294, 292, 224, 100, "3.3 V 降压（U3）", [
        "TLV62569DBVR (5V → 3.33V)",
        "2.2 µH · 100k/22k · 最大 2 A",
        "供 USB2514B / TCA9534 / 门",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    _box(out, 540, 292, 232, 146, "TCA9534PWR（U6 · 0x20）", [
        "A2=A1=A0=GND → 0x20 (TSSOP-16)",
        "P0 出: 腕口 5 V 使能 (100k PD)",
        "P1 入: 腕口 DET (低=在位)",
        "P2 入: 示教键 (低=按下, 20Hz)",
        "P3 入: 腕口故障 (低=故障)",
        "P4 出: 腕口 12 V 使能 (100k PD)",
    ], hdr_fill="#f3e8ff", stroke="#7c3aed", hdr_text="#4c1d95")

    _box(out, 794, 292, 224, 120, "腕口 USB 开关（U12）", [
        "U11 '1G97: ~OE = ~W_EN_5V",
        "U12 TS3USB221DRCR (EPAD=GND)",
        "W_USB_GND: 1Ω || 100nF",
        "  (R29/C19，主机侧隔离)",
        "U15 TPD4E05U06 本地 ESD",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    # Bottom row inside PCB
    _box(out, 294, 416, 224, 174, "USB2514B-AEZC（U4 · 24 MHz）", [
        "Y1 ABM8 24 MHz (27p) + 12k 1%",
        "VBUS_DET 2.5V · ~OCS1..4 10k PU",
        "*DN1 → J5 腕部 OV2735",
        "  (强制 1 口匹配 udev 规则)",
        "DN2 → U12 腕口 (G1 可选)",
        "DN3 / DN4 / PRTPWR: NC",
        "!主 BOM 暂未单列该芯片",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    _box(out, 540, 456, 478, 134, "直通总线与机械基准（无独立缓冲器）", [
        "BUS_SERVO: J1B.4 → J2 (S1–S5 菊链) + J3B.4 (腕口 S6，同段 1 Mbps TTL)",
        "ID_1W: J1B.5 → U2 (0x42=2 臂) + J3B.5 (0x42=4 腕部模块，双芯共存)",
        "I2C_SDA/SCL: J1B.6/7 → U6 (0x20) + J3B.7/8 (P1 NAU7802 0x2A / V1 0x40)",
        "  上拉 2.2 kΩ 在核心板 H（R2/R3 4.7 kΩ 留 DNP 防长线过慢）；~640 mm 总长",
        "H1/H2: 2× M2 隔离安装孔（NC），严格 48.0 mm 孔距（x=118.0, z=361/409）",
    ], hdr_fill="#f1f5f9", stroke="#64748b", hdr_text="#334155")

    # Right: Downstream cables
    _box(out, 1068, 128, 272, 114, "腕口电源（W36 · J3A）", [
        "Mini-Fit Jr. 4P (520 mm):",
        "  1: W_12V (1×20 AWG, 4 A)",
        "  2: W_5V (1×22 AWG, 1.2 A)",
        "  3-4: GND (2×20 AWG)",
        "至腕口 A 面 JA1 6 焊盘并联",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 1068, 260, 272, 174, "腕口信号（W36 · J3B）", [
        "GH1.25-10P+MP (→JA2 1:1):",
        "  1-2: W_USB_DP / DN (经 U12)",
        "  3: W_USB_GND (1Ω||100nF)",
        "  4: BUS_SERVO  5: ID_1W",
        "  6: W_DET_RAW (短针)",
        "  7-8: I2C_SDA / SCL",
        "  9: SPARE (NC)  10: W_PB_RAW",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    _box(out, 1068, 452, 272, 82, "臂关节舵机（W31 · J2）", [
        "PH2.0-3P (100 mm, 核对 1/3 脚):",
        "  S1 (STS3250) → S2–S5 (ST3215)",
    ], hdr_fill="#fef3c7", stroke="#d97706", hdr_text="#78350f")

    _box(out, 1068, 548, 272, 72, "腕部摄像头（W37 · J5）", [
        "GH1.25-4P (560 mm, U5 USBLC6):",
        "  OV2735 → /dev/rwc-cam-r/lwrist",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    # Arrows (orthogonal routing along clean gutters, zero box crossings)
    labels = []
    _arrow(out, [(244, 196), (294, 196)], "#b91c1c", 2.2, "arr-r", False, "6P", 268, 188, "middle", labels)
    _arrow(out, [(244, 392), (262, 392), (262, 238), (294, 238)], "#0284c7", 1.8, "arr-b", False,
           "8P", 262, 320, "middle", labels)
    _arrow(out, [(262, 392), (262, 468), (294, 468)], "#0284c7", 1.8, "arr-b", False)
    _arrow(out, [(244, 552), (262, 552), (262, 602), (528, 602), (528, 396), (540, 396)],
           "#6d28d9", 1.5, "arr", True, "P2", 262, 594, "middle", labels)
    _arrow(out, [(518, 200), (540, 200)], "#b91c1c", 2.0, "arr-r", False)
    _arrow(out, [(794, 210), (772, 210)], "#be185d", 1.8, "arr-r", False)
    _arrow(out, [(772, 304), (783, 304), (783, 240), (794, 240)], "#6d28d9", 1.5, "arr", True)
    _arrow(out, [(518, 446), (783, 446), (783, 352), (794, 352)], "#0284c7", 1.6, "arr-b", False,
           "DN2", 700, 442, "middle", labels)
    _arrow(out, [(772, 168), (783, 168), (783, 140), (1052, 140), (1052, 184), (1068, 184)],
           "#b91c1c", 2.0, "arr-r", False, "4P", 1050, 176, "middle", labels)
    _arrow(out, [(1018, 346), (1068, 346)], "#0284c7", 2.0, "arr-b", False, "10P", 1044, 338, "middle", labels)
    _arrow(out, [(1018, 492), (1068, 492)], "#b45309", 1.8, "arr", False, "3P", 1044, 484, "middle", labels)
    _arrow(out, [(406, 590), (406, 616), (1050, 616), (1050, 584), (1068, 584)],
           "#15803d", 1.8, "arr-g", False, "DN1", 1046, 576, "middle", labels)
    out.extend(labels)

    # Bottom risk & key notes
    out.append(
        '<rect x="20" y="636" width="1320" height="104" rx="8" fill="#fffbeb" '
        'stroke="#d97706" stroke-width="1.4"/>'
    )
    notes = [
        ("供电余量提示（bom.md）：单臂峰值 8 A + P1 夹爪峰值 2.5 A = 10.5 A，超过核心板肩口 8 A eFuse；须在控制侧限峰。", True),
        ("腕口 5 V（1.2 A eFuse）与臂板自身（USB2514B + OV2735 + 3.3 V 降压）共用肩口上游 1.2 A eFuse；G1 外接高功耗 USB 设备需另供电。", False),
        ("已闭合：0 TBD-PINOUT，KiCad 10.0.9 ERC 0e/0w；U16/Q1 门控 TPS25982 PG，确保 Power5 及无源 T1/G1 工具不会误报 W_FLT_N。", False),
        ("仍未闭合：腕口预断为组合逻辑（非锁存），后续可用 TCA9534 P5 扩展锁存；520 mm 无缓冲总线与 30×56 mm 双面布板密度待评审。", False),
    ]
    yy = 658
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
