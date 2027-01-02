#!/usr/bin/env python3
"""Write a native hierarchical schematic and its project-local symbol library.
Use after pack.py. Coordinates use KiCad's 50 mil schematic grid. Global labels
are intentional: net names must survive paging and XML netlist export intact.
"""

from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import argparse
import hashlib
import json
import math
import re
import uuid

BASE = Path(__file__).resolve().parents[1]
LIB = "Node1_Symbols"
PITCH = 1.27
SECTIONS = {
    "power": ("Input protection and DC rails", "DC INPUT  /  +3V8  /  +3V3  /  +5V"),
    "core": ("Main controller", "PROCESSOR  /  CONTROL  /  LOCAL INTERFACES"),
    "ethernet": ("Ethernet", "NETWORK CONTROLLER  /  LINE INTERFACE"),
    "cell": ("Cellular and USB", "RADIO  /  SIM  /  USB"),
    "field": ("Industrial interfaces", "FIELD BUS  /  ANALOG  /  OPTOCOUPLERS"),
    "expansion": ("Expansion", "BUS CONTROLLERS  /  MODULE CONNECTIONS"),
    "service": ("Service interfaces", "USB SERIAL  /  STORAGE  /  RTC"),
}


def uid(token):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:node1:sch:" + token))


ROOT = uid("root")


def q(s):
    return json.dumps(str(s), ensure_ascii=False)


def xy(x, y):
    return f"{round(x * PITCH, 4):g} {round(y * PITCH, 4):g}"


def effects(size=1.27, just="", hide=False, bold=False):
    return (
        f"(effects (font (size {size} {size})"
        + (" (bold yes)" if bold else "")
        + ")"
        + (f" (justify {just})" if just else "")
        + (" (hide yes)" if hide else "")
        + ")"
    )


def prop(name, value, x, y, size=1.27, hide=False, just="", bold=False):
    return f"(property {q(name)} {q(value)} (at {xy(x, y)} 0) {effects(size, just, hide, bold)})"


def txt(content, x, y, size=1.27, bold=False, sheet="index"):
    return (
        f"(text {q(content)} (exclude_from_sim no) (at {xy(x, y)} 0) "
        f'{effects(size, "left", False, bold)} (uuid "{uid(sheet + ":text:" + content + xy(x, y))}"))'
    )


def rule(x1, y1, x2, y2, tag):
    return (
        f"(polyline (pts (xy {xy(x1, y1)}) (xy {xy(x2, y2)})) "
        f"(stroke (width 0.2) (type solid) (color 85 119 137 1)) (fill (type none)) "
        f'(uuid "{uid("line:" + tag + xy(x1, y1))}"))'
    )


def wire(x1, y1, x2, y2, tag):
    return (
        f"(wire (pts (xy {xy(x1, y1)}) (xy {xy(x2, y2)})) "
        f'(stroke (width 0) (type default)) (uuid "{uid("wire:" + tag)}"))'
    )


def label(net, x, y, left, tag):
    e = effects(1.27, "right" if left else "left")
    return (
        f"(global_label {q(net)} (shape bidirectional) (at {xy(x, y)} {180 if left else 0}) "
        f'{e} (uuid "{uid("net:" + tag)}"))'
    )


def line(*points, thick=0.254):
    pts = " ".join(f"(xy {xy(x, y)})" for x, y in points)
    return f"(polyline (pts {pts}) (stroke (width {thick}) (type default)) (fill (type none)))"


def rect(x1, y1, x2, y2):
    return (
        f"(rectangle (start {xy(x1, y1)}) (end {xy(x2, y2)}) "
        "(stroke (width 0.254) (type default)) (fill (type background)))"
    )


def circle(x, y, r):
    return (
        f"(circle (center {xy(x, y)}) (radius {r * PITCH:g}) (stroke (width 0.254) (type default)) (fill (type none)))"
    )


def ptype(part, number, name, net):
    """Use documented electrical roles. Passive parts, connectors and protection
    devices remain passive. Do not infer outputs on configurable module pins."""
    prefix = re.sub("[0-9]+$", "", part["ref"])
    if prefix == "#FLG":
        return "power_out"
    if prefix == "BT" and number == "1":
        return "power_out"
    if prefix != "U":
        return "passive"
    v = part["value"].upper()
    for key, types in {
        "LMR51635": "iiPPop",
        "TCAN1042": "iPPoPbbi",
        "THVD1450": "oiiiPbbP",
        "TRS3232": "popppooioiioioPP",
        "ADS1115": "icPiiiiPbi",
        "EL357N": "pppc",
        "TLP172A": "pppp",
        "TPL5010": "PPpioc",
        "TCA9539": "cii" + "b" * 8 + "P" + "b" * 8 + "iibP",
        "MCP2518FD": "oiocoiPcciitiP",
        "SC16IS752": "oioiiioPiiipibciobbbbPoibbbb",
        "CH340B": "PoiPbbipiiiioooP",
        "DS3231": "cPcc" + "p" * 8 + "PPbi",
        "TPS2051B": "OPciP",
        "CH334R": "bbbbbbbbibbPPPoi",
        "TS3USB221A": "bbbbPibbiP",
        "FSA2567": "pipppPpppppppPppp",
        "MFF2": "Ppbppiiip",
    }.items():
        if v.startswith(key) and number.isdigit() and int(number) in range(1, len(types) + 1):
            return {
                "i": "input",
                "o": "output",
                "P": "power_in",
                "p": "passive",
                "c": "open_collector",
                "b": "bidirectional",
                "t": "tri_state",
                "O": "power_out",
            }[types[int(number) - 1]]
    if v.startswith("ML307R"):
        if name in {"PWR_ON_OFF", "RESET", "UART0_RXD", "DBG_RXD", "BOOT_MODE"}:
            return "input"
        if name in {"USIM_RST", "USIM_CLK", "UART0_TXD", "DBG_TXD", "STATE"}:
            return "output"
        if name in {"USIM_PWR", "VDD_EXT"}:
            return "power_out"
        if name == "USB_VBUS":
            return "power_in"
    if v.startswith("ESP32"):
        if name == "EP":
            return "power_in"
        if name == "EN":
            return "input"
    if v == "W5500":
        if name == "AVDD":
            return "power_in"
        if name == "1V2O":
            return "power_out"
        if name in {"TXN", "TXP", "TOCAP", "XO", "SPDLED", "LINKLED", "DUPLED", "ACTLED"}:
            return "output"
        if name in {"RXN", "RXP", "RSVD", "XI", "SCSn", "SCLK", "MOSI", "RSTn", "PMODE0", "PMODE1", "PMODE2"}:
            return "input"
        if name == "MISO":
            return "tri_state"
        if name == "INTn":
            return "open_collector"
        if name in {"EXRES1", "DNC", "NC", "VBG"}:
            return "passive"
    if name.upper() in {"VCC", "VDD", "VSS", "GND", "AGND", "DGND", "PGND", "VIO", "3V3", "VIN", "VBAT", "VCCIO"}:
        if net in {"+3V3", "+5V", "+3V8", "P_VIN", "GND"}:
            return "power_in"
    return "bidirectional" if net else "passive"


def shape(part):
    ref = part["ref"]
    prefix = re.sub("[0-9]+$", "", ref)
    names = part["names"]
    pins = list(part["pins"].items())
    n = len(pins)
    boxes, pp = [], []
    small = n == 2 and prefix in {"R", "C", "L", "F", "JP", "FB", "Y", "D", "LED", "SW", "BT"}
    if n == 1:
        w, h = 1, 1
        boxes.append(circle(0, 0, 1))
        pp.append((pins[0], -4, 0, 0))
    elif small:
        w, h = 3, 2
        pp = [(pins[0], -6, 0, 0), (pins[1], 6, 0, 180)]
        if prefix == "C":
            boxes.extend(
                [
                    line((-3, 0), (-0.55, 0)),
                    line((0.55, 0), (3, 0)),
                    line((-0.55, -1.65), (-0.55, 1.65), thick=0.38),
                    line((0.55, -1.65), (0.55, 1.65), thick=0.38),
                ]
            )
            if "CP_Elec" in part["fp"]:
                boxes.extend([line((-2, 0.65), (-2, 1.65)), line((-2.5, 1.15), (-1.5, 1.15))])
        elif prefix == "BT":
            boxes.extend(
                [
                    line((-3, 0), (-0.5, 0)),
                    line((0.5, 0), (3, 0)),
                    line((-0.5, -1.75), (-0.5, 1.75)),
                    line((0.5, -1), (0.5, 1), thick=0.6),
                    line((-2, 0.65), (-2, 1.65)),
                    line((-2.5, 1.15), (-1.5, 1.15)),
                ]
            )
        elif prefix in {"JP", "SW"}:
            boxes.extend(
                [
                    line((-3, 0), (-2, 0)),
                    circle(-1.5, 0, 0.5),
                    line((3, 0), (2, 0)),
                    circle(1.5, 0, 0.5),
                    line((-1, 0.25), (1.5, 1.8)),
                ]
            )
        elif prefix == "L":
            for start in [-3, -1.5, 0, 1.5]:
                boxes.append(
                    f"(arc (start {xy(start, 0)}) (mid {xy(start + 0.75, 0.75)}) "
                    f"(end {xy(start + 1.5, 0)}) (stroke (width 0.254) (type default)) (fill (type none)))"
                )
        elif prefix in {"D", "LED"} and (names.get("1") in {"K", "A"} or part["value"].endswith("CA")):
            if part["value"].endswith("CA"):
                boxes.extend(
                    [
                        line((-3, 0), (3, 0)),
                        line((0, -1.5), (0, 1.5)),
                        line((-1.65, -1.5), (0, 0), (-1.65, 1.5), (-1.65, -1.5)),
                        line((1.65, -1.5), (0, 0), (1.65, 1.5), (1.65, -1.5)),
                    ]
                )
            else:
                cath = -1 if names.get("1") == "K" else 1
                boxes.extend(
                    [
                        line((-3, 0), (3, 0)),
                        line((cath, -1.5), (cath, 1.5)),
                        line((-cath, -1.5), (cath, 0), (-cath, 1.5), (-cath, -1.5)),
                    ]
                )
                if "LED" in part["fp"]:
                    for dx in (-0.6, 0.3):
                        boxes.extend([line((dx, 1), (dx + 1, 2)), line((dx + 0.5, 2), (dx + 1, 2), (dx + 1, 1.5))])
                if part["value"].startswith(("BZT", "SMAJ")):
                    boxes.extend([line((cath, 1.5), (cath + 0.5, 1.5)), line((cath, -1.5), (cath - 0.5, -1.5))])
        elif prefix == "Y":
            boxes.extend(
                [
                    line((-3, 0), (-1.5, 0)),
                    line((1.5, 0), (3, 0)),
                    rect(-0.8, 1.3, 0.8, -1.3),
                    line((-1.5, -1.5), (-1.5, 1.5)),
                    line((1.5, -1.5), (1.5, 1.5)),
                ]
            )
        else:
            boxes.append(rect(-3, 1, 3, -1))
            if prefix == "F":
                boxes.append(line((-3, 0), (3, 0)))
    else:
        rows = (n + 1) // 2
        dy = 4 if n <= 36 else 3 if n <= 144 else 2
        h = math.ceil((rows - 1) * dy / 2) + 2
        w = max(10, min(23, 4 + math.ceil(max((len(str(a)) for a in names.values()), default=3) * 0.9)))
        boxes.append(rect(-w, h, w, -h))
        for idx, pin in enumerate(pins):
            left = idx < rows
            row = idx if left else n - 1 - idx
            pp.append((pin, (-1 if left else 1) * (w + 3), h - 2 - row * dy, 0 if left else 180))
    conn = []
    for (num, net), x, y, ang in pp:
        name = names.get(num) or "~"
        role = ptype(part, num, name, net)
        conn.append(
            f"(pin {role} line (at {xy(x, y)} {ang}) (length 3.81) "
            f"(name {q(name)} {effects(1.05)}) (number {q(num)} {effects(1.016)}))"
        )
    flags = prefix == "#FLG"
    hidden = " (hide yes)" if small or n == 1 else ""
    style = ("(power global)" if flags else "") + f"(pin_numbers)(pin_names (offset 0.85){hidden})"
    symid = hashlib.sha1((prefix + style + str(boxes) + str(conn)).encode()).hexdigest()[:10]
    key = ("SOURCE" if flags else prefix) + "_" + symid
    template = (
        f"{style} (exclude_from_sim no) (in_bom yes) (on_board yes)\n"
        f"{prop('Reference', prefix, 0, h + 2, hide=flags)}\n"
        f"{prop('Value', key, 0, -h - 2)}\n"
        f"{prop('Footprint', '', 0, 0, hide=True)}\n"
        f"{prop('Datasheet', '', 0, 0, hide=True)}\n"
        f'(symbol "{key}_0_1" {" ".join(boxes)})\n'
        f'(symbol "{key}_1_1" {" ".join(conn)})'
    )
    return key, template, h, pp


def render(part, x, y, sheet, syms):
    ref = part["ref"]
    flag = ref.startswith("#")
    key, template, h, pins = shape(part)
    syms[key] = template
    result = []
    fields = [
        prop("Reference", ref, x, y - h - 2, 1.45, hide=flag, bold=True),
        prop("Value", part["value"], x, y + h + 2, 1.27),
        prop("Footprint", part["fp"], x, y, hide=True),
        prop("Datasheet", "", x, y, hide=True),
    ]
    for k in ["mpn", "lcsc", "note"]:
        if part.get(k):
            fields.append(prop(k.upper(), part[k], x, y, hide=True))
    seq = "\n".join(fields)
    for (number, net), px, py, angle in pins:
        tag = ref + "." + number
        seq += f'\n(pin {q(number)} (uuid "{uid("pin:" + tag)}"))'
        X, Y = x + px, y - py
        if net is None:
            result.append(f'(no_connect (at {xy(X, Y)}) (uuid "{uid("nc:" + tag)}"))')
        else:
            end = X + (-4 if px < 0 else 4)
            result.extend([wire(X, Y, end, Y, tag), label(net, end, Y, px < 0, tag)])
    sheetpath = f"/{ROOT}/{uid('sheet:' + sheet)}"
    instances = f'(instances (project "Node1" (path "{sheetpath}" (reference {q(ref)}) (unit 1))))'
    result.append(
        f'(symbol (lib_id "{LIB}:{key}") (at {xy(x, y)} 0) (unit 1) '
        f"(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp {'yes' if part['dnp'] else 'no'}) "
        f'(uuid "{uid("part:" + ref)}")\n{seq}\n{instances})'
    )
    return result


def height(p):
    return 2 * shape(p)[2] + (8 if len(p["pins"]) <= 2 else 10)


def segments(seq, maxheight=254):
    groups = []
    current = []
    total = 0
    for p in seq:
        h = height(p)
        if h > maxheight:
            raise ValueError("Symbol too tall: " + p["ref"])
        if total + h > maxheight:
            groups.append(current)
            current = []
            total = 0
        current.append(p)
        total += h
    if current:
        groups.append(current)
    return groups


def columns(group, entries):
    if group == "power":
        index = {p["ref"]: p for p in entries}
        used = set()
        result = []
        for title, refs in [
            ("Reverse protection", "J101 F101 D101 Q101 D102 R101 C101 H101 TP101 TP105"),
            ("Cellular / 3.8 V", "U101 L101 R110 R111 C110 C111 C112 C113 C114 C115 C116 C117 TP102"),
            ("Logic / 3.3 V", "U102 L102 R120 R121 C120 C121 C122 C123 C124 C125 C126 C127 TP103"),
            ("Peripheral / 5 V", "U103 L103 R130 R131 C130 C131 C132 C133 C134 C135 C136 C137 TP104"),
        ]:
            used.update(refs.split())
            result.append((title, [index[ref] for ref in refs.split()]))
        assert not index.keys() - used
        return result
    topics = {
        "field": {
            "J200": "CAN bus",
            "J201": "RS-485 / A",
            "J202": "RS-485 / B",
            "J203": "RS-232",
            "J204": "Current inputs",
            "J205": "Digital inputs",
            "J206": "Digital outputs",
        },
        "cell": {
            "U300": "Radio and decoupling",
            "TP300": "Service pads",
            "Q300": "Power control and RF",
            "U301": "USB hub",
            "J300": "Host port",
            "U303": "SIM selection",
            "C318": "SIM protection",
        },
        "core": {
            "U1": "Processor and straps",
            "R5": "USB, I2C and keys",
            "U2": "Watchdog",
            "U3": "I/O, indicators and test",
        },
        "ethernet": {
            "J400": "Magnetics and controller",
            "R400": "Termination and LEDs",
            "FB400": "Power and references",
            "Y400": "Clock and reset",
        },
        "expansion": {"U4": "CAN controller", "U5": "Dual UART", "J1": "Card power", "R25": "Card control and SIM"},
        "service": {"J3": "Type-C connector", "U6": "Serial bridge", "J4": "Memory card", "U7": "Clock and backup"},
    }
    if group in topics:
        heads = topics[group]
        if group == "field":
            source = {p["ref"]: p for p in entries}
            entries = [p for p in entries if p["ref"] != "J206"]
            entries.insert(next(i for i, p in enumerate(entries) if p["ref"] == "U207"), source["J206"])
        packs = []
        for p in entries:
            if p["ref"] in heads:
                packs.append((heads[p["ref"]], []))
            packs[-1][1].append(p)
        return [(title + (" cont." if i else ""), s) for title, a in packs for i, s in enumerate(segments(a))]
    blocks = segments(entries)
    if len(blocks) < 4 and len(entries) >= 8:
        target = max(70, math.ceil(sum(map(height, entries)) / 4) + 12)
        test = segments(entries, max(target, max(map(height, entries))))
        if len(test) <= 4:
            blocks = test
    return [(f"{s[0]['ref']}   /   {s[-1]['ref']}", s) for s in blocks]


def document(name, title, lib, stuff, root=False):
    syms = "\n".join(f'(symbol "{LIB}:{k}" {v})' for k, v in sorted(lib.items()))
    sch_id = ROOT if root else uid("sheet:" + name)
    return (
        f'(kicad_sch (version 20231120) (generator "node1_draw") '
        f'(uuid "{sch_id}") (paper "A2")\n'
        f'(title_block (title {q(title)}) (company "Node-1   /   Engineering prototype")'
        ' (comment 1 "Global labels link sheets.  Verify pinouts and supplier parts before release."))\n'
        f"(lib_symbols {syms})\n" + "\n".join(stuff) + "\n)\n"
    )


def draw(entries, dst):
    dst.mkdir(parents=True, exist_ok=True)
    sheets = dst / "sheets"
    sheets.mkdir(exist_ok=True)
    bygroup = defaultdict(list)
    index = {p["ref"]: p for p in entries}
    if len(index) != len(entries):
        raise ValueError("Duplicate component references")
    # External feed, passive chokes and inductors have no power_out pin.
    # A marker is valid only at the stated feed, checked against the live BOM.
    feeds = {
        ("power", 0): [("GND", "J101.2"), ("P_VIN", "Q101.3")],
        ("power", 1): [("+3V8", "L101.2")],
        ("power", 2): [("+3V3", "L102.2")],
        ("power", 3): [("+5V", "L103.2")],
        ("ethernet", 2): [("ETH_AVDD", "FB400.2")],
    }
    for p in entries:
        bygroup[p["group"]].append(p)
    assert bygroup.keys() <= SECTIONS.keys(), bygroup.keys() - SECTIONS.keys()
    main = [
        txt("NODE-1    /    INDUSTRIAL CONTROLLER", 17, 22, 4.2, True),
        txt("ELECTRICAL SCHEMATIC    /    DESIGN REVIEW", 17, 32, 1.9),
        txt(f"{len(entries)} physical references    /    Global net labels connect the sheets.", 17, 41, 1.6),
        rule(17, 48, 449, 48, "index"),
    ]
    sym_lib = {}
    num = 1
    for j, (g, (title, subtitle)) in enumerate(SECTIONS.items(), 1):
        if not bygroup[g]:
            continue
        cols = columns(g, bygroup[g])
        split = 3 if g == "cell" else 4
        pages = [cols[:split]] + [cols[i : i + 4] for i in range(split, len(cols), 4)]
        for i, page in enumerate(pages):
            num += 1
            k = g if not i else f"{g}_{1 + i}"
            file = f"sheets/{j:02d}_{k}.kicad_sch"
            name = title + ("   /   " + str(1 + i) if len(pages) > 1 else "")
            objs = [
                txt(f"{num:02d}     {name.upper()}", 17, 19, 3.0, True, k),
                txt(subtitle, 17, 26, 1.35, sheet=k),
                rule(17, 30, 449, 30, k),
            ]
            local = {}
            for c, (heading, ps) in enumerate(page):
                pitch = 440 / len(page)
                x = round(13 + pitch * (c + 0.5))
                if c:
                    objs.append(rule(x - pitch / 2, 35, x - pitch / 2, 297, k + str(c)))
                objs.append(txt(heading, x - 48, 37, 1.9, True, k))
                pos = 43
                heights = list(map(height, ps))
                rail_flags = feeds.get((g, c), []) if i == 0 else []
                available = 226 if rail_flags else 254
                if sum(heights) > available:
                    raise ValueError("Column overflow: " + heading)
                extra = max(0, min(7, (available - sum(heights)) // len(heights)))
                for part, h in zip(ps, heights):
                    objs.extend(render(part, x, pos + h // 2, k, local))
                    pos += h + extra
                for n, (rail, src) in enumerate(rail_flags):
                    source, pin = src.split(".")
                    if index[source]["pins"][pin] != rail or index[source].get("dnp"):
                        raise ValueError("No fitted source for " + rail)
                    flag = dict(
                        ref=f"#FLG{j}{c + 1}{n + 1}",
                        pins={"1": rail},
                        names={"1": "SOURCE"},
                        fp="",
                        value="Source " + src,
                        dnp=False,
                    )
                    objs.extend(render(flag, x, 286 + 10 * n, k, local))
            (dst / file).write_text(document(k, name, local, objs), encoding="utf-8")
            sym_lib.update(local)
            col, row = (num - 2) % 2, (num - 2) // 2
            x = 18 + 221 * col
            y = 63 + 37 * row
            if y > 280:
                raise ValueError("More than twelve drawing sheets")
            sh_title = f"{num:02d}  {name}"
            inst = f'(instances (project "Node1" (path "/{ROOT}" (page "{num}"))))'
            main.append(
                f"(sheet (at {xy(x, y)}) (size {xy(209, 22)}) "
                "(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) "
                "(stroke (width 0.254) (type solid)) (fill (color 245 248 252 1)) "
                f'(uuid "{uid("sheet:" + k)}")\n'
                f"{prop('Sheetname', sh_title, x, y - 1, 1.8, False, 'left bottom', True)}\n"
                f"{prop('Sheetfile', file, x, y + 23, 1.27, False, 'left top')}\n{inst})"
            )
            main.extend(
                [txt(subtitle, x + 6, y + 7, 1.5, True), txt("    /    ".join(h for h, _ in page), x + 6, y + 15, 1.3)]
            )
    main.extend(
        [
            txt("PROTOTYPE    /    NOT BENCH VALIDATED", 17, 303, 1.75, True),
            txt("Pin numbering refers to pad IDs.  Crossed symbols indicate DNP.", 17, 311, 1.4),
            '(sheet_instances (path "/" (page "1")))',
        ]
    )
    (dst / "Node1.kicad_sch").write_text(
        document("root", "Node-1   /   Drawing index", {}, main, True), encoding="utf-8"
    )
    symbols = "\n".join(f'(symbol "{k}" {v})' for k, v in sorted(sym_lib.items()))
    (dst / (LIB + ".kicad_sym")).write_text(
        f'(kicad_symbol_lib (version 20231120) (generator "node1_draw")\n{symbols}\n)\n'
    )
    (dst / "sym-lib-table").write_text(
        "(sym_lib_table (version 7)\n"
        f' (lib (name "{LIB}")(type "KiCad")(uri "${{KIPRJMOD}}/{LIB}.kicad_sym")(options "")(descr "Node-1"))\n)\n'
    )
    print(f"{len(entries)} parts; {num} sheets; {len(sym_lib)} local symbol definitions")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", type=Path, default=BASE / "eda")
    ap.add_argument("--parts", type=Path, default=BASE / "build" / "parts.json")
    opts = ap.parse_args()
    draw(json.loads(opts.parts.read_text(encoding="utf-8")), opts.dest)
