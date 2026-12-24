# RealWorldClaw Standalone Thin Bridges (`dora-rs` + ROS 2)

> **Design Stage / Host Simulation Only**: All bridge codecs, Dora/ROS 2 node self-tests, and `rwc-pilot --bridge-udp` loopback checks run in host simulation over `127.0.0.1`. Zero physical RWC-H1A hardware has been printed, energized, or field-tested yet. Physical serial/Feetech ports inside `rwc-pilot` stay locked unless `--mode hardware-armed` is explicitly passed.

This directory provides **zero-bloat, standalone thin adapters** connecting external **`dora-rs` (`v1.2+`)** dataflows and **ROS 2 (Humble / Jazzy)** graphs to `rwc-pilot`'s built-in UDP/JSON bridge (`--bridge-udp`) — without adding CycloneDDS, `rclcpp`, `dora-node-api`, or C++ middleware to [`software/rust-pilot/Cargo.toml`](../rust-pilot/Cargo.toml).

---

## Architecture

```text
rwc-pilot (--headless --sim --bridge-udp 127.0.0.1:9450 --mode sim-only)
   │  < 2 KiB MTU-safe UDP/JSON (rwc.bridge.telemetry.v1 / ack.v1 / command.v1)
   │  12 URDF revolute joints (deg) + gripper width/force + base_vel + estop
   ▼
software/bridges/common/rwc_udp_codec.py  (pure Python stdlib — zero pip deps)
   ├── software/bridges/dora/             (dora-rs v1.2+ dataflow.yml + thin Python nodes)
   └── software/bridges/ros2/             (ROS 2 ament_python pkg + URDF display launch)
```

Safety invariants preserved across both bridges:
- **Loopback by default**: targets `127.0.0.1:9450` unless explicitly configured.
- **Unconditional E-STOP**: `estop` always sends `seq=0` and bypasses permission mode and sequence monotonicity inside `rwc-pilot`.
- **Safe hold default**: the example `dora` policy defaults to `RWC_POLICY_MODE=hold` (keepalive `ping` only) and refuses actuation on non-simulation or E-STOP telemetry.
- **Strict schema & finiteness guards**: every datagram rejects `NaN`/`Inf`, payloads `> 2048 B`, and non-canonical joint lists.
- **URDF joint parity**: maps the exact `12` revolute joints + `4` prismatic finger joints (`half_width_m = width_mm * 0.0005` in `[0, 0.028]` m) from [`hardware/humanoid-a/description/rwc_h1a.urdf`](../../hardware/humanoid-a/description/rwc_h1a.urdf).

See [`software/rust-pilot/docs/BRIDGE_ROS2_DORA.md`](../rust-pilot/docs/BRIDGE_ROS2_DORA.md) for the complete wire contract.

---

## 1. Zero-Dependency Offline Verification (No ROS 2 or Dora Required)

```bash
# Pure-stdlib unit + mock UDP loopback + URDF parity + YAML/XML checks:
python3 -B software/bridges/tests/test_bridges.py

# Same suite with structured JSON output + live compiled `rwc-pilot` binary E2E:
python3 -B software/bridges/tests/test_bridges.py --with-pilot-bin /path/to/rwc-pilot --json

# Standalone node dry-runs (stdlib only):
python3 -B software/bridges/dora/rwc_dora_node.py --self-test --json
python3 -B software/bridges/dora/echo_policy_node.py --self-test --json
python3 -B software/bridges/ros2/rwc_h1a_bridge/rwc_h1a_bridge/bridge_node.py --self-test --json
```

---

## 2. Quickstart: `dora-rs` (`v1.2+`)

1. Start `rwc-pilot` in host simulation with the UDP bridge enabled:

   ```bash
   rwc-pilot --headless --sim --bridge-udp 127.0.0.1:9450 --mode sim-only --bridge-timeout-ms 250
   ```

2. In a Python environment with `dora-rs` installed (`pip install dora-rs`), launch the dataflow from `software/bridges/dora/`:

   ```bash
   cd software/bridges/dora
   dora up
   dora start dataflow.yml
   ```

- `rwc_bridge_node` emits `rwc_telemetry` (`rwc.bridge.telemetry.v1` JSON), `rwc_joint_positions_rad` (all `16` URDF joints in radians/meters), and `rwc_ack` (`rwc.bridge.ack.v1`).
- `echo_policy` runs in safe `RWC_POLICY_MODE=hold` by default; set `RWC_POLICY_MODE=sim_wave` only for tiny (`<= 5.0°`) simulation-only neck-pan exercises.

---

## 3. Quickstart: ROS 2 (Humble / Jazzy + `robot_state_publisher` + RViz2)

1. Start `rwc-pilot` in host simulation:

   ```bash
   rwc-pilot --headless --sim --bridge-udp 127.0.0.1:9450 --mode sim-only --bridge-timeout-ms 250
   ```

2. Build the standalone `ament_python` package in your ROS 2 workspace (symlink-install preserves direct lookup of `software/bridges/common/` and `hardware/humanoid-a/description/rwc_h1a.urdf`):

   ```bash
   source /opt/ros/$ROS_DISTRO/setup.bash
   colcon build --base-paths software/bridges/ros2/rwc_h1a_bridge --symlink-install
   source install/setup.bash
   ```

3. Launch `robot_state_publisher` + `rwc_h1a_bridge_node` (add `use_rviz:=true` to open RViz2):

   ```bash
   ros2 launch rwc_h1a_bridge rwc_h1a_display.launch.py bridge_addr:=127.0.0.1:9450 use_rviz:=false
   ```

### ROS 2 Topics & Services

| Kind | Name | Type | Mapping |
|---|---|---|---|
| Pub | `/joint_states` | `sensor_msgs/JointState` | All `16` URDF joints (`12` revolute rad + `4` prismatic finger m) |
| Pub | `/imu/data_raw` | `sensor_msgs/Imu` | `frame_id: imu_link`, base yaw rate (`rad/s`), REP-145 `-1.0` orientation cov |
| Pub | `/rwc/status_json` | `std_msgs/String` | Raw `rwc.bridge.telemetry.v1` JSON string |
| Sub | `/rwc/joint_targets_rad` | `std_msgs/Float64MultiArray` | `12` revolute targets (rad) -> `look_at` + dual `move_arm` (deg) |
| Sub | `/cmd_vel` | `geometry_msgs/Twist` | `(linear.x, linear.y, angular.z)` -> `drive_base` (`mm/s`, `deg/s`) |
| Srv | `/rwc/estop` | `std_srvs/Trigger` | Immediate unconditional UDP `estop` (`seq=0`) |

---

## License

Apache-2.0 — see repository [`LICENSING.md`](../../LICENSING.md).
