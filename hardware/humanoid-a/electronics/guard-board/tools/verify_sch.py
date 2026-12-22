"""Structural and electrical checker for the RWC-H1A guard board (stdlib only).

Run:
    python3 -B tools/verify_sch.py

The netlist is rebuilt from the .kicad_sch files by flatten_project() of the port-boards-ab checker
(wires, labels, supply symbols), not taken from build.py. Checks:
  1. File versions, LF only, unique UUIDs and references, no unused library symbols, local footprints exist.
  2. No floating pins, no wrong no_connect, every label joins two pins, PWR_FLAG on every rail, rails not shorted.
  3. The boards of this project (main, half ring, two satellites, bumper loop) share no net.
  4. Cables pin by pin: J1 against ../base-board-a J5, W56, W55 and the wires to the satellites.
     A 5 V plug and a 3.3 V plug never have the same number of pins, so they cannot be swapped.
  5. Every sensor bus end to end: RP2040 pin -> mux channel -> connector -> satellite -> sensor;
     one pull-up of the right value on every segment, none on the waist bus.
  6. I2C addresses from the address pins, unique on each bus.
  7. Both P-MOS switches: wiring, off at reset, on-voltage, discharge; simulated turn-on: the rail rises
     at least as fast as the VL53L5CX datasheet asks for, the inrush stays below the buck current limit,
     and the rail stays off while 3.3 V comes up. Current from J1 against the 5 V budget, voltage at the sensors.
  8. Bumper loop voltages: untouched, pressed, cut, shorted.
  9. RP2040 supplies, flash, crystal, boot and reset pins, USB; a decoupling capacitor for every supply pin.
 10. No input pin is open or connected only to other inputs. ESD parts. Buck output voltage.
 11. exports/ match the schematic.
"""
import importlib.util
import json
import os
import re
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
_SPEC = importlib.util.spec_from_file_location(
    "_port_ab_verify", os.path.normpath(os.path.join(HERE, "..", "..", "port-boards-ab", "tools", "verify_sch.py")))
_BASE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_BASE)
find, find_all, parse = _BASE.find, _BASE.find_all, _BASE.parse

PROJ_DIR = os.path.normpath(os.path.join(HERE, ".."))
BASE_A_PINOUT = os.path.normpath(os.path.join(PROJ_DIR, "..", "base-board-a", "exports", "pinout.csv"))
PROJECT_NAME, SYM_LIB_NAME = "guard-board", "RWC_Guard"
# This copy of the module is private to this checker, so its constants can point at this project.
_BASE.ROOT_SCH, _BASE.SYM_LIB_NAME = PROJECT_NAME + ".kicad_sch", SYM_LIB_NAME

EXPORT_FILES = ("pinout.csv", "netlist-draft.csv", "bom-draft.csv")
EXPORT_HEADERS = (
    ["ref", "value", "lib_id", "sheet_path", "pin_num", "pin_name", "pin_type", "net", "pin_verified", "footprint"],
    ["net", "pin_count", "pins"],
    ["status", "qty", "designators", "value", "lib_id", "footprint", "pin_verified", "description", "notes",
     "board", "boards_per_robot", "qty_per_robot"],
)
RAILS = {"+5V", "+3V3", "GND", "+3V3_C", "+3V3_E", "RING_3V3", "RING_GND", "TOF_3V3", "TOF_GND", "EDGE_3V3", "EDGE_GND"}
GROUNDS = {"GND", "RING_GND", "TOF_GND", "EDGE_GND"}
HOODS = ("FR", "FL", "RL", "RR")
COLLAR, EDGE = "/Collar_Half_Ring/", "/Edge_Satellite/"
VDD = 3.33
SENSOR_ADDR = 0x29


def flatten_project(proj_dir=PROJ_DIR):
    return _BASE.flatten_project(proj_dir)


def board_of(ref):
    """(board, boards per robot) from the reference number."""
    n = int(re.search(r"\d+$", ref).group())
    for lo, hi, name, qty in ((201, 250, "half_ring", 2), (251, 299, "tof_satellite", 12),
                              (301, 350, "edge_satellite", 8), (351, 399, "bumper_loop", 4)):
        if lo <= n <= hi:
            return name, qty
    return "main", 1


def build_export_tables(data):
    p_rows, n_rows, b_rows = _BASE.build_export_tables(data)
    out = []
    for r in b_rows:
        name, qty = board_of(r[2].split(",")[0])
        out.append(r + [name, str(qty), str(qty * int(r[1]))])
    return p_rows, n_rows, out


def number(text):
    """'2.2k' -> 2200, '4.7u' -> 4.7e-6, '10k 1%' -> 10000"""
    m = re.match(r"([\d.]+)([pnumkM]?)", text)
    return float(m.group(1)) * {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1, "k": 1e3, "M": 1e6}[m.group(2)]


class Check:
    def __init__(self, data):
        self.d, self.net, self.parts, self.errors = data, data["pin_net"], data["components"], []

    def err(self, msg):
        self.errors.append(msg)

    def want(self, ref, pin, net):
        got = self.net.get((ref, pin))
        if got != net:
            self.err("%s.%s: expected %s, got %s" % (ref, pin, net, got))

    def value(self, ref):
        return number(self.parts[ref]["value"])

    def between(self, kind, a, b):
        """Two-pin parts (R12, C5 ...) with one pin on net a and the other on net b."""
        out = []
        for ref in self.parts:
            if re.fullmatch(kind + r"\d+", ref) and {self.net.get((ref, "1")), self.net.get((ref, "2"))} == {a, b} and a != b:
                out.append(ref)
        return sorted(out)

    def pulls(self, net):
        """Every resistor from this net to a supply or ground: [(rail, ohm)], arrays included."""
        out = []
        for ref, pin in self.d["net_pins"].get(net, []):
            if ref.startswith("RN"):
                other = str(9 - int(pin))
            elif re.fullmatch(r"R\d+", ref):
                other = "2" if pin == "1" else "1"
            else:
                continue
            rail = self.net[(ref, other)]
            if rail in RAILS:
                out.append((rail, number(self.parts[ref]["value"].split("x")[-1])))
        return out

    def one_pull(self, net, rail, ohm):
        got = self.pulls(net)
        if got != [(rail, float(ohm))]:
            self.err("%s: expected one %s ohm pull to %s, got %s" % (net, ohm, rail, got))

    def series(self, a, b, ohm):
        got = [self.value(r) for r in self.between("R", a, b)]
        if got != [float(ohm)]:
            self.err("expected %s ohm between %s and %s, got %s" % (ohm, a, b, got))


# ---------------------------------------------------------------- 1, 2, 3, 11: files and structure
def check_files(c, proj_dir):
    d = c.d
    for fn, txt in sorted(d["raw_texts"].items()):
        t = d["trees"][fn]
        if "\r" in txt or str(find(t, "version")[1]) != _BASE.SCH_VERSION or str(find(t, "generator_version")[1]) != "10.0":
            c.err("%s: wrong version or line ends" % fn)
    lib = parse(open(os.path.join(proj_dir, "lib", SYM_LIB_NAME + ".kicad_sym"), encoding="utf-8").read())
    if str(find(lib, "version")[1]) != _BASE.SYM_VERSION:
        c.err("symbol library version")
    defined = {s[1] for s in find_all(lib, "symbol")}
    unused = sorted(defined - d["used_local_syms"])
    if unused:
        c.err("unused local symbols: %s" % unused)
    pro = json.loads(open(os.path.join(proj_dir, PROJECT_NAME + ".kicad_pro"), encoding="utf-8").read())
    if pro["meta"]["filename"] != PROJECT_NAME + ".kicad_pro":
        c.err("kicad_pro filename")
    for table in ("sym-lib-table", "fp-lib-table"):
        if str(find(parse(open(os.path.join(proj_dir, table), encoding="utf-8").read()), "version")[1]) != "7":
            c.err("%s version" % table)
    uuids = [u for _, u in d["all_uuids"]]
    if len(uuids) != len(set(uuids)):
        c.err("duplicate UUIDs")
    if d["dup_refs"]:
        c.err("duplicate references: %s" % d["dup_refs"])
    tbd = []
    for ref, p in sorted(d["components"].items()):
        if p["is_power"]:
            continue
        if p["pin_verified"] == "TBD-PINOUT":
            tbd.append(ref)
        fp = p["footprint"]
        if p["on_board"] and (not fp or "TBD" in fp):
            c.err("%s has no footprint" % ref)
        if fp.startswith(SYM_LIB_NAME + ":"):
            path = os.path.join(proj_dir, "lib", SYM_LIB_NAME + ".pretty", fp.split(":")[1] + ".kicad_mod")
            if not os.path.isfile(path):
                c.err("missing footprint file %s" % path)
            else:
                pads = {p2[1] for p2 in find_all(parse(open(path, encoding="utf-8").read()), "pad")}
                pins = {pin for r, pin in d["pin_net"] if r == ref}
                if pads != pins:
                    c.err("%s: pads and pins differ: %s" % (ref, sorted(pads ^ pins)))
    return defined, unused, uuids, tbd


def check_structure(c):
    d, dsu, ncs = c.d, c.d["dsu"], set(c.d["ncs_all"])
    pins_at = set()
    for rp, pm in sorted(d["pin_meta"].items()):
        key = (pm["inst_path"], pm["pt"])
        pins_at.add(key)
        deg = len(d["root_pins"][dsu.find(("pt",) + key)])
        if key in ncs and deg > 1:
            c.err("no_connect on connected pin %s.%s" % rp)
        if key not in ncs and deg < 2:
            c.err("floating pin %s.%s (%s)" % (rp[0], rp[1], pm["pin_name"]))
    for key in ncs - pins_at:
        c.err("dangling no_connect at %s" % (key,))
    for name, ip, _, pt in d["labels_all"]:
        if len(d["root_pins"].get(dsu.find(("pt", ip, pt)), ())) < 2:
            c.err("label %s joins fewer than 2 pins" % name)
    roots = {}
    for rail in sorted(RAILS):
        if not d["net_pins"].get(rail):
            c.err("rail %s has no pins" % rail)
        if rail not in d["flag_nets"]:
            c.err("rail %s has no PWR_FLAG" % rail)
        other = roots.setdefault(dsu.find(("pwr", rail)), rail)
        if other != rail:
            c.err("rails %s and %s are shorted" % (other, rail))
    for net, rps in sorted(d["net_pins"].items()):
        boards = {board_of(ref)[0] for ref, _ in rps}
        if len(boards) > 1:
            c.err("net %s joins different boards: %s" % (net, sorted(boards)))


# ---------------------------------------------------------------- 4: cables
def check_cable(c, ref_a, ref_b, pairs, net_b=None):
    """pairs: (pin a, net a, pin b, net b). net_b: pin map of another project, else this one."""
    table = c.net if net_b is None else net_b
    for pa, na, pb, nb in pairs:
        c.want(ref_a, pa, na)
        if table.get((ref_b, pb)) != nb:
            c.err("cable %s.%s - %s.%s: far end should be %s, is %s" % (ref_a, pa, ref_b, pb, nb, table.get((ref_b, pb))))
    return len(pairs)


PLUG_5V = {"+5V"}
PLUG_3V3 = {"+3V3", "+3V3_C", "+3V3_E", "RING_3V3"}


def check_plugs(c, base):
    """GH1.25 headers of both boards that carry 5 V and those that carry 3.3 V must differ in pin count."""
    plugs = {}
    here = {k: v for k, v in c.net.items() if board_of(k[0])[0] in ("main", "half_ring")}
    for where, net in (("guard-board", here), ("base-board-a", base)):
        tabs = {ref for ref, pin in net if pin == "MP"}          # only the GH headers have a mounting pin
        for ref in tabs:
            pins = {p: n for (r, p), n in net.items() if r == ref and p != "MP"}
            for kind, rails in (("5 V", PLUG_5V), ("3.3 V", PLUG_3V3)):
                if rails & set(pins.values()):
                    plugs.setdefault((kind, len(pins)), []).append("%s %s" % (where, ref))
    fives, threes = ({n: refs for (k, n), refs in plugs.items() if k == kind} for kind in ("5 V", "3.3 V"))
    if not any("guard-board J1" in refs for refs in fives.values()) or not threes:
        c.err("plug check found no 5 V or no 3.3 V plug: %s" % plugs)
    for n in sorted(set(fives) & set(threes)):
        c.err("5 V plug %s and 3.3 V plug %s both have %d pins and can be swapped"
              % (", ".join(sorted(fives[n])), ", ".join(sorted(threes[n])), n))
    c.plugs = "5 V: %s pins, 3.3 V: %s pins" % tuple("/".join(map(str, sorted(x))) for x in (fives, threes))


def check_cables(c):
    _, rows = _BASE._read_csv_lf(BASE_A_PINOUT)
    base = {(r[0], r[4]): r[7] for r in rows}
    n = check_cable(c, "J1", "J5", [
        ("1", "+5V", "1", "+5V"), ("2", "+5V", "2", "+5V"), ("3", "GND", "3", "GND"), ("4", "GND", "4", "GND"),
        ("5", "WAIST_SDA", "5", "I2C_SDA"), ("6", "WAIST_SCL", "6", "I2C_SCL"), ("7", "GND", "7", "GND"),
        ("MP", "GND", "MP", "GND")], base)
    check_plugs(c, base)
    for ref, half in (("JC1", "FRONT"), ("JC2", "REAR")):       # W56
        check_cable(c, ref, "J201", [
            ("1", "+3V3_C", "1", "RING_3V3"), ("2", "+3V3_C", "2", "RING_3V3"), ("3", "GND", "3", "RING_GND"),
            ("4", "GND", "4", "RING_GND"), ("5", half + "_SDA", "5", COLLAR + "RING_SDA"),
            ("6", half + "_SCL", "6", COLLAR + "RING_SCL"), ("MP", "GND", "MP", "RING_GND")])
    for ch in range(6):                                          # half ring to VL53L5CX satellite
        ref = "J%d" % (202 + ch)
        lpn = c.net.get((ref, "5"))
        check_cable(c, ref, "J251", [
            ("1", "RING_3V3", "1", "TOF_3V3"), ("2", "RING_GND", "2", "TOF_GND"),
            ("3", COLLAR + "C%d_SDA" % ch, "3", COLLAR + "TOF_SDA"), ("4", COLLAR + "C%d_SCL" % ch, "4", COLLAR + "TOF_SCL"),
            ("5", lpn, "5", COLLAR + "TOF_LPN")])
        c.one_pull(lpn, "RING_3V3", 10e3)
    for i, h in enumerate(HOODS):                                # W55
        jh = "JH%d" % (i + 1)
        for side, sda, scl in (("A", "3", "4"), ("B", "5", "6")):
            check_cable(c, jh, "J301", [
                ("1", "+3V3_E", "1", "EDGE_3V3"), ("2", "GND", "2", "EDGE_GND"),
                (sda, "%s_%s_SDA" % (h, side), "3", EDGE + "SAT_SDA"), (scl, "%s_%s_SCL" % (h, side), "4", EDGE + "SAT_SCL")])
        c.want(jh, "7", "BUMP_" + h)
        c.want(jh, "8", "GND")
        c.want(jh, "MP", "GND")
    return n


# ---------------------------------------------------------------- 5, 6: sensor buses and addresses
GPIO_PIN = {**{g: g + 2 for g in range(8)}, **{g: g + 3 for g in range(8, 16)}, **{g: g + 11 for g in range(16, 22)},
            22: 34, 23: 35, 24: 36, 25: 37, 26: 38, 27: 39, 28: 40, 29: 41}
MUX_CH = (("4", "5"), ("6", "7"), ("8", "9"), ("10", "11"), ("13", "14"), ("15", "16"), ("17", "18"), ("19", "20"))


def gpio(c, g, net):
    c.want("U2", str(GPIO_PIN[g]), net)
    want = "GPIO%d" % g + ("/ADC%d" % (g - 26) if g >= 26 else "")
    if c.d["pin_meta"][("U2", str(GPIO_PIN[g]))]["pin_name"] != want:
        c.err("U2 pin %d is not %s" % (GPIO_PIN[g], want))


def mux_address(c, ref):
    addr = 0x70
    for bit, pin in enumerate(("1", "2", "21")):
        net = c.net[(ref, pin)]
        if net not in RAILS:
            c.err("%s address pin %s is on %s" % (ref, pin, net))
        addr |= (net not in GROUNDS) << bit
    return addr


def check_buses(c):
    chains = 0
    # RP2040: even GPIO = SDA, next one = SCL; hardware block = (GPIO / 2) mod 2
    for g, name in ((0, "WAIST"), (2, "EDGE"), (4, "FRONT"), (6, "REAR")):
        gpio(c, g, name + "_SDA")
        gpio(c, g + 1, name + "_SCL")
    for s in ("SDA", "SCL"):
        c.one_pull("EDGE_" + s, "+3V3", 2.2e3)
        c.one_pull("FRONT_" + s, "+3V3_C", 2.2e3)
        c.one_pull("REAR_" + s, "+3V3_C", 2.2e3)
        for net in ("WAIST_" + s, COLLAR + "RING_" + s):     # pulled up at the other end of the cable
            if c.pulls(net):
                c.err("%s must not have a pull-up on this board" % net)
    for ref, up_sda, up_scl in (("U4", "EDGE_SDA", "EDGE_SCL"), ("U201", COLLAR + "RING_SDA", COLLAR + "RING_SCL")):
        c.want(ref, "23", up_sda)
        c.want(ref, "22", up_scl)
    # Edge: channel k -> hood k/2, side a/b -> U301
    for ch, (sd, sc) in enumerate(MUX_CH):
        h, side = HOODS[ch // 2], "AB"[ch % 2]
        for pin, s, jp in ((sd, "SDA", 3 + 2 * (ch % 2)), (sc, "SCL", 4 + 2 * (ch % 2))):
            net = "%s_%s_%s" % (h, side, s)
            c.want("U4", pin, net)
            c.want("JH%d" % (ch // 2 + 1), str(jp), net)
            c.one_pull(net, "+3V3_E", 4.7e3)
        chains += 1
    c.want("U301", "9", c.net[("J301", "3")])
    c.want("U301", "10", c.net[("J301", "4")])
    # Collar: channel k -> J202+k -> U251, twice (front and rear)
    for ch in range(6):
        for pin, s, jp in zip(MUX_CH[ch], ("SDA", "SCL"), ("3", "4")):
            net = COLLAR + "C%d_%s" % (ch, s)
            c.want("U201", pin, net)
            c.want("J%d" % (202 + ch), jp, net)
            c.one_pull(net, "RING_3V3", 4.7e3)
        chains += 2
    c.want("U251", "C3", c.net[("J251", "3")])
    c.want("U251", "C4", c.net[("J251", "4")])
    for pin in ("17", "18", "19", "20"):
        c.want("U201", pin, "NC")
    gpio(c, 8, "MUX_RST_N")
    c.want("U4", "3", "MUX_RST_N")
    c.one_pull("MUX_RST_N", "+3V3", 10e3)
    c.one_pull(c.net[("U201", "3")], "RING_3V3", 10e3)

    # Addresses
    edge_mux, ring_mux = mux_address(c, "U4"), mux_address(c, "U201")
    if edge_mux != 0x70 or ring_mux != 0x71:
        c.err("mux addresses 0x%02X / 0x%02X, expected 0x70 / 0x71" % (edge_mux, ring_mux))
    _, rows = _BASE._read_csv_lf(BASE_A_PINOUT)
    sa0 = {r[7] for r in rows if r[1].startswith("LSM6DSL") and r[5] == "SDO/SA0"}
    if sa0 not in ({"GND"}, {"+3V3"}):
        c.err("base-board-a IMU SA0 not found")
    buses = {
        # Upstream devices as documented in core-board-h and power-board; the IMU address from its SA0 pin
        "waist": [0x30, 0x6B if sa0 == {"+3V3"} else 0x6A, 0x21, 0x45, 0x70],
        "edge": [edge_mux, SENSOR_ADDR],
        "collar": [ring_mux, SENSOR_ADDR],
    }
    for name, addrs in buses.items():
        if len(addrs) != len(set(addrs)):
            c.err("%s bus: duplicate address %s" % (name, [hex(a) for a in addrs]))
    return chains


# ---------------------------------------------------------------- 7: P-MOS switches
def switch_on(cgs, cgd, load, vth, k, vdd, ramp=None):
    """Square-law P-MOS between +3V3 and a capacitor. Returns (V/ms from 0.9 V to 1.6 V, peak A, highest V).
    ramp: the switch stays off while +3V3 rises from 0 V within this time."""
    rpu, rs, rds, dt = 10e3, 2.2e3, 0.085, 5e-7
    vs = vg = 0.0 if ramp else vdd
    vo = t = peak = top = 0.0
    t1 = t2 = None
    while t < (2 * ramp if ramp else 10e-3) and vo < 0.98 * vdd:
        dvs = vdd / ramp if ramp and t < ramp else 0.0
        ov, vsd = vs - vg - vth, vs - vo
        i = 0.0
        if ov > 0 and vsd > 0:
            i = min(k * ov * ov if vsd > ov else k * (2 * ov - vsd) * vsd, vsd / rds)
        dvo = (i - vo / 1e3) / load
        dvg = ((vs - vg) / rpu - (0.0 if ramp else vg / rs) + cgs * dvs + cgd * dvo) / (cgs + cgd)
        vs, vg, vo, t = vs + dvs * dt, vg + dvg * dt, max(0.0, vo + dvo * dt), t + dt
        peak, top = max(peak, i), max(top, vo)
        t1 = t if t1 is None and vo >= 0.9 else t1
        t2 = t if t2 is None and vo >= 1.6 else t2
    return 0.7e-3 / (t2 - t1) if t2 else 0.0, peak, top


def rail_load(c, *nets):
    """Capacitance per robot on a rail and the boards it feeds."""
    return sum(c.value(r) * board_of(r)[1] for gnd in GROUNDS for n in nets for r in c.between("C", n, gnd))


MIN_RISE = 12.0      # V/ms: ST DS13754 Rev 2, Table 6 (IOVDD 0.012 V/us, AVDD 0.001 V/us)
BUCK_LIMIT = 3.0     # A: TLV62569DBV high-side limit, TI SLVSDG1C


def check_switches(c):
    rise = {}
    loads = {"+3V3_C": ("RING_3V3", "TOF_3V3"), "+3V3_E": ("EDGE_3V3",)}
    for q, g, en, rail in (("Q1", 9, "EN_COLLAR_N", "+3V3_C"), ("Q2", 10, "EN_EDGE_N", "+3V3_E")):
        gpio(c, g, en)
        c.want(q, "2", "+3V3")
        c.want(q, "3", rail)
        gate = c.net[(q, "1")]
        if gate in RAILS or gate == en:
            c.err("%s gate is on %s" % (q, gate))
            continue
        c.one_pull(gate, "+3V3", 10e3)
        c.series(en, gate, 2.2e3)
        rpu, rs = 10e3, 2.2e3
        # At reset the RP2040 pulls the pin down with 50 kohm at the strongest: must stay near the minimum threshold
        v_reset = VDD * rpu / (rpu + rs + 50e3)
        v_on = VDD * rpu / (rpu + rs)
        if v_reset > 0.55 or v_on < 2.5:
            c.err("%s: |VGS| %.2f V at reset, %.2f V when on" % (q, v_reset, v_on))
        cgs, cgd = (sum(c.value(r) for r in c.between("C", gate, n)) for n in ("+3V3", rail))
        load = rail_load(c, *loads[rail])
        # Threshold and gain of the MOSFET: typical, slow and fast corner (assumed except the 1.3 V maximum threshold)
        typ = switch_on(cgs, cgd, load, 0.9, 18.0, VDD)
        slow = switch_on(1.1 * cgs, 1.1 * cgd, 1.1 * load, 1.3, 9.0, 3.21)
        fast = switch_on(0.9 * cgs, 0.9 * cgd, 1.1 * load, 0.5, 30.0, 3.45)
        off = switch_on(cgs, cgd, 0.6 * load, 0.5, 18.0, VDD, ramp=0.8e-3)
        rise[rail] = (load * 1e6, typ[0], slow[0], typ[1], fast[1])
        if slow[0] < MIN_RISE:
            c.err("%s rises with %.1f V/ms in the slow corner, the VL53L5CX needs %.0f" % (rail, slow[0], MIN_RISE))
        if fast[1] > BUCK_LIMIT:
            c.err("%s: %.1f A inrush in the fast corner" % (rail, fast[1]))
        if off[2] > 0.3:
            c.err("%s reaches %.1f V while +3V3 comes up with the switch off" % (rail, off[2]))
        if c.pulls(rail) != [("GND", 1e3)]:
            c.err("%s: expected only the 1k discharge resistor, got %s" % (rail, c.pulls(rail)))
    return rise


# Sensor currents in A (typical, maximum), averaged: ST DS13754 Rev 2 Table 12, ST DS13812 Rev 8 Table 14
TOF_RANGING, TOF_IDLE, EDGE_RANGING = (0.095, 0.130), (0.0041, 0.0366), (0.022, 0.024)
MAIN_BOARD = (0.040, 0.070)      # A: RP2040, flash, LEDs, bleeders, pull-ups (assumed)
BUCK_ETA = 0.90                  # assumed
BUDGET_5V = (0.65, 1.00)         # A on J1; base board A declares 0.8 / 1.1 A in total
EFUSE_MIN = 1.20                 # A: waist port of core board H


def check_power(c):
    """5 V current from J1 and the lowest voltage at a multizone sensor."""
    n_edge = board_of("U301")[1]
    n_half = board_of("U251")[1] // 2

    def amps(k, n_ranging):
        return (n_ranging * TOF_RANGING[k] + (2 * n_half - n_ranging) * TOF_IDLE[k] + n_edge * EDGE_RANGING[k]
                + MAIN_BOARD[k]) * VDD / (5.0 * BUCK_ETA)
    typ, top, every = amps(0, n_half), amps(1, n_half), amps(1, 2 * n_half)
    if typ > BUDGET_5V[0] or top > BUDGET_5V[1]:
        c.err("5 V current %.2f / %.2f A is over the budget" % (typ, top))
    if every < EFUSE_MIN:
        c.err("all sensors at once would fit now: correct the notes on the schematic")
    # Lowest buck output (reference 0.588 V, 1% resistors), Q1, W56 (2 x 26 AWG 0.2 m, 40 mOhm per contact), satellite wires
    half = n_half * TOF_RANGING[1]
    vmin = 0.588 * (1 + 100 * 0.99 / (22 * 1.01)) - 0.085 * (half + n_half * TOF_IDLE[1])
    vmin -= 2 * half * (0.2 * 0.134 + 2 * 0.040) / 2 + 2 * TOF_RANGING[1] * 0.1 * 0.213
    if vmin < 3.0:
        c.err("only %.2f V at the VL53L5CX, minimum is 3.0 V" % vmin)
    return typ, top, every, vmin


# ---------------------------------------------------------------- 8: bumper loops
def loop_resistance(c):
    """Walk from J351.1 through the switches to J351.2; return (switches, ohm) or None."""
    net, end, switches, seen = c.net[("J351", "1")], c.net[("J351", "2")], 0, {"J351"}
    while True:
        refs = [r for r, _ in c.d["net_pins"][net] if r not in seen]
        if len(refs) != 1:
            return None
        ref = refs[0]
        seen.add(ref)
        a, b = c.net[(ref, "1")], c.net[(ref, "2")]
        net = b if net == a else a
        if ref.startswith("SW"):
            switches += 1
        elif ref.startswith("R"):
            return (switches, c.value(ref)) if net == end and switches else None    # resistor is the last part
        else:
            return None


def check_bumper(c):
    loop = loop_resistance(c)
    if loop is None:
        c.err("bumper loop: must be switches in series, then the end resistor, then the return wire")
        return {}
    levels = {}
    for i, h in enumerate(HOODS):
        c.want("JH%d" % (i + 1), "7", "BUMP_" + h)
        gpio(c, 26 + i, "ADC_" + h)
        got = c.pulls("BUMP_" + h)
        if len(got) != 1 or got[0][0] != "+3V3":
            c.err("BUMP_%s: expected one pull-up to +3V3, got %s" % (h, got))
            continue
        rpu, rend = got[0][1], loop[1]
        levels = {"normal": VDD * rend / (rpu + rend), "pressed": VDD, "cut": VDD, "short": 0.0}
        if abs(levels["normal"] / VDD - 0.5) > 0.01:
            c.err("bumper %s: untouched level %.2f V, expected half the supply" % (h, levels["normal"]))
        for tag in (c.parts[r]["value"] for r in c.between("R", "BUMP_" + h, "+3V3") + ["R351"]):
            if "1%" not in tag:
                c.err("bumper %s: resistor %s is not 1%%" % (h, tag))
        c.series("BUMP_" + h, "ADC_" + h, 1e3)
        if [c.parts[r]["value"] for r in c.between("C", "ADC_" + h, "GND")] != ["100n"]:
            c.err("ADC_%s: expected 100n to GND" % h)
        if c.pulls("ADC_" + h):
            c.err("ADC_%s has an extra resistor" % h)
    return levels


# ---------------------------------------------------------------- 9, 10: RP2040 and supplies
def check_mcu(c):
    for pin in ("1", "10", "22", "33", "42", "49", "48", "43", "44"):
        c.want("U2", pin, "+3V3")
    for pin in ("45", "23", "50"):
        c.want("U2", pin, "DVDD_1V1")
    for pin in ("19", "57"):
        c.want("U2", pin, "GND")
    c.one_pull("RUN", "+3V3", 10e3)
    c.want("U2", "26", "RUN")
    for rp, flash in (("56", "1"), ("53", "5"), ("55", "2"), ("54", "3"), ("51", "7"), ("52", "6")):
        net = c.net[("U2", rp)]
        c.want("U3", flash, net)
        if len({r for r, _ in c.d["net_pins"][net]} & {"U2", "U3"}) != 2 or net in RAILS:
            c.err("flash line U2.%s - U3.%s" % (rp, flash))
    if len({c.net[("U2", p)] for p in ("51", "52", "53", "54", "55", "56")}) != 6:
        c.err("flash lines are shorted together")
    c.want("U3", "8", "+3V3")
    c.want("U3", "4", "GND")
    boot = [r for r in c.between("R", c.net[("U2", "56")], c.net[("SW1", "1")])]
    if [c.value(r) for r in boot] != [1e3] or c.net[("SW1", "2")] != "GND":
        c.err("BOOTSEL button")
    # Crystal
    xin, xout, drive = c.net[("U2", "20")], c.net[("U2", "21")], c.net[("Y1", "3")]
    c.want("Y1", "1", xin)
    c.want("Y1", "2", "GND")
    c.want("Y1", "4", "GND")
    c.series(xout, drive, 1e3)
    load = [c.value(r) for n in (xin, drive) for r in c.between("C", n, "GND")]
    if len(load) != 2:
        c.err("crystal: expected one load capacitor on each side")
    else:
        cl = load[0] * load[1] / (load[0] + load[1]) + 3e-12
        if abs(cl - 10e-12) > 1.5e-12:
            c.err("crystal load %.1f pF, expected 10 pF" % (cl * 1e12))
    # USB, bench only
    for pin, line in (("47", "DP"), ("46", "DM")):
        c.want("U2", pin, "USB_" + line)
        c.series("USB_" + line, "USB_CON_" + line, 27)
    for pin, net in (("1", "NC"), ("2", "USB_CON_DM"), ("3", "USB_CON_DP"), ("4", "GND")):
        c.want("J2", pin, net)
    if not c.parts["J2"]["dnp"]:
        c.err("J2 must be DNP")


def check_supplies(c):
    rows = 0
    served = {}
    for ref, p in c.parts.items():
        m = re.match(r"Decoupling (U\d+) pin (\w+)", p["notes"])
        if m:
            nets = {c.net[(ref, "1")], c.net[(ref, "2")]}
            served.setdefault(m.groups(), []).append((ref, nets))
    for (ref, pin), pm in sorted(c.d["pin_meta"].items()):
        if not ref.startswith("U") or pm["pin_type"] not in ("power_in", "power_out") or pm["pin_name"] == "SW":
            continue
        net = c.net[(ref, pin)]
        if net in GROUNDS:
            continue
        rows += 1
        if not any(net in nets and nets & GROUNDS and board_of(cap)[0] == board_of(ref)[0]
                   for cap, nets in served.get((ref, pin), [])):
            c.err("no decoupling capacitor for %s.%s (%s on %s)" % (ref, pin, pm["pin_name"], net))
    # Buck: same circuit as base-board-a U3
    for pin, net in (("1", "+5V"), ("4", "+5V"), ("2", "GND")):
        c.want("U1", pin, net)
    fb = c.net[("U1", "5")]
    top, bot = c.between("R", "+3V3", fb), c.between("R", fb, "GND")
    vout = 0.6 * (1 + c.value(top[0]) / c.value(bot[0])) if len(top) == len(bot) == 1 else 0
    if abs(vout - VDD) > 0.02:
        c.err("buck output %.2f V, expected 3.33 V" % vout)
    if {c.net[("L1", "1")], c.net[("L1", "2")]} != {c.net[("U1", "3")], "+3V3"}:
        c.err("buck inductor")
    # Sensors: strap pins
    for pin in ("B1", "B7", "A4"):
        c.want("U251", pin, "TOF_3V3")
    for pin in ("A2", "A6", "A7", "B4", "C1", "C6", "C7"):
        c.want("U251", pin, "TOF_GND")
    c.want("U251", "C5", "NC")
    for pin, rail in (("A5", "TOF_3V3"), ("A3", "TOF_3V3"), ("C2", "TOF_3V3"), ("A1", "TOF_GND")):
        c.one_pull(c.net[("U251", pin)], rail, 47e3)
    c.want("U251", "A5", c.net[("J251", "5")])
    for pin in ("1", "11"):
        c.want("U301", pin, "EDGE_3V3")
    for pin in ("2", "3", "4", "6", "12"):
        c.want("U301", pin, "EDGE_GND")
    c.want("U301", "8", "NC")
    c.one_pull(c.net[("U301", "5")], "EDGE_3V3", 10e3)
    # ESD
    if {c.net[("D1", "1")], c.net[("D1", "2")]} != {"+5V", "GND"}:
        c.err("D1 is not across +5V")
    for ref, nets in (("U5", {"WAIST_SDA", "WAIST_SCL", "USB_CON_DP", "USB_CON_DM"}), ("U6", {"BUMP_" + h for h in HOODS})):
        if {c.net[(ref, p)] for p in ("1", "2", "4", "5")} != nets or c.net[(ref, "3")] != "GND":
            c.err("%s does not protect %s" % (ref, sorted(nets)))
    return rows


def check_inputs(c):
    n = 0
    for (ref, pin), pm in sorted(c.d["pin_meta"].items()):
        if pm["pin_type"] not in ("input", "power_in") or ref.startswith("H"):
            continue
        n += 1
        net = c.net[(ref, pin)]
        if net == "NC":
            c.err("input %s.%s (%s) is not connected" % (ref, pin, pm["pin_name"]))
        elif net not in RAILS and all(c.d["pin_meta"][rp]["pin_type"] in ("input", "power_in") for rp in c.d["net_pins"][net]):
            c.err("net %s has only inputs" % net)
    return n


def verify(proj_dir=PROJ_DIR):
    c = Check(flatten_project(proj_dir))
    d = c.d
    defined, unused, uuids, tbd = check_files(c, proj_dir)
    check_structure(c)
    cross = check_cables(c)
    chains = check_buses(c)
    rise = check_switches(c)
    power = check_power(c)
    levels = check_bumper(c)
    check_mcu(c)
    supplies = check_supplies(c)
    inputs = check_inputs(c)

    tables = build_export_tables(d)
    for fn, header, want in zip(EXPORT_FILES, EXPORT_HEADERS, tables):
        got_header, got = _BASE._read_csv_lf(os.path.join(proj_dir, "exports", fn))
        if got != want or got_header != header:
            c.err("exports/%s does not match the schematic: run tools/build.py" % fn)
    if not os.path.isfile(os.path.join(proj_dir, "exports", "block-diagram.svg")):
        c.err("missing exports/block-diagram.svg")

    print("verify_sch summary:")
    print("  sheets=%d instances=%d uuids=%d components=%d nets=%d" % (
        len(d["trees"]), len(d["instances"]), len(uuids),
        sum(1 for p in d["components"].values() if not p["is_power"]), len(d["net_pins"])))
    print("  local_syms=%d (unused=%d) cross_board_pins=%d" % (len(defined), len(unused), cross))
    print("  sensor_chains=%d supply_pins_decoupled=%d inputs_checked=%d" % (chains, supplies, inputs))
    print("  plugs: " + c.plugs)
    print("  bumper: " + " ".join("%s=%.2fV" % kv for kv in levels.items()))
    for rail, v in rise.items():
        print("  %s: %.0f uF, rises %.0f V/ms (slow corner %.1f, need %.0f), inrush %.1f A (fast corner %.1f)" % (
            (rail,) + v[:3] + (MIN_RISE,) + v[3:]))
    print("  5V on J1: %.2f A typical, %.2f A maximum; %.2f A if all 12 ranged at once; sensors get %.2f V or more" % power)
    print("  exports: pinout=%d netlist=%d bom_lines=%d" % tuple(len(t) for t in tables))
    print("  TBD-PINOUT lib_ids=%d (instances=%d): %s" % (
        len({d["components"][r]["lib_id"] for r in tbd}), len(tbd), ", ".join(tbd)))
    for msg in c.errors:
        print("  ERROR: " + msg)
    print("  result: %s (%d errors, 0 warnings)" % ("FAIL" if c.errors else "PASS", len(c.errors)))
    return 1 if c.errors else 0


if __name__ == "__main__":
    sys.exit(verify())
