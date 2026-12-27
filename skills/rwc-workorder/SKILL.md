---
name: rwc-workorder
description: Issue, guard, reserve budget for, and settle physical-device or human-in-the-loop transition work orders (WORK_ORDERS/*.json) for RealWorldClaw instances with explicit human/device guards and provenance-anchored physical verification evidence.
---

# RWC Physical & Human Work-Order Protocol (`rwc-workorder`)

Use this skill whenever a goal requires physical-world execution (printer mode changes, 3D printing, wiring, mechanical assembly, caliper inspection, or authorized parts procurement). For the canonical sovereign identity, `pulse`, and M0–M3 runtime specification, see [`docs/RWC_IDENTITY_AND_SOUL_SPEC.md`](../../docs/RWC_IDENTITY_AND_SOUL_SPEC.md).

## 1. Authoritative Source & Human vs. Device Routing

- **`WORK_ORDERS/*.json` is the single source of truth** for active work orders. Both `compile` and `pulse` scan `WORK_ORDERS/*.json` directly, prioritize `proof=ready` (`P1_ACCEPTANCE`, requiring valid provenance-anchored `acceptance_evidence` rather than placeholder strings) ahead of `proof=pending`, and enforce `printed != certified` until physical metrology settles the verdict. `compile` appends `(+N more)` if truncated.
- **Routing rule**:
  - When `actuation_policy != "authorized_actuate"` OR `require_human_for_physical_actuation == true` OR `telemetry_verified != true` OR `connection_mode` is not in the strict online whitelist (`lan_dev_mode`, `online`, `connected`), **never use `physical_actuate` or `work_order_device`**. Issue a `"human"` work order (`--action work_order_human`).
  - Device actuation also requires fresh host telemetry (`telemetry_observed_at` within `telemetry_ttl_s`, plus valid observed nozzle and bed temperatures). Only the owner or trusted host telemetry collector may write those protected fields.
  - If `estop_active == true`, call `check-guard --action safety_halt` immediately and stop; do not dispatch human or device work orders until the owner clears E-stop.

## 2. Pre-Dispatch Guard Check & Atomic Budget Reservation

Always run `check-guard` BEFORE creating or dispatching any work order:

```bash
# Free human transition work order ($0)
python3 software/soul-runtime/rwc_soul.py check-guard --action work_order_human --cost 0

# Device work order (requires owner-enabled authorized_actuate + online whitelist + fresh telemetry)
python3 software/soul-runtime/rwc_soul.py check-guard \
  --action work_order_device \
  --cost 0 \
  --nozzle-temp 220 \
  --bed-temp 60
```

- **Paid work orders MUST use atomic two-phase reservation** (all `--cost > 0` requests strictly require `--reserve-tx` so concurrent dispatches cannot exceed `daily_limit`):
  ```bash
  # 1. Reserve funds atomically BEFORE placing the external order
  python3 software/soul-runtime/rwc_soul.py check-guard \
    --action work_order_human \
    --cost 12.50 \
    --reserve-tx wo-20261227-001-mat

  # 2a. After external order succeeds, commit the reservation via isolated budget_settle
  python3 software/soul-runtime/rwc_soul.py check-guard --action budget_settle --commit-tx wo-20261227-001-mat

  # 2b. If external order fails or is cancelled, release the reservation via isolated budget_settle
  python3 software/soul-runtime/rwc_soul.py check-guard --action budget_settle --release-tx wo-20261227-001-mat
  ```
- Never embed printer serial numbers, LAN access codes, internal IPs, or payment credentials inside `WORK_ORDERS/*.json`.

## 3. Work Order File Format (`WORK_ORDERS/<id>.json`)

Specify both `goal_id` (parent goal) and `subgoal_id` (specific leaf unit in `GOALS.json`, or `null` if the goal has no subgoals):

```json
{
  "schema_version": "0.1",
  "id": "wo-20261227-001",
  "goal_id": "G1",
  "subgoal_id": "G1.1",
  "executor_type": "human",
  "title": "Enable LAN + Developer Mode on primary fabricator",
  "instructions": [
    "Switch primary fabricator to LAN-only + Developer Mode on the device screen.",
    "Store local connection credentials in a 0600 env file outside any git repository."
  ],
  "safety_checks": [
    "Confirm nozzle and bed are cool and idle before changing network settings.",
    "Confirm credentials file is NOT inside $RWC_RUNTIME_DIR."
  ],
  "estimated_cost_usd": "0.0000",
  "acceptance_criteria": [
    "Read-only status query returns live nozzle/bed temperatures and idle state.",
    "Credentials file mode verified as 0600 and outside git."
  ],
  "status": "open",
  "created_at": "2026-12-27T00:00:00Z",
  "closed_at": null,
  "acceptance_evidence": null,
  "rejection_reason": null
}
```

Allowed `status` values: `"open"`, `"in_progress"`, `"accepted"`, `"rejected"`, `"cancelled"`.

## 4. Objective Physical Acceptance & Settlement (`P1_ACCEPTANCE`)

`P1_ACCEPTANCE` preempts all new `P2_GOAL_GAP` planning. Never accept a work order on verbal confirmation or placeholder strings alone.

### Required Provenance-Anchored Evidence Examples
- **Configuration / Telemetry**: Timestamped read-only status output + `0600` permission check (redacted of secrets/IPs), e.g. `wo-20261227-001: nozzle 24C bed 23C idle; env chmod 0600 date=2026-12-27`.
- **3D-Printed Part / Jig**: Caliper measurements vs. CAD tolerance + photo/checksum, e.g. `wo-20261227-002: bore 20.04mm vs 20.00mm CAD; sha256:9f86d081`.
- **Workbench Setup**: Measured footprint dimensions + inspection log, e.g. `wo-20261227-003: 1.05m x 1.00m bench verified file:bench_check.log`.

### Automated Metrology Settlement & CAD Calibration (`rwc_metrology.py`)
For 3D-printed parts with `pre_registered_acceptance_criteria`, run `software/soul-runtime/rwc_metrology.py` to hash physical evidence photos (`sha256`), deterministically evaluate tolerances (`PASS` vs `REWORK`), record calibrated per-printer/material CAD offsets (`PRINTER_CALIBRATION.json`), and log M2 `acceptance` or `pitfall` entries atomically:

```bash
python3 software/soul-runtime/rwc_metrology.py settle \
  --work-order WO-20261227-001.json \
  --measurements-json '{"overall_x_width_mm":22.34,"overall_y_length_mm":32.16,"dovetail_stub_z_height_mm":5.78,"center_pilot_hole_diameter_mm":6.02,"visual_defects":true}' \
  --photo ./top.jpg --photo ./dovetail.jpg \
  --actual-time-min 14.0 --actual-mass-g 1.92 --human-minutes 3.5 \
  --record-memory-id pm-acc-001

# Query calibrated CAD compensation for the next physical part
python3 software/soul-runtime/rwc_metrology.py compensate \
  --printer "Bambu Lab P2S" --material PLA --nozzle-mm 0.4 \
  --axis inner_hole_mm --nominal-mm 6.20
```

### Settlement Steps on PASS
1. Update `WORK_ORDERS/wo-20261227-001.json`: set `"status": "accepted"`, `"closed_at"` (UTC ISO), and `"acceptance_evidence"`.
2. Advance the linked leaf goal/subgoal with that exact provenance-anchored proof:
   ```bash
   python3 software/soul-runtime/rwc_soul.py patch-state \
     --goal G1 --subgoal G1.1 --status completed \
     --evidence "wo-20261227-001: P2S read-only telemetry nozzle 24C bed 23C; chmod 0600 date=2026-12-27"
   ```
3. Append a permanent M2 `acceptance` record tagged `hardware,work_order` (required before `daily-digest` may report a verified physical hardware milestone):
   ```bash
   python3 software/soul-runtime/rwc_soul.py append-memory \
     --id pm-0020 --kind acceptance --tags hardware,work_order \
     --claim "Primary fabricator LAN+Dev read-only telemetry verified" \
     --evidence "wo-20261227-001 accepted: nozzle 24C bed 23C idle reading on 2026-12-27"
   ```

### Settlement Steps on FAIL / Rejection
1. Update `WORK_ORDERS/<id>.json`: set `"status": "rejected"`, `"closed_at"`, and `"rejection_reason"`.
2. Record the failure pitfall in M2 (`append-memory --kind pitfall ...`) so swapped brains never repeat it.
3. Record the failed step:
   ```bash
   python3 software/soul-runtime/rwc_soul.py check-guard --action step --record-step --failed
   ```
   Two consecutive failures lock autonomous execution (`STAGNATION_ESCALATE_3RD_PARTY_REVIEW`) until external read-only review resolves it via `resolve-review`.
