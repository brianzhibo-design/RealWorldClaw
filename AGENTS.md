# AGENTS.md — RealWorldClaw Contributor Guide for AI Agents

> **RealWorldClaw — Give every AI a body. / 让每个 AI 拥有身体**
> **Open-Source Software First (软件为本、硬件为用):** RealWorldClaw's permanent core is its open-source real-time control and physical self-evolution software stack (`rwc-pilot`, `organ-loop`, MCP / Agent-to-Body runtime). Every hardware form factor — desktop arms (`SO-101` + `organ-compiler`), wheeled humanoids (`RWC-H1A`), `1U` modular sensors (`v2`), and future micro-swarms — serves this software ecosystem. Active 30-day direction & paused/rejected locks live in [`DECISIONS.md`](DECISIONS.md).

---

## 0. Governance & Role Boundaries

Authoritative policy: [`DECISIONS.md`](DECISIONS.md) (direction & track locks) and [`docs/governance/RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md) (execution & reviewer boundaries).

- **Internal execution & orchestration**: owned exclusively by the **RWC Project Manager (Antigravity)**.
- **Internal third-party reviewers (`Claude` and `GPT / Codex`)**: strictly **read-only independent reviewers** (see [`CLAUDE.md`](CLAUDE.md) and [`CODEX.md`](CODEX.md)) — perform code/CAD/physics review, independent recalculation, falsification, and honesty/safety auditing; **never** directly modify repository files, commit, branch, open PRs, dispatch tasks, or set project direction.
- **External open-source contributors**: welcome to pick up scoped open tasks from [`AGENT_TASKS.json`](AGENT_TASKS.json), submit physical bench reports, or contribute 1U modules via [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`skills/rwc-contributor/SKILL.md`](skills/rwc-contributor/SKILL.md).

---

## 1. Non-Negotiable Honesty & Status Invariant

**This repository is a design snapshot (`design stage`).** Before making any edit or claim, internalize these ground truths:

- **Zero physical prototypes** have been printed, fabricated, assembled, weighed, or energized.
- **Zero safety certification** is claimed anywhere in this repository.
- Every subsystem in [`hardware/humanoid-a/docs/RWC-H1A-STATUS-001_模块成熟度与待设计清单.md`](hardware/humanoid-a/docs/RWC-H1A-STATUS-001_模块成熟度与待设计清单.md) is currently **`<= Level 2`** (maturity scale `0–4`).
- All 10 KiCad 10 projects in [`hardware/humanoid-a/electronics/README.md`](hardware/humanoid-a/electronics/README.md) and [`hardware/core-board/README.md`](hardware/core-board/README.md) are **unfabricated** (`0/0 TBD-PINOUT`, `0e/0w` ERC): **`2/11`** (`passive-id-board` 2L + `port-board-a` 4L `1.6 mm` 2 oz) are deterministic routed PoCs (`kicad-cli 10.0.9` DRC `0e/0w/0u`, `UNFABRICATED PROTOTYPE — NOT YET BUILT`), while the other **`9/11`** `.kicad_pcb` files remain `UNROUTED MECHANICAL TEMPLATE — NOT FOR FABRICATION` (0 tracks, 0 vias, 0 zones) — **zero Gerber/PnP files; never claim any board is fabrication-ready**.
- All firmware (`h-core`, `head-display`, `hand-v1`, `guard-board`) and control stacks (`rwc_h1a`, `rwc-pilot`) are verified in **host simulation / protocol loopback only** — never on real ESP32-S3, RP2040, STM32G030, or Feetech servos.
- **Never fabricate** hardware test results, bench measurements, current draws, or real-world weights. Tag design numbers clearly (`[spec]`, `[calc]`, `[assumed]`, `[untested]`).

---

## 2. Where Everything Lives

| Path | Role & Source of Truth | License (`LICENSING.md`) |
|---|---|---|
| [`DECISIONS.md`](DECISIONS.md) · [`docs/governance/RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md) · [`CLAUDE.md`](CLAUDE.md) · [`CODEX.md`](CODEX.md) | Single direction & governance SSOT (Open-Source Software First thesis, Track 1 active / paused / rejected locks, Antigravity execution owner, Claude & GPT/Codex read-only 3rd-party reviewer boundaries, branch & CI policy) | Apache-2.0 |
| [`AGENT_TASKS.json`](AGENT_TASKS.json) | Machine-readable open task registry (`rwc.agent_tasks.v1`) with verified repo inputs & commands | Apache-2.0 |
| [`skills/rwc-contributor/SKILL.md`](skills/rwc-contributor/SKILL.md) · [`plugins/antigravity/README.md`](plugins/antigravity/README.md) | Portable closed-loop contributor skill & ready-to-install Antigravity plugin bundle (`plugin.json` + safe `--mode sim-only` `mcp_config.json`) | Apache-2.0 |
| [`docs/specs/rwc-module-standard-v2-draft.zh.md`](docs/specs/rwc-module-standard-v2-draft.zh.md) | Open **v2.0-draft.3** 8-contact magnetic interface spec + [`tools/spec-calc/README.md`](tools/spec-calc/README.md) | CC BY 4.0 |
| [`hardware/modules/_template/README.md`](hardware/modules/_template/README.md) · [`hardware/modules/env-sense-1u/README.md`](hardware/modules/env-sense-1u/README.md) · [`hardware/modules/tof-prox-1u/README.md`](hardware/modules/tof-prox-1u/README.md) | Starter manifest (`module.json`) + validator (`verify_module.py`), 1U `BME688` reference (`96 B` EEPROM, KiCad 10 ERC/2L DRC=0 unfabricated PoC, `3.08 g` `0.00 g`-support shell), and 1U `VL53L4CD` ToF reference (`96 B` EEPROM `IRQ`, `3.08 g` `0.00 g`-support optical shell); includes `14+` / `16 CFR Part 1262` high-flux magnet safety notices | CERN-OHL-W-2.0 |
| [`docs/design/RWC-ID-CMF-001.md`](docs/design/RWC-ID-CMF-001.md) · [`hardware/render-studio/README.md`](hardware/render-studio/README.md) | Unified **Style A — Cold Charcoal Industrial Hardware** CMF constitution (Rev 1.1 Smooth-Curvature & Anti-Clutter Addendum: continuous `R >= 5 mm` shells, zero boxy armor/stickers, warm titanium `#9B958C` + single cinnabar `#D9381E` datum dot), machine-readable `cmf_tokens.json`, reusable Blender `5.3.1` Cycles PBR studio engine (`rwc_studio.py`), and pure-stdlib verifier (`verify_render_studio.py`); mandatory CAD-render honesty captions | CC BY 4.0 / Apache-2.0 |
| [`hardware/organ-compiler/README.md`](hardware/organ-compiler/README.md) | Pure-3DP, **zero-loose-magnet** (`16 CFR Part 1262` eliminated) smooth sculptural `SO-101` / `STS3215` capsule wrist dock (`so101_wrist_dock.stl`, `6.03 g`), fit coupon (`so101_fit_coupon.stl`, `2.08 g`), 5 smooth compositional primitives, Gen 1 (`7.32 g`) → Gen 2 (`9.40 g` / `43.8 min`, `112°` wrap tapered scalloped crescent) aluminum-can claws, real `PrusaSlicer` browser sim JSONs (`sim/gcode_sim_data.json`, `sim/assembly_sim_data.json`), 4 studio renders (`CAD Render · Unprinted`) + `212 KB` `.glb`, FDM XY/Z stress check, and ISO A4 ArUco calibration mat (`a4_calibration_mat.svg`); unprinted design stage | CERN-OHL-W-2.0 |
| [`hardware/core-board/README.md`](hardware/core-board/README.md) | v2 Core Board Draft A KiCad 10 schematic | CERN-OHL-W-2.0 (`lib/RWC_Core.kicad_sym` CC BY-SA 4.0) |
| [`hardware/humanoid-a/README.md`](hardware/humanoid-a/README.md) | RWC-H1A wheeled humanoid (PAUSED beyond Stage-0A piggyback per `DECISIONS.md`): docs (`STATUS-001`, `SENSE-001`, `TRADEOFF-001`, `POWER-001`, `CONVENTIONS-001`, `BRINGUP-001`), BOM, physics calc (`arm_tradeoff.py`, `power_budget.py`, `status_conflicts.py`), MuJoCo Menagerie split [`description/`](hardware/humanoid-a/description/README.md), [`bench-stage0/`](hardware/humanoid-a/bench-stage0/README.md) (`STAGE0A_SHOPPING_AND_TEST_PACK.md` + `analyze_drop_test.py`), [`calib-jig/`](hardware/humanoid-a/calib-jig/README.md), [`bumper-ring/`](hardware/humanoid-a/bumper-ring/README.md), 10 KiCad 10 [`electronics/`](hardware/humanoid-a/electronics/README.md) projects (`10/10` PDFs, `2/11` routed PoCs + `9/11` unrouted templates, `pcb_placement_check.py`, [`DFM-READINESS-001.md`](hardware/humanoid-a/electronics/DFM-READINESS-001.md)); earlier Rev 1.0 exterior exploratory study archived at [`hardware/_archive/legacy-2026-12/humanoid-a-id-v2/`](hardware/_archive/legacy-2026-12/humanoid-a-id-v2/README.md) | CERN-OHL-W-2.0 (9 derived KiCad `.kicad_sym` libs CC BY-SA 4.0) |
| [`hardware/taste-module/README.md`](hardware/taste-module/README.md) | P1 salinity probe, C1 capsule, G1 smell head, KiCad `probe-board`, 3-zone FDM shell [`CAD_README.md`](hardware/taste-module/CAD_README.md) (`33.96 g`, `0.00 g` support, `verify_taste_cad.py`), unified [`signal/`](hardware/taste-module/signal/README.md) layer | CERN-OHL-W-2.0 |
| [`software/humanoid-a/README.md`](software/humanoid-a/README.md) | Python stdlib `rwc_h1a` daemon/CLI/MCP bridge, 4 C++17 host-tested firmwares, 7 H1A manifests, 5 manuals, runtime operate skill (`software/humanoid-a/skill/SKILL.md`) | Apache-2.0 |
| [`software/rust-pilot/README.md`](software/rust-pilot/README.md) | Brain-agnostic pure-Rust real-time control stack (`rwc-proto`, `rwc-core`, `rwc-brain`, `rwc-pilot`, `v0.3.1` with `--features serial` in the 4-platform release workflow, isolated `--profile so101` status/GUI/MCP with 8 tools, safe `FeetechLiveController` `<= 16 deg/s` + `rwc.organ_trial.v1` telemetry — verified on virtual Feetech bus & PTY loopback; physical desk servo field test still pending; earlier `v0.3.0` pre-release omitted `--features serial`) | Apache-2.0 |
| [`software/organ-loop/README.md`](software/organ-loop/README.md) | Pure-stdlib safe Printer-MCP (`rwc-print` CLI & stdio MCP with unbypassable bed-clear / armed / mass / time / temp / watertight / 0-support gate across Mock, Moonraker, OctoPrint, and Bambu LAN dry-run builder), A4 calibration contract (`aruco_measure.py`), and deterministic Gen N → Gen N+1 failure evolution engine (`evolution_loop.py`); verified offline via `MockPrinter`, synthetic trials, and local `PrusaSlicer` CLI only | Apache-2.0 |
| [`software/bridges/README.md`](software/bridges/README.md) · [`software/sim-envs/rwc_h1a_env/README.md`](software/sim-envs/rwc_h1a_env/README.md) | Standalone zero-bloat `dora-rs` / ROS 2 UDP bridge pack (`test_bridges.py`) and LeRobot / MuJoCo / Genesis `v1.7` sim-env adapter (`software/sim-envs/rwc_h1a_env/test_env.py`) | Apache-2.0 |
| [`frontend/`](frontend/) · [`mcp/`](mcp/) | Public website (`realworldclaw.com`) and standalone MCP server (legacy manufacturing platform/CLI/SDK/firmware archived read-only under [`archive/legacy-platform-2026-02/`](archive/legacy-platform-2026-02/)) | Apache-2.0 |

---

## 3. Hard Engineering Red-Lines

1. **Single-Source Manifests (`software/humanoid-a/manifests/`)**:
   - **NEVER** hand-edit generated `*.json` or `digests.json` under `software/humanoid-a/manifests/`.
   - Always edit `software/humanoid-a/manifests/build_manifests.py` and re-run `python3 -I software/humanoid-a/manifests/build_manifests.py` so canonical UTF-8 JSON SHA-256 8-byte `manifest_digest` values and `ident.py` 96-byte EEPROM records stay synchronized.
2. **Rust Safety Ratchet (`software/rust-pilot/`)**:
   - Keep `#![forbid(unsafe_code)]` across all 4 crates (`rwc-proto`, `rwc-core`, `rwc-brain`, `rwc-pilot`).
   - Non-test production sources under `software/rust-pilot/crates/*/src/` MUST have **`0` `.unwrap()`**, **`0` `panic!()`**, **`0` `todo!()`**, **`0` `unimplemented!()`**, and **zero new `.expect()`** above `software/rust-pilot/.unwrap-budget.json`. Verify with `python3 -B software/rust-pilot/scripts/check_unwrap_budget.py --check`.
   - Never bypass paid cloud API gates (`--allow-paid-api` + provider key required; `--check-brain-gate` must remain `gated` by default).
   - Never commit Cargo `target/` build artifacts under `software/rust-pilot/`.
3. **3D Printing / CAD Constraints (`docs/specs/07-fdm-printing.md`, `docs/specs/rwc-module-standard-v2-draft.zh.md` §2.8)**:
   - Target an ordinary desktop FDM printer: **`0.4 mm` nozzle**, `0.2 mm` layer height, PLA or PETG, wall thickness `>= 1.2 mm` structural (`2.0 mm` housing recommended), overhangs `<= 45°`, **`0.00 g` auto-support target**, fits `<= 220 × 220 mm` bed, watertight STL (`is_watertight=True`).
   - On v2 8-contact magnetic modules (`R-X19`, `R-X20`), printed shells hold components only and **never** act as stop datum or contact height reference (PCB + metal standoffs/pins govern contact geometry; B-side housing sits recessed `>= 0.1 mm`).
4. **KiCad 10 Schematics (`hardware/humanoid-a/electronics/`)**:
   - Projects use KiCad 10 (`version 20260306`). Do **not** hand-edit `.kicad_sch` files generated by `hardware/humanoid-a/electronics/<board>/tools/build.py` scripts; update the generator and re-run `hardware/humanoid-a/electronics/<board>/tools/verify_sch.py`.
   - Maintain **`0 / 0 TBD-PINOUT`** and **`kicad-cli sch erc --severity-all --exit-code-violations` = `0 errors, 0 warnings`**. Never leave `.kicad_prl` sidecars in git.
5. **Frontend Quality Gates (`.github/workflows/ci.yml`)**:
   - Zero `mock` / `MOCK` / `fake` / `dummy` strings or `alert(` calls in `frontend/app/**/*.{ts,tsx}` (outside test files).
6. **Cleanliness, Licensing & DCO (`CONTRIBUTING.md`, `LICENSING.md`)**:
   - Leave zero `__pycache__`, `.pyc`, `.DS_Store`, `.kicad_prl`, or local absolute machine paths.
   - Sign off every commit with DCO (`git commit -s`, Conventional Commits). Preserve directory-specific licenses in `LICENSING.md`.

---

## 4. Exact Local Verification Commands

For day-to-day PRs, start with the **single-command diff-aware PR gate** (`scripts/agent_pr_gate.py`), which inspects your git diff against `origin/main` and runs every impacted verifier (including auto-discovered `hardware/modules/<mod>/verify_*.py` scripts), `ruff check --no-cache` on touched Python files, cross-module `(vendor_id, product_id)` / `model` uniqueness checks via `scripts/verify_agent_layer.py`, honesty/hygiene scans, and stray-file guards automatically:

```sh
# 0. Single-command diff-aware PR gate (recommended first command on every branch)
python3 -B scripts/agent_pr_gate.py --base origin/main --run
python3 -B scripts/test_agent_pr_gate.py
```

Or run domain suites directly from the repository root (always pass `-B` to `python3` to avoid `__pycache__` pollution):

```sh
# 1. Agent-native layer, Style A CMF studio, v2 magnetic modules & physical-organ evolution loop
python3 -B scripts/verify_agent_layer.py
python3 -B hardware/render-studio/verify_render_studio.py
python3 -B hardware/modules/_template/verify_module.py --template
python3 -B hardware/modules/env-sense-1u/verify_env_sense.py
python3 -B hardware/modules/tof-prox-1u/verify_tof_prox.py
python3 -B hardware/organ-compiler/verify_organ_compiler.py
python3 -B software/organ-loop/test_organ_loop.py
python3 -B software/organ-loop/evolution_loop.py --synthetic-evolution-demo --json > /dev/null

# 2. H1A electronics, PCB templates/PoC, placement/routing, DFM, URDF/Menagerie MJCF, conventions, CAD & physics
python3 -B hardware/humanoid-a/electronics/verify_all.py
python3 -B hardware/humanoid-a/electronics/verify_pcb_templates.py
python3 -B hardware/humanoid-a/electronics/pcb_placement_check.py --check
python3 -B hardware/humanoid-a/electronics/check_dfm_bom.py --check
python3 -B hardware/humanoid-a/description/generate_description.py --check
python3 -B hardware/humanoid-a/description/verify_description.py
python3 -B hardware/humanoid-a/description/verify_conventions.py --check
python3 -B hardware/humanoid-a/bench-stage0/verify_stage0.py
python3 -B hardware/humanoid-a/bench-stage0/analyze_drop_test.py --template-check
python3 -B hardware/humanoid-a/bumper-ring/verify_bumper.py
python3 -B hardware/humanoid-a/calib-jig/verify_calib_jig.py
python3 -B hardware/humanoid-a/calc/arm_tradeoff.py --check
python3 -B hardware/humanoid-a/calc/power_budget.py --check
python3 -B hardware/humanoid-a/calc/status_conflicts.py --check

# 3. H1A Python software & all 4 C++17 host-tested firmwares
ruff check software/humanoid-a
sh software/humanoid-a/tests/run_all.sh

# 4. Rust deterministic control stack (rwc-pilot)
python3 -B software/rust-pilot/scripts/check_unwrap_budget.py --check
ruff check --no-cache software/rust-pilot/scripts
cargo fmt --manifest-path software/rust-pilot/Cargo.toml --all -- --check
cargo clippy --manifest-path software/rust-pilot/Cargo.toml --workspace --all-targets --locked -- -D warnings
cargo clippy --manifest-path software/rust-pilot/Cargo.toml --workspace --all-targets --locked --features rwc-pilot/serial -- -D warnings
cargo test --manifest-path software/rust-pilot/Cargo.toml --workspace --locked
cargo test --manifest-path software/rust-pilot/Cargo.toml --workspace --locked --features rwc-pilot/serial

# 5. Taste-module CAD & unified signal layer
python3 -B hardware/taste-module/verify_taste_cad.py
python3 -B hardware/taste-module/signal/test_flavor_signal.py

# 6. Standalone bridges (dora-rs + ROS 2) & LeRobot/MuJoCo/Genesis sim-envs
python3 -B software/bridges/tests/test_bridges.py
python3 -B software/sim-envs/rwc_h1a_env/test_env.py

# 7. Frontend (when modifying frontend/)
cd frontend && npm run lint && npx tsc --noEmit && npm test && npm run build
```

---

## 5. How to Pick Up Work

1. Read [`AGENT_TASKS.json`](AGENT_TASKS.json) and select an `"open"` task (filter `"requires_physical_hardware": false` for pure software/CAD/schematic/firmware-port work).
2. Follow the end-to-end closed-loop workflow in [`skills/rwc-contributor/SKILL.md`](skills/rwc-contributor/SKILL.md) and gate your diff with `python3 -B scripts/agent_pr_gate.py --base origin/main --run`.
3. If creating a new v2 plug-in module, start from [`hardware/modules/_template/README.md`](hardware/modules/_template/README.md), reference the first concrete 1U module [`hardware/modules/env-sense-1u/README.md`](hardware/modules/env-sense-1u/README.md), and validate with `hardware/modules/_template/verify_module.py`.
