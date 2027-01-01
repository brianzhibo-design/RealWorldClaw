# RWC Industrial Node-1 — Hardware-to-API Architecture Map

> **Single Source of Truth**: Every GPIO number, I2C address, power rail, and mechanical
> coordinate below is synced directly from [`../specs/pinmap_and_bom.json`](../specs/pinmap_and_bom.json)
> and auto-exported to [`../firmware/rwc_node1/board_pins.py`](../firmware/rwc_node1/board_pins.py).
>
> **PCB Envelope**: `100.0 x 76.0 x 1.6 mm`, 4-layer ENIG (`JLC04161H-7628`: `F.Cu` / `In1.Cu` GND / `In2.Cu` PWR / `B.Cu`).
> **Mounting Holes**: 4x M3 (`3.2 mm` drill, `6.5 mm` keepout, `PE_CHASSIS`) at `(4.5, 4.5)`, `(95.5, 4.5)`, `(4.5, 71.5)`, `(95.5, 71.5)`.

---

## 1. End-to-End Hardware-to-Firmware Topology

```mermaid
flowchart LR
    subgraph PWR["Power & EMC (DC 9-36V -> J_PWR @ 17.5, 76.0)"]
        VIN["DC 9-36V + MOV + PTC + SMBJ36CA + AOD409 + CM Choke"]
        VIN --> B38["VBAT_3V8 (3.8V / 3.0A, 670uF bulk, U10 SCT2632)"]
        VIN --> B50["VBUS_5V0 (5.0V / 2.5A, 144uF bulk, U11 SCT2632)"]
        B50 --> B33["VDD_3V3 (3.3V / 1.5A, 66uF bulk, U12 SY8089)"]
    end

    subgraph MCU["Core Compute (ESP32-S31NRV16 QFN-80, 16MB Flash + 16MB PSRAM)"]
        CPU["Dual 320MHz RISC-V + 40MHz LP"]
    end

    subgraph IO["Industrial Field I/O (J_IO @ 37.4, 76.0)"]
        DI["2x Opto DI (EL357N) -> GPIO0/1"]
        AI["2x 4-20mA AI (120R 0.1% -> ADS1115 0x48) -> I2C0 GPIO31/32"]
        DO["2x PhotoMOS DO (TLP172A <=100mA@36V) -> GPIO2/3"]
    end

    subgraph BUS["Field Buses (J_BUS @ 56.2, 76.0)"]
        RS1["RS485-1 (SIT3088E + SM712 + 120R) -> GPIO38/39/40"]
        RS2["RS485-2 (SIT3088E + SM712 + 120R) -> GPIO42/43/44"]
        RS232["RS232 (SP3232EEN) -> GPIO45/46"]
        CAN["CAN-FD TWAI (SIT1044T/3 + PESD2CAN + 120R) -> GPIO27/28/30"]
    end

    subgraph NET["Multi-WAN & USB Hub"]
        ETH["CH182H RMII PHY (GPIO9-19) -> HR911105A J_ETH (75.0, 76.0)"]
        WIFI["Wi-Fi 6 / BLE 5.4 / 802.15.4 -> LNA_IN -> J_SMA4 (86.5, 0.0)"]
        HUB["CH334R 4-Port USB 2.0 Hub <- USB_OTG DP/DM"]
        HUB --> USBA["Port 1: J_USBA (88.6, 76.0) via SY6280AAC (GPIO8)"]
        HUB --> LTE["Port 2: ML307C-DL LTE Cat.1 + FSA2567 Dual-SIM (GPIO4-7,49) -> J_SMA1 (14.0, 0.0)"]
        HUB --> MPCIE["Port 3: 52-Pin Mini-PCIe Organ Slot (89.5, 31.0, H=8.0mm)"]
    end

    subgraph SYS["Unattended System Services & Local UI"]
        RTC["RX8025T RTC (0x32, CR1220) + INT GPIO53"]
        WDT["TPL5010DDCR WDT (~30s, JP_WDT_DIS) <- DONE GPIO54"]
        SD["MicroSD/TF (B.Cu J_TF @ 56.2, 76.0) -> SDMMC GPIO20-26"]
        UI["Reload GPIO55 + LED1-3 GPIO56/57/35 + CH343P USB-C UART0 GPIO58/59"]
    end

    CPU <--> IO
    CPU <--> BUS
    CPU <--> NET
    CPU <--> SYS
    MPCIE <-->|"UART4 GPIO47/48 + I2C0 GPIO31/32 + Ctrl GPIO50-52"| CPU
```

---

## 2. Physical Edge Connector Layout (Top View, Origin Bottom-Left `(0, 0)`)

```text
NORTH EDGE (y = 76.0 mm — Field & WAN Panel)
====================================================================================================
x=17.5           x=37.4                 x=56.2                   x=75.0            x=88.6
[ J_PWR 3P ]     [ J_IO 2x4P Top ]      [ J_BUS 2x4P Top ]       [ J_ETH RJ45 ]    [ J_USBA Vert ]
DC 9-36V         DI1-2/AI1-2/DO1-2      RS485-1/2/RS232/CAN-FD   10/100M CH182H    5V/500mA Host
                 (B.Cu: J_SIM Nano)     (B.Cu: J_TF MicroSD)
====================================================================================================
  H3 (4.5,71.5)                                                                     H4 (95.5,71.5)
  [Z1 Power/EMC] [Z3 Industrial I/O & Field Buses]               [Z4 CH182H ETH & CH334R USB Hub]
  [Z2 ML307C 4G] [Z5 ESP32-S31 + 16MB Flash + RTC/WDT under Z6 Mini-PCIe Organ Slot (89.5, 31.0)]
  H1 (4.5,4.5)                                                                      H2 (95.5,4.5)
====================================================================================================
x=14.0      x=27.5       x=37.5    x=44/47/50/53    x=61.5          x=74.0          x=86.5
(J_SMA1)    [ J_USBC ]   (RELOAD)  o o o o          (J_SMA2)        (J_SMA3 DNP)    (J_SMA4)
4G LTE      CH343P UART0 Tactile   PWR/1/2/3        GNSS/EXT        AUX/MIMO        WiFi/BT 2.4G
====================================================================================================
SOUTH EDGE (y = 0.0 mm — RF Antenna, Console & Status Panel)
```

---

## 3. Subsystem-to-MicroPython API Reference Table

| Subsystem | Hardware IC / Connector | Canonical `board_pins` Constants | Firmware Module & Primary Class |
|---|---|---|---|
| **RS485 Ch1** | `U13` `SIT3088EESA` + `D2` `SM712` + `R_TERM1` 120 Ω (`J_BUS` pins 1–2) | `RS485_1_TX` (38), `RS485_1_RX` (39), `RS485_1_DE` (40) | `rwc_node1.rs485_modbus.RS485ModbusMaster` |
| **RS485 Ch2** | `U14` `SIT3088EESA` + `D3` `SM712` + `R_TERM2` 120 Ω (`J_BUS` pins 3–4) | `RS485_2_TX` (42), `RS485_2_RX` (43), `RS485_2_DE` (44) | `rwc_node1.rs485_modbus.RS485ModbusMaster` / `DualRS485Bus` |
| **RS232** | `U15` `SP3232EEN` (`J_BUS` pins 5–6) | `RS232_TX` (45), `RS232_RX` (46) | `machine.UART` / `_hal.make_uart` |
| **CAN-FD TWAI** | `U16` `SIT1044T/3` + `D4` `PESD2CAN` + `R_TERM3` 120 Ω (`J_BUS` pins 7–8) | `CAN_TX` (27), `CAN_RX` (28), `CAN_STB` (30) | `rwc_node1.canfd_twai.CANFDTransceiver`, `CANFrame` |
| **Opto DI (x2)** | `U18/U19` `EL357N` (`J_IO` pins 1–3, active-low) | `DI_1` / `DI1_IN` (0), `DI_2` / `DI2_IN` (1) | `rwc_node1.industrial_io.OptoDigitalInput` |
| **4-20 mA AI (x2)** | `U17` `ADS1115IDGSR` (`0x48`) + `R_SHUNT1/2` 120 Ω 0.1% (`J_IO` pins 6–8) | `I2C_SDA` (31), `I2C_SCL` (32), `ADS1115_I2C_ADDR` (`0x48`), `AI_SHUNT_OHM` (`120.0`) | `rwc_node1.industrial_io.ADS1115CurrentLoopAI` |
| **PhotoMOS DO (x2)** | `U20/U21` `TLP172A` (`J_IO` pins 3–5, `<= 100 mA @ 36 V`) | `DO_1` / `DO1_OUT` (2), `DO_2` / `DO2_OUT` (3) | `rwc_node1.industrial_io.PhotoMOSDigitalOutputBank`, `IndustrialIO` |
| **10/100M Ethernet** | `U5` `CH182H` RMII + `Y2` 25 MHz + `J_ETH` `HR911105A` | `ETH_RMII_REF_CLK` (9) .. `ETH_PHY_INT_N` (19) | `rwc_node1.net_failover.NetFailoverManager` (Priority 0) |
| **Wi-Fi 6 / BLE / 802.15.4** | `ESP32-S31` `LNA_IN` -> `J_SMA4` | Dedicated RF pad (non-GPIO) | `rwc_node1.net_failover.NetFailoverManager` (Priority 1) |
| **LTE Cat.1 Dual-SIM** | `U8` `ML307C-DL` + `U9` `FSA2567` (`J_SIM` / `U24` eSIM) + `J_SMA1` | `LTE_PWRKEY` (4), `LTE_RST_N` (5), `LTE_NET_STAT` (6), `SIM_SEL` (7: LOW=Nano, HIGH=eSIM), `SIM_DETECT_N` (49) | `rwc_node1.net_failover.ML307CModem`, `NetFailoverManager` (Priority 2) |
| **USB 2.0 Hub & USB-A** | `U6` `CH334R` + `U7` `SY6280AAC` + `J_USBA` | `USB_HOST_EN` (8) + dedicated `USB_OTG_DP`/`DM` | ESP-IDF USB Host (`CONFIG_USB_HOST_HUBS_SUPPORTED=y`) |
| **Mini-PCIe Organ Slot** | `J_MPCIE` `PCIE-52P80H` (`H=8.0 mm`, M2 standoffs `(41.45, 18.9)` & `(41.45, 43.1)`) | `MINIPCIE_UART_TX` (47), `MINIPCIE_UART_RX` (48), `MPCIE_PERST_N` (50), `MPCIE_WAKE_N` (51), `MPCIE_W_DISABLE_N` (52), `I2C0` (31/32), USB Port 3 | Organ-specific driver (e.g., Recipe 5 GNSS `ATGM332D` NMEA parser) |
| **CR1220 RTC & Hardware WDT** | `U22` `RX8025T-UC` (`0x32`, `BT1` CR1220) + `U23` `TPL5010DDCR` (`~30 s`, `JP_WDT_DIS`) | `RTC_I2C_ADDR` (`0x32`), `RTC_INT_N` (53), `WDT_KICK` / `WDT_DONE` (54), `WDT_TIMEOUT_MS` (`30000`) | `rwc_node1.rtc_wdt.BatteryBackedRTC`, `HardwareWatchdog`, `RTCWatchdog` |
| **MicroSD / TF Card** | `J_TF` `TF-01A` (bottom-side SDMMC 1/4-bit) | `SD_CLK` (20), `SD_CMD` (21), `SD_D0..D3` (22–25), `SD_CD_N` (26) | MicroPython `machine.SDCard` |
| **Local UI & Console** | `SW_RELOAD`, `LED_PWR/1/2/3`, `U4` `CH343P`, `J_USBC` | `RELOAD_BTN` (55), `LED1_NET` (56), `LED2_CLOUD` (57), `LED3_FAULT` (35), `UART0_TXD` (58), `UART0_RXD` (59) | `machine.Pin` / UART0 console |
| **RWC `RWUP v1` Edge Bridge** | `schemas/rwc-edge-uns.v1.schema.json` | All above via `IndustrialIO`, `CANFDTransceiver`, `NetFailoverManager`, `RTCWatchdog` | `rwc_node1.rwup_bridge.RWUPBridge`, `TelemetryRingBuffer`, `sign_rwup_request` |

---

## 4. Shared I2C0 Bus Address Map (`GPIO31 SDA`, `GPIO32 SCL`, 4.7 kΩ Pull-Ups)

| 7-Bit Address | Device | Channels / Role |
|---|---|---|
| `0x32` | `U22` `RX8025T-UC` | CR1220 battery-backed DTCXO RTC (interrupt on `GPIO53`) |
| `0x48` | `U17` `ADS1115IDGSR` | `AIN0`: AI1 4-20 mA; `AIN1`: AI2 4-20 mA; `AIN2`: `VIN_SENSE` (1/16 div); `AIN3`: `VBAT_3V8` (1/2 div) |
| Custom (avoid `0x32`, `0x48`) | `J_MPCIE` Pins 30/32 | Optional Mini-PCIe Organ I2C peripheral (3.3 V logic) |
