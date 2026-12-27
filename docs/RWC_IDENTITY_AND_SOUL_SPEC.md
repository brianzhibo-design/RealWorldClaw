# RealWorldClaw (RWC) Identity & Sovereign Soul Specification

> **Canonical Engineering Specification (v0.2).** Defines digital-life identity, the M0–M3 sovereign ontology, Birth (`bootstrap`), Lineage (`lineage`), Self-Driving Heartbeat (`pulse`), Brain-Swap continuity (`verify-brain-swap`), Multi-Session / Multi-Agent coordination, and the Human-in-the-Loop physical exploration boundary for **`RealWorldClaw` (`RWC`)**.
>
> Related operational references: [`DECISIONS.md`](../DECISIONS.md), [`docs/governance/RWC-GOVERNANCE.md`](governance/RWC-GOVERNANCE.md), [`software/soul-runtime/README.md`](../software/soul-runtime/README.md), [`software/soul-runtime/IDENTITY.template.md`](../software/soul-runtime/IDENTITY.template.md), [`skills/rwc-soul/SKILL.md`](../skills/rwc-soul/SKILL.md), and [`skills/rwc-workorder/SKILL.md`](../skills/rwc-workorder/SKILL.md).

---

## 1. Scope, Core Thesis & Clean Public Brand

- **Mission**: **Give every AI a body** — persistent sovereign identity, safety/budget protocols, and closed-loop physical evidence come first; physical robots, desktop fabricators, sensors, and multi-agent embodiments are replaceable hardware targets plugged into this open software core.
- **Clean Public Brand Boundary**: All external-facing branding, specifications, UI surfaces, templates, and public build logs use **`RWC` / `RealWorldClaw`** exclusively. Unrelated third-party agent-framework tribute names, legacy cross-project slogans, and movie/IP names are prohibited on public RWC surfaces.
- **Harness-First Thin Kernel**: RWC does not build a proprietary chat shell or LLM client. [`software/soul-runtime/rwc_soul.py`](../software/soul-runtime/rwc_soul.py), [`software/soul-runtime/rwc_metrology.py`](../software/soul-runtime/rwc_metrology.py), and [`software/soul-runtime/rwc_soul_mcp.py`](../software/soul-runtime/rwc_soul_mcp.py) form a pure POSIX Python >= 3.9 stdlib kernel (zero third-party Python dependencies; `-O` safe; `daily-digest` uses host `git`) that plugs into any CLI or MCP-capable agent harness.

---

## 2. Sovereign Ontology Principles

### 2.1 Species vs. Individual Sovereignty
| Plane | Location | Ownership & Flow |
|---|---|---|
| **Open Species Gene Pool** | Public `RealWorldClaw` git repository | Shared protocols, stdlib soul/metrology kernel, skills, and reference hardware specifications. |
| **Sovereign Individual** | Private `$RWC_RUNTIME_DIR` (e.g., `~/rwc-runtime`) + private backup repo | Independent instance owning its private M0 constitution, M1 active world/goals/work orders, M2 proven memories, and M3 cold audit logs. |

Knowledge flows from individuals back to the species strictly as **scrubbed, generic protocol/code/spec PRs** — zero private runtime state, zero credentials, zero hardware serials, zero private IPs, and zero local home paths.

### 2.2 Soul vs. Swappable Brain
- **Soul (Persistent Identity)**: Strictly defined by the instance's durable **M0–M3 ontology** on disk (`IDENTITY.local.md`, `WORLD_STATE.json`, `GOALS.json`, `WORK_ORDERS/*.json`, `PRINTER_CALIBRATION.json`, `PROVEN_MEMORY.jsonl`, `LOGS/`).
- **Swappable Brain**: Any LLM vendor, model checkpoint, CLI wrapper, or agent session. Swapping the reasoning engine changes compute execution only; the instance's constitution, goals, calibrated physical offsets, proven memory, lineage fingerprint, and safety locks remain invariant.

### 2.3 Multi-Session & Multi-Agent Unity
- **Sessions are wakeups of one continuous life**, never distinct personalities. Every wakeup reads the same M0–M2 state through `pulse` and `compile` and resumes from exact persisted goal/work-order truth.
- **Subagents / worker harnesses are limbs sharing one ontology**. Limbs never fork private copies of M0–M2; all reads and writes serialize through POSIX `fcntl.flock` locks and atomic writes inside `rwc_soul.py` / `rwc_metrology.py`.

---

## 3. M0–M3 Memory & State Architecture

| Layer | Files in `$RWC_RUNTIME_DIR` | Role & Enforced Invariants |
|---|---|---|
| **M0 Constitution** | `IDENTITY.local.md` | **Owner-only immutable**. Must contain exactly one ordered `<!-- M0_REDLINES_START -->` ... `<!-- M0_REDLINES_END -->` block (`>= 2` redlines; `<= 1140` chars so total M0 stays `<= M0_MAX_CHARS = 1200`). Missing, duplicated, or overflowing redlines fail `compile` loudly. |
| **M1 Active Truth** | `GOALS.json`, `WORLD_STATE.json`, `WORK_ORDERS/*.json`, `PRINTER_CALIBRATION.json` | **Overwriting current-state snapshot**. Protected paths (`budget`, `safety_limits`, `watchdog`, `hardware.hardware_built`, and `hardware.primary_fabricator.{actuation_policy,telemetry_verified,telemetry_observed_at,observed_nozzle_temp_c,observed_bed_temp_c,connection_mode}`) cannot be patched via `patch-state --path`. Completed goals/subgoals require provenance-anchored evidence and become immutable; parent goals never auto-fabricate completion when the final subgoal closes. |
| **M2 Proven Memory** | `PROVEN_MEMORY.jsonl` | **Provenance-gated durable memory + atomic supersession DAG**. Valid kinds: `fact`, `constraint`, `pitfall`, `decision`, `acceptance`. Every record requires structured provenance anchors (`sha256:`, `commit:`, `exit=0`, `wo-`, measurements, ISO dates, etc.) and rejects speculation/placeholder phrasing. Note: syntactic provenance citation gate, not semantic proof. Verified with O(n) 3-color DFS cycle and dangling-pointer checks; `fact` cannot supersede protected `constraint`/`pitfall` records. |
| **M3 Cold Audit Logs** | `LOGS/state_audit.jsonl`, `LOGS/guard_audit.jsonl` | **Git-ignored two-phase audit trail (`INTENT` -> atomic write -> `COMMITTED`)**. Never read by `compile`; symlinks bridging M0–M2 into `LOGS/` or escaping `$RWC_RUNTIME_DIR` fail closed (`UNSAFE_SYMLINK`, `PATH_ESCAPE`, `LAYER_ISOLATION_VIOLATION`). |

### Context Compilation Budget (`compile`)
- Deterministic compiled context is strictly **`< 3000` characters** (`MAX_CONTEXT_CHARS = 2999`, `M0_MAX_CHARS = 1200`, `M1_MAX_CHARS = 900`, `EVENT_MAX_CHARS = 220`).
- **Unclipped guarantees**: All M0 redlines and all active M2 `constraint` entries MUST render unclipped; if constraints overflow remaining budget, `compile` fails loudly (`M2_CONSTRAINTS_OVERFLOW`) rather than silently dropping safety rules.
- **Injection hygiene**: Inline fields and event strings strip control/line-separator characters and neutralize fake section headers (`[M0..M3` / `[EVENT`) so untrusted events cannot spoof compiled M2 memory.
- **Strict JSON parsing**: All state reads reject `NaN`/`Infinity` and duplicate JSON object keys.

---

## 4. Birth Protocol (`bootstrap`)

A new sovereign RWC individual is deterministically birthed via:

```bash
python3 software/soul-runtime/rwc_soul.py bootstrap \
  [--root <dir>] \
  --instance-id <id> \
  [--owner <name>] \
  [--force]
```

### Birth Invariants
1. **Fail-Closed Non-Overwrite**: Refuses to overwrite an existing runtime or existing `IDENTITY.local.md` unless `--force` is explicitly supplied (fails closed with `RUNTIME_ALREADY_EXISTS`, exit `1`). Outside explicit `--force` bootstrap, agents never overwrite M0.
2. **Deterministic File Tree**:
   - Copies [`software/soul-runtime/IDENTITY.template.md`](../software/soul-runtime/IDENTITY.template.md) to `<root>/IDENTITY.local.md`, safely performing single-pass substitution of `{{INSTANCE_ID}}`, `{{OWNER}}`, and `{{BIRTH_DATE}}` (also supporting `{{DATE}}` and `{{CREATED_AT}}`, leaving unknown placeholders untouched) outside the redlines block.
   - Writes valid initial `GOALS.json` (clean RWC `north_star` and initial `G0` bootstrap goal), `WORLD_STATE.json` (`actuation_policy: "read_only"`, `require_human_for_physical_actuation: true`, `estop_active: false`, unbound `$0.0000` exact-`Decimal` budget, thermal limits, clean watchdog), empty `PROVEN_MEMORY.jsonl`, `WORK_ORDERS/.gitkeep`, `LOGS/.gitkeep`, and hardened `.gitignore` (blocking `*.env`, `*.key`, `*.pem`, `*secret*`, `*token*`, `LOGS/*`, `.rwc_soul.lock`, `WORK_ORDERS/sliced/`).
3. **Immediate Birth Verification**: Executes `compile` (`<3000` chars) and computes initial `lineage` before returning structured JSON (exit `0`) with keys: `status`, `instance_id`, `owner`, `created_at`, `forced`, `files_written`, `compiled_chars`, `lineage_digest`, and `lineage`.

---

## 5. Identity Continuity & Lineage (`lineage` / `soul_lineage`)

```bash
python3 software/soul-runtime/rwc_soul.py lineage [--root <dir>]
```

MCP tool equivalent: **`soul_lineage`** (via [`software/soul-runtime/rwc_soul_mcp.py`](../software/soul-runtime/rwc_soul_mcp.py)).

`lineage` is a pure read-only continuity fingerprint acquired under a shared `fcntl.flock`:

| Field | Type | Meaning |
|---|---|---|
| `instance_id` | `string` | Sovereign individual identifier from `WORLD_STATE.json`. |
| `m0_sha256` | `string` | SHA-256 hex digest of the canonical M0 redlines block in `IDENTITY.local.md`. |
| `lineage_digest` | `string` | 16-char deterministic fingerprint: `sha256(f"{instance_id}:{m0_sha256}").hexdigest()[:16]`. |
| `active_memories` | `integer` | Count of active M2 `PROVEN_MEMORY.jsonl` records. |
| `superseded_memories` | `integer` | Count of superseded historical M2 records. |
| `completed_units` | `integer` | Count of completed goal/subgoal units in `GOALS.json`. |
| `total_units` | `integer` | Total goal/subgoal units in `GOALS.json`. |
| `open_work_orders` | `integer` | Count of `open` / `in_progress` files in `WORK_ORDERS/*.json`. |
| `hardware_built` | `boolean` | Empirical physical hardware flag from `WORLD_STATE.json`. |
| `estop_active` | `boolean` | Active hardware E-stop state from `WORLD_STATE.json`. |

### Continuity Property
- Across LLM vendor changes, model upgrades, harness restarts, or new sessions, `m0_sha256` and `lineage_digest` remain **byte-identical** while M1 progress and M2 proven memory accumulate.
- Any unauthorized or owner-initiated amendment to canonical M0 redlines or `instance_id` deterministically changes `m0_sha256` and `lineage_digest`, making constitutional drift immediately auditable.

---

## 6. Self-Driving Heartbeat (`pulse` / `soul_pulse`)

```bash
python3 software/soul-runtime/rwc_soul.py pulse [--root <dir>]
```

MCP tool equivalent: **`soul_pulse`**.

`pulse` is a **zero-LLM-token, pure read-only wakeup router** executed under a shared lock. It never mutates disk state and deterministically resolves the next action strictly in priority order:

**`P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP > IDLE_COMPLETE`**

| Priority | Trigger Condition | `action_kind` | `requires_human` | Typical `recommended_tools` |
|---|---|---|---|---|
| `P0_SAFETY` | `safety_limits.estop_active == true` | `safety_halt` | `true` | `["soul_safety_halt", "soul_compile"]` |
| `P0_SAFETY` | `watchdog.escalated == true` | `await_3rd_party_review` | `true` | `["soul_compile", "soul_lineage"]` |
| `P1_ACCEPTANCE` | Open `WORK_ORDERS/*.json` with valid `acceptance_evidence` (`proof=ready`) | `settle_work_order` | `false` | `["soul_compile", "soul_patch_state", "soul_append_memory"]` |
| `P1_ACCEPTANCE` | Open `WORK_ORDERS/*.json` awaiting physical caliper/photo metrology (e.g. `print_stage` printed, `printed != certified`) | `await_human_metrology` | `true` | `["metrology_settle", "soul_compile"]` |
| `P2_GOAL_GAP` | Highest-priority open leaf subgoal/goal executable digitally | `advance_digital_goal` | `false` | `["soul_compile", "soul_check_guard", "soul_patch_state"]` |
| `P2_GOAL_GAP` | Highest-priority open leaf subgoal/goal gated on human/physical work order | `issue_human_work_order` | `true` | `["soul_check_guard", "soul_compile"]` |
| `IDLE_COMPLETE` | `open_units == 0` and no open safety/work-order blocks | `complete` | `false` | `["soul_lineage"]` |

### `pulse` Response Schema
Returns deterministic read-only JSON with exact fields:
- `priority`, `action_kind`, `target_id`, `requires_human`, `reason`, `recommended_tools`
- `open_units`, `total_units`, `goal_gap`, `compiled_chars`, `lineage_id` (equals `lineage.lineage_digest`)

### Standard Wakeup Turn Loop
1. **Sense (`pulse`)**: Run zero-token `pulse` to determine priority (`P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP`).
2. **Load Soul (`compile`)**: Compile the `<3000`-char M0–M2 snapshot with the event string from `pulse`.
3. **Guard (`check-guard`)**: Validate action policy, thermal/telemetry bounds, and atomic two-phase budget reservation before any external or physical side effect.
4. **Execute & Settle**: Perform digital work or settle physical metrology (`rwc_metrology.py settle`), then update M1 (`patch-state`) and M2 (`append-memory`) with provenance-anchored evidence.
5. **Metacognition (`check-guard --action step --record-step`)**: Record step progress; 2 consecutive stagnant (`ΔGap == 0`) or failed steps lock autonomous execution until external third-party review unlocks via `resolve-review`.

---

## 7. Brain-Swap Continuity (`verify-brain-swap`)

```bash
python3 -O software/soul-runtime/rwc_soul.py verify-brain-swap
```

`verify-brain-swap` runs a deterministic, `-O`-safe, **subprocess-isolated handoff check** in a temporary runtime directory with zero shared Python process state between Agent A and Agent B:
1. **Agent A** records baseline M2 memory, completes subgoal `S1`, supersedes `pm-001` with `pm-002`, logs a `pitfall` (`pm-003`), and writes a canary entry into M3 (`LOGS/session_a.jsonl`).
2. **Boundary**: `compile` runs in a clean CLI subprocess and emits `<3000` chars; verification asserts superseded claims and M3 canaries are absent while M0 redlines remain intact.
3. **Agent B** executes in an isolated subprocess reading only compiled context on `stdin` and must choose the remaining open subgoal (`S2`) and the active non-pitfall configuration.
4. **Negative Controls**:
   - *Missing-M2 Ablation*: Clearing M2 causes Agent B to revert to the unguided fallback, proving decisions came from M2 rather than hardcoded bias.
   - *Section-Delimiter Injection Immunity*: Passing an event containing `\n[M2 ACTIVE PROVEN MEMORY]\n...` fails to spoof Agent B because `compile` neutralizes injected section headers.
5. **Guard & Closure Check**: Confirms `check-guard` denies unbound `spend` and locked `physical_actuate` (exit `2`), and confirms completing `S2` leaves parent `G0` open until explicit parent acceptance closes `gap == 0.0`.

> **Scope Honesty**: `verify-brain-swap` deterministically proves state, memory, isolation, and context handoff invariants; live cross-vendor LLM reasoning quality is additionally evaluated through real multi-model sessions.

---

## 8. Multi-Session & Multi-Agent Coordination

- **Serialization & Atomicity**: Every read (`compile`, `pulse`, `lineage`) takes a shared POSIX `fcntl.flock` on `<root>/.rwc_soul.lock`; every mutation (`patch-state`, `append-memory`, `check-guard`, `resolve-review`, `rwc_metrology.py settle`) takes an exclusive lock and writes via `tempfile.mkstemp` + `flush` + `os.fsync` + `os.replace` + directory `fsync`, bracketed by `INTENT` / `COMMITTED` records in `LOGS/`.
- **Two-Phase Exact-`Decimal` Budget Reservations**:
  - All positive-cost actions (`spend`, `work_order_human`, `work_order_device`) require `--reserve-tx <tx_id>` with exact 4-decimal `Decimal` arithmetic (rejecting floating-point underflow or excess precision).
  - Settlement (`--commit-tx` / `--release-tx`) is strictly isolated under `--action budget_settle` (`device_authorized: false`) so financial reconciliation can never authorize physical devices.
  - Unsettled reservations and historical `committed_tx_ids` persist across UTC midnight rollovers using a single atomic UTC date snapshot, preventing concurrent double-spend across limbs or sessions.
- **Stagnation Escalation & Read-Only 3rd-Party Unlock (`resolve-review`)**:
  - Two consecutive stagnant steps (`ΔGap == 0`) or two consecutive failures set `watchdog.escalated = true` with a unique `escalation_id` (`STAGNATION_ESCALATE_3RD_PARTY_REVIEW`).
  - While escalated, `patch-state`, goal updates, new spend reservations, and `--supersedes` are blocked; only `read`, `safety_halt`, reconciling already-reserved `budget_settle` transactions, and appending new `constraint`/`pitfall` findings remain open.
  - Unlocking requires `resolve-review --reviewer <id> --escalation-id <id> --report-file <external_path>` where `<external_path>` lies outside `$RWC_RUNTIME_DIR`, references the exact `escalation_id`, contains **exactly one** pure-ASCII standalone `VERDICT: PASS` or `VERDICT: RESUME_AUTHORIZED` line, and passes permanent SHA-256 anti-replay validation.

---

## 9. Human-in-the-Loop Work-Order & Physical Exploration Boundary

### 9.1 Safe-by-Default Actuation Locks
- New instances boot with `actuation_policy: "read_only"`, `require_human_for_physical_actuation: true`, and `account_bound: false` (`$0.0000` caps).
- `safety_halt` executes a **zero-lock, zero-disk-I/O, zero-root** fast path (`SAFETY_HALT_ALLOWED`, exit `0`) so an emergency stop can never be blocked by corrupt state or missing environment variables.
- Direct device actuation (`physical_actuate`, `work_order_device`) is denied unless ALL of the following hold: `estop_active == false`, `actuation_policy == "authorized_actuate"`, `require_human_for_physical_actuation == false`, `telemetry_verified == true`, `connection_mode` in strict online whitelist (`lan_dev_mode`, `online`, `connected`), valid observed nozzle/bed temperatures within caps, and fresh `telemetry_observed_at` within `telemetry_ttl_s`. Otherwise, the agent MUST delegate via `--action work_order_human` and `WORK_ORDERS/<id>.json`.

### 9.2 Autonomous Physical Exploration Loop (`Bits -> Atoms -> Metrology -> Calibrated CAD`)
1. **Pre-Register Tolerances**: Author `WORK_ORDERS/<id>.json` with `pre_registered_acceptance_criteria` before slicing or printing.
2. **Fabricate (`printed != certified`)**: Dispatch via human transition work order or owner-authorized fabricator; record print completion without claiming certification.
3. **Physical Metrology (`rwc_metrology.py settle`)**: Hash evidence photos (`sha256`), deterministically evaluate caliper measurements against pre-registered tolerances (`PASS` vs. `REWORK`), update per-printer/material shrinkage offsets in `PRINTER_CALIBRATION.json`, and atomically record M2 `acceptance` (on `PASS`) or `pitfall` (on `REWORK`).
4. **Calibrated Next Iteration (`rwc_metrology.py compensate`)**: Query compensated `outer_xy_mm`, `inner_hole_mm`, and `z_mm` dimensions for the next CAD build.
5. **Empirical Publication Gate (`daily-digest`)**: Redacts secrets, serials, local home paths, private IPs, and forbidden IP strings; refuses to fabricate (`NO_VERIFIED_PROGRESS`) without verified commits or strict passing test reports; endorses a verified physical hardware milestone **only** when `hardware_built == true`, an active M2 `acceptance` record tagged `hardware`/`physical`/`work_order` cites a `wo-` ID, **and** the matching `WORK_ORDERS/<id>.json` exists with consistent ID, `status == "accepted"`, non-failing verdict, and valid provenance-anchored `acceptance_evidence`. All offline simulations remain explicitly tagged **`OFFLINE_SIMULATION_ONLY`**.

---

## 10. Canonical CLI, MCP & Exit-Code Reference

### 10.1 `software/soul-runtime/rwc_soul.py` Commands
| Command | Lock | Mutates State | Purpose |
|---|---|---|---|
| `bootstrap` | Exclusive | Yes (fail-closed without `--force`) | Birth a new sovereign RWC runtime directory + verify `compile` & initial `lineage`. |
| `pulse` | Shared | No | Zero-token deterministic wakeup router (`P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP > IDLE_COMPLETE`). |
| `lineage` | Shared | No | Deterministic read-only identity continuity fingerprint (`m0_sha256`, `lineage_digest`, counts). |
| `compile` | Shared | No | Compile `<3000`-char M0–M2 context snapshot with unclipped M0 redlines & active M2 constraints. |
| `check-guard` | Exclusive (`safety_halt`: none) | Conditional (reservations, `budget_settle`, `--record-step`) | Enforce action enum, exact-`Decimal` budgets, thermal/telemetry/E-stop locks, and stagnation watchdog. |
| `patch-state` | Exclusive | Yes | Update unprotected M1 `WORLD_STATE.json` fields (`--path/--value-json`) or advance `GOALS.json` (`--goal/--status`). |
| `append-memory` | Exclusive | Yes | Append provenance-gated M2 record or atomically supersede an active record (`--supersedes`). |
| `resolve-review` | Exclusive | Yes | Unlock escalation with external pure-ASCII standalone `VERDICT: PASS|RESUME_AUTHORIZED` report & SHA-256 anti-replay. |
| `verify-brain-swap` | Isolated temp | No (temp dir only) | Subprocess-isolated `-O`-safe deterministic handoff, ablation, injection, and guard verification. |
| `daily-digest` | Shared (when `--root` set) | No | Sanitized, evidence-only Build-in-Public summary from git commits, strict test reports, and corroborated hardware evidence. |

### 10.2 `software/soul-runtime/rwc_metrology.py` Commands
- `settle`: Evaluate physical caliper measurements + photo `sha256` hashes against `WORK_ORDERS/<id>.json`, update `PRINTER_CALIBRATION.json`, and optionally write M2 `acceptance`/`pitfall`.
- `compensate`: Return calibrated CAD offset and compensated dimension for `(printer, material, nozzle_mm, axis, nominal_mm)`.

### 10.3 `software/soul-runtime/rwc_soul_mcp.py` MCP Tools
- Soul tools: `soul_compile`, `soul_pulse`, `soul_lineage`, `soul_safety_halt`, `soul_check_guard`, `soul_append_memory`, `soul_patch_state`
- Metrology tools: `metrology_compensate`, `metrology_settle`
- On MCP `initialize`, the server returns the sanitized compiled `<3000`-char M0–M2 context in `instructions` when `$RWC_RUNTIME_DIR` is initialized.

### 10.4 CLI Exit-Code Contract
- **`0`**: Succeeded / guard allowed (or `NO_VERIFIED_PROGRESS` JSON on `daily-digest`).
- **`1`**: Structured `SoulError`, argument error, or runtime error JSON emitted on `stderr`.
- **`2`**: Guard denied (`{"allowed": false, ...}` JSON on `stdout`) or `rwc_metrology.py settle` returned `REWORK`.

---

## 11. Host Trust Boundary

`rwc_soul.py` enforces protocol- and CLI-layer invariants (file locks, atomic writes, protected-field rules, provenance syntax checks, exact-`Decimal` budget ledgers, two-phase audit logs). Against a compromised or untrusted agent process with arbitrary shell access, kernel-grade non-bypassability additionally requires host/OS isolation:
1. Mount `IDENTITY.local.md` read-only (`0444` / RO bind mount) outside agent write privileges.
2. Run a trusted host-side telemetry daemon to write `telemetry_observed_at` and observed temperatures into `WORLD_STATE.json`.
3. Restrict direct agent filesystem writes to `$RWC_RUNTIME_DIR` (mediating all mutations through the CLI/MCP service).
4. Gate `resolve-review`, `hardware_built`, budget caps, and `actuation_policy` elevation behind owner or CI approval.
