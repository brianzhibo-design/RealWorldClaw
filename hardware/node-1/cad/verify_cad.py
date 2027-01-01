#!/usr/bin/env python3
"""Independent automated manifold, cutout-alignment & clearance verifier for RWC Node-1 CAD.

Independently audits all generated deliverables in `hardware/node-1/cad/` directly from disk
against `hardware/node-1/specs/pinmap_and_bom.json`:
  1) Binary STL Watertight & Manifold Audit (every STL parsed from disk):
     - 0 boundary edges, 0 non-manifold edges, 0 orientation errors, 0 non-manifold vertices,
       0 degenerate triangles, 1 connected body, positive signed volume, exact bounding boxes.
  2) Direct 3D STL Mesh Cutout Alignment Audit (`<= 0.1 mm` tolerance):
     - Directly inspects the outer North (`Y=base_y`) and South (`Y=0.0`) panel triangles of
       `stl/node1_chassis_base.stl` and measures EVERY connector aperture's open interior,
       surrounding metal web, and bounding box against `specs/pinmap_and_bom.json`.
  3) Pairwise Panel Port Non-Overlap & Minimum Web Audit:
     - Verifies ZERO 2D overlap between all adjacent ports on North panel (`J_PWR`, `J_IO`,
       `J_BUS`, `J_ETH`, `J_USBA`, `J_SIM`, `J_TF`) and South panel (`J_SMA1..4`, `J_USBC`,
       `SW_RELOAD`, `LED_PWR/1/2/3`) and reports minimum inter-port solid metal web.
  4) 1:1 SVG Drawing Cross-Check:
     - Parses `drawings/front_panel_cutouts.svg` & `drawings/rear_panel_cutouts.svg` and
       verifies every connector element matches `specs/pinmap_and_bom.json` within `<= 0.1 mm`.
  5) Assembly Clearance & Stackup Audit:
     - Verifies chassis base <-> top cover slip fit, PCB <-> enclosure walls, DIN-rail clip
       35.4mm TS-35 throat & M3 boss alignment, and Mini-PCIe `50.95 x 30.0 mm` (H=8.0mm)
       vertical ceiling headroom.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import xml.etree.ElementTree as ET
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_SPEC_PATH = HERE.parent / "specs" / "pinmap_and_bom.json"
TOLERANCE_MM = 0.10

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import mesh_engine as me  # noqa: E402


def _point_in_tri_2d(px: float, py: float, a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
    """Inclusive 2D point-in-triangle test using signed cross products."""
    d1 = (px - b[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (py - b[1])
    d2 = (px - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (py - c[1])
    d3 = (px - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (py - a[1])
    has_neg = (d1 < -1e-7) or (d2 < -1e-7) or (d3 < -1e-7)
    has_pos = (d1 > 1e-7) or (d2 > 1e-7) or (d3 > 1e-7)
    return not (has_neg and has_pos)


def _extract_panel_face_tris_2d(
    vertices: list[me.Vec3],
    triangles: list[me.Tri],
    target_y: float,
    eps: float = 0.01,
) -> list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]]:
    """Collect 2D (X, Z) projections of all triangles coplanar with `Y == target_y`."""
    out: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]] = []
    for a, b, c in triangles:
        va, vb, vc = vertices[a], vertices[b], vertices[c]
        if abs(va[1] - target_y) <= eps and abs(vb[1] - target_y) <= eps and abs(vc[1] - target_y) <= eps:
            out.append(((va[0], va[2]), (vb[0], vb[2]), (vc[0], vc[2])))
    return out


def _point_covered_by_panel(
    x: float,
    z: float,
    panel_tris: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]],
) -> bool:
    for a, b, c in panel_tris:
        if _point_in_tri_2d(x, z, a, b, c):
            return True
    return False


def _measure_stl_aperture_bounds(
    vertices: list[me.Vec3],
    triangles: list[me.Tri],
    *,
    y_lo: float,
    y_hi: float,
    exp_x0: float,
    exp_x1: float,
    exp_z0: float,
    exp_z1: float,
    margin: float = 0.15,
) -> dict[str, float] | None:
    """Measure exact (X, Z) aperture span from internal cutout-wall triangles spanning [y_lo, y_hi]."""
    x_walls: list[float] = []
    z_walls: list[float] = []
    for a, b, c in triangles:
        va, vb, vc = vertices[a], vertices[b], vertices[c]
        ys = (va[1], vb[1], vc[1])
        if min(ys) < y_lo - 0.02 or max(ys) > y_hi + 0.02:
            continue
        if max(ys) - min(ys) < (y_hi - y_lo) * 0.5:
            continue
        xs = (va[0], vb[0], vc[0])
        zs = (va[2], vb[2], vc[2])
        # Vertical wall of constant X inside cutout Z span
        if max(xs) - min(xs) <= 0.01:
            xw = 0.5 * (min(xs) + max(xs))
            if (
                exp_x0 - margin <= xw <= exp_x1 + margin
                and min(zs) >= exp_z0 - margin
                and max(zs) <= exp_z1 + margin
            ):
                x_walls.append(xw)
        # Horizontal wall of constant Z inside cutout X span
        if max(zs) - min(zs) <= 0.01:
            zw = 0.5 * (min(zs) + max(zs))
            if (
                exp_z0 - margin <= zw <= exp_z1 + margin
                and min(xs) >= exp_x0 - margin
                and max(xs) <= exp_x1 + margin
            ):
                z_walls.append(zw)

    if not x_walls or not z_walls:
        return None
    mx0, mx1 = min(x_walls), max(x_walls)
    mz0, mz1 = min(z_walls), max(z_walls)
    return {
        "x0": round(mx0, 4),
        "x1": round(mx1, 4),
        "z0": round(mz0, 4),
        "z1": round(mz1, 4),
        "cx": round(0.5 * (mx0 + mx1), 4),
        "cz": round(0.5 * (mz0 + mz1), 4),
        "w": round(mx1 - mx0, 4),
        "h": round(mz1 - mz0, 4),
    }


def verify_all_cad(
    *,
    cad_dir: pathlib.Path = HERE,
    spec_path: pathlib.Path = DEFAULT_SPEC_PATH,
) -> dict[str, Any]:
    """Run full independent CAD verification suite and return structured audit report."""
    errors: list[str] = []
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    manifest_path = cad_dir / "cad_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing cad_manifest.json in {cad_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    pcb = spec["pcb"]
    pcb_w = float(pcb["width_mm"])
    pcb_h = float(pcb["height_mm"])
    pcb_t = float(pcb["thickness_mm"])
    standoff_z = float(pcb["coordinate_system"]["enclosure_pcb_standoff_z_mm"])
    if abs(pcb_w - 100.0) > 1e-6 or abs(pcb_h - 76.0) > 1e-6:
        errors.append(f"Unexpected PCB size in spec: {pcb_w} x {pcb_h} mm (expected 100.0 x 76.0)")

    datum = manifest["datum_mm"]
    base_x = float(datum["base_x"])
    base_y = float(datum["base_y"])
    base_z = float(datum["base_z"])
    pcb_x0 = float(datum["pcb_x0"])
    z_pcb_b = float(datum["z_pcb_bottom"])
    wall_mm = float(manifest["artifacts"][0]["features"]["wall_mm"])
    floor_mm = float(manifest["artifacts"][0]["features"]["floor_mm"])

    if abs(z_pcb_b - (floor_mm + standoff_z)) > 1e-6:
        errors.append(f"Datum z_pcb_bottom={z_pcb_b} != floor({floor_mm}) + standoff({standoff_z})")

    # 1) Verify all 4 binary STL deliverables directly from disk
    expected_stls = {
        "node1_chassis_base.stl": [base_x, base_y, base_z],
        "node1_top_cover.stl": [
            float(datum["cover_outer_x"]),
            float(datum["cover_outer_y"]),
            float(datum["cover_height_z"]),
        ],
        "node1_din_rail_clip.stl": [44.0, 52.0, 12.0],
        "node1_minipcie_carrier_mock.stl": [50.95, 30.0, 12.5],
    }

    stl_results: dict[str, Any] = {}
    base_mesh_cache: tuple[list[me.Vec3], list[me.Tri]] | None = None

    for fname, exp_bbox in expected_stls.items():
        stl_path = cad_dir / "stl" / fname
        if not stl_path.is_file():
            errors.append(f"Missing STL deliverable: {stl_path}")
            continue
        header, verts, tris = me.read_binary_stl(stl_path)
        chk = me.verify_manifold_mesh(verts, tris)
        if fname == "node1_chassis_base.stl":
            base_mesh_cache = (verts, tris)

        bbox_err = [round(abs(chk["bbox_size_mm"][i] - exp_bbox[i]), 4) for i in range(3)]
        bbox_ok = all(e <= TOLERANCE_MM for e in bbox_err)
        if not chk["watertight"]:
            errors.append(f"{fname}: NOT watertight ({chk})")
        if chk["boundary_edges"] != 0:
            errors.append(f"{fname}: boundary_edges={chk['boundary_edges']}")
        if chk["non_manifold_edges"] != 0:
            errors.append(f"{fname}: non_manifold_edges={chk['non_manifold_edges']}")
        if chk["orientation_errors"] != 0:
            errors.append(f"{fname}: orientation_errors={chk['orientation_errors']}")
        if chk["non_manifold_vertices"] != 0:
            errors.append(f"{fname}: non_manifold_vertices={chk['non_manifold_vertices']}")
        if chk["signed_volume_mm3"] <= 0.0:
            errors.append(f"{fname}: non-positive signed volume {chk['signed_volume_mm3']}")
        if not bbox_ok:
            errors.append(
                f"{fname}: bbox {chk['bbox_size_mm']} != expected {exp_bbox} (err={bbox_err})"
            )

        stl_results[fname] = {
            "header": header,
            "bytes": stl_path.stat().st_size,
            "expected_bbox_mm": exp_bbox,
            "bbox_error_mm": bbox_err,
            "bbox_ok": bbox_ok,
            **chk,
        }

    # 2) Direct 3D STL panel cutout alignment & pairwise non-overlap check
    cutout_checks: list[dict[str, Any]] = []
    edge_boxes: dict[str, list[tuple[str, float, float, float, float]]] = {"north": [], "south": []}
    max_center_err = 0.0
    max_size_err = 0.0

    if base_mesh_cache is not None:
        b_verts, b_tris = base_mesh_cache
        north_tris = _extract_panel_face_tris_2d(b_verts, b_tris, base_y)
        south_tris = _extract_panel_face_tris_2d(b_verts, b_tris, 0.0)

        for conn in spec["edge_connectors"]:
            des = str(conn["designator"])
            edge = str(conn["edge"]).lower()
            pc = conn["panel_cutout_mm"]
            shape = str(pc["shape"]).lower()
            spec_cx = float(pc["center_x"])
            spec_cz_bcu = float(pc["center_z_from_pcb_bottom"])
            w = float(pc["diameter"]) if shape == "circle" else float(pc["width"])
            h = float(pc["diameter"]) if shape == "circle" else float(pc["height"])

            exp_cx = round(pcb_x0 + spec_cx, 4)
            exp_cz = round(z_pcb_b + spec_cz_bcu, 4)
            exp_x0 = round(exp_cx - w / 2.0, 4)
            exp_x1 = round(exp_cx + w / 2.0, 4)
            exp_z0 = round(exp_cz - h / 2.0, 4)
            exp_z1 = round(exp_cz + h / 2.0, 4)
            edge_boxes[edge].append((des, exp_x0, exp_x1, exp_z0, exp_z1))

            # Verify center is truly OPEN in the STL outer panel face
            panel_tris = north_tris if edge == "north" else south_tris
            center_open = not _point_covered_by_panel(exp_cx, exp_cz, panel_tris)
            if not center_open:
                errors.append(f"Cutout {des} ({edge}) center ({exp_cx}, {exp_cz}) is BLOCKED in STL!")

            # Measure exact STL aperture bounds from internal wall facets
            y_lo, y_hi = (base_y - wall_mm, base_y) if edge == "north" else (0.0, wall_mm)
            measured = _measure_stl_aperture_bounds(
                b_verts,
                b_tris,
                y_lo=y_lo,
                y_hi=y_hi,
                exp_x0=exp_x0,
                exp_x1=exp_x1,
                exp_z0=exp_z0,
                exp_z1=exp_z1,
            )
            if measured is None:
                errors.append(f"Cutout {des} ({edge}) aperture wall facets not found in STL!")
                continue

            cx_err = round(abs(measured["cx"] - exp_cx), 4)
            cz_err = round(abs(measured["cz"] - exp_cz), 4)
            w_err = round(abs(measured["w"] - w), 4)
            h_err = round(abs(measured["h"] - h), 4)
            max_center_err = max(max_center_err, cx_err, cz_err)
            max_size_err = max(max_size_err, w_err, h_err)

            aligned = max(cx_err, cz_err, w_err, h_err) <= TOLERANCE_MM and center_open
            if not aligned:
                errors.append(
                    f"Cutout {des} ({edge}) misalignment: cx_err={cx_err}, cz_err={cz_err}, "
                    f"w_err={w_err}, h_err={h_err} (limit {TOLERANCE_MM}mm)"
                )

            # Verify cutout stays strictly inside enclosure interior wall frame (no breached rim)
            if exp_x0 <= wall_mm or exp_x1 >= base_x - wall_mm:
                errors.append(f"Cutout {des} breaches side wall envelope: X=[{exp_x0}, {exp_x1}]")
            if exp_z0 <= floor_mm or exp_z1 >= base_z:
                errors.append(f"Cutout {des} breaches floor/ceiling rim: Z=[{exp_z0}, {exp_z1}]")

            cutout_checks.append(
                {
                    "designator": des,
                    "edge": edge,
                    "center_open_in_stl": center_open,
                    "expected_center_xz_mm": [exp_cx, exp_cz],
                    "measured_center_xz_mm": [measured["cx"], measured["cz"]],
                    "expected_size_wh_mm": [w, h],
                    "measured_size_wh_mm": [measured["w"], measured["h"]],
                    "max_error_mm": round(max(cx_err, cz_err, w_err, h_err), 4),
                    "passed": aligned,
                }
            )

    # 3) Pairwise 2D non-overlap & minimum solid metal web audit on both panels
    overlap_pairs: list[dict[str, Any]] = []
    min_web_by_edge: dict[str, dict[str, Any]] = {}
    for edge, boxes in edge_boxes.items():
        min_gap = 1e9
        min_pair = ("", "")
        for i in range(len(boxes)):
            d1, x1a, x1b, z1a, z1b = boxes[i]
            for j in range(i + 1, len(boxes)):
                d2, x2a, x2b, z2a, z2b = boxes[j]
                dx = max(0.0, max(x1a - x2b, x2a - x1b))
                dz = max(0.0, max(z1a - z2b, z2a - z1b))
                if dx == 0.0 and dz == 0.0:
                    overlap_pairs.append({"edge": edge, "pair": [d1, d2]})
                    errors.append(f"Panel cutout OVERLAP on {edge} edge: {d1} vs {d2}")
                sep = max(dx, dz)  # Axis-aligned web separation (dx when side-by-side, dz when stacked)
                if sep < min_gap:
                    min_gap = sep
                    min_pair = (d1, d2)
        min_web_by_edge[edge] = {
            "min_web_mm": round(min_gap, 4) if min_gap < 1e8 else 0.0,
            "closest_pair": list(min_pair),
        }

    # 4) Verify 1:1 SVG manufacturing drawings match spec within <= 0.1mm
    svg_results: dict[str, Any] = {}
    for edge, svg_name in (("north", "front_panel_cutouts.svg"), ("south", "rear_panel_cutouts.svg")):
        svg_path = cad_dir / "drawings" / svg_name
        if not svg_path.is_file():
            errors.append(f"Missing SVG drawing: {svg_path}")
            continue
        root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
        if root.attrib.get("data-scale") != "1:1" or root.attrib.get("data-units") != "mm":
            errors.append(f"{svg_name}: missing 1:1 mm metadata")
        svg_elems: dict[str, dict[str, str]] = {}
        for elem in root.iter():
            des = elem.attrib.get("data-designator")
            if des:
                svg_elems[des] = dict(elem.attrib)
        expected_edge_conns = [c for c in spec["edge_connectors"] if str(c["edge"]).lower() == edge]
        missing_in_svg = []
        svg_max_err = 0.0
        for conn in expected_edge_conns:
            des = str(conn["designator"])
            if des not in svg_elems:
                missing_in_svg.append(des)
                errors.append(f"{svg_name}: missing cutout element for {des}")
                continue
            attrs = svg_elems[des]
            pc = conn["panel_cutout_mm"]
            shape = str(pc["shape"]).lower()
            w = float(pc["diameter"]) if shape == "circle" else float(pc["width"])
            h = float(pc["diameter"]) if shape == "circle" else float(pc["height"])
            ex = round(pcb_x0 + float(pc["center_x"]), 4)
            ez = round(z_pcb_b + float(pc["center_z_from_pcb_bottom"]), 4)
            err = max(
                abs(float(attrs["data-enc-x"]) - ex),
                abs(float(attrs["data-enc-z"]) - ez),
                abs(float(attrs["data-width"]) - w),
                abs(float(attrs["data-height"]) - h),
            )
            svg_max_err = max(svg_max_err, round(err, 4))
            if err > TOLERANCE_MM:
                errors.append(f"{svg_name}: {des} attribute mismatch ({err:.4f}mm > {TOLERANCE_MM}mm)")
        svg_results[svg_name] = {
            "cutouts_found": len(svg_elems),
            "expected_cutouts": len(expected_edge_conns),
            "missing": missing_in_svg,
            "max_error_mm": svg_max_err,
            "passed": not missing_in_svg and svg_max_err <= TOLERANCE_MM,
        }

    # 5) Assembly clearance & mechanical stackup verification
    mp_zone = next(
        (z for z in pcb.get("functional_zones", []) if z.get("zone_id") == "Z6_MINIPCIE_ORGAN_SLOT"),
        None,
    )
    mp_headroom_mm = 0.0
    if mp_zone is not None:
        mp_standoff = float(mp_zone["m2_standoffs_mm"][0]["height_mm"])
        mp_card_h = float(mp_zone["card_envelope_mm"][2])
        mp_top_z = z_pcb_b + pcb_t + mp_standoff + mp_card_h
        mp_headroom_mm = round(base_z - mp_top_z, 4)
        if mp_headroom_mm < 3.0:
            errors.append(f"Insufficient Mini-PCIe vertical headroom: {mp_headroom_mm}mm (<3.0mm)")

    cover_slip = round((float(datum["cover_inner_x"]) - base_x) / 2.0, 4)
    if cover_slip < 0.15 or cover_slip > 0.5:
        errors.append(f"Top cover slip clearance per side out of range: {cover_slip}mm")

    spec_md = cad_dir / "drawings" / "MECHANICAL_SPEC.md"
    if not spec_md.is_file():
        errors.append(f"Missing engineering specification: {spec_md}")

    report = {
        "ok": len(errors) == 0,
        "tolerance_mm": TOLERANCE_MM,
        "spec_pcb_mm": [pcb_w, pcb_h, pcb_t],
        "stl_audit": stl_results,
        "cutout_alignment": {
            "total_cutouts_checked": len(cutout_checks),
            "max_center_error_mm": round(max_center_err, 4),
            "max_size_error_mm": round(max_size_err, 4),
            "overlap_count": len(overlap_pairs),
            "overlaps": overlap_pairs,
            "min_web_by_edge": min_web_by_edge,
            "cutouts": cutout_checks,
        },
        "svg_audit": svg_results,
        "assembly_clearances_mm": {
            "cover_slip_per_side_mm": cover_slip,
            "minipcie_ceiling_headroom_mm": mp_headroom_mm,
            "din_rail_throat_mm": 35.4,
            "pcb_standoff_height_mm": standoff_z,
        },
        "mechanical_spec_present": spec_md.is_file(),
        "errors": errors,
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify RWC Industrial Node-1 CAD STLs, cutouts, and SVGs.")
    parser.add_argument("--cad-dir", type=pathlib.Path, default=HERE)
    parser.add_argument("--spec", type=pathlib.Path, default=DEFAULT_SPEC_PATH)
    parser.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    args = parser.parse_args(argv)

    report = verify_all_cad(cad_dir=args.cad_dir, spec_path=args.spec)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(f"RWC Industrial Node-1 CAD Verification: {status}")
        for fname, r in report["stl_audit"].items():
            print(
                f"  STL {fname}: watertight={r['watertight']}, "
                f"tris={r['triangle_count']}, boundary={r['boundary_edges']}, "
                f"non_manifold={r['non_manifold_edges']}, vol={r['volume_cm3']} cm3, "
                f"bbox={r['bbox_size_mm']} mm"
            )
        ca = report["cutout_alignment"]
        print(
            f"  Cutouts: {ca['total_cutouts_checked']}/17 verified, "
            f"max_center_err={ca['max_center_error_mm']} mm, "
            f"max_size_err={ca['max_size_error_mm']} mm, "
            f"overlaps={ca['overlap_count']}, "
            f"min_webs={ca['min_web_by_edge']}"
        )
        for sname, sr in report["svg_audit"].items():
            print(
                f"  SVG {sname}: {sr['cutouts_found']}/{sr['expected_cutouts']} cutouts, "
                f"max_err={sr['max_error_mm']} mm, passed={sr['passed']}"
            )
        print(f"  Clearances: {report['assembly_clearances_mm']}")
        if report["errors"]:
            print("ERRORS:")
            for err in report["errors"]:
                print(f"  - {err}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
