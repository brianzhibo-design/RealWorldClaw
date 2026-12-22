"""产品版图册：python3 draw_product.py 生成 product_zh.html（A4 横向，单位 mm）。"""
import os
import re

import sketchlib
from sketchlib import BLUE, BLUE0, GRY, INK, ORG, ORG0, SOFT, box, circ, dim, line, page, rect, save, text

HERE = os.path.dirname(os.path.abspath(__file__))
TAG = "RWC 嗅觉味觉模块 产品版 0.1"
N = 9
GRN, GRN0, RED, RED0 = "#2c7a4b", "#e4f4ea", "#b03030", "#fbe3e3"
FOOT = "设计稿：没有造过，没有测过。橙色 = 自研件或要靠实测才能定的内容。"


def head(title, n):
    page(title, n, N, TAG)
    sketchlib.out[-1] = ""                      # 换掉概念草图的页脚
    text(12, 204, FOOT, 2.9, ORG)


def table(x, y, cols, rows, rh, size=2.8, lh=1.4):
    width = sum(cols)
    rect(x, y, width, 6.5, GRY, sw=0)
    for i, r in enumerate(rows):
        yy = y if i == 0 else y + 6.5 + rh * (i - 1)
        xx = x + 1.5
        for c, w in zip(r, cols):
            text(xx, yy + 4.6, c, size, b=i == 0 or xx == x + 1.5, lh=lh)
            xx += w
        if i:
            line((x, yy + rh), (x + width, yy + rh), st="#dddddd", sw=.2)
    return y + 6.5 + rh * (len(rows) - 1)


def flow(steps, y, h=16, hot=(), gap=5.4, x0=12, width=273, size=2.9):
    w = (width - gap * (len(steps) - 1)) / len(steps)
    for k, s in enumerate(steps):
        x = x0 + (w + gap) * k
        rect(x, y, w, h, BLUE0 if k in hot else "white", r=1.2)
        n = len(s.split("\n"))
        text(x + w / 2, y + h / 2 + 1.1 - (n - 1) * 2.1, s, size, a="middle")
        if k < len(steps) - 1:
            line((x + w, y + h / 2), (x + w + gap, y + h / 2), arrow="e")


def overview(n):
    head("总览：湿的部分全部能换，机身永远是干的", n)
    text(12, 27, "厨房里最先坏的是沾了汤和油的地方。所以机身里没有水路：碰到食物的三个件都能拔下来，洗或者换。", 3.1)
    box(12, 36, 60, 34, "P1 探头", "可反复用，能刷能冲\n咸淡、温度；几秒\n每道菜都用", BLUE0)
    box(12, 76, 60, 34, "C1 尝味胶囊", "一次性，自研\n甜、酸、鲜、辣、苦、涩、麻\n几分钟；需要时才用", ORG0)
    box(12, 116, 60, 34, "G1 气味滤头", "用一阵换一个，自研\n先稀释、挡油、攒气味\n焦了、酸了、和刚才不同", ORG0)
    box(96, 62, 56, 62, "R1 读数机身", "电：测电阻、电压、电流\n光：几种颜色的灯加接收器\n热：测温、控温\n气：气泵和气体传感器\n\n干燥、密封、可长期用", "white")
    box(96, 130, 56, 20, "机器人自己的记录", "放了什么、多重、火候、搅拌阻力", GRY)
    box(176, 62, 46, 62, "统一信号", "数值 + 单位\n误差\n有多可信\n什么时候测的\n凭什么这么说", GRN0)
    for y in (53, 93, 133):
        line((72, y), (84, y), (84, 93), (96, 93), arrow="e")
    line((152, 93), (176, 93), arrow="e")
    line((152, 140), (199, 140), (199, 124), arrow="e")
    box(241, 58, 44, 20, "给人", "“比合格的那份偏咸一成”")
    box(241, 83, 44, 20, "给程序", "数字和误差")
    box(241, 108, 44, 20, "给 agent", "差在哪、证据、建议动作")
    for y in (68, 93, 118):
        line((222, 93), (231, 93), (231, y), (241, y), arrow="e")
    text(12, 162, "三条设计原则", 3.6, b=True)
    text(12, 168.5, "1. 不照着舌头和鼻子做。真正要测的是分子、热和力，哪种办法准、耐用就用哪种。\n"
         "2. 同一个量尽量用两种互不相干的办法测。对得上才可信，对不上就说“不确定”，不硬给数字。\n"
         "3. 最怕的不是坏，是坏了还不知道。每个件都要能自己发现自己不准。", 3.1)
    text(12, 190, "它不能做的：判断食物有没有毒、有没有过敏原、变质了还能不能吃，也不能代替燃气报警器。", 3.1, RED)


def probe(n):
    head("P1 探头：为什么把电极放进管子里", n)
    # 左：立体图（转 180 度）
    svg = open(os.path.join(HERE, "cad", "p1_iso.svg"), encoding="utf-8").read()
    inner = svg[svg.index("<g transform"):svg.rindex("</svg>")]
    inner = re.sub(r"<!--.*?-->", "", inner, flags=re.S)
    sketchlib.out.append(f'<svg x="10" y="24" width="38" height="150" viewBox="0 -14 110 600"><g transform="rotate(180 52 297)">{inner}</g></svg>')
    text(29, 180, "整体约 230 mm 长\n约 32 g（不含电路）", 2.7, SOFT, "middle")
    # 中：头部剖面 4:1
    x0, y0, z = 74, 32, 4
    text(x0 + 26, 27, "头部剖面 4:1", 3.1, SOFT, "middle", True)
    rect(x0, y0, 14, 120, "#f4ead8", r=2)
    rect(x0 + 38, y0, 14, 120, "#f4ead8", r=2)
    rect(x0 + 14, y0, 24, 120, "#eef6ff", "#eef6ff", 0)
    names = ["G", "V1−", "V1+", "I", "V2+", "V2−", "G"]
    for k, t in enumerate(names):
        y = y0 + (15 + (k - 3) * 4 - .75) * z
        col = GRN if t == "G" else ORG if t == "I" else INK
        rect(x0 + 10, y, 4, 6, col, sw=0)
        rect(x0 + 38, y, 4, 6, col, sw=0)
        text(x0 + 6, y + 4.1, t, 2.6, INK, "middle")
    for sgn, ys in ((1, range(3)), (-1, range(3))):
        for k in ys:
            line((x0 + 20 + 6 * k, y0 + 60 + sgn * 7), (x0 + 20 + 6 * k, y0 + 60 + sgn * 38), st=ORG, sw=.35, arrow="e")
    dim(x0 + 14, y0 + 124, x0 + 38, y0 + 124, "Φ6 直通孔", -3.6)
    dim(x0 - 3, y0, x0 - 3, y0 + 120, "30")
    text(x0 + 26, y0 + 134, "外壳 PEEK，环 316L 不锈钢，和孔壁齐平\n电流从中间的 I 往两头的 G 流", 2.7, SOFT, "middle")
    # 右：对比图
    gx, gy, gw, gh = 158, 40, 70, 50
    text(gx - 6, 27, "放进小碗，读数会偏多少", 3.6, b=True)
    text(gx - 6, 32.5, "[计算] 瓷碗；横轴是探头中心到碗壁的距离", 2.7, SOFT)
    for v in (0, 20, 40, 60, 80):
        y = gy + gh - v / 80 * gh
        line((gx, y), (gx + gw, y), st="#e2e2e2", sw=.2)
        text(gx - 1.5, y + 1, f"{v} %", 2.6, SOFT, "end")
    pts = [(10, 80.4), (15, 20.0), (20, 7.1), (30, 1.3)]
    pos = [(gx + (w - 8) / 24 * gw, gy + gh - v / 80 * gh) for w, v in pts]
    line(*pos, st=INK, sw=.6)
    for (px, py), (w, v) in zip(pos, pts):
        circ(px, py, .9, INK, INK, 0)
        text(px + 2, py - 1.2, f"{v:.0f} %", 2.6)
        text(px, gy + gh + 4, f"{w} mm", 2.6, SOFT, "middle")
    line((pos[0][0], gy + gh), (pos[-1][0], gy + gh), st=BLUE, sw=1)
    text(gx + 33, gy + 9, "环露在外面（上一版草图）", 2.8)
    text(gx + 47, gy + gh - 8, "环放在管子里：小于 0.001 %", 2.8, BLUE)
    text(152, 105, "两头的 G 电位相同，电场出不了管子，碗、锅、勺子都碰不到它。", 3)
    text(152, 116, "怎么知道自己不准", 3.6, b=True)
    text(152, 122, "上下两半各测一次，正常时应该一样。\n·  管里有气泡或菜渣，占截面 5 %：两半相差约 2.5 %，马上能发现\n"
         "·  一头的环长了油膜：两半相差，但平均值只偏 0.01 % 以内\n·  两半一起变脏，看不出来：靠每次开机测一次已知盐水来发现", 3)
    text(152, 148, "怎么用", 3.6, b=True)
    text(152, 154, "伸进汤里 32 mm 以上，上下提两下（管里的水靠扩散要 16 分钟才换新），\n读一次；加称过的盐，搅匀，再提两下，读第二次；两次相除，算出原来多咸。", 3)
    text(152, 169, "怎么量产", 3.6, b=True)
    text(152, 175, "七个环焊好引线，套在芯棒上，注塑成一体，再把孔铰到 6.00 mm。\n孔径每差 0.1 mm，读数差约 3 %，所以每支出厂前都用标准盐水标一次。\n"
         "同类材料（PEEK 加 316L）的工业电导传感器已有食品接触合规声明。", 3)
    text(152, 192, "用不了：很稠的粥、酱和干的菜，管子会堵。", 3, ORG)


def smell(n):
    head("G1 气味滤头：先稀释，再抽进来", n)
    y = 44
    text(12, 27, "80 °C 的汤面气直接抽，会在管子里凝成水。先掺 9 份过滤后的房间空气，露点从 80 °C 降到约 40 °C，滤头保温 45 °C 就不会凝水。[计算]", 3.1)
    rect(70, y - 9, 116, 62, "#fffaf6", ORG, .35, 2, "1.5 1")
    text(73, y - 4, "滤头：整个拔下来换", 2.9, ORG, b=True)
    box(12, y, 42, 18, "热汤上方", "又热又湿又油", BLUE0)
    box(12, y + 30, 42, 18, "房间空气", "先过活性炭", GRY)
    box(76, y + 8, 28, 30, "鼻尖", "1 份热气\n掺 9 份净空气", ORG0)
    box(113, y + 8, 26, 30, "疏水膜", "挡油滴\n挡水滴", ORG0)
    box(148, y + 8, 32, 30, "捕集加热片", "2 mg 吸附粉\n升到 240 °C\n箔自己测温", ORG0)
    box(204, y + 2, 34, 18, "气体传感器", "机身里，2–4 个")
    box(251, y + 12, 34, 22, "气泵", "约 100 mL/min\n机身里")
    line((54, y + 9), (65, y + 9), (65, y + 18), (76, y + 18), arrow="e", st=ORG, sw=.6)
    line((54, y + 39), (65, y + 39), (65, y + 28), (76, y + 28), arrow="e", st=GRN, sw=.6)
    line((104, y + 23), (113, y + 23), arrow="e", sw=.5)
    line((139, y + 23), (148, y + 23), arrow="e", sw=.5)
    line((180, y + 16), (204, y + 11), arrow="e", st=ORG, sw=.6)
    line((238, y + 11), (244, y + 11), (244, y + 18), (251, y + 18), arrow="e", sw=.5)
    line((180, y + 32), (244, y + 32), (244, y + 28), (251, y + 28), arrow="e", st=GRN, sw=.6)
    text(212, y + 37, "取样时走旁路，不经过传感器", 2.7, GRN, "middle")
    text(12, 106, "捕集膜留得住多少（45 °C，都取 5 mL 真气味，共抽 50 mL）", 3.4, b=True)
    text(12, 111.5, "[计算] 吸附强度是估计值，要实测", 2.7, SOFT)
    data = [("丁二酮（奶油味）", 11, 42), ("己醛（青草、哈喇味）", 43, 99), ("饭香", 100, 100), ("油炸香、香草", 100, 100)]
    for k, (t, a, b) in enumerate(data):
        yy = 117 + 9.5 * k
        text(50, yy + 4.8, t, 2.8, a="end")
        rect(52, yy, .6 * a, 3, "#b9b9b9", sw=0)
        rect(52, yy + 3.6, .6 * b, 3, BLUE, sw=0)
        text(53 + .6 * a, yy + 2.5, f"{a} %", 2.5, SOFT)
        text(53 + .6 * b, yy + 6.2, f"{b} %", 2.5, BLUE)
    text(52, 158, "灰：0.5 mg 吸附粉    蓝：2 mg（采用）", 2.7, SOFT)
    text(12, 164.5, "丁二酮这类很轻的气味留不住，抽气时另外直接读一小段。", 3)
    text(140, 106, "气体传感器会慢慢变，所以必须有东西可比", 3.4, b=True)
    table(140, 110, (28, 58, 59), [
        ("在哪里", "和谁比", "能说什么"),
        ("工业版", "当天合格的那一锅，几分钟内先后测", "像不像；差在轻的还是重的气味"),
        ("家里", "同一锅几分钟前的自己，加一次净空气", "开始焦了、酸了、多了什么"),
        ("每月一次", "一片标准气味片", "传感器和滤头还灵不灵")], 8.2)
    text(140, 149, "家里没有“合格的那一锅”，所以不说“这道菜香不香”，只说“气味突然变了”。", 3, ORG)
    text(140, 160, "怎么发现自己坏了", 3.4, b=True)
    text(140, 166, "·  水汽当尺子：汤温已知，水汽量就能算出。混合后测湿度，就知道实际稀释了几倍，\n   差太多就是进气口被油堵了（设想，要试）\n"
         "·  滤头里有存储芯片记次数；超次数、受潮就停止给气味结论\n·  加热片断线、短路、过热：硬件电路直接断电，不经过单片机", 3)
    text(12, 176, "用电", 3.4, b=True)
    text(12, 182, "现在：不锈钢箔加热片，峰值约 2.3 W，升温一次 64 J。\n以后：硅片微热板，约 0.2 W，更适合装在机器人上，\n但要开芯片版，放在工业版之后。[计算，热容是假设]", 3)


def main():
    for k, f in enumerate((overview, probe, smell), 1):
        f(k)
    save(os.path.join(HERE, "product_zh.html"), "RWC 嗅觉味觉模块 产品版")


if __name__ == "__main__":
    main()
