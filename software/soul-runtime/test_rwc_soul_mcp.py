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
        self.assertTrue({"soul_compile", "soul_safety_halt", "soul_check_guard", "metrology_settle", "metrology_compensate"}.issubset(names))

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


if __name__ == "__main__":
    unittest.main()
