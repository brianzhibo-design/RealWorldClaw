"""Independent structural verifier for RWC-H1A Core Board H KiCad 10 schematic (stdlib only).

Run:
    python3 -B tools/verify_sch.py

Checks:
  1. Balanced KiCad S-expressions & valid version headers across .kicad_sch,
     .kicad_sym, .kicad_pro, and sym-lib-table.
  2. Unique UUIDs across all schematic files; unique non-empty reference designators
     across all flattened hierarchical instances.
  3. Hierarchical sheet pins match child hierarchical_labels 1:1 (name + shape),
     zero orphan sheet pins, zero unmatched hierarchical labels; every symbol in
     lib/RWC_Core_H.kicad_sym is actually used.
  4. Exact geometric flat connectivity: zero floating component pins (unless marked
     no_connect), zero no_connect on connected pins, every label / global_label
     connects >= 2 real component pins (or is on explicit allowlist), zero floating
     or unlabeled power rails (every power rail has a power_out or PWR_FLAG, every
     power_in pin lies on a recognized rail).
  5. 1:1 MCU GPIO & bus map verification parsed directly from:
       software/humanoid-a/firmware/h-core/board/board_h1a.hpp
       software/humanoid-a/firmware/h-core/board/hal_esp32.cpp
       software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md
     with zero GPIO conflicts, strapping-pin caveat report, TCA9535 (0x21) &
     TCA9546A (0x70) address & pin checks, and critical passive checks (10k DET PU,
     2.2k I2C/ID PU, 100k EN PD, 100k/22k VBAT divider, 1 ohm || 100 nF USB_GND).
  6. Gate-level DET hardware latch simulation extracted directly from the flattened
     KiCad schematic (POR, unseated, seated-unarmed, seated-armed, mid-run detach,
     bounce re-seat without MCU reset including cross-port LATCH_RST pulse,
     proper re-arm, E-STOP, MCU soft-reset SYS_ARM=0, pre-break switch open, and
     ESTOP_OK low / wire open), all 8 input states of the reset gate
     (~RST_SYS = ~POR & SYS_ARM & ESTOP_OK), and the RAIL12_OK divider levels.
     Firmware polarity (GPIO42 low = pressed, TCA9535 P1.7 = input) is compared too.
  7. Netlist, pinout, and BOM export integrity against exports/*.csv (including LF-only).
"""
import csv
import json
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from kicadlib import load_lib_symbols_from_sch, transform  # noqa: E402
from sexp import find, find_all, parse  # noqa: E402

PROJ_DIR = os.path.normpath(os.path.join(HERE, ".."))
REPO_ROOT = os.path.normpath(os.path.join(PROJ_DIR, "..", "..", "..", ".."))
ROOT_SCH = "core-board-h.kicad_sch"
PROJECT_NAME = "core-board-h"
SCH_VERSION = "20260306"
SYM_VERSION = "20251024"
DRAFT_BOM_STATUS = "DRAFT - unpriced / not merged into main BOM"

# Documented allowlist for labels allowed to connect < 2 real pins (target: empty).
LABEL_DEGREE_ALLOWLIST = set()

# A mismatch inverts the e-stop input, so it is an error. False (warning only) is for a planned polarity change.
FIRMWARE_POLARITY_STRICT = True

# Accepted names of the GPIO42 constant in board_h1a.hpp
ESTOP_CONSTS = ("ESTOP_OK", "ESTOP_SENSE", "PIN_ESTOP")

# Known single-byte-verified power rails (global by power symbol Value).
POWER_RAILS = {"+12V", "+5V", "+3V3", "GND"}

# Ports: (inst_idx, sheet_name, fw_port, pwr_ref, sig_ref, bus_name, hub_ch)
PORTS = [
    (1, "P1_Port0_Neck", 0, "J10A", "J10B", "A", 1),
    (2, "P2_Port1_RShoulder", 1, "J12A", "J12B", "B", 2),
    (3, "P3_Port2_LShoulder", 2, "J13A", "J13B", "B", 3),
    (4, "P4_Port3_Waist", 3, "J11A", "J11B", "A", 4),
]

# ESP32-S3-WROOM-1 pin number -> GPIO number (for GPIO pins).
ESP32_GPIO_TO_PIN = {
    4: "4", 5: "5", 6: "6", 7: "7", 15: "8", 16: "9", 17: "10", 18: "11",
    8: "12", 19: "13", 20: "14", 3: "15", 46: "16", 9: "17", 10: "18",
    11: "19", 12: "20", 13: "21", 14: "22", 21: "23", 47: "24", 48: "25",
    45: "26", 0: "27", 35: "28", 36: "29", 37: "30", 38: "31", 39: "32",
    40: "33", 41: "34", 42: "35", 44: "36", 43: "37", 2: "38", 1: "39",
}
STRAPPING_GPIOS = {0, 3, 45, 46}
FLASH_PSRAM_GPIOS = set(range(26, 38))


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


def _resolve_ref(sym_node, inst_path):
    props = _props_of(sym_node)
    ref = props.get("Reference", "")
    inst = find(sym_node, "instances")
    if inst:
        for pr in find_all(inst, "project"):
            if pr[1] != PROJECT_NAME:
                continue
            for p in find_all(pr, "path"):
                if p[1] == inst_path:
                    rn = find(p, "reference")
                    if rn:
                        return rn[1]
    return ref


def flatten_project(proj_dir=PROJ_DIR):
    """Parse all .kicad_sch files and return flattened hierarchical connectivity."""
    trees = {}
    lib_syms = {}
    raw_texts = {}

    def load_sch(fname):
        if fname not in trees:
            path = os.path.join(proj_dir, fname)
            txt = open(path, encoding="utf-8").read()
            raw_texts[fname] = txt
            t = parse(txt)
            trees[fname] = t
            lib_syms[fname] = load_lib_symbols_from_sch(t)
        return trees[fname]

    root_tree = load_sch(ROOT_SCH)
    root_uuid = find(root_tree, "uuid")[1]

    # Traverse hierarchy to collect all sheet instances:
    # (inst_path, label_path, fname, sheet_uuid)
    instances = []
    hier_edges = []  # (parent_path, child_path, sheet_name, child_fname, sheet_node)

    def walk(fname, inst_path, label_path):
        t = load_sch(fname)
        instances.append((inst_path, label_path, fname))
        for sh in find_all(t, "sheet"):
            su = find(sh, "uuid")[1]
            sp = _props_of(sh)
            sname = sp["Sheetname"]
            sfile = sp["Sheetfile"]
            c_inst = inst_path + "/" + su
            c_lab = (label_path.rstrip("/") + "/" + sname)
            hier_edges.append((inst_path, c_inst, sname, sfile, sh))
            walk(sfile, c_inst, c_lab)

    walk(ROOT_SCH, "/" + root_uuid, "/")

    dsu = DSU()
    # Node keys inside DSU:
    # ("pt", inst_path, (x, y))
    # ("pwr", rail_name)
    # ("glab", name)
    components = {}  # ref -> dict
    pin_dsu_node = {}  # (ref, pin_num) -> dsu key
    pin_meta = {}      # (ref, pin_num) -> dict
    no_connect_pts = defaultdict(set)
    labels_by_inst = defaultdict(list)   # inst_path -> [(name, pt)]
    glabels_all = []                     # [(name, inst_path, pt)]
    hlabels_by_inst = defaultdict(list)  # inst_path -> [(name, shape, pt)]
    power_flags = set()                  # dsu keys where PWR_FLAG sits
    power_syms = []                      # (inst_path, ref, rail, pt)

    for inst_path, label_path, fname in instances:
        t = trees[fname]
        lmap = lib_syms[fname]
        wires = []
        pts = set()
        for w in find_all(t, "wire"):
            xy = find_all(find(w, "pts"), "xy")
            a, b = _pt(xy[0][1], xy[0][2]), _pt(xy[1][1], xy[1][2])
            wires.append((a, b))
            pts.add(a)
            pts.add(b)
            dsu.union(("pt", inst_path, a), ("pt", inst_path, b))

        for nc in find_all(t, "no_connect"):
            at = find(nc, "at")
            p = _pt(at[1], at[2])
            no_connect_pts[inst_path].add(p)
            pts.add(p)

        for lb in find_all(t, "label"):
            at = find(lb, "at")
            p = _pt(at[1], at[2])
            labels_by_inst[inst_path].append((lb[1], p))
            pts.add(p)

        for gl in find_all(t, "global_label"):
            at = find(gl, "at")
            p = _pt(at[1], at[2])
            glabels_all.append((gl[1], inst_path, p))
            pts.add(p)

        for hl in find_all(t, "hierarchical_label"):
            at = find(hl, "at")
            shn = find(hl, "shape")[1]
            p = _pt(at[1], at[2])
            hlabels_by_inst[inst_path].append((hl[1], str(shn), p))
            pts.add(p)

        for sh in find_all(t, "sheet"):
            for sp in find_all(sh, "pin"):
                at = find(sp, "at")
                pts.add(_pt(at[1], at[2]))

        for sym in find_all(t, "symbol"):
            lid = find(sym, "lib_id")[1]
            ls = lmap[lid]
            at = find(sym, "at")
            sx, sy = float(at[1]), float(at[2])
            rot = int(float(at[3])) if len(at) > 3 else 0
            mn = find(sym, "mirror")
            mirror = str(mn[1]) if mn else None
            unit = int(str(find(sym, "unit")[1]))
            ref = _resolve_ref(sym, inst_path)
            props = _props_of(sym)
            in_bom = (find(sym, "in_bom") or [None, "yes"])[1] == "yes"
            on_board = (find(sym, "on_board") or [None, "yes"])[1] == "yes"
            val = props.get("Value", "")
            fp = props.get("Footprint", "")
            pv = props.get("Pin_Verified", ls.props.get("Pin_Verified", ("",))[0])
            desc = props.get("Description", ls.props.get("Description", ("",))[0])
            notes = props.get("Notes", "")
            if ls.is_power:
                for pnum, pin in ls.pins.items():
                    if pin.unit not in (0, unit):
                        continue
                    pp = _pt(*transform(pin.x, pin.y, sx, sy, rot, mirror))
                    pts.add(pp)
                    power_syms.append((inst_path, ref, val, pp))
                    if val == "PWR_FLAG":
                        power_flags.add(("pt", inst_path, pp))
                    else:
                        dsu.union(("pt", inst_path, pp), ("pwr", val))
                continue
            components.setdefault(ref, [])
            components[ref].append({
                "ref": ref, "value": val, "lib_id": lid, "sheet_path": label_path,
                "inst_path": inst_path, "fname": fname, "footprint": fp,
                "pin_verified": pv, "description": desc, "notes": notes,
                "in_bom": in_bom, "on_board": on_board,
            })
            for pnum, pin in ls.pins.items():
                if pin.unit not in (0, unit):
                    continue
                pp = _pt(*transform(pin.x, pin.y, sx, sy, rot, mirror))
                pts.add(pp)
                pin_dsu_node[(ref, pnum)] = ("pt", inst_path, pp)
                pin_meta[(ref, pnum)] = {
                    "pin_name": pin.name or pnum, "pin_type": pin.etype,
                    "pt": pp, "inst_path": inst_path, "label_path": label_path,
                }

        # Union points sitting on wire segment interiors (handles unsplit segments too)
        for a, b in wires:
            na = ("pt", inst_path, a)
            for p in pts:
                if p != a and p != b and _on_seg(p, a, b):
                    dsu.union(na, ("pt", inst_path, p))

        # Union local labels of the same name within this sheet instance
        by_name = defaultdict(list)
        for name, p in labels_by_inst[inst_path]:
            by_name[name].append(p)
        for name, plist in by_name.items():
            for p in plist[1:]:
                dsu.union(("pt", inst_path, plist[0]), ("pt", inst_path, p))

    # Union global labels across all sheets
    for name, inst_path, p in glabels_all:
        dsu.union(("glab", name), ("pt", inst_path, p))

    # Union hierarchical sheet pins to child hierarchical labels
    for p_inst, c_inst, _, _, sh in hier_edges:
        child_hl = defaultdict(list)
        for name, shape, p in hlabels_by_inst[c_inst]:
            child_hl[name].append((shape, p))
        for sp in find_all(sh, "pin"):
            pname = sp[1]
            at = find(sp, "at")
            pp = _pt(at[1], at[2])
            if pname in child_hl:
                for _, cp in child_hl[pname]:
                    dsu.union(("pt", p_inst, pp), ("pt", c_inst, cp))

    # Assign deterministic readable net names
    root_names = {}
    for _, _, val, _ in power_syms:
        if val != "PWR_FLAG":
            root_names[dsu.find(("pwr", val))] = val
    for name, _, _ in glabels_all:
        r = dsu.find(("glab", name))
        root_names.setdefault(r, name)
    for inst_path, label_path, _ in instances:
        for name, p in sorted(labels_by_inst[inst_path]):
            r = dsu.find(("pt", inst_path, p))
            cand = name if label_path == "/" else "%s/%s" % (label_path.rstrip("/"), name)
            if r not in root_names or (len(cand) < len(root_names[r]) and root_names[r] not in POWER_RAILS):
                root_names[r] = cand

    root_pins = defaultdict(set)
    for rp, key in pin_dsu_node.items():
        root_pins[dsu.find(key)].add(rp)

    net_pins = {}
    pin_net = {}
    un_idx = 0
    for r in sorted(root_pins, key=lambda k: sorted(root_pins[k])):
        pins = sorted(root_pins[r], key=lambda x: (_ref_sort_key(x[0]), len(x[1]), x[1]))
        if len(pins) == 1:
            pm = pin_meta[pins[0]]
            if pm["pt"] in no_connect_pts[pm["inst_path"]] and r not in root_names:
                net_name = "NC"
                pin_net[pins[0]] = net_name
                continue
        if r in root_names:
            net_name = root_names[r]
        else:
            un_idx += 1
            first = pins[0]
            net_name = "Net-(%s-Pad%s)" % (first[0], first[1])
        # Disambiguate rare duplicate net name
        if net_name in net_pins:
            i = 2
            while "%s__%d" % (net_name, i) in net_pins:
                i += 1
            net_name = "%s__%d" % (net_name, i)
        net_pins[net_name] = pins
        for rp in pins:
            pin_net[rp] = net_name

    # Recompute exact net name per power flag & per label
    flag_nets = set()
    for fk in power_flags:
        r = dsu.find(fk)
        if r in root_names:
            flag_nets.add(root_names[r])

    return {
        "trees": trees,
        "raw_texts": raw_texts,
        "lib_syms": lib_syms,
        "instances": instances,
        "hier_edges": hier_edges,
        "components": components,
        "pin_meta": pin_meta,
        "pin_net": pin_net,
        "net_pins": net_pins,
        "no_connect_pts": no_connect_pts,
        "labels_by_inst": labels_by_inst,
        "glabels_all": glabels_all,
        "hlabels_by_inst": hlabels_by_inst,
        "power_syms": power_syms,
        "flag_nets": flag_nets,
        "dsu": dsu,
        "root_pins": root_pins,
        "root_names": root_names,
    }


def _ref_sort_key(ref):
    m = re.match(r"^([A-Za-z_#]+)(\d+)(.*)$", ref)
    if m:
        return (m.group(1), int(m.group(2)), m.group(3))
    return (ref, 0, "")


def build_export_tables(data):
    """Build deterministic rows for pinout.csv, netlist-draft.csv, bom-draft.csv."""
    comps = {ref: lst[0] for ref, lst in data["components"].items() if lst}
    pin_rows = []
    for ref, pnum in sorted(data["pin_meta"], key=lambda x: (_ref_sort_key(x[0]), len(x[1]), x[1])):
        c = comps[ref]
        pm = data["pin_meta"][(ref, pnum)]
        pin_rows.append([
            ref, c["value"], c["lib_id"], c["sheet_path"], pnum,
            pm["pin_name"], pm["pin_type"], data["pin_net"].get((ref, pnum), "UNCONNECTED"),
            c["pin_verified"], c["footprint"],
        ])

    net_rows = []
    for net in sorted(data["net_pins"]):
        pins = data["net_pins"][net]
        net_rows.append([net, str(len(pins)), " ".join("%s.%s" % (r, p) for r, p in pins)])

    groups = defaultdict(list)
    for ref, c in comps.items():
        if not c["in_bom"]:
            continue
        k = (c["value"], c["lib_id"], c["footprint"], c["pin_verified"], c["description"], c["notes"])
        groups[k].append(ref)
    bom_rows = []
    for k in sorted(groups):
        refs = sorted(groups[k], key=_ref_sort_key)
        val, lid, fp, pv, desc, notes = k
        bom_rows.append([
            DRAFT_BOM_STATUS, str(len(refs)), " ".join(refs),
            val, lid, fp, pv, desc, notes,
        ])
    return pin_rows, net_rows, bom_rows


def _read_csv_lf(path):
    raw = open(path, "rb").read()
    if b"\r" in raw:
        raise AssertionError("CR/CRLF line ending found in %s" % path)
    rows = list(csv.reader(raw.decode("utf-8").splitlines()))
    return rows[0], rows[1:]


def _parse_board_h1a():
    path = os.path.join(REPO_ROOT, "software", "humanoid-a", "firmware", "h-core", "board", "board_h1a.hpp")
    txt = open(path, encoding="utf-8").read()
    ints = {}
    for m in re.finditer(r"\b([A-Z0-9_]+)\s*=\s*(0x[0-9A-Fa-f]+|\d+)", txt):
        ints[m.group(1)] = int(m.group(2), 0)
    arrs = {}
    for m in re.finditer(r"\b([A-Z0-9_]+)\[4\]\s*=\s*\{([^}]+)\}", txt):
        items = [x.strip() for x in m.group(2).split(",")]
        if all(re.match(r"^(0x[0-9A-Fa-f]+|\d+)$", it) for it in items):
            arrs[m.group(1)] = [int(it, 0) for it in items]
    return ints, arrs


def _eval_latch_gate_level(data, port_idx):
    """Extract & simulate the actual gate-level DET latch netlist for port_idx (1..4)."""
    dsu = data["dsu"]
    net_of = lambda ref, pin: data["pin_net"][(ref, str(pin))]  # noqa: E731
    p = lambda base: "%s%d%02d" % (base[0], port_idx, int(base[1:]))  # noqa: E731

    # Nets of interest
    n_por = net_of("U8", 2)
    n_arm = net_of("U1", 25)          # GPIO48 SYS_ARM
    n_estop = net_of("U1", 35)        # GPIO42 ESTOP_OK (1 = released)
    n_det = net_of(p("U51"), 6)       # DET_FILT / DET_N
    n_pb = net_of(p("U13"), 6)        # PB_FILT
    n_lrst = net_of("U1", 38)         # GPIO2 LATCH_RST
    n_en5_mcu = net_of(p("U03"), 1)
    n_en12_mcu = net_of(p("U04"), 1)
    n_armed = net_of(p("U53"), 5)
    n_en5_eff = net_of(p("U01"), 4)
    n_en12_eff = net_of(p("U02"), 6)
    n_ef12_pg = net_of(p("U02"), 13)
    n_ef12_flt = net_of(p("U14"), 4)
    n_ef12_qgate = net_of(p("Q02"), 1)
    n_usb_oe = net_of(p("U07"), 6)
    n_trip = net_of(p("Q01"), 1)      # after R13; check gate via U54.4 too
    n_trip_src = net_of(p("U54"), 4)
    n_flt = net_of(p("Q01"), 3)
    # Confirm R13 joins n_trip_src to n_trip, and U14/R25/Q02 gate TPS25982 PG into ~{FLT}
    assert {net_of(p("R13"), 1), net_of(p("R13"), 2)} == {n_trip_src, n_trip}
    assert {net_of(p("R25"), 1), net_of(p("R25"), 2)} == {n_ef12_flt, n_ef12_qgate}
    assert net_of(p("Q02"), 3) == n_flt and net_of(p("Q02"), 2) == "GND"
    assert dsu is not None

    gates_08 = [
        (net_of("U9", 1), net_of("U9", 2), net_of("U9", 4)),
        (net_of(p("U54"), 1), net_of(p("U54"), 2), net_of(p("U54"), 4)),
        (net_of(p("U03"), 1), net_of(p("U03"), 2), net_of(p("U03"), 4)),
        (net_of(p("U04"), 1), net_of(p("U04"), 2), net_of(p("U04"), 4)),
    ]
    # 74LVC1G97: Y = (~IN2 & IN1) | (IN2 & IN0), where IN0=pin3, IN1=pin1, IN2=pin6, Y=pin4
    gates_97 = [
        (net_of("U10", 3), net_of("U10", 1), net_of("U10", 6), net_of("U10", 4)),
        (net_of(p("U13"), 3), net_of(p("U13"), 1), net_of(p("U13"), 6), net_of(p("U13"), 4)),
        (net_of(p("U51"), 3), net_of(p("U51"), 1), net_of(p("U51"), 6), net_of(p("U51"), 4)),
        (net_of(p("U52"), 3), net_of(p("U52"), 1), net_of(p("U52"), 6), net_of(p("U52"), 4)),
        (net_of(p("U06"), 3), net_of(p("U06"), 1), net_of(p("U06"), 6), net_of(p("U06"), 4)),
        (net_of(p("U14"), 3), net_of(p("U14"), 1), net_of(p("U14"), 6), net_of(p("U14"), 4)),
    ]
    ff = {
        "C": net_of(p("U53"), 1),
        "D": net_of(p("U53"), 2),
        "QN": net_of(p("U53"), 3),
        "Q": net_of(p("U53"), 5),
        "CLRN": net_of(p("U53"), 6),
        "PREN": net_of(p("U53"), 7),
    }

    state = {"q": 1, "prev_clk": 0}  # Start q=1 intentionally to prove POR forces it to 0!

    def step(por_n, arm, estop_ok, det_n, pb_n, lrst, en5, en12, ef12_pg=None):
        vals = {
            "GND": 0, "+3V3": 1, "+5V": 1, "+12V": 1,
            n_por: por_n, n_arm: arm, n_estop: estop_ok, n_det: det_n,
            n_pb: pb_n, n_lrst: lrst, n_en5_mcu: en5, n_en12_mcu: en12,
        }
        vals[ff["Q"]] = state["q"]
        vals[ff["QN"]] = 1 - state["q"]
        for _ in range(16):
            changed = False
            for a, b, y in gates_08:
                if a in vals and b in vals:
                    nv = vals[a] & vals[b]
                    if vals.get(y) != nv:
                        vals[y] = nv
                        changed = True
            # TPS25982 PG tracks EN_12V_EFF when healthy (PG=0 while EN_12V_EFF=0, PG=1 when enabled & OK)
            if n_en12_eff in vals:
                pg_val = vals[n_en12_eff] if ef12_pg is None else ef12_pg
                if vals.get(n_ef12_pg) != pg_val:
                    vals[n_ef12_pg] = pg_val
                    changed = True
            for i0, i1, i2, y in gates_97:
                if i0 in vals and i1 in vals and i2 in vals:
                    nv = vals[i0] if vals[i2] else vals[i1]
                    if vals.get(y) != nv:
                        vals[y] = nv
                        changed = True
            if ff["CLRN"] in vals and ff["PREN"] in vals and ff["C"] in vals and ff["D"] in vals:
                clrn, pren, clk, d = vals[ff["CLRN"]], vals[ff["PREN"]], vals[ff["C"]], vals[ff["D"]]
                assert not (clrn == 0 and pren == 0), "forbidden ~CLR=~PRE=0"
                nq = state["q"]
                if clrn == 0:
                    nq = 0
                elif pren == 0:
                    nq = 1
                elif state["prev_clk"] == 0 and clk == 1:
                    nq = d
                if nq != state["q"]:
                    state["q"] = nq
                    vals[ff["Q"]] = nq
                    vals[ff["QN"]] = 1 - nq
                    changed = True
            if not changed:
                break
        state["prev_clk"] = vals[ff["C"]]
        # Q01 (LATCH_TRIP) and Q02 (EF12_FLT = EN_12V_EFF & ~PG) wired-OR pull n_flt LOW
        flt_n = 0 if (vals[n_trip_src] or vals[n_ef12_flt]) else 1
        vals[n_flt] = flt_n
        return {
            "armed": vals[n_armed], "en5": vals[n_en5_eff], "en12": vals[n_en12_eff],
            "usb_oe_n": vals[n_usb_oe], "trip": vals[n_trip_src], "flt_n": flt_n,
        }

    # (name, sequence of (por_n, arm, estop_ok, det_n, pb_n, lrst, en5, en12), expected final dict)
    scenarios = [
        ("1_POR_seated_with_glitch", [(0, 0, 1, 0, 0, 1, 1, 1), (0, 0, 1, 0, 0, 0, 0, 0)],
         {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 0, "flt_n": 1}),
        ("2_unseated_arm_attempt", [(1, 1, 1, 1, 0, 0, 0, 0), (1, 1, 1, 1, 0, 1, 0, 0), (1, 1, 1, 1, 0, 0, 1, 1)],
         {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 1, "flt_n": 0}),
        ("3_seated_unarmed", [(1, 1, 1, 0, 0, 0, 0, 0), (1, 1, 1, 0, 0, 0, 1, 1)],
         {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 1, "flt_n": 0}),
        ("4_seated_armed_power5_then_12", [
            (1, 1, 1, 0, 0, 0, 0, 0),
            (1, 1, 1, 0, 0, 1, 0, 0),
            (1, 1, 1, 0, 0, 0, 0, 0),
            (1, 1, 1, 0, 0, 0, 1, 0),
            (1, 1, 1, 0, 0, 0, 1, 1),
        ], {"armed": 1, "en5": 1, "en12": 1, "usb_oe_n": 0, "trip": 0, "flt_n": 1}),
        ("5_mid_run_detach", [(1, 1, 1, 1, 0, 0, 1, 1)],
         {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 1, "flt_n": 0}),
        ("6a_bounce_reseat_no_reset", [(1, 1, 1, 0, 0, 0, 1, 1)],
         {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 1, "flt_n": 0}),
        ("6b_bounce_crossport_pulse_blocked", [(1, 1, 1, 0, 0, 1, 1, 1), (1, 1, 1, 0, 0, 0, 1, 1)],
         {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 1, "flt_n": 0}),
        ("7_recover_drop_en5_then_rearm", [
            (1, 1, 1, 0, 0, 0, 0, 0),
            (1, 1, 1, 0, 0, 1, 0, 0),
            (1, 1, 1, 0, 0, 0, 1, 1),
        ], {"armed": 1, "en5": 1, "en12": 1, "usb_oe_n": 0, "trip": 0, "flt_n": 1}),
        ("8_estop_cuts_and_stays_latched", [
            (1, 1, 0, 0, 0, 0, 1, 1),
            (1, 1, 1, 0, 0, 0, 1, 1),
        ], {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 1, "flt_n": 0}),
        ("9_mcu_soft_reset_sys_arm_low", [
            (1, 1, 1, 0, 0, 0, 0, 0),
            (1, 1, 1, 0, 0, 1, 0, 0),
            (1, 1, 1, 0, 0, 0, 1, 1),
            (1, 0, 1, 0, 0, 0, 1, 1),
            (1, 1, 1, 0, 0, 0, 1, 1),
        ], {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 1, "flt_n": 0}),
        ("10_prebreak_release_open", [
            (1, 1, 1, 0, 0, 0, 0, 0),
            (1, 1, 1, 0, 0, 1, 0, 0),
            (1, 1, 1, 0, 0, 0, 1, 1),
            (1, 1, 1, 0, 1, 0, 1, 1),
            (1, 1, 1, 0, 0, 0, 1, 1),
        ], {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 1, "flt_n": 0}),
        ("11_power5_pg_low_no_false_trip", [
            (1, 1, 1, 0, 0, 0, 0, 0, 0),
            (1, 1, 1, 0, 0, 1, 0, 0, 0),
            (1, 1, 1, 0, 0, 0, 1, 0, 0),  # Power5: EN_12V=0 so TPS25982 PG=0 must NOT trip ~FLT
        ], {"armed": 1, "en5": 1, "en12": 0, "usb_oe_n": 0, "trip": 0, "flt_n": 1}),
        ("12_12v_efuse_pg_fault_trips_flt", [
            (1, 1, 1, 0, 0, 0, 1, 1, 1),
            (1, 1, 1, 0, 0, 0, 1, 1, 0),  # 12 V OC/OVLO trips PG=0 while EN_12V_EFF=1 -> ~FLT=0
        ], {"armed": 1, "en5": 1, "en12": 1, "usb_oe_n": 0, "trip": 0, "flt_n": 0}),
        ("13_estop_ok_low_or_wire_open_never_arms", [
            (1, 1, 0, 0, 0, 0, 0, 0),
            (1, 1, 0, 0, 0, 1, 0, 0),
            (1, 1, 0, 0, 0, 0, 1, 1),
        ], {"armed": 0, "en5": 0, "en12": 0, "usb_oe_n": 1, "trip": 1, "flt_n": 0}),
        ("14_release_needs_new_arm_sequence", [
            (1, 1, 1, 0, 0, 0, 1, 1),
            (1, 1, 1, 0, 0, 0, 0, 0),
            (1, 1, 1, 0, 0, 1, 0, 0),
            (1, 1, 1, 0, 0, 0, 1, 1),
        ], {"armed": 1, "en5": 1, "en12": 1, "usb_oe_n": 0, "trip": 0, "flt_n": 1}),
    ]
    for name, seq, want in scenarios:
        got = None
        for vec in seq:
            got = step(*vec)
        if got != want:
            raise AssertionError("port P%d scenario %s: got %s want %s" % (port_idx, name, got, want))
    return len(scenarios)


def _check_reset_gate(data):
    """Evaluate U9 / U10 from the netlist for all 8 input states: ~RST_SYS = ~POR & SYS_ARM & ESTOP_OK."""
    net = data["pin_net"]
    msgs = []
    for por_n in (0, 1):
        for arm in (0, 1):
            for ok in (0, 1):
                vals = {"GND": 0, "+3V3": 1, net[("U8", "2")]: por_n, net[("U1", "25")]: arm, net[("U1", "35")]: ok}
                vals[net[("U9", "4")]] = vals[net[("U9", "1")]] & vals[net[("U9", "2")]]
                got = vals[net[("U10", "3" if vals[net[("U10", "6")]] else "1")]]
                if got != (por_n & arm & ok):
                    msgs.append("~RST_SYS = %d for ~POR=%d SYS_ARM=%d ESTOP_OK=%d" % (got, por_n, arm, ok))
    return msgs


def _check_firmware_polarity(b_ints):
    """Firmware must read GPIO42 low as pressed and keep TCA9535 P1.7 (RAIL12_OK) as an input."""
    msgs = []
    if not b_ints.get("EXP_CFG1_VAL", 0) & 0x80:
        msgs.append("board_h1a.hpp EXP_CFG1_VAL bit 7 must be 1 (P1.7 RAIL12_OK is an input)")
    path = os.path.join(REPO_ROOT, "software", "humanoid-a", "firmware", "h-core", "board", "hal_esp32.cpp")
    txt = open(path, encoding="utf-8").read()
    if not re.search(r"gpio_get_level\(G\(board::(?:%s)\)\)\s*==\s*0" % "|".join(ESTOP_CONSTS), txt):
        msgs.append("hal_esp32.cpp must read GPIO42 == 0 as pressed (ESTOP_OK high = released)")
    return msgs


def verify():
    errors = []
    warnings = []

    def err(msg):
        errors.append(msg)

    def warn(msg):
        warnings.append(msg)

    # 1. Parse project, sym-lib-table, symbol lib, schematics
    pro_path = os.path.join(PROJ_DIR, PROJECT_NAME + ".kicad_pro")
    pro = json.load(open(pro_path, encoding="utf-8"))
    if pro.get("meta", {}).get("filename") != PROJECT_NAME + ".kicad_pro" or pro.get("meta", {}).get("version") != 1:
        err("invalid .kicad_pro metadata")

    slt = parse(open(os.path.join(PROJ_DIR, "sym-lib-table"), encoding="utf-8").read())
    if slt[0] != "sym_lib_table" or str(find(slt, "version")[1]) != "7":
        err("invalid sym-lib-table header/version")

    fpt_path = os.path.join(PROJ_DIR, "fp-lib-table")
    if not os.path.isfile(fpt_path):
        err("missing fp-lib-table")
    else:
        fpt = parse(open(fpt_path, encoding="utf-8").read())
        if fpt[0] != "fp_lib_table" or str(find(fpt, "version")[1]) != "7":
            err("invalid fp-lib-table header/version")
    fp_mod = os.path.join(PROJ_DIR, "lib", "RWC_Core_H.pretty", "Texas_RGE0024_TPS25982_VQFN-24-2EP_4x4mm.kicad_mod")
    if not os.path.isfile(fp_mod):
        err("missing project-local 2-EP footprint %s" % fp_mod)

    symlib = parse(open(os.path.join(PROJ_DIR, "lib", "RWC_Core_H.kicad_sym"), encoding="utf-8").read())
    if symlib[0] != "kicad_symbol_lib" or str(find(symlib, "version")[1]) != SYM_VERSION:
        err("invalid RWC_Core_H.kicad_sym header/version")
    local_sym_names = {s[1] for s in find_all(symlib, "symbol")}

    data = flatten_project(PROJ_DIR)

    # Check schematic versions & unique UUIDs across all schematic files
    uuids = {}
    used_local_syms = set()
    for fname, tree in sorted(data["trees"].items()):
        if tree[0] != "kicad_sch":
            err("%s: root is not kicad_sch" % fname)
        ver = str((find(tree, "version") or [None, ""])[1])
        if ver != SCH_VERSION:
            err("%s: version %s != %s" % (fname, ver, SCH_VERSION))
        gv = str((find(tree, "generator_version") or [None, ""])[1])
        if gv != "10.0":
            err("%s: generator_version %s != 10.0" % (fname, gv))

        def walk_uuids(node):
            if isinstance(node, list) and node:
                if node[0] == "uuid" and len(node) == 2:
                    u = str(node[1])
                    if u in uuids:
                        err("duplicate UUID %s in %s and %s" % (u, uuids[u], fname))
                    uuids[u] = fname
                elif node[0] == "lib_id" and len(node) == 2:
                    lid = str(node[1])
                    if lid.startswith("RWC_Core_H:"):
                        used_local_syms.add(lid.split(":", 1)[1])
                for c in node:
                    walk_uuids(c)

        walk_uuids(tree)

    unused_local = sorted(local_sym_names - used_local_syms)
    if unused_local:
        err("unused symbols in lib/RWC_Core_H.kicad_sym: %s" % unused_local)
    missing_local = sorted(used_local_syms - local_sym_names)
    if missing_local:
        err("missing symbols in lib/RWC_Core_H.kicad_sym: %s" % missing_local)

    # 2. Unique non-empty refs across flattened instances
    for ref, lst in sorted(data["components"].items()):
        if not ref or "?" in ref:
            err("invalid/unannotated refdes: %r (%s)" % (ref, lst[0]["sheet_path"]))
        if len(lst) > 1:
            err("duplicate refdes %s across %s" % (ref, [x["sheet_path"] for x in lst]))

    # 3. Hierarchical sheet pin <-> child hierarchical_label 1:1 match
    for p_inst, c_inst, sname, sfile, sh in data["hier_edges"]:
        sp_map = {}
        for sp in find_all(sh, "pin"):
            sp_map[sp[1]] = str(sp[2])
        hl_map = {}
        for name, shape, _ in data["hlabels_by_inst"][c_inst]:
            if name in hl_map and hl_map[name] != shape:
                err("%s: conflicting hierarchical_label shapes for %s" % (sfile, name))
            hl_map[name] = shape
        for pname, pshape in sorted(sp_map.items()):
            if pname not in hl_map:
                err("orphan sheet pin %s.%s (missing in %s)" % (sname, pname, sfile))
            elif hl_map[pname] != pshape:
                err("sheet pin shape mismatch %s.%s: sheet=%s child=%s" % (sname, pname, pshape, hl_map[pname]))
        for hname in sorted(set(hl_map) - set(sp_map)):
            err("unmatched hierarchical_label %s in %s (not on sheet %s)" % (hname, sfile, sname))

    # Verify exactly 4 port instances P1..P4 and 4 nested det_latch instances
    port_edges = [e for e in data["hier_edges"] if e[3] == "port_channel.kicad_sch"]
    latch_edges = [e for e in data["hier_edges"] if e[3] == "det_latch.kicad_sch"]
    if len(port_edges) != 4:
        err("expected 4 port_channel instances, got %d" % len(port_edges))
    if len(latch_edges) != 4:
        err("expected 4 det_latch instances, got %d" % len(latch_edges))

    # 4. Connectivity: no floating pins, valid no_connect, label degree >= 2, power rails
    dsu = data["dsu"]
    root_pins = data["root_pins"]
    for (ref, pnum), pm in sorted(data["pin_meta"].items()):
        net = data["pin_net"].get((ref, pnum))
        is_nc = pm["pt"] in data["no_connect_pts"][pm["inst_path"]]
        if is_nc and net != "NC":
            err("no_connect on connected pin %s.%s (net=%s)" % (ref, pnum, net))
        if not is_nc and (net is None or len(data["net_pins"].get(net, [])) < 2):
            if pm["pin_type"] not in ("no_connect",):
                err("floating/single-pin net on %s.%s (%s, type=%s, net=%s)" % (
                    ref, pnum, pm["pin_name"], pm["pin_type"], net
                ))

    for inst_path, label_path, _ in data["instances"]:
        seen_names = {}
        for name, pt in data["labels_by_inst"][inst_path]:
            r = dsu.find(("pt", inst_path, pt))
            seen_names[name] = r
        for name, r in sorted(seen_names.items()):
            deg = len(root_pins.get(r, set()))
            if deg < 2 and name not in LABEL_DEGREE_ALLOWLIST:
                err("label %s in %s connects only %d pin(s)" % (name, label_path, deg))

    for name, inst_path, pt in data["glabels_all"]:
        r = dsu.find(("pt", inst_path, pt))
        deg = len(root_pins.get(r, set()))
        if deg < 2 and name not in LABEL_DEGREE_ALLOWLIST:
            err("global_label %s connects only %d pin(s)" % (name, deg))

    # Power rails: every rail in POWER_RAILS must have PWR_FLAG or a power_out pin;
    # every power_in pin must sit on a net containing a power symbol or power_out pin.
    for rail in sorted(POWER_RAILS):
        pins = data["net_pins"].get(rail, [])
        if not pins:
            err("power rail %s has 0 pins" % rail)
        has_drv = (rail in data["flag_nets"]) or any(data["pin_meta"][rp]["pin_type"] == "power_out" for rp in pins)
        if not has_drv:
            err("power rail %s has no power_out driver or PWR_FLAG" % rail)
    for (ref, pnum), pm in sorted(data["pin_meta"].items()):
        if pm["pin_type"] == "power_in":
            net = data["pin_net"].get((ref, pnum))
            if net not in POWER_RAILS:
                err("power_in pin %s.%s (%s) not on labeled power rail (net=%s)" % (ref, pnum, pm["pin_name"], net))

    # Ensure no two distinct power rails got shorted together!
    rail_roots = {r: dsu.find(("pwr", r)) for r in POWER_RAILS}
    by_rr = defaultdict(list)
    for r, rt in rail_roots.items():
        by_rr[rt].append(r)
    for rt, rlist in by_rr.items():
        if len(rlist) > 1:
            err("SHORT between power rails: %s" % rlist)

    # 5. MCU GPIO & bus map vs board_h1a.hpp / hal_esp32.cpp / PR-001 11.1.1
    b_ints, b_arrs = _parse_board_h1a()
    estop_const = next((c for c in ESTOP_CONSTS if c in b_ints), None)
    if estop_const is None:
        err("board_h1a.hpp has no e-stop pin constant (one of %s)" % ", ".join(ESTOP_CONSTS))
    expected_gpios = {
        b_ints["BUS_A_TX"]: "BUS_A_TX",
        b_ints["BUS_A_RX"]: "BUS_A_RX",
        b_ints["BUS_A_DIR"]: "BUS_A_DIR",
        b_ints["BUS_B_TX"]: "BUS_B_TX",
        b_ints["BUS_B_RX"]: "BUS_B_RX",
        b_ints["BUS_B_DIR"]: "BUS_B_DIR",
        b_ints["I2C_SDA"]: "I2C_SDA",
        b_ints["I2C_SCL"]: "I2C_SCL",
        b_ints.get(estop_const, 42): "ESTOP_OK",
        b_ints["CONFIRM_BTN"]: "~{CONFIRM}",
        b_ints["VBAT_ADC"]: "VBAT_ADC",
        19: "USB_DN",
        20: "USB_DP",
        43: "U0TXD",
        44: "U0RXD",
        0: "IO0_BOOT",
    }
    for key, net in (("PIN_LATCH_RST", "LATCH_RST"), ("PIN_SYS_ARM", "SYS_ARM")):
        if key not in b_ints:
            err("board_h1a.hpp missing required latch pin constant: %s" % key)
        else:
            expected_gpios[b_ints[key]] = net
    for i in range(4):
        expected_gpios[b_arrs["SEL"][i]] = "SEL_P%d" % (i + 1)
        expected_gpios[b_arrs["ID_PIN"][i]] = "ID_P%d" % (i + 1)
        expected_gpios[b_arrs["DET_PIN"][i]] = "DET_P%d" % (i + 1)

    # Check zero duplicate GPIO numbers among board_h1a.hpp signals
    seen_sigs = {}
    for g, net in sorted(expected_gpios.items()):
        if g in seen_sigs:
            err("GPIO conflict on GPIO%d: %s vs %s" % (g, seen_sigs[g], net))
        seen_sigs[g] = net
        pin = ESP32_GPIO_TO_PIN[g]
        got = data["pin_net"].get(("U1", pin))
        if got != net:
            err("MCU U1.%s (GPIO%d): expected net %s, got %s" % (pin, g, net, got))

    # Unused strapping & flash/PSRAM pins must be NC
    for g, pin in sorted(ESP32_GPIO_TO_PIN.items()):
        if g in expected_gpios:
            continue
        got = data["pin_net"].get(("U1", pin))
        if got != "NC":
            err("unused MCU U1.%s (GPIO%d) is not NC (net=%s)" % (pin, g, got))
        if g in FLASH_PSRAM_GPIOS and got != "NC":
            err("flash/PSRAM reserved GPIO%d is connected!" % g)

    # Cross-check PR-001 11.1.1 & hal_esp32.cpp key invariants
    pr_path = os.path.join(REPO_ROOT, "software", "humanoid-a", "docs", "RWC-H1A-PR-001_接口与通信协议.md")
    pr_txt = open(pr_path, encoding="utf-8").read()
    for token in ("19 / 20", "43 / 44", "17 / 18 / 16", "4 / 5 / 6", "15、13、14、7",
                  "8 / 9", "10、11、12、21", "38、39、40、41", "PIN_LATCH_RST", "PIN_SYS_ARM",
                  "GPIO_FLOATING", "100 kΩ / 22 kΩ"):
        if token not in pr_txt:
            err("PR-001 missing expected pin-table token: %s" % token)

    hal_path = os.path.join(REPO_ROOT, "software", "humanoid-a", "firmware", "h-core", "board", "hal_esp32.cpp")
    hal_txt = open(hal_path, encoding="utf-8").read()
    if "in_pin(board::DET_PIN[p], false)" not in hal_txt:
        err("hal_esp32.cpp DET_PIN pull mode changed from GPIO_FLOATING")
    for tok in ("out_pin(board::PIN_SYS_ARM, 0)", "out_pin(board::PIN_LATCH_RST, 0)",
                "HalEsp32::set_sys_arm", "HalEsp32::pulse_latch_rst"):
        if tok not in hal_txt:
            err("hal_esp32.cpp missing required DET latch drive token: %s" % tok)
    for g in sorted(STRAPPING_GPIOS):
        pin = ESP32_GPIO_TO_PIN[g]
        warn("STRAPPING PIN GPIO%d (U1.%s): net=%s (verify boot-strap level before power-on)" % (
            g, pin, data["pin_net"].get(("U1", pin))
        ))

    # TCA9535 address 0x21 (A0=+3V3, A1=GND, A2=GND) and TCA9546A address 0x70 (A0=A1=A2=GND)
    if (data["pin_net"][("U6", "21")], data["pin_net"][("U6", "2")], data["pin_net"][("U6", "3")]) != ("+3V3", "GND", "GND"):
        err("U6 TCA9535 address strap != 0x21")
    if (data["pin_net"][("U7", "1")], data["pin_net"][("U7", "2")], data["pin_net"][("U7", "13")]) != ("GND", "GND", "GND"):
        err("U7 TCA9546A address strap != 0x70")

    # Ensure signal/analog pins are NEVER accidentally shorted to power/GND rails
    no_rail_pins = [
        ("J5", "A5"), ("J5", "B5"), ("J5", "A6"), ("J5", "B6"), ("J5", "A7"), ("J5", "B7"),
        ("J5", "A4"), ("J4", "1"), ("J4", "2"), ("J4", "3"),
        ("U4", "1"), ("U4", "2"), ("U4", "3"), ("U4", "4"), ("U4", "6"), ("U4", "7"),
        ("U4", "8"), ("U4", "9"), ("U4", "13"), ("U4", "14"), ("U4", "17"), ("U4", "19"),
        ("U4", "21"), ("U4", "22"), ("U4", "26"), ("U4", "27"), ("U4", "28"), ("U4", "30"),
        ("U4", "31"), ("U4", "32"), ("U4", "33"), ("U4", "34"), ("U4", "35"),
        ("U5", "1"), ("U5", "3"), ("U5", "4"), ("U5", "5"), ("U5", "6"),
        ("J7", "1"), ("J7", "2"), ("J8", "1"), ("J8", "4"), ("J8", "5"), ("J8", "6"),
        ("F1", "1"), ("F2", "1"), ("L1", "1"), ("U2", "5"), ("U6", "1"),
        ("U6", "20"), ("U10", "3"), ("U10", "6"),
    ]
    for k in (1, 2, 3, 4):
        no_rail_pins += [
            ("U%d01" % k, "4"), ("U%d01" % k, "5"), ("U%d01" % k, "6"), ("U%d01" % k, "8"),
            ("U%d02" % k, "6"), ("U%d02" % k, "7"), ("U%d02" % k, "8"), ("U%d02" % k, "9"),
            ("U%d02" % k, "13"), ("U%d02" % k, "15"), ("U%d02" % k, "17"),
            ("U%d07" % k, "1"), ("U%d07" % k, "2"), ("U%d07" % k, "6"), ("U%d07" % k, "7"), ("U%d07" % k, "8"),
            ("U%d11" % k, "1"), ("U%d11" % k, "2"), ("U%d11" % k, "4"),
            ("U%d12" % k, "1"), ("U%d12" % k, "2"), ("U%d12" % k, "4"),
        ]
    for rp in no_rail_pins:
        if data["pin_net"].get(rp) in POWER_RAILS:
            err("signal/analog pin %s.%s unexpectedly shorted to power rail %s" % (rp[0], rp[1], data["pin_net"][rp]))
    # Verify USB2514B-AEZC power/ground/strap pins (DS00001692C)
    for pin in ("5", "10", "15", "23", "29", "36"):
        if data["pin_net"].get(("U4", pin)) != "+3V3":
            err("U4.%s must be +3V3, got %s" % (pin, data["pin_net"].get(("U4", pin))))
    for pin in ("11", "24", "25", "37"):
        if data["pin_net"].get(("U4", pin)) != "GND":
            err("U4.%s must be GND, got %s" % (pin, data["pin_net"].get(("U4", pin))))
    # Exact key signal-net pin sets (catches any stray short or missing tap)
    exact_nets = {
        "HUB_UP_DP": {("U4", "31"), ("U5", "4")},
        "HUB_UP_DN": {("U4", "30"), ("U5", "6")},
        "HUB_RBIAS": {("U4", "35"), ("R10", "1")},
        "HUB_RST_N": {("U4", "26"), ("R9", "2"), ("C9", "1")},
        "HUB_LPWR": {("U4", "28"), ("R11", "2")},
        "HUB_NREM1": {("U4", "22"), ("R12", "1")},
        "HUB_OCS_N": {("U4", "13"), ("U4", "17"), ("U4", "19"), ("U4", "21"), ("R39", "2")},
        "HUB_CRFILT": {("U4", "14"), ("C10", "1")},
        "HUB_PLLFILT": {("U4", "34"), ("C11", "1")},
        "USB_CC1": {("J5", "A5"), ("R3", "1")},
        "USB_CC2": {("J5", "B5"), ("R4", "1")},
        "ESTOP_OK_IN": {("J7", "1"), ("D3", "1"), ("R13", "1")},
        "ESTOP_OK": {("R13", "2"), ("R14", "1"), ("C14", "1"), ("U1", "35"), ("U10", "6")},
        "RST_A": {("U9", "4"), ("U10", "3")},
        "RAIL12_OK": {("U6", "20"), ("R38", "1"), ("R40", "2"), ("C31", "1"), ("TP6", "1")},
        "VBAT_IN": {("J7", "2"), ("R15", "1")},
        "LED_R_K": {("J8", "4"), ("R19", "1")},
        "LED_G_K": {("J8", "5"), ("R22", "1")},
        "LED_B_K": {("J8", "6"), ("R25", "1")},
        "~{EXP_INT}": {("U6", "1"), ("R37", "2"), ("TP5", "1")},
    }
    for nname, want in exact_nets.items():
        have = set(data["net_pins"].get(nname, []))
        if have != want:
            err("exact net %s mismatch: missing=%s extra=%s" % (nname, sorted(want - have), sorted(have - want)))
    if set(data["net_pins"][data["pin_net"][("J5", "A7")]]) != {("J5", "A7"), ("J5", "B7"), ("U3", "1")}:
        err("native USB-C D- pair net mismatch: %s" % data["net_pins"][data["pin_net"][("J5", "A7")]])
    if set(data["net_pins"][data["pin_net"][("J5", "A6")]]) != {("J5", "A6"), ("J5", "B6"), ("U3", "3")}:
        err("native USB-C D+ pair net mismatch: %s" % data["net_pins"][data["pin_net"][("J5", "A6")]])

    for rp, want in ((("U10", "1"), "GND"), (("R14", "2"), "GND"), (("C14", "2"), "GND"), (("D3", "2"), "GND"),
                     (("R40", "1"), "+12V"), (("R38", "2"), "GND"), (("C31", "2"), "GND")):
        if data["pin_net"].get(rp) != want:
            err("%s.%s must be %s, got %s" % (rp[0], rp[1], want, data["pin_net"].get(rp)))

    # Verify VBAT divider 100k / 22k, I2C 2.2k PU, and per-port passive/connector invariants
    comps = {r: lst[0] for r, lst in data["components"].items()}
    if comps["R15"]["value"] != "100k" or comps["R16"]["value"] != "22k":
        err("VBAT divider must be 100k / 22k")
    for ref, want in (("R13", "1k"), ("R14", "100k"), ("C14", "100n"), ("R38", "100k"), ("R40", "180k"), ("C31", "10n")):
        have = comps.get(ref, {}).get("value")
        if have != want:
            err("%s must be %s, got %s" % (ref, want, have))
    # RAIL12_OK at TCA9535 P1.7: VIH = 0.7 VCC and VIL = 0.3 VCC at 3.3 V, pin limit 5.5 V
    r_top, r_bot = (float(comps[r]["value"].rstrip("k")) if r in comps else 0.0 for r in ("R40", "R38"))
    ratio = r_bot / (r_top + r_bot) if r_top + r_bot else 0.0
    if 12.6 * ratio > 5.5 or 9.0 * ratio < 0.7 * 3.3 + 0.5:
        err("RAIL12_OK levels wrong: %.2f V at 12.6 V, %.2f V at 9.0 V" % (12.6 * ratio, 9.0 * ratio))
    if comps["R29"]["value"] != "2.2k" or comps["R30"]["value"] != "2.2k":
        err("Main I2C pull-ups must be 2.2k")

    for k, _, _, pwr_r, sig_r, bus_n, hub_ch in PORTS:
        if comps["R%d01" % k]["value"] != "82.5k":
            err("P%d TPS2557 R_ILIM R%d01 must be 82.5k" % (k, k))
        if comps["R%d02" % k]["value"] != "182":
            err("P%d TPS25982 R_ILIM R%d02 must be 182" % (k, k))
        if comps["C%d06" % k]["value"] != "2.2n" or comps["C%d07" % k]["value"] != "10n":
            err("P%d TPS25982 dVdt/ITIMER caps must be 2.2n / 10n" % k)
        # Critical 2-EP safety check: Pad 25 = +12V (IN), Pad 26 = GND (never swap or short!)
        if data["pin_net"].get(("U%d02" % k, "25")) != "+12V":
            err("P%d U%d02.25 (Pad 1 IN) must be +12V" % (k, k))
        if data["pin_net"].get(("U%d02" % k, "26")) != "GND":
            err("P%d U%d02.26 (Pad 2 GND) must be GND" % (k, k))
        if data["pin_net"].get(("U%d07" % k, "11")) != "GND":
            err("P%d U%d07.11 (TS3USB221 EPAD) must be GND" % (k, k))
        if comps["R%d10" % k]["value"] != "10k":
            err("P%d DET pull-up must be 10k" % k)
        if comps["R%d20" % k]["value"] != "2.2k":
            err("P%d 1-Wire ID pull-up must be 2.2k" % k)
        for rr in ("R%d03" % k, "R%d06" % k):
            if comps[rr]["value"] != "100k":
                err("P%d %s EN pull-down must be 100k" % (k, rr))
        if comps["R%d16" % k]["value"] != "1" or comps["C%d10" % k]["value"] != "100n":
            err("P%d USB_GND isolation must be 1 ohm || 100 nF" % k)
        if data["pin_net"][(sig_r, "9")] != "NC":
            err("P%d %s.9 SPARE must be NC" % (k, sig_r))
        # Confirm USB hub port mapping (1=Neck, 2=RSh, 3=LSh, 4=Waist) per DS00001692C
        dp_pin = {1: "2", 2: "4", 3: "7", 4: "9"}[hub_ch]
        if data["pin_net"][("U4", dp_pin)] != data["pin_net"][("U%d07" % k, "8")]:
            err("P%d USB hub channel DN%d mismatch" % (k, hub_ch))
        # Confirm servo bus pairing (A=P1/P4, B=P2/P3)
        if data["pin_net"][("U%d11" % k, "2")] != "BUS_%s_TX" % bus_n:
            err("P%d servo bus TX mismatch (expected BUS_%s_TX)" % (k, bus_n))

    # 6. Reset gate truth table and gate-level DET latch simulation for all 4 ports (run even after errors)
    try:
        for m in _check_reset_gate(data):
            err("reset gate: " + m)
    except KeyError as exc:
        err("reset gate: input net %s has no defined driver" % exc)
    latch_scenarios = 0
    for k in (1, 2, 3, 4):
        try:
            latch_scenarios = _eval_latch_gate_level(data, k)
        except (AssertionError, KeyError) as exc:
            err("DET latch gate-level check failed: P%d %s" % (k, exc))
    for m in _check_firmware_polarity(b_ints):
        (err if FIRMWARE_POLARITY_STRICT else warn)("FIRMWARE MISMATCH: " + m)

    # 7. Export CSV integrity
    exp_dir = os.path.join(PROJ_DIR, "exports")
    want_p, want_n, want_b = build_export_tables(data)
    for fname, want in (("pinout.csv", want_p), ("netlist-draft.csv", want_n), ("bom-draft.csv", want_b)):
        path = os.path.join(exp_dir, fname)
        if not os.path.isfile(path):
            err("missing export %s" % fname)
            continue
        try:
            _, got = _read_csv_lf(path)
        except AssertionError as exc:
            err(str(exc))
            continue
        if got != want:
            err("export %s mismatch vs schematic (got %d rows, want %d rows)" % (fname, len(got), len(want)))

    for svg in ("block-diagram.svg", "det-latch.svg"):
        sp = os.path.join(exp_dir, svg)
        if not os.path.isfile(sp):
            err("missing export %s" % svg)
        else:
            st = open(sp, encoding="utf-8").read()
            if "NO PCB layout, NO Gerber, NO PnP" not in st:
                err("%s missing mandatory schematic-only banner" % svg)

    # Count TBD-PINOUT distinct lib_ids & instances (must be 0 on core-board-h!)
    tbd_parts = defaultdict(list)
    for ref, c in sorted(comps.items(), key=lambda x: _ref_sort_key(x[0])):
        if c["pin_verified"] == "TBD-PINOUT":
            tbd_parts[c["lib_id"]].append(ref)
        if c["footprint"] == "TBD_VERIFY_BEFORE_LAYOUT":
            err("placeholder footprint TBD_VERIFY_BEFORE_LAYOUT remains on %s (%s)" % (ref, c["lib_id"]))
    if tbd_parts:
        err("TBD-PINOUT symbols remain on core-board-h: %s" % sorted(tbd_parts))

    print("verify_sch summary:")
    print("  sheets=%d instances=%d uuids=%d components=%d nets=%d" % (
        len(data["trees"]), len(data["instances"]), len(uuids),
        len(comps), len(data["net_pins"]),
    ))
    print("  hierarchy: port_channels=%d det_latches=%d local_syms=%d (unused=%d)" % (
        len(port_edges), len(latch_edges), len(local_sym_names), len(unused_local),
    ))
    print("  det_latch gate-level simulation: %d scenarios x 4 ports" % latch_scenarios)
    print("  exports: pinout=%d netlist=%d bom_lines=%d" % (len(want_p), len(want_n), len(want_b)))
    print("  TBD-PINOUT lib_ids=%d (instances=%d): %s" % (
        len(tbd_parts), sum(len(v) for v in tbd_parts.values()),
        ", ".join("%s(%d)" % (k, len(v)) for k, v in sorted(tbd_parts.items())),
    ))
    for w in warnings:
        print("  WARN: " + w)
    for e in errors:
        print("  ERROR: " + e)
    print("  result: %s (%d errors, %d warnings)" % ("PASS" if not errors else "FAIL", len(errors), len(warnings)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(verify())
