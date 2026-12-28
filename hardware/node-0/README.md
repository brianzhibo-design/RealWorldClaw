# `RWC Node-0` — Minimal Electromechanical Reference Module (v0.1)

`RWC Node-0` is the smallest practical closed-loop actuator + telemetry module designed to exercise **all five modes** of the RWC Unified Physical Execution API (`docs/RWC_EXECUTION_AND_HUMAN_DISPATCH_SPEC.md`) end-to-end:

1. **`LOCAL_EDGE` (`bambu_local`)**: 64×46×28 mm PLA/PETG snap-fit enclosure with live `PRINTER_CALIBRATION.json` inner-hole shrinkage compensation (`6.20 mm -> 6.38 mm`), compiled to watertight binary `.stl` and `.3mf` via `compile_node0_enclosure.py`.
2. **`ORDER_PACK` (`jlc_ecosystem`)**: 2-layer 54×38 mm 12V bus-servo & telemetry board with 29 real LCSC `Cxxxxx` parts (`ESP32-S3-WROOM-1-N16R8`, `INA219AIDCNR`, `AS5600-ASOM`, `CH224K` USB-C PD 12V sink, `MP1584EN`, `AMS1117-3.3`, `SN74LVC1G125DBVR`, connectors & SMT passives). `compile_node0_pcb.py` compiles a JLCPCB-uploadable `gerbers_jlc.zip` (7 RS-274X Gerber X2 layers + Excellon 2 drill), `bom_jlc.csv`, `cpl_jlc.csv`, editable `rwc_node0.kicad_pcb`, SVG top/bottom renders, `dfm_report.json`, and SHA-256 `manifest.json` (`BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED` before paid order submission).
3. **`DIRECT_API` (`digikey_mouser`)**: MOQ-1 electronic BOM compliance validation (and live pricing/stock when `MOUSER_API_KEY` or `DIGIKEY_CLIENT_ID` is configured).
4. **`CONSOLIDATION_HUB` (`cn_consolidation_hub` default profile)**: Splits multi-vendor China parts into 4 customs-compliant air lanes (`general_air`, `special_magnet_air`, `special_rf_compliance_air`, `special_battery_air`) and emits an H1 A4 ArUco pre-export QC Work Order.
5. **`HUMAN_WO` (`H0_owner`)**: Emits `WO-NODE0-ASM-001` with Challenge Nonce, single-use mobile Magic Link, caliper tolerances, and 12V rail bring-up criteria.

## Verify End-to-End Pipeline
```bash
python3 -B hardware/node-0/compile_node0_pcb.py --out-dir /tmp/node0-pcb-cam
python3 -B hardware/node-0/verify_node0_pipeline.py
```
