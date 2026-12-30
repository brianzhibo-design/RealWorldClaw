# RealWorld Router (`software/realworld-router`)

**OpenRouter for physical manufacturing** — one unified, fail-closed routing engine and MCP server across **15 local & global hardware service providers** spanning 4 domains:

| Domain | Providers | Processes |
| :--- | :--- | :--- |
| **PCB & PCBA** (`pcb_pcba`) | `jlcpcb`, `pcbway`, `macrofab`, `oshpark` | `pcb_bare`, `pcb_smt` |
| **3D Printing / CNC / Sheet Metal** (`mech_3dp_cnc`) | `bambu_local`, `jlc3dp_cnc`, `craftcloud`, `xometry`, `sendcutsend` | `3dp_fdm`, `3dp_sla`, `3dp_sls_mjf`, `cnc_alu`, `sheet_metal` |
| **Electronic Parts** (`parts_bom`) | `mouser`, `digikey`, `nexar_octopart`, `lcsc` | `parts_bom` |
| **Logistics & Human Execution** (`logistics_human`) | `cn_consolidation_hub`, `human_dispatch` | `consolidation`, `human_assembly` |

## Routing Strategies & Honesty Contract
- **Strategies**: `balanced` (Pareto cost/lead/reliability), `cheapest` (lowest landed USD), `fastest` (shortest build + transit days), `local_first` (prefers user's local printer or domestic regional factories).
- **Zero Fake Quotes**: Every quote explicitly sets `quote_source` to `"local_edge"`, `"live_api"` (real HTTPS response when BYOK credentials are saved in `chmod 0600 ~/.rwc-router.env`), or `"formula_estimate_pre_api"` (transparent DFM & public-formula estimate with automatic failover if a live upstream times out).
- **Fail-Closed Safety**: High voltage (`> 48 V` without license) and restricted items are blocked before any provider is queried.

## Quick CLI & MCP Usage
```bash
# List all 15 providers + live BYOK status
python3 -B software/realworld-router/router.py providers

# Probe Craftcloud v5 live health endpoint
python3 -B software/realworld-router/router.py health craftcloud

# Route a 5-piece Node-0 PCB/SMT job across all matching factories
python3 -B software/realworld-router/router.py route --strategy balanced \
  --json '{"process":"pcb_smt","layers":2,"width_mm":54,"height_mm":38,"quantity":5,"destination_country":"US"}'

# Run tests
python3 -B -m unittest -v software/realworld-router/test_realworld_router.py
```
