"""Front operator legend plus mirrored pinout on the solder side."""


def apply(b, k, xy, u, P):
    def text(s, x, y, h=0.9, back=False, angle=0):
        t = k.PCB_TEXT(b)
        t.SetLayer(k.B_SilkS if back else k.F_SilkS)
        t.SetMirrored(back)
        t.SetText(s)
        t.SetPosition(xy(x, y))
        t.SetTextSize(xy(h * 0.88, h))
        t.SetTextThickness(u(max(0.13, min(h * 0.16, 0.33))))
        t.SetTextAngleDegrees(angle)
        b.Add(t)

    text("NODE-1", 151.8, 88.5, 3.35)
    text("REV B   /   EVT", 151.8, 93.3, 1.25)
    text("USB  UART  I2C", 151.8, 99.2, 1.15)
    text("3V3   NO PCIe", 151.8, 102.8, 1.1)
    text("POWER OFF TO FIT", 151.8, 108, 0.95)
    text("9-36 V DC", 10.5, 41, 0.95)
    for s, y in [("+", 13), ("0V", 18.08), ("PE", 23.16)]:
        text(s, 11.45, y, 0.9)
    for i, s in enumerate(["RST", "BOOT", "USR"]):
        text(s, 84 + i * 7, 54.45, 0.85)
    text("CR1220", 32, 84, 0.8)
    text("LTE", 160, 53.6, 0.92)
    text("SIM 2", 120, 83, 0.9)
    text("NODE-1     /     ENGINEERING SAMPLE", 87, 44, 2, True)
    text("REV B      172 x 132 mm      6L", 87, 49, 1.15, True)
    text("DC IN", 12, 9.1, 1.15, True)
    for s, y in [("9-36V +", 13), ("0V", 18.08), ("CHASSIS", 23.16)]:
        text(s, 12, y, 1.1, True)
    for s, x, y in [
        ("LAN", 66.5, 2.5),
        ("USB UART", 84, 11.6),
        ("microSD", 99, 3.5),
        ("USB HOST", 117.4, 4.3),
        ("LTE", 145, 42),
        ("SIM 1", 152, 7),
        ("SIM 2", 119, 74),
    ]:
        text(s, x, y, 1.1, True)
    ports = ["CAN FD", "RS485-1", "RS485-2", "RS232", "4-20mA", "DI", "DO"]
    legends = ["L H G", "A+ B- G", "A+ B- G", "RX TX G", "I1 G I2 G", "1+ 1- 2+ 2-", "1A 1B 2A 2B"]
    for i in range(7):
        port = next(a for a in P if a["ref"] == "J" + str(i + 200))
        x = port["x"]
        labels = legends[i].split()
        text(ports[i], x + 1.905 * (len(labels) - 1), 117.8, 1.08, True)
        text(port["ref"], x + 1.905 * (len(labels) - 1), 114.8, 0.85, True)
        for j, s in enumerate(labels):
            text(s, x + j * 3.81, 127.9, 1.1, True)
    text("G = 0V     /     SELV ONLY     /     NO MAINS", 70, 109.3, 1.15, True)
    for i, s in enumerate(["GND", "TX0", "RX0", "EN", "BOOT"]):
        text(s, 77.3, 30 + i * 2.55, 0.85)
