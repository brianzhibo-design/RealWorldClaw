#!/usr/bin/env python3
"""Pure-stdlib JSON-RPC 2.0 stdio MCP server for RealWorld Router (RWRP v1).

Exposes 10 tools:
  - router_list_providers       : list all built-in + plugin providers, domains, capabilities & BYOK readiness
  - router_route_job            : single-job Pareto routing (`balanced` | `cheapest` | `fastest` | `local_first`)
  - router_check_health         : probe a single provider's health endpoint or readiness
  - router_credentials_status   : inspect boolean BYOK readiness per provider (zero secrets exposed)
  - rwc_router_plan_assembly    : multi-part assembly orchestrator (`preset: "node0_full_kit"` or custom `parts[]`)
  - rwc_router_probe_providers  : zero-spend readiness, BYOK key status, plugin count & circuit-breaker probe
  - rwc_router_cache_stats      : inspect persistent SQLite WAL quote cache stats, hit rates & rate-limit backoffs
  - rwc_router_order_create     : create a physical single-part or multi-part assembly order in `QUOTED` state
  - rwc_router_order_status     : inspect an order (+ SHA-256 audit chain verification & sub-orders) or list orders
  - rwc_router_order_advance    : advance an order through the FSM (fail-closed Human Spend Gate on APPROVED/PLACED)
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
from typing import Any, TextIO

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from credentials import get_credentials_status  # noqa: E402
from order_lifecycle import ORDER_STATES  # noqa: E402
from router import (  # noqa: E402
    ASSEMBLY_PRESETS,
    ROUTER_VERSION,
    ROUTING_STRATEGIES,
    SUPPORTED_PROCESSES,
    RealWorldRouter,
    resolve_assembly_preset,
)

MAX_LINE_BYTES = 131072

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "router_list_providers",
        "description": "List all RealWorld Router built-in and registered plugin hardware providers across PCB/PCBA, 3D printing/CNC/sheet metal, electronic parts, consolidation, and human dispatch.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {"type": "string", "enum": ["pcb_pcba", "mech_3dp_cnc", "parts_bom", "logistics_human"]},
                "process": {"type": "string", "enum": list(SUPPORTED_PROCESSES)},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "router_route_job",
        "description": "Route a single hardware job across all eligible providers using cheapest, fastest, local_first, or balanced Pareto scoring with fail-closed safety gating.",
        "inputSchema": {
            "type": "object",
            "required": ["process"],
            "properties": {
                "process": {"type": "string", "enum": list(SUPPORTED_PROCESSES)},
                "strategy": {"type": "string", "enum": list(ROUTING_STRATEGIES)},
                "destination_country": {"type": "string"},
                "quantity": {"type": "integer", "minimum": 1},
                "layers": {"type": "integer"},
                "width_mm": {"type": "number"},
                "height_mm": {"type": "number"},
                "dimensions_mm": {"type": "array", "items": {"type": "number"}},
                "material": {"type": "string"},
                "bom": {"type": "array", "items": {"type": "object"}},
                "parts": {"type": "array", "items": {"type": "object"}},
                "sub_orders": {"type": "array", "items": {"type": "object"}},
                "allow_providers": {"type": "array", "items": {"type": "string"}},
                "exclude_providers": {"type": "array", "items": {"type": "string"}},
                "offline": {"type": "boolean"},
                "use_cache": {"type": "boolean"},
                "bypass_cache": {"type": "boolean"},
            },
            "additionalProperties": True,
        },
    },
    {
        "name": "router_check_health",
        "description": "Check live API reachability or BYOK readiness for a specific RealWorld Router provider.",
        "inputSchema": {
            "type": "object",
            "required": ["provider_id"],
            "properties": {"provider_id": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "router_credentials_status",
        "description": "Return boolean BYOK credential readiness for all API-enabled hardware providers (never exposes keys).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "rwc_router_plan_assembly",
        "description": "Route a complete multi-part hardware body assembly (supports preset 'node0_full_kit' or custom parts[]) with CN cross-factory consolidation analysis and critical-path lead days.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {"type": "string", "enum": sorted(ASSEMBLY_PRESETS.keys())},
                "assembly_id": {"type": "string"},
                "title": {"type": "string"},
                "strategy": {"type": "string", "enum": list(ROUTING_STRATEGIES)},
                "destination_country": {"type": "string"},
                "consolidate_cn": {"type": "boolean"},
                "voltage_v": {"type": "number"},
                "licensed_electrician_cert": {"type": "boolean"},
                "parts": {"type": "array", "items": {"type": "object"}},
                "allow_providers": {"type": "array", "items": {"type": "string"}},
                "exclude_providers": {"type": "array", "items": {"type": "string"}},
                "offline": {"type": "boolean"},
                "use_cache": {"type": "boolean"},
                "bypass_cache": {"type": "boolean"},
            },
            "additionalProperties": True,
        },
    },
    {
        "name": "rwc_router_probe_providers",
        "description": "Zero-spend provider readiness, BYOK credential status, registered plugin count, and circuit-breaker health check across all providers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_network": {"type": "boolean"},
                "timeout_s": {"type": "number", "minimum": 0.5, "maximum": 5.0},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "rwc_router_cache_stats",
        "description": "Inspect RealWorld Router persistent SQLite WAL quote cache entries, hit/miss metrics, domain TTLs, and active per-provider rate-limit backoffs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prune": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "rwc_router_order_create",
        "description": "Create a persistent physical manufacturing order (`rwrp.order.v1`) in initial QUOTED state from explicit fields, a route_decision, an assembly_plan, or a preset (e.g. 'node0_full_kit').",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {"type": "string", "enum": sorted(ASSEMBLY_PRESETS.keys())},
                "strategy": {"type": "string", "enum": list(ROUTING_STRATEGIES)},
                "assembly_plan": {"type": "object"},
                "route_decision": {"type": "object"},
                "quote": {"type": "object"},
                "order_id": {"type": "string"},
                "order_kind": {"type": "string", "enum": ["single", "assembly", "sub_order"]},
                "provider_id": {"type": "string"},
                "process": {"type": "string"},
                "estimated_landed_usd": {"type": ["string", "number"]},
                "title": {"type": "string"},
                "region": {"type": "string"},
                "quote_source": {"type": "string", "enum": ["local_edge", "live_api", "formula_estimate_pre_api"]},
                "destination_country": {"type": "string"},
                "assembly_order_id": {"type": "string"},
                "part_id": {"type": "string"},
                "consolidation_bundle_id": {"type": "string"},
                "consolidation_hub_provider": {"type": "string"},
                "actor": {"type": "string"},
                "note": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "rwc_router_order_status",
        "description": "Inspect a specific physical manufacturing order (including SHA-256 audit-chain verification, child sub-orders, and CN consolidation bundle) or list orders by filter.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "include_events": {"type": "boolean"},
                "include_children": {"type": "boolean"},
                "verify_chain": {"type": "boolean"},
                "state": {"type": "string", "enum": list(ORDER_STATES)},
                "provider_id": {"type": "string"},
                "assembly_order_id": {"type": "string"},
                "consolidation_bundle_id": {"type": "string"},
                "order_kind": {"type": "string", "enum": ["single", "assembly", "sub_order"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "rwc_router_order_advance",
        "description": "Advance a physical manufacturing order through the strict RWRP v1 lifecycle FSM. Moving to APPROVED or PLACED is fail-closed and requires spend_approval_token, approved_by, and max_spend_usd >= estimated_landed_usd.",
        "inputSchema": {
            "type": "object",
            "required": ["order_id", "to_state"],
            "properties": {
                "order_id": {"type": "string"},
                "to_state": {"type": "string", "enum": list(ORDER_STATES)},
                "actor": {"type": "string"},
                "note": {"type": "string"},
                "spend_approval_token": {"type": "string"},
                "approved_by": {"type": "string"},
                "max_spend_usd": {"type": ["string", "number"]},
                "tracking_number": {"type": "string"},
                "carrier": {"type": "string"},
                "evidence_sha256": {"type": "string"},
                "consolidation_bundle_id": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
]


def handle_tool_call(router: RealWorldRouter, name: str, args: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(args, dict):
        raise ValueError("Tool arguments must be a JSON object")
    if name == "router_list_providers":
        return router.list_providers(domain=args.get("domain"), process=args.get("process"))
    if name == "router_route_job":
        return router.route_job(
            args,
            strategy=str(args.get("strategy") or "balanced"),
            allow_providers=args.get("allow_providers"),
            exclude_providers=args.get("exclude_providers"),
            use_cache=bool(args.get("use_cache", True)),
            bypass_cache=bool(args.get("bypass_cache", False)),
        )
    if name == "router_check_health":
        return router.check_provider_health(str(args.get("provider_id") or ""))
    if name == "router_credentials_status":
        return get_credentials_status(router_env_path=router.router_env_path, fab_env_path=router.fab_env_path)
    if name == "rwc_router_plan_assembly":
        preset_name = args.get("preset")
        if preset_name:
            spec = resolve_assembly_preset(str(preset_name))
            for override_key in ("assembly_id", "title", "destination_country", "consolidate_cn", "voltage_v", "licensed_electrician_cert", "offline"):
                if override_key in args and args[override_key] is not None:
                    spec[override_key] = args[override_key]
            if isinstance(args.get("parts"), list) and args["parts"]:
                spec["parts"] = args["parts"]
        elif isinstance(args.get("parts"), list) and args["parts"]:
            spec = dict(args)
        else:
            raise ValueError("rwc_router_plan_assembly requires 'preset' (e.g. 'node0_full_kit') or non-empty 'parts'")
        return router.plan_assembly(
            spec,
            strategy=str(args.get("strategy") or spec.get("strategy") or "balanced"),
            allow_providers=args.get("allow_providers"),
            exclude_providers=args.get("exclude_providers"),
            use_cache=bool(args.get("use_cache", True)),
            bypass_cache=bool(args.get("bypass_cache", False)),
        )
    if name == "rwc_router_probe_providers":
        return router.probe_providers(
            include_network=bool(args.get("include_network", False)),
            timeout_s=float(args.get("timeout_s", 3.0)),
        )
    if name == "rwc_router_cache_stats":
        return router.get_cache_stats(prune=bool(args.get("prune", False)))
    if name == "rwc_router_order_create":
        if args.get("preset"):
            asm_plan = router.plan_assembly(
                resolve_assembly_preset(str(args["preset"])),
                strategy=str(args.get("strategy") or "balanced"),
            )
            return router.create_assembly_order(
                asm_plan,
                order_id=args.get("order_id"),
                actor=str(args.get("actor") or "router"),
                note=args.get("note"),
                consolidation_bundle_id=args.get("consolidation_bundle_id"),
            )
        if isinstance(args.get("assembly_plan"), dict):
            return router.create_assembly_order(
                args["assembly_plan"],
                order_id=args.get("order_id"),
                actor=str(args.get("actor") or "router"),
                note=args.get("note"),
                consolidation_bundle_id=args.get("consolidation_bundle_id"),
            )
        return router.create_order(
            provider_id=args.get("provider_id"),
            process=args.get("process"),
            estimated_landed_usd=args.get("estimated_landed_usd"),
            title=args.get("title"),
            region=str(args.get("region") or "GLOBAL"),
            quote_source=args.get("quote_source"),
            destination_country=str(args.get("destination_country") or "US"),
            order_id=args.get("order_id"),
            order_kind=str(args.get("order_kind") or "single"),
            assembly_order_id=args.get("assembly_order_id"),
            part_id=args.get("part_id"),
            consolidation_bundle_id=args.get("consolidation_bundle_id"),
            consolidation_hub_provider=args.get("consolidation_hub_provider"),
            route_decision=args.get("route_decision"),
            quote=args.get("quote"),
            actor=str(args.get("actor") or "router"),
            note=args.get("note"),
        )
    if name == "rwc_router_order_status":
        if args.get("order_id"):
            return router.get_order(
                str(args["order_id"]),
                include_events=bool(args.get("include_events", True)),
                include_children=bool(args.get("include_children", True)),
                verify_chain=bool(args.get("verify_chain", True)),
            )
        return router.list_orders(
            state=args.get("state"),
            provider_id=args.get("provider_id"),
            assembly_order_id=args.get("assembly_order_id"),
            consolidation_bundle_id=args.get("consolidation_bundle_id"),
            order_kind=args.get("order_kind"),
            limit=int(args.get("limit", 100)),
        )
    if name == "rwc_router_order_advance":
        return router.advance_order(
            str(args.get("order_id") or ""),
            str(args.get("to_state") or ""),
            actor=str(args.get("actor") or "operator"),
            note=args.get("note"),
            spend_approval_token=args.get("spend_approval_token"),
            approved_by=args.get("approved_by"),
            max_spend_usd=args.get("max_spend_usd"),
            tracking_number=args.get("tracking_number"),
            carrier=args.get("carrier"),
            evidence_sha256=args.get("evidence_sha256"),
            consolidation_bundle_id=args.get("consolidation_bundle_id"),
        )
    raise ValueError(f"Unknown MCP tool: {name!r}")


def serve_mcp(router: RealWorldRouter, *, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> int:
    while True:
        raw = stdin.readline(MAX_LINE_BYTES + 1)
        if not raw:
            break
        if len(raw.encode("utf-8")) > MAX_LINE_BYTES:
            continue
        line = raw.strip()
        if not line:
            continue
        req_id: Any = None
        try:
            msg = json.loads(line)
            req_id = msg.get("id")
            method = msg.get("method")
            params = msg.get("params") or {}
            if method == "initialize":
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "realworld-router", "version": ROUTER_VERSION},
                        "instructions": "RealWorld Router (RWRP v1) routes single hardware jobs and multi-part assemblies across built-in and plugin providers.",
                    },
                }
            elif method == "notifications/initialized":
                continue
            elif method == "tools/list":
                resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
            elif method == "tools/call":
                tool_name = str(params.get("name") or "")
                tool_args = params.get("arguments") or {}
                out = handle_tool_call(router, tool_name, tool_args)
                resp = {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
                        "isError": False,
                    },
                }
            else:
                resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        except Exception as exc:  # noqa: BLE001
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(exc)})}],
                    "isError": True,
                },
            }
        if req_id is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Run RealWorld Router MCP stdio server (RWRP v1).")
    ap.add_argument("--runtime-dir", type=pathlib.Path, default=None)
    ap.add_argument("--plugins-dir", type=pathlib.Path, default=None)
    ap.add_argument("--cache-db", type=pathlib.Path, default=None)
    ap.add_argument("--order-db", type=pathlib.Path, default=None)
    args = ap.parse_args()
    rt = args.runtime_dir or (pathlib.Path(os.environ["RWC_RUNTIME_DIR"]) if os.environ.get("RWC_RUNTIME_DIR") else None)
    return serve_mcp(
        RealWorldRouter(
            runtime_dir=rt,
            plugins_dir=args.plugins_dir,
            cache_db_path=args.cache_db,
            order_db_path=args.order_db,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
