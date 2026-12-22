"""P1 探头的电极结构：外露四环和“管内七环”哪种靠得住。轴对称有限体积法（需要 numpy、scipy）。

单位 mm；电极常数 K 的单位是 1/cm，读到的液体电阻 = K / 电导率。
外露四环：电场伸到外面，靠近碗壁就偏。
管内七环：环嵌在直通管的内壁，顺序 G V V I V V G。两端的 G 接在一起，电位相同，电场出不了管子；
上下两半各读一个电压，正常时相等，不等就说明有气泡、渣或结垢。
四个电压环只有 0.5 mm 宽：环是金属，会把旁边的电流“抄近路”带过去，环越窄、抄得越少，沾油膜或表面电容变化时读数就越稳。
"""
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sl

BELOW, OVER = 15.0, 5.0     # 头部下方、上方的液体
TUBE = dict(ri=3.0, ro=6.5, head=30.0, ring=1.5, vring=0.5, pitch=4.0)


def field(liq, r, z, electrodes, metal=False, sigma=None, film=0.0, tie=None):
    """electrodes：[(r 下标, 'in'/'out', z 下界, z 上界, 电极号)]；返回 解电位(各电极) 的函数 run(drive)。film：接触电阻率 ohm·mm2 × 电导率。"""
    rc, zc = (r[1:] + r[:-1]) / 2, (z[1:] + z[:-1]) / 2
    nr, nz, h = len(rc), len(zc), z[1] - z[0]
    sig = np.ones((nr, nz)) if sigma is None else sigma
    n = int(liq.sum())
    idx = -np.ones((nr, nz), int)
    idx[liq] = np.arange(n)
    ne = 1 + max(e[4] for e in electrodes)
    pot = n + ne
    rows, cols, vals = [], [], []

    def link(p, q, g):
        p, q, g = np.broadcast_arrays(p, q, g)
        p, q, g = np.atleast_1d(p), np.atleast_1d(q), np.atleast_1d(g)
        rows.extend((p, q, p, q))
        cols.extend((p, q, q, p))
        vals.extend((g, g, -g, -g))

    def mean(a, b):
        return 2 * a * b / (a + b)

    m = liq[1:] & liq[:-1]
    g = (2 * np.pi * r[1:-1] * h / np.diff(rc))[:, None] * mean(sig[1:], sig[:-1])
    link(idx[:-1][m], idx[1:][m], g[m])
    m = liq[:, 1:] & liq[:, :-1]
    area = np.pi * (r[1:] ** 2 - r[:-1] ** 2)
    link(idx[:, :-1][m], idx[:, 1:][m], (area[:, None] / h * mean(sig[:, 1:], sig[:, :-1]))[m])
    for i, lo, hi, face, k in electrodes:
        sel = (zc > lo) & (zc < hi) & liq[i]
        d = abs(face - rc[i])
        fm = film[k] if isinstance(film, dict) and k in film else 0.0
        link(idx[i, sel], n + k, 2 * np.pi * face * h / (d / sig[i, sel] + fm))
    if metal:
        link(idx[-1][liq[-1]], pot, 2 * np.pi * r[-1] * h / (r[-1] - rc[-1]))
        link(idx[:, 0][liq[:, 0]], pot, (area / (h / 2))[liq[:, 0]])
    if tie:
        link(n + tie[0], n + tie[1], 1e6)               # 两个环在头部里用导线接在一起
    rows.append([pot])
    cols.append([pot])
    vals.append([1e-9])
    mat = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(pot + 1, pot + 1))

    def run(source, sink):
        b = np.zeros(pot + 1)
        b[n + source] = 1.0
        keep = np.arange(pot + 1) != n + sink
        x = np.zeros(pot + 1, mat.dtype)
        x[keep] = sl.spsolve(mat[keep][:, keep].tocsc(), b[keep])
        return x[n:n + ne]
    return run


def grid(edges, wall, h):
    r = [0.0]
    for e in edges:
        k = max(1, int(round((e - r[-1]) / h)))
        r += list(np.linspace(r[-1], e, k + 1)[1:])
    d = h
    while r[-1] < wall - 1e-9:
        r.append(min(wall, r[-1] + d))
        d *= 1.12
    return np.array(r)


def outside(wall=60.0, metal=False, h=0.5):
    """外露四环：头部半径 4、长 26，环宽 2、间隔 2。"""
    r = grid([4.0], wall, h)
    z = np.arange(-BELOW, 26 + OVER + h / 2, h)
    rc, zc = (r[1:] + r[:-1]) / 2, (z[1:] + z[:-1]) / 2
    liq = np.ones((len(rc), len(zc)), bool)
    liq[np.ix_(rc < 4, zc > 0)] = False
    i = int(np.argmax(rc > 4))
    v = field(liq, r, z, [(i, 5 + 4 * k, 7 + 4 * k, 4.0, k) for k in range(4)], metal)(0, 3)
    return 10 * (v[1] - v[2])


def tube(wall=60.0, metal=False, h=0.125, blob=None, film=None, t=TUBE):
    """管内七环。blob：(z, 高, 占截面比例) 的绝缘异物贴在管中心；film：{电极号: 接触层}，可以是复数（表面电容）。返回 (上半 K, 下半 K, I 环到 G 环的 K)。"""
    r = grid([t["ri"], t["ro"]], wall, h)
    z = np.arange(-BELOW, t["head"] + OVER + h / 2, h)
    rc, zc = (r[1:] + r[:-1]) / 2, (z[1:] + z[:-1]) / 2
    liq = np.ones((len(rc), len(zc)), bool)
    liq[np.ix_((rc > t["ri"]) & (rc < t["ro"]), (zc > 0) & (zc < t["head"]))] = False
    if blob:
        zb, hb, frac = blob                         # 占截面的比例按网格取整，用 blob_area 查实际值
        liq[np.ix_(rc < t["ri"] * np.sqrt(frac), np.abs(zc - zb) < hb / 2)] = False
    i = int(np.argmin(np.abs(r - t["ri"]))) - 1
    mid = t["head"] / 2
    # 电极号：0=下端 G 1=V下外 2=V下内 3=I 4=V上内 5=V上外 6=上端 G（0 和 6 用导线相连）
    where = [(-3, 0), (-2, 1), (-1, 2), (0, 3), (1, 4), (2, 5), (3, 6)]
    half = {p: (t["ring"] if p in (-3, 0, 3) else t["vring"]) / 2 for p, _ in where}
    el = [(i, mid + p * t["pitch"] - half[p], mid + p * t["pitch"] + half[p], t["ri"], k) for p, k in where]
    v = field(liq, r, z, el, metal, film=film or 0.0, tie=(0, 6))(3, 0)
    return 10 * (v[4] - v[5]), 10 * (v[2] - v[1]), 10 * v[3]


def blob_area(frac, h=0.125, t=TUBE):
    r = grid([t["ri"]], t["ri"], h)
    rc = (r[1:] + r[:-1]) / 2
    return float(r[1:][rc < t["ri"] * np.sqrt(frac)].max() / t["ri"]) ** 2


def pct(a, b):
    return 100 * (abs(a) / abs(b) - 1)


def main():
    print("一、外露四环（昨天草图里的样子）")
    k0 = outside()
    print("  K = %.3f /cm；1 %% 盐水 25 °C（17.6 mS/cm）只有 %.1f 欧" % (k0, 1000 * k0 / 17.6))
    for w in (30, 20, 15, 10):
        print("  容器半径 %2d mm：瓷碗 %+6.1f %%  金属锅 %+6.1f %%" % (w, pct(outside(w), k0), pct(outside(w, True), k0)))
    print("二、管内七环（内径 6，外径 13，长 30；电压环宽 0.5，I 和 G 环宽 1.5）")
    for h in (0.25, 0.125, 0.0625):
        print("  网格 %.4f：上半 K %.3f  下半 K %.3f  驱动 K %.3f /cm" % ((h,) + tube(h=h)))
    up, low, drv = tube()
    print("  1 %% 盐水 25 °C 每半 %.1f 欧，驱动 %.1f 欧" % (1000 * up / 17.6, 1000 * drv / 17.6))
    for w in (30, 15, 10, 7):
        a, b = tube(w), tube(w, True)
        print("  容器半径 %2d mm：瓷碗 %+.3f / %+.3f %%  不接地的金属锅 %+.3f / %+.3f %%（上半 / 下半）" % (
            w, pct(a[0], up), pct(a[1], low), pct(b[0], up), pct(b[1], low)))
    print("  管里有异物（高 3 mm），读数变化：")
    for where, z in (("在上半", 21.0), ("正好在中间", 15.0)):
        for frac in (0.05, 0.1, 0.3):
            a = tube(blob=(z, 3.0, frac))
            print("    %s，占截面 %4.1f %%：上 %+.2f / 下 %+.2f %%，两半相差 %.2f %%，平均 %+.2f %%" % (
                where, 100 * blob_area(frac), pct(a[0], up), pct(a[1], low), abs(pct(a[0], a[1])), pct(a[0] + a[1], up + low)))
    a = tube(blob=(15.0, 40.0, 0.05))
    print("    一根面条贯穿全管，占截面 %.1f %%：两半都 %+.2f %%，相差 %.2f %% → 自检看不出" % (100 * blob_area(0.05), pct(a[0], up), abs(pct(a[0], a[1]))))
    print("  环上长油膜（接触电阻率，单位 欧·cm2，按 17.6 mS/cm 换算），平均值变化；括号里是两半相差：")
    for t, name in ((dict(TUBE, vring=1.5), "电压环宽 1.5（原来）"), (TUBE, "电压环宽 0.5（采用）")):
        base = tube(t=t)
        for rho in (0.5, 2.0, 10.0):
            f = rho * 17.6e-3 * 10                   # ohm·cm2 × S/cm = cm → mm
            cases = (("只有一个电压环", {2: f}), ("下半两个电压环", {1: f, 2: f}), ("七个全有", {k: f for k in range(7)}))
            got = [(n, tube(t=t, film=c)) for n, c in cases]
            print("    %s，%4.1f：" % (name, rho) + "  ".join("%s %+.2f %%（%.2f %%）" % (n, pct(a[0] + a[1], base[0] + base[1]), abs(pct(a[0], a[1]))) for n, a in got))
    print("  只有上端 G 环长油膜（电流往下半跑）：")
    for rho in (0.5, 2.0, 10.0):
        a = tube(film={6: rho * 17.6e-3 * 10})
        print("    %4.1f：上半 %+.2f %%，下半 %+.2f %%，两半平均 %+.3f %%" % (rho, pct(a[0], up), pct(a[1], low), pct(a[0] + a[1], up + low)))
    print("  环表面电容（[假设] 20 微法/cm2，正弦波）让 K 随咸度变多少；电路用 575 Hz：电容把环堵死，偏差是个常数，标定时扣掉：")
    for t, name in ((dict(TUBE, vring=1.5), "电压环宽 1.5"), (TUBE, "电压环宽 0.5")):
        base = tube(t=t)
        for f in (575.0, 1e4, 1e5):
            row = [pct(tube(t=t, film={k: sg * 10 / (2j * np.pi * f * 20e-6) for k in range(7)})[0], base[0]) for sg in (6e-3, 18e-3, 35e-3)]
            print("    %s，%6.3g kHz：6 / 18 / 35 mS/cm 时 %+.2f / %+.2f / %+.2f %%" % (name, f / 1e3, *row))
    print("三、内径公差对 K 的影响（所以每支都要用标准盐水标一次）")
    for d in (-0.05, 0.05):
        print("  内径 %+.2f mm：K %+.2f %%" % (2 * d, pct(tube(t=dict(TUBE, ri=3.0 + d))[0], up)))


if __name__ == "__main__":
    main()
