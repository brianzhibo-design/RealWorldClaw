#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB template for RWC-H1A Arm Board.

CAD reference (FROZEN F32): arm_a.py L161-175, hardware.csv F32, arm-board/设计说明.md §1.
  - Envelope: 30.0 x 56.0 mm, 4-layer 1.6 mm (mounts inside shoulder ball front half 03-001)
  - Frozen F32 mounting holes: H1, H2 (2x M2, Phi 2.20 mm NPTH, isolated NC, 48.0 mm pitch;
    6.0 mm from -x left edge, 4.0 mm from +/-z top/bottom edges; Phi 6.0 mm boss seating keepout)
  - Edge connector keepouts: J1A/J1B (W30 shoulder), J2 (W31 S1-S5 servo bus),
    J3A/J3B (W36 wrist port), J4 (W38 teach button), J5 (W37 OV2735 USB).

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
PAGE_H = 78.0
X0 = 37.0
Y0 = 5.0
W = 30.0
H = 56.0
X1 = X0 + W
Y1 = Y0 + H

# Frozen F32 mounting holes (arm_a.py:161-174): 6.0 mm from -x edge, 4.0 mm from +/-z edges (48.0 mm pitch)
MOUNT_HOLES = [
    ("H1", "M2_F32_TOP", X0 + 6.0, Y0 + 4.0, -4.4, 0.0),
    ("H2", "M2_F32_BOT", X0 + 6.0, Y1 - 4.0, -4.4, 0.0),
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
        '\t(generator "rwc_arm_board_pcb_template")\n'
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


def _npth_m2_f32_fp(
    key: str, ref: str, val: str, x: float, y: float, ref_dx: float, ref_dy: float
) -> str:
    return (
        '\t(footprint "MountingHole_2.2mm_M2_F32_NPTH_NC"\n'
        '\t\t(layer "F.Cu")\n'
        f'\t\t(uuid "{_uid(key + ":fp")}")\n'
        f"\t\t(at {_f(x)} {_f(y)})\n"
        f'\t\t(property "Reference" "{_esc(ref)}"\n'
        f"\t\t\t(at {_f(ref_dx)} {_f(ref_dy)} 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        f'\t\t\t(uuid "{_uid(key + ":ref")}")\n'
        "\t\t\t(effects (font (size 0.78 0.78) (thickness 0.12)))\n"
        "\t\t)\n"
        f'\t\t(property "Value" "{_esc(val)}"\n'
        "\t\t\t(at 0 3.5 0)\n"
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
        '\t\t(pad "" np_thru_hole circle (at 0 0) (size 2.2 2.2) (drill 2.2) (layers "*.Cu" "*.Mask") '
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


def build_arm_board() -> str:
    b = "arm-board"
    parts = [_header()]

    # Closed 4-edge board outline: 30.0 x 56.0 mm (CAD-frozen)
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # Frozen F32 mounting holes H1, H2 (2x M2 NPTH NC @ 48.0 mm pitch)
    for ref, val, hx, hy, rdx, rdy in MOUNT_HOLES:
        parts.append(_npth_m2_f32_fp(f"{b}:{ref}", ref, val, hx, hy, rdx, rdy))

    # Top-right edge: J1A Mini-Fit Jr. 6P (W30 shoulder power)
    parts.append(
        _keepout_box(
            f"{b}:J1A",
            "J1A MF6P\nW30 PWR",
            X0 + 12.0,
            Y0 + 1.0,
            X0 + 25.8,
            Y0 + 10.6,
            margin=0.35,
            text_size=0.62,
        )
    )

    # Left edge (between H1 and H2): J1B GH1.25-8P (W30 sig), J3B GH1.25-10P (W36 wrist sig)
    parts.append(
        _keepout_box(
            f"{b}:J1B",
            "J1B GH8P W30",
            X0 + 1.0,
            Y0 + 11.5,
            X0 + 5.5,
            Y0 + 24.8,
            margin=0.35,
            angle=90.0,
            text_size=0.55,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J3B",
            "J3B GH10P W36",
            X0 + 1.0,
            Y0 + 28.5,
            X0 + 5.5,
            Y0 + 44.3,
            margin=0.35,
            angle=90.0,
            text_size=0.55,
        )
    )

    # Right edge: J2 PH2.0-3P (W31 servo bus), J5 GH1.25-4P (W37 OV2735), J4 GH1.25-2P (W38 teach)
    parts.append(
        _keepout_box(
            f"{b}:J2",
            "J2 PH3P\nW31",
            X1 - 5.8,
            Y0 + 13.5,
            X1 - 1.0,
            Y0 + 21.4,
            margin=0.35,
            angle=90.0,
            text_size=0.52,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J5",
            "J5 GH4P\nW37 CAM",
            X1 - 5.5,
            Y0 + 24.5,
            X1 - 1.0,
            Y0 + 32.8,
            margin=0.35,
            angle=90.0,
            text_size=0.50,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J4",
            "J4\nW38",
            X1 - 5.5,
            Y0 + 36.0,
            X1 - 1.0,
            Y0 + 41.8,
            margin=0.35,
            angle=90.0,
            text_size=0.50,
        )
    )

    # Bottom-right edge: J3A Mini-Fit Jr. 4P (W36 wrist power)
    parts.append(
        _keepout_box(
            f"{b}:J3A",
            "J3A MF4P\nW36 PWR",
            X0 + 14.0,
            Y1 - 10.6,
            X0 + 23.6,
            Y1 - 1.0,
            margin=0.35,
            text_size=0.60,
        )
    )

    # Prominent F.SilkS warning rotated 90 deg along 56 mm central clear spine (>= 0.80 mm -> 0 DRC warnings)
    cy = (Y0 + Y1) / 2.0
    parts.append(
        _gr_text(
            f"{b}:silk_title",
            "ARM BOARD 30x56mm (FROZEN F32)",
            X0 + 11.4,
            cy,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
            angle=90.0,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn1",
            "UNROUTED MECHANICAL TEMPLATE",
            X0 + 14.6,
            cy,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
            angle=90.0,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn2",
            "NOT FOR FABRICATION",
            X0 + 17.8,
            cy,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
            angle=90.0,
        )
    )

    # Full engineering comments on Cmts.User below board outline
    cx = (X0 + X1) / 2.0
    comment_lines = [
        "RWC-H1A ARM BOARD (x2 L/R) | 30.0 x 56.0 mm | 4L 1.6 mm (CAD-FROZEN F32)",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "CAD: arm_a.py L161-175 | H1/H2 M2 NPTH (NC) Phi 2.20 mm @ x=6.0 mm from -x, y=4.0/52.0 mm (48.0 mm pitch)",
        "Layout: verify S1 servo clearance (+0.200 mm), TPS25982 2-EP isolation, USB2514B DN1->J5(OV2735)",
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
        default=board_dir / "arm-board.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_arm_board()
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
