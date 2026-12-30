#!/usr/bin/env python3
"""Physical Manufacturing Order-Tracking Lifecycle FSM & Tamper-Evident Audit Chain (`rwrp.order.v1`).

Pure Python stdlib (`sqlite3` WAL mode, default `~/.rwc-router-orders.db`, override via `RWC_ROUTER_ORDER_DB`).

Guarantees:
  - Strict finite-state transition validation across 12 physical fulfillment states:
      QUOTED -> APPROVED -> ORDER_PACK_EXPORTED -> PLACED -> IN_PRODUCTION -> SHIPPED
      -> CONSOLIDATION_INBOUND -> CONSOLIDATION_OUTBOUND -> DELIVERED
      -> METROLOGY_PASS | REWORK_REQUIRED | CANCELLED
  - Fail-closed Human Spend Gate: moving into `APPROVED` or `PLACED` requires an explicit
    non-empty `spend_approval_token`, `approved_by`, and `max_spend_usd >= estimated_landed_usd`.
    Only the SHA-256 digest of `spend_approval_token` is persisted (zero secret storage).
  - Tamper-evident SHA-256 transition audit chain (`prev_hash` -> `event_hash`) verified by
    `verify_order_audit_chain(order_id)`.
  - First-class multi-part assembly order support: parent `assembly_order_id` linked to child
    per-factory sub-orders and `cn_consolidation_hub` bundle tracking.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import pathlib
import re
import secrets
import sqlite3
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

ORDER_SCHEMA_VERSION = "rwrp.order.v1"
ORDER_EVENT_SCHEMA_VERSION = "rwrp.order_event.v1"
GENESIS_PREV_HASH = "0" * 64
MONEY_Q = Decimal("0.01")

ORDER_STATES: tuple[str, ...] = (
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
)

TERMINAL_ORDER_STATES: frozenset[str] = frozenset({"METROLOGY_PASS", "CANCELLED"})
SPEND_GATED_STATES: frozenset[str] = frozenset({"APPROVED", "PLACED"})
VALID_QUOTE_SOURCES: frozenset[str] = frozenset({"local_edge", "live_api", "formula_estimate_pre_api"})
VALID_ORDER_KINDS: frozenset[str] = frozenset({"single", "assembly", "sub_order"})

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "QUOTED": frozenset({"APPROVED", "CANCELLED"}),
    "APPROVED": frozenset({"ORDER_PACK_EXPORTED", "CANCELLED"}),
    "ORDER_PACK_EXPORTED": frozenset({"PLACED", "CANCELLED"}),
    "PLACED": frozenset({"IN_PRODUCTION", "SHIPPED", "CANCELLED"}),
    "IN_PRODUCTION": frozenset({"SHIPPED", "CANCELLED"}),
    "SHIPPED": frozenset({"CONSOLIDATION_INBOUND", "DELIVERED"}),
    "CONSOLIDATION_INBOUND": frozenset({"CONSOLIDATION_OUTBOUND"}),
    "CONSOLIDATION_OUTBOUND": frozenset({"DELIVERED"}),
    "DELIVERED": frozenset({"METROLOGY_PASS", "REWORK_REQUIRED"}),
    "REWORK_REQUIRED": frozenset({"QUOTED", "IN_PRODUCTION", "CANCELLED"}),
    "METROLOGY_PASS": frozenset(),
    "CANCELLED": frozenset(),
}

_ORDER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class OrderLifecycleError(ValueError):
    """Base error for RealWorld Router order-tracking lifecycle violations."""


class InvalidTransitionError(OrderLifecycleError):
    """Raised when an order attempts a state transition forbidden by the FSM table."""


class SpendGateError(OrderLifecycleError):
    """Raised when a spend-gated state transition fails human approval or budget checks."""


class OrderNotFoundError(OrderLifecycleError):
    """Raised when the requested `order_id` does not exist in the store."""


def _utc_now_iso() -> str:
    return datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _money(val: Decimal | float | int | str) -> Decimal:
    if isinstance(val, bool):
        raise OrderLifecycleError(f"Boolean is not a valid USD amount: {val!r}")
    try:
        dec = Decimal(str(val).strip())
    except (InvalidOperation, ValueError) as exc:
        raise OrderLifecycleError(f"Invalid USD amount: {val!r}") from exc
    if not dec.is_finite() or dec < Decimal("0"):
        raise OrderLifecycleError(f"USD amount must be finite and >= 0: {val!r}")
    return dec.quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def _fmt_money(val: Decimal) -> str:
    return f"{val.quantize(MONEY_Q, rounding=ROUND_HALF_UP):.2f}"


def _clean_opt_str(value: Any, *, max_len: int = 240) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if any(ch in s for ch in ("\r", "\n", "\0")):
        raise OrderLifecycleError("Control characters are not permitted in order fields")
    return s[:max_len]


def _validate_evidence_sha256(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip().lower()
    if not s:
        return None
    if not _SHA256_RE.match(s):
        raise OrderLifecycleError(f"evidence_sha256 must be a 64-character lowercase hex SHA-256 digest, got {value!r}")
    return s


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _generate_order_id(prefix: str = "ORD") -> str:
    day = datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y%m%d")
    return f"{prefix}-{day}-{secrets.token_hex(4).upper()}"


def _generate_bundle_id() -> str:
    day = datetime.datetime.now(tz=datetime.timezone.utc).strftime("%Y%m%d")
    return f"CNB-{day}-{secrets.token_hex(4).upper()}"


def compute_transition_event_hash(
    *,
    order_id: str,
    seq: int,
    prev_hash: str,
    from_state: str | None,
    to_state: str,
    timestamp: str,
    actor: str,
    note: str | None,
    tracking_number: str | None,
    carrier: str | None,
    evidence_sha256: str | None,
    consolidation_bundle_id: str | None,
    approved_by: str | None,
    max_spend_usd: str | None,
    spend_approval_token_sha256: str | None,
) -> str:
    """Compute canonical SHA-256 event hash linking `prev_hash` to all transition fields."""
    payload = {
        "schema": ORDER_EVENT_SCHEMA_VERSION,
        "order_id": order_id,
        "seq": int(seq),
        "prev_hash": prev_hash,
        "from_state": from_state,
        "to_state": to_state,
        "timestamp": timestamp,
        "actor": actor,
        "note": note,
        "tracking_number": tracking_number,
        "carrier": carrier,
        "evidence_sha256": evidence_sha256,
        "consolidation_bundle_id": consolidation_bundle_id,
        "approved_by": approved_by,
        "max_spend_usd": max_spend_usd,
        "spend_approval_token_sha256": spend_approval_token_sha256,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def resolve_order_db_path(override: pathlib.Path | str | None = None) -> pathlib.Path:
    """Resolve persistent order SQLite DB path (arg > `RWC_ROUTER_ORDER_DB` > `~/.rwc-router-orders.db`)."""
    if override is not None and str(override).strip():
        return pathlib.Path(override).expanduser()
    env_override = os.environ.get("RWC_ROUTER_ORDER_DB", "").strip()
    if env_override:
        return pathlib.Path(env_override).expanduser()
    return pathlib.Path.home() / ".rwc-router-orders.db"


def _ensure_secure_sqlite_file(db_path: pathlib.Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists() and db_path.is_symlink():
        raise ValueError(f"Refusing to open order lifecycle database through a symlink: {db_path}")
    if not db_path.exists():
        fd = os.open(str(db_path), os.O_RDWR | os.O_CREAT, 0o600)
        os.close(fd)
    os.chmod(db_path, 0o600)


def _harden_wal_sidecars(db_path: pathlib.Path) -> None:
    for suffix in ("-wal", "-shm"):
        sidecar = pathlib.Path(f"{db_path}{suffix}")
        try:
            if sidecar.exists() and not sidecar.is_symlink():
                os.chmod(sidecar, 0o600)
        except OSError:
            pass


def _strip_secret_keys(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            low = str(k).lower()
            if any(frag in low for frag in ("api_key", "secret", "password", "token", "authorization", "credential")):
                continue
            out[str(k)] = _strip_secret_keys(v)
        return out
    if isinstance(obj, list):
        return [_strip_secret_keys(i) for i in obj]
    return obj


class OrderLifecycleStore:
    """SQLite WAL state-machine store for physical manufacturing & assembly orders (`rwrp.order.v1`)."""

    def __init__(self, db_path: pathlib.Path | str | None = None) -> None:
        self.db_path = resolve_order_db_path(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        _ensure_secure_sqlite_file(self.db_path)
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        _harden_wal_sidecars(self.db_path)
        return conn

    def _init_db(self) -> None:
        with contextlib.closing(self._connect()) as conn:
            with conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS orders (
                        order_id TEXT PRIMARY KEY,
                        schema_version TEXT NOT NULL,
                        order_kind TEXT NOT NULL,
                        assembly_order_id TEXT,
                        part_id TEXT,
                        title TEXT NOT NULL,
                        provider_id TEXT NOT NULL,
                        process TEXT NOT NULL,
                        region TEXT NOT NULL,
                        quote_source TEXT NOT NULL,
                        destination_country TEXT NOT NULL,
                        currency TEXT NOT NULL DEFAULT 'USD',
                        estimated_landed_usd TEXT NOT NULL,
                        max_spend_usd TEXT,
                        approved_by TEXT,
                        spend_approval_token_sha256 TEXT,
                        state TEXT NOT NULL,
                        tracking_number TEXT,
                        carrier TEXT,
                        consolidation_bundle_id TEXT,
                        consolidation_hub_provider TEXT,
                        evidence_sha256 TEXT,
                        quote_snapshot_json TEXT NOT NULL,
                        head_hash TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_orders_state ON orders(state);
                    CREATE INDEX IF NOT EXISTS idx_orders_provider ON orders(provider_id);
                    CREATE INDEX IF NOT EXISTS idx_orders_assembly ON orders(assembly_order_id);
                    CREATE INDEX IF NOT EXISTS idx_orders_bundle ON orders(consolidation_bundle_id);

                    CREATE TABLE IF NOT EXISTS order_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        order_id TEXT NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE,
                        seq INTEGER NOT NULL,
                        prev_hash TEXT NOT NULL,
                        event_hash TEXT NOT NULL,
                        from_state TEXT,
                        to_state TEXT NOT NULL,
                        timestamp TEXT NOT NULL,
                        actor TEXT NOT NULL,
                        note TEXT,
                        tracking_number TEXT,
                        carrier TEXT,
                        evidence_sha256 TEXT,
                        consolidation_bundle_id TEXT,
                        approved_by TEXT,
                        max_spend_usd TEXT,
                        spend_approval_token_sha256 TEXT,
                        UNIQUE(order_id, seq)
                    );
                    CREATE INDEX IF NOT EXISTS idx_order_events_order ON order_events(order_id, seq);
                    """
                )
        os.chmod(self.db_path, 0o600)
        _harden_wal_sidecars(self.db_path)

    def _insert_order_tx(
        self,
        conn: sqlite3.Connection,
        *,
        order_id: str,
        order_kind: str,
        assembly_order_id: str | None,
        part_id: str | None,
        title: str,
        provider_id: str,
        process: str,
        region: str,
        quote_source: str,
        destination_country: str,
        estimated_landed_usd: str,
        consolidation_bundle_id: str | None,
        consolidation_hub_provider: str | None,
        quote_snapshot: dict[str, Any],
        actor: str,
        note: str | None,
    ) -> dict[str, Any]:
        now_iso = _utc_now_iso()
        event_hash = compute_transition_event_hash(
            order_id=order_id,
            seq=1,
            prev_hash=GENESIS_PREV_HASH,
            from_state=None,
            to_state="QUOTED",
            timestamp=now_iso,
            actor=actor,
            note=note,
            tracking_number=None,
            carrier=None,
            evidence_sha256=None,
            consolidation_bundle_id=consolidation_bundle_id,
            approved_by=None,
            max_spend_usd=None,
            spend_approval_token_sha256=None,
        )
        sanitized_snapshot = _strip_secret_keys(quote_snapshot)
        snapshot_json = json.dumps(sanitized_snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        conn.execute(
            """
            INSERT INTO orders (
                order_id, schema_version, order_kind, assembly_order_id, part_id,
                title, provider_id, process, region, quote_source, destination_country,
                currency, estimated_landed_usd, max_spend_usd, approved_by,
                spend_approval_token_sha256, state, tracking_number, carrier,
                consolidation_bundle_id, consolidation_hub_provider, evidence_sha256,
                quote_snapshot_json, head_hash, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'USD', ?, NULL, NULL, NULL, 'QUOTED',
                      NULL, NULL, ?, ?, NULL, ?, ?, ?, ?)
            """,
            (
                order_id,
                ORDER_SCHEMA_VERSION,
                order_kind,
                assembly_order_id,
                part_id,
                title,
                provider_id,
                process,
                region,
                quote_source,
                destination_country,
                estimated_landed_usd,
                consolidation_bundle_id,
                consolidation_hub_provider,
                snapshot_json,
                event_hash,
                now_iso,
                now_iso,
            ),
        )
        conn.execute(
            """
            INSERT INTO order_events (
                order_id, seq, prev_hash, event_hash, from_state, to_state,
                timestamp, actor, note, tracking_number, carrier, evidence_sha256,
                consolidation_bundle_id, approved_by, max_spend_usd, spend_approval_token_sha256
            ) VALUES (?, 1, ?, ?, NULL, 'QUOTED', ?, ?, ?, NULL, NULL, NULL, ?, NULL, NULL, NULL)
            """,
            (
                order_id,
                GENESIS_PREV_HASH,
                event_hash,
                now_iso,
                actor,
                note,
                consolidation_bundle_id,
            ),
        )
        return self._serialize_order_row(
            conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
        )

    def create_order(
        self,
        *,
        provider_id: str | None = None,
        process: str | None = None,
        estimated_landed_usd: Decimal | float | int | str | None = None,
        title: str | None = None,
        region: str = "GLOBAL",
        quote_source: str | None = None,
        destination_country: str = "US",
        order_id: str | None = None,
        order_kind: str = "single",
        assembly_order_id: str | None = None,
        part_id: str | None = None,
        consolidation_bundle_id: str | None = None,
        consolidation_hub_provider: str | None = None,
        route_decision: dict[str, Any] | None = None,
        quote: dict[str, Any] | None = None,
        actor: str = "router",
        note: str | None = None,
    ) -> dict[str, Any]:
        """Create a new physical manufacturing order in initial `QUOTED` state with genesis audit hash."""
        selected_quote: dict[str, Any] = {}
        if isinstance(route_decision, dict):
            if route_decision.get("ok") is False or not isinstance(route_decision.get("selected"), dict):
                raise OrderLifecycleError("Cannot create order from an unsuccessful or unselected route_decision")
            selected_quote = dict(route_decision["selected"])
            process = process or str(route_decision.get("process") or "")
            destination_country = str(route_decision.get("destination_country") or destination_country)
        elif isinstance(quote, dict):
            selected_quote = dict(quote)

        pid = str(provider_id or selected_quote.get("provider_id") or "").strip().lower()
        proc = str(process or selected_quote.get("process") or "").strip().lower()
        if not pid:
            raise OrderLifecycleError("provider_id is required")
        if not proc:
            raise OrderLifecycleError("process is required")

        raw_amount = estimated_landed_usd if estimated_landed_usd is not None else selected_quote.get("estimated_landed_usd")
        if raw_amount is None:
            raise OrderLifecycleError("estimated_landed_usd is required")
        amount_str = _fmt_money(_money(raw_amount))

        qs = str(quote_source or selected_quote.get("quote_source") or "formula_estimate_pre_api").strip()
        if qs not in VALID_QUOTE_SOURCES:
            raise OrderLifecycleError(f"Invalid quote_source {qs!r}; expected one of {sorted(VALID_QUOTE_SOURCES)}")

        reg = str(selected_quote.get("region") or region or "GLOBAL").strip().upper()
        dest = str(destination_country or "US").strip().upper()
        clean_title = _clean_opt_str(title or selected_quote.get("display_name") or f"{pid} {proc} order") or f"{pid} {proc}"
        clean_actor = _clean_opt_str(actor) or "router"
        clean_note = _clean_opt_str(note, max_len=500)
        clean_part_id = _clean_opt_str(part_id, max_len=80)
        clean_asm_id = _clean_opt_str(assembly_order_id, max_len=64)
        clean_bundle_id = _clean_opt_str(consolidation_bundle_id, max_len=64)
        clean_hub = _clean_opt_str(consolidation_hub_provider, max_len=64)
        if clean_bundle_id and not clean_hub:
            clean_hub = "cn_consolidation_hub"

        kind = str(order_kind or ("sub_order" if clean_asm_id else "single")).strip().lower()
        if clean_asm_id and kind == "single":
            kind = "sub_order"
        if kind not in VALID_ORDER_KINDS:
            raise OrderLifecycleError(f"order_kind must be one of {sorted(VALID_ORDER_KINDS)}")

        oid = _clean_opt_str(order_id, max_len=64) or _generate_order_id("ORD")
        if not _ORDER_ID_RE.match(oid):
            raise OrderLifecycleError(f"Invalid order_id format: {oid!r}")

        snapshot = selected_quote if selected_quote else {
            "provider_id": pid,
            "process": proc,
            "region": reg,
            "quote_source": qs,
            "estimated_landed_usd": amount_str,
        }

        with contextlib.closing(self._connect()) as conn:
            if clean_asm_id and kind == "sub_order":
                parent = conn.execute("SELECT order_id FROM orders WHERE order_id = ?", (clean_asm_id,)).fetchone()
                if parent is None:
                    raise OrderNotFoundError(f"Parent assembly_order_id not found: {clean_asm_id!r}")
            with conn:
                try:
                    self._insert_order_tx(
                        conn,
                        order_id=oid,
                        order_kind=kind,
                        assembly_order_id=clean_asm_id,
                        part_id=clean_part_id,
                        title=clean_title,
                        provider_id=pid,
                        process=proc,
                        region=reg,
                        quote_source=qs,
                        destination_country=dest,
                        estimated_landed_usd=amount_str,
                        consolidation_bundle_id=clean_bundle_id,
                        consolidation_hub_provider=clean_hub,
                        quote_snapshot=snapshot,
                        actor=clean_actor,
                        note=clean_note or "Order created in QUOTED state",
                    )
                except sqlite3.IntegrityError as exc:
                    raise OrderLifecycleError(f"Order already exists: {oid!r}") from exc

        return self.get_order(oid, include_events=True, include_children=True, verify_chain=True)

    def create_assembly_order(
        self,
        assembly_plan: dict[str, Any],
        *,
        order_id: str | None = None,
        actor: str = "router",
        note: str | None = None,
        consolidation_bundle_id: str | None = None,
    ) -> dict[str, Any]:
        """Atomically create a parent assembly order + child per-factory sub-orders & CN consolidation bundle."""
        if not isinstance(assembly_plan, dict):
            raise OrderLifecycleError("assembly_plan must be a JSON object")
        if assembly_plan.get("ok") is not True:
            raise OrderLifecycleError("Cannot create assembly order from a failed or blocked assembly_plan")
        parts = assembly_plan.get("parts")
        if not isinstance(parts, list) or not parts:
            raise OrderLifecycleError("assembly_plan.parts must be a non-empty list")

        parent_oid = _clean_opt_str(order_id, max_len=64) or _generate_order_id("ORD-ASM")
        if not _ORDER_ID_RE.match(parent_oid):
            raise OrderLifecycleError(f"Invalid assembly order_id format: {parent_oid!r}")

        title = _clean_opt_str(assembly_plan.get("title") or assembly_plan.get("assembly_id") or parent_oid) or parent_oid
        dest = str(assembly_plan.get("destination_country") or "US").strip().upper()
        total_amount = _fmt_money(_money(assembly_plan.get("recommended_total_usd") or assembly_plan.get("direct_total_usd") or "0.00"))
        clean_actor = _clean_opt_str(actor) or "router"
        clean_note = _clean_opt_str(note, max_len=500)

        consolidation = assembly_plan.get("consolidation") if isinstance(assembly_plan.get("consolidation"), dict) else {}
        cn_applied = bool(consolidation.get("applied"))
        cn_part_ids = {str(p) for p in (consolidation.get("cn_part_ids") or [])}
        hub_provider = str(consolidation.get("hub_provider_id") or consolidation.get("hub_provider") or "cn_consolidation_hub")
        bundle_id = _clean_opt_str(consolidation_bundle_id, max_len=64) or (_generate_bundle_id() if cn_applied else None)

        qsum = assembly_plan.get("quote_sources_summary") if isinstance(assembly_plan.get("quote_sources_summary"), dict) else {}
        if int(qsum.get("live_api") or 0) > 0 and int(qsum.get("formula_estimate_pre_api") or 0) == 0:
            parent_qs = "live_api"
        elif int(qsum.get("formula_estimate_pre_api") or 0) == 0 and int(qsum.get("local_edge") or 0) > 0:
            parent_qs = "local_edge"
        else:
            parent_qs = "formula_estimate_pre_api"

        with contextlib.closing(self._connect()) as conn:
            with conn:
                try:
                    self._insert_order_tx(
                        conn,
                        order_id=parent_oid,
                        order_kind="assembly",
                        assembly_order_id=parent_oid,
                        part_id=None,
                        title=title,
                        provider_id=hub_provider if cn_applied else "multi_provider_assembly",
                        process="assembly",
                        region="GLOBAL",
                        quote_source=parent_qs,
                        destination_country=dest,
                        estimated_landed_usd=total_amount,
                        consolidation_bundle_id=bundle_id,
                        consolidation_hub_provider=hub_provider if bundle_id else None,
                        quote_snapshot={
                            "assembly_id": assembly_plan.get("assembly_id"),
                            "strategy": assembly_plan.get("strategy"),
                            "direct_total_usd": assembly_plan.get("direct_total_usd"),
                            "consolidated_total_usd": assembly_plan.get("consolidated_total_usd"),
                            "recommended_total_usd": total_amount,
                            "consolidation_savings_usd": assembly_plan.get("consolidation_savings_usd"),
                            "critical_path_lead_days": assembly_plan.get("critical_path_lead_days"),
                            "consolidation": consolidation,
                        },
                        actor=clean_actor,
                        note=clean_note or f"Assembly order created ({len(parts)} parts)",
                    )
                except sqlite3.IntegrityError as exc:
                    raise OrderLifecycleError(f"Assembly order already exists: {parent_oid!r}") from exc

                for idx, part in enumerate(parts, start=1):
                    if not isinstance(part, dict):
                        continue
                    sel = part.get("selected")
                    if not isinstance(sel, dict):
                        continue
                    part_id = _clean_opt_str(part.get("part_id") or f"part_{idx}", max_len=80) or f"part_{idx}"
                    part_title = _clean_opt_str(part.get("name") or part_id) or part_id
                    child_oid = f"{parent_oid}-P{idx:02d}"
                    in_bundle = bool(bundle_id and part_id in cn_part_ids)
                    child_qs = str(sel.get("quote_source") or "formula_estimate_pre_api").strip()
                    if child_qs not in VALID_QUOTE_SOURCES:
                        child_qs = "formula_estimate_pre_api"
                    self._insert_order_tx(
                        conn,
                        order_id=child_oid,
                        order_kind="sub_order",
                        assembly_order_id=parent_oid,
                        part_id=part_id,
                        title=part_title,
                        provider_id=str(sel["provider_id"]).strip().lower(),
                        process=str(part.get("process") or "unknown").strip().lower(),
                        region=str(sel.get("region") or "GLOBAL").strip().upper(),
                        quote_source=child_qs,
                        destination_country=dest,
                        estimated_landed_usd=_fmt_money(_money(sel["estimated_landed_usd"])),
                        consolidation_bundle_id=bundle_id if in_bundle else None,
                        consolidation_hub_provider=hub_provider if in_bundle else None,
                        quote_snapshot=sel,
                        actor=clean_actor,
                        note=f"Sub-order for assembly {parent_oid} ({part_id})",
                    )

        return self.get_order(parent_oid, include_events=True, include_children=True, verify_chain=True)

    def advance_order(
        self,
        order_id: str,
        to_state: str,
        *,
        actor: str = "operator",
        note: str | None = None,
        spend_approval_token: str | None = None,
        approved_by: str | None = None,
        max_spend_usd: Decimal | float | int | str | None = None,
        tracking_number: str | None = None,
        carrier: str | None = None,
        evidence_sha256: str | None = None,
        consolidation_bundle_id: str | None = None,
    ) -> dict[str, Any]:
        """Validate FSM transition, enforce fail-closed Human Spend Gate, and append chained audit event."""
        oid = _clean_opt_str(order_id, max_len=64)
        if not oid:
            raise OrderNotFoundError("order_id is required")
        target = str(to_state or "").strip().upper()
        if target not in ALLOWED_TRANSITIONS:
            raise InvalidTransitionError(f"Unknown order state: {to_state!r}; valid states: {ORDER_STATES}")

        clean_actor = _clean_opt_str(actor) or "operator"
        clean_note = _clean_opt_str(note, max_len=500)
        clean_tracking = _clean_opt_str(tracking_number, max_len=120)
        clean_carrier = _clean_opt_str(carrier, max_len=80)
        clean_evidence = _validate_evidence_sha256(evidence_sha256)
        clean_bundle = _clean_opt_str(consolidation_bundle_id, max_len=64)

        with contextlib.closing(self._connect()) as conn:
            with conn:
                row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (oid,)).fetchone()
                if row is None:
                    raise OrderNotFoundError(f"Order not found: {oid!r}")

                current_state = str(row["state"])
                allowed_next = ALLOWED_TRANSITIONS.get(current_state, frozenset())
                if target not in allowed_next:
                    raise InvalidTransitionError(
                        f"Illegal order transition {current_state} -> {target} for {oid}; "
                        f"allowed next states: {sorted(allowed_next)}"
                    )

                est_usd = _money(row["estimated_landed_usd"])
                ev_approved_by: str | None = None
                ev_max_spend: str | None = None
                ev_token_sha: str | None = None

                # Fail-closed Human Spend Gate for APPROVED and PLACED
                if target in SPEND_GATED_STATES:
                    if not isinstance(spend_approval_token, str) or not spend_approval_token.strip():
                        raise SpendGateError(
                            f"Transition to {target} blocked by Human Spend Gate: non-empty spend_approval_token is required"
                        )
                    clean_approver = _clean_opt_str(approved_by, max_len=120)
                    if not clean_approver:
                        raise SpendGateError(
                            f"Transition to {target} blocked by Human Spend Gate: non-empty approved_by is required"
                        )
                    if max_spend_usd is None or str(max_spend_usd).strip() == "":
                        raise SpendGateError(
                            f"Transition to {target} blocked by Human Spend Gate: max_spend_usd is required"
                        )
                    max_usd = _money(max_spend_usd)
                    if max_usd < est_usd:
                        raise SpendGateError(
                            f"Transition to {target} blocked by Human Spend Gate: "
                            f"max_spend_usd (${_fmt_money(max_usd)}) < estimated_landed_usd (${_fmt_money(est_usd)})"
                        )
                    ev_approved_by = clean_approver
                    ev_max_spend = _fmt_money(max_usd)
                    ev_token_sha = _hash_token(spend_approval_token.strip())

                last_ev = conn.execute(
                    "SELECT seq, event_hash FROM order_events WHERE order_id = ? ORDER BY seq DESC LIMIT 1",
                    (oid,),
                ).fetchone()
                if last_ev is None:
                    raise OrderLifecycleError(f"Audit chain corrupted: missing genesis event for {oid}")

                next_seq = int(last_ev["seq"]) + 1
                prev_hash = str(last_ev["event_hash"])
                now_iso = _utc_now_iso()
                effective_bundle = clean_bundle or row["consolidation_bundle_id"]
                effective_hub = row["consolidation_hub_provider"] or (
                    "cn_consolidation_hub" if effective_bundle or target in ("CONSOLIDATION_INBOUND", "CONSOLIDATION_OUTBOUND") else None
                )

                event_hash = compute_transition_event_hash(
                    order_id=oid,
                    seq=next_seq,
                    prev_hash=prev_hash,
                    from_state=current_state,
                    to_state=target,
                    timestamp=now_iso,
                    actor=clean_actor,
                    note=clean_note,
                    tracking_number=clean_tracking,
                    carrier=clean_carrier,
                    evidence_sha256=clean_evidence,
                    consolidation_bundle_id=effective_bundle,
                    approved_by=ev_approved_by,
                    max_spend_usd=ev_max_spend,
                    spend_approval_token_sha256=ev_token_sha,
                )

                conn.execute(
                    """
                    INSERT INTO order_events (
                        order_id, seq, prev_hash, event_hash, from_state, to_state,
                        timestamp, actor, note, tracking_number, carrier, evidence_sha256,
                        consolidation_bundle_id, approved_by, max_spend_usd, spend_approval_token_sha256
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        oid,
                        next_seq,
                        prev_hash,
                        event_hash,
                        current_state,
                        target,
                        now_iso,
                        clean_actor,
                        clean_note,
                        clean_tracking,
                        clean_carrier,
                        clean_evidence,
                        effective_bundle,
                        ev_approved_by,
                        ev_max_spend,
                        ev_token_sha,
                    ),
                )

                conn.execute(
                    """
                    UPDATE orders SET
                        state = ?,
                        tracking_number = COALESCE(?, tracking_number),
                        carrier = COALESCE(?, carrier),
                        evidence_sha256 = COALESCE(?, evidence_sha256),
                        consolidation_bundle_id = COALESCE(?, consolidation_bundle_id),
                        consolidation_hub_provider = COALESCE(?, consolidation_hub_provider),
                        approved_by = COALESCE(?, approved_by),
                        max_spend_usd = COALESCE(?, max_spend_usd),
                        spend_approval_token_sha256 = COALESCE(?, spend_approval_token_sha256),
                        head_hash = ?,
                        updated_at = ?
                    WHERE order_id = ?
                    """,
                    (
                        target,
                        clean_tracking,
                        clean_carrier,
                        clean_evidence,
                        effective_bundle,
                        effective_hub,
                        ev_approved_by,
                        ev_max_spend,
                        ev_token_sha,
                        event_hash,
                        now_iso,
                        oid,
                    ),
                )

        return self.get_order(oid, include_events=True, include_children=True, verify_chain=True)

    def verify_order_audit_chain(self, order_id: str) -> dict[str, Any]:
        """Recompute and verify every SHA-256 link in an order's tamper-evident transition chain."""
        oid = _clean_opt_str(order_id, max_len=64)
        if not oid:
            raise OrderNotFoundError("order_id is required")

        with contextlib.closing(self._connect()) as conn:
            order_row = conn.execute("SELECT order_id, state, head_hash FROM orders WHERE order_id = ?", (oid,)).fetchone()
            if order_row is None:
                raise OrderNotFoundError(f"Order not found: {oid!r}")
            events = conn.execute(
                "SELECT * FROM order_events WHERE order_id = ? ORDER BY seq ASC",
                (oid,),
            ).fetchall()

        errors: list[str] = []
        if not events:
            errors.append("Audit chain is empty (missing genesis QUOTED event)")
            return {
                "ok": False,
                "valid": False,
                "order_id": oid,
                "event_count": 0,
                "head_hash": None,
                "errors": errors,
            }

        expected_prev = GENESIS_PREV_HASH
        expected_from: str | None = None
        last_hash = ""
        last_state = ""

        for idx, ev in enumerate(events, start=1):
            seq = int(ev["seq"])
            if seq != idx:
                errors.append(f"Non-contiguous sequence number at index {idx}: got seq={seq}")
            if str(ev["prev_hash"]) != expected_prev:
                errors.append(f"Broken prev_hash link at seq={seq}: expected {expected_prev}, got {ev['prev_hash']}")
            if ev["from_state"] != expected_from:
                errors.append(f"State continuity mismatch at seq={seq}: expected from_state={expected_from!r}, got {ev['from_state']!r}")
            if idx == 1 and str(ev["to_state"]) != "QUOTED":
                errors.append(f"Genesis event must land in QUOTED, got {ev['to_state']!r}")
            if idx > 1 and str(ev["to_state"]) not in ALLOWED_TRANSITIONS.get(str(ev["from_state"]), frozenset()):
                errors.append(f"Disallowed transition recorded at seq={seq}: {ev['from_state']} -> {ev['to_state']}")

            recomputed = compute_transition_event_hash(
                order_id=str(ev["order_id"]),
                seq=seq,
                prev_hash=str(ev["prev_hash"]),
                from_state=ev["from_state"],
                to_state=str(ev["to_state"]),
                timestamp=str(ev["timestamp"]),
                actor=str(ev["actor"]),
                note=ev["note"],
                tracking_number=ev["tracking_number"],
                carrier=ev["carrier"],
                evidence_sha256=ev["evidence_sha256"],
                consolidation_bundle_id=ev["consolidation_bundle_id"],
                approved_by=ev["approved_by"],
                max_spend_usd=ev["max_spend_usd"],
                spend_approval_token_sha256=ev["spend_approval_token_sha256"],
            )
            if recomputed != str(ev["event_hash"]):
                errors.append(f"Event hash tamper detected at seq={seq}: recomputed {recomputed}, stored {ev['event_hash']}")

            expected_prev = str(ev["event_hash"])
            expected_from = str(ev["to_state"])
            last_hash = str(ev["event_hash"])
            last_state = str(ev["to_state"])

        if str(order_row["head_hash"]) != last_hash:
            errors.append(f"Order head_hash mismatch: orders.head_hash={order_row['head_hash']} != last event {last_hash}")
        if str(order_row["state"]) != last_state:
            errors.append(f"Order state mismatch: orders.state={order_row['state']} != last event to_state={last_state}")

        valid = len(errors) == 0
        return {
            "ok": valid,
            "valid": valid,
            "order_id": oid,
            "event_count": len(events),
            "head_hash": last_hash,
            "errors": errors,
        }

    def _serialize_order_row(self, row: sqlite3.Row) -> dict[str, Any]:
        state = str(row["state"])
        return {
            "schema": str(row["schema_version"]),
            "order_id": str(row["order_id"]),
            "order_kind": str(row["order_kind"]),
            "assembly_order_id": row["assembly_order_id"],
            "part_id": row["part_id"],
            "title": str(row["title"]),
            "provider_id": str(row["provider_id"]),
            "process": str(row["process"]),
            "region": str(row["region"]),
            "quote_source": str(row["quote_source"]),
            "destination_country": str(row["destination_country"]),
            "currency": str(row["currency"]),
            "estimated_landed_usd": str(row["estimated_landed_usd"]),
            "max_spend_usd": row["max_spend_usd"],
            "approved_by": row["approved_by"],
            "spend_approval_token_sha256": row["spend_approval_token_sha256"],
            "state": state,
            "is_terminal": state in TERMINAL_ORDER_STATES,
            "allowed_next_states": sorted(ALLOWED_TRANSITIONS.get(state, frozenset())),
            "tracking_number": row["tracking_number"],
            "carrier": row["carrier"],
            "consolidation_bundle_id": row["consolidation_bundle_id"],
            "consolidation_hub_provider": row["consolidation_hub_provider"],
            "evidence_sha256": row["evidence_sha256"],
            "quote_snapshot": json.loads(row["quote_snapshot_json"]),
            "head_hash": str(row["head_hash"]),
            "created_at": str(row["created_at"]),
            "updated_at": str(row["updated_at"]),
        }

    def _serialize_event_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "schema": ORDER_EVENT_SCHEMA_VERSION,
            "order_id": str(row["order_id"]),
            "seq": int(row["seq"]),
            "prev_hash": str(row["prev_hash"]),
            "event_hash": str(row["event_hash"]),
            "from_state": row["from_state"],
            "to_state": str(row["to_state"]),
            "timestamp": str(row["timestamp"]),
            "actor": str(row["actor"]),
            "note": row["note"],
            "tracking_number": row["tracking_number"],
            "carrier": row["carrier"],
            "evidence_sha256": row["evidence_sha256"],
            "consolidation_bundle_id": row["consolidation_bundle_id"],
            "approved_by": row["approved_by"],
            "max_spend_usd": row["max_spend_usd"],
            "spend_approval_token_sha256": row["spend_approval_token_sha256"],
        }

    def get_order(
        self,
        order_id: str,
        *,
        include_events: bool = True,
        include_children: bool = True,
        verify_chain: bool = True,
    ) -> dict[str, Any]:
        oid = _clean_opt_str(order_id, max_len=64)
        if not oid:
            raise OrderNotFoundError("order_id is required")

        with contextlib.closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (oid,)).fetchone()
            if row is None:
                raise OrderNotFoundError(f"Order not found: {oid!r}")
            order_doc = self._serialize_order_row(row)

            events: list[dict[str, Any]] = []
            if include_events:
                ev_rows = conn.execute(
                    "SELECT * FROM order_events WHERE order_id = ? ORDER BY seq ASC",
                    (oid,),
                ).fetchall()
                events = [self._serialize_event_row(e) for e in ev_rows]

            child_orders: list[dict[str, Any]] = []
            if include_children and order_doc["order_kind"] == "assembly":
                child_rows = conn.execute(
                    "SELECT * FROM orders WHERE assembly_order_id = ? AND order_kind = 'sub_order' ORDER BY order_id ASC",
                    (oid,),
                ).fetchall()
                child_orders = [self._serialize_order_row(c) for c in child_rows]

            bundle_members: list[dict[str, Any]] = []
            bundle_id = order_doc.get("consolidation_bundle_id")
            if include_children and bundle_id:
                b_rows = conn.execute(
                    "SELECT order_id, order_kind, part_id, provider_id, state, tracking_number, carrier "
                    "FROM orders WHERE consolidation_bundle_id = ? AND order_kind != 'assembly' ORDER BY order_id ASC",
                    (bundle_id,),
                ).fetchall()
                bundle_members = [dict(r) for r in b_rows]

        result: dict[str, Any] = {"ok": True, **order_doc}
        if include_events:
            result["events"] = events
            result["event_count"] = len(events)
        if verify_chain:
            verification = self.verify_order_audit_chain(oid)
            result["audit_chain_valid"] = verification["valid"]
            result["audit_verification"] = verification
        if order_doc["order_kind"] == "assembly":
            by_state: dict[str, int] = {}
            for ch in child_orders:
                st = ch["state"]
                by_state[st] = by_state.get(st, 0) + 1
            result["child_orders"] = child_orders
            result["child_count"] = len(child_orders)
            result["assembly_progress"] = {
                "total_sub_orders": len(child_orders),
                "by_state": by_state,
                "all_metrology_passed": bool(child_orders) and all(c["state"] == "METROLOGY_PASS" for c in child_orders),
            }
        if bundle_id:
            result["consolidation_bundle"] = {
                "bundle_id": bundle_id,
                "hub_provider": order_doc.get("consolidation_hub_provider") or "cn_consolidation_hub",
                "member_count": len(bundle_members),
                "members": bundle_members,
            }
        return result

    def list_orders(
        self,
        *,
        state: str | None = None,
        provider_id: str | None = None,
        assembly_order_id: str | None = None,
        consolidation_bundle_id: str | None = None,
        order_kind: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        clauses: list[str] = []
        params: list[Any] = []
        if state:
            st = str(state).strip().upper()
            if st not in ALLOWED_TRANSITIONS:
                raise OrderLifecycleError(f"Unknown state filter: {state!r}")
            clauses.append("state = ?")
            params.append(st)
        if provider_id:
            clauses.append("provider_id = ?")
            params.append(str(provider_id).strip().lower())
        if assembly_order_id:
            clauses.append("assembly_order_id = ?")
            params.append(str(assembly_order_id).strip())
        if consolidation_bundle_id:
            clauses.append("consolidation_bundle_id = ?")
            params.append(str(consolidation_bundle_id).strip())
        if order_kind:
            kind = str(order_kind).strip().lower()
            if kind not in VALID_ORDER_KINDS:
                raise OrderLifecycleError(f"Unknown order_kind filter: {order_kind!r}")
            clauses.append("order_kind = ?")
            params.append(kind)

        clamped_limit = max(1, min(int(limit), 500))
        where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM orders{where_sql} ORDER BY created_at DESC, order_id DESC LIMIT ?"
        params.append(clamped_limit)

        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        orders = [self._serialize_order_row(r) for r in rows]
        return {
            "ok": True,
            "schema": ORDER_SCHEMA_VERSION,
            "db_path": str(self.db_path),
            "count": len(orders),
            "orders": orders,
        }

    def close(self) -> None:
        """No-op hook (connections are opened and closed cleanly per transaction)."""

    def __enter__(self) -> OrderLifecycleStore:
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()


def verify_order_audit_chain(
    order_id: str,
    *,
    db_path: pathlib.Path | str | None = None,
) -> dict[str, Any]:
    """Top-level helper to verify an order's SHA-256 tamper-evident audit chain."""
    return OrderLifecycleStore(db_path=db_path).verify_order_audit_chain(order_id)
