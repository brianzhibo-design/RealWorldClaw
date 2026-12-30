#!/usr/bin/env python3
"""Unit, plugin-registry, assembly-orchestrator, circuit-breaker, and MCP tests for RealWorld Router (RWRP v1)."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import pathlib
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from decimal import Decimal
from email.message import Message
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from credentials import clear_router_credentials, get_credentials_status, save_router_credentials  # noqa: E402
from order_lifecycle import (  # noqa: E402
    InvalidTransitionError,
    OrderLifecycleStore,
    SpendGateError,
    resolve_order_db_path,
    verify_order_audit_chain,
)
from plugin_registry import (  # noqa: E402
    PLUGIN_MANIFEST_SCHEMA,
    PluginValidationError,
    clear_plugin_manifests,
    load_plugin_manifests,
    register_provider_manifest,
    validate_endpoint_url,
)
from quote_cache import (  # noqa: E402
    DEFAULT_DOMAIN_TTLS,
    QuoteCache,
    compute_cache_key,
    resolve_cache_db_path,
)
from router import (  # noqa: E402
    NODE0_FULL_ASSEMBLY_PRESET,
    RealWorldRouter,
    plan_assembly,
    probe_providers,
)


def _valid_cnc_plugin_manifest(provider_id: str = "acme_micro_cnc") -> dict[str, Any]:
    return {
        "schema": PLUGIN_MANIFEST_SCHEMA,
        "id": provider_id,
        "display_name": "Acme Micro CNC (Community Plugin)",
        "domain": "mech_3dp_cnc",
        "mode": "ORDER_PACK",
        "region": "US",
        "supported_processes": ["cnc_alu"],
        "max_voltage_v": 48.0,
        "envelope_mm": [200.0, 200.0, 80.0],
        "pricing_model": {
            "currency": "USD",
            "setup_fee_usd": "4.00",
            "unit_base_usd": "3.00",
            "per_cm3_usd": 0.05,
            "build_days": 2,
            "domestic_shipping_usd": "3.50",
            "domestic_shipping_days": 1,
            "intl_shipping_usd": "14.00",
            "intl_shipping_days": 4,
        },
        "portal_url": "https://acme-micro-cnc.example/quote",
        "notes": "Community low-cost 3-axis aluminum CNC plugin.",
    }


class TestRealWorldRouter(unittest.TestCase):
    def setUp(self) -> None:
        clear_plugin_manifests()
        self._test_db_dir = tempfile.TemporaryDirectory()
        self._prev_cache_db = os.environ.get("RWC_ROUTER_CACHE_DB")
        self._prev_order_db = os.environ.get("RWC_ROUTER_ORDER_DB")
        os.environ["RWC_ROUTER_CACHE_DB"] = str(pathlib.Path(self._test_db_dir.name) / "cache.db")
        os.environ["RWC_ROUTER_ORDER_DB"] = str(pathlib.Path(self._test_db_dir.name) / "orders.db")

    def tearDown(self) -> None:
        clear_plugin_manifests()
        if self._prev_cache_db is None:
            os.environ.pop("RWC_ROUTER_CACHE_DB", None)
        else:
            os.environ["RWC_ROUTER_CACHE_DB"] = self._prev_cache_db
        if self._prev_order_db is None:
            os.environ.pop("RWC_ROUTER_ORDER_DB", None)
        else:
            os.environ["RWC_ROUTER_ORDER_DB"] = self._prev_order_db
        self._test_db_dir.cleanup()

    def test_catalog_contains_15_providers_across_4_domains(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = RealWorldRouter(
                router_env_path=pathlib.Path(td) / "router.env",
                fab_env_path=pathlib.Path(td) / "fab.env",
                plugins_dir=pathlib.Path(td) / "plugins",
            )
            res = router.list_providers()
            self.assertTrue(res["ok"])
            self.assertEqual(res["count"], 15)
            self.assertEqual(res["builtin_count"], 15)
            self.assertEqual(res["plugin_count"], 0)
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
            self.assertEqual(
                get_credentials_status(router_env_path=env_file, fab_env_path=pathlib.Path(td) / "missing.env")["live_providers_configured"],
                0,
            )

    def test_routing_strategies_cheapest_vs_local_first_on_pcb_and_3dp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = RealWorldRouter(
                router_env_path=pathlib.Path(td) / "router.env",
                fab_env_path=pathlib.Path(td) / "fab.env",
                plugins_dir=pathlib.Path(td) / "plugins",
            )

            pcb_req = {"process": "pcb_bare", "layers": 2, "width_mm": 54, "height_mm": 38, "quantity": 5, "destination_country": "US"}
            cheap_pcb = router.route_job(pcb_req, strategy="cheapest")
            self.assertTrue(cheap_pcb["ok"])
            self.assertEqual(len(cheap_pcb["ranked_candidates"]), 4)
            self.assertIn(cheap_pcb["selected"]["provider_id"], ("jlcpcb", "pcbway", "oshpark"))

            local_pcb = router.route_job(pcb_req, strategy="local_first")
            self.assertEqual(local_pcb["selected"]["region"], "US")

            fdm_req = {"process": "3dp_fdm", "dimensions_mm": [64, 46, 28], "material": "PLA", "quantity": 1, "destination_country": "US"}
            fdm_res = router.route_job(fdm_req, strategy="balanced")
            self.assertTrue(fdm_res["ok"])
            self.assertEqual(fdm_res["selected"]["provider_id"], "bambu_local")
            self.assertEqual(fdm_res["selected"]["quote_source"], "local_edge")

            big_fdm = router.route_job({"process": "3dp_fdm", "dimensions_mm": [300, 120, 40], "quantity": 1}, strategy="local_first")
            self.assertTrue(big_fdm["ok"])
            self.assertEqual(big_fdm["selected"]["provider_id"], "craftcloud")
            self.assertTrue(any(s["provider_id"] == "bambu_local" for s in big_fdm["skipped_candidates"]))

    def test_mocked_live_apis_nexar_mouser_digikey_pcbway_craftcloud_and_failover(self) -> None:
        calls: list[str] = []

        def fake_http(
            url: str,
            *,
            method: str = "GET",
            headers: dict[str, str] | None = None,
            body: dict[str, Any] | None = None,
            form_body: dict[str, str] | None = None,
            timeout_s: float = 10.0,
        ) -> dict[str, Any]:
            calls.append(url)
            if "api.mouser.com" in url:
                return {"SearchResults": {"Parts": [{"MouserPartNumber": "356-ESP32S3", "AvailabilityInStock": "420", "PriceBreaks": [{"Quantity": 1, "Price": "$3.80"}]}]}}
            if "api.digikey.com/v1/oauth2/token" in url:
                if form_body is None or form_body.get("grant_type") != "client_credentials":
                    raise ValueError("Missing client_credentials grant_type")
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
            router = RealWorldRouter(
                router_env_path=env_file,
                fab_env_path=pathlib.Path(td) / "none.env",
                plugins_dir=pathlib.Path(td) / "plugins",
                http_client=fake_http,
            )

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

            # LCSC timeout should mark circuit degraded in probe_providers
            probe = router.probe_providers(include_network=False)
            lcsc_probe = next(p for p in probe["providers"] if p["provider_id"] == "lcsc")
            self.assertEqual(lcsc_probe["circuit_state"], "degraded")

            pcb_res = router.route_job({"process": "pcb_bare", "layers": 2, "width_mm": 54, "height_mm": 38, "quantity": 5}, strategy="balanced")
            pcb_by_id = {c["provider_id"]: c for c in pcb_res["ranked_candidates"]}
            self.assertEqual(pcb_by_id["pcbway"]["quote_source"], "live_api")
            self.assertEqual(pcb_by_id["pcbway"]["subtotal_usd"], "12.50")

            cnc_res = router.route_job({"process": "cnc_alu", "dimensions_mm": [64, 46, 28], "quantity": 1}, strategy="fastest")
            cnc_by_id = {c["provider_id"]: c for c in cnc_res["ranked_candidates"]}
            self.assertEqual(cnc_by_id["craftcloud"]["quote_source"], "live_api")
            self.assertEqual(cnc_by_id["craftcloud"]["subtotal_usd"], "14.20")
            self.assertGreaterEqual(len(calls), 6)

    def test_safety_gate_blocks_high_voltage_across_all_providers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = RealWorldRouter(plugins_dir=pathlib.Path(td) / "plugins")
            blocked = router.route_job({"process": "pcb_smt", "voltage_v": 220.0, "width_mm": 50, "height_mm": 50})
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["code"], "SAFETY_POLICY_BLOCKED")
            self.assertEqual(blocked["ranked_candidates"], [])

    def test_plugin_manifest_ssrf_and_safety_validation(self) -> None:
        # Reject unsafe schemes & SSRF private/metadata/loopback/obfuscated endpoints for non-local_edge
        bad_urls = [
            "http://api.factory.example/quote",
            "file:///etc/passwd",
            "ftp://api.factory.example/quote",
            "https://169.254.169.254/latest/meta-data/",
            "https://10.0.0.5/quote",
            "https://172.16.0.9/quote",
            "https://192.168.1.42/quote",
            "https://100.64.0.1/quote",
            "https://127.0.0.1:8080/quote",
            "https://[::1]:8080/quote",
            "https://[::ffff:127.0.0.1]/quote",
            "https://[::ffff:169.254.169.254]/quote",
            "https://2130706433/quote",
            "https://0x7f000001/quote",
            "https://0177.0.0.1/quote",
            "https://metadata.google.internal/computeMetadata/v1",
            "https://printer.local/quote",
            "https://user:pass@api.factory.example/quote",
        ]
        for bad_url in bad_urls:
            with self.assertRaises(PluginValidationError, msg=f"Should reject {bad_url}"):
                validate_endpoint_url(bad_url, allow_local_edge=False)

        # local_edge allows loopback HTTP, but STILL rejects RFC1918 and link-local metadata
        self.assertEqual(validate_endpoint_url("http://127.0.0.1:9123/quote", allow_local_edge=True), "http://127.0.0.1:9123/quote")
        self.assertEqual(validate_endpoint_url("http://localhost:9123/quote", allow_local_edge=True), "http://localhost:9123/quote")
        with self.assertRaises(PluginValidationError):
            validate_endpoint_url("http://192.168.1.10:9123/quote", allow_local_edge=True)
        with self.assertRaises(PluginValidationError):
            validate_endpoint_url("http://169.254.169.254/latest/meta-data/", allow_local_edge=True)

        # Reject manifest >48V, built-in collision, forged live_api without endpoint, missing pricing/endpoint
        over_v = _valid_cnc_plugin_manifest("high_v_shop")
        over_v["max_voltage_v"] = 60.0
        with self.assertRaises(PluginValidationError):
            register_provider_manifest(over_v)

        collision = _valid_cnc_plugin_manifest("jlcpcb")
        with self.assertRaises(PluginValidationError):
            register_provider_manifest(collision)

        forged_live = _valid_cnc_plugin_manifest("forged_live_shop")
        forged_live["quote_source"] = "live_api"
        with self.assertRaises(PluginValidationError):
            register_provider_manifest(forged_live)

        no_pricing = _valid_cnc_plugin_manifest("no_pricing_shop")
        no_pricing.pop("pricing_model")
        with self.assertRaises(PluginValidationError):
            register_provider_manifest(no_pricing)

    def test_custom_plugin_registration_disk_load_and_winning_route(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            plugins_dir = pathlib.Path(td) / "plugins"
            plugins_dir.mkdir(parents=True)

            # 1. Disk-loaded formula plugin wins cheapest CNC route over built-ins
            formula_manifest = _valid_cnc_plugin_manifest("acme_micro_cnc")
            (plugins_dir / "acme_micro_cnc.json").write_text(json.dumps(formula_manifest), encoding="utf-8")

            # Invalid manifest in same dir is safely skipped without breaking valid plugins
            (plugins_dir / "bad_ssrf.json").write_text(
                json.dumps(
                    {
                        "schema": PLUGIN_MANIFEST_SCHEMA,
                        "id": "bad_ssrf",
                        "display_name": "Bad SSRF",
                        "domain": "mech_3dp_cnc",
                        "mode": "DIRECT_API",
                        "region": "US",
                        "supported_processes": ["cnc_alu"],
                        "max_voltage_v": 24.0,
                        "http_quote_endpoint": "https://169.254.169.254/quote",
                    }
                ),
                encoding="utf-8",
            )

            load_res = load_plugin_manifests(plugins_dir, register=False)
            self.assertEqual(load_res["count"], 1)
            self.assertEqual(len(load_res["errors"]), 1)

            # 2. Programmatically registered local_edge loopback HTTP bridge plugin
            local_bridge = {
                "schema": PLUGIN_MANIFEST_SCHEMA,
                "id": "voron_edge_bridge",
                "display_name": "Voron 2.4 Local Edge Bridge",
                "domain": "mech_3dp_cnc",
                "mode": "LOCAL_EDGE",
                "region": "LOCAL",
                "supported_processes": ["3dp_fdm"],
                "max_voltage_v": 24.0,
                "envelope_mm": [350.0, 350.0, 350.0],
                "http_quote_endpoint": "http://127.0.0.1:9123/quote",
                "notes": "Local 350mm CoreXY printer bridge",
            }
            register_provider_manifest(local_bridge)

            # 3. Remote HTTPS live_api plugin
            remote_live = {
                "schema": PLUGIN_MANIFEST_SCHEMA,
                "id": "euro_proto_cnc",
                "display_name": "EuroProto CNC API",
                "domain": "mech_3dp_cnc",
                "mode": "DIRECT_API",
                "region": "DE",
                "supported_processes": ["cnc_alu"],
                "max_voltage_v": 48.0,
                "http_quote_endpoint": "https://api.europroto-cnc.example/v1/quote",
                "health_url": "https://api.europroto-cnc.example/v1/health",
                "notes": "EU live quoting CNC API",
            }
            register_provider_manifest(remote_live)

            def fake_http(url: str, *, method: str = "GET", headers: dict[str, str] | None = None, body: dict[str, Any] | None = None, timeout_s: float = 8.0) -> dict[str, Any]:
                if "127.0.0.1:9123/quote" in url:
                    return {"subtotal_usd": "0.40", "shipping_usd": "0.00", "build_days": 1, "shipping_days": 0}
                if "europroto-cnc.example/v1/quote" in url:
                    return {"subtotal_usd": "19.50", "shipping_usd": "6.00", "build_days": 2, "shipping_days": 2}
                if "europroto-cnc.example/v1/health" in url:
                    return {"status": "ok"}
                raise TimeoutError(f"Unexpected URL {url}")

            router = RealWorldRouter(
                router_env_path=pathlib.Path(td) / "router.env",
                fab_env_path=pathlib.Path(td) / "fab.env",
                plugins_dir=plugins_dir,
                http_client=fake_http,
            )

            listing = router.list_providers()
            self.assertEqual(listing["count"], 18)
            self.assertEqual(listing["builtin_count"], 15)
            self.assertEqual(listing["plugin_count"], 3)

            # Acme Micro CNC (formula plugin) wins cheapest CNC route!
            cnc_res = router.route_job(
                {"process": "cnc_alu", "dimensions_mm": [52.0, 34.0, 16.0], "quantity": 2, "destination_country": "US"},
                strategy="cheapest",
            )
            self.assertTrue(cnc_res["ok"])
            self.assertEqual(cnc_res["selected"]["provider_id"], "acme_micro_cnc")
            self.assertEqual(cnc_res["selected"]["quote_source"], "formula_estimate_pre_api")
            self.assertTrue(cnc_res["selected"]["is_plugin"])

            # EuroProto CNC reports honest live_api quote_source
            by_id = {c["provider_id"]: c for c in cnc_res["ranked_candidates"]}
            self.assertEqual(by_id["euro_proto_cnc"]["quote_source"], "live_api")
            self.assertEqual(by_id["euro_proto_cnc"]["subtotal_usd"], "19.50")

            # Oversized 300mm FDM skips Bambu (256mm) and picks Voron 350mm local_edge bridge!
            big_fdm = router.route_job(
                {"process": "3dp_fdm", "dimensions_mm": [300.0, 200.0, 60.0], "quantity": 1, "destination_country": "US"},
                strategy="local_first",
            )
            self.assertTrue(big_fdm["ok"])
            self.assertEqual(big_fdm["selected"]["provider_id"], "voron_edge_bridge")
            self.assertEqual(big_fdm["selected"]["quote_source"], "local_edge")

    def test_plan_assembly_node0_all_strategies_consolidation_and_critical_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_r = pathlib.Path(td) / "router.env"
            env_f = pathlib.Path(td) / "fab.env"
            plug_d = pathlib.Path(td) / "plugins"

            bal = plan_assembly(NODE0_FULL_ASSEMBLY_PRESET, strategy="balanced", router_env_path=env_r, fab_env_path=env_f, plugins_dir=plug_d)
            cheap = plan_assembly(NODE0_FULL_ASSEMBLY_PRESET, strategy="cheapest", router_env_path=env_r, fab_env_path=env_f, plugins_dir=plug_d)
            fast = plan_assembly(NODE0_FULL_ASSEMBLY_PRESET, strategy="fastest", router_env_path=env_r, fab_env_path=env_f, plugins_dir=plug_d)
            local = plan_assembly(NODE0_FULL_ASSEMBLY_PRESET, strategy="local_first", router_env_path=env_r, fab_env_path=env_f, plugins_dir=plug_d)

            for name, res in (("balanced", bal), ("cheapest", cheap), ("fastest", fast), ("local_first", local)):
                self.assertTrue(res["ok"], msg=f"{name} assembly plan failed")
                self.assertEqual(res["schema"], "rwrp.assembly_plan.v1")
                self.assertEqual(res["part_count"], 5)
                self.assertEqual(res["routed_count"], 5)
                self.assertEqual(res["unroutable_parts"], [])
                # Strict quote_source honesty: zero live_api when no API keys configured!
                self.assertEqual(res["quote_sources_summary"]["live_api"], 0)
                for part in res["parts"]:
                    self.assertIn(part["selected"]["quote_source"], ("local_edge", "formula_estimate_pre_api"))

            # Balanced & Cheapest route >=2 CN parts and achieve positive CN consolidation savings
            for res in (bal, cheap):
                self.assertTrue(res["consolidation"]["eligible"])
                self.assertTrue(res["consolidation"]["applied"])
                self.assertTrue(res["consolidation"]["recommended"])
                self.assertGreaterEqual(res["consolidation"]["cn_part_count"], 2)
                direct_d = Decimal(res["direct_total_usd"])
                cons_d = Decimal(res["consolidated_total_usd"])
                sav_d = Decimal(res["consolidation_savings_usd"])
                self.assertGreater(sav_d, Decimal("0.00"))
                self.assertEqual(direct_d - cons_d, sav_d)
                self.assertEqual(res["recommended_total_usd"], res["consolidated_total_usd"])
                # Critical path = max(max_cn_build + 8, non_cn_max) + dispatch_days
                lt = res["lead_time_breakdown"]
                expected_cp = max(lt["max_cn_build_days"] + lt["consolidation_transit_days"], lt["non_cn_max_branch_days"]) + lt["dispatch_days"]
                self.assertEqual(res["critical_path_lead_days"], expected_cp)
                self.assertIsNotNone(res["critical_path_part_id"])

            # Fastest has strictly fewer critical-path lead days than consolidated balanced
            self.assertLess(fast["critical_path_lead_days"], bal["critical_path_lead_days"])

            # Local-first routes all fabrication parts to US / LOCAL -> zero CN consolidation needed
            local_regions = {p["part_id"]: p["selected"]["region"] for p in local["parts"]}
            self.assertEqual(local_regions["node0_controller_pcb"], "US")
            self.assertEqual(local_regions["node0_enclosure_shell"], "LOCAL")
            self.assertEqual(local_regions["node0_cnc_servo_bracket"], "US")
            self.assertEqual(local_regions["node0_core_ics_bom"], "US")
            self.assertFalse(local["consolidation"]["applied"])
            self.assertEqual(local["consolidation_savings_usd"], "0.00")

            # Disabling consolidate_cn skips consolidation even when eligible
            no_cons_spec = copy.deepcopy(NODE0_FULL_ASSEMBLY_PRESET)
            no_cons_spec["consolidate_cn"] = False
            no_cons = plan_assembly(no_cons_spec, strategy="balanced", router_env_path=env_r, fab_env_path=env_f, plugins_dir=plug_d)
            self.assertFalse(no_cons["consolidation"]["applied"])
            self.assertEqual(no_cons["recommended_total_usd"], no_cons["direct_total_usd"])
            self.assertEqual(no_cons["consolidation_savings_usd"], "0.00")

            # Destination CN never triggers cross-border consolidation
            cn_dest_spec = copy.deepcopy(NODE0_FULL_ASSEMBLY_PRESET)
            cn_dest_spec["destination_country"] = "CN"
            cn_dest = plan_assembly(cn_dest_spec, strategy="balanced", router_env_path=env_r, fab_env_path=env_f, plugins_dir=plug_d)
            self.assertFalse(cn_dest["consolidation"]["eligible"])
            self.assertEqual(cn_dest["consolidation"]["reason"], "destination_is_cn")

    def test_plan_assembly_blocks_high_voltage_entire_assembly_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # 1. Top-level voltage > 48V
            unsafe_top = copy.deepcopy(NODE0_FULL_ASSEMBLY_PRESET)
            unsafe_top["voltage_v"] = 120.0
            res_top = plan_assembly(unsafe_top, plugins_dir=pathlib.Path(td) / "plugins")
            self.assertFalse(res_top["ok"])
            self.assertEqual(res_top["code"], "SAFETY_POLICY_BLOCKED")
            self.assertEqual(res_top["parts"], [])
            self.assertEqual(res_top["critical_path_lead_days"], 0)
            self.assertFalse(res_top["compliance"]["allowed"])

            # 2. Single part inside assembly exceeds 48V -> rejects ENTIRE assembly
            unsafe_part = copy.deepcopy(NODE0_FULL_ASSEMBLY_PRESET)
            unsafe_part["parts"][0]["voltage_v"] = 60.0
            res_part = plan_assembly(unsafe_part, plugins_dir=pathlib.Path(td) / "plugins")
            self.assertFalse(res_part["ok"])
            self.assertEqual(res_part["code"], "SAFETY_POLICY_BLOCKED")
            self.assertEqual(res_part["parts"], [])
            self.assertEqual(res_part["routed_count"], 0)
            self.assertTrue(any("HIGH_VOLTAGE_UNLICENSED" == v["code"] for v in res_part["compliance"]["violations"]))

    def test_probe_providers_zero_spend_and_circuit_breaker_transitions(self) -> None:
        network_calls: list[dict[str, Any]] = []

        def failing_then_ok_http(
            url: str,
            *,
            method: str = "GET",
            headers: dict[str, str] | None = None,
            body: dict[str, Any] | None = None,
            timeout_s: float = 3.0,
        ) -> dict[str, Any]:
            network_calls.append({"url": url, "method": method, "headers": headers, "timeout_s": timeout_s})
            if len(network_calls) <= 3:
                raise TimeoutError("simulated health timeout")
            return {"status": "healthy"}

        with tempfile.TemporaryDirectory() as td:
            env_file = pathlib.Path(td) / "router.env"
            save_router_credentials({"CRAFTCLOUD_API_KEY": "secret-cc-xyz"}, router_env_path=env_file)
            router = RealWorldRouter(
                router_env_path=env_file,
                fab_env_path=pathlib.Path(td) / "none.env",
                plugins_dir=pathlib.Path(td) / "plugins",
                http_client=failing_then_ok_http,
            )

            # Offline probe makes ZERO network calls and never leaks secrets
            p0 = router.probe_providers(include_network=False)
            self.assertTrue(p0["ok"])
            self.assertTrue(p0["zero_spend"])
            self.assertEqual(len(network_calls), 0)
            self.assertEqual(p0["total_providers"], 15)
            self.assertEqual(p0["circuit_summary"], {"closed": 15, "degraded": 0, "open": 0})
            self.assertNotIn("secret-cc-xyz", json.dumps(p0))
            cc0 = next(p for p in p0["providers"] if p["provider_id"] == "craftcloud")
            self.assertTrue(cc0["live_ready"])
            self.assertEqual(cc0["missing_env_keys"], [])
            mouser0 = next(p for p in p0["providers"] if p["provider_id"] == "mouser")
            self.assertFalse(mouser0["live_ready"])
            self.assertEqual(mouser0["missing_env_keys"], ["MOUSER_API_KEY"])

            # Network probe calls ONLY Craftcloud read-only health_check with zero auth headers & <=3s timeout
            p1 = router.probe_providers(include_network=True, timeout_s=3.0)
            self.assertEqual(len(network_calls), 1)
            self.assertIn("craftcloud3d.com/v5/health_check", network_calls[0]["url"])
            self.assertEqual(network_calls[0]["method"], "GET")
            self.assertIsNone(network_calls[0]["headers"])
            self.assertLessEqual(network_calls[0]["timeout_s"], 3.0)
            cc1 = next(p for p in p1["providers"] if p["provider_id"] == "craftcloud")
            self.assertEqual(cc1["circuit_state"], "degraded")

            # Two more failures open the circuit breaker
            router.probe_providers(include_network=True)
            p3 = router.probe_providers(include_network=True)
            cc3 = next(p for p in p3["providers"] if p["provider_id"] == "craftcloud")
            self.assertEqual(cc3["circuit_state"], "open")
            self.assertEqual(p3["circuit_summary"]["open"], 1)

            # While open, route_job skips live HTTP call for craftcloud and fails over immediately
            calls_before_route = len(network_calls)
            route_while_open = router.route_job({"process": "cnc_alu", "dimensions_mm": [50, 30, 15], "quantity": 1})
            self.assertEqual(len(network_calls), calls_before_route)
            cc_quote = next(c for c in route_while_open["ranked_candidates"] if c["provider_id"] == "craftcloud")
            self.assertEqual(cc_quote["quote_source"], "formula_estimate_pre_api")
            self.assertTrue(any("circuit breaker" in h.lower() for h in cc_quote["highlights"]))

            # Fourth probe succeeds -> circuit closes cleanly
            p4 = router.probe_providers(include_network=True)
            cc4 = next(p for p in p4["providers"] if p["provider_id"] == "craftcloud")
            self.assertEqual(cc4["circuit_state"], "closed")
            self.assertTrue(cc4["reachable"])

            # Top-level helper works cleanly offline
            top_probe = probe_providers(include_network=False, router_env_path=env_file, fab_env_path=pathlib.Path(td) / "none.env", plugins_dir=pathlib.Path(td) / "plugins")
            self.assertTrue(top_probe["ok"])
            self.assertEqual(top_probe["total_providers"], 15)

    def test_cli_plan_assembly_and_probe_commands(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = {
                **os.environ,
                "RWC_ROUTER_ENV_PATH": str(pathlib.Path(td) / "router.env"),
                "RWC_FAB_ENV_PATH": str(pathlib.Path(td) / "fab.env"),
                "RWC_ROUTER_PLUGINS_DIR": str(pathlib.Path(td) / "plugins"),
            }
            proc_asm = subprocess.run(
                [sys.executable, "-B", str(HERE / "router.py"), "plan-assembly", "--preset", "node0_full_kit", "--strategy", "balanced", "--json"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                env=env,
            )
            asm_out = json.loads(proc_asm.stdout)
            self.assertTrue(asm_out["ok"])
            self.assertEqual(asm_out["assembly_id"], "node0_full_kit")
            self.assertEqual(asm_out["part_count"], 5)
            self.assertGreater(Decimal(asm_out["consolidation_savings_usd"]), Decimal("0.00"))

            proc_probe = subprocess.run(
                [sys.executable, "-B", str(HERE / "router.py"), "probe"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                env=env,
            )
            probe_out = json.loads(proc_probe.stdout)
            self.assertTrue(probe_out["ok"])
            self.assertTrue(probe_out["zero_spend"])
            self.assertEqual(probe_out["total_providers"], 15)

    def test_mcp_stdio_server_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            env = {
                **os.environ,
                "RWC_ROUTER_ENV_PATH": str(td_p / "router.env"),
                "RWC_FAB_ENV_PATH": str(td_p / "fab.env"),
                "RWC_ROUTER_PLUGINS_DIR": str(td_p / "plugins"),
                "RWC_ROUTER_CACHE_DB": str(td_p / "mcp_cache.db"),
                "RWC_ROUTER_ORDER_DB": str(td_p / "mcp_orders.db"),
            }
            reqs = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "router_list_providers", "arguments": {"domain": "pcb_pcba"}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "router_route_job", "arguments": {"process": "cnc_alu", "dimensions_mm": [64, 46, 28], "quantity": 2, "strategy": "cheapest"}}},
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "rwc_router_plan_assembly", "arguments": {"preset": "node0_full_kit", "strategy": "balanced"}}},
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "rwc_router_probe_providers", "arguments": {"include_network": False}}},
                {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "rwc_router_cache_stats", "arguments": {}}},
                {
                    "jsonrpc": "2.0",
                    "id": 8,
                    "method": "tools/call",
                    "params": {
                        "name": "rwc_router_order_create",
                        "arguments": {
                            "order_id": "ORD-MCP-001",
                            "provider_id": "jlcpcb",
                            "process": "pcb_smt",
                            "estimated_landed_usd": "24.50",
                            "title": "Node-0 MCP PCB Order",
                            "quote_source": "formula_estimate_pre_api",
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 9,
                    "method": "tools/call",
                    "params": {
                        "name": "rwc_router_order_advance",
                        "arguments": {"order_id": "ORD-MCP-001", "to_state": "APPROVED"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {
                        "name": "rwc_router_order_advance",
                        "arguments": {
                            "order_id": "ORD-MCP-001",
                            "to_state": "APPROVED",
                            "spend_approval_token": "MCP-SPEND-SECRET-TOKEN",
                            "approved_by": "ops-lead",
                            "max_spend_usd": "30.00",
                            "actor": "ops-lead",
                        },
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "rwc_router_order_status", "arguments": {"order_id": "ORD-MCP-001"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 12,
                    "method": "tools/call",
                    "params": {"name": "rwc_router_order_create", "arguments": {"preset": "node0_full_kit", "order_id": "ORD-ASM-MCP-01"}},
                },
                {
                    "jsonrpc": "2.0",
                    "id": 13,
                    "method": "tools/call",
                    "params": {"name": "rwc_router_order_status", "arguments": {}},
                },
            ]
            payload = "".join(json.dumps(r) + "\n" for r in reqs)
            proc = subprocess.run(
                [sys.executable, "-B", str(HERE / "mcp_server.py")],
                input=payload,
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                env=env,
            )
            resps = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
            self.assertEqual(len(resps), 13)
            tool_names = [t["name"] for t in resps[1]["result"]["tools"]]
            self.assertEqual(len(tool_names), 10)
            for expected_tool in (
                "rwc_router_plan_assembly",
                "rwc_router_probe_providers",
                "rwc_router_cache_stats",
                "rwc_router_order_create",
                "rwc_router_order_status",
                "rwc_router_order_advance",
            ):
                self.assertIn(expected_tool, tool_names)

            pcb_list = json.loads(resps[2]["result"]["content"][0]["text"])
            self.assertEqual(pcb_list["count"], 4)

            cnc_route = json.loads(resps[3]["result"]["content"][0]["text"])
            self.assertTrue(cnc_route["ok"])
            self.assertGreaterEqual(len(cnc_route["ranked_candidates"]), 4)

            asm_res = json.loads(resps[4]["result"]["content"][0]["text"])
            self.assertTrue(asm_res["ok"])
            self.assertEqual(asm_res["schema"], "rwrp.assembly_plan.v1")
            self.assertEqual(asm_res["part_count"], 5)
            self.assertGreater(Decimal(asm_res["consolidation_savings_usd"]), Decimal("0.00"))

            probe_res = json.loads(resps[5]["result"]["content"][0]["text"])
            self.assertTrue(probe_res["ok"])
            self.assertTrue(probe_res["zero_spend"])
            self.assertEqual(probe_res["total_providers"], 15)
            self.assertEqual(probe_res["registered_plugin_count"], 0)

            cache_stats = json.loads(resps[6]["result"]["content"][0]["text"])
            self.assertTrue(cache_stats["ok"])
            self.assertEqual(cache_stats["journal_mode"], "wal")
            self.assertGreater(cache_stats["total_entries"], 0)

            created_order = json.loads(resps[7]["result"]["content"][0]["text"])
            self.assertTrue(created_order["ok"])
            self.assertEqual(created_order["order_id"], "ORD-MCP-001")
            self.assertEqual(created_order["state"], "QUOTED")
            self.assertTrue(created_order["audit_chain_valid"])

            # Spend gate MUST block APPROVED without spend_approval_token
            self.assertTrue(resps[8]["result"]["isError"])
            blocked_err = json.loads(resps[8]["result"]["content"][0]["text"])
            self.assertFalse(blocked_err["ok"])
            self.assertIn("spend_approval_token", blocked_err["error"])

            # Spend-gated approval succeeds and NEVER echoes raw secret token
            self.assertFalse(resps[9]["result"]["isError"])
            approved_order = json.loads(resps[9]["result"]["content"][0]["text"])
            self.assertEqual(approved_order["state"], "APPROVED")
            self.assertEqual(approved_order["approved_by"], "ops-lead")
            self.assertEqual(approved_order["max_spend_usd"], "30.00")
            self.assertNotIn("MCP-SPEND-SECRET-TOKEN", json.dumps(approved_order))
            self.assertEqual(len(approved_order["spend_approval_token_sha256"]), 64)

            status_single = json.loads(resps[10]["result"]["content"][0]["text"])
            self.assertTrue(status_single["audit_chain_valid"])
            self.assertEqual(status_single["event_count"], 2)

            asm_order = json.loads(resps[11]["result"]["content"][0]["text"])
            self.assertTrue(asm_order["ok"])
            self.assertEqual(asm_order["order_kind"], "assembly")
            self.assertEqual(asm_order["child_count"], 5)
            self.assertIsNotNone(asm_order["consolidation_bundle_id"])

            status_list = json.loads(resps[12]["result"]["content"][0]["text"])
            self.assertTrue(status_list["ok"])
            self.assertGreaterEqual(status_list["count"], 7)

    def test_quote_cache_wal_ttl_swr_rate_limit_0600_and_zero_secrets(self) -> None:
        # Default path resolution checks (without and with env override)
        saved_env = os.environ.pop("RWC_ROUTER_CACHE_DB", None)
        try:
            self.assertEqual(resolve_cache_db_path(), pathlib.Path.home() / ".rwc-router-cache.db")
            os.environ["RWC_ROUTER_CACHE_DB"] = "/tmp/rwc-custom-cache-test.db"
            self.assertEqual(resolve_cache_db_path(), pathlib.Path("/tmp/rwc-custom-cache-test.db"))
        finally:
            if saved_env is not None:
                os.environ["RWC_ROUTER_CACHE_DB"] = saved_env
            else:
                os.environ.pop("RWC_ROUTER_CACHE_DB", None)

        now = [1_700_000_000.0]
        with tempfile.TemporaryDirectory() as td:
            db_path = pathlib.Path(td) / "quote_cache.db"
            cache = QuoteCache(db_path=db_path, clock=lambda: now[0])

            # 0600 file permission + SQLite WAL mode + symlink refusal
            self.assertEqual(stat.S_IMODE(os.stat(db_path).st_mode), 0o600)
            st0 = cache.stats()
            self.assertEqual(st0["journal_mode"], "wal")
            self.assertEqual(st0["default_ttls_s"], DEFAULT_DOMAIN_TTLS)
            self.assertEqual(DEFAULT_DOMAIN_TTLS["parts_bom"], 900)
            self.assertEqual(DEFAULT_DOMAIN_TTLS["pcb_pcba"], 3600)
            self.assertEqual(DEFAULT_DOMAIN_TTLS["mech_3dp_cnc"], 3600)
            self.assertEqual(DEFAULT_DOMAIN_TTLS["logistics_human"], 1800)

            sym_path = pathlib.Path(td) / "sym_cache.db"
            sym_path.symlink_to(db_path)
            with self.assertRaises(ValueError):
                QuoteCache(db_path=sym_path)

            # Deterministic canonical SHA-256 cache keys (order-independent, transient/secret keys stripped)
            k1 = compute_cache_key(
                "Mouser",
                "parts_bom",
                {"parts": [{"mpn": "ESP32-S3", "quantity": 2}], "destination_country": "us", "strategy": "cheapest", "api_key": "SHOULD-NOT-HASH"},
            )
            k2 = compute_cache_key(
                "mouser",
                "PARTS_BOM",
                {"destination_country": "US", "parts": [{"quantity": 2.0, "mpn": "ESP32-S3"}], "strategy": "fastest", "bypass_cache": True},
            )
            self.assertEqual(k1, k2)
            self.assertEqual(len(k1), 64)

            # Reject forged quote_source
            spec = {"process": "parts_bom", "destination_country": "US", "parts": [{"mpn": "ESP32-S3", "quantity": 2}]}
            with self.assertRaises(ValueError):
                cache.put("mouser", "parts_bom", spec, {"provider_id": "mouser", "quote_source": "forged_live"})

            # Zero secret storage + strict quote_source honesty
            quote_with_secret = {
                "provider_id": "mouser",
                "domain": "parts_bom",
                "quote_source": "live_api",
                "estimated_landed_usd": "17.10",
                "api_key": "ULTRA-SECRET-KEY-999",
                "nested": {"client_secret": "NESTED-SECRET-888", "note": "safe"},
            }
            meta = cache.put("mouser", "parts_bom", spec, quote_with_secret, domain="parts_bom")
            self.assertEqual(meta["ttl_s"], 900)
            raw_db_bytes = db_path.read_bytes()
            self.assertNotIn(b"ULTRA-SECRET-KEY-999", raw_db_bytes)
            self.assertNotIn(b"NESTED-SECRET-888", raw_db_bytes)

            # Fresh hit at +100s
            now[0] += 100.0
            hit = cache.get("mouser", "parts_bom", spec, allow_stale=True)
            self.assertIsNotNone(hit)
            assert hit is not None
            self.assertEqual(hit["quote_source"], "live_api")
            self.assertTrue(hit["cache"]["hit"])
            self.assertFalse(hit["cache"]["stale"])
            self.assertEqual(hit["cache"]["age_s"], 100.0)
            self.assertEqual(hit["cache"]["ttl_s"], 900)
            self.assertNotIn("api_key", hit)
            self.assertNotIn("client_secret", hit["nested"])

            # Stale SWR hit at +1200s (>900s TTL, <=1800s TTL+SWR)
            now[0] += 1100.0
            self.assertIsNone(cache.get("mouser", "parts_bom", spec, allow_stale=False))
            stale_hit = cache.get("mouser", "parts_bom", spec, allow_stale=True)
            self.assertIsNotNone(stale_hit)
            assert stale_hit is not None
            self.assertEqual(stale_hit["quote_source"], "live_api")
            self.assertTrue(stale_hit["cache"]["hit"])
            self.assertTrue(stale_hit["cache"]["stale"])
            self.assertEqual(stale_hit["cache"]["age_s"], 1200.0)

            # Hard expiry at +2000s (>1800s TTL+SWR)
            now[0] += 800.0
            self.assertIsNone(cache.get("mouser", "parts_bom", spec, allow_stale=True))
            pruned = cache.prune_expired()
            self.assertEqual(pruned, 1)

            # Formula quote MUST never be promoted to live_api
            formula_spec = {"process": "pcb_bare", "layers": 2, "width_mm": 54, "height_mm": 38, "quantity": 5}
            cache.put(
                "jlcpcb",
                "pcb_bare",
                formula_spec,
                {"provider_id": "jlcpcb", "domain": "pcb_pcba", "quote_source": "formula_estimate_pre_api", "estimated_landed_usd": "20.50"},
                domain="pcb_pcba",
            )
            f_hit = cache.get("jlcpcb", "pcb_bare", formula_spec)
            self.assertIsNotNone(f_hit)
            assert f_hit is not None
            self.assertEqual(f_hit["quote_source"], "formula_estimate_pre_api")
            self.assertEqual(f_hit["cache"]["ttl_s"], 3600)

            # Per-provider rate-limit backoff tracker
            rl = cache.record_rate_limit("mouser", 120.0, reason="http_429")
            self.assertTrue(rl["ok"])
            self.assertTrue(cache.is_rate_limited("mouser"))
            self.assertEqual(len(cache.stats()["active_rate_limits"]), 1)
            now[0] += 125.0
            self.assertFalse(cache.is_rate_limited("mouser"))

    def test_router_quote_cache_integration_bypass_swr_and_429_backoff(self) -> None:
        now = [1_700_010_000.0]
        http_calls: list[str] = []
        mode = ["ok"]

        def fake_http(url: str, **_kwargs: Any) -> dict[str, Any]:
            http_calls.append(url)
            if mode[0] == "429":
                hdrs = Message()
                hdrs["Retry-After"] = "180"
                raise urllib.error.HTTPError(url, 429, "Too Many Requests", hdrs, io.BytesIO(b""))
            price = "$3.80" if len(http_calls) == 1 else "$4.10"
            return {
                "SearchResults": {
                    "Parts": [
                        {"MouserPartNumber": "356-ESP32S3", "AvailabilityInStock": "420", "PriceBreaks": [{"Quantity": 1, "Price": price}]}
                    ]
                }
            }

        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            env_file = td_p / "router.env"
            save_router_credentials({"MOUSER_API_KEY": "secret-mouser-cache-test"}, router_env_path=env_file)
            qcache = QuoteCache(db_path=td_p / "router_cache.db", clock=lambda: now[0])
            router = RealWorldRouter(
                router_env_path=env_file,
                fab_env_path=td_p / "none.env",
                plugins_dir=td_p / "plugins",
                http_client=fake_http,
                quote_cache=qcache,
            )
            req = {"process": "parts_bom", "destination_country": "US", "parts": [{"mpn": "ESP32-S3-WROOM-1-N16R8", "quantity": 2}]}

            # 1. First call misses cache -> hits fake_http -> stores live_api quote
            r1 = router.route_job(req, allow_providers=["mouser"], use_cache=True)
            self.assertEqual(len(http_calls), 1)
            self.assertEqual(r1["selected"]["quote_source"], "live_api")
            self.assertFalse(r1["selected"]["cache"]["hit"])
            self.assertEqual(r1["cache_summary"]["hits"], 0)
            self.assertEqual(r1["cache_summary"]["misses"], 1)

            # 2. Second call hits fresh cache -> ZERO new HTTP calls, preserves live_api + cache metadata
            now[0] += 60.0
            r2 = router.route_job(req, allow_providers=["mouser"], use_cache=True)
            self.assertEqual(len(http_calls), 1)
            self.assertEqual(r2["selected"]["quote_source"], "live_api")
            self.assertTrue(r2["selected"]["cache"]["hit"])
            self.assertFalse(r2["selected"]["cache"]["stale"])
            self.assertEqual(r2["selected"]["cache"]["age_s"], 60.0)
            self.assertEqual(r2["cache_summary"]["hits"], 1)

            # 3. bypass_cache=True forces fresh HTTP call and refreshes cache
            r3 = router.route_job(req, allow_providers=["mouser"], use_cache=True, bypass_cache=True)
            self.assertEqual(len(http_calls), 2)
            self.assertFalse(r3["selected"]["cache"]["hit"])
            self.assertTrue(r3["selected"]["cache"]["bypassed"])
            self.assertEqual(r3["selected"]["subtotal_usd"], "8.20")

            # 4. use_cache=False skips cache completely
            r4 = router.route_job(req, allow_providers=["mouser"], use_cache=False)
            self.assertEqual(len(http_calls), 3)
            self.assertFalse(r4["cache_summary"]["enabled"])

            # 5. Advance into SWR stale window (+1200s) and trigger HTTP 429 Retry-After: 180
            now[0] += 1200.0
            mode[0] = "429"
            r5 = router.route_job(req, allow_providers=["mouser"], use_cache=True)
            self.assertEqual(len(http_calls), 4)
            self.assertEqual(r5["selected"]["quote_source"], "live_api")
            self.assertTrue(r5["selected"]["cache"]["hit"])
            self.assertTrue(r5["selected"]["cache"]["stale"])
            self.assertTrue(r5["selected"]["cache"]["rate_limited"])
            self.assertTrue(qcache.is_rate_limited("mouser"))

            # 6. Subsequent call during rate-limit backoff makes ZERO HTTP calls and serves cached quote
            r6 = router.route_job(req, allow_providers=["mouser"], use_cache=True)
            self.assertEqual(len(http_calls), 4)
            self.assertTrue(r6["selected"]["cache"]["hit"])
            self.assertTrue(r6["selected"]["cache"]["rate_limited"])
            self.assertIn("mouser", r6["cache_summary"]["rate_limited_providers"])

    def test_order_lifecycle_full_fsm_spend_gate_illegal_transitions_and_rework(self) -> None:
        saved_env = os.environ.pop("RWC_ROUTER_ORDER_DB", None)
        try:
            self.assertEqual(resolve_order_db_path(), pathlib.Path.home() / ".rwc-router-orders.db")
            os.environ["RWC_ROUTER_ORDER_DB"] = "/tmp/rwc-custom-orders-test.db"
            self.assertEqual(resolve_order_db_path(), pathlib.Path("/tmp/rwc-custom-orders-test.db"))
        finally:
            if saved_env is not None:
                os.environ["RWC_ROUTER_ORDER_DB"] = saved_env
            else:
                os.environ.pop("RWC_ROUTER_ORDER_DB", None)

        with tempfile.TemporaryDirectory() as td:
            db_path = pathlib.Path(td) / "orders.db"
            store = OrderLifecycleStore(db_path=db_path)
            self.assertEqual(stat.S_IMODE(os.stat(db_path).st_mode), 0o600)

            sym_path = pathlib.Path(td) / "sym_orders.db"
            sym_path.symlink_to(db_path)
            with self.assertRaises(ValueError):
                OrderLifecycleStore(db_path=sym_path)

            order = store.create_order(
                order_id="ORD-NODE0-PCB-001",
                provider_id="jlcpcb",
                process="pcb_smt",
                estimated_landed_usd="42.50",
                region="CN",
                quote_source="formula_estimate_pre_api",
                title="Node-0 Controller PCB+SMT",
            )
            self.assertEqual(order["schema"], "rwrp.order.v1")
            self.assertEqual(order["state"], "QUOTED")
            self.assertTrue(order["audit_chain_valid"])
            self.assertEqual(order["event_count"], 1)

            # Reject illegal FSM jumps
            for illegal_state in ("PLACED", "ORDER_PACK_EXPORTED", "SHIPPED", "DELIVERED", "METROLOGY_PASS"):
                with self.assertRaises(InvalidTransitionError, msg=f"QUOTED -> {illegal_state} must fail"):
                    store.advance_order("ORD-NODE0-PCB-001", illegal_state)

            # Fail-closed Human Spend Gate on APPROVED
            with self.assertRaises(SpendGateError):
                store.advance_order("ORD-NODE0-PCB-001", "APPROVED", approved_by="ops-alice", max_spend_usd="50.00")
            with self.assertRaises(SpendGateError):
                store.advance_order(
                    "ORD-NODE0-PCB-001", "APPROVED", spend_approval_token="   ", approved_by="ops-alice", max_spend_usd="50.00"
                )
            with self.assertRaises(SpendGateError):
                store.advance_order(
                    "ORD-NODE0-PCB-001", "APPROVED", spend_approval_token="HUMAN-APPROVE-01", approved_by="", max_spend_usd="50.00"
                )
            with self.assertRaises(SpendGateError):
                store.advance_order(
                    "ORD-NODE0-PCB-001",
                    "APPROVED",
                    spend_approval_token="HUMAN-APPROVE-01",
                    approved_by="ops-alice",
                    max_spend_usd="40.00",
                )

            # Valid APPROVED transition (zero raw secret token persisted on disk or returned in JSON!)
            raw_token = "HUMAN-SPEND-SECRET-TOKEN-99"
            approved = store.advance_order(
                "ORD-NODE0-PCB-001",
                "APPROVED",
                actor="ops-alice",
                spend_approval_token=raw_token,
                approved_by="ops-alice",
                max_spend_usd="50.00",
                note="Approved for Node-0 pilot run",
            )
            self.assertEqual(approved["state"], "APPROVED")
            self.assertEqual(approved["approved_by"], "ops-alice")
            self.assertEqual(approved["max_spend_usd"], "50.00")
            self.assertEqual(approved["spend_approval_token_sha256"], hashlib.sha256(raw_token.encode()).hexdigest())
            self.assertNotIn(raw_token, json.dumps(approved))
            self.assertNotIn(raw_token.encode(), db_path.read_bytes())

            # Cannot jump directly APPROVED -> PLACED without ORDER_PACK_EXPORTED
            with self.assertRaises(InvalidTransitionError):
                store.advance_order(
                    "ORD-NODE0-PCB-001",
                    "PLACED",
                    spend_approval_token=raw_token,
                    approved_by="ops-alice",
                    max_spend_usd="50.00",
                )

            # ORDER_PACK_EXPORTED
            pack_ev = hashlib.sha256(b"gerbers_jlc.zip").hexdigest()
            exported = store.advance_order(
                "ORD-NODE0-PCB-001",
                "ORDER_PACK_EXPORTED",
                actor="fab-pack-exporter",
                evidence_sha256=pack_ev,
                note="Exported JLC Gerber+BOM+CPL pack",
            )
            self.assertEqual(exported["state"], "ORDER_PACK_EXPORTED")

            # Fail-closed Human Spend Gate on PLACED too
            with self.assertRaises(SpendGateError):
                store.advance_order("ORD-NODE0-PCB-001", "PLACED", actor="ops-alice")
            with self.assertRaises(SpendGateError):
                store.advance_order(
                    "ORD-NODE0-PCB-001",
                    "PLACED",
                    spend_approval_token=raw_token,
                    approved_by="ops-alice",
                    max_spend_usd="42.49",
                )

            # Complete full physical fulfillment journey through CN Consolidation Hub & Metrology PASS
            store.advance_order(
                "ORD-NODE0-PCB-001",
                "PLACED",
                actor="ops-alice",
                spend_approval_token=raw_token,
                approved_by="ops-alice",
                max_spend_usd="50.00",
                note="Submitted to factory portal",
            )
            store.advance_order(
                "ORD-NODE0-PCB-001",
                "SHIPPED",
                actor="jlcpcb",
                tracking_number="SF100200300CN",
                carrier="SF-Express",
            )
            store.advance_order(
                "ORD-NODE0-PCB-001",
                "CONSOLIDATION_INBOUND",
                actor="cn_consolidation_hub",
                consolidation_bundle_id="CNB-20261230-NODE0",
                tracking_number="SF100200300CN",
                carrier="SF-Express",
            )
            store.advance_order(
                "ORD-NODE0-PCB-001",
                "CONSOLIDATION_OUTBOUND",
                actor="cn_consolidation_hub",
                consolidation_bundle_id="CNB-20261230-NODE0",
                tracking_number="DHL9988776655",
                carrier="DHL-Express",
            )
            store.advance_order(
                "ORD-NODE0-PCB-001",
                "DELIVERED",
                actor="dhl-webhook",
                tracking_number="DHL9988776655",
                carrier="DHL-Express",
            )
            caliper_ev = hashlib.sha256(b"caliper-pass-photo").hexdigest()
            passed = store.advance_order(
                "ORD-NODE0-PCB-001",
                "METROLOGY_PASS",
                actor="human-metrology-qa",
                evidence_sha256=caliper_ev,
                note="Outer 54.02x38.01mm within tolerance, 12V rail verified",
            )
            self.assertEqual(passed["state"], "METROLOGY_PASS")
            self.assertTrue(passed["is_terminal"])
            self.assertEqual(passed["allowed_next_states"], [])
            self.assertEqual(passed["tracking_number"], "DHL9988776655")
            self.assertEqual(passed["carrier"], "DHL-Express")
            self.assertEqual(passed["evidence_sha256"], caliper_ev)
            self.assertEqual(passed["event_count"], 9)
            self.assertTrue(passed["audit_chain_valid"])

            # Terminal state rejects CANCELLED and REWORK_REQUIRED
            with self.assertRaises(InvalidTransitionError):
                store.advance_order("ORD-NODE0-PCB-001", "CANCELLED")
            with self.assertRaises(InvalidTransitionError):
                store.advance_order("ORD-NODE0-PCB-001", "REWORK_REQUIRED")

            # Also verify IN_PRODUCTION + REWORK_REQUIRED loop
            o2 = store.create_order(
                order_id="ORD-REWORK-001",
                provider_id="xometry",
                process="cnc_alu",
                estimated_landed_usd="35.00",
            )
            self.assertEqual(o2["state"], "QUOTED")
            store.advance_order("ORD-REWORK-001", "APPROVED", spend_approval_token="TOK-2", approved_by="qa", max_spend_usd="40.00")
            store.advance_order("ORD-REWORK-001", "ORDER_PACK_EXPORTED")
            store.advance_order("ORD-REWORK-001", "PLACED", spend_approval_token="TOK-2", approved_by="qa", max_spend_usd="40.00")
            store.advance_order("ORD-REWORK-001", "IN_PRODUCTION")
            store.advance_order("ORD-REWORK-001", "SHIPPED", tracking_number="UPS123", carrier="UPS")
            store.advance_order("ORD-REWORK-001", "DELIVERED")
            store.advance_order("ORD-REWORK-001", "REWORK_REQUIRED", note="Hole tolerance +0.3mm")
            store.advance_order("ORD-REWORK-001", "IN_PRODUCTION", note="Factory remachining")
            store.advance_order("ORD-REWORK-001", "SHIPPED", tracking_number="UPS456", carrier="UPS")
            store.advance_order("ORD-REWORK-001", "DELIVERED")
            final2 = store.advance_order("ORD-REWORK-001", "METROLOGY_PASS", evidence_sha256=caliper_ev)
            self.assertEqual(final2["state"], "METROLOGY_PASS")
            self.assertTrue(verify_order_audit_chain("ORD-REWORK-001", db_path=db_path)["valid"])

    def test_order_audit_chain_tamper_detection_and_multi_part_assembly_orders(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            order_db = td_p / "assembly_orders.db"
            router = RealWorldRouter(
                router_env_path=td_p / "router.env",
                fab_env_path=td_p / "fab.env",
                plugins_dir=td_p / "plugins",
                cache_db_path=td_p / "cache.db",
                order_db_path=order_db,
            )

            # Create multi-part Node-0 assembly order with linked child sub-orders & CN consolidation bundle
            plan = router.plan_assembly(NODE0_FULL_ASSEMBLY_PRESET, strategy="balanced")
            asm_order = router.create_assembly_order(plan, order_id="ORD-ASM-NODE0-01")
            self.assertTrue(asm_order["ok"])
            self.assertEqual(asm_order["order_kind"], "assembly")
            self.assertEqual(asm_order["child_count"], 5)
            bundle_id = asm_order["consolidation_bundle_id"]
            self.assertIsNotNone(bundle_id)
            self.assertEqual(asm_order["consolidation_hub_provider"], "cn_consolidation_hub")
            self.assertGreaterEqual(asm_order["consolidation_bundle"]["member_count"], 2)

            # Advance one child sub-order through consolidation inbound
            cn_child_id = asm_order["consolidation_bundle"]["members"][0]["order_id"]
            router.advance_order(cn_child_id, "APPROVED", spend_approval_token="TOK-ASM", approved_by="lead", max_spend_usd="200.00")
            router.advance_order(cn_child_id, "ORDER_PACK_EXPORTED")
            router.advance_order(cn_child_id, "PLACED", spend_approval_token="TOK-ASM", approved_by="lead", max_spend_usd="200.00")
            router.advance_order(cn_child_id, "SHIPPED", tracking_number="CN-TRK-01", carrier="SF")
            router.advance_order(cn_child_id, "CONSOLIDATION_INBOUND", consolidation_bundle_id=bundle_id)

            refreshed_asm = router.get_order("ORD-ASM-NODE0-01")
            self.assertEqual(refreshed_asm["assembly_progress"]["by_state"]["CONSOLIDATION_INBOUND"], 1)
            self.assertTrue(router.verify_order_audit_chain(cn_child_id)["valid"])

            # Tamper 1: Alter tracking_number directly in SQLite order_events -> MUST fail verification!
            conn = sqlite3.connect(str(order_db))
            try:
                conn.execute(
                    "UPDATE order_events SET tracking_number = 'TAMPERED-TRK' WHERE order_id = ? AND to_state = 'SHIPPED'",
                    (cn_child_id,),
                )
                conn.commit()
                ver_tampered = router.verify_order_audit_chain(cn_child_id)
                self.assertFalse(ver_tampered["valid"])
                self.assertTrue(any("tamper" in e.lower() for e in ver_tampered["errors"]))

                # Restore tracking_number, then Tamper 2: Forge orders.state directly in orders table!
                conn.execute(
                    "UPDATE order_events SET tracking_number = 'CN-TRK-01' WHERE order_id = ? AND to_state = 'SHIPPED'",
                    (cn_child_id,),
                )
                conn.execute("UPDATE orders SET state = 'METROLOGY_PASS' WHERE order_id = ?", (cn_child_id,))
                conn.commit()
                ver_state_tamper = router.verify_order_audit_chain(cn_child_id)
                self.assertFalse(ver_state_tamper["valid"])
                self.assertTrue(any("state mismatch" in e.lower() for e in ver_state_tamper["errors"]))
            finally:
                conn.close()

    def test_cli_cache_stats_and_order_lifecycle_commands(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            env = {
                **os.environ,
                "RWC_ROUTER_ENV_PATH": str(td_p / "router.env"),
                "RWC_FAB_ENV_PATH": str(td_p / "fab.env"),
                "RWC_ROUTER_PLUGINS_DIR": str(td_p / "plugins"),
                "RWC_ROUTER_CACHE_DB": str(td_p / "cli_cache.db"),
                "RWC_ROUTER_ORDER_DB": str(td_p / "cli_orders.db"),
            }
            # Route once to populate cache, then run cache-stats
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(HERE / "router.py"),
                    "route",
                    "--json",
                    json.dumps({"process": "pcb_bare", "layers": 2, "width_mm": 54, "height_mm": 38, "quantity": 5}),
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                env=env,
            )
            cs_proc = subprocess.run(
                [sys.executable, "-B", str(HERE / "router.py"), "cache-stats"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                env=env,
            )
            cs_out = json.loads(cs_proc.stdout)
            self.assertTrue(cs_out["ok"])
            self.assertEqual(cs_out["journal_mode"], "wal")
            self.assertGreaterEqual(cs_out["total_entries"], 4)

            # order-create
            oc_proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(HERE / "router.py"),
                    "order-create",
                    "--order-id",
                    "ORD-CLI-001",
                    "--provider",
                    "jlcpcb",
                    "--process",
                    "pcb_smt",
                    "--amount",
                    "25.00",
                    "--title",
                    "CLI Test PCB",
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                env=env,
            )
            self.assertEqual(json.loads(oc_proc.stdout)["state"], "QUOTED")

            # order-advance APPROVED blocked without spend token -> non-zero exit code
            oa_blocked = subprocess.run(
                [sys.executable, "-B", str(HERE / "router.py"), "order-advance", "ORD-CLI-001", "APPROVED"],
                capture_output=True,
                text=True,
                timeout=15,
                env=env,
            )
            self.assertNotEqual(oa_blocked.returncode, 0)
            self.assertFalse(json.loads(oa_blocked.stdout)["ok"])

            # order-advance APPROVED succeeds with spend token
            oa_ok = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(HERE / "router.py"),
                    "order-advance",
                    "ORD-CLI-001",
                    "APPROVED",
                    "--spend-token",
                    "CLI-TOK-01",
                    "--approved-by",
                    "cli-operator",
                    "--max-spend",
                    "30.00",
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                env=env,
            )
            self.assertEqual(json.loads(oa_ok.stdout)["state"], "APPROVED")

            # order-list & order-get
            ol_proc = subprocess.run(
                [sys.executable, "-B", str(HERE / "router.py"), "order-list", "--state", "APPROVED"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                env=env,
            )
            self.assertEqual(json.loads(ol_proc.stdout)["count"], 1)

            og_proc = subprocess.run(
                [sys.executable, "-B", str(HERE / "router.py"), "order-get", "ORD-CLI-001"],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
                env=env,
            )
            og_out = json.loads(og_proc.stdout)
            self.assertTrue(og_out["audit_chain_valid"])
            self.assertEqual(og_out["event_count"], 2)


if __name__ == "__main__":
    unittest.main()
