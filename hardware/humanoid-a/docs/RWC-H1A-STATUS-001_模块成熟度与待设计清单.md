# RWC-H1A 模块成熟度与待设计清单

> 编号 RWC-H1A-STATUS-001，2026-12-24 更新。整台机器人还是设计稿：没有打印过零件，没有做出过电路板，软件只在电脑上跑过。下面的数字都是计算值或仿真值。

成熟度分五级：0 没有设计；1 有想法和几个数；2 有详细设计稿；3 可以下单或打印；4 做出来并测过。现在没有一项到 4 级。

排序先看会不会伤人、会不会卡住别的工作，再看缺多少设计。

## 还需要设计的模块

| # | 模块 | 级 | 差在哪 | 下一步 | 不买东西能做到哪 |
|---|---|---|---|---|---|
| 1 | 避障：人、障碍物、台阶边 | 2 | 传感器布置、感知板原理图、停车规则（核心板固件与模拟器）、感知主板主机参考固件（[`firmware/guard-board/`](../../../software/humanoid-a/firmware/guard-board/)，134 项主机及 `guard.cpp` 线协议对接测试通过）以及四象限防撞圈 3D CAD + 镀金微动 `Omron D2F-01F` 选型与 `+10 mm` 外包络取舍（[`bumper-ring/`](../bumper-ring/README.md)，`05-410`/`05-411` `0.00 g` 支撑、全行程零干涉）均已有设计稿；还差：RP2040/Pico SDK 上板移植、电路板布线、防撞圈 `+10 mm` 外扩同步回主底盘 CAD/代码、传感器支架与实件打印实测；黑色、透明、很细的东西可能看不见，要碰到才停；地面缺尖角的地方，轮子还会进去约 21 mm | 拍板防撞圈 `+10 mm` 外扩并同步底盘/代码常量；推进感知板 RP2040/Pico SDK 移植与 PCB 布线；用一只 VL53L5CX 和一只 VL53L4CD 量几种材料 | 上板移植代码、布线与软件同步都能做；防撞触发行程、看不看得见与真实功耗/时序要买件实测 |
| 2 | 安全停机：急停、刹车 | 2 | 急停改成两组触点两条切断路，断线等于按下，两条路互相核对；低电先收臂再断力；底盘失联 0.2 s 就停；四套断电掉臂制动定量对比已整理入 [`RWC-H1A-TRADEOFF-001`](RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md)（[`arm_tradeoff.py`](../calc/arm_tradeoff.py)），单关节落臂台架 `05-401`（[`bench-stage0/`](../bench-stage0/README.md)）、Stage-0A `~¥450` 一键采购与 10 分钟桌面断电刹车执行包（[`STAGE0A_SHOPPING_AND_TEST_PACK.md`](../bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md)）及 240 fps/测力计日志自动拟合脚本（[`analyze_drop_test.py`](../bench-stage0/analyze_drop_test.py)）均已备好。还差：断电后手臂自由落体砸头约 `704 N`（持 `300 g` `908 N`，上限 `130 N`），肩部弹簧消不掉、12 V 短接继电器+软垫为临界且未经真实舵机实测；轮子断电后自由滚，坡度超过 2.29° 会自己溜；倾角到 6° 停车（急刹时 6.8° 会先歪） | 按 `STAGE0A_SHOPPING_AND_TEST_PACK.md` 用单舵机台架实测反拖力矩、掉落速度与 12 V 先断后合短接刹车曲线，并用 `analyze_drop_test.py` 拟合数据决定 B2（短接+软垫）还是 B3（失电电磁抱闸）；轮子加断电制动 | 计算、台架 CAD、采购规程与拟合脚本均已完成；真实反拖力矩、发电刹车与软垫冲击力必须用一只实物舵机测 |
| 3 | 手臂 | 2 | 定量取舍表与脚本已完成（[`RWC-H1A-TRADEOFF-001`](RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md)、[`arm_tradeoff.py`](../calc/arm_tradeoff.py)）：基线在 `150 g` 下全部 `5/5` 常用作业姿态超 `1.5×/5 s` 收臂门槛（全姿态可持续上限仅 **`44.7 g`**），单加 `0.8 N·m` 弹簧或单换肘 `STS3250` 仍各余 `4/5` 超限，须 **`A1+A2` 组合**（`+146 g`、`+¥1,235.6`）才使 `150 g` 全姿态降至 `≤ 1.25×`；指尖最低离地 `216.4 mm`（捡不了地）；`850–900 mm` 台面仅出底盘前沿约 `43.6 / -15.0 mm` 且手掌上仰；两手指尖最近 `167.5 mm`（无法双手配合）；`200 mm` 升降虽解台面但使三点下坡急刹倾覆坡度跌至 `4.4° < 6.0°` | 在布 PCB 前拍板：采纳 `A1+A2` 保 `150 g` 持续负载，或将文档口径改实为持续 `≤ 40 g`；上臂第 6 轴与躯干升降留待下一结构版评估 | 方案取舍与计算已完成；温升与真实持续扭矩须实物验证 |
| 4 | 接口插头与电路板 | 2 | 10 个 KiCad 10 工程已清零 `TBD-PINOUT` 并导出 `10/10` 原理图 PDF（22 页）；`1/11`（[`passive-id-board/`](../electronics/passive-id-board/README.md)）已完成低风险 5 V 2 层确定性布线 PoC 并通过 `kicad-cli 10.0.9` DRC `0e/0w/0u` 与代码先行布局/连通性校验 [`pcb_placement_check.py`](../electronics/pcb_placement_check.py)（`UNFABRICATED PROTOTYPE — NOT YET BUILT`，`0` Gerber/`0` PnP）；其余 **`10/11` 块板**保持未布线机械起点 `.kicad_pcb` 模板（[`verify_pcb_templates.py`](../electronics/verify_pcb_templates.py)，0 走线/0 过孔/0 Gerber/0 PnP，严禁制板），投板前自检清单见 [`DFM-READINESS-001`](../electronics/DFM-READINESS-001.md)（[`check_dfm_bom.py`](../electronics/check_dfm_bom.py)）；还差：冻结 15 针暂定编号/焊盘坐标、改颈/腕插头防错键挡螺钉角度（台架版已改到 35/145/205/335°，这一版没改）、补齐 LCSC 料号与其余 10 块板真实布线及全部 Gerber/PnP | 先冻结针号和焊盘、改螺钉角度，再布面口板那一对（`port-boards-ab`），然后是核心板和电源板 | 布线、布局门禁、DFM 审计与检查都能做；插合与载流要打一对板才知道 |
| 5 | 电池、用电预算、充电、散热 | 2 | 整机四轨预算、电池包对比与热/续航核算已整理入 [`RWC-H1A-POWER-001`](RWC-H1A-POWER-001_电池选型与整机功率预算.md)（[`power_budget.py`](../calc/power_budget.py)）：推荐主选 **`P1_3S2P_21700`**（`10.8 V / 10.0 Ah / 108 Wh`，估算续航待机 `3.51 h` / 巡航 `1.48 h` / 双臂作业 `0.76 h` / 急停保活 `14.59 h`，`[计算]`），否决 `3S LiFePO4`（`9.6 V < 9.9 V`）；量化复现未限流 `33–38 A` 在 `9.9 V` 下拉跌 `VBAT_5V_IN` 至 `8.10 V < 8.51 V` UVLO 致 Pi 5 掉电，规划固件 `INA219` 持续 `≤ 15 A` / 瞬时 `≤ 25 A` 软限流、正式版 `W05` 升 `XT60` 消除 `12 V / 5 V` `XT30` 误插、消除 `D2 (SS54)` `0.4 V` 压降并将 `J10` 排气扇改为标配（半堵风道风温由 `72.8 °C` 降至 `51.8 °C` `[假设]`）。还差：固件软限流落地、`power-board` 改版（`XT60`/理想二极管/`J10` 并入 BOM）与实物电池/热箱测试 | 在 `h-core` 落地每口与总电流 `15/25 A` 软限流；改版 `power-board`（`W05 XT60` + `J10` 标配 + 去 `SS54` 压降）；实包测 `25 A` 瞬态压降与温升 | 预算、选型、固件与原理图改版都能做；真实温升、压降和续航要实物 |
| 6 | v2 小模块：传感、舵机、供电、显示、声音 | 1–2 | 五个旧模块还按二月的旧总线画，没有电路板；供电模块的外壳放不进 18650；已新建 v2 8 触点磁吸模块模板 [`hardware/modules/_template/`](../../modules/_template/README.md)（`module.json` + `verify_module.py`）与首款具体 1U 参考传感模块 [`hardware/modules/env-sense-1u/`](../../modules/env-sense-1u/README.md)（`RWC-MOD-ENV-1U`，`BME688` `0x76`、`35/55 mA`、`3.08 g` `0.00 g` 支撑 PETG 壳、估算 `¥68`、`96 B` EEPROM 与 `ident.py` 互检通过，[`verify_env_sense.py`](../../modules/env-sense-1u/verify_env_sense.py)）；但 `env-sense-1u` KiCad 10 原理图/ERC 与 v2 通用口板/焊盘板仍缺文件 | 停用五个旧模块；补齐 `env-sense-1u` KiCad 10 原理图/ERC，再画一块通用 v2 口板与焊盘板 | 原理图、ERC、外壳 CAD 与校验都能做；针头形状与实测读数要买样品 |
| 7 | 腕部相机和深度 | 1–2 | 腕部相机槽只留 10 mm，相机半块板要 12.5 mm；没有任何测距或深度相机 | 照台架版把相机移到法兰侧；选一种深度传感器 | 大部分能做；孔距要一只相机 |
| 8 | 触觉和力 | 1 | 全身只有每只夹爪里的一个称重梁；指尖、手腕、手臂都没有触觉 | 选指尖触觉垫和腕部力传感器，定量程、噪声、走线 | 方案能做 |
| 9 | 听觉 | 1 | 有带麦克风的声卡，但没有录音和识别的程序；没有回声消除 | 选带回声消除的麦克风板，做收音孔、录音、唤醒和识别 | 大部分能做 |
| 10 | 标定工具 | 2 | 纯 Rust 标定与芯片镜像工具链已实现并通过主机/虚拟总线测试（[`calibrate.rs`](../../../software/rust-pilot/crates/rwc-core/src/calibrate.rs)：`--find-port`、`--setup-motors`、`NAU7802` 两点称重求解、`DS28E07` 128 B 身份镜像 `--gen-id-blob` 与 `--sim-calibrate-bench`），另配 `04-504` 舵机槽宽量规（[`bench-stage0/`](../bench-stage0/README.md)）、**`04-505`（`K2`）免支撑手臂机械归零夹具**（[`calib-jig/`](../calib-jig/README.md)，`0°/90°` 综合 RSS 角误差 `0.407° < 0.50°`，`0.00 g` 支撑）与全机坐标系/正方向/线色总规范 [`RWC-H1A-CONVENTIONS-001`](RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md)（[`verify_conventions.py`](../description/verify_conventions.py) `18/18` 跨端一致）；还差：真实舵机/称重梁/EEPROM 上机实测与相机标定流程 | 在实物舵机、2 kg 称重梁与 `DS28E07` 上实测标定精度；补相机内/外参标定工具与实件验证 | 软件工具、量规与归零夹具 CAD 已完成；准不准要实物 |
| 11 | 吸盘手 V1 | 2 | 主机测试参考固件已写好（`software/humanoid-a/firmware/hand-v1/`，194 项检查通过），但未交叉编译、未上 STM32G030 真片，也没布 PCB；现用常开阀断电就松手 | 接 STM32CubeG0 上板实测；若需断电保压则换断电保持阀；画控制板 PCB | 固件移植、换阀选型和布线都能做；吸附与上板要实物 |
| 12 | 确认键和灯环 | 2 | 背部 `Φ16 mm` 瞬态按钮 + 5 V 共阳 RGB 灯环选型、防误触护圈安装座 `05-412`（对齐 `core-board-h J8`/`W09b`，`9.4 g` 零支撑）与估算 BOM（约 `¥29.9`）已加入 [`bumper-ring/`](../bumper-ring/README.md)；还差：后背外壳同步开孔、并入主 BOM 与实件打印/上电核对 | 在主躯干后背板补齐 `Φ16.3` D 孔与 `2 × M3` 孔位，并入主 BOM | 开孔与 BOM 同步都能做；按键手感与灯环亮度要实物 |
| 13 | 嗅觉与味觉 | 1–2 | 有论文、统一信号层（[`signal/`](../../taste-module/signal/README.md)，55 项主机测试）、`probe-board` 原理图、实验 1 步骤以及首版可 3D 打印三舱干湿隔离 8 触点磁吸外壳（[`CAD_README.md`](../../taste-module/CAD_README.md)，`RWC-TM-01`，`33.96 g` PETG、`0.00 g` 支撑、`0.000 mm³` 干涉，[`verify_taste_cad.py`](../../taste-module/verify_taste_cad.py)）；没有实物、`probe-board` 主机固件待补；手臂现在也够不到灶台 | 补齐 `probe-board` 主机参考固件；先做台式仪器，按 [`robot-smell-and-taste`](../../../docs/research/robot-smell-and-taste/) 的实验顺序走 | 论文、信号仿真、固件与外壳 CAD 已可离线做；实验 1 在厨房用实物就能做 |

## 要先定下来的四件事

1. 关节范围：软件里肩俯仰是 −20 到 120°，线束长度却按 −45 到 180° 算（`bom/cables.csv`）。以软件为准的话，线束余量要重算。
2. 触控笔笔尖怎么接地：原理图是 0 Ω 直接接 USB 地，FH-001 第 5.4 节要求串 100 kΩ–1 MΩ 加防静电器件。
3. 散热按多大电流算：计算书散热一节用 15 A，电流表是 27 A。
4. “持续 150 g”这句话：要么改数，要么先加弹簧或换舵机。

上述四项已由自动化审计脚本 [`../calc/status_conflicts.py`](../calc/status_conflicts.py) 接入 CI 实时追踪精确 `file:line` 现状（目前 `4/4 OPEN`），决策细节见 [`RWC-H1A-TRADEOFF-001`](RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md)。

## 设计上已经比较完整的

P1 夹爪和指尖口、四种面部、颈部、双轴承轮端、打印量规、`04-505`（`K2`）手臂机械归零夹具（[`../calib-jig/`](../calib-jig/README.md)，未打印/未实测），统一单一数据源 URDF / MuJoCo Menagerie 拆分模型（[`../description/`](../description/README.md)：纯机器人 `rwc_h1a.xml` 零光照/零地面/零关键帧 + `scene.xml` / `scene_tabletop.xml`，三层碰撞与 `condim="6"` 椭圆摩擦锥，四端运动学与 [`RWC-H1A-CONVENTIONS-001`](RWC-H1A-CONVENTIONS-001_坐标系与正方向和线色规范.md) `18/18` 跨源一致，未称重/未实测），`10/10` 原理图 PDF、`1/11` `passive-id-board` 2L 布线 PoC（`kicad-cli 10.0.9` DRC `0e/0w/0u`，`UNFABRICATED PROTOTYPE — NOT YET BUILT`，`0` Gerber/PnP）+ `10/11` 未布线机械起点 PCB 模板 + [`pcb_placement_check.py`](../electronics/pcb_placement_check.py) + [`DFM-READINESS-001`](../electronics/DFM-READINESS-001.md)（严禁制板），电池与整机功率/热预算（[`RWC-H1A-POWER-001`](RWC-H1A-POWER-001_电池选型与整机功率预算.md) / [`../calc/power_budget.py`](../calc/power_budget.py)），零 PCB 单舵机台架 + Stage-0A `~¥450` 采购/10 分钟刹车执行包与日志拟合器（[`../bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md`](../bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md)、[`../bench-stage0/analyze_drop_test.py`](../bench-stage0/analyze_drop_test.py)，未打印/未实测），首款 1U 磁吸环境模块 [`hardware/modules/env-sense-1u/`](../../modules/env-sense-1u/README.md) 与味嗅觉三舱外壳 [`hardware/taste-module/CAD_README.md`](../../taste-module/CAD_README.md)（均未打印/未打板），独立 `dora-rs` / ROS 2 UDP 桥接包（[`software/bridges/`](../../../software/bridges/README.md)）、LeRobot / Genesis 零安装仿真环境（`software/sim-envs/rwc_h1a_env/`），外部贡献、任务清单与差分单命令 PR 门禁入口（[`AGENTS.md`](../../../AGENTS.md)、[`AGENT_TASKS.json`](../../../AGENT_TASKS.json)、`scripts/agent_pr_gate.py`），以及固件、协议与 `rwc-pilot` 控制栈（[`rust-pilot-v0.2.0`](https://github.com/brianzhibo-design/RealWorldClaw/releases/tag/rust-pilot-v0.2.0) 四平台预发布，含 UDP 桥接 / OpenPI / MCAP + Foxglove WS / `ControlLease` & `SafetyRamp` / LeRobot v3.0 导出；电脑端与回环测试全部通过，条数见 PR-001 附录 A；**全部仍 `<= Level 2`，从未上过真机**）。`hardware/mvp-demo` 的零件都是现成货，现在就能搭。

## 建议顺序

1. 先按 [`RWC-H1A-TRADEOFF-001`](RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md) 拍板第 2、3 项及四项冲突（特别是 `A1+A2` vs 持续 `≤ 40 g`、防撞圈 `+10 mm` 外扩、散热风扇标配），并用 [`../bench-stage0/`](../bench-stage0/README.md) 单舵机台架实测断电掉臂与 12 V 短接刹车：未解决之前，手臂抬着时人不要站在下面。
2. 推进感知板固件的 RP2040/Pico SDK 移植，并顺手收尾插头螺钉角度与躯干后背确认键开孔。
3. 冻结接口针号/焊盘后，先布面口板那一对（`port-boards-ab`），再布核心板、电源板与其余子板。

依据是 2026-12-24 对全部设计文件的核对；力矩、伸展范围、断电掉臂、坐标系约定、PCB 模板与跨文档冲突均由仓库校验脚本实时重算。
