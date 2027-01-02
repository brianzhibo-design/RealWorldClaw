"""Collect the independently laid-out circuits and check their component bindings."""

import json
import sys
import re
import importlib
import collections
from pathlib import Path

base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / "design"))
libdir = Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
parts = []
paths = []


def part(ref, value, fp, x, y, rot, pins, mpn="", lcsc="", dnp=False, names=None, note=""):
    if re.fullmatch(r"[RC][0-9]{4}", fp):
        fx = {"0603": "1608", "0805": "2012", "1206": "3216", "1210": "3225"}[fp[1:]]
        fp = ("Resistor" if fp[0] == "R" else "Capacitor") + "_SMD:" + fp[0] + "_" + fp[1:] + "_" + fx + "Metric"
    fp = {"J101": "Node1:MKDS_3P_Edge", "J300": "Node1:USB_A_67643_Edge"}.get(ref, fp)
    catalog = {
        "U1": "C3013945",
        "U2": "C473912",
        "U3": "C131972",
        "U5": "C57156",
        "U7": "C9866",
        "R5": "C23345",
        "R6": "C23345",
        "R7": "C4190",
        "R8": "C4190",
        "R10": "C13187",
        "R11": "C23141",
        "R14": "C25803",
        "R23": "C17888",
        "R24": "C17888",
        "R30": "C23186",
        "R31": "C23186",
        "C12": "C1779",
        "C13": "C91703",
        "C14": "C91703",
        "C16": "C92670",
        "C17": "C92670",
        "J4": "C49260564",
        "Y2": "C41419719",
        "SW1": "C720477",
        "SW2": "C720477",
        "SW3": "C720477",
    }
    lcsc = lcsc or catalog.get(ref, "")
    lib, mod = fp.split(":")
    file = (libdir / (lib + ".pretty") if lib != "Node1" else base / "eda/Node1.pretty") / (mod + ".kicad_mod")
    if not file.exists():
        print("Missing footprint", ref, fp)

    def mapping(d):
        return {str(k): v for k, v in (d.items() if isinstance(d, dict) else enumerate(d, 1))}

    p = mapping(pins)
    ns = mapping(names or {})
    if file.exists():
        pads = set(i for i in re.findall(r'\(pad\s+"([^"]*)"', file.read_text()) if i)
        if p.keys() - pads:
            print(ref, "impossible pins", p.keys() - pads)
        if pads - p.keys():
            print(ref, "missing pins", pads - p.keys())
            for i in sorted(pads - p.keys()):
                p[i] = None
    parts.append(
        dict(
            ref=ref,
            value=value,
            fp=fp,
            x=round(x + ox, 5),
            y=round(y + oy, 5),
            rot=rot,
            pins=p,
            mpn=mpn,
            lcsc=lcsc,
            dnp=bool(dnp),
            names=ns,
            note=note,
            group=group,
        )
    )


for group, ox, oy in [
    ("power", 0, 0),
    ("cell", 107, 0),
    ("field", 8, 84),
    ("core", 0, 0),
    ("ethernet", 0, 0),
    ("expansion", 0, 0),
    ("service", 0, 0),
]:
    if not (base / "design" / (group + ".py")).exists():
        print("Absent module", group)
        continue
    m = importlib.import_module(group)
    m.build(part)
    for net, width, pts in getattr(m, "paths", []):
        paths.append([net, width, [(x + ox, y + oy) for x, y in pts]])
assert len(set(p["ref"] for p in parts)) == len(parts), "duplicate ref"
nets = collections.defaultdict(list)
for p in parts:
    for n, net in p["pins"].items():
        if net:
            nets[net].append(p["ref"] + "." + n)
print("parts", len(parts), "nets", len(nets), "orphans", [(k, v[0]) for k, v in nets.items() if len(v) == 1][:36])
for name, data in [("parts", parts), ("paths", paths), ("nets", nets)]:
    (base / "build" / (name + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
