"""Check the exported netlist against the intended connectivity, net by net.

Usage: python3 tools/verify_nets.py path/to/core-board.net

Every net listed here must exist with exactly these pins (no more, no fewer).
The intent is written out independently of build.py so a layout slip shows up.
"""
import sys

from netcheck import load_netlist


def port(k):
    def pins(*items):
        """'*U01.6' is a port-local reference (U101/U201/U301); 'U13.7' is global."""
        out = set()
        for it in items:
            ref, pin = it.split(".")
            if ref.startswith("*"):
                ref = "%s%d%02d" % (ref[1], k, int(ref[2:]))
            out.add((ref, pin))
        return out

    nets = {
        "P%d switch out" % k: pins("*U01.6", "*C02.1", "*R04.1", "*U02.1"),
        "P%d VBUS_P" % k: pins("*R04.2", "*U02.2", "*R05.1", "*D01.1", "*J01.1"),
        "P%d ILIM" % k: pins("*U01.5", "*R01.1"),
        "P%d PWR_ON" % k: pins("*U01.3", "*R02.1", "*U05.5", "U13.%d" % {1: 7, 2: 13, 3: 18}[k]),
        "P%d FLT" % k: pins("*U01.4", "*R03.2", "U13.%d" % {1: 8, 2: 14, 3: 19}[k]),
        "P%d DET" % k: pins("*R06.2", "*C03.1", "*D02.1", "*J01.2", "*U04.6"),
        "P%d DET_OK" % k: pins("*U04.4", "*U05.2", "*U03.1", "U13.%d" % {1: 6, 2: 11, 3: 17}[k]),
        "P%d SET" % k: pins("*U05.1", "*R08.1", "U13.%d" % {1: 4, 2: 9, 3: 15}[k]),
        "P%d KEEP" % k: pins("*U03.2", "*R07.1", "U13.%d" % {1: 5, 2: 10, 3: 16}[k]),
        "P%d CLR" % k: pins("*U03.4", "*U05.6"),
        "P%d AUX_OE" % k: pins("*U05.3", "*U06.1", "*U07.1"),
        "P%d AUX1 core" % k: pins("*R09.1", "U1.%d" % {1: 4, 2: 5, 3: 6}[k]),
        "P%d AUX2 core" % k: pins("*R10.1", "U1.%d" % {1: 39, 2: 38, 3: 7}[k]),
        "P%d AUX1 mid" % k: pins("*R09.2", "*U06.2"),
        "P%d AUX2 mid" % k: pins("*R10.2", "*U07.2"),
        "P%d AUX1_C" % k: pins("*U06.4", "*J01.6", "*U09.4"),
        "P%d AUX2_C" % k: pins("*U07.4", "*J01.7", "*U09.5"),
        "P%d SDA" % k: pins("*J01.3", "*U09.1", "U14.%d" % {1: 4, 2: 6, 3: 9}[k]),
        "P%d SCL" % k: pins("*J01.4", "*U09.2", "U14.%d" % {1: 5, 2: 7, 3: 10}[k]),
        "P%d ID_TX" % k: pins("*R11.1", "U1.%d" % {1: 8, 2: 9, 3: 10}[k]),
        "P%d gate" % k: pins("*R11.2", "*R12.1", "*Q01.1"),
        "P%d ID" % k: pins("*Q01.3", "*R13.2", "*D03.1", "*J01.8", "*U08.2"),
        "P%d ID_RX" % k: pins("*U08.4", "U1.%d" % {1: 19, 2: 20, 3: 21}[k]),
    }
    gnd = pins("*U01.2", "*R01.2", "*R02.2", "*C01.2", "*C02.2", "*R05.2", "*D01.2", "*U02.3", "*C03.2", "*D02.2",
               "*J01.5", "*J01.MP", "*U04.3", "*U04.2", "*U05.4", "*U03.3", "*R07.2", "*R08.2", "*U06.3", "*U07.3",
               "*Q01.2", "*R12.2", "*D03.2", "*U08.3", "*U09.3", "*U09.8",
               *["*C%02d.2" % n for n in range(4, 11)])
    v33 = pins("*R03.1", "*U02.4", "*R06.1", "*U04.5", "*U05.7", "*U05.8", "*U03.5", "*U06.5", "*U07.5",
               "*R13.1", "*U08.5", *["*C%02d.1" % n for n in range(4, 11)])
    v5 = pins("*U01.1", "*C01.1")
    a0, a1 = {1: ("GND", "GND"), 2: ("+3V3", "GND"), 3: ("GND", "+3V3")}[k]
    for pin, lvl in (("*U02.7", a0), ("*U02.8", a1)):
        (gnd if lvl == "GND" else v33).update(pins(pin))
    nc = pins("*U08.1", "*U09.6", "*U09.7", "*U09.9", "*U09.10")
    return nets, gnd, v33, v5, nc


def expected():
    nets = {
        "VBUS": {("J1", "A4"), ("J1", "A9"), ("J1", "B4"), ("J1", "B9"), ("F1", "1"), ("R3", "2")},
        "VIN_PROT": {("F1", "2"), ("D1", "1"), ("U2", "5"), ("R4", "1"), ("U4", "1")},
        "CC1": {("J1", "A5"), ("U3", "1")},
        "CC2": {("J1", "B5"), ("U3", "2")},
        "DN conn": {("J1", "A7"), ("J1", "B7"), ("U2", "1")},
        "DP conn": {("J1", "A6"), ("J1", "B6"), ("U2", "3")},
        "DN esd": {("U2", "6"), ("R1", "1")},
        "DP esd": {("U2", "4"), ("R2", "1")},
        "USB_DN": {("R1", "2"), ("U1", "13")},
        "USB_DP": {("R2", "2"), ("U1", "14")},
        "VBUS_DET": {("U3", "4"), ("R3", "1")},
        "CC_INT": {("U3", "6"), ("R43", "2"), ("U13", "20")},
        "I2C_SDA": {("U3", "7"), ("U4", "6"), ("R10", "2"), ("U1", "12"), ("U13", "23"),
                    ("U102", "6"), ("U202", "6"), ("U302", "6")},
        "I2C_SCL": {("U3", "8"), ("U4", "5"), ("R11", "2"), ("U1", "17"), ("U13", "22"),
                    ("U102", "5"), ("U202", "5"), ("U302", "5")},
        "SW": {("U5", "3"), ("L1", "1")},
        "FB": {("U5", "5"), ("R5", "2"), ("R6", "1")},
        "EN": {("U1", "3"), ("R7", "2"), ("C8", "1"), ("SW1", "1"), ("TP3", "1")},
        "IO0_BOOT": {("U1", "27"), ("R8", "2"), ("SW2", "1"), ("TP4", "1")},
        "CONFIRM": {("U1", "22"), ("R9", "2"), ("C9", "1"), ("SW3", "1")},
        "LED_DIN": {("U1", "31"), ("U6", "2"), ("R12", "1")},
        "LED buf": {("U6", "4"), ("R13", "1")},
        "LED d2": {("R13", "2"), ("D2", "3")},
        "LED d3": {("D2", "1"), ("D3", "3")},
        "LED d4": {("D3", "1"), ("D4", "3")},
        "LED d5": {("D4", "1"), ("D5", "3")},
        "U0TXD": {("U1", "37"), ("TP1", "1")},
        "U0RXD": {("U1", "36"), ("TP2", "1")},
        "EXP_INT": {("U1", "18"), ("U13", "1"), ("R42", "2")},
        "MUX_SDA": {("U1", "24"), ("U14", "15"), ("R44", "2")},
        "MUX_SCL": {("U1", "25"), ("U14", "14"), ("R45", "2")},
        "MUX_RST": {("U1", "23"), ("U14", "3"), ("R46", "1")},
        "ARM": {("U1", "32"), ("U12", "2"), ("R41", "1")},
        "POR": {("U11", "2"), ("U12", "1")},
        "RST": {("U12", "4"), ("U104", "1"), ("U204", "1"), ("U304", "1")},
    }
    gnd = {("D1", "2"), ("U2", "2"), ("J1", "A1"), ("J1", "A12"), ("J1", "B1"), ("J1", "B12"), ("J1", "SH"),
           ("U3", "3"), ("U3", "5"), ("U3", "10"), ("U3", "11"), ("U4", "3"), ("U5", "2"), ("C1", "2"),
           ("R6", "2"), ("C2", "2"), ("C3", "2"), ("SW1", "2"), ("SW2", "2"), ("SW3", "2"), ("C8", "2"),
           ("C9", "2"), ("U1", "1"), ("U1", "40"), ("U1", "41"), ("U6", "1"), ("U6", "3"), ("R12", "2"),
           ("D2", "2"), ("D3", "2"), ("D4", "2"), ("D5", "2"), ("TP7", "1"),
           ("U11", "1"), ("U12", "3"), ("R41", "2"), ("U13", "12"), ("U13", "21"), ("U13", "2"),
           ("U13", "3"), ("U14", "8"), ("U14", "1"), ("U14", "2"), ("U14", "13"), ("R46", "2")}
    gnd |= {("C%d" % n, "2") for n in list(range(4, 8)) + list(range(10, 15)) + list(range(41, 45))}
    gnd |= {("H%d" % n, "1") for n in range(1, 5)}
    v33 = {("L1", "2"), ("R5", "1"), ("C2", "1"), ("C3", "1"), ("U1", "2"), ("U3", "12"), ("U4", "4"),
           ("U4", "7"), ("U4", "8"), ("R7", "1"), ("R8", "1"), ("R9", "1"), ("R10", "1"), ("R11", "1"),
           ("TP5", "1"), ("U11", "3"), ("U12", "5"), ("U13", "24"), ("U14", "16"),
           ("R42", "1"), ("R43", "1"), ("R44", "1"), ("R45", "1")}
    v33 |= {("C%d" % n, "1") for n in list(range(4, 8)) + list(range(41, 45))}
    v5 = {("R4", "2"), ("U4", "2"), ("U5", "4"), ("U5", "1"), ("C1", "1"), ("U6", "5"), ("TP6", "1"),
          ("D2", "4"), ("D3", "4"), ("D4", "4"), ("D5", "4")}
    v5 |= {("C%d" % n, "1") for n in range(10, 15)}
    nc = {("D5", "1"), ("J1", "A8"), ("J1", "B8"), ("U3", "9"), ("U14", "11"), ("U14", "12")}
    nc |= {("U1", str(n)) for n in (11, 15, 16, 26, 28, 29, 30, 33, 34, 35)}
    for k in (1, 2, 3):
        n, g, a, b5, c = port(k)
        nets.update(n)
        gnd |= g
        v33 |= a
        v5 |= b5
        nc |= c
    nets["GND"] = gnd
    nets["+3V3"] = v33
    nets["+5V"] = v5
    return nets, nc


def main(path):
    pin_net, net_pins, comps = load_netlist(path)
    nets, nc = expected()
    bad = 0
    seen = set()
    for name, want in nets.items():
        first = sorted(want)[0]
        net = pin_net.get(first)
        if net is None:
            print("MISSING pin %s.%s (%s)" % (first[0], first[1], name))
            bad += 1
            continue
        have = set(net_pins[net])
        if have != want:
            bad += 1
            print("NET %s (%s): missing %s extra %s" % (name, net, sorted(want - have), sorted(have - want)))
        seen.add(net)
    for p in sorted(nc):
        net = pin_net.get(p)
        if net is None or len(net_pins[net]) != 1:
            bad += 1
            print("NC pin %s.%s is connected: %s" % (p[0], p[1], net))
    for net, pins in sorted(net_pins.items()):
        if net in seen or (len(pins) == 1 and next(iter(pins)) in nc):
            continue
        bad += 1
        print("UNEXPECTED net %s: %s" % (net, sorted(pins)))
    print("components %d, nets %d, checked %d, problems %d" % (len(comps), len(net_pins), len(nets), bad))
    return bad


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1]) else 0)
