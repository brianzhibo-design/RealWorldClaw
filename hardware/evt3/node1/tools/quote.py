"""Cross-check the review BOM/placement files and produce draft JLC input tables."""

import csv
import json
import collections
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

B = Path("build")
out = Path("output")
q = out / "quote-HOLD"
q.mkdir(exist_ok=True)


def csvout(name, header, rows):
    with (q / name).open("w", encoding="utf-8-sig", newline="") as f:
        t = csv.writer(f)
        t.writerow(header)
        t.writerows(rows)


parts = json.loads((B / "parts.json").read_text())
drc = json.loads((out / "review/DRC.json").read_text())
assert not any(drc.get(key) for key in ["violations", "unconnected_items", "schematic_parity"])
erc = json.loads((out / "review/ERC.json").read_text())
assert not any(s.get("violations") for s in erc["sheets"])
ps = {p["ref"]: p for p in parts}
rows = list(csv.DictReader((B / "pos.csv").open()))
assert len(rows) == len({r["Ref"] for r in rows})
loc = {r["Ref"]: r for r in rows}
assert set(loc) == {i for i, p in ps.items() if not p["dnp"]}
xml = ET.parse(str(B / "node.xml"))
nets = {(nd.get("ref"), nd.get("pin")): n.get("name") for n in xml.findall("nets/net") for nd in n.findall("node")}
assert {c.get("ref") for c in xml.findall("components/comp")} == set(ps)
for ref, a in ps.items():
    for pin, net in a["pins"].items():
        if net:
            assert nets[ref, pin] == net
        else:
            assert (ref, pin) not in nets or nets[ref, pin].startswith("unconnected-")
hand = {"J101", "J300", "J400", "BT1"} | {"J" + str(i) for i in range(200, 207)}
groups = collections.defaultdict(list)
for r in rows:
    ref = r["Ref"]
    a = ps[ref]
    assert (
        abs(float(r["PosX"]) - a["x"]) < 0.00001
        and abs(float(r["PosY"]) + a["y"]) < 0.00001
        and abs(float(r["Rot"]) - a["rot"]) % 360 < 0.001
    )
    assert a["mpn"] and r["Side"] == "top"
    groups[ref in hand, a["mpn"], a["lcsc"], a["fp"].split(":")[-1]].append(ref)


def sort(r):
    return re.sub(r"\d+", "", r), int(re.search(r"\d+", r)[0])


def bom(is_hand):
    return [
        (m, ",".join(sorted(rr, key=sort)), f, c, len(rr), len(rr) * 5)
        for (h, m, c, f), rr in sorted(groups.items())
        if h == is_hand
    ]


header = ["Comment", "Designator", "Footprint", "LCSC Part #", "Qty per board", "Qty for 5"]
csvout("01-SMT-BOM-HOLD.csv", header, bom(False))
csvout(
    "02-SMT-CPL-HOLD.csv",
    ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"],
    [
        (r["Ref"], "%.5fmm" % float(r["PosX"]), "%.5fmm" % float(r["PosY"]), "Top", float(r["Rot"]) % 360)
        for r in rows
        if r["Ref"] not in hand
    ],
)
csvout("03-Post-solder.csv", header, bom(True))
csvout(
    "04-DNP.csv",
    ["Reference", "Value", "Footprint", "MPN", "Note"],
    [(a["ref"], a["value"], a["fp"], a["mpn"], a["note"]) for a in parts if a["dnp"]],
)
csvout(
    "05-Assembly-review.csv",
    [
        "Reference",
        "Fit",
        "Block",
        "Value",
        "Footprint",
        "MPN",
        "LCSC",
        "X_mm_right",
        "Y_mm_down",
        "Rotation_CCW",
        "Notes",
    ],
    [
        (
            i,
            "DNP" if p["dnp"] else "Post-solder" if i in hand else "SMT",
            p["group"],
            p["value"],
            p["fp"],
            p["mpn"],
            p["lcsc"],
            p["x"],
            p["y"],
            p["rot"],
            p["note"],
        )
        for i, p in sorted(ps.items(), key=lambda it: sort(it[0]))
    ],
)
csvout(
    "06-Pinout.csv",
    ["Block", "Reference", "Pad", "Function", "Net", "Fit component"],
    [
        (p["group"], r, k, p["names"].get(k, ""), v or "NC", int(not p["dnp"]))
        for r, p in sorted(ps.items(), key=lambda it: sort(it[0]))
        if r.startswith(("U", "J", "TP", "SW"))
        for k, v in p["pins"].items()
    ],
)
for g in bom(False):
    assert g[3]
print(
    "Refs",
    len(ps),
    "parts",
    len(loc),
    "SMT",
    len(loc) - len(hand),
    "post",
    len(hand),
    "DNP",
    len(ps) - len(loc),
    "SMT order lines",
    len(bom(False)),
    "post lines",
    len(bom(True)),
)
cam = B / "CAM"
files = sorted(
    p
    for p in cam.iterdir()
    if p.suffix
    in [
        ".gtl",
        ".gbl",
        ".gbr",
        ".g1",
        ".g2",
        ".g3",
        ".g4",
        ".gts",
        ".gbs",
        ".gto",
        ".gbo",
        ".gtp",
        ".gbp",
        ".gm1",
        ".drl",
    ]
)
assert len([p for p in files if p.suffix == ".drl"]) == 2
assert len(files) >= 14, files
with zipfile.ZipFile(q / "00-Node1-6L-Engineering-HOLD.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for p in files:
        z.write(p, p.name)
print("CAM", len(files), "files")
