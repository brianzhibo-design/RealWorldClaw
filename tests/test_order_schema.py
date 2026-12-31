#!/usr/bin/env python3
"""Machine-verifiable tests for RWC Order Lifecycle & Quote Cache Protocol (`rwrp.order.v1`).

Pure Python stdlib `unittest` suite (runs cleanly under `python3 -O -m unittest`):
  1. Validates `schemas/rwc-order.v1.schema.json` Draft 2020-12 structure, `$id`, `$defs`,
     internal `$ref` resolution, and public-repo hygiene across PR #196 deliverables.
  2. Exercises full positive lifecycle orders (`QUOTED` -> `METROLOGY_PASS`, CN consolidation
     route, `REWORK_REQUIRED` recovery loop, `CANCELLED` path, and child sub-orders linked to
     `parent_assembly_order_id`) with deterministic SHA-256 hash-chained `audit_chain[]`.
  3. Validates positive `QuoteCacheEntry` payloads (`local_edge`, `live_api`,
     `formula_estimate_pre_api`, fresh hit, stale SWR hit, and clean miss).
  4. Asserts strict negative cases FAIL validation:
       - plaintext secret / short / non-hex / uppercase `spend_approval_token_sha256`
       - plaintext `spend_approval_token` field leakage on any order/approval/event record
       - invalid `OrderState` enum values and illegal FSM transition edges (e.g. `QUOTED -> PLACED`,
         exiting terminal `METROLOGY_PASS` or `CANCELLED`)
       - missing `prev_hash` / `event_hash` or broken genesis link (`seq != 1` / non-zero genesis)
       - forged `quote_source` on `HardwareOrderRecord` and `QuoteCacheEntry`
       - missing `max_spend_usd` or null `spend_approval` on `PLACED` / `APPROVED` orders
       - invalid `QuoteCacheEntry` (`ttl_s <= 0`, `hit=False` with `stale=True`, secret key leak).
"""
from __future__ import annotations

import copy
import hashlib
import json
import pathlib
import sys
import unittest
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
TESTS_DIR = REPO_ROOT / "tests"
SCHEMAS_DIR = REPO_ROOT / "schemas"
ORDER_SCHEMA_PATH = SCHEMAS_DIR / "rwc-order.v1.schema.json"
SPEC_DOC = REPO_ROOT / "docs" / "specs" / "RWC_PROTOCOL_SUITE_v1.md"
QUICKSTART_DOC = REPO_ROOT / "docs" / "guides" / "SELF_REPLICATING_HARDWARE_QUICKSTART.md"

if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from test_protocol_schemas import _collect_refs, resolve_ref, validate_against_def  # noqa: E402

GENESIS_PREV_HASH = "0" * 64

EXPECTED_ORDER_STATES = [
    "QUOTED",
    "APPROVED",
    "ORDER_PACK_EXPORTED",
    "PLACED",
    "IN_PRODUCTION",
    "SHIPPED",
    "CONSOLIDATION_INBOUND",
    "CONSOLIDATION_OUTBOUND",
    "DELIVERED",
    "METROLOGY_PASS",
    "REWORK_REQUIRED",
    "CANCELLED",
]


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _compute_event_hash(
    *,
    order_id: str,
    seq: int,
    from_state: str | None,
    to_state: str,
    actor: str,
    timestamp: str,
    prev_hash: str,
    tracking_number: str | None = None,
    carrier: str | None = None,
    evidence_sha256: str | None = None,
) -> str:
    payload = {
        "order_id": order_id,
        "seq": seq,
        "from_state": from_state,
        "to_state": to_state,
        "actor": actor,
        "timestamp": timestamp,
        "prev_hash": prev_hash,
        "tracking_number": tracking_number,
        "carrier": carrier,
        "evidence_sha256": evidence_sha256,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return _sha256_text(canonical)


def _make_spend_approval(
    *,
    token_plaintext: str = "HUMAN-SPEND-GATE-2026-OK",
    approved_by: str = "ops-lead",
    max_spend_usd: str = "50.00",
    approved_at: str = "2026-12-30T10:01:00Z",
) -> dict[str, Any]:
    return {
        "schema": "rwrp.spend_approval.v1",
        "spend_approval_token_sha256": _sha256_text(token_plaintext),
        "approved_by": approved_by,
        "max_spend_usd": max_spend_usd,
        "approved_at": approved_at,
        "currency": "USD",
    }


def _append_transition(
    chain: list[dict[str, Any]],
    *,
    order_id: str,
    to_state: str,
    actor: str,
    timestamp: str,
    tracking_number: str | None = None,
    carrier: str | None = None,
    evidence_sha256: str | None = None,
    consolidation_bundle_id: str | None = None,
    spend_approval: dict[str, Any] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    seq = len(chain) + 1
    prev_hash = GENESIS_PREV_HASH if seq == 1 else chain[-1]["event_hash"]
    from_state = None if seq == 1 else chain[-1]["to_state"]
    event_hash = _compute_event_hash(
        order_id=order_id,
        seq=seq,
        from_state=from_state,
        to_state=to_state,
        actor=actor,
        timestamp=timestamp,
        prev_hash=prev_hash,
        tracking_number=tracking_number,
        carrier=carrier,
        evidence_sha256=evidence_sha256,
    )
    event: dict[str, Any] = {
        "schema": "rwrp.order_event.v1",
        "order_id": order_id,
        "seq": seq,
        "from_state": from_state,
        "to_state": to_state,
        "actor": actor,
        "timestamp": timestamp,
        "prev_hash": prev_hash,
        "event_hash": event_hash,
    }
    if tracking_number is not None:
        event["tracking_number"] = tracking_number
    if carrier is not None:
        event["carrier"] = carrier
    if evidence_sha256 is not None:
        event["evidence_sha256"] = evidence_sha256
    if consolidation_bundle_id is not None:
        event["consolidation_bundle_id"] = consolidation_bundle_id
    if spend_approval is not None:
        event["approved_by"] = spend_approval["approved_by"]
        event["max_spend_usd"] = spend_approval["max_spend_usd"]
        event["spend_approval_token_sha256"] = spend_approval["spend_approval_token_sha256"]
    if note is not None:
        event["note"] = note
    chain.append(event)
    return event


def _build_full_lifecycle_order(
    *,
    order_id: str = "ORD-NODE0-PCB-001",
    parent_assembly_order_id: str | None = "ORD-ASM-NODE0-001",
    provider_id: str = "jlcpcb",
    process: str = "pcb_smt",
    estimated_landed_usd: str = "24.50",
    quote_source: str = "formula_estimate_pre_api",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Build a valid full-lifecycle order advancing QUOTED -> METROLOGY_PASS."""
    approval = _make_spend_approval(max_spend_usd="35.00")
    metrology_sha = _sha256_text("caliper-nonce-photo-node0-pcb-v01")
    bundle_id = "CN-HUB-20261230-01"

    steps: list[dict[str, Any]] = [
        {"to_state": "QUOTED", "actor": "realworld-router", "ts": "2026-12-30T10:00:00Z"},
        {"to_state": "APPROVED", "actor": "ops-lead", "ts": "2026-12-30T10:01:00Z", "approval": approval},
        {"to_state": "ORDER_PACK_EXPORTED", "actor": "realworld-router", "ts": "2026-12-30T10:02:00Z"},
        {"to_state": "PLACED", "actor": "ops-lead", "ts": "2026-12-30T10:05:00Z", "approval": approval},
        {"to_state": "IN_PRODUCTION", "actor": "jlcpcb-webhook", "ts": "2026-12-30T14:00:00Z"},
        {
            "to_state": "SHIPPED",
            "actor": "jlcpcb-webhook",
            "ts": "2026-12-31T08:00:00Z",
            "tracking": "SF1234567890",
            "carrier": "SF-Express",
        },
        {
            "to_state": "CONSOLIDATION_INBOUND",
            "actor": "cn_consolidation_hub",
            "ts": "2026-12-31T18:00:00Z",
            "bundle": bundle_id,
        },
        {
            "to_state": "CONSOLIDATION_OUTBOUND",
            "actor": "cn_consolidation_hub",
            "ts": "2027-01-01T09:00:00Z",
            "tracking": "DHL9876543210",
            "carrier": "DHL",
            "bundle": bundle_id,
        },
        {
            "to_state": "DELIVERED",
            "actor": "dhl-webhook",
            "ts": "2027-01-04T15:30:00Z",
            "tracking": "DHL9876543210",
            "carrier": "DHL",
        },
        {
            "to_state": "METROLOGY_PASS",
            "actor": "rwc-metrology",
            "ts": "2027-01-04T16:10:00Z",
            "evidence": metrology_sha,
            "note": "54.0x38.0mm PCB & 12V USB-PD rail verified",
        },
    ]

    chain: list[dict[str, Any]] = []
    snapshots: list[dict[str, Any]] = []
    active_approval: dict[str, Any] | None = None
    last_tracking: str | None = None
    last_carrier: str | None = None
    last_evidence: str | None = None
    last_bundle: str | None = None

    for step in steps:
        if "approval" in step:
            active_approval = step["approval"]
        if "tracking" in step:
            last_tracking = step["tracking"]
        if "carrier" in step:
            last_carrier = step["carrier"]
        if "evidence" in step:
            last_evidence = step["evidence"]
        if "bundle" in step:
            last_bundle = step["bundle"]

        ev = _append_transition(
            chain,
            order_id=order_id,
            to_state=step["to_state"],
            actor=step["actor"],
            timestamp=step["ts"],
            tracking_number=step.get("tracking"),
            carrier=step.get("carrier"),
            evidence_sha256=step.get("evidence"),
            consolidation_bundle_id=step.get("bundle"),
            spend_approval=step.get("approval"),
            note=step.get("note"),
        )
        snapshot: dict[str, Any] = {
            "schema": "rwrp.order.v1",
            "order_id": order_id,
            "parent_assembly_order_id": parent_assembly_order_id,
            "order_kind": "sub_order" if parent_assembly_order_id else "single",
            "title": "RWC Node-0 2L Controller PCB",
            "provider_id": provider_id,
            "process": process,
            "state": step["to_state"],
            "estimated_landed_usd": estimated_landed_usd,
            "currency": "USD",
            "destination_country": "US",
            "quote_source": quote_source,
            "spend_approval": copy.deepcopy(active_approval),
            "audit_chain": copy.deepcopy(chain),
            "tracking_number": last_tracking,
            "carrier": last_carrier,
            "consolidation_bundle_id": last_bundle,
            "consolidation_hub_provider": "cn_consolidation_hub" if last_bundle else None,
            "evidence_sha256": last_evidence,
            "head_hash": ev["event_hash"],
            "audit_chain_valid": True,
            "created_at": chain[0]["timestamp"],
            "updated_at": ev["timestamp"],
        }
        snapshots.append(snapshot)

    return snapshots[-1], snapshots


class TestOrderSchema(unittest.TestCase):
    schema: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(ORDER_SCHEMA_PATH.read_text(encoding="utf-8"))

    def assertValid(self, instance: Any, def_name: str | None = None) -> None:  # noqa: N802
        errs = validate_against_def(instance, self.schema, def_name)
        self.assertEqual(
            errs,
            [],
            f"Expected valid rwc-order/{def_name or 'root'}, got errors:\n" + "\n".join(errs),
        )

    def assertInvalid(self, instance: Any, def_name: str | None = None) -> None:  # noqa: N802
        errs = validate_against_def(instance, self.schema, def_name)
        self.assertNotEqual(
            errs,
            [],
            f"Expected INVALID rwc-order/{def_name or 'root'}, but validation passed!",
        )

    # --- 1. Structural, Draft 2020-12 & Public Hygiene Tests ---

    def test_schema_draft_2020_12_structure_defs_and_resolvable_refs(self) -> None:
        self.assertEqual(self.schema.get("$schema"), "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(self.schema.get("$id"), "https://realworldclaw.com/schemas/rwc-order/v1.0.0")
        self.assertIsInstance(self.schema.get("oneOf"), list)
        self.assertEqual(len(self.schema["oneOf"]), 4)

        defs = self.schema.get("$defs")
        self.assertIsInstance(defs, dict)
        self.assertGreaterEqual(len(defs), 12)
        for required_def in (
            "OrderState",
            "SpendApprovalRecord",
            "OrderTransitionEvent",
            "HardwareOrderRecord",
            "QuoteCacheEntry",
            "Sha256Hex",
            "QuoteSourceEnum",
            "MoneyUsdString",
        ):
            self.assertIn(required_def, defs, f"Missing $defs/{required_def}")

        self.assertEqual(defs["OrderState"]["enum"], EXPECTED_ORDER_STATES)

        for ref in _collect_refs(self.schema):
            resolved = resolve_ref(ref, self.schema)
            self.assertIsInstance(resolved, dict, f"Broken internal $ref {ref!r}")

    def test_spec_doc_and_public_repo_hygiene(self) -> None:
        spec_text = SPEC_DOC.read_text(encoding="utf-8")
        self.assertIn("schemas/rwc-order.v1.schema.json", spec_text)
        self.assertIn("rwrp.order.v1", spec_text)
        self.assertIn("rwrp.quote_cache.v1", spec_text)

        quickstart_text = QUICKSTART_DOC.read_text(encoding="utf-8")
        for needle in (
            "compile_node0_pcb.py",
            "compile_node0_enclosure.py",
            "compile_node0_bracket.py",
            "build_node0_release_bundle.py",
            "compile_fab0_parts.py",
            "generate_klipper_cfg.py",
            "compile_filament0_parts.py",
            "closed_loop_controller.py",
            "compile_filament0_pcb.py",
            "compile_mill0_parts.py",
            "generate_grblhal_cfg.py",
            "RealWorld Router",
            "RWC.app",
            "ArUco",
        ):
            self.assertIn(needle, quickstart_text, f"Quickstart missing required reference {needle!r}")

        forbidden = [
            "xelect" + "buy",
            "open" + "claw",
            "world-" + "factory",
            "\u4e16\u754c\u5de5\u5382",
            "\u4e0d\u53ef\u601d\u8bae",
            "/" + "users/",
        ]
        for path in (ORDER_SCHEMA_PATH, SPEC_DOC, QUICKSTART_DOC, pathlib.Path(__file__).resolve()):
            self.assertTrue(path.is_file(), f"Missing file: {path}")
            low = path.read_text(encoding="utf-8").lower()
            for term in forbidden:
                self.assertNotIn(term, low, f"Forbidden string {term!r} found in {path.name}")

    # --- 2. Positive Full Lifecycle Order Tests ---

    def test_valid_full_lifecycle_order_quoted_to_metrology_pass(self) -> None:
        final_order, snapshots = _build_full_lifecycle_order()
        self.assertEqual(len(snapshots), 10)
        self.assertEqual(snapshots[0]["state"], "QUOTED")
        self.assertIsNone(snapshots[0]["spend_approval"])
        self.assertEqual(final_order["state"], "METROLOGY_PASS")

        # Every intermediate snapshot and final order passes both $defs and root oneOf
        for snap in snapshots:
            self.assertValid(snap, "HardwareOrderRecord")
            self.assertValid(snap)

        # Every audit_chain transition event passes standalone validation & hash continuity
        prev = GENESIS_PREV_HASH
        for idx, ev in enumerate(final_order["audit_chain"], start=1):
            self.assertValid(ev, "OrderTransitionEvent")
            self.assertValid(ev)
            self.assertEqual(ev["seq"], idx)
            self.assertEqual(ev["prev_hash"], prev)
            prev = ev["event_hash"]

        # SpendApprovalRecord passes standalone validation
        self.assertValid(final_order["spend_approval"], "SpendApprovalRecord")
        self.assertValid(final_order["spend_approval"])

    def test_valid_rework_loop_cancelled_and_standalone_order(self) -> None:
        # Standalone QUOTED -> CANCELLED (zero spend, spend_approval=null)
        chain: list[dict[str, Any]] = []
        _append_transition(chain, order_id="ORD-CANCEL-01", to_state="QUOTED", actor="router", timestamp="2026-12-30T11:00:00Z")
        _append_transition(chain, order_id="ORD-CANCEL-01", to_state="CANCELLED", actor="ops-lead", timestamp="2026-12-30T11:05:00Z")
        cancelled = {
            "schema": "rwrp.order.v1",
            "order_id": "ORD-CANCEL-01",
            "parent_assembly_order_id": None,
            "provider_id": "xometry",
            "process": "cnc_alu",
            "state": "CANCELLED",
            "estimated_landed_usd": "68.00",
            "quote_source": "live_api",
            "spend_approval": None,
            "audit_chain": chain,
        }
        self.assertValid(cancelled, "HardwareOrderRecord")
        self.assertValid(cancelled)

        # DELIVERED -> REWORK_REQUIRED -> IN_PRODUCTION -> SHIPPED -> DELIVERED -> METROLOGY_PASS
        approval = _make_spend_approval(max_spend_usd="95.00")
        rw_chain: list[dict[str, Any]] = []
        for st, ts in [
            ("QUOTED", "2026-12-30T12:00:00.125000Z"),
            ("APPROVED", "2026-12-30T12:01:00.000000Z"),
            ("ORDER_PACK_EXPORTED", "2026-12-30T12:02:00Z"),
            ("PLACED", "2026-12-30T12:03:00Z"),
            ("IN_PRODUCTION", "2026-12-30T14:00:00Z"),
            ("SHIPPED", "2026-12-31T10:00:00Z"),
            ("DELIVERED", "2027-01-02T12:00:00Z"),
            ("REWORK_REQUIRED", "2027-01-02T12:30:00Z"),
            ("IN_PRODUCTION", "2027-01-03T08:00:00Z"),
            ("SHIPPED", "2027-01-04T09:00:00Z"),
            ("DELIVERED", "2027-01-06T11:00:00Z"),
            ("METROLOGY_PASS", "2027-01-06T11:45:00Z"),
        ]:
            _append_transition(
                rw_chain,
                order_id="ORD-REWORK-01",
                to_state=st,
                actor="ops-lead",
                timestamp=ts,
                evidence_sha256=_sha256_text("rework-caliper-pass") if st == "METROLOGY_PASS" else None,
            )
        rework_passed = {
            "schema": "rwrp.order.v1",
            "order_id": "ORD-REWORK-01",
            "parent_assembly_order_id": None,
            "provider_id": "jlc3dp_cnc",
            "process": "cnc_alu",
            "state": "METROLOGY_PASS",
            "estimated_landed_usd": "82.40",
            "quote_source": "formula_estimate_pre_api",
            "spend_approval": approval,
            "audit_chain": rw_chain,
        }
        self.assertValid(rework_passed, "HardwareOrderRecord")
        self.assertValid(rework_passed)

    # --- 3. Positive QuoteCacheEntry Tests ---

    def test_valid_quote_cache_entries_preserve_honest_quote_source(self) -> None:
        samples = [
            {
                "schema": "rwrp.quote_cache.v1",
                "cache_key_sha256": _sha256_text("jlcpcb:pcb_smt:54x38x5"),
                "provider_id": "jlcpcb",
                "domain": "pcb_pcba",
                "process": "pcb_smt",
                "quote_source": "formula_estimate_pre_api",
                "cached_at": "2026-12-30T10:00:00Z",
                "ttl_s": 3600,
                "swr_s": 3600,
                "age_s": 42.5,
                "stale": False,
                "hit": True,
                "estimated_landed_usd": "24.50",
            },
            {
                "schema": "rwrp.quote_cache.v1",
                "cache_key_sha256": _sha256_text("mouser:parts_bom:esp32s3"),
                "provider_id": "mouser",
                "domain": "parts_bom",
                "process": "parts_bom",
                "quote_source": "live_api",
                "cached_at": "2026-12-30T09:30:00.500000Z",
                "ttl_s": 900,
                "swr_s": 900,
                "age_s": 1050.0,
                "stale": True,
                "hit": True,
                "hit_count": 3,
                "rate_limited": True,
                "retry_after_s": 30.0,
            },
            {
                "schema": "rwrp.quote_cache.v1",
                "cache_key_sha256": _sha256_text("bambu_local:3dp_fdm:node0"),
                "provider_id": "bambu_local",
                "quote_source": "local_edge",
                "cached_at": "2026-12-30T10:15:00Z",
                "ttl_s": 3600,
                "stale": False,
                "hit": False,
            },
        ]
        for entry in samples:
            self.assertValid(entry, "QuoteCacheEntry")
            self.assertValid(entry)

    # --- 4. Negative Tests (MUST FAIL) ---

    def test_rejects_plaintext_or_malformed_spend_approval_token_sha256(self) -> None:
        base = _make_spend_approval()
        self.assertValid(base, "SpendApprovalRecord")

        for bad_hash in (
            "HUMAN-SPEND-SECRET-PLAINTEXT",
            "sk_live_abc123",
            "deadbeef",
            "A" * 64,  # uppercase hex rejected; must be lowercase 64-hex
            "g" * 64,  # non-hex
            f"sha256:{_sha256_text('tok')}",
            "",
        ):
            self.assertInvalid({**base, "spend_approval_token_sha256": bad_hash}, "SpendApprovalRecord")
            self.assertInvalid({**base, "spend_approval_token_sha256": bad_hash})

        # Plaintext spend_approval_token field is strictly forbidden everywhere
        self.assertInvalid({**base, "spend_approval_token": "PLAINTEXT-SECRET"}, "SpendApprovalRecord")

        final_order, _ = _build_full_lifecycle_order()
        self.assertInvalid({**final_order, "spend_approval_token": "PLAINTEXT-SECRET"}, "HardwareOrderRecord")

        bad_ev = copy.deepcopy(final_order["audit_chain"][1])
        bad_ev["spend_approval_token"] = "PLAINTEXT-SECRET"
        self.assertInvalid(bad_ev, "OrderTransitionEvent")

    def test_rejects_missing_max_spend_usd_or_null_spend_approval_on_placed_order(self) -> None:
        _, snapshots = _build_full_lifecycle_order()
        placed = copy.deepcopy(snapshots[3])
        self.assertEqual(placed["state"], "PLACED")
        self.assertValid(placed, "HardwareOrderRecord")

        # Missing max_spend_usd inside spend_approval on PLACED order MUST FAIL
        no_max_spend = copy.deepcopy(placed)
        del no_max_spend["spend_approval"]["max_spend_usd"]
        self.assertInvalid(no_max_spend, "HardwareOrderRecord")
        self.assertInvalid(no_max_spend)

        # Null spend_approval on PLACED or APPROVED order MUST FAIL
        self.assertInvalid({**placed, "spend_approval": None}, "HardwareOrderRecord")
        approved = copy.deepcopy(snapshots[1])
        self.assertEqual(approved["state"], "APPROVED")
        self.assertInvalid({**approved, "spend_approval": None}, "HardwareOrderRecord")

        # Non-fixed-point numeric float or malformed USD string MUST FAIL
        bad_usd = copy.deepcopy(placed)
        bad_usd["spend_approval"]["max_spend_usd"] = 35.0
        self.assertInvalid(bad_usd, "HardwareOrderRecord")
        bad_usd["spend_approval"]["max_spend_usd"] = "35.5"
        self.assertInvalid(bad_usd, "HardwareOrderRecord")

    def test_rejects_invalid_state_enum_and_illegal_fsm_transitions(self) -> None:
        final_order, snapshots = _build_full_lifecycle_order()

        # Invalid OrderState enum on HardwareOrderRecord
        for bad_state in ("PAID", "ALMOST_DONE", "quoted", ""):
            self.assertInvalid({**final_order, "state": bad_state}, "HardwareOrderRecord")

        # Invalid state on OrderTransitionEvent
        bad_ev = copy.deepcopy(final_order["audit_chain"][1])
        bad_ev["to_state"] = "UNKNOWN_STATE"
        self.assertInvalid(bad_ev, "OrderTransitionEvent")

        # Illegal FSM jump: QUOTED -> PLACED (bypassing APPROVED & ORDER_PACK_EXPORTED)
        jump_ev = {
            "seq": 2,
            "from_state": "QUOTED",
            "to_state": "PLACED",
            "actor": "rogue-agent",
            "timestamp": "2026-12-30T10:02:00Z",
            "prev_hash": snapshots[0]["audit_chain"][0]["event_hash"],
            "event_hash": _sha256_text("illegal-jump"),
        }
        self.assertInvalid(jump_ev, "OrderTransitionEvent")

        # Illegal transition out of terminal states METROLOGY_PASS and CANCELLED
        for terminal in ("METROLOGY_PASS", "CANCELLED"):
            exit_ev = {
                "seq": 11,
                "from_state": terminal,
                "to_state": "CANCELLED" if terminal == "METROLOGY_PASS" else "QUOTED",
                "actor": "ops-lead",
                "timestamp": "2027-01-05T00:00:00Z",
                "prev_hash": final_order["head_hash"],
                "event_hash": _sha256_text(f"illegal-exit-{terminal}"),
            }
            self.assertInvalid(exit_ev, "OrderTransitionEvent")

    def test_rejects_missing_prev_hash_or_event_hash_and_broken_genesis(self) -> None:
        final_order, _ = _build_full_lifecycle_order()
        ev = copy.deepcopy(final_order["audit_chain"][1])
        self.assertValid(ev, "OrderTransitionEvent")

        no_prev = dict(ev)
        del no_prev["prev_hash"]
        self.assertInvalid(no_prev, "OrderTransitionEvent")
        self.assertInvalid(no_prev)

        no_event_hash = dict(ev)
        del no_event_hash["event_hash"]
        self.assertInvalid(no_event_hash, "OrderTransitionEvent")
        self.assertInvalid(no_event_hash)

        # Short / non-hex hash fails
        self.assertInvalid({**ev, "prev_hash": "0000"}, "OrderTransitionEvent")
        self.assertInvalid({**ev, "event_hash": "not-a-sha256"}, "OrderTransitionEvent")

        # Empty audit_chain fails
        self.assertInvalid({**final_order, "audit_chain": []}, "HardwareOrderRecord")

        # Genesis event with non-zero prev_hash fails
        bad_genesis_order = copy.deepcopy(final_order)
        bad_genesis_order["audit_chain"][0]["prev_hash"] = "f" * 64
        self.assertInvalid(bad_genesis_order, "HardwareOrderRecord")

    def test_rejects_forged_quote_source_and_invalid_quote_cache_entries(self) -> None:
        final_order, _ = _build_full_lifecycle_order()
        for forged in ("synthetic_live_api", "cached_live", "mock_quote", ""):
            self.assertInvalid({**final_order, "quote_source": forged}, "HardwareOrderRecord")

        valid_cache = {
            "schema": "rwrp.quote_cache.v1",
            "cache_key_sha256": _sha256_text("jlcpcb:pcb_smt:node0"),
            "provider_id": "jlcpcb",
            "quote_source": "formula_estimate_pre_api",
            "cached_at": "2026-12-30T10:00:00Z",
            "ttl_s": 3600,
            "stale": False,
            "hit": True,
        }
        self.assertValid(valid_cache, "QuoteCacheEntry")

        # Forged quote_source on QuoteCacheEntry fails
        for forged in ("cached_live_api", "estimated", "fake"):
            self.assertInvalid({**valid_cache, "quote_source": forged}, "QuoteCacheEntry")
            self.assertInvalid({**valid_cache, "quote_source": forged})

        # Malformed cache_key_sha256 fails
        self.assertInvalid({**valid_cache, "cache_key_sha256": "short-key"}, "QuoteCacheEntry")
        # Non-positive ttl_s fails
        self.assertInvalid({**valid_cache, "ttl_s": 0}, "QuoteCacheEntry")
        self.assertInvalid({**valid_cache, "ttl_s": -60}, "QuoteCacheEntry")
        # Impossible cache miss marked stale=True fails
        self.assertInvalid({**valid_cache, "hit": False, "stale": True}, "QuoteCacheEntry")
        # Secret leakage into cache entry or embedded quote fails
        self.assertInvalid({**valid_cache, "api_key": "sk-secret-123"}, "QuoteCacheEntry")
        self.assertInvalid({**valid_cache, "quote": {"token": "bearer-secret"}}, "QuoteCacheEntry")


if __name__ == "__main__":
    unittest.main()
