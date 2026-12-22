"""P1 探头的电极结构：外露四环和“管内七环”哪种靠得住。轴对称有限体积法（需要 numpy、scipy）。

单位 mm；电极常数 K 的单位是 1/cm，读到的液体电阻 = K / 电导率。
外露四环：电场伸到外面，靠近碗壁就偏。
管内七环：环嵌在直通管的内壁，顺序 G V V I V V G。两端的 G 接在一起，电位相同，电场出不了管子；
上下两半各读一个电压，正常时相等，不等就说明有气泡、渣或结垢。
"""
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sl

BELOW, OVER = 15.0, 5.0     # 头部下方、上方的液体
TUBE = dict(ri=3.0, ro=5.5, head=30.0, ring=1.5, pitch=4.0)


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
        x = np.zeros(pot + 1)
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


def tube(wall=60.0, metal=False, h=0.25, blob=None, film=None, t=TUBE):
    """管内七环。blob：(z, 高, 占截面比例) 的绝缘异物贴在管中心；film：{电极号: 接触层}。返回 (上半 K, 下半 K, I 环到 G 环的 K)。"""
    r = grid([t["ri"], t["ro"]], wall, h)
    z = np.arange(-BELOW, t["head"] + OVER + h / 2, h)
    rc, zc = (r[1:] + r[:-1]) / 2, (z[1:] + z[:-1]) / 2
    liq = np.ones((len(rc), len(zc)), bool)
    liq[np.ix_((rc > t["ri"]) & (rc < t["ro"]), (zc > 0) & (zc < t["head"]))] = False
    if blob:
        zb, hb, frac = blob
        liq[np.ix_(rc < t["ri"] * np.sqrt(frac), np.abs(zc - zb) < hb / 2)] = False
    i = int(np.argmin(np.abs(r - t["ri"]))) - 1
    mid = t["head"] / 2
    # 电极号：0=下端 G 1=V下外 2=V下内 3=I 4=V上内 5=V上外 6=上端 G（0 和 6 用导线相连）
    where = [(-3, 0), (-2, 1), (-1, 2), (0, 3), (1, 4), (2, 5), (3, 6)]
    el = [(i, mid + p * t["pitch"] - t["ring"] / 2, mid + p * t["pitch"] + t["ring"] / 2, t["ri"], k) for p, k in where]
    v = field(liq, r, z, el, metal, film=film or 0.0, tie=(0, 6))(3, 0)
    return 10 * (v[4] - v[5]), 10 * (v[2] - v[1]), 10 * v[3]


def pct(a, b):
    return 100 * (a / b - 1)


def main():
    print("一、外露四环（昨天草图里的样子）")
    k0 = outside()
    print("  K = %.3f /cm；1 %% 盐水 25 °C（17.6 mS/cm）只有 %.1f 欧" % (k0, 1000 * k0 / 17.6))
    for w in (30, 20, 15, 10):
        print("  容器半径 %2d mm：瓷碗 %+6.1f %%  金属锅 %+6.1f %%" % (w, pct(outside(w), k0), pct(outside(w, True), k0)))
    print("二、管内七环（内径 6，外径 11，长 30）")
    for h in (0.25, 0.125):
        print("  网格 %.3f：上半 K %.3f  下半 K %.3f  驱动 K %.3f /cm" % ((h,) + tube(h=h)))
    up, low, drv = tube()
    print("  1 %% 盐水 25 °C 每半 %.1f 欧，驱动 %.1f 欧" % (1000 * up / 17.6, 1000 * drv / 17.6))
    for w in (30, 15, 10, 7):
        a, b = tube(w), tube(w, True)
        print("  容器半径 %2d mm：瓷碗 %+.3f / %+.3f %%  金属锅 %+.3f / %+.3f %%（上半 / 下半）" % (
            w, pct(a[0], up), pct(a[1], low), pct(b[0], up), pct(b[1], low)))
    print("  管里有异物（高 3 mm），上半 / 下半读数变化：")
    for frac in (0.02, 0.05, 0.1, 0.3):
        a = tube(blob=(21.0, 3.0, frac))
        print("    占截面 %2.0f %%：%+.2f / %+.2f %%，两半相差 %.2f %%" % (100 * frac, pct(a[0], up), pct(a[1], low), abs(pct(a[0], a[1]))))
    print("  某个环上长了油膜（接触电阻率，单位 欧·cm2，按 17.6 mS/cm 换算）：")
    for rho in (0.5, 2.0, 10.0):
        f = rho * 17.6e-3 * 10                       # ohm·cm2 × S/cm = cm → mm
        a = tube(film={3: f, 0: f, 6: f})
        b = tube(film={1: f, 2: f})
        print("    %4.1f：长在驱动环 %+.3f %%；长在测量环 %+.3f %%" % (rho, pct(a[0], up), pct(b[0], up)))
    print("  最坏情况：只有上端 G 环长油膜（电流往下半跑）：")
    for rho in (0.5, 2.0, 10.0):
        c = {6: rho * 17.6e-3 * 10}
        a, b = tube(film=c), tube(10, film=c)
        avg = pct(a[0] + a[1], up + low)
        print("    %4.1f：上半 %+.2f %%，下半 %+.2f %%，两半平均 %+.3f %%；这时放进半径 10 的瓷碗，平均再变 %+.3f %%" % (
            rho, pct(a[0], up), pct(a[1], low), avg, pct(b[0] + b[1], a[0] + a[1])))
    print("三、内径公差对 K 的影响（所以每支都要用标准盐水标一次）")
    for d in (-0.05, 0.05):
        print("  内径 %+.2f mm：K %+.2f %%" % (2 * d, pct(tube(t=dict(TUBE, ri=3.0 + d))[0], up)))
    print("四、管里的水要靠动作换新：只靠扩散约 %.0f 分钟（半径² ÷ 5.8 ÷ 扩散系数）" % (3.0 ** 2 / 5.8 / 1.6e-3 / 60))


if __name__ == "__main__":
    main()
