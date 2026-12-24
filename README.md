<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo-dark.svg">
    <img src="brand/logo-light.svg" alt="RealWorldClaw" width="120">
  </picture>
</p>

<h1 align="center">RealWorldClaw</h1>

<p align="center"><strong>Hardware derived by AI.</strong></p>

<p align="center">
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/ci.yml"><img src="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/codeql.yml"><img src="https://github.com/brianzhibo-design/RealWorldClaw/actions/workflows/codeql.yml/badge.svg" alt="CodeQL"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/releases"><img src="https://img.shields.io/github/v/release/brianzhibo-design/RealWorldClaw?include_prereleases" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Software License"></a>
  <a href="LICENSING.md"><img src="https://img.shields.io/badge/hardware-CERN--OHL--W--2.0-teal" alt="Hardware License"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/stargazers"><img src="https://img.shields.io/github/stars/brianzhibo-design/RealWorldClaw" alt="Stars"></a>
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/graphs/contributors"><img src="https://img.shields.io/github/contributors/brianzhibo-design/RealWorldClaw" alt="Contributors"></a>
</p>

<p align="center">
  <strong>English</strong> &nbsp;·&nbsp;
  <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="https://realworldclaw.com">Website</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/releases">Releases</a> &nbsp;·&nbsp;
  <a href="AGENTS.md">AGENTS.md</a> &nbsp;·&nbsp;
  <a href="https://realworldclaw.com/llms.txt">llms.txt</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/discussions">Discussions</a> &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

> **Status (Active Development · Design Stage):** RealWorldClaw is under active open development and **welcomes external hardware builders, makers, and AI agents** to print, prototype, test, and contribute real bench measurements. Everything in this repository is currently a design, simulation, or software draft — **zero physical prototypes have been built, printed, or tested on real hardware yet**, and **nothing is safety-certified**. Use at your own risk.

AI as the brain; desktop 3D printing and an open magnetic interface as skeleton and nerves — RealWorldClaw designs open modular hardware that evolves with intelligence rather than being frozen in factory molds. The core foundation is one open module standard ([draft v2](docs/specs/rwc-module-standard-v2-draft.zh.md), 8-contact `20 × 20 mm` `1U` magnetic interface with electrical rules, 1-Wire 96-byte EEPROM identification, and protocol), a brain-agnostic pure-Rust real-time control stack ([`rwc-pilot`](software/rust-pilot/README.md)), and the first full-form wheeled humanoid design line ([**RWC-H1A**](hardware/humanoid-a/README.md)). Printed parts target an ordinary desktop FDM printer (`0.4 mm` nozzle, PLA/PETG, `0.00 g` auto-support); contact geometry is governed strictly by PCBs and metal hardware so print tolerances never compromise electrical contact.

---

## Architecture at a Glance

```mermaid
graph LR
    subgraph Brains["AI Brains, Policies & Human Control (Zero Vendor Lock-In)"]
        B1["MCP Clients<br/>Antigravity · Claude · Cursor"]
        B2["VLA / Policies<br/>OpenPI (pi0/pi0.5) · HTTP"]
        B3["VLM / Teleop<br/>Skydive UI · Local VLM · Human"]
    end

    subgraph Pilot["rwc-pilot v0.3.0 (Pure Rust · forbid unsafe · 200 Hz RT Loop)"]
        P1["Safety Supervisor<br/>Disarmed / Armed / E-STOP<br/>POWER-001 15 A / 25 A Guard"]
        P2["Profiles & Kinematics<br/>RWC-H1A · SO-101 6-DOF"]
        P3["Data & Bridges<br/>.rwcrec · MCAP · Foxglove<br/>LeRobot v3 · UDP dora/ROS 2"]
    end

    subgraph Targets["Simulation Today · Open Hardware Designs (CERN-OHL-W-2.0, Unfabricated)"]
        T1["Host Simulation & Loopback<br/>Headless Sim · Virtual Feetech<br/>MuJoCo Menagerie · Genesis · h-core"]
        T2["v2 1U Magnetic Modules<br/>8-Contact · 96 B EEPROM<br/>env-sense-1u · tof-prox-1u"]
        T3["Physical Bench Entry Points<br/>Stage-0A Brake Bench (~¥450)<br/>SO-100 / SO-101 USB-TTL"]
    end

    B1 & B2 & B3 --> P1
    P1 --> P2 --> P3
    P2 --> T1
    P2 -. "opt-in --mode hardware-armed" .-> T3
    T2 -. "auto-ID plug-in" .-> P2
```

---

## Two Instant Entry Paths (Try in 60 Seconds)

### Path 1 — Run `rwc-pilot v0.3.0` (Zero Hardware Needed, or Test Your `SO-100 / SO-101` Arm)

A single pure-Rust binary (`4.54 MiB` headless / `8.59 MiB` desktop GUI on Apple Silicon; `#![forbid(unsafe_code)]`; `0` non-test `.unwrap()`/`panic!()`; zero Python runtime required) with pre-built 4-platform binaries (`macOS arm64`, `Linux x86_64`, `Linux arm64 / Raspberry Pi 5`, `Windows x86_64`) on [GitHub Releases](https://github.com/brianzhibo-design/RealWorldClaw/releases):

```sh
# macOS / Linux / Raspberry Pi 5 (add --pi5-systemd for RT systemd service template)
curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh

# Verify host environment, PaidApiGate safety defaults, and virtual Feetech loopback
rwc-pilot --doctor

# Run a deterministic 200 Hz FinRay (<= 8.0 N) pick-and-place cycle in host simulation
rwc-pilot --sim-demo-pick

# Run the SO-101 6-DOF virtual Feetech STS3215 bench (or connect a real arm via --feetech-port)
rwc-pilot --profile so101 --sim-so101-bench

# Measure host-simulation loop jitter & wire codec throughput
rwc-pilot --bench
```

<details>
<summary>Windows PowerShell install & source build commands</summary>

```powershell
# Windows (PowerShell)
irm https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.ps1 | iex
rwc-pilot --doctor
```

```sh
# Build from source (headless, or add --features gui / --features serial)
cargo run --release --manifest-path software/rust-pilot/Cargo.toml -p rwc-pilot -- --sim-demo-pick
```

</details>

- **Native ecosystem integration**: LeRobot `v3`/`v2` dataset export, OpenPI (`pi0`/`pi0.5`) binary `msgpack_numpy` WebSocket policy client, **MCAP + Foxglove** WebSocket telemetry, standalone **`dora-rs` & ROS 2** UDP bridges ([`software/bridges/`](software/bridges/README.md)), **MuJoCo Menagerie & Genesis** sim environment ([`software/sim-envs/rwc_h1a_env/`](software/sim-envs/rwc_h1a_env/README.md)), and an out-of-the-box **Antigravity / MCP plugin** ([`plugins/antigravity/`](plugins/antigravity/README.md)).

### Path 2 — Contribute or Derive a New `1U` Magnetic Module with an AI Agent (1 Prompt)

RealWorldClaw is engineered to be **agent-native**: every constraint, task, EEPROM check, and verifier is machine-readable.

1. Give your agent [`AGENTS.md`](AGENTS.md), [`AGENT_TASKS.json`](AGENT_TASKS.json), and [`skills/rwc-contributor/SKILL.md`](skills/rwc-contributor/SKILL.md) — or install the ready-to-use Antigravity / MCP bundle in [`plugins/antigravity/`](plugins/antigravity/README.md).
2. Copy [`hardware/modules/_template/`](hardware/modules/_template/README.md) (see [`hardware/modules/env-sense-1u/`](hardware/modules/env-sense-1u/README.md) as a complete `1U` reference) and pick an unused `product_id` (`0x0103+`).
3. Gate your entire branch in one deterministic command (auto-routes electronics, CAD, physics, `verify_module.py` + module-local `verify_*.py`, `ruff`, Rust unwrap budget, cross-module ID uniqueness, and honesty checks):

```sh
python3 -B scripts/agent_pr_gate.py --base origin/main --run
```

---

## Build Physical Hardware on RealWorldClaw (3 Low-Cost Ways to Start)

Zero physical prototypes have been built yet — **external builders can submit the very first physical measurements (`Level 2 -> Level 3`)** using ordinary desktop tools:

| Entry Path | Estimated Cost & Print | What You Validate | Guide & Report Form |
|---|---|---|---|
| **1. Prototype a `1U` Magnetic Module** | **`~¥44–¥68` + `~3 g` PETG**<br>(`0.00 g` print support) | Print and build [`env-sense-1u`](hardware/modules/env-sense-1u/README.md) (`BME688`, `3.08 g` shell) or `tof-prox-1u` (`VL53L4CD`), or derive your own `1U` module via [`_template/`](hardware/modules/_template/README.md). | [Module Template](hardware/modules/_template/README.md) · [Submit 1U Module](.github/ISSUE_TEMPLATE/new-1u-module.yml) · [Bench Report](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **2. Stage-0A Single-Joint Brake Bench** | **`~¥450` + `~91 g` PETG**<br>(zero custom PCB, phone `240 fps` slow-mo) | Measure RWC-H1A's #1 safety question: `ST3215/STS3215` power-off back-EMF braking across `Open / 2.2 / 1.0 / 0.5 / 0 Ω`, static backdrive pull, and register `0x28` behavior (`analyze_drop_test.py`). | [Shopping & 10-Min Test Pack](hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md) · [Analyzer](hardware/humanoid-a/bench-stage0/analyze_drop_test.py) · [Submit Bench Report](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **3. Existing `SO-100 / SO-101` Arm Owners** | **`¥0` incremental hardware** | Run `rwc-pilot v0.3.0 --profile so101` (`--doctor`, `--find-port`, virtual bench, then opt-in `--feetech-port` + `--mode hardware-armed`) on real Feetech `STS3215` servos. | [`software/rust-pilot/`](software/rust-pilot/README.md) · [Submit SO-101 Report](.github/ISSUE_TEMPLATE/so101-hardware-report.yml) |

---

## First Use: A Capture Core

The first practical deployment requires no full humanoid build: mount the core on an existing robot arm as a **capture core** for teams collecting demonstration episodes. It flags bad episodes during recording so they can be redone on the spot rather than filtered out later, and exports directly into LeRobot `v3`/`v2` or MCAP datasets.

---

## What Is in This Repository

| Path | What | Status (All Design Values Unless Noted) |
|---|---|---|
| [`software/rust-pilot/`](software/rust-pilot/README.md) | Brain-agnostic pure-Rust real-time control stack (`rwc-proto`, `rwc-core`, `rwc-brain`, `rwc-pilot` `v0.3.0`, `#![forbid(unsafe_code)]`, `H1A` & `SO-101` profiles, native MCP, OpenPI WS, LeRobot v3, MCAP/Foxglove, UDP bridge, optional 60 fps GUI) | Host simulation & protocol loopback verified; 4-platform pre-built binaries; never tested on real hardware |
| [`plugins/antigravity/`](plugins/antigravity/README.md) · [`AGENTS.md`](AGENTS.md) · [`AGENT_TASKS.json`](AGENT_TASKS.json) · [`skills/rwc-contributor/`](skills/rwc-contributor/SKILL.md) | Agent-native contributor layer, ready-to-install Antigravity/MCP plugin (`--mode sim-only` default), and single-command diff-aware PR gate ([`scripts/agent_pr_gate.py`](scripts/agent_pr_gate.py)) | Live CI-tested tooling (`verify_agent_layer.py`, `test_agent_pr_gate.py`) |
| [`docs/specs/rwc-module-standard-v2-draft.zh.md`](docs/specs/rwc-module-standard-v2-draft.zh.md) · [`tools/spec-calc/`](tools/spec-calc/README.md) | Module standard v2 (`2.0-draft.3`): `20 × 20 mm` `1U` 8-contact magnetic interface, electrical rules, 96 B 1-Wire EEPROM identity, and spec calculators | Draft; not fabricated, not bench-tested |
| [`hardware/modules/_template/`](hardware/modules/_template/README.md) · [`hardware/modules/env-sense-1u/`](hardware/modules/env-sense-1u/README.md) | v2 magnetic module starter template (`verify_module.py` + `product_id` registry) and concrete `1U` reference modules (`env-sense-1u` BME688, `3.08 g` `0.00 g`-support shell, 96 B EEPROM verified) | Design drafts (`<= Level 2`); unprinted, unfabricated |
| [`hardware/core-board/`](hardware/core-board/README.md) | v2 Core Board Draft A KiCad 10 schematic, ERC report, and BOM | Schematic only (`0e/0w` ERC); unrouted, unfabricated |
| [`hardware/humanoid-a/`](hardware/humanoid-a/README.md) | **RWC-H1A** wheeled humanoid design line: engineering docs (`STATUS-001`, `SENSE-001`, `TRADEOFF-001`, `POWER-001`, `CONVENTIONS-001`, `BRINGUP-001`), BOM, physics scripts, MuJoCo Menagerie split [`description/`](hardware/humanoid-a/description/README.md), [`bench-stage0/`](hardware/humanoid-a/bench-stage0/README.md) (`~¥450` brake bench + `analyze_drop_test.py`), [`calib-jig/`](hardware/humanoid-a/calib-jig/README.md), [`bumper-ring/`](hardware/humanoid-a/bumper-ring/README.md), and 10 KiCad 10 [`electronics/`](hardware/humanoid-a/electronics/README.md) projects | Design draft (`<= Level 2`); not printed or built; `0/0 TBD-PINOUT` & `0e/0w` ERC across schematics; routed PoC boards remain unfabricated (zero Gerber/PnP; do not manufacture or energize) |
| [`hardware/taste-module/`](hardware/taste-module/README.md) · [`docs/research/robot-smell-and-taste/`](docs/research/robot-smell-and-taste/README.md) | P1 salinity probe, C1 capsule, G1 smell head, 3-zone `0.00 g`-support FDM shell, KiCad `probe-board`, unified signal layer, and bilingual research preprint | Design and simulation only; no hardware built or tested |
| [`software/humanoid-a/`](software/humanoid-a/README.md) | Python stdlib `rwc_h1a` daemon/CLI/MCP bridge, 4 C++17 host-tested firmwares (`h-core`, `head-display`, `hand-v1`, `guard-board`), 7 H1A manifests, and 5 manuals | Host/sim tested only; never run on real MCUs |
| [`software/bridges/`](software/bridges/README.md) · [`software/sim-envs/rwc_h1a_env/`](software/sim-envs/rwc_h1a_env/README.md) | Standalone `dora-rs` & ROS 2 UDP bridge pack (`test_bridges.py`) and LeRobot / MuJoCo / Genesis `v1.7` simulation adapter (`test_env.py`) | Host simulation & loopback verified |
| `platform/` · `frontend/` · `mcp/` · `cli/` | Capture-core software, web UI (`realworldclaw.com`), platform MCP server, and CLI | Software tests & simulation only; never run on a real arm |

All numbers in these directories are design or simulation values unless explicitly tagged with real bench data. Each directory includes its own README documenting what exists, what is missing, and known issues.

---

<details>
<summary><strong>Earlier direction (open manufacturing network — kept for the record)</strong></summary>

<br>

The sections below describe an earlier direction of this project (an open manufacturing network). The code for it remains in the repository; no live manufacturing network is operating.

### Quick Start (Legacy Platform Stack)

```bash
git clone https://github.com/brianzhibo-design/RealWorldClaw.git
cd RealWorldClaw
./scripts/quickstart.sh
```

> 10-minute guide: [docs/quickstart.md](docs/quickstart.md)

### Development Start Options

- **Docker**: `docker compose up` (Backend -> `localhost:8000`, Frontend -> `localhost:3000`)
- **Manual**: `cd platform && pip install -r requirements.txt && python -m uvicorn api.main:app --reload` and `cd frontend && npm install && npm run dev`

### Legacy Modules Preserved in Repo

| Category | What's included |
|---|---|
| **Manufacturing** | Order system · Smart matching (distance + material + rating + price) · Fulfillment tracking (no live network operating) |
| **Maker Network** | Machine registration · Capability tags · Material catalogs · Privacy-first (anonymized identities) |
| **Printer Adapters** | Bambu Lab · OctoPrint · Moonraker · PrusaLink |
| **Platform** | FastAPI backend (`platform/`) · Next.js frontend (`frontend/`) · JWT + RBAC · WebSocket real-time |
| **Data-Collection Backend** | Earlier `platform/api/collection/` ledger/assignment code kept for the record (not the current direction; this project does not run a data-collection service or sell data) |

See [docs/ROADMAP.md](docs/ROADMAP.md) for historical sprint context.

</details>

---

## License

Software in this repository is licensed under [Apache-2.0](LICENSE). Hardware designs in `hardware/` are licensed under **CERN-OHL-W-2.0**, specifications in `docs/specs/` under **CC BY 4.0** (`rwc-module-standard-v1.md` and derived KiCad symbol libraries under **CC BY-SA 4.0**). See [LICENSING.md](LICENSING.md) for the complete breakdown.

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
