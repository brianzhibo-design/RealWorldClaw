#!/usr/bin/env python3
"""Verify RWC-H1A Remaining-5 unrouted mechanical starter KiCad 10 PCB templates.

Covers: head-board, base-board-a, hand-p1-board, hand-v1-board, passive-id-board.
Pure Python standard-library verifier (CI-ready without KiCad installed).
Pass --kicad to additionally run live `kicad-cli pcb drc --severity-all --format json`
and `kicad-cli pcb export svg` validation against KiCad 10.
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
    rel_x: float
    rel_y: float


@dataclass(frozen=True)
class BoardSpec:
    board_dir: str
    stem: str
    width: float
    height: float
    thickness: float
    copper_layers: int
    provisional: bool
    compact_silk: bool  # True for 10x10 mm board where 0.8 mm F.SilkS fits compact UNROUTED/NO FAB
    holes: tuple[HoleSpec, ...]
    expected_fab_tokens: tuple[str, ...]


SPECS: tuple[BoardSpec, ...] = (
    BoardSpec(
        board_dir="head-board",
        stem="head-board",
        width=50.0,
        height=40.0,
        thickness=1.6,
        copper_layers=4,
        provisional=False,
        compact_silk=False,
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
        width=60.0,
        height=56.0,
        thickness=1.6,
        copper_layers=4,
        provisional=False,
        compact_silk=False,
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
        width=36.0,
        height=30.0,
        thickness=1.6,
        copper_layers=4,
        provisional=True,
        compact_silk=False,
        holes=(
            HoleSpec("H1", "np_thru_hole", "circle", 2.20, 2.20, 3.5, 5.0),
            HoleSpec("H2", "np_thru_hole", "circle", 2.20, 2.20, 3.5, 25.0),
        ),
        expected_fab_tokens=("J1A MF6P", "J1B GH8P", "J2 PH3P", "J3 GH4P", "NAU7802"),
    ),
    BoardSpec(
        board_dir="hand-v1-board",
        stem="hand-v1-board",
        width=20.0,
        height=26.0,
        thickness=1.6,
        copper_layers=4,
        provisional=True,
        compact_silk=False,
        holes=(
            HoleSpec("H1", "np_thru_hole", "circle", 2.20, 2.20, 2.5, 2.5),
            HoleSpec("H2", "np_thru_hole", "circle", 2.20, 2.20, 17.5, 23.5),
        ),
        expected_fab_tokens=("J1A MF6P", "J1B GH8P", "XGZP6847A", "VAC", "J2/J3", "J4"),
    ),
    BoardSpec(
        board_dir="passive-id-board",
        stem="passive-id-board",
        width=10.0,
        height=10.0,
        thickness=1.6,
        copper_layers=2,
        provisional=False,
        compact_silk=True,
        holes=(),
        expected_fab_tokens=("J1 6P", "DS28E07", "J2 T1", "UGND"),
    ),
)


def parse_sexp(text: str) -> list[Any]:
    tokens: list[tuple[str, str]] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
        elif ch in "()":
            tokens.append(("P", ch))
            i += 1
        elif ch == '"':
            i += 1
            buf: list[str] = []
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    buf.append("\n" if nxt == "n" else ("\t" if nxt == "t" else nxt))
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


def collect_uuids(node: list[Any], out: list[str]) -> None:
    for c in node[1:]:
        if isinstance(c, list) and c:
            if c[0] == "uuid" and len(c) == 2 and isinstance(c[1], str):
                out.append(c[1])
            else:
                collect_uuids(c, out)


def verify_rect_outline(ast: list[Any], spec: BoardSpec, errs: list[str]) -> tuple[float, float]:
    edge_lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for gl in child_nodes(ast, "gr_line"):
        layer = first_child(gl, "layer")
        if layer and layer[1] == "Edge.Cuts":
            st = first_child(gl, "start")
            en = first_child(gl, "end")
            if st and en:
                edge_lines.append(((float(st[1]), float(st[2])), (float(en[1]), float(en[2]))))

    if len(edge_lines) < 4:
        errs.append(f"Edge.Cuts expected >=4 closed gr_line segments, got {len(edge_lines)}")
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
        errs.append(f"Edge.Cuts outline NOT closed ({len(bad_deg)} vertices degree != 2)")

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
        errs.append(f"Edge.Cuts bbox {w:.4f}x{h:.4f} mm != expected {spec.width:.4f}x{spec.height:.4f} mm")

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
        if len(pads) != 1:
            errs.append(f"Hole footprint {ref!r} expected 1 pad, found {len(pads)}")
            continue
        pad = pads[0]
        drill_node = first_child(pad, "drill")
        if not drill_node:
            errs.append(f"Hole footprint {ref!r} missing (drill ...)")
            continue
        dx = float(drill_node[2]) if (len(drill_node) >= 4 and drill_node[1] == "oval") else float(drill_node[1])
        dy = float(drill_node[3]) if (len(drill_node) >= 4 and drill_node[1] == "oval") else dx
        found[ref] = (fx - ox, fy - oy, str(pad[2]), str(pad[3]), dx, dy)

    expected_refs = {h.ref for h in spec.holes}
    if set(found.keys()) != expected_refs:
        errs.append(f"Hole refs mismatch: found {sorted(found.keys())}, expected {sorted(expected_refs)}")
        return

    for h in spec.holes:
        rx, ry, ptype, pshape, dx, dy = found[h.ref]
        if ptype != h.pad_type or pshape != h.shape:
            errs.append(f"Hole {h.ref}: got ({ptype}, {pshape}), expected ({h.pad_type}, {h.shape})")
        if abs(dx - h.drill_x) > 1e-3 or abs(dy - h.drill_y) > 1e-3:
            errs.append(f"Hole {h.ref}: drill {dx:.3f}x{dy:.3f} != expected {h.drill_x:.3f}x{h.drill_y:.3f}")
        if abs(rx - h.rel_x) > 1e-3 or abs(ry - h.rel_y) > 1e-3:
            errs.append(f"Hole {h.ref}: rel ({rx:.3f}, {ry:.3f}) != expected ({h.rel_x:.3f}, {h.rel_y:.3f})")
        r_max = max(dx, dy) / 2.0
        if rx - r_max <= 0 or rx + r_max >= spec.width or ry - r_max <= 0 or ry + r_max >= spec.height:
            errs.append(f"Hole {h.ref} breaches board edge")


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
        errs.append("Top-level tag is not 'kicad_pcb'")
        return errs, sha256

    ver = first_child(ast, "version")
    if not ver or int(ver[1]) < 20240101:
        errs.append(f"Unexpected KiCad version: {ver}")

    gen = first_child(ast, "general")
    thk = first_child(gen, "thickness") if gen else None
    if not thk or abs(float(thk[1]) - spec.thickness) > 1e-3:
        errs.append(f"Thickness {thk} != expected {spec.thickness}")

    layers = first_child(ast, "layers")
    cu_layers = [
        c for c in (layers[1:] if layers else []) if isinstance(c, list) and len(c) >= 2 and str(c[1]).endswith(".Cu")
    ]
    if len(cu_layers) != spec.copper_layers:
        errs.append(f"Copper layers {len(cu_layers)} != expected {spec.copper_layers}")

    uuids: list[str] = []
    collect_uuids(ast, uuids)
    if len(uuids) != len(set(uuids)):
        errs.append(f"Duplicate UUIDs ({len(uuids)} total, {len(set(uuids))} unique)")

    for forbidden in ("segment", "via", "zone", "arc"):
        if child_nodes(ast, forbidden):
            errs.append(f"Unrouted template must contain 0 ({forbidden}) items")
    nets = child_nodes(ast, "net")
    if len(nets) != 1 or nets[0][1] != "0" or nets[0][2] != "":
        errs.append(f"Unrouted template must contain only (net 0 \"\"), found {nets}")

    origin = verify_rect_outline(ast, spec, errs)
    verify_holes(ast, spec, origin, errs)

    layer_texts: dict[str, list[str]] = defaultdict(list)
    for gt in child_nodes(ast, "gr_text"):
        layer = first_child(gt, "layer")
        if layer and len(gt) >= 2:
            layer_texts[str(layer[1])].append(str(gt[1]))

    silk_blob = " ".join(layer_texts["F.SilkS"]).upper()
    cmts_blob = " ".join(layer_texts["Cmts.User"]).upper()
    fab_blob = " ".join(layer_texts["F.Fab"]).upper()
    dwgs_blob = " ".join(layer_texts["Dwgs.User"]).upper()

    for phrase in ("UNROUTED MECHANICAL TEMPLATE", "NOT FOR FABRICATION"):
        if phrase not in cmts_blob:
            errs.append(f"Cmts.User missing required phrase: {phrase!r}")

    if spec.compact_silk:
        for tok in ("UNROUTED", "NO FAB"):
            if tok not in silk_blob:
                errs.append(f"Compact F.SilkS missing {tok!r}")
    else:
        for phrase in ("UNROUTED MECHANICAL TEMPLATE", "NOT FOR FABRICATION"):
            if phrase not in silk_blob:
                errs.append(f"F.SilkS missing required phrase: {phrase!r}")

    if spec.provisional:
        if "PROV" not in silk_blob or "PROVISIONAL" not in cmts_blob:
            errs.append("Provisional board missing PROVISIONAL stamp on F.SilkS / Cmts.User")

    if spec.stem == "base-board-a":
        if "+X RIGHT" not in dwgs_blob or "+Y FWD" not in dwgs_blob:
            errs.append("base-board-a missing IMU +X RIGHT / +Y FWD orientation markers on Dwgs.User")

    crtyd_count = sum(
        1
        for tag in ("gr_rect", "gr_circle", "gr_line")
        for item in child_nodes(ast, tag)
        if (ly := first_child(item, "layer")) and ly[1] == "F.CrtYd"
    )
    fab_count = sum(
        1
        for tag in ("gr_rect", "gr_circle", "gr_line")
        for item in child_nodes(ast, tag)
        if (ly := first_child(item, "layer")) and ly[1] == "F.Fab"
    )
    if crtyd_count == 0 or fab_count == 0:
        errs.append(f"Missing mechanical keepouts (F.Fab={fab_count}, F.CrtYd={crtyd_count})")

    for tok in spec.expected_fab_tokens:
        if tok.upper() not in fab_blob:
            errs.append(f"F.Fab missing expected keepout token {tok!r}")

    try:
        svg_root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
        if not svg_root.tag.endswith("svg"):
            errs.append(f"{svg_path.name} root tag is {svg_root.tag!r}, expected <svg>")
    except Exception as exc:
        errs.append(f"{svg_path.name} XML parse error: {exc}")

    with tempfile.TemporaryDirectory(prefix="rwc-pcb2-det-") as tmp:
        regen = Path(tmp) / f"{spec.stem}.kicad_pcb"
        proc = subprocess.run(
            [sys.executable, "-B", str(gen_path), "--out", str(regen)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0 or not regen.exists():
            errs.append(f"Generator failed (rc={proc.returncode}): {proc.stderr.strip()}")
        else:
            regen_sha = hashlib.sha256(regen.read_bytes()).hexdigest()
            if regen_sha != sha256:
                errs.append(f"Non-deterministic output: {sha256[:12]} != {regen_sha[:12]}")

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
    with tempfile.TemporaryDirectory(prefix="rwc-pcb2-kicad-") as tmp:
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

        svg_proc = subprocess.run(
            [
                kicad_cli,
                "pcb",
                "export",
                "svg",
                "--mode-single",
                "--layers",
                "Edge.Cuts,F.SilkS,F.Fab,F.CrtYd,Dwgs.User,Cmts.User",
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
        prov_str = " [PROVISIONAL]" if spec.provisional else " [CAD-REF]"
        print(
            f"[{status}] {spec.board_dir}/{spec.stem}.kicad_pcb "
            f"({spec.width:.1f}x{spec.height:.1f} mm, {spec.copper_layers}L {spec.thickness:.1f}mm, "
            f"{len(spec.holes)} holes{prov_str}) sha256={sha[:12]}"
        )
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        if errs:
            total_fail += 1

    print(
        f"\nSummary: {len(SPECS) - total_fail}/{len(SPECS)} rest-5 starter PCB templates PASSED"
        + (" (stdlib + kicad-cli DRC/SVG)" if run_kicad else " (stdlib CI mode)")
    )
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
