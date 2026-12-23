# `rwc-pilot` External Telemetry/Control Bridge & `.rwcrec` Inspector

> **Design Stage / Host Simulation Only**: All bridge loopback checks and `.rwcrec` replays are verified in host simulation over `127.0.0.1`. Zero physical RWC-H1A hardware has been printed, energized, or field-tested yet. Physical serial/Feetech ports remain locked without `--mode hardware-armed`.

`rwc-pilot` exposes a zero-dependency **UDP/JSON bridge** (`std::net::UdpSocket`, `< 2 KiB` MTU-safe datagrams) and a **CRC-32 verified `.rwcrec` NDJSON exporter** so external **ROS 2**, **`dora-rs`**, **Foxglove Studio**, and Python tools can subscribe to URDF-aligned robot state or submit supervised commands without pulling CycloneDDS, ROS 2, or C++ middleware into the real-time Rust binary.

---

## 1. Quick Commands

```bash
# 1) Offline 127.0.0.1 loopback proof (telemetry + read-only denial + sim-only motion + dead-man + E-STOP)
rwc-pilot --sim-bridge-loopback --json

# 2) Run live headless UDP bridge (read-only by default if you pass --mode read-only)
rwc-pilot --headless --sim --bridge-udp 127.0.0.1:9450 --mode sim-only --bridge-timeout-ms 250 --audit-log ./bridge-audit.jsonl

# 3) Subscribe from zero-dependency Python stdlib client
python3 -B software/rust-pilot/scripts/bridge_echo.py --target 127.0.0.1:9450 --count 5

# 4) Record a verified sample .rwcrec, inspect CRC-32 stats, and export Foxglove/ROS2/Python NDJSON
rwc-pilot --sim-replay-check --write-rwcrec ./sample.rwcrec --json
rwc-pilot --inspect-rwcrec ./sample.rwcrec --export-jsonl ./sample.jsonl --json
```

---

## 2. Wire Contract (`< 2 KiB` MTU-Safe JSON Datagrams)

### Outbound Telemetry (`rwc.bridge.telemetry.v1`)

Sent at `--bridge-hz` (default `50 Hz`, clamped `1..=200 Hz`) to `--bridge-peer` or the most recent sender of `ping`/command. Typical payload size is ~650–800 bytes (`<< 1,400 B` Ethernet MTU, hard-capped at `2,048 B`).

```json
{
  "schema": "rwc.bridge.telemetry.v1",
  "seq": 12,
  "t_us": 60000,
  "mode": "sim-only",
  "safety_state": "armed",
  "simulation": true,
  "joint_names": [
    "j_neck_yaw", "j_neck_pitch",
    "j_r_s1", "j_r_s2", "j_r_s3", "j_r_s4", "j_r_s5",
    "j_l_s1", "j_l_s2", "j_l_s3", "j_l_s4", "j_l_s5"
  ],
  "joint_positions_deg": [0.0, 0.0, 20.0, -25.0, 40.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
  "joints_fresh": true,
  "tcp_mm": { "left": [-88.6, 158.1, 425.2], "right": [112.4, 210.5, 448.9] },
  "gripper_width_mm": { "left": 56.0, "right": 34.0 },
  "gripper_force_n": { "left": 0.0, "right": 3.25 },
  "base_vel": [0.0, 0.0, 0.0],
  "ibat_ma": 1450,
  "estop": false,
  "faults": [],
  "vetbook_incident_count": 0
}
```

#### URDF Joint Alignment (`hardware/humanoid-a/description/rwc_h1a.urdf`)

- The 12 `joint_names` match the exact 12 `revolute` joints in `rwc_h1a.urdf` in order (convert degrees to radians via `math.radians(deg)` for ROS 2 `sensor_msgs/JointState`).
- Gripper widths `gripper_width_mm.{left,right}` (`0..56 mm`) map directly to the 4 URDF `prismatic` finger joints (`j_l_finger_a`, `j_l_finger_b`, `j_r_finger_a`, `j_r_finger_b`) via `half_width_m = width_mm * 0.0005`.

### Inbound Commands (`RwcBridgeCommand`) & Acks (`rwc.bridge.ack.v1`)

| Command | Example JSON | Governance & Monotonicity |
|---|---|---|
| `ping` | `{"seq":1,"cmd":"ping"}` | Allowed in all modes (registers telemetry peer); requires monotonic `seq > last_seq` |
| `estop` | `{"seq":0,"cmd":"estop","reason":"operator"}` | **Unconditional bypass**: ALWAYS fires immediately even in `read-only` mode or `seq = 0` |
| `arm` / `disarm` | `{"seq":2,"cmd":"arm"}` | Gated by `PermissionMode`; requires monotonic `seq` |
| `resume` | `{"seq":3,"cmd":"resume","confirmed":true}` | Gated by `PermissionMode`; requires `confirmed: true` |
| `move_arm` | `{"seq":4,"cmd":"move_arm","side":"right","q_deg":[15,-20,35,0,0],"speed_deg_s":45}` | Gated by `PermissionMode`; arms dead-man timer |
| `nudge_tcp` | `{"seq":5,"cmd":"nudge_tcp","side":"right","dx_mm":10,"dy_mm":0,"dz_mm":0}` | Gated by `PermissionMode`; arms dead-man timer |
| `drive_base` | `{"seq":6,"cmd":"drive_base","vx_mm_s":80,"vy_mm_s":0,"wz_deg_s":0,"ttl_ms":500}` | Gated by `PermissionMode`; zeroed automatically if silent for `bridge_timeout_ms` |
| `set_gripper` / `grip_until_force` | `{"seq":7,"cmd":"grip_until_force","side":"right","force_n":6.0}` | Gated by `PermissionMode` + FinRay `8.0 N` safety cap |
| `look_at` | `{"seq":8,"cmd":"look_at","yaw_deg":10,"pitch_deg":-5}` | Gated by `PermissionMode` |

Every inbound datagram produces an ack reply:

```json
{"schema":"rwc.bridge.ack.v1","seq":2,"ok":false,"code":"E_PERMISSION","message":"tool 'move_arm' blocked in read-only mode","estop":false}
```

Safety invariants enforced on every datagram:
- **Permission tier**: `read-only` rejects all mutating commands with `E_PERMISSION` and logs a redacted entry to `--audit-log`; `sim-only` rejects non-simulation hardware; `hardware-armed` is required for real hardware.
- **Monotonic sequence**: duplicate or out-of-order `seq <= last_seq` commands are dropped with `E_STALE_SEQ` (`estop` always bypasses).
- **Dead-man watchdog**: if no fresh bridge motion command arrives within `--bridge-timeout-ms` (default `250 ms`), the bridge immediately zeroes base velocity and records a `BusTimeout` Vetbook + audit event.
- **Size & NaN guards**: datagrams `> 2,048 B` return `E_OVERSIZE`; malformed JSON or non-finite values return `E_INVALID`.

---

## 3. Minimal 10-Line Integration Snippets

### ROS 2 (`rclpy`) Thin `JointState` Shim

```python
import json, math, socket
from sensor_msgs.msg import JointState

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.sendto(b'{"seq":1,"cmd":"ping"}', ("127.0.0.1", 9450))
# Inside your rclpy timer callback:
msg = json.loads(sock.recv(4096))
if msg.get("schema") == "rwc.bridge.telemetry.v1":
    js = JointState()
    js.name = msg["joint_names"] + ["j_l_finger_a", "j_l_finger_b", "j_r_finger_a", "j_r_finger_b"]
    lf, rf = msg["gripper_width_mm"]["left"] * 0.0005, msg["gripper_width_mm"]["right"] * 0.0005
    js.position = [math.radians(d) for d in msg["joint_positions_deg"]] + [lf, lf, rf, rf]
    joint_pub.publish(js)
```

### `dora-rs` Python Operator Snippet

```python
import json, socket

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setblocking(False)
sock.sendto(b'{"seq":1,"cmd":"ping"}', ("127.0.0.1", 9450))
# Inside dora node tick:
data = sock.recv(4096)
telem = json.loads(data)
if telem.get("schema") == "rwc.bridge.telemetry.v1":
    node.send_output("rwc_state", data)  # UTF-8 JSON bytes ready for downstream policy/Foxglove nodes
```

### Foxglove Studio / Offline `.rwcrec` NDJSON Export

`--inspect-rwcrec <path> --export-jsonl <out>` CRC-32 verifies every header, frame, and footer before emitting `rwc.rwcrec.ndjson.v1` lines (line 1 `record_type: "header"`, lines `2..N+1` `record_type: "tick"` with `t_sec`, URDF arm `joint_names`, `joint_positions_deg`, `right_tcp_mm`, `right_grip_force_n`, `estop`, and decoded `faults`). Feed the `.jsonl` directly into Python/pandas, `jq`, or a Foxglove MCAP converter.
