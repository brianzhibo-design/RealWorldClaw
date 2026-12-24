# RealWorldClaw Safe Organ Print & Evolution Loop (`software/organ-loop/`)

> **Design Stage · Offline Verification Only (`SYNTHETIC_TRIAL_NOT_REAL_HARDWARE`)**: Every printer adapter, MCP stdio round-trip, and Gen 1 -> Gen 2 evolution test in this directory has been verified **offline** via `MockPrinter`, synthetic trial bundles (`SYNTHETIC_TRIAL_NOT_REAL_HARDWARE`), loopback HTTP tests (`127.0.0.1`), and local `PrusaSlicer` CLI slicing only. **Zero physical prints and zero physical arm grasps have been run yet.** Real printer backends (`moonraker`, `octoprint`, `bambu-lan`) remain locked by default (`--mode dry-run`) and require explicit `--mode printer-armed` plus explicit human `bed_cleared_confirmed: true`.

This package provides a **pure Python standard-library** closed-loop software layer connecting calibrated object measurements, safety-gated 3D printer dispatch (`rwc-print` CLI & MCP server), and deterministic failure-to-Gen2 parameter evolution:

```text
A4 Calibration Mat Photo / JSON  ──►  aruco_measure.py  (rwc.object_constraints.v1)
                                            │
                                            ▼
Organ Spec (Gen N)  ──────────────►  printer_bridge.py  (rwc-print CLI / stdio MCP)
                                     ├── PrusaSlicer CLI -> temp dir -> mass/time/0-support check
                                     ├── UNBYPASSABLE 8-CHECK SAFETY GATE (bed_cleared + armed + limits)
                                     └── MockPrinter | Moonraker | OctoPrint | Bambu LAN (dry-run builder)
                                            │
                                            ▼
Servo Telemetry Trial Log  ───────►  evolution_loop.py  (rwc.organ_trial.v1 -> Gen N+1 rwc.organ_spec.v1)
(from rwc-pilot or bench template)   └── Deterministic diagnosis for 6 failure modes + FDM XY/Z SF >= 2.0
```

---

## 1. Module Overview

| File | Role | External Deps |
|---|---|---|
| [`schemas.py`](schemas.py) | Strict validators for `rwc.object_constraints.v1`, `rwc.organ_spec.v1`, `rwc.organ_trial.v1` (compatible with `rwc-pilot` trial telemetry), and `rwc.print_job.v1`; binary/ASCII STL watertightness inspector; first-principles FDM XY/Z cantilever stress check (`SF >= 2.0`); unbypassable printer safety gate & secret redactor. | None (stdlib only) |
| [`aruco_measure.py`](aruco_measure.py) | A4 (`210 x 297 mm`, `50.0 mm` fiducial squares, `100.0 mm` ruler verification bar) constraint validator, empty unmeasured template generator (`--template`), synthetic `Ø66.0 mm` aluminum can demo (`--synthetic-demo`), and real-photo ArUco scale helper (`cv2` strictly lazy-imported inside function scope). | None (optional `cv2` only for `--photo`) |
| [`printer_bridge.py`](printer_bridge.py) | `rwc-print` CLI & stdio JSON-RPC 2.0 MCP server (`--mcp`) with `PrusaSlicerRunner` (auto-cleaned temp `.gcode`) and 4 backends: `MockPrinterBackend`, `MoonrakerBackend`, `OctoPrintBackend`, and `BambuLanBackend`. | None (stdlib only; live Bambu TLS/MQTT needs optional `paho-mqtt`) |
| [`evolution_loop.py`](evolution_loop.py) | Deterministic physics-grounded Gen N -> Gen N+1 diagnosis & bounded mutation engine covering all 6 physical failure modes (`slip`, `too_wide`, `too_narrow`, `flex_deflection`, `layer_snap`, `collision`) plus `pass` convergence. | None (stdlib only) |
| [`trial_log_template.json`](trial_log_template.json) | Honest empty `rwc.organ_trial.v1` template (`status: "unmeasured_template"`, all telemetry fields `null`). | — |
| [`test_organ_loop.py`](test_organ_loop.py) | Pure-stdlib `unittest` suite + deterministic `--json` verifier (includes optional live `PrusaSlicer` smoke against [`04-504_sts3215_slot_gauge.stl`](../../hardware/humanoid-a/bench-stage0/stl/04-504_sts3215_slot_gauge.stl)). | None (stdlib only) |

---

## 2. Unbypassable Printer Safety Gate

Every backend (`MockPrinterBackend`, `MoonrakerBackend`, `OctoPrintBackend`, `BambuLanBackend`), `PrinterBridge.start_print_job()`, and MCP `start_print_job` enforces ALL checks via `evaluate_print_safety_gate()` before any upload or print command:

1. **Explicit armed mode**: `--mode printer-armed` (default is always `--mode dry-run`).
2. **Explicit bed-clear confirmation**: strict boolean `bed_cleared_confirmed is True` (never defaulted to `True`; string `"true"` or int `1` is rejected).
3. **Filament & time budgets**: `0 < filament_mass_g <= 35.0 g` and `0 < print_time_min <= 60.0 min`.
4. **Build volume fit**: STL bounding box `<= 220 x 220 x 200 mm`.
5. **Thermal ceilings**: `PLA <= 230 °C` nozzle / `70 °C` bed; `PETG <= 260 °C` nozzle / `90 °C` bed.
6. **Mesh & zero-support checks**: STL must be closed & watertight (`is_watertight is True`), with `support_blocks == 0` and `support_mass_g == 0.0 g`.
7. **Secret hygiene**: API keys and LAN access codes (`RWC_OCTOPRINT_API_KEY`, `RWC_MOONRAKER_API_KEY`, `RWC_BAMBU_ACCESS_CODE`) are read strictly from environment variables and scrubbed from all status payloads, MCP responses, and error strings.

> **Bambu LAN Note**: `BambuLanBackend` is a pure-stdlib local LAN FTPS/MQTT dry-run request payload builder (`executed_live: false`). Live TLS/MQTT dispatch requires optional `paho-mqtt` and independent physical printer verification.

---

## 3. Offline Verification & CLI Examples

```bash
# 1. Full pure-stdlib test suite (plus live PrusaSlicer smoke on 04-504 when PrusaSlicer is installed)
python3 -B software/organ-loop/test_organ_loop.py
python3 -B software/organ-loop/test_organ_loop.py --json

# 2. Deterministic offline Gen 1 (smooth slip) -> Gen 2 (ridged) evolution + MockPrinter safety demo
python3 -B software/organ-loop/evolution_loop.py --synthetic-evolution-demo --json

# 3. Emit an honest unmeasured A4 object-constraint template or synthetic Ø66 mm can demo
python3 -B software/organ-loop/aruco_measure.py --template --json
python3 -B software/organ-loop/aruco_measure.py --synthetic-demo --json

# 4. Run rwc-print in safe dry-run mode (slices STL in auto-cleaned temp dir, zero printer writes)
python3 -B software/organ-loop/printer_bridge.py --status
python3 -B software/organ-loop/printer_bridge.py --plan hardware/humanoid-a/bench-stage0/stl/04-504_sts3215_slot_gauge.stl --material PETG

# 5. Start rwc-print as a read-only/dry-run stdio JSON-RPC 2.0 MCP server
python3 -B software/organ-loop/printer_bridge.py --mcp --mode dry-run

# 6. Diagnose a recorded trial against a Gen N spec and emit a validated Gen N+1 spec
python3 -B software/organ-loop/evolution_loop.py --diagnose trial.json --spec gen1.json --out gen2.json --json
```
