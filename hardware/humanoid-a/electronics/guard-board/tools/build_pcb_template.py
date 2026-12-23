#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB template for RWC-H1A Guard Board (main).

Ref: guard-board/设计说明.md §1, §5 (L127 explicitly notes outline & holes pending chassis CAD).
  - Provisional starter envelope: 60.0 x 50.0 mm, 4-layer 1.6 mm
    (matches base-board-a 60.0 mm width / 52.0 mm X hole pitch for chassis bay stacking;
     explicitly stamped PROVISIONAL ENVELOPE pending chassis CAD freeze)
  - Mounting holes: H1-H4 (4x M3, Phi 3.20 mm NPTH, isolated NC per schematic,
    provisional 52.0 x 42.0 mm pitch, 4.0 mm inset)
  - Edge connector keepouts: J1 GH1.25-7P (W54 -> base-board-a J5), J2 GH1.25-4P (USB DNP),
    SW1 BOOTSEL, JC1/JC2 GH1.25-6P (W56 collar halves), JH1-JH4 GH1.25-8P (W55 wheel pods).

STATUS: UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION (PROVISIONAL ENVELOPE).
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

PAGE_W = 104.0
PAGE_H = 74.0
X0 = 22.0
Y0 = 6.0
W = 60.0
H = 50.0
X1 = X0 + W
Y1 = Y0 + H

# Provisional M3 NPTH mounting holes: 52.0 x 42.0 mm pitch, 4.0 mm inset (NC isolated)
MOUNT_HOLES = [
    ("H1", X0 + 4.0, Y0 + 4.0, 5.0, 0.0),
    ("H2", X1 - 4.0, Y0 + 4.0, -5.0, 0.0),
    ("H3", X0 + 4.0, Y1 - 4.0, 5.0, 0.0),
    ("H4", X1 - 4.0, Y1 - 4.0, -5.0, 0.0),
]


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
        '\t(generator "rwc_guard_board_pcb_template")\n'
        '\t(generator_version "1.0")\n'
        "\t(general\n"
        "\t\t(thickness 1.6)\n"
        "\t\t(legacy_teardrops no)\n"
        "\t)\n"
        f'\t(paper "User" {_f(PAGE_W)} {_f(PAGE_H)})\n'
        "\t(layers\n"
        '\t\t(0 "F.Cu" signal)\n'
        '\t\t(4 "In1.Cu" power)\n'
        '\t\t(6 "In2.Cu" power)\n'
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


def _gr_rect(
    key: str,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    layer: str,
    width: float = 0.1,
) -> str:
    return (
        "\t(gr_rect\n"
        f"\t\t(start {_f(x0)} {_f(y0)})\n"
        f"\t\t(end {_f(x1)} {_f(y1)})\n"
        f"\t\t(stroke (width {_f(width)}) (type solid))\n"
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


def _npth_m3_hole_fp(
    key: str, ref: str, x: float, y: float, ref_dx: float, ref_dy: float
) -> str:
    return (
        '\t(footprint "MountingHole_3.2mm_M3_NPTH_NC"\n'
        '\t\t(layer "F.Cu")\n'
        f'\t\t(uuid "{_uid(key + ":fp")}")\n'
        f"\t\t(at {_f(x)} {_f(y)})\n"
        f'\t\t(property "Reference" "{_esc(ref)}"\n'
        f"\t\t\t(at {_f(ref_dx)} {_f(ref_dy)} 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        f'\t\t\t(uuid "{_uid(key + ":ref")}")\n'
        "\t\t\t(effects (font (size 0.80 0.80) (thickness 0.13)))\n"
        "\t\t)\n"
        '\t\t(property "Value" "M3_NPTH_NC"\n'
        "\t\t\t(at 0 3.6 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        "\t\t\t(hide yes)\n"
        f'\t\t\t(uuid "{_uid(key + ":val")}")\n'
        "\t\t\t(effects (font (size 0.65 0.65) (thickness 0.10)))\n"
        "\t\t)\n"
        "\t\t(attr exclude_from_pos_files exclude_from_bom)\n"
        '\t\t(fp_circle (center 0 0) (end 3.0 0) (stroke (width 0.10) (type solid)) (fill none) (layer "F.Fab") '
        f'(uuid "{_uid(key + ":fab")}"))\n'
        '\t\t(fp_circle (center 0 0) (end 3.3 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") '
        f'(uuid "{_uid(key + ":crtyd")}"))\n'
        '\t\t(pad "" np_thru_hole circle (at 0 0) (size 3.2 3.2) (drill 3.2) (layers "*.Cu" "*.Mask") '
        f'(uuid "{_uid(key + ":pad")}"))\n'
        "\t)\n"
    )


def _keepout_box(
    key: str,
    label: str,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    margin: float = 0.35,
    angle: float = 0.0,
    text_size: float = 0.56,
) -> str:
    out = _gr_rect(key + ":fab", x0, y0, x1, y1, "F.Fab", width=0.10)
    out += _gr_rect(
        key + ":crtyd",
        x0 - margin,
        y0 - margin,
        x1 + margin,
        y1 + margin,
        "F.CrtYd",
        width=0.05,
    )
    out += _gr_text(
        key + ":lbl",
        label,
        (x0 + x1) / 2.0,
        (y0 + y1) / 2.0,
        "F.Fab",
        size=text_size,
        thickness=0.10,
        angle=angle,
    )
    return out


def build_guard_board() -> str:
    b = "guard-board"
    parts = [_header()]

    # Closed 4-edge board outline: 60.0 x 50.0 mm (PROVISIONAL ENVELOPE)
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # H1-H4: 4x M3 NPTH isolated mounting holes (provisional 52.0 x 42.0 mm pitch)
    for ref, hx, hy, rdx, rdy in MOUNT_HOLES:
        parts.append(_npth_m3_hole_fp(f"{b}:{ref}", ref, hx, hy, rdx, rdy))

    # Left edge: J1 W54 upstream (GH1.25-7P), J2 USB flash DNP (GH1.25-4P), SW1 BOOTSEL
    parts.append(
        _keepout_box(
            f"{b}:J1",
            "J1 GH7P W54",
            X0 + 1.0,
            Y0 + 9.5,
            X0 + 5.5,
            Y0 + 21.5,
            margin=0.35,
            angle=90.0,
            text_size=0.52,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J2",
            "J2 USB DNP",
            X0 + 1.0,
            Y0 + 24.0,
            X0 + 5.5,
            Y0 + 32.3,
            margin=0.35,
            angle=90.0,
            text_size=0.50,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:SW1",
            "SW1\nBOOT",
            X0 + 1.0,
            Y0 + 35.0,
            X0 + 5.5,
            Y0 + 40.0,
            margin=0.35,
            text_size=0.48,
        )
    )

    # Top edge: JC1 / JC2 collar half-ring connectors (GH1.25-6P W56)
    parts.append(
        _keepout_box(
            f"{b}:JC1",
            "JC1 GH6P\nW56 FRONT",
            X0 + 13.0,
            Y0 + 1.0,
            X0 + 23.8,
            Y0 + 5.5,
            margin=0.35,
            text_size=0.52,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:JC2",
            "JC2 GH6P\nW56 REAR",
            X0 + 36.2,
            Y0 + 1.0,
            X0 + 47.0,
            Y0 + 5.5,
            margin=0.35,
            text_size=0.52,
        )
    )

    # Right edge: JH1 (FR), JH2 (FL) wheel-pod connectors (GH1.25-8P W55)
    parts.append(
        _keepout_box(
            f"{b}:JH1",
            "JH1 GH8P FR",
            X1 - 5.5,
            Y0 + 10.0,
            X1 - 1.0,
            Y0 + 23.3,
            margin=0.35,
            angle=90.0,
            text_size=0.52,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:JH2",
            "JH2 GH8P FL",
            X1 - 5.5,
            Y0 + 26.7,
            X1 - 1.0,
            Y0 + 40.0,
            margin=0.35,
            angle=90.0,
            text_size=0.52,
        )
    )

    # Bottom edge: JH3 (RL), JH4 (RR) wheel-pod connectors (GH1.25-8P W55)
    parts.append(
        _keepout_box(
            f"{b}:JH3",
            "JH3 GH8P\nW55 RL",
            X0 + 12.5,
            Y1 - 5.5,
            X0 + 25.8,
            Y1 - 1.0,
            margin=0.35,
            text_size=0.52,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:JH4",
            "JH4 GH8P\nW55 RR",
            X0 + 34.2,
            Y1 - 5.5,
            X0 + 47.5,
            Y1 - 1.0,
            margin=0.35,
            text_size=0.52,
        )
    )

    # Prominent F.SilkS warning cleanly centered inside open core area (>= 0.80 mm -> 0 DRC warnings)
    cx = (X0 + X1) / 2.0
    parts.append(
        _gr_text(
            f"{b}:silk_title",
            "GUARD BOARD 60x50mm (PROVISIONAL)",
            cx,
            Y0 + 19.5,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn",
            "UNROUTED MECHANICAL TEMPLATE",
            cx,
            Y0 + 24.5,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_prov",
            "NOT FOR FABRICATION - PENDING CAD",
            cx,
            Y0 + 29.5,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )

    # Full engineering comments on Cmts.User below board outline
    comment_lines = [
        "RWC-H1A GUARD BOARD (MAIN, RP2040 + TCA9548A) | 60.0 x 50.0 mm | 4L 1.6 mm",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "PROVISIONAL ENVELOPE: guard-board design-notes L127 leaves outline & hole pitch pending chassis CAD freeze",
        "H1-H4 M3 NPTH (NC) Phi 3.20 mm @ 52.0 x 42.0 mm provisional pitch (matches base-board-a 52.0 mm X pitch)",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                cx,
                Y1 + 4.5 + i * 2.6,
                "Cmts.User",
                size=0.90,
                thickness=0.14,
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
        default=board_dir / "guard-board.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_guard_board()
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
