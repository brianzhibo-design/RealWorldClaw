#!/usr/bin/env python3
"""Generate deterministic 2-layer routed PoC KiCad 10 PCB for RWC-H1A Passive ID Board (T1/G1).

CAD & schematic reference:
  - passive-id-board/passive-id-board.kicad_sch (PID-draft-0.2, 0e/0w ERC, 0 TBD-PINOUT)
  - passive-id-board/exports/{bom-draft.csv,pinout.csv,netlist-draft.csv}
  - hands_a.py t1_id_board() / g1_id_board_b3d() & passive-id-board/设计说明.md
  - Envelope: 10.0 x 10.0 mm, 2-layer 1.6 mm (0 mounting holes — retained by cavity/adhesive;
    verify 1.2 mm slot width in hands_a.py vs 1.6 mm FR4 before fabrication)

Placement (all 10 schematic instances — 0 courtyard overlaps, >= 0.25 mm edge clearance):
  - F.Cu: J1 (PassiveID_EdgePad_6P, POP), U1 (DS28E07P+ TSOC-6, POP), D1 (ESD5Z6.0T1G SOD-523, POP),
          J2 (PAD_TIP_T1 D1.5 mm, T1 variant DNP), R1 (0R_T1 0402, T1 variant DNP),
          U2 (USBLC6-2SC6 SOT-23-6, G1 variant DNP)
  - B.Cu: J3 (GH1.25-4P_G1, G1 variant DNP), TP1 (ID_1W), TP2 (USB_GND), TP3 (GND)

Routing (all 9 schematic nets, 0.20 mm tracks, 0.60/0.30 mm vias, >= 0.20 mm clearance,
USB_GND strictly isolated from GND):
  - Verified against kicad-cli 10.0.9 pcb drc --severity-all (0 errors, 0 warnings, 0 unconnected).

STATUS: UNFABRICATED PROTOTYPE — NOT YET BUILT (NO GERBER / DRILL / PNP EMITTED).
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

PAGE_W = 94.0
PAGE_H = 38.0
X0 = 42.0
Y0 = 4.0
W = 10.0
H = 10.0
X1 = X0 + W
Y1 = Y0 + H

NETS: tuple[tuple[int, str], ...] = (
    (0, ""),
    (1, "+5V"),
    (2, "GND"),
    (3, "ID_1W"),
    (4, "Net-(J2-Pad1)"),
    (5, "Net-(J3-Pad2)"),
    (6, "Net-(J3-Pad3)"),
    (7, "USB_DN"),
    (8, "USB_DP"),
    (9, "USB_GND"),
)
NET_ID = {name: idx for idx, name in NETS}


def _uid(key: str) -> str:
    return str(uuid.uuid5(_UUID_NS, key))


def _f(v: float) -> str:
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _wx(lx: float) -> float:
    return X0 + lx


def _wy(ly: float) -> float:
    return Y0 + ly


def _header() -> str:
    net_lines = "".join(f'\t(net {idx} "{_esc(name)}")\n' for idx, name in NETS)
    return (
        "(kicad_pcb\n"
        "\t(version 20241229)\n"
        '\t(generator "rwc_passive_id_pcb_poc")\n'
        '\t(generator_version "2.0")\n'
        "\t(general\n"
        "\t\t(thickness 1.6)\n"
        "\t\t(legacy_teardrops no)\n"
        "\t)\n"
        f'\t(paper "User" {_f(PAGE_W)} {_f(PAGE_H)})\n'
        "\t(layers\n"
        '\t\t(0 "F.Cu" signal)\n'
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
        f"{net_lines}"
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


def _fp_prop(
    key: str,
    prop_name: str,
    value: str,
    x: float,
    y: float,
    layer: str,
    *,
    angle: float = 0.0,
    size: float = 0.45,
    thickness: float = 0.08,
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


def _fp_rect(
    key: str,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    layer: str,
    width: float = 0.08,
) -> str:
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


def _fp_circle(
    key: str,
    cx: float,
    cy: float,
    r: float,
    layer: str,
    width: float = 0.08,
    fill: str = "none",
) -> str:
    return (
        "\t\t(fp_circle\n"
        f"\t\t\t(center {_f(cx)} {_f(cy)})\n"
        f"\t\t\t(end {_f(cx + r)} {_f(cy)})\n"
        f"\t\t\t(stroke (width {_f(width)}) (type solid))\n"
        f"\t\t\t(fill {fill})\n"
        f'\t\t\t(layer "{layer}")\n'
        f'\t\t\t(uuid "{_uid(key)}")\n'
        "\t\t)\n"
    )


def _smd_pad(
    key: str,
    pad_num: str,
    shape: str,
    px: float,
    py: float,
    sx: float,
    sy: float,
    side: str,
    net_name: str,
    *,
    angle: float = 0.0,
    rratio: float | None = None,
) -> str:
    if side == "F.Cu":
        layers = '"F.Cu" "F.Paste" "F.Mask"'
    else:
        layers = '"B.Cu" "B.Paste" "B.Mask"'
    nid = NET_ID[net_name]
    net_s = f'\t\t\t(net {nid} "{_esc(net_name)}")\n' if nid != 0 else ""
    rr_s = f"\t\t\t(roundrect_rratio {_f(rratio)})\n" if (shape == "roundrect" and rratio is not None) else ""
    at_s = f"({_f(px)} {_f(py)} {_f(angle)})" if angle else f"({_f(px)} {_f(py)})"
    return (
        f'\t\t(pad "{_esc(pad_num)}" smd {shape}\n'
        f"\t\t\t(at {at_s[1:-1]})\n"
        f"\t\t\t(size {_f(sx)} {_f(sy)})\n"
        f"\t\t\t(layers {layers})\n"
        f"{net_s}"
        f"{rr_s}"
        f'\t\t\t(uuid "{_uid(key)}")\n'
        "\t\t)\n"
    )


def _build_footprint(
    *,
    fp_id: str,
    ref: str,
    value: str,
    side: str,
    lx: float,
    ly: float,
    angle: float,
    fab_box: tuple[float, float, float, float] | None,
    crtyd_box: tuple[float, float, float, float] | None,
    fab_circle_r: float | None = None,
    crtyd_circle_r: float | None = None,
    pads: list[tuple[str, str, float, float, float, float, str]],
    dnp: bool = False,
    extra_graphics: list[str] | None = None,
) -> str:
    is_back = side == "B.Cu"
    fab_layer = "B.Fab" if is_back else "F.Fab"
    crtyd_layer = "B.CrtYd" if is_back else "F.CrtYd"
    silk_layer = "B.SilkS" if is_back else "F.SilkS"
    attr = "smd dnp" if dnp else "smd"

    # Note: board-local footprint ID avoids KiCad global-library mismatch warnings in isolated DRC runs;
    # the full schematic library-qualified ID is preserved in the hidden "Footprint" property.
    fp_short = fp_id.split(":", 1)[1] if ":" in fp_id else fp_id
    out = [
        f'\t(footprint "{_esc(fp_short)}"\n',
        f'\t\t(layer "{side}")\n',
        f'\t\t(uuid "{_uid(f"fp:{ref}")}")\n',
        f"\t\t(at {_f(_wx(lx))} {_f(_wy(ly))} {_f(angle)})\n",
        _fp_prop(
            f"fp:{ref}:ref",
            "Reference",
            ref,
            0.0,
            0.0,
            fab_layer,
            angle=angle,
            size=0.40,
            thickness=0.07,
            mirror=is_back,
        ),
        _fp_prop(
            f"fp:{ref}:val",
            "Value",
            value,
            0.0,
            0.55,
            fab_layer,
            angle=angle,
            size=0.35,
            thickness=0.06,
            hide=True,
            mirror=is_back,
        ),
        _fp_prop(
            f"fp:{ref}:fp_full",
            "Footprint",
            fp_id,
            0.0,
            0.0,
            fab_layer,
            angle=angle,
            size=0.35,
            thickness=0.06,
            hide=True,
            mirror=is_back,
        ),
        _fp_prop(
            f"fp:{ref}:ref_silk",
            "Datasheet",
            "",
            0.0,
            0.0,
            silk_layer,
            hide=True,
            mirror=is_back,
        ),
        f"\t\t(attr {attr})\n",
        "\t\t(embedded_fonts no)\n",
    ]

    if fab_box is not None:
        out.append(_fp_rect(f"fp:{ref}:fab", *fab_box, fab_layer, width=0.08))
    if fab_circle_r is not None:
        out.append(_fp_circle(f"fp:{ref}:fab_c", 0.0, 0.0, fab_circle_r, fab_layer, width=0.08))
    if crtyd_box is not None:
        out.append(_fp_rect(f"fp:{ref}:crtyd", *crtyd_box, crtyd_layer, width=0.05))
    if crtyd_circle_r is not None:
        out.append(_fp_circle(f"fp:{ref}:crtyd_c", 0.0, 0.0, crtyd_circle_r, crtyd_layer, width=0.05))
    if extra_graphics:
        out.extend(extra_graphics)

    for idx, (pnum, shape, px, py, sx, sy, net_name) in enumerate(pads):
        rr = 0.25 if shape == "roundrect" else None
        out.append(
            _smd_pad(
                f"fp:{ref}:pad_{idx}_{pnum}",
                pnum,
                shape,
                px,
                py,
                sx,
                sy,
                side,
                net_name,
                angle=angle,
                rratio=rr,
            )
        )

    out.append("\t)\n")
    return "".join(out)


def _segment(key: str, net_name: str, layer: str, lx0: float, ly0: float, lx1: float, ly1: float, width: float = 0.20) -> str:
    return (
        "\t(segment\n"
        f"\t\t(start {_f(_wx(lx0))} {_f(_wy(ly0))})\n"
        f"\t\t(end {_f(_wx(lx1))} {_f(_wy(ly1))})\n"
        f"\t\t(width {_f(width)})\n"
        f'\t\t(layer "{layer}")\n'
        f"\t\t(net {NET_ID[net_name]})\n"
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
    )


def _via(key: str, net_name: str, lx: float, ly: float, size: float = 0.60, drill: float = 0.30) -> str:
    return (
        "\t(via\n"
        f"\t\t(at {_f(_wx(lx))} {_f(_wy(ly))})\n"
        f"\t\t(size {_f(size)})\n"
        f"\t\t(drill {_f(drill)})\n"
        '\t\t(layers "F.Cu" "B.Cu")\n'
        f"\t\t(net {NET_ID[net_name]})\n"
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
    )


def _polyline(prefix: str, net_name: str, layer: str, pts: list[tuple[float, float]], width: float = 0.20) -> list[str]:
    segs: list[str] = []
    for idx, (a, b) in enumerate(zip(pts, pts[1:])):
        segs.append(_segment(f"{prefix}:{idx}", net_name, layer, a[0], a[1], b[0], b[1], width=width))
    return segs


def build_passive_id_board() -> str:
    b = "passive-id-board"
    parts = [_header()]

    # Closed 4-edge board outline: 10.0 x 10.0 mm (0 mounting holes)
    edges = [
        (X0, Y0, X1, Y0),
        (X1, Y0, X1, Y1),
        (X1, Y1, X0, Y1),
        (X0, Y1, X0, Y0),
    ]
    for idx, (ax, ay, bx, by) in enumerate(edges):
        parts.append(_gr_line(f"{b}:edge_{idx}", ax, ay, bx, by, "Edge.Cuts", width=0.12))

    # =========================================================================
    # FRONT FOOTPRINTS (F.Cu) — 0 courtyard overlaps, >= 0.25 mm edge clearance
    # =========================================================================

    # J1: PassiveID_EdgePad_6P (POP) at (5.00, 8.15)
    parts.append(
        _build_footprint(
            fp_id="RWC_Passive_ID:PassiveID_EdgePad_6P",
            ref="J1",
            value="PAD_6P_B1",
            side="F.Cu",
            lx=5.00,
            ly=8.15,
            angle=0.0,
            fab_box=(-4.00, -1.30, 4.00, 1.30),
            crtyd_box=(-4.40, -1.60, 4.40, 1.60),
            pads=[
                ("1", "rect", -3.175, 0.0, 0.85, 1.80, "ID_1W"),
                ("2", "rect", -1.905, 0.0, 0.85, 1.80, "GND"),
                ("3", "rect", -0.635, 0.0, 0.85, 1.80, "USB_DP"),
                ("4", "rect", 0.635, 0.0, 0.85, 1.80, "USB_DN"),
                ("5", "rect", 1.905, 0.0, 0.85, 1.80, "USB_GND"),
                ("6", "rect", 3.175, 0.0, 0.85, 1.80, "+5V"),
            ],
            dnp=False,
            extra_graphics=[_fp_circle("fp:J1:pin1", -3.85, -0.75, 0.12, "F.SilkS", width=0.12, fill="solid")],
        )
    )

    # U1: DS28E07P+ TSOC-6 (POP) at (2.69, 2.50)
    parts.append(
        _build_footprint(
            fp_id="Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm",
            ref="U1",
            value="DS28E07P+",
            side="F.Cu",
            lx=2.69,
            ly=2.50,
            angle=0.0,
            fab_box=(-1.88, -1.97, 1.88, 1.97),
            crtyd_box=(-2.44, -2.22, 2.44, 2.22),
            pads=[
                ("1", "roundrect", -1.525, -1.27, 1.33, 0.53, "GND"),
                ("2", "roundrect", -1.525, 0.00, 1.33, 0.53, "ID_1W"),
                ("3", "roundrect", -1.525, 1.27, 1.33, 0.53, ""),
                ("4", "roundrect", 1.525, 1.27, 1.33, 0.53, ""),
                ("5", "roundrect", 1.525, 0.00, 1.33, 0.53, ""),
                ("6", "roundrect", 1.525, -1.27, 1.33, 0.53, ""),
            ],
            dnp=False,
            extra_graphics=[_fp_circle("fp:U1:pin1", -1.85, -1.80, 0.12, "F.SilkS", width=0.12, fill="solid")],
        )
    )

    # D1: ESD5Z6.0T1G SOD-523 (POP) at (2.45, 5.65)
    parts.append(
        _build_footprint(
            fp_id="Diode_SMD:D_SOD-523",
            ref="D1",
            value="ESD5Z6.0T1G",
            side="F.Cu",
            lx=2.45,
            ly=5.65,
            angle=0.0,
            fab_box=(-0.60, -0.40, 0.60, 0.40),
            crtyd_box=(-1.25, -0.70, 1.25, 0.70),
            pads=[
                ("1", "roundrect", -0.70, 0.0, 0.60, 0.70, "ID_1W"),
                ("2", "roundrect", 0.70, 0.0, 0.60, 0.70, "GND"),
            ],
            dnp=False,
            extra_graphics=[_fp_circle("fp:D1:pin1", -1.15, -0.45, 0.10, "F.SilkS", width=0.12, fill="solid")],
        )
    )

    # J2: PAD_TIP_T1 (T1 variant, DNP on default/G1) at (8.45, 1.50)
    parts.append(
        _build_footprint(
            fp_id="TestPoint:TestPoint_Pad_D1.5mm",
            ref="J2",
            value="PAD_TIP_T1",
            side="F.Cu",
            lx=8.45,
            ly=1.50,
            angle=0.0,
            fab_box=None,
            crtyd_box=None,
            fab_circle_r=0.75,
            crtyd_circle_r=1.25,
            pads=[
                ("1", "circle", 0.0, 0.0, 1.50, 1.50, "Net-(J2-Pad1)"),
            ],
            dnp=True,
        )
    )

    # R1: 0R_T1 0402 (T1 variant, DNP on default/G1) at (6.05, 1.50), rot 90 deg
    parts.append(
        _build_footprint(
            fp_id="Resistor_SMD:R_0402_1005Metric",
            ref="R1",
            value="0R_T1",
            side="F.Cu",
            lx=6.05,
            ly=1.50,
            angle=90.0,
            fab_box=(-0.50, -0.25, 0.50, 0.25),
            crtyd_box=(-0.93, -0.47, 0.93, 0.47),
            pads=[
                ("1", "roundrect", -0.51, 0.0, 0.54, 0.64, "USB_GND"),
                ("2", "roundrect", 0.51, 0.0, 0.54, 0.64, "Net-(J2-Pad1)"),
            ],
            dnp=True,
        )
    )

    # U2: USBLC6-2SC6 SOT-23-6 (G1 variant, DNP on default/T1) at (7.45, 4.65)
    parts.append(
        _build_footprint(
            fp_id="Package_TO_SOT_SMD:SOT-23-6",
            ref="U2",
            value="USBLC6-2SC6",
            side="F.Cu",
            lx=7.45,
            ly=4.65,
            angle=0.0,
            fab_box=(-0.80, -1.45, 0.80, 1.45),
            crtyd_box=(-2.05, -1.70, 2.05, 1.70),
            pads=[
                ("1", "roundrect", -1.1375, -0.95, 1.325, 0.60, "USB_DN"),
                ("2", "roundrect", -1.1375, 0.00, 1.325, 0.60, "GND"),
                ("3", "roundrect", -1.1375, 0.95, 1.325, 0.60, "USB_DP"),
                ("4", "roundrect", 1.1375, 0.95, 1.325, 0.60, "Net-(J3-Pad3)"),
                ("5", "roundrect", 1.1375, 0.00, 1.325, 0.60, "+5V"),
                ("6", "roundrect", 1.1375, -0.95, 1.325, 0.60, "Net-(J3-Pad2)"),
            ],
            dnp=True,
        )
    )

    # =========================================================================
    # BACK FOOTPRINTS (B.Cu) — 0 courtyard overlaps, >= 0.25 mm edge clearance
    # =========================================================================

    # J3: JST GH1.25-4P Vertical (G1 variant, DNP on T1) on B.Cu at (5.00, 3.60)
    # Mirrored X for B.Cu physical pin hand: pins 1..4 at bottom (y=5.55), MP tabs at top (y=2.20)
    parts.append(
        _build_footprint(
            fp_id="Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical",
            ref="J3",
            value="GH1.25-4P_G1",
            side="B.Cu",
            lx=5.00,
            ly=3.60,
            angle=0.0,
            fab_box=(-4.125, -2.125, 4.125, 2.125),
            crtyd_box=(-4.73, -3.30, 4.73, 3.30),
            pads=[
                ("1", "roundrect", 1.875, 1.95, 0.60, 1.70, "+5V"),
                ("2", "roundrect", 0.625, 1.95, 0.60, 1.70, "Net-(J3-Pad2)"),
                ("3", "roundrect", -0.625, 1.95, 0.60, 1.70, "Net-(J3-Pad3)"),
                ("4", "roundrect", -1.875, 1.95, 0.60, 1.70, "USB_GND"),
                ("MP", "roundrect", -3.725, -1.40, 1.00, 2.80, "GND"),
                ("MP", "roundrect", 3.725, -1.40, 1.00, 2.80, "GND"),
            ],
            dnp=True,
        )
    )

    # Back test points TP1 (ID_1W), TP2 (USB_GND), TP3 (GND)
    for ref, val, net_name, lx in (
        ("TP1", "ID_1W", "ID_1W", 1.85),
        ("TP2", "USB_GND", "USB_GND", 5.20),
        ("TP3", "GND", "GND", 8.40),
    ):
        parts.append(
            _build_footprint(
                fp_id="TestPoint:TestPoint_Pad_D1.0mm",
                ref=ref,
                value=val,
                side="B.Cu",
                lx=lx,
                ly=8.45,
                angle=0.0,
                fab_box=None,
                crtyd_box=None,
                fab_circle_r=0.50,
                crtyd_circle_r=1.00,
                pads=[("1", "circle", 0.0, 0.0, 1.00, 1.00, net_name)],
                dnp=False,
            )
        )

    # =========================================================================
    # 2-LAYER ROUTING (ALL 9 SCHEMATIC NETS — 0.20 mm TRACKS, 0.60/0.30 mm VIAS)
    # =========================================================================
    vias: list[tuple[str, str, float, float]] = [
        ("v_id", "ID_1W", 1.85, 6.60),
        ("v_gnd", "GND", 2.75, 1.15),
        ("v_dn_b", "USB_DN", 5.50, 6.92),
        ("v_dn_t", "USB_DN", 5.45, 3.30),
        ("v_ugnd_t", "USB_GND", 6.55, 1.72),
        ("v_ugnd_b", "USB_GND", 6.75, 6.93),
        ("v_j3p2", "Net-(J3-Pad2)", 7.30, 2.96),
        ("v_5v", "+5V", 7.65, 6.55),
        ("v_j3p3", "Net-(J3-Pad3)", 8.70, 6.55),
    ]
    for vkey, vnet, vx, vy in vias:
        parts.append(_via(f"{b}:{vkey}", vnet, vx, vy))

    # 1. Net-(J2-Pad1): R1.2 -> J2.1 (F.Cu)
    parts.extend(_polyline(f"{b}:rt_j2", "Net-(J2-Pad1)", "F.Cu", [(6.05, 0.99), (7.94, 0.99), (8.45, 1.50)]))

    # 2. ID_1W: U1.2 -> D1.1 -> V_ID -> J1.1 (F.Cu); V_ID -> TP1 (B.Cu)
    parts.extend(
        _polyline(
            f"{b}:rt_id_f",
            "ID_1W",
            "F.Cu",
            [(1.165, 2.50), (2.30, 2.50), (2.30, 4.70), (1.75, 5.25), (1.75, 5.65), (1.85, 6.60), (1.825, 8.15)],
        )
    )
    parts.extend(_polyline(f"{b}:rt_id_b", "ID_1W", "B.Cu", [(1.85, 6.60), (1.85, 8.45)]))

    # 3. GND: U1.1 -> V_GND -> D1.2 -> J1.2 + U2.2 (F.Cu); V_GND -> J3.MPL, J3.MPR -> TP3 (B.Cu)
    parts.extend(
        _polyline(
            f"{b}:rt_gnd_f1",
            "GND",
            "F.Cu",
            [(1.165, 1.23), (2.67, 1.23), (2.75, 1.15), (2.85, 1.25), (2.85, 4.65), (6.3125, 4.65)],
        )
    )
    parts.extend(
        _polyline(
            f"{b}:rt_gnd_f2",
            "GND",
            "F.Cu",
            [(2.85, 4.65), (3.15, 4.95), (3.15, 5.65), (3.095, 6.55), (3.095, 8.15)],
        )
    )
    parts.extend(_polyline(f"{b}:rt_gnd_b1", "GND", "B.Cu", [(2.75, 1.15), (1.275, 1.15), (1.275, 2.20)]))
    parts.extend(
        _polyline(
            f"{b}:rt_gnd_b2",
            "GND",
            "B.Cu",
            [(2.75, 1.15), (2.83, 1.07), (8.725, 1.07), (8.725, 2.20), (9.35, 2.825), (9.35, 7.90), (8.80, 8.45), (8.40, 8.45)],
        )
    )

    # 4. USB_DP: J1.3 -> U2.3 (F.Cu)
    parts.extend(
        _polyline(
            f"{b}:rt_dp_f",
            "USB_DP",
            "F.Cu",
            [(4.365, 8.15), (4.365, 5.85), (4.615, 5.60), (6.3125, 5.60)],
        )
    )

    # 5. USB_DN: J1.4 -> V_DN_B -> B.Cu (between J3.3 & J3.2 at x=5.00) -> V_DN_T -> U2.1
    parts.extend(_polyline(f"{b}:rt_dn_f1", "USB_DN", "F.Cu", [(5.635, 8.15), (5.635, 7.055), (5.50, 6.92)]))
    parts.extend(_polyline(f"{b}:rt_dn_b", "USB_DN", "B.Cu", [(5.50, 6.92), (5.00, 6.42), (5.00, 3.75), (5.45, 3.30)]))
    parts.extend(_polyline(f"{b}:rt_dn_f2", "USB_DN", "F.Cu", [(5.45, 3.30), (5.85, 3.70), (6.3125, 3.70)]))

    # 6. USB_GND (STRICTLY ISOLATED FROM GND!): R1.1 -> V_UGND_T -> B.Cu J3.4 -> TP2 -> V_UGND_B -> J1.5
    parts.extend(_polyline(f"{b}:rt_ugnd_f1", "USB_GND", "F.Cu", [(6.05, 2.01), (6.26, 2.01), (6.55, 1.72)]))
    parts.extend(
        _polyline(
            f"{b}:rt_ugnd_b1",
            "USB_GND",
            "B.Cu",
            [(6.55, 1.72), (3.125, 1.72), (3.125, 5.55), (3.125, 7.50), (4.075, 8.45), (5.20, 8.45)],
        )
    )
    parts.extend(_polyline(f"{b}:rt_ugnd_b2", "USB_GND", "B.Cu", [(5.20, 8.45), (6.75, 8.45), (6.75, 6.93)]))
    parts.extend(_polyline(f"{b}:rt_ugnd_f2", "USB_GND", "F.Cu", [(6.75, 6.93), (6.905, 7.085), (6.905, 8.15)]))

    # 7. Net-(J3-Pad2): J3.2 -> B.Cu (east of V_DN_T) -> V_J3P2 -> F.Cu -> U2.6
    parts.extend(
        _polyline(
            f"{b}:rt_j3p2_b",
            "Net-(J3-Pad2)",
            "B.Cu",
            [(5.625, 5.55), (5.625, 4.30), (6.15, 3.775), (6.15, 3.20), (6.39, 2.96), (7.30, 2.96)],
        )
    )
    parts.extend(_polyline(f"{b}:rt_j3p2_f", "Net-(J3-Pad2)", "F.Cu", [(7.30, 2.96), (8.5875, 2.96), (8.5875, 3.70)]))

    # 8. Net-(J3-Pad3): J3.3 -> B.Cu (y=2.35 above V_DN_T & V_J3P2, x=7.91 west of J3.MPR) -> V_J3P3 -> F.Cu U2.4
    parts.extend(
        _polyline(
            f"{b}:rt_j3p3_b",
            "Net-(J3-Pad3)",
            "B.Cu",
            [(4.375, 5.55), (4.375, 2.35), (7.91, 2.35), (7.91, 4.05), (8.70, 4.84), (8.70, 6.55)],
        )
    )
    parts.extend(_polyline(f"{b}:rt_j3p3_f", "Net-(J3-Pad3)", "F.Cu", [(8.70, 6.55), (8.70, 5.7125), (8.5875, 5.60)]))

    # 9. +5V: J3.1 -> B.Cu -> V_5V -> F.Cu U2.5 + J1.6
    parts.extend(_polyline(f"{b}:rt_5v_b", "+5V", "B.Cu", [(6.875, 5.55), (6.875, 6.00), (7.425, 6.55), (7.65, 6.55)]))
    parts.extend(_polyline(f"{b}:rt_5v_f1", "+5V", "F.Cu", [(7.65, 6.55), (7.45, 6.35), (7.45, 4.65), (8.5875, 4.65)]))
    parts.extend(_polyline(f"{b}:rt_5v_f2", "+5V", "F.Cu", [(7.65, 6.55), (8.175, 7.075), (8.175, 8.15)]))

    # =========================================================================
    # FAB ANNOTATIONS & HONEST UNFABRICATED PROTOTYPE STAMPS
    # =========================================================================
    parts.append(_gr_text(f"{b}:fab_j1", "J1 6P", _wx(5.00), _wy(9.35), "F.Fab", size=0.36, thickness=0.07))
    parts.append(_gr_text(f"{b}:fab_u1", "DS28E07", _wx(2.69), _wy(3.15), "F.Fab", size=0.34, thickness=0.06))
    parts.append(_gr_text(f"{b}:fab_j2", "J2 T1 UGND", _wx(8.25), _wy(2.58), "F.Fab", size=0.30, thickness=0.05))

    # Full engineering & honesty markers on Cmts.User outside board outline
    cx = (X0 + X1) / 2.0
    parts.append(_gr_text(f"{b}:top_lbl", "PASSIVE-ID-BOARD 2L ROUTED POC (UNFABRICATED)", cx, Y0 - 1.5, "Cmts.User", size=0.65, thickness=0.11))
    comment_lines = [
        "RWC-H1A PASSIVE ID BOARD (T1/G1) | 10.0 x 10.0 mm | 2L 1.6 mm (0 mounting holes)",
        "UNFABRICATED PROTOTYPE — NOT YET BUILT (DRAFT 2L ROUTED POC; NO GERBER/PNP)",
        "T1 STYLUS: J2 PAD_TIP_T1 -> R1 0R -> USB_GND ONLY (STRICTLY ISOLATED FROM GND)",
        "G1 OPTIONAL: J3 GH1.25-4P (B.Cu, DNP on T1) + U2 USBLC6-2SC6 (F.Cu, DNP on T1)",
    ]
    for i, line in enumerate(comment_lines):
        parts.append(
            _gr_text(
                f"{b}:cmt_{i}",
                line,
                cx,
                Y1 + 3.8 + i * 2.4,
                "Cmts.User",
                size=0.80,
                thickness=0.13,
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
        default=board_dir / "passive-id-board.kicad_pcb",
        help="Output .kicad_pcb file path",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify existing output file matches deterministic generation without rewriting",
    )
    args = parser.parse_args(argv)

    content = build_passive_id_board()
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
