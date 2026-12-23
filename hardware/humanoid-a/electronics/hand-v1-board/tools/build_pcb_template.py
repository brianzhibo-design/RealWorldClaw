#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB template for RWC-H1A Hand V1 Board.

CAD reference: hands_a.py V1["board"] = ((-10.0, -22.0, 10.0), (10.0, -20.4, 36.0)) -> 20.0 x 26.0 x 1.6 mm.
  - Envelope: 20.0 x 26.0 mm, 4-layer 1.6 mm (compact V1 suction-hand housing slot)
  - Mounting holes (PROVISIONAL): H1, H2 (2x M2_TBD, Phi 2.20 mm NPTH, isolated NC per schematic;
    hand-v1-board/设计说明.md notes screw pitch & hardware.csv fastener row pending CAD freeze)
  - Keepouts: J1A/J1B (wrist power/sig), U6 XGZP6847A DIP-6 vacuum sensor + Phi 3.6 mm nozzle clearance,
    J2/J3 (12V pump / NO valve AO3400A outputs), J4 (NTC), plus back-side (B) advisory for U4 STM32G030F6P6,
    U5 INA219, J5 SWD due to tight 20x26 mm THT density.

STATUS: UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION (PROVISIONAL HOLES & DENSITY).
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
PAGE_H = 54.0
X0 = 42.0
Y0 = 5.0
W = 20.0
H = 26.0
X1 = X0 + W
Y1 = Y0 + H

# Provisional diagonal M2_TBD NPTH NC mounting holes (pending V1 CAD freeze)
MOUNT_HOLES = [
    ("H1", X0 + 2.5, Y0 + 2.5, -3.5, 0.0),
    ("H2", X1 - 2.5, Y1 - 2.5, 3.5, 0.0),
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
        '\t(generator "rwc_hand_v1_pcb_template")\n'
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


def _npth_m2_fp(
    key: str, ref: str, x: float, y: float, ref_dx: float, ref_dy: float
) -> str:
    return (
        '\t(footprint "MountingHole_2.2mm_M2_Provisional_NPTH_NC"\n'
        '\t\t(layer "F.Cu")\n'
        f'\t\t(uuid "{_uid(key + ":fp")}")\n'
        f"\t\t(at {_f(x)} {_f(y)})\n"
        f'\t\t(property "Reference" "{_esc(ref)}"\n'
        f"\t\t\t(at {_f(ref_dx)} {_f(ref_dy)} 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        f'\t\t\t(uuid "{_uid(key + ":ref")}")\n'
        "\t\t\t(effects (font (size 0.70 0.70) (thickness 0.11)))\n"
        "\t\t)\n"
        '\t\t(property "Value" "M2_TBD_NC"\n'
        "\t\t\t(at 0 2.8 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        "\t\t\t(hide yes)\n"
        f'\t\t\t(uuid "{_uid(key + ":val")}")\n'
        "\t\t\t(effects (font (size 0.60 0.60) (thickness 0.10)))\n"
        "\t\t)\n"
        "\t\t(attr exclude_from_pos_files exclude_from_bom)\n"
        '\t\t(fp_circle (center 0 0) (end 1.9 0) (stroke (width 0.10) (type solid)) (fill none) (layer "F.Fab") '
        f'(uuid "{_uid(key + ":fab")}"))\n'
        '\t\t(fp_circle (center 0 0) (end 2.2 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") '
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
    margin: float = 0.25,
    angle: float = 0.0,
    text_size: float = 0.44,
    label_y: float | None = None,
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
        label_y if label_y is not None else (y0 + y1) / 2.0,
        "F.Fab",
        size=text_size,
        thickness=0.08,
        angle=angle,
    )
    return out


def build_hand_v1_board() -> str:
    b = "hand-v1-board"
    parts = [_header()]

    # Closed 4-edge board outline: 20.0 x 26.0 mm (hands_a.py V1["board"])
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # Provisional H1, H2 (2x M2 NPTH NC)
    for ref, hx, hy, rdx, rdy in MOUNT_HOLES:
        parts.append(_npth_m2_fp(f"{b}:{ref}", ref, hx, hy, rdx, rdy))

    # Top-right: J1A Mini-Fit Jr. 6P (13.8 x 9.6 mm wrist power)
    parts.append(
        _keepout_box(
            f"{b}:J1A",
            "J1A MF6P\nV1 PWR",
            X0 + 5.6,
            Y0 + 0.6,
            X0 + 19.4,
            Y0 + 10.2,
            text_size=0.50,
        )
    )

    # Left edge: J1B GH1.25-8P (4.5 x 13.3 mm wrist sig), J4 GH1.25-2P (NTC)
    parts.append(
        _keepout_box(
            f"{b}:J1B",
            "J1B GH8P",
            X0 + 0.6,
            Y0 + 5.6,
            X0 + 5.1,
            Y0 + 18.9,
            angle=90.0,
            text_size=0.45,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J4",
            "J4\nNTC",
            X0 + 0.6,
            Y0 + 20.6,
            X0 + 6.4,
            Y0 + 25.1,
            text_size=0.42,
        )
    )

    # Lower-mid: U6 XGZP6847A DIP-6 vacuum sensor (11.6 x 9.0 mm rotated) + Phi 3.6 mm nozzle port
    u6_x0, u6_y0, u6_x1, u6_y1 = X0 + 6.4, Y0 + 11.0, X0 + 18.0, Y0 + 20.0
    parts.append(
        _keepout_box(
            f"{b}:U6_VAC",
            "U6 XGZP6847A",
            u6_x0,
            u6_y0,
            u6_x1,
            u6_y1,
            margin=0.30,
            text_size=0.42,
            label_y=u6_y0 + 1.6,
        )
    )
    parts.append(_gr_circle(f"{b}:U6_nozzle", (u6_x0 + u6_x1) / 2.0, u6_y0 + 5.4, 1.8, "F.Fab", width=0.10))
    parts.append(
        _gr_text(
            f"{b}:U6_port_lbl",
            "VAC",
            (u6_x0 + u6_x1) / 2.0,
            u6_y0 + 5.4,
            "F.Fab",
            size=0.40,
            thickness=0.08,
        )
    )

    # Bottom-mid: J2/J3 pump & NO-valve AO3400A outputs (compact keepout zone; B-side MCU/INA219/SWD)
    parts.append(
        _keepout_box(
            f"{b}:J2_J3",
            "J2/J3\nPMP/VLV",
            X0 + 7.2,
            Y0 + 20.8,
            X0 + 14.6,
            Y0 + 25.3,
            text_size=0.40,
        )
    )
    # Dashed Dwgs.User advisory outline for back-side U4 STM32G030F6P6 + U5 INA219 + J5 SWD
    parts.append(
        _gr_rect(
            f"{b}:bside_mcu",
            X0 + 6.8,
            Y0 + 1.8,
            X0 + 18.4,
            Y0 + 9.0,
            "Dwgs.User",
            width=0.08,
            stroke_type="dash",
        )
    )

    # Prominent F.SilkS warning rotated 90 deg cleanly inside 20 x 26 mm (>= 0.80 mm, clear of H1/H2/VAC -> 0 DRC warnings)
    cy = (Y0 + Y1) / 2.0
    parts.append(
        _gr_text(
            f"{b}:silk_warn1",
            "UNROUTED MECHANICAL TEMPLATE",
            X0 + 7.6,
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
            "NOT FOR FABRICATION (PROV)",
            X0 + 15.0,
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
        "RWC-H1A HAND V1 BOARD (SUCTION) | 20.0 x 26.0 mm | 4L 1.6 mm",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "PROVISIONAL: envelope from hands_a.py V1['board']; H1/H2 M2 pitch & double-sided/THT density pending CAD freeze",
        "Key zones: U6 XGZP6847A vacuum port, J2/J3 AO3400A pump+NO-valve, J4 NTC; B-side: U4 STM32G030, U5 INA219, J5 SWD",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                cx,
                Y1 + 4.5 + i * 2.7,
                "Cmts.User",
                size=0.88,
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
        default=board_dir / "hand-v1-board.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_hand_v1_board()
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
