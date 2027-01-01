# RWC Industrial Node-1 — AI-Ready Hardware Knowledge Base Index

> **Purpose**: Machine-scannable master routing table enabling LLM coding agents to generate
> zero-hallucination MicroPython firmware and `RWUP v1` edge integration code for
> **RWC Industrial Node-1** on the first attempt.
>
> **Empirical Verification Policy (RWC M0 Principle #2)**:
> This hardware revision is **Rev A (pre-silicon bringup)**. Never invent bench latency,
> throughput, power draw, or RF measurements. Every peripheral status in this KB is strictly
> classified as either `SIMULATED_UNIT_TESTED` (verified under CPython mock HAL CI) or
> `DESIGN_SPEC_AWAITING_REV_A_SILICON` (schematic/firmware target awaiting physical Rev A board).

---

## 1. Mandatory Pre-Generation Checklist for AI Agents

Before emitting any MicroPython or ESP-IDF code for `RWC Industrial Node-1`, ALWAYS:
1. **Read canonical pins from `board_pins.py` (never hardcode raw GPIO integers)** — generated from [`../specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json) via [`../firmware/sync_board_pins.py`](../firmware/sync_board_pins.py).
2. **Check [`03_HARD_LIMITS_AND_PITFALLS.md`](03_HARD_LIMITS_AND_PITFALLS.md)** for strapping/Flash/PSRAM reserved pins, 4G 2 A burst current rules, RS485 DE/RE timing, CAN-FD 120 Ω termination, 4-20 mA `< 3.5 mA` broken-wire handling, PhotoMOS `<= 100 mA` DO limits, Mini-PCIe no-hot-plug rule, and Watchdog timeout margin.
3. **Default to fail-closed safety**:
   - All PhotoMOS DO channels initialize `OFF` (`0`).
   - `RWUPBridge` initializes with `actuation_policy="read_only"`.
   - `emergency_stop` immediately cuts all DO outputs and latches E-STOP regardless of policy or telemetry age.
4. **Stay MicroPython-compatible** inside `rwc_node1/` (no `typing`, `dataclasses`, `enum`, `pathlib`, or CPython-only stdlib modules).

---

## 2. Master Routing Table (Task Intent -> Source of Truth)

| User / Agent Task Intent | Primary KB Doc | Firmware Module(s) | Hard Safety / Hardware Rule |
|---|---|---|---|
| Inspect board topology, connectors, buses, power tree, or API map | [`01_ARCHITECTURE_MAP.md`](01_ARCHITECTURE_MAP.md) | [`../firmware/rwc_node1/board_pins.py`](../firmware/rwc_node1/board_pins.py) | Never reassign Flash/PSRAM or strapping pins; align with [`../specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json). |
| Check what works today vs. what needs Rev A silicon bringup | [`02_CAPABILITY_AND_VERIFICATION_MATRIX.md`](02_CAPABILITY_AND_VERIFICATION_MATRIX.md) | [`../firmware/FIRMWARE_BUILD_GUIDE.md`](../firmware/FIRMWARE_BUILD_GUIDE.md) | Strictly distinguish `SIMULATED_UNIT_TESTED` vs. `DESIGN_SPEC_AWAITING_REV_A_SILICON`. |
| Avoid electrical/timing/bringup bugs before writing code | [`03_HARD_LIMITS_AND_PITFALLS.md`](03_HARD_LIMITS_AND_PITFALLS.md) | All `rwc_node1/` modules | Enforce DO `<= 100 mA @ 36 V`, AI `< 3.5 mA` fault, WDT kick `<= 50%` timeout, NO Mini-PCIe hot-plug. |
| Poll RS485 Modbus RTU sensors (2 channels) | [`04_MICROPYTHON_COOKBOOK.md`](04_MICROPYTHON_COOKBOOK.md) (Recipe 1) | [`../firmware/rwc_node1/rs485_modbus.py`](../firmware/rwc_node1/rs485_modbus.py) | Always release DE/RE LOW in `finally:`; wait TX shift-register drain + `t3.5` silent gap. |
| Control CAN 2.0B / CAN-FD motors & actuators | [`04_MICROPYTHON_COOKBOOK.md`](04_MICROPYTHON_COOKBOOK.md) (Recipe 2) | [`../firmware/rwc_node1/canfd_twai.py`](../firmware/rwc_node1/canfd_twai.py) | Enable 120 Ω termination only at physical bus ends; handle `CANBusOffError` via `recover_bus_off()`. |
| Read opto-isolated DI, 4-20 mA AI, or drive PhotoMOS DO | [`04_MICROPYTHON_COOKBOOK.md`](04_MICROPYTHON_COOKBOOK.md) (Recipe 3) | [`../firmware/rwc_node1/industrial_io.py`](../firmware/rwc_node1/industrial_io.py) | Treat `< 3.5 mA` as `OPEN_CIRCUIT` fault (never as `0%`); respect `EstopLatchedError` on DO. |
| Configure ETH -> Wi-Fi 6 -> ML307C LTE dual-SIM failover | [`04_MICROPYTHON_COOKBOOK.md`](04_MICROPYTHON_COOKBOOK.md) (Recipe 4) | [`../firmware/rwc_node1/net_failover.py`](../firmware/rwc_node1/net_failover.py) | Issue `AT+CFUN=0` before toggling `SIM_SEL` GPIO; respect 3.8 V / 2 A burst headroom. |
| Parse GNSS (`ATGM332D`) NMEA-0183 over Mini-PCIe UART | [`04_MICROPYTHON_COOKBOOK.md`](04_MICROPYTHON_COOKBOOK.md) (Recipe 5) | [`../firmware/rwc_node1/_hal.py`](../firmware/rwc_node1/_hal.py) | Always validate `*XX` XOR checksum before trusting latitude/longitude/UTC fix. |
| Publish `RWUP v1` telemetry, HMAC signing, E-STOP gate, offline ring buffer | [`04_MICROPYTHON_COOKBOOK.md`](04_MICROPYTHON_COOKBOOK.md) (Recipe 6) | [`../firmware/rwc_node1/rwup_bridge.py`](../firmware/rwc_node1/rwup_bridge.py), [`../firmware/rwc_node1/rtc_wdt.py`](../firmware/rwc_node1/rtc_wdt.py) | Match [`../../../schemas/rwc-edge-uns.v1.schema.json`](../../../schemas/rwc-edge-uns.v1.schema.json); keep `read_only` default. |
| Compile custom MicroPython / ESP-IDF image | [`../firmware/FIRMWARE_BUILD_GUIDE.md`](../firmware/FIRMWARE_BUILD_GUIDE.md) | [`../firmware/esp_idf_sdkconfig.defaults`](../firmware/esp_idf_sdkconfig.defaults) | Install hardware WDT-disable jumper before USB-C flashing. |
| Sync hardware pins or package AI-KB bundle | [`pack_ai_kb.py`](pack_ai_kb.py) | [`../firmware/sync_board_pins.py`](../firmware/sync_board_pins.py) | Run `sync_board_pins.py --check` and `pytest hardware/node-1/tests/ -v`. |

---

## 3. Repository File Map (`hardware/node-1/`)

- **Canonical Hardware Contract**: [`../specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json)
- **Firmware Package**: [`../firmware/rwc_node1/__init__.py`](../firmware/rwc_node1/__init__.py)
- **Pin Sync Tool**: [`../firmware/sync_board_pins.py`](../firmware/sync_board_pins.py)
- **Build Guide & SDKConfig**: [`../firmware/FIRMWARE_BUILD_GUIDE.md`](../firmware/FIRMWARE_BUILD_GUIDE.md), [`../firmware/esp_idf_sdkconfig.defaults`](../firmware/esp_idf_sdkconfig.defaults)
- **AI-KB Packager**: [`pack_ai_kb.py`](pack_ai_kb.py) (builds reproducible `rwc_node1_ai_kb.zip` with SHA-256 `MANIFEST.json`)
- **Automated Test Suite**: [`../tests/test_node1_suite.py`](../tests/test_node1_suite.py)
