# RWC-H1A 自研电路板索引

> **DRAFT — KiCad ERC NOT RUN (kicad-cli not installed); KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

本目录集中存放 RWC-H1A（人形机器人 A 工程版）的自研电路板原理图草案。所有已绘制草案均采用 **KiCad 10** 格式（`version 20260306` / `generator_version 10.0`，KiCad 8/9 无法直接打开），**尚未运行 KiCad ERC，含 `TBD-PINOUT` 占位符号，无 PCB/Gerber/PnP，从未制板或通电**。

## 整机电路板状态表

| 电路板 | 整机/选配 | 目录 | 当前状态 | 备注 |
|---|---|---|---|---|
| **核心板 H**（H Core） | 整机 ×1 | [`core-board-h/`](core-board-h/README.md) | **KiCad 10 原理图草案**（`H-draft-0.1`，9 页层次图） | 4 口通道 + `DET` 硬件锁存；未跑 ERC，7 个 `TBD-PINOUT`（27 实例）；`GPIO2`/`GPIO48` 驱动已入固件（未上板） |
| **电源板**（Power Board） | 整机 ×1 | [`power-board/`](power-board/README.md) | **KiCad 10 原理图草案**（`P-draft-0.1`，单页 A2） | `3S3P 18650` 输入防反接、急停高边切断、`INA219` `0x45`、双路独立 `5 V` 降压、可选 `J10` `DNP` 风扇；未跑 ERC，5 个 `TBD-PINOUT`（14 实例） |
| A 面口板（4 层 2 oz 沉金） | 整机 ×6 | — | 未绘制 | 15 针 H 型接口主机侧（含 10 针与电源焊盘）；线序待与核心板 H 一并冻结 |
| B 面三件套（焊盘板、电源焊盘板、凸边板） | 整机 ×6 套 | — | 未绘制 | 15 针 H 型接口模块侧 |
| 头部板 | 整机 ×1 | — | 未绘制 | USB 集线器、音频/摄像头与 `DS28E07` 识别芯片 |
| 臂板 | 整机 ×2 | — | 未绘制 | 腕口 eFuse、`TCA9534`（`0x20`，P0 5 V / P4 12 V）、USB 集线器、`DS28E07` |
| 底盘板 A | 整机 ×1 | — | 未绘制 | 四路并联轮舵机总线、IMU、`DS28E07` |
| 夹爪板（P1） | 整机 ×2 | — | 未绘制 | `NAU7802` 称重 ADC、`DS28E07` |
| V1 吸盘手控制板 | 选配 ×1 | — | 未绘制 | 智能模块（I²C `0x40`）、气泵/电磁阀驱动、`DS28E07` |
| T1 触控笔无源识别小板 | 选配 ×1 | — | 未绘制 | 仅 `DS28E07` 识别芯片（无供电） |
| G1 通用腕座无源识别小板 | 选配 ×1 | — | 未绘制 | 仅 `DS28E07` 识别芯片（无供电） |

## 跨板互连参考（已核对草案）

- 核心板 H 与电源板之间共 4 根直连线束，均已由 `power-board/tools/verify_sch.py` 对照 `core-board-h/exports/pinout.csv` 逐脚校验：
  - `W05`（12 V 受控，`XT30`）：`power-board J5` ↔ `core-board-h J1`
  - `W06b`（5 V 核心板，`XT30`）：`power-board J8` ↔ `core-board-h J6`（**新增位号，注意与 `W05` 12 V `XT30` 防呆**）
  - `W07`（主 I²C，`GH1.25-4P`）：`power-board J7` ↔ `core-board-h J2`（`1:+3V3, 2:I2C_SDA, 3:I2C_SCL, 4:GND`）
  - `W07b`（急停与急停前电压，`GH1.25-3P`）：`power-board J9` ↔ `core-board-h J7`（`1:ESTOP_IN, 2:VBAT_IN, 3:GND`）

## 许可证

本目录下 `.kicad_sch`、脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布；派生自 KiCad 符号库的 `core-board-h/lib/RWC_Core_H.kicad_sym` 与 `power-board/lib/RWC_Power_H.kicad_sym` 按 **CC BY-SA 4.0** 发布。详见仓库根目录 [`../../../LICENSING.md`](../../../LICENSING.md)。
