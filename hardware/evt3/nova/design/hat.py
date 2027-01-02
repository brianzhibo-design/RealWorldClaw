from support import G, SCL, SDA, V, basic


def build(part):
    c, r = basic(part)
    p = {k: None for k in range(1, 41)}
    for pin in [6, 9, 14, 20, 25, 30, 34, 39]:
        p[pin] = G
    p[1] = p[17] = V
    p.update(
        {
            8: "K_TR",
            16: "K_TL",
            10: "K_X",
            32: "K_Y",
            40: "K_A",
            38: "K_B",
            29: "K_UP",
            36: "K_LEFT",
            31: "K_DOWN",
            33: "K_RIGHT",
            35: "K_SEL",
            37: "K_START",
            13: "LCD_RST_N",
            22: "LCD_DC",
            19: "HAT_MOSI",
            23: "HAT_SCLK",
            24: "LCD_CS_N",
            26: "HAT_BL",
        }
    )
    part(
        "J1",
        "GAMEPI13 / SPI ONLY",
        "Connector_PinHeader_2.54mm:PinHeader_2x20_P2.54mm_Vertical",
        67.13,
        53.33,
        270,
        p,
        mpn="PH2.54-01-20PZS",
        lcsc="C7501603",
        names={k: v or "NC" for k, v in p.items()},
        note="GamePi13 3D Acce 29422. Pins 2,4,12 NC. No RPi. Never connect a second host.",
    )
    r(11, 39.1, 45.4, "LCD_CK", "HAT_SCLK", "22")
    r(12, 35.2, 45.4, "LCD_DI", "HAT_MOSI", "22")
    r(13, 31.3, 45.4, "LCD_CS_N")
    r(14, 27.4, 45.4, "LCD_RST_N")
    r(15, 35.5, 48, "BACKLIGHT", "HAT_BL", "1k")
    c(4, 66, 49, V, G, "10u")
    c(5, 62.8, 49, V)
    part(
        "U2",
        "LSM6DS3TR-C",
        "Package_LGA:LGA-14_3x2.5mm_P0.5mm_LayoutBorder3x4y",
        55,
        36.5,
        0,
        [G, G, G, "IMU_INT", V, G, G, V, None, None, None, V, SCL, SDA],
        mpn="LSM6DS3TR-C",
        lcsc="C967633",
        names="SA0 SDX SCX INT1 VDDIO GND GND VDD INT2 NC NC CS SCL SDA".split(),
    )
    c(6, 51.5, 38.1, V, G, "100n", 90)
    c(7, 58.5, 38.1, V, G, "100n", 90)
