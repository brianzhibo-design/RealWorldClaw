# RealWorldClaw Open Protocol Suite v1.0

> **Status**: Formal Specification (`v1.0.0`, JSON Schema Draft 2020-12)  
> **Scope**: Vendor-neutral, machine-verifiable open protocols covering all five software-to-physical boundaries of RealWorldClaw (`RWC`).  
> **Schemas**:
> - [`schemas/rwc-router.v1.schema.json`](../../schemas/rwc-router.v1.schema.json) — **RWRP v1** (RealWorld Router Protocol)
> - [`schemas/rwc-order.v1.schema.json`](../../schemas/rwc-order.v1.schema.json) — **RWRP Order v1** (Order Lifecycle FSM & Quote Cache Protocol)
> - [`schemas/rwc-dispatch.v1.schema.json`](../../schemas/rwc-dispatch.v1.schema.json) — **RWDP v1** (Dispatch & Metrology Settlement Protocol)
> - [`schemas/rwc-edge-uns.v1.schema.json`](../../schemas/rwc-edge-uns.v1.schema.json) — **RWUP v1** (Edge Unified Namespace Protocol)
> - [`schemas/rwc-physical-artifact.v1.schema.json`](../../schemas/rwc-physical-artifact.v1.schema.json) — **RWAP v1** (Physical Truth-Layer Artifact Protocol)

---

## 1. Architecture Overview

RealWorldClaw decouples AI planning from physical execution across five strict, vendor-neutral wire contracts:

```text
  [AI Agent / Workbench]
         │
         ├── RWRP v1 (Router)       ──► Multi-provider RFQ, Pareto routing & multi-part consolidation
         ├── RWRP Order v1 (Orders) ──► 12-state order FSM, SHA-256 spend gate, hash-chained audit & quote cache
         ├── RWDP v1 (Dispatch)     ──► Scoped human/machine work orders, ArUco/caliper metrology & escrow
         ├── RWUP v1 (Edge UNS)     ──► ISA-95 telemetry tree, TTL freshness, actuation gating & E-STOP
         └── RWAP v1 (Truth Layer)  ──► Cryptographic physical artifacts (STL/Gerber/Camera/Metrology)
                                        strictly separated from 2.5D UI orchestration metaphors
```

All five schemas target **JSON Schema Draft 2020-12** (`https://json-schema.org/draft/2020-12/schema`), serialize monetary values as exact 2-decimal USD strings (`"18.50"`) to eliminate floating-point drift, use ISO-8601 UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`, optional fractional seconds on order/cache logs), and bind immutable physical files and approval tokens with lowercase 64-hex SHA-256 digests.

---

## 2. Mandatory Cross-Protocol Safety & Integrity Invariants

Every compliant RWC implementation MUST enforce these invariants in code and verify them at schema boundaries:

1. **Fail-Closed `>48V` Electrical Safety Ceiling**
   - `ProviderManifest.max_voltage_v` is strictly bounded to `[0, 48]` V DC.
   - `RouteRequest`, `AssemblyRouteRequest`, and `WorkOrderEnvelope` with `voltage_v > 48` MUST fail validation unless `licensed_electrician_cert: true` is explicitly declared.
   - When `compliance.allowed == false`, `RouteDecision` and `AssemblyRoutePlan` MUST fail closed with `ok: false`, `selected: null`, and `ranked_candidates: []` (`parts: []` for assemblies).
2. **`printed != certified` (Physical Verification Gate)**
   - A generated CAD file (`DESIGN_CAD`) or completed print (`PRINTED_UNVERIFIED`) can NEVER self-promote to `CERTIFIED_PASS`.
   - `RWAP v1` requires `provenance.work_order_id` AND `provenance.metrology_evidence_sha256` (64-hex SHA-256) whenever `verification_state == "CERTIFIED_PASS"`.
   - `RWDP v1` `MetrologySettlement` requires `>= 1` SHA-256 photo evidence hash (`photos`) and zero failures (`failures: []`) for `verdict: "PASS"`. `EscrowRecord` cannot transition to `RELEASED` unless `settlement_verdict == "PASS"`.
   - `RWAP v1` forbids `orchestration_metaphor` (e.g., 2.5D workshop UI sprites) from declaring a `truth_layer` or claiming `CERTIFIED_PASS`.
3. **Zero Fake `live_api` Provenance**
   - Every `ProviderQuote` MUST tag `quote_source` using the closed enum `local_edge | live_api | formula_estimate_pre_api`.
   - `"live_api"` is permitted ONLY for genuine upstream HTTPS API responses. Any missing key, offline dry-run, timeout, or fallback estimate MUST be tagged `"formula_estimate_pre_api"`.
4. **Transport, SSRF & Actuation Containment**
   - Third-party provider quote endpoints (`http_quote_endpoint`) MUST use `https://` and reject RFC-1918 / link-local private IP literals (`10.x`, `172.16-31.x`, `192.168.x`, `169.254.x`, `0.0.0.0`). Loopback `http://` (`127.0.0.1`, `localhost`, `[::1]`) is permitted ONLY when `mode == "LOCAL_EDGE"`.
   - `RWUP v1` `ActuationEnvelope` blocks non-stop physical actuation when `actuation_policy == "read_only"`, `estop_active == true`, or `telemetry_verified == false`. Under `human_gated`, a non-null 64-hex `human_approval_token_sha256` is mandatory. `emergency_stop` always bypasses actuation locks.
   - `RWDP v1` worker Magic-Link tokens are single-use (`single_use: true`) and stored at rest as SHA-256 hashes only (`token_hash`).
5. **Fail-Closed Human Spend Gate & Tamper-Evident Order Audit Chain (`rwrp.order.v1`)**
   - `HardwareOrderRecord` in any post-approval state (`APPROVED` through `METROLOGY_PASS`, plus `REWORK_REQUIRED`) MUST carry a non-null `SpendApprovalRecord` containing `spend_approval_token_sha256` (lowercase 64-hex SHA-256 ONLY — plaintext tokens are strictly forbidden), `approved_by`, `max_spend_usd`, and `approved_at`.
   - Every transition appends a hash-chained `OrderTransitionEvent` (`prev_hash -> event_hash`, anchored at `seq: 1` with 64-zero genesis `prev_hash`) enforcing valid FSM edges and prohibiting egress from terminal states (`METROLOGY_PASS`, `CANCELLED`).
   - `QuoteCacheEntry` (`rwrp.quote_cache.v1`) preserves original `quote_source` verbatim and strips all credential fields before caching.

---

## 3. Protocol Specifications & Wire-Format Examples

### 3.1 RWRP v1 — RealWorld Router Protocol (`schemas/rwc-router.v1.schema.json`)

**Reference modules**: `software/realworld-router/{router,providers,mcp_server}.py`

| Message Type (`$defs`) | Purpose | Key Required Fields |
| :--- | :--- | :--- |
| `ProviderManifest` | Declarative third-party provider plugin (`schema: "rwrp.provider.v1"`) | `id`, `display_name`, `domain`, `mode`, `region`, `supported_processes`, `max_voltage_v <= 48`, `pricing_model` or `http_quote_endpoint` |
| `RouteRequest` | Single-part manufacturing/parts/logistics RFQ | `process`, optional `strategy`, `destination_country`, `dimensions_mm`, `voltage_v` |
| `ProviderQuote` | Normalized vendor quote | `provider_id`, `quote_source`, `unit_price_usd`, `subtotal_usd`, `shipping_usd`, `estimated_landed_usd`, `build_days`, `shipping_days`, `total_lead_days`, `dfm_passed`, `dfm_issues` |
| `RouteDecision` | Single-part Pareto selection (`balanced`, `cheapest`, `fastest`, `local_first`) | `ok`, `router`, `strategy`, `process`, `selected`, `ranked_candidates`, `skipped_candidates`, `compliance` |
| `AssemblyRoutePlan` | Multi-part assembly decomposition, CN consolidation co-routing & critical path (`schema: "rwrp.assembly_plan.v1"`) | `assembly_id`, `parts[]`, `consolidation`, `direct_total_usd`, `consolidated_total_usd`, `consolidation_savings_usd`, `recommended_total_usd`, `critical_path_lead_days`, `critical_path_part_id`, `compliance` |

**Wire Example (`AssemblyRoutePlan` excerpt)**:
```json
{
  "schema": "rwrp.assembly_plan.v1",
  "ok": true,
  "router": "realworld-router",
  "version": "0.1.0",
  "assembly_id": "rwc-node0-full-kit",
  "title": "RWC Node-0 1-DOF Actuator Kit",
  "strategy": "balanced",
  "destination_country": "US",
  "consolidate_cn": true,
  "parts": [
    {
      "part_id": "enclosure_fdm",
      "name": "Node-0 PLA Enclosure",
      "process": "3dp_fdm",
      "ok": true,
      "selected": {
        "provider_id": "bambu_local",
        "display_name": "Bambu Local Fabricator",
        "domain": "mech_3dp_cnc",
        "mode": "LOCAL_EDGE",
        "region": "LOCAL",
        "eligible": true,
        "dfm_passed": true,
        "dfm_issues": [],
        "quote_source": "local_edge",
        "unit_price_usd": "0.61",
        "subtotal_usd": "0.61",
        "shipping_usd": "0.00",
        "estimated_landed_usd": "0.61",
        "build_days": 1,
        "shipping_days": 0,
        "total_lead_days": 1,
        "highlights": ["External spend $0.00 (local filament only)"],
        "portal_url": "local://rwc-print"
      },
      "ranked_candidates": [],
      "skipped_candidates": []
    }
  ],
  "consolidation": {
    "recommended": true,
    "hub_provider_id": "cn_consolidation_hub",
    "eligible_cn_part_ids": ["controller_pcb", "cnc_bracket"],
    "cn_part_count": 2,
    "direct_cn_shipping_usd": "37.00",
    "consolidated_cn_shipping_usd": "21.50",
    "consolidation_savings_usd": "15.50",
    "extra_transit_days": 2
  },
  "direct_total_usd": "84.11",
  "consolidated_total_usd": "68.61",
  "consolidation_savings_usd": "15.50",
  "recommended_total_usd": "68.61",
  "critical_path_lead_days": 11,
  "critical_path_part_id": "cnc_bracket",
  "compliance": {
    "allowed": true,
    "violations": [],
    "warnings": [],
    "hazmat_flags": { "has_battery": false, "has_magnet": false, "has_rf": true },
    "recommended_shipping_channel": "special_rf_compliance_air"
  }
}
```

---

### 3.2 RWDP v1 — Dispatch & Metrology Settlement Protocol (`schemas/rwc-dispatch.v1.schema.json`)

**Reference modules**: `software/fab-api/rwc_fab.py`, `software/fab-api/rwc_aruco_bridge.py`, `software/soul-runtime/{rwc_soul,rwc_metrology}.py`

- **Work-Order Envelope (`WorkOrderEnvelope`)**: Carries `executor_tier` (`H0_owner | H1_trusted | H2_node_pool | H3_factory_api | R0_robot`), `verification_challenge` (`nonce` + `required_evidence`), `pre_registered_acceptance_criteria` (`pass_range_mm: [lo, hi]` or boolean `criterion`), optional `aruco_calibration` (`DICT_4X4_50`, 4 marker IDs, `ruler_verified_mm` in `[99.0, 101.0]`), and `settlement`.
- **Single-Use Worker Token Scope (`WorkerTokenScope`)**: Stores `token_hash` (SHA-256), `nonce`, `scope` (`wo_submit_single_use | wo_inspect_readonly`), `single_use: true`, `issued_at`, `expires_at`, `in_flight_at`, and `used_at`.
- **Metrology Settlement (`MetrologySettlement`)**: Emits deterministic `verdict` (`PASS | REWORK_REQUIRED | REJECTED`), per-metric `checks`, `failures[]`, and mandatory `photos[]` (`{file, sha256}`). Note: `rwc_metrology.py`'s legacy internal `"REWORK"` verdict maps 1:1 to RWDP v1 `"REWORK_REQUIRED"`.
- **Escrow State Machine (`EscrowRecord`)**:
  ```text
  CREATED ──► FUNDED ──► CLAIMED ──► SUBMITTED ──► VERIFIED ──► RELEASED (requires PASS)
     │          │           │            │             │
     └──────────┴───────────┴────────────┴─────────────┴──► REFUNDED
                 (claim_ttl_s expiry requeues CLAIMED ──► FUNDED with rotated nonce)
  ```

**Wire Example (`MetrologySettlement`)**:
```json
{
  "schema": "rwdp.metrology_settlement.v1",
  "work_order_id": "WO-20261230-001",
  "verdict": "PASS",
  "checks": {
    "enclosure_outer_x_mm": {
      "nominal_mm": 64.0,
      "measured_mm": 64.05,
      "delta_mm": 0.05,
      "pass_range_mm": [63.65, 64.35],
      "passed": true
    }
  },
  "failures": [],
  "photos": [
    {
      "file": "caliper_x_nonce.jpg",
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    }
  ],
  "aruco_calibration": {
    "dictionary": "DICT_4X4_50",
    "marker_ids": [0, 1, 2, 3],
    "marker_size_mm": 50.0,
    "ruler_verified_mm": 100.1,
    "mat_dimensions_mm": [210.0, 297.0]
  },
  "evaluated_at": "2026-12-30T09:15:00Z"
}
```

---

### 3.3 RWUP v1 — Edge Unified Namespace Protocol (`schemas/rwc-edge-uns.v1.schema.json`)

**Reference modules**: `software/edge-daemon/rwc_edge.py`

- **ISA-95/UNS Topic Hierarchy**: Strictly 5 lowercase segments matching `^rwc/[a-z0-9][a-z0-9_-]{0,31}/[a-z0-9][a-z0-9_-]{0,31}/[a-z0-9][a-z0-9_-]{0,31}/(telemetry|status|camera|estop|actuation)$`.
- **TTL Freshness Policy (`TtlFreshnessPolicy`)**: Default `telemetry_ttl_s: 300.0` (minimum `5.0`), `max_clock_skew_s <= 60.0`, `fail_closed_on_stale: true`. Stale camera frames return HTTP `410 FRAME_STALE`; stale telemetry blocks actuation.
- **Actuation Envelope (`ActuationEnvelope`)**: Separates `read_only`, `human_gated`, and `authorized_actuate`. Non-stop commands (`start_job`, `set_temperature`, `home_axes`, `pause`, `resume`) fail schema validation if `actuation_policy == "read_only"`, `estop_active == true`, or `telemetry_verified == false`.
- **E-STOP Receipt (`EstopReceipt`)**: `POST /uns/estop` returns per-device receipts (`confirmed | unconfirmed | failed | dispatch_failed`). `estop_latched: true` requires `ok: true`, `partial_failure: false`, and `>= 1` confirmed device receipt.

**Wire Example (`ActuationEnvelope` — human-gated print start)**:
```json
{
  "schema": "rwup.actuation_envelope.v1",
  "topic": "rwc/lab0/fab1/p2s-01/actuation",
  "actuation_policy": "human_gated",
  "command": "start_job",
  "require_human_approval": true,
  "human_approval_token_sha256": "4f2c9a1e0b8d7f6a5c4e3d2b1a0f9e8d7c6b5a4f3e2d1c0b9a8f7e6d5c4b3a21",
  "telemetry_verified": true,
  "telemetry_age_s": 4.2,
  "telemetry_ttl_s": 300.0,
  "estop_active": false,
  "max_nozzle_temp_c": 260.0,
  "max_bed_temp_c": 100.0,
  "requested_at": "2026-12-30T09:20:00Z"
}
```

---

### 3.4 RWAP v1 — Physical Artifact Truth-Layer Protocol (`schemas/rwc-physical-artifact.v1.schema.json`)

**Reference modules**: `hardware/node-0/{compile_node0_enclosure,compile_node0_pcb}.py`, Workbench True-3D Inspector

RWAP v1 enforces an explicit architectural firewall between UI storytelling and physical reality:

| `representation_class` | Allowed Modalities | Mandatory Integrity Fields | Can Certify Part? |
| :--- | :--- | :--- | :--- |
| `physical_truth` | `stl_3d_cad`, `gerber_2d_cam`, `live_chamber_stream`, `metrology_photo_evidence` | `truth_layer`, `sha256` (64-hex), `bounds_mm: [x_mm, y_mm, z_mm]`, `verification_state`, `provenance` | Yes — ONLY with `work_order_id` + `metrology_evidence_sha256` |
| `orchestration_metaphor` | `isometric_2_5d_workshop`, `status_badge`, `agent_avatar`, `workflow_graph` | `metaphor_kind`, `is_non_physical_metaphor: true`, `truth_layer: null` | **NEVER** (`CERTIFIED_PASS` forbidden) |

**Wire Example (`PhysicalArtifact` — compiled Node-0 enclosure STL)**:
```json
{
  "schema": "rwap.physical_artifact.v1",
  "artifact_id": "node0_enclosure",
  "display_name": "RWC Node-0 Calibrated Enclosure v0.1",
  "representation_class": "physical_truth",
  "truth_layer": "stl_3d_cad",
  "verification_state": "DESIGN_CAD",
  "sha256": "705b9178f911530c876bc42df10c4a976a1eb9226e526dac6571931ddf8a3df0",
  "bounds_mm": [64.0, 46.0, 28.0],
  "filename": "rwc_node0_enclosure.stl",
  "content_type": "model/stl",
  "bytes": 32484,
  "triangle_count": 648,
  "vertex_count": 324,
  "watertight": true,
  "volume_cm3": 23.245,
  "stl_url": "/rwc/physical-artifacts/stl?id=node0_enclosure",
  "provenance": {
    "source": "hardware/node-0/compile_node0_enclosure.py",
    "generated_at": "2026-12-30T09:05:32Z",
    "node_id": "RWC-NODE-0",
    "calibration_applied": false
  }
}
```

---

### 3.5 RWRP Order v1 — Order Lifecycle FSM & Quote Cache Protocol (`schemas/rwc-order.v1.schema.json`)

**Reference modules**: `software/realworld-router/{order_lifecycle,quote_cache,router,mcp_server}.py`

Formalizes persistent hardware order tracking (`rwrp.order.v1`) and TTL/SWR quote caching (`rwrp.quote_cache.v1`):

```text
QUOTED ──► APPROVED ──► ORDER_PACK_EXPORTED ──► PLACED ──► IN_PRODUCTION ──► SHIPPED
  │           │                 │                  │             │              │
  └───────────┴─────────────────┴──────────────────┴─────────────┴──► CANCELLED │
                                                                                ├──► CONSOLIDATION_INBOUND ──► CONSOLIDATION_OUTBOUND ──┐
                                                                                └───────────────────────────────────────────────────────┤
                                                                                                                                        ▼
                                                              METROLOGY_PASS ◄── DELIVERED ──► REWORK_REQUIRED ──► (QUOTED | IN_PRODUCTION | CANCELLED)
```

| Definition (`$defs`) | Purpose | Key Required Fields & Invariants |
| :--- | :--- | :--- |
| `OrderState` | Closed 12-state fulfillment FSM enum | `QUOTED` .. `METROLOGY_PASS` \| `REWORK_REQUIRED` \| `CANCELLED` (terminal states cannot exit) |
| `SpendApprovalRecord` | Fail-closed Human Spend Gate authorization | `spend_approval_token_sha256` (64-hex SHA-256 ONLY, never plaintext), `approved_by`, `max_spend_usd`, `approved_at` |
| `OrderTransitionEvent` | Tamper-evident hash-chained FSM log entry | `seq`, `from_state`, `to_state`, `actor`, `timestamp`, `prev_hash`, `event_hash`, optional `tracking_number`, `carrier`, `evidence_sha256` |
| `HardwareOrderRecord` | Full order record (`schema: "rwrp.order.v1"`) | `order_id`, `parent_assembly_order_id`, `provider_id`, `process`, `state`, `estimated_landed_usd`, `quote_source`, `spend_approval` (non-null once `APPROVED`), `audit_chain[]` |
| `QuoteCacheEntry` | Honest-provenance TTL/SWR cache record (`schema: "rwrp.quote_cache.v1"`) | `cache_key_sha256`, `provider_id`, `quote_source`, `cached_at`, `ttl_s`, `stale`, `hit` (`hit: false` requires `stale: false`; zero secrets) |

**Wire Examples (`HardwareOrderRecord` & `QuoteCacheEntry`)**:
```json
{
  "schema": "rwrp.order.v1",
  "order_id": "ORD-NODE0-PCB-001",
  "parent_assembly_order_id": "ORD-ASM-NODE0-001",
  "provider_id": "jlcpcb",
  "process": "pcb_smt",
  "state": "APPROVED",
  "estimated_landed_usd": "24.50",
  "quote_source": "formula_estimate_pre_api",
  "spend_approval": {
    "spend_approval_token_sha256": "4f2c9a1e0b8d7f6a5c4e3d2b1a0f9e8d7c6b5a4f3e2d1c0b9a8f7e6d5c4b3a21",
    "approved_by": "ops-lead",
    "max_spend_usd": "35.00",
    "approved_at": "2026-12-30T10:01:00Z"
  },
  "audit_chain": [
    {
      "seq": 1,
      "from_state": null,
      "to_state": "QUOTED",
      "actor": "realworld-router",
      "timestamp": "2026-12-30T10:00:00Z",
      "prev_hash": "0000000000000000000000000000000000000000000000000000000000000000",
      "event_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90"
    },
    {
      "seq": 2,
      "from_state": "QUOTED",
      "to_state": "APPROVED",
      "actor": "ops-lead",
      "timestamp": "2026-12-30T10:01:00Z",
      "prev_hash": "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90",
      "event_hash": "b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90a1"
    }
  ]
}
```

```json
{
  "schema": "rwrp.quote_cache.v1",
  "cache_key_sha256": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
  "provider_id": "jlcpcb",
  "quote_source": "formula_estimate_pre_api",
  "cached_at": "2026-12-30T10:00:00Z",
  "ttl_s": 3600,
  "stale": false,
  "hit": true
}
```

---

## 4. Third-Party Hardware Provider Onboarding Guide (1-Page Quickstart)

Any external CNC shop, PCB fab, 3D-print bureau, robotics cell, or regional fulfillment warehouse can plug into `RealWorld Router` in under 5 minutes without modifying RWC core code.

### Step 1 — Author a Declarative `ProviderManifest` (`rwrp.provider.v1`)

Save a JSON manifest under `~/.rwc-router-plugins/<provider-id>.json` (mode `0644`):

```json
{
  "schema": "rwrp.provider.v1",
  "id": "acme_eu_cnc",
  "display_name": "Acme EU Precision CNC (DE)",
  "domain": "mech_3dp_cnc",
  "mode": "DIRECT_API",
  "region": "DE",
  "supported_processes": ["cnc_alu", "sheet_metal"],
  "max_voltage_v": 48,
  "http_quote_endpoint": "https://api.acme-cnc.example/v1/rwc/quote",
  "auth_env_vars": ["ACME_CNC_API_KEY"],
  "pricing_model": {
    "currency": "USD",
    "setup_fee_usd": "18.00",
    "unit_base_usd": "9.50",
    "per_cm3_usd": 0.19,
    "build_days": 3,
    "domestic_shipping_usd": "6.50",
    "intl_shipping_usd": "19.00",
    "domestic_shipping_days": 2,
    "intl_shipping_days": 5
  },
  "envelope_mm": [400.0, 300.0, 150.0],
  "portal_url": "https://portal.acme-cnc.example/",
  "api_docs_url": "https://docs.acme-cnc.example/rwrp",
  "health_url": "https://api.acme-cnc.example/v1/health",
  "notes": "ISO-9001 5-axis 6061/7075 aluminum and laser-cut sheet metal."
}
```

### Step 2 — Implement the Optional Live Quote HTTP Contract (`POST http_quote_endpoint`)

- **Transport**: TLS `https://` only (no 3xx redirects; loopback `http://127.0.0.1` permitted only for `LOCAL_EDGE` cells).
- **Auth**: Read credentials strictly from BYOK env vars declared in `auth_env_vars` (stored in `chmod 0600 ~/.rwc-router.env`). Never embed secrets in the manifest.
- **Request Body**: Valid `RWRP v1` `RouteRequest` JSON (`process`, `dimensions_mm`, `material`, `quantity`, `destination_country`).
- **Response Body**: Valid `RWRP v1` `ProviderQuote` JSON returning `quote_source: "live_api"`, 2-decimal USD strings (`unit_price_usd`, `subtotal_usd`, `shipping_usd`, `estimated_landed_usd`), integer `build_days` / `shipping_days` / `total_lead_days`, `dfm_passed`, and `dfm_issues`.
- **Fallback**: If no BYOK key is configured or the upstream endpoint times out, `RealWorld Router` falls back transparently to `pricing_model` and tags `quote_source: "formula_estimate_pre_api"`.

### Step 3 — Verify Compliance & Route Locally (Zero Spend)

```bash
# 1. Validate all 5 protocol schemas & invariants
python3 -O -m unittest -v tests/test_order_schema.py tests/test_protocol_schemas.py

# 2. Confirm your provider appears in RealWorld Router catalog
python3 software/realworld-router/router.py providers --process cnc_alu

# 3. Dry-run a route targeting your region (zero spend)
python3 software/realworld-router/router.py route --strategy local_first \
  --json '{"process":"cnc_alu","dimensions_mm":[64,46,28],"quantity":2,"destination_country":"DE"}'
```

### Onboarding Compliance Checklist

- [ ] `max_voltage_v <= 48` (high-voltage jobs require external licensed certification).
- [ ] `http_quote_endpoint` uses public `https://` (or loopback only for `LOCAL_EDGE`); no private IP literals.
- [ ] Every quote strictly reports honest `quote_source` (`local_edge`, `live_api`, or `formula_estimate_pre_api`).
- [ ] Physical deliverables shipped or printed emit verifiable `RWAP v1` (`sha256`, `bounds_mm`) and settle via `RWDP v1` metrology before escrow release.
