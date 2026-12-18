"""Independent structural verifier for RWC-H1A Hand V1 Suction Board (stdlib only)."""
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
ROOT_SCH, PROJECT_NAME, SYM_LIB_NAME = "hand-v1-board.kicad_sch", "hand-v1-board", "RWC_Hand_V1"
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
    if json.loads(open(os.path.join(proj_dir, PROJECT_NAME + ".kicad_pro")).read())["meta"]["filename"] != PROJECT_NAME + ".kicad_pro":
        err("bad pro")
    if str(find(parse(open(os.path.join(proj_dir, "sym-lib-table")).read()), "version")[1]) != "7":
        err("bad sym-lib-table")
    fp_tbl = os.path.join(proj_dir, "fp-lib-table")
    if not os.path.isfile(fp_tbl) or str(find(parse(open(fp_tbl).read()), "version")[1]) != "7":
        err("bad or missing fp-lib-table")
    xgzp_mod = os.path.join(proj_dir, "lib", "RWC_Hand_V1.pretty", "CFSensor_XGZP6847A_DIP-6_P2.54mm.kicad_mod")
    if not os.path.isfile(xgzp_mod):
        err("missing local XGZP6847A footprint")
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
    for p, wa, wb in (("1", "+12V", "B_12V"), ("2", "+12V", "B_12V"), ("3", "+5V", "B_5V"),
                      ("4", "GND", "B_GND"), ("5", "GND", "B_GND"), ("6", "GND", "B_GND")):
        cross += 1
        if pn.get(("J1A", p)) != wa or pab.get(("JB1", p)) != wb:
            err("V1 J1A.%s mismatch" % p)
    for p, wa, wb in (("1", "NC", "/B_Side_Module_Board/B_USB_DP"), ("2", "NC", "/B_Side_Module_Board/B_USB_DN"),
                      ("3", "NC", "/B_Side_Module_Board/B_USB_GND"), ("4", "NC", "/B_Side_Module_Board/B_BUS"),
                      ("5", "ID_1W", "/B_Side_Module_Board/B_ID"), ("6", "I2C_SDA", "/B_Side_Module_Board/B_SDA"),
                      ("7", "I2C_SCL", "/B_Side_Module_Board/B_SCL"), ("8", "NC", "NC")):
        cross += 1
        if pn.get(("J1B", p)) != wa or pab.get(("JB2", p)) != wb:
            err("V1 J1B.%s mismatch" % p)
    for p, want in (("1", "W_12V"), ("2", "W_5V"), ("3", "GND"), ("4", "GND")):
        cross += 1
        if arm.get(("J3A", p)) != want:
            err("arm-board J3A.%s expected %s" % (p, want))
    for p, want in (("1", "W_USB_DP"), ("2", "W_USB_DN"), ("3", "W_USB_GND"), ("4", "BUS_SERVO"),
                    ("5", "ID_1W"), ("6", "W_DET_RAW"), ("7", "I2C_SDA"), ("8", "I2C_SCL"),
                    ("9", "NC"), ("10", "W_PB_RAW"), ("MP", "GND")):
        cross += 1
        if arm.get(("J3B", p)) != want:
            err("arm-board J3B.%s expected %s" % (p, want))

    # Verified datasheet pinouts & fail-safe pump/valve checks
    if {pn[("R9", "1")], pn[("R9", "2")]} != {"PUMP_EN", "GND"}:
        err("R9 100k pulldown missing on PUMP_EN")
    if {pn[("R11", "1")], pn[("R11", "2")]} != {"VALVE_EN", "GND"}:
        err("R11 100k pulldown missing on VALVE_EN")
    if {pn[("R12", "1")], pn[("R12", "2")]} != {"SWCLK", "GND"}:
        err("R12 100k pulldown missing on PA14-BOOT0/SWCLK")
    if (pn[("Q1", "2")], pn[("Q1", "3")]) != ("GND", "PUMP_SW"):
        err("Q1 AO3400A SOT-23 pinout mismatch (expected 2=S=GND, 3=D=PUMP_SW)")
    if (pn[("Q2", "2")], pn[("Q2", "3")]) != ("GND", "VALVE_SW"):
        err("Q2 AO3400A SOT-23 pinout mismatch (expected 2=S=GND, 3=D=VALVE_SW)")
    if (pn[("D5", "1")], pn[("D5", "2")]) != ("PUMP_V12", "PUMP_SW"):
        err("D5 SS34 pump flyback mismatch")
    if (pn[("D6", "1")], pn[("D6", "2")]) != ("+12V", "VALVE_SW"):
        err("D6 SS34 valve flyback mismatch")
    if {pn[("R7", "1")], pn[("R7", "2")]} != {"+12V", "PUMP_V12"} or pn[("J3", "1")] != "+12V":
        err("R7 shunt / valve ahead-of-shunt mismatch")
    if (pn[("U5", "5")], pn[("U5", "6")]) != ("LOC_SCL", "LOC_SDA"):
        err("U5 INA219 must sit on private LOC I2C bus")
    if (pn[("U4", "20")], pn[("U4", "1")], pn[("U4", "16")], pn[("U4", "17")]) != ("I2C_SCL", "I2C_SDA", "LOC_SCL", "LOC_SDA"):
        err("U4 STM32G030F6P6 I2C1/I2C2 pinout mismatch")
    if pn[("U5", "5")] == pn[("U4", "20")] or pn[("U5", "6")] == pn[("U4", "1")]:
        err("Private LOC I2C shorted to host I2C")
    if (pn[("U2", "1")], pn[("U2", "2")]) != ("GND", "ID_1W") or data["components"]["U2"]["dnp"]:
        err("U2 DS28E07P+ must be populated with TSOC-6 1=GND, 2=ID_1W")
    if (pn[("U6", "1")], pn[("U6", "2")], pn[("U6", "3")], pn[("U6", "4")], pn[("U6", "5")], pn[("U6", "6")]) != (
        "NC", "+3V3", "GND", "+3V3", "ADC_VAC", "GND"
    ):
        err("U6 XGZP6847A DIP-6 pinout mismatch")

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
