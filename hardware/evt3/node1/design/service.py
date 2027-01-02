from support import G, SCL, SDA, V, basic


def build(part):
    c, r = basic(part)
    # USB-C service is a self-powered USB2 UFP, unlike the hub on the S3 host.
    p = {
        "A1": G,
        "A12": G,
        "B1": G,
        "B12": G,
        "SH": G,
        "A4": "PC_VBUS",
        "B4": "PC_VBUS",
        "A9": "PC_VBUS",
        "B9": "PC_VBUS",
        "A5": "CC1",
        "B5": "CC2",
        "A6": "PC_DP",
        "B6": "PC_DP",
        "A7": "PC_DM",
        "B7": "PC_DM",
        "A8": None,
        "B8": None,
    }
    part(
        "J3",
        "USB-C / UART",
        "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
        84,
        3.675,
        180,
        p,
        mpn="GT-USB-7010ASV",
        lcsc="C2988369",
        names={k: v or "SBU" for k, v in p.items()},
    )
    r(30, 80.3, 10, "CC2", G, "5k1")
    r(31, 87.8, 10, "CC1", G, "5k1")
    part(
        "D4",
        "USBLC6-2SC6",
        "Package_TO_SOT_SMD:SOT-23-6",
        84,
        10.98,
        270,
        ["PC_DP", G, "PC_DM", "PC_DM", "PC_VBUS", "PC_DP"],
        mpn="USBLC6-2SC6",
        lcsc="C7519",
        names="DP GND DM DM VBUS DP".split(),
    )
    # CH340B powered from regulated board rail. Console only usable on external DC.
    part(
        "U6",
        "CH340B",
        "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
        84.05,
        20.1,
        270,
        [
            G,
            "SER_TX",
            "UART0_TX",
            V,
            "PC_UART_DP",
            "PC_UART_DM",
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            V,
        ],
        mpn="CH340B",
        lcsc="C81010",
        names="GND TXD RXD V3 UD+ UD- RSTn NC CTS DSR RI DCD DTR RTS TNOW VCC".split(),
    )
    c(21, 90.25, 22.42, V, G, "100n", 90)
    c(22, 87.2, 15.1, V, G, "100n")
    r(32, 90.25, 19.25, "SER_TX", "UART0_RX", "1k", 90)
    # Disconnect both lines of the self-powered bridge when the PC drops VBUS.
    # TS3USB221A ties S low, OE# is high by default, Q1 sinks OE# with PC power.
    part(
        "U8",
        "TS3USB221A",
        "Package_DFN_QFN:Texas_UQFN-10_1.5x2mm_P0.5mm",
        83.65,
        14.55,
        270,
        ["PC_DP", "PC_DM", None, None, G, "PC_OE_N", "PC_UART_DM", "PC_UART_DP", G, V],
        names="1D+ 1D- 2D+ 2D- GND OE_N D- D+ SEL VCC".split(),
        mpn="TS3USB221ARSER",
        lcsc="C128396",
        note="USB2 data disconnect. S=0, port 2 open.",
    )
    part(
        "Q1",
        "2N7002",
        "Package_TO_SOT_SMD:SOT-23",
        80.1,
        13,
        0,
        ["PC_VBUS", G, "PC_OE_N"],
        names=["G", "S", "D"],
        mpn="2N7002",
        lcsc="C8545",
    )
    r(40, 90.12, 10.15, "PC_VBUS", G, "10k", 90)
    r(41, 80.3, 15.6, "PC_OE_N")
    c(26, 87.6, 13.0, V, G)
    # SD card in SPI mode. Both otherwise unused data lines are pulled high.
    part(
        "J4",
        "microSD SPI",
        "Connector_Card:microSD_HC_Hirose_DM3AT-SF-PEJM5",
        98.8,
        8.8,
        180,
        {
            1: "SD_D2",
            2: "SD_CS_N",
            3: "SD_DI",
            4: V,
            5: "SD_CLK",
            6: G,
            7: "SD_DO",
            8: "SD_D1",
            9: "SD_CD_N",
            10: G,
            "SH": G,
        },
        names=["DAT2", "CS", "CMD", V, "CLK", G, "DAT0", "DAT1", "CD", "CD_COM"],
        mpn="DM3AT-SF-PEJM5(21)",
    )
    for i, a in enumerate(["SD_D2", "SD_CS_N", "SD_DI", "SD_DO", "SD_D1", "SD_CD_N"]):
        r(33 + i, 94.1 + i * 2.15, 19.85, a, V, "10k", 90)
    c(23, 97.95, 23.15, V, G)
    c(24, 103, 23.2, V, G, "10u")
    part(
        "U7",
        "DS3231SN",
        "Package_SO:SOIC-16W_7.5x10.3mm_P1.27mm",
        19.5,
        71.8,
        0,
        [None, V, "RTC_INT_N", None] + [G] * 9 + ["VBAT_RTC", SDA, SCL],
        mpn="DS3231SN#T&R",
        names=["32K", "VCC", "INT", "RST"] + ["NC_GND"] * 8 + ["GND", "VBAT", "SDA", "SCL"],
    )
    c(25, 11.6, 69, V, G, "100n", 90)
    r(39, 11.6, 73.3, "RTC_INT_N")
    part(
        "BT1",
        "CR1220 VERTICAL",
        "Node1:Flyoung_CR1220_P2.3",
        32.2,
        72.4,
        90,
        ["VBAT_RTC", G],
        mpn="CR1220 3V 立式 2PIN DIP",
        lcsc="C54934817",
        note="FLY.CR1220-H-PIN2.3MM. Primary lithium cell with factory tabs. Install after reflow, verify pad polarity.",
    )


paths = [
    ("PC_DP", 0.2, [(83.25, 7.355), (83.25, 8.2), (83.50, 8.45), (84.0, 8.45), (84.25, 8.2), (84.25, 7.355)]),
    ("PC_DP", 0.2, [(84.25, 8.2), (84.95, 8.9), (84.95, 12.1175), (84.95, 12.96), (84.40, 13.51), (84.4, 13.875)]),
    ("PC_DM", 0.2, [(84.75, 7.355), (84.75, 6.4), (84.45, 6.1), (84.05, 6.1), (83.75, 6.4), (83.75, 7.355)]),
    ("PC_DM", 0.2, [(82.75, 8.52), (83.05, 8.82), (83.05, 12.1175), (83.05, 12.63), (83.9, 13.48), (83.9, 13.875)]),
    ("PC_UART_DP", 0.2, [(83.90, 15.225), (83.9, 15.8), (83.415, 16.285), (83.415, 17.625)]),
    (
        "PC_UART_DM",
        0.2,
        [(83.4, 15.225), (83.4, 15.68), (82.92, 16.16), (82.52, 16.16), (82.145, 16.535), (82.145, 17.625)],
    ),
]
back = [("PC_DM", 0.2, [(84.05, 6.1), (82.75, 7.4), (82.75, 8.52)])]
