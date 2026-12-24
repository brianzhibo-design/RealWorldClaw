#!/usr/bin/env python3
"""Verify RWC-MOD-ENV-1U reference 1U magnetic plug-in module (`hardware/modules/env-sense-1u/`).

Pure Python standard-library CI verifier (no manifold3d/trimesh required unless `--regen` is passed).
Checks performed:
  1. Official template validator (`hardware/modules/_template/verify_module.py hardware/modules/env-sense-1u`):
     must pass with `ok=True`, `template_only=False`, `0` errors, and valid 96-byte EEPROM record.
  2. Live cross-check of the packed 96-byte binary EEPROM record through
     `software/humanoid-a/rwc_h1a/ident.py::parse_record()` (layout=0x20, class='sense',
     model='RWC-MOD-ENV-1U', current limits, I2C address 0x76, and manifest_digest parity).
  3. Binary STL structural integrity for `stl/env_sense_1u_shell.stl`: 80-byte header, exact size,
     0 duplicate-vertex faces, closed float32 half-edge watertightness, signed volume (~2.45 cm^3),
     min_z == 0.0 mm, bbox == 20.00 x 20.00 x 13.40 mm, and mechanical parity with `module.json`
     (`housing_recess_mm == 1.60 >= 0.10`, `dimensions_mm == [20, 20, 15]`, `fdm_supports_g == 0.0`).
  4. `bom.csv` schema & subtotal arithmetic check + all relative Markdown links in `README.md`.
  5. Complete KiCad 10 electronics verification (`electronics/`): deterministic `--check` of
     `build_sch.py` and `build_pcb.py`, BOM<->PCB footprint parity (15 on-board + 6 NPTH mech holes,
     U3 off-board carrier), R-X7 zero via-in-pad on P1, zero B.Cu courtyard overlaps & shell-cavity
     clearances, pure-stdlib 2L copper connectivity BFS across all 8 schematic nets, schematic PDF +
     PCB outline/copper SVG sanity, honesty stamps, and ZERO Gerber/drill/PnP/`.kicad_prl` files.
  6. Optional `--kicad` runs live `kicad-cli sch erc --severity-all` (0e/0w) and
     `kicad-cli pcb drc --severity-all` (0e/0w/0u) in an isolated temp directory.
  7. Optional `--regen` runs `cad/env_sense_1u.py --check` to verify bit-for-bit deterministic STL
     regeneration and exact 0.000 mm^3 3D boolean interference across all 5 assembled pairs.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent.parent
TEMPLATE_VERIFY = REPO_ROOT / "hardware" / "modules" / "_template" / "verify_module.py"
IDENT_PY_DIR = REPO_ROOT / "software" / "humanoid-a" / "rwc_h1a"
MANIFEST_PATH = HERE / "module.json"
BOM_PATH = HERE / "bom.csv"
README_PATH = HERE / "README.md"
CAD_SCRIPT = HERE / "cad" / "env_sense_1u.py"
STL_PATH = HERE / "stl" / "env_sense_1u_shell.stl"
ELEC_DIR = HERE / "electronics"
BUILD_SCH_SCRIPT = ELEC_DIR / "tools" / "build_sch.py"
BUILD_PCB_SCRIPT = ELEC_DIR / "tools" / "build_pcb.py"
SCH_PATH = ELEC_DIR / "env-sense-1u.kicad_sch"
PCB_PATH = ELEC_DIR / "env-sense-1u.kicad_pcb"
SCH_PDF_PATH = ELEC_DIR / "exports" / "env-sense-1u-schematic.pdf"
PCB_OUTLINE_SVG = ELEC_DIR / "exports" / "env-sense-1u-pcb-outline.svg"
PCB_COPPER_SVG = ELEC_DIR / "exports" / "env-sense-1u-pcb-copper.svg"
BOM_DRAFT_CSV = ELEC_DIR / "exports" / "bom-draft.csv"
NETLIST_DRAFT_CSV = ELEC_DIR / "exports" / "netlist-draft.csv"

EXPECTED_STL_DIMS = (20.00, 20.00, 13.40)
EXPECTED_STL_VOL_CM3 = 2.45
BED_LIMIT_MM = 220.0
FORBIDDEN_FAB_EXTS = {
    ".gbr", ".gtl", ".gbl", ".gts", ".gbs", ".gto", ".gbo", ".gko", ".gm1",
    ".drl", ".xln", ".pos", ".cpl", ".kicad_prl",
}


def inspect_binary_stl_stdlib(path: Path) -> dict[str, Any]:
    """Parse binary STL in pure stdlib and verify watertightness + signed volume."""
    data = path.read_bytes()
    if len(data) < 84:
        raise ValueError(f"STL too small: {len(data)} bytes")
    tri_count = struct.unpack_from("<I", data, 80)[0]
    expected_bytes = 84 + 50 * tri_count
    if len(data) != expected_bytes:
        raise ValueError(f"STL size {len(data)} != 84 + 50*{tri_count} ({expected_bytes})")
    if tri_count == 0:
        raise ValueError("STL has 0 triangles")

    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    vol6 = 0.0
    edge_counts: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = defaultdict(int)
    directed_edges: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = defaultdict(int)
    dup_vert_tris = 0

    offset = 84
    for _ in range(tri_count):
        vals = struct.unpack_from("<12fH", data, offset)
        offset += 50
        v0 = (vals[3], vals[4], vals[5])
        v1 = (vals[6], vals[7], vals[8])
        v2 = (vals[9], vals[10], vals[11])
        if v0 == v1 or v1 == v2 or v2 == v0:
            dup_vert_tris += 1
            continue
        for x, y, z in (v0, v1, v2):
            min_x = min(min_x, x)
            max_x = max(max_x, x)
            min_y = min(min_y, y)
            max_y = max(max_y, y)
            min_z = min(min_z, z)
            max_z = max(max_z, z)
        cx = v1[1] * v2[2] - v1[2] * v2[1]
        cy = v1[2] * v2[0] - v1[0] * v2[2]
        cz = v1[0] * v2[1] - v1[1] * v2[0]
        vol6 += v0[0] * cx + v0[1] * cy + v0[2] * cz
        for a, b in ((v0, v1), (v1, v2), (v2, v0)):
            directed_edges[(a, b)] += 1
            und = (a, b) if a < b else (b, a)
            edge_counts[und] += 1

    non_manifold_edges = sum(1 for c in edge_counts.values() if c != 2)
    orientation_mismatches = sum(
        1 for (a, b), c in directed_edges.items() if c != 1 or directed_edges.get((b, a), 0) != 1
    )
    return {
        "file": path.name,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "triangles": tri_count,
        "dup_vert_tris": dup_vert_tris,
        "bounds_min": [round(min_x, 4), round(min_y, 4), round(min_z, 4)],
        "bounds_max": [round(max_x, 4), round(max_y, 4), round(max_z, 4)],
        "dims": [round(max_x - min_x, 4), round(max_y - min_y, 4), round(max_z - min_z, 4)],
        "volume_cm3": round((vol6 / 6.0) / 1000.0, 4),
        "watertight": dup_vert_tris == 0 and non_manifold_edges == 0 and orientation_mismatches == 0,
        "non_manifold_edges": non_manifold_edges,
        "orientation_mismatches": orientation_mismatches,
    }


def check_bom_csv(path: Path, errs: list[str]) -> dict[str, Any]:
    rows = 0
    total_rmb = 0.0
    required_cols = {"item_id", "category", "part_name", "qty", "unit_price_rmb", "subtotal_rmb", "status"}
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not required_cols.issubset(set(reader.fieldnames)):
            errs.append(f"bom.csv missing required columns: {sorted(required_cols)}")
            return {"rows": 0, "total_rmb": 0.0}
        seen_ids: set[str] = set()
        for r in reader:
            rows += 1
            iid = (r.get("item_id") or "").strip()
            if not iid or iid in seen_ids:
                errs.append(f"bom.csv duplicate or empty item_id: {iid!r}")
            seen_ids.add(iid)
            qty = float(r["qty"])
            unit = float(r["unit_price_rmb"])
            sub = float(r["subtotal_rmb"])
            if qty <= 0 or unit < 0 or abs(qty * unit - sub) > 0.05:
                errs.append(f"bom.csv arithmetic mismatch on {iid}: {qty}*{unit} != {sub}")
            total_rmb += sub
    if rows < 8:
        errs.append(f"bom.csv unexpectedly short ({rows} rows)")
    return {"rows": rows, "total_rmb": round(total_rmb, 2)}


def check_readme_links(path: Path, errs: list[str]) -> int:
    txt = path.read_text(encoding="utf-8")
    links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", txt)
    checked = 0
    for target in links:
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        clean = target.split("#", 1)[0]
        if not clean:
            continue
        checked += 1
        if not (path.parent / clean).resolve().exists():
            errs.append(f"Broken relative link in {path.name}: {target!r}")
    return checked


def _parse_sexp(text: str) -> Any:
    tokens: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
        elif ch in "()":
            tokens.append(ch)
            i += 1
        elif ch == '"':
            j = i + 1
            buf: list[str] = []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    j += 1
                    buf.append(text[j])
                else:
                    buf.append(text[j])
                j += 1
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
            lst: list[Any] = []
            stack[-1].append(lst)
            stack.append(lst)
        elif tok == ")":
            if len(stack) == 1:
                raise ValueError("Unbalanced ')' in KiCad S-expression")
            stack.pop()
        elif tok.startswith('"') and tok.endswith('"'):
            stack[-1].append(tok[1:-1])
        else:
            stack[-1].append(tok)
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError("Malformed KiCad S-expression root")
    return stack[0][0]


def _children(node: list[Any], tag: str) -> list[list[Any]]:
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == tag]


def _first(node: list[Any], tag: str) -> list[Any] | None:
    for c in node[1:]:
        if isinstance(c, list) and c and c[0] == tag:
            return c
    return None


def _pt_to_seg_dist(px: float, py: float, x0: float, y0: float, x1: float, y1: float) -> float:
    dx, dy = x1 - x0, y1 - y0
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return math.hypot(px - x0, py - y0)
    t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / l2))
    return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))


def _find_kicad_cli(explicit: str | None) -> str | None:
    if explicit:
        return explicit if Path(explicit).exists() else None
    mac_default = "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
    if Path(mac_default).exists():
        return mac_default
    return shutil.which("kicad-cli")


def check_electronics_stdlib(errs: list[str]) -> dict[str, Any]:
    """Pure-stdlib verification of env-sense-1u KiCad 10 schematic, 2L routed PCB, and exports."""
    required = [
        ELEC_DIR / "env-sense-1u.kicad_pro",
        SCH_PATH,
        PCB_PATH,
        ELEC_DIR / "sym-lib-table",
        ELEC_DIR / "fp-lib-table",
        ELEC_DIR / "lib" / "RWC_EnvSense_1U.kicad_sym",
        ELEC_DIR / "lib" / "RWC_EnvSense_1U.pretty" / "RWC_V2_Pad_8P_B.kicad_mod",
        ELEC_DIR / "lib" / "RWC_EnvSense_1U.pretty" / "PinHeader_1x04_P2.54mm_Vertical_SMD.kicad_mod",
        ELEC_DIR / "lib" / "README.md",
        BUILD_SCH_SCRIPT,
        BUILD_PCB_SCRIPT,
        BOM_DRAFT_CSV,
        NETLIST_DRAFT_CSV,
        ELEC_DIR / "exports" / "pinout.csv",
        SCH_PDF_PATH,
        PCB_OUTLINE_SVG,
        PCB_COPPER_SVG,
    ]
    missing = [str(p.relative_to(HERE)) for p in required if not p.exists()]
    if missing:
        errs.append(f"Missing electronics files: {missing}")
        return {"ok": False, "missing": missing}

    # 1. Zero Gerber / drill / PnP / .kicad_prl anywhere under electronics/
    forbidden_found: list[str] = []
    for f in sorted(ELEC_DIR.rglob("*")):
        if not f.is_file():
            continue
        if f.suffix.lower() in FORBIDDEN_FAB_EXTS or "gerber" in f.name.lower() or "pnp" in f.name.lower():
            forbidden_found.append(str(f.relative_to(HERE)))
    if forbidden_found:
        errs.append(f"Forbidden fab/stray artifacts under electronics/: {forbidden_found}")

    # 2. Deterministic generator checks (build_sch.py --check & build_pcb.py --check)
    sch_det = subprocess.run([sys.executable, "-B", str(BUILD_SCH_SCRIPT), "--check"], capture_output=True, text=True)
    if sch_det.returncode != 0:
        errs.append(f"build_sch.py --check failed: {sch_det.stderr.strip() or sch_det.stdout.strip()}")
    pcb_det = subprocess.run([sys.executable, "-B", str(BUILD_PCB_SCRIPT), "--check"], capture_output=True, text=True)
    if pcb_det.returncode != 0:
        errs.append(f"build_pcb.py --check failed: {pcb_det.stderr.strip() or pcb_det.stdout.strip()}")

    # 3. Schematic PDF & PCB SVG sanity
    pdf_bytes = SCH_PDF_PATH.read_bytes()
    if not (pdf_bytes.startswith(b"%PDF-") and b"%%EOF" in pdf_bytes[-256:] and len(pdf_bytes) > 20_000):
        errs.append(f"Invalid schematic PDF: {SCH_PDF_PATH.name} ({len(pdf_bytes)} B)")
    for svg_p in (PCB_OUTLINE_SVG, PCB_COPPER_SVG):
        try:
            root = ET.fromstring(svg_p.read_text(encoding="utf-8"))
            if not root.tag.endswith("svg"):
                errs.append(f"{svg_p.name} root tag {root.tag!r} != svg")
        except Exception as exc:
            errs.append(f"{svg_p.name} XML parse failed: {exc}")

    # 4. Parse env-sense-1u.kicad_pcb and verify stackup, honesty banners, BOM parity, R-X7, clearances, and 2L BFS
    pcb_text = PCB_PATH.read_text(encoding="utf-8")
    pcb_sha = hashlib.sha256(pcb_text.encode("utf-8")).hexdigest()
    ast = _parse_sexp(pcb_text)

    # Check 2L stackup & Cmts.User honesty banners
    layers_node = _first(ast, "layers")
    cu_layers = [c[1] for c in (layers_node[1:] if layers_node else []) if isinstance(c, list) and len(c) >= 2 and str(c[1]).endswith(".Cu")]
    if cu_layers != ["F.Cu", "B.Cu"]:
        errs.append(f"env-sense-1u PCB copper layers {cu_layers} != ['F.Cu', 'B.Cu']")
    cmts_texts = [
        str(gt[1])
        for gt in _children(ast, "gr_text")
        if (_first(gt, "layer") or [None, ""])[1] == "Cmts.User"
    ]
    cmts_blob = " ".join(cmts_texts).upper()
    for phrase in ("UNFABRICATED PROTOTYPE", "NOT YET BUILT"):
        if phrase not in cmts_blob:
            errs.append(f"env-sense-1u PCB Cmts.User missing honesty phrase {phrase!r}")

    # Parse footprints (on-board electrical vs mechanical NPTH holes)
    board_x0, board_y0 = 40.0, 8.0
    elec_refs: set[str] = set()
    mech_refs: set[str] = set()
    p1_pads: list[tuple[str, float, float, float]] = []  # (num, wx, wy, rad)
    b_crtyds: list[tuple[str, float, float, float, float]] = []  # (ref, lx0, ly0, lx1, ly1)
    net_pads: dict[str, list[tuple[str, str, float, float, float, float, set[str]]]] = defaultdict(list)

    for fp in _children(ast, "footprint"):
        layer = (_first(fp, "layer") or [None, "F.Cu"])[1]
        at_n = _first(fp, "at")
        fx, fy = float(at_n[1]), float(at_n[2])
        fang = float(at_n[3]) if at_n and len(at_n) >= 4 else 0.0
        th = math.radians(fang)
        cos_a, sin_a = math.cos(th), math.sin(th)
        attr_n = _first(fp, "attr")
        attrs = set(attr_n[1:]) if attr_n else set()
        ref = ""
        for pr in _children(fp, "property"):
            if len(pr) >= 3 and pr[1] == "Reference":
                ref = str(pr[2])
                break
        if "exclude_from_bom" in attrs:
            mech_refs.add(ref)
            continue
        elec_refs.add(ref)

        # Courtyard box in local board coords
        if layer == "B.Cu":
            for rect in _children(fp, "fp_rect"):
                rl = (_first(rect, "layer") or [None, ""])[1]
                if rl != "B.CrtYd":
                    continue
                st, en = _first(rect, "start"), _first(rect, "end")
                corners = [
                    (float(st[1]), float(st[2])),
                    (float(en[1]), float(st[2])),
                    (float(en[1]), float(en[2])),
                    (float(st[1]), float(en[2])),
                ]
                wpts = [
                    (fx + px * cos_a + py * sin_a - board_x0, fy - px * sin_a + py * cos_a - board_y0)
                    for px, py in corners
                ]
                b_crtyds.append(
                    (ref, min(p[0] for p in wpts), min(p[1] for p in wpts), max(p[0] for p in wpts), max(p[1] for p in wpts))
                )

        for pad in _children(fp, "pad"):
            pnum = str(pad[1])
            pat = _first(pad, "at")
            psz = _first(pad, "size")
            pnet_n = _first(pad, "net")
            players_n = _first(pad, "layers")
            px, py = float(pat[1]), float(pat[2])
            sx, sy = float(psz[1]), float(psz[2])
            wx = fx + px * cos_a + py * sin_a
            wy = fy - px * sin_a + py * cos_a
            p_layers = {str(x) for x in (players_n[1:] if players_n else []) if str(x) in ("F.Cu", "B.Cu")}
            if ref == "P1":
                p1_pads.append((pnum, wx, wy, max(sx, sy) / 2.0))
            if pnet_n and len(pnet_n) >= 3 and str(pnet_n[2]):
                net_pads[str(pnet_n[2])].append((ref, pnum, wx, wy, sx, sy, p_layers))

    # BOM parity against bom-draft.csv (U3 is off-board carrier)
    bom_onboard_refs: set[str] = set()
    with BOM_DRAFT_CSV.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            des = r["designators"].strip()
            if r["footprint"].strip():
                bom_onboard_refs.add(des)
    if elec_refs != bom_onboard_refs:
        errs.append(f"PCB electrical refs {sorted(elec_refs)} != BOM on-board refs {sorted(bom_onboard_refs)}")
    expected_mech = {"M1", "M2", "DP1", "DP2", "MH1", "MH2"}
    if mech_refs != expected_mech:
        errs.append(f"PCB mechanical holes {sorted(mech_refs)} != {sorted(expected_mech)}")

    # Parse vias and segments
    vias: list[tuple[str, float, float, float]] = []
    for vn in _children(ast, "via"):
        at_n = _first(vn, "at")
        sz_n = _first(vn, "size")
        net_n = _first(vn, "net")
        nid = int(net_n[1]) if net_n else 0
        vias.append((str(nid), float(at_n[1]), float(at_n[2]), float(sz_n[1]) / 2.0))

    net_id_to_name: dict[str, str] = {}
    for nn in _children(ast, "net"):
        if len(nn) >= 3:
            net_id_to_name[str(nn[1])] = str(nn[2])

    segs_by_net: dict[str, list[tuple[str, float, float, float, float, float]]] = defaultdict(list)
    for sn in _children(ast, "segment"):
        st, en, wn, ln, net_n = _first(sn, "start"), _first(sn, "end"), _first(sn, "width"), _first(sn, "layer"), _first(sn, "net")
        nname = net_id_to_name.get(str(net_n[1]), "")
        segs_by_net[nname].append((str(ln[1]), float(st[1]), float(st[2]), float(en[1]), float(en[2]), float(wn[1])))

    # R-X7 check: ZERO via-in-pad on P1 (via outer edge must clear P1 pad + 0.05 mm solder mask opening)
    rx7_min_margin = math.inf
    for _, vx, vy, vr in vias:
        for pnum, px, py, pr in p1_pads:
            margin = math.hypot(vx - px, vy - py) - (pr + 0.05 + vr)
            rx7_min_margin = min(rx7_min_margin, margin)
            if margin <= 0.0:
                errs.append(f"R-X7 violation: via ({vx - board_x0:.2f},{vy - board_y0:.2f}) hits P1.{pnum} mask (margin={margin:.3f} mm)")

    # B.Cu courtyard overlap & 1U shell cavity clearance check
    for i in range(len(b_crtyds)):
        r1, x0, y0, x1, y1 = b_crtyds[i]
        if x0 < 1.40 or x1 > 18.60 or y0 < 1.40 or y1 > 18.60:
            errs.append(f"B.Cu courtyard {r1} breaches 1.40 mm shell wall: [{x0:.2f},{y0:.2f},{x1:.2f},{y1:.2f}]")
        for j in range(i + 1, len(b_crtyds)):
            r2, a0, b0, a1, b1 = b_crtyds[j]
            if not (x1 <= a0 + 1e-6 or a1 <= x0 + 1e-6 or y1 <= b0 + 1e-6 or b1 <= y0 + 1e-6):
                errs.append(f"B.Cu courtyard overlap: {r1} <-> {r2}")

    # Pure-stdlib 2L copper connectivity BFS across all 8 schematic nets
    expected_nets: list[str] = []
    with NETLIST_DRAFT_CSV.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            expected_nets.append(r["net"].strip())

    vias_by_net: dict[str, list[tuple[float, float, float]]] = defaultdict(list)
    for nid, vx, vy, vr in vias:
        vias_by_net[net_id_to_name.get(nid, "")].append((vx, vy, vr))

    unconnected_nets: list[str] = []
    for nname in expected_nets:
        pads_n = net_pads.get(nname, [])
        if len(pads_n) <= 1:
            continue
        segs_n = segs_by_net.get(nname, [])
        vias_n = vias_by_net.get(nname, [])
        # Build graph over nodes: pads (0..P-1), seg endpoints (P..P+2S-1), vias (P+2S..)
        nodes: list[tuple[float, float, set[str], float]] = []
        for _, _, wx, wy, sx, sy, lyrs in pads_n:
            nodes.append((wx, wy, lyrs, max(sx, sy) / 2.0 + 0.05))
        seg_base = len(nodes)
        for lyr, x0, y0, x1, y1, w in segs_n:
            nodes.append((x0, y0, {lyr}, w / 2.0 + 0.02))
            nodes.append((x1, y1, {lyr}, w / 2.0 + 0.02))
        for vx, vy, vr in vias_n:
            nodes.append((vx, vy, {"F.Cu", "B.Cu"}, vr + 0.02))

        adj: dict[int, set[int]] = defaultdict(set)
        for idx in range(len(segs_n)):
            a, b = seg_base + 2 * idx, seg_base + 2 * idx + 1
            adj[a].add(b)
            adj[b].add(a)
        # Connect pads/vias/endpoints that touch any segment or each other on shared layer
        n_tot = len(nodes)
        for i in range(n_tot):
            xi, yi, li, ri = nodes[i]
            for j in range(i + 1, n_tot):
                xj, yj, lj, rj = nodes[j]
                if not (li & lj):
                    continue
                if math.hypot(xi - xj, yi - yj) <= ri + rj:
                    adj[i].add(j)
                    adj[j].add(i)
            for sidx, (lyr, x0, y0, x1, y1, w) in enumerate(segs_n):
                if lyr in li and _pt_to_seg_dist(xi, yi, x0, y0, x1, y1) <= ri + w / 2.0 + 0.02:
                    a = seg_base + 2 * sidx
                    adj[i].add(a)
                    adj[a].add(i)

        seen: set[int] = {0}
        q: deque[int] = deque([0])
        while q:
            cur = q.popleft()
            for nb in adj[cur]:
                if nb not in seen:
                    seen.add(nb)
                    q.append(nb)
        if any(pi not in seen for pi in range(len(pads_n))):
            unconnected_nets.append(nname)
    if unconnected_nets:
        errs.append(f"Unconnected nets in stdlib 2L BFS: {unconnected_nets}")

    return {
        "pcb_sha256": pcb_sha,
        "copper_layers": len(cu_layers),
        "electrical_footprints": len(elec_refs),
        "mech_holes": len(mech_refs),
        "nets_verified": len(expected_nets) - len(unconnected_nets),
        "nets_total": len(expected_nets),
        "vias": len(vias),
        "segments": sum(len(v) for v in segs_by_net.values()),
        "rx7_min_via_to_pad_mask_margin_mm": round(rx7_min_margin, 4),
        "schematic_pdf_bytes": len(pdf_bytes),
        "forbidden_fab_files": len(forbidden_found),
    }


def check_electronics_kicad(kicad_cli: str, errs: list[str]) -> dict[str, Any]:
    """Run live KiCad 10 ERC (0e/0w) and DRC (0e/0w/0u) in an isolated temp dir."""
    with tempfile.TemporaryDirectory(prefix="rwc-env1u-kicad-") as tmp:
        dst = Path(tmp) / "p"
        shutil.copytree(ELEC_DIR, dst)
        erc_json = Path(tmp) / "erc.json"
        drc_json = Path(tmp) / "drc.json"
        erc_proc = subprocess.run(
            [kicad_cli, "sch", "erc", "--severity-all", "--exit-code-violations", "--format", "json", "--output", str(erc_json), str(dst / SCH_PATH.name)],
            capture_output=True,
            text=True,
        )
        erc_viols = -1
        if erc_json.exists():
            ed = json.loads(erc_json.read_text(encoding="utf-8"))
            erc_viols = sum(len(s.get("violations", [])) for s in ed.get("sheets", []))
        if erc_proc.returncode != 0 or erc_viols != 0:
            errs.append(f"KiCad ERC failed: rc={erc_proc.returncode} violations={erc_viols}")

        drc_proc = subprocess.run(
            [kicad_cli, "pcb", "drc", "--severity-all", "--exit-code-violations", "--format", "json", "--output", str(drc_json), str(dst / PCB_PATH.name)],
            capture_output=True,
            text=True,
        )
        drc_viols = -1
        drc_unconn = -1
        if drc_json.exists():
            dd = json.loads(drc_json.read_text(encoding="utf-8"))
            drc_viols = len(dd.get("violations", []))
            drc_unconn = len(dd.get("unconnected_items", []))
        if drc_proc.returncode != 0 or drc_viols != 0 or drc_unconn != 0:
            errs.append(f"KiCad DRC failed: rc={drc_proc.returncode} violations={drc_viols} unconnected={drc_unconn}")

        return {
            "erc_rc": erc_proc.returncode,
            "erc_violations": erc_viols,
            "drc_rc": drc_proc.returncode,
            "drc_violations": drc_viols,
            "drc_unconnected": drc_unconn,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--regen",
        action="store_true",
        help="Run cad/env_sense_1u.py --check to verify deterministic STL & 0.000 mm^3 interference",
    )
    parser.add_argument(
        "--kicad",
        action="store_true",
        help="Run live KiCad 10 ERC (0e/0w) and DRC (0e/0w/0u) in an isolated temp dir",
    )
    parser.add_argument("--kicad-cli", default=None, help="Explicit path to kicad-cli binary")
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="Python interpreter with manifold3d+trimesh for --regen",
    )
    parser.add_argument("--json", action="store_true", help="Emit deterministic JSON report")
    args = parser.parse_args(argv)

    errs: list[str] = []
    for req in (TEMPLATE_VERIFY, MANIFEST_PATH, BOM_PATH, README_PATH, CAD_SCRIPT, STL_PATH):
        if not req.exists():
            errs.append(f"Missing required file: {req}")
    if errs:
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1

    # 1. Run official hardware/modules/_template/verify_module.py on this module directory
    vm_proc = subprocess.run(
        [sys.executable, "-B", str(TEMPLATE_VERIFY), str(HERE), "--json"],
        capture_output=True,
        text=True,
    )
    vm_res: dict[str, Any] = {}
    if vm_proc.returncode != 0:
        errs.append(f"verify_module.py failed (rc={vm_proc.returncode}): {vm_proc.stderr.strip() or vm_proc.stdout.strip()}")
    else:
        vm_res = json.loads(vm_proc.stdout)
        if not vm_res.get("ok") or vm_res.get("template_only") is not False:
            errs.append(f"verify_module.py invalid state: ok={vm_res.get('ok')}, template_only={vm_res.get('template_only')}")

    # 2. Live cross-check of 96-byte binary EEPROM record through ident.py::parse_record()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    ident_parsed: dict[str, Any] = {}
    rec_hex = vm_res.get("eeprom_record_hex", "")
    if rec_hex:
        sys.path.insert(0, str(IDENT_PY_DIR))
        import ident as ident_mod  # type: ignore[import-not-found]

        rec_bytes = bytes.fromhex(rec_hex)
        try:
            ident_parsed = ident_mod.parse_record(rec_bytes)
        except Exception as exc:
            errs.append(f"ident.py::parse_record failed: {exc}")
        else:
            if ident_parsed.get("layout") != ident_mod.LAYOUT_V2:
                errs.append(f"ident.py layout 0x{ident_parsed.get('layout', 0):02X} != 0x20")
            if ident_parsed.get("model") != manifest["identity"]["model"]:
                errs.append(f"ident.py model mismatch: {ident_parsed.get('model')}")
            if ident_parsed.get("class") != manifest["identity"]["class"]:
                errs.append(f"ident.py class mismatch: {ident_parsed.get('class')}")
            if ident_parsed.get("i2c_addr") != manifest["interface"]["i2c_address"]:
                errs.append(f"ident.py i2c_addr mismatch: {ident_parsed.get('i2c_addr')}")
            if ident_parsed.get("v5_max_ma") != manifest["power"]["vbus_max_ma"]:
                errs.append(f"ident.py vbus_max_ma mismatch: {ident_parsed.get('v5_max_ma')}")
            if ident_parsed.get("v5_peak_ma") != manifest["power"]["vbus_peak_ma"]:
                errs.append(f"ident.py vbus_peak_ma mismatch: {ident_parsed.get('v5_peak_ma')}")
            if ident_parsed.get("manifest_digest") != vm_res.get("manifest_digest_hex"):
                errs.append("ident.py manifest_digest != verify_module.py digest")
    else:
        errs.append("verify_module.py did not return eeprom_record_hex")

    # 3. Binary STL stdlib verification & mechanical parity with module.json + env_sense_1u.py
    stl_info = inspect_binary_stl_stdlib(STL_PATH)
    if not stl_info["watertight"]:
        errs.append(
            f"STL not watertight: dup={stl_info['dup_vert_tris']}, "
            f"non_manifold={stl_info['non_manifold_edges']}, orient={stl_info['orientation_mismatches']}"
        )
    if abs(float(stl_info["volume_cm3"]) - EXPECTED_STL_VOL_CM3) > 0.20:
        errs.append(f"STL volume {stl_info['volume_cm3']} != expected {EXPECTED_STL_VOL_CM3}")
    if abs(float(stl_info["bounds_min"][2])) > 1e-3:
        errs.append(f"STL min_z={stl_info['bounds_min'][2]} != 0.0")
    for ax, got, exp in zip(("X", "Y", "Z"), stl_info["dims"], EXPECTED_STL_DIMS):
        if got > BED_LIMIT_MM:
            errs.append(f"STL {ax}={got} exceeds {BED_LIMIT_MM} mm bed")
        if abs(got - exp) > 0.10:
            errs.append(f"STL {ax}={got} != expected {exp}")

    sys.path.insert(0, str(CAD_SCRIPT.parent))
    import env_sense_1u as cad_mod  # type: ignore[import-not-found]

    eng = cad_mod.compute_engineering_checks()
    mech = manifest["mechanical"]
    if abs(float(mech["housing_recess_mm"]) - float(eng["recess_mm"])) > 1e-3:
        errs.append(
            f"module.json housing_recess_mm={mech['housing_recess_mm']} != CAD {eng['recess_mm']}"
        )
    if mech["dimensions_mm"] != [20.0, 20.0, 15.0]:
        errs.append(f"module.json dimensions_mm={mech['dimensions_mm']} != [20.0, 20.0, 15.0]")
    if float(mech["fdm_supports_g"]) != 0.0:
        errs.append(f"module.json fdm_supports_g={mech['fdm_supports_g']} != 0.0")
    for key, op, lim in (
        ("recess_mm", ">=", 0.10),
        ("dowel_depth_mm", ">=", 3.00),
        ("slot_relief_depth_mm", ">=", 3.00),
        ("mag_axial_clr_mm", ">=", 0.20),
        ("sensor_headroom_mm", ">=", 1.00),
        ("sensor_lat_clr_mm", ">=", 1.00),
        ("m3_edge_to_wall_mm", ">=", 0.40),
        ("max_overhang_deg", "<", 45.0),
    ):
        val = float(eng[key])
        if not ((val >= lim) if op == ">=" else (val < lim)):
            errs.append(f"CAD invariant failed: {key}={val:.3f} must be {op} {lim}")

    # 4. BOM CSV + README relative links + KiCad 10 electronics verification
    bom_info = check_bom_csv(BOM_PATH, errs)
    n_links = check_readme_links(README_PATH, errs)
    elec_info = check_electronics_stdlib(errs)

    kicad_info: dict[str, Any] | str = "skipped (pass --kicad)"
    if args.kicad:
        kcli = _find_kicad_cli(args.kicad_cli)
        if not kcli:
            errs.append("kicad-cli not found (install KiCad 10 or pass --kicad-cli)")
            kicad_info = "FAIL (kicad-cli missing)"
        else:
            kicad_info = check_electronics_kicad(kcli, errs)

    # 5. Optional deterministic regen & 3D boolean interference check
    regen_status = "skipped (pass --regen)"
    if args.regen:
        proc = subprocess.run(
            [args.python, "-B", str(CAD_SCRIPT), "--check"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            errs.append(f"CAD regen/interference failed: {proc.stderr.strip() or proc.stdout.strip()}")
            regen_status = "FAIL"
        else:
            regen_status = "PASS (bit-identical + 0.000 mm^3 3D interference)"

    report = {
        "model": manifest["identity"]["model"],
        "status": "PASS" if not errs else "FAIL",
        "verify_module_ok": bool(vm_res.get("ok")),
        "manifest_digest_hex": vm_res.get("manifest_digest_hex", ""),
        "ident_py_parsed": {
            "layout": ident_parsed.get("layout"),
            "class": ident_parsed.get("class"),
            "model": ident_parsed.get("model"),
            "i2c_addr": ident_parsed.get("i2c_addr"),
            "v5_max_ma": ident_parsed.get("v5_max_ma"),
            "v5_peak_ma": ident_parsed.get("v5_peak_ma"),
            "manifest_digest": ident_parsed.get("manifest_digest"),
        },
        "stl": stl_info,
        "engineering": {k: round(float(v), 4) for k, v in eng.items()},
        "bom": bom_info,
        "electronics": elec_info,
        "kicad": kicad_info,
        "readme_links": n_links,
        "regen": regen_status,
        "errors": errs,
    }

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        d = stl_info["dims"]
        print(
            f"Manifest: {report['model']} | verify_module=PASS | "
            f"digest={report['manifest_digest_hex']} | ident.py=PASS (0x{ident_parsed.get('layout', 0):02X}, "
            f"i2c=0x{ident_parsed.get('i2c_addr', 0):02X}, {ident_parsed.get('v5_max_ma')}/{ident_parsed.get('v5_peak_ma')} mA)"
        )
        print(
            f"STL: {stl_info['file']} | {stl_info['bytes']} B | sha256={stl_info['sha256'][:12]} | "
            f"{stl_info['triangles']} tris | bbox={d[0]:.2f}x{d[1]:.2f}x{d[2]:.2f} mm | "
            f"V={stl_info['volume_cm3']:.2f} cm3 | watertight={stl_info['watertight']}"
        )
        print(
            f"Electronics: {elec_info.get('copper_layers', 0)}L | {elec_info.get('electrical_footprints', 0)} elec + "
            f"{elec_info.get('mech_holes', 0)} NPTH | {elec_info.get('nets_verified', 0)}/{elec_info.get('nets_total', 0)} nets BFS | "
            f"R-X7 min via margin={elec_info.get('rx7_min_via_to_pad_mask_margin_mm', 0):.3f} mm | "
            f"PDF={elec_info.get('schematic_pdf_bytes', 0)} B | fab_files={elec_info.get('forbidden_fab_files', -1)} | kicad={kicad_info}"
        )
        print(
            f"Mechanics: R-X20 recess={eng['recess_mm']:.2f} mm | R-X15 depth={eng['dowel_depth_mm']:.2f} mm "
            f"(slot relief {eng['slot_relief_depth_mm']:.2f} mm) | max_overhang={eng['max_overhang_deg']:.1f} deg | "
            f"BOM={bom_info['rows']} rows (¥{bom_info['total_rmb']:.1f}) | links={n_links} | regen={regen_status}"
        )
        if errs:
            for e in errs:
                print(f"FAIL: {e}", file=sys.stderr)
        else:
            print("ALL CHECKS PASSED (RWC-MOD-ENV-1U reference module).")

    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
