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
- `bom/`：物料清单（单台边际估价约 ¥9,415 / 精确 ¥9,415.3，其中页价占 36.1%，不含首台打样 NRE/MOQ）、五金、线束、打印计划、选配件打印计划。
- `calc/`：计算书 RWC-H1A-JS-001（整机约 9.7 kg / 9,711 g，倾覆、扭矩、轮子、螺钉等）。
- `renders/`：由三维模型渲染的效果图，不是实物照片。
- `assets/MANIFEST.md`：发布附件里的文件清单（打印用 STL、DXF、生成脚本）。

换面换手的说明见 `software/humanoid-a/docs/RWC-H1A-FH-001_可换面部与手部.md`。

## 现在的状态

- 设计稿，没有打印过任何零件，没有实物；所有数值都是计算值。
- 物料清单的价格多数是估计，没有下过单。
- 臂部舵机按计算书，前伸/水平持 300 g 时肩 S1 / 肘 S3 约为额定值的 2.0–2.1 倍（短时峰值以内），腕俯仰 S4 约 1.17–1.21 倍，腕转 S5 约 0.01 倍（+20 mm 偏心约 0.07 倍）；肩侧摆 S2（默认 ST3215）在直臂外展至 `−70°` 时空手 / 150 g / 300 g 分别达 20.71 / 26.20 / 31.69 kg·cm（300 g 含线束**已超 30 kg·cm 堵转**）。**首台样机建议持续负载 ≤ 150 g，直臂侧摆限制在 `s2 ≥ −25°`（空手）/ `≥ −20°`（150 g）/ `≥ −17°`（300 g）**（常用命名姿态因 S1 抬起，S2 均 ≤ 4.49 kg·cm）。肩 S1 默认已用 STS3250，肘 S3 默认用 ST3215，两只 S3 升级 STS3250 约贵 ¥1,176（单只差价 ¥587.8 × 2，整机约 ¥10,591，按精确合计 ¥9,415.3 + ¥1,175.6）。

## 已知问题

1. **P1 硬指尖（RWC-H1A-04-011）r2 卡扣与 P1 装配缺陷已改，待首件实测**：硬指尖 r2 保持接口 10.9 × 16.3 mm、外宽 19.0 mm、臂厚 1.35 mm 与 TCP 108.5 mm 不变，改为臂宽 8.0 mm（`x ∈ [−4.2, 3.8]`）、背后让位槽 1.0 mm（顶 R0.50 切点 `z = 109.5 mm` / 槽顶 110.0 mm）、钩深 0.70 mm（变形 0.55 mm）、退出角 57.99°，并削平底面 `z = 96.6 mm` 及取消硬指口部倒角（贴床孤岛扩至 `1.35 × 8.00 mm`）。按 PETG E = 2000 MPa、μ = 0.20–0.30 精确 P-Δ 耦合校核：插入 **8.04–9.98 N**、拔出 **15.12–18.41 N**（叠 R0.50 柔度拔出 **13.68–16.71 N**；E = 1800 MPa 下 **12.31–15.04 N**），根部内侧名义应力 18.70–18.91 MPa（过顶平段 20.15 MPa / 1.01%；乘 `Kt ≈ 1.29–1.40` 约 24.39–26.47 MPa，R0.50 约 2.5 层阶梯，直立 PETG Z 向抗拉典型 20–35 MPa）。建议直立打印、加 5 mm brim（开口插口底面单层裙边打印后沿底口刮除）、不加内部/槽内支撑，首件先单件试打并实测 20–50 次插拔（目标拔出 ≥ 15 N），详见计算书第 16.10 节与 FH-001 第 9 节。同步修正 P1 滑块 `A52i` 热熔螺母底孔 `Φ3.5 → Φ3.15`、壳体 `04-001` 光轴轴向止位（−x 盲孔留 1.9 mm 背壁 + `+x` 竖直 `A57` M2×12 PT 挡钉 ×2/只），以及 `hardware.csv` `F34`（8 件）与 `F26/F28/F30/F31` 已改标 `模型`（余 **3 项 32 件** `待补`：`F24/F32/F33`，见计算书第 16 节）。
2. 软指尖拔出力没算，首件要实测 ≥ 10 N。
3. 效果图在零件最后几处小改之前渲染，细节可能和图纸有出入；以图纸为准。
4. 物料清单里提到的腕口插头本体图 RWC-H1-06-002 画的是 H1 旧版（走线腔封着 1 mm 隔膜）；A 版用的是打通后的插头，打印文件在附件里。
5. 生成脚本按作者本机的目录布局写，放进附件后没有在新布局下重跑过。
6. 电源与电池余量（待原理图定型）：3S3P 18650 按标称 `11.1 V × 7.5 Ah = 83.25 Wh` 计（早期 81 Wh 系按 10.8 V 标称），须选 ≥ 10C 动力电芯 + ≥ 25–30 A 持续 BMS；肩口 12 V `TPS25982` 限流 8 A，而单臂峰值 8 A + P1 夹爪 2.5 A 叠加 10.5 A（须限制同时峰值 ≤ 8 A 或在原理图调高限流）；5 V 12 A 降压估算负载 11.7 A（仅余 0.3 A / 2.5%，建议为树莓派 5 拆独立 5 V/5 A 降压）；满放 9.9 V 舵机扭矩衰减未实测。
7. 打印与 PC 下料：`sternum` 胸框打印包围盒 218.4 × 192 × 18 mm（220×220 床 X 向仅余 0.8 mm/边），建议 ≥ 250×250 热床（或 45° 对角/拆件）；烟色 PC 胸窗与面罩勿用 CO₂ 激光切割（推荐 CNC 铣削、模切或刀刻折断并打磨抛边），OV2735 隔曲面烟色 PC 成像未实测。

## 怎么重新生成

附件 `RWC-H1A-print-and-cad.zip` 里有 `cad/`（A 版脚本）和 `cad-base/`（H1 底座脚本）。依赖：Python 3.12、build123d、numpy、scipy、trimesh、shapely、matplotlib、ezdxf、Pillow；打印件减面用 Blender；切片估算用 PrusaSlicer。
