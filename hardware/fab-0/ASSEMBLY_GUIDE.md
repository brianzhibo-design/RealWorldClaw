# `RWC Fab-0` Complete 12-Part CoreXY Assembly Guide

This practical build manual covers mechanical assembly, heat-set insert order, CoreXY GT2 belt routing & tensioning, `24V DC` electrical safety, and Klipper first-boot verification for the complete **12-part / 21-piece** `RWC Fab-0` self-replicating CoreXY printer (`220 × 220 × 220 mm` build volume, `340 × 340 × 360 mm` outer 2020 frame).

---

## 1. Printed Kit Pre-Flight Check & Filament Budget

Compile all 12 watertight binary STLs before slicing:

```bash
python3 -B hardware/fab-0/compile_fab0_parts.py --out-dir /tmp/fab0-cad
```

- **Required Print Spec**: `0.4 mm` nozzle, `0.2 mm` layer height, **4 wall loops**, **5 top/bottom layers**, **40% gyroid infill**, PETG/ABS (ABS/ASA strongly recommended for `fab0_toolhead_duct_24v.stl`, `fab0_xy_motor_mount.stl`, `fab0_xy_joiner_*`, and `fab0_z_motor_mount.stl`).
- **Full Kit Totals**: **12 unique parts** / **21 printed pieces**, **`461.62 g`** net mass, **`24.0 h`** (`1,440 min`) total print time.
- **Circular `RWC Filament-0` Feedstock Parity**: At **`22.0 g`** usable `1.75 mm` PET filament per `1.5 L` beverage bottle, the full kit equals **`20.98` bottles** (**21 bottles** recommended to source).
- **Caliper Dimensional Gate**: Verify printed `5.8 mm` T-slot ribs, `4.7 mm` heat-set insert bores, and `MGN12H` `20.0 × 20.0 mm` bolt spacing stay within **`±0.20 mm`** before assembly.

| # | STL File | Qty | Material | Bounds (mm) | Mass / pc | M3×5×4 Inserts |
| :-: | :--- | :-: | :-: | :--- | :-: | :-: |
| 1 | `fab0_corner_gusset_2020.stl` | 8 | PETG | `42 × 42 × 20` | `11.24 g` | `0` |
| 2 | `fab0_xy_motor_mount.stl` | 2 | ABS | `62 × 58 × 18` | `21.97 g` | `0` |
| 3 | `fab0_mgn12_carriage.stl` | 1 | ABS | `46 × 38 × 16` | `10.48 g` | `4` |
| 4 | `fab0_spool_arm.stl` | 1 | PETG | `110 × 34 × 26` | `31.94 g` | `0` |
| 5 | `fab0_front_idler_left.stl` | 1 | ABS | `56 × 36 × 34` | `27.51 g` | `4` |
| 6 | `fab0_front_idler_right.stl` | 1 | ABS | `56 × 36 × 34` | `27.51 g` | `4` |
| 7 | `fab0_xy_joiner_left.stl` | 1 | ABS | `64 × 56 × 36` | `26.51 g` | `2` |
| 8 | `fab0_xy_joiner_right.stl` | 1 | ABS | `64 × 56 × 36` | `26.51 g` | `2` |
| 9 | `fab0_z_motor_mount.stl` | 1 | ABS | `96 × 58 × 22` | `42.62 g` | `2` |
| 10 | `fab0_z_nut_block.stl` | 1 | ABS | `102 × 48 × 24` | `44.22 g` | `4` |
| 11 | `fab0_toolhead_duct_24v.stl` | 1 | ABS | `56 × 48 × 58` | `34.70 g` | `4` |
| 12 | `fab0_mcu_din_mount.stl` | 2 | PETG | `94 × 68 × 18` | `27.88 g` | `4 × 2 = 8` |
| **Total** | **12 unique organs** | **21 pcs** | PETG/ABS | — | **`461.62 g`** | **`34 inserts`** |

---

## 2. Voron-Standard `M3×5×4` Heat-Set Insert Installation Order

Install **all 34 brass `M3×5×4` inserts** (`4.7 mm` CAD bore × `5.5 mm` depth) **before bolting any sub-assembly to the frame** so no insert pocket is obstructed by extrusions or belts.

- **Soldering Iron Temperature**: `225–235 °C` for PETG/recycled PET; `245–260 °C` for ABS/ASA.
- **Technique**: Use a dedicated M3 heat-set tip, press straight down (`<= 2°` tilt) until the brass flange sits **`0.1–0.2 mm` below** the printed boss face, immediately flatten any melted ridge against a cool steel plate, and allow **15 seconds** to solidify before test-threading an M3 screw.

**Recommended Order (easiest to tightest clearances):**
1. **`fab0_mcu_din_mount` (×2, 8 inserts)**: 4× SKR Pico outer standoffs (`77.0 × 48.0 mm` pattern) per bracket. *(Inner `58.0 × 23.0 mm` Pi Zero 2 W bosses take M2.5 screws directly—do not heat-set.)*
2. **`fab0_z_nut_block` (4 inserts)**: 4× top pockets on the forward heated-bed arm flange (`z = 20 mm` face).
3. **`fab0_z_motor_mount` (2 inserts)**: 2× front locking pockets on the left/right 8mm smooth-rod clamp towers.
4. **`fab0_front_idler_left` & `fab0_front_idler_right` (8 inserts total)**: 2× top pockets + 2× bottom pockets on each front tensioner bulkhead.
5. **`fab0_xy_joiner_left` & `fab0_xy_joiner_right` (4 inserts total)**: 2× top-deck spine pockets per joiner (endstop / cable-chain mounts).
6. **`fab0_mgn12_carriage` (4 inserts)**: 4× diamond-pattern raised toolhead bosses (`±10.0 mm X`, `±13.0 mm Z`). Keep bores strictly perpendicular so `fab0_toolhead_duct_24v` mates cleanly.
7. **`fab0_toolhead_duct_24v` (4 inserts)**: 4× front `4010` hotend fan bezel corners (`32.0 × 32.0 mm` pattern).

---

## 3. 2020 Aluminum Frame Assembly & Squareness Tolerance (`<= 0.5 mm`)

**Extrusion Cut List**:
- `10×` `340 mm` 2020 extrusions (4× bottom perimeter, 4× top perimeter, 1× X-axis gantry beam, 1× lower electronics-bay cross-member)
- `4×` `360 mm` 2020 extrusions (4× vertical Z corner uprights)

**Step-by-Step Squaring Procedure**:
1. Work on a verified flat reference surface (tempered glass, marble tile, or flat benchtop).
2. Assemble the bottom `340 × 340 mm` square first using `4× fab0_corner_gusset_2020`, `M5×10` SHCS, and 2020 T-nuts. Seat the `5.8 mm` alignment tabs completely inside the extrusion slots before snugging bolts.
3. Attach the `4× 360 mm` vertical Z uprights and the top `340 × 340 mm` perimeter using the remaining `4× fab0_corner_gusset_2020` (leave bolts finger-tight until squareness is verified).
4. **Squareness Measurement Gate (`<= 0.5 mm` diagonal diff)**:
   - Measure both face diagonals (`D1`, `D2`) on **all 6 faces** (bottom, top, front, rear, left, right) AND the two internal 3D space diagonals using a steel tape or tramming rod.
   - Require:
     $$|D_1 - D_2| \le 0.5\text{ mm} \quad \text{on every face and space diagonal}$$
   - Nudge corners gently until all differences are `<= 0.5 mm`, then torque all 32 corner gusset M5 bolts in an alternating star pattern and re-verify diagonals.
   - Confirm zero corner rock when pressing diagonally opposite top corners on the flat reference surface.

---

## 4. Motion Sub-Assemblies (MGN12H Rails, Gantry, Z-Axis & Toolhead)

1. **Linear Rails (`3× MGN12H 300 mm`)**: Flush factory shipping oil with isopropyl alcohol, pack carriage balls with NLGI #2 EP2 lithium grease, and install two Y-rails centered on top of the left/right upper 2020 beams (`M3×8` SHCS + M3 T-nuts, every second hole). Do not let carriage blocks slide off rails without retaining clips.
2. **CoreXY Gantry Bridge**:
   - Bolt `fab0_xy_joiner_left` and `fab0_xy_joiner_right` to the left/right Y `MGN12H` blocks (`4× M3×8` SHCS per block, seated in the `27.2 mm` underside registration channel).
   - Slide the `340 mm` X-axis 2020 beam into both joiners' top/bottom C-saddle jaws (`5.8 mm` alignment ribs seated), secure with `M5` end-tap blind-joint bolts + top/bottom `M5` T-nut clamps, and confirm smooth single-finger Y travel across the entire `220 mm` stroke.
   - Bolt the third `MGN12H` rail to the front face of the X-beam, then mount `fab0_mgn12_carriage` (`4× M3×8` SHCS).
3. **Rear Motors & Front Idlers**:
   - Bolt `2× fab0_xy_motor_mount` to the rear top 2020 corners (`M5×10` SHCS + T-nuts) and mount NEMA-17 **Motor A (right-rear)** and **Motor B (left-rear)** with `20T` GT2 drive pulleys aligned to the upper (`z = 25.5 mm`) and lower (`z = 10.5 mm`) belt planes respectively.
   - Bolt `fab0_front_idler_left` and `fab0_front_idler_right` to the front top 2020 corners. Populate each front idler and each XY joiner's front/rear stacked bays with `20T` GT2 idlers (toothed on toothed side, smooth on flat back) on `M5` shoulder/SHCS pins with `1 mm` shim washers.
4. **Z-Axis (`74.0 mm` Matched Rod Spacing)**:
   - Bolt `fab0_z_motor_mount` to the rear lower 2020 frame beam, mount the Z NEMA-17 stepper + `5×8 mm` shaft coupler, and seat both `8 × 320 mm` linear rods into the blind `8.2 mm` sockets (`74.0 mm` center spacing) locked with `M3×8` set screws into the heat-set inserts.
   - Press `2× LM8UU` bearings down onto the `2 mm` retaining steps in `fab0_z_nut_block` (`74.0 mm` exact matching spacing), install the T8 brass anti-backlash flange nut (`4× M3×10` bolts + nuts on `16 mm` BCD), slide onto the rods & `T8×8` leadscrew, and verify zero binding across full `220 mm` Z travel before bolting the `24V` heated-bed arm to the 4× `M3×5×4` bed-arm inserts.
5. **Toolhead & Spool Arm**:
   - Bolt `fab0_toolhead_duct_24v` onto `fab0_mgn12_carriage` using `4× M3×10` SHCS in the matched diamond pattern (`±10 mm X`, `±13 mm Z`), mount the `24V 4010` hotend fan (blowing **into** the heatsink) and top `24V 5015` radial part-cooling blower, and mount `fab0_spool_arm` to a rear vertical 2020 upright.

---

## 5. CoreXY GT2 Belt Routing & Tension Formula

Route two equal-length **`GT2 6 mm` fiberglass-core belts** (`~1.85 m` per loop from the 4m kit) on cleanly separated vertical planes so belts never rub or cross in the same channel:

```text
  [Front-Left Idler] ============ (Front Span) ============ [Front-Right Idler]
          |                                                          |
   (Lower B-Belt                                              (Upper A-Belt
    z = 10.5 mm)                                               z = 25.5 mm)
          |                                                          |
  [XY Joiner L] --< Lower B-Clamp [X-Carriage] Upper A-Clamp >-- [XY Joiner R]
          |                                                          |
          |                                                          |
  [Motor B (Left-Rear)]                                  [Motor A (Right-Rear)]
```

- **Upper Belt (A — Right-Rear Motor, `z = 25.5 mm` plane)**: X-Carriage upper-right clamp -> Right XY Joiner upper front idler -> Front-Right Idler -> Right XY Joiner upper rear idler -> Motor A (`20T` pulley) -> back around Left-Rear/Left XY Joiner upper bays -> X-Carriage upper-left clamp.
- **Lower Belt (B — Left-Rear Motor, `z = 10.5 mm` plane)**: Mirror of Belt A on the lower `z = 10.5 mm` plane driven by Motor B (`20T` pulley), passing through the lower `9.0 mm` belt bays of both XY joiners.
- **Parallelism Check**: Confirm every belt segment running along X or Y is parallel to the 2020 extrusions within `<= 1 mm` end-to-end; adjust pulley height on motor shafts if a belt rides against an idler flange.

### CoreXY Belt Tension Formula

Park the X-gantry so an unsupported straight belt span measures exactly **`L = 0.150 m` (`150 mm`)**, pluck the belt cleanly at midpoint, and measure its fundamental vibration frequency **`f`** with a smartphone audio spectrum analyzer (e.g., Spectroid / Gates Carbon Drive app):

$$f = \frac{1}{2 L} \sqrt{\frac{T}{\mu}} \qquad \Longleftrightarrow \qquad T = 4 \mu L^2 f^2$$

| Variable | Physical Meaning | `RWC Fab-0` Nominal Value |
| :--- | :--- | :--- |
| `μ` | Linear mass density of `GT2 6 mm` fiberglass belt | **`0.0086 kg/m`** (`8.6 g/m`) |
| `L` | Free plucked test span length | **`0.150 m`** (`150 mm`) |
| `f` | Target fundamental frequency | **`110 Hz ± 5 Hz`** (`105–115 Hz`) |
| `T` | Resulting belt tension (`4 × 0.0086 × 0.15² × 110²`) | **`9.37 N`** (`~0.96 kgf`, range `8.5–10.5 N`) |

- **Equal-Tension Gantry Rule**: Adjust the front M3 tensioner bolts on `fab0_front_idler_left` and `fab0_front_idler_right` in alternating half-turns until **`|f_A - f_B| <= 3 Hz`**. Unequal A/B tension racks the X-gantry out of square!

---

## 6. Electronics Bay & `24V DC` Wiring Safety Checklist (`<= 48V` DC Only)

Snap `2× fab0_mcu_din_mount` onto the lower `35 mm` DIN rail (or bolt via the `2× M5` direct-2020 fallback holes): mount the **BTT SKR Pico (RP2040)** on the `77.0 × 48.0 mm` M3×5×4 standoffs of Bracket 1, and mount the **Klipper Linux SBC** on the `58.0 × 23.0 mm` M2.5 standoffs of Bracket 2.

### Mandatory Pre-Power Electrical & Thermal Safety Checklist

- [ ] **Low-Voltage DC Envelope (`<= 48V` DC)**: Printer chassis and moving gantry operate **exclusively at `24V DC`** from an enclosed UL/CE-listed SELV power supply (`LRS-350-24` class). **Zero exposed AC mains wiring on the moving gantry or heated bed.**
- [ ] **Primary DC Overcurrent Protection**: Inline **`15A` ATC blade fuse** installed on the `+24V` main feed between PSU and SKR Pico power input.
- [ ] **Crimped Ferrules Only**: All `16 AWG` silicone power, `24V` heated-bed, and `24V 40W` hotend heater leads terminated with bootlace ferrules (never solder-tinned strands inside screw clamps).
- [ ] **Cold Continuity & Polarity Verification**: With AC mains unplugged, verify with a multimeter:
  - Zero short (`> 10 kΩ`) between `+24V` and `GND` on the MCU terminal block.
  - Zero short between `+24V` and the anodized 2020 aluminum frame (and earth ground continuity to the PSU metal case).
  - Unloaded PSU output trimmed to **`24.0 V ± 0.3 V DC`** before connecting MCU power.
- [ ] **Thermistor & Thermal-Runaway Pre-Flight Check**:
  - Verify both `NTC 100K` thermistors (`extruder` and `heater_bed`) read **`~100 kΩ`** at `25 °C` before boot, and report steady ambient room temperature (`18–30 °C`) in Klipper after boot.
  - Confirm `printer.cfg` enforces `max_temp: 260` (extruder), `max_temp: 100` (bed), `[verify_heater extruder]`, and `[verify_heater heater_bed]` with `check_gain_time: 20` and `heating_gain: 2` **before turning on any heater**.
  - Confirm the physical `24V` power switch is within immediate arm's reach and `EMERGENCY_COOLDOWN` macro is loaded.

---

## 7. Klipper & Moonraker First-Boot Verification Commands

Generate deterministic open-source firmware configs directly from `fab0_spec.json`:

```bash
python3 -B hardware/fab-0/generate_klipper_cfg.py --out-dir ~/printer_data/config
ls -l /dev/serial/by-id/*
```

Replace `REPLACE_WITH_ACTUAL_SERIAL` in `~/printer_data/config/printer.cfg` under `[mcu]` with the exact RP2040 USB serial path, then restart Klipper and Moonraker. Execute these checks **in exact order** from the Klipper console (or Mainsail/Fluidd terminal):

```gcode
# 1. Verify Klipper MCU & TMC2209 UART driver communication (cold, heaters OFF)
STATUS
DUMP_TMC STEPPER=stepper_x
DUMP_TMC STEPPER=stepper_y
DUMP_TMC STEPPER=stepper_z
DUMP_TMC STEPPER=extruder

# 2. Verify X/Y endstops and Z probe trigger states BEFORE moving any axis
QUERY_ENDSTOPS
QUERY_PROBE
# Hold each switch / place steel plate under Z probe and re-run to verify open -> TRIGGERED

# 3. Verify motor wiring & CoreXY rotation directions (1mm gentle buzz, no crash risk)
STEPPER_BUZZ STEPPER=stepper_x
STEPPER_BUZZ STEPPER=stepper_y
STEPPER_BUZZ STEPPER=stepper_z
STEPPER_BUZZ STEPPER=extruder

# 4. Home XY first, then center-safe Z homing (110.0, 110.0) & probe repeatability check
G28 X Y
G28 Z
PROBE_ACCURACY
# Require standard deviation <= 0.015 mm

# 5. Cooling fan verification (24V 5015 part-cooling dual snouts)
M106 S128
# Confirm balanced airflow from BOTH left & right nozzle snouts, then turn off:
M106 S0

# 6. Thermal PID tuning (keep hand near power switch; verify 4010 hotend fan starts > 50C)
PID_CALIBRATE HEATER=heater_bed TARGET=60
SAVE_CONFIG
PID_CALIBRATE HEATER=extruder TARGET=210
SAVE_CONFIG

# 7. Emergency safe-state macro test
EMERGENCY_COOLDOWN
```

Verify local-only Moonraker API and zero-cloud chamber MJPEG camera stream from the Klipper host shell:

```bash
curl -fsS http://127.0.0.1:7125/printer/info
curl -fsS -I "http://127.0.0.1:8080/webcam/?action=snapshot"
```
