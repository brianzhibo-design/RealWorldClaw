"""画 RWC-H1A-SENSE-001 的图。数从 calc/sense_a.py 取，不手抄。

    python3 -B hardware/humanoid-a/docs/sense/draw.py
"""
import contextlib
import io
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parents[1] / "calc"))
import sense_a as S  # noqa: E402

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"                # 测距、边沿、防撞圈
INK, MUTE, GRID, AXIS, BODY, RED = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#f1f1f1", "#dc3c3d"
STEP = "#b9d3f5", "#6fa6ea", "#1d5fae"                              # 停车的三步，由浅到深
W, D = S.W, math.pi / 180


class Svg:
    def __init__(self, w, h, title):
        self.w, self.h = w, h
        self.o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{title}" '
                  'font-family="\'Noto Sans CJK SC\',\'PingFang SC\',\'Microsoft YaHei\',sans-serif">',
                  f'<title>{title}</title><rect width="{w}" height="{h}" fill="#ffffff"/>']

    def add(self, s):
        self.o.append(s)

    def text(self, x, y, s, size=14, fill=INK, anchor="start", bold=False):
        weight = ' font-weight="600"' if bold else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"{weight}>{s}</text>')

    def line(self, x1, y1, x2, y2, c=INK, w=1.5, dash=""):
        dashes = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{c}" stroke-width="{w}"{dashes}/>')

    def poly(self, pts, fill="none", c="none", w=1.5, op=1.0, close=True):
        d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        self.add(f'<{"polygon" if close else "polyline"} points="{d}" fill="{fill}" fill-opacity="{op}" stroke="{c}" stroke-width="{w}" stroke-linejoin="round"/>')

    def circle(self, x, y, r, fill="none", c="none", w=1.5):
        self.add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{fill}" stroke="{c}" stroke-width="{w}"/>')

    def rect(self, x, y, w, h, fill="none", c="none", rx=0.0, sw=1.5, op=1.0):
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" fill-opacity="{op}" stroke="{c}" stroke-width="{sw}"/>')

    def arrow(self, pts, c=INK, w=1.8):
        self.poly(pts, c=c, w=w, close=False)
        (x0, y0), (x1, y1) = pts[-2:]
        a = math.atan2(y1 - y0, x1 - x0)
        self.poly([(x1, y1)] + [(x1 - 10 * math.cos(a + s), y1 - 10 * math.sin(a + s)) for s in (0.42, -0.42)], fill=c)

    def save(self, name):
        (HERE / name).write_text("\n".join(self.o + ["</svg>", ""]), "utf-8")
        print(name, self.w, self.h)


def layout():
    g = Svg(920, 640, "从上往下看：传感器装在哪里")
    k, cx, cy = 0.86, 330, 330

    def P(x, y):
        return cx + x * k, cy - y * k
    for i in range(8):                                                # 朝下 8 只的视场
        a, h = i * 45 * D, 22.5 * D
        o = (60 * math.cos(a), 60 * math.sin(a))
        arc = [P(o[0] + 235 * math.cos(a + t), o[1] + 235 * math.sin(a + t)) for t in (h * j / 6 for j in range(-6, 7))]
        g.poly([P(*o)] + arc, fill=BLUE, op=0.10)
        g.poly(arc, c=BLUE, w=1, close=False)
    for a in S.g.HOOD_DEG:                                            # 轮舱和轮子
        c, s = math.cos(a * D), math.sin(a * D)
        q = [(u * c - v * s, u * s + v * c) for u, v in ((100, -40), (150, -66), (219, -66), (219, 66), (150, 66), (100, 40))]
        g.poly([P(*p) for p in q], fill=BODY, c=AXIS)
        g.poly([P(u * c - v * s, u * s + v * c) for u, v in ((180, -50), (208, -50), (208, 50), (180, 50))], fill="#d9d9d9", c=MUTE, w=1)
    g.circle(*P(0, 0), 79 * k, fill=BODY, c=AXIS)
    rim = W.OUTLINE
    for i in range(4):                                                # 防撞圈 4 段：从正前后左右的中点分开
        m = [((rim[(2 * i + j) % 8][0] + rim[(2 * i + j + 1) % 8][0]) / 2, (rim[(2 * i + j) % 8][1] + rim[(2 * i + j + 1) % 8][1]) / 2) for j in (0, 2)]
        pts = [m[0], rim[(2 * i + 1) % 8], rim[(2 * i + 2) % 8], m[1]]
        # 两段之间留一点缝
        def cut(p, q):
            L = math.hypot(q[0] - p[0], q[1] - p[1])
            return p[0] + (q[0] - p[0]) * 5 / L, p[1] + (q[1] - p[1]) * 5 / L
        pts[0], pts[-1] = cut(pts[0], pts[1]), cut(pts[-1], pts[-2])
        g.poly([P(*p) for p in pts], c=AQUA, w=6, close=False)
    near, land, far, wide = S.R["spot"]
    for i, (x, y) in enumerate(W.edge_points()):                      # 边沿传感器的光斑
        a = S.g.HOOD_DEG[i // 2]
        X, Y = P(x, y)
        g.add(f'<ellipse cx="{X:.1f}" cy="{Y:.1f}" rx="{(far - near) / 2 * k:.1f}" ry="{wide * k:.1f}" transform="rotate({-a} {X:.1f} {Y:.1f})" fill="{ORANGE}" stroke="#ffffff" stroke-width="2"/>')
    for i in range(8):
        g.circle(*P(60 * math.cos(i * 45 * D), 60 * math.sin(i * 45 * D)), 6, fill=BLUE, c="#ffffff", w=2)
    for i in range(4):
        x, y = P(36 * math.cos(i * 90 * D), 36 * math.sin(i * 90 * D))
        g.rect(x - 5, y - 5, 10, 10, fill=BLUE, c="#ffffff", sw=2)
    g.arrow([(cx, 44), (cx, 14)], c=INK)
    g.text(cx + 10, 26, "前", 15, bold=True)
    for (x, y), t in zip(((-1, 1), (1, 1), (-1, -1), (1, -1)), ("左前", "右前", "左后", "右后")):
        g.text(*P(x * 101, y * 101 - 5), t, 13, MUTE, "middle")
    y0 = 600
    g.line(*P(-W.AXIS, 0)[:1], y0, P(0, 0)[0], y0, MUTE, 1)
    for x in (-W.AXIS, 0):
        g.line(P(x, 0)[0], y0 - 5, P(x, 0)[0], y0 + 5, MUTE, 1)
    g.text(P(-W.AXIS / 2, 0)[0], y0 + 20, f"{W.AXIS:.0f} mm", 13, MUTE, "middle")
    x = 640
    y = 62
    g.text(x, y, "三层保护", 18, bold=True)
    for col, name, rows in ((BLUE, "测距 VL53L5CX ×12", ("圆点 8 只朝下看，方块 4 只朝上看", "装在腰下的领圈，高 236–240 mm", "看见东西就减速，提前停")),
                            (ORANGE, "边沿 VL53L4CD ×8", (f"橙色是它看的那块地面，离中心 {land:.0f} mm", f"轮子着地在 {S.g.BASE_R:.0f} mm", "下面没有地就立刻停")),
                            (AQUA, "防撞圈 4 段", (f"前后左右 {W.AXIS:.0f} mm，斜角 {W.DIAG:.0f} mm", f"最多压进去 {S.R['bump'][0]:.0f} mm", "碰到、断线都立刻停"))):
        y += 42
        g.rect(x, y - 13, 16, 16, fill=col, rx=3)
        g.text(x + 26, y, name, 15, bold=True)
        for t in rows:
            y += 23
            g.text(x + 26, y, t, 13, MUTE)
    g.text(x, y + 56, "浅蓝扇形只画了朝下的 8 只，", 13, MUTE)
    g.text(x, y + 78, "实际能看 1 m 左右，图里截短了。", 13, MUTE)
    g.save("layout.svg")


def side():
    g = Svg(980, 590, "从侧面看：看得见哪里，看不见哪里")
    k, cx, gy = 0.56, 330, 520

    def P(u, z):
        return cx + u * k, gy - z * k

    def fan(z, el, L, clip=True):
        pts = [P(60, z)]
        for i in range(25):
            a = (el - 22.5 + 45 * i / 24) * D
            r = min(L, z / -math.sin(a)) if a < 0 else L
            pts.append(P(60 + r * math.cos(a), z + r * math.sin(a)))
        return pts
    g.poly(fan(236, -20, 900), fill=BLUE, op=0.14)
    g.poly(fan(240, 52, 620), fill=BLUE, op=0.14)
    drop = -W.DIAG - 45
    g.line(*P(drop, 0), *P(1060, 0), INK, 2)                           # 地面，左边是台阶
    g.line(*P(drop, 0), *P(drop, -80), INK, 2)
    g.line(*P(drop, -80), *P(-520, -80), INK, 2)
    # 机身
    g.poly([P(u, z) for u, z in ((-101, 360), (74, 360), (74, 671), (-101, 671))], fill=BODY, c=AXIS)
    g.circle(*P(0, 746), 100 * k, fill=BODY, c=AXIS)
    g.poly([P(u, z) for u, z in ((-33, 240), (33, 240), (33, 360), (-33, 360))], fill=BODY, c=AXIS)
    for s in (-1, 1):
        g.poly([P(s * u, z) for u, z in ((60, 200), (110, 165), (150, 130), (200, 116), (200, 19), (100, 19), (100, 110), (60, 150))], fill=BODY, c=AXIS)
        g.poly([P(s * u, z) for u, z in ((168, 100), (208, 100), (208, 0), (168, 0))], fill="#d9d9d9", c=MUTE, w=1)
        g.poly([P(s * u, z) for u, z in ((W.DIAG - 10, 115), (W.DIAG, 115), (W.DIAG, S.R["window"][0]), (W.DIAG - 10, S.R["window"][0]))], fill=AQUA)
    g.poly([P(u, z) for u, z in ((-66, 200), (66, 200), (66, 250), (-66, 250))], fill=BODY, c=AXIS)
    # 边沿传感器（左边）
    z = S.SENSOR_Z
    near, land, far, _ = S.R["spot"]
    g.poly([P(-S.SENSOR_U, z), P(-near, 0), P(-far, 0)], fill=ORANGE, op=0.55)
    for s in (-1, 1):
        g.circle(*P(s * S.SENSOR_U, z), 5, fill=ORANGE, c="#ffffff", w=1.5)
    for s in (-1, 1):
        g.circle(*P(s * 60, 236), 6, fill=BLUE, c="#ffffff", w=2)
    # 东西：桌子、茶几、玩具
    g.poly([P(u, z) for u, z in ((330, 695), (1060, 695), (1060, 720), (330, 720))], fill="#d9d9d9", c=MUTE, w=1)
    g.poly([P(u, z) for u, z in ((640, 420), (1060, 420), (1060, 450), (640, 450))], fill="#d9d9d9", c=MUTE, w=1)
    g.poly([P(u, z) for u, z in ((W.DIAG + 6, 0), (W.DIAG + 6, 50), (W.DIAG + 56, 50), (W.DIAG + 56, 0))], fill="#d9d9d9", c=MUTE, w=1)
    # 标注
    x1, y1 = P(1060, 707)
    g.text(x1 - 6, y1 - 14, "书桌沿 72 cm：看得见", 13, INK, "end")
    x1, y1 = P(1060, 435)
    g.text(x1 - 6, y1 - 14, "茶几沿 45 cm：离防撞圈 10 cm 左右才看见", 13, INK, "end")
    g.text(P(800, 0)[0], P(0, 330)[1], "两排之间的缝：看不见", 13, MUTE, "middle")
    g.line(*P(W.DIAG + 31, 25), P(330, 0)[0], gy + 26, MUTE, 1)
    g.text(P(330, 0)[0] + 6, gy + 34, f"离得近时，矮于 {S.R['low']:.0f} mm 的东西看不见；比防撞圈下沿还矮的，也碰不到", 13, INK)
    x1, y1 = P(-land, 0)
    g.line(x1 - 14, y1 - 14, 100, 420, MUTE, 1)
    g.text(20, 390, "边沿传感器斜着往外看，", 13, INK)
    g.text(20, 411, f"看地面 {land:.0f} mm 处；轮子在 {S.g.BASE_R:.0f} mm", 13, INK)
    g.line(*P(-60, 236), 150, 318, MUTE, 1)
    g.text(20, 292, "领圈上的测距：", 13, INK)
    g.text(20, 313, "一排朝下，一排朝上", 13, INK)
    g.text(P(-430, 0)[0], P(0, -80)[1] - 8, "台阶下面", 13, MUTE, "middle")
    g.text(20, 34, "从侧面看", 18, bold=True)
    x = 20
    for c, t in ((BLUE, "测距"), (ORANGE, "边沿"), (AQUA, "防撞圈")):
        g.rect(x, 52, 14, 14, fill=c, rx=3)
        g.text(x + 20, 64, t, 13, MUTE)
        x += 34 + 14 * len(t) + 10
    g.save("side.svg")


def stop():
    gap, need = S.R["bump"]
    late = S.R["edge"]["plain"] - S.R["edge"]["worst"][S.FULL] - S.stop(S.FULL, "踩空")   # 光斑全部离开地面才报，晚这么多
    full, room = S.FULL, S.R["edge"]["plain"]
    rows = [("碰到", S.g.CAP_BUMP, "测距坏了时的上限", gap, "防撞圈行程"), ("碰到", full, "现在的上限", gap, ""), ("碰到", S.MODULE, "如果不降速", gap, ""),
            ("踩空", full, "斜着开向台阶", room, "轮子到边"), ("失联", full, "正好同时开向台阶", room, "")]
    g = Svg(940, 430, "停下来要多远，有多远")
    x0, k = 330, 7.6
    g.text(20, 34, "停下来要走多远，够不够（斜 45° 开，最坏情况）", 18, bold=True)
    x = 20
    for c, t in ((STEP[0], "开关先压 5 mm，或光斑离边晚报"), (STEP[1], "反应：测量、传输、判断"), (STEP[2], "刹车")):
        g.rect(x, 52, 14, 14, fill=c, rx=3)
        g.text(x + 20, 64, t, 13, MUTE)
        x += 50 + sum(13 if ord(ch) > 127 else 7 for ch in t)
    top, step = 100, 56
    for v in range(0, 71, 10):
        g.line(x0 + v * k, top - 8, x0 + v * k, top + step * len(rows) - 6, GRID, 1)
        g.text(x0 + v * k, top + step * len(rows) + 14, f"{v}", 12, MUTE, "middle")
    g.text(x0 + 35 * k, top + step * len(rows) + 36, "mm", 12, MUTE, "middle")
    for i, (why, v, note, room, lab) in enumerate(rows):
        y = top + i * step
        head = S.TRIP if why == "碰到" else late if why == "踩空" else 0.0
        seg = [(head, STEP[0]), (v * S.LAG[why], STEP[1]), (S.brake(v, 45), STEP[2])]
        total = sum(s for s, _ in seg)
        g.text(x0 - 14, y + 14, f"{why}，{v:.0f} mm/s", 14, INK, "end", True)
        g.text(x0 - 14, y + 33, note, 12, MUTE, "end")
        x = x0
        for j, (s, c) in enumerate(seg):
            if s > 0:
                last = j == len(seg) - 1
                w = s * k - (0 if last else 2)
                g.add(f'<path d="M{x:.1f} {y + 4}h{w - (4 if last else 0):.1f}' + ("a4 4 0 0 1 4 4v12a4 4 0 0 1 -4 4" if last else "v20") + f'H{x:.1f}z" fill="{c}"/>')
                x += s * k
        xr = x0 + room * k
        g.line(xr, y - 4, xr, y + 32, INK, 1.5, "5 3")
        ok = total <= room
        t = f"要 {total:.0f}，有 {room:.0f}" + ("" if ok else "：不够")
        tx = max(x, xr) + 10
        if tx > 860:
            tx = x + 8
        g.text(tx, y + 19, t, 13, INK if ok else RED, bold=not ok)
        if lab:
            g.text(xr + (6 if lab == "防撞圈行程" else -6), y - 4 + 0, lab, 11, MUTE, "start" if lab == "防撞圈行程" else "end")
    g.save("stop.svg")


def fall():
    rows = [(n, max(f)) for n, (_, _, _, f) in zip(("现在的设计", "", "肩上加弹簧（最硬 0.8 N·m）", "断电后把 12 V 线短接"), S.R["spring"]) if n]
    rows += [("手和前臂包软垫", S.R["pad"][0][0]), ("短接加软垫", S.R["pad"][3][0]), ("弹簧、短接、软垫全上", S.R["pad"][4][0])]
    x0, k, top, step = 240, 0.68, 78, 42
    g = Svg(820, top + step * len(rows) + 58, "断电后手臂掉下来，砸到头有多重")
    g.text(20, 34, "断电后手臂掉下来，砸到头的力（常用姿态里最坏的一个）", 18, bold=True)
    for v in range(0, 801, 200):
        g.line(x0 + v * k, top - 8, x0 + v * k, top + step * len(rows), GRID, 1)
        g.text(x0 + v * k, top + step * len(rows) + 18, f"{v}", 12, MUTE, "middle")
    g.text(x0 + 400 * k, top + step * len(rows) + 40, "N", 12, MUTE, "middle")
    for i, (n, f) in enumerate(rows):
        y = top + i * step
        g.text(x0 - 14, y + 17, n, 14, INK, "end")
        g.add(f'<path d="M{x0} {y + 2}h{f * k - 4:.1f}a4 4 0 0 1 4 4v12a4 4 0 0 1 -4 4H{x0}z" fill="{BLUE}"/>')
        g.text(x0 + f * k + 10, y + 17, f"{f:.0f}", 13)
    xl = x0 + S.LIMIT["头骨、前额"] * k
    g.line(xl, top - 8, xl, top + step * len(rows), INK, 1.5, "5 3")
    g.text(xl + 6, top - 12, "上限 130 N", 12, INK)
    g.save("arm-fall.svg")


def estop():
    g = Svg(980, 400, "急停的两条切断路")

    def box(x, y, w, h, a, b="", fill="#ffffff", c=AXIS):
        g.rect(x, y, w, h, fill=fill, c=c, rx=6)
        g.text(x + w / 2, y + h / 2 + (-3 if b else 5), a, 14, INK, "middle", True)
        if b:
            g.text(x + w / 2, y + h / 2 + 17, b, 12, MUTE, "middle")
    g.text(20, 34, "急停：两组触点，各切各的，都不经过程序", 18, bold=True)
    box(20, 128, 140, 88, "急停按钮", "两组常闭触点")
    box(230, 78, 190, 62, "电源板开关 Q3", "整条 12 V 断开")
    box(230, 204, 190, 62, "核心板的门电路", "四个口一起关")
    box(500, 78, 170, 62, "12 V 主线", "没电")
    box(500, 204, 170, 62, "四个口的保险开关", "左右臂、头、底盘")
    box(760, 141, 200, 62, "舵机全部没电", "手臂垂下，轮子能推", fill="#fdeeee", c=RED)
    g.arrow([(160, 150), (195, 150), (195, 109), (228, 109)])
    g.arrow([(160, 194), (195, 194), (195, 235), (228, 235)])
    g.text(166, 100, "触点 1", 12, MUTE)
    g.text(166, 256, "触点 2", 12, MUTE)
    g.arrow([(420, 109), (498, 109)])
    g.arrow([(420, 235), (498, 235)])
    g.arrow([(670, 109), (715, 109), (715, 160), (758, 160)])
    g.arrow([(670, 235), (715, 235), (715, 184), (758, 184)])
    box(330, 306, 340, 66, "核心板程序：对一对两条路", "一条断了另一条没断，就报故障，不许恢复", fill=BODY)
    g.arrow([(585, 140), (585, 172), (690, 172), (690, 339), (672, 339)], MUTE, 1.3)
    g.arrow([(210, 235), (210, 339), (328, 339)], MUTE, 1.3)
    g.circle(210, 235, 3, fill=MUTE)
    box(760, 306, 200, 66, "两台电脑一直有电", "核心板、树莓派照常说话", fill=BODY)
    g.save("estop.svg")


if __name__ == "__main__":
    with contextlib.redirect_stdout(io.StringIO()):
        for f in (S.braking, S.edges, S.bumper, S.ranging, S.coverage, S.arms):
            f()
    for f in (layout, side, stop, fall, estop):
        f()
