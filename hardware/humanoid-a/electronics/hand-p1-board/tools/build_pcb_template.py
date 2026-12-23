#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB template for RWC-H1A Hand P1 Board.

CAD reference: hands_a.py G["pcb"] = ((-34.0, -24.0, 8.0), (-32.4, 12.0, 38.0)) -> 36.0 x 30.0 x 1.6 mm.
  - Envelope: 36.0 x 30.0 mm, 4-layer 1.6 mm (slides into 1.6 mm top/bottom printed card-rails in 04-001)
  - Mounting holes (PROVISIONAL): H1, H2 (2x M2_TBD, Phi 2.20 mm NPTH, isolated NC per schematic,
    provisional 20.0 mm vertical pitch @ x=3.5 mm from left edge, clear of 1.6 mm card-rails;
    hand-p1-board/设计说明.md notes screw pitch & hardware.csv fastener row pending CAD freeze)
  - Keepouts: J1A/J1B (W40 wrist), J2 (W41 S6 servo), J3 (W42 2 kg loadcell),
    U4 NAU7802SGI quiet analog zone (0x2A, gain 128).

STATUS: UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION (PROVISIONAL HOLES).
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
PAGE_H = 56.0
X0 = 34.0
Y0 = 5.0
W = 36.0
H = 30.0
X1 = X0 + W
Y1 = Y0 + H

# Provisional H1/H2 (2x M2_TBD NPTH NC, 20.0 mm pitch, clear of 1.6 mm top/bottom card-rail slots)
MOUNT_HOLES = [
    ("H1", X0 + 3.5, Y0 + 5.0, -3.6, 0.0),
    ("H2", X0 + 3.5, Y1 - 5.0, -3.6, 0.0),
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
        '\t(generator "rwc_hand_p1_pcb_template")\n'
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
    stroke_type: str = "solid",
) -> str:
    return (
        "\t(gr_line\n"
        f"\t\t(start {_f(x0)} {_f(y0)})\n"
        f"\t\t(end {_f(x1)} {_f(y1)})\n"
        f"\t\t(stroke (width {_f(width)}) (type {stroke_type}))\n"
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
        "\t\t\t(effects (font (size 0.72 0.72) (thickness 0.11)))\n"
        "\t\t)\n"
        '\t\t(property "Value" "M2_TBD_NC"\n'
        "\t\t\t(at 0 3.0 0)\n"
        '\t\t\t(layer "F.Fab")\n'
        "\t\t\t(hide yes)\n"
        f'\t\t\t(uuid "{_uid(key + ":val")}")\n'
        "\t\t\t(effects (font (size 0.60 0.60) (thickness 0.10)))\n"
        "\t\t)\n"
        "\t\t(attr exclude_from_pos_files exclude_from_bom)\n"
        '\t\t(fp_circle (center 0 0) (end 2.2 0) (stroke (width 0.10) (type solid)) (fill none) (layer "F.Fab") '
        f'(uuid "{_uid(key + ":fab")}"))\n'
        '\t\t(fp_circle (center 0 0) (end 2.5 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") '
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
    margin: float = 0.30,
    angle: float = 0.0,
    text_size: float = 0.48,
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


def build_hand_p1_board() -> str:
    b = "hand-p1-board"
    parts = [_header()]

    # Closed 4-edge board outline: 36.0 x 30.0 mm (hands_a.py G["pcb"])
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # Top/bottom 1.6 mm card-rail engagement zone markers from hands_a.py:200
    parts.append(_gr_line(f"{b}:rail_top", X0, Y0 + 1.6, X1, Y0 + 1.6, "Dwgs.User", width=0.08, stroke_type="dash"))
    parts.append(_gr_line(f"{b}:rail_bot", X0, Y1 - 1.6, X1, Y1 - 1.6, "Dwgs.User", width=0.08, stroke_type="dash"))

    # Provisional H1, H2 (2x M2 NPTH NC)
    for ref, hx, hy, rdx, rdy in MOUNT_HOLES:
        parts.append(_npth_m2_fp(f"{b}:{ref}", ref, hx, hy, rdx, rdy))

    # Top edge (clear of 1.6 mm rail): J1A Mini-Fit Jr. 6P (W40), J2 PH2.0-3P (W41 S6 servo)
    parts.append(
        _keepout_box(
            f"{b}:J1A",
            "J1A MF6P\nW40 PWR",
            X0 + 7.5,
            Y0 + 2.0,
            X0 + 21.3,
            Y0 + 11.6,
            text_size=0.52,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J2",
            "J2 PH3P\nW41 S6",
            X0 + 24.0,
            Y0 + 2.2,
            X0 + 31.9,
            Y0 + 7.0,
            text_size=0.46,
        )
    )

    # Quiet analog zone for U4 NAU7802SGI (SOIC-16 9.9x3.9 mm, 0x2A, gain 128) right above J3
    parts.append(
        _keepout_box(
            f"{b}:U4_ANALOG",
            "U4 NAU7802 QUIET ANALOG",
            X0 + 22.8,
            Y0 + 17.8,
            X0 + 34.4,
            Y0 + 22.4,
            margin=0.35,
            text_size=0.42,
        )
    )

    # Bottom edge (clear of 1.6 mm rail): J1B GH1.25-8P (W40 sig), J3 GH1.25-4P (W42 2kg loadcell)
    parts.append(
        _keepout_box(
            f"{b}:J1B",
            "J1B GH8P\nW40 SIG",
            X0 + 7.2,
            Y1 - 6.5,
            X0 + 20.5,
            Y1 - 2.0,
            text_size=0.48,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J3",
            "J3 GH4P\nW42 LC",
            X0 + 24.0,
            Y1 - 6.5,
            X0 + 32.3,
            Y1 - 2.0,
            text_size=0.48,
        )
    )

    # Prominent F.SilkS warning cleanly centered in open mid-band (>= 0.80 mm -> 0 DRC warnings)
    cx = (X0 + X1) / 2.0
    parts.append(
        _gr_text(
            f"{b}:silk_warn1",
            "UNROUTED MECHANICAL TEMPLATE",
            cx,
            Y0 + 13.8,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn2",
            "NOT FOR FABRICATION (PROV)",
            cx,
            Y0 + 16.0,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )

    # Full engineering comments on Cmts.User below board outline
    comment_lines = [
        "RWC-H1A HAND P1 BOARD (x2 L/R) | 36.0 x 30.0 mm | 4L 1.6 mm",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "PROVISIONAL HOLES: envelope from hands_a.py G['pcb'] (1.6 mm top/bot card-rails); H1/H2 M2 pitch pending CAD freeze",
        "Quiet analog: keep U4 NAU7802SGI (0x2A, gain 128) & J3 W42 (2 kg loadcell) isolated from S6/12V switching",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                cx,
                Y1 + 4.5 + i * 2.6,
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
        default=board_dir / "hand-p1-board.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_hand_p1_board()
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
