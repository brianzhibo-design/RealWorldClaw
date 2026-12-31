#!/usr/bin/env python3
"""End-to-end verification pipeline for RWC Filament-0 desktop filament maker.

Verifies:
  1. `filament0_spec.json` engineering schema, open-source benchmark citations
     (`PETamentor2`, `TheRecreator3D`, `PET-to-Filament`), BOM completeness/budget,
     and `<= 48V` DC zero-mains-heating safety envelope.
  2. Parametric binary STL compilation of all 4 printable parts (`compile_filament0_parts.py`)
     with strict 2-manifold watertight verification, exact millimeter `bounds_mm`,
     deterministic SHA-256 across independent builds, and `rwap.catalog.v1` manifest.
  3. Closed-loop 1.75 mm diameter traction PI simulation (`closed_loop_controller.py`) with
     1.55 mm brass die-swell modeling, dynamic bottle-wall ribbon width calculation, and
     `+8%` / `-8%` PET ribbon-width step disturbances asserting steady-state error `< 0.03 mm`
     (well inside `1.75 +/- 0.05 mm`).
  4. Thermal 245 C PET warmup & fail-closed latched safety interlocks across open thermistor
     (`< 5C`), dual-thermistor drift (`> 12C`), over-temperature (`> 265C`), and runaway
     timeout (`> 15s`), plus `> 48V` supply voltage rejection and `firmware_control_profile.json`.
  5. 2-layer 62x42 mm 24V Controller PCB CAM compiler (`compile_filament0_pcb.py`) asserting
     exact 62.0 x 42.0 mm RS-274X Gerber bounds, 0 same-layer trace crossings, 0 courtyard
     collisions, 100% Top-only JLCPCB Economic PCBA eligibility, RWAP v1 manifest integrity,
     and 2-run bit-identical SHA-256 determinism.
  6. Static safety audit of RP2040/ESP32-S3 Arduino firmware (`firmware/filament0_controller.ino`)
     verifying `HARD_CUTOFF_TEMP_C <= 265.0`, `DUAL_THERMISTOR_MAX_DELTA_C <= 12.0`,
     `RUNAWAY_WINDOW_MS <= 15000`, Steinhart-Hart dual-NTC sensing, 1.55->1.75 mm traction PI,
     2 Hz RWUP v1 telemetry, safe serial commands, and latched E-STOP setting heater PWM = 0
     and cooling fan = max.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import pathlib
import re
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import closed_loop_controller as ctrl  # noqa: E402
import compile_filament0_parts as cad  # noqa: E402
import compile_filament0_pcb as pcb  # noqa: E402

LCSC_PART_RE = re.compile(r"^C[0-9]{4,9}$")


def verify_spec_and_bom(spec_path: pathlib.Path) -> dict[str, Any]:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    assert spec["device_id"] == "RWC-FILAMENT-0", spec["device_id"]
    assert spec["modes"] == ["pet_bottle_pulltruder", "pla_regrind_auger_upgrade"], spec["modes"]
    assert abs(float(spec["target_filament_diameter_mm"]) - 1.75) < 1e-9
    assert abs(float(spec["tolerance_mm"]) - 0.05) < 1e-9
    assert spec["acceptable_diameter_range_mm"] == [1.7, 1.8]

    # Verify real open-source benchmark citations
    refs = {r["name"] for r in spec.get("reference_projects", [])}
    assert {
        "PETamentor2",
        "joshuartaylor/TheRecreator3D",
        "OrgovanGeza/PET-to-Filament",
    }.issubset(refs), refs

    # Strict <= 48V DC safety gate (zero mains AC heating)
    supply_v = float(spec["power_supply_v"])
    assert 0.0 < supply_v <= 48.0, f"power_supply_v={supply_v} violates <=48V DC rule"
    assert supply_v == 24.0, f"expected 24V nominal DC bus, got {supply_v}"
    assert spec["safety_policy"]["max_allowed_voltage_v"] <= 48
    assert spec["safety_policy"]["mains_ac_heating_forbidden"] is True

    # Real PET vs PLA thermal envelope verification
    therm = spec["thermal_envelope"]
    assert float(therm["pet_pull_temp_c"]) == 245.0
    assert float(therm["pla_extrude_temp_c"]) == 185.0
    assert float(therm["hard_cutoff_temp_c"]) == 265.0
    assert float(therm["dual_thermistor_max_delta_c"]) == 12.0
    assert float(therm["thermal_runaway_window_s"]) == 15.0
    assert float(therm["min_valid_sensor_temp_c"]) == 5.0
    assert float(therm["post_nozzle_cooling_fan_v"]) == 24.0
    assert int(therm["redundant_thermistor_count"]) >= 2

    # Proven PET pulltrusion die-swell + ~7 RPM mechanics verification
    mech = spec["pulltrusion_mechanics"]
    assert 1.50 <= float(mech["brass_die_orifice_mm"]) <= 1.60
    assert abs(float(mech["traction_motor_nominal_rpm"]) - 7.0) < 1e-6

    # Diameter sensor spec verification
    dsens = spec["diameter_sensor"]
    assert abs(float(dsens["resolution_mm"]) - 0.01) < 1e-9
    assert len(dsens["measurement_axes"]) == 2

    # BOM completeness, per-item voltage gate, and budget audit
    bom = spec["bom"]
    assert isinstance(bom, list) and len(bom) >= 12, f"BOM too short: {len(bom)}"
    base_total = 0.0
    auger_total = 0.0
    for item in bom:
        assert item["mains_ac_heating"] is False, f"Mains AC heating forbidden: {item}"
        item_v = float(item["voltage_v"])
        assert 0.0 <= item_v <= 48.0, f"BOM item exceeds 48V DC: {item}"
        line_cost = float(item["quantity"]) * float(item["unit_cost_usd"])
        assert line_cost > 0.0, f"Invalid line cost: {item}"
        if item["module"] == "pet_bottle_pulltruder":
            base_total += line_cost
        elif item["module"] == "pla_regrind_auger_upgrade":
            auger_total += line_cost
        else:
            raise AssertionError(f"Unknown BOM module: {item['module']}")

    base_total = round(base_total, 2)
    auger_total = round(auger_total, 2)
    assert 85.0 <= base_total <= 95.0, f"Base PET pulltruder BOM ${base_total} outside $85-$95 target"
    assert 85.0 <= auger_total <= 105.0, f"Auger upgrade BOM ${auger_total} outside ~$95 target"
    assert abs(float(spec["bom_summary_usd"]["base_pet_pulltruder_usd"]) - base_total) < 1e-6
    assert abs(float(spec["bom_summary_usd"]["pla_regrind_auger_upgrade_usd"]) - auger_total) < 1e-6
    assert abs(float(spec["bom_summary_usd"]["combined_system_usd"]) - round(base_total + auger_total, 2)) < 1e-6

    # Printable parts catalog check
    parts = spec["printable_parts"]
    assert len(parts) == 4, f"Expected 4 printable parts, got {len(parts)}"
    expected_files = {
        "filament0_bottle_cutter_jig.stl": [78.0, 52.0, 36.0],
        "filament0_nozzle_block_mount.stl": [58.0, 44.0, 24.0],
        "filament0_diameter_sensor_housing.stl": [54.0, 38.0, 22.0],
        "filament0_spool_winder_hub.stl": [68.0, 68.0, 26.0],
    }
    seen_files = {p["filename"]: [float(v) for v in p["nominal_bounds_mm"]] for p in parts}
    assert seen_files == expected_files, f"Printable part list mismatch: {seen_files}"

    return {
        "ok": True,
        "power_supply_v": supply_v,
        "reference_projects_cited": sorted(refs),
        "bom_items": len(bom),
        "base_pet_pulltruder_usd": base_total,
        "pla_regrind_auger_upgrade_usd": auger_total,
        "combined_system_usd": round(base_total + auger_total, 2),
        "printable_parts_count": len(parts),
    }


def verify_cad_compilation(spec_path: pathlib.Path, work_root: pathlib.Path) -> dict[str, Any]:
    run_a_dir = work_root / "cad_run_a"
    run_b_dir = work_root / "cad_run_b"

    manifest_a = cad.compile_filament0_parts(run_a_dir, spec_path=spec_path)
    manifest_b = cad.compile_filament0_parts(run_b_dir, spec_path=spec_path)

    # Verify manifest schema & truth layer metadata
    assert manifest_a["schema"] == "rwap.catalog.v1", manifest_a["schema"]
    assert manifest_a["truth_layer"] == "stl_3d_cad", manifest_a["truth_layer"]
    assert manifest_a["verification_state"] == "DESIGN_CAD", manifest_a["verification_state"]
    assert manifest_a["part_count"] == 4 and len(manifest_a["parts"]) == 4

    # Verify bit-identical manifest across independent builds
    man_a_bytes = (run_a_dir / "filament0_artifacts_manifest.json").read_bytes()
    man_b_bytes = (run_b_dir / "filament0_artifacts_manifest.json").read_bytes()
    assert man_a_bytes == man_b_bytes, "Non-deterministic filament0_artifacts_manifest.json"
    manifest_sha = hashlib.sha256(man_a_bytes).hexdigest()

    parts_summary: list[dict[str, Any]] = []
    for part_a, part_b in zip(manifest_a["parts"], manifest_b["parts"], strict=True):
        assert part_a["filename"] == part_b["filename"]
        assert part_a["sha256"] == part_b["sha256"], f"Non-deterministic STL hash for {part_a['filename']}"
        assert part_a["watertight"] is True, part_a
        assert part_a["non_manifold_directed_edges"] == 0, part_a
        assert part_a["truth_layer"] == "stl_3d_cad"
        assert part_a["verification_state"] == "DESIGN_CAD"
        assert part_a["volume_cm3"] > 0.0

        # Exact millimeter bounds check against spec nominal dimensions
        for actual, expected in zip(part_a["bounds_mm"], part_a["nominal_bounds_mm"], strict=True):
            assert abs(float(actual) - float(expected)) < 1e-4, (
                f"Bounds mismatch for {part_a['filename']}: {part_a['bounds_mm']} vs {part_a['nominal_bounds_mm']}"
            )

        # Binary STL header & triangle-count integrity check
        stl_path = run_a_dir / part_a["filename"]
        raw = stl_path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == part_a["sha256"]
        tri_count_hdr = struct.unpack("<I", raw[80:84])[0]
        assert tri_count_hdr == part_a["triangle_count"] and tri_count_hdr > 0
        assert len(raw) == 84 + 50 * tri_count_hdr

        parts_summary.append(
            {
                "filename": part_a["filename"],
                "bounds_mm": part_a["bounds_mm"],
                "triangle_count": part_a["triangle_count"],
                "watertight": part_a["watertight"],
                "volume_cm3": part_a["volume_cm3"],
                "sha256": part_a["sha256"],
            }
        )

    return {
        "ok": True,
        "manifest_schema": manifest_a["schema"],
        "truth_layer": manifest_a["truth_layer"],
        "verification_state": manifest_a["verification_state"],
        "manifest_sha256": manifest_sha,
        "deterministic_rebuilds_verified": True,
        "parts": parts_summary,
    }


def verify_pcb_compilation(spec_path: pathlib.Path, work_root: pathlib.Path) -> dict[str, Any]:
    """Verify deterministic 2-layer 62x42 mm 24V Controller PCB CAM pack & RWAP v1 manifest."""
    run_a_dir = work_root / "pcb_run_a"
    run_b_dir = work_root / "pcb_run_b"

    manifest_a = pcb.compile_filament0_pcb(run_a_dir, spec_path=spec_path)
    manifest_b = pcb.compile_filament0_pcb(run_b_dir, spec_path=spec_path)

    # 1) Manifest top-level RWAP v1 & DFM contract assertions
    assert manifest_a == manifest_b, "Non-deterministic PCB manifest dict"
    assert manifest_a["ok"] is True
    assert manifest_a["schema"] == "rwap.catalog.v1", manifest_a["schema"]
    assert "artifact_id" not in manifest_a, "RWAP catalog root must not carry artifact_id"
    assert manifest_a["truth_layer"] == "gerber_2d_cam", manifest_a["truth_layer"]
    assert manifest_a["verification_state"] == "DESIGN_CAD", manifest_a["verification_state"]
    assert manifest_a["engineering_status"] == "BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED"
    assert manifest_a["jlc_economic_pcba_eligible"] is True
    assert float(manifest_a["max_voltage_v"]) == 24.0
    assert 0.0 < float(manifest_a["max_voltage_v"]) <= 48.0
    assert manifest_a["same_layer_trace_crossings"] == 0
    assert manifest_a["courtyard_collisions"] == 0
    assert manifest_a["board_mm"]["width"] == 62.0
    assert manifest_a["board_mm"]["height"] == 42.0
    assert manifest_a["board_mm"]["layers"] == 2
    assert manifest_a["dfm"]["passed"] is True
    assert manifest_a["dfm"]["assembly_sides"] == ["Top"]

    # 2) Verify 2-run bit-identical SHA-256 across all generated CAM/preview/manifest files
    expected_outputs = [
        "gerbers_jlc.zip",
        "bom_jlc.csv",
        "cpl_jlc.csv",
        "filament0_pcb_top.svg",
        "filament0_pcb_bottom.svg",
        "rwc_filament0.kicad_pcb",
        "filament0_pcb_manifest.json",
    ]
    hashes: dict[str, str] = {}
    for fname in expected_outputs:
        raw_a = (run_a_dir / fname).read_bytes()
        raw_b = (run_b_dir / fname).read_bytes()
        assert raw_a == raw_b, f"Non-deterministic output across 2 runs: {fname}"
        hashes[fname] = hashlib.sha256(raw_a).hexdigest()

    # 3) Independently verify gerbers_jlc.zip layers, RS-274X syntax & exact 62x42 mm bounds
    expected_cam_layers = {
        "rwc_filament0-F_Cu.gtl",
        "rwc_filament0-B_Cu.gbl",
        "rwc_filament0-F_Mask.gts",
        "rwc_filament0-B_Mask.gbs",
        "rwc_filament0-F_SilkS.gto",
        "rwc_filament0-B_SilkS.gbo",
        "rwc_filament0-Edge_Cuts.gm1",
        "rwc_filament0.drl",
    }
    with zipfile.ZipFile(run_a_dir / "gerbers_jlc.zip", "r") as zf:
        names = set(zf.namelist())
        assert names == expected_cam_layers, f"Unexpected Gerber ZIP contents: {names}"
        for layer_name in sorted(names):
            text = zf.read(layer_name).decode("utf-8")
            if layer_name.endswith(".drl"):
                assert text.startswith("M48") and "METRIC,TZ" in text and text.strip().endswith("M30")
            else:
                assert "%FSLAX46Y46*%" in text and "%MOMM*%" in text and text.strip().endswith("M02*")
        edge_text = zf.read("rwc_filament0-Edge_Cuts.gm1").decode("utf-8")
        min_x, max_x, min_y, max_y = pcb.parse_gerber_bounds_mm(edge_text)
        gerber_w = round(max_x - min_x, 4)
        gerber_h = round(max_y - min_y, 4)
        assert abs(gerber_w - 62.0) < 1e-4 and abs(gerber_h - 42.0) < 1e-4, (gerber_w, gerber_h)

    # 4) Independently verify BOM <-> CPL parity, 100% Top-only Economic PCBA & real LCSC parts
    bom_rows = list(csv.DictReader(io.StringIO((run_a_dir / "bom_jlc.csv").read_text(encoding="utf-8"))))
    cpl_rows = list(csv.DictReader(io.StringIO((run_a_dir / "cpl_jlc.csv").read_text(encoding="utf-8"))))
    assert len(bom_rows) == len(cpl_rows) and len(bom_rows) >= 30
    bom_des = {row["Designator"]: row for row in bom_rows}
    cpl_des = {row["Designator"]: row for row in cpl_rows}
    assert set(bom_des.keys()) == set(cpl_des.keys()), "BOM/CPL designator mismatch"
    for des, row in bom_des.items():
        assert LCSC_PART_RE.match(row["LCSC Part #"]), f"Invalid LCSC part on {des}: {row}"
    cpl_layers = {row["Layer"] for row in cpl_rows}
    assert cpl_layers == {"Top"}, f"Expected 100% Top-only PCBA, found {cpl_layers}"

    # Verify required 24V Filament-0 controller subsystems exist on BOM
    for required_des in ("U1", "U2", "U3", "Q1", "Q2", "J2", "J3", "J4", "J5", "J6", "J7", "J8", "J9", "SW1", "R5", "R6"):
        assert required_des in bom_des, f"Missing required controller BOM designator {required_des}"
    assert "4.7k" in bom_des["R5"]["Comment"] and "4.7k" in bom_des["R6"]["Comment"]

    # 5) Verify 2D SVG previews parse cleanly as XML
    for svg_name in ("filament0_pcb_top.svg", "filament0_pcb_bottom.svg"):
        svg_text = (run_a_dir / svg_name).read_text(encoding="utf-8")
        root = ET.fromstring(svg_text)
        assert root.tag.endswith("svg"), root.tag
        assert "62x42mm" in svg_text

    # 6) Verify RWAP v1 artifacts[] digests and truth-layer invariants
    artifacts = manifest_a["artifacts"]
    assert len(artifacts) == 6
    for art in artifacts:
        assert art["schema"] == "rwap.physical_artifact.v1", art
        assert art["representation_class"] == "physical_truth", art
        assert art["is_non_physical_metaphor"] is False, art
        assert art["truth_layer"] == "gerber_2d_cam", art
        assert art["verification_state"] == "DESIGN_CAD", art
        assert art["bounds_mm"] == [62.0, 42.0, 1.6], art
        assert "source" in art["provenance"] and "generator" in art["provenance"], art
        fname = art["filename"]
        assert art["sha256"] == hashes[fname], f"Manifest digest mismatch for {fname}"

    # 7) Negative safety check: >48V spec must be rejected by PCB compiler
    bad_spec_path = work_root / "bad_overvoltage_spec.json"
    bad_spec = json.loads(spec_path.read_text(encoding="utf-8"))
    bad_spec["power_supply_v"] = 120.0
    bad_spec_path.write_text(json.dumps(bad_spec), encoding="utf-8")
    overvoltage_rejected = False
    try:
        pcb.compile_filament0_pcb(work_root / "pcb_bad_v", spec_path=bad_spec_path)
    except ValueError:
        overvoltage_rejected = True
    assert overvoltage_rejected, "compile_filament0_pcb failed to reject >48V supply spec!"

    return {
        "ok": True,
        "board_mm": [gerber_w, gerber_h],
        "gerber_layer_count": len(expected_cam_layers),
        "component_count": len(bom_rows),
        "jlc_economic_pcba_eligible": True,
        "same_layer_trace_crossings": 0,
        "courtyard_collisions": 0,
        "max_voltage_v": 24.0,
        "over_48v_rejected": overvoltage_rejected,
        "deterministic_rebuilds_verified": True,
        "gerbers_jlc_zip_sha256": hashes["gerbers_jlc.zip"],
        "manifest_sha256": hashes["filament0_pcb_manifest.json"],
    }


def _extract_cpp_const_float(source: str, name: str) -> float:
    m = re.search(rf"\b{re.escape(name)}\s*=\s*([0-9]+(?:\.[0-9]+)?)[fFuUlL]*\s*;", source)
    assert m is not None, f"Firmware missing constant {name}"
    return float(m.group(1))


def _extract_cpp_function_body(source: str, func_name: str) -> str:
    m = re.search(rf"\b{re.escape(func_name)}\s*\([^)]*\)\s*\{{", source)
    assert m is not None, f"Firmware missing function {func_name}"
    start = m.end()
    depth = 1
    idx = start
    while idx < len(source) and depth > 0:
        if source[idx] == "{":
            depth += 1
        elif source[idx] == "}":
            depth -= 1
        idx += 1
    assert depth == 0, f"Unbalanced braces in firmware function {func_name}"
    return source[start : idx - 1]


def verify_firmware_safety_audit(fw_path: pathlib.Path) -> dict[str, Any]:
    """Static safety & control-architecture audit of `firmware/filament0_controller.ino`."""
    assert fw_path.is_file(), f"Missing firmware source: {fw_path}"
    src = fw_path.read_text(encoding="utf-8")

    # 1) Critical safety thresholds & operating setpoints
    max_supply_v = _extract_cpp_const_float(src, "MAX_SUPPLY_VOLTAGE_V")
    hard_cutoff_c = _extract_cpp_const_float(src, "HARD_CUTOFF_TEMP_C")
    min_valid_c = _extract_cpp_const_float(src, "MIN_VALID_TEMP_C")
    dual_delta_c = _extract_cpp_const_float(src, "DUAL_THERMISTOR_MAX_DELTA_C")
    runaway_ms = _extract_cpp_const_float(src, "RUNAWAY_WINDOW_MS")
    reset_max_c = _extract_cpp_const_float(src, "RESET_ESTOP_MAX_TEMP_C")
    pet_setpoint_c = _extract_cpp_const_float(src, "SETPOINT_PET_C")
    pla_setpoint_c = _extract_cpp_const_float(src, "SETPOINT_PLA_C")
    die_orifice_mm = _extract_cpp_const_float(src, "DIE_ORIFICE_MM")
    target_dia_mm = _extract_cpp_const_float(src, "TARGET_DIAMETER_MM")
    dia_tol_mm = _extract_cpp_const_float(src, "DIAMETER_TOLERANCE_MM")
    telemetry_ms = _extract_cpp_const_float(src, "TELEMETRY_PERIOD_MS")

    assert 0.0 < max_supply_v <= 48.0, f"MAX_SUPPLY_VOLTAGE_V={max_supply_v} violates <=48V DC"
    assert hard_cutoff_c <= 265.0, f"HARD_CUTOFF_TEMP_C={hard_cutoff_c} exceeds 265.0 C limit"
    assert min_valid_c >= 5.0, f"MIN_VALID_TEMP_C={min_valid_c} below 5.0 C open-thermistor guard"
    assert dual_delta_c <= 12.0, f"DUAL_THERMISTOR_MAX_DELTA_C={dual_delta_c} exceeds 12.0 C limit"
    assert runaway_ms <= 15000.0, f"RUNAWAY_WINDOW_MS={runaway_ms} exceeds 15000 ms limit"
    assert reset_max_c <= 50.0, f"RESET_ESTOP_MAX_TEMP_C={reset_max_c} exceeds 50.0 C cooled limit"
    assert pet_setpoint_c == 245.0 and pla_setpoint_c == 185.0
    assert abs(die_orifice_mm - 1.55) < 1e-6 and abs(target_dia_mm - 1.75) < 1e-6
    assert abs(dia_tol_mm - 0.05) < 1e-6
    assert telemetry_ms == 500.0, f"Expected 2 Hz telemetry (500 ms), got {telemetry_ms}"

    # 2) Verify E-STOP latch forces heater PWM = 0, cooling fan = max, and disables stepper
    trigger_body = _extract_cpp_function_body(src, "triggerEstop")
    assert "g_estop_latched = true" in trigger_body
    assert "applySafeEstopOutputs()" in trigger_body

    safe_out_body = _extract_cpp_function_body(src, "applySafeEstopOutputs")
    assert re.search(r"analogWrite\s*\(\s*PIN_HEATER_PWM\s*,\s*0\s*\)", safe_out_body), (
        "applySafeEstopOutputs must set PIN_HEATER_PWM to 0"
    )
    assert re.search(r"analogWrite\s*\(\s*PIN_FAN_PWM\s*,\s*PWM_MAX\s*\)", safe_out_body), (
        "applySafeEstopOutputs must force PIN_FAN_PWM to PWM_MAX (100%)"
    )
    assert re.search(r"digitalWrite\s*\(\s*PIN_STEPPER_EN_N\s*,\s*HIGH\s*\)", safe_out_body), (
        "applySafeEstopOutputs must disable stepper driver (PIN_STEPPER_EN_N HIGH)"
    )

    # 3) Verify dual-thermistor Steinhart-Hart, RWUP v1 telemetry & safe serial commands
    assert "ARDUINO_ARCH_RP2040" in src and "ESP32" in src
    assert "readThermistorSteinhartHartC(PIN_TH1_ADC)" in src
    assert "readThermistorSteinhartHartC(PIN_TH2_ADC)" in src
    assert "SH_A" in src and "SH_B" in src and "SH_C" in src and "log(r_ntc)" in src
    assert "DIE_SWELL_RATIO" in src and "stepDiameterTractionControl" in src
    assert 'schema\\":\\"rwc.uns.v1' in src
    assert "rwc/local/extruder-cell/filament-0/telemetry" in src

    cmd_body = _extract_cpp_function_body(src, "handleSerialCommand")
    assert '"ESTOP"' in cmd_body and "triggerEstop(ESTOP_SERIAL_CMD)" in cmd_body
    assert '"SET_MODE PET"' in cmd_body and '"SET_MODE PLA"' in cmd_body
    assert '"RESET_ESTOP CONFIRM"' in cmd_body and "RESET_ESTOP_MAX_TEMP_C" in cmd_body

    return {
        "ok": True,
        "firmware_file": str(fw_path.relative_to(HERE)),
        "mcu_targets": ["RP2040", "ESP32-S3"],
        "max_supply_voltage_v": max_supply_v,
        "hard_cutoff_temp_c": hard_cutoff_c,
        "dual_thermistor_max_delta_c": dual_delta_c,
        "runaway_window_ms": int(runaway_ms),
        "reset_estop_max_temp_c": reset_max_c,
        "pet_setpoint_c": pet_setpoint_c,
        "pla_setpoint_c": pla_setpoint_c,
        "telemetry_hz": round(1000.0 / telemetry_ms, 2),
        "estop_heater_zero_and_fan_max_verified": True,
        "firmware_sha256": hashlib.sha256(src.encode("utf-8")).hexdigest(),
    }


def verify_closed_loop_and_safety(spec_path: pathlib.Path, work_root: pathlib.Path) -> dict[str, Any]:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    therm = spec["thermal_envelope"]
    mech = spec["pulltrusion_mechanics"]

    # 1) Enforce <= 48V rejection in controller config
    over_voltage_rejected = False
    try:
        ctrl.ThermalConfig(supply_voltage_v=120.0)
    except ValueError:
        over_voltage_rejected = True
    assert over_voltage_rejected, "ThermalConfig failed to reject 120V AC/DC supply!"

    # 2) Verify dynamic bottle-wall ribbon width calculation (w = pi*(1.75/2)^2 / t_wall)
    w_025 = ctrl.compute_pet_ribbon_width_mm(0.25, target_diameter_mm=1.75)
    w_028 = ctrl.compute_pet_ribbon_width_mm(0.28, target_diameter_mm=1.75)
    assert abs(w_025 - 9.621) < 0.01, f"Expected ~9.62 mm for 0.25 mm wall, got {w_025}"
    assert abs(w_028 - 8.590) < 0.01, f"Expected ~8.59 mm for 0.28 mm wall, got {w_028}"

    tcfg = ctrl.ThermalConfig(
        supply_voltage_v=float(spec["power_supply_v"]),
        heater_power_w=float(therm["heater_power_w"]),
        ambient_temp_c=float(therm["ambient_nominal_c"]),
        pet_pull_temp_c=float(therm["pet_pull_temp_c"]),
        pla_extrude_temp_c=float(therm["pla_extrude_temp_c"]),
        hard_cutoff_temp_c=float(therm["hard_cutoff_temp_c"]),
        min_valid_sensor_temp_c=float(therm["min_valid_sensor_temp_c"]),
        dual_thermistor_max_delta_c=float(therm["dual_thermistor_max_delta_c"]),
        thermal_runaway_window_s=float(therm["thermal_runaway_window_s"]),
        thermal_runaway_min_rise_c=float(therm["thermal_runaway_min_rise_c"]),
    )
    die_mm = float(mech["brass_die_orifice_mm"])
    target_d = float(spec["target_filament_diameter_mm"])
    dcfg = ctrl.DiameterControlConfig(
        die_orifice_mm=die_mm,
        die_swell_ratio=target_d / die_mm,
        target_diameter_mm=target_d,
        tolerance_mm=float(spec["tolerance_mm"]),
        sensor_resolution_mm=float(spec["diameter_sensor"]["resolution_mm"]),
        traction_motor_nominal_rpm=float(mech["traction_motor_nominal_rpm"]),
        traction_gear_reduction=float(mech["traction_gear_reduction"]),
        spool_core_diameter_mm=float(mech["spool_core_diameter_mm"]),
        nominal_pull_speed_mm_s=float(mech["nominal_pull_speed_mm_s"]),
        min_pull_speed_mm_s=float(mech["pull_speed_bounds_mm_s"][0]),
        max_pull_speed_mm_s=float(mech["pull_speed_bounds_mm_s"][1]),
    )

    # 3) Closed-loop diameter disturbance simulation (+8% / -8% ribbon width steps)
    d_sim = ctrl.run_diameter_disturbance_simulation(dcfg)
    assert d_sim["ok"] is True, d_sim
    assert abs(d_sim["die_orifice_mm"] - 1.55) < 1e-6
    assert abs(d_sim["nominal_swelled_diameter_mm"] - 1.75) < 1e-4
    assert d_sim["worst_steady_state_error_mm"] < 0.03, d_sim

    p_plus = d_sim["phases"]["plus_8pct_step"]
    p_minus = d_sim["phases"]["minus_8pct_step"]
    # Confirm open-loop would fail +/-0.05 mm while closed-loop stays tightly within <0.03 mm
    assert p_plus["open_loop_error_mm"] > 0.05, p_plus
    assert p_minus["open_loop_error_mm"] > 0.05, p_minus
    assert p_plus["steady_state_error_mm"] < 0.03 and p_plus["within_tolerance"] is True, p_plus
    assert p_minus["steady_state_error_mm"] < 0.03 and p_minus["within_tolerance"] is True, p_minus
    assert 1.70 <= p_plus["steady_state_diameter_mm"] <= 1.80, p_plus
    assert 1.70 <= p_minus["steady_state_diameter_mm"] <= 1.80, p_minus

    # 4) Thermal 245 C warmup + 4 fail-closed fault injection tests
    t_suite = ctrl.run_thermal_safety_suite(tcfg)
    assert t_suite["ok"] is True, t_suite
    assert t_suite["warmup_pet_245c"]["ok"] is True
    assert t_suite["warmup_pet_245c"]["cooling_fan_pwm"] > 0.0
    assert t_suite["fault_open_thermistor"]["ok"] is True
    assert t_suite["fault_open_thermistor"]["fault_pwm"] == 0.0
    assert t_suite["fault_open_thermistor"]["estop_reason"] == ctrl.ESTOP_THERMAL_RUNAWAY
    assert t_suite["fault_dual_sensor_drift"]["ok"] is True
    assert t_suite["fault_dual_sensor_drift"]["fault_pwm"] == 0.0
    assert t_suite["fault_dual_sensor_drift"]["estop_reason"] == ctrl.ESTOP_SENSOR_DISAGREE
    assert t_suite["fault_overtemp"]["ok"] is True
    assert t_suite["fault_overtemp"]["fault_pwm"] == 0.0
    assert t_suite["fault_overtemp"]["estop_reason"] == ctrl.ESTOP_OVERTEMP
    assert t_suite["fault_runaway_window"]["ok"] is True
    assert t_suite["fault_runaway_window"]["trip_time_s"] <= tcfg.thermal_runaway_window_s
    assert t_suite["fault_runaway_window"]["fault_pwm"] == 0.0
    assert t_suite["fault_runaway_window"]["estop_reason"] == ctrl.ESTOP_THERMAL_RUNAWAY

    # 5) Export firmware_control_profile.json and verify schema
    fw_dir = work_root / "firmware_profile"
    profile = ctrl.export_firmware_control_profile(fw_dir, thermal_cfg=tcfg, diameter_cfg=dcfg)
    profile_path = fw_dir / "firmware_control_profile.json"
    assert profile_path.is_file()
    loaded_profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert loaded_profile == profile
    assert loaded_profile["schema"] == "rwc.firmware_control_profile.v1"
    assert loaded_profile["power_safety"]["supply_voltage_v"] == 24.0
    assert loaded_profile["power_safety"]["mains_ac_heating_allowed"] is False
    assert loaded_profile["thermal_pid"]["mode_setpoints_c"]["pet_bottle_pulltruder"] == 245.0
    assert loaded_profile["thermal_interlocks"]["hard_cutoff_temp_c"] == 265.0
    assert loaded_profile["diameter_traction_pi"]["die_orifice_mm"] == 1.55
    assert loaded_profile["diameter_traction_pi"]["target_diameter_mm"] == 1.75
    assert len(loaded_profile["diameter_traction_pi"]["ribbon_width_calibration_table"]) >= 5

    return {
        "ok": True,
        "over_48v_rejected": over_voltage_rejected,
        "ribbon_width_mm_0_25_wall": w_025,
        "ribbon_width_mm_0_28_wall": w_028,
        "diameter_disturbance_simulation": d_sim,
        "thermal_safety_suite": t_suite,
        "firmware_profile_schema": loaded_profile["schema"],
        "firmware_profile_bytes": profile_path.stat().st_size,
    }


def run_filament0_pipeline(out_dir: pathlib.Path | None = None) -> dict[str, Any]:
    spec_path = HERE / "filament0_spec.json"
    fw_path = HERE / "firmware" / "filament0_controller.ino"
    spec_report = verify_spec_and_bom(spec_path)
    fw_audit_report = verify_firmware_safety_audit(fw_path)

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        cad_report = verify_cad_compilation(spec_path, out_dir)
        pcb_report = verify_pcb_compilation(spec_path, out_dir)
        ctrl_report = verify_closed_loop_and_safety(spec_path, out_dir)
    else:
        with tempfile.TemporaryDirectory(prefix="rwc-filament0-") as td:
            root = pathlib.Path(td)
            cad_report = verify_cad_compilation(spec_path, root)
            pcb_report = verify_pcb_compilation(spec_path, root)
            ctrl_report = verify_closed_loop_and_safety(spec_path, root)

    return {
        "ok": True,
        "device_id": "RWC-FILAMENT-0",
        "version": "0.1.0",
        "spec_and_bom": spec_report,
        "cad_compilation": cad_report,
        "pcb_compilation": pcb_report,
        "closed_loop_and_safety": ctrl_report,
        "firmware_safety_audit": fw_audit_report,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify RWC Filament-0 spec, STL CAD, 24V Controller PCB, closed-loop PID, and firmware safety."
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        default=None,
        help="Optional directory to persist compiled STL parts, PCB CAM pack, and firmware_control_profile.json",
    )
    args = parser.parse_args(argv)
    report = run_filament0_pipeline(out_dir=args.out_dir)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
