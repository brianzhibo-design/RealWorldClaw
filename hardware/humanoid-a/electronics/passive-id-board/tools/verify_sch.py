"""Independent structural verifier for RWC-H1A Passive ID Board (T1 / G1, stdlib only)."""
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
ARM_PINOUT = os.path.normpath(os.path.join(PROJ_DIR, "..", "arm-board", "exports", "pinout.csv"))
ROOT_SCH, PROJECT_NAME, SYM_LIB_NAME = "passive-id-board.kicad_sch", "passive-id-board", "RWC_Passive_ID"
POWER_RAILS = {"+5V", "GND"}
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
            "ref": ref, "value": val, "lib_id": lid, "sheet_path": "/", "footprint": pr.get("Footprint", ""),
            "pin_verified": pr.get("Pin_Verified", ls.props.get("Pin_Verified", ("",))[0]),
            "description": pr.get("Description", ls.props.get("Description", ("",))[0]),
            "notes": pr.get("Notes", ""), "in_bom": _yes(sn, "in_bom"),
            "dnp": _yes(sn, "dnp"), "is_power": ls.is_power,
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
                    "ref": ref, "pin_num": pnum, "pin_name": pin.name,
                    "pin_type": pin.etype, "sheet_path": "/", "pt": pt,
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
        "tree": tree, "raw": txt, "dsu": dsu, "components": comps, "pin_meta": pmeta, "pin_net": pn,
        "net_pins": dict(npins), "root_pins": dict(rpins), "flag_nets": fnets,
        "labels": labels, "ncs": ncs, "uuids": uuids, "used": used, "dups": dups,
    }


def build_export_tables(data):
    pr = [
        [rp[0], data["components"][rp[0]]["value"], data["components"][rp[0]]["lib_id"], "/",
         rp[1], data["pin_meta"][rp]["pin_name"], data["pin_meta"][rp]["pin_type"],
         data["pin_net"][rp], data["components"][rp[0]]["pin_verified"], data["components"][rp[0]]["footprint"]]
        for rp in sorted(data["pin_meta"], key=lambda x: (_nk(x[0]), _nk(x[1])))
    ]
    nr = [[n, str(len(rps)), " ".join("%s.%s" % rp for rp in rps)] for n, rps in sorted(data["net_pins"].items())]
    gr = defaultdict(list)
    for ref, c in data["components"].items():
        if c["is_power"] or not c["in_bom"]:
            continue
        st = "DNP - variant option / not in main BOM" if c["dnp"] else DRAFT_BOM_STATUS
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
    if json.loads(open(os.path.join(proj_dir, PROJECT_NAME + ".kicad_pro")).read())["meta"]["filename"] != PROJECT_NAME + ".kicad_pro":
        err("bad pro")
    if str(find(parse(open(os.path.join(proj_dir, "sym-lib-table")).read()), "version")[1]) != "7":
        err("bad sym-lib-table")
    fp_tbl = os.path.join(proj_dir, "fp-lib-table")
    if not os.path.isfile(fp_tbl) or str(find(parse(open(fp_tbl).read()), "version")[1]) != "7":
        err("bad or missing fp-lib-table")
    edge_mod = os.path.join(proj_dir, "lib", "RWC_Passive_ID.pretty", "PassiveID_EdgePad_6P.kicad_mod")
    if not os.path.isfile(edge_mod):
        err("missing local PassiveID_EdgePad_6P footprint")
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
    arm = {(r[0], r[4]): r[7] for r in _rcsv(ARM_PINOUT)}
    cross = 0
    for p, want_pid, pab_rp, want_pab, arm_rp, want_arm in (
        ("1", "ID_1W", ("JB2", "5"), "/B_Side_Module_Board/B_ID", ("J3B", "5"), "ID_1W"),
        ("2", "GND", ("JB1", "4"), "B_GND", ("J3A", "3"), "GND"),
        ("3", "USB_DP", ("JB2", "1"), "/B_Side_Module_Board/B_USB_DP", ("J3B", "1"), "W_USB_DP"),
        ("4", "USB_DN", ("JB2", "2"), "/B_Side_Module_Board/B_USB_DN", ("J3B", "2"), "W_USB_DN"),
        ("5", "USB_GND", ("JB2", "3"), "/B_Side_Module_Board/B_USB_GND", ("J3B", "3"), "W_USB_GND"),
        ("6", "+5V", ("JB1", "3"), "B_5V", ("J3A", "2"), "W_5V"),
    ):
        cross += 2
        if pn.get(("J1", p)) != want_pid or pab.get(pab_rp) != want_pab or arm.get(arm_rp) != want_arm:
            err("J1.%s cross-board mismatch" % p)

    if data["components"]["U1"]["dnp"] or data["components"]["D1"]["dnp"]:
        err("U1 DS28E07P+ and D1 ESD must be populated on both variants")
    if (pn[("U1", "1")], pn[("U1", "2")]) != ("GND", "ID_1W"):
        err("U1 DS28E07P+ TSOC-6 wiring mismatch (expected 1=GND, 2=ID_1W)")
    for p in ("3", "4", "5", "6"):
        if pn[("U1", p)] != "NC":
            err("U1 DS28E07P+ pin %s expected NC" % p)
    if dsu.find(("lab", "USB_GND")) == dsu.find(("pwr", "GND")):
        err("USB_GND shorted to GND (must preserve 1 ohm || 100 nF arm-board isolation)")
    for ref in ("R1", "J2", "U2", "J3"):
        if not data["components"][ref]["dnp"]:
            err("Variant component %s must be marked DNP by default" % ref)
    if pn[("R1", "1")] != "USB_GND" and pn[("R1", "2")] != "USB_GND":
        err("R1 must connect T1 tip pad J2 to USB_GND")

    tbd = defaultdict(int)
    for ref, c in sorted(data["components"].items()):
        if c["is_power"]:
            continue
        if c["pin_verified"] == "TBD-PINOUT":
            tbd[c["lib_id"]] += 1
        if "TBD" in c["footprint"]:
            err("TBD footprint on %s: %s" % (ref, c["footprint"]))
    if tbd:
        err("unexpected TBD-PINOUT remaining: %s" % dict(tbd))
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
    print("  TBD-PINOUT lib_ids=%d (instances=%d): %s" % (
        len(tbd), sum(tbd.values()), ", ".join("%s(%d)" % (k, tbd[k]) for k in sorted(tbd))
    ))
    for e in errors:
        print("  ERROR: " + e)
    print("  result: %s (%d errors, 0 warnings)" % ("FAIL" if errors else "PASS", len(errors)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(verify())
