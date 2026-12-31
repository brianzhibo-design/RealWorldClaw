# RealWorld Router (`software/realworld-router`, RWRP v1)

**OpenRouter for physical manufacturing** — an extensible, fail-closed multi-part hardware routing protocol engine (`RWRP v1`), persistent SQLite WAL quote cache, tamper-evident physical order-tracking FSM, and stdio MCP server across **15 built-in global & local providers** plus **declarative third-party provider plugins (`rwrp.provider.v1`)**.

| Domain | Built-In Providers | Processes | Default Cache TTL |
| :--- | :--- | :--- | :--- |
| **PCB & PCBA** (`pcb_pcba`) | `jlcpcb`, `pcbway`, `macrofab`, `oshpark` | `pcb_bare`, `pcb_smt` | `3600 s` |
| **3D Printing / CNC / Sheet Metal** (`mech_3dp_cnc`) | `bambu_local`, `jlc3dp_cnc`, `craftcloud`, `xometry`, `sendcutsend` | `3dp_fdm`, `3dp_sla`, `3dp_sls_mjf`, `cnc_alu`, `sheet_metal` | `3600 s` |
| **Electronic Parts** (`parts_bom`) | `mouser`, `digikey`, `nexar_octopart`, `lcsc` | `parts_bom` | `900 s` |
| **Logistics & Human Execution** (`logistics_human`) | `cn_consolidation_hub`, `human_dispatch` | `consolidation`, `human_assembly` | `1800 s` |

## RWRP v1 Protocol Capabilities
- **Declarative Provider Plugins (`plugin_registry.py`)**: Load external factories, local printer bridges, or community providers from `~/.rwc-router-plugins/*.json` or `register_provider_manifest(manifest)` (`schema: "rwrp.provider.v1"`). Enforces `max_voltage_v <= 48`, strict HTTPS-only SSRF protection (loopback HTTP allowed only for `LOCAL_EDGE`), and honest `quote_source` tagging.
- **Multi-Part Assembly Orchestrator (`plan_assembly`)**: Routes heterogeneous hardware kits (including the built-in `NODE0_FULL_ASSEMBLY_PRESET` / `node0_full_kit`: PCB+SMT + PLA shell + CNC 6061 bracket + core IC BOM + optional caliper metrology dispatch), computes **China cross-factory consolidation savings** via `cn_consolidation_hub`, and reports exact **critical-path lead days**.
- **Persistent SQLite WAL Quote Cache (`quote_cache.py`)**: Local `0600` SQLite WAL database (`~/.rwc-router-cache.db`, override via `RWC_ROUTER_CACHE_DB`) keyed by canonical SHA-256 `(provider_id + process + normalized_spec_json)`. Supports per-domain TTLs, stale-while-revalidate (SWR), per-provider rate-limit backoff (`record_rate_limit(provider_id, retry_after_s)`), zero secret storage, and **strict quote-source honesty** (preserves original `quote_source` and appends `"cache": {"hit": bool, "stale": bool, "cached_at": iso, "age_s": float, "ttl_s": int}`). Wireable via `route_job(..., use_cache=True, bypass_cache=False)`.
- **Physical Order-Tracking Lifecycle FSM (`order_lifecycle.py`, `rwrp.order.v1`)**: Persistent `0600` SQLite WAL database (`~/.rwc-router-orders.db`, override via `RWC_ROUTER_ORDER_DB`) tracking physical orders from `QUOTED` -> `APPROVED` -> `ORDER_PACK_EXPORTED` -> `PLACED` -> `IN_PRODUCTION` -> `SHIPPED` -> `CONSOLIDATION_INBOUND` -> `CONSOLIDATION_OUTBOUND` -> `DELIVERED` -> `METROLOGY_PASS` | `REWORK_REQUIRED` | `CANCELLED`:
  - **Strict Transition Validation**: Rejects illegal jumps (e.g. `QUOTED -> PLACED` or `METROLOGY_PASS -> CANCELLED`).
  - **Fail-Closed Human Spend Gate**: Transitioning into `APPROVED` or `PLACED` requires an explicit non-empty `spend_approval_token`, `approved_by`, and `max_spend_usd >= estimated_landed_usd` (only the SHA-256 digest of `spend_approval_token` is persisted).
  - **Tamper-Evident SHA-256 Audit Chain**: Every state transition appends a chained event (`prev_hash` -> `event_hash`, `timestamp`, `actor`, `tracking_number`, `carrier`, `evidence_sha256`), verifiable via `verify_order_audit_chain(order_id)`.
  - **Multi-Part Assembly & Consolidation Tracking**: Links parent `assembly_order_id` to child per-factory sub-orders and tracks shared `cn_consolidation_hub` bundle IDs.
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

# Route a single 5-piece Node-0 PCB/SMT job (uses SQLite WAL quote cache; pass --bypass-cache to refresh)
python3 -B software/realworld-router/router.py route --strategy balanced \
  --json '{"process":"pcb_smt","layers":2,"width_mm":54,"height_mm":38,"quantity":5,"destination_country":"US"}'

# Inspect persistent SQLite WAL quote cache statistics & active rate-limit backoffs
python3 -B software/realworld-router/router.py cache-stats

# Create a tracked physical order (or full linked assembly + child sub-orders via --preset node0_full_kit)
python3 -B software/realworld-router/router.py order-create \
  --provider jlcpcb --process pcb_smt --amount 24.50 --title "Node-0 Controller PCB"

# Advance an order through the Human Spend Gate (token is hashed with SHA-256, never stored plaintext)
python3 -B software/realworld-router/router.py order-advance ORD-20261230-ABCD1234 APPROVED \
  --spend-token "HUMAN-OK-01" --approved-by "ops-lead" --max-spend 30.00 --actor "ops-lead"

# List and inspect orders (+ verify SHA-256 tamper-evident audit chain)
python3 -B software/realworld-router/router.py order-list
python3 -B software/realworld-router/router.py order-get ORD-20261230-ABCD1234

# Run tests & lint (pure Python stdlib)
python3 -O -m unittest -v software/realworld-router/test_realworld_router.py
ruff check --no-cache software/realworld-router
```

## MCP Stdio Tools (`software/realworld-router/mcp_server.py`)
- `router_list_providers`: List built-in + registered plugin providers and live BYOK readiness.
- `router_route_job`: Route a single hardware job across eligible providers (supports `use_cache` / `bypass_cache`).
- `router_check_health`: Probe a single provider's health endpoint or readiness.
- `router_credentials_status`: Boolean BYOK credential readiness per provider (zero secret exposure).
- `rwc_router_plan_assembly`: Route a multi-part assembly (`preset: "node0_full_kit"` or custom `parts[]`).
- `rwc_router_probe_providers`: Zero-spend readiness, BYOK status, plugin count & circuit-breaker probe.
- `rwc_router_cache_stats`: Inspect persistent SQLite WAL quote cache entries, hit rates, and active rate-limit backoffs.
- `rwc_router_order_create`: Create a physical single-part or multi-part assembly order (`rwrp.order.v1`) in `QUOTED` state.
- `rwc_router_order_status`: Inspect an order (with SHA-256 audit chain verification & child sub-orders) or list orders by filter.
- `rwc_router_order_advance`: Advance an order through the lifecycle FSM (fail-closed Human Spend Gate on `APPROVED` / `PLACED`).
