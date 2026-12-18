# RWC_Port_AB 符号库与本地封装：来源与许可证

> **Summary.** `RWC_Port_AB.kicad_sym` holds the 14 project-local schematic symbols actually used by the RWC-H1A A/B 15-pin H-Interface Port Boards (`AB-draft-0.2`, **`0 TBD-PINOUT`**, KiCad 10.0.9 ERC `0 errors, 0 warnings`). Because seven symbols (`A_12V`, `A_5V`, `A_GND`, `B_12V`, `B_5V`, `B_GND`, `SMF15A`) are derived from KiCad 10 symbol libraries (via `hardware/core-board/`), `RWC_Port_AB.kicad_sym` is licensed under **CC BY-SA 4.0**. The 5 original footprints in `lib/RWC_Port_AB.pretty/` are authored from scratch for this repository and licensed under **CERN-OHL-W-2.0**. Note: `H_Pogo_15P_A` and `H_Pad_15P_B` carry `Pin_Verified=provisional-mech-interface` because their 1–15 contact numbering and XY coordinates lock to mechanical CAD during PCB layout.

## 符号清单与核对状态（`0 TBD-PINOUT`）

| 符号 | `pin_verified` | 封装 | 来源 / 数据手册 | 说明 |
|---|---|---|---|---|
| `A_12V`、`A_5V` | `verified-core-board-lib` | — | 改自 `hardware/core-board/` 内嵌 `power:+5V` | A 面主机口板独立电源网络 |
| `A_GND` | `verified-core-board-lib` | — | 改自 `hardware/core-board/` 内嵌 `power:GND` | A 面主机口板独立电源地（与 B 面及 `A_USB_GND` 分离） |
| `B_12V`、`B_5V` | `verified-core-board-lib` | — | 改自 `hardware/core-board/` 内嵌 `power:+5V` | B 面模块焊盘板独立电源网络 |
| `B_GND` | `verified-core-board-lib` | — | 改自 `hardware/core-board/` 内嵌 `power:GND` | B 面模块焊盘板独立电源地（与 A 面及 `B_USB_GND` 分离） |
| `SMF15A` | `verified-datasheet` | `Diode_SMD:D_SOD-123F` | 改自 `Diode:SMF5V0A`；核对 **Vishay Doc `85881`** | 15 V 单向 TVS（`VRWM=15 V, VBR=16.7–18.5 V, VC=24.4 V`），SOD-123FL |
| `DS28E07` | `verified-datasheet` | `Package_SO_J-Lead:TSOC-6_3.76x3.94mm_P1.27mm` | 核对 **Analog Devices / Maxim Doc `19-5788`**（与 KiCad 10 `DS28E07P`/`DS2431P` 一致） | `DS28E07P+` 1-Wire 1 Kb EEPROM，TSOC-6：`1=GND, 2=IO, 3–6=NC`（`UB2` 默认 `DNP`） |
| `SW_Micro_NC_D2F` | `verified-datasheet` | `RWC_Port_AB:SW_Micro_Omron_D2F-01F_THT` | 核对 **Omron `D2F` 数据手册** | `Omron D2F-01F` 超小型微动（`0.1 A @ 30 VDC` 金合金触点，`0.74 N`，`5.08 mm` 间距，`1=COM` 近按钮、`2=NO` 中、`3=NC` 远） |
| `H_Pogo_15P_A` | `provisional-mech-interface` | `RWC_Port_AB:H_Pogo_15P_A_Provisional` | 原创（`6× Mill-Max 0853-0` + `8× 0907-1` + `1× 0907-0`） | A 面 15 针顶针阵列；**1–15 编号与封装 XY 坐标为临时方案，PCB 布线时按机械 CAD 冻结** |
| `H_Pad_15P_B` | `provisional-mech-interface` | `RWC_Port_AB:H_Pad_15P_B_Provisional` | 原创（沉金焊盘 + `GND_1..3` 焊 `P08` `0.5 mm` 铜靶） | B 面 15 针镜像沉金焊盘阵列；**1–15 编号与封装 XY 坐标为临时方案，PCB 布线时按机械 CAD 冻结** |
| `Conn_02x03` | `generic-connector-draft` | `RWC_Port_AB:H_RearPad_6P_PWR` | 本目录自建通用符号与 `Φ2.6 mm` 背面焊线盘封装 | `JA1`/`JB1` 6 针背面电源焊线盘（对应 `Mini-Fit Jr. 6P`，线序草案） |
| `Conn_01x08` | `generic-connector-draft` | `RWC_Port_AB:H_RearPad_8P_SIG` | 本目录自建通用符号与背面焊线盘封装 | `JB2` 8 针背面信号焊线盘（对应模块线束 M `GH1.25-8P`，线序草案） |
| `Conn_01x10_MountingPin` | `generic-connector-draft` | `Connector_JST:JST_GH_BM10B-GHS-TBT_1x10-1MP_P1.25mm_Vertical` | 本目录自建通用符号 + KiCad 10 标准 JST GH 封装 | `JA2` `GH1.25-10P+MP` 信号座（对应核心板 H `J10B–J13B`，线序草案） |

其余标准符号（`Device:R`、`Diode:SMF5V0A`、`Diode:ESD5Zxx`、`Power_Protection:TPD4E05U06DQA`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad` [`MountingHole:MountingHole_3.2mm_M3_Pad`]、`power:PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Port_AB.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、原创封装 `lib/RWC_Port_AB.pretty/*.kicad_mod`、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
