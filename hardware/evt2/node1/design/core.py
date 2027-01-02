from support import G, SCL, SDA, V, basic


def build(part):
    c, r = basic(part)
    # GPIO19/20 dedicated USB host. GPIO0, 3, 45, 46 reserved for boot strapping.
    ns = [
        G,
        V,
        "MCU_EN",
        "DO1",
        "DO2",
        "DI1",
        "DI2",
        "WDT_DONE",
        "UART_INT_N",
        SDA,
        SCL,
        "IO_INT_N",
        "S3_DM",
        "S3_DP",
        "STRAP3",
        "STRAP46",
        "SD_CS_N",
        "SD_CLK",
        "SD_DI",
        "SD_DO",
        "ETH_CS_N",
        "ETH_INT_N",
        "CAN_CS_N",
        "CAN_INT_N",
        "ETH_SCLK",
        "STRAP45",
        "BOOT_N",
        "ETH_MOSI",
        "ETH_MISO",
        "RS1_TX",
        "RS1_RX",
        "RS1_DE",
        "RS2_TX",
        "RS2_RX",
        "RS2_DE",
        "UART0_RX",
        "UART0_TX",
        "KEY_N",
        "ETH_RST_N",
        G,
        G,
    ]
    part(
        "U1",
        "ESP32-S3-WROOM-1U-N16R2",
        "RF_Module:ESP32-S3-WROOM-1U",
        93,
        36.7,
        180,
        ns,
        mpn="ESP32-S3-WROOM-1U-N16R2",
        names="GND 3V3 EN IO4 IO5 IO6 IO7 IO15 IO16 IO17 IO18 IO8 IO19_DM IO20_DP IO3 IO46 IO9 IO10 IO11 IO12 IO13 IO14 IO21 IO47 IO48 IO45 IO0 IO35 IO36 IO37 IO38 IO39 IO40 IO41 IO42 RXD0_IO44 TXD0_IO43 IO2 IO1 GND EP".split(),
        note="16MB Flash / 2MB Quad PSRAM. External 2.4GHz antenna mandatory. Do not substitute Octal PSRAM.",
    )
    c(1, 104.4, 43.9, V, G, "100n", 90)
    c(2, 104.3, 47.3, V, G, "22u", 90)
    c(3, 106, 41, "MCU_EN", G, "1u", 90)
    r(1, 104.25, 40.5, "MCU_EN", V, "10k", 90)
    r(2, 85.8, 25.3, "BOOT_N")
    r(3, 89.3, 25.3, "STRAP45", G)
    r(4, 98.7, 25.35, "STRAP46", G)
    r(42, 102.7, 25.35, "STRAP3")
    r(5, 105, 27.6, "S3_DP", "USB_HOST_DP", "22")
    r(6, 107, 29.2, "S3_DM", "USB_HOST_DM", "22")
    r(7, 103, 50, SDA, V, "2k2")
    r(8, 103, 51.9, SCL, V, "2k2")
    for i, net in enumerate(["MCU_EN", "BOOT_N", "KEY_N"]):
        part(
            "SW" + str(i + 1),
            ["RESET", "BOOT", "USER"][i],
            "Button_Switch_SMD:SW_Push_1P1T_NO_CK_KMR2",
            84 + 7 * i,
            51.5,
            0,
            [net, G],
            mpn="KMR221GLFS",
        )
    r(9, 81, 46, "KEY_N")
    # TPL5010: Rext 32.4k || 34.8k. R12 open on initial units for debugging.
    part(
        "U2",
        "TPL5010DDCR",
        "Package_TO_SOT_SMD:SOT-23-6",
        86,
        59,
        0,
        [V, G, "WD_TIME", "WDT_DONE", "WD_WAKE", "WD_RST_N"],
        mpn="TPL5010DDCR",
        names=["VDD", "GND", "DELAY", "DONE", "WAKE", "RSTn"],
    )
    c(4, 82.5, 57.7, V, G, "100n", 90)
    r(10, 82.4, 61.2, "WD_TIME", G, "32k4")
    r(11, 82.4, 63, "WD_TIME", G, "34k8")
    r(12, 89.6, 56.1, "WD_RST_N", "MCU_EN", "0", dnp=True)
    r(13, 89.6, 58, "WD_RST_N")
    r(14, 89.6, 61, "WDT_DONE", G, "100k")
    part("TP1", "WD_WAKE", "TestPoint:TestPoint_Pad_D1.5mm", 92.6, 59, 0, ["WD_WAKE"], dnp=True)
    # Input expander powers up as inputs. External hardware defines all critical control defaults.
    p = [
        "IO_INT_N",
        G,
        "MCU_EN",
        "LTE_PWRKEY",
        "LTE_RESET",
        "LTE_STAT",
        "SIM_SEL",
        "USB_HOST_EN",
        "USB_OC_N",
        "SD_CD_N",
        "RTC_INT_N",
        G,
        "CARD_WAKE_N",
        "CARD_DIS_N",
        "CARD_RST_N",
        "LED1_N",
        "LED2_N",
        "LED3_N",
        None,
        None,
        G,
        SCL,
        SDA,
        V,
    ]
    part(
        "U3",
        "TCA9539PWR",
        "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm",
        101,
        66,
        180,
        p,
        mpn="TCA9539PWR",
        names="INTn A1 RESETn P00 P01 P02 P03 P04 P05 P06 P07 GND P10 P11 P12 P13 P14 P15 P16 P17 A0 SCL SDA VCC".split(),
    )
    c(5, 95.4, 69.4, V, G, "100n", 90)
    r(15, 106.5, 69.2, "IO_INT_N")
    for i in range(3):
        x = 94 + i * 5
        r(16 + i, x, 74, V, "LED%d_A" % (i + 1), "1k")
        part(
            "D" + str(i + 1),
            "GREEN",
            "LED_SMD:LED_0603_1608Metric",
            x,
            77,
            180,
            ["LED%d_N" % (i + 1), "LED%d_A" % (i + 1)],
            mpn="19-217/GHC-YR1S2/3T",
            lcsc="C72043",
            names=["K", "A"],
        )
    # Mirror signals to service pads, short-circuit safe recovery independent of the hub.
    for i, n in enumerate([G, "UART0_TX", "UART0_RX", "MCU_EN", "BOOT_N"]):
        part("TP" + str(2 + i), n, "TestPoint:TestPoint_Pad_D1.5mm", 80.4, 30 + i * 2.55, 0, [n], dnp=True)


paths = [
    ("+3V3", 0.5, [(101.75, 43.84), (102.85, 43.84), (103.685, 44.675), (104.4, 44.675)]),
    ("+3V8", 0.5, [(152.85, 32.7), (153.9, 32.7), (154.40, 32.2), (156.125, 32.2)]),
    ("+3V8", 0.55, [(152.85, 33.8), (155.1, 33.8), (156, 34.7), (156.3, 34.7)]),
    ("+3V8", 0.8, [(154.9, 32.2), (154.9, 33.8)]),
    ("S3_DP", 0.26, [(101.75, 28.6), (102.9, 28.6), (103.9, 27.6), (104.175, 27.6)]),
    ("S3_DM", 0.26, [(101.75, 29.87), (103.75, 29.87), (104.22, 29.4), (105.975, 29.4), (106.175, 29.2)]),
    (
        "USB_HOST_DP",
        0.26,
        [(105.825, 27.6), (106.5, 27.6), (107, 28.1), (107, 29.8), (107.2475, 30.0475), (114.3625, 30.0475)],
    ),
    (
        "USB_HOST_DM",
        0.26,
        [
            (107.825, 29.2),
            (108.15, 29.2),
            (108.5375, 29.5875),
            (112.6, 29.5875),
            (112.775, 29.4125),
            (114.3625, 29.4125),
        ],
    ),
    ("USB_MINI_DM", 0.26, [(122.54, 46), (122.54, 49.2)]),
    ("USB_MINI_DP", 0.26, [(123, 46), (123, 48.4), (123.3, 48.7), (123.3, 50.2)]),
    ("USB_MINI_DP", 0.26, [(145.8, 70.2), (145.8, 73.1)]),
    ("USB_MINI_DM", 0.26, [(146.6, 70.2), (146.6, 73.1)]),
]
back = [
    ("USB_MINI_DM", 0.26, [(122.54, 49.2), (126.55, 49.2), (146.6, 69.25), (146.6, 70.2)]),
    ("USB_MINI_DP", 0.26, [(123.3, 50.2), (123.84, 49.66), (126.36, 49.66), (145.8, 69.1), (145.8, 70.2)]),
]
