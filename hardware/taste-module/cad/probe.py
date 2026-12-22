"""P1 探头和手柄读数盒的三维模型（需要 cadquery）。python cad/probe.py 生成 STEP、线图和检查结果。单位 mm，z 向上。

怎么装（头部是两件 PEEK）：
1. 前件：七个环先用激光焊上 316L 引线片（不能锡焊，PEEK 料温约 370 °C，锡会化），套在芯棒上注塑；引线片露在背面敞开的槽里。
2. 后件：背板包着空心杆注塑，杆座上口有一道氟橡胶圈。
3. 带测温芯片的柔性板放进槽里，和七个引线片点焊；芯片隔着导热绝缘垫贴住中间的 I 环；走线从背板的孔穿进杆。
4. 前后件四周焊死（超声或激光，工艺要试），再铰孔、倒圆、抛光。杆的另一头插进插头 14 mm。
"""
import math
import os

import cadquery as cq

HERE = os.path.dirname(os.path.abspath(__file__))
D = dict(
    bore=6.0,          # 直通管内径，注塑后精铰到位
    head_od=13.0,
    head_len=30.0,
    ring_w=1.5,        # I、G 环宽
    vring_w=0.5,       # 四个电压环宽：越窄越不怕油膜（calc/cell.py）
    ring_od=8.0,       # 环外径（埋在塑料里的部分），比孔大，掉不出来
    pitch=4.0,
    slot=(4.6, 7.4, 5.0),    # 背面的槽：x 从、到，宽 y；放引线片、柔性板和测温芯片
    slot_z=(2.0, 28.0),
    pad_w=9.4,         # 前后件贴合面的宽；槽两侧各留 2.2 焊接边
    back=1.6,          # 背板厚
    stem_od=8.0,
    stem_wall=1.0,
    stem_len=120.0,    # 头部顶端以上到插头底面的杆长
    stem_off=13.6,     # 杆轴线偏离管孔轴线，让管孔上端敞开
    stem_in=14.0,      # 杆插进头部、插进插头的深度
    boss_wall=2.6,
    oring=(1.3, 2.0, 2.0),   # 杆座上口密封圈槽：深、高、离上口
    lip=1.2,           # 管孔两端圆角
    plug_od=17.0,
    plug_len=20.0,
    box=(24.0, 24.0, 58.0),
)


def ring_z(d=D):
    return [(d["head_len"] / 2 + k * d["pitch"], d["ring_w"] if k in (-3, 0, 3) else d["vring_w"]) for k in range(-3, 4)]


def rings(d=D):
    """环加引线片：引线片 1.2 宽，从环外缘伸进侧槽 0.8。"""
    out = None
    for z, w in ring_z(d):
        r = cq.Workplane("XY", origin=(0, 0, z - w / 2)).circle(d["ring_od"] / 2).extrude(w)
        x0, x1 = d["ring_od"] / 2 - 0.4, d["slot"][0] + 0.8
        tab = cq.Workplane("XY", origin=((x0 + x1) / 2, 0, z - 0.15)).rect(x1 - x0, 1.2).extrude(0.3)
        r = r.union(tab).cut(cq.Workplane("XY", origin=(0, 0, z - w / 2)).circle(d["bore"] / 2).extrude(w))
        out = r if out is None else out.union(r)
    return out


def bar(x0, x1, y, z0, z1):
    return cq.Workplane("XY", origin=((x0 + x1) / 2, 0, z0)).rect(x1 - x0, y).extrude(z1 - z0)


def slot(d=D):
    return bar(d["slot"][0], d["slot"][1], d["slot"][2], *d["slot_z"])


def lip(body, z, d=D):
    """孔口倒圆：用一个凹环切掉锐边。"""
    a, h = d["lip"], d["head_len"]
    c = cq.Workplane("XY", origin=(0, 0, z - a if z else 0)).circle(d["bore"] / 2 + a).circle(d["bore"] / 2 - 0.01).extrude(a)
    ball = cq.Workplane("XZ").center(d["bore"] / 2 + a, a if z == 0 else h - a).circle(a)
    return body.cut(c.cut(ball.revolve(360, (-d["bore"] / 2 - a, 0), (-d["bore"] / 2 - a, 1))))


def front(d=D):
    """前件：带环的管子，背面是敞开的槽。"""
    h = d["head_len"]
    body = cq.Workplane("XY").circle(d["head_od"] / 2).extrude(h).union(bar(0, d["slot"][1], d["pad_w"], 0, h))
    body = body.intersect(bar(-20, d["slot"][1], 40, 0, h)).cut(cq.Workplane("XY").circle(d["bore"] / 2).extrude(h))
    return lip(lip(body, 0), h).cut(rings(d)).cut(slot(d))


def back(d=D):
    """后件：背板 + 杆座 + 走线孔 + 密封圈槽。"""
    h, top, x0 = d["head_len"], d["head_len"] - d["stem_in"], d["slot"][1]
    outer = d["stem_od"] / 2 + d["boss_wall"]
    body = bar(x0, x0 + d["back"], d["pad_w"], 0, h)
    seat = cq.Workplane("XY", origin=(0, 0, top - d["boss_wall"])).center(d["stem_off"], 0).circle(outer).extrude(h - top + d["boss_wall"])
    body = body.union(seat.intersect(bar(x0, 40, 40, 0, h)))
    pocket = cq.Workplane("XY", origin=(0, 0, top)).center(d["stem_off"], 0).circle(d["stem_od"] / 2).extrude(d["stem_in"])
    deep, tall, down = d["oring"]
    groove = cq.Workplane("XY", origin=(0, 0, h - down - tall)).center(d["stem_off"], 0).circle(d["stem_od"] / 2 + deep).extrude(tall)
    return body.cut(pocket).cut(groove).cut(bar(x0 - 1, d["stem_off"], 3.0, top, top + 3.0))


def stem(d=D):
    z0, n = d["head_len"] - d["stem_in"], d["stem_len"] + 2 * d["stem_in"]
    s = (cq.Workplane("XY", origin=(0, 0, z0)).center(d["stem_off"], 0).circle(d["stem_od"] / 2)
         .circle(d["stem_od"] / 2 - d["stem_wall"]).extrude(n))
    return s.cut(bar(d["stem_off"] - d["stem_od"], d["stem_off"], 3.0, z0 - 1, z0 + 3.0))      # 走线缺口，朝侧槽


def plug(d=D):
    z = d["head_len"] + d["stem_len"]
    p = (cq.Workplane("XY", origin=(0, 0, z)).center(d["stem_off"], 0).circle(d["plug_od"] / 2).extrude(d["plug_len"])
         .faces("<Z").edges().fillet(2.0))
    return p.cut(cq.Workplane("XY", origin=(0, 0, z)).center(d["stem_off"], 0).circle(d["stem_od"] / 2).extrude(d["stem_in"]))


def box(d=D):
    x, y, h = d["box"]
    z = d["head_len"] + d["stem_len"] + d["plug_len"]
    b = cq.Workplane("XY", origin=(d["stem_off"], 0, z)).rect(x, y).extrude(h).edges("|Z").fillet(4.0).faces(">Z or <Z").edges().fillet(1.5)
    return b.cut(cq.Workplane("XY", origin=(d["stem_off"], 0, z + 2)).rect(x - 4, y - 4).extrude(h - 4))


def bend(od, wall, arm=120.0 + 30.0):
    """杆在头端受横向力，力臂算到头部最下端；316L 退火屈服强度按 205 MPa。返回刚开始弯的力，N。"""
    z = math.pi / 32 * (od ** 4 - (od - 2 * wall) ** 4) / od
    return 205 * z / arm


def lines(shape, name, direction):
    opt = dict(width=400, height=800, marginLeft=5, marginTop=5, showAxes=False, projectionDir=direction, showHidden=False,
               strokeWidth=0.25, strokeColor=(25, 25, 25))
    cq.exporters.export(shape, os.path.join(HERE, name), opt=opt)


def main():
    parts = [("front_peek", front(), 1.30, "beige"), ("back_peek", back(), 1.30, "wheat"), ("rings_316L", rings(), 7.98, "gray70"),
             ("stem_316L", stem(), 7.98, "gray80"), ("plug_overmould", plug(), 1.30, "gray30"), ("reader_box", box(), 1.05, "white")]
    asm = cq.Assembly(name="RWC-P1")
    total = 0.0
    for name, p, rho, col in parts:
        s = p.val()
        assert s.isValid(), name
        assert len(p.solids().vals()) == (7 if name == "rings_316L" else 1), (name, len(p.solids().vals()))
        m = sum(v.Volume() for v in p.solids().vals()) * rho / 1000
        total += m
        bb = s.BoundingBox()
        print("%-15s %6.1f g   %.1f x %.1f x %.1f" % (name, m, bb.xlen, bb.ylen, bb.zlen))
        asm.add(p, name=name, color=cq.Color(col))
    print("合计约 %.0f g（不含电路板、线）" % total)
    for i, (a, pa, *_) in enumerate(parts):
        for b, pb, *_ in parts[i + 1:]:
            vol = sum(v.Volume() for v in pa.intersect(pb).solids().vals())
            assert vol < 0.01, (a, b, vol)
    print("零件之间没有互相穿插")
    shell, ring = front(), rings()
    solid = shell.union(back()).union(stem())
    for z, _ in ring_z():                                                          # 每个引线片都要伸进侧槽
        tip = cq.Workplane("XY", origin=(D["slot"][0] + 0.4, 0, z - 0.05)).rect(0.2, 0.2).extrude(0.1)
        assert ring.intersect(tip).solids().size() == 1 and shell.intersect(tip).solids().size() == 0, z
    path = bar(D["slot"][0] + 1.2, D["stem_off"], 1.0, D["head_len"] - D["stem_in"] + 1.0, D["head_len"] - D["stem_in"] + 2.0)
    up = cq.Workplane("XY", origin=(D["stem_off"], 0, D["head_len"] - D["stem_in"] + 1.0)).circle(1.0).extrude(D["stem_len"])
    assert solid.intersect(path.union(up)).solids().size() == 0
    print("走线通：背面的槽 → 背板孔 → 杆底缺口 → 空心杆")
    weld = 2 * (D["head_len"] * (D["pad_w"] - D["slot"][2]) / 2 + (D["head_len"] - D["slot_z"][1] + D["slot_z"][0]) / 2 * D["slot"][2])
    print("前后件的焊接边 %.0f mm2；槽到密封圈槽的最薄壁 %.1f mm；孔壁到槽 %.1f mm" % (
        weld, D["stem_off"] - D["stem_od"] / 2 - D["oring"][0] - D["slot"][1], D["slot"][0] - D["bore"] / 2))
    print("管孔体积 %.2f mL；最浅液面 %d mm" % (math.pi * (D["bore"] / 2) ** 2 * D["head_len"] / 1000, D["head_len"] + 2))
    print("横向推头部下端，杆开始弯的力：原来 Φ6×0.5 是 %.0f N，现在 Φ%.0f×%.0f 是 %.0f N" % (
        bend(6, 0.5), D["stem_od"], D["stem_wall"], bend(D["stem_od"], D["stem_wall"])))
    asm.export(os.path.join(HERE, "p1_probe.step"))
    # 图册里用的立体线图（导出后上下颠倒，图册里转 180 度）
    lines(front().union(back()).union(stem()).union(plug()).union(box()), "p1_iso.svg", (1.0, -1.6, 0.5))


if __name__ == "__main__":
    main()
