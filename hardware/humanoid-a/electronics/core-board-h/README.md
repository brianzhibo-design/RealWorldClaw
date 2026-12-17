# RWC-H1A 核心板 H（最小 KiCad 原理图草案）

> **DRAFT — KiCad ERC NOT RUN (kicad-cli not installed); NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

> **Summary.** Minimal hierarchical KiCad 10 schematic draft (`H-draft-0.1`, 9 sheets across 3 `.kicad_sch` files) for the RealWorldClaw RWC-H1A Core Board H, including the 4 H-interface port channels (`P1`–`P4`, matching firmware ports `0`–`3`) and the hardware `DET` hot-plug latch. Seven custom/placeholder IC symbols are explicitly marked `TBD-PINOUT` and have **not** been verified against primary PDF datasheets. All other RWC-H1A custom PCBs (power board, A/B port boards, head, arm, gripper, base, V1, T1, G1 boards) remain **un-drawn**. Licensed under CERN-OHL-W-2.0, except `lib/RWC_Core_H.kicad_sym` (CC BY-SA 4.0; see [`lib/README.md`](lib/README.md)).

最后更新：2026-12-18。

## 是什么

**核心板 H**（H Core）是 RWC-H1A 躯干内的 4 口接口管理与保护板，主控为 `ESP32-S3-WROOM-1-N8`，经原生 USB（`/dev/rwc-core`）连接树莓派 5。本草案把接口与通信协议（[`RWC-H1A-PR-001_接口与通信协议.md`](../../../../software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md)）和板级引脚头文件（[`board_h1a.hpp`](../../../../software/humanoid-a/firmware/h-core/board/board_h1a.hpp)）落到可检查的层次化原理图，并补齐硬件 `DET` / 预断热插拔锁存电路。

详细设计说明、与协议/固件/线束表的差异、器件待核项和首台点亮检查见 [`设计说明.md`](设计说明.md)。

## 端口映射（1 起始页名 vs 0 起始固件口号）

| 原理图实例 | 固件口号 | 位置 | 线束与接插件 | 舵机总线 | USB 集线器通道 | 位号段 |
|---|---|---|---|---|---|---|
| `P1_Port0_Neck` | `0` | 颈口 | `W11` / `J10A` + `J10B` | `BUS_A`（UART1） | `DN1` | `1xx` / `15x` |
| `P2_Port1_RShoulder` | `1` | 右肩口 | `W13` / `J12A` + `J12B` | `BUS_B`（UART2） | `DN2` | `2xx` / `25x` |
| `P3_Port2_LShoulder` | `2` | 左肩口 | `W13` / `J13A` + `J13B` | `BUS_B`（UART2） | `DN3` | `3xx` / `35x` |
| `P4_Port3_Waist` | `3` | 腰口 | `W12` / `J11A` + `J11B` | `BUS_A`（UART1） | `DN4` | `4xx` / `45x` |

## 整机电路板范围表

本仓库内 **仅** 核心板 H 有此 KiCad 原理图草案；其余 RWC-H1A 自研电路板仍为**未绘制**：

| 电路板 | 整机/选配 | 当前状态 |
|---|---|---|
| 核心板 H（本目录） | 整机 ×1 | **KiCad 原理图草案**（未跑 KiCad ERC，含 `TBD-PINOUT` 占位，无 PCB/Gerber/PnP） |
| 电源板（保险丝、急停 MOS、5 V 12 A 降压、电流采样） | 整机 ×1 | 未绘制 |
| A 面口板（4 层 2 oz 沉金） | 整机 ×6 | 未绘制 |
| B 面三件套（焊盘板、电源焊盘板、凸边板） | 整机 ×6 套 | 未绘制 |
| 头部板（含 USB 集线器与 `DS28E07`） | 整机 ×1 | 未绘制 |
| 臂板（含腕口 eFuse、`TCA9534`、USB 集线器、`DS28E07`） | 整机 ×2 | 未绘制 |
| 夹爪板（P1，`NAU7802`、`DS28E07`） | 整机 ×2 | 未绘制 |
| 底盘板 A（四路并联总线、IMU、`DS28E07`） | 整机 ×1 | 未绘制 |
| V1 吸盘手控制板 | 选配 ×1 | 未绘制 |
| T1 触控笔识别小板 | 选配 ×1 | 未绘制 |
| G1 通用腕座识别小板 | 选配 ×1 | 未绘制 |

## 目录结构

| 路径 | 说明 |
|---|---|
| `core-board-h.kicad_pro` | KiCad 工程文件（version 1） |
| `core-board-h.kicad_sch` | 第 1 页（A2）：电源入口、3.3 V 降压、原生 USB-C、UART0、USB2514B、MCU、`TCA9535`、`TCA9546A`、复位门、机身接口及 `P1`–`P4` 4 个子页实例 |
| `port_channel.kicad_sch` | 第 2–5 页（A3）：单口通道（`TPS2557`、`TPS25982`、使能门控、线或 `~FLT`、`DET`/预断前端、`TS3USB221`、`1 Ω \|\| 100 nF` USB 地隔离、半双工舵机缓冲、单线 ID、I²C 上拉与 ESD、Mini-Fit 6P + GH1.25-10P） |
| `det_latch.kicad_sch` | 第 6–9 页（A4）：`DET` 硬件热插拔锁存（`U51`–`U54`：`74LVC1G97` ×2、`74LVC1G74`、`74LVC1G08`） |
| `sym-lib-table`、`lib/` | 项目符号库 `RWC_Core_H.kicad_sym`（仅含实际用到的 16 个符号）与来源/许可说明 |
| `tools/` | 仅依赖 Python 标准库的确定性生成器（`build.py`）与独立结构校验器（`verify_sch.py`） |
| `exports/pinout.csv` | 全部 416 个实例、1,339 脚的展平引脚表（含 `pin_verified` 列，LF 换行） |
| `exports/netlist-draft.csv` | 展平网络表（223 条网络，LF 换行） |
| `exports/bom-draft.csv` | 草案物料表（66 行、393 件；不含 19 个测试点与 4 个安装孔；**未定价，未并入 `hardware/humanoid-a/bom/`**） |
| `exports/block-diagram.svg` | 系统方框图（含顶部未跑 ERC 草案横幅） |
| `exports/det-latch.svg` | `DET` 硬件锁存门级电路、9 阶段时序图与 11 行真值表 |

## 如何运行结构校验与重新生成

不需要安装 KiCad，仅需 Python 3 标准库（脚本只读复用 `hardware/core-board/` 内的内嵌标准符号）：

```bash
cd hardware/humanoid-a/electronics/core-board-h
python3 -B tools/verify_sch.py   # 独立解析 .kicad_sch 并校验（0 错误退出 0）
python3 -B tools/build.py        # 确定性重新生成全部原理图、CSV 与 SVG
```

如将本目录移出仓库单独运行 `build.py`，请通过环境变量 `CORE_BOARD_DIR` 指向 `hardware/core-board/`。请勿手改 `.kicad_sch`，改完脚本后重新运行 `build.py` 与 `verify_sch.py`。

`verify_sch.py` 仅做脚本级静态结构校验（S 表达式平衡、版本头、UUID 唯一、展平位号唯一、层次页脚与子页 `hierarchical_label` 一一匹配、标签连通引脚数 ≥ 2、电源轨驱动与防短路、与 `board_h1a.hpp`/`hal_esp32.cpp`/`PR-001` 的 GPIO 1:1 核对（含已实现的 `PIN_LATCH_RST`/`GPIO2` 与 `PIN_SYS_ARM`/`GPIO48`）、从展平网表直接提取的 `DET` 锁存 11 场景门级仿真、`exports/*.csv` 一致性），当前应输出 `0 errors` 与 4 条 ESP32-S3 启动脚提醒警告（`GPIO0`/`3`/`45`/`46`），**不能替代 KiCad ERC、ESP-IDF 编译或人工原理图评审**。

## 如何在 KiCad 中打开并运行 ERC

本目录为与仓库 `hardware/core-board/` 保持一致，采用 **KiCad 10** 文件格式（原理图 `version 20260306` / `generator_version 10.0`，符号库 `version 20251024`，`sym-lib-table` `version 7`）。请注意：**KiCad 8/9 无法直接打开 `20260306` 格式文件**，请使用 **KiCad 10 或更高版本**：

1. 在 KiCad 10 中打开 `core-board-h.kicad_pro`，进入原理图编辑器（`eeschema`）。
2. 检查并替换全部标有 `TBD-PINOUT` 的 7 个符号与 `TBD_VERIFY_BEFORE_LAYOUT` 封装（参见 [`lib/README.md`](lib/README.md) 与 `设计说明.md`）。
3. 执行 **Inspect → Electrical Rules Checker**，或运行命令行：

```bash
kicad-cli sch erc --severity-all --exit-code-violations -o exports/core-board-h_erc.rpt core-board-h.kicad_sch
```

在 ERC 归零、全部 `TBD-PINOUT` / `TBD-*` 阻容值与封装锁定、且完成 PCB 布线与 DRC 之前，**严禁制板、贴片或通电**。
