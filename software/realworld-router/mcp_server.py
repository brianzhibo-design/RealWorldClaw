#!/usr/bin/env python3
"""Pure-stdlib JSON-RPC 2.0 stdio MCP server for RealWorld Router (RWRP v1).

Exposes 6 tools:
  - router_list_providers       : list all built-in + plugin providers, domains, capabilities & BYOK readiness
  - router_route_job            : single-job Pareto routing (`balanced` | `cheapest` | `fastest` | `local_first`)
  - router_check_health         : probe a single provider's health endpoint or readiness
  - router_credentials_status   : inspect boolean BYOK readiness per provider (zero secrets exposed)
  - rwc_router_plan_assembly    : multi-part assembly orchestrator (`preset: "node0_full_kit"` or custom `parts[]`)
  - rwc_router_probe_providers  : zero-spend readiness, BYOK key status, plugin count & circuit-breaker probe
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
        )
    if name == "rwc_router_probe_providers":
        return router.probe_providers(
            include_network=bool(args.get("include_network", False)),
            timeout_s=float(args.get("timeout_s", 3.0)),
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
    args = ap.parse_args()
    rt = args.runtime_dir or (pathlib.Path(os.environ["RWC_RUNTIME_DIR"]) if os.environ.get("RWC_RUNTIME_DIR") else None)
    return serve_mcp(RealWorldRouter(runtime_dir=rt, plugins_dir=args.plugins_dir))


if __name__ == "__main__":
    raise SystemExit(main())
