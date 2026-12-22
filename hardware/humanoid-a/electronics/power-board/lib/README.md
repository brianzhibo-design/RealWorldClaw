# RWC_Power_H 符号库：来源与许可证

> **Summary.** `RWC_Power_H.kicad_sym` holds the 15 project-local schematic symbols actually used by the RWC-H1A Power Board (`0 TBD-PINOUT`, KiCad `10.0.9` ERC `0 errors / 0 warnings`). Because eight of them (`VBAT_PRE`, `+12V_SW`, `+5V_PI`, `+5V_CORE`, `SMF15A`, `SS54`, `BZT52C12`, `1N4148W`) are derived from symbols originating in the KiCad 10 symbol libraries (via `hardware/core-board/`), this file is licensed under **CC BY-SA 4.0** instead of CERN-OHL-W-2.0.

## 符号清单与核对状态（`0 TBD-PINOUT`）

| 符号 | `pin_verified` | 来源 / 原厂数据手册 | 封装 | 说明 |
|---|---|---|---|---|
| `VBAT_PRE` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | — | 急停前总电池母线（9.0–12.6 V，经 `Q2` 与分流器 `R1`） |
| `+12V_SW` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | — | 急停后受控 12 V 母线（送往 `J5` / `W05`） |
| `+5V_PI` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | — | 树莓派 5 独立 5 V / 8 A 降压母线（送往 `J6` / `W06`） |
| `+5V_CORE` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | — | 核心板 H 独立 5 V / 8 A 降压母线（送往 `J8` / `W06b`、`J4.3`、`J10`） |
| `SMF15A` | `verified-datasheet` | 改自内嵌 `Diode:SMF5V0A`；按 **Vishay Doc 85881** 核对 | `Diode_SMD:D_SOD-123F` | `1=K, 2=A`；`V_RWM=15 V, V_BR=16.7–18.5 V, V_C=24.4 V` |
| `SS54` | `verified-datasheet` | 改自内嵌 `Diode:ESD5Zxx`；按 **Vishay Doc 88885** 核对 | `Diode_SMD:D_SMC` | `40 V / 5 A` 功率肖特基（`1=K, 2=A`），充电防倒灌与感性续流 |
| `BZT52C12` | `verified-datasheet` | 改自内嵌 `Diode:ESD5Zxx`；按 **Vishay Doc 85760** 核对 | `Diode_SMD:D_SOD-123` | `12 V / 500 mW` 稳压管（`1=K, 2=A`），`Q1/Q2/Q3` 栅源钳位 |
| `1N4148W` | `verified-datasheet` | 改自内嵌 `Diode:ESD5Zxx`；引脚按手册摘录核对 | `Diode_SMD:D_SOD-123` | `75 V` 开关二极管（`1=K, 2=A`），保护 `Q6` 发射结 |
| `MMBT3904` | `verified-datasheet` | `tools/build_lib.py` 生成；引脚按多家手册摘录核对 | `Package_TO_SOT_SMD:SOT-23` | NPN，`1=B, 2=E, 3=C`；急停时加快 `Q3` 关断 |
| `SQJ409EP` | `verified-datasheet` | `tools/build_lib.py` 按 **Vishay Doc 77707**（并与 KiCad 10 `Transistor_FET:SQJ409EP` 核对）生成 | `Package_SO:PowerPAK_SO-8L_Single` | `-40 V` `V_DS`、`±20 V` `V_GS`、`-60 A`、`7.0 mΩ @ -10 V`；`1..3=S, 4=G, 5=D` |
| `TPS568230RJER` | `verified-datasheet` | `tools/build_lib.py` 按 **TI `SLVSEY5C`**（并与 KiCad 10 `Regulator_Switching:TPS568230` 核对）生成 | `Package_DFN_QFN:Texas_RJE0020A_VQFN-20-1EP_3x3mm_P0.45mm_EP0.675x0.76mm` | `4.5–18 V / 8 A` 同步 D-CAP3 降压，完整 20 脚 + `21=PAD` |
| `Conn_01x02` | `generic-connector-draft` | `tools/build_lib.py` 自建通用符号 | `AMASS_XT60` / `AMASS_XT30U` / `JST_XH_B2B`（按实例覆写） | 2 针电源/开关连接器（`J1/J2/J5/J6/J8/J10`） |
| `Conn_01x04` | `generic-connector-draft` | 同上 | `JST_PH_B4B-PH-K` / `JST_XH_B4B-XH-A`（按实例覆写） | 4 针连接器：`PH2.0` 带灯电源键（`J4`）、`XH2.54` 双触点急停（`J3`） |
| `Conn_01x03_MountingPin` | `generic-connector-draft` | 同上 | `Connector_JST:JST_GH_BM03B-GHS-TBT_1x03-1MP_P1.25mm_Vertical` | `GH1.25-3P` 含 `MP` 焊耳接地（`J9` / `W07b`） |
| `Conn_01x04_MountingPin` | `generic-connector-draft` | 同上 | `Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical` | `GH1.25-4P` 含 `MP` 焊耳接地（`J7` / `W07`） |

其余标准符号由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Power_H.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布，已在仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md) 登记。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
