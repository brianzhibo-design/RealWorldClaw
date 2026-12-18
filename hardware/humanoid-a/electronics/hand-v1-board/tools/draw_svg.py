"""Generate crisp SVG block diagram for RWC-H1A Hand V1 Suction Board (stdlib only)."""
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
    w, h = 1320, 660
    out = _svg_open(w, h, "RWC-H1A Hand V1 Suction Board Block Diagram (V1-draft-0.2)")
    labels = []
    _banner(out, w, banner)
    out.append('<text x="24" y="74" font-family="%s" font-size="18" font-weight="700" fill="#0f172a">'
               'RWC-H1A 吸盘手控制板 V1 原理图方框图（原理图版 V1-draft-0.2 · 选配 ×1）</text>' % FONT)
    out.append('<text x="24" y="94" font-family="%s" font-size="12" fill="#475569">'
               'STM32G030F6P6 智能模块（I²C 0x40，500 ms 看门狗） · 12 V 370 真空泵 + 常开电磁阀 · MCU 固件尚未入库</text>' % FONT)

    _box(out, 20, 130, 224, 150, "腕口 B 面（选配线束）", [
        "J1A Mini-Fit Jr. 6P (→JB1):",
        "  1-2: +12 V (臂板 4 A eFuse)",
        "  3: +5 V (臂板 1.2 A eFuse)",
        "  4-6: GND",
        "清单输入电容: ≤ 47 µF",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 20, 304, 224, 174, "腕口信号（J1B）", [
        "J1B GH1.25-8P+MP (→JB2 1:1):",
        "  1-4: USB / BUS (NC 未用)",
        "  5: ID_1W (DS28E07P+)",
        "  6-7: I2C_SDA / SCL (主机)",
        "  8: SPARE (NC) · MP: GND",
        "!cables.csv 暂缺 V1 线束行",
    ], hdr_fill="#e0f2fe", stroke="#0284c7", hdr_text="#0c4a6e")

    out.append('<rect x="278" y="120" width="668" height="404" rx="10" fill="#ffffff" '
               'stroke="#2563eb" stroke-width="2" stroke-dasharray="9,5"/>')
    out.append('<text x="294" y="141" font-family="%s" font-size="13" font-weight="700" fill="#1e40af">'
               'V1 控制板 PCB（hand-v1-board · 选配套件 · 0 TBD-PINOUT）</text>' % FONT)

    _box(out, 296, 158, 296, 126, "输入滤波 / ESD / 3.3 V / ID", [
        "D1 SMF15A + D2 SMF5.0A + 32.1 µF",
        "U3 TLV62569 (5V → 3.33V, 2 A)",
        "D3/D4/D7 ESD5Z6.0 (ID/I²C)",
        "U2 DS28E07P+ (TSOC-6, 0x1102, 0x0E)",
        "*port-boards UB2 须留 DNP",
    ], hdr_fill="#fef3c7", stroke="#d97706", hdr_text="#78350f")

    _box(out, 296, 306, 296, 198, "U4 STM32G030F6P6（TSSOP-20）", [
        "主机 I²C1 从机 0x40 (PB6/PB7)",
        "看门狗 500 ms (0x07/0x08 喂狗)",
        "0x05=0x02 STOP · 0x40 事件序号",
        "私有 I²C2 (PA11/PA12 AF6) → U5 INA219",
        "PA0 ADC_VAC ← U6 XGZP6847A",
        "PA1 ADC_NTC ← J4 10 kΩ NTC",
        "J5 GH1.25-4P: SWD (+ R12 BOOT0 PD)",
        "!ST DS12991 已核对 · 固件尚未入库",
    ], hdr_fill="#f3e8ff", stroke="#7c3aed", hdr_text="#4c1d95")

    _box(out, 626, 158, 302, 168, "12 V 泵驱动 + 电流检测", [
        "R7 0.1 Ω 1% 1 W 高边采样电阻",
        "U5 INA219 (私有 I²C 0x45, 0..3.2 A)",
        "  仅测泵电流 (上限 900 mA → power_off)",
        "Q1 AO3400A 低边 (1G/2S/3D, R9 100k)",
        "D5 SS34 续流二极管 (PUMP_SW→PUMP_V12)",
        "*复位默认关闭（防上电误抽气）",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 626, 348, 302, 156, "常开电磁阀驱动（失电泄气）", [
        "直接取分流电阻前 +12V（不计入泵电流）",
        "Q2 AO3400A 低边 (1G/2S/3D, R11 100k)",
        "D6 SS34 续流二极管 (VALVE_SW→+12V)",
        "失电 / 急停 / 复位 → 阀断电",
        "!二位三通常态通大气：立即泄气！",
        "断电保压须另加单向阀+常闭阀（未选）",
    ], hdr_fill="#fce7f3", stroke="#be185d", hdr_text="#831843")

    _box(out, 984, 144, 316, 108, "12 V 370 真空泵（J2）", [
        "PH2.0-2P: 1=PUMP_V12, 2=PUMP_SW",
        "稳态 500 mA / 峰值 900 mA (12 V)",
        "目标 −70..−10 kPa (< −15 kPa 0.3 s)",
    ], hdr_fill="#fee2e2", stroke="#dc2626", hdr_text="#7f1d1d")

    _box(out, 984, 276, 316, 100, "12 V 常开电磁阀（J3）", [
        "PH2.0-2P: 1=+12V, 2=VALVE_SW",
        "二位三通，常态通大气（吸气时通电）",
    ], hdr_fill="#fce7f3", stroke="#be185d", hdr_text="#831843")

    _box(out, 984, 400, 316, 104, "真空传感 + 泵温 NTC", [
        "U6 XGZP6847A: −100..0 kPa 3.3 V DIP-6",
        "J4 GH1.25-2P: 10 kΩ NTC（≤ 60 °C）",
        "*布板前按来料核对气嘴/排距",
    ], hdr_fill="#f3e8ff", stroke="#7c3aed", hdr_text="#4c1d95")

    _arrow(out, [(244, 204), (296, 204)], "#b91c1c", 2.2, "arr-r", False, "6P", 270, 196, "middle", labels)
    _arrow(out, [(244, 390), (262, 390), (262, 248), (296, 248)], "#0284c7", 1.8, "arr-b", False, "8P", 262, 320, "middle", labels)
    _arrow(out, [(592, 360), (610, 360), (610, 242), (626, 242)], "#b91c1c", 1.8, "arr-r", False, "EN", 609, 298, "middle", labels)
    _arrow(out, [(592, 412), (626, 412)], "#be185d", 1.8, "arr-r", False, "EN", 609, 404, "middle", labels)
    _arrow(out, [(928, 198), (984, 198)], "#b91c1c", 2.0, "arr-r", False, "J2", 956, 190, "middle", labels)
    _arrow(out, [(928, 364), (956, 364), (956, 326), (984, 326)], "#be185d", 2.0, "arr-r", False, "J3", 956, 318, "middle", labels)
    _arrow(out, [(984, 452), (960, 452), (960, 514), (444, 514), (444, 504)], "#6d28d9", 1.5, "arr", True, "ADC", 960, 444, "middle", labels)
    out.extend(labels)

    out.append('<rect x="20" y="550" width="1280" height="88" rx="8" fill="#fffbeb" stroke="#d97706" stroke-width="1.4"/>')
    for i, (txt, bold) in enumerate((
        ("器件选型已核对（0 TBD-PINOUT）：STM32G030F6P6 + XGZP6847A + AO3400A + SS34 + DS28E07P+ + SMF15A；注意 V1 MCU 固件尚未入库。", True),
        ("安全策略：Q1/Q2 均配 100 kΩ 栅极下拉确保复位断电（并修正 SOT-23 2=S/3=D）；INA219 挂私有 I²C2（0x45）不占用共享肩口总线。", False),
        ("未闭合项：尚未做 PCB 布线与出图；cables.csv 暂缺 V1 腕口插头至板、泵、阀线束行；hardware.csv 缺 V1 固定螺钉行；无实物实测。", False),
    )):
        out.append('<text x="34" y="%d" font-family="%s" font-size="11.5" font-weight="%s" fill="#78350f">%s</text>'
                   % (574 + i * 21, FONT, "700" if bold else "400", txt))
    out.append("</svg>\n")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out))
