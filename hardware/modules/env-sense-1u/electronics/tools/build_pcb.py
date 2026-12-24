#!/usr/bin/env python3
"""Generate deterministic 2-layer routed KiCad 10 PCB for RWC-MOD-ENV-1U (1U BME688 Module).

Matches:
  - hardware/modules/env-sense-1u/electronics/env-sense-1u.kicad_sch (0e/0w ERC)
  - hardware/modules/env-sense-1u/electronics/exports/{bom-draft.csv,pinout.csv,netlist-draft.csv}
  - hardware/modules/env-sense-1u/cad/env_sense_1u.py (1U 20.0 x 20.0 x 1.60 mm FR-4 ENIG, R2.0 corners)
  - docs/specs/rwc-module-standard-v2-draft.zh.md (v2.0-draft.3: R-X3..R-X20, R-M1..R-M11)

Mechanical & electrical highlights:
  - Outline: 20.0 x 20.0 mm rounded rectangle (R = 2.00 mm matching env_sense_1u_shell.stl outer_r)
  - 6 NPTH mechanical holes:
      M1 (10.0, 3.8) Phi 6.20, M2 (10.0, 16.2) Phi 6.20 [R-X10 magnet holes],
      DP1 (17.0, 10.0) Phi 2.15, DP2 (3.0, 10.0) 3.90x3.30 oval slot [R-X15 dowels],
      MH1 (16.5, 3.5) Phi 3.20, MH2 (3.5, 16.5) Phi 3.20 [R-X17 M3 lock holes]
  - F.Cu (mating face): ONLY flush 2x4 pads P1 (RWC_V2_Pad_8P_B @ (10.0, 10.0)), ZERO via-in-pad (R-X7),
    direct low-Z DET (P1.2) -> GND (P1.5) bridge (R-M3)
  - B.Cu (inside 1U printed shell cavity): all 14 on-board SMD parts (U1, U2, D1, D2, D3, C1-C4, R1-R3, LED1, J1)
    strictly clear of perimeter walls (1.40 mm), corner ribs, Phi 8.70 mm magnet C-cradles, and all 6 holes
  - All 8 schematic nets routed on 2 layers (0.20-0.40 mm tracks, 0.55/0.30 mm vias)

STATUS: UNFABRICATED PROTOTYPE — NOT YET BUILT (ZERO GERBER / DRILL / PNP EMITTED).
Pure Python standard library and 100% deterministic.

Usage:
  python3 -B hardware/modules/env-sense-1u/electronics/tools/build_pcb.py
  python3 -B hardware/modules/env-sense-1u/electronics/tools/build_pcb.py --check
"""

from __future__ import annotations

import argparse
import math
import sys
import uuid
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE.parent
PCB_PATH = OUT_DIR / "env-sense-1u.kicad_pcb"

_UUID_NS = uuid.UUID("c4a9e3b2-7d51-48f0-b21e-6f91c4a82e05")

PAGE_W = 100.0
PAGE_H = 56.0
X0 = 40.0
Y0 = 8.0
W = 20.0
H = 20.0
CORNER_R = 2.0

NETS: tuple[tuple[int, str], ...] = (
    (0, ""),
    (1, "VBUS"),
    (2, "VBUS_PROT"),
    (3, "+3V3"),
    (4, "GND"),
    (5, "I2C_SDA"),
    (6, "I2C_SCL"),
    (7, "ID_1W"),
    (8, "LED_A"),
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
        '\t(generator "rwc_env_sense_1u_pcb")\n'
        '\t(generator_version "1.0")\n'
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


def _gr_line(key: str, x0: float, y0: float, x1: float, y1: float, layer: str, width: float = 0.12) -> str:
    return (
        "\t(gr_line\n"
        f"\t\t(start {_f(x0)} {_f(y0)})\n"
        f"\t\t(end {_f(x1)} {_f(y1)})\n"
        f"\t\t(stroke (width {_f(width)}) (type solid))\n"
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
    )


def _gr_arc(key: str, sx: float, sy: float, mx: float, my: float, ex: float, ey: float, layer: str, width: float = 0.12) -> str:
    return (
        "\t(gr_arc\n"
        f"\t\t(start {_f(sx)} {_f(sy)})\n"
        f"\t\t(mid {_f(mx)} {_f(my)})\n"
        f"\t\t(end {_f(ex)} {_f(ey)})\n"
        f"\t\t(stroke (width {_f(width)}) (type solid))\n"
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{_uid(key)}")\n'
        "\t)\n"
    )


def _gr_text(key: str, text: str, x: float, y: float, layer: str, size: float = 0.8, thickness: float = 0.15, angle: float = 0.0) -> str:
    mirror = " (justify mirror)" if layer.startswith("B.") else ""
    return (
        f'\t(gr_text "{_esc(text)}"\n'
        f"\t\t(at {_f(x)} {_f(y)} {_f(angle)})\n"
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{_uid(key)}")\n'
        f"\t\t(effects (font (size {_f(size)} {_f(size)}) (thickness {_f(thickness)})){mirror})\n"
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


def _fp_rect(key: str, x0: float, y0: float, x1: float, y1: float, layer: str, width: float = 0.08) -> str:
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


def _fp_circle(key: str, cx: float, cy: float, r: float, layer: str, width: float = 0.08, fill: str = "none") -> str:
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
    paste: bool = True,
    mask_margin: float | None = None,
) -> str:
    if side == "F.Cu":
        layers = '"F.Cu" "F.Paste" "F.Mask"' if paste else '"F.Cu" "F.Mask"'
    else:
        layers = '"B.Cu" "B.Paste" "B.Mask"' if paste else '"B.Cu" "B.Mask"'
    nid = NET_ID[net_name]
    net_s = f'\t\t\t(net {nid} "{_esc(net_name)}")\n' if nid != 0 else ""
    rr_s = f"\t\t\t(roundrect_rratio {_f(rratio)})\n" if (shape == "roundrect" and rratio is not None) else ""
    mm_s = f"\t\t\t(solder_mask_margin {_f(mask_margin)})\n" if mask_margin is not None else ""
    at_s = f"{_f(px)} {_f(py)} {_f(angle)}" if angle else f"{_f(px)} {_f(py)}"
    return (
        f'\t\t(pad "{_esc(pad_num)}" smd {shape}\n'
        f"\t\t\t(at {at_s})\n"
        f"\t\t\t(size {_f(sx)} {_f(sy)})\n"
        f"\t\t\t(layers {layers})\n"
        f"{net_s}"
        f"{rr_s}"
        f"{mm_s}"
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
    fab_box: tuple[float, float, float, float],
    crtyd_box: tuple[float, float, float, float],
    pads: list[tuple[str, str, float, float, float, float, str]],
    paste: bool = True,
    mask_margin: float | None = None,
    extra_graphics: list[str] | None = None,
) -> str:
    is_back = side == "B.Cu"
    fab_layer = "B.Fab" if is_back else "F.Fab"
    crtyd_layer = "B.CrtYd" if is_back else "F.CrtYd"
    silk_layer = "B.SilkS" if is_back else "F.SilkS"
    fp_short = fp_id.split(":", 1)[1] if ":" in fp_id else fp_id
    out = [
        f'\t(footprint "{_esc(fp_short)}"\n',
        f'\t\t(layer "{side}")\n',
        f'\t\t(uuid "{_uid(f"fp:{ref}")}")\n',
        f"\t\t(at {_f(_wx(lx))} {_f(_wy(ly))} {_f(angle)})\n",
        _fp_prop(f"fp:{ref}:ref", "Reference", ref, 0.0, 0.0, fab_layer, angle=angle, size=0.45, thickness=0.08, mirror=is_back),
        _fp_prop(f"fp:{ref}:val", "Value", value, 0.0, 0.60, fab_layer, angle=angle, size=0.35, thickness=0.06, hide=True, mirror=is_back),
        _fp_prop(f"fp:{ref}:fp_full", "Footprint", fp_id, 0.0, 0.0, fab_layer, angle=angle, size=0.35, thickness=0.06, hide=True, mirror=is_back),
        _fp_prop(f"fp:{ref}:ds", "Datasheet", "", 0.0, 0.0, silk_layer, hide=True, mirror=is_back),
        "\t\t(attr smd)\n",
        "\t\t(embedded_fonts no)\n",
        _fp_rect(f"fp:{ref}:fab", *fab_box, fab_layer, width=0.08),
        _fp_rect(f"fp:{ref}:crtyd", *crtyd_box, crtyd_layer, width=0.05),
    ]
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
                paste=paste,
                mask_margin=mask_margin,
            )
        )
    out.append("\t)\n")
    return "".join(out)


def _npth_hole(ref: str, label: str, lx: float, ly: float, dx: float, dy: float | None = None) -> str:
    """Emit mechanical NPTH round hole or oval slot (excluded from BOM/PnP)."""
    is_slot = dy is not None and abs(dy - dx) > 1e-4
    shape = "oval" if is_slot else "circle"
    sy = dy if dy is not None else dx
    drill_s = f"(drill oval {_f(dx)} {_f(sy)})" if is_slot else f"(drill {_f(dx)})"
    rx, ry = dx / 2.0, sy / 2.0
    return (
        f'\t(footprint "RWC_NPTH_{_esc(ref)}"\n'
        '\t\t(layer "F.Cu")\n'
        f'\t\t(uuid "{_uid(f"hole:{ref}")}")\n'
        f"\t\t(at {_f(_wx(lx))} {_f(_wy(ly))})\n"
        + _fp_prop(f"hole:{ref}:ref", "Reference", ref, 0.0, 0.0, "F.Fab", size=0.50, thickness=0.08)
        + _fp_prop(f"hole:{ref}:val", "Value", label, 0.0, ry + 0.55, "F.Fab", size=0.35, thickness=0.06, hide=True)
        + "\t\t(attr board_only exclude_from_pos_files exclude_from_bom)\n"
        + "\t\t(embedded_fonts no)\n"
        + (
            _fp_rect(f"hole:{ref}:fab", -rx, -ry, rx, ry, "F.Fab", width=0.08)
            if is_slot
            else _fp_circle(f"hole:{ref}:fab", 0.0, 0.0, rx, "F.Fab", width=0.08)
        )
        + f'\t\t(pad "" np_thru_hole {shape}\n'
        + "\t\t\t(at 0 0)\n"
        + f"\t\t\t(size {_f(dx)} {_f(sy)})\n"
        + f"\t\t\t{drill_s}\n"
        + '\t\t\t(layers "*.Cu" "*.Mask")\n'
        + f'\t\t\t(uuid "{_uid(f"hole:{ref}:pad")}")\n'
        + "\t\t)\n"
        + "\t)\n"
    )


def _segment(key: str, net_name: str, layer: str, lx0: float, ly0: float, lx1: float, ly1: float, width: float = 0.22) -> str:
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


def _via(key: str, net_name: str, lx: float, ly: float, size: float = 0.55, drill: float = 0.30) -> str:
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


def _polyline(prefix: str, net_name: str, layer: str, pts: list[tuple[float, float]], width: float = 0.22) -> list[str]:
    return [
        _segment(f"{prefix}:{idx}", net_name, layer, a[0], a[1], b[0], b[1], width=width)
        for idx, (a, b) in enumerate(zip(pts, pts[1:]))
    ]


def build_env_sense_pcb() -> str:
    b = "env-sense-1u"
    parts = [_header()]

    # =========================================================================
    # 1. Closed 20.0 x 20.0 mm R2.00 mm Rounded Board Outline (Edge.Cuts)
    # =========================================================================
    r = CORNER_R
    k = r * (1.0 - math.sqrt(0.5))
    # Straight edges
    for idx, (ax, ay, bx, by) in enumerate(
        [
            (r, 0.0, W - r, 0.0),
            (W, r, W, H - r),
            (W - r, H, r, H),
            (0.0, H - r, 0.0, r),
        ]
    ):
        parts.append(_gr_line(f"{b}:edge_{idx}", _wx(ax), _wy(ay), _wx(bx), _wy(by), "Edge.Cuts", width=0.12))
    # Four R2.00 corner arcs
    for idx, (sx, sy, mx, my, ex, ey) in enumerate(
        [
            (W - r, 0.0, W - k, k, W, r),           # Top-right
            (W, H - r, W - k, H - k, W - r, H),     # Bottom-right
            (r, H, k, H - k, 0.0, H - r),           # Bottom-left
            (0.0, r, k, k, r, 0.0),                 # Top-left
        ]
    ):
        parts.append(_gr_arc(f"{b}:arc_{idx}", _wx(sx), _wy(sy), _wx(mx), _wy(my), _wx(ex), _wy(ey), "Edge.Cuts", width=0.12))

    # =========================================================================
    # 2. Mechanical NPTH Holes (R-X10 Magnets, R-X15 Dowels, R-X17 M3 Locks)
    # =========================================================================
    parts.append(_npth_hole("M1", "MAG_S_6.20mm", 10.0, 3.8, 6.20))
    parts.append(_npth_hole("M2", "MAG_N_6.20mm", 10.0, 16.2, 6.20))
    parts.append(_npth_hole("DP1", "DOWEL_2.15mm", 17.0, 10.0, 2.15))
    parts.append(_npth_hole("DP2", "DOWEL_SLOT_3.9x3.3mm", 3.0, 10.0, 3.90, 3.30))
    parts.append(_npth_hole("MH1", "M3_LOCK_3.20mm", 16.5, 3.5, 3.20))
    parts.append(_npth_hole("MH2", "M3_LOCK_3.20mm", 3.5, 16.5, 3.20))

    # =========================================================================
    # 3. F.Cu (Mating Face): ONLY P1 2x4 Flush ENIG Pads (ZERO via-in-pad R-X7)
    # =========================================================================
    parts.append(
        _build_footprint(
            fp_id="RWC_EnvSense_1U:RWC_V2_Pad_8P_B",
            ref="P1",
            value="RWC_V2_8P_B",
            side="F.Cu",
            lx=10.00,
            ly=10.00,
            angle=0.0,
            fab_box=(-4.75, -2.25, 4.75, 2.25),
            crtyd_box=(-5.00, -2.50, 5.00, 2.50),
            pads=[
                ("1", "circle", 3.81, -1.27, 1.60, 1.60, "VBUS"),      # (13.81, 8.73)
                ("2", "circle", 1.27, -1.27, 1.00, 1.00, "GND"),       # (11.27, 8.73) DET
                ("3", "circle", -1.27, -1.27, 1.60, 1.60, "I2C_SDA"),  # (8.73, 8.73)
                ("4", "circle", -3.81, -1.27, 1.60, 1.60, "I2C_SCL"),  # (6.19, 8.73)
                ("5", "circle", 3.81, 1.27, 1.60, 1.60, "GND"),        # (13.81, 11.27)
                ("6", "circle", 1.27, 1.27, 1.60, 1.60, ""),           # (11.27, 11.27) AUX1 NC
                ("7", "circle", -1.27, 1.27, 1.60, 1.60, ""),          # (8.73, 11.27)  AUX2 NC
                ("8", "circle", -3.81, 1.27, 1.60, 1.60, "ID_1W"),     # (6.19, 11.27)
            ],
            paste=False,
            mask_margin=0.05,
        )
    )

    # =========================================================================
    # 4. B.Cu (Inside 1U Shell Cavity): All 14 On-Board SMD Footprints
    #    Every courtyard strictly clears 1.40 mm walls, corner ribs, Phi 8.70
    #    magnet C-cradles, and all 6 mechanical holes (0 overlaps).
    # =========================================================================

    # J1: 1x4 2.54 mm vertical SMD header @ (10.40, 10.00) -> pads at (14.21, 11.67, 9.13, 6.59)
    parts.append(
        _build_footprint(
            fp_id="RWC_EnvSense_1U:PinHeader_1x04_P2.54mm_Vertical_SMD",
            ref="J1",
            value="HDR_1x4_BME688",
            side="B.Cu",
            lx=10.40,
            ly=10.00,
            angle=0.0,
            fab_box=(-4.85, -1.10, 4.85, 1.10),
            crtyd_box=(-5.00, -1.35, 5.00, 1.35),
            pads=[
                ("1", "roundrect", 3.81, 0.0, 1.20, 1.80, "+3V3"),     # (14.21, 10.00)
                ("2", "roundrect", 1.27, 0.0, 1.20, 1.80, "GND"),      # (11.67, 10.00)
                ("3", "roundrect", -1.27, 0.0, 1.20, 1.80, "I2C_SDA"), # (9.13, 10.00)
                ("4", "roundrect", -3.81, 0.0, 1.20, 1.80, "I2C_SCL"), # (6.59, 10.00)
            ],
        )
    )

    # U2: DS28E07P+ TSOC-6 1-Wire EEPROM @ (3.55, 6.20), B.Cu mirrored: 1=GND(+1.48,-1.27), 2=ID_1W(+1.48,0)
    parts.append(
        _build_footprint(
            fp_id="Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm",
            ref="U2",
            value="DS28E07P+",
            side="B.Cu",
            lx=3.55,
            ly=6.20,
            angle=0.0,
            fab_box=(-1.88, -1.97, 1.88, 1.97),
            crtyd_box=(-2.07, -2.05, 2.07, 2.05),
            pads=[
                ("1", "roundrect", 1.48, -1.27, 1.00, 0.55, "GND"),    # (5.03, 4.93)
                ("2", "roundrect", 1.48, 0.00, 1.00, 0.55, "ID_1W"),   # (5.03, 6.20)
                ("3", "roundrect", 1.48, 1.27, 1.00, 0.55, ""),        # (5.03, 7.47)
                ("4", "roundrect", -1.48, 1.27, 1.00, 0.55, ""),       # (2.07, 7.47)
                ("5", "roundrect", -1.48, 0.00, 1.00, 0.55, ""),       # (2.07, 6.20)
                ("6", "roundrect", -1.48, -1.27, 1.00, 0.55, ""),      # (2.07, 4.93)
            ],
        )
    )

    # LED1: 0603 green indicator @ (4.65, 2.80), rot=90 -> 1=K(GND) @ (4.65, 3.55), 2=A(LED_A) @ (4.65, 2.05)
    parts.append(
        _build_footprint(
            fp_id="LED_SMD:LED_0603_1608Metric",
            ref="LED1",
            value="LED_GRN",
            side="B.Cu",
            lx=4.65,
            ly=2.80,
            angle=90.0,
            fab_box=(-0.80, -0.40, 0.80, 0.40),
            crtyd_box=(-1.30, -0.60, 1.30, 0.60),
            pads=[
                ("1", "roundrect", -0.75, 0.0, 0.80, 0.90, "GND"),     # (4.65, 3.55)
                ("2", "roundrect", 0.75, 0.0, 0.80, 0.90, "LED_A"),    # (4.65, 2.05)
            ],
        )
    )

    # R3: 1k 0402 @ (6.60, 8.05), rot=0 -> 1=+3V3 @ (7.08, 8.05), 2=LED_A @ (6.12, 8.05)
    parts.append(
        _build_footprint(
            fp_id="Resistor_SMD:R_0402_1005Metric",
            ref="R3",
            value="1k",
            side="B.Cu",
            lx=6.60,
            ly=8.05,
            angle=0.0,
            fab_box=(-0.50, -0.25, 0.50, 0.25),
            crtyd_box=(-0.88, -0.44, 0.88, 0.44),
            pads=[
                ("1", "roundrect", 0.48, 0.0, 0.54, 0.62, "+3V3"),     # (7.08, 8.05)
                ("2", "roundrect", -0.48, 0.0, 0.54, 0.62, "LED_A"),   # (6.12, 8.05)
            ],
        )
    )

    # D2: SMF6V0A 6.0 V TVS SOD-123F @ (16.45, 6.35) -> 1=K(VBUS) @ (15.00, 6.35), 2=A(GND) @ (17.90, 6.35)
    parts.append(
        _build_footprint(
            fp_id="Diode_SMD:D_SOD-123F",
            ref="D2",
            value="SMF6V0A",
            side="B.Cu",
            lx=16.45,
            ly=6.35,
            angle=0.0,
            fab_box=(-1.40, -0.90, 1.40, 0.90),
            crtyd_box=(-1.98, -1.00, 1.98, 1.00),
            pads=[
                ("1", "roundrect", -1.45, 0.0, 0.85, 1.15, "VBUS"),    # (15.00, 6.35)
                ("2", "roundrect", 1.45, 0.0, 0.85, 1.15, "GND"),      # (17.90, 6.35)
            ],
        )
    )

    # C1: 0.47uF 0402 pre-blocker cap @ (14.10, 8.05) -> 1=VBUS @ (14.58, 8.05), 2=GND @ (13.62, 8.05)
    parts.append(
        _build_footprint(
            fp_id="Capacitor_SMD:C_0402_1005Metric",
            ref="C1",
            value="0.47uF",
            side="B.Cu",
            lx=14.10,
            ly=8.05,
            angle=0.0,
            fab_box=(-0.50, -0.25, 0.50, 0.25),
            crtyd_box=(-0.88, -0.44, 0.88, 0.44),
            pads=[
                ("1", "roundrect", 0.48, 0.0, 0.54, 0.62, "VBUS"),     # (14.58, 8.05)
                ("2", "roundrect", -0.48, 0.0, 0.54, 0.62, "GND"),     # (13.62, 8.05)
            ],
        )
    )

    # C2: 10uF 0603 LDO output bulk cap @ (16.85, 8.05) -> 1=+3V3 @ (16.10, 8.05), 2=GND @ (17.60, 8.05)
    parts.append(
        _build_footprint(
            fp_id="Capacitor_SMD:C_0603_1608Metric",
            ref="C2",
            value="10uF",
            side="B.Cu",
            lx=16.85,
            ly=8.05,
            angle=0.0,
            fab_box=(-0.80, -0.40, 0.80, 0.40),
            crtyd_box=(-1.30, -0.60, 1.30, 0.60),
            pads=[
                ("1", "roundrect", -0.75, 0.0, 0.80, 0.90, "+3V3"),    # (16.10, 8.05)
                ("2", "roundrect", 0.75, 0.0, 0.80, 0.90, "GND"),      # (17.60, 8.05)
            ],
        )
    )

    # D1: MBR0520LT1G SOD-123 reverse-blocking Schottky @ (16.45, 12.30)
    #     2=A(VBUS) @ (14.95, 12.30), 1=K(VBUS_PROT) @ (17.95, 12.30)
    parts.append(
        _build_footprint(
            fp_id="Diode_SMD:D_SOD-123",
            ref="D1",
            value="MBR0520LT1G",
            side="B.Cu",
            lx=16.45,
            ly=12.30,
            angle=0.0,
            fab_box=(-1.33, -0.80, 1.33, 0.80),
            crtyd_box=(-2.03, -0.90, 2.03, 0.90),
            pads=[
                ("2", "roundrect", -1.50, 0.0, 0.85, 1.10, "VBUS"),      # (14.95, 12.30)
                ("1", "roundrect", 1.50, 0.0, 0.85, 1.10, "VBUS_PROT"),  # (17.95, 12.30)
            ],
        )
    )

    # C3: 1uF 0402 post-blocker LDO input cap @ (12.80, 11.95) -> 1=VBUS_PROT @ (13.28, 11.95), 2=GND @ (12.32, 11.95)
    parts.append(
        _build_footprint(
            fp_id="Capacitor_SMD:C_0402_1005Metric",
            ref="C3",
            value="1uF",
            side="B.Cu",
            lx=12.80,
            ly=11.95,
            angle=0.0,
            fab_box=(-0.50, -0.25, 0.50, 0.25),
            crtyd_box=(-0.88, -0.44, 0.88, 0.44),
            pads=[
                ("1", "roundrect", 0.48, 0.0, 0.54, 0.62, "VBUS_PROT"), # (13.28, 11.95)
                ("2", "roundrect", -0.48, 0.0, 0.54, 0.62, "GND"),      # (12.32, 11.95)
            ],
        )
    )

    # U1: LP2985-33DBVR SOT-23-5 @ (16.60, 14.80), B.Cu mirrored:
    #     1=IN (+1.20,-0.95), 2=GND (+1.20,0), 3=ON/OFF (+1.20,+0.95), 4=BYPASS NC (-1.20,+0.95), 5=OUT (-1.20,-0.95)
    parts.append(
        _build_footprint(
            fp_id="Package_TO_SOT_SMD:SOT-23-5",
            ref="U1",
            value="LP2985-33DBVR",
            side="B.Cu",
            lx=16.60,
            ly=14.80,
            angle=0.0,
            fab_box=(-0.80, -1.45, 0.80, 1.45),
            crtyd_box=(-1.80, -1.55, 1.80, 1.55),
            pads=[
                ("1", "roundrect", 1.20, -0.95, 0.95, 0.58, "VBUS_PROT"),  # (17.80, 13.85)
                ("2", "roundrect", 1.20, 0.00, 0.95, 0.58, "GND"),         # (17.80, 14.80)
                ("3", "roundrect", 1.20, 0.95, 0.95, 0.58, "VBUS_PROT"),   # (17.80, 15.75)
                ("4", "roundrect", -1.20, 0.95, 0.95, 0.58, ""),           # (15.40, 15.75) NC
                ("5", "roundrect", -1.20, -0.95, 0.95, 0.58, "+3V3"),      # (15.40, 13.85)
            ],
        )
    )

    # C4: 1uF 0402 LDO output HF cap @ (15.45, 17.35), rot=90 -> 1=+3V3 @ (15.45, 16.87), 2=GND @ (15.45, 17.83)
    parts.append(
        _build_footprint(
            fp_id="Capacitor_SMD:C_0402_1005Metric",
            ref="C4",
            value="1uF",
            side="B.Cu",
            lx=15.45,
            ly=17.35,
            angle=90.0,
            fab_box=(-0.50, -0.25, 0.50, 0.25),
            crtyd_box=(-0.88, -0.44, 0.88, 0.44),
            pads=[
                ("1", "roundrect", 0.48, 0.0, 0.54, 0.62, "+3V3"),     # (15.45, 16.87)
                ("2", "roundrect", -0.48, 0.0, 0.54, 0.62, "GND"),     # (15.45, 17.83)
            ],
        )
    )

    # D3: TPD4E05U06DQAR USON-10 @ (2.35, 13.35), rot=270 on B.Cu:
    #     Right col (x=2.80): 5=NC (12.35), 4=ID (12.85), 3=GND (13.35), 2=SCL (13.85), 1=SDA (14.35)
    #     Left col  (x=1.90): 6=NC (12.35), 7=NC (12.85), 8=GND (13.35), 9=NC (13.85), 10=NC (14.35)
    #     Note: KiCad rot=270 maps local (px, py) -> (lx - py, ly + px)
    parts.append(
        _build_footprint(
            fp_id="Package_SON:USON-10_2.5x1.0mm_P0.5mm",
            ref="D3",
            value="TPD4E05U06DQAR",
            side="B.Cu",
            lx=2.35,
            ly=13.35,
            angle=270.0,
            fab_box=(-1.25, -0.50, 1.25, 0.50),
            crtyd_box=(-1.40, -0.85, 1.40, 0.85),
            pads=[
                ("1", "roundrect", 1.00, -0.45, 0.25, 0.50, "I2C_SDA"),   # rot270 -> (2.80, 14.35)
                ("2", "roundrect", 0.50, -0.45, 0.25, 0.50, "I2C_SCL"),   # rot270 -> (2.80, 13.85)
                ("3", "roundrect", 0.00, -0.45, 0.25, 0.50, "GND"),       # rot270 -> (2.80, 13.35)
                ("4", "roundrect", -0.50, -0.45, 0.25, 0.50, "ID_1W"),    # rot270 -> (2.80, 12.85)
                ("5", "roundrect", -1.00, -0.45, 0.25, 0.50, ""),         # rot270 -> (2.80, 12.35)
                ("6", "roundrect", -1.00, 0.45, 0.25, 0.50, ""),          # rot270 -> (1.90, 12.35)
                ("7", "roundrect", -0.50, 0.45, 0.25, 0.50, ""),          # rot270 -> (1.90, 12.85)
                ("8", "roundrect", 0.00, 0.45, 0.25, 0.50, "GND"),        # rot270 -> (1.90, 13.35)
                ("9", "roundrect", 0.50, 0.45, 0.25, 0.50, ""),           # rot270 -> (1.90, 13.85)
                ("10", "roundrect", 1.00, 0.45, 0.25, 0.50, ""),          # rot270 -> (1.90, 14.35)
            ],
        )
    )

    # R1: 4.7k 0402 I2C SDA pull-up @ (6.95, 11.95), rot=0 -> 1=+3V3 @ (6.47, 11.95), 2=I2C_SDA @ (7.43, 11.95)
    parts.append(
        _build_footprint(
            fp_id="Resistor_SMD:R_0402_1005Metric",
            ref="R1",
            value="4.7k",
            side="B.Cu",
            lx=6.95,
            ly=11.95,
            angle=0.0,
            fab_box=(-0.50, -0.25, 0.50, 0.25),
            crtyd_box=(-0.88, -0.44, 0.88, 0.44),
            pads=[
                ("1", "roundrect", -0.48, 0.0, 0.54, 0.62, "+3V3"),      # (6.47, 11.95)
                ("2", "roundrect", 0.48, 0.0, 0.54, 0.62, "I2C_SDA"),    # (7.43, 11.95)
            ],
        )
    )

    # R2: 4.7k 0402 I2C SCL pull-up @ (5.45, 13.60), rot=90 -> 1=+3V3 @ (5.45, 13.12), 2=I2C_SCL @ (5.45, 14.08)
    parts.append(
        _build_footprint(
            fp_id="Resistor_SMD:R_0402_1005Metric",
            ref="R2",
            value="4.7k",
            side="B.Cu",
            lx=5.45,
            ly=13.60,
            angle=90.0,
            fab_box=(-0.50, -0.25, 0.50, 0.25),
            crtyd_box=(-0.88, -0.44, 0.88, 0.44),
            pads=[
                ("1", "roundrect", 0.48, 0.0, 0.54, 0.62, "+3V3"),       # (5.45, 13.12)
                ("2", "roundrect", -0.48, 0.0, 0.54, 0.62, "I2C_SCL"),   # (5.45, 14.08)
            ],
        )
    )

    # =========================================================================
    # 5. 2-LAYER ROUTING (ALL 8 SCHEMATIC NETS — >= 0.20 mm TRACKS, ZERO VIA-IN-PAD!)
    # =========================================================================
    vias: list[tuple[str, str, float, float]] = [
        ("v_vbus", "VBUS", 15.25, 7.60),         # Fan-out up-right from P1.1 (13.81, 8.73)
        ("v_vbus_d1", "VBUS", 15.55, 11.20),     # Drop VBUS to D1.2 (14.95, 12.30) without crossing B.Cu +3V3
        ("v_gnd_p1", "GND", 12.94, 10.00),       # Open gap between J1.1 & J1.2
        ("v_gnd_c1", "GND", 13.10, 7.25),        # Stitch C1.2 (13.62, 8.05) to F.Cu GND
        ("v_gnd_r", "GND", 18.90, 14.80),        # East GND stitch near U1.2/D2/C2/C4
        ("v_gnd_ul", "GND", 3.90, 4.10),         # Northwest GND stitch near U2.1 & LED1.1
        ("v_gnd_m", "GND", 6.45, 13.75),         # South-mid GND hop from B.Cu to F.Cu -> D3.8/D3.3
        ("v_gnd_l", "GND", 1.15, 13.35),         # Landing west of D3.8 (1.90, 13.35)
        ("v_sda", "I2C_SDA", 10.30, 10.00),      # Open gap between J1.2 & J1.3
        ("v_sda_l", "I2C_SDA", 4.10, 14.45),     # Landing east of D3.1 (2.80, 14.35), >=0.26 mm clear of MH2 & >=0.22 mm clear of SCL
        ("v_scl_j1", "I2C_SCL", 5.80, 10.00),    # Left of J1.4 (6.59, 10.00), 1.33 mm clear of P1.4/8, 0.575 mm clear of DP2
        ("v_id_d3", "ID_1W", 3.95, 12.85),       # Landing east of D3.4 (2.80, 12.85), 0.70 mm clear of scl_b2/R2
        ("v_id_u2", "ID_1W", 5.85, 6.20),        # Landing right of U2.2 (5.03, 6.20)
        ("v_vp_a", "VBUS_PROT", 16.55, 13.15),   # VBUS_PROT F.Cu bridge east (between D1 & U1)
        ("v_vp_b", "VBUS_PROT", 13.28, 13.25),   # VBUS_PROT F.Cu bridge west (below C3.1)
    ]
    for vkey, vnet, vx, vy in vias:
        parts.append(_via(f"{b}:{vkey}", vnet, vx, vy))

    # --- 1. VBUS (0.30 mm): P1.1 -> v_vbus & v_vbus_d1 (F.Cu); B.Cu -> C1.1, D2.1, D1.2
    parts.extend(
        _polyline(
            f"{b}:vbus_f1", "VBUS", "F.Cu",
            [(13.81, 8.73), (14.12, 8.73), (15.25, 7.60)],
            width=0.30,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:vbus_f2", "VBUS", "F.Cu",
            [(13.81, 8.73), (15.30, 8.73), (15.30, 10.95), (15.55, 11.20)],
            width=0.30,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:vbus_b1", "VBUS", "B.Cu",
            [(15.25, 7.60), (14.80, 8.05), (14.58, 8.05)],
            width=0.30,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:vbus_b2", "VBUS", "B.Cu",
            [(15.25, 7.60), (15.00, 7.35), (15.00, 6.35)],
            width=0.30,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:vbus_b3", "VBUS", "B.Cu",
            [(15.55, 11.20), (15.55, 11.70), (14.95, 12.30)],
            width=0.30,
        )
    )

    # --- 2. VBUS_PROT (0.25 mm): D1.1 -> U1.1 -> U1.3 & v_vp_a (B.Cu); F.Cu -> v_vp_b -> C3.1
    parts.extend(
        _polyline(
            f"{b}:vp_b1", "VBUS_PROT", "B.Cu",
            [(17.95, 12.30), (17.95, 13.70), (17.80, 13.85)],
            width=0.25,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:vp_b2", "VBUS_PROT", "B.Cu",
            [(17.80, 13.85), (16.65, 13.85), (16.65, 15.75), (17.80, 15.75)],
            width=0.22,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:vp_b3", "VBUS_PROT", "B.Cu",
            [(17.80, 13.85), (16.65, 13.85), (16.55, 13.75), (16.55, 13.15)],
            width=0.22,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:vp_f", "VBUS_PROT", "F.Cu",
            [(16.55, 13.15), (13.38, 13.15), (13.28, 13.25)],
            width=0.22,
        )
    )
    parts.extend(_polyline(f"{b}:vp_b4", "VBUS_PROT", "B.Cu", [(13.28, 13.25), (13.28, 11.95)], width=0.22))

    # --- 3. +3V3 (0.22-0.25 mm): 100% pure B.Cu tree (ZERO vias!)
    parts.extend(
        _polyline(
            f"{b}:3v3_b1", "+3V3", "B.Cu",
            [(15.40, 13.85), (14.15, 13.85), (14.15, 16.00), (15.02, 16.87), (15.45, 16.87)],
            width=0.22,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:3v3_b2", "+3V3", "B.Cu",
            [(15.40, 13.85), (14.05, 13.85), (14.05, 10.16), (14.21, 10.00)],
            width=0.25,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:3v3_b3", "+3V3", "B.Cu",
            [(14.21, 10.00), (14.21, 9.15), (15.00, 9.15), (16.10, 8.05)],
            width=0.22,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:3v3_b_top", "+3V3", "B.Cu",
            [(14.21, 10.00), (14.21, 8.78), (7.81, 8.78), (7.08, 8.05)],
            width=0.22,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:3v3_b_drop", "+3V3", "B.Cu",
            [(7.86, 8.78), (7.86, 11.26), (6.47, 11.26), (6.47, 11.95), (6.47, 13.12), (5.45, 13.12)],
            width=0.22,
        )
    )

    # --- 4. GND (0.20-0.35 mm):
    parts.extend(
        _polyline(
            f"{b}:gnd_f_det", "GND", "F.Cu",
            [(11.27, 8.73), (12.54, 10.00), (13.81, 11.27)],
            width=0.35,
        )
    )
    parts.extend(_polyline(f"{b}:gnd_f_vp1", "GND", "F.Cu", [(12.54, 10.00), (12.94, 10.00)], width=0.30))
    parts.extend(
        _polyline(
            f"{b}:gnd_f_e", "GND", "F.Cu",
            [(13.81, 11.27), (14.69, 12.15), (18.90, 12.15), (18.90, 14.80)],
            width=0.25,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:gnd_f_c1", "GND", "F.Cu",
            [(11.27, 8.73), (11.27, 7.45), (12.90, 7.45), (13.10, 7.25)],
            width=0.22,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:gnd_f_nw", "GND", "F.Cu",
            [(11.27, 7.45), (8.25, 7.45), (4.90, 4.10), (3.90, 4.10)],
            width=0.22,
        )
    )
    # B.Cu GND:
    parts.extend(_polyline(f"{b}:gnd_b_j1", "GND", "B.Cu", [(12.94, 10.00), (11.67, 10.00)], width=0.28))
    parts.extend(
        _polyline(
            f"{b}:gnd_b_c1", "GND", "B.Cu",
            [(13.10, 7.25), (13.62, 7.77), (13.62, 8.05)],
            width=0.22,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:gnd_b_c3", "GND", "B.Cu",
            [(12.94, 10.00), (12.94, 11.33), (12.32, 11.95)],
            width=0.22,
        )
    )
    # B.Cu GND highway from C3.2 (12.32, 11.95) across y=12.65 -> v_gnd_m (6.45, 13.75) -> F.Cu -> v_gnd_l (1.15, 13.35) -> D3.8/D3.3
    parts.extend(
        _polyline(
            f"{b}:gnd_b_sw", "GND", "B.Cu",
            [(12.32, 11.95), (12.32, 12.65), (7.55, 12.65), (6.45, 13.75)],
            width=0.20,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:gnd_f_sw", "GND", "F.Cu",
            [(6.45, 13.75), (3.90, 13.75), (3.50, 13.35), (1.15, 13.35)],
            width=0.20,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:gnd_b_d3", "GND", "B.Cu",
            [(1.15, 13.35), (1.90, 13.35), (2.80, 13.35)],
            width=0.20,
        )
    )
    parts.extend(_polyline(f"{b}:gnd_b_u1", "GND", "B.Cu", [(18.90, 14.80), (17.80, 14.80)], width=0.25))
    parts.extend(
        _polyline(
            f"{b}:gnd_b_c4", "GND", "B.Cu",
            [(18.90, 14.80), (18.90, 16.55), (17.62, 17.83), (15.45, 17.83)],
            width=0.22,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:gnd_b_c2d2", "GND", "B.Cu",
            [(18.90, 14.80), (19.35, 14.35), (19.35, 8.55), (18.85, 8.05), (17.60, 8.05), (17.90, 7.75), (17.90, 6.35)],
            width=0.22,
        )
    )
    parts.extend(_polyline(f"{b}:gnd_b_led", "GND", "B.Cu", [(3.90, 4.10), (4.65, 3.55)], width=0.20))
    parts.extend(_polyline(f"{b}:gnd_b_u2", "GND", "B.Cu", [(3.90, 4.10), (4.20, 4.10), (5.03, 4.93)], width=0.20))

    # --- 5. I2C_SDA (0.20 mm):
    #     F.Cu: P1.3 -> v_sda (10.30, 10.00) -> down between P1.6/7 -> y=12.50 -> v_sda_l (3.95, 14.35)
    #     B.Cu: v_sda -> J1.3 -> R1.2; v_sda_l -> D3.1 (2.80, 14.35)
    parts.extend(
        _polyline(
            f"{b}:sda_f1", "I2C_SDA", "F.Cu",
            [(8.73, 8.73), (10.00, 10.00), (10.30, 10.00)],
            width=0.20,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:sda_f2", "I2C_SDA", "F.Cu",
            [(10.00, 10.00), (10.00, 12.50), (8.65, 12.50), (6.70, 14.45), (4.10, 14.45)],
            width=0.20,
        )
    )
    parts.extend(_polyline(f"{b}:sda_b1", "I2C_SDA", "B.Cu", [(10.30, 10.00), (9.13, 10.00)], width=0.20))
    parts.extend(
        _polyline(
            f"{b}:sda_b2", "I2C_SDA", "B.Cu",
            [(9.13, 10.00), (9.13, 11.45), (8.63, 11.95), (7.43, 11.95)],
            width=0.20,
        )
    )
    parts.extend(_polyline(f"{b}:sda_b3", "I2C_SDA", "B.Cu", [(4.10, 14.45), (3.50, 14.45), (3.40, 14.35), (2.80, 14.35)], width=0.20))

    # --- 6. I2C_SCL (0.20 mm): P1.4 -> v_scl_j1 (5.80, 10.00) (F.Cu);
    #     B.Cu: v_scl_j1 -> J1.4 (6.59, 10.00) -> down at x=4.65 -> D3.2 (2.80, 13.85) & R2.2 (5.45, 14.08)
    parts.extend(
        _polyline(
            f"{b}:scl_f", "I2C_SCL", "F.Cu",
            [(6.19, 8.73), (5.80, 9.12), (5.80, 10.00)],
            width=0.20,
        )
    )
    parts.extend(_polyline(f"{b}:scl_b1", "I2C_SCL", "B.Cu", [(5.80, 10.00), (6.59, 10.00)], width=0.20))
    parts.extend(
        _polyline(
            f"{b}:scl_b2", "I2C_SCL", "B.Cu",
            [(5.80, 10.00), (5.80, 12.15), (4.65, 12.15), (4.65, 13.85), (2.80, 13.85)],
            width=0.20,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:scl_b3", "I2C_SCL", "B.Cu",
            [(4.65, 13.85), (4.88, 14.08), (5.45, 14.08)],
            width=0.20,
        )
    )

    # --- 7. ID_1W (0.20 mm):
    #     F.Cu: P1.8 (6.19, 11.27) -> v_id_d3 (3.95, 12.85) AND P1.8 -> x=7.46 -> v_id_u2 (5.85, 6.20)
    #     B.Cu: v_id_u2 -> U2.2 (5.03, 6.20); v_id_d3 -> D3.4 (2.80, 12.85)
    parts.extend(
        _polyline(
            f"{b}:id_f1", "ID_1W", "F.Cu",
            [(6.19, 11.27), (4.61, 12.85), (3.95, 12.85)],
            width=0.20,
        )
    )
    parts.extend(
        _polyline(
            f"{b}:id_f2", "ID_1W", "F.Cu",
            [(6.19, 11.27), (7.46, 10.00), (7.46, 7.60), (6.06, 6.20), (5.85, 6.20)],
            width=0.20,
        )
    )
    parts.extend(_polyline(f"{b}:id_b1", "ID_1W", "B.Cu", [(5.85, 6.20), (5.03, 6.20)], width=0.20))
    parts.extend(_polyline(f"{b}:id_b2", "ID_1W", "B.Cu", [(3.95, 12.85), (2.80, 12.85)], width=0.20))

    # --- 8. LED_A (0.20 mm): R3.2 (6.12, 8.05) -> LED1.2 (4.65, 2.05) on B.Cu
    parts.extend(
        _polyline(
            f"{b}:leda_b", "LED_A", "B.Cu",
            [(6.12, 8.05), (6.45, 7.72), (6.45, 2.65), (5.85, 2.05), (4.65, 2.05)],
            width=0.20,
        )
    )

    # =========================================================================
    # 6. Honest Unfabricated Prototype Labels (Cmts.User + F.SilkS)
    # =========================================================================
    parts.append(_gr_text(f"{b}:silk_top", "ENV-1U", _wx(3.80), _wy(1.60), "F.SilkS", size=0.80, thickness=0.15))
    parts.append(_gr_text(f"{b}:silk_bot", "UNFAB", _wx(16.20), _wy(18.40), "F.SilkS", size=0.80, thickness=0.15))

    # Notes outside board on Cmts.User
    parts.append(
        _gr_text(
            f"{b}:note_1",
            "RWC-MOD-ENV-1U (1U 20.0 x 20.0 x 1.60 mm 2L FR-4 ENIG, R2.00 corners)",
            _wx(10.0),
            _wy(24.0),
            "Cmts.User",
            size=1.1,
            thickness=0.18,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:note_2",
            "UNFABRICATED PROTOTYPE — NOT YET BUILT (Maturity <= Level 2; ZERO Gerber/drill/PnP)",
            _wx(10.0),
            _wy(27.0),
            "Cmts.User",
            size=1.1,
            thickness=0.18,
        )
    )
    parts.append(
        _gr_text(
            f"{b}:note_3",
            "F.Cu: P1 flush 2x4 pads ONLY (no via-in-pad R-X7) | B.Cu: 14 SMD parts inside 1U shell cavity",
            _wx(10.0),
            _wy(30.0),
            "Cmts.User",
            size=1.0,
            thickness=0.15,
        )
    )

    parts.append(")\n")
    return "".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify committed PCB matches deterministic generator")
    args = parser.parse_args(argv)

    text = build_env_sense_pcb()
    if args.check:
        if not PCB_PATH.exists():
            print(f"MISSING: {PCB_PATH}", file=sys.stderr)
            return 1
        if PCB_PATH.read_text(encoding="utf-8") != text:
            print(f"MISMATCH: {PCB_PATH}", file=sys.stderr)
            return 1
        print(f"env-sense-1u pcb --check PASS ({len(text)} bytes)")
        return 0

    PCB_PATH.write_text(text, encoding="utf-8", newline="\n")
    print(f"Generated {PCB_PATH} ({len(text)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
