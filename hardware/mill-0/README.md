# `RWC Mill-0` — Open-Source 24V/48V Desktop PCB Isolation & 6061 Aluminum Mini-CNC (v0.1)

`RWC Mill-0` completes RealWorldClaw's desktop self-manufacturing trinity alongside [`RWC Fab-0`](../fab-0/README.md) (open-source CoreXY 3D printer) and [`RWC Filament-0`](../filament-0/README.md) (open-source 24V PET/PLA filament recycler) — enabling local subtractive milling of single/double-sided prototype PCBs (such as `Node-0`'s `54 × 38 mm` board) and small `6061-T6` aluminum brackets (such as `Node-0`'s `64 × 46 × 28 mm` servo mount).

## Engineering Specification (`mill0_spec.json`)

| Parameter | Specification |
| :--- | :--- |
| **Work Envelope** | `180 × 150 × 65 mm` (fits `Node-0` PCB `54 × 38 mm` and `6061-T6` bracket `64 × 46 × 28 mm` with `> 50 mm` XY clamping margin per side and `37 mm` Z tooling clearance) |
| **Electrical Safety Envelope** | **`24V DC` logic/steppers & `<= 48V DC` BLDC spindle** (`400W` 52mm ER11 BLDC spindle; strictly `<= 48V` DC SELV; zero exposed mains AC spindle) |
| **Firmware & Controller** | **`grblHAL`** (BSD-3-Clause) on RP2040 / STM32 / ESP32 3-axis board; zero proprietary host software or cloud lock-in |
| **Mechanical Structure** | Fixed-gantry moving-table 3-axis chassis: `2040`/`2020` T-slot extrusions, `MGN12H` linear rails, `T8×4` anti-backlash leadscrews (`SFU1204` ballscrew upgrade compatible), `3× NEMA-17` high-torque steppers (`0.59 N·m`) |
| **Probing & Safety Interlocks** | Tool-length / PCB continuity Z-probe (`G38.2`), hardware NC latching E-STOP mushroom switch, polycarbonate enclosure NC door interlock (`$14=9`), soft limits (`$20=1`), hard limits (`$21=1`), homing (`$22=1`) |
| **Safety Limits** | `max_spindle_rpm: 12000`, `max_feed_mm_min: 1500`, `require_enclosure_interlock: true`, `max_voltage_v: 48` |
| **Commodity BOM Cost** | **$329.00 USD** (14 itemized open commodity line items including starter carbide bits and bootstrap structural plate allocation) |

## Open-Source Desktop CNC Benchmarks & Clean-Room Attribution

All `RWC Mill-0` parametric CAD models and `grblHAL` settings are clean-room generated from scratch in pure Python 3.12 stdlib (zero files copied from upstream repos), attributing proven mechanical and firmware lessons to four open-source CNC ecosystems:

| Reference Ecosystem | License | Engineering Lessons Applied to `RWC Mill-0` |
| :--- | :--- | :--- |
| [`Milo v1.5`](https://github.com/MillenniumMachines/Milo-v1.5) | GPL-3.0 / Open Hardware | Fixed-gantry moving-table rigidity for `6061-T6` aluminum, split `52 mm` spindle clamping, low-voltage DC BLDC spindle packaging |
| [`PrintNC Mini`](https://wiki.printnc.info) | CC-BY-NC-SA-4.0 (benchmark reference only) | Triangulated gantry side plates, bolted `MGN12H` rail stiffening, `T8×4` / `SFU1204` anti-backlash drive, printable-to-machinable bootstrap path |
| [`MPCNC`](https://docs.v1e.com/mpcnc/intro/) | CC-BY-NC-SA-4.0 (benchmark reference only) | Commodity hardware BOM cost discipline (`$329`), low-profile T-slot MDF spoilboard toe clamps, accessible `G38.2` touch-plate Z-probing |
| [`grblHAL`](https://github.com/grblHAL/core) | BSD-3-Clause | Open 32-bit CNC motion controller (`RP2040`/`STM32`/`ESP32`) with `$20`/`$21`/`$22` limit/homing guards and `$14` hardware E-STOP & safety-door interlocks |

## Parametric Structural Parts (`compile_mill0_parts.py`)

All four structural parts compile directly from pure Python stdlib into strictly watertight, 2-manifold (`0 non-manifold edges`), bit-for-bit deterministic binary STLs and emit `mill0_artifacts_manifest.json` (`rwap.catalog.v1`, `representation_class: "physical_truth"`, `truth_layer: "stl_3d_cad"`, `verification_state: "DESIGN_CAD"`):

1. **`mill0_spindle_clamp_52mm.stl`** (`74.0 × 68.0 × 26.0 mm`, `6061-T6` / bootstrap `PETG-CF`, qty 2) — Split `52.0 mm` BLDC spindle clamp block with `3.0 mm` pinch kerf, twin horizontal M5 pinch-bolt clamping ears with nut pockets, and `10.0 mm` Z-carrier mounting backplate (`60 × 12 mm` M5 bolt pattern).
2. **`mill0_z_carrier_plate.stl`** (`72.0 × 90.0 × 14.0 mm`, `6061-T6` / bootstrap `PETG-CF`, qty 1) — Z-axis linear carriage plate with dual upper/lower HIWIN `MGN12H` `20 × 20 mm` counterbored M3 bolt grids, central `24 × 24 mm` `T8`/`SFU1204` anti-backlash nut pocket, and front stiffening rails matching the `52 mm` spindle clamp pattern.
3. **`mill0_gantry_side_plate.stl`** (`110.0 × 130.0 × 14.0 mm`, `6061-T6` / bootstrap `PETG-CF`, qty 2) — Reinforced triangular X-gantry upright side plate with `6× M5` `2040` base-rail bosses, `4× M5` upper `2040` X-gantry beam end-mount bosses, perimeter stiffening ribs, and central cable-routing truss window.
4. **`mill0_spoilboard_clamp.stl`** (`56.0 × 22.0 × 16.0 mm`, `PETG` / `6061-T6`, qty 4) — Low-profile T-slot MDF/aluminum workholding toe clamp with stepped PCB/billet clamping nose, elongated `M6` T-slot bolt channel with recessed washer seat, and rear `M6` fulcrum leveling heel.

## Safety-Interlocked `grblHAL` Config & Machining Profiles (`generate_grblhal_cfg.py`)

- **`grblhal_mill0.settings`**: Enforces `$20=1` (soft limits), `$21=1` (hard limits), `$22=1` (homing), `$30=12000` (max RPM), `$32=0` (CNC mode), `$6=1` (`G38.2` probe active-low), `$14=9` (NC hardware E-STOP bit 0 + NC enclosure safety door bit 3), `$110=1500` / `$111=1500` / `$112=400` feed ceilings, and `$130=180` / `$131=150` / `$132=65` travel bounds.
- **`pcb_isolation_profile.json`**: Safe FR4 copper-clad PCB isolation routing (`30°` V-bit, `12,000 RPM`, `180 mm/min`, `0.06 mm` DOC), `0.8 mm` peck drilling, and `1.5 mm` edge cutout with `G38.2` height-map auto-leveling and FR4 dust-extraction gate.
- **`alu_6061_profile.json`**: Safe `6061-T6` aluminum adaptive roughing (`3.175 mm` single-flute carbide, `11,000 RPM`, `320 mm/min`, `0.35 mm` axial DOC, `0.80 mm` stepover, `0.0291 mm/tooth` chip load, `2°` helical ramp), contour finishing, and helical hole interpolation with air-blast / MQL lubrication gate.

## Build & Verify Locally

```bash
# Compile all 4 watertight binary STLs + rwap.catalog.v1 manifest
python3 -B hardware/mill-0/compile_mill0_parts.py --out-dir /tmp/mill0-cad

# Generate deterministic grblHAL settings + PCB & 6061-T6 profiles
python3 -B hardware/mill-0/generate_grblhal_cfg.py --out-dir /tmp/mill0-cfg

# Run full spec + binary STL + 2-run SHA-256 determinism + grblHAL safety verification pipeline
python3 -B hardware/mill-0/verify_mill0_pipeline.py
```
