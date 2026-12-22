"""生成 P1 探头读数板的 KiCad 10 原理图、引脚表、网络表、物料表。只用标准库。图的写法沿用 hand-v1-board。"""
import csv
import json
import os
import sys
import uuid

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import design  # noqa: E402
import symbols  # noqa: E402
import verify_sch  # noqa: E402  要在 hand-v1-board 的 build.py 之前导入，那边有同名文件

hv = symbols.load(os.path.join(symbols.ELEC, "hand-v1-board", "tools", "build.py"), "hv1_build")
from schgen import Project, Sheet, lint  # noqa: E402

import schgen  # noqa: E402

schgen.NS = uuid.UUID("9b6c0f52-7e1d-5a43-8f0e-2c6d51a7b3e4")
OUT = os.path.normpath(os.path.join(HERE, ".."))
PROJECT, LIB, DATE, REV = "probe-board", symbols.LIB, "2026-12-22", "P1-draft-0.1"
BANNER = "原理图草稿：没有 PCB、没有样板、没有实测。标 [计算] 的数来自 tools/afe.py。"
UNKNOWN = "未查到"
R4, R6, C4, C6, C8 = ("Resistor_SMD:R_0402_1005Metric", "Resistor_SMD:R_0603_1608Metric", "Capacitor_SMD:C_0402_1005Metric",
                      "Capacitor_SMD:C_0603_1608Metric", "Capacitor_SMD:C_0805_2012Metric")

hv.CATALOG.clear()
hv.CATALOG.update({
    "R": ("emb", "Device:R", "10k", R4, "verified-core-board-lib", "Resistor"),
    "C": ("emb", "Device:C", "100n", C4, "verified-core-board-lib", "Capacitor"),
    "TP": ("emb", "Connector:TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm", "verified-core-board-lib", "Test pad"),
    "ESD4": ("emb", "Power_Protection:TPD4E05U06DQA", "TPD4E05U06DQAR", "Package_SON:USON-10_2.5x1.0mm_P0.5mm", "verified-core-board-lib",
             "4-channel 0.5 pF ESD array"),
})
for key, sid, val, fp in (
    ("PADS", "RWC_8Pad_B", "RWC-8PAD-B", LIB + ":" + symbols.PAD_FP), ("DS28E07", "DS28E07", "DS28E07P+", "Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm"),
    ("LDO", "LP2985-33", "LP2985-33DBVR", None), ("MCU", "STM32G030F6Px", "STM32G030F6P6", None), ("MUX", "TMUX1109PW", "TMUX1109PWR", None),
    ("INA", "INA826AIDGK", "INA826AIDGKR", None), ("SW", "TS5A3166DBV", "TS5A3166DBVR", None), ("OPA", "MCP6001T-OT", "MCP6001T-I/OT", None),
    ("FET", "BSS138", "BSS138", None), ("TVS", "SMF6V0A", "SMF6V0A", None), ("SBD", "MBR0520", "MBR0520LT1G", None),
    ("ESD1", "TPD1E10B06", "TPD1E10B06DPYR", None), ("LED", "LED", "GREEN", None), ("NTC", "NTC", "NCP18XH103F03RB", None),
    ("J8", "Probe_JST_GH_8", "BM08B-GHS-TBT", None), ("SWD", "TC2030_SWD", "TC2030-NL", None),
):
    pins = "verified-datasheet" if key == "DS28E07" else symbols.PINS_EXCERPT if sid in symbols.EXCERPT_ONLY else symbols.PINS_FROM
    hv.CATALOG[key] = ("loc", sid, val, fp, pins, "")
hv.SYM_LIB_PATH, hv.SYM_LIB_NAME = os.path.join(OUT, "lib", LIB + ".kicad_sym"), LIB

# 型号: (数据手册编号, LCSC 编号, 单片价, 千片价附近的价)。美元；2026-12 用搜索结果里的页面摘录查到，下单前要再看一次
PRICES = {
    "LP2985-33DBVR": ("TI LP2985 Rev.S", "C95414", 0.2548, 0.1608), "STM32G030F6P6": ("ST DS12991", "C724040", 0.81, 0.43),
    "TMUX1109PWR": ("TI SCDS406A", "C2673338", 3.37, 2.12), "INA826AIDGKR": ("TI SBOS562G", "C51631", 1.23, 0.73),
    "TS5A3166DBVR": ("TI SCDS186E", "C353035", 0.34, 0.19), "MCP6001T-I/OT": ("Microchip DS20001733", "C116490", None, None),
    "BSS138": ("onsemi BSS138", None, None, None), "SMF6V0A": ("Vishay 85881（可换 Littelfuse SMF6.0A，C207260）", None, None, None),
    "MBR0520LT1G": ("onsemi MBR0520L", "C23848", 0.072, 0.039), "TPD1E10B06DPYR": ("TI TPD1E10B06", "C48260", 0.035, 0.019),
    "TPD4E05U06DQAR": ("TI TPD4E05U06", "C138714", 0.0752, 0.040), "DS28E07P+": ("Maxim 19-5788", "C1349849", 1.25, 0.46),
    "NCP18XH103F03RB": ("Murata NCP18XH103F03RB", "C13564", 0.036, 0.019), "BM08B-GHS-TBT": ("JST GH", None, None, None),
    "150 0.1% 25ppm": ("Yageo RT0603BRD07150RL", "C705726", 0.025, 0.014), "39.2 0.1% 25ppm": ("Yageo RT0603BRB0739R2L（10 ppm）", "C860363", None, None),
}


class SB(hv.SB):
    def _add(self, k, ref, x, y, rot=0, mirror=None, value=None, footprint=None, in_bom=True, dnp=False, note=None, f="r"):
        lib = hv.get_lib(k)
        fp = footprint or hv.CATALOG[k][3] or lib.props["Footprint"][0]
        p = super()._add(k, ref, x, y, rot, mirror, value=value, footprint=fp, in_bom=in_bom, dnp=dnp, note=note, f=f)
        if not p.props["Description"]:
            p.props["Description"] = lib.props["Description"][0]
        info = PRICES.get(p.value)
        if info:
            p.props["Datasheet_No"] = info[0]
            if info[1]:
                p.props["LCSC"] = info[1]
        return p

    def part(self, ref, x, y, horizontal, note=None):
        """取值来自 design.PARTS 的精密件。"""
        val = design.PARTS[ref][0]
        fp = C8 if ref[0] == "C" else R6
        k = "C" if ref[0] == "C" else "R"
        if horizontal:
            return self._add(k, ref, x + 3.81, y, 90, value=val, footprint=fp, note=note, f="a")
        return self._add(k, ref, x, y + 3.81, 0, value=val, footprint=fp, note=note)

    def ic(self, k, ref, x, y, where="top", dx=0.0, gap=0.635, **kw):
        """芯片；型号文字可以挪开，不压住上下的引脚号。"""
        p = self.U(k, ref, x, y, **kw)
        p.fields_ic(where, gap, dx)
        return p

    def ground_stub(self, sym, pin, rot):
        (x, y), (dx, _) = sym.P(pin), sym.out(pin)
        self.w((x, y), (x + 2.54 * dx, y))
        self.gnd(x + 2.54 * dx, y, rot)

    def Ch(self, ref, val, xl, y, footprint=None, note=None):
        return self._add("C", ref, xl + 3.81, y, 90, value=val, footprint=footprint, note=note, f="a")

    def Dn(self, k, ref, x, yt, f="r", note=None):
        """阴极（或信号端）朝上的二极管。"""
        return self._add(k, ref, x, yt + 3.81, 0, note=note, f=f)

    def tpt(self, ref, net, x, y):
        self.U("TP", ref, x, y, value=net, f="a", in_bom=False)
        self.w((x, y), (x + 5.08, y))
        if net in ("+3V3", "GND"):
            self.pwr(net, x + 5.08, y)
        else:
            self.lab(net, x + 5.08, y)


def interface(b):
    b.block(15.24, 15.24, 195.58, 195.58, "1  模块接口、供电、识别芯片")
    j = b.U("PADS", "J1", 35.56, 66.04, in_bom=False, note="Pads on the PCB itself, hard gold 0.76 um min")
    y, xp = j.P(1)[1], j.P(1)[0]
    b.w((xp, y), (95.25, y))
    b.lab("VBUS", 50.8, y)
    b.flag(60.96, y)
    b.Dn("TVS", "D1", 68.58, y)
    b.gnd(68.58, y + 7.62)
    b.w((68.58, y + 7.62), (60.96, y + 7.62))
    b.flag(60.96, y + 7.62)
    b.Cv("C1", "470n/25V", 85.09, y, footprint=C6)
    b.gnd(85.09, y + 7.62)
    b._add("SBD", "D2", 99.06, y, 270, f="a", note="Blocks reverse feed into the host (R-M2)")
    b.w((102.87, y), (132.08, y))
    b.lab("VIN", 107.95, y)
    b.flag(124.46, y)
    b.Cv("C2", "10u/25V", 116.84, y, footprint=C8)
    b.gnd(116.84, y + 7.62)
    u = b.U("LDO", "U1", 144.78, y + 2.54)
    b.w((130.81, y), (130.81, y + 5.08), u.P(3))
    b.gnd(*u.P(2))
    b.w(u.P(5), (185.42, y))
    b.w(u.P(4), (160.02, y + 5.08))
    b.Cv("C3", "10n", 160.02, y + 5.08)
    b.gnd(160.02, y + 12.7)
    b.Cv("C4", "4.7u/10V", 172.72, y, footprint=C6)
    b.gnd(172.72, y + 7.62)
    b.v33(185.42, y)
    for pin in (5, 2):
        b.ground_stub(j, pin, 90)
    for pin, net in ((3, "SDA_PAD"), (4, "SCL_PAD"), (8, "ID_PAD")):
        b.stub_lab(j, pin, net)
    for pin in (6, 7):
        b.nc(j, pin)
    for ref, rpad, rmcu, yq, net in (("Q1", "R1", "R3", 106.68, "SDA"), ("Q2", "R2", "R4", 139.7, "SCL")):
        q = b.U("FET", ref, 134.62, yq, f="bottom", note="Isolates the pad when the module is unpowered (R-M1)")
        b.v33(*q.P(1))
        b.w(q.P(2), (106.68, yq))
        b.lab(net, 106.68, yq, "L")
        b.Rv(rmcu, "10k", 116.84, yq - 12.7, f="l")
        b.w((116.84, yq - 5.08), (116.84, yq))
        b.v33(116.84, yq - 12.7)
        b.w(q.P(3), (162.56, yq))
        b.lab(net + "_PAD", 162.56, yq)
        b.Rv(rpad, "4.7k", 152.4, yq - 12.7)
        b.w((152.4, yq - 5.08), (152.4, yq))
        b.v33(152.4, yq - 12.7)
    e = b.ic("ESD4", "D3", 53.34, 116.84, gap=2.54, value="TPD4E05U06DQAR")
    b.stub_lab(e, 1, "SDA_PAD", 2.54)
    b.stub_lab(e, 2, "SCL_PAD", 2.54)
    b.stub_lab(e, 4, "ID_PAD", 2.54)
    for pin in (5, 6, 7, 9, 10):
        b.nc(e, pin)
    b.gnd(*e.P(3))
    u2 = b.U("DS28E07", "U2", 55.88, 160.02, note="PID not assigned yet")
    b.gnd(*u2.P(1))
    b.stub_lab(u2, 2, "ID_PAD")
    for pin in (3, 4, 5, 6):
        b.nc(u2, pin)
    b.text("DET 直接接地；AUX1、AUX2 不用，悬空。\n"
           "VBUS 先过肖特基再进稳压器，不会倒灌回主机。\n"
           "稳压器输入耐 16 V，高于 TVS 的钳位电压（约 10 V）。\n"
           "SDA、SCL 各串一只 MOS 管：模块没电时不拖累总线。", 91.44, 160.02)


def mcu(b):
    b.block(15.24, 200.66, 195.58, 401.32, "2  单片机、编程口、板上测温、指示灯")
    u = b.ic("MCU", "U3", 104.14, 256.54, note="Firmware not written yet")
    for pin, net in ((1, "SDA"), (20, "SCL"), (6, "NRST"), (18, "SWDIO"), (19, "SWCLK"), (11, "LED"), (8, "NTC_BOARD"), (7, "ADC_SIG"), (13, "DRIVE"),
                     (14, "DITHER"), (16, "MUX_A0"), (17, "MUX_A1"), (15, "GAIN"), (12, "TST"), (9, "DQ"), (10, "DQ_PU")):
        b.stub_lab(u, pin, net)
    b.nc(u, 2)
    b.nc(u, 3)
    b.v33(*u.P(4))
    b.gnd(*u.P(5))
    for ref, val, x, fp in (("C5", "1u", 162.56, C4), ("C6", "100n", 177.8, C4)):
        b.Cv(ref, val, x, 220.98, footprint=fp)
        b.v33(x, 220.98)
        b.gnd(x, 228.6)
    yt = 309.88
    b.Cv("C7", "100n", 30.48, yt)
    b.lab("NRST", 30.48, yt, "U")
    b.gnd(30.48, yt + 7.62)
    b.Rv("R5", "100k", 50.8, yt, note="BOOT0 low at reset")
    b.lab("SWCLK", 50.8, yt, "U")
    b.gnd(50.8, yt + 7.62)
    b.Rv("R36", "10k 1%", 76.2, yt)
    b.v33(76.2, yt)
    b._add("NTC", "TH1", 76.2, yt + 11.43, 0, f="l")
    b.gnd(76.2, yt + 15.24)
    b.w((76.2, yt + 7.62), (101.6, yt + 7.62))
    b.Cv("C26", "100n", 91.44, yt + 7.62)
    b.gnd(91.44, yt + 15.24)
    b.lab("NTC_BOARD", 101.6, yt + 7.62)
    b.Rv("R37", "1k", 127.0, yt)
    b.lab("LED", 127.0, yt, "U")
    b._add("LED", "D11", 127.0, yt + 11.43, 0, f="l")
    b.gnd(127.0, yt + 15.24)
    j = b.U("SWD", "J3", 172.72, yt + 10.16, in_bom=False, note="Pads only")
    for pin, net in ((2, "SWDIO"), (4, "SWCLK"), (3, "NRST")):
        b.stub_lab(j, pin, net, 10.16)
    b.v33(*j.P(1), 90)
    b.ground_stub(j, 5, 270)
    b.nc(j, 6)
    b.text("DRIVE：约 575 Hz 的方波，每半周后段取平均；先听一遍噪声再微调频率。\n"
           "DITHER：慢慢移动仪放输出的中点，把模数转换器的台阶误差平均掉。\n"
           "TST：只在“没有电流”时推一下 V1−，分清“没浸到”和“断线”。\n"
           "DQ_PU：给探头测温芯片供电的上拉。测电导时 DQ 拉低、DQ_PU 关掉，\n"
           "     数字线上没有电压也没有动作。\n"
           "板上测温（TH1）：探头闲置在空气里时，用来核对探头里的测温芯片。", 20.32, 347.98)


def front_end(b):
    b.block(200.66, 15.24, 579.12, 200.66, "3  激励、参考电阻、探头插座")
    y = 63.5
    b.w((213.36, y), (218.44, y))
    b.lab("DRIVE", 213.36, y, "L")
    b.part("R6", 218.44, y, True)
    b.w((226.06, y), (233.68, y))
    b.part("C8", 233.68, y, True)
    b.w((241.3, y), (256.54, y))
    b.part("R7", 256.54, y, True)
    b.w((264.16, y), (281.94, y))
    b.part("R8", 281.94, y, True)
    b.w((289.56, y), (307.34, y))
    b.part("C9", 307.34, y, True)
    b.w((314.96, y), (335.28, y))
    b.lab("PROBE_I", 335.28, y)
    b.Dn("ESD1", "D4", 325.12, y)
    b.gnd(325.12, y + 7.62)
    for x, ref, net in ((248.92, "R21", "S_N2"), (271.78, "R22", "S_N1"), (299.72, "R23", "S_N0")):
        b.w((x, y), (x, y + 5.08))
        b.Rv(ref, "1k 1%", x, y + 5.08)
        b.w((x, y + 12.7), (x, y + 15.24), (x + 2.54, y + 15.24))
        b.lab(net, x + 2.54, y + 15.24)
    b.Rv("R11", "1M 1%", 271.78, y - 15.24)
    b.w((271.78, y - 7.62), (271.78, y))
    b.lab("VB", 271.78, y - 15.24, "U")

    b.w((373.38, y), (416.56, y))
    b.lab("PROBE_G", 373.38, y, "L")
    b.Dn("ESD1", "D9", 381.0, y)
    b.gnd(381.0, y + 7.62)
    b.Rv("R10", "1M 1%", 406.4, y, note="Keeps the wet side at 0 V DC")
    b.gnd(406.4, y + 7.62)
    b.part("R9", 416.56, y, True)
    b.w((424.18, y), (431.8, y))
    b.part("C10", 431.8, y, True)
    b.w((439.42, y), (447.04, y))
    b.gnd(447.04, y)

    rows = (("V1P", "D5", "R12", "C11", "R16"), ("V1N", "D6", "R13", "C12", "R17"), ("V2P", "D7", "R14", "C13", "R18"), ("V2N", "D8", "R15", "C14", "R19"))
    for i, (net, dref, rs, cs, rb) in enumerate(rows):
        yy = 101.6 + 22.86 * i
        b.w((223.52, yy), (243.84, yy))
        b.lab("PROBE_" + net, 223.52, yy, "L")
        b.Dn("ESD1", dref, 231.14, yy)
        b.gnd(231.14, yy + 7.62)
        b.Rh(rs, "1k 1%", 243.84, yy)
        b.w((251.46, yy), (259.08, yy))
        b.Ch(cs, "470n X7R", 259.08, yy, footprint=C6)
        b.w((266.7, yy), (289.56, yy))
        b.Rv(rb, "1M 1%", 276.86, yy)
        b.w((276.86, yy + 7.62), (276.86, yy + 10.16), (279.4, yy + 10.16))
        b.lab("VB", 279.4, yy + 10.16)
        if net == "V1N":
            b.lab("S_V1N", 281.94, yy)
            b.w((289.56, yy), (299.72, yy))
            b.Rh("R20", "1M 1%", 299.72, yy)
            b.w((307.34, yy), (312.42, yy))
            b.lab("TST", 312.42, yy)
        else:
            b.lab("S_" + net, 289.56, yy)

    yd = 124.46
    b.w((373.38, yd), (408.94, yd))
    b.lab("PROBE_DQ", 373.38, yd, "L")
    b.Dn("ESD1", "D10", 381.0, yd)
    b.gnd(381.0, yd + 7.62)
    b.Rv("R34", "1.5k 1%", 396.24, yd - 12.7, note="TMP1826 bus power: 0.73 k to 2.2 k at 3.3 V")
    b.w((396.24, yd - 5.08), (396.24, yd))
    b.lab("DQ_PU", 396.24, yd - 12.7, "U")
    b.Rh("R35", "100", 408.94, yd)
    b.w((416.56, yd), (421.64, yd))
    b.lab("DQ", 421.64, yd)

    j = b.U("J8", "J2", 538.48, 83.82, value="BM08B-GHS-TBT", note="To panel M8 8-pin A-coded socket")
    for pin, net in enumerate(("PROBE_I", "PROBE_V1P", "PROBE_V1N", "PROBE_V2P", "PROBE_V2N", "PROBE_G"), 1):
        b.stub_lab(j, pin, net, 12.7)
    b.ground_stub(j, 7, 270)
    b.stub_lab(j, 8, "PROBE_DQ", 12.7)
    b.gnd(*j.P("MP"))
    b.text("插座 8 芯：1 I，2 V1+，3 V1−，4 V2+，5 V2−，6 G，7 GND（数字地），8 DQ。\n"
           "G 是测量电流的回路，GND 是测温芯片的地：两根线在板上才碰头，测量电流不走 GND 线。\n"
           "I 旁边不放地线，插头有潮气时漏电只会落到 G，不会偷走参考电阻量过的电流。\n"
           "六根电极线都有电容隔直，坏任何一个件，流进汤里的直流都只有约 1 µA [计算]（afe.py 第四节）。\n"
           "测温线不通汤。万一在探头里破皮：先用单片机内部弱上拉试一下，拉不高就不开 R34。\n"
           "参考电阻 R7、R8 在 I 这一侧：锅就算接地分走电流，量到的仍是流进管子的全部电流。\n"
           "G 环经 47 Ω 接地：电磁炉从锅里灌进来的电流从这里走掉，不经过参考电阻。", 368.3, 152.4)


def analog(b):
    b.block(200.66, 205.74, 579.12, 345.44, "4  多路开关、仪表放大器、输出中点")
    u = b.ic("MUX", "U4", 248.92, 259.08, dx=-5.08)
    for pin, net in ((4, "S_N2"), (5, "S_N1"), (6, "S_V1P"), (7, "S_V2P"), (13, "S_N1"), (12, "S_N0"), (11, "S_V1N"), (10, "S_V2N"),
                     (1, "MUX_A0"), (16, "MUX_A1"), (2, "3V3A"), (14, "3V3A")):
        b.stub_lab(u, pin, net, 2.54 if pin == 14 else 5.08)
    b.gnd(*u.P(3))
    b.gnd(*u.P(15))
    ya, yb = u.P(8)[1], u.P(9)[1]
    ina = b.ic("INA", "U5", 383.54, ya + 7.62, "topright", 6.35)
    yn = ina.P(1)[1]
    b.w(u.P(8), ina.P(4))
    b.w(u.P(9), (294.64, yb), (294.64, yn), ina.P(1))
    b.lab("MA", 274.32, ya)
    b.lab("MB", 274.32, yb)
    b.Cv("C15", "47p C0G", 304.8, ya - 7.62)
    b.gnd(304.8, ya - 7.62, 180)
    b.w((322.58, ya), (322.58, ya + 3.81))
    b.Cv("C17", "100p C0G", 322.58, ya + 3.81)
    b.w((322.58, ya + 11.43), (322.58, yn))
    b.Cv("C16", "47p C0G", 340.36, yn)
    b.gnd(340.36, yn + 7.62)
    b.stub_lab(ina, 2, "RGA")
    b.stub_lab(ina, 3, "RGB")
    b.stub_lab(ina, 8, "3V3A", 2.54)
    b.gnd(*ina.P(5))
    b.stub_lab(ina, 6, "REF")
    yo = ina.P(7)[1]
    b.w(ina.P(7), (414.02, yo))
    b.lab("INA_OUT", 401.32, yo)
    b.Rh("R32", "1k", 414.02, yo)
    b.w((421.64, yo), (436.88, yo))
    b.Cv("C20", "1n C0G", 429.26, yo)
    b.gnd(429.26, yo + 7.62)
    b.lab("ADC_SIG", 436.88, yo)

    y1, y2 = 300.99, 320.04
    b.w((325.12, y1), (359.41, y1))
    b.lab("RGA", 325.12, y1, "L")
    b.part("R28", 359.41, y1, True)
    b.w((367.03, y1), (411.48, y1))
    b.lab("RGB", 411.48, y1)
    sw = b.ic("SW", "U6", 368.3, y2 + 2.54, "topright", 8.89)
    b.w((332.74, y1), (332.74, y2), (340.36, y2))
    b.part("R29", 340.36, y2, True)
    b.w((347.98, y2), sw.P(1))
    b.stub_lab(sw, 4, "GAIN")
    b.stub_lab(sw, 5, "3V3A", 2.54)
    b.gnd(*sw.P(3))
    b.w(sw.P(2), (388.62, y2 + 2.54))
    b.part("R30", 388.62, y2 + 2.54, True)
    b.w((396.24, y2 + 2.54), (403.86, y2 + 2.54), (403.86, y1))

    y = 236.22
    b.w((459.74, y), (464.82, y))
    b.lab("DITHER", 459.74, y, "L")
    b.Rh("R31", "75k 1%", 464.82, y)
    b.w((472.44, y), (505.46, y))
    b.Rv("R26", "20k 1%", 480.06, y - 7.62)
    b.lab("3V3A", 480.06, y - 7.62, "U")
    b.Rv("R27", "20k 1%", 480.06, y)
    b.gnd(480.06, y + 7.62)
    b.Cv("C19", "100n X7R", 495.3, y)
    b.gnd(495.3, y + 7.62)
    op = b.ic("OPA", "U7", 523.24, y + 2.54, "topright", 8.89)
    b.w((505.46, y), op.P(3))
    b.w(op.P(4), (510.54, op.P(4)[1]), (510.54, y + 20.32), (541.02, y + 20.32), (541.02, op.P(1)[1]))
    b.w(op.P(1), (546.1, op.P(1)[1]))
    b.lab("REF", 546.1, op.P(1)[1])
    b.stub_lab(op, 5, "3V3A", 2.54)
    b.gnd(*op.P(2))

    y = 284.48
    b.Rv("R24", "24.9k 1%", 480.06, y - 7.62)
    b.lab("3V3A", 480.06, y - 7.62, "U")
    b.Rv("R25", "10k 1%", 480.06, y)
    b.gnd(480.06, y + 7.62)
    b.w((480.06, y), (510.54, y))
    b.Cv("C18", "1u", 497.84, y)
    b.gnd(497.84, y + 7.62)
    b.lab("VB", 510.54, y)

    y = 317.5
    b.v33(431.8, y)
    b.w((431.8, y), (436.88, y))
    b.Rh("R33", "10", 436.88, y)
    b.w((444.5, y), (538.48, y))
    b.lab("3V3A", 447.04, y)
    b.flag(459.74, y)
    for i, (ref, val, fp) in enumerate((("C21", "10u/10V", C8), ("C22", "100n", C4), ("C23", "100n", C4), ("C24", "100n", C4), ("C25", "100n", C4))):
        x = 467.36 + 17.78 * i
        b.Cv(ref, val, x, y, footprint=fp)
        b.gnd(x, y + 7.62)


def test_points(b):
    b.block(200.66, 350.52, 403.86, 401.32, "5  工厂测试点（J1、J3 的焊盘也用来下针）")
    nets = ("+3V3", "3V3A", "GND", "VB", "REF", "INA_OUT", "PROBE_DQ", "PROBE_I", "PROBE_V1P", "PROBE_V1N", "PROBE_V2P", "PROBE_V2N", "PROBE_G")
    for i, net in enumerate(nets):
        b.tpt("TP%d" % (i + 1), net, 210.82 + 27.94 * (i % 7), 373.38 + 20.32 * (i // 7))


def bom(data):
    groups = {}
    for ref, c in data["components"].items():
        if not c["is_power"] and c["in_bom"]:
            groups.setdefault((c["value"], c["footprint"], c["description"]), []).append(ref)
    rows, total, missing = [], 0.0, []
    for (value, fp, desc), refs in groups.items():
        refs.sort(key=verify_sch.base._nk)
        doc, lcsc, p1, pk = PRICES.get(value, ("通用件", None, None, None))
        if p1 is None:
            missing.append(value)
        else:
            total += len(refs) * pk
        rows.append([len(refs), " ".join(refs), value, fp, desc, doc, lcsc or UNKNOWN, UNKNOWN if p1 is None else "%.3f" % p1,
                     UNKNOWN if pk is None else "%.3f" % pk])
    rows.sort(key=lambda r: verify_sch.base._nk(r[1].split()[0]))
    return rows, total, missing


def write_text(name, text):
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def write_project():
    pro = {
        "board": {"design_settings": {"defaults": {}, "diff_pair_dimensions": [], "drc_exclusions": [], "rules": {}, "track_widths": [],
                                      "via_dimensions": []}},
        "boards": [], "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []}, "meta": {"filename": PROJECT + ".kicad_pro", "version": 1},
        "net_settings": {"classes": [], "meta": {"version": 0}}, "pcbnew": {"page_layout_descr_file": ""}, "sheets": [], "text_variables": {},
    }
    write_text(PROJECT + ".kicad_pro", json.dumps(pro, indent=2, ensure_ascii=False) + "\n")
    for table, ext in (("sym", "kicad_sym"), ("fp", "pretty")):
        write_text(table + "-lib-table", '(%s_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/lib/%s.%s")(options "")'
                   '(descr "RWC taste probe board P1"))\n)\n' % (table, LIB, LIB, ext))


def write_csv(name, header, rows):
    with open(os.path.join(OUT, "exports", name), "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def main():
    symbols.build(hv.SYM_LIB_PATH)
    hv._CACHE.clear()
    pr = Project(PROJECT, DATE, REV, "RealWorldClaw")
    root = Sheet(pr, PROJECT + ".kicad_sch", "P1 taste probe readout board (7-ring tube cell)", "A2", {1: BANNER})
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid
    b = SB(root)
    for part in (interface, mcu, front_end, analog, test_points):
        part(b)
    hv.renumber_power(root)
    write_text(root.file, root.to_text())
    probs = lint(root)
    for p in probs:
        print("  LINT: " + p)
    write_project()
    os.makedirs(os.path.join(OUT, "exports"), exist_ok=True)
    data = verify_sch.base.flatten_project(OUT)
    pins, nets, _ = verify_sch.base.build_export_tables(data)
    write_csv("pinout.csv", verify_sch.PIN_HEADER, pins)
    write_csv("netlist.csv", ["net", "pin_count", "pins"], nets)
    rows, total, missing = bom(data)
    write_csv("bom.csv", ["数量", "位号", "值或型号", "封装", "说明", "数据手册", "LCSC", "单片价USD", "批量价USD"], rows)
    print("lint=%d 元件=%d 网络=%d 物料行=%d" % (len(probs), sum(not c["is_power"] for c in data["components"].values()), len(nets), len(rows)))
    print("查到价的件，批量合计 US$%.2f；未查到价：%s" % (total, "、".join(missing)))
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
