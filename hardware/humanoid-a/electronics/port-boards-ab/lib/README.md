# RWC_Port_AB 符号库：来源与许可证

> **Summary.** `RWC_Port_AB.kicad_sym` holds the 14 project-local schematic symbols actually used by the RWC-H1A A/B 15-pin H-Interface Port Boards draft. Because seven of them (`A_12V`, `A_5V`, `A_GND`, `B_12V`, `B_5V`, `B_GND`, `SMF15A`) are derived from KiCad 10 symbol libraries (via `hardware/core-board/`), this file is licensed under **CC BY-SA 4.0** instead of CERN-OHL-W-2.0. Five symbols (`6` instances) are marked **`TBD-PINOUT`** with `Footprint=TBD_VERIFY_BEFORE_LAYOUT` and MUST NOT be used for PCB layout or fabrication until verified against official PDF datasheets and mechanical CAD.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源 | 说明 |
|---|---|---|---|
| `A_12V`、`A_5V` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | A 面主机口板独立电源网络 |
| `A_GND` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:GND` | A 面主机口板独立电源地（与 B 面及 `A_USB_GND` 分离） |
| `B_12V`、`B_5V` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | B 面模块焊盘板独立电源网络 |
| `B_GND` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:GND` | B 面模块焊盘板独立电源地（与 A 面及 `B_USB_GND` 分离） |
| `SMF15A` | `TBD-PINOUT` | 改自 `hardware/core-board/` 内嵌 `Diode:SMF5V0A` | 15 V 单向 TVS 占位；下单前按 PDF 核对关断/钳位电压与极性 |
| `H_Pogo_15P_A` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建功能占位 | A 面 15 针弹簧顶针阵列（`6× 0853-0` + `8× 0907-1` + `1× 0907-0`）；**1–15 编号为临时草案** |
| `H_Pad_15P_B` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建功能占位 | B 面 15 针沉金焊盘阵列（`GND_1..3` 焊 `P08` `0.5 mm` 铜靶）；**1–15 编号为临时草案** |
| `SW_Micro_NC_D2F` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建功能占位 | 3 脚预断常闭微动开关（`1:COM, 2:NC, 3:NO`，`P07` D2F 类 `5.8×12.8`） |
| `DS28E07` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建功能占位 | 1-Wire 1 Kb 识别 EEPROM（`1:IO, 2:GND`）；布线前按实选封装（TSOC-6/TDFN-6/TO-92）PDF 替换 |
| `Conn_02x03` | `generic-connector-draft` | 本目录 `tools/build_lib.py` 自建通用符号 | 6 针背面电源焊线盘（对应 `Mini-Fit Jr. 6P`，线序草案） |
| `Conn_01x08` | `generic-connector-draft` | 同上 | 8 针背面信号焊线盘（对应模块线束 M `GH1.25-8P`，线序草案） |
| `Conn_01x10_MountingPin` | `generic-connector-draft` | 同上 | `GH1.25-10P` 信号连接器（含安装脚 `MP`，对应核心板 H `J10B–J13B`） |

其余标准符号（`Device:R`、`Diode:SMF5V0A`、`Diode:ESD5Zxx`、`Power_Protection:TPD4E05U06DQA`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad`、`power:PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Port_AB.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
