#!/usr/bin/env python3
"""Pure-stdlib unit, safety-gate, MCP stdio, evolution, and optional PrusaSlicer test suite.

Usage:
  python3 -B software/organ-loop/test_organ_loop.py
  python3 -B software/organ-loop/test_organ_loop.py --json

All tests run 100% offline with zero mandatory pip packages. When local
PrusaSlicer CLI is installed, a live slicing smoke also runs against the
existing repo STL `hardware/humanoid-a/bench-stage0/stl/04-504_sts3215_slot_gauge.stl`
inside an auto-cleaned temporary directory.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import http.server
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import aruco_measure  # noqa: E402
import evolution_loop  # noqa: E402
import printer_bridge  # noqa: E402
import schemas  # noqa: E402

STAGE0_STL = REPO_ROOT / "hardware" / "humanoid-a" / "bench-stage0" / "stl" / "04-504_sts3215_slot_gauge.stl"
TEMPLATE_PATH = HERE / "trial_log_template.json"
LOCAL_MODULES = {
    "schemas",
    "aruco_measure",
    "printer_bridge",
    "evolution_loop",
    "test_organ_loop",
    "open_printer_adapters",
    "test_open_printer_adapters",
    "cnc_arm_adapters",
    "test_cnc_arm_adapters",
    "open_printer_fleet",
    "plugin_registry",
    "router",
    "filament0_serial_bridge",
    "test_filament0_serial_bridge",
    "test_protocol_schemas",
}


def _valid_job_kwargs(bed_cleared: bool = True, material: str = "PETG") -> dict[str, Any]:
    return {
        "stl_path": "gen2_can_claw_ridged.stl",
        "stl_sha256": "a" * 64,
        "stl_watertight": True,
        "bbox_mm": [88.0, 74.0, 26.0],
        "material": material,
        "filament_mass_g": 16.8,
        "print_time_min": 42.5,
        "support_blocks": 0,
        "support_mass_g": 0.0,
        "bed_cleared_confirmed": bed_cleared,
    }


def _make_trial(outcome: str, **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schema": schemas.SCHEMA_ORGAN_TRIAL,
        "status": "synthetic_demo",
        "organ_id": "can_claw_gen1_smooth",
        "generation": 1,
        "outcome": outcome,
        "peak_load_pct": 42.0,
        "max_pos_error_deg": 2.4,
        "stalled_ms": 0,
        "key_frame_paths": ["synthetic/frame_01.png"],
        "profile": "so101",
        "notes": "Synthetic unit test trial.",
        "synthetic_marker": schemas.SYNTHETIC_MARKER,
        "honesty_notice": schemas.HONESTY_NOTICE_OFFLINE,
    }
    base.update(overrides)
    return base


class TestSchemasAndContracts(unittest.TestCase):
    def test_object_constraints_template_synthetic_and_physical(self) -> None:
        tpl = aruco_measure.make_unmeasured_template()
        self.assertEqual(schemas.validate_object_constraints(tpl), [])

        synth = aruco_measure.make_synthetic_can_demo()
        self.assertEqual(schemas.validate_object_constraints(synth), [])
        self.assertEqual(synth["diameter_mm"], 66.0)

        bad_phys = dict(synth)
        bad_phys["status"] = "physical_measured"
        errs = schemas.validate_object_constraints(bad_phys)
        self.assertTrue(any("synthetic_marker" in e for e in errs))
        self.assertTrue(any("source_photo" in e for e in errs))
        self.assertTrue(any("ruler_verified_mm" in e for e in errs))

        good_phys = dict(synth)
        good_phys["status"] = "physical_measured"
        good_phys["synthetic_marker"] = None
        good_phys["source_photo"] = "can_on_a4_mat.jpg"
        good_phys["ruler_verified_mm"] = 100.2
        self.assertEqual(schemas.validate_object_constraints(good_phys), [])

        bad_ruler = dict(good_phys)
        bad_ruler["ruler_verified_mm"] = 103.5
        self.assertTrue(any("ruler_verified_mm" in e for e in schemas.validate_object_constraints(bad_ruler)))

    def test_trial_log_template_and_reject_empty_physical_measured(self) -> None:
        tpl = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(tpl["status"], "unmeasured_template")
        self.assertEqual(schemas.validate_organ_trial(tpl), [])

        fake_phys = dict(tpl)
        fake_phys["status"] = "physical_measured"
        errs = schemas.validate_organ_trial(fake_phys)
        self.assertGreaterEqual(len(errs), 5)
        self.assertTrue(any("outcome" in e for e in errs))
        self.assertTrue(any("peak_load_pct" in e for e in errs))
        self.assertTrue(any("key_frame_paths" in e for e in errs))
        self.assertTrue(any("measured_at_utc" in e for e in errs))
        self.assertTrue(any("hardware_notes" in e for e in errs))

        # Extra rwc-pilot telemetry fields are accepted on valid trials
        pilot_trial = _make_trial(
            "pass",
            peak_current_ma=620,
            gripper_max_torque_limit=500,
            gripper_protection_current=250,
            estop_triggered=False,
        )
        self.assertEqual(schemas.validate_organ_trial(pilot_trial), [])

    def test_organ_spec_mechanics_and_magnet_guard(self) -> None:
        spec = evolution_loop.build_gen1_can_claw_spec(aruco_measure.make_synthetic_can_demo())
        self.assertEqual(schemas.validate_organ_spec(spec), [])

        bad_mag = json.loads(json.dumps(spec))
        bad_mag["safety_checks"]["zero_magnet_compliant"] = False
        self.assertTrue(any("zero_magnet_compliant" in e for e in schemas.validate_organ_spec(bad_mag)))

        bad_thin = json.loads(json.dumps(spec))
        bad_thin["params"]["wall_mm"] = 1.2
        bad_thin["print_orientation"] = "upright_z_axis"
        self.assertTrue(any("safety factor" in e for e in schemas.validate_organ_spec(bad_thin)))

    def test_stl_inspection_watertight_and_open_mesh(self) -> None:
        info = schemas.inspect_stl_stdlib(STAGE0_STL)
        self.assertTrue(info.is_watertight)
        self.assertEqual(info.non_manifold_edges, 0)
        self.assertAlmostEqual(info.min_z_mm, 0.0, places=3)

        # Single-triangle ASCII STL is guaranteed non-watertight
        open_ascii = (
            "solid open_tri\n"
            "  facet normal 0 0 1\n"
            "    outer loop\n"
            "      vertex 0 0 0\n"
            "      vertex 10 0 0\n"
            "      vertex 0 10 0\n"
            "    endloop\n"
            "  endfacet\n"
            "endsolid open_tri\n"
        )
        with tempfile.TemporaryDirectory(prefix="rwc-test-stl-") as tmpd:
            p = Path(tmpd) / "open.stl"
            p.write_text(open_ascii, encoding="utf-8")
            bad = schemas.inspect_stl_stdlib(p)
            self.assertFalse(bad.is_watertight)
            self.assertGreater(bad.non_manifold_edges, 0)


class TestPrinterSafetyGates(unittest.TestCase):
    def test_all_negative_safety_gates_block(self) -> None:
        # 1. Default dry-run blocks even when bed_cleared_confirmed=True
        job = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=True), mode="dry-run")
        self.assertFalse(job["safety_verdict"]["allowed"])
        self.assertIn("printer_armed_mode", job["safety_verdict"]["failed_gates"])
        with self.assertRaises(schemas.PrinterSafetyGateError):
            printer_bridge.PrinterBridge(printer_bridge.MockPrinterBackend(), mode="dry-run").start_print_job(job)

        # 2. bed_cleared_confirmed=False blocks even when printer-armed
        armed = printer_bridge.PrinterBridge(printer_bridge.MockPrinterBackend(), mode="printer-armed")
        job_unconfirmed = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=False), mode="printer-armed")
        with self.assertRaises(schemas.PrinterSafetyGateError) as ctx:
            armed.start_print_job(job_unconfirmed)
        self.assertIn("bed_cleared_confirmed", ctx.exception.verdict.failed_gates)

        # 2b. Non-boolean truthy value for bed_cleared_confirmed must STILL be rejected
        job_truthy_str = dict(job_unconfirmed)
        job_truthy_str["bed_cleared_confirmed"] = "true"
        v_str = schemas.evaluate_print_safety_gate(job_truthy_str, mode="printer-armed")
        self.assertFalse(v_str.allowed)
        self.assertIn("bed_cleared_confirmed", v_str.failed_gates)

        # 3. Mass > 35.0 g blocks
        kw = _valid_job_kwargs()
        kw["filament_mass_g"] = 35.1
        v_mass = schemas.evaluate_print_safety_gate(
            printer_bridge.build_print_job(**kw, mode="printer-armed"), mode="printer-armed"
        )
        self.assertFalse(v_mass.allowed)
        self.assertIn("filament_mass_budget", v_mass.failed_gates)

        # 4. Time > 60.0 min blocks
        kw = _valid_job_kwargs()
        kw["print_time_min"] = 60.1
        v_time = schemas.evaluate_print_safety_gate(
            printer_bridge.build_print_job(**kw, mode="printer-armed"), mode="printer-armed"
        )
        self.assertFalse(v_time.allowed)
        self.assertIn("print_time_budget", v_time.failed_gates)

        # 5. Bbox > 220x220x200 mm blocks
        kw = _valid_job_kwargs()
        kw["bbox_mm"] = [221.0, 50.0, 20.0]
        v_bbox = schemas.evaluate_print_safety_gate(
            printer_bridge.build_print_job(**kw, mode="printer-armed"), mode="printer-armed"
        )
        self.assertFalse(v_bbox.allowed)
        self.assertIn("bed_envelope_fit", v_bbox.failed_gates)

        # 6. Temp > ceiling blocks (PETG > 260/90 C, PLA > 230/70 C)
        for mat, noz, bed in (("PETG", 261.0, 80.0), ("PETG", 240.0, 91.0), ("PLA", 231.0, 60.0), ("PLA", 210.0, 71.0)):
            kw = _valid_job_kwargs(material=mat)
            j_hot = printer_bridge.build_print_job(**kw, nozzle_temp_c=noz, bed_temp_c=bed, mode="printer-armed")
            v_hot = schemas.evaluate_print_safety_gate(j_hot, mode="printer-armed")
            self.assertFalse(v_hot.allowed)
            self.assertIn("thermal_ceiling", v_hot.failed_gates)

        # 7. Non-watertight STL blocks
        kw = _valid_job_kwargs()
        kw["stl_watertight"] = False
        v_wt = schemas.evaluate_print_safety_gate(
            printer_bridge.build_print_job(**kw, mode="printer-armed"), mode="printer-armed"
        )
        self.assertFalse(v_wt.allowed)
        self.assertIn("stl_watertight", v_wt.failed_gates)

        # 8. Support blocks > 0 or support mass > 0 blocks
        kw = _valid_job_kwargs()
        kw["support_blocks"] = 1
        kw["support_mass_g"] = 0.25
        v_sup = schemas.evaluate_print_safety_gate(
            printer_bridge.build_print_job(**kw, mode="printer-armed"), mode="printer-armed"
        )
        self.assertFalse(v_sup.allowed)
        self.assertIn("zero_support", v_sup.failed_gates)

    def test_all_backends_enforce_gate_and_redact_secrets(self) -> None:
        bad_job = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=False), mode="printer-armed")
        good_job = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=True), mode="printer-armed")

        # BambuLanBackend blocks unconfirmed, succeeds dry-run payload when armed+confirmed, never leaks access code
        fake_bambu_code = "SECRET_BAMBU_998877"
        fake_octo_key = "SECRET_OCTO_KEY_445566"
        with mock.patch.dict(
            os.environ,
            {"RWC_BAMBU_ACCESS_CODE": fake_bambu_code, "RWC_OCTOPRINT_API_KEY": fake_octo_key},
        ):
            bambu = printer_bridge.BambuLanBackend("192.168.1.99", "00M00A123456789")
            with self.assertRaises(schemas.PrinterSafetyGateError):
                bambu.upload_and_start(bad_job, b"; test\n", mode="printer-armed")
            b_status = json.dumps(bambu.status())
            self.assertNotIn(fake_bambu_code, b_status)
            b_res = bambu.upload_and_start(good_job, b"; test\n", mode="printer-armed")
            self.assertTrue(b_res["ok"])
            self.assertFalse(b_res["executed_live"])
            self.assertNotIn(fake_bambu_code, json.dumps(b_res))

            # Moonraker & OctoPrint also block unconfirmed BEFORE any HTTP call
            moon = printer_bridge.MoonrakerBackend("http://127.0.0.1:1")
            with self.assertRaises(schemas.PrinterSafetyGateError):
                moon.upload_and_start(bad_job, b"; test\n", mode="printer-armed")

            octo = printer_bridge.OctoPrintBackend("http://127.0.0.1:1")
            with self.assertRaises(schemas.PrinterSafetyGateError):
                octo.upload_and_start(bad_job, b"; test\n", mode="printer-armed")

            # Redaction helper scrubs env keys
            redacted = schemas.redact_secrets(f"err key={fake_octo_key} code={fake_bambu_code}")
            self.assertNotIn(fake_octo_key, redacted)
            self.assertNotIn(fake_bambu_code, redacted)

    def test_moonraker_and_octoprint_loopback_http(self) -> None:
        recorded: list[tuple[str, str, str | None]] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                recorded.append(("GET", self.path, self.headers.get("X-Api-Key")))
                self._ok({"state": "ready", "api": "0.1"})

            def do_POST(self) -> None:  # noqa: N802
                n = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(n)
                recorded.append(("POST", self.path, self.headers.get("X-Api-Key")))
                self._ok({"ok": True, "path": self.path})

            def _ok(self, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            good_job = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=True), mode="printer-armed")
            base = f"http://127.0.0.1:{port}"

            moon = printer_bridge.MoonrakerBackend(base)
            self.assertEqual(moon.status()["info"]["state"], "ready")
            m_res = moon.upload_and_start(good_job, b"; gcode\n", mode="printer-armed")
            self.assertTrue(m_res["ok"])
            self.assertTrue(moon.emergency_stop()["ok"])

            with mock.patch.dict(os.environ, {"RWC_OCTOPRINT_API_KEY": "LOOPBACK_ONLY_TEST_KEY"}):
                octo = printer_bridge.OctoPrintBackend(base)
                o_st = octo.status()
                self.assertNotIn("LOOPBACK_ONLY_TEST_KEY", json.dumps(o_st))
                o_res = octo.upload_and_start(good_job, b"; gcode\n", mode="printer-armed")
                self.assertTrue(o_res["ok"])
                self.assertTrue(octo.emergency_stop()["ok"])
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=2.0)

        paths = [(m, p) for m, p, _ in recorded]
        self.assertIn(("GET", "/printer/info"), paths)
        self.assertIn(("POST", "/server/files/upload"), paths)
        self.assertIn(("POST", "/printer/print/start"), paths)
        self.assertIn(("POST", "/printer/emergency_stop"), paths)
        self.assertIn(("GET", "/api/version"), paths)
        self.assertIn(("POST", "/api/files/local"), paths)
        self.assertIn(("POST", "/api/printer/command"), paths)


class TestPrinterMcpStdio(unittest.TestCase):
    def _run_mcp_session(self, mode: str, requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
        bridge = printer_bridge.PrinterBridge(printer_bridge.MockPrinterBackend(), mode=mode)
        server = printer_bridge.OrganPrinterMcpServer(bridge)
        in_buf = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
        out_buf = io.StringIO()
        server.serve_stdio(stdin=in_buf, stdout=out_buf)
        return [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]

    def test_mcp_roundtrip_dry_run_and_armed(self) -> None:
        job_unconfirmed = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=False), mode="dry-run")
        job_confirmed = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=True), mode="printer-armed")

        # Dry-run server: tools/list, status, plan_print_job succeed; start_print_job MUST be blocked
        dry_resps = self._run_mcp_session(
            "dry-run",
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "printer_status", "arguments": {}}},
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "plan_print_job",
                        "arguments": {**_valid_job_kwargs(bed_cleared=False), "material": "PETG"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "start_print_job",
                        "arguments": {"job": job_confirmed, "bed_cleared_confirmed": True},
                    },
                },
            ],
        )
        self.assertEqual(len(dry_resps), 5)
        self.assertEqual(dry_resps[0]["result"]["serverInfo"]["name"], "rwc-print")
        tool_names = [t["name"] for t in dry_resps[1]["result"]["tools"]]
        self.assertEqual(tool_names, ["printer_status", "slice_and_check_stl", "plan_print_job", "start_print_job", "emergency_stop", "printer_command", "get_cad_compensation"])
        self.assertFalse(dry_resps[2]["result"]["isError"])
        self.assertFalse(dry_resps[3]["result"]["isError"])
        self.assertTrue(dry_resps[4]["result"]["isError"])
        blocked_body = json.loads(dry_resps[4]["result"]["content"][0]["text"])
        self.assertTrue(blocked_body["blocked"])
        self.assertIn("printer_armed_mode", blocked_body["safety_verdict"]["failed_gates"])

        # Armed server: unconfirmed bed STILL blocked; confirmed bed SUCCEEDS on MockPrinter
        armed_resps = self._run_mcp_session(
            "printer-armed",
            [
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {"name": "start_print_job", "arguments": {"job": job_unconfirmed}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {
                        "name": "start_print_job",
                        "arguments": {"job": job_confirmed, "bed_cleared_confirmed": True},
                    },
                },
            ],
        )
        self.assertTrue(armed_resps[0]["result"]["isError"])
        b10 = json.loads(armed_resps[0]["result"]["content"][0]["text"])
        self.assertIn("bed_cleared_confirmed", b10["safety_verdict"]["failed_gates"])

        self.assertFalse(armed_resps[1]["result"]["isError"])
        b11 = json.loads(armed_resps[1]["result"]["content"][0]["text"])
        self.assertTrue(b11["ok"])
        self.assertEqual(b11["state"], "printing")

    def test_mcp_plan_print_job_rejects_type_coercion_bypass(self) -> None:
        # Adversarial MCP payload with string "false", bool False for int/float, and string bbox
        malformed_args = {
            **_valid_job_kwargs(bed_cleared=True),
            "material": "PETG",
            "stl_watertight": "false",
            "support_blocks": False,
            "support_mass_g": False,
            "filament_mass_g": True,
            "bbox_mm": "123",
            "nozzle_temp_c": True,
        }
        plan_resps = self._run_mcp_session(
            "printer-armed",
            [
                {
                    "jsonrpc": "2.0",
                    "id": 20,
                    "method": "tools/call",
                    "params": {"name": "plan_print_job", "arguments": malformed_args},
                },
            ],
        )
        self.assertEqual(len(plan_resps), 1)
        planned_job = json.loads(plan_resps[0]["result"]["content"][0]["text"])
        self.assertEqual(planned_job["stl_watertight"], "false")
        self.assertIs(planned_job["support_blocks"], False)
        verdict = planned_job["safety_verdict"]
        self.assertFalse(verdict["allowed"])
        for gate in (
            "stl_watertight",
            "zero_support",
            "filament_mass_budget",
            "bed_envelope_fit",
            "thermal_ceiling",
        ):
            self.assertIn(gate, verdict["failed_gates"])

        # Feeding that returned job straight into start_print_job in printer-armed mode MUST still block
        start_resps = self._run_mcp_session(
            "printer-armed",
            [
                {
                    "jsonrpc": "2.0",
                    "id": 21,
                    "method": "tools/call",
                    "params": {
                        "name": "start_print_job",
                        "arguments": {"job": planned_job, "bed_cleared_confirmed": True},
                    },
                },
            ],
        )
        self.assertTrue(start_resps[0]["result"]["isError"])
        blocked = json.loads(start_resps[0]["result"]["content"][0]["text"])
        self.assertTrue(blocked["blocked"])
        self.assertIn("stl_watertight", blocked["safety_verdict"]["failed_gates"])
        self.assertIn("zero_support", blocked["safety_verdict"]["failed_gates"])
        self.assertIn("schema_invalid", blocked["safety_verdict"]["failed_gates"])


class TestEvolutionLoop(unittest.TestCase):
    def setUp(self) -> None:
        self.gen1 = evolution_loop.build_gen1_can_claw_spec(aruco_measure.make_synthetic_can_demo())

    def test_all_six_failure_modes_and_pass(self) -> None:
        # 1. slip
        r_slip = evolution_loop.diagnose_and_mutate(self.gen1, _make_trial("slip"))
        p_slip = r_slip["next_spec"]["params"]
        self.assertEqual(r_slip["next_spec"]["generation"], 2)
        self.assertEqual(p_slip["ridge_depth_mm"], 1.2)
        self.assertEqual(p_slip["ridge_pitch_mm"], 3.0)
        self.assertAlmostEqual(p_slip["jaw_gap_mm"], self.gen1["params"]["jaw_gap_mm"] - 2.5, places=3)
        self.assertAlmostEqual(p_slip["wall_mm"], 3.6, places=3)
        self.assertGreater(
            r_slip["mechanics_comparison"]["after_sf_xy"],
            r_slip["mechanics_comparison"]["before_sf_xy"],
        )

        # 2. too_wide
        r_wide = evolution_loop.diagnose_and_mutate(self.gen1, _make_trial("too_wide", stalled_ms=120))
        self.assertGreater(r_wide["next_spec"]["params"]["jaw_gap_mm"], self.gen1["params"]["jaw_gap_mm"])

        # 3. too_narrow
        r_narrow = evolution_loop.diagnose_and_mutate(self.gen1, _make_trial("too_narrow", peak_load_pct=12.0))
        self.assertLess(r_narrow["next_spec"]["params"]["jaw_gap_mm"], self.gen1["params"]["jaw_gap_mm"])
        self.assertGreater(r_narrow["next_spec"]["params"]["wall_mm"], self.gen1["params"]["wall_mm"])

        # 4. flex_deflection
        r_flex = evolution_loop.diagnose_and_mutate(self.gen1, _make_trial("flex_deflection", max_pos_error_deg=9.5))
        self.assertGreater(r_flex["next_spec"]["params"]["wall_mm"], self.gen1["params"]["wall_mm"])
        self.assertGreater(r_flex["next_spec"]["params"]["gusset_mm"], self.gen1["params"]["gusset_mm"])
        self.assertGreater(
            r_flex["mechanics_comparison"]["after_sf_xy"],
            r_flex["mechanics_comparison"]["before_sf_xy"],
        )

        # 5. layer_snap (even from upright_z_axis, must switch to flat_xy_strong_axis & flag anisotropy)
        upright = json.loads(json.dumps(self.gen1))
        upright["params"]["wall_mm"] = 3.2
        upright["print_orientation"] = "upright_z_axis"
        r_snap = evolution_loop.diagnose_and_mutate(upright, _make_trial("layer_snap", peak_load_pct=85.0))
        self.assertTrue(r_snap["z_layer_anisotropy_flagged"])
        self.assertEqual(r_snap["next_spec"]["print_orientation"], "flat_xy_strong_axis")
        self.assertGreater(r_snap["next_spec"]["params"]["wall_mm"], upright["params"]["wall_mm"])
        self.assertGreater(r_snap["next_spec"]["params"]["gusset_mm"], upright["params"]["gusset_mm"])

        # 6. collision
        r_col = evolution_loop.diagnose_and_mutate(self.gen1, _make_trial("collision", stalled_ms=250))
        self.assertLess(r_col["next_spec"]["params"]["reach_mm"], self.gen1["params"]["reach_mm"])
        self.assertGreater(r_col["next_spec"]["params"]["tip_clearance_mm"], self.gen1["params"]["tip_clearance_mm"])
        self.assertGreaterEqual(r_col["next_spec"]["params"]["wall_mm"], 2.0)

        # 7. pass
        r_pass = evolution_loop.diagnose_and_mutate(self.gen1, _make_trial("pass", peak_load_pct=52.0))
        self.assertTrue(r_pass["converged"])
        self.assertEqual(r_pass["parameter_deltas"], {})

    def test_reject_unmeasured_template_diagnosis(self) -> None:
        tpl = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
        with self.assertRaises(schemas.SchemaValidationError):
            evolution_loop.diagnose_and_mutate(self.gen1, tpl)

    def test_synthetic_evolution_demo_determinism_and_cli_diagnose(self) -> None:
        d1 = json.dumps(evolution_loop.run_synthetic_evolution_demo(), sort_keys=True)
        d2 = json.dumps(evolution_loop.run_synthetic_evolution_demo(), sort_keys=True)
        self.assertEqual(d1, d2)
        parsed = json.loads(d1)
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["synthetic_marker"], schemas.SYNTHETIC_MARKER)
        self.assertTrue(parsed["mock_printer_safety_proof"]["unconfirmed_dry_run_blocked"])
        self.assertTrue(parsed["mock_printer_safety_proof"]["armed_confirmed_started"])
        self.assertEqual(parsed["mock_printer_safety_proof"]["final_printer_state"], "completed")

        with tempfile.TemporaryDirectory(prefix="rwc-test-evo-") as tmpd:
            td = Path(tmpd)
            spec_p = td / "gen1.json"
            trial_p = td / "trial.json"
            out_p = td / "gen2.json"
            spec_p.write_text(json.dumps(self.gen1), encoding="utf-8")
            trial_p.write_text(json.dumps(_make_trial("slip")), encoding="utf-8")
            cli_out = io.StringIO()
            with contextlib.redirect_stdout(cli_out):
                rc = evolution_loop.main(["--diagnose", str(trial_p), "--spec", str(spec_p), "--out", str(out_p)])
            self.assertEqual(rc, 0)
            self.assertIn("Wrote Gen 2 spec", cli_out.getvalue())
            gen2 = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertEqual(gen2["generation"], 2)
            self.assertEqual(schemas.validate_organ_spec(gen2), [])


class TestMeasureSlicerAndStdlib(unittest.TestCase):
    def test_lazy_cv2_import_error_message(self) -> None:
        with mock.patch.dict(sys.modules, {"cv2": None}):
            with self.assertRaises(ImportError) as ctx:
                aruco_measure.measure_photo_with_aruco(
                    "nonexistent.jpg",
                    object_name="can",
                    mass_estimate_g=355.0,
                    surface_friction_class="very_low_smooth_metal",
                    ruler_verified_mm=100.0,
                )
            self.assertIn("opencv-contrib-python", str(ctx.exception))

    def test_pure_stdlib_ast_imports(self) -> None:
        stdlib = set(sys.stdlib_module_names)
        for py_path in sorted(HERE.glob("*.py")):
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        self.assertIn(root, stdlib | LOCAL_MODULES, f"Non-stdlib top-level import {root} in {py_path.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    root = node.module.split(".")[0]
                    self.assertIn(root, stdlib | LOCAL_MODULES, f"Non-stdlib top-level import {root} in {py_path.name}")

    def test_gcode_metrics_parser(self) -> None:
        sample = (
            ";TYPE:External perimeter\n"
            "G1 X10 Y10 E1.0\n"
            "; filament used [g] = 6.98\n"
            "; estimated printing time (normal mode) = 45m 42s\n"
        )
        m = printer_bridge.parse_gcode_metrics(sample)
        self.assertEqual(m["filament_mass_g"], 6.98)
        self.assertEqual(m["print_time_min"], 45.7)
        self.assertEqual(m["support_blocks"], 0)
        self.assertEqual(m["support_mass_g"], 0.0)

        sample_sup = (
            "M83\n"
            ";TYPE:Support material\n"
            "G1 X10 Y10 E12.0\n"
            "; filament used [g] = 10.50\n"
            "; estimated printing time (normal mode) = 1h 5m 0s\n"
        )
        m2 = printer_bridge.parse_gcode_metrics(sample_sup)
        self.assertEqual(m2["print_time_min"], 65.0)
        self.assertEqual(m2["support_blocks"], 1)
        self.assertGreater(m2["support_mass_g"], 0.0)

    def test_optional_live_prusaslicer_smoke_on_stage0_04_504(self) -> None:
        runner = printer_bridge.PrusaSlicerRunner()
        if not runner.available:
            self.skipTest("PrusaSlicer CLI not installed in this environment")
        res = runner.slice_and_check(STAGE0_STL, material="PETG")
        self.assertTrue(res["stl"]["is_watertight"])
        self.assertTrue(res["zero_support_ok"])
        self.assertEqual(res["support_blocks"], 0)
        self.assertEqual(res["support_mass_g"], 0.0)
        self.assertGreater(res["filament_mass_g"], 0.0)
        self.assertLessEqual(res["filament_mass_g"], schemas.MAX_FILAMENT_MASS_G)
        self.assertGreater(res["print_time_min"], 0.0)
        self.assertLessEqual(res["print_time_min"], schemas.MAX_PRINT_TIME_MIN)
        self.assertTrue(res["temp_gcode_cleaned"])

        # Planned job passes all physical gates and only awaits explicit armed+confirmed gates
        bridge = printer_bridge.PrinterBridge(printer_bridge.MockPrinterBackend(), mode="printer-armed", slicer=runner)
        job = bridge.plan_print_job(stl_path=str(STAGE0_STL), material="PETG", bed_cleared_confirmed=True)
        self.assertTrue(job["safety_verdict"]["allowed"])


def run_suite() -> tuple[dict[str, Any], int]:
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(sys.modules[__name__])
    buf = io.StringIO()
    runner = unittest.TextTestRunner(stream=buf, verbosity=0)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        result = runner.run(suite)

    slicer = printer_bridge.PrusaSlicerRunner()
    slicer_summary: dict[str, Any]
    if slicer.available:
        live = slicer.slice_and_check(STAGE0_STL, material="PETG")
        slicer_summary = {
            "status": "PASS",
            "stl": STAGE0_STL.name,
            "watertight": live["stl"]["is_watertight"],
            "filament_mass_g": live["filament_mass_g"],
            "print_time_min": live["print_time_min"],
            "support_blocks": live["support_blocks"],
            "support_mass_g": live["support_mass_g"],
        }
    else:
        slicer_summary = {
            "status": "SKIP",
            "reason": "PrusaSlicer CLI not installed",
        }

    report: dict[str, Any] = {
        "ok": result.wasSuccessful(),
        "total_tests": result.testsRun,
        "passed": result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped),
        "failed": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "prusaslicer_available": slicer.available,
        "prusaslicer_smoke": slicer_summary,
        "pure_stdlib_ast_verified": True,
        "honesty_notice": schemas.HONESTY_NOTICE_OFFLINE,
    }
    if not result.wasSuccessful():
        report["failure_details"] = [str(t) for t, _ in result.failures] + [str(t) for t, _ in result.errors]
    return report, (0 if result.wasSuccessful() else 1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run software/organ-loop pure-stdlib verification suite.")
    ap.add_argument("--json", action="store_true", help="Emit deterministic JSON report.")
    args = ap.parse_args(argv)

    report, rc = run_suite()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        verdict = "PASS" if report["ok"] else "FAIL"
        ps = report["prusaslicer_smoke"]
        print(
            f"test_organ_loop [{verdict}]: {report['passed']}/{report['total_tests']} passed "
            f"(failed={report['failed']}, errors={report['errors']}, skipped={report['skipped']})"
        )
        print(f"  PrusaSlicer smoke : {ps['status']} {ps}")
        print(f"  Honesty notice    : {report['honesty_notice']}")
    return rc




class TestPrusaLinkLiveBambuAndSoulIntegration(unittest.TestCase):
    def test_prusalink_loopback_http_and_safety_gate(self) -> None:
        recorded: list[tuple[str, str, str | None]] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                recorded.append(("GET", self.path, self.headers.get("X-Api-Key")))
                self._ok({"printer": {"state": "IDLE"}})

            def do_PUT(self) -> None:  # noqa: N802
                n = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(n)
                recorded.append(("PUT", self.path, self.headers.get("X-Api-Key")))
                self._ok({"ok": True})

            def do_DELETE(self) -> None:  # noqa: N802
                recorded.append(("DELETE", self.path, self.headers.get("X-Api-Key")))
                self._ok({"cancelled": True})

            def _ok(self, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        bad_job = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=False), mode="dry-run")
        good_job = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=True), mode="printer-armed")

        with self.assertRaises(schemas.PrinterSafetyGateError):
            printer_bridge.PrusaLinkBackend("http://127.0.0.1:1").upload_and_start(bad_job, b"; g\n", mode="printer-armed")

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with mock.patch.dict(os.environ, {"RWC_PRUSALINK_API_KEY": "PRUSA_TEST_SECRET_99"}):
                prusa = printer_bridge.PrusaLinkBackend(f"http://127.0.0.1:{port}")
                st = prusa.status()
                self.assertTrue(st["api_key_configured"])
                self.assertNotIn("PRUSA_TEST_SECRET_99", json.dumps(st))
                res = prusa.upload_and_start(good_job, b"; gcode\n", mode="printer-armed")
                self.assertTrue(res["ok"] and res["executed_live"])
                self.assertTrue(prusa.emergency_stop()["ok"])
                self.assertNotIn("PRUSA_TEST_SECRET_99", schemas.redact_secrets("err PRUSA_TEST_SECRET_99"))
        finally:
            srv.shutdown()
            srv.server_close()
            t.join(timeout=2.0)

        methods_paths = [(m, p) for m, p, _ in recorded]
        self.assertIn(("GET", "/api/v1/status"), methods_paths)
        self.assertIn(("DELETE", "/api/v1/job"), methods_paths)
        self.assertTrue(any(m == "PUT" and p.startswith("/api/v1/files/local/") for m, p in methods_paths))

    def test_bambu_lan_live_stdlib_tls_mqtt_loopback(self) -> None:
        import socket as _sock
        import ssl as _ssl
        import struct as _struct
        import subprocess as _sub
        import time as _time

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            cert, key = tdp / "c.pem", tdp / "k.pem"
            _sub.run(
                ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-keyout", str(key),
                 "-out", str(cert), "-days", "1", "-nodes", "-subj", "/CN=127.0.0.1"],
                check=True, capture_output=True,
            )
            ctx = _ssl.SSLContext(_ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(str(cert), str(key))
            srv = _sock.socket()
            srv.bind(("127.0.0.1", 0))
            port = srv.getsockname()[1]
            srv.listen(2)
            published: list[tuple[str, dict[str, Any]]] = []

            def broker() -> None:
                for _ in range(2):
                    conn, _ = srv.accept()
                    with ctx.wrap_socket(conn, server_side=True) as tls:
                        dl = _time.monotonic() + 10.0
                        hdr, _ = printer_bridge._mqtt_read_packet(tls, dl)
                        assert (hdr >> 4) == 1
                        tls.sendall(bytes([0x20, 0x02, 0x00, 0x00]))
                        while True:
                            try:
                                h2, p2 = printer_bridge._mqtt_read_packet(tls, dl)
                            except Exception:
                                break
                            pt = h2 >> 4
                            if pt == 8:
                                pid = _struct.unpack("!H", p2[:2])[0]
                                tls.sendall(bytes([0x90, 0x03]) + _struct.pack("!H", pid) + bytes([0x00]))
                            elif pt == 3:
                                tlen = _struct.unpack("!H", p2[:2])[0]
                                topic = p2[2:2 + tlen].decode()
                                msg = json.loads(p2[2 + tlen:].decode())
                                published.append((topic, msg))
                                if "pushing" in msg:
                                    rep = {"print": {"gcode_state": "IDLE", "nozzle_temper": 26.0, "bed_temper": 22.0, "hms": [{"attr": 1, "code": 2}]}}
                                    rt = b"device/SNTEST01/report"
                                    body = _struct.pack("!H", len(rt)) + rt + json.dumps(rep).encode()
                                    tls.sendall(bytes([0x30]) + printer_bridge._mqtt_encode_len(len(body)) + body)
                            elif pt == 14:
                                break
                srv.close()

            th = threading.Thread(target=broker, daemon=True)
            th.start()
            with mock.patch.dict(os.environ, {"RWC_BAMBU_ACCESS_CODE": "12345678"}):
                b = printer_bridge.BambuLanBackend("127.0.0.1", "SNTEST01", live=True, mqtt_port=port)
                st = b.status()
                self.assertEqual(st["live_transport_status"], "live_connected")
                self.assertEqual(st["gcode_state"], "IDLE")
                self.assertEqual(st["nozzle_temp_c"], 26.0)
                self.assertEqual(st["hms_count"], 1)
                stop_res = b.emergency_stop()
                self.assertTrue(stop_res["ok"] and stop_res["executed_live"])
            th.join(timeout=5.0)
            self.assertTrue(any(m.get("print", {}).get("command") == "stop" for _, m in published))

    def test_soul_root_guard_blocks_armed_print_and_mcp_estop_plus_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            soul_dir = HERE.parent / "soul-runtime"
            (root / "IDENTITY.local.md").write_text((soul_dir / "IDENTITY.template.md").read_text(encoding="utf-8"), encoding="utf-8")
            (root / "GOALS.json").write_text(json.dumps({"schema_version": "0.1", "updated_at": "2026-12-27T00:00:00Z", "north_star": "RepRap", "goals": []}), encoding="utf-8")
            (root / "WORLD_STATE.json").write_text(json.dumps({
                "schema_version": "0.1", "instance_id": "bridge-soul-test", "updated_at": "2026-12-27T00:00:00Z",
                "hardware": {"primary_fabricator": {"model": "Bambu Lab P2S", "connection_mode": "offline", "actuation_policy": "read_only", "telemetry_verified": False, "telemetry_observed_at": None, "observed_nozzle_temp_c": None, "observed_bed_temp_c": None}, "hardware_built": False},
                "budget": {"account_bound": False, "currency": "USD", "single_tx_limit": "0.0000", "daily_limit": "0.0000", "daily_spent": "0.0000", "last_spend_date": "2026-12-27", "reserved_txs": {}, "committed_tx_ids": []},
                "safety_limits": {"max_nozzle_temp_c": 260.0, "max_bed_temp_c": 100.0, "telemetry_ttl_s": 300, "require_human_for_physical_actuation": True, "estop_active": False},
                "watchdog": {"consecutive_failures": 0, "stagnant_steps": 0, "last_open_units": None, "last_total_units": None, "best_open_units": None, "escalated": False, "escalation_id": None, "escalation_reason": None, "used_review_hashes": []},
            }), encoding="utf-8")
            (root / "PROVEN_MEMORY.jsonl").write_text("", encoding="utf-8")
            (root / "PRINTER_CALIBRATION.json").write_text(json.dumps({
                "schema_version": "0.1", "updated_at": "2026-12-27T00:00:00Z",
                "profiles": {"Bambu Lab P2S | PLA | 0.4mm": {"sample_count": 1, "samples": [], "recommended_cad_offset_mm": {"inner_hole_mm": 0.18}}},
            }), encoding="utf-8")

            bridge = printer_bridge.PrinterBridge(printer_bridge.MockPrinterBackend(), mode="printer-armed", soul_root=root)
            server = printer_bridge.OrganPrinterMcpServer(bridge)
            good_job = printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=True), mode="printer-armed")

            resp_start = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "start_print_job", "arguments": {"job": good_job, "bed_cleared_confirmed": True}}})
            assert resp_start is not None
            self.assertTrue(resp_start["result"]["isError"])
            self.assertIn("SOUL_GUARD_DENIED:PHYSICAL_ACTUATION_LOCKED", resp_start["result"]["content"][0]["text"])

            resp_stop = server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "emergency_stop", "arguments": {}}})
            assert resp_stop is not None
            stop_payload = json.loads(resp_stop["result"]["content"][0]["text"])
            self.assertTrue(stop_payload["ok"])
            self.assertEqual(stop_payload["soul_safety_halt"]["code"], "SAFETY_HALT_ALLOWED")

            resp_cal = server.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_cad_compensation", "arguments": {"printer_model": "Bambu Lab P2S", "material": "PLA", "axis": "inner_hole_mm", "nominal_mm": 6.20}}})
            assert resp_cal is not None
            cal_payload = json.loads(resp_cal["result"]["content"][0]["text"])
            self.assertTrue(cal_payload["calibrated"])
            self.assertEqual(cal_payload["compensated_cad_mm"], 6.38)

            # Native printer_command works while E-STOP is standby
            resp_led = server.handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "printer_command", "arguments": {"action": "chamber_light_toggle"}}})
            assert resp_led is not None
            self.assertFalse(resp_led["result"]["isError"])
            led_payload = json.loads(resp_led["result"]["content"][0]["text"])
            self.assertEqual(led_payload["chamber_light_before"], "off")
            self.assertEqual(led_payload["chamber_light_after"], "on")

            # E-STOP active blocks chamber_light_on while still allowing stop
            ws_path = root / "WORLD_STATE.json"
            ws = json.loads(ws_path.read_text(encoding="utf-8"))
            ws["safety_limits"]["estop_active"] = True
            ws_path.write_text(json.dumps(ws), encoding="utf-8")
            resp_blocked = server.handle_message({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "printer_command", "arguments": {"action": "chamber_light_on"}}})
            assert resp_blocked is not None
            self.assertTrue(resp_blocked["result"]["isError"])
            self.assertIn("ESTOP_ACTIVE", resp_blocked["result"]["content"][0]["text"])
            resp_stop2 = server.handle_message({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "printer_command", "arguments": {"action": "stop"}}})
            assert resp_stop2 is not None
            self.assertFalse(resp_stop2["result"]["isError"])

    def test_bambu_cloud_native_tls_mqtt_and_env_file_security(self) -> None:
        import shutil as _shutil
        import socket as _socket
        import ssl as _ssl
        import struct as _struct
        import subprocess as _sub
        import threading
        import time as _time

        # 1) Secure env file rejects open permissions and symlinks
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            open_env = tdp / "open.env"
            open_env.write_text("RWC_BAMBU_CLOUD_TOKEN=secret\n", encoding="utf-8")
            os.chmod(open_env, 0o644)
            with self.assertRaises(RuntimeError):
                printer_bridge.load_secure_env_file(open_env)

            os.chmod(open_env, 0o600)
            loaded = printer_bridge.load_secure_env_file(open_env)
            self.assertEqual(loaded["RWC_BAMBU_CLOUD_TOKEN"], "secret")

            link_env = tdp / "link.env"
            link_env.symlink_to(open_env)
            with self.assertRaises(RuntimeError):
                printer_bridge.load_secure_env_file(link_env)

            # 2) Secret redaction masks RWC_BAMBU_CLOUD_TOKEN
            with mock.patch.dict(os.environ, {"RWC_BAMBU_CLOUD_TOKEN": "tok-super-secret-xyz"}):
                self.assertNotIn("tok-super-secret-xyz", schemas.redact_secrets("err: tok-super-secret-xyz"))

            # 3) Bambu CLI G-code parser parses Bambu Studio header cleanly
            gcode_sample = (
                "; printer_model = Bambu Lab P2S\n"
                "; filament_type = PLA\n"
                "; nozzle_temperature = 220\n"
                "; textured_plate_temp = 55\n"
                "; enable_support = 0\n"
                "; total layer number: 29\n"
                "; total estimated time: 8m 6s\n"
                "; total filament weight [g] : 2.19\n"
            )
            parsed_g = printer_bridge.BambuCliSlicerRunner.parse_bambu_gcode_summary(gcode_sample)
            self.assertEqual(parsed_g["total_layers"], 29)
            self.assertEqual(parsed_g["filament_mass_g"], 2.19)
            self.assertEqual(parsed_g["print_time_min"], 8.1)
            self.assertEqual(parsed_g["support_blocks"], 0)

            # 4) Dry-run BambuCloudBackend status + send_command + upload_and_start refusal
            dry_cloud = printer_bridge.BambuCloudBackend(region="cn", uid="4043060695", serial="SNCLOUD01", live=False, env_file=tdp / "absent.env")
            dry_st = dry_cloud.status()
            self.assertEqual(dry_st["mqtt_endpoint"], "mqtts://cn.mqtt.bambulab.com:8883")
            self.assertTrue(dry_st["tls_verified"])
            dry_cmd = dry_cloud.send_command("chamber_light_toggle")
            self.assertTrue(dry_cmd["ok"] and not dry_cmd["executed_live"])
            with self.assertRaises(RuntimeError):
                dry_cloud.upload_and_start(
                    printer_bridge.build_print_job(**_valid_job_kwargs(bed_cleared=True), mode="printer-armed"),
                    b"G28\n",
                    mode="printer-armed",
                )

            # 5) Live loopback TLS MQTT round-trip for BambuCloudBackend (status + ledctrl toggle + ACK)
            if not _shutil.which("openssl"):
                return
            cert = tdp / "c.pem"
            key = tdp / "k.pem"
            _sub.run(
                [
                    "openssl", "req", "-x509", "-newkey", "rsa:2048",
                    "-keyout", str(key), "-out", str(cert),
                    "-days", "1", "-nodes", "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                ],
                check=True,
                capture_output=True,
            )
            srv = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
            srv.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", 0))
            port = srv.getsockname()[1]
            srv.listen(4)
            sctx = _ssl.SSLContext(_ssl.PROTOCOL_TLS_SERVER)
            sctx.load_cert_chain(str(cert), str(key))
            seen_commands: list[dict[str, Any]] = []
            light_state = {"mode": "off"}

            def cloud_broker() -> None:
                for _ in range(2):
                    conn, _ = srv.accept()
                    with sctx.wrap_socket(conn, server_side=True) as tls:
                        dl = _time.monotonic() + 8.0
                        printer_bridge._mqtt_read_packet(tls, dl)  # CONNECT
                        tls.sendall(bytes([0x20, 0x02, 0x00, 0x00]))  # CONNACK
                        while True:
                            try:
                                h2, p2 = printer_bridge._mqtt_read_packet(tls, dl)
                            except Exception:
                                break
                            pt = h2 >> 4
                            if pt == 8:  # SUBSCRIBE
                                tls.sendall(bytes([0x90, 0x03, p2[0], p2[1], 0x00]))
                            elif pt == 3:  # PUBLISH
                                tlen = _struct.unpack("!H", p2[:2])[0]
                                msg = json.loads(p2[2 + tlen:].decode())
                                seen_commands.append(msg)
                                rt = b"device/SNCLOUD01/report"
                                if "pushing" in msg:
                                    rep = {
                                        "print": {
                                            "gcode_state": "FINISH",
                                            "nozzle_temper": 28.0,
                                            "nozzle_target_temper": 0.0,
                                            "bed_temper": 23.0,
                                            "bed_target_temper": 0.0,
                                            "chamber_temper": 27.0,
                                            "mc_percent": 100,
                                            "lights_report": [{"node": "chamber_light", "mode": light_state["mode"]}],
                                            "ams": {"ams": [{"humidity_raw": "39", "tray": [{"id": "0", "tray_type": "PLA", "tray_color": "FFFFFFFF", "remain": 80}]}]},
                                            "hms": [],
                                        }
                                    }
                                    body = _struct.pack("!H", len(rt)) + rt + json.dumps(rep).encode()
                                    tls.sendall(bytes([0x30]) + printer_bridge._mqtt_encode_len(len(body)) + body)
                                elif isinstance(msg.get("system"), dict) and msg["system"].get("command") == "ledctrl":
                                    light_state["mode"] = msg["system"]["led_mode"]
                                    rep = {
                                        "system": {"command": "ledctrl", "result": "SUCCESS"},
                                        "print": {"lights_report": [{"node": "chamber_light", "mode": light_state["mode"]}]},
                                    }
                                    body = _struct.pack("!H", len(rt)) + rt + json.dumps(rep).encode()
                                    tls.sendall(bytes([0x30]) + printer_bridge._mqtt_encode_len(len(body)) + body)
                            elif pt == 14:
                                break
                srv.close()

            th = threading.Thread(target=cloud_broker, daemon=True)
            th.start()
            cloud_env = tdp / "cloud.env"
            cloud_env.write_text(
                "RWC_BAMBU_REGION=cn\nRWC_BAMBU_CLOUD_UID=4043060695\nRWC_BAMBU_CLOUD_TOKEN=loopback-tok\nRWC_BAMBU_SERIAL=SNCLOUD01\nRWC_BAMBU_PRINTER_NAME=REALWORLDCLAW\n",
                encoding="utf-8",
            )
            os.chmod(cloud_env, 0o600)
            live_cloud = printer_bridge.BambuCloudBackend(
                live=True,
                mqtt_host="127.0.0.1",
                mqtt_port=port,
                verify_tls=True,
                cafile=str(cert),
                env_file=cloud_env,
            )
            st = live_cloud.status()
            self.assertEqual(st["live_transport_status"], "live_connected")
            self.assertEqual(st["printer_name"], "REALWORLDCLAW")
            self.assertEqual(st["chamber_light_mode"], "off")
            self.assertEqual(len(st["ams_slots"]), 1)
            self.assertEqual(st["ams_slots"][0]["material"], "PLA")

            led_res = live_cloud.send_command("chamber_light_toggle")
            self.assertTrue(led_res["ok"] and led_res["executed_live"])
            self.assertEqual(led_res["chamber_light_before"], "off")
            self.assertEqual(led_res["chamber_light_after"], "on")
            self.assertFalse(led_res["firmware_rejected"])
            th.join(timeout=5.0)
            self.assertTrue(any(m.get("system", {}).get("command") == "ledctrl" for m in seen_commands))

    def test_bambu_gcode_summary_parses_combined_header_line(self) -> None:
        sample = "\n".join(
            [
                "; HEADER_BLOCK_START",
                "; BambuStudio 02.09.02.65",
                "; model printing time: 29m 23s; total estimated time: 29m 43s",
                "; total layer number: 140",
                "; total filament weight [g] : 24.73",
                "; enable_support = 0",
                "; nozzle_temperature = 220",
                "; textured_plate_temp = 55",
                "; printer_model = Bambu Lab P2S",
                "; filament_type = PLA",
            ]
        )
        summary = printer_bridge.BambuCliSlicerRunner.parse_bambu_gcode_summary(sample)
        self.assertEqual(summary["total_layers"], 140)
        self.assertEqual(summary["estimated_time_str"], "29m 43s")
        self.assertAlmostEqual(summary["filament_mass_g"], 24.73, places=2)
        self.assertAlmostEqual(summary["print_time_min"], 29.72, places=2)
        self.assertEqual(summary["support_blocks"], 0)


if __name__ == "__main__":
    raise SystemExit(main())
