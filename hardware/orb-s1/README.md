# `RWC-ORB S1` — `Ø200.0 mm` Sphere-Foldable Desktop AI Body (`hardware/orb-s1/`)

> **项目诚实声明（Design-Stage Honesty Notice）**：本目录下的全部 CAD 模型、STL 网格、工作室渲染图（均标注 `CAD Render · Unprinted`）、BOM 估算、运动学/力矩/抗倾覆验算以及浏览器仿真数据（`sim/*.json`）目前均处于**设计阶段——尚未实机 3D 打印、尚未装机 `STS3215` 舵机与配重环、尚未开展实体开合或抓取实测**。全部三维干涉（`0.000000 mm³`）、球内收容半径（`86.75 mm <= 92.0 mm`）、舵机力矩占用（`23.09% <= 30%`）、抗倾覆安全系数（`SF_tip = 2.52 >= 2.2`）与 `0.00 g` 切片支撑数据均由本地 `manifold3d` / `trimesh` 几何引擎与 `PrusaSlicer 2.9.4` 实际切片复现验证。

休眠时完全收纳为一颗完整、克制的 **`Ø200.0 mm` 丝绒哑光火山炭黑球体**；唤醒时，双侧对称半球瓣沿缎面暖钛赤道转轴平稳展开 `115°`，由 5 颗 `Feetech STS3215` 舵机驱动的 5-DOF 胶囊机械臂自球心升起并前伸，末端原生兼容 [hardware/organ-compiler/](../organ-compiler/README.md) 双孔圆快换腕座与渐缩波浪新月爪。

![RWC-ORB S1 Closed Ø200 mm Matte Volcanic-Charcoal Sphere](renders/orb_closed_sphere.jpg)

---

## 1. 形态演化：完整球体 → 半球展翼 → 桌面工作态

### 1.1 中段展开态（`t = 0.55`，半球瓣沿暖钛枢轴对称打开）

![RWC-ORB S1 Mid-Unfold Clamshell Petals Parting](renders/orb_unfolding_mid.jpg)

### 1.2 完全展开工作态（`t = 1.00`，`232.5 mm` 有效前伸 + 末端器官夹爪）

![RWC-ORB S1 Active Unfolded Arm with Smooth Gen 2 Crescent Claw](renders/orb_open_active.jpg)

---

## 2. 核心工程设计与第一性原理验证

### 2.1 真实 3D 布尔球内收容证明（`cad/orb_kinematics.py --check-3d`）

- **球体包络**：外径 **`Ø200.0 mm`**（`R_out = 100.0 mm`），内腔半径 `R_in = 95.4 mm`，合拢状态在赤道与子午线处保留均匀 **`1.2 mm` 暗影分缝**；下球壳底部削平形成 **`Ø104.06 mm`** 稳定桌面承重平面（`Z = -85.40 mm`），前赤道嵌入微距视觉与 `VL53L4CD` ToF 烟熏光学窗及一缕极细暖琥珀光带。
- **16 组 3D 布尔零干涉验证**：在闭合态（`t = 0.0`），将 5-DOF 偏航/肩/肘/腕 `STS3215` 舵机包络（`45.2 × 24.7 × 35.0 mm`）、转盘、真实可打印 `orb_arm_link1`（`L1 = 92 mm`）、`orb_arm_link2`（`L2 = 84 mm`）及收纳态 `so101_wrist_dock` 包络置入闭合球壳（下球壳 + 左右上球瓣），实测：
  - 全部内部收纳零件最大顶点球半径 **`R_max = 86.75 mm <= 92.00 mm`**（相对收容包络保留 `5.25 mm` 裕量，相对内壳壁保留 `8.65 mm` 裕量）。
  - 全部 16 组三维布尔相交体积（含闭合球壳碰撞、两连杆折叠错位防撞、以及展开 `115°` 后球瓣与下球壳/展开臂避让）严格等于 **`0.000000 mm³`**。

### 2.2 舵机静态力矩与抗倾覆力学证明（`cad/orb_kinematics.py`）

- **末端触达半径**：活动工作态肩轴至夹持中心水平前伸 **`232.45 mm`**（最劣纯水平拉直前伸 **`252.00 mm`**）。
- **肩关节静态保持力矩（`150 g` 额定负载 @ 最劣 `252.0 mm` 水平伸展）**：
  - 计入真实切片连杆质量（`15.5 g + 12.7 g`）、肘部 `STS3215`（`55 g`）、腕部双 `STS3215`（`110 g`）、快换腕座与 Gen 2 夹爪（`28 g`）及 `150 g` 负载，最劣静态肩力矩 **`0.693 N·m`**。
  - 占 `STS3215`（`12 V` `3.00 N·m` 堵转）比例仅为 **`23.09% <= 30.0%`**（超 `4.3×` 静态裕量）。
- **抗倾覆安全系数（`Ø104.06 mm` 承重足环前缘 `Y_tip = -52.03 mm`）**：
  - 下球壳内部置入标准激光切割环形钢配重（`OD 118 × ID 54 × H 21.5 mm`，实算钢材容量 `1,459 g`，设计取 `1,450 g`），力学验算计入主体质量 `2.416 kg`（完整 [bom.csv](bom.csv) 含球瓣微舵机、钛转轴盖与紧固件共 `2,485.0 g` / `2.49 kg`）。
  - 稳定恢复力矩 **`1.132 N·m`** vs 最劣水平全伸倾覆力矩 **`0.448 N·m`** → 静态抗倾覆安全系数 **`SF_tip = 2.52 >= 2.20`（PASS）**。

---

## 3. PrusaSlicer 2.9.4 实切零支撑验证（PETG, `0.2 mm` 层高, `0.4 mm` 喷嘴）

全部 4 个桌面级可打印 STL 均满足 **`220 × 220 × 200 mm` 热床范围**、单连通体（`bodies = 1`）、闭流形水密（`0` 未匹配半边、`0` 重复顶点面、`min_z = 0.0000 mm`），并经 `PrusaSlicer 2.9.4` 开启自动支撑（`3` 圈外墙、`20%` gyroid 填充、`--support-material --support-material-threshold 45`）实测**零支撑**：

| STL 文件 | 打印姿态说明 | 尺寸 `X×Y×Z` (mm) | 面数 / 体积 | 实切耗材 / 耗时 | 自动支撑块 / 支撑耗材 |
| --- | --- | --- | --- | --- | --- |
| [stl/orb_base_hemisphere.stl](stl/orb_base_hemisphere.stl) | 赤道平面朝下倒扣打印，内腔 `<= 42°` 自支撑锥壁 | `191.60 × 199.39 × 84.80` | `9,356` / `398.11 cm³` | `239.28 g` · `18h 22m` | **`0` / `0.00 g`** |
| [stl/orb_shell_petal.stl](stl/orb_shell_petal.stl) (`×2`) | 子午线平面贴床打印，内穹 `<= 43°` 自支撑锥壁 | `99.40 × 199.95 × 95.20` | `4,358` / `400.94 cm³` | `175.31 g` · `13h 11m` | **`0` / `0.00 g`** |
| [stl/orb_arm_link1.stl](stl/orb_arm_link1.stl) | 侧面平贴打印（XY 纤维承载弯矩） | `115.00 × 24.99 × 11.00` | `2,668` / `25.18 cm³` | `15.48 g` · `1h 30m` | **`0` / `0.00 g`** |
| [stl/orb_arm_link2.stl](stl/orb_arm_link2.stl) | 侧面平贴打印，末端原生双 BCD 器官快换接口 | `105.50 × 22.00 × 9.50` | `3,468` / `18.34 cm³` | `12.66 g` · `1h 16m` | **`0` / `0.00 g`** |

---

## 4. 目录清单与浏览器 60 FPS 仿真数据

| 文件路径 | 作用说明 |
| --- | --- |
| [cad/orb_s1.py](cad/orb_s1.py) | `RWC-ORB S1` 参数化 CAD 编译器（生成 4 个 `0.00 g` 支撑 `Mesh64` 水密 STL，支持 `--check` 逐字节校验） |
| [cad/orb_kinematics.py](cad/orb_kinematics.py) | 纯标准库正运动学/舵机力矩/抗倾覆计算器 + `--check-3d` 16 组 `manifold3d` 布尔球内收容证明 |
| [export_orb_sim_data.py](export_orb_sim_data.py) | 浏览器 60 FPS 仿真数据导出器（实切 `PrusaSlicer 2.9.4` G-Code + 9 组水密轻量化网格与展开关键帧） |
| [sim/orb_fold_sim_data.json](sim/orb_fold_sim_data.json) | 球体开合与 5-DOF 展开仿真数据（`rwc.orb_fold_sim.v1`，`<= 280 KB`，9 组 `0.1 mm` 量化水密网格 + `10` 关键帧与实时力矩/半径遥测） |
| [sim/orb_gcode_sim_data.json](sim/orb_gcode_sim_data.json) | 真实 `PrusaSlicer 2.9.4` 切片路径仿真数据（`rwc.gcode_sim.v1`，`<= 260 KB`，`orb_shell_petal` 与 `orb_base_hemisphere` 外轮廓与 20% gyroid 填充，`support_blocks = 0`） |
| [render_orb_studio.py](render_orb_studio.py) | `Blender 5.3.1` 轻量 `BLENDER_EEVEE`（`nice -n 19 -t 2` 单次低负载）3 视图工作室渲染脚本 |
| [bom.csv](bom.csv) | 整机设计阶段 BOM 清单（4 个打印件实切克重 + `5× STS3215` + 环形钢配重 + 光学与控制估算） |
| [verify_orb_s1.py](verify_orb_s1.py) | 纯标准库 CI 验证器（STL 水密/边界、力学断言、`sim/*.json` 协议、3 渲染图、BOM 与 README 断链、`--json` 与 `--regen`） |

---

## 5. 一键复现与验证命令

```bash
# 1. 纯标准库 CI 全量验证（STL 水密/边界 + 力学证明 + sim/*.json + 3 渲染图 + BOM + README 断链）
python3 -B hardware/orb-s1/verify_orb_s1.py
python3 -B hardware/orb-s1/verify_orb_s1.py --json

# 2. 全量重算比对（manifold3d + PrusaSlicer：4 STL 逐字节校验 + 16 组 0.000000 mm^3 球内收容 + sim/*.json 校验）
/opt/homebrew/bin/python3.12 -B hardware/orb-s1/verify_orb_s1.py --regen

# 3. 轻量 BLENDER_EEVEE 3 视图复现（低负载单次，约 12 秒）
nice -n 19 /Applications/Blender.app/Contents/MacOS/Blender -t 2 --background \
  --python hardware/orb-s1/render_orb_studio.py -- --samples 32
```
