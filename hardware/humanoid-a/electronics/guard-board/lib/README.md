# RWC_Guard 符号库与封装：来源与许可证

> **Summary.** `RWC_Guard.kicad_sym` holds the 25 project-local schematic symbols used by the RWC-H1A guard board (`G-draft-0.1`, `0 TBD-PINOUT`, KiCad `10.0.9` ERC `0 errors, 0 warnings`). Its eight supply symbols are derived from KiCad 10 symbols (via `hardware/core-board/`), so the whole file is licensed under **CC BY-SA 4.0** instead of CERN-OHL-W-2.0. The four footprints in `RWC_Guard.pretty/` are original work under CERN-OHL-W-2.0. Schematic only — NO PCB layout, NO Gerber, NO PnP.

## 符号清单与核对状态

| 符号 | `pin_verified` | 来源与核对依据 | 封装 |
|---|---|---|---|
| `VL53L5CX` | `verified-datasheet` | 自画。16 脚加散热焊盘逐个对过 ST `DS13754` Rev 2（2021-08）表 3 | `RWC_Guard:ST_VL53L5CX_LGA-16_6.4x3.0mm`（按手册图 32 的焊盘图） |
| `VL53L4CD` | `verified-datasheet` | 自画。12 脚逐个对过 ST `DS13812` Rev 8（2024-07）表 2 | `RWC_Guard:ST_VL53L4CD_LGA-12_4.4x2.4mm`（按手册图 19） |
| `RP2040` | `verified-kicad-lib` | 自画。57 脚的编号、名称和 KiCad 10 官方库 `MCU_RaspberryPi:RP2040` 相同 | `QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm` |
| `TCA9548APWR` | `verified-kicad-lib` | 自画。24 脚和官方库 `TCA9548APWR` 相同 | `TSSOP-24_4.4x7.8mm_P0.65mm` |
| `W25Q32JVSS` | `verified-kicad-lib` | 自画。8 脚和官方库 `W25Q32JVSS` 相同 | `SOIC-8_5.3x5.3mm_P1.27mm` |
| `AO3401A` | `verified-kicad-lib` | 自画。`1=G, 2=S, 3=D`，和官方库相同 | `SOT-23` |
| `Crystal_12MHz_GND24`、`LED`、`R_Pack04` | `verified-kicad-lib` | 自画。引脚和官方库同类符号相同 | `Crystal_SMD_3225-4Pin`、`LED_0603`、`R_Array_Convex_4x0402` |
| `+3V3_C`、`+3V3_E`、`RING_3V3`、`TOF_3V3`、`EDGE_3V3` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:+3V3` | — |
| `RING_GND`、`TOF_GND`、`EDGE_GND` | `verified-core-board-lib` | 改自 `hardware/core-board/` 内嵌 `power:GND` | — |
| `Conn_01x04/01x06/01x07/01x08_MountingPin` | `generic-connector-draft` | 自画通用符号 | `JST_GH_BM04B/BM06B/BM07B/BM08B-GHS-TBT`（带 `MP` 焊片） |
| `WirePads_01x04`、`WirePads_01x05` | `generic-connector-draft` | 自画，小板上的焊线盘 | `RWC_Guard:WirePad_1x04/1x05_P2.00mm` |
| `WireJoint_01x02` | `generic-connector-draft` | 自画，轮舱里的焊点，不是板上器件 | — |
| `SW_Bumper_NC` | `part-not-selected` | 自画，常闭微动开关，**型号未选** | — |

说明：

- “官方库”指 KiCad 10.0.9 自带的符号库。`RP2040`、`TCA9548A` 只对了官方库，没有再逐脚对原厂手册。
- 两只测距传感器不在 KiCad 库里。手册内容来自公开仓库里的 ST 原版 PDF 副本（[`VL53L5CX`](https://github.com/mmubeen-6/VL53L5CX-Linux-driver)、[`VL53L4CD`](https://github.com/CoreMaker-lab/VL53L4CD)）；ST 官网的 `DS13754` 已有更新的版本，本次没有取到，**画板前要对一遍最新版**。
- 封装 `ST_VL53L5CX_LGA-16_6.4x3.0mm` 没画 `A1` 焊盘的小缺角（手册有）。贴片前要拿实物比对方向。

其余标准符号（`Device:R/C/L`、`Diode:SMF5V0A`、`Power_Protection:TPD4E05U06DQA`、`Regulator_Switching:TLV62569DBV`、`Switch:SW_Push`、`Connector:TestPoint`、`Mechanical:MountingHole_Pad`、`power:+3V3/+5V/GND/PWR_FLAG`）由 `tools/build.py` 只读提取自 `hardware/core-board/*.kicad_sch` 的内嵌 `lib_symbols`。

## 许可证

- KiCad 符号库原作者为 KiCad Libraries 贡献者（<https://gitlab.com/kicad/libraries/kicad-symbols>），采用 **CC BY-SA 4.0**（<https://creativecommons.org/licenses/by-sa/4.0/legalcode>）并附带设计文件例外（<https://www.kicad.org/libraries/license/>）。原作者不对这些符号提供担保。
- 因此 `RWC_Guard.kicad_sym` 整文件按 **CC BY-SA 4.0** 发布，已在仓库根目录 [`LICENSING.md`](../../../../../LICENSING.md) 登记。
- `RWC_Guard.pretty/` 里的 4 个封装是原创，按 **CERN-OHL-W-2.0** 发布。
- 本目录中的 `.kicad_sch`（适用上述设计文件例外）、生成/校验脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布。
