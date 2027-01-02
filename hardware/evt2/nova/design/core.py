from support import G, SCL, SDA, V, basic


def build(part):
    c, r = basic(part)
    ns = [
        G,
        V,
        "EN",
        "AMP_ENABLE",
        "I2S_CLK",
        "I2S_WS",
        "VOICE_TX",
        "MIC_RX",
        "IMU_INT",
        SDA,
        SCL,
        "LED_N",
        "USB_DM",
        "USB_DP",
        "STRAP3",
        "STRAP46",
        "LCD_DC",
        "LCD_CS_N",
        "LCD_DI",
        "LCD_CK",
        "LCD_RST_N",
        "BACKLIGHT",
        "K_TR",
        "K_TL",
        "K_X",
        "STRAP45",
        "BOOT_N",
        "K_Y",
        "K_A",
        "K_B",
        "K_UP",
        "K_LEFT",
        "K_DOWN",
        "K_RIGHT",
        "K_SEL",
        "RX0",
        "TX0",
        "K_START",
        "KEY",
        G,
        G,
    ]
    part(
        "U1",
        "ESP32-S3-WROOM-1U-N16R2",
        "RF_Module:ESP32-S3-WROOM-1U",
        34,
        32.1,
        180,
        ns,
        mpn="ESP32-S3-WROOM-1U-N16R2",
        lcsc="C3013945",
        names="GND 3V3 EN IO4 IO5 IO6 IO7 IO15 IO16 IO17 IO18 IO8 IO19_DM IO20_DP IO3 IO46 IO9 IO10 IO11 IO12 IO13 IO14 IO21 IO47 IO48 IO45 IO0 IO35 IO36 IO37 IO38 IO39 IO40 IO41 IO42 RXD0_IO44 TXD0_IO43 IO2 IO1 GND EP".split(),
        note="Quad PSRAM only. Fit 2.4 GHz U.FL antenna before radio testing.",
    )
    c(1, 45.7, 39, V, G, "100n", 90)
    c(2, 45.7, 42.8, V, G, "22u", 90)
    c(3, 48.7, 35.7, "EN", G, "1u", 90)
    r(1, 45.7, 35.7, "EN", V, "10k", 90)
    r(2, 24.8, 19.8, "BOOT_N", V, "10k")
    r(3, 28.4, 19.8, "STRAP45", G)
    r(4, 35.7, 20.35, "STRAP46", G)
    r(5, 39.4, 20.35, "STRAP3", V)
    r(6, 53, 28, SDA, V, "2k2")
    r(7, 53, 30, SCL, V, "2k2")
    r(8, 52.5, 71.4, "KEY")
    r(9, 50, 45.6, "LED_K", "LED_N", "1k")
    part(
        "D1",
        "GREEN",
        "LED_SMD:LED_0603_1608Metric",
        50,
        43.5,
        0,
        ["LED_K", V],
        mpn="19-217/GHC-YR1S2/3T",
        lcsc="C72043",
        names=["K", "A"],
    )
    for i, n in enumerate(["EN", "BOOT_N", "KEY"]):
        part(
            f"SW{i + 1}",
            ["RESET", "BOOT", "ORBIT"][i],
            "Button_Switch_SMD:SW_Push_1P1T_NO_CK_KMR2",
            [26, 33, 52][i],
            68,
            0,
            [n, G],
            mpn="KMR221GLFS",
            lcsc="C72443",
        )
    for i, n in enumerate([G, "TX0", "RX0", "EN", "BOOT_N", V]):
        part("TP" + str(1 + i), n, "TestPoint:TestPoint_Pad_D1.5mm", 18.6, 33.5 + i * 2.65, 0, [n], dnp=True)


paths = [
    ("USB_DP", 0.22, [(42.05, 19.8), (42.05, 23.3), (42.75, 24)]),
    ("USB_DM", 0.22, [(43.95, 19.8), (43.95, 24.6), (43.28, 25.27), (42.75, 25.27)]),
]
