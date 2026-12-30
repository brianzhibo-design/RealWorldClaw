# `RWC Node-0` — Minimal Electromechanical Reference Module (v0.1)

`RWC Node-0` is the smallest practical closed-loop actuator + telemetry module designed to exercise **all five modes** of the RWC Unified Physical Execution API (`docs/RWC_EXECUTION_AND_HUMAN_DISPATCH_SPEC.md`) end-to-end, backed by a complete deterministic physical CAD/CAM truth pack:

1. **`LOCAL_EDGE` (`bambu_local`)**: 64×46×28 mm PLA/PETG snap-fit enclosure with live `PRINTER_CALIBRATION.json` inner-hole shrinkage compensation (`6.20 mm -> 6.38 mm`), compiled to watertight binary `.stl` and `.3mf` via `compile_node0_enclosure.py`.
2. **`ORDER_PACK` (`jlc_ecosystem` — PCB/SMT)**: 2-layer 54×38 mm 12V bus-servo & telemetry board with 29 real LCSC `Cxxxxx` parts (`ESP32-S3-WROOM-1-N16R8`, `INA219AIDCNR`, `AS5600-ASOM`, `CH224K` USB-C PD 12V sink, `MP1584EN`, `AMS1117-3.3`, `SN74LVC1G125DBVR`, connectors & SMT passives). `compile_node0_pcb.py` compiles a JLCPCB-uploadable `gerbers_jlc.zip` (7 RS-274X Gerber X2 layers + Excellon 2 drill), `bom_jlc.csv`, `cpl_jlc.csv`, editable `rwc_node0.kicad_pcb`, SVG top/bottom renders, `dfm_report.json`, and SHA-256 `manifest.json` (`BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED` before paid order submission).
3. **`ORDER_PACK` / `DIRECT_API` (`jlc_cnc` / `xometry` — 6061-T6 CNC Servo Bracket)**: `compile_node0_bracket.py` compiles a watertight `64.0 × 46.0 × 28.0 mm` 6061-T6 L-channel CNC aluminum servo mounting bracket (`rwc_node0_cnc_bracket.stl`) featuring a 6.0 mm base mounting plate, upright servo flange with relief saddle, twin 45° reinforced cheek gusset webs, machined base clearance pocket, coaxial central pilot through-bore, and 4× M3 base mounting holes. Its built-in CNC DFM verifier enforces `min_wall_mm >= 2.0`, `max_aspect_ratio <= 4.0`, `stock_envelope_mm == [64.0, 46.0, 28.0]`, `material == "6061-T6"`, and explicitly flags `sheet_metal_laser_eligible: false` (`28.0 mm > 12.7 mm` sheet-metal laser ceiling).
4. **Unified SHA-256 `RWAP v1` Physical Release Bundle**: `build_node0_release_bundle.py` invokes `compile_node0_pcb.py`, `compile_node0_enclosure.py`, and `compile_node0_bracket.py` into a target release directory, computes deterministic SHA-256 hashes over all 5 physical truth outputs (`gerbers_jlc.zip`, `bom_jlc.csv`, `cpl_jlc.csv`, `rwc_node0_enclosure.stl`, `rwc_node0_cnc_bracket.stl`), verifies mechanical mating tolerance stackup (PCB `54×38 mm` fits cleanly inside Enclosure `64×46 mm` inner cavity with `>= 1.2 mm` wall and lateral clearance per side; Enclosure mates cleanly onto CNC Bracket `64×46 mm` base footprint with coaxial pilot clearance), and writes `rwc_node0_release_manifest.json` conforming to `RWAP v1` (`rwap.catalog.v1`, `representation_class: "physical_truth"`, `verification_state: "DESIGN_CAD"`).
5. **`DIRECT_API` (`digikey_mouser`)**: MOQ-1 electronic BOM compliance validation (and live pricing/stock when `MOUSER_API_KEY` or `DIGIKEY_CLIENT_ID` is configured).
6. **`CONSOLIDATION_HUB` (`cn_consolidation_hub` default profile)**: Splits multi-vendor China parts into 4 customs-compliant air lanes (`general_air`, `special_magnet_air`, `special_rf_compliance_air`, `special_battery_air`) and emits an H1 A4 ArUco pre-export QC Work Order.
7. **`HUMAN_WO` (`H0_owner`)**: Emits `WO-NODE0-ASM-001` with Challenge Nonce, single-use mobile Magic Link, caliper tolerances, and 12V rail bring-up criteria.

## Verify End-to-End Pipeline
```bash
python3 -B hardware/node-0/compile_node0_pcb.py --out-dir /tmp/node0-pcb-cam
python3 -B hardware/node-0/compile_node0_bracket.py --out-dir /tmp/node0-cnc-bracket --json
python3 -B hardware/node-0/build_node0_release_bundle.py --out-dir /tmp/node0-release-bundle --json
python3 -B hardware/node-0/verify_node0_pipeline.py
```
