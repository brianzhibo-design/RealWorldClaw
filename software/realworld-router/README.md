# RealWorld Router (`software/realworld-router`, RWRP v1)

**OpenRouter for physical manufacturing** — an extensible, fail-closed multi-part hardware routing protocol engine (`RWRP v1`) and stdio MCP server across **15 built-in global & local providers** plus **declarative third-party provider plugins (`rwrp.provider.v1`)**.

| Domain | Built-In Providers | Processes |
| :--- | :--- | :--- |
| **PCB & PCBA** (`pcb_pcba`) | `jlcpcb`, `pcbway`, `macrofab`, `oshpark` | `pcb_bare`, `pcb_smt` |
| **3D Printing / CNC / Sheet Metal** (`mech_3dp_cnc`) | `bambu_local`, `jlc3dp_cnc`, `craftcloud`, `xometry`, `sendcutsend` | `3dp_fdm`, `3dp_sla`, `3dp_sls_mjf`, `cnc_alu`, `sheet_metal` |
| **Electronic Parts** (`parts_bom`) | `mouser`, `digikey`, `nexar_octopart`, `lcsc` | `parts_bom` |
| **Logistics & Human Execution** (`logistics_human`) | `cn_consolidation_hub`, `human_dispatch` | `consolidation`, `human_assembly` |

## RWRP v1 Protocol Capabilities
- **Declarative Provider Plugins (`plugin_registry.py`)**: Load external factories, local printer bridges, or community providers from `~/.rwc-router-plugins/*.json` or `register_provider_manifest(manifest)` (`schema: "rwrp.provider.v1"`). Enforces `max_voltage_v <= 48`, strict HTTPS-only SSRF protection (loopback HTTP allowed only for `LOCAL_EDGE`), and honest `quote_source` tagging.
- **Multi-Part Assembly Orchestrator (`plan_assembly`)**: Routes heterogeneous hardware kits (including the built-in `NODE0_FULL_ASSEMBLY_PRESET` / `node0_full_kit`: PCB+SMT + PLA shell + CNC 6061 bracket + core IC BOM + optional caliper metrology dispatch), computes **China cross-factory consolidation savings** via `cn_consolidation_hub`, and reports exact **critical-path lead days**.
- **Zero-Spend Provider Health & Circuit-Breaker Probe (`probe_providers`)**: Deterministic readiness, missing BYOK env keys, registered plugin count, per-provider circuit state (`closed` | `degraded` | `open`), and optional read-only public health probes (`include_network=True`, 3 s timeout, zero spend).
- **Routing Strategies & Honesty Contract**:
  - `balanced` (Pareto cost/lead/provenance), `cheapest` (lowest landed USD), `fastest` (shortest lead days), `local_first` (prefers `LOCAL_EDGE` and domestic factories).
  - Every quote explicitly tags `quote_source`: `"local_edge"`, `"live_api"`, or `"formula_estimate_pre_api"`.
  - Fail-closed safety: `> 48 V` without `licensed_electrician_cert=true` or restricted categories reject the entire job or assembly before any provider is queried.

## Quick CLI & MCP Usage
```bash
# List built-in + registered plugin providers
python3 -B software/realworld-router/router.py providers

# Zero-spend provider readiness & circuit-breaker probe
python3 -B software/realworld-router/router.py probe

# Route the full 5-part Node-0 Hardware Kit with CN consolidation & critical path
python3 -B software/realworld-router/router.py plan-assembly \
  --preset node0_full_kit --strategy balanced --json

# Route a single 5-piece Node-0 PCB/SMT job
python3 -B software/realworld-router/router.py route --strategy balanced \
  --json '{"process":"pcb_smt","layers":2,"width_mm":54,"height_mm":38,"quantity":5,"destination_country":"US"}'

# Run tests & lint (pure Python stdlib)
python3 -O -m unittest -v software/realworld-router/test_realworld_router.py
ruff check --no-cache software/realworld-router
```

## MCP Stdio Tools (`software/realworld-router/mcp_server.py`)
- `router_list_providers`: List built-in + registered plugin providers and live BYOK readiness.
- `router_route_job`: Route a single hardware job across eligible providers.
- `router_check_health`: Probe a single provider's health endpoint or readiness.
- `router_credentials_status`: Boolean BYOK credential readiness per provider (zero secret exposure).
- `rwc_router_plan_assembly`: Route a multi-part assembly (`preset: "node0_full_kit"` or custom `parts[]`).
- `rwc_router_probe_providers`: Zero-spend readiness, BYOK status, plugin count & circuit-breaker probe.
