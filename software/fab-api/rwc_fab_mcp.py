#!/usr/bin/env python3
"""Pure-stdlib JSON-RPC 2.0 stdio MCP server for RealWorldClaw Unified Fab & Human-Dispatch API.

Exposes 8 tools over stdio MCP:
  - fab_list_adapters      : list all 5 adapters, modes, capabilities & credential readiness
  - fab_dfm_check          : deterministic JLC/Bambu DFM + safety/hazmat compliance checks
  - fab_quote              : unified RFQ across bambu_local, jlc_ecosystem, digikey_mouser, human_wo, consolidation_hub
  - fab_create_order_pack  : compile factory-ready JLC ORDER_PACK (CSV BOM/CPL, DFM, SHA-256 manifest) + H0 checkout WO
  - fab_dispatch_human_wo  : create RWC-WO v1 with Challenge Nonce, Magic-Link URL & Soul budget guard
  - fab_plan_consolidation : China-to-Global kitting & hazmat lane split + H1 A4 ArUco pre-export QC WO
  - fab_lookup_parts       : query Mouser/DigiKey v4 APIs (or run offline BOM validation when keys unset)
  - fab_wo_status          : inspect Work Order lifecycle states & optionally requeue expired claims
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
SOUL_DIR = HERE.parent / "soul-runtime"
for _p in (HERE, SOUL_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import rwc_aruco_bridge as aruco_bridge  # noqa: E402
import rwc_fab as fab  # noqa: E402
import rwc_soul as soul  # noqa: E402

MAX_MCP_LINE_BYTES = 131072

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "fab_list_adapters",
        "description": "List all 5 RWC physical execution adapters (LOCAL_EDGE, DIRECT_API, ORDER_PACK, HUMAN_WO, CONSOLIDATION_HUB), their capabilities, and credential readiness.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "fab_dfm_check",
        "description": "Run deterministic DFM checks (Bambu P2S or JLC PCB/SMT/3D/CNC) plus gateway safety, voltage (<=48V), and cross-border hazmat compliance checks.",
        "inputSchema": {
            "type": "object",
            "required": ["adapter"],
            "properties": {
                "adapter": {"type": "string", "enum": ["bambu_local", "jlc_ecosystem"]},
                "process": {"type": "string"},
                "quantity": {"type": "integer", "minimum": 1},
                "layers": {"type": "integer"},
                "width_mm": {"type": "number"},
                "height_mm": {"type": "number"},
                "min_trace_mm": {"type": "number"},
                "min_drill_mm": {"type": "number"},
                "dimensions_mm": {"type": "array", "items": {"type": "number"}},
                "min_wall_mm": {"type": "number"},
                "min_internal_radius_mm": {"type": "number"},
                "material": {"type": "string"},
                "nozzle_temp_c": {"type": "number"},
                "bed_temp_c": {"type": "number"},
                "bom": {"type": "array", "items": {"type": "object"}},
                "voltage_v": {"type": "number"},
                "licensed_electrician_cert": {"type": "boolean"},
                "category": {"type": "string"},
                "title": {"type": "string"},
                "notes": {"type": "string"},
            },
            "additionalProperties": True,
        },
    },
    {
        "name": "fab_quote",
        "description": "Run unified RFQ across bambu_local, jlc_ecosystem, digikey_mouser, human_wo, or consolidation_hub.",
        "inputSchema": {
            "type": "object",
            "required": ["adapter"],
            "properties": {
                "adapter": {
                    "type": "string",
                    "enum": ["bambu_local", "jlc_ecosystem", "digikey_mouser", "human_wo", "consolidation_hub"],
                },
            },
            "additionalProperties": True,
        },
    },
    {
        "name": "fab_create_order_pack",
        "description": "Generate a deterministic JLC ORDER_PACK directory under FAB_PACKS/ (bom_jlc.csv, cpl_jlc.csv, dfm_report.json, SHA-256 manifest.json) and optional linked H0 checkout Work Order.",
        "inputSchema": {
            "type": "object",
            "required": ["process"],
            "properties": {
                "order_id": {"type": "string"},
                "title": {"type": "string"},
                "process": {"type": "string"},
                "quantity": {"type": "integer", "minimum": 1},
                "layers": {"type": "integer"},
                "width_mm": {"type": "number"},
                "height_mm": {"type": "number"},
                "min_trace_mm": {"type": "number"},
                "min_drill_mm": {"type": "number"},
                "dimensions_mm": {"type": "array", "items": {"type": "number"}},
                "min_wall_mm": {"type": "number"},
                "min_internal_radius_mm": {"type": "number"},
                "material": {"type": "string"},
                "bom": {"type": "array", "items": {"type": "object"}},
                "cpl": {"type": "array", "items": {"type": "object"}},
                "emit_checkout_wo": {"type": "boolean", "default": True},
            },
            "additionalProperties": True,
        },
    },
    {
        "name": "fab_dispatch_human_wo",
        "description": "Create a forward-compatible RWC-WO v1 human work order with cryptographic Challenge Nonce, scoped single-use mobile Magic-Link URL, and Soul two-phase budget lock for paid bounties.",
        "inputSchema": {
            "type": "object",
            "required": ["title", "instructions"],
            "properties": {
                "work_order_id": {"type": "string"},
                "title": {"type": "string"},
                "instructions": {"type": "string"},
                "executor_tier": {"type": "string", "enum": ["H0_owner", "H1_trusted", "H2_node_pool"]},
                "required_capabilities": {"type": "array", "items": {"type": "string"}},
                "required_evidence": {"type": "array", "items": {"type": "string"}},
                "bounty": {"type": "string", "default": "0.00"},
                "currency": {"type": "string", "default": "USD"},
                "claim_ttl_s": {"type": "integer", "default": 1800},
                "due_hours": {"type": "integer", "default": 48},
                "voltage_v": {"type": "number", "default": 0.0},
                "licensed_electrician_cert": {"type": "boolean", "default": False},
                "category": {"type": "string", "default": "general_hardware"},
                "base_url": {"type": "string"},
                "skip_webhook": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "fab_plan_consolidation",
        "description": "Plan a China-to-Global kitting & pre-export QC shipment (CONSOLIDATION_HUB) with automatic battery/magnet/RF customs lane separation and optional H1 A4 ArUco QC Work Order.",
        "inputSchema": {
            "type": "object",
            "required": ["sub_orders"],
            "properties": {
                "sub_orders": {"type": "array", "items": {"type": "object"}},
                "destination_country": {"type": "string", "default": "US"},
                "hub_provider": {"type": "string", "default": "cn_consolidation_hub"},
                "emit_hub_qc_wo": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "fab_lookup_parts",
        "description": "Query DigiKey v4 or Mouser Search API v1 for MOQ-1 electronic parts (or run deterministic offline BOM & hazmat validation when API keys are unset).",
        "inputSchema": {
            "type": "object",
            "required": ["parts"],
            "properties": {
                "parts": {"type": "array", "items": {"type": "object"}},
                "provider": {"type": "string", "enum": ["auto", "mouser", "digikey"], "default": "auto"},
                "offline": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "fab_wo_status",
        "description": "Inspect RWC Work Order lifecycle states (DISPATCHED/CLAIMED/VERIFIED/SETTLED) and optionally requeue claims whose claim_ttl_s has expired.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "work_order_id": {"type": "string"},
                "requeue_expired": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "fab_aruco_measure",
        "description": "Generate the printable 210x297mm A4 ArUco calibration mat SVG or run visual metrology on a contained WORK_ORDERS/evidence/ photo.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["generate_mat", "measure_photo"], "default": "measure_photo"},
                "photo_filename": {"type": "string"},
                "work_order_id": {"type": "string"},
                "ruler_verified_mm": {"type": "number", "default": 100.0},
            },
            "additionalProperties": False,
        },
    },
]


class FabMcpServer:
    """Minimal pure-stdlib JSON-RPC 2.0 stdio MCP server for RWC Fab & Human-Dispatch API."""

    def __init__(self, root: pathlib.Path | None = None) -> None:
        self.root = root

    def _resolve_root(self) -> pathlib.Path | None:
        if self.root is not None:
            return self.root
        env = os.environ.get("RWC_RUNTIME_DIR", "").strip()
        if env:
            return pathlib.Path(env).expanduser()
        return None

    def _require_root(self) -> pathlib.Path:
        root = self._resolve_root()
        if root is None:
            raise fab.FabError("MISSING_ROOT", "Configure --root or RWC_RUNTIME_DIR")
        return root

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}

        if method == "notifications/initialized":
            return None
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "rwc-fab", "version": "0.1.0"},
                    "capabilities": {"tools": {}},
                    "instructions": (
                        "RealWorldClaw Unified Physical Execution & World-Factory API (v0.1). "
                        "Supports LOCAL_EDGE, DIRECT_API, ORDER_PACK, HUMAN_WO, and CONSOLIDATION_HUB "
                        "with deterministic safety/hazmat gates and Soul two-phase budget locks."
                    ),
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
        if method == "tools/call":
            return self._handle_tool_call(req_id, params)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def _ok_result(self, req_id: Any, payload: Any, *, is_error: bool = False) -> dict[str, Any]:
        raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        clean, _ = soul.sanitize_public_text(raw)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": clean}], "isError": is_error},
        }

    def _handle_tool_call(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return self._ok_result(
                req_id,
                {"ok": False, "code": "INVALID_ARGS", "message": "arguments must be an object"},
                is_error=True,
            )

        try:
            if name == "fab_list_adapters":
                if args:
                    raise fab.FabError("INVALID_ARGS", "fab_list_adapters accepts no arguments")
                return self._ok_result(req_id, fab.list_adapters())

            if name == "fab_dfm_check":
                safety = fab.validate_safety_and_compliance(
                    title=str(args.get("title") or ""),
                    instructions=str(args.get("notes") or ""),
                    category=str(args.get("category") or "general_hardware"),
                    voltage_v=args.get("voltage_v", 0.0),
                    licensed_electrician_cert=args.get("licensed_electrician_cert", False),
                    items=args.get("bom") if isinstance(args.get("bom"), list) else None,
                )
                adapter = str(args.get("adapter") or "").strip().lower()
                if adapter == "bambu_local":
                    dfm = fab.bambu_local_dfm_and_quote(args, runtime_dir=self._resolve_root())
                elif adapter == "jlc_ecosystem":
                    dfm = fab.jlc_dfm_and_quote(args)
                else:
                    raise fab.FabError("INVALID_ADAPTER", "fab_dfm_check supports bambu_local or jlc_ecosystem")
                allowed = bool(safety["allowed"])
                return self._ok_result(
                    req_id,
                    {"ok": allowed, "dfm": dfm, "compliance": safety},
                    is_error=not allowed,
                )

            if name == "fab_quote":
                return self._ok_result(req_id, fab.unified_quote(args, runtime_dir=self._resolve_root()))

            if name == "fab_create_order_pack":
                root = self._require_root()
                res = fab.create_jlc_order_pack(
                    args,
                    root,
                    order_id=args.get("order_id"),
                    emit_checkout_wo=fab._strict_bool(args.get("emit_checkout_wo"), field="emit_checkout_wo", default=True),
                )
                return self._ok_result(req_id, res)

            if name == "fab_dispatch_human_wo":
                allowed_keys = {
                    "work_order_id",
                    "title",
                    "instructions",
                    "executor_tier",
                    "required_capabilities",
                    "required_evidence",
                    "bounty",
                    "currency",
                    "claim_ttl_s",
                    "due_hours",
                    "voltage_v",
                    "licensed_electrician_cert",
                    "category",
                    "base_url",
                    "skip_webhook",
                }
                unknown = sorted(set(args) - allowed_keys)
                if unknown:
                    raise fab.FabError("UNKNOWN_ARGS", f"Disallowed argument(s): {', '.join(unknown)}")
                root = self._require_root()
                res = fab.dispatch_human_work_order(args, root)
                return self._ok_result(req_id, res)

            if name == "fab_plan_consolidation":
                allowed_keys = {"sub_orders", "destination_country", "hub_provider", "emit_hub_qc_wo"}
                unknown = sorted(set(args) - allowed_keys)
                if unknown:
                    raise fab.FabError("UNKNOWN_ARGS", f"Disallowed argument(s): {', '.join(unknown)}")
                emit = fab._strict_bool(args.get("emit_hub_qc_wo"), field="emit_hub_qc_wo", default=False)
                root = self._require_root() if emit else self._resolve_root()
                res = fab.plan_consolidation_hub(args, runtime_dir=root, emit_hub_qc_wo=emit)
                return self._ok_result(req_id, res)

            if name == "fab_lookup_parts":
                allowed_keys = {"parts", "provider", "offline"}
                unknown = sorted(set(args) - allowed_keys)
                if unknown:
                    raise fab.FabError("UNKNOWN_ARGS", f"Disallowed argument(s): {', '.join(unknown)}")
                res = fab.lookup_parts_digikey_mouser(
                    args.get("parts") or [],
                    provider=str(args.get("provider") or "auto"),
                    offline=fab._strict_bool(args.get("offline"), field="offline", default=False),
                )
                return self._ok_result(req_id, res)

            if name == "fab_wo_status":
                allowed_keys = {"work_order_id", "requeue_expired"}
                unknown = sorted(set(args) - allowed_keys)
                if unknown:
                    raise fab.FabError("UNKNOWN_ARGS", f"Disallowed argument(s): {', '.join(unknown)}")
                root = self._require_root()
                res = fab.inspect_work_order_lifecycle(
                    root,
                    work_order_id=args.get("work_order_id"),
                    requeue_expired=fab._strict_bool(args.get("requeue_expired"), field="requeue_expired", default=False),
                )
                return self._ok_result(req_id, res)

            if name == "fab_aruco_measure":
                allowed_keys = {"action", "photo_filename", "work_order_id", "ruler_verified_mm"}
                unknown = sorted(set(args) - allowed_keys)
                if unknown:
                    raise fab.FabError("UNKNOWN_ARGS", f"Disallowed argument(s): {', '.join(unknown)}")
                action = str(args.get("action") or "measure_photo").strip().lower()
                if action == "generate_mat":
                    svg = aruco_bridge.generate_a4_mat_svg()
                    root = self._resolve_root()
                    saved_rel = None
                    if root is not None:
                        root_real = fab._resolve_contained_root(root)
                        if root_real is not None:
                            out_dir = fab._ensure_safe_dir(root_real, "CALIBRATION")
                            target = fab._assert_safe_target_file(out_dir, "rwc_a4_aruco_mat.svg")
                            fab._atomic_write_text(target, svg, mode=0o644)
                            saved_rel = "CALIBRATION/rwc_a4_aruco_mat.svg"
                    return self._ok_result(
                        req_id,
                        {
                            "ok": True,
                            "action": "generate_mat",
                            "format": "A4_210x297mm_SVG",
                            "markers": [0, 1, 2, 3],
                            "svg_bytes": len(svg.encode("utf-8")),
                            "saved_relative_path": saved_rel,
                        },
                    )
                root_real = fab._resolve_contained_root(self._require_root())
                if root_real is None:
                    raise fab.FabError("MISSING_ROOT", "Valid runtime directory is required")
                fname = str(args.get("photo_filename") or "").strip()
                if not fname or "/" in fname or "\\" in fname or ".." in fname:
                    raise fab.FabError("INVALID_PHOTO_FILENAME", "photo_filename must be a plain filename inside WORK_ORDERS/evidence/")
                ev_dir = fab._ensure_safe_dir(root_real, "WORK_ORDERS", "evidence")
                photo_path = fab._assert_safe_target_file(ev_dir, fname)
                criteria = None
                wo_id = str(args.get("work_order_id") or "").strip()
                if wo_id:
                    wo_clean = fab._validate_safe_id(wo_id, field="work_order_id")
                    wo_dir = fab._ensure_safe_dir(root_real, "WORK_ORDERS")
                    wo_file = fab._assert_safe_target_file(wo_dir, f"{wo_clean}.json")
                    if wo_file.is_file():
                        wo_doc = json.loads(wo_file.read_text(encoding="utf-8"))
                        if isinstance(wo_doc, dict):
                            criteria = wo_doc.get("pre_registered_acceptance_criteria")
                res = aruco_bridge.measure_work_order_photo(
                    photo_path,
                    object_name=wo_id or "work_order_part",
                    ruler_verified_mm=fab._finite_float(
                        100.0 if args.get("ruler_verified_mm") is None else args.get("ruler_verified_mm"),
                        field="ruler_verified_mm",
                        min_val=90.0,
                        max_val=110.0,
                    ),
                    criteria=criteria,
                )
                return self._ok_result(req_id, res)

            return self._ok_result(
                req_id,
                {"ok": False, "code": "UNKNOWN_TOOL", "message": f"Unknown tool: {name}"},
                is_error=True,
            )
        except fab.FabError as exc:
            return self._ok_result(req_id, exc.to_dict(), is_error=True)
        except Exception:  # noqa: BLE001
            return self._ok_result(
                req_id,
                {"ok": False, "code": "INTERNAL_ERROR", "message": "Internal execution error"},
                is_error=True,
            )


def serve_stdio(server: FabMcpServer, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
    while True:
        raw = stdin.readline(MAX_MCP_LINE_BYTES + 1)
        if not raw:
            break
        if len(raw.encode("utf-8")) > MAX_MCP_LINE_BYTES:
            # Drain remainder of oversized line so framing never desyncs
            while raw and not raw.endswith("\n"):
                raw = stdin.readline(MAX_MCP_LINE_BYTES + 1)
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Request line too large"}}
            stdout.write(json.dumps(err) + "\n")
            stdout.flush()
            continue
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            stdout.write(json.dumps(err) + "\n")
            stdout.flush()
            continue
        if not isinstance(msg, dict):
            continue
        resp = server.handle_message(msg)
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RealWorldClaw Unified Fab & Human-Dispatch MCP Server")
    parser.add_argument("--root", type=pathlib.Path, default=None, help="Path to RWC runtime directory")
    parser.add_argument("--list-adapters", action="store_true", help="Print registered adapters as JSON and exit")
    args = parser.parse_args(argv)
    if args.list_adapters:
        print(json.dumps(fab.list_adapters(), indent=2, ensure_ascii=False))
        return 0
    serve_stdio(FabMcpServer(root=args.root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
