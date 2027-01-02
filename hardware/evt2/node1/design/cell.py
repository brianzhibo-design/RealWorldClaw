"""4G and USB island. Coordinates are in mm in the 65 x 61 mm north-east area."""


def build(part):
    g, v3, v5, vb = "GND", "+3V3", "+5V", "+3V8"
    sot = "Package_TO_SOT_SMD:"
    hp, hm = "USB_HOST_DP", "USB_HOST_DM"
    up, um = "USB_A_DP", "USB_A_DM"
    lp, lm = "USB_LTE_DP", "USB_LTE_DM"
    mp, mm = "USB_MINI_DP", "USB_MINI_DM"
    ap, am = "USB_RADIO_DP", "USB_RADIO_DM"
    va = "USB_A_VBUS"
    key, rst, state = "L_KEY_N", "L_RST_N", "L_STATE_1V8"
    svc, sdat, sclk, srst = "L_SIM_V", "L_SIM_D", "L_SIM_C", "L_SIM_R"
    nvc, ndat, nclk, nrst = "L_NANO_V", "L_NANO_D", "L_NANO_C", "L_NANO_R"
    evc, edat, eclk, erst = "L_MFF_V", "L_MFF_D", "L_MFF_C", "L_MFF_R"

    def tp(i, x, y, net):
        part(f"TP{i}", net, "TestPoint:TestPoint_Pad_D1.0mm", x, y, 0, [net], dnp=True, note="Probe only. Do not fit.")

    def cap(i, x, y, rot, a, kind="100n", b=g, dnp=False):
        fp, val, code, mpn = {
            "100n": ("C0603", "100n 50V X7R", "C14663", "CC0603KRX7R9BB104"),
            "1u": ("C0603", "1u 50V X5R", "C15849", "CL10A105KB8NNNC"),
            "10u": ("C0805", "10u 25V X5R", "C15850", "CL21A106KAYNNNE"),
            "22u": ("C0805", "22u 25V X5R", "C45783", "CL21A226MAQNNNE"),
            "33p": ("C0603", "33p C0G", "C91368", "0603CG330J500NT"),
            "RF": ("C0603", "RF match DNP", "", "DNP"),
            "220u": ("Capacitor_SMD:CP_Elec_6.3x5.9", "220u 6.3V POLY", "C128504", "6SVPC220MV"),
        }[kind]
        part(f"C{i}", val, fp, x, y, rot, [a, b], mpn=mpn, lcsc=code, dnp=dnp)

    def res(i, x, y, rot, a, b, k="10k"):
        mpn, code = {
            "10k": ("0603WAF1002T5E", "C25804"),
            "0R": ("0603WAF0000T5E", "C21189"),
            "100k": ("0603WAF1003T5E", "C25803"),
            "4k7": ("0603WAF4701T5E", "C23162"),
        }[k]
        part(f"R{i}", k, "R0603", x, y, rot, [a, b], mpn=mpn, lcsc=code)

    # ML307R-DL AT variant, China Mobile manual v1.0.1, fig 3 and tables 5-15.
    modem = {i: None for i in range(1, 110)}
    names = {i: "RSV" for i in modem}
    for i in (1, 10, 27, 34, 36, 37, 40, 41, 45, 46, 47, 48, 70, 71, 72, 73, *range(88, 96)):
        modem[i], names[i] = g, "GND"
    io = {
        7: ("PWR_ON_OFF", key),
        9: ("ADC0", None),
        11: ("USIM_DATA", sdat),
        12: ("USIM_RST", srst),
        13: ("USIM_CLK", sclk),
        14: ("USIM_PWR", svc),
        15: ("RESET", rst),
        16: ("NETLIGHT", None),
        17: ("UART0_RXD", "L_UART_RX"),
        18: ("UART0_TXD", "L_UART_TX"),
        19: ("UART0_DTR", None),
        20: ("UART0_RI", None),
        21: ("UART0_DCD", None),
        22: ("UART0_CTS", None),
        23: ("UART0_RTS", None),
        24: ("VDD_EXT", "L_VDD_EXT"),
        25: ("STATE", state),
        28: ("UART1_RXD", None),
        29: ("UART1_TXD", None),
        33: ("PCM_OUT", None),
        35: ("ANT_MAIN", "L_ANT_IN"),
        38: ("DBG_RXD", "L_DBG_RX"),
        39: ("DBG_TXD", "L_DBG_TX"),
        42: ("VBAT", vb),
        43: ("VBAT", vb),
        49: ("WAKEUPOUT", None),
        59: ("USB_DP", ap),
        60: ("USB_DM", am),
        61: ("USB_VBUS", v5),
        74: ("PWM0", None),
        75: ("PWM1", None),
        76: ("GPIO0", None),
        77: ("GPIO1", None),
        79: ("USIM_DET", "L_SIM_DET"),
        82: ("BOOT_MODE", "L_BOOT"),
        86: ("GPIO2", None),
        87: ("GPIO3", None),
        96: ("ADC1", None),
    }
    for i, (name, net) in io.items():
        names[i], modem[i] = name, net
    part(
        "U300",
        "ML307R-DL",
        "Node1:CMIOT_ML307R-DL_109",
        37,
        36,
        270,
        modem,
        names=names,
        mpn="ML307R-DL",
        lcsc="C48982537",
        note="AT version. Confirm USB profile, operating bands and 109-pad land drawing with supplier.",
    )
    # Local bulk beside the VBAT pair. Short thermal return on solid L2.
    cap(300, 49.9, 32.2, 0, vb)
    cap(301, 50.25, 34.7, 0, vb, "22u")
    cap(302, 56.9, 28.1, 0, vb, "220u")
    cap(303, 56.9, 36.5, 0, vb, "220u")
    cap(304, 49.9, 29.9, 0, vb, "33p")
    cap(305, 34.0, 48.15, 270, v5)
    tp(300, 62.8, 31.6, vb)
    tp(301, 62.8, 34.0, g)
    tp(302, 50, 37.3, "L_DBG_TX")
    tp(303, 50, 39.5, "L_DBG_RX")
    tp(304, 31.5, 48.0, "L_VDD_EXT")
    tp(305, 24.3, 35.1, "L_UART_RX")
    tp(306, 24.3, 37.5, "L_UART_TX")
    tp(307, 26.1, 47.8, "L_BOOT")
    tp(308, 39.5, 24, key)
    tp(309, 24.3, 32.5, rst)
    tp(310, 36.2, 48.5, v5)

    # Inverting open-collector PWRKEY/reset and 1.8 V -> 3.3 V STATE.
    def npn(i, x, y, r, base, col):
        part(
            f"Q{i}",
            "MMBT3904",
            sot + "SOT-23",
            x,
            y,
            r,
            [base, g, col],
            mpn="MMBT3904",
            lcsc="C20526",
            names=["B", "E", "C"],
        )

    npn(300, 37.5, 20.8, 270, "L_KEY_B", key)
    res(300, 41.35, 19.55, 180, "LTE_PWRKEY", "L_KEY_B", "4k7")
    res(301, 41.35, 21.65, 180, "L_KEY_B", g)
    npn(301, 22.3, 27.5, 0, "L_RST_B", rst)
    res(302, 18.3, 26.4, 0, "LTE_RESET", "L_RST_B", "4k7")
    res(303, 18.3, 28.45, 0, "L_RST_B", g)
    npn(302, 31.5, 54.5, 270, "L_STAT_B", "LTE_STAT")
    res(304, 30.4, 50.9, 270, state, "L_STAT_B")
    res(305, 34.5, 52.0, 90, "L_STAT_B", g, "100k")
    res(306, 31.5, 58.1, 180, "LTE_STAT", v3)

    # RF pi-network. Populate 0R link only for initial VNA measurements.
    cap(306, 45.9, 47.7, 0, "L_ANT_IN", "RF", dnp=True)
    res(309, 43.6, 49.5, 270, "L_ANT_IN", "L_ANT_OUT", "0R")
    cap(307, 45.9, 51.0, 0, "L_ANT_OUT", "RF", dnp=True)
    part(
        "J302",
        "LTE U.FL",
        "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical",
        43.6,
        54.55,
        270,
        ["L_ANT_OUT", g],
        mpn="U.FL-R-SMT-1(10)",
        lcsc="C88373",
        names=["ANT", "SHIELD"],
    )

    # USB hub, externally powered 3V3, WCH CH334 datasheet table 1-3 (4R).
    # Port 1: local USB-A. Port 2: LTE. Port 3: expansion. Port 4: unconnected.
    part(
        "U301",
        "CH334R",
        "Package_SO:QSOP-16_3.9x4.9mm_P0.635mm",
        10,
        31,
        180,
        [None, None, mm, mp, lm, lp, um, up, None, hm, hp, v3, v3, g, "USB_XO", "USB_XI"],
        mpn="CH334R",
        lcsc="C4154405",
        names=[
            "DM4",
            "DP4",
            "DM3",
            "DP3",
            "DM2",
            "DP2",
            "DM1",
            "DP1",
            "RESET_N",
            "DMU",
            "DPU",
            "V5",
            "VDD33",
            "GND",
            "XO",
            "XI",
        ],
    )
    part(
        "Y300",
        "12MHz 18pF",
        "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
        5.85,
        36.6,
        0,
        ["USB_XI", g, "USB_XO", g],
        mpn="ABM8-12.000MHZ-B2-T",
        lcsc="C596894",
        names=["XI", "CASE", "XO", "CASE"],
    )
    cap(308, 4.7, 31, 180, v3)
    cap(309, 4.75, 33.1, 180, v3, "1u")
    cap(310, 5.85, 40.1, 0, v3, "10u")
    res(307, 23.4, 41.5, 0, lp, ap, "0R")
    res(308, 23.4, 43.5, 0, lm, am, "0R")

    # USB-A host port: high side power switch with fault monitor pad.
    part(
        "J300",
        "USB-A HOST",
        "Connector_USB:USB_A_Molex_67643_Horizontal",
        13.5,
        11.6,
        180,
        {1: va, 2: um, 3: up, 4: g, "SH": g},
        mpn="676433910",
        lcsc="C19170946",
        names={1: "VBUS", 2: "D-", 3: "D+", 4: "GND", "SH": "SHELL"},
    )
    part(
        "U302",
        "TPS2051BDBVR",
        sot + "SOT-23-5",
        20.8,
        13.75,
        0,
        [va, g, "USB_OC_N", "USB_HOST_EN", v5],
        mpn="TPS2051BDBVR",
        lcsc="C24593",
        names=["OUT", "GND", "OC_N", "EN", "IN"],
    )
    cap(311, 22.45, 5.30, 90, va, "220u")
    cap(312, 16.8, 15.4, 180, va)
    cap(313, 21.35, 11.05, 180, v5)
    cap(314, 24.1, 14.0, 90, v5, "10u")
    res(310, 22.5, 17.6, 0, "USB_HOST_EN", g)
    res(311, 18.2, 17.6, 0, "USB_OC_N", v3)
    tp(311, 16.6, 20.1, "USB_OC_N")
    part(
        "D300",
        "USBLC6-2SC6",
        sot + "SOT-23-6",
        10,
        16.7,
        270,
        [um, g, up, up, va, um],
        mpn="USBLC6-2SC6",
        lcsc="C7519",
        names=["DM", "GND", "DP", "DP", "VBUS", "DM"],
    )

    # 3V3 multiplexer supply is independent of the switched SIM supply.
    part(
        "U303",
        "FSA2567MPX",
        "Package_DFN_QFN:QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm",
        31,
        21.42,
        270,
        [nvc, "SIM_SEL", erst, srst, nrst, g, eclk, sclk, nclk, None, edat, sdat, ndat, v3, evc, svc, None],
        names=[
            "1VSIM",
            "SEL",
            "2RST",
            "RST",
            "1RST",
            "GND",
            "2CLK",
            "CLK",
            "1CLK",
            "NC",
            "2DAT",
            "DAT",
            "1DAT",
            "VCC",
            "2VSIM",
            "VSIM",
            "EP_NC",
        ],
        mpn="FSA2567MPX",
        lcsc="C512961",
        note="EP isolated per onsemi case 510BS pin assignment. SEL=0 nano; SEL=1 MFF2.",
    )
    part(
        "J301",
        "Nano SIM",
        "Connector_Card:nanoSIM_GCT_SIM8060-6-0-14-00",
        34,
        8.65,
        180,
        {1: nvc, 2: nrst, 3: nclk, 5: g, 6: None, 7: ndat, "SH": g},
        names={1: "VCC", 2: "RST", 3: "CLK", 5: "GND", 6: "VPP", 7: "DATA", "SH": "SHELL"},
        mpn="SIM8060-6-0-14-00-A",
        lcsc="C6296715",
    )
    # ETSI TS 102 671 table 6.1: package pin 1 = C5, pin 8 = C1.
    part(
        "U304",
        "MFF2 eSIM DNP",
        "Package_SON:WSON-8-1EP_6x5mm_P1.27mm_EP3.4x4mm",
        49.5,
        16.1,
        180,
        [g, None, edat, None, None, eclk, erst, evc, None],
        names=["C5_GND", "C6_NC", "C7_IO", "C8_NC", "C4_NC", "C3_CLK", "C2_RST", "C1_VCC", "EP_NC"],
        dnp=True,
        mpn="DNP",
        note="Operator provisioned MFF2 only. Confirm package, EP and carrier profile before fitting.",
    )
    res(312, 27, 19.55, 0, g, "SIM_SEL")
    cap(315, 34.6, 22.0, 270, v3)
    cap(316, 34.6, 17.65, 0, nvc, "1u")
    cap(317, 38.3, 17.65, 0, nvc, "33p")
    cap(318, 44.25, 14.9, 0, g, "1u", evc)
    cap(319, 44.25, 17.2, 0, g, "33p", evc)
    cap(320, 33.1, 24.35, 0, svc)
    cap(321, 26.45, 21.8, 180, sdat, "33p")
    cap(322, 26.45, 23.85, 180, srst, "33p")
    cap(323, 29.8, 24.35, 180, sclk, "33p")
    part(
        "D301",
        "TPD3E001DRLR",
        sot + "Texas_R-PDSO-N5_DRL-5",
        30.7,
        17.95,
        0,
        [ndat, nclk, g, nrst, nvc],
        mpn="TPD3E001DRLR",
        lcsc="C470828",
        names=["DATA", "CLK", "GND", "RST", "VCC"],
    )
    cap(324, 27.6, 17.6, 180, nvc)
    # This hinged socket does not have a card detect switch. Always report
    # present once VDD_EXT has risen. Switch cards only with the radio off.
    res(313, 28.85, 47.9, 180, "L_VDD_EXT", "L_SIM_DET")


# Track centerlines in island coordinates. Only use F.Cu in these pre-routes.
paths = [
    ("L_ANT_IN", 0.32, [(43.6, 43.9), (43.6, 47.7), (43.6, 48.675)]),
    ("L_ANT_IN", 0.32, [(43.6, 47.7), (45.125, 47.7)]),
    ("L_ANT_OUT", 0.32, [(43.6, 50.325), (43.6, 51), (43.6, 53.025)]),
    ("L_ANT_OUT", 0.32, [(43.6, 51), (45.125, 51)]),
    (
        "USB_A_DP",
        0.26,
        [
            (9, 11.6),
            (9, 13.2),
            (9.05, 13.25),
            (9.05, 17.8375),
            (9.05, 19.15),
            (14.35, 24.45),
            (14.35, 28.0775),
            (13.65, 28.7775),
            (12.6375, 28.7775),
        ],
    ),
    (
        "USB_A_DM",
        0.26,
        [
            (11, 11.6),
            (11, 13.2),
            (10.95, 13.25),
            (10.95, 17.8375),
            (10.95, 20.4),
            (14.81, 24.26),
            (14.81, 28.4125),
            (13.81, 29.4125),
            (12.6375, 29.4125),
        ],
    ),
    (
        "USB_LTE_DP",
        0.26,
        [
            (12.6375, 30.0475),
            (14.7, 30.0475),
            (20, 35.3475),
            (20, 35.8),
            (20.5, 36.3),
            (21.198, 36.3),
            (21.698, 36.8),
            (21.698, 38.15),
            (21.198, 38.65),
            (20.5, 38.65),
            (20, 39.15),
            (20, 40.5),
            (21, 41.5),
            (22.575, 41.5),
        ],
    ),
    (
        "USB_LTE_DM",
        0.26,
        [(12.6375, 30.6825), (14.684, 30.6825), (19.54, 35.5385), (19.54, 40.74), (22.3, 43.5), (22.575, 43.5)],
    ),
    ("USB_RADIO_DP", 0.26, [(24.225, 41.5), (25.25, 41.5), (25.90, 42.15), (28.5, 42.15)]),
    ("USB_RADIO_DM", 0.26, [(24.225, 43.5), (25.25, 43.5), (26.13, 42.62), (28.5, 42.62)]),
    ("USB_RADIO_DP", 0.20, [(28.5, 42.15), (29.525, 42.15), (29.855, 41.82), (31.8, 41.82), (32.2, 41.42), (32.2, 41)]),
    ("USB_RADIO_DM", 0.20, [(28.5, 42.62), (29.65, 42.62), (30.03, 42.24), (32.82, 42.24), (33.4, 41.66), (33.4, 41)]),
    ("USB_MINI_DP", 0.26, [(12.6375, 31.3175), (13.9, 31.3175), (16, 33.4175), (16, 46)]),
    (
        "USB_MINI_DM",
        0.26,
        [
            (12.6375, 31.9525),
            (13.884, 31.9525),
            (15.54, 33.6085),
            (15.54, 35),
            (15.24, 35.3),
            (15.071, 35.3),
            (14.771, 35.6),
            (14.771, 36.85),
            (15.071, 37.15),
            (15.24, 37.15),
            (15.54, 37.45),
            (15.54, 46),
        ],
    ),
]
