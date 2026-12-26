# rwc-pilot — RealWorldClaw RWC-H1A Rust Control Stack

> **Design Stage · Host Simulation Only / 设计阶段 · 仅主机仿真**
>
> Zero RWC-H1A hardware has been printed, assembled, or energized. Every test, protocol cross-check, and benchmark below was executed in **host simulation / protocol loopback** (built-in `SimTransport`, `VirtualFeetechBus`, and host-compiled `h-core` `core_host` over loopback TCP). No safety certification is claimed. Provided **"AS IS"** under [Apache-2.0](LICENSE); do not deploy to physical hardware without independent hardware verification.
>
> **Current Serial & SO-101 Scope / 串口与 SO-101 当前状态:**
> - **Compiled with `--features serial` in the 4-platform release workflow and verified on virtual Feetech bus / loopback; physical desk servo field test is still pending — hardware ports remain locked without `--mode hardware-armed`.**
> - **True `--profile so101` isolation**: status ribbon, `--doctor`, desktop GUI title/header, and native MCP server cleanly reflect `RWC-SO101 (6-DOF)` (`0` H1A base/head/left-arm tools exposed in MCP; H1A-only MCP tool calls are deterministically rejected with JSON-RPC `-32602`).
> - **`FeetechLiveController` + `rwc.organ_trial.v1` trial telemetry**: operates identically over `VirtualFeetechBus` and `SerialFeetechBus` (`--features serial`), enforcing `--mode hardware-armed` for non-sim ports, `ControlLease`, `SafetyRamp` (`ZeroTorque -> DampedHold -> Active`, `0.000 deg` jump), gripper burnout protection (`Max_Torque_Limit = 500`, `Protection_Current = 250`), `<= 16 deg/s` max slew rate on `SYNC_WRITE`, O(1) broadcast E-STOP (`torque=0` on all 6 IDs), `rwc.organ_trial.v1` trial JSON (`--so101-trial-out`), and `6-D` `LeRobot v3.0` capture (`--so101-lerobot-out`).
> - Note: the previously published `rust-pilot-v0.3.0` pre-release tag predates this revision and was compiled without `--features serial`; `v0.3.1+` releases built from `rust-pilot-release.yml` include `--features serial` across all 4 platforms (`--features gui,serial` for macOS GUI).
>
> 截至目前 **尚无任何 RWC-H1A 实体样机完成打印、装配或上电测试**。下文全部测试、协议对照与基准数据均在 **主机仿真 / 协议回环** 环境下测得，不构成任何安全认证。按 Apache-2.0 协议按现状（AS IS）提供，切勿未经实机验证直接部署至实体硬件。

`rwc-pilot` is a **brain-agnostic**, deterministic real-time Rust control stack (`#![forbid(unsafe_code)]` across all four crates) for **RealWorldClaw RWC-H1A**. It speaks the exact `h-core` v2.1 binary wire protocol (`COBS + 0x00 + CRC-32 + MessagePack`) defined in [RWC-H1A-PR-001](../humanoid-a/docs/RWC-H1A-PR-001_接口与通信协议.md) and matches the reference kinematics in [rwc_h1a/kin.py](../humanoid-a/rwc_h1a/kin.py).

---

## Why Rust + Dual-Rate Hybrid? / 为什么采用双速率架构？

Cloud VLMs and desktop vision agents think at **1–5 Hz** (`200–800 ms` round-trip). Physical robot reflexes—smooth trajectory stepping, visual-servo centering, watchdog monitoring, tilt cutoffs, and emergency stop—must run locally at **50–1000 Hz** (`1–20 ms` period, `200 Hz` default = `5 ms`).

```text
+-------------------------------------------------------------------------+
|  Slow Brain (1–5 Hz, 200–800 ms) — zero vendor lock-in                  |
|  Skydive-UI | MCP Clients | Ollama/vLLM/llama.cpp | GPT-6.1 Terra |     |
|  Gemini Live | Human Teleop                                             |
+------------------------------+------------------------------------------+
                               | JSON-RPC 2.0 / FrameDiffGate / Keymap
                               v
+-------------------------------------------------------------------------+
|  rwc-pilot · Fast Local Reflex (200 Hz default, 50–1000 Hz)             |
|  - Type-state SafetySupervisor (Disarmed / Armed / EStopped / Fault)    |
|  - One move_joints / look per target, base velocity as a ramped stream  |
|  - Positions only as read back from h-core: fresh, stale or unknown     |
|  - VisualServo (u,v,w,h box centering + deadband + timeout)             |
|  - RWC-H1A FK + multi-seed DLS IK + keep-out + 4-wheel omni kinematics  |
|  - Lock-free O(1) E-STOP bypass (zeroes wheels before relaxing outputs) |
|  - Crash-safe JSONL EpisodeRecorder (LeRobot-friendly metadata)         |
+------------------------------+------------------------------------------+
                               | rwc-proto (COBS + 0x00 + CRC-32 + mpack)
                               v
+-------------------------------------------------------------------------+
|  Transport: SimTransport | SubprocessTransport (core_host) | Serial*    |
+-------------------------------------------------------------------------+
* Optional `serial` Cargo feature (keeps default headless CI free of libudev).
```

---

## Workspace Crates / 工作区结构

| Crate | `#![forbid(unsafe_code)]` | Role |
|---|---|---|
| `crates/rwc-proto` | Yes (zero external deps) | Byte-exact `h-core` v2.1 codec: COBS + streaming `Deframer`, IEEE CRC-32, CRC-16/CCITT-FALSE, ordered MessagePack subset (strict UTF-8, depth limit 32), 96 B identity + 32 B calibration records, all 7 verified module manifest specs & digests (`head-h1a`, `arm-h1a`, `base-h1a`, `hand-p1`, `hand-v1`, `tool-t1`, `tool-g1` `0x1104`), two-pass UTF-8-boundary `LIST_PORTS` encoder, and pure-Rust Feetech STS3215/STS3250 half-duplex bus packet codec (`feetech.rs`). |
| `crates/rwc-core` | Yes | Type-state safety supervisor (`Disarmed`/`Armed`/`EStopped`/`Fault`), RWC-H1A FK/IK/keep-out/omni kinematics (`BASE_R = 194.0 mm`), joint readings with an age, one `move_joints` / `look` per target, `VisualServo`, deterministic 200 Hz tabletop pick-and-place physics sandbox (`TabletopScene` with 3 colored cubes + `bin_a` + gravity/E-STOP drop + FinRay `8.0 N` force coupling), monotonic `Instant` loop + jitter histogram (`p50/p95/p99/max`), `SimTransport`, `SubprocessTransport` (for compiled `h-core` `host_main`), optional `SerialTransport`, trait-abstracted `FeetechBus` (`VirtualFeetechBus` + optional `SerialFeetechBus`), JSONL `EpisodeRecorder`, and `bench`. |
| `crates/rwc-brain` | Yes | Native stdio JSON-RPC 2.0 MCP server (14 dynamic tools including `get_scene_objects` and `reset_scene`, token-bucket rate limiter, 64 KiB bounded request cap, lock-free `stop_all` bypass), governance layer (`PermissionMode`: `read-only` / `sim-only` / `hardware-armed`, append-only JSONL `AuditLogger`, exhaustive `redact_secrets` scrubber), pure-Rust JPEG camera pipeline (`SimCameraSource` via `jpeg-encoder` + opt-in `FfmpegCameraSource` MJPEG pipe), downsampled L1/MAD `FrameDiffGate`, pure-Rust Hugging Face **LeRobot v2** dataset exporter (`lerobot.rs`), and 4 swappable `BrainBackend` adapters with pure-Rust TLS (`ureq` + `tungstenite` + `rustls` + `webpki-roots`, zero OpenSSL). |
| `crates/rwc-pilot` | Yes | Single unified binary: headless by default (zero GUI/X11 dependencies), optional native 60 fps `eframe`/`egui` desktop console (`--features gui`) with live tabletop canvas + `CAM FEED` preview, MCP mode (`--mcp`, `--mode`, `--audit-log`), zero-Python `--doctor`, `--sim-feetech-bench`, hardware-gated `--feetech-port`, `--camera <spec>`, `--sim-demo-pick`, `--sim-brain-loopback`, `--export-lerobot`, and `--bench`. |

---

## Brain-Agnostic Comparison / 无厂商锁定对比

| Backend | `--brain` | Typical Latency | Cost / Network | Gate Required | Status in Crate |
|---|---|---|---|---|---|
| Human Teleop | `human` | `5–16 ms` local | Free / offline | None | Built-in CLI + GUI keymap |
| Desktop Vision UI (e.g. Skydive) | `skydive` | `200–800 ms` GUI loop | Zero extra API cost | None | `SkydiveBridge` (keymap + overlay + single-line OCR ribbon) |
| Any MCP Client | `mcp` (`--mcp`) | Client-dependent | Free / stdio | None (`--read-only` optional) | Native JSON-RPC 2.0 server (14 dynamic tools) |
| Ollama / vLLM / llama.cpp | `local` | `150–1200 ms` local GPU | Free / loopback HTTP | Loopback free; remote requires `--allow-paid-api` | `OpenAiCompatBackend` (zero-dep HTTP/1.1 client) |
| OpenAI `gpt-6.1-terra` | `terra` | `250–900 ms` cloud | Paid API | **`--allow-paid-api` + `OPENAI_API_KEY`** | `OpenAiTerraBackend` (pure-Rust `ureq` + `rustls` + `webpki-roots` HTTPS client, 5 s / 30 s timeouts, `FrameDiffGate`, loopback-tested) |
| Google Gemini Live API | `gemini` | `200–600 ms` cloud WS | Paid API | **`--allow-paid-api` + `GEMINI_API_KEY`** | `GeminiLiveBackend` (pure-Rust `tungstenite` + `rustls` + `webpki-roots` bidirectional WSS client, `setup`/`realtimeInput`/`toolCall`/`toolResponse`, loopback-tested) |

Cloud backends **never** transmit outbound requests by default or during tests (`--check-brain-gate` stays `gated` unless BOTH `--allow-paid-api` and the provider env var are explicitly set). Pure-Rust `rustls` + `webpki-roots` requires **zero OpenSSL (`libssl-dev`) or `pkg-config`** on Linux CI and Raspberry Pi 5.

---

## Key Verified Safety & Protocol Constants

Matched directly to [proto.hpp](../humanoid-a/firmware/h-core/src/proto.hpp), [core.cpp](../humanoid-a/firmware/h-core/src/core.cpp), [manifest_tables.hpp](../humanoid-a/firmware/h-core/src/manifest_tables.hpp), [kin.py](../humanoid-a/rwc_h1a/kin.py), [safety.py](../humanoid-a/rwc_h1a/safety.py), and [manifests/digests.json](../humanoid-a/manifests/digests.json):

- **Framing**: `ver = 0x02`, negotiated `"2.1"` / `"2.0"`, header `9 B`, CRC-32 `4 B`, `MAX_FRAME = 1024 B`, `MAX_PAYLOAD = 1011 B`, COBS + `0x00`.
- **Base**: 4-wheel X-omni, `BASE_R = 194.0 mm`, `WHEEL_R = 50.0 mm`, azimuths `45° / 135° / 225° / 315°`, `tilt_no_drive = 6.0°`, `tilt_no_reach = 5.0°`, agent speed cap `150 mm/s` (`80 mm/s` when loaded/extended, or while the position of an arm is not known).
- **Arms & Neck**: `2 × 5-DOF` arms (`SHOULDER = [±176, 0, 605] mm`, `L_UPPER = 95`, `L_FORE = 90`, `L_WRIST = 96 mm`), `2-DOF` neck (`yaw ±90°`, `pitch ±35°`, `HEAD_PITCH_Z = 785 mm`).
- **End-Effectors**: `hand-p1` (`0x1101`, `0–56 mm`, **FinRay soft-tip force cap `8.0 N`**, hard-tip agent cap `15.0 N`), `hand-v1` (`0x1102`), `tool-t1` (`0x1103`), `tool-g1` (`0x1104`).
- **Watchdog & E-STOP**: `host_timeout_ms = 1000` (min `200`, max `5000`). `E-STOP` transitions in `O(1)` and zeroes wheel velocities **before** relaxing outputs and dropping the simulated `DET` master latch (`SYS_ARM`).

---

## Readings, Faults & Resume / 实测、故障与恢复

Checked in host simulation and against the host-compiled `h-core` only, never on real servos.

- **Positions are read back, never modelled.** Arm, neck and gripper positions come from `READ` replies. They count as `fresh` for `250 ms`; after that, during an E-STOP, or while a servo does not answer (also one that was lost before the pilot started) they are `stale` (`unknown` before the first reading). Without a fresh reading, arm and neck angles and the TCP are `null`, the arm is not moved, and the texts say `STALE` or `UNKNOWN`. Joint speeds, base speeds and odometry are what `h-core` works out from its own commands, so they are not measurements.
- **One `move_joints` or `look` per target.** `h-core` plans a curve from standstill for each one, so repeating it would restart the move every time. A new target replaces the running one. `target_reached` needs the core's `done` **and** a later reading within `5°` of the target.
- **Refusals and faults stop the robot.** A refused command, an action that ends in anything but `done`, a missing answer, or any event with severity `critical` sends `STOP_ALL` and changes the state to `Fault`; `safety_reason` says why. After that every motion command is refused until a confirmed resume, opening the gripper included.
- **Resume needs the confirm button on the robot.** It has to be pressed within `10 s`. The pilot arms only after the core has carried out the resume and reports no safe stop any more; the whole request can take up to `17 s`. A missing press or a refusal is reported as an error (`E_CONFIRM`, …). A port that the core has switched off (state `fault`) stays off until its module is unplugged and plugged in again; the pilot has no command for `PORT_CTRL reset`.
- **A lost link disarms at once.** A closed line, a failed write, or no answer from the core within `host_timeout_ms` ends in `Fault`, and every further motion command, `resume` and `stop_all` return an error. After a closed line or a failed write (`link_error`) the pilot has to be restarted: it does not reconnect, and it never arms by itself. Every new session starts with `STOP_ALL`, because a move from before may still be running.

---

## Build & Run / 编译与运行

### 1. Headless (default — Raspberry Pi 5 / Linux CI, zero GUI/X11 deps)

```bash
cargo build --release -p rwc-pilot
./target/release/rwc-pilot --headless --sim
```

### 2. Native 60 fps Desktop GUI (macOS / Linux)

```bash
cargo build --release -p rwc-pilot --features gui
./target/release/rwc-pilot --sim
```

### 3. Optional USB-CDC Serial Support

```bash
cargo build --release -p rwc-pilot --features serial
./target/release/rwc-pilot --headless --serial /dev/rwc-core
```

### 4. Drive Compiled `h-core` `host_main` (`core_host`)

```bash
sh ../humanoid-a/firmware/h-core/build.sh   # needs python3 and a C++17 compiler
./target/release/rwc-pilot --headless --hcore-bin ../humanoid-a/firmware/h-core/build-host/core_host
```

`core_host` starts with empty ports, so every position reads `UNKNOWN`. The tests in [section 9](#9-verify--cross-check) plug the modules in over its control socket.

### 5. Run with JSONL Episode Recording

```bash
./target/release/rwc-pilot --headless --sim --record episode.jsonl
```

Values without a fresh reading are recorded as `null`.

### 6. Native MCP Server & Client Configuration

```json
{
  "mcpServers": {
    "rwc-pilot": {
      "command": "rwc-pilot",
      "args": ["--headless", "--sim", "--mcp"]
    }
  }
}
```

Add `--mode read-only` (or `--read-only`) to expose only `get_state`, `list_ports`, `get_scene_objects`, and `stop_all` (and reject all mutating calls, including `reset_scene`). Default `--mode sim-only` allows host simulation while blocking real hardware actuation until `--mode hardware-armed` is explicitly passed. Pass `--audit-log <path>` to append flush-per-record JSONL governance logs with automatic secret redaction (`sk-...`, `AIza...`, `ghp_...`, `Bearer ...`, env/JSON credentials).

Moves return as soon as the target is sent. `get_state` tells when it is reached (`target_reached`) or why not (`safety_state`, `safety_reason`, `link_error`). `resume` waits for the confirm button on the robot.

### 6b. Standalone Diagnostics (`--doctor`) & Pure-Rust Feetech STS3215/STS3250 Bench Driver

Run standalone host diagnostics (platform, serial device discovery, `ffmpeg`, `PaidApiGate` lock state, Feetech loopback self-test, LeRobot exporter readiness, and secret scrubber self-test):

```bash
./target/release/rwc-pilot --doctor
./target/release/rwc-pilot --doctor --json
```

Run the deterministic virtual Feetech STS3215/STS3250 bus bench (`PING` scan → torque-on move → `SYNC_WRITE` → telemetry read → torque-off gravity drop & back-EMF peak logging; virtual bus & host simulation only — physical Feetech servos remain untested):

```bash
./target/release/rwc-pilot --sim-feetech-bench
./target/release/rwc-pilot --sim-feetech-bench --json
```

For future bench diagnostics and guarded rate-limited SO-101 trials with a real USB-TTL half-duplex adapter (**compiled with `--features serial` and verified on virtual Feetech bus / loopback; physical desk servo field test still pending — hardware ports remain locked without `--mode hardware-armed`**):

```bash
cargo build --release -p rwc-pilot --features serial
./target/release/rwc-pilot --find-port
# Read-only bus scan (does not energize torque):
./target/release/rwc-pilot --mode hardware-armed --feetech-port /dev/cu.usbserial-0001
# Guarded rate-limited (<= 16 deg/s) SO-101 move + rwc.organ_trial.v1 + 6-D LeRobot v3.0 capture:
./target/release/rwc-pilot --profile so101 --mode hardware-armed \
  --feetech-port /dev/cu.usbserial-0001 \
  --so101-move-deg 10,-12,14,-6,4,25 \
  --so101-trial-out ./trial_gen1.json \
  --so101-lerobot-out ./so101_ep1
```

### 6d. Pure-Rust Calibration & DS28E07 ID-Blob Toolkit (`--sim-calibrate-bench`, `--gen-id-blob`)

Run the zero-hardware calibration bench (USB-TTL port diff → virtual Feetech ID reassignment → 6-DOF joint homing + EEPROM drift detection → `NAU7802` 2-point `0 g / 200 g` loadcell solver matching `h-core` `core.cpp:2093` → `DS28E07` 128-byte EEPROM generation & round-trip CRC-16 verification; host/virtual-bus only, physical servos/loadcells/DS28E07 untested):

```bash
./target/release/rwc-pilot --sim-calibrate-bench --json
./target/release/rwc-pilot --gen-id-blob hand-p1 --id-serial 1001 --json
./target/release/rwc-pilot --gen-id-blob tool-g1 --id-serial 2001 --json
```

### 6c. Cross-Platform Release Packaging & One-Line Installers

Tag pushes matching `rust-pilot-v*` (or manual `workflow_dispatch`) run `.github/workflows/rust-pilot-release.yml` to build and package `macos-arm64` (`--features serial` headless + `--features gui,serial` GUI), `linux-x86_64` (`--features serial`), `linux-aarch64` (Raspberry Pi 5 `--features serial`), and `windows-x86_64` (`--features serial` `.zip`) with embedded `QUICKSTART.txt`, verified `SHA256SUMS`, and machine-readable `release.json` (zero `libudev` system dependency via `serialport` `default-features = false`; verified on virtual Feetech bus / loopback; physical desk servo field test still pending).

One-line installers (always verify `SHA256SUMS` before extracting; pass `--dry-run` / `-DryRun` for zero-network preview):

```bash
# macOS arm64 / Linux x86_64 / Raspberry Pi 5 (aarch64):
curl -fsSL https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.sh | sh
# Optional Pi 5 RT systemd unit (CPUSchedulingPolicy=fifo, MemoryLock=infinity):
sh scripts/install.sh --pi5-systemd --profile h1a --dry-run
```

```powershell
# Windows x86_64 (PowerShell):
irm https://raw.githubusercontent.com/brianzhibo-design/RealWorldClaw/main/software/rust-pilot/scripts/install.ps1 | iex
```

Package locally on macOS/Linux via:

```bash
sh scripts/package_release.sh --version v0.3.1 --target-label macos-arm64 --out-dir /tmp/rwc-pkg \
  --bin ./target/release/rwc-pilot
```

### 7. Headless Tabletop Sandbox (`--sim-demo-pick`) & Brain Loopback (`--sim-brain-loopback`)

Run a deterministic `200 Hz` FinRay soft-tip (`<= 8.0 N`) pick-and-place cycle in host simulation (zero cloud API, zero physical hardware):

```bash
./target/release/rwc-pilot --sim-demo-pick
```

Exits `0` only if `red_cube` is grasped within the `8.0 N` soft-tip force cap, lifted cleanly over `bin_a`, released under gravity, and settled inside `bin_a` (`1/3 IN BIN`).

Run an offline `127.0.0.1` loopback proof exercising the full JPEG camera → `FrameDiffGate` → `OpenAiTerraBackend` (`ureq`) + `GeminiLiveBackend` (`tungstenite`) → `rwc-core` loop with **zero outbound paid API calls**:

```bash
./target/release/rwc-pilot --sim-brain-loopback
```

For real webcam input (opt-in, zero unsafe C bindings), pass `--camera avfoundation:0` (macOS) or `--camera v4l2:/dev/video0` (Linux/Pi 5) using `ffmpeg` MJPEG piping; omitting `--camera` defaults to the built-in `320×240` `SimCameraSource`. In the desktop GUI (`--features gui`), press `[C]` to toggle the live **`CAM FEED`** thumbnail with `FrameDiffGate` `PASS`/`SKIP` and JPEG size badges, click any cube (`R`/`T`/`A`) to lock `VisualServo`, or use **DEMO PICK** / **RESET SCENE**.

### 8. Pure-Rust Hugging Face LeRobot v3.0 / v2.0 Dataset Exporter (`--export-lerobot`) & Async Policy Loopback (`--sim-policy-loopback`)

Export reproducible multi-episode **LeRobot v3.0** (default, matching upstream `lerobot v0.7.x` consolidated chunk layout) or legacy **v2.0** (`--lerobot-version v2`) training datasets with zero Arrow/PyTorch/C++ dependencies and zero physical hardware:

```bash
./target/release/rwc-pilot --export-lerobot ./rwc-h1a-sim-dataset --episodes 3 --fps 20 --with-frames
./target/release/rwc-pilot --export-lerobot ./rwc-h1a-sim-v2 --lerobot-version v2 --episodes 2 --with-frames
```

> **Host-Simulated Rollouts Only**: All episodes generated by `--export-lerobot` come from the deterministic `200 Hz` host simulator (`--sim`) cycling across `red_cube` / `teal_cube` / `amber_cube` with deterministic reachable XY perturbations (enforcing the `8.0 N` FinRay soft-tip force cap). Zero physical RWC-H1A hardware has been tested.

Default **v3.0** output layout:

```text
<out_dir>/
├── meta/
│   ├── info.json                        # v3.0 schema, data_files_size_in_mb, video_files_size_in_mb, 25-D obs, 17-D action
│   ├── tasks.jsonl                      # language task prompts per task_index
│   ├── episodes/chunk-000/file-000.jsonl # dataset_from_index, dataset_to_index, data/chunk_index, data/file_index
│   └── stats.json                       # exact Welford min / max / mean / std / count per numeric feature
├── data/chunk-000/
│   └── file-000.jsonl                   # consolidated multi-episode rows (convertible to file-000.parquet)
└── frames/chunk-000/observation.images.head_rgb/episode_000000/frame_000000.jpg  # with --with-frames
```

Validate both `v3.0` and `v2.0` datasets with stdlib-only Python or convert JSONL files to `.parquet` (plus optional MP4 via `--encode-video` when `ffmpeg` is installed) via `scripts/lerobot_to_parquet.py`:

```bash
python3 -B scripts/lerobot_to_parquet.py ./rwc-h1a-sim-dataset --check
python3 -B scripts/lerobot_to_parquet.py ./rwc-h1a-sim-dataset --out ./rwc-h1a-sim-parquet  # requires pyarrow
```

Verify the brain-agnostic async action-chunk policy execution loop (`HttpPolicyClient` + `ActionQueue` with schema handshake, temporal chunk splicing, `max_relative_target` jump clamping, server-stall `hold()` fail-safe, and E-STOP queue flush) OR the native pure-Rust **OpenPI (`pi0` / `pi0.5`) WebSocket + `msgpack_numpy`** client (`--policy-protocol openpi-ws`, zero Python/JAX) offline over `127.0.0.1`:

```bash
./target/release/rwc-pilot --sim-policy-loopback --json
./target/release/rwc-pilot --sim-openpi-loopback --policy-protocol openpi-ws --json
```

### 9. Verify & Cross-Check

```bash
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo clippy --workspace --all-targets --features rwc-pilot/gui,rwc-pilot/serial --locked -- -D warnings
cargo test --workspace --locked
cargo test -p rwc-core --features serial --lib --locked   # serial line over a pseudo terminal

# Run deterministic binary .rwcrec replay, CRC corruption rejection, DisarmSmoothly, and Vetbook check:
./target/release/rwc-pilot --sim-replay-check --json

# Inspect a .rwcrec recording (CRC-32 verified) and export Foxglove/ROS2/Python NDJSON:
./target/release/rwc-pilot --sim-replay-check --write-rwcrec /tmp/sample.rwcrec --json
./target/release/rwc-pilot --inspect-rwcrec /tmp/sample.rwcrec --export-jsonl /tmp/sample.jsonl --json

# Run offline 127.0.0.1 UDP bridge loopback proof (ROS 2 / dora-rs / Foxglove zero-dep IPC):
./target/release/rwc-pilot --sim-bridge-loopback --json

# Or serve the live UDP bridge + subscribe via stdlib Python (see docs/BRIDGE_ROS2_DORA.md):
./target/release/rwc-pilot --headless --sim --bridge-udp 127.0.0.1:9450 --mode sim-only
python3 -B scripts/bridge_echo.py --target 127.0.0.1:9450 --count 5

# Export a zero-dep Foxglove Studio MCAP v0 file (load alongside hardware/humanoid-a/description/rwc_h1a.urdf)
# or stream read-only foxglove.sdk.v1 live WebSocket telemetry (host simulation; zero physical hardware):
./target/release/rwc-pilot --sim-mcap-check --json
./target/release/rwc-pilot --export-mcap ./h1a_sim.mcap --json
./target/release/rwc-pilot --rwcrec-to-mcap ./flight.rwcrec --out ./flight.mcap --json
./target/release/rwc-pilot --headless --sim --foxglove-ws 127.0.0.1:8765

# Run low-level safety hardening bench (ControlLease, pure terminations incl. POWER-001 15A/25A bus current guard, topology lock, DampedHold ramp):
./target/release/rwc-pilot --sim-safety-bench --json

# Run 6-DOF SO-101 Feetech STS3215 virtual bus bench (FeetechLiveController <= 16 deg/s, MCP isolation, rwc.organ_trial.v1 export; physical desk servo field test still pending):
./target/release/rwc-pilot --profile so101 --sim-so101-bench --so101-trial-out /tmp/so101_trial.json --json

# Verify the non-test Rust .unwrap()/.expect()/panic!() ratchet (0 unwrap / 0 panic in crates/*/src/):
python3 -B scripts/check_unwrap_budget.py --check

# Against the real firmware logic, compiled for this computer (runs in real time, about 25 s):
sh ../humanoid-a/firmware/h-core/build.sh
RWC_CORE_HOST_BIN="$PWD/../humanoid-a/firmware/h-core/build-host/core_host" \
  cargo test -p rwc-core --test hcore_crosscheck --locked -- --ignored
# Fast single-test wire + INA219 + staggered-rearm E2E (also enforced by the `Rust-C++ E2E` CI job; also accepts RWC_HCORE_BIN):
RWC_CORE_HOST_BIN=/path/to/core_host \
  cargo test --manifest-path Cargo.toml -p rwc-core --locked -- --ignored hcore_crosscheck --nocapture
```

The last command checks the behaviour described in [Readings, Faults & Resume](#readings-faults--resume--实测故障与恢复) with blocked, silent and overheated servos, a missing confirm press and a core that stops. It needs an `h-core` that reports lost servos (`servo_lost`).

---

## Measured Benchmarks (Host Simulation / Protocol Loopback)

Measured with `./target/release/rwc-pilot --bench` on macOS arm64 (`rustc 1.100.1`, release profile with thin LTO + stripped symbols). **No physical hardware was involved.**

These figures are from before the pilot read every joint back from the core (see [Readings, Faults & Resume](#readings-faults--resume--实测故障与恢复)). Measured again on Linux x86-64 (4 vCPU at 2.3 GHz, `rustc 1.97.0`, median of 5 runs), that change took `control_tick_compute` from p50 `0.81` / p99 `7.6 µs` to p50 `0.41` / p99 `18.7 µs`, far below the `5 ms` tick. The other two rows measure code that has not changed.

- **Headless release binary**: `3.4 MiB` (`3,592,768` bytes, includes pure-Rust `rustls` + `ureq` + `tungstenite` + `jpeg-encoder` + LeRobot v2 exporter)
- **Desktop GUI release binary (`--features gui`)**: `7.5 MiB` (`7,834,608` bytes)

| Benchmark | Samples | p50 (µs) | p95 (µs) | p99 (µs) | max (µs) | Throughput |
|---|---:|---:|---:|---:|---:|---:|
| `control_tick_compute` (safety + kin + interp + `SimTransport`) | 10,000 | 0.21 | 3.25 | 5.58 | 121.67 | 886,413 ticks/s |
| `timer_wake_jitter` (`200 Hz`, sleep + `300 µs` spin-yield)* | 1,000 | 707.25 | 899.21 | 3,649.00 | 8,839.00 | 200.0 Hz |
| `wire_encode_decode` (MessagePack + CRC-32 + COBS round-trip) | 100,000 | 1.42 | 2.08 | 2.38 | 1,086.83 | 580,566 ops/s |

\* Standard macOS non-RT `thread::sleep` coalesces wakes by ~0.7–1 ms under concurrent host load (still maintaining `200.0 Hz` average and `p99 = 3.65 ms`). For tighter timer wake jitter on dedicated Linux controllers, use a `PREEMPT_RT` kernel or increase the spin-yield guard.

---

## Desktop Console Keymap (`gui` & `SkydiveBridge`)

| Keys | Action |
|---|---|
| `[SPACE]` | Immediate **E-STOP** (lock-free bypass) |
| `[1]` / `[2]` | Select Left / Right arm |
| `[W][S]` / `[A][D]` / `[Q][E]` | Nudge active TCP `±Y` / `±X` / `±Z` by selected step (`5` / `20` / `50 mm`), one step at a time: ignored while the arm is moving |
| `[I][K]` / `[J][L]` / `[U][O]` | Omni-base velocity `±Y` / `±X` / `±Yaw` (with TTL decay) |
| `[G]` / `[F]` | Open gripper (`56 mm`) / Grip to `6 N` |
| `[↑][↓][←][→]` | Neck pitch / yaw step, ignored while the head is moving |
| `[V]` | Toggle calibrated Skydive Vision Overlay (100 mm grid + reach + keep-out) |
| `[C]` | Toggle live `320×240` `CAM FEED` JPEG preview + `FrameDiffGate` `PASS`/`SKIP` badge |
| Click cube (`R`/`T`/`A`) / empty canvas | Lock `VisualServo` onto that tabletop block, or set manual normalized target box `(u, v, w, h)` |
| **DEMO PICK** / **RESET SCENE** | Run local `200 Hz` FinRay (`<= 8.0 N`) pick-and-place state machine (zero cloud API; cancelled instantly by `[SPACE]` or manual input) / restore all 3 blocks |

---

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) and repository-wide [LICENSING.md](../../LICENSING.md).
