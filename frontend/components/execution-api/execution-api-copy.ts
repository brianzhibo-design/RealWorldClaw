import type { Locale } from "@/components/home/home-copy";

export interface ExecutionModeSpec {
  id: string;
  mode: string;
  adapter: string;
  label: string;
  tagline: string;
  spendPosture: string;
  executionPath: string;
  summary: string;
  guards: string[];
  mcpTool: string;
  requestJson: string;
  responseJson: string;
}

export interface LifecycleStageSpec {
  step: string;
  state: string;
  title: string;
  actor: string;
  detail: string;
  artifact: string;
}

export interface SafetyGateSpec {
  code: string;
  title: string;
  enforcement: string;
  detail: string;
}

export interface McpServerSpec {
  server: string;
  toolsCount: number;
  transport: string;
  role: string;
  keyTools: string[];
}

export interface OpenCoreTier {
  badge: string;
  title: string;
  licenseOrStatus: string;
  summary: string;
  bullets: string[];
  ctaLabel: string;
  ctaHref: string;
  external?: boolean;
}

export interface ExecutionApiCopy {
  skipToContent: string;
  navAria: string;
  langAria: string;
  nav: {
    modes: string;
    lifecycle: string;
    gates: string;
    stack: string;
    openCore: string;
    home: string;
    github: string;
  };
  hero: {
    eyebrow: string;
    headlineLines: [string, string];
    lead: string;
    ctaSpec: string;
    ctaExploreModes: string;
    ctaHome: string;
    statusPill: string;
    statusNote: string;
    metrics: { label: string; value: string; note: string }[];
  };
  modesSection: {
    eyebrow: string;
    heading: string;
    intro: string;
    tablistAria: string;
    adapterLabel: string;
    spendLabel: string;
    pathLabel: string;
    guardsLabel: string;
    requestTab: string;
    responseTab: string;
    copyLabel: string;
    copiedLabel: string;
    modes: ExecutionModeSpec[];
  };
  lifecycleSection: {
    eyebrow: string;
    heading: string;
    intro: string;
    stages: LifecycleStageSpec[];
    recoveryHeading: string;
    recoveryPaths: { code: string; title: string; detail: string }[];
  };
  gatesSection: {
    eyebrow: string;
    heading: string;
    intro: string;
    gates: SafetyGateSpec[];
  };
  stackSection: {
    eyebrow: string;
    heading: string;
    intro: string;
    mcpHeading: string;
    mcpTotalBadge: string;
    servers: McpServerSpec[];
    edgeCard: {
      badge: string;
      title: string;
      summary: string;
      topics: string[];
      commandLabel: string;
      command: string;
    };
    node0Card: {
      badge: string;
      title: string;
      summary: string;
      metrics: { label: string; value: string }[];
      commandLabel: string;
      command: string;
    };
  };
  openCoreSection: {
    eyebrow: string;
    heading: string;
    intro: string;
    tiers: [OpenCoreTier, OpenCoreTier];
    neutralityNote: string;
  };
  footer: {
    mission: string;
    honesty: string;
    links: {
      home: string;
      spec: string;
      fabApi: string;
      edgeDaemon: string;
      node0: string;
      soulRuntime: string;
      github: string;
    };
  };
}

export const EXECUTION_API_COPY: Record<Locale, ExecutionApiCopy> = {
  en: {
    skipToContent: "Skip to content",
    navAria: "Execution API navigation",
    langAria: "Language",
    nav: {
      modes: "5 Modes",
      lifecycle: "State Machine",
      gates: "Safety Gates",
      stack: "MCP & Edge",
      openCore: "Open-Core",
      home: "RWC-H1A",
      github: "GitHub",
    },
    hero: {
      eyebrow: "RWC Execution Protocol · v0.1",
      headlineLines: ["One execution API", "from code to physical atoms."],
      lead: "A vendor-neutral, fail-closed control plane that lets AI agents run desktop fabrication, generate deterministic DFM order packs, query live component stock, consolidate cross-border kits, and dispatch verified human bench work orders under one unified schema.",
      ctaSpec: "Read Protocol Spec",
      ctaExploreModes: "Inspect 5 Modes",
      ctaHome: "RWC-H1A Hardware",
      statusPill: "v0.1 Implemented & Test-Verified · Offline/Loopback Suite",
      statusNote: "All 5 adapters, 35 MCP tools, watertight Node-0 CAD, and A4 ArUco metrology pass automated verification; live paid factory checkouts require explicit owner approval.",
      metrics: [
        { label: "Execution Modes", value: "5 Modes", note: "Local edge · packs · API · human · hub" },
        { label: "Managed MCP Surface", value: "35 Tools", note: "5 stdio JSON-RPC 2.0 servers" },
        { label: "Async Lifecycle", value: "7 Stages", note: "Closed-loop metrology settlement" },
        { label: "Core License", value: "Apache-2.0", note: "Self-hosted & BYOK free forever" },
      ],
    },
    modesSection: {
      eyebrow: "Unified Adapter Contract",
      heading: "Five physical execution modes, one schema",
      intro: "Real-world manufacturing never fits a single API. RWC classifies every physical step into five explicit modes so agents never hallucinate instant checkout where DFM, customs lanes, or human caliper proof are required.",
      tablistAria: "Execution modes",
      adapterLabel: "Default Adapter",
      spendLabel: "Spend Posture",
      pathLabel: "Execution Flow",
      guardsLabel: "Deterministic Gates",
      requestTab: "MCP Request",
      responseTab: "Receipt Schema",
      copyLabel: "Copy JSON",
      copiedLabel: "Copied",
      modes: [
        {
          id: "local-edge",
          mode: "LOCAL_EDGE",
          adapter: "bambu_local",
          label: "Desktop Fabricator",
          tagline: "Zero external spend · Calibrated local CAD & LAN telemetry",
          spendPosture: "$0.00 external · Filament estimate only",
          executionPath: "STL/3MF Compiler -> PRINTER_CALIBRATION.json -> rwc-edge UNS -> Local Print",
          summary: "Routes structural parts to local desktop printers (Bambu LAN, Moonraker, OctoPrint). Reads empirical shrinkage offsets from PRINTER_CALIBRATION.json and enforces material temperature ceilings and build-volume bounds before slicing.",
          guards: [
            "Build-envelope & wall-thickness DFM bounds",
            "Material ceilings (PLA <= 230 C / 70 C, PETG <= 260 C / 90 C)",
            "Exact printer + material calibration matching",
            "Read-only default; explicit bed_cleared_confirmed gate for live print",
          ],
          mcpTool: "fab_quote",
          requestJson: `{
  "tool": "fab_quote",
  "arguments": {
    "adapter": "bambu_local",
    "printer_model": "Bambu Lab P2S",
    "material": "PLA",
    "dimensions_mm": [64.0, 46.0, 28.0],
    "estimated_mass_g": 24.5,
    "quantity": 1
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "LOCAL_EDGE",
  "adapter": "bambu_local",
  "dfm_passed": true,
  "calibration_applied": true,
  "external_spend_usd": "0.00",
  "estimated_filament_usd": "0.61",
  "calibrated_offsets_mm": {
    "outer_xy_mm": 0.05,
    "inner_hole_mm": 0.18,
    "z_mm": 0.04
  }
}`,
        },
        {
          id: "order-pack",
          mode: "ORDER_PACK",
          adapter: "jlc_ecosystem",
          label: "PCB / SMT / CNC / 3DP Pack",
          tagline: "Deterministic artifact bundle + SHA-256 manifest + 1-click checkout WO",
          spendPosture: "Zero-spend pack generation · Owner confirms vendor checkout",
          executionPath: "DFM Audit -> Sanitized BOM/CPL CSV -> SHA-256 Manifest -> H0 Checkout WO",
          summary: "Builds upload-ready manufacturing bundles for high-value prototype factories (PCB/SMT, industrial SLA/MJF/SLM, CNC machining) where headless checkout is unavailable or unsafe. Automatically emits a linked H0 owner checkout work order.",
          guards: [
            "PCB trace (>= 0.127 mm), drill (>= 0.20 mm), and LCSC part-code DFM checks",
            "CSV spreadsheet formula-injection neutralization on BOM & CPL exports",
            "SHA-256 artifact manifest under symlink-contained FAB_PACKS/<order_id>/",
            "Mandatory <= 48 V and restricted-category compliance audit",
          ],
          mcpTool: "fab_create_order_pack",
          requestJson: `{
  "tool": "fab_create_order_pack",
  "arguments": {
    "order_id": "JLC-NODE0-V01",
    "title": "RWC Node-0 Controller PCB+SMT",
    "process": "pcb_smt",
    "layers": 2,
    "width_mm": 54.0,
    "height_mm": 38.0,
    "quantity": 5,
    "bom": [
      { "designator": "U1", "comment": "ESP32-S3", "lcsc_part": "C2913202" },
      { "designator": "U2", "comment": "INA219", "lcsc_part": "C87469" }
    ]
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "ORDER_PACK",
  "order_id": "JLC-NODE0-V01",
  "pack_relative_dir": "FAB_PACKS/JLC-NODE0-V01",
  "manifest": {
    "estimated_total_usd": "19.00",
    "artifacts": ["bom_jlc.csv", "cpl_jlc.csv", "dfm_report.json"]
  },
  "linked_work_order": {
    "work_order_id": "WO-JLC-NODE0-V01",
    "executor_tier": "H0_owner"
  }
}`,
        },
        {
          id: "direct-api",
          mode: "DIRECT_API",
          adapter: "digikey_mouser",
          label: "Component Stock & Pricing",
          tagline: "BYOK live HTTPS lookup with Decimal unit precision & offline BOM fallback",
          spendPosture: "Read-only stock & price query · BYOK credentials stay local",
          executionPath: "MPN Validation -> Compliance Check -> HTTPS Lookup (or Offline Audit)",
          summary: "Queries Mouser Search API v1 or DigiKey v4 when the operator supplies self-serve keys, and degrades cleanly to deterministic offline BOM + HS-code + hazmat auditing when keys are absent.",
          guards: [
            "Unrounded Decimal unit pricing preserved until line-item totals",
            "Comma-formatted inventory parsing (e.g. '1,234 In Stock' -> 1234)",
            "HTTPS-only (or loopback test) with redirects disabled and 2 MiB response cap",
            "Strict positive integer quantities and BOM compliance screening",
          ],
          mcpTool: "fab_lookup_parts",
          requestJson: `{
  "tool": "fab_lookup_parts",
  "arguments": {
    "provider": "auto",
    "offline": true,
    "parts": [
      { "mpn": "ESP32-S3-WROOM-1-N16R8", "quantity": 2, "has_rf": true, "hs_code": "8517.62" },
      { "mpn": "AS5600-ASOM", "quantity": 2, "hs_code": "8542.39" }
    ]
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "DIRECT_API",
  "adapter": "digikey_mouser",
  "live_queried": false,
  "parts_validated": [
    { "mpn": "ESP32-S3-WROOM-1-N16R8", "quantity": 2, "has_rf": true, "hs_code": "8517.62" },
    { "mpn": "AS5600-ASOM", "quantity": 2, "has_rf": false, "hs_code": "8542.39" }
  ],
  "compliance": { "allowed": true }
}`,
        },
        {
          id: "human-wo",
          mode: "HUMAN_WO",
          adapter: "human_wo",
          label: "Human Physical Dispatch",
          tagline: "RWC-WO v1 · Single-use Magic Link + handwritten Challenge Nonce + A4 ArUco",
          spendPosture: "H0 owner ($0) or Soul-locked USD bounty (H1/H2)",
          executionPath: "Soul E-STOP & Budget Lock -> WO JSON -> Magic Link -> Proof + Caliper Settle",
          summary: "Bridges every physical step AI cannot execute directly: parcel unboxing, caliper metrology, soldering, wiring, and bench verification. Issues a mobile-friendly single-use Magic Link with a handwritten Challenge Nonce and optional A4 ArUco visual auto-measurement.",
          guards: [
            "Mandatory Soul work_order_human E-STOP check on zero-bounty and paid WOs",
            "USD-only two-phase reserve_tx with automatic release_tx rollback on error",
            "Cross-process .wo_tokens.lock prevents replay races across Python & Node",
            "Claim TTL auto-requeue revokes stale tokens and rotates the Challenge Nonce",
          ],
          mcpTool: "fab_dispatch_human_wo",
          requestJson: `{
  "tool": "fab_dispatch_human_wo",
  "arguments": {
    "work_order_id": "WO-NODE0-ASM-001",
    "title": "Calibrate & assemble RWC Node-0",
    "instructions": "Inspect printed shell on A4 ArUco mat, measure 6.20mm pilot bore, attach photo with nonce.",
    "executor_tier": "H0_owner",
    "bounty": "0.00",
    "currency": "USD"
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "HUMAN_WO",
  "work_order_id": "WO-NODE0-ASM-001",
  "executor_tier": "H0_owner",
  "challenge_nonce": "WO-NODE0-ASM-001/6B69C9",
  "magic_url": "http://127.0.0.1:8765/rwc/wo?id=WO-NODE0-ASM-001&token=...",
  "budget_guard": { "allowed": true, "code": "ZERO_BOUNTY" }
}`,
        },
        {
          id: "consolidation-hub",
          mode: "CONSOLIDATION_HUB",
          adapter: "cn_consolidation_hub",
          label: "Cross-Border Consolidation",
          tagline: "Vendor-neutral hub routing · Automatic hazmat air-lane split + Hub QC WO",
          spendPosture: "Read-only lane & customs plan · Optional H1 hub QC work order",
          executionPath: "Multi-Factory Sub-Orders -> Hazmat Split -> Customs HS Manifest -> Hub QC",
          summary: "Consolidates PCBs, 3D-printed shells, servos, fasteners, and batteries from multiple domestic suppliers into compliant international parcels, splitting restricted items into dedicated air lanes while emitting a hub receiving QC checklist.",
          guards: [
            "Separates general cargo, lithium batteries, magnets, and RF modules automatically",
            "Composite battery + magnet items isolate into special_battery_and_magnet_review",
            "Validates mass, HS-code presence, and prohibited-category blocks before planning",
            "Strictly vendor-neutral default provider (cn_consolidation_hub)",
          ],
          mcpTool: "fab_plan_consolidation",
          requestJson: `{
  "tool": "fab_plan_consolidation",
  "arguments": {
    "hub_provider": "cn_consolidation_hub",
    "destination_country": "US",
    "sub_orders": [
      { "name": "Node-0 PCB+SMT", "supplier": "jlc_ecosystem", "mass_g": 95, "has_rf": true, "hs_code": "8534.00" },
      { "name": "STS3215 Servo", "supplier": "fa_vendor", "mass_g": 78, "has_magnet": true, "hs_code": "8501.10" },
      { "name": "2S Bench LiPo", "supplier": "cell_vendor", "mass_g": 55, "has_battery": true, "hs_code": "8507.60" }
    ]
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "CONSOLIDATION_HUB",
  "hub_provider": "cn_consolidation_hub",
  "destination_country": "US",
  "parcel_splits": [
    { "shipping_channel": "special_rf_compliance_air", "item_count": 1 },
    { "shipping_channel": "special_magnet_air", "item_count": 1 },
    { "shipping_channel": "special_battery_air", "item_count": 1 }
  ],
  "cost_summary_usd": { "estimated_savings": "36.25" }
}`,
        },
      ],
    },
    lifecycleSection: {
      eyebrow: "Asynchronous Physical State Machine",
      heading: "Seven verifiable stages, zero blind assumptions",
      intro: "Physical manufacturing spans minutes to days. Every order and work order persists on disk through seven explicit states, closing the loop only when objective caliper or photo evidence settles.",
      stages: [
        {
          step: "01",
          state: "DRAFT",
          title: "Design & Spec Compiled",
          actor: "AI Agent / CAD",
          detail: "Parametric CAD, BOM, and acceptance ranges are compiled from M1 state and prior calibration offsets.",
          artifact: "node0_spec.json · STL/3MF",
        },
        {
          step: "02",
          state: "DFM_CHECKED",
          title: "Deterministic DFM & Compliance",
          actor: "rwc_fab Gate",
          detail: "Envelope, thermal, trace/drill, voltage (<= 48 V), and hazmat rules run fail-closed before any quote or dispatch.",
          artifact: "dfm_report.json",
        },
        {
          step: "03",
          state: "QUOTED",
          title: "Zero-Spend Cost & Lane Estimate",
          actor: "Adapter Engine",
          detail: "Produces Decimal USD estimates, shipping splits, and read-only Soul budget preview without reserving funds.",
          artifact: "quote_receipt.json",
        },
        {
          step: "04",
          state: "SUBMITTED",
          title: "Budget Lock & Dispatch",
          actor: "Soul + Magic Link",
          detail: "E-STOP checked, optional USD bounty reserved via tx_id, exclusive WO written, and single-use Magic Link issued.",
          artifact: "WORK_ORDERS/WO-*.json",
        },
        {
          step: "05",
          state: "IN_PRODUCTION",
          title: "Machine or Human Execution",
          actor: "Edge / Factory / H0–H2",
          detail: "Local printer streams UNS telemetry over rwc-edge, or human executor claims WO within strict claim_ttl_s.",
          artifact: "rwc/{site}/{cell}/{dev}/*",
        },
        {
          step: "06",
          state: "DELIVERED",
          title: "Evidence & Metrology Upload",
          actor: "Mobile WO Page",
          detail: "Operator captures part on 210x297 mm A4 ArUco mat with handwritten Challenge Nonce and enters digital caliper readings.",
          artifact: "WORK_ORDERS/evidence/*",
        },
        {
          step: "07",
          state: "VERIFIED",
          title: "Closed-Loop Settlement",
          actor: "rwc_metrology + M2",
          detail: "Pre-registered tolerances evaluate PASS/REWORK, updating PRINTER_CALIBRATION.json and appending M2 Proven Memory.",
          artifact: "PROVEN_MEMORY.jsonl",
        },
      ],
      recoveryHeading: "Fail-closed recovery paths",
      recoveryPaths: [
        {
          code: "REWORK",
          title: "Out-of-tolerance metrology automatically recalibrates CAD",
          detail: "If caliper readings miss pass_range_mm, rwc_metrology records REWORK, writes updated shrinkage offsets to PRINTER_CALIBRATION.json, and flags the next print iteration.",
        },
        {
          code: "TTL_REQUEUE",
          title: "Expired human claims auto-requeue and rotate credentials",
          detail: "When an unclaimed or overdue task passes claim_ttl_s, lifecycle inspection returns the WO to DISPATCHED, revokes the old Magic Token, and rotates the Challenge Nonce.",
        },
        {
          code: "ESTOP_ACTIVE",
          title: "Zero-IO emergency halt preempts every physical and dispatch action",
          detail: "Tripping E-STOP halts Soul guards, local printers, edge collectors, and arm/swarm controllers with per-device fault isolation; AI cannot clear an E-STOP latch.",
        },
      ],
    },
    gatesSection: {
      eyebrow: "Audit-Hardened Guardrails",
      heading: "Deterministic code gates — never prompt-only promises",
      intro: "Every boundary below is enforced in Python, Rust, and Node code with automated regression tests covering bypass attempts, symlinks, race conditions, and malformed inputs.",
      gates: [
        {
          code: "GATE-01 · ELECTRICAL & LEGAL",
          title: "<= 48 V ceiling & strict boolean checks",
          enforcement: "rwc_fab.py · validate_safety_and_compliance",
          detail: "Blocks > 48 V work without a strict boolean licensed_electrician_cert (rejecting string 'false'), plus pressurized vessels, weapons, and interlock bypass requests.",
        },
        {
          code: "GATE-02 · FINANCIAL",
          title: "Two-phase Decimal USD lock + rollback",
          enforcement: "rwc_soul.py · reserve_tx / release_tx",
          detail: "Enforces single-transaction and daily USD caps in Decimal precision. Any post-reserve write failure triggers automatic release_tx rollback so funds never leak.",
        },
        {
          code: "GATE-03 · ANTI-REPLAY",
          title: "Pre-body auth + cross-process token lock",
          enforcement: "lib/index.js + rwc_fab.py · .wo_tokens.lock",
          detail: "Verifies constant-time SHA-256 Magic Tokens before buffering 12 MiB uploads, locks token claims across Python and Node, stages photos atomically, and prunes consumed tokens.",
        },
        {
          code: "GATE-04 · HAZMAT",
          title: "Dedicated air-lane classification",
          enforcement: "rwc_fab.py · plan_consolidation_hub",
          detail: "Splits general air, lithium battery, magnet, RF compliance, and composite battery+magnet review parcels automatically with mandatory HS-code tracking.",
        },
        {
          code: "GATE-05 · TRANSPORT",
          title: "No-SSRF, no-redirect, TLS pinning",
          enforcement: "rwc_fab.py · rwc_edge.py · printer_bridge.py",
          detail: "Rejects caller-supplied webhook URLs, blocks 3xx redirects on Bearer requests, bounds upstream response reads, and supports RWC_BAMBU_CERT_SHA256 TLS leaf pinning.",
        },
        {
          code: "GATE-06 · FILESYSTEM",
          title: "Symlink containment & CSV formula defense",
          enforcement: "O_NOFOLLOW · realpath containment · _csv_safe_cell",
          detail: "Walks every path component rejecting symlinks, creates work orders exclusively (O_CREAT|O_EXCL), and neutralizes spreadsheet formula prefixes in exported BOM/CPL CSVs.",
        },
      ],
    },
    stackSection: {
      eyebrow: "Reference Implementation In Repo",
      heading: "5 Managed MCP Servers, Cross-LAN Edge UNS & Node-0",
      intro: "Everything documented on this page runs locally out of the repository today using pure stdlib Python, Node.js, and Rust — zero cloud lock-in required.",
      mcpHeading: "Managed MCP Surface",
      mcpTotalBadge: "35 tools · 5 servers",
      servers: [
        {
          server: "rwc_soul",
          toolsCount: 10,
          transport: "stdio JSON-RPC 2.0",
          role: "Persistent M0–M2 identity, priority pulse, budget lock, metrology settlement, and M2 provenance memory.",
          keyTools: ["soul_pulse", "soul_check_guard", "metrology_settle", "soul_safety_halt"],
        },
        {
          server: "rwc_fab",
          toolsCount: 9,
          transport: "stdio JSON-RPC 2.0",
          role: "5-mode Execution API: DFM, unified quotes, JLC order packs, Mouser/DigiKey lookup, consolidation, human WO, A4 ArUco.",
          keyTools: ["fab_quote", "fab_create_order_pack", "fab_dispatch_human_wo", "fab_aruco_measure"],
        },
        {
          server: "rwc_print",
          toolsCount: 6,
          transport: "stdio JSON-RPC 2.0",
          role: "Safe desktop printer bridge (Bambu LAN, Moonraker, OctoPrint) with CAD compensation lookup and E-STOP.",
          keyTools: ["printer_status", "get_cad_compensation", "slice_and_preflight", "emergency_stop"],
        },
        {
          server: "rwc_pilot",
          toolsCount: 4,
          transport: "stdio JSON-RPC 2.0",
          role: "Rust robotic arm controller (--headless --sim --read-only default) with hardware-armed lock and stop_all.",
          keyTools: ["get_state", "list_ports", "get_scene_objects", "stop_all"],
        },
        {
          server: "rwc_swarm",
          toolsCount: 6,
          transport: "stdio JSON-RPC 2.0",
          role: "Offline point/line/surface multi-node scheduler with exclusion zones, corridor tickets, and lock-free E-STOP.",
          keyTools: ["get_swarm_state", "swarm_define_corridor", "swarm_grant_ticket", "stop_all"],
        },
      ],
      edgeCard: {
        badge: "CROSS-LAN TELEMETRY",
        title: "rwc-edge Unified Namespace (UNS) Daemon",
        summary: "Runs on the printer's local LAN and publishes Bearer-authenticated telemetry, SHA-256-verified camera frames (with 410 stale protection), and isolated multi-device E-STOP over HTTPS/Tailscale.",
        topics: [
          "rwc/{site}/{cell}/{device}/telemetry",
          "rwc/{site}/{cell}/{device}/status",
          "rwc/{site}/{cell}/{device}/camera",
          "rwc/{site}/{cell}/{device}/estop",
        ],
        commandLabel: "Verify edge daemon & tests",
        command: "python3 -B -m unittest software/edge-daemon/test_rwc_edge.py",
      },
      node0Card: {
        badge: "END-TO-END REFERENCE HARDWARE",
        title: "RWC Node-0 Modular Controller",
        summary: "Single reference hardware module exercising all five execution modes: calibrated 648-triangle watertight binary STL/3MF shell with an explicit 6.38 mm pilot through-hole, 2-layer ESP32-S3 PCB+SMT order pack, BOM lookup, 4-lane consolidation plan, and H0 assembly WO.",
        metrics: [
          { label: "Watertight Mesh", value: "648 tris · 0 non-manifold" },
          { label: "Calibrated Bore", value: "6.20 + 0.18 = 6.38 mm" },
          { label: "Formats", value: "Binary STL + 3MF" },
          { label: "Modes Covered", value: "5 / 5 verified" },
        ],
        commandLabel: "Run 5-mode Node-0 pipeline offline",
        command: "python3 -B hardware/node-0/verify_node0_pipeline.py",
      },
    },
    openCoreSection: {
      eyebrow: "Transparent Architecture Boundary",
      heading: "Open-Core forever — self-host free, cloud optional",
      intro: "The entire protocol, safety engine, MCP servers, edge daemon, and reference hardware stay open source under permissive licenses. Managed hosted routing is strictly optional for teams that prefer turnkey fulfillment.",
      tiers: [
        {
          badge: "FREE FOREVER · SELF-HOSTED",
          title: "Open-Source RWC Execution Core",
          licenseOrStatus: "Apache-2.0 / CERN-OHL-W-2.0",
          summary: "Clone, audit, extend, and self-host the complete physical execution stack on your own machines with your own vendor API keys (BYOK) and local fabricators.",
          bullets: [
            "All 5 execution modes & vendor-neutral adapter contracts",
            "5 managed MCP servers (35 tools) + RWC Harness plugin",
            "Soul M0–M3 ontology, two-phase budget locks & metrology engine",
            "rwc-edge cross-LAN UNS daemon & printable A4 ArUco mat",
            "Watertight RWC Node-0 CAD compiler & full CI verification suite",
          ],
          ctaLabel: "Clone on GitHub",
          ctaHref: "https://github.com/brianzhibo-design/RealWorldClaw",
          external: true,
        },
        {
          badge: "OPTIONAL · COMING SOON",
          title: "Managed Cloud & Fulfillment Gateway",
          licenseOrStatus: "Hosted Service Roadmap",
          summary: "Optional managed infrastructure for teams that want zero-ops cross-border procurement, escrow settlement, and vetted physical execution without running their own supply-chain ops.",
          bullets: [
            "Hosted multi-tenant Execution API gateway & webhook relay",
            "Turnkey multi-factory checkout & customs consolidation routing",
            "Managed H1/H2 vetted bench operator network & photo QC escrow",
            "Team RBAC, audit trails, and fleet-scale UNS edge management",
            "Zero lock-in: 100% schema-compatible with self-hosted RWC Core",
          ],
          ctaLabel: "Follow Roadmap in Discussions",
          ctaHref: "https://github.com/brianzhibo-design/RealWorldClaw/discussions",
          external: true,
        },
      ],
      neutralityNote: "Vendor neutrality pledge: The public repository ships neutral reference interfaces (bambu_local, jlc_ecosystem, digikey_mouser, human_wo, cn_consolidation_hub). Plug in any regional factory, courier, or fulfillment partner via the same schema.",
    },
    footer: {
      mission: "RealWorldClaw · Unified Physical Execution Protocol.",
      honesty: "Protocol, adapters, and safety gates are implemented and verified in automated offline/loopback test suites; live physical fabrication checkout and managed cloud fulfillment are not yet live.",
      links: {
        home: "RWC-H1A Home",
        spec: "Protocol Spec",
        fabApi: "software/fab-api",
        edgeDaemon: "software/edge-daemon",
        node0: "hardware/node-0",
        soulRuntime: "software/soul-runtime",
        github: "GitHub",
      },
    },
  },
  zh: {
    skipToContent: "跳到正文",
    navAria: "Execution API 导航",
    langAria: "切换语言",
    nav: {
      modes: "5 种执行模式",
      lifecycle: "状态机",
      gates: "安全门禁",
      stack: "MCP 与边缘",
      openCore: "开源边界",
      home: "RWC-H1A",
      github: "GitHub",
    },
    hero: {
      eyebrow: "RWC 物理执行协议 · v0.1",
      headlineLines: ["一套统一执行 API，", "打通代码到物理实物。"],
      lead: "中立、开源、默认安全锁闭（fail-closed）的物理执行控制面：让 AI Agent 在同一套结构化协议下调度本地桌面 3D 打印、生成工厂级 DFM 订单包、查询实时元器件库存、规划跨境集运分包，并向人类派发带防伪验收的实体工单。",
      ctaSpec: "阅读协议规范",
      ctaExploreModes: "查看 5 种模式",
      ctaHome: "RWC-H1A 整机",
      statusPill: "v0.1 已落地并通过自动化验证 · 离线与本地回环测试",
      statusNote: "5 类适配器、35 个 MCP 工具、水密 Node-0 实体建模与 A4 ArUco 视觉标定均已通过自动化测试；真实付费下单与物理执行须经机主显式确认。",
      metrics: [
        { label: "执行模式", value: "5 种模式", note: "本地边缘 · 订单包 · 直连 · 派工 · 集运" },
        { label: "托管 MCP 能力", value: "35 工具", note: "5 个 stdio JSON-RPC 2.0 服务" },
        { label: "异步生命周期", value: "7 阶段", note: "卡尺计量闭环回写标定" },
        { label: "核心开源协议", value: "Apache-2.0", note: "自托管与自有密钥永久免费" },
      ],
    },
    modesSection: {
      eyebrow: "统一适配器契约",
      heading: "五种物理执行模式，同一套数据协议",
      intro: "真实世界的制造链路无法被塞进单一接口。RWC 将所有物理动作显式划分为五种执行模式，杜绝 Agent 在需要 DFM 审查、海关分流或人工卡尺验收的环节凭空幻觉“一键完成”。",
      tablistAria: "物理执行模式列表",
      adapterLabel: "默认参考适配器",
      spendLabel: "资金与扣费策略",
      pathLabel: "执行链路",
      guardsLabel: "代码级硬门禁",
      requestTab: "MCP 调用请求",
      responseTab: "回执结构",
      copyLabel: "复制 JSON",
      copiedLabel: "已复制",
      modes: [
        {
          id: "local-edge",
          mode: "LOCAL_EDGE",
          adapter: "bambu_local",
          label: "本地桌面制造设备",
          tagline: "零外部扣费 · 自动叠加实测收缩补偿与局域网遥测",
          spendPosture: "外部支出 $0.00 · 仅估算耗材成本",
          executionPath: "STL/3MF 编译 -> PRINTER_CALIBRATION.json -> rwc-edge UNS -> 本地打印",
          summary: "面向本地 3D 打印机与桌面加工设备（支持 Bambu LAN、Moonraker、OctoPrint）。自动读取 PRINTER_CALIBRATION.json 中的实测收缩补偿值，在切片前强制校验成型尺寸包络与材料温限。",
          guards: [
            "打印包络与最小壁厚 DFM 硬边界校验",
            "材料温限锁闭（PLA <= 230 C / 70 C，PETG <= 260 C / 90 C）",
            "机型与耗材名称精确匹配，防止 PLA 误配 PLA-CF",
            "默认只读监控；实机启动必须显式传入 bed_cleared_confirmed",
          ],
          mcpTool: "fab_quote",
          requestJson: `{
  "tool": "fab_quote",
  "arguments": {
    "adapter": "bambu_local",
    "printer_model": "Bambu Lab P2S",
    "material": "PLA",
    "dimensions_mm": [64.0, 46.0, 28.0],
    "estimated_mass_g": 24.5,
    "quantity": 1
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "LOCAL_EDGE",
  "adapter": "bambu_local",
  "dfm_passed": true,
  "calibration_applied": true,
  "external_spend_usd": "0.00",
  "estimated_filament_usd": "0.61",
  "calibrated_offsets_mm": {
    "outer_xy_mm": 0.05,
    "inner_hole_mm": 0.18,
    "z_mm": 0.04
  }
}`,
        },
        {
          id: "order-pack",
          mode: "ORDER_PACK",
          adapter: "jlc_ecosystem",
          label: "PCB / SMT / CNC / 3DP 订单包",
          tagline: "确定性交付包 + SHA-256 清单 + 一键确认结账工单",
          spendPosture: "零扣费生成交付包 · 机主核价后在工厂官网结账",
          executionPath: "DFM 预审 -> 防注入 BOM/CPL CSV -> SHA-256 清单 -> H0 结账工单",
          summary: "针对 PCB/SMT、工业 SLA/MJF/SLM 3D 打印及 CNC 机加工等高价值原型工厂，生成可直接上传的完整交付包与校验清单，并自动生成关联的 H0 机主结账工单。",
          guards: [
            "线宽（>= 0.127 mm）、过孔（>= 0.20 mm）与标准料号格式 DFM 校验",
            "导出的 BOM/CPL CSV 全字段防表格公式注入处理",
            "所有交付物限定在无符号链接的 FAB_PACKS/<order_id>/ 目录并附 SHA-256",
            "强制执行 <= 48 V 电压上限与违禁品类合规拦截",
          ],
          mcpTool: "fab_create_order_pack",
          requestJson: `{
  "tool": "fab_create_order_pack",
  "arguments": {
    "order_id": "JLC-NODE0-V01",
    "title": "RWC Node-0 Controller PCB+SMT",
    "process": "pcb_smt",
    "layers": 2,
    "width_mm": 54.0,
    "height_mm": 38.0,
    "quantity": 5,
    "bom": [
      { "designator": "U1", "comment": "ESP32-S3", "lcsc_part": "C2913202" },
      { "designator": "U2", "comment": "INA219", "lcsc_part": "C87469" }
    ]
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "ORDER_PACK",
  "order_id": "JLC-NODE0-V01",
  "pack_relative_dir": "FAB_PACKS/JLC-NODE0-V01",
  "manifest": {
    "estimated_total_usd": "19.00",
    "artifacts": ["bom_jlc.csv", "cpl_jlc.csv", "dfm_report.json"]
  },
  "linked_work_order": {
    "work_order_id": "WO-JLC-NODE0-V01",
    "executor_tier": "H0_owner"
  }
}`,
        },
        {
          id: "direct-api",
          mode: "DIRECT_API",
          adapter: "digikey_mouser",
          label: "元器件实时库存与询价",
          tagline: "自有密钥（BYOK）直连 HTTPS 查价 + 离线 BOM 合规审计",
          spendPosture: "纯只读查价与库存核验 · 密钥仅留存在本地环境",
          executionPath: "MPN 校验 -> 合规与危品审查 -> HTTPS 实时查询（或离线审计）",
          summary: "配置免费自助 API Key 后直连 Mouser v1 / DigiKey v4 查询实时库存与阶梯单价；无密钥时自动优雅降级为离线 BOM 完整性、HS 编码与带电/带磁属性审计。",
          guards: [
            "单价保留完整 Decimal 精度至行合计，杜绝低价阻容舍入归零",
            "正确解析千分位库存字符串（如 '1,234 In Stock' -> 1234）",
            "仅允许 HTTPS（或本地回环），禁用 3xx 重定向并限制 2 MiB 响应上限",
            "严格校验正整数采购数量及元器件合规属性",
          ],
          mcpTool: "fab_lookup_parts",
          requestJson: `{
  "tool": "fab_lookup_parts",
  "arguments": {
    "provider": "auto",
    "offline": true,
    "parts": [
      { "mpn": "ESP32-S3-WROOM-1-N16R8", "quantity": 2, "has_rf": true, "hs_code": "8517.62" },
      { "mpn": "AS5600-ASOM", "quantity": 2, "hs_code": "8542.39" }
    ]
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "DIRECT_API",
  "adapter": "digikey_mouser",
  "live_queried": false,
  "parts_validated": [
    { "mpn": "ESP32-S3-WROOM-1-N16R8", "quantity": 2, "has_rf": true, "hs_code": "8517.62" },
    { "mpn": "AS5600-ASOM", "quantity": 2, "has_rf": false, "hs_code": "8542.39" }
  ],
  "compliance": { "allowed": true }
}`,
        },
        {
          id: "human-wo",
          mode: "HUMAN_WO",
          adapter: "human_wo",
          label: "人类实体派工与验收",
          tagline: "RWC-WO v1 · 一次性手机链接 + 手写随机防伪码 + A4 ArUco 视觉标尺",
          spendPosture: "H0 机主（$0）或经 Soul 预算锁定的美元赏金（H1/H2）",
          executionPath: "Soul 急停与预算锁定 -> 独占工单 -> 手机验收页 -> 照片与卡尺结算",
          summary: "覆盖 AI 尚无法独自完成的全部实体环节：收拆快递、卡尺测量、焊接装配与台架测试。自动签发一次性手机验收页链接，结合手写 Challenge Nonce 防伪码与 A4 ArUco 标定垫辅助测量。",
          guards: [
            "零赏金与付费工单全部强制通过 Soul work_order_human 急停闸门",
            "两阶段美元预算锁（reserve_tx）与异常自动释放（release_tx）回滚",
            "Python 与 Node 共用 .wo_tokens.lock 跨进程锁，彻底封堵重放竞态",
            "认领超时自动重排时立即吊销旧链接并轮换防伪 Nonce",
          ],
          mcpTool: "fab_dispatch_human_wo",
          requestJson: `{
  "tool": "fab_dispatch_human_wo",
  "arguments": {
    "work_order_id": "WO-NODE0-ASM-001",
    "title": "Calibrate & assemble RWC Node-0",
    "instructions": "Inspect printed shell on A4 ArUco mat, measure 6.20mm pilot bore, attach photo with nonce.",
    "executor_tier": "H0_owner",
    "bounty": "0.00",
    "currency": "USD"
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "HUMAN_WO",
  "work_order_id": "WO-NODE0-ASM-001",
  "executor_tier": "H0_owner",
  "challenge_nonce": "WO-NODE0-ASM-001/6B69C9",
  "magic_url": "http://127.0.0.1:8765/rwc/wo?id=WO-NODE0-ASM-001&token=...",
  "budget_guard": { "allowed": true, "code": "ZERO_BOUNTY" }
}`,
        },
        {
          id: "consolidation-hub",
          mode: "CONSOLIDATION_HUB",
          adapter: "cn_consolidation_hub",
          label: "跨境集运合箱与分渠道",
          tagline: "厂商中立集运接口 · 自动危品分渠道 + 集运仓入库质检工单",
          spendPosture: "只读分包与运费测算 · 可选生成 H1 集运仓质检工单",
          executionPath: "多厂子订单 -> 普货/带电/带磁/射频分流 -> 海关 HS 清单 -> 集运仓质检",
          summary: "将多厂分别制造的 PCB、3D 打印外壳、舵机、紧固件与电池汇聚到中立集运仓，按航空运输规范自动拆分普货与敏感货渠道，并可附带入库核验工单。",
          guards: [
            "自动拆分普货、纯电/内置电池、强磁电机与射频模块渠道",
            "同时含电池与磁铁的复合组件强制隔离至 special_battery_and_magnet_review",
            "规划前严格校验克重、HS 编码及禁止出运类别",
            "公开核心严格保持厂商中立（默认 cn_consolidation_hub）",
          ],
          mcpTool: "fab_plan_consolidation",
          requestJson: `{
  "tool": "fab_plan_consolidation",
  "arguments": {
    "hub_provider": "cn_consolidation_hub",
    "destination_country": "US",
    "sub_orders": [
      { "name": "Node-0 PCB+SMT", "supplier": "jlc_ecosystem", "mass_g": 95, "has_rf": true, "hs_code": "8534.00" },
      { "name": "STS3215 Servo", "supplier": "fa_vendor", "mass_g": 78, "has_magnet": true, "hs_code": "8501.10" },
      { "name": "2S Bench LiPo", "supplier": "cell_vendor", "mass_g": 55, "has_battery": true, "hs_code": "8507.60" }
    ]
  }
}`,
          responseJson: `{
  "ok": true,
  "mode": "CONSOLIDATION_HUB",
  "hub_provider": "cn_consolidation_hub",
  "destination_country": "US",
  "parcel_splits": [
    { "shipping_channel": "special_rf_compliance_air", "item_count": 1 },
    { "shipping_channel": "special_magnet_air", "item_count": 1 },
    { "shipping_channel": "special_battery_air", "item_count": 1 }
  ],
  "cost_summary_usd": { "estimated_savings": "36.25" }
}`,
        },
      ],
    },
    lifecycleSection: {
      eyebrow: "异步物理状态机",
      heading: "七段可验证生命周期，拒绝盲目乐观",
      intro: "实体制造横跨数分钟到数天。每一笔制造任务与人工工单都通过七个落盘状态推进，只有客观的卡尺数据与照片证据回流后才允许闭环结算。",
      stages: [
        {
          step: "01",
          state: "DRAFT",
          title: "参数与实体模型编译",
          actor: "AI Agent / CAD",
          detail: "结合 M1 世界状态与历史标定补偿量，编译水密 CAD、BOM 及预注册验收公差。",
          artifact: "node0_spec.json · STL/3MF",
        },
        {
          step: "02",
          state: "DFM_CHECKED",
          title: "确定性 DFM 与合规门禁",
          actor: "rwc_fab 门禁",
          detail: "在报价与派单前强制检查尺寸包络、温限、线宽钻孔、<= 48 V 电压及危品合规。",
          artifact: "dfm_report.json",
        },
        {
          step: "03",
          state: "QUOTED",
          title: "零扣费报价与分包估算",
          actor: "适配器引擎",
          detail: "输出 Decimal 美元估价、渠道拆分方案与只读预算预检，绝不提前冻结资金。",
          artifact: "quote_receipt.json",
        },
        {
          step: "04",
          state: "SUBMITTED",
          title: "预算锁定与工单签发",
          actor: "Soul + 手机链接",
          detail: "通过急停校验、按 tx_id 预留美元赏金、独占写入工单 JSON 并签发一次性链接。",
          artifact: "WORK_ORDERS/WO-*.json",
        },
        {
          step: "05",
          state: "IN_PRODUCTION",
          title: "设备制造或人工执行",
          actor: "边缘设备 / 工厂 / H0–H2",
          detail: "本地设备通过 rwc-edge 持续上报 UNS 遥测，人工执行者在 claim_ttl_s 内认领履约。",
          artifact: "rwc/{site}/{cell}/{dev}/*",
        },
        {
          step: "06",
          state: "DELIVERED",
          title: "照片与计量数据回传",
          actor: "手机工单页",
          detail: "操作员将实物置于 210x297 mm A4 ArUco 标定垫上附手写防伪码拍照并提交实测值。",
          artifact: "WORK_ORDERS/evidence/*",
        },
        {
          step: "07",
          state: "VERIFIED",
          title: "闭环结算与经验沉淀",
          actor: "rwc_metrology + M2",
          detail: "按预注册公差自动判定 PASS/REWORK，回写 PRINTER_CALIBRATION.json 与 M2 实证记忆。",
          artifact: "PROVEN_MEMORY.jsonl",
        },
      ],
      recoveryHeading: "默认安全锁闭的异常恢复路径",
      recoveryPaths: [
        {
          code: "REWORK",
          title: "尺寸超差自动回写 CAD 补偿，驱动下一轮迭代",
          detail: "若卡尺读数落出 pass_range_mm，rwc_metrology 判定 REWORK，立即更新该机型的实测收缩偏移量并标记返工。",
        },
        {
          code: "TTL_REQUEUE",
          title: "人工认领超时自动重排并轮换凭据",
          detail: "超过 claim_ttl_s 未回传证据时，生命周期巡检自动将工单退回 DISPATCHED，吊销旧令牌并轮换手写 Challenge Nonce。",
        },
        {
          code: "ESTOP_ACTIVE",
          title: "零磁盘 I/O 急停快路径抢占一切物理与派工动作",
          detail: "急停触发后同时阻断 Soul 门禁、本地打印、边缘采集与机械臂/集群调度并隔离单点异常；AI 无权自行解除急停。",
        },
      ],
    },
    gatesSection: {
      eyebrow: "双审计加固防线",
      heading: "代码级硬门禁，绝不依赖提示词自觉",
      intro: "以下六道边界均已在 Python、Rust 与 Node 运行时中落地为强制校验，并配备自动化回归测试覆盖绕过、符号链接、竞态与畸形输入。",
      gates: [
        {
          code: "GATE-01 · 电气与合规",
          title: "<= 48 V 电压红线与严格布尔校验",
          enforcement: "rwc_fab.py · validate_safety_and_compliance",
          detail: "未经严格布尔型 licensed_electrician_cert 授权一律拦截 > 48 V 高压作业（拒绝字符串 'false'），并硬阻断压力容器、武器与联锁绕过请求。",
        },
        {
          code: "GATE-02 · 财务预算锁",
          title: "两阶段 Decimal 美元锁 + 失败自动回滚",
          enforcement: "rwc_soul.py · reserve_tx / release_tx",
          detail: "使用精确 Decimal 强制执行单笔与日累计美元上限；预留后若工单写盘或参数校验失败，自动触发 release_tx 释放额度，杜绝预算泄漏。",
        },
        {
          code: "GATE-03 · 防重放认证",
          title: "先鉴权后读包 + 跨进程令牌互斥锁",
          enforcement: "lib/index.js + rwc_fab.py · .wo_tokens.lock",
          detail: "在缓冲 12 MiB 照片包体前先做常量时间 SHA-256 鉴权；Python 与 Node 共用跨进程文件锁、暂存目录失败清理并自动修剪已消费令牌。",
        },
        {
          code: "GATE-04 · 危品分流",
          title: "独立航空渠道隔离与复合物品复核",
          enforcement: "rwc_fab.py · plan_consolidation_hub",
          detail: "自动区分普货、电池、强磁、射频与“电池+磁铁”复合特审渠道，并在规划阶段核验 HS 编码。",
        },
        {
          code: "GATE-05 · 网络与传输",
          title: "防 SSRF、禁跨域重定向与 TLS 证书固定",
          enforcement: "rwc_fab.py · rwc_edge.py · printer_bridge.py",
          detail: "禁止调用方注入任意 webhook_url，认证请求禁用 3xx 重定向、限制上游响应体积上限，并支持 RWC_BAMBU_CERT_SHA256 证书指纹固定。",
        },
        {
          code: "GATE-06 · 文件系统",
          title: "逐级禁符号链接与 CSV 公式注入防护",
          enforcement: "O_NOFOLLOW · realpath 边界 · _csv_safe_cell",
          detail: "所有读写路径逐级拒绝符号链接，新工单采用独占原子创建（O_CREAT|O_EXCL），导出的 BOM/CPL CSV 自动中和表格公式前缀。",
        },
      ],
    },
    stackSection: {
      eyebrow: "仓库内完整参考实现",
      heading: "5 个托管 MCP 服务、跨局域网 Edge UNS 与 Node-0",
      intro: "本页展示的全部协议、门禁与工具链均已在公开仓库中以纯标准库 Python、Node.js 与 Rust 实现，可直接本地部署与验证，无任何云端绑定。",
      mcpHeading: "托管 MCP 工具矩阵",
      mcpTotalBadge: "35 个工具 · 5 个服务",
      servers: [
        {
          server: "rwc_soul",
          toolsCount: 10,
          transport: "stdio JSON-RPC 2.0",
          role: "持久化 M0–M2 灵魂本体、优先级脉冲、预算门禁、卡尺计量结算与 M2 实证记忆检索。",
          keyTools: ["soul_pulse", "soul_check_guard", "metrology_settle", "soul_safety_halt"],
        },
        {
          server: "rwc_fab",
          toolsCount: 9,
          transport: "stdio JSON-RPC 2.0",
          role: "五模式统一执行引擎：DFM、统一报价、工厂订单包、元器件查价、集运规划、人类派工与 A4 ArUco。",
          keyTools: ["fab_quote", "fab_create_order_pack", "fab_dispatch_human_wo", "fab_aruco_measure"],
        },
        {
          server: "rwc_print",
          toolsCount: 6,
          transport: "stdio JSON-RPC 2.0",
          role: "安全桌面打印桥接（Bambu LAN / Moonraker / OctoPrint），集成 CAD 收缩补偿查询与急停。",
          keyTools: ["printer_status", "get_cad_compensation", "slice_and_preflight", "emergency_stop"],
        },
        {
          server: "rwc_pilot",
          toolsCount: 4,
          transport: "stdio JSON-RPC 2.0",
          role: "Rust 机械臂控制端（默认 --headless --sim --read-only），支持硬件解锁闸门与一键急停。",
          keyTools: ["get_state", "list_ports", "get_scene_objects", "stop_all"],
        },
        {
          server: "rwc_swarm",
          toolsCount: 6,
          transport: "stdio JSON-RPC 2.0",
          role: "离线点/线/面多节点物理集群调度器，内置禁区、走廊通行票据与无锁急停。",
          keyTools: ["get_swarm_state", "swarm_define_corridor", "swarm_grant_ticket", "stop_all"],
        },
      ],
      edgeCard: {
        badge: "跨局域网遥测中继",
        title: "rwc-edge 统一命名空间（UNS）守护进程",
        summary: "部署在打印机所在局域网内，通过 Bearer 令牌鉴权输出结构化遥测主题、带 SHA-256 校验与 410 过期保护的相机画面，以及按设备故障隔离的急停接口。",
        topics: [
          "rwc/{site}/{cell}/{device}/telemetry",
          "rwc/{site}/{cell}/{device}/status",
          "rwc/{site}/{cell}/{device}/camera",
          "rwc/{site}/{cell}/{device}/estop",
        ],
        commandLabel: "本地运行边缘守护进程测试",
        command: "python3 -B -m unittest software/edge-daemon/test_rwc_edge.py",
      },
      node0Card: {
        badge: "全链路参考硬件模块",
        title: "RWC Node-0 模块化控制节点",
        summary: "贯穿全部五种执行模式的最小端到端参考硬件：带显式 6.38 mm 实测补偿导孔的 648 三角面水密 STL/3MF 外壳、2 层 ESP32-S3 PCB+SMT 订单包、元器件清单、4 渠道跨境分包与 H0 装配工单。",
        metrics: [
          { label: "水密实体网格", value: "648 面 · 0 非流形边" },
          { label: "补偿导孔实径", value: "6.20 + 0.18 = 6.38 mm" },
          { label: "导出格式", value: "Binary STL + 3MF" },
          { label: "覆盖执行模式", value: "5 / 5 全部验通" },
        ],
        commandLabel: "一键离线跑通 Node-0 五模式验证",
        command: "python3 -B hardware/node-0/verify_node0_pipeline.py",
      },
    },
    openCoreSection: {
      eyebrow: "清晰开源商业边界",
      heading: "核心协议永久开源自托管，云端托管按需选用",
      intro: "完整执行协议、安全门禁、MCP 服务、边缘中继与参考硬件均采用宽松开源协议公开。面向希望免运维直接履约的团队，后续提供可选的云端托管与履约网关。",
      tiers: [
        {
          badge: "永久免费 · 自托管",
          title: "RWC 开源物理执行核心",
          licenseOrStatus: "Apache-2.0 / CERN-OHL-W-2.0",
          summary: "自由拉取、审计、二次开发并在自有硬件上运行全套物理执行系统，接入自己的工厂账号、元器件 API 密钥（BYOK）与本地制造设备。",
          bullets: [
            "全部 5 种执行模式与厂商中立适配器接口",
            "5 个托管 MCP 服务（35 工具）与 RWC Harness 控制台插件",
            "Soul M0–M3 灵魂运行时、两阶段预算锁与卡尺计量结算引擎",
            "rwc-edge 跨局域网 UNS 守护进程与可打印 A4 ArUco 标定垫",
            "水密 RWC Node-0 CAD 编译器与完整自动化 CI 验证套件",
          ],
          ctaLabel: "在 GitHub 获取源码",
          ctaHref: "https://github.com/brianzhibo-design/RealWorldClaw",
          external: true,
        },
        {
          badge: "可选增值 · 规划中",
          title: "托管云端与跨境履约网关",
          licenseOrStatus: "云端服务路线图",
          summary: "面向不想自建供应链与跨区履约团队的可选托管服务，提供统一网关代理、托管担保结算与经核验的实体派工协作网络。",
          bullets: [
            "托管多租户 Execution API 网关与安全 Webhook 中继",
            "一站式多厂代采结账与合规跨境集运路由编排",
            "经核验的 H1/H2 实体台架操作员网络与担保质检结算",
            "团队权限管理、合规审计日志与规模化边缘设备集群管理",
            "零厂商锁定：与自托管 RWC 开源核心保持 100% 协议兼容",
          ],
          ctaLabel: "在 Discussions 关注进展",
          ctaHref: "https://github.com/brianzhibo-design/RealWorldClaw/discussions",
          external: true,
        },
      ],
      neutralityNote: "厂商中立承诺：公开仓库仅内置中立参考接口（bambu_local、jlc_ecosystem、digikey_mouser、human_wo、cn_consolidation_hub），任何地区工厂、物流商或履约网关均可基于同一协议无缝接入。",
    },
    footer: {
      mission: "RealWorldClaw · 统一物理执行协议。",
      honesty: "协议规范、适配器与安全门禁已在自动化离线与本地回环测试中验证通过；真实工厂在线结账与托管云端履约网关尚未开放上线。",
      links: {
        home: "RWC-H1A 首页",
        spec: "协议规范文档",
        fabApi: "software/fab-api",
        edgeDaemon: "software/edge-daemon",
        node0: "hardware/node-0",
        soulRuntime: "software/soul-runtime",
        github: "GitHub",
      },
    },
  },
};
