# RWC_Core_H 符号库：来源与许可证

> **Summary.** `RWC_Core_H.kicad_sym` holds the 16 project-local schematic symbols actually used by the RWC-H1A Core Board H draft. Because four of them (`74LVC1G74`, `MAX809S`, `+12V`, `SMF15A`) are copied or derived from symbols originating in the KiCad 10 symbol libraries (via `hardware/core-board/`), this file is licensed under **CC BY-SA 4.0** instead of CERN-OHL-W-2.0. Seven symbols are marked **`TBD-PINOUT`** and MUST NOT be used for PCB layout or fabrication until verified against official PDF datasheets.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源 | 说明 |
|---|---|---|---|
| `74LVC1G74` | `verified-core-board-lib` | 复制自 `hardware/core-board/lib/RWC_Core.kicad_sym`（原改自 KiCad 10 `74xGxx:74AUC1G74`） | 未改动图形与引脚 |
| `MAX809S` | `verified-core-board-lib` | 复制自 `hardware/core-board/lib/RWC_Core.kicad_sym`（原改自 KiCad 10 `Power_Supervisor:LM809`） | 未改动图形与引脚 |
| `+12V` | `verified-core-board-lib` | 改自 `hardware/core-board/core-board.kicad_sch` 内嵌 `power:+5V` | 仅改名称与 Value 为 `+12V` |
| `SMF15A` | `TBD-PINOUT` | 改自 `hardware/core-board/core-board.kicad_sch` 内嵌 `Diode:SMF5V0A` | 两脚封装图形复用；下单前核对 15 V TVS 击穿/钳位电压与极性 |
| `TPS2557DRB` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建占位符号 | SON-8 + PowerPAD；布线前按 TI `SLVS845` PDF 逐脚核对 |
| `TPS25982` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建占位符号 | 24 脚 VQFN-RGE 功能占位（14 逻辑脚）；布线前按 TI `SLVSEW5` PDF 替换为完整 24 脚符号并锁定后缀 |
| `TS3USB221DRC` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建占位符号 | VSON-10；布线前按 TI PDF 逐脚核对 |
| `USB2514B` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建占位符号 | 36 脚 SQFN 功能占位（24 逻辑脚）；布线前按 Microchip `DS00001692` PDF 替换为完整 36 脚符号 |
| `SN74LVC1G126` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建占位符号 | SOT-23-5 高有效三态缓冲器；布线前按 TI PDF 核对 |
| `Crystal_24MHz_GND24` | `TBD-PINOUT` | 本目录 `tools/build_lib.py` 自建占位符号 | 4 焊盘 24 MHz 晶振；按实选型号核对焊盘与负载电容 |
| `Conn_01x02` | `generic-connector-draft` | 本目录 `tools/build_lib.py` 自建通用符号 | 2 针顺序连接器（XT30），线序为草案 |
| `Conn_01x03` | `generic-connector-draft` | 同上 | 3 针顺序连接器（GH1.25-3P），线序为草案 |
| `Conn_01x04` | `generic-connector-draft` | 同上 | 4 针顺序连接器（GH1.25-4P），线序为草案 |
| `Conn_01x06` | `generic-connector-draft` | 同上 | 6 针顺序连接器（GH1.25-6P），线序为草案 |
| `Conn_02x03` | `generic-connector-draft` | 同上 | Mini-Fit Jr. 6P 端口电源连接器；PR-001 第 3.1 节未冻结编号 |
| `Conn_01x10_MountingPin` | `generic-connector-draft` | 同上 | GH1.25-10P 端口信号连接器（含安装脚 MP）；编号为草案 |

其余标准符号（`ESP32-S3-WROOM-1`、`TCA9535PWR`、`TCA9546APW`、`TLV62569DBV`、`74LVC1G08`、`74LVC1G97`、`USBLC6-2SC6`、`TPD4E05U06DQA`、`ESD5Zxx`、`SMF5V0A`、`2N7002`、`USB_C_Receptacle_USB2.0_16P`、`Device:R/C/L/Fuse`、`Switch:SW_Push`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad`、`power:+3V3/+5V/GND/PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Core_H.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布，见仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md)。
