from support import G, SCL, SDA, V, basic


def build(part):
    c, r = basic(part)
    # Shared SPI master; chip selects pulled HIGH while MCU resets.
    part(
        "U4",
        "MCP2518FDT-E/SL",
        "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
        44,
        70,
        90,
        [
            "CAN_TX",
            "CAN_RX",
            None,
            "CAN_INT_N",
            "CAN_XO",
            "CAN_XI",
            G,
            None,
            None,
            "ETH_SCLK",
            "ETH_MOSI",
            "ETH_MISO",
            "CAN_CS_N",
            V,
        ],
        mpn="MCP2518FDT-E/SL",
        lcsc="C626758",
        names="TXCAN RXCAN CLKO INTn OSC2 OSC1 VSS INT1 INT0 SCK SDI SDO CSn VDD".split(),
    )
    c(11, 39.7, 64.9, V, G, "100n")
    c(12, 40, 62.6, V, G, "4.7u")
    r(20, 44, 64.9, "CAN_CS_N")
    r(21, 43.2, 75.6, "CAN_INT_N")
    part(
        "Y1",
        "40MHz CL10pF",
        "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
        47.6,
        76.5,
        0,
        ["CAN_XO", G, "CAN_XI", G],
        mpn="3225-40-10-10-10/A",
        lcsc="C2981710",
    )
    c(13, 51.35, 76, "CAN_XI", G, "15p")
    c(14, 46.5, 80, "CAN_XO", G, "15p")
    # Hardware UART expansion. Never use I2C write to time a 485 direction change.
    p = [
        None,
        V,
        "RS232_TX",
        "RS232_RX",
        "MCU_EN",
        "DUART_XI",
        "DUART_XO",
        V,
        V,
        G,
        G,
        None,
        SCL,
        SDA,
        "UART_INT_N",
        V,
        None,
        None,
        None,
        None,
        None,
        G,
        "CARD_TX",
        "CARD_RX",
        None,
        None,
        None,
        None,
    ]
    part(
        "U5",
        "SC16IS752IPW",
        "Package_SO:TSSOP-28_4.4x9.7mm_P0.65mm",
        71,
        72,
        0,
        p,
        mpn="SC16IS752IPW,128",
        names="RTSA CTSA TXA RXA RESETn XTAL1 XTAL2 VDD I2C A0 A1 NC SCL SDA IRQn CTSB RTSB GPIO0 GPIO1 GPIO2 GPIO3 VSS TXB RXB GPIO4 GPIO5 GPIO6 GPIO7".split(),
        note="7-bit address 0x4D. A: RS232. B: expansion.",
    )
    c(15, 65.1, 73, V, G)
    part(
        "Y2",
        "14.7456MHz CL18pF",
        "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
        63.3,
        69.3,
        0,
        ["DUART_XO", G, "DUART_XI", G],
        mpn="ABM8G-14.7456MHZ-18-D2Y-T",
    )
    for i, (a, x, y) in enumerate([("DUART_XI", 64.8, 66), ("DUART_XO", 59.2, 70.1)]):
        part("C" + str(16 + i), "27pF C0G", "C0603", x, y, 0, [a, G], mpn="0603CG270J500NT")
    r(22, 76, 80, "UART_INT_N", V, "1k")
    r(43, 77.4, 70.4, "CARD_RX")
    # 52-position connector; private UART/SMBus/USB card, NOT a PCIe host.
    p = {str(i): None for i in range(1, 53)}
    p.update({str(i): G for i in [4, 9, 15, 18, 21, 26, 27, 29, 34, 35, 37, 40, 43, 50]})
    p.update({str(i): "CARD_V" for i in [2, 24, 39, 41, 52]})
    p.update(
        {
            "MP": G,
            "1": "CARD_WAKE_N",
            "8": "CARD_UIMV",
            "10": "CARD_UIMD",
            "12": "CARD_UIMC",
            "14": "CARD_UIMR",
            "16": "CARD_VPP",
            "17": "CARD_RX",
            "19": "CARD_TX",
            "20": "CARD_DIS_N",
            "22": "CARD_RST_N",
            "30": "CARD_SCL",
            "32": "CARD_SDA",
            "36": "USB_MINI_DM",
            "38": "USB_MINI_DP",
        }
    )
    part(
        "J1",
        "RWC CARD / NO PCIe",
        "Node1:MiniCard_52P80H_Full",
        152,
        69,
        180,
        p,
        mpn="PCIE-52P80H",
        lcsc="C2982553",
        names={k: v or "RES" for k, v in p.items()},
        note="XUNPU 8.0 mm, card center z=6.05 mm. Full-size M2 mounts at 24.20 mm pitch, 48.05 mm from peg line. Check support height on actual card. 3V3 fitted. No hot-plug.",
    )
    for i, net in enumerate([V, "+3V8"]):
        part(
            "R" + str(23 + i),
            ("3V3" if not i else "3V8") + " / 0R",
            "R1206",
            131.5,
            66 + 2.8 * i,
            0,
            [net, "CARD_V"],
            mpn="1206W4F0000T5E",
            dnp=bool(i),
            note="Mutually exclusive. Fit R23 OR R24 according to approved card.",
        )
    c(18, 131.5, 71.7, "CARD_V", G, "22u")
    c(19, 131.5, 74.2, "CARD_V", G)
    for i, (a, b) in enumerate([(SCL, "CARD_SCL"), (SDA, "CARD_SDA")]):
        r(25 + i, 139 + 4 * i, 61.9, a, b, "0")
    for i, net in enumerate(["CARD_RST_N", "CARD_DIS_N", "CARD_WAKE_N"]):
        r(27 + i, 151 + 5 * i, 61.5, net)
    part(
        "J2",
        "SIM EXP",
        "Connector_Card:nanoSIM_Hinged_CUI_NSIM-2-C",
        120,
        72,
        180,
        {1: "CARD_UIMV", 2: "CARD_UIMR", 3: "CARD_UIMC", 5: G, 6: "CARD_VPP", 7: "CARD_UIMD", "SH": G, "CD": None},
        mpn="NSIM-2-C",
        lcsc="C29799059",
        note="Same Sky / CUI, hinged nano SIM for J1 only. CD unused. Insert or remove while unpowered.",
    )
    c(20, 121, 61.9, "CARD_UIMV", G)
