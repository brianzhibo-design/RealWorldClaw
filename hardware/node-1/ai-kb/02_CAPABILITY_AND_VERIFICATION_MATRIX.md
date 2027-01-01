# RWC Industrial Node-1 — Capability & Empirical Verification Matrix

> **RWC M0 Principle #2 — Strict Empirical Honesty Notice**:
> This document contains **ZERO fabricated real-silicon bench measurements**.
> Every peripheral, bus, network link, and protocol capability below carries one of two
> strictly enforced verification statuses:
> - `SIMULATED_UNIT_TESTED`: Driver framing, state machine, electrical math, fault detection,
>   and safety interlocks verified deterministically under CPython mock HAL via
>   `pytest hardware/node-1/tests/ -v`.
> - `DESIGN_SPEC_AWAITING_REV_A_SILICON`: Physical PCB trace integrity, silicon peripheral
>   register bringup, RF impedance, thermal load, or EMC immunity awaiting fabricated Rev A
>   hardware and real oscilloscope/bench instrumentation.
>
> All Rev A bench measurement cells are intentionally left **`TBD (Rev A Bench)`** until
> signed off on physical hardware.

---

## 1. Core Compute, Memory & System Services

| Subsystem | Hardware Target (Rev A) | Firmware Module / API | Target Design Spec | Verification Status | Rev A Bench Measured | Pass / Fail | Sign-Off (Engineer / Date) |
|---|---|---|---|---|---|---|---|
| Main MCU | Espressif `ESP32-S31` (`ESP32-S31NRV16` SiP, Dual-core 320 MHz RISC-V + 40 MHz LP) | `board_pins.py`, `esp_idf_sdkconfig.defaults` | 320 MHz, 512 KB SRAM, 60 mapped GPIOs | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| External SPI Flash | 16 MB QIO SPI Flash (`GD25Q128ESIGR`, alt `PY25Q128HA`) | `CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y` | 16 MB @ 80 MHz QIO | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| External PSRAM | 16 MB DDR PSRAM (in-package on `ESP32-S31NRV16` or `APS12808L`) | `CONFIG_SPIRAM=y` | 16 MB external RAM | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| USB-C Console & Auto-Download | `CH343P` USB-UART + DTR/RTS circuit (`GPIO58/59`, `GPIO61`) | UART0 115200 bps | Auto-reset & esptool flash | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| Spec-to-Firmware Pin Sync | `specs/pinmap_and_bom.json` -> `board_pins.py` | `sync_board_pins.py --check` | Zero GPIO conflicts, 60/60 GPIOs, SHA-256 sync | `SIMULATED_UNIT_TESTED` | N/A (CI Check) | PASS (CI) | Automated CI |
| CR1220 Battery-Backed RTC | `RX8025T-UC` (`0x32`, alt `PCF8563T` `0x51`) + CR1220 (`BT1`) | `rtc_wdt.BatteryBackedRTC` | BCD calendar, VLF/VL low-battery flag | `SIMULATED_UNIT_TESTED` | TBD (Rev A Bench) | TBD | TBD |
| RTC Physical Drift & Coin-Cell Retention | `RX8025T-UC` DTCXO + CR1220 coin cell | `BatteryBackedRTC.read_epoch()` | Hold time across power loss | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| Hardware Watchdog Feeder | `TPL5010DDCR` (`~30 s`, `GPIO54` `WDT_DONE`, `JP_WDT_DIS`) | `rtc_wdt.HardwareWatchdog` | Deterministic kick pulse, <=15 s margin check, flash-mode hold | `SIMULATED_UNIT_TESTED` | TBD (Rev A Bench) | TBD | TBD |
| Hardware Watchdog Reset Trigger | `TPL5010DDCR` -> `CHIP_PU` reset line | `JP_WDT_DIS` open / stop kicking | Physical MCU hard reset on hang | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| MicroSD / TF Card Slot | Bottom-mount `TF-01A` (`J_TF`, SDMMC `GPIO20–26`) | `machine.SDCard` | Up to 64 GB FAT32/LittleFS logging | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| Local UI (`Reload` Button + 4x LEDs) | `SW_RELOAD` (`GPIO55`) + `PWR`, `LED1` (`56`), `LED2` (`57`), `LED3` (`35`) | `board_pins` GPIOs | Status/fault visual indication | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |

---

## 2. Industrial Field Buses

| Subsystem | Hardware Target (Rev A) | Firmware Module / API | Target Design Spec | Verification Status | Rev A Bench Measured | Pass / Fail | Sign-Off (Engineer / Date) |
|---|---|---|---|---|---|---|---|
| RS485 Ch1 & Ch2 Modbus RTU Protocol | 2x `SIT3088EESA` + `SM712-02HTG` TVS + 120 Ω term (`GPIO38–40`, `42–44`) | `rs485_modbus.RS485ModbusMaster`, `DualRS485Bus` | CRC-16, FC01/02/03/04/05/06/16, DE/RE turnaround guard, `t3.5` gap, retries | `SIMULATED_UNIT_TESTED` | TBD (Rev A Bench) | TBD | TBD |
| RS485 Physical Bus Signal Integrity | `J_BUS` 3.81 mm spring terminal, 120 Ω diff pair | `RS485ModbusMaster` on UART1/2 | Clean differential eye & ESD/surge survivability | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| RS232 Port | `SP3232EEN` (`GPIO45/46`) + ESD | `machine.UART` via `board_pins` | Full-duplex EIA-232 RX/TX | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| CAN 2.0B / CAN-FD Frame & Actuator Codec | Native ESP32-S31 TWAI + `SIT1044T/3` + `PESD2CAN` (`GPIO27/28/30`) | `canfd_twai.CANFrame`, `CANFDTransceiver`, `encode_motor_cmd` | 11/29-bit ID, 0..64 B ISO DLC, BRS, motor cmd/fb, E-STOP broadcast, bus-off FSM | `SIMULATED_UNIT_TESTED` | TBD (Rev A Bench) | TBD | TBD |
| CAN-FD Physical Bit Timing (500k / 2M BRS) | TWAI C module `rwc_twai` + 120 Ω switchable termination | `CANFDTransceiver(backend=rwc_twai)` | Zero bit errors at 500 kbps nominal / 2 Mbps data | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |

---

## 3. Industrial Field I/O (DI / 4-20 mA AI / PhotoMOS DO)

| Subsystem | Hardware Target (Rev A) | Firmware Module / API | Target Design Spec | Verification Status | Rev A Bench Measured | Pass / Fail | Sign-Off (Engineer / Date) |
|---|---|---|---|---|---|---|---|
| 2x Opto-Isolated DI | `EL357N` optocouplers (`GPIO0/1`, active-low) | `industrial_io.OptoDigitalInput` | Active-low configurable, software debounce, edge counts | `SIMULATED_UNIT_TESTED` | TBD (Rev A Bench) | TBD | TBD |
| 2x 4-20 mA Analog Input Scaling & Faults | `ADS1115IDGSR` (`0x48`) + 120 Ω 0.1% shunt (`R_SHUNT1/2`) + RC + TVS | `industrial_io.ADS1115CurrentLoopAI` | PGA ±4.096 V, `< 3.5 mA` `OPEN_CIRCUIT`, `> 20.5 mA` `SATURATION_ALARM` | `SIMULATED_UNIT_TESTED` | TBD (Rev A Bench) | TBD | TBD |
| 4-20 mA End-to-End Accuracy & Thermal Drift | Precision 120 Ω 0.1% shunt + `ADS1115IDGSR` ref | Calibrated current loop source (4.000 / 12.000 / 20.000 mA) | Full-scale accuracy within design budget | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| 2x PhotoMOS DO & E-STOP Safety Latch | `TLP172A` SSR (`GPIO2/3`, alt `AQY212EH`) + `B5819W` flyback clamp | `industrial_io.PhotoMOSDigitalOutputBank` | Safe-OFF boot default, immediate E-STOP cutoff, fail-closed reset (`confirm=True`) | `SIMULATED_UNIT_TESTED` | TBD (Rev A Bench) | TBD | TBD |
| PhotoMOS DO Load Switching & Thermal Limit | `<= 100 mA @ 36 V DC` continuous | Oscilloscope inductive load turn-off test | No voltage overshoot exceeding PhotoMOS rating | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |

---

## 4. Networking, USB Hub & Mini-PCIe Modular Organ Expansion

| Subsystem | Hardware Target (Rev A) | Firmware Module / API | Target Design Spec | Verification Status | Rev A Bench Measured | Pass / Fail | Sign-Off (Engineer / Date) |
|---|---|---|---|---|---|---|---|
| Priority Link Failover FSM (`ETH -> WIFI -> LTE`) | Multi-WAN routing policy | `net_failover.NetFailoverManager` | Hysteresis fail/recover thresholds, exponential backoff, automatic failback | `SIMULATED_UNIT_TESTED` | TBD (Rev A Bench) | TBD | TBD |
| ML307C AT Parser & Dual-SIM Switch Logic | `ML307C-DL` LTE Cat.1 + `FSA2567` switch (`GPIO7` LOW=Nano, HIGH=eSIM) | `net_failover.ML307CModem` | `CPIN?`, `CSQ` -> dBm, `CEREG?`/`CREG?`, `CFUN=0 -> SIM_SEL -> CFUN=1`, `ATD*99#` | `SIMULATED_UNIT_TESTED` | TBD (Rev A Bench) | TBD | TBD |
| 10/100M RMII Ethernet Physical Link | WCH `CH182H` QFN-32 + 25 MHz XTAL + `HR911105A` RJ45 (`GPIO9–19`) | ESP-IDF `esp_eth` + MicroPython `network.LAN` | 100BASE-TX auto-negotiation, 50 MHz RMII eye | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| Wi-Fi 6 (2.4 GHz) RF Link | ESP32-S31 Wi-Fi 6 + 50 Ω microstrip + `J_SMA4` bulkhead | `network.WLAN(STA_IF)` | Stable STA association & TLS throughput | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| USB 2.0 Hub & USB-A Host Power Switch | WCH `CH334R` 4-port MTT + `SY6280AAC` (`GPIO8`) + `J_USBA` | ESP-IDF `usb_host` (`CONFIG_USB_HOST_HUBS_SUPPORTED=y`) | 90 Ω diff enumeration + 500 mA USB-A overcurrent foldback | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| LTE 2 A TX Burst Rail Stability | `VBAT_3V8` (`3.8 V / 3.0 A` `SCT2632ASTER` + `670 uF` = `470 uF + 2x100 uF`) | Oscilloscope rail droop capture during LTE attach/TX | 3.8 V rail stays above ML307C brownout floor during 2 A bursts | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| 52-Pin Mini-PCIe Modular Organ Slot | `PCIE-52P80H` (`H=8.0 mm`, `GPIO47/48/50–52`, `I2C0`, USB Port 3) | Card-specific driver (e.g., GNSS `ATGM332D` NMEA parser) | Mechanical fit + electrical enumeration (power-off swap only) | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |

---

## 5. RealWorldClaw `RWUP v1` Edge Protocol & Security

| Subsystem | Standard / Schema Reference | Firmware Module / API | Target Design Spec | Verification Status | Rev A Bench Measured | Pass / Fail | Sign-Off (Engineer / Date) |
|---|---|---|---|---|---|---|---|
| `RWUP v1` EdgeSnapshot (`rwc.uns.v1`) | `schemas/rwc-edge-uns.v1.schema.json` | `rwup_bridge.RWUPBridge.build_edge_snapshot` | 5-level UNS topics (`telemetry`, `status`, `estop`), UTC ISO-8601, TTL metadata | `SIMULATED_UNIT_TESTED` | N/A (Protocol CI) | PASS (CI) | Automated CI |
| `RWUP v1` Command Gate & `read_only` Default | `ActuationEnvelope` (`rwup.actuation_envelope.v1`) | `RWUPBridge.evaluate_command` | Blocks actuation in `read_only`, on E-STOP, on stale telemetry, or missing 64-hex human approval token | `SIMULATED_UNIT_TESTED` | N/A (Protocol CI) | PASS (CI) | Automated CI |
| `RWUP v1` E-STOP Receipt & Immediate DO Cutoff | `EstopReceipt` schema | `RWUPBridge.trigger_estop` | Instant DO shutdown + CAN E-STOP broadcast + schema-valid receipt | `SIMULATED_UNIT_TESTED` | TBD (Rev A Latency) | TBD | TBD |
| `RWUP v1` HMAC-SHA256 Request Signing | Wire-compatible with `software/edge-daemon/rwc_edge.py` | `sign_rwup_request`, `verify_rwup_request` | `X-RWC-Timestamp` + `X-RWC-Signature: sha256=<64-hex>`, constant-time compare, 300 s replay window | `SIMULATED_UNIT_TESTED` | N/A (Cross-Verified CI) | PASS (CI) | Automated CI |
| Offline Resilience Ring Buffer | Bounded RAM FIFO queue | `TelemetryRingBuffer` | Bounded capacity, oldest-drop counter, lossless FIFO drain on link recovery | `SIMULATED_UNIT_TESTED` | N/A (CI Check) | PASS (CI) | Automated CI |

---

## 6. Power & EMC Compliance Sign-Off Plan (Rev A -> Rev B)

| Test Item | Target Spec | Verification Status | Rev A Bench Measured | Pass / Fail | Sign-Off (Engineer / Date) |
|---|---|---|---|---|---|
| DC 9–36 V Wide Input & Reverse-Polarity Protection | Survive -36 V reversed input via P-MOSFET; regulate 3.8 V, 5.0 V, 3.3 V cleanly across 9–36 V | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| Steady-State & Peak Thermal Soak (Enclosure Closed) | Ambient +55 °C soak under ETH + Wi-Fi + LTE + RS485 + DO load | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev A Bench) | TBD | TBD |
| IEC 61000-4-2 ESD / 4-4 EFT / 4-5 Surge (Level 3 Target) | External DC, RS485, CAN-FD, RJ45, and I/O ports w/ PE earth moat | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | TBD (Rev B Lab) | TBD | TBD |
