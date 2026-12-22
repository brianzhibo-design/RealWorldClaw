"""味觉模块 TS1 草图：python3 draw.py 生成 sketch_zh.html（三页 A4 横向，单位 mm，页 1 主视图和侧视图打印出来是 1:1）。"""
import os

W, H = 297, 210
INK, SOFT, BLUE, BLUE0, ORG, ORG0, GRY, LINE = "#191919", "#666666", "#1f6fc4", "#e6f1fe", "#c8541a", "#fde8da", "#f1f1f1", "#9a9a9a"
out = []


def rect(x, y, w, h, fill="white", st=INK, sw=.35, r=0, dash=""):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{st}" stroke-width="{sw}"{d}/>')


def circ(x, y, r, fill="white", st=INK, sw=.3):
    out.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{st}" stroke-width="{sw}"/>')


def line(*p, st=INK, sw=.3, dash="", arrow="", close=False, fill="none"):
    pts = " ".join(f"{a},{b}" for a, b in p)
    d = f' stroke-dasharray="{dash}"' if dash else ""
    m = (' marker-end="url(#a)"' if "e" in arrow else "") + (' marker-start="url(#a)"' if "s" in arrow else "")
    out.append(f'<{"polygon" if close else "polyline"} points="{pts}" fill="{fill}" stroke="{st}" stroke-width="{sw}"{d}{m}/>')


def text(x, y, s, size=3.1, fill=INK, a="start", b=False, lh=1.45):
    weight = ' font-weight="700"' if b else ""
    for k, t in enumerate(s.split("\n")):
        out.append(f'<text x="{x}" y="{y + k * size * lh:.2f}" font-size="{size}" fill="{fill}" text-anchor="{a}"'
                   f'{weight}>{t}</text>')


def dim(x1, y1, x2, y2, s, off=1.2):
    """尺寸线：水平或竖直。"""
    line((x1, y1), (x2, y2), st=SOFT, sw=.2, arrow="se")
    if y1 == y2:
        text((x1 + x2) / 2, y1 - off, s, 2.8, SOFT, "middle")
    else:
        text(x1 - off, (y1 + y2) / 2 + 1, s, 2.8, SOFT, "end")


def call(x, y, tx, ty, s, a="start"):
    line((x, y), (tx, ty), st=SOFT, sw=.2)
    circ(x, y, .45, SOFT, SOFT, 0)
    text(tx + (1 if a == "start" else -1), ty + 1, s, 2.9, INK, a)


def box(x, y, w, h, title, sub="", fill="white", dash=""):
    rect(x, y, w, h, fill, r=1.2, dash=dash)
    n = len(sub.split("\n")) if sub else 0
    y0 = y + h / 2 - n * 2.05 + 1.1
    text(x + w / 2, y0, title, 3.3, INK, "middle", True)
    if sub:
        text(x + w / 2, y0 + 4.4, sub, 2.8, SOFT, "middle")


def page(title, n):
    if out:
        out.append("</svg>")
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}">'
               f'<defs><marker id="a" viewBox="0 0 6 6" refX="5.6" refY="3" markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse">'
               f'<path d="M0,0.8 L6,3 L0,5.2 z" fill="{SOFT}"/></marker></defs>')
    text(12, 14, title, 5.6, b=True)
    text(285, 14, f"RWC-TS1 草图 0.1 · 第 {n} 页，共 3 页", 2.9, SOFT, "end")
    line((12, 18), (285, 18), st=LINE, sw=.25)
    text(12, 204, "概念草图：没有打样，没有实测，不能照此生产。橙色 = 要等实测才能定。", 2.9, ORG)


# ============================================================ 第 1 页 外形
page("味觉模块 TS1：外形", 1)
bx, by = 48, 30                                   # 主视图，机身 20×40
text(bx + 10, 23.5, "主视图 1:1", 3.1, SOFT, "middle", True)


def probe(cx, y0, colour=True):
    rect(cx - 6, y0, 12, 12, GRY, r=.8)           # 防水插头
    for k in range(5):
        line((cx - 4 + 2 * k, y0 + 2), (cx - 4 + 2 * k, y0 + 10), st=LINE, sw=.25)
    rect(cx - 3, y0 + 12, 6, 82, "#fafafa")       # 杆
    y = y0 + 94
    rect(cx - 4, y, 8, 26, "white", r=1.2)        # 探头头部
    for k in range(4):
        rect(cx - 4, y + 7 + 4 * k, 8, 2, BLUE if k in (0, 3) else INK, sw=0)


rect(bx, by, 20, 40, "white", r=2)
rect(bx + 3.5, by + 5, 13, 20, ORG0, ORG, .3, 1, "1.2 .8")     # 可选试片
circ(bx + 10, by + 10, 2.6, "white", ORG)
text(bx + 10, by + 20, "试片", 2.7, ORG, "middle")
circ(bx + 10, by + 32, 1.1, BLUE, BLUE)
probe(bx + 10, by + 40)
dim(bx, by - 1.5, bx + 20, by - 1.5, "20", .8)
dim(bx - 5, by, bx - 5, by + 40, "40")
dim(bx - 5, by + 40, bx - 5, by + 160, "120")
line((bx - 7, by + 160), (bx + 6, by + 160), st=SOFT, sw=.15)
text(bx - 6.2, by + 105, "长度待实测", 2.6, ORG, "end")
line((14, by + 134 - 5), (40, by + 129), st=SOFT, sw=.2, dash="1 1")
line((bx + 16, by + 129), (bx + 88, by + 129), st=SOFT, sw=.2, dash="1 1")
text(14, by + 128, "液面最低线", 2.7, SOFT)

sx = 104                                           # 侧视图，机身厚 22，接口在右
text(sx + 11, 23.5, "侧视图 1:1", 3.1, SOFT, "middle", True)
rect(sx, by, 22, 40, "white", r=2)
rect(sx + 20.4, by + 10, 1.6, 20, BLUE0, BLUE, .3)
rect(sx - 1, by + 5, 1.6, 20, ORG0, ORG, .3, .3, "1.2 .8")
rect(sx + 5, by + 4, 1.6, 32, GRY, LINE, .25)
rect(sx + 13.5, by + 4, 1.6, 32, GRY, LINE, .25)
probe(sx + 11, by + 40)
dim(sx, by - 1.5, sx + 22, by - 1.5, "22", .8)
call(sx + 21.2, by + 15, 133, 38, "接口焊盘板 20×20，8 触点磁吸")
call(sx + 14.3, by + 33, 133, 58, "两块小电路板\n（位置示意）")
call(sx + 15, by + 46, 133, 77, "6 芯防水插头 Φ12：探头可拔下清洗\n或更换")
call(sx + 13, by + 80, 133, 108, "Φ6 316L 不锈钢杆，不接电路\n机身离热汤面约 90 mm")
call(sx + 14, by + 149, 133, 172, "四个环形电极 + 测温点\n（右侧放大图）")
call(bx + 14, by + 8, 80, 44, "可选\n试片槽")
call(bx + 11, by + 32, 80, 62, "状态灯")

# 放大图 4:1：头部 Φ8 × 26
tx, ty, z = 214, 32, 4
text(tx + 16, 23.5, "探头头部 4:1", 3.1, SOFT, "middle", True)
rect(tx + 4, ty - 4, 24, 4, "#fafafa", sw=.35)
rect(tx, ty, 32, 104, "white", r=4)
names = ["I+ 加电流", "V+ 测电压", "V− 测电压", "I− 收电流"]
for k in range(4):
    y = ty + (7 + 4 * k) * z
    rect(tx, y, 32, 8, BLUE if k in (0, 3) else INK, sw=0)
    call(tx + 30, y + 4, 253, y + 4, names[k])
circ(tx + 16, ty + 96, 2.4, ORG0, ORG)
call(tx + 16, ty + 96, 253, ty + 96, "NTC 测温点")
call(tx + 28, ty + 12, 253, ty + 12, "绝缘基体（如 PEEK）")
dim(tx - 4, ty + 28, tx - 4, ty + 36, "2")
dim(tx - 4, ty + 36, tx - 4, ty + 44, "2")
dim(tx - 12, ty, tx - 12, ty + 104, "26")
dim(tx, ty + 109, tx + 32, ty + 109, "Φ8", -3.6)
text(190, 156, "为什么是四个环", 3.4, b=True)
text(190, 161.5, "汤越咸、越烫，电阻越小：1 % 盐水约 57 Ω（25 °C），热汤更低。\n"
     "只用两个电极，表面油膜和气泡的电阻会混进读数。外面两环加电流，\n里面两环只测电压，这部分影响就小得多。\n57 Ω 是按电极常数 1 cm⁻¹ 估算的，实际常数要用标准盐水标定。", 2.9)
text(190, 184, "电极材料、环宽、杆长都要用实验 1 的结果来定。", 2.9, ORG)

# ============================================================ 第 2 页 接口
page("味觉模块 TS1：接口", 2)
ox, oy, z = 34, 64, 3.1
text(ox + 31, 27, "机身背面，正对焊盘看（约 3:1）", 3.4, INK, "middle", True)
rect(ox, oy - 10 * z, 20 * z, 40 * z, "#fbfbfb", LINE, .3, 5)
rect(ox, oy, 20 * z, 20 * z, "#f3f8f3", INK, .4)


def P(x, y):
    return ox + x * z, oy + y * z


for y, n in ((3.8, "S"), (16.2, "N")):
    circ(*P(10, y), 3 * z, GRY)
    text(*[a + b for a, b in zip(P(10, y), (0, 1.6))], n, 4.6, SOFT, "middle", True)
circ(*P(17, 10), 1.075 * z)
rect(ox + (3 - 1.95) * z, oy + (10 - 1.65) * z, 3.9 * z, 3.3 * z, "white", r=1.65 * z)
for x, y in ((16.5, 3.5), (3.5, 16.5)):
    circ(*P(x, y), 1.6 * z)
    text(P(x, y)[0], P(x, y)[1] + 1, "M3", 2.7, SOFT, "middle")
pads = [(13.81, 8.73, "1"), (11.27, 8.73, "2"), (8.73, 8.73, "3"), (6.19, 8.73, "4"),
        (13.81, 11.27, "5"), (11.27, 11.27, "6"), (8.73, 11.27, "7"), (6.19, 11.27, "8")]
for x, y, n in pads:
    circ(*P(x, y), (.5 if n == "2" else .8) * z, "#e8c25a")
    text(P(x, y)[0], P(x, y)[1] + .9, n, 2.4, INK, "middle", True)
call(*P(10, 1.5), ox + 66, oy - 10, "两块磁铁 Φ6×4\n极性相反，\n装反会弹开")
call(*P(17.3, 10), ox + 66, oy + 36, "定位孔")
text(ox + 31, oy + 97.5, "触点和孔位照 RWC 模块标准 v2.0 草案第 2 节", 2.8, SOFT, "middle")

rows = [("脚", "名称", "味觉模块怎么用"), ("1", "VBUS", "5 V 供电；设计目标不超过 60 mA"), ("2", "DET", "模块里接地，告诉核心“插到位了”"),
        ("3、4", "SDA、SCL", "I²C：读结果、下命令"), ("5", "GND", "地"), ("6", "AUX1", "数据就绪信号（可不用）"), ("7", "AUX2", "不用，悬空"),
        ("8", "ID", "识别芯片：告诉核心“我是味觉模块”")]
x0, y0 = 142, 27
text(x0, y0, "八个触点", 3.4, b=True)
for k, r in enumerate(rows):
    y = y0 + 7 + 6.2 * k
    if k == 0:
        rect(x0, y - 4.2, 143, 6.2, GRY, sw=0)
    for dx, s in zip((2, 18, 45), r):
        text(x0 + dx, y, s, 3, b=k == 0)
    line((x0, y + 2), (x0 + 143, y + 2), st="#dddddd", sw=.2)
text(x0, 92, "怎么用：先台面，后上手", 3.4, b=True)
# 台面用法
rect(x0, 97, 68, 66, "white", LINE, .3, 2)
text(x0 + 3, 102.5, "A. 台面版（先做）", 3.1, b=True)
rect(x0 + 5, 112, 20, 13, GRY, r=1)
text(x0 + 15, 119.5, "核心板", 2.8, a="middle")
line((x0 + 25, 118), (x0 + 34, 118), (x0 + 37, 113), (x0 + 43, 113), st=BLUE, sw=.7)
text(x0 + 5, 131, "延长线\n不超过 0.6 m", 2.6, SOFT)
rect(x0 + 43, 108, 6, 12, "white")
rect(x0 + 45, 120, 2, 24, "#fafafa")
line((x0 + 34, 132), (x0 + 34, 152), (x0 + 60, 152), (x0 + 60, 132), sw=.5)
rect(x0 + 34.4, 138, 25.2, 13.6, BLUE0, BLUE0, 0)
rect(x0 + 45, 138, 2, 9, "#fafafa")
rect(x0 + 44.6, 143, 2.8, 5, INK, sw=0)
text(x0 + 3, 159, "人拿着或夹在支架上，伸进小碗", 2.7, SOFT)
# 手腕用法
xx = x0 + 75
rect(xx, 97, 68, 66, "white", LINE, .3, 2, "1.5 1")
text(xx + 3, 102.5, "B. 手腕版（以后）", 3.1, b=True)
box(xx + 5, 109, 27, 13, "手腕口", "15 触点", GRY)
line((xx + 32, 115.5), (xx + 38, 115.5), arrow="e")
box(xx + 38, 109, 26, 13, "转接座", "要新画", ORG0)
line((xx + 51, 122), (xx + 51, 128), arrow="e")
box(xx + 38, 128, 26, 11, "TS1")
text(xx + 3, 146, "H1A 的手腕口是另一种接口，要加转接座：\n只取其中的 5 V、地、I²C、ID，不用 12 V。\n手臂现在够不到灶台，所以放到后面。", 2.7, SOFT)
text(12, 176, "接入前，RWC 这边还要补：", 3.4, b=True)
text(12, 182, "1. 模块标准的单位表里没有 mS/cm（电导率），要加进去。\n2. 还没有这个模块的清单、身份编号和固件。\n"
     "3. H1A 的核心板没有这种 8 触点口，台面版要配 v2.0 标准的核心板，现在也只有草案。", 3)

# ============================================================ 第 3 页 电路
page("味觉模块 TS1：电路框图", 3)
rect(56, 26, 170, 97, "#fcfcfc", LINE, .3, 2, "1.5 1")
text(59, 31.5, "机身里", 3, SOFT)
box(12, 36, 32, 78, "8 触点接口", "5 V、地\nSDA、SCL\nDET、ID\nAUX1", BLUE0)
box(62, 36, 34, 15, "防倒灌 + 稳压", "5 V → 3.3 V")
box(62, 60, 34, 15, "识别芯片", "DS28E07P+")
box(62, 88, 34, 24, "单片机", "STM32G0 系列\n算咸度、查故障\n带看门狗")
box(116, 88, 38, 24, "测量芯片", "AD5941 一类\n交流激励和测阻抗\n试片电压和电流")
box(176, 82, 42, 16, "隔直电容 + 保护", "不让直流流进汤里")
box(176, 104, 42, 14, "高阻放大器", "试片电压用", ORG0, "1.2 .8")
box(243, 72, 42, 36, "可拔探头", "I+、V+、V−、I−\nNTC 测温 2 芯\n共 6 芯", BLUE0)
box(243, 113, 42, 14, "试片（可选）", "8 触点，一次性", ORG0, "1.2 .8")
line((44, 43.5), (62, 43.5), arrow="e")
text(53, 42, "5 V", 2.7, SOFT, "middle")
line((44, 67.5), (62, 67.5), arrow="se")
text(53, 66, "ID", 2.7, SOFT, "middle")
line((44, 100), (62, 100), arrow="se")
text(50, 98.5, "I²C", 2.7, SOFT, "middle")
line((96, 43.5), (135, 43.5), (135, 88), arrow="e")
line((104, 43.5), (104, 81), (79, 81), (79, 88), arrow="e")
text(137, 60, "3.3 V", 2.7, SOFT)
line((96, 100), (116, 100), arrow="se")
text(106, 98.5, "SPI", 2.7, SOFT, "middle")
line((154, 92), (176, 90), arrow="se")
line((176, 111), (154, 106), arrow="e", dash="1.2 .8", st=ORG)
line((218, 90), (243, 90), arrow="se")
text(230.5, 88, "4 芯", 2.7, SOFT, "middle")
line((243, 78), (160, 78), (150, 88), arrow="e")
text(200, 76.5, "NTC 2 芯", 2.7, SOFT, "middle")
line((243, 120), (230, 120), (230, 111), (218, 111), arrow="e", dash="1.2 .8", st=ORG)

text(12, 134, "测一次咸淡", 3.4, b=True)
steps = ["探头伸进汤里", "等温度和\n读数稳定", "读第一次\nκ₀ 和温度", "加称过的盐 Δ\n搅匀", "读第二次\nκ₁ 和温度", "由 κ₁/κ₀\n反推原来多咸"]
for k, s in enumerate(steps):
    x = 12 + 46.4 * k
    rect(x, 138, 41, 15, BLUE0 if k in (2, 4) else "white", r=1.2)
    text(x + 20.5, 145 if "\n" in s else 147, s, 3, a="middle")
    if k < 5:
        line((x + 41, 145.5), (x + 46.4, 145.5), arrow="e")
text(12, 162, "模块上报", 3.4, b=True)
text(12, 168, "电导率（mS/cm）、汤温（°C）、原来的含盐量（%）、读数是否稳定、\n探头故障：没浸没、断线、加盐后读数没按预期上升。\n"
     "“加了多少盐”由机器人的秤告诉模块。", 3)
text(152, 162, "最没把握的地方", 3.4, b=True)
text(152, 168, "1. 电磁炉和金属锅会干扰读数：可能要在关火的瞬间测，或把样品舀出来测。\n2. 热探头的油膜怎么洗干净，多久要重新标定。\n"
     "3. 芯片型号是候选，还没按数据手册核对引脚、量程和功耗。\n4. 60 mA 是设计目标，不是测出来的。\n5. 试片的电极材料和保质期都没有定，槽位先留着。", 3, ORG)
out.append("</svg>")

html = ('<!doctype html><html lang="zh"><meta charset="utf-8"><title>RWC-TS1 味觉模块草图</title><style>@page{size:297mm 210mm;margin:0}'
        'body{margin:0;background:#fff}svg{display:block;page-break-after:always;font-family:"Noto Sans CJK SC","Noto Sans SC",sans-serif}'
        "svg:last-child{page-break-after:auto}</style>" + "\n".join(out) + "</html>")
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sketch_zh.html"), "w", encoding="utf-8") as f:
    f.write(html)
