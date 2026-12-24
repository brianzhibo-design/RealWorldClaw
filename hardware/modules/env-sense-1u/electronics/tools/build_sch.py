#!/usr/bin/env python3
"""Generate RWC-MOD-ENV-1U (1U BME688 Magnetic Sensor) KiCad 10 schematic & CSV exports (stdlib only).

Matches:
  - hardware/modules/env-sense-1u/{module.json,bom.csv,README.md}
  - docs/specs/rwc-module-standard-v2-draft.zh.md (v2.0-draft.3: R-M1..R-M11, R-X3..R-X20)

Usage:
  python3 -B hardware/modules/env-sense-1u/electronics/tools/build_sch.py
  python3 -B hardware/modules/env-sense-1u/electronics/tools/build_sch.py --check
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
OUT = HERE.parent
REPO_ROOT = HERE.parents[4]
CORE_H_TOOLS = REPO_ROOT / "hardware" / "humanoid-a" / "electronics" / "core-board-h" / "tools"
CORE_BOARD_DIR = Path(os.environ.get("CORE_BOARD_DIR", str(REPO_ROOT / "hardware" / "core-board")))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(CORE_H_TOOLS) not in sys.path:
    sys.path.append(str(CORE_H_TOOLS))

import build_lib  # noqa: E402
import schgen  # noqa: E402
import verify_sch as core_verify_sch  # noqa: E402
from kicadlib import load_from_embedded, load_from_sym_lib  # noqa: E402
from schgen import Project, Sheet, lint  # noqa: E402

SCH_NS = uuid.UUID("92d6a4c1-5e8b-43f2-a709-3e1c84d5f102")
PROJECT = "env-sense-1u"
SYM_LIB_NAME = build_lib.LIB_NAME
DATE = "2026-12-24"
REV = "ENV1U-draft-0.1"
COMPANY = "RealWorldClaw"
TITLE = "RWC-MOD-ENV-1U (1U BME688 Sensor Module, v2.0-draft.3)"
BANNER = (
    "UNFABRICATED PROTOTYPE — NOT YET BUILT (<= Level 2; 0 Gerber/PnP)"
)

CATALOG = {
    "R": ("emb", "Device:R", "4.7k", "Resistor_SMD:R_0402_1005Metric", "verified-core-board-lib", "0402 SMD resistor"),
    "C0402": ("emb", "Device:C", "1uF", "Capacitor_SMD:C_0402_1005Metric", "verified-core-board-lib", "0402 X5R ceramic cap"),
    "C0603": ("emb", "Device:C", "10uF", "Capacitor_SMD:C_0603_1608Metric", "verified-core-board-lib", "0603 X5R bulk cap"),
    "TPD4E": ("emb", "Power_Protection:TPD4E05U06DQA", "TPD4E05U06DQAR", "Package_SON:USON-10_2.5x1.0mm_P0.5mm",
              "verified-core-board-lib", "4-ch 0.5 pF low-cap ESD array (SDA/SCL/ID per R-M9)"),
    "PAD8": ("loc", "RWC_V2_Pad_8P_B", "RWC_V2_8P_B", build_lib.PAD8_FP_ID,
             "verified-v2-spec", "RWC v2.0-draft.3 1U B-side 8-contact magnetic pad array (2x4 @ 2.54 mm)"),
    "DS28E07": ("loc", "DS28E07", "DS28E07P+", "Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm",
                "verified-datasheet", "1-Wire 128 B EEPROM TSOC-6 (96 B RWC-MOD-ENV-1U record + 32 B calib; R-M10/11)"),
    "LDO33": ("loc", "LP2985_33", "LP2985-33DBVR", "Package_TO_SOT_SMD:SOT-23-5",
              "verified-datasheet", "TI LP2985-33DBVR 3.3 V 150 mA LDO (16 V abs max input; SLVS522)"),
    "MBR0520": ("loc", "MBR0520LT1G", "MBR0520LT1G", "Diode_SMD:D_SOD-123",
                "verified-datasheet", "onsemi MBR0520LT1G 20 V 0.5 A reverse-current blocking Schottky (R-M2/R-M4)"),
    "SMF6V0": ("loc", "SMF6V0A", "SMF6V0A", "Diode_SMD:D_SOD-123F",
               "verified-datasheet", "Vishay SMF6V0A 6.0 V unidirectional VBUS TVS diode (R-M9)"),
    "LED": ("loc", "LED_0603", "LED_GRN", "LED_SMD:LED_0603_1608Metric",
            "verified-datasheet", "0603 green 3.3 V power indicator LED"),
    "HDR4": ("loc", "Conn_01x04_BME688", "HDR_1x4_BME688", build_lib.HDR4_FP_ID,
             "verified-module-bom", "1x4 2.54 mm vertical SMD header (7.2 mm standoff to elevated BME688 carrier)"),
    "BME688": ("loc", "BME688_Carrier_4P", "BME688_0x76", "",
               "verified-datasheet", "Off-board elevated Bosch BME688 I2C 0x76 carrier (12.0x9.6 mm; plugs onto J1)"),
}


class SB:
    def __init__(self, sh, sym_lib_path: Path):
        self.s = sh
        self._sym_lib_path = sym_lib_path
        self._cache: dict = {}

    def get_lib(self, k: str):
        if k not in self._cache:
            src, sid, *_ = CATALOG[k]
            self._cache[k] = (
                load_from_embedded(str(CORE_BOARD_DIR), sid)
                if src == "emb"
                else load_from_sym_lib(str(self._sym_lib_path), SYM_LIB_NAME, sid)
            )
        return self._cache[k]

    def get_power(self, name: str):
        k = "P:" + name
        if k not in self._cache:
            self._cache[k] = load_from_embedded(str(CORE_BOARD_DIR), "power:" + name)
        return self._cache[k]

    def add(self, k: str, ref: str, x: float, y: float, rot: int = 0, mirror=None,
            value: str | None = None, on_board: bool = True, note: str | None = None, f: str = "r"):
        _, _, dval, dfp, pv, desc = CATALOG[k]
        lib = self.get_lib(k)
        props = {"Pin_Verified": pv, "Description": desc}
        if note:
            props["Notes"] = note
        p = self.s.add(
            lib, ref, value or dval, x, y, rot, mirror, footprint=dfp,
            props=props, in_bom=True, on_board=on_board, dnp=False,
            datasheet=lib.props.get("Datasheet", ("",))[0],
        )
        {"r": p.fields_right, "l": p.fields_left, "a": p.fields_above, "b": p.fields_below}.get(
            f, lambda: p.fields_ic(f)
        )()
        return p

    def pwr(self, name: str, x: float, y: float, rot: int = 0):
        return self.s.power(self.get_power(name), x, y, rot, True)

    def w(self, *pts):
        self.s.wire(*pts)

    def lab(self, n: str, x: float, y: float, d: str = "R"):
        self.s.label(n, x, y, {"R": 0, "L": 180, "U": 90, "D": 270}[d])

    def nc(self, sym, pin):
        self.s.nc_pin(sym, pin)

    def stub_lab(self, sym, pin, n: str, ln: float = 7.62):
        x, y = sym.P(pin)
        dx, dy = sym.out(pin)
        ex, ey = round(x + dx * ln, 4), round(y + dy * ln, 4)
        self.w((x, y), (ex, ey))
        self.lab(n, ex, ey, {(1, 0): "R", (-1, 0): "L", (0, -1): "U", (0, 1): "D"}[(dx, dy)])

    def block(self, x0: float, y0: float, x1: float, y1: float, title: str):
        self.s.rect(x0, y0, x1, y1, True)
        self.s.text(title, x0 + 1.27, y0 + 1.27, 1.9, "left top", True)

    def text(self, s: str, x: float, y: float, sz: float = 1.27):
        for i, ln in enumerate(s.split("\n")):
            self.s.text(ln, x, y + i * 2.0 * sz, sz, "left top", False)


def build_sheet(sh, sym_lib_path: Path) -> None:
    b = SB(sh, sym_lib_path)

    # =========================================================================
    # Block 1: RWC v2.0-draft.3 8-Contact B-Side Interface & Power Protection
    # =========================================================================
    b.block(15.24, 15.24, 215.90, 160.02, "1  RWC v2 8-Contact B-Side Pads (P1), Protection (D1/D2/C1) & 3.3 V LDO (U1)")

    p1 = b.add(
        "PAD8", "P1", 40.64, 71.12, f="top",
        note="RWC v2.0-draft.3 1U B-side 2x4 @ 2.54 mm flush ENIG/hard-gold pads (no via-in-pad per R-X7)",
    )
    # Pin 1: VBUS -> right into protection chain (C1, D2, D1)
    vbus_y = p1.P(1)[1]  # 62.23
    b.w(p1.P(1), (86.36, vbus_y))
    b.lab("VBUS", 60.96, vbus_y, "U")
    b.pwr("PWR_FLAG", 63.50, vbus_y)

    # Pin 2: DET -> direct tie to GND (<= 1 ohm, zero series parts per R-M3 / R-X7)
    b.w(p1.P(2), (58.42, p1.P(2)[1]), (58.42, 104.14))
    # Pin 5: GND -> join DET & GND with PWR_FLAG
    b.w(p1.P(5), (58.42, p1.P(5)[1]))
    b.w((58.42, 104.14), (66.04, 104.14))
    b.pwr("GND", 58.42, 104.14)
    b.pwr("PWR_FLAG", 66.04, 104.14)

    # Pin 3: SDA, Pin 4: SCL, Pin 8: ID
    b.stub_lab(p1, 3, "I2C_SDA", 12.70)
    b.stub_lab(p1, 4, "I2C_SCL", 12.70)
    b.stub_lab(p1, 8, "ID_1W", 12.70)
    # Pin 6: AUX1 (NC), Pin 7: AUX2 (NC — ANALOG_IN forbidden)
    b.nc(p1, 6)
    b.nc(p1, 7)

    # Pre-blocker cap C1 (0.47 uF <= 1.0 uF per R-M5) on VBUS
    c1 = b.add("C0402", "C1", 73.66, 73.66, value="0.47uF", f="r",
               note="Pre-blocker cap <= 1.0 uF per R-M5 (matches module.json pre_blocker_cap_uf=0.47)")
    b.w((73.66, vbus_y), c1.P(1))
    b.pwr("GND", *c1.P(2))

    # Unidirectional 6.0 V TVS D2 (SMF6V0A, R-M9): pin 1 (K) up to VBUS, pin 2 (A) down to GND
    # rot=90 puts pin 2 (A, -3.81,0) at (0, +3.81) DOWN and pin 1 (K, +3.81,0) at (0, -3.81) UP!
    d2 = b.add("SMF6V0", "D2", 86.36, 73.66, rot=90, f="r",
               note="Unidirectional 6.0 V VBUS TVS (R-M9 +/-4 kV contact / +/-8 kV air)")
    b.w((86.36, vbus_y), d2.P(1))
    b.pwr("GND", *d2.P(2))

    # Reverse-current blocking Schottky D1 (MBR0520LT1G, R-M2/R-M4): rot=0 -> pin 2 (A) left, pin 1 (K) right
    d1 = b.add("MBR0520", "D1", 101.60, vbus_y, rot=0, f="a",
               note="Reverse-current blocking Schottky on VBUS (R-M2/R-M4)")
    b.w((86.36, vbus_y), d1.P(2))
    # D1 cathode -> VBUS_PROT -> C3 (1 uF) & U1 (LP2985-33 IN & ON/OFF)
    u1 = b.add("LDO33", "U1", 142.24, 64.77, f="top",
               note="3.3 V 150 mA LDO (16 V abs max input withstands SMF6V0A clamp)")
    b.w(d1.P(1), (124.46, vbus_y), u1.P(1))
    b.lab("VBUS_PROT", 114.30, vbus_y, "U")
    b.pwr("PWR_FLAG", 111.76, vbus_y)
    # Tie ON/OFF (pin 3) to VBUS_PROT
    b.w((124.46, vbus_y), (124.46, u1.P(3)[1]), u1.P(3))
    # Post-blocker LDO input cap C3 (1 uF)
    c3 = b.add("C0402", "C3", 119.38, 76.20, value="1uF", f="l",
               note="Post-blocker LDO input bypass (C3+C2+C4 = 12 uF <= 47 uF per R-M5)")
    b.w((119.38, vbus_y), c3.P(1))
    b.pwr("GND", *c3.P(2))

    # U1 GND & BYPASS (optional NC)
    b.pwr("GND", *u1.P(2))
    b.nc(u1, 4)

    # U1 OUT -> +3V3 rail -> C2 (10 uF) + C4 (1 uF) + R3 (1k) + LED1
    out_y = u1.P(5)[1]  # 62.23
    b.w(u1.P(5), (195.58, out_y))
    b.pwr("+3V3", 162.56, out_y, 180)
    c2 = b.add("C0603", "C2", 167.64, 76.20, value="10uF", f="r",
               note="LDO output bulk cap (total post-blocker 12 uF matches module.json input_cap_uf=12)")
    b.w((167.64, out_y), c2.P(1))
    b.pwr("GND", *c2.P(2))

    c4 = b.add("C0402", "C4", 180.34, 76.20, value="1uF", f="r",
               note="LDO output HF bypass cap")
    b.w((180.34, out_y), c4.P(1))
    b.pwr("GND", *c4.P(2))

    # Power indicator: R3 (1k) -> LED1 (0603 green) -> GND
    r3 = b.add("R", "R3", 195.58, 73.66, value="1k", f="r", note="3.3 V power indicator resistor (~1.3 mA)")
    b.w((195.58, out_y), r3.P(1))
    # LED1: rot=270 puts pin 2 (A, -3.81,0) UP at (0, -3.81) and pin 1 (K, +3.81,0) DOWN at (0, +3.81)!
    led1 = b.add("LED", "LED1", 195.58, 88.90, rot=270, f="r", note="3.3 V power indicator LED")
    b.w(r3.P(2), led1.P(2))
    b.lab("LED_A", 195.58, 81.28, "R")
    b.pwr("GND", *led1.P(1))

    b.text(
        "POWER BUDGET (v2.0-draft.3, R-M1..R-M9):\n"
        "  VBUS: 4.3-5.5 V | steady <= 35 mA, peak <= 55 mA (<< 700 mA R-C21)\n"
        "  Pre-blocker C1 = 0.47 uF (<= 1.0 uF R-M5)\n"
        "  Post-blocker C3+C2+C4 = 1 + 10 + 1 = 12 uF (<= 47 uF R-M5, no soft-start)\n"
        "  DET (P1.2) tied directly to GND (<= 1 ohm, zero series parts per R-M3).",
        22.86, 121.92,
    )

    # =========================================================================
    # Block 2: 1-Wire Identity EEPROM (U2) & 4-ch Signal ESD Array (D3)
    # =========================================================================
    b.block(15.24, 167.64, 215.90, 266.70, "2  1-Wire Identity EEPROM (U2 DS28E07P+) & Signal ESD (D3 TPD4E05U06DQAR)")

    u2 = b.add(
        "DS28E07", "U2", 63.50, 213.36, f="top",
        note="128 B standard-speed 1-Wire EEPROM (96 B RWC-MOD-ENV-1U identity + 32 B calib; NO module pull-up!)",
    )
    b.stub_lab(u2, 2, "ID_1W", 10.16)
    b.pwr("GND", *u2.P(1))
    for pin in (3, 4, 5, 6):
        b.nc(u2, pin)

    d3 = b.add(
        "TPD4E", "D3", 154.94, 213.36, f="top",
        note="4-ch 0.5 pF low-cap ESD array protecting SDA, SCL, and ID (R-M9; ch4 unused NC)",
    )
    b.stub_lab(d3, 1, "I2C_SDA", 10.16)
    b.stub_lab(d3, 2, "I2C_SCL", 10.16)
    b.pwr("GND", *d3.P(3))
    b.stub_lab(d3, 4, "ID_1W", 10.16)
    b.nc(d3, 5)
    for pin in (6, 7, 9, 10):
        b.nc(d3, pin)
    b.pwr("GND", *d3.P(8))

    b.text(
        "EEPROM IDENTITY (R-M10 / R-M11):\n"
        "  Model: RWC-MOD-ENV-1U | vendor_id=0xFFF0 | product_id=0x0101\n"
        "  Standard-speed 15.4 kbps DS28E07P+ (DS28E05 explicitly excluded).\n"
        "  Host provides 2.2 kOhm pull-up on ID; module keeps ID unpulled.",
        22.86, 236.22,
    )

    # =========================================================================
    # Block 3: Local I2C Pull-Ups (R1/R2) & Elevated BME688 Stack Interconnect
    # =========================================================================
    b.block(223.52, 15.24, 403.86, 241.30, "3  I2C Pull-Ups (R1/R2) & Elevated BME688 Sensor Carrier (J1 -> U3)")

    # R1 (4.7k on SDA), R2 (4.7k on SCL) to local +3V3
    r1 = b.add("R", "R1", 254.00, 48.26, value="4.7k", f="l", note="Local 3.3 V I2C SDA pull-up (R-M6)")
    b.pwr("+3V3", *r1.P(1), 180)
    b.w(r1.P(2), (254.00, 58.42))
    b.lab("I2C_SDA", 254.00, 58.42, "D")

    r2 = b.add("R", "R2", 279.40, 48.26, value="4.7k", f="r", note="Local 3.3 V I2C SCL pull-up (R-M6)")
    b.pwr("+3V3", *r2.P(1), 180)
    b.w(r2.P(2), (279.40, 58.42))
    b.lab("I2C_SCL", 279.40, 58.42, "D")

    # J1: 1x4 2.54 mm vertical SMD header on bottom 1U PCB
    j1 = b.add(
        "HDR4", "J1", 271.78, 106.68, f="top",
        note="1x4 2.54 mm vertical SMD header (7.2 mm thermal standoff to elevated BME688 carrier U3)",
    )
    b.w(j1.P(1), (256.54, j1.P(1)[1]))
    b.pwr("+3V3", 256.54, j1.P(1)[1], 180)
    b.w(j1.P(2), (256.54, j1.P(2)[1]))
    b.pwr("GND", 256.54, j1.P(2)[1])
    b.stub_lab(j1, 3, "I2C_SDA", 12.70)
    b.stub_lab(j1, 4, "I2C_SCL", 12.70)

    # U3: Off-board elevated BME688 carrier module (on_board=False, plugs onto J1)
    u3 = b.add(
        "BME688", "U3", 358.14, 106.68, on_board=False, f="top",
        note="Off-board elevated Bosch BME688 I2C 0x76 carrier (12.0x9.6 mm, Z=8.8 mm inside shell; plugs into J1)",
    )
    b.w(u3.P(1), (337.82, u3.P(1)[1]))
    b.pwr("+3V3", 337.82, u3.P(1)[1], 180)
    b.w(u3.P(2), (337.82, u3.P(2)[1]))
    b.pwr("GND", 337.82, u3.P(2)[1])
    b.stub_lab(u3, 3, "I2C_SDA", 12.70)
    b.stub_lab(u3, 4, "I2C_SCL", 12.70)

    b.text(
        "MECHANICAL & THERMAL ARCHITECTURE (env_sense_1u.py):\n"
        "  - Bottom PCB: 20.0 x 20.0 x 1.60 mm 2-layer FR-4 ENIG (R-X20 recess = 1.60 mm)\n"
        "  - F.Cu (mating face): ONLY flush 2x4 pads P1 (no protruding parts, no via-in-pad)\n"
        "  - B.Cu (inside 1U shell): U1/U2/D1-D3/C1-C4/R1-R3/LED1/J1 strictly clear of:\n"
        "      * M1/M2 Phi 6.20 mm magnet holes @ (10.0, 3.8) & (10.0, 16.2) [C-cradles Phi 8.70]\n"
        "      * DP1 Phi 2.15 mm @ (17.0, 10.0) & DP2 3.90x3.30 mm slot @ (3.0, 10.0)\n"
        "      * MH1/MH2 Phi 3.20 mm M3 holes @ (16.5, 3.5) & (3.5, 16.5)\n"
        "  - U3 (BME688 0x76) sits 7.20 mm above LDO/ESD inside passive chimney (silicone-free epoxy!).\n\n"
        "HONEST STATUS:\n"
        "  UNFABRICATED PROTOTYPE — NOT YET BUILT (Maturity <= Level 2).\n"
        "  ZERO Gerber/drill/PnP files committed; never fabricated or bench-tested.",
        231.14, 144.78,
    )


def renumber_power(sh) -> None:
    n = 0
    for s in sh.symbols:
        if s.base_ref.startswith("#"):
            n += 1
            s.ref = "%s%04d" % ("#FLG" if s.lib.name == "PWR_FLAG" else "#PWR", n)
            s.fields["Reference"].value = s.ref


def write_project(out_dir: Path) -> None:
    pro = {
        "board": {
            "design_settings": {
                "defaults": {},
                "diff_pair_dimensions": [],
                "drc_exclusions": [],
                "rules": {},
                "track_widths": [],
                "via_dimensions": [],
            }
        },
        "boards": [],
        "libraries": {"pinned_footprint_libs": [], "pinned_symbol_libs": []},
        "meta": {"filename": f"{PROJECT}.kicad_pro", "version": 1},
        "net_settings": {"classes": [], "meta": {"version": 0}},
        "pcbnew": {"page_layout_descr_file": ""},
        "sheets": [],
        "text_variables": {},
    }
    (out_dir / f"{PROJECT}.kicad_pro").write_text(
        json.dumps(pro, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    (out_dir / "sym-lib-table").write_text(
        '(sym_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")'
        '(uri "${KIPRJMOD}/lib/%s.kicad_sym")(options "")'
        '(descr "RWC-MOD-ENV-1U local symbols (original, CERN-OHL-W-2.0)"))\n)\n'
        % (SYM_LIB_NAME, SYM_LIB_NAME),
        encoding="utf-8",
        newline="\n",
    )
    (out_dir / "fp-lib-table").write_text(
        '(fp_lib_table\n  (version 7)\n  (lib (name "%s")(type "KiCad")'
        '(uri "${KIPRJMOD}/lib/%s.pretty")(options "")'
        '(descr "RWC-MOD-ENV-1U local footprints (original, CERN-OHL-W-2.0)"))\n)\n'
        % (SYM_LIB_NAME, SYM_LIB_NAME),
        encoding="utf-8",
        newline="\n",
    )


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def generate_into(out_dir: Path) -> int:
    schgen.NS = SCH_NS
    sym_lib_path = out_dir / "lib" / f"{SYM_LIB_NAME}.kicad_sym"
    lib_syms = build_lib.build(sym_lib_path)

    pr = Project(PROJECT, DATE, REV, COMPANY)
    root = Sheet(
        pr,
        f"{PROJECT}.kicad_sch",
        TITLE,
        "A3",
        {
            1: BANNER,
            2: "1U 20x20 mm | BME688 0x76 + DS28E07P+ + LP2985-33 | 35/55 mA",
        },
    )
    pr.root = root
    pr.paths[root.file] = "/" + root.uuid
    build_sheet(root, sym_lib_path)
    renumber_power(root)

    (out_dir / root.file).write_text(root.to_text(), encoding="utf-8", newline="\n")
    probs = lint(root)
    write_project(out_dir)

    exp = out_dir / "exports"
    exp.mkdir(parents=True, exist_ok=True)
    core_verify_sch.ROOT_SCH = f"{PROJECT}.kicad_sch"
    data = core_verify_sch.flatten_project(str(out_dir))
    pr_, nr_, br_ = core_verify_sch.build_export_tables(data)
    write_csv(
        exp / "pinout.csv",
        ["ref", "value", "lib_id", "sheet_path", "pin_num", "pin_name", "pin_type", "net", "pin_verified", "footprint"],
        pr_,
    )
    write_csv(exp / "netlist-draft.csv", ["net", "pin_count", "pins"], nr_)
    write_csv(
        exp / "bom-draft.csv",
        ["status", "qty", "designators", "value", "lib_id", "footprint", "pin_verified", "description", "notes"],
        br_,
    )
    print(
        f"env-sense-1u sch: lib_syms={len(lib_syms)} pinout={len(pr_)} "
        f"nets={len(nr_)} bom_lines={len(br_)} lint={len(probs)}"
    )
    for p in probs:
        print(f"  LINT: {p}", file=sys.stderr)
    return 1 if probs else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify committed schematic & exports match deterministic build")
    args = parser.parse_args(argv)

    if args.check:
        with tempfile.TemporaryDirectory(prefix="rwc-env1u-sch-") as tmp:
            tp = Path(tmp)
            rc = generate_into(tp)
            if rc != 0:
                return rc
            rel_files = [
                f"{PROJECT}.kicad_pro",
                f"{PROJECT}.kicad_sch",
                "sym-lib-table",
                "fp-lib-table",
                f"lib/{SYM_LIB_NAME}.kicad_sym",
                f"lib/{SYM_LIB_NAME}.pretty/{build_lib.PAD8_FP_NAME}.kicad_mod",
                f"lib/{SYM_LIB_NAME}.pretty/{build_lib.HDR4_FP_NAME}.kicad_mod",
                "lib/README.md",
                "exports/pinout.csv",
                "exports/netlist-draft.csv",
                "exports/bom-draft.csv",
            ]
            ok = True
            for rel in rel_files:
                a = OUT / rel
                b = tp / rel
                if not a.exists() or a.read_bytes() != b.read_bytes():
                    print(f"MISMATCH: {rel}", file=sys.stderr)
                    ok = False
            return 0 if ok else 1

    return generate_into(OUT)


if __name__ == "__main__":
    raise SystemExit(main())
