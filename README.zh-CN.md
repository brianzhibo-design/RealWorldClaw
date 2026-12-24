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

## 15 秒看懂整体架构

```mermaid
graph LR
    subgraph Brains["AI 大脑、策略与人工遥操（零厂商绑定）"]
        B1["MCP 客户端<br/>Antigravity · Claude · Cursor"]
        B2["VLA / 策略服务<br/>OpenPI (pi0/pi0.5) · HTTP"]
        B3["VLM / 遥操<br/>Skydive UI · 本地 VLM · 人工"]
    end

    subgraph Pilot["rwc-pilot v0.3.0（纯 Rust · 零 unsafe · 200 Hz 实时环）"]
        P1["安全监督器<br/>未解锁 / 已解锁 / 急停 E-STOP<br/>POWER-001 15 A / 25 A 保护"]
        P2["机型配置与运动学<br/>RWC-H1A · SO-101 虚拟总线台架"]
        P3["数据与生态桥接<br/>.rwcrec · MCAP · Foxglove<br/>LeRobot v3 · UDP dora/ROS 2"]
    end

    subgraph Targets["当下可跑仿真 · 开源硬件设计（CERN-OHL-W-2.0，未打板未实物验证）"]
        T1["主机仿真与协议回环<br/>无头仿真 · 虚拟飞特总线<br/>MuJoCo Menagerie · Genesis · h-core"]
        T2["v2 1U 磁吸模块生态<br/>8 触点 · 96 B EEPROM<br/>env-sense-1u · tof-prox-1u"]
        T3["低成本实物打样切入点<br/>Stage-0A 单关节刹车台架 (~¥450)<br/>纯 3D 打印 1U 外壳与夹具"]
    end

    B1 & B2 & B3 --> P1
    P1 --> P2 --> P3
    P2 --> T1
    T2 -. "自动识别规范（设计态）" .-> P2
```

---

## 两条 60 秒快速上手路径

### 路径 1 — 运行 `rwc-pilot v0.3.0`（仅主机仿真与虚拟总线验证）

> **v0.3.0 当前能力边界：** **仅虚拟总线验证与主机仿真，真机舵机运动与实机录制仍在开发中。**
> - 四平台 `rust-pilot-v0.3.0` 预编译发布包均**未启用 `--features serial`**（在预编译包上直接传 `--feetech-port` 会立即报错并提示需从源码加 `--features serial` 重编）。
> - 即便从源码启用 `--features serial` 编译，当前串口能力也**仅覆盖总线扫描、寄存器读取与舵机 ID 设置**，真机机械臂运动与实机录制尚未实现。
> - `--profile so101` 目前**仅验证虚拟飞特 `STS3215` 总线台架（`--sim-so101-bench`）**；交互状态与 GUI 仍显示 `RWC-H1A`，MCP 仍暴露 H1A 底盘/头部工具。

单文件纯 Rust 可执行程序（Apple Silicon 无头版 `4.54 MiB` / 桌面 GUI 版 `8.59 MiB`；全仓 `#![forbid(unsafe_code)]`；生产代码零 `.unwrap()`/`panic!()`），在 [GitHub Releases](https://github.com/brianzhibo-design/RealWorldClaw/releases) 提供四平台预编译包（`macOS arm64`、`Linux x86_64`、`Linux arm64 / Raspberry Pi 5`、`Windows x86_64`）：

```sh
# macOS / Linux / 树莓派 5（可加 --pi5-systemd 生成实时 systemd 服务模板）
curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh

# 检查本机环境、付费 API 门禁默认锁定状态与虚拟飞特总线回环
rwc-pilot --doctor

# 在主机仿真中跑一次确定性 200 Hz FinRay（<= 8.0 N 柔性抓持）桌面抓取闭环
rwc-pilot --sim-demo-pick

# 运行 SO-101 6 自由度虚拟飞特 STS3215 总线台架校验（仅虚拟总线，真机运动开发中）
rwc-pilot --profile so101 --sim-so101-bench

# 测试主机仿真实时环抖动与线协议吞吐基准
rwc-pilot --bench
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

## 基于 RealWorldClaw 动手做实物（3 个低成本切入点）

仓库目前尚未产出首台实体样机——**非常欢迎外部硬件开发者用桌面设备做出第一批真实测量数据，把子系统从 `Level 2`（设计/仿真）推进到 `Level 3`（台架实测）**：

| 切入路径 | 参考预算与打印耗材 | 你能验证什么 | 指南与实测提交通道 |
|---|---|---|---|
| **1. 打样一款 `1U` 磁吸模块** | **`~¥44–¥68` + `~3 g` PETG**<br>（`0.00 g` 打印支撑） | 打印并试制 [`env-sense-1u`](hardware/modules/env-sense-1u/README.md)（`BME688`，`3.08 g` 外壳）或 `tof-prox-1u`（`VL53L4CD`），或基于 [`_template/`](hardware/modules/_template/README.md) 衍生全新 `1U` 模块。 | [模块模板](hardware/modules/_template/README.md) · [提报新 1U 模块](.github/ISSUE_TEMPLATE/new-1u-module.yml) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **2. Stage-0A 单关节桌面刹车实测** | **`~¥450` + `~91 g` PETG**<br>（零定制 PCB，手机 `240 fps` 慢动作即可） | 实测 RWC-H1A 首要安全问题：单颗 `ST3215/STS3215` 在 `Open / 2.2 / 1.0 / 0.5 / 0 Ω` 泄放阻值下的断电反电势刹车、静态反拖力与 `0x28` 寄存器语义（配套 `analyze_drop_test.py`）。 | [采购清单与 10 分钟实测包](hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md) · [分析脚本](hardware/humanoid-a/bench-stage0/analyze_drop_test.py) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **3. 零电路纯 3D 打印公差与归零夹具** | **`~¥5–¥15` + `7–39 g` PETG**<br>（`0.00 g` 打印支撑，`04-504` `< 1 小时`） | 打印 `04-504` 舵机槽公差规（`7.21 g`）或 `04-505` 手臂机械归零夹具（`39.22 g`），实测普通桌面 FDM 装配间隙并回传实测数据。 | [归零夹具说明](hardware/humanoid-a/calib-jig/README.md) · [Stage-0 台架](hardware/humanoid-a/bench-stage0/README.md) · [提交实测报告](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |

---

## 第一个落地用法：采集核心

不需要整机形态即可先落地：把核心装在现有机械臂上作为示范数据**采集核心**，采集过程中实时识别并拦截坏数据、当场重采，直接导出为 LeRobot `v3`/`v2` 或 MCAP 数据集。

---

## 仓库目录总览

| 路径 | 内容 | 当前状态（未注明实测者均为设计/仿真值） |
|---|---|---|
| [`software/rust-pilot/`](software/rust-pilot/README.md) | 模型无关纯 Rust 实时控制栈（`rwc-pilot v0.3.0`，`#![forbid(unsafe_code)]`，含 `H1A` 仿真与 `SO-101` 虚拟总线台架、原生 MCP、OpenPI WS、LeRobot v3、MCAP/Foxglove、UDP 桥与可选 60 fps 桌面界面） | 仅虚拟总线验证与主机仿真；四平台 `v0.3.0` 预编译包未启用 `--features serial`，源码启用 `--features serial` 仅支持扫描/读取/ID 设置（真机运动与录制开发中，`--profile so101` 状态与 MCP 仍沿用 H1A 默认项） |
| [`plugins/antigravity/`](plugins/antigravity/README.md) · [`AGENTS.md`](AGENTS.md) · [`AGENT_TASKS.json`](AGENT_TASKS.json) · [`skills/rwc-contributor/`](skills/rwc-contributor/SKILL.md) | Agent 原生协作层、Antigravity / MCP 插件包（默认 `--mode sim-only` 安全隔离）与单命令差分门禁（[`scripts/agent_pr_gate.py`](scripts/agent_pr_gate.py)） | 已接入本地与 CI 自动校验 |
| [`docs/specs/rwc-module-standard-v2-draft.zh.md`](docs/specs/rwc-module-standard-v2-draft.zh.md) · [`tools/spec-calc/`](tools/spec-calc/README.md) | 模块标准 v2（`2.0-draft.3`）：`20 × 20 mm` `1U` 8 触点磁吸接口、电气规范、96 B 1-Wire EEPROM 识别与计算脚本 | 草案；未打板、未实测 |
| [`hardware/modules/_template/`](hardware/modules/_template/README.md) · [`hardware/modules/env-sense-1u/`](hardware/modules/env-sense-1u/README.md) | v2 磁吸模块脚手架（含 `verify_module.py` 与 `product_id` 分配表）及参考 `1U` 模块（`env-sense-1u` BME688，`3.08 g` 零支撑外壳、96 B EEPROM 校验通过） | 设计草案（`<= Level 2`）；未打印、未打板 |
| [`hardware/core-board/`](hardware/core-board/README.md) | v2 核心板 Draft A KiCad 10 原理图、ERC 报告与 BOM | 仅原理图（`0e/0w` ERC）；未布线、未打板 |
| [`hardware/humanoid-a/`](hardware/humanoid-a/README.md) | **RWC-H1A** 轮式人形设计线：工程文档（`STATUS-001`、`SENSE-001`、`TRADEOFF-001`、`POWER-001`、`CONVENTIONS-001`、`BRINGUP-001`）、BOM、物理计算、MuJoCo Menagerie 分文件 [`description/`](hardware/humanoid-a/description/README.md)、[`bench-stage0/`](hardware/humanoid-a/bench-stage0/README.md)、[`calib-jig/`](hardware/humanoid-a/calib-jig/README.md)、[`bumper-ring/`](hardware/humanoid-a/bumper-ring/README.md) 及 10 个 KiCad 10 [`electronics/`](hardware/humanoid-a/electronics/README.md) 工程 | 设计草案（`<= Level 2`）；未打印、未装配；原理图全部 `0e/0w` ERC 与 `0/0 TBD-PINOUT`；已布线概念验证板均未打板（零 Gerber/PnP，切勿直接投产或上电） |
| [`hardware/taste-module/`](hardware/taste-module/README.md) · [`docs/research/robot-smell-and-taste/`](docs/research/robot-smell-and-taste/README.md) | 机器人嗅觉与味觉模块（P1 盐度探头、C1 胶囊、G1 气味头、零支撑三区 FDM 外壳、统一信号层与中英预印本） | 设计与仿真阶段；无实物验证 |
| [`software/humanoid-a/`](software/humanoid-a/README.md) | Python 标准库 `rwc_h1a` 守护进程/CLI/MCP 桥、4 套 C++17 主机单测固件、7 份清单与 5 份手册 | 仅主机仿真测试；未刷入真实 MCU |
| [`software/bridges/`](software/bridges/README.md) · [`software/sim-envs/rwc_h1a_env/`](software/sim-envs/rwc_h1a_env/README.md) | 独立 `dora-rs` / ROS 2 UDP 桥接包与 LeRobot / MuJoCo / Genesis `v1.7` 仿真环境适配器 | 主机仿真与回环测试通过 |
| `platform/` · `frontend/` · `mcp/` · `cli/` | 采集核心软件、官网前端（`realworldclaw.com`）、平台 MCP 服务与 CLI | 软件自测与仿真阶段；未在真机运行 |

---

## 开源协议

仓库内软件采用 [Apache-2.0](LICENSE) 许可，硬件设计（`hardware/`）采用 **CERN-OHL-W-2.0**，规范文档（`docs/specs/`）采用 **CC BY 4.0**（`rwc-module-standard-v1.md` 与派生 KiCad 符号库采用 **CC BY-SA 4.0**）。详见 [LICENSING.md](LICENSING.md)。
