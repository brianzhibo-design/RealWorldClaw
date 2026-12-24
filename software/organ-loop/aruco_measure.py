#!/usr/bin/env python3
"""A4 calibration mat measurement contract & optional lazy-cv2 ArUco helper.

Pure Python stdlib core (zero mandatory pip dependencies). OpenCV (`cv2`) is
lazy-imported ONLY inside `measure_photo_with_aruco()` when calibrating a real
photo against the printable A4 calibration mat (`210 x 297 mm`, `50.0 mm`
fiducial squares, `100.0 mm` ruler verification bar).

Usage:
  python3 -B software/organ-loop/aruco_measure.py --template --json
  python3 -B software/organ-loop/aruco_measure.py --synthetic-demo --json
  python3 -B software/organ-loop/aruco_measure.py --validate constraints.json --json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from schemas import (  # noqa: E402
    A4_FIDUCIAL_SQUARE_MM,
    A4_HEIGHT_MM,
    A4_RULER_BAR_MM,
    A4_WIDTH_MM,
    HONESTY_NOTICE_OFFLINE,
    SCHEMA_OBJECT_CONSTRAINTS,
    SYNTHETIC_MARKER,
    ObjectConstraints,
    validate_object_constraints,
)


def default_a4_calibration_mat() -> dict[str, Any]:
    """Canonical printable A4 calibration mat contract."""
    return {
        "format": "A4",
        "size_mm": [A4_WIDTH_MM, A4_HEIGHT_MM],
        "fiducial_square_mm": A4_FIDUCIAL_SQUARE_MM,
        "ruler_check_bar_mm": A4_RULER_BAR_MM,
        "aruco_dictionary": "DICT_4X4_50",
        "scale_verification_rule": "Measure the printed 100.0 mm check bar with a physical ruler; must read 99.0-101.0 mm (100% scale).",
    }


def make_unmeasured_template(object_name: str = "unnamed_target_object") -> dict[str, Any]:
    """Generate an honest empty rwc.object_constraints.v1 template (zero fabricated measurements)."""
    obj = ObjectConstraints(
        schema=SCHEMA_OBJECT_CONSTRAINTS,
        status="unmeasured_template",
        object_name=object_name,
        target_task_verb="grasp_and_lift",
        bbox_mm=None,
        diameter_mm=None,
        mass_estimate_g=None,
        surface_friction_class=None,
        obstacle_clearances_mm={"table_surface_mm": 0.0, "side_clearance_mm": 15.0},
        calibration_mat=default_a4_calibration_mat(),
        source_photo=None,
        ruler_verified_mm=None,
        synthetic_marker=None,
        honesty_notice=(
            "UNMEASURED_TEMPLATE: Fill measured values only after photographing the real object on the "
            "scale-verified A4 mat (100.0 mm bar checked with a ruler)."
        ),
    )
    return obj.to_dict()


def make_synthetic_can_demo() -> dict[str, Any]:
    """Generate a deterministic synthetic Ø66.0 mm aluminum beverage can constraint bundle."""
    obj = ObjectConstraints(
        schema=SCHEMA_OBJECT_CONSTRAINTS,
        status="synthetic_demo",
        object_name="beverage_can_330ml_synthetic",
        target_task_verb="grasp_and_lift",
        bbox_mm=[66.0, 66.0, 122.0],
        diameter_mm=66.0,
        mass_estimate_g=355.0,
        surface_friction_class="very_low_smooth_metal",
        obstacle_clearances_mm={"table_surface_mm": 0.0, "adjacent_object_mm": 25.0},
        calibration_mat=default_a4_calibration_mat(),
        source_photo=None,
        ruler_verified_mm=None,
        synthetic_marker=SYNTHETIC_MARKER,
        honesty_notice=HONESTY_NOTICE_OFFLINE,
    )
    return obj.to_dict()


def measure_photo_with_aruco(
    image_path: str | Path,
    *,
    object_name: str,
    mass_estimate_g: float,
    surface_friction_class: str,
    ruler_verified_mm: float,
    target_task_verb: str = "grasp_and_lift",
    object_height_mm: float | None = None,
) -> dict[str, Any]:
    """Calibrate millimeter scale from a real A4 mat photo using optional OpenCV (`cv2.aruco`).

    `cv2` is strictly lazy-imported here so the package remains 100% pure-stdlib
    for all offline tests, CI checks, and JSON validation.
    """
    try:
        import cv2  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(
            "Optional dependency 'cv2' (opencv-contrib-python) is not installed. "
            "Install opencv-contrib-python to run real-photo ArUco calibration, "
            "or pass a pre-measured rwc.object_constraints.v1 JSON file."
        ) from exc

    img_p = Path(image_path)
    if not img_p.is_file():
        raise FileNotFoundError(f"Calibration photo not found: {img_p}")
    if not math.isfinite(ruler_verified_mm) or abs(ruler_verified_mm - A4_RULER_BAR_MM) > 1.0:
        raise ValueError(
            f"A4 print scale check failed: ruler_verified_mm={ruler_verified_mm} "
            f"(must be within +/-1.0 mm of {A4_RULER_BAR_MM} mm)"
        )

    image = cv2.imread(str(img_p))
    if image is None:
        raise ValueError(f"OpenCV failed to decode image: {img_p}")

    aruco_mod = getattr(cv2, "aruco", None)
    if aruco_mod is None:
        raise ImportError("Installed cv2 lacks cv2.aruco; install opencv-contrib-python.")

    dictionary = aruco_mod.getPredefinedDictionary(aruco_mod.DICT_4X4_50)
    detector = aruco_mod.ArucoDetector(dictionary, aruco_mod.DetectorParameters())
    corners, ids, _ = detector.detectMarkers(image)
    if ids is None or len(corners) < 1:
        raise ValueError("No ArUco DICT_4X4_50 fiducial markers detected in calibration photo")

    # Compute average marker side length in pixels against the known 50.0 mm square
    edge_px: list[float] = []
    for marker_corners in corners:
        pts = marker_corners[0]
        for i in range(4):
            p0 = pts[i]
            p1 = pts[(i + 1) % 4]
            edge_px.append(math.hypot(float(p1[0] - p0[0]), float(p1[1] - p0[1])))
    mean_edge_px = sum(edge_px) / len(edge_px)
    if mean_edge_px <= 1.0:
        raise ValueError("Detected ArUco marker too small for reliable mm/px calibration")

    mm_per_px = A4_FIDUCIAL_SQUARE_MM / mean_edge_px
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError("No object silhouette contour detected in calibration photo")

    largest = max(contours, key=cv2.contourArea)
    _, _, w_px, h_px = cv2.boundingRect(largest)
    width_mm = round(float(w_px) * mm_per_px, 2)
    depth_mm = round(float(h_px) * mm_per_px, 2)
    z_mm = round(float(object_height_mm), 2) if object_height_mm is not None else round(min(width_mm, depth_mm), 2)

    payload = ObjectConstraints(
        schema=SCHEMA_OBJECT_CONSTRAINTS,
        status="physical_measured",
        object_name=object_name,
        target_task_verb=target_task_verb,
        bbox_mm=[width_mm, depth_mm, z_mm],
        diameter_mm=round(0.5 * (width_mm + depth_mm), 2),
        mass_estimate_g=round(float(mass_estimate_g), 2),
        surface_friction_class=surface_friction_class,
        obstacle_clearances_mm={"table_surface_mm": 0.0},
        calibration_mat=default_a4_calibration_mat(),
        source_photo=img_p.name,
        ruler_verified_mm=round(float(ruler_verified_mm), 2),
        synthetic_marker=None,
        honesty_notice=(
            f"CALIBRATED_FROM_PHOTO: mm_per_px={mm_per_px:.4f} from {len(corners)} ArUco marker(s); "
            "verify object dimensions with calipers before printing."
        ),
    ).to_dict()
    errs = validate_object_constraints(payload)
    if errs:
        raise ValueError(f"Generated physical constraints failed validation: {errs}")
    return payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RWC A4 calibration mat measurement contract & validator.")
    ap.add_argument("--template", action="store_true", help="Emit an empty unmeasured rwc.object_constraints.v1 template.")
    ap.add_argument("--synthetic-demo", action="store_true", help="Emit deterministic synthetic Ø66 mm aluminum can constraints.")
    ap.add_argument("--validate", type=Path, help="Validate an existing rwc.object_constraints.v1 JSON file.")
    ap.add_argument("--photo", type=Path, help="Calibrate an object photo on the A4 mat (requires optional cv2).")
    ap.add_argument("--object-name", default="measured_object", help="Object name for --template or --photo.")
    ap.add_argument("--mass-g", type=float, default=100.0, help="Estimated mass (g) for --photo mode.")
    ap.add_argument("--friction", default="medium_matte_polymer", help="Surface friction class for --photo mode.")
    ap.add_argument("--ruler-mm", type=float, default=100.0, help="Measured 100 mm bar length (mm) for --photo mode.")
    ap.add_argument("--out", type=Path, help="Optional path to write generated JSON.")
    ap.add_argument("--json", action="store_true", help="Print structured JSON output.")
    args = ap.parse_args(argv)

    if args.validate:
        raw = json.loads(args.validate.read_text(encoding="utf-8"))
        errs = validate_object_constraints(raw)
        report = {
            "ok": len(errs) == 0,
            "path": args.validate.name,
            "schema": raw.get("schema") if isinstance(raw, dict) else None,
            "status": raw.get("status") if isinstance(raw, dict) else None,
            "errors": errs,
        }
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(f"aruco_measure validate [{'PASS' if report['ok'] else 'FAIL'}]: {len(errs)} error(s)")
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
        return 0 if report["ok"] else 1

    if args.photo:
        payload = measure_photo_with_aruco(
            args.photo,
            object_name=args.object_name,
            mass_estimate_g=args.mass_g,
            surface_friction_class=args.friction,
            ruler_verified_mm=args.ruler_mm,
        )
    elif args.synthetic_demo:
        payload = make_synthetic_can_demo()
    elif args.template:
        payload = make_unmeasured_template(object_name=args.object_name)
    else:
        ap.print_help()
        return 2

    if args.out:
        args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.json or not args.out:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
