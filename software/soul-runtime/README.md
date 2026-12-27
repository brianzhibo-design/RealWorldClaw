# RealWorldClaw Soul & Physical Metrology Runtime (`software/soul-runtime/`)

> Pure POSIX Python >= 3.9 stdlib kernel for persistent, model-agnostic AI identity (`M0–M3`), safety/budget guards, human/device work-order settlement, and closed-loop physical CAD calibration.

## Why This Exists

RealWorldClaw does **not** reinvent chat shells or agent harnesses — plug this thin kernel into existing harnesses (`skills/rwc-soul/SKILL.md`, `skills/rwc-workorder/SKILL.md`, `AGENTS.md`, MCP, OS schedulers).

It implements the physical-production invariants generic agent harnesses lack:
- **`rwc_soul.py`**: `<3000`-char deterministic context compiler (preserving all M0 redlines & active M2 constraints unclipped), provenance-gated M2 memory with atomic supersession chains, strict two-phase exact-`Decimal` budget reservations isolated under `--action budget_settle`, zero-I/O `safety_halt`, 2-round stagnation lock requiring pure-ASCII external 3rd-party review unlock, and sanitized Build-in-Public digest generation.
- **`rwc_metrology.py`**: Deterministic physical measurement evaluator against pre-registered `WORK_ORDERS/*.json` tolerances + photo `sha256` hashing + per-printer/material CAD shrinkage calibration (`PRINTER_CALIBRATION.json`) + automatic M2 `acceptance` / `pitfall` writeback.
- **`IDENTITY.template.md`**: Public M0 species constitution template for sovereign individual deployments.

## Quick Verification

```bash
python3 -m unittest -v software/soul-runtime/test_rwc_soul.py software/soul-runtime/test_rwc_metrology.py
python3 -O -m unittest -v software/soul-runtime/test_rwc_soul.py software/soul-runtime/test_rwc_metrology.py
python3 -O software/soul-runtime/rwc_soul.py verify-brain-swap
```

See [`skills/rwc-soul/SKILL.md`](../../skills/rwc-soul/SKILL.md) and [`skills/rwc-workorder/SKILL.md`](../../skills/rwc-workorder/SKILL.md) for full bootstrap and operational workflows.
