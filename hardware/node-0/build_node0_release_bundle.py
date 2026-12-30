#!/usr/bin/env python3
"""Pure-stdlib deterministic SHA-256 RWAP v1 Physical Release Bundler for RWC Node-0.

Unifies all three physical CAD/CAM compilers into a single verified release directory:
  1) `compile_node0_pcb.py`       -> `gerbers_jlc.zip`, `bom_jlc.csv`, `cpl_jlc.csv`
  2) `compile_node0_enclosure.py` -> `rwc_node0_enclosure.stl` (+ `.3mf`)
  3) `compile_node0_bracket.py`   -> `rwc_node0_cnc_bracket.stl`

Performs:
  - Deterministic SHA-256 digest computation over exact physical output bytes on disk
  - Mechanical mating tolerance stackup verification:
      * PCB (`54.0 x 38.0 mm`) fits cleanly inside Enclosure (`64.0 x 46.0 mm`) inner cavity
        with wall thickness `>= 1.2 mm` and lateral clearance `>= 1.2 mm` per side
      * Enclosure (`64.0 x 46.0 mm`) mounts cleanly onto CNC Bracket (`64.0 x 46.0 mm`)
        base footprint with coaxial center pilot clearance
  - Emits `rwc_node0_release_manifest.json` strictly conforming to `RWAP v1`
    (`schema: "rwap.catalog.v1"`, `representation_class: "physical_truth"`,
    `verification_state: "DESIGN_CAD"`).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import secrets
import sys
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import compile_node0_bracket as node0_bracket  # noqa: E402
import compile_node0_enclosure as node0_enclosure  # noqa: E402
import compile_node0_pcb as node0_pcb  # noqa: E402

ENCLOSURE_WALL_MM = 2.8
ENCLOSURE_FLOOR_MM = 3.0
ENCLOSURE_STANDOFF_HEIGHT_MM = 5.0
MIN_ENCLOSURE_WALL_MM = 1.2
MIN_PCB_CAVITY_CLEARANCE_PER_SIDE_MM = 1.2
MAX_ENCLOSURE_BRACKET_FOOTPRINT_DELTA_MM = 0.35
UTC_TS_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file(path: pathlib.Path) -> tuple[str, int]:
    raw = path.read_bytes()
    return hashlib.sha256(raw).hexdigest(), len(raw)


def _atomic_write_bytes(path: pathlib.Path, data: bytes) -> None:
    if path.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}.{secrets.token_hex(4)}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(tmp), flags, 0o644)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def verify_mating_tolerance_stackup(
    *,
    pcb_dims_mm: tuple[float, float, float],
    enclosure_nominal_mm: tuple[float, float, float],
    enclosure_compiled_mm: tuple[float, float, float],
    enclosure_pilot_aperture_mm: tuple[float, float],
    bracket_envelope_mm: tuple[float, float, float],
    bracket_pilot_center_xy_mm: tuple[float, float],
    bracket_pilot_aperture_mm: tuple[float, float],
    enclosure_wall_mm: float = ENCLOSURE_WALL_MM,
    enclosure_floor_mm: float = ENCLOSURE_FLOOR_MM,
    enclosure_standoff_mm: float = ENCLOSURE_STANDOFF_HEIGHT_MM,
) -> dict[str, Any]:
    """Verify full mechanical mating tolerance stackup across PCB, Enclosure, and CNC Bracket."""
    pcb_x, pcb_y, pcb_z = (float(v) for v in pcb_dims_mm)
    enc_nom_x, enc_nom_y, enc_nom_z = (float(v) for v in enclosure_nominal_mm)
    enc_x, enc_y, enc_z = (float(v) for v in enclosure_compiled_mm)
    brk_x, brk_y, brk_z = (float(v) for v in bracket_envelope_mm)

    # 1) PCB -> Enclosure inner cavity fit (evaluated on nominal printed geometry & compiled geometry)
    cavity_x_mm = round(enc_nom_x - 2.0 * enclosure_wall_mm, 4)
    cavity_y_mm = round(enc_nom_y - 2.0 * enclosure_wall_mm, 4)
    cavity_z_mm = round(enc_nom_z - enclosure_floor_mm, 4)
    clearance_x_per_side_mm = round((cavity_x_mm - pcb_x) / 2.0, 4)
    clearance_y_per_side_mm = round((cavity_y_mm - pcb_y) / 2.0, 4)
    min_lateral_clearance_mm = round(min(clearance_x_per_side_mm, clearance_y_per_side_mm), 4)
    z_headroom_above_pcb_mm = round(enc_nom_z - (enclosure_floor_mm + enclosure_standoff_mm + pcb_z), 4)

    issues: list[str] = []
    if enclosure_wall_mm < MIN_ENCLOSURE_WALL_MM:
        issues.append(
            f"Enclosure wall {enclosure_wall_mm:.3f}mm below minimum {MIN_ENCLOSURE_WALL_MM:.1f}mm."
        )
    if clearance_x_per_side_mm < MIN_PCB_CAVITY_CLEARANCE_PER_SIDE_MM:
        issues.append(
            f"PCB X clearance per side {clearance_x_per_side_mm:.3f}mm < "
            f"{MIN_PCB_CAVITY_CLEARANCE_PER_SIDE_MM:.1f}mm (PCB {pcb_x}mm vs cavity {cavity_x_mm}mm)."
        )
    if clearance_y_per_side_mm < MIN_PCB_CAVITY_CLEARANCE_PER_SIDE_MM:
        issues.append(
            f"PCB Y clearance per side {clearance_y_per_side_mm:.3f}mm < "
            f"{MIN_PCB_CAVITY_CLEARANCE_PER_SIDE_MM:.1f}mm (PCB {pcb_y}mm vs cavity {cavity_y_mm}mm)."
        )
    if z_headroom_above_pcb_mm <= 0.0:
        issues.append(f"Insufficient Z headroom above seated PCB: {z_headroom_above_pcb_mm:.3f}mm.")

    # 2) Enclosure -> CNC Bracket base footprint mating
    nominal_footprint_delta_x_mm = round(abs(enc_nom_x - brk_x), 4)
    nominal_footprint_delta_y_mm = round(abs(enc_nom_y - brk_y), 4)
    compiled_footprint_delta_x_mm = round(abs(enc_x - brk_x), 4)
    compiled_footprint_delta_y_mm = round(abs(enc_y - brk_y), 4)

    if nominal_footprint_delta_x_mm > 0.05 or nominal_footprint_delta_y_mm > 0.05:
        issues.append(
            f"Enclosure nominal footprint ({enc_nom_x}x{enc_nom_y}mm) does not match CNC bracket "
            f"base footprint ({brk_x}x{brk_y}mm)."
        )
    if (
        compiled_footprint_delta_x_mm > MAX_ENCLOSURE_BRACKET_FOOTPRINT_DELTA_MM
        or compiled_footprint_delta_y_mm > MAX_ENCLOSURE_BRACKET_FOOTPRINT_DELTA_MM
    ):
        issues.append(
            f"Calibrated enclosure envelope ({enc_x}x{enc_y}mm) exceeds "
            f"+/-{MAX_ENCLOSURE_BRACKET_FOOTPRINT_DELTA_MM}mm mating window vs CNC bracket ({brk_x}x{brk_y}mm)."
        )

    # 3) Coaxial central shaft / pilot hole clearance alignment
    enc_pilot_center = (round(enc_nom_x / 2.0, 4), round(enc_nom_y / 2.0, 4))
    coaxial_offset_x_mm = round(abs(enc_pilot_center[0] - bracket_pilot_center_xy_mm[0]), 4)
    coaxial_offset_y_mm = round(abs(enc_pilot_center[1] - bracket_pilot_center_xy_mm[1]), 4)
    pilot_radial_clearance_mm = round(
        (min(bracket_pilot_aperture_mm) - max(enclosure_pilot_aperture_mm)) / 2.0,
        4,
    )
    if coaxial_offset_x_mm > 0.05 or coaxial_offset_y_mm > 0.05:
        issues.append(
            f"Pilot bore coaxiality offset ({coaxial_offset_x_mm}, {coaxial_offset_y_mm})mm exceeds 0.05mm."
        )
    if pilot_radial_clearance_mm < 0.0:
        issues.append(
            f"CNC bracket pilot bore {bracket_pilot_aperture_mm}mm smaller than enclosure pilot "
            f"{enclosure_pilot_aperture_mm}mm."
        )

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "pcb_to_enclosure": {
            "passed": (
                enclosure_wall_mm >= MIN_ENCLOSURE_WALL_MM
                and clearance_x_per_side_mm >= MIN_PCB_CAVITY_CLEARANCE_PER_SIDE_MM
                and clearance_y_per_side_mm >= MIN_PCB_CAVITY_CLEARANCE_PER_SIDE_MM
                and z_headroom_above_pcb_mm > 0.0
            ),
            "pcb_mm": [round(pcb_x, 4), round(pcb_y, 4), round(pcb_z, 4)],
            "enclosure_nominal_mm": [round(enc_nom_x, 4), round(enc_nom_y, 4), round(enc_nom_z, 4)],
            "enclosure_wall_mm": round(enclosure_wall_mm, 4),
            "min_wall_requirement_mm": MIN_ENCLOSURE_WALL_MM,
            "inner_cavity_mm": [cavity_x_mm, cavity_y_mm, cavity_z_mm],
            "clearance_per_side_mm": {"x": clearance_x_per_side_mm, "y": clearance_y_per_side_mm},
            "min_clearance_per_side_mm": min_lateral_clearance_mm,
            "min_clearance_requirement_mm": MIN_PCB_CAVITY_CLEARANCE_PER_SIDE_MM,
            "z_headroom_above_pcb_mm": z_headroom_above_pcb_mm,
        },
        "enclosure_to_cnc_bracket": {
            "passed": (
                nominal_footprint_delta_x_mm <= 0.05
                and nominal_footprint_delta_y_mm <= 0.05
                and compiled_footprint_delta_x_mm <= MAX_ENCLOSURE_BRACKET_FOOTPRINT_DELTA_MM
                and compiled_footprint_delta_y_mm <= MAX_ENCLOSURE_BRACKET_FOOTPRINT_DELTA_MM
            ),
            "enclosure_nominal_footprint_mm": [round(enc_nom_x, 4), round(enc_nom_y, 4)],
            "enclosure_compiled_footprint_mm": [round(enc_x, 4), round(enc_y, 4)],
            "bracket_base_footprint_mm": [round(brk_x, 4), round(brk_y, 4)],
            "bracket_envelope_mm": [round(brk_x, 4), round(brk_y, 4), round(brk_z, 4)],
            "nominal_footprint_delta_mm": [nominal_footprint_delta_x_mm, nominal_footprint_delta_y_mm],
            "compiled_footprint_delta_mm": [compiled_footprint_delta_x_mm, compiled_footprint_delta_y_mm],
            "max_allowed_footprint_delta_mm": MAX_ENCLOSURE_BRACKET_FOOTPRINT_DELTA_MM,
        },
        "pilot_coaxiality": {
            "passed": coaxial_offset_x_mm <= 0.05 and coaxial_offset_y_mm <= 0.05 and pilot_radial_clearance_mm >= 0.0,
            "enclosure_pilot_center_xy_mm": list(enc_pilot_center),
            "bracket_pilot_center_xy_mm": [round(bracket_pilot_center_xy_mm[0], 4), round(bracket_pilot_center_xy_mm[1], 4)],
            "coaxial_offset_mm": [coaxial_offset_x_mm, coaxial_offset_y_mm],
            "enclosure_pilot_aperture_mm": [round(v, 4) for v in enclosure_pilot_aperture_mm],
            "bracket_pilot_aperture_mm": [round(v, 4) for v in bracket_pilot_aperture_mm],
            "radial_clearance_mm": pilot_radial_clearance_mm,
        },
    }


def _compute_bundle_digest(artifacts: list[dict[str, Any]]) -> str:
    """Compute a deterministic SHA-256 root digest over sorted physical artifact records."""
    canonical = [
        {"artifact_id": a["artifact_id"], "filename": a["filename"], "bytes": a["bytes"], "sha256": a["sha256"]}
        for a in sorted(artifacts, key=lambda item: item["filename"])
    ]
    payload = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def build_node0_release_bundle(
    out_dir: pathlib.Path,
    *,
    calibration_file: pathlib.Path | None = None,
    spec_path: pathlib.Path | None = None,
    printer_model: str = "Bambu Lab P2S",
    material: str = "PLA",
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Compile PCB, Enclosure, and CNC Bracket into `out_dir` and emit RWAP v1 release manifest."""
    ts = generated_at or _utc_now_iso()
    if not UTC_TS_RE.match(ts):
        raise ValueError(f"generated_at must match YYYY-MM-DDTHH:MM:SSZ, got {ts!r}")

    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) Compile all 3 physical subsystems into the target release bundle directory
    pcb_report = node0_pcb.compile_node0_pcb(out_dir, spec_path=spec_path)
    enc_report = node0_enclosure.compile_node0_enclosure(
        out_dir,
        calibration_file=calibration_file,
        printer_model=printer_model,
        material=material,
    )
    brk_report = node0_bracket.compile_node0_bracket(out_dir)

    # 2) Verify mechanical mating tolerance stackup across PCB <-> Enclosure <-> CNC Bracket
    pcb_board = pcb_report["board_mm"]
    pcb_bounds = [float(pcb_board["width"]), float(pcb_board["height"]), float(pcb_board["thickness_mm"])]
    enc_nom = tuple(float(v) for v in enc_report["nominal_mm"])
    enc_bbox = tuple(float(v) for v in enc_report["mesh"]["bbox_mm"])
    enc_pilot = tuple(float(v) for v in enc_report["pilot_hole_aperture_mm"])
    brk_bbox = tuple(float(v) for v in brk_report["mesh"]["bbox_mm"])
    brk_pilot_center = tuple(float(v) for v in brk_report["features"]["central_pilot_bore"]["center_xy_mm"])
    brk_pilot_ap = tuple(float(v) for v in brk_report["features"]["central_pilot_bore"]["aperture_mm"])

    stackup = verify_mating_tolerance_stackup(
        pcb_dims_mm=(pcb_bounds[0], pcb_bounds[1], pcb_bounds[2]),
        enclosure_nominal_mm=(enc_nom[0], enc_nom[1], enc_nom[2]),
        enclosure_compiled_mm=(enc_bbox[0], enc_bbox[1], enc_bbox[2]),
        enclosure_pilot_aperture_mm=(enc_pilot[0], enc_pilot[1]),
        bracket_envelope_mm=(brk_bbox[0], brk_bbox[1], brk_bbox[2]),
        bracket_pilot_center_xy_mm=(brk_pilot_center[0], brk_pilot_center[1]),
        bracket_pilot_aperture_mm=(brk_pilot_ap[0], brk_pilot_ap[1]),
    )
    if not stackup["passed"]:
        raise ValueError("Node-0 mating tolerance stackup check failed: " + "; ".join(stackup["issues"]))

    # 3) Compute deterministic SHA-256 hashes from exact files on disk and cross-check compiler digests
    expected_files: list[tuple[str, str]] = [
        ("gerbers_jlc.zip", pcb_report["artifacts"]["gerbers_jlc.zip"]["sha256"]),
        ("bom_jlc.csv", pcb_report["artifacts"]["bom_jlc.csv"]["sha256"]),
        ("cpl_jlc.csv", pcb_report["artifacts"]["cpl_jlc.csv"]["sha256"]),
        ("rwc_node0_enclosure.stl", enc_report["artifacts"]["stl"]["sha256"]),
        ("rwc_node0_cnc_bracket.stl", brk_report["artifacts"]["stl"]["sha256"]),
    ]
    disk_digests: dict[str, tuple[str, int]] = {}
    for fname, expected_sha in expected_files:
        fpath = out_dir / fname
        if not fpath.is_file():
            raise FileNotFoundError(f"Expected compiled artifact missing from bundle: {fname}")
        digest, size_bytes = _sha256_file(fpath)
        if digest != expected_sha:
            raise RuntimeError(f"SHA-256 mismatch on disk for {fname}: disk={digest} compiler={expected_sha}")
        disk_digests[fname] = (digest, size_bytes)

    node_id = str(pcb_report.get("node_id", "RWC-NODE-0"))
    version = str(pcb_report.get("version", "0.1.0"))

    # 4) Build strict RWAP v1 PhysicalArtifact entries
    artifacts: list[dict[str, Any]] = [
        {
            "schema": "rwap.physical_artifact.v1",
            "artifact_id": "node0_pcb_gerbers",
            "display_name": "RWC Node-0 2-Layer Controller PCB Gerbers & Excellon Drill",
            "representation_class": "physical_truth",
            "is_non_physical_metaphor": False,
            "truth_layer": "gerber_2d_cam",
            "verification_state": "DESIGN_CAD",
            "sha256": disk_digests["gerbers_jlc.zip"][0],
            "bounds_mm": pcb_bounds,
            "filename": "gerbers_jlc.zip",
            "content_type": "application/zip",
            "bytes": disk_digests["gerbers_jlc.zip"][1],
            "layers": int(pcb_board["layers"]),
            "dfm_passed": bool(pcb_report["dfm"]["passed"]),
            "engineering_status": pcb_report["engineering_status"],
            "provenance": {
                "source": "hardware/node-0/compile_node0_pcb.py",
                "generator": "hardware/node-0/compile_node0_pcb.py",
                "generated_at": ts,
                "node_id": node_id,
            },
        },
        {
            "schema": "rwap.physical_artifact.v1",
            "artifact_id": "node0_pcb_bom",
            "display_name": "RWC Node-0 JLCPCB SMT Bill of Materials (BOM)",
            "representation_class": "physical_truth",
            "is_non_physical_metaphor": False,
            "truth_layer": "gerber_2d_cam",
            "verification_state": "DESIGN_CAD",
            "sha256": disk_digests["bom_jlc.csv"][0],
            "bounds_mm": pcb_bounds,
            "filename": "bom_jlc.csv",
            "content_type": "text/csv",
            "bytes": disk_digests["bom_jlc.csv"][1],
            "layers": int(pcb_board["layers"]),
            "dfm_passed": bool(pcb_report["dfm"]["passed"]),
            "component_count": int(pcb_report["dfm"]["component_count"]),
            "provenance": {
                "source": "hardware/node-0/compile_node0_pcb.py",
                "generator": "hardware/node-0/compile_node0_pcb.py",
                "generated_at": ts,
                "node_id": node_id,
            },
        },
        {
            "schema": "rwap.physical_artifact.v1",
            "artifact_id": "node0_pcb_cpl",
            "display_name": "RWC Node-0 JLCPCB SMT Pick-and-Place Centroids (CPL)",
            "representation_class": "physical_truth",
            "is_non_physical_metaphor": False,
            "truth_layer": "gerber_2d_cam",
            "verification_state": "DESIGN_CAD",
            "sha256": disk_digests["cpl_jlc.csv"][0],
            "bounds_mm": pcb_bounds,
            "filename": "cpl_jlc.csv",
            "content_type": "text/csv",
            "bytes": disk_digests["cpl_jlc.csv"][1],
            "layers": int(pcb_board["layers"]),
            "dfm_passed": bool(pcb_report["dfm"]["passed"]),
            "component_count": int(pcb_report["dfm"]["component_count"]),
            "provenance": {
                "source": "hardware/node-0/compile_node0_pcb.py",
                "generator": "hardware/node-0/compile_node0_pcb.py",
                "generated_at": ts,
                "node_id": node_id,
            },
        },
        {
            "schema": "rwap.physical_artifact.v1",
            "artifact_id": "node0_enclosure",
            "display_name": "RWC Node-0 Calibrated 3DP Snap-Fit Enclosure (STL)",
            "representation_class": "physical_truth",
            "is_non_physical_metaphor": False,
            "truth_layer": "stl_3d_cad",
            "verification_state": "DESIGN_CAD",
            "sha256": disk_digests["rwc_node0_enclosure.stl"][0],
            "bounds_mm": list(enc_bbox),
            "filename": "rwc_node0_enclosure.stl",
            "content_type": "model/stl",
            "bytes": disk_digests["rwc_node0_enclosure.stl"][1],
            "triangle_count": int(enc_report["mesh"]["triangle_count"]),
            "vertex_count": int(enc_report["mesh"]["vertex_count"]),
            "watertight": bool(enc_report["mesh"]["watertight"]),
            "volume_cm3": float(enc_report["mesh"]["volume_cm3"]),
            "dfm_passed": True,
            "stl_url": "/rwc/physical-artifacts/stl?id=node0_enclosure",
            "provenance": {
                "source": "hardware/node-0/compile_node0_enclosure.py",
                "generator": "hardware/node-0/compile_node0_enclosure.py",
                "generated_at": ts,
                "node_id": node_id,
                "calibration_applied": bool(enc_report["calibration"]["calibrated"]),
                "calibrated": bool(enc_report["calibration"]["calibrated"]),
                "watertight": bool(enc_report["mesh"]["watertight"]),
            },
        },
        {
            "schema": "rwap.physical_artifact.v1",
            "artifact_id": "node0_cnc_bracket",
            "display_name": "RWC Node-0 6061-T6 CNC Servo Mounting Bracket (STL)",
            "representation_class": "physical_truth",
            "is_non_physical_metaphor": False,
            "truth_layer": "stl_3d_cad",
            "verification_state": "DESIGN_CAD",
            "sha256": disk_digests["rwc_node0_cnc_bracket.stl"][0],
            "bounds_mm": list(brk_bbox),
            "filename": "rwc_node0_cnc_bracket.stl",
            "content_type": "model/stl",
            "bytes": disk_digests["rwc_node0_cnc_bracket.stl"][1],
            "triangle_count": int(brk_report["mesh"]["triangle_count"]),
            "vertex_count": int(brk_report["mesh"]["vertex_count"]),
            "watertight": bool(brk_report["mesh"]["watertight"]),
            "volume_cm3": float(brk_report["mesh"]["volume_cm3"]),
            "dfm_passed": bool(brk_report["dfm"]["passed"]),
            "material": brk_report["dfm"]["material"],
            "sheet_metal_laser_eligible": bool(brk_report["dfm"]["sheet_metal_laser_eligible"]),
            "stl_url": "/rwc/physical-artifacts/stl?id=node0_cnc_bracket",
            "provenance": {
                "source": "hardware/node-0/compile_node0_bracket.py",
                "generator": "hardware/node-0/compile_node0_bracket.py",
                "generated_at": ts,
                "node_id": node_id,
                "watertight": bool(brk_report["mesh"]["watertight"]),
            },
        },
    ]

    bundle_sha256 = _compute_bundle_digest(artifacts)

    manifest: dict[str, Any] = {
        "ok": True,
        "schema": "rwap.catalog.v1",
        "generated_at": ts,
        "node_id": node_id,
        "version": version,
        "verification_state": "DESIGN_CAD",
        "bundle_sha256": bundle_sha256,
        "artifact_count": len(artifacts),
        "tolerance_stackup": stackup,
        "cnc_bracket_dfm": {
            "passed": brk_report["dfm"]["passed"],
            "material": brk_report["dfm"]["material"],
            "stock_envelope_mm": brk_report["dfm"]["stock_envelope_mm"],
            "min_wall_mm": brk_report["dfm"]["min_wall_mm"],
            "max_aspect_ratio": brk_report["dfm"]["max_aspect_ratio"],
            "sheet_metal_laser_eligible": brk_report["dfm"]["sheet_metal_laser_eligible"],
            "sheet_metal_laser_reason": brk_report["dfm"]["sheet_metal_laser_reason"],
        },
        "artifacts": artifacts,
    }

    manifest_path = out_dir / "rwc_node0_release_manifest.json"
    _atomic_write_bytes(
        manifest_path,
        (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build unified SHA-256 RWAP v1 physical release bundle for RWC Node-0."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        required=True,
        help="Target directory for compiled physical artifacts and rwc_node0_release_manifest.json",
    )
    parser.add_argument(
        "--calibration-file",
        type=pathlib.Path,
        default=None,
        help="Optional PRINTER_CALIBRATION.json path for enclosure shrinkage compensation",
    )
    parser.add_argument(
        "--spec",
        type=pathlib.Path,
        default=None,
        help="Optional node0_spec.json path",
    )
    parser.add_argument("--printer", default="Bambu Lab P2S")
    parser.add_argument("--material", default="PLA")
    parser.add_argument(
        "--generated-at",
        default=None,
        help="Optional UTC timestamp (YYYY-MM-DDTHH:MM:SSZ) for reproducible manifest metadata",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit full RWAP v1 manifest JSON to stdout",
    )
    args = parser.parse_args(argv)
    manifest = build_node0_release_bundle(
        args.out_dir,
        calibration_file=args.calibration_file,
        spec_path=args.spec,
        printer_model=args.printer,
        material=args.material,
        generated_at=args.generated_at,
    )
    if args.json:
        print(json.dumps(manifest, indent=2, ensure_ascii=False))
    else:
        print(
            f"Built RWAP v1 release bundle for {manifest['node_id']} v{manifest['version']}: "
            f"{manifest['artifact_count']} physical truth artifacts, "
            f"tolerance_stackup={'PASS' if manifest['tolerance_stackup']['passed'] else 'FAIL'}, "
            f"bundle_sha256={manifest['bundle_sha256'][:16]}..."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
