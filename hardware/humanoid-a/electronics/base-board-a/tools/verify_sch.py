"""Independent structural verifier for RWC-H1A Base Board A (stdlib only)."""

import csv
import json
import os
import sys
from collections import defaultdict

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
CORE_H_TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools"))
if CORE_H_TOOLS not in sys.path:
    sys.path.append(CORE_H_TOOLS)

from kicadlib import load_lib_symbols_from_sch, transform  # noqa: E402
from sexp import find, find_all, parse  # noqa: E402

PROJ_DIR = os.path.normpath(os.path.join(HERE, ".."))
PORT_AB_PINOUT = os.path.normpath(os.path.join(PROJ_DIR, "..", "port-boards-ab", "exports", "pinout.csv"))
GUARD_PINOUT = os.path.normpath(os.path.join(PROJ_DIR, "..", "guard-board", "exports", "pinout.csv"))
ROOT_SCH, PROJECT_NAME, SYM_LIB_NAME = "base-board-a.kicad_sch", "base-board-a", "RWC_Base_A"
POWER_RAILS = {"+12V", "+5V", "+3V3", "GND"}
DRAFT_BOM_STATUS = "DRAFT - unpriced / not merged into main BOM"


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


def _props(n):
    return {p[1]: p[2] for p in find_all(n, "property")}


def _yes(n, k):
    x = find(n, k)
    return x is not None and len(x) >= 2 and str(x[1]) == "yes"


def _nk(ref):
    out, buf = [], ""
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
    txt = open(os.path.join(proj_dir, ROOT_SCH), encoding="utf-8").read()
    tree = parse(txt)
    ls_map = load_lib_symbols_from_sch(tree)
    uuids = []

    def _cu(n):
        for ch in n:
            if isinstance(ch, list):
                if ch and ch[0] == "uuid" and len(ch) >= 2:
                    uuids.append(ch[1])
                else:
                    _cu(ch)

    _cu(tree[1:])
    dsu, wires = DSU(), []
    for wn in find_all(tree, "wire"):
        pts = [_pt(xy[1], xy[2]) for xy in find_all(find(wn, "pts"), "xy")]
        for a, b in zip(pts, pts[1:]):
            wires.append((a, b))
            dsu.union(("pt", a), ("pt", b))

    def _att(pt):
        dsu.find(("pt", pt))
        for a, b in wires:
            if _on_seg(pt, a, b):
                dsu.union(("pt", pt), ("pt", a))

    labels = []
    for ln in find_all(tree, "label"):
        at = find(ln, "at")
        pt = _pt(at[1], at[2])
        _att(pt)
        labels.append((ln[1], pt))
        dsu.union(("pt", pt), ("lab", ln[1]))
    ncs = [_pt(find(nc, "at")[1], find(nc, "at")[2]) for nc in find_all(tree, "no_connect")]
    comps, pmeta, proots, flags, used, dups = {}, {}, {}, [], set(), []
    for sn in find_all(tree, "symbol"):
        ln = find(sn, "lib_id")
        if not ln:
            continue
        lid = ln[1]
        ls = ls_map[lid]
        if lid.startswith(SYM_LIB_NAME + ":"):
            used.add(lid.split(":", 1)[1])
        pr = _props(sn)
        ref, val = pr.get("Reference", ""), pr.get("Value", "")
        at = find(sn, "at")
        sx, sy, rot = float(at[1]), float(at[2]), int(float(at[3])) if len(at) > 3 else 0
        mn = find(sn, "mirror")
        mir = str(mn[1]) if (mn and len(mn) >= 2) else None
        if ref in comps:
            dups.append(ref)
        comps[ref] = {
            "ref": ref,
            "value": val,
            "lib_id": lid,
            "sheet_path": "/",
            "footprint": pr.get("Footprint", ""),
            "pin_verified": pr.get("Pin_Verified", ls.props.get("Pin_Verified", ("",))[0]),
            "description": pr.get("Description", ls.props.get("Description", ("",))[0]),
            "notes": pr.get("Notes", ""),
            "in_bom": _yes(sn, "in_bom"),
            "dnp": _yes(sn, "dnp"),
            "is_power": ls.is_power,
        }
        for pnum, pin in ls.pins.items():
            pt = _pt(*transform(pin.x, pin.y, sx, sy, rot, mir))
            _att(pt)
            if ls.is_power:
                if ls.name == "PWR_FLAG":
                    flags.append(pt)
                else:
                    dsu.union(("pt", pt), ("pwr", val))
                    proots.setdefault(val, []).append(pt)
            else:
                pmeta[(ref, pnum)] = {
                    "ref": ref,
                    "pin_num": pnum,
                    "pin_name": pin.name,
                    "pin_type": pin.etype,
                    "sheet_path": "/",
                    "pt": pt,
                }
    nc_set = set(ncs)
    rpins = defaultdict(set)
    for rp, pm in pmeta.items():
        rpins[dsu.find(("pt", pm["pt"]))].add(rp)
    rnames = {dsu.find(("pwr", r)): r for r in sorted(proots)}
    for nm, pt in sorted(labels):
        rnames.setdefault(dsu.find(("pt", pt)), nm)
    for r, rps in sorted(rpins.items(), key=lambda kv: sorted(kv[1])):
        if r not in rnames:
            f0 = sorted(rps, key=lambda x: (_nk(x[0]), _nk(x[1])))[0]
            rnames[r] = "NC" if (len(rps) == 1 and pmeta[f0]["pt"] in nc_set) else "Net-(%s-Pad%s)" % f0
    pn, npins = {}, defaultdict(list)
    for rp, pm in pmeta.items():
        net = rnames[dsu.find(("pt", pm["pt"]))]
        pn[rp] = net
        if net != "NC":
            npins[net].append(rp)
    for n in npins:
        npins[n].sort(key=lambda x: (_nk(x[0]), _nk(x[1])))
    fnets = {rnames.get(dsu.find(("pt", pt))) for pt in flags} - {None}
    return {
        "tree": tree,
        "raw": txt,
        "dsu": dsu,
        "components": comps,
        "pin_meta": pmeta,
        "pin_net": pn,
        "net_pins": dict(npins),
        "root_pins": dict(rpins),
        "flag_nets": fnets,
        "labels": labels,
        "ncs": ncs,
        "uuids": uuids,
        "used": used,
        "dups": dups,
    }


def build_export_tables(data):
    pr = [
        [
            rp[0],
            data["components"][rp[0]]["value"],
            data["components"][rp[0]]["lib_id"],
            "/",
            rp[1],
            data["pin_meta"][rp]["pin_name"],
            data["pin_meta"][rp]["pin_type"],
            data["pin_net"][rp],
            data["components"][rp[0]]["pin_verified"],
            data["components"][rp[0]]["footprint"],
        ]
        for rp in sorted(data["pin_meta"], key=lambda x: (_nk(x[0]), _nk(x[1])))
    ]
    nr = [[n, str(len(rps)), " ".join("%s.%s" % rp for rp in rps)] for n, rps in sorted(data["net_pins"].items())]
    gr = defaultdict(list)
    for ref, c in data["components"].items():
        if c["is_power"] or not c["in_bom"]:
            continue
        st = "DNP - optional / not in main BOM" if c["dnp"] else DRAFT_BOM_STATUS
        gr[(st, c["value"], c["lib_id"], c["footprint"], c["pin_verified"], c["description"], c["notes"])].append(ref)
    br = []
    for k in sorted(gr, key=lambda x: (_nk(sorted(gr[x], key=_nk)[0]), x)):
        refs = sorted(gr[k], key=_nk)
        br.append([k[0], str(len(refs)), ",".join(refs), *k[1:]])
    return pr, nr, br


def _rcsv(path):
    raw = open(path, "rb").read()
    if b"\r" in raw:
        raise AssertionError("CR/CRLF in %s" % path)
    return list(csv.reader(raw.decode("utf-8").splitlines()))[1:]


def verify(proj_dir=PROJ_DIR):
    errors = []
    err = errors.append
    data = flatten_project(proj_dir)
    t = data["tree"]
    if "\r" in data["raw"]:
        err("CR/CRLF")
    if str(find(t, "version")[1]) != "20260306" or str(find(t, "generator_version")[1]) != "10.0":
        err("bad sch header")
    st = parse(open(os.path.join(proj_dir, "lib", SYM_LIB_NAME + ".kicad_sym"), encoding="utf-8").read())
    if str(find(st, "version")[1]) != "20251024":
        err("bad sym version")
    defined = {s[1] for s in find_all(st, "symbol")}
    unused = sorted(defined - data["used"])
    if unused:
        err("unused syms: %s" % unused)
    if (
        json.loads(open(os.path.join(proj_dir, PROJECT_NAME + ".kicad_pro")).read())["meta"]["filename"]
        != PROJECT_NAME + ".kicad_pro"
    ):
        err("bad pro")
    if str(find(parse(open(os.path.join(proj_dir, "sym-lib-table")).read()), "version")[1]) != "7":
        err("bad sym-lib-table")
    if len(set(data["uuids"])) != len(data["uuids"]):
        err("dup UUID")
    if data["dups"]:
        err("dup refs: %s" % data["dups"])
    dsu, nc_set = data["dsu"], set(data["ncs"])
    for rp, pm in data["pin_meta"].items():
        deg = len(data["root_pins"][dsu.find(("pt", pm["pt"]))])
        if pm["pt"] in nc_set and deg > 1:
            err("NC on connected %s.%s" % rp)
        if pm["pt"] not in nc_set and deg < 2:
            err("floating %s.%s" % rp)
    for nm, pt in data["labels"]:
        if len(data["root_pins"].get(dsu.find(("pt", pt)), set())) < 2:
            err("dangling label %s" % nm)
    for r in sorted(POWER_RAILS):
        if not data["net_pins"].get(r) or r not in data["flag_nets"]:
            err("rail %s missing pins/flag" % r)
    if len({dsu.find(("pwr", r)) for r in POWER_RAILS}) != len(POWER_RAILS):
        err("rail short")

    pn = data["pin_net"]
    pab = {(r[0], r[4]): r[7] for r in _rcsv(PORT_AB_PINOUT)}
    cross = 0
    for p, wa, wb in (
        ("1", "+12V", "B_12V"),
        ("2", "+12V", "B_12V"),
        ("3", "+5V", "B_5V"),
        ("4", "GND", "B_GND"),
        ("5", "GND", "B_GND"),
        ("6", "GND", "B_GND"),
    ):
        cross += 1
        if pn.get(("J1A", p)) != wa or pab.get(("JB1", p)) != wb:
            err("W50 J1A.%s mismatch" % p)
    for p, wa, wb in (
        ("1", "WAIST_USB_DP", "/B_Side_Module_Board/B_USB_DP"),
        ("2", "WAIST_USB_DN", "/B_Side_Module_Board/B_USB_DN"),
        ("3", "WAIST_USB_GND", "/B_Side_Module_Board/B_USB_GND"),
        ("4", "BUS_SERVO", "/B_Side_Module_Board/B_BUS"),
        ("5", "ID_1W", "/B_Side_Module_Board/B_ID"),
        ("6", "I2C_SDA", "/B_Side_Module_Board/B_SDA"),
        ("7", "I2C_SCL", "/B_Side_Module_Board/B_SCL"),
        ("8", "NC", "NC"),
    ):
        cross += 1
        if pn.get(("J1B", p)) != wa or pab.get(("JB2", p)) != wb:
            err("W50 J1B.%s mismatch" % p)

    # W54: J5 to guard-board J1, pin for pin
    guard = {}
    if os.path.isfile(GUARD_PINOUT):
        guard = {(r[0], r[4]): r[7] for r in _rcsv(GUARD_PINOUT)}
    else:
        err("missing guard-board/exports/pinout.csv")
    for p, wa, wb in (
        ("1", "+5V", "+5V"),
        ("2", "+5V", "+5V"),
        ("3", "GND", "GND"),
        ("4", "GND", "GND"),
        ("5", "I2C_SDA", "WAIST_SDA"),
        ("6", "I2C_SCL", "WAIST_SCL"),
        ("7", "GND", "GND"),
        ("MP", "GND", "GND"),
    ):
        cross += 1
        if pn.get(("J5", p)) != wa or (guard and guard.get(("J1", p)) != wb):
            err("W54 J5.%s mismatch" % p)
    # Pull-ups for the waist I2C sit on core-board-h only
    for net in ("I2C_SDA", "I2C_SCL"):
        if any(ref.startswith("R") for ref, _ in data["net_pins"][net]):
            err("%s must not have a resistor on this board" % net)

    for j in ("J2A", "J2B", "J3A", "J3B"):
        if (pn[(j, "1")], pn[(j, "2")], pn[(j, "3")]) != ("GND", "+12V", "BUS_SERVO"):
            err("%s servo pin mismatch" % j)
    # LSM6DSLTR (ST DS11475, LGA-14L): 1=SA0(GND->0x6A), 12=CS(+3V3->I2C), 13=SCL, 14=SDA, 2/3=GND, 5/8=+3V3, 6/7=GND
    if (pn[("U4", "1")], pn[("U4", "12")], pn[("U4", "13")], pn[("U4", "14")]) != (
        "GND",
        "+3V3",
        "I2C_SCL",
        "I2C_SDA",
    ):
        err("U4 LSM6DSLTR I2C/SA0/CS mismatch (must be 0x6A I2C)")
    if (pn[("U4", "5")], pn[("U4", "8")], pn[("U4", "6")], pn[("U4", "7")]) != ("+3V3", "+3V3", "GND", "GND"):
        err("U4 LSM6DSLTR VDD/VDDIO/GND mismatch")
    if data["components"]["U2"]["dnp"]:
        err("U2 DS28E07P+ must be populated")
    if (pn[("U2", "1")], pn[("U2", "2")]) != ("GND", "ID_1W"):
        err("U2 DS28E07P+ TSOC-6 wiring mismatch (1=GND, 2=IO)")
    for nc_pin in ("3", "4", "5", "6"):
        if pn[("U2", nc_pin)] != "NC":
            err("U2 DS28E07P+ pin %s must be NC" % nc_pin)
    if not data["components"]["J4"]["dnp"] or not data["components"]["R1"]["dnp"]:
        err("J4/R1 must be DNP")
    if pn[("J1B", "3")] == "GND":
        err("WAIST_USB_GND directly shorted to GND")
    for h in ("H1", "H2", "H3", "H4"):
        if pn[(h, "1")] != "NC":
            err("%s must be NC" % h)

    tbd = defaultdict(int)
    for ref, c in sorted(data["components"].items()):
        if c["is_power"]:
            continue
        if c["pin_verified"] == "TBD-PINOUT":
            tbd[c["lib_id"]] += 1
            err("unexpected TBD-PINOUT on %s (%s)" % (ref, c["lib_id"]))
        if not c["footprint"] or "TBD" in c["footprint"]:
            err("unresolved footprint on %s: %s" % (ref, c["footprint"]))
    ep, en, eb = build_export_tables(data)
    exp = os.path.join(proj_dir, "exports")
    for fn, want in (("pinout.csv", ep), ("netlist-draft.csv", en), ("bom-draft.csv", eb)):
        if _rcsv(os.path.join(exp, fn)) != want:
            err("export mismatch %s" % fn)
    if not os.path.isfile(os.path.join(exp, "block-diagram.svg")):
        err("missing svg")

    nr = sum(1 for c in data["components"].values() if not c["is_power"])
    print("verify_sch summary:")
    print("  sheets=1 instances=1 uuids=%d components=%d nets=%d" % (len(data["uuids"]), nr, len(data["net_pins"])))
    print("  local_syms=%d (unused=%d) cross_board_pins=%d" % (len(defined), len(unused), cross))
    print("  exports: pinout=%d netlist=%d bom_lines=%d" % (len(ep), len(en), len(eb)))
    print(
        "  TBD-PINOUT lib_ids=%d (instances=%d): %s"
        % (len(tbd), sum(tbd.values()), ", ".join("%s(%d)" % (k, tbd[k]) for k in sorted(tbd)))
    )
    for e in errors:
        print("  ERROR: " + e)
    print("  result: %s (%d errors, 0 warnings)" % ("FAIL" if errors else "PASS", len(errors)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(verify())
