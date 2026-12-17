"""Generate RWC-H1A Hand V1 Suction Board KiCad 10 minimal schematic draft (stdlib only)."""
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

schgen.NS = uuid.UUID("4e81f2b7-3d64-58c1-9a25-7b4f1d3e6a29")
OUT = os.path.normpath(os.path.join(HERE, ".."))
CORE_BOARD_DIR = os.environ.get(
    "CORE_BOARD_DIR", os.path.normpath(os.path.join(OUT, "..", "..", "..", "core-board"))
)
SYM_LIB_PATH = os.path.join(OUT, "lib", "RWC_Hand_V1.kicad_sym")
PROJECT, SYM_LIB_NAME, DATE, REV, COMPANY = "hand-v1-board", "RWC_Hand_V1", "2026-12-18", "V1-draft-0.1", "RealWorldClaw"
TITLE = "RealWorldClaw RWC-H1A Hand V1 Suction Board (Smart I2C 0x40)"
BANNER = (
    "DRAFT — KiCad ERC NOT RUN; KiCad 10+ required; "
    "NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize."
)

CATALOG = {
    "R": ("emb", "Device:R", "10k", "Resistor_SMD:R_0402_1005Metric", "verified-core-board-lib", "Resistor"),
    "C": ("emb", "Device:C", "100n", "Capacitor_SMD:C_0402_1005Metric", "verified-core-board-lib", "Capacitor"),
    "L": ("emb", "Device:L", "2.2uH", "Inductor_SMD:L_1008_2520Metric", "verified-core-board-lib", "3.3 V buck inductor"),
    "TP": ("emb", "Connector:TestPoint", "TP", "TestPoint:TestPoint_Pad_D1.0mm", "verified-core-board-lib", "Test pad"),
    "HOLE": ("emb", "Mechanical:MountingHole_Pad", "M2_TBD", "TBD_VERIFY_BEFORE_LAYOUT",
             "verified-core-board-lib", "Placeholder mounting hole (04-101/102 CAD TBD, NC)"),
    "SMF5V": ("emb", "Diode:SMF5V0A", "SMF5.0A", "Diode_SMD:D_SOD-123F", "verified-core-board-lib", "5 V TVS diode"),
    "ESD5Z": ("emb", "Diode:ESD5Zxx", "ESD5Z6.0T1G", "Diode_SMD:D_SOD-523", "verified-core-board-lib", "6 V ESD diode"),
    "TLV62569": ("emb", "Regulator_Switching:TLV62569DBV", "TLV62569DBVR",
                 "Package_TO_SOT_SMD:SOT-23-5", "verified-core-board-lib", "5 V to 3.33 V 2 A buck"),
    "INA219": ("emb", "Sensor_Energy:INA219AxDCN", "INA219AIDCNR",
               "Package_TO_SOT_SMD:SOT-23-8", "verified-core-board-lib",
               "12 V pump high-side current monitor (private I2C 0x45)"),
    "SMF15": ("loc", "SMF15A", "SMF15A (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT", "TBD-PINOUT", "15 V TVS diode"),
    "DS28E07": ("loc", "DS28E07", "DS28E07 (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
                "TBD-PINOUT", "1-Wire EEPROM (hand-v1 VID=1 PID=4354 port_kind=4)"),
    "MCU": ("loc", "MCU_SMART_I2C", "MCU_0x40 (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
            "TBD-PINOUT", "Smart-module MCU (I2C 0x40, 500 ms WDT; part & fw TBD)"),
    "VAC": ("loc", "PRESS_VAC_SENSOR", "VAC_SNS (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
            "TBD-PINOUT", "Gauge vacuum sensor -100..0 kPa (XGZP6847A-class; part TBD)"),
    "NMOS": ("loc", "NMOS_PWR", "NMOS_3A (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
             "TBD-PINOUT", "Logic-level N-MOSFET >=3 A >=30 V (e.g. AO3400A; part TBD)"),
    "DFLY": ("loc", "D_FLYBACK", "SS34 (TBD-PINOUT)", "TBD_VERIFY_BEFORE_LAYOUT",
             "TBD-PINOUT", "Schottky flyback diode >=3 A >=40 V (part TBD)"),
    "J02": ("loc", "Conn_01x02", "PH2.0-2P", "TBD_VERIFY_BEFORE_LAYOUT",
            "generic-connector-draft", "2-pin connector (pump / NO valve / NTC)"),
    "J04": ("loc", "Conn_01x04", "GH1.25-4P", "TBD_VERIFY_BEFORE_LAYOUT",
            "generic-connector-draft", "GH1.25-4P SWD debug/flash header"),
    "J2X3": ("loc", "Conn_02x03", "Mini-Fit_Jr_6P", "TBD_VERIFY_BEFORE_LAYOUT",
             "generic-connector-draft", "Mini-Fit Jr. 6P wrist power (matches JB1)"),
    "J08": ("loc", "Conn_01x08", "GH1.25-8P", "TBD_VERIFY_BEFORE_LAYOUT",
            "generic-connector-draft", "GH1.25-8P wrist signal (matches JB2)"),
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
        _CACHE[k] = (
            load_from_sym_lib(SYM_LIB_PATH, SYM_LIB_NAME, "+12V")
            if name == "+12V"
            else load_from_embedded(CORE_BOARD_DIR, "power:" + name)
        )
    return _CACHE[k]


class SB:
    def __init__(self, sh):
        self.s = sh

    def _add(self, k, ref, x, y, rot=0, mirror=None, value=None, footprint=None,
             in_bom=True, dnp=False, note=None, f="r"):
        _, _, dval, dfp, pv, desc = CATALOG[k]
        lib = get_lib(k)
        props = {"Pin_Verified": pv, "Description": desc}
        if note:
            props["Notes"] = note
        p = self.s.add(
            lib, ref, value or dval, x, y, rot, mirror, footprint=footprint or dfp,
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

    def Rv(self, ref, val, x, yt, f="r", note=None, footprint=None):
        return self._add("R", ref, x, yt + 3.81, 0, value=val, footprint=footprint, note=note, f=f)

    def Rh(self, ref, val, xl, y, f="a", note=None, footprint=None):
        return self._add("R", ref, xl + 3.81, y, 90, value=val, footprint=footprint, note=note, f=f)

    def Cv(self, ref, val, x, yt, f="r", note=None, footprint=None):
        return self._add("C", ref, x, yt + 3.81, 0, value=val, footprint=footprint, note=note, f=f)

    def Dv(self, k, ref, x, yt, f="r", note=None):
        return self._add(k, ref, x, yt + 3.81, 270, note=note, f=f)

    def pwr(self, name, x, y, rot=0):
        return self.s.power(get_power(name), x, y, rot, True)

    def v12(self, x, y, r=0):
        return self.pwr("+12V", x, y, r)

    def v5(self, x, y, r=0):
        return self.pwr("+5V", x, y, r)

    def v33(self, x, y, r=0):
        return self.pwr("+3V3", x, y, r)

    def gnd(self, x, y, r=0):
        return self.pwr("GND", x, y, r)

    def flag(self, x, y):
        return self.pwr("PWR_FLAG", x, y, 0)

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
    # 1: Wrist Input, ESD & DS28E07
    b.block(15.24, 15.24, 195.58, 190.5, "1  Wrist Port (JB1/JB2), ESD & DS28E07")
    j1a = b.U("J2X3", "J1A", 30.48, 40.64, mirror="y", value="Mini-Fit_6P_V1", f="a",
              note="From V1 wrist B-side JB1 (add harness row to cables.csv for V1 option kit)")
    for pin in (1, 2):
        b.w(j1a.P(pin), (j1a.P(pin)[0] + 7.62, j1a.P(pin)[1]))
    b.w((j1a.P(1)[0] + 7.62, j1a.P(1)[1]), (j1a.P(2)[0] + 7.62, j1a.P(2)[1]))
    b.w((j1a.P(1)[0] + 7.62, j1a.P(1)[1]), (91.44, j1a.P(1)[1]))
    b.v12(48.26, j1a.P(1)[1])
    b.flag(50.8, j1a.P(1)[1])
    b.Dv("SMF15", "D1", 55.88, j1a.P(1)[1])
    b.gnd(55.88, j1a.P(1)[1] + 7.62)
    b.Cv("C1", "22u/25V", 68.58, j1a.P(1)[1], footprint="Capacitor_SMD:C_1206_3216Metric",
         note="32.1 uF total leaves margin under 47 uF hand-v1 manifest limit")
    b.gnd(68.58, j1a.P(1)[1] + 7.62)
    b.Cv("C2", "10u/25V", 81.28, j1a.P(1)[1], footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(81.28, j1a.P(1)[1] + 7.62)
    b.Cv("C3", "100n", 91.44, j1a.P(1)[1])
    b.gnd(91.44, j1a.P(1)[1] + 7.62)

    y5 = 60.96
    b.w(j1a.P(3), (48.26, j1a.P(3)[1]), (48.26, y5), (86.36, y5))
    b.v5(50.8, y5)
    b.flag(53.34, y5)
    b.Dv("SMF5V", "D2", 58.42, y5)
    b.gnd(58.42, y5 + 7.62)
    b.Cv("C4", "10u", 71.12, y5, footprint="Capacitor_SMD:C_0603_1608Metric")
    b.gnd(71.12, y5 + 7.62)
    b.Cv("C5", "100n", 83.82, y5)
    b.gnd(83.82, y5 + 7.62)

    for pin in (4, 5, 6):
        b.w(j1a.P(pin), (j1a.P(pin)[0] + 7.62, j1a.P(pin)[1]))
    b.w((j1a.P(4)[0] + 7.62, j1a.P(4)[1]), (j1a.P(6)[0] + 7.62, j1a.P(6)[1]))
    b.gnd(j1a.P(6)[0] + 7.62, j1a.P(6)[1])
    b.w((j1a.P(6)[0] + 7.62, j1a.P(6)[1]), (j1a.P(6)[0] + 10.16, j1a.P(6)[1]))
    b.flag(j1a.P(6)[0] + 10.16, j1a.P(6)[1])

    j1b = b.U("J08", "J1B", 30.48, 104.14, mirror="y", value="GH1.25-8P_V1", f="a",
              note="From V1 wrist B-side JB2 1:1 (USB, BUS, SPARE unused -> NC)")
    for pin in (1, 2, 3, 4, 8):
        b.nc(j1b, pin)
    for pin, net in ((5, "ID_1W"), (6, "I2C_SDA"), (7, "I2C_SCL")):
        b.stub_lab(j1b, pin, net, 7.62)

    for i, (ref, net) in enumerate((("D3", "ID_1W"), ("D4", "I2C_SDA"), ("D7", "I2C_SCL"))):
        x = 81.28 + i * 25.4
        b.Dv("ESD5Z", ref, x, 104.14, note=net + " ESD")
        b.lab(net, x, 104.14, "U")
        b.gnd(x, 111.76)

    u2 = b.U("DS28E07", "U2", 154.94, 48.26,
             note="hand-v1: VID=1 PID=4354 port_kind=4 flags=0x0E i2c=0x40 digest=228e08cb658bbc21")
    b.stub_lab(u2, 1, "ID_1W")
    b.gnd(*u2.P(2))

    b.text("Smart module (flags=0x0E, host I2C 0x40).\n"
           "Manifest: 5 V 60/100 mA, 12 V 500/900 mA, <=47 uF.\n"
           "Wrist B-side port-boards-ab UB2 must stay DNP.\n"
           "V1 MCU firmware is NOT YET in the repository.", 20.32, 160.02)

    # 2: 5 V -> 3.3 V Buck (TLV62569)
    b.block(15.24, 195.58, 195.58, 368.3, "2  5 V -> 3.3 V Buck (TLV62569)")
    u3 = b.U("TLV62569", "U3", 73.66, 241.3)
    b.v5(40.64, u3.P(4)[1])
    b.w((40.64, u3.P(4)[1]), u3.P(4))
    b.Cv("C6", "4.7u", 48.26, u3.P(4)[1], footprint="Capacitor_SMD:C_0603_1608Metric")
    b.gnd(48.26, u3.P(4)[1] + 7.62)
    b.w(u3.P(1), (60.96, u3.P(1)[1]), (60.96, u3.P(4)[1]))
    b.gnd(*u3.P(2))
    l1 = b.U("L", "L1", 88.9, u3.P(3)[1], 90, value="2.2uH", f="a")
    b.w(u3.P(3), l1.P(1))
    b.w(l1.P(2), (129.54, u3.P(3)[1]))
    b.Rv("R1", "100k", 101.6, u3.P(3)[1])
    b.Rv("R2", "22k", 101.6, u3.P(3)[1] + 7.62)
    b.gnd(101.6, u3.P(3)[1] + 15.24)
    b.w(u3.P(5), (86.36, u3.P(5)[1]), (86.36, u3.P(3)[1] + 7.62), (101.6, u3.P(3)[1] + 7.62))
    b.Cv("C7", "22u", 111.76, u3.P(3)[1], footprint="Capacitor_SMD:C_0805_2012Metric")
    b.gnd(111.76, u3.P(3)[1] + 7.62)
    b.Cv("C8", "100n", 121.92, u3.P(3)[1])
    b.gnd(121.92, u3.P(3)[1] + 7.62)
    b.flag(127.0, u3.P(3)[1])
    b.v33(129.54, u3.P(3)[1])
    b.text("V_3V3 = 3.33 V, max 2 A.\n"
           "Powers MCU U4, INA219 U5, and vacuum sensor U6.\n"
           "(Optional kit: V1 harnesses are not yet in cables.csv.)", 22.86, 289.56)

    # 3: Smart MCU (0x40), SWD, Vacuum Sensor & Pump NTC
    b.block(200.66, 15.24, 386.08, 368.3, "3  Smart MCU (0x40), Vacuum Sensor & NTC")
    u4 = b.U("MCU", "U4", 292.1, 86.36,
             note="I2C slave 0x40, 500 ms WDT (0x07/0x08), STOP=0x05<-0x02; model & fw TBD")
    b.stub_lab(u4, 1, "I2C_SCL", 7.62)
    b.stub_lab(u4, 2, "I2C_SDA", 7.62)
    b.stub_lab(u4, 3, "MCU_NRST", 7.62)
    b.stub_lab(u4, 4, "SWDIO", 7.62)
    b.stub_lab(u4, 5, "SWCLK", 7.62)
    b.stub_lab(u4, 6, "ADC_VAC", 7.62)
    b.stub_lab(u4, 7, "ADC_NTC", 7.62)
    b.stub_lab(u4, 8, "PUMP_EN", 7.62)
    b.stub_lab(u4, 9, "VALVE_EN", 7.62)
    b.stub_lab(u4, 10, "LOC_SCL", 7.62)
    b.stub_lab(u4, 11, "LOC_SDA", 7.62)
    b.nc(u4, 12)
    b.v33(*u4.P(13))
    b.Cv("C9", "100n", 314.96, 58.42)
    b.v33(314.96, 58.42)
    b.gnd(314.96, 66.04)
    b.gnd(*u4.P(14))

    # NRST RC
    b.Rv("R3", "10k", 220.98, 121.92)
    b.v33(220.98, 121.92)
    b.Cv("C10", "100n", 220.98, 129.54)
    b.gnd(220.98, 137.16)
    b.lab("MCU_NRST", 220.98, 129.54, "L")

    # Private I2C pull-ups (LOC_SDA/SCL -> INA219 0x45, separate from host I2C)
    b.Rv("R4", "4.7k", 345.44, 121.92, note="Private I2C pull-up (isolated from host bus)")
    b.v33(345.44, 121.92)
    b.lab("LOC_SCL", 345.44, 129.54, "D")
    b.Rv("R5", "4.7k", 363.22, 121.92)
    b.v33(363.22, 121.92)
    b.lab("LOC_SDA", 363.22, 129.54, "D")

    # J5: SWD debug/flash
    j5 = b.U("J04", "J5", 226.06, 177.8, mirror="y", value="GH1.25-4P_SWD", f="a",
             note="SWD debug/flash header (1=+3V3, 2=SWDIO, 3=SWCLK, 4=GND)")
    b.v33(*j5.P(1), 270)
    b.stub_lab(j5, 2, "SWDIO", 7.62)
    b.stub_lab(j5, 3, "SWCLK", 7.62)
    b.gnd(*j5.P(4), 270)

    # U6: Vacuum pressure sensor (-100..0 kPa gauge)
    u6 = b.U("VAC", "U6", 317.5, 185.42,
             note="Gauge vacuum sensor -100..0 kPa (target -70..-10 kPa; model TBD)")
    b.v33(*u6.P(1), 90)
    b.gnd(*u6.P(2), 270)
    b.w(u6.P(3), (345.44, u6.P(3)[1]))
    b.Cv("C11", "100n", 337.82, u6.P(3)[1])
    b.gnd(337.82, u6.P(3)[1] + 7.62)
    b.lab("ADC_VAC", 345.44, u6.P(3)[1], "R")

    # J4: Pump motor NTC (10 k beta=3950) -> prop[3] temp (max 60 C)
    j4 = b.U("J02", "J4", 226.06, 254.0, mirror="y", value="GH1.25-2P_NTC", f="a",
             note="10 k NTC near 370 pump motor (hand-v1 prop[3] temp, pump_temp_max=60 C)")
    yn = j4.P(1)[1]
    b.w(j4.P(1), (269.24, yn))
    b.Rv("R6", "10k", 243.84, yn - 7.62, note="1% NTC divider pull-up")
    b.v33(243.84, yn - 7.62)
    b.Cv("C12", "100n", 254.0, yn)
    b.gnd(254.0, yn + 7.62)
    b.Dv("ESD5Z", "D8", 264.16, yn)
    b.gnd(264.16, yn + 7.62)
    b.lab("ADC_NTC", 269.24, yn, "R")
    b.gnd(*j4.P(2), 270)

    b.text("Register notes (PR-001 6.4.2):\n"
           "  0x03 STATUS (bit4 EVT)  0x05 CONTROL (0x02=STOP)\n"
           "  0x07 WDT_TIMEOUT=50 (500 ms)  0x08 HEARTBEAT=1 (100 ms)\n"
           "  0x40 event index (differs from v2 EVT_POP; clear EVT after read)\n"
           "  0x80..0x93 5x float32 props (vac, holding, pump_on, temp, mA).",
           210.82, 297.18)

    # 4: Pump Current Sense (INA219), Pump & NO Valve Drives + Flyback
    b.block(391.16, 15.24, 578.76, 368.3, "4  INA219, 12 V Pump & NO Valve Drives + Flyback")
    # High-side 0.1 ohm shunt -> PUMP_V12 (valve taken from +12V BEFORE shunt!)
    ys = 48.26
    b.v12(406.4, ys)
    b.w((406.4, ys), (421.64, ys))
    b.Rh("R7", "0.1", 421.64, ys, footprint="Resistor_SMD:R_2512_6332Metric",
         note="1% 1 W pump shunt (900 mA -> 90 mV, 81 mW; valve is ahead of shunt)")
    b.w((429.26, ys), (447.04, ys))
    b.lab("PUMP_V12", 447.04, ys, "R")

    u5 = b.U("INA219", "U5", 502.92, 60.96,
             note="Private I2C 0x45 (A0=A1=+3V3); measures 12 V pump current (0..2 A, limit 900 mA)")
    b.w((414.02, ys), (414.02, u5.P(1)[1]), u5.P(1))
    b.w((436.88, ys), (436.88, u5.P(2)[1]), u5.P(2))
    b.gnd(*u5.P(3))
    b.v33(*u5.P(4))
    b.stub_lab(u5, 5, "LOC_SCL", 7.62)
    b.stub_lab(u5, 6, "LOC_SDA", 7.62)
    b.v33(*u5.P(7), 270)
    b.v33(*u5.P(8), 270)

    # Pump drive: J2 (370 12 V pump), D5 flyback (PUMP_SW -> PUMP_V12), Q1 NMOS (100k PD)
    j2 = b.U("J02", "J2", 548.64, 127.0, value="PH2.0-2P_PUMP", f="a",
             note="12 V 370 diaphragm vacuum pump (1=PUMP_V12, 2=PUMP_SW)")
    b.stub_lab(j2, 1, "PUMP_V12", 10.16)
    b.stub_lab(j2, 2, "PUMP_SW", 10.16)
    d5 = b.U("DFLY", "D5", 510.54, 127.0, f="l", note="Pump flyback diode (K->PUMP_V12, A->PUMP_SW)")
    b.stub_lab(d5, 1, "PUMP_V12", 5.08)
    b.stub_lab(d5, 2, "PUMP_SW", 5.08)
    q1 = b.U("NMOS", "Q1", 457.2, 134.62, f="r", note="Low-side pump switch (OFF on reset via R9)")
    b.stub_lab(q1, 2, "PUMP_SW", 5.08)
    b.gnd(*q1.P(3))
    yq1 = q1.P(1)[1]
    b.Rh("R8", "100", 434.34, yq1, note="Gate damping")
    b.w((441.96, yq1), q1.P(1))
    b.w((419.1, yq1), (434.34, yq1))
    b.Rv("R9", "100k", 426.72, yq1, note="Keep pump OFF during MCU reset")
    b.gnd(426.72, yq1 + 7.62)
    b.lab("PUMP_EN", 419.1, yq1, "L")

    # Valve drive: J3 (12 V 2/3-way NORMALLY-OPEN to atmosphere!), D6 flyback, Q2 NMOS (100k PD)
    j3 = b.U("J02", "J3", 548.64, 208.28, value="PH2.0-2P_VALVE_NO", f="a",
             note="12 V 2/3-way NORMALLY-OPEN valve (vents on 12 V loss / E-stop; 1=+12V, 2=VALVE_SW)")
    b.v12(*j3.P(1), 90)
    b.stub_lab(j3, 2, "VALVE_SW", 10.16)
    d6 = b.U("DFLY", "D6", 510.54, 208.28, f="l", note="Valve flyback diode (K->+12V, A->VALVE_SW)")
    b.v12(*d6.P(1))
    b.stub_lab(d6, 2, "VALVE_SW", 5.08)
    q2 = b.U("NMOS", "Q2", 457.2, 215.9, f="r",
             note="Low-side NO-valve switch (de-energized=VENT on reset via R11)")
    b.stub_lab(q2, 2, "VALVE_SW", 5.08)
    b.gnd(*q2.P(3))
    yq2 = q2.P(1)[1]
    b.Rh("R10", "100", 434.34, yq2, note="Gate damping")
    b.w((441.96, yq2), q2.P(1))
    b.w((419.1, yq2), (434.34, yq2))
    b.Rv("R11", "100k", 426.72, yq2, note="Keep NO valve de-energized (vented) on reset")
    b.gnd(426.72, yq2 + 7.62)
    b.lab("VALVE_EN", 419.1, yq2, "L")

    b.text("FAIL-SAFE VENT (hand-v1.json safe_state):\n"
           "  Valve is 2/3-way NORMALLY-OPEN to atmosphere.\n"
           "  On 12 V loss, E-stop, or MCU reset, Q2 turns OFF -> vents!\n"
           "  Holding vacuum without power needs check valve + NC vent (not fitted).",
           398.78, 256.54)

    for i, ref in enumerate(("H1", "H2")):
        hm = b.U("HOLE", ref, 408.94 + i * 38.1, 297.18, value="M2_TBD", f="r", in_bom=False,
                 note="Placeholder: finalize outline & holes vs 04-101/102 CAD")
        b.nc(hm, 1)

    for i, (ref, net, is_rail) in enumerate((
        ("TP1", "+12V", True), ("TP2", "+5V", True), ("TP3", "+3V3", True),
        ("TP4", "PUMP_V12", False), ("TP5", "ADC_VAC", False), ("TP6", "GND", True),
    )):
        b.tp(ref, net, 408.94 + i * 25.4, 327.66, is_rail=is_rail)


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
            '(descr "RWC-H1A Hand V1 Board draft symbols"))\n)\n' % (SYM_LIB_NAME, SYM_LIB_NAME)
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
    root = Sheet(pr, PROJECT + ".kicad_sch", TITLE, "A2", {
        1: BANNER, 2: "Smart I2C 0x40 MCU + 12 V 370 pump + NO 2/3 valve + INA219 + vacuum sensor + NTC",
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
