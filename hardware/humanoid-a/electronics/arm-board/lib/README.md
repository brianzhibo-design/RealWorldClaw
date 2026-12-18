# RWC_Arm_H 符号库与本地封装：来源与许可证

> **Summary.** `RWC_Arm_H.kicad_sym` holds the 16 project-local schematic symbols actually used by the RWC-H1A Arm Board (`A-draft-0.2`, **`0 TBD-PINOUT`**, KiCad 10.0.9 ERC `0 errors, 0 warnings`). Because two of them (`+12V`, `SMF15A`) are derived from KiCad 10 symbol libraries (via `hardware/core-board/`), `RWC_Arm_H.kicad_sym` is licensed under **CC BY-SA 4.0**. The original split-thermal-pad footprint `lib/RWC_Arm_H.pretty/Texas_RGE0024_TPS25982_VQFN-24-2EP_4x4mm.kicad_mod` (Pad 25=`IN`, Pad 26=`GND` per TI `SLVSEI3D`) is licensed under **CERN-OHL-W-2.0**.

## 符号清单与核对状态（`0 TBD-PINOUT`）

| 符号 | `pin_verified` | 封装 | 来源 / 数据手册 | 说明 |
|---|---|---|---|---|
| `+12V` | `verified-core-board-lib` | — | 改自 `hardware/core-board/` 内嵌 `power:+5V` | 臂板 12 V 电源轨符号 |
| `SMF15A` | `verified-datasheet` | `Diode_SMD:D_SOD-123F` | 改自 `Diode:SMF5V0A`；核对 **Vishay Doc `85881`** | 15 V 单向 TVS（`VRWM=15 V, VBR=16.7–18.5 V, VC=24.4 V`），SOD-123FL |
| `TPS2557DRB` | `verified-datasheet` | `Package_SON:VSON-8-1EP_3x3mm_P0.65mm_EP1.65x2.4mm_ThermalVias` | 复制自 `core-board-h`；核对 **TI `SLVS931`** | 腕口 5 V eFuse（`TPS2557DRBR`，`R30=82.5 kΩ 1%` → `1.20 A min / 1.35 A nom`） |
| `TPS25982` | `verified-datasheet` | `RWC_Arm_H:Texas_RGE0024_TPS25982_VQFN-24-2EP_4x4mm` | 复制自 `core-board-h`；核对 **TI `SLVSEI3D`** | 腕口 12 V eFuse（`TPS259824LNRGER`，`R33=365 Ω 1%` → `4.01 A`，固定 `16.9 V` OVLO，锁存，2-EP：Pad 25=`+12V`、Pad 26=`GND`） |
| `TS3USB221DRC` | `verified-datasheet` | `Package_SON:Texas_DRC0010J_ThermalVias` | 复制自 `core-board-h`；核对 **TI `SCDS220`** | 腕口 USB 2.0 开关（`TS3USB221DRCR`，`VSON-10 + EPAD` 接地） |
| `USB2514B` | `verified-datasheet` | `Package_DFN_QFN:QFN-36-1EP_6x6mm_P0.5mm_EP3.7x3.7mm` | 复制自 `core-board-h`；核对 **Microchip `DS00001692C`** | 4 口 USB 2.0 集线器完整 37 脚（`USB2514B-AEZC`，`DN1=2/1, DN2=4/3, TEST=11, ~OCS1..4` 上拉） |
| `Crystal_24MHz_GND24` | `verified-datasheet` | `Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm` | 复制自 `core-board-h`；核对 **Abracon `ABM8`** | `ABM8-24.000MHZ-B2-T`（`CL=18 pF`，配 `27 pF` C0G 负载电容） |
| `DS28E07` | `verified-datasheet` | `Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm` | 复制自 `port-boards-ab`；核对 **Maxim Doc `19-5788`** | `DS28E07P+` 1-Wire 1 Kb EEPROM，TSOC-6：`1=GND, 2=IO, 3–6=NC` |
| `TCA9534` | `verified-datasheet` | `Package_SO:TSSOP-16_4.4x5mm_P0.65mm` | 核对 **TI `SCPS124`**（与 KiCad 10 `TCA9534` 一致） | `TCA9534PWR` 8 位 I²C 扩展口（`0x20`，`A0–A2=1–3, P0–P3=4–7, GND=8, P4–P7=9–12, ~INT=13, SCL=14, SDA=15, VCC=16`） |
| `Conn_01x02_MountingPin` / `01x04_MountingPin` / `01x08_MountingPin` / `01x10_MountingPin` | `generic-connector-draft` | KiCad 10 标准 `Connector_JST:JST_GH_BM*B-GHS-TBT_1x*-1MP_P1.25mm_Vertical` | 自建符号 + KiCad 10 标准 JST GH 封装（`MP` 接地） | `GH1.25` 信号/USB 接插件（线序草案） |
| `Conn_01x03` / `Conn_02x02` / `Conn_02x03` | `generic-connector-draft` | `JST_PH_B3B-PH-K` / `Molex_Mini-Fit_Jr_5566-04A2` / `5566-06A2` | 自建符号 + KiCad 10 标准封装 | `PH2.0-3P` 舵机口与 `Mini-Fit Jr. 4P/6P` 电源座（线序草案） |

其余标准符号（`Device:R/C/L`、`Diode:SMF5V0A/ESD5Zxx`、`Power_Protection:TPD4E05U06DQA/USBLC6-2SC6`、`Regulator_Switching:TLV62569DBV`、`74xGxx:74LVC1G08/74LVC1G97`、`Transistor_FET:2N7002`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad` [`MountingHole_2.2mm_M2_Pad`]、`power:+3V3/+5V/GND/PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Arm_H.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、原创封装 `lib/RWC_Arm_H.pretty/*.kicad_mod`、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
