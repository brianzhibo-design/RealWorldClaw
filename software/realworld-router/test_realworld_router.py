#!/usr/bin/env python3
"""Unit and mocked-live-API tests for RealWorld Router (15 providers, 4 strategies, failover & MCP)."""
from __future__ import annotations

import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from credentials import clear_router_credentials, get_credentials_status, save_router_credentials  # noqa: E402
from router import RealWorldRouter  # noqa: E402


class TestRealWorldRouter(unittest.TestCase):
    def test_catalog_contains_15_providers_across_4_domains(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = RealWorldRouter(router_env_path=pathlib.Path(td) / "router.env", fab_env_path=pathlib.Path(td) / "fab.env")
            res = router.list_providers()
            self.assertTrue(res["ok"])
            self.assertEqual(res["count"], 15)
            domains = {p["domain"] for p in res["providers"]}
            self.assertEqual(domains, {"pcb_pcba", "mech_3dp_cnc", "parts_bom", "logistics_human"})

    def test_credentials_atomic_0600_and_never_echoes_secret(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_file = pathlib.Path(td) / "router.env"
            st = save_router_credentials(
                {"MOUSER_API_KEY": "secret-mouser-123", "NEXAR_CLIENT_ID": "nx-id", "NEXAR_CLIENT_SECRET": "nx-sec"},
                router_env_path=env_file,
            )
            self.assertTrue(st["providers"]["mouser"]["configured"])
            self.assertTrue(st["providers"]["nexar_octopart"]["configured"])
            self.assertNotIn("secret-mouser-123", json.dumps(st))
            self.assertEqual(stat.S_IMODE(os.stat(env_file).st_mode), 0o600)

            cleared = clear_router_credentials(router_env_path=env_file)
            self.assertFalse(cleared["providers"]["mouser"]["configured"])
            self.assertEqual(get_credentials_status(router_env_path=env_file, fab_env_path=pathlib.Path(td) / "missing.env")["live_providers_configured"], 0)

    def test_routing_strategies_cheapest_vs_local_first_on_pcb_and_3dp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = RealWorldRouter(router_env_path=pathlib.Path(td) / "router.env", fab_env_path=pathlib.Path(td) / "fab.env")

            # PCB bare board to US: cheapest picks JLCPCB/PCBWay (CN), local_first picks US domestic OSH Park / MacroFab
            pcb_req = {"process": "pcb_bare", "layers": 2, "width_mm": 54, "height_mm": 38, "quantity": 5, "destination_country": "US"}
            cheap_pcb = router.route_job(pcb_req, strategy="cheapest")
            self.assertTrue(cheap_pcb["ok"])
            self.assertEqual(len(cheap_pcb["ranked_candidates"]), 4)
            self.assertIn(cheap_pcb["selected"]["provider_id"], ("jlcpcb", "pcbway", "oshpark"))

            local_pcb = router.route_job(pcb_req, strategy="local_first")
            self.assertEqual(local_pcb["selected"]["region"], "US")

            # 3D print FDM: local_first & cheapest both choose bambu_local ($0 external spend, 1 day)
            fdm_req = {"process": "3dp_fdm", "dimensions_mm": [64, 46, 28], "material": "PLA", "quantity": 1, "destination_country": "US"}
            fdm_res = router.route_job(fdm_req, strategy="balanced")
            self.assertTrue(fdm_res["ok"])
            self.assertEqual(fdm_res["selected"]["provider_id"], "bambu_local")
            self.assertEqual(fdm_res["selected"]["quote_source"], "local_edge")

            # Oversized 300mm FDM skips bambu_local (256mm cap) and automatically fails over to craftcloud!
            big_fdm = router.route_job({"process": "3dp_fdm", "dimensions_mm": [300, 120, 40], "quantity": 1}, strategy="local_first")
            self.assertTrue(big_fdm["ok"])
            self.assertEqual(big_fdm["selected"]["provider_id"], "craftcloud")
            self.assertTrue(any(s["provider_id"] == "bambu_local" for s in big_fdm["skipped_candidates"]))

    def test_mocked_live_apis_nexar_mouser_digikey_pcbway_craftcloud_and_failover(self) -> None:
        calls: list[str] = []

        def fake_http(url: str, *, method: str = "GET", headers: dict[str, str] | None = None, body: dict[str, Any] | None = None, form_body: dict[str, str] | None = None, timeout_s: float = 10.0) -> dict[str, Any]:
            calls.append(url)
            if "api.mouser.com" in url:
                return {"SearchResults": {"Parts": [{"MouserPartNumber": "356-ESP32S3", "AvailabilityInStock": "420", "PriceBreaks": [{"Quantity": 1, "Price": "$3.80"}]}]}}
            if "api.digikey.com/v1/oauth2/token" in url:
                assert form_body is not None and form_body["grant_type"] == "client_credentials"
                return {"access_token": "dk-tok"}
            if "api.digikey.com/products/v4" in url:
                return {"Product": {"DigiKeyPartNumber": "1965-ESP32S3", "QuantityAvailable": 800, "UnitPrice": 3.45}}
            if "identity.nexar.com/connect/token" in url:
                return {"access_token": "nx-tok"}
            if "api.nexar.com/graphql" in url:
                return {
                    "data": {
                        "supSearchMpn": {
                            "results": [
                                {
                                    "part": {
                                        "mpn": "ESP32-S3-WROOM-1-N16R8",
                                        "sellers": [
                                            {"company": {"name": "Arrow"}, "offers": [{"inventoryLevel": 500, "prices": [{"quantity": 1, "price": 3.10, "currency": "USD"}]}]}
                                        ],
                                    }
                                }
                            ]
                        }
                    }
                }
            if "ips.lcsc.com" in url:
                raise TimeoutError("simulated lcsc timeout for failover check")
            if "api-partner.pcbway.com" in url:
                return {"Price": "12.50", "ShippingPrice": "16.00", "BuildDays": 2, "ShippingDays": 4}
            if "api.craftcloud3d.com/v5/price" in url:
                return {"price_usd": "14.20", "shipping_usd": "6.80", "production_days": 2, "shipping_days": 3}
            return {}

        with tempfile.TemporaryDirectory() as td:
            env_file = pathlib.Path(td) / "router.env"
            save_router_credentials(
                {
                    "MOUSER_API_KEY": "m-key",
                    "DIGIKEY_CLIENT_ID": "dk-id",
                    "DIGIKEY_CLIENT_SECRET": "dk-sec",
                    "NEXAR_CLIENT_ID": "nx-id",
                    "NEXAR_CLIENT_SECRET": "nx-sec",
                    "LCSC_APP_KEY": "lc-k",
                    "LCSC_APP_SECRET": "lc-s",
                    "PCBWAY_API_KEY": "pw-k",
                    "CRAFTCLOUD_API_KEY": "cc-k",
                },
                router_env_path=env_file,
            )
            router = RealWorldRouter(router_env_path=env_file, fab_env_path=pathlib.Path(td) / "none.env", http_client=fake_http)

            # Parts routing queries Mouser, DigiKey, Nexar live, and gracefully degrades LCSC timeout without crashing
            parts_res = router.route_job(
                {"process": "parts_bom", "destination_country": "US", "parts": [{"mpn": "ESP32-S3-WROOM-1-N16R8", "quantity": 2}]},
                strategy="cheapest",
            )
            self.assertTrue(parts_res["ok"])
            by_id = {c["provider_id"]: c for c in parts_res["ranked_candidates"]}
            self.assertEqual(by_id["mouser"]["quote_source"], "live_api")
            self.assertEqual(by_id["digikey"]["quote_source"], "live_api")
            self.assertEqual(by_id["nexar_octopart"]["quote_source"], "live_api")
            self.assertEqual(by_id["nexar_octopart"]["parts_results"][0]["best_seller"], "Arrow")
            self.assertEqual(by_id["lcsc"]["quote_source"], "formula_estimate_pre_api")
            self.assertTrue(any("fallback" in h.lower() for h in by_id["lcsc"]["highlights"]))

            # PCBWay live partner API & Craftcloud live v5 API
            pcb_res = router.route_job({"process": "pcb_bare", "layers": 2, "width_mm": 54, "height_mm": 38, "quantity": 5}, strategy="balanced")
            pcb_by_id = {c["provider_id"]: c for c in pcb_res["ranked_candidates"]}
            self.assertEqual(pcb_by_id["pcbway"]["quote_source"], "live_api")
            self.assertEqual(pcb_by_id["pcbway"]["subtotal_usd"], "12.50")

            cnc_res = router.route_job({"process": "cnc_alu", "dimensions_mm": [64, 46, 28], "quantity": 1}, strategy="fastest")
            cnc_by_id = {c["provider_id"]: c for c in cnc_res["ranked_candidates"]}
            self.assertEqual(cnc_by_id["craftcloud"]["quote_source"], "live_api")
            self.assertEqual(cnc_by_id["craftcloud"]["subtotal_usd"], "14.20")

    def test_safety_gate_blocks_high_voltage_across_all_providers(self) -> None:
        router = RealWorldRouter()
        blocked = router.route_job({"process": "pcb_smt", "voltage_v": 220.0, "width_mm": 50, "height_mm": 50})
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["code"], "SAFETY_POLICY_BLOCKED")
        self.assertEqual(blocked["ranked_candidates"], [])

    def test_mcp_stdio_server_roundtrip(self) -> None:
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "router_list_providers", "arguments": {"domain": "pcb_pcba"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "router_route_job", "arguments": {"process": "cnc_alu", "dimensions_mm": [64, 46, 28], "quantity": 2, "strategy": "cheapest"}}},
        ]
        payload = "".join(json.dumps(r) + "\n" for r in reqs)
        proc = subprocess.run(
            [sys.executable, "-B", str(HERE / "mcp_server.py")],
            input=payload,
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        resps = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(len(resps), 4)
        self.assertEqual(len(resps[1]["result"]["tools"]), 4)
        pcb_list = json.loads(resps[2]["result"]["content"][0]["text"])
        self.assertEqual(pcb_list["count"], 4)
        cnc_route = json.loads(resps[3]["result"]["content"][0]["text"])
        self.assertTrue(cnc_route["ok"])
        self.assertGreaterEqual(len(cnc_route["ranked_candidates"]), 4)


if __name__ == "__main__":
    unittest.main()
