#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB template for RWC-H1A Base Board A.

CAD reference: base_a.py L359-360, L506, L520-526 (make_board_base) & hardware.csv A12/A12i.
  - Envelope: 60.0 x 56.0 mm, 4-layer 1.6 mm (>= 2 oz copper advisory for 4x wheel servo rail)
  - Mounting holes (A12): H1-H4 (4x M3, Phi 3.20 mm NPTH, isolated NC per schematic,
    52.0 x 48.0 mm pitch, 4.0 mm inset from all 4 board edges)
  - Edge connector keepouts: J1A/J1B (W50 waist), J2A/J2B/J3A/J3B (4x parallel PH2.0-3P
    S11-S14 wheel servos), J5 (W54 GH1.25-7P 5V to guard-board), J4 (DN4 USB DNP).
  - IMU orientation marker: U4 LSM6DSLTR (0x6A) +X RIGHT / +Y FWD (+Z UP) axes matching
    RWC-H1A-CONVENTIONS-001.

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

PAGE_W = 108.0
PAGE_H = 82.0
X0 = 24.0
Y0 = 6.0
W = 60.0
H = 56.0
X1 = X0 + W
Y1 = Y0 + H

# CAD A12 mounting holes (base_a.py:359,525): 52.0 x 48.0 mm pitch, 4.0 mm inset (NC isolated)
MOUNT_HOLES = [
    ("H1", X0 + 4.0, Y0 + 4.0, -5.0, 0.0),
    ("H2", X1 - 4.0, Y0 + 4.0, 5.0, 0.0),
    ("H3", X0 + 4.0, Y1 - 4.0, -5.0, 0.0),
    ("H4", X1 - 4.0, Y1 - 4.0, 5.0, 0.0),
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
        '\t(generator "rwc_base_board_a_pcb_template")\n'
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


def _npth_m3_a12_fp(
    key: str, ref: str, x: float, y: float, ref_dx: float, ref_dy: float
) -> str:
    return (
        '\t(footprint "MountingHole_3.2mm_M3_A12_NPTH_NC"\n'
        '\t\t(layer "F.Cu")\n'
        f'\t\t(uuid "{_uid(key + ":fp")}")\n'
        f"\t\t(at {_f(x)} {_f(y)})\n"
        f'\t\t(property "Reference" "{_esc(ref)}"\n'
        f"\t\t\t(at {_f(ref_dx)} {_f(ref_dy)} 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        f'\t\t\t(uuid "{_uid(key + ":ref")}")\n'
        "\t\t\t(effects (font (size 0.80 0.80) (thickness 0.13)))\n"
        "\t\t)\n"
        '\t\t(property "Value" "M3_A12_NC"\n'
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
    text_size: float = 0.54,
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


def build_base_board_a() -> str:
    b = "base-board-a"
    parts = [_header()]

    # Closed 4-edge board outline: 60.0 x 56.0 mm (CAD A12 belly bay)
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # H1-H4: 4x M3 NPTH isolated mounting holes (52.0 x 48.0 mm pitch per base_a.py:359)
    for ref, hx, hy, rdx, rdy in MOUNT_HOLES:
        parts.append(_npth_m3_a12_fp(f"{b}:{ref}", ref, hx, hy, rdx, rdy))

    # Top edge (+Y FWD): J1A Mini-Fit Jr. 6P (W50 waist power), J1B GH1.25-8P (W50 sig)
    parts.append(
        _keepout_box(
            f"{b}:J1A",
            "J1A MF6P\nW50 PWR",
            X0 + 10.5,
            Y0 + 1.0,
            X0 + 24.3,
            Y0 + 10.6,
            text_size=0.58,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J1B",
            "J1B GH8P\nW50 SIG",
            X0 + 28.5,
            Y0 + 1.0,
            X0 + 41.8,
            Y0 + 5.5,
            text_size=0.52,
        )
    )

    # Left edge (-X): J2B (S12 FL), J3A (S13 RL) wheel servo headers
    parts.append(
        _keepout_box(
            f"{b}:J2B",
            "J2B PH3P\nS12 FL",
            X0 + 1.0,
            Y0 + 13.5,
            X0 + 5.8,
            Y0 + 21.4,
            angle=90.0,
            text_size=0.50,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J3A",
            "J3A PH3P\nS13 RL",
            X0 + 1.0,
            Y0 + 34.5,
            X0 + 5.8,
            Y0 + 42.4,
            angle=90.0,
            text_size=0.50,
        )
    )

    # Right edge (+X): J2A (S11 FR), J3B (S14 RR) wheel servo headers
    parts.append(
        _keepout_box(
            f"{b}:J2A",
            "J2A PH3P\nS11 FR",
            X1 - 5.8,
            Y0 + 13.5,
            X1 - 1.0,
            Y0 + 21.4,
            angle=90.0,
            text_size=0.50,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J3B",
            "J3B PH3P\nS14 RR",
            X1 - 5.8,
            Y0 + 34.5,
            X1 - 1.0,
            Y0 + 42.4,
            angle=90.0,
            text_size=0.50,
        )
    )

    # Bottom edge (-Y REAR): J5 GH1.25-7P (W54 5V to guard-board), J4 GH1.25-4P (DN4 USB DNP)
    parts.append(
        _keepout_box(
            f"{b}:J5",
            "J5 GH7P\nW54 GUARD",
            X0 + 11.5,
            Y1 - 5.5,
            X0 + 23.5,
            Y1 - 1.0,
            text_size=0.50,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J4",
            "J4 GH4P\nDN4 DNP",
            X0 + 33.5,
            Y1 - 5.5,
            X0 + 41.8,
            Y1 - 1.0,
            text_size=0.50,
        )
    )

    # U4 LSM6DSLTR IMU keepout + explicit robot frame axis markers (+X RIGHT, +Y FWD, +Z UP)
    imu_cx, imu_cy = X0 + 37.0, Y0 + 16.5
    parts.append(
        _keepout_box(
            f"{b}:U4_IMU",
            "U4 LSM6DSLTR\n0x6A IMU",
            imu_cx - 6.0,
            imu_cy - 3.0,
            imu_cx + 6.0,
            imu_cy + 3.0,
            margin=0.4,
            text_size=0.50,
        )
    )
    # Orthogonal +X (right) and +Y (up/forward) reference arrows beside U4 on Dwgs.User
    ax0, ay0 = X0 + 14.5, Y0 + 18.5
    parts.append(_gr_line(f"{b}:axis_x", ax0, ay0, ax0 + 7.5, ay0, "Dwgs.User", width=0.14))
    parts.append(_gr_line(f"{b}:axis_x_a1", ax0 + 7.5, ay0, ax0 + 6.3, ay0 - 0.8, "Dwgs.User", width=0.14))
    parts.append(_gr_line(f"{b}:axis_x_a2", ax0 + 7.5, ay0, ax0 + 6.3, ay0 + 0.8, "Dwgs.User", width=0.14))
    parts.append(_gr_line(f"{b}:axis_y", ax0, ay0, ax0, ay0 - 6.5, "Dwgs.User", width=0.14))
    parts.append(_gr_line(f"{b}:axis_y_a1", ax0, ay0 - 6.5, ax0 - 0.8, ay0 - 5.3, "Dwgs.User", width=0.14))
    parts.append(_gr_line(f"{b}:axis_y_a2", ax0, ay0 - 6.5, ax0 + 0.8, ay0 - 5.3, "Dwgs.User", width=0.14))
    parts.append(_gr_text(f"{b}:axis_xlbl", "+X RIGHT", ax0 + 7.2, ay0 + 1.8, "Dwgs.User", size=0.65, thickness=0.11))
    parts.append(_gr_text(f"{b}:axis_ylbl", "+Y FWD", ax0 + 3.8, ay0 - 5.6, "Dwgs.User", size=0.65, thickness=0.11))

    # Prominent F.SilkS warning cleanly inside lower-center open zone (>= 0.80 mm -> 0 DRC warnings)
    cx = (X0 + X1) / 2.0
    parts.append(
        _gr_text(
            f"{b}:silk_title",
            "BASE BOARD A 60x56mm (A12, 4L 2oz)",
            cx,
            Y0 + 27.0,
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
            Y0 + 32.2,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn2",
            "NOT FOR FABRICATION | +Y FWD",
            cx,
            Y0 + 37.4,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )

    # Full engineering comments on Cmts.User below board outline
    comment_lines = [
        "RWC-H1A BASE BOARD A | 60.0 x 56.0 mm | 4L 1.6 mm (2 oz Cu advisory)",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "CAD ref: base_a.py L359/525 | H1-H4 M3 NPTH (NC) Phi 3.20 mm @ 52.0 x 48.0 mm (4.0 mm inset, A12)",
        "IMU U4 LSM6DSLTR (0x6A): align +X RIGHT / +Y FWD (+Z UP) per RWC-H1A-CONVENTIONS-001; J5=W54(5V 7P)",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                cx,
                Y1 + 4.5 + i * 2.8,
                "Cmts.User",
                size=0.92,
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
        default=board_dir / "base-board-a.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_base_board_a()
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
