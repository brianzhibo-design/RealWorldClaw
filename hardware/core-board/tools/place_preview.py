"""Unrouted placement preview of the core board (not a layout).

Run with the Python that ships with KiCad (it provides the pcbnew module):
  <KiCad.app>/Contents/Frameworks/Python.framework/Versions/Current/bin/python3 tools/place_preview.py

What it does:
  1. exports the netlist from the schematic with kicad-cli;
  2. creates core-board.kicad_pcb: every footprint from the netlist, nets on every pad,
     parts packed by function into rectangular regions, no tracks, no zones;
  3. renders a top view with kicad-cli pcb render into exports/core-board_unrouted_preview.png
     and adds a caption saying it is an unrouted preview.

The outline, port positions and mounting holes are placeholders: they wait for the product design.
"""
import os
import shutil
import subprocess
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sexp import find, find_all, parse  # noqa: E402

PRJ = os.path.normpath(os.path.join(HERE, ".."))
SCH = os.path.join(PRJ, "core-board.kicad_sch")
PCB = os.path.join(PRJ, "core-board.kicad_pcb")
PNG = os.path.join(PRJ, "exports", "core-board_unrouted_preview.png")
APP = "/Volumes/KiCad/KiCad/KiCad.app/Contents"

W, H = 70.0, 56.0          # placeholder outline, mm (待定，等产品设计)
OX, OY = 100.0, 100.0      # board origin on the KiCad sheet
GAP = 0.8                  # spacing between courtyards when packing (leaves some room for routing)
COL = 21.0                 # width of one port column
X0 = 3.5                   # left edge of port column 1


def cli():
    for c in (os.environ.get("KICAD_CLI"), shutil.which("kicad-cli"), APP + "/MacOS/kicad-cli"):
        if c and os.path.exists(c):
            return c
    sys.exit("kicad-cli not found; set KICAD_CLI")


def fp_dir():
    for d in (os.environ.get("KICAD10_FOOTPRINT_DIR"), APP + "/SharedSupport/footprints"):
        if d and os.path.isdir(d):
            return d
    sys.exit("footprint library not found; set KICAD10_FOOTPRINT_DIR")


def read_netlist():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "core-board.net")
        subprocess.run([cli(), "sch", "export", "netlist", "-o", path, SCH],
                       check=True, capture_output=True, timeout=300)
        with open(path, encoding="utf-8") as f:
            root = parse(f.read())
    comps = {}
    for c in find_all(find(root, "components"), "comp"):
        ref = find(c, "ref")[1]
        fp = find(c, "footprint")
        sp = find(find(c, "sheetpath"), "tstamps")[1]
        fields = {}
        for fl in find_all(find(c, "fields") or [], "field"):
            if len(fl) > 2:
                fields[find(fl, "name")[1]] = fl[2]
        for key, name in (("description", "Description"), ("datasheet", "Datasheet")):
            node = find(c, key)
            if node and len(node) > 1:
                fields[name] = node[1]
        comps[ref] = {"value": find(c, "value")[1], "footprint": fp[1] if fp else "",
                      "path": sp + find(c, "tstamps")[1], "fields": fields}
    nets = {}
    for n in find_all(find(root, "nets"), "net"):
        nets[find(n, "name")[1]] = [(find(x, "ref")[1], find(x, "pin")[1]) for x in find_all(n, "node")]
    return comps, nets


def mm(x, y):
    return pcbnew.VECTOR2I_MM(OX + x, OY + y)


def courtyard(fp):
    """Courtyard box (x0, y0, x1, y1) in mm relative to the footprint position."""
    pos = fp.GetPosition()
    try:
        fp.BuildCourtyardCaches()
        bb = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        if bb.GetWidth() <= 0:
            raise ValueError
    except Exception:
        bb = fp.GetBoundingBox(False)
    return (pcbnew.ToMM(bb.GetLeft() - pos.x), pcbnew.ToMM(bb.GetTop() - pos.y),
            pcbnew.ToMM(bb.GetRight() - pos.x), pcbnew.ToMM(bb.GetBottom() - pos.y))


def port_refs(k):
    lo, hi = 100 * k, 100 * k + 99
    out = []
    for ref in COMPS:
        num = "".join(ch for ch in ref if ch.isdigit())
        if num and lo <= int(num) <= hi:
            out.append(ref)
    return out


# Fixed parts: ref -> (x, y, rotation in degrees). Board coordinates in mm, y down.
def fixed_parts():
    f = {
        "U1": (16.0, 6.75, 0),          # antenna end beyond the top edge (R-B5 allows this); rest on the board
        "J1": (W - 3.6, 13.0, 90),      # USB-C, opening at the right edge
        "SW1": (30.0, 4.2, 90), "SW2": (37.0, 4.2, 90), "SW3": (44.0, 4.2, 90),
        "D2": (49.0, 2.6, 0),           # system LED next to the keys
        "C11": (49.0, 5.6, 0),
        "TP5": (3.4, 10.0, 0), "TP6": (3.4, 13.0, 0), "TP7": (3.4, 16.0, 0),   # +3V3, +5V, GND
        "H1": (3.5, 3.5, 0), "H2": (W - 3.5, 3.5, 0),
        "H3": (3.5, H - 3.5, 0), "H4": (W - 3.5, H - 3.5, 0),
    }
    for k in (1, 2, 3):
        cx = X0 + (k - 1) * COL + COL / 2
        f["J%d01" % k] = (cx, H - 3.25, 0)           # GH 8P, opening at the bottom edge
        f["D%d" % (k + 2)] = (cx + 4.0, H - 8.2, 0)  # port LED above its connector
        f["C%d" % (k + 11)] = (cx + 7.0, H - 8.2, 0)
    return f


# Packed regions: name, (x0, y0, x1, y1), refs placed inside (pack() puts the largest first).
def regions():
    r = [
        ("mcu", (6.5, 20.3, 26.4, 24.8), ["C6", "C7", "TP1", "TP2", "TP3", "TP4"]),
        ("keys", (27.0, 8.2, 50.0, 12.6), ["R7", "C8", "R8", "R9", "C9", "U6", "R12", "R13", "C10"]),
        ("ctrl", (27.0, 13.2, 51.0, 24.8),
         ["U13", "U14", "U11", "U12", "R41", "R42", "R43", "R44", "R45", "R46", "R10", "R11",
          "C41", "C42", "C43", "C44"]),
        ("power", (51.8, 0.8, 69.3, 24.8),
         ["L1", "U5", "U4", "U2", "U3", "F1", "R4", "D1", "C2", "C3", "C1", "C4", "C5",
          "R1", "R2", "R3", "R5", "R6"]),
    ]
    for k in (1, 2, 3):
        x0 = X0 + (k - 1) * COL
        refs = sorted(port_refs(k), key=order_key)
        refs = [x for x in refs if not x.startswith("J")]
        r.append(("p%d" % k, (x0 + 0.3, 26.0, x0 + COL - 0.3, H - 10.0), refs))
    return r


def order_key(ref):
    kind = "".join(ch for ch in ref if ch.isalpha())
    rank = {"U": 0, "Q": 1, "D": 2, "R": 3, "C": 4}.get(kind, 5)
    return rank, int("".join(ch for ch in ref if ch.isdigit()))


def abs_box(fp):
    """Courtyard of a placed footprint as (x, y, w, h) in board millimetres."""
    cx0, cy0, cx1, cy1 = courtyard(fp)
    pos = fp.GetPosition()
    return (pcbnew.ToMM(pos.x) - OX + cx0, pcbnew.ToMM(pos.y) - OY + cy0, cx1 - cx0, cy1 - cy0)


def pack(items, box, taken, step=0.25):
    """First-fit packing: largest parts first, each at the top-most, then left-most free spot.

    items: [(ref, fp)]. taken: list of (x, y, w, h) already occupied; it is extended in place.
    Courtyards are kept GAP apart. Returns the refs that did not fit.
    """
    x0, y0, x1, y1 = box
    sized = []
    for ref, fp in items:
        cx0, cy0, cx1, cy1 = courtyard(fp)
        sized.append((ref, fp, cx0, cy0, cx1 - cx0, cy1 - cy0))
    sized.sort(key=lambda s: -s[4] * s[5])
    over = []
    for ref, fp, cx0, cy0, w, h in sized:
        spot = None
        ny, nx = int((y1 - y0 - h) / step) + 1, int((x1 - x0 - w) / step) + 1
        for j in range(max(ny, 0)):
            y = y0 + j * step
            for i in range(max(nx, 0)):
                x = x0 + i * step
                if all(x + w + GAP <= a or a + c + GAP <= x or y + h + GAP <= b or b + d + GAP <= y
                       for a, b, c, d in taken):
                    spot = (x, y)
                    break
            if spot:
                break
        if spot is None:
            over.append(ref)
            spot = (x0, y1)
        taken.append((spot[0], spot[1], w, h))
        fp.SetPosition(mm(spot[0] - cx0, spot[1] - cy0))
    return over


def text(board, s, x, y, size=1.0, layer=None):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetPosition(mm(x, y))
    t.SetLayer(layer if layer is not None else pcbnew.F_SilkS)
    t.SetTextSize(pcbnew.VECTOR2I_MM(size, size))
    t.SetTextThickness(pcbnew.FromMM(size * 0.15))
    t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
    board.Add(t)


def build_board(board):
    board.SetCopperLayerCount(4)
    tb = board.GetTitleBlock()
    tb.SetTitle("RealWorldClaw Core Board - unrouted placement preview")
    tb.SetRevision("A-draft")
    tb.SetDate("2026-12-09")
    tb.SetCompany("RealWorldClaw")
    tb.SetComment(0, "未布线预览：外形、口的位置、安装孔待定，等产品设计")
    tb.SetComment(1, "草案，未打样、未实测 / Draft, not fabricated or tested")

    netinfo = {}
    for name in NETS:
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        netinfo[name] = ni
    pin_net = {(r, p): n for n, nodes in NETS.items() for r, p in nodes}

    fps = {}
    libdir = fp_dir()
    for ref, c in sorted(COMPS.items()):
        if not c["footprint"]:
            continue
        lib, name = c["footprint"].split(":", 1)
        fp = pcbnew.FootprintLoad(os.path.join(libdir, lib + ".pretty"), name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        fp.SetPath(pcbnew.KIID_PATH(c["path"]))
        fp.Reference().SetVisible(False)   # preview only: no silkscreen text
        for name in ("LCSC", "MPN", "Manufacturer", "Description", "Datasheet"):
            if name in c["fields"]:
                fp.SetField(name, c["fields"][name])
                fp.GetField(name).SetVisible(False)
        for pad in fp.Pads():
            n = pin_net.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(netinfo[n])
        board.Add(fp)
        fps[ref] = fp

    for ref, (x, y, rot) in fixed_parts().items():
        fps[ref].SetOrientationDegrees(rot)
        fps[ref].SetPosition(mm(x, y))
    placed = set(fixed_parts())
    taken = [abs_box(fps[r]) for r in placed if r != "U1"]
    # U1's courtyard includes the antenna keep-out beyond the edge; on the board only its body counts.
    taken.append((16.0 - 9.0 - 0.25, 0.0, 18.5, 19.75))
    if os.environ.get("PREVIEW_DEBUG"):
        for r in sorted(placed):
            print("fixed %-5s x %6.2f y %6.2f w %5.2f h %5.2f" % ((r,) + abs_box(fps[r])))
    for name, box, refs in regions():
        over = pack([(r, fps[r]) for r in refs], box, taken)
        placed |= set(refs)
        if over:
            print("region %s overflows: %s" % (name, " ".join(over)))
    left = sorted(set(fps) - placed)
    if left:
        sys.exit("not placed: " + " ".join(left))

    edge = pcbnew.PCB_SHAPE(board)
    edge.SetShape(pcbnew.SHAPE_T_RECT)
    edge.SetStart(mm(0, 0))
    edge.SetEnd(mm(W, H))
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(pcbnew.FromMM(0.1))
    board.Add(edge)
    text(board, "未布线预览 · 外形待定，等产品设计 · A-draft", 6.0, H + 2.0, 1.2, pcbnew.Cmts_User)
    return board, fps


def area_report(fps):
    tot = 0.0
    for ref, fp in fps.items():
        if ref.startswith("H") or ref == "U1":
            continue
        x0, y0, x1, y1 = courtyard(fp)
        tot += (x1 - x0) * (y1 - y0)
    print("courtyard area without U1 and holes: %.0f mm^2 (board %.0f mm^2)" % (tot, W * H))


def caption_png(path, lines):
    import wx
    app = wx.App(False)  # noqa: F841
    img = wx.Image(path)
    w, h = img.GetWidth(), img.GetHeight()
    band = 60 + 34 * len(lines)
    bmp = wx.Bitmap(w, h + band)
    dc = wx.MemoryDC(bmp)
    dc.SetBackground(wx.Brush(wx.Colour(255, 255, 255)))
    dc.Clear()
    dc.DrawBitmap(wx.Bitmap(img), 0, 0)
    dc.SetTextForeground(wx.Colour(20, 20, 20))
    y = h + 14
    for i, s in enumerate(lines):
        font = wx.Font(wx.FontInfo(26 if i == 0 else 19).Bold(i == 0))
        dc.SetFont(font)
        dc.DrawText(s, 30, y)
        y += 44 if i == 0 else 32
    dc.SelectObject(wx.NullBitmap)
    bmp.SaveFile(path, wx.BITMAP_TYPE_PNG)


def main():
    global COMPS, NETS
    COMPS, NETS = read_netlist()
    with tempfile.TemporaryDirectory() as tmp:
        # NewBoard/SaveBoard also write a .kicad_pro next to the board: keep that in a temp folder
        # so the project file generated by build.py is not touched.
        tmp_pcb = os.path.join(tmp, "core-board.kicad_pcb")
        board = pcbnew.NewBoard(tmp_pcb)
        board, fps = build_board(board)
        area_report(fps)
        pcbnew.SaveBoard(tmp_pcb, board)
        shutil.copyfile(tmp_pcb, PCB)
    print("wrote", PCB)
    os.makedirs(os.path.dirname(PNG), exist_ok=True)
    subprocess.run([cli(), "pcb", "render", "--side", "top", "--quality", "high",
                    "--background", "opaque", "--width", "1800", "--height", "1500",
                    "--zoom", "1.0", "-o", PNG, PCB], check=True, capture_output=True, timeout=600)
    caption_png(PNG, ["RealWorldClaw Core Board · A-draft · 未布线预览 / Unrouted placement preview",
                      "上排：左 主控模组（天线伸出板边）｜中 按键、锁存允许、扩展口、多路开关｜右 USB 输入、3.3 V 降压、USB-C 插座",
                      "下排：P1、P2、P3 三个口的电路，各自紧挨自己的连接器（经连接器接口板）；没有走线",
                      "板框 70 × 56 mm、口和按键的位置、安装孔都只是示意，待定，等产品设计。USB-C 插座、按键、灯珠和 U3 在 KiCad 库里没有 3D 模型，只显示焊盘。",
                      "草案，未打样、未实测 / Draft, not fabricated or tested"])
    print("wrote", PNG)


if __name__ == "__main__":
    main()
