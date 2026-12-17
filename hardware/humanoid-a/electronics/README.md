# RWC-H1A 自研电路板索引

> **DRAFT — KiCad ERC NOT RUN (kicad-cli not installed); KiCad 10+ required; NO PCB layout, NO Gerber, NO PnP; DO NOT manufacture or energize.**

本目录集中存放 RWC-H1A（人形机器人 A 工程版）的自研电路板原理图草案。所有已绘制草案均采用 **KiCad 10** 格式（`version 20260306` / `generator_version 10.0`，KiCad 8/9 无法直接打开），**尚未运行 KiCad ERC，含 `TBD-PINOUT` 占位符号，无 PCB/Gerber/PnP，从未制板或通电**。

## 整机电路板状态表

| 电路板 | 整机/选配 | 目录 | 当前状态 | 备注 |
|---|---|---|---|---|
| **核心板 H**（H Core） | 整机 ×1 | [`core-board-h/`](core-board-h/README.md) | **KiCad 10 原理图草案**（`H-draft-0.1`，9 页层次图） | 4 口通道 + `DET` 硬件锁存；未跑 ERC，7 个 `TBD-PINOUT`（27 实例）；`GPIO2`/`GPIO48` 驱动已入固件（未上板） |
| **电源板**（Power Board） | 整机 ×1 | [`power-board/`](power-board/README.md) | **KiCad 10 原理图草案**（`P-draft-0.1`，单页 A2） | `3S3P 18650` 输入防反接、急停高边切断、`INA219` `0x45`、双路独立 `5 V` 降压、可选 `J10` `DNP` 风扇；未跑 ERC，5 个 `TBD-PINOUT`（14 实例） |
| A 面口板（4 层 2 oz 沉金） | 整机 ×6（+4 备） | [`port-boards-ab/`](port-boards-ab/README.md) | **KiCad 10 原理图草案**（`AB-draft-0.1`，第 2 页） | 15 针 H 型接口主机侧（含 `P07` 预断微动、`PA1` 顶针、悬空止位柱）；1–15 脚位为临时草案；**首台打样最高优先级** |
| B 面三件套（焊盘板、电源焊盘板、凸边板） | 整机 ×6 套 | [`port-boards-ab/`](port-boards-ab/README.md) | **KiCad 10 原理图草案**（`AB-draft-0.1`，第 3 页） | 1.0 mm 信号 + 1.6 mm 2 oz 电源 + 0.4 mm 凸边（0 网络）；`DET` 直接地；含可选 `DNP` `DS28E07`；5 个 `TBD-PINOUT`（6 实例，含 A/B 合集） |
| **头部板**（Head Board） | 整机 ×1 | [`head-board/`](head-board/README.md) | **KiCad 10 原理图草案**（`HD-draft-0.1`，单页 A2） | `50×40 mm`（`F30`）；`USB2514B`（`DN1=OV2735`、`DN2=LCD-2.8`、`DN3=USB TO AUDIO`）、`S7/S8` 总线、`DS28E07`；未跑 ERC，4 个 `TBD-PINOUT`（4 实例） |
| **臂板**（Arm Board） | 整机 ×2 | [`arm-board/`](arm-board/README.md) | **KiCad 10 原理图草案**（`A-draft-0.1`，单页 A2） | `30×56 mm`（冻结 `F32` `48.0 mm` 孔距）；腕口 `TPS25982`（4 A）/`TPS2557`（1.2 A）/`TS3USB221`、组合预断门控、`TCA9534`（`0x20`）、`USB2514B`（`DN1=OV2735`）、`DS28E07`；未跑 ERC，8 个 `TBD-PINOUT`（9 实例） |
| 底盘板 A | 整机 ×1 | — | 未绘制 | 四路并联轮舵机总线、IMU、`DS28E07` |
| 夹爪板（P1） | 整机 ×2 | — | 未绘制 | `NAU7802` 称重 ADC、`DS28E07` |
| V1 吸盘手控制板 | 选配 ×1 | — | 未绘制 | 智能模块（I²C `0x40`）、气泵/电磁阀驱动、`DS28E07` |
| T1 触控笔无源识别小板 | 选配 ×1 | — | 未绘制 | 仅 `DS28E07` 识别芯片（无供电） |
| G1 通用腕座无源识别小板 | 选配 ×1 | — | 未绘制 | 仅 `DS28E07` 识别芯片（无供电） |

本目录下 11 项自研电路板中，上述 **6 项（5 个 KiCad 10 工程：`core-board-h`、`power-board`、`port-boards-ab`、`head-board`、`arm-board`）**已有原理图草案，其余 **5 项**（底盘板 A、夹爪板 P1、V1 吸盘手控制板、T1/G1 无源识别小板）仍**未绘制**。

## 跨板互连参考（已核对草案）

- **核心板 H ↔ 电源板**（4 根直连线束，11 针由 `power-board/tools/verify_sch.py` 逐脚校验）：
  - `W05`（12 V 受控，`XT30`）：`power-board J5` ↔ `core-board-h J1`
  - `W06b`（5 V 核心板，`XT30`）：`power-board J8` ↔ `core-board-h J6`（**新增位号，注意与 `W05` 12 V `XT30` 防呆**）
  - `W07`（主 I²C，`GH1.25-4P`）：`power-board J7` ↔ `core-board-h J2`（`1:+3V3, 2:I2C_SDA, 3:I2C_SCL, 4:GND`）
  - `W07b`（急停与急停前电压，`GH1.25-3P`）：`power-board J9` ↔ `core-board-h J7`（`1:ESTOP_IN, 2:VBAT_IN, 3:GND`）
- **核心板 H ↔ A/B 面口板**（`W11–W13`，17 针 × 4 口 = 68 针由 `port-boards-ab/tools/verify_sch.py` 逐脚校验，另校验 A→B 15 针对插）：
  - 电源（6P，`Mini-Fit Jr. 6P` / A 面背面焊盘）：`core-board-h J10A–J13A` ↔ `port-boards-ab JA1`
  - 信号（10P+MP，`GH1.25-10P`）：`core-board-h J10B–J13B` ↔ `port-boards-ab JA2`（`USB_GND` 独立隔离）
- **A/B 面口板 ↔ 臂板**（`W30` 14 针 + `W36` 15 针 = 29 针由 `arm-board/tools/verify_sch.py` 逐脚校验）：
  - 肩口上行（`W30`）：`port-boards-ab JB1/JB2` ↔ `arm-board J1A/J1B`（`14` 针）
  - 腕口下行（`W36`）：`arm-board J3A`（`Mini-Fit Jr. 4P`）↔ `port-boards-ab JA1` 电源极性、`arm-board J3B`（`GH1.25-10P+MP`）↔ `port-boards-ab JA2`（`11` 针 1:1；`W_USB_GND` 经 `1 Ω || 100 nF` 接地）
- **A/B 面口板 ↔ 头部板**（`W20` 14 针由 `head-board/tools/verify_sch.py` 逐脚校验）：
  - 颈口上行（`W20`）：`port-boards-ab JB1/JB2` ↔ `head-board J1A/J1B`（`14` 针；`DN1` 固定接 `OV2735` 匹配 `deploy/99-rwc.rules`）

## 许可证

本目录下 `.kicad_sch`、脚本、导出文件与文档按 **CERN-OHL-W-2.0** 发布；派生自 KiCad 符号库的 `core-board-h/lib/RWC_Core_H.kicad_sym`、`power-board/lib/RWC_Power_H.kicad_sym`、`port-boards-ab/lib/RWC_Port_AB.kicad_sym`、`arm-board/lib/RWC_Arm_H.kicad_sym` 与 `head-board/lib/RWC_Head_H.kicad_sym` 按 **CC BY-SA 4.0** 发布。详见仓库根目录 [`../../../LICENSING.md`](../../../LICENSING.md)。
