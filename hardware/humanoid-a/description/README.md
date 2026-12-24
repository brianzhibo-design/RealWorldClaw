# RWC-H1A 统一机器人描述（URDF / MuJoCo Menagerie MJCF）

> **设计阶段计算模型声明（未打样 / 未实测）**
> 本目录中的 URDF 与 MuJoCo MJCF 均为 **2026-12 设计阶段的单一数据源计算模型**，整机质量 **`10.042 kg`**（`10,042 g`）直接读取自 [`calc-results.json`](../calc/calc-results.json)。RWC-H1A **从未 3D 打印、装配、称重或真机实测**：
> - 连杆质量与整机休息姿态质心对齐计算书，各连杆惯量张量采用**基本几何体解析近似**（均满足正定与三角不等式），待首件 CAD 实体导出 B-Rep 质量属性并实测称重后再替换；
> - 关节反射惯量（`armature = 0.0235 kg·m²`）与静摩擦（`frictionloss = 0.20 N·m`）同步自 [`sense_a.py`](../calc/sense_a.py)，堵转力矩取自舵机规格书与 `manifests/*.json`；**执行器 `kp`/`kv`/阻尼及接触摩擦系数为设计阶段仿真默认值，非真机辨识实测值**；
> - 本机无 `mujoco` Python 包的环境中，[`verify_description.py`](verify_description.py) 会完成全部静态 Menagerie 规范校验、XML/物理约束、引用完整性、四端几何一致性与 500 组随机 FK 校验，并在无 `mujoco` 环境下诚实报告 `SKIP`；在装有 `mujoco >= 3.0` 的环境中运行 `--mujoco-smoke` 即可执行全部 3 个 MJCF 文件的 `0.1 s` Halton 伪随机控制零警告稳定性校验；
> - 严禁仅凭仿真模型直接下发高扭矩或超载指令至实物舵机。

## 文件清单（MuJoCo Menagerie 规范目录）

| 文件 | 作用 | 说明 |
|---|---|---|
| [`generate_description.py`](generate_description.py) | 单一数据源生成器（仅 Python 标准库） | 从仓库现有运动学、清单、计算书与桌面场景源码确定性生成 4 份描述文件，支持 `--check` 逐字节漂移检查 |
| [`rwc_h1a.urdf`](rwc_h1a.urdf) | URDF 1.0 整机描述 | 55 个连杆、54 个关节（20 个活动关节 / 18 个独立自由度）、完整传感器坐标系与硬/软指尖 TCP，适用 ROS 2 / Isaac / Pinocchio / PyBullet / Genesis |
| [`rwc_h1a.xml`](rwc_h1a.xml) | **纯机器人 MuJoCo MJCF**（Menagerie 规范） | 仅含完整 H1A 机器人（24 个刚体、18 个执行器、79 个传感器、`nq = 27`）；**零 `<light>`、零地面、零桌面道具、零 `<keyframe>`**，可直接被任意外部场景或仿真器（MuJoCo / Genesis / LeRobot）安全 `<include>` |
| [`scene.xml`](scene.xml) | **标准空白工作室场景**（Menagerie 规范） | `<include file="rwc_h1a.xml"/>` + 天空盒/棋盘格地面/方向光 + 4 组全向轮地面接触对 + 6 个纯机器人关键帧（`nq = 27`, `nu = 18`） |
| [`scene_tabletop.xml`](scene_tabletop.xml) | **桌面抓取任务场景** | `<include file="rwc_h1a.xml"/>` + 与 [`scene.rs`](../../../software/rust-pilot/crates/rwc-core/src/scene.rs) 一致的桌面 `scene_table`、料盒 `scene_bin_a` 与 3 块自由立方体 + 12 组指尖–方块 `condim="6"` 接触对 + 6 个桌面关键帧（`nq = 48`, `nu = 18`） |
| [`verify_description.py`](verify_description.py) | 自动化校验与 Menagerie / 四端一致性门禁 | 递归解析 `<include>`、校验 Menagerie 静态规范（零 `<light>`、视觉/碰撞分层、`condim="6"`、关键帧越界检查）、500 组随机左右臂 FK、4 文件逐字节确定性，以及 `--mujoco-smoke` Halton 零警告稳定门禁 |
| [`verify_conventions.py`](verify_conventions.py) | 全仓坐标系与命名规范交叉校验 | 校验 URDF / MJCF 与软件/固件关节名、轴向及坐标约定一致性（`--check`） |
| [`LICENSE`](LICENSE) | 硬件开源许可证 | 原文无修改 `CERN-OHL-W-2.0`（对齐仓库 [`hardware/LICENSE`](../../LICENSE) 与 [`LICENSING.md`](../../../LICENSING.md)） |
| [`CHANGELOG.md`](CHANGELOG.md) | 描述包版本变更日志 | 记录 `v0.2.0` Menagerie 拆分与接触升级及 `v0.1.0` 初版 |
| `README.md` | 本说明文档 | 文件结构、Menagerie 拆分设计、接触与求解器配置、关键帧映射、已知冲突与复现命令 |

### 单一数据源上游

[`generate_description.py`](generate_description.py) 不硬编码第二份几何表，直接读取仓库已有权威文件（切勿手工编辑生成的 `.urdf` / `.xml`）：

- **Python 运动学 / 安全 / 避障几何**：[`kin.py`](../../../software/humanoid-a/rwc_h1a/kin.py)、[`safety.py`](../../../software/humanoid-a/rwc_h1a/safety.py)、[`guard.py`](../../../software/humanoid-a/rwc_h1a/guard.py)、[`world.py`](../../../software/humanoid-a/rwc_h1a/sim/world.py)
- **模块清单**：[`arm-h1a.json`](../../../software/humanoid-a/manifests/arm-h1a.json)、[`head-h1a.json`](../../../software/humanoid-a/manifests/head-h1a.json)、[`base-h1a.json`](../../../software/humanoid-a/manifests/base-h1a.json)、[`hand-p1.json`](../../../software/humanoid-a/manifests/hand-p1.json)
- **硬件计算书与感知/舵机参数**：[`calc-results.json`](../calc/calc-results.json)、[`sense_a.py`](../calc/sense_a.py)
- **Rust 桌面抓取场景与运动学对照**：[`scene.rs`](../../../software/rust-pilot/crates/rwc-core/src/scene.rs)、[`kin.rs`](../../../software/rust-pilot/crates/rwc-core/src/kin.rs)
- **核心板固件对照**：[`core.cpp`](../../../software/humanoid-a/firmware/h-core/src/core.cpp)、[`manifest_tables.hpp`](../../../software/humanoid-a/firmware/h-core/src/manifest_tables.hpp)

## MuJoCo Menagerie 拆分与接触设计

本目录遵循 `google-deepmind/mujoco_menagerie`（参考 `robotstudio_so101` 与 `aloha`）的资产组织规范：

1. **纯机器人 XML 严格隔离（`rwc_h1a.xml`）**：
   - 仅定义机器人本体（24 个刚体、18 个执行器、79 个传感器、内部连杆碰撞排除与对称夹爪耦合约束）；
   - **严禁包含 `<light>`、地面 `floor`、桌面/料盒/道具**，便于任何下游环境或仿真器直接 `<include file="rwc_h1a.xml"/>`；
   - **关键帧放置在场景文件中而非 `rwc_h1a.xml`**：MuJoCo 编译器在展开 `<include file="rwc_h1a.xml"/>` 时会将子文件内所有 `<keyframe>` 直接拼入父模型；若 `rwc_h1a.xml` 内含 27 维 `<keyframe>`，则添加 3 块 `<freejoint/>` 方块的 `scene_tabletop.xml`（`nq = 48`）在编译时会因 `key 0: invalid qpos size` 直接报错。参照 `mujoco_menagerie/robotstudio_so101` 模式，27 维纯机器人关键帧放于 [`scene.xml`](scene.xml)，48 维桌面任务关键帧放于 [`scene_tabletop.xml`](scene_tabletop.xml)。
2. **视觉 / 碰撞 / 夹爪指尖三层 `<default>` 隔离**：
   - `class="visual"`：`contype="0" conaffinity="0" group="2"`（纯渲染几何，零接触开销，可按渲染组独立显隐）；
   - `class="collision"`：`group="3" condim="3" friction="0.5 0.005 0.0001"`（机身/底盘/臂/桌面/料盒标准碰撞几何，无人工 `margin` 抬升）；
   - `class="collision_gripper"`：`group="3" condim="6" friction="1.0 0.005 0.0001" solref="0.01 1" priority="1"`（4 片 P1 夹爪指尖专用 6 维含扭转/滚动摩擦的高优先级接触几何）；
   - 求解器配置 `<compiler angle="radian" coordinate="local" inertiafromgeom="false" autolimits="true"/>` 与 `<option timestep="0.002" gravity="0 0 -9.81" integrator="implicitfast" cone="elliptic" impratio="10"/>`（椭圆摩擦锥提升低速捏持抗滑移稳定性）。
   - `scene_tabletop.xml` 中 12 组指尖–方块显式 `<contact><pair>` 使用各向同性 5 元摩擦系数 `friction="1.0 1.0 0.005 0.0001 0.0001"`（`condim="6"`, `solref="0.01 1"`），4 组轮–地显式 `<pair>` 保留全向轮侧向滚子低摩擦 `friction="0.5 0.04 0.001 0.0001 0.0001"`。

## 坐标系与整机摘要

- **机器人坐标系（Robot Frame）**：与 `kin.py`、`kin.rs`、`sense_a.py`、`core.cpp` 保持一致——`+X` 向右、`+Y` 向前、`+Z` 向上，原点位于底盘中心正下方的地面（`z = 0`）。
- **相机光学坐标系**：URDF 提供 `head_camera_link`（机器人系）与符合 REP-103 的 `head_camera_optical_frame`（`+Z` 向前、`+X` 向右、`+Y` 向下）；MJCF 提供 `head_rgb` 相机（垂直视场 `fovy = 95°`，与 `scene.rs` 一致）。
- **国际单位制（SI）**：长度 `m`、角度 `rad`、质量 `kg`、力 `N`、力矩 `N·m`、角速度 `rad/s`。
- **双臂自由度说明**：严格遵循仓库双 **5-DOF** 手臂运动学链（`s1` 肩俯仰、`s2` 肩侧摆、`s3` 肘俯仰、`s4` 腕俯仰、`s5` 腕旋转）；左臂在 `S = diag(-1, 1, 1)` 镜像下与右臂共享相同语义关节角，关节轴为 `(1,0,0), (0,-1,0), (1,0,0), (1,0,0), (0,0,-1)`，左右腕口均朝向 `Rx(π)`。

| 项目 | URDF (`rwc_h1a.urdf`) | 纯机器人 MJCF (`rwc_h1a.xml`) | 工作室场景 (`scene.xml`) | 桌面抓取场景 (`scene_tabletop.xml`) |
|---|---|---|---|---|
| 拓扑规模 | 55 `link` / 54 `joint`（20 活动，18 DOF） | 24 `body`，`nq = 27`，`nu = 18` | `<include>` + 地面/光照，`nq = 27`，`nu = 18` | `<include>` + 桌面/料盒/3 自由方块（29 `body`），`nq = 48`，`nu = 18` |
| 整机质量 | `10.042 kg`（精确对齐 `calc-results.json`） | `10.042 kg` | `10.042 kg` | 机器人 `10.042 kg` + 3 方块 `0.180 kg` |
| 休息姿态质心 (`rest`) | `(0.20, 4.30, 375.28) mm`（误差 `0.020 mm`） | 与 URDF 相同 | 与 URDF 相同 | 与 URDF 相同（机器人子树） |
| 光照 / 地面 / 场景道具 | 无 | **严格为零**（Menagerie 规范） | 方向光 + 棋盘格地面 + 4 轮地接触对 | 方向光 + 地面 + 桌面/料盒/3 方块 + 16 接触对 |
| 传感器 | 1 IMU + 1 相机（含光学帧）+ 20 ToF 固定帧 | 79 个（3 IMU + 54 关节 + 2 触力 + 20 ToF） | 继承 `rwc_h1a.xml`（79 个） | 继承 `rwc_h1a.xml`（79 个） |
| 关键帧 | — | 无（防 `<freejoint>` 场景维度冲突） | 6 个（`nq = 27`, `nu = 18`） | 6 个（`nq = 48`, `nu = 18`） |

### 关键帧对照表（`scene.xml` & `scene_tabletop.xml`）

| 关键帧名 | 对应 `kin.py` 姿态 | 双臂关节角 `(s1, s2, s3, s4, s5)`（度） | 夹爪开口 | 用途说明 |
|---|---|---|---|---|
| `home` | `rest` | `(10, -6, 40, -40, 0)` | 全开 `56 mm`（单指 `28 mm`） | Menagerie 默认首页休息姿态（与计算书 `rest` 一致） |
| `ready_manipulate` | `ready` | `(35, -8, 70, -15, 0)` | 全开 `56 mm` | 桌面操作预备姿态 |
| `safe_retract` | `down` | `(0, -6, 0, 0, 0)` | 全开 `56 mm` | 双臂下垂安全收拢姿态 |
| `zero` | — | `(0, 0, 0, 0, 0)` | 全开 `56 mm` | 运动学零位 |
| `reach` | `reach` | `(62, -6, 28, 0, 0)` | 全开 `56 mm` | 前伸姿态 |
| `table` | `table` | `(100, -8, 20, -30, 0)` | 全开 `56 mm` | 桌面俯探姿态 |

## 关节与执行器规格

关节反射惯量 `armature = 0.0235 kg·m²` 与静摩擦 `frictionloss = 0.20 N·m` 取自 [`sense_a.py`](../calc/sense_a.py)；执行器 `kp`/`kv`/阻尼为设计阶段仿真默认值（未真机标定）。

| 分组 | 关节名（URDF / MJCF） | 类型 | 行程范围 | 速度上限 | 堵转力矩 / 夹持力 | 舵机 / 备注 |
|---|---|---|---|---|---|---|
| 底盘全向轮 ×4 | `j_wheel_{fr,fl,rl,rr}` | 连续旋转 | 无限 | `4.712 rad/s`（45 rpm 空载；整机线速上限 `0.17 m/s`） | `2.94 N·m` | `ST3215` ×4，X 型 45°/135°/225°/315° 布置，MJCF 配 `act_wheel_*` 速度执行器 |
| 颈部偏航 | `j_neck_yaw` | 旋转 | `[-90°, +90°]` | `90°/s`（`1.571 rad/s`） | `2.94 N·m` | `ST3215`，`act_neck_yaw` |
| 颈部俯仰 | `j_neck_pitch` | 旋转 | `[-35°, +35°]` | `90°/s`（`1.571 rad/s`） | `2.94 N·m` | `ST3215`，`act_neck_pitch` |
| 肩俯仰 ×2 | `j_{r,l}_s1` | 旋转 | `[-20°, +120°]` | `24°/s`（`0.419 rad/s` Agent 默认） | `4.90 N·m` | `STS3250`（见下方 `STATUS-001` 冲突说明） |
| 肩侧摆 ×2 | `j_{r,l}_s2` | 旋转 | `[-70°, +5°]` | `24°/s`（`0.419 rad/s`） | `2.94 N·m` | `ST3215`；直臂大外展高载风险见计算书 |
| 肘俯仰 ×2 | `j_{r,l}_s3` | 旋转 | `[0°, +105°]` | `24°/s`（`0.419 rad/s`） | `2.94 N·m` | `ST3215` |
| 腕俯仰 ×2 | `j_{r,l}_s4` | 旋转 | `[-90°, +90°]` | `24°/s`（`0.419 rad/s`） | `2.94 N·m` | `ST3215` |
| 腕旋转 ×2 | `j_{r,l}_s5` | 旋转 | `[-150°, +150°]` | `45°/s`（`0.785 rad/s`） | `2.94 N·m` | `ST3215` |
| P1 夹爪指 ×4 | `j_{r,l}_finger_{a,b}` | 平动（对称耦合） | 单指 `[0, 28] mm`（总开口 `0–56 mm`） | 单指 `0.020 m/s`（总开合 `40 mm/s`） | `20.0 N` 硬指尖上限 | `finger_b` 随 `finger_a` 同步；碰撞体采用 `collision_gripper`（`condim="6"`）；软指尖（`finray`）在软件安全层限力 `8.0 N` |

## 传感器布置摘要

传感器几何坐标与倾角直接同步 [`sense_a.py`](../calc/sense_a.py) 与 [`guard.py`](../../../software/humanoid-a/rwc_h1a/guard.py)（详见 [`RWC-H1A-SENSE-001`](../docs/RWC-H1A-SENSE-001_避障与安全停机设计.md)）：

- **领口避障 ToF（12 路 `VL53L5CX`）**：半径 `r = 60 mm`；低环 8 路位于 `z = 236 mm`、仰角 `-20°`（`tof_collar_low_0..7`），高环 4 路位于 `z = 240 mm`、仰角 `+52°`（`tof_collar_high_0..3`）；MJCF 截断距离 `2.0 m`。
- **底盘悬崖 ToF（8 路 `VL53L4CD`）**：每轮罩 2 路（`fr`/`fl`/`rl`/`rr` 位于 45°/135°/225°/315°），局部偏移 `u = 217.6 mm`、`v = ±63.0 mm`、`z = 70.0 mm`、下倾角 `40°`（`tof_edge_0..7_*`），地面中心落点径向约 `276.34 mm`；MJCF 截断距离 `0.5 m`。
- **头部相机与 IMU**：头部相机位于头俯仰框架 `(47, 46, -6) mm`（与 `kin.py` `HEAD_CAM` 一致）；IMU 位于底盘 `(0, 0, 140) mm`（`imu_link` / `imu_site`）。
- **夹爪称重触力**：左右 P1 夹爪各配 1 个 `touch` 传感器（`r_grip_force`、`l_grip_force`），模拟称重梁夹持力反馈。

## 已知设计冲突与待定项（`STATUS-001`）

1. **肩俯仰 `s1` 行程冲突（[`STATUS-001`](../docs/RWC-H1A-STATUS-001_模块成熟度与待设计清单.md)「要先定下来的四件事」第 1 条）**：
   - 软件、清单与核心板固件（`kin.py`、`kin.rs`、`arm-h1a.json`、`manifest_tables.hpp`）均锁定 **`s1 ∈ [-20°, +120°]`**；
   - 线束表 [`bom/cables.csv`](../bom/cables.csv) 目前按 `[-45°, +180°]` 估算走线余量。
   - **本描述文件锁定与软件/清单一致的 `[-20°, +120°]`**；冻结线束前须确认口径并重算线束余量。
2. **持续负载与肩侧摆 `s2` 力矩余量**：按 [`calc-results.json`](../calc/calc-results.json) 与 `STATUS-001`，直臂大幅侧摆外展高载会逼近或超过 `ST3215` 堵转力矩；在仿真中做轨迹规划时应保留软件层的姿态与过流保护，勿仅靠执行器力矩上限替代整机安全检查。
3. **无实际 STL 网格依赖**：当前 URDF 与 MJCF 全部采用解析基本体（`box` / `cylinder` / `sphere`）以保证仓库开箱即用、不依赖大型二进制 STL 网格；待硬件构型解冻后可按需补充可选视觉网格。
4. **`scene_tabletop.xml` 方块初始坐标与 `scene.rs` 单一数据源一致性**：`scene_tabletop.xml` 逐字读取 [`scene.rs`](../../../software/rust-pilot/crates/rwc-core/src/scene.rs) 的 3 块 `34 mm` 方块初值（`red (190, 315)`、`teal (194, 362)`、`amber (224, 336)` mm），三者中心距均 `≥ 39.7 mm`，但 `teal` 与 `amber` 的轴对齐包络存在 `4 mm × 8 mm` 角部重叠；在 MuJoCo 首次步进时会由 `solref="0.01 1"` 平滑推开约 `4 mm`，后续若上游 `scene.rs` 调整方块间距，重跑 `generate_description.py` 即可自动同步。

## 复现、校验与仿真加载

以下命令均在仓库根目录运行（建议带 `-B` 以免生成 `__pycache__`）：

```sh
# 1. 从单一数据源重新生成 rwc_h1a.urdf / rwc_h1a.xml / scene.xml / scene_tabletop.xml
python3 -B hardware/humanoid-a/description/generate_description.py

# 2. CI / 漂移检查（确认仓库内 4 份描述文件与生成器逐字节一致）
python3 -B hardware/humanoid-a/description/generate_description.py --check

# 3. 完整自动化校验（Menagerie 静态规范 / 质量质心 / 500 组四端 FK / ToF 几何 / 4 文件确定性 / 自动探测 MuJoCo）
python3 -B hardware/humanoid-a/description/verify_description.py

# 4. 全仓坐标与关节命名规范校验
python3 -B hardware/humanoid-a/description/verify_conventions.py --check
```

在已安装 `mujoco`（建议 `>= 3.0`）的环境中运行实时 Halton 稳定门禁与交互式预览：

```sh
# 严格实时 MuJoCo Halton 0.1s 零警告稳定门禁（校验 rwc_h1a.xml + scene.xml + scene_tabletop.xml）
python3 -B hardware/humanoid-a/description/verify_description.py --mujoco-smoke

# 交互式打开空白工作室场景（支持切换 home / ready_manipulate / safe_retract / zero / reach / table）
python3 -m mujoco.viewer --mjcf=hardware/humanoid-a/description/scene.xml

# 交互式打开桌面抓取任务场景（含桌面、料盒 bin_a 与 3 块自由立方体）
python3 -m mujoco.viewer --mjcf=hardware/humanoid-a/description/scene_tabletop.xml
```

在 ROS 2 / Pinocchio / PyBullet / Isaac / Genesis 中可直接加载 `hardware/humanoid-a/description/rwc_h1a.urdf`（纯标准 URDF 1.0，无外部 `package://` 网格依赖），或在 Genesis / MuJoCo 自定义任务中直接 `<include file="rwc_h1a.xml"/>`（建议在 Genesis 中保留 `recompute_inertia=False` 以沿用计算书解析惯量）。

## 许可证

本目录位于 `hardware/` 下，以 **`CERN-OHL-W-2.0`**（SPDX: `CERN-OHL-W-2.0`）按现状（AS IS）提供，详见本目录 [`LICENSE`](LICENSE) 与仓库根目录 [`LICENSING.md`](../../../LICENSING.md)。
