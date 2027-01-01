# RWC Industrial Node-1 — 4-Layer PCB Layout, RF & EMC Constraints (Rev A)

> **HONEST ENGINEERING STATUS (`DESIGN_SPEC_AWAITING_REV_A_SILICON`)**
> `rwc_node1.kicad_pcb` is a **locked mechanical placement, stackup, netlist, and keepout starter board**.
> **ZERO** high-speed, RF, or 4-layer power traces have been auto-faked by script.
> **Complete interactive 4-layer RF, differential-pair, and EMC routing in KiCad 8/9 and run full DRC + fab impedance sign-off prior to Gerber export and fabrication.**
> Board silkscreen legend: `REV A PLACEMENT & CONSTRAINTS - COMPLETE INTERACTIVE 4L RF/EMC ROUTING IN KICAD BEFORE FAB`

---

## 1. Coordinate System & Mechanical Lock

Single source of truth: [`../specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json).

- **Board Outline (`Edge.Cuts`)**: `100.0 x 76.0 x 1.6 mm` rectangular profile (1.5 mm nominal corner relief optional during final fab filleting).
- **Coordinate Transform**:
  - Canonical CAD & CPL coordinates (`specs/pinmap_and_bom.json`, `cpl_placement_seed.csv`): **Bottom-Left origin (Top View)** — `+X` East (`0..100.0 mm`), `+Y` North (`0..76.0 mm`).
  - KiCad PCB coordinates (`rwc_node1.kicad_pcb`): `kicad_x = x_mm`, `kicad_y = 76.0 - y_mm`.
- **4x M3 Mounting Holes** (`H1..H4`, `3.2 mm` drill, `5.5 mm` plated chassis pad, `6.5 mm` courtyard keepout, net `PE_CHASSIS`):
  - `H1 (SW)`: `(4.5, 4.5)` | `H2 (SE)`: `(95.5, 4.5)` | `H3 (NW)`: `(4.5, 71.5)` | `H4 (NE)`: `(95.5, 71.5)`.
- **Dual-Sided North-Edge Stacking (`J_IO`/`J_BUS` over `J_SIM`/`J_TF`)**:
  - `J_IO` (`x=37.4, y=76.0`, Top) directly overlies `J_SIM` (`x=37.4, y=76.0`, Bottom).
  - `J_BUS` (`x=56.2, y=76.0`, Top) directly overlies `J_TF` (`x=56.2, y=76.0`, Bottom).
  - **Mandatory DFM Rule**: Specify **SMT gull-wing** 2x4P 3.81 mm headers for `J_IO` and `J_BUS` (`TerminalBlock_3.81mm_2x4P_RA_SMT`) so ZERO through-hole pins protrude onto `B.Cu` inside the Nano-SIM or MicroSD card cages.
- **Elevated Mini-PCIe Organ Volume (`Z6_MINIPCIE_ORGAN_SLOT`)**:
  - Socket `J_MPCIE` (`PCIE-52P80H`, `H=8.0 mm`, `C2982553`) locked at `(89.5, 31.0)`; M2 standoffs `MP_H1 (41.45, 18.9)` and `MP_H2 (41.45, 43.1)`.
  - Every component inside `x=[38.5, 92.5], y=[16.0, 46.0]` underneath the carrier card MUST have component height `<= 2.5 mm` (leaving `>= 5.5 mm` vertical clearance). All tall power magnetics (`L1..L3`), aluminum-polymer `C_BULK1`, MOV `RV1`, and PTC `F1` are strictly confined west of `x = 35.0 mm` in `Z1_POWER_EMC`.

---

## 2. 4-Layer PCB Stackup (`JLC04161H-7628`, 1.6 mm ENIG)

| Layer | KiCad Name | Role | Material / Weight | Nominal Thickness | $\varepsilon_r$ (1 GHz) |
| :--- | :--- | :--- | :--- | ---: | ---: |
| Solder Mask | `F.Mask` | Top solder mask | Green/Matte Black LPI | `0.015 mm` | `3.8` |
| **L1 (Top)** | `F.Cu` | High-speed signals, RF 50$\Omega$, USB 90$\Omega$, RMII, main components | 1 oz Cu (plated) | `0.035 mm` | — |
| Prepreg 1 | `dielectric 1` | Controlled-impedance dielectric (L1–L2) | 1x 7628 prepreg | `0.2104 mm` | `4.4` |
| **L2 (Inner 1)** | `In1.Cu` | **Unbroken solid digital `GND` reference plane** (+ isolated `PE_EARTH` island in NW corner) | 0.5 oz Cu | `0.0152 mm` | — |
| Core | `dielectric 2` | Structural FR-4 core | FR-4 TG135/155 | `1.065 mm` | `4.5` |
| **L3 (Inner 2)** | `In2.Cu` | **Split power plane** (`VBAT_3V8` West island, `VDD_3V3` East/Central island, local `VBUS_5V0` pours) | 0.5 oz Cu | `0.0152 mm` | — |
| Prepreg 2 | `dielectric 3` | Symmetric outer prepreg (L3–L4) | 1x 7628 prepreg | `0.2104 mm` | `4.4` |
| **L4 (Bottom)** | `B.Cu` | Low-speed signals, `J_SIM`, `J_TF`, GND stitching fill | 1 oz Cu (plated) | `0.035 mm` | — |
| Solder Mask | `B.Mask` | Bottom solder mask | Green/Matte Black LPI | `0.015 mm` | `3.8` |
| **Finish** | — | **ENIG (Immersion Gold)** — required for `QFN-80` (0.4 mm pitch), `ML307C` LCC, and edge SMA launch | — | Total `~1.60 mm` | — |

---

## 3. Controlled Impedance & High-Speed Routing Rules

> Re-verify exact final trace widths in the fabricator's impedance calculator (`JLC04161H-7628` option) immediately prior to Gerber release, and request `±10%` impedance control coupon on production lots.

### 3.1 50 $\Omega$ RF Microstrip (`RF_50OHM`: 4G LTE, Wi-Fi 6/BLE, GNSS/AUX)
- **Target Impedance**: `50 Ω ±10%` on `F.Cu` referenced directly to unbroken `In1.Cu` `GND`.
- **Starting Geometry (`JLC04161H-7628`, h = 0.2104 mm, Er = 4.4)**:
  - Microstrip: **`W = 0.35 mm` (~13.8 mil)**, coplanar ground gap **`>= 0.30 mm`** (or CPWG `W = 0.33 mm`, `Gap = 0.20 mm`).
- **Layout Mandates**:
  - **4G LTE (`U8` -> `Z_RF1_PI` -> `J_SMA1`)**: Total RF trace length **`<= 12 mm`** (straight direct launch from `U8` at `(19.0, 19.5)` to `J_SMA1` at `(14.0, 0.0)`).
  - **Wi-Fi 6 / BLE / 802.15.4 (`U1` `LNA_IN` -> `Z_RF4_PI` -> `J_SMA4`)**: Place 0402 $\pi$-matching network within `<= 3.0 mm` of `U1` `LNA_IN`; no 90° sharp bends (use curved arcs or 45° miters); surround with `GND` via fence spaced `<= 2.0 mm` (`<= λ/20` at 2.45 GHz).
  - **SMA Edge-Launch Anti-Pad**: Maintain `In1.Cu` copper keepout directly beneath the wide `J_SMA1`/`J_SMA2`/`J_SMA4` center launch pad (`KO_RF_SMA*_ANTIPAD`, `2.4 x 4.0 mm`) so the `0.9 mm` launch pad does not create a capacitive dip below 50 $\Omega$ (reference to `In2.Cu`/`B.Cu` ground beneath center pad).
  - **Zero Splits**: Never route ANY digital, clock, or power trace on `In1.Cu` beneath RF microstrips.

### 3.2 90 $\Omega$ USB 2.0 High-Speed Differential Pairs (`USB_90OHM_DIFF`)
Applies to:
- `USB_OTG_DP/DM` (`U1` ESP32-S31 <-> `U6` CH334R upstream, 480 Mbps HS)
- `USB_H1_DP/DM` (`U6` <-> `D6` <-> `J_USBA`)
- `USB_H2_DP/DM` (`U6` <-> `U8` ML307C LTE)
- `USB_H3_DP/DM` (`U6` <-> `J_MPCIE` Pins 38/36)
- `USB_CON_DP/DM` (`J_USBC` <-> `D5` <-> `U4` CH343P)

- **Geometry (`JLC04161H-7628`)**: **`W = 0.30 mm`**, **`Gap = 0.13 mm`** (~5 mil, edge-coupled microstrip on `F.Cu` over solid `In1.Cu` `GND`). Tighter alternate for dense BGA/QFN escape: `W = 0.23 mm`, `Gap = 0.10 mm` (verify with fab calculator).
- **Length & Skew**: Intra-pair length mismatch **`<= 0.5 mm`** (`<= 3 ps`). Total `USB_OTG` and `USB_H1..H3` length ideally `<= 75 mm`.
- **ESD Placement**: Place `USBLC6-2SC6` (`D5`, `D6`) **inline (`flow-through`) within `<= 3.0 mm`** of `J_USBC` and `J_USBA` receptacle pads with zero stub branches.
- **Layer Transitions**: Avoid vias on 480 Mbps HS pairs; if unavoidable, place a symmetric pair of `GND` return stitching vias within `1.0 mm` of the signal via pair.

### 3.3 10/100M RMII Ethernet (`RMII_50OHM`) & Magnetics MDI
- **RMII Bus (`U1` GPIO9–15 <-> `U5` CH182H)**:
  - `ETH_RMII_REF_CLK` (50 MHz, GPIO9): place `33 Ω` series damping resistor within `<= 3.0 mm` of `U5` clock output pin; keep `>= 3W` (`>= 0.6 mm`) clearance from all adjacent signals and guard with `GND` pours.
  - **Length Matching**: Match `ETH_RMII_TX_EN`, `TXD0`, `TXD1`, `CRS_DV`, `RXD0`, `RXD1`, and `REF_CLK` within **`<= 5.0 mm` total skew** (`< 35 ps`, far inside the 20 ns RMII period and 4 ns setup window).
- **MDI Differential Pairs (`U5` <-> `J_ETH` HR911105A)**:
  - Route `ETH_MDI_TXP/N` and `ETH_MDI_RXP/N` as **`100 Ω` differential pairs** (`W = 0.22 mm`, `Gap = 0.18 mm`), intra-pair skew `<= 1.0 mm`, total length `<= 20 mm`.
  - Keep `In1.Cu`/`In2.Cu` **completely free of digital `GND`/`VDD_3V3` copper beneath the RJ45 magnetics primary/secondary isolation barrier** (`y > 65 mm` inside `J_ETH`), connecting RJ45 shield tabs (`SH1/SH2`) solely to `PE_CHASSIS`.

### 3.4 Industrial Field Buses (`CAN_120OHM_DIFF`, `RS485_120OHM_DIFF`)
- Route `RS485_1A/1B`, `RS485_2A/2B`, and `CAN_H/CAN_L` as symmetric coupled pairs (`W = 0.20 mm`, `Gap = 0.25 mm`, clearance `>= 0.30 mm` to adjacent nets).
- Place TVS devices (`D2`, `D3` `SM712-02HTG`, `D4` `PESD2CAN`) **directly behind `J_BUS` pads (`<= 4.0 mm`)** BEFORE the transceivers (`U13`, `U14`, `U16`) and BEFORE the switchable `120 Ω` termination jumpers (`JP_TERM1..3`), with a wide low-inductance return via array (`>= 2x 0.3 mm` vias per TVS GND pad) straight into `In1.Cu`.

---

## 4. 4G LTE 2.0 A Burst Power Integrity & Grounding (`POWER_3V8_4G`)

- **Current Profile**: `ML307C` LTE Cat.1 draws up to **`2.0 A` peak RF TX bursts** (plus up to `0.8 A` simultaneous Mini-PCIe load = `2.8 A` peak on `VBAT_3V8`). Voltage droop below `3.3 V` triggers modem brownout reboot.
- **Bulk Reservoir**: `C_BULK1` (`470 µF / 10 V` low-ESR Al-Polymer, `C4747954`) + `C_BULK2` & `C_BULK3` (`2x 100 µF / 10 V` 1210 MLCC, `C23742`) = **`670 µF`** + `C3` (`22 µF`) + `C21` (`100 nF` HF bypass) directly at `U8` VBAT pads.
- **Copper & Via Rules**:
  - `U10` (`SCT2632ASTER`) -> `L2` -> `C_BULK1..3` -> `U8` (`ML307C`) path MUST use a **minimum `2.0 mm` wide `F.Cu` pour** reinforced by the **`In2.Cu` `VBAT_3V8` island** stitched with `>= 6x` `0.4 mm`-drill vias at both `C_BULK1` and `U8` VBAT pins.
  - Keep `U10` switching hot loop (`C1` -> `U10` VIN/SW -> `D11` -> `GND`) tight (`< 15 mm²` area) and well north of `U8` RF frontend.
  - Stitch `U8` central `GND_EP` thermal/ground pad to `In1.Cu` `GND` with a **4x4 grid of `0.3 mm` filled/tented vias** to handle 2 A RF return currents and dissipate TX heat into the internal ground plane.

---

## 5. Industrial Level-3 EMC, Surge, PE Moat & Creepage Checklist

Target pre-compliance standards for industrial DIN-rail deployment:
- **ESD**: IEC 61000-4-2 Level 4 (`±8 kV` contact / `±15 kV` air) on metal chassis, RJ45 shield, USB shells, SMA bulkheads, and field terminals.
- **EFT / Burst**: IEC 61000-4-4 Level 3 (`±2 kV` DC power port, `±1 kV` signal/bus ports).
- **Surge**: IEC 61000-4-5 Level 3 (`±1 kV` line-to-line / `±2 kV` line-to-PE on DC 9–36 V input).

### Mandatory Layout & Creepage Checklist
- [ ] **PE Earth Moat (`KO_PE_EARTH_MOAT`)**: Maintain `>= 1.5 mm` copper-free moat across ALL 4 layers between the NW `PE_EARTH` surge zone (`J_PWR`, `RV1`, `F1`, `D1`, `Q1`, `L1` input side) and clean digital `GND`/`In1.Cu`. Only `L1` (`ACM7060` common-mode choke) bridges across the moat boundary.
- [ ] **Protection Order (Never Swap!)**: `J_PWR` -> `RV1 (MOV to PE)` -> `F1 (60V 2.5A PTC)` -> `D1 (SMBJ36CA TVS)` -> `Q1 (AOD409 Rev-Pol + 12V Vgs Zener)` -> `L1 (CM Choke)` -> `C1/C2` -> Bucks (`U10/U11`).
- [ ] **Chassis Grounding (`NT_PE`)**: Bond all 4 corner M3 mounting pads (`H1..H4`, net `PE_CHASSIS`), `J_ETH` shield, `J_USBA`/`J_USBC` shields, and `J_PWR` Pin 3 (`PE_EARTH`) through copper net-tie **`NT_PE`** (`(6.0, 66.2)`) and a low-impedance chassis perimeter strap to the anodized-free M3 standoffs on the aluminum enclosure. Couple `PE_CHASSIS` to `GND` at ONE controlled location via optional `1 nF / 2 kV` Y-capacitor + `1 MΩ` bleed resistor (DNP jumper option for EMC lab tuning).
- [ ] **Galvanic I/O Isolation (`ISO_COM` vs `GND`/`SGND`)**: Maintain `>= 2.0 mm` copper clearance across all 4 layers beneath `U18/U19` (`EL357N`) and `U20/U21` (`TLP172A`) between field-side `DI1/2_EXT`, `DO1/2_NO`, `ISO_COM` and logic-side `GND`/`VDD_3V3`.
- [ ] **4-20 mA Analog Accuracy (`NT_SGND`)**: Route `R_SHUNT1/2` (`120 Ω 0.1%`) return traces as Kelvin pairs straight to the single-point copper star-tie **`NT_SGND`** (`(35.5, 47.6)`, directly at `U17` `ADS1115IDGSR` Pin 3) bonding `SGND` <-> `GND` so switching return currents from `U10/U11` or `ML307C` never corrupt `125 µV/LSB` ADC readings.

---

## 6. Rev A Pre-Fab Schematic Sub-Network BOM Refinement Checklist

To keep `bom_jlcpcb.csv` 100% locked to the 55 canonical BOM lines in `specs/pinmap_and_bom.json` while keeping schematics electrically complete (zero overvoltage on ADC/MOSFET/opto pins), the following small passive sub-networks are explicitly modeled as `RevA_BOM_SubNet` blocks on the schematics and **MUST be expanded into discrete 0603/SOT-23 SMT placements during interactive KiCad completion prior to fab**:

1. **`Z_Q1_CLAMP` (Sheet 1)**: `12 V` Zener (`BZT52C12`, SOD-123) + `100 kΩ` 0603 gate bias resistor across `Q1` (`AOD409`) Source–Gate to protect `|Vgs| <= 12 V` at 36 V input.
2. **`Z_FB_3V8`, `Z_FB_5V0`, `Z_FB_3V3`, `Z_BUCK3V8_AUX`, `Z_BUCK5V0_AUX` (Sheet 1)**: Precision 1% buck feedback dividers (`37.4k/10k` for 3.8 V, `52.3k/10k` for 5.0 V, `45.3k/10k` for 3.3 V) plus SCT2632 `100 nF BOOT` bootstrap caps (`BOOT`–`SW`), `100 kΩ` `RT` frequency-setting resistors to `GND`, and Type-II `COMP` RC compensation networks to `GND` per SCT2632 datasheet.
3. **`Z_AUTORESET` (Sheet 2)**: 2x `S8050` / `MMBT3904` NPN transistors + 2x `10 kΩ` base resistors for standard Espressif DTR/RTS cross-coupled auto-flash logic. Also verify `R23/R24` USB-C CC1/CC2 pulldowns use exact **`5.1 kΩ 1%`** on final SMT BOM.
4. **`Z_LTE_LVL`, `Z_USB_ISET`, `Z_RF1_PI`, `Z_RF4_PI` (Sheet 3)**: 2x NPN open-collector drivers (`MMBT3904`) for `LTE_PWRKEY`/`LTE_RST_N` + 1.8 V-to-3.3 V level shifter for `LTE_NET_STAT`, `SY6280AAC` current-limit resistor **`Z_USB_ISET` = `9.1 kΩ 1%`** (`747 mA` trip) to `GND`, and 0402 $\pi$-matching networks (`Z_RF1_PI`, `Z_RF4_PI`).
5. **`Z_DI1_LIM`, `Z_DI2_LIM`, `Z_DIV_VIN`, `Z_DIV_3V8` (Sheet 4)**: `2.2 kΩ 0805` 0.25 W input current-limiting resistors for `EL357N` DI1/DI2 (5–36 V range), `150 kΩ / 10 kΩ 1%` (`1/16`) VIN divider on `ADS1115 AIN2`, and `10 kΩ / 10 kΩ 1%` (`1/2`) 3.8 V divider on `ADS1115 AIN3`.
6. **`Z_WDT_DELAY` & Hardware Jumpers (`JP_WDT_DIS`, `JP_TERM1..3`, `JP_SDI12`) (Sheets 4 & 5)**: **`Z_WDT_DELAY` = `33 kΩ 1%`** 0603 resistor from `U23` (`TPL5010`) Pin 3 (`DELAY/M_RST`) to `GND` setting `~30 s` hardware watchdog interval. Place 2.54 mm 2-pin shrouded headers or solder bridges during interactive layout; ensure `JP_WDT_DIS` is easily accessible with the top cover removed.
7. **Copper Net-Ties (`NT_PE`, `NT_SGND`)**: Zero-BOM PCB copper bridges already placed in `rwc_node1.kicad_pcb` (`NT_PE` bridging `PE_EARTH` <-> `PE_CHASSIS`; `NT_SGND` bridging `SGND` <-> `GND` at `U17`).
8. **ESP32-S31 Production Silicon Pinout Lock**: Re-verify all `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` QFN-80 pin numbers and RMII IO-MUX mapping against Espressif's final Rev 1.0 production datasheet before Gerber tape-out (or build Variant B fallback `ESP32-S3-WROOM-1-N16R8 + W5500 + MCP2518FD`).

---

## 7. Rev A Bench Bring-Up & Rev B EMC Lab Test Plan

### Phase 1 — Rev A Power-On & Functional Bring-Up (Current-Limited Bench PSU)
1. **Unpowered Resistance Check**: Verify zero shorts (`> 1 kΩ`) on `VIN_PROT`, `VBAT_3V8`, `VBUS_5V0`, `VDD_3V3`, and `> 10 MΩ` isolation between `ISO_COM` and `GND` and between `PE_EARTH` and `GND`.
2. **Reverse-Polarity & Surge Sanity**: Apply `-24 V` (current limit `100 mA`) to `J_PWR` — verify `0 mA` draw and `0 V` on `VIN_REVPROT`.
3. **Rail Sequencing**: Apply `+24 V` (current limit `500 mA`, `JP_WDT_DIS` OPEN): verify `VBAT_3V8 = 3.80 V ±2%`, `VBUS_5V0 = 5.00 V ±2%`, `VDD_3V3 = 3.30 V ±2%`, and `LED_PWR` illuminated.
4. **Console & Auto-Flash**: Connect `J_USBC`; verify `CH343P` enumeration, `ESP32-S31` ROM bootloader entry via DTR/RTS, and 16 MB Flash + 16 MB PSRAM probe.
5. **High-Current 4G Burst Test**: Insert Nano-SIM, connect 50 $\Omega$ antenna to `J_SMA1`, force LTE Cat.1 max-TX (+23 dBm) registration; measure `VBAT_3V8` ripple/droop directly at `U8` pins with 20 MHz-BW probe (pass criterion: `V_min >= 3.45 V`).
6. **Peripheral & I/O Verification**: Verify `CH182H` 100 Mbps iperf sustained load, `CH334R` USB-A 500 mA load + 750 mA overcurrent foldback, dual RS485 loopback, RS232 loopback, CAN-FD 5 Mbps loopback, DI1/DI2 24 V wet-contact isolation, 4–20 mA `ADS1115` calibration (`< 0.2%` FS error across 4/12/20 mA + `< 3.5 mA` open-circuit fault), DO1/DO2 100 mA inductive load switching, `RX8025T` CR1220 power-off retention, and `TPL5010` 30 s watchdog reset when `JP_WDT_DIS` is closed.

### Phase 2 — Rev B Pre-Compliance & Accredited EMC Lab Plan
1. **RF Conducted / Radiated Tuning**: Measure S11 return loss on `J_SMA1` (LTE bands B1/B3/B5/B8/B34/B38/B39/B40/B41) and `J_SMA4` (2.4–2.4835 GHz) using VNA; tune `Z_RF1_PI` and `Z_RF4_PI` for `S11 <= -12 dB`.
2. **IEC 61000-4-2 ESD**: Contact `±8 kV` / Air `±15 kV` to enclosure, RJ45, USB-A, USB-C, SMA shells, and field terminal screws — Criteria A/B (no latch-up, auto-recovery via WDT if upset).
3. **IEC 61000-4-4 EFT & IEC 61000-4-5 Surge**: `±2 kV` EFT on DC power, `±1 kV` clamp injection on RS485/CAN/ETH; `±1 kV` DM / `±2 kV` CM surge on `J_PWR` — verify MOV/TVS clamping and continuous telemetry without MCU reset.
4. **Thermal Soak (`-40 °C` to `+70 °C` Ambient)**: Run worst-case `8.5 W` continuous load inside the aluminum DIN-rail enclosure; verify `U1`, `U8`, `U10`, and `L2` case temperatures remain `>= 15 °C` below datasheet maximum ratings.
