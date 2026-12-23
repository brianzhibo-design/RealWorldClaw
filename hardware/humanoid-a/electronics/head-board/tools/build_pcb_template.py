#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB template for RWC-H1A Head Board.

CAD reference: h1_limbs.py head_board() (L236-238) & head_inner_frame() F30 standoffs (L203-205).
  - Envelope: 50.0 x 40.0 mm, 4-layer 1.6 mm
  - Mounting holes (F30): H1-H4 (4x M2.5, Phi 2.70 mm NPTH, isolated NC per schematic,
    42.0 x 32.0 mm pitch, 4.0 mm inset from all 4 board edges; Phi 5.20 mm boss seating ring)
  - Edge connector & hub keepouts: J1A/J1B (W20 neck), J3/J4/J5 (DN1 OV2735 / DN2 LCD-2.8 /
    DN3 USB TO AUDIO), J2 (W21 S7/S8 servos), J6/J6B (W25 speaker DNP), J7 (W26 DNP),
    J8 (I2C DNP), U4 (USB2514B-AEZC).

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

PAGE_W = 104.0
PAGE_H = 66.0
X0 = 27.0
Y0 = 5.0
W = 50.0
H = 40.0
X1 = X0 + W
Y1 = Y0 + H

# CAD F30 mounting holes (h1_limbs.py:204): 42.0 x 32.0 mm pitch, 4.0 mm inset (NC isolated)
MOUNT_HOLES = [
    ("H1", X0 + 4.0, Y0 + 4.0, -4.4, 0.0),
    ("H2", X1 - 4.0, Y0 + 4.0, 4.4, 0.0),
    ("H3", X0 + 4.0, Y1 - 4.0, -4.4, 0.0),
    ("H4", X1 - 4.0, Y1 - 4.0, 4.4, 0.0),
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
        '\t(generator "rwc_head_board_pcb_template")\n'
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


def _npth_m25_f30_fp(
    key: str, ref: str, x: float, y: float, ref_dx: float, ref_dy: float
) -> str:
    return (
        '\t(footprint "MountingHole_2.7mm_M2.5_F30_NPTH_NC"\n'
        '\t\t(layer "F.Cu")\n'
        f'\t\t(uuid "{_uid(key + ":fp")}")\n'
        f"\t\t(at {_f(x)} {_f(y)})\n"
        f'\t\t(property "Reference" "{_esc(ref)}"\n'
        f"\t\t\t(at {_f(ref_dx)} {_f(ref_dy)} 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        f'\t\t\t(uuid "{_uid(key + ":ref")}")\n'
        "\t\t\t(effects (font (size 0.75 0.75) (thickness 0.12)))\n"
        "\t\t)\n"
        '\t\t(property "Value" "M2.5_F30_NC"\n'
        "\t\t\t(at 0 3.2 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        "\t\t\t(hide yes)\n"
        f'\t\t\t(uuid "{_uid(key + ":val")}")\n'
        "\t\t\t(effects (font (size 0.65 0.65) (thickness 0.10)))\n"
        "\t\t)\n"
        "\t\t(attr exclude_from_pos_files exclude_from_bom)\n"
        '\t\t(fp_circle (center 0 0) (end 2.6 0) (stroke (width 0.10) (type solid)) (fill none) (layer "F.Fab") '
        f'(uuid "{_uid(key + ":fab")}"))\n'
        '\t\t(fp_circle (center 0 0) (end 2.9 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") '
        f'(uuid "{_uid(key + ":crtyd")}"))\n'
        '\t\t(pad "" np_thru_hole circle (at 0 0) (size 2.7 2.7) (drill 2.7) (layers "*.Cu" "*.Mask") '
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
    text_size: float = 0.50,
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
        thickness=0.09,
        angle=angle,
    )
    return out


def build_head_board() -> str:
    b = "head-board"
    parts = [_header()]

    # Closed 4-edge board outline: 50.0 x 40.0 mm
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # H1-H4: 4x M2.5 NPTH isolated holes (42.0 x 32.0 mm pitch per h1_limbs.py:204)
    for ref, hx, hy, rdx, rdy in MOUNT_HOLES:
        parts.append(_npth_m25_f30_fp(f"{b}:{ref}", ref, hx, hy, rdx, rdy))

    # Top edge: USB 2.0 downstream ports J3 (DN1 OV2735), J4 (DN2 LCD-2.8), J5 (DN3 Audio)
    parts.append(
        _keepout_box(
            f"{b}:J3",
            "J3 GH4P\nW23 CAM",
            X0 + 8.5,
            Y0 + 1.0,
            X0 + 16.8,
            Y0 + 5.5,
            text_size=0.48,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J4",
            "J4 GH4P\nW24 LCD",
            X0 + 20.8,
            Y0 + 1.0,
            X0 + 29.1,
            Y0 + 5.5,
            text_size=0.48,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J5",
            "J5 GH4P\nDN3 AUD",
            X0 + 33.2,
            Y0 + 1.0,
            X0 + 41.5,
            Y0 + 5.5,
            text_size=0.48,
        )
    )

    # Left edge: J1B GH1.25-8P (W20 neck sig), J7 GH1.25-3P (W26 DNP)
    parts.append(
        _keepout_box(
            f"{b}:J1B",
            "J1B GH8P W20",
            X0 + 1.0,
            Y0 + 8.2,
            X0 + 5.5,
            Y0 + 21.5,
            angle=90.0,
            text_size=0.48,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J7",
            "J7 DNP",
            X0 + 1.0,
            Y0 + 24.0,
            X0 + 5.5,
            Y0 + 31.0,
            angle=90.0,
            text_size=0.48,
        )
    )

    # Right edge: J2 PH2.0-3P (W21 S7/S8 neck servos), J6/J6B PH2.0-2P (W25 speaker DNP)
    parts.append(
        _keepout_box(
            f"{b}:J2",
            "J2 PH3P\nS7/S8",
            X1 - 5.8,
            Y0 + 8.2,
            X1 - 1.0,
            Y0 + 16.1,
            angle=90.0,
            text_size=0.48,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J6_J6B",
            "J6/J6B\nW25 DNP",
            X1 - 5.8,
            Y0 + 18.6,
            X1 - 1.0,
            Y0 + 30.8,
            angle=90.0,
            text_size=0.48,
        )
    )

    # Bottom edge: J1A Mini-Fit Jr. 6P (W20 neck power), U4 USB2514B hub, J8 spare I2C (DNP)
    parts.append(
        _keepout_box(
            f"{b}:J1A",
            "J1A MF6P\nW20 PWR",
            X0 + 8.2,
            Y1 - 10.6,
            X0 + 22.0,
            Y1 - 1.0,
            text_size=0.58,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:U4",
            "U4\nUSB2514B",
            X0 + 24.4,
            Y1 - 9.0,
            X0 + 31.4,
            Y1 - 2.0,
            text_size=0.48,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J8",
            "J8 I2C\nDNP",
            X0 + 33.4,
            Y1 - 5.5,
            X0 + 41.7,
            Y1 - 1.0,
            text_size=0.48,
        )
    )

    # Prominent F.SilkS warning cleanly inside open central band (>= 0.80 mm -> 0 DRC warnings)
    cx = (X0 + X1) / 2.0
    parts.append(
        _gr_text(
            f"{b}:silk_title",
            "HEAD BOARD 50x40mm (F30, 4L)",
            cx,
            Y0 + 12.2,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn1",
            "UNROUTED MECHANICAL TEMPLATE",
            cx,
            Y0 + 16.5,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn2",
            "NOT FOR FABRICATION",
            cx,
            Y0 + 20.8,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )

    # Full engineering comments on Cmts.User below board outline
    comment_lines = [
        "RWC-H1A HEAD BOARD | 50.0 x 40.0 mm | 4L 1.6 mm (CAD F30)",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "CAD ref: h1_limbs.py L204/236 | H1-H4 M2.5 NPTH (NC) Phi 2.70 mm @ 42.0 x 32.0 mm (4.0 mm inset)",
        "Layout: USB2514B DN1->J3(OV2735) DN2->J4(LCD-2.8) DN3->J5(Audio); verify head inner-frame F30 pitch before fab",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                cx,
                Y1 + 4.5 + i * 2.7,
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
        default=board_dir / "head-board.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_head_board()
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
