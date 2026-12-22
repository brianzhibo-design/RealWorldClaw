"""Salt, sour and savoury read-out of a thin-film strip that has no liquid reference electrode.

What it answers
  1. How well can salt (sodium, as % NaCl in the water phase) be read from electrode pairs that share one dry Ag/AgCl?
        pair 1  sodium-ion ceramic | Ag/AgCl    E = E0 + (RT/F) ln(aNa aCl)
        pair 2  metal-oxide pH     | Ag/AgCl    E = E0 + (RT/F) ln(aH  aCl)
        pair 3  potassium membrane | Ag/AgCl    E = E0 + (RT/F) ln(aK  aCl)      (needed for low-sodium salt)
     compared with a conductivity probe that is given the best calibration the same dishes allow.
  2. What does a coulometric titration in a film of fixed thickness add (acid, amino nitrogen)?
  3. What goes wrong with twice the noise, with low-sodium salt, without a standard read first?

The dishes are random recipes, not measurements. The dishes are generated with one activity model (Pitzer, water displaced by
sugar and solids, 2 % unexplained scatter) and read with a simpler one, so the read-out does not know the exact model.
Noise levels and selectivities are assumptions, stated below.

Usage: python taste_strip.py out.json
"""

import json, sys
import numpy as np

RTF, L10, F = 25.693, np.log(10), 96485.0  # mV at 25 C
K_NA_K, K_K_NA = 10**-1.8, 10**-3.5  # assumed selectivity: Na ceramic towards K, K membrane towards Na
K_NATURAL = 0.0275  # mol/L, mean potassium of unsalted food in the generator; balanced by organic acids
NOISE = dict(
    E1=1.0,  # mV, sodium pair
    E2=1.5,  # mV, pH pair
    E3=1.0,  # mV, potassium pair
    gamma=0.02,  # relative, unexplained scatter of the activity coefficient
    film=0.03,  # relative, thickness of the titrated film
    pH=0.03,  # pH units, during the titration
    glu=0.10,  # relative, glutamate enzyme electrode
    cond=0.01,  # relative, conductivity probe
)
ACID = dict(
    acetic=(4.76,),
    lactic=(3.86,),
    citric=(3.13, 4.76, 6.40),
    malic=(3.40, 5.11),
    phosphate=(2.15, 7.20, 12.35),
    carbonate=(6.35, 10.33),
    phenol=(9.5,),
)
GRID = np.linspace(2.0, 11.2, 1841)


def gamma(I):
    """Mean activity coefficient of NaCl at 25 C (Pitzer)."""
    I = np.maximum(I, 1e-6)
    s = np.sqrt(I)
    f = -0.392 * (s / (1 + 1.2 * s) + 2 / 1.2 * np.log(1 + 1.2 * s))
    return np.exp(
        f + I * (2 * 0.0765 + 2 * 0.2664 / (4 * I) * (1 - (1 + 2 * s - 2 * I) * np.exp(-2 * s))) + I * I * 1.5 * 0.00127
    )


def lost(pks, p):
    """Mean number of protons lost by a polyprotic acid at pH p."""
    p = np.asarray(p, float)
    t = [np.ones_like(p)]
    for k in pks:
        t.append(t[-1] * 10 ** (p - k))
    t = np.array(t)
    return (np.arange(len(pks) + 1).reshape((-1,) + (1,) * p.ndim) * t).sum(0) / t.sum(0)


def dish(r, kcl=0.0):
    """One random recipe, mol/L of the water phase (sugar, solids: g/100 mL; oil: volume fraction). kcl: share of NaCl replaced by KCl."""
    u = r.uniform
    d = dict(
        NaCl=u(0.3, 2.0) / 5.844,
        MSG=u(0, 1.0) / 18.71 * (r.random() < 0.7),
        aa=u(0, 0.025),
        pep=u(0, 0.010),
        his=u(0, 0.004),
        lys=u(0, 0.006),
        nh4=u(0, 0.003),
        K=u(0.005, 0.05),
        oil=u(0, 0.2),
        solids=u(0, 3.0),
        sugar=u(0, 8.0) * (r.random() < 0.6),
    )
    d.update(
        acetic=u(0, 0.1) * (r.random() < 0.5),
        lactic=u(0, 0.02) * (r.random() < 0.5),
        citric=u(0, 0.015),
        malic=u(0, 0.01),
        phosphate=u(0, 0.01),
        carbonate=u(0, 0.002),
        phenol=u(0, 0.004),
    )
    t = d["NaCl"]
    d["NaCl"], d["KCl"] = t * (1 - kcl), t * kcl
    return d


def anions(d, p):
    """Net negative charge of all weak electrolytes at pH p, mol/L."""
    s = (
        sum(d[k] * lost(v, p) for k, v in ACID.items())
        + d["MSG"] * (lost((2.16, 4.25, 9.67), p) - 1)
        + d["aa"] * (lost((2.34, 9.60), p) - 1)
        + d["pep"] * (lost((3.2, 7.9), p) - 1)
    )
    return s + d["his"] * (lost((6.3,), p) - 1) + d["lys"] * (lost((10.4,), p) - 1) + d["nh4"] * (lost((9.25,), p) - 1)


def measure(d, r, nz=1.0, e0=0.0):
    """What the strip and a conductivity probe would read. e0: strip-to-strip scatter (mV) left when no standard is read first."""
    Na, K, Cl = d["NaCl"] + d["MSG"], d["K"] + d["KCl"], d["NaCl"] + d["KCl"]
    I = Na + K + 0.02
    water = 1 - 0.0062 * d["sugar"] - 0.0070 * d["solids"] - 0.02 * Cl  # volume left for water
    base = anions(d, GRID) + 10 ** (GRID - 14) / gamma(I) - 10**-GRID / gamma(I) - (Na + K - Cl)
    p0 = np.interp(0, base, GRID)
    if not 3.0 < p0 < 7.3:
        return None
    a = gamma(I / water) / water * (1 + r.normal(0, NOISE["gamma"] * nz))  # activity per mol/L
    n = lambda k: r.normal(0, NOISE[k] * nz)
    E1 = RTF * np.log((Na + K_NA_K * K) * Cl * a * a) + n("E1") + r.normal(0, e0)
    E2 = RTF * np.log(10**-p0 * Cl * a) + n("E2") + r.normal(0, e0)
    E3 = RTF * np.log((K + K_K_NA * Na) * Cl * a * a) + n("E3") + r.normal(0, e0)
    P = np.linspace(p0, 10.4, 32)
    dose = np.interp(P, GRID, base) * (1 + n("film"))
    dp = P - p0 + r.normal(0, NOISE["pH"] * nz, 32)
    dp[0] = 0
    k = (
        (50.1 * Na + 73.5 * K + 76.3 * Cl + 38 * (Na + K - Cl))
        * (1 - 0.32 * np.sqrt(I))
        * (1 - d["oil"]) ** 1.5
        * (1 + n("cond"))
    )  # mS/cm
    return dict(
        E1=E1,
        E2=E2,
        E3=E3,
        dp=dp,
        dose=dose,
        k=k,
        glu=d["MSG"] * (1 + n("glu")),
        Na=Na,
        Cl=Cl,
        p0=p0,
        acid=np.interp(8.2, GRID, base),
        amine=d["MSG"] + d["aa"] + d["pep"] + d["lys"],
    )


def read(q, titration=False, enzyme=False, potassium=False):
    """Sodium (mol/L), pH, acid to pH 8.2 and amino nitrogen from the voltages alone; NaCl activity table, no knowledge of the recipe."""
    amine, P1 = 0.0, np.exp(q["E1"] / RTF)
    r = np.exp((q["E3"] - q["E1"]) / RTF) if potassium else 0.0
    Na = np.sqrt(P1) / 0.72
    for _ in range(6):
        x = (
            q["glu"] if enzyme else (0.55 * amine if titration else 0.0)
        )  # sodium that came with glutamate, not chloride
        K_over_Na = max(0.0, (r - K_K_NA) / (1 - r * K_NA_K)) if potassium else 0.0
        for _ in range(60):
            K = K_over_Na * Na if potassium else K_NATURAL
            g = gamma(Na + K + 0.02)
            extra = K - K_NATURAL if potassium else 0.0  # potassium that came with chloride
            b, c = extra - x, P1 / g**2
            f = 1 + K_NA_K * K / max(Na, 1e-6)
            step = 0.5 * ((-b + np.sqrt(b * b + 4 * c / f)) / 2 - Na)
            Na += step
            if abs(step) < 1e-10:
                break
        Cl = max(Na + b, 1e-4)
        pH = -(q["E2"] / RTF - np.log(Cl * g)) / L10
        P = q["dp"] + pH
        o = np.argsort(P)
        at = lambda v: np.interp(v, P[o], q["dose"][o])
        amine = max(
            0.0,
            (at(10.2) - at(8.2) - (10 ** (10.2 - 14) - 10 ** (8.2 - 14)) / g)
            / (lost((9.6,), 10.2) - lost((9.6,), 8.2)),
        )
    return Na, pH, at(8.2), amine


def sample(n, seed, **kw):
    r = np.random.default_rng(seed)
    kcl = kw.pop("kcl", 0.0)
    return [q for q in (measure(dish(r, kcl), r, **kw) for _ in range(n)) if q]


def score(e):
    e = np.asarray(e)
    return dict(bias=float(np.median(e)), rmse=float(np.sqrt(np.mean(e**2))), p90=float(np.percentile(np.abs(e), 90)))


if __name__ == "__main__":
    print(
        "check of the activity table: NaCl 0.1 / 0.5 / 1.0 mol/kg -> %.3f / %.3f / %.3f (literature 0.778 / 0.681 / 0.657)"
        % tuple(gamma(np.array([0.1, 0.5, 1.0])))
    )
    train = sample(1500, 1)
    fit = np.polyfit([q["k"] for q in train], [q["Na"] * 5.844 for q in train], 2)
    res = {}
    METHODS = (
        ("conductivity, best calibration on 1500 dishes", None),
        ("Na|AgCl pair alone", {}),
        ("+ titration", dict(titration=True)),
        ("+ glutamate enzyme", dict(enzyme=True)),
        ("+ enzyme and K electrode", dict(enzyme=True, potassium=True)),
    )
    for lab, kw in (
        ("assumed noise", {}),
        ("noise doubled", dict(nz=2.0)),
        ("low-sodium salt, 30 % KCl", dict(kcl=0.3)),
        ("no standard read first (5 mV strip scatter)", dict(e0=5.0)),
    ):
        Q = sample(2500, 7, **dict(kw))
        T = np.array([q["Na"] * 5.844 for q in Q])
        res[lab] = dict(dishes=len(Q), lo=float(T.min()), hi=float(T.max()), salt={})
        print(
            "\n%s: %d dishes, sodium as NaCl %.2f-%.2f %%\n   %-50s   bias    RMSE   90%% within"
            % (lab, len(Q), T.min(), T.max(), "salt, percentage points")
        )
        for name, m in METHODS:
            est = np.polyval(fit, [q["k"] for q in Q]) if m is None else np.array([read(q, **m)[0] for q in Q]) * 5.844
            s = res[lab]["salt"][name] = score(est - T)
            print("   %-50s %+6.3f  %6.3f  %6.3f" % (name, s["bias"], s["rmse"], s["p90"]))
        X = np.array([read(q, titration=True) for q in Q])
        acid, am = np.array([q["acid"] for q in Q]) * 1e3, np.array([q["amine"] for q in Q]) * 1e3
        res[lab].update(
            pH=score(X[:, 1] - [q["p0"] for q in Q]),
            acid=dict(score(X[:, 2] * 1e3 - acid), lo=float(acid.min()), hi=float(acid.max())),
            amine=dict(
                score(X[:, 3] * 1e3 - am),
                lo=float(am.min()),
                hi=float(am.max()),
                r=float(np.corrcoef(X[:, 3], am)[0, 1]),
            ),
        )
        print(
            "   pH within %.3f ; acid to pH 8.2 within %.1f mmol/L (range %.0f-%.0f) ; amino nitrogen within %.1f mmol/L (range %.0f-%.0f, r = %.3f)   [90 %%]"
            % (
                res[lab]["pH"]["p90"],
                res[lab]["acid"]["p90"],
                acid.min(),
                acid.max(),
                res[lab]["amine"]["p90"],
                am.min(),
                am.max(),
                res[lab]["amine"]["r"],
            )
        )

    print("\nsodium ceramic with other selectivity towards potassium (assumed 10^-1.8):")
    keep = K_NA_K
    for e in (-1.0, -1.8, -2.5):
        K_NA_K = 10**e
        Q = sample(1500, 7)
        v = score([read(q, enzyme=True)[0] * 5.844 - q["Na"] * 5.844 for q in Q])["p90"]
        res.setdefault("selectivity", {})[str(e)] = v
        print("   10^%-5g pair + enzyme, 90 %% within %.3f points" % (e, v))
    K_NA_K = keep
    area, film, conc, amp = 1.0, 100e-4, 60e-3, 5e-3
    Qc = F * conc * area * film * 1e-3
    print(
        "\ntitration of 60 mmol/L in a 1 cm2 x 100 um film: %.3f C, %.0f s at 5 mA, %.2f um of AgCl grown on the silver counter electrode"
        % (Qc, Qc / amp, Qc / F * 143.3 / 5.56 / area * 1e4)
    )
    print("1 mV on pair 1 = %.1f %% of the salt reading" % (100 / RTF / 2))
    res["titration"] = dict(coulomb=Qc, seconds=Qc / amp, AgCl_um=Qc / F * 143.3 / 5.56 / area * 1e4)
    r = np.random.default_rng(3)
    e = []
    for _ in range(4000):
        d = dish(r)
        nD = 0.00143 * d["sugar"] + 0.0018 * (d["aa"] * 10 + d["solids"]) + r.normal(0, 2e-4)
        e.append(nD / 0.00143 - d["sugar"])
    res["refractive"] = score(e)
    print(
        "refractive index read as sugar (salt and glutamate already subtracted): bias %+.1f, 90 %% within %.1f points -> it reads all dissolved solids"
        % (res["refractive"]["bias"], res["refractive"]["p90"])
    )
    json.dump(res, open(sys.argv[1] if len(sys.argv) > 1 else "taste_strip.json", "w"), indent=1)
