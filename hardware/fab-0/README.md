# `RWC Fab-0` — Open-Source Self-Replicating 12-Part CoreXY 3D Printer (v0.2)

`RWC Fab-0` is RealWorldClaw's complete, open-source, self-replicating **12-part / 21-piece** desktop CoreXY 3D printer kit designed so physical fabrication never depends on closed-source proprietary printers or cloud ecosystems.

For step-by-step frame squaring, heat-set insert order, CoreXY belt routing/tensioning, `24V DC` wiring safety, and Klipper first-boot commands, see **[`ASSEMBLY_GUIDE.md`](ASSEMBLY_GUIDE.md)**.

## Engineering Specification (`fab0_spec.json`)

| Parameter | Specification |
| :--- | :--- |
| **Build Volume** | `220 × 220 × 220 mm` |
| **Kinematics** | CoreXY (`GT2` 6mm fiberglass belts @ `110 Hz` / `150 mm` span, 20T pulleys, 3× `MGN12H` 300mm linear rails, 4× `NEMA-17` steppers) |
| **Frame** | Commodity `2020` T-slot aluminum extrusions (`340 × 340 × 360 mm` outer cube, `<= 0.5 mm` diagonal squareness tolerance) + printed structural organs (`5.8 mm` slot alignment ribs) |
| **Electrical Safety Envelope** | **`24V DC` only** (strictly `<= 48V` DC safety ceiling; zero exposed mains AC on moving gantry; 15A DC fuse) |
| **Thermal Safety Limits** | Nozzle `<= 260 °C`, Heated Bed `<= 100 °C`, `[verify_heater]` thermal-runaway gain check `20 s` |
| **Controller & Firmware** | **BTT SKR Pico (RP2040) / Open STM32-RP2040** 4-driver MCU board (TMC2209 UART) on `35 mm` DIN rail + **Klipper** + **Moonraker** (GPL-3.0, zero cloud lock-in, native local MJPEG chamber camera) |
| **Self-Replication Print Spec** | `0.4 mm` nozzle, `0.2 mm` layer height, **4 walls**, **40% gyroid infill**, PETG/ABS, 34× Voron-standard **`M3×5×4`** brass heat-set inserts (`4.7 mm` CAD bore) |
| **Full 12-Part Kit Mass & Time** | **`461.62 g`** across **12 unique organs / 21 pieces**, **`24.0 h`** (`1,440 min`) print time, **`20.98`** (`21` recommended) `1.5 L` PET bottles via [`RWC Filament-0`](../filament-0/README.md) (`~22 g` usable PET filament/bottle) |
| **Commodity BOM Cost** | **$271.00 USD** (15 itemized open commodity line items, including full 12-part self-replication filament allocation) |

## Open-Source CoreXY Benchmarks & Clean-Room Attribution

All 12 `RWC Fab-0` parametric CAD files are clean-room generated from scratch in pure Python 3.12 stdlib (zero files copied from upstream repos), informed by proven mechanical lessons from four landmark open-source CoreXY ecosystems:

| Reference Ecosystem | License | Engineering Lessons Applied to `RWC Fab-0` |
| :--- | :--- | :--- |
| [`VoronDesign/Voron-0`](https://github.com/VoronDesign/Voron-0) | GPL-3.0 | Standard **`M3×5×4`** brass heat-set insert bosses (`4.7 mm` CAD bore, `>= 9.0 mm` boss OD), structural print spec (`0.4 mm` nozzle, `0.2 mm` layer, `4` walls, `40%` gyroid infill in ABS/PETG), compact Stealthburner-inspired dual part-cooling shroud |
| [`VoronDesign/Voron-Trident`](https://github.com/VoronDesign/Voron-Trident) | GPL-3.0 | Rigid `2020` T-slot aluminum extrusion cube architecture with printed `5.8 mm` alignment ribs, `MGN12H` gantry with dual stacked GT2 belt XY joiners and front tensioners, `35 mm` DIN-rail electronics bay, and Klipper `[verify_heater]` guards |
| [`Kanrog/Rook-2020`](https://github.com/Kanrog/Rook-2020) | GPL-3.0 / Open Hardware | Cost-optimized commodity `2020` extrusion CoreXY BOM (`$271` vs `$240–$290` target) and clean self-replicating 12-organ structural kit |
| [`Positron3D/Positron`](https://github.com/Positron3D/Positron) | CC-BY-SA-4.0 / Open Hardware | Compact desktop footprint discipline, short CoreXY belt runs, and strict `24V DC` low-voltage safety boundary |

## Complete 12-Part Self-Replicating Printable Kit (`compile_fab0_parts.py`)

All 12 structural organs compile directly from pure Python 3.12 stdlib into strictly watertight (`0` non-manifold edges, single connected solid), bit-for-bit deterministic binary STLs indexed by `fab0_artifacts_manifest.json` (`rwap.catalog.v1`, `representation_class: "physical_truth"`, `truth_layer: "stl_3d_cad"`, `verification_state: "DESIGN_CAD"`):

| # | STL Artifact | Bounds (mm) | Mat | Qty | Mass / pc | Total Mass | Time (min) | Key Mechanical Features |
| :-: | :--- | :--- | :-: | :-: | :-: | :-: | :-: | :--- |
| 1 | `fab0_corner_gusset_2020.stl` | `42 × 42 × 20` | PETG | 8 | `11.24 g` | `89.92 g` | `38 × 8` | `5.8 mm` 2020 T-slot alignment tabs, 4× M5 bosses, top/bottom shear webs |
| 2 | `fab0_xy_motor_mount.stl` | `62 × 58 × 18` | ABS | 2 | `21.97 g` | `43.94 g` | `64 × 2` | NEMA-17 `31×31 mm` counterbored pattern, `22.2 mm` pilot bore, 2020 flange + cheeks |
| 3 | `fab0_mgn12_carriage.stl` | `46 × 38 × 16` | ABS | 1 | `10.48 g` | `10.48 g` | `42` | `MGN12H` `20×20 mm` mount, GT2 belt clamps, 4× Voron `M3×5×4` diamond toolhead bosses |
| 4 | `fab0_spool_arm.stl` | `110 × 34 × 26` | PETG | 1 | `31.94 g` | `31.94 g` | `82` | `5.8 mm` 2020 vertical rib, 2× M5 counterbores, stepped root gusset, end retention lip |
| 5 | `fab0_front_idler_left.stl` | `56 × 36 × 34` | ABS | 1 | `27.51 g` | `27.51 g` | `84` | Left 2020 front corner GT2 20T belt tensioner clevis, M5 shaft bore, 4× `M3×5×4` bosses |
| 6 | `fab0_front_idler_right.stl` | `56 × 36 × 34` | ABS | 1 | `27.51 g` | `27.51 g` | `84` | True X-mirrored right-hand GT2 20T front belt tensioner clevis, 4× `M3×5×4` bosses |
| 7 | `fab0_xy_joiner_left.stl` | `64 × 56 × 36` | ABS | 1 | `26.51 g` | `26.51 g` | `88` | Left Y-to-X `MGN12H` gantry joiner, dual stacked `9 mm` GT2 belt bays, X-beam C-saddle |
| 8 | `fab0_xy_joiner_right.stl` | `64 × 56 × 36` | ABS | 1 | `26.51 g` | `26.51 g` | `88` | True X-mirrored right Y-to-X `MGN12H` joiner with dual stacked GT2 belt bays |
| 9 | `fab0_z_motor_mount.stl` | `96 × 58 × 22` | ABS | 1 | `42.62 g` | `42.62 g` | `124` | Bottom 2020 NEMA-17 Z mount, `22.2 mm` T8 coupler bore, dual `8.2 mm` rod sockets (`74 mm` spacing) |
| 10 | `fab0_z_nut_block.stl` | `102 × 48 × 24` | ABS | 1 | `44.22 g` | `44.22 g` | `132` | T8 brass anti-backlash flange nut carrier (`16 mm` BCD), dual `LM8UU` cradles (`74 mm`), 4× `M3×5×4` bed-arm deck |
| 11 | `fab0_toolhead_duct_24v.stl` | `56 × 48 × 58` | ABS | 1 | `34.70 g` | `34.70 g` | `128` | Compact `24V` `4010` hotend bezel + hollow `5015` Stealthburner-inspired twin part-cooling ducts |
| 12 | `fab0_mcu_din_mount.stl` | `94 × 68 × 18` | PETG | 2 | `27.88 g` | `55.76 g` | `78 × 2` | `35 mm` DIN-rail snap bracket + M5 fallback, SKR Pico (`77×48 mm`) & Pi Zero 2W (`58×23 mm`) standoffs |
| — | **Full Self-Replication Kit** | — | — | **21** | — | **`461.62 g`** | **`1,440` (`24.0 h`)** | **`20.98` (`21` recommended) 1.5L PET bottles via `Filament-0` (`22 g/bottle`)** |

## Open-Source Firmware & Local API Configs (`generate_klipper_cfg.py`)

- **`printer.cfg`**: CoreXY kinematics, `220 × 220 × 220 mm` limits, centered `[safe_z_home]`, `[mcu]` serial placeholder, `max_temp: 260` / `100`, `[verify_heater extruder]` and `[verify_heater heater_bed]` thermal-runaway guards (`check_gain_time: 20`), idle timeout, and `EMERGENCY_COOLDOWN` macro.
- **`moonraker.conf`**: Loopback/RFC-1918 LAN `trusted_clients` ACL, local CORS origins, `[webcam fab0_chamber]` native local MJPEG stream (`http://127.0.0.1:8080/webcam/?action=stream`), and zero remote cloud telemetry endpoints.

## Build & Verify Locally

```bash
# Compile all 12 watertight binary STLs + rwap.catalog.v1 manifest + kit summary
python3 -B hardware/fab-0/compile_fab0_parts.py --out-dir /tmp/fab0-cad

# Generate deterministic Klipper printer.cfg & Moonraker moonraker.conf
python3 -B hardware/fab-0/generate_klipper_cfg.py --out-dir /tmp/fab0-cfg

# Run full spec + 12 binary STLs + SHA-256 determinism + assembly guide + Klipper safety pipeline
python3 -B hardware/fab-0/verify_fab0_pipeline.py
```
