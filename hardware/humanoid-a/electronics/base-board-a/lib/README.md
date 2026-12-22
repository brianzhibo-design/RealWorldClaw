# RWC_Base_A 符号库：来源与许可证

> **Summary.** `RWC_Base_A.kicad_sym` holds the 9 project-local schematic symbols actually used by the RWC-H1A Base Board A (`BA-draft-0.3`, `0 TBD-PINOUT`, KiCad `10.0.9` ERC `0 errors, 0 warnings`). Because two of them (`+12V`, `SMF15A`) are derived from KiCad 10 symbol libraries (via `hardware/core-board/`), this file is licensed under **CC BY-SA 4.0** instead of CERN-OHL-W-2.0. Schematic only — NO PCB layout, NO Gerber, NO PnP.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源 | 核对依据与封装 |
|---|---|---|---|
| `+12V` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | 底盘板 A 12 V 电源轨符号 |
| `SMF15A` | `verified-datasheet` | 改自 `hardware/core-board/` 内嵌 `Diode:SMF5V0A` | Vishay Doc `85881`（`VRWM=15 V`, `VBR=16.7–18.5 V`, `VC=24.4 V`），`Diode_SMD:D_SOD-123F` |
| `DS28E07` | `verified-datasheet` | 只读复制自 `port-boards-ab/lib/RWC_Port_AB.kicad_sym` | Maxim/ADI Doc `19-5788`（`DS28E07P+` TSOC-6：`1=GND, 2=IO, 3–6=NC`），`Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm` |
| `LSM6DSL` | `verified-datasheet` | 本目录 `tools/build_lib.py` 自建（对照 ST `DS11475` 与 KiCad 10 `Sensor_Motion:LSM6DSL`） | ST `DS11475`（`LSM6DSLTR` LGA-14L：`1=SDO/SA0 [GND→0x6A], 2=SDX [GND], 3=SCX [GND], 4=INT1, 5=VDDIO, 6/7=GND, 8=VDD, 9=INT2, 10/11=NC, 12=CS [+3V3→I²C], 13=SCL, 14=SDA`），`Package_LGA:LGA-14_3x2.5mm_P0.5mm_LayoutBorder3x4y` |
| `Conn_01x03` / `01x04_MountingPin` / `01x07_MountingPin` / `02x03` / `01x08_MountingPin` | `generic-connector-draft` | 本目录 `tools/build_lib.py` 自建通用符号 | KiCad 10 标准封装：`JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical`、`JST_GH_BM04B/BM07B/BM08B-GHS-TBT`（带 `MP` 焊片接地）、`Molex_Mini-Fit_Jr_5566-06A2_2x03_P4.20mm_Vertical`（制线前仍须核对实物键槽/线序） |

其余标准符号（`Device:R/C/L`、`Diode:SMF5V0A/ESD5Zxx`、`Power_Protection:TPD4E05U06DQA`、`Regulator_Switching:TLV62569DBV`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad`、`power:+3V3/+5V/GND/PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Base_A.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
