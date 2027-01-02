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
    lcsc = lcsc or {"0603WAF2201T5E": "C4190", "0603WAF220JT5E": "C23345", "0603WAF1003T5E": "C25803"}.get(mpn, "")
    lib, mod = fp.split(":")
    file = (libdir / (lib + ".pretty") if lib != "Prism" else base / "eda/Prism.pretty") / (mod + ".kicad_mod")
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


for group in ["power", "core", "panel"]:
    ox = -16
    oy = 0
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
