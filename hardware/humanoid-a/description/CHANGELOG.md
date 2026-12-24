# Changelog

All notable changes to the `hardware/humanoid-a/description/` robot description package (`RWC-H1A` URDF + MuJoCo Menagerie MJCF) are documented in this file.

> **Design-Stage Notice**: All models in this directory remain design-stage computed descriptions (`10.042 kg` from [`calc-results.json`](../calc/calc-results.json); never 3D-printed, assembled, weighed, or empirically identified on physical servos).

## [0.2.0] - 2026-12-24

### Added
- **MuJoCo Menagerie scene split** generated deterministically from [`generate_description.py`](generate_description.py):
  - [`scene.xml`](scene.xml): Clean studio scene (`<include file="rwc_h1a.xml"/>`) with skybox, directional light, checkered `groundplane` floor, 4 wheel–floor `<contact><pair>` entries, and 6 robot-only keyframes (`nq = 27`, `nu = 18`): `home`, `ready_manipulate`, `safe_retract`, `zero`, `reach`, `table`.
  - [`scene_tabletop.xml`](scene_tabletop.xml): Tabletop manipulation scene (`<include file="rwc_h1a.xml"/>`) mirroring [`scene.rs`](../../../software/rust-pilot/crates/rwc-core/src/scene.rs) (`scene_table`, `scene_bin_a`, `scene_red_cube`, `scene_teal_cube`, `scene_amber_cube`), wheel–floor + 12 isotropic fingertip–cube `condim="6"` `<contact><pair>` entries, and 6 tabletop keyframes (`nq = 48 = 27 + 21`, `nu = 18`).
- **Menagerie packaging files**: [`LICENSE`](LICENSE) (verbatim `CERN-OHL-W-2.0`, matching [`hardware/LICENSE`](../../LICENSE) and [`LICENSING.md`](../../../LICENSING.md)) and this `CHANGELOG.md`.
- **Menagerie static & Halton stability gate** in [`verify_description.py`](verify_description.py):
  - Recursive `<include file="..."/>` resolution across `rwc_h1a.xml`, `scene.xml`, and `scene_tabletop.xml`.
  - `no_lights_in_base_xml` enforcement (`0` `<light>`, `0` floor/table/props, `0` `<keyframe>` in raw `rwc_h1a.xml`).
  - Strict validation of `<compiler autolimits="true"/>`, `<option cone="elliptic" impratio="10"/>`, `<default>` classes (`visual`, `collision`, `collision_gripper`), explicit geom class assignment, contact pair geom/friction sanity, keyframe joint/control limit bounds & unit quaternions, tabletop cube non-overlap clearances, and 4-file bit-for-bit SHA-256 determinism.
  - `--mujoco-smoke` live stability gate (and automatic execution when `mujoco` is installed) running `0.1 s` Halton pseudorandom control excitation (`mujoco.mju_Halton`) across all 3 MJCF files and asserting `all(data.warning.number == 0)` and finite states.

### Changed
- **Pure robot [`rwc_h1a.xml`](rwc_h1a.xml)**:
  - Removed embedded `<light>`, `floor`, `scene_table`, `scene_bin_a`, free-body cubes, and scene-coupled `<keyframe>` block so downstream simulators (MuJoCo, Genesis, LeRobot) can `<include file="rwc_h1a.xml"/>` cleanly in any scene without `qpos` dimension collisions (following the `mujoco_menagerie/robotstudio_so101` convention).
  - Separated all visual (`class="visual"`, `contype="0" conaffinity="0" group="2"`) and collision (`class="collision"`, `group="3" condim="3"`) geoms; assigned P1 gripper fingers to `class="collision_gripper"` (`group="3" condim="6" friction="1.0 0.005 0.0001" solref="0.01 1" priority="1"`).
  - Enabled `<compiler autolimits="true"/>` and `<option cone="elliptic" impratio="10"/>`; removed `margin="0.001"` on collision defaults to avoid artificial `1 mm` resting levitation; added zero-offset wrist-roll seam exclusions (`{r,l}_wrist_pitch_link` ↔ `{r,l}_hand_p1_base_link`).
  - Corrected tabletop fingertip–cube `<contact><pair>` friction to isotropic `1.0 1.0 0.005 0.0001 0.0001` (`solref="0.01 1"`).
  - Retained explicit design-stage / datasheet-estimate comments on actuator `kp`/`kv`/damping and friction defaults (zero fabricated empirical servo identification).

### Unchanged
- [`rwc_h1a.urdf`](rwc_h1a.urdf) is bit-for-bit unchanged (`55` links, `54` joints, `20` moving / `18` DOF, `10.042 kg`, `12/12` URDF joint names preserved).
- All 4-way geometry parity checks (`kin.py` / `kin.rs` / `h-core` / `sense_a.py`), `20` ToF sensors, and `500` random R/L FK checks (`< 0.001 mm`) remain intact.

## [0.1.0] - 2026-12-23

### Added
- Initial single-source [`generate_description.py`](generate_description.py), [`rwc_h1a.urdf`](rwc_h1a.urdf), standalone [`rwc_h1a.xml`](rwc_h1a.xml), [`verify_description.py`](verify_description.py), and [`README.md`](README.md).
- 4-way cross-language geometry parity against `kin.py`, `kin.rs`, `h-core`, and `sense_a.py` with `500` random FK parity tests (`< 1e-3 mm` / `< 1e-4 deg`).
