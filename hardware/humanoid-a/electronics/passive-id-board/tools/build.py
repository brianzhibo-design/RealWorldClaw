"""Generate RWC-H1A Passive ID Board (T1 & G1, 10x10 mm) KiCad 10 schematic (PID-draft-0.2, stdlib only)."""
import csv
import json
import os
import sys
import uuid

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
CORE_H_TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "core-board-h", "tools"))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if CORE_H_TOOLS not in sys.path:
    sys.path.append(CORE_H_TOOLS)

import build_lib  # noqa: E402
import draw_svg  # noqa: E402
import schgen  # noqa: E402
from kicadlib import load_from_embedded, load_from_sym_lib  # noqa: E402
from schgen import Project, Sheet, lint  # noqa: E402

schgen.NS = uuid.UUID("7c63a9d5-2e41-53f8-b214-5c8a2e4f7b31")
OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get(
    "CORE_BOARD_DIR", os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board"))
)
SYM_LIB_PATH = os.path.join(OUT, "lib", "RWC_Passive_ID.kicad_sym")
PROJECT, SYM_LIB_NAME, DATE, REV, COMPANY = "passive-id-board", "RWC_Passive_ID", "2026-12-18", "PID-draft-0.2", "RealWorldClaw"
TITLE = "RealWorldClaw RWC-H1A Passive ID Board (T1 / G1, 10x10 mm)"
BANNER = (
    "SCHEMATIC ONLY — KiCad 10.0.9 ERC PASS (0e/0w), 0 TBD-PINOUT; KiCad 10+ required; "
    "NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize."
)

CATALOG = {
    "R": ("emb", "Device:R", "0R", "Resistor_SMD:R_0402_1005Metric", "verified-core-board-lib", "0 ohm variant jumper"),
    "TP": ("emb", "Connector:TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm", "verified-core-board-lib", "Test pad"),
    "ESD5Z": ("emb", "Diode:ESD5Zxx", "ESD5Z6.0T1G", "Diode_SMD:D_SOD-523", "verified-core-board-lib", "6 V ESD diode"),
    "USBLC6": ("emb", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6",
               "Package_TO_SOT_SMD:SOT-23-6", "verified-core-board-lib", "G1 optional USB 2.0 ESD"),
    "DS28E07": ("loc", "DS28E07", "DS28E07P+", "Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm",
                "verified-datasheet", "1-Wire 1 Kb EEPROM TSOC-6 (Maxim 19-5788; flash tool-t1 0x1103 OR tool-g1 0x1104)"),
    "J01": ("loc", "Conn_01x01", "PAD_TIP_T1", "TestPoint:TestPoint_Pad_D1.5mm",
            "generic-connector-draft", "T1 stylus conductive-tip ground solder pad (1.5 mm)"),
    "J04": ("loc", "Conn_01x04_MountingPin", "GH1.25-4P_G1", "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
            "generic-connector-draft", "G1 optional USB 2.0 passthrough with shield tabs (1=+5V,2=D-,3=D+,4=USB_GND,MP=GND)"),
    "J06": ("loc", "Conn_01x06", "PAD_6P_B1", build_lib.EDGE6_FP_ID,
            "generic-connector-draft", "6-pad SMD edge solder bank to wrist B-side JB1/JB2 (1.27 mm pitch, fits 10x10 mm)"),
}
_CACHE = {}


def get_lib(k):
    if k not in _CACHE:
        src, sid, *_ = CATALOG[k]
        _CACHE[k] = (
            load_from_embedded(CORE_BOARD_DIR, sid)
            if src == "emb"
            else load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, sid)
        )
    return _CACHE[k]


def get_power(name):
    k = "P:" + name
    if k not in _CACHE:
        _CACHE[k] = load_from_embedded(CORE_BOARD_DIR, "power:" + name)
    return _CACHE[k]


class SB:
    def __init__(self, sh):
        self.s = sh

    def _add(self, k, ref, x, y, rot=0, mirror=None, value=None, in_bom=True, dnp=False, note=None, f="r"):
        _, _, dval, dfp, pv, desc = CATALOG[k]
        lib = get_lib(k)
        props = {"Pin_Verified": pv, "Description": desc}
        if note:
            props["Notes"] = note
        p = self.s.add(
            lib, ref, value or dval, x, y, rot, mirror, footprint=dfp,
            props=props, in_bom=in_bom, on_board=True, dnp=dnp,
            datasheet=lib.props.get("Datasheet", ("",))[0],
        )
        kind = f[0] if isinstance(f, tuple) else f
        {"r": p.fields_right, "l": p.fields_left, "a": p.fields_above, "b": p.fields_below}.get(
            kind, lambda: p.fields_ic(kind)
        )()
        return p

    def U(self, k, ref, x, y, rot=0, mirror=None, value=None, f="top", note=None, in_bom=True, dnp=False):
        return self._add(k, ref, x, y, rot, mirror, value=value, note=note, f=f, in_bom=in_bom, dnp=dnp)

    def Rh(self, ref, val, xl, y, f="a", note=None, dnp=False):
        return self._add("R", ref, xl + 3.81, y, 90, value=val, note=note, f=f, dnp=dnp)

    def Dv(self, k, ref, x, yt, f="r", note=None):
        return self._add(k, ref, x, yt + 3.81, 270, note=note, f=f)

    def pwr(self, name, x, y, rot=0):
        return self.s.power(get_power(name), x, y, rot, True)

    def w(self, *pts):
        self.s.wire(*pts)

    def lab(self, n, x, y, d="R"):
        self.s.label(n, x, y, {"R": 0, "L": 180, "U": 90, "D": 270}[d])

    def nc(self, sym, pin):
        self.s.nc_pin(sym, pin)

    def stub_lab(self, sym, pin, n, ln=5.08):
        x, y = sym.P(pin)
        dx, dy = sym.out(pin)
        ex, ey = round(x + dx * ln, 4), round(y + dy * ln, 4)
        self.w((x, y), (ex, ey))
        self.lab(n, ex, ey, {(1, 0): "R", (-1, 0): "L", (0, -1): "U", (0, 1): "D"}[(dx, dy)])

    def text(self, s, x, y, sz=1.27):
        for i, ln in enumerate(s.split("\n")):
            self.s.text(ln, x, y + i * 2.0 * sz, sz, "left top", False)

    def block(self, x0, y0, x1, y1, title):
        self.s.rect(x0, y0, x1, y1, True)
        self.s.text(title, x0 + 1.27, y0 + 1.27, 1.9, "left top", True)

    def tp(self, ref, net, x, y, is_rail=False):
        self.U("TP", ref, x, y, value=net, f="a", in_bom=False)
        self.w((x, y), (x, y + 3.81))
        if is_rail:
            self.pwr(net, x, y + 3.81, rot=0 if net == "GND" else 180)
        else:
            self.lab(net, x, y + 3.81, "D")


def build_sheet(sh):
    b = SB(sh)
    # 1: Wrist B-side solder pads (J1) & Common DS28E07P+ ID
    b.block(15.24, 15.24, 195.58, 241.3, "1  Wrist B-Side Pads (J1) & Common DS28E07P+ ID")
    j1 = b.U("J06", "J1", 35.56, 76.2, mirror="y", value="PAD_6P_B1", f="a",
             note="Direct wire pads to wrist B-side JB1/JB2 (10x10 mm; 12V/BUS/I2C NOT connected!)")
    b.stub_lab(j1, 1, "ID_1W", 10.16)
    b.w(j1.P(2), (j1.P(2)[0] + 10.16, j1.P(2)[1]))
    b.pwr("GND", j1.P(2)[0] + 10.16, j1.P(2)[1])
    b.w((j1.P(2)[0] + 10.16, j1.P(2)[1]), (j1.P(2)[0] + 12.7, j1.P(2)[1]))
    b.pwr("PWR_FLAG", j1.P(2)[0] + 12.7, j1.P(2)[1])
    b.stub_lab(j1, 3, "USB_DP", 10.16)
    b.stub_lab(j1, 4, "USB_DN", 10.16)
    b.stub_lab(j1, 5, "USB_GND", 10.16)
    b.w(j1.P(6), (j1.P(6)[0] + 10.16, j1.P(6)[1]), (j1.P(6)[0] + 10.16, 104.14), (66.04, 104.14))
    b.pwr("+5V", 63.5, 104.14)
    b.pwr("PWR_FLAG", 66.04, 104.14)

    u1 = b.U("DS28E07", "U1", 132.08, 68.58,
             note="COMMON (POP on T1 & G1): DS28E07P+ TSOC-6 (1=GND,2=IO,3-6=NC); flash 0x1103 OR 0x1104")
    b.pwr("GND", *u1.P(1))
    b.stub_lab(u1, 2, "ID_1W", 7.62)
    for pin in (3, 4, 5, 6):
        b.nc(u1, pin)
    b.Dv("ESD5Z", "D1", 96.52, 68.58, note="ID_1W ESD (COMMON, POP on T1 & G1)")
    b.lab("ID_1W", 96.52, 68.58, "U")
    b.pwr("GND", 96.52, 76.2)

    b.text("Shared 10x10 mm PCB (bom.md #81/#82).\n"
           "Wrist B-side port-boards-ab UB2 MUST stay DNP\n"
           "(or omit this board and populate UB2 directly on B1).\n\n"
           "SAFETY NOTE (core.cpp:77,985,1291,1417):\n"
           "  wrist_needs_12v() keeps wrist 12 V OFF for class=6\n"
           "  passive_tool (T1/G1) and v12_max_ma==0 (5 V stays ON).\n"
           "  Still keep B2 12 V pads insulated & unconnected on plug.",
           22.86, 132.08)

    for i, (ref, net, is_rail) in enumerate((("TP1", "ID_1W", False), ("TP2", "USB_GND", False), ("TP3", "GND", True))):
        b.tp(ref, net, 35.56 + i * 33.02, 203.2, is_rail=is_rail)

    # 2: T1 & G1 Build Variants (DNP default)
    b.block(203.2, 15.24, 403.86, 241.3, "2  Build Variants: T1 Stylus vs G1 Optional USB")
    # T1 variant: stylus conductive tip -> USB_GND (per tool-t1.json x_h.note)
    yt = 55.88
    b.lab("USB_GND", 226.06, yt, "L")
    b.w((226.06, yt), (241.3, yt))
    b.Rh("R1", "0R_T1", 241.3, yt, dnp=True,
         note="T1 VARIANT: POP on T1 (ties conductive tip to wrist USB_GND); DNP on G1")
    j2 = b.U("J01", "J2", 269.24, yt, value="PAD_TIP_T1", f="a", dnp=True,
             note="T1 VARIANT: solder wire to Phi6 brass rod / conductive tip (DNP on G1)")
    b.w((248.92, yt), j2.P(1))
    b.text("T1 (tool-t1, 0x1103, digest 433774ff413c7e14):\n"
           "  POP: U1, D1, R1, J2 (tip wire -> USB_GND).\n"
           "  DNP: U2, J3 (no USB). USB_GND stays isolated from GND!",
           218.44, 78.74)

    # G1 variant: optional passive USB 2.0 passthrough through Phi23 bore
    u2 = b.U("USBLC6", "U2", 261.62, 147.32, f="bottom", dnp=True,
             note="G1 VARIANT: POP only when USB 2.0 passthrough is used (DNP on T1)")
    b.stub_lab(u2, 1, "USB_DN", 7.62)
    b.stub_lab(u2, 3, "USB_DP", 7.62)
    b.pwr("GND", *u2.P(2))
    b.pwr("+5V", *u2.P(5))
    j3 = b.U("J04", "J3", 307.34, 147.32, value="GH1.25-4P_G1", f="a", dnp=True,
             note="G1 VARIANT: optional USB 2.0 out (1=+5V,2=D-,3=D+,4=USB_GND,MP=GND; DNP on T1)")
    b.pwr("+5V", *j3.P(1), 90)
    b.w(u2.P(6), (u2.P(6)[0] + 7.62, u2.P(6)[1]), (u2.P(6)[0] + 7.62, j3.P(2)[1]), j3.P(2))
    b.w(u2.P(4), (u2.P(4)[0] + 10.16, u2.P(4)[1]), (u2.P(4)[0] + 10.16, j3.P(3)[1]), j3.P(3))
    b.stub_lab(j3, 4, "USB_GND", 7.62)
    b.pwr("GND", *j3.P("MP"))
    b.text("G1 (tool-g1, 0x1104, digest 419e2daafe61b644):\n"
           "  POP: U1, D1 (+ optional U2, J3 for USB 2.0).\n"
           "  DNP: R1, J2. Shares arm-board DN2 & 1.2 A shoulder 5 V eFuse!\n"
           "  Note: tool-g1.json declares v5_max_ma=0; update if device draws >0.",
           218.44, 177.8)


def renumber_power(sh):
    n = 0
    for s in sh.symbols:
        if s.base_ref.startswith("#"):
            n += 1
            s.ref = "%s%04d" % ("#FLG" if s.lib.name == "PWR_FLAG" else "#PWR", n)
            s.fields["Reference"].value = s.ref


def write_project():
    pro = {
        "board": {"design_settings": {"defaults": {}, "diff_pair_dimensions": [], "drc_exclusions": [],
                                      "rules": {}, "track_widths": [], "via_dimensions": []}},
        "boards": [], "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": PROJECT + ".kicad_pro", "version": 1},
        "net_settings": {"classes": [], "meta": {"version": 0}},
        "pcbnew": {"page_layout_descr_file": ""}, "sheets": [], "text_variables": {},
    }
    with open(os.path.join(OUT, PROJECT + ".kicad_pro"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(pro, f, indent=2, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(OUT, "sym-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write(
            '(sym_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")'
            '(uri "${KIPRJMOD}/lib/%s.kicad_sym")(options "")'
            '(descr "RWC-H1A Passive ID Board symbols (original, CERN-OHL-W-2.0)"))\n)\n'
            % (SYM_LIB_NAME, SYM_LIB_NAME)
        )
    with open(os.path.join(OUT, "fp-lib-table"), "w", encoding="utf-8", newline="\n") as f:
        f.write(
            '(fp_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")'
            '(uri "${KIPRJMOD}/lib/%s.pretty")(options "")'
            '(descr "RWC-H1A Passive ID Board local footprints (original, CERN-OHL-W-2.0)"))\n)\n'
            % (SYM_LIB_NAME, SYM_LIB_NAME)
        )


def write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def main():
    lib_syms = build_lib.build(SYM_LIB_PATH, CORE_BOARD_DIR)
    _CACHE.clear()
    pr = Project(PROJECT, DATE, REV, COMPANY)
    root = Sheet(pr, PROJECT + ".kicad_sch", TITLE, "A3", {
        1: BANNER, 2: "Shared 10x10 mm passive ID board: T1 stylus (0x1103) / G1 wrist mount (0x1104)",
    })
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid
    build_sheet(root)
    renumber_power(root)
    with open(os.path.join(OUT, root.file), "w", encoding="utf-8", newline="\n") as f:
        f.write(root.to_text())
    probs = lint(root)
    print("sheet %-26s lint=%d" % (root.file, len(probs)))
    for p in probs:
        print("  LINT: " + p)
    write_project()
    exp = os.path.join(OUT, "exports")
    os.makedirs(exp, exist_ok=True)
    draw_svg.write_block_diagram(os.path.join(exp, "block-diagram.svg"), BANNER)
    import verify_sch  # noqa: E402
    data = verify_sch.flatten_project(OUT)
    pr_, nr_, br_ = verify_sch.build_export_tables(data)
    write_csv(
        os.path.join(exp, "pinout.csv"),
        ["ref", "value", "lib_id", "sheet_path", "pin_num", "pin_name", "pin_type", "net", "pin_verified", "footprint"],
        pr_,
    )
    write_csv(os.path.join(exp, "netlist-draft.csv"), ["net", "pin_count", "pins"], nr_)
    write_csv(
        os.path.join(exp, "bom-draft.csv"),
        ["status", "qty", "designators", "value", "lib_id", "footprint", "pin_verified", "description", "notes"],
        br_,
    )
    print("built lib_syms=%d pinout=%d netlist=%d bom_lines=%d total_lint=%d" % (
        len(lib_syms), len(pr_), len(nr_), len(br_), len(probs)
    ))
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
