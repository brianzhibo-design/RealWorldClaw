# RWC Industrial Node-1 — Mechanical, Sheet-Metal & Enclosure Specification (Rev A)

> **Empirical Verification Status**: `DESIGN_CAD_AWAITING_REV_A_PROTOTYPE`
> All dimensional datums, mounting holes, panel cutouts, Mini-PCIe standoff heights, and thermal budgets are programmatically locked to [`../../specs/pinmap_and_bom.json`](../../specs/pinmap_and_bom.json) via [`../compile_node1_enclosure.py`](../compile_node1_enclosure.py) and automatically audited by [`../verify_cad.py`](../verify_cad.py). Thermal ΔT and pull-off force values below are engineering design calculations pending Rev-A physical bench validation.

---

## 1. Master Envelope & Assembly Architecture

`RWC Industrial Node-1` uses an industrial **two-piece interlocking U-channel chassis** (folded lower base tray + straddling inverted-U top cover) paired with a bolt-on **EN 60715 TS-35 DIN-rail clip** and an internal **8.0 mm elevated Mini-PCIe Modular Organ Bay**.

| Parameter | Rev-A FDM Prototype (`--profile prototype`) | Production Sheet-Metal (`--profile sheetmetal`) | Source / Tolerance |
|---|---:|---:|---|
| **PCB Outline** | `100.00 × 76.00 × 1.60 mm` | `100.00 × 76.00 × 1.60 mm` | `specs/pinmap_and_bom.json` (`±0.10 mm`) |
| **Wall / Floor / Roof Thickness** | `2.00 / 2.00 / 2.00 mm` | `1.20 / 1.20 / 1.20 mm` | FDM 5-perimeter / 1.2 mm sheet stock |
| **Chassis Base (`node1_chassis_base.stl`)** | `106.00 × 81.00 × 30.00 mm` | `106.00 × 81.00 × 29.20 mm` | Identical `106.0 × 81.0 mm` panel span |
| **Top Cover (`node1_top_cover.stl`)** | `110.40 × 81.00 × 20.00 mm` | `108.80 × 81.00 × 18.40 mm` | `0.20 mm` slip clearance per side over base |
| **Assembled Enclosure Body (X × Y × Z)** | **`110.40 × 81.00 × 32.00 mm`** | **`108.80 × 81.00 × 30.40 mm`** | Excludes DIN clip & SMA barrels |
| **DIN-Rail Clip (`node1_din_rail_clip.stl`)** | `44.00 × 52.00 × 12.00 mm` | `44.00 × 52.00 × 12.00 mm` | EN 60715 TS-35 (`35.4 mm` throat) |
| **Total Depth Mounted on TS-35 Rail** | **`44.00 mm`** (plus rail profile) | **`42.40 mm`** (plus rail profile) | Enclosure + `12.0 mm` clip depth |
| **Mini-PCIe Carrier Mock (`node1_minipcie_carrier_mock.stl`)** | `50.95 × 30.00 × 12.50 mm` | `50.95 × 30.00 × 12.50 mm` | PCI-SIG Full-Size + `8.0 mm` M2 standoff |

### Coordinate Datum Convention
- **Chassis Base Origin `(0, 0, 0)`**: Exterior bottom-left-rear (`-X` West, `-Y` South/RF edge, `Z = 0` outer floor).
- **PCB Placement Inside Base**:
  - `X_enc = X_pcb + 3.00 mm` (`2.00 mm` wall + `1.00 mm` side clearance per side in prototype; `1.20 mm` wall + `1.80 mm` clearance in sheet-metal so both profiles preserve identical `106.00 mm` panel width and identical cutout coordinates!).
  - `Y_enc = Y_pcb + 2.50 mm` (`2.00 mm` panel + `0.50 mm` edge clearance to North/South panel inner faces; `1.20 mm` + `1.30 mm` in sheet-metal).
  - **4× M3 PCB Mounting Holes (`PE_CHASSIS`)**: `(4.5, 4.5)`, `(95.5, 4.5)`, `(4.5, 71.5)`, `(95.5, 71.5)` in PCB frame → `(7.5, 7.0)`, `(98.5, 7.0)`, `(7.5, 74.0)`, `(98.5, 74.0)` in chassis frame; `6.2 mm` standoff square fits inside the `Ø6.5 mm` PCB keepout ring.

### Vertical Z-Stackup (Rev-A Prototype Reference)

| Elevation Layer | `Z` from Outer Floor (`mm`) | `Z` from Interior Floor (`mm`) | Engineering Notes |
|---|---:|---:|---|
| Chassis Outer Floor | `0.00` | `-2.00` | Mates flush against EN 60715 DIN-rail clip (`Z = 0` plane) |
| Chassis Interior Floor | `2.00` | `0.00` | Matches `specs/pinmap_and_bom.json` interior floor datum |
| DIN-Rail Floor Boss Top | `4.40` | `2.40` | **`2.60 mm` electrical air gap** below PCB `B.Cu` |
| Bottom Card Slots (`J_TF` / `J_SIM`) | `4.80 .. 7.00` | `2.80 .. 5.00` | `J_TF` (`2.2 mm` H) & `J_SIM` (`1.8 mm` H) beneath `B.Cu` |
| **PCB Bottom (`B.Cu`)** | **`7.00`** | **`5.00`** | Seats on 4× M3 `5.00 mm` standoffs (`enclosure_pcb_standoff_z_mm`) |
| **PCB Top (`F.Cu`)** | **`8.60`** | **`6.60`** | `1.60 mm` 4-layer FR4 (`JLC04161H-7628`) |
| Mini-PCIe Daughterboard PCB | `16.60 .. 17.60` | `14.60 .. 15.60` | Elevated on `8.00 mm` `PCIE-52P80H` socket + 2× M2 standoffs |
| Mini-PCIe Top Shield Envelope | `17.60 .. 21.10` | `15.60 .. 19.10` | `3.50 mm` RF shield / component volume |
| Tallest Front Panel Cutout (`J_IO`/`J_BUS`) | `8.70 .. 24.30` | `6.70 .. 22.30` | `5.70 mm` upper panel lintel beam above terminal blocks |
| Chassis Interior Ceiling | `30.00` | `28.00` | **`8.90 mm` clear headroom** above Mini-PCIe shield for U.FL coax |
| Top Cover Outer Roof | `32.00` | `30.00` | `78.0 × 48.0 × 0.60 mm` recessed laser-marking nameplate bay |

---

## 2. Production Sheet-Metal Fabrication & Laser-Marking Specification

For 100-unit pilot and production runs, migrate the Rev-A geometry directly via `compile_node1_enclosure.py --profile sheetmetal` and the 1:1 cutout SVGs ([`front_panel_cutouts.svg`](front_panel_cutouts.svg), [`rear_panel_cutouts.svg`](rear_panel_cutouts.svg)).

### Sheet Stock, Bend Geometry & K-Factor
| Attribute | Primary Option (Recommended — Light / Corrosion-Resistant) | Cost-Optimized Option (High-EMI Shielding) |
|---|---|---|
| **Alloy / Grade** | **Aluminum `5052-H32`** (ASTM B209) | **Cold-Rolled Steel `SPCC-SD`** (JIS G3141) |
| **Nominal Sheet Thickness (`T`)** | **`1.20 mm`** (`±0.05 mm`) | **`1.20 mm`** (`±0.05 mm`) |
| **Internal Bend Radius (`R_in`)** | `1.20 mm` (`1.0 × T`, grain-transverse) | `1.00 mm` (`0.83 × T`) |
| **Neutral Axis `K-Factor`** | **`0.40`** (air bending, `V = 8 mm` die) | **`0.38`** (air bending, `V = 8 mm` die) |
| **90° Bend Allowance (`BA`)** | `π/2 × (R_in + K·T) = 2.64 mm` | `π/2 × (R_in + K·T) = 2.29 mm` |
| **90° Bend Deduction (`BD`)** | `2 × (R_in + T) - BA = 2.16 mm` | `2 × (R_in + T) - BA = 2.11 mm` |
| **Bend Relief Slots** | `1.50 × 2.50 mm` corner relief at base-to-panel 90° folds | `1.50 × 2.50 mm` corner relief |
| **Dimensional Tolerance** | `ISO 2768-mK` (`±0.10 mm` laser cutouts; `±0.20 mm` formed flanges) | `ISO 2768-mK` (`±0.10 mm` laser cutouts; `±0.20 mm` formed flanges) |
| **Surface Finish** | Chromate conversion (RoHS trivalent) + **Matte Black fine-texture polyester powder coat** (`60–80 µm`, RAL 9005) | Zinc-phosphate primer + **Matte Black fine-texture epoxy-polyester powder coat** (`60–80 µm`, RAL 9005) |
| **PE Grounding Masking** | **Mask 4× M3 PCB PEM standoff faces & 4× side cover screw lands** (bare conductive conversion coat for `<0.1 Ω` chassis-to-`PE_CHASSIS` bond!) | Mask PEM faces + conductive contact washers |
| **Panel Marking** | **White 1064 nm MOPA fiber-laser etch** directly into matte black powder coat per [`front_panel_cutouts.svg`](front_panel_cutouts.svg) & [`rear_panel_cutouts.svg`](rear_panel_cutouts.svg) (contrast `>= 8:1`, solvent-resistant) | White silkscreen or fiber-laser ablation + clear seal |

### Sheet-Metal DFM Checks on Panel Cutouts
- **North / Field Panel (`front_panel_cutouts.svg`, 7 cutouts)**:
  - Minimum horizontal solid web between cutouts: **`1.80 mm`** (`J_ETH` to `J_USBA` — exceeds `1.5 × T = 1.80 mm` laser/punch rule!).
  - Minimum vertical solid web between top terminal blocks (`J_IO`, `J_BUS`) and bottom card slots (`J_SIM`, `J_TF`): **`1.70 mm`** (`> 1.4 × T`, fiber-laser cut with micro-deburring; do NOT turret-punch `J_SIM`/`J_TF` to avoid web distortion).
  - **PCBA Stack Dependency**: `J_IO` and `J_BUS` (`KF2EDGRH-3.81-2*4P`) MUST use **SMT gull-wing pins** (zero through-hole pin protrusion on `B.Cu`) so `J_SIM` and `J_TF` housings fit cleanly beneath them.
- **South / RF & Debug Panel (`rear_panel_cutouts.svg`, 10 cutouts)**:
  - Minimum solid web between adjacent `Ø1.80 mm` LED light-pipe holes (`3.00 mm` pitch): **`1.20 mm`** (`= 1.0 × T`, fiber-laser cut required).
  - `J_SMA3` (`AUX/MIMO`, `X_pcb = 74.0 mm`): fabricate as a **2-tab `0.40 mm` micro-joint knockout** in sheet metal (or fit a `Ø6.8 mm` EPDM/silicone dust plug in 3D-printed Rev-A) when unpopulated.

---

## 3. Panel Cutout Master Coordinate Schedule (`<= 0.10 mm` Lock)

All 17 cutouts are extracted directly from [`../../specs/pinmap_and_bom.json`](../../specs/pinmap_and_bom.json) and verified to **`0.0000 mm` error** in both `node1_chassis_base.stl` and the 1:1 SVGs.

### North / Front Industrial Field Panel (`Y_pcb = 76.0 mm`, `Y_enc = 79.0 .. 81.0 mm`)
| Designator | Label | Layer | Shape | `X_pcb` (mm) | `X_enc` (mm) | `Z_from_BCu` (mm) | `Z_enc` (mm) | Size `W × H` (mm) |
|---|---|---|---|---:|---:|---:|---:|---:|
| `J_PWR` | `DC 9-36V (+ - PE)` | Top | Rect | `17.50` | `20.50` | `+5.40` | `12.40` | `19.00 × 7.60` |
| `J_IO` | `DI1-2 / AI1-2 / DO1-2` | Top | Rect | `37.40` | `40.40` | `+9.50` | `16.50` | `16.80 × 15.60` |
| `J_BUS` | `RS485-1/2 / RS232 / CAN-FD` | Top | Rect | `56.20` | `59.20` | `+9.50` | `16.50` | `16.80 × 15.60` |
| `J_ETH` | `ETH 10/100M` | Top | Rect | `75.00` | `78.00` | `+8.60` | `15.60` | `16.40 × 14.00` |
| `J_USBA` | `USB-A HOST` | Top | Rect | `88.60` | `91.60` | `+9.05` | `16.05` | `7.20 × 14.90` |
| `J_SIM` | `NANO SIM` | Bottom | Rect | `37.40` | `40.40` | `-0.90` | `6.10` | `13.00 × 1.80` |
| `J_TF` | `TF CARD` | Bottom | Rect | `56.20` | `59.20` | `-1.10` | `5.90` | `15.20 × 2.20` |

### South / Rear RF & Debug Panel (`Y_pcb = 0.0 mm`, `Y_enc = 0.0 .. 2.0 mm`)
| Designator | Label | Layer | Shape | `X_pcb` (mm) | `X_enc` (mm) | `Z_from_BCu` (mm) | `Z_enc` (mm) | Size / Dia (mm) |
|---|---|---|---|---:|---:|---:|---:|---:|
| `J_SMA1` | `4G` | Edge | Circle | `14.00` | `17.00` | `+0.80` | `7.80` | `Ø6.80` |
| `J_USBC` | `USB-C` | Top | Slot | `27.50` | `30.50` | `+3.20` | `10.20` | `9.80 × 4.00` (`R2.0`) |
| `SW_RELOAD` | `RELOAD` | Top | Circle | `37.50` | `40.50` | `+3.50` | `10.50` | `Ø3.20` |
| `LED_PWR` | `PWR` | Top | Circle | `44.00` | `47.00` | `+3.50` | `10.50` | `Ø1.80` |
| `LED_1` | `LED1` | Top | Circle | `47.00` | `50.00` | `+3.50` | `10.50` | `Ø1.80` |
| `LED_2` | `LED2` | Top | Circle | `50.00` | `53.00` | `+3.50` | `10.50` | `Ø1.80` |
| `LED_3` | `LED3` | Top | Circle | `53.00` | `56.00` | `+3.50` | `10.50` | `Ø1.80` |
| `J_SMA2` | `GNSS/EXT` | Edge | Circle | `61.50` | `64.50` | `+0.80` | `7.80` | `Ø6.80` |
| `J_SMA3` | `AUX/MIMO` (DNP) | Edge | Circle | `74.00` | `77.00` | `+0.80` | `7.80` | `Ø6.80` (knockout) |
| `J_SMA4` | `WiFi/BT` | Edge | Circle | `86.50` | `89.50` | `+0.80` | `7.80` | `Ø6.80` |

---

## 4. Mechanical Hardware & Fastener BOM

| Item | Qty | Description | Standard / Spec | Rev-A FDM Variant | Sheet-Metal Variant | Torque |
|---|---:|---|---|---|---|---:|
| 1 | 4 | PCB Mounting Screws | `M3 × 6 mm` Pan Head + Tooth Washer (SS 304) | ISO 7045 / DIN 7985 | ISO 7045 (binds `PE_CHASSIS`) | `0.45 N·m` |
| 2 | 4 | PCB Standoff Threads | `M3 × 5.0 mm` | Brass heat-set insert (`M3×L4×OD4.5`) into 4× base standoffs | PEM `BSO-M3-5` self-clinching standoff | — |
| 3 | 4 | Top Cover Side Screws | `M3 × 6 mm` Countersunk Flat Head (SS 304, Black Oxide) | DIN 7991 / ISO 10642 | DIN 7991 / ISO 10642 | `0.40 N·m` |
| 4 | 4 | Side Cover Thread Inserts | `M3` | Brass heat-set insert (`M3×L4×OD4.5`) in base side bosses | PEM `CLS-M3-1` clinch nut in side flange | — |
| 5 | 2 | DIN-Rail Clip Fasteners | `M3 × 8 mm` Socket Cap / Countersunk (SS 304) | Recessed inside clip `Z=2..4 mm` counterbore | Recessed inside clip counterbore | `0.50 N·m` |
| 6 | 2 | DIN-Rail Chassis Inserts | `M3` | Brass heat-set insert (`M3×L4×OD4.5`) in chassis floor bosses | PEM `CLS-M3-1` flush clinch nut | — |
| 7 | 2 | Mini-PCIe Organ Standoffs | `M2 × 8.0 mm` SMT/Press-Fit + `M2 × 3 mm` Screws | PCB SMT spacer (`MP_H1`, `MP_H2`) | PCB SMT spacer (`MP_H1`, `MP_H2`) | `0.20 N·m` |
| 8 | 1 | 4-Ch Right-Angle Light Pipe | `Ø1.8 mm` lens, `3.00 mm` pitch, `Z = 3.5 mm` above `B.Cu` | 4× clear polycarbonate `Ø1.8 mm` light-pipe block | 4× clear polycarbonate `Ø1.8 mm` light-pipe block | — |
| 9 | 1 | Spare SMA Dust Plug (`J_SMA3`) | `Ø6.8 mm` snap-in silicone/EPDM plug (Black) | Required when `J_SMA3` DNP | Optional if sheet-metal knockout unbroken | — |

---

## 5. EN 60715 DIN-Rail Mounting & Pull-Off Clearance

- **Rail Standard**: `EN 60715` / `IEC 60715` **TS-35** top-hat rail — supports BOTH `35 × 7.5 mm` (`1.0 mm` flange) and heavy-duty `35 × 15 mm` (`1.5 mm` flange) via the **`3.20 mm` deep flange pocket** (`Z = 4.0 .. 7.2 mm`).
- **Retention Geometry (`node1_din_rail_clip.stl`)**:
  - Clear rail throat: **`35.40 mm`** (`35.0 mm` nominal + `0.40 mm` running clearance).
  - Upper fixed hook engagement: **`2.50 mm`** rigid jaw over top rail lip (`Y = 41.2 .. 43.7 mm`).
  - Lower compliant spring-retention latch: **`16.0 mm` wide × `2.40 mm` thick** cantilever beam isolated by twin `3.00 mm` relief slots, terminating in a **`2.30 mm` snap-retention barb** and **`6.0 × 3.2 mm` flathead screwdriver release pry slot**.
  - **Chassis Bolt Interface**: 2× M3 counterbored holes on `30.00 mm` pitch (`(7.0, 26.0)` and `(37.0, 26.0)` in clip frame), mating directly to chassis base floor bosses at `(38.0, 40.5)` and `(68.0, 40.5)`. Screw heads sit recessed `>= 0.5 mm` below the `Z = 4.0 mm` DIN-rail contact plane (zero metal-to-rail contact).
- **Cabinet Installation & Pull-Off Service Keepout**:
  - **Below DIN-rail edge (`-Y` pull-tab side)**: maintain **`>= 20.0 mm`** clear vertical space for a `4–5 mm` flathead screwdriver tip to deflect the release latch downward (`~2.8 mm` deflection stroke) and unhook the lower edge.
  - **Above DIN-rail edge (`+Y` North field wiring side)**: maintain **`>= 35.0 mm`** clearance for `3.81 mm` pluggable terminal plugs + field cable bend radius and RJ45 boot removal.
  - **South RF/Debug panel side**: maintain **`>= 40.0 mm`** clearance for articulated SMA whip antennas (`90°` knuckle) and USB-C debug cable insertion.
  - **Side-to-Side Gang Spacing**: maintain **`>= 10.0 mm`** horizontal gap between adjacent DIN-rail modules to keep all 12 side ventilation louvers unobstructed!

---

## 6. Thermal Dissipation & SMA RF Bulkhead Clearance

### Thermal Budget & Passive Convection Analysis (`DESIGN_ESTIMATE_AWAITING_REV_A_THERMAL_BENCH`)
Derived from `power_architecture.power_budget_scenarios` in [`../../specs/pinmap_and_bom.json`](../../specs/pinmap_and_bom.json):
- **Idle Monitoring**: **`1.82 W`** board dissipation (`24 V @ 76 mA`) → negligible steady-state rise (`~5–7 °C`).
- **Typical Active Field Operation**: **`5.36 W`** board dissipation (`ETH + Wi-Fi + ML307C avg + Mini-PCIe + USB-A 250 mA`) → natural convection rise estimated `~15–19 °C` in `5052-H32` aluminum enclosure.
- **Continuous Thermal Ceiling (Worst-Case 4G Burst + Full Peripherals)**: **`8.50 W`** continuous (`20.5 W` transient `<1 ms` RF burst buffered by `670 µF` bulk bank) → estimated `ΔT ≈ 22–28 °C` inside ventilated aluminum shell (`-20 °C .. +60 °C` ambient derated to `+55 °C` when Mini-PCIe 5G/Cat.4 organ is installed).
- **Ventilation Aperture**: **12 aligned side louver slots** (`6` per side: 2 bays × 3 slots of `18.0 × 2.0 mm`, aligned 1:1 between base and top cover) = **`432 mm²`** total open intake/exhaust cross-section. Mount enclosure vertically on horizontal TS-35 DIN rail so louvers align with rising natural convection plumes.
- **Optional Conduction Upgrade (Sheet Metal)**: Apply a `1.5 mm` silicone thermal gap pad (`>= 3.0 W/m·K`, electrically insulating `>= 4 kV/mm`) between the bottom of the PCB under `Z1_POWER_EMC` / `Z2_LTE_CELLULAR` and a `3.5 mm` embossed pedestal (or `5.0 mm` thermally conductive pad) to sink `SCT2632` + `ML307C` heat directly into the `5052-H32` aluminum floor.

### SMA Bulkhead & Antenna Spacing Clearance
- **4× Edge-Mount SMA Female (`KH-SMA-K513-G`, `1.6 mm` PCB edge launch)**:
  - Cutout aperture: **`Ø6.80 mm`** centered at `Z_from_BCu = +0.80 mm` (PCB midplane), leaving **`2.40 mm`** solid panel web below SMA cutout to interior floor (`Z_enc = 4.40 .. 11.20 mm`).
  - Center-to-center spacing across the RF cluster (`J_SMA2` at `61.5 mm`, `J_SMA3` at `74.0 mm`, `J_SMA4` at `86.5 mm`): **`12.50 mm` uniform pitch**.
  - Standard SMA hex coupling nut measures `8.0 mm` across flats (`9.24 mm` across corners) and articulated `2.4 GHz / LTE` rubber-ducky antenna collars measure `Ø9.5–10.5 mm` → **`>= 2.0 mm` finger/wrench clearance** between every adjacent antenna collar!
  - `J_SMA1` (`14.0 mm`) sits `13.50 mm` west of `J_USBC` (`27.5 mm`), giving `5.20 mm` solid metal web so an overmolded `12 mm` USB-C plug boot never collides with the 4G SMA knurled nut.

---

## 7. 3D-Printed Rapid Rev-A Prototype Settings (PETG / ASA)

All 4 binary STLs in [`../stl/`](../stl/) are strictly **single-body watertight 2-manifolds** (`0` boundary edges, `0` non-manifold edges, `0` orientation errors, `0` non-manifold vertices, positive signed volume) ready for immediate FDM slicing on a `>= 180 × 180 mm` print bed.

| STL Deliverable | BBox (`mm`) | Volume (`cm³`) | Recommended Material | Print Orientation | Supports |
|---|---:|---:|---|---|---|
| [`node1_chassis_base.stl`](../stl/node1_chassis_base.stl) | `106.0 × 81.0 × 30.0` | `35.40` | **ASA** or **PETG-CF** (HDT `>= 80 °C`) | Flat on outer floor (`Z = 0` as exported) | **None** (short panel bridges `<= 19 mm`) |
| [`node1_top_cover.stl`](../stl/node1_top_cover.stl) | `110.4 × 81.0 × 20.0` | `20.43` | **ASA** or **PETG-CF** | **Flip 180°** (outer roof down on bed) for zero-support skirts | **None** (when flipped roof-down) |
| [`node1_din_rail_clip.stl`](../stl/node1_din_rail_clip.stl) | `44.0 × 52.0 × 12.0` | `12.77` | **PETG** (toughness for compliant spring arm!) | **Rotate 90° onto `X = 0` flank** so layer lines run ALONG the cantilever spring beam! | **None** (when printed on flank) |
| [`node1_minipcie_carrier_mock.stl`](../stl/node1_minipcie_carrier_mock.stl) | `50.95 × 30.0 × 12.5` | `6.65` | **PLA / PETG** (fit-check gauge) | Flat on `Z = 0` or upside-down on shield top | Minimal under card span |

### Recommended Slicer Parameters (`0.40 mm` Brass/Hardened Nozzle)
- **Layer Height**: `0.20 mm` (`0.16 mm` optional on DIN-rail clip for smoother snap barb).
- **Perimeters / Walls**: `4` walls (`1.60 mm` shell → solid `2.00 mm` vertical walls with zero hollow gap).
- **Top / Bottom Layers**: `5` solid layers (`1.00 mm`).
- **Infill**: `25%` Gyroid (base & cover); **`100%` solid / 5 perimeters** on `node1_din_rail_clip.stl` for maximum spring fatigue life.
- **Material Warning**: Do **NOT** use standard PLA for energized continuous `>5 W` enclosure runs (PLA Tg `~55–60 °C` softens near `SCT2632` buck / `ML307C` LTE hotspots); use **PETG** (Tg `~80 °C`) or **ASA/ABS** (Tg `~100 °C`) for powered bench prototypes.
- **Rev-A Fit-Check Gate (Before Sheet-Metal Tooling Release)**:
  1. Dry-fit bare Rev-A PCB onto 4× M3 standoffs; verify `0.0` binding against North/South cutouts and `>= 1.5 mm` clearance beneath `J_SIM`/`J_TF`.
  2. Insert mating `3.81 mm` 3P flanged power plug, both `2×4P` spring plugs, RJ45 patch cord, USB-A flash drive, Nano-SIM, MicroSD card, USB-C cable, stylus on `SW_RELOAD`, and all 3 populated SMA whips simultaneously.
  3. Drop `node1_minipcie_carrier_mock.stl` onto `PCIE-52P80H` + M2 standoffs, slide `node1_top_cover.stl` on, and fasten 4× M3 countersunk side screws.
  4. Snap `node1_din_rail_clip.stl` onto both `35×7.5 mm` and `35×15 mm` EN 60715 rails for 10× mount/pry-release cycles.

---

## 8. Reproducible Build & Automated Audit Commands

```bash
# 1) Regenerate all 4 STLs, both 1:1 SVGs, and cad_manifest.json from specs/pinmap_and_bom.json
python3 -B hardware/node-1/cad/compile_node1_enclosure.py

# 2) Optional: compile 1.2mm 5052-H32 sheet-metal profile into a separate build folder
python3 -B hardware/node-1/cad/compile_node1_enclosure.py --profile sheetmetal --out-dir /tmp/node1_sheetmetal

# 3) Run independent manifold, STL-facet cutout alignment (<=0.10mm), non-overlap & SVG verifier
python3 -B hardware/node-1/cad/verify_cad.py
```
