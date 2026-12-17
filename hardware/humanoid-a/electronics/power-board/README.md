# RWC-H1A 电源板（最小 KiCad 原理图草案）

> **DRAFT — KiCad ERC NOT RUN (kicad-cli not installed); KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

> **Summary.** Minimal single-sheet KiCad 10 schematic draft (`P-draft-0.1`, A2) for the RealWorldClaw RWC-H1A Power Board: `3S3P 18650` (`83.25 Wh`, `9.0–12.6 V`) input fuse & reverse-polarity protection, common-port charger blocking diode, latching main power switch, `INA219` (`0x45`) total-bus shunt telemetry, physical E-STOP high-side cutoff (`VBAT_PRE → +12V_SW`) keeping `VBAT_IN` and both `5 V` rails alive, dual independent `5 V` synchronous buck placeholders (Pi 5 `≥ 6 A` + Core Board H `≥ 8 A`), active-high `3.3 V` `ESTOP_IN` sense driver, and an optional `DNP` `5 V` rear-exhaust fan header (`J10`). Five project-local symbols (`14` instances) are explicitly marked `TBD-PINOUT` with `Footprint=TBD_VERIFY_BEFORE_LAYOUT`. Licensed under CERN-OHL-W-2.0, except `lib/RWC_Power_H.kicad_sym` (CC BY-SA 4.0; see [`lib/README.md`](lib/README.md)).

最后更新：2026-12-18。全套电路板索引见 [`../README.md`](../README.md)；详细设计、尺寸/损耗估算与首台点亮检查见 [`设计说明.md`](设计说明.md)。

## 连接器总表（对照 `bom/cables.csv` 与 `core-board-h`）

| 位号 | 线束 | 接插件 | 对端 | 引脚定义（草案） |
|---|---|---|---|---|
| `J1` | `W01` | `XT60`（母，板端） | 电池组 `3S3P 18650` | `1: BAT_IN`（9.0–12.6 V），`2: GND` |
| `J2` | `W02` | `XH2.54-2P` | 背部充电座 `DC5521`（12.6 V 2 A） | `1: CHG_IN`，`2: GND`（共口 BMS，关机可充） |
| `J3` | `W03` | `XH2.54-2P` | 急停按钮 `22 mm` 常闭触点 | `1: ESTOP_SW_N`，`2: GND`（闭合=运行，断开=急停） |
| `J4` | `W04` | `PH2.0-4P` | 电源键 `16 mm` 带灯自锁 | `1: PWR_SW_N`，`2: GND`，`3: PWR_LED_A`，`4: GND` |
| `J5` | `W05` | `XT30`（30 A） | 核心板 H `J1`（12 V 主路） | `1: V12_OUT`（`+12V_SW`），`2: GND` |
| `J6` | `W06` | `XT30` | 树莓派 5 USB-C（5 V 5 A） | `1: V5_PI_OUT`（`+5V_PI`），`2: GND` |
| `J7` | `W07` | `GH1.25-4P` | 核心板 H `J2`（主 I²C） | `1: +3V3`，`2: I2C_SDA`，`3: I2C_SCL`，`4: GND` |
| `J8` | `W06b` | `XT30` | 核心板 H `J6`（5 V ~6.7 A） | `1: V5_CORE_OUT`（`+5V_CORE`），`2: GND`（新增位号，待同步入 `cables.csv`） |
| `J9` | `W07b` | `GH1.25-3P` | 核心板 H `J7`（急停与电压信号） | `1: ESTOP_IN`，`2: VBAT_IN`，`3: GND`（新增位号，待同步入 `cables.csv`） |
| `J10` | 可选 `DNP` | `XH2.54-2P` | 预留后背 `5 V` 排气风扇 | `1: +5V_CORE`，`2: GND`（**不贴片，不计入主 BOM**） |

> **XT30 防混插警告**：`J5`（`+12V_SW`）、`J6`（`+5V_PI`）、`J8`（`+5V_CORE`）均为 `XT30`。实物装配必须使用不同颜色/键位标识，严禁将 `12 V` 线束插入 `5 V` 端口（后续改版建议在原理图与线束层更换不同系列/键位接插件）。

## 目录结构

| 路径 | 说明 |
|---|---|
| `power-board.kicad_pro` | KiCad 工程文件（version 1） |
| `power-board.kicad_sch` | 单页 A2 原理图（`version 20260306` / `10.0`）：103 个器件实例（含 10 个测试点、4 个 M3 安装孔）、43 条网络、222 个引脚 |
| `sym-lib-table`、`lib/` | 项目符号库 `RWC_Power_H.kicad_sym`（12 个符号，全部使用，`unused=0`）与来源/许可说明 |
| `tools/` | 仅依赖 Python 3 标准库的确定性生成器（`build.py`、`build_lib.py`、`draw_svg.py`）与独立校验器（`verify_sch.py`），只读复用 `../core-board-h/tools/` 与 `hardware/core-board/` |
| `exports/pinout.csv` | 全部 222 个引脚的展平引脚表（含 `pin_verified` 列，LF 换行） |
| `exports/netlist-draft.csv` | 展平网络表（43 条网络，LF 换行） |
| `exports/bom-draft.csv` | 草案物料表（63 行：88 件贴片/插件 + 1 件 `DNP` `J10` = 89 件；不含 10 个测试点与 4 个安装孔；**未定价，未并入 `hardware/humanoid-a/bom/`**） |
| `exports/block-diagram.svg` | 系统方框图（含顶部未跑 ERC 草案横幅与底部 XT30 防混插警告） |

## 如何运行结构校验与重新生成

不需要安装 KiCad，仅需 Python 3 标准库（所有脚本均设 `sys.dont_write_bytecode = True`，并建议显式加 `-B` 防止生成 `__pycache__`）：

```bash
cd hardware/humanoid-a/electronics/power-board
python3 -B tools/verify_sch.py   # 独立解析 .kicad_sch 并校验（0 错误退出 0）
python3 -B tools/build.py        # 确定性重新生成原理图、CSV 与 SVG
```

`verify_sch.py` 检查 S 表达式平衡、版本头、UUID/位号唯一、本地符号零冗余、零悬空引脚与电源轨防短路、与 `../core-board-h/exports/pinout.csv` 的 **11 针跨板逐脚对照**（`W05` `J5↔J1`、`W06b` `J8↔J6`、`W07` `J7↔J2`、`W07b` `J9↔J7`）、急停断开隔离性（`Q3` 断开时 `+12V_SW`/`J5.1` 与 `VBAT_PRE` 隔离，而 `J9.2` `VBAT_IN` 与 `U2`/`U3` `VIN` 保持连通）、4 工况 `Q2/Q3/Q4/Q5` 逻辑仿真、`Q1/Q2/Q3/D2` 极性、`INA219` `0x45` 地址、`J10` `DNP` 标记及 `TBD-PINOUT` 封装占位。**不能替代 KiCad ERC 或人工原理图评审**。

## 如何在 KiCad 中打开并运行 ERC

请使用 **KiCad 10 或更高版本**（KiCad 8/9 无法打开 `20260306` 格式）：

```bash
kicad-cli sch erc --severity-all --exit-code-violations -o exports/power-board_erc.rpt power-board.kicad_sch
```

在 ERC 归零、全部 5 个 `TBD-PINOUT` 符号与阻容/电感/保险丝值按原厂 PDF 锁定、并完成 PCB 布线与 DRC 之前，**严禁制板、贴片或通电**。
