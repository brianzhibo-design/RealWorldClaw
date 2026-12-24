# RealWorldClaw Physical Organ Compiler (`hardware/organ-compiler/`)

> **项目诚实声明（Design-Stage Honesty Notice）**：本目录下的全部 CAD 模型、STL 网格、A4 标定垫与力学/切片数据目前均处于**设计阶段——尚未实机 3D 打印、尚未装机 `SO-101` / `STS3215` 舵盘、尚未开展实体抓取实测**。所有尺寸、干涉、应力与耗材/打印耗时数据均由本地 `manifold3d` / `trimesh` 几何计算与 `PrusaSlicer 2.9.4` 实际切片产出，首次实体打样必须先打印 `so101_fit_coupon.stl` 做孔位与燕尾槽实测验证。

面向桌面级 FDM 3D 打印机（`0.4 mm` 喷嘴、PETG/PLA、`220 × 220 mm` 热床）的**纯 3D 打印、零 PCB、零松散磁铁**机械器官编译器。直接对接 `Feetech STS3215` / `SO-101` 腕部舵盘，使同一只低成本机械臂能够按目标物体几何约束现场编译、打印并单手快换专用机械手爪/钩/铲/拨片。

---

## 1. 核心工程设计原则

1. **零松散磁铁安全架构（16 CFR Part 1262 规避）**：全程不使用钕磁铁，杜绝桌面与儿童环境的高危强磁铁吞咽隐患；锁紧全部由纯 3D 打印的 `39.8°` 自支撑燕尾滑轨 + XY 平面柔性悬臂卡扣完成。
2. **双标准 `STS3215` 25T 金属舵盘原生兼容**：基座同心布置两套错位 `45°` 的安装孔圆——标准 25T 舵盘 `4× M2 @ Ø16.0 mm BCD`（`0°/90°/180°/270°`）与微雪 `ST3215` `Ø19.2 mm` 金属圆盘 `4× M2 @ Ø12.0 mm BCD`（`45°/135°/225°/315°`），配 `Ø6.20 mm` 中心导向孔，两孔圈间实壁 `3.37 mm`。
3. **FDM 各项异性（XY vs Z 层间）结构对齐**：
   - 桌面 PETG 实测/设计保守许用应力：XY 平面连续挤出丝路 `σ_XY = 45 MPa`，Z 轴层间结合 `σ_Z = 20 MPa`（差距 `2.25×`）。
   - **腕部快换座的悬臂卡扣**与**全部 5 类器官的受弯臂/指/钩**均平贴热床（`min_z = 0.000 mm`）打印，使卡扣弹性弯曲和夹持主弯矩均沿高强度 XY 轮廓周线承载，而非跨 Z 层间拉裂。
4. **不可变快换根部（`organ_adapter_root`）**：所有 5 类原语共用同一套 `39.8°` 雄性燕尾接口（垂直斜面间隙 `0.25 mm`、底面间隙 `0.20 mm`、后端限位间隙 `0.25 mm`、卡扣凹槽清让 `0.40 mm`），全套 8 组 3D 布尔装配干涉检查严格为 **`0.000000 mm³`**。
5. **全系 `0.00 g` 支撑打印**：全部悬垂角 `39.8° < 45°`，经 `PrusaSlicer 2.9.4` 开启自动支撑（`--support-material --support-material-threshold 45`）实测 **`SUPPORT_BLOCKS = 0`（`0.00 g` 支撑）**。

---

## 2. 目录与文件清单

| 文件路径 | 作用说明 |
| --- | --- |
| [cad/organ_primitives.py](cad/organ_primitives.py) | 完整参数化 CAD 编译器（`so101_wrist_dock`、`so101_fit_coupon`、不可变 `organ_adapter_root`、5 大组合原语、FDM 各项异性应力/卡扣计算器、8 组 3D 布尔干涉自检与确定性 STL 导出） |
| [stl/so101_wrist_dock.stl](stl/so101_wrist_dock.stl) | `SO-101` / `STS3215` 纯 3D 打印快换腕座（双 BCD 孔位 + `39.8°` 雌性燕尾槽 + XY 平面柔性卡扣） |
| [stl/so101_fit_coupon.stl](stl/so101_fit_coupon.stl) | ~2 g 轻量试打测试片（同时验证双 BCD 螺丝孔配合与 `39.8°` 燕尾滑配间隙） |
| [stl/gen1_can_claw_smooth.stl](stl/gen1_can_claw_smooth.stl) | Gen 1 基线平滑铝罐夹爪（`Ø66.0 mm` 易拉罐，`3.0 mm` 宽松间隙、`2.4 mm` 根壁厚、无防滑齿） |
| [stl/gen2_can_claw_ridged.stl](stl/gen2_can_claw_ridged.stl) | Gen 2 进化防滑铝罐夹爪（`+1.2 mm` 锯齿微棱、间隙收紧至 `0.5 mm`、根壁加厚至 `3.8 mm + 2.0 mm` 加强筋、更大包角 `114°`） |
| [calibration/generate_mat.py](calibration/generate_mat.py) | 纯标准库确定性 A4 标定垫 SVG 生成器（支持 `--check` 逐字节校验） |
| [calibration/a4_calibration_mat.svg](calibration/a4_calibration_mat.svg) | 可直接 100% 比例打印的 ISO A4（`210 × 297 mm`）标定垫（4 枚标准 OpenCV `DICT_4X4_50` `50.0 mm` 角标 + `100.0 mm` 水平与 `50.0 mm` 垂直实尺校验条 + `Ø66.0 mm` 参考圆） |
| [verify_organ_compiler.py](verify_organ_compiler.py) | 纯 Python 标准库 CI 验证器（STL 闭流形半边水密检查、FDM 力学与 Gen 2 > Gen 1 断言、A4 SVG 结构校验、README 断链检测、`--json` 与 `--regen`） |

---

## 3. 五大组合式机械器官原语

均定义于 [cad/organ_primitives.py](cad/organ_primitives.py)（`PRIMITIVE_BUILDERS`），共用不可变 `organ_adapter_root` 并全部通过与 `so101_wrist_dock` 装配的 `0.000000 mm³` 3D 布尔干涉测试：

1. **`cylindrical_cradle_jaw`**：双臂包络式圆柱摇篮爪（支持平滑基线与锯齿防滑微棱、加强筋、可调包角与间隙；已导出 Gen 1 / Gen 2 实体 STL）。
2. **`finray_compliant_finger`**：一体式纯 3D 打印 Fin-Ray 柔性自适应夹指（薄柔肋栅结构，XY 平面打印保证柔顺弯曲不分层）。
3. **`thin_object_scoop_wedge`**：薄片/桌面贴地物体铲取楔（带侧护翼，用于卡片、平放零件与低矮薄物）。
4. **`narrow_gap_hook`**：细长窄缝伸入勾取钩（用于狭缝拉环、电线或细柄提手）。
5. **`switch_pusher_tip`**：带防滑十字纹理的刚性按键/拨动开关推杆头。

---

## 4. PrusaSlicer 2.9.4 切片实测数据（PETG, `0.2 mm` 层高, `0.4 mm` 喷嘴）

所有 4 个 STL 均经二进制网格验证：**单连通体（`bodies = 1`）、闭流形水密（`0` 未匹配半边）、`0` 重复顶点面、`min_z = 0.0000 mm`**，且全部由 `PrusaSlicer 2.9.4` 在开启自动支撑（`--support-material --support-material-threshold 45`，`1.27 g/cm³` PETG，gyroid 填充）下实测：

| STL 文件 | 尺寸 `X×Y×Z` (mm) | 面数 / 体积 | `3p / 20%` PETG (标准) | `4p / 30%` PETG (加强) | 自动支撑块 / 支撑耗材 |
| --- | --- | --- | --- | --- | --- |
| [so101_wrist_dock.stl](stl/so101_wrist_dock.stl) | `37.00 × 35.00 × 10.00` | `1,506` / `6.46 cm³` | **`6.38 g` · `40m 54s`** | `7.18 g` · `45m 12s` | **`0` / `0.00 g`** |
| [so101_fit_coupon.stl](stl/so101_fit_coupon.stl) | `21.42 × 31.50 × 5.80` | `1,202` / `1.90 cm³` | **`1.98 g` · `15m 29s`** | `2.15 g` · `16m 1s` | **`0` / `0.00 g`** |
| [gen1_can_claw_smooth.stl](stl/gen1_can_claw_smooth.stl) | `76.80 × 79.93 × 12.00` | `1,206` / `7.18 cm³` | **`7.56 g` · `36m 22s`** | `7.89 g` · `37m 43s` | **`0` / `0.00 g`** |
| [gen2_can_claw_ridged.stl](stl/gen2_can_claw_ridged.stl) | `76.99 × 86.49 × 12.00` | `1,694` / `10.93 cm³` | **`10.22 g` · `54m 54s`** | `12.02 g` · `1h 0m 12s` | **`0` / `0.00 g`** |

> **与 `software/organ-loop` 打印安全门禁兼容**：在 `software/organ-loop/printer_bridge.py` 默认 `3p / 20%` PETG 切片参数下，全部 4 个 STL 均严格满足 `<= 35.0 g`、`<= 60.0 min`（其中 `gen2_can_claw_ridged.stl` 实测 `9.90 g` / `48m 34s`）、`<= 220×220×200 mm` 及 `0.00 g` 支撑约束。

---

## 5. 力学验算：XY 柔性卡扣 & Gen 1 → Gen 2 铝罐夹爪进化对比

### 5.1 快换腕座 XY 悬臂卡扣（PETG, `E = 2000 MPa`, `σ_XY = 45 MPa`）

- 悬臂梁几何：`L = 22.0 mm`、厚度 `t = 2.20 mm`、Z 高度 `b = 6.00 mm`、齿深挠度 `δ = 1.60 mm`、导入角 `30°`、锁紧角 `68°`、燕尾悬垂角 `39.8°`。
- 根部应变 `ε = 1.09%`（`< 2.0%` 弹性疲劳限）、根部应力 `σ = 21.8 MPa`（**`SF_XY = 2.06 >= 2.0`**）。
- 单手推入锁紧力 **`4.6 N`**（`μ = 0.25`）；意外拔出力 **`34.3 N`**（即便在 `μ = 0.18` 低摩擦保守假设下仍达 **`23.0 N >= 15.0 N`** 目标）。

### 5.2 Gen 1 基线 vs Gen 2 进化版对比（目标：`Ø66.0 mm` 330 mL 铝罐）

| 指标 | Gen 1 平滑基线 (`gen1_can_claw_smooth.stl`) | Gen 2 防滑进化版 (`gen2_can_claw_ridged.stl`) | 进化意义 |
| --- | --- | --- | --- |
| 径向夹持间隙 (`jaw_gap_mm`) | `3.0 mm`（宽松易打滑） | **`0.5 mm`**（收紧 `-2.5 mm`） | 消除冷罐晃动与初始打滑 |
| 内壁防滑纹理 (`ridge_depth_mm`) | `0.0 mm`（纯光滑） | **`+1.2 mm` 锯齿微棱**（节距 `4.0 mm`） | 机械啮合替代低摩擦光滑接触 |
| 单侧包角 (`arm_arc_deg`) | `102.0°`（总包角 `204°`） | **`114.0°`**（总包角 `228°`） | 越过直径中线形成被动机械托抱 |
| 根部壁厚 / 加强筋 | `2.4 mm` / `0.0 mm` | **`3.8 mm` / `+2.0 mm` 加强筋** | 根部截面模量提升 `3.52×` |
| `@ 5 N` 弯矩应力 / `SF_XY` | `18.2 MPa` / `2.47`（通过） | `4.9 MPa` / `9.23`（通过） | 常规轻载均安全 |
| **`@ 10 N` 弯矩应力 / `SF_XY`** | **`36.5 MPa` / `1.23`（FAIL `< 2.0`）** | **`9.8 MPa` / `4.61`（PASS `>= 2.0`）** | 消除重载根部折断风险 |
| `@ 10 N` 最劣 Z 层间 `SF_Z` | `0.55`（FAIL） | **`2.05`（PASS `>= 2.0`）** | 即使误竖打也保留 `> 2.0` 安全系数 |

---

## 6. A4 标定垫使用说明（`calibration/a4_calibration_mat.svg`）

1. 使用浏览器或矢量软件将 [calibration/a4_calibration_mat.svg](calibration/a4_calibration_mat.svg) 打印在标准 **ISO A4（`210 × 297 mm`）** 白纸上，**务必选择“100% 实际大小 / Actual Size”，严禁开启“缩放以适合页面 / Fit to Page”**。
2. **打印后第一件事：物理钢尺校验**：用实体尺测量底部黑色 `100.0 mm` 水平校验条（须在 **`99.0 – 101.0 mm`** 内）及右侧 `50.0 mm` 垂直校验条（排查打印头 X/Y 缩放不一致）。
3. 将待抓取物体放于中央网格区（内含 `Ø66.0 mm` 易拉罐参考环），从正上方俯拍并保证 4 枚 `50.0 × 50.0 mm` `DICT_4X4_50` 角标（ID `0, 1, 2, 3`，中心矩形 `130.0 × 217.0 mm`）完整入镜，再输入 `software/organ-loop/aruco_measure.py` 生成毫米级目标约束 JSON。

---

## 7. 一键复现与验证命令

```bash
# 1. 纯标准库 CI 全量验证（STL 水密/体积/边界 + FDM 力学断言 + A4 标定垫校验 + README 断链）
python3 -B hardware/organ-compiler/verify_organ_compiler.py
python3 -B hardware/organ-compiler/verify_organ_compiler.py --json

# 2. 全量重算比对（需安装 manifold3d/trimesh/numpy：验证 4 个 STL 逐字节确定性 + 8 组 0.000 mm^3 3D 干涉）
/opt/homebrew/bin/python3.12 -B hardware/organ-compiler/verify_organ_compiler.py --regen

# 3. 单独校验 A4 标定垫 SVG 逐字节确定性
python3 -B hardware/organ-compiler/calibration/generate_mat.py --check
```
