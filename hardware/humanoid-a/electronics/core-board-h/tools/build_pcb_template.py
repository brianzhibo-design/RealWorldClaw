#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB template for RWC-H1A Core Board H.

CAD reference: h1_torso.py core_board() / CORE_HOLES & hardware.csv F15/F15s.
  - Envelope: 100.0 x 90.0 mm, 4-layer 1.6 mm (>= 2 oz power copper target)
  - Mounting holes: H1-H4 (4x M3, Phi 3.20 mm PTH, 92.0 x 82.0 mm pitch, 4.0 mm inset)
  - Edge connector keepouts: J1/J6 XT30, F1 30A blade fuse, J2/J3/J4/J7/J8 GH1.25,
    J5 USB-C, J10A/B-J13A/B 4-port Mini-Fit Jr. 6P + GH1.25-10P, U1 ESP32-S3 antenna keepout.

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

PAGE_W = 120.0
PAGE_H = 116.0
X0 = 10.0
Y0 = 6.0
W = 100.0
H = 90.0
X1 = X0 + W
Y1 = Y0 + H

# CAD CORE_HOLES: 92.0 x 82.0 mm pitch, 4.0 mm inset from all 4 board edges
MOUNT_HOLES = [
    ("H1", X0 + 4.0, Y0 + 4.0, 5.2, 0.0),
    ("H2", X1 - 4.0, Y0 + 4.0, -5.2, 0.0),
    ("H3", X0 + 4.0, Y1 - 4.0, 5.2, 0.0),
    ("H4", X1 - 4.0, Y1 - 4.0, -5.2, 0.0),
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
        '\t(generator "rwc_core_h_pcb_template")\n'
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
    size: float = 0.85,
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
        "\t\t\t(effects (font (size 0.85 0.85) (thickness 0.14)))\n"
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
    text_size: float = 0.7,
) -> str:
    out = _gr_rect(key + ":fab", x0, y0, x1, y1, "F.Fab", width=0.12)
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
        thickness=0.11,
        angle=angle,
    )
    return out


def build_core_board_h() -> str:
    b = "core-board-h"
    parts = [_header()]

    # Closed 4-edge board outline: 100.0 x 90.0 mm
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # H1-H4: 4x M3 PTH mounting holes (92.0 x 82.0 mm pitch, F15s M3x25 standoffs)
    for ref, hx, hy, rdx, rdy in MOUNT_HOLES:
        parts.append(_pth_m3_hole_fp(f"{b}:{ref}", ref, hx, hy, rdx, rdy))

    # Top edge: U1 ESP32-S3-WROOM-1 (unified courtyard + internal antenna keepout divider)
    parts.append(_gr_rect(f"{b}:U1:fab", X0 + 13.0, Y0 + 0.5, X0 + 31.0, Y0 + 26.0, "F.Fab", width=0.12))
    parts.append(_gr_rect(f"{b}:U1:crtyd", X0 + 12.6, Y0 + 0.2, X0 + 31.4, Y0 + 26.4, "F.CrtYd", width=0.05))
    parts.append(
        _gr_line(f"{b}:U1:ant_div", X0 + 13.0, Y0 + 7.5, X0 + 31.0, Y0 + 7.5, "F.Fab", width=0.10, stroke_type="dash")
    )
    parts.append(
        _gr_text(
            f"{b}:U1_ant:lbl",
            "U1 ANT KEEPOUT\n(NO COPPER)",
            X0 + 22.0,
            Y0 + 4.0,
            "F.Fab",
            size=0.65,
            thickness=0.11,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:U1_mod:lbl",
            "U1 ESP32-S3\nWROOM-1",
            X0 + 22.0,
            Y0 + 16.8,
            "F.Fab",
            size=0.75,
            thickness=0.12,
        )
    )

    parts.append(
        _keepout_box(
            f"{b}:J5",
            "J5 USB-C\nW08b",
            X0 + 36.0,
            Y0 + 0.6,
            X0 + 45.0,
            Y0 + 8.1,
            margin=0.4,
            text_size=0.65,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J4",
            "J4 GH4P\nW08",
            X0 + 49.0,
            Y0 + 1.0,
            X0 + 57.3,
            Y0 + 5.5,
            margin=0.4,
            text_size=0.60,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J3",
            "J3 GH3P\nW09",
            X0 + 61.0,
            Y0 + 1.0,
            X0 + 68.0,
            Y0 + 5.5,
            margin=0.4,
            text_size=0.60,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:SW1_3",
            "SW1-SW3\nEN/BOOT/USR",
            X0 + 71.5,
            Y0 + 1.5,
            X0 + 87.5,
            Y0 + 6.5,
            margin=0.4,
            text_size=0.60,
        )
    )

    # Left edge: Port 0 (Neck J10A/B) and Port 1 (R-Shoulder J12A/B)
    parts.append(
        _keepout_box(
            f"{b}:J10A",
            "J10A MF6P\nP0 NECK",
            X0 + 1.0,
            Y0 + 12.0,
            X0 + 10.6,
            Y0 + 25.8,
            margin=0.4,
            text_size=0.65,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J10B",
            "J10B GH10P",
            X0 + 1.0,
            Y0 + 28.0,
            X0 + 5.5,
            Y0 + 43.8,
            margin=0.4,
            angle=90.0,
            text_size=0.60,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J12A",
            "J12A MF6P\nP1 R-SH",
            X0 + 1.0,
            Y0 + 47.0,
            X0 + 10.6,
            Y0 + 60.8,
            margin=0.4,
            text_size=0.65,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J12B",
            "J12B GH10P",
            X0 + 1.0,
            Y0 + 63.0,
            X0 + 5.5,
            Y0 + 78.8,
            margin=0.4,
            angle=90.0,
            text_size=0.60,
        )
    )

    # Right edge: Port 2 (L-Shoulder J11A/B) and Port 3 (Waist J13A/B)
    parts.append(
        _keepout_box(
            f"{b}:J11A",
            "J11A MF6P\nP2 L-SH",
            X1 - 10.6,
            Y0 + 12.0,
            X1 - 1.0,
            Y0 + 25.8,
            margin=0.4,
            text_size=0.65,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J11B",
            "J11B GH10P",
            X1 - 5.5,
            Y0 + 28.0,
            X1 - 1.0,
            Y0 + 43.8,
            margin=0.4,
            angle=90.0,
            text_size=0.60,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J13A",
            "J13A MF6P\nP3 WAIST",
            X1 - 10.6,
            Y0 + 47.0,
            X1 - 1.0,
            Y0 + 60.8,
            margin=0.4,
            text_size=0.65,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J13B",
            "J13B GH10P",
            X1 - 5.5,
            Y0 + 63.0,
            X1 - 1.0,
            Y0 + 78.8,
            margin=0.4,
            angle=90.0,
            text_size=0.60,
        )
    )

    # Bottom edge: J1 12V XT30, F1 30A blade fuse, J6 5V XT30, J7/J2/J8 GH1.25
    parts.append(
        _keepout_box(
            f"{b}:J1",
            "J1 XT30\n12V IN W05",
            X0 + 12.0,
            Y1 - 6.4,
            X0 + 22.5,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.60,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:F1",
            "F1 30A\nBLADE FUSE",
            X0 + 25.5,
            Y1 - 6.0,
            X0 + 37.5,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.60,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J6",
            "J6 XT30\n5V IN W06b",
            X0 + 40.5,
            Y1 - 6.4,
            X0 + 51.0,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.60,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J7",
            "J7 GH3P\nW07b",
            X0 + 54.0,
            Y1 - 5.5,
            X0 + 61.0,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.58,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J2",
            "J2 GH4P\nW07 I2C",
            X0 + 64.0,
            Y1 - 5.5,
            X0 + 72.3,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.58,
        )
    )
    parts.append(
        _keepout_box(
            f"{b}:J8",
            "J8 GH6P\nW09b UI",
            X0 + 75.5,
            Y1 - 5.5,
            X0 + 86.3,
            Y1 - 1.0,
            margin=0.4,
            text_size=0.58,
        )
    )

    # Interior reference zone for 4x TPS25982 dual-EP eFuse thermal/isolation check
    parts.append(
        _keepout_box(
            f"{b}:EFUSE_ZONE",
            "4x TPS25982 eFUSE ZONE (PAD25=+12V / PAD26=GND ISOLATED)",
            X0 + 20.0,
            Y0 + 64.0,
            X0 + 80.0,
            Y0 + 76.0,
            margin=0.5,
            text_size=0.65,
        )
    )

    # Prominent F.SilkS warning centered cleanly in open central area (>= 0.80 mm -> 0 DRC warnings)
    cx = (X0 + X1) / 2.0
    parts.append(
        _gr_text(
            f"{b}:silk_title",
            "RWC-H1A CORE BOARD H  (100.0 x 90.0 mm, 4L)",
            cx,
            Y0 + 38.0,
            "F.SilkS",
            size=1.0,
            thickness=0.16,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn",
            "UNROUTED MECHANICAL TEMPLATE - NOT FOR FABRICATION",
            cx,
            Y0 + 44.0,
            "F.SilkS",
            size=1.0,
            thickness=0.16,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_mount",
            "MOUNT: 4x M3 PTH @ 92.0 x 82.0 mm (F15s) | KEY J1(12V)/J6(5V)",
            cx,
            Y0 + 50.0,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )

    # Full engineering comments on Cmts.User below board outline
    comment_lines = [
        "RWC-H1A CORE BOARD H | 100.0 x 90.0 mm | 4L 1.6 mm (>= 2 oz power copper)",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "CAD ref: h1_torso.py core_board() / CORE_HOLES | H1-H4 M3 PTH Phi 3.20 mm @ 92.0 x 82.0 mm (4.0 mm inset)",
        "Layout: USB 90 ohm diff, TPS25982 Pad25(+12V)/Pad26(GND) strict separation, J1/J6 anti-misplug color/key",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                cx,
                Y1 + 5.0 + i * 3.0,
                "Cmts.User",
                size=1.0,
                thickness=0.15,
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
        default=board_dir / "core-board-h.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_core_board_h()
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
