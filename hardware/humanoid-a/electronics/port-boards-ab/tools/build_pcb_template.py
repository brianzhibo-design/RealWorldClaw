#!/usr/bin/env python3
"""Generate unrouted mechanical starter KiCad 10 PCB templates for RWC-H1A Port Boards A & B.

Generates two physically distinct circular PCB mechanical templates matching
hardware/humanoid-a/electronics/port-boards-ab/ schematics and H1/H1A CAD (h1_base.py):
  - port-board-a.kicad_pcb: Host side (Phi 43.6 mm, 4-layer 1.6 mm, 2 oz ENIG)
  - port-board-b.kicad_pcb: Module side (Phi 41.6 mm, 2-layer 1.0 mm B1 + B2 1.6 mm outline)

STATUS: UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION.
15-pin H-interface XY coordinates and pin numbering remain PROVISIONAL pending CAD/PCB freeze.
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

PAGE_W = 112.0
PAGE_H = 72.0
CX = 56.0
CY = 29.0

# CAD reference geometry from h1_base.py (interface local frame u right, v up; mm)
PCB_A_RADIUS = 21.8  # Phi 43.6 mm
PCB_B_RADIUS = 20.8  # Phi 41.6 mm

STOP_XY = [(-16.0, 6.0), (16.0, 6.0), (-16.0, -6.0), (16.0, -6.0)]  # HA1..HA4 (P05)
GUARD_SCREW_XY = [(-8.0, -6.0), (8.0, -6.0)]  # G1, G2 (P09 M2)
FLOAT_POST_XY = [(0.0, 18.0), (0.0, -18.0)]  # FP1, FP2 (P04/P12)
MAG_XY = [(-11.8, 11.8), (11.8, 11.8), (-11.8, -11.8), (11.8, -11.8)]  # M1..M4 (P02)

# Provisional 15-pin coordinates from h1_base.py (label, u, v, kind)
PINS_15 = [
    ("12V", -2.6, 12.0, "big"),
    ("12V", 2.6, 12.0, "big"),
    ("5V", -7.6, 6.4, "big"),
    ("GND", -2.6, 6.4, "big"),
    ("GND", 2.6, 6.4, "big"),
    ("GND", 7.6, 6.4, "big"),
    ("BUS", -4.5, 1.0, "sig"),
    ("AUX", -1.5, 1.0, "sig"),
    ("ID", 1.5, 1.0, "sig"),
    ("DET", 4.5, 1.0, "short"),
    ("SDA", -1.5, -4.5, "sig"),
    ("SCL", 1.5, -4.5, "sig"),
    ("D+", -1.5, -10.0, "sig"),
    ("D-", 1.5, -10.0, "sig"),
    ("UG", 0.0, -13.0, "sig"),
]

# Rear 6P power solder pads on A-side (h1_base.py PWR_WIRE_XY)
PWR_WIRE_XY = [
    (-5.0, 13.8),
    (5.0, 13.8),
    (-5.1, 9.0),
    (0.0, 9.0),
    (5.1, 9.0),
    (0.0, 13.8),
]


def _uid(key: str) -> str:
    return str(uuid.uuid5(_UUID_NS, key))


def _f(v: float) -> str:
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _layers_block(four_layer: bool) -> str:
    if four_layer:
        cu = (
            '\t\t(0 "F.Cu" signal)\n'
            '\t\t(4 "In1.Cu" power)\n'
            '\t\t(6 "In2.Cu" power)\n'
            '\t\t(2 "B.Cu" signal)\n'
        )
    else:
        cu = '\t\t(0 "F.Cu" signal)\n\t\t(2 "B.Cu" signal)\n'
    return (
        "\t(layers\n"
        + cu
        + '\t\t(9 "F.Adhes" user "F.Adhesive")\n'
        + '\t\t(11 "B.Adhes" user "B.Adhesive")\n'
        + '\t\t(13 "F.Paste" user)\n'
        + '\t\t(15 "B.Paste" user)\n'
        + '\t\t(5 "F.SilkS" user "F.Silkscreen")\n'
        + '\t\t(7 "B.SilkS" user "B.Silkscreen")\n'
        + '\t\t(1 "F.Mask" user)\n'
        + '\t\t(3 "B.Mask" user)\n'
        + '\t\t(17 "Dwgs.User" user "User.Drawings")\n'
        + '\t\t(19 "Cmts.User" user "User.Comments")\n'
        + '\t\t(21 "Eco1.User" user "User.Eco1")\n'
        + '\t\t(23 "Eco2.User" user "User.Eco2")\n'
        + '\t\t(25 "Edge.Cuts" user)\n'
        + '\t\t(27 "Margin" user)\n'
        + '\t\t(31 "F.CrtYd" user "F.Courtyard")\n'
        + '\t\t(29 "B.CrtYd" user "B.Courtyard")\n'
        + '\t\t(35 "F.Fab" user)\n'
        + '\t\t(33 "B.Fab" user)\n'
        + "\t)\n"
    )


def _header(thickness: float, four_layer: bool) -> str:
    return (
        "(kicad_pcb\n"
        "\t(version 20241229)\n"
        '\t(generator "rwc_port_ab_pcb_template")\n'
        '\t(generator_version "1.0")\n'
        "\t(general\n"
        f"\t\t(thickness {_f(thickness)})\n"
        "\t\t(legacy_teardrops no)\n"
        "\t)\n"
        f'\t(paper "User" {_f(PAGE_W)} {_f(PAGE_H)})\n'
        + _layers_block(four_layer)
        + "\t(setup\n"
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


def _gr_circle(
    key: str,
    cx: float,
    cy: float,
    r: float,
    layer: str,
    width: float = 0.1,
    stroke_type: str = "solid",
) -> str:
    return (
        "\t(gr_circle\n"
        f"\t\t(center {_f(cx)} {_f(cy)})\n"
        f"\t\t(end {_f(cx + r)} {_f(cy)})\n"
        f"\t\t(stroke (width {_f(width)}) (type {stroke_type}))\n"
        "\t\t(fill none)\n"
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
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


def _npth_hole_fp(
    key: str,
    fp_name: str,
    ref: str,
    val: str,
    x: float,
    y: float,
    drill_x: float,
    drill_y: float | None = None,
    fab_d: float | None = None,
    crtyd_d: float | None = None,
    ref_dx: float = 0.0,
    ref_dy: float | None = None,
) -> str:
    is_oval = drill_y is not None and abs(drill_y - drill_x) > 1e-6
    dy = drill_y if is_oval else drill_x
    label_y = ref_dy if ref_dy is not None else -((fab_d or max(drill_x, dy)) / 2.0 + 1.0)
    lines = [
        f'\t(footprint "{fp_name}"',
        '\t\t(layer "F.Cu")',
        f'\t\t(uuid "{_uid(key + ":fp")}")',
        f"\t\t(at {_f(x)} {_f(y)})",
        f'\t\t(property "Reference" "{_esc(ref)}"',
        f"\t\t\t(at {_f(ref_dx)} {_f(label_y)} 0)",
        '\t\t\t(layer "F.Fab")',
        f'\t\t\t(uuid "{_uid(key + ":ref")}")',
        "\t\t\t(effects (font (size 0.65 0.65) (thickness 0.10)))",
        "\t\t)",
        f'\t\t(property "Value" "{_esc(val)}"',
        f"\t\t\t(at 0 {_f(-label_y if label_y != 0 else 3.0)} 0)",
        '\t\t\t(layer "F.Fab")',
        "\t\t\t(hide yes)",
        f'\t\t\t(uuid "{_uid(key + ":val")}")',
        "\t\t\t(effects (font (size 0.6 0.6) (thickness 0.10)))",
        "\t\t)",
        "\t\t(attr exclude_from_pos_files exclude_from_bom)",
    ]
    if fab_d:
        lines.append(
            f"\t\t(fp_circle (center 0 0) (end {_f(fab_d / 2.0)} 0) "
            '(stroke (width 0.10) (type solid)) (fill none) (layer "F.Fab") '
            f'(uuid "{_uid(key + ":fab")}"))'
        )
    if crtyd_d:
        lines.append(
            f"\t\t(fp_circle (center 0 0) (end {_f(crtyd_d / 2.0)} 0) "
            '(stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") '
            f'(uuid "{_uid(key + ":crtyd")}"))'
        )
    if is_oval:
        lines.append(
            '\t\t(pad "" np_thru_hole oval (at 0 0) '
            f"(size {_f(drill_x)} {_f(dy)}) (drill oval {_f(drill_x)} {_f(dy)}) "
            '(layers "*.Cu" "*.Mask") '
            f'(uuid "{_uid(key + ":pad")}"))'
        )
    else:
        lines.append(
            '\t\t(pad "" np_thru_hole circle (at 0 0) '
            f"(size {_f(drill_x)} {_f(drill_x)}) (drill {_f(drill_x)}) "
            '(layers "*.Cu" "*.Mask") '
            f'(uuid "{_uid(key + ":pad")}"))'
        )
    lines.append("\t)\n")
    return "\n".join(lines)


def build_port_board_a() -> str:
    b = "port-board-a"
    parts = [_header(thickness=1.6, four_layer=True)]

    # Closed circular board outline: Phi 43.6 mm (R = 21.8 mm)
    parts.append(_gr_circle(f"{b}:edge", CX, CY, PCB_A_RADIUS, "Edge.Cuts", width=0.12))

    # Orientation crosshair and primary-key (+v) / release (+u) direction markers
    parts.append(_gr_line(f"{b}:axis_u", CX - 1.5, CY, CX + 1.5, CY, "Dwgs.User", width=0.08))
    parts.append(_gr_line(f"{b}:axis_v", CX, CY - 1.5, CX, CY + 1.5, "Dwgs.User", width=0.08))
    parts.append(
        _gr_text(
            f"{b}:dir_v",
            "+v PRIMARY KEY",
            CX,
            CY - PCB_A_RADIUS - 2.6,
            "Cmts.User",
            size=0.9,
            thickness=0.14,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:dir_u",
            "+u RELEASE BTN",
            CX + PCB_A_RADIUS + 8.5,
            CY,
            "Cmts.User",
            size=0.9,
            thickness=0.14,
        )
    )

    # HA1-HA4: P05 6.0 mm stop standoffs (isolated NC per schematic; STOP_XY)
    for idx, (u, v) in enumerate(STOP_XY, 1):
        kx, ky = CX + u, CY - v
        parts.append(
            _npth_hole_fp(
                f"{b}:HA{idx}",
                "MountingHole_3.2mm_P05_StopStandoff_NC",
                f"HA{idx}",
                "P05_6mm_NC",
                kx,
                ky,
                drill_x=3.20,
                fab_d=5.60,
                crtyd_d=6.00,
                ref_dy=-3.8 if v > 0 else 3.8,
            )
        )

    # P06 shouldered alignment dowel pin holes: D1 (+15, 0) Phi 3.06, D2 (-15, 0) Phi 2.06
    parts.append(
        _npth_hole_fp(
            f"{b}:D1",
            "DowelHole_3.06mm_P06_Main_NPTH",
            "D1",
            "P06_D3_Main",
            CX + 15.0,
            CY,
            drill_x=3.06,
            fab_d=4.20,
            crtyd_d=4.60,
            ref_dx=-3.6,
            ref_dy=0.0,
        )
    )
    parts.append(
        _npth_hole_fp(
            f"{b}:D2",
            "DowelHole_2.06mm_P06_Sec_NPTH",
            "D2",
            "P06_D2_Sec",
            CX - 15.0,
            CY,
            drill_x=2.06,
            fab_d=3.20,
            crtyd_d=3.60,
            ref_dx=3.0,
            ref_dy=0.0,
        )
    )

    # P09 M2x5 guard self-tapping screw clearance holes (GUARD_SCREW_XY)
    for idx, (u, v) in enumerate(GUARD_SCREW_XY, 1):
        kx, ky = CX + u, CY - v
        parts.append(
            _npth_hole_fp(
                f"{b}:G{idx}",
                "MountingHole_2.2mm_P09_Guard_NPTH",
                f"G{idx}",
                "P09_M2_Guard",
                kx,
                ky,
                drill_x=2.20,
                fab_d=4.00,
                crtyd_d=4.40,
                ref_dx=-3.0 if u < 0 else 3.0,
                ref_dy=-1.8,
            )
        )

    # P04/P12 float guide post clearance holes (FLOAT_POST_XY: Phi 3.60, Phi 7.20 washer zone)
    for idx, (u, v) in enumerate(FLOAT_POST_XY, 1):
        kx, ky = CX + u, CY - v
        parts.append(
            _npth_hole_fp(
                f"{b}:FP{idx}",
                "FloatPostHole_3.6mm_P04_NPTH",
                f"FP{idx}",
                "P04_FloatPost",
                kx,
                ky,
                drill_x=3.60,
                fab_d=7.20,
                crtyd_d=7.40,
                ref_dx=5.2,
                ref_dy=0.0,
            )
        )

    # Provisional PA1 15-pin pogo keepout markers on F.Fab / F.CrtYd (no copper pads)
    for idx, (lbl, u, v, kind) in enumerate(PINS_15, 1):
        kx, ky = CX + u, CY - v
        r_body = 3.18 / 2.0 if kind == "big" else 1.83 / 2.0
        parts.append(_gr_circle(f"{b}:pa1_p{idx}:fab", kx, ky, r_body, "F.Fab", width=0.10))
        if kind == "big":
            parts.append(
                _gr_circle(f"{b}:pa1_p{idx}:drill_ref", kx, ky, 2.31 / 2.0, "F.CrtYd", width=0.05)
            )
        parts.append(
            _gr_text(
                f"{b}:pa1_p{idx}:lbl",
                lbl,
                kx,
                ky,
                "F.Fab",
                size=0.45,
                thickness=0.08,
            )
        )

    # Rear connector / wire-solder keepout zones (JA1 6P power, JA2 GH1.25-10P, SWA1 D2F wires)
    parts.append(_gr_rect(f"{b}:JA1:fab", CX - 6.8, CY - 15.2, CX + 6.8, CY - 7.8, "F.Fab", width=0.10))
    parts.append(_gr_rect(f"{b}:JA1:crtyd", CX - 7.1, CY - 15.5, CX + 7.1, CY - 7.5, "F.CrtYd", width=0.05))
    parts.append(
        _gr_text(f"{b}:JA1:lbl", "JA1 6P PWR (B)", CX, CY - 9.0, "F.Fab", size=0.52, thickness=0.09)
    )
    for idx, (u, v) in enumerate(PWR_WIRE_XY, 1):
        parts.append(_gr_circle(f"{b}:ja1_w{idx}", CX + u, CY - v, 1.3, "B.Fab", width=0.08))

    parts.append(_gr_rect(f"{b}:JA2:fab", CX - 7.9, CY + 8.3, CX + 7.9, CY + 12.6, "F.Fab", width=0.10))
    parts.append(_gr_rect(f"{b}:JA2:crtyd", CX - 8.2, CY + 8.0, CX + 8.2, CY + 12.9, "F.CrtYd", width=0.05))
    parts.append(
        _gr_text(f"{b}:JA2:lbl_l", "JA2 (B)", CX - 5.2, CY + 10.4, "F.Fab", size=0.52, thickness=0.09)
    )
    parts.append(
        _gr_text(f"{b}:JA2:lbl_r", "GH10P", CX + 5.2, CY + 10.4, "F.Fab", size=0.52, thickness=0.09)
    )

    # SWA1 wire-solder zone shifted into upper-left open pocket (clear of D2, 5V, and silkscreen)
    parts.append(_gr_rect(f"{b}:SWA1:fab", CX - 12.4, CY - 4.0, CX - 8.4, CY - 1.6, "F.Fab", width=0.10))
    parts.append(_gr_rect(f"{b}:SWA1:crtyd", CX - 12.7, CY - 4.3, CX - 8.1, CY - 1.3, "F.CrtYd", width=0.05))
    parts.append(
        _gr_text(f"{b}:SWA1:lbl", "SWA1", CX - 10.4, CY - 2.8, "F.Fab", size=0.48, thickness=0.09)
    )

    # Prominent F.SilkS warning cleanly inside central open band (>= 0.80 mm height -> 0 DRC warnings)
    parts.append(
        _gr_text(
            f"{b}:silk_warn1",
            "UNROUTED MECHANICAL TEMPLATE",
            CX,
            CY + 1.0,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn2",
            "NOT FOR FABRICATION (PROV)",
            CX,
            CY + 2.4,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )

    # Full engineering comments on Cmts.User below board outline
    comment_lines = [
        "RWC-H1A PORT BOARD A (HOST SIDE) | Phi 43.6 mm | 4L 1.6 mm 2oz ENIG",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "PROVISIONAL: 15-pin H-interface XY & pin numbering pending CAD/PCB freeze",
        "CAD: h1_base.py pcb_a | HA1-HA4 P05 NC (+/-16,+/-6) | D1(+15,0) D2(-15,0) | G1-G2(+/-8,-6) | FP1-FP2(0,+/-18)",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                CX,
                CY + PCB_A_RADIUS + 4.5 + i * 2.8,
                "Cmts.User",
                size=0.95,
                thickness=0.14,
            )
        )

    parts.append(")\n")
    return "".join(parts)


def build_port_board_b() -> str:
    b = "port-board-b"
    parts = [_header(thickness=1.0, four_layer=False)]

    # Closed circular board outline: Phi 41.6 mm (R = 20.8 mm, B1 1.0 mm signal pad board)
    parts.append(_gr_circle(f"{b}:edge", CX, CY, PCB_B_RADIUS, "Edge.Cuts", width=0.12))

    # B2 power pad board T-shape overlay (h1_base.py:280: [-11..11, 3.4..9.7] U [-8..8, 3.4..15.8])
    b2_poly = [
        (-11.0, 3.4),
        (11.0, 3.4),
        (11.0, 9.7),
        (8.0, 9.7),
        (8.0, 15.8),
        (-8.0, 15.8),
        (-8.0, 9.7),
        (-11.0, 9.7),
    ]
    for idx in range(len(b2_poly)):
        u0, v0 = b2_poly[idx]
        u1, v1 = b2_poly[(idx + 1) % len(b2_poly)]
        parts.append(
            _gr_line(
                f"{b}:b2_poly_{idx}",
                CX - u0,
                CY - v0,
                CX - u1,
                CY - v1,
                "Dwgs.User",
                width=0.12,
                stroke_type="dash",
            )
        )

    parts.append(_gr_line(f"{b}:axis_u", CX - 1.5, CY, CX + 1.5, CY, "Dwgs.User", width=0.08))
    parts.append(_gr_line(f"{b}:axis_v", CX, CY - 1.5, CX, CY + 1.5, "Dwgs.User", width=0.08))
    parts.append(
        _gr_text(
            f"{b}:dir_v",
            "+v PRIMARY KEY (MATING FACE VIEW)",
            CX,
            CY - PCB_B_RADIUS - 2.8,
            "Cmts.User",
            size=0.9,
            thickness=0.14,
        )
    )

    # D1 main dowel Phi 3.16 round hole at u=+15 -> x_b = CX - 15.0 (mating face view)
    parts.append(
        _npth_hole_fp(
            f"{b}:D1",
            "DowelHole_3.16mm_P06_Main_NPTH",
            "D1",
            "P06_D3_Round",
            CX - 15.0,
            CY,
            drill_x=3.16,
            fab_d=3.76,
            crtyd_d=4.20,
            ref_dx=3.4,
            ref_dy=0.0,
        )
    )

    # D2 secondary dowel 3.90 x 2.15 mm oval slot at u=-15 -> x_b = CX + 15.0 (mating face view)
    parts.append(
        _npth_hole_fp(
            f"{b}:D2",
            "DowelSlot_3.90x2.15mm_P06_Sec_NPTH",
            "D2",
            "P06_D2_Slot",
            CX + 15.0,
            CY,
            drill_x=3.90,
            drill_y=2.15,
            fab_d=None,
            crtyd_d=None,
            ref_dx=-3.4,
            ref_dy=0.0,
        )
    )

    # M1-M4: P02 Phi 6x5 N42 magnet holes (Phi 6.20 mm NPTH @ MAG_XY)
    for idx, (u, v) in enumerate(MAG_XY, 1):
        kx, ky = CX - u, CY - v
        # Place M1..M4 labels just inward in Y toward open corner beside JB1/JB2
        parts.append(
            _npth_hole_fp(
                f"{b}:M{idx}",
                "MagnetHole_6.20mm_P02_NPTH",
                f"M{idx}",
                "P02_Mag_6x5",
                kx,
                ky,
                drill_x=6.20,
                fab_d=6.80,
                crtyd_d=7.20,
                ref_dx=0.0,
                ref_dy=-4.3 if v > 0 else 4.3,
            )
        )

    # P05 stop-standoff landing keepout zones on B-side mating face (STOP_XY)
    for idx, (u, v) in enumerate(STOP_XY, 1):
        kx, ky = CX - u, CY - v
        parts.append(_gr_circle(f"{b}:stop_land_{idx}:fab", kx, ky, 2.80, "F.Fab", width=0.10))
        parts.append(_gr_circle(f"{b}:stop_land_{idx}:crtyd", kx, ky, 3.10, "F.CrtYd", width=0.05))
        parts.append(
            _gr_text(
                f"{b}:stop_land_{idx}:lbl",
                f"S{idx}",
                kx,
                ky,
                "F.Fab",
                size=0.55,
                thickness=0.09,
            )
        )

    # Provisional PB1 15-pin ENIG target pad keepout markers (mirrored in X to mate with A-side)
    for idx, (lbl, u, v, kind) in enumerate(PINS_15, 1):
        kx, ky = CX - u, CY - v
        pad_d = 2.80 if kind == "big" else (1.60 if kind == "short" else 1.80)
        parts.append(_gr_circle(f"{b}:pb1_p{idx}:fab", kx, ky, pad_d / 2.0, "F.Fab", width=0.10))
        if kind == "big":
            parts.append(
                _gr_circle(f"{b}:pb1_p{idx}:well", kx, ky, 3.60 / 2.0, "F.CrtYd", width=0.05)
            )
        parts.append(
            _gr_text(
                f"{b}:pb1_p{idx}:lbl",
                lbl,
                kx,
                ky,
                "F.Fab",
                size=0.45,
                thickness=0.08,
            )
        )

    # Rear JB1 (6P power on B2) and JB2 (8P signal on B1) wire-solder keepout zones
    parts.append(_gr_rect(f"{b}:JB1:fab", CX - 6.8, CY - 15.2, CX + 6.8, CY - 7.8, "F.Fab", width=0.10))
    parts.append(_gr_rect(f"{b}:JB1:crtyd", CX - 7.1, CY - 15.5, CX + 7.1, CY - 7.5, "F.CrtYd", width=0.05))
    parts.append(
        _gr_text(f"{b}:JB1:lbl", "JB1 6P PWR (B2)", CX, CY - 14.3, "F.Fab", size=0.52, thickness=0.09)
    )

    parts.append(_gr_rect(f"{b}:JB2:fab", CX - 6.8, CY + 8.0, CX + 6.8, CY + 13.8, "F.Fab", width=0.10))
    parts.append(_gr_rect(f"{b}:JB2:crtyd", CX - 7.1, CY + 7.7, CX + 7.1, CY + 14.1, "F.CrtYd", width=0.05))
    parts.append(
        _gr_text(f"{b}:JB2:lbl_l", "JB2 (B1)", CX - 4.4, CY + 10.9, "F.Fab", size=0.52, thickness=0.09)
    )
    parts.append(
        _gr_text(f"{b}:JB2:lbl_r", "8P SIG", CX + 4.4, CY + 10.9, "F.Fab", size=0.52, thickness=0.09)
    )

    # Prominent F.SilkS warning cleanly inside central open band (>= 0.80 mm height -> 0 DRC warnings)
    parts.append(
        _gr_text(
            f"{b}:silk_warn1",
            "UNROUTED MECHANICAL TEMPLATE",
            CX,
            CY + 1.0,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:silk_warn2",
            "NOT FOR FABRICATION (PROV)",
            CX,
            CY + 2.4,
            "F.SilkS",
            size=0.80,
            thickness=0.15,
        )
    )

    # Full engineering comments on Cmts.User below board outline
    comment_lines = [
        "RWC-H1A PORT BOARD B (MODULE PAD STACK: B1 1.0mm 2L + B2 1.6mm 2oz) | Phi 41.6 mm",
        "UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION",
        "PROVISIONAL: 15-pin H-interface XY & pin numbering pending CAD/PCB freeze",
        "MATING FACE VIEW (mirrored X vs A: x=cx-u) | D1(-15,0) Phi3.16 | D2(+15,0) 3.90x2.15 slot | M1-M4 Phi6.20",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                CX,
                CY + PCB_B_RADIUS + 4.5 + i * 2.8,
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
        "--out-dir",
        type=Path,
        default=board_dir,
        help="Output directory for port-board-a.kicad_pcb and port-board-b.kicad_pcb",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output files match deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    outputs = {
        args.out_dir / "port-board-a.kicad_pcb": build_port_board_a(),
        args.out_dir / "port-board-b.kicad_pcb": build_port_board_b(),
    }

    if args.check:
        ok = True
        for path, expected in outputs.items():
            if not path.exists() or path.read_text(encoding="utf-8") != expected:
                print(f"MISMATCH: {path}", file=sys.stderr)
                ok = False
        return 0 if ok else 1

    os.makedirs(args.out_dir, exist_ok=True)
    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8", newline="\n")
        print(f"Wrote {path} ({len(content)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
