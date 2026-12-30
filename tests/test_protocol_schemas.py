#!/usr/bin/env python3
"""Machine-verifiable tests for the RealWorldClaw Open Protocol Suite v1.0.

Pure Python stdlib `unittest` suite (runs cleanly under `python3 -O -m unittest`):
  1. Verifies all 4 JSON Schema Draft 2020-12 files parse cleanly, declare canonical `$id`/`$defs`,
     contain zero broken internal `$ref` pointers, and uphold public-repo hygiene.
  2. Validates REAL live payloads produced in-memory by:
       - `software/realworld-router/router.py` (PCB, FDM, FDM failover, CNC, BOM, consolidation,
         human dispatch, provider catalog, and >48V safety block)
       - `software/edge-daemon/rwc_edge.py` (`UnsStateStore.snapshot()` and `trigger_estop_all()`)
       - `software/fab-api/rwc_fab.py` + `software/soul-runtime/rwc_metrology.py`
         (real `WorkOrderEnvelope`, single-use `WorkerTokenScope`, and `MetrologySettlement`)
       - `hardware/node-0/{compile_node0_enclosure,compile_node0_pcb}.py`
         (real compiled `RWAP v1` `stl_3d_cad` & `gerber_2d_cam` `PhysicalArtifact` records)
  3. Asserts negative cases FAIL validation (forged `quote_source`, missing `sha256` on
     `physical_truth`, `>48V` bypass, SSRF/cleartext endpoints, `printed != certified` bypass,
     invalid UNS topic hierarchy, read-only actuation bypass, and invalid escrow release).
"""
from __future__ import annotations

import hashlib
import json
import math
import pathlib
import re
import sys
import tempfile
import unittest
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMAS_DIR = REPO_ROOT / "schemas"
SPEC_DOC = REPO_ROOT / "docs" / "specs" / "RWC_PROTOCOL_SUITE_v1.md"

for _mod_dir in (
    REPO_ROOT / "software" / "realworld-router",
    REPO_ROOT / "software" / "edge-daemon",
    REPO_ROOT / "software" / "fab-api",
    REPO_ROOT / "software" / "soul-runtime",
    REPO_ROOT / "hardware" / "node-0",
):
    if str(_mod_dir) not in sys.path:
        sys.path.insert(0, str(_mod_dir))

import compile_node0_enclosure  # noqa: E402
import compile_node0_pcb  # noqa: E402
import plugin_registry  # noqa: E402
import rwc_edge  # noqa: E402
import rwc_fab  # noqa: E402
import rwc_metrology  # noqa: E402
import rwc_soul  # noqa: E402
from router import NODE0_FULL_ASSEMBLY_PRESET, RealWorldRouter  # noqa: E402

SCHEMA_FILES = {
    "rwrp": SCHEMAS_DIR / "rwc-router.v1.schema.json",
    "rwdp": SCHEMAS_DIR / "rwc-dispatch.v1.schema.json",
    "rwup": SCHEMAS_DIR / "rwc-edge-uns.v1.schema.json",
    "rwap": SCHEMAS_DIR / "rwc-physical-artifact.v1.schema.json",
}

try:
    import jsonschema as _jsonschema  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - stdlib path is primary
    _jsonschema = None


# ---------------------------------------------------------------------------
# Pure-Stdlib JSON Schema Draft 2020-12 Validator
# ---------------------------------------------------------------------------


def _json_equal(a: Any, b: Any) -> bool:
    """Strict JSON equality distinguishing bool from int/float."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_json_equal(a[k], b[k]) for k in a)
    return a == b


def _check_json_type(instance: Any, expected_type: str) -> bool:
    if expected_type == "null":
        return instance is None
    if expected_type == "boolean":
        return isinstance(instance, bool)
    if expected_type == "integer":
        return isinstance(instance, int) and not isinstance(instance, bool)
    if expected_type == "number":
        return isinstance(instance, (int, float)) and not isinstance(instance, bool) and math.isfinite(float(instance))
    if expected_type == "string":
        return isinstance(instance, str)
    if expected_type == "array":
        return isinstance(instance, list)
    if expected_type == "object":
        return isinstance(instance, dict)
    raise ValueError(f"Unsupported JSON Schema type: {expected_type!r}")


def resolve_ref(ref: str, root_schema: dict[str, Any]) -> Any:
    """Resolve an internal JSON Pointer `#/...` within `root_schema`."""
    if not ref.startswith("#/"):
        raise ValueError(f"Only internal '#/' $ref pointers are supported: {ref!r}")
    node: Any = root_schema
    for raw_part in ref[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            raise KeyError(f"Unresolvable $ref pointer {ref!r} at segment {part!r}")
        node = node[part]
    return node


def validate_schema(
    instance: Any,
    schema: dict[str, Any] | bool,
    *,
    root_schema: dict[str, Any] | None = None,
    path: str = "$",
) -> list[str]:
    """Validate `instance` against a JSON Schema Draft 2020-12 document; returns error list."""
    if isinstance(schema, bool):
        return [] if schema else [f"{path}: rejected by boolean false schema"]

    root = root_schema if root_schema is not None else schema
    errors: list[str] = []

    if "$ref" in schema:
        target = resolve_ref(schema["$ref"], root)
        errors.extend(validate_schema(instance, target, root_schema=root, path=path))

    if "const" in schema and not _json_equal(instance, schema["const"]):
        errors.append(f"{path}: expected const {schema['const']!r}, got {instance!r}")

    if "enum" in schema and not any(_json_equal(instance, opt) for opt in schema["enum"]):
        errors.append(f"{path}: value {instance!r} not in enum {schema['enum']!r}")

    if "type" in schema:
        allowed_types = [schema["type"]] if isinstance(schema["type"], str) else list(schema["type"])
        if not any(_check_json_type(instance, t) for t in allowed_types):
            errors.append(f"{path}: expected type {allowed_types!r}, got {type(instance).__name__} ({instance!r})")
            return errors

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: string length {len(instance)} < minLength {schema['minLength']}")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append(f"{path}: string length {len(instance)} > maxLength {schema['maxLength']}")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            errors.append(f"{path}: string {instance!r} does not match pattern {schema['pattern']!r}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: {instance} < minimum {schema['minimum']}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: {instance} > maximum {schema['maximum']}")
        if "exclusiveMinimum" in schema and instance <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: {instance} <= exclusiveMinimum {schema['exclusiveMinimum']}")
        if "exclusiveMaximum" in schema and instance >= schema["exclusiveMaximum"]:
            errors.append(f"{path}: {instance} >= exclusiveMaximum {schema['exclusiveMaximum']}")
        if "multipleOf" in schema:
            step = schema["multipleOf"]
            rem = abs(instance % step)
            if rem > 1e-9 and abs(rem - step) > 1e-9:
                errors.append(f"{path}: {instance} is not a multiple of {step}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: array len {len(instance)} < minItems {schema['minItems']}")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append(f"{path}: array len {len(instance)} > maxItems {schema['maxItems']}")
        if schema.get("uniqueItems"):
            for i in range(len(instance)):
                for j in range(i + 1, len(instance)):
                    if _json_equal(instance[i], instance[j]):
                        errors.append(f"{path}: duplicate array items at [{i}] and [{j}]")
                        break
        prefix_items = schema.get("prefixItems")
        prefix_len = 0
        if isinstance(prefix_items, list):
            prefix_len = len(prefix_items)
            for idx, sub in enumerate(prefix_items):
                if idx < len(instance):
                    errors.extend(validate_schema(instance[idx], sub, root_schema=root, path=f"{path}[{idx}]"))
        if "items" in schema:
            item_schema = schema["items"]
            for idx in range(prefix_len, len(instance)):
                errors.extend(validate_schema(instance[idx], item_schema, root_schema=root, path=f"{path}[{idx}]"))

    if isinstance(instance, dict):
        if "minProperties" in schema and len(instance) < schema["minProperties"]:
            errors.append(f"{path}: object has {len(instance)} properties < minProperties {schema['minProperties']}")
        if "maxProperties" in schema and len(instance) > schema["maxProperties"]:
            errors.append(f"{path}: object has {len(instance)} properties > maxProperties {schema['maxProperties']}")
        for req_key in schema.get("required", []):
            if req_key not in instance:
                errors.append(f"{path}: missing required property {req_key!r}")
        for dep_key, dep_list in (schema.get("dependentRequired") or {}).items():
            if dep_key in instance:
                for needed in dep_list:
                    if needed not in instance:
                        errors.append(f"{path}: property {dep_key!r} requires {needed!r}")

        props = schema.get("properties") or {}
        pat_props = schema.get("patternProperties") or {}
        add_props = schema.get("additionalProperties", True)

        for key, val in instance.items():
            matched = False
            if key in props:
                matched = True
                errors.extend(validate_schema(val, props[key], root_schema=root, path=f"{path}.{key}"))
            for pat, sub in pat_props.items():
                if re.search(pat, key) is not None:
                    matched = True
                    errors.extend(validate_schema(val, sub, root_schema=root, path=f"{path}.{key}"))
            if not matched:
                if add_props is False:
                    errors.append(f"{path}: additional property {key!r} is not allowed")
                elif isinstance(add_props, dict):
                    errors.extend(validate_schema(val, add_props, root_schema=root, path=f"{path}.{key}"))

    for idx, sub in enumerate(schema.get("allOf") or []):
        errors.extend(validate_schema(instance, sub, root_schema=root, path=f"{path}<allOf[{idx}]>"))

    if "anyOf" in schema:
        sub_results = [validate_schema(instance, sub, root_schema=root, path=path) for sub in schema["anyOf"]]
        if all(bool(res) for res in sub_results):
            errors.append(f"{path}: failed all {len(sub_results)} anyOf branches ({sub_results[0][0]})")

    if "oneOf" in schema:
        sub_results = [validate_schema(instance, sub, root_schema=root, path=path) for sub in schema["oneOf"]]
        passed = sum(1 for res in sub_results if not res)
        if passed != 1:
            detail = sub_results[0][0] if passed == 0 and sub_results else f"matched {passed} branches"
            errors.append(f"{path}: expected exactly 1 oneOf match, got {passed} ({detail})")

    if "not" in schema:
        not_errs = validate_schema(instance, schema["not"], root_schema=root, path=path)
        if not not_errs:
            errors.append(f"{path}: matched forbidden 'not' subschema")

    if "if" in schema:
        cond_errs = validate_schema(instance, schema["if"], root_schema=root, path=path)
        if not cond_errs:
            if "then" in schema:
                errors.extend(validate_schema(instance, schema["then"], root_schema=root, path=f"{path}<then>"))
        elif "else" in schema:
            errors.extend(validate_schema(instance, schema["else"], root_schema=root, path=f"{path}<else>"))

    return errors


def validate_against_def(instance: Any, root_schema: dict[str, Any], def_name: str | None = None) -> list[str]:
    """Validate via stdlib validator and cross-check with `jsonschema` when installed."""
    target: dict[str, Any] = root_schema if def_name is None else {"$ref": f"#/$defs/{def_name}"}
    errs = validate_schema(instance, target, root_schema=root_schema)
    if _jsonschema is not None and def_name is None:
        v = _jsonschema.Draft202012Validator(root_schema)
        js_errs = [e.message for e in v.iter_errors(instance)]
        if bool(errs) != bool(js_errs):
            errs.append(f"validator parity mismatch: stdlib={errs!r} vs jsonschema={js_errs!r}")
    return errs


def _collect_refs(node: Any) -> list[str]:
    refs: list[str] = []
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str):
            refs.append(node["$ref"])
        for val in node.values():
            refs.extend(_collect_refs(val))
    elif isinstance(node, list):
        for item in node:
            refs.extend(_collect_refs(item))
    return refs


# ---------------------------------------------------------------------------
# Protocol Suite Verification Tests
# ---------------------------------------------------------------------------


class TestProtocolSchemas(unittest.TestCase):
    schemas: dict[str, dict[str, Any]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.schemas = {
            key: json.loads(path.read_text(encoding="utf-8"))
            for key, path in SCHEMA_FILES.items()
        }

    def assertValid(self, instance: Any, schema_key: str, def_name: str | None = None) -> None:  # noqa: N802
        errs = validate_against_def(instance, self.schemas[schema_key], def_name)
        self.assertEqual(errs, [], f"Expected valid {schema_key}/{def_name or 'root'}, got errors:\n" + "\n".join(errs))

    def assertInvalid(self, instance: Any, schema_key: str, def_name: str | None = None) -> None:  # noqa: N802
        errs = validate_against_def(instance, self.schemas[schema_key], def_name)
        self.assertNotEqual(errs, [], f"Expected INVALID {schema_key}/{def_name or 'root'}, but validation passed!")

    # --- 1. Structural & Hygiene Tests ---

    def test_all_four_schemas_are_valid_draft_2020_12_with_resolvable_refs(self) -> None:
        seen_ids: set[str] = set()
        for key, doc in self.schemas.items():
            self.assertEqual(doc.get("$schema"), "https://json-schema.org/draft/2020-12/schema", key)
            sid = doc.get("$id", "")
            self.assertRegex(sid, r"^https://realworldclaw\.com/schemas/rwc-[a-z-]+/v1\.0\.0$")
            self.assertNotIn(sid, seen_ids)
            seen_ids.add(sid)
            self.assertIsInstance(doc.get("$defs"), dict)
            self.assertGreaterEqual(len(doc["$defs"]), 8)
            for ref in _collect_refs(doc):
                resolved = resolve_ref(ref, doc)
                self.assertIsInstance(resolved, dict, f"Broken $ref {ref} in {key}")

    def test_public_repo_hygiene_across_protocol_suite_deliverables(self) -> None:
        forbidden = [
            "xelect" + "buy",
            "open" + "claw",
            "world-" + "factory",
            "\u4e16\u754c\u5de5\u5382",
            "\u4e0d\u53ef\u601d\u8bae",
            "/" + "users/",
        ]
        targets = [*SCHEMA_FILES.values(), SPEC_DOC, pathlib.Path(__file__).resolve()]
        for path in targets:
            self.assertTrue(path.is_file(), f"Missing deliverable: {path}")
            low = path.read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, low, f"Forbidden term {term!r} found in {path.name}")

    # --- 2. RWRP v1: Live RealWorld Router Payloads ---

    def test_rwrp_validates_live_router_outputs_across_all_processes_and_safety_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            router = RealWorldRouter(router_env_path=td_p / "r.env", fab_env_path=td_p / "f.env")

            # Live provider catalog
            catalog = router.list_providers()
            self.assertValid(catalog, "rwrp", "ProviderCatalogResponse")
            self.assertValid(catalog, "rwrp")

            # Live route_job across PCB, FDM, FDM failover, CNC, BOM, Consolidation, Human Dispatch
            jobs = [
                {"process": "pcb_bare", "layers": 2, "width_mm": 54.0, "height_mm": 38.0, "quantity": 5, "destination_country": "US"},
                {"process": "pcb_smt", "layers": 2, "width_mm": 54.0, "height_mm": 38.0, "quantity": 5, "destination_country": "US", "bom": [{"designator": "U1", "lcsc_part": "C2913202"}]},
                {"process": "3dp_fdm", "dimensions_mm": [64.0, 46.0, 28.0], "material": "PLA", "quantity": 1, "destination_country": "US"},
                {"process": "3dp_fdm", "dimensions_mm": [300.0, 120.0, 40.0], "material": "PLA", "quantity": 1, "destination_country": "US"},
                {"process": "cnc_alu", "dimensions_mm": [64.0, 46.0, 28.0], "material": "6061-T6", "quantity": 2, "destination_country": "US"},
                {"process": "parts_bom", "destination_country": "US", "parts": [{"mpn": "ESP32-S3-WROOM-1-N16R8", "quantity": 2}]},
                {"process": "consolidation", "destination_country": "US", "sub_orders": [{"name": "Node-0 PCB", "supplier": "jlcpcb", "mass_g": 95, "hs_code": "8534.00"}]},
                {"process": "human_assembly", "bounty_usd": "15.00", "destination_country": "US"},
            ]
            for req in jobs:
                self.assertValid(req, "rwrp", "RouteRequest")
                self.assertValid(req, "rwrp")
                decision = router.route_job(req, strategy="balanced")
                self.assertTrue(decision["ok"], f"Expected ok=True for {req['process']}")
                self.assertValid(decision, "rwrp", "RouteDecision")
                self.assertValid(decision, "rwrp")
                self.assertValid(decision["selected"], "rwrp", "ProviderQuote")
                self.assertValid(decision["selected"], "rwrp")

            # Live >48V fail-closed safety block
            blocked = router.route_job({"process": "pcb_smt", "voltage_v": 220.0, "width_mm": 50.0, "height_mm": 50.0})
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["code"], "SAFETY_POLICY_BLOCKED")
            self.assertValid(blocked, "rwrp", "RouteDecision")
            self.assertValid(blocked, "rwrp")

            # Live provider readiness & circuit-breaker probe (zero-spend)
            probe = router.probe_providers(include_network=False)
            self.assertValid(probe, "rwrp", "ProviderProbeResponse")
            self.assertValid(probe, "rwrp")

            # Live multi-part AssemblyRoutePlan produced directly by router.plan_assembly()
            self.assertValid(NODE0_FULL_ASSEMBLY_PRESET, "rwrp", "AssemblyRouteRequest")
            self.assertValid(NODE0_FULL_ASSEMBLY_PRESET, "rwrp")
            for strat in ("balanced", "cheapest", "fastest", "local_first"):
                live_plan = router.plan_assembly(NODE0_FULL_ASSEMBLY_PRESET, strategy=strat)
                self.assertTrue(live_plan["ok"], f"plan_assembly failed for {strat}")
                self.assertValid(live_plan, "rwrp", "AssemblyRoutePlan")
                self.assertValid(live_plan, "rwrp")

            # Live >48V fail-closed assembly rejection
            unsafe_assembly = {**NODE0_FULL_ASSEMBLY_PRESET, "voltage_v": 220.0}
            self.assertInvalid(unsafe_assembly, "rwrp", "AssemblyRouteRequest")
            blocked_plan = router.plan_assembly(unsafe_assembly, strategy="balanced")
            self.assertFalse(blocked_plan["ok"])
            self.assertValid(blocked_plan, "rwrp", "AssemblyRoutePlan")
            self.assertValid(blocked_plan, "rwrp")

            # Live normalized third-party plugin manifest & plugin quote
            normalized_plugin = plugin_registry.validate_provider_manifest(
                {
                    "schema": "rwrp.provider.v1",
                    "id": "alpine_cnc_live",
                    "display_name": "Alpine CNC Shop",
                    "domain": "mech_3dp_cnc",
                    "region": "DE",
                    "supported_processes": ["cnc_alu"],
                    "max_voltage_v": 48,
                    "pricing_model": {"setup_usd": 12.0, "unit_base_usd": 7.5, "per_cm3_usd": 0.15, "build_days": 3},
                }
            )
            self.assertValid(normalized_plugin, "rwrp", "ProviderManifest")
            self.assertValid(normalized_plugin, "rwrp")
            plugin_quote = plugin_registry.quote_plugin_provider(
                normalized_plugin,
                {"process": "cnc_alu", "dimensions_mm": [64.0, 46.0, 28.0], "quantity": 1},
                destination_country="DE",
            )
            self.assertValid(plugin_quote, "rwrp", "ProviderQuote")
            self.assertValid(plugin_quote, "rwrp")

    def test_rwrp_validates_third_party_provider_manifest_and_rejects_violations(self) -> None:
        valid_manifest = {
            "schema": "rwrp.provider.v1",
            "id": "nordic_cnc_demo",
            "display_name": "Nordic CNC Demo Shop",
            "domain": "mech_3dp_cnc",
            "mode": "DIRECT_API",
            "region": "SE",
            "supported_processes": ["cnc_alu", "sheet_metal"],
            "max_voltage_v": 48,
            "http_quote_endpoint": "https://api.nordic-cnc.example/v1/quote",
            "auth_env_vars": ["NORDIC_CNC_KEY"],
            "pricing_model": {
                "currency": "USD",
                "setup_fee_usd": "15.00",
                "unit_base_usd": "8.00",
                "build_days": 3,
            },
        }
        self.assertValid(valid_manifest, "rwrp", "ProviderManifest")
        self.assertValid(valid_manifest, "rwrp")

        # Negative: max_voltage_v > 48 forbidden on ProviderManifest
        self.assertInvalid({**valid_manifest, "max_voltage_v": 110}, "rwrp", "ProviderManifest")
        # Negative: non-HTTPS endpoint on DIRECT_API rejected
        self.assertInvalid({**valid_manifest, "http_quote_endpoint": "http://api.nordic-cnc.example/quote"}, "rwrp", "ProviderManifest")
        # Negative: private-IP SSRF endpoint rejected even on HTTPS
        self.assertInvalid({**valid_manifest, "http_quote_endpoint": "https://192.168.1.50/quote"}, "rwrp", "ProviderManifest")
        # Positive: loopback HTTP explicitly allowed ONLY for LOCAL_EDGE
        local_manifest = {
            **valid_manifest,
            "id": "local_klipper_cell",
            "mode": "LOCAL_EDGE",
            "region": "LOCAL",
            "supported_processes": ["3dp_fdm"],
            "http_quote_endpoint": "http://127.0.0.1:8780/quote",
        }
        self.assertValid(local_manifest, "rwrp", "ProviderManifest")

        # Negative: forged quote_source on ProviderQuote
        router = RealWorldRouter()
        live_quote = router.route_job({"process": "3dp_fdm", "dimensions_mm": [40, 40, 20]})["selected"]
        self.assertValid(live_quote, "rwrp", "ProviderQuote")
        self.assertInvalid({**live_quote, "quote_source": "synthetic_live_api"}, "rwrp", "ProviderQuote")

        # Negative: >48V bypass on RouteRequest (missing or false licensed_electrician_cert)
        self.assertInvalid({"process": "pcb_smt", "voltage_v": 220.0}, "rwrp", "RouteRequest")
        self.assertInvalid({"process": "pcb_smt", "voltage_v": 120.0, "licensed_electrician_cert": False}, "rwrp", "RouteRequest")
        # Positive: certified high-voltage passes request schema
        self.assertValid({"process": "pcb_smt", "voltage_v": 120.0, "licensed_electrician_cert": True}, "rwrp", "RouteRequest")

        # Negative: RouteDecision fail-closed violation (compliance.allowed=false yet ok=true)
        bad_decision = router.route_job({"process": "pcb_smt", "voltage_v": 220.0})
        bad_decision["ok"] = True
        self.assertInvalid(bad_decision, "rwrp", "RouteDecision")

    # --- 3. RWDP v1: Live Dispatch Work Order, Token Scope, Metrology & Escrow ---

    def test_rwdp_validates_live_work_order_token_metrology_and_escrow_and_rejects_violations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rt = pathlib.Path(td) / "rt"
            rwc_soul.bootstrap_runtime(rt, instance_id="rwc-proto-test", owner="qa")

            wo_res = rwc_fab.dispatch_human_work_order(
                {
                    "title": "Node-0 Caliper Acceptance",
                    "instructions": "Measure outer X and verify 12V rail with nonce photo.",
                    "executor_tier": "H0_owner",
                    "bounty": "0.00",
                    "pre_registered_acceptance_criteria": {
                        "enclosure_outer_x_mm": {"nominal": 64.0, "pass_range_mm": [63.65, 64.35]},
                        "usb_pd_12v_rail_ok": {"criterion": "Multimeter reads 11.8V-12.2V"},
                    },
                    "skip_webhook": True,
                },
                rt,
            )
            wo_doc = json.loads((rt / wo_res["relative_path"]).read_text(encoding="utf-8"))
            self.assertValid(wo_doc, "rwdp", "WorkOrderEnvelope")
            self.assertValid(wo_doc, "rwdp")

            # Real single-use worker token stored in .wo_tokens.json
            token_store = json.loads((rt / "WORK_ORDERS" / ".wo_tokens.json").read_text(encoding="utf-8"))
            tok_rec = token_store["tokens"][wo_res["work_order_id"].lower()]
            self.assertValid(tok_rec, "rwdp", "WorkerTokenScope")
            self.assertValid(tok_rec, "rwdp")

            # Real metrology evaluation against a real photo file
            photo_path = pathlib.Path(td) / "caliper_proof.jpg"
            photo_path.write_bytes(rwc_edge.SIM_JPEG_BYTES)
            eval_res = rwc_metrology.evaluate_work_order(
                wo_doc,
                {"enclosure_outer_x_mm": 64.02, "usb_pd_12v_rail_ok": True},
                [photo_path],
            )
            settlement = {"schema": "rwdp.metrology_settlement.v1", "work_order_id": wo_res["work_order_id"], **eval_res}
            self.assertValid(settlement, "rwdp", "MetrologySettlement")
            self.assertValid(settlement, "rwdp")

            # Valid EscrowRecord transitions
            for state, verdict in [
                ("CREATED", None),
                ("FUNDED", None),
                ("CLAIMED", None),
                ("SUBMITTED", None),
                ("VERIFIED", "PASS"),
                ("RELEASED", "PASS"),
                ("REFUNDED", "REJECTED"),
            ]:
                esc = {
                    "schema": "rwdp.escrow.v1",
                    "tx_id": "tx-wo-001",
                    "work_order_id": wo_res["work_order_id"],
                    "escrow_state": state,
                    "bounty_usd": "15.00",
                    "currency": "USD",
                    "claim_ttl_s": 1800,
                    "settlement_verdict": verdict,
                    "updated_at": "2026-12-30T09:10:00Z",
                }
                self.assertValid(esc, "rwdp", "EscrowRecord")
                self.assertValid(esc, "rwdp")

            # Negative: >48V bypass on WorkOrderEnvelope
            self.assertInvalid({**wo_doc, "voltage_v": 240.0}, "rwdp", "WorkOrderEnvelope")
            # Negative: PASS settlement with zero photos or non-empty failures
            self.assertInvalid({**settlement, "photos": []}, "rwdp", "MetrologySettlement")
            self.assertInvalid({**settlement, "failures": ["out of range"]}, "rwdp", "MetrologySettlement")
            # Negative: invalid metrology verdict
            self.assertInvalid({**settlement, "verdict": "PROBABLY_FINE"}, "rwdp", "MetrologySettlement")
            # Negative: ArUco scale bar outside 99..101 mm
            bad_aruco = {
                **settlement,
                "aruco_calibration": {
                    "dictionary": "DICT_4X4_50",
                    "marker_ids": [0, 1, 2, 3],
                    "marker_size_mm": 50.0,
                    "ruler_verified_mm": 94.5,
                },
            }
            self.assertInvalid(bad_aruco, "rwdp", "MetrologySettlement")
            # Negative: RELEASED escrow without PASS verdict
            self.assertInvalid(
                {
                    "schema": "rwdp.escrow.v1",
                    "tx_id": "tx-wo-002",
                    "work_order_id": wo_res["work_order_id"],
                    "escrow_state": "RELEASED",
                    "bounty_usd": "15.00",
                    "currency": "USD",
                    "claim_ttl_s": 1800,
                    "settlement_verdict": "REWORK_REQUIRED",
                    "updated_at": "2026-12-30T09:10:00Z",
                },
                "rwdp",
                "EscrowRecord",
            )

    # --- 4. RWUP v1: Live Edge UNS Snapshot, E-STOP Receipt & Actuation Envelope ---

    def test_rwup_validates_live_edge_snapshot_and_estop_and_rejects_violations(self) -> None:
        store = rwc_edge.UnsStateStore(site="lab0", cell="fab1", telemetry_ttl_s=300.0)
        store.register_collector(rwc_edge.MockEdgeCollector("p2s-sim"))
        store.poll_all()

        snapshot = store.snapshot()
        self.assertValid(snapshot, "rwup", "EdgeSnapshot")
        self.assertValid(snapshot, "rwup")

        estop_receipt = store.trigger_estop_all("protocol_test_estop")
        self.assertValid(estop_receipt, "rwup", "EstopReceipt")
        self.assertValid(estop_receipt, "rwup")

        # Post-estop snapshot also validates
        post_estop_snap = store.snapshot()
        self.assertValid(post_estop_snap, "rwup", "EdgeSnapshot")

        # TTL policy & valid actuation envelopes
        ttl_policy = {
            "schema": "rwup.ttl_policy.v1",
            "telemetry_ttl_s": 300.0,
            "max_clock_skew_s": 60.0,
            "fail_closed_on_stale": True,
            "stale_camera_http_status": 410,
        }
        self.assertValid(ttl_policy, "rwup", "TtlFreshnessPolicy")

        token_sha = hashlib.sha256(b"human-approval-demo").hexdigest()
        human_gated_start = {
            "schema": "rwup.actuation_envelope.v1",
            "topic": "rwc/lab0/fab1/p2s-sim/actuation",
            "actuation_policy": "human_gated",
            "command": "start_job",
            "require_human_approval": True,
            "human_approval_token_sha256": token_sha,
            "telemetry_verified": True,
            "telemetry_age_s": 3.0,
            "telemetry_ttl_s": 300.0,
            "estop_active": False,
            "requested_at": "2026-12-30T09:10:00Z",
        }
        self.assertValid(human_gated_start, "rwup", "ActuationEnvelope")
        self.assertValid(human_gated_start, "rwup")

        # E-STOP always allowed even under read_only + unverified telemetry
        estop_cmd = {
            **human_gated_start,
            "actuation_policy": "read_only",
            "command": "emergency_stop",
            "require_human_approval": False,
            "human_approval_token_sha256": None,
            "telemetry_verified": False,
            "estop_active": True,
        }
        self.assertValid(estop_cmd, "rwup", "ActuationEnvelope")

        # Negative: invalid UNS topic key in EdgeSnapshot
        bad_snap = json.loads(json.dumps(snapshot))
        bad_snap["topics"]["illegal/topic/without/rwc"] = next(iter(snapshot["topics"].values()))
        self.assertInvalid(bad_snap, "rwup", "EdgeSnapshot")

        # Negative: start_job under read_only policy MUST fail
        self.assertInvalid({**human_gated_start, "actuation_policy": "read_only"}, "rwup", "ActuationEnvelope")
        # Negative: start_job with estop_active=True MUST fail
        self.assertInvalid({**human_gated_start, "estop_active": True}, "rwup", "ActuationEnvelope")
        # Negative: human_gated start_job without approval token hash MUST fail
        self.assertInvalid({**human_gated_start, "human_approval_token_sha256": None}, "rwup", "ActuationEnvelope")

    # --- 5. RWAP v1: Real Compiled Physical Artifacts & Truth-Layer Firewall ---

    def test_rwap_validates_live_compiled_node0_stl_and_pcb_and_enforces_truth_firewall(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            enc_report = compile_node0_enclosure.compile_node0_enclosure(td_p / "enc")
            pcb_report = compile_node0_pcb.compile_node0_pcb(td_p / "pcb")

            stl_artifact = {
                "schema": "rwap.physical_artifact.v1",
                "artifact_id": "node0_enclosure",
                "display_name": "RWC Node-0 Calibrated Enclosure v0.1",
                "representation_class": "physical_truth",
                "truth_layer": "stl_3d_cad",
                "verification_state": "DESIGN_CAD",
                "sha256": enc_report["artifacts"]["stl"]["sha256"],
                "bounds_mm": enc_report["mesh"]["bbox_mm"],
                "filename": enc_report["artifacts"]["stl"]["filename"],
                "content_type": "model/stl",
                "bytes": enc_report["artifacts"]["stl"]["bytes"],
                "triangle_count": enc_report["mesh"]["triangle_count"],
                "vertex_count": enc_report["mesh"]["vertex_count"],
                "watertight": enc_report["mesh"]["watertight"],
                "volume_cm3": enc_report["mesh"]["volume_cm3"],
                "stl_url": "/rwc/physical-artifacts/stl?id=node0_enclosure",
                "provenance": {
                    "source": "hardware/node-0/compile_node0_enclosure.py",
                    "generated_at": "2026-12-30T09:10:00Z",
                    "node_id": enc_report["node_id"],
                    "calibration_applied": enc_report["calibration"]["calibrated"],
                },
            }
            self.assertValid(stl_artifact, "rwap", "PhysicalArtifact")
            self.assertValid(stl_artifact, "rwap")

            gerber_artifact = {
                "schema": "rwap.physical_artifact.v1",
                "artifact_id": "node0_controller_pcb",
                "display_name": "RWC Node-0 2L Controller PCB CAM Pack",
                "representation_class": "physical_truth",
                "truth_layer": "gerber_2d_cam",
                "verification_state": "DESIGN_CAD",
                "sha256": pcb_report["artifacts"]["gerbers_jlc.zip"]["sha256"],
                "bounds_mm": [
                    pcb_report["board_mm"]["width"],
                    pcb_report["board_mm"]["height"],
                    pcb_report["board_mm"]["thickness_mm"],
                ],
                "filename": "gerbers_jlc.zip",
                "content_type": "application/zip",
                "bytes": pcb_report["artifacts"]["gerbers_jlc.zip"]["bytes"],
                "layers": pcb_report["board_mm"]["layers"],
                "dfm_passed": pcb_report["dfm"]["passed"],
                "provenance": {
                    "source": "hardware/node-0/compile_node0_pcb.py",
                    "generated_at": "2026-12-30T09:10:00Z",
                    "node_id": pcb_report["node_id"],
                },
            }
            self.assertValid(gerber_artifact, "rwap", "PhysicalArtifact")

            # Valid 2.5D UI orchestration metaphor (explicitly non-physical)
            metaphor_card = {
                "schema": "rwap.physical_artifact.v1",
                "artifact_id": "workshop_2_5d_stage",
                "representation_class": "orchestration_metaphor",
                "metaphor_kind": "isometric_2_5d_workshop",
                "is_non_physical_metaphor": True,
                "truth_layer": None,
                "linked_truth_artifact_ids": ["node0_enclosure", "node0_controller_pcb"],
            }
            self.assertValid(metaphor_card, "rwap", "PhysicalArtifact")

            # Catalog containing physical truth + metaphor passes root validation
            catalog = {
                "ok": True,
                "schema": "rwap.catalog.v1",
                "generated_at": "2026-12-30T09:10:00Z",
                "artifacts": [stl_artifact, gerber_artifact, metaphor_card],
            }
            self.assertValid(catalog, "rwap", "PhysicalArtifactCatalog")
            self.assertValid(catalog, "rwap")

            # Workbench HTTP route payload shape (`representation_kind` + `provenance.generator`)
            workbench_catalog = {
                "ok": True,
                "schema": "rwap.physical_artifact.v1",
                "artifacts": [
                    {
                        "schema": "rwap.physical_artifact.v1",
                        "artifact_id": "node0_enclosure",
                        "display_name": "Node-0 Enclosure",
                        "truth_layer": "stl_3d_cad",
                        "representation_kind": "physical_truth",
                        "verification_state": "DESIGN_CAD",
                        "sha256": enc_report["artifacts"]["stl"]["sha256"],
                        "bounds_mm": enc_report["mesh"]["bbox_mm"],
                        "triangle_count": enc_report["mesh"]["triangle_count"],
                        "bytes": enc_report["artifacts"]["stl"]["bytes"],
                        "filename": "rwc_node0_enclosure.stl",
                        "stl_url": "/rwc/physical-artifacts/stl?id=node0_enclosure",
                        "provenance": {
                            "generator": "hardware/node-0/compile_node0_enclosure.py",
                            "calibrated": False,
                            "watertight": True,
                        },
                    }
                ],
            }
            self.assertValid(workbench_catalog, "rwap", "PhysicalArtifactCatalog")
            self.assertValid(workbench_catalog, "rwap")

            # Valid CERTIFIED_PASS with linked work_order_id + metrology photo SHA-256
            certified = json.loads(json.dumps(stl_artifact))
            certified["verification_state"] = "CERTIFIED_PASS"
            certified["provenance"]["work_order_id"] = "WO-20261230-001"
            certified["provenance"]["metrology_evidence_sha256"] = hashlib.sha256(b"caliper-photo").hexdigest()
            self.assertValid(certified, "rwap", "PhysicalArtifact")

            # Negative: missing sha256 on physical_truth MUST fail
            no_sha = dict(stl_artifact)
            del no_sha["sha256"]
            self.assertInvalid(no_sha, "rwap", "PhysicalArtifact")

            # Negative: malformed sha256 on physical_truth MUST fail
            self.assertInvalid({**stl_artifact, "sha256": "not-a-sha256"}, "rwap", "PhysicalArtifact")

            # Negative: invalid zero dimension in bounds_mm MUST fail
            self.assertInvalid({**stl_artifact, "bounds_mm": [64.0, 0.0, 28.0]}, "rwap", "PhysicalArtifact")

            # Negative: printed != certified — CERTIFIED_PASS without metrology evidence SHA-256 MUST fail
            fake_certified = json.loads(json.dumps(stl_artifact))
            fake_certified["verification_state"] = "CERTIFIED_PASS"
            self.assertInvalid(fake_certified, "rwap", "PhysicalArtifact")

            # Negative: 2.5D orchestration_metaphor masquerading as stl_3d_cad MUST fail
            self.assertInvalid({**metaphor_card, "truth_layer": "stl_3d_cad"}, "rwap", "PhysicalArtifact")

            # Negative: 2.5D orchestration_metaphor claiming CERTIFIED_PASS MUST fail
            self.assertInvalid({**metaphor_card, "verification_state": "CERTIFIED_PASS"}, "rwap", "PhysicalArtifact")


if __name__ == "__main__":
    unittest.main()
