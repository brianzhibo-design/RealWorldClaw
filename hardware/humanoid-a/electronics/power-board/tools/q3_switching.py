"""Q3 (SQJ409EP) switching stress when the E-stop is pressed or released under load (stdlib only).

Run:
    python3 -B tools/q3_switching.py          # full table, up to about 1 min
    from q3_switching import check             # short version used by verify_sch.py, about 3 s

Reads R4, R5, R33, C7 and C3 from power-board.kicad_sch. All results are calculated, nothing is measured.

Data taken from excerpts (the full Vishay datasheet with its safe-operating-area plot could not be opened):
    Vishay Doc 77707: IDM -150 A, EAS 84 mJ / IAS -41 A at L = 0.1 mH, RthJC 2.2 K/W, TJ max 175 C,
        RDS(on) 7.0 mohm at -10 V; distributor pages: Ciss 8.4 nF typ / 11 nF max, Qg 170 nC typ / 260 nC max
        at 10 V, |VGS(th)| 1.5-2.5 V.
    ST3215 stall 2.7 A, STS3250 stall 4.2 A at 12 V (shop pages); TPS25982 limit accuracy +-8 %, fast trip at
        2.1 x ILIM.
Assumptions: threshold 0.9 V when hot, gain factor 20-100 A/V2, capacitor ESR, battery path 66 mohm / 0.5 uH,
    W05 with its return 5 mohm / 0.15 uH (left out when pressing, which gives higher heating).

Heating: silicon follows K * sqrt(t) for short pulses. K comes from the avalanche rating itself: 41 A at 52 V for
79 us must not raise the junction by more than 150 K, so K is an upper bound. Current crowding at low VGS is not
modelled; check it against the original SOA plot.
"""
import math
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

IDM, TJ_MAX, RTH_JC = 150.0, 175.0, 2.2
IAS, L_AS, V_AV = 41.0, 1e-4, 1.3 * 40
K_TH = 150.0 / (math.sqrt(2) / 3 * IAS * V_AV * math.sqrt(L_AS * IAS / V_AV))   # K/W/sqrt(s)
TJ0 = 125.0            # junction before switching: layout target, see design notes
UVLO_STOP = 8.51       # U2/U3 switch off below this input voltage
VBAT = 12.6
SERVO_A = 16 * 2.7 + 2 * 4.2
I_LIMITED = 4 * 1465 / 182.11 * 1.08                  # four ports at the eFuse limit, +8 %
I_TRANSIENT = min(SERVO_A, 4 * 2.1 * 1465 / 182.11)   # all servos stalled, before the 4.7 ms eFuse timer ends

# |VGS(th)| [V], gain [A/V2], two junction drops of Q6 + D16 at 1 mA [V]
CORNERS = [("cold, high threshold", 2.5, 60, 1.27), ("25 C, low threshold", 1.5, 60, 1.27),
           ("hot, low gain", 0.9, 20, 1.03), ("hot, high gain", 0.9, 100, 1.03)]
SLOPE = 0.18           # V per decade for Q6 + D16
UPSTREAM = ((470e-6, 0.089), (220e-6, 0.155), (24e-6, 0.010))    # C1, C8, buck input ceramics
R_BAT, L_BAT = 0.066, 0.5e-6
R_W05, L_W05 = 0.005, 0.15e-6
CORE_CAPS = ((100e-6, 0.3), (20e-6, 0.005))       # Core Board H; ceramics count half because of DC bias


def bus_caps(c3, core=CORE_CAPS):
    """+12V_SW capacitors as (farad, ohm)."""
    return (((c3, 0.08),) if c3 else ()) + core


class Fet:
    def __init__(self, vth, gain, ciss, qg, crss=0.7e-9, rds=7e-3):
        self.vth, self.gain, self.crss, self.cgs = vth, gain, crss, ciss - crss
        self.cgd0 = max((qg - self.cgs * 10 - crss * 19.5) / (10 - vth), crss)
        self.rs = max(rds - 1 / (2 * gain * (10 - vth)), 1e-3)

    def amps(self, v, u):
        ov = v - self.vth
        if ov <= 0 or u <= 0:
            return 0.0
        sat = self.gain * ov * ov
        if u - self.rs * sat >= ov:
            return sat
        a, b = -self.rs * self.gain, 1 + 2 * self.rs * self.gain * ov
        x = (-b + math.sqrt(b * b + 4 * a * u)) / (2 * a)
        return self.gain * (2 * ov * x - x * x)

    def q_gd(self, w):
        return self.cgd0 * w if w < 0 else self.crss * w + (self.cgd0 - self.crss) * 0.5 * w / (w + 0.5)


def _root(f, lo, hi, tol):
    """Zero of an increasing function, clamped to [lo, hi]."""
    flo, fhi, side = f(lo), f(hi), 0
    if flo >= 0:
        return lo
    if fhi <= 0:
        return hi
    for i in range(60):
        m = (lo + hi) / 2 if i % 4 == 3 else (lo * fhi - hi * flo) / (fhi - flo)
        fm = f(m)
        if fm < 0:
            lo, flo, fhi, side = m, fm, fhi / 2 if side < 0 else fhi, -1
        else:
            hi, fhi, flo, side = m, fm, flo / 2 if side > 0 else flo, 1
        if hi - lo < tol:
            break
    return (lo + hi) / 2


def _heating(power, dt):
    n = max(1, round(5e-6 / dt), len(power) // 500)
    p = [sum(power[i:i + n]) / n for i in range(0, len(power), n)]
    z = [min(K_TH * math.sqrt(i * n * dt), RTH_JC) for i in range(len(p) + 1)]
    return max(sum(p[j] * (z[a - j] - z[a - j - 1]) for j in range(a)) for a in range(1, len(p) + 1))


def simulate(part, fet, drop, press, caps, amps=0.0, load_ohm=None, vbat=VBAT, old=False, dt=5e-7, t_end=0.03):
    """Press or release the button at t = 0. old = circuit before Q6/D16/R33: R4 directly on the gate.

    Press: all capacitors sit next to Q3, the load draws a constant current. Release: caps is C3 only, the core
    board capacitors charge through W05.
    """
    r4, r5, r33, c7 = part["R4"], part["R5"], part["R33"], part["C7"]
    cg = fet.cgs + (c7 if old else 0.0)
    v_on = vbat * r4 / (r4 + r5)

    def load(vo):
        return (amps if vo > -0.6 else 0.0) + (max(vo, 0.0) / load_ohm if load_ohm else 0.0)

    if press:
        pull = v = min(v_on, 12.0)
        i_bat = load(vbat)
        u = _root(lambda x: fet.amps(v, x) - i_bat, 0.0, 6.0, 1e-7)
        vp = vbat - R_BAT * i_bat
        down = [vp - u] * len(caps)
    else:
        pull, v, i_bat, vp, u, down = v_on, 0.0, 0.0, vbat, vbat, [0.0] * len(caps)
    i_w05, core, vf = 0.0, [0.0] * len(CORE_CAPS), 0.0
    up = [vp] * len(UPSTREAM)
    g_up = sum(1 / r for _, r in UPSTREAM)
    t, power, peak, energy, v_min, done = 0.0, [], 0.0, 0.0, vp, None

    while t < t_end:
        if press and not old:
            pull += -pull / r4 / c7 * dt

        def nodes(x, uu):
            i = fet.amps(x, uu)
            vs = (i_bat - i + sum(q / r for (_, r), q in zip(UPSTREAM, up))) / g_up
            return i, vs, vs - uu

        def vds(x):
            def balance(uu):
                i, _, vo = nodes(x, uu)
                s = i - (load(vo) if press else i_w05) + 1.2e-9 * (uu - u) / dt
                for (c, r), q in zip(caps, down):
                    s -= (vo - q) / (r + dt / c)
                return s
            return _root(balance, 0.0, vbat + 0.6, 1e-5)

        def gate_amps(x):                      # current that raises |VGS|
            if old:
                return -x / r4 if press else (vbat - x) / r5 - x / r4
            q6 = 1e-3 * 10 ** min((x - pull - drop) / SLOPE, 3) if press else 0.0
            return (pull - x) / r33 - min(q6, 0.1)

        q0 = fet.q_gd(u - v)
        v = _root(lambda x: cg * (x - v) - gate_amps(x) * dt - (fet.q_gd(vds(x) - x) - q0), 0.0, 12.0, 1e-6)
        u = vds(v)
        i, vp, vo = nodes(v, u)
        down = [q + (vo - q) / (r + dt / c) * dt / c for (c, r), q in zip(caps, down)]
        up = [q + (vp - q) / r / c * dt for (c, r), q in zip(UPSTREAM, up)]
        i_bat += (vbat - R_BAT * i_bat - vp) / L_BAT * dt
        if not press:
            g = [1 / (r + dt / c) for c, r in CORE_CAPS]
            vf = (i_w05 - load(vf) + sum(q * k for q, k in zip(core, g))) / sum(g)
            core = [q + (vf - q) * k * dt / c for (c, _), k, q in zip(CORE_CAPS, g, core)]
            i_w05 += (vo - vf - R_W05 * i_w05) / L_W05 * dt
        t += dt
        power.append(i * u)
        energy += i * u * dt
        peak, v_min = max(peak, i), min(v_min, vp)
        if (press and i < 0.01 * amps) or (not press and u < 0.5 and i < load(vf) + 1):
            done = t
            break
    if done is None:
        raise AssertionError("Q3 does not finish switching")
    return {"us": done * 1e6, "mJ": energy * 1e3, "W": max(power), "A": peak, "dT": _heating(power, dt), "Vmin": v_min}


def worst(part, press, caps, old=False, corners=CORNERS, **kw):
    """Largest value of every result over the transistor corners (smallest for Vmin)."""
    gate = [(11e-9, 260e-9)] if press else [(11e-9, 260e-9), (8.4e-9, 170e-9)]
    if not press:
        kw.setdefault("dt", 1e-7 if old else 2e-6)
        kw.setdefault("t_end", 3e-3 if old else 0.03)
    res = [simulate(part, Fet(vth, gain, c, q), drop, press, caps, old=old, **kw)
           for _, vth, gain, drop in corners for c, q in gate]
    return {k: (min if k == "Vmin" else max)(r[k] for r in res) for k in res[0]}


def parts_from_schematic(comps):
    unit = {"k": 1e3, "n": 1e-9, "u": 1e-6}

    def num(ref):
        v = comps[ref]["value"]
        return float(v[:-1]) * unit[v[-1]] if v[-1] in unit else float(v)
    return {r: num(r) for r in ("R4", "R5", "R33", "C7", "C3")}


def check(comps):
    """Short check for verify_sch.py: worst corners only. Returns (messages, summary line)."""
    part, msgs = parts_from_schematic(comps), []
    hot = CORNERS[2:]
    off = worst(part, True, bus_caps(0), corners=hot, amps=I_TRANSIENT)
    on = worst(part, False, bus_caps(part["C3"], ()), corners=hot)
    if TJ0 + off["dT"] > TJ_MAX - 10:
        msgs.append("Q3 turn-off at %.1f A with C3 open: junction %.0f C" % (I_TRANSIENT, TJ0 + off["dT"]))
    if TJ0 + on["dT"] > TJ_MAX - 10 or on["A"] > IDM / 3:
        msgs.append("Q3 turn-on: %.0f A, junction %.0f C" % (on["A"], TJ0 + on["dT"]))
    return msgs, "Q3 off at %.1f A, C3 open: +%.0f K, %.0f us; on: %.0f A, +%.0f K" % (
        I_TRANSIENT, off["dT"], off["us"], on["A"], on["dT"])


def main():
    import verify_sch
    part = parts_from_schematic(verify_sch.flatten_project()["components"])
    c3 = bus_caps(part["C3"], ())
    print("parts %s" % part)
    print("load: %.1f A (4 ports at eFuse limit +8 %%), %.1f A (18 servos stalled, first 4.7 ms)" % (
        I_LIMITED, I_TRANSIENT))
    print("K = %.1f K/W/sqrt(s): 100 us %.2f K/W, 1 ms %.2f K/W" % (K_TH, K_TH * 0.01, K_TH * math.sqrt(1e-3)))
    fmt = "press   %-6s %-19s %5.1f A  %4.0f us  %4.1f mJ  %3.0f W  +%2.0f K -> %3.0f C"
    for old in (True, False):
        for name, caps in (("all capacitors", bus_caps(part["C3"])), ("C3 open", bus_caps(0)),
                           ("no capacitor at all", ((1e-9, 1.0),))):
            for amps in (I_LIMITED, I_TRANSIENT):
                r = worst(part, True, caps, old=old, amps=amps)
                print(fmt % ("before" if old else "now", name, amps, r["us"], r["mJ"], r["W"], r["dT"], TJ0 + r["dT"]))
    for old in (True, False):
        for vbat in (12.6, 10.0):
            r = worst(part, False, c3, old=old, vbat=vbat, corners=CORNERS[1:2] if old else CORNERS)
            print("release %-6s battery %4.1f V  peak %3.0f A (IDM %.0f)  +%2.0f K  5 V converter input min %4.1f V "
                  "(stops below %.2f)" % ("before" if old else "now", vbat, r["A"], IDM, r["dT"], r["Vmin"], UVLO_STOP))
    r = worst(part, False, c3, load_ohm=VBAT / I_LIMITED)
    print("release now, motors stalled on the bus (contact 1 opened briefly): %.0f A, +%.0f K" % (r["A"], r["dT"]))
    for amps in (8.0, 15.0):
        watt = amps ** 2 * 7e-3 * 1.5
        print("steady %4.1f A: %.1f W hot, needs RthJA <= %.0f K/W for %.0f C at 57 C air" % (
            amps, watt, (TJ0 - 57) / watt, TJ0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
