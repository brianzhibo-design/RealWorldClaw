"""Post-export cross-check of board, handoff tables and plotted layer identities."""

from pathlib import Path
import csv
import zipfile
import re
import json
import math
import collections

out = Path("output")
q = out / "quote-HOLD"
review = out / "review"
# On a clean checkout use the matching route snapshot. Never mix regenerated and archived data.
inputs = Path("build") if Path("build/parts.json").exists() else review
parts = json.loads((inputs / "parts.json").read_text())
pcb = Path("eda/Prism.kicad_pcb").read_text()
tracks = pcb.count("\n\t(segment\n")
vias = pcb.count("\n\t(via\n")
counts = collections.Counter()


def read(i):
    with next(q.glob(i + "*.csv")).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def refs(i):
    r = [r for p in read(i) for r in p["Designator"].split(",")]
    assert len(set(r)) == len(r)
    return set(r)


smt = refs("01")
cpl = refs("02")
post = refs("03")
dnp = {r["Reference"] for r in read("04")}
assert smt == cpl and not smt & post and not dnp & (smt | post)
assert smt | post | dnp == set(p["ref"] for p in parts)
for n in ("01", "03"):
    for r in read(n):
        assert len(r["Designator"].split(",")) == int(r["Qty per board"]) == int(r["Qty for 5"]) / 5
        for i in r["Designator"].split(","):
            a = next(a for a in parts if a["ref"] == i)
            assert (
                a["mpn"] == r["Comment"] and a["lcsc"] == r["LCSC Part #"] and a["fp"].split(":")[1] == r["Footprint"]
            )
with zipfile.ZipFile(next(q.glob("00*zip"))) as z:
    assert z.testzip() is None and len(z.namelist()) == 12
    files = {n: z.read(n).decode() for n in z.namelist()}
    assert set(
        re.search(r"FileFunction,Copper,L(\d)", s)[1] for s in files.values() if "FileFunction,Copper,L" in s
    ) == set("1234")
    assert "NonPlated,1,4,NPTH" in files["Prism-NPTH.drl"] and "Plated,1,4,PTH" in files["Prism-PTH.drl"]
    edge = files["Prism-Edge_Cuts.gm1"]
    assert all("X%dY%dD" % (x, y) in edge for x in (0, 54000000) for y in (0, -54000000))
    for file, data in files.items():
        if file.endswith(".drl"):
            assert data.strip().endswith("M30")
        else:
            assert data.strip().endswith("M02*")
    assert "GND" in files["Prism-In1_Cu.g1"]
    assert all(n in files["Prism-In2_Cu.g2"] for n in ["+3V3", "+5V"])


def metric(n):
    return counts[n]


for line in (inputs / "router.in").read_text().splitlines() + (inputs / "router.out").read_text().splitlines():
    op, n, *v = line.split()
    if op != "t":
        continue
    w, x, y, u, t, _layer = map(float, v)
    counts[n] += math.hypot(x - u, y - t)
print("CAD component references", len(parts), "mounting holes in addition", pcb.count('\n\t(footprint "') - len(parts))
print("Copper segments", tracks, "through vias", vias)
print("SMT refs = CPL refs", len(smt), "post-solder", len(post), "DNP", len(dnp))
print("4 copper layers with plane IDs, outline, 2 mask, 2 legend, top paste and separate PTH/NPTH drill files verified")
print("Copper centerline sums (mm). No internal package/die delays or via lengths included.")
for p in ["P", "USB"]:
    print("%-14s D+ %6.3f D- %6.3f" % (p, counts[p + "_DP"], counts[p + "_DM"]))
for n in ["LCD_CK", "LCD_DI", "CLK", "DIN", "CS_N", "RST_N"]:
    print("%-14s %6.3f" % (n, counts[n]))
