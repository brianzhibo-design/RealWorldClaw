"""Two other ways to get independent information, estimated from textbook constants.

  1. pH switch: a drop of alkali or acid in the cup decides which molecules may leave the liquid. How large is the effect?
  2. Separation by electric field instead of heat: a 10 cm electrophoresis channel for the ions of taste.

Usage: python alternatives.py out.json
"""

import json, sys

# name, pKa at 25 C, True for a base (volatile when it is not protonated)
VOL = [
    ("trimethylamine (fish going off)", 9.80, True),
    ("ammonia (protein breakdown)", 9.25, True),
    ("dimethylamine", 10.73, True),
    ("acetic acid (vinegar, souring)", 4.76, False),
    ("butyric acid (rancid butter)", 4.82, False),
    ("hydrogen sulphide (eggs, drains)", 7.0, False),
    ("hexanal, diacetyl (neutral)", None, False),
]
MOB = dict(K=7.62, NH4=7.62, Na=5.19, Ca=6.17, Mg=5.50, Li=4.01)  # limiting ionic mobility, 1e-8 m2/Vs


def free(pKa, base, pH):
    """Share of the molecule that is uncharged and can evaporate."""
    return 1.0 if pKa is None else 1 / (1 + 10 ** ((pKa - pH) if base else (pH - pKa)))


if __name__ == "__main__":
    res = {}
    print(
        "1. headspace of a dish at pH 6 after a drop of alkali (pH 11) or acid (pH 2.5), relative to the untouched dish"
    )
    for n, k, b in VOL:
        v = [free(k, b, p) / free(k, b, 6.0) for p in (11.0, 2.5)]
        res.setdefault("switch", []).append(dict(name=n, alkali=v[0], acid=v[1]))
        print("   %-36s alkali x%-10.3g acid x%.3g" % (n, *v))
    print(
        "   (hydrogen sulphide leaves with acid, amines leave with alkali, neutral aromas do not care: three draws separate three families)"
    )
    L, V, E = 0.10, 2000.0, 2000.0 / 0.10
    N = V / (2 * 0.025693)
    print("\n2. 10 cm channel at 2 kV: %.0f theoretical plates (diffusion only)" % N)
    res["plates"] = N
    for n, m in MOB.items():
        t = L / (m * 1e-8 * E)
        res.setdefault("arrival", {})[n] = t
        print("   %-4s arrives after %4.0f s" % (n, t))
    for a, b in (("Na", "Mg"), ("Mg", "Ca"), ("K", "Ca"), ("K", "NH4")):
        r = 0.25 * N**0.5 * abs(MOB[a] - MOB[b]) / ((MOB[a] + MOB[b]) / 2)
        res.setdefault("resolution", {})[a + "/" + b] = r
        print("   resolution %-3s/ %-4s %.1f" % (a, b, r))
    json.dump(res, open(sys.argv[1] if len(sys.argv) > 1 else "alternatives.json", "w"), indent=1)
