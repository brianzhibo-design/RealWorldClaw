# RWC_Passive_ID 符号库：来源与许可证

> **Summary.** `RWC_Passive_ID.kicad_sym` holds the 4 project-local schematic symbols actually used by the RWC-H1A Passive ID Board draft (`T1` / `G1`). All 4 symbols are original rectangular drafts generated directly by `tools/build_lib.py` with **zero** symbols copied or derived from upstream KiCad symbol libraries, so this file is licensed under **CERN-OHL-W-2.0**. One symbol (`1` instance) is marked **`TBD-PINOUT`** with `Footprint=TBD_VERIFY_BEFORE_LAYOUT` and MUST NOT be used for PCB layout or fabrication until verified against the official PDF datasheet.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源 | 说明 |
|---|---|---|---|
| `DS28E07` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 原生生成功能占位 | 1-Wire 1 Kb EEPROM 占位（`1:IO, 2:GND`）；按实选封装（TSOC-6/TDFN-6/TO-92）PDF 替换 |
| `Conn_01x01` / `01x04` / `01x06` | `generic-connector-draft` | 本目录 `tools/build_lib.py` 原生生成通用符号 | `T1` 笔头单焊盘、`G1` `GH1.25-4P` 可选口、`J1` 6 焊盘边缘飞线位 |

其余标准符号（`Device:R`、`Diode:ESD5Zxx`、`Power_Protection:USBLC6-2SC6`、`Connector:TestPoint`、`power:+5V/GND/PWR_FLAG`）仅由 `tools/build.py` 只读提取嵌入 `passive-id-board.kicad_sch` 的 `lib_symbols`（作为原理图设计文件，适用 KiCad 符号库设计文件例外：<https://www.kicad.org/libraries/license/>）。

## 许可证

- `RWC_Passive_ID.kicad_sym` 不含任何上游 KiCad 符号库派生符号，整文件按 **CERN-OHL-W-2.0** 发布。
- 本目录中的 `.kicad_sch`、生成/校验脚本、导出文件与文档同样按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
