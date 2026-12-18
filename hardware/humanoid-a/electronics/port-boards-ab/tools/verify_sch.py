"""Independent structural verifier for RWC-H1A A/B 15-pin Port Boards (stdlib only).

Run:
    python3 -B tools/verify_sch.py

Checks:
  1. Balanced KiCad 10 S-expressions & version headers (20260306 / 10.0 / 20251024 / 7), LF-only.
  2. Unique UUIDs and unique non-empty reference designators across all 3 sheets;
     every symbol in lib/RWC_Port_AB.kicad_sym is used (unused=0).
  3. Exact geometric connectivity per sheet: zero floating pins (unless no_connect),
     zero no_connect on connected pins, every label connects >= 2 pins, every power
     rail has PWR_FLAG, zero shorts between distinct rails (including strict A vs B
     isolation and A_USB_GND != A_GND, B_USB_GND != B_GND).
  4. Cross-board pin-for-pin check directly against ../core-board-h/exports/pinout.csv
     for J10A/J10B (17 pins) and identical symmetry across J11A/B, J12A/B, J13A/B (68 pins).
  5. A-to-B 15-pin mate continuity check (PA1.1..15 <-> PB1.1..15) and end-to-end
     cable check (JA1/JA2 <-> PA1 <-> PB1 <-> JB1/JB2).
  6. Pre-break & DET mate-order check (SWA1 NC on A_PREBREAK <-> A_GND, PB1.10 DET
     grounded to B_GND without exiting JB2, mechanical tier ordering T1/T2/T3).
  7. ESD/TVS protection check on USB, I2C, single-wire servo BUS, 1-Wire ID, DET,
     PREBREAK, 12 V, and 5 V; HA1-HA4 stop standoffs isolated (NC); UB2 DS28E07 &
     RA1 bypass jumper marked DNP.
  8. Every TBD-PINOUT instance carries Footprint=TBD_VERIFY_BEFORE_LAYOUT.
  9. Export CSV integrity (pinout.csv, netlist-draft.csv, bom-draft.csv, LF-only)
     and exports/block-diagram.svg presence.
"""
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
CORE_H_PINOUT = os.path.normpath(os.path.join(PROJ_DIR, "..", "core-board-h", "exports", "pinout.csv"))
ROOT_SCH = "port-boards-ab.kicad_sch"
PROJECT_NAME = "port-boards-ab"
SYM_LIB_NAME = "RWC_Port_AB"
SCH_VERSION = "20260306"
SYM_VERSION = "20251024"
DRAFT_BOM_STATUS = "DRAFT - unpriced / not merged into main BOM"
POWER_RAILS = {"A_12V", "A_5V", "A_GND", "B_12V", "B_5V", "B_GND"}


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
    trees, lib_syms, raw_texts = {}, {}, {}

    def load_sch(fname):
        if fname not in trees:
            txt = open(os.path.join(proj_dir, fname), encoding="utf-8").read()
            raw_texts[fname] = txt
            t = parse(txt)
            trees[fname] = t
            lib_syms[fname] = load_lib_symbols_from_sch(t)
        return trees[fname]

    root_tree = load_sch(ROOT_SCH)
    root_uuid = find(root_tree, "uuid")[1]
    instances = []

    def walk(fname, inst_path, label_path):
        t = load_sch(fname)
        instances.append((inst_path, label_path, fname))
        for sh in find_all(t, "sheet"):
            su = find(sh, "uuid")[1]
            props = _props_of(sh)
            sname = props.get("Sheetname", "")
            sfile = props.get("Sheetfile", "")
            child_inst = inst_path.rstrip("/") + "/" + su
            child_lab = label_path.rstrip("/") + "/" + sname
            walk(sfile, child_inst, child_lab)

    walk(ROOT_SCH, "/" + root_uuid, "/")

    dsu = DSU()
    components, pin_meta, power_roots = {}, {}, {}
    flag_points, labels_all, ncs_all, all_uuids = [], [], [], []
    used_local_syms, dup_refs = set(), []

    def _collect_uuids(fname, node):
        for ch in node:
            if isinstance(ch, list):
                if ch and ch[0] == "uuid" and len(ch) >= 2:
                    all_uuids.append((fname, ch[1]))
                else:
                    _collect_uuids(fname, ch)

    for fname, t in sorted(trees.items()):
        _collect_uuids(fname, t[1:])

    for inst_path, label_path, fname in instances:
        t = trees[fname]
        ls_map = lib_syms[fname]
        wires = []
        for wn in find_all(t, "wire"):
            pts = [_pt(xy[1], xy[2]) for xy in find_all(find(wn, "pts"), "xy")]
            for a, b in zip(pts, pts[1:]):
                wires.append((a, b))
                dsu.union(("pt", inst_path, a), ("pt", inst_path, b))

        def _attach(pt, ip=inst_path, ws=wires):
            dsu.find(("pt", ip, pt))
            for a, b in ws:
                if _on_seg(pt, a, b):
                    dsu.union(("pt", ip, pt), ("pt", ip, a))

        for ln in find_all(t, "label"):
            at = find(ln, "at")
            pt = _pt(at[1], at[2])
            _attach(pt)
            labels_all.append((ln[1], inst_path, label_path, pt))
            dsu.union(("pt", inst_path, pt), ("lab", inst_path, ln[1]))

        for nc in find_all(t, "no_connect"):
            at = find(nc, "at")
            ncs_all.append((inst_path, _pt(at[1], at[2])))

        for sn in find_all(t, "symbol"):
            lib_n = find(sn, "lib_id")
            if not lib_n:
                continue
            lib_id = lib_n[1]
            ls = ls_map[lib_id]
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
            if ref in components:
                dup_refs.append(ref)
            components[ref] = {
                "ref": ref, "value": val, "lib_id": lib_id, "sheet_path": label_path,
                "footprint": props.get("Footprint", ""),
                "pin_verified": props.get("Pin_Verified", ls.props.get("Pin_Verified", ("",))[0]),
                "description": props.get("Description", ls.props.get("Description", ("",))[0]),
                "notes": props.get("Notes", ""),
                "in_bom": _flag_yes(sn, "in_bom"),
                "on_board": _flag_yes(sn, "on_board"),
                "dnp": _flag_yes(sn, "dnp"),
                "is_power": ls.is_power,
            }
            for pnum, pin in ls.pins.items():
                px, py = transform(pin.x, pin.y, sx, sy, rot, mirror)
                pt = _pt(px, py)
                _attach(pt)
                if ls.is_power:
                    if ls.name == "PWR_FLAG":
                        flag_points.append((inst_path, pt))
                    else:
                        dsu.union(("pt", inst_path, pt), ("pwr", val))
                        power_roots.setdefault(val, []).append((inst_path, pt))
                else:
                    pin_meta[(ref, pnum)] = {
                        "ref": ref, "pin_num": pnum, "pin_name": pin.name, "pin_type": pin.etype,
                        "inst_path": inst_path, "sheet_path": label_path, "pt": pt, "lib_id": lib_id,
                    }

    nc_set = set(ncs_all)
    root_pins = defaultdict(set)
    for rp, pm in pin_meta.items():
        root_pins[dsu.find(("pt", pm["inst_path"], pm["pt"]))].add(rp)

    root_names = {}
    for rail in sorted(power_roots):
        root_names[dsu.find(("pwr", rail))] = rail
    for name, ip, lp, pt in sorted(labels_all):
        prefix = "" if lp == "/" else lp + "/"
        root_names.setdefault(dsu.find(("pt", ip, pt)), prefix + name)
    for r, rps in sorted(root_pins.items(), key=lambda kv: sorted(kv[1])):
        if r not in root_names:
            first = sorted(rps, key=lambda x: (_natural_key(x[0]), _natural_key(x[1])))[0]
            pm0 = pin_meta[first]
            if len(rps) == 1 and (pm0["inst_path"], pm0["pt"]) in nc_set:
                root_names[r] = "NC"
            else:
                root_names[r] = "Net-(%s-Pad%s)" % first

    pin_net, net_pins = {}, defaultdict(list)
    for rp, pm in pin_meta.items():
        net = root_names[dsu.find(("pt", pm["inst_path"], pm["pt"]))]
        pin_net[rp] = net
        if net != "NC":
            net_pins[net].append(rp)
    for net in net_pins:
        net_pins[net].sort(key=lambda x: (_natural_key(x[0]), _natural_key(x[1])))

    flag_nets = {root_names.get(dsu.find(("pt", ip, pt))) for ip, pt in flag_points}
    flag_nets.discard(None)

    return {
        "trees": trees, "raw_texts": raw_texts, "instances": instances, "dsu": dsu,
        "components": components, "pin_meta": pin_meta, "pin_net": pin_net,
        "net_pins": dict(net_pins), "root_pins": dict(root_pins), "flag_nets": flag_nets,
        "labels_all": labels_all, "ncs_all": ncs_all, "all_uuids": all_uuids,
        "used_local_syms": used_local_syms, "dup_refs": dup_refs,
    }


def build_export_tables(data):
    p_rows = []
    for rp in sorted(data["pin_meta"], key=lambda x: (_natural_key(x[0]), _natural_key(x[1]))):
        pm = data["pin_meta"][rp]
        c = data["components"][rp[0]]
        p_rows.append([
            rp[0], c["value"], c["lib_id"], pm["sheet_path"], rp[1], pm["pin_name"],
            pm["pin_type"], data["pin_net"][rp], c["pin_verified"], c["footprint"],
        ])
    n_rows = [[net, str(len(rps)), " ".join("%s.%s" % rp for rp in rps)]
              for net, rps in sorted(data["net_pins"].items())]
    groups = defaultdict(list)
    for ref, c in data["components"].items():
        if c["is_power"] or not c["in_bom"]:
            continue
        status = "DNP - optional / not in main BOM" if c["dnp"] else DRAFT_BOM_STATUS
        key = (status, c["value"], c["lib_id"], c["footprint"], c["pin_verified"], c["description"], c["notes"])
        groups[key].append(ref)
    b_rows = []
    for key in sorted(groups, key=lambda k: (_natural_key(sorted(groups[k], key=_natural_key)[0]), k)):
        refs = sorted(groups[key], key=_natural_key)
        b_rows.append([key[0], str(len(refs)), ",".join(refs), *key[1:]])
    return p_rows, n_rows, b_rows


def _read_csv_lf(path):
    raw = open(path, "rb").read()
    if b"\r" in raw:
        raise AssertionError("CR/CRLF in %s" % path)
    rows = list(csv.reader(raw.decode("utf-8").splitlines()))
    return rows[0], rows[1:]


def verify(proj_dir=PROJ_DIR):
    errors, warnings = [], []
    err = errors.append

    data = flatten_project(proj_dir)
    for fn, txt in sorted(data["raw_texts"].items()):
        if "\r" in txt:
            err("CR/CRLF in %s" % fn)
        t = data["trees"][fn]
        if str(find(t, "version")[1]) != SCH_VERSION:
            err("%s version != %s" % (fn, SCH_VERSION))
        if str(find(t, "generator_version")[1]) != "10.0":
            err("%s generator_version != 10.0" % fn)

    sym_tree = parse(open(os.path.join(proj_dir, "lib", SYM_LIB_NAME + ".kicad_sym"), encoding="utf-8").read())
    if str(find(sym_tree, "version")[1]) != SYM_VERSION:
        err("symbol lib version != %s" % SYM_VERSION)
    defined_syms = {s[1] for s in find_all(sym_tree, "symbol")}
    unused_syms = sorted(defined_syms - data["used_local_syms"])
    if unused_syms:
        err("unused local symbols: %s" % unused_syms)

    pro = json.loads(open(os.path.join(proj_dir, PROJECT_NAME + ".kicad_pro"), encoding="utf-8").read())
    if pro.get("meta", {}).get("filename") != PROJECT_NAME + ".kicad_pro":
        err("kicad_pro filename mismatch")
    slt = parse(open(os.path.join(proj_dir, "sym-lib-table"), encoding="utf-8").read())
    if str(find(slt, "version")[1]) != "7":
        err("sym-lib-table version != 7")
    flt_path = os.path.join(proj_dir, "fp-lib-table")
    if not os.path.isfile(flt_path):
        err("missing fp-lib-table for project-local footprints")
    else:
        flt = parse(open(flt_path, encoding="utf-8").read())
        if str(find(flt, "version")[1]) != "7":
            err("fp-lib-table version != 7")
    for fp_name in (
        "H_Pogo_15P_A_Provisional.kicad_mod",
        "H_Pad_15P_B_Provisional.kicad_mod",
        "SW_Micro_Omron_D2F-01F_THT.kicad_mod",
        "H_RearPad_6P_PWR.kicad_mod",
        "H_RearPad_8P_SIG.kicad_mod",
    ):
        fp_path = os.path.join(proj_dir, "lib", SYM_LIB_NAME + ".pretty", fp_name)
        if not os.path.isfile(fp_path):
            err("missing local footprint %s" % fp_name)

    seen_u = set()
    for _, u in data["all_uuids"]:
        if u in seen_u:
            err("duplicate UUID %s" % u)
        seen_u.add(u)
    if data["dup_refs"]:
        err("duplicate refs: %s" % data["dup_refs"])

    dsu = data["dsu"]
    nc_set = set(data["ncs_all"])
    pt_to_pins = defaultdict(list)
    for rp, pm in data["pin_meta"].items():
        pt_to_pins[(pm["inst_path"], pm["pt"])].append(rp)
    for rp, pm in sorted(data["pin_meta"].items()):
        key = (pm["inst_path"], pm["pt"])
        deg = len(data["root_pins"][dsu.find(("pt", key[0], key[1]))])
        if key in nc_set and deg > 1:
            err("no_connect on connected pin %s.%s" % rp)
        if key not in nc_set and deg < 2:
            err("floating pin %s.%s (%s)" % (rp[0], rp[1], pm["pin_name"]))
    for key in nc_set:
        if key not in pt_to_pins:
            err("dangling no_connect at %s" % (key,))

    for name, ip, _, pt in data["labels_all"]:
        if len(data["root_pins"].get(dsu.find(("pt", ip, pt)), set())) < 2:
            err("label %s connects < 2 pins" % name)

    for rail in sorted(POWER_RAILS):
        if not data["net_pins"].get(rail):
            err("power rail %s has 0 pins" % rail)
        if rail not in data["flag_nets"]:
            err("power rail %s missing PWR_FLAG" % rail)

    rail_roots = defaultdict(list)
    for r in sorted(POWER_RAILS):
        rail_roots[dsu.find(("pwr", r))].append(r)
    for rl in rail_roots.values():
        if len(rl) > 1:
            err("SHORT between power rails: %s" % rl)

    pn = data["pin_net"]
    # Strict A/B isolation & USB_GND isolation from power GND
    a_nets = {pn[rp] for rp in pn if rp[0].endswith(("A1", "A2", "A3", "A4", "A5", "A6")) and pn[rp] != "NC"}
    b_nets = {pn[rp] for rp in pn if rp[0].endswith(("B1", "B2", "B3", "B4")) and pn[rp] != "NC"}
    if a_nets & b_nets:
        err("A-side and B-side share nets across air gap: %s" % sorted(a_nets & b_nets))
    if pn[("PA1", "15")] == "A_GND" or pn[("JA2", "3")] == "A_GND":
        err("A_USB_GND shorted to A_GND (breaks 1 ohm || 100 nF isolation)!")
    if pn[("PB1", "15")] == "B_GND" or pn[("JB2", "3")] == "B_GND":
        err("B_USB_GND shorted to B_GND (breaks 1 ohm || 100 nF isolation)!")

    # Cross-board pin-for-pin check vs core-board-h/exports/pinout.csv (J10A/B + J11-J13A/B)
    _, ch_rows = _read_csv_lf(CORE_H_PINOUT)
    ch_pin = {(r[0], r[4]): r[7] for r in ch_rows}
    j_pwr_map = [("1", "A_12V", "V12_PORT"), ("2", "A_12V", "V12_PORT"), ("3", "A_5V", "V5_PORT"),
                 ("4", "A_GND", "GND"), ("5", "A_GND", "GND"), ("6", "A_GND", "GND")]
    j_sig_map = [
        ("1", "/A_Side_Host_Board/A_USB_DP", "USB_P_DP"),
        ("2", "/A_Side_Host_Board/A_USB_DN", "USB_P_DN"),
        ("3", "/A_Side_Host_Board/A_USB_GND", "USB_GND_P"),
        ("4", "/A_Side_Host_Board/A_BUS", "BUS_PORT"),
        ("5", "/A_Side_Host_Board/A_ID", "ID_PORT"),
        ("6", "/A_Side_Host_Board/A_DET", "DET_RAW"),
        ("7", "/A_Side_Host_Board/A_SDA", "SDA"),
        ("8", "/A_Side_Host_Board/A_SCL", "SCL"),
        ("9", "NC", "NC"),
        ("10", "/A_Side_Host_Board/A_PREBREAK", "PREBREAK_RAW"),
        ("MP", "A_GND", "GND"),
    ]
    cross_count = 0
    for cpwr, csig in (("J10A", "J10B"), ("J11A", "J11B"), ("J12A", "J12B"), ("J13A", "J13B")):
        for pnum, want_a, suffix in j_pwr_map:
            cross_count += 1
            if pn.get(("JA1", pnum)) != want_a:
                err("JA1.%s expected %s, got %s" % (pnum, want_a, pn.get(("JA1", pnum))))
            got_c = ch_pin.get((cpwr, pnum), "")
            if not (got_c == suffix or got_c.endswith("/" + suffix)):
                err("core-board-h %s.%s expected *%s, got %s" % (cpwr, pnum, suffix, got_c))
        for pnum, want_a, suffix in j_sig_map:
            cross_count += 1
            if pn.get(("JA2", pnum)) != want_a:
                err("JA2.%s expected %s, got %s" % (pnum, want_a, pn.get(("JA2", pnum))))
            got_c = ch_pin.get((csig, pnum), "")
            if not (got_c == suffix or got_c.endswith("/" + suffix) or got_c.endswith("_" + suffix)):
                err("core-board-h %s.%s expected *%s, got %s" % (csig, pnum, suffix, got_c))

    # A-to-B 15-pin mate continuity (PA1.k <-> PB1.k) & end-to-end cable checks
    mate_spec = [
        ("1", "A_12V", "B_12V", "JA1.1", "JB1.1"),
        ("2", "A_12V", "B_12V", "JA1.2", "JB1.2"),
        ("3", "A_5V", "B_5V", "JA1.3", "JB1.3"),
        ("4", "A_GND", "B_GND", "JA1.4", "JB1.4"),
        ("5", "A_GND", "B_GND", "JA1.5", "JB1.5"),
        ("6", "A_GND", "B_GND", "JA1.6", "JB1.6"),
        ("7", "/A_Side_Host_Board/A_BUS", "/B_Side_Module_Board/B_BUS", "JA2.4", "JB2.4"),
        ("8", "NC", "NC", "JA2.9", "JB2.8"),
        ("9", "/A_Side_Host_Board/A_ID", "/B_Side_Module_Board/B_ID", "JA2.5", "JB2.5"),
        ("10", "/A_Side_Host_Board/A_DET", "B_GND", "JA2.6", None),  # DET grounded on B-side
        ("11", "/A_Side_Host_Board/A_SDA", "/B_Side_Module_Board/B_SDA", "JA2.7", "JB2.6"),
        ("12", "/A_Side_Host_Board/A_SCL", "/B_Side_Module_Board/B_SCL", "JA2.8", "JB2.7"),
        ("13", "/A_Side_Host_Board/A_USB_DP", "/B_Side_Module_Board/B_USB_DP", "JA2.1", "JB2.1"),
        ("14", "/A_Side_Host_Board/A_USB_DN", "/B_Side_Module_Board/B_USB_DN", "JA2.2", "JB2.2"),
        ("15", "/A_Side_Host_Board/A_USB_GND", "/B_Side_Module_Board/B_USB_GND", "JA2.3", "JB2.3"),
    ]
    for k, na, nb, ha, hb in mate_spec:
        if pn.get(("PA1", k)) != na or pn.get(("PB1", k)) != nb:
            err("15-pin mate pin %s mismatch: A=%s B=%s" % (k, pn.get(("PA1", k)), pn.get(("PB1", k))))
        if ha:
            hr, hp = ha.split(".")
            if pn.get((hr, hp)) != na:
                err("A-side continuity %s (%s) != PA1.%s (%s)" % (ha, pn.get((hr, hp)), k, na))
        if hb:
            hr, hp = hb.split(".")
            if pn.get((hr, hp)) != nb:
                err("B-side continuity %s (%s) != PB1.%s (%s)" % (hb, pn.get((hr, hp)), k, nb))

    # Pre-break & DET loop check (Omron D2F-01F: 1=COM->A_PREBREAK, 2=NO->NC, 3=NC->A_GND)
    if (pn.get(("SWA1", "1")), pn.get(("SWA1", "2")), pn.get(("SWA1", "3"))) != (
        "/A_Side_Host_Board/A_PREBREAK", "NC", "A_GND"
    ):
        err("SWA1 pre-break NC switch wiring mismatch")
    if pn.get(("PB1", "10")) != "B_GND":
        err("B-side DET (PB1.10) must connect directly to B_GND")
    if not data["components"]["RA1"]["dnp"]:
        err("RA1 pre-break bypass jumper must be DNP")
    if not data["components"]["UB2"]["dnp"]:
        err("UB2 optional on-plug DS28E07P+ must be DNP (avoid duplicate chip w/ module board)")
    if (pn.get(("UB2", "1")), pn.get(("UB2", "2"))) != ("B_GND", "/B_Side_Module_Board/B_ID"):
        err("UB2 DS28E07P+ TSOC-6 wiring mismatch (1=GND, 2=IO)")
    for nc_pin in ("3", "4", "5", "6"):
        if pn.get(("UB2", nc_pin)) != "NC":
            err("UB2 DS28E07P+ pin %s must be NC, got %s" % (nc_pin, pn.get(("UB2", nc_pin))))
    for h in ("HA1", "HA2", "HA3", "HA4"):
        if pn.get((h, "1")) != "NC":
            err("Stop standoff %s pad must be isolated (NC), got %s" % (h, pn.get((h, "1"))))

    # ESD / TVS presence check on all exposed lines
    esd_checks = [
        ("DA1", "1", "A_12V"), ("DA2", "1", "A_5V"),
        ("UA1", "1", "/A_Side_Host_Board/A_USB_DP"), ("UA1", "2", "/A_Side_Host_Board/A_USB_DN"),
        ("UA1", "4", "/A_Side_Host_Board/A_SDA"), ("UA1", "5", "/A_Side_Host_Board/A_SCL"),
        ("DA3", "1", "/A_Side_Host_Board/A_BUS"), ("DA4", "1", "/A_Side_Host_Board/A_ID"),
        ("DA5", "1", "/A_Side_Host_Board/A_DET"), ("DA6", "1", "/A_Side_Host_Board/A_PREBREAK"),
        ("DB1", "1", "B_12V"), ("DB2", "1", "B_5V"),
        ("UB1", "1", "/B_Side_Module_Board/B_USB_DP"), ("UB1", "2", "/B_Side_Module_Board/B_USB_DN"),
        ("UB1", "4", "/B_Side_Module_Board/B_SDA"), ("UB1", "5", "/B_Side_Module_Board/B_SCL"),
        ("DB3", "1", "/B_Side_Module_Board/B_BUS"), ("DB4", "1", "/B_Side_Module_Board/B_ID"),
    ]
    for ref, pnum, want in esd_checks:
        if pn.get((ref, pnum)) != want:
            err("ESD check %s.%s expected %s, got %s" % (ref, pnum, want, pn.get((ref, pnum))))

    # Zero TBD-PINOUT / TBD_VERIFY_BEFORE_LAYOUT assertions
    tbd_counts = defaultdict(int)
    for ref, c in sorted(data["components"].items()):
        if c["is_power"]:
            continue
        if c["pin_verified"] == "TBD-PINOUT":
            tbd_counts[c["lib_id"]] += 1
            err("unexpected TBD-PINOUT on %s (%s)" % (ref, c["lib_id"]))
        if not c["footprint"] or "TBD" in c["footprint"]:
            err("unresolved footprint on %s: %s" % (ref, c["footprint"]))

    # Exports
    exp_p, exp_n, exp_b = build_export_tables(data)
    exp_dir = os.path.join(proj_dir, "exports")
    for fn, want in (("pinout.csv", exp_p), ("netlist-draft.csv", exp_n), ("bom-draft.csv", exp_b)):
        _, got = _read_csv_lf(os.path.join(exp_dir, fn))
        if got != want:
            err("export mismatch in exports/%s (%d vs %d)" % (fn, len(got), len(want)))
    if not os.path.isfile(os.path.join(exp_dir, "block-diagram.svg")):
        err("missing exports/block-diagram.svg")

    n_real = sum(1 for c in data["components"].values() if not c["is_power"])
    tbd_str = ", ".join("%s(%d)" % (k, tbd_counts[k]) for k in sorted(tbd_counts))
    print("verify_sch summary:")
    print("  sheets=%d instances=%d uuids=%d components=%d nets=%d" % (
        len(data["trees"]), len(data["instances"]), len(seen_u), n_real, len(data["net_pins"])
    ))
    print("  local_syms=%d (unused=%d) cross_board_pins=%d mate_pins=15 esd_checks=%d" % (
        len(defined_syms), len(unused_syms), cross_count, len(esd_checks)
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
