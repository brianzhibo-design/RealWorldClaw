"""Generate crisp SVG block diagram for RWC-H1A Passive ID Board (T1 / G1, stdlib only)."""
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
    w, h = 1200, 560
    out = _svg_open(w, h, "RWC-H1A Passive ID Board (T1 / G1) Block Diagram (PID-draft-0.2)")
    labels = []
    _banner(out, w, banner)
    out.append('<text x="24" y="74" font-family="%s" font-size="18" font-weight="700" fill="#0f172a">'
               'RWC-H1A 无源识别小板原理图方框图（原理图版 PID-draft-0.2 · T1 / G1 共用 10×10 mm）</text>' % FONT)
    out.append('<text x="24" y="94" font-family="%s" font-size="12" fill="#475569">'
               '无 MCU / 无 12 V 接入 · 单片 10×10 mm 通过 DNP 贴装区分 T1 触控笔（0x1103）与 G1 通用腕座（0x1104）</text>' % FONT)

    _box(out, 20, 134, 240, 224, "腕口 B 面（J1 6 焊盘）", [
        "1: ID_1W   ← JB2.5 (B_ID)",
        "2: GND     ← JB1.4 (B_GND)",
        "3: USB_DP  ← JB2.1 (G1 可选)",
        "4: USB_DN  ← JB2.2 (G1 可选)",
        "5: USB_GND ← JB2.3 (与 GND 隔离)",
        "6: +5V     ← JB1.3 (G1 可选)",
        "!12V/BUS/I²C 不引上本板",
        "!B2 12V 焊盘须保持绝缘悬空",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    out.append('<rect x="296" y="122" width="548" height="302" rx="10" fill="#ffffff" '
               'stroke="#2563eb" stroke-width="2" stroke-dasharray="9,5"/>')
    out.append('<text x="312" y="143" font-family="%s" font-size="13" font-weight="700" fill="#1e40af">'
               '无源识别小板 PCB（passive-id-board · 10×10 mm · 0 TBD-PINOUT）</text>' % FONT)

    _box(out, 314, 162, 236, 132, "共用区（T1 / G1 均贴装）", [
        "U1 DS28E07P+ (TSOC-6: 1G/2IO)",
        "  T1 刷 0x1103 / G1 刷 0x1104",
        "D1 ESD5Z6.0T1G (ID_1W)",
        "2.2 kΩ 上拉在核心板 H",
        "*port-boards UB2 须留 DNP",
    ], hdr_fill="#fef3c7", stroke="#d97706", hdr_text="#78350f")

    _box(out, 578, 162, 248, 108, "T1 变体（默认 DNP）", [
        "R1 0 Ω 跳线 (USB_GND → J2)",
        "J2 1.5 mm 单焊盘 (笔尖线)",
        "*T1 贴装，G1 留空；无 USB",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    _box(out, 578, 290, 248, 114, "G1 变体（默认 DNP）", [
        "U2 USBLC6-2SC6 (USB ESD)",
        "J3 GH1.25-4P+MP (USB 2.0 透传)",
        "  1:+5V 2:D- 3:D+ 4:USB_GND",
        "*G1 可选贴装，T1 留空 (MP=GND)",
    ], hdr_fill="#f3e8ff", stroke="#7c3aed", hdr_text="#4c1d95")

    _box(out, 314, 314, 236, 90, "测试点 & 地隔离", [
        "TP1 ID_1W / TP2 USB_GND",
        "TP3 GND (与 USB_GND 隔离)",
    ], hdr_fill="#f1f5f9", stroke="#64748b", hdr_text="#334155")

    _box(out, 884, 152, 296, 118, "T1 触控笔（tool-t1 · 0x1103）", [
        "Φ6 黄铜棒 + Φ8 导电橡胶笔头",
        "笔尖导线接腕口 USB_GND",
        "（遵循 tool-t1.json x_h.note）",
        "无 USB，仅刷 96 B 身份记录",
    ], hdr_fill="#dcfce7", stroke="#16a34a", hdr_text="#14532d")

    _box(out, 884, 290, 296, 126, "G1 通用腕座（tool-g1 · 0x1104）", [
        "1/4″-20 安装面 + Φ23 过线孔",
        "可选无源 USB 2.0 透传（经臂板 DN2）",
        "共用肩口 1.2 A 5 V eFuse",
        "外接高功耗 USB 设备需另供电",
    ], hdr_fill="#f3e8ff", stroke="#7c3aed", hdr_text="#4c1d95")

    _arrow(out, [(260, 224), (314, 224)], "#0284c7", 2.0, "arr-b", False, "6P", 287, 216, "middle", labels)
    _arrow(out, [(550, 214), (578, 214)], "#15803d", 1.6, "arr-g", True, "T1", 564, 206, "middle", labels)
    _arrow(out, [(550, 250), (564, 250), (564, 344), (578, 344)], "#6d28d9", 1.6, "arr", True, "G1", 564, 300, "middle", labels)
    _arrow(out, [(826, 214), (884, 214)], "#15803d", 1.8, "arr-g", False, "J2", 855, 206, "middle", labels)
    _arrow(out, [(826, 348), (884, 348)], "#6d28d9", 1.8, "arr", False, "J3", 855, 340, "middle", labels)
    out.extend(labels)

    out.append('<rect x="20" y="450" width="1160" height="86" rx="8" fill="#fffbeb" stroke="#d97706" stroke-width="1.4"/>')
    for i, (txt, bold) in enumerate((
        ("安全提示（core.cpp:77,985,1291,1417）：wrist_needs_12v 对 class=6 无源工具（T1/G1）保持腕口 12 V 断开（仅开 5 V）；仍建议 B2 12 V 焊盘绝缘悬空。", True),
        ("可选简化：若无需独立小板，亦可直接在 port-boards-ab B1 上贴装预留的 UB2（DS28E07P+）并省略本板。", False),
        ("0 TBD-PINOUT（DS28E07P+ Maxim 19-5788 已核对）；RWC_Passive_ID 符号库与封装零 KiCad 派生项（CERN-OHL-W-2.0）；cables.csv 暂缺内部飞线行。", False),
    )):
        out.append('<text x="34" y="%d" font-family="%s" font-size="11.5" font-weight="%s" fill="#78350f">%s</text>'
                   % (474 + i * 21, FONT, "700" if bold else "400", txt))
    out.append("</svg>\n")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))
