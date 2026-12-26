<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo-dark.svg">
    <img src="brand/logo-light.svg" alt="RealWorldClaw" width="120">
  </picture>
</p>

<h1 align="center">RealWorldClaw</h1>

<p align="center"><strong>让每个 AI 拥有身体。</strong><br><sub>开源软件为本、硬件为用 &nbsp;·&nbsp; 服务于开源软件生态的 AI 衍生模块化硬件</sub></p>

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
  <a href="DECISIONS.md">方向决策</a> &nbsp;·&nbsp;
  <a href="docs/governance/RWC-GOVERNANCE.md">治理总则</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/releases">版本发布</a> &nbsp;·&nbsp;
  <a href="AGENTS.md">AGENTS.md</a> &nbsp;·&nbsp;
  <a href="https://realworldclaw.com/llms.txt">llms.txt</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/discussions">讨论区</a> &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">参与贡献</a>
</p>

> **状态（持续迭代 · 设计阶段）：** RealWorldClaw 正在持续开放开发中，**欢迎外部硬件开发者、创客与 AI Agent** 打印打样、桌面实测并回传实测数据。本仓库当前所有内容均为设计、仿真或软件草案——**尚未制作、打印或在真机上测试任何实物**，也**无任何安全认证**，使用风险自担。

**让每个 AI 拥有身体——开源软件为本、硬件为用。** RealWorldClaw 长期不变的核心是**开源实时控制与物理自演化软件栈及开放接口/协议**：模型无关的纯 Rust 实时控制运行时（[`rwc-pilot`](software/rust-pilot/README.md)）、安全门控物理器官演化引擎（[`organ-loop`](software/organ-loop/README.md)）以及开放的 MCP / Agent-to-Body 协议契约。**一切硬件物理形态——桌面机械臂（`SO-101` + `organ-compiler`）、轮式人形（`RWC-H1A`）、`1U` 磁吸传感模块（`v2`）以及未来的微型集群——都是服务于、验证并放大这套开源软件生态的参考物理载体**，借助普通桌面 FDM 3D 打印（`0.4 mm` 喷嘴、PLA/PETG、`0.00 g` 自动支撑）随智能持续演化，而不被工厂模具写死。

> **当前 30 天唯一聚焦方向（详见 [`DECISIONS.md`](DECISIONS.md)）：**
> - **唯一活跃物理载体主线（方案 ①）：** `SO-101` 纯 3D 打印零磁铁 [`organ-compiler`](hardware/organ-compiler/README.md) + [`organ-loop`](software/organ-loop/README.md) + [`rwc-pilot`](software/rust-pilot/README.md)（`--profile so101 --features serial`），并共用同一套约 `¥450` 的 `ST3215/STS3215` 桌面台架顺带完成 [`RWC-H1A` Stage-0A](hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md) 单关节断电刹车实测。选择它是因为它是成本最低、最快打通开源软件真机闭环的首个物理载体——**并非**将 RealWorldClaw 窄化为单一腕部配件。
> - **已暂停 / 未来物理载体（保留待接入同一开源软件栈）：** [`RWC-H1A`](hardware/humanoid-a/README.md) 整机（Stage-0A 之外）、[`v2` `1U` 磁吸模块](docs/specs/rwc-module-standard-v2-draft.zh.md)打板、[味嗅觉研究](hardware/taste-module/README.md)以及未来微型集群。完整活跃/暂停/否决清单见 [`DECISIONS.md`](DECISIONS.md)。

---

## 极简雕塑器官视觉总览（`CAD Render · Unprinted`）

机械外观设计遵循 [`RWC-ID-CMF-001`](docs/design/RWC-ID-CMF-001.md)（**Rev 1.1 连续顺滑曲面与去冗余细则**：`R >= 5 mm` 丝绒哑光火山炭黑 `PETG-CF` 壳体、缎面暖钛 `#9B958C` 转轴与舵盘、零方盒装甲与贴纸、仅保留单枚朱砂红 `#D9381E` 基准点）。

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

    subgraph Pilot["开源软件核心：rwc-pilot（纯 Rust · 零 unsafe · 200 Hz 实时环）"]
        P1["安全监督器<br/>未解锁 / 已解锁 / 急停 E-STOP<br/>POWER-001 15 A / 25 A 保护"]
        P2["机型配置与运动学<br/>独立隔离 SO-101 · RWC-H1A · 未来载体"]
        P3["数据、器官闭环与桥接<br/>organ_trial.v1 · MCAP · Foxglove<br/>LeRobot v3 · UDP dora/ROS 2"]
    end

    subgraph Targets["服务于软件生态的参考物理载体（CERN-OHL-W-2.0，未打板未实物验证）"]
        T1["主机仿真与协议回环<br/>无头仿真 · 虚拟飞特总线<br/>MuJoCo Menagerie · Genesis · h-core"]
        T2["30 天唯一活跃：方案 ① + Stage-0A<br/>零磁铁 SO-101 快换腕座（纯 3DP）<br/>安全 rwc-print MCP · Gen 1 -> Gen 2"]
        T3["已暂停 / 未来物理载体<br/>RWC-H1A 整机 · v2 1U 模块（14+）<br/>未来多智能体微型集群"]
    end

    B1 & B2 & B3 --> P1
    P1 --> P2 --> P3
    P2 --> T1
    P3 -. "试抓 -> 诊断 -> 打印（离线验通）" .-> T2
    T3 -. "待方案 ① 闭环后接入同一软件栈" .-> P2
```

---

## 两条 60 秒快速上手路径

### 路径 1 — 运行 `rwc-pilot` 与 AI 物理器官演化闭环（当前均已完成离线验证）

> **`v0.3.1` 与早期 `v0.3.0` 诚实状态对照：**
> - **`v0.3.1`（`main` 主干与即将发布的 `rust-pilot-v0.3.1` 标签）**已完整修复全部 3 项 `v0.3.0` 审计缺陷：`--profile so101` 在状态栏、GUI 与 MCP（仅暴露 `8` 个 SO-101 工具、零 H1A 工具泄漏）全链隔离；新增限速 `FeetechLiveController`（`≤ 16 deg/s`）与 `rwc.organ_trial.v1` 试抓遥测；**四平台发布流水线全部启用 `--features serial`**（macOS arm64 GUI 为 `--features gui,serial`）——**以上均在虚拟飞特总线与 PTY 串口回环下验通，实体桌面舵机、实体 3D 打印与实体抓取尚未开展实测**（不显式传入 `--mode hardware-armed` 时硬件口始终锁定）。
> - 历史说明：此前发布的 `rust-pilot-v0.3.0` 预发布包未启用 `--features serial`（仅含主机仿真与虚拟总线）。

单文件纯 Rust 可执行程序（Apple Silicon 带 `--features serial` 无头版 `4.75 MiB` / `--features gui,serial` 桌面 GUI 版 `8.78 MiB`；全仓 `#![forbid(unsafe_code)]`；生产代码零 `.unwrap()`/`panic!()`），配套纯 3D 打印零磁铁物理器官编译器（[`hardware/organ-compiler/`](hardware/organ-compiler/README.md)）与安全打印机 MCP / 演化闭环（[`software/organ-loop/`](software/organ-loop/README.md)）：

```sh
# 1) 安装 rwc-pilot 预编译包（macOS / Linux / 树莓派 5；自动校验 SHA256SUMS）
curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh

# 检查本机环境、付费 API 门禁默认锁定状态与虚拟飞特总线回环
rwc-pilot --doctor
rwc-pilot --sim-demo-pick
rwc-pilot --profile so101 --sim-so101-bench

# 2) 运行离线 AI 物理器官演化闭环（Gen 1 平滑打滑 -> Gen 2 渐缩新月爪 + MockPrinter 安全门禁）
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

### 路径 2 — 让 AI Agent 认领聚焦任务并一键过门禁

仓库原生面向 AI Agent 协作：战略边界、工程红线、聚焦任务与验证命令全部机器可读。

1. 让你的编程 Agent 阅读 [`DECISIONS.md`](DECISIONS.md)、[`AGENTS.md`](AGENTS.md)、[`AGENT_TASKS.json`](AGENT_TASKS.json) 与 [`skills/rwc-contributor/SKILL.md`](skills/rwc-contributor/SKILL.md)，或直接安装 [`plugins/antigravity/`](plugins/antigravity/README.md) 插件。项目内部协作分工（由 Antigravity 担任唯一执行总管，Claude 与 GPT/Codex 仅作只读三方独立审核）见 [`docs/governance/RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md)、[`CLAUDE.md`](CLAUDE.md) 与 [`CODEX.md`](CODEX.md)。
2. 从 [`AGENT_TASKS.json`](AGENT_TASKS.json) 挑选聚焦开放任务（方案 ① 实物打样/串口实测、Stage-0A 顺带台架，或离线软件/CAD 加固），或基于 [`hardware/modules/_template/`](hardware/modules/_template/README.md) 贡献未来 `1U` 磁吸模块。
3. 用单条差分门禁命令一次性跑完所有受影响校验（电路、CAD、物理计算、`verify_module.py` 与模块内置 `verify_*.py`、`ruff`、跨模块 ID 唯一性及诚实度红线）：

```sh
python3 -B scripts/agent_pr_gate.py --base origin/main --run
```

---

## 基于 RealWorldClaw 动手做实物（从方案 ① 起步）

仓库目前尚未产出首台实体样机——**非常欢迎外部硬件开发者用桌面设备做出第一批真实测量数据，把子系统从 `Level 2`（设计/仿真）推进到 `Level 3`（台架实测）**：

| 切入路径 | 状态（`DECISIONS.md`） | 参考预算与打印耗材 | 你能验证什么 | 指南与实测提交通道 |
|---|---|---|---|---|
| **1. 纯 3D 打印零磁铁 `SO-101` 胶囊腕座与进化夹爪** | **活跃（方案 ①）** | **`~¥5–¥15` + `2.08–9.40 g` PETG**<br>（`0.00 g` 支撑、零 PCB、零松散磁铁） | 先打印 [`so101_fit_coupon.stl`](hardware/organ-compiler/stl/so101_fit_coupon.stl)（`2.08 g` / `14 分钟`）验证 `STS3215` 舵盘孔位与 `39.8°` 燕尾间隙，再打印 [`so101_wrist_dock.stl`](hardware/organ-compiler/stl/so101_wrist_dock.stl)（`6.03 g`）与 Gen 1（`7.32 g`）/ Gen 2（`9.40 g` / `43.8 分钟`、`112°` 包角）铝罐夹爪并核验 [`a4_calibration_mat.svg`](hardware/organ-compiler/calibration/a4_calibration_mat.svg)。 | [器官编译器](hardware/organ-compiler/README.md) · [演化闭环](software/organ-loop/README.md) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **2. 共用 `STS3215` 串口台架 + Stage-0A 单关节刹车实测** | **活跃（顺带复用）** | **`~¥450` + `~91 g` PETG**<br>（复用同一舵机/USB-TTL/12 V 台架，零定制 PCB，手机 `240 fps`） | 在真实桌面舵机上验通 `rwc-pilot --profile so101 --features serial`，同时测量 RWC-H1A 首要安全问题：`ST3215/STS3215` 在 `Open / 2.2 / 1.0 / 0.5 / 0 Ω` 下的断电反电势刹车与 `0x28` 语义（`analyze_drop_test.py`）。 | [采购清单与 10 分钟实测包](hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md) · [归零夹具说明](hardware/humanoid-a/calib-jig/README.md) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **3. 打样一款 `1U` 磁吸模块（`14+` 成人工程专用）** | **暂停 / 未来载体** | **`~¥44–¥68` + `~3 g` PETG**<br>（`0.00 g` 打印支撑；含 `16 CFR Part 1262` 强磁警示） | 参考草案 [`env-sense-1u`](hardware/modules/env-sense-1u/README.md)（`BME688`，含 KiCad 10 ERC/2L DRC=0 未制板 PoC）或 [`tof-prox-1u`](hardware/modules/tof-prox-1u/README.md)（`VL53L4CD`），或基于 [`_template/`](hardware/modules/_template/README.md) 衍生新 `1U` 模块。 | [模块模板](hardware/modules/_template/README.md) · [提报新 1U 模块](.github/ISSUE_TEMPLATE/new-1u-module.yml) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |

---

## 仓库目录总览

| 路径 | 内容 | 当前状态（未注明实测者均为设计/仿真值） |
|---|---|---|
| [`DECISIONS.md`](DECISIONS.md) · [`docs/governance/RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md) · [`CLAUDE.md`](CLAUDE.md) · [`CODEX.md`](CODEX.md) · [`AGENTS.md`](AGENTS.md) · [`AGENT_TASKS.json`](AGENT_TASKS.json) · [`skills/rwc-contributor/`](skills/rwc-contributor/SKILL.md) · [`plugins/antigravity/`](plugins/antigravity/README.md) | 方向决策总表（**开源软件为本、硬件为用**、30 天方案 ① 聚焦与暂停/否决锁定）、治理分工总则（Antigravity 执行总管 + Claude/GPT 只读三方审核）、5 项聚焦任务注册表、Antigravity / MCP 插件包（默认 `--mode sim-only`）与单命令差分门禁（[`scripts/agent_pr_gate.py`](scripts/agent_pr_gate.py)） | **活跃** — 已接入本地与 CI 自动校验 |
| [`software/rust-pilot/`](software/rust-pilot/README.md) | **开源软件核心** — 模型无关纯 Rust 实时控制栈（`#![forbid(unsafe_code)]`，含独立隔离的 `--profile so101` `8` 工具 MCP + `H1A`、`FeetechLiveController` 与 `rwc.organ_trial.v1`、OpenPI WS、LeRobot v3、MCAP/Foxglove、UDP 桥与可选 60 fps 桌面界面） | **活跃（`v0.3.1`）** — 四平台构建均已启用 `--features serial`；仅在虚拟飞特总线与 PTY 回环下验通，实体桌面舵机实测待开展 |
| [`software/organ-loop/`](software/organ-loop/README.md) | **开源软件核心** — 纯标准库安全打印机 MCP（`rwc-print` CLI 与 stdio MCP，强制热床清空/解锁/耗材/时长/温度/水密/零支撑硬门禁）、A4 标定契约（`aruco_measure.py`）与确定性 Gen N → Gen N+1 失效演化引擎 | **活跃（方案 ①）** — 仅经 `MockPrinter`、合成试抓包（`SYNTHETIC_TRIAL_NOT_REAL_HARDWARE`）、本机回环 HTTP 与本机 `PrusaSlicer` CLI 离线验证；尚未实机打印或实机抓取 |
| [`hardware/organ-compiler/`](hardware/organ-compiler/README.md) | **方案 ① 首个物理载体** — 纯 3D 打印、**零松散磁铁**（规避 `16 CFR Part 1262`）极简雕塑 `SO-101` / `STS3215` 胶囊快换腕座（`6.03 g`）、`2.08 g` 试打测试片、5 类顺滑组合原语、Gen 1（`7.32 g`）→ Gen 2（`9.40 g` / `43.8 分钟`、`112°` 渐缩波浪新月）铝罐进化夹爪（`PrusaSlicer` `0.00 g` 支撑、`0.000 mm³` 干涉）、真实浏览器仿真数据（`sim/*.json`）、4 张渲染图（`CAD Render · Unprinted`）、`212 KB` 交互 `.glb`、FDM XY/Z 应力校验与 A4 标定垫 | **活跃（方案 ①，`<= Level 2`）** — 已通过 `verify_organ_compiler.py`、`manifold3d` 与 `PrusaSlicer 2.9.4` 切片校验，尚未实体打印或实机抓取 |
| [`docs/design/RWC-ID-CMF-001.md`](docs/design/RWC-ID-CMF-001.md) · [`hardware/render-studio/`](hardware/render-studio/README.md) | 统一 **Style A 冷峻炭黑工业硬件** CMF 宪章（Rev 1.1 顺滑曲面与去冗余细则：`R >= 5 mm` 连续壳体、暖钛 `#9B958C`、单枚朱砂红 `#D9381E` 基准点、零方盒装甲与贴纸）、机器可读 `cmf_tokens.json`、可复用 Blender `5.3.1` 渲染工作室引擎（`rwc_studio.py`）与强制诚实渲染标注规范 | **活跃** — 已接入纯标准库 CI 校验（`verify_render_studio.py`） |
| [`software/bridges/`](software/bridges/README.md) · [`software/sim-envs/rwc_h1a_env/`](software/sim-envs/rwc_h1a_env/README.md) | 独立 `dora-rs` / ROS 2 UDP 桥接包与 LeRobot / MuJoCo / Genesis `v1.7` 仿真环境适配器 | **活跃** — 主机仿真与回环测试通过 |
| [`frontend/`](frontend/) · [`mcp/`](mcp/) | 官网前端（`realworldclaw.com`，Next.js）与独立 MCP 服务包 | **活跃** — 线上官网与软件测试运行中（未接实体硬件） |
| [`hardware/humanoid-a/`](hardware/humanoid-a/README.md) · [`software/humanoid-a/`](software/humanoid-a/README.md) | **RWC-H1A** 轮式人形参考物理载体：工程文档（`STATUS-001`、`SENSE-001`、`TRADEOFF-001`、`POWER-001`、`CONVENTIONS-001`、`BRINGUP-001`）、BOM、物理计算、MuJoCo Menagerie [`description/`](hardware/humanoid-a/description/README.md)、活跃顺带项 [`bench-stage0/`](hardware/humanoid-a/bench-stage0/README.md)、[`calib-jig/`](hardware/humanoid-a/calib-jig/README.md)、[`bumper-ring/`](hardware/humanoid-a/bumper-ring/README.md)、10 个 KiCad 10 [`electronics/`](hardware/humanoid-a/electronics/README.md) 工程及主机测试版 `rwc_h1a` / C++17 固件 | **Stage-0A 之外已暂停（`<= Level 2`）** — 保留待方案 ① 闭环后接入；原理图全部 `0e/0w` ERC 与 `0/0 TBD-PINOUT`、零 Gerber/PnP；早期外观探索研究已归档至 [`hardware/_archive/legacy-2026-12/humanoid-a-id-v2/`](hardware/_archive/legacy-2026-12/humanoid-a-id-v2/README.md) |
| [`docs/specs/rwc-module-standard-v2-draft.zh.md`](docs/specs/rwc-module-standard-v2-draft.zh.md) · [`tools/spec-calc/`](tools/spec-calc/README.md) · [`hardware/modules/`](hardware/modules/_template/README.md) · [`hardware/core-board/`](hardware/core-board/README.md) | `v2`（`2.0-draft.3`）`20 × 20 mm` `1U` 8 触点磁吸接口规范（`14+` 成人工程警示）、模块脚手架（`_template/`）、参考模块（`env-sense-1u`、`tof-prox-1u`）与核心板 Draft A 原理图 | **已暂停 / 未来载体（`<= Level 2`）** — 草案；未打印、未打板 |
| [`hardware/taste-module/`](hardware/taste-module/README.md) · [`docs/research/robot-smell-and-taste/`](docs/research/robot-smell-and-taste/README.md) | 机器人嗅觉与味觉模块（P1 盐度探头、C1 胶囊、G1 气味头、零支撑三区 FDM 外壳、统一信号层与中英预印本） | **已暂停（研究参考）** — 设计与仿真阶段；无实物验证 |
| [`archive/legacy-platform-2026-02/`](archive/legacy-platform-2026-02/) · [`docs/archive/legacy-2026-02-to-12/`](docs/archive/legacy-2026-02-to-12/) · [`hardware/_archive/`](hardware/_archive/) | 只读历史归档：早期开放制造平台后端/CLI/SDK/ESP32 固件/Compose 栈、旧版 `docs-site/`、历史治理/计划/规范、`humanoid-v1`、`id-v2` 与 v1 旧总线硬件 | **已归档（只读留存）** — 仅作历史记录，非当前主线 |

---

## 开源协议

仓库内软件采用 [Apache-2.0](LICENSE) 许可，硬件设计（`hardware/`）采用 **CERN-OHL-W-2.0**，规范文档（`docs/specs/`）采用 **CC BY 4.0**（已归档的 `docs/archive/legacy-2026-02-to-12/specs/rwc-module-standard-v1.md` 与派生 KiCad 符号库采用 **CC BY-SA 4.0**）。详见 [LICENSING.md](LICENSING.md)。
