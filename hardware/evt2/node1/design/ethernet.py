"""W5500 + HR911105A. Absolute coordinates in mm. The jack mouth faces -Y."""

V, A, G = "+3V3", "ETH_AVDD", "GND"
TP, TN, RP, RN = "ETH_TXP", "ETH_TXN", "ETH_RXP", "ETH_RXN"
JP, JN, TC, RC = "ETH_RD_P", "ETH_RD_N", "ETH_TCT", "ETH_RCT"
XI, XO, EX = "ETH_XI", "ETH_XO", "ETH_EXRES"
TO, REG = "ETH_TOCAP", "ETH_1V2O"
LINK, ACT, LK, AK = "ETH_LINK", "ETH_ACT", "ETH_LK_K", "ETH_ACT_K"
RST, CS = "ETH_RST_N", "ETH_CS_N"


def build(part):
    def names(*strings):
        return dict(enumerate(" ".join(strings).split(), 1))

    def r(n, value, x, y, rot, a, b):
        number, code = {
            "49.9R": ("499J", "C23185"),
            "10R": ("100J", "C22859"),
            "12.4k": ("1242", "C22865"),
            "1M": ("1004", "C22935"),
            "330R": ("3300", "C23138"),
            "10k": ("1002", "C25804"),
        }[value]
        part(f"R{n}", value + " 1%", "R0603", x, y, rot, [a, b], mpn=f"0603WAF{number}T5E", lcsc=code)

    def cap(n, value, x, y, rot, a, b=G):
        order, code = {
            "100n": ("CC0603KRX7R9BB104", "C14663"),
            "6.8n": ("CC0603KRX7R9BB682", "C107097"),
            "10n": ("CC0603KRX7R9BB103", "C100042"),
            "22n": ("CC0603KRX7R9BB223", "C106222"),
            "4.7u": ("CL10A475KP8NNNC", "C1705"),
            "10u": ("CL21A106KOQNNNE", "C1713"),
            "30p": ("GCM1885C1H300JA16D", "C425878"),
        }[value]
        fp = "C0805" if value == "10u" else "C0603"
        part(f"C{n}", value + "F", fp, x, y, rot, [a, b], mpn=order, lcsc=code)

    # HR911105A numbering is DIFFERENT from WIZnet's J1B1211CCD.
    jack = [TP, TN, JP, TC, RC, JN, None, G, V, LK, AK, V]
    part(
        "J400",
        "HR911105A",
        "Connector_RJ:RJ45_Hanrun_HR911105A_Horizontal",
        70.94,
        17.8,
        180,
        {**dict(enumerate(jack, 1)), "SH": "PE"},
        names={**names("TD+ TD- RD+ TCT RCT RD- NC CHS_GND GRN+ GRN- YLW- YLW+"), "SH": "SHIELD"},
        mpn="HR911105A",
        lcsc="C12074",
        note="HanRun 10/100 magnetic RJ45, 0 to 70 C. No PoE.",
    )
    part(
        "U400",
        "W5500",
        "Package_QFP:LQFP-48_7x7mm_P0.5mm",
        65.6,
        39.35,
        270,
        [
            TN,
            TP,
            G,
            A,
            RN,
            RP,
            None,
            A,
            G,
            EX,
            A,
            None,
            None,
            G,
            A,
            G,
            A,
            None,
            G,
            TO,
            A,
            REG,
            G,
            None,
            LINK,
            None,
            ACT,
            V,
            G,
            XI,
            XO,
            CS,
            "ETH_SCLK",
            "ETH_MISO",
            "ETH_MOSI",
            "ETH_INT_N",
            RST,
            None,
            None,
            None,
            None,
            None,
            V,
            V,
            V,
            None,
            None,
            G,
        ],
        names=names(
            "TXN TXP AGND AVDD RXN RXP DNC AVDD AGND EXRES1 AVDD NC",
            "NC AGND AVDD AGND AVDD VBG AGND TOCAP AVDD 1V2O RSVD SPDLED",
            "LINKLED DUPLED ACTLED VDD GND XI XO SCSn SCLK MISO MOSI INTn",
            "RSTn RSVD RSVD RSVD RSVD RSVD PMODE2 PMODE1 PMODE0 NC NC AGND",
        ),
        mpn="W5500",
        lcsc="C32843",
        note="WIZnet SPI 10/100, PMODE=111 auto-negotiate.",
    )
    # Centre taps and differential terminations follow the magnetics reference.
    r(400, "49.9R", 67.525, 26.75, 0, A, TP)
    r(401, "49.9R", 70.505, 26.75, 0, TN, A)
    r(402, "49.9R", 61.075, 29.55, 0, RC, RP)
    r(403, "49.9R", 65.075, 29.55, 0, RN, RC)
    r(404, "10R", 66.27, 23.10, 0, A, TC)
    cap(400, "22n", 66.32, 24.75, 180, TC)
    cap(401, "10n", 58.0, 27.4, 90, RC)
    cap(402, "6.8n", 61.90, 27.2, 90, RP, JP)
    cap(403, "6.8n", 64.25, 27.2, 90, RN, JN)
    r(405, "12.4k", 61.95, 32.5, 180, EX, G)
    r(406, "330R", 75.1, 23.9, 0, LK, LINK)
    r(407, "330R", 57.75, 23.9, 0, AK, ACT)
    # Separate supply filtering, unbroken common reference.
    part(
        "FB400",
        "120R@100MHz",
        "Inductor_SMD:L_0603_1608Metric",
        74.45,
        27.8,
        180,
        [V, A],
        mpn="BLM18PG121SN1D",
        lcsc="C14709",
    )
    cap(404, "10u", 74.45, 30.4, 0, A)
    cap(405, "100n", 73.5, 32.7, 0, A)  # AVDD pin 4
    cap(406, "100n", 58.85, 31.30, 180, A)  # pin 8
    cap(407, "100n", 58.55, 34.5, 180, A)  # pin 11
    cap(408, "100n", 58.55, 36.35, 180, A)  # pin 15
    cap(409, "100n", 58.55, 38.2, 180, A)  # pin 17
    cap(410, "100n", 57.5, 41.95, 180, A)  # pin 21
    cap(411, "4.7u", 58.55, 40.05, 180, TO)
    cap(412, "10n", 58.9, 43.8, 180, REG)
    cap(413, "100n", 62.4, 46.0, 180, V)
    cap(414, "10u", 58.55, 46.2, 180, V)
    # Crystal CL=18 pF; C1=C2=30 pF with estimated 3 pF stray load.
    part(
        "Y400",
        "25MHz CL18pF",
        "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
        65.6,
        49.0,
        0,
        [XI, G, XO, G],
        names=names("XI CASE XO CASE"),
        mpn="TSX-3225 25.0000MF18X-C0",
        lcsc="C5968227",
    )
    r(408, "1M", 65.6, 45.85, 0, XI, XO)
    cap(415, "30p", 61.9, 49.85, 180, XI)
    cap(416, "30p", 69.3, 48.15, 0, XO)
    r(409, "10k", 70.3, 45.85, 0, CS, V)
    r(410, "10k", 73.35, 42.1, 0, RST, V)
    cap(417, "100n", 73.3, 44.0, 0, RST)


# F.Cu. Endpoints are exact KiCad pad centres.
paths = [
    (
        TP,
        0.23,
        [(67.85, 35.1875), (67.85, 33.9), (68.35, 33.4), (68.35, 26.75), (68.35, 19.82), (70.37, 17.8), (70.94, 17.8)],
    ),
    (
        TN,
        0.23,
        [
            (68.35, 35.1875),
            (68.35, 34.1),
            (68.85, 33.6),
            (68.85, 27.58),
            (69.68, 26.75),
            (69.68, 25.6),
            (71, 24.28),
            (72, 24.28),
            (72.6, 23.68),
            (72.6, 23.0),
            (72, 22.4),
            (71, 22.4),
            (69.68, 21.08),
            (69.68, 20.34),
        ],
    ),
    (
        JP,
        0.23,
        [(68.40, 17.8), (67.14, 19.06), (64.04, 19.06), (63.3, 19.8), (63.3, 22.5), (61.9, 23.9), (61.9, 26.425)],
    ),
    (
        JN,
        0.23,
        [
            (64.60, 20.34),
            (64.60, 21.0),
            (65.1, 21.5),
            (65.465, 21.5),
            (65.765, 21.8),
            (65.765, 21.88),
            (65.495, 22.15),
            (65.20, 22.15),
            (62.65, 24.70),
            (62.65, 25.1),
            (62.95, 25.4),
            (63.75, 25.4),
            (64.25, 25.90),
            (64.25, 26.425),
        ],
    ),
    (RP, 0.23, [(61.9, 27.975), (61.9, 29.55), (61.9, 30.1), (65.85, 34.05), (65.85, 35.1875)]),
    (
        RN,
        0.23,
        [
            (64.25, 27.975),
            (64.25, 29.55),
            (64.25, 29.95),
            (64.8, 30.50),
            (67.55, 30.50),
            (67.85, 30.8),
            (67.85, 31.25),
            (67.55, 31.55),
            (65.9, 31.55),
            (65.5, 31.95),
            (65.5, 32.8),
            (66.35, 33.65),
            (66.35, 35.1875),
        ],
    ),
    (TC, 0.24, [(67.14, 20.34), (67.14, 23.055), (67.095, 23.10), (67.095, 24.75)]),
    (
        XI,
        0.20,
        [
            (65.35, 43.5125),
            (65.35, 44.95),
            (64.775, 45.525),
            (64.775, 45.85),
            (63.30, 47.325),
            (63.30, 48.65),
            (64.50, 49.85),
        ],
    ),
    (XI, 0.20, [(64.50, 49.85), (62.675, 49.85)]),
    (
        XO,
        0.20,
        [
            (65.85, 43.5125),
            (65.85, 44.95),
            (66.425, 45.525),
            (66.425, 45.85),
            (66.425, 47.875),
            (66.70, 48.15),
            (68.525, 48.15),
        ],
    ),
    (TO, 0.20, [(61.4375, 40.10), (59.375, 40.10), (59.325, 40.05)]),
]
