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

## Flagship Hardware & Sculptural Organ Visuals (`CAD Render · Unprinted`)

Hardware exterior designs follow [`RWC-ID-CMF-001`](docs/design/RWC-ID-CMF-001.md) (**Rev 1.1 Smooth-Curvature & Anti-Clutter Refinement** — continuous `R >= 5 mm` matte volcanic-charcoal `PETG-CF` shells, satin warm titanium `#9B958C` pivots/horns, zero decorative armor or stickers, and a single tiny cinnabar `#D9381E` datum dot). Explore the live **3-mode interactive browser simulation** (Live G-Code Slicer, Kinematic Assembly, and `RWC-ORB S1` Sphere Fold) on [**realworldclaw.com**](https://realworldclaw.com).

### Flagship — `RWC-ORB S1` `Ø200 mm` Sphere-Foldable Desktop AI Body (`CAD Render · Unprinted`)

| Closed `Ø200 mm` Sphere (`t = 0.00`) | Clamshell Unfold (`t = 0.55`, `115°` Petals) | Active 5-DOF Arm + Gen 2 Claw (`t = 1.00`) |
|---|---|---|
| ![RWC-ORB S1 Closed Sphere — CAD Render Unprinted](hardware/orb-s1/renders/orb_closed_sphere.jpg) | ![RWC-ORB S1 Mid-Unfold — CAD Render Unprinted](hardware/orb-s1/renders/orb_unfolding_mid.jpg) | ![RWC-ORB S1 Active Unfolded Arm — CAD Render Unprinted](hardware/orb-s1/renders/orb_open_active.jpg) |

*`CAD Render · Unprinted`: Rendered 1:1 from 4 watertight `PrusaSlicer 2.9.4` `0.00 g`-support PETG STLs ([`hardware/orb-s1/`](hardware/orb-s1/README.md): base hemisphere `239.28 g`, 2× shell petals `175.31 g` each, arm link 1 `15.48 g`, arm link 2 `12.66 g`). Verified in CAD & physics: `0.000000 mm³` 16-pair 3D sphere containment (`R_max = 86.75 mm <= 92.0 mm`), `23.1%` (`0.693 N·m`) worst-case `STS3215` shoulder torque (`150 g` @ `252 mm`), and `SF_tip = 2.52 >= 2.20` anti-tipping (`1,450 g` annular steel ballast), plus browser sim datasets ([`orb_fold_sim_data.json`](hardware/orb-s1/sim/orb_fold_sim_data.json), [`orb_gcode_sim_data.json`](hardware/orb-s1/sim/orb_gcode_sim_data.json)). Unprinted design stage — zero physical prints or desk servo tests completed yet.*

### Track 1 — Smooth Sculptural Zero-Magnet Organ Compiler (`CAD Render · Unprinted`)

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

    subgraph Pilot["rwc-pilot (Pure Rust · forbid unsafe · 200 Hz RT Loop)"]
        P1["Safety Supervisor<br/>Disarmed / Armed / E-STOP<br/>POWER-001 15 A / 25 A Guard"]
        P2["Profiles & Kinematics<br/>RWC-H1A · Isolated SO-101 (main)"]
        P3["Data, Organ Loop & Bridges<br/>organ_trial.v1 · MCAP · Foxglove<br/>LeRobot v3 · UDP dora/ROS 2"]
    end

    subgraph Targets["Simulation Today · Open Hardware Designs (CERN-OHL-W-2.0, Unfabricated)"]
        T1["Host Simulation & Loopback<br/>Headless Sim · Virtual Feetech Bus<br/>MuJoCo Menagerie · Genesis · h-core"]
        T2["AI Physical-Organ Evolution Loop<br/>Zero-Magnet SO-101 Wrist Dock (CAD)<br/>Safe rwc-print MCP · Gen 1 -> Gen 2"]
        T3["v2 1U Magnetic Modules & Stage-0A<br/>env-sense-1u · tof-prox-1u (14+)<br/>Stage-0A Brake Bench (~¥450)"]
    end

    B1 & B2 & B3 --> P1
    P1 --> P2 --> P3
    P2 --> T1
    P3 -. "trial -> diagnose -> print (offline-verified)" .-> T2
    T3 -. "auto-ID spec (design)" .-> P2
```

---

## Two Instant Entry Paths (Try in 60 Seconds)

### Path 1 — Run `rwc-pilot` & the AI Physical-Organ Evolution Loop (Offline-Verified Today)

> **Published `v0.3.0` vs `main` Honesty Status:**
> - **Pre-built `rust-pilot-v0.3.0` release binaries** across all 4 platforms were compiled **without `--features serial`** (host simulation & virtual bus only; passing `--feetech-port` on a `v0.3.0` binary exits asking to rebuild with `--features serial`).
> - **`main` now closes all 3 `v0.3.0` audit defects**: true `--profile so101` isolation across status, GUI, and MCP (`8` SO-101 tools, zero H1A bleed), rate-limited `FeetechLiveController` (`<= 16 deg/s`) + `rwc.organ_trial.v1` trial telemetry, and `--features serial` enabled in the 4-platform release workflow — **verified on virtual Feetech bus & PTY loopback; physical desk servo, physical 3D print, and physical grasp tests are still pending** (hardware ports stay locked without `--mode hardware-armed`).

A standalone pure-Rust binary (`4.75 MiB` headless with `--features serial` / `8.78 MiB` GUI with `--features gui,serial` on Apple Silicon; `#![forbid(unsafe_code)]`; `0` non-test `.unwrap()`/`panic!()`), paired with the pure-3DP zero-magnet organ compiler ([`hardware/organ-compiler/`](hardware/organ-compiler/README.md)) and safe `rwc-print` Printer-MCP & evolution engine ([`software/organ-loop/`](software/organ-loop/README.md)):

```sh
# 1) Install published v0.3.0 binaries (macOS / Linux / Raspberry Pi 5; host-sim/virtual-bus build)
curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh

# Verify host environment, PaidApiGate safety defaults, and virtual Feetech loopback
rwc-pilot --doctor
rwc-pilot --sim-demo-pick
rwc-pilot --profile so101 --sim-so101-bench

# 2) Verify RWC-ORB S1 + offline AI Physical-Organ Evolution Loop (Gen 1 smooth slip -> Gen 2 crescent claw + MockPrinter safety gate)
python3 -B hardware/orb-s1/verify_orb_s1.py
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

## Build Physical Hardware on RealWorldClaw (4 Ways to Start)

Zero physical prototypes have been built yet — **external builders can submit the very first physical measurements (`Level 2 -> Level 3`)** using ordinary desktop tools:

| Entry Path | Estimated Cost & Print | What You Validate | Guide & Report Form |
|---|---|---|---|
| **1. Pure-3DP Zero-Magnet `SO-101` Capsule Wrist Dock & Can Claws** | **`~¥5–¥15` + `2.08–9.40 g` PETG**<br>(`0.00 g` print support, zero PCB, zero loose magnets) | Print [`so101_fit_coupon.stl`](hardware/organ-compiler/stl/so101_fit_coupon.stl) (`2.08 g` / `14 min`) to test `STS3215` horn fit & `39.8°` dovetail clearance, then print [`so101_wrist_dock.stl`](hardware/organ-compiler/stl/so101_wrist_dock.stl) (`6.03 g`) + Gen 1 (`7.32 g`) / Gen 2 (`9.40 g` / `43.8 min`, `112°` wrap) claws and verify [`a4_calibration_mat.svg`](hardware/organ-compiler/calibration/a4_calibration_mat.svg). | [Organ Compiler](hardware/organ-compiler/README.md) · [Organ Loop](software/organ-loop/README.md) · [Bench Report](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **2. Flagship `RWC-ORB S1` `Ø200 mm` Sphere-Foldable Desktop AI Body** | **`~$206` est. + `618 g` PETG**<br>(`0.00 g` support across 4 STLs, `<= 220 × 220 mm` bed) | Print all 4 zero-support shells & arm links (`239.28 g` base, `2× 175.31 g` petals, `15.48 g` + `12.66 g` links), assemble with `5× STS3215` + `1,450 g` annular steel ballast, and validate real fold clearance, `115°` clamshell opening, and `SF_tip` tipping margin. | [RWC-ORB S1](hardware/orb-s1/README.md) · [BOM](hardware/orb-s1/bom.csv) · [Bench Report](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **3. Prototype a `1U` Magnetic Module (`14+` Adult Only)** | **`~¥44–¥68` + `~3 g` PETG**<br>(`0.00 g` print support; `16 CFR Part 1262` adult bench notice) | Print and build [`env-sense-1u`](hardware/modules/env-sense-1u/README.md) (`BME688`, KiCad 10 ERC/2L DRC=0 unfabricated PoC) or [`tof-prox-1u`](hardware/modules/tof-prox-1u/README.md) (`VL53L4CD`), or derive your own `1U` module via [`_template/`](hardware/modules/_template/README.md). | [Module Template](hardware/modules/_template/README.md) · [Submit 1U Module](.github/ISSUE_TEMPLATE/new-1u-module.yml) · [Bench Report](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |
| **4. Stage-0A Single-Joint Brake Bench & Fit Jigs** | **`~¥450` + `~91 g` PETG**<br>(zero custom PCB, phone `240 fps` slow-mo) | Measure RWC-H1A's #1 safety question: `ST3215/STS3215` power-off back-EMF braking across `Open / 2.2 / 1.0 / 0.5 / 0 Ω`, static backdrive pull, and register `0x28` behavior (`analyze_drop_test.py`), plus `04-504`/`04-505` fit & zeroing jigs. | [Shopping & 10-Min Test Pack](hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md) · [Calibration Jig](hardware/humanoid-a/calib-jig/README.md) · [Submit Bench Report](.github/ISSUE_TEMPLATE/physical-bench-report.yml) |

---

## First Use: A Capture Core

The first practical deployment requires no full humanoid build: mount the core on an existing robot arm as a **capture core** for teams collecting demonstration episodes. It flags bad episodes during recording so they can be redone on the spot rather than filtered out later, and exports directly into LeRobot `v3`/`v2` or MCAP datasets.

---

## What Is in This Repository

| Path | What | Status (All Design Values Unless Noted) |
|---|---|---|
| [`software/rust-pilot/`](software/rust-pilot/README.md) | Brain-agnostic pure-Rust real-time control stack (`rwc-proto`, `rwc-core`, `rwc-brain`, `rwc-pilot`, `#![forbid(unsafe_code)]`, `H1A` + isolated `--profile so101` with `8` MCP tools, `FeetechLiveController` + `rwc.organ_trial.v1`, OpenPI WS, LeRobot v3, MCAP/Foxglove, UDP bridge, optional 60 fps GUI) | Published `v0.3.0` binaries built without `--features serial`; `main` enables `--features serial` in 4-platform builds and closes all 3 audit defects — verified on virtual Feetech bus & PTY loopback only (physical desk servo field test still pending) |
| [`docs/design/RWC-ID-CMF-001.md`](docs/design/RWC-ID-CMF-001.md) · [`hardware/render-studio/`](hardware/render-studio/README.md) | Unified **Style A — Cold Charcoal Industrial Hardware** CMF constitution (Rev 1.1 Smooth-Curvature & Anti-Clutter Addendum: continuous `R >= 5 mm` shells, warm titanium `#9B958C`, single cinnabar `#D9381E` datum dot, zero boxy armor/stickers), machine-readable `cmf_tokens.json`, reusable Blender `5.3.1` studio engine (`rwc_studio.py`), and mandatory CAD-render honesty captions | Live CI-verified (`verify_render_studio.py`, pure stdlib) |
| [`hardware/orb-s1/`](hardware/orb-s1/README.md) | Flagship **`RWC-ORB S1`** `Ø200.0 mm` sphere-foldable desktop AI body: 4 `0.00 g`-support PETG STLs (`239.28 / 175.31 / 15.48 / 12.66 g`), 16-pair `0.000000 mm³` 3D sphere containment (`R_max = 86.75 mm <= 92.0 mm`), `23.1%` shoulder torque (`0.693 N·m`), `SF_tip = 2.52` anti-tipping (`1,450 g` ballast), browser fold & G-code sim JSONs (`sim/*.json`), 3 studio stills (`CAD Render · Unprinted`), and `bom.csv` | Design draft (`<= Level 2`); verified by `verify_orb_s1.py`, `manifold3d`, and `PrusaSlicer 2.9.4` — unprinted, no physical fold or servo tests yet |
| [`hardware/organ-compiler/`](hardware/organ-compiler/README.md) | Pure-3DP, **zero-loose-magnet** (`16 CFR Part 1262` eliminated) smooth sculptural `SO-101` / `STS3215` capsule wrist dock (`6.03 g`), `2.08 g` fit coupon, 5 smooth compositional primitives, Gen 1 (`7.32 g`) → Gen 2 (`9.40 g` / `43.8 min`, `112°` tapered scalloped crescent) aluminum-can claws (`0.00 g` PrusaSlicer support, `0.000 mm³` interference), real `PrusaSlicer` browser sim JSONs (`sim/*.json`), 4 studio renders (`CAD Render · Unprinted`), `212 KB` `.glb`, FDM XY/Z stress gate, and A4 ArUco mat | Design draft (`<= Level 2`); verified by `verify_organ_compiler.py`, `manifold3d`, and `PrusaSlicer 2.9.4` slicing — unprinted, no physical grasp tests yet |
| [`software/organ-loop/`](software/organ-loop/README.md) | Pure-stdlib safe Printer-MCP (`rwc-print` CLI & stdio MCP with unbypassable bed-clear / armed / mass / time / temp / watertight / 0-support gate across Mock, Moonraker, OctoPrint, and Bambu LAN dry-run builder), A4 calibration contract (`aruco_measure.py`), and deterministic Gen N → Gen N+1 failure evolution engine | Verified offline via `MockPrinter`, synthetic trial bundles (`SYNTHETIC_TRIAL_NOT_REAL_HARDWARE`), loopback HTTP, and local `PrusaSlicer` CLI only; zero physical prints or grasps yet |
| [`plugins/antigravity/`](plugins/antigravity/README.md) · [`AGENTS.md`](AGENTS.md) · [`AGENT_TASKS.json`](AGENT_TASKS.json) · [`skills/rwc-contributor/`](skills/rwc-contributor/SKILL.md) | Agent-native contributor layer, ready-to-install Antigravity/MCP plugin (`--mode sim-only` default), and single-command diff-aware PR gate ([`scripts/agent_pr_gate.py`](scripts/agent_pr_gate.py)) | Live CI-tested tooling (`verify_agent_layer.py`, `test_agent_pr_gate.py`) |
| [`docs/specs/rwc-module-standard-v2-draft.zh.md`](docs/specs/rwc-module-standard-v2-draft.zh.md) · [`tools/spec-calc/`](tools/spec-calc/README.md) | Module standard v2 (`2.0-draft.3`): `20 × 20 mm` `1U` 8-contact magnetic interface, electrical rules, 96 B 1-Wire EEPROM identity, `16 CFR Part 1262` magnet safety addendum, and spec calculators | Draft; not fabricated, not bench-tested |
| [`hardware/modules/_template/`](hardware/modules/_template/README.md) · [`hardware/modules/env-sense-1u/`](hardware/modules/env-sense-1u/README.md) · [`hardware/modules/tof-prox-1u/`](hardware/modules/tof-prox-1u/README.md) | v2 magnetic module starter template (`verify_module.py` + `product_id` registry) and concrete `1U` reference modules (`env-sense-1u` BME688 w/ KiCad 10 ERC/2L DRC=0 unfabricated PoC; `tof-prox-1u` VL53L4CD w/ `IRQ` & optical shell) | Design drafts (`<= Level 2`); `14+` adult bench notice; unprinted, unfabricated |
| [`hardware/core-board/`](hardware/core-board/README.md) | v2 Core Board Draft A KiCad 10 schematic, ERC report, and BOM | Schematic only (`0e/0w` ERC); unrouted, unfabricated |
| [`hardware/humanoid-a/`](hardware/humanoid-a/README.md) · [`hardware/humanoid-a/id-v2/`](hardware/humanoid-a/id-v2/README.md) | **RWC-H1A** wheeled humanoid design line: engineering docs (`STATUS-001`, `SENSE-001`, `TRADEOFF-001`, `POWER-001`, `CONVENTIONS-001`, `BRINGUP-001`), BOM, physics scripts, MuJoCo Menagerie split [`description/`](hardware/humanoid-a/description/README.md), archived Rev 1.0 exterior exploratory study [`id-v2/`](hardware/humanoid-a/id-v2/README.md) (`5` renders labeled `ID v2 Concept CAD Render · Unbuilt`, `verify_id_v2.py`), [`bench-stage0/`](hardware/humanoid-a/bench-stage0/README.md) (`~¥450` brake bench + `analyze_drop_test.py`), [`calib-jig/`](hardware/humanoid-a/calib-jig/README.md), [`bumper-ring/`](hardware/humanoid-a/bumper-ring/README.md), and 10 KiCad 10 [`electronics/`](hardware/humanoid-a/electronics/README.md) projects | Design draft (`<= Level 2`); not printed or built; `id-v2/` is an archived visual/CMF exploratory study not yet integrated into `STATUS-001` mechanical tolerances; `0/0 TBD-PINOUT` & `0e/0w` ERC across schematics; routed PoC boards remain unfabricated (zero Gerber/PnP; do not manufacture or energize) |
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
