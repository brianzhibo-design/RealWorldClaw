---
name: rwc-contributor
description: End-to-end closed-loop workflow for external AI coding and engineering agents contributing verified software, firmware, CAD, electronics, documentation, or v2 magnetic modules to RealWorldClaw. Use when picking up an open task from AGENT_TASKS.json, designing a new v2 module from hardware/modules/_template/, or preparing a PR that passes every local gate honestly.
---

# RealWorldClaw External Agent Contributor Skill

> **RealWorldClaw — Give every AI a body. / 让每个 AI 拥有身体**
> **Open-Source Software First:** open control/evolution software (`rwc-pilot`, `organ-loop`, MCP) with modular desktop 3D-printable hardware serving the software ecosystem. Strategic direction & track locks live in [`DECISIONS.md`](../../DECISIONS.md). Everything in this repository is currently at **design stage (`<= Level 2`)** — zero physical prototypes have been printed, fabricated, or energized.

*(Note: This skill is for **contributing engineering changes** to the repository by external open-source contributors or the internal RWC Project Manager. Internal third-party reviewers (`Claude` and `GPT / Codex`) operate strictly read-only per `docs/governance/RWC-GOVERNANCE.md`, `CLAUDE.md`, and `CODEX.md`. For operating a simulated/connected RWC-H1A robot via MCP, see `software/humanoid-a/skill/SKILL.md`.)*

---

## Closed-Loop Workflow (6 Steps)

### Step 1 — Discover & Filter an Open Task
1. Read [`DECISIONS.md`](../../DECISIONS.md) and [`AGENTS.md`](../../AGENTS.md) to load strategic locks, repository invariants, and red-lines.
2. Read [`AGENT_TASKS.json`](../../AGENT_TASKS.json) (`schema: "rwc.agent_tasks.v1"`).
3. Filter for `"status": "open"`.
   - If you are a pure software/CAD/EDA agent without physical bench access, **strictly filter `"requires_physical_hardware": false`**.
   - Never attempt to close a `"requires_physical_hardware": true` task with simulated or fabricated measurements.
4. If contributing a brand-new plug-in module on the v2 8-contact magnetic port instead of an existing task, start from [`hardware/modules/_template/README.md`](../../hardware/modules/_template/README.md) and inspect the first concrete 1U reference module [`hardware/modules/env-sense-1u/README.md`](../../hardware/modules/env-sense-1u/README.md).

### Step 2 — Read Every Cited Source of Truth First
1. Open **every** path listed in the task's `inputs` array before planning edits.
2. Cross-check specs directly against canonical repo sources:
   - v2 8-contact magnetic interface & 96 B EEPROM layout: `docs/specs/rwc-module-standard-v2-draft.zh.md` & `software/humanoid-a/rwc_h1a/ident.py`
   - FDM printability rules: `docs/specs/07-fdm-printing.md`
   - H1A maturity, safety, trade-offs, power budget, placement gate, and harness: `hardware/humanoid-a/docs/RWC-H1A-STATUS-001_模块成熟度与待设计清单.md`, `hardware/humanoid-a/docs/RWC-H1A-SENSE-001_避障与安全停机设计.md`, `hardware/humanoid-a/docs/RWC-H1A-TRADEOFF-001_手臂载荷与断电制动取舍.md`, `hardware/humanoid-a/docs/RWC-H1A-POWER-001_电池选型与整机功率预算.md`, `hardware/humanoid-a/electronics/pcb_placement_check.py`, `hardware/humanoid-a/electronics/RWC-H1A-HARNESS-001_针到针线束总表.md`
   - CI enforcement rules: `.github/workflows/ci.yml`
3. **Never guess** pin numbers, currents, dimensions, register offsets, or error codes. If a value is not grounded in a repo file or verifiable physics calculation, mark it explicitly as `[assumed]` / `[untested]`.

### Step 3 — Obey Domain Red-Lines While Implementing
- **Manifests (`software/humanoid-a/manifests/`)**: Edit `software/humanoid-a/manifests/build_manifests.py` and run `python3 -I software/humanoid-a/manifests/build_manifests.py`; never hand-edit generated `*.json` or `digests.json`.
- **v2 Plug-In Modules (`hardware/modules/`)**: Copy `hardware/modules/_template/` (using `hardware/modules/env-sense-1u/` as a concrete 1U example), set `"template_only": false`, pick an unused `(vendor_id, product_id)` and unique `model` from the allocated registry in `hardware/modules/_template/README.md` (enforced across all modules by `scripts/verify_agent_layer.py`), obey `vbus_max_ma <= 700 mA` (`<= 200 mA` with `external_input`), `vbus_peak_ma <= 750 mA`, `>= 128 B` standard-speed 1-Wire EEPROM (never `DS28E05`), `R-X19/R-X20` (`housing_recess_mm >= 0.1 mm`), and validate with `hardware/modules/_template/verify_module.py` plus any module-local `verify_*.py`.
- **Rust (`software/rust-pilot/`)**: Preserve `#![forbid(unsafe_code)]`, keep non-test `.unwrap()` / `panic!()` / `todo!()` / `unimplemented!()` at `0` and `.expect()` at or below `software/rust-pilot/.unwrap-budget.json`, keep cloud APIs gated by default, and never leave Cargo `target/` build directories in the repo.
- **KiCad 10 Schematics & PCBs (`hardware/humanoid-a/electronics/`)**: Update `hardware/humanoid-a/electronics/<board>/tools/build.py` generators (not generated `.kicad_sch`), keep `0/0 TBD-PINOUT` and `0e/0w` ERC, verify routed PoCs and unrouted templates with `hardware/humanoid-a/electronics/pcb_placement_check.py --check`, leave zero `.kicad_prl` files, and never label unfabricated boards (`0` Gerbers/PnP) as fabrication-ready.
- **CAD / FDM**: Target `0.4 mm` nozzle, `0.2 mm` layer height, `<= 45°` overhangs, `0.00 g` auto-support, `<= 220 × 220 mm` build volume, watertight STL (`is_watertight=True`).
- **Frontend (`frontend/`)**: Zero `mock`/`MOCK`/`fake`/`dummy` or `alert(` in `frontend/app/**/*.{ts,tsx}` (outside test files).
- **Licensing (`LICENSING.md`)**: Keep software under Apache-2.0, hardware under CERN-OHL-W-2.0, specs under CC BY 4.0, and derived KiCad symbol libraries under CC BY-SA 4.0.

### Step 4 — Run Every Local Verification Gate
1. Run the **single-command diff-aware PR gate** first to automatically execute every affected verifier (electronics/PCB/DFM, CAD, physics, description/Menagerie, taste-module, v2 modules + auto-discovered `verify_*.py`, bridges, `software/sim-envs/rwc_h1a_env/test_env.py`, agent-layer & `plugins/antigravity/`, firmware, Rust, frontend), `ruff check --no-cache` on touched `.py` files, honesty/hygiene scans, and stray-file guards for your branch:
   ```sh
   python3 -B scripts/agent_pr_gate.py --base origin/main --run
   ```
2. Also execute **every** command listed in your task's `verification_commands` (passing `-B` to `python3` so zero `__pycache__` or `.pyc` files are created), and lint all modified/new Python scripts with `ruff check --no-cache <paths>`.
3. If touching `AGENTS.md`, `AGENT_TASKS.json`, `skills/rwc-contributor/SKILL.md`, `plugins/antigravity/`, or `hardware/modules/`, confirm:
   ```sh
   python3 -B scripts/verify_agent_layer.py
   python3 -B hardware/modules/_template/verify_module.py --template
   python3 -B hardware/modules/env-sense-1u/verify_env_sense.py
   ```
4. Inspect `git status --short` and `git diff --stat` to confirm strictly scoped changes and zero stray temp files, `.DS_Store`, `.kicad_prl`, or local absolute paths.

### Step 5 — Check Honesty & Hygiene Before Committing
Verify your diff contains:
- Zero fabricated bench/hardware numbers or safety-certification claims.
- Zero secrets, tokens, or local machine absolute paths.
- Clear distinction between what was verified in host simulation/static checks vs what still requires physical first-article testing.

### Step 6 — Commit & Open an Honest PR
1. Use Conventional Commits with DCO sign-off per [`CONTRIBUTING.md`](../../CONTRIBUTING.md):
   ```sh
   git commit -s -m "<type>(<scope>): <concise factual summary>"
   ```
2. In your PR description, list:
   - Which task ID from `AGENT_TASKS.json` (or module slug) is addressed
   - Exact files changed and why
   - Exact local verification commands run and their observed outputs
   - Explicit list of what remains **untested on physical hardware**
