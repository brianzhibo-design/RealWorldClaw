#!/usr/bin/env python3
"""Pure-stdlib JSON-RPC 2.0 stdio MCP server for RealWorldClaw Soul & Metrology.

Plugs into any MCP-capable harness (DeepSeek Harness `dsh`, Claude Code,
Codex CLI, Cursor, Antigravity) without coupling RWC core invariants to any framework.

Capabilities exposed over MCP (10 tools):
  - initialize            : returns compiled <3000-char M0-M2 context in server `instructions` when runtime exists
  - soul_compile          : deterministic <3000-char event-relevant M0-M2 context snapshot
  - soul_pulse            : read-only zero-LLM-token self-driving wakeup decision
  - soul_lineage          : read-only deterministic identity continuity fingerprint
  - soul_query_memory     : read-only hierarchical M2 search and relevance ranking
  - soul_check_guard      : action/budget/thermal/device/stagnation safety guard
  - soul_safety_halt      : zero-lock, zero-IO emergency halt authorization
  - soul_append_memory    : provenance-gated M2 memory write / atomic supersession
  - soul_patch_state      : validated M1 world state or goal status update
  - metrology_compensate  : query calibrated printer/material CAD shrinkage offset
  - metrology_settle      : deterministic physical measurement PASS/REWORK settlement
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

import rwc_metrology as metrology  # noqa: E402
import rwc_soul as soul  # noqa: E402

MAX_MCP_LINE_BYTES = 65536

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "soul_compile",
        "description": "Compile deterministic <3000-char RWC M0-M2 context packet with unclipped redlines and active constraints.",
        "inputSchema": {
            "type": "object",
            "properties": {"event": {"type": "string", "default": "P2_GOAL_GAP: evaluate next step"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "soul_pulse",
        "description": "Read-only deterministic self-driving wakeup decision (P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP > IDLE_COMPLETE) with zero state mutation.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "soul_lineage",
        "description": "Read-only deterministic RWC identity continuity fingerprint (instance_id, m0_sha256, lineage_digest, memory/goal/work-order counts, safety flags).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "soul_query_memory",
        "description": "Read-only hierarchical M2 proven-memory search ranked by token overlap, tag overlap, kind weight, and recency.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": ""},
                "tags": {"type": "array", "items": {"type": "string"}},
                "kind": {"type": "string", "enum": ["fact", "constraint", "pitfall", "decision", "acceptance"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 8},
                "include_superseded": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "soul_safety_halt",
        "description": "Zero-lock, zero-IO P0 emergency halt authorization (unconditionally available across all runtime states).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "soul_check_guard",
        "description": "Evaluate strict action, two-phase Decimal budget reservation/settlement, thermal/device safety, and stagnation guards.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "default": "read"},
                "cost_usd": {"type": "string", "default": "0"},
                "nozzle_temp_c": {"type": "number"},
                "bed_temp_c": {"type": "number"},
                "record_step": {"type": "boolean", "default": False},
                "failed": {"type": "boolean", "default": False},
                "reserve_tx": {"type": "string"},
                "commit_tx": {"type": "string"},
                "release_tx": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "soul_append_memory",
        "description": "Append a provenance-anchored M2 proven memory record (fact, constraint, pitfall, decision, acceptance).",
        "inputSchema": {
            "type": "object",
            "required": ["id", "claim", "evidence"],
            "properties": {
                "id": {"type": "string"},
                "kind": {"type": "string", "default": "fact"},
                "claim": {"type": "string"},
                "evidence": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "supersedes": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "soul_patch_state",
        "description": "Update an unprotected M1 WORLD_STATE field or advance a GOALS.json goal/subgoal status with evidence.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "value": {},
                "goal_id": {"type": "string"},
                "subgoal_id": {"type": "string"},
                "status": {"type": "string"},
                "evidence": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "metrology_compensate",
        "description": "Query calibrated CAD shrinkage compensation offset (outer_xy_mm, inner_hole_mm, z_mm) from PRINTER_CALIBRATION.json.",
        "inputSchema": {
            "type": "object",
            "required": ["printer_model", "material", "axis", "nominal_mm"],
            "properties": {
                "printer_model": {"type": "string"},
                "material": {"type": "string"},
                "nozzle_mm": {"type": "number", "default": 0.4},
                "axis": {"type": "string", "enum": ["outer_xy_mm", "inner_hole_mm", "z_mm"]},
                "nominal_mm": {"type": "number"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "metrology_settle",
        "description": "Deterministically evaluate physical caliper measurements + photo hashes against a pre-registered WORK_ORDERS/*.json file.",
        "inputSchema": {
            "type": "object",
            "required": ["work_order", "measurements", "photo_paths"],
            "properties": {
                "work_order": {"type": "string"},
                "measurements": {"type": "object"},
                "photo_paths": {"type": "array", "items": {"type": "string"}},
                "actual_time_min": {"type": "number"},
                "actual_mass_g": {"type": "number"},
                "human_minutes": {"type": "number"},
                "record_memory_id": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
]


class SoulMcpServer:
    """Minimal pure-stdlib JSON-RPC 2.0 stdio MCP server wrapping rwc_soul & rwc_metrology."""

    def __init__(self, root: pathlib.Path | None = None) -> None:
        self.root = root

    def _require_root(self) -> pathlib.Path:
        if self.root is not None:
            return self.root
        env = os.environ.get("RWC_RUNTIME_DIR", "").strip()
        if env:
            return pathlib.Path(env).expanduser()
        raise soul.SoulError("MISSING_ROOT", "Configure --root or RWC_RUNTIME_DIR")

    def _build_instructions(self) -> str:
        try:
            root = self._require_root()
            if (root / "WORLD_STATE.json").exists() and (root / "GOALS.json").exists():
                compiled = soul.compile_context(root, event="P2_GOAL_GAP: harness session start")
                clean, _ = soul.sanitize_public_text(compiled)
                return clean
        except Exception:  # noqa: BLE001
            pass
        return (
            "RealWorldClaw Soul MCP ready. Runtime directory is not initialized yet; "
            "follow skills/rwc-soul/SKILL.md to initialize M0-M3 or set RWC_RUNTIME_DIR."
        )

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
                    "serverInfo": {"name": "rwc-soul", "version": "0.3.0"},
                    "capabilities": {"tools": {}},
                    "instructions": self._build_instructions(),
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
            return self._ok_result(req_id, {"error": "INVALID_ARGS", "message": "arguments must be an object"}, is_error=True)

        try:
            if name == "soul_safety_halt":
                res = soul.check_guard(pathlib.Path("."), action="safety_halt")
                return self._ok_result(req_id, res, is_error=False)
            root = self._require_root()
            if name == "soul_compile":
                ev = str(args.get("event", "P2_GOAL_GAP: evaluate next step"))
                return self._ok_result(req_id, soul.compile_context(root, event=ev))
            if name == "soul_pulse":
                if args:
                    raise soul.SoulError("INVALID_ARGS", "soul_pulse accepts no arguments")
                return self._ok_result(req_id, soul.compute_pulse(root))
            if name == "soul_lineage":
                if args:
                    raise soul.SoulError("INVALID_ARGS", "soul_lineage accepts no arguments")
                return self._ok_result(req_id, soul.compute_lineage(root))
            if name == "soul_query_memory":
                allowed_keys = {"query", "tags", "kind", "limit", "include_superseded"}
                unknown = sorted(set(args) - allowed_keys)
                if unknown:
                    raise soul.SoulError("INVALID_ARGS", f"Unexpected soul_query_memory arguments: {', '.join(unknown)}")
                res = soul.query_memory(
                    root,
                    query=args.get("query", ""),
                    tags=args.get("tags"),
                    kind=args.get("kind"),
                    limit=args.get("limit", soul.DEFAULT_QUERY_LIMIT),
                    include_superseded=args.get("include_superseded", False),
                )
                return self._ok_result(req_id, res)
            if name == "soul_check_guard":
                res = soul.check_guard(
                    root,
                    action=args.get("action", "read"),
                    cost_usd=args.get("cost_usd", "0"),
                    nozzle_temp_c=args.get("nozzle_temp_c"),
                    bed_temp_c=args.get("bed_temp_c"),
                    record_step=bool(args.get("record_step", False)),
                    failed=bool(args.get("failed", False)),
                    reserve_tx=args.get("reserve_tx"),
                    commit_tx=args.get("commit_tx"),
                    release_tx=args.get("release_tx"),
                )
                return self._ok_result(req_id, res, is_error=not bool(res.get("allowed")))
            if name == "soul_append_memory":
                res = soul.append_memory(
                    root,
                    mem_id=args["id"],
                    kind=args.get("kind", "fact"),
                    claim=args["claim"],
                    evidence=args["evidence"],
                    tags=args.get("tags"),
                    supersedes=args.get("supersedes"),
                )
                return self._ok_result(req_id, res)
            if name == "soul_patch_state":
                has_path = "path" in args and args["path"] is not None
                has_goal = "goal_id" in args and args["goal_id"] is not None
                if has_path and has_goal:
                    raise soul.SoulError("CONFLICTING_ARGS", "Provide either path/value OR goal_id/status")
                if has_path:
                    if "value" not in args:
                        raise soul.SoulError("MISSING_VALUE", "path update requires explicit value")
                    res = soul.patch_world_state(root, str(args["path"]), args["value"])
                elif has_goal and args.get("status"):
                    res = soul.update_goal_status(
                        root,
                        goal_id=str(args["goal_id"]),
                        subgoal_id=args.get("subgoal_id"),
                        status=str(args["status"]),
                        evidence=args.get("evidence"),
                    )
                else:
                    raise soul.SoulError("INVALID_ARGS", "Provide path+value or goal_id+status")
                return self._ok_result(req_id, res)
            if name == "metrology_compensate":
                res = metrology.compute_compensated_dimension(
                    root,
                    printer_model=str(args["printer_model"]),
                    material=str(args["material"]),
                    nozzle_mm=float(args.get("nozzle_mm", 0.4)),
                    axis=str(args["axis"]),
                    nominal_mm=float(args["nominal_mm"]),
                )
                return self._ok_result(req_id, res)
            if name == "metrology_settle":
                photos = [pathlib.Path(p) for p in args["photo_paths"]]
                res = metrology.settle_work_order(
                    root,
                    wo_filename=str(args["work_order"]),
                    measurements=args["measurements"],
                    photo_paths=photos,
                    actual_time_min=args.get("actual_time_min"),
                    actual_mass_g=args.get("actual_mass_g"),
                    human_minutes=args.get("human_minutes"),
                    record_memory_id=args.get("record_memory_id"),
                )
                return self._ok_result(req_id, res, is_error=(res["verdict"] != "PASS"))
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}}
        except (soul.SoulError, KeyError, TypeError, ValueError) as exc:
            code = exc.code if isinstance(exc, soul.SoulError) else "INVALID_ARGS"
            msg = exc.message if isinstance(exc, soul.SoulError) else str(exc)
            return self._ok_result(req_id, {"error": code, "message": msg}, is_error=True)

    def serve_stdio(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
        for raw_line in stdin:
            if len(raw_line.encode("utf-8")) > MAX_MCP_LINE_BYTES:
                stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Request exceeds 64 KiB cap"}}) + "\n")
                stdout.flush()
                continue
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}) + "\n")
                stdout.flush()
                continue
            resp = self.handle_message(msg)
            if resp is not None:
                stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                stdout.flush()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="RealWorldClaw Soul & Metrology stdio MCP server")
    ap.add_argument("--root", type=pathlib.Path, default=None, help="Runtime directory (defaults to RWC_RUNTIME_DIR)")
    args = ap.parse_args(argv)
    SoulMcpServer(root=args.root).serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
