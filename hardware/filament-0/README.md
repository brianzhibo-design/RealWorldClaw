# `RWC Filament-0` — Open-Source 24V Desktop Filament Extruder (拉丝机)

`RWC Filament-0` closes RealWorldClaw's physical consumables loop with a safe, low-voltage (**24V DC**, strictly `<= 48V` DC, **zero mains AC heating**) open-source desktop filament maker—complete with watertight 3D-printable structural CAD, a manufacturable 2-layer **62 × 42 mm 24V Controller PCB** (RS-274X Gerbers + JLCPCB Top-only Economic PCBA BOM/CPL), and auditable **RP2040 / ESP32-S3 firmware**—that converts waste PET beverage bottles (spiral ribbon pulltrusion) and granulated scrap PLA/PETG prints (optional auger upgrade) into closed-loop **`1.75 mm ± 0.05 mm`** 3D-printer filament.

## Open-Source Hardware Benchmarks & Clean-Room Attribution

All mechanical CAD in `compile_filament0_parts.py` and electronics CAM in `compile_filament0_pcb.py` are **100% clean-room original parametric Python** (zero copied or derived third-party STL/STEP/Gerber files). Engineering parameters and physics models are benchmarked against proven community PET pulltrusion projects with honest upstream license attribution:

- **[PETamentor2](https://petamentor2.com)** (Ondřej Šraitr — *upstream CC BY-NC-ND; benchmark reference only, zero copied/derived files*): validated drilled **`1.50–1.60 mm` brass pulltrusion die** exploiting PET Barus **die swell** (`1.55 mm -> 1.75 mm`), and **`~7 RPM` high-torque slow traction drive** (`608ZZ` bearings + `M8` rod, ~45 min per 1.5L bottle).
- **[joshuartaylor/TheRecreator3D](https://github.com/joshuartaylor/TheRecreator3D)** (Joshua Taylor — *upstream custom `license.txt`; benchmark reference only, clean-room implementation*): 2020 extrusion modular desktop layout, **`240–255°C` PET pulltrusion temperature window**, and bottle-wall calibrated spiral ribbon cutting.
- **[OrgovanGeza/PET-to-Filament](https://github.com/OrgovanGeza/PET-to-Filament)** (Geza Orgovan — *no explicit OSI license file; benchmark reference only, zero copied files*): bearing-guided cutter stability, dedicated **post-nozzle 24V cooling fan** to rapidly freeze extruded diameter before metrology/winding, and hardware power switching.

## Key Engineering & Safety Guarantees

- **Strict Low-Voltage DC Envelope (`<= 48V` DC)**: Powered exclusively by an external UL/CE-listed **24V 10A (240W)** SELV power brick driving a **24V 50W** ceramic cartridge heater through an **AOD4184A (40V 50A)** low-side MOSFET with fail-open 10k gate pulldown, SS34 flyback diode, inline thermal-cutoff fuse header, and physical NC E-STOP switch. Zero 110V/220V mains heating elements.
- **Proven PET Die-Swell & Dynamic Ribbon Width Physics**:
  - **Brass Die Orifice**: `1.55 mm` (`1.50–1.60 mm` range) so molten PET expands via die swell (`B ≈ 1.129`) to `1.75 ± 0.05 mm` under hot tension, immediately frozen by the **24V post-nozzle cooling fan**.
  - **Dynamic Ribbon Cutter Formula**: $w_{\text{mm}} = \pi (1.75 / 2)^2 / t_{\text{wall}}$ (`~9.62 mm` for a `0.25 mm` soda bottle wall; `~8.59 mm` for a `0.28 mm` wall; adjustable `7.0–10.0 mm` cutter tower slot).
  - **High-Torque Slow Traction Drive**: `~7 RPM` geared traction motor (`4:1` spur reduction onto `52 mm` spool core on `608ZZ` bearings + `M8` spindle rod, `~4.765 mm/s` linear pull speed, `~45 min` per 1.5L PET bottle).
- **Fail-Closed Latched Thermal Interlocks**: Dual redundant NTC 100K glass-bead thermistors (Steinhart-Hart 3-point curve with `4.7k` pull-ups) enforce immediate latched E-STOP (`heater_pwm = 0.0` permanently until explicit `RESET_ESTOP CONFIRM` when cooled `< 50.0°C`; 24V cooling fan forced to `100%`; stepper driver disabled) on:
  - `ESTOP_THERMAL_RUNAWAY`: open/shorted thermistor (`< 5.0°C`), non-finite reading, or stalled heating over `15.0 s` (`15000 ms`) window.
  - `ESTOP_SENSOR_DISAGREE`: dual-thermistor delta `> 12.0°C`.
  - `ESTOP_OVERTEMP`: temperature exceeding **`265.0°C`** hard cutoff (**`245°C`** PET pulltrusion / **`185°C`** PLA extrusion operating setpoints).
  - `ESTOP_HARDWARE_SWITCH` / `ESTOP_SERIAL_CMD`: hardware NC E-STOP interrupt or serial `ESTOP` command.
- **Closed-Loop `1.75 mm ± 0.05 mm` Traction Control**: Inline dual-axis Hall/optical lever caliper gauge (`0.01 mm` resolution, ADS1115 over I2C) feeds a 20 Hz PI velocity loop controlling the traction spooler (`d = d_orifice * B_swell * sqrt(k_w * v_ref / v_pull)`), rejecting `±8%` PET ribbon-width step disturbances back inside `< 0.03 mm` steady-state error.
- **Manufacturable 24V Controller PCB (`DESIGN_CAD` / `BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED`)**:
  - `62.0 × 42.0 mm` 2-layer FR-4 board (`1.6 mm` thickness, 4× M3 corner mounting holes), **100% single-sided Top-only JLCPCB Economic PCBA eligible** (`43` real LCSC `Cxxxxx` parts, `0` courtyard collisions, `0` same-layer trace crossings).
  - Integrates `ESP32-S3-WROOM-1`, `TPS5430DDAR` 24V→5V buck + `AMS1117-3.3` LDO, dual `AOD4184A` MOSFET channels (24V heater + 24V cooling fan with `SS34` flyback & 10k gate pulldowns), TMC2209/A4988 stepper header, dual independent NTC 100K ADC headers with `4.7k` pull-ups & RC filters, Qwiic `1.75 mm` diameter gauge header, series thermal-cutoff fuse header, tactile E-STOP switch, and 3 status LEDs.
  - *Honesty Note*: Tagged `BENCH_PROTOTYPE_ERC_REVIEW_REQUIRED` — perform schematic ERC and bench continuity/bring-up checks before paid production or energizing 24V heaters.
- **Commodity BOM**: `~$91.50` base PET bottle pulltruder + `~$94.50` optional scrap PLA/PETG auger pellet extruder module (`$186.00` combined).

## Files in `hardware/filament-0/`

| File | Purpose |
| --- | --- |
| `filament0_spec.json` | Complete engineering spec, benchmarked `reference_projects[]`, safety policy, thermal envelope, diameter gauge spec, commodity BOM, and 4 printable parts catalog. |
| `compile_filament0_parts.py` | Pure Python 3.12 stdlib parametric binary STL CAD compiler generating all 4 watertight structural parts + deterministic `filament0_artifacts_manifest.json` (`rwap.catalog.v1`, `truth_layer: "stl_3d_cad"`, `verification_state: "DESIGN_CAD"`). |
| `compile_filament0_pcb.py` | Pure Python 3.12 stdlib 2-layer `62 × 42 mm` 24V Controller PCB compiler outputting `gerbers_jlc.zip` (7 RS-274X Gerber X2 layers + Excellon 2 drill), Top-only `bom_jlc.csv` & `cpl_jlc.csv`, `filament0_pcb_top.svg` / `filament0_pcb_bottom.svg`, `rwc_filament0.kicad_pcb`, and `filament0_pcb_manifest.json` (`rwap.catalog.v1`, `truth_layer: "gerber_2d_cam"`). |
| `firmware/filament0_controller.ino` | Real auditable RP2040 / ESP32-S3 Arduino C++ firmware implementing dual-NTC Steinhart-Hart sensing, fail-closed latched E-STOP, PET (`245°C`) / PLA (`185°C`) thermal PID, `1.55 → 1.75 mm` die-swell traction PI, 2 Hz `RWUP v1` JSON telemetry (`115200` baud), and safe serial commands (`ESTOP`, `SET_MODE PET\|PLA`, `RESET_ESTOP CONFIRM`, `STATUS`). |
| `closed_loop_controller.py` | Pure Python 3.12 stdlib deterministic thermal + die-swell pulltrusion physics simulator, dynamic bottle-wall ribbon width calculator, fail-closed safety interlock verifier, and `firmware_control_profile.json` exporter for RP2040 / ESP32-S3. |
| `verify_filament0_pipeline.py` | End-to-end verification suite auditing spec/BOM/voltage safety, deterministic 4-part STL compilation, deterministic `62 × 42 mm` PCB Gerber/DFM/PCBA pack, `±8%` diameter disturbance convergence, thermal fault-injection cutoffs, and firmware static safety invariants. |

## Printable Structural Modules (`DESIGN_CAD`)

1. `filament0_bottle_cutter_jig.stl` (`78.0 × 52.0 × 36.0 mm`, PETG): PET bottle spiral ribbon cutter tower with vertical `M8`/`608ZZ`-compatible bottle spindle bore and stepped 7–10 mm adjustable blade slot.
2. `filament0_nozzle_block_mount.stl` (`58.0 × 44.0 × 24.0 mm`, ASA / PETG-CF + fiberglass washer): Insulated 2020-extrusion heatbreak & brass `1.55 mm` pulltrusion die mount bracket.
3. `filament0_diameter_sensor_housing.stl` (`54.0 × 38.0 × 22.0 mm`, PETG): Inline dual-axis Hall/optical `1.75 mm` filament diameter gauge body with end-to-end `4.2 mm` PTFE guide tunnel.
4. `filament0_spool_winder_hub.stl` (`68.0 × 68.0 × 26.0 mm`, PETG): 32-tooth geared NEMA-17 traction spooler drive hub (`~7 RPM` high-torque drive) with `5 mm` keyed D-shaft bore, `52 mm` spool drum, and retention flange.

## Run Locally

```bash
# 1. Compile all 4 watertight binary STLs + rwap.catalog.v1 manifest
python3 -B hardware/filament-0/compile_filament0_parts.py --out-dir /tmp/filament0-cad

# 2. Compile 62x42 mm 24V Controller PCB (RS-274X Gerbers, JLC Top-only BOM/CPL, SVGs & RWAP manifest)
python3 -B hardware/filament-0/compile_filament0_pcb.py --out-dir /tmp/filament0-pcb

# 3. Run closed-loop thermal & 1.75mm diameter simulations + export firmware profile
python3 -B hardware/filament-0/closed_loop_controller.py --out-dir /tmp/filament0-fw

# 4. Run full CI verification pipeline (CAD + PCB + Physics + Firmware Safety Audit)
python3 -B hardware/filament-0/verify_filament0_pipeline.py
```
