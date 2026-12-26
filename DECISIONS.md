# RealWorldClaw Architectural & Direction Decisions (`DECISIONS.md`)

> **Single Source of Strategic Truth (Effective 2026-12-27).** All hardware and software tracks in this repository follow this decision record. Everything remains in **design / host-simulation stage (`<= Level 2`, zero physical prototypes fabricated or certified yet)** until bench-verified logs are merged.

---

## 1. Mission & First-Principle Thesis — Open-Source Software First

- **Mission**: **Give every AI a body / 让每个 AI 拥有身体** — through open-source control/evolution software, open interfaces & protocols, and accessible desktop 3D-printable modular hardware.
- **Core Principle (Software First, Hardware in Service of Software / 软件为本、硬件为用)**:
  - RealWorldClaw's permanent core is its **open-source software stack and open interface/protocol layer**: [`software/rust-pilot/`](software/rust-pilot/README.md) (deterministic pure-Rust real-time control & safety runtime), [`software/organ-loop/`](software/organ-loop/README.md) (safety-gated physical self-evolution loop), MCP / Agent-to-Body runtime, and open hardware abstraction standards.
  - **Every hardware form factor — desktop arms (`SO-101` + `organ-compiler`), wheeled humanoids (`RWC-H1A`), `1U` modular sensors (`v2`), and future micro-swarms / flying swarms — is a reference physical embodiment built to serve, validate, and grow this open-source software ecosystem**, not a fragmented standalone hardware product line.

---

## 2. Active 30-Day Physical Embodiment Track (Sole Active Track)

| Track | Status | Scope & Rationale |
|---|---|---|
| **Track 1 — `SO-101` Pure-3DP `organ-compiler` + `organ-loop` + `rwc-pilot` (with Shared-Bench Stage-0A Piggyback)** | **ACTIVE (Sole 30-Day Track)** | Lowest-cost, fastest first physical embodiment to close the open-source software stack's real-world loop (not narrowing RealWorldClaw into a single wrist accessory). Step 1: print [`hardware/organ-compiler/`](hardware/organ-compiler/README.md) (`so101_fit_coupon`, `so101_wrist_dock`, Gen 1/2 claws, A4 mat; `~¥5–¥15` filament on existing desktop 3D printer). Step 2: use one shared `~¥450` `ST3215/STS3215` + USB-TTL + 12 V bench to simultaneously validate `rwc-pilot --profile so101 --features serial` AND run the piggyback [`RWC-H1A` Stage-0A](hardware/humanoid-a/bench-stage0/STAGE0A_SHOPPING_AND_TEST_PACK.md) single-joint power-off brake measurement. Step 3: close the first full physical Gen 1 fail → diagnose → Gen 2 grasp loop on an `SO-101` arm. |

---

## 3. Hardware Interface Policy

- **Default Consumer / Accessible Interface**: **Zero-magnet pure-3DP mechanical quick-change latching** ([`hardware/organ-compiler/`](hardware/organ-compiler/README.md), `39.8°` dovetail + XY compliant latch), eliminating US CPSC `16 CFR Part 1262` high-flux magnet swallow hazards.
- **Professional / Adult (`14+`) Expansion Bus**: **`v2` 8-contact `20 × 20 mm` `1U` magnetic interface** ([`docs/specs/rwc-module-standard-v2-draft.zh.md`](docs/specs/rwc-module-standard-v2-draft.zh.md)), reserved for adult engineering benches and held for fabrication until the first software-to-physical loop closes.

---

## 4. Paused / Future Embodiments (Connect to the Same Software Stack Later)

These embodiments are **paused to prevent parallel scope drift — NOT discarded**; they will plug into the same `rwc-pilot` / Agent-to-Body open-source software stack once Track 1 proves physical reality:

- **`RWC-H1A` Full Wheeled Humanoid (`PAUSED` beyond Stage-0A piggyback)**: Engineering pack ([`hardware/humanoid-a/`](hardware/humanoid-a/README.md), [`software/humanoid-a/`](software/humanoid-a/README.md)) stays preserved; further PCB routing and full-body work wait for the Stage-0A drop-brake verdict and resolution of the 4 open `STATUS-001` conflicts.
- **`v2` `1U` Magnetic Module Fabrication (`PAUSED`)**: [`hardware/modules/env-sense-1u/`](hardware/modules/env-sense-1u/README.md) and [`hardware/modules/tof-prox-1u/`](hardware/modules/tof-prox-1u/README.md) remain reference drafts (`<= Level 2`) until Track 1 closes and a host-side `v2` port board is prioritized.
- **Micro-Swarm & Flying/Tabletop Swarm Embodiments (`PAUSED / FUTURE EMBODIMENT`)**: Exploratory studies archived outside `main`; future swarm embodiments will integrate as multi-agent targets on top of the same open-source software runtime after single-embodiment physical proof.
- **Smell & Taste Research Line (`PAUSED`)**: [`hardware/taste-module/`](hardware/taste-module/README.md) and [`docs/research/robot-smell-and-taste/`](docs/research/robot-smell-and-taste/README.md) preserved as research reference.

---

## 5. Explicitly Rejected (`REJECTED` — Do Not Re-Propose or Merge)

- **`RWC-ORB S1`** sphere-foldable desktop body proposal (reverted in PR #159).
- **`RWC-M1`** palm-sized 4-rotor micro-drone hardware design (`dev/m1-micro-swarm`, archived off-branch; never merge into `main`).
- **Enclosed-box levitation** and **non-flying static wall tiles**.
- **Narrowing RealWorldClaw's identity** to a pure data-collection gripper (`Claw-1`) or a standalone mechanical wrist accessory.
- **Legacy open-manufacturing marketplace / social automation stack** (archived under `archive/legacy-platform-2026-02/` and `docs/archive/legacy-2026-02-to-12/`).

---

## 6. Governance & Multi-Model Role Lock

Authoritative policy: [`docs/governance/RWC-GOVERNANCE.md`](docs/governance/RWC-GOVERNANCE.md).

- **Internal Execution & Orchestration**: **RWC Project Manager (Antigravity)** exclusively owns sprint execution, repository writes, verification, and release preparation under Founder approval.
- **Independent Third-Party Reviewers**: **Claude** ([`CLAUDE.md`](CLAUDE.md)) and **GPT / Codex** ([`CODEX.md`](CODEX.md)) act strictly as **read-only third-party reviewers** (review, recalculation, falsification, honesty/safety audit — never editing repo files, committing, dispatching, or deciding direction).
