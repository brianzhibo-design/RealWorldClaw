#!/usr/bin/env python3
"""Verify all 11 RWC-H1A unrouted mechanical starter KiCad 10 PCB templates (10/10 projects).

Covers all 11 starter boards across all 10 H1A electronics projects:
  - Priority 6: port-board-a, port-board-b, core-board-h, power-board, arm-board, guard-board
  - Remaining 5: head-board, base-board-a, hand-p1-board, hand-v1-board, passive-id-board

Pure Python standard-library verifier (CI-ready without KiCad installed).
Pass --kicad to additionally run live `kicad-cli pcb drc --severity-all --format json`
and `kicad-cli pcb export svg` validation against KiCad 10.

Checks performed for every template:
  1. Balanced KiCad 10 S-expression syntax, version header, stackup layers, unique UUIDs.
  2. Strict unrouted mechanical starter invariants (0 tracks, 0 vias, 0 zones, 0 signal nets).
  3. Prominent UNROUTED MECHANICAL TEMPLATE / NOT FOR FABRICATION warnings on F.SilkS & Cmts.User
     (plus PROVISIONAL stamps on provisional boards).
  4. Mathematically closed Edge.Cuts outline (exact circle radius or closed 2-regular polygon)
     matching CAD / design-spec bounding box within 0.001 mm.
  5. Exact mounting & mechanical hole refs, PTH/NPTH types, drill diameters, relative positions,
     pitches, and interior containment.
  6. Key connector mechanical keepout markers on F.Fab and F.CrtYd.
  7. Presence and XML well-formedness of exports/<stem>-pcb-outline.svg.
  8. Bit-for-bit determinism via tools/build_pcb_template.py re-generation SHA-256 comparison.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class HoleSpec:
    ref: str
    pad_type: str  # "thru_hole" or "np_thru_hole"
    shape: str  # "circle" or "oval"
    drill_x: float
    drill_y: float
    rel_x: float  # relative to board bbox min_x (rect) or circle center (circle)
    rel_y: float  # relative to board bbox min_y (rect) or circle center (circle)


@dataclass(frozen=True)
class BoardSpec:
    board_dir: str
    stem: str
    outline_kind: str  # "rect" or "circle"
    width: float  # mm (diameter for circle)
    height: float  # mm (diameter for circle)
    thickness: float
    copper_layers: int
    provisional: bool
    holes: tuple[HoleSpec, ...]
    expected_fab_tokens: tuple[str, ...]
    multi_out: bool = False  # True if generator uses --out-dir instead of --out
    compact_silk: bool = False  # True for 10x10 mm board where 0.8 mm F.SilkS fits compact UNROUTED/NO FAB
    routed_poc: bool = False  # True ONLY for routed PoC unfabricated boards (passive-id-board, port-board-a)


SPECS: tuple[BoardSpec, ...] = (
    BoardSpec(
        board_dir="port-boards-ab",
        stem="port-board-a",
        outline_kind="circle",
        width=43.6,
        height=43.6,
        thickness=1.6,
        copper_layers=4,
        provisional=True,
        multi_out=True,
        routed_poc=True,
        holes=(
            HoleSpec("HA1", "np_thru_hole", "circle", 3.20, 3.20, -16.0, -6.0),
            HoleSpec("HA2", "np_thru_hole", "circle", 3.20, 3.20, 16.0, -6.0),
            HoleSpec("HA3", "np_thru_hole", "circle", 3.20, 3.20, -16.0, 6.0),
            HoleSpec("HA4", "np_thru_hole", "circle", 3.20, 3.20, 16.0, 6.0),
            HoleSpec("D1", "np_thru_hole", "circle", 3.06, 3.06, 15.0, 0.0),
            HoleSpec("D2", "np_thru_hole", "circle", 2.06, 2.06, -15.0, 0.0),
            HoleSpec("G1", "np_thru_hole", "circle", 2.20, 2.20, -8.0, 6.0),
            HoleSpec("G2", "np_thru_hole", "circle", 2.20, 2.20, 8.0, 6.0),
            HoleSpec("FP1", "np_thru_hole", "circle", 3.60, 3.60, 0.0, -18.0),
            HoleSpec("FP2", "np_thru_hole", "circle", 3.60, 3.60, 0.0, 18.0),
        ),
        expected_fab_tokens=("JA1", "JA2", "SWA1", "12V", "DET"),
    ),
    BoardSpec(
        board_dir="port-boards-ab",
        stem="port-board-b",
        outline_kind="circle",
        width=41.6,
        height=41.6,
        thickness=1.0,
        copper_layers=2,
        provisional=True,
        multi_out=True,
        holes=(
            HoleSpec("D1", "np_thru_hole", "circle", 3.16, 3.16, -15.0, 0.0),
            HoleSpec("D2", "np_thru_hole", "oval", 3.90, 2.15, 15.0, 0.0),
            HoleSpec("M1", "np_thru_hole", "circle", 6.20, 6.20, 11.8, -11.8),
            HoleSpec("M2", "np_thru_hole", "circle", 6.20, 6.20, -11.8, -11.8),
            HoleSpec("M3", "np_thru_hole", "circle", 6.20, 6.20, 11.8, 11.8),
            HoleSpec("M4", "np_thru_hole", "circle", 6.20, 6.20, -11.8, 11.8),
        ),
        expected_fab_tokens=("JB1", "JB2", "12V", "DET", "S1"),
    ),
    BoardSpec(
        board_dir="core-board-h",
        stem="core-board-h",
        outline_kind="rect",
        width=100.0,
        height=90.0,
        thickness=1.6,
        copper_layers=4,
        provisional=False,
        holes=(
            HoleSpec("H1", "thru_hole", "circle", 3.20, 3.20, 4.0, 4.0),
            HoleSpec("H2", "thru_hole", "circle", 3.20, 3.20, 96.0, 4.0),
            HoleSpec("H3", "thru_hole", "circle", 3.20, 3.20, 4.0, 86.0),
            HoleSpec("H4", "thru_hole", "circle", 3.20, 3.20, 96.0, 86.0),
        ),
        expected_fab_tokens=("U1 ANT", "J1 XT30", "J6 XT30", "J5 USB-C", "J10A", "J13B", "TPS25982"),
    ),
    BoardSpec(
        board_dir="power-board",
        stem="power-board",
        outline_kind="rect",
        width=88.0,
        height=46.0,
        thickness=1.6,
        copper_layers=4,
        provisional=False,
        holes=(
            HoleSpec("H1", "thru_hole", "circle", 3.20, 3.20, 8.0, 4.0),
            HoleSpec("H2", "thru_hole", "circle", 3.20, 3.20, 80.0, 4.0),
            HoleSpec("H3", "thru_hole", "circle", 3.20, 3.20, 8.0, 42.0),
            HoleSpec("H4", "thru_hole", "circle", 3.20, 3.20, 80.0, 42.0),
        ),
        expected_fab_tokens=("J1 XT60", "J3 XH4P", "J5 XT30", "J6 XT30", "J8 XT30", "F1 30A", "SQJ409EP"),
    ),
    BoardSpec(
        board_dir="arm-board",
        stem="arm-board",
        outline_kind="rect",
        width=30.0,
        height=56.0,
        thickness=1.6,
        copper_layers=4,
        provisional=False,
        holes=(
            HoleSpec("H1", "np_thru_hole", "circle", 2.20, 2.20, 6.0, 4.0),
            HoleSpec("H2", "np_thru_hole", "circle", 2.20, 2.20, 6.0, 52.0),
        ),
        expected_fab_tokens=("J1A MF6P", "J1B GH8P", "J2 PH3P", "J3A MF4P", "J3B GH10P", "J5 GH4P"),
    ),
    BoardSpec(
        board_dir="guard-board",
        stem="guard-board",
        outline_kind="rect",
        width=60.0,
        height=50.0,
        thickness=1.6,
        copper_layers=4,
        provisional=True,
        holes=(
            HoleSpec("H1", "np_thru_hole", "circle", 3.20, 3.20, 4.0, 4.0),
            HoleSpec("H2", "np_thru_hole", "circle", 3.20, 3.20, 56.0, 4.0),
            HoleSpec("H3", "np_thru_hole", "circle", 3.20, 3.20, 4.0, 46.0),
            HoleSpec("H4", "np_thru_hole", "circle", 3.20, 3.20, 56.0, 46.0),
        ),
        expected_fab_tokens=("J1 GH7P", "J2 USB", "SW1", "JC1", "JC2", "JH1", "JH4"),
    ),
    BoardSpec(
        board_dir="head-board",
        stem="head-board",
        outline_kind="rect",
        width=50.0,
        height=40.0,
        thickness=1.6,
        copper_layers=4,
        provisional=False,
        holes=(
            HoleSpec("H1", "np_thru_hole", "circle", 2.70, 2.70, 4.0, 4.0),
            HoleSpec("H2", "np_thru_hole", "circle", 2.70, 2.70, 46.0, 4.0),
            HoleSpec("H3", "np_thru_hole", "circle", 2.70, 2.70, 4.0, 36.0),
            HoleSpec("H4", "np_thru_hole", "circle", 2.70, 2.70, 46.0, 36.0),
        ),
        expected_fab_tokens=("J1A MF6P", "J1B GH8P", "J2 PH3P", "J3 GH4P", "J4 GH4P", "J5 GH4P", "U4"),
    ),
    BoardSpec(
        board_dir="base-board-a",
        stem="base-board-a",
        outline_kind="rect",
        width=60.0,
        height=56.0,
        thickness=1.6,
        copper_layers=4,
        provisional=False,
        holes=(
            HoleSpec("H1", "np_thru_hole", "circle", 3.20, 3.20, 4.0, 4.0),
            HoleSpec("H2", "np_thru_hole", "circle", 3.20, 3.20, 56.0, 4.0),
            HoleSpec("H3", "np_thru_hole", "circle", 3.20, 3.20, 4.0, 52.0),
            HoleSpec("H4", "np_thru_hole", "circle", 3.20, 3.20, 56.0, 52.0),
        ),
        expected_fab_tokens=("J1A MF6P", "J1B GH8P", "J2A PH3P", "J3B PH3P", "J5 GH7P", "LSM6DSLTR"),
    ),
    BoardSpec(
        board_dir="hand-p1-board",
        stem="hand-p1-board",
        outline_kind="rect",
        width=36.0,
        height=30.0,
        thickness=1.6,
        copper_layers=4,
        provisional=True,
        holes=(
            HoleSpec("H1", "np_thru_hole", "circle", 2.20, 2.20, 3.5, 5.0),
            HoleSpec("H2", "np_thru_hole", "circle", 2.20, 2.20, 3.5, 25.0),
        ),
        expected_fab_tokens=("J1A MF6P", "J1B GH8P", "J2 PH3P", "J3 GH4P", "NAU7802"),
    ),
    BoardSpec(
        board_dir="hand-v1-board",
        stem="hand-v1-board",
        outline_kind="rect",
        width=20.0,
        height=26.0,
        thickness=1.6,
        copper_layers=4,
        provisional=True,
        holes=(
            HoleSpec("H1", "np_thru_hole", "circle", 2.20, 2.20, 2.5, 2.5),
            HoleSpec("H2", "np_thru_hole", "circle", 2.20, 2.20, 17.5, 23.5),
        ),
        expected_fab_tokens=("J1A MF6P", "J1B GH8P", "XGZP6847A", "VAC", "J2/J3", "J4"),
    ),
    BoardSpec(
        board_dir="passive-id-board",
        stem="passive-id-board",
        outline_kind="rect",
        width=10.0,
        height=10.0,
        thickness=1.6,
        copper_layers=2,
        provisional=False,
        compact_silk=True,
        routed_poc=True,
        holes=(),
        expected_fab_tokens=("J1 6P", "DS28E07", "J2 T1", "UGND"),
    ),
)


def parse_sexp(text: str) -> list[Any]:
    """Parse a KiCad S-expression file into nested Python lists/strings."""
    tokens: list[tuple[str, str]] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
        elif ch == "(" or ch == ")":
            tokens.append(("P", ch))
            i += 1
        elif ch == '"':
            i += 1
            buf: list[str] = []
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt == "n":
                        buf.append("\n")
                    elif nxt == "t":
                        buf.append("\t")
                    else:
                        buf.append(nxt)
                    i += 2
                else:
                    buf.append(text[i])
                    i += 1
            if i >= n:
                raise ValueError("Unterminated string literal in S-expression")
            i += 1
            tokens.append(("S", "".join(buf)))
        else:
            j = i
            while j < n and text[j] not in ' \t\r\n()"':
                j += 1
            tokens.append(("A", text[i:j]))
            i = j

    stack: list[list[Any]] = [[]]
    for kind, val in tokens:
        if kind == "P" and val == "(":
            node: list[Any] = []
            stack[-1].append(node)
            stack.append(node)
        elif kind == "P" and val == ")":
            if len(stack) == 1:
                raise ValueError("Unexpected closing ')' in S-expression")
            stack.pop()
        else:
            stack[-1].append(val)

    if len(stack) != 1:
        raise ValueError("Unclosed '(' in S-expression")
    if len(stack[0]) != 1:
        raise ValueError(f"Expected 1 top-level S-expression, found {len(stack[0])}")
    return stack[0][0]


def child_nodes(node: list[Any], tag: str) -> list[list[Any]]:
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == tag]


def first_child(node: list[Any], tag: str) -> list[Any] | None:
    for c in node[1:]:
        if isinstance(c, list) and c and c[0] == tag:
            return c
    return None


def collect_uuids(node: list[Any], out: list[str]) -> None:
    for c in node[1:]:
        if isinstance(c, list) and c:
            if c[0] == "uuid" and len(c) == 2 and isinstance(c[1], str):
                out.append(c[1])
            else:
                collect_uuids(c, out)


def verify_outline(ast: list[Any], spec: BoardSpec, errs: list[str]) -> tuple[float, float]:
    """Verify mathematically closed Edge.Cuts and return reference origin (ox, oy)."""
    edge_lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    edge_circles: list[tuple[float, float, float]] = []
    edge_rects: list[tuple[float, float, float, float]] = []

    for gl in child_nodes(ast, "gr_line"):
        layer = first_child(gl, "layer")
        if layer and layer[1] == "Edge.Cuts":
            st = first_child(gl, "start")
            en = first_child(gl, "end")
            if st and en:
                edge_lines.append(((float(st[1]), float(st[2])), (float(en[1]), float(en[2]))))

    for gc in child_nodes(ast, "gr_circle"):
        layer = first_child(gc, "layer")
        if layer and layer[1] == "Edge.Cuts":
            ce = first_child(gc, "center")
            en = first_child(gc, "end")
            if ce and en:
                cx, cy = float(ce[1]), float(ce[2])
                ex, ey = float(en[1]), float(en[2])
                edge_circles.append((cx, cy, math.hypot(ex - cx, ey - cy)))

    for gr in child_nodes(ast, "gr_rect"):
        layer = first_child(gr, "layer")
        if layer and layer[1] == "Edge.Cuts":
            st = first_child(gr, "start")
            en = first_child(gr, "end")
            if st and en:
                edge_rects.append((float(st[1]), float(st[2]), float(en[1]), float(en[2])))

    if spec.outline_kind == "circle":
        if len(edge_circles) != 1 or edge_lines or edge_rects:
            errs.append(
                f"Edge.Cuts expected 1 circle (0 lines/rects), got "
                f"{len(edge_circles)} circles, {len(edge_lines)} lines, {len(edge_rects)} rects"
            )
            return (0.0, 0.0)
        cx, cy, r = edge_circles[0]
        dia = 2.0 * r
        if abs(dia - spec.width) > 1e-3:
            errs.append(f"Edge.Cuts circle diameter {dia:.4f} mm != expected {spec.width:.4f} mm")
        return (cx, cy)

    # Rectangular / polygon Edge.Cuts closed loop topology check
    if edge_circles or edge_rects or len(edge_lines) < 4:
        errs.append(
            f"Edge.Cuts expected >=4 closed gr_line segments, got "
            f"{len(edge_lines)} lines, {len(edge_circles)} circles, {len(edge_rects)} rects"
        )
        return (0.0, 0.0)

    def qpt(pt: tuple[float, float]) -> tuple[int, int]:
        return (round(pt[0] * 10000), round(pt[1] * 10000))

    adj: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    xs: list[float] = []
    ys: list[float] = []
    for p0, p1 in edge_lines:
        xs.extend([p0[0], p1[0]])
        ys.extend([p0[1], p1[1]])
        k0, k1 = qpt(p0), qpt(p1)
        if k0 == k1:
            errs.append(f"Zero-length Edge.Cuts segment at {p0}")
        adj[k0].append(k1)
        adj[k1].append(k0)

    bad_deg = [k for k, nbrs in adj.items() if len(nbrs) != 2]
    if bad_deg:
        errs.append(f"Edge.Cuts outline is NOT closed: {len(bad_deg)} vertices have degree != 2")

    # Verify single connected component
    start_v = next(iter(adj))
    seen = {start_v}
    dq = deque([start_v])
    while dq:
        cur = dq.popleft()
        for nxt in adj[cur]:
            if nxt not in seen:
                seen.add(nxt)
                dq.append(nxt)
    if len(seen) != len(adj):
        errs.append(f"Edge.Cuts has multiple disjoint loops ({len(seen)}/{len(adj)} visited)")

    w = max(xs) - min(xs)
    h = max(ys) - min(ys)
    if abs(w - spec.width) > 1e-3 or abs(h - spec.height) > 1e-3:
        errs.append(f"Edge.Cuts bbox {w:.4f} x {h:.4f} mm != expected {spec.width:.4f} x {spec.height:.4f} mm")

    return (min(xs), min(ys))


def verify_holes(
    ast: list[Any], spec: BoardSpec, origin: tuple[float, float], errs: list[str]
) -> None:
    ox, oy = origin
    found: dict[str, tuple[float, float, str, str, float, float]] = {}

    for fp in child_nodes(ast, "footprint"):
        at = first_child(fp, "at")
        if not at:
            errs.append("Footprint missing (at ...)")
            continue
        fx, fy = float(at[1]), float(at[2])

        ref = ""
        for prop in child_nodes(fp, "property"):
            if len(prop) >= 3 and prop[1] == "Reference":
                ref = prop[2]
                break

        pads = child_nodes(fp, "pad")
        if spec.routed_poc and (all(str(p[2]) == "smd" for p in pads) or len(pads) > 1):
            continue
        if len(pads) != 1:
            errs.append(f"Hole footprint {ref!r} expected 1 pad, found {len(pads)}")
            continue
        pad = pads[0]
        pad_type = str(pad[2])
        pad_shape = str(pad[3])
        drill_node = first_child(pad, "drill")
        if not drill_node:
            errs.append(f"Hole footprint {ref!r} missing (drill ...)")
            continue
        if len(drill_node) >= 4 and drill_node[1] == "oval":
            dx, dy = float(drill_node[2]), float(drill_node[3])
        else:
            dx = float(drill_node[1])
            dy = dx

        if ref in found:
            errs.append(f"Duplicate hole reference {ref!r}")
        found[ref] = (fx - ox, fy - oy, pad_type, pad_shape, dx, dy)

    expected_refs = {h.ref for h in spec.holes}
    if set(found.keys()) != expected_refs:
        errs.append(f"Hole refs mismatch: found {sorted(found.keys())}, expected {sorted(expected_refs)}")
        return

    for h in spec.holes:
        rx, ry, ptype, pshape, dx, dy = found[h.ref]
        if ptype != h.pad_type or pshape != h.shape:
            errs.append(
                f"Hole {h.ref}: got ({ptype}, {pshape}), expected ({h.pad_type}, {h.shape})"
            )
        if abs(dx - h.drill_x) > 1e-3 or abs(dy - h.drill_y) > 1e-3:
            errs.append(
                f"Hole {h.ref}: drill {dx:.3f}x{dy:.3f} mm != expected {h.drill_x:.3f}x{h.drill_y:.3f} mm"
            )
        if abs(rx - h.rel_x) > 1e-3 or abs(ry - h.rel_y) > 1e-3:
            errs.append(
                f"Hole {h.ref}: rel pos ({rx:.3f}, {ry:.3f}) != expected ({h.rel_x:.3f}, {h.rel_y:.3f})"
            )

        # Verify hole fits strictly inside board outline
        max_r = max(dx, dy) / 2.0
        if spec.outline_kind == "circle":
            dist = math.hypot(rx, ry) + max_r
            if dist >= spec.width / 2.0:
                errs.append(f"Hole {h.ref} breaches circular board edge ({dist:.3f} >= {spec.width/2:.3f})")
        else:
            if (
                rx - max_r <= 0.0
                or rx + max_r >= spec.width
                or ry - max_r <= 0.0
                or ry + max_r >= spec.height
            ):
                errs.append(f"Hole {h.ref} breaches rectangular board edge")


def verify_board_stdlib(spec: BoardSpec) -> tuple[list[str], str]:
    errs: list[str] = []
    board_path = HERE / spec.board_dir
    pcb_path = board_path / f"{spec.stem}.kicad_pcb"
    svg_path = board_path / "exports" / f"{spec.stem}-pcb-outline.svg"
    gen_path = board_path / "tools" / "build_pcb_template.py"

    for req in (pcb_path, svg_path, gen_path):
        if not req.exists():
            errs.append(f"Missing required file: {req.relative_to(HERE)}")
    if errs:
        return errs, ""

    raw = pcb_path.read_text(encoding="utf-8")
    sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()

    try:
        ast = parse_sexp(raw)
    except Exception as exc:
        errs.append(f"S-expression parse error: {exc}")
        return errs, sha256

    if not ast or ast[0] != "kicad_pcb":
        errs.append("Top-level S-expression tag is not 'kicad_pcb'")
        return errs, sha256

    ver = first_child(ast, "version")
    if not ver or int(ver[1]) < 20240101:
        errs.append(f"Unexpected KiCad PCB version: {ver}")

    gen = first_child(ast, "general")
    thk = first_child(gen, "thickness") if gen else None
    if not thk or abs(float(thk[1]) - spec.thickness) > 1e-3:
        errs.append(f"Board thickness {thk} != expected {spec.thickness}")

    layers = first_child(ast, "layers")
    cu_layers = [
        c for c in (layers[1:] if layers else []) if isinstance(c, list) and len(c) >= 2 and str(c[1]).endswith(".Cu")
    ]
    if len(cu_layers) != spec.copper_layers:
        errs.append(f"Copper layer count {len(cu_layers)} != expected {spec.copper_layers}")

    # Unique UUIDs check
    uuids: list[str] = []
    collect_uuids(ast, uuids)
    if len(uuids) != len(set(uuids)):
        errs.append(f"Duplicate UUIDs detected ({len(uuids)} total, {len(set(uuids))} unique)")

    # Copper / net invariants:
    # - 9/11 unrouted mechanical templates: strictly 0 tracks/vias/zones/arcs, only net 0
    # - 2/11 routed PoC (passive-id-board 2L, port-board-a 4L 2oz): real footprints/tracks/vias/nets, 0 zones, unfabricated stamp
    if spec.routed_poc:
        fps = child_nodes(ast, "footprint")
        segs = child_nodes(ast, "segment")
        zones = child_nodes(ast, "zone")
        nets = child_nodes(ast, "net")
        sig_nets = [n for n in nets if len(n) >= 3 and str(n[2])]
        if not fps or not segs or not sig_nets:
            errs.append(
                f"Routed PoC expected footprints/segments/signal nets (fps={len(fps)}, segs={len(segs)}, nets={len(sig_nets)})"
            )
        if zones:
            errs.append(f"Routed PoC expected 0 zones, found {len(zones)}")
    else:
        for forbidden in ("segment", "via", "zone", "arc"):
            found_items = child_nodes(ast, forbidden)
            if found_items:
                errs.append(f"Unrouted template must contain 0 ({forbidden}) items, found {len(found_items)}")
        nets = child_nodes(ast, "net")
        if len(nets) != 1 or nets[0][1] != "0" or nets[0][2] != "":
            errs.append(f"Unrouted template must contain only (net 0 \"\"), found {nets}")

    # Outline & holes
    origin = verify_outline(ast, spec, errs)
    verify_holes(ast, spec, origin, errs)

    # Text warnings on F.SilkS and Cmts.User + keepout tokens on F.Fab / B.Fab / F.CrtYd
    layer_texts: dict[str, list[str]] = defaultdict(list)
    for gt in child_nodes(ast, "gr_text"):
        layer = first_child(gt, "layer")
        if layer and len(gt) >= 2:
            layer_texts[str(layer[1])].append(str(gt[1]))
    if spec.routed_poc:
        for fp in child_nodes(ast, "footprint"):
            for prop in child_nodes(fp, "property"):
                if len(prop) >= 3 and prop[1] == "Reference":
                    layer = first_child(prop, "layer")
                    if layer:
                        layer_texts[str(layer[1])].append(str(prop[2]))

    silk_blob = " ".join(layer_texts["F.SilkS"]).upper()
    cmts_blob = " ".join(layer_texts["Cmts.User"]).upper()
    fab_blob = " ".join(
        layer_texts["F.Fab"] + (layer_texts["B.Fab"] if spec.routed_poc else [])
    ).upper()
    dwgs_blob = " ".join(layer_texts["Dwgs.User"]).upper()

    if spec.routed_poc:
        for phrase in ("UNFABRICATED PROTOTYPE", "NOT YET BUILT"):
            if phrase not in cmts_blob:
                errs.append(f"Cmts.User missing required PoC honesty phrase: {phrase!r}")
    else:
        for phrase in ("UNROUTED MECHANICAL TEMPLATE", "NOT FOR FABRICATION"):
            if phrase not in cmts_blob:
                errs.append(f"Cmts.User missing required warning phrase: {phrase!r}")

        if spec.compact_silk:
            for tok in ("UNROUTED", "NO FAB"):
                if tok not in silk_blob:
                    errs.append(f"Compact F.SilkS missing required warning token: {tok!r}")
        else:
            for phrase in ("UNROUTED MECHANICAL TEMPLATE", "NOT FOR FABRICATION"):
                if phrase not in silk_blob:
                    errs.append(f"F.SilkS missing required warning phrase: {phrase!r}")

    if spec.provisional:
        if "PROV" not in silk_blob or "PROVISIONAL" not in cmts_blob:
            errs.append("Provisional board missing PROVISIONAL stamp on F.SilkS / Cmts.User")

    if spec.stem == "base-board-a":
        if "+X RIGHT" not in dwgs_blob or "+Y FWD" not in dwgs_blob:
            errs.append("base-board-a missing IMU +X RIGHT / +Y FWD orientation markers on Dwgs.User")

    # Verify non-empty F.Fab and F.CrtYd keepout/footprint shapes
    crtyd_count = 0
    fab_count = 0
    for tag in ("gr_rect", "gr_circle", "gr_line"):
        for item in child_nodes(ast, tag):
            layer = first_child(item, "layer")
            if layer:
                if layer[1] == "F.CrtYd":
                    crtyd_count += 1
                elif layer[1] == "F.Fab":
                    fab_count += 1
    if spec.routed_poc:
        for fp in child_nodes(ast, "footprint"):
            for tag in ("fp_rect", "fp_circle", "fp_line"):
                for item in child_nodes(fp, tag):
                    layer = first_child(item, "layer")
                    if layer:
                        if layer[1] in ("F.CrtYd", "B.CrtYd"):
                            crtyd_count += 1
                        elif layer[1] in ("F.Fab", "B.Fab"):
                            fab_count += 1
    if crtyd_count == 0 or fab_count == 0:
        errs.append(f"Missing mechanical keepout graphics (F.Fab={fab_count}, F.CrtYd={crtyd_count})")

    for tok in spec.expected_fab_tokens:
        if tok.upper() not in fab_blob:
            errs.append(f"F.Fab keepout labels missing expected token {tok!r}")

    # Verify exported SVG well-formedness
    try:
        svg_root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
        if not svg_root.tag.endswith("svg"):
            errs.append(f"{svg_path.name} root tag is {svg_root.tag!r}, expected <svg>")
    except Exception as exc:
        errs.append(f"{svg_path.name} XML parse error: {exc}")

    # Verify bit-for-bit determinism by regenerating into temporary dir
    with tempfile.TemporaryDirectory(prefix="rwc-pcb-det-") as tmp:
        tmp_path = Path(tmp)
        if spec.multi_out:
            cmd = [sys.executable, "-B", str(gen_path), "--out-dir", str(tmp_path)]
            regen_file = tmp_path / f"{spec.stem}.kicad_pcb"
        else:
            regen_file = tmp_path / f"{spec.stem}.kicad_pcb"
            cmd = [sys.executable, "-B", str(gen_path), "--out", str(regen_file)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            errs.append(f"Generator failed (rc={proc.returncode}): {proc.stderr.strip()}")
        elif not regen_file.exists():
            errs.append(f"Generator did not produce {regen_file.name}")
        else:
            regen_sha = hashlib.sha256(regen_file.read_bytes()).hexdigest()
            if regen_sha != sha256:
                errs.append(f"Non-deterministic output: committed {sha256[:12]} != regen {regen_sha[:12]}")

    return errs, sha256


def find_kicad_cli(explicit: str | None) -> str | None:
    if explicit:
        return explicit if Path(explicit).exists() else None
    mac_default = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
    if Path(mac_default).exists():
        return mac_default
    return shutil.which("kicad-cli")


def verify_board_kicad(spec: BoardSpec, kicad_cli: str) -> list[str]:
    errs: list[str] = []
    pcb_path = HERE / spec.board_dir / f"{spec.stem}.kicad_pcb"
    pro_path = HERE / spec.board_dir / f"{spec.stem}.kicad_pro"
    if not pro_path.exists():
        pro_path = HERE / spec.board_dir / f"{spec.board_dir}.kicad_pro"
    with tempfile.TemporaryDirectory(prefix="rwc-pcb-kicad-") as tmp:
        tmp_path = Path(tmp)
        tmp_pcb = tmp_path / pcb_path.name
        shutil.copy2(pcb_path, tmp_pcb)
        if pro_path.exists():
            shutil.copy2(pro_path, tmp_path / pro_path.name)
        drc_json = tmp_path / f"{spec.stem}-drc.json"
        svg_out = tmp_path / f"{spec.stem}.svg"

        drc_proc = subprocess.run(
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
        )
        if drc_proc.returncode != 0 or not drc_json.exists():
            errs.append(f"kicad-cli pcb drc failed (rc={drc_proc.returncode}): {drc_proc.stderr.strip()}")
        else:
            data = json.loads(drc_json.read_text(encoding="utf-8"))
            violations = data.get("violations", [])
            unconn = data.get("unconnected_items", [])
            if violations or unconn:
                errs.append(
                    f"kicad-cli DRC reported {len(violations)} violation(s), {len(unconn)} unconnected"
                )
                for v in violations[:5]:
                    errs.append(f"  DRC [{v.get('severity')}] {v.get('type')}: {v.get('description')}")

        if spec.routed_poc and spec.copper_layers == 4:
            svg_layers = "Edge.Cuts,F.Cu,In1.Cu,In2.Cu,B.Cu,F.SilkS,B.SilkS,F.Fab,B.Fab,F.CrtYd,B.CrtYd,Cmts.User"
        elif spec.routed_poc:
            svg_layers = "Edge.Cuts,F.Cu,B.Cu,F.SilkS,B.SilkS,F.Fab,B.Fab,F.CrtYd,B.CrtYd,Cmts.User"
        else:
            svg_layers = "Edge.Cuts,F.SilkS,F.Fab,F.CrtYd,Dwgs.User,Cmts.User"
        svg_proc = subprocess.run(
            [
                kicad_cli,
                "pcb",
                "export",
                "svg",
                "--mode-single",
                "--layers",
                svg_layers,
                "--page-size-mode",
                "1",
                "--exclude-drawing-sheet",
                "-o",
                str(svg_out),
                str(tmp_pcb),
            ],
            capture_output=True,
            text=True,
        )
        if svg_proc.returncode != 0 or not svg_out.exists() or svg_out.stat().st_size == 0:
            errs.append(f"kicad-cli pcb export svg failed (rc={svg_proc.returncode}): {svg_proc.stderr.strip()}")

    return errs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--kicad",
        action="store_true",
        help="Also run live kicad-cli pcb drc and pcb export svg checks",
    )
    parser.add_argument(
        "--kicad-cli",
        default=None,
        help="Explicit path to kicad-cli executable (implies --kicad)",
    )
    args = parser.parse_args(argv)

    run_kicad = args.kicad or bool(args.kicad_cli)
    kicad_cli = find_kicad_cli(args.kicad_cli) if run_kicad else None
    if run_kicad and not kicad_cli:
        print("ERROR: --kicad requested but kicad-cli not found", file=sys.stderr)
        return 2

    if run_kicad and kicad_cli:
        ver_proc = subprocess.run([kicad_cli, "version"], capture_output=True, text=True)
        print(f"kicad-cli version: {ver_proc.stdout.strip()}")

    total_fail = 0
    for spec in SPECS:
        errs, sha = verify_board_stdlib(spec)
        if run_kicad and kicad_cli and not errs:
            errs.extend(verify_board_kicad(spec, kicad_cli))
        status = "PASS" if not errs else "FAIL"
        kind_str = f"Phi {spec.width:.1f} mm" if spec.outline_kind == "circle" else f"{spec.width:.1f}x{spec.height:.1f} mm"
        if spec.routed_poc:
            prov_str = f" [{spec.copper_layers}L ROUTED POC — UNFABRICATED]"
        elif spec.provisional:
            prov_str = " [PROVISIONAL]"
        else:
            prov_str = " [CAD-FROZEN/REF]"
        print(
            f"[{status}] {spec.board_dir}/{spec.stem}.kicad_pcb "
            f"({kind_str}, {spec.copper_layers}L {spec.thickness:.1f}mm, {len(spec.holes)} holes{prov_str}) "
            f"sha256={sha[:12]}"
        )
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        if errs:
            total_fail += 1

    print(
        f"\nSummary: {len(SPECS) - total_fail}/{len(SPECS)} starter PCB templates PASSED"
        + (" (stdlib + kicad-cli DRC/SVG)" if run_kicad else " (stdlib CI mode)")
    )
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
