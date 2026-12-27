#!/usr/bin/env python3
"""Unit tests for pure-stdlib rwc_soul_mcp.py JSON-RPC 2.0 MCP server."""
from __future__ import annotations

import io
import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rwc_soul_mcp as mcp  # noqa: E402
import test_rwc_metrology as tmet  # noqa: E402


class TestSoulMcpServer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="rwc-soul-mcp-")
        self.root = pathlib.Path(self._tmp.name) / "runtime"
        self.root.mkdir()
        tmet._seed_wo_runtime(self.root)
        self.photo = pathlib.Path(self._tmp.name) / "p.jpg"
        self.photo.write_bytes(b"\xff\xd8\xff\xe0TEST\xff\xd9")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_initialize_injects_m0_m2_instructions_and_tools_work_end_to_end(self) -> None:
        srv = mcp.SoulMcpServer(root=self.root)
        init = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert init is not None
        instr = init["result"]["instructions"]
        self.assertIn("Owner-Only M0", instr)
        self.assertLess(len(instr), 3000)

        tlist = srv.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = {t["name"] for t in tlist["result"]["tools"]}
        self.assertEqual(len(tlist["result"]["tools"]), 10)
        self.assertEqual(names, {
            "soul_compile", "soul_pulse", "soul_lineage", "soul_query_memory", "soul_safety_halt",
            "soul_check_guard", "soul_append_memory", "soul_patch_state",
            "metrology_settle", "metrology_compensate",
        })
        self.assertEqual(init["result"]["serverInfo"]["version"], "0.3.0")

        # Unconditional zero-IO safety_halt works even with root=None
        no_root_srv = mcp.SoulMcpServer(root=None)
        halt = no_root_srv.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "soul_safety_halt", "arguments": {}}})
        self.assertFalse(halt["result"]["isError"])
        self.assertEqual(json.loads(halt["result"]["content"][0]["text"])["code"], "SAFETY_HALT_ALLOWED")

        # Denied physical actuation guard returns isError=True
        act = srv.handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "soul_check_guard", "arguments": {"action": "physical_actuate"}}})
        self.assertTrue(act["result"]["isError"])
        self.assertEqual(json.loads(act["result"]["content"][0]["text"])["code"], "PHYSICAL_ACTUATION_LOCKED")

        # Metrology settle + compensate roundtrip over MCP stdio
        req_lines = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {
                "name": "metrology_settle",
                "arguments": {
                    "work_order": "WO-20261227-001.json",
                    "measurements": {
                        "overall_x_width_mm": 22.34,
                        "overall_y_length_mm": 32.16,
                        "dovetail_stub_z_height_mm": 5.78,
                        "center_pilot_hole_diameter_mm": 6.02,
                        "visual_defects": True,
                    },
                    "photo_paths": [str(self.photo)],
                    "record_memory_id": "pm-mcp-001",
                },
            }}),
            json.dumps({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {
                "name": "metrology_compensate",
                "arguments": {"printer_model": "Bambu Lab P2S", "material": "PLA", "axis": "inner_hole_mm", "nominal_mm": 6.20},
            }}),
        ]) + "\n"
        out = io.StringIO()
        srv.serve_stdio(io.StringIO(req_lines), out)
        resps = [json.loads(ln) for ln in out.getvalue().splitlines() if ln.strip()]
        self.assertEqual(len(resps), 2)
        self.assertFalse(resps[0]["result"]["isError"])
        comp = json.loads(resps[1]["result"]["content"][0]["text"])
        self.assertTrue(comp["calibrated"])
        self.assertEqual(comp["compensated_cad_mm"], 6.38)

    def test_soul_pulse_and_soul_lineage_mcp_lifecycle(self) -> None:
        srv = mcp.SoulMcpServer(root=self.root)

        # Initial state has in_progress WO-20261227-001 with pre-registered criteria -> P1_ACCEPTANCE await_human_metrology
        lin_resp = srv.handle_message({"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "soul_lineage", "arguments": {}}})
        self.assertIsNotNone(lin_resp)
        self.assertFalse(lin_resp["result"]["isError"])
        lin = json.loads(lin_resp["result"]["content"][0]["text"])
        self.assertEqual(lin["instance_id"], "metrology-test")
        self.assertEqual(len(lin["m0_sha256"]), 64)
        self.assertEqual(len(lin["lineage_digest"]), 16)
        self.assertEqual(lin["open_work_orders"], 1)
        self.assertFalse(lin["estop_active"])

        pulse_resp = srv.handle_message({"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "soul_pulse", "arguments": {}}})
        self.assertIsNotNone(pulse_resp)
        self.assertFalse(pulse_resp["result"]["isError"])
        p1 = json.loads(pulse_resp["result"]["content"][0]["text"])
        self.assertEqual(p1["priority"], "P1_ACCEPTANCE")
        self.assertEqual(p1["action_kind"], "await_human_metrology")
        self.assertEqual(p1["target_id"], "wo-20261227-001")
        self.assertTrue(p1["requires_human"])
        self.assertEqual(p1["lineage_id"], lin["lineage_digest"])
        self.assertLess(p1["compiled_chars"], 3000)

        # Settle WO via metrology_settle, then re-pulse & re-lineage over stdio
        req_lines = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {
                "name": "metrology_settle",
                "arguments": {
                    "work_order": "WO-20261227-001.json",
                    "measurements": {
                        "overall_x_width_mm": 22.34,
                        "overall_y_length_mm": 32.16,
                        "dovetail_stub_z_height_mm": 5.78,
                        "center_pilot_hole_diameter_mm": 6.02,
                        "visual_defects": True,
                    },
                    "photo_paths": [str(self.photo)],
                    "record_memory_id": "pm-mcp-pulse-01",
                },
            }}),
            json.dumps({"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "soul_pulse", "arguments": {}}}),
            json.dumps({"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "soul_lineage", "arguments": {}}}),
            json.dumps({"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": {
                "name": "soul_patch_state",
                "arguments": {"goal_id": "G2", "status": "completed", "evidence": "wo-20261227-001 bore 6.02mm sha256:abcdef12"},
            }}),
            json.dumps({"jsonrpc": "2.0", "id": 16, "method": "tools/call", "params": {"name": "soul_pulse", "arguments": {}}}),
        ]) + "\n"
        out = io.StringIO()
        srv.serve_stdio(io.StringIO(req_lines), out)
        resps = [json.loads(ln) for ln in out.getvalue().splitlines() if ln.strip()]
        self.assertEqual(len(resps), 5)
        self.assertFalse(resps[0]["result"]["isError"])

        p2 = json.loads(resps[1]["result"]["content"][0]["text"])
        self.assertEqual(p2["priority"], "P2_GOAL_GAP")
        self.assertEqual(p2["action_kind"], "issue_human_work_order")
        self.assertEqual(p2["target_id"], "G2")
        self.assertTrue(p2["requires_human"])

        lin2 = json.loads(resps[2]["result"]["content"][0]["text"])
        self.assertEqual(lin2["lineage_digest"], lin["lineage_digest"])
        self.assertEqual(lin2["open_work_orders"], 0)
        self.assertEqual(lin2["active_memories"], 1)

        p_done = json.loads(resps[4]["result"]["content"][0]["text"])
        self.assertEqual(p_done["priority"], "IDLE_COMPLETE")
        self.assertEqual(p_done["action_kind"], "complete")
        self.assertIsNone(p_done["target_id"])
        self.assertEqual(p_done["open_units"], 0)

        # Toggle estop_active -> P0_SAFETY safety_halt
        w = json.loads((self.root / "WORLD_STATE.json").read_text(encoding="utf-8"))
        w["safety_limits"]["estop_active"] = True
        (self.root / "WORLD_STATE.json").write_text(json.dumps(w), encoding="utf-8")
        p_stop = srv.handle_message({"jsonrpc": "2.0", "id": 17, "method": "tools/call", "params": {"name": "soul_pulse", "arguments": {}}})
        self.assertFalse(p_stop["result"]["isError"])
        p_stop_data = json.loads(p_stop["result"]["content"][0]["text"])
        self.assertEqual(p_stop_data["priority"], "P0_SAFETY")
        self.assertEqual(p_stop_data["action_kind"], "safety_halt")
        self.assertTrue(p_stop_data["requires_human"])

        # Unexpected arguments rejected cleanly
        bad_arg = srv.handle_message({"jsonrpc": "2.0", "id": 18, "method": "tools/call", "params": {"name": "soul_pulse", "arguments": {"unexpected": 1}}})
        self.assertTrue(bad_arg["result"]["isError"])
        self.assertEqual(json.loads(bad_arg["result"]["content"][0]["text"])["error"], "INVALID_ARGS")

        # Missing root returns structured error
        no_root = mcp.SoulMcpServer(root=None)
        miss = no_root.handle_message({"jsonrpc": "2.0", "id": 19, "method": "tools/call", "params": {"name": "soul_lineage", "arguments": {}}})
        self.assertTrue(miss["result"]["isError"])
        self.assertEqual(json.loads(miss["result"]["content"][0]["text"])["error"], "MISSING_ROOT")

    def test_soul_query_memory_mcp_tool(self) -> None:
        srv = mcp.SoulMcpServer(root=self.root)
        # Seed records via MCP soul_append_memory (including supersession) and query over stdio
        req_lines = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 30, "method": "tools/call", "params": {
                "name": "soul_append_memory",
                "arguments": {
                    "id": "pm-q-1",
                    "kind": "fact",
                    "claim": "Baseline bore diameter 5.90mm on P2S",
                    "evidence": "wo-20261227-001 bore 5.90mm sha256:111111",
                    "tags": ["metrology", "bore"],
                },
            }}),
            json.dumps({"jsonrpc": "2.0", "id": 31, "method": "tools/call", "params": {
                "name": "soul_append_memory",
                "arguments": {
                    "id": "pm-q-2",
                    "kind": "acceptance",
                    "claim": "Calibrated bore diameter 6.02mm with +0.18mm CAD offset",
                    "evidence": "wo-20261227-001 bore 6.02mm sha256:222222",
                    "tags": ["metrology", "cad"],
                    "supersedes": "pm-q-1",
                },
            }}),
            json.dumps({"jsonrpc": "2.0", "id": 32, "method": "tools/call", "params": {
                "name": "soul_append_memory",
                "arguments": {
                    "id": "pm-q-3",
                    "kind": "constraint",
                    "claim": "Thermal envelope stays below 260C nozzle and 100C bed",
                    "evidence": "Policy section 5.1 date=2026-12-27",
                    "tags": ["safety", "thermal"],
                },
            }}),
            json.dumps({"jsonrpc": "2.0", "id": 33, "method": "tools/call", "params": {
                "name": "soul_query_memory",
                "arguments": {"query": "bore offset", "tags": ["metrology"], "limit": 5},
            }}),
            json.dumps({"jsonrpc": "2.0", "id": 34, "method": "tools/call", "params": {
                "name": "soul_query_memory",
                "arguments": {"query": "bore", "include_superseded": True, "limit": 5},
            }}),
            json.dumps({"jsonrpc": "2.0", "id": 35, "method": "tools/call", "params": {
                "name": "soul_query_memory",
                "arguments": {"kind": "constraint", "limit": 1},
            }}),
        ]) + "\n"
        out = io.StringIO()
        srv.serve_stdio(io.StringIO(req_lines), out)
        resps = [json.loads(ln) for ln in out.getvalue().splitlines() if ln.strip()]
        self.assertEqual(len(resps), 6)
        for r in resps:
            self.assertFalse(r["result"]["isError"], r)

        q1 = json.loads(resps[3]["result"]["content"][0]["text"])
        self.assertEqual(q1["total_active"], 2)
        self.assertEqual(q1["matched"], 1)
        self.assertEqual(q1["results"][0]["id"], "pm-q-2")

        q2 = json.loads(resps[4]["result"]["content"][0]["text"])
        self.assertEqual(q2["total_active"], 2)
        self.assertEqual(q2["matched"], 2)
        self.assertEqual([r["id"] for r in q2["results"]], ["pm-q-2", "pm-q-1"])

        q3 = json.loads(resps[5]["result"]["content"][0]["text"])
        self.assertEqual(q3["matched"], 1)
        self.assertEqual(q3["results"][0]["id"], "pm-q-3")

        # Validation error handling: out-of-bounds limit, invalid kind, unexpected arg, missing root
        bad_limit = srv.handle_message({"jsonrpc": "2.0", "id": 36, "method": "tools/call", "params": {
            "name": "soul_query_memory", "arguments": {"limit": 0},
        }})
        self.assertTrue(bad_limit["result"]["isError"])
        self.assertEqual(json.loads(bad_limit["result"]["content"][0]["text"])["error"], "INVALID_ARGS")

        bad_kind = srv.handle_message({"jsonrpc": "2.0", "id": 37, "method": "tools/call", "params": {
            "name": "soul_query_memory", "arguments": {"kind": "bogus"},
        }})
        self.assertTrue(bad_kind["result"]["isError"])
        self.assertEqual(json.loads(bad_kind["result"]["content"][0]["text"])["error"], "INVALID_KIND")

        bad_arg = srv.handle_message({"jsonrpc": "2.0", "id": 38, "method": "tools/call", "params": {
            "name": "soul_query_memory", "arguments": {"extra": 1},
        }})
        self.assertTrue(bad_arg["result"]["isError"])
        self.assertEqual(json.loads(bad_arg["result"]["content"][0]["text"])["error"], "INVALID_ARGS")

        no_root = mcp.SoulMcpServer(root=None)
        miss = no_root.handle_message({"jsonrpc": "2.0", "id": 39, "method": "tools/call", "params": {
            "name": "soul_query_memory", "arguments": {"query": "bore"},
        }})
        self.assertTrue(miss["result"]["isError"])
        self.assertEqual(json.loads(miss["result"]["content"][0]["text"])["error"], "MISSING_ROOT")


if __name__ == "__main__":
    unittest.main()
