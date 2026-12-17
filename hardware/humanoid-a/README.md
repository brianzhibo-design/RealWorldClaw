# RWC-H1A 人形 A 版（设计稿）

> **2026-12 设计快照 / 暂停主动开发 · 安全与免责声明**
> 本目录为 **2026-12 设计快照，现已暂停主动开发**。RWC-H1A 仅为**实验性设计稿**，**从未 3D 打印、装配或真机实测**，**无任何安全认证**（非 CE、FCC、CCC 认证产品，亦非 ISO 协作机器人）。整机设计涉及约 **9.7 kg** 质量（`9,706 g`）、**846 mm** 高度、**9.5°** 最小三点静态倾覆角（展示姿态）、**18650 3S3P** 锂离子电池组（`11.1 V, 7.5 Ah, 81 Wh`，估价件）及大扭矩舵机，**不含人体、儿童或近距安全传感器**；且 H1A 所需自研电路板（核心板 H 版、电源板、A/B 面口板、各模块小板及选配 V1/T1 板）**在仓库内均无原理图、PCB 或 Gerber 文件**（[`hardware/core-board/`](../core-board/) 仅为 3 口 v2 小接口 A 版未布线原理图草案）。**请勿直接照本目录整机下单、打印全套约 489 小时打印件、装配或通电运行。** 所有文件按 [`LICENSING.md`](../../LICENSING.md) 所述许可证“按现状（AS IS）”提供，**使用风险自担**（本段为事实与风险提示，不构成法律意见）。
>
> **Status (2026-12 design snapshot, on hold) & Safety Disclaimer.** Active development is paused. This is an experimental design draft — never printed, built, or tested on real hardware — with **no safety certification** (not CE/FCC/CCC, not an ISO collaborative robot). It involves ~9.7 kg mass, 846 mm height, a 9.5° minimum 3-point static tipping angle, a 3S3P 18650 Li-ion battery pack, high-torque servos, no human/proximity safety sensors, and **no schematics, PCB layouts, or Gerber files** for any H1A custom PCB. **Do NOT order, 3D-print the full ~489 h kit, assemble, or power on directly.** Provided "AS IS" under the repository licenses; **use at your own risk** (not legal advice).

> **Summary.** RWC-H1A is the second design of the RWC wheeled humanoid: a printable "bone" exoskeleton around the H1 module core, a new head with swappable faces (F0–F3), and swappable hands on a magnetic wrist port (P1 parallel gripper with hard/soft fingertips, V1 suction hand, T1 stylus, and optional G1 universal 1/4"-20 camera/sensor mount, plus an optional J1 fingertip puller jig and K1 3-piece FDM calibration kit). It is a design draft: nothing has been printed or built and every number is a calculated design value. This directory holds drawings (PDF), BOM, calculation report and renders. Print files (STL/DXF) and the generator scripts are a separate release asset (see `assets/MANIFEST.md`). Robot software (daemon, firmware, MCP server, agent skill, manuals) is in [`software/humanoid-a/`](../../software/humanoid-a/). Hardware is CERN-OHL-W-2.0 (see the root `LICENSING.md`).

最后更新：2026-12-18。

## 是什么

一台带轮底盘的人形机器人的 A 版设计。和 H1 用同一套模块核心（底盘、臂、接口），外面是可打印的骨架外壳；头部前壳可换（4 种面），腕口可换末端（P1 夹爪、V1 吸盘手、T1 触控笔，以及选配 G1 1/4″-20 通用腕座），另提供选配 J1 硬指尖拔指夹具与 K1 打印校准套件（3 件免支撑试片）。

- `drawings/`：19 张工程图 PDF（总装、模块爆炸、模块连接、工程细节、躯干、头部、可换面部、手臂、P1/V1/T1/G1 四种腕口末端、指尖口、J1 拔指夹具、K1 打印校准套件、底盘、轮腿角、PC 裁切件展开）。
- `bom/`：物料清单（单台边际估价约 ¥9,471 / 精确 ¥9,470.8，其中页价占 35.9%，含 39 种 53 根线束，不含首台打样 NRE/MOQ；选配 G1 通用腕座约 ¥39、J1 拔指夹具约 ¥0.6、K1 打印校准套件约 ¥1.1，均不计入整机合计）、五金、线束、打印计划、选配件打印计划。
- `calc/`：计算书 RWC-H1A-JS-001（整机约 10.0 kg / 10,042 g，倾覆、扭矩、轮子、双 6806 轴承、散热、急停坡道滑行、螺钉等）。
- `renders/`：由三维模型渲染的效果图，不是实物照片。整机与底盘 6 张视图（`a_00_hero`、`a_01_front34`、`a_02_rear34`、`a_05_base34`、`a_06_baserear`、`fh_03_combo`）已于 2026-12-18 重渲染以匹配加宽后的双 `6806-2RS` 轮端（轮心距 `274.4 × 274.4 mm`）；其余 5 张局部特写保持原图。细节仍以 PDF 工程图为准。
- `assets/MANIFEST.md`：发布附件里的文件清单（打印用 STL、DXF、生成脚本与卡扣校核脚本 `cad/snap_calc.py`，共 165 条目）。
- **自研电路板原理图草案（`electronics/`）**：见索引 [`electronics/README.md`](electronics/README.md)（共登记 11 项 H1A 自研电路板；直接随仓库存放，未打入打印/CAD 压缩包）。目前 **6 项（5 个 KiCad 10+ 工程）**已有原理图草案：[`core-board-h/`](electronics/core-board-h/README.md)（核心板 H，9 页层次图）、[`power-board/`](electronics/power-board/README.md)（电源板，单页 A2，含双路独立 5 V 降压、`INA219` `0x45` 与 `W06b→J8`/`W07b→J9`）、[`port-boards-ab/`](electronics/port-boards-ab/README.md)（A/B 面 15 针 H 型口板，3 页）、[`arm-board/`](electronics/arm-board/README.md)（臂板，沿用肩球 `F32` `48.0 mm` 孔距）及 [`head-board/`](electronics/head-board/README.md)（头部板）。
- **状态提示**：上述全部电路板草案均需 KiCad 10+ 打开，**尚未运行 KiCad ERC**，含 `TBD-PINOUT` 占位符号，无 PCB/Gerber/PnP，**严禁制板或通电**；其余 **5 项**（底盘板 A、夹爪板 P1、V1 控制板、T1 与 G1 无源识别小板）仍未绘制。

换面换手的说明见 `software/humanoid-a/docs/RWC-H1A-FH-001_可换面部与手部.md`。

## 现在的状态

- 设计稿，没有打印过任何零件，没有实物；所有数值都是计算值。
- 物料清单的价格多数是估计，没有下过单。
- 臂部舵机按计算书，前伸/水平持 300 g 时肩 S1 / 肘 S3 约为额定值的 2.0–2.1 倍（短时峰值以内），腕俯仰 S4 约 1.17–1.21 倍，腕转 S5 约 0.01 倍（+20 mm 偏心约 0.07 倍）；肩侧摆 S2（默认 ST3215）在直臂外展至 `−70°` 时空手 / 150 g / 300 g 分别达 20.71 / 26.20 / 31.69 kg·cm（300 g 含线束**已超 30 kg·cm 堵转**）。**首台样机建议持续负载 ≤ 150 g，直臂侧摆限制在 `s2 ≥ −25°`（空手）/ `≥ −20°`（150 g）/ `≥ −17°`（300 g）**（常用命名姿态因 S1 抬起，S2 均 ≤ 4.49 kg·cm）。肩 S1 默认已用 STS3250，肘 S3 默认用 ST3215，两只 S3 升级 STS3250 约贵 ¥1,176（单只差价 ¥587.8 × 2，整机约 ¥10,646，按精确合计 ¥9,470.8 + ¥1,175.6）。

## 已知问题

1. **P1 硬指尖（RWC-H1A-04-011）r2 卡扣与 P1 装配缺陷已改，待首件实测**：硬指尖 r2 保持接口 10.9 × 16.3 mm、外宽 19.0 mm、臂厚 1.35 mm 与 TCP 108.5 mm 不变，改为臂宽 8.0 mm（`x ∈ [−4.2, 3.8]`）、背后让位槽 1.0 mm（顶 R0.50 切点 `z = 109.5 mm` / 槽顶 110.0 mm）、钩深 0.70 mm（变形 0.55 mm）、退出角 57.99°，并削平底面 `z = 96.6 mm` 及取消硬指口部倒角（贴床孤岛扩至 `1.35 × 8.00 mm`）。按 PETG E = 2000 MPa、μ = 0.20–0.30 精确 P-Δ 耦合校核：插入 **8.04–9.98 N**、拔出 **15.12–18.41 N**（叠 R0.50 柔度拔出 **13.68–16.71 N**；E = 1800 MPa 下 **12.31–15.04 N**），根部内侧名义应力 18.70–18.91 MPa（过顶平段 20.15 MPa / 1.01%；乘 `Kt ≈ 1.29–1.40` 约 24.39–26.47 MPa，R0.50 约 2.5 层阶梯，直立 PETG Z 向抗拉典型 20–35 MPa）。建议直立打印、加 5 mm brim（开口插口底面单层裙边打印后沿底口刮除）、不加内部/槽内支撑，首件先单件试打并实测 20–50 次插拔（目标拔出 ≥ 15 N），详见计算书第 16.10 节与 FH-001 第 9 节。同步修正 P1 滑块 `A52i` 热熔螺母底孔 `Φ3.5 → Φ3.15`、壳体 `04-001` 光轴轴向止位（−x 盲孔留 1.9 mm 背壁 + `+x` 竖直 `A57` M2×12 PT 挡钉 ×2/只），以及 `hardware.csv` `F34`（8 件）与 `F26/F28/F30/F31/F32` 已改标 `模型`（余 **2 项 12 件** `待补`：`F24` 8 件 / `F33` 4 件，见计算书第 16 节）。
2. 软指尖拔出力没算，首件要实测 ≥ 10 N。
3. 整机与底盘 6 张效果图（`a_00_hero`、`a_01_front34`、`a_02_rear34`、`a_05_base34`、`a_06_baserear`、`fh_03_combo`）已重渲染对齐加宽双 `6806-2RS` 轮端，其余局部特写（`a_08_upper34`、`a_10_head34`、`a_11_headside`、`fh_01_faces`、`fh_02_hands`）保持早期渲染；所有尺寸与细节仍以 PDF 工程图为准。
4. 物料清单里提到的腕口插头本体图 RWC-H1-06-002 画的是 H1 旧版（走线腔封着 1 mm 隔膜）；A 版用的是打通后的插头，打印文件在附件里。
5. 生成脚本已改为通过 `paths_a.py` 做便携路径解析（优先 `RWC_CAD_BASE`，其次同级 `../cad-base`，回退 `../h1d/cad`），并在独立解压的 `cad/` + `cad-base/` 布局下通过 `smoke_cad.py` 冒烟检查（`cad-base/` 零改动）；但附件仅含脚本，完整复跑 `calc_a.py` / `bom_a.py` 需先生成或补齐底座/A 版预构建元数据、STL 与 H1 底座 BOM，完整 STL 重新生成另需 CAD Python 虚拟环境与 PrusaSlicer。
6. 电源与电池余量（待原理图定型）：3S3P 18650 按标称 `11.1 V × 7.5 Ah = 83.25 Wh` 计（早期 81 Wh 系按 10.8 V 标称），须选 ≥ 10C 动力电芯 + ≥ 25–30 A 持续 BMS；肩口 12 V `TPS25982` 限流 8 A，而单臂峰值 8 A + P1 夹爪 2.5 A 叠加 10.5 A（须限制同时峰值 ≤ 8 A 或在原理图调高限流）；5 V 12 A 降压估算负载 11.7 A（仅余 0.3 A / 2.5%，建议为树莓派 5 拆独立 5 V/5 A 降压）；满放 9.9 V 舵机扭矩衰减未实测。
7. 打印与 PC 下料：`sternum` 胸框打印包围盒 218.4 × 192 × 18 mm（220×220 床 X 向仅余 0.8 mm/边），建议 ≥ 250×250 热床（或 45° 对角/拆件）；烟色 PC 胸窗与面罩勿用 CO₂ 激光切割（推荐 CNC 铣削、模切或刀刻折断并打磨抛边），OV2735 隔曲面烟色 PC 成像未实测。

8. 选配 G1 通用腕座（`RWC-TOOL-G1`，`04-300/301/302`，`TCP = 50.0 mm`，含插头净重 77.2 g / 含紧固件约 82 g，额定 300 g / 推荐持续 ≤ 150 g）、J1 拔指夹具（`04-400/401`，单件 0 支撑 PETG 8.47 g / 约 ¥0.64）与 K1 打印校准套件（`04-500/501/502/503`，3 件 0 支撑 PETG：6806 轴承配合规 `Φ29.96–30.04` / `Φ42.00–42.20`、8 孔热熔螺母与底孔试片 `Φ1.60–4.00`、`RWC-FT1` 指尖口测试座；合计 `15.27 g` / `1h 27m 9s` = `1.45 h` / 约 `¥1.15`，零紧固件）均为新增设计稿，尚未打样实测。建议在打印 16 h 轮舱（`05-012`）与整套 P1 前先打印 K1 校核水平孔补偿、轴承配合与 `04-011` r2 / `J1` 插拔手感。G1 需验证两级顺次搭桥成型与 `1/4″-20` 螺钉伸出量（4.9 mm，须用 Φ16–18 螺钉头或加平垫圈），300 g 水平直伸时 `S1` 达 1.60–1.69× 额定、`+50 mm` 质心时 `S3` 达 1.63× 额定（仅限短时）；J1 建议轻砂 `10.43°` 斜面层阶并在拆指时用食指顶住指身 `+y` 面（详见计算书第 6.2 节与图 `04-300`、`04-400`、`04-500`）。

9. **双 `6806-2RS` 轮端升级与 `F32` 臂板基准孔（2026-12-18，未打样实测）**：每轮改为双 `6806-2RS`（`30×42×7`，整机 `4 → 8` 只，跨距 `S = 17.0 mm`，悬伸 `a = 27.5 mm`），新增内/外圈隔套（`05-018/019`）与轮端压盖（`05-020`），轮心半径外移至 **`194.0 mm`**（轮心距 `274.4 × 274.4 mm`，整机深 `498 → 511 mm`，最坏三点静态倾覆角 `9.5° → 10.6°`）；峰值制动叠加 2 g 冲击下 `R₁ = 246.9 N`（对比 SKF `61806-2RS1` `C₀ = 2,900 N`，`s₀ = 11.7`）。**首件须先打 1 只试印环微调转接件 `Φ30.00 ± 0.02 mm` 过渡配合**，并**先购 1 只全向轮实测真实轮宽（市售 16–35 mm vs 模型 40 mm 名义包络）与孔距**后再打印/调整 `05-020` 与 `A10`（基线 `M3×50`）。肩球前半（`03-001`）已增设 2 根 `F32` 臂板基准立柱（`x = 118.0, z = 361.0/409.0`，孔距 `48.0 mm`，`M2×5 PA`），后续臂板 PCB 须沿用此孔距；`F24` 已剔除 4 处六面包覆关节的 16 件不可达背螺钉（改靠合壳与 `0.5–1.0 mm` 垫片压紧），仅留敞口腔 `S2/S7/S8` 8 件与 `F33` 4 件 `待补`（详见计算书第 5、16 节与图 `05-100`）。

10. **补齐核心板 H 线束、重算机内散热、坡道急停滑行与 20 mm 门槛（2026-12-18，未打样实测）**：按 `electronics/core-board-h/` 草案在 `bom/cables.csv` 补入 `W06b`（电源板 `J8` ↔ 核心板 `J6` `+5 V`，最大约 6.7 A，`16 AWG 150 mm` XT30，须与 `W05` 12 V 严格防呆防误插）、`W07b`（电源板 `J9` ↔ 核心板 `J7` 急停前 `VBAT` + `ESTOP_SENSE`，`28 AWG 3 芯 150 mm` GH1.25-3P）与 `W09b`（`J8` 背部确认键 + RGB 灯环，`26 AWG 6 芯 260 mm` GH1.25-6P），单价均为估算（合计 `+¥5.5`，线束 `36 → 39` 种、`50 → 53` 根、`¥231.3 → ¥236.8`，整机 `¥9,465 → ¥9,471` / 精确 `¥9,470.8`，质量沿用 `560 g` 线束总包估算仍为 `10,042 g`）。躯干自然对流散热按 `Pi 5` `5/12/25 W`、`5 V` 降压损耗（`η = 0.90/0.85`）、核心板、MOS/eFuse 与电池 `I²R` 重算：典型 **9.8–10.3 K**（`8.30–8.95 W`）、持续 **17.9–19.0 K**（`20.59–22.55 W`）、峰值 **30.6–32.2 K**（`46.00–49.82 W`，25 °C 室温平均风温 `55.6–57.2 °C`、35 °C 室温 `65.6–67.2 °C`；若线束遮挡 50% 通风则 25 °C 下达 `73.5–76.2 °C`，**已进入 PETG `Tg ≈ 70–80 °C`**），且局部热点更高、易触发 Pi 5 降频（`80–85 °C`）并逼近 18650 放电上限（`60 °C`），建议后背预留排气风扇/散热片升级位并做首台热电偶实测。急停自由滑行方面，平地仍为 `0.39 m/s²` / `37 mm`，但临界自溜坡度仅 **`arctan(0.04) = 2.29°`**：`5°` 坡净下坡加速度 **`0.464 m/s²`**（近似 `0.463 m/s²`，不计齿轮阻尼；`10°` 坡 `1.317 m/s²`），**首台须实测 `ST3215` 断电反拖力矩，未验证前严禁在坡面停放或运行**。最低离地间隙 `18.8 mm`（`pod_fr`）留 `3 mm` 余量后最大可越坎 **`15.8 mm`**，**不能越过 `20 mm` 门槛**（留余量差 `4.2 mm`，零余量仍差 `1.2 mm`）。详见计算书第 2、10、11、14 节。

## 怎么重新生成

附件 `RWC-H1A-print-and-cad.zip` 里有 `cad/`（A 版脚本）和 `cad-base/`（H1 底座脚本）。脚本通过 `cad/paths_a.py` 自动定位 `../cad-base`（也可用 `RWC_CAD_BASE` 环境变量覆盖，并兼容 `../h1d/cad`）。解压后可在 `cad/` 目录运行 `python3 -B smoke_cad.py` 做路径解析、全量语法编译与无副作用导入检查（补齐预构建元数据、STL 与 H1 底座 BOM 后加 `--require-full` 可复跑 `calc_a.py` 与 `bom_a.py`）；硬指尖 r2 耦合 P-Δ 卡扣校核脚本 `cad/snap_calc.py` 已随归档打包（共 165 条目），安装 `numpy` 后可独立运行 `python3 -B snap_calc.py` 复现计算书第 16.10 节数值。依赖：Python 3.12、build123d、numpy、scipy、trimesh、shapely、matplotlib、ezdxf、Pillow；完整重新生成打印件 STL 另需上述 CAD Python 虚拟环境，减面用 Blender，切片估算用 PrusaSlicer。
