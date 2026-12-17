# RWC_Power_H 符号库：来源与许可证

> **Summary.** `RWC_Power_H.kicad_sym` holds the 12 project-local schematic symbols actually used by the RWC-H1A Power Board draft. Because seven of them (`VBAT_PRE`, `+12V_SW`, `+5V_PI`, `+5V_CORE`, `SMF15A`, `D_Schottky_Power`, `D_Zener_12V`) are derived from symbols originating in the KiCad 10 symbol libraries (via `hardware/core-board/`), this file is licensed under **CC BY-SA 4.0** instead of CERN-OHL-W-2.0. Five symbols are marked **`TBD-PINOUT`** (with `Footprint=TBD_VERIFY_BEFORE_LAYOUT`) and MUST NOT be used for PCB layout or fabrication until verified against official PDF datasheets.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源 | 说明 |
|---|---|---|---|
| `VBAT_PRE` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | 急停前总电池母线（9.0–12.6 V，经主开关 `Q2` 与分流器 `R1`） |
| `+12V_SW` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | 急停后受控 12 V 母线（送往 `J5` / `W05`） |
| `+5V_PI` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | 树莓派 5 独立 5 V 降压母线（送往 `J6` / `W06`） |
| `+5V_CORE` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+5V` | 核心板 H 独立 5 V 降压母线（送往 `J8` / `W06b`、`J4.3`、`J10`） |
| `SMF15A` | `TBD-PINOUT` | 改自 `hardware/core-board/` 内嵌 `Diode:SMF5V0A` | 15 V 单向 TVS 占位；下单前按 PDF 核对关断/钳位电压与极性 |
| `D_Schottky_Power` | `TBD-PINOUT` | 改自 `hardware/core-board/` 内嵌 `Diode:ESD5Zxx` | 功率肖特基二极管占位（`1=K, 2=A`，如 `SS34`/`SS54`）；按实选型号核对 `V_RRM`/`I_F`/`V_F` 与封装 |
| `D_Zener_12V` | `TBD-PINOUT` | 改自 `hardware/core-board/` 内嵌 `Diode:ESD5Zxx` | 12 V 栅极钳位稳压管占位（`1=K, 2=A`，如 `BZT52C12`）；按 PDF 核对 `V_Z` 与功率封装 |
| `PMOS_PWR` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建功能占位 | 大电流 P 沟道 MOSFET（`1=S, 2=G, 3=D`，体二极管 `D → S`）；布线前按原厂 PDF 替换为真实封装（如 `PDFN5x6`/`TO-263`） |
| `BUCK_5V_SYNC` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建功能占位 | 9 脚同步降压功能占位（`VIN/EN/COMP/FB/SW/BOOT/PG/GND/EPAD`）；布线前按实选 IC 原厂 PDF 替换 |
| `Conn_01x02` | `generic-connector-draft` | 本目录 `tools/build_lib.py` 自建通用符号 | 2 针顺序连接器（XT60 / XT30 / XH2.54-2P），线序为草案 |
| `Conn_01x03` | `generic-connector-draft` | 同上 | 3 针顺序连接器（GH1.25-3P），线序为草案 |
| `Conn_01x04` | `generic-connector-draft` | 同上 | 4 针顺序连接器（PH2.0-4P / GH1.25-4P），线序为草案 |

其余标准符号（`Device:R/C/L/Fuse`、`Diode:SMF5V0A`、`Diode:ESD5Zxx`、`Transistor_FET:2N7002`、`Sensor_Energy:INA219AxDCN`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad`、`power:+3V3/GND/PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Power_H.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
