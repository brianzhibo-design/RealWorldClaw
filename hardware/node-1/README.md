# `RWC Industrial Node-1` — Open-Source Industrial AI-Programmable Edge Controller (Rev A)

> **Status:** `DESIGN_SPEC_AWAITING_REV_A_SILICON` (Clean-Room Open Hardware Baseline — complete interactive 4-layer RF/EMC routing in KiCad and verify Espressif `ESP32-S31` Rev 1.0 datasheet pins before paid fabrication).

`RWC Industrial Node-1` is a 100% open-source, DIN-rail-mountable industrial edge controller and physical execution node for **RealWorldClaw (`RWUP v1`)**. It integrates dual-core 320 MHz RISC-V compute, triple-path resilient networking (`10/100M Ethernet` + `Wi-Fi 6` + `LTE Cat.1` Dual-SIM), industrial field buses (`2× RS485`, `1× RS232`, `1× CAN-FD`), galvanically isolated industrial I/O (`2× DI`, `2× 4–20 mA AI`, `2× PhotoMOS DO`), and a 52-pin `Mini-PCIe` **RWC Modular Organ Expansion Slot** onto a `100.0 × 76.0 mm` 4-layer PCB.

---

## Key Capabilities

| Subsystem | Specification |
| :--- | :--- |
| **Primary MCU** | Espressif `ESP32-S31` (`ESP32-S31NRV16`: Dual 320 MHz RISC-V + 40 MHz LP, 512 KB SRAM, 16 MB SPI Flash `GD25Q128E`, 16 MB DDR PSRAM, Wi-Fi 6 + BLE 5.4 + 802.15.4, native RMII EMAC, native CAN-FD TWAI, native USB 2.0 HS OTG, 60 GPIOs) |
| **Immediate-Stock Fallback** | Documented **`Variant B`**: `ESP32-S3-WROOM-1-N16R8` (`C2913202`) + `W5500` (`C32843`) + `MCP2518FD` (`C2991617`) inside the identical `100.0 × 76.0 mm` enclosure & connector contract (see [`docs/ARCHITECTURE_AND_SPEC.md`](docs/ARCHITECTURE_AND_SPEC.md#3-primary-mcu-esp32-s31-vs-variant-b-esp32-s3-immediate-stock-fallback)) |
| **Networking** | `WCH CH182H` 10/100M RMII PHY + `HR911105A` magnetics RJ45; `WCH CH334R` 4-port USB 2.0 Hub -> `USB-A` Host (`SY6280AAC`), `ML307C-DL` LTE Cat.1 (`FSA2567` physical Nano-SIM + MFF2 eSIM), & `Mini-PCIe` slot |
| **Field Buses** | `2× RS485` (`SIT3088E` + `SM712` TVS + switchable 120 Ω), `1× RS232` (`SP3232EEN`), `1× CAN-FD` (`SIT1044T/3` + `PESD2CAN` + switchable 120 Ω, optional SDI-12 jumper) |
| **Industrial I/O** | `2× DI` (`EL357N` opto-isolated, dry/wet contact), `2× 4–20 mA AI` (`120 Ω ±0.1%` shunts -> `ADS1115` 16-bit I2C ADC with `<3.5 mA` broken-wire detection), `2× DO` (`TLP172A` PhotoMOS SSR `<=100 mA @ 36 V` + flyback, safe-OFF default & E-STOP latch) |
| **Power & Protection** | `DC 9–36 V` 3-pin flanged terminal (`+ / - / PE`), `07D560K` MOV + `60 V / 2.5 A` PTC + `SMBJ36CA` TVS + `AOD409` reverse-polarity P-MOSFET + `ACM7060` CM choke -> Dual `60 V` bucks (`3.8 V / 3 A` w/ `670 µF` bulk + `5.0 V / 2.5 A`) -> `3.3 V / 1.5 A` (`SY8089AAAC`) |
| **Unattended Reliability** | `RX8025T` DTCXO I2C RTC + `CR1220` backup, `TPL5010` hardware watchdog (with `JP_WDT_DIS` flash bypass), bottom `MicroSD/TF` (SDMMC 4-bit), `CH343P` USB-C console + auto-download, recessed `Reload` button, `4×` light-pipe LEDs, `3×` populated SMA + `1×` spare MIMO/LoRa knockout |
| **Mechanical Envelope** | `100.0 × 76.0 × 1.6 mm` 4L `JLC04161H-7628` PCB, 4× M3 mounting holes, 35 mm EN 60715 DIN-rail enclosure (1.2 mm 5052-H32 aluminum or PETG/ASA rapid prototype) |
| **Estimated Unit Economics** | **5-unit prototype:** `345.62 RMB` (`$48.00`) assembled (`185.62 RMB` eBOM) · **100-unit pilot:** `189.93 RMB` (`$26.38`) assembled (`135.93 RMB` eBOM) |

---

## Repository Structure

```text
hardware/node-1/
├── README.md                         # Project overview & quickstart (this file)
├── specs/
│   └── pinmap_and_bom.json           # Canonical single source of truth (PCB, coordinates, 60 GPIOs, power, 55-line BOM)
├── docs/
│   └── ARCHITECTURE_AND_SPEC.md      # Full electrical, mechanical, Variant B fallback, power/thermal & EMC spec
├── eda/                              # KiCad 8/9 hierarchical schematic (5 sub-sheets), starter 4L PCB, JLCPCB BOM/CPL, ERC check
├── cad/                              # Parametric DIN-rail enclosure generator, watertight STLs, 1:1 panel SVGs, manifold verifier
├── firmware/                         # Synced MicroPython HAL (`rwc_node1`), RS485/CAN-FD/4-20mA/failover/RWUP v1 bridge, build guide
├── ai-kb/                            # LLM-optimized Markdown Hardware Knowledge Base + packager (`pack_ai_kb.py`)
└── tests/                            # Automated cross-sync, protocol, safety-interlock & packaging test suite
```

---

## Automated Verification Commands

Every engineering artifact syncs programmatically from [`specs/pinmap_and_bom.json`](specs/pinmap_and_bom.json):

```bash
# 1. Regenerate & verify KiCad 8/9 schematics, starter PCB, BOM/CPL, and ERC rules
python3 -B hardware/node-1/eda/generate_node1_eda.py
python3 -B hardware/node-1/eda/erc_check.py

# 2. Regenerate & verify watertight enclosure STLs, panel cutout SVGs, and 0.1mm port alignment
python3 -B hardware/node-1/cad/compile_node1_enclosure.py
python3 -B hardware/node-1/cad/verify_cad.py

# 3. Sync firmware board_pins.py, run unit/protocol/safety tests, lint, and package AI-KB
python3 -B hardware/node-1/firmware/sync_board_pins.py
pytest hardware/node-1/tests/ -v
ruff check hardware/node-1/
python3 -B hardware/node-1/ai-kb/pack_ai_kb.py
```

---

## Pre-Fabrication Engineering Caveats

1. **Interactive 4-Layer Routing Mandatory:** `eda/rwc_node1.kicad_pcb` locks exact board geometry, mounting holes, connector coordinates (`±0.1 mm`), IC zones, and netclasses, but **does not auto-route 4-layer RF/EMC copper**. Complete `50 Ω` RF microstrips, `90 Ω` USB diff pairs, RMII skew matching (`≤ 5 mm`), and `PE` surge moat clearance interactively in KiCad before Gerber export.
2. **Preliminary `ESP32-S31` Silicon Pin Verification:** Verify all pins marked `PRELIMINARY_VERIFY_BEFORE_TAPE_OUT` in `specs/pinmap_and_bom.json` against Espressif's final Rev 1.0 production datasheet prior to tape-out (or build `Variant B` for immediate off-the-shelf bringup).
3. **Top/Bottom North-Edge DFM:** Because `J_SIM` and `J_TF` sit on `B.Cu` directly below `J_IO` and `J_BUS`, production PCBA must specify **SMT gull-wing** 2×4P 3.81 mm headers (zero protruding through-hole pins on `B.Cu`).
4. **Hardware Bench Sign-Off:** All firmware tests run under CPython mock HAL (`SIMULATED_UNIT_TESTED`). Physical electrical, thermal, RF, and IEC 61000-4 EMC metrics remain `DESIGN_SPEC_AWAITING_REV_A_SILICON` until Rev A boards return from assembly.
