"""Independent structural verifier for RWC-H1A Power Board KiCad 10 schematic (stdlib only).

Run:
    python3 -B tools/verify_sch.py

Checks:
  1. Balanced KiCad S-expressions & valid version headers across .kicad_sch,
     .kicad_sym, .kicad_pro, and sym-lib-table.
  2. Unique UUIDs and unique non-empty reference designators across the project;
     every symbol in lib/RWC_Power_H.kicad_sym is actually used.
  3. Exact geometric connectivity: zero floating component pins (unless marked
     no_connect), zero no_connect on connected pins, every label connects >= 2
     real component pins, zero floating/unlabeled power rails, zero shorts
     between distinct power rails.
  4. Cross-board pin-for-pin check directly against
     ../core-board-h/exports/pinout.csv for:
       - W05:  Power Board J5 <-> Core Board H J1 (XT30 12 V)
       - W06b: Power Board J8 <-> Core Board H J6 (XT30 5 V)
       - W07:  Power Board J7 <-> Core Board H J2 (GH1.25-4P I2C)
       - W07b: Power Board J9 <-> Core Board H J7 (GH1.25-3P ESTOP_OK/VBAT)
  5. E-STOP isolation & logic checks extracted directly from the netlist:
       - With Q3 (E-STOP MOSFET) open, +12V_SW / J5.1 is strictly disconnected
         from VBAT_PRE, while J9.2 (VBAT_IN) stays connected to VBAT_PRE (via F3)
         and U2/U3 VIN stay connected to VBAT_PRE (via F5).
       - DC solution of the whole two-contact chain (all resistors, Q3/Q4/Q5, W03,
         W07b, Core Board H R13/R14/R38/R40 and U10) at 12.6 V and 9.0 V for every
         row of ESTOP_CASES: contacts closed/open, wires open, wires shorted, core
         board unpowered; plus single part faults with the button pressed, every
         single J3 wire-to-wire short (at least one path must cut, resistors +-5 %),
         contact currents and resistor dissipation (<= 50 % of rating).
       - Q3 heating and peak current when switching under load (q3_switching.py).
       - Q1 reverse-polarity orientation (D=battery side, S=VBAT_RAW),
         Q2/Q3 high-side cutoff orientation (S=upstream, D=downstream),
         INA219 U1 address 0x45 (A0=A1=+3V3), DNP flag on optional fan J10.
       - Every TBD-PINOUT symbol carries Footprint=TBD_VERIFY_BEFORE_LAYOUT.
  6. Export integrity (pinout.csv, netlist-draft.csv, bom-draft.csv, LF-only).
"""
import csv
import json
import os
import sys
from collections import defaultdict, deque

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
CORE_H_TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools"))
if CORE_H_TOOLS not in sys.path:
    sys.path.append(CORE_H_TOOLS)

from kicadlib import load_lib_symbols_from_sch, transform  # noqa: E402
from sexp import find, find_all, parse  # noqa: E402

PROJ_DIR = os.path.normpath(os.path.join(HERE, ".."))
CORE_H_PINOUT = os.path.normpath(os.path.join(PROJ_DIR, "..", "core-board-h", "exports", "pinout.csv"))
ROOT_SCH = "power-board.kicad_sch"
PROJECT_NAME = "power-board"
SYM_LIB_NAME = "RWC_Power_H"
SCH_VERSION = "20260306"
SYM_VERSION = "20251024"
DRAFT_BOM_STATUS = "DRAFT - unpriced / not merged into main BOM"
POWER_RAILS = {"VBAT_PRE", "+12V_SW", "+5V_PI", "+5V_CORE", "+3V3", "GND"}

# Guaranteed-on / guaranteed-off limits [V]; anything in between is reported as an error.
NFET_ON, NFET_OFF = 2.5, 1.0                   # 2N7002 VGS(th) max / min
PFET_ON, PFET_OFF = -4.5, -1.0                 # SQJ409EP: rated drive -4.5 V / clearly off
GPIO_HIGH, GPIO_LOW = 0.75 * 3.3, 0.25 * 3.3   # ESP32-S3 VIH min / VIL max
EXP_HIGH, EXP_LOW = 0.7 * 3.3, 0.3 * 3.3       # TCA9535 VIH min / VIL max
ESTOP_VBAT = (12.6, 9.0)
W03_ALL = (1, 2, 3, 4)

# (name, contact 1 closed, contact 2 closed, options, (Q3 on, ESTOP_OK))
# opens/shorts name W03 wires by their J3 pin number.
ESTOP_CASES = [
    ("released", 1, 1, {}, (1, 1)),
    ("pressed", 0, 0, {}, (0, 0)),
    ("W03 unplugged", 1, 1, {"opens": W03_ALL}, (0, 0)),
    ("contact 2 wire J3.3 open", 1, 1, {"opens": (3,)}, (1, 0)),
    ("contact 2 wire J3.4 open", 1, 1, {"opens": (4,)}, (1, 0)),
    ("contact 1 wire J3.1 open", 1, 1, {"opens": (1,)}, (0, 1)),
    ("contact 1 wire J3.2 open", 1, 1, {"opens": (2,)}, (0, 1)),
    ("contact 2 wires shorted, pressed", 0, 0, {"shorts": ((3, 4),)}, (0, 1)),
    ("contact 1 wires shorted, pressed", 0, 0, {"shorts": ((1, 2),)}, (1, 0)),
    ("short J3.1-J3.3, released", 1, 1, {"shorts": ((1, 3),)}, (1, 0)),
    ("short J3.1-J3.3, pressed", 0, 0, {"shorts": ((1, 3),)}, (0, 0)),
    ("short J3.2-J3.3, released", 1, 1, {"shorts": ((2, 3),)}, (1, 0)),
    ("short J3.2-J3.3, pressed", 0, 0, {"shorts": ((2, 3),)}, (0, 0)),
    ("short J3.2-J3.4, released", 1, 1, {"shorts": ((2, 4),)}, (1, 0)),
    ("short J3.2-J3.4, pressed", 0, 0, {"shorts": ((2, 4),)}, (0, 0)),
    ("short J3.1-J3.4, released", 1, 1, {"shorts": ((1, 4),)}, (1, 0)),
    # Q3 stays on here; path 2 must cut (R4 >> R32), see _check_j3_shorts for the margin.
    ("short J3.1-J3.4, pressed", 0, 0, {"shorts": ((1, 4),)}, (1, 0)),
    ("core board unpowered, released", 1, 1, {"v33": 0.0}, (1, 0)),
    ("core board unpowered, pressed", 0, 0, {"v33": 0.0}, (0, 0)),
    ("W07b unplugged, released", 1, 1, {"w07b": False}, (1, 0)),
    ("W07b unplugged, pressed", 0, 0, {"w07b": False}, (0, 0)),
]
# Lowest common thick-film rating per size [W]; R31 needs the 0.75 W class of 2010.
SMD_RATING_W = {"0402": 0.0625, "0603": 0.1, "0805": 0.125, "1206": 0.25, "2010": 0.75}
# Lowest accepted contact current at 9.0 V [A]
CONTACT_MIN_A = {"1": 1.0e-3, "2": 5.0e-3}
ESTOP_FAULT_R = ("R4", "R5", "R33", "R7", "R8", "R9", "R10", "R11", "R31", "R32", "CB:R13", "CB:R14")


def _pt(x, y):
    return (round(float(x), 3), round(float(y), 3))


def _on_seg(p, a, b):
    if abs(a[0] - b[0]) < 1e-3 and abs(p[0] - a[0]) < 1e-3:
        return min(a[1], b[1]) - 1e-3 <= p[1] <= max(a[1], b[1]) + 1e-3
    if abs(a[1] - b[1]) < 1e-3 and abs(p[1] - a[1]) < 1e-3:
        return min(a[0], b[0]) - 1e-3 <= p[0] <= max(a[0], b[0]) + 1e-3
    return False


class DSU:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if str(ra) < str(rb):
                self.p[rb] = ra
            else:
                self.p[ra] = rb


def _props_of(node):
    return {p[1]: p[2] for p in find_all(node, "property")}


def _flag_yes(node, key):
    n = find(node, key)
    return n is not None and len(n) >= 2 and str(n[1]) == "yes"


def _natural_key(ref):
    out = []
    buf = ""
    for ch in ref:
        if buf and ch.isdigit() != buf[-1].isdigit():
            out.append((0, int(buf)) if buf.isdigit() else (1, buf))
            buf = ch
        else:
            buf += ch
    if buf:
        out.append((0, int(buf)) if buf.isdigit() else (1, buf))
    return out


def flatten_project(proj_dir=PROJ_DIR):
    path = os.path.join(proj_dir, ROOT_SCH)
    txt = open(path, encoding="utf-8").read()
    tree = parse(txt)
    lib_syms = load_lib_symbols_from_sch(tree)

    dsu = DSU()
    wires = []
    for wn in find_all(tree, "wire"):
        pts = [_pt(xy[1], xy[2]) for xy in find_all(find(wn, "pts"), "xy")]
        for a, b in zip(pts, pts[1:]):
            wires.append((a, b))
            dsu.union(("pt", a), ("pt", b))

    def _attach_to_wires(pt):
        dsu.find(("pt", pt))
        for a, b in wires:
            if _on_seg(pt, a, b):
                dsu.union(("pt", pt), ("pt", a))

    labels = []
    for ln in find_all(tree, "label"):
        at = find(ln, "at")
        pt = _pt(at[1], at[2])
        _attach_to_wires(pt)
        labels.append((ln[1], pt))
        dsu.union(("pt", pt), ("lab", ln[1]))

    glabels = []
    for gn in find_all(tree, "global_label"):
        at = find(gn, "at")
        pt = _pt(at[1], at[2])
        _attach_to_wires(pt)
        glabels.append((gn[1], pt))
        dsu.union(("pt", pt), ("glab", gn[1]))

    ncs = []
    for nc in find_all(tree, "no_connect"):
        at = find(nc, "at")
        pt = _pt(at[1], at[2])
        ncs.append(pt)

    components = {}
    pin_meta = {}
    power_roots = {}
    flag_points = []
    all_uuids = []
    used_local_syms = set()
    dup_refs = []

    ru = find(tree, "uuid")
    if ru:
        all_uuids.append((ROOT_SCH, ru[1]))

    def _collect_uuids(node):
        for ch in node:
            if isinstance(ch, list):
                if ch and ch[0] == "uuid" and len(ch) >= 2:
                    all_uuids.append((ROOT_SCH, ch[1]))
                else:
                    _collect_uuids(ch)

    for ch in tree[1:]:
        if isinstance(ch, list) and ch[0] != "uuid":
            _collect_uuids(ch)

    for sn in find_all(tree, "symbol"):
        lib_n = find(sn, "lib_id")
        if not lib_n:
            continue
        lib_id = lib_n[1]
        ls = lib_syms[lib_id]
        if lib_id.startswith(SYM_LIB_NAME + ":"):
            used_local_syms.add(lib_id.split(":", 1)[1])
        props = _props_of(sn)
        ref = props.get("Reference", "")
        val = props.get("Value", "")
        at = find(sn, "at")
        sx, sy = float(at[1]), float(at[2])
        rot = int(float(at[3])) if len(at) > 3 else 0
        mn = find(sn, "mirror")
        mirror = str(mn[1]) if (mn and len(mn) >= 2) else None
        in_bom = _flag_yes(sn, "in_bom")
        on_board = _flag_yes(sn, "on_board")
        dnp = _flag_yes(sn, "dnp")

        if ref in components:
            dup_refs.append(ref)
        components[ref] = {
            "ref": ref,
            "value": val,
            "lib_id": lib_id,
            "footprint": props.get("Footprint", ""),
            "pin_verified": props.get("Pin_Verified", ls.props.get("Pin_Verified", ("",))[0]),
            "description": props.get("Description", ls.props.get("Description", ("",))[0]),
            "notes": props.get("Notes", ""),
            "in_bom": in_bom,
            "on_board": on_board,
            "dnp": dnp,
            "is_power": ls.is_power,
            "pins": {},
        }
        for pnum, pin in ls.pins.items():
            px, py = transform(pin.x, pin.y, sx, sy, rot, mirror)
            pt = _pt(px, py)
            _attach_to_wires(pt)
            components[ref]["pins"][pnum] = pt
            if ls.is_power:
                if ls.name == "PWR_FLAG":
                    flag_points.append(pt)
                else:
                    dsu.union(("pt", pt), ("pwr", val))
                    power_roots.setdefault(val, []).append(pt)
            else:
                pin_meta[(ref, pnum)] = {
                    "ref": ref,
                    "pin_num": pnum,
                    "pin_name": pin.name,
                    "pin_type": pin.etype,
                    "pt": pt,
                    "lib_id": lib_id,
                }

    # Group real pins by connected-component root
    root_pins = defaultdict(set)
    for rp, pm in pin_meta.items():
        root_pins[dsu.find(("pt", pm["pt"]))].add(rp)

    # Assign deterministic net names
    root_names = {}
    for rail in sorted(power_roots):
        root_names[dsu.find(("pwr", rail))] = rail
    for name, pt in sorted(glabels):
        root_names.setdefault(dsu.find(("pt", pt)), name)
    for name, pt in sorted(labels):
        root_names.setdefault(dsu.find(("pt", pt)), name)
    nc_set = set(ncs)
    for r, rps in sorted(root_pins.items(), key=lambda kv: sorted(kv[1])):
        if r not in root_names:
            if len(rps) == 1:
                only = next(iter(rps))
                if pin_meta[only]["pt"] in nc_set:
                    continue
            first = sorted(rps, key=lambda x: (_natural_key(x[0]), _natural_key(x[1])))[0]
            root_names[r] = "Net-(%s-Pad%s)" % (first[0], first[1])

    pin_net = {}
    net_pins = defaultdict(list)
    for rp, pm in pin_meta.items():
        r = dsu.find(("pt", pm["pt"]))
        if r not in root_names and len(root_pins[r]) == 1 and pm["pt"] in nc_set:
            pin_net[rp] = "NC"
            continue
        net = root_names[r]
        pin_net[rp] = net
        net_pins[net].append(rp)
    for net in net_pins:
        net_pins[net].sort(key=lambda x: (_natural_key(x[0]), _natural_key(x[1])))

    flag_nets = {root_names.get(dsu.find(("pt", pt))) for pt in flag_points}
    flag_nets.discard(None)

    return {
        "tree": tree,
        "raw_text": txt,
        "dsu": dsu,
        "wires": wires,
        "labels": labels,
        "glabels": glabels,
        "ncs": ncs,
        "components": components,
        "pin_meta": pin_meta,
        "pin_net": pin_net,
        "net_pins": dict(net_pins),
        "root_pins": dict(root_pins),
        "flag_nets": flag_nets,
        "all_uuids": all_uuids,
        "used_local_syms": used_local_syms,
        "dup_refs": dup_refs,
    }


def build_export_tables(data):
    pinout_rows = []
    for (ref, pnum) in sorted(data["pin_meta"], key=lambda x: (_natural_key(x[0]), _natural_key(x[1]))):
        pm = data["pin_meta"][(ref, pnum)]
        comp = data["components"][ref]
        pinout_rows.append([
            ref, comp["value"], comp["lib_id"], "/", pnum, pm["pin_name"],
            pm["pin_type"], data["pin_net"][(ref, pnum)], comp["pin_verified"], comp["footprint"],
        ])

    net_rows = []
    for net in sorted(data["net_pins"]):
        rps = data["net_pins"][net]
        net_rows.append([net, str(len(rps)), " ".join("%s.%s" % rp for rp in rps)])

    bom_groups = defaultdict(list)
    for ref, comp in data["components"].items():
        if comp["is_power"] or not comp["in_bom"]:
            continue
        status = "DNP - optional / not in main BOM" if comp["dnp"] else DRAFT_BOM_STATUS
        key = (status, comp["value"], comp["lib_id"], comp["footprint"],
               comp["pin_verified"], comp["description"], comp["notes"])
        bom_groups[key].append(ref)

    bom_rows = []
    for key in sorted(bom_groups, key=lambda k: (_natural_key(sorted(bom_groups[k], key=_natural_key)[0]), k)):
        refs = sorted(bom_groups[key], key=_natural_key)
        status, val, lib_id, fp, pv, desc, notes = key
        bom_rows.append([status, str(len(refs)), ",".join(refs), val, lib_id, fp, pv, desc, notes])

    return pinout_rows, net_rows, bom_rows


def _read_csv_lf(path):
    raw = open(path, "rb").read()
    if b"\r" in raw:
        raise AssertionError("CR/CRLF found in %s" % path)
    rows = list(csv.reader(raw.decode("utf-8").splitlines()))
    return rows[0], rows[1:]


def _ohms(value):
    mult = {"m": 1e-3, "k": 1e3, "M": 1e6}
    return float(value[:-1]) * mult[value[-1]] if value[-1] in mult else float(value)


def _solve_dc(fixed, resistors, links):
    """Nodal DC solution. fixed: {net: V}, resistors: [(ref, net, net, ohm)], links: [(net, net)] = 0 ohm."""
    dsu = DSU()
    for a, b in links:
        dsu.union(a, b)
    known = {}
    for net, volt in fixed.items():
        root = dsu.find(net)
        if abs(known.get(root, volt) - volt) > 1e-9:
            raise AssertionError("supply short at %s" % net)
        known[root] = volt
    nodes = {dsu.find(n) for _, a, b, _ in resistors for n in (a, b)}
    unknown = sorted(nodes - set(known))
    idx = {n: i for i, n in enumerate(unknown)}
    size = len(unknown)
    mat = [[0.0] * (size + 1) for _ in range(size)]
    for i in range(size):
        mat[i][i] = 1e-12  # floating nodes settle at 0 V
    for _, a, b, ohm in resistors:
        a, b = dsu.find(a), dsu.find(b)
        if a == b:
            continue
        for x, y in ((a, b), (b, a)):
            if x in idx:
                mat[idx[x]][idx[x]] += 1.0 / ohm
                if y in idx:
                    mat[idx[x]][idx[y]] -= 1.0 / ohm
                else:
                    mat[idx[x]][size] += known[y] / ohm
    for i in range(size):
        piv = max(range(i, size), key=lambda k: abs(mat[k][i]))
        mat[i], mat[piv] = mat[piv], mat[i]
        for k in range(size):
            if k != i and mat[k][i]:
                q = mat[k][i] / mat[i][i]
                mat[k] = [vk - q * vi for vk, vi in zip(mat[k], mat[i])]
    volts = dict(known)
    volts.update({n: mat[i][size] / mat[i][i] for n, i in idx.items()})
    return lambda net: volts.get(dsu.find(net), 0.0)


def _level(volt, low, high, what):
    if volt >= high:
        return 1
    if volt <= low:
        return 0
    raise AssertionError("%s = %.2f V is between %.2f and %.2f V" % (what, volt, low, high))


def _estop_state(pn, resistors, ch_pin, vbat, c1, c2, opens=(), shorts=(), v33=3.3, w07b=True, stuck=None):
    """Solve one e-stop case. stuck: {"Q3": 1} forces a MOSFET on (1) or off (0). Returns (Q3 on, ESTOP_OK, volt)."""
    stuck = stuck or {}
    links = [("W03.%d" % i, pn[("J3", str(i))]) for i in W03_ALL if i not in opens]
    links += [("W03.%d" % a, "W03.%d" % b) for a, b in shorts]
    if c1:
        links.append(("W03.1", "W03.2"))
    if c2:
        links.append(("W03.3", "W03.4"))
    links += [("CB:GND", "GND"), ("CB:+3V3", "+3V3")]
    if w07b:
        links.append((pn[("J9", "1")], "CB:" + ch_pin[("J7", "1")]))
    fixed = {"GND": 0.0, "VBAT_PRE": vbat, "+3V3": v33}
    fets = {"Q4": 0, "Q5": 0}
    for _ in range(5):
        on = [(pn[(q, "3")], pn[(q, "2")]) for q in sorted(fets) if fets[q]]
        volt = _solve_dc(fixed, resistors, links + on)
        new = {q: stuck.get(q, _level(volt(pn[(q, "1")]) - volt(pn[(q, "2")]), NFET_OFF, NFET_ON, q + " VGS"))
               for q in fets}
        if new == fets:
            break
        fets = new
    else:
        raise AssertionError("Q4/Q5 do not settle")
    vgs3 = volt(pn[("Q3", "4")]) - volt(pn[("Q3", "1")])
    q3_on = stuck.get("Q3", _level(-vgs3, -PFET_OFF, -PFET_ON, "Q3 -VGS"))
    ok = _level(volt("CB:" + ch_pin[("U1", "35")]), GPIO_LOW, GPIO_HIGH, "ESTOP_OK at GPIO42")
    return q3_on, ok, volt


def _check_j3_shorts(pn, resistors, ch_pin, comps):
    """Every single short between two J3 wires, button pressed, must leave at least one path cut.

    Repeated with each resistor at +-5 % in the direction that raises ES_DIV; the same tolerance is applied
    the other way for the released button at the lowest battery voltage. Returns messages.
    """
    msgs = []
    tol = {"R4": 0.95, "R5": 0.95, "R31": 0.95, "R7": 0.95, "R32": 1.05, "R8": 1.05}
    high = [(r, a, b, ohm * tol.get(r, 1.0)) for r, a, b, ohm in resistors]
    low = [(r, a, b, ohm * (2.0 - tol.get(r, 1.0))) for r, a, b, ohm in resistors]
    pairs = [(a, b) for a in W03_ALL for b in W03_ALL if a < b]
    for vbat in ESTOP_VBAT:
        for pair in pairs:
            for what, net in (("nominal", resistors), ("+-5 %", high)):
                try:
                    q3_on, ok, _ = _estop_state(pn, net, ch_pin, vbat, 0, 0, shorts=(pair,))
                    if q3_on and ok:
                        msgs.append("short J3.%d-J3.%d, pressed, %.1f V, %s: defeats both E-STOP paths" % (
                            pair + (vbat, what)))
                except (AssertionError, KeyError) as exc:
                    msgs.append("short J3.%d-J3.%d, pressed, %.1f V, %s: %s" % (pair + (vbat, what, exc)))
    try:
        if _estop_state(pn, low, ch_pin, min(ESTOP_VBAT), 1, 1)[:2] != (1, 1):
            msgs.append("released button with resistors +-5 %: E-STOP does not release")
    except (AssertionError, KeyError) as exc:
        msgs.append("released button with resistors +-5 %%: %s" % exc)

    # Dissipation: any button state, no short or any single J3 short (J3.2 is GND)
    worst = {}
    for closed in (0, 1):
        for shorts in [()] + [(p,) for p in pairs]:
            volt = _estop_volts(pn, resistors, ch_pin, max(ESTOP_VBAT), closed, shorts)
            for ref, a, b, ohm in resistors:
                if ref in ("R4", "R5", "R31", "R32"):
                    worst[ref] = max(worst.get(ref, 0.0), (volt(a) - volt(b)) ** 2 / ohm)
    for ref, watt in sorted(worst.items()):
        rating = SMD_RATING_W[comps[ref]["footprint"].split(":")[1].split("_")[1]]
        if watt > 0.5 * rating:
            msgs.append("%s dissipates %.3f W, more than 50 %% of %.3f W" % (ref, watt, rating))
    return msgs


def _estop_volts(pn, resistors, ch_pin, vbat, closed, shorts):
    """Node voltages only (Q4/Q5 gates draw no DC current, so their state does not matter here)."""
    links = [(pn[("J3", str(a))], pn[("J3", str(b))]) for a, b in shorts]
    if closed:
        links += [(pn[("J3", "1")], pn[("J3", "2")]), (pn[("J3", "3")], pn[("J3", "4")])]
    links += [("CB:GND", "GND"), ("CB:+3V3", "+3V3"), (pn[("J9", "1")], "CB:" + ch_pin[("J7", "1")])]
    return _solve_dc({"GND": 0.0, "VBAT_PRE": vbat, "+3V3": 3.3}, resistors, links)


def check_estop_chain(data, ch_rows):
    """Compare every ESTOP_CASES row and single part faults with the DC solution. Returns (messages, n_faults)."""
    msgs = []
    pn = data["pin_net"]
    ch_pin = {(r[0], r[4]): r[7] for r in ch_rows}
    ch_val = {r[0]: r[1] for r in ch_rows}
    resistors = [(ref, pn[(ref, "1")], pn[(ref, "2")], _ohms(c["value"]))
                 for ref, c in sorted(data["components"].items()) if c["lib_id"] == "Device:R"]
    resistors += [("CB:" + r, "CB:" + ch_pin[(r, "1")], "CB:" + ch_pin[(r, "2")], _ohms(ch_val[r]))
                  for r in ("R13", "R14")]
    divider = [(r, ch_pin[(r, "1")], ch_pin[(r, "2")], _ohms(ch_val[r])) for r in ("R38", "R40")]

    for vbat in ESTOP_VBAT:
        for name, c1, c2, opt, want in ESTOP_CASES:
            try:
                q3_on, ok, _ = _estop_state(pn, resistors, ch_pin, vbat, c1, c2, **opt)
                if (q3_on, ok) != want:
                    msgs.append("E-STOP case '%s' at %.1f V: (Q3 on, ESTOP_OK) = %s, expected %s" % (
                        name, vbat, (q3_on, ok), want))
                if opt.get("v33", 3.3) == 0.0:
                    continue
                # Core Board H: ~RST_SYS = IN2 ? IN0 : IN1 of U10 with POR and SYS_ARM good
                logic = {"GND": 0, "+3V3": 1, ch_pin[("U9", "4")]: 1, ch_pin[("U1", "35")]: ok}
                rst_n = logic[ch_pin[("U10", "3" if logic[ch_pin[("U10", "6")]] else "1")]]
                if rst_n != want[1]:
                    msgs.append("E-STOP case '%s': Core Board H ~RST_SYS = %d, expected %d" % (name, rst_n, want[1]))
                rail = _solve_dc({"GND": 0.0, "+12V": vbat if q3_on else 0.0}, divider, [])(ch_pin[("U6", "20")])
                if rail > 5.5 or _level(rail, EXP_LOW, EXP_HIGH, "RAIL12_OK") != want[0]:
                    msgs.append("E-STOP case '%s': RAIL12_OK = %.2f V does not show Q3 = %d" % (name, rail, want[0]))
            except (AssertionError, KeyError) as exc:
                msgs.append("E-STOP case '%s' at %.1f V: %s" % (name, vbat, exc))

    # Single part faults with the button pressed: at least one path must still switch off.
    faults = [(r, None) for r in ESTOP_FAULT_R] + [(r, 1e-3) for r in ESTOP_FAULT_R]
    faults += [(q, v) for q in ("Q3", "Q4", "Q5") for v in (0, 1)]
    for vbat in ESTOP_VBAT:
        for ref, how in faults:
            if ref[0] == "Q":
                net, stuck = resistors, {ref: how}
            else:
                net = [r if r[0] != ref else (ref, r[1], r[2], how) for r in resistors if r[0] != ref or how]
                stuck = None
            try:
                q3_on, ok, _ = _estop_state(pn, net, ch_pin, vbat, 0, 0, stuck=stuck)
                if q3_on and ok:
                    msgs.append("part fault %s=%s at %.1f V defeats both E-STOP paths" % (ref, how, vbat))
            except (AssertionError, KeyError) as exc:
                msgs.append("part fault %s=%s at %.1f V: %s" % (ref, how, vbat, exc))

    msgs += _check_j3_shorts(pn, resistors, ch_pin, data["components"])

    # Contact current at the lowest battery voltage
    try:
        _, _, volt = _estop_state(pn, resistors, ch_pin, min(ESTOP_VBAT), 1, 1)
        ohm = {r[0]: r[3] for r in resistors}
        for name, amp in (("1", (volt("ES_PULL") - volt("ESTOP_SW_N")) / ohm["R5"]),
                          ("2", (volt("VBAT_PRE") - volt("ES2_FEED")) / ohm["R31"])):
            if amp < CONTACT_MIN_A[name]:
                msgs.append("contact %s current %.2f mA < %.1f mA at 9.0 V" % (
                    name, amp * 1e3, CONTACT_MIN_A[name] * 1e3))
    except (AssertionError, KeyError) as exc:
        msgs.append("contact wetting current: %s" % exc)
    return msgs, len(faults)


def verify(proj_dir=PROJ_DIR):
    errors = []
    warnings = []
    err = errors.append

    # 1. Headers & project files
    data = flatten_project(proj_dir)
    if "\r" in data["raw_text"]:
        err("CR/CRLF found in %s" % ROOT_SCH)
    vn = find(data["tree"], "version")
    if not vn or str(vn[1]) != SCH_VERSION:
        err("schematic version expected %s, got %s" % (SCH_VERSION, vn))
    gn = find(data["tree"], "generator_version")
    if not gn or str(gn[1]) != "10.0":
        err("generator_version expected 10.0, got %s" % (gn,))

    sym_path = os.path.join(proj_dir, "lib", SYM_LIB_NAME + ".kicad_sym")
    sym_txt = open(sym_path, encoding="utf-8").read()
    sym_tree = parse(sym_txt)
    svn = find(sym_tree, "version")
    if not svn or str(svn[1]) != SYM_VERSION:
        err("symbol lib version expected %s, got %s" % (SYM_VERSION, svn))
    defined_syms = {s[1] for s in find_all(sym_tree, "symbol")}
    unused_syms = sorted(defined_syms - data["used_local_syms"])
    if unused_syms:
        err("unused symbols in %s.kicad_sym: %s" % (SYM_LIB_NAME, unused_syms))

    pro = json.loads(open(os.path.join(proj_dir, PROJECT_NAME + ".kicad_pro"), encoding="utf-8").read())
    if pro.get("meta", {}).get("filename") != PROJECT_NAME + ".kicad_pro":
        err("kicad_pro meta.filename mismatch")
    slt_tree = parse(open(os.path.join(proj_dir, "sym-lib-table"), encoding="utf-8").read())
    if str(find(slt_tree, "version")[1]) != "7":
        err("sym-lib-table version != 7")

    # 2. Unique UUIDs & refs
    seen_u = {}
    for src, u in data["all_uuids"]:
        if u in seen_u:
            err("duplicate UUID %s" % u)
        seen_u[u] = src
    if data["dup_refs"]:
        err("duplicate references: %s" % data["dup_refs"])
    for ref in data["components"]:
        if not ref:
            err("empty reference designator")

    # 3. Connectivity
    dsu = data["dsu"]
    nc_set = set(data["ncs"])
    pt_to_pins = defaultdict(list)
    for rp, pm in data["pin_meta"].items():
        pt_to_pins[pm["pt"]].append(rp)

    for rp, pm in sorted(data["pin_meta"].items()):
        pt = pm["pt"]
        deg = len(data["root_pins"][dsu.find(("pt", pt))])
        is_nc = pt in nc_set
        if is_nc and deg > 1:
            err("no_connect on connected pin %s.%s" % rp)
        if not is_nc and deg < 2:
            err("floating pin %s.%s (%s) on net %s" % (rp[0], rp[1], pm["pin_name"], data["pin_net"][rp]))
    for pt in nc_set:
        if pt not in pt_to_pins:
            err("dangling no_connect at %s" % (pt,))

    for name, pt in data["labels"]:
        deg = len(data["root_pins"].get(dsu.find(("pt", pt)), set()))
        if deg < 2:
            err("label %s connects only %d pin(s)" % (name, deg))

    for rail in sorted(POWER_RAILS):
        rps = data["net_pins"].get(rail, [])
        if not rps:
            err("power rail %s has 0 pins" % rail)
        has_drv = (rail in data["flag_nets"]) or any(data["pin_meta"][rp]["pin_type"] == "power_out" for rp in rps)
        if not has_drv:
            err("power rail %s has no power_out or PWR_FLAG" % rail)
    for rp, pm in sorted(data["pin_meta"].items()):
        if pm["pin_type"] == "power_in":
            net = data["pin_net"][rp]
            if net not in POWER_RAILS:
                # Allow named power feeds like VBAT_5V_IN upstream of fuse F5
                if net != "VBAT_5V_IN":
                    err("power_in pin %s.%s (%s) on unrecognized net %s" % (rp[0], rp[1], pm["pin_name"], net))

    rail_roots = defaultdict(list)
    for r in sorted(POWER_RAILS):
        rail_roots[dsu.find(("pwr", r))].append(r)
    for rlist in rail_roots.values():
        if len(rlist) > 1:
            err("SHORT between power rails: %s" % rlist)

    # 4. Cross-board pin-for-pin check vs core-board-h/exports/pinout.csv
    _, ch_rows = _read_csv_lf(CORE_H_PINOUT)
    ch_pin = {(r[0], r[4]): r[7] for r in ch_rows}
    pn = data["pin_net"]

    cross_checks = [
        ("W05", "J5", "1", "V12_OUT", "J1", "1", "Net-(F1-Pad1)"),
        ("W05", "J5", "2", "GND", "J1", "2", "GND"),
        ("W06b", "J8", "1", "V5_CORE_OUT", "J6", "1", "Net-(F2-Pad1)"),
        ("W06b", "J8", "2", "GND", "J6", "2", "GND"),
        ("W07", "J7", "1", "+3V3", "J2", "1", "+3V3"),
        ("W07", "J7", "2", "I2C_SDA", "J2", "2", "I2C_SDA"),
        ("W07", "J7", "3", "I2C_SCL", "J2", "3", "I2C_SCL"),
        ("W07", "J7", "4", "GND", "J2", "4", "GND"),
        ("W07b", "J9", "1", "ESTOP_OK", "J7", "1", "ESTOP_OK_IN"),
        ("W07b", "J9", "2", "VBAT_IN", "J7", "2", "VBAT_IN"),
        ("W07b", "J9", "3", "GND", "J7", "3", "GND"),
    ]
    for harness, pr, pp, want_p, cr, cp, want_c in cross_checks:
        got_p = pn.get((pr, pp))
        got_c = ch_pin.get((cr, cp))
        if got_p != want_p:
            err("%s power-board %s.%s expected %s, got %s" % (harness, pr, pp, want_p, got_p))
        if got_c != want_c:
            err("%s core-board-h %s.%s expected %s, got %s" % (harness, cr, cp, want_c, got_c))

    # 5. E-STOP isolation, orientations, INA219 address, TBD-PINOUT footprints
    # Build passive low-Z graph through fuses and current shunt R1 ONLY (excluding GND & MOSFET channels!)
    adj = defaultdict(set)
    for ref, comp in data["components"].items():
        if comp["lib_id"] == "Device:Fuse" or ref == "R1":
            n1, n2 = pn[(ref, "1")], pn[(ref, "2")]
            if n1 != "GND" and n2 != "GND":
                adj[n1].add(n2)
                adj[n2].add(n1)

    def _reachable(start, target):
        q = deque([start])
        vis = {start}
        while q:
            u = q.popleft()
            if u == target:
                return True
            for v in adj[u]:
                if v not in vis:
                    vis.add(v)
                    q.append(v)
        return False

    if _reachable("VBAT_PRE", "+12V_SW") or _reachable("VBAT_PRE", pn[("J5", "1")]):
        err("E-STOP ISOLATION FAILURE: +12V_SW / J5.1 is reachable from VBAT_PRE with Q3 open!")
    if not _reachable("VBAT_PRE", pn[("J9", "2")]):
        err("VBAT_IN FAILURE: J9.2 is NOT connected to VBAT_PRE (must stay alive during E-STOP)!")
    if not _reachable("VBAT_PRE", pn[("U2", "2")]) or not _reachable("VBAT_PRE", pn[("U3", "2")]):
        err("5V BUCK FEED FAILURE: U2/U3 VIN (pin 2) not connected to VBAT_PRE (must stay alive during E-STOP)!")
    if _reachable("+5V_PI", "+5V_CORE"):
        err("+5V_PI and +5V_CORE must be independent rails!")

    # MOSFET orientations (SQJ409EP: 1,2,3=S, 4=G, 5=D; body diode D -> S)
    stages = ["BAT_IN", "VBAT_FUSED", "VBAT_RAW", "VBAT_PRE_IN", "VBAT_PRE", "+12V_SW", "V12_OUT"]
    if len({dsu.find(("pwr", s)) if s in POWER_RAILS else dsu.find(("lab", s)) for s in stages}) != len(stages):
        err("Power path stage nets unexpectedly shorted together: %s" % stages)
    if pn.get(("D2", "1")) != "VBAT_FUSED" or pn.get(("D2", "2")) == "VBAT_FUSED":
        err("Charger blocking diode D2 orientation wrong (expect K=VBAT_FUSED)")
    if pn[("Q1", "5")] != "VBAT_FUSED" or any(pn[("Q1", s)] != "VBAT_RAW" for s in ("1", "2", "3")):
        err("Q1 reverse-polarity orientation wrong (expect D=VBAT_FUSED, S=VBAT_RAW): D=%s S=%s" % (
            pn[("Q1", "5")], pn[("Q1", "1")]
        ))
    if any(pn[("Q2", s)] != "VBAT_RAW" for s in ("1", "2", "3")) or pn[("Q2", "5")] != "VBAT_PRE_IN":
        err("Q2 main switch orientation wrong (expect S=VBAT_RAW, D=VBAT_PRE_IN)")
    if any(pn[("Q3", s)] != "VBAT_PRE" for s in ("1", "2", "3")) or pn[("Q3", "5")] != "+12V_SW":
        err("Q3 E-STOP switch orientation wrong (expect S=VBAT_PRE, D=+12V_SW)")

    # Verify TPS568230RJER multi-pin power/ground ties & FB/MODE/UVLO resistors
    for uref, rail, pfx in (("U2", "+5V_PI", "PI"), ("U3", "+5V_CORE", "CORE")):
        for p in ("2", "3", "4", "5"):
            if pn.get((uref, p)) != "VBAT_5V_IN":
                err("%s.%s (VIN) expected VBAT_5V_IN, got %s" % (uref, p, pn.get((uref, p))))
        for p in ("7", "8", "13", "18", "21"):
            if pn.get((uref, p)) != "GND":
                err("%s.%s (GND/AGND/PAD) expected GND, got %s" % (uref, p, pn.get((uref, p))))
        for p in ("6", "19", "20"):
            if pn.get((uref, p)) != pfx + "_SW":
                err("%s.%s (SW) expected %s_SW, got %s" % (uref, p, pfx, pn.get((uref, p))))
        if pn.get((uref, "10")) != "NC" or pn.get((uref, "11")) != "NC" or pn.get((uref, "16")) != "NC":
            err("%s NC/SS pins (10/11/16) expected NC" % uref)

    # E-STOP nets, complete pin sets (contact 1: J3.1 -> R5 -> R33 -> Q3.G, off via Q6/D16; contact 2: R31 -> J3.3/J3.4 -> R32
    # -> R7/R8/C24 -> Q4 -> Q5 -> R11 -> J9.1)
    exact_nets = {
        "ESTOP_SW_N": {("J3", "1"), ("D14", "1"), ("R5", "1")},
        "ES_PULL": {("R5", "2"), ("R4", "2"), ("C7", "2"), ("R33", "1"), ("Q6", "1")},
        "ES_BOOST": {("Q6", "2"), ("D16", "2")},
        "ES_GATE": {("R33", "2"), ("D16", "1"), ("D3", "2"), ("Q3", "4")},
        "ES2_FEED": {("J3", "3"), ("R31", "2")},
        "ES2_LINE": {("J3", "4"), ("R32", "1"), ("D15", "1"), ("R7", "1")},
        "ES_DIV": {("R7", "2"), ("R8", "1"), ("C24", "1"), ("Q4", "1")},
        "ES_INV_N": {("Q4", "3"), ("R9", "2"), ("Q5", "1")},
        "ESTOP_OK_INT": {("Q5", "3"), ("R10", "2"), ("R11", "1")},
        "ESTOP_OK": {("R11", "2"), ("D6", "1"), ("J9", "1"), ("TP7", "1")},
    }
    for net, want in sorted(exact_nets.items()):
        have = set(data["net_pins"].get(net, []))
        if have != want:
            err("exact net %s mismatch: missing=%s extra=%s" % (net, sorted(want - have), sorted(have - want)))
    want_parts = {
        "R4": ("8.2k", "Resistor_SMD:R_0805_2012Metric"), "R5": ("100", None), "R33": ("330k", None), "C7": ("10n", None),
        "Q6": ("MMBT3904", None), "D16": ("1N4148W", None), "R6": ("1k", None),
        "R7": ("10k", None), "R8": ("100k", None), "R9": ("10k", None),
        "R31": ("560", "Resistor_SMD:R_2010_5025Metric"), "R32": ("470", "Resistor_SMD:R_1206_3216Metric"),
        "C24": ("10n", None), "D14": ("SMF15A", None), "D15": ("SMF15A", None),
        "J3": ("XH2.54-4P_ESTOP", "Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical"),
    }
    for ref, (val, fp) in sorted(want_parts.items()):
        comp = data["components"].get(ref)
        if comp is None or comp["value"] != val or (fp and comp["footprint"] != fp):
            err("%s must be %s %s, got %s" % (ref, val, fp or "", comp and (comp["value"], comp["footprint"])))

    assert_nets = [
        (("J3", "2"), "GND"),
        (("R31", "1"), "VBAT_PRE"),
        (("R32", "2"), "GND"),
        (("R8", "2"), "GND"),
        (("C24", "2"), "GND"),
        (("D14", "2"), "GND"),
        (("D15", "2"), "GND"),
        (("R6", "1"), "+12V_SW"),
        (("R6", "2"), "GND"),
        (("Q4", "1"), "ES_DIV"),
        (("Q4", "2"), "GND"),
        (("Q4", "3"), "ES_INV_N"),
        (("Q5", "1"), "ES_INV_N"),
        (("Q5", "2"), "GND"),
        (("Q5", "3"), "ESTOP_OK_INT"),
        (("R10", "1"), "+3V3"),
        (("R10", "2"), "ESTOP_OK_INT"),
        (("R9", "1"), "+3V3"),
        (("R9", "2"), "ES_INV_N"),
        (("R4", "1"), "VBAT_PRE"),
        (("R4", "2"), "ES_PULL"),
        (("C7", "1"), "VBAT_PRE"),
        (("Q6", "3"), "VBAT_PRE"),
        (("D3", "1"), "VBAT_PRE"),
        (("Q3", "4"), "ES_GATE"),
        (("U1", "1"), "VBAT_PRE_IN"),
        (("U1", "2"), "VBAT_PRE"),
        (("U1", "4"), "+3V3"),
        (("U1", "7"), "+3V3"),
        (("U1", "8"), "+3V3"),
        (("U1", "5"), "I2C_SCL"),
        (("U1", "6"), "I2C_SDA"),
        (("R12", "1"), "+5V_CORE"),
        (("R12", "2"), "PWR_LED_A"),
        (("J4", "3"), "PWR_LED_A"),
        (("J4", "4"), "GND"),
        (("J10", "1"), "+5V_CORE"),
        (("J10", "2"), "GND"),
    ]
    for rp, want in assert_nets:
        got = pn.get(rp)
        if got != want:
            err("netlist check %s.%s expected %s, got %s" % (rp[0], rp[1], want, got))

    # DC solution of the two-contact chain, from the netlists of both boards
    chain_msgs, n_part_faults = check_estop_chain(data, ch_rows)
    errors.extend(chain_msgs)

    # Q3 heating and peak current while it switches under load
    import q3_switching
    q3_msgs, q3_line = q3_switching.check(data["components"])
    errors.extend(q3_msgs)

    if not data["components"]["J10"]["dnp"]:
        err("optional fan header J10 must have dnp=yes")

    # Zero TBD-PINOUT symbols and zero placeholder footprints allowed on power-board!
    tbd_counts = defaultdict(int)
    for ref, comp in sorted(data["components"].items()):
        if comp["is_power"]:
            continue
        if comp["pin_verified"] == "TBD-PINOUT":
            tbd_counts[comp["lib_id"]] += 1
        if comp["footprint"] == "TBD_VERIFY_BEFORE_LAYOUT":
            err("placeholder footprint TBD_VERIFY_BEFORE_LAYOUT remains on %s (%s)" % (ref, comp["lib_id"]))
    if tbd_counts:
        err("TBD-PINOUT symbols remain on power-board: %s" % sorted(tbd_counts))

    # 6. Export CSVs
    exp_p, exp_n, exp_b = build_export_tables(data)
    exp_dir = os.path.join(proj_dir, "exports")
    for fname, want in (("pinout.csv", exp_p), ("netlist-draft.csv", exp_n), ("bom-draft.csv", exp_b)):
        fpath = os.path.join(exp_dir, fname)
        _, got = _read_csv_lf(fpath)
        if got != want:
            err("export mismatch in exports/%s (%d vs %d rows)" % (fname, len(got), len(want)))
    if not os.path.isfile(os.path.join(exp_dir, "block-diagram.svg")):
        err("missing exports/block-diagram.svg")

    n_real = sum(1 for c in data["components"].values() if not c["is_power"])
    tbd_str = ", ".join("%s(%d)" % (k, tbd_counts[k]) for k in sorted(tbd_counts))
    print("verify_sch summary:")
    print("  sheets=1 instances=1 uuids=%d components=%d nets=%d" % (len(seen_u), n_real, len(data["net_pins"])))
    print("  local_syms=%d (unused=%d) cross_board_pins=%d" % (
        len(defined_syms), len(unused_syms), len(cross_checks)
    ))
    print("  e-stop DC simulation: %d cases + %d part faults, each at %s V" % (
        len(ESTOP_CASES), n_part_faults, " / ".join("%.1f" % v for v in ESTOP_VBAT)
    ))
    print("  " + q3_line)
    print("  exports: pinout=%d netlist=%d bom_lines=%d" % (len(exp_p), len(exp_n), len(exp_b)))
    print("  TBD-PINOUT lib_ids=%d (instances=%d): %s" % (len(tbd_counts), sum(tbd_counts.values()), tbd_str))
    for w_msg in warnings:
        print("  WARN: " + w_msg)
    for e_msg in errors:
        print("  ERROR: " + e_msg)
    print("  result: %s (%d errors, %d warnings)" % ("FAIL" if errors else "PASS", len(errors), len(warnings)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(verify())
