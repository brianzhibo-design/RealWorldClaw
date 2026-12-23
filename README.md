<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo-dark.svg">
    <img src="brand/logo-light.svg" alt="RealWorldClaw" width="120">
  </picture>
</p>

<h1 align="center">RealWorldClaw</h1>

<p align="center"><strong>Hardware derived by AI.</strong><br>由 AI 自主衍生的物理形态</p>

<p align="center">
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/ci.yml"><img src="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/codeql.yml"><img src="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/codeql.yml/badge.svg" alt="CodeQL"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/releases"><img src="https://img.shields.io/github/v/release/brianzhibo-design/RealWorldClaw?include_prereleases" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/stargazers"><img src="https://img.shields.io/github/stars/brianzhibo-design/RealWorldClaw" alt="Stars"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/graphs/contributors"><img src="https://img.shields.io/github/contributors/brianzhibo-design/RealWorldClaw" alt="Contributors"></a>
</p>

<p align="center">
  <a href="https://realworldclaw.com">Website</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/discussions">Discussions</a> &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

> **Status (2026-12): design snapshot, on hold (design stage).** This repository is paused from active maintenance and development. Everything here is a design or a draft — no physical hardware has been built, printed, or tested, and nothing is safety-certified. Use at your own risk.
>
> **状态（2026-12）：2026-12 设计快照，暂停主动开发（设计阶段）。** 本仓库所有内容均为设计或草案，尚未制作或打印任何实物，也未在真机上测试，无任何安全认证，使用风险自担。

AI as the brain; desktop 3D printing and an open magnetic interface as skeleton and nerves — RealWorldClaw designs open modular hardware that evolves with intelligence rather than being frozen in factory molds. The base is one core board and an open module standard (draft v2): an 8-contact magnetic interface with electrical rules, identification and a protocol. The interface’s printed parts are designed for an ordinary desktop 3D printer (0.4 mm nozzle, PLA or PETG); the contacts are located by circuit boards and metal parts, so print tolerances do not affect them. The core is driven by an AI agent, and physical forms assemble from swappable modules on that interface; the initial full-form design line started with RWC-H1 and evolved into RWC-H1A, a wheeled humanoid. Specifications are under CC BY 4.0 and hardware under CERN-OHL-W-2.0 (a few files have their own licenses; see [LICENSING.md](LICENSING.md)), so anyone can derive modules and physical forms of their own. Everything is a draft and may change; the [draft standard](docs/specs/rwc-module-standard-v2-draft.zh.md) (in Chinese) lists its open questions, and comments are welcome in [Discussions](https://github.com/brianzhibo-design/RealWorldClaw/discussions).

以 AI 为大脑，以桌面 3D 打印与开放磁吸接口为骨骼与神经，RealWorldClaw 让机器人的物理形态不再被工厂模具写死，而是随智能持续演化。基础是一块核心板和一套开放的模块标准（v2 草案）：8 触点磁吸接口，加上电气规则、识别和协议。接口的打印件按普通桌面 3D 打印机的精度设计（0.4 mm 喷嘴，PLA 或 PETG）；触点的位置由电路板和金属件保证，不受打印公差影响。核心由 AI agent 指挥，开放物理形态由可换模块沿接口组合演化；首个整机衍生序列自轮式人形 RWC-H1 起步并演进至 RWC-H1A。规范采用 CC BY 4.0、硬件采用 CERN-OHL-W-2.0（个别文件另有许可，见 [LICENSING.md](LICENSING.md)），任何人都可以基于同一套开放接口衍生自己的模块与物理形态。这些都还是草案，可能会改；[模块标准草案](docs/specs/rwc-module-standard-v2-draft.zh.md)里列出了待定问题，欢迎在 [Discussions](https://github.com/brianzhibo-design/RealWorldClaw/discussions) 提意见。

### First use: a capture core · 第一个用法：采集核心

The first use needs no new hardware form: the core mounts on an existing robot arm as a capture core, for teams collecting their own robot demonstration data. It flags bad episodes during recording, so they can be redone on the spot instead of being filtered out afterwards. An agent runs the session: it gives the operator the instruction for each episode, reads the check result, and asks for a redo when an episode fails.

第一个用法不需要整机形态：核心装在现有机械臂上，作为采集核心，给自己采示范数据的机器人团队用。采的时候就查出坏数据、当场重采，不用采完再筛。由 agent 指挥采集：每条开始前给操作的人指令，录完读质检结果，不合格就要求重采。

## What is in this repository

| Path | What | Status |
|---|---|---|
| `docs/specs/rwc-module-standard-v2-draft.zh.md`, `tools/spec-calc/` | Module standard v2 draft: 8-contact magnetic interface, electrical rules, identification, protocol; with the calculation scripts | Draft; not fabricated, not tested |
| `hardware/core-board/` | Core board, draft A: KiCad schematic, ERC report, BOM | Schematic only; not routed, not fabricated |
| `hardware/humanoid-v1/` | RWC-H1 wheeled humanoid, first design, including the H interface for load-bearing joints | Design draft; not built |
| `hardware/humanoid-v1/arm-bench/` | Single-arm bench; the current plan uses off-the-shelf SO-101 Pro arms (not purchased) | Design draft; not built |
| [`hardware/humanoid-a/`](hardware/humanoid-a/README.md) | RWC-H1A wheeled humanoid A design draft: drawings, BOM, calculations, renders, schematic drafts, pin-to-pin [`HARNESS-001`](hardware/humanoid-a/electronics/RWC-H1A-HARNESS-001_针到针线束总表.md), and bench [`BRINGUP-001`](hardware/humanoid-a/docs/RWC-H1A-BRINGUP-001_首机上电与装调指南.md) (CERN-OHL-W-2.0); STL/DXF files and generator scripts are in pre-release [`design-drafts-2026-12-h1a`](https://github.com/brianzhibo-design/RealWorldClaw/releases/tag/design-drafts-2026-12-h1a) | Design draft; not printed, not built; all 11 custom board entries have KiCad 10+ schematics that pass ERC in [`hardware/humanoid-a/electronics/`](hardware/humanoid-a/electronics/README.md) (no routed PCB/Gerber/PnP yet; do not manufacture or energize) |
| [`software/humanoid-a/`](software/humanoid-a/README.md) | RWC-H1A firmware (`h-core`, `head-display`), daemon, protocol, MCP bridge, CLI, skill, and 5 manuals (Apache-2.0) | Host/sim tested only; never run on real hardware |
| [`software/rust-pilot/`](software/rust-pilot/README.md) | Brain-agnostic Rust deterministic control stack (`rwc-pilot`) with native MCP server, safety supervisor, and optional Skydive-ready desktop console (Apache-2.0) | Host simulation / protocol loopback only; never run on real hardware |
| `platform/api/collection/`, `platform/rig/`, `docs/rig/` | Capture-core software: recording, clock sync, quality checks during recording, the agent that directs a session, export to the LeRobot dataset format | Rule-based self-tests and simulation only (the self-tests are written from the rule definitions, not blind tests); never run on a real arm |
| `docs/specs/rwc-episode-format.zh.md` | Episode (data package) format | Draft 0.1 |
| [`docs/research/robot-smell-and-taste/`](docs/research/robot-smell-and-taste/README.md) | Smell and taste for robots: preprint draft in Chinese and English, one-page brief, simulations and tests on public data (text and figures CC BY 4.0, code Apache-2.0) | Design and simulation only; no hardware built or tested |
| `platform/api/routers/collection.py` and `service.py`, `store.py`, `uploader.py`, `quality_report.py` in `platform/api/collection/` | Back-end from an earlier plan: task assignment, package upload, manual review, a ledger of valid recording hours (operators paid per valid hour) and batch export to a data recipient. Not the current direction: this project does not run a data-collection service or sell data. Kept for the record; see `platform/api/collection/README.md`. | Covered only by its own tests; never deployed |

All numbers in these directories are design values. Each directory has its own README stating what exists, what is missing, and known issues. Licenses: see [LICENSING.md](LICENSING.md).

<br>

## Earlier direction (kept for the record)

The sections below describe an earlier direction of this project (an open manufacturing network). The code for it is still in the repository; no live manufacturing network is operating.

### Quick Start

```bash
git clone https://github.com/brianzhibo-design/RealWorldClaw.git
cd RealWorldClaw
./scripts/quickstart.sh
```

> 10-minute guide: [docs/quickstart.md](docs/quickstart.md)

<br>

### How It Works

<table>
<tr>
<td width="33%" align="center">

**🎨 Designers**

Order flow for uploading a 3D file and picking a material is implemented in software; no live manufacturing network is operating yet (earlier direction).

</td>
<td width="33%" align="center">

**🖨️ Makers**

Register your machines, accept jobs, earn income from idle capacity.

</td>
<td width="33%" align="center">

**🤖 Agents & Apps**

Call the REST API to bring digital designs into the physical world.

</td>
</tr>
</table>

<br>

### Development Start Options

<table>
<tr>
<td width="50%">

**🐳 Docker (recommended)**
```bash
docker compose up
```
Backend → `localhost:8000` · Frontend → `localhost:3000`

</td>
<td width="50%">

**🔧 Manual**
```bash
# Backend
cd platform && pip install -r requirements.txt
python -m uvicorn api.main:app --reload

# Frontend
cd frontend && npm install && npm run dev
```

</td>
</tr>
</table>

> **Requirements:** Python 3.10+ · Node 18+ · [Full setup guide →](CONTRIBUTING.md#development-environment-setup)

<br>

### Features

| Category | What's included |
|---|---|
| **Manufacturing** | Order system · Smart matching (distance + material + rating + price) · Fulfillment tracking |
| **Maker Network** | Machine registration · Capability tags · Material catalogs · Privacy-first (anonymized identities) |
| **Printer Adapters** | Bambu Lab · OctoPrint · Moonraker · PrusaLink |
| **Platform** | FastAPI backend · Next.js frontend · JWT + RBAC · WebSocket real-time · Audit logging |
| **Quality** | CI pipeline (10 jobs) · CodeQL scanning · Feature flags · Health probes |

<br>

### Architecture

```mermaid
graph LR
    subgraph Client
        A["🌐 Next.js Frontend"]
    end
    subgraph API
        B["⚡ FastAPI"]
        B --> C["🔐 Auth · JWT · RBAC"]
    end
    subgraph Core
        D["📦 Orders"]
        E["🏭 Makers"]
        F["🎯 Matching Engine"]
        G["🖨️ Printer Adapter"]
    end
    subgraph Data
        H[("💾 SQLite / Postgres")]
    end
    A --> B
    C --> D & E & F
    D & E & F --> H
    G --> I["Bambu Lab"]
    G --> J["OctoPrint"]
    G --> K["Moonraker"]
```

<br>

### Project Structure

```
RealWorldClaw/
├── platform/           # FastAPI backend (190 routes, 580+ tests)
├── frontend/           # Next.js web app
├── hardware/           # 3D models & PCB designs (Energy Core)
├── firmware/           # ESP32 firmware (PlatformIO)
├── docs/               # Specs, guides, API reference
├── docs-site/          # VitePress documentation site
├── brand/              # Logo, banners, brand assets
├── cli/                # CLI tools
├── sdk/                # Python SDK
├── docker-compose.yml  # One-command dev environment
└── Makefile            # make dev · make test · make lint
```

<br>

### Roadmap

| Phase | Focus | Status |
|---|---|---|
| **0** | Core API · Auth · Community · CI/CD | ✅ Live |
| **1** | Maker network · Fulfillment workflows | ⚪ Planned (earlier direction) |
| **2** | AI-assisted design · Multi-process | ⚪ Planned |

See [docs/ROADMAP.md](docs/ROADMAP.md) for current sprint details.

<br>

### Contributing

We welcome contributions from developers, makers, and designers.

<table>
<tr>
<td>

🟢 **New here?** Start with a [good first issue](https://github.com/brianzhibo-design/RealWorldClaw/labels/good%20first%20issue)

📖 **Setup guide:** [CONTRIBUTING.md](CONTRIBUTING.md)

💬 **Questions:** [GitHub Discussions](https://github.com/brianzhibo-design/RealWorldClaw/discussions)

</td>
</tr>
</table>

<br>

## License

Software in this repository is licensed under [Apache-2.0](LICENSE). Hardware designs in `hardware/` are licensed under CERN-OHL-W-2.0, and the specifications in `docs/specs/` under CC BY 4.0 (`rwc-module-standard-v1.md` stays under CC BY-SA 4.0). See [LICENSING.md](LICENSING.md) for the full picture.

---

<p align="center">
  <sub>Built with the belief that <strong>anyone's idea deserves to become real</strong>.</sub>
</p>

<p align="center">
  <a href="https://star-history.com/#brianzhibo-design/RealWorldClaw&Date">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=brianzhibo-design/RealWorldClaw&type=Date&theme=dark">
      <img src="https://api.star-history.com/svg?repos=brianzhibo-design/RealWorldClaw&type=Date" width="500" alt="Star History">
    </picture>
  </a>
</p>
