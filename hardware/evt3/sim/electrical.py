"""Deterministic sensitivity experiment. SI units, no vendor control-loop model."""

import json
import math
import re
from collections import defaultdict
from itertools import product
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def num(p):
    return float(re.match(r"[0-9.]+", p["value"])[0])


def rails(board):
    review = root / board / "output/review"
    parts = {p["ref"]: p for p in json.loads((review / "parts.json").read_text())}
    node = board == "node1"
    if node:
        assert parts["U6"]["mpn"] == "CH340B" and parts["U6"]["pins"]["15"] is None
    else:
        for ref in ("R101", "R102"):
            assert num(parts[ref]) == 5.1 and "GND" in parts[ref]["pins"].values()
        assert list(parts["C115"]["pins"].values()) == ["+3V3", "P_FB"]
        assert num(parts["C115"]) == 100
        if board == "nova":
            assert list(parts["U4"]["pins"].values()) == ["I2S_WS", "GND", "GND", "I2S_CLK", "+3V3", "MIC_RX"]
    # Bench targets on Node; display currents are independent test stimuli.
    cases = [(1, 110, 3), (2, 120, 1.5), (3, 130, 2)] if node else [(1, 108, 1.2 if board == "nova" else 0.8)]
    for i, r, load in cases:
        ic = parts[f"U{100 + i if node else 102}"]
        assert ic["mpn"] == ("LMR51635YDDCR" if node else "AP63200WU-7")
        ind = parts[f"L{100 + i}"]
        net = ind["pins"]["2"]
        assert ind["pins"]["1"] == ic["pins"]["5"]
        fb = ic["pins"]["1"]
        a, b = parts[f"R{r}"], parts[f"R{r + 1}"]
        assert set(a["pins"].values()) == {net, fb} and set(b["pins"].values()) == {fb, "GND"}
        caps = [
            p
            for p in parts.values()
            if p["ref"].startswith("C")
            and not p["dnp"]
            and set(p["pins"].values()) == {net, "GND"}
            and re.match(r"[0-9.]+u", p["value"])
        ]
        poly = sum(num(p) for p in caps if "POLY" in p["value"])
        ceramic = sum(num(p) for p in caps) - poly
        assert ceramic >= 44
        ratio = num(a) / num(b)
        tol = 0.001 if node else 0.01
        output = [
            ref * (1 + ratio * (1 + x * tol) / (1 + y * tol)) for ref, x, y in product((0.792, 0.808), (-1, 1), (-1, 1))
        ]
        yield net, num(ind) * 1e-6, ceramic, poly, load, min(output), max(output), 0.8 * (1 + ratio)


def transient(vin, ref, L, C, amp, fs, esr, limit, soft, delay, staged=False):
    # Cycle-averaged buck. Current changes are constrained by the inductor,
    # estimated peak limit, and a delayed current command with voltage feedback.
    # Delay and feedback bandwidth are assumptions, not chip internal parameters.
    dt = 1 / fs
    t_end = soft + 0.0035
    v = i = 0.0
    low = 100.0
    high = pk = start_peak = 0.0
    steps = max(1, round(delay / dt))
    history = [0.0] * steps
    prev = 0.0
    for j in range(math.ceil(t_end * fs)):
        t = j * dt
        goal = ref * min(t / soft, 1.0)
        factor = 1 if soft + 0.001 <= t < soft + 0.0025 else 0.15
        if staged:
            # Four independent loads, 125 us apart. A what-if, not a promise
            # about chip current waveforms or the network stack.
            k = sum(soft + 0.001 + m * 0.000125 <= t < soft + 0.0025 + m * 0.000125 for m in range(4))
            factor = 0.15 + 0.85 * k / 4
        demand = amp * factor * min(v / (ref * 0.9), 1.0)
        error = goal - (v + (i - demand) * esr)
        desired = max(0.0, demand + (C * ref / soft if t < soft else 0.0) + C * error / (delay * 3 + 10e-6))
        target = history[j % steps]
        history[j % steps] = desired
        ripple = max(0.0, v * (1 - v / vin) * dt / L)
        target = max(0.0, min(target, limit - ripple / 2))
        prev = i
        i += max(-v * dt / L, min((vin - v) * dt / L, target - i))
        v = max(0.0, v + (0.5 * (i + prev) - demand) * dt / C)
        at_load = v + (i - demand) * esr
        if t < soft + 0.0009:
            start_peak = max(start_peak, at_load)
        else:
            low = min(low, at_load)
            high = max(high, at_load)
        pk = max(pk, i + ripple / 2)
    return low, high, start_peak, pk


def sweep(board):
    node = board == "node1"
    vins = (9, 12, 24, 36) if node else (4.4, 4.75, 5, 5.25)
    fs = 1.1e6 if node else 500e3
    freqs = (990e3 * 0.915, fs, 1.21e6 * 1.085) if node else (0.94 * fs, fs, 1.06 * fs)
    min_on = 70 if node else 80
    hs, ls = (0.085, 0.045) if node else (0.125, 0.068)
    limit = 4.2 if node else 2.5
    out = []
    for net, L, mlcc, poly, amps, lo, hi, nom in rails(board):
        worst = 0.0
        mint = 10000
        hot = []
        rip = 0.0
        cases = []
        stages = []
        nominal = []
        for vi, vo, f, l_factor, c in product(vins, (lo, hi), freqs, (0.8, 1.2), (0.35, 0.8)):
            cap = (mlcc * c + poly * 0.8) * 1e-6
            d = vo / vi
            ton = 1e9 * d / f
            eff = min(f, d * 1e9 / min_on)
            di = vo * (1 - d) / (eff * L * l_factor)
            worst = max(worst, amps + di / 2)
            mint = min(mint, ton)
            rip = max(rip, 1e3 * di * (0.012 + 1 / (8 * eff * cap)))
            for tr, theta in product((5e-9, 15e-9), (48.5, 105.2) if node else (65.0, 89.0)):
                # 45 C ambient, steady peak load stress case, not measured theta-JA.
                power = (amps * amps + di * di / 12) * (d * hs + (1 - d) * ls) * 1.35 + 0.5 * vi * amps * tr * eff
                hot.append(45 + power * theta)
                if vi == (12 if node else 5) and f == fs and tr == 5e-9:
                    nominal.append(45 + power * theta)
            for lag in (3e-6, 12e-6):
                args = (vi, vo, L * l_factor, cap, amps, eff, 0.012, limit, 0.005 if node else 0.004, lag)
                cases.append(transient(*args))
                stages.append(transient(*args, staged=True))
        assert worst < limit and lo < nom < hi
        lc, uc, start, peak = zip(*cases)
        out.append(
            dict(
                rail=net,
                target_A=amps,
                mlcc_uF=mlcc,
                poly_uF=poly,
                static_V=[lo, hi],
                peak_A=worst,
                min_on_ns=mint,
                min_on_watch=mint < min_on,
                ripple_mV=rip,
                step_V=[min(lc), max(uc)],
                startup_max_V=max(start),
                simulated_peak_A=max(peak),
                thermal_stress_C=[min(hot), max(hot)],
                thermal_12V_or_5V_5ns_C=[min(nominal), max(nominal)],
                staged_V=[min(x[0] for x in stages), max(x[1] for x in stages)],
                transient_runs=len(cases) + len(stages),
                thermal_runs=len(hot),
            )
        )
    return out


def routes(board):
    data = root / board / "output/review"
    length = defaultdict(float)
    widths = defaultdict(set)
    via = defaultdict(int)
    for name in ("router.in", "router.out"):
        for line in (data / name).read_text().splitlines():
            op, n, *rest = line.split()
            if op == "v":
                via[n] += 1
            if op != "t":
                continue
            w, x, y, u, v, _ = map(float, rest)
            length[n] += math.hypot(x - u, y - v)
            widths[n].add(w)
    pairs = [(n, n[:-1] + "M") for n in sorted(length) if n.endswith("_DP")]
    if board == "node1":
        pairs.extend([("ETH_TXP", "ETH_TXN"), ("ETH_RXP", "ETH_RXN"), ("ETH_RD_P", "ETH_RD_N")])
    assert len(pairs) == (11 if board == "node1" else 2)
    result = []
    for p, n in pairs:
        assert length[n] and length[p]
        # Sensitivity only: outer-layer effective permittivity 2.8 to 3.6.
        skew = abs(length[p] - length[n])
        result.append(
            dict(
                pair=[p, n],
                copper_mm=[length[p], length[n]],
                vias=[via[p], via[n]],
                skew_ps=[skew * math.sqrt(er) / 0.299792458 for er in (2.8, 3.6)],
            )
        )
    # Thin isolated microstrip approximation. No pair coupling or guard copper.
    z = {}
    for n in sorted(widths):
        if n.endswith("_DP") or n.startswith("L_ANT_") or n in ("ETH_TXP", "ETH_RXP", "ETH_RD_P"):
            vals = []
            for w, h, er in product(widths[n], (0.1, 0.15, 0.2), (3.8, 4.5)):
                x = w / h
                ee = (er + 1) / 2 + (er - 1) / 2 / math.sqrt(1 + 12 / x)
                vals.append(
                    60 / math.sqrt(ee) * math.log(8 / x + x / 4)
                    if x < 1
                    else 120 * math.pi / math.sqrt(ee) / (x + 1.393 + 0.667 * math.log(x + 1.444))
                )
            z[n] = dict(widths_mm=sorted(widths[n]), length_mm=length[n], single_ended_ohm=[min(vals), max(vals)])
    return dict(pairs=result, strip_estimates=z)


def compact(v):
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, list):
        return list(map(compact, v))
    if isinstance(v, dict):
        return {k: compact(x) for k, x in v.items()}
    return v


if __name__ == "__main__":
    report = {}
    for b in ["node1", "nova", "prism"]:
        report[b] = {"regulators": sweep(b), "geometry": routes(b)}
    print(json.dumps(compact(report), indent=2, allow_nan=False))
