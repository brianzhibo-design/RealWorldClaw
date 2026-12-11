<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="brand/logo-dark.svg">
    <img src="brand/logo-light.svg" alt="RealWorldClaw" width="200">
  </picture>
</p>

<h1 align="center">RealWorldClaw</h1>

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
  <a href="docs/ROADMAP.md">Roadmap</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/discussions">Discussions</a> &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

> **Status (Dec 2026): design stage.** Everything in this repository is a design or a draft. No physical prototype has been built, and nothing has been tested on real hardware.

For teams collecting their own robot demonstration data: a capture core that mounts on an existing arm and flags bad episodes during recording, so they can be redone on the spot instead of being filtered out afterwards. An agent runs the session: it gives the operator the instruction for each episode, reads the check result, and asks for a redo when an episode fails.

给自己采示范数据的机器人团队：一块装在现有机械臂上的采集核心，采的时候就查出坏数据、当场重采，不用采完再筛。由 agent 指挥采集：每条开始前给操作的人指令，录完读质检结果，不合格就要求重采。

The same core board and module interface are also the base of a modular robot design (one core plus swappable modules). Those designs are included here as drafts.

同一块核心板和模块接口，也是模块化机器人设计（一个核心加可换模块）的基础；这些设计稿一并放在这里。

## What is in this repository

| Path | What | Status |
|---|---|---|
| `platform/api/collection/`, `platform/rig/`, `docs/rig/` | Capture-core software: recording, clock sync, quality checks during recording, the agent that directs a session, export to the LeRobot dataset format | Rule-based self-tests and simulation only (the self-tests are written from the rule definitions, not blind tests); never run on a real arm |
| `platform/api/routers/collection.py` and `service.py`, `store.py`, `uploader.py`, `quality_report.py` in `platform/api/collection/` | Back-end from an earlier plan: task assignment, package upload, manual review, a ledger of valid recording hours (operators paid per valid hour) and batch export to a data recipient. Not the current direction: this project does not run a data-collection service or sell data. Kept for the record; see `platform/api/collection/README.md`. | Covered only by its own tests; never deployed |
| `docs/specs/rwc-episode-format.zh.md` | Episode (data package) format | Draft 0.1 |
| `docs/specs/rwc-module-standard-v2-draft.zh.md`, `tools/spec-calc/` | Module standard v2 draft: 8-contact magnetic interface, electrical rules, identification, protocol; with the calculation scripts | Draft; not fabricated, not tested |
| `hardware/core-board/` | Core board, draft A: KiCad schematic, ERC report, BOM | Schematic only; not routed, not fabricated |
| `hardware/humanoid-v1/` | RWC-H1 wheeled humanoid, first design, including the H interface for load-bearing joints | Design draft; not built |
| `hardware/humanoid-v1/arm-bench/` | Single-arm bench; the current plan uses off-the-shelf SO-101 Pro arms (not purchased) | Design draft; not built |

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
| **Quality** | CI pipeline (5 jobs) · CodeQL scanning · Feature flags · Health probes |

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
├── platform/           # FastAPI backend (28+ endpoints, 300+ tests)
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
