# Self-Replicating Hardware Trinity Quickstart

A practical, zero-fluff developer guide to compiling, simulating, routing, and physically verifying RealWorldClaw's entire open-source hardware stack: **`Node-0`** (reference electromechanical actuator) + **`Fab-0`** (open Klipper CoreXY 3D printer) + **`Filament-0`** (24V PET bottle pulltruder) + **`Mill-0`** (24V/48V `grblHAL` desktop mini-CNC) + **`RealWorld Router`** + **`RWC.app`**.

All CAD/CAM compilers, physics simulators, and routing engines run on **pure Python 3.12+ standard library** with zero proprietary CAD licenses and zero cloud lock-in.

---

## Hardware Trinity At A Glance

| System | Role in Loop | Electrical Safety Ceiling | Commodity BOM | Primary Physical Truth Outputs |
| :--- | :--- | :--- | :--- | :--- |
| **`RWC Node-0`** | Reference 1-DOF smart bus-servo & telemetry actuator module | `12V DC` USB-C PD (`<= 48V`) | Reference kit | `54×38 mm` 2L Gerber/BOM/CPL, `64×46×28 mm` calibrated STL enclosure, `6061-T6` CNC bracket STL, `RWAP v1` release bundle |
| **`RWC Fab-0`** | Open-source self-replicating CoreXY 3D printer (`220×220×220 mm`) | `24V DC` SELV (`<= 48V`, zero AC bed) | `~$269–$271` | Watertight binary STLs (12-part self-replicating kit, `461.62 g` / ~21 PET bottles), Klipper `printer.cfg`, Moonraker `moonraker.conf` |
| **`RWC Filament-0`** | Open-source PET beverage bottle pulltruder (`1.75 ± 0.05 mm`) | `24V DC` SELV (`<= 48V`, dual-NTC E-STOP `>265°C`) | `~$91.50` base | 4 watertight pulltruder STLs, `62×42 mm` 2L controller PCB Gerbers/BOM/CPL, RP2040/ESP32-S3 firmware profile & `.ino` |
| **`RWC Mill-0`** | Open-source desktop PCB isolation & `6061-T6` mini-CNC (`180×150×65 mm`) | `24V DC` motion + `<= 48V DC` BLDC spindle | `$329` | 4 watertight structural STLs, safety-interlocked `grblHAL` settings (`$14=9`, `$20=1`, `$21=1`, `$22=1`), FR4 & `6061-T6` CAM profiles |

```text
  Waste 1.5L PET Bottles ──► [Filament-0] ──► 1.75 ± 0.05 mm Filament
                                                    │
                                                    ▼
  Open 2020 Extrusions   ──►   [Fab-0]    ──► Self-Replicating Structural STLs
                                                    │
                                                    ▼
  FR4 + 6061-T6 Billet   ──►   [Mill-0]   ──► Node-0 & Filament-0 PCBs + CNC Brackets
                                                    │
                                                    ▼
  Overflow / SMT / ICs   ──► [RealWorld Router] ──► Tracked Orders (rwrp.order.v1)
                                                    │
                                                    ▼
  Physical Verification  ──►   [RWC.app]  ──► 3D STL + 2D Gerber + ArUco/Caliper Metrology
```

> **Safety & Integrity Invariants**: Every system operates strictly `<= 48V DC` (fail-closed rejection above `48V` without `licensed_electrician_cert: true`), every compiled CAM pack carries `BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED` until bench continuity/ERC sign-off, and **`printed != certified`** — no part reaches `CERTIFIED_PASS` / `METROLOGY_PASS` without hashed photo/caliper evidence.

---

## 1. Build & Inspect `RWC Node-0`

`Node-0` exercises every RWC physical execution lane in one compact `12V` actuator module (`ESP32-S3`, `INA219`, `AS5600`, `CH224K` USB-C PD 12V sink, 29 real LCSC `Cxxxxx` parts).

```bash
# 1. Compile 54x38 mm 2-layer Controller PCB CAM pack
#    Outputs: gerbers_jlc.zip (7 RS-274X layers + Excellon drill), bom_jlc.csv,
#    cpl_jlc.csv, rwc_node0.kicad_pcb, preview_top.svg, preview_bottom.svg, manifest.json
python3 -B hardware/node-0/compile_node0_pcb.py --out-dir /tmp/node0-pcb

# 2. Compile calibrated 64x46x28 mm PLA/PETG enclosure (watertight binary STL + 3MF)
#    Pass --calibration-file ~/rwc-runtime/PRINTER_CALIBRATION.json to apply live
#    inner-hole shrinkage compensation (e.g. 6.20 mm -> 6.38 mm)
python3 -B hardware/node-0/compile_node0_enclosure.py --out-dir /tmp/node0-enclosure

# 3. Compile 64x46x28 mm 6061-T6 CNC aluminum servo bracket + CNC DFM report
python3 -B hardware/node-0/compile_node0_bracket.py --out-dir /tmp/node0-bracket --json

# 4. Build unified SHA-256 RWAP v1 physical release bundle & mating stackup verification
python3 -B hardware/node-0/build_node0_release_bundle.py --out-dir /tmp/node0-release --json

# 5. Run end-to-end Node-0 verification pipeline
python3 -B hardware/node-0/verify_node0_pipeline.py
```

Key artifact to inspect: `/tmp/node0-release/rwc_node0_release_manifest.json` (`rwap.catalog.v1`, `representation_class: "physical_truth"`, `verification_state: "DESIGN_CAD"`).

---

## 2. Build `RWC Fab-0` (Open Klipper CoreXY 3D Printer)

`RWC Fab-0` replaces proprietary cloud printers with a commodity `2020`-extrusion CoreXY printer (`220×220×220 mm` volume, `24V DC`, `MGN12H` rails, Voron-standard `M3×5×4` brass heat-set inserts, Klipper + Moonraker LAN API with zero cloud telemetry).

```bash
# 1. Compile watertight binary STLs + rwap.catalog.v1 manifest (fab0_artifacts_manifest.json)
python3 -B hardware/fab-0/compile_fab0_parts.py --out-dir /tmp/fab0-cad

# 2. Generate deterministic Klipper printer.cfg & Moonraker moonraker.conf
#    Enforces nozzle <= 260°C, bed <= 100°C, [verify_heater] 20s thermal-runaway
#    gain guards, EMERGENCY_COOLDOWN macro, and RFC-1918 LAN-only ACLs
python3 -B hardware/fab-0/generate_klipper_cfg.py --out-dir /tmp/fab0-cfg

# 3. Verify spec, binary STL manifoldness, SHA-256 determinism & Klipper safety guards
python3 -B hardware/fab-0/verify_fab0_pipeline.py
```

Recommended self-replication print settings (`fab0_spec.json`): `0.4 mm` nozzle, `0.2 mm` layer height, `4` perimeters, `40%` gyroid infill in PETG/ABS.

---

## 3. Build `RWC Filament-0` (24V Open PET Pulltruder)

`RWC Filament-0` converts waste 1.5L PET bottles into closed-loop `1.75 ± 0.05 mm` filament using a `1.55 mm` brass die (exploiting PET Barus die swell `B ≈ 1.129`), `~7 RPM` high-torque spooler, `24V 50W` heater, and dual redundant NTC 100K thermistors with fail-closed latched E-STOP (`>265°C`, `>12°C` dual-sensor delta, or `<5°C` open thermistor).

```bash
# 1. Compile all 4 watertight pulltruder STLs + rwap.catalog.v1 manifest
#    (bottle cutter jig, insulated nozzle mount, dual-axis diameter sensor housing, 32T spool hub)
python3 -B hardware/filament-0/compile_filament0_parts.py --out-dir /tmp/filament0-cad

# 2. Run deterministic thermal + die-swell PI closed-loop simulation & export firmware profile
#    Verifies ±8% PET ribbon-width step rejection back within <0.03 mm steady-state error
python3 -B hardware/filament-0/closed_loop_controller.py --out-dir /tmp/filament0-fw

# 3. Compile 62x42 mm 2-layer 24V Controller PCB (Top-only JLCPCB Economic PCBA pack)
#    Outputs: gerbers_jlc.zip, bom_jlc.csv, cpl_jlc.csv, rwc_filament0.kicad_pcb, SVGs & manifest
#    (Available alongside RP2040/ESP32-S3 firmware in hardware/filament-0/firmware/filament0_controller.ino)
python3 -B hardware/filament-0/compile_filament0_pcb.py --out-dir /tmp/filament0-pcb

# 4. Run full CAD + physics + thermal fault-injection + PCB/firmware verification pipeline
python3 -B hardware/filament-0/verify_filament0_pipeline.py
```

> **Bench Bring-Up Warning**: Perform schematic ERC and bench continuity/gate-pulldown verification on the `62×42 mm` controller PCB before energizing the `24V 50W` cartridge heater.

---

## 4. Build `RWC Mill-0` (24V/48V Open `grblHAL` Desktop Mini-CNC)

`RWC Mill-0` provides a `180×150×65 mm` fixed-gantry desktop mill sized specifically to machine `Node-0` (`54×38 mm` FR4 PCB, `64×46×28 mm` `6061-T6` servo bracket) and `Filament-0` (`62×42 mm` PCB) locally under a strict `<= 48V DC` BLDC spindle envelope.

```bash
# 1. Compile all 4 watertight structural STLs + rwap.catalog.v1 manifest
#    (split 52mm spindle clamp, MGN12H Z-carrier plate, triangulated gantry side plate, T-slot spoilboard clamp)
python3 -B hardware/mill-0/compile_mill0_parts.py --out-dir /tmp/mill0-cad

# 2. Generate deterministic safety-interlocked grblHAL config & machining profiles
#    Outputs: grblhal_mill0.settings ($14=9 E-STOP + door interlock, $20=1, $21=1, $22=1, $30=12000),
#    pcb_isolation_profile.json (G38.2 height-map), and alu_6061_profile.json (chip-load verified)
python3 -B hardware/mill-0/generate_grblhal_cfg.py --out-dir /tmp/mill0-cfg

# 3. Run full Mill-0 CAD determinism + grblHAL safety verification pipeline
python3 -B hardware/mill-0/verify_mill0_pipeline.py
```

Bootstrap path: Print the structural plates on `Fab-0` in `PETG-CF` to assemble `Mill-0`, then machine their permanent `6061-T6` aluminum replacements on `Mill-0` itself.

---

## 5. Route Multi-Part BOMs via `RealWorld Router`

Use `RealWorld Router` (`software/realworld-router/router.py`, `RWRP v1` + `rwrp.order.v1`) to split heterogeneous assemblies across local printers (`LOCAL_EDGE`), external PCB/CNC fabs (`DIRECT_API` / `ORDER_PACK`), electronic component distributors, and China cross-factory consolidation (`cn_consolidation_hub`) — with zero accidental spend.

```bash
# 1. Inspect available built-in + third-party plugin providers & zero-spend readiness probe
python3 -B software/realworld-router/router.py providers
python3 -B software/realworld-router/router.py probe

# 2. Route the full 5-part Node-0 assembly kit (returns landed totals, CN consolidation
#    savings, critical-path lead days, and honest quote_source provenance)
python3 -B software/realworld-router/router.py plan-assembly \
  --preset node0_full_kit --strategy balanced --json

# 3. Route an individual PCB/SMT job (uses persistent 0600 SQLite WAL quote cache;
#    pass --bypass-cache to force refresh, inspect cache hit-rates via cache-stats)
python3 -B software/realworld-router/router.py route --strategy balanced \
  --json '{"process":"pcb_smt","layers":2,"width_mm":54,"height_mm":38,"quantity":5,"destination_country":"US"}'
python3 -B software/realworld-router/router.py cache-stats

# 4. Track physical fulfillment under the rwrp.order.v1 12-state FSM
#    Fail-closed Human Spend Gate: APPROVED & PLACED require an explicit spend token
#    (persisted ONLY as 64-hex SHA-256 spend_approval_token_sha256) and max_spend_usd ceiling
python3 -B software/realworld-router/router.py order-create \
  --provider jlcpcb --process pcb_smt --amount 24.50 --title "Node-0 Controller PCB"

python3 -B software/realworld-router/router.py order-advance ORD-20261230-0001 APPROVED \
  --spend-token "HUMAN-OK-01" --approved-by "ops-lead" --max-spend 35.00 --actor "ops-lead"

# 5. Inspect order status & verify tamper-evident SHA-256 audit_chain (prev_hash -> event_hash)
python3 -B software/realworld-router/router.py order-get ORD-20261230-0001
```

Every quote preserves honest `quote_source` (`local_edge | live_api | formula_estimate_pre_api`), and any job declaring `voltage_v > 48` without `licensed_electrician_cert: true` fails closed before querying any factory.

---

## 6. Verify Physical Truth via `RWC.app`

`RWC.app` (native macOS Swift + `WKWebView` shell over DeepSeek Harness `rwc` profile, `< 2 MB`, zero Electron) separates 2.5D workshop orchestration from verifiable physical truth (`RWAP v1`).

### Launch `RWC.app` / Local Workbench

```bash
# 1. Install DeepSeek Harness once (Node.js >= 24.22)
npm install -g @deepseek-ai/dsh@0.3.0-rc.5

# 2. Install the branded RWC profile (mounts rwc_soul, rwc_print, rwc_pilot, rwc_swarm MCPs)
RWC_RUNTIME_DIR=~/rwc-runtime plugins/deepseek-harness/install_rwc_profile.sh

# 3. Start local Workbench HTTP server (127.0.0.1 loopback)
RWC_RUNTIME_DIR=~/rwc-runtime dsh --profile rwc --host 127.0.0.1 --port 8765

# 4. (macOS) Build & install native RWC.app in /Applications (optional)
bash plugins/deepseek-harness/macos-app/build_rwc_app.sh /Applications
open -a RWC
```

### Three-Layer Physical Verification Workflow

1. **True 3D STL Inspector (`stl_3d_cad`)**
   - Open **RWC Control -> Physical Truth Inspector** (backed by `GET /rwc/physical-artifacts` and `GET /rwc/physical-artifacts/stl?id=<artifact_id>`).
   - Auto-discovers watertight STLs across `Node-0`, `Fab-0`, `Filament-0`, and `Mill-0`, displaying true millimeter bounding boxes, triangle counts, watertightness, and exact SHA-256 digests in interactive orbit/wireframe 3D.
2. **2D Orthogonal Gerber Truth Inspector (`gerber_2d_cam`)**
   - Trigger **Compile Node-0 PCB CAM Pack** (`POST /rwc/fab/order-pack`, zero spend) to render orthogonal Top (`preview_top.svg`) and Bottom (`preview_bottom.svg`) copper/silkscreen/drill layers and download the verified `gerbers_jlc.zip`, `bom_jlc.csv`, and `cpl_jlc.csv` via `/rwc/fab/order-pack/file`.
3. **ArUco & Caliper Metrology Settlement (`printed != certified`)**
   - Print the 1:1 A4 calibration mat from `GET /rwc/aruco-mat.svg` (`DICT_4X4_50`, marker IDs `[0, 1, 2, 3]`) and verify the printed `100.0 mm` reference bar reads `99.0–101.0 mm` with a ruler/caliper.
   - Issue a single-use worker Magic Link (`POST /rwc/wo/issue-link`) for the work order's nonce challenge, measure physical parts via ArUco camera vision (`POST /rwc/wo/aruco-measure`) or digital calipers, and submit photo-hashed evidence (`POST /rwc/wo/submit` or `POST /rwc/settle-metrology`).
   - Passing metrology persists shrinkage calibration into `PRINTER_CALIBRATION.json` and emits the `evidence_sha256` required to transition orders to `METROLOGY_PASS` and artifacts to `CERTIFIED_PASS`.

---

## Verify All Protocol Schemas Locally

```bash
# Validate all 5 Draft 2020-12 RWC Open Protocol schemas (RWRP, RWRP Order, RWDP, RWUP, RWAP)
python3 -O -m unittest -v tests/test_order_schema.py tests/test_protocol_schemas.py
```

See [`docs/specs/RWC_PROTOCOL_SUITE_v1.md`](../specs/RWC_PROTOCOL_SUITE_v1.md) for the complete wire specifications and third-party provider onboarding guide.
