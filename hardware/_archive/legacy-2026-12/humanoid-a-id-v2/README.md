# RWC-H1A ID-v2 — Style A Cold Charcoal Industrial Exterior & CMF Study

> **ID v2 Concept CAD Render · Unbuilt**
>
> **Strict Honesty Notice:** Everything in `hardware/humanoid-a/id-v2/` is a **parametric Blender 5.3.1 Cycles industrial exterior & CMF concept study** — **NOT physical hardware**, never printed, machined, or assembled, and **NOT yet re-integrated into the [`STATUS-001`](../docs/RWC-H1A-STATUS-001_模块成熟度与待设计清单.md) mechanical tolerance stack**, BOM, URDF/MJCF, or printable STL release kit. All existing engineering baselines under [`hardware/humanoid-a/`](../README.md) remain completely untouched.

---

## 1. Design Mandate — Eliminating the Maker-Toy Silhouette

The original `RWC-H1A` CAD renders (`../renders/a_00_hero.jpg`, `../renders/fh_03_combo.jpg`) read as a low-cost hobby plastic toy (white egg head with cute cyan pixel eyes, thin corrugated accordion spine, spider-legged tripod chassis, and chalky untextured white plastic with decorative tabs).

**ID-v2 (Style A — Cold Charcoal Industrial Hardware)** preserves RWC-H1A's real architectural envelope (`~1.06 m` total height, `~398 × 404 mm` mobile chassis footprint, dual 5/6-DOF arms, flush modular 1U chest/shoulder sensor bays, and tool-free quick-change wrists unified with [`hardware/organ-compiler/`](../../organ-compiler/README.md)) while rebuilding every exterior surface to an industrial hardware standard benchmarked against Boston Dynamics Stretch/Spot, DJI Enterprise Matrice/FlyCart, Leica mechanical precision, and Figure 02 disciplined proportions:

| Subsystem | Rejected v1 Toy Flaw | ID-v2 Style A Industrial Redesign |
| --- | --- | --- |
| **Head** | White Baymax egg shell + cute cyan pixel eyes | **Monolithic chamfered optical sensor pod** (`PETG-CF` trapezoidal shell with 45° cantilevered brow overhang) + flush dark smoked polycarbonate visor bar (barely-visible dual stereo camera optics + recessed amber hairline status slit — **zero eyes / zero cute face**) mounted on a **CNC bead-blasted titanium twin-fork pan/tilt gimbal yoke**. |
| **Torso & Spine** | Flimsy corrugated accordion tube + chalky white ribcage + decorative cyan clips | **Machined twin-rail anodized titanium vertical spine** with ladder cross-braces, front structural power cassette, and rear braided matte-dark cable carrier + drag-chain; sculpted faceted `PETG-CF` upper torso with physical shadow parting lines, angled 45° intake louvers, ISO 4762 M3 socket-head cap screws in counterbores, flush **1U woven-carbon sensor bay**, recessed **titanium dorsal grab-handle**, and rear-shoulder **Signal Orange `#FF4D00` flush industrial E-STOP ring**. |
| **Mobile Chassis** | Spider-legged white tripod with exposed toy omni wheels | **Low-slung monolithic chamfered octagonal AMR chassis** (`PETG-CF` sloped upper armor deck, wrap-around **bead-blasted titanium bumper guard rail** on elastomer shock standoffs, continuous recessed **360° smoked-polycarbonate optical LiDAR/ToF waist trench**, and **4 recessed heavy-duty omni-drive wheel pods** with precision titanium hub caps and M3 bolts grounded strictly at `Z = 0.000 m`). |
| **Arms & Wrists** | Blocky white plastic links + ambiguous wrists | Chamfered `PETG-CF` arm links with recessed CNC triangular weight-relief pockets exposing inner titanium webs, dark gunmetal rotary actuator drums with titanium zero-index collars, and **Track 1 unified tool-free quick-change wrist docks** carrying the signature **Signal Orange `#FF4D00` release trigger** (Right hand: faceted micro-ridged `Gen 2` industrial organ claw; Left hand: precision dual-finger parallel manipulator). |

---

## 2. Locked Style A CMF & Render Pipeline Specification

Rendered deterministically in **Blender 5.3.1 Cycles** (Apple Silicon `METAL` GPU with automatic `CPU` fallback, `OpenImageDenoise`, `AgX` view transform with `AgX - Medium High Contrast` look, 3-point Leica/DJI obsidian studio sweep `#0F1115`):

| Surface Role | Material / Finish | Reference sRGB | Key Shader Parameters |
| --- | --- | --- | --- |
| **Primary Armor / Shell** | Matte Carbon-Fiber Polymer (`PETG-CF / PA12-CF`) | `#1C1E22` | Dual-scale procedural micro-flake & matte grain, roughness `0.44–0.56` (mean `0.50`), subtle satin clearcoat |
| **1U Modular Bay Faceplate** | Technical Woven Carbon Cartridge | `#16181C` – `#272C35` | Fine diagonal weave roughness contrast (`0.28–0.44`) recessed inside titanium bezel |
| **Structural Skeleton / Rails** | Bead-Blasted Titanium Anodized Aluminum | `#7C828A` | Metallic `0.92`, bead-blast micro-bump, roughness `0.24–0.32` |
| **Actuator Drums / Belly Chassis** | Dark Gunmetal Anodized Aluminum | `#34383F` | Metallic `0.92`, brushed anisotropic roughness `0.24–0.33` |
| **Fasteners & Guide Rods** | ISO 4762 M3 Stainless / Black-Oxide Cap Screws | `#B4BAC2` / `#26292E` | Modeled 3D cylindrical cap heads with recessed hex Allen sockets seated in chamfered counterbores |
| **Optical Visor & 360° Waist Slot** | Flush Dark Smoked Polycarbonate + Multi-Coated Optics | `#080A0D` | Roughness `0.045`, IOR `1.58`, thin-film coated internal stereo lens barrels + micro amber hairline status slit |
| **Functional Safety / Touch Accent** | **Signal Orange (RAL 2009)** — strictly functional only | `#FF4D00` | Restricted exclusively to quick-change wrist release triggers, rear upper-shoulder E-STOP collar, and 2 mm zero-datum ticks |

---

## 3. Studio Render Gallery (`ID v2 Concept CAD Render · Unbuilt`)

Every image below carries a subtle built-in footer label (`ID v2 Concept CAD Render · Unbuilt`) composited directly by [`build_h1a_id_v2.py`](build_h1a_id_v2.py):

### 3.1 Hero Low-Angle 3/4 Full-Body (`1920 × 1280`)
![RWC-H1A ID-v2 Hero Render](renders/idv2_00_hero.jpg)

### 3.2 Engineering Front 3/4 (`1600 × 1200`) & Rear 3/4 (`1600 × 1200`)
| Engineering Front 3/4 (`renders/idv2_01_front34.jpg`) | Rear 3/4 — Twin-Rail Spine, E-STOP & Grab Handle (`renders/idv2_02_rear34.jpg`) |
| --- | --- |
| ![Engineering Front 3/4](renders/idv2_01_front34.jpg) | ![Rear 3/4 View](renders/idv2_02_rear34.jpg) |

### 3.3 Head & Torso Optical Macro (`1920 × 1200`)
![Head and Torso Macro](renders/idv2_03_head_torso_macro.jpg)

### 3.4 Quick-Change Wrist Latch, Gen 2 Organ Claw & AMR Chassis Detail (`1920 × 1200`)
![Wrist and AMR Base Detail](renders/idv2_04_wrist_base_detail.jpg)

---

## 4. Files & Reproduction Commands

| File | Purpose |
| --- | --- |
| [`build_h1a_id_v2.py`](build_h1a_id_v2.py) | Self-contained parametric Blender 5.3.1 Cycles CAD builder, Style A shader library, studio lighting rig, and 5-shot renderer (zero external assets). |
| [`verify_id_v2.py`](verify_id_v2.py) | Pure Python 3 standard-library deterministic CI verifier (JPEG SOF resolution, EOI integrity, SOS entropy/contrast, AST/token check, README link & honesty audit; zero Blender dependency). |
| [`renders/`](renders/) | All 5 rendered studio JPEGs (`idv2_00_hero.jpg` through `idv2_04_wrist_base_detail.jpg`). |

```bash
# 1. Pure-stdlib CI verification (no Blender required; deterministic --json output)
python3 -B hardware/humanoid-a/id-v2/verify_id_v2.py
python3 -B hardware/humanoid-a/id-v2/verify_id_v2.py --json

# 2. Reproduce all 5 studio renders with Blender 5.3.1 (Apple Silicon METAL w/ CPU fallback)
blender --background --python hardware/humanoid-a/id-v2/build_h1a_id_v2.py -- --samples 128

# 3. Render a single shot at draft samples for fast exterior iteration
blender --background --python hardware/humanoid-a/id-v2/build_h1a_id_v2.py -- --shots hero,head_torso --samples 48
```
