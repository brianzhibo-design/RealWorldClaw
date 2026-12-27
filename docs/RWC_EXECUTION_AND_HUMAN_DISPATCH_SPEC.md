# RWC Unified Physical Execution, Human-Dispatch & API Specification (v0.1)

> **Status**: Ratified Architectural Baseline (2026-12-28)  
> **Scope**: Public open-source protocol specification for RealWorldClaw (`RWC`).  
> **Related Specs**: [`docs/RWC_IDENTITY_AND_SOUL_SPEC.md`](RWC_IDENTITY_AND_SOUL_SPEC.md)

---

## 1. Core Principle: One Unified Async Protocol for Machines, Factories, and Humans

From the RWC agent's perspective, a local 3D printer, a PCB/SMT factory, an electronic parts distributor, a cross-border kitting warehouse, and a human operator are all **Physical Execution Backends** implementing one uniform asynchronous state machine:

```text
1. Quote / RFQ       -> Capability match, itemized cost estimate, lead-time ETA, compliance flags
2. Policy & Budget   -> Deterministic Soul M0-M2 guard (single_tx_limit, daily_limit, hazmat/safety block, owner approval)
3. Reserve (Escrow)  -> Two-phase budget lock (`tx_id` reserved; auto-released on timeout/cancellation)
4. Dispatch          -> Emit Work Order to Local Edge, Factory API, Order Pack, Human Portal, or Consolidation Hub
5. Telemetry         -> Asynchronous status heartbeats, layer progress, parcel tracking, or human check-in
6. Objective Proof   -> Caliper metrology, Challenge-Nonce photo/video, ArUco CV check, or device boot hash
7. Settle / Dispute  -> Commit spend + append verified M2 memory (`printed != certified`), or rollback/re-queue
```

### The Gradual Automation Rail
Because the caller requests **capabilities** (e.g., `fab.fdm_pla`, `fab.pcb_smt_4l`, `metrology.caliper_3pt`, `logistics.consolidate_global`) rather than hard-coding a person or vendor, the underlying router can migrate seamlessly without changing agent code:

`H0_owner (Founder)` -> `H1_trusted (Vetted Workshop/Hub)` -> `H2_node_pool (Verified Maker Nodes)` -> `H3_factory_api (World Factories)` -> `R0_robot (RWC Autonomous Cell)`

---

## 2. Five Execution Modes (`RWC Fab Adapter` Standard)

To integrate developer-friendly 1-piece custom manufacturing immediately without blocking on enterprise API approvals, every backend implements one of five standard execution modes:

| Mode | Description | Primary Backends |
| :--- | :--- | :--- |
| `LOCAL_EDGE` | Zero-dollar local fabrication & telemetry over LAN / `rwc-edge` UNS | Bambu Lab LAN, PrusaLink, Klipper/Moonraker, OctoPrint |
| `DIRECT_API` | Self-serve or partner REST/GraphQL APIs for automated quote, cart, order, and tracking | DigiKey API v4, Mouser API, Craftcloud v5 (150+ 3D/CNC vendors), MacroFab; upgrade target for JLCPCB/JLC3DP/PCBWay/LCSC/Xometry once credentials are approved |
| `ORDER_PACK` | Deterministic DFM check + factory-compliant upload bundle (`gerber.zip`, `bom_jlc.csv`, `cpl_jlc.csv`, `part.step`, `part.3mf`) + estimated quote + 1-click checkout Work Order | JLCPCB / JLC3DP / JLC CNC & Sheet Metal / LCSC (pre-API approval), SendCutSend, OSH Park, AISLER, MISUMI / JLCFA / McMaster-Carr |
| `HUMAN_WO` | Structured Work Order dispatched to a human operator with Challenge Nonce and objective proof upload | Mobile Magic-Link Work-Order Page (H0/H1) and Verified Maker Node Portal (H2) |
| `CONSOLIDATION_HUB` | Multi-supplier domestic receiving, kitting, pre-export A4 ArUco / photo QC, hazmat compliance routing, and consolidated international shipping | Open standard adapter (`ConsolidationHubAdapter`); managed China-to-Global consolidation hubs (e.g., Xelectbuy reference rail) |

Upgrading a vendor (such as JLCPCB/JLC3DP or PCBWay) from `ORDER_PACK` to `DIRECT_API` is an adapter-internal switch requiring zero upstream workflow changes.

---

## 3. Developer-Friendly 1-Piece Manufacturing Matrix

| Category | China 1-Piece Ecosystem | Global 1-Piece Ecosystem | Integration Strategy |
| :--- | :--- | :--- | :--- |
| **PCB + SMT** | JLCPCB, PCBWay, HQPCB | MacroFab, OSH Park, AISLER | `DIRECT_API` (MacroFab; JLCPCB/PCBWay upon partner approval) + `ORDER_PACK` (immediate KiCad/Gerber/BOM/CPL export) |
| **3D Printing / CNC / Sheet Metal** | JLC3DP, JLC CNC & Sheet Metal, WeNext, PCBWay | Craftcloud v5, SendCutSend, Xometry | `DIRECT_API` (Craftcloud v5, Xometry) + `ORDER_PACK` (JLC3DP/CNC, SendCutSend) |
| **Electronic Parts (MOQ 1)** | LCSC (native `Cxxxxxx` SMT catalog) | DigiKey v4, Mouser | `DIRECT_API` immediately for DigiKey v4 & Mouser; LCSC via `ORDER_PACK` -> `DIRECT_API` |
| **Mechanical Hardware (MOQ 1)** | JLCFA, MISUMI China, Yiheda | McMaster-Carr, MISUMI USA | `ORDER_PACK` BOM + STEP model reference |

---

## 4. Human-in-the-Loop Dispatch (`RWC-WO v1`)

### 4.1 Four Human Execution Tiers
- **`H0_owner` (Founder / Lab Owner, \$0)**: Instant webhook notification (Feishu/Telegram/Email) with a single-use mobile web link showing exact instructions, Challenge Nonce, photo upload, and caliper inputs.
- **`H1_trusted` (Vetted Local Workshop / Warehouse Hub)**: Pre-approved makers, university labs, or consolidation hub staff executing standardized receiving, kitting, caliper/A4-mat photography, and light assembly under direct settlement.
- **`H2_node_pool` (Verified RWC Community Maker Nodes)**: Open-source RWC users who pass an objective calibration print check and opt in with city, verified tools (`printer.fdm_pla`, `tool.caliper_0.01mm`, `tool.soldering_iron`), rates, and historical acceptance score.
- **`H3_factory_api` (Factory Human-Machine Hybrids)**: Professional bureaus (SMT engineers, CNC machinists) accessed through factory APIs or `ORDER_PACK` submissions.

### 4.2 Five Mandatory Protocol Safeguards
1. **Anti-Spoof Objective Verification (`verification_challenge`)**: Every human Work Order binds a unique Challenge Nonce (e.g., `WO-004 / 7F2A`) photographed alongside the physical part and caliper display (plus optional 5s rotation video or live device boot telemetry hash). Self-attestation alone never certifies a Work Order.
2. **Two-Phase Escrow Budget Lock (`settlement`)**: Reuses `rwc_soul.py` two-phase reservation (`reserve` -> `commit` / `release`). Agents operate strictly within capped escrow sub-accounts (`single_tx_limit`, `daily_limit`, owner approval threshold).
3. **Address & Privacy Isolation**: Personal residential addresses are isolated behind parcel lockers, mail-forwarding hubs, or direct factory-to-hub drop-shipping.
4. **Deterministic Physical Safety & Legal Gate**: Enforced in code at the API gateway — rejects work orders involving uncertified mains AC (>48V DC), hazardous chemicals, pressurized vessels, or restricted items regardless of prompt text.
5. **Asynchronous Timeout & Retry Semantics**: Every Work Order carries `claim_ttl_s`, `due_at`, and dispute hold windows so abandoned tasks auto-requeue cleanly and update node reliability scores.

### 4.3 Forward-Compatible Work-Order Schema Extensions
To evolve smoothly from Stage 1 (`H0` Magic Link) to Stage 3 (Verified Maker Pool + Hubs) without schema breaks, `RWC-WO v1` reserves four structured blocks:

```json
{
  "executor_tier": "H0_owner",
  "required_capabilities": ["tool.caliper_0.01mm", "camera.macro_photo"],
  "verification_challenge": {
    "nonce": "WO-20261227-001/7F2A",
    "required_evidence": ["caliper_display_with_nonce", "top_and_side_photo"]
  },
  "settlement": {
    "tx_id": null,
    "bounty": "0.00",
    "currency": "USD",
    "claim_ttl_s": 1800,
    "due_at": null
  }
}
```

---

## 5. China-to-Global Consolidation & Pre-Export QC Hub (`CONSOLIDATION_HUB`)

Single-piece hardware prototyping in China (JLCPCB/JLC3DP/LCSC/1688/FA) offers 30%–60% lower unit costs than overseas fabrication, yet overseas developers and AI agents face RMB payment walls, multiplied DHL fees across separate suppliers, and zero pre-export inspection.

The open `ConsolidationHubAdapter` solves this in four deterministic steps:
1. **Multi-Vendor Domestic Routing**: Split BOM sub-orders ship via low-cost domestic courier to one China hub address.
2. **Standardized Hub QC (Zero Specialized Electronics Repair Required)**: Hub operators count items and photograph parts on a calibrated A4 ArUco mat with the Challenge Nonce; defective prints/PCBs are replaced domestically within 48 hours before international export.
3. **Mandatory Customs & Hazmat Tagging**: Every line item carries `has_battery`, `has_magnet`, `has_rf`, and `hs_code` so the logistics router separates general cargo from battery/magnet/RF special lines cleanly.
4. **Consolidated Global Dispatch**: All verified parts ship as one kitted parcel with unified tracking synced back to the RWC runtime.

**Open-Standard Boundary**: The `ConsolidationHubAdapter` interface in RWC remains vendor-neutral and Apache-2.0/MIT open source; managed providers (such as Xelectbuy as the first reference China-to-Global fulfillment rail) plug in via standard credentials without locking the core protocol.

---

## 6. Open-Core API Boundary: Free Forever vs. Paid Managed Services

| Tier | Scope | Pricing Model |
| :--- | :--- | :--- |
| **L0 — Open Protocol & Local Core** | `RWC-WO` / `RWC-Fab` OpenAPI & MCP specs, Soul M0–M3 runtime, RWC Harness UI, local printer/swarm/edge drivers, local A4 ArUco CV metrology | **Free forever (Open Source)** |
| **L1 — BYOK Direct Connectors** | User-supplied DigiKey, Mouser, Craftcloud, MacroFab, JLCPCB/PCBWay keys and self-hosted H0/H1 webhooks | **Free forever (\$0 platform markup)** |
| **L2 — Cloud Sandbox Quota** | Mock quotes, offline DFM validation, sandbox escrow testing, starter monthly quota (no card required) | **Free tier** |
| **L3 — Managed World-Factory Gateway** | Single `RWC_API_KEY` + unified balance across global & China 1-piece factories, cross-currency billing, unified DFM pre-flight | **Factory cost pass-through + 5%–10% routing fee** (or partner margin share) |
| **L4 — Managed Human Escrow & Hub QC** | Verified H1/H2 maker matching, escrow settlement, Challenge-Nonce vision verification, China-to-Global hub kitting & export compliance | **Bounty/shipping pass-through + 10%–15% escrow & verification fee** |
| **L5 — Hosted Cloud Compute & Team SaaS** | Headless cloud CAD/DFM/slicing, cloud metrology API, managed multi-site `rwc-edge` relay, team RBAC & audit logs | **Metered per job (\$0.01–\$0.05) or Pro/Team subscription (\$29–\$99/mo)** |
| **L6 — Enterprise Private Factories** | Private EMS/ERP factory integration, custom SLA, compliance & insurance | **Custom enterprise contract** |

---

## 7. Phased Rollout

1. **Phase 1 (Immediate)**: Complete clean RWC Harness branding (PR `#168`) and ratify this specification.
2. **Phase 2 (`rwc-fab-api v0.1`, PR `#169`)**: Ship unified `rwc_fab` MCP + 4 initial adapters (`bambu_local`, `jlc_ecosystem` `ORDER_PACK` + DFM checks, `digikey_mouser` `DIRECT_API`, and `human_wo` H0 mobile magic-link page).
3. **Phase 3 (First End-to-End Electromechanical Node)**: Execute one real minimal hardware loop (`RWC Node-0`: printed enclosure + custom/open PCB + servo/sensor) across local print, factory quote/order pack, and human metrology settlement.
4. **Phase 4 (Hub & Managed Gateway)**: Connect reference China-to-Global `CONSOLIDATION_HUB` QC + shipping tracking, onboard initial H1/H2 verified maker nodes, and open managed gateway billing.
