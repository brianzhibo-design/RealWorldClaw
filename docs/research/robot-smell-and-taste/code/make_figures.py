"""Draws the data and simulation figures of the paper from the JSON files in results/, in Chinese and English.

Usage: python make_figures.py results_dir figures_dir
"""

import json, os, sys
import numpy as np
import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt

SRC, OUT = sys.argv[1:3] if len(sys.argv) > 2 else ("../results", "../figures")
J = {k: json.load(open(os.path.join(SRC, k + ".json"))) for k in ("mox_drift", "trap_release", "taste_strip", "fusion", "review_checks")}
BLUE, ORANGE, AQUA, INK, SOFT, LINE = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#d9d9d9"
RAMP = ["#ffffff", "#e6f1fe", "#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced", "#257de0"]
plt.rcParams.update(
    {
        "font.family": "Noto Sans CJK SC",
        "font.size": 7.6,
        "axes.titlesize": 8.2,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.labelsize": 7.6,
        "axes.edgecolor": "#999999",
        "axes.linewidth": 0.6,
        "xtick.color": SOFT,
        "ytick.color": SOFT,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.major.size": 2.5,
        "ytick.major.size": 2.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "text.color": INK,
        "axes.labelcolor": SOFT,
        "pdf.fonttype": 3,
        "axes.titlepad": 7,
        "axes.unicode_minus": False,
    }
)
CM = 1 / 2.54


def dot(ax, x, y, c, **k):
    ax.plot(x, y, "o", ms=5.2, color=c, mec="white", mew=0.9, zorder=5, clip_on=False, **k)


def save(f, name, z):
    f.savefig(os.path.join(OUT, "%s_%s.pdf" % (name, "zh" if z else "en")), bbox_inches="tight", pad_inches=0.03)
    plt.close(f)


def drift(z):
    T = (lambda a, b: a) if z else (lambda a, b: b)
    D = J["mox_drift"]
    f, ax = plt.subplots(2, 2, figsize=(16 * CM, 12.6 * CM))
    f.subplots_adjust(hspace=0.62, wspace=0.42)
    a = ax[0, 0]
    m = [1.5, 6.5, 12, 14.5, 16, 18.5, 21, 22.5, 27, 36]
    A = np.array([D["accuracy"][k] for k in ("SVM", "LDA", "kNN", "LogReg")])
    r = [q for q in D["recalibration"] if q["k"] == 10][0]["acc"]
    for v in A:
        a.plot(m, v, color="#c9c9c9", lw=0.8)
    a.plot(m, A.mean(0), color=ORANGE, lw=1.6)
    a.plot(m[1:], r, color=BLUE, lw=1.6)
    a.set_ylim(0, 104)
    a.set_xlim(0, 37)
    a.set_xticks([0, 6, 12, 18, 24, 30, 36])
    a.set_yticks([0, 25, 50, 75, 100])
    a.grid(axis="y", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_xlabel(T("使用月数", "months in use"))
    a.set_ylabel(T("认对六种气体的比例（%）", "six gases recognised (%)"))
    a.set_title(T("a  不重新标定，越来越认不准", "a  Without recalibration, recognition fades"))
    a.text(
        35.8,
        r[-1] - 6,
        T("每阶段每种气体\n重测 10 次", "10 new sniffs\nper gas"),
        ha="right",
        va="top",
        color=INK,
        fontsize=6.8,
        linespacing=1.25,
    )
    a.text(
        1.2,
        5,
        T("只用头两个月训练\n（灰线：四种算法）", "trained on\nmonths 1–2 only\n(grey: four\nalgorithms)"),
        ha="left",
        va="bottom",
        color=INK,
        fontsize=6.8,
        linespacing=1.25,
    )
    a = ax[0, 1]
    G = D["reference"]["table"]
    nm = dict(ethanol="乙醇", ethylene="乙烯", ammonia="氨", acetaldehyde="乙醛", acetone="丙酮", toluene="甲苯")
    for i, g in enumerate(G):
        y = len(G) - 1 - i
        o = sorted(g["others"].values())
        a.plot([o[0], o[-1]], [y, y], color=ORANGE, lw=1.1, alpha=0.55, zorder=2)
        a.plot(o, [y] * len(o), "|", color=ORANGE, ms=6, mew=1.2, zorder=3)
        dot(a, g["none"], y, "#8c8c8c")
        dot(a, g["same"]["3"], y, BLUE)
    a.set_yticks(range(len(G)))
    a.set_yticklabels([T(nm[g["target"]], g["target"]) for g in G][::-1], color=INK)
    a.set_xscale("log")
    a.set_xlim(1, 18)
    a.set_xticks([1, 1.5, 2, 3, 5, 10])
    a.set_xticklabels(["1", "1.5", "2", "3", "5", "10"])
    a.minorticks_off()
    a.grid(axis="x", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_ylim(-0.6, len(G) + 0.35)
    y = len(G) - 0.1
    u, v, w = T((1.12, 2.5, 5.6), (1.06, 2.2, 6.0))
    dot(a, u, y, BLUE)
    a.text(u * 1.07, y, T("同种气体", "same gas"), va="center", fontsize=6.6)
    dot(a, v, y, "#8c8c8c")
    a.text(v * 1.07, y, T("无参照", "no reference"), va="center", fontsize=6.6)
    a.plot([w, w * 1.15], [y, y], color=ORANGE, lw=1.3)
    a.text(w * 1.22, y, T("别的气体", "other gas"), va="center", fontsize=6.6)
    a.set_xlabel(T("浓度读数差多少倍（1 为准确）", "concentration off by a factor of (1 = exact)"))
    a.set_title(T("b  参照必须是同一种气体", "b  The reference must be the same gas"))
    a = ax[1, 0]
    R = D["reference_age"][:5]  # the sixth entry pools all older references
    U = D["units"]["arrays that were never calibrated"]
    lab = ["0", "1–3", "3–8", "8–15", "15–35"]
    for i, q in enumerate(R):
        c = BLUE if i == 0 else ORANGE
        a.plot([i, i], [q["q25"], q["q75"]], color=c, lw=1.6, alpha=0.55)
        dot(a, i - 0.3, q["none"], "#8c8c8c")
        dot(a, i, q["median"], c)
        a.text(i + 0.16, q["median"], "%.2f" % q["median"], va="center", fontsize=6.8)
    a.plot([5.5, 5.5], [U["q25"], U["q75"]], color=BLUE, lw=1.6, alpha=0.55)
    dot(a, 5.5, U["same_gas"], BLUE)
    a.text(5.66, U["same_gas"], "%.2f" % U["same_gas"], va="center", fontsize=6.8)
    a.axvline(4.78, color=LINE, lw=0.7)
    a.set_xlim(-0.45, 6.25)
    a.set_ylim(1, 3.05)
    a.set_xticks(list(range(5)) + [5.5])
    a.set_xticklabels(lab + ["0"])
    a.set_xlabel(T("参照放了几个月", "age of the reference (months)"))
    a.set_ylabel(T("读数差多少倍", "off by a factor of"))
    a.grid(axis="y", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_title(T("c  参照放一个月以上，等于没有", "c  An old reference is as bad as none"))
    dot(a, -0.2, 2.9, "#8c8c8c")
    a.text(0, 2.9, T("同一批样本，无参照", "same cases, no reference"), va="center", fontsize=6.6)
    a.text(
        5.52,
        2.02,
        T("从未标定\n的同型\n阵列", "never\ncalibrated\narrays"),
        ha="center",
        va="top",
        fontsize=6.6,
        linespacing=1.2,
    )
    a = ax[1, 1]
    S = D["same_or_different"]
    keys = ("fresh, same campaign", "stored, campaign before", "stored, months 1-2")
    w = 0.34
    for i, k in enumerate(keys):
        v = S["16 sensors, " + k]
        for j, (q, c) in enumerate(((v["gas"], BLUE), (v["x2"], AQUA))):
            a.bar(i + (j - 0.5) * (w + 0.03), 100 * q, w, color=c, zorder=3)
            a.text(i + (j - 0.5) * (w + 0.03), 100 * q + 2, "%.0f" % (100 * q), ha="center", fontsize=6.8)
    a.set_xticks(range(3))
    a.set_xticklabels(
        [T("当场闻", "fresh"), T("上一阶段闻的", "one campaign\nearlier"), T("头两个月闻的", "from\nmonths 1–2")]
    )
    a.set_xlabel(T("三次参照是什么时候闻的", "when the three reference sniffs were taken"))
    a.set_ylim(0, 118)
    a.set_yticks([0, 25, 50, 75, 100])
    a.grid(axis="y", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_ylabel(T("发现不同的比例（%）", "difference noticed (%)"))
    a.set_title(T("d  “和合格样品一样吗”（误报 10%）", "d  Same as approved? (10% false alarms)"))
    a.add_patch(plt.Rectangle((0.62, 106), 0.13, 7, color=BLUE, lw=0))
    a.text(0.8, 109.3, T("换了气体", "other gas"), va="center", fontsize=6.8)
    a.add_patch(plt.Rectangle((1.55, 106), 0.13, 7, color=AQUA, lw=0))
    a.text(1.73, 109.3, T("量差一倍", "amount ×2"), va="center", fontsize=6.8)
    save(f, "drift", z)


def trap(z):
    T = (lambda a, b: a) if z else (lambda a, b: b)
    D = J["trap_release"]
    f, ax = plt.subplots(1, 2, figsize=(16 * CM, 5.9 * CM), gridspec_kw=dict(width_ratios=[1.12, 1]))
    f.subplots_adjust(wspace=0.62)
    a = ax[0]
    C = D["curve"]
    a.plot(C["T"], C["aged"], color=ORANGE, lw=1.6)
    a.plot(C["T"], C["fresh"], color=BLUE, lw=1.6)
    a.set_xlim(70, 285)
    a.set_ylim(0, 1.24)
    a.set_yticks([])
    a.spines["left"].set_visible(False)
    for t, n in zip(
        C["tops"]["fresh"],
        (
            T("丁二酮\n奶油香", "diacetyl\nbutter"),
            T("2-乙酰吡咯啉\n米饭香", "2-acetyl-1-\npyrroline\nrice"),
            T("香兰素\n香草", "vanillin\nvanilla"),
        ),
    ):
        h = np.interp(t, C["T"], C["fresh"])
        a.text(t, h + 0.035, n, ha="center", va="bottom", fontsize=6.6, linespacing=1.2)
    a.set_xlabel(T("释放温度（°C）", "release temperature (°C)"))
    a.set_title(T("a  老化后，峰的位置只移约 4 °C", "a  After ageing, peaks move by ~4 °C"))
    for lab, k, t, c, h in (
        (T("新", "new"), "fresh", 247, BLUE, 0.66),
        (T("老化后", "aged"), "aged", 243, ORANGE, 0.34),
    ):
        a.annotate(
            lab,
            (t, np.interp(t, C["T"], C[k])),
            (264, h),
            fontsize=6.8,
            va="center",
            arrowprops=dict(arrowstyle="-", color=c, lw=0.8),
        )
    a = ax[1]
    Q = D["dofs"]
    rows = (
        ("1 sensor", T("1 个传感器", "1 sensor")),
        ("4 sensors, four types", T("4 个传感器", "4 sensors")),
        ("16 sensors, four types", T("16 个传感器", "16 sensors")),
        ("trap + 1 sensor", T("捕集升温＋1 个", "trap + 1 sensor")),
        ("trap + 4 sensors", T("捕集升温＋4 个", "trap + 4 sensors")),
    )
    for i, (k, n) in enumerate(rows):
        y = len(rows) - 1 - i
        v = Q[k]
        c = BLUE if "trap" in k else "#b5b5b5"
        a.barh(y, v["0.1"][0], 0.52, color=c, zorder=3)
        a.plot([v["0.4"][0], v["0.0"][0]], [y, y], color=INK, lw=0.9, zorder=4)
        a.text(max(v["0.1"][0], v["0.0"][0]) + 0.25, y, "%.1f" % v["0.1"][0], va="center", fontsize=7)
    a.set_yticks(range(len(rows)))
    a.set_yticklabels([n for _, n in rows][::-1], color=INK)
    a.set_xlim(0, 10)
    a.set_xticks([0, 2, 4, 6, 8])
    a.grid(axis="x", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_xlabel(T("12 种气味里能分出的独立量", "independent quantities out of 12 odorants"))
    a.set_title(T("b  分开来测，胜过堆传感器", "b  Separation beats more sensors"))
    save(f, "trap", z)


def taste(z):
    T = (lambda a, b: a) if z else (lambda a, b: b)
    D, F = J["taste_strip"], J["fusion"]
    f, ax = plt.subplots(1, 3, figsize=(16 * CM, 5.7 * CM), gridspec_kw=dict(width_ratios=[1, 1, 1]))
    f.subplots_adjust(wspace=0.42)
    a = ax[0]
    M = (
        ("conductivity, best calibration on 1500 dishes", T("电导", "conductivity")),
        ("Na|AgCl pair alone", T("钠|氯化银", "Na|AgCl")),
        ("+ glutamate enzyme", T("＋谷氨酸酶", "+ enzyme")),
        ("+ enzyme and K electrode", T("＋钾电极", "+ K electrode")),
    )
    for i, (k, n) in enumerate(M):
        y = len(M) - 1 - i
        p, q = D["assumed noise"]["salt"][k]["p90"], D["low-sodium salt, 30 % KCl"]["salt"][k]["p90"]
        a.plot([p, q], [y, y], color=LINE, lw=1.2, zorder=1)
        dot(a, q, y, ORANGE)
        dot(a, p, y, BLUE)
    a.set_yticks(range(4))
    a.set_yticklabels([n for _, n in M][::-1], color=INK)
    a.set_xlim(0, 0.78)
    a.set_ylim(-0.5, 4.1)
    a.set_xticks([0, 0.2, 0.4, 0.6])
    a.grid(axis="x", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_xlabel(T("盐误差（百分点，90% 以内）", "salt error (points, 90% within)"))
    a.set_title(T("a  不认识的菜", "a  Unknown dish"))
    dot(a, 0.04, 3.85, BLUE)
    a.text(0.075, 3.85, T("普通盐", "table salt"), va="center", fontsize=6.6)
    dot(a, 0.4, 3.85, ORANGE)
    a.text(0.435, 3.85, T("低钠盐", "low-sodium"), va="center", fontsize=6.6)
    a = ax[1]
    K = F["known_step"]
    x = [0, 10, 30]
    u, v = (
        [K[k]["absolute"]["p90"] for k in ("0.0", "0.1", "0.3")],
        [K[k]["probe_step"]["p90"] for k in ("0.0", "0.1", "0.3")],
    )
    a.plot(x, u, color=ORANGE, lw=1.6)
    a.plot(x, v, color=BLUE, lw=1.6)
    [dot(a, p, q, ORANGE) for p, q in zip(x, u)]
    [dot(a, p, q, BLUE) for p, q in zip(x, v)]
    a.set_xlim(-1.5, 33)
    a.set_ylim(0, 0.78)
    a.set_xticks(x)
    a.set_yticks([0, 0.2, 0.4, 0.6])
    a.grid(axis="y", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_xlabel(T("探头灵敏度漂移（%）", "unknown probe drift (%)"))
    a.set_ylabel(T("盐误差（百分点）", "salt error (points)"))
    a.set_title(T("b  加盐前后各测一次", "b  Before and after salting"))
    a.text(17, 0.55, T("靠出厂\n标定", "factory\ncalibration"), ha="right", va="center", fontsize=6.8, linespacing=1.2)
    a.text(31, 0.105, T("靠机器人自己加的盐", "robot's own salt step"), ha="right", va="center", fontsize=6.8)
    a = ax[2]
    I = F["ingredients"]
    x = [4, 8, 15, 25]
    k = ("0.04", "0.08", "0.15", "0.25")
    u, v = [100 * I[q]["conductivity probe"] for q in k], [100 * I[q]["strip with glutamate enzyme"] for q in k]
    a.plot(x, u, color=BLUE, lw=1.6)
    a.plot(x, v, color=AQUA, lw=1.6)
    [dot(a, p, q, BLUE) for p, q in zip(x, u)]
    [dot(a, p, q, AQUA) for p, q in zip(x, v)]
    a.set_xlim(2, 27)
    a.set_ylim(0, 13)
    a.set_xticks(x)
    a.set_yticks([0, 4, 8, 12])
    a.grid(axis="y", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_xlabel(T("其他配料的波动（%）", "spread of other ingredients (%)"))
    a.set_ylabel(T("盐误差（相对 %）", "salt error (relative %)"))
    a.set_title(T("c  和合格那份比", "c  Against an approved portion"))
    a.text(17.5, 10.6, T("电导探头", "probe"), ha="right", fontsize=6.8)
    a.text(26, 5.2, T("一次性试片", "strip"), ha="right", fontsize=6.8)
    save(f, "taste", z)


def senses(z):
    F = J["fusion"]
    R = list(F["mistakes"].items())
    V = 100 * np.array([v for _, v in R] + [F["mistakes_mean"]])
    zr = (
        "盐多放一半",
        "少放四成盐",
        "错用低钠盐",
        "误加 2% 的糖",
        "多一勺醋",
        "多 0.4% 味精",
        "多兑四分之一的水",
        "七种平均",
    )
    er = (
        "salt +50%",
        "salt −40%",
        "low-sodium salt used",
        "2% sugar added",
        "extra vinegar",
        "0.4% glutamate added",
        "watered down by 25%",
        "mean of the seven",
    )
    zc = ("电导", "钠试片", "pH", "酸滴定", "谷氨酸酶", "折光", "任一报警", "联合判断")
    ec = (
        "conduc-\ntivity",
        "sodium\nstrip",
        "pH",
        "acid\ntitration",
        "glutamate\nenzyme",
        "refractive\nindex",
        "any one\nof them",
        "joint\ntest",
    )
    f, a = plt.subplots(figsize=(15.2 * CM, 7.0 * CM))
    cm = matplotlib.colors.LinearSegmentedColormap.from_list("b", RAMP)
    xs = [0, 1, 2, 3, 4, 5, 6.25, 7.25]
    ys = [0, 1, 2, 3, 4, 5, 6, 7.25]
    for i in range(V.shape[0]):
        for j in range(V.shape[1]):
            v = V[i, j]
            a.add_patch(plt.Rectangle((xs[j] + 0.02, ys[i] + 0.03), 0.96, 0.94, color=cm(v / 100), lw=0))
            a.text(
                xs[j] + 0.5,
                ys[i] + 0.52,
                "%.0f" % v,
                ha="center",
                va="center",
                fontsize=7.4,
                color="white" if v > 72 else INK,
            )
    a.set_xlim(0, 8.3)
    a.set_ylim(8.3, 0)
    a.set_xticks([x + 0.5 for x in xs])
    a.set_xticklabels(zc if z else ec, color=INK, fontsize=7)
    a.xaxis.tick_top()
    a.set_yticks([y + 0.5 for y in ys])
    a.set_yticklabels(zr if z else er, color=INK)
    a.tick_params(length=0)
    [s.set_visible(False) for s in a.spines.values()]
    save(f, "senses", z)


def column(z):
    T = (lambda a, b: a) if z else (lambda a, b: b)
    D = J["review_checks"]
    f = plt.figure(figsize=(16 * CM, 6.6 * CM))
    g = f.add_gridspec(2, 3, width_ratios=[1.15, 0.9, 0.72], wspace=0.66, hspace=0.4, left=0.02, right=0.84)
    W = (
        ("trap ramp + 1 MOX", BLUE, T("捕集升温＋1 个 MOX", "trap ramp + 1 MOX")),
        ("column, fast oven, flow-through PID", AQUA, T("再加 1 米短柱＋PID", "plus 1 m column + PID")),
    )
    for i, (k, c, n) in enumerate(W):
        a = f.add_subplot(g[i, 0])
        E = D["example"][k]
        a.fill_between(E["t"], E["y"], color=c, alpha=0.18, lw=0)
        a.plot(E["t"], E["y"], color=c, lw=1.1)
        a.set_xlim(0, 62 if i == 0 else 32)
        a.set_ylim(0, 1.3)
        a.set_yticks([])
        a.spines["left"].set_visible(False)
        a.text(0, 1.3, n + T("：看得到 %d 个峰", ": %d peaks") % E["peaks"], ha="left", va="top", fontsize=6.6)
        if i:
            a.set_xlabel(T("升温开始后的时间（秒）", "time after heating starts (s)"))
        else:
            a.set_title(T("a  同一份 50 种气味的混合物", "a  The same mixture of 50 odours"))
    a = f.add_subplot(g[:, 1])
    M = D["mixtures"]["50"]
    rows = (
        ("trap ramp + 1 MOX", BLUE, T("捕集升温", "trap ramp")),
        ("column, fast oven, flow-through PID", AQUA, T("短柱\n微型流通池", "column,\nmicro cell")),
        ("column, fast oven, shop PID swept with air", ORANGE, T("短柱\n现成 PID", "column,\nshop PID")),
        ("column, slow oven, shop PID swept with air", ORANGE, T("短柱慢升温\n现成 PID", "slow column,\nshop PID")),
    )
    for i, (k, c, n) in enumerate(rows):
        y = len(rows) - 1 - i
        a.barh(y, M[k][0], 0.56, color=c, alpha=0.32, zorder=2)
        a.barh(y, M[k][1], 0.56, color=c, zorder=3)
        a.text(M[k][0] + 0.5, y, "%.0f" % M[k][0], va="center", fontsize=7)
        if M[k][1] >= 3:
            a.text(M[k][1] - 0.4, y, "%.0f" % M[k][1], va="center", ha="right", fontsize=7, color=INK)
    a.set_yticks(range(len(rows)))
    a.set_yticklabels([r[2] for r in rows][::-1], color=INK, linespacing=1.15)
    a.set_xlim(0, 20)
    a.set_xticks([0, 5, 10, 15])
    a.grid(axis="x", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_xlabel(T("峰数（深色：基本是单一分子）", "peaks (dark: one compound)"))
    a.set_title(T("b  看得到几个峰", "b  Visible peaks"))
    a = f.add_subplot(g[:, 2])
    m = [10, 20, 50, 100]
    L = (
        ("column, fast oven, flow-through PID", AQUA, T("短柱＋PID", "column + PID")),
        ("trap ramp + 4 MOX", "#1b5fae", T("捕集升温＋4 个 MOX", "trap ramp + 4 MOX")),
        ("trap ramp + 1 MOX", BLUE, T("捕集升温＋1 个 MOX", "trap ramp + 1 MOX")),
        ("16 MOX, no separation", "#8c8c8c", T("16 个 MOX 直接测", "16 MOX, direct")),
    )
    for k, c, n in L:
        v = [100 * D["mixtures"][str(q)][k][2] for q in m]
        a.plot(m, v, color=c, lw=1.5)
        [dot(a, p, q, c) for p, q in zip(m, v)]
        a.text(125, v[-1] + dict(((L[2][0], 1.2), (L[3][0], -1.6))).get(k, 0), n, fontsize=6.6, va="center")
    a.set_xscale("log")
    a.set_xlim(9, 112)
    a.set_xticks(m)
    a.set_xticklabels([str(q) for q in m])
    a.minorticks_off()
    a.set_ylim(0, 80)
    a.set_yticks([0, 20, 40, 60])
    a.grid(axis="y", color=LINE, lw=0.5)
    a.set_axisbelow(True)
    a.set_xlabel(T("混合物里的气味种数", "odours in the mixture"))
    a.set_ylabel(T("发现率（%）", "noticed (%)"))
    a.set_title(T("c  其中一种变成 3 倍", "c  One of them becomes ×3"))
    save(f, "column", z)


for z in (True, False):
    drift(z)
    trap(z)
    column(z)
    trap(z)
    taste(z)
    senses(z)
print("wrote", sorted(os.listdir(OUT)))
