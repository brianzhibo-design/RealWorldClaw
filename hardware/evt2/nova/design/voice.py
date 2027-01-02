from support import G, V, basic


def build(part):
    c, r = basic(part)
    b = "+5V"
    part(
        "U3",
        "MAX98357AETE+T",
        "Nova:ADI_T1633_4_LP90_0031",
        60.6,
        62.8,
        0,
        ["VOICE_TX", b, G, "AMP_ENABLE", None, None, b, b, "SPK_P", "SPK_N", G, None, None, "I2S_WS", G, "I2S_CLK", G],
        mpn="MAX98357AETE+T",
        lcsc="C910544",
        names="DIN GAIN GND SD_MODE NC NC VDD VDD OUTP OUTN GND NC NC LRCLK GND BCLK EP".split(),
    )
    c(8, 61.8, 66.25, b, G)
    c(9, 61.8, 68.75, b, G, "10u")
    r(16, 56.5, 64.3, "AMP_ENABLE", G, "10k")
    part(
        "J2",
        "8R 1W BTL",
        "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical",
        68.7,
        65.4,
        90,
        ["SPK_P", "SPK_N"],
        mpn="B2B-PH-K-S(LF)(SN)",
        lcsc="C131337",
        note="Both terminals driven. Never connect to ground or headphones.",
    )
    part(
        "U4",
        "SPH0645LM4H-B",
        "Sensor_Audio:Knowles_SPH0645LM4H-6_3.5x2.65mm",
        42.8,
        74.4,
        0,
        ["I2S_WS", G, G, "I2S_CLK", V, "MIC_RX"],
        mpn="SPH0645LM4H-B",
        lcsc="C45337831",
        names="WS SEL GND BCLK VDD DATA".split(),
        note="Bottom port. Keep acoustic hole open.",
    )
    c(10, 46.8, 73.2, V, G, "100n", 90)
    r(17, 42.8, 70.4, "MIC_RX", G, "100k")
