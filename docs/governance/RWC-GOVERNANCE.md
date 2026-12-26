# RealWorldClaw Governance & Role Boundaries (`RWC-GOVERNANCE`)

> **Single Source of Governance Truth.** This document works alongside [`DECISIONS.md`](../../DECISIONS.md) (strategic thesis & active track lock) and supersedes all archived February 2026 governance policies under [`docs/archive/legacy-2026-02-to-12/governance/`](../archive/legacy-2026-02-to-12/governance/).

> **Strategic Principle — Open-Source Software First (`软件为本、硬件为用`):** RealWorldClaw's mission is **Give every AI a body / 让每个 AI 拥有身体**. The open-source software stack and open interface/protocol layer (`rwc-pilot`, `organ-loop`, MCP/Agent-to-Body runtime) are the permanent core; all hardware form factors (arms, humanoids, `1U` modules, future micro-swarms) are reference embodiments that serve, validate, and grow this open-source software ecosystem.

---

## 1. Role Boundaries

| Role | Owner | Authority & Responsibilities | Hard Boundaries |
|---|---|---|---|
| **Founder** | Repository Owner | Locks product direction, physical-prototyping budgets, releases, and external communications. | Final decision-maker on scope changes and physical spend. |
| **RWC Project Manager** | **Antigravity** | Sole internal execution and orchestration owner: plans sprints, edits repository files, runs verifiers, maintains clean git history, and prepares PRs/releases for Founder approval. | Must obey all red-lines in [`AGENTS.md`](../../AGENTS.md); never pushes, publishes, or incurs paid/fabrication spend without explicit Founder approval. |
| **Third-Party Reviewers** | **Claude** & **GPT / Codex** | Strictly **read-only independent reviewers** ([`CLAUDE.md`](../../CLAUDE.md), [`CODEX.md`](../../CODEX.md)): architecture/code/CAD/physics review, independent recalculation, adversarial falsification, and honesty/safety auditing. | **Never** edit repository files, commit, branch, push, open PRs, dispatch agents, publish external posts, or decide direction. |
| **External Contributors** | Open-Source Community | Submit scoped community issues, physical bench measurements, 1U modules, and PRs following [`CONTRIBUTING.md`](../../CONTRIBUTING.md), [`AGENTS.md`](../../AGENTS.md), and [`skills/rwc-contributor/SKILL.md`](../../skills/rwc-contributor/SKILL.md). | Must pass all CI gates, DCO sign-off, and honesty/licensing checks. |

---

## 2. Third-Party Review Protocol

When internal high-impact changes (hardware architecture, safety thresholds, control-loop changes, releases, or major governance/spec updates) are reviewed by Claude or GPT/Codex:

1. Reviewers work strictly read-only against the target branch or diff and return a structured verdict (`PASS`, `CONDITIONAL`, or `BLOCK`) with exact `file:line` or calculation evidence.
2. Any `Blocker` finding must be resolved by the RWC Project Manager (Antigravity) and re-verified before merge or release.
3. PR descriptions record the review outcome in the optional **Third-Party Review (Claude / GPT)** section of [`.github/PULL_REQUEST_TEMPLATE.md`](../../.github/PULL_REQUEST_TEMPLATE.md).

---

## 3. Main Branch Protection & CI Gates

All changes landing on `main` must satisfy:

| Rule | Policy |
|---|---|
| Direct push / force push to `main` | Disabled (PR required; no force push; no branch deletion) |
| Commit hygiene | Conventional Commits + DCO sign-off (`git commit -s`); zero secrets, zero machine paths |
| Local pre-PR gate | `python3 -B scripts/agent_pr_gate.py --base origin/main --run` |
| Active CI workflows (`.github/workflows/ci.yml`) | `Frontend Build`, `Frontend Lint & Type Check`, `Frontend Tests`, `Quality Gates`, `Humanoid-A Software Tests`, `MCP Server Tests`, `Rust Pilot`, `Rust-C++ E2E`, `Electronics Verification` |

---

## 4. Non-Negotiable Honesty & Action Gates

1. **Zero Fabrication**: Never present simulation, CAD, or calculated estimates as physical bench measurements or photographs.
2. **Design-Stage Transparency**: Until physical first-article logs are committed and linked, subsystems remain `<= Level 2` and uncertified.
3. **Explicit Approval Gate**: Any paid API call, hardware purchase, PCB/3D-print fabrication order, public release tag, or external social post requires explicit Founder approval in the active turn.
