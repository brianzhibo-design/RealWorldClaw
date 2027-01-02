"""Node-1 power island. Coordinates in mm, local origin at upper left.
The short copper connections below are specific to the named KiCad footprints.
"""

VIN = "P_VIN"
FUSED = "P_FUSED"
RAW = "P_RAW"
GATE = "P_GATE"

# Each entry defines a separate continuously enabled converter, directly on P_VIN.
# (ref index, rail, Y of IC, Coilcraft code, catalog, FB top and bottom resistor codes)
RAILS = (
    (1, "+3V8", 8.0, "682", "C20417035", "37K4", "10K"),
    (2, "+3V3", 27.5, "682", "C20417035", "31K6", "10K2"),
    (3, "+5V", 47.0, "103", "C19191652", "53K6", "10K2"),
)
FB = {
    "10K": ("10k", "C95204"),
    "10K2": ("10.2k", "C515735"),
    "37K4": ("37.4k", "C326727"),
    "31K6": ("31.6k", "C705766"),
    "53K6": ("53.6k", "C861467"),
}
HOT = ("CL10B104KC8VPNC", "C307349")
HV = ("CQ3225X7R475K101NRK", "C5250080")
LV = ("CS3225X7S476K160NRL", "C5252683")


def build(part):
    # The Phoenix terminal faces -X. Pin order on the left edge: +, -, PE.
    part(
        "J101",
        "9-36V / 0V / PE",
        "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
        4.6,
        13,
        270,
        [RAW, "GND", "PE"],
        mpn="1715792",
        names={1: "DC+", 2: "0V", 3: "PE"},
        note="Phoenix Contact MKDS 1,5/3-5,08 BU; THT",
    )
    part(
        "H101",
        "CHASSIS M3",
        "MountingHole:MountingHole_3.2mm_M3_Pad",
        5.1,
        32.8,
        0,
        ["PE"],
        dnp=True,
        note="PE bond pad, no fitted component",
    )
    part(
        "F101",
        "5A 125VDC",
        "Fuse:Fuse_Littelfuse-NANO2-451_453",
        15.30,
        13,
        0,
        [RAW, FUSED],
        mpn="0451005.MRL",
        lcsc="C48467",
    )
    part(
        "D101",
        "SMCJ36CA",
        "Diode_SMD:D_SMC",
        17.755,
        20.8,
        270,
        [FUSED, "GND"],
        mpn="SMCJ36CA",
        lcsc="C18212963",
        note="Bidirectional TVS",
    )
    # P-channel reverse battery protection. Body diode is from drain to source.
    part(
        "Q101",
        "STD40P8F6AG",
        "Package_TO_SOT_SMD:TO-252-3_TabPin2",
        16,
        5.6,
        180,
        [GATE, FUSED, VIN],
        mpn="STD40P8F6AG",
        lcsc="C2969776",
        names={1: "G", 2: "D_TAB", 3: "S"},
    )
    part(
        "D102",
        "BZT52C12",
        "Diode_SMD:D_SOD-123",
        23.95,
        4.97,
        270,
        [VIN, GATE],
        mpn="BZT52C12",
        lcsc="C43491",
        names={1: "K", 2: "A"},
    )
    part("R101", "10k 1% 0.25W", "R1206", 23.95, 11, 270, [GATE, "GND"], mpn="1206W4F1002T5E", lcsc="C17902")
    part(
        "C101",
        "22u 100V",
        "Capacitor_SMD:CP_Elec_8x10.5",
        17.8,
        33,
        180,
        [VIN, "GND"],
        mpn="EEE-FK2A220V",
        lcsc="C2164083",
        names={1: "POS", 2: "NEG"},
        note="Damped input bulk, 100 V",
    )
    for i, rail, y, code, order, upper, lower in RAILS:
        sw, cb, fb = f"P_SW{i}", f"P_CB{i}", f"P_FB{i}"
        base = 100 + 10 * i
        part(
            f"U{100 + i}",
            "LMR51635XDDCR",
            "Package_TO_SOT_SMD:TSOT-23-6",
            32,
            y,
            0,
            [fb, VIN, VIN, "GND", sw, cb],
            mpn="LMR51635XDDCR",
            lcsc="C42432812",
            names={1: "FB", 2: "EN", 3: "VIN", 4: "GND", 5: "SW", 6: "CB"},
            note="TI DDC, 400 kHz, output " + rail,
        )
        part(
            f"L{100 + i}",
            "6.8uH" if code == "682" else "10uH",
            "Inductor_SMD:L_Coilcraft_XAL7030-" + code,
            40.4,
            y,
            0,
            [sw, rail],
            mpn="XAL7030-" + code + "MEC",
            lcsc=order,
        )
        for j, (v, a, b, x, rot) in enumerate(((upper, rail, fb, 30.8, 270), (lower, fb, "GND", 28.6, 90))):
            value, c = FB[v]
            part(
                f"R{base + j}",
                value + " 0.1%",
                "R0603",
                x,
                y - 3.775,
                rot,
                [a, b],
                mpn="RT0603BRD07" + v + "L",
                lcsc=c,
                note="Yageo RT divider " + rail,
            )
        for j, (value, fp, x, cy, rot, n1, n2, order_cap) in enumerate(
            (
                ("100n 100V", "C0603", 35.15, y - 0.775, 270, cb, sw, HOT),
                ("100n 100V", "C0603", 32, y + 2.8, 0, VIN, "GND", HOT),
                ("4.7u 100V", "C1210", 32, y + 5.55, 0, VIN, "GND", HV),
                ("4.7u 100V", "C1210", 32, y + 9.05, 0, VIN, "GND", HV),
                ("47u 16V", "C1210", 46.4, y + 1.475, 270, rail, "GND", LV),
                ("47u 16V", "C1210", 49.8, y + 1.475, 270, rail, "GND", LV),
                ("47u 16V", "C1210", 53.1, y + 1.475, 270, rail, "GND", LV),
                ("47u 16V", "C1210", 49.8, y - 4.0, 90, rail, "GND", LV),
            )
        ):
            part(f"C{base + j}", value, fp, x, cy, rot, [n1, n2], mpn=order_cap[0], lcsc=order_cap[1])
    for i, (n, x, y) in enumerate(
        ((VIN, 26.2, 36.2), ("+3V8", 53.1, 4.3), ("+3V3", 53.1, 23.8), ("+5V", 53.1, 43.3), ("GND", 53.1, 13.8))
    ):
        part(
            f"TP{101 + i}",
            n,
            "TestPoint:TestPoint_Pad_D1.5mm",
            x,
            y,
            0,
            [n],
            dnp=True,
            note="Exposed probe pad, no fitted component",
        )


# Local F.Cu routes. Ground plane stitching and power distribution outside this
# island are handled by the parent board. Do not split the input ground path.
paths = [
    (RAW, 1.8, [(4.6, 13), (12.845, 13)]),
    (FUSED, 1.8, [(17.755, 17.4), (17.755, 13), (17.755, 9.5), (14.74, 6.485), (14.74, 5.6)]),
    (FUSED, 0.9, [(14.74, 5.6), (21.04, 5.6)]),
    ("GND", 1.8, [(4.6, 18.08), (10.3, 18.08), (16.42, 24.2), (17.755, 24.2)]),
    ("PE", 2.0, [(4.6, 23.16), (4.6, 32.3), (5.1, 32.8)]),
    (GATE, 0.30, [(21.04, 7.88), (22.69, 7.88), (23.95, 6.62), (23.95, 9.5375)]),
    (VIN, 1.15, [(21.04, 3.32), (23.95, 3.32), (25.2, 3.32)]),
    (VIN, 1.8, [(25.2, 3.32), (26.2, 4.32), (26.2, 13.55), (26.2, 33), (26.2, 36.2), (26.2, 52.55)]),
    (VIN, 1.4, [(21.5, 33), (26.2, 33)]),
    ("GND", 0.65, [(53.1, 10.95), (53.1, 13.8)]),
]


def _buck_tracks(i, rail, y):
    sw, cb, fb = f"P_SW{i}", f"P_CB{i}", f"P_FB{i}"
    # Centre of switching cell at (32, y). The small VIN bypass cap is closer
    # to the IC than the two parallel high-voltage ceramics.
    return [
        (VIN, 0.42, [(30.8625, y), (30.8625, y + 0.95)]),
        (VIN, 0.56, [(30.8625, y + 0.95), (30.8625, y + 2.4375), (31.225, y + 2.8)]),
        (VIN, 0.88, [(31.225, y + 2.8), (31.225, y + 3.6), (30.525, y + 4.3), (30.525, y + 5.55)]),
        (VIN, 1.10, [(26.2, y + 5.55), (30.525, y + 5.55), (30.525, y + 9.05)]),
        ("GND", 0.56, [(33.1375, y + 0.95), (33.1375, y + 2.4375), (32.775, y + 2.8)]),
        ("GND", 0.88, [(32.775, y + 2.8), (32.775, y + 3.6), (33.475, y + 4.3), (33.475, y + 5.55)]),
        ("GND", 1.1, [(33.475, y + 5.55), (33.475, y + 9.05)]),
        (sw, 0.58, [(33.1375, y), (35.15, y)]),
        (sw, 1.15, [(35.15, y), (38.14, y)]),
        (cb, 0.28, [(33.1375, y - 0.95), (33.75, y - 0.95), (34.35, y - 1.55), (35.15, y - 1.55)]),
        (fb, 0.25, [(30.8625, y - 0.95), (30.8625, y - 2.8875), (30.8, y - 2.95), (28.6, y - 2.95)]),
        (rail, 1.3, [(42.66, y), (46.4, y), (49.8, y), (53.1, y)]),
        (rail, 1.0, [(49.8, y), (49.8, y - 2.525)]),
        (rail, 0.6, [(53.1, y), (53.1, y - 3.7)]),
        (rail, 0.25, [(49.8, y - 2.525), (46.3, y - 2.525), (43.625, y - 5.2), (31.4, y - 5.2), (30.8, y - 4.6)]),
        ("GND", 1.0, [(46.4, y + 2.95), (49.8, y + 2.95), (53.1, y + 2.95)]),
    ]


for _i, _rail, _y, *_unused in RAILS:
    paths.extend(_buck_tracks(_i, _rail, _y))
