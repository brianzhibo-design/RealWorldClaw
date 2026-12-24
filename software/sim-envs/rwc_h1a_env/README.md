# RealWorldClaw RWC-H1A Standalone Sim-Env Adapter (LeRobot `SimRobot` + MuJoCo + Genesis `v1.7`)

> **Design Stage / Simulation Only**: Zero physical RWC-H1A hardware has been printed, energized, or empirically identified yet. All inertia, damping, contact, and actuator parameters in the MJCF/URDF descriptions are analytical or datasheet estimates.

This standalone package exposes RealWorldClaw RWC-H1A through a single **LeRobot `SimRobot` / `EnvDescriptor`** contract locked 1:1 to `rwc-pilot`'s LeRobot v3.0 dataset exporter ([`lerobot.rs`](../../rust-pilot/crates/rwc-brain/src/lerobot.rs)) and native OpenPI (`pi0`/`pi0.5`) WebSocket client — with **zero** heavy dependencies added to `software/rust-pilot/` or the repository root.

---

## Contract Summary (1:1 with `rwc-pilot`)

| Field | Spec | Source of Truth |
|---|---|---|
| `robot_type` | `rwc_h1a` | `rwc-brain/src/lerobot.rs` |
| `observation.state` | `25-D` `float64` (left/right 5-DOF deg, left/right TCP mm, left/right grip width mm & force N, neck yaw/pitch deg, base `vx/vy/wz`) | `OBS_STATE_NAMES` in `lerobot.rs` |
| `action` | `17-D` `float64` (left/right 5-DOF target deg, left/right grip width mm, neck target deg, base `vx/vy/wz`) | `ACTION_NAMES` in `lerobot.rs` |
| `observation.images.head_rgb` | `240 × 320 × 3` `uint8` RGB (`head_rgb` MJCF camera) | `rwc_h1a.xml` / `camera.rs` |
| Rates & Hold | `20 Hz` control / `200 Hz` sim (`10` substeps), `supports_command_hold = true` | `lerobot.rs` / `policy.rs` |
| Genesis MJCF Load | `gs.morphs.MJCF(file=..., recompute_inertia=False)` (preserves analytical inertias) | `hardware/humanoid-a/description/rwc_h1a.xml` |

---

## 1. Zero-Dependency Offline Verification (Pure Python Stdlib)

```bash
# Runs contract parity against lerobot.rs + rwc_h1a.urdf + rwc_h1a.xml,
# OfflineKinematicEnv & LeRobotSimRobotAdapter checks, and graceful ImportError guards:
python3 -B software/sim-envs/rwc_h1a_env/test_env.py
python3 -B software/sim-envs/rwc_h1a_env/test_env.py --json
```

---

## 2. Usage Examples

### Offline Zero-Dependency Backend (Always Available)

```python
# Run with PYTHONPATH=software/sim-envs
from rwc_h1a_env import make_sim_robot

robot = make_sim_robot("offline")
obs = robot.connect(seed=42, pose="ready")
applied = robot.hold()
robot.disconnect()
```

### MuJoCo Backend (Optional: `pip install mujoco`)

```python
from rwc_h1a_env import make_sim_robot

# Automatically prefers `scene_tabletop.xml` when present, falling back to `rwc_h1a.xml`.
robot = make_sim_robot("mujoco", prefer_tabletop=True)
obs = robot.connect(pose="ready")
robot.hold()
robot.disconnect()
```

### Genesis `v1.7+` Backend (Optional: `pip install genesis-world`)

```python
from rwc_h1a_env import make_sim_robot

# Explicitly passes `recompute_inertia=False` to preserve H1A analytical inertias.
robot = make_sim_robot("genesis", backend="cpu")
obs = robot.connect()
robot.hold()
robot.disconnect()
```

---

## Related Files

- Robot descriptions: [`hardware/humanoid-a/description/rwc_h1a.urdf`](../../../hardware/humanoid-a/description/rwc_h1a.urdf) & [`rwc_h1a.xml`](../../../hardware/humanoid-a/description/rwc_h1a.xml)
- Rust LeRobot v3.0 exporter contract: [`software/rust-pilot/crates/rwc-brain/src/lerobot.rs`](../../rust-pilot/crates/rwc-brain/src/lerobot.rs)
- Rust kinematics & limits: [`software/rust-pilot/crates/rwc-core/src/kin.rs`](../../rust-pilot/crates/rwc-core/src/kin.rs)

## License

Apache-2.0 — see repository [`LICENSING.md`](../../../LICENSING.md).
