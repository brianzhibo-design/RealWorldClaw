#!/usr/bin/env python3
"""RealWorld Router — OpenRouter-style Multi-Provider Physical Hardware Routing Engine.

Accepts a single hardware fabrication / parts / logistics request and routes across all matching
global & local providers using explicit Pareto strategies (`cheapest`, `fastest`, `local_first`,
`balanced`) with fail-closed safety gating and transparent live-API vs formula-estimate provenance.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
from typing import Any, Callable

HERE = pathlib.Path(__file__).resolve().parent
FAB_API_DIR = HERE.parent / "fab-api"
for _p in (HERE, FAB_API_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import rwc_fab as fab  # noqa: E402
from credentials import get_credentials_status, load_router_credentials  # noqa: E402
from providers import PROVIDER_SPECS, default_http_json, get_provider_catalog, quote_provider  # noqa: E402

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


class RealWorldRouter:
    """Unified multi-provider physical execution router."""

    def __init__(
        self,
        *,
        runtime_dir: pathlib.Path | None = None,
        router_env_path: pathlib.Path | None = None,
        fab_env_path: pathlib.Path | None = None,
        http_client: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.runtime_dir = runtime_dir
        self.router_env_path = router_env_path
        self.fab_env_path = fab_env_path
        self.http_client = http_client or default_http_json

    def list_providers(self, *, domain: str | None = None, process: str | None = None) -> dict[str, Any]:
        creds = load_router_credentials(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path)
        catalog = get_provider_catalog(creds)
        if domain:
            d = domain.strip().lower()
            catalog = [p for p in catalog if p["domain"] == d]
        if process:
            pr = process.strip().lower()
            catalog = [p for p in catalog if pr in p["processes"]]
        return {
            "ok": True,
            "router": "realworld-router",
            "version": "0.1.0",
            "count": len(catalog),
            "providers": catalog,
            "credentials": get_credentials_status(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path),
        }

    def check_provider_health(self, provider_id: str) -> dict[str, Any]:
        pid = str(provider_id or "").strip().lower()
        spec = PROVIDER_SPECS.get(pid)
        if spec is None:
            raise ValueError(f"Unknown provider: {pid!r}")
        health_url = spec.get("health_url")
        if not health_url:
            creds = load_router_credentials(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path)
            env_vars = spec["auth_env_vars"]
            configured = (spec["mode"] == "LOCAL_EDGE") or (bool(env_vars) and all(bool(creds.get(k)) for k in env_vars))
            return {
                "ok": True,
                "provider_id": pid,
                "mode": spec["mode"],
                "health_probed": False,
                "credentials_configured": configured,
                "status": "ready" if configured or spec["mode"] == "ORDER_PACK" else "needs_api_key",
            }
        t0 = time.monotonic()
        try:
            resp = self.http_client(health_url, method="GET", timeout_s=5.0)
            ms = round((time.monotonic() - t0) * 1000.0, 1)
            return {
                "ok": True,
                "provider_id": pid,
                "health_probed": True,
                "latency_ms": ms,
                "upstream": resp,
                "status": "online",
            }
        except Exception as exc:  # noqa: BLE001
            ms = round((time.monotonic() - t0) * 1000.0, 1)
            return {
                "ok": False,
                "provider_id": pid,
                "health_probed": True,
                "latency_ms": ms,
                "error": f"{type(exc).__name__}: {exc}",
                "status": "unreachable",
            }

    def route_job(
        self,
        req: dict[str, Any],
        *,
        strategy: str = "balanced",
        allow_providers: list[str] | None = None,
        exclude_providers: list[str] | None = None,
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
                "router": "realworld-router",
                "strategy": strat,
                "process": process,
                "compliance": compliance,
                "selected": None,
                "ranked_candidates": [],
                "skipped_candidates": [],
            }

        allow_set = {str(p).strip().lower() for p in (allow_providers or req.get("allow_providers") or []) if str(p).strip()}
        excl_set = {str(p).strip().lower() for p in (exclude_providers or req.get("exclude_providers") or []) if str(p).strip()}
        creds = load_router_credentials(router_env_path=self.router_env_path, fab_env_path=self.fab_env_path)

        eligible: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []

        for pid, spec in PROVIDER_SPECS.items():
            if process not in spec["processes"]:
                continue
            if allow_set and pid not in allow_set:
                continue
            if pid in excl_set:
                skipped.append({"provider_id": pid, "reason": "excluded_by_caller"})
                continue
            try:
                q = quote_provider(
                    pid,
                    req,
                    destination_country=dest,
                    runtime_dir=self.runtime_dir,
                    creds=creds,
                    http_client=self.http_client,
                )
                if q.get("eligible") and q.get("dfm_passed"):
                    eligible.append(q)
                else:
                    skipped.append(
                        {
                            "provider_id": pid,
                            "display_name": spec["display_name"],
                            "reason": "dfm_or_envelope_rejected",
                            "dfm_issues": q.get("dfm_issues") or [],
                        }
                    )
            except Exception as exc:  # noqa: BLE001
                skipped.append({"provider_id": pid, "display_name": spec["display_name"], "reason": f"adapter_error: {type(exc).__name__}"})

        ranked = _score_candidates(eligible, strategy=strat, destination_country=dest)
        selected = ranked[0] if ranked else None
        return {
            "ok": selected is not None,
            "router": "realworld-router",
            "version": "0.1.0",
            "strategy": strat,
            "process": process,
            "destination_country": dest,
            "selected": selected,
            "ranked_candidates": ranked,
            "skipped_candidates": skipped,
            "compliance": compliance,
        }


def route_hardware_job(
    req: dict[str, Any],
    *,
    strategy: str = "balanced",
    runtime_dir: pathlib.Path | None = None,
    http_client: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    router = RealWorldRouter(runtime_dir=runtime_dir, http_client=http_client)
    return router.route_job(req, strategy=strategy)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RealWorld Router CLI (OpenRouter for physical hardware).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("providers", help="List all supported hardware service providers")
    p_list.add_argument("--domain", default=None)
    p_list.add_argument("--process", default=None)
    p_health = sub.add_parser("health", help="Probe live provider health endpoint")
    p_health.add_argument("provider_id")
    p_route = sub.add_parser("route", help="Route a hardware job JSON across providers")
    p_route.add_argument("--strategy", default="balanced", choices=ROUTING_STRATEGIES)
    p_route.add_argument("--json", dest="raw_json", required=True, help="Job JSON payload")
    args = ap.parse_args(argv)

    router = RealWorldRouter()
    if args.cmd == "providers":
        print(json.dumps(router.list_providers(domain=args.domain, process=args.process), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "health":
        print(json.dumps(router.check_provider_health(args.provider_id), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "route":
        req = json.loads(args.raw_json)
        print(json.dumps(router.route_job(req, strategy=args.strategy), indent=2, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
