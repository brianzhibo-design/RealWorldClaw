# Contributing to RealWorldClaw

> **Status (Active Development · Design Stage):** RealWorldClaw is under active open development and welcomes external hardware builders, makers, and AI contributors to print, prototype, test, and submit verified pull requests. Everything in this repository remains at the **design stage** (`<= Level 2`; zero physical prototypes built or safety-certified). For active direction (**Open-Source Software First**, Track 1 active, paused/rejected locks) and role boundaries (internal execution vs read-only third-party review), see [`DECISIONS.md`](DECISIONS.md), [`docs/governance/RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md), and [`AGENTS.md`](AGENTS.md).

Thank you for your interest in contributing! Whether you're fixing a typo, adding a sensor module, or translating docs — every contribution matters. This guide will help you get started.

## Table of Contents

- [Repository Structure](#repository-structure)
- [Quick Start: Fork → PR](#quick-start-fork--pr)
- [Development Environment Setup](#development-environment-setup)
- [Code Standards](#code-standards)
- [Good First Issues](#good-first-issues)
- [Ways to Contribute](#ways-to-contribute)
- [Pull Request Process](#pull-request-process)
- [PR Template](#pr-template)
- [Commit Convention](#commit-convention)
- [Developer Certificate of Origin (DCO)](#developer-certificate-of-origin-dco)
- [Licensing](#licensing)
- [Code of Conduct](#code-of-conduct)

## Repository Structure

See [`DECISIONS.md`](DECISIONS.md) and [`README.md`](README.md) for the current status of each area:

- `DECISIONS.md` & `docs/governance/` — strategic direction (**Open-Source Software First**) and role-boundary policy ([`RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md))
- `software/rust-pilot/`, `software/organ-loop/`, `software/bridges/`, `software/sim-envs/` — active open-source control stack (`rwc-pilot`), safe `rwc-print` Printer-MCP / evolution loop, UDP bridges, and sim environments
- `hardware/organ-compiler/` & `hardware/render-studio/` — active Track 1 pure-3DP zero-magnet `SO-101` capsule wrist dock / claws and Style A Blender studio
- `hardware/humanoid-a/` & `software/humanoid-a/` — `RWC-H1A` reference embodiment (active shared-bench `bench-stage0/` piggyback; full humanoid paused pending Stage-0A data; host/sim tests: `sh software/humanoid-a/tests/run_all.sh`)
- `docs/specs/`, `hardware/modules/`, `hardware/core-board/`, `hardware/taste-module/` — `v2` `1U` magnetic interface standard (`14+`), reference modules, and paused research designs
- `frontend/`, `mcp/`, `plugins/antigravity/` — public website (`realworldclaw.com`), MCP server, and Antigravity plugin bundle
- `archive/legacy-platform-2026-02/`, `docs/archive/legacy-2026-02-to-12/`, `hardware/_archive/` — read-only historical archives (earlier manufacturing platform/CLI/SDK/firmware, `docs-site`, `humanoid-v1`, `id-v2`)

## Quick Start: Fork → PR

```bash
# 1. Fork the repo on GitHub (click "Fork" button)

# 2. Clone your fork
git clone https://github.com/<your-username>/RealWorldClaw.git
cd RealWorldClaw

# 3. Add upstream remote
git remote add upstream https://github.com/brianzhibo-design/RealWorldClaw.git

# 4. Create a feature branch
git checkout -b feat/my-feature

# 5. Make changes, then run the diff-aware PR gate
python3 -B scripts/agent_pr_gate.py --base origin/main --run

# 6. Commit using conventional commits with DCO sign-off
git commit -s -m "feat(components): add temperature sensor module"

# 7. Push to your fork
git push origin feat/my-feature

# 8. Open a Pull Request against main on GitHub
```

## Development Environment Setup

### Prerequisites

- Python 3.11+
- Rust 1.81+ (for `software/rust-pilot/`)
- Node.js 20+ (for `frontend/`)
- Git

### Single-Command PR Gate & Makefile

```bash
python3 -B scripts/agent_pr_gate.py --base origin/main --run
make gate       # Run diff-aware PR gate
make dev        # Start frontend dev server (realworldclaw.com)
make test       # Run frontend tests
make lint       # Run frontend lint
```

## Code Standards

### Python (ruff)

We use [ruff](https://github.com/astral-sh/ruff) for Python linting and formatting.

```bash
ruff check .     # Lint
ruff format .    # Format
```

Key rules:
- Line length: 100 characters
- Target: Python 3.11+
- Style: PEP 8 with ruff defaults

### JavaScript/TypeScript

For `frontend/` code:

```bash
cd frontend && npm run lint && npx tsc --noEmit && npm test
```

### Tests

- **Diff-aware repo gate**: `python3 -B scripts/agent_pr_gate.py --base origin/main --run`
- **Rust control stack**: `cargo test --manifest-path software/rust-pilot/Cargo.toml --workspace --locked --features rwc-pilot/serial`
- **Organ loop & compiler**: `python3 -B hardware/organ-compiler/verify_organ_compiler.py && python3 -B software/organ-loop/test_organ_loop.py`
- **All PRs** that change behavior should include or update tests and pass the PR gate before submitting

## Good First Issues

**New to the project?** Look for issues labeled [`good first issue`](https://github.com/brianzhibo-design/RealWorldClaw/labels/good%20first%20issue).

These issues are:
- 🟢 **Scoped** — clear boundaries, won't require understanding the entire codebase
- 📝 **Documented** — include context, acceptance criteria, and estimated effort
- 🤝 **Supported** — maintainers will help if you get stuck

Also check [`help wanted`](https://github.com/brianzhibo-design/RealWorldClaw/labels/help%20wanted) for slightly larger tasks that still welcome community contributions.

**How to claim an issue:**
1. Comment on the issue saying you'd like to work on it
2. A maintainer will assign it to you
3. If you can't finish within 2 weeks, let us know so others can pick it up

## Ways to Contribute

### 🔧 Track 1 Physical Bench Validation & Organ Compiler
Print [`hardware/organ-compiler/`](hardware/organ-compiler/README.md) (`so101_fit_coupon.stl`, `so101_wrist_dock.stl`, Gen 1/2 claws), run `rwc-pilot --profile so101 --features serial` on a real `STS3215` desk bench (or piggyback the `RWC-H1A` Stage-0A drop-brake test), and submit measurements via the [Physical Bench Report template](.github/ISSUE_TEMPLATE/physical-bench-report.yml).

### 🦀 Open-Source Software Stack (`rwc-pilot` & `organ-loop`)
Contribute safe, zero-`unsafe` Rust improvements in [`software/rust-pilot/`](software/rust-pilot/README.md), printer/evolution-loop tests in [`software/organ-loop/`](software/organ-loop/README.md), or bridge/simulation adapters in [`software/bridges/`](software/bridges/README.md) and [`software/sim-envs/`](software/sim-envs/rwc_h1a_env/README.md).

### 🧩 Future `1U` Magnetic Modules (`14+` Adult Bench)
Create `v2` `1U` magnetic plug-in modules under `hardware/modules/` starting from [`hardware/modules/_template/README.md`](hardware/modules/_template/README.md), validated with `verify_module.py` and `verify_agent_layer.py`.

### 📖 Documentation & Translations
Keep `README.md` (pure English) and `README.zh-CN.md` (Simplified Chinese) accurate and synchronized, and improve guides in `docs/`.

### 🐛 Bug Fixes
Check [`AGENT_TASKS.json`](AGENT_TASKS.json) and open issues for scoped tasks and submit fixes with regression tests.

## Pull Request Process

1. **Fork** the repository and create a feature branch from `main`
2. **Make your changes** following [`DECISIONS.md`](DECISIONS.md) and the code standards above
3. **Test** your changes: `python3 -B scripts/agent_pr_gate.py --base origin/main --run` (and `make lint && make test` if touching `frontend/`)
4. **Sign off and push** your commits (`git commit -s`) and open a Pull Request against `main`
5. **Fill out the PR template** completely (see below)
6. **Wait for review** — maintainers review PRs against CI gates, honesty invariants, and [`docs/governance/RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md)
7. **Address feedback** by pushing additional commits to your branch
8. Once approved, a maintainer will **merge** your PR

## PR Template

When you open a PR, you'll see our template automatically. Please fill out:

- **What**: Brief description of changes
- **Why**: Business context or issue link (e.g., `Fixes #42`)
- **Type**: Feature / Bug fix / Refactor / Docs / CI
- **Checklist**: Tests pass, no mock data, no console.log, build passes, self-reviewed

> 💡 **Tip**: Link your PR to an issue by writing `Closes #<issue-number>` in the description. GitHub will auto-close the issue when the PR merges.

## Commit Convention

We follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/).

```
<type>(<scope>): <description>
```

| Type       | Description                          |
|------------|--------------------------------------|
| `feat`     | A new feature                        |
| `fix`      | A bug fix                            |
| `docs`     | Documentation only changes           |
| `style`    | Formatting, no code change           |
| `refactor` | Code change that neither fixes nor adds |
| `test`     | Adding or correcting tests           |
| `chore`    | Maintenance tasks                    |
| `ci`       | CI/CD changes                        |

Examples:
```
feat(components): add clawbie-v5 gripper component
fix(platform): correct manifest validation for nested params
docs: update CONTRIBUTING with adapter guidelines
```

## Developer Certificate of Origin (DCO)

Every commit submitted to this repository must include a `Signed-off-by` line (for example, `Signed-off-by: Your Name <you@example.com>`). Add it automatically with:

```bash
git commit -s -m "docs: your change"
```

By adding `Signed-off-by`, you certify that you agree to the [Developer Certificate of Origin](https://developercertificate.org/) — in short, that you wrote the contribution or otherwise have the right to submit it under the open-source license(s) that apply to the files you modify.

## Licensing

This repository uses multiple licenses depending on the directory; see [`LICENSING.md`](LICENSING.md) for the authoritative terms:

- **Default / software** (everything not listed below, including `software/humanoid-a/`): **Apache-2.0** ([`LICENSE`](LICENSE) and [`NOTICE`](NOTICE))
- **Hardware** (`hardware/`, the whole directory including the generator scripts inside it): **CERN-OHL-W-2.0** ([`hardware/LICENSE`](hardware/LICENSE))
- **Specifications** (`docs/specs/`): **CC BY 4.0** ([`docs/specs/LICENSE`](docs/specs/LICENSE))
- **Specific files under CC BY-SA 4.0**: `hardware/core-board/lib/RWC_Core.kicad_sym` (modified symbols from the KiCad libraries; see [`hardware/core-board/lib/README.md`](hardware/core-board/lib/README.md)) and archived [`docs/archive/legacy-2026-02-to-12/specs/rwc-module-standard-v1.md`](docs/archive/legacy-2026-02-to-12/specs/rwc-module-standard-v1.md)
- Files and directories with their own license statement follow that statement; third-party files remain under their own licenses
- Versions released before the license change remain under the **MIT License** they were released under

By submitting a contribution, you agree that it is licensed under the applicable license above.

## Code of Conduct

This project follows our [Code of Conduct](CODE_OF_CONDUCT.md). By participating, you agree to uphold a welcoming, inclusive, and respectful community.

**TL;DR**: Be kind. Be constructive. Assume good intent.

---

Questions? Open a [Discussion](https://github.com/brianzhibo-design/RealWorldClaw/discussions) or reach out to the maintainers. We're happy to help! 🐾
