"""C1 尝味胶囊布局图：python3 draw_capsule.py 生成 capsule_zh.svg（一页 A4 横向，单位 mm）。"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from sketchlib import BLUE, BLUE0, GRY, INK, LINE, ORG, ORG0, SOFT, circ, dim, line, out, page, rect, text  # noqa: E402

RED, RED0, GRN, GRN0 = "#b03030", "#fbe3e3", "#2c7a4b", "#e4f4ea"
Z, X0, Y0 = 4.0, 46, 41                             # 放大 4 倍；y = 5 是手柄和功能区的分界，y = 35 是吸嘴尖


def px(x):
    return X0 + Z * x


def py(y):
    return Y0 + Z * y


def cell(x, y, w, h, s, fill, st, size=2.6):
    rect(px(x), py(y), Z * w, Z * h, fill, st, .3, .8)
    n = len(s.split("\n"))
    text(px(x + w / 2), py(y + h / 2) + 1 - (n - 1) * size * .62, s, size, INK, "middle", lh=1.25)


def well(x, y, s, fill, st):
    circ(px(x), py(y), Z * 1.65, fill, st, .35)
    text(px(x), py(y) + 1, s, 2.7, INK, "middle")


def note(x, y, tx, ty, s, a="start"):
    line((x, y), (tx, ty), st=SOFT, sw=.2)
    circ(x, y, .5, SOFT, SOFT, 0)
    text(tx + (1 if a == "start" else -1), ty + 1, s, 2.8, INK, a)


page("C1 尝味胶囊：布局、叠层、动作次序", 1, 1, "RWC-C1 草图 0.1")

# ------------------------------------------------ 左：俯视布局 4:1
text(px(13), 25, "俯视布局 4:1（左边测水里的，右边测油里的）", 3.1, SOFT, "middle", True)
body = [(0, -2.4), (6.5, -3.1), (13, -2.1), (19.5, -3.1), (26, -2.4), (26, 29), (25, 30), (21.5, 30), (18.5, 35), (14, 35), (11, 30), (1, 30), (0, 29)]
line(*[(px(x), py(y)) for x, y in body], sw=.5, close=True, fill="white")
line((px(0), py(5)), (px(26), py(5)), st=ORG, sw=.35, dash="1.2 .8")
line((px(13.3), py(5.3)), (px(25.5), py(5.3)), (px(25.5), py(29.2)), (px(17.6), py(29.2)), (px(17.6), py(18)), (px(13.3), py(18)),
     st=RED0, sw=0, close=True, fill=RED0)
rect(px(15.9), py(29.6), Z * .7, Z * 5.4, BLUE0, BLUE, .25)
for r in range(2):
    for k in range(15):
        rect(px(1.3 + 1.6 * k), py(.5 + 2.2 * r), Z * 1.0, Z * 1.7, "#e8c25a", sw=.15)
for cx, r, fill, st, s in ((6.8, 4.2, BLUE0, BLUE, "水泡\n120 µL\n稀释液兼标准液"), (19.4, 3.3, "white", RED, "酒精泡\n60 µL")):
    circ(px(cx), py(11.6), Z * (r + 1.9), "none", LINE, .2)
    circ(px(cx), py(11.6), Z * r, fill, st, .5)
    n = len(s.split("\n"))
    text(px(cx), py(11.6) + 1 - (n - 1) * 2.1, s, 2.9, INK, "middle")
line((px(3.9), py(5.7)), (px(9.7), py(5.7)), (px(9.7), py(17.5)), (px(3.9), py(17.5)), st=BLUE, sw=.35, dash="1.2 .8", close=True)
line((px(16.6), py(8.2)), (px(21.8), py(8.2)), (px(21.8), py(15)), (px(16.6), py(15)), st=RED, sw=.35, dash="1.2 .8", close=True)
cell(11.3, 7.5, 1.7, 8.2, "计\n量\n段\n3.5\nµL", BLUE0, BLUE, 2.5)
for k in range(8):
    cell(.7 + 2.08 * k, 18.3, 1.85, 3.7, f"E{k}", GRN0 if k < 4 else ORG0, GRN if k < 4 else ORG)
for k in range(5):
    well(2.45 + 3.35 * k, 24.05, f"O{k + 1}", GRY if k == 4 else GRN0, GRN)
cell(.7, 26.3, 9.2, 3, "原汤室 W（上面盖滤膜）", BLUE0, BLUE)
cell(10.3, 26.3, 5.0, 3, "孪生室 S", GRY, SOFT)
cell(17.9, 26.6, 7.4, 2.3, "原汤，不滤油", "white", RED)
cell(21.9, 18.3, 3.3, 4.8, "H1\n辣", "white", RED)
well(19.75, 20.6, "H2", "white", RED)
dim(px(0), py(37.4), px(26), py(37.4), "26", 1)
dim(px(-1.2), py(5), px(-1.2), py(35), "30")
note(px(4.6), py(6.6), 38, 64, "混合室 X\n70 µL，在\n泡的背面", "end")
note(px(1.2), py(21.3), 38, 104, "8 个电极室\n每室 1.7 µL", "end")
note(px(1.3), py(24.6), 38, 135, "5 个光学室\n光程 1 mm\n（O1 0.25）", "end")
note(px(1.5), py(28.4), 38, 155, "钠、钾、pH\n电导、滴定", "end")
note(px(24.2), py(-.8), 153, 36, "手柄，继续向上\n27 mm，印批次码")
note(px(24.6), py(3.4), 153, 51, "30 个触点\n（2 排 × 15）\n在手柄根部")
note(px(16.25), py(30.2), 153, 161, "夹断点：吸完\n先把这里压死")
note(px(16.25), py(34.4), 153, 177, "吸嘴 5 mm，内有\n0.1 mm 筛网，只\n碰小杯里的汤")

# ------------------------------------------------ 右上：外形
u = 184
text(u, 25, "外形 1:1（62 × 26 × 6 mm，防误吞）", 3.6, b=True)
line((u + 1, 29), (u + 57, 29), (u + 57, 32.5), (u + 62, 38.8), (u + 62, 43.2), (u + 57, 50.5), (u + 57, 55), (u + 1, 55), (u, 54), (u, 30),
     sw=.5, close=True, fill="white")
rect(u + 27.2, 30.2, 4.3, 23.6, "#e8c25a", sw=.2)
line((u + 32, 29), (u + 32, 55), st=ORG, sw=.35, dash="1.2 .8")
circ(u + 38.6, 48.2, 4.2, BLUE0, BLUE, .3)
circ(u + 38.6, 35.6, 3.3, "white", RED, .3)
rect(u + 45.5, 30, 10.5, 24, GRN0, GRN, .2, .6)
rect(u + 4, 35, 14, 14, GRY, SOFT, .2)
text(u + 11, 43, "批次码", 2.7, SOFT, "middle")
dim(u, 58.5, u + 32, 58.5, "手柄 32（干）", -3.2)
dim(u + 32, 58.5, u + 62, 58.5, "功能区 30（湿）", -3.2)
text(u + 66, 32, "手柄和主体一次注塑，\n中空加筋。基板的聚酯膜\n一直铺到末端：塑料就算\n裂了，碎块也连在膜上。", 2.6, SOFT)

# ------------------------------------------------ 右中：叠层
v = 44                                              # 叠层图整体下移
text(u, 27 + v, "叠层（示意，不按比例；总厚 6 mm）", 3.6, b=True)
line((u + 6, 47 + v), (u + 9, 37 + v), (u + 17, 34 + v), (u + 25, 37 + v), (u + 28, 47 + v), st=SOFT, sw=.6, fill=BLUE0)
rect(u, 47 + v, 62, 13, "#fafafa", INK, .35)
rect(u + 5, 53 + v, 25, 7, BLUE0, BLUE, .3)
rect(u + 42, 53 + v, 9, 11, GRN0, GRN, .3)
rect(u, 60 + v, 62, 4, ORG0, ORG, .3)
rect(u + 5, 60 + v, 25, 4, BLUE0, BLUE, .3)
rect(u + 42, 60 + v, 9, 4, GRN0, GRN0, 0)
rect(u, 64 + v, 62, 4, GRY, INK, .35)
for k in range(4):
    rect(u + 8 + 5 * k, 63 + v, 3, 1, INK, sw=0)
circ(u + 46.5, 72 + v, 2, "white", ORG, .4)
line((u + 46.5, 70 + v), (u + 46.5, 42 + v), st=ORG, sw=.4, arrow="e", dash="1.2 .8")
text(u + 43.5, 73 + v, "LED（机身里）", 2.7, ORG, "end")
text(u + 49, 42.5 + v, "光电二极管（机身里）", 2.7, ORG)
for y, s in ((40, "液泡 3.7 mm"), (53, "透明塑料主体 1.8 mm\n注塑，光学室、混合室在背面"), (61, "双面胶两层，共 0.25 mm\n模切出流道"), (69, "聚酯基板 0.25 mm\n印电极、点干试剂")):
    if y == 40:
        text(u + 17, 43 + v, s, 2.4, INK, "middle")
    else:
        line((u + 62, v + (y if y != 69 else 66)), (u + 65, y + v), st=SOFT, sw=.2)
        text(u + 66, y + v + 1, s, 2.6)
text(u, 81 + v, "光照的地方基板留透明窗；紫外窗改成开孔，贴薄的透紫外膜。", 2.8, SOFT)

# ------------------------------------------------ 右下：次序
text(u, 134, "动作次序（约 3 分钟，设计目标）", 3.6, b=True)
steps = [("1 插入", "预热到 37 °C；空读一遍：漏电、黑白点", "white"),
         ("2 吸", "在底座小杯里蘸 3 秒，量吸满的时间", BLUE0),
         ("3 提起、夹断", "离开汤，机身往里抽一下，再压死吸嘴", ORG0),
         ("4 读原汤", "钠、钾、pH、电导；电量滴定", "white"),
         ("5 压水泡", "先读稀释液（标准点），再把 3.5 µL 原汤推进混合室", BLUE0),
         ("6 混、核对", "来回推；两处电导相比，得到真实倍数", "white"),
         ("7 压酒精泡", "4 µL 原汤连油带水，用 36 µL 酒精提取", RED0),
         ("8 反应、读", "推进各室，约 2 分钟；扣空白、比加标室", GRN0),
         ("9 弃", "整颗连同小杯里的汤一起扔掉", GRY)]
for k, (a, b, fill) in enumerate(steps):
    y = 137 + 6.7 * k
    rect(u, y, 25, 5.4, fill, sw=.3, r=1)
    text(u + 12.5, y + 3.8, a, 2.8, a="middle", b=True)
    text(u + 28, y + 3.8, b, 2.8)
    if k < len(steps) - 1:
        line((u + 12.5, y + 5.4), (u + 12.5, y + 6.7), st=SOFT, sw=.3)
line((u - 3, 137 + 6.7 * 3 - .65), (u + 101, 137 + 6.7 * 3 - .65), st=ORG, sw=.4, dash="1.2 .8")
text(u + 101, 137 + 6.7 * 3 + 3.2, "线以下才有液体碰到试剂", 2.7, ORG, "end")
out.append("</svg>")
with open(os.path.join(HERE, "capsule_zh.svg"), "w", encoding="utf-8") as f:
    f.write(out[0].replace("<svg ", '<svg font-family="Noto Sans CJK SC,Noto Sans SC,sans-serif" ', 1) + "\n".join(["", *out[1:]]))
