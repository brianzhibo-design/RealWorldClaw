"""Export the core board deliverables with kicad-cli.

Run:  python3 tools/export.py
Needs kicad-cli: $KICAD_CLI, else kicad-cli on PATH, else the KiCad.app inside a mounted KiCad disk image.

Writes into hardware/core-board/exports/:
  core-board_schematic.pdf   all five pages
  core-board_erc.rpt         ERC report (all severities)
  core-board_bom_jlc.csv     JLCPCB assembly BOM: Comment, Designator, Footprint, LCSC Part #
  core-board_bom_full.csv    full BOM with MPN, manufacturer and description
and checks the netlist against tools/verify_nets.py.
"""
import csv
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import verify_nets  # noqa: E402

PRJ = os.path.normpath(os.path.join(HERE, ".."))
SCH = os.path.join(PRJ, "core-board.kicad_sch")
OUT = os.path.join(PRJ, "exports")
DMG_CLI = "/Volumes/KiCad/KiCad/KiCad.app/Contents/MacOS/kicad-cli"


def cli():
    for c in (os.environ.get("KICAD_CLI"), shutil.which("kicad-cli"), DMG_CLI):
        if c and os.path.exists(c):
            return c
    sys.exit("kicad-cli not found; set KICAD_CLI")


def run(*args):
    r = subprocess.run([cli()] + list(args), capture_output=True, text=True, timeout=600)
    msg = "\n".join(line for line in (r.stdout + r.stderr).splitlines() if "Fontconfig" not in line)
    if r.returncode != 0:
        sys.exit("kicad-cli %s failed:\n%s" % (" ".join(args[:3]), msg))
    return msg


def strip_lib_prefix(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    head = rows[0]
    col = head.index("Footprint")
    for r in rows[1:]:
        r[col] = r[col].split(":", 1)[-1]
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f, quoting=csv.QUOTE_ALL, lineterminator="\n").writerows(rows)
    return rows


def main():
    os.makedirs(OUT, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        net = os.path.join(tmp, "core-board.net")
        run("sch", "export", "netlist", "-o", net, SCH)
        if verify_nets.main(net):
            sys.exit("netlist does not match the intended connectivity")
    print(run("sch", "erc", "--severity-all", "--format", "report", "--units", "mm",
              "-o", os.path.join(OUT, "core-board_erc.rpt"), SCH))
    print(run("sch", "export", "pdf", "--no-background-color",
              "-o", os.path.join(OUT, "core-board_schematic.pdf"), SCH))
    jlc = os.path.join(OUT, "core-board_bom_jlc.csv")
    run("sch", "export", "bom", "-o", jlc,
        "--fields", "Value,Reference,Footprint,LCSC",
        "--labels", "Comment,Designator,Footprint,LCSC Part #",
        "--group-by", "Value,Footprint,LCSC", "--ref-range-delimiter", "", SCH)
    rows = strip_lib_prefix(jlc)
    full = os.path.join(OUT, "core-board_bom_full.csv")
    run("sch", "export", "bom", "-o", full,
        "--fields", "Reference,${QUANTITY},Value,Footprint,LCSC,MPN,Manufacturer,Description",
        "--labels", "Designator,Qty,Value,Footprint,LCSC,MPN,Manufacturer,Description",
        "--group-by", "Value,Footprint,LCSC,MPN", "--ref-range-delimiter", "", SCH)
    strip_lib_prefix(full)
    parts = sum(len(r[1].split(",")) for r in rows[1:])
    print("JLC BOM: %d lines, %d placements" % (len(rows) - 1, parts))
    missing = [r for r in rows[1:] if not r[3].strip()]
    for r in missing:
        print("no LCSC number:", r)


if __name__ == "__main__":
    main()
