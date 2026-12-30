#!/usr/bin/env python3
"""RealWorld Router — Extensible Multi-Part Hardware Routing Protocol Engine (RWRP v1).

Routes single hardware jobs AND complete multi-part physical assemblies across built-in
and third-party declarative plugin providers (`rwrp.provider.v1`) using explicit Pareto
strategies (`balanced`, `cheapest`, `fastest`, `local_first`), smart China cross-factory
consolidation, fail-closed safety gating (>48V), and zero-spend circuit-breaker probes.
"""
from __future__ import annotations

import argparse
import copy
import json
import pathlib
import sys
import time
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable

HERE = pathlib.Path(__file__).resolve().parent
FAB_API_DIR = HERE.parent / "fab-api"
for _p in (HERE, FAB_API_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import rwc_fab as fab  # noqa: E402
from credentials import get_credentials_status, load_router_credentials  # noqa: E402
from order_lifecycle import (  # noqa: E402
    ORDER_STATES,
    OrderLifecycleError,
    OrderLifecycleStore,
)
from plugin_registry import (  # noqa: E402
    get_registered_plugins,
    load_plugin_manifests,
    resolve_plugins_dir,
    validate_provider_manifest,
)
from providers import PROVIDER_SPECS, default_http_json, get_provider_catalog, quote_provider  # noqa: E402
from quote_cache import QuoteCache, extract_retry_after_seconds  # noqa: E402

ROUTER_VERSION = "1.0.0"
MONEY_Q = Decimal("0.01")
CONSOLIDATION_HUB_DAYS = 2
CONSOLIDATION_INTL_DAYS = 6

ROUTING_STRATEGIES = ("balanced", "cheapest", "fastest", "local_first")
SUPPORTED_PROCESSES = (
    "pcb_bare",
    "pcb_smt",
    "3dp_fdm",
    "3dp_sla",
    "3dp_sls_mjf",
    "cnc_alu",
    "sheet_metal",
    "parts_bom",
    "consolidation",
    "human_assembly",
)


NODE0_FULL_ASSEMBLY_PRESET: dict[str, Any] = {
    "schema": "rwrp.assembly_request.v1",
    "assembly_id": "node0_full_kit",
    "title": "RWC Node-0 Full Hardware Body Kit",
    "destination_country": "US",
    "consolidate_cn": True,
    "voltage_v": 12.0,
    "parts": [
        {
            "part_id": "node0_controller_pcb",
            "name": "Node-0 Controller & Bus-Servo PCB+SMT (5pcs)",
            "process": "pcb_smt",
            "layers": 2,
            "width_mm": 54.0,
            "height_mm": 38.0,
            "min_trace_mm": 0.15,
            "min_drill_mm": 0.3,
            "quantity": 5,
            "voltage_v": 12.0,
            "mass_g": 95.0,
            "has_rf": True,
            "hs_code": "8534.00",
            "bom": [
                {"comment": "ESP32-S3-WROOM-1-N16R8", "designator": "U1", "lcsc_part": "C2913202", "has_rf": True, "hs_code": "8542.31"},
                {"comment": "INA219AIDCNR", "designator": "U2", "lcsc_part": "C87469", "hs_code": "8542.39"},
                {"comment": "AS5600-ASOM", "designator": "U3", "lcsc_part": "C131797", "hs_code": "8542.39"},
                {"comment": "CH224K", "designator": "U4", "lcsc_part": "C970725", "hs_code": "8542.39"},
                {"comment": "MP1584EN-LF-Z", "designator": "U5", "lcsc_part": "C14259", "hs_code": "8542.39"},
                {"comment": "SN74LVC1G125DBVR", "designator": "U6", "lcsc_part": "C7828", "hs_code": "8542.39"},
                {"comment": "AMS1117-3.3", "designator": "U7", "lcsc_part": "C6186", "hs_code": "8542.39"},
                {"comment": "TYPE-C-31-M-12", "designator": "J1", "lcsc_part": "C165948", "hs_code": "8536.69"},
            ],
            "cpl": [
                {"designator": "U1", "mid_x_mm": 44.0, "mid_y_mm": 19.0, "layer": "Top", "rotation_deg": 0},
                {"designator": "U2", "mid_x_mm": 18.0, "mid_y_mm": 11.0, "layer": "Top", "rotation_deg": 90},
                {"designator": "U3", "mid_x_mm": 20.5, "mid_y_mm": 18.5, "layer": "Top", "rotation_deg": 0},
                {"designator": "U4", "mid_x_mm": 11.5, "mid_y_mm": 19.0, "layer": "Top", "rotation_deg": 0},
            ],
        },
        {
            "part_id": "node0_enclosure_shell",
            "name": "Node-0 Calibrated PLA Enclosure Shell",
            "process": "3dp_fdm",
            "dimensions_mm": [64.0, 46.0, 28.0],
            "material": "PLA",
            "estimated_mass_g": 24.5,
            "quantity": 1,
            "mass_g": 25.0,
            "hs_code": "3926.90",
        },
        {
            "part_id": "node0_cnc_servo_bracket",
            "name": "Node-0 CNC 6061-T6 Servo Mounting Bracket",
            "process": "cnc_alu",
            "dimensions_mm": [52.0, 34.0, 16.0],
            "material": "6061-T6",
            "min_wall_mm": 2.0,
            "min_internal_radius_mm": 1.5,
            "quantity": 2,
            "mass_g": 65.0,
            "hs_code": "7616.99",
        },
        {
            "part_id": "node0_core_ics_bom",
            "name": "Node-0 Core IC & Sensor Spare Kit",
            "process": "parts_bom",
            "quantity": 1,
            "mass_g": 35.0,
            "has_rf": True,
            "hs_code": "8542.31",
            "parts": [
                {"mpn": "ESP32-S3-WROOM-1-N16R8", "quantity": 5, "has_rf": True, "hs_code": "8542.31"},
                {"mpn": "INA219AIDCNR", "quantity": 5, "hs_code": "8542.39"},
                {"mpn": "AS5600-ASOM", "quantity": 5, "hs_code": "8542.39"},
            ],
        },
        {
            "part_id": "node0_metrology_qc",
            "name": "Node-0 Caliper Metrology & Bench Assembly Check",
            "process": "human_assembly",
            "title": "Node-0 Caliper Metrology & Bench Assembly Check",
            "bounty_usd": "15.00",
            "quantity": 1,
            "optional": True,
        },
    ],
}

ASSEMBLY_PRESETS: dict[str, dict[str, Any]] = {
    "node0_full_kit": NODE0_FULL_ASSEMBLY_PRESET,
}


def _money(val: Decimal | float | str) -> Decimal:
    return Decimal(str(val)).quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def _fmt(val: Decimal) -> str:
    return f"{val.quantize(MONEY_Q, rounding=ROUND_HALF_UP):.2f}"


class ProviderCircuitBreaker:
    """In-memory per-provider circuit breaker (`closed` | `degraded` | `open`)."""

    def __init__(self, *, failure_threshold: int = 3, cooldown_s: float = 60.0) -> None:
        self.failure_threshold = max(1, int(failure_threshold))
        self.cooldown_s = max(1.0, float(cooldown_s))
        self._records: dict[str, dict[str, Any]] = {}

    def record_success(self, provider_id: str) -> None:
        self._records[provider_id] = {
            "failure_count": 0,
            "last_error": None,
            "opened_until": 0.0,
        }

    def record_failure(self, provider_id: str, error: str = "") -> None:
        rec = self._records.setdefault(
            provider_id,
            {"failure_count": 0, "last_error": None, "opened_until": 0.0},
        )
        rec["failure_count"] = int(rec["failure_count"]) + 1
        rec["last_error"] = str(error)[:240] if error else "upstream_error"
        if rec["failure_count"] >= self.failure_threshold:
            rec["opened_until"] = time.monotonic() + self.cooldown_s

    def state(self, provider_id: str) -> dict[str, Any]:
        rec = self._records.get(provider_id)
        if not rec or int(rec.get("failure_count", 0)) == 0:
            return {"circuit_state": "closed", "failure_count": 0, "last_error": None}
        failures = int(rec["failure_count"])
        opened_until = float(rec.get("opened_until", 0.0))
        now = time.monotonic()
        if failures >= self.failure_threshold and now < opened_until:
            cstate = "open"
        else:
            cstate = "degraded"
        return {
            "circuit_state": cstate,
            "failure_count": failures,
            "last_error": rec.get("last_error"),
        }

    def is_open(self, provider_id: str) -> bool:
        return self.state(provider_id)["circuit_state"] == "open"


def _score_candidates(candidates: list[dict[str, Any]], *, strategy: str, destination_country: str) -> list[dict[str, Any]]:
    if not candidates:
        return []
    dest = (destination_country or "US").strip().upper()
    costs = [float(c["estimated_landed_usd"]) for c in candidates]
    days = [float(c["total_lead_days"]) for c in candidates]
    min_c, max_c = min(costs), max(costs)
    min_d, max_d = min(days), max(days)

    scored: list[dict[str, Any]] = []
    for c in candidates:
        cost = float(c["estimated_landed_usd"])
        lead = float(c["total_lead_days"])
        norm_c = 1.0 if max_c == min_c else 1.0 - (cost - min_c) / (max_c - min_c)
        norm_d = 1.0 if max_d == min_d else 1.0 - (lead - min_d) / (max_d - min_d)
        is_local = c["region"] == "LOCAL"
        is_domestic = c["region"] == dest
        live_bonus = 1.0 if c["quote_source"] in ("live_api", "local_edge") else 0.0

        if strategy == "cheapest":
            score = norm_c * 0.85 + norm_d * 0.15
        elif strategy == "fastest":
            score = norm_d * 0.85 + norm_c * 0.15
        elif strategy == "local_first":
            loc_bonus = 1.0 if is_local else (0.75 if is_domestic else (0.25 if c["region"] == "GLOBAL" else 0.0))
            score = loc_bonus * 0.65 + norm_d * 0.20 + norm_c * 0.15
        else:  # balanced
            score = norm_c * 0.55 + norm_d * 0.35 + live_bonus * 0.10

        entry = dict(c)
        entry["route_score"] = round(score * 100.0, 1)
        scored.append(entry)

    if strategy == "cheapest":
        scored.sort(key=lambda x: (float(x["estimated_landed_usd"]), int(x["total_lead_days"]), -x["route_score"]))
    elif strategy == "fastest":
        scored.sort(key=lambda x: (int(x["total_lead_days"]), float(x["estimated_landed_usd"]), -x["route_score"]))
    else:
        scored.sort(key=lambda x: (-x["route_score"], float(x["estimated_landed_usd"]), int(x["total_lead_days"])))
    return scored


def _extract_part_hazmat(part_spec: dict[str, Any]) -> tuple[bool, bool, bool]:
    has_bat = bool(part_spec.get("has_battery"))
    has_mag = bool(part_spec.get("has_magnet"))
    has_rf = bool(part_spec.get("has_rf"))
    for key in ("bom", "parts", "sub_orders"):
        nested = part_spec.get(key)
        if isinstance(nested, list):
            for item in nested:
                if not isinstance(item, dict):
                    continue
                has_bat = has_bat or bool(item.get("has_battery"))
                has_mag = has_mag or bool(item.get("has_magnet"))
                has_rf = has_rf or bool(item.get("has_rf"))
    return has_bat, has_mag, has_rf


class RealWorldRouter:
    """Unified multi-provider physical execution & assembly router (RWRP v1)."""

    def __init__(
        self,
        *,
        runtime_dir: pathlib.Path | None = None,
        router_env_path: pathlib.Path | None = None,
        fab_env_path: pathlib.Path | None = None,
        plugins_dir: pathlib.Path | str | None = None,
        autoload_plugins: bool = True,
        http_client: Callable[..., dict[str, Any]] | None = None,
        circuit_breaker: ProviderCircuitBreaker | None = None,
        cache_db_path: pathlib.Path | str | None = None,
        quote_cache: QuoteCache | None = None,
        order_db_path: pathlib.Path | str | None = None,
        order_store: OrderLifecycleStore | None = None,
    ) -> None:
        self.runtime_dir = runtime_dir
        self.router_env_path = router_env_path
        self.fab_env_path = fab_env_path
        self.plugins_dir = pathlib.Path(plugins_dir).expanduser() if plugins_dir is not None else None
        self.autoload_plugins = autoload_plugins
        self.http_client = http_client or default_http_json
        self.circuit_breaker = circuit_breaker or ProviderCircuitBreaker()
        self.cache_db_path = pathlib.Path(cache_db_path).expanduser() if cache_db_path is not None else None
        self._quote_cache: QuoteCache | None = quote_cache
        self.order_db_path = pathlib.Path(order_db_path).expanduser() if order_db_path is not None else None
        self._order_store: OrderLifecycleStore | None = order_store
        self._instance_plugins: dict[str, dict[str, Any]] = {}

    def get_quote_cache(self) -> QuoteCache:
        """Return this router's persistent SQLite WAL QuoteCache (lazily initialized)."""
        if self._quote_cache is None:
            self._quote_cache = QuoteCache(db_path=self.cache_db_path)
        return self._quote_cache

    def get_order_store(self) -> OrderLifecycleStore:
        """Return this router's persistent SQLite WAL OrderLifecycleStore (lazily initialized)."""
        if self._order_store is None:
            self._order_store = OrderLifecycleStore(db_path=self.order_db_path)
        return self._order_store

    def get_cache_stats(self, *, prune: bool = False) -> dict[str, Any]:
        return self.get_quote_cache().stats(prune=prune)

    def record_provider_rate_limit(
        self,
        provider_id: str,
        retry_after_s: float,
        *,
        reason: str = "http_429_rate_limit",
    ) -> dict[str, Any]:
        return self.get_quote_cache().record_rate_limit(provider_id, retry_after_s, reason=reason)

    def create_order(self, **kwargs: Any) -> dict[str, Any]:
        return self.get_order_store().create_order(**kwargs)

    def create_assembly_order(self, assembly_plan: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        return self.get_order_store().create_assembly_order(assembly_plan, **kwargs)

    def advance_order(self, order_id: str, to_state: str, **kwargs: Any) -> dict[str, Any]:
        return self.get_order_store().advance_order(order_id, to_state, **kwargs)

    def get_order(
        self,
        order_id: str,
        *,
        include_events: bool = True,
        include_children: bool = True,
        verify_chain: bool = True,
    ) -> dict[str, Any]:
        return self.get_order_store().get_order(
            order_id,
            include_events=include_events,
            include_children=include_children,
            verify_chain=verify_chain,
        )

    def list_orders(self, **kwargs: Any) -> dict[str, Any]:
        return self.get_order_store().list_orders(**kwargs)

    def verify_order_audit_chain(self, order_id: str) -> dict[str, Any]:
        return self.get_order_store().verify_order_audit_chain(order_id)

    def register_plugin(self, manifest: dict[str, Any]) -> dict[str, Any]:
        """Validate and register a `rwrp.provider.v1` plugin scoped to this router instance."""
        normalized = validate_provider_manifest(manifest)
        self._instance_plugins[normalized["id"]] = normalized
        return dict(normalized)

    def _active_plugins(self) -> dict[str, dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        if self.plugins_dir is not None:
            res = load_plugin_manifests(self.plugins_dir, register=False)
            for m in res.get("loaded") or []:
                merged[m["id"]] = m
        elif self.autoload_plugins:
            default_dir = resolve_plugins_dir(None)
            if default_dir.exists() and default_dir.is_dir() and not default_dir.is_symlink():
                res = load_plugin_manifests(default_dir, register=False)
                for m in res.get("loaded") or []:
                    merged[m["id"]] = m
        merged.update(get_registered_plugins())
        merged.update(self._instance_plugins)
        return merged

    def _all_provider_specs(self) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        plugins = self._active_plugins()
        combined: dict[str, dict[str, Any]] = dict(PROVIDER_SPECS)
        combined.update(plugins)
        return combined, plugins

    def list_providers(self, *, domain: str | None = None, process: str | None = None) -> dict[str, Any]:
        creds = load_router_credentials(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path)
        plugins = self._active_plugins()
        catalog = get_provider_catalog(creds, plugins=plugins)
        if domain:
            d = domain.strip().lower()
            catalog = [p for p in catalog if p["domain"] == d]
        if process:
            pr = process.strip().lower()
            catalog = [p for p in catalog if pr in p["processes"]]
        plugin_count = sum(1 for p in catalog if p.get("is_plugin"))
        return {
            "ok": True,
            "router": "realworld-router",
            "version": ROUTER_VERSION,
            "count": len(catalog),
            "builtin_count": len(catalog) - plugin_count,
            "plugin_count": plugin_count,
            "providers": catalog,
            "credentials": get_credentials_status(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path),
        }

    def check_provider_health(self, provider_id: str, *, timeout_s: float = 3.0) -> dict[str, Any]:
        pid = str(provider_id or "").strip().lower()
        combined, _plugins = self._all_provider_specs()
        spec = combined.get(pid)
        if spec is None:
            raise ValueError(f"Unknown provider: {pid!r}")
        health_url = spec.get("health_url")
        if not health_url:
            creds = load_router_credentials(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path)
            env_vars = list(spec.get("auth_env_vars") or [])
            missing = [k for k in env_vars if not creds.get(k)]
            is_local = spec.get("mode") == "LOCAL_EDGE" or bool(spec.get("local_edge"))
            configured = is_local or (bool(env_vars) and not missing) or (bool(spec.get("http_quote_endpoint")) and not missing)
            cb = self.circuit_breaker.state(pid)
            return {
                "ok": True,
                "provider_id": pid,
                "mode": spec["mode"],
                "health_probed": False,
                "credentials_configured": configured,
                "missing_env_keys": missing,
                "circuit_state": cb["circuit_state"],
                "status": "ready" if configured or spec["mode"] in ("ORDER_PACK", "CONSOLIDATION_HUB", "HUMAN_WO") else "needs_api_key",
            }
        clamped_timeout = min(max(0.5, float(timeout_s)), 5.0)
        t0 = time.monotonic()
        try:
            resp = self.http_client(health_url, method="GET", timeout_s=clamped_timeout)
            ms = round((time.monotonic() - t0) * 1000.0, 1)
            self.circuit_breaker.record_success(pid)
            cb = self.circuit_breaker.state(pid)
            return {
                "ok": True,
                "provider_id": pid,
                "health_probed": True,
                "latency_ms": ms,
                "circuit_state": cb["circuit_state"],
                "upstream": resp,
                "status": "online",
            }
        except Exception as exc:  # noqa: BLE001
            ms = round((time.monotonic() - t0) * 1000.0, 1)
            self.circuit_breaker.record_failure(pid, f"{type(exc).__name__}: {exc}")
            cb = self.circuit_breaker.state(pid)
            return {
                "ok": False,
                "provider_id": pid,
                "health_probed": True,
                "latency_ms": ms,
                "circuit_state": cb["circuit_state"],
                "error": f"{type(exc).__name__}: {exc}",
                "status": "unreachable",
            }

    def probe_providers(self, *, include_network: bool = False, timeout_s: float = 3.0) -> dict[str, Any]:
        """Deterministic, zero-spend readiness & circuit-breaker probe across all providers."""
        creds = load_router_credentials(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path)
        plugins = self._active_plugins()
        catalog = get_provider_catalog(creds, plugins=plugins)
        clamped_timeout = min(max(0.5, float(timeout_s)), 5.0)

        probed_items: list[dict[str, Any]] = []
        circuit_summary = {"closed": 0, "degraded": 0, "open": 0}
        live_ready_count = 0

        for entry in catalog:
            pid = entry["id"]
            is_plugin = bool(entry.get("is_plugin"))
            missing_keys = list(entry.get("missing_env_keys") or [])
            live_ready = bool(entry.get("live_ready"))
            if live_ready:
                live_ready_count += 1

            health_url = entry.get("health_url")
            network_probed = False
            reachable: bool | None = None
            latency_ms: float | None = None
            probe_error: str | None = None

            if include_network and health_url:
                network_probed = True
                t0 = time.monotonic()
                try:
                    # Strictly read-only public health endpoint, zero auth headers/keys, short timeout
                    self.http_client(health_url, method="GET", timeout_s=clamped_timeout)
                    latency_ms = round((time.monotonic() - t0) * 1000.0, 1)
                    reachable = True
                    self.circuit_breaker.record_success(pid)
                except Exception as exc:  # noqa: BLE001
                    latency_ms = round((time.monotonic() - t0) * 1000.0, 1)
                    reachable = False
                    probe_error = f"{type(exc).__name__}: {exc}"
                    self.circuit_breaker.record_failure(pid, probe_error)

            cb = self.circuit_breaker.state(pid)
            cstate = cb["circuit_state"]
            circuit_summary[cstate] = circuit_summary.get(cstate, 0) + 1

            if cstate == "open":
                status = "open"
            elif network_probed and reachable is False:
                status = "unreachable"
            elif network_probed and reachable is True:
                status = "online"
            elif entry["mode"] == "LOCAL_EDGE":
                status = "local_ready"
            elif live_ready:
                status = "ready"
            elif entry["mode"] == "DIRECT_API":
                status = "needs_api_key"
            else:
                status = "formula_only"

            probed_items.append(
                {
                    "provider_id": pid,
                    "display_name": entry["display_name"],
                    "domain": entry["domain"],
                    "mode": entry["mode"],
                    "region": entry["region"],
                    "is_plugin": is_plugin,
                    "live_ready": live_ready,
                    "missing_env_keys": missing_keys,
                    "circuit_state": cstate,
                    "failure_count": cb["failure_count"],
                    "health_probed": network_probed,
                    "network_probed": network_probed,
                    "reachable": reachable,
                    "latency_ms": latency_ms,
                    "status": status,
                    **({"error": probe_error} if probe_error else {}),
                }
            )

        plugin_count = sum(1 for item in probed_items if item["is_plugin"])
        return {
            "ok": True,
            "schema": "rwrp.provider_probe.v1",
            "router": "realworld-router",
            "version": ROUTER_VERSION,
            "include_network": bool(include_network),
            "zero_spend": True,
            "total_providers": len(probed_items),
            "builtin_provider_count": len(probed_items) - plugin_count,
            "plugin_provider_count": plugin_count,
            "registered_plugin_count": plugin_count,
            "live_ready_count": live_ready_count,
            "circuit_summary": circuit_summary,
            "credentials": get_credentials_status(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path),
            "providers": probed_items,
        }

    def route_job(
        self,
        req: dict[str, Any],
        *,
        strategy: str = "balanced",
        allow_providers: list[str] | None = None,
        exclude_providers: list[str] | None = None,
        use_cache: bool = True,
        bypass_cache: bool = False,
    ) -> dict[str, Any]:
        if not isinstance(req, dict):
            raise ValueError("Request must be a JSON object")
        strat = str(strategy or req.get("strategy") or "balanced").strip().lower()
        if strat not in ROUTING_STRATEGIES:
            raise ValueError(f"strategy must be one of {ROUTING_STRATEGIES}")
        process = str(req.get("process") or "").strip().lower()
        if process not in SUPPORTED_PROCESSES:
            raise ValueError(f"process must be one of {SUPPORTED_PROCESSES}")
        dest = str(req.get("destination_country") or "US").strip().upper()

        # Fail-closed safety & compliance gate across all providers
        items = req.get("parts") if isinstance(req.get("parts"), list) else (req.get("bom") if isinstance(req.get("bom"), list) else req.get("sub_orders"))
        compliance = fab.validate_safety_and_compliance(
            title=str(req.get("title") or f"RealWorld Router {process}"),
            instructions=str(req.get("notes") or req.get("instructions") or ""),
            category=str(req.get("category") or "general_hardware"),
            voltage_v=req.get("voltage_v", 0.0),
            licensed_electrician_cert=req.get("licensed_electrician_cert", False),
            items=items if isinstance(items, list) else None,
        )
        if not compliance["allowed"]:
            return {
                "ok": False,
                "code": "SAFETY_POLICY_BLOCKED",
                "schema": "rwrp.route_decision.v1",
                "router": "realworld-router",
                "version": ROUTER_VERSION,
                "strategy": strat,
                "process": process,
                "destination_country": dest,
                "compliance": compliance,
                "selected": None,
                "ranked_candidates": [],
                "skipped_candidates": [],
            }

        allow_set = {str(p).strip().lower() for p in (allow_providers or req.get("allow_providers") or []) if str(p).strip()}
        excl_set = {str(p).strip().lower() for p in (exclude_providers or req.get("exclude_providers") or []) if str(p).strip()}
        creds = load_router_credentials(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path)
        combined_specs, active_plugins = self._all_provider_specs()

        effective_use_cache = bool(use_cache) and (req.get("use_cache") is not False)
        effective_bypass = bool(bypass_cache) or bool(req.get("bypass_cache", False))
        cache = self.get_quote_cache() if effective_use_cache else None
        cache_spec = {**req, "destination_country": dest}

        eligible: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        cache_hits = 0
        cache_stale_hits = 0
        cache_misses = 0
        rate_limited_providers: list[str] = []

        for pid, spec in combined_specs.items():
            if process not in spec["processes"]:
                continue
            if allow_set and pid not in allow_set:
                continue
            if pid in excl_set:
                skipped.append({"provider_id": pid, "reason": "excluded_by_caller"})
                continue

            mode = str(spec.get("mode") or "")
            env_vars = list(spec.get("auth_env_vars") or [])
            is_direct_api = mode == "DIRECT_API" or (bool(spec.get("http_quote_endpoint")) and mode != "LOCAL_EDGE")
            has_live_creds = is_direct_api and all(bool(creds.get(k)) for k in env_vars)
            cb_open = self.circuit_breaker.is_open(pid)
            live_capable = has_live_creds and (req.get("offline") is not True) and (not cb_open)
            rate_limited = bool(cache is not None and cache.is_rate_limited(pid))
            if rate_limited:
                rate_limited_providers.append(pid)

            q: dict[str, Any] | None = None
            stale_fallback: dict[str, Any] | None = None
            served_from_cache = False

            if cache is not None and not effective_bypass and not cb_open:
                peeked = cache.get(pid, process, cache_spec, allow_stale=True, record_metric=False)
                if peeked is not None:
                    cached_src = str(peeked.get("quote_source") or "")
                    if is_direct_api and not has_live_creds and cached_src == "live_api":
                        peeked = None
                    elif live_capable and not rate_limited and cached_src == "formula_estimate_pre_api":
                        peeked = None

                if peeked is not None:
                    is_stale = bool((peeked.get("cache") or {}).get("stale"))
                    if not is_stale:
                        q = cache.get(pid, process, cache_spec, allow_stale=False, record_metric=True) or peeked
                        if rate_limited:
                            q["cache"]["rate_limited"] = True
                            q["highlights"] = [*list(q.get("highlights") or []), "Provider rate-limited; served fresh cached quote"]
                        cache_hits += 1
                        served_from_cache = True
                    elif rate_limited or req.get("offline") is True:
                        q = cache.get(pid, process, cache_spec, allow_stale=True, record_metric=True) or peeked
                        if rate_limited:
                            q["cache"]["rate_limited"] = True
                            q["highlights"] = [*list(q.get("highlights") or []), "Provider rate-limited; served stale SWR cached quote"]
                        else:
                            q["highlights"] = [*list(q.get("highlights") or []), "Offline mode; served stale SWR cached quote"]
                        cache_stale_hits += 1
                        served_from_cache = True
                    else:
                        stale_fallback = peeked

            if not served_from_cache:
                call_req = dict(req)
                if cb_open or rate_limited:
                    call_req["offline"] = True
                rate_limit_triggered = False

                def _tracked_http(url: str, _pid: str = pid, **kwargs: Any) -> dict[str, Any]:
                    nonlocal rate_limit_triggered
                    try:
                        return self.http_client(url, **kwargs)
                    except Exception as exc:
                        retry_s = extract_retry_after_seconds(exc)
                        if retry_s is not None and cache is not None:
                            cache.record_rate_limit(_pid, retry_s, reason=f"http_429:{type(exc).__name__}")
                            rate_limit_triggered = True
                        close_fn = getattr(exc, "close", None)
                        if callable(close_fn):
                            try:
                                close_fn()
                            except Exception:  # noqa: BLE001
                                pass
                        raise

                try:
                    q = quote_provider(
                        pid,
                        call_req,
                        destination_country=dest,
                        runtime_dir=self.runtime_dir,
                        creds=creds,
                        http_client=_tracked_http,
                        plugins=active_plugins,
                    )
                    had_live_fallback = any("fallback:" in str(h).lower() for h in (q.get("highlights") or []))
                    if rate_limit_triggered and pid not in rate_limited_providers:
                        rate_limited_providers.append(pid)

                    if stale_fallback is not None and (had_live_fallback or rate_limit_triggered):
                        self.circuit_breaker.record_failure(pid, "live_api_revalidation_fallback")
                        q = cache.get(pid, process, cache_spec, allow_stale=True, record_metric=True) if cache is not None else stale_fallback
                        q = q or stale_fallback
                        if rate_limit_triggered:
                            q["cache"]["rate_limited"] = True
                        q["highlights"] = [*list(q.get("highlights") or []), "Upstream revalidation failed; served stale SWR cached quote"]
                        cache_stale_hits += 1
                    else:
                        if cb_open:
                            highlights = list(q.get("highlights") or [])
                            highlights.append("Circuit breaker open: skipped live network probe")
                            q["highlights"] = highlights
                        elif rate_limited:
                            highlights = list(q.get("highlights") or [])
                            highlights.append("Rate-limit backoff active: skipped live network call")
                            q["highlights"] = highlights
                        elif q.get("quote_source") == "live_api":
                            self.circuit_breaker.record_success(pid)
                        elif had_live_fallback:
                            self.circuit_breaker.record_failure(pid, "live_api_fallback")

                        if cache is not None:
                            cache_misses += 1
                            if not effective_bypass and not cb_open and stale_fallback is None:
                                cache.get(pid, process, cache_spec, allow_stale=False, record_metric=True)
                            if not cb_open and not rate_limited and not had_live_fallback and not rate_limit_triggered:
                                meta = cache.put(pid, process, cache_spec, q, domain=spec["domain"])
                                q["cache"] = {
                                    "hit": False,
                                    "stale": False,
                                    "cached_at": meta["cached_at"],
                                    "age_s": 0.0,
                                    "ttl_s": meta["ttl_s"],
                                    "swr_s": meta["swr_s"],
                                    "cache_key": meta["cache_key"],
                                    **({"bypassed": True} if effective_bypass else {}),
                                    **({"revalidated": True} if stale_fallback is not None else {}),
                                }
                except Exception as exc:  # noqa: BLE001
                    self.circuit_breaker.record_failure(pid, f"{type(exc).__name__}: {exc}")
                    if stale_fallback is not None and cache is not None:
                        q = cache.get(pid, process, cache_spec, allow_stale=True, record_metric=True) or stale_fallback
                        q["highlights"] = [*list(q.get("highlights") or []), "Upstream error; served stale SWR cached quote"]
                        cache_stale_hits += 1
                    else:
                        skipped.append({"provider_id": pid, "display_name": spec["display_name"], "reason": f"adapter_error: {type(exc).__name__}"})
                        continue

            if q is not None and q.get("eligible") and q.get("dfm_passed"):
                eligible.append(q)
            elif q is not None:
                skipped.append(
                    {
                        "provider_id": pid,
                        "display_name": spec["display_name"],
                        "reason": "dfm_or_envelope_rejected",
                        "dfm_issues": q.get("dfm_issues") or [],
                    }
                )

        ranked = _score_candidates(eligible, strategy=strat, destination_country=dest)
        selected = ranked[0] if ranked else None
        return {
            "ok": selected is not None,
            "schema": "rwrp.route_decision.v1",
            "router": "realworld-router",
            "version": ROUTER_VERSION,
            "strategy": strat,
            "process": process,
            "destination_country": dest,
            "selected": selected,
            "ranked_candidates": ranked,
            "skipped_candidates": skipped,
            "compliance": compliance,
            "cache_summary": {
                "enabled": effective_use_cache,
                "bypassed": effective_bypass,
                "hits": cache_hits,
                "stale_hits": cache_stale_hits,
                "misses": cache_misses,
                "rate_limited_providers": rate_limited_providers,
            },
        }

    def plan_assembly(
        self,
        assembly_spec: dict[str, Any],
        *,
        strategy: str = "balanced",
        allow_providers: list[str] | None = None,
        exclude_providers: list[str] | None = None,
        use_cache: bool = True,
        bypass_cache: bool = False,
    ) -> dict[str, Any]:
        """Route a multi-part heterogeneous hardware assembly with CN consolidation & critical-path timing."""
        if not isinstance(assembly_spec, dict):
            raise ValueError("assembly_spec must be a JSON object")
        strat = str(strategy or assembly_spec.get("strategy") or "balanced").strip().lower()
        if strat not in ROUTING_STRATEGIES:
            raise ValueError(f"strategy must be one of {ROUTING_STRATEGIES}")

        raw_parts = assembly_spec.get("parts")
        if not isinstance(raw_parts, list) or not raw_parts:
            raise ValueError("assembly_spec.parts must be a non-empty list")

        assembly_id = str(assembly_spec.get("assembly_id") or "custom_assembly").strip()
        title = str(assembly_spec.get("title") or f"Assembly {assembly_id}").strip()
        dest = str(assembly_spec.get("destination_country") or "US").strip().upper()
        consolidate_cn = bool(assembly_spec.get("consolidate_cn", True))
        assembly_voltage = assembly_spec.get("voltage_v", 0.0)
        assembly_cert = assembly_spec.get("licensed_electrician_cert", False)

        # Fail-closed safety & compliance gate across assembly root AND every part
        all_violations: list[dict[str, str]] = []
        all_warnings: list[str] = []
        root_compliance = fab.validate_safety_and_compliance(
            title=title,
            instructions=str(assembly_spec.get("notes") or assembly_spec.get("instructions") or ""),
            category=str(assembly_spec.get("category") or "general_hardware"),
            voltage_v=assembly_voltage,
            licensed_electrician_cert=assembly_cert,
        )
        all_violations.extend(root_compliance.get("violations") or [])
        all_warnings.extend(root_compliance.get("warnings") or [])

        for idx, part in enumerate(raw_parts):
            if not isinstance(part, dict):
                raise ValueError(f"assembly_spec.parts[{idx}] must be a JSON object")
            part_id = str(part.get("part_id") or f"part_{idx + 1}")
            part_items = (
                part.get("parts")
                if isinstance(part.get("parts"), list)
                else (part.get("bom") if isinstance(part.get("bom"), list) else part.get("sub_orders"))
            )
            p_comp = fab.validate_safety_and_compliance(
                title=str(part.get("title") or part.get("name") or part_id),
                instructions=str(part.get("notes") or part.get("instructions") or ""),
                category=str(part.get("category") or assembly_spec.get("category") or "general_hardware"),
                voltage_v=part.get("voltage_v", assembly_voltage),
                licensed_electrician_cert=part.get("licensed_electrician_cert", assembly_cert),
                items=part_items if isinstance(part_items, list) else None,
            )
            for v in p_comp.get("violations") or []:
                all_violations.append({"code": str(v.get("code") or "POLICY_VIOLATION"), "message": f"[{part_id}] {v.get('message') or ''}".strip()})
            all_warnings.extend(p_comp.get("warnings") or [])

        merged_compliance = {
            "allowed": len(all_violations) == 0,
            "violations": all_violations,
            "warnings": all_warnings,
            "hazmat_flags": root_compliance.get("hazmat_flags", {"has_battery": False, "has_magnet": False, "has_rf": False}),
            "recommended_shipping_channel": root_compliance.get("recommended_shipping_channel", "general_air"),
        }
        if not merged_compliance["allowed"]:
            return {
                "ok": False,
                "code": "SAFETY_POLICY_BLOCKED",
                "schema": "rwrp.assembly_plan.v1",
                "router": "realworld-router",
                "version": ROUTER_VERSION,
                "assembly_id": assembly_id,
                "title": title,
                "strategy": strat,
                "destination_country": dest,
                "consolidate_cn": consolidate_cn,
                "consolidate_cn_requested": consolidate_cn,
                "part_count": len(raw_parts),
                "routed_count": 0,
                "unroutable_parts": [],
                "parts": [],
                "direct_total_usd": "0.00",
                "consolidated_total_usd": "0.00",
                "recommended_total_usd": "0.00",
                "consolidation_savings_usd": "0.00",
                "critical_path_lead_days": 0,
                "critical_path_part_id": None,
                "direct_critical_path_days": 0,
                "consolidated_critical_path_days": 0,
                "lead_time_breakdown": {
                    "max_cn_build_days": 0,
                    "consolidation_hub_days": 0,
                    "consolidation_intl_days": 0,
                    "consolidation_transit_days": 0,
                    "non_cn_max_branch_days": 0,
                    "dispatch_days": 0,
                    "critical_path_lead_days": 0,
                },
                "consolidation": {
                    "recommended": False,
                    "eligible": False,
                    "applied": False,
                    "reason": "safety_policy_blocked",
                    "hub_provider_id": "cn_consolidation_hub",
                    "hub_provider": "cn_consolidation_hub",
                    "eligible_cn_part_ids": [],
                    "cn_part_ids": [],
                    "cn_part_count": 0,
                    "direct_cn_shipping_usd": "0.00",
                    "consolidated_cn_shipping_usd": "0.00",
                    "consolidation_savings_usd": "0.00",
                    "extra_transit_days": 0,
                    "parcel_splits": [],
                },
                "quote_sources_summary": {"local_edge": 0, "live_api": 0, "formula_estimate_pre_api": 0},
                "compliance": merged_compliance,
            }

        part_results: list[dict[str, Any]] = []
        unroutable_parts: list[str] = []
        routed_parts: list[tuple[dict[str, Any], dict[str, Any]]] = []
        quote_sources_summary = {"local_edge": 0, "live_api": 0, "formula_estimate_pre_api": 0}

        for idx, part in enumerate(raw_parts):
            part_id = str(part.get("part_id") or f"part_{idx + 1}").strip()
            part_name = str(part.get("name") or part.get("title") or part_id).strip()
            optional = bool(part.get("optional", False))

            part_req = dict(part)
            part_req.setdefault("destination_country", dest)
            part_req.setdefault("voltage_v", assembly_voltage)
            part_req.setdefault("licensed_electrician_cert", assembly_cert)
            if assembly_spec.get("offline") is True:
                part_req["offline"] = True

            decision = self.route_job(
                part_req,
                strategy=strat,
                allow_providers=allow_providers or part.get("allow_providers"),
                exclude_providers=exclude_providers or part.get("exclude_providers"),
                use_cache=use_cache,
                bypass_cache=bypass_cache,
            )
            selected = decision.get("selected")
            entry = {
                "part_id": part_id,
                "name": part_name,
                "process": str(part_req.get("process") or "").strip().lower(),
                "quantity": int(part_req.get("quantity") or 1),
                "optional": optional,
                "ok": bool(decision.get("ok") and selected is not None),
                "selected": selected,
                "ranked_candidates": decision.get("ranked_candidates") or [],
                "skipped_candidates": decision.get("skipped_candidates") or [],
            }
            part_results.append(entry)
            if selected is not None:
                routed_parts.append((part, entry))
                qs = str(selected.get("quote_source") or "formula_estimate_pre_api")
                quote_sources_summary[qs] = quote_sources_summary.get(qs, 0) + 1
            elif not optional:
                unroutable_parts.append(part_id)

        direct_total = sum((_money(ent["selected"]["estimated_landed_usd"]) for _raw, ent in routed_parts), Decimal("0.00"))
        dispatch_entries = [ent for _raw, ent in routed_parts if ent["process"] == "human_assembly"]
        fab_pairs = [(raw, ent) for raw, ent in routed_parts if ent["process"] != "human_assembly"]

        dispatch_days = sum(int(ent["selected"]["total_lead_days"]) for ent in dispatch_entries)
        direct_fab_days = max((int(ent["selected"]["total_lead_days"]) for _raw, ent in fab_pairs), default=0)
        direct_critical_path_days = direct_fab_days + dispatch_days
        direct_bottleneck_part_id: str | None = None
        if fab_pairs:
            direct_bottleneck_part_id = max(fab_pairs, key=lambda pair: int(pair[1]["selected"]["total_lead_days"]))[1]["part_id"]
        elif dispatch_entries:
            direct_bottleneck_part_id = dispatch_entries[0]["part_id"]

        cn_winning_pairs = [(raw, ent) for raw, ent in fab_pairs if ent["selected"]["region"] == "CN"]
        cn_candidate_ids = [
            ent["part_id"]
            for _raw, ent in fab_pairs
            if any(c.get("region") == "CN" for c in (ent.get("ranked_candidates") or []))
        ]

        consolidation_info: dict[str, Any]
        consolidated_total = direct_total
        recommended_total = direct_total
        consolidation_savings = Decimal("0.00")
        consolidated_critical_path_days = direct_critical_path_days
        critical_path_lead_days = direct_critical_path_days
        critical_path_part_id: str | None = direct_bottleneck_part_id
        max_cn_build_days = 0
        non_cn_max_branch_days = direct_fab_days
        hub_days_used = 0
        intl_days_used = 0

        if dest != "CN" and len(cn_winning_pairs) >= 2:
            cn_part_ids = [ent["part_id"] for _raw, ent in cn_winning_pairs]
            cn_part_id_set = set(cn_part_ids)
            direct_cn_shipping = sum((_money(ent["selected"]["shipping_usd"]) for _raw, ent in cn_winning_pairs), Decimal("0.00"))

            sub_orders: list[dict[str, Any]] = []
            for raw, ent in cn_winning_pairs:
                has_bat, has_mag, has_rf = _extract_part_hazmat(raw)
                sub_orders.append(
                    {
                        "name": ent["name"],
                        "supplier": ent["selected"]["provider_id"],
                        "mass_g": float(raw.get("mass_g") or max(40.0, ent["quantity"] * 30.0)),
                        "has_battery": has_bat,
                        "has_magnet": has_mag,
                        "has_rf": has_rf,
                        **({"hs_code": str(raw["hs_code"]).strip()} if raw.get("hs_code") else {}),
                    }
                )

            hub_plan = fab.plan_consolidation_hub(
                {"destination_country": dest, "hub_provider": "cn_consolidation_hub", "sub_orders": sub_orders},
                runtime_dir=self.runtime_dir,
                emit_hub_qc_wo=False,
            )
            consolidated_cn_shipping = _money(hub_plan["cost_summary_usd"]["total_consolidated"])
            consolidated_total = _money(direct_total - direct_cn_shipping + consolidated_cn_shipping)
            potential_savings = max(Decimal("0.00"), direct_total - consolidated_total)

            cn_bottleneck_pair = max(cn_winning_pairs, key=lambda pair: int(pair[1]["selected"]["build_days"]))
            max_cn_build_days = int(cn_bottleneck_pair[1]["selected"]["build_days"])
            cn_consolidated_branch_days = max_cn_build_days + CONSOLIDATION_HUB_DAYS + CONSOLIDATION_INTL_DAYS
            non_cn_pairs = [(raw, ent) for raw, ent in fab_pairs if ent["part_id"] not in cn_part_id_set]
            non_cn_max_branch_days = max((int(ent["selected"]["total_lead_days"]) for _raw, ent in non_cn_pairs), default=0)
            consolidated_critical_path_days = max(cn_consolidated_branch_days, non_cn_max_branch_days) + dispatch_days
            consolidated_bottleneck_part_id = (
                cn_bottleneck_pair[1]["part_id"]
                if cn_consolidated_branch_days >= non_cn_max_branch_days
                else max(non_cn_pairs, key=lambda pair: int(pair[1]["selected"]["total_lead_days"]))[1]["part_id"]
            )

            if not consolidate_cn:
                applied = False
                reason = "disabled_by_caller"
            elif potential_savings <= Decimal("0.00"):
                applied = False
                reason = "no_cost_savings"
            elif strat == "fastest" and consolidated_critical_path_days > direct_critical_path_days:
                applied = False
                reason = "skipped_for_fastest_strategy"
            else:
                applied = True
                reason = "cn_consolidation_saves_shipping"

            if applied:
                recommended_total = consolidated_total
                consolidation_savings = potential_savings
                critical_path_lead_days = consolidated_critical_path_days
                critical_path_part_id = consolidated_bottleneck_part_id
                hub_days_used = CONSOLIDATION_HUB_DAYS
                intl_days_used = CONSOLIDATION_INTL_DAYS

            extra_transit_days = max(0, consolidated_critical_path_days - direct_critical_path_days) if applied else 0
            consolidation_info = {
                "recommended": applied,
                "eligible": True,
                "applied": applied,
                "reason": reason,
                "hub_provider_id": "cn_consolidation_hub",
                "hub_provider": "cn_consolidation_hub",
                "eligible_cn_part_ids": cn_part_ids,
                "cn_part_ids": cn_part_ids,
                "cn_part_count": len(cn_part_ids),
                "cn_candidate_part_count": len(cn_candidate_ids),
                "direct_cn_shipping_usd": _fmt(direct_cn_shipping),
                "consolidated_cn_shipping_usd": _fmt(consolidated_cn_shipping),
                "potential_savings_usd": _fmt(potential_savings),
                "consolidation_savings_usd": _fmt(consolidation_savings),
                "extra_transit_days": extra_transit_days,
                "parcel_splits": hub_plan["parcel_splits"],
                "cost_summary_usd": hub_plan["cost_summary_usd"],
            }
        else:
            cn_ids = [ent["part_id"] for _raw, ent in cn_winning_pairs]
            consolidation_info = {
                "recommended": False,
                "eligible": False,
                "applied": False,
                "reason": "destination_is_cn" if dest == "CN" else "fewer_than_two_cn_parts",
                "hub_provider_id": "cn_consolidation_hub",
                "hub_provider": "cn_consolidation_hub",
                "eligible_cn_part_ids": cn_ids,
                "cn_part_ids": cn_ids,
                "cn_part_count": len(cn_winning_pairs),
                "cn_candidate_part_count": len(cn_candidate_ids),
                "direct_cn_shipping_usd": "0.00",
                "consolidated_cn_shipping_usd": "0.00",
                "potential_savings_usd": "0.00",
                "consolidation_savings_usd": "0.00",
                "extra_transit_days": 0,
                "parcel_splits": [],
            }

        overall_ok = len(unroutable_parts) == 0 and len(routed_parts) > 0
        return {
            "ok": overall_ok,
            **({"code": "PART_UNROUTABLE"} if not overall_ok else {}),
            "schema": "rwrp.assembly_plan.v1",
            "router": "realworld-router",
            "version": ROUTER_VERSION,
            "assembly_id": assembly_id,
            "title": title,
            "strategy": strat,
            "destination_country": dest,
            "consolidate_cn": consolidate_cn,
            "consolidate_cn_requested": consolidate_cn,
            "part_count": len(raw_parts),
            "routed_count": len(routed_parts),
            "unroutable_parts": unroutable_parts,
            "parts": part_results,
            "direct_total_usd": _fmt(direct_total),
            "consolidated_total_usd": _fmt(consolidated_total),
            "recommended_total_usd": _fmt(recommended_total),
            "consolidation_savings_usd": _fmt(consolidation_savings),
            "critical_path_lead_days": critical_path_lead_days,
            "critical_path_part_id": critical_path_part_id,
            "direct_critical_path_days": direct_critical_path_days,
            "consolidated_critical_path_days": consolidated_critical_path_days,
            "lead_time_breakdown": {
                "max_cn_build_days": max_cn_build_days,
                "consolidation_hub_days": hub_days_used,
                "consolidation_intl_days": intl_days_used,
                "consolidation_transit_days": hub_days_used + intl_days_used,
                "non_cn_max_branch_days": non_cn_max_branch_days,
                "dispatch_days": dispatch_days,
                "critical_path_lead_days": critical_path_lead_days,
            },
            "consolidation": consolidation_info,
            "quote_sources_summary": quote_sources_summary,
            "compliance": merged_compliance,
        }


def route_hardware_job(
    req: dict[str, Any],
    *,
    strategy: str = "balanced",
    runtime_dir: pathlib.Path | None = None,
    plugins_dir: pathlib.Path | str | None = None,
    http_client: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    router = RealWorldRouter(runtime_dir=runtime_dir, plugins_dir=plugins_dir, http_client=http_client)
    return router.route_job(req, strategy=strategy)


def plan_assembly(
    assembly_spec: dict[str, Any],
    strategy: str = "balanced",
    *,
    runtime_dir: pathlib.Path | None = None,
    router_env_path: pathlib.Path | None = None,
    fab_env_path: pathlib.Path | None = None,
    plugins_dir: pathlib.Path | str | None = None,
    http_client: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Top-level multi-part assembly routing orchestrator (`RWRP v1`)."""
    router = RealWorldRouter(
        runtime_dir=runtime_dir,
        router_env_path=router_env_path,
        fab_env_path=fab_env_path,
        plugins_dir=plugins_dir,
        http_client=http_client,
    )
    return router.plan_assembly(assembly_spec, strategy=strategy)


def probe_providers(
    include_network: bool = False,
    *,
    timeout_s: float = 3.0,
    runtime_dir: pathlib.Path | None = None,
    router_env_path: pathlib.Path | None = None,
    fab_env_path: pathlib.Path | None = None,
    plugins_dir: pathlib.Path | str | None = None,
    http_client: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Top-level zero-spend provider readiness and circuit-breaker probe."""
    router = RealWorldRouter(
        runtime_dir=runtime_dir,
        router_env_path=router_env_path,
        fab_env_path=fab_env_path,
        plugins_dir=plugins_dir,
        http_client=http_client,
    )
    return router.probe_providers(include_network=include_network, timeout_s=timeout_s)


def resolve_assembly_preset(preset_name: str) -> dict[str, Any]:
    key = str(preset_name or "").strip().lower()
    preset = ASSEMBLY_PRESETS.get(key)
    if preset is None:
        raise ValueError(f"Unknown assembly preset {preset_name!r}; available: {sorted(ASSEMBLY_PRESETS.keys())}")
    return copy.deepcopy(preset)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RealWorld Router CLI (RWRP v1 — OpenRouter for physical hardware).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("providers", help="List all built-in and registered plugin hardware providers")
    p_list.add_argument("--domain", default=None)
    p_list.add_argument("--process", default=None)

    p_health = sub.add_parser("health", help="Probe live provider health endpoint")
    p_health.add_argument("provider_id")

    p_probe = sub.add_parser("probe", help="Zero-spend readiness and circuit-breaker probe across all providers")
    p_probe.add_argument("--network", action="store_true", help="Also probe read-only public health endpoints (3s timeout)")
    p_probe.add_argument("--timeout", type=float, default=3.0, help="Per-probe network timeout in seconds (0.5..5.0)")

    p_route = sub.add_parser("route", help="Route a single hardware job JSON across providers")
    p_route.add_argument("--strategy", default="balanced", choices=ROUTING_STRATEGIES)
    p_route.add_argument("--json", dest="raw_json", required=True, help="Job JSON payload")
    p_route.add_argument("--no-cache", action="store_true", help="Disable SQLite quote cache for this call")
    p_route.add_argument("--bypass-cache", action="store_true", help="Bypass cached quote and force fresh lookup")
    p_route.add_argument("--cache-db", type=pathlib.Path, default=None, help="Override quote cache SQLite DB path")

    p_asm = sub.add_parser("plan-assembly", help="Route a multi-part hardware assembly with CN consolidation & critical path")
    p_asm.add_argument("--preset", default=None, choices=sorted(ASSEMBLY_PRESETS.keys()), help="Built-in assembly preset (e.g. node0_full_kit)")
    p_asm.add_argument("--spec", default=None, help="Custom assembly JSON payload")
    p_asm.add_argument("--strategy", default="balanced", choices=ROUTING_STRATEGIES)
    p_asm.add_argument("--destination", default=None, help="Override 2-letter destination country (e.g. US, DE, CN)")
    p_asm.add_argument("--no-consolidate", action="store_true", help="Disable China cross-factory consolidation")
    p_asm.add_argument("--no-cache", action="store_true", help="Disable SQLite quote cache for this call")
    p_asm.add_argument("--bypass-cache", action="store_true", help="Bypass cached quote and force fresh lookup")
    p_asm.add_argument("--cache-db", type=pathlib.Path, default=None, help="Override quote cache SQLite DB path")
    p_asm.add_argument(
        "--json",
        dest="json_arg",
        nargs="?",
        const="__OUTPUT_JSON__",
        default=None,
        help="Output JSON flag (or optional inline assembly JSON payload)",
    )

    p_cache = sub.add_parser("cache-stats", help="Inspect SQLite WAL quote cache statistics and active rate limits")
    p_cache.add_argument("--cache-db", type=pathlib.Path, default=None, help="Override quote cache SQLite DB path")
    p_cache.add_argument("--prune", action="store_true", help="Prune hard-expired cache entries before reporting")

    p_ocreate = sub.add_parser("order-create", help="Create a physical manufacturing or assembly order in QUOTED state")
    p_ocreate.add_argument("--order-db", type=pathlib.Path, default=None, help="Override order lifecycle SQLite DB path")
    p_ocreate.add_argument("--json", dest="raw_json", default=None, help="Order spec, RouteDecision, or AssemblyRoutePlan JSON")
    p_ocreate.add_argument("--preset", default=None, choices=sorted(ASSEMBLY_PRESETS.keys()), help="Route preset and create linked assembly + sub-orders")
    p_ocreate.add_argument("--strategy", default="balanced", choices=ROUTING_STRATEGIES)
    p_ocreate.add_argument("--order-id", default=None)
    p_ocreate.add_argument("--provider", default=None)
    p_ocreate.add_argument("--process", default=None)
    p_ocreate.add_argument("--amount", default=None, help="Estimated landed USD (e.g. 24.50)")
    p_ocreate.add_argument("--title", default=None)
    p_ocreate.add_argument("--quote-source", default=None)
    p_ocreate.add_argument("--destination", default="US")
    p_ocreate.add_argument("--assembly-order-id", default=None)
    p_ocreate.add_argument("--part-id", default=None)
    p_ocreate.add_argument("--consolidation-bundle-id", default=None)
    p_ocreate.add_argument("--actor", default="router")
    p_ocreate.add_argument("--note", default=None)

    p_oadv = sub.add_parser("order-advance", help="Advance an order through the RWRP v1 FSM with fail-closed spend gate & SHA-256 audit chain")
    p_oadv.add_argument("order_id")
    p_oadv.add_argument("to_state", choices=ORDER_STATES)
    p_oadv.add_argument("--order-db", type=pathlib.Path, default=None, help="Override order lifecycle SQLite DB path")
    p_oadv.add_argument("--actor", default="operator")
    p_oadv.add_argument("--note", default=None)
    p_oadv.add_argument("--spend-token", default=None, help="Human spend approval token (required for APPROVED/PLACED; hashed only)")
    p_oadv.add_argument("--approved-by", default=None, help="Approver identity (required for APPROVED/PLACED)")
    p_oadv.add_argument("--max-spend", default=None, help="Maximum approved spend USD (must be >= estimated_landed_usd)")
    p_oadv.add_argument("--tracking-number", default=None)
    p_oadv.add_argument("--carrier", default=None)
    p_oadv.add_argument("--evidence-sha256", default=None)
    p_oadv.add_argument("--consolidation-bundle-id", default=None)

    p_olist = sub.add_parser("order-list", help="List tracked physical manufacturing orders")
    p_olist.add_argument("--order-db", type=pathlib.Path, default=None, help="Override order lifecycle SQLite DB path")
    p_olist.add_argument("--state", default=None, choices=ORDER_STATES)
    p_olist.add_argument("--provider", default=None)
    p_olist.add_argument("--assembly-order-id", default=None)
    p_olist.add_argument("--consolidation-bundle-id", default=None)
    p_olist.add_argument("--kind", default=None, choices=("single", "assembly", "sub_order"))
    p_olist.add_argument("--limit", type=int, default=100)

    p_oget = sub.add_parser("order-get", help="Inspect an order, child sub-orders, and verify its SHA-256 transition audit chain")
    p_oget.add_argument("order_id")
    p_oget.add_argument("--order-db", type=pathlib.Path, default=None, help="Override order lifecycle SQLite DB path")
    p_oget.add_argument("--no-events", action="store_true")
    p_oget.add_argument("--no-verify", action="store_true")

    args = ap.parse_args(argv)
    cache_db = getattr(args, "cache_db", None)
    order_db = getattr(args, "order_db", None)
    router = RealWorldRouter(cache_db_path=cache_db, order_db_path=order_db)

    if args.cmd == "providers":
        print(json.dumps(router.list_providers(domain=args.domain, process=args.process), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "health":
        print(json.dumps(router.check_provider_health(args.provider_id), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "probe":
        print(json.dumps(router.probe_providers(include_network=args.network, timeout_s=args.timeout), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "route":
        req = json.loads(args.raw_json)
        print(
            json.dumps(
                router.route_job(
                    req,
                    strategy=args.strategy,
                    use_cache=not args.no_cache,
                    bypass_cache=args.bypass_cache,
                ),
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0
    if args.cmd == "plan-assembly":
        if args.spec:
            spec = json.loads(args.spec)
        elif args.json_arg and args.json_arg != "__OUTPUT_JSON__":
            spec = json.loads(args.json_arg)
        elif args.preset:
            spec = resolve_assembly_preset(args.preset)
        else:
            ap.error("plan-assembly requires --preset <name> or --spec <json>")
        if args.destination:
            spec["destination_country"] = args.destination.strip().upper()
        if args.no_consolidate:
            spec["consolidate_cn"] = False
        result = router.plan_assembly(
            spec,
            strategy=args.strategy,
            use_cache=not args.no_cache,
            bypass_cache=args.bypass_cache,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "cache-stats":
        print(json.dumps(router.get_cache_stats(prune=args.prune), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "order-create":
        try:
            if args.preset:
                asm_plan = router.plan_assembly(resolve_assembly_preset(args.preset), strategy=args.strategy)
                out = router.create_assembly_order(
                    asm_plan,
                    order_id=args.order_id,
                    actor=args.actor,
                    note=args.note,
                    consolidation_bundle_id=args.consolidation_bundle_id,
                )
            elif args.raw_json:
                payload = json.loads(args.raw_json)
                if not isinstance(payload, dict):
                    raise OrderLifecycleError("--json payload must be a JSON object")
                if payload.get("schema") == "rwrp.assembly_plan.v1" or isinstance(payload.get("assembly_plan"), dict):
                    plan_obj = payload.get("assembly_plan") if isinstance(payload.get("assembly_plan"), dict) else payload
                    out = router.create_assembly_order(
                        plan_obj,
                        order_id=args.order_id or payload.get("order_id"),
                        actor=args.actor or payload.get("actor", "router"),
                        note=args.note or payload.get("note"),
                        consolidation_bundle_id=args.consolidation_bundle_id or payload.get("consolidation_bundle_id"),
                    )
                elif payload.get("schema") == "rwrp.route_decision.v1" or isinstance(payload.get("selected"), dict):
                    out = router.create_order(
                        route_decision=payload,
                        order_id=args.order_id,
                        title=args.title,
                        assembly_order_id=args.assembly_order_id,
                        part_id=args.part_id,
                        consolidation_bundle_id=args.consolidation_bundle_id,
                        actor=args.actor,
                        note=args.note,
                    )
                else:
                    out = router.create_order(
                        provider_id=args.provider or payload.get("provider_id"),
                        process=args.process or payload.get("process"),
                        estimated_landed_usd=args.amount if args.amount is not None else payload.get("estimated_landed_usd"),
                        title=args.title or payload.get("title"),
                        region=payload.get("region", "GLOBAL"),
                        quote_source=args.quote_source or payload.get("quote_source"),
                        destination_country=payload.get("destination_country", args.destination),
                        order_id=args.order_id or payload.get("order_id"),
                        order_kind=payload.get("order_kind", "single"),
                        assembly_order_id=args.assembly_order_id or payload.get("assembly_order_id"),
                        part_id=args.part_id or payload.get("part_id"),
                        consolidation_bundle_id=args.consolidation_bundle_id or payload.get("consolidation_bundle_id"),
                        consolidation_hub_provider=payload.get("consolidation_hub_provider"),
                        route_decision=payload.get("route_decision"),
                        quote=payload.get("quote"),
                        actor=args.actor or payload.get("actor", "router"),
                        note=args.note or payload.get("note"),
                    )
            else:
                out = router.create_order(
                    provider_id=args.provider,
                    process=args.process,
                    estimated_landed_usd=args.amount,
                    title=args.title,
                    quote_source=args.quote_source,
                    destination_country=args.destination,
                    order_id=args.order_id,
                    assembly_order_id=args.assembly_order_id,
                    part_id=args.part_id,
                    consolidation_bundle_id=args.consolidation_bundle_id,
                    actor=args.actor,
                    note=args.note,
                )
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0
        except OrderLifecycleError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
            return 1
    if args.cmd == "order-advance":
        try:
            out = router.advance_order(
                args.order_id,
                args.to_state,
                actor=args.actor,
                note=args.note,
                spend_approval_token=args.spend_token,
                approved_by=args.approved_by,
                max_spend_usd=args.max_spend,
                tracking_number=args.tracking_number,
                carrier=args.carrier,
                evidence_sha256=args.evidence_sha256,
                consolidation_bundle_id=args.consolidation_bundle_id,
            )
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0
        except OrderLifecycleError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
            return 1
    if args.cmd == "order-list":
        try:
            out = router.list_orders(
                state=args.state,
                provider_id=args.provider,
                assembly_order_id=args.assembly_order_id,
                consolidation_bundle_id=args.consolidation_bundle_id,
                order_kind=args.kind,
                limit=args.limit,
            )
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0
        except OrderLifecycleError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
            return 1
    if args.cmd == "order-get":
        try:
            out = router.get_order(
                args.order_id,
                include_events=not args.no_events,
                verify_chain=not args.no_verify,
            )
            print(json.dumps(out, indent=2, ensure_ascii=False))
            return 0
        except OrderLifecycleError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
            return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
