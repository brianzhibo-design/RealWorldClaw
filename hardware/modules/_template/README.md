# RealWorldClaw v2 Module Template (`hardware/modules/_template/`)

> **Design Stage Notice:** The RealWorldClaw 8-contact magnetic interface specification ([`docs/specs/rwc-module-standard-v2-draft.zh.md`](../../../docs/specs/rwc-module-standard-v2-draft.zh.md), `2.0-draft.3`) is a **draft**. No port board, pad board, or module has been fabricated, assembled, or bench-tested yet; all numbers below are design values. Pad/port geometry awaits physical measurement of the spring-pin tip shape. Licensed under **CERN-OHL-W-2.0** (see [`LICENSING.md`](../../../LICENSING.md)).

This template provides the starting manifest (`module.json`) and zero-dependency validator (`verify_module.py`) for designing and submitting a new plug-in module on the **v2 8-contact magnetic interface** (`layout_ver = 0x20`).

*(For heavy, load-bearing RWC-H1A joint modules such as neck, shoulder, waist, or wrist tools on the 15-pin H-class interface `layout_ver = 0x21`, see [`software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md`](../../../software/humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md) and [`software/humanoid-a/manifests/build_manifests.py`](../../../software/humanoid-a/manifests/build_manifests.py).)*

---

## 1. Quick Start: Creating a New Module

1. Copy this directory to `hardware/modules/<your-module-slug>/` (lowercase kebab-case slug, e.g. `env-sht4x`).
2. Edit `module.json`:
   - Set `"template_only": false`.
   - Choose a unique `model` (`<= 16` ASCII chars) and `product_id`. Use `vendor_id` in `0xFFF0–0xFFFE` (`65520–65534`) for DIY/experimental modules (`0x0000` is invalid; commercial vendor IDs are assigned by the module registry per v2 §4.2).
   - Set `design_status` honestly (`maturity_level` `0–2` until physically fabricated and bench-tested).
3. Add your module's design files alongside `module.json`:
   - `README.md` (purpose, wiring, BOM estimate, known limitations, honest `[spec]`/`[calc]`/`[untested]` tags)
   - `cad/` + `stl/` (parametric generator + watertight zero-support FDM STLs)
   - `pcb/` or `electronics/` (KiCad 10 B-side schematic/pad-board design passing `0e/0w` ERC)
4. Validate locally before opening a PR:
   ```sh
   python3 -B hardware/modules/_template/verify_module.py hardware/modules/<your-module-slug>
   python3 -B scripts/verify_agent_layer.py
   ```
   *(The agent-layer validator checks cross-module `(vendor_id, product_id)` and `model` uniqueness across every `hardware/modules/*/module.json`, and `scripts/agent_pr_gate.py` automatically runs both `_template/verify_module.py` and any module-local `verify_*.py` script.)*
   To self-check this template directory itself:
   ```sh
   python3 -B hardware/modules/_template/verify_module.py --template
   ```

### 1.1 Allocated `product_id` Registry (`vendor_id = 0xFFF0` DIY / Reference Range)

Check this table before picking a new `product_id` to avoid EEPROM identity collisions (enforced automatically by `scripts/verify_agent_layer.py`):

| `vendor_id` | `product_id` | Module Slug / Scope | `model` | Status |
|---|---|---|---|---|
| `0xFFF0` (`65520`) | `0x0001` (`1`) | `_template` | `RWC-MOD-EXAMPLE` | Template placeholder (`template_only: true`) |
| `0xFFF0` (`65520`) | `0x0101` (`257`) | `env-sense-1u` | `RWC-MOD-ENV-1U` | Reference 1U BME688 env/VOC sensor (design draft) |
| `0xFFF0` (`65520`) | `0x0102` (`258`) | `tof-prox-1u` | `RWC-MOD-TOF-1U` | Reference 1U VL53L4CD ToF proximity sensor (design draft) |
| `0xFFF0` / H1A | `0x1001–0x1104` | RWC-H1A H-class modules | `base-h1a` .. `tool-g1` | Reserved for RWC-H1A `layout_ver = 0x21` manifests |
| `0xFFF0` (`65520`) | `0x0103+` | Community 1U/2U modules | Unique `<= 16` ASCII | Open for new community / AI-agent PRs |

---

## 2. Mechanical Interface (B-Side Module Face, v2 §2)

The interface zone is a **`20.0 × 20.0 mm`** square (`1U`). Modules always carry the **B-side** (flat gold pads + alignment holes); the core board carries the **A-side** (spring pins + steel dowel pins + M3 standoffs).

### 2.1 Contact Array (`2 × 4`, `2.54 mm` pitch, centered at `(10.0, 10.0)` mm)

Coordinates below are **B-side front view** (looking directly at the module's mating pad PCB, index mark up; left-right mirror `x -> 20 - x` of A-side per v2 §2.2 `R-X3`/`R-X4`):

| Pin | Name | B-Side `(x, y)` mm | Pad Spec (`R-X7`, `R-X9`) | Module-Side Requirement |
|---:|---|---|---|---|
| 1 | `VBUS` | `(13.81, 8.73)` | `Ø1.6 mm` flush, no via | `4.3–5.5 V` in via reverse-current blocker (`<= 1 µF` before blocker) |
| 2 | `DET` | `(11.27, 8.73)` | **`Ø1.0 mm`** flush, no via | Tied directly to `GND` (`<= 1 Ω`), no series components |
| 3 | `SDA` | `(8.73, 8.73)` | `Ø1.6 mm` flush, no via | I²C data, pulled up (`2.2–10 kΩ`, typ `4.7 kΩ`) to module `3.3 V`, `<= 50 pF` |
| 4 | `SCL` | `(6.19, 8.73)` | `Ø1.6 mm` flush, no via | I²C clock, pulled up (`2.2–10 kΩ`, typ `4.7 kΩ`) to module `3.3 V`, `<= 50 pF` |
| 5 | `GND` | `(13.81, 11.27)` | `Ø1.6 mm` flush, no via | Return ground (mated last-break via A-side long pin) |
| 6 | `AUX1` | `(11.27, 11.27)` | `Ø1.6 mm` flush, no via | Declared mode (`§6.1`); outputs need `>= 100 Ω` series; `ANALOG_IN` (`0–3.0 V`) allowed here only |
| 7 | `AUX2` | `(8.73, 11.27)` | `Ø1.6 mm` flush, no via | Declared mode (`§6.1`); `ANALOG_IN` forbidden; unused floating or `>= 10 kΩ` to GND |
| 8 | `ID` | `(6.19, 11.27)` | `Ø1.6 mm` flush, no via | 1-Wire ID chip data pin only (no pull-up on module side; core pulls up `2.2 kΩ` to `3.3 V`) |

- Solder-mask opening: `pad diameter + 0.1 mm` individually per pad, solder mask retained between pads (`R-X7`).
- Finish: production hard gold `>= 0.76 µm`; prototype ENIG acceptable (`R-X9`).

### 2.2 Magnets, Alignment Holes, Locking & FDM Rules

- **Magnets (`R-X10`–`R-X12`)**: 2× `Ø6 × 4 mm` N45 NdFeB discs through `Ø6.2 mm` PCB holes at `(10.0, 3.8)` and `(10.0, 16.2)` mm, recessed `0.10 ± 0.05 mm` behind the B-side front face. Outward polarity (B-side front view): **top `S`, bottom `N`** (repels at 180°). Net pull-off force `>= 3 N` (untested design target).
  - **High-Flux Magnet Safety Notice (`14+` Adult Engineering Only · `16 CFR Part 1262`)**: Each `R-X10` `Ø6 × 4 mm` N45 disc magnet has an estimated flux index of **`~625 kG²·mm²`** (`> 12×` the US CPSC `16 CFR Part 1262` `50 kG²·mm²` limit for separable small magnets) and poses a severe internal ingestion hazard to children and pets. These magnetic module prototypes are strictly for **adult (`14+`) engineering bench use only** — keep away from children. For moving, end-effector, or consumer-facing builds, use print-pause full plastic encapsulation so magnets cannot detach on fracture, or adopt zero-magnet mechanical latching such as [`hardware/organ-compiler/`](../../organ-compiler/README.md)'s pure-3D-printed dovetail + XY compliant snap-latch wrist dock.
- **Alignment holes (`R-X15`)**: On the `1.6 mm` pad PCB — `Ø2.15 mm` round hole at `(17.0, 10.0)` mm and `3.30 × 3.90 mm` horizontal slot centered at `(3.0, 10.0)` mm, with `>= 3.0 mm` open pocket behind the PCB for the A-side steel pins.
- **Optional M3 locking holes (`R-X17`)**: `Ø3.2 mm` through-holes at B-side `(16.5, 3.5)` and `(3.5, 16.5)` mm. Keep clear even if `fixation` is `"magnet"`.
- **Printed housing rules (`R-X19`, `R-X20`, [`docs/specs/07-fdm-printing.md`](../../../docs/specs/07-fdm-printing.md))**:
  - Printed parts hold/house components only — **never** act as stop datum or contact height reference.
  - B-side housing MUST sit recessed `>= 0.1 mm` behind the pad PCB front face (`housing_recess_mm >= 0.1`).
  - Design for standard desktop FDM: `0.4 mm` nozzle, `0.2 mm` layer height, PLA or PETG, wall `>= 1.2 mm` (`2.0 mm` housing recommended), `<= 45°` overhang, **`0.00 g` support target**, fits `<= 220 × 220 mm` bed, watertight STL (`is_watertight=True`).
  - **1U (`20 × 20 mm`) magnet-pocket FDM tip**: Because the two `Ø6.30 mm` magnet bores sit at `y = 3.8 mm` and `16.2 mm` (leaving only `0.65 mm < 1.2 mm` to the outer shell wall), use **C-cradle pockets with open outer glue windows** and `<= 42°` self-supporting corbels rather than closed outer skins that slice into fragile knife-edge walls.

---

## 3. Electrical & Safety Constraints (v2 §3, §5, §6, §7)

- **All-pad fault tolerance (`R-M1`–`R-M3`)**: All 8 pads withstand `-0.5 to +5.5 V` powered or unpowered; signal pads handle `>= 5 mA` negative clamp for `>= 1 s`; module never drives `> 3.6 V`, never back-feeds `VBUS`, and never ties any pad other than `GND` and `DET` directly to ground. ESD target: `±4 kV` contact / `±8 kV` air via unidirectional `>= 5.5 V` standoff TVS to GND (`R-M9`).
- **Power budget (`R-C2`, `R-C21`, `R-C22`, `R-M4`, `R-M5`, `R-M16`)**:
  - `VBUS` operating range: `4.3–5.5 V`; derive module `3.3 V` logic from `VBUS`.
  - Steady current `vbus_max_ma <= 700 mA`; peak (`<= 10 ms`) `vbus_peak_ma <= 750 mA` (strictly below core `TPS2553` min current limit `786 mA` / max `945 mA`).
  - Capacitance: `<= 1.0 µF` before reverse-current blocker; `<= 47 µF` after blocker (or add local soft-start if `> 47 µF`, max `255 µF` encodable in EEPROM).
  - High-power modules (`> 700 mA` steady or `> 750 mA` peak) MUST supply `external_input`, keep `vbus_max_ma <= 200 mA` (logic only), set `reports_current: true`, isolate power rails, and hardware-disable power stages when `VBUS` drops (`R-M8`, `R-M8a`, `R-M8b`, `R-M16`).
- **Smart vs Direct (`§5.2`–`§5.4`, `R-M12`–`R-M15`, `R-M21`)**:
  - `direct` is allowed ONLY for passive sensing / non-actuating display modules (`actions: []`, `driver` specified).
  - Any `function` module (motion, heat, force, load switching) MUST be `smart` (`R-M12`), implement the standard I²C register map `0x00–0xFF`, enforce local hard limits + watchdog (`50 ms` fail-safe to `SAFE` on missed `HEARTBEAT`, `R-M14`), provide an unconditional `stop` action callable by both `agent` and `human` (`R-M15`), define `safe_state`, and reject unsigned firmware updates over the port (`R-M21`).

---

## 4. 1-Wire Identity EEPROM (`128 B` / `96 B` Record, v2 §4 & `ident.py`)

Every module carries a standard-speed (`~15.4 kbit/s`), parasitic-powered 1-Wire EEPROM with `>= 128 B` page-write-protectable user memory and a factory 64-bit CRC-8 ROM (`R-M10`, `R-M11`).

- **Candidate ICs (v2 Appendix B, pending bench verification)**: `DS2431+`, `DS28E07+` (used across H1A schematics), `GX2431`.
- **Excluded IC**: `DS28E05` (overdrive-only & `112 B < 128 B` — rejected by `verify_module.py`).
- **Memory layout** (matching v2 §4.2 and [`software/humanoid-a/rwc_h1a/ident.py`](../../../software/humanoid-a/rwc_h1a/ident.py)):
  - `0x00–0x5F` (**96 B**, write-protected): Little-endian identity record (`magic = "RW"`, `layout_ver = 0x20`, `length = 96`, `class`, `flags`, `vendor_id`, `product_id`, `hw_major/minor`, `serial`, `vbus_max_ma`, `vbus_peak_ma`, `input_cap_uf`, `boot_ms_10`, `i2c_addr`, `i2c_speed`, `aux1/2` + `aux_link`, `model[16]`, 8-byte `manifest_digest` = `SHA-256(canonical_json)[:8]`, `manifest_version`, `mfg_week`, `vendor_data[28]`, and `CRC-16/CCITT-FALSE` at `0x5E–0x5F`).
  - `0x60–0x7F` (**32 B** on 128 B chips): Optional self-checked factory test / calibration block.

Running `verify_module.py --json` automatically computes the canonical `manifest_digest` and verifies that the packed 96-byte binary record passes every v2 §4.2 / `ident.py` integrity check.
