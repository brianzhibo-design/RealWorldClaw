from support import G, V, basic


def build(part):
    c, r = basic(part)
    part(
        "J1",
        "3V3 SPI DISPLAY",
        "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical",
        66,
        22,
        0,
        [V, G, "DIN", "CLK", "CS_N", "DC", "RST_N", "BL_CTL"],
        mpn="PH2.54-01-08PZD",
        lcsc="C7501586",
        names="VCC GND DIN CLK CS DC RST BL".split(),
        note="7 wires for the 14747 OLED. Pin 8 only for LCD logic backlight. Use the PH2.0-to-female lead.",
    )
    c(4, 66, 17.9, V, G, "10u", 90)
    c(5, 63.4, 17.9, V, G, "100n", 90)
    for i, (src, dst) in enumerate(
        [
            ("LCD_DI", "DIN"),
            ("LCD_CK", "CLK"),
            ("LCD_CS_N", "CS_N"),
            ("LCD_DC", "DC"),
            ("LCD_RST_N", "RST_N"),
            ("BACKLIGHT", "BL_CTL"),
        ]
    ):
        r(11 + i, 48 + 3.8 * (i % 3), 23.1 + 2.4 * (i // 3), src, dst, "1k" if i == 5 else "22")
    r(17, 55.5, 28, "CS_N")
    r(18, 51.7, 28, "RST_N")
