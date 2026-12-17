# RWC-H1A 人形 A 版（设计稿）

> **2026-12 设计快照 / 暂停主动开发 · 安全与免责声明**
> 本目录为 **2026-12 设计快照，现已暂停主动开发**。RWC-H1A 仅为**实验性设计稿**，**从未 3D 打印、装配或真机实测**，**无任何安全认证**（非 CE、FCC、CCC 认证产品，亦非 ISO 协作机器人）。整机设计涉及约 **9.7 kg** 质量（`9,706 g`）、**846 mm** 高度、**9.5°** 最小三点静态倾覆角（展示姿态）、**18650 3S3P** 锂离子电池组（`11.1 V, 7.5 Ah, 81 Wh`，估价件）及大扭矩舵机，**不含人体、儿童或近距安全传感器**；且 H1A 所需自研电路板（核心板 H 版、电源板、A/B 面口板、各模块小板及选配 V1/T1 板）**在仓库内均无原理图、PCB 或 Gerber 文件**（[`hardware/core-board/`](../core-board/) 仅为 3 口 v2 小接口 A 版未布线原理图草案）。**请勿直接照本目录整机下单、打印全套约 489 小时打印件、装配或通电运行。** 所有文件按 [`LICENSING.md`](../../LICENSING.md) 所述许可证“按现状（AS IS）”提供，**使用风险自担**（本段为事实与风险提示，不构成法律意见）。
>
> **Status (2026-12 design snapshot, on hold) & Safety Disclaimer.** Active development is paused. This is an experimental design draft — never printed, built, or tested on real hardware — with **no safety certification** (not CE/FCC/CCC, not an ISO collaborative robot). It involves ~9.7 kg mass, 846 mm height, a 9.5° minimum 3-point static tipping angle, a 3S3P 18650 Li-ion battery pack, high-torque servos, no human/proximity safety sensors, and **no schematics, PCB layouts, or Gerber files** for any H1A custom PCB. **Do NOT order, 3D-print the full ~489 h kit, assemble, or power on directly.** Provided "AS IS" under the repository licenses; **use at your own risk** (not legal advice).

> **Summary.** RWC-H1A is the second design of the RWC wheeled humanoid: a printable "bone" exoskeleton around the H1 module core, a new head with swappable faces (F0–F3), and swappable hands on a magnetic wrist port (P1 parallel gripper with hard/soft fingertips, V1 suction hand, T1 stylus). It is a design draft: nothing has been printed or built and every number is a calculated design value. This directory holds drawings (PDF), BOM, calculation report and renders. Print files (STL/DXF) and the generator scripts are a separate release asset (see `assets/MANIFEST.md`). Robot software (daemon, firmware, MCP server, agent skill, manuals) is in [`software/humanoid-a/`](../../software/humanoid-a/). Hardware is CERN-OHL-W-2.0 (see the root `LICENSING.md`).

最后更新：2026-12-17。

## 是什么

一台带轮底盘的人形机器人的 A 版设计。和 H1 用同一套模块核心（底盘、臂、接口），外面是可打印的骨架外壳；头部前壳可换（4 种面），腕口可换手（3 种）。

- `drawings/`：16 张工程图 PDF（总装、模块爆炸、模块连接、工程细节、躯干、头部、可换面部、手臂、三种手、指尖口、底盘、轮腿角、PC 裁切件展开）。
- `bom/`：物料清单（整机约 ¥9,588，按估价）、五金、线束、打印计划、选配件打印计划。
- `calc/`：计算书 RWC-H1A-JS-001（整机约 9.7 kg，倾覆、扭矩、轮子、螺钉等）。
- `renders/`：由三维模型渲染的效果图，不是实物照片。
- `assets/MANIFEST.md`：发布附件里的文件清单（打印用 STL、DXF、生成脚本）。

换面换手的说明见 `software/humanoid-a/docs/RWC-H1A-FH-001_可换面部与手部.md`。

## 现在的状态

- 设计稿，没有打印过任何零件，没有实物；所有数值都是计算值。
- 物料清单的价格多数是估计，没有下过单。
- 臂部舵机按计算书，肩、肘的持续扭矩约为额定值的 2 倍（短时峰值以内）；肩 S1 默认已用 STS3250，肘 S3 默认用 ST3215，两只 S3 升级 STS3250 约贵 ¥1,176（单只差价 ¥587.8 × 2，整机约 ¥10,764）。

## 已知问题

1. **P1 硬指尖（RWC-H1A-04-011）卡扣已改，待首件实测**：已加长两侧 0.6 mm 开缝至 z = 109.4 mm（顶 R0.3），并在插口顶面 z = 104.7 mm 以上卡扣臂背后开 0.8 mm 让位槽（顶 R0.4 切点 z = 109.0 mm、有效臂长 10.0–11.0 mm，接口尺寸与 TCP 108.5 mm 不变）。按 PETG E = 2000 MPa、μ = 0.20–0.30 的非耦合欧拉–伯努利悬臂梁（与计算书同口径）估算，插入由 30.2–36.4 N 降至 **6.8–8.2 N**，拔出由 83.7–103.6 N 降至 **15.5–19.2 N**，名义根部应变由 2.71–3.74% 降至 **1.00–1.22%**；但计入剪切、端转角与偏心轴向力矩 P-Δ 耦合后，插入约 **9.0–11.2 N**、拔出约 **10.7–12.6 N**（E = 1800 MPa 时 9.6–11.3 N；叠 R0.4 圆角柔度时 9.8–11.5 N，E = 1800 MPa 下可低至 8.8 N，相对 15–20 N 夹持/拖曳存在偏松脱扣风险）。打印须直立（插口朝下）并**仅在外侧加 5 mm brim（无内部/槽内支撑）**（底面臂端孤岛约 0.74–1.05 × 7.00 mm、高宽比约 15:1，R0.4 在 0.2 mm 层高仅 2 层阶梯且受 Z 向层间拉应力）；未打样，建议先单件试打并实测 20–50 次插拔（目标拔出力 ≥ 15 N，若 < 12 N 需改版），详见计算书第 16.10 节与 FH-001 第 9 节。
2. 软指尖拔出力没算，首件要实测 ≥ 10 N。
3. 效果图在零件最后几处小改之前渲染，细节可能和图纸有出入；以图纸为准。
4. 物料清单里提到的腕口插头本体图 RWC-H1-06-002 画的是 H1 旧版（走线腔封着 1 mm 隔膜）；A 版用的是打通后的插头，打印文件在附件里。
5. 生成脚本按作者本机的目录布局写，放进附件后没有在新布局下重跑过。

## 怎么重新生成

附件 `RWC-H1A-print-and-cad.zip` 里有 `cad/`（A 版脚本）和 `cad-base/`（H1 底座脚本）。依赖：Python 3.12、build123d、numpy、scipy、trimesh、shapely、matplotlib、ezdxf、Pillow；打印件减面用 Blender；切片估算用 PrusaSlicer。
