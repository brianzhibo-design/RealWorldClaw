# RWC Industrial Node-1 — MicroPython & ESP-IDF Firmware Build Guide

> **Verification Status Notice (`DESIGN_SPEC_AWAITING_REV_A_SILICON`)**:
> All pure-Python drivers in `rwc_node1/` and protocol logic (Modbus RTU, CAN-FD framing, ADS1115 4-20 mA scaling & fault detection, PhotoMOS DO E-STOP interlock, ETH/Wi-Fi/LTE failover FSM, CR1220 RTC BCD codec, hardware watchdog feeder, and `RWUP v1` HMAC/ring-buffer bridge) are **`SIMULATED_UNIT_TESTED`** under CPython CI mocks.
> **Zero Rev A ESP32-S31 physical silicon bringup has been executed yet.** Every custom ESP-IDF C-module binding below explicitly distinguishes what works out-of-the-box vs. what requires Rev A board bringup.

---

## 1. Architecture Split: Pure MicroPython vs. Custom ESP-IDF C Modules

| Layer | Component | Current Status | Notes |
|---|---|---|---|
| **Pin Single-Source-of-Truth** | `sync_board_pins.py` -> `rwc_node1/board_pins.py` | `SIMULATED_UNIT_TESTED` | Generated deterministically from `../specs/pinmap_and_bom.json`. Re-run after any Rev A schematic ECO. |
| **Pure MicroPython Drivers** | `rs485_modbus.py`, `industrial_io.py`, `rtc_wdt.py`, `rwup_bridge.py`, `net_failover.py` (FSM + AT parser) | `SIMULATED_UNIT_TESTED` | Uses standard `machine.Pin`, `machine.UART`, `machine.I2C`, `hashlib`, `struct`, `json`, `time`. Runs identically on MicroPython and CPython mock HAL. |
| **Native RMII Ethernet (CH182H)** | ESP-IDF `esp_eth` + WCH CH182H PHY driver (`LAN87xx`/`IP101`-class IEEE 802.3 Clause 22 MII registers) | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | Requires MicroPython `network.LAN` board binding compiled against ESP-IDF with `CONFIG_ETH_USE_ESP32_EMAC=y` and Rev A 50 MHz REF_CLK polarity check. |
| **Native CAN-FD TWAI** | ESP-IDF TWAI FD driver wrapped as custom MicroPython C module `rwc_twai` | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | Upstream MicroPython `esp32` port lacks unified CAN-FD (64-byte BRS) bindings; wrap ESP-IDF `driver/twai.h` as a `USER_C_MODULES` extension feeding `canfd_twai.py`. |
| **USB 2.0 Host Hub (CH334R) + ML307C PPP** | ESP-IDF `usb_host` (with hub support `CONFIG_USB_HOST_HUBS_SUPPORTED=y`) + `cdc_acm_host` + LwIP `PPPoS` | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | Upstream MicroPython exposes UART PPP (`network.PPP`) out-of-the-box; routing ML307C AT/PPP over the CH334R USB Host hub requires an ESP-IDF USB CDC-ACM host bridge (or falling back to dedicated UART AT/PPP). |
| **Wi-Fi 6 (2.4 GHz 802.11ax)** | ESP-IDF `esp_wifi` HE mode -> MicroPython `network.WLAN` | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | Standard MicroPython `network.WLAN(network.STA_IF)` API once ESP32-S31 IDF target reaches GA. |
| **MicroSD / TF Card** | MicroPython `machine.SDCard` (SDMMC 1-bit/4-bit) | `DESIGN_SPEC_AWAITING_REV_A_SILICON` | Supported by upstream MicroPython ESP32 port; verify SDMMC pull-ups and pin matrix on Rev A silicon. |

---

## 2. Regenerating `board_pins.py` (Zero-Drift Rule)

Never manually edit `rwc_node1/board_pins.py`. Always regenerate from `hardware/node-1/specs/pinmap_and_bom.json`:

```bash
# Regenerate board_pins.py from hardware spec
python3 hardware/node-1/firmware/sync_board_pins.py

# CI drift check (returns exit code 0 iff board_pins.py matches pinmap_and_bom.json)
python3 hardware/node-1/firmware/sync_board_pins.py --check
```

---

## 3. Building Custom MicroPython Firmware for ESP32-S31 (Rev A Bringup)

### 3.1 Prerequisites
1. **ESP-IDF**: Install the official Espressif ESP-IDF release that includes production `esp32s31` target support (check `idf.py --list-targets`).
2. **MicroPython**: Clone upstream `micropython/micropython` and initialize submodules (`mpy-cross`, `ports/esp32`).
3. **Custom Board Definition**: Create a board directory `ports/esp32/boards/RWC_NODE1_S31/` containing:
   - `mpconfigboard.h`: Enable `MICROPY_HW_BOARD_NAME "RWC Industrial Node-1"`, `MICROPY_PY_NETWORK_LAN (1)`, `MICROPY_PY_NETWORK_PPP_LWIP (1)`, and `MICROPY_HW_ENABLE_SDCARD (1)`.
   - `mpconfigboard.cmake`: Reference `hardware/node-1/firmware/esp_idf_sdkconfig.defaults` and register `USER_C_MODULES` (`rwc_twai`, `rwc_usb_cdc_ppp`).
   - `manifest.py`: Freeze `hardware/node-1/firmware/rwc_node1/` into bytecode (`package("rwc_node1", base_path="...")`) so boot takes <100 ms and leaves maximum SRAM/PSRAM free.

### 3.2 Recommended Custom C Modules (`USER_C_MODULES`)

1. **`rwc_twai` (CAN-FD TWAI Driver)**:
   - Wraps ESP-IDF `twai_driver_install_v2` / `twai_transmit` / `twai_receive` / `twai_initiate_recovery`.
   - Exposes `start()`, `stop()`, `send(frame)`, `recv()`, `initiate_recovery()`, `state`, `tec`, `rec` — matching the exact backend interface expected by `rwc_node1.canfd_twai.CANFDTransceiver(backend=...)`.
2. **`rwc_eth_ch182h` (WCH CH182H RMII PHY Binding)**:
   - Standard IEEE 802.3 Clause 22 MDIO registers (BMCR `0x00`, BMSR `0x01`, PHYIDR1/2 `0x02/0x03`).
   - Configure PHY reset GPIO and MDC/MDIO pins directly from `board_pins.py`.
   - During Rev A bringup, probe the 50 MHz RMII `REF_CLK` signal with a >=200 MHz oscilloscope to verify clean rise time and phase alignment before enabling `CONFIG_ETH_RMII_CLK_INPUT` vs. MCU-sourced clock.
3. **`rwc_usb_cdc_ppp` (CH334R USB Host Hub -> ML307C CDC-ACM + PPPoS)**:
   - Initializes ESP-IDF `usb_host_install()` with `CONFIG_USB_HOST_HUBS_SUPPORTED=y` so downstream devices behind WCH `CH334R` enumerate cleanly.
   - Binds ML307C USB AT & modem interfaces (`cdc_acm_host`) and bridges the modem data pipe to `esp_netif_new(&ppp_cfg)` (`PPPoS`).
   - Exposes a stream-compatible AT channel so `rwc_node1.net_failover.ML307CModem` runs unmodified.

### 3.3 Build & Flash Commands (Template)

```bash
# 1. Source ESP-IDF environment
source "$IDF_PATH/export.sh"

# 2. Build MicroPython cross-compiler
make -C micropython/mpy-cross

# 3. Compile firmware image with Node-1 sdkconfig.defaults and frozen rwc_node1 package
make -C micropython/ports/esp32 \
  BOARD=RWC_NODE1_S31 \
  SDKCONFIG_DEFAULTS="$(pwd)/hardware/node-1/firmware/esp_idf_sdkconfig.defaults" \
  USER_C_MODULES="$(pwd)/path/to/rwc_node1_c_modules/micropython.cmake"

# 4. IMPORTANT BEFORE FLASHING OVER USB-C (CH343P):
#    Install the hardware Watchdog-Disable jumper (or call wdt.enter_flash_mode())
#    so the external hardware watchdog cannot reset ESP32-S31 mid-erase/flash!
esptool.py --chip esp32s31 --port /dev/ttyACM0 --baud 460800 \
  write_flash -z 0x0 micropython/ports/esp32/build-RWC_NODE1_S31/firmware.bin
```

---

## 4. Variant B (Immediate-Stock Fallback) Build Path

If prototyping immediately before ESP32-S31 production silicon availability using **Variant B (`ESP32-S3-WROOM-1-N16R8` + `W5500` SPI Ethernet + `MCP2518FD` SPI CAN-FD)**:
1. Upstream MicroPython `ESP32_GENERIC_S3` (`SPIRAM_OCT`, 16 MB Flash / 8 MB Octal PSRAM) builds **out-of-the-box** today on ESP-IDF v5.2+.
2. Ethernet uses MicroPython's built-in `network.LAN(..., phy_type=network.PHY_W5500, spi=...)` over SPI instead of RMII EMAC (`CONFIG_ETH_USE_ESP32_EMAC=n`, `CONFIG_ETH_SPI_ETHERNET_W5500=y`).
3. CAN-FD uses an SPI driver for `MCP2518FD` plugged into `CANFDTransceiver(backend=...)`.
4. All higher-level `rwc_node1` modules (`rs485_modbus`, `industrial_io`, `net_failover`, `rtc_wdt`, `rwup_bridge`) remain **100% unchanged**.

---

## 5. Offline CI Verification (CPython Mock HAL)

Before touching hardware, verify every firmware module and hardware-spec sync locally:

```bash
pytest hardware/node-1/tests/ -v
ruff check hardware/node-1/
```
