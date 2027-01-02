<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo-dark.svg">
    <img src="brand/logo-light.svg" alt="RealWorldClaw" width="120">
  </picture>
</p>

<h1 align="center">RealWorldClaw</h1>

<p align="center"><strong>Give every AI a body.</strong><br><sub>Open-source software first &nbsp;·&nbsp; Hardware derived by AI in service of the software ecosystem</sub></p>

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
  <a href="DECISIONS.md">Decisions</a> &nbsp;·&nbsp;
  <a href="docs/governance/RWC-GOVERNANCE.md">Governance</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/releases">Releases</a> &nbsp;·&nbsp;
  <a href="AGENTS.md">AGENTS.md</a> &nbsp;·&nbsp;
  <a href="https://realworldclaw.com/llms.txt">llms.txt</a> &nbsp;·&nbsp;
  <a href="https://github.com/brianzhibo-design/RealWorldClaw/discussions">Discussions</a> &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

> **Status (Active Development · Design Stage):** RealWorldClaw is under active open development and **welcomes external hardware builders, makers, and AI agents** to print, prototype, test, and contribute real bench measurements. Everything in this repository is currently a design, simulation, or software draft — **zero physical prototypes have been built, printed, or tested on real hardware yet**, and **nothing is safety-certified**. Use at your own risk.

**Give every AI a body — Open-Source Software First.** RealWorldClaw's permanent core is its **open-source control and physical self-evolution software stack and open interfaces/protocols**: a brain-agnostic pure-Rust real-time control runtime ([`rwc-pilot`](software/rust-pilot/README.md)), a safety-gated physical organ evolution engine ([`organ-loop`](software/organ-loop/README.md)), and open MCP / Agent-to-Body contracts. **Every hardware embodiment — desktop arms (`SO-101` + `organ-compiler`), wheeled humanoids (`RWC-H1A`), `1U` modular sensors (`v2`), and future micro-swarms — exists to serve, validate, and expand this open-source software ecosystem**, evolving with intelligence via ordinary desktop FDM printing (`0.4 mm` nozzle, PLA/PETG, `0.00 g` auto-support) rather than being frozen in factory molds.

> **Current 30-Day Direction ([`DECISIONS.md`](DECISIONS.md)):**
> - **Sole Active Physical Embodiment (Track 1):** `SO-101` pure-3DP zero-magnet [`organ-compiler`](hardware/organ-compiler/README.md) + [`organ-loop`](software/organ-loop/README.md) + [`rwc-pilot`](software/rust-pilot/README.md) (`--profile so101 --features serial`), sharing a single `~¥450` `ST3215/STS3215` bench to piggyback the [`RWC-H1A` Stage-0A](hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md) single-joint power-off brake measurement. This is the fastest, lowest-cost first physical loop to prove the open-source software stack — **not** narrowing RealWorldClaw into a single wrist accessory.
> - **Paused / Future Embodiments (Preserved to Plug Into the Same Software Stack Later):** Full [`RWC-H1A`](hardware/humanoid-a/README.md) wheeled humanoid (beyond Stage-0A), [`v2` `1U` magnetic modules](docs/specs/rwc-module-standard-v2-draft.zh.md), [smell & taste research](hardware/taste-module/README.md), and future micro-swarms. See [`DECISIONS.md`](DECISIONS.md) for the full active / paused / rejected record.

---

## Sculptural Hardware Visuals — Smooth Organ Compiler (`CAD Render · Unprinted`)

Hardware exterior designs follow [`RWC-ID-CMF-001`](docs/design/RWC-ID-CMF-001.md) (**Rev 1.1 Smooth-Curvature & Anti-Clutter Refinement** — continuous `R >= 5 mm` matte volcanic-charcoal `PETG-CF` shells, satin warm titanium `#9B958C` pivots/horns, zero decorative armor or stickers, and a single tiny cinnabar `#D9381E` datum dot).

| Exploded CMF Assembly (`6.03 g` Capsule Dock · `2.08 g` Coupon · `9.40 g` Gen 2 Claw) | Gen 1 (`7.32 g` Smooth) -> Gen 2 (`9.40 g` / `43.8 min`, `112°` Tapered Crescent) |
|---|---|
| ![Exploded CMF Assembly — CAD Render Unprinted](hardware/organ-compiler/renders/organ_exploded_cmf.jpg) | ![Gen 1 vs Gen 2 Can Claw — CAD Render Unprinted](hardware/organ-compiler/renders/organ_gen1_vs_gen2.jpg) |

*`CAD Render · Unprinted`: Rendered 1:1 from redesigned smooth-curvature watertight printable STLs ([`hardware/organ-compiler/`](hardware/organ-compiler/README.md), `PrusaSlicer 2.9.4` `0.00 g` auto-support, `0.000 mm³` 8-pair interference, [`212 KB` interactive `.glb`](hardware/organ-compiler/renders/organ_mated_assembly.glb), plus real G-code & kinematic assembly browser sim datasets [`gcode_sim_data.json`](hardware/organ-compiler/sim/gcode_sim_data.json) and [`assembly_sim_data.json`](hardware/organ-compiler/sim/assembly_sim_data.json)). Zero physical prints or grasps completed yet.*

---

## Architecture at a Glance

```mermaid
graph LR
    subgraph Brains["AI Brains, Policies & Human Control (Zero Vendor Lock-In)"]
        B1["MCP Clients<br/>Antigravity · Claude · Cursor"]
        B2["VLA / Policies<br/>OpenPI (pi0/pi0.5) · HTTP"]
        B3["VLM / Teleop<br/>Skydive UI · Local VLM · Human"]
    end

    subgraph Pilot["Open-Source Core: rwc-pilot (Pure Rust · forbid unsafe · 200 Hz RT Loop)"]
        P1["Safety Supervisor<br/>Disarmed / Armed / E-STOP<br/>POWER-001 15 A / 25 A Guard"]
        P2["Profiles & Kinematics<br/>Isolated SO-101 · RWC-H1A · Future"]
        P3["Data, Organ Loop & Bridges<br/>organ_trial.v1 · MCAP · Foxglove<br/>LeRobot v3 · UDP dora/ROS 2"]
    end

    subgraph Targets["Reference Embodiments Serving the Software Stack (CERN-OHL-W-2.0, Unfabricated)"]
        T1["Host Simulation & Loopback<br/>Headless Sim · Virtual Feetech Bus<br/>MuJoCo Menagerie · Genesis · h-core"]
        T2["ACTIVE 30-Day: Track 1 + Stage-0A<br/>Zero-Magnet SO-101 Wrist Dock (CAD)<br/>Safe rwc-print MCP · Gen 1 -> Gen 2"]
        T3["PAUSED / Future Embodiments<br/>RWC-H1A · v2 1U Modules (14+)<br/>Future Multi-Agent Micro-Swarms"]
    end

    B1 & B2 & B3 --> P1
    P1 --> P2 --> P3
    P2 --> T1
    P3 -. "trial -> diagnose -> print (offline-verified)" .-> T2
    T3 -. "plug into same runtime later" .-> P2
```

---

## Two Instant Entry Paths (Try in 60 Seconds)

### Path 1 — Run `rwc-pilot` & the AI Physical-Organ Evolution Loop (Offline-Verified Today)

> **Release `v0.3.1` vs Earlier `v0.3.0` Honesty Status:**
> - **`v0.3.1` (`main` & upcoming `rust-pilot-v0.3.1` tag)** closes all 3 `v0.3.0` audit defects: true `--profile so101` isolation across status, GUI, and MCP (`8` SO-101 tools, zero H1A bleed), rate-limited `FeetechLiveController` (`<= 16 deg/s`) + `rwc.organ_trial.v1` trial telemetry, and **`--features serial` compiled across all 4 release platforms** (`--features gui,serial` on macOS arm64 GUI) — **verified on virtual Feetech bus & PTY loopback; physical desk servo, physical 3D print, and physical grasp tests are still pending** (hardware ports stay locked without `--mode hardware-armed`).
> - Historical note: the earlier `rust-pilot-v0.3.0` pre-release binaries were compiled without `--features serial` (host simulation & virtual bus only).

A standalone pure-Rust binary (`4.75 MiB` headless with `--features serial` / `8.78 MiB` GUI with `--features gui,serial` on Apple Silicon; `#![forbid(unsafe_code)]`; `0` non-test `.unwrap()`/`panic!()`), paired with the pure-3DP zero-magnet organ compiler ([`hardware/organ-compiler/`](hardware/organ-compiler/README.md)) and safe `rwc-print` Printer-MCP & evolution engine ([`software/organ-loop/`](software/organ-loop/README.md)):

```sh
# 1) Install rwc-pilot binaries (macOS / Linux / Raspberry Pi 5; verifies SHA256SUMS)
curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh

# Verify host environment, PaidApiGate safety defaults, and virtual Feetech loopback
rwc-pilot --doctor
rwc-pilot --sim-demo-pick
rwc-pilot --profile so101 --sim-so101-bench

# 2) Run the offline AI Physical-Organ Evolution Loop (Gen 1 smooth slip -> Gen 2 crescent claw + MockPrinter safety gate)
python3 -B hardware/organ-compiler/verify_organ_compiler.py
python3 -B software/organ-loop/test_organ_loop.py
python3 -B software/organ-loop/evolution_loop.py --synthetic-evolution-demo --json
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
cargo run --release --manifest-path software/rust-pilot/Cargo.toml -p rwc-pilot --features serial -- --sim-demo-pick
```

</details>

- **Native ecosystem integration**: LeRobot `v3`/`v2` dataset export, OpenPI (`pi0`/`pi0.5`) binary `msgpack_numpy` WebSocket policy client, **MCAP + Foxglove** WebSocket telemetry, standalone **`dora-rs` & ROS 2** UDP bridges ([`software/bridges/`](software/bridges/README.md)), **MuJoCo Menagerie & Genesis** sim environment ([`software/sim-envs/rwc_h1a_env/`](software/sim-envs/rwc_h1a_env/README.md)), and an out-of-the-box **Antigravity / MCP plugin** ([`plugins/antigravity/`](plugins/antigravity/README.md)).

### Path 2 — Contribute with an AI Agent (1 Prompt, Diff-Aware Gate)

RealWorldClaw is engineered to be **agent-native**: every strategic lock, constraint, open task, and verifier is machine-readable.

1. Give your agent [`DECISIONS.md`](DECISIONS.md), [`AGENTS.md`](AGENTS.md), [`AGENT_TASKS.json`](AGENT_TASKS.json), and [`skills/rwc-contributor/SKILL.md`](skills/rwc-contributor/SKILL.md) — or install the ready-to-use Antigravity / MCP bundle in [`plugins/antigravity/`](plugins/antigravity/README.md). For internal multi-model governance (Antigravity as project manager; Claude and GPT/Codex as read-only third-party reviewers), see [`docs/governance/RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md), [`CLAUDE.md`](CLAUDE.md), and [`CODEX.md`](CODEX.md).
2. Pick one of the focused open tasks in [`AGENT_TASKS.json`](AGENT_TASKS.json) (Track 1 physical bench validation, Stage-0A piggyback, or offline software/CAD hardening) — or derive a future `1U` magnetic module from [`hardware/modules/_template/`](hardware/modules/_template/README.md).
3. Gate your entire branch in one deterministic command (auto-routes electronics, CAD, physics, `verify_module.py` + module-local `verify_*.py`, `ruff`, Rust unwrap budget, cross-module ID uniqueness, and honesty checks):

```sh
python3 -B scripts/agent_pr_gate.py --base origin/main --run
```

---

## Build Physical Hardware on RealWorldClaw (Start with Track 1)

[Try the board lab](https://realworldclaw.com/lab) · [Node-1, Nova and Prism EVT3 designs](hardware/evt3/) · [Reproducible simulations and open bench questions](hardware/evt3/sim/). These are unfabricated engineering previews.

Zero physical prototypes have been built yet — **external builders can submit the very first physical measurements (`Level 2 -> Level 3`)** using ordinary desktop tools:

| Entry Path | Status (`DECISIONS.md`) | Estimated Cost & Print | What You Validate | Guide & Report Form |
|---|---|---|---|---|
| **1. Pure-3DP Zero-Magnet `SO-101` Capsule Wrist Dock & Can Claws** | **ACTIVE (Track 1)** | **`~¥5–¥15` + `2.08–9.40 g` PETG**<br>(`0.00 g` print support, zero PCB, zero loose magnets) | Print [`so101_fit_coupon.stl`](hardware/organ-compiler/stl/so101_fit_coupon.stl) (`2.08 g` / `14 min`) to test `STS3215` horn fit & `39.8°` dovetail clearance, then print [`so101_wrist_dock.stl`](hardware/organ-compiler/stl/so101_wrist_dock.stl) (`6.03 g`) + Gen 1 (`7.32 g`) / Gen 2 (`9.40 g` / `43.8 min`, `112°` wrap) claws and verify [`a4_calibration_mat.svg`](hardware/organ-compiler/calibration/a4_calibration_mat.svg). | [Organ Compiler](hardware/organ-compiler/README.md) · [Organ Loop](software/organ-loop/README.md) · [Bench Report](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **2. Shared-Bench `STS3215` Serial + Stage-0A Single-Joint Brake Test** | **ACTIVE (Piggyback)** | **`~¥450` + `~91 g` PETG**<br>(shared servo/USB-TTL/12 V bench, zero custom PCB, phone `240 fps`) | Validate `rwc-pilot --profile so101 --features serial` on a real desk servo AND measure RWC-H1A's #1 safety question: `ST3215/STS3215` power-off back-EMF braking across `Open / 2.2 / 1.0 / 0.5 / 0 Ω` (`analyze_drop_test.py`). | [Shopping & 10-Min Test Pack](hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md) · [Calibration Jig](hardware/humanoid-a/calib-jig/README.md) · [Submit Bench Report](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **3. Prototype a `1U` Magnetic Module (`14+` Adult Only)** | **PAUSED / Future** | **`~¥44–¥68` + `~3 g` PETG**<br>(`0.00 g` print support; `16 CFR Part 1262` adult bench notice) | Reference drafts [`env-sense-1u`](hardware/modules/env-sense-1u/README.md) (`BME688`, KiCad 10 ERC/2L DRC=0 unfabricated PoC) and [`tof-prox-1u`](hardware/modules/tof-prox-1u/README.md) (`VL53L4CD`), or derive a new `1U` module via [`_template/`](hardware/modules/_template/README.md). | [Module Template](hardware/modules/_template/README.md) · [Submit 1U Module](.github/ISSUE_TEMPLATE/new-1u-module.yml) · [Bench Report](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |

---

## What Is in This Repository

| Path | What | Status (All Design Values Unless Noted) |
|---|---|---|
| [`DECISIONS.md`](DECISIONS.md) · [`docs/governance/RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md) · [`CLAUDE.md`](CLAUDE.md) · [`CODEX.md`](CODEX.md) · [`AGENTS.md`](AGENTS.md) · [`AGENT_TASKS.json`](AGENT_TASKS.json) · [`skills/rwc-contributor/`](skills/rwc-contributor/SKILL.md) · [`plugins/antigravity/`](plugins/antigravity/README.md) | Strategic direction SSOT (**Open-Source Software First**, Track 1 active, paused/rejected locks), multi-model governance (Antigravity execution owner; Claude & GPT/Codex read-only 3rd-party reviewers), focused 5-task agent registry, Antigravity/MCP plugin (`--mode sim-only` default), and diff-aware PR gate ([`scripts/agent_pr_gate.py`](scripts/agent_pr_gate.py)) | **ACTIVE** — live CI-tested tooling (`verify_agent_layer.py`, `test_agent_pr_gate.py`) |
| [`software/rust-pilot/`](software/rust-pilot/README.md) | **Open-Source Core** — brain-agnostic pure-Rust real-time control stack (`rwc-proto`, `rwc-core`, `rwc-brain`, `rwc-pilot`, `#![forbid(unsafe_code)]`, isolated `--profile so101` with `8` MCP tools + `H1A`, `FeetechLiveController` + `rwc.organ_trial.v1`, OpenPI WS, LeRobot v3, MCAP/Foxglove, UDP bridge, optional 60 fps GUI) | **ACTIVE (`v0.3.1`)** — `--features serial` enabled in 4-platform builds; verified on virtual Feetech bus & PTY loopback only (physical desk servo field test still pending) |
| [`software/organ-loop/`](software/organ-loop/README.md) | **Open-Source Core** — pure-stdlib safe Printer-MCP (`rwc-print` CLI & stdio MCP with unbypassable bed-clear / armed / mass / time / temp / watertight / 0-support gate across Mock, Moonraker, OctoPrint, and Bambu LAN dry-run builder), A4 calibration contract (`aruco_measure.py`), and deterministic Gen N -> Gen N+1 failure evolution engine | **ACTIVE (Track 1)** — verified offline via `MockPrinter`, synthetic trial bundles (`SYNTHETIC_TRIAL_NOT_REAL_HARDWARE`), loopback HTTP, and local `PrusaSlicer` CLI only; zero physical prints or grasps yet |
| [`hardware/organ-compiler/`](hardware/organ-compiler/README.md) | **Track 1 First Physical Embodiment** — pure-3DP, **zero-loose-magnet** (`16 CFR Part 1262` eliminated) smooth sculptural `SO-101` / `STS3215` capsule wrist dock (`6.03 g`), `2.08 g` fit coupon, 5 smooth compositional primitives, Gen 1 (`7.32 g`) -> Gen 2 (`9.40 g` / `43.8 min`, `112°` tapered scalloped crescent) aluminum-can claws (`0.00 g` PrusaSlicer support, `0.000 mm³` interference), real `PrusaSlicer` browser sim JSONs (`sim/*.json`), 4 studio renders (`CAD Render · Unprinted`), `212 KB` `.glb`, FDM XY/Z stress gate, and A4 ArUco mat | **ACTIVE (Track 1, `<= Level 2`)** — verified by `verify_organ_compiler.py`, `manifold3d`, and `PrusaSlicer 2.9.4` slicing — unprinted, no physical grasp tests yet |
| [`docs/design/RWC-ID-CMF-001.md`](docs/design/RWC-ID-CMF-001.md) · [`hardware/render-studio/`](hardware/render-studio/README.md) | Unified **Style A — Cold Charcoal Industrial Hardware** CMF constitution (Rev 1.1 Smooth-Curvature & Anti-Clutter Addendum: continuous `R >= 5 mm` shells, warm titanium `#9B958C`, single cinnabar `#D9381E` datum dot, zero boxy armor/stickers), machine-readable `cmf_tokens.json`, reusable Blender `5.3.1` studio engine (`rwc_studio.py`), and mandatory CAD-render honesty captions | **ACTIVE** — live CI-verified (`verify_render_studio.py`, pure stdlib) |
| [`software/bridges/`](software/bridges/README.md) · [`software/sim-envs/rwc_h1a_env/`](software/sim-envs/rwc_h1a_env/README.md) | Standalone `dora-rs` & ROS 2 UDP bridge pack (`test_bridges.py`) and LeRobot / MuJoCo / Genesis `v1.7` simulation adapter (`test_env.py`) | **ACTIVE** — host simulation & loopback verified |
| [`frontend/`](frontend/) · [`mcp/`](mcp/) | Public website (`realworldclaw.com`, Next.js) and standalone MCP server package | **ACTIVE** — live website & software tests (no physical hardware connected) |
| [`hardware/humanoid-a/`](hardware/humanoid-a/README.md) · [`software/humanoid-a/`](software/humanoid-a/README.md) | **RWC-H1A** wheeled humanoid reference embodiment: engineering docs (`STATUS-001`, `SENSE-001`, `TRADEOFF-001`, `POWER-001`, `CONVENTIONS-001`, `BRINGUP-001`), BOM, physics scripts, MuJoCo Menagerie [`description/`](hardware/humanoid-a/description/README.md), active piggyback [`bench-stage0/`](hardware/humanoid-a/bench-stage0/README.md) (`~¥450` brake bench + `analyze_drop_test.py`), [`calib-jig/`](hardware/humanoid-a/calib-jig/README.md), [`bumper-ring/`](hardware/humanoid-a/bumper-ring/README.md), 10 KiCad 10 [`electronics/`](hardware/humanoid-a/electronics/README.md) projects, and host-tested `rwc_h1a` / C++17 firmware (`h-core`, `head-display`, `hand-v1`, `guard-board`) | **PAUSED beyond Stage-0A piggyback (`<= Level 2`)** — preserved for post-Track-1 integration; `0/0 TBD-PINOUT` & `0e/0w` ERC; unfabricated (zero Gerber/PnP); earlier exploratory exterior study archived at [`hardware/_archive/legacy-2026-12/humanoid-a-id-v2/`](hardware/_archive/legacy-2026-12/humanoid-a-id-v2/README.md) |
| [`docs/specs/rwc-module-standard-v2-draft.zh.md`](docs/specs/rwc-module-standard-v2-draft.zh.md) · [`tools/spec-calc/`](tools/spec-calc/README.md) · [`hardware/modules/`](hardware/modules/_template/README.md) · [`hardware/core-board/`](hardware/core-board/README.md) | `v2` (`2.0-draft.3`) `20 × 20 mm` `1U` 8-contact magnetic interface standard (`14+` adult bench notice), starter template (`_template/`), reference modules (`env-sense-1u`, `tof-prox-1u`), and Core Board Draft A schematic | **PAUSED / Future (`<= Level 2`)** — design drafts; unprinted, unfabricated |
| [`hardware/taste-module/`](hardware/taste-module/README.md) · [`docs/research/robot-smell-and-taste/`](docs/research/robot-smell-and-taste/README.md) | P1 salinity probe, C1 capsule, G1 smell head, 3-zone `0.00 g`-support FDM shell, KiCad `probe-board`, unified signal layer, and bilingual research preprint | **PAUSED (Research Reference)** — design and simulation only; no hardware built or tested |
| [`archive/legacy-platform-2026-02/`](archive/legacy-platform-2026-02/) · [`docs/archive/legacy-2026-02-to-12/`](docs/archive/legacy-2026-02-to-12/) · [`hardware/_archive/`](hardware/_archive/) | Read-only historical archives: earlier open-manufacturing backend/CLI/SDK/ESP32 firmware/Compose stack, legacy `docs-site/`, historical governance/plans/specs, `humanoid-v1`, `id-v2`, and early v1 bus hardware | **ARCHIVED (Read-Only)** — kept for historical record; not active direction |

All numbers in these directories are design or simulation values unless explicitly tagged with real bench data. Each directory includes its own README documenting what exists, what is missing, and known issues.

---

<details>
<summary><strong>Earlier direction (open manufacturing network — archived for the record)</strong></summary>

<br>

An earlier iteration of this repository explored an open manufacturing network (FastAPI backend, Node CLI, Python SDK, early ESP32 firmware, and legacy docs site). No live manufacturing network is operating; those historical files have been moved read-only into [`archive/legacy-platform-2026-02/`](archive/legacy-platform-2026-02/) and [`docs/archive/legacy-2026-02-to-12/`](docs/archive/legacy-2026-02-to-12/) (see [historical roadmap](docs/archive/legacy-2026-02-to-12/ROADMAP.md) for context).

</details>

---

## License

Software in this repository is licensed under [Apache-2.0](LICENSE). Hardware designs in `hardware/` are licensed under **CERN-OHL-W-2.0**, specifications in `docs/specs/` under **CC BY 4.0** (archived `docs/archive/legacy-2026-02-to-12/specs/rwc-module-standard-v1.md` and derived KiCad symbol libraries under **CC BY-SA 4.0**). See [LICENSING.md](LICENSING.md) for the complete breakdown.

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
