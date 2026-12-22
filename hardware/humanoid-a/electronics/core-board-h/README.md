# RWC-H1A 核心板 H（KiCad 10 原理图 · ERC 归零）

> **KiCad 10.0.9 ERC PASS (0 errors, 0 warnings; 0 TBD-PINOUT) — Schematic only: NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

> **Summary.** Hierarchical KiCad 10 schematic (`H-draft-0.3`, 9 sheets across 3 `.kicad_sch` files) for the RealWorldClaw RWC-H1A Core Board H, including all 4 H-interface port channels (`P1`–`P4`, matching firmware ports `0`–`3`) and the hardware `DET` hot-plug latch. All 7 formerly `TBD-PINOUT` parts are now locked to verified manufacturer datasheets with full package pinouts (`0 TBD-PINOUT`), and real `kicad-cli 10.0.9 sch erc --severity-all --exit-code-violations` passes with **0 errors and 0 warnings**. This directory remains **schematic-only** (no routed PCB, no Gerber, no PnP, never fabricated or energized). Licensed under CERN-OHL-W-2.0, except `lib/RWC_Core_H.kicad_sym` (CC BY-SA 4.0; see [`lib/README.md`](lib/README.md)).

最后更新：2026-12-22。全套电路板索引见 [`../README.md`](../README.md)；完整设计核算、器件原厂手册对照与首台点亮检查见 [`设计说明.md`](设计说明.md)。

## 端口映射（1 起始页名 vs 0 起始固件口号）

| 原理图实例 | 固件口号 | 位置 | 线束与接插件 | 舵机总线 | USB 集线器通道 | 位号段 |
|---|---|---|---|---|---|---|
| `P1_Port0_Neck` | `0` | 颈口 | `W11` / `J10A` + `J10B` | `BUS_A`（UART1） | `DN1` | `1xx` / `15x` |
| `P2_Port1_RShoulder` | `1` | 右肩口 | `W13` / `J12A` + `J12B` | `BUS_B`（UART2） | `DN2` | `2xx` / `25x` |
| `P3_Port2_LShoulder` | `2` | 左肩口 | `W13` / `J13A` + `J13B` | `BUS_B`（UART2） | `DN3` | `3xx` / `35x` |
| `P4_Port3_Waist` | `3` | 腰口 | `W12` / `J11A` + `J11B` | `BUS_A`（UART1） | `DN4` | `4xx` / `45x` |

> **配对使用**：`H-draft-0.3` 只能配电源板 `P-draft-0.3`。`J7.1` 现为 `ESTOP_OK`（高=松开，低或断线=按下），极性与旧版相反，新旧混用会把急停信号读反；固件也须按新极性读 `GPIO42`。

## 关键已锁定器件（`0 TBD-PINOUT`）

| 位号 | 选定料号（MPN） | 原厂数据手册 | 封装 | 关键参数 / 定值 |
|---|---|---|---|---|
| `U101–U401` | `TPS2557DRBR` | TI `SLVS931` | `VSON-8-1EP`（3×3 mm） | `R*01 = 82.5 kΩ` 1% → `1.20 A` min / `1.35 A` nom / `1.55 A` max |
| `U102–U402` | `TPS259824LNRGER` | TI `SLVSEI3D` | `VQFN-24-2EP`（4×4 mm，Pad 25=`IN`，Pad 26=`GND`） | 固定 `16.9 V` OVLO、锁存断路；`R*02 = 182 Ω` 1%（`8.04 A`）；`C*06 = 2.2 nF`（`~5.2 ms`）；`C*07 = 10 nF`（`~4.67 ms`）；`PG` 经 `U*14`+`Q*02` 门控进 `~FLT` |
| `U107–U407` | `TS3USB221DRCR` | TI `SCDS220` | `Texas_DRC0010J_ThermalVias`（VSON-10 + EPAD） | `S = GND`（1D 通路），`~OE = ~EN_5V_EFF`，`EPAD(11) = GND` |
| `U4` | `USB2514B-AEZC` | Microchip `DS00001692C` | `QFN-36-1EP`（6×6 mm） | 完整 36 脚 + `VSS_EP(37)`；`R10 = 12 kΩ` 1%；`~OCS1..4` 经 `R39 = 10 kΩ` 上拉；`TEST(11) = GND` |
| `U111–U412` | `SN74LVC1G126DBVR` | TI `SCES224` | `SOT-23-5` | 高有效 `OE`，半双工舵机总线收发三态缓冲 |
| `Y1` | `ABM8-24.000MHZ-B2-T` | Abracon `ABM8` | `3225-4Pin` | `24.000 MHz`、`C_L = 18 pF`，负载电容 `C12/C13 = 27 pF` C0G |
| `D1`、`D102–D402` | `SMF15A` | Vishay Doc `85881` | `D_SOD-123F` | `V_RWM = 15 V`、`V_BR = 16.7–18.5 V`、`V_C = 24.4 V` |

## 目录结构

| 路径 | 说明 |
|---|---|
| `core-board-h.kicad_pro` | KiCad 工程文件（version 1） |
| `core-board-h.kicad_sch` | 第 1 页（A2）：电源入口（`W05`/`W06b`）、3.3 V 降压、原生 USB-C、UART0、`USB2514B-AEZC`、MCU、`TCA9535`、`TCA9546A`、复位门、机身接口及 `P1`–`P4` 4 个子页实例 |
| `port_channel.kicad_sch` | 第 2–5 页（A3）：单口通道（`TPS2557DRBR`、`TPS259824LNRGER`、`U14`/`Q02` `PG → ~FLT` 故障门控、使能门控、线或 `~FLT`、`DET`/预断前端、`TS3USB221DRCR`、`1 Ω \|\| 100 nF` USB 地隔离、半双工舵机缓冲、单线 ID、I²C 上拉与 ESD、Mini-Fit 6P + GH1.25-10P） |
| `det_latch.kicad_sch` | 第 6–9 页（A4）：`DET` 硬件热插拔锁存（`U51`–`U54`：`74LVC1G97` ×2、`74LVC1G74`、`74LVC1G08`） |
| `sym-lib-table`、`fp-lib-table`、`lib/` | 项目符号库 `RWC_Core_H.kicad_sym`（16 个符号，`0 TBD-PINOUT`）与 `RWC_Core_H.pretty/`（`TPS25982` 2-EP 封装，CERN-OHL-W-2.0）及许可说明 |
| `tools/` | 仅依赖 Python 标准库的确定性生成器（`build.py`）与独立结构校验器（`verify_sch.py`） |
| `exports/pinout.csv` | 全部 443 个实例、1,483 脚的展平引脚表（`0 TBD-PINOUT`，LF 换行） |
| `exports/netlist-draft.csv` | 展平网络表（236 条网络，LF 换行） |
| `exports/bom-draft.csv` | 草案物料表（74 行、420 件；不含 19 个测试点与 4 个安装孔；**未定价，未并入 `hardware/humanoid-a/bom/`**） |
| `exports/block-diagram.svg` | 系统方框图（含顶部 ERC PASS / 仅原理图横幅） |
| `exports/det-latch.svg` | `DET` 硬件锁存门级电路、9 阶段时序图与 12 行真值表 |

## 如何运行结构校验、KiCad ERC 与重新生成

纯 Python 3 标准库即可运行静态校验与重建（不依赖 KiCad）：

```bash
cd hardware/humanoid-a/electronics/core-board-h
python3 -B tools/verify_sch.py   # 独立解析 .kicad_sch 并校验（0 错误退出 0）
python3 -B tools/build.py        # 确定性重新生成全部原理图、CSV 与 SVG
```

使用 **KiCad 10 或更高版本**（KiCad 8/9 无法直接打开 `20260306` 格式）运行实机 ERC：

```bash
kicad-cli sch erc --severity-all --exit-code-violations core-board-h.kicad_sch
# 或通过总控脚本一键校验：
python3 -B hardware/humanoid-a/electronics/verify_all.py --erc --erc-boards core-board-h
```

当前实测结果（KiCad `10.0.9`）：**`0 errors, 0 warnings`**，`verify_sch.py` **`0 errors`**（另保留 4 条 ESP32-S3 启动配置脚人工提醒：`GPIO0`/`3`/`45`/`46`），门级 `DET` 锁存 + `TPS25982 PG` 门控 `15 × 4` 场景与复位门 8 种输入组合全部通过。**本目录仍无 PCB 布线、无 Gerber、无 PnP；在完成 PCB 布线、核对 `TPS25982` 2-EP 焊盘/钢网尺寸并跑通 PCB DRC 之前，严禁制板、贴片或通电。**
