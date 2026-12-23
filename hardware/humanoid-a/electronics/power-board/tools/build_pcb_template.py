#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB template for RWC-H1A Power Board.

CAD reference: h1_torso.py power_board() / PWR_HOLES & hardware.csv F16/F16s/F16i.
  - Envelope: 88.0 x 46.0 mm, 4-layer 1.6 mm (2 oz copper target)
  - Mounting holes: H1-H4 (4x M3, Phi 3.20 mm PTH, 72.0 x 38.0 mm pitch;
    8.0 mm inset from +/-x edges to clear 2020 mounts, 4.0 mm inset from +/-y edges)
  - Edge connector & power keepouts: J1 XT60 BAT_IN, J2 CHG, J3 E-STOP, J4 PWRBTN,
    J7/J9 GH1.25 telemetry, J10 FAN(DNP), J5/J6/J8 XT30 outputs, F1/F4/F5 blade fuses,
    Q1-Q3 SQJ409EP MOSFET zone.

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

PAGE_W = 114.0
PAGE_H = 72.0
X0 = 13.0
Y0 = 6.0
W = 88.0
H = 46.0
X1 = X0 + W
Y1 = Y0 + H

# CAD PWR_HOLES: 72.0 x 38.0 mm pitch (8.0 mm X-inset, 4.0 mm Y-inset)
MOUNT_HOLES = [
    ("H1", X0 + 8.0, Y0 + 4.0, -5.2, 0.0),
    ("H2", X1 - 8.0, Y0 + 4.0, 5.2, 0.0),
    ("H3", X0 + 8.0, Y1 - 4.0, -5.2, 0.0),
    ("H4", X1 - 8.0, Y1 - 4.0, 5.2, 0.0),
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
        '\t(generator "rwc_power_board_pcb_template")\n'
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


def _pth_m3_hole_fp(
    key: str, ref: str, x: float, y: float, ref_dx: float, ref_dy: float
) -> str:
    return (
        '\t(footprint "MountingHole_3.2mm_M3_PTH_Pad"\n'
        '\t\t(layer "F.Cu")\n'
        f'\t\t(uuid "{_uid(key + ":fp")}")\n'
        f"\t\t(at {_f(x)} {_f(y)})\n"
        f'\t\t(property "Reference" "{_esc(ref)}"\n'
        f"\t\t\t(at {_f(ref_dx)} {_f(ref_dy)} 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        f'\t\t\t(uuid "{_uid(key + ":ref")}")\n'
        "\t\t\t(effects (font (size 0.80 0.80) (thickness 0.13)))\n"
        "\t\t)\n"
        '\t\t(property "Value" "M3_PTH_GND"\n'
        "\t\t\t(at 0 3.6 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        "\t\t\t(hide yes)\n"
        f'\t\t\t(uuid "{_uid(key + ":val")}")\n'
        "\t\t\t(effects (font (size 0.7 0.7) (thickness 0.12)))\n"
        "\t\t)\n"
        "\t\t(attr exclude_from_pos_files exclude_from_bom)\n"
        '\t\t(fp_circle (center 0 0) (end 3.0 0) (stroke (width 0.10) (type solid)) (fill none) (layer "F.Fab") '
        f'(uuid "{_uid(key + ":fab")}"))\n'
        '\t\t(fp_circle (center 0 0) (end 3.3 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") '
        f'(uuid "{_uid(key + ":crtyd")}"))\n'
        '\t\t(pad "1" thru_hole circle (at 0 0) (size 6.0 6.0) (drill 3.2) (layers "*.Cu" "*.Mask") '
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
    margin: float = 0.4,
    angle: float = 0.0,
    text_size: float = 0.62,
) -> str:
    out = _gr_rect(key + ":fab", x0, y0, x1, y1, "F.Fab", width=0.11)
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


def build_power_board() -> str:
    b = "power-board"
    parts = [_header()]

    # Closed 4-edge board outline: 88.0 x 46.0 mm
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # H1-H4: 4x M3 PTH mounting holes (72.0 x 38.0 mm pitch, F16s M3x8+6 standoffs)
    for ref, hx, hy, rdx, rdy in MOUNT_HOLES:
        parts.append(_pth_m3_hole_fp(f"{b}:{ref}", ref, hx, hy, rdx, rdy))

    # Left edge: J1 XT60 battery input, J2 XH2.54 charge tap
    parts.append(
        _keepout_box(
            f"{b}:J1",
            "J1 XT60\nBAT_IN",
            X0 + 1.0,
            Y0 + 10.0,
            X0 + 9.2,
            Y0 + 25.8,
            margin=0.4,
            angle=90.0,
            text_size=0.65,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J2",
            "J2 XH2P\nCHG",
            X0 + 1.0,
            Y0 + 28.5,
            X0 + 6.8,
            Y0 + 35.9,
            margin=0.4,
            text_size=0.55,
        )
    )

    # Top edge: J3 E-STOP, J4 PWRBTN, J7 INA219 I2C, J9 ESTOP_OK/VBAT, J10 FAN(DNP)
    parts.append(
        _keepout_box(
            f"{b}:J3",
            "J3 XH4P\nESTOP W03",
            X0 + 13.5,
            Y0 + 1.0,
            X0 + 25.9,
            Y0 + 6.8,
            margin=0.4,
            text_size=0.58,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J4",
            "J4 PH4P\nPWRBTN",
            X0 + 28.5,
            Y0 + 1.0,
            X0 + 38.4,
            Y0 + 5.8,
            margin=0.4,
            text_size=0.56,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J7",
            "J7 GH4P\nW07 I2C",
            X0 + 41.0,
            Y0 + 1.0,
            X0 + 49.3,
            Y0 + 5.5,
            margin=0.4,
            text_size=0.55,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J9",
            "J9 GH3P\nW07b",
            X0 + 52.0,
            Y0 + 1.0,
            X0 + 59.0,
            Y0 + 5.5,
            margin=0.4,
            text_size=0.55,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J10",
            "J10 XH2P\nFAN DNP",
            X0 + 61.5,
            Y0 + 1.0,
            X0 + 68.9,
            Y0 + 6.8,
            margin=0.4,
            text_size=0.55,
        )
    )

    # Right edge: J5 12V_OUT XT30, J6 5V_PI XT30, J8 5V_CORE XT30
    parts.append(
        _keepout_box(
            f"{b}:J5",
            "J5 XT30\n12V OUT",
            X1 - 11.5,
            Y0 + 10.0,
            X1 - 1.0,
            Y0 + 15.4,
            margin=0.4,
            text_size=0.58,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J6",
            "J6 XT30\n5V PI",
            X1 - 11.5,
            Y0 + 19.5,
            X1 - 1.0,
            Y0 + 24.9,
            margin=0.4,
            text_size=0.58,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J8",
            "J8 XT30\n5V CORE",
            X1 - 11.5,
            Y0 + 29.0,
            X1 - 1.0,
            Y0 + 34.4,
            margin=0.4,
            text_size=0.58,
        )
    )

    # Bottom edge: F1 30A, F4 30A, F5 15A blade fuses + Q1-Q3 SQJ409EP power MOSFET zone
    parts.append(
        _keepout_box(
            f"{b}:F1",
            "F1 30A\nBLADE",
            X0 + 14.0,
            Y1 - 6.0,
            X0 + 26.0,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.56,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:F4",
            "F4 30A\nBLADE",
            X0 + 29.0,
            Y1 - 6.0,
            X0 + 41.0,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.56,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:F5",
            "F5 15A\nBLADE",
            X0 + 44.0,
            Y1 - 6.0,
            X0 + 56.0,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.56,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:Q1_Q3",
            "Q1-Q3 SQJ409EP\nMOSFET ZONE",
            X0 + 58.5,
            Y1 - 7.5,
            X0 + 74.0,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.56,
        )
    )

    # Prominent F.SilkS warning cleanly inside center open zone (>= 0.80 mm -> 0 DRC warnings)
    cx = (X0 + X1) / 2.0
    parts.append(
        _gr_text(
            f"{b}:silk_title",
            "RWC-H1A POWER BOARD  (88.0 x 46.0 mm, 4L 2oz)",
            cx,
            Y0 + 17.5,
            "F.SilkS",
            size=0.85,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn",
            "UNROUTED MECHANICAL TEMPLATE - NOT FOR FABRICATION",
            cx,
            Y0 + 22.5,
            "F.SilkS",
            size=0.85,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_mount",
            "MOUNT: 4x M3 PTH @ 72x38 mm (F16s) | 2x 5V 8A BUCK",
            cx,
            Y0 + 27.5,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )

    # Full engineering comments on Cmts.User below board outline
    comment_lines = [
        "RWC-H1A POWER BOARD | 88.0 x 46.0 mm | 4L 1.6 mm 2 oz Cu (waist tray D-rev envelope)",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "CAD ref: h1_torso.py power_board() / PWR_HOLES | H1-H4 M3 PTH Phi 3.20 mm @ 72.0 x 38.0 mm (8.0 X / 4.0 Y inset)",
        "Layout: 30 A VBAT >= 2 oz Cu, dual TPS568230 8A bucks (J6 5V_PI / J8 5V_CORE), color-key J5/J6/J8 XT30",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                cx,
                Y1 + 5.0 + i * 2.8,
                "Cmts.User",
                size=0.95,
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
        default=board_dir / "power-board.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_power_board()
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
