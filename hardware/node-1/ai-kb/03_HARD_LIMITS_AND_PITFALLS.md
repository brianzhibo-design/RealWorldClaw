# RWC Industrial Node-1 — Hard Limits, Redlines & Pitfalls for AI Code Generators

> **STOP & READ BEFORE GENERATING CODE**: Every item below is a non-negotiable electrical,
> mechanical, or firmware safety redline derived directly from [`../specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json).
> Violating these constraints causes bricked bootloops, brownout resets, destroyed PhotoMOS SSRs,
> wedged industrial field buses, or silent broken-sensor hazards.

---

## 1. ESP32-S31 Strapping, Unbonded, Debug & Flash/PSRAM Reserved Pins

**NEVER assign user GPIOs, PWM, ADC, or bit-banged buses to any of the following:**

| Category | Protected Pins | Why It Breaks Hardware / Boot |
|---|---|---|
| **Unbonded GPIOs** | `GPIO29`, `GPIO41` | Physically unbonded on `ESP32-S31` QFN-80 package (`board_pins.UNBONDED_GPIOS`). |
| **Strapping Pins** | `GPIO36` (`STRAP_VDD_SPI`), `GPIO37` (`STRAP_JTAG_SEL`), `GPIO60` (`STRAP_BOOT0`), `GPIO61` (`STRAP_BOOT1_FLASH`) | Pulling `GPIO36` LOW at reset misconfigures `VDD_SPI` flash voltage (1.8 V vs 3.3 V) and bricks flash boot! `GPIO61` is owned by `CH343P` DTR/RTS auto-download (`board_pins.STRAPPING_GPIOS`). |
| **USB Serial/JTAG Reserved** | `GPIO33` (`USB_JTAG_DM`), `GPIO34` (`USB_JTAG_DP`) | Reserved for native Espressif USB Serial/JTAG debug test pads (`board_pins.DEBUG_RESERVED_GPIOS`). |
| **Dedicated Flash / PSRAM Bus** | `SPI0_1_FLASH_PSRAM_BUS` (`SPICS0/CLK/D/Q/WP/HD` + DDR PSRAM) | Dedicated in-package / external 16 MB SPI Flash (`GD25Q128E`) & 16 MB DDR PSRAM bus. Never toggle directly. |
| **UART0 Console** | `GPIO58` (`UART0_TXD`), `GPIO59` (`UART0_RXD`) | Owned by `CH343P` USB-C REPL/ROM bootloader console. |

**Rule for AI agents**: Always check `not board_pins.is_protected_gpio(pin)` and always import named constants from `rwc_node1.board_pins`. Note that `DATASHEET_PIN_CONFIDENCE = "PRELIMINARY_VERIFY_BEFORE_TAPE_OUT"` — exact ESP32-S31 QFN-80 ball numbering must be re-verified against Espressif's final Rev 1.0 production datasheet prior to copper tape-out.

---

## 2. 4G LTE Cat.1 (`ML307C-DL`) 2.0 A Peak TX Burst & Brownout Handling

- **Electrical Reality**: `ML307C-DL` (`U8`) draws up to **2.0 A transient bursts** (`< 1 ms`) during cellular attach and poor-signal GSM/LTE uplink transmissions on `VBAT_3V8` (`3.8 V / 3.0 A` from `U10` `SCT2632ASTER`, backed by **`670 uF`** bulk capacitance: `470 uF` low-ESR Al-polymer `C_BULK1` + `2x 100 uF` 1210 MLCC `C_BULK2/3`).
- **Worst-Case 9 V Input Draw**: Under simultaneous 4G 2 A burst + Mini-PCIe 0.8 A + USB-A 0.5 A + Wi-Fi 6 TX, input current reaches **~2.28 A @ 9 V** (vs. **~0.85 A @ 24 V** nominal) right under the `2.5 A` hold rating of PTC fuse `F1`.
- **Firmware Redlines**:
  1. **Stagger high-current startup**: Do NOT simultaneously energize `USB_HOST_EN` (`GPIO8`), boot `ML307C` (`LTE_PWRKEY` `GPIO4`), and power an active Mini-PCIe cellular/RF card in the same millisecond. Stage startup with >= 500 ms spacing.
  2. **Monitor `VBAT_3V8` & `VIN`**: `ADS1115` `AIN2` reads `VIN_SENSE` (1/16 divider) and `AIN3` reads `VBAT_3V8` (1/2 divider). Log a brownout warning if `VBAT_3V8` sags toward `3.4 V`.
  3. **Clean Dual-SIM Switching**: ALWAYS send `AT+CFUN=0` before toggling `SIM_SEL` (`GPIO7`: **`LOW = Physical Nano-SIM [default]`**, **`HIGH = Onboard MFF2 eSIM`**), wait >= 50 ms, then issue `AT+CFUN=1`. Never hot-switch SIM data lines while the baseband radio is active!

---

## 3. RS485 Half-Duplex Timing (`SIT3088EESA`, Channels 1 & 2)

- **Pin Safety**: Both `RS485_1_DE` (`GPIO40`) and `RS485_2_DE` (`GPIO44`) have external 10 kΩ pull-downs so the transceivers wake safely in RX mode.
- **Pitfall #1 — Clipped Stop Bit**: Dropping `DE/RE` LOW immediately after `uart.write()` truncates the last 1–2 bytes still shifting out of the UART FIFO! Always wait `len(frame) * 11 / baudrate + post_tx_guard` before releasing `DE`.
- **Pitfall #2 — Wedged Bus on Exception**: If an exception occurs mid-transmit and `DE/RE` stays HIGH, that Node-1 channel permanently jams every Modbus slave on the RS485 twisted pair. Always wrap TX in `try ... finally: set_de(False)` (enforced by `RS485ModbusMaster._transmit_frame()`).
- **Pitfall #3 — Missing `t3.5` Silent Interval**: Respect >= 1.75 ms (rounded to 2 ms at > 19200 bps, or `38.5 / baudrate` s at <= 19200 bps) between frames.

---

## 4. CAN-FD 120 Ω Termination & Bus-Off Recovery (`SIT1044T/3`)

- **Termination Redline**: Switchable `120 Ω` termination (`R_TERM3`) must be enabled **ONLY** if Node-1 is positioned at one of the two physical ends of the CAN-FD bus (total bus impedance `~60 Ω` with two 120 Ω ends). Leaving 120 Ω ON at a mid-bus stub causes reflections at 2 Mbps+ BRS data phases and breaks arbitration.
- **Transceiver Standby (`GPIO30` `CAN_STB`)**: `CAN_STB` is `LOW = Normal active`, `HIGH = Standby`. Drive `CAN_STB` LOW before calling `start()`, and drive HIGH only when intentionally putting the bus transceiver to sleep.
- **Bus-Off Recovery**: Never silently spin-loop `send()` when a shorted CAN cable drives TEC > 255 (`STATE_BUS_OFF`). Catch `CANBusOffError` and invoke `can.recover_bus_off()` with cooldown rate-limiting.

---

## 5. 4-20 mA Analog Input Fault Detection (`ADS1115` + `120 Ω 0.1%` Shunt)

- **Exact Scaling Math** (`PGA = ±4.096 V`, `LSB = 125 uV`, `R_SHUNT = 120.0 Ω ±0.1%`):
  - `4.000 mA` -> `0.4800 V` (`3840 counts`) -> `0.0%`
  - `12.000 mA` -> `1.4400 V` (`11520 counts`) -> `50.0%`
  - `20.000 mA` -> `2.4000 V` (`19200 counts`) -> `100.0%`
  - `3.500 mA` -> `0.4200 V` (`3360 counts`) -> **`OPEN_CIRCUIT` FAULT**
  - `20.500 mA` -> `2.4600 V` (`19680 counts`) -> **`SATURATION_ALARM` FAULT**
- **CRITICAL PITFALL**: **NEVER clamp `< 3.5 mA` silently to `0.0%` and keep running an actuator control loop!** A severed transmitter wire reads `0.0 mA`; treating it as "0 bar pressure" or "0 °C temperature" causes runaway heaters or over-pressurized valves. Always check `reading.fault` (`OPEN_CIRCUIT` / `SATURATION_ALARM` / `ADC_FAULT`) and transition fail-closed!

---

## 6. PhotoMOS Solid-State Digital Output Limits (`TLP172A`, DO1/DO2)

- **Absolute Operating Envelope**: `<= 100 mA` continuous at `<= 36 V DC` (hardware uses `TLP172A` rated 60 V / 400 mA derated conservatively to `100 mA @ 36 V` continuous industrial margin). **NEVER drive high-current solenoids, motors, or AC mains directly from DO1/DO2** — drive an external 24 V DIN-rail interposing relay coil (`~15–30 mA`) instead!
- **Inductive Kickback Warning**: Even though `D7–D10` (`B5819W` 40 V Schottky) provide onboard protection, ALWAYS fit a local flyback diode (DC coil) or RC snubber directly across external inductive relay/solenoid terminals to prevent voltage spikes exceeding 60 V.
- **Safe-Off Boot & E-STOP Latch**: Both `DO1_OUT` (`GPIO2`) and `DO2_OUT` (`GPIO3`) have external 10 kΩ pull-downs so outputs stay OFF during MCU reset. Firmware MUST instantiate `PhotoMOSDigitalOutputBank` (never raw `Pin.on()`), so any E-STOP (`RWUP` remote command or hardware DI) instantaneously kills all DO outputs and blocks re-energization until `reset_estop(confirm=True)`.

---

## 7. Mini-PCIe Modular Organ Slot (`J_MPCIE`) — STRICTLY NO HOT-PLUGGING

- **Hardware Rule (`hot_plug_supported: false`)**: The 52-pin `PCIE-52P80H` (`H = 8.0 mm`) slot carries unswitched/jumpered `VBAT_3V8` and `VDD_3V3` plus direct 3.3 V UART4 (`GPIO47/48`), I2C0 (`GPIO31/32`), and USB Port 3.
- **NEVER insert or remove a Mini-PCIe organ card while `DC 9–36 V` or `USB-C` power is connected!** Always disconnect power first, secure both `M2` standoffs at `(41.45, 18.9)` and `(41.45, 43.1)`, and verify no I2C address collision with `0x32` (`RX8025T`) or `0x48` (`ADS1115`).

---

## 8. External Hardware Watchdog (`TPL5010DDCR`) Timeout Margin & Flashing

- **Hardware Configuration**: `U23` `TPL5010DDCR` (`R_DELAY = 33 kΩ -> ~30 s` hardware timeout) receives heartbeat kick pulses on `WDT_DONE` (`GPIO54`).
- **50% Safety Margin Rule**: Kick `wdt.kick()` at least once every **`<= 15 s`** (`50%` of the 30 s hardware timeout — `board_pins.WDT_SAFE_KICK_MAX_MS`). Never block the main loop on unbounded TCP/HTTP/DNS socket timeouts (`settimeout(3.0)` max per network call!).
- **Flashing & OTA Pitfall**: Before flashing over USB-C (`CH343P`), **install hardware jumper `JP_WDT_DIS`** (or enter explicit software flash-mode hold during OTA when `JP_WDT_DIS` is fitted) — otherwise `TPL5010DDCR` will assert `CHIP_PU` reset mid-flash! Never ship production units with `JP_WDT_DIS` left installed (`rtc_wdt.status()` surfaces `BYPASSED_FLASH_MODE`).
