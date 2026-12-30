#!/usr/bin/env python3
"""Unified RealWorldClaw Hardware Router & Self-Replication CLI (`rwc_cli.py`).

Pure Python 3.12 stdlib entrypoint exposing four clean subcommands:
  - `route`:    Route a hardware fabrication job (`pcb_smt`, `3dp_fdm`, `cnc_alu`, `parts_bom`, ...)
  - `assembly`: Route a multi-part assembly preset (e.g. `node0_full_kit`) with CN consolidation
  - `self-rep`: Compute empirical self-replication closure, PET bottle yield & BOM payback (`rwrp.self_rep_report.v1`)
  - `probe`:    Zero-spend provider readiness & circuit-breaker probe (`rwrp.provider_probe.v1`)
"""
from __future__ import annotations

import argparse
import copy
import json
import pathlib
import sys
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from router import (  # noqa: E402
    ASSEMBLY_PRESETS,
    NODE0_FULL_ASSEMBLY_PRESET,
    ROUTING_STRATEGIES,
    SUPPORTED_PROCESSES,
    RealWorldRouter,
    resolve_assembly_preset,
)
from self_rep_bom import (  # noqa: E402
    COMMERCIAL_CLOSED_PRINTER_USD,
    COMMERCIAL_SPOOL_USD_PER_KG,
    PET_USABLE_GRAMS_PER_BOTTLE,
    SUPPORTED_TARGETS,
    compute_self_replication_report,
    format_self_rep_summary,
)

CLI_VERSION = "1.0.0"

# Reference single-job presets grounded in RWC Node-0 so `route --process <proc>` works out-of-the-box.
_NODE0_PARTS_BY_PROCESS: dict[str, dict[str, Any]] = {
    str(part["process"]): copy.deepcopy(part) for part in NODE0_FULL_ASSEMBLY_PRESET["parts"]
}

DEFAULT_ROUTE_JOBS: dict[str, dict[str, Any]] = {
    "pcb_smt": {
        **_NODE0_PARTS_BY_PROCESS["pcb_smt"],
        "destination_country": "US",
    },
    "pcb_bare": {
        "process": "pcb_bare",
        "title": "RWC Node-0 Controller Bare PCB (5pcs)",
        "layers": 2,
        "width_mm": 54.0,
        "height_mm": 38.0,
        "min_trace_mm": 0.15,
        "min_drill_mm": 0.3,
        "quantity": 5,
        "voltage_v": 12.0,
        "destination_country": "US",
    },
    "3dp_fdm": {
        **_NODE0_PARTS_BY_PROCESS["3dp_fdm"],
        "destination_country": "US",
    },
    "3dp_sla": {
        "process": "3dp_sla",
        "title": "RWC Node-0 SLA Reserve Housing",
        "dimensions_mm": [64.0, 46.0, 28.0],
        "material": "resin",
        "quantity": 1,
        "destination_country": "US",
    },
    "3dp_sls_mjf": {
        "process": "3dp_sls_mjf",
        "title": "RWC Node-0 PA12 Structural Housing",
        "dimensions_mm": [64.0, 46.0, 28.0],
        "material": "PA12",
        "quantity": 1,
        "destination_country": "US",
    },
    "cnc_alu": {
        **_NODE0_PARTS_BY_PROCESS["cnc_alu"],
        "destination_country": "US",
    },
    "sheet_metal": {
        "process": "sheet_metal",
        "title": "RWC 5052 Aluminum Mounting Plate (2mm)",
        "dimensions_mm": [100.0, 80.0, 2.0],
        "material": "5052-H32",
        "quantity": 2,
        "destination_country": "US",
    },
    "parts_bom": {
        **_NODE0_PARTS_BY_PROCESS["parts_bom"],
        "destination_country": "US",
    },
    "human_assembly": {
        **_NODE0_PARTS_BY_PROCESS["human_assembly"],
        "destination_country": "US",
    },
    "consolidation": {
        "process": "consolidation",
        "title": "RWC Node-0 Multi-Vendor Consolidation Parcel",
        "destination_country": "US",
        "sub_orders": [
            {"name": "Node-0 PCB+SMT (5pcs)", "supplier": "jlcpcb", "mass_g": 95.0, "has_rf": True, "hs_code": "8534.00"},
            {"name": "Node-0 CNC 6061 Bracket", "supplier": "jlc3dp_cnc", "mass_g": 65.0, "hs_code": "7616.99"},
        ],
    },
}


def build_default_route_request(
    process: str,
    *,
    destination_country: str = "US",
    quantity: int | None = None,
    voltage_v: float | None = None,
    spec_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct a complete routing request from the built-in reference preset plus optional overrides."""
    proc = str(process or "").strip().lower()
    if proc not in SUPPORTED_PROCESSES:
        raise ValueError(f"Unsupported process {process!r}; expected one of {SUPPORTED_PROCESSES}")
    req = copy.deepcopy(DEFAULT_ROUTE_JOBS[proc])
    if spec_override:
        if not isinstance(spec_override, dict):
            raise ValueError("--spec override must be a JSON object")
        req.update(spec_override)
    req["process"] = proc
    req["destination_country"] = str(destination_country or req.get("destination_country") or "US").strip().upper()
    if quantity is not None:
        req["quantity"] = max(1, int(quantity))
    if voltage_v is not None:
        req["voltage_v"] = float(voltage_v)
    return req


def _format_route_human(res: dict[str, Any]) -> str:
    if not res.get("ok"):
        return f"ROUTE BLOCKED/FAILED: code={res.get('code', 'NO_CANDIDATE')} process={res.get('process')}"
    sel = res["selected"]
    lines = [
        f"RWC Route Decision ({res['schema']}) — process={res['process']} strategy={res['strategy']} dest={res['destination_country']}",
        f"Selected: {sel['provider_id']} ({sel['display_name']}) | landed=${sel['estimated_landed_usd']} | "
        f"lead={sel['total_lead_days']}d | source={sel['quote_source']} | score={sel['route_score']}",
        f"Candidates evaluated: {len(res['ranked_candidates'])} eligible, {len(res['skipped_candidates'])} skipped",
    ]
    return "\n".join(lines)


def _format_assembly_human(res: dict[str, Any]) -> str:
    if not res.get("ok"):
        return f"ASSEMBLY BLOCKED/FAILED: code={res.get('code', 'ASSEMBLY_FAILED')} assembly={res.get('assembly_id')}"
    cons = res.get("consolidation") or {}
    lines = [
        f"RWC Assembly Plan ({res['schema']}) — assembly={res['assembly_id']} strategy={res['strategy']} dest={res['destination_country']}",
        f"Parts routed: {res['routed_count']}/{res['part_count']} | recommended=${res['recommended_total_usd']} "
        f"(direct=${res['direct_total_usd']}, CN consolidation savings=${res['consolidation_savings_usd']})",
        f"Critical path: {res['critical_path_lead_days']}d (bottleneck={res['critical_path_part_id']}) | "
        f"consolidation_applied={cons.get('applied')}",
    ]
    return "\n".join(lines)


def _format_probe_human(res: dict[str, Any]) -> str:
    cs = res["circuit_summary"]
    lines = [
        f"RWC Provider Probe ({res['schema']}) — total={res['total_providers']} "
        f"(builtin={res['builtin_provider_count']}, plugins={res['plugin_provider_count']})",
        f"Zero-spend={res['zero_spend']} | live_ready={res['live_ready_count']} | "
        f"circuits: closed={cs['closed']} degraded={cs['degraded']} open={cs['open']}",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rwc_cli.py",
        description="Unified RealWorldClaw CLI: hardware routing, multi-part assembly, self-replication closure & provider probes.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_route = sub.add_parser("route", help="Route a single hardware job across built-in and plugin providers")
    p_route.add_argument(
        "--process",
        required=True,
        choices=SUPPORTED_PROCESSES,
        help="Target manufacturing process (e.g. pcb_smt, 3dp_fdm, cnc_alu, parts_bom)",
    )
    p_route.add_argument("--strategy", default="balanced", choices=ROUTING_STRATEGIES, help="Pareto routing strategy")
    p_route.add_argument("--destination", default="US", help="2-letter ISO destination country (default: US)")
    p_route.add_argument("--quantity", type=int, default=None, help="Optional quantity override")
    p_route.add_argument("--voltage", type=float, default=None, help="Optional operating voltage override (<=48V DC gate)")
    p_route.add_argument("--spec", default=None, help="Optional inline JSON object merged into the process preset")
    p_route.add_argument("--json", dest="as_json", action="store_true", help="Emit strict JSON decision payload")

    p_asm = sub.add_parser("assembly", help="Route a multi-part hardware assembly with CN consolidation & critical path")
    p_asm.add_argument(
        "--preset",
        default="node0_full_kit",
        choices=sorted(ASSEMBLY_PRESETS.keys()),
        help="Built-in assembly preset (default: node0_full_kit)",
    )
    p_asm.add_argument("--spec", default=None, help="Optional custom assembly JSON object overriding --preset")
    p_asm.add_argument("--strategy", default="balanced", choices=ROUTING_STRATEGIES, help="Pareto routing strategy")
    p_asm.add_argument("--destination", default=None, help="Optional destination country override (e.g. US, DE, CN)")
    p_asm.add_argument("--no-consolidate", action="store_true", help="Disable China cross-factory consolidation")
    p_asm.add_argument("--json", dest="as_json", action="store_true", help="Emit strict JSON assembly plan")

    p_sr = sub.add_parser("self-rep", help="Compute empirical Self-Replication Closure, PET bottle yield & BOM payback")
    p_sr.add_argument("--target", default="all", choices=SUPPORTED_TARGETS, help="Target machine or 'all'")
    p_sr.add_argument(
        "--pet-grams-per-bottle",
        type=float,
        default=PET_USABLE_GRAMS_PER_BOTTLE,
        help="Usable 1.75mm PET filament grams per 1.5L bottle (default: 22.0)",
    )
    p_sr.add_argument(
        "--spool-usd-per-kg",
        type=float,
        default=COMMERCIAL_SPOOL_USD_PER_KG,
        help="Commercial spool price benchmark USD/kg (default: 20.0)",
    )
    p_sr.add_argument(
        "--commercial-printer-usd",
        type=float,
        default=COMMERCIAL_CLOSED_PRINTER_USD,
        help="Commercial closed printer benchmark USD (default: 699.0)",
    )
    p_sr.add_argument("--repo-root", type=pathlib.Path, default=None, help="Optional repository root override")
    p_sr.add_argument("--json", dest="as_json", action="store_true", help="Emit strict JSON report (rwrp.self_rep_report.v1)")

    p_probe = sub.add_parser("probe", help="Zero-spend provider readiness & circuit-breaker probe")
    p_probe.add_argument("--network", action="store_true", help="Also run read-only public health endpoint probes")
    p_probe.add_argument("--timeout", type=float, default=3.0, help="Per-probe network timeout seconds (0.5..5.0)")
    p_probe.add_argument("--json", dest="as_json", action="store_true", help="Emit strict JSON probe payload")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "route":
        override = json.loads(args.spec) if args.spec else None
        req = build_default_route_request(
            args.process,
            destination_country=args.destination,
            quantity=args.quantity,
            voltage_v=args.voltage,
            spec_override=override,
        )
        router = RealWorldRouter()
        res = router.route_job(req, strategy=args.strategy)
        if args.as_json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(_format_route_human(res))
        return 0 if res.get("ok") else 2

    if args.command == "assembly":
        spec = json.loads(args.spec) if args.spec else resolve_assembly_preset(args.preset)
        if args.destination:
            spec["destination_country"] = args.destination.strip().upper()
        if args.no_consolidate:
            spec["consolidate_cn"] = False
        router = RealWorldRouter()
        res = router.plan_assembly(spec, strategy=args.strategy)
        if args.as_json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(_format_assembly_human(res))
        return 0 if res.get("ok") else 2

    if args.command == "self-rep":
        report = compute_self_replication_report(
            target=args.target,
            repo_root=args.repo_root,
            pet_grams_per_bottle=args.pet_grams_per_bottle,
            commercial_spool_usd_per_kg=args.spool_usd_per_kg,
            commercial_closed_printer_usd=args.commercial_printer_usd,
        )
        if args.as_json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(format_self_rep_summary(report))
        return 0 if report.get("ok") else 2

    if args.command == "probe":
        router = RealWorldRouter()
        res = router.probe_providers(include_network=args.network, timeout_s=args.timeout)
        if args.as_json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(_format_probe_human(res))
        return 0 if res.get("ok") else 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
