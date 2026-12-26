# RWC-ID-CMF-001 — RealWorldClaw Industrial Design & CMF Constitution (Style A)

> **Document Status:** `RWC-ID-CMF-001` (Rev 1.1, 2026-12-25) · **Style A — Cold Charcoal Industrial Hardware (Smooth-Curvature Refinement)**. Applies across all RealWorldClaw mechanical hardware, printable physical organs (`hardware/organ-compiler/`), modular enclosures (`hardware/modules/`), and archived exterior studies (`hardware/_archive/legacy-2026-12/humanoid-a-id-v2/`). All hardware designs remain in the **design stage** (`<= Level 2`, unprinted and unfabricated unless explicitly tagged with physical bench logs). Every CAD-derived image MUST carry an honest render caption (§5).

---

## 1. Visual Direction & Design Authority

**Style A — Cold Charcoal Industrial Hardware** anchors RealWorldClaw's physical identity in disciplined mechanical engineering authority — referencing the visual rigor of **Boston Dynamics**, **DJI Enterprise**, and **Leica** mechanical optics rather than hobbyist kits or consumer toys.

Core tenets:
1. **Material honesty over disguise**: Desktop 3D-printed parts look like deliberate carbon-fiber-reinforced engineering polymers (`PETG-CF` / `PA12-CF`), never faux-glossy white injection-molded toys.
2. **Form expresses load path without clutter**: Structural stiffness comes from continuous variable-thickness cross-sections, smooth tapered spines, and printability (`0.00 g` auto-support) rather than decorative armor plates or bolt-on fins.
3. **Disciplined functional accent hierarchy**: Desktop sculptural shells pair matte charcoal `PETG-CF` with satin warm titanium (`#9B958C`) pivots/horns and a single tiny cinnabar (`#D9381E`) datum dot; **Signal Orange `#FF4D00` (RAL 2009)** is strictly reserved for high-visibility safety/emergency rings and explicit manual-release controls where required. Zero decorative stripes.
4. **Zero cute anthropomorphism**: Optical sensor heads are low-profile monolithic smoked-glass pods with recessed precision optics and an optional thin optical status hairline — **never** egg heads, cartoon eyes, or smiling expressions.

Machine-readable single source of truth: [`hardware/render-studio/cmf_tokens.json`](../../hardware/render-studio/cmf_tokens.json) (`rwc.cmf_tokens.v1`).

---

## 2. Canonical CMF Material Palette

All Blender Cycles PBR shaders in [`hardware/render-studio/rwc_studio.py`](../../hardware/render-studio/rwc_studio.py) derive directly from these canonical sRGB and IEC 61966-2-1 linear values:

| Material ID | Physical Material | sRGB Hex | Linear RGB (`IEC 61966-2-1`) | Metallic | Roughness | Specular / IOR | Surface Micro-Finish & Role |
|---|---|---|---:|---:|---:|---:|---|
| `PETG_CF_CHARCOAL` | Matte carbon-fiber-filled PETG (`PETG-CF`) | `#1C1E22` | `[0.0116, 0.0130, 0.0160]` | `0.00` | `0.56` | Spec `0.28` / IOR `1.48` | Subtle carbon micro-flake noise + authentic `0.2 mm` FDM Z-layer bump + fine anisotropic micro-sheen. Primary printed chassis, wrist dock, and organ claws. |
| `PA12_CF_SLATE` | Dark sintered / CF-reinforced nylon (`PA12-CF`) | `#282B31` | `[0.0212, 0.0242, 0.0307]` | `0.00` | `0.58` | Spec `0.42` / IOR `1.52` | Fine bead-blasted micro-grain. Secondary structural housings, brackets, and stiffener sleeves. |
| `TI_GRAY_ANODIZED` | Bead-blasted titanium-gray anodized aluminum | `#7C828A` | `[0.2016, 0.2232, 0.2542]` | `0.92` | `0.30` | IOR `1.50` | Subtle bead-blasted / micro-brushed directional bump. Servo horns, twin-rail spine, gimbal yokes, bumper guard rails, and machined structural inserts. |
| `STEEL_SOCKET_HARDWARE` | Brushed stainless steel (ISO 4762 M2/M3) | `#B4BAC2` | `[0.4564, 0.4910, 0.5395]` | `0.96` | `0.22` | IOR `1.50` | Crisp machined metallic highlights on exposed M2/M3 socket-head cap screws, dowel pins, and shafts. |
| `STEEL_SOCKET_BLACK_OXIDE` | Black-oxide alloy steel (ISO 4762 M2/M3) | `#2A2D32` | `[0.0232, 0.0262, 0.0319]` | `0.90` | `0.28` | IOR `1.50` | Low-glare structural fasteners seated in dark charcoal counterbores. |
| `SMOKED_OPTICS_VISOR` | Dark smoked optical polycarbonate (`PC`) | `#090B0E` | `[0.0027, 0.0033, 0.0044]` | `0.00` | `0.06` | IOR `1.58`, Coat `0.50` | Glossy smoked optical fresnel over recessed dark stereo camera lenses + ultra-thin recessed amber/orange optical hairline slit (`#FF4D00` / `#FF6A1A`). Never cartoon eyes. |
| `SIGNAL_ORANGE_ACCENT` | Functional interaction polymer / anodize (`RAL 2009`) | `#FF4D00` | `[1.0000, 0.0742, 0.0000]` | `0.00` | `0.38` | Spec `0.48` / IOR `1.50` | Matte satin functional accent. **Strictly restricted** to human-touch release latches, E-STOP collars, and zero-datum alignment ticks. |
| `BRUSHED_ALUMINUM_CAN` | Brushed aluminum reference prop (`Ø66 mm` can) | `#A6ACB4` | `[0.3813, 0.4125, 0.4564]` | `0.94` | `0.26` | Aniso `0.45` | Studio test prop for claw-evolution macro renders (Gen 1 vs Gen 2). |
| `OBSIDIAN_STUDIO_FLOOR` | Matte dark obsidian studio sweep | `#111317` | `[0.0056, 0.0065, 0.0086]` | `0.00` | `0.58` | Spec `0.16` | Seamless curved dark cyclorama (`z = 0.0 m`) with soft contact shadows and subtle specular floor bounce. |

---

## 3. Unified Rev 1.1 Smooth-Curvature & Desktop FDM Standards

Rev 1.1 is the **sole active geometric standard** for RealWorldClaw desktop FDM parts (`0.4 mm` nozzle, `0.2 mm` layer height, `<= 220 × 220 mm` bed, `0.00 g` auto-support; reference implementation: [`hardware/organ-compiler/`](../../hardware/organ-compiler/README.md)). It supersedes the angular faceted Rev 1.0 armor language (retained only in the archived exploratory study [`hardware/_archive/legacy-2026-12/humanoid-a-id-v2/`](../../hardware/_archive/legacy-2026-12/humanoid-a-id-v2/README.md), labeled `ID v2 Concept CAD Render · Unbuilt`).

Every active mechanical CAD part MUST follow these unified rules:

1. **Continuous Generous Outer Radii (`R >= 5 mm`)**: Use uninterrupted capsule and tapered-crescent outer shells (`R >= 6.05 mm` on the capsule wrist dock) rather than raw 90° flat slab extrusions or boxy `45°` faceted armor slabs. Maintain `<= 43°` internal self-supporting cones and `<= 36°` bottom anti-elephant-foot lead-ins so every part prints with **`0.00 g` auto-support**.
2. **Zero Decorative Clutter, Fake Parting Lines, or Sawtooth Blocks**: Eliminate purely cosmetic flutes, decorative seam reveals, bolted trim plates, jagged sawtooth ridges, and graphic decals. Achieve structural stiffness through smooth variable-thickness cross-sections (such as the tapered scalloped Gen 2 crescent spine) and subtle continuous ergonomic grip contours.
3. **Clean Recessed Fasteners & Tactile Alignment**: Seat ISO 4762 M2/M3 socket-head cap screws cleanly inside recessed counterbores (`>= 0.3 mm` radial clearance). Use minimal debossed zero-datum alignment marks instead of busy graphic labels.
4. **Warm Titanium + Single Cinnabar Datum Dot (Safety Reserve for `#FF4D00`)**: Pair deep matte volcanic-charcoal `PETG-CF` (`#1A1C1F` / `#1C1E22`) with **Satin Warm Titanium (`#9B958C`)** hinge caps and servo horns, limiting high-chroma cues on desktop shells to a **single tiny Cinnabar (`#D9381E`) datum dot**. Reserve bright `#FF4D00` (`SIGNAL_ORANGE_ACCENT`) strictly for high-visibility safety/E-STOP rings or mandatory high-contrast release triggers.
5. **FDM Anisotropy & Zero-Magnet Safety (`16 CFR Part 1262`)**:
   - Align primary bending moments and compliant snap-latches with continuous **XY-plane perimeters** (`PETG σ_XY = 45 MPa` vs weak `σ_Z = 20 MPa`, minimum safety factor `SF >= 2.0`).
   - Moving end-effectors and consumer-facing docks should avoid loose high-flux NdFeB magnets (`R-X10` `Ø6 × 4 mm` N45 has flux index `~625 kG²·mm² > 12×` the `50 kG²·mm²` US CPSC limit) in favor of pure-3D-printed mechanical latching (see [`hardware/organ-compiler/README.md`](../../hardware/organ-compiler/README.md)).

### Hard Anti-Toy & Anti-Clutter Red-Lines (Automatic Reject)
- **No glossy white ABS / Baymax egg shells** or pastel consumer-toy color palettes.
- **No cartoon eyes, cute faces, or smiling LED displays** on any sensor head.
- **No unchamfered 2D slab extrusions or boxy faceted armor greebles** in active flagship renders or release STLs.
- **No decorative `#FF4D00` Signal Orange trim**: `#FF4D00` appears ONLY on explicit safety/emergency or high-contrast release interfaces.
- **No washed-out flat gray clay renders** and no crushed pure-black silhouettes lost against the background.

---

## 4. Blender 5.3.1 Cycles Studio Lighting & Camera Standard

Standard studio pipeline implemented in [`hardware/render-studio/rwc_studio.py`](../../hardware/render-studio/rwc_studio.py):

- **Render Engine**: Blender `5.3.1` **Cycles** on Apple Silicon **`METAL` GPU** (with automatic `CPU` fallback), **`OPENIMAGEDENOISE`** enabled, deterministic sample seed `0`.
- **Color Management**: **`AgX`** view transform with **`AgX - Medium High Contrast`** look (`exposure = 0.0`, `gamma = 1.0`) to preserve deep obsidian blacks and razor-sharp metallic highlights without blowing out Signal Orange `#FF4D00`.
- **3-Point Leica/DJI Obsidian Lighting Rig** (auto-scaled to subject bounding radius `R`):
  1. **Warm-Neutral Key Softbox** (`#FFF6EB`, elevation `40°`, azimuth `-54°`): primary directional form modeling with controlled soft shadow falloff.
  2. **Cool Rim / Kicker Strip** (`#DCEBFF`, elevation `30°`, azimuth `+116°`): crisp specular rim trace along `45°` chamfers, titanium edges, and knurled ridges, cleanly separating dark `#1C1E22` charcoal from the `#111317` studio sweep.
  3. **Subtle Cool-Neutral Side Fill** (`#E4ECFA`, elevation `22°`, azimuth `+62°`): lifts shadow cavities so micro-layer bump and truss pockets remain legible without flattening contrast.
  4. **Overhead Hairline Specular Strip** (`#F5F7FA`, overhead tilted slightly rear): picks up top chamfers, socket-screw rims, and smoked optical visor fresnel.
- **Camera & Framing Presets** (`cmf_tokens.json`):
  - `hero`: `65 mm` telephoto, `3/4` low-hero elevation `24°`, azimuth `-36°`, subtle `f/4.0` DOF locked to subject center (auto-stopped down for macro parts).
  - `macro`: `85 mm` close macro, elevation `20°`, azimuth `-30°`, `f/3.2` shallow DOF.
  - `exploded`: `60 mm` technical 3/4, elevation `26°`, azimuth `-40°`, `f/5.6` deeper DOF to keep every exploded component sharp.
  - `lineup`: `70 mm` low horizontal sweep, elevation `18°`, azimuth `-18°`, `f/5.6`.

---

## 5. Strict CAD-Render Honesty Labeling Rules

RealWorldClaw maintains **zero misrepresentation** between digital renders and physical hardware:

1. **Mandatory unobtrusive footer caption**: Every rendered image committed to the repository or published on `realworldclaw.com` MUST include a clean, legible sans-serif footer pill in the lower-right corner using one of the canonical honesty labels:
   - **`CAD Render · Unprinted`** — for renders generated directly from exact printable engineering STLs (e.g., `hardware/organ-compiler/`).
   - **`ID v2 Concept CAD Render · Unbuilt`** — for parametric industrial exterior & CMF concept studies not yet integrated into the full mechanical tolerance stack (e.g., `hardware/_archive/legacy-2026-12/humanoid-a-id-v2/`).
2. **Never claim a photograph**: Never describe, caption, or alt-text a Cycles render as a "photo", "prototype photo", or "bench image" until real physical hardware is printed, assembled, and photographed.
3. **Keep captions disciplined**: Subtle dark translucent backdrop (`rgba(11, 13, 16, 0.72)`), muted off-white technical sans-serif text (`#D0D5DC`), and a thin `2 px` `#FF4D00` vertical left accent tick — never loud watermarks across the subject.

---

## 6. Related Files

- Machine-readable CMF & lighting tokens: [`hardware/render-studio/cmf_tokens.json`](../../hardware/render-studio/cmf_tokens.json)
- Reusable Blender 5.3.1 Cycles engine: [`hardware/render-studio/rwc_studio.py`](../../hardware/render-studio/rwc_studio.py)
- Pure-stdlib CI verifier: [`hardware/render-studio/verify_render_studio.py`](../../hardware/render-studio/verify_render_studio.py)
- Studio usage guide: [`hardware/render-studio/README.md`](../../hardware/render-studio/README.md)
- Zero-magnet printable organ compiler: [`hardware/organ-compiler/README.md`](../../hardware/organ-compiler/README.md)
