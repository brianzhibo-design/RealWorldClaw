# RWC-H1A A/B 面 15 针 H 型接口板（KiCad 10 原理图 ERC 通过 · A 面 4 层 2 oz 布线 PoC DRC 0e/0w/0u）

> **`port-board-a` = 4-LAYER 2 OZ ROUTED POC (`kicad-cli 10.0.9` DRC `0e/0w/0u`, `UNFABRICATED PROTOTYPE — NOT YET BUILT`, 15-pin numbering/XY provisional); `port-board-b` = `UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION` (0 tracks/vias/zones); ZERO Gerber or PnP files emitted — DO NOT manufacture or energize.**

> **Summary.** 3-sheet KiCad 10 schematic (`AB-draft-0.2`, **`0 TBD-PINOUT`**, real `kicad-cli 10.0.9 sch erc --severity-all --exit-code-violations` **`0 errors, 0 warnings`**) for one mated pair of RWC-H1A 15-pin H-interface port boards: the **A-side host port board** (`port_a_host.kicad_sch` + routed 4-layer 2 oz PoC **`port-board-a.kicad_pcb`**, `Φ43.6 mm`, `1.6 mm`, `kicad-cli 10.0.9 pcb drc --severity-all` **`0 errors, 0 warnings, 0 unconnected`**, `UNFABRICATED PROTOTYPE — NOT YET BUILT`, 6 pcs/robot + 4 spare) and the **B-side module 3-piece pad board set** (`port_b_module.kicad_sch` + unrouted mechanical starter **`port-board-b.kicad_pcb`**, `Φ41.6 mm`, `1.0 mm` signal + `1.6 mm` 2 oz power + `0.4 mm` ENIG rim, 6 sets/robot). The two boards stay strictly isolated as separate net domains (`A_*` vs `B_*`), and `USB_GND` stays isolated from power `GND` on both boards across all copper layers. Component pinouts are locked (`SMF15A` Vishay `85881`, `DS28E07P+` Maxim `19-5788` TSOC-6, `Omron D2F-01F` `1=COM / 2=NO / 3=NC`), while the custom `1–15` contact numbering and provisional pad XY coordinates in `lib/RWC_Port_AB.pretty/` lock to mechanical CAD before fabrication (`PR-001` §3.1 leaves pins unnumbered). **Building 1 mated A/B pair is the #1 physical bring-up prototype priority** before fabricating the rest of the robot. Licensed under CERN-OHL-W-2.0 (including `lib/RWC_Port_AB.pretty/*.kicad_mod`), except `lib/RWC_Port_AB.kicad_sym` (CC BY-SA 4.0; see [`lib/README.md`](lib/README.md)).

最后更新：2026-12-24。全套电路板索引见 [`../README.md`](../README.md)；完整设计、4 层 2 oz 叠层假设、临时 15 针映射与首对试制清单见 [`设计说明.md`](设计说明.md)。

## 首台打样最高优先级

在打样整机其余电路板或打印全套 507 小时结构件之前，**建议最先试制并实测 1 对 A/B 面 15 针接口板**（配合 1 组插座/插头打印件、4 对磁铁、`P01/P01s/P01d` 弹簧顶针、`P07` `Omron D2F-01F` 预断微动开关与 `P08` 铜靶），重点验证：
1. 15 针同轴对中、定位销（`P06`）导向与 4 颗止位铜柱（`P05` `6.0 mm`）压紧高度；
2. 4 层 2 oz 铜厚下 `12 V` 通道 `8 A`（及 `10.5 A` 叠加风险点）连续通流温升；
3. 释放钮 `P07` 预断微动开关早于触点分离的断开时序，以及短针 `DET` 的第二道断电保护；
4. 舵机 `1 Mbps` 单线半双工总线与 `USB 2.0` 经弹簧顶针后的眼图/误码率。

## 目录结构

| 路径 | 说明 |
|---|---|
| `port-boards-ab.kicad_pro` | KiCad 工程文件（version 1） |
| `port-boards-ab.kicad_sch` | 第 1 页（A3）：对插总览与临时 15 针对接映射表（无跨空气隙连线） |
| `port_a_host.kicad_sch` | 第 2 页（A3）：A 面主机口板（`JA1` 6P 背面焊盘、`JA2` `GH1.25-10P`、`SWA1` `Omron D2F-01F` 预断微动、`RA1` `DNP` 跳线、`PA1` 15 针顶针阵列、本地 ESD/TVS、`HA1–HA4` 悬空止位铜柱） |
| `port_b_module.kicad_sch` | 第 3 页（A3）：B 面模块三件套（`PB1` 15 针沉金焊盘、`DET` 直接地、`JB1` 6P 电源焊盘、`JB2` 8P 信号焊盘、`UB2` 可选 `DNP` `DS28E07P+`、本地 ESD/TVS；B3 凸边板无电气网络） |
| `sym-lib-table`、`fp-lib-table`、`lib/` | 项目符号库 `RWC_Port_AB.kicad_sym`（14 个符号，全部使用，`unused=0`，`0 TBD-PINOUT`）、5 个原创 CERN-OHL-W-2.0 封装（`lib/RWC_Port_AB.pretty/`）与来源/许可说明 |
| `tools/` | 仅依赖 Python 3 标准库的确定性生成器（`build.py`、`build_lib.py`、`draw_svg.py`）与独立校验器（`verify_sch.py`），只读复用 `../core-board-h/tools/` 与 `hardware/core-board/` |
| `exports/pinout.csv` | 全部 123 个引脚的展平引脚表（含 `pin_verified` 与已解析 `footprint` 列，LF 换行） |
| `exports/netlist-draft.csv` | 展平网络表（22 条网络，A/B 严格分离，LF 换行） |
| `exports/bom-draft.csv` | 草案物料表（15 行：19 件贴装 + 2 件 `DNP` [`RA1`/`UB2`] = 21 件；不含 `HA1–HA4` 与 7 个测试点；**未定价，未并入 `hardware/humanoid-a/bom/`**） |
| `port-board-a.kicad_pcb` | **4 层 `1.6 mm` 2 oz 确定性布线 PoC**（`Φ43.6 mm`，`kicad-cli 10.0.9` DRC `0e/0w/0u`，`UNFABRICATED PROTOTYPE — NOT YET BUILT`）：`F.Cu` 布置 `PA1` 15 针（1–6 脚 `0853-0` THT + 7–15 脚 `0907` SMT），`In1.Cu` 2 oz `A_GND` 粗回流干线（`2.8 mm` + 双路 `2.0/1.8 mm` + 8× `0.8/0.4 mm` 过孔阵），`In2.Cu` 2 oz `A_12V`（`2.8 mm` + 双路 `1.4/1.3 mm` + 6× `0.8/0.4 mm` 过孔阵）与 `A_5V`（`1.2 mm`），`B.Cu` 布置 `JA1`/`JA2`/`SWA1`/`DA1–DA6`/`RA1 (DNP)`/`UA1`/`TPA1–TPA4`；`A_USB_GND` 全四层严格与 `A_GND` 隔离；含全部 10 个机械孔；**零 Gerber / 零 PnP** |
| `port-board-b.kicad_pcb` | B 面模块焊盘板未布线机械起点模板（`Φ41.6 mm`，2 层 `1.0 mm`，`UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION`，0 走线/0 过孔/0 敷铜） |
| `exports/port-board-a-pcb-outline.svg`、`exports/port-board-a-pcb-copper.svg` | A 面 4 层 2 oz PoC 轮廓/封装预览与四层铜皮走线预览（SVG） |
| `exports/port-board-b-pcb-outline.svg` | B 面未布线机械起点模板外框预览（SVG） |
| `exports/block-diagram.svg` | A/B 面方框图与四级插合/拔出保护时序图 |

## 如何运行结构校验、KiCad ERC/DRC 与重新生成

```bash
cd hardware/humanoid-a/electronics/port-boards-ab
python3 -B tools/verify_sch.py         # 独立解析 3 页 .kicad_sch 并校验（0 错误 0 警告退出 0）
python3 -B tools/build.py              # 确定性重新生成全部原理图、封装、CSV 与方框图 SVG
python3 -B tools/build_pcb_template.py # 确定性重新生成 port-board-a (4L PoC) 与 port-board-b (未布线模板)
kicad-cli sch erc --severity-all --exit-code-violations port-boards-ab.kicad_sch  # KiCad 10+ ERC（实测 0e/0w）
kicad-cli pcb drc --severity-all --exit-code-violations port-board-a.kicad_pcb    # KiCad 10+ A面 DRC（实测 0e/0w/0u）
```

`verify_sch.py` 检查 S 表达式平衡、版本头、UUID/位号唯一、本地符号零冗余、本地封装文件与 `fp-lib-table` 完整性、A/B 严格隔离与 `USB_GND` 防短接、与 `../core-board-h/exports/pinout.csv` 的 **68 针跨板逐脚对照**（`J10A/B` 17 针 × 4 口 `J10–J13` 对称核对）、**A→B 15 针对插连通性**、`SWA1`（`Omron D2F-01F` `1=COM, 2=NO NC, 3=NC→A_GND`）预断与 `PB1.10` `DET` 接地、18 项 ESD/TVS 覆盖、`HA1–HA4` 悬空 `NC`、`RA1`/`UB2`（`DS28E07P+` `1=GND, 2=IO, 3–6=NC`）`DNP` 标记，以及 **零 `TBD-PINOUT` / 零 `TBD_VERIFY_BEFORE_LAYOUT`**。当前工程原理图已通过实机 **KiCad 10.0.9 ERC（`0 errors, 0 warnings`）**，`port-board-a.kicad_pcb` 已通过实机 **KiCad 10.0.9 DRC（`0 errors, 0 warnings, 0 unconnected`）** 与上级 [`../pcb_placement_check.py`](../pcb_placement_check.py) 布局/连通性/四层电源叠层校验，`port-board-b.kicad_pcb` 保持未布线机械模板；**两板均无 Gerber/PnP，从未投板或通电，人工复核并冻结 15 针坐标前不可制造或上电**。
