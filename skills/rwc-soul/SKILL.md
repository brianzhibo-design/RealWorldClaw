---
name: rwc-soul
description: Bootstrap and operate a sovereign RWC persistent agent soul across existing harnesses (.agents/skills, Codex, Claude Code, Antigravity, DeepSeek Harness). Covers M0-M3 memory, overwriting truth, structured provenance-gated supersession, <3000-char context compilation, exact-decimal reservation budgets, safety guards, and 2-round stagnation escalation to read-only 3rd-party review.
---

# RWC Soul Protocol (`rwc-soul`)

Use this skill to bootstrap or operate a sovereign RealWorldClaw instance on POSIX hosts (Python >= 3.9 stdlib; `daily-digest` requires host `git` CLI). It plugs into your existing harness and delegates persistent invariants to `software/soul-runtime/rwc_soul.py`.

## 1. Runtime Layout & Host Trust Boundary

Store all private state in one directory (`$RWC_RUNTIME_DIR` or explicit `--root ~/rwc-runtime`) backed up to a **private** repo with `.gitignore` blocking `*.env`, `*.key`, `*.pem`, `*secret*`, `*token*`, `*.mcap`, `*.mp4`, `LOGS/*` (`!LOGS/.gitkeep`), `.rwc_soul.lock`, `tmp/`, `.DS_Store`.

| Layer | File(s) | Mutability & Invariants |
|---|---|---|
| **M0 Constitution** | `IDENTITY.local.md` | **Owner-only**. Must contain exactly one `<!-- M0_REDLINES_START -->` ... `<!-- M0_REDLINES_END -->` block (>=2 redlines). Missing, duplicated, or overflowing redlines fail `compile` loudly. |
| **M1 Active Truth** | `GOALS.json`, `WORLD_STATE.json`, `WORK_ORDERS/*.json` | **Overwriting snapshot truth**. Completed leaf goals/subgoals require structured provenance evidence and become immutable. `WORK_ORDERS/*.json` is the single source of truth for active work orders. |
| **M2 Proven Memory** | `PROVEN_MEMORY.jsonl` | **Structured provenance-citation gate + atomic supersession**. Every record carries `id`, `kind`, `claim`, provenance-anchored `evidence` (blocks placeholders/speculation; note: syntactic provenance gate, not semantic truth proof), full ISO-8601 `verified_at`, `status` (`active`\|`superseded`), `superseded_by`. A `fact` cannot supersede `constraint`/`pitfall`. Scales cleanly for v0.1 small/medium ledgers (rewrites JSONL on append). |
| **M3 Cold Logs** | `LOGS/*.jsonl` | **Git-ignored two-phase audit logs (`INTENT` / `COMMITTED`)**. Never read by `compile`; symlinks bridging M0/M1/M2 to `LOGS/` are rejected. |

> **Trust Boundary**: `rwc_soul.py` uses POSIX `fcntl.flock`, atomic writes, and protected-field guards at the CLI layer. Kernel-grade non-bypassability requires host isolation: read-only M0 mount, trusted telemetry writer updating `telemetry_observed_at`, restricted direct writes to `$RWC_RUNTIME_DIR`, and owner/CI-gated `resolve-review`.

## 2. Minimal Bootstrap (Zero-Ambiguity Initial State)

1. Copy `software/soul-runtime/IDENTITY.template.md` to `<runtime_dir>/IDENTITY.local.md`.
2. Create `<runtime_dir>/GOALS.json`:
   ```json
   {
     "schema_version": "0.1",
     "updated_at": "2026-12-27T00:00:00Z",
     "north_star": "RWC: persistent sovereign AI soul with modular, self-replicating physical embodiment",
     "goals": [
       {
         "id": "G0", "title": "Verify sovereign instance bootstrap", "priority": 0,
         "status": "in_progress", "progress": 0.0,
         "acceptance_criteria": ["Instance compile and isolated handoff check pass"],
         "acceptance_evidence": null,
         "subgoals": [
           {"id": "G0.1", "title": "Compile instance context with all M0 redlines intact", "status": "pending", "acceptance_criteria": "compile exits 0 with <3000 chars and all redlines intact", "acceptance_evidence": null}
         ]
       }
     ]
   }
   ```
3. Create `<runtime_dir>/WORLD_STATE.json` (monetary values stored as exact decimal strings):
   ```json
   {
     "schema_version": "0.1",
     "instance_id": "rwc-instance-1",
     "updated_at": "2026-12-27T00:00:00Z",
     "hardware": {
       "primary_fabricator": {
         "model": "none", "connection_mode": "offline", "actuation_policy": "read_only",
         "telemetry_verified": false, "telemetry_observed_at": null,
         "observed_nozzle_temp_c": null, "observed_bed_temp_c": null
       },
       "hardware_built": false
     },
     "budget": {
       "account_bound": false, "currency": "USD",
       "single_tx_limit": "0.0000", "daily_limit": "0.0000", "daily_spent": "0.0000",
       "last_spend_date": "2026-12-27", "reserved_txs": {}, "committed_tx_ids": []
     },
     "safety_limits": {
       "max_nozzle_temp_c": 260.0, "max_bed_temp_c": 100.0, "telemetry_ttl_s": 300,
       "require_human_for_physical_actuation": true, "estop_active": false
     },
     "watchdog": {
       "consecutive_failures": 0, "stagnant_steps": 0,
       "last_open_units": null, "last_total_units": null, "best_open_units": null,
       "escalated": false, "escalation_id": null, "escalation_reason": null,
       "used_review_hashes": []
     }
   }
   ```
4. Create empty `<runtime_dir>/PROVEN_MEMORY.jsonl`, `WORK_ORDERS/.gitkeep`, and `LOGS/.gitkeep`.
5. Run the deterministic subprocess handoff self-check (`verify-brain-swap` verifies state & context handoff across clean Python subprocesses; it does not prove cross-model generalization without live multi-model testing):
   ```bash
   export RWC_RUNTIME_DIR=~/rwc-runtime
   python3 software/soul-runtime/rwc_soul.py verify-brain-swap
   python3 software/soul-runtime/rwc_soul.py compile
   ```

## 3. Standard Turn Loop & CLI Exit Contract

CLI exit codes are strictly partitioned: **`0`** = succeeded/allowed (or `NO_VERIFIED_PROGRESS` JSON on `daily-digest`), **`1`** = structured `SoulError` / CLI argument error JSON on stderr, **`2`** = guard denied (`{"allowed": false, ...}` JSON on stdout).
Priority order: **`P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP`**. `compile` surfaces each open work order's `executor_type`, target goal, and `proof=ready|pending`; settle any `proof=ready` work order (`P1_ACCEPTANCE`) before starting new `P2_GOAL_GAP` work.

1. **Compile minimal context (`<3000` chars; all M0 redlines & active M2 constraints unclipped)**:
   ```bash
   python3 software/soul-runtime/rwc_soul.py compile --event "P2_GOAL_GAP: evaluate next subgoal"
   ```
2. **Pre-flight & Atomic Budget Reservation** (strict `--action` enum: `read`, `safety_halt`, `step`, `spend`, `budget_settle`, `work_order_human`, `work_order_device`, `physical_actuate`):
   - `safety_halt` executes a zero-lock, zero-I/O, zero-root fast path (works even without `--root` or `RWC_RUNTIME_DIR`), bypassing state reads, thermal/E-stop/escalation locks, and disk logging so an emergency stop can never be blocked (`SAFETY_HALT_ALLOWED`, exit `0`).
   - **Mandatory two-phase reservation-based spending** (all positive-cost actions strictly require `--reserve-tx`; settlement is isolated under `--action budget_settle` so financial reconciliation can never authorize physical devices; unsettled reservations and committed `tx_id` history persist across UTC day boundaries using a single atomic UTC date snapshot):
     ```bash
     # Step A: Reserve funds atomically BEFORE any external spend
     python3 software/soul-runtime/rwc_soul.py check-guard --action spend --cost 4.50 --reserve-tx tx-20261227-001
     # Step B1: After external payment succeeds, commit the reservation via budget_settle
     python3 software/soul-runtime/rwc_soul.py check-guard --action budget_settle --commit-tx tx-20261227-001
     # Step B2: If external payment is cancelled/failed, release the reservation via budget_settle
     python3 software/soul-runtime/rwc_soul.py check-guard --action budget_settle --release-tx tx-20261227-001
     ```
3. **Update M1 & M2 with provenance-anchored evidence** (completing all subgoals leaves the parent goal open until explicitly accepted with parent-level evidence — never auto-fabricated):
   ```bash
   python3 software/soul-runtime/rwc_soul.py patch-state --goal G0 --subgoal G0.1 --status completed --evidence "cmd:compile exit=0 chars=1414 date=2026-12-27"
   python3 software/soul-runtime/rwc_soul.py patch-state --goal G0 --status completed --evidence "cmd:verify-brain-swap exit=0 PASS date=2026-12-27"
   python3 software/soul-runtime/rwc_soul.py append-memory --id pm-0010 --kind fact --claim "Local telemetry endpoint responds on port 9090" --evidence "cmd:curl HTTP 200 in 14ms on 2026-12-27"
   python3 software/soul-runtime/rwc_soul.py append-memory --id pm-0011 --kind fact --claim "Local telemetry endpoint migrated to port 9091" --evidence "file:telemetry.service HTTP 200 on 9091 date=2026-12-27" --supersedes pm-0010
   ```
4. **Record step progress (`Metacognition Watchdog`)**:
   ```bash
   python3 software/soul-runtime/rwc_soul.py check-guard --action step --record-step
   ```
   - Add `--failed` ONLY with `--record-step`. A step that reduces open goal units resets `stagnant_steps = 0` even if `--failed` is set (failures are tracked independently).
   - **2 consecutive stagnant rounds (`ΔGap == 0`)** or **2 consecutive failures** trigger `STAGNATION_ESCALATE_3RD_PARTY_REVIEW` (exit `2`) with a unique `escalation_id`.

## 4. Stagnation & External Read-Only 3rd-Party Review Unlock

While `escalated == true`: `patch-state`, `update_goal_status`, new spend reservations, and `--supersedes` are blocked; only `read`, `safety_halt`, reconciling already-reserved `--action budget_settle --commit-tx/--release-tx`, and appending **new** `pitfall`/`constraint` findings are permitted.

1. Run an independent external auditor strictly read-only (e.g., `codex exec -s read-only` or Claude read-only audit) and write the report **outside** `$RWC_RUNTIME_DIR`. The report must contain the exact `escalation_id` and **exactly one** standalone `VERDICT: PASS` or `VERDICT: RESUME_AUTHORIZED` line (no qualifiers, suffixes, or conflicting verdicts).
2. Unlock via the dedicated `resolve-review` command:
   ```bash
   python3 software/soul-runtime/rwc_soul.py resolve-review \
     --reviewer codex-readonly \
     --escalation-id esc-20261227T040000Z-a1b2c3d4 \
     --report-file /tmp/readonly-review.md
   ```
   - Reviewer format: `^(?:claude|codex|gpt|human|owner|founder)(?:-[a-z0-9]+)*$` (no `self` segment). All used report SHA-256 hashes are retained without truncation to block replay.

## 5. Honest Build-in-Public & Gene Pool PRs

```bash
python3 software/soul-runtime/rwc_soul.py daily-digest --repo . --root "$RWC_RUNTIME_DIR" --test-report unittest.out --format markdown
```
- Refuses to fabricate when zero verified commits and zero valid passing test reports exist (`{"status": "NO_VERIFIED_PROGRESS"}`, exit `0`).
- Claims a physical hardware milestone only when `hardware_built == true`, an active M2 `acceptance` record tagged `hardware`/`physical`/`work_order` cites a `wo-` work order, **and** the matching `WORK_ORDERS/<id>.json` file exists with matching filename/internal ID, `status == "accepted"` (no conflicting failing verdict), and valid provenance-anchored `acceptance_evidence`. Without explicit `--root`, `daily-digest` never silently falls back to `RWC_RUNTIME_DIR` and explicitly reports hardware status as unknown.
- Upstream generic improvements to `RealWorldClaw` via PRs after confirming zero secrets and zero local machine home paths.
