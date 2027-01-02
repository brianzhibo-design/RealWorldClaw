"""Independent KiCad 10 exports, unit-aware placement and pin checks."""

from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import json
import subprocess
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def compare(folder, name):
    base = root / name
    q = base / "output/quote-HOLD"
    xml = folder / f"{name}.xml"
    pos = folder / f"{name}.pos"
    nets = {}
    for net in ET.parse(xml).findall("./nets/net"):
        for node in net.findall("node"):
            pin = node.get("ref"), node.get("pin")
            label = net.get("name")
            if label.startswith("unconnected-"):
                label = "NC"
            assert pin not in nets, pin
            nets[pin] = label
    parts = json.loads((base / "output/review/parts.json").read_text())
    pins = {(p["ref"], k): v or "NC" for p in parts for k, v in p["pins"].items()}
    subset = {(r["Reference"], r["Pad"]): r["Net"] for r in rows(next(q.glob("06*")))}
    assert all(pins[k] == s for k, s in subset.items())
    errors = [(k, nets.get(k), pins.get(k)) for k in sorted(set(nets) | set(pins)) if nets.get(k) != pins.get(k)]
    places = {p["Ref"]: p for p in rows(pos)}
    cpl = rows(next(q.glob("02*")))
    offsets = []
    for p in cpl:
        ref = p["Designator"]
        a = places[ref]
        dx = float(a["PosX"]) - float(p["Mid X"].removesuffix("mm"))
        dy = float(a["PosY"]) - float(p["Mid Y"].removesuffix("mm"))
        rotation = (float(a["Rot"]) - float(p["Rotation"]) + 180) % 360 - 180
        if max(abs(dx), abs(dy), abs(rotation)) > 1e-5 or a["Side"].lower() != p["Layer"].lower():
            offsets.append((ref, dx, dy, rotation))
    print(
        name,
        len(pins),
        "pin entries,",
        len(cpl),
        "placements,",
        len(errors),
        "pin discrepancies,",
        len(offsets),
        "pose discrepancies",
    )
    if errors or offsets:
        print(errors[:4], offsets[:4])
    return not (errors or offsets)


def main(folder):
    ok = True
    for name in ("node1", "nova", "prism"):
        eda = root / name / "eda"
        sch = next(eda.glob("*.kicad_sch"))
        pcb = next(eda.glob("*.kicad_pcb"))
        for args in [
            [
                "sch",
                "erc",
                "--severity-all",
                "--exit-code-violations",
                "--format",
                "json",
                "-o",
                folder / (name + "-erc.json"),
                sch,
            ],
            [
                "pcb",
                "drc",
                "--severity-all",
                "--exit-code-violations",
                "--schematic-parity",
                "--refill-zones",
                "--format",
                "json",
                "-o",
                folder / (name + "-drc.json"),
                pcb,
            ],
            ["sch", "export", "netlist", "--format", "kicadxml", "-o", folder / (name + ".xml"), sch],
            [
                "pcb",
                "export",
                "pos",
                "--format",
                "csv",
                "--units",
                "mm",
                "--side",
                "front",
                "-o",
                folder / (name + ".pos"),
                pcb,
            ],
        ]:
            subprocess.run(["kicad-cli", *args], check=True)
        ok = compare(folder, name) and ok
        drc = json.loads((folder / (name + "-drc.json")).read_text())
        assert all(not drc[k] for k in ("unconnected_items", "schematic_parity", "violations"))
    if not ok:
        raise ValueError("Inspect pin / position discrepancies before quoting")


if __name__ == "__main__":
    with TemporaryDirectory() as d:
        main(Path(d))
