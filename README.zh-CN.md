<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo-dark.svg">
    <img src="brand/logo-light.svg" alt="RealWorldClaw" width="120">
  </picture>
</p>

<h1 align="center">RealWorldClaw</h1>

<p align="center"><strong>由 AI 自主衍生的物理形态</strong></p>

<p align="center">
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/ci.yml"><img src="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/codeql.yml"><img src="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/codeql.yml/badge.svg" alt="CodeQL"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/releases"><img src="https://img.shields.io/github/v/release/brianzhibo-design/RealWorldClaw?include_prereleases" alt="版本发布"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="软件许可"></a>
  <a href="LICENSING.md"><img src="https://img.shields.io/badge/hardware-CERN--OHL--W--2.0-teal" alt="硬件许可"></a>
</p>

<p align="center">
  <a href="README.md">English</a> &nbsp;·&nbsp;
  <strong>简体中文</strong>
</p>

<p align="center">
  <a href="https://realworldclaw.com">官网</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/releases">版本发布</a> &nbsp;·&nbsp;
  <a href="AGENTS.md">AGENTS.md</a> &nbsp;·&nbsp;
  <a href="https://realworldclaw.com/llms.txt">llms.txt</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/discussions">讨论区</a> &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">参与贡献</a>
</p>

> **状态（持续迭代 · 设计阶段）：** RealWorldClaw 正在持续开放开发中，**欢迎外部硬件开发者、创客与 AI Agent** 打印打样、桌面实测并回传实测数据。本仓库当前所有内容均为设计、仿真或软件草案——**尚未制作、打印或在真机上测试任何实物**，也**无任何安全认证**，使用风险自担。

以 AI 为大脑，以桌面 3D 打印与开放磁吸接口为骨骼与神经，RealWorldClaw 让机器人的物理形态不再被工厂模具写死，而是随智能持续演化。仓库的核心由三部分组成：一套开放的模块标准（[v2 草案](docs/specs/rwc-module-standard-v2-draft.zh.md)，`20 × 20 mm` `1U` 8 触点磁吸接口 + 电气规则 + 1-Wire 96 字节 EEPROM 识别与协议）、一套模型无关的纯 Rust 实时控制栈（[`rwc-pilot`](software/rust-pilot/README.md)），以及首个全形态轮式人形衍生序列（[**RWC-H1A**](hardware/humanoid-a/README.md)）。打印件面向普通桌面 FDM 打印机（`0.4 mm` 喷嘴、PLA/PETG、`0.00 g` 自动支撑）；触点定位严格由电路板与金属件保证，不受打印公差影响。

---

## 旗舰硬件与极简雕塑器官视觉总览（`CAD Render · Unprinted`）

仓库旗舰外观设计遵循 [`RWC-ID-CMF-001`](docs/design/RWC-ID-CMF-001.md)（**Rev 1.1 连续顺滑曲面与去冗余细则**：`R >= 5 mm` 丝绒哑光火山炭黑 `PETG-CF` 壳体、缎面暖钛 `#9B958C` 转轴与舵盘、零方盒装甲与贴纸、仅保留单枚朱砂红 `#D9381E` 基准点）。前往 [**realworldclaw.com**](https://realworldclaw.com) 可在浏览器中实时体验 **3 模态交互仿真**（真实 G-Code 切片打印、运动学快换装配与 `RWC-ORB S1` 球体展开）。

### 旗舰形态 — `RWC-ORB S1` `Ø200 mm` 球体折叠桌面 AI 形态（`CAD Render · Unprinted`）

| 完整闭合球体（`Ø200 mm` · `t = 0.00`） | 半球瓣对称展开（`t = 0.55` · `115°`） | 5-DOF 工作态与 Gen 2 新月爪（`t = 1.00`） |
|---|---|---|
| ![RWC-ORB S1 完整球体 — CAD Render Unprinted](hardware/orb-s1/renders/orb_closed_sphere.jpg) | ![RWC-ORB S1 中段展开 — CAD Render Unprinted](hardware/orb-s1/renders/orb_unfolding_mid.jpg) | ![RWC-ORB S1 工作展开态 — CAD Render Unprinted](hardware/orb-s1/renders/orb_open_active.jpg) |

*`CAD Render · Unprinted`：直接由 4 个 `PrusaSlicer 2.9.4` 实切 `0.00 g` 支撑闭流形 PETG STL 1:1 渲染（[`hardware/orb-s1/`](hardware/orb-s1/README.md)：下球壳 `239.28 g`、双侧上球瓣各 `175.31 g`、大臂 `15.48 g`、前臂 `12.66 g`）。已通过几何与力学验算：16 组三维布尔球内收容零干涉（`0.000000 mm³`，`R_max = 86.75 mm <= 92.0 mm`）、最劣肩轴静态力矩占 `STS3215` 堵转 `23.1%`（`0.693 N·m`，`150 g` 负载 @ `252 mm`）、静态抗倾覆 `SF_tip = 2.52 >= 2.20`（`1,450 g` 环形钢配重），配套浏览器仿真数据（[`orb_fold_sim_data.json`](hardware/orb-s1/sim/orb_fold_sim_data.json)、[`orb_gcode_sim_data.json`](hardware/orb-s1/sim/orb_gcode_sim_data.json)）；目前处于未打印设计阶段，尚未实体打印或桌面舵机实测。*

### 赛道 1 — 极简雕塑纯 3D 打印零磁铁物理器官编译器（`CAD Render · Unprinted`）

| 爆炸 CMF 装配图（`6.03 g` 胶囊腕座 · `2.08 g` 测试片 · `9.40 g` Gen 2 夹爪） | Gen 1（`7.32 g` 光滑基线）→ Gen 2（`9.40 g` / `43.8 分钟`、`112°` 渐缩波浪新月） |
|---|---|
| ![爆炸 CMF 装配图 — CAD Render Unprinted](hardware/organ-compiler/renders/organ_exploded_cmf.jpg) | ![Gen 1 与 Gen 2 进化对比 — CAD Render Unprinted](hardware/organ-compiler/renders/organ_gen1_vs_gen2.jpg) |

*`CAD Render · Unprinted`：由顺滑曲面重设计后的 1:1 可打印闭流形 STL 渲染（[`hardware/organ-compiler/`](hardware/organ-compiler/README.md)，`PrusaSlicer 2.9.4` 实测 `0.00 g` 自动支撑、`0.000 mm³` 8 组装配干涉，配套 [`212 KB` 交互式 `.glb`](hardware/organ-compiler/renders/organ_mated_assembly.glb) 与真实 G-Code / 运动学装配浏览器仿真数据 [`gcode_sim_data.json`](hardware/organ-compiler/sim/gcode_sim_data.json)、[`assembly_sim_data.json`](hardware/organ-compiler/sim/assembly_sim_data.json)）；目前尚未实体打印或实机抓取。*

---

## 15 秒看懂整体架构

```mermaid
graph LR
    subgraph Brains["AI 大脑、策略与人工遥操（零厂商绑定）"]
        B1["MCP 客户端<br/>Antigravity · Claude · Cursor"]
        B2["VLA / 策略服务<br/>OpenPI (pi0/pi0.5) · HTTP"]
        B3["VLM / 遥操<br/>Skydive UI · 本地 VLM · 人工"]
    end

    subgraph Pilot["rwc-pilot（纯 Rust · 零 unsafe · 200 Hz 实时环）"]
        P1["安全监督器<br/>未解锁 / 已解锁 / 急停 E-STOP<br/>POWER-001 15 A / 25 A 保护"]
        P2["机型配置与运动学<br/>RWC-H1A · 独立隔离 SO-101（main）"]
        P3["数据、器官闭环与桥接<br/>organ_trial.v1 · MCAP · Foxglove<br/>LeRobot v3 · UDP dora/ROS 2"]
    end

    subgraph Targets["当下可跑仿真 · 开源硬件设计（CERN-OHL-W-2.0，未打板未实物验证）"]
        T1["主机仿真与协议回环<br/>无头仿真 · 虚拟飞特总线<br/>MuJoCo Menagerie · Genesis · h-core"]
        T2["AI 物理器官演化闭环<br/>零磁铁 SO-101 快换腕座（纯 3DP）<br/>安全 rwc-print MCP · Gen 1 -> Gen 2"]
        T3["v2 1U 磁吸模块与 Stage-0A<br/>env-sense-1u · tof-prox-1u（14+）<br/>Stage-0A 单关节刹车台架 (~¥450)"]
    end

    B1 & B2 & B3 --> P1
    P1 --> P2 --> P3
    P2 --> T1
    P3 -. "试抓 -> 诊断 -> 打印（离线验通）" .-> T2
    T3 -. "自动识别规范（设计态）" .-> P2
```

---

## 两条 60 秒快速上手路径

### 路径 1 — 运行 `rwc-pilot` 与 AI 物理器官演化闭环（当前均已完成离线验证）

> **已发布 `v0.3.0` 与 `main` 主干现状对照：**
> - 四平台已发布的 **`rust-pilot-v0.3.0` 预编译二进制包**在构建时**未启用 `--features serial`**（仅含主机仿真与虚拟总线；直接传 `--feetech-port` 会提示需带 `--features serial` 从源码重编）。
> - **`main` 主干现已完整修复全部 3 项 `v0.3.0` 审计缺陷**：`--profile so101` 在状态栏、GUI 与 MCP（仅暴露 `8` 个 SO-101 工具、零 H1A 工具泄漏）全链隔离；新增限速 `FeetechLiveController`（`≤ 16 deg/s`）与 `rwc.organ_trial.v1` 试抓遥测；四平台发布流水线已启用 `--features serial`——**以上均在虚拟飞特总线与 PTY 串口回环下验通，实体桌面舵机、实体 3D 打印与实体抓取尚未开展实测**（不显式传入 `--mode hardware-armed` 时硬件口始终锁定）。

单文件纯 Rust 可执行程序（Apple Silicon 带 `--features serial` 无头版 `4.75 MiB` / `--features gui,serial` 桌面 GUI 版 `8.78 MiB`；全仓 `#![forbid(unsafe_code)]`；生产代码零 `.unwrap()`/`panic!()`），配套纯 3D 打印零磁铁物理器官编译器（[`hardware/organ-compiler/`](hardware/organ-compiler/README.md)）与安全打印机 MCP / 演化闭环（[`software/organ-loop/`](software/organ-loop/README.md)）：

```sh
# 1) 安装已发布的 v0.3.0 预编译包（macOS / Linux / 树莓派 5；主机仿真/虚拟总线构建）
curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh

# 检查本机环境、付费 API 门禁默认锁定状态与虚拟飞特总线回环
rwc-pilot --doctor
rwc-pilot --sim-demo-pick
rwc-pilot --profile so101 --sim-so101-bench

# 2) 校验 RWC-ORB S1 与离线 AI 物理器官演化闭环（Gen 1 平滑打滑 -> Gen 2 渐缩新月爪 + MockPrinter 安全门禁）
python3 -B hardware/orb-s1/verify_orb_s1.py
python3 -B hardware/organ-compiler/verify_organ_compiler.py
python3 -B software/organ-loop/test_organ_loop.py
python3 -B software/organ-loop/evolution_loop.py --synthetic-evolution-demo --json
```

Windows PowerShell 安装命令：

```powershell
irm https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.ps1 | iex
rwc-pilot --doctor
```

- **开箱对接主流具身生态**：LeRobot `v3`/`v2` 数据集导出、OpenPI（`pi0`/`pi0.5`）二进制 `msgpack_numpy` WebSocket 策略接入、**MCAP + Foxglove** 遥测、独立零膨胀 **`dora-rs` / ROS 2** UDP 桥接包（[`software/bridges/`](software/bridges/README.md)）、**MuJoCo Menagerie & Genesis** 仿真环境（[`software/sim-envs/rwc_h1a_env/`](software/sim-envs/rwc_h1a_env/README.md)），以及即装即用的 **Antigravity / MCP 插件包**（[`plugins/antigravity/`](plugins/antigravity/README.md)）。

### 路径 2 — 让 AI Agent 一句话衍生新 `1U` 磁吸模块或提交 PR

仓库原生面向 AI Agent 协作：每一条工程红线、开放任务与验证命令都已机器可读化。

1. 让你的编程 Agent（Antigravity、Claude Code、Codex、Cursor）阅读 [`AGENTS.md`](AGENTS.md)、[`AGENT_TASKS.json`](AGENT_TASKS.json) 与 [`skills/rwc-contributor/SKILL.md`](skills/rwc-contributor/SKILL.md)，或直接安装 [`plugins/antigravity/`](plugins/antigravity/README.md) 插件。
2. 复制 [`hardware/modules/_template/`](hardware/modules/_template/README.md)（参考完整 `1U` 样例 [`hardware/modules/env-sense-1u/`](hardware/modules/env-sense-1u/README.md)），从分配表挑选未占用的 `product_id`（`0x0103+`）。
3. 用单条差分门禁命令一次性跑完所有受影响校验（电路、CAD、物理计算、`verify_module.py` 与模块内置 `verify_*.py`、`ruff`、跨模块 ID 唯一性及诚实度红线）：

```sh
python3 -B scripts/agent_pr_gate.py --base origin/main --run
```

---

## 基于 RealWorldClaw 动手做实物（4 个切入点）

仓库目前尚未产出首台实体样机——**非常欢迎外部硬件开发者用桌面设备做出第一批真实测量数据，把子系统从 `Level 2`（设计/仿真）推进到 `Level 3`（台架实测）**：

| 切入路径 | 参考预算与打印耗材 | 你能验证什么 | 指南与实测提交通道 |
|---|---|---|---|
| **1. 纯 3D 打印零磁铁 `SO-101` 胶囊腕座与进化夹爪** | **`~¥5–¥15` + `2.08–9.40 g` PETG**<br>（`0.00 g` 支撑、零 PCB、零松散磁铁） | 先打印 [`so101_fit_coupon.stl`](hardware/organ-compiler/stl/so101_fit_coupon.stl)（`2.08 g` / `14 分钟`）验证 `STS3215` 舵盘孔位与 `39.8°` 燕尾间隙，再打印 [`so101_wrist_dock.stl`](hardware/organ-compiler/stl/so101_wrist_dock.stl)（`6.03 g`）与 Gen 1（`7.32 g`）/ Gen 2（`9.40 g` / `43.8 分钟`、`112°` 包角）铝罐夹爪并核验 [`a4_calibration_mat.svg`](hardware/organ-compiler/calibration/a4_calibration_mat.svg)。 | [器官编译器](hardware/organ-compiler/README.md) · [演化闭环](software/organ-loop/README.md) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **2. 旗舰 `RWC-ORB S1` `Ø200 mm` 球体折叠桌面 AI 形态** | **`~$206` 估 + `618 g` PETG**<br>（4 件 STL 全为 `0.00 g` 支撑，`<= 220 × 220 mm` 热床） | 打印下球壳（`239.28 g`）、双侧上球瓣（各 `175.31 g`）与两段连杆（`15.48 g` + `12.66 g`），装入 `5× STS3215` 与 `1,450 g` 环形钢配重，实测球内收纳间隙、`115°` 开合顺畅度与 `150 g` 负载抗倾覆裕量。 | [RWC-ORB S1](hardware/orb-s1/README.md) · [物料清单](hardware/orb-s1/bom.csv) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **3. 打样一款 `1U` 磁吸模块（`14+` 成人工程专用）** | **`~¥44–¥68` + `~3 g` PETG**<br>（`0.00 g` 打印支撑；含 `16 CFR Part 1262` 强磁警示） | 打印并试制 [`env-sense-1u`](hardware/modules/env-sense-1u/README.md)（`BME688`，含 KiCad 10 ERC/2L DRC=0 未制板 PoC）或 [`tof-prox-1u`](hardware/modules/tof-prox-1u/README.md)（`VL53L4CD`），或基于 [`_template/`](hardware/modules/_template/README.md) 衍生全新 `1U` 模块。 | [模块模板](hardware/modules/_template/README.md) · [提报新 1U 模块](.github/ISSUE_TEMPLATE/new-1u-module.yml) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **4. Stage-0A 单关节刹车台架与公差/归零夹具** | **`~¥450` + `~91 g` PETG**<br>（零定制 PCB，手机 `240 fps` 慢动作即可） | 实测 RWC-H1A 首要安全问题：单颗 `ST3215/STS3215` 在 `Open / 2.2 / 1.0 / 0.5 / 0 Ω` 泄放阻值下的断电反电势刹车、静态反拖力与 `0x28` 寄存器语义（配套 `analyze_drop_test.py`），并验证 `04-504`/`04-505` 夹具公差。 | [采购清单与 10 分钟实测包](hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md) · [归零夹具说明](hardware/humanoid-a/calib-jig/README.md) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |

---

## 第一个落地用法：采集核心

不需要整机形态即可先落地：把核心装在现有机械臂上作为示范数据**采集核心**，采集过程中实时识别并拦截坏数据、当场重采，直接导出为 LeRobot `v3`/`v2` 或 MCAP 数据集。

---

## 仓库目录总览

| 路径 | 内容 | 当前状态（未注明实测者均为设计/仿真值） |
|---|---|---|
| [`software/rust-pilot/`](software/rust-pilot/README.md) | 模型无关纯 Rust 实时控制栈（`#![forbid(unsafe_code)]`，含 `H1A` + 独立隔离的 `--profile so101` `8` 工具 MCP、`FeetechLiveController` 与 `rwc.organ_trial.v1`、OpenPI WS、LeRobot v3、MCAP/Foxglove、UDP 桥与可选 60 fps 桌面界面） | 已发布 `v0.3.0` 预编译包未启用 `--features serial`；`main` 主干已启用四平台 `--features serial` 并修复全部 3 项审计缺陷——目前仅在虚拟飞特总线与 PTY 回环下验通，实体桌面舵机实测待开展 |
| [`docs/design/RWC-ID-CMF-001.md`](docs/design/RWC-ID-CMF-001.md) · [`hardware/render-studio/`](hardware/render-studio/README.md) | 统一 **Style A 冷峻炭黑工业硬件** CMF 宪章（Rev 1.1 顺滑曲面与去冗余细则：`R >= 5 mm` 连续壳体、暖钛 `#9B958C`、单枚朱砂红 `#D9381E` 基准点、零方盒装甲与贴纸）、机器可读 `cmf_tokens.json`、可复用 Blender `5.3.1` 渲染工作室引擎（`rwc_studio.py`）与强制诚实渲染标注规范 | 已接入纯标准库 CI 校验（`verify_render_studio.py`） |
| [`hardware/orb-s1/`](hardware/orb-s1/README.md) | 旗舰 **`RWC-ORB S1`** `Ø200.0 mm` 球体折叠桌面 AI 形态：4 个 `0.00 g` 支撑 PETG STL（`239.28 / 175.31 / 15.48 / 12.66 g`）、16 组 `0.000000 mm³` 球内收容证明（`R_max = 86.75 mm <= 92.0 mm`）、`23.1%` 肩轴力矩占用（`0.693 N·m`）、`SF_tip = 2.52` 抗倾覆（`1,450 g` 配重）、浏览器展开与 G-Code 仿真数据（`sim/*.json`）、3 张工作室渲染图（`CAD Render · Unprinted`）与 `bom.csv` | 设计草案（`<= Level 2`）；已通过 `verify_orb_s1.py`、`manifold3d` 与 `PrusaSlicer 2.9.4` 切片校验，尚未实体打印或实机展开测试 |
| [`hardware/organ-compiler/`](hardware/organ-compiler/README.md) | 纯 3D 打印、**零松散磁铁**（规避 `16 CFR Part 1262`）极简雕塑 `SO-101` / `STS3215` 胶囊快换腕座（`6.03 g`）、`2.08 g` 试打测试片、5 类顺滑组合原语、Gen 1（`7.32 g`）→ Gen 2（`9.40 g` / `43.8 分钟`、`112°` 渐缩波浪新月）铝罐进化夹爪（`PrusaSlicer` `0.00 g` 支撑、`0.000 mm³` 干涉）、真实浏览器仿真数据（`sim/*.json`）、4 张渲染图（`CAD Render · Unprinted`）、`212 KB` 交互 `.glb`、FDM XY/Z 应力校验与 A4 标定垫 | 设计草案（`<= Level 2`）；已通过 `verify_organ_compiler.py`、`manifold3d` 与 `PrusaSlicer 2.9.4` 切片校验，尚未实体打印或实机抓取 |
| [`software/organ-loop/`](software/organ-loop/README.md) | 纯标准库安全打印机 MCP（`rwc-print` CLI 与 stdio MCP，对 Mock/Moonraker/OctoPrint/Bambu LAN 干跑构建器强制执行热床清空/解锁/耗材/时长/温度/水密/零支撑硬门禁）、A4 标定契约（`aruco_measure.py`）与确定性 Gen N → Gen N+1 失效演化引擎 | 仅经 `MockPrinter`、合成试抓包（`SYNTHETIC_TRIAL_NOT_REAL_HARDWARE`）、本机回环 HTTP 与本机 `PrusaSlicer` CLI 离线验证；尚未实机打印或实机抓取 |
| [`plugins/antigravity/`](plugins/antigravity/README.md) · [`AGENTS.md`](AGENTS.md) · [`AGENT_TASKS.json`](AGENT_TASKS.json) · [`skills/rwc-contributor/`](skills/rwc-contributor/SKILL.md) | Agent 原生协作层、Antigravity / MCP 插件包（默认 `--mode sim-only` 安全隔离）与单命令差分门禁（[`scripts/agent_pr_gate.py`](scripts/agent_pr_gate.py)） | 已接入本地与 CI 自动校验 |
| [`docs/specs/rwc-module-standard-v2-draft.zh.md`](docs/specs/rwc-module-standard-v2-draft.zh.md) · [`tools/spec-calc/`](tools/spec-calc/README.md) | 模块标准 v2（`2.0-draft.3`）：`20 × 20 mm` `1U` 8 触点磁吸接口、电气规范、96 B 1-Wire EEPROM 识别、`16 CFR Part 1262` 强磁安全附注与计算脚本 | 草案；未打板、未实测 |
| [`hardware/modules/_template/`](hardware/modules/_template/README.md) · [`hardware/modules/env-sense-1u/`](hardware/modules/env-sense-1u/README.md) · [`hardware/modules/tof-prox-1u/`](hardware/modules/tof-prox-1u/README.md) | v2 磁吸模块脚手架（含 `verify_module.py` 与 `product_id` 分配表）及参考 `1U` 模块（`env-sense-1u` BME688 含 KiCad 10 ERC/2L DRC=0 未制板 PoC；`tof-prox-1u` VL53L4CD 含 `IRQ` 与阶梯光窗壳） | 设计草案（`<= Level 2`）；`14+` 成人工程打样警示；未打印、未打板 |
| [`hardware/core-board/`](hardware/core-board/README.md) | v2 核心板 Draft A KiCad 10 原理图、ERC 报告与 BOM | 仅原理图（`0e/0w` ERC）；未布线、未打板 |
| [`hardware/humanoid-a/`](hardware/humanoid-a/README.md) · [`hardware/humanoid-a/id-v2/`](hardware/humanoid-a/id-v2/README.md) | **RWC-H1A** 轮式人形设计线：工程文档（`STATUS-001`、`SENSE-001`、`TRADEOFF-001`、`POWER-001`、`CONVENTIONS-001`、`BRINGUP-001`）、BOM、物理计算、MuJoCo Menagerie 分文件 [`description/`](hardware/humanoid-a/description/README.md)、已归档的 Rev 1.0 探索性外观概念研究 [`id-v2/`](hardware/humanoid-a/id-v2/README.md)（`5` 张标注 `ID v2 Concept CAD Render · Unbuilt` 的渲染图与 `verify_id_v2.py`）、[`bench-stage0/`](hardware/humanoid-a/bench-stage0/README.md)、[`calib-jig/`](hardware/humanoid-a/calib-jig/README.md)、[`bumper-ring/`](hardware/humanoid-a/bumper-ring/README.md) 及 10 个 KiCad 10 [`electronics/`](hardware/humanoid-a/electronics/README.md) 工程 | 设计草案（`<= Level 2`）；未打印、未装配；`id-v2/` 属已归档的外观与 CMF 探索研究，尚未并入 `STATUS-001` 机械公差栈；原理图全部 `0e/0w` ERC 与 `0/0 TBD-PINOUT`；已布线概念验证板均未打板（零 Gerber/PnP，切勿直接投产或上电） |
| [`hardware/taste-module/`](hardware/taste-module/README.md) · [`docs/research/robot-smell-and-taste/`](docs/research/robot-smell-and-taste/README.md) | 机器人嗅觉与味觉模块（P1 盐度探头、C1 胶囊、G1 气味头、零支撑三区 FDM 外壳、统一信号层与中英预印本） | 设计与仿真阶段；无实物验证 |
| [`software/humanoid-a/`](software/humanoid-a/README.md) | Python 标准库 `rwc_h1a` 守护进程/CLI/MCP 桥、4 套 C++17 主机单测固件、7 份清单与 5 份手册 | 仅主机仿真测试；未刷入真实 MCU |
| [`software/bridges/`](software/bridges/README.md) · [`software/sim-envs/rwc_h1a_env/`](software/sim-envs/rwc_h1a_env/README.md) | 独立 `dora-rs` / ROS 2 UDP 桥接包与 LeRobot / MuJoCo / Genesis `v1.7` 仿真环境适配器 | 主机仿真与回环测试通过 |
| `platform/` · `frontend/` · `mcp/` · `cli/` | 采集核心软件、官网前端（`realworldclaw.com`）、平台 MCP 服务与 CLI | 软件自测与仿真阶段；未在真机运行 |

---

## 开源协议

仓库内软件采用 [Apache-2.0](LICENSE) 许可，硬件设计（`hardware/`）采用 **CERN-OHL-W-2.0**，规范文档（`docs/specs/`）采用 **CC BY 4.0**（`rwc-module-standard-v1.md` 与派生 KiCad 符号库采用 **CC BY-SA 4.0**）。详见 [LICENSING.md](LICENSING.md)。
