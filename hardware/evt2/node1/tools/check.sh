#!/bin/bash
set -e
root=/Applications/KiCad/KiCad.app/Contents
k=$root/MacOS/kicad-cli
p=$root/Frameworks/Python.framework/Versions/Current/bin/python3
export PYTHONDONTWRITEBYTECODE=1
mkdir -p build eda/sheets
if [[ "$1" = "sch" ]]; then
 python3 tools/pack.py
 python3 tools/draw.py > build/draw.log
 "$k" sch export netlist --format kicadxml -o build/node.xml eda/Node1.kicad_sch 2>build/cli.log
 shift
fi
"$p" tools/board.py "$@"
"$k" pcb drc --schematic-parity --refill-zones --severity-all --format json -o build/drc.json eda/Node1.kicad_pcb 2>>build/cli.log
python3 tools/drc.py
