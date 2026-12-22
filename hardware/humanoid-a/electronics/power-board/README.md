# RWC-H1A 电源板（KiCad 10 原理图 · ERC 归零）

> **KiCad 10.0.9 ERC PASS (0 errors, 0 warnings; 0 TBD-PINOUT) — KiCad 10+ required; Schematic only: NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

> **Summary.** Single-sheet KiCad 10 schematic (`P-draft-0.3`, A2) for the RealWorldClaw RWC-H1A Power Board: `3S3P 18650` (`83.25 Wh`, `9.0–12.6 V`) input fuse & reverse-polarity protection (`SQJ409EP`), common-port charger blocking diode (`SS54`), latching main power switch (`SQJ409EP`), `INA219` (`0x45`) total-bus shunt telemetry, physical E-STOP high-side cutoff (`SQJ409EP`, `VBAT_PRE → +12V_SW`) keeping `VBAT_IN` and both `5 V` rails alive, dual independent `5 V / 8 A` synchronous bucks (`TPS568230RJER` ×2, `600 kHz` FCCM, `5.00 V` output), a second E-STOP contact circuit with a `3.3 V` `ESTOP_OK` output (high = released; low = pressed, open wire or no supply), and an optional `DNP` `5 V` rear-exhaust fan header (`J10`). All 5 formerly `TBD-PINOUT` symbols (`14` instances) are locked to verified manufacturer datasheets (`0 TBD-PINOUT`), and real `kicad-cli 10.0.9 sch erc --severity-all --exit-code-violations` passes with **0 errors and 0 warnings**. This directory remains **schematic-only** (no routed PCB, no Gerber, no PnP, never fabricated or energized). Licensed under CERN-OHL-W-2.0, except `lib/RWC_Power_H.kicad_sym` (CC BY-SA 4.0; see [`lib/README.md`](lib/README.md)).

最后更新：2026-12-22。全套电路板索引见 [`../README.md`](../README.md)；完整设计核算、原厂数据手册对照、温升估算与首台点亮检查见 [`设计说明.md`](设计说明.md)。

## 关键已锁定器件（`0 TBD-PINOUT`）

| 位号 | 选定料号（MPN） | 原厂数据手册 | 封装 | 关键参数 / 定值 |
|---|---|---|---|---|
| `U2`、`U3` | `TPS568230RJER` | TI `SLVSEY5C` | `Texas_RJE0020A_VQFN-20-1EP`（3×3 mm） | `4.5–18 V`、`8 A` 同步 D-CAP3 降压；`220 kΩ / 30 kΩ` 1% → `5.00 V`；`MODE = 75 kΩ / 51 kΩ` 1% → `600 kHz` FCCM；`EN = 100 kΩ / 15 kΩ` 1% → UVLO `10.04 / 8.51 V`；`L1/L2 = 2.2 µH`（`SRP1038C-2R2M`） |
| `Q1`、`Q2`、`Q3` | `SQJ409EP` | Vishay Doc `77707` | `PowerPAK_SO-8L_Single`（`1..3=S, 4=G, 5=D`） | `-40 V` `V_DS`、**`±20 V` `V_GS`**（安全适配 3S `12.6 V` + 12 V 稳压管）、`-60 A`、`7.0 mΩ @ -10 V` |
| `D2`、`D5` | `SS54` | Vishay Doc `88885` | `D_SMC`（DO-214AB） | `40 V / 5 A` 功率肖特基（`1=K, 2=A`），充电防倒灌与 `+12V_SW` 感性续流 |
| `D3`、`D10`、`D11` | `BZT52C12` | Vishay Doc `85760` | `D_SOD-123` | `12 V / 500 mW` 稳压管（`1=K, 2=A`），钳位 `Q1/Q2/Q3` `|V_GS| ≤ 12 V` |
| `Q6`、`D16` | `MMBT3904`、`1N4148W` | 引脚按手册摘录核对，未看全文 | `SOT-23`（`1=B, 2=E, 3=C`）、`D_SOD-123`（`1=K, 2=A`） | 急停时让 `Q3` 快速关断；与 `R33 = 330 kΩ` 配合，松开时慢速导通 |
| `D1`、`D4`、`D9`、`D14`、`D15` | `SMF15A` | Vishay Doc `85881` | `D_SOD-123F` | `V_RWM = 15 V`、`V_BR = 16.7–18.5 V`、`V_C = 24.4 V` |

## 连接器总表（对照 `bom/cables.csv` 与 `core-board-h`）

| 位号 | 线束 | 接插件 | 对端 | 引脚定义（草案） |
|---|---|---|---|---|
| `J1` | `W01` | `XT60`（母，板端） | 电池组 `3S3P 18650` | `1: BAT_IN`（9.0–12.6 V），`2: GND` |
| `J2` | `W02` | `XH2.54-2P` | 背部充电座 `DC5521`（12.6 V 2 A） | `1: CHG_IN`，`2: GND`（共口 BMS，关机可充） |
| `J3` | `W03` | `XH2.54-4P` | 急停按钮 `XB4BS8444`（`22 mm`，2 组常闭触点，强制断开型，最小负载须 ≤ `9 V / 1 mA`） | `1: ESTOP_SW_N`，`2: GND`（触点 1，控制 `Q3`）；`3: ES2_FEED`，`4: ES2_LINE`（触点 2，产生 `ESTOP_OK`）。闭合=运行，断开=急停 |
| `J4` | `W04` | `PH2.0-4P` | 电源键 `16 mm` 带灯自锁 | `1: PWR_SW_N`，`2: GND`，`3: PWR_LED_A`，`4: GND` |
| `J5` | `W05` | `XT30`（30 A） | 核心板 H `J1`（12 V 主路） | `1: V12_OUT`（`+12V_SW`），`2: GND` |
| `J6` | `W06` | `XT30` | 树莓派 5 USB-C（5 V 5 A） | `1: V5_PI_OUT`（`+5V_PI`），`2: GND` |
| `J7` | `W07` | `GH1.25-4P`（含 `MP`） | 核心板 H `J2`（主 I²C） | `1: +3V3`，`2: I2C_SDA`，`3: I2C_SCL`，`4: GND`，`MP: GND` |
| `J8` | `W06b` | `XT30` | 核心板 H `J6`（5 V ~6.7 A） | `1: V5_CORE_OUT`（`+5V_CORE`），`2: GND` |
| `J9` | `W07b` | `GH1.25-3P`（含 `MP`） | 核心板 H `J7`（急停与电压信号） | `1: ESTOP_OK`（高=松开，低=按下），`2: VBAT_IN`，`3: GND`，`MP: GND` |
| `J10` | 可选 `DNP` | `XH2.54-2P` | 预留后背 `5 V` 排气风扇 | `1: +5V_CORE`，`2: GND`（**不贴片，不计入主 BOM**） |

> **XT30 防混插警告**：`J5`（`+12V_SW`）、`J6`（`+5V_PI`）、`J8`（`+5V_CORE`）均为 `XT30`。实物装配必须使用不同颜色/键位标识，严禁将 `12 V` 线束插入 `5 V` 端口。

> **配对使用**：`P-draft-0.3` 只能配核心板 H `H-draft-0.3`。`J9.1` 的极性与 `P-draft-0.2` / `H-draft-0.2` 相反，新旧混用会把急停信号读反。

## 目录结构

| 路径 | 说明 |
|---|---|
| `power-board.kicad_pro` | KiCad 工程文件（version 1） |
| `power-board.kicad_sch` | 单页 A2 原理图（`version 20260306` / `10.0`）：**112** 个器件实例（含 10 个测试点、4 个 M3 安装孔）、**47** 条网络、**275** 个引脚、`0 TBD-PINOUT` |
| `sym-lib-table`、`lib/` | 项目符号库 `RWC_Power_H.kicad_sym`（15 个符号，全部使用，`unused=0`）与来源/许可说明 |
| `tools/` | 仅依赖 Python 3 标准库的确定性生成器（`build.py`、`build_lib.py`、`draw_svg.py`）、独立校验器（`verify_sch.py`）与 `Q3` 开关发热计算（`q3_switching.py`） |
| `exports/pinout.csv` | 全部 275 个引脚的展平引脚表（`0 TBD-PINOUT`，LF 换行） |
| `exports/netlist-draft.csv` | 展平网络表（47 条网络，LF 换行） |
| `exports/bom-draft.csv` | 草案物料表（71 行：97 件贴片/插件 + 1 件 `DNP` `J10` = 98 件；不含 10 个测试点与 4 个安装孔；**未定价，未并入 `hardware/humanoid-a/bom/`**） |
| `exports/block-diagram.svg` | 系统方框图（含顶部 ERC PASS / 仅原理图横幅与底部 XT30 防混插警告） |

## 如何运行结构校验、KiCad ERC 与重新生成

纯 Python 3 标准库即可运行静态校验与重建（不依赖 KiCad）：

```bash
cd hardware/humanoid-a/electronics/power-board
python3 -B tools/verify_sch.py   # 独立解析 .kicad_sch 并校验（0 错误 0 警告退出 0）
python3 -B tools/build.py        # 确定性重新生成原理图、CSV 与 SVG
```

使用 **KiCad 10 或更高版本**（KiCad 8/9 无法打开 `20260306` 格式）运行实机 ERC：

```bash
kicad-cli sch erc --severity-all --exit-code-violations power-board.kicad_sch
# 或通过总控脚本一键校验：
python3 -B hardware/humanoid-a/electronics/verify_all.py --erc --erc-boards power-board
```

当前实测结果（KiCad `10.0.9`）：**`0 errors, 0 warnings`**，`verify_sch.py` **`0 errors, 0 warnings`**（含 11 针跨板逐脚核对、21 种急停工况和 30 种单个元件故障、`J3` 全部两线短接的直流仿真，均在 `12.6 V` 与 `9.0 V` 下计算）。**本目录仍无 PCB 布线、无 Gerber、无 PnP；在完成 PCB 布线与 DRC 之前，严禁制板、贴片或通电。**
