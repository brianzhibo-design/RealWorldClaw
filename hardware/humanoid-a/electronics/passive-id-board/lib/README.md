# RWC_Passive_ID 符号库：来源与许可证

> **Summary.** `RWC_Passive_ID.kicad_sym` holds the 4 project-local schematic symbols actually used by the RWC-H1A Passive ID Board (`PID-draft-0.2`, `0 TBD-PINOUT`, KiCad `10.0.9` ERC `0 errors, 0 warnings`). All 4 symbols and the local footprint in `RWC_Passive_ID.pretty/` are original works generated directly by `tools/build_lib.py` with **zero** symbols copied or derived from upstream KiCad symbol libraries, so both are licensed under **CERN-OHL-W-2.0**. Schematic only — NO PCB layout, NO Gerber, NO PnP.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源 | 核对依据与封装 |
|---|---|---|---|
| `DS28E07` | `verified-datasheet` | 本目录 `tools/build_lib.py` 原生生成 | Maxim/ADI Doc `19-5788`（`DS28E07P+` TSOC-6：`1=GND, 2=IO, 3–6=NC`），`Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm` |
| `Conn_01x01` / `01x04_MountingPin` / `01x06` | `generic-connector-draft` | 本目录 `tools/build_lib.py` 原生生成 | `TestPoint:TestPoint_Pad_D1.5mm`（`T1` 笔头单焊盘）、`Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical`（`G1` 可选口，`MP=GND`）、原创 `RWC_Passive_ID:PassiveID_EdgePad_6P`（`1.27 mm` 节距 6 焊盘边缘位，适配 `10 × 10 mm`） |

其余标准符号（`Device:R`、`Diode:ESD5Zxx`、`Power_Protection:USBLC6-2SC6`、`Connector:TestPoint`、`power:+5V/GND/PWR_FLAG`）仅由 `tools/build.py` 只读提取嵌入 `passive-id-board.kicad_sch` 的 `lib_symbols`（作为原理图设计文件，适用 KiCad 符号库设计文件例外：<https://www.kicad.org/libraries/license/>）。

## 许可证

- `RWC_Passive_ID.kicad_sym` 与 `RWC_Passive_ID.pretty/` 不含任何上游 KiCad 符号库派生符号，整文件按 **CERN-OHL-W-2.0** 发布。
- 本目录中的 `.kicad_sch`、生成/校验脚本、导出文件与文档同样按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
