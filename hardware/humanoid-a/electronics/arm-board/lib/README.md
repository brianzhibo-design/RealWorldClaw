# RWC_Arm_H 符号库：来源与许可证

> **Summary.** `RWC_Arm_H.kicad_sym` holds the 16 project-local schematic symbols actually used by the RWC-H1A Arm Board draft. Because two of them (`+12V`, `SMF15A`) are derived from KiCad 10 symbol libraries (via `hardware/core-board/`), this file is licensed under **CC BY-SA 4.0** instead of CERN-OHL-W-2.0. Eight symbols (`9` instances) are marked **`TBD-PINOUT`** with `Footprint=TBD_VERIFY_BEFORE_LAYOUT` and MUST NOT be used for PCB layout or fabrication until verified against official PDF datasheets.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源 | 说明 |
|---|---|---|---|
| `+12V` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | 臂板 12 V 电源轨符号 |
| `SMF15A` | `TBD-PINOUT` | 改自 `hardware/core-board/` 内嵌 `Diode:SMF5V0A` | 15 V TVS 占位；按 PDF 核对击穿/钳位电压与极性 |
| `TPS2557DRB` | `TBD-PINOUT` | 只读复制自 `core-board-h/lib/RWC_Core_H.kicad_sym` | 腕口 5 V eFuse 占位；按 TI `SLVS845` PDF 核对 |
| `TPS25982` | `TBD-PINOUT` | 同上 | 腕口 12 V eFuse 24 脚功能占位；按 TI `SLVSEW5` PDF 替换 |
| `TS3USB221DRC` | `TBD-PINOUT` | 同上 | 腕口 USB 2.0 开关占位；按 TI PDF 核对 |
| `USB2514B` | `TBD-PINOUT` | 同上 | 4 口 USB 2.0 集线器 36 脚功能占位；按 Microchip `DS00001692` 替换 |
| `Crystal_24MHz_GND24` | `TBD-PINOUT` | 同上 | 4 焊盘 24 MHz 晶振占位 |
| `DS28E07` | `TBD-PINOUT` | 只读复制自 `port-boards-ab/lib/RWC_Port_AB.kicad_sym` | 1-Wire 1 Kb EEPROM 占位；按实选封装 PDF 替换 |
| `TCA9534` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建 16 脚占位 | 8 位 I²C 扩展口（`0x20`）；布线前按 TI `SCPS124` PDF 核对 |
| `Conn_01x02` / `01x03` / `01x04` / `02x02` / `02x03` / `01x08` | `generic-connector-draft` | 本目录 `tools/build_lib.py` 自建通用符号 | 通用接插件草案（`GH1.25` / `PH2.0` / `Mini-Fit Jr.`） |
| `Conn_01x10_MountingPin` | `generic-connector-draft` | 只读复制自 `port-boards-ab/lib/RWC_Port_AB.kicad_sym` | `GH1.25-10P+MP` 腕口信号座草案 |

其余标准符号（`Device:R/C/L`、`Diode:SMF5V0A/ESD5Zxx`、`Power_Protection:TPD4E05U06DQA/USBLC6-2SC6`、`Regulator_Switching:TLV62569DBV`、`74xGxx:74LVC1G08/74LVC1G97`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad`、`power:+3V3/+5V/GND/PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Arm_H.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
