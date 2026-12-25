# RealWorldClaw Physical Organ Compiler (`hardware/organ-compiler/`)

> **项目诚实声明（Design-Stage Honesty Notice）**：本目录下的全部 CAD 模型、STL 网格、工作室渲染图（均标注 `CAD Render · Unprinted`）、交互 `.glb`、浏览器仿真数据（`sim/*.json`）与 A4 标定垫目前均处于**设计阶段——尚未实机 3D 打印、尚未装机 `SO-101` / `STS3215` 舵盘、尚未开展实体抓取实测**。所有尺寸、干涉、应力与耗材/打印耗时数据均由本地 `manifold3d` / `trimesh` 几何计算与 `PrusaSlicer 2.9.4` 实际切片产出，首次实体打样必须先打印 `so101_fit_coupon.stl` 做孔位与燕尾槽实测验证。

面向桌面级 FDM 3D 打印机（`0.4 mm` 喷嘴、PETG-CF / PETG / PLA、`220 × 220 mm` 热床）的**极简雕塑工业设计（`R2-02 / R2-05` 克制美学）**机械器官编译器——纯 3D 打印、零 PCB、零松散磁铁，直接对接 `Feetech STS3215` / `SO-101` 腕部舵盘，使低成本机械臂能够按目标物体几何约束现场编译、无支撑打印并单手快换专用机械手爪/指/铲/钩/推杆头。

![SO-101 Capsule Wrist Dock + Tapered Scalloped Gen 2 Claw — Studio Hero](renders/organ_hero_mated.jpg)

---

## 1. 极简雕塑设计与核心工程原则（`R2-02 / R2-05` 克制重设计）

1. **连续顺滑的雕塑几何与克制 CMF**：
   - **腕部快换座（`so101_wrist_dock`）**：对称圆润胶囊轮廓（外圆角 `R >= 6.05 mm`、尾端 `R = 11.5 mm` 平滑弧、顶部 `1.45 mm` 四分之一圆角、底部 `<= 36°` 抗象脚自支撑收口），去除所有装饰性侧槽与分缝线；右侧柔性悬臂拨片整体齐平融入胶囊外廓，仅以温润弧面外探，并保留唯一一枚 `Ø2.2 mm` 基准触觉凹点（CMF 仅点缀一枚克制的朱砂红基准点 `#D9381E`）。
   - **Gen 2 进化新月夹爪（`gen2_can_claw_ridged`）**：彻底去除生硬的外凸阶梯凸缘、径向方块肋与尖锐锯齿，以连续平滑过渡的**变截面渐缩新月脊**（根部平滑扩肩过渡，`3.8 mm` 基准脊厚向圆润指尖优雅收细）提供真实弯矩刚度；内壁改用连续正弦波浪防滑纹（`1.15 mm` 振幅、圆润波峰，完美适配 `0.4 mm` 喷嘴且打印速度较旧版提升 `13 min`）。
   - **克制 CMF**：丝绒哑光火山炭黑 `PETG-CF`（`#1A1C1F`）+ 缎面暖钛（`#9B958C`）金属舵盘与 M2 紧固件 + 单枚朱砂红基准点（`#D9381E`），零贴纸、零多余标识。
2. **零松散磁铁安全架构（16 CFR Part 1262 规避）**：全程不使用钕磁铁，杜绝桌面与儿童环境的高危强磁铁吞咽隐患；锁紧全部由纯 3D 打印的 `39.8°` 自支撑燕尾滑轨 + XY 平面柔性悬臂卡扣完成。
3. **双标准 `STS3215` 25T 金属舵盘原生兼容**：基座同心布置两套错位 `45°` 安装孔圆——标准 25T 舵盘 `4× M2 @ Ø16.0 mm BCD`（`0°/90°/180°/270°`）与微雪 `ST3215` `Ø19.2 mm` 金属圆盘 `4× M2 @ Ø12.0 mm BCD`（`45°/135°/225°/315°`），均配 `2.0 mm` 深沉头孔与 `45°` 倒角 `Ø6.20 mm` 中心导向孔。
4. **FDM 各向异性（XY vs Z 层间）结构对齐**：桌面 PETG 保守许用应力 XY 平面 `σ_XY = 45 MPa`、Z 轴层间 `σ_Z = 20 MPa`。腕部快换座悬臂卡扣与全部 5 类器官受弯臂/指/钩均平贴热床（`min_z = 0.000 mm`）打印，主弯矩沿高强度 XY 轮廓周线承载。
5. **不可变快换根部 & 全系 `0.00 g` 支撑**：所有 5 类原语共用同一套 `39.8°` 雄性燕尾接口，全套 8 组 3D 布尔装配干涉检查严格为 **`0.000000 mm³`**；所有 4 个 STL 经 `PrusaSlicer 2.9.4` 自动支撑检查均为 **`SUPPORT_BLOCKS = 0`（`0.00 g` 支撑）**。

---

## 2. 工作室视图（1:1 真实可打印 STL 渲染）

### 2.1 Gen 1 平滑基线 vs Gen 2 渐缩波浪新月进化对比

![Gen 1 Smooth Baseline vs Gen 2 Tapered Scalloped Crescent](renders/organ_gen1_vs_gen2.jpg)

### 2.2 `39.8°` 燕尾快换、双 BCD 沉头紧固与 `2.1 g` 胶囊试打片爆炸图

![Exploded CMF Assembly — STS3215 CNC Horn, 4x ISO 4762 M2, Capsule Dock, Gen 2 Claw & Pill Fit Coupon](renders/organ_exploded_cmf.jpg)

### 2.3 胶囊腕座、试打片与五大雕塑原语模块化工具套件

![Modular Tool Kit — Capsule Wrist Dock, Pill Fit Coupon, and 5 Sculptural Organ Primitives](renders/organ_primitives_lineup.jpg)

---

## 3. 目录与文件清单

| 文件路径 | 作用说明 |
| --- | --- |
| [cad/organ_primitives.py](cad/organ_primitives.py) | 极简雕塑参数化 CAD 编译器（胶囊 `so101_wrist_dock`、圆润 `so101_fit_coupon`、不可变 `organ_adapter_root`、5 大顺滑原语、FDM 各向异性应力/卡扣计算器、8 组 `0.000000 mm³` 3D 布尔干涉自检与确定性 STL 导出） |
| [stl/so101_wrist_dock.stl](stl/so101_wrist_dock.stl) | `SO-101` / `STS3215` 纯 3D 打印胶囊快换腕座（`R >= 6.05 mm` 圆角 + 双 BCD 沉头孔 + `39.8°` 燕尾槽 + 齐平弧面 XY 柔性卡扣） |
| [stl/so101_fit_coupon.stl](stl/so101_fit_coupon.stl) | ~2.1 g 圆润胶囊试打测试片（同时验证双 BCD 沉头螺丝孔配合与 `39.8°` 燕尾滑配间隙） |
| [stl/gen1_can_claw_smooth.stl](stl/gen1_can_claw_smooth.stl) | Gen 1 基线平滑铝罐夹爪（`Ø66.0 mm` 易拉罐，`3.0 mm` 宽松间隙、`2.4 mm` 均匀薄壁、无防滑波纹） |
| [stl/gen2_can_claw_ridged.stl](stl/gen2_can_claw_ridged.stl) | Gen 2 进化渐缩波浪新月铝罐夹爪（`1.15 mm` 连续正弦防滑波纹、间隙收紧至 `0.5 mm`、`3.8 mm` 连续渐缩脊厚 + 顺滑扩肩、包角 `112°`） |
| [export_sim_data.py](export_sim_data.py) | 真实 `PrusaSlicer 2.9.4` G-Code 路径提取器与水密轻量化运动学装配数据导出脚本（支持 `--check` 逐字节校验） |
| [sim/gcode_sim_data.json](sim/gcode_sim_data.json) | 浏览器 60 FPS 实时打印仿真数据（`rwc.gcode_sim.v1`，`<= 280 KB`，由 `PrusaSlicer 2.9.4` 实切 `so101_wrist_dock` 与 `gen2_can_claw_ridged` 的真实 `G1 X Y Z E` 外轮廓与 20% gyroid 填充路径构成，`support_blocks = 0`） |
| [sim/assembly_sim_data.json](sim/assembly_sim_data.json) | 浏览器 60 FPS 实时装配运动学仿真数据（`rwc.assembly_sim.v1`，`<= 220 KB`，含 7 组 `0.1 mm` 量化水密三角网格与 4 阶段物理关键帧：舵盘对位 → `4× M2` 旋入 → `39.8°` 燕尾滑入及卡扣 `+1.60 mm` 挠曲回弹锁紧 → `Ø66 mm` 抱合） |
| [render_organ_studio.py](render_organ_studio.py) | `Blender 5.3.1` 轻量 `BLENDER_EEVEE`（`nice -n 19 -t 2` 单次低负载）工作室渲染与 `.glb` 导出脚本 |
| [renders/organ_hero_mated.jpg](renders/organ_hero_mated.jpg) | `1920×1200` 装配主视觉特写（`CAD Render · Unprinted`） |
| [renders/organ_gen1_vs_gen2.jpg](renders/organ_gen1_vs_gen2.jpg) | `1920×1080` Gen 1 vs Gen 2 雕塑结构演化对比图（`CAD Render · Unprinted`） |
| [renders/organ_exploded_cmf.jpg](renders/organ_exploded_cmf.jpg) | `1920×1200` 燕尾快换、M2 紧固件与 `2.1 g` 试打片爆炸 CMF 图（`CAD Render · Unprinted`） |
| [renders/organ_primitives_lineup.jpg](renders/organ_primitives_lineup.jpg) | `1920×1080` 胶囊腕座 + 试打片 + 5 大雕塑原语模块化工具套件全景图（`CAD Render · Unprinted`） |
| [renders/organ_mated_assembly.glb](renders/organ_mated_assembly.glb) | 轻量交互 PBR 3D 装配体（`<= 500 KB`，1:1 真实可打印 STL + 暖钛 `STS3215` 舵盘、`4× M2` 螺钉与单枚朱砂红基准点） |
| [calibration/generate_mat.py](calibration/generate_mat.py) | 纯标准库确定性 A4 标定垫 SVG 生成器（支持 `--check` 逐字节校验） |
| [calibration/a4_calibration_mat.svg](calibration/a4_calibration_mat.svg) | ISO A4（`210 × 297 mm`）标定垫（4 枚标准 OpenCV `DICT_4X4_50` `50.0 mm` 角标 + `100.0 mm` 水平与 `50.0 mm` 垂直实尺校验条 + `Ø66.0 mm` 参考圆） |
| [verify_organ_compiler.py](verify_organ_compiler.py) | 纯 Python 标准库 CI 验证器（STL 闭流形半边水密检查、FDM 力学断言、A4 SVG 校验、4 渲染图与 `.glb` 校验、`sim/*.json` 协议与边界校验、README 断链检测、`--json` 与 `--regen`） |

---

## 4. 五大组合式机械器官原语

均定义于 [cad/organ_primitives.py](cad/organ_primitives.py)（`PRIMITIVE_BUILDERS`），全系采用连续顺滑圆角与渐缩雕塑截面，共用不可变 `organ_adapter_root` 并全部通过单连通体水密、`PrusaSlicer 2.9.4` `0.00 g` 支撑及与 `so101_wrist_dock` 装配的 `0.000000 mm³` 3D 布尔干涉测试：

1. **`cylindrical_cradle_jaw`**：双臂包络式圆柱新月爪（支持平滑 Gen 1 基线与连续渐缩外脊 + `1.15 mm` 正弦波浪内壁的 Gen 2 进化版）。
2. **`finray_compliant_finger`**：圆拱横梁一体式纯 3D 打印 Fin-Ray 柔性自适应夹指（顺滑弧形外柔顺梁，XY 平面打印保证柔顺弯曲不分层）。
3. **`thin_object_scoop_wedge`**：流畅圆肩铲取楔（连续渐变弧面刃口与柔顺收口侧护沿，用于卡片、平放零件与低矮薄物）。
4. **`narrow_gap_hook`**：连续光滑 `180°` 圆弧弯颈变截面窄缝勾取钩（零生硬直角转折）。
5. **`switch_pusher_tip`**：顺滑收腰圆顶触控笔式刚性按键/拨动开关推杆头。

---

## 5. PrusaSlicer 2.9.4 切片实测数据（PETG, `0.2 mm` 层高, `0.4 mm` 喷嘴）

所有 4 个 STL 均经二进制网格验证：**单连通体（`bodies = 1`）、闭流形水密（`0` 未匹配半边）、`0` 重复顶点面、`min_z = 0.0000 mm`**，全部由 `PrusaSlicer 2.9.4` 在开启自动支撑（`--support-material --support-material-threshold 45`，`1.27 g/cm³` PETG，`3` 圈外墙，`20%` gyroid 填充，`printer_bridge.py` 默认参数）下实测：

| STL 文件 | 尺寸 `X×Y×Z` (mm) | 面数 / 体积 | `printer_bridge` 默认 (`3p/20%`) | 自动支撑块 / 支撑耗材 |
| --- | --- | --- | --- | --- |
| [so101_wrist_dock.stl](stl/so101_wrist_dock.stl) | `36.50 × 35.65 × 10.20` | `3,948` / `6.64 cm³` | **`6.03 g` · `35.35 min`** | **`0` / `0.00 g`** |
| [so101_fit_coupon.stl](stl/so101_fit_coupon.stl) | `22.40 × 32.20 × 5.80` | `2,782` / `2.13 cm³` | **`2.08 g` · `14.40 min`** | **`0` / `0.00 g`** |
| [gen1_can_claw_smooth.stl](stl/gen1_can_claw_smooth.stl) | `76.79 × 80.23 × 12.00` | `4,124` / `7.12 cm³` | **`7.32 g` · `32.27 min`** | **`0` / `0.00 g`** |
| [gen2_can_claw_ridged.stl](stl/gen2_can_claw_ridged.stl) | `75.11 × 84.80 × 12.00` | `8,088` / `10.58 cm³` | **`9.40 g` · `43.83 min`** | **`0` / `0.00 g`** |

> **与 `software/organ-loop` 打印安全门禁兼容**：在 `software/organ-loop/printer_bridge.py` 默认 `3p / 20%` PETG 切片参数下，全部 4 个重设计 STL 均严格满足 `<= 35.0 g`、`<= 60.0 min`（顺滑渐缩新月 `gen2_can_claw_ridged.stl` 实测 `9.40 g` / `43.83 min`，较旧版锯齿桁架版节省 `13.1 min` 切片路径时间）、`<= 220×220×200 mm` 及 `0.00 g` 支撑约束。

---

## 6. 力学验算：XY 柔性卡扣 & Gen 1 → Gen 2 铝罐夹爪进化对比

### 6.1 胶囊腕座 XY 悬臂卡扣（PETG, `E = 2000 MPa`, `σ_XY = 45 MPa`）

- 悬臂梁几何：`L = 22.0 mm`、厚度 `t = 2.20 mm`、Z 高度 `b = 6.00 mm`、齿深挠度 `δ = 1.60 mm`、导入角 `30°`、锁紧角 `68°`、燕尾悬垂角 `39.8°`。
- 根部应变 `ε = 1.09%`（`< 2.0%` 弹性疲劳限）、根部应力 `σ = 21.8 MPa`（**`SF_XY = 2.06 >= 2.0`**）。
- 单手推入锁紧力 **`4.6 N`**（`μ = 0.25`）；意外拔出力 **`34.3 N`**（即便在 `μ = 0.18` 低摩擦保守假设下仍达 **`23.0 N >= 15.0 N`** 目标）。

### 6.2 Gen 1 基线 vs Gen 2 进化版对比（目标：`Ø66.0 mm` 330 mL 铝罐）

| 指标 | Gen 1 平滑基线 (`gen1_can_claw_smooth.stl`) | Gen 2 渐缩波浪新月 (`gen2_can_claw_ridged.stl`) | 进化意义 |
| --- | --- | --- | --- |
| 径向夹持间隙 (`jaw_gap_mm`) | `3.0 mm`（宽松易打滑） | **`0.5 mm`**（收紧 `-2.5 mm`） | 消除冷罐晃动与初始打滑 |
| 内壁防滑纹理 (`ridge_depth_mm`) | `0.0 mm`（纯光滑） | **`1.15 mm` 连续正弦波浪纹**（节距 `6.4 mm`） | 柔和机械啮合且适配 `0.4 mm` 喷嘴高速顺滑挤出 |
| 外脊截面与过渡 | 均匀 `2.4 mm` 薄壁 | **连续渐缩新月脊（`3.8 mm` 基准、平滑扩肩）** | 纯截面惯性矩提升刚度，零生硬外肋/方块 |
| 单侧包角 (`arm_arc_deg`) | `102.0°`（总包角 `204°`） | **`112.0°`**（总包角 `224°`） | 越过直径中线形成被动机械托抱 |
| 根部壁厚 / 扩肩加强 | `2.4 mm` / `0.0 mm` | **`3.8 mm` / `+2.0 mm` 平滑扩肩** | 根部截面模量提升 `3.52×` |
| `@ 5 N` 弯矩应力 / `SF_XY` | `18.2 MPa` / `2.47`（通过） | `4.9 MPa` / `9.23`（通过） | 常规轻载均安全 |
| **`@ 10 N` 弯矩应力 / `SF_XY`** | **`36.5 MPa` / `1.23`（FAIL `< 2.0`）** | **`9.8 MPa` / `4.61`（PASS `>= 2.0`）** | 消除重载根部折断风险 |
| `@ 10 N` 最劣 Z 层间 `SF_Z` | `0.55`（FAIL） | **`2.05`（PASS `>= 2.0`）** | 即使误竖打也保留 `> 2.0` 安全系数 |

---

## 7. A4 标定垫使用说明（`calibration/a4_calibration_mat.svg`）

1. 使用浏览器或矢量软件将 [calibration/a4_calibration_mat.svg](calibration/a4_calibration_mat.svg) 打印在标准 **ISO A4（`210 × 297 mm`）** 白纸上，**务必选择“100% 实际大小 / Actual Size”，严禁开启“缩放以适合页面 / Fit to Page”**。
2. **打印后第一件事：物理钢尺校验**：用实体尺测量底部黑色 `100.0 mm` 水平校验条（须在 **`99.0 – 101.0 mm`** 内）及右侧 `50.0 mm` 垂直校验条（排查打印头 X/Y 缩放不一致）。
3. 将待抓取物体放于中央网格区（内含 `Ø66.0 mm` 易拉罐参考环），从正上方俯拍并保证 4 枚 `50.0 × 50.0 mm` `DICT_4X4_50` 角标（ID `0, 1, 2, 3`，中心矩形 `130.0 × 217.0 mm`）完整入镜，再输入 `software/organ-loop/aruco_measure.py` 生成毫米级目标约束 JSON。

---

## 8. 一键复现与验证命令

```bash
# 1. 纯标准库 CI 全量验证（STL 水密/体积/边界 + FDM 力学断言 + A4 标定垫 + 4 渲染图 & GLB + sim/*.json + README 断链）
python3 -B hardware/organ-compiler/verify_organ_compiler.py
python3 -B hardware/organ-compiler/verify_organ_compiler.py --json

# 2. 全量重算比对（需安装 manifold3d/trimesh/numpy + PrusaSlicer：验证 4 STL、A4 SVG 与 sim/*.json 逐字节确定性及 8 组 0.000 mm^3 3D 干涉）
/opt/homebrew/bin/python3.12 -B hardware/organ-compiler/verify_organ_compiler.py --regen

# 3. 轻量 BLENDER_EEVEE 工作室 4 图与交互 GLB 复现（低负载单次，约 15 秒）
nice -n 19 /Applications/Blender.app/Contents/MacOS/Blender -t 2 --background \
  --python hardware/organ-compiler/render_organ_studio.py -- --samples 32
```
