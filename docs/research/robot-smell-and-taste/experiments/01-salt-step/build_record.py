"""Builds the record workbook of experiment 1 (record_zh.xlsx): blank yellow cells to fill, every result a formula.

The pack list is drawn with the batch number as random seed, so the same call always gives the same list.
Numbers come from design.py, expected errors from design.json.
Usage: python build_record.py record_zh.xlsx [batch]      then recalculate the file once (opening and saving it in a spreadsheet program is enough)
"""

import json, os, sys
import numpy as np
from openpyxl import Workbook
from openpyxl.chart import Reference, ScatterChart, Series
from openpyxl.chart.legend import LegendEntry
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.datavalidation import DataValidation

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import design as D

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "record_zh.xlsx")
BATCH = int(sys.argv[2]) if len(sys.argv) > 2 else 1
SIM = json.load(open(os.path.join(HERE, "design.json")))
N, FIRST = D.PORTIONS, 6  # the portions stand in rows 6-35 of every sheet, the example in row 5
LAST, EX = FIRST + N - 1, FIRST - 1
STOCKS = ["鸡汤", "鱼汤", "番茄汤", "香菇汤", "黄豆汤", "萝卜汤"]
S_STD, S_STOCK, S_PACK, S_READ, S_RES, S_JUDGE, S_CALC, S_CONST = "1 标准盐水", "2 底汤", "3 配样单", "4 测量记录", "5 结果", "6 判定", "计算", "常数"

# ------------------------------------------------------------------ looks
FACE = "微软雅黑"
INK, SOFT, BLUE, GREEN = "191919", "7F7F7F", "0000FF", "007A33"
line = Side(style="thin", color="BFBFBF")
BOX = Border(left=line, right=line, top=line, bottom=line)
fill = lambda c: PatternFill("solid", fgColor=c)
YELLOW, HEAD, PALE, GREY = fill("FFF2A8"), fill("DCE9F9"), fill("F5F5F5"), fill("E4E4E4")
CENTER, LEFT = (Alignment(horizontal=x, vertical="center", wrap_text=True) for x in ("center", "left"))
RUN = Alignment(horizontal="left", vertical="center")  # headings: run over the empty cells to the right


def put(ws, ref, value=None, fmt=None, look="plain", align=CENTER, bold=False, size=10, box=True):
    c = ws[ref]
    c.value = value
    color = {"input": BLUE, "example": SOFT, "note": SOFT}.get(look, INK)
    c.font = Font(name=FACE, size=size, bold=bold or look == "head", italic=look == "example", color=color)
    c.alignment = align
    if look == "input":
        c.fill = YELLOW
    elif look == "head":
        c.fill = HEAD
    elif look == "example":
        c.fill = PALE
    elif look == "none":
        c.fill = GREY
    if box:
        c.border = BOX
    if fmt:
        c.number_format = fmt
    return c


def title(ws, text, note, width, height=30):
    """Row 1: title. Row 2: what to do on this sheet."""
    put(ws, "A1", text, align=RUN, bold=True, size=15, box=False)
    ws.row_dimensions[1].height = 26
    ws.merge_cells(f"A2:{L(width)}2")
    put(ws, "A2", note, align=LEFT, box=False)
    ws.row_dimensions[2].height = height


def widths(ws, values):
    for i, w in enumerate(values, 1):
        ws.column_dimensions[L(i)].width = w


def page(ws, landscape, area=None, titles=None):
    ws.page_setup.paperSize, ws.page_setup.orientation = 9, "landscape" if landscape else "portrait"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.page_margins.top = ws.page_margins.bottom = 0.4
    ws.print_options.horizontalCentered = True
    if area:
        ws.print_area = area
    ws.sheet_view.showGridLines = False


def positive(ws, area, text="这里只填大于 0 的数字"):
    v = DataValidation(type="decimal", operator="greaterThan", formula1="0", allow_blank=True, showErrorMessage=True, errorTitle="请检查", error=text)
    ws.add_data_validation(v)
    v.add(area)


wb = Workbook()
intro = wb.active
intro.title = "说明"
std, stock, pack, read, res, judge, calc, const = (wb.create_sheet(n) for n in (S_STD, S_STOCK, S_PACK, S_READ, S_RES, S_JUDGE, S_CALC, S_CONST))
at = lambda sheet, ref: f"'{sheet}'!{ref}"

# ------------------------------------------------------------------ constants
CONSTANTS = [
    ("A", "食盐的电导系数", D.A, "mS/cm 每 mol/L", "钠 50.1 加氯 76.3（25 °C，离子极稀时的数值），与论文代码 fusion.py 相同"),
    ("W", "天然离子的电导系数", D.W, "mS/cm 每 mol/L", "钾 73.5 加有机酸根约 38，与 fusion.py 相同"),
    ("NAT", "底汤里天然离子的浓度", D.NATURAL, "mol/L", "假设：0.005–0.05 的中点，与 fusion.py 相同；三次读数法不用它"),
    ("CURVE", "电导变弯的程度", D.CURVE, "", "浓度越高电导增加越慢，与 fusion.py 相同"),
    ("OTHER", "其他离子", D.OTHER, "mol/L", "与 fusion.py 相同"),
    ("PCT", "1 mol/L 食盐合多少 %", D.PCT, "%", "食盐的摩尔质量 58.44 g/mol"),
    ("C0", "逐步逼近的起点", 0.1, "mol/L", "只影响开头，6 步以后与起点无关"),
    ("MSG", "1 g 味精的钠折成食盐", round(D.MSG_AS_SALT, 4), "g", "58.44 除以 187.13（一水谷氨酸钠）"),
    ("NA", "1 g 钠折成食盐", 2.542, "g", "58.44 除以 22.99"),
    ("OWN", "未加盐底汤的本底盐", D.STOCK_SALT, "%", "假设值；底汤送检后，真值改用送检结果"),
    ("SOY", "酱油含盐（没有标签也没送检时）", D.SOY_SALT, "g/g", "假设值；有标签或送检结果就不用它"),
    ("DENS", "酱油密度", 1.18, "g/mL", "假设值；可以自己量 10 mL 称一下再改"),
    ("LIM", "判定线：偏差超过它算错", D.LIMIT, "个百分点", "论文表 8 第 1 行，事先定好，做完不改"),
    ("STRICT", "更严的线（只报告，不用来判定）", D.STRICT, "个百分点", "外部评审提出的要求"),
    ("PASS", "30 份里错几份以内算通过", D.PASS, "份", "事先定好"),
    ("FAIL", "30 份里错几份起算推翻", D.FAIL, "份", "事先定好"),
    ("PASS60", "两批 60 份合计错几份以内算通过", D.PASS_60, "份", "事先定好"),
    ("NMIN", "一批至少要有几份可用", 27, "份", "事先定好；少于它就补做，不下结论"),
    ("TDIFF", "两次读数允许的温差", 1, "°C", "没有温度补偿时，1 °C 约使电导变 2%"),
    ("SPREAD", "六杯盐水允许的最大差别", 0.05, "", "模拟：探头的比值偏 5% 时，九成误差从 0.20 升到 0.34"),
    ("REPEAT", "同一杯重复读数允许的最大差别", 0.03, "", "模拟：读数散布从 1% 升到 3% 时，九成误差从 0.16 升到 0.28"),
    ("KMAX", "未加盐底汤的读数上限", 8, "mS/cm", "按天然离子 0.05 mol/L、本底盐 0.15% 算出，超过就要查"),
    ("POT", "底汤含钾上限", 195, "mg/100 g", "0.05 mol/L；超过时两次读数法会偏高"),
    ("LABOK", "送检与称重允许的差别", 0.10, "", "模拟按实验室误差 5% 算，这里放宽一倍"),
    ("BRIX", "1% 食盐使糖度计多读几度", round(D.BRIX["salt"], 2), "°Bx", "折射率增量 0.0017 除以 0.00143（每 1%）"),
    ("BRIXOK", "糖度计的线：偏差超过它算错", 0.5, "个百分点", "外部评审提出的要求"),
]
K = {}
title(const, "常数", "黑字是固定数值，不要改；前六行与 design.py 一致。只有黄格里的酱油密度可以按自己量的改。", 4)
for i, h in enumerate(("名称", "数值", "单位", "来源和说明"), 1):
    put(const, f"{L(i)}4", h, look="head")
for i, (key, name, value, unit, why) in enumerate(CONSTANTS, 5):
    K[key] = f"'{S_CONST}'!$B${i}"
    put(const, f"A{i}", name, align=LEFT)
    put(const, f"B{i}", value, "0%" if key in ("SPREAD", "REPEAT", "LABOK") else "General", "input" if key == "DENS" else "plain")
    put(const, f"C{i}", unit)
    put(const, f"D{i}", why, align=LEFT)
widths(const, [34, 11, 17, 66])
page(const, True)

# ------------------------------------------------------------------ 1 salt solutions
title(std, "1 标准盐水：检查两支探头", "每杯称 500 g 纯净水，加盐搅到全化，放到约 45 °C 再读。只看读数之间的比例对不对，不要求绝对值准。笔 B 买来后不做任何校准。", 12, 32)
for i, h in enumerate(("杯号", "目标\n浓度 %", "目标\n加盐 g", "实称\n水 g", "实称\n盐 g", "实际\n浓度 %", "计算值\nmS/cm", "A 读数\nmS/cm", "B 读数\nmS/cm", "A÷\n计算值", "B÷\n计算值", "说明"), 1):
    put(std, f"{L(i)}4", h, look="head")
std.row_dimensions[4].height = 32
STD_ROWS = [("示例", 1.0, (500, 5.06, 17.9, 21.3))] + [(i, t, None) for i, t in enumerate((0.3, 0.5, 0.8, 1.2, 1.6, 2.0), 1)]
for r, (no, target, ex) in enumerate(STD_ROWS, EX):
    look, field = ("example", "example") if ex else ("plain", "input")
    put(std, f"A{r}", no, look=look)
    put(std, f"B{r}", target, "0.0", look)
    put(std, f"C{r}", f"=500*B{r}/(100-B{r})", "0.00", look)
    for col, fmt, i in (("D", "0", 0), ("E", "0.00", 1), ("H", "0.00", 2), ("I", "0.00", 3)):
        put(std, f"{col}{r}", ex[i] if ex else None, fmt, field)
    put(std, f"F{r}", f'=IF(COUNT(D{r}:E{r})=2,100*E{r}/(D{r}+E{r}),"")', "0.00", look)
    c = f"F{r}/{K['PCT']}"
    put(std, f"G{r}", f'=IF(ISNUMBER(F{r}),{K["A"]}*{c}*(1-{K["CURVE"]}*SQRT({c}+{K["OTHER"]})),"")', "0.00", look)
    for col, src in (("J", "H"), ("K", "I")):
        put(std, f"{col}{r}", f'=IF(AND(ISNUMBER(G{r}),ISNUMBER({src}{r})),{src}{r}/G{r},"")', "0.000", look)
    put(std, f"L{r}", "看格式用，不参与计算" if ex else None, look=look, align=LEFT)
R0, R1 = FIRST, FIRST + 5
put(std, "A14", "重复性：1.2% 那杯，每次拿出探头再放回，连读 5 次", align=RUN, bold=True, box=False)
for i, h in enumerate(("探头", "第 1 次", "第 2 次", "第 3 次", "第 4 次", "第 5 次", "最大与\n最小差", "结论"), 1):
    put(std, f"{L(i)}15", h, look="head")
for r, name in ((16, "A"), (17, "B")):
    put(std, f"A{r}", name)
    for col in "BCDEF":
        put(std, f"{col}{r}", None, "0.00", "input")
    put(std, f"G{r}", f'=IF(COUNT(B{r}:F{r})=5,(MAX(B{r}:F{r})-MIN(B{r}:F{r}))/AVERAGE(B{r}:F{r}),"")', "0.0%")
    put(std, f"H{r}", f'=IF(ISNUMBER(G{r}),IF(G{r}<={K["REPEAT"]},"合格","不合格"),"")')
std.row_dimensions[15].height = std.row_dimensions[21].height = 32
put(std, "A20", "六杯的结果", align=RUN, bold=True, box=False)
for i, h in enumerate(("探头", "读了几杯", "平均倍数", "最大与\n最小差", "结论"), 1):
    put(std, f"{L(i)}21", h, look="head")
for r, name, col in ((22, "A", "J"), (23, "B", "K")):
    put(std, f"A{r}", name)
    put(std, f"B{r}", f"=COUNT({col}{R0}:{col}{R1})", "0")
    put(std, f"C{r}", f'=IF(B{r}>=5,AVERAGE({col}{R0}:{col}{R1}),"")', "0.000")
    put(std, f"D{r}", f'=IF(B{r}>=5,MAX({col}{R0}:{col}{R1})/MIN({col}{R0}:{col}{R1})-1,"")', "0.0%")
    put(std, f"E{r}", f'=IF(B{r}=0,"",IF(B{r}<5,"至少读 5 杯",IF(D{r}<={K["SPREAD"]},"能用","换一支")))')
std.merge_cells("A25:L25")
put(std, "A25", "平均倍数只用来换算“只读一次”的对照结果；加盐前后相比的方法不用它。B 的倍数偏离 1 很多也没关系，这正是要检验的事。", align=LEFT, look="note", box=False)
std.row_dimensions[25].height = 30
GAIN = at(S_STD, "$C$22")
positive(std, f"D{R0}:E{R1}")
positive(std, f"H{R0}:I{R1}")
positive(std, "B16:F17")
widths(std, [8, 10, 10, 11, 11, 12, 14, 13, 13, 11, 11, 24])
page(std, True)

# ------------------------------------------------------------------ 2 stocks, soy sauce, laboratory
title(stock, "2 底汤、酱油和送检结果", "底汤煮好、滤清、还没放任何含盐的料时，取一杯放到约 45 °C 读一次。送检可做可不做：不送检时，真值约有 ±0.06 个百分点的误差，不影响 0.25 这条线。", 9, 32)
for i, h in enumerate(("编号", "底汤", "用在哪几份", "未加盐时\nA 读数 mS/cm", "糖度计 °Bx\n（可选）", "送检：钠\nmg/100 g", "送检：钾\nmg/100 g", "本底盐 %", "提示"), 1):
    put(stock, f"{L(i)}4", h, look="head")
stock.row_dimensions[4].height = 32
per = N // len(STOCKS)
for r, name in enumerate(["示例汤"] + STOCKS, EX):
    ex, i = r == EX, r - FIRST
    look, field = ("example", "example") if ex else ("plain", "input")
    put(stock, f"A{r}", "示例" if ex else i + 1, look=look)
    put(stock, f"B{r}", name, look=field)
    put(stock, f"C{r}", "看格式用" if ex else f"{i * per + 1}–{(i + 1) * per}", look=look)
    for col, fmt, v in (("D", "0.00", 4.12), ("E", "0.0", 1.4), ("F", "0", 34), ("G", "0", 96)):
        put(stock, f"{col}{r}", v if ex else None, fmt, field)
    put(stock, f"H{r}", f'=IF(ISNUMBER(F{r}),F{r}*{K["NA"]}/1000,{K["OWN"]})', "0.000", look)
    put(stock, f"I{r}", f'=IF(COUNT(D{r},G{r})=0,"",IF(AND(ISNUMBER(D{r}),D{r}>{K["KMAX"]}),"读数偏高：先查有没有混进含盐的料",IF(AND(ISNUMBER(G{r}),G{r}>{K["POT"]}),"含钾偏高：两次读数法可能偏高","正常")))', look=look, align=LEFT)
put(stock, "A14", "酱油（全程只用一瓶）", align=RUN, bold=True, box=False)
for i, h in enumerate(("送检：钠\nmg/100 g", "标签：每份\n多少 mL", "标签：每份\n含钠 mg", "折成盐 g/g", "用的是哪个数"), 1):
    put(stock, f"{L(i + 1)}15", h, look="head")
stock.row_dimensions[15].height = 32
for col in "BCD":
    put(stock, f"{col}16", None, "0", "input")
put(stock, "E16", f'=IF(ISNUMBER(B16),B16*{K["NA"]}/100000,IF(COUNT(C16:D16)=2,D16*{K["NA"]}/1000/(C16*{K["DENS"]}),{K["SOY"]}))', "0.000")
put(stock, "F16", '=IF(ISNUMBER(B16),"送检值",IF(COUNT(C16:D16)=2,"标签值","假设值"))')
SOY = at(S_STOCK, "$E$16")
put(stock, "A19", "成品汤抽查（可选）：读完第二次后各留 200 g 送检，核对称量有没有出错", align=RUN, bold=True, box=False)
for i, h in enumerate(("抽到第几份", "送检：钠\nmg/100 g", "折成盐 %", "称重算出的\n真值 %", "相差", "提示"), 1):
    put(stock, f"{L(i + 1)}20", h, look="head")
stock.row_dimensions[20].height = 32
rng = np.random.default_rng(1000 + BATCH)
SAMPLES = sorted(int(rng.choice(np.arange(g * 10, g * 10 + 10)) + 1) for g in range(3))
for r, k in enumerate(SAMPLES, 21):
    put(stock, f"B{r}", k)
    put(stock, f"C{r}", None, "0", "input")
    put(stock, f"D{r}", f'=IF(ISNUMBER(C{r}),C{r}*{K["NA"]}/1000,"")', "0.00")
    put(stock, f"F{r}", f'=IF(AND(ISNUMBER(D{r}),ISNUMBER(E{r})),D{r}/E{r}-1,"")', "+0.0%;-0.0%;0.0%")
    put(stock, f"G{r}", f'=IF(ISNUMBER(F{r}),IF(ABS(F{r})<={K["LABOK"]},"对得上","对不上"),"")')
positive(stock, f"D{FIRST}:G{FIRST + 5}")
positive(stock, "B16:D16")
positive(stock, "C21:C23")
stock.merge_cells("A25:I25")
put(stock, "A25", "送检项目：GB 5009.91-2017，一次测出钾和钠。请实验室按 mg/100 g 报数（报 mg/kg 的除以 10）。样品：6 种底汤、1 瓶酱油、3 份成品汤，共 10 个，先询价。", align=LEFT, look="note", box=False)
stock.row_dimensions[25].height = 30
widths(stock, [8, 16, 16, 17, 16, 16, 16, 14, 34])
page(stock, True)

# ------------------------------------------------------------------ 3 packs (helper only)
draw = D.packs(np.random.default_rng(BATCH), (N,))
TARGET = [("C", "食盐", "salt", 1), ("D", "味精", "msg", 1), ("E", "酱油", "soy", 1), ("F", "白糖", "sugar", 0), ("G", "米醋", "vinegar", 0), ("H", "食用油", "oil", 0), ("I", "淀粉", "starch", 0), ("J", "加盐", "step", 1)]
targets = {k: np.round(draw[k], n) for _, _, k, n in TARGET}
targets["salt"] = np.where(targets["salt"] < 0.3, 0.0, targets["salt"])  # less than 0.3 g is not worth weighing
EX_PACK = dict(salt=2.4, msg=1.2, soy=3.0, sugar=8, vinegar=0, oil=12, starch=4, step=2.1)
EX_REAL = dict(salt=2.41, msg=1.18, soy=3.05, step=2.12)
title(pack, f"3 配样单（第 {BATCH} 批）：只给帮手看，测量的人不能看", "甲杯：把食盐到淀粉这七样装进一个带盖小杯；乙包：“加盐”单独装一小袋。只在外面写份号。含盐的四样称到 0.01 g，不必凑准，照实写进黄格；其余四样按目标称，差 0.2 g 以内。灰格不用填。", 15, 46)
for first, last, text in (("A", "B", ""), ("C", "I", "甲杯：目标 g"), ("J", "J", "乙包"), ("K", "N", "实称 g（含盐的四样）")):
    if first != last:
        pack.merge_cells(f"{first}3:{last}3")
    put(pack, f"{first}3", text, look="head")
for i, h in enumerate(["份号", "底汤"] + [t[1] for t in TARGET] + ["食盐", "味精", "酱油", "加盐", "提示"], 1):
    put(pack, f"{L(i)}4", h, look="head")
REAL = (("K", "C", "salt"), ("L", "D", "msg"), ("M", "E", "soy"), ("N", "J", "step"))
for r in range(EX, LAST + 1):
    ex, i = r == EX, r - FIRST
    look = "example" if ex else "plain"
    put(pack, f"A{r}", "示例" if ex else i + 1, look=look)
    put(pack, f"B{r}", f"={at(S_STOCK, f'$B${EX if ex else FIRST + i // per}')}", look=look)
    for col, _, k, n in TARGET:
        v = EX_PACK[k] if ex else float(targets[k][i])
        put(pack, f"{col}{r}", v, ("0.0" if n else "0") + ';;"—"', look)
    for col, src, k in REAL:
        used = pack[f"{src}{r}"].value > 0
        put(pack, f"{col}{r}", EX_REAL[k] if ex else None, "0.00", look if ex else ("input" if used else "none"))
    missing = ",".join(f'AND({src}{r}>0,{col}{r}="")' for col, src, _ in REAL)
    far = ",".join(f"ABS({col}{r}-{src}{r})>0.5" for col, src, _ in REAL)
    put(pack, f"O{r}", f'=IF(COUNT(K{r}:N{r})=0,"",IF(OR({missing}),"缺实称",IF(OR({far}),"齐，但与目标差得多，请核对","齐")))', look=look)
positive(pack, f"K{FIRST}:N{LAST}")
for r in range(EX, LAST + 1):
    pack.row_dimensions[r].height = 27
widths(pack, [6, 9] + [7] * 8 + [8.5] * 4 + [15])
page(pack, False, f"A1:O{LAST}")

# ------------------------------------------------------------------ 4 readings
title(read, "4 测量记录", "把纸上的记录抄到黄格里。读数写三次里的中间值。没有笔 B 或没有糖度计就空着。要剔除的份，必须在拆开配样单之前写好原因。", 14, 32)
for i, h in enumerate(("份号", "底汤", "底汤重\ng", "总重 g\n（加盐前）", "加盐前 A\nmS/cm", "加盐前 B\nmS/cm", "加盐前\n°C", "加盐后 A\nmS/cm", "加盐后 B\nmS/cm", "加盐后\n°C", "糖度计 °Bx\n（可选）", "剔除原因", "备注", "提示"), 1):
    put(read, f"{L(i)}4", h, look="head")
read.row_dimensions[4].height = 34
EX_READ = (400, 414, 16.9, 20.4, 45.2, 23.9, 28.9, 45.0, 6.1)
for r in range(EX, LAST + 1):
    ex, i = r == EX, r - FIRST
    look, field = ("example", "example") if ex else ("plain", "input")
    put(read, f"A{r}", "示例" if ex else i + 1, look=look)
    put(read, f"B{r}", f"={at(S_STOCK, f'$B${EX if ex else FIRST + i // per}')}", look=look)
    for j, (col, fmt) in enumerate((("C", "0"), ("D", "0"), ("E", "0.00"), ("F", "0.00"), ("G", "0.0"), ("H", "0.00"), ("I", "0.00"), ("J", "0.0"), ("K", "0.0"))):
        put(read, f"{col}{r}", EX_READ[j] if ex else None, fmt, field)
    put(read, f"L{r}", None, look=field)
    put(read, f"M{r}", "看格式用，不计入结果" if ex else None, look=field, align=LEFT)
    need = f"COUNT(C{r}:E{r},G{r}:H{r},J{r})"
    put(
        read,
        f"N{r}",
        f'=IF(L{r}<>"","剔除："&L{r},IF({need}+COUNT(F{r},I{r})=0,"",IF(OR({need}<6,COUNT(F{r},I{r})=1),"缺数据",'
        f'IF(MIN(C{r}:J{r})<=0,"要查：有 0 或负数",IF(OR(H{r}<=E{r},AND(ISNUMBER(I{r}),I{r}<=F{r})),"要查：加盐后没升高，可能填反",'
        f'IF(OR(D{r}<0.85*C{r},D{r}>1.4*C{r}),"要查：总重和底汤重对不上",'
        f'IF(ROUND(ABS(J{r}-G{r}),2)>{K["TDIFF"]},"剔除：温差超过 1 °C",'
        f'IF(OR(H{r}<1.15*E{r},H{r}>4*E{r},I{r}<1.15*F{r},I{r}>4*F{r}),"可用，但读数少见，请核对","可用"))))))))',
        look=look,
        align=LEFT,
    )
    read.row_dimensions[r].height = 17
positive(read, f"C{FIRST}:K{LAST}")
why = DataValidation(type="list", formula1='"温差超过 1 °C,洒了或漏加,读数超出量程,读数一直不稳"', allow_blank=True, showErrorMessage=True, errorTitle="请检查", error="请从列表里选原因")
read.add_data_validation(why)
why.add(f"L{FIRST}:L{LAST}")
red, grey = fill("FBD5D0"), fill("E4E4E4")
for ws, col in ((read, "N"), (pack, "O")):
    area = f"{col}{FIRST}:{col}{LAST}"
    ws.conditional_formatting.add(area, FormulaRule(formula=[f'OR(LEFT({col}{FIRST},2)="要查",LEFT({col}{FIRST},1)="缺",LEN({col}{FIRST})>8)'], fill=red))
widths(read, [6, 9, 9, 11, 11, 11, 9, 11, 11, 9, 11, 17, 20, 30])
page(read, True, f"A1:N{LAST}")

# ------------------------------------------------------------------ calculation (nothing to fill)
cols, col = [], {}


def new(key, head, fmt="0.00000"):
    cols.append((key, head, fmt))
    col[key] = L(len(cols))


new("no", "份号", "0")
new("ok", "状态：1 可用\n2 剔除\n3 缺或要查", "0")
new("d", "加盐后原汤占几成")
new("e", "加的盐，mol/L")
new("rA", "A：后÷前")
new("rB", "B：后÷前")
for w in "AB":
    for i in range(1, 7):
        new(f"{w}{i}", f"{w} 两次\n第 {i} 步")
for w in "AB":
    new(f"k{w}", f"{w} 只读一次，按 A 的倍数换算")
    for i in range(1, 7):
        new(f"{w}s{i}", f"{w} 一次\n第 {i} 步")
new("rs", "未加盐底汤÷加盐前")
for i in range(1, 5):
    new(f"b{i}", f"三次：离子\n第 {i} 步")
    new(f"A3{i}", f"三次：盐\n第 {i} 步")
new("truth", "真值 %")
new("truth2", "真值（不算味精的钠）%")
METHODS = ("A", "B", "A3", "A1", "B1")
for k in METHODS:
    new("abs" + k, f"{k} 的偏差大小")
new("dev2", "A 对“不算味精的钠”")
new("abs2", "同左，大小")
for k, h in (("cx", "画图：真值"), ("cA", "画图：A"), ("cB", "画图：B")):
    new(k, h)

g = lambda c, b: f"(1-{K['CURVE']}*SQRT({c}+{b}+{K['OTHER']}))"
clip = lambda x, top=1: f"MAX(0,MIN({top},{x}))"


def one_round(prev, b, ratio, d, e):
    g0, g1 = g(prev, b), g(f"{d}*{prev}+{e}", b)
    return clip(f"(({K['A']}*{e}+{K['W']}*{b})*{g1}-{ratio}*{K['W']}*{b}*{g0})/({K['A']}*({ratio}*{g0}-{d}*{g1}))")


title(calc, "计算（不用填）", "把两次读数的比值换成盐：先猜一个数，再一步步修正，6 步后不再变化。空行保持空白。画图用的三列，没有数据时写 0，落在图外。", 12, 30)
for i, (_, head, _) in enumerate(cols, 1):
    put(calc, f"{L(i)}4", head, look="head")
calc.row_dimensions[4].height = 62
for r in range(EX, LAST + 1):
    ex, i = r == EX, r - FIRST
    look = "example" if ex else "plain"
    c = {k: f"${v}{r}" for k, v in col.items()}
    rd = lambda x: at(S_READ, f"${x}{r}")
    pk = lambda x: at(S_PACK, f"${x}{r}")
    sr = EX if ex else FIRST + i // per
    st = lambda x: at(S_STOCK, f"${x}${sr}")
    f = {}
    f["no"] = f"={rd('A')}"
    f["ok"] = f'=IF({rd("N")}="","",IF(LEFT({rd("N")},2)="剔除",2,IF(AND(LEFT({rd("N")},2)="可用",LEFT({pk("O")},1)="齐"),1,3)))'
    ok = f"{c['ok']}=1"
    f["d"] = f'=IF({ok},{rd("D")}/({rd("D")}+{pk("N")}),"")'
    f["e"] = f'=IF({ok},100*{pk("N")}/({rd("D")}+{pk("N")})/{K["PCT"]},"")'
    f["rA"] = f'=IF({ok},{rd("H")}/{rd("E")},"")'
    f["rB"] = f'=IF(AND({ok},ISNUMBER({rd("I")})),{rd("I")}/{rd("F")},"")'
    for w in "AB":
        for j in range(1, 7):
            prev = K["C0"] if j == 1 else c[f"{w}{j - 1}"]
            f[f"{w}{j}"] = f'=IF(ISNUMBER({c["r" + w]}),{one_round(prev, K["NAT"], c["r" + w], c["d"], c["e"])},"")'
        f["k" + w] = f'=IF(AND({ok},ISNUMBER({GAIN}),ISNUMBER({rd("H" if w == "A" else "I")})),{rd("H" if w == "A" else "I")}/{GAIN},"")'
        for j in range(1, 7):
            prev = K["C0"] if j == 1 else c[f"{w}s{j - 1}"]
            f[f"{w}s{j}"] = f'=IF(ISNUMBER({c["k" + w]}),{clip(f"({c['k' + w]}/{g(prev, K['NAT'])}-{K['W']}*{K['NAT']})/{K['A']}")},"")'
    f["rs"] = f'=IF(AND({ok},ISNUMBER({st("D")})),{st("D")}/{rd("E")},"")'
    dil = f"{rd('D')}/{rd('C')}"
    for j in range(1, 5):
        pc, pb = (c["A6"], K["NAT"]) if j == 1 else (c[f"A3{j - 1}"], c[f"b{j - 1}"])
        want = f"{c['rs']}*({K['A']}*{pc}+{K['W']}*{pb})*{g(pc, pb)}/({K['W']}*{dil}*{g(f'{pb}*{dil}', '0')})"
        f[f"b{j}"] = f'=IF(ISNUMBER({c["rs"]}),{clip(want, 0.5)},"")'
        f[f"A3{j}"] = f'=IF(ISNUMBER({c["rs"]}),{one_round(pc, c[f"b{j}"], c["rA"], c["d"], c["e"])},"")'
    end = f"({rd('D')}+{pk('N')})"
    f["truth"] = f'=IF({ok},100*({rd("C")}*{st("H")}/100+{pk("K")}+{pk("M")}*{SOY}+{pk("L")}*{K["MSG"]}+{pk("N")})/{end},"")'
    f["truth2"] = f'=IF({ok},{c["truth"]}-100*{pk("L")}*{K["MSG"]}/{end},"")'
    out = lambda x: at(S_RES, f"${x}{r}")
    for k, x in zip(METHODS, "FHJLN"):
        f["abs" + k] = f'=IF(ISNUMBER({out(x)}),ABS({out(x)}),"")'
    f["dev2"] = f'=IF(ISNUMBER({out("E")}),{out("E")}-{c["truth2"]},"")'
    f["abs2"] = f'=IF(ISNUMBER({c["dev2"]}),ABS({c["dev2"]}),"")'
    for k, x in (("cx", "D"), ("cA", "E"), ("cB", "G")):
        f[k] = f"=IF(ISNUMBER({out(x)}),{out(x)},0)"
    for k, _, fmt in cols:
        put(calc, f"{col[k]}{r}", f[k], fmt, look)
widths(calc, [7, 12] + [11] * (len(cols) - 2))
page(calc, True)
calc.page_setup.fitToWidth, calc.page_setup.fitToHeight = 3, 1

# ------------------------------------------------------------------ 5 results
title(res, "5 结果", "自动算出，不用填。盐都按“全部钠折成食盐”算，单位是占整份汤的 %。偏差 = 算出的减真值，单位是个百分点，超过线的显示红字。", 17, 30)
GROUPS = (("A", "D", "真值由称重得到"), ("E", "F", "A 两次读数"), ("G", "H", "B 两次读数"), ("I", "J", "A 三次读数"), ("K", "L", "A 只读一次"), ("M", "N", "B 只读一次"), ("O", "Q", "糖度计（可选）"))
for first, last, text in GROUPS:
    res.merge_cells(f"{first}3:{last}3")
    put(res, f"{first}3", text, look="head")
for i, h in enumerate(["份号", "底汤", "状态", "真值 %"] + ["算出 %", "偏差"] * 5 + ["当作糖 %", "实加糖 %", "偏差"], 1):
    put(res, f"{L(i)}4", h, look="head")
EST = dict(E="A6", G="B6", K="As6", M="Bs6")
for r in range(EX, LAST + 1):
    ex, i = r == EX, r - FIRST
    look = "example" if ex else "plain"
    c = {k: at(S_CALC, f"${v}{r}") for k, v in col.items()}
    sr = EX if ex else FIRST + i // per
    M, m, S = at(S_READ, f"$D{r}"), at(S_PACK, f"$N{r}"), at(S_READ, f"$C{r}")
    put(res, f"A{r}", "示例" if ex else i + 1, look=look)
    put(res, f"B{r}", f"={at(S_STOCK, f'$B${sr}')}", look=look)
    put(res, f"C{r}", f'=IF({c["ok"]}="","",INDEX({{"可用","剔除","缺数据或要查"}},{c["ok"]}))', look=look)
    put(res, f"D{r}", f"={c['truth']}", "0.00", look)
    for x in "EGKM":
        k = c[EST[x]]
        val = f"({c['d']}*{k}+{c['e']})" if x in "EG" else k
        put(res, f"{x}{r}", f'=IF(ISNUMBER({k}),{val}*{K["PCT"]},"")', "0.00", look)
    k = c["A34"]
    put(res, f"I{r}", f'=IF(ISNUMBER({k}),({c["d"]}*{k}+{c["e"]})*{K["PCT"]}+{K["OWN"]}*{S}/({M}+{m}),"")', "0.00", look)
    for x, y in zip("EGIKM", "FHJLN"):
        put(res, f"{y}{r}", f'=IF(AND(ISNUMBER({x}{r}),ISNUMBER($D{r})),{x}{r}-$D{r},"")', "+0.00;-0.00;0.00", look)
    bs, bp = at(S_STOCK, f"$E${sr}"), at(S_READ, f"$K{r}")
    share = f"{S}/({M}+{m})"
    put(res, f"O{r}", f'=IF(AND({c["ok"]}=1,ISNUMBER({bs}),ISNUMBER({bp})),{bp}-{bs}*{share}-{K["BRIX"]}*($D{r}-{at(S_STOCK, f"$H${sr}")}*{share}),"")', "0.0", look)
    put(res, f"P{r}", f'=IF(ISNUMBER(O{r}),100*{at(S_PACK, f"$F{r}")}/({M}+{m}),"")', "0.0", look)
    put(res, f"Q{r}", f'=IF(ISNUMBER(O{r}),O{r}-P{r},"")', "+0.0;-0.0;0.0", look)
    res.row_dimensions[r].height = 17
bad = Font(name=FACE, size=10, color="C00000", bold=True)
for x in "FHJLN":
    res.conditional_formatting.add(f"{x}{EX}:{x}{LAST}", FormulaRule(formula=[f"AND(ISNUMBER({x}{EX}),ABS({x}{EX})>$O$1)"], font=bad))
res.conditional_formatting.add(f"Q{EX}:Q{LAST}", FormulaRule(formula=[f"AND(ISNUMBER(Q{EX}),ABS(Q{EX})>$Q$1)"], font=bad))
for x, v, text in (("N", None, "盐的线"), ("O", "LIM", ""), ("P", None, "糖的线"), ("Q", "BRIXOK", "")):  # a rule may not look at another sheet, so the limits stand here
    put(res, f"{x}1", f"={K[v]}" if v else text, "0.00", "note")
widths(res, [6, 9, 13, 9] + [8.5] * 10 + [10, 10, 8.5])
page(res, True)
for r, k in enumerate(SAMPLES, 21):
    put(stock, f"E{r}", f"={at(S_RES, f'$D${FIRST + k - 1}')}", "0.00")

# ------------------------------------------------------------------ 6 verdict
title(judge, "6 判定", "规则事先定好，做完不改：30 份里，偏差超过 0.25 个百分点的算错。错 0–3 份通过；4–6 份不明确，再做 30 份，两批合计错 9 份以内通过；7 份以上推翻。", 9, 32)
area = lambda x: at(S_RES, f"${x}${FIRST}:${x}${LAST}")
carea = lambda k: at(S_CALC, f"${col[k]}${FIRST}:${col[k]}${LAST}")
for r, name in ((4, "加盐前后相比，能算出盐吗（探头 A）"), (5, "便宜的笔从不校准也行吗（笔 B）")):
    judge.merge_cells(f"A{r}:B{r}")
    judge.merge_cells(f"C{r}:I{r}")
    put(judge, f"A{r}", name, align=LEFT, bold=True)
    judge[f"B{r}"].border = BOX
    for x in "DEFGHI":
        judge[f"{x}{r}"].border = BOX
    judge.row_dimensions[r].height = 30
for i, (h, f) in enumerate((("可用的份数", f"=COUNTIF({carea('ok')},1)"), ("剔除的份数", f"=COUNTIF({carea('ok')},2)"), ("缺数据或\n要查的份数", f"=COUNTIF({carea('ok')},3)"), ("抽查对不上\n的份数", f'=COUNTIF({at(S_STOCK, "$G$21:$G$23")},"对不上")'))):
    put(judge, f"{'ACEG'[i]}7", h, look="head")
    put(judge, f"{'BDFH'[i]}7", f, "0")
judge.row_dimensions[7].height = 32
put(judge, "A8", "第 1 批 A 错几份", look="head")
put(judge, "B8", None, "0", "input")
put(judge, "C8", "第 1 批 B 错几份", look="head")
put(judge, "D8", None, "0", "input")
judge.merge_cells("E8:I8")
put(judge, "E8", "← 只有在做第 2 批 30 份时才填这两格，第 1 批空着", align=LEFT, look="note", box=False)
judge.row_dimensions[8].height = 32
put(judge, "A9", "读数少见、请再核对的份数", look="head")
put(judge, "B9", f'=COUNTIF({at(S_READ, f"$N${FIRST}:$N${LAST}")},"可用，但读数少见，请核对")', "0")
judge.row_dimensions[9].height = 20
HEADS = ("方法", "算出几份", "错几份\n（超过 0.25）", "九成份数的\n偏差不超过", "偏差的\n中间值", "超过 0.10\n的份数", "模拟预计\n九成偏差", "模拟预计\n中间值", "模拟预计\n错几份")
for i, h in enumerate(HEADS, 1):
    put(judge, f"{L(i)}10", h, look="head")
judge.row_dimensions[10].height = 34
E_ = SIM["errors"]
ROWS = [
    ("A 两次读数（用来判定）", area("F"), "absA", E_["A"]["sodium"]),
    ("B 两次读数，从不校准", area("H"), "absB", E_["B"]["sodium"]),
    ("A 三次读数（多读一次未加盐的底汤）", area("J"), "absA3", E_["A3"]["sodium"]),
    ("A 只读一次，用六杯盐水校准过", area("L"), "absA1", E_["A1"]["sodium"]),
    ("B 只读一次，从不校准", area("N"), "absB1", E_["B1"]["sodium"]),
    ("A 两次读数，对照“不算味精的钠”", carea("dev2"), "abs2", E_["A"]["salt"]),
]
for r, (name, dev, key, sim) in enumerate(ROWS, 11):
    size = carea(key)
    put(judge, f"A{r}", name, align=LEFT)
    put(judge, f"B{r}", f"=COUNT({dev})", "0")
    put(judge, f"C{r}", f'=IF(B{r}=0,"",COUNTIF({size},">"&{K["LIM"]}))', "0")
    put(judge, f"D{r}", f'=IF(B{r}=0,"",PERCENTILE({size},0.9))', "0.00")
    put(judge, f"E{r}", f'=IF(B{r}=0,"",MEDIAN({dev}))', "+0.00;-0.00;0.00")
    put(judge, f"F{r}", f'=IF(B{r}=0,"",COUNTIF({size},">"&{K["STRICT"]}))', "0")
    put(judge, f"G{r}", sim["p90"], "0.00", "note")
    put(judge, f"H{r}", sim["bias"], "+0.00;-0.00;0.00", "note")
    put(judge, f"I{r}", sim["miss"] * N, "0.0", "note")
    judge.row_dimensions[r].height = 30
judge.merge_cells("A17:I17")
put(judge, "A17", "模拟预计来自 design.json（6 种底汤、30 份、重复 4000 次）。模拟用的电导公式和这里的算法同出一源，所以预计值偏乐观。", align=LEFT, look="note", box=False)
judge.row_dimensions[17].height = 18


def conclusion(row, prev, yes, name, curve, repeat):
    miss, n = f"$C${row}", f"$B${row}"
    return (
        f'=IF($B$7+$F$7=0,"还没有数据",IF($F$7>0,"先处理 "&$F$7&" 份缺数据或要查的记录，再看结论",IF($H$7>0,"送检和称重对不上，先查原因，暂不下结论",'
        f'IF({n}=0,"没有{name} 的读数，这一条不判定",IF(OR({at(S_STD, curve)}="换一支",{at(S_STD, repeat)}="不合格"),"{name} 没通过盐水检查，结果不算，换一支重做",'
        f'IF({n}<{K["NMIN"]},"可用的只有 "&{n}&" 份，不到 "&{K["NMIN"]}&" 份，先补做",'
        f'IF({prev}<>"",IF({prev}+{miss}<={K["PASS60"]},"通过：两批合计错 "&({prev}+{miss})&" 份。{yes}","推翻：两批合计错 "&({prev}+{miss})&" 份"),'
        f'IF({miss}<={K["PASS"]},"通过：错 "&{miss}&" 份。{yes}",IF({miss}>={K["FAIL"]},"推翻：错 "&{miss}&" 份","不明确：错 "&{miss}&" 份，再做 30 份")))))))))'
    )


put(judge, "C4", conclusion(11, "$B$8", "在这 6 种底汤上成立", "探头 A", "$E$22", "$H$16"), align=LEFT, bold=True, size=12)
put(judge, "C5", conclusion(12, "$D$8", "便宜的笔不校准也能用", "笔 B", "$E$23", "$H$17"), align=LEFT, bold=True, size=12)
for word, color in (("通过", "D3F0DC"), ("推翻", "FBD5D0"), ("不明确", "FFE3B8")):
    judge.conditional_formatting.add("C4:I5", FormulaRule(formula=[f'LEFT($C4,{len(word)})="{word}"'], fill=fill(color)))
put(judge, "A19", "错的份集中在哪种底汤", align=RUN, bold=True, box=False)
for i, h in enumerate(("底汤", "A 算出\n几份", "A 错几份", "A 偏差的\n中间值"), 1):
    put(judge, f"{L(i)}20", h, look="head")
judge.row_dimensions[20].height = 32
for i in range(len(STOCKS)):
    r, a, b = 21 + i, FIRST + i * per, FIRST + (i + 1) * per - 1
    put(judge, f"A{r}", f"={at(S_STOCK, f'$B${FIRST + i}')}")
    put(judge, f"B{r}", f"=COUNT({at(S_RES, f'$F${a}:$F${b}')})", "0")
    put(judge, f"C{r}", f'=IF(B{r}=0,"",COUNTIF({at(S_CALC, f"${col["absA"]}${a}:${col["absA"]}${b}")},">"&{K["LIM"]}))', "0")
    put(judge, f"D{r}", f'=IF(B{r}=0,"",MEDIAN({at(S_RES, f"$F${a}:$F${b}")}))', "+0.00;-0.00;0.00")
judge.merge_cells("A27:D29")
put(judge, "A27", "错的份都在同一种底汤：多半是它天然含钾太多，看“A 三次读数”有没有变好。", align=LEFT, look="note", box=False)
put(judge, "A31", "糖度计（可选）：偏差超过 0.5 的份数", align=LEFT, bold=True)
put(judge, "B31", f'=IF(COUNT({area("Q")})=0,"",COUNTIF({area("Q")},">"&{K["BRIXOK"]})+COUNTIF({area("Q")},"<"&-{K["BRIXOK"]}))', "0")
put(judge, "C31", f'=IF(COUNT({area("Q")})=0,"","共 "&COUNT({area("Q")})&" 份")')
judge.row_dimensions[31].height = 32
positive(judge, "B8")
widths(judge, [38, 11, 14, 14, 15, 13, 14, 14, 14])

# the chart: salt found against true salt; the lines are exact, +0.25 and -0.25
lo, hi = 0.4, 2.4
base = LAST + 3
put(calc, f"A{base}", "画图用的三条线", align=RUN, bold=True, box=False)
for i, h in enumerate(("真值", "正好", "+0.25", "-0.25"), 1):
    put(calc, f"{L(i)}{base + 1}", h, look="head")
for r, x in ((base + 2, lo), (base + 3, hi)):
    put(calc, f"A{r}", x, "0.0")
    put(calc, f"B{r}", f"=A{r}", "0.00")
    put(calc, f"C{r}", f"=A{r}+{K['LIM']}", "0.00")
    put(calc, f"D{r}", f"=A{r}-{K['LIM']}", "0.00")
chart = ScatterChart()
chart.style, chart.scatterStyle = 2, "lineMarker"
chart.height, chart.width = 11.5, 13.2
chart.title = None
chart.roundedCorners = False


def series(x, y, name, color, marker=None, hollow=False, dash=None):
    s = Series(y, x, title=name)
    if marker:
        s.marker.symbol, s.marker.size = marker, 7
        s.marker.graphicalProperties = GraphicalProperties(noFill=True) if hollow else GraphicalProperties(solidFill=color)
        s.marker.graphicalProperties.line.solidFill = color
        s.graphicalProperties = GraphicalProperties()
        s.graphicalProperties.line.noFill = True
    else:
        s.marker.symbol = "none"
        s.graphicalProperties = GraphicalProperties()
        s.graphicalProperties.line.solidFill = color
        s.graphicalProperties.line.width = 12700
        if dash:
            s.graphicalProperties.line.dashStyle = dash
    s.smooth = False
    chart.series.append(s)


ref = lambda key: Reference(calc, min_col=[k for k, _, _ in cols].index(key) + 1, min_row=FIRST, max_row=LAST)
lines = lambda c: Reference(calc, min_col=c, min_row=base + 2, max_row=base + 3)
series(ref("cx"), ref("cA"), "A 两次读数", "257DE0", "circle")
series(ref("cx"), ref("cB"), "B 两次读数，从不校准", "F47230", "diamond", hollow=True)
series(lines(1), lines(2), "正好", "7F7F7F")
series(lines(1), lines(3), "偏差 ±0.25", "A6A6A6", dash="dash")
series(lines(1), lines(4), "偏差 −0.25", "A6A6A6", dash="dash")
for ax, text, a, b in ((chart.x_axis, "真值（称重），%", lo, hi), (chart.y_axis, "算出的盐，%", 0.2, 2.8)):
    ax.title, ax.delete, ax.number_format = text, False, "0.0"
    ax.title.overlay = False
    ax.scaling.min, ax.scaling.max, ax.majorUnit = a, b, 0.4
    ax.majorGridlines.spPr = GraphicalProperties()
    ax.majorGridlines.spPr.line.solidFill = "E6E6E6"
chart.legend.position, chart.legend.overlay = "b", False
chart.legend.legendEntry = [LegendEntry(idx=4, delete=True)]
judge.add_chart(chart, "E19")
page(judge, True, "A1:I42")

# ------------------------------------------------------------------ guide
title(intro, "实验 1 记录表：加一勺称过的盐，能不能算出一锅汤有多咸", "", 3, 6)
widths(intro, [20, 74, 30])
blocks = [
    ("先看这条", "答案就在“3 配样单”里。测量的人在 30 份全部读完之前不要打开这个文件，只用纸记录；读完后再由帮手把纸上的数抄进来。"),
    ("这份文件的状态", "表和预计值来自模拟，还没有人做过这个实验。"),
    ("填哪些格", "只填黄格。蓝字是你可以改的内容，灰格不用填，其余都由公式算出。每张表第 5 行的灰色斜体是示例，不计入结果。"),
    ("按什么顺序", "1 标准盐水 → 2 底汤 → 3 配样单 → 4 测量记录，然后看 5 结果和 6 判定。“计算”和“常数”不用动。"),
    ("怎么算出盐", "加盐前后各读一次电导，两次相除，探头本身准不准就约掉了；再由加进去的盐量反推整份汤的盐。"),
    ("盐按什么算", "按全部钠折成食盐，味精和酱油里的钠也算。电导跟着全部钠走：模拟里按这个算，偏差的中间值是 %+.2f；只算食盐、不算味精的钠，会偏高 %+.2f。" % (E_["A"]["sodium"]["bias"], E_["A"]["salt"]["bias"])),
    ("真值从哪来", "称重：底汤、盐、味精、酱油、加进去的盐都有重量，最后除以总重。底汤自带的盐和酱油的含盐用送检值；没送检就用酱油标签和 0.08% 的假设。"),
    ("什么时候剔除", "只有四种：两次读数温差超过 1 °C 又没重测；洒了或漏加；读数超出量程；读数一直不稳。必须在拆开配样单之前写好原因。"),
    ("怎么判定", "偏差超过 0.25 个百分点算错。30 份错 0–3 份通过，4–6 份不明确（再做 30 份），7 份以上推翻。可用的不到 27 份不下结论。"),
    ("第 2 批", "不明确时，用 build_record.py 生成第 2 批的新表（配样数字不同），把第 1 批错的份数填进“6 判定”第 8 行。"),
]
for r, (a, b) in enumerate(blocks, 4):
    intro.merge_cells(f"B{r}:C{r}")
    put(intro, f"A{r}", a, look="head", align=LEFT)
    put(intro, f"B{r}", b, align=LEFT, bold=r == 4)
    intro[f"C{r}"].border = BOX
    intro.row_dimensions[r].height = 34
r = 4 + len(blocks) + 1
put(intro, f"A{r}", "颜色", align=RUN, bold=True, box=False)
for i, (look, text) in enumerate((("input", "黄格：在这里填"), ("example", "灰色斜体：示例"), ("none", "灰格：不用填"), ("plain", "白格：公式，不要改")), r + 1):
    put(intro, f"A{i}", "12.3" if look != "none" else None, look=look)
    put(intro, f"B{i}", text, align=LEFT, box=False)
page(intro, True)

for ws in (pack, read, res, calc):
    ws.freeze_panes = f"C{FIRST - 1}"
for ws, color in ((std, "FFD966"), (stock, "FFD966"), (pack, "FFD966"), (read, "FFD966"), (res, "9FC5F0"), (judge, "9FC5F0"), (calc, "BFBFBF"), (const, "BFBFBF")):
    ws.sheet_properties.tabColor = color
wb.properties.creator, wb.properties.title = "RealWorldClaw", "实验 1 记录表"
wb.save(OUT)
print("wrote %s ; batch %d ; finished portions for the laboratory: %s ; packs %s" % (OUT, BATCH, SAMPLES, {k: "%g-%g g" % (v[v > 0].min(), v.max()) for k, v in targets.items()}))
