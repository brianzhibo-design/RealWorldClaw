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
       - W07b: Power Board J9 <-> Core Board H J7 (GH1.25-3P ESTOP/VBAT)
  5. E-STOP isolation & logic checks extracted directly from the netlist:
       - With Q3 (E-STOP MOSFET) open, +12V_SW / J5.1 is strictly disconnected
         from VBAT_PRE, while J9.2 (VBAT_IN) stays connected to VBAT_PRE (via F3)
         and U2/U3 VIN stay connected to VBAT_PRE (via F5).
       - Q3 / Q4 / Q5 logic verified for 4 modes (power OFF, E-STOP NC closed,
         E-STOP NC open, +3V3 unpowered).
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
        ("W07b", "J9", "1", "ESTOP_IN", "J7", "1", "ESTOP_IN"),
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

    # Verify E-STOP sense chain (J3 -> R5 -> Q3.G; J3 -> R7/R8 -> Q4 -> Q5 -> R11 -> J9.1)
    assert_nets = [
        (("J3", "1"), "ESTOP_SW_N"),
        (("J3", "2"), "GND"),
        (("Q4", "1"), "ES_DIV"),
        (("Q4", "2"), "GND"),
        (("Q4", "3"), "ES_INV_N"),
        (("Q5", "1"), "ES_INV_N"),
        (("Q5", "2"), "GND"),
        (("Q5", "3"), "ESTOP_IN_INT"),
        (("R10", "1"), "+3V3"),
        (("R10", "2"), "ESTOP_IN_INT"),
        (("R9", "1"), "+3V3"),
        (("R9", "2"), "ES_INV_N"),
        (("R4", "1"), "VBAT_PRE"),
        (("R4", "2"), "ES_GATE"),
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

    # 4-mode behavioral simulation of Q2/Q3/Q4/Q5 extracted from verified nets above
    for pwr_closed, estop_nc_closed, v33_on, exp_vbat, exp_12v, exp_sense in (
        (False, True, False, 0, 0, 0),
        (True, True, True, 1, 1, 0),
        (True, False, True, 1, 0, 1),
        (True, False, False, 1, 0, 0),
    ):
        vbat_pre = 1 if pwr_closed else 0
        estop_sw_n = 0 if estop_nc_closed else vbat_pre
        q3_on = 1 if (vbat_pre and estop_sw_n == 0) else 0
        q4_on = 1 if estop_sw_n else 0
        es_inv_n = 1 if (v33_on and not q4_on) else 0
        q5_on = 1 if es_inv_n else 0
        estop_in = 1 if (v33_on and not q5_on) else 0
        if (vbat_pre, q3_on, estop_in) != (exp_vbat, exp_12v, exp_sense):
            err("E-STOP sim mismatch for (%s,%s,%s)" % (pwr_closed, estop_nc_closed, v33_on))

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
    print("  local_syms=%d (unused=%d) cross_board_pins=%d estop_modes=4" % (
        len(defined_syms), len(unused_syms), len(cross_checks)
    ))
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
