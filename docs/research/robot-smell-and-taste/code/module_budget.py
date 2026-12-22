"""Time, power, wear, consumables, yield and test time of the module - arithmetic on stated assumptions.

What it answers
  1. How long does one comparison take and does it fit the 3.5 W steady limit of the RealWorldClaw module draft (5 V, 700 mA)?
  2. How long does a sorbent film last, and what does a month cost, when every dish - or only a few a day - gets the deep reading?
  3. What does testing modules before assembly do to the yield?
  4. How many units can one end-of-line tester pass in a year, with and without a multi-gas calibration of every unit?
  5. What do the parts of one unit cost at about a thousand units?

Everything under ASSUMED is a design value or an estimate, not a measurement. Prices are rough planning figures.
Usage: python module_budget.py out.json
"""

import json, sys
import numpy as np

ASSUMED = dict(
    ambient=25.0,  # C
    cup=37.0,  # C, the cup is held at mouth temperature
    sample_g=2.0,  # g of food in the cup
    cup_JK=2 * 4.0 + 6 * 0.5,  # J/K, 2 g of food and 6 g of steel or glass
    cup_W=1.5,  # W, limit of the cup heater
    cup_loss_WK=0.012,  # W/K, loss of the insulated cup
    trap_JK=0.073,  # J/K, film, foil and heater
    trap_loss_WK=0.0027,  # W/K, loss of the trap without the fan
    fan_factor=3.0,  # the fan multiplies that loss
    ramp=4.0,  # C/s
    T0=30.0,  # C, start of the ramp
    T1=240.0,  # C, end of the ramp; the 5 mL design releases its last odorant at 219 C
    draw_mL=5.0,  # mL of headspace per reading
    draw_flow=30.0,  # mL/min
    pump_W=0.30,
    fan_W=0.15,
    sensor_W=0.20,
    logic_W=0.25,
    driver=0.90,  # efficiency of the heater drivers
    limit_W=3.5,  # steady limit in the module draft
)
WEAR = dict(
    cycles=100,  # ramps a film survives; a sorbent-tube guide quotes about 100
    blank=1,  # blank ramps per session
    reference=3,  # reference ramps per session
)
COST = dict(film=10.0, strip=2.0, wash=0.05)  # CNY per piece, planning figures for > 10 000 pieces
# USD per unit at about 1000 units, low and high estimate
BOM = (
    ("2 gas sensors (BME688 class; public prices USD 6.3-8.3 each)", 13, 17),
    ("electrochemical front end (AD5941 class; list price USD 6.8 at 1000)", 7, 8),
    ("microcontroller, power, connectors, board (estimate)", 5, 8),
    ("5 V diaphragm pump (public single-piece price USD 5.5)", 3, 6),
    ("trap holder, heater, sensor cell, inert tubing (estimate)", 6, 12),
    ("cup, lid, seals, strip contacts, probe (estimate)", 5, 10),
    ("assembly and test (estimate)", 8, 15),
)


def steps():
    """Seconds each step of a comparison takes on its own."""
    a = ASSUMED
    warm = lambda T: a["cup_JK"] * (a["cup"] - T) / (a["cup_W"] * a["driver"] - a["cup_loss_WK"] * (a["cup"] - T) / 2)
    draw, up = a["draw_mL"] / a["draw_flow"] * 60, (a["T1"] - a["T0"]) / a["ramp"] + 8
    G = a["trap_loss_WK"] * a["fan_factor"]
    cool = a["trap_JK"] / G * np.log((a["T1"] - a["ambient"]) / (40.0 - a["ambient"]))
    return dict(warm_room=warm(22.0), warm_fridge=warm(4.0), draw=draw, ramp=up, cool=cool)


def timeline(s, seq):
    """seq: list of (what the trap does, seconds or None for the natural length, cup being heated). Returns total time, peak power, energy."""
    a = ASSUMED
    t, E, peak, rows = 0.0, 0.0, 0.0, []
    for what, dur, heating in seq:
        d = dur if dur is not None else s[what]
        base = (
            a["logic_W"]
            + a["sensor_W"]
            + (a["cup_W"] if heating else a["cup_loss_WK"] * (a["cup"] - a["ambient"]) / a["driver"])
        )
        tt = np.linspace(0, d, 200)
        T = a["T0"] + a["ramp"] * tt
        P = (
            base
            + {
                "ramp": np.where(T < a["T1"], a["trap_JK"] * a["ramp"] + a["trap_loss_WK"] * (T - a["ambient"]), 0)
                / a["driver"]
                + a["pump_W"] * 0.3,
                "cool": np.full(200, a["fan_W"]),
                "draw": np.full(200, a["pump_W"]),
                "warm": np.zeros(200),
            }["warm" if what.startswith("warm") else what]
        )
        rows.append(dict(step=what, start=t, seconds=float(d), peak=float(P.max()), cup=bool(heating)))
        t += d
        E += float(P.mean() * d)
        peak = max(peak, float(P.max()))
    return dict(seconds=float(t), peak_W=peak, joule=E, steps=rows)


if __name__ == "__main__":
    res = dict(assumed=ASSUMED, wear=WEAR, cost=COST)
    s = steps()
    res["steps"] = {k: float(v) for k, v in s.items()}
    print("1. steps (s): " + ", ".join("%s %.0f" % kv for kv in s.items()))
    wait = lambda need, used: [("warm_room", max(0.0, need - used), True)] if need > used else []
    A = (
        [("ramp", None, True), ("cool", None, True)]
        + wait(s["warm_room"], s["ramp"] + s["cool"])
        + [("draw", None, False), ("ramp", None, False)]
    )
    B = (
        [("warm_fridge", None, True), ("draw", None, True), ("ramp", None, True), ("cool", None, True)]
        + wait(s["warm_room"], s["draw"] + s["ramp"] + s["cool"])
        + [("draw", None, False), ("ramp", None, False)]
    )
    for lab, q in (("reference stored on a film", A), ("reference is a kept portion from the fridge", B)):
        v = timeline(s, q)
        res.setdefault("timeline", {})[lab] = v
        print(
            "   %-46s %.1f min, peak %.2f W (limit %.1f), %.0f J = %.3f Wh"
            % (lab, v["seconds"] / 60, v["peak_W"], ASSUMED["limit_W"], v["joule"], v["joule"] / 3600)
        )
    one = s["draw"] + s["ramp"] + s["cool"]
    print("   each further film reading: %.0f s" % one)
    res["further_reading_s"] = float(one)

    print(
        "\n2. film life and running cost (film %.0f ramps, %.0f CNY; strip %.0f CNY)"
        % (WEAR["cycles"], COST["film"], COST["strip"])
    )
    over = WEAR["blank"] + WEAR["reference"]
    for n in (20, 100):
        for lab, ramps, strips in (
            ("deep reading of every dish, 2 sessions a day", 2 * over + n, 0),
            ("strip on every dish", 0, n),
            ("probe on every dish, deep reading of 2 batches a day", 2 * (over + 1), 0),
            ("the same + strips on 5 % of dishes", 2 * (over + 1), 0.05 * n),
        ):
            life = WEAR["cycles"] / ramps if ramps else np.inf
            c = 30 * (ramps / WEAR["cycles"] * COST["film"] + strips * COST["strip"] + n * COST["wash"])
            m = ramps * one / 60
            res.setdefault("strategy", []).append(
                dict(
                    dishes=n,
                    plan=lab,
                    ramps=ramps,
                    film_days=None if np.isinf(life) else float(life),
                    cny_month=float(c),
                    cny_dish=float(c / 30 / n),
                    minutes_day=float(m),
                )
            )
            print(
                "   %3d dishes/day, %-54s film lasts %5s days, trap busy %4.0f min/day, %6.0f CNY/month = %.2f CNY/dish"
                % (n, lab, "-" if np.isinf(life) else "%.1f" % life, m, c, c / 30 / n)
            )

    print("\n3. yield of a unit made of 5 modules (cup, trap, sensor cell, electrochemistry, control)")
    for y in (0.90, 0.95, 0.98, 0.99):
        u = y**5
        res.setdefault("yield", []).append(dict(module=y, untested=u, tested=0.99))
        print(
            "   module yield %.0f %%: assembled blindly %.0f %% good units ; modules tested first: %.0f %% (only the joining step can fail, assumed 99 %%), %.0f %% of modules scrapped singly"
            % (100 * y, 100 * u, 99, 100 * (1 - y))
        )
    print(
        "   a unit yield above 95 % without testing the modules would need every module above {:.1f} %".format(
            100 * 0.95**0.2
        )
    )
    res["module_yield_needed"] = 0.95**0.2

    print("\n4. end-of-line test, one slot, 250 days of 8 h")
    sec = 250 * 8 * 3600
    short, full = (
        180.0,
        6 * 5 * 300.0,
    )  # leak + heater + blank ramp + one reference ramp ; six gases at five levels, 5 min each
    for lab, t in (
        ("leak, heater, blank and one reference ramp (3 min)", short),
        ("six gases at five levels, 5 min each (2.5 h)", full),
    ):
        res.setdefault("test", {})[lab] = sec / t
        print("   %-54s %6.0f units per slot and year" % (lab, sec / t))
    lo, hi = sum(b[1] for b in BOM), sum(b[2] for b in BOM)
    res["bom"] = dict(items=BOM, low=lo, high=hi)
    print("\n5. parts, assembly and test of one unit at about 1000 units: USD %d-%d" % (lo, hi))
    for n, a, b in BOM:
        print("   %-72s %2d-%2d" % (n, a, b))
    for c in (50, 200):
        print(
            "   film life %3d ramps instead of %d: a film lasts %.0f days at 10 ramps a day"
            % (c, WEAR["cycles"], c / 10)
        )
    json.dump(res, open(sys.argv[1] if len(sys.argv) > 1 else "module_budget.json", "w"), indent=1)
