#!/usr/bin/env python3
"""Code-first PCB Courtyard, Placement, Netlist & Routing Verifier for RWC-H1A Electronics.

Pure Python 3 standard library (zero third-party dependencies; CI-ready without KiCad).
Pass `--kicad` to additionally invoke live `kicad-cli pcb drc --severity-all` in an
isolated temporary directory (leaving zero `.kicad_prl` sidecars in the repository).

Audits all 11 H1A boards across all 10 electronics projects:
  - Honest board-status classification:
      * 2/11 (`passive-id-board` 2L + `port-board-a` 4L 2oz): `routed_poc_unfabricated`
        (UNFABRICATED PROTOTYPE — NOT YET BUILT, 0 Gerber/drill/PnP files).
      * 9/11 (all other boards, incl. `port-board-b`): `unrouted_mechanical_template`
        (strictly 0 tracks, 0 vias, 0 zones, 0 arcs, only net 0).
  - On placed/routed boards (`passive-id-board`, `port-board-a`):
      1. BOM <-> Footprint parity (every non-DNP BOM refdes + every schematic instance
         from `exports/pinout.csv` [sheet-filtered on multi-board projects] placed with
         matching pad counts & net bindings).
      2. Courtyard collision & board-edge clearance (`F.CrtYd` / `B.CrtYd` rectangular or
         true circular radial clearance: 0 same-side electrical overlaps, >= 0.25 mm inside
         `Edge.Cuts`).
      3. Pure-stdlib 2L/4L copper connectivity & netlist parity against `exports/netlist-draft.csv`
         (every net has 1 connected component across pads/THT barrels/segments/vias — 0 ratlines).
      4. Safety/isolation & power-stackup invariants:
         - `passive-id-board`: `USB_GND` / `J2` (`PAD_TIP_T1`) isolated from power `GND`.
         - `port-board-a`: `A_USB_GND` isolated from `A_GND` across all 4 layers + genuine 4L 2oz
           power stackup (`In2.Cu` `A_12V` >= 2.5 mm & `A_5V` >= 1.0 mm, `In1.Cu` `A_GND` >= 2.5 mm,
           multi-via `0.80/0.40 mm` power stitching arrays).
      5. Optional `--kicad`: live `kicad-cli pcb drc --severity-all` = 0 errors, 0 warnings,
         0 unconnected.

Usage:
  python3 -B hardware/humanoid-a/electronics/pcb_placement_check.py --check
  python3 -B hardware/humanoid-a/electronics/pcb_placement_check.py --check --kicad
  python3 -B hardware/humanoid-a/electronics/pcb_placement_check.py --check --json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
SCHEMA_ID = "rwc.pcb_placement_check.v1"

MIN_COURTYARD_EDGE_CLEARANCE_MM = 0.25
MIN_TRACK_WIDTH_MM = 0.20
MIN_VIA_SIZE_MM = 0.60
MIN_VIA_DRILL_MM = 0.30

# Canonical 11-board registry: (board_dir, stem, expected_status)
BOARD_REGISTRY: tuple[tuple[str, str, str], ...] = (
    ("port-boards-ab", "port-board-a", "routed_poc_unfabricated"),
    ("port-boards-ab", "port-board-b", "unrouted_mechanical_template"),
    ("core-board-h", "core-board-h", "unrouted_mechanical_template"),
    ("power-board", "power-board", "unrouted_mechanical_template"),
    ("arm-board", "arm-board", "unrouted_mechanical_template"),
    ("guard-board", "guard-board", "unrouted_mechanical_template"),
    ("head-board", "head-board", "unrouted_mechanical_template"),
    ("base-board-a", "base-board-a", "unrouted_mechanical_template"),
    ("hand-p1-board", "hand-p1-board", "unrouted_mechanical_template"),
    ("hand-v1-board", "hand-v1-board", "unrouted_mechanical_template"),
    ("passive-id-board", "passive-id-board", "routed_poc_unfabricated"),
)

# Sheet filter for multi-board KiCad projects sharing exports/*.csv
MULTI_BOARD_SHEET_FILTER: dict[str, str] = {
    "port-board-a": "/A_Side_Host_Board",
}


def parse_sexp(text: str) -> list[Any]:
    """Minimal deterministic KiCad S-expression parser."""
    tokens: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c in "()":
            tokens.append(c)
            i += 1
        elif c == '"':
            j = i + 1
            buf: list[str] = []
            while j < n:
                ch = text[j]
                if ch == "\\" and j + 1 < n:
                    nxt = text[j + 1]
                    buf.append("\n" if nxt == "n" else nxt)
                    j += 2
                elif ch == '"':
                    break
                else:
                    buf.append(ch)
                    j += 1
            if j >= n or text[j] != '"':
                raise ValueError("Unterminated string literal in S-expression")
            tokens.append('"' + "".join(buf) + '"')
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in ' \t\r\n()"':
                j += 1
            tokens.append(text[i:j])
            i = j

    stack: list[list[Any]] = [[]]
    for tok in tokens:
        if tok == "(":
            node: list[Any] = []
            stack[-1].append(node)
            stack.append(node)
        elif tok == ")":
            if len(stack) <= 1:
                raise ValueError("Unbalanced ')' in S-expression")
            stack.pop()
        elif tok.startswith('"') and tok.endswith('"'):
            stack[-1].append(tok[1:-1])
        else:
            stack[-1].append(tok)
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError("Malformed top-level S-expression")
    return stack[0][0]


def child_nodes(node: list[Any], tag: str) -> list[list[Any]]:
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == tag]


def first_child(node: list[Any], tag: str) -> list[Any] | None:
    for c in node[1:]:
        if isinstance(c, list) and c and c[0] == tag:
            return c
    return None


def _fp_property(fp: list[Any], prop_name: str) -> str | None:
    for p in child_nodes(fp, "property"):
        if len(p) >= 3 and str(p[1]) == prop_name:
            return str(p[2])
    return None


def _transform_pt(cx: float, cy: float, angle_deg: float, lx: float, ly: float) -> tuple[float, float]:
    """KiCad PCB Y-down CCW rotation transform for footprint-local coordinates."""
    rad = math.radians(angle_deg)
    ca = math.cos(rad)
    sa = math.sin(rad)
    return (cx + lx * ca + ly * sa, cy - lx * sa + ly * ca)


def _edge_cuts_circle(ast: list[Any]) -> tuple[float, float, float] | None:
    circles = [
        gc
        for gc in child_nodes(ast, "gr_circle")
        if (first_child(gc, "layer") or ["", ""])[1] == "Edge.Cuts"
    ]
    if len(circles) != 1:
        return None
    c, e = first_child(circles[0], "center"), first_child(circles[0], "end")
    if not (c and e):
        return None
    cx, cy = float(c[1]), float(c[2])
    return (cx, cy, math.hypot(float(e[1]) - cx, float(e[2]) - cy))


def _edge_cuts_bbox(ast: list[Any]) -> tuple[float, float, float, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for gl in child_nodes(ast, "gr_line"):
        ly = first_child(gl, "layer")
        if ly and ly[1] == "Edge.Cuts":
            s, e = first_child(gl, "start"), first_child(gl, "end")
            if s and e:
                xs.extend((float(s[1]), float(e[1])))
                ys.extend((float(s[2]), float(e[2])))
    for gr in child_nodes(ast, "gr_rect"):
        ly = first_child(gr, "layer")
        if ly and ly[1] == "Edge.Cuts":
            s, e = first_child(gr, "start"), first_child(gr, "end")
            if s and e:
                xs.extend((float(s[1]), float(e[1])))
                ys.extend((float(s[2]), float(e[2])))
    for gc in child_nodes(ast, "gr_circle"):
        ly = first_child(gc, "layer")
        if ly and ly[1] == "Edge.Cuts":
            c, e = first_child(gc, "center"), first_child(gc, "end")
            if c and e:
                cx, cy = float(c[1]), float(c[2])
                r = math.hypot(float(e[1]) - cx, float(e[2]) - cy)
                xs.extend((cx - r, cx + r))
                ys.extend((cy - r, cy + r))
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _extract_courtyard_bbox(
    fp: list[Any],
    cx: float,
    cy: float,
    angle: float,
    crtyd_layer: str,
) -> tuple[float, float, float, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for rnode in child_nodes(fp, "fp_rect"):
        ly = first_child(rnode, "layer")
        if ly and ly[1] == crtyd_layer:
            s, e = first_child(rnode, "start"), first_child(rnode, "end")
            if s and e:
                ax, ay, bx, by = float(s[1]), float(s[2]), float(e[1]), float(e[2])
                for lx, ly_pt in ((ax, ay), (bx, ay), (bx, by), (ax, by)):
                    wx, wy = _transform_pt(cx, cy, angle, lx, ly_pt)
                    xs.append(wx)
                    ys.append(wy)
    for lnode in child_nodes(fp, "fp_line"):
        ly = first_child(lnode, "layer")
        if ly and ly[1] == crtyd_layer:
            s, e = first_child(lnode, "start"), first_child(lnode, "end")
            if s and e:
                for node_pt in (s, e):
                    wx, wy = _transform_pt(cx, cy, angle, float(node_pt[1]), float(node_pt[2]))
                    xs.append(wx)
                    ys.append(wy)
    for cnode in child_nodes(fp, "fp_circle"):
        ly = first_child(cnode, "layer")
        if ly and ly[1] == crtyd_layer:
            c, e = first_child(cnode, "center"), first_child(cnode, "end")
            if c and e:
                lcx, lcy = float(c[1]), float(c[2])
                r = math.hypot(float(e[1]) - lcx, float(e[2]) - lcy)
                wcx, wcy = _transform_pt(cx, cy, angle, lcx, lcy)
                xs.extend((wcx - r, wcx + r))
                ys.extend((wcy - r, wcy + r))
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _pt_in_pad(px: float, py: float, pad: dict[str, Any], tol: float = 0.03) -> bool:
    dx = px - pad["wx"]
    dy = py - pad["wy"]
    if pad["shape"] == "circle":
        return math.hypot(dx, dy) <= 0.5 * max(pad["sx"], pad["sy"]) + tol
    rad = math.radians(-pad["pad_angle"])
    ca, sa = math.cos(rad), math.sin(rad)
    rx = dx * ca + dy * sa
    ry = -dx * sa + dy * ca
    return abs(rx) <= 0.5 * pad["sx"] + tol and abs(ry) <= 0.5 * pad["sy"] + tol


def _dist_seg_seg(
    ax0: float,
    ay0: float,
    ax1: float,
    ay1: float,
    bx0: float,
    by0: float,
    bx1: float,
    by1: float,
) -> float:
    def pt_seg(px: float, py: float, x0: float, y0: float, x1: float, y1: float) -> float:
        vx, vy = x1 - x0, y1 - y0
        l2 = vx * vx + vy * vy
        if l2 < 1e-12:
            return math.hypot(px - x0, py - y0)
        t = max(0.0, min(1.0, ((px - x0) * vx + (py - y0) * vy) / l2))
        return math.hypot(px - (x0 + t * vx), py - (y0 + t * vy))

    # Check proper intersection first
    def ccw(p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float]) -> float:
        return (p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0])

    a0, a1, b0, b1 = (ax0, ay0), (ax1, ay1), (bx0, by0), (bx1, by1)
    d1, d2 = ccw(a0, a1, b0), ccw(a0, a1, b1)
    d3, d4 = ccw(b0, b1, a0), ccw(b0, b1, a1)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return 0.0

    return min(
        pt_seg(ax0, ay0, bx0, by0, bx1, by1),
        pt_seg(ax1, ay1, bx0, by0, bx1, by1),
        pt_seg(bx0, by0, ax0, ay0, ax1, ay1),
        pt_seg(bx1, by1, ax0, ay0, ax1, ay1),
    )


def find_kicad_cli(explicit: str | None) -> str | None:
    if explicit:
        return explicit if Path(explicit).exists() else None
    mac_default = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
    if Path(mac_default).exists():
        return mac_default
    return shutil.which("kicad-cli")


def _run_kicad_drc(pcb_path: Path, pro_path: Path, kicad_cli: str) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="rwc-pcb-place-") as tmp:
        tp = Path(tmp)
        tmp_pcb = tp / pcb_path.name
        shutil.copy2(pcb_path, tmp_pcb)
        if pro_path.exists():
            shutil.copy2(pro_path, tp / pro_path.name)
        drc_json = tp / "drc.json"
        proc = subprocess.run(
            [
                kicad_cli,
                "pcb",
                "drc",
                "--severity-all",
                "--format",
                "json",
                "-o",
                str(drc_json),
                str(tmp_pcb),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 or not drc_json.exists():
            return {
                "executed": True,
                "ok": False,
                "errors": -1,
                "warnings": -1,
                "unconnected": -1,
                "detail": proc.stderr.strip() or f"kicad-cli exited {proc.returncode}",
            }
        data = json.loads(drc_json.read_text(encoding="utf-8"))
        viols = data.get("violations", [])
        unconn = data.get("unconnected_items", [])
        err_cnt = sum(1 for v in viols if v.get("severity") == "error")
        warn_cnt = sum(1 for v in viols if v.get("severity") == "warning")
        return {
            "executed": True,
            "ok": (len(viols) == 0 and len(unconn) == 0),
            "errors": err_cnt,
            "warnings": warn_cnt,
            "unconnected": len(unconn),
            "sample_violations": [
                f"[{v.get('severity')}] {v.get('type')}: {v.get('description')}" for v in viols[:5]
            ],
        }


def audit_routed_poc_board(
    board_dir: str,
    stem: str,
    ast: list[Any],
    *,
    kicad_cli: str | None = None,
) -> dict[str, Any]:
    bpath = HERE / board_dir
    pcb_path = bpath / f"{stem}.kicad_pcb"
    pro_path = bpath / f"{stem}.kicad_pro"
    if not pro_path.exists():
        pro_path = bpath / f"{board_dir}.kicad_pro"
    bom_path = bpath / "exports" / "bom-draft.csv"
    pin_path = bpath / "exports" / "pinout.csv"
    net_path = bpath / "exports" / "netlist-draft.csv"

    errs: list[str] = []

    # 0. Honest unfabricated prototype & zero Gerber/drill/PnP guard + copper layer count
    layers_node = first_child(ast, "layers")
    cu_layers = [
        str(c[1])
        for c in (layers_node[1:] if layers_node else [])
        if isinstance(c, list) and len(c) >= 2 and str(c[1]).endswith(".Cu")
    ]
    all_cu_set = set(cu_layers)

    cmts_blob = " ".join(
        str(gt[1])
        for gt in child_nodes(ast, "gr_text")
        if (first_child(gt, "layer") or ["", ""])[1] == "Cmts.User" and len(gt) >= 2
    ).upper()
    for required_stamp in ("UNFABRICATED PROTOTYPE", "NOT YET BUILT"):
        if required_stamp not in cmts_blob:
            errs.append(f"Cmts.User missing required honesty marker {required_stamp!r}")

    fab_files = sorted(
        p.name
        for p in (bpath / "exports").glob("*")
        if p.suffix.lower() in (".gbr", ".drl", ".gbl", ".gtl", ".pos", ".cpl") or "pnp" in p.name.lower() or "gerber" in p.name.lower()
    )
    if fab_files:
        errs.append(f"Unfabricated PoC must emit 0 Gerber/drill/PnP files, found {fab_files}")

    # 1. Board outline (rectangular bbox or exact circular boundary)
    board_circle = _edge_cuts_circle(ast)
    board_bbox = _edge_cuts_bbox(ast)
    if board_bbox is None:
        errs.append("Missing Edge.Cuts outline")
        board_bbox = (0.0, 0.0, 0.0, 0.0)
    bx0, by0, bx1, by1 = board_bbox

    # 2. Parse declared nets
    pcb_nets: dict[int, str] = {}
    for nnode in child_nodes(ast, "net"):
        if len(nnode) >= 3:
            pcb_nets[int(nnode[1])] = str(nnode[2])

    # 3. Parse placed footprints, courtyards, and pads
    placed_fps: dict[str, dict[str, Any]] = {}
    courtyards: list[dict[str, Any]] = []
    all_pads: list[dict[str, Any]] = []

    for fp in child_nodes(ast, "footprint"):
        ref = _fp_property(fp, "Reference")
        val = _fp_property(fp, "Value") or ""
        fp_full = _fp_property(fp, "Footprint") or str(fp[1])
        ly = first_child(fp, "layer")
        side = str(ly[1]) if ly else "F.Cu"
        at = first_child(fp, "at")
        cx = float(at[1]) if at and len(at) >= 3 else 0.0
        cy = float(at[2]) if at and len(at) >= 3 else 0.0
        ang = float(at[3]) if at and len(at) >= 4 else 0.0
        attr_n = first_child(fp, "attr")
        attrs = set(attr_n[1:]) if attr_n else set()
        if not ref:
            errs.append(f"Footprint {fp[1]!r} missing Reference property")
            continue
        if ref in placed_fps:
            errs.append(f"Duplicate placed footprint Reference {ref!r}")
            continue

        raw_pads = child_nodes(fp, "pad")
        is_mech_hole = (
            "exclude_from_bom" in attrs
            and len(raw_pads) == 1
            and str(raw_pads[0][2]) == "np_thru_hole"
        )

        crtyd_layer = "B.CrtYd" if side == "B.Cu" else "F.CrtYd"
        cbox = _extract_courtyard_bbox(fp, cx, cy, ang, crtyd_layer)
        if not is_mech_hole:
            if cbox is None:
                errs.append(f"Footprint {ref} missing {crtyd_layer} courtyard geometry")
            else:
                if board_circle is not None:
                    ccx, ccy, cr = board_circle
                    max_corner_r = max(
                        math.hypot(x - ccx, y - ccy)
                        for x in (cbox[0], cbox[2])
                        for y in (cbox[1], cbox[3])
                    )
                    edge_clr = cr - max_corner_r
                else:
                    edge_clr = min(cbox[0] - bx0, cbox[1] - by0, bx1 - cbox[2], by1 - cbox[3])
                if edge_clr < MIN_COURTYARD_EDGE_CLEARANCE_MM - 1e-4:
                    errs.append(
                        f"Footprint {ref} ({crtyd_layer}) edge clearance {edge_clr:.3f} mm < "
                        f"{MIN_COURTYARD_EDGE_CLEARANCE_MM:.2f} mm"
                    )
                courtyards.append(
                    {
                        "ref": ref,
                        "side": side,
                        "bbox": [round(v, 4) for v in cbox],
                        "edge_clearance_mm": round(edge_clr, 3),
                    }
                )

        fp_pads: list[dict[str, Any]] = []
        for pnode in raw_pads:
            pnum = str(pnode[1])
            ptype = str(pnode[2])
            shape = str(pnode[3])
            pat = first_child(pnode, "at")
            psz = first_child(pnode, "size")
            pnet = first_child(pnode, "net")
            lx = float(pat[1]) if pat else 0.0
            ly_pt = float(pat[2]) if pat else 0.0
            pad_ang = float(pat[3]) if pat and len(pat) >= 4 else ang
            wx, wy = _transform_pt(cx, cy, ang, lx, ly_pt)
            sx = float(psz[1]) if psz else 0.0
            sy = float(psz[2]) if psz else 0.0
            net_name = str(pnet[2]) if (pnet and len(pnet) >= 3) else ""
            pad_layers = all_cu_set if ptype == "thru_hole" else ({side} if ptype == "smd" else set())
            pad_rec = {
                "ref": ref,
                "pin": pnum,
                "pad_type": ptype,
                "side": side,
                "layers": pad_layers,
                "shape": shape,
                "wx": wx,
                "wy": wy,
                "sx": sx,
                "sy": sy,
                "pad_angle": pad_ang,
                "net": net_name,
            }
            fp_pads.append(pad_rec)
            all_pads.append(pad_rec)

        placed_fps[ref] = {
            "ref": ref,
            "value": val,
            "footprint": fp_full,
            "side": side,
            "is_mech_hole": is_mech_hole,
            "pad_count": len(fp_pads),
            "pads": fp_pads,
        }

    # 4. Same-side electrical courtyard overlap check
    crtyd_overlaps: list[str] = []
    for i in range(len(courtyards)):
        for j in range(i + 1, len(courtyards)):
            a, b = courtyards[i], courtyards[j]
            if a["side"] != b["side"]:
                continue
            ax0, ay0, ax1, ay1 = a["bbox"]
            bx0_c, by0_c, bx1_c, by1_c = b["bbox"]
            ox = min(ax1, bx1_c) - max(ax0, bx0_c)
            oy = min(ay1, by1_c) - max(ay0, by0_c)
            if ox > 1e-4 and oy > 1e-4:
                msg = f"Courtyard overlap on {a['side']}: {a['ref']} x {b['ref']} ({ox:.3f} x {oy:.3f} mm)"
                crtyd_overlaps.append(msg)
                errs.append(msg)

    # 5. BOM & schematic pinout parity (with sheet filter for multi-board projects)
    bom_rows = list(csv.DictReader(bom_path.open(encoding="utf-8", newline="")))
    pin_rows = list(csv.DictReader(pin_path.open(encoding="utf-8", newline="")))
    net_rows = list(csv.DictReader(net_path.open(encoding="utf-8", newline="")))

    sheet_filter = MULTI_BOARD_SHEET_FILTER.get(stem)
    if sheet_filter:
        pin_rows = [r for r in pin_rows if r.get("sheet_path", "").strip() == sheet_filter]

    sch_pins_by_ref: dict[str, dict[str, str]] = defaultdict(dict)
    for pr in pin_rows:
        pnet = pr["net"].strip()
        sch_pins_by_ref[pr["ref"].strip()][pr["pin_num"].strip()] = "" if pnet == "NC" else pnet

    board_sch_refs = set(sch_pins_by_ref.keys())
    if sheet_filter:
        non_dnp_refs = sorted(
            d.strip()
            for r in bom_rows
            if not r.get("status", "").upper().startswith("DNP")
            for d in r["designators"].split()
            if d.strip() in board_sch_refs
        )
        all_bom_refs = sorted(
            d.strip()
            for r in bom_rows
            for d in r["designators"].split()
            if d.strip() in board_sch_refs
        )
    else:
        non_dnp_refs = sorted(
            d.strip()
            for r in bom_rows
            if not r.get("status", "").upper().startswith("DNP")
            for d in r["designators"].split()
            if d.strip()
        )
        all_bom_refs = sorted(
            d.strip()
            for r in bom_rows
            for d in r["designators"].split()
            if d.strip()
        )

    for ref in non_dnp_refs:
        if ref not in placed_fps:
            errs.append(f"Non-DNP BOM component {ref} missing from PCB placement")
    for ref in all_bom_refs:
        if ref not in placed_fps:
            errs.append(f"BOM variant component {ref} missing from PCB placement")
    for ref, expected_pins in sorted(sch_pins_by_ref.items()):
        if ref not in placed_fps:
            errs.append(f"Schematic instance {ref} missing from PCB placement")
            continue
        # Isolated NPTH mounting holes (e.g. HA1-HA4 NC) carry a single unnumbered NPTH drill pad
        if placed_fps[ref]["is_mech_hole"] and set(expected_pins.values()) == {""}:
            continue
        actual_by_pin: dict[str, set[str]] = defaultdict(set)
        for p in placed_fps[ref]["pads"]:
            actual_by_pin[p["pin"]].add(p["net"])
        if set(actual_by_pin.keys()) != set(expected_pins.keys()):
            errs.append(
                f"Footprint {ref} pin set {sorted(actual_by_pin)} != schematic {sorted(expected_pins)}"
            )
            continue
        for pnum, exp_net in expected_pins.items():
            if actual_by_pin[pnum] != {exp_net}:
                errs.append(
                    f"Footprint {ref}.{pnum} net {sorted(actual_by_pin[pnum])} != schematic {exp_net!r}"
                )

    # 6. Copper segments & vias + track/via design rules
    segments: list[dict[str, Any]] = []
    min_track_w = 999.0
    for seg in child_nodes(ast, "segment"):
        s = first_child(seg, "start")
        e = first_child(seg, "end")
        w = first_child(seg, "width")
        ly = first_child(seg, "layer")
        nt = first_child(seg, "net")
        if not (s and e and w and ly and nt):
            continue
        width = float(w[1])
        min_track_w = min(min_track_w, width)
        if width < MIN_TRACK_WIDTH_MM - 1e-6:
            errs.append(f"Segment width {width:.3f} mm < {MIN_TRACK_WIDTH_MM:.2f} mm")
        segments.append(
            {
                "x0": float(s[1]),
                "y0": float(s[2]),
                "x1": float(e[1]),
                "y1": float(e[2]),
                "width": width,
                "layer": str(ly[1]),
                "net": pcb_nets.get(int(nt[1]), ""),
            }
        )

    vias: list[dict[str, Any]] = []
    min_via_sz = 999.0
    min_via_dr = 999.0
    for vnode in child_nodes(ast, "via"):
        at = first_child(vnode, "at")
        sz = first_child(vnode, "size")
        dr = first_child(vnode, "drill")
        nt = first_child(vnode, "net")
        if not (at and sz and dr and nt):
            continue
        vsz = float(sz[1])
        vdr = float(dr[1])
        min_via_sz = min(min_via_sz, vsz)
        min_via_dr = min(min_via_dr, vdr)
        if vsz < MIN_VIA_SIZE_MM - 1e-6 or vdr < MIN_VIA_DRILL_MM - 1e-6:
            errs.append(
                f"Via ({vsz:.2f}/{vdr:.2f} mm) below minimum ({MIN_VIA_SIZE_MM:.2f}/{MIN_VIA_DRILL_MM:.2f} mm)"
            )
        vias.append(
            {
                "x": float(at[1]),
                "y": float(at[2]),
                "size": vsz,
                "drill": vdr,
                "net": pcb_nets.get(int(nt[1]), ""),
            }
        )

    # 7. Netlist parity & pure-stdlib 2L/4L copper connectivity check (0 unconnected ratlines!)
    if sheet_filter:
        expected_nets = sorted(
            {
                r["net"].strip()
                for r in net_rows
                if r["net"].strip()
                and any(tok.split(".", 1)[0] in board_sch_refs for tok in r.get("pins", "").split())
            }
        )
    else:
        expected_nets = sorted(r["net"].strip() for r in net_rows if r["net"].strip())
    pcb_signal_nets = sorted(n for n in pcb_nets.values() if n)
    if pcb_signal_nets != expected_nets:
        errs.append(f"PCB signal nets {pcb_signal_nets} != netlist-draft.csv {expected_nets}")

    unconnected_nets: list[str] = []
    for net_name in expected_nets:
        net_pads = [p for p in all_pads if p["net"] == net_name]
        net_segs = [s for s in segments if s["net"] == net_name]
        net_vias = [v for v in vias if v["net"] == net_name]
        if len(net_pads) < 2:
            errs.append(f"Net {net_name!r} has <2 pads on PCB ({len(net_pads)})")
            continue

        # Build connectivity graph over endpoints + pads (supporting THT all-layer pads!) + vias
        adj: dict[tuple[str, int], set[tuple[str, int]]] = defaultdict(set)

        def link(u: tuple[str, int], v: tuple[str, int]) -> None:
            adj[u].add(v)
            adj[v].add(u)

        for si, s in enumerate(net_segs):
            link(("seg_a", si), ("seg_b", si))
            for sj in range(si + 1, len(net_segs)):
                s2 = net_segs[sj]
                if s2["layer"] != s["layer"]:
                    continue
                if (
                    _dist_seg_seg(
                        s["x0"], s["y0"], s["x1"], s["y1"],
                        s2["x0"], s2["y0"], s2["x1"], s2["y1"],
                    )
                    <= 0.5 * (s["width"] + s2["width"]) + 0.03
                ):
                    link(("seg_a", si), ("seg_a", sj))
            for end_tag, px, py in (("seg_a", s["x0"], s["y0"]), ("seg_b", s["x1"], s["y1"])):
                u = (end_tag, si)
                for pi, p in enumerate(net_pads):
                    if s["layer"] in p["layers"] and _pt_in_pad(px, py, p):
                        link(u, ("pad", pi))
                for vi, v in enumerate(net_vias):
                    if math.hypot(px - v["x"], py - v["y"]) <= 0.5 * v["size"] + 0.03:
                        link(u, ("via", vi))
            # Also connect vias or pads sitting along a segment interior (e.g. wide power buses)
            for pi, p in enumerate(net_pads):
                if s["layer"] not in p["layers"]:
                    continue
                d_ps = _dist_seg_seg(s["x0"], s["y0"], s["x1"], s["y1"], p["wx"], p["wy"], p["wx"], p["wy"])
                if d_ps <= 0.5 * max(p["sx"], p["sy"]) + 0.5 * s["width"] + 0.03:
                    link(("seg_a", si), ("pad", pi))
            for vi, v in enumerate(net_vias):
                d_vs = _dist_seg_seg(s["x0"], s["y0"], s["x1"], s["y1"], v["x"], v["y"], v["x"], v["y"])
                if d_vs <= 0.5 * v["size"] + 0.5 * s["width"] + 0.03:
                    link(("seg_a", si), ("via", vi))

        visited: set[tuple[str, int]] = set()
        q: deque[tuple[str, int]] = deque([("pad", 0)])
        visited.add(("pad", 0))
        while q:
            cur = q.popleft()
            for nb in adj[cur]:
                if nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        reached_pads = sum(1 for pi in range(len(net_pads)) if ("pad", pi) in visited)
        if reached_pads != len(net_pads):
            unconnected_nets.append(net_name)
            errs.append(
                f"Net {net_name!r} incomplete copper connectivity: {reached_pads}/{len(net_pads)} pads reached"
            )

    # 8. Board-specific electrical isolation & 4L power-stackup invariants
    usb_gnd_isolated = False
    power_stackup_ok: bool | None = None
    if stem == "passive-id-board":
        j2_nets = {p["net"] for p in placed_fps.get("J2", {}).get("pads", [])}
        r1_nets = {p["pin"]: p["net"] for p in placed_fps.get("R1", {}).get("pads", [])}
        iso_nets = (
            j2_nets == {"Net-(J2-Pad1)"}
            and r1_nets == {"1": "USB_GND", "2": "Net-(J2-Pad1)"}
            and "USB_GND" in pcb_signal_nets
            and "GND" in pcb_signal_nets
        )
        min_ugnd_gnd_clr = 999.0
        for s1 in segments:
            if s1["net"] != "USB_GND":
                continue
            for s2 in segments:
                if s2["net"] != "GND" or s2["layer"] != s1["layer"]:
                    continue
                d = _dist_seg_seg(s1["x0"], s1["y0"], s1["x1"], s1["y1"], s2["x0"], s2["y0"], s2["x1"], s2["y1"])
                min_ugnd_gnd_clr = min(min_ugnd_gnd_clr, d - 0.5 * (s1["width"] + s2["width"]))
        usb_gnd_isolated = iso_nets and min_ugnd_gnd_clr >= 0.20 - 1e-4
        if not usb_gnd_isolated:
            errs.append(
                f"USB_GND/J2 isolation check failed (isolated={iso_nets}, min_track_clr={min_ugnd_gnd_clr:.3f} mm)"
            )
    elif stem == "port-board-a":
        ug_net = "/A_Side_Host_Board/A_USB_GND"
        gnd_net = "A_GND"
        min_ug_clr = 999.0
        for s1 in segments:
            if s1["net"] != ug_net:
                continue
            for s2 in segments:
                if s2["net"] != gnd_net or s2["layer"] != s1["layer"]:
                    continue
                d = _dist_seg_seg(s1["x0"], s1["y0"], s1["x1"], s1["y1"], s2["x0"], s2["y0"], s2["x1"], s2["y1"])
                min_ug_clr = min(min_ug_clr, d - 0.5 * (s1["width"] + s2["width"]))
        usb_gnd_isolated = (ug_net in pcb_signal_nets and gnd_net in pcb_signal_nets and min_ug_clr >= 0.20 - 1e-4)
        if not usb_gnd_isolated:
            errs.append(f"port-board-a A_USB_GND/A_GND isolation failed (min_clr={min_ug_clr:.3f} mm)")

        # Genuine 4L 2 oz power stackup check (In1.Cu A_GND >= 2.5 mm, In2.Cu A_12V >= 2.5 mm & A_5V >= 1.0 mm, heavy vias)
        max_w_12v_in2 = max((s["width"] for s in segments if s["net"] == "A_12V" and s["layer"] == "In2.Cu"), default=0.0)
        max_w_gnd_in1 = max((s["width"] for s in segments if s["net"] == "A_GND" and s["layer"] == "In1.Cu"), default=0.0)
        max_w_5v_in2 = max((s["width"] for s in segments if s["net"] == "A_5V" and s["layer"] == "In2.Cu"), default=0.0)
        pwr_vias_12v = sum(1 for v in vias if v["net"] == "A_12V" and v["size"] >= 0.80 - 1e-6 and v["drill"] >= 0.40 - 1e-6)
        pwr_vias_gnd = sum(1 for v in vias if v["net"] == "A_GND" and v["size"] >= 0.80 - 1e-6 and v["drill"] >= 0.40 - 1e-6)
        power_stackup_ok = (
            len(cu_layers) == 4
            and max_w_12v_in2 >= 2.50
            and max_w_gnd_in1 >= 2.50
            and max_w_5v_in2 >= 1.00
            and pwr_vias_12v >= 4
            and pwr_vias_gnd >= 6
        )
        if not power_stackup_ok:
            errs.append(
                f"port-board-a 4L 2oz power stackup failed (layers={len(cu_layers)}, "
                f"A_12V_In2={max_w_12v_in2:.2f}mm, A_GND_In1={max_w_gnd_in1:.2f}mm, A_5V_In2={max_w_5v_in2:.2f}mm, "
                f"vias12={pwr_vias_12v}, viasGnd={pwr_vias_gnd})"
            )

    kicad_res = _run_kicad_drc(pcb_path, pro_path, kicad_cli) if kicad_cli else {"executed": False}
    if kicad_res.get("executed") and not kicad_res.get("ok"):
        errs.append(
            f"kicad-cli DRC failed: errors={kicad_res.get('errors')}, "
            f"warnings={kicad_res.get('warnings')}, unconnected={kicad_res.get('unconnected')}"
        )

    min_edge_clr = min((c["edge_clearance_mm"] for c in courtyards), default=0.0)
    res: dict[str, Any] = {
        "board": f"{board_dir}/{stem}",
        "status": "routed_poc_unfabricated",
        "ok": len(errs) == 0,
        "copper_layers": len(cu_layers),
        "sha256": hashlib.sha256(pcb_path.read_bytes()).hexdigest()[:16],
        "footprints_placed": len(placed_fps),
        "non_dnp_bom_count": len(non_dnp_refs),
        "all_bom_count": len(all_bom_refs),
        "courtyard_overlaps": len(crtyd_overlaps),
        "min_courtyard_edge_clearance_mm": round(min_edge_clr, 3),
        "signal_net_count": len(pcb_signal_nets),
        "segment_count": len(segments),
        "via_count": len(vias),
        "min_track_width_mm": round(min_track_w, 3) if segments else 0.0,
        "min_via_mm": [round(min_via_sz, 3), round(min_via_dr, 3)] if vias else [],
        "unconnected_nets": unconnected_nets,
        "usb_gnd_j2_isolated": usb_gnd_isolated,
        "gerber_or_pnp_count": len(fab_files),
        "kicad_drc": kicad_res,
        "errors": errs,
    }
    if power_stackup_ok is not None:
        res["four_layer_power_stackup_ok"] = power_stackup_ok
    return res


def audit_unrouted_template_board(board_dir: str, stem: str, ast: list[Any]) -> dict[str, Any]:
    pcb_path = HERE / board_dir / f"{stem}.kicad_pcb"
    errs: list[str] = []
    segs = len(child_nodes(ast, "segment"))
    vias = len(child_nodes(ast, "via"))
    zones = len(child_nodes(ast, "zone"))
    arcs = len(child_nodes(ast, "arc"))
    nets = child_nodes(ast, "net")
    sig_nets = [str(n[2]) for n in nets if len(n) >= 3 and str(n[2])]
    if segs or vias or zones or arcs or sig_nets:
        errs.append(
            f"Unrouted template must stay copper-free (segs={segs}, vias={vias}, "
            f"zones={zones}, arcs={arcs}, signal_nets={len(sig_nets)})"
        )
    return {
        "board": f"{board_dir}/{stem}",
        "status": "unrouted_mechanical_template",
        "ok": len(errs) == 0,
        "sha256": hashlib.sha256(pcb_path.read_bytes()).hexdigest()[:16],
        "segment_count": segs,
        "via_count": vias,
        "zone_count": zones,
        "signal_net_count": len(sig_nets),
        "errors": errs,
    }


def run_audit(*, kicad_cli: str | None = None) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for board_dir, stem, expected_status in BOARD_REGISTRY:
        pcb_path = HERE / board_dir / f"{stem}.kicad_pcb"
        if not pcb_path.is_file():
            results.append(
                {
                    "board": f"{board_dir}/{stem}",
                    "status": "missing",
                    "ok": False,
                    "errors": [f"Missing {pcb_path.relative_to(HERE)}"],
                }
            )
            continue
        ast = parse_sexp(pcb_path.read_text(encoding="utf-8"))
        if expected_status == "routed_poc_unfabricated":
            results.append(audit_routed_poc_board(board_dir, stem, ast, kicad_cli=kicad_cli))
        else:
            results.append(audit_unrouted_template_board(board_dir, stem, ast))

    routed_cnt = sum(1 for r in results if r["status"] == "routed_poc_unfabricated")
    unrouted_cnt = sum(1 for r in results if r["status"] == "unrouted_mechanical_template")
    failed = [r["board"] for r in results if not r["ok"]]
    return {
        "schema": SCHEMA_ID,
        "ok": len(failed) == 0,
        "summary": {
            "total_boards": len(results),
            "routed_poc_unfabricated": routed_cnt,
            "unrouted_mechanical_template": unrouted_cnt,
            "fab_ready_boards": 0,
            "failed_boards": len(failed),
            "kicad_drc_enabled": bool(kicad_cli),
        },
        "boards": results,
    }


def _print_human(rep: dict[str, Any]) -> None:
    s = rep["summary"]
    verdict = "PASS" if rep["ok"] else "FAIL"
    print(
        f"RWC-H1A PCB Placement & Courtyard Audit [{verdict}] "
        f"({s['routed_poc_unfabricated']}/{s['total_boards']} routed PoC unfabricated, "
        f"{s['unrouted_mechanical_template']}/{s['total_boards']} unrouted templates, "
        f"0 fab-ready)"
    )
    for b in rep["boards"]:
        st = "PASS" if b["ok"] else "FAIL"
        if b["status"] == "routed_poc_unfabricated":
            kd = b.get("kicad_drc", {})
            kstr = (
                f", kicad_drc={kd['errors']}e/{kd['warnings']}w/{kd['unconnected']}u"
                if kd.get("executed")
                else ""
            )
            lyr_tag = f"{b.get('copper_layers', 2)}L"
            pwr_str = (
                f", 4L_pwr_ok={b['four_layer_power_stackup_ok']}"
                if "four_layer_power_stackup_ok" in b
                else ""
            )
            print(
                f"  [{st}] {b['board']} [{lyr_tag} ROUTED POC — UNFABRICATED]: "
                f"fps={b['footprints_placed']}, overlaps={b['courtyard_overlaps']}, "
                f"edge_clr={b['min_courtyard_edge_clearance_mm']:.2f}mm, "
                f"nets={b['signal_net_count']}, segs={b['segment_count']}, vias={b['via_count']}, "
                f"usb_gnd_iso={b['usb_gnd_j2_isolated']}{pwr_str}{kstr}"
            )
        else:
            print(
                f"  [{st}] {b['board']} [UNROUTED TEMPLATE]: "
                f"segs={b['segment_count']}, vias={b['via_count']}, zones={b['zone_count']}, "
                f"nets={b['signal_net_count']}"
            )
        for e in b.get("errors", []):
            print(f"         - {e}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Exit 1 on any placement/courtyard/netlist failure (default).")
    parser.add_argument("--kicad", action="store_true", help="Also run live kicad-cli pcb drc --severity-all on routed boards.")
    parser.add_argument("--kicad-cli", default=None, help="Explicit kicad-cli path (implies --kicad).")
    parser.add_argument("--json", action="store_true", help=f"Emit deterministic JSON ({SCHEMA_ID}).")
    args = parser.parse_args(argv)

    run_kicad = args.kicad or bool(args.kicad_cli)
    kicad_cli = find_kicad_cli(args.kicad_cli) if run_kicad else None
    if run_kicad and not kicad_cli:
        print("ERROR: --kicad requested but kicad-cli not found", file=sys.stderr)
        return 2

    rep = run_audit(kicad_cli=kicad_cli)
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        _print_human(rep)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
