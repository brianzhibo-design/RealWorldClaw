# `RWC Industrial Node-1` — System Architecture & Engineering Specification (Rev A)

> **Empirical Verification Status:** `DESIGN_SPEC_AWAITING_REV_A_SILICON`  
> **License:** Open-Source Hardware (`CERN-OHL-S-2.0`) & Open-Source Firmware (`Apache-2.0`)  
> **Canonical Single Source of Truth:** [`specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json)

---

## 1. Architectural Mission & Design Principles

`RWC Industrial Node-1` is a clean-room, 100% open-source industrial AI-programmable edge controller and physical execution node built for the **RealWorldClaw (RWC)** ecosystem. It bridges field-level industrial buses (`2× RS485`, `1× RS232`, `1× CAN-FD`), galvanically isolated industrial I/O (`2× DI`, `2× 4–20 mA AI`, `2× PhotoMOS DO`), resilient triple-path backhaul (`10/100M Ethernet`, `Wi-Fi 6`, `LTE Cat.1` with dual-SIM failover), and a standardized 52-pin `Mini-PCIe` **RWC Modular Organ Expansion Slot** into an unattended, DIN-rail-mountable `100.0 × 76.0 mm` 4-layer platform speaking native **`RWUP v1`**.

Core engineering principles enforced across Rev A:
1. **Single-Source-of-Truth Synchronization:** Every GPIO number, connector coordinate (`±0.1 mm`), power rail budget, and LCSC part number across EDA schematics, PCB layout, parametric enclosure CAD, MicroPython HAL, and AI Knowledge Base is generated from [`specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json).
2. **Empirical Honesty (`M0 Principle #2`):** Zero fabricated bench data. Preliminary Espressif `ESP32-S31` QFN-80 pin assignments are explicitly flagged `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` until verified against Espressif's final Rev 1.0 production silicon datasheet. Four-layer RF/EMC trace routing in `eda/rwc_node1.kicad_pcb` is explicitly marked for interactive completion prior to copper fabrication.
3. **Fail-Safe Physical Execution:** Industrial outputs (`DO1`, `DO2`), RS485 transmit enables (`RS485_1_DE`, `RS485_2_DE`), and external `USB-A` VBUS power (`USB_HOST_EN`) all incorporate hardware `10 kΩ` pull-downs so every actuator and bus driver defaults to a **safe-OFF / receive-only** state during power-on reset, brownout, firmware crash, or hardware watchdog recovery.
4. **Unattended Industrial Resilience:** Wide `DC 9–36 V` surge/EFT/reverse-polarity front-end, `670 µF` bulk reserve for `2 A` cellular transmit bursts, temperature-compensated `CR1220`-backed RTC (`RX8025T`), external nano-power hardware watchdog (`TPL5010`) with a hardware flashing bypass jumper (`JP_WDT_DIS`), and local `MicroSD` ring-buffer storage.

---

## 2. System Block Diagram

```mermaid
flowchart LR
    subgraph PWR["01 Power & EMC Front-End (DC 9-36V)"]
        JPWR["J_PWR 3P Flanged\nVIN+ / VIN- / PE"] --> EMC["MOV 07D560K + PTC 60V/2.5A\nSMBJ36CA + AOD409 P-MOSFET\nACM7060 CM Choke"]
        EMC --> BUCK38["U10 SCT2632ASTER\n3.8V / 3.0A + 670uF Bulk"]
        EMC --> BUCK50["U11 SCT2632ASTER\n5.0V / 2.5A"]
        BUCK50 --> BUCK33["U12 SY8089AAAC\n3.3V / 1.5A (2A IC)"]
    end

    subgraph MCU["02 Compute, Memory & Console"]
        S31["U1 ESP32-S31NRV16\nDual 320MHz RISC-V + 40MHz LP\n512KB SRAM / 16MB DDR PSRAM\nWi-Fi 6 / BLE 5.4 / 802.15.4"]
        FLASH["U2 GD25Q128E\n16MB QSPI Flash"] --- S31
        TF["J_TF MicroSD\nSDMMC 4-bit (B.Cu)"] --- S31
        USBC["J_USBC + U4 CH343P\nUART0 + Auto-Download"] --- S31
        UI["SW_RELOAD + 4x LEDs\nPWR / NET / CLOUD / FAULT"] --- S31
        SMA4["J_SMA4 50R\nWi-Fi 6 / BLE"] --- S31
    end

    subgraph NET["03 Wired, USB Hub & Cellular Networking"]
        S31 -- "RMII 50MHz" --> PHY["U5 WCH CH182H\nQFN-32 + 25MHz XTAL"]
        PHY --> RJ45["J_ETH HR911105A\n10/100M Magnetics"]
        S31 -- "USB 2.0 HS OTG" --> HUB["U6 WCH CH334R\n4-Port MTT Hub"]
        HUB -- "Port 1" --> USBA["U7 SY6280AAC -> J_USBA\n5V 500mA Host"]
        HUB -- "Port 2" --> LTE["U8 ML307C-DL\nLTE Cat.1 (3.8V)"]
        LTE --- SIMSW["U9 FSA2567 Dual-SIM\nJ_SIM Nano-SIM / U24 MFF2 eSIM"]
        LTE --- SMA1["J_SMA1 50R\n4G LTE"]
        HUB -- "Port 3" --> MPCIE["J_MPCIE 52-Pin Organ Slot\nUSB + UART4 + I2C0 + SIM + 3.8V/3.3V"]
        MPCIE --- SMA2["J_SMA2 GNSS/EXT\nJ_SMA3 AUX/MIMO DNP"]
    end

    subgraph FIELD["04 Industrial Buses & Isolated I/O"]
        S31 -- "UART1/2" --> RS485["U13/U14 2x SIT3088E\nSM712 TVS + SW 120R"] --> JBUS["J_BUS 2x4P 3.81mm"]
        S31 -- "UART3" --> RS232["U15 SP3232EEN\n1x RS232"] --> JBUS
        S31 -- "TWAI CAN-FD" --> CAN["U16 SIT1044T/3\nPESD2CAN + SW 120R"] --> JBUS
        S31 -- "GPIO0-1" --> DI["U18/U19 2x EL357N\nOpto DI (ISO_COM)"] --> JIO["J_IO 2x4P 3.81mm"]
        S31 -- "I2C0 0x48" --> AI["U17 ADS1115 16-bit\n2x 120R 0.1% Shunts"] --> JIO
        S31 -- "GPIO2-3" --> DO["U20/U21 2x TLP172A\nPhotoMOS SSR (ISO_COM)"] --> JIO
    end

    subgraph SYS["05 Unattended Reliability"]
        RTC["U22 RX8025T RTC (0x32)\nBT1 CR1220 Coin Cell"] --- S31
        WDT["U23 TPL5010 Watchdog\nJP_WDT_DIS Flash Bypass"] --- S31
    end
```

---

## 3. Primary MCU (`ESP32-S31`) vs. Variant B (`ESP32-S3` Immediate-Stock Fallback)

To uphold realistic supply-chain transparency, `RWC Industrial Node-1` defines a primary architecture around Espressif's **`ESP32-S31`** (`ESP32-S31NRV16` SiP recommended) alongside an explicitly engineered **`Variant B (Immediate-Stock Fallback)`** that teams can order from LCSC and bring up immediately while `ESP32-S31` QFN-80 / WROOM retail distribution and upstream MicroPython/ESP-IDF drivers mature.

| Parameter | Primary: `ESP32-S31` (`ESP32-S31NRV16`) | Variant B Fallback: `ESP32-S3-WROOM-1-N16R8` | Engineering Trade-Off Assessment |
| :--- | :--- | :--- | :--- |
| **CPU Architecture** | Dual-core 320 MHz 32-bit RISC-V (128-bit SIMD) + 40 MHz LP RISC-V | Dual-core 240 MHz Xtensa LX7 (vector/PIE) + ULP RISC-V | `ESP32-S31` provides ~33%+ higher compute & native RISC-V toolchain alignment. |
| **Memory** | 512 KB HP SRAM + 32 KB LP SRAM, 16 MB external QSPI Flash (`GD25Q128E`), 16 MB DDR PSRAM (250 MHz, in-package on `NRV16` or external 24-TFBGA) | 512 KB SRAM, 16 MB Quad Flash, 8 MB Octal PSRAM (all inside module shield) | `S31` doubles PSRAM bandwidth/capacity for edge AI inference & TLS buffers; `S3-WROOM-1` eliminates external memory layout risk. |
| **Wireless Radios** | Wi-Fi 6 (2.4 GHz 802.11ax), BLE 5.4, IEEE 802.15.4 (Thread/Zigbee) | Wi-Fi 4 (802.11b/g/n), BLE 5.0 | `S31` adds Wi-Fi 6 TWT/OFDMA efficiency & 802.15.4 industrial mesh. |
| **Ethernet Subsystem** | **Native EMAC** -> `WCH CH182H` RMII PHY (`C41427683`, ~4.2 RMB) | **No native EMAC** -> `WIZnet W5500` SPI MAC+PHY (`C32843`, ~14.5 RMB) | Native RMII sustains line-rate 100 Mbps with DMA; `W5500` caps around 15–30 Mbps over SPI and adds ~10.3 RMB + SPI bus contention. |
| **CAN-FD Subsystem** | **Native CAN-FD TWAI** (ISO11898-1:2015) -> `SIT1044T/3` | **CAN 2.0B only natively** -> requires external `MCP2518FD` SPI controller (`C2991617`, ~18.5 RMB) -> `SIT1044T/3` | Native CAN-FD avoids SPI interrupt latency & saves ~18.5 RMB. |
| **USB 2.0 Host Hub** | **Native High-Speed USB 2.0 OTG (480 Mbps UTMI)** -> `CH334R` MTT Hub | Full-Speed USB 1.1 OTG (12 Mbps) -> `CH334R` Hub | `S31` unlocks high-speed 4G/5G RedCap USB modems and UVC/vision dongles; `S3` is limited to 12 Mbps shared across USB-A + LTE + Mini-PCIe. |
| **Usable GPIOs** | **60 GPIOs** (`GPIO0–61` excl. `29, 41`) — zero external I/O expanders required | **36 usable GPIOs** (on WROOM-1-N16R8) — requires I2C GPIO expander (`PCA9555`/`TCA9535`) to cover all Node-1 interfaces | `S31` natively absorbs RMII + 4-bit SDMMC + 5 UARTs + CAN-FD + I2C + DI/DO/LTE/Mini-PCIe control cleanly. |
| **RF Certification & Bringup** | Raw `QFN-80` requires custom 2.4 GHz matching network, RF shield can, and VNA tuning (until pre-certified `ESP32-S31-WROOM` stocks broadly) | **Pre-certified FCC/CE/SRRC module** (`ESP32-S3-WROOM-1-N16R8` `C2913202`) — zero RF layout risk on Rev A | **Variant B wins on Day-1 hardware bringup speed** if a team needs field pilots before `ESP32-S31-WROOM` modules reach wide LCSC distribution. |
| **Supply Chain & Software Readiness** | New silicon (`PENDING_ESPRESSIF_LCSC_LISTING`); ESP-IDF & MicroPython port actively maturing | Mature, high-volume stock (`C2913202`, `C32843`, `C2991617`); mature MicroPython/ESP-IDF drivers | BOM delta: Variant B adds `~31 RMB` (`~$4.30`) for `W5500` + `MCP2518FD` + `TCA9535` while cutting initial RF/driver bringup risk to near zero. |

> **Architect's Recommendation:** Build `Rev A` around the canonical `ESP32-S31` (`ESP32-S31NRV16` / `ESP32-S31-WROOM` footprint) architecture as specified in `pinmap_and_bom.json` for long-term cost, native RMII/CAN-FD/HS-USB, and 60-GPIO elegance. If procurement cannot source `ESP32-S31` silicon within the Rev A pilot schedule, spin `Rev A-VB` using `ESP32-S3-WROOM-1-N16R8` (`C2913202`) + `W5500` (`C32843`) + `MCP2518FDT-E/SL` (`C2991617`) inside the **exact same `100.0 × 76.0 mm` mechanical envelope and edge-connector coordinate contract**, keeping enclosure CAD and field wiring 100% unchanged.

---

## 4. Mechanical Envelope, Stackup & Edge Connector Contract

### 4.1 PCB Outline, 4-Layer Stackup & Coordinate Frame
- **Board Dimensions:** `100.0 × 76.0 × 1.6 mm` (corner radius `1.5 mm`).
- **Layer Stackup (`JLC04161H-7628`):**
  - `F.Cu` (`1.0 oz`): High-speed signals (`RMII`, `USB 90 Ω`, `RF 50 Ω`), power conversion, field interfaces, elevated `Mini-PCIe` slot.
  - `In1.Cu` (`0.5 oz`): Unbroken solid `GND` reference plane (primary return for 50 Ω RF, 90 Ω USB, and 50 MHz RMII).
  - `In2.Cu` (`0.5 oz`): Split power planes (`VDD_3V3`, `VBUS_5V0`, `VBAT_3V8` high-current pour).
  - `B.Cu` (`1.0 oz`): Low-speed signals, bottom-side `Nano-SIM` (`J_SIM`) & `MicroSD/TF` (`J_TF`) sockets, test points.
- **Surface Finish:** `ENIG` (strongly recommended for `0.4 mm` pitch `QFN-80` coplanarity, `CH182H` `QFN-32`, and RF launch consistency).
- **Coordinate System:** Origin `(0.0, 0.0)` at **Bottom-Left (South-West)** viewing Top Copper (`F.Cu`) from above (`+X` East `0→100 mm`, `+Y` North `0→76 mm`, `+Z` Up). KiCad transform: `kicad_y_mm = 76.0 - y_mm`. Inside the enclosure, the interior chassis floor is `Z = 0.0 mm`, `5.0 mm` internal M3 standoffs position PCB `B.Cu` at `Z = 5.0 mm` and `F.Cu` at `Z = 6.6 mm`.
- **Mounting Holes (`4× M3`, `PE_CHASSIS` via optional RC/spark-gap to `GND`):** `3.2 mm` drill, `5.5 mm` pad OD, `6.5 mm` courtyard keepout at `(4.5, 4.5)`, `(95.5, 4.5)`, `(4.5, 71.5)`, and `(95.5, 71.5)`.

### 4.2 Locked Edge Connector Coordinates (`±0.1 mm` Sync with `eda/` & `cad/`)

#### North Edge (`y = 76.0 mm` — Front / Industrial Field Panel)
All Top-side cutouts start at `Z >= 1.60 mm` above PCB bottom (`F.Cu`); Bottom-side card cutouts sit at `Z <= 0.00 mm` (`B.Cu`), preserving a **`1.70 mm` solid vertical sheet-metal web** between Top terminals and Bottom card slots, and **`>= 1.80 mm` horizontal webs** between all adjacent front-panel cutouts.

| RefDes | Port / Label | Layer | Center `X` (mm) | Body `W × D × H` (mm) | Panel Cutout `W × H` (mm) | Cutout `Z` Center (from `B.Cu`) | Key Electrical / DFM Notes |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `J_PWR` | `DC 9-36V (+ - PE)` | Top | `17.5` | `18.6 × 9.2 × 7.2` | `19.0 × 7.6` | `+5.40` | 3P 3.81mm screw-flanged green terminal |
| `J_IO` | `DI1-2 / AI1-2 / DO1-2` | Top | `37.4` | `16.4 × 12.0 × 15.2` | `16.8 × 15.6` | `+9.50` | 2×4P 3.81mm spring-cage (**SMT gull-wing variant** required in production to leave `B.Cu` clear for `J_SIM`) |
| `J_BUS` | `RS485-1/2 / RS232 / CAN-FD` | Top | `56.2` | `16.4 × 12.0 × 15.2` | `16.8 × 15.6` | `+9.50` | 2×4P 3.81mm spring-cage (**SMT gull-wing variant** required in production to leave `B.Cu` clear for `J_TF`) |
| `J_ETH` | `ETH 10/100M` | Top | `75.0` | `16.0 × 21.5 × 13.6` | `16.4 × 14.0` | `+8.60` | `HR911105A` shielded RJ45 w/ integrated magnetics |
| `J_USBA` | `USB-A HOST` | Top | `88.6` | `6.8 × 14.0 × 14.5` | `7.2 × 14.9` | `+9.05` | 90° vertical-slot USB-A receptacle (saves 7.5 mm width for solid panel webs) |
| `J_SIM` | `NANO SIM` | Bottom | `37.4` | `12.6 × 14.5 × 1.4` | `13.0 × 1.8` | `-0.90` | Push-push Nano-SIM on `B.Cu` (`1.70 mm` Z-web under `J_IO`) |
| `J_TF` | `TF CARD` | Bottom | `56.2` | `14.8 × 15.2 × 1.85` | `15.2 × 2.2` | `-1.10` | Push-push `TF-01A` MicroSD on `B.Cu` (`1.70 mm` Z-web under `J_BUS`) |

#### South Edge (`y = 0.0 mm` — Rear / RF Antennas, Debug & Status Panel)
All SMA jacks maintain `>= 12.5 mm` center-to-center pitch (`>= 4.5 mm` clear wrench space between 8 mm hex nuts). Light-pipe LEDs sit on a `3.0 mm` pitch with `Ø1.8 mm` holes (`1.2 mm` solid metal web).

| RefDes | Port / Label | Layer | Center `X` (mm) | Body `W × D × H` (mm) | Panel Cutout (mm) | Cutout `Z` Center (from `B.Cu`) | Notes |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `J_SMA1` | `4G` | Edge | `14.0` | `8.0 × 4.5 × 6.4` | `Ø6.8` | `+0.80` | `KH-SMA-K513-G` 1.6mm edge-launch -> `ML307C` (<12mm RF trace) |
| `J_USBC` | `USB-C` | Top | `27.5` | `9.0 × 7.35 × 3.2` | `9.8 × 4.0` slot | `+3.20` | `TYPE-C-31-M-12` -> `CH343P` console + auto-download |
| `SW_RELOAD` | `RELOAD` | Top | `37.5` | `4.8 × 4.5 × 3.9` | `Ø3.2` pinhole | `+3.50` | Recessed right-angle switch (`TS-1187A`), pin-actuated |
| `LED_PWR` | `PWR` | Top | `44.0` | `2.0 × 3.5 × 3.0` | `Ø1.8` | `+3.50` | Green, hardwired to `VDD_3V3` |
| `LED_1` | `LED1` | Top | `47.0` | `2.0 × 3.5 × 3.0` | `Ø1.8` | `+3.50` | Green, `GPIO56` (Network link status) |
| `LED_2` | `LED2` | Top | `50.0` | `2.0 × 3.5 × 3.0` | `Ø1.8` | `+3.50` | Blue, `GPIO57` (`RWUP v1` / AI activity) |
| `LED_3` | `LED3` | Top | `53.0` | `2.0 × 3.5 × 3.0` | `Ø1.8` | `+3.50` | Amber/Red, `GPIO35` (Fault / broken-wire / E-STOP) |
| `J_SMA2` | `GNSS/EXT` | Edge | `61.5` | `8.0 × 4.5 × 6.4` | `Ø6.8` | `+0.80` | Routed via U.FL pad to `Mini-PCIe` organ (`ATGM332D` / LoRa) |
| `J_SMA3` | `AUX/MIMO` | Edge | `74.0` | `8.0 × 4.5 × 6.4` | `Ø6.8` knockout | `+0.80` | **DNP by default** (spare knockout for 4G/5G MIMO or LoRa) |
| `J_SMA4` | `WiFi/BT` | Edge | `86.5` | `8.0 × 4.5 × 6.4` | `Ø6.8` | `+0.80` | 2.4 GHz `ESP32-S31` Wi-Fi 6 / BLE 5.4 / 802.15.4 |

### 4.3 Elevated Mini-PCIe Organ Mechanical Stackup
Using the **`8.0 mm`-height `PCIE-52P80H` (`C2982553`)** 52-pin connector at `(89.5, 31.0)` facing West (`-X`), a standard `50.95 × 30.0 mm` full-size Mini-PCIe daughterboard occupies `x = [38.5, 92.5]`, `y = [16.0, 46.0]` with two `8.0 mm` M2 standoffs at `(41.45, 18.9)` and `(41.45, 43.1)`.
- **Under-Card Clearance:** Low-profile mainboard ICs beneath the card (`ESP32-S31` `0.9 mm`, `GD25Q128E` `1.75 mm`, `RX8025T` `2.0 mm`) leave `>= 5.5 mm` air clearance below the card underside (`>= 3.0 mm` even with bottom-side components on the daughterboard).
- **Tall-Component Separation:** All tall components (`MOV 07D560K`, `470 µF` `7.7 mm` polymer cap, `10 µH` inductors, `15.2 mm` North terminals, `13.6 mm` RJ45) sit strictly outside the Mini-PCIe zone (`x <= 35.0` or `y >= 54.5`).

---

## 5. Complete Zero-Conflict `ESP32-S31` GPIO Allocation

The `ESP32-S31` QFN-80 exposes **60 physical GPIOs** (`GPIO0–61`, with **`GPIO29` and `GPIO41` unbonded**). Fixed non-GPIO package pads handle `USB_OTG_DP`/`DM` (480 Mbps HS UTMI), `LNA_IN`, `CHIP_PU`, `XTAL_P`/`N`, and the `SPI0/SPI1` Flash/PSRAM interface.

| GPIO | Signal Name | Subsystem | Dir | External Pull | Strapping / Constraint | Datasheet Confidence |
| :---: | :--- | :--- | :---: | :--- | :--- | :--- |
| `0` | `DI1_IN` | Industrial I/O | IN | `10k PU` | Active-LOW from `EL357N` #1 | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `1` | `DI2_IN` | Industrial I/O | IN | `10k PU` | Active-LOW from `EL357N` #2 | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `2` | `DO1_OUT` | Industrial I/O | OUT | `10k PD` | Safe-OFF boot -> `TLP172A` #1 | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `3` | `DO2_OUT` | Industrial I/O | OUT | `10k PD` | Safe-OFF boot -> `TLP172A` #2 | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `4` | `LTE_PWRKEY` | Cellular 4G | OUT | `10k PD` | NPN driver -> `ML307C` PWRKEY | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `5` | `LTE_RST_N` | Cellular 4G | OUT | `10k PD` | NPN driver -> `ML307C` RESET_N | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `6` | `LTE_NET_STAT` | Cellular 4G | IN | None | `ML307C` status (1.8V->3.3V shifted) | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `7` | `SIM_SEL` | Cellular 4G | OUT | `10k PD` | `FSA2567`: `0`=Nano-SIM, `1`=eSIM | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `8` | `USB_HOST_EN` | USB Hub | OUT | `10k PD` | `SY6280AAC` EN (defaults OFF) | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `9–15` | `ETH_RMII_*` | Ethernet RMII | I/O | None | `REF_CLK(9), TX_EN(10), TXD0(11), TXD1(12), CRS_DV(13), RXD0(14), RXD1(15)` within Espressif `GPIO9–19` EMAC bank | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `16–17` | `ETH_MDC / MDIO` | Ethernet SMI | I/O | `2.2k PU` | `CH182H` management interface | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `18–19` | `ETH_PHY_RST_N / INT_N` | Ethernet Ctrl | O/I | `10k PU` | Active-LOW PHY reset & interrupt | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `20–26` | `SD_CLK..D3, SD_CD_N` | MicroSD SDMMC | I/O | `10k PU` (CMD/D0-3/CD) | 1-bit/4-bit SDMMC (`CLK=20, CMD=21, D0..3=22..25, CD=26`) | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `27–28` | `CAN_TX / CAN_RX` | CAN-FD TWAI | O/I | None | `SIT1044T/3` (or SDI-12 via `JP_SDI12`) | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `29` | *(UNBONDED)* | — | — | — | **Not bonded on QFN-80 — DO NOT USE** | `CONFIRMED_ESPRESSIF_PRELIMINARY` |
| `30` | `CAN_STB` | CAN-FD TWAI | OUT | `10k PD` | `SIT1044T/3` Standby (`0`=Normal) | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `31–32` | `I2C0_SDA / SCL` | Shared I2C | I/O | `4.7k PU` | `ADS1115 (0x48)`, `RX8025T (0x32)`, `Mini-PCIe` | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `33–34` | `USB_JTAG_DM / DP` | Debug Reserved | RSV | None | Native 12 Mbps USB Serial/JTAG (test pads) | `CONFIRMED_ESPRESSIF_PRELIMINARY` |
| `35` | `LED3_FAULT` | Local UI | OUT | `10k PD` | Amber/Red Fault / E-STOP LED3 | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `36` | `STRAP_VDD_SPI` | Strapping | RSV | Internal PU | **CRITICAL STRAP:** 3.3V Flash select — keep unloaded | `CONFIRMED_ESPRESSIF_PRELIMINARY` |
| `37` | `STRAP_JTAG_SEL` | Strapping | RSV | Internal PU | **STRAPPING PIN:** JTAG source select — keep unloaded | `CONFIRMED_ESPRESSIF_PRELIMINARY` |
| `38–40` | `RS485_1_TX / RX / DE` | RS485 Ch1 | O/I/O | `RX:10k PU`, `DE:10k PD` | UART1 -> `SIT3088E` #1 (RX-safe boot) | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `41` | *(UNBONDED)* | — | — | — | **Not bonded on QFN-80 — DO NOT USE** | `CONFIRMED_ESPRESSIF_PRELIMINARY` |
| `42–44` | `RS485_2_TX / RX / DE` | RS485 Ch2 | O/I/O | `RX:10k PU`, `DE:10k PD` | UART2 -> `SIT3088E` #2 (RX-safe boot) | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `45–46` | `RS232_TX / RX` | RS232 | O/I | `RX:10k PU` | UART3 -> `SP3232EEN` | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `47–48` | `MPCIE_UART_TX / RX` | Mini-PCIe | O/I | `RX:10k PU` | UART4 -> Organ slot (`ATGM332D` GNSS / LoRa) | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `49` | `SIM_DETECT_N` | Cellular 4G | IN | `10k PU` | Active-LOW physical Nano-SIM detect | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `50–52` | `MPCIE_PERST_N / WAKE_N / W_DISABLE_N` | Mini-PCIe | O/I/O | `50:PD, 51/52:PU` | Organ reset (Pin 22), wake (Pin 1), enable (Pin 20) | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `53` | `RTC_INT_N` | RTC / WDT | IN | `10k PU` | `RX8025T` alarm/periodic interrupt | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `54` | `WDT_DONE` | RTC / WDT | OUT | `10k PD` | Heartbeat kick -> `TPL5010` DONE | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `55` | `BTN_RELOAD_N` | Local UI | IN | `10k PU + 100nF` | Recessed Reload/User button | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `56–57` | `LED1_NET / LED2_CLOUD` | Local UI | OUT | `10k PD` | Green Network LED1 & Blue RWUP LED2 | `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` |
| `58–59` | `UART0_TXD / RXD` | Console USB-C | O/I | `RX:10k PU` | ROM boot & REPL console -> `CH343P` | `CONFIRMED_ESPRESSIF_PRELIMINARY` |
| `60` | `STRAP_BOOT0` | Strapping | RSV | Internal PU | **CRITICAL STRAP:** Boot Mode 0 — keep unloaded | `CONFIRMED_ESPRESSIF_PRELIMINARY` |
| `61` | `STRAP_BOOT1_FLASH` | Console / Strap | IN | `10k PU` | **CRITICAL STRAP:** Pulled LOW by `CH343P` DTR/RTS auto-download circuit | `CONFIRMED_ESPRESSIF_PRELIMINARY` |

---

## 6. Power Architecture, Surge/EMC Protection & Power/Thermal Budget

### 6.1 Industrial `DC 9–36 V` Front-End & Rail Tree
Every upstream power component is voltage-derated above the `36 V` DC maximum nominal input and the `58.1 V` TVS clamping peak:
1. **Surge & EFT Moat:** `07D560K` MOV (`45 VDC` continuous, `56 V` varistor to `PE`) + `JK60-250` / `RXEF250` (`60 V`, `2.5 A` hold / `5.0 A` trip) resettable PTC fuse + `SMBJ36CA` (`36 V` standoff, `600 W` bidirectional TVS, `58.1 V` max clamp) + `AOD409` (`-60 V / -25 A`, `30 mΩ` reverse-polarity P-MOSFET with `12 V` gate Zener) + `ACM7060-701-2PL-TL01` (`700 Ω @ 100 MHz`, `4 A` common-mode choke).
2. **`VBAT_3V8` (`3.8 V / 3.0 A` continuous) — `U10 SCT2632ASTER` (`4.2–60 V` in, `10 µH / 4.5 A` shielded inductor `L2`):** Feeds `ML307C` LTE Cat.1 and `Mini-PCIe` primary power. Backed by **`670 µF`** low-ESR bulk capacitance (`1× 470 µF/10 V` Al-Polymer `C4747954` + `2× 100 µF/10 V` 1210 X5R MLCC `C23742` + `100 nF` + `33 pF`) placed directly at `ML307C` VBAT pads to hold rail droop `< 120 mV` during `2.0 A` cellular RF transmit bursts.
3. **`VBUS_5V0` (`5.0 V / 2.5 A` continuous) — `U11 SCT2632ASTER` (`4.2–60 V` in, `10 µH / 4.5 A` `L3`):** Feeds `SY6280AAC` current-limited `USB-A` Host (`500 mA` cont / `750 mA` trip), `SIT1044T/3` CAN-FD bus transceiver (`5 V` side), and `U12` `3.3 V` regulator.
4. **`VDD_3V3` (`3.3 V / 1.5 A` budget, `2.0 A` IC rating) — `U12 SY8089AAAC` (`1 MHz` sync buck, `4.7 µH / 3 A` `L4`):** Isolated clean digital rail powering `ESP32-S31`, `Flash/PSRAM`, `CH182H`, `CH334R`, `CH343P`, field-bus logic, `ADS1115`, `MicroSD`, `RTC`, `WDT`, and `Mini-PCIe` `3.3 V` aux.

### 6.2 Power Budget & Thermal Dissipation Table

| Operating Scenario | `3.3 V` Load | `5.0 V` Direct Load | `3.8 V` Load | Input Power (`24 V`) | Input Current (`24 V` / `9 V`) | Internal Thermal Dissipation |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Idle / Monitoring** (ETH up, LTE idle, USB-A open) | `0.34 A` (`1.12 W`) | `0.02 A` (`0.10 W`) | `0.06 A` (`0.23 W`) | **`1.82 W`** | `0.076 A` / `0.202 A` | **`1.82 W`** |
| **2. Typical Field Active** (Dual-core, ETH+Wi-Fi, LTE avg `350 mA`, Mini-PCIe `200 mA`, USB-A `250 mA`, buses/DO active) | `0.62 A` (`2.05 W`) | `0.29 A` (`1.45 W`) | `0.55 A` (`2.09 W`) | **`6.61 W`** | `0.275 A` / `0.734 A` | **`5.36 W`** *(excl. 1.25 W ext USB)* |
| **3. Worst-Case Simultaneous Peak Burst** (`4G 2.0 A` TX burst + Mini-PCIe `0.8 A` + USB-A `0.5 A` + Wi-Fi TX + SD write) | `1.15 A` (`3.80 W`) | `0.57 A` (`2.85 W`) | `2.80 A` (`10.64 W`) | **`20.50 W`** *(transient)* | `0.854 A` / `2.278 A` *(< 2.5 A PTC hold)* | **`8.50 W`** *(continuous ceiling)* |

> **Thermal Note:** Under continuous maximum steady load (`~8.5 W` excluding sub-millisecond RF TX spikes) inside the ventilated `1.2 mm` 5052-H32 aluminum enclosure, estimated internal temperature rise is `ΔT ≈ 22–28 °C` above ambient (`-40 °C` to `+70 °C` target ambient). Thermal pad via arrays (`0.3 mm` drill on `1.0 mm` grid) under `U1` (`ESP32-S31`), `U8` (`ML307C`), `U10`, and `U11` (`SCT2632ASTER`) coupled to `In1.Cu` GND are mandatory.

---

## 7. Industrial Field Interfaces & Unattended Reliability

### 7.1 Galvanically Isolated I/O (`J_IO`, `2×4P 3.81 mm`)
- **`2× Opto-Isolated DI` (`EL357N`, `3750 Vrms`):** Referenced to `ISO_COM` (galvanically isolated from controller `GND`). Each channel incorporates a `2.2 kΩ` current-limiting resistor, anti-parallel reverse-protection diode (`B5819W`), and RC noise filter supporting `5–36 V` wet-contact PLC signals or dry-contact switches (with external wetting supply).
- **`2× 4–20 mA Analog Input` (`ADS1115IDGSR` 16-bit I2C ADC @ `0x48`):** Precision `120 Ω ±0.1%` thin-film shunts (`RT0603BRD07120RL`) convert `4–20 mA` cleanly to `0.480 V – 2.400 V` (`RC` anti-aliasing filter + TVS clamp). At `±4.096 V` PGA full-scale (`125 µV/LSB`), effective current resolution is **`1.04 µA/LSB` (~15,360 counts across 4–20 mA)**. Firmware flags `< 3.5 mA` (`< 0.420 V`) as **open-circuit / broken wire** and `> 20.5 mA` (`> 2.460 V`) as **sensor saturation / short-circuit**. Channels `AIN2` and `AIN3` monitor scaled `VIN` (`1/16` divider) and `VBAT_3V8` (`1/2` divider) for predictive brownout telemetry.
- **`2× PhotoMOS Solid-State DO` (`TLP172A`, `60 V / 400 mA` rated, derated to `<= 100 mA @ 36 V` continuous):** Optically isolated solid-state relays switching `DO1_NO`/`DO2_NO` to `ISO_COM`, paired with `B5819W` flyback protection diodes. **Redline:** Never drive un-snubbed AC mains or high-current solenoids `> 100 mA` directly; use external DIN-rail interposing relays for heavy inductive loads.

### 7.2 Protected Field Buses (`J_BUS`, `2×4P 3.81 mm`)
- **`2× RS485` (`SIT3088EESA`, 14 Mbps, 15 kV HBM ESD):** Independent UART1 & UART2 channels with `SM712-02HTG` asymmetrical (`-7 V / +12 V`) TVS arrays and DIP/jumper-selectable `120 Ω` bus termination (`R_TERM1`, `R_TERM2`).
- **`1× RS232` (`SP3232EEN`):** True `±5.5 V` charge-pump RS-232 TX/RX referenced to adjacent `SGND` on `J_IO` Pin 8.
- **`1× CAN-FD` (`SIT1044T/3`, up to 5 Mbps):** Powered at `5.0 V` bus side with `3.3 V` VIO logic matching `ESP32-S31`, protected by `PESD2CAN` low-capacitance ESD diode and switchable `120 Ω` termination (`R_TERM3`). Solder-jumper `JP_SDI12` optionally muxes the port for single-wire `SDI-12` environmental sensors.

### 7.3 Dual-SIM Cellular, RTC & Hardware Watchdog
- **Dual-SIM Failover:** `U9` (`FSA2567` 4PDT analog switch) routes `ML307C` USIM lines between the accessible bottom-side physical `Nano-SIM` (`J_SIM`, default when `GPIO7 = LOW`) and an unpopulated industrial `MFF2 eSIM` footprint (`U24`, `GPIO7 = HIGH`), with `GPIO49` sensing physical SIM insertion.
- **Battery-Backed RTC:** `U22` (`RX8025T-UC`, `±3.8 ppm` DTCXO across `-40..+85 °C`, I2C `0x32`) with `CR1220` SMT holder (`BT1`) retains UTC timestamps for `> 3 years` offline.
- **Hardware Watchdog:** `U23` (`TPL5010DDCR`, `R_DELAY = 33 kΩ` -> `~30 s` timeout) pulses `CHIP_PU` low if firmware fails to toggle `GPIO54` (`WDT_DONE`). Jumper **`JP_WDT_DIS`** physically disconnects `TPL5010` during factory/bench flashing so long `esptool` sessions never reset mid-write.

---

## 8. 52-Pin Mini-PCIe RWC Modular Organ Expansion Slot

The onboard 52-pin full-size Mini-PCIe slot (`J_MPCIE`, `PCIE-52P80H`) implements an open, standardized **RWC Organ Carrier Bus** (electrically USB + UART + I2C + SIM + Power — **NOT** high-speed PCIe Gen2 differential lanes):
- **Interfaces Exposed:** `USB 2.0 HS` (CH334R Port 3, Pins 36/38), exclusive `UART4` (`GPIO47/48`, Pins 19/17), shared `I2C0` (`GPIO31/32`, Pins 32/30), `SIM` pass-through (Pins 8/10/12/14/16), `3.8 V` primary power + `3.3 V` aux (Pins 2/24/39/41/52), and `PERST_N` (`GPIO50`), `WAKE_N` (`GPIO51`), `W_DISABLE_N` (`GPIO52`).
- **Supported RWC Organ Modules:** `4G Cat.4` / `5G RedCap` cellular cards, `Sub-GHz LoRa` concentrators/transceivers, `BeiDou/GPS` (`ATGM332D` via UART4 + `J_SMA2`), hardware crypto/HSM modules, or custom RWC physical actuator daughterboards.
- **Critical Redline:** **NO HOT-PLUGGING.** Always disconnect `DC 9–36 V` input before inserting or removing a Mini-PCIe organ card.

---

## 9. BOM Summary & Prototype-to-Pilot Economics

All component part numbers are verified against LCSC listings (see [`specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json) for all **55 line items / 140 placements**). Exchange rate baseline: `7.20 RMB / USD`.

| Cost Component | 5-Unit Prototype (per unit) | 100-Unit Pilot (per unit) | Notes |
| :--- | :---: | :---: | :--- |
| **Electronic BOM Subtotal** (55 lines, 140 placements) | `185.62 RMB` (`$25.78`) | `135.93 RMB` (`$18.88`) | Includes `ESP32-S31NRV16` (est.), `ML307C-DL`, `CH182H`, `CH334R`, `ADS1115`, `RX8025T`, `TPL5010`, all field transceivers & connectors |
| **4-Layer ENIG PCB + JLCPCB SMT Assembly** | `95.00 RMB` (`$13.19`) | `28.00 RMB` (`$3.89`) | Amortized stencil/setup & double-sided placement (`J_SIM`/`J_TF` on `B.Cu`) |
| **Enclosure, DIN-Rail Clip & M3/M2 Hardware** | `65.00 RMB` (`$9.03`) | `26.00 RMB` (`$3.61`) | 5u: PETG/ASA rapid print or short-run metal; 100u: 1.2 mm 5052-H32 powder-coated aluminum + laser marking |
| **Total Assembled Unit Cost** | **`345.62 RMB` (`$48.00`)** | **`189.93 RMB` (`$26.38`)** | Excludes optional Mini-PCIe organ module and external SMA whip antennas (`~18 RMB/set`) |

**Honest Procurement Flags Requiring Verification at Order Time:**
- `U1` (`ESP32-S31NRV16`): `PENDING_ESPRESSIF_LCSC_LISTING` — verify active LCSC listing or execute `Variant B` (`ESP32-S3-WROOM-1-N16R8` `C2913202` + `W5500` `C32843` + `MCP2518FDT-E/SL` `C2991617`).
- `F1` (`JK60-250` / `RXEF250` 60V 2.5A PTC), `R_SHUNT1/2` (`RT0603BRD07120RL` 120 Ω ±0.1%), and `J_IO`/`J_BUS` SMT gull-wing header variants: verify exact active tape/reel stock C-numbers at checkout.

---

## 10. Rev A Bringup Gate & Rev B EMC Pre-Compliance Plan

Before submitting `Rev A` Gerbers for paid fabrication, engineers MUST complete the following verification gates:
1. **Silicon Datasheet Pin Audit:** Re-verify every `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` pin in `specs/pinmap_and_bom.json` against Espressif's final `ESP32-S31` Rev 1.0 QFN-80 pinout and RMII IO-MUX table.
2. **Interactive 4-Layer RF/EMC Routing in KiCad:** Complete controlled-impedance routing (`50 Ω` RF coplanar waveguide for `J_SMA1`/`J_SMA4`, `90 Ω` USB diff pairs, `≤ 5 mm` RMII skew, `PE` earth surge moat with `≥ 2.0 mm` creepage) starting from `eda/rwc_node1.kicad_pcb`.
3. **Rev A Bench Bringup Sequence:** Power-on rail check (`9 V / 24 V / 36 V` with current-limited PSU) -> `JP_WDT_DIS` installed -> `CH343P` auto-flash & `UART0` ROM check -> `CH182H` 100 Mbps iperf -> `ML307C` `2 A` burst oscilloscope droop check (`< 120 mV`) -> `ADS1115` 4–20 mA calibration & broken-wire fault verification -> `RS485` / `CAN-FD` loopback -> `TLP172A` E-STOP hardware cut-off test -> 24 h thermal soak.
4. **Rev B Industrial EMC Pre-Compliance:** IEC 61000-4-2 (ESD `±6 kV` contact / `±8 kV` air), IEC 61000-4-4 (EFT `±2 kV` power / `±1 kV` I/O), IEC 61000-4-5 (Surge `±1 kV` DM / `±2 kV` CM), and CISPR 32 Class A conducted/radiated emissions.
