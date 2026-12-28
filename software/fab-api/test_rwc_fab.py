#!/usr/bin/env python3
"""Unit and E2E tests for RealWorldClaw Unified Physical Execution & Fab API (v0.1)."""
from __future__ import annotations

import datetime as dt
import http.server
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
SOUL_DIR = HERE.parent / "soul-runtime"
for _p in (HERE, SOUL_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import rwc_aruco_bridge as aruco_bridge  # noqa: E402
import rwc_fab as fab  # noqa: E402
import rwc_soul as soul  # noqa: E402


def _seed_runtime(root: pathlib.Path, *, bind_budget: bool = False, single_limit: str = "25.00", daily_limit: str = "50.00") -> None:
    template = SOUL_DIR / "IDENTITY.template.md"
    (root / "IDENTITY.local.md").write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
    (root / "GOALS.json").write_text(
        json.dumps(
            {
                "schema_version": "0.1",
                "updated_at": "2026-12-28T00:00:00Z",
                "north_star": "RWC physical loop",
                "goals": [],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (root / "WORLD_STATE.json").write_text(
        json.dumps(
            {
                "schema_version": "0.1",
                "instance_id": "fab-test-0",
                "updated_at": "2026-12-28T00:00:00Z",
                "hardware": {
                    "primary_fabricator": {
                        "model": "Bambu Lab P2S",
                        "nozzle_mm": 0.4,
                        "connection_mode": "offline",
                        "actuation_policy": "read_only",
                        "telemetry_verified": False,
                    },
                    "hardware_built": False,
                },
                "budget": {
                    "account_bound": bind_budget,
                    "currency": "USD",
                    "single_tx_limit": single_limit if bind_budget else "0.0000",
                    "daily_limit": daily_limit if bind_budget else "0.0000",
                    "daily_spent": "0.0000",
                    "last_spend_date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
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
                "watchdog": {
                    "consecutive_failures": 0,
                    "stagnant_steps": 0,
                    "escalated": False,
                    "used_review_hashes": [],
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (root / "PROVEN_MEMORY.jsonl").write_text("", encoding="utf-8")
    (root / "WORK_ORDERS").mkdir(exist_ok=True)


class TestRwcFabApi(unittest.TestCase):
    def test_safety_and_hazmat_compliance_gate(self) -> None:
        # High voltage > 48V blocked without license
        hv = fab.validate_safety_and_compliance(title="Test PSU", voltage_v=220.0)
        self.assertFalse(hv["allowed"])
        self.assertEqual(hv["violations"][0]["code"], "HIGH_VOLTAGE_UNLICENSED")

        # Licensed electrician override passes
        hv_ok = fab.validate_safety_and_compliance(
            title="Certified PSU bench", voltage_v=220.0, licensed_electrician_cert=True
        )
        self.assertTrue(hv_ok["allowed"])

        # Prohibited category & text blocked
        bad_cat = fab.validate_safety_and_compliance(category="pressurized_vessel")
        self.assertFalse(bad_cat["allowed"])
        bad_txt = fab.validate_safety_and_compliance(instructions="Please bypass interlock and heat")
        self.assertFalse(bad_txt["allowed"])

        # Hazmat routing classification
        haz = fab.validate_safety_and_compliance(
            items=[
                {"name": "LiPo 3S", "has_battery": True, "hs_code": "8507.60"},
                {"name": "BLDC Motor", "has_magnet": True, "hs_code": "8501.10"},
            ]
        )
        self.assertTrue(haz["allowed"])
        self.assertEqual(haz["recommended_shipping_channel"], "special_battery_and_magnet_review")

    def test_bambu_local_reads_calibration_and_enforces_envelope(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "PRINTER_CALIBRATION.json").write_text(
                json.dumps({"profiles": {"bambu_lab_p2s_pla_0.4": {"inner_hole_mm": 0.18}}}),
                encoding="utf-8",
            )
            ok_q = fab.bambu_local_dfm_and_quote(
                {"dimensions_mm": [30, 40, 15], "material": "PLA", "quantity": 2},
                runtime_dir=root,
            )
            self.assertTrue(ok_q["dfm_passed"])
            self.assertTrue(ok_q["calibration_applied"])
            self.assertEqual(ok_q["external_spend_usd"], "0.00")

            oversize = fab.bambu_local_dfm_and_quote({"dimensions_mm": [300, 40, 15], "nozzle_temp_c": 290.0})
            self.assertFalse(oversize["dfm_passed"])
            self.assertEqual(len(oversize["dfm_issues"]), 2)

    def test_jlc_dfm_and_order_pack_generation(self) -> None:
        # Invalid LCSC part & thin trace caught by DFM
        bad = fab.jlc_dfm_and_quote(
            {
                "process": "pcb_smt",
                "layers": 2,
                "min_trace_mm": 0.08,
                "min_drill_mm": 0.15,
                "bom": [{"designator": "U1", "comment": "ESP32", "lcsc_part": "BAD"}],
            }
        )
        self.assertFalse(bad["dfm_passed"])
        self.assertGreaterEqual(len(bad["dfm_issues"]), 3)

        # Valid PCB/SMT ORDER_PACK writes CSVs, DFM report, SHA-256 manifest & linked H0 WO
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _seed_runtime(root)
            pack = fab.create_jlc_order_pack(
                {
                    "title": "RWC Servo Node v0.1",
                    "process": "pcb_smt",
                    "layers": 2,
                    "width_mm": 48.0,
                    "height_mm": 36.0,
                    "quantity": 5,
                    "bom": [
                        {
                            "comment": "ESP32-S3-WROOM",
                            "designator": "U1",
                            "footprint": "ESP32-S3",
                            "lcsc_part": "C2913202",
                            "has_rf": True,
                            "hs_code": "8542.31",
                        }
                    ],
                    "cpl": [{"designator": "U1", "mid_x_mm": 24.0, "mid_y_mm": 18.0, "layer": "Top", "rotation_deg": 0}],
                },
                root,
                order_id="JLC-TEST-001",
            )
            self.assertTrue(pack["ok"])
            pack_dir = root / "FAB_PACKS" / "JLC-TEST-001"
            self.assertTrue((pack_dir / "bom_jlc.csv").is_file())
            self.assertTrue((pack_dir / "cpl_jlc.csv").is_file())
            self.assertTrue((pack_dir / "dfm_report.json").is_file())
            self.assertTrue((pack_dir / "manifest.json").is_file())
            self.assertIn("C2913202", (pack_dir / "bom_jlc.csv").read_text(encoding="utf-8"))
            self.assertIsNotNone(pack["linked_work_order"])
            self.assertTrue(pack["linked_work_order"]["magic_url"].startswith("http://127.0.0.1:8765/rwc/wo?"))

    def test_digikey_mouser_offline_and_live_loopback(self) -> None:
        # Offline BOM validation when keys absent
        saved = {k: os.environ.pop(k, None) for k in ("MOUSER_API_KEY", "DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET")}
        try:
            off = fab.lookup_parts_digikey_mouser(
                [{"mpn": "STM32G431CBU6", "quantity": 2, "hs_code": "8542.31"}],
                offline=True,
            )
            self.assertTrue(off["ok"])
            self.assertFalse(off["live_queried"])
            self.assertEqual(len(off["parts_validated"]), 1)

            # Live loopback HTTP Mouser test
            class _Handler(http.server.BaseHTTPRequestHandler):
                def log_message(self, fmt: str, *args: Any) -> None:
                    return

                def do_POST(self) -> None:  # noqa: N802
                    length = int(self.headers.get("Content-Length", "0"))
                    _ = self.rfile.read(length)
                    payload = {
                        "SearchResults": {
                            "Parts": [
                                {
                                    "MouserPartNumber": "511-STM32G431CBU6",
                                    "AvailabilityInStock": "4120 In Stock",
                                    "PriceBreaks": [{"Quantity": 1, "Price": "$3.45"}],
                                }
                            ]
                        }
                    }
                    body = json.dumps(payload).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                os.environ["MOUSER_API_KEY"] = "test-loopback-key"
                os.environ["MOUSER_API_BASE"] = f"http://127.0.0.1:{srv.server_port}/api/v1"
                live = fab.lookup_parts_digikey_mouser(
                    [{"mpn": "STM32G431CBU6", "quantity": 2, "hs_code": "8542.31"}],
                    provider="mouser",
                )
                self.assertTrue(live["ok"])
                self.assertTrue(live["live_queried"])
                self.assertEqual(live["estimated_total_usd"], "6.90")
                self.assertEqual(live["results"][0]["in_stock"], 4120)
            finally:
                srv.shutdown()
                srv.server_close()
                os.environ.pop("MOUSER_API_BASE", None)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_human_wo_soul_budget_lock_magic_token_and_ttl_requeue(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            # 1) Unbound budget fails closed on paid bounty
            _seed_runtime(root, bind_budget=False)
            with self.assertRaises(fab.FabError) as ctx:
                fab.dispatch_human_work_order(
                    {
                        "title": "Paid caliper check",
                        "instructions": "Measure X/Y/Z",
                        "executor_tier": "H1_trusted",
                        "bounty": "15.00",
                        "skip_webhook": True,
                    },
                    root,
                )
            self.assertEqual(ctx.exception.code, "BUDGET_GUARD_DENIED")

            # 2) Bound budget reserves tx_id atomically in WORLD_STATE.json
            _seed_runtime(root, bind_budget=True, single_limit="25.00", daily_limit="50.00")
            res = fab.dispatch_human_work_order(
                {
                    "work_order_id": "WO-PAID-001",
                    "title": "Paid H1 bench inspection",
                    "instructions": "Photo part on A4 mat with nonce",
                    "executor_tier": "H1_trusted",
                    "bounty": "12.50",
                    "claim_ttl_s": 600,
                    "skip_webhook": True,
                },
                root,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["budget_guard"]["allowed"])
            ws = json.loads((root / "WORLD_STATE.json").read_text(encoding="utf-8"))
            self.assertIn("tx-wo-paid-001", ws["budget"]["reserved_txs"])

            # 3) Magic token verification (valid vs mismatch)
            token = res["magic_url"].split("token=")[1]
            v_ok = fab.verify_work_order_magic_token(root, "WO-PAID-001", token)
            self.assertTrue(v_ok["valid"])
            self.assertEqual(v_ok["nonce"], res["challenge_nonce"])
            v_bad = fab.verify_work_order_magic_token(root, "WO-PAID-001", "wrong-token")
            self.assertFalse(v_bad["valid"])
            self.assertEqual(v_bad["code"], "TOKEN_MISMATCH")

            # 4) Claim & auto-requeue after claim_ttl_s expires
            claimed = fab.claim_work_order(root, "WO-PAID-001", "maker-sz-01")
            self.assertEqual(claimed["lifecycle_state"], "CLAIMED")
            future = fab.utc_now() + dt.timedelta(seconds=900)
            inspected = fab.inspect_work_order_lifecycle(root, work_order_id="WO-PAID-001", requeue_expired=True, now_override=future)
            self.assertEqual(inspected["requeued"], ["WO-PAID-001"])
            self.assertEqual(inspected["items"][0]["lifecycle_state"], "DISPATCHED")

    def test_consolidation_hub_hazmat_lane_split_and_qc_wo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _seed_runtime(root)
            plan = fab.plan_consolidation_hub(
                {
                    "destination_country": "US",
                    "hub_provider": "cn_consolidation_hub",
                    "sub_orders": [
                        {"name": "JLC PCB 5pcs", "supplier": "jlc_ecosystem", "mass_g": 80, "hs_code": "8534.00"},
                        {"name": "JLC3DP Shell", "supplier": "jlc_ecosystem", "mass_g": 120, "hs_code": "3926.90"},
                        {"name": "Servo BLDC", "supplier": "1688", "mass_g": 240, "has_magnet": True, "hs_code": "8501.10"},
                        {"name": "LiPo 2S Pack", "supplier": "1688", "mass_g": 150, "has_battery": True, "hs_code": "8507.60"},
                    ],
                },
                runtime_dir=root,
                emit_hub_qc_wo=True,
            )
            self.assertTrue(plan["ok"])
            lanes = {p["shipping_channel"] for p in plan["parcel_splits"]}
            self.assertEqual(lanes, {"general_air", "special_magnet_air", "special_battery_air"})
            self.assertGreater(float(plan["cost_summary_usd"]["estimated_savings"]), 0.0)
            self.assertIsNotNone(plan["hub_qc_work_order"])
            self.assertEqual(plan["hub_qc_work_order"]["executor_tier"], "H1_trusted")

    def test_aruco_mat_svg_and_bridge(self) -> None:
        svg = aruco_bridge.generate_a4_mat_svg()
        self.assertIn('width="210mm" height="297mm"', svg)
        for mid in range(4):
            self.assertIn(f'data-marker-id="{mid}"', svg)
        cmp_res = aruco_bridge.evaluate_cv_against_criteria(
            [22.38, 32.18, 5.8],
            {
                "overall_x_width_mm": {"pass_range_mm": [22.15, 22.65]},
                "overall_y_length_mm": {"pass_range_mm": [31.95, 32.45]},
            },
        )
        self.assertTrue(cmp_res["all_matched_in_range"])
        self.assertEqual(len(cmp_res["matched_fields"]), 2)
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "mat.jpg"
            p.write_bytes(b"\xff\xd8\xff\xe0TEST\xff\xd9")
            with self.assertRaises(ValueError):
                aruco_bridge.measure_work_order_photo(p, ruler_verified_mm=95.0)
            res = aruco_bridge.measure_work_order_photo(p, ruler_verified_mm=100.0)
            self.assertTrue(res["ok"])

    def test_mcp_stdio_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _seed_runtime(root)
            msgs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "fab_list_adapters", "arguments": {}}},
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "fab_dfm_check",
                        "arguments": {"adapter": "jlc_ecosystem", "process": "jlc_cnc", "dimensions_mm": [45, 30, 10], "quantity": 2},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "fab_dispatch_human_wo",
                        "arguments": {
                            "title": "Calibrate fit coupon",
                            "instructions": "Measure X/Y/Z and snap photo with nonce",
                            "executor_tier": "H0_owner",
                            "skip_webhook": True,
                        },
                    },
                },
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "fab_wo_status", "arguments": {}}},
            ]
            proc = subprocess.run(
                [sys.executable, "-B", str(HERE / "rwc_fab_mcp.py"), "--root", str(root)],
                input="\n".join(json.dumps(m) for m in msgs) + "\n",
                text=True,
                capture_output=True,
                timeout=15,
                check=True,
            )
            responses = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
            self.assertEqual(len(responses), 6)
            self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "rwc-fab")
            self.assertEqual(len(responses[1]["result"]["tools"]), 9)
            adapters_payload = json.loads(responses[2]["result"]["content"][0]["text"])
            self.assertEqual(len(adapters_payload["adapters"]), 5)
            dfm_payload = json.loads(responses[3]["result"]["content"][0]["text"])
            self.assertTrue(dfm_payload["dfm"]["dfm_passed"])
            wo_payload = json.loads(responses[4]["result"]["content"][0]["text"])
            self.assertTrue(wo_payload["ok"])
            self.assertIn("/rwc/wo?", wo_payload["magic_url"])
            status_payload = json.loads(responses[5]["result"]["content"][0]["text"])
            self.assertEqual(status_payload["count"], 1)
            # Ensure zero local home paths leaked
            self.assertNotIn("/" + "Users/", proc.stdout)
            _ = soul

    def test_security_hardening_regressions(self) -> None:
        # 1) Strict bool rejects string "false" on >48V licensed_electrician_cert
        with self.assertRaises(fab.FabError) as bctx:
            fab.validate_safety_and_compliance(
                title="49V Bench", voltage_v=49.0, licensed_electrician_cert="false"  # type: ignore[arg-type]
            )
        self.assertEqual(bctx.exception.code, "INVALID_BOOL")

        # 2) Negative mass / non-finite dimensions rejected in DFM
        with self.assertRaises(fab.FabError) as nctx:
            fab.bambu_local_dfm_and_quote({"dimensions_mm": [30, 40, 15], "estimated_mass_g": -4.0})
        self.assertEqual(nctx.exception.code, "INVALID_NUMBER")

        # 3) Composite battery + magnet item routes to dedicated review lane
        comp_plan = fab.plan_consolidation_hub(
            {
                "destination_country": "US",
                "sub_orders": [
                    {
                        "name": "Smart Mag-Battery Module",
                        "supplier": "1688",
                        "mass_g": 120,
                        "has_battery": True,
                        "has_magnet": True,
                        "hs_code": "8507.60",
                    }
                ],
            }
        )
        self.assertEqual(comp_plan["parcel_splits"][0]["shipping_channel"], "special_battery_and_magnet_review")

        # 4) ArUco 1-to-1 orientation pairing rejects 40x80mm against 39-41 x 39-41 criteria
        aruco_bad = aruco_bridge.evaluate_cv_against_criteria(
            [40.0, 80.0, 5.0],
            {
                "overall_x_width_mm": {"pass_range_mm": [39.0, 41.0]},
                "overall_y_length_mm": {"pass_range_mm": [39.0, 41.0]},
                "center_pilot_hole_diameter_mm": {"pass_range_mm": [5.8, 6.4]},
            },
        )
        self.assertFalse(aruco_bad["all_matched_in_range"])
        self.assertNotIn("center_pilot_hole_diameter_mm", aruco_bad["matched_fields"])

        # 5) Mouser comma stock ("1,234 In Stock") & sub-cent unit price ($0.004 * 1000 = $4.00)
        class _SubCentHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                body = json.dumps(
                    {
                        "SearchResults": {
                            "Parts": [
                                {
                                    "MouserPartNumber": "RES-0402-10K",
                                    "AvailabilityInStock": "1,234 In Stock",
                                    "PriceBreaks": [{"Quantity": 1, "Price": "$0.004"}],
                                }
                            ]
                        }
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _SubCentHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        saved_key = os.environ.get("MOUSER_API_KEY")
        saved_base = os.environ.get("MOUSER_API_BASE")
        try:
            os.environ["MOUSER_API_KEY"] = "test-subcent-key"
            os.environ["MOUSER_API_BASE"] = f"http://127.0.0.1:{srv.server_port}/api/v1"
            sub_res = fab.lookup_parts_digikey_mouser([{"mpn": "RC0402FR-0710KL", "quantity": 1000}], provider="mouser")
            self.assertEqual(sub_res["results"][0]["in_stock"], 1234)
            self.assertEqual(sub_res["estimated_total_usd"], "4.00")
        finally:
            srv.shutdown()
            srv.server_close()
            if saved_key is None:
                os.environ.pop("MOUSER_API_KEY", None)
            else:
                os.environ["MOUSER_API_KEY"] = saved_key
            if saved_base is None:
                os.environ.pop("MOUSER_API_BASE", None)
            else:
                os.environ["MOUSER_API_BASE"] = saved_base

        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            _seed_runtime(root, bind_budget=True, single_limit="25.00", daily_limit="50.00")

            # 6) CSV formula injection neutralized in JLC ORDER_PACK
            pack = fab.create_jlc_order_pack(
                {
                    "title": "Formula Guard Test",
                    "process": "pcb_smt",
                    "layers": 2,
                    "width_mm": 40.0,
                    "height_mm": 30.0,
                    "quantity": 5,
                    "bom": [{"comment": "=CMD|'/C calc'!A0", "designator": "+U1", "footprint": "QFN", "lcsc_part": "C2913202"}],
                },
                root,
                order_id="JLC-CSV-SAFE",
                emit_checkout_wo=False,
            )
            self.assertTrue(pack["ok"])
            csv_text = (root / "FAB_PACKS" / "JLC-CSV-SAFE" / "bom_jlc.csv").read_text(encoding="utf-8")
            self.assertIn("'=CMD", csv_text)
            self.assertIn("'+U1", csv_text)

            # 7) Read-only quote on paid human_wo succeeds without mutating reserved_txs
            quote_paid = fab.unified_quote(
                {"adapter": "human_wo", "title": "Quote Paid", "instructions": "Inspect", "bounty": "10.00"},
                runtime_dir=root,
            )
            self.assertTrue(quote_paid["ok"])
            ws_after_quote = json.loads((root / "WORLD_STATE.json").read_text(encoding="utf-8"))
            self.assertEqual(ws_after_quote["budget"]["reserved_txs"], {})

            # 8) Non-USD currency rejected; duplicate work_order_id rejected
            with self.assertRaises(fab.FabError) as cctx:
                fab.dispatch_human_work_order(
                    {"work_order_id": "WO-EUR-1", "title": "EUR", "instructions": "Check", "bounty": "5.00", "currency": "EUR", "skip_webhook": True},
                    root,
                )
            self.assertEqual(cctx.exception.code, "UNSUPPORTED_CURRENCY")

            first = fab.dispatch_human_work_order(
                {"work_order_id": "WO-DUP-1", "title": "First", "instructions": "Check", "bounty": "5.00", "skip_webhook": True},
                root,
            )
            self.assertTrue(first["ok"])
            with self.assertRaises(fab.FabError) as dctx:
                fab.dispatch_human_work_order(
                    {"work_order_id": "WO-DUP-1", "title": "Overwrite", "instructions": "Check", "bounty": "0.00", "skip_webhook": True},
                    root,
                )
            self.assertEqual(dctx.exception.code, "WORK_ORDER_EXISTS")

            # 9) Requeue expired WO revokes magic token and rotates challenge nonce
            tok_before = first["magic_url"].split("token=")[1]
            nonce_before = first["challenge_nonce"]
            fab.claim_work_order(root, "WO-DUP-1", "maker-01")
            future = fab.utc_now() + dt.timedelta(seconds=3600)
            fab.inspect_work_order_lifecycle(root, work_order_id="WO-DUP-1", requeue_expired=True, now_override=future)
            self.assertFalse(fab.verify_work_order_magic_token(root, "WO-DUP-1", tok_before)["valid"])
            wo_requeued = json.loads((root / "WORK_ORDERS" / "WO-DUP-1.json").read_text(encoding="utf-8"))
            self.assertNotEqual(wo_requeued["verification_challenge"]["nonce"], nonce_before)

            # 10) E-STOP active blocks BOTH zero-bounty and paid human work orders
            ws_doc = json.loads((root / "WORLD_STATE.json").read_text(encoding="utf-8"))
            ws_doc["safety_limits"]["estop_active"] = True
            (root / "WORLD_STATE.json").write_text(json.dumps(ws_doc, indent=2), encoding="utf-8")
            for bounty_val, wid in (("0.00", "WO-ESTOP-ZERO"), ("5.00", "WO-ESTOP-PAID")):
                with self.assertRaises(fab.FabError) as ectx:
                    fab.dispatch_human_work_order(
                        {"work_order_id": wid, "title": "Blocked", "instructions": "Check", "bounty": bounty_val, "skip_webhook": True},
                        root,
                    )
                self.assertEqual(ectx.exception.code, "WORK_ORDER_GUARD_DENIED")

            # 11) MCP enforces schema (rejects unknown webhook_url) & propagates DFM compliance block to isError
            mcp_msgs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "fab_dispatch_human_wo",
                        "arguments": {"title": "SSRF", "instructions": "Test", "webhook_url": "http://169.254.169.254/"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "fab_dfm_check",
                        "arguments": {"adapter": "jlc_ecosystem", "process": "pcb_smt", "voltage_v": 220.0},
                    },
                },
            ]
            proc = subprocess.run(
                [sys.executable, "-B", str(HERE / "rwc_fab_mcp.py"), "--root", str(root)],
                input="\n".join(json.dumps(m) for m in mcp_msgs) + "\n",
                text=True,
                capture_output=True,
                timeout=15,
                check=True,
            )
            resps = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
            self.assertTrue(resps[1]["result"]["isError"])
            self.assertEqual(json.loads(resps[1]["result"]["content"][0]["text"])["code"], "UNKNOWN_ARGS")
            self.assertTrue(resps[2]["result"]["isError"])
            self.assertFalse(json.loads(resps[2]["result"]["content"][0]["text"])["ok"])


if __name__ == "__main__":
    unittest.main()
