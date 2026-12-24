#!/usr/bin/env python3
"""Generate deterministic KiCad 10 PCBs for RWC-H1A Port Boards A & B.

Generates two physically distinct circular PCBs matching
hardware/humanoid-a/electronics/port-boards-ab/ schematics and H1/H1A CAD (h1_base.py):
  - port-board-a.kicad_pcb: Host side (Phi 43.6 mm, 4-layer 1.6 mm, 2 oz ENIG) —
    SPEC-COMPLIANT 4-LAYER 2 OZ ROUTED POC (UNFABRICATED PROTOTYPE — NOT YET BUILT;
    ZERO Gerber/drill/PnP emitted; 15-pin H-interface XY remains PROVISIONAL).
  - port-board-b.kicad_pcb: Module side (Phi 41.6 mm, 2-layer 1.0 mm B1 + B2 1.6 mm outline) —
    UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION (strictly 0 tracks/vias/zones/nets).

Pure Python standard library and 100% deterministic.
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


def _header(
    thickness: float,
    four_layer: bool,
    nets: tuple[tuple[int, str], ...] = ((0, ""),),
    generator: str = "rwc_port_ab_pcb_template",
    gen_ver: str = "1.0",
) -> str:
    net_lines = "".join(f'\t(net {idx} "{_esc(name)}")\n' for idx, name in nets)
    return (
        "(kicad_pcb\n"
        "\t(version 20241229)\n"
        f'\t(generator "{generator}")\n'
        f'\t(generator_version "{gen_ver}")\n'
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
        + net_lines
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


# =============================================================================
# Port Board A (4-Layer 2 oz Routed PoC, Unfabricated) Helpers & Net Registry
# =============================================================================

NETS_A: tuple[tuple[int, str], ...] = (
    (0, ""),
    (1, "A_12V"),
    (2, "A_5V"),
    (3, "A_GND"),
    (4, "/A_Side_Host_Board/A_BUS"),
    (5, "/A_Side_Host_Board/A_ID"),
    (6, "/A_Side_Host_Board/A_DET"),
    (7, "/A_Side_Host_Board/A_SDA"),
    (8, "/A_Side_Host_Board/A_SCL"),
    (9, "/A_Side_Host_Board/A_USB_DP"),
    (10, "/A_Side_Host_Board/A_USB_DN"),
    (11, "/A_Side_Host_Board/A_USB_GND"),
    (12, "/A_Side_Host_Board/A_PREBREAK"),
)
NET_ID_A = {name: idx for idx, name in NETS_A}


def _kx(u: float) -> float:
    return CX + u


def _ky(v: float) -> float:
    return CY - v


def _fp_prop_a(
    key: str,
    prop_name: str,
    value: str,
    x: float,
    y: float,
    layer: str,
    *,
    angle: float = 0.0,
    size: float = 0.50,
    thickness: float = 0.09,
    hide: bool = False,
    mirror: bool = False,
) -> str:
    hide_tok = " (hide yes)" if hide else ""
    just_tok = " (justify mirror)" if mirror else ""
    return (
        f'\t\t(property "{_esc(prop_name)}" "{_esc(value)}"\n'
        f"\t\t\t(at {_f(x)} {_f(y)} {_f(angle)})\n"
        f'\t\t\t(layer "{layer}"){hide_tok}\n'
        f'\t\t\t(uuid "{_uid(key)}")\n'
        f"\t\t\t(effects (font (size {_f(size)} {_f(size)}) (thickness {_f(thickness)})){just_tok})\n"
        "\t\t)\n"
    )


def _fp_rect_a(key: str, x0: float, y0: float, x1: float, y1: float, layer: str, width: float = 0.08) -> str:
    return (
        "\t\t(fp_rect\n"
        f"\t\t\t(start {_f(x0)} {_f(y0)})\n"
        f"\t\t\t(end {_f(x1)} {_f(y1)})\n"
        f"\t\t\t(stroke (width {_f(width)}) (type solid))\n"
        "\t\t\t(fill none)\n"
        f'\t\t\t(layer "{layer}")\n'
        f'\t\t\t(uuid "{_uid(key)}")\n'
        "\t\t)\n"
    )


def _fp_line_a(key: str, x0: float, y0: float, x1: float, y1: float, layer: str, width: float = 0.05) -> str:
    return (
        "\t\t(fp_line\n"
        f"\t\t\t(start {_f(x0)} {_f(y0)})\n"
        f"\t\t\t(end {_f(x1)} {_f(y1)})\n"
        f"\t\t\t(stroke (width {_f(width)}) (type solid))\n"
        f'\t\t\t(layer "{layer}")\n'
        f'\t\t\t(uuid "{_uid(key)}")\n'
        "\t\t)\n"
    )


def _fp_circle_a(key: str, cx: float, cy: float, r: float, layer: str, width: float = 0.08) -> str:
    return (
        "\t\t(fp_circle\n"
        f"\t\t\t(center {_f(cx)} {_f(cy)})\n"
        f"\t\t\t(end {_f(cx + r)} {_f(cy)})\n"
        f"\t\t\t(stroke (width {_f(width)}) (type solid))\n"
        "\t\t\t(fill none)\n"
        f'\t\t\t(layer "{layer}")\n'
        f'\t\t\t(uuid "{_uid(key)}")\n'
        "\t\t)\n"
    )


def _pad_a(
    key: str,
    pad_num: str,
    pad_type: str,
    shape: str,
    px: float,
    py: float,
    sx: float,
    sy: float,
    side: str,
    net_name: str,
    *,
    angle: float = 0.0,
    drill: float | None = None,
    paste: bool = True,
) -> str:
    if pad_type == "thru_hole":
        layers = '"*.Cu" "*.Mask"'
    elif side == "F.Cu":
        layers = '"F.Cu" "F.Paste" "F.Mask"' if paste else '"F.Cu" "F.Mask"'
    else:
        layers = '"B.Cu" "B.Paste" "B.Mask"' if paste else '"B.Cu" "B.Mask"'
    nid = NET_ID_A[net_name]
    net_s = f'\t\t\t(net {nid} "{_esc(net_name)}")\n' if nid != 0 else ""
    drill_s = f"\t\t\t(drill {_f(drill)})\n" if drill is not None else ""
    rr_s = "\t\t\t(roundrect_rratio 0.25)\n" if shape == "roundrect" else ""
    at_s = f"{_f(px)} {_f(py)} {_f(angle)}" if angle else f"{_f(px)} {_f(py)}"
    return (
        f'\t\t(pad "{_esc(pad_num)}" {pad_type} {shape}\n'
        f"\t\t\t(at {at_s})\n"
        f"\t\t\t(size {_f(sx)} {_f(sy)})\n"
        f"{drill_s}"
        f"\t\t\t(layers {layers})\n"
        f"{net_s}"
        f"{rr_s}"
        f'\t\t\t(uuid "{_uid(key)}")\n'
        "\t\t)\n"
    )


def _build_fp_a(
    *,
    fp_id: str,
    ref: str,
    value: str,
    side: str,
    u: float,
    v: float,
    angle: float = 0.0,
    fab_box: tuple[float, float, float, float] | None = None,
    crtyd_box: tuple[float, float, float, float] | None = None,
    fab_circle_r: float | None = None,
    crtyd_circle_r: float | None = None,
    pads: list[tuple[str, str, str, float, float, float, float, str, float | None, bool]],
    dnp: bool = False,
    attr_override: str | None = None,
    extra_graphics: list[str] | None = None,
) -> str:
    is_back = side == "B.Cu"
    fab_layer = "B.Fab" if is_back else "F.Fab"
    crtyd_layer = "B.CrtYd" if is_back else "F.CrtYd"
    silk_layer = "B.SilkS" if is_back else "F.SilkS"
    attr = attr_override if attr_override is not None else ("smd dnp" if dnp else "smd")
    fp_short = fp_id.split(":", 1)[1] if ":" in fp_id else fp_id
    out = [
        f'\t(footprint "{_esc(fp_short)}"\n',
        f'\t\t(layer "{side}")\n',
        f'\t\t(uuid "{_uid(f"pba:fp:{ref}")}")\n',
        f"\t\t(at {_f(_kx(u))} {_f(_ky(v))} {_f(angle)})\n",
        _fp_prop_a(f"pba:fp:{ref}:ref", "Reference", ref, 0.0, 0.0, fab_layer, angle=angle, size=0.50, thickness=0.09, mirror=is_back),
        _fp_prop_a(f"pba:fp:{ref}:val", "Value", value, 0.0, 0.80, fab_layer, angle=angle, size=0.40, thickness=0.07, hide=True, mirror=is_back),
        _fp_prop_a(f"pba:fp:{ref}:fp", "Footprint", fp_id, 0.0, 0.0, fab_layer, angle=angle, size=0.35, thickness=0.06, hide=True, mirror=is_back),
        _fp_prop_a(f"pba:fp:{ref}:ds", "Datasheet", "", 0.0, 0.0, silk_layer, hide=True, mirror=is_back),
        f"\t\t(attr {attr})\n",
        "\t\t(embedded_fonts no)\n",
    ]
    if fab_box is not None:
        out.append(_fp_rect_a(f"pba:fp:{ref}:fab", *fab_box, fab_layer, width=0.08))
    if fab_circle_r is not None:
        out.append(_fp_circle_a(f"pba:fp:{ref}:fab_c", 0.0, 0.0, fab_circle_r, fab_layer, width=0.08))
    if crtyd_box is not None:
        out.append(_fp_rect_a(f"pba:fp:{ref}:crtyd", *crtyd_box, crtyd_layer, width=0.05))
    if crtyd_circle_r is not None:
        out.append(_fp_circle_a(f"pba:fp:{ref}:crtyd_c", 0.0, 0.0, crtyd_circle_r, crtyd_layer, width=0.05))
    if extra_graphics:
        out.extend(extra_graphics)
    for idx, (pnum, ptype, shape, px, py, sx, sy, net_name, drill, paste) in enumerate(pads):
        out.append(
            _pad_a(
                f"pba:fp:{ref}:pad_{idx}_{pnum}",
                pnum,
                ptype,
                shape,
                px,
                py,
                sx,
                sy,
                side,
                net_name,
                angle=angle,
                drill=drill,
                paste=paste,
            )
        )
    out.append("\t)\n")
    return "".join(out)


def _seg_a(key: str, net_name: str, layer: str, u0: float, v0: float, u1: float, v1: float, width: float = 0.25) -> str:
    return (
        "\t(segment\n"
        f"\t\t(start {_f(_kx(u0))} {_f(_ky(v0))})\n"
        f"\t\t(end {_f(_kx(u1))} {_f(_ky(v1))})\n"
        f"\t\t(width {_f(width)})\n"
        f'\t\t(layer "{layer}")\n'
        f"\t\t(net {NET_ID_A[net_name]})\n"
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
    )


def _poly_a(prefix: str, net_name: str, layer: str, pts: list[tuple[float, float]], width: float = 0.25) -> list[str]:
    return [
        _seg_a(f"{prefix}:{idx}", net_name, layer, a[0], a[1], b[0], b[1], width=width)
        for idx, (a, b) in enumerate(zip(pts, pts[1:]))
    ]


def _via_a(key: str, net_name: str, u: float, v: float, size: float = 0.60, drill: float = 0.30) -> str:
    return (
        "\t(via\n"
        f"\t\t(at {_f(_kx(u))} {_f(_ky(v))})\n"
        f"\t\t(size {_f(size)})\n"
        f"\t\t(drill {_f(drill)})\n"
        '\t\t(layers "F.Cu" "B.Cu")\n'
        f"\t\t(net {NET_ID_A[net_name]})\n"
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
    )


def build_port_board_a() -> str:
    b = "port-board-a"
    parts = [
        _header(
            thickness=1.6,
            four_layer=True,
            nets=NETS_A,
            generator="rwc_port_a_pcb_poc_4l",
            gen_ver="2.0",
        )
    ]

    # 1. Closed circular board outline: Phi 43.6 mm (R = 21.8 mm)
    parts.append(_gr_circle(f"{b}:edge", CX, CY, PCB_A_RADIUS, "Edge.Cuts", width=0.12))

    # Orientation crosshair & direction markers
    parts.append(_gr_line(f"{b}:axis_u", CX - 1.5, CY, CX + 1.5, CY, "Dwgs.User", width=0.08))
    parts.append(_gr_line(f"{b}:axis_v", CX, CY - 1.5, CX, CY + 1.5, "Dwgs.User", width=0.08))
    parts.append(_gr_text(f"{b}:dir_v", "+v PRIMARY KEY", CX, CY - PCB_A_RADIUS - 2.6, "Cmts.User", size=0.9, thickness=0.14))
    parts.append(_gr_text(f"{b}:dir_u", "+u RELEASE BTN", CX + PCB_A_RADIUS + 8.5, CY, "Cmts.User", size=0.9, thickness=0.14))

    # 2. All 10 Mechanical NPTH Holes (exact h1_base.py / verify_pcb_templates.py HoleSpec coords)
    #    HA1-HA4: P05 6.0 mm stop standoffs (isolated NC in schematic; STOP_XY)
    for idx, (u, v) in enumerate(STOP_XY, 1):
        parts.append(
            _npth_hole_fp(
                f"{b}:HA{idx}",
                "MountingHole_3.2mm_M3_Pad",
                f"HA{idx}",
                "P05_6mm",
                _kx(u),
                _ky(v),
                drill_x=3.20,
                fab_d=5.60,
                crtyd_d=6.00,
                ref_dy=-3.8 if v > 0 else 3.8,
            )
        )
    parts.append(_npth_hole_fp(f"{b}:D1", "DowelHole_3.06mm_P06_Main_NPTH", "D1", "P06_D3_Main", _kx(15.0), _ky(0.0), drill_x=3.06, fab_d=4.20, crtyd_d=4.60, ref_dx=-3.6, ref_dy=0.0))
    parts.append(_npth_hole_fp(f"{b}:D2", "DowelHole_2.06mm_P06_Sec_NPTH", "D2", "P06_D2_Sec", _kx(-15.0), _ky(0.0), drill_x=2.06, fab_d=3.20, crtyd_d=3.60, ref_dx=3.0, ref_dy=0.0))
    for idx, (u, v) in enumerate(GUARD_SCREW_XY, 1):
        parts.append(_npth_hole_fp(f"{b}:G{idx}", "MountingHole_2.2mm_P09_Guard_NPTH", f"G{idx}", "P09_M2_Guard", _kx(u), _ky(v), drill_x=2.20, fab_d=4.00, crtyd_d=4.40, ref_dx=-3.0 if u < 0 else 3.0, ref_dy=-1.8))
    for idx, (u, v) in enumerate(FLOAT_POST_XY, 1):
        parts.append(_npth_hole_fp(f"{b}:FP{idx}", "FloatPostHole_3.6mm_P04_NPTH", f"FP{idx}", "P04_FloatPost", _kx(u), _ky(v), drill_x=3.60, fab_d=7.20, crtyd_d=7.40, ref_dx=5.2, ref_dy=0.0))

    # 3. FRONT FOOTPRINT (F.Cu): PA1 — 15-pin H-interface (1-6 THT 0853-0 + 7-15 SMT 0907-1/0)
    #    Exact stepped T-polygon F.CrtYd clears G1/G2 (+/-8, -6) and FP1/FP2 (0, +/-18)!
    pa1_crtyd_poly = [
        (-9.4, -13.8), (9.4, -13.8), (9.4, -4.6), (5.6, -4.6),
        (5.6, 14.0), (-5.6, 14.0), (-5.6, -4.6), (-9.4, -4.6),
    ]
    pa1_gfx: list[str] = []
    for idx, (a, c_pt) in enumerate(zip(pa1_crtyd_poly, pa1_crtyd_poly[1:] + [pa1_crtyd_poly[0]])):
        pa1_gfx.append(_fp_line_a(f"pba:pa1:crtyd_{idx}", a[0], a[1], c_pt[0], c_pt[1], "F.CrtYd", width=0.05))
    for idx, (lbl, u, v, kind) in enumerate(PINS_15, 1):
        r_body = 3.18 / 2.0 if kind == "big" else 1.83 / 2.0
        pa1_gfx.append(_fp_circle_a(f"pba:pa1:fab_{idx}", u, -v, r_body, "F.Fab", width=0.10))
        parts.append(_gr_text(f"{b}:pa1_p{idx}:lbl", lbl, _kx(u), _ky(v), "F.Fab", size=0.45, thickness=0.08))

    pa1_net_map = [
        "A_12V", "A_12V", "A_5V", "A_GND", "A_GND", "A_GND",
        "/A_Side_Host_Board/A_BUS", "", "/A_Side_Host_Board/A_ID", "/A_Side_Host_Board/A_DET",
        "/A_Side_Host_Board/A_SDA", "/A_Side_Host_Board/A_SCL",
        "/A_Side_Host_Board/A_USB_DP", "/A_Side_Host_Board/A_USB_DN", "/A_Side_Host_Board/A_USB_GND",
    ]
    pa1_pads: list[tuple[str, str, str, float, float, float, float, str, float | None, bool]] = []
    for idx, ((_, u, v, kind), net_n) in enumerate(zip(PINS_15, pa1_net_map), 1):
        if kind == "big":
            pa1_pads.append((str(idx), "thru_hole", "circle", u, -v, 3.10, 3.10, net_n, 2.31, False))
        else:
            pa1_pads.append((str(idx), "smd", "circle", u, -v, 1.70, 1.70, net_n, None, True))

    parts.append(
        _build_fp_a(
            fp_id="RWC_Port_AB:H_Pogo_15P_A_Provisional",
            ref="PA1",
            value="H_POGO_15P",
            side="F.Cu",
            u=0.0,
            v=0.0,
            pads=pa1_pads,
            attr_override="through_hole",
            extra_graphics=pa1_gfx,
        )
    )

    # 4. BACK FOOTPRINTS (B.Cu): All 15 rear schematic components (0 overlaps, clear of all 10 holes & 6 THT pins!)

    # JA1: 6-pad rear power wire-solder bank (H_RearPad_6P_PWR) centered at (0.0, 0.0) inside Phi 14 exit hole
    #      Top row (v=+1.8): 1=A_12V (+3.6), 2=A_12V (0.0), 3=A_5V (-3.6)
    #      Bot row (v=-1.8): 4=A_GND (+3.6), 5=A_GND (0.0), 6=A_GND (-3.6)
    parts.append(
        _build_fp_a(
            fp_id="RWC_Port_AB:H_RearPad_6P_PWR",
            ref="JA1",
            value="PAD_6P_W11",
            side="B.Cu",
            u=0.0,
            v=0.0,
            fab_box=(-5.5, -4.0, 5.5, 4.0),
            crtyd_box=(-6.0, -4.5, 6.0, 4.5),
            pads=[
                ("1", "smd", "circle", 3.6, -1.8, 2.6, 2.6, "A_12V", None, False),
                ("2", "smd", "circle", 0.0, -1.8, 2.6, 2.6, "A_12V", None, False),
                ("3", "smd", "circle", -3.6, -1.8, 2.6, 2.6, "A_5V", None, False),
                ("4", "smd", "circle", 3.6, 1.8, 2.6, 2.6, "A_GND", None, False),
                ("5", "smd", "circle", 0.0, 1.8, 2.6, 2.6, "A_GND", None, False),
                ("6", "smd", "circle", -3.6, 1.8, 2.6, 2.6, "A_GND", None, False),
            ],
        )
    )

    # JA2: JST GH1.25-10P Vertical (B.Cu @ (0.0, -11.4), pins 1..10 along top row v=-9.45, MP at v=-12.80)
    #      Mirrored X for B.Cu physical hand: 10 (PREBREAK) @ -5.625 ... 1 (USB_DP) @ +5.625
    parts.append(
        _build_fp_a(
            fp_id="Connector_JST:JST_GH_BM10B-GHS-TBT_1x10-1MP_P1.25mm_Vertical",
            ref="JA2",
            value="GH1.25-10P_W11",
            side="B.Cu",
            u=0.0,
            v=-11.4,
            fab_box=(-7.875, -2.125, 7.875, 2.125),
            crtyd_box=(-8.25, -2.60, 8.25, 2.60),
            pads=[
                ("1", "smd", "roundrect", 5.625, -1.95, 0.60, 1.70, "/A_Side_Host_Board/A_USB_DP", None, True),
                ("2", "smd", "roundrect", 4.375, -1.95, 0.60, 1.70, "/A_Side_Host_Board/A_USB_DN", None, True),
                ("3", "smd", "roundrect", 3.125, -1.95, 0.60, 1.70, "/A_Side_Host_Board/A_USB_GND", None, True),
                ("4", "smd", "roundrect", 1.875, -1.95, 0.60, 1.70, "/A_Side_Host_Board/A_BUS", None, True),
                ("5", "smd", "roundrect", 0.625, -1.95, 0.60, 1.70, "/A_Side_Host_Board/A_ID", None, True),
                ("6", "smd", "roundrect", -0.625, -1.95, 0.60, 1.70, "/A_Side_Host_Board/A_DET", None, True),
                ("7", "smd", "roundrect", -1.875, -1.95, 0.60, 1.70, "/A_Side_Host_Board/A_SDA", None, True),
                ("8", "smd", "roundrect", -3.125, -1.95, 0.60, 1.70, "/A_Side_Host_Board/A_SCL", None, True),
                ("9", "smd", "roundrect", -4.375, -1.95, 0.60, 1.70, "", None, True),
                ("10", "smd", "roundrect", -5.625, -1.95, 0.60, 1.70, "/A_Side_Host_Board/A_PREBREAK", None, True),
                ("MP", "smd", "roundrect", -7.475, 1.40, 1.00, 2.80, "A_GND", None, True),
                ("MP", "smd", "roundrect", 7.475, 1.40, 1.00, 2.80, "A_GND", None, True),
            ],
        )
    )

    # SWA1: Omron D2F-01F pre-break microswitch wire-solder pads on B.Cu @ (-10.2, +1.8) per bom.md:124
    #       1=COM (A_PREBREAK @ -8.9, +1.8), 2=NO (NC @ -10.2, +1.8), 3=NC (A_GND @ -11.5, +1.8)
    parts.append(
        _build_fp_a(
            fp_id="RWC_Port_AB:SW_Micro_Omron_D2F-01F_THT",
            ref="SWA1",
            value="D2F-01F",
            side="B.Cu",
            u=-10.2,
            v=1.8,
            fab_box=(-2.0, -1.1, 2.0, 1.1),
            crtyd_box=(-2.2, -1.3, 2.2, 1.3),
            pads=[
                ("1", "smd", "roundrect", 1.30, 0.0, 0.90, 1.50, "/A_Side_Host_Board/A_PREBREAK", None, False),
                ("2", "smd", "roundrect", 0.00, 0.0, 0.90, 1.50, "", None, False),
                ("3", "smd", "roundrect", -1.30, 0.0, 0.90, 1.50, "A_GND", None, False),
            ],
        )
    )

    # DA1: SMF15A (A_12V TVS, SOD-123F) @ (+8.8, +12.2) -> 1=A_12V (+7.35, +12.2), 2=A_GND (+10.25, +12.2)
    parts.append(
        _build_fp_a(
            fp_id="Diode_SMD:D_SOD-123F",
            ref="DA1",
            value="SMF15A",
            side="B.Cu",
            u=8.8,
            v=12.2,
            fab_box=(-1.40, -0.90, 1.40, 0.90),
            crtyd_box=(-2.05, -1.05, 2.05, 1.05),
            pads=[
                ("1", "smd", "roundrect", -1.45, 0.0, 0.90, 1.20, "A_12V", None, True),
                ("2", "smd", "roundrect", 1.45, 0.0, 0.90, 1.20, "A_GND", None, True),
            ],
        )
    )

    # DA2: SMF5.0A (A_5V TVS, SOD-123F) @ (-8.8, +12.2) -> 1=A_5V (-7.35, +12.2), 2=A_GND (-10.25, +12.2)
    parts.append(
        _build_fp_a(
            fp_id="Diode_SMD:D_SOD-123F",
            ref="DA2",
            value="SMF5.0A",
            side="B.Cu",
            u=-8.8,
            v=12.2,
            fab_box=(-1.40, -0.90, 1.40, 0.90),
            crtyd_box=(-2.05, -1.05, 2.05, 1.05),
            pads=[
                ("1", "smd", "roundrect", 1.45, 0.0, 0.90, 1.20, "A_5V", None, True),
                ("2", "smd", "roundrect", -1.45, 0.0, 0.90, 1.20, "A_GND", None, True),
            ],
        )
    )

    # UA1: TPD4E05U06DQAR (USON-10) @ (0.0, -5.8), B.Cu mirrored:
    #      Bot row (v=-6.25): 1=USB_DP(+1.0), 2=USB_DN(+0.5), 3=A_GND(0), 4=SDA(-0.5), 5=SCL(-1.0)
    #      Top row (v=-5.35): 10=NC(+1.0), 9=NC(+0.5), 8=A_GND(0), 7=NC(-0.5), 6=NC(-1.0)
    parts.append(
        _build_fp_a(
            fp_id="Package_SON:USON-10_2.5x1.0mm_P0.5mm",
            ref="UA1",
            value="TPD4E05U06DQAR",
            side="B.Cu",
            u=0.0,
            v=-5.8,
            fab_box=(-1.25, -0.50, 1.25, 0.50),
            crtyd_box=(-1.50, -0.90, 1.50, 0.90),
            pads=[
                ("1", "smd", "roundrect", 1.00, 0.45, 0.25, 0.50, "/A_Side_Host_Board/A_USB_DP", None, True),
                ("2", "smd", "roundrect", 0.50, 0.45, 0.25, 0.50, "/A_Side_Host_Board/A_USB_DN", None, True),
                ("3", "smd", "roundrect", 0.00, 0.45, 0.25, 0.50, "A_GND", None, True),
                ("4", "smd", "roundrect", -0.50, 0.45, 0.25, 0.50, "/A_Side_Host_Board/A_SDA", None, True),
                ("5", "smd", "roundrect", -1.00, 0.45, 0.25, 0.50, "/A_Side_Host_Board/A_SCL", None, True),
                ("6", "smd", "roundrect", -1.00, -0.45, 0.25, 0.50, "", None, True),
                ("7", "smd", "roundrect", -0.50, -0.45, 0.25, 0.50, "", None, True),
                ("8", "smd", "roundrect", 0.00, -0.45, 0.25, 0.50, "A_GND", None, True),
                ("9", "smd", "roundrect", 0.50, -0.45, 0.25, 0.50, "", None, True),
                ("10", "smd", "roundrect", 1.00, -0.45, 0.25, 0.50, "", None, True),
            ],
        )
    )

    # DA3-DA6: ESD5Z6.0T1G (SOD-523) signal ESD diodes
    for ref, net_n, du, dv, k_dx in (
        ("DA3", "/A_Side_Host_Board/A_BUS", -4.0, -5.8, -0.70),      # 1=A_BUS (-4.70,-5.8), 2=A_GND (-3.30,-5.8)
        ("DA4", "/A_Side_Host_Board/A_ID", 4.0, -5.8, -0.70),        # 1=A_ID (+3.30,-5.8), 2=A_GND (+4.70,-5.8)
        ("DA5", "/A_Side_Host_Board/A_DET", 9.2, 1.8, -0.70),        # 1=A_DET (+8.50,+1.8), 2=A_GND (+9.90,+1.8)
        ("DA6", "/A_Side_Host_Board/A_PREBREAK", -10.2, -1.5, 0.70), # 1=A_PREBREAK (-9.50,-1.5), 2=A_GND (-10.90,-1.5)
    ):
        parts.append(
            _build_fp_a(
                fp_id="Diode_SMD:D_SOD-523",
                ref=ref,
                value="ESD5Z6.0T1G",
                side="B.Cu",
                u=du,
                v=dv,
                fab_box=(-0.60, -0.40, 0.60, 0.40),
                crtyd_box=(-1.25, -0.70, 1.25, 0.70),
                pads=[
                    ("1", "smd", "roundrect", k_dx, 0.0, 0.60, 0.70, net_n, None, True),
                    ("2", "smd", "roundrect", -k_dx, 0.0, 0.60, 0.70, "A_GND", None, True),
                ],
            )
        )

    # RA1: 0R_DNP (0402 debug jumper on A_PREBREAK -> A_GND, DNP) @ (-10.2, -3.2)
    parts.append(
        _build_fp_a(
            fp_id="Resistor_SMD:R_0402_1005Metric",
            ref="RA1",
            value="0R_DNP",
            side="B.Cu",
            u=-10.2,
            v=-3.2,
            fab_box=(-0.50, -0.25, 0.50, 0.25),
            crtyd_box=(-0.93, -0.47, 0.93, 0.47),
            pads=[
                ("1", "smd", "roundrect", 0.51, 0.0, 0.54, 0.64, "/A_Side_Host_Board/A_PREBREAK", None, True),  # (-9.69, -3.2)
                ("2", "smd", "roundrect", -0.51, 0.0, 0.54, 0.64, "A_GND", None, True),                        # (-10.71, -3.2)
            ],
            dnp=True,
        )
    )

    # TPA1-TPA4: D1.0 mm back-side test pads
    for ref, val, net_n, tu, tv in (
        ("TPA1", "A_12V", "A_12V", 9.5, 9.6),
        ("TPA2", "A_5V", "A_5V", -9.5, 9.6),
        ("TPA3", "A_DET", "/A_Side_Host_Board/A_DET", 9.2, -0.4),
        ("TPA4", "A_PREBREAK", "/A_Side_Host_Board/A_PREBREAK", -7.5, -1.5),
    ):
        parts.append(
            _build_fp_a(
                fp_id="TestPoint:TestPoint_Pad_D1.0mm",
                ref=ref,
                value=val,
                side="B.Cu",
                u=tu,
                v=tv,
                fab_circle_r=0.50,
                crtyd_circle_r=0.80,
                pads=[("1", "smd", "circle", 0.0, 0.0, 1.00, 1.00, net_n, None, False)],
            )
        )

    # =========================================================================
    # 5. GENUINE 4-LAYER 2 OZ ROUTING (ALL 12 A-SIDE NETS — STRICTLY LAYER-SEPARATED!)
    #    - F.Cu:  PA1 15-pin mating face, 2.4 mm A_12V & 2.2 mm A_GND straps, clean signal fan-outs
    #    - In1.Cu (2 oz power): 2.8 mm A_GND top bar + dual 2.0 mm vertical trunks at u=-1.8 & u=+7.6
    #                           (strictly clear of ALL A_12V/A_5V vias, G1/G2 holes, and A_USB_GND!)
    #    - In2.Cu (2 oz power): 2.8 mm A_12V top bar + dual 1.35 mm feeders (u=+0.4 & u=+5.1) & 1.2 mm A_5V (u=-5.1)
    #                           strictly in upper zone v >= +1.8; lower zone v <= +0.5 holds clean signal buses!
    #    - B.Cu:  rear power straps to JA1, ESD/TVS clamps, isolated 0.40 mm A_USB_GND
    # =========================================================================

    # Power vias (0.80/0.40 mm heavy stitching arrays — strictly clear of PA1 pads, holes, & inner trunks!)
    pwr_vias: list[tuple[str, str, float, float]] = [
        # A_12V (6x 0.80/0.40 mm power vias -> strictly in u in [+0.6..+5.5], v in [+1.8..+3.8]!)
        ("v12_1", "A_12V", 0.6, 3.8),
        ("v12_2", "A_12V", 2.1, 3.8),
        ("v12_3", "A_12V", 3.6, 3.8),
        ("v12_4", "A_12V", 5.2, 3.5),
        ("v12_5", "A_12V", 5.8, 2.2),
        ("v12_da1", "A_12V", 7.35, 10.6),
        # A_5V (3x 0.80/0.40 mm power vias -> strictly in u in [-5.8..-4.2], v in [+2.4..+3.8]!)
        ("v5_1", "A_5V", -4.2, 3.8),
        ("v5_2", "A_5V", -5.6, 3.2),
        ("v5_da2", "A_5V", -7.35, 10.6),
        # A_GND (8x 0.80/0.40 mm heavy return vias around JA1.4/5/6 + TVS/switch returns)
        ("vg_1", "A_GND", 3.6, -3.7),
        ("vg_2", "A_GND", 0.0, -3.7),
        ("vg_3", "A_GND", -3.6, -3.7),
        ("vg_4", "A_GND", 5.6, -1.8),
        ("vg_5", "A_GND", -5.6, -1.8),
        ("vg_da1", "A_GND", 10.25, 10.8),
        ("vg_da2", "A_GND", -10.25, 10.8),
        ("vg_sw", "A_GND", -12.2, -1.5),
    ]
    for vkey, vnet, vu, vv in pwr_vias:
        parts.append(_via_a(f"{b}:{vkey}", vnet, vu, vv, size=0.80, drill=0.40))

    # Signal & ESD-GND vias (0.60/0.30 mm — every via >= 1.45 mm from any F.Cu PA1 pad center & clear on all 4 layers!)
    sig_vias: list[tuple[str, str, float, float]] = [
        ("vg_da3", "A_GND", -3.3, -4.7),
        ("vg_da4", "A_GND", 4.7, -4.7),
        ("vg_da5", "A_GND", 10.8, 1.8),
        ("vg_ua1", "A_GND", 0.0, -4.6),
        ("vg_mpl", "A_GND", -9.2, -12.8),
        ("vg_mpr", "A_GND", 9.2, -12.8),
        # Signal vias (cleanly ordered horizontally across v = -7.2..-8.0 above JA2 top pads v=-9.45!)
        ("v_bus_p", "/A_Side_Host_Board/A_BUS", -6.5, 0.2),
        ("v_bus_d", "/A_Side_Host_Board/A_BUS", -4.7, -7.4),
        ("v_bus_j", "/A_Side_Host_Board/A_BUS", 1.875, -8.0),
        ("v_id_d", "/A_Side_Host_Board/A_ID", 2.75, -5.8),
        ("v_id_j", "/A_Side_Host_Board/A_ID", 0.625, -8.0),
        ("v_det_p", "/A_Side_Host_Board/A_DET", 6.8, 0.4),
        ("v_det_j", "/A_Side_Host_Board/A_DET", -0.625, -8.0),
        ("v_sda_p", "/A_Side_Host_Board/A_SDA", -1.875, -8.0),
        ("v_scl_p", "/A_Side_Host_Board/A_SCL", -3.125, -8.0),
        ("v_dp_p", "/A_Side_Host_Board/A_USB_DP", 5.625, -7.2),
        ("v_dn_p", "/A_Side_Host_Board/A_USB_DN", 3.3, -11.4),
        ("v_dn_j", "/A_Side_Host_Board/A_USB_DN", 4.375, -8.0),
        ("v_ugnd_p", "/A_Side_Host_Board/A_USB_GND", 0.0, -14.8),
        ("v_ugnd_j", "/A_Side_Host_Board/A_USB_GND", 3.125, -8.0),
    ]
    for vkey, vnet, vu, vv in sig_vias:
        parts.append(_via_a(f"{b}:{vkey}", vnet, vu, vv, size=0.60, drill=0.30))

    # --- NET 1: A_12V (2 oz 4L heavy power: 2.80 mm In2.Cu bar + dual 1.35 mm feeders at u=+0.6 & u=+5.1 + B.Cu straps)
    parts.extend(_poly_a(f"{b}:p12_f", "A_12V", "F.Cu", [(-2.6, 12.0), (2.6, 12.0)], width=2.40))
    parts.extend(_poly_a(f"{b}:p12_in2_top", "A_12V", "In2.Cu", [(-2.6, 12.0), (2.6, 12.0)], width=2.80))
    parts.extend(_poly_a(f"{b}:p12_in2_mid", "A_12V", "In2.Cu", [(0.0, 12.0), (0.0, 5.2), (0.6, 4.6), (0.6, 3.8)], width=1.40))
    parts.extend(_poly_a(f"{b}:p12_in2_r", "A_12V", "In2.Cu", [(2.6, 12.0), (5.1, 9.5), (5.1, 3.8), (5.2, 3.5), (5.8, 2.2)], width=1.30))
    parts.extend(_poly_a(f"{b}:p12_in2_bar", "A_12V", "In2.Cu", [(0.6, 3.8), (3.6, 3.8), (5.2, 3.5)], width=1.40))
    parts.extend(_poly_a(f"{b}:p12_in2_tvs", "A_12V", "In2.Cu", [(2.6, 12.0), (5.95, 12.0), (7.35, 10.6)], width=1.00))
    # B.Cu heavy straps tying all 5 power vias into JA1.1 (+3.6,+1.8) & JA1.2 (0.0,+1.8), plus DA1.1 & TPA1
    parts.extend(_poly_a(f"{b}:p12_b_ja1", "A_12V", "B.Cu", [(0.6, 3.8), (3.6, 3.8), (5.2, 3.5), (5.8, 2.2), (5.4, 1.8), (3.6, 1.8), (0.0, 1.8), (0.6, 3.8)], width=1.40))
    parts.extend(_poly_a(f"{b}:p12_b_ja1_v", "A_12V", "B.Cu", [(3.6, 3.8), (3.6, 1.8)], width=1.60))
    parts.extend(_poly_a(f"{b}:p12_b_tvs", "A_12V", "B.Cu", [(7.35, 12.2), (7.35, 10.6), (8.5, 9.6), (9.5, 9.6)], width=0.60))

    # --- NET 2: A_5V (2 oz In2.Cu 1.20 mm bus through u=-5.1 gap + B.Cu 1.10 mm strap to JA1.3)
    parts.extend(_poly_a(f"{b}:p5_in2_bus", "A_5V", "In2.Cu", [(-7.6, 6.4), (-5.1, 6.4), (-5.1, 3.8), (-4.2, 3.8)], width=1.20))
    parts.extend(_poly_a(f"{b}:p5_in2_v2", "A_5V", "In2.Cu", [(-5.1, 3.8), (-5.6, 3.2)], width=1.00))
    parts.extend(_poly_a(f"{b}:p5_in2_tvs", "A_5V", "In2.Cu", [(-7.6, 6.4), (-7.6, 10.35), (-7.35, 10.6)], width=0.80))
    parts.extend(_poly_a(f"{b}:p5_b_ja1", "A_5V", "B.Cu", [(-4.2, 3.8), (-5.6, 3.2), (-5.6, 1.8), (-3.6, 1.8), (-4.2, 3.8)], width=1.00))
    parts.extend(_poly_a(f"{b}:p5_b_tvs", "A_5V", "B.Cu", [(-7.35, 12.2), (-7.35, 10.6), (-8.5, 9.6), (-9.5, 9.6)], width=0.50))

    # --- NET 3: A_GND (2 oz In1.Cu dedicated heavy return: 2.8 mm top bar + dual 2.0 mm vertical trunks at u=-1.8 & u=+8.2!)
    parts.extend(_poly_a(f"{b}:gnd_f_top", "A_GND", "F.Cu", [(-2.6, 6.4), (2.6, 6.4), (7.6, 6.4)], width=2.20))
    parts.extend(_poly_a(f"{b}:gnd_in1_top", "A_GND", "In1.Cu", [(-2.6, 6.4), (2.6, 6.4), (7.6, 6.4)], width=2.80))
    # Left heavy trunk at u=-1.8 (2.0 mm wide: clears v5_1 (-4.2) by 1.0 mm AND v12_1 (+0.6) by 1.0 mm!)
    parts.extend(_poly_a(f"{b}:gnd_in1_l", "A_GND", "In1.Cu", [(-2.6, 6.4), (-1.8, 5.6), (-1.8, -3.7)], width=2.00))
    # Right heavy trunk going east of v12_4/5 & v_det_p at u=+8.6 -> down to v=-1.8 -> into vg_4/vg_1!
    parts.extend(_poly_a(f"{b}:gnd_in1_r", "A_GND", "In1.Cu", [(7.6, 6.4), (8.6, 5.4), (8.6, -1.8), (5.6, -1.8), (3.6, -3.7)], width=1.80))
    # Bottom distribution bar at v=-3.7 tying all 5 JA1 GND power vias together (1.40 mm wide)
    parts.extend(_poly_a(f"{b}:gnd_in1_bot", "A_GND", "In1.Cu", [(-5.6, -1.8), (-3.6, -3.7), (3.6, -3.7), (5.6, -1.8)], width=1.40))
    # In1.Cu returns to TVS diodes, ESD diodes, SWA1/RA1, UA1, and JA2 MP tabs (cleanly outside G1/G2!)
    parts.extend(_poly_a(f"{b}:gnd_in1_da1", "A_GND", "In1.Cu", [(7.6, 6.4), (10.25, 9.05), (10.25, 10.8)], width=0.80))
    parts.extend(_poly_a(f"{b}:gnd_in1_da2", "A_GND", "In1.Cu", [(-2.6, 6.4), (-2.6, 8.8), (-10.25, 8.8), (-10.25, 10.8)], width=0.80))
    parts.extend(_poly_a(f"{b}:gnd_in1_da5", "A_GND", "In1.Cu", [(8.6, 1.8), (10.8, 1.8)], width=0.50))
    parts.extend(_poly_a(f"{b}:gnd_in1_sw", "A_GND", "In1.Cu", [(-5.6, -1.8), (-11.9, -1.8), (-12.2, -1.5)], width=0.50))
    parts.extend(_poly_a(f"{b}:gnd_in1_mid", "A_GND", "In1.Cu", [(-3.6, -3.7), (-3.3, -4.7), (0.0, -4.6), (4.7, -4.7), (3.6, -3.7)], width=0.45))
    # Outer bypass around G1 (-8,-6) & G2 (+8,-6) -> JA2 mounting tabs (-9.2,-12.8) & (+9.2,-12.8)!
    parts.extend(_poly_a(f"{b}:gnd_in1_mpl", "A_GND", "In1.Cu", [(-11.5, -1.8), (-11.5, -10.5), (-9.2, -12.8)], width=0.50))
    parts.extend(_poly_a(f"{b}:gnd_in1_mpr", "A_GND", "In1.Cu", [(8.6, -1.8), (11.5, -1.8), (11.5, -10.5), (9.2, -12.8)], width=0.50))
    # B.Cu heavy straps tying GND vias to JA1.4/5/6 and rear components
    parts.extend(_poly_a(f"{b}:gnd_b_ja1", "A_GND", "B.Cu", [(-5.6, -1.8), (-3.6, -1.8), (3.6, -1.8), (5.6, -1.8)], width=1.60))
    parts.extend(_poly_a(f"{b}:gnd_b_ja1_v", "A_GND", "B.Cu", [(-3.6, -1.8), (-3.6, -3.7), (3.6, -3.7), (3.6, -1.8)], width=1.20))
    parts.extend(_poly_a(f"{b}:gnd_b_ja1_c", "A_GND", "B.Cu", [(0.0, -1.8), (0.0, -3.7)], width=1.40))
    parts.extend(_poly_a(f"{b}:gnd_b_da1", "A_GND", "B.Cu", [(10.25, 12.2), (10.25, 10.8)], width=0.60))
    parts.extend(_poly_a(f"{b}:gnd_b_da2", "A_GND", "B.Cu", [(-10.25, 12.2), (-10.25, 10.8)], width=0.60))
    parts.extend(_poly_a(f"{b}:gnd_b_da3", "A_GND", "B.Cu", [(-3.3, -5.8), (-3.3, -4.7)], width=0.30))
    parts.extend(_poly_a(f"{b}:gnd_b_da4", "A_GND", "B.Cu", [(4.7, -5.8), (4.7, -4.7)], width=0.30))
    parts.extend(_poly_a(f"{b}:gnd_b_da5", "A_GND", "B.Cu", [(9.9, 1.8), (10.8, 1.8)], width=0.30))
    parts.extend(_poly_a(f"{b}:gnd_b_sw", "A_GND", "B.Cu", [(-11.5, 1.8), (-12.2, 1.1), (-12.2, -1.5), (-10.9, -1.5), (-10.71, -1.69), (-10.71, -3.2)], width=0.30))
    parts.extend(_poly_a(f"{b}:gnd_b_ua1", "A_GND", "B.Cu", [(0.0, -4.6), (0.0, -5.35), (0.0, -6.25)], width=0.25))
    parts.extend(_poly_a(f"{b}:gnd_b_mpl", "A_GND", "B.Cu", [(-9.2, -12.8), (-7.475, -12.8)], width=0.45))
    parts.extend(_poly_a(f"{b}:gnd_b_mpr", "A_GND", "B.Cu", [(9.2, -12.8), (7.475, -12.8)], width=0.45))

    # --- NET 4: A_BUS (PA1.7 -> v_bus_p -> In2.Cu -> v_bus_d (B.Cu DA3.1) -> In2.Cu below v=-8.8 -> v_bus_j -> JA2.4)
    parts.extend(_poly_a(f"{b}:bus_f", "/A_Side_Host_Board/A_BUS", "F.Cu", [(-4.5, 1.0), (-5.7, 1.0), (-6.5, 0.2)], width=0.25))
    parts.extend(_poly_a(f"{b}:bus_in2_a", "/A_Side_Host_Board/A_BUS", "In2.Cu", [(-6.5, 0.2), (-6.5, -5.6), (-4.7, -7.4)], width=0.25))
    parts.extend(_poly_a(f"{b}:bus_b1", "/A_Side_Host_Board/A_BUS", "B.Cu", [(-4.7, -7.4), (-4.7, -5.8)], width=0.25))
    parts.extend(_poly_a(f"{b}:bus_in2_b", "/A_Side_Host_Board/A_BUS", "In2.Cu", [(-4.7, -7.4), (-4.7, -8.8), (1.075, -8.8), (1.875, -8.0)], width=0.25))
    parts.extend(_poly_a(f"{b}:bus_b2", "/A_Side_Host_Board/A_BUS", "B.Cu", [(1.875, -8.0), (1.875, -9.45)], width=0.25))

    # --- NET 5: A_ID (PA1.9 (+1.5,+1.0) -> F.Cu down u=+2.75 -> v_id_d (+2.75,-5.8) -> B.Cu DA4.1 & In2.Cu -> v_id_j (+0.625,-8.0) -> JA2.5)
    parts.extend(_poly_a(f"{b}:id_f", "/A_Side_Host_Board/A_ID", "F.Cu", [(1.5, 1.0), (2.75, -0.25), (2.75, -5.8)], width=0.25))
    parts.extend(_poly_a(f"{b}:id_b1", "/A_Side_Host_Board/A_ID", "B.Cu", [(2.75, -5.8), (3.3, -5.8)], width=0.25))
    parts.extend(_poly_a(f"{b}:id_in2", "/A_Side_Host_Board/A_ID", "In2.Cu", [(2.75, -5.8), (2.75, -6.2), (0.95, -8.0), (0.625, -8.0)], width=0.25))
    parts.extend(_poly_a(f"{b}:id_b2", "/A_Side_Host_Board/A_ID", "B.Cu", [(0.625, -8.0), (0.625, -9.45)], width=0.25))

    # --- NET 6: A_DET (PA1.10 -> v_det_p -> B.Cu DA5/TPA3 & In2.Cu across v=-2.7 down u=-1.05 -> v_det_j (-0.625,-8.0) -> JA2.6)
    parts.extend(_poly_a(f"{b}:det_f", "/A_Side_Host_Board/A_DET", "F.Cu", [(4.5, 1.0), (6.2, 1.0), (6.8, 0.4)], width=0.25))
    parts.extend(_poly_a(f"{b}:det_b1", "/A_Side_Host_Board/A_DET", "B.Cu", [(6.8, 0.4), (7.1, 0.4), (8.5, 1.8)], width=0.25))
    parts.extend(_poly_a(f"{b}:det_b2", "/A_Side_Host_Board/A_DET", "B.Cu", [(7.1, 0.4), (7.9, -0.4), (9.2, -0.4)], width=0.25))
    parts.extend(_poly_a(f"{b}:det_in2", "/A_Side_Host_Board/A_DET", "In2.Cu", [(6.8, 0.4), (6.8, -2.7), (-1.05, -2.7), (-1.05, -7.575), (-0.625, -8.0)], width=0.25))
    parts.extend(_poly_a(f"{b}:det_b3", "/A_Side_Host_Board/A_DET", "B.Cu", [(-0.625, -8.0), (-0.625, -9.45)], width=0.25))

    # --- NET 7: A_SDA (PA1.11 (-1.5,-4.5) -> F.Cu -> v_sda_p (-1.875,-8.0) -> B.Cu JA2.7 & UA1.4)
    parts.extend(_poly_a(f"{b}:sda_f", "/A_Side_Host_Board/A_SDA", "F.Cu", [(-1.5, -4.5), (-1.5, -7.625), (-1.875, -8.0)], width=0.25))
    parts.extend(_poly_a(f"{b}:sda_b1", "/A_Side_Host_Board/A_SDA", "B.Cu", [(-1.875, -8.0), (-1.875, -9.45)], width=0.22))
    parts.extend(_poly_a(f"{b}:sda_b2", "/A_Side_Host_Board/A_SDA", "B.Cu", [(-1.875, -8.0), (-0.50, -6.625), (-0.50, -6.25)], width=0.22))

    # --- NET 8: A_SCL (PA1.12 -> F.Cu over v=-2.5 & west u=-4.5 -> v_scl_p (-3.125,-8.0) -> B.Cu JA2.8 & UA1.5)
    parts.extend(_poly_a(f"{b}:scl_f", "/A_Side_Host_Board/A_SCL", "F.Cu", [(1.5, -4.5), (1.5, -3.2), (0.8, -2.5), (-4.5, -2.5), (-4.5, -5.6), (-3.125, -6.975), (-3.125, -8.0)], width=0.25))
    parts.extend(_poly_a(f"{b}:scl_b1", "/A_Side_Host_Board/A_SCL", "B.Cu", [(-3.125, -8.0), (-3.125, -9.45)], width=0.22))
    parts.extend(_poly_a(f"{b}:scl_b2", "/A_Side_Host_Board/A_SCL", "B.Cu", [(-3.125, -8.0), (-1.375, -6.25), (-1.00, -6.25)], width=0.22))

    # --- NET 9: A_USB_DP (PA1.13 (-1.5,-10.0) -> F.Cu -> v_dp_p (+5.625,-7.2) -> B.Cu JA2.1 & UA1.1 via v=-6.8)
    parts.extend(_poly_a(f"{b}:dp_f", "/A_Side_Host_Board/A_USB_DP", "F.Cu", [(-1.5, -10.0), (-0.3, -8.8), (4.825, -8.8), (5.625, -8.0), (5.625, -7.2)], width=0.25))
    parts.extend(_poly_a(f"{b}:dp_b1", "/A_Side_Host_Board/A_USB_DP", "B.Cu", [(5.625, -7.2), (5.625, -9.45)], width=0.22))
    parts.extend(_poly_a(f"{b}:dp_b2", "/A_Side_Host_Board/A_USB_DP", "B.Cu", [(5.625, -7.2), (5.225, -6.8), (1.0, -6.8), (1.0, -6.25)], width=0.22))

    # --- NET 10: A_USB_DN (PA1.14 (+1.5,-10.0) -> F.Cu -> v_dn_p (+3.3,-11.4) -> In2.Cu -> v_dn_j (+4.375,-8.0) -> B.Cu JA2.2 & UA1.2 via v=-7.3)
    parts.extend(_poly_a(f"{b}:dn_f", "/A_Side_Host_Board/A_USB_DN", "F.Cu", [(1.5, -10.0), (1.9, -10.0), (3.3, -11.4)], width=0.25))
    parts.extend(_poly_a(f"{b}:dn_in2", "/A_Side_Host_Board/A_USB_DN", "In2.Cu", [(3.3, -11.4), (4.375, -10.325), (4.375, -8.0)], width=0.25))
    parts.extend(_poly_a(f"{b}:dn_b1", "/A_Side_Host_Board/A_USB_DN", "B.Cu", [(4.375, -8.0), (4.375, -9.45)], width=0.22))
    parts.extend(_poly_a(f"{b}:dn_b2", "/A_Side_Host_Board/A_USB_DN", "B.Cu", [(4.375, -8.0), (4.375, -7.3), (0.5, -7.3), (0.5, -6.25)], width=0.22))

    # --- NET 11: A_USB_GND (STRICTLY ISOLATED from A_GND on all 4 layers! 0.40 mm track)
    #     PA1.15 (0.0,-13.0) -> v_ugnd_p (0.0,-14.8) -> In2.Cu -> v_ugnd_j (+3.125,-8.0) -> JA2.3 (+3.125,-9.45)
    parts.extend(_poly_a(f"{b}:ugnd_f", "/A_Side_Host_Board/A_USB_GND", "F.Cu", [(0.0, -13.0), (0.0, -14.8)], width=0.40))
    parts.extend(_poly_a(f"{b}:ugnd_in2", "/A_Side_Host_Board/A_USB_GND", "In2.Cu", [(0.0, -14.8), (2.0, -14.8), (2.0, -9.125), (3.125, -8.0)], width=0.40))
    parts.extend(_poly_a(f"{b}:ugnd_b", "/A_Side_Host_Board/A_USB_GND", "B.Cu", [(3.125, -8.0), (3.125, -9.45)], width=0.40))

    # --- NET 12: A_PREBREAK (100% pure B.Cu left safety cluster, cleanly inside G1 (-8,-6)!)
    parts.extend(
        _poly_a(
            f"{b}:pb_b1", "/A_Side_Host_Board/A_PREBREAK", "B.Cu",
            [(-8.9, 1.8), (-8.9, -0.9), (-9.5, -1.5), (-7.5, -1.5)],
            width=0.25,
        )
    )
    parts.extend(
        _poly_a(
            f"{b}:pb_b2", "/A_Side_Host_Board/A_PREBREAK", "B.Cu",
            [(-9.5, -1.5), (-9.69, -1.69), (-9.69, -3.2), (-6.1, -3.2), (-5.625, -3.675), (-5.625, -9.45)],
            width=0.25,
        )
    )

    # 6. Honest Unfabricated Prototype & Provisional Stamps (F.SilkS + Cmts.User)
    #    Placed cleanly in upper/lower open F.Cu silkscreen zones (zero solder-mask overlap!)
    parts.append(_gr_text(f"{b}:silk_top", "PORT-A 4L 2OZ POC", CX, CY - 15.2, "F.SilkS", size=0.80, thickness=0.15))
    parts.append(_gr_text(f"{b}:silk_bot", "UNFAB PROTOTYPE (PROV)", CX, CY + 15.6, "F.SilkS", size=0.80, thickness=0.15))

    comment_lines = [
        "RWC-H1A PORT BOARD A (HOST SIDE) | Phi 43.6 mm | 4-LAYER 1.6 mm 2 OZ ENIG ROUTED POC",
        "UNFABRICATED PROTOTYPE — NOT YET BUILT (Maturity <= Level 2; ZERO Gerber/drill/PnP emitted)",
        "PROVISIONAL: 15-pin H-interface XY & pin numbering pending CAD/PCB freeze",
        "4L 2oz Stackup: F.Cu PA1(0853-0 THT + 0907 SMT) | In1.Cu A_GND 2.8mm | In2.Cu A_12V 2.8mm + A_5V 1.2mm | B.Cu JA1/JA2/SWA1/TVS/ESD",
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
