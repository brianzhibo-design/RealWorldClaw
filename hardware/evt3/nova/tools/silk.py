def apply(b, k, xy, u, P):
    def text(s, x, y, h=0.96, back=False):
        t = k.PCB_TEXT(b)
        t.SetLayer(k.B_SilkS if back else k.F_SilkS)
        t.SetMirrored(back)
        t.SetText(s)
        t.SetPosition(xy(x, y))
        t.SetTextSize(xy(h * 0.88, h))
        t.SetTextThickness(u(max(0.14, min(h * 0.16, 0.34))))
        b.Add(t)

    text("NOVA", 43, 34, 3, True)
    text("RWC    /    OPTICAL BASE", 43, 40, 1.35, True)
    text("EVT  01    /    5 V", 43, 44, 1.2, True)
    text("GAMEPI13      SPI ONLY", 43, 49, 1.1, True)
    text("USB 5V", 43, 12, 1.25, True)
    text("MIC", 43, 79, 1.0, True)
    for i, s in enumerate(["G", "TX", "RX", "EN", "IO0", "3V3"]):
        text(s, 21.8, 33.5 + i * 2.65, 0.83)
    text("NOVA   /   01", 22, 60, 1.25)
    text("GAMEPI13", 42.6, 60, 0.97)
    for s, x in [("RST", 26), ("BOOT", 33), ("KEY", 52)]:
        text(s, x, 64.7, 0.86)
    text("1", 67.1, 50.8, 1.0)
    text("SPK", 67.2, 60, 0.96)
