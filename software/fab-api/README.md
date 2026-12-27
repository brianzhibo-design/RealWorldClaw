# RWC Unified Physical Execution & World-Factory API (`rwc-fab-api` v0.1)

Pure-stdlib implementation of [`docs/RWC_EXECUTION_AND_HUMAN_DISPATCH_SPEC.md`](../../docs/RWC_EXECUTION_AND_HUMAN_DISPATCH_SPEC.md).

## Five Execution Adapters
| Adapter | Mode | Default Tier | Capabilities |
| :--- | :--- | :--- | :--- |
| `bambu_local` | `LOCAL_EDGE` | `R0_robot` | Local 3D print DFM/cost/time estimate linked to `PRINTER_CALIBRATION.json` |
| `jlc_ecosystem` | `ORDER_PACK` -> `DIRECT_API` | `H3_factory_api` | Deterministic DFM checks for PCB/SMT, JLC3DP (SLA/SLS/MJF/Metal), JLC CNC + factory-ready `bom_jlc.csv`, `cpl_jlc.csv`, `dfm_report.json`, SHA-256 `manifest.json` |
| `digikey_mouser` | `DIRECT_API` | `H3_factory_api` | Live Mouser Search API v1 & DigiKey Product Info v4 (BYOK free keys) + offline BOM/hazmat audit |
| `human_wo` | `HUMAN_WO` | `H0_owner` / `H1_trusted` / `H2_node_pool` | `RWC-WO v1` work orders with Challenge Nonce, scoped single-use mobile Magic-Link tokens, Soul two-phase budget locks, and claim TTL auto-requeue |
| `consolidation_hub` | `CONSOLIDATION_HUB` | `H1_trusted` | China-to-Global multi-vendor kitting planner with mandatory `has_battery` / `has_magnet` / `has_rf` customs lane separation and A4 ArUco pre-export QC work orders |

## Running the MCP Server & Tests
```bash
# List adapters
python3 -B software/fab-api/rwc_fab_mcp.py --list-adapters

# Run stdio JSON-RPC 2.0 MCP server
RWC_RUNTIME_DIR=~/rwc-runtime python3 -B software/fab-api/rwc_fab_mcp.py

# Run full offline + loopback unit/E2E suite
python3 -O -m unittest software/fab-api/test_rwc_fab.py
```
