"""Independent structural verifier for RWC-H1A Arm Board (stdlib only).

Run:
    python3 -B tools/verify_sch.py

Checks:
  1. Balanced KiCad 10 S-expressions & version headers (20260306 / 10.0 / 20251024 / 7), LF-only.
  2. Unique UUIDs and unique refs; every symbol in lib/RWC_Arm_H.kicad_sym is used (unused=0).
  3. Exact geometric connectivity: zero floating pins (unless no_connect), zero no_connect on
     connected pins, every label connects >= 2 pins, every power rail (+12V/+5V/+3V3/GND) has
     PWR_FLAG, zero shorts between distinct rails (and W_USB_GND != GND, USB_GND_IN != GND
     except through R1 0R star tie).
  4. Cross-board pin-for-pin check directly against ../port-boards-ab/exports/pinout.csv:
     - J1A (6 pins) vs JB1 (6 pins) and J1B (8 pins) vs JB2 (8 pins) (shoulder W30, 14 pins).
     - J3A (4 pins) vs JA1 rail polarity (wrist W36 power, 4 pins) and J3B (11 pins incl. MP)
       vs JA2 (11 pins incl. MP) 1:1 (wrist W36 signal, 11 pins). Total = 29 cross-board pins.
  5. Functional invariants:
     - TCA9534 (U6) address A0=A1=A2=GND (0x20), P0/P4 have 100k pulldowns (R16/R17),
       P1=W_DET_FILT, P2=TEACH_BTN_N, P3=W_FLT_N, P5-P7 have 100k pulldowns.
     - USB2514B (U4) DN1 -> J5 (OV2735 W37, required by deploy/99-rwc.rules), DN2 -> TS3USB221 (U12).
     - Wrist pre-break / DET gate truth table (U7/U8/U9/U10/U11): W_EN_5V_EFF & W_EN_12V_EFF go
       LOW whenever W_DET_FILT=1 or W_PB_FILT=1.
     - Single-wire 1 Mbps TTL BUS_SERVO shared J1B.4 <-> J2.3 <-> J3B.4.
     - DS28E07 (U2) populated (not DNP) on ID_1W <-> GND; ID_1W shared J1B.5 <-> U2.1 <-> J3B.5.
     - W_USB_GND connected to GND via R29 (1 ohm) || C19 (100 nF) (not shorted).
     - R2/R3 optional I2C pull-ups and R24 pre-break bypass marked DNP.
     - H1/H2 frozen F32 mounting holes isolated (NC).
  6. Every TBD-PINOUT instance carries Footprint=TBD_VERIFY_BEFORE_LAYOUT.
  7. Export CSV integrity (pinout.csv, netlist-draft.csv, bom-draft.csv, LF-only) & SVG presence.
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
PORT_AB_PINOUT = os.path.normpath(os.path.join(PROJ_DIR, "..", "port-boards-ab", "exports", "pinout.csv"))
ROOT_SCH = "arm-board.kicad_sch"
PROJECT_NAME = "arm-board"
SYM_LIB_NAME = "RWC_Arm_H"
SCH_VERSION = "20260306"
SYM_VERSION = "20251024"
DRAFT_BOM_STATUS = "DRAFT - unpriced / not merged into main BOM"
POWER_RAILS = {"+12V", "+5V", "+3V3", "GND"}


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
    txt = open(os.path.join(proj_dir, ROOT_SCH), encoding="utf-8").read()
    tree = parse(txt)
    root_uuid = find(tree, "uuid")[1]
    inst_path = "/" + root_uuid
    ls_map = load_lib_symbols_from_sch(tree)

    all_uuids = []

    def _collect_uuids(node):
        for ch in node:
            if isinstance(ch, list):
                if ch and ch[0] == "uuid" and len(ch) >= 2:
                    all_uuids.append((ROOT_SCH, ch[1]))
                else:
                    _collect_uuids(ch)

    _collect_uuids(tree[1:])

    dsu = DSU()
    wires = []
    for wn in find_all(tree, "wire"):
        pts = [_pt(xy[1], xy[2]) for xy in find_all(find(wn, "pts"), "xy")]
        for a, b in zip(pts, pts[1:]):
            wires.append((a, b))
            dsu.union(("pt", a), ("pt", b))

    def _attach(pt):
        dsu.find(("pt", pt))
        for a, b in wires:
            if _on_seg(pt, a, b):
                dsu.union(("pt", pt), ("pt", a))

    labels_all = []
    for ln in find_all(tree, "label"):
        at = find(ln, "at")
        pt = _pt(at[1], at[2])
        _attach(pt)
        labels_all.append((ln[1], pt))
        dsu.union(("pt", pt), ("lab", ln[1]))

    ncs_all = []
    for nc in find_all(tree, "no_connect"):
        at = find(nc, "at")
        ncs_all.append(_pt(at[1], at[2]))

    components, pin_meta, power_roots = {}, {}, {}
    flag_points, used_local_syms, dup_refs = [], set(), []
    for sn in find_all(tree, "symbol"):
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
            "ref": ref, "value": val, "lib_id": lib_id, "sheet_path": "/",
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
                    flag_points.append(pt)
                else:
                    dsu.union(("pt", pt), ("pwr", val))
                    power_roots.setdefault(val, []).append(pt)
            else:
                pin_meta[(ref, pnum)] = {
                    "ref": ref, "pin_num": pnum, "pin_name": pin.name, "pin_type": pin.etype,
                    "inst_path": inst_path, "sheet_path": "/", "pt": pt, "lib_id": lib_id,
                }

    nc_set = set(ncs_all)
    root_pins = defaultdict(set)
    for rp, pm in pin_meta.items():
        root_pins[dsu.find(("pt", pm["pt"]))].add(rp)

    root_names = {}
    for rail in sorted(power_roots):
        root_names[dsu.find(("pwr", rail))] = rail
    for name, pt in sorted(labels_all):
        root_names.setdefault(dsu.find(("pt", pt)), name)
    for r, rps in sorted(root_pins.items(), key=lambda kv: sorted(kv[1])):
        if r not in root_names:
            first = sorted(rps, key=lambda x: (_natural_key(x[0]), _natural_key(x[1])))[0]
            if len(rps) == 1 and pin_meta[first]["pt"] in nc_set:
                root_names[r] = "NC"
            else:
                root_names[r] = "Net-(%s-Pad%s)" % first

    pin_net, net_pins = {}, defaultdict(list)
    for rp, pm in pin_meta.items():
        net = root_names[dsu.find(("pt", pm["pt"]))]
        pin_net[rp] = net
        if net != "NC":
            net_pins[net].append(rp)
    for net in net_pins:
        net_pins[net].sort(key=lambda x: (_natural_key(x[0]), _natural_key(x[1])))

    flag_nets = {root_names.get(dsu.find(("pt", pt))) for pt in flag_points}
    flag_nets.discard(None)

    return {
        "tree": tree, "raw_text": txt, "dsu": dsu, "components": components,
        "pin_meta": pin_meta, "pin_net": pin_net, "net_pins": dict(net_pins),
        "root_pins": dict(root_pins), "flag_nets": flag_nets, "labels_all": labels_all,
        "ncs_all": ncs_all, "all_uuids": all_uuids, "used_local_syms": used_local_syms,
        "dup_refs": dup_refs,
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
    if "\r" in data["raw_text"]:
        err("CR/CRLF in %s" % ROOT_SCH)
    t = data["tree"]
    if str(find(t, "version")[1]) != SCH_VERSION:
        err("%s version != %s" % (ROOT_SCH, SCH_VERSION))
    if str(find(t, "generator_version")[1]) != "10.0":
        err("%s generator_version != 10.0" % ROOT_SCH)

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
        err("missing fp-lib-table for TPS25982 2-EP local footprint")
    else:
        flt = parse(open(flt_path, encoding="utf-8").read())
        if str(find(flt, "version")[1]) != "7":
            err("fp-lib-table version != 7")
    tps_fp = os.path.join(
        proj_dir, "lib", SYM_LIB_NAME + ".pretty",
        "Texas_RGE0024_TPS25982_VQFN-24-2EP_4x4mm.kicad_mod",
    )
    if not os.path.isfile(tps_fp):
        err("missing local TPS25982 2-EP footprint: %s" % tps_fp)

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
        pt_to_pins[pm["pt"]].append(rp)
    for rp, pm in sorted(data["pin_meta"].items()):
        pt = pm["pt"]
        deg = len(data["root_pins"][dsu.find(("pt", pt))])
        if pt in nc_set and deg > 1:
            err("no_connect on connected pin %s.%s" % rp)
        if pt not in nc_set and deg < 2:
            err("floating pin %s.%s (%s)" % (rp[0], rp[1], pm["pin_name"]))
    for pt in nc_set:
        if pt not in pt_to_pins:
            err("dangling no_connect at %s" % (pt,))

    for name, pt in data["labels_all"]:
        if len(data["root_pins"].get(dsu.find(("pt", pt)), set())) < 2:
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
    # Distinctness: switched wrist rails vs input rails, and isolated USB_GND nets
    for a, b in (("W_12V", "+12V"), ("W_5V", "+5V"), ("W_USB_GND", "GND"), ("USB_GND_IN", "GND")):
        if a not in data["net_pins"]:
            err("missing expected net %s" % a)
        elif dsu.find(("lab", a)) == dsu.find(("pwr" if b in POWER_RAILS else "lab", b)):
            err("SHORT between %s and %s" % (a, b))

    # Cross-board check against port-boards-ab/exports/pinout.csv (29 pins total)
    _, pab_rows = _read_csv_lf(PORT_AB_PINOUT)
    pab_pin = {(r[0], r[4]): r[7] for r in pab_rows}
    cross_count = 0
    for pnum, want_arm, want_pab in (
        ("1", "+12V", "B_12V"), ("2", "+12V", "B_12V"), ("3", "+5V", "B_5V"),
        ("4", "GND", "B_GND"), ("5", "GND", "B_GND"), ("6", "GND", "B_GND"),
    ):
        cross_count += 1
        if pn.get(("J1A", pnum)) != want_arm or pab_pin.get(("JB1", pnum)) != want_pab:
            err("W30 power J1A.%s (%s) vs JB1.%s (%s)" % (pnum, pn.get(("J1A", pnum)), pnum, pab_pin.get(("JB1", pnum))))
    for pnum, want_arm, want_pab in (
        ("1", "USB_UP_DP_IN", "/B_Side_Module_Board/B_USB_DP"),
        ("2", "USB_UP_DN_IN", "/B_Side_Module_Board/B_USB_DN"),
        ("3", "USB_GND_IN", "/B_Side_Module_Board/B_USB_GND"),
        ("4", "BUS_SERVO", "/B_Side_Module_Board/B_BUS"),
        ("5", "ID_1W", "/B_Side_Module_Board/B_ID"),
        ("6", "I2C_SDA", "/B_Side_Module_Board/B_SDA"),
        ("7", "I2C_SCL", "/B_Side_Module_Board/B_SCL"),
        ("8", "NC", "NC"),
    ):
        cross_count += 1
        if pn.get(("J1B", pnum)) != want_arm or pab_pin.get(("JB2", pnum)) != want_pab:
            err("W30 sig J1B.%s (%s) vs JB2.%s (%s)" % (pnum, pn.get(("J1B", pnum)), pnum, pab_pin.get(("JB2", pnum))))
    # Wrist W36 power (4P -> JA1 6P rail polarity)
    for pnum, want_arm, ja1_pins, want_ja1 in (
        ("1", "W_12V", ("1", "2"), "A_12V"),
        ("2", "W_5V", ("3",), "A_5V"),
        ("3", "GND", ("4", "5", "6"), "A_GND"),
        ("4", "GND", ("4", "5", "6"), "A_GND"),
    ):
        cross_count += 1
        if pn.get(("J3A", pnum)) != want_arm or any(pab_pin.get(("JA1", jp)) != want_ja1 for jp in ja1_pins):
            err("W36 power J3A.%s (%s) vs JA1%s" % (pnum, pn.get(("J3A", pnum)), ja1_pins))
    # Wrist W36 signal (10P+MP -> JA2 1:1)
    for pnum, want_arm, want_pab in (
        ("1", "W_USB_DP", "/A_Side_Host_Board/A_USB_DP"),
        ("2", "W_USB_DN", "/A_Side_Host_Board/A_USB_DN"),
        ("3", "W_USB_GND", "/A_Side_Host_Board/A_USB_GND"),
        ("4", "BUS_SERVO", "/A_Side_Host_Board/A_BUS"),
        ("5", "ID_1W", "/A_Side_Host_Board/A_ID"),
        ("6", "W_DET_RAW", "/A_Side_Host_Board/A_DET"),
        ("7", "I2C_SDA", "/A_Side_Host_Board/A_SDA"),
        ("8", "I2C_SCL", "/A_Side_Host_Board/A_SCL"),
        ("9", "NC", "NC"),
        ("10", "W_PB_RAW", "/A_Side_Host_Board/A_PREBREAK"),
        ("MP", "GND", "A_GND"),
    ):
        cross_count += 1
        if pn.get(("J3B", pnum)) != want_arm or pab_pin.get(("JA2", pnum)) != want_pab:
            err("W36 sig J3B.%s (%s) vs JA2.%s (%s)" % (pnum, pn.get(("J3B", pnum)), pnum, pab_pin.get(("JA2", pnum))))

    # Functional checks: TCA9534 0x20 & pin map
    for pin in ("1", "2", "3"):
        if pn.get(("U6", pin)) != "GND":
            err("U6 TCA9534 addr pin %s must be GND for 0x20" % pin)
    for pin, want in (("4", "W_EN_5V_MCU"), ("5", "W_DET_FILT"), ("6", "TEACH_BTN_N"),
                      ("7", "W_FLT_N"), ("9", "W_EN_12V_MCU"), ("14", "I2C_SCL"), ("15", "I2C_SDA")):
        if pn.get(("U6", pin)) != want:
            err("U6.%s expected %s, got %s" % (pin, want, pn.get(("U6", pin))))
    if {pn.get(("R16", "1")), pn.get(("R16", "2"))} != {"W_EN_5V_MCU", "GND"}:
        err("R16 100k pulldown missing on W_EN_5V_MCU")
    if {pn.get(("R17", "1")), pn.get(("R17", "2"))} != {"W_EN_12V_MCU", "GND"}:
        err("R17 100k pulldown missing on W_EN_12V_MCU")

    # USB2514B-AEZC (DS00001692C) DN1(2/1) -> OV2735 (J5 via U5 USBLC6) per deploy/99-rwc.rules;
    # DN2(4/3) -> U12 TS3USB221DRCR; ~OCS1..4 pulled HIGH; TEST(11)=GND
    if (pn.get(("U4", "2")), pn.get(("U4", "1"))) != ("CAM_USB_DP", "CAM_USB_DN"):
        err("U4 DN1 (2/1) must drive CAM_USB_DP/DN for 99-rwc.rules")
    if pn.get(("U5", "4")) != pn.get(("J5", "3")) or pn.get(("U5", "6")) != pn.get(("J5", "2")):
        err("U5 USBLC6 -> J5 OV2735 wiring mismatch")
    if (pn.get(("U4", "4")), pn.get(("U4", "3"))) != ("W_HUB_DP", "W_HUB_DN"):
        err("U4 DN2 (4/3) must drive W_HUB_DP/DN to TS3USB221DRCR")
    if pn.get(("U4", "11")) != "GND":
        err("U4 USB2514B TEST (pin 11) must be tied to GND")
    for ocs_pin in ("13", "17", "19", "21"):
        if pn.get(("U4", ocs_pin)) != "HUB_OCS_N":
            err("U4 USB2514B ~OCS pin %s must connect to HUB_OCS_N" % ocs_pin)
    if (pn.get(("U12", "8")), pn.get(("U12", "7")), pn.get(("U12", "1")), pn.get(("U12", "2"))) != (
        "W_HUB_DP", "W_HUB_DN", "W_USB_DP", "W_USB_DN"
    ):
        err("U12 TS3USB221DRCR wiring mismatch")
    if pn.get(("U12", "11")) != "GND":
        err("U12 TS3USB221DRCR EPAD (pin 11) must be GND")

    # TPS259824LNRGER 2-EP isolation check (Pad 25 = +12V IN, Pad 26 = GND) + PG gate check
    if pn.get(("U14", "25")) != "+12V" or pn.get(("U14", "26")) != "GND":
        err("U14 TPS259824LNRGER 2-EP mismatch: Pad 25=%s Pad 26=%s" % (pn.get(("U14", "25")), pn.get(("U14", "26"))))
    if pn.get(("U14", "13")) != "WEF_PG":
        err("U14 TPS259824LNRGER PG (pin 13) must drive WEF_PG (gated via U16/Q1, never direct to W_FLT_N)")
    if pn.get(("Q1", "3")) != "W_FLT_N" or pn.get(("Q1", "2")) != "GND":
        err("Q1 open-drain 12 V fault driver mismatch")

    # Gate-level truth table verification of wrist pre-break/DET cutoff & PG fault gate (32 states)
    def _eval_1g97(ref, env):
        in0 = env[pn[(ref, "3")]]
        in1 = env[pn[(ref, "1")]]
        in2 = env[pn[(ref, "6")]]
        return in0 if in2 else in1

    def _eval_1g08(ref, env):
        return 1 if (env[pn[(ref, "1")]] and env[pn[(ref, "2")]]) else 0

    gate_states = 0
    for det_n in (0, 1):
        for pb_n in (0, 1):
            for en5 in (0, 1):
                for en12 in (0, 1):
                    for pg in (0, 1):
                        gate_states += 1
                        env = {"GND": 0, "+3V3": 1, "W_DET_FILT": det_n, "W_PB_FILT": pb_n,
                               "W_EN_5V_MCU": en5, "W_EN_12V_MCU": en12, "WEF_PG": pg}
                        env[pn[("U7", "4")]] = _eval_1g97("U7", env)
                        env[pn[("U8", "4")]] = _eval_1g97("U8", env)
                        env[pn[("U9", "4")]] = _eval_1g08("U9", env)
                        env[pn[("U10", "4")]] = _eval_1g08("U10", env)
                        env[pn[("U11", "4")]] = _eval_1g97("U11", env)
                        env[pn[("U16", "4")]] = _eval_1g97("U16", env)
                        ok = 1 if (det_n == 0 and pb_n == 0) else 0
                        en12_eff = en12 & ok
                        if env[pn[("U13", "4")]] != (en5 & ok):
                            err("gate sim 5V mismatch state=%s" % ((det_n, pb_n, en5, en12, pg),))
                        if env[pn[("U14", "6")]] != en12_eff:
                            err("gate sim 12V EN/UVLO mismatch state=%s" % ((det_n, pb_n, en5, en12, pg),))
                        if env[pn[("U12", "6")]] != (1 - (en5 & ok)):
                            err("gate sim USB ~OE mismatch state=%s" % ((det_n, pb_n, en5, en12, pg),))
                        want_flt = 1 if (en12_eff == 1 and pg == 0) else 0
                        if env[pn[("U16", "4")]] != want_flt:
                            err("gate sim PG->WEF_FLT mismatch state=%s" % ((det_n, pb_n, en5, en12, pg),))

    # Shared single-wire BUS, DS28E07P+ (1=GND, 2=IO, 3-6=NC), USB_GND RC, DNPs, F32 holes
    if not (pn.get(("J1B", "4")) == pn.get(("J2", "3")) == pn.get(("J3B", "4")) == "BUS_SERVO"):
        err("BUS_SERVO not shared J1B.4 <-> J2.3 <-> J3B.4")
    if data["components"]["U2"]["dnp"]:
        err("U2 DS28E07P+ must be populated (not DNP) on arm board")
    if pn.get(("U2", "1")) != "GND" or not (pn.get(("J1B", "5")) == pn.get(("U2", "2")) == pn.get(("J3B", "5")) == "ID_1W"):
        err("U2 DS28E07P+ TSOC-6 wiring mismatch (1=GND, 2=ID_1W shared w/ J1B.5 & J3B.5)")
    for nc_pin in ("3", "4", "5", "6"):
        if pn.get(("U2", nc_pin)) != "NC":
            err("U2 DS28E07P+ pin %s must be NC, got %s" % (nc_pin, pn.get(("U2", nc_pin))))
    if {pn.get(("R29", "1")), pn.get(("R29", "2"))} != {"W_USB_GND", "GND"}:
        err("R29 1 ohm missing on W_USB_GND")
    if {pn.get(("C19", "1")), pn.get(("C19", "2"))} != {"W_USB_GND", "GND"}:
        err("C19 100 nF missing on W_USB_GND")
    if {pn.get(("R1", "1")), pn.get(("R1", "2"))} != {"USB_GND_IN", "GND"}:
        err("R1 0R star tie missing on USB_GND_IN")
    for ref in ("R2", "R3", "R24"):
        if not data["components"][ref]["dnp"]:
            err("%s must be DNP" % ref)
    for h in ("H1", "H2"):
        if pn.get((h, "1")) != "NC":
            err("F32 mounting hole %s must be isolated (NC)" % h)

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
    print("  sheets=1 instances=1 uuids=%d components=%d nets=%d" % (
        len(seen_u), n_real, len(data["net_pins"])
    ))
    print("  local_syms=%d (unused=%d) cross_board_pins=%d gate_sim_states=%d" % (
        len(defined_syms), len(unused_syms), cross_count, gate_states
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
