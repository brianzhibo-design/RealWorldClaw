# `RWC Fab-0` — Open-Source Self-Replicating CoreXY 3D Printer (v0.1)

`RWC Fab-0` is RealWorldClaw's first complete, open-source, self-replicating desktop CoreXY 3D printer kit designed so physical fabrication never depends on closed-source proprietary printers or cloud ecosystems.

## Engineering Specification (`fab0_spec.json`)

| Parameter | Specification |
| :--- | :--- |
| **Build Volume** | `220 × 220 × 220 mm` |
| **Kinematics** | CoreXY (`GT2` 6mm fiberglass belts, 20T pulleys, 3× `MGN12H` 300mm linear rails, 4× `NEMA-17` steppers) |
| **Frame** | Commodity `2020` T-slot aluminum extrusions (`340 × 340 × 360 mm` outer cube) + printed structural organs (`5.8mm` slot alignment ribs) |
| **Electrical Safety Envelope** | **`24V DC` only** (strictly `<= 48V` DC safety ceiling; zero exposed mains AC on moving gantry; 15A DC fuse) |
| **Thermal Safety Limits** | Nozzle `<= 260°C`, Heated Bed `<= 100°C`, `[verify_heater]` thermal-runaway gain check `20s` |
| **Controller & Firmware** | **BTT SKR Pico (RP2040) / Open STM32-RP2040** 4-driver MCU board (TMC2209 UART) + **Klipper** + **Moonraker** (GPL-3.0, zero cloud lock-in, native local MJPEG chamber camera) |
| **Self-Replication Print Spec** | `0.4 mm` nozzle, `0.2 mm` layer height, **4 walls**, **40% gyroid infill**, PETG/ABS, Voron-standard **`M3×5×4`** brass heat-set inserts (`4.7 mm` CAD bore) |
| **Commodity BOM Cost** | **$269.00 USD** (15 itemized open commodity line items, including self-replication PETG/ABS filament allocation) |

## Open-Source CoreXY Benchmarks & Clean-Room Attribution

All `RWC Fab-0` parametric CAD files are clean-room generated from scratch in pure Python stdlib (zero files copied from upstream repos), informed by proven mechanical lessons from four landmark open-source CoreXY ecosystems:

| Reference Ecosystem | License | Engineering Lessons Applied to `RWC Fab-0` |
| :--- | :--- | :--- |
| [`VoronDesign/Voron-0`](https://github.com/VoronDesign/Voron-0) | GPL-3.0 | Standard **`M3×5×4`** brass heat-set insert bosses (`4.7 mm` CAD bore, `>= 9.0 mm` boss OD), structural print spec (`0.4 mm` nozzle, `0.2 mm` layer, `4` walls, `40%` gyroid infill in ABS/PETG), compact direct-drive CoreXY packaging |
| [`VoronDesign/Voron-Trident`](https://github.com/VoronDesign/Voron-Trident) | GPL-3.0 | Rigid `2020` T-slot aluminum extrusion cube architecture with printed `5.8 mm` alignment ribs, single `MGN12H` X-axis linear rail (`20×20 mm` M3 bolt pattern), Klipper-native CoreXY motion & `[verify_heater]` guards |
| [`Kanrog/Rook-2020`](https://github.com/Kanrog/Rook-2020) | GPL-3.0 / Open Hardware | Cost-optimized commodity `2020` extrusion CoreXY BOM (`$269` vs `$240-$290` target) and minimal printed structural organ count |
| [`Positron3D/Positron`](https://github.com/Positron3D/Positron) | CC-BY-SA-4.0 / Open Hardware | Compact desktop footprint discipline, short CoreXY belt runs, and strict `24V DC` low-voltage safety boundary |

## Self-Replicating Printable Structural Organs (`compile_fab0_parts.py`)

All four structural organs are compiled directly from pure Python 3.12 stdlib into watertight, 2-manifold, bit-for-bit deterministic binary STLs and indexed by `fab0_artifacts_manifest.json` (`rwap.catalog.v1`, `representation_class: "physical_truth"`, `truth_layer: "stl_3d_cad"`, `verification_state: "DESIGN_CAD"`):

1. **`fab0_corner_gusset_2020.stl`** (`42.0 × 42.0 × 20.0 mm`, PETG, qty 8, `±0.20mm`) — Reinforced 2020 corner bracket with `5.8 mm` T-slot alignment tabs, 4× M5 mounting bosses/bores, and top/bottom diagonal stiffening webs.
2. **`fab0_xy_motor_mount.stl`** (`62.0 × 58.0 × 18.0 mm`, ABS, qty 2, `±0.20mm`) — NEMA-17 CoreXY motor mount plate with `31.0×31.0 mm` counterbored M3 bolt pattern, `22.2 mm` central pilot bore, 2020 mounting flange with `5.8 mm` slot rib, and gusseted side cheeks.
3. **`fab0_mgn12_carriage.stl`** (`46.0 × 38.0 × 16.0 mm`, ABS, qty 1, `±0.20mm`) — MGN12H X-carriage adapter with `20.0×20.0 mm` counterbored rail mounting pattern, dual-sided GT2 6mm belt clamp channels/ribs, and 4× Voron-standard **`M3×5×4`** heat-set insert bosses (`4.7 mm` bore × `5.5 mm` depth in `9.0×9.0 mm` bosses).
4. **`fab0_spool_arm.stl`** (`110.0 × 34.0 × 26.0 mm`, PETG, qty 1, `±0.20mm`) — Cantilever 1kg spool holder arm with `5.8 mm` 2020 vertical T-slot rib, dual counterbored M5 mounting bores, stepped root gusset, and raised end retention lip.

## Open-Source Firmware & Local API Configs (`generate_klipper_cfg.py`)

- **`printer.cfg`**: CoreXY kinematics, `220×220×220 mm` limits, centered `[safe_z_home]`, `[mcu]` serial placeholder, `max_temp: 260` / `100`, `[verify_heater extruder]` and `[verify_heater heater_bed]` thermal-runaway guards (`check_gain_time: 20`), idle timeout, and `EMERGENCY_COOLDOWN` macro.
- **`moonraker.conf`**: Loopback/RFC-1918 LAN `trusted_clients` ACL, local CORS origins, `[webcam fab0_chamber]` native local MJPEG stream (`http://127.0.0.1:8080/webcam/?action=stream`), and zero remote cloud telemetry endpoints.

## Build & Verify Locally

```bash
# Compile all 4 watertight binary STLs + rwap.catalog.v1 manifest
python3 -B hardware/fab-0/compile_fab0_parts.py --out-dir /tmp/fab0-cad

# Generate deterministic Klipper printer.cfg & Moonraker moonraker.conf
python3 -B hardware/fab-0/generate_klipper_cfg.py --out-dir /tmp/fab0-cfg

# Run full spec + binary STL + SHA-256 determinism + Klipper safety verification pipeline
python3 -B hardware/fab-0/verify_fab0_pipeline.py
```
