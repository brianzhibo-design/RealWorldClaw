#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB template for RWC-H1A Passive ID Board (T1/G1).

CAD reference: hands_a.py t1_id_board() / g1_id_board_b3d() & passive-id-board/设计说明.md.
  - Envelope: 10.0 x 10.0 mm, 2-layer 1.6 mm (0 mounting holes — retained by cavity/adhesive;
    verify 1.2 mm slot width in hands_a.py vs 1.6 mm FR4 before fabrication)
  - Keepouts: J1 PassiveID_EdgePad_6P (8.0 x 2.6 mm, 1.27 mm pitch), U1 DS28E07P+ (TSOC-6
    3.76 x 3.94 mm), J2 PAD_TIP_T1 (Phi 1.5 mm, USB_GND ONLY isolated from power GND),
    J3 GH1.25-4P (G1 optional USB passthrough, DNP on T1, back-side dashed keepout).

STATUS: UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION.
Zero copper tracks, zero electrical netlist import; stdlib-only and 100% deterministic.
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path

sys.dont_write_bytecode = True

_UUID_NS = uuid.UUID("7f3c8e2a-9b41-4d6e-a512-1c8d3f90b7e4")

PAGE_W = 94.0
PAGE_H = 38.0
X0 = 42.0
Y0 = 4.0
W = 10.0
H = 10.0
X1 = X0 + W
Y1 = Y0 + H


def _uid(key: str) -> str:
    return str(uuid.uuid5(_UUID_NS, key))


def _f(v: float) -> str:
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _header() -> str:
    return (
        "(kicad_pcb\n"
        "\t(version 20241229)\n"
        '\t(generator "rwc_passive_id_pcb_template")\n'
        '\t(generator_version "1.0")\n'
        "\t(general\n"
        "\t\t(thickness 1.6)\n"
        "\t\t(legacy_teardrops no)\n"
        "\t)\n"
        f'\t(paper "User" {_f(PAGE_W)} {_f(PAGE_H)})\n'
        "\t(layers\n"
        '\t\t(0 "F.Cu" signal)\n'
        '\t\t(2 "B.Cu" signal)\n'
        '\t\t(9 "F.Adhes" user "F.Adhesive")\n'
        '\t\t(11 "B.Adhes" user "B.Adhesive")\n'
        '\t\t(13 "F.Paste" user)\n'
        '\t\t(15 "B.Paste" user)\n'
        '\t\t(5 "F.SilkS" user "F.Silkscreen")\n'
        '\t\t(7 "B.SilkS" user "B.Silkscreen")\n'
        '\t\t(1 "F.Mask" user)\n'
        '\t\t(3 "B.Mask" user)\n'
        '\t\t(17 "Dwgs.User" user "User.Drawings")\n'
        '\t\t(19 "Cmts.User" user "User.Comments")\n'
        '\t\t(21 "Eco1.User" user "User.Eco1")\n'
        '\t\t(23 "Eco2.User" user "User.Eco2")\n'
        '\t\t(25 "Edge.Cuts" user)\n'
        '\t\t(27 "Margin" user)\n'
        '\t\t(31 "F.CrtYd" user "F.Courtyard")\n'
        '\t\t(29 "B.CrtYd" user "B.Courtyard")\n'
        '\t\t(35 "F.Fab" user)\n'
        '\t\t(33 "B.Fab" user)\n'
        "\t)\n"
        "\t(setup\n"
        "\t\t(pad_to_mask_clearance 0)\n"
        "\t\t(allow_soldermask_bridges_in_footprints no)\n"
        "\t\t(pcbplotparams\n"
        "\t\t\t(layerselection 0x00000000_00000000_55555555_5755f5ff)\n"
        "\t\t\t(plot_on_all_layers_selection 0x00000000_00000000_00000000_00000000)\n"
        "\t\t\t(outputformat 1)\n"
        "\t\t\t(mirror no)\n"
        "\t\t\t(drillshape 1)\n"
        "\t\t\t(scaleselection 1)\n"
        '\t\t\t(outputdirectory "")\n'
        "\t\t)\n"
        "\t)\n"
        '\t(net 0 "")\n'
    )


def _gr_line(
    key: str,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    layer: str,
    width: float = 0.1,
) -> str:
    return (
        "\t(gr_line\n"
        f"\t\t(start {_f(x0)} {_f(y0)})\n"
        f"\t\t(end {_f(x1)} {_f(y1)})\n"
        f"\t\t(stroke (width {_f(width)}) (type solid))\n"
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
    )


def _gr_circle(
    key: str,
    cx: float,
    cy: float,
    r: float,
    layer: str,
    width: float = 0.1,
) -> str:
    return (
        "\t(gr_circle\n"
        f"\t\t(center {_f(cx)} {_f(cy)})\n"
        f"\t\t(end {_f(cx + r)} {_f(cy)})\n"
        f"\t\t(stroke (width {_f(width)}) (type solid))\n"
        "\t\t(fill none)\n"
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
    )


def _gr_rect(
    key: str,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    layer: str,
    width: float = 0.1,
    stroke_type: str = "solid",
) -> str:
    return (
        "\t(gr_rect\n"
        f"\t\t(start {_f(x0)} {_f(y0)})\n"
        f"\t\t(end {_f(x1)} {_f(y1)})\n"
        f"\t\t(stroke (width {_f(width)}) (type {stroke_type}))\n"
        "\t\t(fill none)\n"
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
    )


def _gr_text(
    key: str,
    text: str,
    x: float,
    y: float,
    layer: str,
    size: float = 0.8,
    thickness: float = 0.15,
    angle: float = 0.0,
) -> str:
    return (
        f'\t(gr_text "{_esc(text)}"\n'
        f"\t\t(at {_f(x)} {_f(y)} {_f(angle)})\n"
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{_uid(key)}")\n'
        f"\t\t(effects (font (size {_f(size)} {_f(size)}) (thickness {_f(thickness)})))\n"
        "\t)\n"
    )


def build_passive_id_board() -> str:
    b = "passive-id-board"
    parts = [_header()]

    # Closed 4-edge board outline: 10.0 x 10.0 mm (0 mounting holes)
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # J1: PassiveID_EdgePad_6P (8.0 x 2.6 mm, 6 pads @ 1.27 mm pitch) along bottom edge
    j1_cx, j1_cy = X0 + 5.0, Y1 - 1.5
    parts.append(_gr_rect(f"{b}:J1:fab", j1_cx - 4.0, j1_cy - 1.3, j1_cx + 4.0, j1_cy + 1.3, "F.Fab", width=0.08))
    parts.append(_gr_rect(f"{b}:J1:crtyd", j1_cx - 4.3, j1_cy - 1.45, j1_cx + 4.3, j1_cy + 1.45, "F.CrtYd", width=0.05))
    for i, dx in enumerate((-3.175, -1.905, -0.635, 0.635, 1.905, 3.175), 1):
        parts.append(
            _gr_rect(
                f"{b}:J1_p{i}",
                j1_cx + dx - 0.425,
                j1_cy - 0.9,
                j1_cx + dx + 0.425,
                j1_cy + 0.9,
                "F.Fab",
                width=0.06,
            )
        )
    parts.append(_gr_text(f"{b}:J1:lbl", "J1 6P", j1_cx, j1_cy, "F.Fab", size=0.42, thickness=0.08))

    # U1: DS28E07P+ (TSOC-6 3.76 x 3.94 mm) upper-left
    parts.append(_gr_rect(f"{b}:U1:fab", X0 + 0.8, Y0 + 0.7, X0 + 4.56, Y0 + 4.64, "F.Fab", width=0.08))
    parts.append(_gr_rect(f"{b}:U1:crtyd", X0 + 0.55, Y0 + 0.45, X0 + 4.81, Y0 + 4.89, "F.CrtYd", width=0.05))
    parts.append(_gr_text(f"{b}:U1:lbl", "U1\nDS28E07", X0 + 2.68, Y0 + 2.67, "F.Fab", size=0.40, thickness=0.07))

    # J2: PAD_TIP_T1 (Phi 1.5 mm pad + USB_GND isolation keepout) upper-right
    j2_x, j2_y = X0 + 7.5, Y0 + 2.2
    parts.append(_gr_circle(f"{b}:J2:fab", j2_x, j2_y, 0.75, "F.Fab", width=0.08))
    parts.append(_gr_circle(f"{b}:J2:crtyd", j2_x, j2_y, 1.35, "F.CrtYd", width=0.05))
    parts.append(_gr_text(f"{b}:J2:lbl", "J2 T1\nUGND", j2_x, j2_y + 1.9, "F.Fab", size=0.38, thickness=0.07))

    # J3: Optional G1 GH1.25-4P (8.3 x 4.5 mm, DNP on T1) shown dashed on Dwgs.User (back-side)
    parts.append(
        _gr_rect(
            f"{b}:J3:dwg",
            X0 + 0.85,
            Y0 + 0.4,
            X0 + 9.15,
            Y0 + 4.9,
            "Dwgs.User",
            width=0.08,
            stroke_type="dash",
        )
    )
    parts.append(_gr_text(f"{b}:J3:lbl", "J3 GH4P (G1 B-SIDE DNP)", X0 + 5.0, Y0 - 1.2, "Cmts.User", size=0.65, thickness=0.11))

    # Compact F.SilkS warning cleanly in open mid-gap between U1/J2 and J1 (>= 0.80 mm -> 0 DRC warnings)
    cx = (X0 + X1) / 2.0
    parts.append(_gr_text(f"{b}:silk_1", "UNROUTED", cx, Y0 + 5.35, "F.SilkS", size=0.80, thickness=0.15))
    parts.append(_gr_text(f"{b}:silk_2", "NO FAB", cx, Y0 + 6.45, "F.SilkS", size=0.80, thickness=0.15))

    # Full engineering comments on Cmts.User below board outline
    comment_lines = [
        "RWC-H1A PASSIVE ID BOARD (T1/G1) | 10.0 x 10.0 mm | 2L 1.6 mm (0 mounting holes)",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "T1 STYLUS: J2 PAD_TIP_T1 -> USB_GND ONLY (ISOLATED FROM POWER GND); U1 DS28E07P+ (TSOC-6)",
        "G1 OPTIONAL: J3 GH1.25-4P (DNP on T1); verify hands_a.py 1.2 mm slot width vs 1.6 mm FR4",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                cx,
                Y1 + 4.5 + i * 2.6,
                "Cmts.User",
                size=0.85,
                thickness=0.13,
            )
        )

    parts.append(")\n")
    return "".join(parts)


def main(argv: list[str] | None = None) -> int:
    board_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=board_dir / "passive-id-board.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_passive_id_board()
    if args.check:
        if not args.out.exists() or args.out.read_text(encoding="utf-8") != content:
            print(f"MISMATCH: {args.out}", file=sys.stderr)
            return 1
        return 0

    os.makedirs(args.out.parent, exist_ok=True)
    args.out.write_text(content, encoding="utf-8", newline="\n")
    print(f"Wrote {args.out} ({len(content)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
