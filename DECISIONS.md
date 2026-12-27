# RealWorldClaw Architectural & Direction Decisions (`DECISIONS.md`)

> **Single Source of Strategic Truth (Updated 2026-12-27).** All hardware and software tracks in this repository follow this decision record. Hardware status is reported strictly by empirical evidence: first physical calibration coupon (`WO-20261227-001`, `1.92 g` white PLA) was sliced and printed to `100%` (`29/29` layers) on a `Bambu Lab P2S` on `2026-12-27`, and **remains uncertified until physical caliper metrology closes the pass/rework verdict (`printed != certified`)**.

---

## 1. Identity, Mission & First-Principle Thesis — Autonomous Physical Agency (`RWC`)

- **Brand & Identity**: **`RealWorldClaw` (`RWC`)** is an open-source sovereign digital-life and physical-embodiment platform — bringing autonomous AI execution, persistent identity, and tool orchestration into the physical real world. `Claw` denotes physical-world agency, **not** a literal mechanical gripper or single-purpose robot arm accessory. External public branding is strictly **`RWC` / `RealWorldClaw`** only.
- **Mission**: **Give every AI a body / 让每个 AI 拥有身体** — enabling sovereign AI instances to autonomously design, dispatch (via local fabricators or transitional human work orders), physically measure, calibrate, and iterate real-world hardware (`Bits → Atoms → Metrology → Calibrated CAD`).
- **Core Principle (Software & Physical Production Loop First / 软件与物理闭环为本、硬件为用)**:
  - RealWorldClaw's permanent open-source core is its **model-agnostic software, sovereign identity specification, safety/budget protocol, and physical evidence loop**: [`docs/RWC_IDENTITY_AND_SOUL_SPEC.md`](docs/RWC_IDENTITY_AND_SOUL_SPEC.md), [`software/soul-runtime/`](software/soul-runtime/README.md) (thin persistent identity, atomic guards, and physical metrology/CAD calibration), [`skills/rwc-soul/`](skills/rwc-soul/SKILL.md) & [`skills/rwc-workorder/`](skills/rwc-workorder/SKILL.md), [`software/rust-pilot/`](software/rust-pilot/README.md) (deterministic pure-Rust real-time control), and [`software/organ-loop/`](software/organ-loop/README.md).
  - **Every hardware form factor — desktop arms (`SO-101` compatibility driver), desktop 3D-printed jigs/mechanisms, wheeled humanoids (`RWC-H1A`), `1U` modular sensors (`v2`), and future multi-agent swarms — is a replaceable physical embodiment built to serve and validate this open-source software stack**, never the company's sole identity.

---

## 2. Active 30-Day Physical Production Track (Sole Active Track)

| Track | Status | Scope & Rationale |
|---|---|---|
| **Track 1 — Closed-Loop Physical Production (`Bits → Atoms → Metrology → Calibrated CAD`)** | **ACTIVE (Sole 30-Day Track)** | Prove the complete AI-to-physical production loop at minimum cost before scaling embodiments. Step 1 (`PRINTED, AWAITING METROLOGY`): pre-register tolerances (`WO-20261227-001`), verify printer HMS & camera bed clearance, slice and print a `1.92 g` PLA calibration coupon (`hardware/organ-compiler/stl/so101_fit_coupon.stl`) on a desktop `Bambu Lab P2S`. Step 2 (`NEXT`): run physical caliper metrology via [`software/soul-runtime/rwc_metrology.py`](software/soul-runtime/rwc_metrology.py) to compute real shrinkage offsets (`PRINTER_CALIBRATION.json`) and log honest `PASS`/`REWORK` evidence into `PROVEN_MEMORY.jsonl`. Step 3: fabricate `WO-002` using calibrated CAD offsets and connect optional community actuators (such as an `SO-101` / `ST3215` bench + `RWC-H1A` Stage-0A piggyback test) once the calibration loop closes. |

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
