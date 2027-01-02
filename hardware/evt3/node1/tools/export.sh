#!/bin/bash
set -euo pipefail
k=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
sch=eda/Node1.kicad_sch
pcb=eda/Node1.kicad_pcb
folder=output/review
mkdir -p build output/pdf "$folder" tmp/pdfs
"$k" version >"$folder/KiCad-version.txt"
"$k" sch erc --format json --severity-all --exit-code-violations -o "$folder/ERC.json" "$sch"
"$k" pcb drc --schematic-parity --refill-zones --severity-all --exit-code-violations --format json -o "$folder/DRC.json" "$pcb"
"$k" pcb export pos --format csv --side front --units mm --exclude-dnp -o build/pos.csv "$pcb"
"$k" sch export pdf --no-background-color -o output/pdf/Node1-Schematic.pdf "$sch"
"$k" pcb export pdf --mode-multipage --layers F.Fab,F.Silkscreen,F.Cu,In1.Cu,In2.Cu,In3.Cu,In4.Cu,B.Cu,B.Silkscreen --common-layers Edge.Cuts --scale 0 -o output/pdf/Node1-PCB.pdf "$pcb"
