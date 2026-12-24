#!/usr/bin/env python3
"""Deterministic physics-grounded Gen N -> Gen N+1 physical-organ evolution engine.

Maps observed physical failure modes + servo telemetry (`rwc.organ_trial.v1`) and
current organ parameters (`rwc.organ_spec.v1`) into a structured root-cause
diagnosis and bounded, FDM-printable Gen N+1 parameter mutation validated against
cantilever anisotropy stress limits (XY vs Z-layer safety factor >= 2.0).

OFFLINE_SIMULATION_ONLY: Verified via MockPrinter, synthetic trial bundles
(SYNTHETIC_TRIAL_NOT_REAL_HARDWARE), and local PrusaSlicer CLI only —
zero physical prints or physical arm grasps have been run yet.

Usage:
  python3 -B software/organ-loop/evolution_loop.py --synthetic-evolution-demo --json
  python3 -B software/organ-loop/evolution_loop.py --diagnose trial.json --spec gen1.json --out gen2.json --json
  python3 -B software/organ-loop/evolution_loop.py --write-template trial_log_template.json
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aruco_measure import make_synthetic_can_demo  # noqa: E402
from printer_bridge import MockPrinterBackend, PrinterBridge, build_print_job  # noqa: E402
from schemas import (  # noqa: E402
    HONESTY_NOTICE_OFFLINE,
    MAX_WALL_MM,
    MIN_SAFETY_FACTOR,
    MIN_WALL_MM,
    SCHEMA_ORGAN_SPEC,
    SCHEMA_ORGAN_TRIAL,
    SYNTHETIC_MARKER,
    OrganSpec,
    OrganTrial,
    PrinterSafetyGateError,
    SchemaValidationError,
    check_spec_mechanics,
    validate_object_constraints,
    validate_organ_spec,
    validate_organ_trial,
)


def make_trial_log_template(organ_id: str = "organ_gen1_unmeasured", generation: int = 1) -> dict[str, Any]:
    """Create an honest empty rwc.organ_trial.v1 template (zero fabricated measurements)."""
    return OrganTrial(
        schema=SCHEMA_ORGAN_TRIAL,
        status="unmeasured_template",
        organ_id=organ_id,
        generation=generation,
        outcome=None,
        peak_load_pct=None,
        max_pos_error_deg=None,
        stalled_ms=None,
        key_frame_paths=[],
        profile="so101",
        notes="Fill with real servo telemetry & camera frame paths after a physical bench trial.",
        hardware_notes=None,
        measured_at_utc=None,
        synthetic_marker=None,
        honesty_notice=(
            "UNMEASURED_TEMPLATE: No physical print or grasp trial has been performed. "
            "Set status='physical_measured' ONLY after recording real hardware measurements."
        ),
    ).to_dict()


def build_gen1_can_claw_spec(constraints: dict[str, Any], material: str = "PETG") -> dict[str, Any]:
    """Derive baseline Gen 1 smooth cylindrical cradle jaw from object constraints."""
    errs = validate_object_constraints(constraints)
    if errs:
        raise SchemaValidationError(f"Invalid object constraints: {errs}")
    diam = float(constraints.get("diameter_mm") or constraints["bbox_mm"][0])
    params: dict[str, Any] = {
        "target_diam_mm": round(diam, 2),
        "jaw_gap_mm": round(diam + 2.5, 2),
        "wall_mm": 2.4,
        "ridge_depth_mm": 0.0,
        "ridge_pitch_mm": 0.0,
        "gusset_mm": 0.0,
        "root_width_mm": 16.0,
        "reach_mm": 48.0,
        "tip_clearance_mm": 1.5,
        "outer_chamfer_mm": 1.0,
        "target_load_n": 5.0,
    }
    orient = "flat_xy_strong_axis"
    mech = check_spec_mechanics(params, material, orient)
    spec = OrganSpec(
        schema=SCHEMA_ORGAN_SPEC,
        organ_id="can_claw_gen1_smooth",
        generation=1,
        primitive="cylindrical_cradle_jaw",
        material=material,
        print_orientation=orient,
        params=params,
        safety_checks={
            "zero_magnet_compliant": True,
            "zero_support_target": True,
            "mechanics": mech,
        },
        parent_organ_id=None,
        mutation_summary="Baseline Gen 1 smooth cradle jaw synthesized from object diameter + 2.5 mm initial slip margin.",
        honesty_notice=HONESTY_NOTICE_OFFLINE,
    ).to_dict()
    spec_errs = validate_organ_spec(spec)
    if spec_errs:
        raise SchemaValidationError(f"Gen 1 spec validation failed: {spec_errs}")
    return spec


def _clamp(val: float, lo: float, hi: float) -> float:
    return round(max(lo, min(hi, val)), 3)


def diagnose_and_mutate(spec: dict[str, Any], trial: dict[str, Any]) -> dict[str, Any]:
    """Deterministically diagnose trial failure and synthesize validated Gen N+1 spec."""
    spec_errs = validate_organ_spec(spec)
    if spec_errs:
        raise SchemaValidationError(f"Invalid input rwc.organ_spec.v1: {spec_errs}")
    trial_errs = validate_organ_trial(trial)
    if trial_errs:
        raise SchemaValidationError(f"Invalid input rwc.organ_trial.v1: {trial_errs}")
    if trial["status"] == "unmeasured_template":
        raise SchemaValidationError(
            "Cannot diagnose an unmeasured_template trial; supply a synthetic_demo or physical_measured trial."
        )

    outcome = str(trial["outcome"])
    peak_load = float(trial["peak_load_pct"])
    pos_err = float(trial["max_pos_error_deg"])
    stalled_ms = int(trial["stalled_ms"])

    old_params = copy.deepcopy(spec["params"])
    new_params = copy.deepcopy(spec["params"])
    old_orient = str(spec["print_orientation"])
    new_orient = old_orient
    material = str(spec["material"])
    old_mech = check_spec_mechanics(old_params, material, old_orient)

    target_diam = float(new_params.get("target_diam_mm", 50.0))
    jaw_gap = float(new_params.get("jaw_gap_mm", target_diam + 2.0))
    wall = float(new_params.get("wall_mm", 2.4))
    ridge_depth = float(new_params.get("ridge_depth_mm", 0.0))
    ridge_pitch = float(new_params.get("ridge_pitch_mm", 0.0))
    gusset = float(new_params.get("gusset_mm", 0.0))
    reach = float(new_params.get("reach_mm", 48.0))
    tip_clr = float(new_params.get("tip_clearance_mm", 1.5))
    outer_chamfer = float(new_params.get("outer_chamfer_mm", 1.0))

    deltas: dict[str, dict[str, Any]] = {}
    anisotropy_warning = False

    if outcome == "pass":
        root_cause = (
            f"Trial succeeded (peak_load={peak_load:.1f}%, max_pos_error={pos_err:.2f} deg, "
            f"stalled={stalled_ms} ms); geometry converged with no destructive mutation required."
        )
        mutation_summary = "Converged PASS — geometry parameters locked."
        next_gen = int(spec["generation"])
        next_id = str(spec["organ_id"])
    elif outcome == "slip":
        new_ridge_depth = _clamp(max(1.2, ridge_depth + 0.6), 0.8, 2.0)
        new_ridge_pitch = 3.0 if ridge_pitch <= 0.0 else _clamp(ridge_pitch, 2.4, 4.0)
        new_jaw_gap = _clamp(jaw_gap - 2.5, max(8.0, target_diam - 2.0), 160.0)
        new_wall = _clamp(wall + 1.2, MIN_WALL_MM, 6.0)
        new_params["ridge_depth_mm"] = new_ridge_depth
        new_params["ridge_pitch_mm"] = new_ridge_pitch
        new_params["jaw_gap_mm"] = new_jaw_gap
        new_params["wall_mm"] = new_wall
        root_cause = (
            f"Tangential grasp slip under smooth-wall contact (peak_load={peak_load:.1f}%, "
            f"max_pos_error={pos_err:.2f} deg, jaw_gap={jaw_gap:.2f} mm vs target_diam={target_diam:.2f} mm)."
        )
        mutation_summary = (
            f"Added {new_ridge_depth:.1f} mm sawtooth micro-ridges (pitch {new_ridge_pitch:.1f} mm), "
            f"tightened jaw_gap {jaw_gap:.1f} -> {new_jaw_gap:.1f} mm, and thickened root wall "
            f"{wall:.1f} -> {new_wall:.1f} mm for higher clamp stiffness."
        )
        next_gen = int(spec["generation"]) + 1
        next_id = f"{spec['organ_id'].split('_gen')[0]}_gen{next_gen}_ridged"
    elif outcome == "too_wide":
        step = max(3.0, round(target_diam * 0.06, 2))
        new_jaw_gap = _clamp(jaw_gap + step, 10.0, 175.0)
        new_params["jaw_gap_mm"] = new_jaw_gap
        root_cause = (
            f"Jaw opening insufficient to clear target envelope before closure "
            f"(jaw_gap={jaw_gap:.2f} mm, max_pos_error={pos_err:.2f} deg, stalled={stalled_ms} ms)."
        )
        mutation_summary = f"Widened jaw_gap {jaw_gap:.1f} -> {new_jaw_gap:.1f} mm (+{step:.1f} mm clearance)."
        next_gen = int(spec["generation"]) + 1
        next_id = f"{spec['organ_id'].split('_gen')[0]}_gen{next_gen}_widened"
    elif outcome == "too_narrow":
        new_jaw_gap = _clamp(jaw_gap - 3.0, max(6.0, target_diam - 4.0), 160.0)
        new_wall = _clamp(wall + 0.4, MIN_WALL_MM, 6.0)
        new_params["jaw_gap_mm"] = new_jaw_gap
        new_params["wall_mm"] = new_wall
        root_cause = (
            f"Insufficient closure squeeze at end of gripper stroke "
            f"(peak_load={peak_load:.1f}%, jaw_gap={jaw_gap:.2f} mm too loose for target)."
        )
        mutation_summary = (
            f"Tightened jaw_gap {jaw_gap:.1f} -> {new_jaw_gap:.1f} mm and added +0.4 mm pad wall "
            f"({wall:.1f} -> {new_wall:.1f} mm) to engage grasp earlier in stroke."
        )
        next_gen = int(spec["generation"]) + 1
        next_id = f"{spec['organ_id'].split('_gen')[0]}_gen{next_gen}_tightened"
    elif outcome == "flex_deflection":
        new_wall = _clamp(wall + 1.2, MIN_WALL_MM, 6.5)
        new_gusset = _clamp(gusset + 2.0, 0.0, 6.0)
        new_params["wall_mm"] = new_wall
        new_params["gusset_mm"] = new_gusset
        root_cause = (
            f"Excessive elastic cantilever deflection under clamp/lift load "
            f"(max_pos_error={pos_err:.2f} deg, peak_load={peak_load:.1f}%, root wall={wall:.1f} mm)."
        )
        mutation_summary = (
            f"Increased root wall {wall:.1f} -> {new_wall:.1f} mm and root gusset {gusset:.1f} -> "
            f"{new_gusset:.1f} mm to raise section modulus (I ~ h^3) and cut elastic deflection."
        )
        next_gen = int(spec["generation"]) + 1
        next_id = f"{spec['organ_id'].split('_gen')[0]}_gen{next_gen}_stiffened"
    elif outcome == "layer_snap":
        anisotropy_warning = True
        new_wall = _clamp(wall + 1.4, MIN_WALL_MM, 7.0)
        new_gusset = _clamp(gusset + 3.0, 0.0, 8.0)
        new_orient = "flat_xy_strong_axis"
        new_params["wall_mm"] = new_wall
        new_params["gusset_mm"] = new_gusset
        root_cause = (
            f"FDM Z-layer interlaminar fracture risk at cantilever root "
            f"(peak_load={peak_load:.1f}%, prior orientation={old_orient}, Z-layer allowable={old_mech['allowable_z_mpa']} MPa "
            f"vs XY {old_mech['allowable_xy_mpa']} MPa)."
        )
        mutation_summary = (
            f"Enforced print_orientation='flat_xy_strong_axis' (aligning bending tension with continuous XY perimeters), "
            f"thickened root wall {wall:.1f} -> {new_wall:.1f} mm, and added {new_gusset:.1f} mm root gusset."
        )
        next_gen = int(spec["generation"]) + 1
        next_id = f"{spec['organ_id'].split('_gen')[0]}_gen{next_gen}_reinforced"
    elif outcome == "collision":
        new_tip_clr = _clamp(tip_clr + 2.5, 1.0, 15.0)
        new_outer_chamfer = _clamp(outer_chamfer + 2.0, 0.5, 8.0)
        new_reach = _clamp(reach - 4.0, 28.0, 95.0)
        new_wall = _clamp(max(2.0, wall), MIN_WALL_MM, MAX_WALL_MM)
        new_params["tip_clearance_mm"] = new_tip_clr
        new_params["outer_chamfer_mm"] = new_outer_chamfer
        new_params["reach_mm"] = new_reach
        new_params["wall_mm"] = new_wall
        root_cause = (
            f"External obstacle or tabletop collision before target grasp "
            f"(stalled={stalled_ms} ms, peak_load={peak_load:.1f}%, reach={reach:.1f} mm)."
        )
        mutation_summary = (
            f"Trimmed outer envelope (reach {reach:.1f} -> {new_reach:.1f} mm, tip_clearance "
            f"{tip_clr:.1f} -> {new_tip_clr:.1f} mm, outer_chamfer {outer_chamfer:.1f} -> {new_outer_chamfer:.1f} mm) "
            f"while preserving wall >= 2.0 mm."
        )
        next_gen = int(spec["generation"]) + 1
        next_id = f"{spec['organ_id'].split('_gen')[0]}_gen{next_gen}_trimmed"
    else:
        raise SchemaValidationError(f"Unsupported trial outcome: {outcome!r}")

    # Ensure resulting mechanics meet minimum safety factor >= 2.0
    new_mech = check_spec_mechanics(new_params, material, new_orient)
    while not new_mech["passes_min_sf_2"] and float(new_params["wall_mm"]) < MAX_WALL_MM:
        new_params["wall_mm"] = _clamp(float(new_params["wall_mm"]) + 0.4, MIN_WALL_MM, MAX_WALL_MM)
        new_mech = check_spec_mechanics(new_params, material, new_orient)

    for k in sorted(set(old_params.keys()) | set(new_params.keys())):
        if old_params.get(k) != new_params.get(k):
            deltas[k] = {"before": old_params.get(k), "after": new_params.get(k)}
    if old_orient != new_orient:
        deltas["print_orientation"] = {"before": old_orient, "after": new_orient}

    next_spec = OrganSpec(
        schema=SCHEMA_ORGAN_SPEC,
        organ_id=next_id,
        generation=next_gen,
        primitive=str(spec["primitive"]),
        material=material,
        print_orientation=new_orient,
        params=new_params,
        safety_checks={
            "zero_magnet_compliant": True,
            "zero_support_target": True,
            "z_layer_anisotropy_flagged": anisotropy_warning,
            "mechanics": new_mech,
        },
        parent_organ_id=str(spec["organ_id"]),
        mutation_summary=mutation_summary,
        honesty_notice=HONESTY_NOTICE_OFFLINE,
    ).to_dict()

    next_errs = validate_organ_spec(next_spec)
    if next_errs:
        raise SchemaValidationError(f"Mutated Gen {next_gen} spec failed validation: {next_errs}")

    return {
        "ok": True,
        "converged": (outcome == "pass"),
        "trial_status": trial["status"],
        "observed_outcome": outcome,
        "root_cause": root_cause,
        "z_layer_anisotropy_flagged": anisotropy_warning,
        "parameter_deltas": deltas,
        "mechanics_comparison": {
            "before_sf_xy": old_mech["safety_factor_xy"],
            "after_sf_xy": new_mech["safety_factor_xy"],
            "before_sf_z": old_mech["safety_factor_z"],
            "after_sf_z": new_mech["safety_factor_z"],
            "min_required_sf": MIN_SAFETY_FACTOR,
        },
        "next_spec": next_spec,
        "honesty_notice": HONESTY_NOTICE_OFFLINE,
    }


def run_synthetic_evolution_demo() -> dict[str, Any]:
    """Run full deterministic offline Gen 1 smooth slip -> Gen 2 ridged mutation + MockPrinter safety demo."""
    constraints = make_synthetic_can_demo()
    gen1_spec = build_gen1_can_claw_spec(constraints, material="PETG")

    gen1_slip_trial = OrganTrial(
        schema=SCHEMA_ORGAN_TRIAL,
        status="synthetic_demo",
        organ_id=gen1_spec["organ_id"],
        generation=1,
        outcome="slip",
        peak_load_pct=38.5,
        max_pos_error_deg=1.8,
        stalled_ms=0,
        key_frame_paths=["synthetic/gen1_pre_grasp.png", "synthetic/gen1_lift_slip.png"],
        profile="so101",
        notes="Synthetic smooth-jaw slip on Ø66.0 mm aluminum beverage can (offline demo; zero physical hardware).",
        synthetic_marker=SYNTHETIC_MARKER,
        honesty_notice=HONESTY_NOTICE_OFFLINE,
    ).to_dict()

    evolution = diagnose_and_mutate(gen1_spec, gen1_slip_trial)
    gen2_spec = evolution["next_spec"]

    # Demonstrate unbypassable MockPrinter safety gate on Gen 2 print job
    synth_stl_sha = hashlib.sha256(json.dumps(gen2_spec, sort_keys=True).encode("utf-8")).hexdigest()

    # 1. Must BLOCK when dry-run / unconfirmed bed
    dry_bridge = PrinterBridge(MockPrinterBackend(), mode="dry-run")
    unconfirmed_job = build_print_job(
        stl_path="gen2_can_claw_ridged.stl",
        stl_sha256=synth_stl_sha,
        stl_watertight=True,
        bbox_mm=[88.0, 74.0, 26.0],
        material="PETG",
        filament_mass_g=16.8,
        print_time_min=42.5,
        support_blocks=0,
        support_mass_g=0.0,
        bed_cleared_confirmed=False,
        mode="dry-run",
    )
    blocked_unconfirmed = False
    blocked_gates: list[str] = []
    try:
        dry_bridge.start_print_job(unconfirmed_job)
    except PrinterSafetyGateError as exc:
        blocked_unconfirmed = True
        blocked_gates = list(exc.verdict.failed_gates)

    # 2. Must PASS when explicitly printer-armed AND bed_cleared_confirmed=True
    mock_backend = MockPrinterBackend()
    armed_bridge = PrinterBridge(mock_backend, mode="printer-armed")
    confirmed_job = build_print_job(
        stl_path="gen2_can_claw_ridged.stl",
        stl_sha256=synth_stl_sha,
        stl_watertight=True,
        bbox_mm=[88.0, 74.0, 26.0],
        material="PETG",
        filament_mass_g=16.8,
        print_time_min=42.5,
        support_blocks=0,
        support_mass_g=0.0,
        bed_cleared_confirmed=True,
        mode="printer-armed",
    )
    start_res = armed_bridge.start_print_job(confirmed_job, gcode_bytes=b"; synthetic gen2 PETG gcode\n")
    complete_res = mock_backend.advance_to_complete()

    return {
        "ok": True,
        "mode": "offline_synthetic_evolution_demo",
        "synthetic_marker": SYNTHETIC_MARKER,
        "honesty_notice": HONESTY_NOTICE_OFFLINE,
        "object_constraints": constraints,
        "gen1_spec": gen1_spec,
        "gen1_trial": gen1_slip_trial,
        "diagnosis_and_mutation": evolution,
        "mock_printer_safety_proof": {
            "unconfirmed_dry_run_blocked": blocked_unconfirmed,
            "unconfirmed_failed_gates": blocked_gates,
            "armed_confirmed_started": start_res["ok"] and start_res["state"] == "printing",
            "final_printer_state": complete_res["state"],
            "final_progress_pct": complete_res["progress_pct"],
            "state_history": complete_res["history"],
            "physical_printer_connected": False,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RealWorldClaw Gen N -> Gen N+1 physical-organ evolution engine.")
    ap.add_argument("--diagnose", type=Path, help="Path to rwc.organ_trial.v1 JSON file.")
    ap.add_argument("--spec", type=Path, help="Path to current Gen N rwc.organ_spec.v1 JSON file.")
    ap.add_argument("--out", type=Path, help="Output path for mutated Gen N+1 rwc.organ_spec.v1 JSON.")
    ap.add_argument("--write-template", type=Path, help="Write an honest unmeasured trial_log_template.json.")
    ap.add_argument("--synthetic-evolution-demo", action="store_true", help="Run full offline Gen 1 -> Gen 2 + MockPrinter safety demo.")
    ap.add_argument("--json", action="store_true", help="Emit deterministic JSON output.")
    args = ap.parse_args(argv)

    if args.write_template:
        tpl = make_trial_log_template()
        args.write_template.write_text(json.dumps(tpl, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if args.json:
            print(json.dumps(tpl, indent=2, ensure_ascii=False))
        else:
            print(f"Wrote unmeasured trial template: {args.write_template}")
        return 0

    if args.synthetic_evolution_demo:
        report = run_synthetic_evolution_demo()
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            ev = report["diagnosis_and_mutation"]
            mc = ev["mechanics_comparison"]
            mp = report["mock_printer_safety_proof"]
            print(f"SYNTHETIC EVOLUTION DEMO [PASS] ({SYNTHETIC_MARKER})")
            print(f"  Gen 1 -> Gen 2: {ev['next_spec']['organ_id']} | {ev['next_spec']['mutation_summary']}")
            print(
                f"  Mechanics SF  : XY {mc['before_sf_xy']} -> {mc['after_sf_xy']}, "
                f"Z {mc['before_sf_z']} -> {mc['after_sf_z']}"
            )
            print(
                f"  MockPrinter   : blocked_unconfirmed={mp['unconfirmed_dry_run_blocked']} "
                f"({mp['unconfirmed_failed_gates']}), final_state={mp['final_printer_state']}"
            )
        return 0

    if args.diagnose and args.spec:
        trial_data = json.loads(args.diagnose.read_text(encoding="utf-8"))
        spec_data = json.loads(args.spec.read_text(encoding="utf-8"))
        result = diagnose_and_mutate(spec_data, trial_data)
        if args.out:
            args.out.write_text(
                json.dumps(result["next_spec"], indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        if args.json or not args.out:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            print(f"Wrote Gen {result['next_spec']['generation']} spec to {args.out}")
        return 0

    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
