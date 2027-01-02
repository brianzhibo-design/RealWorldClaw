"""Node-1: industrial field interfaces. Local envelope 126 × 48 mm, +Y faces the plugs.
All positive current-loop inputs are passive, referenced to board GND.
The four photocoupler pairs have NO connection to GND on their field sides.
"""


def build(part):
    v3, v5, g = "+3V3", "+5V", "GND"
    so8 = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"
    opto = "Package_SO:SO-4_4.4x3.6mm_P2.54mm"
    sot = "Package_TO_SOT_SMD:SOT-23"
    sma = "Diode_SMD:D_SMA"
    sj = "Jumper:SolderJumper-2_P1.3mm_Open_Pad1.0x1.5mm"
    test = "TestPoint:TestPoint_Pad_D1.0mm"

    def pin(*names):
        return dict(enumerate(names, 1))

    def port(n, x, nets, labels):
        count = len(nets)
        order, code, mate = {
            3: ("1803280", "C480530", "1803581 / C480511"),
            4: ("1803293", "C480536", "1803594 / C480512"),
        }[count]
        footprint = f"Connector_Phoenix_MC:PhoenixContact_MC_1,5_{count}-G-3.81_1x0{count}_P3.81mm_Horizontal"
        part(
            f"J{n}",
            f"MC 1,5/{count}-G-3,81",
            footprint,
            x - 1.905 * (count - 1),
            39.5,
            0,
            nets,
            mpn=order,
            lcsc=code,
            names=pin(*labels),
            note=f"Phoenix Contact THT. Mate {mate} sold separately.",
        )

    def testpad(n, x, y, net):
        part(f"TP{n}", net, test, x, y, 0, [net], dnp=True, note="Unpopulated copper test pad.")

    def cap(n, x, y, rot, a, b=g):
        part(f"C{n}", "100n 50V X7R", "C0603", x, y, rot, [a, b], mpn="CC0603KRX7R9BB104", lcsc="C14663")

    def r(n, val, x, y, rot, a, b):
        fp, order, code = {
            "120R 1%": ("R1206", "1206W4F1200T5E", "C17909"),
            "1k2 1%": ("R1206", "1206W4F1201T5E", "C17891"),
            "10k 1%": ("R0603", "0603WAF1002T5E", "C25804"),
            "1k 1%": ("R0603", "0603WAF1001T5E", "C21190"),
            "470R 1%": ("R0603", "0603WAF4700T5E", "C23179"),
            "120R 0.1%": ("R1206", "RT1206BRD07120RL", "C870389"),
        }[val]
        part(f"R{n}", val, fp, x, y, rot, [a, b], mpn=order, lcsc=code)

    def dual_esd(n, x, a, b, mpn, code):
        part(f"D{n}", mpn, sot, x, 34.8, 90, [a, b, g], names=pin("LINE1", "LINE2", "RETURN"), mpn=mpn, lcsc=code)

    def tvs36(n, x, a, b):
        part(
            f"D{n}",
            "SMAJ36CA",
            sma,
            x,
            34.8,
            0,
            [a, b],
            mpn="SMAJ36CA",
            lcsc="C353451",
            note="Jingdao, bidirectional 36 V.",
        )

    # 1..2 are the differential pair. Pin 3 is the reference, not PE.
    # In this orientation the SO8 and SOT23 bus pads line up left-to-right.
    for i, center in enumerate((8.5, 24.3, 40.1)):
        x = center - 1.905
        a, b = ("F_CANL", "F_CANH") if not i else (f"F_R{i}_A", f"F_R{i}_B")
        port(200 + i, center, [a, b, g], ["CANL", "CANH", "GND"] if not i else ["A(+)", "B(-)", "GND"])
        if i == 0:
            part(
                "U200",
                "TCAN1042HGVDR",
                so8,
                x,
                19.0,
                270,
                ["CAN_TX", g, v5, "CAN_RX", v3, a, b, g],
                names=pin("TXD", "GND", "VCC", "RXD", "VIO", "CANL", "CANH", "STB"),
                mpn="TCAN1042HGVDR",
                lcsc="C124014",
                note="5 V line driver, 3.3 V I/O. STB strapped low.",
            )
            cap(200, x - 1.0, 14.15, 0, v5)
            cap(201, x - 4.65, 21.1, 90, v3)
            r(200, "10k 1%", x + 2.85, 13.8, 90, "CAN_TX", v3)
            dual_esd(200, x, a, b, "PESD2CAN,215", "C75176")
        else:
            tx, rx, de = f"RS{i}_TX", f"RS{i}_RX", f"RS{i}_DE"
            part(
                f"U{200 + i}",
                "THVD1450DR",
                so8,
                x,
                19.0,
                270,
                [rx, de, de, tx, g, a, b, v3],
                names=pin("R", "/RE", "DE", "D", "GND", "A", "B", "VCC"),
                mpn="THVD1450DR",
                lcsc="C2671361",
                note="Half duplex. DE high drives the pair. DE low selects receive.",
            )
            cap(201 + i, x + 4.85, 21.6, 90, v3)
            r(200 + i, "10k 1%", x, 13.6, 90, de, g)
            testpad(202 + i, x + 5.4, 11.0, de)
            dual_esd(200 + i, x, a, b, "SM712-02HTG", "C172881")
        # Solder closed at bus endpoints only. No mechanical header or loose shunt.
        link = f"F_TERM{i}"
        r(203 + i, "120R 1%", x, 26.0, 0, a, link)
        part(
            f"JP{200 + i}",
            "TERM NO",
            sj,
            x,
            29.65,
            0,
            [link, b],
            dnp=True,
            note="Normally open solder bridge. Close only at a bus endpoint.",
        )
        testpad(210 + 2 * i, x - 3.6, 30.7, a)
        testpad(211 + 2 * i, x + 3.6, 30.7, b)

    # RS-232. V+ and V- storage capacitors are non-polar, both returned to GND.
    port(203, 55.9, ["F_232_RX", "F_232_TX", g], ["RX", "TX", "GND"])
    part(
        "U203",
        "TRS3232IPWR",
        "Package_SO:TSSOP-16_4.4x5mm_P0.65mm",
        54.0,
        20.4,
        270,
        [
            "F_CP1P",
            "F_CPVP",
            "F_CP1N",
            "F_CP2P",
            "F_CP2N",
            "F_CPVN",
            None,
            g,
            None,
            g,
            "RS232_TX",
            "RS232_RX",
            "F_232_RX",
            "F_232_TX",
            g,
            v3,
        ],
        names=pin(
            "C1+",
            "V+",
            "C1-",
            "C2+",
            "C2-",
            "V-",
            "DOUT2",
            "RIN2",
            "ROUT2",
            "DIN2",
            "DIN1",
            "ROUT1",
            "RIN1",
            "DOUT1",
            "GND",
            "VCC",
        ),
        mpn="TRS3232IPWR",
        lcsc="C2877034",
    )
    cap(204, 56.45, 15.15, 0, "F_CP1N", "F_CP1P")
    cap(205, 55.6, 12.40, 90, "F_CPVP")
    cap(206, 52.3, 15.15, 0, "F_CP2N", "F_CP2P")
    cap(207, 49.0, 16.4, 0, g, "F_CPVN")
    cap(208, 58.8, 23.3, 0, v3)
    dual_esd(203, 54.0, "F_232_RX", "F_232_TX", "PESD15VL2BT,215", "C38838")
    testpad(216, 50.5, 30.6, "F_232_RX")
    testpad(217, 57.5, 30.6, "F_232_TX")

    # Passive, low-side current receivers. ADDR=GND selects 0x48. I2C pullups are on core.
    port(204, 74.0, ["F_AI1_EXT", g, "F_AI2_EXT", g], ["AI1+", "GND", "AI2+", "GND"])
    part(
        "U204",
        "ADS1115IDGSR",
        "Package_SO:MSOP-10_3x3mm_P0.5mm",
        73.0,
        12.2,
        90,
        [g, None, g, "F_AIN1", "F_AIN2", g, g, v3, "I2C_SDA", "I2C_SCL"],
        names=pin("ADDR", "ALERT/RDY", "GND", "AIN0", "AIN1", "AIN2", "AIN3", "VDD", "SDA", "SCL"),
        mpn="ADS1115IDGSR",
        lcsc="C37593",
    )
    cap(209, 75.95, 9.65, 0, v3)
    for i, x in enumerate((68.285, 75.905)):
        raw, sh, ain = f"F_AI{i + 1}_EXT", f"F_SH{i + 1}", f"F_AIN{i + 1}"
        # 50 mA resettable fuses. No substitution with a lower voltage or unknown Rmax.
        part(
            f"F{200 + i}",
            "50mA 60V PTC",
            "Fuse:Fuse_1206_3216Metric",
            x,
            34.7,
            90,
            [raw, sh],
            mpn="1206L005/60NR",
            lcsc="C7542924",
            note="LUTE 1206L005/60NR. 50 mA hold, 60 V, R1max 50 ohm.",
        )
        part(
            f"D{204 + i}",
            "SMAJ6.0A",
            sma,
            x + 1.8,
            29.35,
            0,
            [sh, g],
            mpn="SMAJ6.0A",
            lcsc="C2683697",
            names=pin("K", "A"),
            note="ZHIDE unidirectional TVS.",
        )
        r(206 + i, "120R 0.1%", x + 1.8, 25.0, 0, sh, g)
        r(208 + i, "1k 1%", x, 21.2, 90, sh, ain)
        part(
            f"D{206 + i}",
            "BAT54S,215",
            sot,
            x + 3.75,
            20.95,
            180,
            [g, v3, ain],
            mpn="BAT54S,215",
            lcsc="C47546",
            names=pin("A1", "K2", "K1/A2"),
        )
        cap(210 + i, 70.35 + 5.6 * i, 16.95, 180 if not i else 0, ain)
        testpad(218 + i, x - 1.8, 24.9, sh)
    testpad(220, 81.9, 25.0, g)

    # Isolated field window x>84 and y>17. Never join the DI returns or DO terminals to GND.
    # Three 1.2k resistors per channel distribute DI heat, each rated 0.25 W.
    port(205, 94.0, ["F_DI1_P", "F_DI1_N", "F_DI2_P", "F_DI2_N"], ["DI1+", "DI1-", "DI2+", "DI2-"])
    port(206, 115.0, ["F_DO1_A", "F_DO1_B", "F_DO2_A", "F_DO2_B"], ["DO1A", "DO1B", "DO2A", "DO2B"])
    for i, x in enumerate((89.35, 98.65)):
        ch = i + 1
        din, p, n = f"DI{ch}", f"F_DI{ch}_P", f"F_DI{ch}_N"
        an, b, c = f"F_DI{ch}_A", f"F_DI{ch}_B", f"F_DI{ch}_C"
        part(
            f"U{205 + i}",
            "EL357N(C)(TA)-G",
            opto,
            x,
            17.2,
            90,
            [an, n, g, din],
            names=pin("A", "K", "E", "C"),
            mpn="EL357N(C)(TA)-G",
            lcsc="C29981",
        )
        r(210 + i, "10k 1%", x - 1.9, 10.85, 90, din, v3)
        cap(212 + i, x + 0.9, 10.85, 90, din)
        part(
            f"D{208 + i}",
            "1N4148W",
            "Diode_SMD:D_SOD-123",
            x,
            23.3,
            0,
            [an, n],
            mpn="1N4148W",
            lcsc="C81598",
            names=pin("K", "A"),
        )
        r(212 + 3 * i, "1k2 1%", x - 0.65, 25.95, 0, an, b)
        r(213 + 3 * i, "1k2 1%", x - 0.65, 28.6, 0, c, b)
        r(214 + 3 * i, "1k2 1%", x - 0.65, 31.25, 0, p, c)
        tvs36(210 + i, x, p, n)

    # Drive opto-MOS input from +5V. Active-high MCU control is pulled low in hardware.
    for i, x in enumerate((110.35, 119.65)):
        ch = i + 1
        control, gate, ledp, ledn = f"DO{ch}", f"F_Q{ch}_G", f"F_Q{ch}_A", f"F_Q{ch}_K"
        a, b = f"F_DO{ch}_A", f"F_DO{ch}_B"
        part(
            f"U{207 + i}",
            "TLP172A(TP,F)",
            opto,
            x,
            17.2,
            270,
            [ledp, ledn, a, b],
            names=pin("A", "K", "D1", "D2"),
            mpn="TLP172A(TP,F)",
            lcsc="C99477",
        )
        part(
            f"Q{200 + i}",
            "AO3400A",
            sot,
            x - 1.45,
            9.15,
            270,
            [gate, g, ledn],
            names=pin("G", "S", "D"),
            mpn="AO3400A",
            lcsc="C20917",
        )
        r(218 + i, "470R 1%", x + 1.95, 10.3, 90, ledp, v5)
        r(220 + i, "10k 1%", x - 1.6, 5.6, 180, gate, g)
        r(222 + i, "470R 1%", x - 0.45, 2.95, 270, control, gate)
        tvs36(212 + i, x, a, b)
