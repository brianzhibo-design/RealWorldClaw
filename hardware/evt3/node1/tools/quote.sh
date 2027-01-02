#!/bin/bash
set -euo pipefail
k=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli
pcb=eda/Node1.kicad_pcb
mkdir -p build/CAM
"$k" pcb export gerbers --check-zones --layers F.Cu,In1.Cu,In2.Cu,In3.Cu,In4.Cu,B.Cu,F.Mask,B.Mask,F.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts -o build/CAM/ "$pcb"
"$k" pcb export drill --excellon-units mm --excellon-separate-th --drill-origin absolute -o build/CAM/ "$pcb"
python3 tools/quote.py
