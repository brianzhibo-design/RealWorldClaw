def apply(b, k, xy, u, P):
    def note(s, x, y, h=0.86, back=False):
        t = k.PCB_TEXT(b)
        t.SetLayer(k.B_SilkS if back else k.F_SilkS)
        t.SetMirrored(back)
        t.SetText(s)
        t.SetPosition(xy(x, y))
        t.SetTextSize(xy(h * 0.86, h))
        t.SetTextThickness(u(max(0.13, min(h * 0.16, 0.34))))
        b.Add(t)

    note("PRISM", 27, 20, 3, True)
    note("RWC    /    SPI DISPLAY    01", 27, 26, 1.2, True)
    note("OLED   1-7      LCD   1-8", 27, 31, 1.0, True)
    note("5V    USB", 27, 11, 1, True)
    for i, n in enumerate(["G", "TX", "RX", "EN", "IO0", "3V3"]):
        note(n, 6, 23 + i * 3)
    for i, n in enumerate(["3V3", "GND", "DIN", "CLK", "CS", "DC", "RST", "BL"]):
        note(n, 46.60, 22 + i * 2.54)
    for x, s in zip([10, 17, 30, 37, 44], ["RST", "BOOT", "DIM", "VIEW", "FACE"]):
        note(s, x, 51.65)
    note("RWC", 6, 12, 1.2)
    note("PRISM", 6, 15, 1.2)
