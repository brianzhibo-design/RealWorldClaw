"""Sorbent trap + temperature ramp in front of a metal-oxide (MOX) gas sensor.

What it answers
  1. At which temperature is each odorant released, and does the closed form agree with the simulation?
  2. How far does that temperature move when the sensor loses gain, slows down, or the sorbent ages?
  3. How many of M odorants can one reading resolve (degrees of freedom for signal, Rodgers 2000)
     with a bare sensor array and with a trap in front of it?
  4. How much poison reaches the sensor surface compared with a sensor that is always open?
  5. Design window: with less air and a weaker sorbent, does the reading survive while the peak temperature drops?

Model: N equal equilibrium stages; gas/sorbent partition K(T) from the boiling point (Trouton) with a
sorption enthalpy of 1.4 x vaporisation. This is an estimate, not a fit to a real sorbent: `cap` scales the
sorbent strength and the conclusions are reported over a range of it.

Usage: python trap_release.py path/to/uci270.zip   (the zip supplies real cross-sensitivities for step 3)
"""

import json, sys, zipfile
import numpy as np

R = 8.314462618
# food odorants and their boiling points, K
ODOR = [
    ("diacetyl", 361),
    ("hexanal", 404),
    ("2-acetyl-1-pyrroline", 455),
    ("2,4-decadienal", 518),
    ("vanillin", 558),
]
V_BED = 4e-6  # L of sorbent bed (0.4 void fraction)
SAMPLE = 10.0  # mL of headspace drawn through the trap
FLOW, RAMP = 2.0, 4.0  # release flow mL/min, ramp K/s
TAU_CELL, TAU_SENSOR = 1.5, 1.0  # s: 50 uL cell flushed at 2 mL/min ; sensor response
T_START, T_END = 30.0, 290.0  # C


def partition(T, Tb, cap=1.0):
    Hv = 88.0 * Tb
    p298 = np.exp(-Hv / R * (1 / 298.15 - 1 / Tb))  # atm
    return cap * 3.0 * 10.0 * 24.45 / p298 * np.exp(1.4 * Hv / R * (1 / T - 1 / 298.15))


def load(Tb, cap, stages, sample=SAMPLE):
    """Share of the sampled odorant held by each stage after `sample` mL of air at 30 C (exact, equal stages in series)."""
    cv = (0.4 + 0.6 * partition(303.15, Tb, cap)) * V_BED / stages * 1e3  # mL of air one stage can hold
    n = sample / cv
    m, term, cum = np.empty(stages), np.exp(-n), 0.0
    for j in range(stages):
        cum += term
        m[j] = (1 - cum) / n
        term *= n / (j + 1)
    return np.clip(m, 0, None)


def release(Tb, cap=1.0, flow=FLOW, ramp=RAMP, tau=TAU_SENSOR, stages=10, dt=0.01, load_cap=None):
    """Sensor trace for unit amount of one odorant in the sampled air."""
    vg, vs, f = 0.4 * V_BED / stages, 0.6 * V_BED / stages, flow / 60e3
    m = load(Tb, cap if load_cap is None else load_cap, stages)
    t = np.arange(0, (T_END - T_START) / ramp + 15, dt)
    T = np.minimum(T_START + ramp * t, T_END) + 273.15
    lam = f / (vg + partition(T, Tb, cap) * vs)
    a1, a2, y1, y2 = np.exp(-dt / TAU_CELL), np.exp(-dt / tau), 0.0, 0.0
    gas, sig = np.empty(t.size), np.empty(t.size)
    for i in range(t.size):
        g = np.exp(-lam[i] * dt)
        out = m * (1 - g)
        m = m * g
        m[1:] += out[:-1]
        gas[i] = out[-1] / (f * dt)
        y1 = y1 * a1 + gas[i] * (1 - a1)
        y2 = y2 * a2 + y1 * (1 - a2)
        sig[i] = y2
    return t, T - 273.15, gas, sig


def peak(T, s, t, ramp=RAMP):
    i = s.argmax()
    h = np.where(s > s[i] / 2)[0]
    return T[i], (t[h[-1]] - t[h[0]]) * ramp


def closed_form(Tb, cap=1.0, flow=FLOW, ramp=RAMP):
    """m Vg(Tp) = (F/beta) R Tp^2 / dH, written with the bed volume instead of the mass."""
    f, H = flow / 60e3, 1.4 * 88.0 * Tb
    lo, hi = 250.0, 800.0
    for _ in range(80):
        T = 0.5 * (lo + hi)
        lo, hi = (T, hi) if partition(T, Tb, cap) * 0.6 * V_BED > f / ramp * R * T * T / H else (lo, T)
    return T - 273.15


def positions(cap, stages=10):
    r = []
    for _, Tb in ODOR:
        t, T, _, s = release(Tb, cap, stages=stages)
        r.append(peak(T, s, t))
    w = np.mean([x[1] for x in r])
    return r, w, (r[-1][0] - r[0][0]) / w + 1


def uci_pattern(path):
    """Cross-sensitivity statistics of the real 16-sensor array (months 1-2) at 100 ppm."""
    y, c, X = [], [], []
    for l in zipfile.ZipFile(path).read("batch1.dat").decode("ascii").splitlines():
        if l.strip():
            h, *f = l.split()
            g, cc = h.split(";")
            y.append(int(g))
            c.append(float(cc))
            X.append([float(s.split(":")[1]) for s in f])
    y, c = np.array(y), np.array(c)
    X = np.log(np.clip(np.array(X).reshape(len(y), 16, 8)[:, :, 1], 1.02, None))
    L = np.array(
        [
            [np.polyval(np.polyfit(np.log(c[y == g]), X[y == g, s], 1), np.log(100.0)) for s in range(16)]
            for g in range(1, 7)
        ]
    )
    mu = L.mean(0)
    _, sv, Vt = np.linalg.svd((L - mu) / np.sqrt(5), full_matrices=False)
    return mu, sv, Vt


def dofs(pattern, sensors, prof=None, gain_err=0.10, noise=0.03, n=0.45, M=12, draws=300):
    mu, sv, Vt = pattern
    out = []
    for d in range(draws):
        rng = np.random.default_rng(d)
        G = np.clip(np.exp(mu + (rng.normal(size=(M, 5)) * sv[:5]) @ Vt[:5])[:, sensors] - 1, 0.05, None)
        w = np.exp(rng.normal(0, 0.7, M))
        P = np.ones((M, 1)) if prof is None else prof
        K, D, V = [], [], []
        for k in range(len(sensors)):
            S = G[:, k][:, None] * w[:, None] * P**n
            tot = S.sum(0)
            mx = tot.max()
            K.append((n * S / mx).T)
            D.append(tot / mx)
            V.append((noise * tot / mx) ** 2 + (0 if prof is None else noise**2))
        K = np.vstack(K)
        Se = np.diag(np.concatenate(V))
        b = P.shape[1]
        for k in range(len(sensors)):
            v = np.zeros(len(Se))
            v[k * b : (k + 1) * b] = D[k]
            Se += gain_err**2 * np.outer(v, v)
        A = K.T @ np.linalg.solve(Se, K)
        out.append(np.trace(np.linalg.solve(A + np.eye(M), A)))
    return float(np.mean(out)), float(np.percentile(out, 10)), float(np.percentile(out, 90))


def binned(cap, M=12, bins=24):
    P = []
    for Tb in np.linspace(355, 555, M):
        t, _, _, s = release(Tb, cap)
        e = np.linspace(0, t[-1], bins + 1)
        P.append([s[(t >= a) & (t < b)].mean() for a, b in zip(e[:-1], e[1:])])
    P = np.array(P)
    return P / P.max()


if __name__ == "__main__":
    res = {}
    print("1. release temperature (gas phase): simulation vs closed form, cap=1")
    base = {}
    for n, Tb in ODOR:
        t, T, gas, s = release(Tb)
        a, b = peak(T, gas, t), peak(T, s, t)
        base[n] = b[0]
        cf = closed_form(Tb)
        kept = load(Tb, 1.0, 10).sum()
        enr = SAMPLE * 1e-3 * gas.max()  # peak concentration / sample concentration
        print(
            "   %-22s sim %5.0f C, closed form %5.0f C ; at the sensor %5.0f C, width %4.0f C ; trapped %3.0f%%, enrichment x%.0f"
            % (n, a[0], cf, b[0], b[1], 100 * kept, enr)
        )
        res.setdefault("release", []).append(
            dict(name=n, Tb=Tb, sim=a[0], closed=cf, sensor=b[0], width=b[1], trapped=kept, enrichment=enr)
        )
    print("\n2. shift of the release temperature seen by the sensor (C):  " + "  ".join(n[:8] for n, _ in ODOR))
    for lab, kw in (
        ("sensor gain x0.5", {}),
        ("sensor response 1 -> 2 s", dict(tau=2.0)),
        ("sorbent capacity -20%", dict(cap=0.8)),
        ("sorbent capacity -50%", dict(cap=0.5)),
        ("flow +10%", dict(flow=FLOW * 1.1)),
        ("all: gain x0.5, 2 s, sorbent -20%", dict(tau=2.0, cap=0.8)),
    ):
        sh = []
        for n, Tb in ODOR:
            t, T, _, s = release(Tb, **kw)
            sh.append(peak(T, s, t)[0] - base[n])
        print("   %-34s" % lab, "  ".join("%+6.1f  " % v for v in sh))
        res.setdefault("shift", {})[lab] = sh
    print("\n   number of distinguishable positions = span / mean width + 1")
    for cap in (3.0, 1.0, 0.1, 0.01):
        r, w, p = positions(cap)
        print(
            "   sorbent strength %-5g release %3.0f-%3.0f C, mean width %2.0f C -> %.1f"
            % (cap, r[0][0], r[-1][0], w, p)
        )
        res.setdefault("positions", []).append(dict(cap=cap, lo=r[0][0], hi=r[-1][0], width=w, n=p))
    st = {k: positions(1.0, k)[2] for k in (5, 10, 20, 40)}
    res["stages"] = {str(k): v for k, v in st.items()}
    print("   stages 5/10/20/40:", " ".join("%.1f" % v for v in st.values()))
    if len(sys.argv) > 1:
        pat = uci_pattern(sys.argv[1])
        prof1 = binned(1.0)
        four, all16 = [0, 2, 4, 6], list(range(16))
        print("\n3. independent quantities resolved out of 12 odorants (mean, 10-90%), by residual gain error")
        res["dofs"] = {}
        for lab, sens, prof in (
            ("1 sensor", [0], None),
            ("4 sensors, four types", four, None),
            ("16 sensors, four types", all16, None),
            ("trap + 1 sensor", [0], prof1),
            ("trap + 4 sensors", four, prof1),
        ):
            v = {g: dofs(pat, sens, prof, gain_err=g) for g in (0.0, 0.1, 0.4)}
            res["dofs"][lab] = {str(k): x for k, x in v.items()}
            print("   %-34s" % lab, "  ".join("%2.0f%%: %.1f (%.1f-%.1f)" % (100 * g, *x) for g, x in v.items()))
    print("\n4. poison reaching a 0.5 mm hot spot, expressed as volume of kitchen air whose siloxane reacts on it")
    D, r0 = 0.06, 0.025  # cm2/s (siloxane D4-D5 in air, order of magnitude), cm
    q = 4 * D * r0 * 2  # cm3/s swept by diffusion to a small disc, x2 for the hot gas layer
    openv = q * 4 * 3600
    print("   always open, 4 h of cooking a day: %.0f mL" % openv)
    res["poison"] = dict(open_mL=openv)
    for vs, ns in ((30, 10), (10, 10), (5, 10)):  # 5 dishes a day, each read against its reference
        frac = 1 - np.exp(-q / (FLOW / 60))
        v = vs * ns * frac
        res["poison"]["%d mL x %d" % (vs, ns)] = v
        print(
            "   closed cup, %2d mL x %d readings a day, released at %g mL/min: %.0f mL -> %.1f times less (rule: open time x release flow / sampled volume = %.1f)"
            % (vs, ns, FLOW, v, openv / v, 240 * FLOW / vs / ns)
        )
    print("\n5. design window: sampled volume and sorbent strength scaled down together")
    for vs, cap in ((10.0, 1.0), (5.0, 0.5), (3.0, 0.3), (1.0, 0.1)):
        r, w, p = positions(cap)
        held = [load(Tb, cap, 10, vs).sum() for _, Tb in ODOR]
        sh = []
        for (n, Tb), (T0, _) in zip(ODOR, r):
            t, T, _, s = release(Tb, cap * 0.8, tau=2.0)
            sh.append(float(peak(T, s, t)[0] - T0))
        res.setdefault("window", []).append(
            dict(
                mL=vs,
                cap=cap,
                trapped=float(held[0]),
                lo=float(r[0][0]),
                hi=float(r[-1][0]),
                n=float(p),
                ageing=sh,
                poison=240 * FLOW / vs / 10,
            )
        )
        print(
            "   %4.0f mL, strength %.1f: lightest odorant held %3.0f%%, release %3.0f-%3.0f C, %.1f positions, ageing moves peaks by %.1f to %.1f C"
            % (vs, cap, 100 * held[0], r[0][0], r[-1][0], p, max(sh, key=abs), min(sh, key=abs))
        )
    print("   ramp rate, strength 1:", end="")
    for rate in (1.0, 2.0, 4.0, 8.0):
        o = []
        for _, Tb in ODOR:
            t, T, _, s = release(Tb, ramp=rate)
            o.append(peak(T, s, t, rate))
        w = float(np.mean([x[1] for x in o]))
        p = float((o[-1][0] - o[0][0]) / w + 1)
        res.setdefault("ramp", []).append(dict(rate=rate, n=p))
        print("  %g C/s %.1f positions" % (rate, p), end="")
    print()
    t, T, _, _ = release(361)
    mix = [(361, 1.15), (455, 0.92), (558, 0.72)]
    tr = {}
    for k, kw, gain in (("fresh", {}, 1.0), ("aged", dict(tau=2.0, cap=0.8), 0.5)):
        tops, s = [], np.zeros(t.size)
        for Tb, amp in mix:
            _, _, _, x = release(Tb, **kw)
            s += amp * x
            tops.append(float(T[x.argmax()]))
        tr[k] = (gain * s, tops)
    mx = tr["fresh"][0].max()
    res["curve"] = dict(
        T=[round(float(v), 1) for v in T[::40]],
        **{k: [round(float(v), 4) for v in (tr[k][0] / mx)[::40]] for k in tr},
        tops={k: tr[k][1] for k in tr},
    )
    json.dump(res, open(sys.argv[2] if len(sys.argv) > 2 else "trap_release.json", "w"), indent=1)
