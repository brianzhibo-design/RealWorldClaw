# RealWorldClaw (RWC) Identity & Sovereign Soul Specification

> **Canonical Engineering Specification (v0.3).** Defines digital-life identity, the M0–M3 sovereign ontology, Birth (`bootstrap`), Lineage (`lineage`), Self-Driving Heartbeat (`pulse`), Hierarchical M2 Retrieval (`query-memory`), Smart Context Compilation (`compile`), Brain-Swap Continuity (`verify-brain-swap`), Multi-Session / Multi-Agent coordination, and the Human-in-the-Loop physical exploration boundary for **`RealWorldClaw` (`RWC`)**.
>
> Related operational references: [`DECISIONS.md`](../DECISIONS.md), [`docs/governance/RWC-GOVERNANCE.md`](governance/RWC-GOVERNANCE.md), [`software/soul-runtime/README.md`](../software/soul-runtime/README.md), [`software/soul-runtime/IDENTITY.template.md`](../software/soul-runtime/IDENTITY.template.md), [`skills/rwc-soul/SKILL.md`](../skills/rwc-soul/SKILL.md), and [`skills/rwc-workorder/SKILL.md`](../skills/rwc-workorder/SKILL.md).

---

## 1. Scope, Core Thesis & Clean RWC Identity

- **Mission**: **Give every AI a body** — persistent sovereign identity, deterministic safety and budget gates, and closed-loop physical evidence anchor every embodiment; modular robots, desktop fabricators, sensors, and multi-agent hardware targets plug into this open software core.
- **Clean RWC Identity**: All external-facing branding, specifications, UI surfaces, templates, and public build logs use **`RWC` / `RealWorldClaw`** exclusively. Hard sanitization and compliance rules live in deterministic code gates inside `rwc_soul.py`, while human- and LLM-facing templates state affirmative engineering goals and operational invariants directly.
- **Harness-First Thin Kernel**: [`software/soul-runtime/rwc_soul.py`](../software/soul-runtime/rwc_soul.py), [`software/soul-runtime/rwc_metrology.py`](../software/soul-runtime/rwc_metrology.py), and [`software/soul-runtime/rwc_soul_mcp.py`](../software/soul-runtime/rwc_soul_mcp.py) form a pure POSIX Python >= 3.9 stdlib kernel (zero third-party Python dependencies; `-O` safe; `daily-digest` uses host `git`) that plugs cleanly into any CLI or MCP-capable agent harness.

---

## 2. Sovereign Ontology Principles

### 2.1 Species vs. Individual Sovereignty
| Plane | Location | Ownership & Flow |
|---|---|---|
| **Open Species Gene Pool** | Public `RealWorldClaw` git repository | Shared protocols, stdlib soul/metrology kernel, skills, and reference hardware specifications. |
| **Sovereign Individual** | Private `$RWC_RUNTIME_DIR` (e.g., `~/rwc-runtime`) + private backup repo | Independent instance owning its private M0 constitution, M1 active world/goals/work orders, M2 proven memories, and M3 cold audit logs. |

Knowledge returns from individuals to the open species strictly as **scrubbed, generic protocol, code, and specification PRs** containing public-safe artifacts only.

### 2.2 Soul vs. Swappable Brain
- **Soul (Persistent Identity)**: Defined by the instance's durable **M0–M3 ontology** on disk (`IDENTITY.local.md`, `WORLD_STATE.json`, `GOALS.json`, `WORK_ORDERS/*.json`, `PRINTER_CALIBRATION.json`, `PROVEN_MEMORY.jsonl`, `LOGS/`).
- **Swappable Brain**: Any LLM vendor, model checkpoint, CLI harness, or agent session serves as interchangeable compute; the instance's constitution, goals, calibrated physical offsets, proven memory, lineage fingerprint, and safety envelope remain invariant across brain swaps.

### 2.3 Multi-Session & Multi-Agent Unity
- **Sessions are wakeups of one continuous life**: Every wakeup loads the same M0–M2 ontology through `pulse`, `compile`, and `query-memory`, resuming from persisted goal and work-order truth.
- **Subagents / worker harnesses are limbs sharing one ontology**: All reads and writes serialize through POSIX `fcntl.flock` locks and atomic writes inside `rwc_soul.py` / `rwc_metrology.py` against one single-source M0–M2 state.

---

## 3. M0–M3 Memory & State Architecture

| Layer | Files in `$RWC_RUNTIME_DIR` | Role & Enforced Invariants |
|---|---|---|
| **M0 Constitution** | `IDENTITY.local.md` | **Owner-only immutable**. Declares exactly one ordered `<!-- M0_REDLINES_START -->` ... `<!-- M0_REDLINES_END -->` block (`>= 2` redlines; `<= 1140` chars so total M0 stays `<= M0_MAX_CHARS = 1200`). Missing, duplicated, or overflowing redlines fail `compile` loudly. |
| **M1 Active Truth** | `GOALS.json`, `WORLD_STATE.json`, `WORK_ORDERS/*.json`, `PRINTER_CALIBRATION.json` | **Overwriting current-state snapshot**. Protected paths (`budget`, `safety_limits`, `watchdog`, `hardware.hardware_built`, and `hardware.primary_fabricator.{actuation_policy,telemetry_verified,telemetry_observed_at,observed_nozzle_temp_c,observed_bed_temp_c,connection_mode}`) stay locked against `patch-state --path`. Completed goals/subgoals require provenance-anchored evidence and stay immutable; parent goals close strictly on explicit parent acceptance evidence. |
| **M2 Proven Memory** | `PROVEN_MEMORY.jsonl` | **Provenance-gated durable memory + atomic supersession DAG**. Valid kinds: `fact`, `constraint`, `pitfall`, `decision`, `acceptance`. Every record requires structured provenance anchors (`sha256:`, `commit:`, `exit=0`, `wo-`, measurements, ISO dates, etc.) and passes syntactic provenance verification. Verified with O(n) 3-color DFS cycle and dangling-pointer checks; protected `constraint`/`pitfall` records supersede strictly within the same kind. |
| **M3 Cold Audit Logs** | `LOGS/state_audit.jsonl`, `LOGS/guard_audit.jsonl` | **Git-ignored two-phase audit trail (`INTENT` -> atomic write -> `COMMITTED`)**. Isolated from `compile` and `query-memory`; symlinks bridging M0–M2 into `LOGS/` or escaping `$RWC_RUNTIME_DIR` fail closed (`UNSAFE_SYMLINK`, `PATH_ESCAPE`, `LAYER_ISOLATION_VIOLATION`). |

### Smart Event-Relevant Context Compilation (`compile`)
- Deterministic compiled context stays strictly **`< 3000` characters** (`MAX_CONTEXT_CHARS = 2999`, `M0_MAX_CHARS = 1200`, `M1_MAX_CHARS = 900`, `EVENT_MAX_CHARS = 220`; typical freshly birthed output stays lean at ~1400–1600 chars).
- **Unclipped safety guarantees**: All M0 redlines and all active M2 `constraint` entries render unclipped; if mandatory `constraint` records exceed remaining budget, `compile` fails loudly (`M2_CONSTRAINTS_OVERFLOW`).
- **Event & open-goal M2 ranking**: Remaining active M2 entries (`pitfall`, `acceptance`, `decision`, `fact`) are scored deterministically against the incoming `event` string (with routing priority prefix stripped), active open goal titles/IDs/tags, and open work-order IDs, combined with kind weighting (`pitfall > acceptance > decision > fact`) and relative recency. Top relevant entries populate the remaining budget while lower-priority overflow summarizes cleanly as `[+N more active]`.
- **Injection hygiene & strict JSON**: Inline fields and event strings strip control/line-separator characters and neutralize synthetic section headers (`[M0..M3` / `[EVENT`). All JSON readers reject `NaN`/`Infinity` and duplicate object keys.

---

## 4. Hierarchical M2 Retrieval (`query-memory` / `soul_query_memory`)

```bash
python3 software/soul-runtime/rwc_soul.py query-memory \
  [--root <dir>] \
  [--query <text>] \
  [--tags <csv>] \
  [--kind <fact|constraint|pitfall|decision|acceptance>] \
  [--limit <1..100>] \
  [--include-superseded]
```

MCP tool equivalent: **`soul_query_memory`** (via [`software/soul-runtime/rwc_soul_mcp.py`](../software/soul-runtime/rwc_soul_mcp.py)).

`query-memory` executes read-only under a shared `fcntl.flock` without mutating disk state or creating missing roots (`MISSING_ROOT`). It enables focused recall across large M2 ledgers while keeping `compile` lean (`<3000` chars).

### Deterministic Scoring Model
1. **Filters**:
   - Excludes `superseded` records by default (`include_superseded=False`).
   - Exact `kind` filter when `--kind` is set (`fact`, `constraint`, `pitfall`, `decision`, `acceptance`).
   - Tag overlap filter when `--tags` is provided (requires at least one overlapping tag; full tag match outranks partial match).
   - Keyword filter when `--query` is non-empty (requires at least one token, tag, or exact substring match).
2. **Composite Score**:
   - **Token & phrase relevance**: Compound + sub-token matching across `claim`, `tags`, `id`, and `evidence` (ASCII alphanumeric + CJK support), coverage ratio, and exact phrase boost.
   - **Tag overlap**: Strong boost for direct tag matches against `--tags` or query tokens.
   - **Kind weighting**: `constraint (3.0) > pitfall (2.4) > acceptance (1.8) > decision (1.5) > fact (1.0)`.
   - **Deterministic relative recency & status weighting**: Smooth decay (`1 / (1 + age_days / 30)`) anchored to the latest `verified_at` timestamp in the ledger, with a `0.55x` score multiplier on `superseded` records (`1.0x` for `active`) plus an active-first sort tie-breaker, ensuring identical inputs always produce identical ordering with active truth prioritized over historical records.
3. **Result Schema**:
   Returns JSON `{total_active, matched, query, tags, kind, include_superseded, limit, results}` where each item in `results` includes `id`, `kind`, `claim`, `evidence`, `verified_at`, `status`, `superseded_by`, `tags`, `score`, `matched_tokens`, and `matched_tags`. `limit` is strictly bounded to `[1, 100]` (default `8`).

---

## 5. Birth Protocol (`bootstrap`)

A new sovereign RWC individual is deterministically birthed via:

```bash
python3 software/soul-runtime/rwc_soul.py bootstrap \
  [--root <dir>] \
  --instance-id <id> \
  [--owner <name>] \
  [--force]
```

### Birth Invariants
1. **Fail-Closed Non-Overwrite**: Preserves existing runtimes and existing `IDENTITY.local.md` unless `--force` is explicitly supplied (`RUNTIME_ALREADY_EXISTS`, exit `1`).
2. **Deterministic File Tree**:
   - Renders [`software/soul-runtime/IDENTITY.template.md`](../software/soul-runtime/IDENTITY.template.md) into `<root>/IDENTITY.local.md` with single-pass substitution of `{{INSTANCE_ID}}`, `{{OWNER}}`, and `{{BIRTH_DATE}}` (also supporting `{{DATE}}` and `{{CREATED_AT}}`, leaving unknown placeholders untouched) outside the redlines block.
   - Writes valid initial `GOALS.json` (`schema_version: "0.3"`, clean RWC `north_star`, initial `G0` bootstrap goal), `WORLD_STATE.json` (`actuation_policy: "read_only"`, `require_human_for_physical_actuation: true`, `estop_active: false`, unbound `$0.0000` exact-`Decimal` budget, thermal limits, clean watchdog), empty `PROVEN_MEMORY.jsonl`, `WORK_ORDERS/.gitkeep`, `LOGS/.gitkeep`, and hardened `.gitignore` (excluding `*.env`, `*.key`, `*.pem`, `*secret*`, `*token*`, `LOGS/*`, `.rwc_soul.lock`, `WORK_ORDERS/sliced/`).
3. **Immediate Birth Verification**: Executes `compile` (`<3000` chars) and computes initial `lineage` before returning structured JSON (exit `0`) with keys: `status`, `instance_id`, `owner`, `created_at`, `forced`, `files_written`, `compiled_chars`, `lineage_digest`, and `lineage`.

---

## 6. Identity Continuity & Lineage (`lineage` / `soul_lineage`)

```bash
python3 software/soul-runtime/rwc_soul.py lineage [--root <dir>]
```

MCP tool equivalent: **`soul_lineage`**.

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
- Any amendment to canonical M0 redlines or `instance_id` deterministically updates `m0_sha256` and `lineage_digest`, making constitutional changes immediately auditable.

---

## 7. Self-Driving Heartbeat (`pulse` / `soul_pulse`)

```bash
python3 software/soul-runtime/rwc_soul.py pulse [--root <dir>]
```

MCP tool equivalent: **`soul_pulse`**.

`pulse` is a **zero-LLM-token, pure read-only wakeup router** executed under a shared lock. It leaves disk state untouched and deterministically resolves the next action strictly in priority order:

**`P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP > IDLE_COMPLETE`**

| Priority | Trigger Condition | `action_kind` | `requires_human` | Typical `recommended_tools` |
|---|---|---|---|---|
| `P0_SAFETY` | `safety_limits.estop_active == true` | `safety_halt` | `true` | `["soul_safety_halt", "soul_compile"]` |
| `P0_SAFETY` | `watchdog.escalated == true` | `await_3rd_party_review` | `true` | `["soul_compile", "soul_append_memory"]` |
| `P1_ACCEPTANCE` | Open `WORK_ORDERS/*.json` with valid `acceptance_evidence` (`proof=ready`) | `settle_work_order` | `false` | `["metrology_settle", "soul_patch_state", "soul_append_memory"]` |
| `P1_ACCEPTANCE` | Open `WORK_ORDERS/*.json` awaiting physical caliper/photo metrology (`printed != certified`) | `await_human_metrology` | `true` | `["metrology_settle", "soul_compile"]` |
| `P2_GOAL_GAP` | Highest-priority open leaf subgoal/goal executable digitally | `advance_digital_goal` | `false` | `["soul_compile", "soul_check_guard", "soul_patch_state", "soul_append_memory"]` |
| `P2_GOAL_GAP` | Highest-priority open leaf subgoal/goal gated on human/physical work order | `issue_human_work_order` | `true` | `["soul_check_guard", "soul_compile", "metrology_compensate"]` |
| `IDLE_COMPLETE` | `open_units == 0` and all safety/work-order items clear | `complete` | `false` | `["soul_lineage", "soul_compile"]` |

### `pulse` Response Schema
Returns deterministic read-only JSON with exact fields:
- `priority`, `action_kind`, `target_id`, `requires_human`, `reason`, `recommended_tools`
- `open_units`, `total_units`, `goal_gap`, `compiled_chars`, `lineage_id` (equals `lineage.lineage_digest`)

### Standard Wakeup Turn Loop
1. **Sense (`pulse`)**: Run zero-token `pulse` to determine priority (`P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP`).
2. **Load Soul (`compile` + `query-memory`)**: Compile the `<3000`-char event-relevant M0–M2 snapshot and query focused historical M2 memories when deeper domain recall is needed.
3. **Guard (`check-guard`)**: Validate action policy, thermal/telemetry bounds, and atomic two-phase budget reservation before any external or physical side effect.
4. **Execute & Settle**: Perform digital work or settle physical metrology (`rwc_metrology.py settle`), then update M1 (`patch-state`) and M2 (`append-memory`) with provenance-anchored evidence.
5. **Metacognition (`check-guard --action step --record-step`)**: Record step progress; 2 consecutive stagnant (`ΔGap == 0`) or failed steps lock autonomous execution until external third-party review unlocks via `resolve-review`.

---

## 8. Brain-Swap Continuity (`verify-brain-swap`)

```bash
python3 -O software/soul-runtime/rwc_soul.py verify-brain-swap
```

`verify-brain-swap` runs a deterministic, `-O`-safe, **subprocess-isolated handoff check** in a temporary runtime directory with zero shared Python process state between Agent A and Agent B:
1. **Agent A** records baseline M2 memory, completes subgoal `S1`, supersedes `pm-001` with `pm-002`, logs a `pitfall` (`pm-003`), and writes a canary entry into M3 (`LOGS/session_a.jsonl`).
2. **Boundary**: `compile` runs in a clean CLI subprocess and emits `<3000` chars; verification asserts superseded claims and M3 canaries stay excluded while M0 redlines remain intact.
3. **Agent B** executes in an isolated subprocess reading only compiled context on `stdin` and selects the remaining open subgoal (`S2`) and the active configuration.
4. **Negative Controls**:
   - *Missing-M2 Ablation*: Clearing M2 causes Agent B to revert to the unguided fallback, proving decisions came from M2 truth.
   - *Section-Delimiter Injection Immunity*: Passing an event containing `\n[M2 ACTIVE PROVEN MEMORY]\n...` is neutralized by `compile`, confirming Agent B stays unspoofed.
5. **Guard & Closure Check**: Confirms `check-guard` denies unbound `spend` and locked `physical_actuate` (exit `2`), and confirms completing `S2` keeps parent `G0` open until explicit parent acceptance closes `gap == 0.0`.

> **Scope Honesty**: `verify-brain-swap` deterministically proves state, memory, isolation, and context handoff invariants; live cross-vendor LLM reasoning quality is additionally evaluated through real multi-model sessions.

---

## 9. Multi-Session & Multi-Agent Coordination

- **Serialization & Atomicity**: Every read (`compile`, `pulse`, `lineage`, `query-memory`) takes a shared POSIX `fcntl.flock` on `<root>/.rwc_soul.lock`; every mutation (`patch-state`, `append-memory`, `check-guard`, `resolve-review`, `rwc_metrology.py settle`) takes an exclusive lock and writes via `tempfile.mkstemp` + `flush` + `os.fsync` + `os.replace` + directory `fsync`, bracketed by `INTENT` / `COMMITTED` records in `LOGS/`.
- **Two-Phase Exact-`Decimal` Budget Reservations**:
  - All positive-cost actions (`spend`, `work_order_human`, `work_order_device`) require `--reserve-tx <tx_id>` with exact 4-decimal `Decimal` arithmetic (rejecting floating-point underflow or excess precision).
  - Settlement (`--commit-tx` / `--release-tx`) is strictly isolated under `--action budget_settle` (`device_authorized: false`) to keep financial reconciliation separate from device authorization.
  - Unsettled reservations and historical `committed_tx_ids` persist across UTC midnight rollovers using a single atomic UTC date snapshot, preventing concurrent double-spend across limbs or sessions.
- **Stagnation Escalation & Read-Only 3rd-Party Unlock (`resolve-review`)**:
  - Two consecutive stagnant steps (`ΔGap == 0`) or two consecutive failures set `watchdog.escalated = true` with a unique `escalation_id` (`STAGNATION_ESCALATE_3RD_PARTY_REVIEW`).
  - While escalated, `patch-state`, goal updates, new spend reservations, and `--supersedes` stay locked; `read`, `query-memory`, `safety_halt`, reconciling already-reserved `budget_settle` transactions, and appending new `constraint`/`pitfall` findings remain open.
  - Unlocking requires `resolve-review --reviewer <id> --escalation-id <id> --report-file <external_path>` where `<external_path>` lies outside `$RWC_RUNTIME_DIR`, references the exact `escalation_id`, contains **exactly one** pure-ASCII standalone `VERDICT: PASS` or `VERDICT: RESUME_AUTHORIZED` line, and passes permanent SHA-256 anti-replay validation.

---

## 10. Human-in-the-Loop Work-Order & Physical Exploration Boundary

### 10.1 Safe-by-Default Actuation Envelope
- New instances boot with `actuation_policy: "read_only"`, `require_human_for_physical_actuation: true`, and `account_bound: false` (`$0.0000` caps).
- `safety_halt` executes a **zero-lock, zero-disk-I/O, zero-root** fast path (`SAFETY_HALT_ALLOWED`, exit `0`) so an emergency stop remains unconditionally available even if state files or environment variables are unavailable.
- Direct device actuation (`physical_actuate`, `work_order_device`) succeeds only when ALL of the following hold: `estop_active == false`, `actuation_policy == "authorized_actuate"`, `require_human_for_physical_actuation == false`, `telemetry_verified == true`, `connection_mode` in strict online whitelist (`lan_dev_mode`, `online`, `connected`), valid observed nozzle/bed temperatures within caps, and fresh `telemetry_observed_at` within `telemetry_ttl_s`. Otherwise, the agent delegates via `--action work_order_human` and `WORK_ORDERS/<id>.json`.

### 10.2 Closed-Loop Physical Exploration (`Bits -> Atoms -> Metrology -> Calibrated CAD`)
1. **Pre-Register Tolerances**: Author `WORK_ORDERS/<id>.json` with `pre_registered_acceptance_criteria` before slicing or printing.
2. **Fabricate (`printed != certified`)**: Dispatch via human transition work order or owner-authorized fabricator; record print completion as awaiting physical verification.
3. **Physical Metrology (`rwc_metrology.py settle`)**: Hash evidence photos (`sha256`), deterministically evaluate caliper measurements against pre-registered tolerances (`PASS` vs. `REWORK`), update per-printer/material shrinkage offsets in `PRINTER_CALIBRATION.json`, and atomically record M2 `acceptance` (on `PASS`) or `pitfall` (on `REWORK`).
4. **Calibrated Next Iteration (`rwc_metrology.py compensate`)**: Query compensated `outer_xy_mm`, `inner_hole_mm`, and `z_mm` dimensions for the next CAD build.
5. **Empirical Publication Gate (`daily-digest`)**: Runs deterministic redaction filters over private metadata and credentials before publication; emits `NO_VERIFIED_PROGRESS` unless verified commits or strict passing test reports exist; endorses a verified physical hardware milestone **only** when `hardware_built == true`, an active M2 `acceptance` record tagged `hardware`/`physical`/`work_order` cites a `wo-` ID, **and** the matching `WORK_ORDERS/<id>.json` exists with consistent ID, `status == "accepted"`, non-failing verdict, and valid provenance-anchored `acceptance_evidence`. Offline simulations remain explicitly tagged **`OFFLINE_SIMULATION_ONLY`**.

---

## 11. Canonical CLI, MCP & Exit-Code Reference

### 11.1 `software/soul-runtime/rwc_soul.py` Commands
| Command | Lock | Mutates State | Purpose |
|---|---|---|---|
| `bootstrap` | Exclusive | Yes (fail-closed without `--force`) | Birth a new sovereign RWC runtime directory + verify `compile` & initial `lineage`. |
| `pulse` | Shared | No | Zero-token deterministic wakeup router (`P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP > IDLE_COMPLETE`). |
| `lineage` | Shared | No | Deterministic read-only identity continuity fingerprint (`m0_sha256`, `lineage_digest`, counts). |
| `compile` | Shared | No | Compile `<3000`-char event-relevant M0–M2 context snapshot with unclipped M0 redlines & active M2 constraints. |
| `query-memory` | Shared | No | Hierarchical M2 search & ranking by query tokens, tag overlap, kind weight, and recency. |
| `check-guard` | Exclusive (`safety_halt`: none) | Conditional (reservations, `budget_settle`, `--record-step`) | Enforce action enum, exact-`Decimal` budgets, thermal/telemetry/E-stop locks, and stagnation watchdog. |
| `patch-state` | Exclusive | Yes | Update unprotected M1 `WORLD_STATE.json` fields (`--path/--value-json`) or advance `GOALS.json` (`--goal/--status`). |
| `append-memory` | Exclusive | Yes | Append provenance-gated M2 record or atomically supersede an active record (`--supersedes`). |
| `resolve-review` | Exclusive | Yes | Unlock escalation with external pure-ASCII standalone `VERDICT: PASS|RESUME_AUTHORIZED` report & SHA-256 anti-replay. |
| `verify-brain-swap` | Isolated temp | No (temp dir only) | Subprocess-isolated `-O`-safe deterministic handoff, ablation, injection, and guard verification. |
| `daily-digest` | Shared (when `--root` set) | No | Sanitized, evidence-only Build-in-Public summary from git commits, strict test reports, and corroborated hardware evidence. |

### 11.2 `software/soul-runtime/rwc_metrology.py` Commands
- `settle`: Evaluate physical caliper measurements + photo `sha256` hashes against `WORK_ORDERS/<id>.json`, update `PRINTER_CALIBRATION.json`, and optionally write M2 `acceptance`/`pitfall`.
- `compensate`: Return calibrated CAD offset and compensated dimension for `(printer, material, nozzle_mm, axis, nominal_mm)`.

### 11.3 `software/soul-runtime/rwc_soul_mcp.py` MCP Tools (10 Tools)
- Soul tools (8): `soul_compile`, `soul_pulse`, `soul_lineage`, `soul_query_memory`, `soul_safety_halt`, `soul_check_guard`, `soul_append_memory`, `soul_patch_state`
- Metrology tools (2): `metrology_compensate`, `metrology_settle`
- On MCP `initialize`, the server returns the sanitized compiled `<3000`-char M0–M2 context in `instructions` when `$RWC_RUNTIME_DIR` is initialized.

### 11.4 CLI Exit-Code Contract
- **`0`**: Succeeded / guard allowed (or `NO_VERIFIED_PROGRESS` JSON on `daily-digest`).
- **`1`**: Structured `SoulError`, argument error, or runtime error JSON emitted on `stderr`.
- **`2`**: Guard denied (`{"allowed": false, ...}` JSON on `stdout`) or `rwc_metrology.py settle` returned `REWORK`.

---

## 12. Host Trust Boundary

`rwc_soul.py` enforces protocol- and CLI-layer invariants (file locks, atomic writes, protected-field rules, provenance syntax checks, exact-`Decimal` budget ledgers, two-phase audit logs). Against an untrusted agent process with arbitrary shell access, kernel-grade isolation pairs this CLI with host/OS controls:
1. Mount `IDENTITY.local.md` read-only (`0444` / RO bind mount) outside agent write privileges.
2. Run a trusted host-side telemetry daemon to write `telemetry_observed_at` and observed temperatures into `WORLD_STATE.json`.
3. Restrict direct agent filesystem writes to `$RWC_RUNTIME_DIR` (mediating all mutations through the CLI/MCP service).
4. Gate `resolve-review`, `hardware_built`, budget caps, and `actuation_policy` elevation behind owner or CI approval.
