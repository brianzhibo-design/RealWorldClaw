"""What does a robot gain by combining what it weighed, a cheap reusable probe, a disposable strip and its own actions?

What it answers
  1. A dish of a known recipe is compared with an approved portion of the same dish. How well is the salt ratio read by the
     robot's own scales, a conductivity probe, a single sodium|AgCl pair and the full strip? Where does the cheap probe stop winning?
  2. The robot salts the dish itself. Used as a "standard addition", does that step replace calibration of the probe?
  3. Which cooking mistake is visible to which sense, and what does the combination see that no single sense sees?
  4. Is it worth confirming every suspicion of the probe with a strip?
  5. Two-out-of-three voting for a burning pan: what independence is worth.

All spreads below are assumptions; the dishes come from the random recipes in taste_strip.py. No hardware was tested.
Usage: python fusion.py out.json      (taste_strip.py must be in the same folder)
"""

import json, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from taste_strip import dish, gamma, measure, read, K_NATURAL, RTF, score

DOSE, WATER = 0.08, 0.05  # relative spread of each ingredient and of the water between two cookings of one recipe
SALT_DOSE = 0.02  # how exactly the robot doses salt (relative)
NATIVE, NATIVE_SD = 0.20, 0.15  # share of the sodium that came with the food, and how well that share is known
WATER_KNOWN = 0.04  # how well the robot knows the water in the pot (relative)
ION = (
    "NaCl",
    "KCl",
    "MSG",
    "aa",
    "pep",
    "his",
    "lys",
    "nh4",
    "K",
    "solids",
    "sugar",
    "acetic",
    "lactic",
    "citric",
    "malic",
    "phosphate",
    "carbonate",
    "phenol",
)


def cook_again(d, r, salt=1.0, dose=None, change=None):
    """The same recipe cooked again; `salt` multiplies the sodium chloride, `change` is a mistake applied to the finished dish."""
    s = DOSE if dose is None else dose
    w = np.exp(r.normal(0, WATER))
    e = {k: d[k] * np.exp(r.normal(0, s)) / w for k in ION}
    e["oil"] = min(0.3, d["oil"] * np.exp(r.normal(0, s)))
    e["NaCl"] = d["NaCl"] * salt * np.exp(r.normal(0, SALT_DOSE)) / w
    if change:
        change(e)
    return e


def optical(d, r):
    """Refractive index above that of water."""
    return (
        0.00143 * d["sugar"]
        + 0.0018 * (10 * d["aa"] + d["solids"])
        + 0.0017 * 5.844 * (d["NaCl"] + d["KCl"])
        + 0.0025 * 18.71 * d["MSG"] / 10
        + r.normal(0, 2e-4)
    )


def pairs(n, seed, salt=lambda r: 1.0, **kw):
    r = np.random.default_rng(seed)
    out = []
    while len(out) < n:
        d, f = dish(r), salt(r)
        e = cook_again(d, r, f, **kw)
        q0, q1 = measure(d, r), measure(e, r)
        if q0 and q1:
            q0["nD"], q1["nD"], q1["salt"] = optical(d, r), optical(e, r), f
            out.append((q0, q1))
    return out


def ratios(P, probe_sd=0.0, seed=99):
    """ln(salt / salt of the approved portion): truth and what each reading says. probe_sd: extra scatter of the probe."""
    r = np.random.default_rng(seed)
    t = np.array([np.log(b["Na"] / a["Na"]) for a, b in P])
    k = np.array([np.log(b["k"] / a["k"]) for a, b in P]) + r.normal(0, probe_sd * 2**0.5, len(P))
    return (
        t,
        k,
        np.array([(b["E1"] - a["E1"]) / RTF / 2 for a, b in P]),
        np.array([np.log(read(b, enzyme=True)[0] / read(a, enzyme=True)[0]) for a, b in P]),
    )


p90 = lambda e: float(np.percentile(np.abs(e), 90))
wide = lambda r: r.uniform(0.7, 1.3)


def one_exponent(P, Q, **kw):
    """Errors on pairs Q; the only thing learnt (on other dishes P) is one exponent for the probe and one for the pair."""
    t, k, pr, _ = ratios(P, **kw)
    a, b = np.polyfit(k, t, 1)[0], np.polyfit(pr, t, 1)[0]
    t, k, pr, st = ratios(Q, **kw)
    return t, {
        "conductivity probe": a * k - t,
        "one sodium|AgCl pair": b * pr - t,
        "strip with glutamate enzyme": st - t,
    }


def books_sd(water=WATER_KNOWN):
    return float(np.sqrt(SALT_DOSE**2 + (NATIVE * NATIVE_SD) ** 2 + water**2))


def known_step(n, seed, gain_sd, drift_sd=0.0, curve=0.32):
    """Read, add a weighed amount of salt, read again. The probe gain (oil film, ageing) and the E0 of the pair are unknown but do not change in between.
    drift_sd: change of the probe between the two readings (1 C = 2 %); curve: how strongly the read-out believes conductivity bends (the dishes use .32)."""
    r = np.random.default_rng(seed)
    out = []
    off = (73.5 + 38) * K_NATURAL
    h = lambda c: (126.4 * c + off) * (1 - curve * np.sqrt(c + K_NATURAL + 0.02))
    lg = lambda c: 2 * np.log(c * gamma(c + K_NATURAL + 0.02))
    grid = np.linspace(0.002, 0.6, 4000)
    for _ in range(n):
        d = dish(r)
        f = r.uniform(0.3, 0.7)
        total = d["NaCl"]
        d0 = dict(d)
        d0["NaCl"] = total * (1 - f)
        q0, q1 = measure(d0, r), measure(d, r)
        if not (q0 and q1):
            continue
        g = np.exp(r.normal(0, gain_sd))
        e0 = r.normal(0, 10.0)
        added = total * f * np.exp(r.normal(0, np.hypot(SALT_DOSE, WATER_KNOWN)))
        solve = lambda want, fun: grid[np.argmin(np.abs(fun(grid + added) - fun(grid) - want))] + added
        out.append(
            (
                q1["Na"] * 5.844,
                5.844 * solve(np.log(q1["k"] / q0["k"]) + r.normal(0, drift_sd), lambda c: np.log(h(c))),
                5.844 * solve((q1["E1"] - q0["E1"]) / RTF, lg),
                g * q1["k"],
                (q1["E1"] + e0),
            )
        )
    return np.array(out)


MISTAKES = {
    "salt +50 %": lambda e: e.update(NaCl=1.5 * e["NaCl"]),
    "salt forgotten once (-40 %)": lambda e: e.update(NaCl=0.6 * e["NaCl"]),
    "low-sodium salt (30 % KCl)": lambda e: e.update(KCl=0.3 * e["NaCl"], NaCl=0.7 * e["NaCl"]),
    "2 % sugar added by mistake": lambda e: e.update(sugar=e["sugar"] + 2.0),
    "an extra spoon of vinegar": lambda e: e.update(acetic=e["acetic"] + 0.04),
    "0.4 % glutamate added": lambda e: e.update(MSG=e["MSG"] + 0.4 / 18.71),
    "watered down by 25 %": lambda e: e.update({k: e[k] / 1.25 for k in ION}),
}
SENSES = ("conductivity", "sodium strip", "pH", "acid titration", "glutamate enzyme", "refractive index")


def features(P):
    out = []
    for a, b in P:
        x, y = read(a, titration=True), read(b, titration=True)
        sa, sb = read(a, enzyme=True)[0], read(b, enzyme=True)[0]
        out.append(
            (
                np.log(b["k"] / a["k"]),
                np.log(sb / sa),
                y[1] - x[1],
                np.log((y[2] + 0.003) / (x[2] + 0.003)),
                np.log((b["glu"] + 0.003) / (a["glu"] + 0.003)),
                np.log((b["nD"] + 0.002) / (a["nD"] + 0.002)),
            )
        )
    return np.array(out)


if __name__ == "__main__":
    res = {}
    train, test = pairs(800, 11, wide), pairs(1500, 12, wide)
    t, E = one_exponent(train, test)
    r = np.random.default_rng(5)
    E = {"scales only": r.normal(0, books_sd(), len(t)), **E}
    sd = {n: float(np.std(e)) for n, e in E.items()}
    print(
        "1. salt relative to an approved portion of the same dish, %d pairs, true ratio %.2f-%.2f"
        % (len(t), np.exp(t.min()), np.exp(t.max()))
    )
    for n, e in E.items():
        print("   %-32s 90 %% within %4.1f %%   (sd %.1f %%)" % (n, 100 * p90(e), 100 * sd[n]))
        res.setdefault("relative", {})[n] = dict(p90=p90(e), sd=sd[n])
    for lab, w in (("water estimated (4 %)", 0.04), ("pot weighed (water 1 %)", 0.01)):
        bk, s0 = np.random.default_rng(6).normal(0, books_sd(w), len(t)), books_sd(w)
        for n in ("conductivity probe", "strip with glutamate enzyme"):
            v = p90((bk / s0**2 + E[n] / sd[n] ** 2) / (1 / s0**2 + 1 / sd[n] ** 2))
            d = 3.86 * np.hypot(s0, sd[n])
            res.setdefault("fused", {})[lab + " + " + n] = dict(
                p90=v, up=float(np.exp(d) - 1), down=float(1 - np.exp(-d))
            )
            print(
                "   scales, %-24s + %-28s 90 %% within %4.1f %% ; unknown salt error caught in 9 of 10 cases at 1 %% false alarms: above +%.0f %% or below -%.0f %%"
                % (lab, n, 100 * v, 100 * (np.exp(d) - 1), 100 * (1 - np.exp(-d)))
            )
    print("   what the cheap probe needs (90 % within):")
    for s in (0.0, 0.01, 0.02, 0.04):
        e = one_exponent(train, test, probe_sd=s)[1]
        v = p90(e["conductivity probe"])
        tot = np.hypot(0.01, s)
        res.setdefault("probe_repeat", {})["%.1f" % (100 * tot)] = v
        print("      probe repeatability %.1f %%: %4.1f %%" % (100 * tot, 100 * v), end="")
    print()
    res["ingredients"] = {}
    for s in (0.04, 0.08, 0.15, 0.25):
        e = (
            one_exponent(train, test)[1]
            if s == DOSE
            else one_exponent(pairs(400, 13, wide, dose=s), pairs(600, 14, wide, dose=s))[1]
        )
        res["ingredients"][str(s)] = {n: p90(v) for n, v in e.items()}
        print(
            "      other ingredients vary by %2.0f %%: probe %4.1f %%, pair %4.1f %%, strip %4.1f %%"
            % (100 * s, *(100 * p90(v) for v in e.values()))
        )

    print(
        "\n2. the robot adds 30-70 % of the salt itself and reads before and after; total salt in % NaCl, 90 % within"
    )
    cal = known_step(1200, 30, 0.0)
    fit = np.polyfit(cal[:, 3], cal[:, 0], 2)
    for g in (0.0, 0.1, 0.3):
        X = known_step(1500, 31, g)
        v = [score(np.polyval(fit, X[:, 3]) - X[:, 0]), score(X[:, 1] - X[:, 0]), score(X[:, 2] - X[:, 0])]
        res.setdefault("known_step", {})[str(g)] = dict(absolute=v[0], probe_step=v[1], pair_step=v[2])
        print(
            "   probe gain unknown to %2.0f %%: factory-calibrated probe %.3f | probe with the salt step %.3f (bias %+.3f) | sodium|AgCl pair with the salt step, E0 unknown %.3f (bias %+.3f)"
            % (100 * g, v[0]["p90"], v[1]["p90"], v[1]["bias"], v[2]["p90"], v[2]["bias"])
        )

    print("   probe step, sensitivity:", end="")
    for lab, kw in (
        ("probe moves 1 % between the readings", dict(drift_sd=0.01)),
        ("2 % (1 C)", dict(drift_sd=0.02)),
        ("read-out believes a flatter curve (.25)", dict(curve=0.25)),
        ("a steeper curve (.40)", dict(curve=0.40)),
    ):
        X = known_step(800, 32, 0.3, **kw)
        v = score(X[:, 1] - X[:, 0])
        res.setdefault("known_step_sensitivity", {})[lab] = v
        print("  %s: %.3f" % (lab, v["p90"]), end=" ;")
    print()

    print("\n3. probability (%) that a mistake is flagged at 1 % false alarms, compared with an approved portion")
    N = features(pairs(1500, 40))
    mu, C = N.mean(0), np.cov(N.T)
    Ci = np.linalg.inv(C)
    z = lambda X: np.abs(X - mu) / np.sqrt(np.diag(C))
    m2 = lambda X: np.einsum("ij,jk,ik->i", X - mu, Ci, X - mu)
    c1, cj = np.percentile(z(N), 99, axis=0), np.percentile(m2(N), 99)
    top = (z(N) / c1).max(1)
    ca = np.percentile(top, 99)  # "any sense above its limit", limits widened until 1 % of good dishes trip
    dims = np.linalg.eigvalsh(np.corrcoef(N.T))
    res["independent_senses"] = float(dims.sum() ** 2 / (dims**2).sum())
    cols = SENSES + ("any one of them", "joint test")
    print("   %-30s" % "", " ".join("%16s" % s for s in cols))
    for i, (m, f) in enumerate(MISTAKES.items()):
        X = features(pairs(300, 50 + i, change=f))
        v = list((z(X) > c1).mean(0)) + [((z(X) / c1).max(1) > ca).mean(), (m2(X) > cj).mean()]
        res.setdefault("mistakes", {})[m] = [float(x) for x in v]
        print("   %-30s" % m, " ".join("%16.0f" % (100 * x) for x in v))
    M = np.array(list(res["mistakes"].values())).mean(0)
    res["mistakes_mean"] = [float(x) for x in M]
    print("   %-30s" % "mean of the seven", " ".join("%16.0f" % (100 * x) for x in M))
    print(
        "   independent dimensions among the %d senses for normal cooking scatter: %.1f"
        % (len(SENSES), res["independent_senses"])
    )

    print("\n4. 2300 dishes of known recipes, 5 % of them wrong in salt by 20-50 % without the robot knowing")
    P = pairs(
        2300,
        22,
        lambda r: 1.0 if r.random() > 0.05 else float(np.exp(r.choice([-1, 1]) * r.uniform(np.log(1.2), np.log(1.5)))),
    )
    f = np.array([b["salt"] for _, b in P])
    wrong = f != 1
    t, k, pr, st = ratios(P)
    k0, t0 = ratios(train)[1], ratios(train)[0]
    k = np.polyfit(k0, t0, 1)[0] * k
    bk = t - np.log(f) + np.random.default_rng(23).normal(0, books_sd(), len(t))  # what the robot believes it cooked
    s1, s2 = np.hypot(books_sd(), sd["conductivity probe"]), np.hypot(books_sd(), sd["strip with glutamate enzyme"])
    strip_all, probe_all, look = np.abs(st - bk) > 2.58 * s2, np.abs(k - bk) > 2.58 * s1, np.abs(k - bk) > s1
    res["confirm"] = dict(dishes=len(P), wrong=int(wrong.sum()))
    for lab, flag, share in (
        ("strip on every dish", strip_all, 1.0),
        ("probe on every dish, no strip", probe_all, 0.0),
        ("probe first, strip when it differs by > 1 sd", look & strip_all, look.mean()),
    ):
        v = dict(caught=float(flag[wrong].mean()), false=float(flag[~wrong].mean()), strips=float(share))
        res["confirm"][lab] = v
        print(
            "   %-46s catches %3.0f %%, false alarms %.1f %%, strips used on %3.0f %% of dishes"
            % (lab, 100 * v["caught"], 100 * v["false"], 100 * v["strips"])
        )

    print("\n5. burning pan: three detectors (gas, infrared temperature, camera), each 90 % hits and 5 % false alarms")
    vote = lambda p: 3 * p * p * (1 - p) + p**3
    res["vote"] = dict(hit=vote(0.9), false=vote(0.05))
    print(
        "   independent errors: 2 of 3 gives %.1f %% hits and %.1f %% false alarms ; if all three share one cause of error: still 90 %% and 5 %%"
        % (100 * vote(0.9), 100 * vote(0.05))
    )
    json.dump(res, open(sys.argv[1] if len(sys.argv) > 1 else "fusion.json", "w"), indent=1)
