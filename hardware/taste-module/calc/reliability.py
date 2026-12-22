"""使用剖面、试验样本量、加速试验、错而不自知的次数、食物安全、产量和成本的估算。只需要 numpy。

运行：python3 calc/reliability.py。凡是写在本文件里的输入数，除注明来源的以外都是假设，没有实测。
"""
import csv
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FMEA = os.path.join(HERE, "..", "docs", "fmea.csv")
KB = 8.617e-5                                    # eV/K


# ---------- 统计 ----------
def n_zero(conf, rel, life=1.0, beta=2.0):
    """零失效验证要多少个：R^(n·L^beta) <= 1-C。life：试到几倍寿命；beta：威布尔形状（越磨越坏取 2，是假设）。"""
    return math.ceil(math.log(1 - conf) / math.log(rel) / life ** beta - 1e-9)


def n_fail(conf, rel, c):
    """允许 c 个失效时要多少个（二项分布）。"""
    n = c + 1
    while sum(math.comb(n, k) * (1 - rel) ** k * rel ** (n - k) for k in range(c + 1)) > 1 - conf:
        n += 1
    return n


def k_tol(n, zp=2.326, zc=1.645):
    """单侧容限系数：均值 - k·标准差 以上包含 99 % 的件，把握 95 %（近似公式）。"""
    a = 1 - zc ** 2 / (2 * (n - 1))
    b = zp ** 2 - zc ** 2 / n
    return (zp + math.sqrt(zp ** 2 - a * b)) / a


def stats():
    print("一、样本量（零失效）")
    for conf, rel in ((0.95, 0.99), (0.95, 0.95), (0.90, 0.95), (0.90, 0.90)):
        print("  把握 %2.0f %%、可靠 %2.0f %%：试 1 倍寿命 %3d 个，2 倍 %3d 个，3 倍 %3d 个；允许坏 1 个时 %3d，坏 2 个时 %3d" % (
            100 * conf, 100 * rel, n_zero(conf, rel), n_zero(conf, rel, 2), n_zero(conf, rel, 3), n_fail(conf, rel, 1), n_fail(conf, rel, 2)))
    print("  威布尔形状取 1.5 而不是 2：把握 90 %%、可靠 95 %%、2 倍寿命要 %d 个" % n_zero(0.90, 0.95, 2, 1.5))
    print("  只试 5 个都没坏：90 %% 把握只能说可靠度 ≥ %.0f %%" % (100 * 0.1 ** (1 / 5)))
    print("  80 户试用：最多坏 1 台，90 %% 把握说可靠度 ≥ 95 %%（至少要 %d 户）" % n_fail(0.90, 0.95, 1))
    print("  证明“错而不自知 ≤ 1/1000”（95 %% 把握、零次）：%d 次有标准答案的测量" % n_zero(0.95, 0.999))
    print("  拉脱力试 30 件：均值 - %.2f 倍标准差 要 ≥ 100 N（99 %% 的件、95 %% 把握）" % k_tol(30))
    print("  30 道菜里要有 90 %% 合格，若真实合格率只有 80 %%，仍会“碰巧通过”的机会 %.0f %%；60 道菜 %.0f %%" % (
        100 * lucky(30, 27, 0.8), 100 * lucky(60, 54, 0.8)))


def lucky(n, need, p):
    return sum(math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(need, n + 1))


# ---------- 使用剖面 ----------
def profile(seed=1, m=200000):
    """家里：三角分布 (少, 常见, 多)，都是假设。"""
    rng = np.random.default_rng(seed)

    def tri(lo, mid, hi):
        return rng.triangular(lo, mid, hi, m)
    days, dishes = tri(150, 300, 360), tri(2, 4, 8)
    dips = tri(2, 2.6, 4)                         # 每道菜入热汤次数：加盐前、加盐后，加上重测
    year = days * dishes * dips
    p50, p95 = np.percentile(year, (50, 95))
    print("\n二、家里的使用剖面")
    for name, q in (("做饭天数/年", days), ("菜数/天", dishes), ("入汤次数/菜", dips)):
        print("  %s：中位 %.1f，重度（95 %%）%.1f" % (name, np.median(q), np.percentile(q, 95)))
    print("  探头入热汤：每年 %.0f 次（中位）、%.0f 次（重度）；5 年 %.0f / %.0f 次" % (p50, p95, 5 * p50, 5 * p95))
    print("  每次入汤后冷水冲一次，冷热循环次数相同")
    hot = 5 * p95 * 20 / 3600
    print("  重度用户 5 年泡在热汤里的总时间（每次 20 秒）：%.0f 小时" % hot)
    wash = np.percentile(days, 95)
    print("  洗碗机：重度每年 %.0f 次，5 年 %.0f 次" % (wash, 5 * wash))
    print("  跌落按每月 1 次：5 年 60 次；其中从 1 m 以上落到硬地面按每年 1 次：5 年 5 次")
    print("  插头插拔按每天 1 次：5 年 %.0f 次" % (5 * 365))
    print("  探头头部按 1 年一换设计：每支入汤 %.0f 次（重度）" % p95)
    return p95


def accel(p95):
    print("\n三、加速试验")
    use, test = 75.0, 100.0
    af = (test / use) ** 2
    cyc = 2 * p95 / af
    print("  冷热循环：使用温差 %.0f °C，试验 %.0f °C，指数 2 → 加速 %.2f 倍" % (use, test, af))
    print("  探头试到 2 倍寿命（1 年 × 2 = %.0f 次）→ 试验 %.0f 次，2 分钟一次要 %.0f 天" % (2 * p95, cyc, cyc * 2 / 1440))
    for ea in (0.5, 0.8, 1.0):
        f = math.exp(ea / KB * (1 / 298.15 - 1 / 318.15))
        print("  胶囊保质期：活化能取 %.1f eV，45 °C 比 25 °C 快 %.1f 倍，12 个月要放 %.0f 天" % (ea, f, 365 / f))
    f = math.exp(0.7 / KB * (1 / 308.15 - 1 / 343.15))
    hours = 5 * 365 * 24
    n = n_zero(0.90, 0.95, 2)
    print("  机身电路：70 °C 对 35 °C，活化能 0.7 eV → %.1f 倍；5 年通电 %.0f 小时，%d 台试到 2 倍寿命各 %.0f 小时" % (
        f, hours, n, 2 * hours / f))
    f = (93 / 60) ** 2.7 * math.exp(0.79 / KB * (1 / 298.15 - 1 / 313.15))
    print("  湿热：40 °C、93 %% 对 25 °C、60 %%（Peck 模型，指数 2.7、0.79 eV）→ %.0f 倍；56 天相当于 %.1f 年" % (f, 56 * f / 365))


# ---------- 结垢和电磁炉 ----------
def fouling():
    print("\n四、两半读数差发现不了的结垢（孔半径 3 mm，孔壁均匀长一层）")
    for t in (0.015, 0.05, 0.1, 0.2):
        e = 100 * (1 - (1 - t / 3) ** 2)
        print("  厚 %.3f mm：两半同时偏低 %.1f %%，1 %% 的汤会读成 %.2f %%；加盐前后的比值不变" % (t, e, 1 - e / 100))
    print("  环和塑料的缝：外径 8 mm 的钢环升温 75 °C，PEEK 比钢多胀 %.3f mm（膨胀系数 47 和 16 ppm/°C，手册常用值，未核）" % (8 * 31e-6 * 75))
    v = 2 * math.pi * 25e3 * 100e-6 * 1e-4 * 1000
    print("  电磁炉：25 kHz、100 µT 穿过 1 平方厘米的引线环 → 感应 %.1f mV；而 1 mA 激励、36 欧的信号是 36 mV" % v)


# ---------- 错而不自知 ----------
def silent():
    print("\n五、错而不自知（出现次数是假设，发现率是目标，见 docs/fmea.csv）")
    with open(FMEA, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    item = []
    for r in rows:
        rate, det = float(r["每千次出现_假设"]), float(r["发现率_目标"])
        item.append((rate * (1 - det), r["编号"], r["怎么坏"], rate, int(r["严重度1-5"])))
    kinds = {k: sum(r["机器能否发现"] == k for r in rows) for k in ("能", "部分", "不能")}
    print("  共 %d 条：能发现 %d，部分 %d，不能 %d" % (len(rows), kinds["能"], kinds["部分"], kinds["不能"]))
    total = {}
    raw = {}
    for s, k, _, rate, _ in item:
        g = k.split("-")[0]
        total[g] = total.get(g, 0) + s
        raw[g] = raw.get(g, 0) + rate
    for g in total:
        print("  %s：每千次出问题 %.0f 次，其中没被发现 %.1f 次" % (g, raw[g], total[g]))
    p1 = total["P1"] + total["R1"] + total["U"]
    print("  只用探头时合计（P1+R1+U）每千次 %.1f 次；目标是 ≤ 1 次" % p1)
    print("  没被发现次数最多的 8 条：")
    for s, k, name, rate, sev in sorted(item, reverse=True)[:8]:
        print("    %s %s：%.1f 次/千次（严重度 %d）" % (k, name, s, sev))


# ---------- 食物安全 ----------
def food():
    print("\n六、带进下一道菜的量（没有冲洗）")
    head = math.pi * 13 * 30 + math.pi * 6 * 30 + 2 * math.pi / 4 * (13 ** 2 - 6 ** 2)
    col = 4 * 0.05 / (1000 * 9.8 * 0.003) * 1000    # 直管里挂得住的液柱高度，表面张力 0.05 N/m
    plug = math.pi * 9 * min(col, 30)
    print("  头部湿表面 %.0f mm²；管里最多挂住 %.1f mm 高的液柱，约 %.0f µL" % (head, col, plug))
    for name, h in (("清汤", 0.02), ("稠酱", 0.2)):
        v = head * h + plug
        mg = v * 0.05
        print("  %s（膜厚 %.2f mm）：带出 %.0f µL；若含 5 %% 花生蛋白就是 %.0f mg，是 0.2 mg 参考剂量的 %.0f 倍" % (name, h, v, mg, mg / 0.2))
    cup = math.pi * 12 ** 2 * 32 / 1000 - math.pi / 4 * (13 ** 2 - 6 ** 2 + 6 ** 2) * 30 / 1000
    print("  没有深汤的菜：内径 24 mm 小杯、液面 32 mm，要舀 %.0f mL" % cup)
    print("  小零件筒（直径 31.7、斜口深 25.4–57.1 mm）：最初的 30×26×6，%s" % ("整个放得进去" if fits(30, 26, 6) else "放不进去"))
    print("  现在的 62×26×6：怎么斜放都至少要 %.1f mm 深，筒最深处只有 %.1f mm，放不进去" % tilt(62, 26, 6))
    for size in ((60, 26, 6), (33, 33, 6)):
        print("    改成 %d×%d×%d：%s" % (size + ("放得进去" if fits(*size) else "放不进去",)))


def fits(length, w, t, dia=31.7, lo=25.4, hi=57.1):
    """板状物竖着放进斜口筒，靠深的一侧；倾斜放入没有算，所以“放不进去”要留余量并实测。"""
    r = dia / 2
    if w >= dia:
        return False
    out = math.sqrt(r ** 2 - (w / 2) ** 2)          # 板外侧面离轴线最远处
    inner = out - t
    depth = lo + (inner + r) / dia * (hi - lo)      # 板内侧面处的筒深
    return length <= depth


# ---------- 产量、耗材、出厂检验、试制台数、成本 ----------
def output():
    print("\n七、工业版的产量和耗材")
    for name, sec, par in (("只测探头", 45, 1), ("探头 + 胶囊（2 个工位）", 180, 2), ("探头 + 胶囊 + 气味", 180, 1)):
        n = 16 * 3600 * 0.8 / sec * par
        print("  %s：每份 %d 秒，每天 16 小时、可用率 80 %% → %.0f 份/天" % (name, sec / par, n))
    for life in (50, 100):
        print("  捕集膜能用 %d 次：200 份全闻（每份配一次参照）每天换 %.1f 个滤头；只闻 40 批各 1 份，每天 %.1f 个" % (life, 400 / life, 80 / life))
    print("\n八、出厂检验（单班，每年 250 天 × 8 小时，工位利用率 85 %）")
    for name, sec in (("P1 探头", 80), ("G1 滤头", 45), ("R1 机身", 180)):
        print("  %s：每件 %3d 秒 → 每工位每年 %6.0f 件" % (name, sec, 250 * 8 * 3600 * 0.85 / sec))
    lot = 5000
    k = n_zero(0.95, 0.95) + 20
    print("  C1 胶囊：逐颗拍照和量干态；每批 %d 颗抽 %d 颗真测（%d 颗查不良，20 颗定标定数）= %.1f %%" % (lot, k, k - 20, 100 * k / lot))
    print("  20 颗定标：若单颗差 5 %%，批平均数的 95 %% 误差是 ±%.1f %%" % (2.093 * 5 / math.sqrt(20)))
    y = 0.95 ** 4
    print("  四个件各 95 %% 良率、不先测就组装：整套只有 %.0f %%" % (100 * y))
    print("\n九、设计验证（DVT）要多少件")
    r1 = {"跌落": n_zero(0.9, 0.9), "电路寿命": n_zero(0.9, 0.95, 2), "湿热": n_zero(0.9, 0.95, 2), "干扰和自检": 5}
    p1 = {"冷热循环后拉脱": 30, "洗碗机": n_zero(0.9, 0.95, 2), "清洗残留": n_zero(0.9, 0.9)}
    print("  R1 机身 %d 台：%s" % (sum(r1.values()), "，".join("%s %d" % kv for kv in r1.items())))
    print("  P1 探头 %d 支：%s" % (sum(p1.values()), "，".join("%s %d" % kv for kv in p1.items())))


def cost():
    print("\n十、成本推算（元；输入全是假设，未询价）")
    # 名称：(物料低, 物料高, 工时和检验, 良率, 开模和工装, 摊到多少件)
    items = {
        "P1 探头头部（年产 1 万）": (12, 25, 6, 0.95, 250000, 20000),
        "G1 滤头（年产 2 万）": (10, 22, 4, 0.92, 300000, 40000),
        "R1 日常版机身（年产 5 千）": (260, 420, 45, 0.97, 600000, 10000),
        "工业版整机（年产 200 台）": (9000, 16000, 2500, 0.98, 500000, 400),
    }
    for name, (lo, hi, lab, y, tool, n) in items.items():
        a, b = ((m + lab) / y + tool / n for m in (lo, hi))
        print("  %s：%s – %s" % (name, money(a), money(b)))
    print("  C1 胶囊：见 calc/observe.py 第十一节（逐项估）")


def tilt(a, b, c, d=31.7, h=57.1):
    """长 a 的板（b 宽 c 厚）斜着放：直径 d、深 h（按最深一侧算，偏宽松）里最少要多深。"""
    t = np.radians(np.linspace(0, 45, 901))
    best = 1e9
    for w, k in ((c, b), (b, c)):               # w 在倾斜平面内，k 垂直于它
        room = math.sqrt(d * d - k * k)
        ok = a * np.sin(t) + w * np.cos(t) <= room
        if ok.any():
            best = min(best, float((a * np.cos(t) + w * np.sin(t))[ok].min()))
    return best, h


def money(x):
    return "%.1f" % x if x < 100 else "%.0f" % (round(x / 10) * 10)


def main():
    stats()
    accel(profile())
    fouling()
    silent()
    food()
    output()
    cost()


if __name__ == "__main__":
    main()
