# RealWorldClaw Blender 5.3.1 Cycles Render Studio (`hardware/render-studio/`)

> **CAD-Render Honesty Notice:** Every image produced by this pipeline is a **Cycles CAD render of unprinted / unbuilt design files**, never a photograph of physical hardware. All renders MUST carry one of the canonical footer labels defined in [`RWC-ID-CMF-001.md`](../../docs/design/RWC-ID-CMF-001.md) (§5): **`CAD Render · Unprinted`** (for exact printable engineering STLs) or **`ID v2 Concept CAD Render · Unbuilt`** (for concept exterior studies).

This directory provides the machine-readable CMF tokens and reusable **Blender `5.3.1` Cycles PBR studio module** implementing **Style A — Cold Charcoal Industrial Hardware** across RealWorldClaw (`hardware/organ-compiler/`, archived `hardware/_archive/legacy-2026-12/humanoid-a-id-v2/`, and future modular hardware).

---

## 1. Files

| File | Purpose |
|---|---|
| [`../../docs/design/RWC-ID-CMF-001.md`](../../docs/design/RWC-ID-CMF-001.md) | Industrial Design & CMF Constitution (palette, 45° FDM chamfer rules, anti-toy red-lines, lighting standard, and honesty caption rules). |
| [`cmf_tokens.json`](cmf_tokens.json) | Single source of truth (`rwc.cmf_tokens.v1`) for all 9 Style A materials (exact sRGB hex + IEC 61966-2-1 linear RGB, metallic, roughness, bump), 3-point + strip studio lighting, 6 camera presets, and AgX settings. |
| [`rwc_studio.py`](rwc_studio.py) | Reusable Blender `5.3.1` (`bpy`) Cycles studio library & CLI: Apple Silicon `METAL` GPU w/ CPU fallback, `OPENIMAGEDENOISE`, `AgX - Medium High Contrast`, procedural PBR shaders (`PETG_CF_CHARCOAL` with `0.2 mm` FDM layer bump + carbon micro-flake noise, `PA12_CF_SLATE`, `TI_GRAY_ANODIZED`, `STEEL_SOCKET_HARDWARE`, `SMOKED_OPTICS_VISOR`, `SIGNAL_ORANGE_ACCENT` `#FF4D00`), scale-invariant 3-point obsidian studio lighting, procedural ISO 4762 M2/M3 socket screws, and PIL honesty captioning. |
| [`verify_render_studio.py`](verify_render_studio.py) | Pure-stdlib CI verifier (no Blender or Pillow required in CI): validates `cmf_tokens.json` math/bounds, `rwc_studio.py` AST & APIs, Markdown links, and hygiene. |

---

## 2. Quick Usage (Local Blender `5.3.1`)

Render any millimeter-scale STL on the dark obsidian studio stage with `PETG_CF_CHARCOAL` (`0.2 mm` FDM layer bump + carbon micro-flake matte finish) and an automatic `CAD Render · Unprinted` footer badge:

```bash
/Applications/Blender.app/Contents/MacOS/Blender --background \
  --python hardware/render-studio/rwc_studio.py -- \
  --stl hardware/organ-compiler/stl/so101_wrist_dock.stl \
  --out /tmp/so101_wrist_dock_hero.jpg \
  --preset hero \
  --material PETG_CF_CHARCOAL \
  --samples 96 \
  --caption "CAD Render · Unprinted"
```

Pass `--demo-hardware` to place two procedural ISO 4762 M2 socket-head cap screws (brushed stainless + black-oxide) beside the STL for scale and metallic specular reference.

### Programmatic Import Inside Blender Scripts

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path("hardware/render-studio").resolve()))
import rwc_studio

tokens = rwc_studio.load_cmf_tokens()
scene = rwc_studio.reset_scene()
rwc_studio.configure_cycles_studio(scene, samples=128, width=1920, height=1200, tokens=tokens)
mats = rwc_studio.build_cmf_materials(tokens)
obj, center, dims = rwc_studio.import_stl_centered("path/to/part.stl", material=mats["PETG_CF_CHARCOAL"])
rwc_studio.build_studio_stage(center, max(dims), materials=mats, tokens=tokens)
rwc_studio.setup_studio_camera(center, max(dims), preset="hero", tokens=tokens)
```

---

## 3. Pure-Stdlib CI Verification (No Blender Required)

```bash
python3 -B hardware/render-studio/verify_render_studio.py
python3 -B hardware/render-studio/verify_render_studio.py --json
ruff check --no-cache hardware/render-studio
```
