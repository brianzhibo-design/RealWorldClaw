#!/usr/bin/env python3
"""RealWorldClaw Physical Metrology & Calibration Loop (POSIX Python >= 3.9 stdlib).

Closes the core RWC physical production loop:
  Pre-registered WORK_ORDERS/<id>.json -> real physical measurements + photo SHA-256
  -> deterministic PASS / REWORK verdict -> calibrated printer/material shrinkage offsets
  -> M2 PROVEN_MEMORY entry (acceptance or pitfall) -> compensated CAD targets for next print.

Zero external dependencies; never fabricates measurements or overrides pre-registered tolerances.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import pathlib
import sys
from typing import Any

RUNTIME_DIR = pathlib.Path(__file__).resolve().parent
if str(RUNTIME_DIR) not in sys.path:
    sys.path.insert(0, str(RUNTIME_DIR))
import rwc_soul as soul  # noqa: E402


def _finite_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise soul.SoulError("INVALID_MEASUREMENT", f"{name} must be a finite number (got {val!r})")
    f = float(val)
    if math.isnan(f) or math.isinf(f):
        raise soul.SoulError("INVALID_MEASUREMENT", f"{name} must be finite")
    return f


def _sha256_file(path: pathlib.Path) -> str:
    if not path.exists() or not path.is_file() or path.is_symlink():
        raise soul.SoulError("MISSING_PHOTO_EVIDENCE", f"Evidence photo must be an existing regular file: {path.name}")
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _dimension_axis(metric_key: str) -> str:
    k = metric_key.lower()
    if "hole" in k or "bore" in k or "inner" in k or "diameter" in k:
        return "inner_hole_mm"
    if "_z_" in k or k.endswith("_z") or "height" in k or "thickness" in k:
        return "z_mm"
    return "outer_xy_mm"


def evaluate_work_order(
    wo_data: dict[str, Any],
    measurements: dict[str, Any],
    photo_paths: list[pathlib.Path],
) -> dict[str, Any]:
    """Deterministically evaluate physical measurements against pre-registered acceptance criteria."""
    criteria = wo_data.get("pre_registered_acceptance_criteria")
    if not isinstance(criteria, dict) or not criteria:
        raise soul.SoulError("MISSING_CRITERIA", "Work order lacks pre_registered_acceptance_criteria object")
    if not photo_paths:
        raise soul.SoulError("MISSING_PHOTO_EVIDENCE", "At least one physical evidence photo is required")

    photo_hashes = [{"file": p.name, "sha256": _sha256_file(p)} for p in photo_paths]
    checks: dict[str, dict[str, Any]] = {}
    deltas_by_axis: dict[str, list[float]] = {"outer_xy_mm": [], "inner_hole_mm": [], "z_mm": []}
    failures: list[str] = []

    for metric, spec in criteria.items():
        if not isinstance(spec, dict):
            raise soul.SoulError("INVALID_CRITERIA", f"Criterion '{metric}' must be an object")
        if "pass_range_mm" in spec:
            pr = spec["pass_range_mm"]
            if not isinstance(pr, list) or len(pr) != 2:
                raise soul.SoulError("INVALID_CRITERIA", f"Criterion '{metric}' pass_range_mm must be [lo, hi]")
            lo, hi = _finite_float(pr[0], f"{metric}.lo"), _finite_float(pr[1], f"{metric}.hi")
            if metric not in measurements:
                failures.append(f"missing_measurement:{metric}")
                checks[metric] = {"passed": False, "reason": "missing"}
                continue
            measured = _finite_float(measurements[metric], metric)
            nominal = _finite_float(spec["nominal"], f"{metric}.nominal") if "nominal" in spec else (lo + hi) / 2.0
            delta = round(measured - nominal, 4)
            ok = lo <= measured <= hi
            checks[metric] = {
                "nominal_mm": nominal,
                "measured_mm": measured,
                "delta_mm": delta,
                "pass_range_mm": [lo, hi],
                "passed": ok,
            }
            deltas_by_axis[_dimension_axis(metric)].append(delta)
            if not ok:
                failures.append(f"{metric}={measured}mm outside [{lo}, {hi}]")
        else:
            if metric not in measurements or not isinstance(measurements[metric], bool):
                failures.append(f"missing_or_nonbool:{metric}")
                checks[metric] = {"passed": False, "reason": "boolean pass/fail required"}
                continue
            ok = bool(measurements[metric])
            checks[metric] = {"passed": ok, "criterion": str(spec.get("criterion", ""))}
            if not ok:
                failures.append(f"failed_check:{metric}")

    verdict = "PASS" if not failures else "REWORK"
    axis_mean_deltas = {
        axis: round(sum(vals) / len(vals), 4)
        for axis, vals in deltas_by_axis.items()
        if vals
    }
    return {
        "verdict": verdict,
        "checks": checks,
        "failures": failures,
        "axis_mean_deltas_mm": axis_mean_deltas,
        "photos": photo_hashes,
        "evaluated_at": soul.utc_now(),
    }


def _update_calibration_ledger(
    root: pathlib.Path,
    *,
    printer_model: str,
    material: str,
    nozzle_mm: float,
    wo_id: str,
    axis_deltas: dict[str, float],
) -> dict[str, Any]:
    cal_path = root / "PRINTER_CALIBRATION.json"
    if cal_path.exists():
        cal = soul._read_json(root, "PRINTER_CALIBRATION.json")
    else:
        cal = {"schema_version": "0.1", "updated_at": soul.utc_now(), "profiles": {}}
    profiles = cal.setdefault("profiles", {})
    if not isinstance(profiles, dict):
        raise soul.SoulError("INVALID_STATE", "PRINTER_CALIBRATION.json profiles must be an object")

    key = f"{printer_model.strip()} | {material.strip()} | {nozzle_mm:g}mm"
    prof = profiles.setdefault(key, {"samples": [], "recommended_cad_offset_mm": {}})
    samples = prof.setdefault("samples", [])
    # Idempotently replace sample if same wo_id is re-evaluated
    samples = [s for s in samples if s.get("work_order_id") != wo_id]
    samples.append({"work_order_id": wo_id, "recorded_at": soul.utc_now(), "measured_delta_mm": axis_deltas})
    prof["samples"] = samples

    # Recommended CAD compensation offset = -mean(measured_delta_mm)
    # Example: if printed holes average -0.18mm undersized, CAD offset = +0.18mm
    rec_offsets: dict[str, float] = {}
    for axis in ("outer_xy_mm", "inner_hole_mm", "z_mm"):
        vals = [s["measured_delta_mm"][axis] for s in samples if axis in s.get("measured_delta_mm", {})]
        if vals:
            rec_offsets[axis] = round(-sum(vals) / len(vals), 4)
    prof["recommended_cad_offset_mm"] = rec_offsets
    prof["sample_count"] = len(samples)
    cal["updated_at"] = soul.utc_now()
    soul._write_json(root, "PRINTER_CALIBRATION.json", cal)
    return {"profile_key": key, "sample_count": len(samples), "recommended_cad_offset_mm": rec_offsets}


def settle_work_order(
    root: pathlib.Path,
    *,
    wo_filename: str,
    measurements: dict[str, Any],
    photo_paths: list[pathlib.Path],
    actual_time_min: float | None = None,
    actual_mass_g: float | None = None,
    human_minutes: float | None = None,
    record_memory_id: str | None = None,
) -> dict[str, Any]:
    """Atomically settle a WORK_ORDERS/<id>.json file, update printer calibration, and optionally log M2 memory."""
    wo_rel = pathlib.Path("WORK_ORDERS") / wo_filename
    wo_path = root / wo_rel
    soul._assert_safe_path(root, wo_path)
    if not wo_path.exists():
        raise soul.SoulError("MISSING_FILE", f"Work order not found: {wo_rel}")

    with soul._runtime_lock(root, exclusive=True):
        wo_data = soul._loads_strict(wo_path.read_text(encoding="utf-8"), wo_path.name)
        if not isinstance(wo_data, dict):
            raise soul.SoulError("INVALID_JSON", f"{wo_path.name} must be a JSON object")
        wo_id = str(wo_data.get("id") or wo_data.get("work_order_id") or wo_path.stem).strip()
        eval_res = evaluate_work_order(wo_data, measurements, photo_paths)

        first_sha = eval_res["photos"][0]["sha256"][:12]
        dim_summary = ", ".join(
            f"{k}={v['measured_mm']}mm"
            for k, v in eval_res["checks"].items()
            if "measured_mm" in v
        )
        ev_str = (
            f"{wo_id} {eval_res['verdict']}: {dim_summary}; "
            f"sha256:{first_sha} date={soul.utc_today()}"
        )
        # Validate our own generated acceptance evidence against rwc_soul's strict provenance gate
        soul._validate_evidence(ev_str)

        updated = copy.deepcopy(wo_data)
        updated["status"] = "accepted" if eval_res["verdict"] == "PASS" else "rejected"
        updated["verdict"] = eval_res["verdict"]
        updated["closed_at"] = eval_res["evaluated_at"]
        updated["acceptance_evidence"] = ev_str if eval_res["verdict"] == "PASS" else None
        updated["rejection_reason"] = "; ".join(eval_res["failures"]) if eval_res["failures"] else None
        updated["actual_results"] = {
            "evaluation": eval_res,
            "actual_time_min": _finite_float(actual_time_min, "actual_time_min") if actual_time_min is not None else None,
            "actual_mass_g": _finite_float(actual_mass_g, "actual_mass_g") if actual_mass_g is not None else None,
            "human_minutes": _finite_float(human_minutes, "human_minutes") if human_minutes is not None else None,
        }
        soul._atomic_write(root, wo_path, json.dumps(updated, indent=2, ensure_ascii=False, allow_nan=False) + "\n")

        printer = updated.get("printer") if isinstance(updated.get("printer"), dict) else {}
        cal_res = _update_calibration_ledger(
            root,
            printer_model=str(printer.get("model") or "unknown_printer"),
            material=str(printer.get("loaded_filament_material") or "PLA"),
            nozzle_mm=_finite_float(printer.get("nozzle_mm", 0.4), "nozzle_mm"),
            wo_id=wo_id,
            axis_deltas=eval_res["axis_mean_deltas_mm"],
        )

    mem_entry = None
    if record_memory_id:
        if eval_res["verdict"] == "PASS":
            claim = f"{wo_id} physical metrology PASS ({dim_summary}); CAD offsets updated for {cal_res['profile_key']}."
            kind = "acceptance"
        else:
            claim = f"{wo_id} physical metrology REWORK ({'; '.join(eval_res['failures'])}); calibrate CAD before reprint."
            kind = "pitfall"
        mem_entry = soul.append_memory(
            root,
            mem_id=record_memory_id,
            kind=kind,
            claim=claim,
            evidence=ev_str,
            tags=["hardware", "work_order", "metrology"],
        )

    return {
        "work_order_id": wo_id,
        "status": updated["status"],
        "verdict": eval_res["verdict"],
        "failures": eval_res["failures"],
        "acceptance_evidence": ev_str,
        "calibration": cal_res,
        "memory_recorded": mem_entry["id"] if mem_entry else None,
    }


def compute_compensated_dimension(
    root: pathlib.Path,
    *,
    printer_model: str,
    material: str,
    nozzle_mm: float,
    axis: str,
    nominal_mm: float,
) -> dict[str, Any]:
    if axis not in ("outer_xy_mm", "inner_hole_mm", "z_mm"):
        raise soul.SoulError("INVALID_ARGS", f"axis must be outer_xy_mm, inner_hole_mm, or z_mm (got {axis!r})")
    nom = _finite_float(nominal_mm, "nominal_mm")
    key = f"{printer_model.strip()} | {material.strip()} | {nozzle_mm:g}mm"
    cal_path = root / "PRINTER_CALIBRATION.json"
    if not cal_path.exists():
        return {"calibrated": False, "profile_key": key, "axis": axis, "nominal_mm": nom, "cad_offset_mm": 0.0, "compensated_cad_mm": nom}
    cal = soul._read_json(root, "PRINTER_CALIBRATION.json")
    prof = (cal.get("profiles") or {}).get(key)
    if not isinstance(prof, dict) or axis not in (prof.get("recommended_cad_offset_mm") or {}):
        return {"calibrated": False, "profile_key": key, "axis": axis, "nominal_mm": nom, "cad_offset_mm": 0.0, "compensated_cad_mm": nom}
    offset = _finite_float(prof["recommended_cad_offset_mm"][axis], "cad_offset_mm")
    return {
        "calibrated": True,
        "profile_key": key,
        "sample_count": prof.get("sample_count", 0),
        "axis": axis,
        "nominal_mm": nom,
        "cad_offset_mm": offset,
        "compensated_cad_mm": round(nom + offset, 4),
    }


def main(argv: list[str] | None = None) -> int:
    parser = soul._SoulArgumentParser(prog="rwc_metrology.py", description="RWC physical metrology settlement & CAD tolerance calibration")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_set = sub.add_parser("settle")
    p_set.add_argument("--root", type=pathlib.Path, default=None)
    p_set.add_argument("--work-order", required=True, help="Filename inside WORK_ORDERS/ (e.g. WO-20261227-001.json)")
    p_set.add_argument("--measurements-json", required=True, help="JSON object of physical measurements")
    p_set.add_argument("--photo", action="append", required=True, type=pathlib.Path, help="Physical evidence photo path (repeatable)")
    p_set.add_argument("--actual-time-min", type=float, default=None)
    p_set.add_argument("--actual-mass-g", type=float, default=None)
    p_set.add_argument("--human-minutes", type=float, default=None)
    p_set.add_argument("--record-memory-id", default=None, help="Optional M2 memory id to record acceptance/pitfall")

    p_comp = sub.add_parser("compensate")
    p_comp.add_argument("--root", type=pathlib.Path, default=None)
    p_comp.add_argument("--printer", required=True)
    p_comp.add_argument("--material", required=True)
    p_comp.add_argument("--nozzle-mm", type=float, default=0.4)
    p_comp.add_argument("--axis", choices=("outer_xy_mm", "inner_hole_mm", "z_mm"), required=True)
    p_comp.add_argument("--nominal-mm", type=float, required=True)

    try:
        args = parser.parse_args(argv)
        root = soul._resolve_root(args.root)
        if args.cmd == "settle":
            meas = soul._loads_strict(args.measurements_json, "--measurements-json")
            if not isinstance(meas, dict):
                raise soul.SoulError("INVALID_ARGS", "--measurements-json must be a JSON object")
            res = settle_work_order(
                root,
                wo_filename=args.work_order,
                measurements=meas,
                photo_paths=args.photo,
                actual_time_min=args.actual_time_min,
                actual_mass_g=args.actual_mass_g,
                human_minutes=args.human_minutes,
                record_memory_id=args.record_memory_id,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res["verdict"] == "PASS" else 2
        if args.cmd == "compensate":
            res = compute_compensated_dimension(
                root,
                printer_model=args.printer,
                material=args.material,
                nozzle_mm=args.nozzle_mm,
                axis=args.axis,
                nominal_mm=args.nominal_mm,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0
    except soul.SoulError as exc:
        print(json.dumps({"error": exc.code, "message": exc.message}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
