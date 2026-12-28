#!/usr/bin/env python3
"""Pure-stdlib schemas, STL inspection, FDM mechanics, and printer safety gates.

Schemas validated:
  - rwc.object_constraints.v1
  - rwc.organ_spec.v1
  - rwc.organ_trial.v1  (compatible with rwc-pilot SO-101 trial telemetry)
  - rwc.print_job.v1

All verification in this package runs offline via MockPrinter, synthetic trial
bundles (SYNTHETIC_TRIAL_NOT_REAL_HARDWARE), and local PrusaSlicer CLI only —
zero physical prints or physical arm grasps have been run yet.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import struct
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

SCHEMA_OBJECT_CONSTRAINTS = "rwc.object_constraints.v1"
SCHEMA_ORGAN_SPEC = "rwc.organ_spec.v1"
SCHEMA_ORGAN_TRIAL = "rwc.organ_trial.v1"
SCHEMA_PRINT_JOB = "rwc.print_job.v1"

SYNTHETIC_MARKER = "SYNTHETIC_TRIAL_NOT_REAL_HARDWARE"
HONESTY_NOTICE_OFFLINE = (
    "OFFLINE_SIMULATION_ONLY: Verified via MockPrinter, synthetic trial bundles "
    "(SYNTHETIC_TRIAL_NOT_REAL_HARDWARE), and local PrusaSlicer CLI only — "
    "zero physical prints or physical arm grasps have been run yet."
)

# Unbypassable hardware printer safety ceilings
MAX_FILAMENT_MASS_G = 35.0
MAX_PRINT_TIME_MIN = 60.0
BED_LIMIT_MM: tuple[float, float, float] = (220.0, 220.0, 200.0)
MIN_WALL_MM = 1.2
MAX_WALL_MM = 8.0
MIN_SAFETY_FACTOR = 2.0

MATERIAL_PROFILES: dict[str, dict[str, float]] = {
    "PLA": {
        "nozzle_max_c": 230.0,
        "bed_max_c": 70.0,
        "nozzle_default_c": 210.0,
        "bed_default_c": 60.0,
        "density_g_cm3": 1.24,
        "allowable_xy_mpa": 50.0,
        "allowable_z_mpa": 18.0,
    },
    "PETG": {
        "nozzle_max_c": 260.0,
        "bed_max_c": 90.0,
        "nozzle_default_c": 240.0,
        "bed_default_c": 80.0,
        "density_g_cm3": 1.27,
        "allowable_xy_mpa": 45.0,
        "allowable_z_mpa": 20.0,
    },
}

ALLOWED_MATERIALS: tuple[str, ...] = tuple(MATERIAL_PROFILES.keys())
ALLOWED_PRIMITIVES: tuple[str, ...] = (
    "cylindrical_cradle_jaw",
    "finray_compliant_finger",
    "thin_object_scoop_wedge",
    "narrow_gap_hook",
    "switch_pusher_tip",
)
ALLOWED_ORIENTATIONS: tuple[str, ...] = (
    "flat_xy_strong_axis",
    "upright_z_axis",
)
ALLOWED_OUTCOMES: tuple[str, ...] = (
    "pass",
    "slip",
    "too_wide",
    "too_narrow",
    "flex_deflection",
    "layer_snap",
    "collision",
)
ALLOWED_TRIAL_STATUSES: tuple[str, ...] = (
    "unmeasured_template",
    "synthetic_demo",
    "physical_measured",
)
ALLOWED_SURFACE_FRICTION: tuple[str, ...] = (
    "very_low_smooth_metal",
    "low_glossy_plastic",
    "medium_matte_polymer",
    "high_rubber_textured",
)
ALLOWED_PRINTER_MODES: tuple[str, ...] = ("dry-run", "printer-armed")

SECRET_ENV_VARS: tuple[str, ...] = (
    "RWC_OCTOPRINT_API_KEY",
    "RWC_MOONRAKER_API_KEY",
    "RWC_PRUSALINK_API_KEY",
    "RWC_BAMBU_ACCESS_CODE",
    "RWC_BAMBU_CLOUD_TOKEN",
)

A4_WIDTH_MM = 210.0
A4_HEIGHT_MM = 297.0
A4_FIDUCIAL_SQUARE_MM = 50.0
A4_RULER_BAR_MM = 100.0


class SchemaValidationError(ValueError):
    """Raised when a schema payload violates mandatory invariants."""


class PrinterSafetyGateError(RuntimeError):
    """Raised when a print job violates any unbypassable printer safety gate."""

    def __init__(self, verdict: SafetyGateVerdict) -> None:
        self.verdict = verdict
        gates = ", ".join(verdict.failed_gates)
        super().__init__(f"Printer safety gate BLOCKED job (failed: {gates})")


def _is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_strict_bool(val: Any) -> bool:
    return type(val) is bool


def redact_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    """Scrub any configured printer API key / access code from log or error text."""
    out = text
    candidates: list[str] = [s for s in extra_secrets if s]
    for env_name in SECRET_ENV_VARS:
        val = os.environ.get(env_name, "")
        if val:
            candidates.append(val)
    for secret in sorted(set(candidates), key=len, reverse=True):
        if len(secret) >= 4:
            out = out.replace(secret, "[REDACTED]")
    return out


# ---------------------------------------------------------------------------
# Pure-stdlib STL Inspection (binary + ASCII)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StlInspection:
    path: str
    sha256: str
    file_bytes: int
    format: str
    triangle_count: int
    dup_vertex_triangles: int
    non_manifold_edges: int
    orientation_mismatches: int
    is_watertight: bool
    bbox_mm: list[float]
    min_z_mm: float
    volume_cm3: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _analyze_triangles(
    triangles: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]],
) -> dict[str, Any]:
    if not triangles:
        raise ValueError("STL has 0 triangles")
    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    vol6 = 0.0
    edge_counts: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = defaultdict(int)
    directed_edges: dict[tuple[tuple[float, float, float], tuple[float, float, float]], int] = defaultdict(int)
    dup_vert_tris = 0

    for v0, v1, v2 in triangles:
        if v0 == v1 or v1 == v2 or v2 == v0:
            dup_vert_tris += 1
            continue
        for x, y, z in (v0, v1, v2):
            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                raise ValueError("STL contains non-finite vertex coordinate")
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
    is_watertight = (
        len(triangles) > 0
        and dup_vert_tris == 0
        and non_manifold_edges == 0
        and orientation_mismatches == 0
        and vol6 > 0.0
    )
    return {
        "triangle_count": len(triangles),
        "dup_vertex_triangles": dup_vert_tris,
        "non_manifold_edges": non_manifold_edges,
        "orientation_mismatches": orientation_mismatches,
        "is_watertight": is_watertight,
        "bbox_mm": [
            round(max_x - min_x, 3),
            round(max_y - min_y, 3),
            round(max_z - min_z, 3),
        ],
        "min_z_mm": round(min_z, 4),
        "volume_cm3": round((vol6 / 6.0) / 1000.0, 4),
    }


def _parse_ascii_stl(data: bytes) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    text = data.decode("utf-8", errors="strict")
    verts: list[tuple[float, float, float]] = []
    vertex_re = re.compile(r"^\s*vertex\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s*$")
    for line in text.splitlines():
        m = vertex_re.match(line)
        if m:
            verts.append((float(m.group(1)), float(m.group(2)), float(m.group(3))))
    if not verts or len(verts) % 3 != 0:
        raise ValueError("Invalid ASCII STL vertex count")
    return [(verts[i], verts[i + 1], verts[i + 2]) for i in range(0, len(verts), 3)]


def inspect_stl_stdlib(path: str | Path) -> StlInspection:
    """Inspect binary or ASCII STL in pure stdlib (watertightness, bbox, volume, SHA-256)."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"STL file not found: {p}")
    data = p.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()

    stl_fmt = "binary"
    triangles: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    if len(data) >= 84:
        tri_count = struct.unpack_from("<I", data, 80)[0]
        if len(data) == 84 + 50 * tri_count and tri_count > 0:
            offset = 84
            for _ in range(tri_count):
                vals = struct.unpack_from("<12fH", data, offset)
                offset += 50
                triangles.append(
                    (
                        (vals[3], vals[4], vals[5]),
                        (vals[6], vals[7], vals[8]),
                        (vals[9], vals[10], vals[11]),
                    )
                )
        elif data.lstrip().startswith(b"solid"):
            stl_fmt = "ascii"
            triangles = _parse_ascii_stl(data)
        else:
            raise ValueError(f"STL size {len(data)} does not match binary header tri_count={tri_count}")
    elif data.lstrip().startswith(b"solid"):
        stl_fmt = "ascii"
        triangles = _parse_ascii_stl(data)
    else:
        raise ValueError(f"STL file too small ({len(data)} bytes)")

    stats = _analyze_triangles(triangles)
    return StlInspection(
        path=p.name,
        sha256=sha256,
        file_bytes=len(data),
        format=stl_fmt,
        triangle_count=stats["triangle_count"],
        dup_vertex_triangles=stats["dup_vertex_triangles"],
        non_manifold_edges=stats["non_manifold_edges"],
        orientation_mismatches=stats["orientation_mismatches"],
        is_watertight=stats["is_watertight"],
        bbox_mm=stats["bbox_mm"],
        min_z_mm=stats["min_z_mm"],
        volume_cm3=stats["volume_cm3"],
    )


# ---------------------------------------------------------------------------
# First-Principles FDM Anisotropy & Cantilever Mechanics Check
# ---------------------------------------------------------------------------


def check_spec_mechanics(
    params: dict[str, Any],
    material: str,
    print_orientation: str = "flat_xy_strong_axis",
) -> dict[str, Any]:
    """Compute rectangular cantilever root stress against XY vs Z-layer FDM limits."""
    if material not in MATERIAL_PROFILES:
        raise SchemaValidationError(f"Unsupported material {material!r}")
    if print_orientation not in ALLOWED_ORIENTATIONS:
        raise SchemaValidationError(f"Unsupported print_orientation {print_orientation!r}")

    prof = MATERIAL_PROFILES[material]
    wall_mm = float(params.get("wall_mm", 2.4))
    gusset_mm = float(params.get("gusset_mm", 0.0))
    root_width_mm = float(params.get("root_width_mm", 16.0))
    reach_mm = float(params.get("reach_mm", 48.0))
    target_load_n = float(params.get("target_load_n", 5.0))

    h_eff = wall_mm + 0.5 * gusset_mm
    section_modulus_mm3 = root_width_mm * (h_eff**2) / 6.0
    moment_nmm = target_load_n * reach_mm
    bending_stress_mpa = moment_nmm / section_modulus_mm3 if section_modulus_mm3 > 0 else math.inf

    sf_xy = prof["allowable_xy_mpa"] / bending_stress_mpa if bending_stress_mpa > 0 else math.inf
    sf_z = prof["allowable_z_mpa"] / bending_stress_mpa if bending_stress_mpa > 0 else math.inf
    governing_sf = sf_xy if print_orientation == "flat_xy_strong_axis" else sf_z

    return {
        "effective_root_thickness_mm": round(h_eff, 3),
        "section_modulus_mm3": round(section_modulus_mm3, 3),
        "bending_moment_nmm": round(moment_nmm, 2),
        "bending_stress_mpa": round(bending_stress_mpa, 3),
        "allowable_xy_mpa": prof["allowable_xy_mpa"],
        "allowable_z_mpa": prof["allowable_z_mpa"],
        "safety_factor_xy": round(sf_xy, 3),
        "safety_factor_z": round(sf_z, 3),
        "governing_orientation": print_orientation,
        "governing_safety_factor": round(governing_sf, 3),
        "passes_min_sf_2": governing_sf >= MIN_SAFETY_FACTOR,
    }


# ---------------------------------------------------------------------------
# Schema 1: rwc.object_constraints.v1
# ---------------------------------------------------------------------------


@dataclass
class ObjectConstraints:
    schema: str
    status: str
    object_name: str
    target_task_verb: str
    bbox_mm: list[float] | None
    diameter_mm: float | None
    mass_estimate_g: float | None
    surface_friction_class: str | None
    obstacle_clearances_mm: dict[str, float]
    calibration_mat: dict[str, Any]
    source_photo: str | None = None
    ruler_verified_mm: float | None = None
    synthetic_marker: str | None = None
    honesty_notice: str = HONESTY_NOTICE_OFFLINE

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_object_constraints(data: dict[str, Any]) -> list[str]:
    """Return list of validation errors (empty means valid)."""
    errs: list[str] = []
    if not isinstance(data, dict):
        return ["payload must be a JSON object"]
    if data.get("schema") != SCHEMA_OBJECT_CONSTRAINTS:
        errs.append(f"schema must be {SCHEMA_OBJECT_CONSTRAINTS!r}")
    status = data.get("status")
    if status not in ALLOWED_TRIAL_STATUSES:
        errs.append(f"status must be one of {ALLOWED_TRIAL_STATUSES}, got {status!r}")
    if not isinstance(data.get("object_name"), str) or not data["object_name"].strip():
        errs.append("object_name must be a non-empty string")
    if not isinstance(data.get("target_task_verb"), str) or not data["target_task_verb"].strip():
        errs.append("target_task_verb must be a non-empty string")

    mat = data.get("calibration_mat")
    if not isinstance(mat, dict):
        errs.append("calibration_mat must be an object")
    else:
        if mat.get("format") != "A4":
            errs.append("calibration_mat.format must be 'A4'")
        sz = mat.get("size_mm")
        if not (
            isinstance(sz, list)
            and len(sz) == 2
            and all(_is_finite_number(x) for x in sz)
            and abs(float(sz[0]) - A4_WIDTH_MM) < 1e-6
            and abs(float(sz[1]) - A4_HEIGHT_MM) < 1e-6
        ):
            errs.append("calibration_mat.size_mm must be [210.0, 297.0]")
        if not _is_finite_number(mat.get("fiducial_square_mm")) or abs(float(mat["fiducial_square_mm"]) - A4_FIDUCIAL_SQUARE_MM) > 1e-6:
            errs.append("calibration_mat.fiducial_square_mm must be 50.0")
        if not _is_finite_number(mat.get("ruler_check_bar_mm")) or abs(float(mat["ruler_check_bar_mm"]) - A4_RULER_BAR_MM) > 1e-6:
            errs.append("calibration_mat.ruler_check_bar_mm must be 100.0")

    obs = data.get("obstacle_clearances_mm")
    if not isinstance(obs, dict):
        errs.append("obstacle_clearances_mm must be an object")
    else:
        for k, v in obs.items():
            if not isinstance(k, str) or not _is_finite_number(v) or float(v) < 0.0:
                errs.append(f"obstacle_clearances_mm[{k!r}] must be a finite number >= 0")

    if status == "unmeasured_template":
        return errs

    if status == "synthetic_demo" and data.get("synthetic_marker") != SYNTHETIC_MARKER:
        errs.append(f"synthetic_demo requires synthetic_marker={SYNTHETIC_MARKER!r}")

    bbox = data.get("bbox_mm")
    if not (isinstance(bbox, list) and len(bbox) == 3 and all(_is_finite_number(x) and float(x) > 0.0 for x in bbox)):
        errs.append("bbox_mm must be 3 finite positive numbers [x, y, z]")

    diam = data.get("diameter_mm")
    if diam is not None and (not _is_finite_number(diam) or float(diam) <= 0.0):
        errs.append("diameter_mm must be null or a finite positive number")

    mass = data.get("mass_estimate_g")
    if not _is_finite_number(mass) or float(mass) <= 0.0:
        errs.append("mass_estimate_g must be a finite positive number")

    fric = data.get("surface_friction_class")
    if fric not in ALLOWED_SURFACE_FRICTION:
        errs.append(f"surface_friction_class must be one of {ALLOWED_SURFACE_FRICTION}")

    if status == "physical_measured":
        if data.get("synthetic_marker") is not None:
            errs.append("physical_measured must not carry synthetic_marker")
        if not isinstance(data.get("source_photo"), str) or not data["source_photo"].strip():
            errs.append("physical_measured requires non-empty source_photo")
        ruler = data.get("ruler_verified_mm")
        if not _is_finite_number(ruler) or abs(float(ruler) - A4_RULER_BAR_MM) > 1.0:
            errs.append("physical_measured requires ruler_verified_mm within +/-1.0 mm of 100.0 mm")

    return errs


# ---------------------------------------------------------------------------
# Schema 2: rwc.organ_spec.v1
# ---------------------------------------------------------------------------


@dataclass
class OrganSpec:
    schema: str
    organ_id: str
    generation: int
    primitive: str
    material: str
    print_orientation: str
    params: dict[str, Any]
    safety_checks: dict[str, Any]
    parent_organ_id: str | None = None
    mutation_summary: str = ""
    honesty_notice: str = HONESTY_NOTICE_OFFLINE

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_organ_spec(data: dict[str, Any]) -> list[str]:
    """Return list of validation errors for rwc.organ_spec.v1."""
    errs: list[str] = []
    if not isinstance(data, dict):
        return ["payload must be a JSON object"]
    if data.get("schema") != SCHEMA_ORGAN_SPEC:
        errs.append(f"schema must be {SCHEMA_ORGAN_SPEC!r}")
    if not isinstance(data.get("organ_id"), str) or not data["organ_id"].strip():
        errs.append("organ_id must be a non-empty string")
    gen = data.get("generation")
    if not _is_strict_int(gen) or gen < 1:
        errs.append("generation must be an integer >= 1")
    prim = data.get("primitive")
    if prim not in ALLOWED_PRIMITIVES:
        errs.append(f"primitive must be one of {ALLOWED_PRIMITIVES}, got {prim!r}")
    mat = data.get("material")
    if mat not in ALLOWED_MATERIALS:
        errs.append(f"material must be one of {ALLOWED_MATERIALS}, got {mat!r}")
    orient = data.get("print_orientation")
    if orient not in ALLOWED_ORIENTATIONS:
        errs.append(f"print_orientation must be one of {ALLOWED_ORIENTATIONS}, got {orient!r}")

    params = data.get("params")
    if not isinstance(params, dict):
        errs.append("params must be an object")
    else:
        wall = params.get("wall_mm")
        if not _is_finite_number(wall) or not (MIN_WALL_MM <= float(wall) <= MAX_WALL_MM):
            errs.append(f"params.wall_mm must be finite in [{MIN_WALL_MM}, {MAX_WALL_MM}] mm")
        for opt_nonneg in ("ridge_depth_mm", "ridge_pitch_mm", "gusset_mm", "tip_clearance_mm", "outer_chamfer_mm"):
            if opt_nonneg in params and (not _is_finite_number(params[opt_nonneg]) or float(params[opt_nonneg]) < 0.0):
                errs.append(f"params.{opt_nonneg} must be finite >= 0")
        for opt_pos in ("target_diam_mm", "jaw_gap_mm", "reach_mm", "root_width_mm", "target_load_n"):
            if opt_pos in params and (not _is_finite_number(params[opt_pos]) or float(params[opt_pos]) <= 0.0):
                errs.append(f"params.{opt_pos} must be finite > 0")
        if prim == "cylindrical_cradle_jaw":
            for req_key in ("target_diam_mm", "jaw_gap_mm", "wall_mm", "ridge_depth_mm", "ridge_pitch_mm"):
                if req_key not in params:
                    errs.append(f"cylindrical_cradle_jaw requires params.{req_key}")

    checks = data.get("safety_checks")
    if not isinstance(checks, dict):
        errs.append("safety_checks must be an object")
    else:
        if checks.get("zero_magnet_compliant") is not True:
            errs.append("safety_checks.zero_magnet_compliant must be true")
        if not errs and isinstance(params, dict) and mat in MATERIAL_PROFILES and orient in ALLOWED_ORIENTATIONS:
            mech = check_spec_mechanics(params, mat, orient)
            if not mech["passes_min_sf_2"]:
                errs.append(
                    f"FDM cantilever safety factor {mech['governing_safety_factor']:.2f} < {MIN_SAFETY_FACTOR:.1f} "
                    f"({orient}, wall={params.get('wall_mm')} mm)"
                )

    return errs


# ---------------------------------------------------------------------------
# Schema 3: rwc.organ_trial.v1 (compatible with rwc-pilot trial telemetry)
# ---------------------------------------------------------------------------


@dataclass
class OrganTrial:
    schema: str
    status: str
    organ_id: str
    generation: int
    outcome: str | None
    peak_load_pct: float | None
    max_pos_error_deg: float | None
    stalled_ms: int | None
    key_frame_paths: list[str] = field(default_factory=list)
    profile: str = "so101"
    notes: str = ""
    hardware_notes: str | None = None
    measured_at_utc: str | None = None
    synthetic_marker: str | None = None
    honesty_notice: str = HONESTY_NOTICE_OFFLINE

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_organ_trial(data: dict[str, Any]) -> list[str]:
    """Validate rwc.organ_trial.v1; strictly rejects empty/unmeasured physical_measured payloads."""
    errs: list[str] = []
    if not isinstance(data, dict):
        return ["payload must be a JSON object"]
    if data.get("schema") != SCHEMA_ORGAN_TRIAL:
        errs.append(f"schema must be {SCHEMA_ORGAN_TRIAL!r}")
    status = data.get("status")
    if status not in ALLOWED_TRIAL_STATUSES:
        errs.append(f"status must be one of {ALLOWED_TRIAL_STATUSES}, got {status!r}")
    if not isinstance(data.get("organ_id"), str) or not data["organ_id"].strip():
        errs.append("organ_id must be a non-empty string")
    gen = data.get("generation")
    if not _is_strict_int(gen) or gen < 1:
        errs.append("generation must be an integer >= 1")
    frames = data.get("key_frame_paths")
    if not isinstance(frames, list) or not all(isinstance(x, str) for x in frames):
        errs.append("key_frame_paths must be a list of path strings")

    outcome = data.get("outcome")
    peak_load = data.get("peak_load_pct")
    pos_err = data.get("max_pos_error_deg")
    stalled = data.get("stalled_ms")

    if status == "unmeasured_template":
        if outcome is not None and outcome not in ALLOWED_OUTCOMES:
            errs.append(f"outcome must be null or one of {ALLOWED_OUTCOMES}")
        return errs

    if outcome not in ALLOWED_OUTCOMES:
        errs.append(f"outcome must be one of {ALLOWED_OUTCOMES}, got {outcome!r}")
    if not _is_finite_number(peak_load) or not (0.0 <= float(peak_load) <= 150.0):
        errs.append("peak_load_pct must be a finite number in [0.0, 150.0]")
    if not _is_finite_number(pos_err) or float(pos_err) < 0.0:
        errs.append("max_pos_error_deg must be a finite number >= 0.0")
    if not _is_strict_int(stalled) or stalled < 0:
        errs.append("stalled_ms must be an integer >= 0")

    if status == "synthetic_demo":
        if data.get("synthetic_marker") != SYNTHETIC_MARKER:
            errs.append(f"synthetic_demo trial requires synthetic_marker={SYNTHETIC_MARKER!r}")
    elif status == "physical_measured":
        if data.get("synthetic_marker") is not None:
            errs.append("physical_measured trial must not include synthetic_marker")
        if not frames or not all(x.strip() for x in frames):
            errs.append("physical_measured trial requires >= 1 non-empty key_frame_paths entry")
        if not isinstance(data.get("measured_at_utc"), str) or not data["measured_at_utc"].strip():
            errs.append("physical_measured trial requires non-empty measured_at_utc timestamp")
        if not isinstance(data.get("hardware_notes"), str) or not data["hardware_notes"].strip():
            errs.append("physical_measured trial requires non-empty hardware_notes describing real bench setup")

    return errs


# ---------------------------------------------------------------------------
# Schema 4: rwc.print_job.v1 & UNBYPASSABLE Safety Gate
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SafetyGateVerdict:
    allowed: bool
    mode: str
    failed_gates: list[str]
    checks: dict[str, Any]
    honesty_notice: str = HONESTY_NOTICE_OFFLINE

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_print_safety_gate(
    job: dict[str, Any],
    *,
    mode: str = "dry-run",
) -> SafetyGateVerdict:
    """Evaluate ALL unbypassable printer safety gates before any upload or print start."""
    failed: list[str] = []
    checks: dict[str, Any] = {}

    armed_ok = mode == "printer-armed"
    checks["printer_armed_mode"] = {"pass": armed_ok, "mode": mode, "required": "printer-armed"}
    if not armed_ok:
        failed.append("printer_armed_mode")

    bed_val = job.get("bed_cleared_confirmed")
    bed_ok = _is_strict_bool(bed_val) and bed_val is True
    checks["bed_cleared_confirmed"] = {"pass": bed_ok, "value": bed_val}
    if not bed_ok:
        failed.append("bed_cleared_confirmed")

    mass = job.get("filament_mass_g")
    mass_ok = _is_finite_number(mass) and 0.0 < float(mass) <= MAX_FILAMENT_MASS_G
    checks["filament_mass_budget"] = {
        "pass": mass_ok,
        "filament_mass_g": mass,
        "limit_g": MAX_FILAMENT_MASS_G,
    }
    if not mass_ok:
        failed.append("filament_mass_budget")

    ptime = job.get("print_time_min")
    time_ok = _is_finite_number(ptime) and 0.0 < float(ptime) <= MAX_PRINT_TIME_MIN
    checks["print_time_budget"] = {
        "pass": time_ok,
        "print_time_min": ptime,
        "limit_min": MAX_PRINT_TIME_MIN,
    }
    if not time_ok:
        failed.append("print_time_budget")

    bbox = job.get("bbox_mm")
    bbox_ok = (
        isinstance(bbox, list)
        and len(bbox) == 3
        and all(_is_finite_number(v) and float(v) > 0.0 for v in bbox)
        and float(bbox[0]) <= BED_LIMIT_MM[0]
        and float(bbox[1]) <= BED_LIMIT_MM[1]
        and float(bbox[2]) <= BED_LIMIT_MM[2]
    )
    checks["bed_envelope_fit"] = {
        "pass": bbox_ok,
        "bbox_mm": bbox,
        "limit_mm": list(BED_LIMIT_MM),
    }
    if not bbox_ok:
        failed.append("bed_envelope_fit")

    mat = job.get("material")
    noz = job.get("nozzle_temp_c")
    bed_t = job.get("bed_temp_c")
    if mat in MATERIAL_PROFILES and _is_finite_number(noz) and _is_finite_number(bed_t):
        prof = MATERIAL_PROFILES[mat]
        temp_ok = (
            0.0 < float(noz) <= prof["nozzle_max_c"]
            and 0.0 <= float(bed_t) <= prof["bed_max_c"]
        )
        temp_lim = {"nozzle_max_c": prof["nozzle_max_c"], "bed_max_c": prof["bed_max_c"]}
    else:
        temp_ok = False
        temp_lim = None
    checks["thermal_ceiling"] = {
        "pass": temp_ok,
        "material": mat,
        "nozzle_temp_c": noz,
        "bed_temp_c": bed_t,
        "limits": temp_lim,
    }
    if not temp_ok:
        failed.append("thermal_ceiling")

    wt = job.get("stl_watertight")
    wt_ok = _is_strict_bool(wt) and wt is True
    checks["stl_watertight"] = {"pass": wt_ok, "stl_watertight": wt}
    if not wt_ok:
        failed.append("stl_watertight")

    sup_blocks = job.get("support_blocks")
    sup_mass = job.get("support_mass_g")
    sup_ok = (
        _is_strict_int(sup_blocks)
        and sup_blocks == 0
        and _is_finite_number(sup_mass)
        and abs(float(sup_mass)) == 0.0
    )
    checks["zero_support"] = {
        "pass": sup_ok,
        "support_blocks": sup_blocks,
        "support_mass_g": sup_mass,
    }
    if not sup_ok:
        failed.append("zero_support")

    return SafetyGateVerdict(
        allowed=(len(failed) == 0),
        mode=mode,
        failed_gates=failed,
        checks=checks,
        honesty_notice=HONESTY_NOTICE_OFFLINE,
    )


def validate_print_job(data: dict[str, Any]) -> list[str]:
    """Validate structural integrity of rwc.print_job.v1."""
    errs: list[str] = []
    if not isinstance(data, dict):
        return ["payload must be a JSON object"]
    if data.get("schema") != SCHEMA_PRINT_JOB:
        errs.append(f"schema must be {SCHEMA_PRINT_JOB!r}")
    if not isinstance(data.get("stl_path"), str) or not data["stl_path"].strip():
        errs.append("stl_path must be a non-empty string")
    sha = data.get("stl_sha256")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        errs.append("stl_sha256 must be a 64-hex SHA-256 string")
    if data.get("material") not in ALLOWED_MATERIALS:
        errs.append(f"material must be one of {ALLOWED_MATERIALS}")
    if not _is_strict_bool(data.get("bed_cleared_confirmed")):
        errs.append("bed_cleared_confirmed must be a strict boolean")
    if not _is_strict_bool(data.get("stl_watertight")):
        errs.append("stl_watertight must be a strict boolean")
    if not _is_strict_int(data.get("support_blocks")) or data["support_blocks"] < 0:
        errs.append("support_blocks must be an integer >= 0")
    if not _is_finite_number(data.get("support_mass_g")) or float(data["support_mass_g"]) < 0.0:
        errs.append("support_mass_g must be a finite number >= 0.0")
    if not _is_finite_number(data.get("filament_mass_g")) or float(data["filament_mass_g"]) <= 0.0:
        errs.append("filament_mass_g must be a finite number > 0.0")
    if not _is_finite_number(data.get("print_time_min")) or float(data["print_time_min"]) <= 0.0:
        errs.append("print_time_min must be a finite number > 0.0")
    bbox = data.get("bbox_mm")
    if not (isinstance(bbox, list) and len(bbox) == 3 and all(_is_finite_number(v) and float(v) > 0.0 for v in bbox)):
        errs.append("bbox_mm must be 3 finite positive numbers")
    if not _is_finite_number(data.get("nozzle_temp_c")):
        errs.append("nozzle_temp_c must be a finite number")
    if not _is_finite_number(data.get("bed_temp_c")):
        errs.append("bed_temp_c must be a finite number")
    if not isinstance(data.get("safety_verdict"), dict):
        errs.append("safety_verdict must be an object")
    return errs
