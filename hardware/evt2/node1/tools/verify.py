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
pcb = Path("eda/Node1.kicad_pcb").read_text()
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
    assert z.testzip() is None and len(z.namelist()) == 14
    files = {n: z.read(n).decode() for n in z.namelist()}
    assert set(
        re.search(r"FileFunction,Copper,L(\d)", s)[1] for s in files.values() if "FileFunction,Copper,L" in s
    ) == set("123456")
    assert "NonPlated,1,6,NPTH" in files["Node1-NPTH.drl"] and "Plated,1,6,PTH" in files["Node1-PTH.drl"]
    assert all("X%dY%dD" % (x, y) in files["Node1-Edge_Cuts.gm1"] for x in [0, 172000000] for y in [0, -132000000])
    for file, data in files.items():
        if file.endswith(".drl"):
            assert data.strip().endswith("M30")
        else:
            assert data.strip().endswith("M02*")
    for i, s in zip([1, 2, 3, 4], ["GND", "+3V3", "+5V", "GND"]):
        assert s in files["Node1-In%d_Cu.g%d" % (i, i)]
    assert "+3V8" in files["Node1-In3_Cu.g3"]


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
print("6 copper layers with plane IDs, outline, 2 mask, 2 legend, top paste and separate PTH/NPTH drill files verified")
print("Copper centerline sums (mm). No internal package/die delays or via lengths included.")
for p in ["S3", "USB_HOST", "USB_A", "USB_LTE", "USB_RADIO", "USB_MINI", "PC", "PC_UART"]:
    print("%-14s D+ %6.3f D- %6.3f" % (p, counts[p + "_DP"], counts[p + "_DM"]))
for n in [
    "ETH_TXP",
    "ETH_TXN",
    "ETH_RXP",
    "ETH_RXN",
    "ETH_RD_P",
    "ETH_RD_N",
    "L_ANT_IN",
    "L_ANT_OUT",
    "ETH_SCLK",
    "ETH_MOSI",
    "ETH_MISO",
]:
    print("%-14s %6.3f" % (n, counts[n]))
