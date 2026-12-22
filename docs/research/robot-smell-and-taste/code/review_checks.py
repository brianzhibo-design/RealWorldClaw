"""Checks prompted by two outside reviews of the one-page brief: would other parts do better?

What it answers
  1. A short capillary column between the trap and the detector: how many peaks of a food-like mixture become visible, how many
     of them belong to one compound only, and how much does the answer depend on the speed of the detector?
  2. The device is a comparator. Out of m odours of a dish one becomes three times stronger. How often is that noticed at 1 % false
     alarms, against the ordinary scatter between good batches?
  3. "A pH electrode reads the real sourness." Sourness follows the acid molecules that still carry a proton, plus free H+
     (Johanningsmeier 2005, Neta 2007). How much of that is explained by pH, by titratable acid, and by both?
  4. "A refractometer reads total sugar." What does it read in savoury dishes once salt and glutamate are known exactly?
  5. How far does an internal standard at the wrong photon energy drift when the lamp window of a photoionisation detector gets dirty?

The mixtures are random, not measured. Odours are described by boiling point only, as in trap_release.py, so real polarity is ignored.
Usage: python review_checks.py path/to/uci270.zip out.json      (trap_release.py and taste_strip.py must be in the same folder)
"""

import json, os, sys
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # the runs below are already parallel
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trap_release import R, release, uci_pattern
from taste_strip import ACID, dish, lost, measure, read

# column: 1 m x 0.25 mm, 0.5 um silicone-type film, filtered air as carrier gas
LEN, BORE, FILM = 100.0, 0.025, 0.5e-4  # cm
FLOW = 2.0  # mL/min at 25 C
OMEGA, MOLAR = 6.0, 110.0  # activity coefficient (weight fraction) in the film, g/mol: assumed the same for every odour
T0, T1 = 40.0, 240.0  # C
INJECT = 0.5  # s, width of the plug when the trap is heated within a second
# detector
CELL = 0.25  # s, full width at half maximum measured with a flow-through cell of 1.3 uL at 2.3 mL/min (Zhu 2015)
SHOP = 1.30  # s, time constant of a commercial miniature PID, T90 = 3 s on the data sheet, swept with extra air
BARE = 3.90  # s, the same class of sensor fed by the column alone: 130 uL at 2 mL/min
TB = (330.0, 560.0)  # boiling points of the odours, K
MOX_N = 0.45  # exponent of the MOX response, as in the paper
COLUMNS = (
    ("fast oven, flow-through cell", "column, fast oven, flow-through PID"),
    ("fast oven, shop sensor swept with air", "column, fast oven, shop PID swept with air"),
    ("fast oven, shop sensor on the column alone", "column, fast oven, shop PID on the column alone"),
    ("slow oven, shop sensor swept with air", "column, slow oven, shop PID swept with air"),
)


def retention(T, Tb):
    p = 101325 * np.exp(-88.0 * Tb / R * (1 / T - 1 / Tb))  # Pa, same vapour pressure rule as the trap
    return 0.97e6 * R * T / (MOLAR * OMEGA * p) * 4 * FILM / BORE


def elute(Tb, seconds):
    """Retention time and column broadening (s) of odours with boiling points Tb; oven T0 -> T1 within `seconds`, then held."""
    Tb = np.asarray(Tb, float)
    dt = seconds / 9000
    z, var, t_out, s_out = np.zeros(Tb.size), np.zeros(Tb.size), np.full(Tb.size, np.nan), np.full(Tb.size, np.nan)
    t = 0.0
    while np.isnan(t_out).any() and t < 6 * seconds:
        T = min(T0 + (T1 - T0) * t / seconds, T1) + 273.15
        u = FLOW / 60 / (np.pi / 4 * BORE**2) * T / 298.15
        D, Ds = 0.075 * (T / 298.15) ** 1.75, 2e-6 * np.exp(-17e3 / R * (1 / T - 1 / 298.15))
        k = retention(T, Tb)
        H = (
            2 * D / u
            + (1 + 6 * k + 11 * k**2) / (96 * (1 + k) ** 2) * BORE**2 * u / D
            + 2 / 3 * k / (1 + k) ** 2 * FILM**2 * u / Ds
        )
        v = u / (1 + k)
        z, var, t = z + v * dt, var + H * v * dt, t + dt
        new = np.isnan(t_out) & (z >= LEN)
        t_out[new], s_out[new] = t, (np.sqrt(var) / v)[new]
    return t_out, s_out


def column_traces(Tb, seconds, tau, cell=0.0, dt=0.05):
    """Detector trace of a unit amount of each odour: column, half-second plug, then either a detector with a measured
    peak width `cell` (s, full width at half maximum) or a first-order one with time constant tau (s)."""
    tr, s = elute(Tb, seconds)
    t = np.arange(0, tr.max() + 6 * (s.max() + tau + INJECT), dt)
    w = np.sqrt(s**2 + INJECT**2 / 12 + (cell / 2.355) ** 2)[:, None]
    y = np.exp(-((t - tr[:, None]) ** 2) / (2 * w**2)) / (w * np.sqrt(2 * np.pi))
    if tau:
        a = np.exp(-dt / tau)
        for i in range(1, t.size):
            y[:, i] = y[:, i - 1] * a + y[:, i] * (1 - a)
    return t, y


def trap_traces(Tb):
    """The paper's design: trap heated at 4 C/s straight into the sensor cell."""
    out = []
    for b in Tb:
        t, _, _, s = release(b, dt=0.02)
        out.append(s)
    return t, np.array(out)


def fwhm(t, y):
    h = np.where(y > y.max() / 2)[0]
    return t[h[-1]] - t[h[0]]


def visible(y, floor=0.02):
    """Indices of maxima that stand out from both neighbouring valleys by more than `floor` of the tallest peak."""
    top = np.where((y[1:-1] > y[:-2]) & (y[1:-1] >= y[2:]))[0] + 1
    keep, lim = [], floor * y.max()
    for i in top:
        left, right = y[: i + 1][::-1], y[i:]
        a = np.argmax(left > y[i]) if (left > y[i]).any() else left.size
        b = np.argmax(right > y[i]) if (right > y[i]).any() else right.size
        if y[i] - max(left[:a].min(), right[:b].min()) > lim or (a == left.size and b == right.size):
            keep.append(i)
    return keep


class Reader:
    """One way of reading a mixture. power: exponent of the response; jitter: time shift (s) left after alignment;
    drift: gain error left after the reference (MOX) or the internal standard (PID)."""

    def __init__(self, t, traces, power, jitter, drift):
        self.t, self.P, self.n, self.jitter, self.drift = t, traces, power, jitter, drift

    def trace(self, amounts, gain):
        """amounts: batches x odours; gain: response of each odour on one sensor."""
        return np.clip((amounts * gain ** (1 / self.n)) @ self.P, 0, None) ** self.n

    def features(self, amounts, gains, r, noise=0.01):
        """ln(total) and shape (trace / its mean) of every sensor, with noise."""
        out = []
        for gain in gains.T:
            y = self.trace(amounts, gain)
            if self.t.size > 1:
                y = y + np.gradient(y, self.t, axis=1) * r.normal(0, self.jitter, (len(y), 1))
            y = y * (1 + r.normal(0, noise, y.shape)) + noise * y.max(1, keepdims=True) * r.normal(size=y.shape)
            total = y.mean(1, keepdims=True)
            out.append(np.log(total) + r.normal(0, self.drift, total.shape))
            if self.t.size > 1:
                out.append(y / total)
        return np.hstack(out)


def mixtures(readers, pattern, m, draws, seed, change=3.0, batch=0.20, normal=400, bad=60):
    """Visible and pure peaks, and the chance to notice one odour that became `change` times stronger."""
    mu, sv, Vt = pattern
    grid = np.linspace(*TB, 116)
    acc = {k: [] for k in readers}
    for d in range(draws):
        r = np.random.default_rng(seed + d)
        j = r.integers(0, grid.size, m)
        amount = np.exp(r.normal(0, 1.2, m))
        mox = np.clip(np.exp(mu + (r.normal(size=(m, 5)) * sv[:5]) @ Vt[:5]) - 1, 0.05, None)
        pid = np.exp(r.normal(0, 0.5, (m, 1)))  # spread of photoionisation yields
        good = amount * np.exp(r.normal(0, batch, (normal, m)))
        test = amount * np.exp(r.normal(0, batch, (normal, m)))
        off = amount * np.exp(r.normal(0, batch, (bad, m)))
        off[np.arange(bad), r.integers(0, m, bad)] *= change
        for name, (rd, kind, sensors) in readers.items():
            g = pid if kind == "pid" else mox[:, sensors]
            q = Reader(rd.t, rd.P[j], rd.n, rd.jitter, rd.drift)
            tops, pure = [], 0
            if rd.t.size > 1:
                tops = visible(q.trace(amount[None], g[:, 0])[0])
                part = (amount * g[:, 0] ** (1 / rd.n))[:, None] * q.P[:, tops]
                pure = int((part.max(0) / part.sum(0) > 0.9).sum())
            G, X, B = (q.features(a, g, r) for a in (good, test, off))
            c, w = G.mean(0), G.std(0)
            lim = np.percentile(np.abs((X - c) / w).max(1), 99)
            acc[name].append((len(tops), pure, (np.abs((B - c) / w).max(1) > lim).mean()))
    return {k: [float(x) for x in np.mean(v, 0)] for k, v in acc.items()}


def sour(n, seed):
    """Protonated acid + H+ of random dishes (mmol/L) against pH, titratable acid and the two together."""
    r = np.random.default_rng(seed)
    rows = []
    while len(rows) < n:
        d = dish(r)
        q = measure(d, r)
        if not q:
            continue
        _, pH, acid, amine = read(q, titration=True)
        p = q["p0"]
        true = 10 ** (3 - p) + 1e3 * d["MSG"] / (1 + 10 ** (p - 4.25))
        for k in ("acetic", "lactic", "citric", "malic"):
            pk = ACID[k]
            true += 1e3 * d[k] * (1 - 10 ** (len(pk) * p - sum(pk)) / sum(10 ** (i * p - sum(pk[:i])) for i in range(len(pk) + 1)))
        rows.append((true, pH, max(acid, 1e-4) * 1e3))
    return np.array(rows).T


def r2(y, *cols):
    """Share of the variance of y explained on dishes that were not used for the fit."""
    X = np.column_stack([np.ones(y.size), *cols])
    h = y.size // 2
    b = np.linalg.lstsq(X[:h], y[:h], rcond=None)[0]
    return float(1 - ((y[h:] - X[h:] @ b) ** 2).sum() / ((y[h:] - y[h:].mean()) ** 2).sum())


if __name__ == "__main__":
    res = {}
    grid = np.linspace(*TB, 116)
    pattern = uci_pattern(sys.argv[1])

    print("1. one metre of column, 40-240 C")
    ways = {}
    t, P = trap_traces(grid)
    ways["trap ramp"] = (t, P)
    for lab, sec, tau, cell in (
        ("fast oven, flow-through cell", 45.0, 0.0, CELL),
        ("fast oven, shop sensor swept with air", 45.0, SHOP, 0.0),
        ("fast oven, shop sensor on the column alone", 45.0, BARE, 0.0),
        ("slow oven, shop sensor swept with air", 600.0, SHOP, 0.0),
    ):
        ways[lab] = column_traces(grid, sec, tau, cell, dt=0.05 if sec < 100 else 0.4)
    for lab, (t, P) in ways.items():
        pos = t[P.argmax(1)]
        w = np.median([fwhm(t, y) for y in P])
        n = (pos[-1] - pos[0]) / w + 1
        res.setdefault("positions", {})[lab] = dict(first=float(pos[0]), last=float(pos[-1]), width=float(w), n=float(n))
        print("   %-46s peaks leave at %5.1f-%5.1f s, width %5.2f s -> %5.1f positions" % (lab, pos[0], pos[-1], w, n))

    thin = lambda k, n: (ways[k][0][::n], ways[k][1][:, ::n])
    none = (np.zeros(1), np.ones((116, 1)))
    trap = thin("trap ramp", 10)
    readers = {
        "16 MOX, no separation": (Reader(*none, MOX_N, 0.0, 0.10), "mox", list(range(16))),
        "trap ramp + 1 MOX": (Reader(*trap, MOX_N, 0.12, 0.10), "mox", [0]),
        "trap ramp + 4 MOX": (Reader(*trap, MOX_N, 0.12, 0.10), "mox", [0, 2, 4, 6]),
    }
    for lab, short in COLUMNS:
        jit = 0.0015 * res["positions"][lab]["last"]  # 0.15 % of the run once the two standards have fixed the time axis
        readers[short] = (Reader(*thin(lab, 2), 1.0, jit, 0.05), "pid", None)
    print("\n2. random mixtures: visible peaks / peaks that are at least 90 % one compound / one odour x3 noticed at 1 % false alarms")
    sizes = (10, 20, 50, 100)
    with ProcessPoolExecutor(4) as pool:  # four independent runs
        runs = list(pool.map(mixtures, [readers] * 4, [pattern] * 4, sizes, [32] * 4, [1000 * m for m in sizes]))
    for m, v in zip(sizes, runs):
        res.setdefault("mixtures", {})[str(m)] = v
        print("   %d odours" % m)
        for k, (a, b, c) in v.items():
            print("      %-44s %5.1f visible  %5.1f pure  %3.0f %% noticed" % (k, a, b, 100 * c))

    r = np.random.default_rng(7)
    j, amount = r.integers(0, grid.size, 50), np.exp(r.normal(0, 1.2, 50))
    for k in ("trap ramp + 1 MOX", "column, fast oven, flow-through PID", "column, fast oven, shop PID swept with air"):
        rd = readers[k][0]
        y = Reader(rd.t, rd.P[j], rd.n, 0, 0).trace(amount[None], np.ones(50))[0]
        res.setdefault("example", {})[k] = dict(t=[round(float(x), 2) for x in rd.t], y=[round(float(x), 4) for x in y / y.max()], peaks=len(visible(y)))
        print("   example with 50 odours, %-46s %d visible peaks" % (k, res["example"][k]["peaks"]))

    print("\n3. what explains sourness (protonated acid + H+) in 4000 random dishes")
    y, pH, acid = sour(4000, 5)
    share = 1 / (1 + 10 ** (pH - 4.5))
    res["sour"] = dict(pH=r2(y, pH, pH**2, 10 ** (3 - pH)), acid=r2(y, acid, acid**2), both=r2(y, pH, pH**2, acid, acid * share))
    print("   R2: pH alone %.2f, titratable acid alone %.2f, both %.2f" % tuple(res["sour"].values()))

    print("\n4. refractometer read as sugar; salt and glutamate subtracted without error")
    r = np.random.default_rng(3)
    e = []
    for _ in range(6000):
        d = dish(r)
        other = 0.0018 * (10 * d["aa"] + d["solids"]) + r.normal(0, 2e-4)
        e.append((d["solids"], other / 0.00143))
    e = np.array(e)
    for lab, lo, hi in (("clear soup, solids below 0.5 g/100 mL", 0, 0.5), ("ordinary, 0.5-2", 0.5, 2), ("thick, 2-3", 2, 3), ("all", 0, 3)):
        x = e[(e[:, 0] >= lo) & (e[:, 0] <= hi), 1]
        res.setdefault("refractometer", {})[lab] = dict(median=float(np.median(x)), p90=float(np.percentile(np.abs(x), 90)), over=float((np.abs(x) > 0.5).mean()))
        print("   %-40s sugar that is not there: median %+.1f points, 90 %% below %.1f, off by more than 0.5 in %.0f %%" % (lab, np.median(x), np.percentile(np.abs(x), 90), 100 * (np.abs(x) > 0.5).mean()))

    print("\n5. dirty lamp window: krypton lines at 10.03 and 10.64 eV (NIST strong lines 1000 : 300)")
    for t1, t2 in ((0.9, 0.7), (0.7, 0.4), (0.5, 0.2)):
        both = lambda a, b: (1000 * t1 * a + 300 * t2 * b) / (1000 * a + 300 * b)
        easy, hard = both(1, 1), both(0, 1)  # ionised by both lines / only by the 10.64 eV line
        res.setdefault("window", []).append(dict(t1003=t1, t1064=t2, easy=easy, hard=hard, error=hard / easy))
        print("   window passes %.0f %% / %.0f %%: odours below 10.03 eV read %.2f, odours between 10.03 and 10.64 eV read %.2f -> corrected with an easy standard they are off by x%.2f" % (100 * t1, 100 * t2, easy, hard, hard / easy))
    json.dump(res, open(sys.argv[2] if len(sys.argv) > 2 else "review_checks.json", "w"), indent=1)
