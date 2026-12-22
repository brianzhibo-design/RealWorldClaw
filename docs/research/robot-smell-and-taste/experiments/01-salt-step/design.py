"""Design of experiment 1: read the conductivity of a soup, add weighed salt, read again - on 30 portions.

What it answers
  1. Which "salt" does the reading follow: the salt that was weighed in, or all sodium (with that of glutamate) written as salt?
  2. How large are the errors of a good probe, of a cheap pen that was never calibrated, and of one single reading without the salt step?
  3. What does one more reading, taken while the stock is still unsalted, add?
  4. How many different stocks do 30 portions need, and how reliable is the verdict when the method works and when it does not?
  5. Can the test fail at all: what happens to a guess that never looks at the probe?
  6. How exact must the probe and the scales be?
  7. What would a refractometer read as sugar in the same portions?

The soups are random recipes, not measurements. Conductivity follows the rule of code/taste_strip.py; the read-out is the one of
code/fusion.py (`known_step`), written for weighed masses. Both share the same kind of curve, so the errors here are on the good side.
Nobody has run the experiment yet.
Usage: python design.py design.json      (a few seconds)
"""

import json, math, os, sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "code"))
from taste_strip import dish, measure

# ---- the experiment
PORTIONS, STOCKS, STOCK_G = 30, 6, 400.0  # portions, different stocks, g of stock in each portion
LIMIT, STRICT = 0.25, 0.10  # percentage points: a portion off by more than LIMIT is a miss; STRICT is only reported
PASS, FAIL = 3, 7  # misses: up to PASS the method stands, from FAIL on it is refuted, in between 30 more portions
PASS_60 = 9  # misses allowed in both batches together
HIDDEN, STEP = (0.10, 1.30), (0.40, 0.70)  # % salt that comes with the hidden pack ; % salt added in the weighed step.
# The two are drawn independently: if the step grew with the hidden salt, its weight alone would give the answer away (see 5).
# ---- hidden pack: chance that an ingredient is used, smallest and largest amount, g per portion
PACK = dict(
    msg=(0.7, 0.4, 4.0),
    soy=(0.5, 2.0, 5.0),
    sugar=(0.6, 4.0, 24.0),
    vinegar=(0.5, 4.0, 20.0),
    oil=(0.7, 4.0, 30.0),
    starch=(0.5, 2.0, 8.0),
)
# ---- assumed soups and scatter
POTASSIUM = (0.005, 0.05)  # mol/L in the unsalted stock, the range of code/taste_strip.py
OWN_SALT = (0.02, 0.15)  # %, sodium of the unsalted stock written as salt
SOY_SALT, SOY_SD = 0.15, 0.015  # g of salt per g of soy sauce, bottle to bottle
READ = 0.01  # relative, one conductivity value (the middle one of three)
BETWEEN = 0.01  # relative change of the probe between two readings of a portion (1 C without compensation is 2 %)
GAIN_A, GAIN_B = 0.01, 0.20  # unknown gain: meter checked with the six salt solutions, pen that was never calibrated
SHAPE_B = 0.02  # relative error of the pen's ratio (curve, range switching)
SCALE_M, SCALE_SALT = 1.0, 0.01  # g, balance for the soup, balance for the salt
EVAPORATION = (5.0, 25.0)  # g of water lost while the portion is heated
LAB, LABEL = 0.05, 0.10  # relative error of the laboratory's sodium value, of the label on the soy sauce
# ---- read-out, the same numbers as code/fusion.py
A, W, NATURAL, CURVE, OTHER = 126.4, 73.5 + 38, 0.0275, 0.32, 0.02
PCT = 5.844  # % salt = mol/L x 5.844
STOCK_SALT = 0.08  # %, what an unsalted stock is believed to contain when nobody has measured it
MSG_AS_SALT = 58.44 / 187.13  # g of salt with the sodium of 1 g of monosodium glutamate (monohydrate)
# ---- refractometer, degrees Brix per % of each substance; reading error of a hand-held one
BRIX = dict(sugar=1.0, salt=0.0017 / 0.00143, msg=0.0018 / 0.00143, solids=0.0018 / 0.00143, acetic=0.5)
BRIX_READ = 0.14


def h(c, b=NATURAL):
    """Conductivity (mS/cm, 25 C) the read-out expects at c mol/L of salt over a natural background b."""
    return (A * c + W * b) * (1 - CURVE * np.sqrt(c + b + OTHER))


def dose(soup, salt):
    """What the weighed step does to the concentration: c1 = d c0 + e (mol/L)."""
    return soup / (soup + salt), 100 * salt / (soup + salt) / PCT


def one_round(c, b, ratio, d, e):
    """One step of the read-out; exactly one column of the workbook."""
    g0, g1 = 1 - CURVE * np.sqrt(c + b + OTHER), 1 - CURVE * np.sqrt(d * c + e + b + OTHER)
    return np.clip(((A * e + W * b) * g1 - ratio * W * b * g0) / (A * (ratio * g0 - d * g1)), 0, 1.0)


def solve(ratio, soup, salt, rounds=6):
    """Final salt (% of the whole portion) from the ratio of the two readings."""
    d, e = dose(soup, salt)
    c = np.full(np.shape(ratio), 0.1)
    for _ in range(rounds):
        c = one_round(c, NATURAL, ratio, d, e)
    return (d * c + e) * PCT


def solve3(ratio, stock_ratio, soup, salt, stock_g, rounds=4):
    """The same with a third reading: stock_ratio = unsalted stock / portion before the step. It replaces the assumed background."""
    d, e = dose(soup, salt)
    c, b = np.full(np.shape(ratio), 0.1), np.full(np.shape(ratio), NATURAL)
    for _ in range(6):
        c = one_round(c, b, ratio, d, e)
    for _ in range(rounds):
        b = np.clip(stock_ratio * h(c, b) / (W * soup / stock_g * (1 - CURVE * np.sqrt(b * soup / stock_g + OTHER))), 0, 0.5)
        c = one_round(c, b, ratio, d, e)
    return (d * c + e) * PCT + STOCK_SALT * stock_g / (soup + salt)


def single(k, rounds=6):
    """Salt from one reading of a calibrated meter, with the same curve and the same assumed background."""
    c = np.full(np.shape(k), 0.1)
    for _ in range(rounds):
        c = np.clip((k / (1 - CURVE * np.sqrt(c + NATURAL + OTHER)) - W * NATURAL) / A, 0, 1.0)
    return c * PCT


def true_conductivity(Na, K, Cl, oil, curve=0.32):
    return (50.1 * Na + 73.5 * K + 76.3 * Cl + 38 * (Na + K - Cl)) * (1 - curve * np.sqrt(Na + K + 0.02)) * (1 - oil) ** 1.5


def packs(r, shape):
    """Hidden pack and weighed step (g) for every portion."""
    p = {k: r.uniform(lo, hi, shape) * (r.random(shape) < q) for k, (q, lo, hi) in PACK.items()}
    p["salt"] = np.clip(r.uniform(*HIDDEN, shape) / 100 * STOCK_G - SOY_SALT * p["soy"], 0, None)
    p["step"] = r.uniform(*STEP, shape) / 100 * STOCK_G
    return p


def run(r, experiments, n_stocks=STOCKS, p=None, potassium=POTASSIUM, read=READ, between=BETWEEN, shape_b=SHAPE_B, scale=(SCALE_M, SCALE_SALT), curve=CURVE, drag=0.0):
    """Many experiments of 30 portions (experiments x portions): what is truly in the bowl, what is written down, what every method reports.
    curve: how strongly the soups really bend; drag: conductivity lost per % of sugar (thicker water slows the ions)."""
    shape, st = (experiments, PORTIONS), (experiments, n_stocks)
    pick = np.tile(np.arange(PORTIONS) * n_stocks // PORTIONS, (experiments, 1))
    each = lambda v: np.take_along_axis(v, pick, 1)
    noise = lambda x, s=shape: np.exp(r.normal(0, x, s))
    K_s, own_s, solids_s = r.uniform(*potassium, st), r.uniform(*OWN_SALT, st), r.uniform(0, 1.5, st)
    soy_salt = r.normal(SOY_SALT, SOY_SD, (experiments, 1))
    p = packs(r, shape) if p is None else p
    total = STOCK_G + sum(p[k] for k in PACK) + p["salt"] - r.uniform(*EVAPORATION, shape)
    sodium = STOCK_G * each(own_s) / 100 + p["salt"] + p["soy"] * soy_salt + MSG_AS_SALT * p["msg"]  # g, before the step
    glu = p["msg"] + 0.015 * p["soy"]  # g; soy sauce brings some glutamate too
    K = STOCK_G / 1000 * each(K_s) + p["soy"] / 1000 * 0.10  # mol

    def reading(added):
        water = (total + added - p["oil"]) / 1000  # L of the watery part
        oil = 0.5 * p["oil"] / 0.92 / (total + added)  # half of the oil is stirred in
        slow = 1 - drag * 100 * p["sugar"] / (total + added)
        return slow * true_conductivity((sodium + added) / 58.44 / water, K / water, (sodium + added - MSG_AS_SALT * glu) / 58.44 / water, oil, curve)

    k0, k1 = reading(0.0), reading(p["step"])
    ks = true_conductivity(own_s / PCT, K_s, own_s / PCT, 0.0, curve)
    end = total + p["step"]
    out = dict(k0=k0, k1=k1, share=p["step"] / (sodium + p["step"]))
    out["M"], out["m"] = total + r.normal(0, scale[0], shape), p["step"] + r.normal(0, scale[1], shape)
    for name, gain, bend in (("A", GAIN_A, 0.0), ("B", GAIN_B, shape_b)):
        g, w = noise(gain, (experiments, 1)), noise(bend, (experiments, 1))
        x0, x1, xs = k0 * noise(read), k1 * w * noise(read) * noise(between), ks * noise(read, st)
        out["read" + name] = g * x0, g * x1, g * xs
        out[name] = solve(x1 / x0, out["M"], out["m"])
        out[name + "3"] = solve3(x1 / x0, each(xs) / x0, out["M"], out["m"], STOCK_G)
        out[name + "1"] = single(g * x1)
    out["sodium"] = 100 * (sodium + p["step"]) / end  # all sodium written as salt
    out["salt"] = out["sodium"] - 100 * MSG_AS_SALT * p["msg"] / end  # without the glutamate that was weighed in
    out["own"], out["soy"] = own_s, soy_salt
    known = out["sodium"] - (STOCK_G * each(own_s) + 100 * p["soy"] * soy_salt) / end
    out["with_lab"] = known + (STOCK_G * each(own_s * noise(LAB, st)) + 100 * p["soy"] * soy_salt * noise(LAB, (experiments, 1))) / end
    out["no_lab"] = known + (STOCK_G * STOCK_SALT + 100 * p["soy"] * soy_salt * noise(LABEL, (experiments, 1))) / end
    # refractometer: "sugar" after taking off the salt, and after taking off the salt and the reading of the unsalted stock
    out["brix_stock"] = BRIX["solids"] * solids_s + BRIX["salt"] * own_s + r.normal(0, BRIX_READ, st)
    rest = BRIX["solids"] * (each(solids_s) * STOCK_G + 50 * p["starch"] + 15 * p["soy"]) + BRIX["msg"] * 100 * p["msg"] + BRIX["acetic"] * 5 * p["vinegar"]
    out["added"] = 100 * p["sugar"] / end
    out["brix"] = out["added"] + BRIX["salt"] * out["salt"] + rest / end + r.normal(0, BRIX_READ, shape)
    out["sugar"] = out["brix"] - BRIX["salt"] * out["sodium"]
    out["sugar_less_stock"] = out["sugar"] - each(out["brix_stock"] - BRIX["salt"] * own_s) * STOCK_G / end
    return out


p90 = lambda e: float(np.percentile(np.abs(e), 90))
summary = lambda e: dict(p90=p90(e), bias=float(np.median(e)), miss=float((np.abs(e) > LIMIT).mean()), strict=float((np.abs(e) > STRICT).mean()))


def verdicts(err):
    k = (np.abs(err) > LIMIT).sum(1)
    return dict(stands=float((k <= PASS).mean()), unclear=float(((k > PASS) & (k < FAIL)).mean()), refuted=float((k >= FAIL).mean()))


WAYS = (
    ("A", "two readings, probe A"),
    ("B", "two readings, pen B, never calibrated"),
    ("A3", "three readings, probe A"),
    ("B3", "three readings, pen B"),
    ("A1", "one reading, A calibrated"),
    ("B1", "one reading, B never calibrated"),
)
CASES = (
    ("as assumed", {}, 1),
    ("all errors twice as large", {}, 2),
    ("all errors three times as large", {}, 3),
    ("stocks with twice the potassium", dict(potassium=(0.01, 0.10)), 1),
    ("scatter of a reading 3 % instead of 1 %", dict(read=0.03), 1),
    ("soups bend less (0.26, not 0.32)", dict(curve=0.26), 1),
    ("soups bend more (0.38, not 0.32)", dict(curve=0.38), 1),
    ("sugar slows the ions, 2 % for each 1 %", dict(drag=0.02), 1),
)

if __name__ == "__main__":
    res = dict(assumed=dict(portions=PORTIONS, stocks=STOCKS, stock_g=STOCK_G, limit=LIMIT, stands_up_to=PASS, refuted_from=FAIL, stands_up_to_of_60=PASS_60, read=READ, between=BETWEEN, gain_A=GAIN_A, gain_B=GAIN_B, shape_B=SHAPE_B, lab=LAB, label=LABEL, potassium=POTASSIUM))
    r = np.random.default_rng(1)
    worst = 0.0
    for _ in range(300):
        d = dish(r)
        q = measure(d, np.random.default_rng(0), nz=0.0)
        if q:
            worst = max(worst, abs(true_conductivity(d["NaCl"] + d["MSG"], d["K"] + d["KCl"], d["NaCl"] + d["KCl"], d["oil"]) / q["k"] - 1))
    c, b = np.meshgrid(np.linspace(0.02, 0.3, 40), np.linspace(0.006, 0.11, 30))
    d, e = dose(430.0, 2.4)
    known = solve(h(d * c + e) / h(c), 430.0, 2.4) - (d * c + e) * PCT
    third = solve3(h(d * c + e, b) / h(c, b), h(0 * c, b * 430 / STOCK_G) / h(c, b), 430.0, 2.4, STOCK_G) - (d * c + e) * PCT - STOCK_SALT * STOCK_G / 432.4
    print("checks: conductivity rule against code/taste_strip.py %.0e ; read-out returns the salt it was given: two readings %.0e, three readings %.0e points" % (worst, np.abs(known).max(), np.abs(third).max()))

    X = run(r, 4000)
    res["range"] = {k: [float(v) for v in np.percentile(X[k], (5, 95))] for k in ("sodium", "share", "k0", "k1")}
    print("\n1-3. errors in percentage points of the final salt; %d portions from %d stocks, repeated 4000 times" % (PORTIONS, STOCKS))
    print("   final salt %.2f-%.2f %%, the step is %.0f-%.0f %% of it, readings after the step %.0f-%.0f mS/cm (5-95 %%)" % (*res["range"]["sodium"], *(100 * v for v in res["range"]["share"]), *res["range"]["k1"]))
    for k, lab in WAYS:
        v = {n: summary(X[k] - X[n]) for n in ("sodium", "salt")}
        res.setdefault("errors", {})[k] = v
        for n, what in (("sodium", "all sodium"), ("salt", "without glutamate")):
            x = v[n]
            print("   %-38s %-18s 90 %% within %.3f, bias %+.3f, off by more than %.2f: %4.1f %%, more than %.2f: %4.1f %%" % (lab if n == "sodium" else "", what, x["p90"], x["bias"], LIMIT, 100 * x["miss"], STRICT, 100 * x["strict"]))
    for k, lab in (("with_lab", "stocks and soy sauce measured by a laboratory"), ("no_lab", "no laboratory: label of the soy sauce, %.2f %% for every stock" % STOCK_SALT)):
        res[k] = p90(X[k] - X["sodium"])
        print("   the truth itself, %s: 90 %% within %.3f" % (lab, res[k]))

    print("\n4. verdict: up to %d misses stands, %d-%d unclear, %d or more refuted" % (PASS, PASS + 1, FAIL - 1, FAIL))
    for lab, kw in (("as assumed", {}), ("twice the potassium", dict(potassium=(0.01, 0.10)))):
        for n in (5, 6, 10):
            X = run(np.random.default_rng(7), 4000, n, **kw)
            for k in "AB":
                v = verdicts(X[k] - X["sodium"])
                res.setdefault("stocks", {}).setdefault(lab, {}).setdefault(k, {})[str(n)] = v
                print("   %-20s %2d stocks, %s: stands %5.1f %%, unclear %4.1f %%, refuted %4.1f %%" % (lab, n, k, *(100 * x for x in v.values())))
    for lab, kw, f in CASES:
        X = run(np.random.default_rng(8), 4000, **kw)
        for k in ("A", "A3", "A1"):
            e = f * (X[k] - X["sodium"])
            v = dict(verdicts(e), p90=p90(e))
            res.setdefault("cases", {}).setdefault(lab, {})[k] = v
        v = res["cases"][lab]
        print("   %-40s A 90 %% within %.3f -> stands %5.1f %%, unclear %4.1f %%, refuted %5.1f %% | A3 %.3f | A1 %.3f" % (lab, v["A"]["p90"], *(100 * v["A"][x] for x in ("stands", "unclear", "refuted")), v["A3"]["p90"], v["A1"]["p90"]))
    pmf = lambda p, k: math.comb(PORTIONS, k) * p**k * (1 - p) ** (PORTIONS - k)
    upto = lambda p, k: sum(pmf(p, i) for i in range(k + 1))
    for p in (0.02, 0.10, 0.25, 0.40):
        v = dict(stands=upto(p, PASS), refuted=1 - upto(p, FAIL - 1))
        v["stands_after_60"] = v["stands"] + sum(pmf(p, i) * upto(p, PASS_60 - i) for i in range(PASS + 1, FAIL))
        res.setdefault("binomial", {})[str(p)] = v
        print("   if %2.0f %% of all portions were misses: stands %5.1f %%, refuted %5.1f %% ; stands with the second batch (up to %d of 60) %5.1f %%" % (100 * p, 100 * v["stands"], 100 * v["refuted"], PASS_60, 100 * v["stands_after_60"]))

    print("\n5. a guess that never looks at the probe")
    X = run(np.random.default_rng(11), 4000)
    y, m = X["sodium"], X["m"]
    line = np.polyfit(m.ravel(), y.ravel(), 1)
    for lab, g in (("always the average salt", y.mean()), ("best straight line from the weight of the step", np.polyval(line, m))):
        e = g - y
        v = dict(verdicts(e), p90=p90(e))
        res.setdefault("guess", {})[lab] = v
        print("   %-48s 90 %% within %.3f -> stands %4.1f %%, unclear %4.1f %%, refuted %5.1f %%" % (lab, v["p90"], 100 * v["stands"], 100 * v["unclear"], 100 * v["refuted"]))

    print("\n6. two readings, 90 % error in points when one thing gets worse (A ; pen B)")
    for lab, kw in (
        ("as assumed", {}),
        ("ratio of the pen off by 3 %", dict(shape_b=0.03)),
        ("ratio of the pen off by 5 %", dict(shape_b=0.05)),
        ("probe moves 2 % between the readings (1 C)", dict(between=0.02)),
        ("probe moves 5 %", dict(between=0.05)),
        ("salt weighed to 0.1 g", dict(scale=(1.0, 0.1))),
        ("soup weighed to 5 g", dict(scale=(5.0, 0.01))),
    ):
        X = run(np.random.default_rng(9), 2000, **kw)
        v = [p90(X[k] - X["sodium"]) for k in "AB"]
        res.setdefault("tolerance", {})[lab] = v
        print("   %-44s %.3f ; %.3f" % (lab, *v))

    X = run(np.random.default_rng(10), 2000)
    print("\n7. refractometer read as sugar")
    for k, lab in (("sugar", "salt taken off exactly"), ("sugar_less_stock", "salt and the reading of the unsalted stock taken off")):
        e = X[k] - X["added"]
        v = dict(bias=float(np.median(e)), p90=p90(e), over_half_point=float((np.abs(e) > 0.5).mean()))
        res.setdefault("refractometer", {})[k] = v
        print("   %-55s bias %+.1f points, 90 %% within %.1f, more than 0.5 off in %.0f %% of the portions" % (lab, v["bias"], v["p90"], 100 * v["over_half_point"]))
    json.dump(res, open(sys.argv[1] if len(sys.argv) > 1 else "design.json", "w"), indent=1)
