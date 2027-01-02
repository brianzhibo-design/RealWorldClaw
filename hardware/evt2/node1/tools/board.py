"""Generate the Node-1 review PCB from real symbol instances and library land patterns."""

import pcbnew as k
import silk
import json
import xml.etree.ElementTree as ET
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "design"))
import core
import service

root = Path(__file__).resolve().parents[1]
eda = root / "eda"
build = root / "build"
library = Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
u = k.FromMM


def xy(x, y):
    return k.VECTOR2I(u(x), u(y))


def mm(a):
    return round(k.ToMM(a), 6)


P = json.loads((build / "parts.json").read_text())
xml = ET.parse(str(build / "node.xml"))
comps = {a.get("ref"): a for a in xml.findall("components/comp")}
b = k.BOARD()
b.SetCopperLayerCount(6)
ds = b.GetDesignSettings()
for attr, v in {
    "m_MinClearance": 0.13,
    "m_TrackMinWidth": 0.15,
    "m_CopperEdgeClearance": 0.3,
    "m_ViasMinSize": 0.5,
    "m_ViasMinAnnularWidth": 0.125,
    "m_MinThroughDrill": 0.20,
    "m_HoleClearance": 0.15,
    "m_HoleToHoleMin": 0.25,
}.items():
    setattr(ds, attr, u(v))
nets = {}
pins = {}
for a in xml.findall("nets/net"):
    name = a.get("name").replace("/", "{slash}")
    n = k.NETINFO_ITEM(b, name)
    b.Add(n)
    nets[name] = n
    for n in a.findall("node"):
        pins[n.get("ref"), n.get("pin")] = name, n.get("pinfunction", ""), n.get("pintype", "")
W = 172
H = 132


def edge(x1, y1, x2, y2):
    edge = k.PCB_SHAPE(b)
    edge.SetShape(k.SHAPE_T_SEGMENT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(xy(x1, y1))
    edge.SetEnd(xy(x2, y2))
    edge.SetWidth(u(0.05))
    b.Add(edge)


edge(0, 0, W, 0)
edge(W, 0, W, H)
edge(W, H, 0, H)
edge(0, H, 0, 0)
f = open(build / "router.in", "w")


def log(*a):
    print(*a, file=f)


mounts = [(4.5, 4.5), (167.5, 4.5), (4.5, 127.5), (167.5, 127.5)]

for i, (x, y) in enumerate(mounts):
    P.append(dict(ref="H" + str(1 + i), value="M3", fp="MountingHole:MountingHole_3.2mm_M3", x=x, y=y, rot=0, dnp=True))
for a in P:
    r = a["ref"]
    lib, mod = a["fp"].split(":")
    fp = k.FootprintLoad(str((eda if lib == "Node1" else library) / (lib + ".pretty")), mod)
    fp.SetFPID(k.LIB_ID(lib, mod))
    fp.SetReference(r)
    fp.SetValue(a["value"])
    fp.SetPosition(xy(a["x"], a["y"]))
    fp.SetOrientationDegrees(a["rot"])
    fp.SetDNP(a["dnp"])
    fp.Value().SetVisible(False)
    fp.Reference().SetLayer(k.F_Fab)
    if any(
        isinstance(t, k.PCB_TEXT) and t.GetLayer() == k.F_Fab and t.GetText() == "${REFERENCE}"
        for t in fp.GraphicalItems()
    ):
        fp.Reference().SetVisible(False)
    fp.Reference().SetPosition(fp.GetPosition())
    fp.Reference().SetTextSize(xy(0.64, 0.64))
    fp.Reference().SetTextThickness(u(0.10))
    if r in comps:
        c = comps[r]
        path = c.find("sheetpath").get("tstamps") + c.findtext("tstamps")
        fp.SetPath(k.KIID_PATH(path))
        fp.SetExcludedFromBOM(False)
        for field in c.findall("fields/field"):
            key = field.get("name")
            fp.SetField(key, field.text or "")
            fld = fp.GetField(key)
            fld.SetVisible(False)
            fld.SetPosition(fp.GetPosition())
        assert c.findtext("footprint") == a["fp"]
    else:
        fp.SetAttributes(fp.GetAttributes() | k.FP_BOARD_ONLY | k.FP_EXCLUDE_FROM_BOM | k.FP_EXCLUDE_FROM_POS_FILES)
    b.Add(fp)
    for z in fp.Zones():
        if z.GetDoNotAllowVias() or z.GetDoNotAllowTracks():
            box = z.GetBoundingBox()
            log(
                "k",
                "-",
                int(z.GetDoNotAllowTracks()),
                int(z.GetDoNotAllowVias()),
                mm(box.GetLeft()),
                mm(box.GetTop()),
                mm(box.GetRight()),
                mm(box.GetBottom()),
            )
    for pad in fp.Pads():
        num = pad.GetNumber()
        if (r, num) in pins:
            name, fn, pt = pins[r, num]
            if a["pins"][num]:
                assert a["pins"][num] == name, (name, a["pins"][num])
            pad.SetNet(nets[name])
            pad.SetPinFunction(fn)
            pad.SetPinType(pt)
        else:
            name = "-"
            if num:
                assert not a["pins"][num], (r, num)
        pos = pad.GetPosition()
        s = pad.GetSize()
        w, h = mm(s.x), mm(s.y)
        if round(pad.GetOrientationDegrees() / 90) % 2:
            w, h = h, w
        if not pad.HasHole() and not pad.IsOnLayer(k.F_Cu):
            continue
        log(
            "p",
            name,
            r + "." + (num or "_"),
            int(pad.HasHole()),
            mm(pos.x),
            mm(pos.y),
            w,
            h,
            int(pad.GetShape() == k.PAD_SHAPE_CIRCLE),
        )


def trace(n, w, x, y, xe, ye, layer):
    tr = k.PCB_TRACK(b)
    tr.SetNet(nets[n])
    tr.SetStart(xy(x, y))
    tr.SetEnd(xy(xe, ye))
    tr.SetLayer(layer)
    tr.SetWidth(u(w))
    b.Add(tr)


def via(n, x, y, w=0.55, d=0.25):
    t = k.PCB_VIA(b)
    t.SetNet(nets[n])
    t.SetPosition(xy(x, y))
    t.SetWidth(u(w))
    t.SetDrill(u(d))
    t.SetViaType(k.VIATYPE_THROUGH)
    t.SetLayerPair(k.F_Cu, k.B_Cu)
    b.Add(t)


for n, w, pts in json.loads((build / "paths.json").read_text()):
    for (x, y), (xe, ye) in zip(pts, pts[1:]):
        if x == xe and y == ye:
            continue
        trace(n, w, x, y, xe, ye, k.F_Cu)
        log("t", n, w, round(x, 6), round(y, 6), round(xe, 6), round(ye, 6), 0)

for n, w, pts in core.back + getattr(service, "back", []):
    for x, y in (pts[0], pts[-1]):
        via(n, x, y)
        log("v", n, x, y, 0.55)
    for (x, y), (xe, ye) in zip(pts, pts[1:]):
        trace(n, w, x, y, xe, ye, k.B_Cu)
        log("t", n, w, x, y, xe, ye, 1)
for n, w, pts in [("PE", 1.2, [(4.6, 23.16), (50.085, 23.16), (58.755, 14.49), (74.245, 14.49)])]:
    for (x, y), (xe, ye) in zip(pts, pts[1:]):
        trace(n, w, x, y, xe, ye, k.B_Cu)
        log("t", n, w, x, y, xe, ye, 1)
f.close()
if "solve" in sys.argv:
    import subprocess

    subprocess.run(["bash", "tools/route.sh", "60"], cwd=str(root), check=True)
if "route" in sys.argv:
    for line in (build / "router.out").read_text().splitlines():
        op, n, *v = line.split()
        v = [float(i) for i in v]
        if op == "v":
            via(n, *v)
        elif op == "t":
            trace(n, *v[:-1], [k.F_Cu, k.B_Cu][int(v[-1])])


def zone(name, layer, pts, priority=1):
    z = k.ZONE(b)
    z.SetLayer(layer)
    z.SetNet(nets[name])
    z.SetPadConnection(k.ZONE_CONNECTION_FULL)
    z.SetLocalClearance(u(0.22))
    z.SetMinThickness(u(0.16))
    z.SetAssignedPriority(priority)
    z.Outline().NewOutline()
    for x, y in pts:
        z.Outline().Append(u(x), u(y))
    b.Add(z)


if "route" in sys.argv:
    outline = [(0, 0), (W, 0), (W, H), (135, H), (135, 100.3), (92, 100.3), (92, H), (0, H)]
    for layer, n in [(k.In1_Cu, "GND"), (k.In2_Cu, "+3V3"), (k.In3_Cu, "+5V"), (k.In4_Cu, "GND")]:
        zone(n, layer, outline)
    zone(
        "+3V8",
        k.In3_Cu,
        [
            (0, 0),
            (W, 0),
            (W, 38.7),
            (149, 38.7),
            (149, 29),
            (135, 29),
            (135, 72),
            (125, 72),
            (125, 26),
            (135, 26),
            (135, 9.4),
            (115, 9.4),
            (115, 19),
            (0, 19),
        ],
        3,
    )
    k.ZONE_FILLER(b).Fill(b.Zones())

silk.apply(b, k, xy, u, P)
k.SaveBoard(str(eda / "Node1.kicad_pcb"), b)
