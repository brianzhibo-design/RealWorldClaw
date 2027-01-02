"""Embed mechanical edits in the project library. Based on KiCad official footprints (CC BY-SA 4.0 with library exception)."""

from pathlib import Path
import re

kicad = Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
local = Path("eda/Node1.pretty")


def change(lib, orig, new, axis, end):
    s = (kicad / (lib + ".pretty") / (orig + ".kicad_mod")).read_text().replace('"' + orig + '"', '"' + new + '"')

    def render(m):
        block = m.group(0)
        if '(layer "F.SilkS")' not in block:
            return block
        pts = re.findall(r"\((?:start|end|xy)\s+(-?[.0-9]+)\s+(-?[.0-9]+)\)", block)
        if any(float(v[axis]) > end for v in pts):
            return ""
        return block

    s = re.sub(r"\n\t\(fp_(?:line|poly|arc|rect)\b.*?\n\t\)", render, s, flags=re.S)
    (local / (new + ".kicad_mod")).write_text(s)


change("Connector_USB", "USB_A_Molex_67643_Horizontal", "USB_A_67643_Edge", 1, 11.35)
change(
    "TerminalBlock_Phoenix", "TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal", "MKDS_3P_Edge", 1, 4.35
)
p = "BUS_PCI_Express_Mini_Full"
s = (
    (kicad / ("Connector_PCBEdge.pretty/" + p + ".kicad_mod"))
    .read_text()
    .replace('"' + p + '"', '"MiniCard_52P80H_Full"')
)
s = (
    s[: s.rfind(")")]
    + "\n".join(
        f'(pad "" np_thru_hole circle (at {x} -48.05) (size 2.2 2.2) (drill 2.2) (layers "*.Cu" "*.Mask"))'
        for x in [12.1, -12.1]
    )
    + "\n)\n"
)
(local / "MiniCard_52P80H_Full.kicad_mod").write_text(s)
