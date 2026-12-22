"""P1 探头和手柄读数盒的三维模型（需要 cadquery）。python cad/probe.py 生成 STEP 和检查结果。单位 mm，z 向上。"""
import os

import cadquery as cq

HERE = os.path.dirname(os.path.abspath(__file__))
D = dict(
    bore=6.0,          # 直通管内径，量产后精铰到位
    head_od=13.0,      # 头部外径：留出七根引线的走线壁厚
    head_len=30.0,
    ring_w=1.5,        # 环宽
    ring_od=8.0,       # 环外径（埋在塑料里的部分）
    pitch=4.0,
    stem_od=6.0,
    stem_wall=0.5,
    stem_len=120.0,    # 头部顶端以上露出的杆长
    stem_off=9.0,      # 杆轴线偏离管孔轴线，让管孔上端敞开
    lip=1.0,           # 管口圆角，方便冲洗，不刮食物
    plug_od=16.0,
    plug_len=18.0,
    box=(24.0, 24.0, 58.0),
)


def ring_z(d=D):
    return [d["head_len"] / 2 + k * d["pitch"] for k in range(-3, 4)]


def rings(d=D):
    out = None
    for z in ring_z(d):
        r = cq.Workplane("XY", origin=(0, 0, z - d["ring_w"] / 2)).circle(d["ring_od"] / 2).circle(d["bore"] / 2).extrude(d["ring_w"])
        out = r if out is None else out.union(r)
    return out


def head(d=D):
    """PEEK 注塑头：管 + 连接杆的凸台；金属环是嵌件。"""
    tube = cq.Workplane("XY").circle(d["head_od"] / 2).extrude(d["head_len"])
    boss_h = 16.0
    boss = (cq.Workplane("XY", origin=(0, 0, d["head_len"] - boss_h))
            .center(d["stem_off"], 0).circle(d["stem_od"] / 2 + 1.5).extrude(boss_h))
    web = (cq.Workplane("XY", origin=(0, 0, d["head_len"] - boss_h))
           .center(d["stem_off"] / 2, 0).rect(d["stem_off"], d["stem_od"] + 1.0).extrude(boss_h))
    body = tube.union(web).union(boss)
    body = body.faces("<Z").edges().fillet(d["lip"])
    body = body.cut(cq.Workplane("XY").circle(d["bore"] / 2).extrude(d["head_len"]))
    body = body.cut(rings(d))
    depth = 12.0
    pocket = cq.Workplane("XY", origin=(0, 0, d["head_len"] - depth)).center(d["stem_off"], 0).circle(d["stem_od"] / 2).extrude(depth)
    return body.cut(pocket)


def stem(d=D):
    depth = 12.0
    return (cq.Workplane("XY", origin=(0, 0, d["head_len"] - depth)).center(d["stem_off"], 0)
            .circle(d["stem_od"] / 2).circle(d["stem_od"] / 2 - d["stem_wall"]).extrude(d["stem_len"] + depth))


def plug(d=D):
    z = d["head_len"] + d["stem_len"]
    return (cq.Workplane("XY", origin=(0, 0, z)).center(d["stem_off"], 0).circle(d["plug_od"] / 2).extrude(d["plug_len"])
            .faces("<Z").edges().fillet(2.0))


def box(d=D):
    x, y, h = d["box"]
    z = d["head_len"] + d["stem_len"] + d["plug_len"]
    b = cq.Workplane("XY", origin=(d["stem_off"], 0, z)).rect(x, y).extrude(h).edges("|Z").fillet(4.0).faces(">Z or <Z").edges().fillet(1.5)
    return b.cut(cq.Workplane("XY", origin=(d["stem_off"], 0, z + 2)).rect(x - 4, y - 4).extrude(h - 4))


def lines(shape, name, direction):
    opt = dict(width=400, height=800, marginLeft=5, marginTop=5, showAxes=False, projectionDir=direction, showHidden=False,
               strokeWidth=0.25, strokeColor=(25, 25, 25))
    cq.exporters.export(shape, os.path.join(HERE, name), opt=opt)


def main():
    parts = [("head_peek", head(), 1.30, "beige"), ("rings_316L", rings(), 7.98, "gray70"), ("stem_316L", stem(), 7.98, "gray80"),
             ("plug_overmould", plug(), 1.30, "gray30"), ("reader_box", box(), 1.05, "white")]
    asm = cq.Assembly(name="RWC-P1")
    total = 0.0
    for name, p, rho, col in parts:
        s = p.val()
        assert s.isValid(), name
        m = s.Volume() * rho / 1000
        total += m
        bb = s.BoundingBox()
        print("%-15s %7.0f mm3 %6.1f g   %.1f x %.1f x %.1f" % (name, s.Volume(), m, bb.xlen, bb.ylen, bb.zlen))
        asm.add(p, name=name, color=cq.Color(col))
    print("合计约 %.0f g（不含电路板、线）" % total)
    for i, (a, pa, *_) in enumerate(parts):
        for b, pb, *_ in parts[i + 1:]:
            v = pa.intersect(pb).val()
            vol = v.Volume() if v is not None and hasattr(v, "Volume") else 0.0
            assert vol < 0.01, (a, b, vol)
    print("零件之间没有互相穿插")
    print("管孔体积 %.2f mL；最浅液面 %d mm" % (3.1416 * (D["bore"] / 2) ** 2 * D["head_len"] / 1000, D["head_len"] + 2))
    print("环外侧塑料壁厚 %.1f mm；环内侧与孔壁齐平" % ((D["head_od"] - D["ring_od"]) / 2))
    asm.export(os.path.join(HERE, "p1_probe.step"))
    # 图册里用的立体线图（导出后上下颠倒，图册里转 180 度）
    lines(head().union(stem()).union(plug()).union(box()), "p1_iso.svg", (1.0, -1.6, 0.5))


if __name__ == "__main__":
    main()
