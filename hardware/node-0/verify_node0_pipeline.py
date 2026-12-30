#!/usr/bin/env python3
"""End-to-end 5-mode pipeline & physical truth pack verifier for RWC Node-0.

Exercises all 5 RWC Unified Execution API modes + CNC bracket CAD + unified RWAP v1 release bundler
against `hardware/node-0/node0_spec.json`:
  1) bambu_local       (LOCAL_EDGE)        — enclosure DFM + calibrated inner-hole shrinkage offset
  2) jlc_ecosystem     (ORDER_PACK)        — 2-layer PCB/SMT DFM + BOM/CPL CSV + SHA-256 manifest + checkout WO
  3) cnc_bracket       (CNC_CAD_DFM)       — 64x46x28mm 6061-T6 L-channel CNC bracket STL + DFM + SHA-256
  4) release_bundle    (RWAP_V1_BUNDLE)    — unified 5-artifact SHA-256 RWAP v1 catalog + mating stackup
  5) digikey_mouser    (DIRECT_API offline)— MOQ-1 BOM compliance validation
  6) consolidation_hub (CONSOLIDATION_HUB) — 4-lane China-to-Global hazmat split + H1 A4 ArUco QC WO
  7) human_wo          (HUMAN_WO)          — H0 bench assembly & bring-up WO with Challenge Nonce + Magic Link
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
FAB_DIR = REPO_ROOT / "software" / "fab-api"
SOUL_DIR = REPO_ROOT / "software" / "soul-runtime"
for _p in (HERE, FAB_DIR, SOUL_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import build_node0_release_bundle as node0_bundle  # noqa: E402
import compile_node0_bracket as node0_bracket  # noqa: E402
import compile_node0_enclosure as node0_cad  # noqa: E402
import compile_node0_pcb as node0_pcb  # noqa: E402
import rwc_fab as fab  # noqa: E402
import rwc_metrology as metrology  # noqa: E402


def _seed_ephemeral_runtime(root: pathlib.Path) -> None:
    (root / "IDENTITY.local.md").write_text(
        (SOUL_DIR / "IDENTITY.template.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (root / "GOALS.json").write_text(
        json.dumps(
            {"schema_version": "0.1", "updated_at": "2026-12-28T00:00:00Z", "north_star": "RWC Node-0", "goals": []},
            indent=2,
        ),
        encoding="utf-8",
    )
    (root / "WORLD_STATE.json").write_text(
        json.dumps(
            {
                "schema_version": "0.1",
                "instance_id": "node0-pipeline-verify",
                "updated_at": "2026-12-28T00:00:00Z",
                "hardware": {"primary_fabricator": {"model": "Bambu Lab P2S", "actuation_policy": "read_only"}},
                "budget": {
                    "account_bound": False,
                    "currency": "USD",
                    "single_tx_limit": "0.0000",
                    "daily_limit": "0.0000",
                    "daily_spent": "0.0000",
                    "last_spend_date": "2026-12-28",
                    "reserved_txs": {},
                    "committed_tx_ids": [],
                },
                "safety_limits": {
                    "max_nozzle_temp_c": 260.0,
                    "max_bed_temp_c": 100.0,
                    "telemetry_ttl_s": 300,
                    "require_human_for_physical_actuation": True,
                    "estop_active": False,
                },
                "watchdog": {"consecutive_failures": 0, "stagnant_steps": 0, "escalated": False, "used_review_hashes": []},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (root / "PROVEN_MEMORY.jsonl").write_text("", encoding="utf-8")
    (root / "WORK_ORDERS").mkdir(exist_ok=True)
    # Seed realistic calibrated PLA shrinkage profile (matches metrology loop)
    (root / "PRINTER_CALIBRATION.json").write_text(
        json.dumps(
            {
                "schema_version": "0.1",
                "profiles": {
                    "Bambu Lab P2S | PLA | 0.4mm": {
                        "printer_model": "Bambu Lab P2S",
                        "material": "PLA",
                        "nozzle_mm": 0.4,
                        "sample_count": 1,
                        "recommended_cad_offset_mm": {
                            "outer_xy_mm": 0.05,
                            "inner_hole_mm": 0.18,
                            "z_mm": 0.04,
                        },
                    }
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def run_node0_pipeline(out_dir: pathlib.Path | None = None) -> dict[str, Any]:
    spec = json.loads((HERE / "node0_spec.json").read_text(encoding="utf-8"))

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        return _execute_in_root(spec, out_dir)
    with tempfile.TemporaryDirectory(prefix="rwc-node0-") as td:
        return _execute_in_root(spec, pathlib.Path(td))


def _execute_in_root(spec: dict[str, Any], root: pathlib.Path) -> dict[str, Any]:
    if not (root / "WORLD_STATE.json").exists():
        _seed_ephemeral_runtime(root)

    # 1) LOCAL_EDGE: Bambu P2S enclosure DFM + calibrated CAD hole compensation
    enc = spec["enclosure"]
    bambu_q = fab.bambu_local_dfm_and_quote(enc, runtime_dir=root)
    assert bambu_q["dfm_passed"] is True, bambu_q
    assert bambu_q["calibration_applied"] is True, bambu_q
    comp = metrology.compute_compensated_dimension(
        root,
        printer_model=enc["printer_model"],
        material=enc["material"],
        nozzle_mm=0.4,
        axis="inner_hole_mm",
        nominal_mm=float(enc["critical_pilot_hole_nominal_mm"]),
    )
    assert comp["calibrated"] is True and abs(comp["compensated_cad_mm"] - 6.38) < 1e-6, comp

    # 1b) Compile real watertight binary STL + 3MF enclosure using live PRINTER_CALIBRATION.json
    cad_report = node0_cad.compile_node0_enclosure(
        root / "CAD_OUT",
        calibration_file=root / "PRINTER_CALIBRATION.json",
        printer_model=enc["printer_model"],
        material=enc["material"],
    )
    assert cad_report["ok"] is True and cad_report["mesh"]["watertight"] is True, cad_report
    assert cad_report["calibration"]["calibrated"] is True, cad_report
    assert cad_report["pilot_hole_aperture_mm"] == [6.38, 6.38], cad_report
    assert (root / "CAD_OUT" / "rwc_node0_enclosure.stl").is_file()
    assert (root / "CAD_OUT" / "rwc_node0_enclosure.3mf").is_file()

    # 2) ORDER_PACK: Compile real RS-274X Gerbers + Excellon Drill + KiCad PCB + JLC BOM/CPL + SHA-256 manifest
    pcb = spec["controller_pcb"]
    pcb_cam_dir = root / "PCB_CAM_OUT"
    pcb_report = node0_pcb.compile_node0_pcb(pcb_cam_dir, spec_path=HERE / "node0_spec.json")
    assert pcb_report["ok"] is True and pcb_report["dfm"]["passed"] is True, pcb_report
    assert pcb_report["dfm"]["courtyard_collisions"] == 0, pcb_report
    assert len(pcb_report["dfm"]["gerber_layers"]) == 8, pcb_report
    assert pcb_report["dfm"]["component_count"] >= 20, pcb_report

    # Verify deterministic reproducible Gerber ZIP hash
    pcb_cam_dir_2 = root / "PCB_CAM_OUT_VERIFY"
    pcb_report_2 = node0_pcb.compile_node0_pcb(pcb_cam_dir_2, spec_path=HERE / "node0_spec.json")
    assert pcb_report["artifacts"]["gerbers_jlc.zip"]["sha256"] == pcb_report_2["artifacts"]["gerbers_jlc.zip"]["sha256"]

    jlc_pack = fab.create_jlc_order_pack(
        pcb,
        root,
        order_id=pcb["order_id"],
        emit_checkout_wo=True,
        extra_files={
            "gerbers_jlc.zip": (pcb_cam_dir / "gerbers_jlc.zip").read_bytes(),
            "rwc_node0.kicad_pcb": (pcb_cam_dir / "rwc_node0.kicad_pcb").read_bytes(),
            "pcb_cam_report.json": (pcb_cam_dir / "pcb_cam_report.json").read_bytes(),
        },
    )
    assert jlc_pack["ok"] is True, jlc_pack
    pack_dir = root / "FAB_PACKS" / pcb["order_id"]
    assert (pack_dir / "gerbers_jlc.zip").is_file()
    assert (pack_dir / "rwc_node0.kicad_pcb").is_file()
    assert (pack_dir / "bom_jlc.csv").is_file()
    assert (pack_dir / "cpl_jlc.csv").is_file()
    assert (pack_dir / "dfm_report.json").is_file()
    assert (pack_dir / "manifest.json").is_file()
    assert jlc_pack["linked_work_order"] is not None

    # 2b) CNC Servo Bracket CAD Compiler: 64x46x28mm 6061-T6 L-channel STL + CNC DFM + deterministic SHA-256
    bracket_dir = root / "CNC_BRACKET_OUT"
    bracket_report = node0_bracket.compile_node0_bracket(bracket_dir)
    assert bracket_report["ok"] is True, bracket_report
    assert bracket_report["mesh"]["watertight"] is True, bracket_report
    assert bracket_report["mesh"]["non_manifold_directed_edges"] == 0, bracket_report
    assert bracket_report["mesh"]["bbox_mm"] == [64.0, 46.0, 28.0], bracket_report
    assert bracket_report["dfm"]["passed"] is True and bracket_report["dfm"]["issues"] == [], bracket_report
    assert bracket_report["dfm"]["min_wall_mm"] >= 2.0, bracket_report
    assert bracket_report["dfm"]["max_aspect_ratio"] <= 4.0, bracket_report
    assert bracket_report["dfm"]["stock_envelope_mm"] == [64.0, 46.0, 28.0], bracket_report
    assert bracket_report["dfm"]["material"] == "6061-T6", bracket_report
    assert bracket_report["dfm"]["sheet_metal_laser_eligible"] is False, bracket_report
    assert "12.7" in bracket_report["dfm"]["sheet_metal_laser_reason"], bracket_report
    bracket_stl = bracket_dir / "rwc_node0_cnc_bracket.stl"
    assert bracket_stl.is_file()
    assert bracket_stl.stat().st_size == 84 + 50 * bracket_report["mesh"]["triangle_count"]

    # Deterministic SHA-256 check + CLI `--out-dir <dir> --json` contract check
    bracket_cli_dir = root / "CNC_BRACKET_CLI_VERIFY"
    cli_proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(HERE / "compile_node0_bracket.py"),
            "--out-dir",
            str(bracket_cli_dir),
            "--json",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    bracket_cli_report = json.loads(cli_proc.stdout)
    assert (
        bracket_report["artifacts"]["stl"]["sha256"]
        == bracket_cli_report["artifacts"]["stl"]["sha256"]
    ), "CNC bracket STL SHA-256 must be deterministic across compilations"

    # Cross-check JLC CNC adapter compatibility and negative CNC DFM guard
    cnc_quote = fab.jlc_dfm_and_quote(
        {
            "process": "jlc_cnc",
            "dimensions_mm": bracket_report["dfm"]["stock_envelope_mm"],
            "min_wall_mm": bracket_report["dfm"]["min_wall_mm"],
            "min_internal_radius_mm": bracket_report["dfm"]["min_internal_radius_mm"],
            "material": bracket_report["dfm"]["material"],
            "quantity": 1,
        }
    )
    assert cnc_quote["dfm_passed"] is True, cnc_quote
    bad_dfm = node0_bracket.verify_bracket_dfm(
        node0_bracket.BracketParams(flange_thickness_mm=1.5, pocket_depth_mm=4.5)
    )
    assert bad_dfm["passed"] is False and len(bad_dfm["issues"]) >= 2, bad_dfm

    # 2c) Unified SHA-256 RWAP v1 Physical Release Bundler + Mechanical Mating Tolerance Stackup
    bundle_dir = root / "RELEASE_BUNDLE"
    bundle_manifest = node0_bundle.build_node0_release_bundle(
        bundle_dir,
        calibration_file=root / "PRINTER_CALIBRATION.json",
        spec_path=HERE / "node0_spec.json",
        generated_at="2026-12-30T00:00:00Z",
    )
    manifest_file = bundle_dir / "rwc_node0_release_manifest.json"
    assert manifest_file.is_file()
    manifest_disk = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert manifest_disk["ok"] is True, manifest_disk
    assert manifest_disk["schema"] == "rwap.catalog.v1", manifest_disk
    assert "artifact_id" not in manifest_disk, "RWAP catalog root must not carry artifact_id"
    assert manifest_disk["verification_state"] == "DESIGN_CAD", manifest_disk
    assert manifest_disk["tolerance_stackup"]["passed"] is True, manifest_disk["tolerance_stackup"]
    assert manifest_disk["tolerance_stackup"]["pcb_to_enclosure"]["passed"] is True
    assert manifest_disk["tolerance_stackup"]["pcb_to_enclosure"]["enclosure_wall_mm"] >= 1.2
    assert manifest_disk["tolerance_stackup"]["pcb_to_enclosure"]["min_clearance_per_side_mm"] >= 1.2
    assert manifest_disk["tolerance_stackup"]["enclosure_to_cnc_bracket"]["passed"] is True
    assert manifest_disk["tolerance_stackup"]["pilot_coaxiality"]["passed"] is True

    expected_bundle_files = {
        "gerbers_jlc.zip",
        "bom_jlc.csv",
        "cpl_jlc.csv",
        "rwc_node0_enclosure.stl",
        "rwc_node0_cnc_bracket.stl",
    }
    artifacts_by_file = {a["filename"]: a for a in manifest_disk["artifacts"]}
    assert set(artifacts_by_file.keys()) == expected_bundle_files, artifacts_by_file.keys()
    for fname, art in artifacts_by_file.items():
        assert art["schema"] == "rwap.physical_artifact.v1", art
        assert art["representation_class"] == "physical_truth", art
        assert art["is_non_physical_metaphor"] is False, art
        assert art["verification_state"] == "DESIGN_CAD", art
        assert art["truth_layer"] in ("stl_3d_cad", "gerber_2d_cam"), art
        assert "artifacts" not in art, art
        assert len(art["bounds_mm"]) == 3 and all(v > 0 for v in art["bounds_mm"]), art
        assert "source" in art["provenance"] and "generator" in art["provenance"], art
        fpath = bundle_dir / fname
        assert fpath.is_file(), f"Missing bundle artifact: {fname}"
        raw_bytes = fpath.read_bytes()
        assert len(raw_bytes) == art["bytes"], (fname, len(raw_bytes), art["bytes"])
        assert hashlib.sha256(raw_bytes).hexdigest() == art["sha256"], fname

    # Deterministic bundle reproducibility check across a second build + CLI check
    bundle_verify_dir = root / "RELEASE_BUNDLE_VERIFY"
    bundle_cli_proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(HERE / "build_node0_release_bundle.py"),
            "--out-dir",
            str(bundle_verify_dir),
            "--calibration-file",
            str(root / "PRINTER_CALIBRATION.json"),
            "--spec",
            str(HERE / "node0_spec.json"),
            "--generated-at",
            "2026-12-30T00:00:00Z",
            "--json",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    bundle_manifest_2 = json.loads(bundle_cli_proc.stdout)
    assert bundle_manifest["bundle_sha256"] == bundle_manifest_2["bundle_sha256"]
    assert {a["filename"]: a["sha256"] for a in bundle_manifest["artifacts"]} == {
        a["filename"]: a["sha256"] for a in bundle_manifest_2["artifacts"]
    }

    # Negative mating tolerance stackup guard (oversized PCB must fail clearance check)
    bad_stackup = node0_bundle.verify_mating_tolerance_stackup(
        pcb_dims_mm=(60.0, 42.0, 1.6),
        enclosure_nominal_mm=(64.0, 46.0, 28.0),
        enclosure_compiled_mm=(64.0, 46.0, 28.0),
        enclosure_pilot_aperture_mm=(6.2, 6.2),
        bracket_envelope_mm=(64.0, 46.0, 28.0),
        bracket_pilot_center_xy_mm=(32.0, 23.0),
        bracket_pilot_aperture_mm=(7.0, 7.0),
    )
    assert bad_stackup["passed"] is False and len(bad_stackup["issues"]) >= 2, bad_stackup

    # 3) DIRECT_API (offline BOM audit): DigiKey / Mouser MOQ-1 electronic parts
    parts_check = fab.lookup_parts_digikey_mouser(spec["moq1_electronic_parts"], offline=True)
    assert parts_check["ok"] is True and len(parts_check["parts_validated"]) == 3, parts_check

    # 4) CONSOLIDATION_HUB: China-to-Global hazmat lane split + H1 A4 ArUco QC WO
    cons = fab.plan_consolidation_hub(spec["consolidation_batch"], runtime_dir=root, emit_hub_qc_wo=True)
    assert cons["ok"] is True, cons
    lanes = sorted(p["shipping_channel"] for p in cons["parcel_splits"])
    assert lanes == [
        "general_air",
        "special_battery_air",
        "special_magnet_air",
        "special_rf_compliance_air",
    ], lanes
    assert float(cons["cost_summary_usd"]["estimated_savings"]) > 0.0, cons
    assert cons["hub_qc_work_order"] is not None

    # 5) HUMAN_WO: Bench assembly & bring-up WO with Challenge Nonce + Magic Link
    asm_wo = fab.dispatch_human_work_order(
        {
            "work_order_id": "WO-NODE0-ASM-001",
            "title": "RWC Node-0 Enclosure Fit & 12V Bench Bring-Up",
            "executor_tier": "H0_owner",
            "instructions": (
                "Seat Node-0 PCB and STS3215 bus servo into printed enclosure, verify 12V USB-C PD rail "
                "with multimeter before connecting servo, record caliper dimensions and submit nonce photos."
            ),
            "required_capabilities": ["tool.caliper_0.01mm", "tool.multimeter", "camera.macro_photo"],
            "required_evidence": ["caliper_display_with_nonce", "multimeter_12v_with_nonce"],
            "voltage_v": float(spec["operating_voltage_v"]),
            "pre_registered_acceptance_criteria": spec["assembly_acceptance_criteria"],
            "skip_webhook": True,
        },
        root,
    )
    assert asm_wo["ok"] is True and asm_wo["challenge_nonce"].startswith("WO-NODE0-ASM-001/"), asm_wo
    magic_token = asm_wo["magic_url"].split("token=")[1]
    token_check = fab.verify_work_order_magic_token(root, "WO-NODE0-ASM-001", magic_token)
    assert token_check["valid"] is True, token_check

    return {
        "ok": True,
        "node_id": spec["node_id"],
        "version": spec["version"],
        "modes_verified": [
            "LOCAL_EDGE",
            "ORDER_PACK",
            "DIRECT_API",
            "CONSOLIDATION_HUB",
            "HUMAN_WO",
        ],
        "bambu_local": {
            "dfm_passed": bambu_q["dfm_passed"],
            "estimated_cost_usd": bambu_q["estimated_cost_usd"],
            "compensated_pilot_hole_mm": comp["compensated_cad_mm"],
            "watertight_mesh_triangles": cad_report["mesh"]["triangle_count"],
            "stl_bytes": cad_report["artifacts"]["stl"]["bytes"],
            "3mf_bytes": cad_report["artifacts"]["3mf"]["bytes"],
        },
        "jlc_order_pack": {
            "order_id": jlc_pack["order_id"],
            "estimated_total_usd": jlc_pack["manifest"]["estimated_total_usd"],
            "artifacts": len(jlc_pack["manifest"]["artifacts"]),
            "gerber_layers": len(pcb_report["dfm"]["gerber_layers"]),
            "pcb_components": pcb_report["dfm"]["component_count"],
            "gerber_zip_sha256": pcb_report["artifacts"]["gerbers_jlc.zip"]["sha256"],
            "engineering_status": pcb_report["engineering_status"],
        },
        "cnc_bracket": {
            "material": bracket_report["dfm"]["material"],
            "stock_envelope_mm": bracket_report["dfm"]["stock_envelope_mm"],
            "dfm_passed": bracket_report["dfm"]["passed"],
            "min_wall_mm": bracket_report["dfm"]["min_wall_mm"],
            "max_aspect_ratio": bracket_report["dfm"]["max_aspect_ratio"],
            "sheet_metal_laser_eligible": bracket_report["dfm"]["sheet_metal_laser_eligible"],
            "watertight_mesh_triangles": bracket_report["mesh"]["triangle_count"],
            "estimated_mass_g": bracket_report["mesh"]["estimated_mass_g"],
            "stl_sha256": bracket_report["artifacts"]["stl"]["sha256"],
        },
        "release_bundle": {
            "schema": manifest_disk["schema"],
            "verification_state": manifest_disk["verification_state"],
            "artifact_count": manifest_disk["artifact_count"],
            "tolerance_stackup_passed": manifest_disk["tolerance_stackup"]["passed"],
            "bundle_sha256": manifest_disk["bundle_sha256"],
        },
        "digikey_mouser_parts_validated": len(parts_check["parts_validated"]),
        "consolidation_hub": {
            "hub_provider": cons["hub_provider"],
            "hazmat_lanes": lanes,
            "estimated_savings_usd": cons["cost_summary_usd"]["estimated_savings"],
        },
        "human_assembly_wo": {
            "work_order_id": asm_wo["work_order_id"],
            "challenge_nonce": asm_wo["challenge_nonce"],
            "magic_token_valid": token_check["valid"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify RWC Node-0 5-mode physical execution pipeline.")
    parser.add_argument("--out-dir", type=pathlib.Path, default=None, help="Optional directory to persist generated packs")
    args = parser.parse_args(argv)
    report = run_node0_pipeline(out_dir=args.out_dir)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
