"""Generate crisp SVG block diagram and DET latch timing/logic diagram (stdlib only)."""
from xml.sax.saxutils import escape

FONT = "-apple-system, 'PingFang SC', 'Hiragino Sans GB', 'Helvetica Neue', Arial, sans-serif"
MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"


def _svg_open(w, h, title):
    return [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (w, h, w, h),
        '<title>%s</title>' % escape(title),
        '<defs>',
        '<marker id="arr" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">',
        '<path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#334155"/>',
        '</marker>',
        '<marker id="arr-r" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">',
        '<path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#b91c1c"/>',
        '</marker>',
        '<marker id="arr-g" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">',
        '<path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#15803d"/>',
        '</marker>',
        '<marker id="arr-b" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">',
        '<path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#1d4ed8"/>',
        '</marker>',
        '<marker id="arr-o" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">',
        '<path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#c2410c"/>',
        '</marker>',
        '<marker id="arr-m" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">',
        '<path d="M 0 1.5 L 10 5 L 0 8.5 z" fill="#be185d"/>',
        '</marker>',
        '</defs>',
        '<rect x="0" y="0" width="%d" height="%d" fill="#f8fafc"/>' % (w, h),
    ]


def _banner(out, w, text):
    out.append('<rect x="18" y="14" width="%d" height="36" rx="6" fill="#fffbeb" stroke="#d97706" stroke-width="1.8"/>' % (w - 36))
    out.append('<text x="%d" y="37" text-anchor="middle" font-family="%s" font-size="13.5" font-weight="700" fill="#92400e">%s</text>' % (
        w // 2, FONT, escape(text)
    ))


def _box(out, x, y, w, h, title, lines=(), fill="#ffffff", stroke="#475569",
         hdr_fill="#e2e8f0", hdr_text="#0f172a", dash=False, rx=8, title_size=13.0, body_size=11.2,
         line_h=16.5):
    ds = ' stroke-dasharray="7,5"' if dash else ""
    out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="%d" fill="%s" stroke="%s" stroke-width="1.6"%s/>' % (
        x, y, w, h, rx, fill, stroke, ds
    ))
    hh = 26
    out.append('<path d="M %d %d h %d a %d %d 0 0 1 %d %d v %d h -%d v -%d a %d %d 0 0 1 %d -%d z" fill="%s"/>' % (
        x + rx, y, w - 2 * rx, rx, rx, rx, rx, hh - rx, w, hh - rx, rx, rx, rx, rx, hdr_fill
    ))
    out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="1"/>' % (
        x, y + hh, x + w, y + hh, stroke
    ))
    out.append('<text x="%d" y="%d" font-family="%s" font-size="%.1f" font-weight="700" fill="%s">%s</text>' % (
        x + 10, y + 17.5, FONT, title_size, hdr_text, escape(title)
    ))
    yy = y + hh + 17
    for ln in lines:
        col = "#1e293b"
        wt = "400"
        if ln.startswith("!"):
            col = "#b91c1c"
            wt = "600"
            ln = ln[1:]
        elif ln.startswith("*"):
            col = "#0369a1"
            wt = "600"
            ln = ln[1:]
        out.append('<text x="%d" y="%d" font-family="%s" font-size="%.1f" font-weight="%s" fill="%s">%s</text>' % (
            x + 10, yy, MONO if ln.startswith("  ") else FONT, body_size, wt, col, escape(ln)
        ))
        yy += line_h


def _arrow(out, pts, color="#334155", width=1.8, marker="arr", dash=False,
           label=None, lx=0, ly=0, anchor="start", label_layer=None):
    d = "M " + " L ".join("%.1f %.1f" % p for p in pts)
    ds = ' stroke-dasharray="5,4"' if dash else ""
    mk = ' marker-end="url(#%s)"' % marker if marker else ""
    out.append('<path d="%s" fill="none" stroke="%s" stroke-width="%.1f"%s%s/>' % (d, color, width, ds, mk))
    if label:
        dst = out if label_layer is None else label_layer
        pw = len(label) * 5.8 + 8
        px = lx - pw / 2 if anchor == "middle" else (lx - pw + 2 if anchor == "end" else lx - 2)
        dst.append('<rect x="%.1f" y="%.1f" width="%.1f" height="13.5" rx="3" fill="#f8fafc" opacity="0.96"/>' % (
            px, ly - 10.2, pw
        ))
        dst.append('<text x="%.1f" y="%.1f" text-anchor="%s" font-family="%s" font-size="10.0" font-weight="700" fill="%s">%s</text>' % (
            lx, ly, anchor, FONT, color, escape(label)
        ))


def write_block_diagram(path, banner):
    w, h = 1600, 990
    out = _svg_open(w, h, "RWC-H1A Core Board H Block Diagram")
    _banner(out, w, banner)
    out.append('<text x="24" y="76" font-family="%s" font-size="20" font-weight="700" fill="#0f172a">RWC-H1A Core Board H — System Block Diagram (H-draft-0.3)</text>' % FONT)
    out.append('<text x="1576" y="76" text-anchor="end" font-family="%s" font-size="12" fill="#475569">9 KiCad 10 sheets (3 .kicad_sch files) | 0 TBD-PINOUT | KiCad 10.0.9 ERC 0e/0w</text>' % FONT)

    # Outer core board frame (gutters reserved for orthogonal routing!)
    out.append('<rect x="336" y="92" width="914" height="662" rx="12" fill="#f1f5f9" stroke="#1e3a8a" stroke-width="2" stroke-dasharray="9,6"/>')
    out.append('<text x="354" y="112" font-family="%s" font-size="13.5" font-weight="700" fill="#1e3a8a">Core Board H  (core-board-h.kicad_sch + 4× port_channel + 4× det_latch)</text>' % FONT)

    # Dedicated orthogonal routing arrows (strictly inside gutters — labels painted after all lines)
    lbls = []
    # Gutter 1: x = 266..364
    _arrow(out, [(266, 168), (364, 168)], "#b91c1c", 2.4, "arr-r", label="W05 +12V", lx=312, ly=162, anchor="middle", label_layer=lbls)
    _arrow(out, [(266, 198), (364, 198)], "#b91c1c", 1.9, "arr-r", label="W06b +5V", lx=312, ly=192, anchor="middle", label_layer=lbls)
    _arrow(out, [(266, 228), (288, 228), (288, 288), (624, 288), (624, 480), (658, 480)],
           "#4338ca", 1.5, "arr", dash=True, label="W07 I2C", lx=314, ly=292, anchor="middle", label_layer=lbls)
    _arrow(out, [(266, 252), (278, 252), (278, 650), (364, 650)],
           "#b45309", 1.5, "arr", label="W07b sig", lx=312, ly=644, anchor="middle", label_layer=lbls)
    _arrow(out, [(266, 336), (308, 336), (308, 128), (796, 128), (796, 140)],
           "#1d4ed8", 1.8, "arr-b", label="W08b USB-C", lx=492, ly=132, anchor="middle", label_layer=lbls)
    _arrow(out, [(266, 376), (364, 376)],
           "#c2410c", 1.8, "arr-o", label="W08 Hub", lx=312, ly=370, anchor="middle", label_layer=lbls)
    _arrow(out, [(266, 416), (318, 416), (318, 272), (616, 272), (616, 190), (658, 190)],
           "#475569", 1.5, "arr", dash=True, label="W09 UART0", lx=492, ly=276, anchor="middle", label_layer=lbls)
    _arrow(out, [(266, 560), (300, 560), (300, 684), (364, 684)],
           "#b45309", 1.5, "arr", label="W09b UI", lx=322, ly=678, anchor="middle", label_layer=lbls)

    # Gutter 2: x = 608..658, and horizontal channels y = 288, 444, 598
    _arrow(out, [(608, 168), (658, 168)], "#b91c1c", 1.8, "arr-r", label="+3V3", lx=633, ly=162, anchor="middle", label_layer=lbls)
    # USB2514B -> 4 ports via channel y = 444 into Gutter 3 (x = 958)
    _arrow(out, [(608, 386), (634, 386), (634, 444), (958, 444), (958, 186), (988, 186)], "#c2410c", 1.5, "arr-o")
    _arrow(out, [(958, 444), (958, 326), (988, 326)], "#c2410c", 1.5, "arr-o")
    _arrow(out, [(958, 444), (958, 466), (988, 466)], "#c2410c", 1.5, "arr-o")
    _arrow(out, [(958, 444), (958, 606), (988, 606)], "#c2410c", 1.5, "arr-o", label="DN1-4", lx=916, ly=448, anchor="middle", label_layer=lbls)
    # Reset gate -> ~RST_SYS into TCA9546A & 4 ports via channel y = 598 into Gutter 3 (x = 968)
    _arrow(out, [(608, 536), (638, 536), (638, 598), (968, 598), (968, 204), (988, 204)], "#be185d", 1.5, "arr-m")
    _arrow(out, [(968, 598), (968, 344), (988, 344)], "#be185d", 1.5, "arr-m")
    _arrow(out, [(968, 598), (968, 484), (988, 484)], "#be185d", 1.5, "arr-m")
    _arrow(out, [(968, 598), (968, 624), (988, 624)], "#be185d", 1.5, "arr-m", label="~RST_SYS", lx=910, ly=602, anchor="middle", label_layer=lbls)
    _arrow(out, [(730, 598), (730, 610)], "#be185d", 1.4, "arr-m")
    # MCU -> TCA9535 -> TCA9546A vertical I2C
    _arrow(out, [(798, 434), (798, 456)], "#4338ca", 1.8, "arr", label="I2C", lx=816, ly=449, anchor="middle", label_layer=lbls)
    _arrow(out, [(798, 590), (798, 610)], "#4338ca", 1.8, "arr")
    # MCU -> Ports (bus/SEL/ID/DET/LATCH_RST) via Gutter 3 (x = 948)
    _arrow(out, [(938, 224), (988, 224)], "#1d4ed8", 1.7, "arr-b", label="GPIO/BUS", lx=963, ly=218, anchor="middle", label_layer=lbls)
    _arrow(out, [(948, 224), (948, 642), (988, 642)], "#1d4ed8", 1.5, "arr-b")
    _arrow(out, [(948, 364), (988, 364)], "#1d4ed8", 1.5, "arr-b")
    _arrow(out, [(948, 504), (988, 504)], "#1d4ed8", 1.5, "arr-b")
    # TCA9535 & TCA9546A -> Ports via Gutter 3 (x = 978)
    _arrow(out, [(938, 522), (988, 522)], "#4338ca", 1.5, "arr")
    _arrow(out, [(938, 662), (988, 662)], "#4338ca", 1.5, "arr")
    # Analog/UI <-> MCU (x = 648)
    _arrow(out, [(608, 668), (648, 668), (648, 356), (658, 356)], "#b45309", 1.4, "arr")
    out.extend(lbls)

    # Left column: external interfaces
    _box(out, 24, 134, 242, 134, "Power Board (ERC 0e/0w)", [
        "3S3P 11.1 V (7.5 Ah, 83.25 Wh)",
        "J5 → J1 XT30: +12V (W05)",
        "J8 → J6 XT30: +5V (W06b, key!)",
        "J7 → J2 GH-4P: INA219 0x45 (W07)",
        "J9 → J7 GH-3P: ESTOP_OK/VBAT (W07b)",
        "Dual TPS568230 (8 A + 8 A)",
    ], hdr_fill="#fee2e2", stroke="#dc2626")

    _box(out, 24, 298, 242, 148, "Raspberry Pi 5 (Host)", [
        "USB-A → J5 USB-C (W08b)",
        "  /dev/rwc-core (RWC H Core)",
        "  VBUS isolated (no back-feed)",
        "USB-A → J4 GH-4P (W08)",
        "  USB2514B-AEZC upstream",
        "GPIO UART → J3 GH-3P (W09)",
        "  UART0 TX/RX/GND debug/flash",
    ], hdr_fill="#dbeafe", stroke="#2563eb")

    _box(out, 24, 492, 242, 122, "Back-Panel UI (W09b)", [
        "J8 GH1.25-6P (cables.csv W09b)",
        "Confirm btn → ~CONFIRM (IO47)",
        "RGB LED ring (anode +5V)",
        "3× 2N7002 low-side (active-H)",
        "Parallel bench SW3 on board",
    ], hdr_fill="#fef3c7", stroke="#d97706")

    _box(out, 24, 636, 242, 98, "Legend & Status", [
        "*All 7 IC pinouts verified (0 TBD)",
        "*KiCad 10.0.9 ERC: 0e / 0w",
        "!Red: power/current limit notes",
        "Schematic-only: NO PCB/Gerber",
    ], hdr_fill="#e2e8f0", stroke="#64748b")

    # Inside Core Board H — Left sub-column (x=364..608)
    _box(out, 364, 140, 244, 118, "Power Entry & 3.3 V Buck", [
        "J1 +12V → F1 (30 A) → SMF15A",
        "!  4× 8.04 A = 32.2 A > 30 A XT30",
        "J6 +5V → F2 (10 A) → SMF5.0A",
        "U2 TLV62569: 5V → 3.33V (2 A)",
        "  L1 2.2µH, 100k/22k FB",
    ], hdr_fill="#fee2e2", stroke="#b91c1c")

    _box(out, 364, 300, 244, 134, "U4 USB2514B-AEZC (4-Port)", [
        "*36-pin SQFN (DS00001692C)",
        "J4 → U5 USBLC6 → UP D+/D−",
        "VBUS_DET 100k/100k (~2.5 V)",
        "Y1 ABM8 24 MHz (27p), RBIAS 12k",
        "~OCS1..4 10k PU | TEST=GND",
        "DN1 Neck | DN2/3 Sh | DN4 Waist",
    ], hdr_fill="#ffedd5", stroke="#c2410c")

    _box(out, 364, 464, 244, 120, "Reset & E-STOP Gate", [
        "U8 MAX809S (2.93 V) → ~POR",
        "U9 '1G08: ~POR · SYS_ARM",
        "U10 '1G97: · ESTOP_OK",
        "Clears 4× det_latch + U7 RST",
        "SYS_ARM/LATCH_RST: 10k PD",
    ], hdr_fill="#fce7f3", stroke="#be185d")

    _box(out, 364, 616, 244, 106, "Sense & RGB Drivers", [
        "J7.1 ESTOP_OK → 1k+100k PD → IO42",
        "  (low or open wire = pressed)",
        "J7.2 VBAT → 100k/22k → IO1",
        "Q1-Q3 2N7002 ← P1.4-1.6 → J8",
    ], hdr_fill="#fef3c7", stroke="#b45309")

    # Center sub-column: MCU + I2C (x=658..938)
    _box(out, 658, 140, 280, 294, "U1 ESP32-S3-WROOM-1-N8", [
        "*8 MB flash, no PSRAM (KiCad 10)",
        "  IO19/20   Native USB (J5)",
        "  IO43/44   UART0 debug (J3)",
        "  IO17/18/16 BUS_A TX/RX/DIR",
        "  IO4/5/6   BUS_B TX/RX/DIR",
        "  IO15/13/14/7 SEL_P1..P4",
        "  IO8/9     I2C SDA/SCL (2.2k)",
        "  IO10/11/12/21 ID_P1..P4 (OD)",
        "  IO38..41  DET_P1..P4 (10k PU)",
        "  IO42      ESTOP_OK (lo=pressed)",
        "  IO47      ~CONFIRM (lo=on)",
        "  IO1       VBAT_ADC (2.27V)",
        "  IO2       LATCH_RST (FW ok)",
        "  IO48      SYS_ARM   (FW ok)",
        "  Strap: IO0=BOOT, 3/45/46=NC",
    ], hdr_fill="#dbeafe", stroke="#1d4ed8")

    _box(out, 658, 456, 280, 134, "U6 TCA9535PWR (I2C 0x21)", [
        "A0=+3V3, A1=A2=GND (400 kHz)",
        "P0.0-0.3: EN_5V_MCU (100k PD)",
        "P0.4-0.7: EN_12V_MCU (100k PD)",
        "P1.0-1.3: ~FLT in (10k PU)",
        "P1.4-1.6: LED_R/G/B (active-H)",
        "P1.7 RAIL12_OK in (+12V 180k/100k)",
    ], hdr_fill="#e0e7ff", stroke="#4338ca")

    _box(out, 658, 610, 280, 116, "U7 TCA9546APWR (I2C 0x70)", [
        "A0=A1=A2=GND; ~RESET=~RST_SYS",
        "Ch0 Neck | Ch1 R-Sh",
        "Ch2 L-Sh | Ch3 Waist",
        "Up 2.2k || Down 4.7k = 1.50k",
        "I_OL = 2.2 mA <= 3 mA (1 ch)",
    ], hdr_fill="#e0e7ff", stroke="#4338ca")

    # Right sub-column inside Core Board H: 4 port sheet instances (x=988..1230)
    port_info = [
        ("P1_Port0_Neck (FW 0)", "J10A/J10B (W11) | BUS_A | DN1", "Head: S7-S8, face, cam, audio"),
        ("P2_Port1_RShoulder (FW 1)", "J12A/J12B (W13) | BUS_B | DN2", "!R-Arm 8A + P1 2.5A = 10.5A > 8A"),
        ("P3_Port2_LShoulder (FW 2)", "J13A/J13B (W13) | BUS_B | DN3", "!L-Arm 8A + P1 2.5A = 10.5A > 8A"),
        ("P4_Port3_Waist (FW 3)", "J11A/J11B (W12) | BUS_A | DN4", "Base A: S11-S14, IMU 0x6A"),
    ]
    for i, (pt, p1, p2) in enumerate(port_info):
        py = 148 + i * 140
        _box(out, 988, py, 242, 114, pt, [
            "port_channel + det_latch (ref %dxx)" % (i + 1),
            p1,
            "5V 1.2A | 12V 8A | USB | I2C",
            "DET 10k PU + PREBREAK → latch",
        ], hdr_fill="#dcfce7", stroke="#15803d")
        _box(out, 1290, py + 12, 286, 90, "A-Side Port Board → Module", [
            p2,
            "Mini-Fit Jr. 6P + GH1.25-10P",
            "15 pogo pins (6 pwr + 9 sig) + PB",
        ], hdr_fill="#f1f5f9", stroke="#64748b")
        _arrow(out, [(1230, py + 57), (1290, py + 57)], "#15803d", 2.2, "arr-g")

    # Bottom zoom strip
    out.append('<rect x="24" y="772" width="1552" height="196" rx="10" fill="#ffffff" stroke="#15803d" stroke-width="1.8"/>')
    out.append('<text x="42" y="798" font-family="%s" font-size="14.5" font-weight="700" fill="#14532d">Inside One port_channel.kicad_sch (instantiated 4×: P1..P4)</text>' % FONT)
    zoom_cards = [
        ("A. 5 V eFuse", ["U01 TPS2557DRBR (SLVS931)", "R01=82.5k 1% (1.20–1.55 A)", "EN ← EN_5V_MCU·ARMED", "~FAULT → wired-OR ~FLT", "OUT → 1µF + ESD → J01.3"]),
        ("B/J. 12 V eFuse", ["U02 TPS259824LNRGER (2-EP)", "R02=182Ω (8.04 A), 16.9V OV", "C06=2.2n (~5.2ms), C07=10n", "U14+Q02: EN_12V·~PG → ~FLT", "OUT → 1µF + SMF15A → J01"]),
        ("C/D. DET & Latch", ["DET 10k PU + 1k/10n RC", "PREBREAK 10k PU + RC", "U13 + det_latch (U51-54)", "Q = PORT_ARMED", "Q01 ~FLT on LATCH_TRIP"]),
        ("E. USB Switch", ["U06 '1G97: ~OE=~EN_5V", "U07 TS3USB221DRCR (SCDS220)", "S=GND, EPAD(11)=GND", "USB_GND → 1Ω || 100nF", "USB opens with 5 V"]),
        ("F. Servo Bus", ["SEL_ACT = SEL·ARMED", "2× SN74LVC1G126DBVR", "TI SCES224 (SOT-23-5)", "TX=SEL·DIR, RX=SEL·~DIR", "33Ω + 10k PU + ESD"]),
        ("G/H. ID, I2C, Conn", ["ID: 2.2k PU + 22Ω + ESD", "I2C: 4.7k PU downstream", "U08 TPD4E05U06 (0.5 pF)", "J01 Mini-Fit 6P (draft)", "J02 GH1.25-10P (9=NC)"]),
    ]
    cw, gap = 236, 18
    for i, (zt, zl) in enumerate(zoom_cards):
        _box(out, 42 + i * (cw + gap), 814, cw, 134, zt, zl,
             fill="#f8fafc", hdr_fill="#dcfce7", stroke="#16a34a", title_size=12.5, body_size=11.0)

    out.append('</svg>')
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def write_det_latch(path, banner):
    w, h = 1600, 1150
    out = _svg_open(w, h, "RWC-H1A Core Board H DET Hardware Latch Logic and Timing")
    _banner(out, w, banner)
    out.append('<text x="24" y="76" font-family="%s" font-size="20" font-weight="700" fill="#0f172a">DET Hardware Hot-Plug Latch — Logic, Timing &amp; Truth Table (det_latch.kicad_sch)</text>' % FONT)
    out.append('<text x="1576" y="76" text-anchor="end" font-family="%s" font-size="12" fill="#475569">All 4 latch ICs (U51-U54) use verified KiCad 10 symbols</text>' % FONT)

    # Top panel: Gate-level logic
    out.append('<rect x="24" y="96" width="1552" height="328" rx="10" fill="#ffffff" stroke="#334155" stroke-width="1.6"/>')
    out.append('<text x="42" y="120" font-family="%s" font-size="14" font-weight="700" fill="#0f172a">1. Gate-Level Circuit (Zero Software in Detach / Pre-Break / E-STOP Cutoff Path)</text>' % FONT)

    _box(out, 46, 140, 235, 118, "Top Sheet Reset Gate", [
        "U8 MAX809S → ~POR",
        "U9 '1G08: ~POR · SYS_ARM",
        "U10 '1G97: · ESTOP_OK",
        "→ ~RST_SYS (global clear)",
    ], hdr_fill="#fce7f3", stroke="#be185d")

    _box(out, 46, 278, 235, 120, "DET & Pre-Break Front-End", [
        "DET_RAW: 10k PU + ESD + 1k/10n",
        "  (tau_rise ~0.11 ms; low=seated)",
        "PREBREAK: 10k PU + ESD + 1k/10n",
        "  (strap GND if series with DET)",
    ], hdr_fill="#e0f2fe", stroke="#0284c7")

    _box(out, 326, 194, 178, 124, "U13 74LVC1G97", [
        "port_channel",
        "IN0 = GND",
        "IN1 = ~RST_SYS",
        "IN2 = PB_FILT",
        "Y = RST_PB_N",
    ], hdr_fill="#e0f2fe", stroke="#0284c7")

    # Dashed det_latch.kicad_sch box (extra room on right so TRIP label sits cleanly in gap)
    out.append('<rect x="546" y="132" width="584" height="272" rx="10" fill="#f0fdf4" stroke="#15803d" stroke-width="2" stroke-dasharray="8,5"/>')
    out.append('<text x="562" y="154" font-family="%s" font-size="12.8" font-weight="700" fill="#15803d">det_latch.kicad_sch  (U51..U54, instantiated 4×: 15x/25x/35x/45x)</text>' % FONT)

    _box(out, 566, 168, 174, 108, "U51 74LVC1G97", [
        "IN0 = GND (Schmitt)",
        "IN1 = RST_PB_N",
        "IN2 = DET_N",
        "Y = DET_OK",
    ], hdr_fill="#dcfce7", stroke="#15803d")

    _box(out, 566, 286, 174, 108, "U52 74LVC1G97", [
        "IN0 = GND",
        "IN1 = LATCH_RST (IO2)",
        "IN2 = EN_5V_MCU",
        "Y = CLK_INT (100k PD)",
    ], hdr_fill="#dcfce7", stroke="#15803d")

    _box(out, 778, 186, 162, 144, "U53 74LVC1G74", [
        "D    ← DET_OK",
        "~CLR ← DET_OK (async)",
        "~PRE ← +3V3 (tied)",
        "CLK  ← CLK_INT (↑)",
        "Q    → PORT_ARMED",
        "~Q   → PORT_ARMED_N",
    ], hdr_fill="#bbf7d0", stroke="#166534")

    _box(out, 972, 276, 144, 112, "U54 74LVC1G08", [
        "A ← EN_5V_MCU",
        "B ← ~Q",
        "Y → LATCH_TRIP",
        "(sub-poll bounce)",
    ], hdr_fill="#dcfce7", stroke="#15803d")

    _box(out, 1196, 140, 356, 256, "Port Output Gating (port_channel)", [
        "U03 '1G08: EN_5V_EFF  = EN_5V_MCU  · PORT_ARMED",
        "  → U01 TPS2557DRBR EN (1.20 A min / 1.35 A nom)",
        "U04 '1G08: EN_12V_EFF = EN_12V_MCU · PORT_ARMED",
        "  → U02 TPS259824LNRGER EN (8.04 A, 16.9 V OVLO)",
        "U14+Q02: EF12_FLT = EN_12V_EFF · ~PG → ~FLT",
        "  (blocks PG=0 false trip during Power5!)",
        "U06 '1G97: USB_OE_N   = ~EN_5V_EFF → TS3USB221",
        "U05 '1G08: SEL_ACT    = SEL · PORT_ARMED",
        "  → U11/U12 SN74LVC1G126DBVR Hi-Z",
        "Q01 2N7002: LATCH_TRIP → wired-OR ~FLT (10k PU)",
        "DET_MCU also feeds ESP32-S3 DET_PIN[0..3]",
    ], hdr_fill="#dbeafe", stroke="#1d4ed8")

    _arrow(out, [(281, 198), (304, 198), (304, 240), (326, 240)], "#be185d", marker="arr-m")
    _arrow(out, [(281, 330), (304, 330), (304, 282), (326, 282)], "#0284c7", marker="arr-b")
    _arrow(out, [(281, 360), (522, 360), (522, 244), (566, 244)], "#0284c7", marker="arr-b", label="DET_N", lx=404, ly=354)
    _arrow(out, [(504, 256), (520, 256), (520, 214), (566, 214)], "#0284c7", marker="arr-b")
    _arrow(out, [(740, 218), (778, 218)], "#15803d", marker="arr-g")
    _arrow(out, [(740, 218), (760, 218), (760, 244), (778, 244)], "#15803d", marker="arr-g")
    _arrow(out, [(740, 338), (762, 338), (762, 280), (778, 280)], "#15803d", marker="arr-g")
    _arrow(out, [(940, 298), (956, 298), (956, 332), (972, 332)], "#15803d", marker="arr-g")
    _arrow(out, [(940, 250), (1196, 250)], "#166534", 2.2, "arr-g", label="PORT_ARMED", lx=1020, ly=242)
    _arrow(out, [(1116, 332), (1196, 332)], "#b91c1c", 1.8, "arr-r", label="TRIP", lx=1162, ly=324, anchor="middle")

    # Middle panel: Digital timing waveform (9 phases)
    out.append('<rect x="24" y="442" width="1552" height="338" rx="10" fill="#ffffff" stroke="#334155" stroke-width="1.6"/>')
    out.append('<text x="42" y="466" font-family="%s" font-size="14" font-weight="700" fill="#0f172a">2. Functional Timing Waveform (Not to Scale — Async Clear Happens Immediately in Hardware)</text>' % FONT)

    x0, tw = 220, 145
    phases = [
        ("1. POR", "#fee2e2"), ("2. Unseated", "#f1f5f9"), ("3. Seated\nUnarmed", "#fef9c3"),
        ("4. Arm &\nPower-Up", "#dcfce7"), ("5. Mid-Run\nDetach", "#fee2e2"),
        ("6. Bounce\n(no reset!)", "#ffedd5"), ("7. Drop EN5\n& Re-Arm", "#dcfce7"),
        ("8. E-STOP\nActive", "#fee2e2"), ("9. E-STOP\nReleased", "#ffedd5"),
    ]
    for i, (pl, bg) in enumerate(phases):
        px = x0 + i * tw
        out.append('<rect x="%d" y="478" width="%d" height="278" fill="%s" opacity="0.55"/>' % (px, tw, bg))
        out.append('<line x1="%d" y1="478" x2="%d" y2="756" stroke="#cbd5e1" stroke-width="1" stroke-dasharray="3,3"/>' % (px, px))
        for li, line in enumerate(pl.split("\n")):
            out.append('<text x="%d" y="%d" text-anchor="middle" font-family="%s" font-size="11.2" font-weight="700" fill="#334155">%s</text>' % (
                px + tw // 2, 494 + li * 13, FONT, escape(line)
            ))

    waves = [
        ("~POR (U8)", "#be185d", [(0, 0), (1, 1), (9, 1)]),
        ("SYS_ARM (IO48)", "#be185d", [(0, 0), (1, 1), (9, 1)]),
        ("ESTOP_OK (IO42)", "#dc2626", [(0, 1), (7, 0), (8, 1), (9, 1)]),
        ("DET_N (0=seated)", "#0284c7", [(0, 0), (1, 1), (2, 0), (4, 1), (5, 0), (9, 0)]),
        ("LATCH_RST (IO2)", "#0f766e", [(0, 0), (0.35, 1), (0.55, 0), (1.35, 1), (1.55, 0),
                                        (3.2, 1), (3.4, 0), (5.4, 1), (5.6, 0), (6.45, 1), (6.65, 0), (9, 0)]),
        ("EN_5V_MCU (U6)", "#4338ca", [(0, 0), (2.4, 1), (2.9, 0), (3.65, 1), (6.15, 0), (6.8, 1), (9, 1)]),
        ("PORT_ARMED (Q)", "#15803d", [(0, 0), (3.2, 1), (4, 0), (6.45, 1), (7, 0), (9, 0)]),
        ("EN_5V_EFF (U01)", "#16a34a", [(0, 0), (3.65, 1), (4, 0), (6.8, 1), (7, 0), (9, 0)]),
        ("LATCH_TRIP (~FLT=L)", "#b91c1c", [(0, 0), (2.4, 1), (2.9, 0), (4, 1), (6.15, 0), (7, 1), (9, 1)]),
    ]
    for wi, (wlab, col, segs) in enumerate(waves):
        yc = 528 + wi * 26
        out.append('<text x="208" y="%d" text-anchor="end" font-family="%s" font-size="11.2" font-weight="600" fill="%s">%s</text>' % (
            yc + 4, MONO, col, escape(wlab)
        ))
        pts = []
        prev_v = segs[0][1]
        for t, v in segs:
            xx = x0 + t * tw
            yy_prev = yc - 8 if prev_v else yc + 7
            yy = yc - 8 if v else yc + 7
            if pts and v != prev_v:
                pts.append((xx, yy_prev))
            pts.append((xx, yy))
            prev_v = v
        d = "M " + " L ".join("%.1f %.1f" % p for p in pts)
        out.append('<path d="%s" fill="none" stroke="%s" stroke-width="2.1"/>' % (d, col))

    out.append('<text x="996" y="771" text-anchor="middle" font-family="%s" font-size="11.0" font-weight="600" fill="#9a3412">Cross-port LATCH_RST pulse in Phase 6 is blocked by U52 because EN_5V_MCU is still HIGH.</text>' % FONT)

    # Bottom panel: Truth table
    out.append('<rect x="24" y="798" width="1552" height="334" rx="10" fill="#ffffff" stroke="#334155" stroke-width="1.6"/>')
    out.append('<text x="42" y="822" font-family="%s" font-size="14" font-weight="700" fill="#0f172a">3. Verified Sequential Truth Table (Checked Against Extracted Gate-Level Netlist in tools/verify_sch.py)</text>' % FONT)

    cols = [
        ("Scenario", 240), ("~POR", 58), ("ARM", 58), ("ESTOP_OK", 76), ("DET_N", 64), ("PB_N", 58),
        ("LATCH_RST", 92), ("EN_5V_MCU", 92), ("Q (ARMED)", 88), ("EN_5V/12V", 92),
        ("~USB_OE", 78), ("TRIP (~FLT=L)", 108), ("Hardware Behavior / Note", 408),
    ]
    tx, ty = 42, 836
    rh = 22
    out.append('<rect x="%d" y="%d" width="1512" height="%d" fill="#1e293b"/>' % (tx, ty, rh))
    cx = tx
    for cname, cw in cols:
        out.append('<text x="%d" y="%d" font-family="%s" font-size="10.8" font-weight="700" fill="#ffffff">%s</text>' % (
            cx + 6, ty + 15, FONT, escape(cname)
        ))
        cx += cw

    rows = [
        ("1. POR (even w/ glitch)", "0", "0", "1", "X", "0", "↑", "0/1", "0", "OFF", "1 (off)", "0 if EN5=0", "Async ~CLR=0; module cannot power on at boot"),
        ("2. Unseated (arm try)", "1", "1", "1", "1", "0", "↑", "0/1", "0", "OFF", "1 (off)", "1 if EN5=1", "DET_OK=0 holds ~CLR=0; clock ignored"),
        ("3. Seated, unarmed", "1", "1", "1", "0", "0", "0", "0/1", "0", "OFF", "1 (off)", "1 if EN5=1", "No rising edge yet; Q holds 0 even if EN5=1"),
        ("4. Seated, armed", "1", "1", "1", "0", "0", "↑ then 0", "0→1", "1", "ON", "0 (on)", "0 (ok)", "Pulse LATCH_RST while EN5=0, then enable 5V→12V"),
        ("5. Mid-run detach", "1", "1", "1", "0→1", "0", "0", "1", "0", "OFF", "1 (off)", "1 (fault)", "Immediate async clear; cuts 5V/12V/USB/BUS"),
        ("6a. Bounce (no reset)", "1", "1", "1", "1→0", "0", "0", "1", "0", "OFF", "1 (off)", "1 (fault)", "Stays latched OFF; Q01 flags ~FLT to MCU"),
        ("6b. Bounce + x-port ↑", "1", "1", "1", "0", "0", "↑", "1", "0", "OFF", "1 (off)", "1 (fault)", "U52 gates CLK_INT=0 while EN_5V_MCU=1"),
        ("7. Drop EN5 & re-arm", "1", "1", "1", "0", "0", "↑ then 0", "0→1", "1", "ON", "0 (on)", "0 (ok)", "Firmware clears EN5=0 first, re-IDs, then pulses"),
        ("8. E-STOP active/rel.", "1", "1", "0→1", "0", "0", "0", "1", "0", "OFF", "1 (off)", "1 (fault)", "U10 clears ~RST_SYS; stays OFF after release"),
        ("9. MCU soft reset", "1", "0→1", "1", "0", "0", "0", "1", "0", "OFF", "1 (off)", "1 (fault)", "SYS_ARM 10k PD clears ports (TCA9535 has no RST)"),
        ("10. Pre-break open", "1", "1", "1", "0", "1→0", "0", "1", "0", "OFF", "1 (off)", "1 (fault)", "U13 cuts power before DET pogo breaks contact"),
        ("11. ESTOP_OK wire open", "1", "1", "0", "0", "0", "↑ then 0", "0→1", "0", "OFF", "1 (off)", "1 if EN5=1", "R14 pulls low (W07b open, power board off): cannot arm"),
    ]
    for ri, rvals in enumerate(rows):
        ry = ty + rh + ri * rh
        bg = "#f8fafc" if ri % 2 == 0 else "#ffffff"
        if ri in (3, 7):
            bg = "#f0fdf4"
        out.append('<rect x="%d" y="%d" width="1512" height="%d" fill="%s" stroke="#e2e8f0" stroke-width="0.8"/>' % (tx, ry, rh, bg))
        cx = tx
        for ci, (val, (_, cw)) in enumerate(zip(rvals, cols)):
            col = "#0f172a"
            wt = "600" if ci in (0, 8, 9) else "400"
            if ci in (8, 9) and val in ("ON", "1"):
                col = "#15803d"
            elif ci == 11 and val.startswith("1"):
                col = "#b91c1c"
            out.append('<text x="%d" y="%d" font-family="%s" font-size="10.4" font-weight="%s" fill="%s">%s</text>' % (
                cx + 6, ry + 15, MONO if 1 <= ci <= 10 else FONT, wt, col, escape(val)
            ))
            cx += cw

    out.append('</svg>')
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
