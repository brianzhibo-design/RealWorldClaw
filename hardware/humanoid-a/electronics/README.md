# RWC-H1A 自研电路板索引

> **ALL 10/10 boards: KiCad 10.0.9 ERC PASS (`0 errors, 0 warnings`) & `0 / 0 TBD-PINOUT` — `2/11` (`passive-id-board` 2L + `port-board-a` 4L 2 oz) are routed PoCs (`kicad-cli 10.0.9` DRC `0e/0w/0u`, `UNFABRICATED PROTOTYPE — NOT YET BUILT`, `0` Gerbers / `0` PnP); the other `9/11` `.kicad_pcb` files remain `UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION` (0 tracks, 0 vias, 0 zones); ZERO boards have Gerber or PnP files — DO NOT manufacture or energize.**

本目录集中存放 RWC-H1A（人形机器人 A 工程版）的全部 12 项自研电路板（10 个 **KiCad 10** 工程，`version 20260306` / `generator_version 10.0`，KiCad 8/9 无法直接打开）。**全部 10/10 个工程**均已完成原厂数据手册引脚锁定（**`0 / 0 TBD-PINOUT`**）并通过实机 `kicad-cli 10.0.9 sch erc --severity-all --exit-code-violations`（**`0 errors, 0 warnings`**）；在 11 块 `.kicad_pcb` 中，**`2/11`（[`passive-id-board`](passive-id-board/README.md) 2 层 + [`port-board-a`](port-boards-ab/README.md) 4 层 2 oz）**已完成确定性布线 PoC 并通过 `kicad-cli 10.0.9 pcb drc --severity-all`（**`0e/0w/0u`**）与代码先行布局/连通性校验（[`pcb_placement_check.py`](pcb_placement_check.py)，均标注 **`UNFABRICATED PROTOTYPE — NOT YET BUILT`**，**`0` Gerber / `0` PnP**），其余 **`9/11` 块板**（含 `port-board-b`）保持经 `kicad-cli 10.0.9 pcb drc` 校验的**未布线机械起点 `.kicad_pcb` 模板**（仅含外形、安装孔与接插件禁布区，**0 走线、0 过孔、0 敷铜**），配套投板前 DFM/BOM 审计清单 **[`DFM-READINESS-001.md`](DFM-READINESS-001.md)**。**全部 10 个工程均无 Gerber、无 PnP，从未制板或通电，严禁制造或上电。**

## 整机电路板状态表

| 电路板 | 整机/选配 | 目录 | PDF 原理图 | PCB 文件状态（`NOT FOR FABRICATION`） | 当前状态 | 备注 |
|---|---|---|---|---|---|---|
| **核心板 H**（H Core） | 整机 ×1 | [`core-board-h/`](core-board-h/README.md) | [9 页 PDF](core-board-h/exports/core-board-h-schematic.pdf) | [`core-board-h.kicad_pcb`](core-board-h/core-board-h.kicad_pcb) · [SVG](core-board-h/exports/core-board-h-pcb-outline.svg)（`100×90 mm` 4L，未布线模板） | **KiCad 10.0.9 ERC 0e/0w**（`H-draft-0.3`，9 页层次图，`0 TBD-PINOUT`） | 4 口通道 + `DET` 硬件锁存；急停第 2 路（`ESTOP_OK` 低即清零锁存）与 `RAIL12_OK` 监测；`TPS2557DRBR` / `TPS259824LNRGER`（2-EP + `PG` 门控）/ `TS3USB221DRCR` / `USB2514B-AEZC` / `SN74LVC1G126DBVR` / `ABM8` / `SMF15A` 全锁定；**无布线/Gerber/PnP** |
| **电源板**（Power Board） | 整机 ×1 | [`power-board/`](power-board/README.md) | [1 页 PDF](power-board/exports/power-board-schematic.pdf) | [`power-board.kicad_pcb`](power-board/power-board.kicad_pcb) · [SVG](power-board/exports/power-board-pcb-outline.svg)（`88×46 mm` 4L，未布线模板） | **KiCad 10.0.9 ERC 0e/0w**（`P-draft-0.3`，单页 A2，`0 TBD-PINOUT`） | `3S3P 18650` 防反接/开关/急停 `SQJ409EP` ×3、双触点急停（`J3` 4 针）、`SS54`、`BZT52C12`、`SMF15A`、`INA219` `0x45`、双路独立 `TPS568230RJER`（8 A + 8 A，600 kHz FCCM，5.00 V）；**无布线/Gerber/PnP** |
| **A 面口板**（4 层 2 oz 沉金） | 整机 ×6（+4 备） | [`port-boards-ab/`](port-boards-ab/README.md) | [3 页 PDF](port-boards-ab/exports/port-boards-ab-schematic.pdf) | [`port-board-a.kicad_pcb`](port-boards-ab/port-board-a.kicad_pcb) · [外框 SVG](port-boards-ab/exports/port-board-a-pcb-outline.svg) · [铜皮 SVG](port-boards-ab/exports/port-board-a-pcb-copper.svg)（`Φ43.6 mm` 4L 2 oz **布线 PoC**，DRC `0e/0w/0u`，`UNFABRICATED PROTOTYPE — NOT YET BUILT`） | **ERC 0e/0w + 4L 2 oz 布线 PoC DRC 0e/0w/0u**（`AB-draft-0.2`，第 2 页，`0 TBD-PINOUT`） | **`2/11` 确定性布线 PoC（4 层 2 oz）**：`PA1`（1–6 脚 `0853-0` THT + 7–15 脚 `0907` SMT）、`In1.Cu` `A_GND` `2.8 mm` + 双路 `2.0/1.8 mm` 粗回流、`In2.Cu` `A_12V` `2.8 mm` + 双路 `1.4/1.3 mm` 与 `A_5V` `1.2 mm`、`A_USB_GND` 全四层隔离、`Omron D2F-01F` 引线焊盘、`HA1–HA4` 悬空 `M3` 止位柱；1–15 脚位坐标仍标 `PROVISIONAL` 待机械冻结；**首台打样最高优先级，`0` Gerber/PnP，未制板未上电** |
| B 面三件套（焊盘板、电源焊盘板、凸边板） | 整机 ×6 套 | [`port-boards-ab/`](port-boards-ab/README.md) | [3 页 PDF](port-boards-ab/exports/port-boards-ab-schematic.pdf) | [`port-board-b.kicad_pcb`](port-boards-ab/port-board-b.kicad_pcb) · [SVG](port-boards-ab/exports/port-board-b-pcb-outline.svg)（`Φ41.6 mm` 2L，暂定未布线模板） | **KiCad 10.0.9 ERC 0e/0w**（`AB-draft-0.2`，第 3 页，`0 TBD-PINOUT`） | 1.0 mm 信号 + 1.6 mm 2 oz 电源 + 0.4 mm 凸边（0 网络）；`DET` 直接地；可选 `DNP` `DS28E07P+`（TSOC-6，`1=GND 2=IO 3–6=NC`）；`PB1` 封装 XY 坐标临时；**无布线/Gerber/PnP** |
| **头部板**（Head Board） | 整机 ×1 | [`head-board/`](head-board/README.md) | [1 页 PDF](head-board/exports/head-board-schematic.pdf) | [`head-board.kicad_pcb`](head-board/head-board.kicad_pcb) · [SVG](head-board/exports/head-board-pcb-outline.svg)（`50×40 mm` 4L，未布线模板） | **KiCad 10.0.9 ERC 0e/0w**（`HD-draft-0.2`，单页 A2，`0 TBD-PINOUT`） | `50×40 mm`（`F30`）；`USB2514B-AEZC` 完整 37 脚（`DN1=OV2735`、`DN2=LCD-2.8`、`DN3=USB TO AUDIO`、`~OCS1..4` 上拉）、`ABM8`（27 pF）、`S7/S8` 总线、`DS28E07P+`、`SMF15A`；**无布线/Gerber/PnP** |
| **臂板**（Arm Board） | 整机 ×2 | [`arm-board/`](arm-board/README.md) | [1 页 PDF](arm-board/exports/arm-board-schematic.pdf) | [`arm-board.kicad_pcb`](arm-board/arm-board.kicad_pcb) · [SVG](arm-board/exports/arm-board-pcb-outline.svg)（`30×56 mm` 4L，未布线模板） | **KiCad 10.0.9 ERC 0e/0w**（`A-draft-0.2`，单页 A2，`0 TBD-PINOUT`） | `30×56 mm`（冻结 `F32` `48.0 mm` 孔距）；腕口 `TPS259824LNRGER`（4.01 A，2-EP + `U16`/`Q1` `PG` 门控）/`TPS2557DRBR`（1.35 A nom）/`TS3USB221DRCR`、组合预断门控、`TCA9534PWR`（`0x20`）、`USB2514B-AEZC`、`DS28E07P+`；**无布线/Gerber/PnP** |
| **底盘板 A**（Base Board A） | 整机 ×1 | [`base-board-a/`](base-board-a/README.md) | [1 页 PDF](base-board-a/exports/base-board-a-schematic.pdf) | [`base-board-a.kicad_pcb`](base-board-a/base-board-a.kicad_pcb) · [SVG](base-board-a/exports/base-board-a-pcb-outline.svg)（`60×56 mm` 4L，未布线模板） | **KiCad 10.0.9 ERC 0e/0w**（`BA-draft-0.3`，单页 A2，`0 TBD-PINOUT`） | `60×56 mm`（`A12`）；4 路星形并联轮舵机（`S11–S14`，单线 `1 Mbps` TTL，非双 UART）、ST `LSM6DSLTR`（LGA-14L，I²C `0x6A`，`WHO_AM_I=0x6A`，`core.cpp:1102–1103`）、感知主板接口 `J5`（`W54`，`GH1.25-7P`，5 V 预算 800 / 1100 mA 含感知主板）、可选 `DNP` `DN4` USB、`DS28E07P+`、`SMF15A`；**无布线/Gerber/PnP** |
| **夹爪板（P1）**（Hand P1 Board） | 整机 ×2 | [`hand-p1-board/`](hand-p1-board/README.md) | [1 页 PDF](hand-p1-board/exports/hand-p1-board-schematic.pdf) | [`hand-p1-board.kicad_pcb`](hand-p1-board/hand-p1-board.kicad_pcb) · [SVG](hand-p1-board/exports/hand-p1-board-pcb-outline.svg)（`36×30 mm` 4L，暂定未布线模板） | **KiCad 10.0.9 ERC 0e/0w**（`P1-draft-0.2`，单页 A2，`0 TBD-PINOUT`） | `S6` 夹爪舵机、Nuvoton `NAU7802SGI` 24 位 ADC（SOP-16 真实 16 脚，`0x2A`，**须接 2 kg 称重梁**）、无外部 NTC（温度读 `S6` 内部 `0x3F`）、`DS28E07P+`、`SMF15A`；**无布线/Gerber/PnP** |
| **V1 吸盘手控制板**（Hand V1 Board） | 选配 ×1 | [`hand-v1-board/`](hand-v1-board/README.md) | [1 页 PDF](hand-v1-board/exports/hand-v1-board-schematic.pdf) | [`hand-v1-board.kicad_pcb`](hand-v1-board/hand-v1-board.kicad_pcb) · [SVG](hand-v1-board/exports/hand-v1-board-pcb-outline.svg)（`20×26 mm` 4L，暂定未布线模板） | **KiCad 10.0.9 ERC 0e/0w**（`V1-draft-0.2`，单页 A2，`0 TBD-PINOUT`） | ST `STM32G030F6P6` 智能模块 MCU（I²C1 `0x40` + 私有 I²C2 AF6 `INA219` `0x45`，主机参考固件见 `software/humanoid-a/firmware/hand-v1/`，未上真片）、370 泵 + **常开**电磁阀 `AO3400A`（`1G/2S/3D`）+ `SS34`（`100 kΩ` 下拉断电泄压）、`XGZP6847A` 真空传感器、NTC、`DS28E07P+`；**无布线/Gerber/PnP** |
| **T1 触控笔无源识别小板** | 选配 ×1 | [`passive-id-board/`](passive-id-board/README.md) | [1 页 PDF](passive-id-board/exports/passive-id-board-schematic.pdf) | [`passive-id-board.kicad_pcb`](passive-id-board/passive-id-board.kicad_pcb) · [外框 SVG](passive-id-board/exports/passive-id-board-pcb-outline.svg) · [铜皮 SVG](passive-id-board/exports/passive-id-board-pcb-copper.svg)（`10×10 mm` 2L **布线 PoC**，DRC `0e/0w/0u`，`UNFABRICATED PROTOTYPE — NOT YET BUILT`） | **ERC 0e/0w + 2L 布线 PoC DRC 0e/0w/0u**（`PID-draft-0.2`，单页 A3，`0 TBD-PINOUT`） | `10×10 mm` 与 G1 共板（`tool-t1` `0x1103`），**`1/11` 确定性 2L 布线 PoC**（10 器件/9 网/70 段走线/9 过孔，`USB_GND` 与 `GND` 严格隔离，由 [`pcb_placement_check.py`](pcb_placement_check.py) 校验）；`T1` 变体贴装 `R1`/`J2` 将笔头接 `USB_GND`；固件 `wrist_needs_12v`（`core.cpp:77,985,1291,1417`）保持腕口 `12 V` 断开，仍建议 `B2` 物理绝缘；**`0` Gerber/PnP，未制板未上电** |
| **G1 通用腕座无源识别小板** | 选配 ×1 | [`passive-id-board/`](passive-id-board/README.md) | [1 页 PDF](passive-id-board/exports/passive-id-board-schematic.pdf) | [`passive-id-board.kicad_pcb`](passive-id-board/passive-id-board.kicad_pcb) · [外框 SVG](passive-id-board/exports/passive-id-board-pcb-outline.svg) · [铜皮 SVG](passive-id-board/exports/passive-id-board-pcb-copper.svg)（`10×10 mm` 2L **布线 PoC**，DRC `0e/0w/0u`，`UNFABRICATED PROTOTYPE — NOT YET BUILT`） | **ERC 0e/0w + 2L 布线 PoC DRC 0e/0w/0u**（`PID-draft-0.2`，单页 A3，`0 TBD-PINOUT`） | `10×10 mm` 与 T1 共板（`tool-g1` `0x1104`），`RWC_Passive_ID` 符号库与封装保持纯 **CERN-OHL-W-2.0**；可选贴装 `U2`/`J3` 透传 USB 2.0（共享肩口 `1.2 A` 限流）；同属 **`1/11` 2L 布线 PoC**，**`0` Gerber/PnP，未制板未上电** |
| **感知系统**（Guard Board） | 整机 ×1 套 | [`guard-board/`](guard-board/README.md) | [3 页 PDF](guard-board/exports/guard-board-schematic.pdf) | [`guard-board.kicad_pcb`](guard-board/guard-board.kicad_pcb) · [SVG](guard-board/exports/guard-board-pcb-outline.svg)（`60×50 mm` 4L，暂定未布线模板） | **KiCad 10.0.9 ERC 0e/0w**（`G-draft-0.1`，3 页，`0 TBD-PINOUT`） | 感知主板 ×1（`RP2040`，腰口 I²C 从机 `0x30`）、领圈半环 ×2（`TCA9548A` + 共 12 只 `VL53L5CX` 小板）、边沿小板 ×8（`VL53L4CD`）、防撞圈 4 路闭合回路；两只传感器的引脚已对 ST 手册核过（`DS13754` Rev 2、`DS13812` Rev 8，前者不是最新版）；5 V 典型 0.60 A、最大 0.93 A（计算值）；主机参考固件见 `software/humanoid-a/firmware/guard-board/`（未上 RP2040 真片），**无布线/Gerber/PnP** |

## `TBD-PINOUT` 与 ERC 汇总（10 个工程）

| 工程 | 器件数 | 网络数 | `TBD-PINOUT`（符号 / 实例） | 结构校验（Err / Warn） | KiCad `10.0.9` ERC |
|---|---:|---:|---:|---:|---|
| `core-board-h` | 443 | 236 | **0 / 0** | 0 / 4 | **PASS (`0e / 0w`)** |
| `power-board` | 112 | 47 | **0 / 0** | 0 / 0 | **PASS (`0e / 0w`)** |
| `port-boards-ab` | 32 | 22 | **0 / 0** | 0 / 0 | **PASS (`0e / 0w`)** |
| `arm-board` | 109 | 60 | **0 / 0** | 0 / 0 | **PASS (`0e / 0w`)** |
| `head-board` | 60 | 38 | **0 / 0** | 0 / 0 | **PASS (`0e / 0w`)** |
| `base-board-a` | 40 | 13 | **0 / 0** | 0 / 0 | **PASS (`0e / 0w`)** |
| `hand-p1-board` | 42 | 18 | **0 / 0** | 0 / 0 | **PASS (`0e / 0w`)** |
| `hand-v1-board` | 55 | 23 | **0 / 0** | 0 / 0 | **PASS (`0e / 0w`)** |
| `passive-id-board` | 10 | 9 | **0 / 0** | 0 / 0 | **PASS (`0e / 0w`)** |
| `guard-board` | 137 | 107 | **0 / 0** | 0 / 0 | **PASS (`0e / 0w`)** |
| **合计** | **1040** | **573** | **0 / 0** | **0 / 4** | **10/10 ERC PASS（0e/0w）** |

> 注：全部 10 个工程已清零所有 `TBD-PINOUT` 并通过实机 `kicad-cli 10.0.9` ERC（`0 errors, 0 warnings`）。`core-board-h` 的 4 条结构校验警告为 ESP32-S3 启动配置脚（`GPIO0`/`3`/`45`/`46`）人工核对提醒。**在 11 块 `.kicad_pcb` 中，`2/11`（`passive-id-board` 2 层 + `port-board-a` 4 层 2 oz）为已通过 `kicad-cli 10.0.9` DRC `0e/0w/0u` 的确定性布线 PoC（`UNFABRICATED PROTOTYPE — NOT YET BUILT`，`0` Gerber、`0` PnP），其余 `9/11`（含 `port-board-b`）仍为未布线机械起点模板（0 走线、0 过孔、0 敷铜）；全部工程严禁直接制板或通电，投板前开放项见 [`DFM-READINESS-001.md`](DFM-READINESS-001.md)。**

## 统一校验、PCB 模板/布局、DFM 审计与 PDF 导出

全部校验脚本均为纯 Python 标准库（CI 无 KiCad 环境可直接运行）：

1. **`verify_all.py`**：校验全部 10 个工程的 `verify_sch.py`、10 份导出 PDF 原理图（存在性、`%PDF-`/`%%EOF` 与共 22 页页数）、残留 `__pycache__`/`.pyc`/`.DS_Store`/`.kicad_prl`、`LICENSING.md` 中英文双表登记状态、[`RWC-H1A-HARNESS-001_针到针线束总表.md`](RWC-H1A-HARNESS-001_针到针线束总表.md) 对 `bom/cables.csv` 全部有效线束的覆盖率及本页与线束总表的相对链接；本机安装 KiCad 10+ 时可追加 `--erc` 或 `--export-pdfs`。
2. **`verify_pcb_templates.py`**：校验全部 **11/11 块 `.kicad_pcb`**（`9/11` 未布线机械起点模板 + `2/11` `passive-id-board` 2L / `port-board-a` 4L 2 oz 确定性布线 PoC）的闭合 `Edge.Cuts`、精确孔位、禁布区、防误制丝印、SVG 导出及确定性复现；加 `--kicad` 可在临时目录运行 `kicad-cli 10.0.9 pcb drc --severity-all`（`0e/0w/0u`，零 `.kicad_prl` 残留）。
3. **[`pcb_placement_check.py`](pcb_placement_check.py)**：代码先行（Code-First）布局、Courtyard 碰撞、板边距与网表连通性校验器——核对 `2/11`（`passive-id-board` 2L + `port-board-a` 4L 2 oz）BOM↔封装 1:1 映射、零同面电学 courtyard 重叠、`≥ 0.25 mm` 板边距、纯 stdlib 2L/4L 铜皮网表连通性（`0` 飞线）、`USB_GND`/`GND` 严格隔离及 `port-board-a` 4L 2 oz 电源干线/过孔阵规格，同时核验其余 `9/11` 严格保持零走线/零过孔/零敷铜模板状态；加 `--kicad` 额外跑实机 DRC（零 `.kicad_prl`）。
4. **`check_dfm_bom.py` / [`DFM-READINESS-001.md`](DFM-READINESS-001.md)**：审计全部 **10/10 工程** `bom-draft.csv`（457 行 / 928 件）与 `pinout.csv`（3,404 行），追踪 `part-not-selected`、`provisional-mech-interface`、缺封装、2 oz 铜厚、双 EP 焊盘、`XT30` 跨压防呆与 `LCSC` 料号就绪度（`--strict-fab` 在未布线状态下强制返回非零）。

```sh
python3 -B hardware/humanoid-a/electronics/verify_all.py                   # 10/10 原理图 + 22 页 PDF + 线束/许可校验
python3 -B hardware/humanoid-a/electronics/verify_all.py --erc             # 追加 KiCad 10+ 实机 ERC（10/10 工程）
python3 -B hardware/humanoid-a/electronics/verify_all.py --export-pdfs     # 用 KiCad 10+ 重新导出全部 10 份 PDF 并校验
python3 -B hardware/humanoid-a/electronics/verify_pcb_templates.py         # 11/11 PCB 模板/PoC stdlib CI 校验
python3 -B hardware/humanoid-a/electronics/verify_pcb_templates.py --kicad # 追加 KiCad 10+ 实机 DRC 与 SVG 校验
python3 -B hardware/humanoid-a/electronics/pcb_placement_check.py --check  # 2/11 PoC 布局/网表连通 + 9/11 未布线审计
python3 -B hardware/humanoid-a/electronics/pcb_placement_check.py --check --kicad # 追加 KiCad 10+ 实机 DRC（0e/0w/0u）
python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --check        # 10/10 投板前 DFM/BOM 审计（见 DFM-READINESS-001.md）
```

## 跨板互连参考（已核对）

完整的全机针到针线束矩阵（覆盖 `bom/cables.csv` 全部 42 行 / 60 件，含线规、长度、保守载流参考、防呆风险与待补缺口）见 **[`RWC-H1A-HARNESS-001_针到针线束总表.md`](RWC-H1A-HARNESS-001_针到针线束总表.md)**；首机分阶段上电与装调顺序见 **[`RWC-H1A-BRINGUP-001_首机上电与装调指南.md`](../docs/RWC-H1A-BRINGUP-001_首机上电与装调指南.md)**。以下为各子板 `verify_sch.py` 自动逐脚校验摘要：

- **核心板 H ↔ 电源板**（4 根直连线束，11 针由 `power-board/tools/verify_sch.py` 逐脚校验）：
  - `W05`（12 V 受控，`XT30`）：`power-board J5` ↔ `core-board-h J1`
  - `W06b`（5 V 核心板，`XT30`）：`power-board J8` ↔ `core-board-h J6`（**注意与 `W05` 12 V `XT30` 防呆**）
  - `W07`（主 I²C，`GH1.25-4P`）：`power-board J7` ↔ `core-board-h J2`（`1:+3V3, 2:I2C_SDA, 3:I2C_SCL, 4:GND`）
  - `W07b`（急停与急停前电压，`GH1.25-3P`）：`power-board J9` ↔ `core-board-h J7`（`1:ESTOP_OK, 2:VBAT_IN, 3:GND`，`ESTOP_OK` 低 = 按下）
- **核心板 H ↔ A/B 面口板**（`W11–W13`，17 针 × 4 口 = 68 针由 `port-boards-ab/tools/verify_sch.py` 逐脚校验，另校验 A→B 15 针对插）：
  - 电源（6P，`Mini-Fit Jr. 6P` / A 面背面焊盘）：`core-board-h J10A–J13A` ↔ `port-boards-ab JA1`
  - 信号（10P+MP，`GH1.25-10P`）：`core-board-h J10B–J13B` ↔ `port-boards-ab JA2`（`USB_GND` 独立隔离）
- **A/B 面口板 ↔ 臂板**（`W30` 14 针 + `W36` 15 针 = 29 针由 `arm-board/tools/verify_sch.py` 逐脚校验）：
  - 肩口上行（`W30`）：`port-boards-ab JB1/JB2` ↔ `arm-board J1A/J1B`（`14` 针）
  - 腕口下行（`W36`）：`arm-board J3A`（`Mini-Fit Jr. 4P`）↔ `port-boards-ab JA1` 电源极性、`arm-board J3B`（`GH1.25-10P+MP`）↔ `port-boards-ab JA2`（`11` 针 1:1；`W_USB_GND` 经 `1 Ω \|\| 100 nF` 接地）
- **A/B 面口板 ↔ 头部板**（`W20` 14 针由 `head-board/tools/verify_sch.py` 逐脚校验）：
  - 颈口上行（`W20`）：`port-boards-ab JB1/JB2` ↔ `head-board J1A/J1B`（`14` 针；`DN1` 固定接 `OV2735` 匹配 `deploy/99-rwc.rules`）
- **A/B 面口板 ↔ 底盘板 A**（`W50` 14 针由 `base-board-a/tools/verify_sch.py` 逐脚校验）：
  - 腰口上行（`W50`）：`port-boards-ab JB1/JB2` ↔ `base-board-a J1A/J1B`（`14` 针；4 路轮舵机星形并联同一条 `BUS_SERVO`）
- **底盘板 A ↔ 感知主板**（`W54` 7 针加焊片由两边的 `tools/verify_sch.py` 逐脚校验）：
  - `base-board-a J5` ↔ `guard-board J1`（`GH1.25-7P`：`1–2:+5V, 3–4:GND, 5:I2C_SDA, 6:I2C_SCL, 7:GND, MP:GND`；3.3 V 的 `W56` 是 6 针，两种互相插不进；从机地址 `0x30`，上拉只在核心板 H）；`W55`、`W56` 两端都在 `guard-board` 工程内，由它自己的脚本校验
- **A/B 面口板 / 臂板腕口 ↔ 夹爪板 P1**（29 针由 `hand-p1-board/tools/verify_sch.py` 逐脚校验）：
  - 腕口上行（`W40`）：`port-boards-ab JB1/JB2` ↔ `hand-p1-board J1A/J1B`（`14` 针）+ `arm-board J3A/J3B` 腕口链路（`15` 针）
- **A/B 面口板 / 臂板腕口 ↔ V1 吸盘手控制板**（29 针由 `hand-v1-board/tools/verify_sch.py` 逐脚校验）：
  - 腕口上行：`port-boards-ab JB1/JB2` ↔ `hand-v1-board J1A/J1B`（`14` 针）+ `arm-board J3A/J3B` 腕口链路（`15` 针）
- **A/B 面口板 / 臂板腕口 ↔ 无源识别小板（T1/G1）**（12 针由 `passive-id-board/tools/verify_sch.py` 逐脚校验）：
  - 腕口飞线：`passive-id-board J1` ↔ `port-boards-ab JB1/JB2`（`6` 针）+ `arm-board J3A/J3B`（`6` 针；`12 V` / `BUS` / `I²C` 不接）

## 许可证

本目录下 `.kicad_sch`、原创 `.pretty/*.kicad_mod`、脚本、导出文件、文档以及不含任何 KiCad 符号库派生项的 `passive-id-board/lib/RWC_Passive_ID.kicad_sym` 按 **CERN-OHL-W-2.0** 发布；其余 **9 个**含 KiCad 符号库派生符号的本地符号库（`core-board-h/lib/RWC_Core_H.kicad_sym`、`power-board/lib/RWC_Power_H.kicad_sym`、`port-boards-ab/lib/RWC_Port_AB.kicad_sym`、`arm-board/lib/RWC_Arm_H.kicad_sym`、`head-board/lib/RWC_Head_H.kicad_sym`、`base-board-a/lib/RWC_Base_A.kicad_sym`、`hand-p1-board/lib/RWC_Hand_P1.kicad_sym`、`hand-v1-board/lib/RWC_Hand_V1.kicad_sym`、`guard-board/lib/RWC_Guard.kicad_sym`）按 **CC BY-SA 4.0** 发布。详见仓库根目录 [`../../../LICENSING.md`](../../../LICENSING.md)。
