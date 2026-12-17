# RWC_Head_H 符号库：来源与许可证

> **Summary.** `RWC_Head_H.kicad_sym` holds the 10 project-local schematic symbols actually used by the RWC-H1A Head Board draft. Because two of them (`+12V`, `SMF15A`) are derived from KiCad 10 symbol libraries (via `hardware/core-board/`), this file is licensed under **CC BY-SA 4.0** instead of CERN-OHL-W-2.0. Four symbols (`4` instances) are marked **`TBD-PINOUT`** with `Footprint=TBD_VERIFY_BEFORE_LAYOUT` and MUST NOT be used for PCB layout or fabrication until verified against official PDF datasheets.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源 | 说明 |
|---|---|---|---|
| `+12V` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | 头部板 12 V 电源轨符号 |
| `SMF15A` | `TBD-PINOUT` | 改自 `hardware/core-board/` 内嵌 `Diode:SMF5V0A` | 15 V TVS 占位；按 PDF 核对击穿/钳位电压与极性 |
| `USB2514B` | `TBD-PINOUT` | 只读复制自 `core-board-h/lib/RWC_Core_H.kicad_sym` | 4 口 USB 2.0 集线器 36 脚功能占位；按 Microchip `DS00001692` 替换 |
| `Crystal_24MHz_GND24` | `TBD-PINOUT` | 同上 | 4 焊盘 24 MHz 晶振占位 |
| `DS28E07` | `TBD-PINOUT` | 只读复制自 `port-boards-ab/lib/RWC_Port_AB.kicad_sym` | 1-Wire 1 Kb EEPROM 占位；按实选封装 PDF 替换 |
| `Conn_01x02` / `01x03` / `01x04` / `02x03` / `01x08` | `generic-connector-draft` | 本目录 `tools/build_lib.py` 自建通用符号 | 通用接插件草案（`PH2.0` / `GH1.25` / `Mini-Fit Jr.`） |

其余标准符号（`Device:R/C/L`、`Diode:SMF5V0A/ESD5Zxx`、`Power_Protection:TPD4E05U06DQA/USBLC6-2SC6`、`Regulator_Switching:TLV62569DBV`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad`、`power:+3V3/+5V/GND/PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Head_H.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
