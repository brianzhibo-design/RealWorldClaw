# RealWorldClaw (RWC) Soul & Physical Metrology Runtime (`software/soul-runtime/`)

> Pure POSIX Python >= 3.9 stdlib kernel for persistent, model-agnostic RWC sovereign identity (`M0–M3`), deterministic birth/lineage/heartbeat (`bootstrap`, `lineage`, `pulse`), hierarchical M2 retrieval (`query-memory`), safety/budget guards, human/device work-order settlement, and closed-loop physical CAD calibration.

## What This Kernel Provides

This thin sovereign kernel plugs cleanly into any CLI or MCP-capable agent harness (`rwc_soul_mcp.py`, `skills/rwc-soul/SKILL.md`, `skills/rwc-workorder/SKILL.md`, `AGENTS.md`, OS schedulers) to deliver persistent digital-life and physical-production guarantees:
- **`rwc_soul.py`**: Deterministic instance birth (`bootstrap`), read-only identity continuity fingerprinting (`lineage`), zero-token priority wakeup routing (`pulse`: `P0_SAFETY > P1_ACCEPTANCE > P2_GOAL_GAP`), event- and goal-aware `<3000`-char context compilation (`compile`, keeping all M0 redlines and active M2 constraints unclipped), read-only hierarchical M2 memory search (`query-memory`), provenance-gated M2 memory writes with atomic supersession chains (`append-memory`), strict two-phase exact-`Decimal` budget reservations isolated under `--action budget_settle`, zero-I/O `safety_halt`, 2-round stagnation lock requiring pure-ASCII external 3rd-party review unlock (`resolve-review`), subprocess-isolated handoff verification (`verify-brain-swap`), and sanitized Build-in-Public digest generation (`daily-digest`).
- **`rwc_soul_mcp.py`**: Pure-stdlib JSON-RPC 2.0 stdio MCP server exposing 10 RWC soul and metrology tools (`soul_compile`, `soul_pulse`, `soul_lineage`, `soul_query_memory`, `soul_safety_halt`, `soul_check_guard`, `soul_append_memory`, `soul_patch_state`, `metrology_compensate`, `metrology_settle`) to any MCP-capable harness.
- **`rwc_metrology.py`**: Deterministic physical measurement evaluator against pre-registered `WORK_ORDERS/*.json` tolerances (`printed != certified`) + photo `sha256` hashing + per-printer/material CAD shrinkage calibration (`PRINTER_CALIBRATION.json`) + automatic M2 `acceptance` / `pitfall` writeback.
- **`IDENTITY.template.md`**: Public M0 v0.3 sovereign identity constitution template for independent RWC individual deployments.

## Quick Verification

```bash
python3 -m unittest -v software/soul-runtime/test_rwc_soul.py software/soul-runtime/test_rwc_metrology.py software/soul-runtime/test_rwc_soul_mcp.py
python3 -O -m unittest -v software/soul-runtime/test_rwc_soul.py software/soul-runtime/test_rwc_metrology.py software/soul-runtime/test_rwc_soul_mcp.py
python3 -O software/soul-runtime/rwc_soul.py verify-brain-swap
```

See [`docs/RWC_IDENTITY_AND_SOUL_SPEC.md`](../../docs/RWC_IDENTITY_AND_SOUL_SPEC.md) for the canonical identity and soul specification, and [`skills/rwc-soul/SKILL.md`](../../skills/rwc-soul/SKILL.md) / [`skills/rwc-workorder/SKILL.md`](../../skills/rwc-workorder/SKILL.md) for operational workflows.
