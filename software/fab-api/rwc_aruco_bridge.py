#!/usr/bin/env python3
"""Printable A4 ArUco Calibration Mat SVG generator & visual metrology bridge.

Pure Python stdlib core (zero mandatory pip dependencies):
  - Generates a true-scale printable A4 (`210.0 x 297.0 mm`) SVG calibration mat
    embedding four official OpenCV `DICT_4X4_50` 4x4 fiducial markers (IDs 0-3,
    each `50.0 x 50.0 mm`), a `100.0 mm` ruler scale verification bar, and a
    handwritten Challenge Nonce box for anti-spoof H0/H1 photo verification.
  - Bridges real-photo measurement to `software/organ-loop/aruco_measure.py`
    (lazy-importing optional `cv2` ONLY when installed; cleanly reporting
    `cv_available: false` without fabricating measurements when absent).
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
ORGAN_LOOP_DIR = REPO_ROOT / "software" / "organ-loop"
if str(ORGAN_LOOP_DIR) not in sys.path:
    sys.path.insert(0, str(ORGAN_LOOP_DIR))

import aruco_measure as aruco  # noqa: E402

# Official OpenCV DICT_4X4_50 4x4 inner bit patterns (1 = white cell, 0 = black cell).
# Each marker is rendered as a 6x6 grid with a 1-cell solid black outer border.
DICT_4X4_50_BITS: dict[int, tuple[tuple[int, int, int, int], ...]] = {
    0: (
        (1, 0, 1, 1),
        (0, 1, 0, 1),
        (0, 0, 1, 1),
        (0, 0, 1, 0),
    ),
    1: (
        (0, 0, 0, 0),
        (1, 1, 1, 1),
        (1, 0, 0, 1),
        (1, 0, 1, 0),
    ),
    2: (
        (0, 0, 1, 1),
        (0, 0, 1, 1),
        (0, 0, 1, 0),
        (1, 1, 0, 1),
    ),
    3: (
        (1, 0, 0, 1),
        (1, 0, 0, 1),
        (0, 1, 0, 0),
        (0, 1, 1, 0),
    ),
}


def _render_aruco_marker_svg(marker_id: int, x_mm: float, y_mm: float, size_mm: float = 50.0) -> str:
    bits = DICT_4X4_50_BITS[marker_id]
    cell = size_mm / 6.0
    parts = [
        f'<g id="aruco-4x4-{marker_id}" data-marker-id="{marker_id}">',
        f'  <rect x="{x_mm:.2f}" y="{y_mm:.2f}" width="{size_mm:.2f}" height="{size_mm:.2f}" fill="#000000"/>',
    ]
    for r in range(4):
        for c in range(4):
            if bits[r][c] == 1:
                cx = x_mm + (c + 1) * cell
                cy = y_mm + (r + 1) * cell
                parts.append(
                    f'  <rect x="{cx:.4f}" y="{cy:.4f}" width="{cell:.4f}" height="{cell:.4f}" fill="#FFFFFF"/>'
                )
    parts.append(
        f'  <text x="{x_mm + size_mm / 2:.2f}" y="{y_mm + size_mm + 4.5:.2f}" text-anchor="middle" '
        f'font-family="monospace" font-size="3.2" fill="#222222">DICT_4X4_50 · ID {marker_id} · 50.0mm</text>'
    )
    parts.append("</g>")
    return "\n".join(parts)


def generate_a4_mat_svg(title: str = "RWC A4 VISUAL METROLOGY & HUB QC MAT") -> str:
    """Return an exact 210x297 mm printable SVG calibration sheet (print at 100% scale)."""
    safe_title = (
        str(title or "RWC A4 VISUAL METROLOGY MAT")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    # Four 50x50mm corner markers with 15mm print-safe page margins
    markers = [
        _render_aruco_marker_svg(0, 15.0, 15.0, 50.0),
        _render_aruco_marker_svg(1, 145.0, 15.0, 50.0),
        _render_aruco_marker_svg(2, 15.0, 227.0, 50.0),
        _render_aruco_marker_svg(3, 145.0, 227.0, 50.0),
    ]

    # 100.0 mm ruler verification bar centered near top (X = 55..155 mm, Y = 77 mm)
    ticks = []
    for mm in range(0, 101, 10):
        tx = 55.0 + mm
        th = 4.5 if mm % 50 == 0 else 3.0
        ticks.append(f'<line x1="{tx:.1f}" y1="76.0" x2="{tx:.1f}" y2="{76.0 + th:.1f}" stroke="#111111" stroke-width="0.35"/>')
        if mm in (0, 50, 100):
            ticks.append(
                f'<text x="{tx:.1f}" y="84.5" text-anchor="middle" font-family="monospace" '
                f'font-size="3.0" fill="#111111">{mm}mm</text>'
            )

    return "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297">',
            f"  <title>{safe_title}</title>",
            '  <rect x="0" y="0" width="210" height="297" fill="#FFFFFF"/>',
            '  <rect x="8" y="8" width="194" height="281" fill="none" stroke="#CCCCCC" stroke-width="0.35" stroke-dasharray="2,2"/>',
            # Header between top markers
            '  <text x="105" y="28" text-anchor="middle" font-family="monospace" font-weight="bold" font-size="5.2" fill="#111111">RWC</text>',
            '  <text x="105" y="34" text-anchor="middle" font-family="monospace" font-size="3.1" fill="#FF5416">A4 METROLOGY MAT</text>',
            '  <text x="105" y="40" text-anchor="middle" font-family="monospace" font-size="2.6" fill="#444444">PRINT AT 100% SCALE</text>',
            '  <text x="105" y="44.5" text-anchor="middle" font-family="monospace" font-size="2.6" fill="#444444">CHECK 100.0mm BAR</text>',
            # 4 ArUco markers
            *markers,
            # 100.0 mm ruler scale check bar
            '  <g id="ruler-100mm">',
            '    <rect x="55" y="72.5" width="100" height="3.5" fill="#111111"/>',
            *ticks,
            '    <text x="105" y="70.5" text-anchor="middle" font-family="monospace" font-size="2.8" fill="#111111">SCALE VERIFICATION BAR: EXACTLY 100.0 mm (PASS: 99.0 - 101.0 mm)</text>',
            "  </g>",
            # Center placement stage
            '  <rect x="25" y="92" width="160" height="104" rx="3" fill="none" stroke="#FF5416" stroke-width="0.6" stroke-dasharray="3,2"/>',
            '  <line x1="105" y1="138" x2="105" y2="150" stroke="#DDDDDD" stroke-width="0.4"/>',
            '  <line x1="99" y1="144" x2="111" y2="144" stroke="#DDDDDD" stroke-width="0.4"/>',
            '  <text x="105" y="98" text-anchor="middle" font-family="monospace" font-size="3.2" fill="#FF5416">PLACE PART FLAT INSIDE THIS FRAME (OVERHEAD PHOTO · KEEP ALL 4 MARKERS VISIBLE)</text>',
            # Challenge Nonce handwriting box
            '  <rect x="35" y="202" width="140" height="18" rx="2" fill="#FFF8F5" stroke="#111111" stroke-width="0.5"/>',
            '  <text x="40" y="207.5" font-family="monospace" font-size="2.8" font-weight="bold" fill="#FF5416">HANDWRITE CHALLENGE NONCE HERE (e.g. WO-20261228-001/7F2A):</text>',
            '  <line x1="40" y1="216" x2="170" y2="216" stroke="#999999" stroke-width="0.35" stroke-dasharray="1.5,1.5"/>',
            # Footer
            '  <text x="105" y="285" text-anchor="middle" font-family="monospace" font-size="2.7" fill="#555555">RealWorldClaw (RWC) · 210x297mm ISO A4 · DICT_4X4_50 (IDs 0-3 @ 50.0mm)</text>',
            "</svg>",
        ]
    )


def evaluate_cv_against_criteria(
    bbox_mm: list[float],
    criteria: dict[str, Any] | None,
) -> dict[str, Any]:
    """Compare outer silhouette [w_mm, d_mm] against outer X/Y pass ranges using coherent 1-to-1 orientation pairing."""
    if not isinstance(criteria, dict) or not criteria or len(bbox_mm) < 2:
        return {"matched_fields": {}, "all_matched_in_range": None}

    w_mm, d_mm = float(bbox_mm[0]), float(bbox_mm[1])
    x_fields: list[tuple[str, float, float]] = []
    y_fields: list[tuple[str, float, float]] = []

    for key, spec in criteria.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("pass_range_mm"), list):
            continue
        rng = spec["pass_range_mm"]
        if len(rng) != 2:
            continue
        lo, hi = float(rng[0]), float(rng[1])
        if not (math.isfinite(lo) and math.isfinite(hi) and lo <= hi):
            continue
        key_l = key.lower()
        # Exclude internal features (holes/pockets/bores) — overhead silhouette measures outer bounds only
        if any(tok in key_l for tok in ("hole", "pocket", "bore", "slot", "thickness", "_z_")):
            continue
        if "width" in key_l or "_x_" in key_l or key_l.endswith("_x"):
            x_fields.append((key, lo, hi))
        elif "length" in key_l or "_y_" in key_l or key_l.endswith("_y"):
            y_fields.append((key, lo, hi))

    if not x_fields and not y_fields:
        return {"matched_fields": {}, "all_matched_in_range": None}

    # Evaluate ONLY the two physically valid rigid orientations: (X=w, Y=d) vs (X=d, Y=w)
    def _score_orientation(x_val: float, y_val: float) -> tuple[int, float, dict[str, dict[str, Any]], bool]:
        matched: dict[str, dict[str, Any]] = {}
        ok_count = 0
        err_sum = 0.0
        all_ok = True
        for k, lo, hi in x_fields:
            in_rng = lo <= x_val <= hi
            ok_count += 1 if in_rng else 0
            if not in_rng:
                all_ok = False
            err_sum += abs(x_val - 0.5 * (lo + hi))
            matched[k] = {"cv_measured_mm": round(x_val, 2), "pass_range_mm": [lo, hi], "in_range": in_rng}
        for k, lo, hi in y_fields:
            in_rng = lo <= y_val <= hi
            ok_count += 1 if in_rng else 0
            if not in_rng:
                all_ok = False
            err_sum += abs(y_val - 0.5 * (lo + hi))
            matched[k] = {"cv_measured_mm": round(y_val, 2), "pass_range_mm": [lo, hi], "in_range": in_rng}
        return ok_count, err_sum, matched, all_ok

    c1 = _score_orientation(w_mm, d_mm)
    c2 = _score_orientation(d_mm, w_mm)
    best = c1 if (c1[0] > c2[0] or (c1[0] == c2[0] and c1[1] <= c2[1])) else c2
    return {
        "matched_fields": best[2],
        "all_matched_in_range": best[3],
    }


def measure_work_order_photo(
    photo_path: pathlib.Path,
    *,
    object_name: str = "work_order_part",
    ruler_verified_mm: float = 100.0,
    criteria: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run ArUco A4 visual metrology on a photo (gracefully reports cv_available=False if OpenCV absent)."""
    if not photo_path.is_file() or photo_path.is_symlink():
        raise FileNotFoundError(f"Evidence photo not found: {photo_path.name}")
    if not math.isfinite(ruler_verified_mm) or abs(ruler_verified_mm - 100.0) > 1.0:
        raise ValueError(
            f"A4 scale bar check failed: ruler_verified_mm={ruler_verified_mm} (must be 99.0 - 101.0 mm)"
        )

    try:
        measured = aruco.measure_photo_with_aruco(
            photo_path,
            object_name=object_name,
            mass_estimate_g=50.0,
            surface_friction_class="medium_matte_polymer",
            ruler_verified_mm=ruler_verified_mm,
        )
    except ImportError as exc:
        return {
            "ok": True,
            "cv_available": False,
            "status": "opencv_not_installed",
            "ruler_verified_mm": round(float(ruler_verified_mm), 2),
            "calibration_mat": aruco.default_a4_calibration_mat(),
            "message": str(exc),
            "install_hint": "Install `opencv-contrib-python-headless` to enable automatic A4 ArUco dimension extraction; manual caliper entry remains active.",
            "suggested_measurements": {},
        }
    except ValueError as exc:
        return {
            "ok": False,
            "cv_available": True,
            "status": "aruco_detection_failed",
            "message": str(exc),
            "suggested_measurements": {},
        }

    bbox = measured.get("bbox_mm") or []
    comparison = evaluate_cv_against_criteria(bbox, criteria)
    suggested = {k: v["cv_measured_mm"] for k, v in comparison["matched_fields"].items()}
    return {
        "ok": True,
        "cv_available": True,
        "status": "physical_measured",
        "ruler_verified_mm": round(float(ruler_verified_mm), 2),
        "bbox_mm": bbox,
        "suggested_measurements": suggested,
        "criteria_comparison": comparison,
        "constraints": measured,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RWC A4 ArUco Mat Generator & Visual Metrology Bridge")
    parser.add_argument("--emit-mat-svg", type=pathlib.Path, default=None, help="Write printable 210x297mm A4 SVG mat")
    parser.add_argument("--photo", type=pathlib.Path, default=None, help="Run visual metrology on an A4 mat photo")
    parser.add_argument("--ruler-mm", type=float, default=100.0, help="Verified 100mm ruler bar length")
    parser.add_argument("--work-order", type=pathlib.Path, default=None, help="Optional WORK_ORDERS/*.json for tolerance comparison")
    args = parser.parse_args(argv)

    if args.emit_mat_svg:
        svg = generate_a4_mat_svg()
        args.emit_mat_svg.parent.mkdir(parents=True, exist_ok=True)
        args.emit_mat_svg.write_text(svg, encoding="utf-8")
        print(json.dumps({"ok": True, "svg_bytes": len(svg.encode("utf-8")), "path": args.emit_mat_svg.name}))
        return 0

    if args.photo:
        criteria = None
        if args.work_order and args.work_order.is_file():
            wo_doc = json.loads(args.work_order.read_text(encoding="utf-8"))
            if isinstance(wo_doc, dict):
                criteria = wo_doc.get("pre_registered_acceptance_criteria")
        res = measure_work_order_photo(args.photo, ruler_verified_mm=args.ruler_mm, criteria=criteria)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1

    print(generate_a4_mat_svg())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
