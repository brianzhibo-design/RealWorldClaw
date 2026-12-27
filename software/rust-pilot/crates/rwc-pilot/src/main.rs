//! Unified `rwc-pilot` binary for RealWorldClaw RWC-H1A.
//!
//! Default build is headless (zero GUI/X11 dependencies) for Raspberry Pi 5 and Linux CI.
//! Enable the `gui` feature (`cargo build --release --features gui`) for the native desktop UI.

#![forbid(unsafe_code)]

mod doctor;
#[cfg(feature = "gui")]
mod gui;
mod swarm;

use std::io;
use std::net::SocketAddr;
use std::path::PathBuf;
use std::process::ExitCode;
use std::time::{Duration, Instant};

use clap::{Parser, Subcommand, ValueEnum};
use rwc_brain::{
    export_lerobot_dataset, redact_secrets, run_brain_loopback_smoke, run_bridge_loopback_smoke,
    run_openpi_loopback_smoke, run_policy_loopback_smoke, run_sim_mcap_check,
    run_sim_so101_bench_with_trial, AuditLogger, BrainLoopbackReport, BridgeLoopbackReport,
    FfmpegCameraSource, FoxgloveWsServer, FrameSource, GeminiLiveBackend, LeRobotExportConfig,
    LeRobotExportReport, LeRobotVersion, McpConfig, McpServer, OpenAiCompatBackend,
    OpenAiTerraBackend, OpenPiLoopbackReport, PermissionMode, PolicyLoopbackReport, PolicyProtocol,
    SimCameraSource, SimMcapCheckReport, So101BenchReport, UdpBridgeConfig, UdpBridgeServer,
    DEFAULT_BRIDGE_TELEMETRY_HZ, DEFAULT_BRIDGE_TIMEOUT_MS, DEFAULT_FOXGLOVE_HZ,
    DEFAULT_FOXGLOVE_WS_BIND, DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL,
    DEFAULT_POLICY_TIMEOUT_MS, DEFAULT_POLICY_URL,
};
use rwc_core::{
    export_sim_mcap, format_report, generate_id_blob, list_serial_ports, run_benchmark,
    run_sim_calibrate_bench, run_sim_demo_pick, run_sim_feetech_bench,
    run_sim_replay_check_with_output, run_sim_safety_bench, rwcrec_to_mcap, BinaryReplayer,
    BrainKind, CalibBenchReport, ControlCommand, Controller, DemoPickReport, FeetechBenchReport,
    McapExportReport, PilotRuntime, RobotProfile, RwcRecInspectSummary, SafetyLimits,
    SimReplayCheckReport, SimSafetyBenchReport, SimTransport, SubprocessTransport, Transport,
    DEFAULT_HZ,
};
use rwc_proto::feetech::DEFAULT_BAUD as FEETECH_DEFAULT_BAUD;
use serde_json::json;

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
enum ProfileArg {
    #[value(name = "h1a")]
    H1a,
    #[value(name = "so101")]
    So101,
}

impl From<ProfileArg> for RobotProfile {
    fn from(p: ProfileArg) -> Self {
        match p {
            ProfileArg::H1a => Self::H1a,
            ProfileArg::So101 => Self::So101,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
enum ModeArg {
    #[value(name = "read-only")]
    ReadOnly,
    #[value(name = "sim-only")]
    SimOnly,
    #[value(name = "hardware-armed")]
    HardwareArmed,
}

impl From<ModeArg> for PermissionMode {
    fn from(m: ModeArg) -> Self {
        match m {
            ModeArg::ReadOnly => Self::ReadOnly,
            ModeArg::SimOnly => Self::SimOnly,
            ModeArg::HardwareArmed => Self::HardwareArmed,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
enum LeRobotVersionArg {
    V2,
    V3,
}

impl From<LeRobotVersionArg> for LeRobotVersion {
    fn from(v: LeRobotVersionArg) -> Self {
        match v {
            LeRobotVersionArg::V2 => Self::V2,
            LeRobotVersionArg::V3 => Self::V3,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
enum PolicyProtocolArg {
    #[value(name = "http")]
    Http,
    #[value(name = "openpi-ws")]
    OpenPiWs,
}

impl From<PolicyProtocolArg> for PolicyProtocol {
    fn from(p: PolicyProtocolArg) -> Self {
        match p {
            PolicyProtocolArg::Http => Self::Http,
            PolicyProtocolArg::OpenPiWs => Self::OpenPiWs,
        }
    }
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum BrainArg {
    Human,
    Skydive,
    Mcp,
    Local,
    Terra,
    Gemini,
}

impl From<BrainArg> for BrainKind {
    fn from(b: BrainArg) -> Self {
        match b {
            BrainArg::Human => Self::Human,
            BrainArg::Skydive => Self::SkydiveUi,
            BrainArg::Mcp => Self::Mcp,
            BrainArg::Local => Self::LocalVlm,
            BrainArg::Terra => Self::OpenAiTerra,
            BrainArg::Gemini => Self::GeminiLive,
        }
    }
}

#[derive(Debug, Subcommand)]
enum Commands {
    /// Offline swarm scheduling benchmarks and L0 point/line/surface MCP server (isolated from H1A/SO-101).
    Swarm(swarm::SwarmCli),
}

#[derive(Debug, Parser)]
#[command(
    name = "rwc-pilot",
    version,
    about = "Brain-agnostic real-time Rust control stack for RealWorldClaw RWC-H1A (host sim / protocol loopback; no physical hardware tested)."
)]
struct Cli {
    /// Independent subcommands (e.g. `rwc-pilot swarm bench|mcp`).
    #[command(subcommand)]
    command: Option<Commands>,

    /// Run without a GUI window (always active when compiled without `--features gui`).
    #[arg(long)]
    headless: bool,

    /// Use the built-in headless RWC-H1A kinematic simulator (default when no other transport is set).
    #[arg(long)]
    sim: bool,

    /// Spawn a compiled `h-core` `host_main` (`core_host`) binary via SubprocessTransport.
    #[arg(long, value_name = "PATH")]
    hcore_bin: Option<PathBuf>,

    /// Open a USB-CDC serial device (requires building with `--features serial`).
    #[arg(long, value_name = "DEV")]
    serial: Option<String>,

    /// Baud rate for `--serial` (USB-CDC ignores baud; kept configurable).
    #[arg(long, default_value_t = 115_200)]
    baud: u32,

    /// Control-loop target frequency in Hz (clamped to 50..=1000).
    #[arg(long, default_value_t = DEFAULT_HZ)]
    hz: u32,

    /// Serve the native stdio JSON-RPC 2.0 MCP server.
    #[arg(long)]
    mcp: bool,

    /// Block mutating MCP tools (still allows `get_state`, `list_ports`, and `stop_all`). Equivalent to `--mode read-only`.
    #[arg(long)]
    read_only: bool,

    /// Governance permission tier: `read-only` (inspection + stop_all), `sim-only` (default for --sim), or `hardware-armed` (explicit opt-in required for real serial/Feetech/hardware actuation).
    #[arg(long, value_enum, default_value_t = ModeArg::SimOnly)]
    mode: ModeArg,

    /// Append structured JSONL governance audit records (with automatic secret redaction) to PATH.
    #[arg(long, value_name = "PATH")]
    audit_log: Option<PathBuf>,

    /// Run standalone zero-Python host diagnostics (platform, serial devices, ffmpeg, PaidApiGate, Feetech loopback, LeRobot exporter) and exit.
    #[arg(long)]
    doctor: bool,

    /// Run deterministic virtual Feetech STS3215/STS3250 bus bench test (PING scan -> move -> SYNC_WRITE -> telemetry -> torque-off drop & back-EMF) and exit.
    #[arg(long)]
    sim_feetech_bench: bool,

    /// Real Feetech STS3215/STS3250 USB-TTL half-duplex serial port (strictly requires `--mode hardware-armed` and `--features serial`).
    #[arg(long, value_name = "DEV")]
    feetech_port: Option<String>,

    /// Baud rate for `--feetech-port` (default 1,000,000 bps for STS3215/STS3250).
    #[arg(long, default_value_t = FEETECH_DEFAULT_BAUD)]
    feetech_baud: u32,

    /// List currently detected USB-TTL / USB-CDC serial ports (non-blocking snapshot for port diff discovery) and exit.
    #[arg(long)]
    find_port: bool,

    /// Run zero-hardware calibration toolkit bench (port diff -> Feetech ID setup -> 6-DOF calib + drift check -> NAU7802 2-point -> DS28E07 ID-blob verify) and exit.
    #[arg(long)]
    sim_calibrate_bench: bool,

    /// Generate & round-trip verify a byte-exact 128-byte DS28E07 EEPROM ID blob for MODULE (`base-h1a`, `arm-h1a`, `head-h1a`, `hand-p1`, `hand-v1`, `tool-t1`, `tool-g1`) and exit.
    #[arg(long, value_name = "MODULE")]
    gen_id_blob: Option<String>,

    /// Serial number embedded in `--gen-id-blob` (default 1).
    #[arg(long, default_value_t = 1)]
    id_serial: u32,

    /// Assign target servo ID on a single connected servo over `--feetech-port` (strictly requires `--mode hardware-armed` and `--features serial`; format `FROM:TO`, e.g. `1:2`).
    #[arg(long, value_name = "FROM:TO")]
    setup_motors: Option<String>,

    /// Run host-simulation & protocol-loopback latency benchmark and exit.
    #[arg(long)]
    bench: bool,

    /// Run a deterministic 200 Hz headless FinRay (<= 8.0 N) tabletop pick-and-place cycle in host simulation and exit 0 only if the cube settles in bin_a.
    #[arg(long)]
    sim_demo_pick: bool,

    /// Run offline 127.0.0.1 loopback proof: SimCameraSource JPEG -> FrameDiffGate -> Terra HTTP + Gemini WS -> rwc-core (zero outbound paid API calls).
    #[arg(long)]
    sim_brain_loopback: bool,

    /// Run offline 127.0.0.1 HTTP action-chunk policy loopback proof (schema check, temporal chunk splice, max_relative_target jump clamp, timeout hold(), and E-STOP queue flush).
    #[arg(long)]
    sim_policy_loopback: bool,

    /// Run offline 127.0.0.1 OpenPI (`pi0`/`pi0.5`) WebSocket + `msgpack_numpy` loopback proof (/healthz, metadata, [25]+[240,320,3] -> [8,17] chunk, jump clamp, Text error -> Hold).
    #[arg(long)]
    sim_openpi_loopback: bool,

    /// External policy server transport protocol (`http` JSON chunk server or `openpi-ws` binary msgpack_numpy WebSocket).
    #[arg(long, value_enum, default_value_t = PolicyProtocolArg::Http)]
    policy_protocol: PolicyProtocolArg,

    /// Record a simulated pick + E-STOP episode to binary `.rwcrec`, verify deterministic replay parity + CRC-32 corruption rejection, check `DisarmSmoothly`, and emit `Vetbook` snapshot.
    #[arg(long)]
    sim_replay_check: bool,

    /// Optional `.rwcrec` output path when running `--sim-replay-check`.
    #[arg(long, value_name = "PATH")]
    write_rwcrec: Option<PathBuf>,

    /// CRC-32 verify and inspect a binary `.rwcrec` recording and exit (pair with `--export-jsonl`).
    #[arg(long, value_name = "PATH")]
    inspect_rwcrec: Option<PathBuf>,

    /// Export Foxglove/ROS2/Python-consumable NDJSON when paired with `--inspect-rwcrec`.
    #[arg(long, value_name = "PATH")]
    export_jsonl: Option<PathBuf>,

    /// Bind a zero-dependency UDP/JSON telemetry & control bridge on ADDR (e.g. `127.0.0.1:9450`) for ROS 2, `dora-rs`, and Foxglove clients.
    #[arg(long, value_name = "ADDR")]
    bridge_udp: Option<String>,

    /// Optional static UDP telemetry destination (`HOST:PORT`) for `--bridge-udp` (default: latest peer that sends `ping` or a command).
    #[arg(long, value_name = "ADDR")]
    bridge_peer: Option<String>,

    /// Dead-man watchdog timeout in ms for active `--bridge-udp` motion commands before zeroing base velocity.
    #[arg(long, default_value_t = DEFAULT_BRIDGE_TIMEOUT_MS)]
    bridge_timeout_ms: u64,

    /// Outbound telemetry rate in Hz for `--bridge-udp` (clamped to 1..=200).
    #[arg(long, default_value_t = DEFAULT_BRIDGE_TELEMETRY_HZ)]
    bridge_hz: u32,

    /// Run offline `127.0.0.1:0` UDP bridge loopback proof (URDF joint telemetry, `read-only` denial + audit, `sim-only` motion, stale-seq drop, dead-man stop, E-STOP bypass) and exit.
    #[arg(long)]
    sim_bridge_loopback: bool,

    /// Run offline MCAP v0 export (`.rwcrec` -> `.mcap` + 5-channel Foxglove MCAP + corruption rejection) and read-only `foxglove.sdk.v1` WebSocket loopback verification, then exit.
    #[arg(long)]
    sim_mcap_check: bool,

    /// Export a host-simulated 5-channel Foxglove Studio `.mcap` recording (load alongside `rwc_h1a.urdf`) to PATH and exit.
    #[arg(long, value_name = "PATH")]
    export_mcap: Option<PathBuf>,

    /// Convert an existing CRC-32 verified `.rwcrec` binary recording into a Foxglove `.mcap` file (requires `--out PATH`) and exit.
    #[arg(long, value_name = "IN_RWCREC")]
    rwcrec_to_mcap: Option<PathBuf>,

    /// Output path for conversion commands such as `--rwcrec-to-mcap`.
    #[arg(long, value_name = "PATH")]
    out: Option<PathBuf>,

    /// Serve a strictly read-only `foxglove.sdk.v1` live WebSocket telemetry broadcast on ADDR (default `127.0.0.1:8765`).
    #[arg(
        long,
        value_name = "ADDR",
        num_args = 0..=1,
        default_missing_value = DEFAULT_FOXGLOVE_WS_BIND
    )]
    foxglove_ws: Option<String>,

    /// Robot profile: `h1a` (default, RealWorldClaw RWC-H1A humanoid) or `so101` (6-DOF Feetech STS3215 desk arm, virtual/host sim unless `--mode hardware-armed`).
    #[arg(long, value_enum, default_value_t = ProfileArg::H1a)]
    profile: ProfileArg,

    /// Run offline safety-hardening bench verifying `ControlLease` exclusivity, 6 pure `terminations` predicates (`6.0 deg` tilt, `200 ms` timeout, joint limits, `9.9 V`/`9.0 V` battery, `15 A`/`25 A` POWER-001 current cap, `manifest_digest` hot-swap lock), and `ZeroTorque -> DampedHold -> Active` zero-jump sync.
    #[arg(long)]
    sim_safety_bench: bool,

    /// Run deterministic offline 6-DOF SO-101 Feetech `STS3215` bench (virtual 6-servo bus, `FeetechLiveController` <= 16 deg/s `SYNC_WRITE`, gripper `500/250`, MCP isolation, `rwc.organ_trial.v1`, `6-D` LeRobot v3.0 + OpenPI + MCAP v0, broadcast E-STOP) and exit.
    #[arg(long)]
    sim_so101_bench: bool,

    /// Write structured `rwc.organ_trial.v1` trial telemetry JSON (compatible with `software/organ-loop/evolution_loop.py`) during `--sim-so101-bench` or guarded live `--profile so101 --feetech-port` trials.
    #[arg(long, value_name = "PATH")]
    so101_trial_out: Option<PathBuf>,

    /// Comma-separated 6-DOF SO-101 target angles in deg (`j1,j2,j3,j4,j5,j6`) for rate-limited (`<= 16 deg/s`) live `--profile so101 --feetech-port` motion (strictly requires `--mode hardware-armed` and `--features serial`).
    #[arg(long, value_name = "DEG6")]
    so101_move_deg: Option<String>,

    /// Optional output directory for 6-D `LeRobot v3.0` episode capture during a `--profile so101 --feetech-port --so101-move-deg` trial.
    #[arg(long, value_name = "DIR")]
    so101_lerobot_out: Option<PathBuf>,

    /// External action-chunk policy HTTP/HTTPS endpoint URL (loopback free; remote requires --allow-paid-api).
    #[arg(long, value_name = "URL", default_value = DEFAULT_POLICY_URL)]
    policy_url: String,

    /// Action-chunk policy staleness timeout in ms before triggering safe hold() fallback.
    #[arg(long, default_value_t = DEFAULT_POLICY_TIMEOUT_MS)]
    policy_timeout_ms: u64,

    /// Export a reproducible Hugging Face LeRobot dataset (v3.0 default, or v2.0 via `--lerobot-version v2`) of host-simulated tabletop pick-and-place rollouts into DIR and exit.
    #[arg(long, value_name = "DIR")]
    export_lerobot: Option<PathBuf>,

    /// Target LeRobot dataset format version for `--export-lerobot` (`v3` = v3.0 consolidated chunks [default], `v2` = legacy v2.0 per-episode files).
    #[arg(long, value_enum, default_value_t = LeRobotVersionArg::V3)]
    lerobot_version: LeRobotVersionArg,

    /// Number of deterministic tabletop episodes for `--export-lerobot` (1..=100).
    #[arg(long, default_value_t = 2)]
    episodes: usize,

    /// Target sampling FPS for `--export-lerobot` (downsampled from `--hz` physics).
    #[arg(long, default_value_t = 20)]
    fps: u32,

    /// Also render & write valid 320x240 SimCameraSource JPEG frames into the LeRobot v2 dataset.
    #[arg(long)]
    with_frames: bool,

    /// Opt-in external camera via ffmpeg MJPEG pipe (e.g. `avfoundation:0` on macOS or `v4l2:/dev/video0` on Linux). Omit to use built-in SimCameraSource.
    #[arg(long, value_name = "SPEC")]
    camera: Option<String>,

    /// Compute ticks for `--bench`.
    #[arg(long, default_value_t = 10_000)]
    ticks: usize,

    /// Paced monotonic sleep/yield timer ticks for `--bench`.
    #[arg(long, default_value_t = 1_000)]
    paced_ticks: usize,

    /// Wire encode/decode round-trip iterations for `--bench`.
    #[arg(long, default_value_t = 100_000)]
    wire_ops: usize,

    /// Output JSON instead of Markdown for `--bench`.
    #[arg(long)]
    json: bool,

    /// Initial brain mode.
    #[arg(long, value_enum, default_value_t = BrainArg::Human)]
    brain: BrainArg,

    /// Explicit opt-in required alongside `OPENAI_API_KEY` or `GEMINI_API_KEY` for cloud adapters.
    #[arg(long)]
    allow_paid_api: bool,

    /// Local OpenAI-compatible VLM base URL (Ollama, vLLM, llama.cpp).
    #[arg(long, default_value = DEFAULT_LOCAL_BASE_URL)]
    local_url: String,

    /// Model name for `--brain local`.
    #[arg(long, default_value = DEFAULT_LOCAL_MODEL)]
    local_model: String,

    /// Start crash-safe JSONL episode recording to this path.
    #[arg(long, value_name = "PATH")]
    record: Option<String>,

    /// Arm the safety supervisor on startup (default stays safely DISARMED).
    #[arg(long)]
    arm: bool,

    /// Print selected brain gate status as JSON (never inspects/prints key values) and exit.
    #[arg(long)]
    check_brain_gate: bool,

    /// Auto-exit after the given milliseconds (useful for non-blocking smoke checks).
    #[arg(long, value_name = "MS")]
    smoke_ms: Option<u64>,
}

fn effective_permission_mode(cli: &Cli) -> PermissionMode {
    if cli.read_only {
        PermissionMode::ReadOnly
    } else {
        cli.mode.into()
    }
}

fn log_cli_audit(
    audit_path: Option<&PathBuf>,
    mode: PermissionMode,
    tool: &str,
    allowed: bool,
    reason: &str,
) {
    if let Some(p) = audit_path {
        if let Ok(mut logger) = AuditLogger::open(p) {
            let _ = logger.record(mode, tool, allowed, reason, None, None, false, "cli_gate");
        }
    }
}

fn format_feetech_bench_report(r: &FeetechBenchReport) -> String {
    use std::fmt::Write;
    let mut out = String::new();
    let _ = writeln!(out, "rwc-pilot --sim-feetech-bench — {}", r.mode);
    let _ = writeln!(
        out,
        "profile={}  baud={}  scanned_ids={:?}  packets={}  status={}",
        r.profile,
        r.baud_rate,
        r.scanned_ids,
        r.packets_exchanged,
        if r.success { "PASS" } else { "FAIL" }
    );
    let _ = writeln!(
        out,
        "single_move_ok={}  sync_write_ok={}  torque_off_drop={} steps  peak_drop_speed={} steps/s  peak_back_emf={:.2} V",
        r.single_move_ok,
        r.sync_write_ok,
        r.torque_off_drop_steps,
        r.peak_drop_speed_steps_s,
        r.peak_back_emf_v
    );
    let _ = writeln!(
        out,
        "\n| ID | Model | Pos (steps) | Deg | Load (%) | Current (mA) | Volt (V) | Temp (C) |"
    );
    let _ = writeln!(out, "|---:|---|---:|---:|---:|---:|---:|---:|");
    for s in &r.telemetry_samples {
        let _ = writeln!(
            out,
            "| {} | 0x{:04X} | {} | {:+.1} | {:+.1} | {:.1} | {:.1} | {} |",
            s.id,
            s.model,
            s.position_steps,
            s.position_deg,
            s.load_pct,
            s.current_ma,
            s.voltage_v,
            s.temp_c
        );
    }
    out
}

fn format_calib_bench_report(r: &CalibBenchReport) -> String {
    format!(
        "rwc-pilot --sim-calibrate-bench — {}\n\
         port_diff={:?}  motor_id_reassign_ok={}  scanned_6dof={:?}  calibrated_joints={}\n\
         drift_clean_before={}  drift_detected_after_shift={}\n\
         nau7802: zero_offset={}  counts_per_n={:.2}  load_scale={:.6e} N/cnt  check_200g={:.4} N  residual={:.4} N  sanity_guards={}\n\
         ds28e07: hand-p1={} ({} B, crc={}, cal_crc={:?})  tool-g1={} ({} B, crc={})\n\
         status={}\n",
        r.mode,
        r.port_diff_detected,
        r.motor_id_reassign_ok,
        r.scanned_6dof_ids,
        r.calibrated_joints,
        r.drift_clean_before_fault,
        r.drift_detected_after_shift,
        r.nau7802.zero_offset,
        r.nau7802.counts_per_newton,
        r.nau7802.load_scale_n_per_count,
        r.nau7802_force_check_n,
        r.nau7802.residual_error_n,
        r.nau7802_sanity_rejects_bad_inputs,
        r.hand_p1_blob.model,
        r.hand_p1_blob.image_len,
        r.hand_p1_blob.identity_crc16_hex,
        r.hand_p1_blob.calib_crc16_hex,
        r.tool_g1_blob.model,
        r.tool_g1_blob.image_len,
        r.tool_g1_blob.identity_crc16_hex,
        if r.success { "PASS" } else { "FAIL" },
    )
}

fn build_transport(cli: &Cli, mode: PermissionMode) -> Result<Box<dyn Transport>, String> {
    if let Some(bin) = &cli.hcore_bin {
        let t = SubprocessTransport::spawn(bin)
            .map_err(|e| format!("failed to start h-core binary {}: {e}", bin.display()))?;
        return Ok(Box::new(t));
    }
    if let Some(dev) = &cli.serial {
        mode.check_hardware_port("--serial")?;
        #[cfg(feature = "serial")]
        {
            let t = rwc_core::SerialTransport::open(dev, cli.baud)
                .map_err(|e| format!("failed to open serial {dev}: {e}"))?;
            return Ok(Box::new(t));
        }
        #[cfg(not(feature = "serial"))]
        {
            let _ = dev;
            return Err("serial transport disabled; rebuild with `--features serial`".to_owned());
        }
    }
    let _ = cli.sim;
    Ok(Box::new(SimTransport::new_full_h1a()))
}

fn print_brain_gate(cli: &Cli) {
    let kind: BrainKind = cli.brain.into();
    let (status, detail) = match kind {
        BrainKind::Human | BrainKind::SkydiveUi | BrainKind::Mcp => {
            ("local_free", "no external API calls required".to_owned())
        }
        BrainKind::LocalVlm => {
            let b = OpenAiCompatBackend::new(&cli.local_url, &cli.local_model, cli.allow_paid_api);
            (
                "local_http",
                format!("endpoint={} model={}", b.chat_url(), b.model),
            )
        }
        BrainKind::OpenAiTerra => {
            let b = OpenAiTerraBackend::new(cli.allow_paid_api);
            match b.verify_live_ready() {
                Ok(()) => ("ready", b.model),
                Err(e) => ("gated", e.to_string()),
            }
        }
        BrainKind::GeminiLive => {
            let b = GeminiLiveBackend::new(cli.allow_paid_api);
            match b.verify_live_ready() {
                Ok(()) => ("ready", b.model),
                Err(e) => ("gated", e.to_string()),
            }
        }
    };
    println!(
        "{}",
        json!({
            "brain": kind.label(),
            "is_paid_cloud": kind.is_paid_cloud(),
            "allow_paid_api": cli.allow_paid_api,
            "status": status,
            "detail": detail,
        })
    );
}

fn format_demo_pick_report(r: &DemoPickReport) -> String {
    use std::fmt::Write;
    let mut out = String::new();
    let _ = writeln!(
        out,
        "rwc-pilot --sim-demo-pick — host simulation only (no physical hardware)"
    );
    let _ = writeln!(
        out,
        "block={}  hz={}  ticks={}  elapsed={:.2}s  peak_force={:.2}/{:.1}N  blocks_in_bin={}/{}  status={}",
        r.block_id,
        r.hz,
        r.ticks,
        r.elapsed_s,
        r.peak_force_n,
        r.force_cap_n,
        r.blocks_in_bin,
        r.total_blocks,
        if r.success { "PASS" } else { "FAIL" }
    );
    if !r.abort_reason.is_empty() {
        let _ = writeln!(out, "abort_reason: {}", r.abort_reason);
    }
    let _ = writeln!(
        out,
        "\n| t (s) | phase | right TCP (mm) | grip (mm) | force (N) | block (mm) | held | in_bin |"
    );
    let _ = writeln!(out, "|---:|---|---|---:|---:|---|---|---|");
    for s in &r.steps {
        let tcp = s.tcp_mm.map_or_else(
            || "unknown".to_owned(),
            |[x, y, z]| format!("({x:+.1}, {y:+.1}, {z:+.1})"),
        );
        let _ = writeln!(
            out,
            "| {:.2} | {} | {tcp} | {:.1} | {:.2} | ({:+.1}, {:+.1}, {:+.1}) | {} | {} |",
            s.t_s,
            s.phase.as_str(),
            s.grip_width_mm,
            s.grip_force_n,
            s.block_pos_mm[0],
            s.block_pos_mm[1],
            s.block_pos_mm[2],
            if s.held { "yes" } else { "no" },
            if s.in_bin { "yes" } else { "no" },
        );
    }
    out
}

fn format_brain_loopback_report(r: &BrainLoopbackReport) -> String {
    format!(
        "rwc-pilot --sim-brain-loopback — {}\n\
         jpeg={} B (valid={})  frame_gate_dropped_static={}\n\
         terra_ureq_loopback={} (tool={}, right_tcp_moved={:.1} mm)\n\
         gemini_ws_loopback={} (tool={}, final_face={})\n\
         status={} ({})\n",
        r.mode,
        r.jpeg_bytes,
        r.jpeg_valid,
        r.frame_gate_dropped_static,
        r.terra_loopback_ok,
        r.terra_tool_executed,
        r.right_tcp_moved_mm,
        r.gemini_loopback_ok,
        r.gemini_tool_executed,
        r.final_face,
        if r.success { "PASS" } else { "FAIL" },
        r.detail,
    )
}

fn format_openpi_loopback_report(r: &OpenPiLoopbackReport) -> String {
    format!(
        "rwc-pilot --sim-openpi-loopback — {}\n\
         remote_blocked={}  healthz={}  metadata_model={} (dim={}, horizon={})\n\
         obs_shapes_verified={}  chunks={}  executed_steps={}  right_arm_moved={:.2} deg  infer_ms={:?}\n\
         jump_clamped_ok={} (axes={}, max_delta={:.2}/{:.1} deg)  text_error_caught={}  hold_fallback={}\n\
         status={} ({})\n",
        r.mode,
        r.remote_blocked_without_opt_in,
        r.healthz_ok,
        r.metadata_model,
        r.metadata_action_dim,
        r.metadata_action_horizon,
        r.server_verified_obs_shapes,
        r.chunks_received,
        r.executed_steps,
        r.right_arm_moved_deg,
        r.server_infer_ms,
        r.jump_clamped_ok,
        r.clamped_axes_on_jump,
        r.max_applied_delta_deg,
        r.max_relative_target_deg,
        r.text_error_caught_gracefully,
        r.hold_fallback_triggered,
        if r.success { "PASS" } else { "FAIL" },
        r.detail,
    )
}

fn format_policy_loopback_report(r: &PolicyLoopbackReport) -> String {
    format!(
        "rwc-pilot --sim-policy-loopback — {}\n\
         schema_mismatch_rejected={}  jpeg={} B (valid={})\n\
         chunks_spliced={}  overlap_blended={}  executed_steps={}  ticks={}  right_arm_moved={:.2} deg\n\
         jump_clamped_ok={} (axes={}, max_delta={:.2}/{:.1} deg)\n\
         timeout_hold_triggered={}  estop_flushed_queue={}\n\
         status={} ({})\n",
        r.mode,
        r.schema_mismatch_rejected,
        r.jpeg_bytes,
        r.jpeg_valid,
        r.chunks_spliced,
        r.overlap_blended_steps,
        r.executed_policy_steps,
        r.controller_ticks,
        r.right_arm_moved_deg,
        r.jump_clamped_ok,
        r.clamped_axes_on_jump,
        r.max_applied_delta_deg,
        r.max_relative_target_deg,
        r.timeout_hold_triggered,
        r.estop_flushed_queue,
        if r.success { "PASS" } else { "FAIL" },
        r.detail,
    )
}

fn format_replay_check_report(r: &SimReplayCheckReport) -> String {
    format!(
        "rwc-pilot --sim-replay-check — {}\n\
         rwcrec_bytes={}  records_verified={}  bit_identical={}  max_joint_diff={:.2e} deg  max_force_diff={:.2e} N\n\
         estop_verified={}  corruption_rejected={}\n\
         disarm_smoothly: phase={:?}  peak_speed={:.2}/{:.1} deg/s  elapsed={:.2} s  estop_override={}  ok={}\n\
         vetbook: total_events={}  recent_incidents={}  ring_capacity={}\n\
         status={}\n",
        r.mode,
        r.recorded_bytes,
        r.replay.records_verified,
        r.replay.bit_identical_trajectory,
        r.replay.max_joint_diff_deg,
        r.replay.max_force_diff_n,
        r.replay.estop_verified,
        r.corruption_rejected,
        r.disarm_smoothly.final_phase,
        r.disarm_smoothly.peak_cmd_speed_deg_s,
        r.disarm_smoothly.speed_cap_deg_s,
        r.disarm_smoothly.elapsed_s,
        r.disarm_smoothly.estop_override_verified,
        r.disarm_smoothly.success,
        r.vetbook.total_events_recorded,
        r.vetbook.recent_incidents.len(),
        r.vetbook.ring_capacity,
        if r.success { "PASS" } else { "FAIL" },
    )
}

fn format_bridge_loopback_report(r: &BridgeLoopbackReport) -> String {
    format!(
        "rwc-pilot --sim-bridge-loopback — {}\n\
         bind={}  timeout={} ms  telemetry_pkts={} (max={} B)  urdf_joints_matched={} ({} joints)\n\
         read_only_denied={}  audit_entries={}  stale_seq_rejected={}  sim_only_cmd_ok={} (right_arm_moved={:.2} deg)\n\
         deadman_stop={} (base_vx_after={:.2} mm/s)  estop_immediate_ok={}  vetbook_incidents={}\n\
         status={} ({})\n",
        r.mode,
        r.bind_addr,
        r.bridge_timeout_ms,
        r.telemetry_packets_received,
        r.max_telemetry_bytes,
        r.urdf_joints_matched,
        r.joint_names.len(),
        r.read_only_denied,
        r.audit_entries_recorded,
        r.stale_seq_rejected,
        r.sim_only_cmd_ok,
        r.right_arm_moved_deg,
        r.deadman_stop_triggered,
        r.base_vx_after_deadman_mm_s,
        r.estop_immediate_ok,
        r.vetbook_incident_count,
        if r.success { "PASS" } else { "FAIL" },
        r.detail,
    )
}

fn format_rwcrec_inspect_summary(s: &RwcRecInspectSummary) -> String {
    use std::fmt::Write;
    let mut out = String::new();
    let _ = writeln!(
        out,
        "rwc-pilot --inspect-rwcrec — {} (v{}, crc32_verified={})",
        s.path.as_deref().unwrap_or("<memory>"),
        s.format_version,
        s.crc32_verified
    );
    let _ = writeln!(
        out,
        "robot={}  simulation={}  target_hz={}  records={}  duration={:.3} s  final_state={:?}",
        s.robot, s.simulation, s.target_hz, s.total_records, s.duration_s, s.final_safety_state
    );
    let _ = writeln!(
        out,
        "peak_force={:.2} N  grip_width=[{:.1}, {:.1}] mm  commands={}  armed_ticks={}  estop_ticks={}  fault_ticks={}",
        s.peak_right_force_n,
        s.min_right_grip_mm,
        s.max_right_grip_mm,
        s.command_count,
        s.armed_ticks,
        s.estop_ticks,
        s.fault_ticks
    );
    let _ = writeln!(
        out,
        "faults={:?}  event_markers={:?}",
        s.fault_summary, s.event_markers
    );
    if let (Some(p), Some(n)) = (&s.exported_jsonl_path, s.exported_jsonl_lines) {
        let _ = writeln!(out, "exported_jsonl={} ({} lines)", p, n);
    }
    out
}

fn format_mcap_export_report(r: &McapExportReport) -> String {
    format!(
        "rwc-pilot MCAP v0 export — {} (host simulation / offline conversion; zero physical hardware)\n\
         file_bytes={}  source_records={}  schemas={}  channels={}  messages={}  monotonic={}\n\
         topics={:?}\n\
         data_crc={}  summary_crc={}  valid={}\n",
        r.out_path,
        r.validation.file_bytes,
        r.source_records,
        r.validation.schema_count,
        r.validation.channel_count,
        r.validation.message_count,
        r.validation.monotonic_timestamps,
        r.validation.topics,
        r.validation.data_crc_hex,
        r.validation.summary_crc_hex,
        r.validation.valid,
    )
}

fn format_sim_mcap_check_report(r: &SimMcapCheckReport) -> String {
    format!(
        "rwc-pilot --sim-mcap-check — {}\n\
         rwcrec->mcap: {} B, {} msgs, crc={}/{}  5ch_mcap: {} B, {}/5 active channels, corruption_rejected={}\n\
         foxglove_ws: subprotocol={}  readonly_caps_empty={}  advertised={}  publish_rejected={}  joint_states={} (urdf_ok={})  guard_scan={}\n\
         status={} ({})\n",
        r.mode,
        r.rwcrec_to_mcap.file_bytes,
        r.rwcrec_to_mcap.message_count,
        r.rwcrec_to_mcap.data_crc_hex,
        r.rwcrec_to_mcap.summary_crc_hex,
        r.full_5ch_mcap.file_bytes,
        r.full_5ch_mcap.channel_message_counts.len(),
        r.corruption_rejected,
        r.foxglove_ws_subprotocol,
        r.foxglove_ws_readonly_caps_empty,
        r.foxglove_ws_advertised_channels,
        r.foxglove_ws_readonly_publish_rejected,
        r.foxglove_ws_joint_states_received,
        r.foxglove_ws_urdf_joints_matched,
        r.foxglove_ws_guard_scan_received,
        if r.success { "PASS" } else { "FAIL" },
        r.detail,
    )
}

fn format_safety_bench_report(r: &SimSafetyBenchReport) -> String {
    format!(
        "rwc-pilot --sim-safety-bench — {}\n\
         lease: split_brain_denied={}  human_preempt={}  estop_revoked={}  ttl_expiry={}\n\
         terminations: nominal={}  tilt_6deg={}  stale_200ms={}  joint_limit={}  battery_soft_crit={}  bus_15a_25a={}  hotswap_port={:?}  ack_cleared={}\n\
         safety_ramp: zero_to_active_blocked={}  damped_to_active_jump={:.3} deg  soft_fault_disarm={}  estop_confirm_gated={}\n\
         status={} ({})\n",
        r.mode,
        r.lease_split_brain_denied,
        r.lease_human_preempt_ok,
        r.lease_estop_revoked_ok,
        r.lease_ttl_expiry_ok,
        r.term_nominal_ok,
        r.term_bad_orientation_6deg_hard_stop,
        r.term_lost_connection_200ms_soft_hold,
        r.term_joint_over_limit_hard_stop,
        r.term_battery_soft_and_critical_ok,
        r.term_bus_current_15a_25a_ok,
        r.term_topology_hotswap_lockout_port,
        r.term_topology_ack_clears_lockout,
        r.ramp_direct_zero_to_active_blocked,
        r.ramp_damped_to_active_zero_jump_deg,
        r.ramp_soft_fault_and_smooth_disarm_ok,
        r.ramp_estop_immediate_and_confirm_gated,
        if r.success { "PASS" } else { "FAIL" },
        r.detail,
    )
}

fn format_so101_bench_report(r: &So101BenchReport) -> String {
    let trial_schema = r
        .trial_telemetry
        .as_ref()
        .map_or("none", |t| t.schema.as_str());
    format!(
        "rwc-pilot --sim-so101-bench — {}\n\
         profile={}  robot_type={}  baud={}  scanned={:?}  all_sts3215={}  id_setup={}\n\
         gripper_prot: max_torque={}  protection_current={}  torque_limit={}  verified={}\n\
         calib={}/{}  drift={}  lease_lock={}  ramp_jump={:.3} deg  slew_cap={:.1} deg/s  max_moved={:.2} deg  within_limits={}\n\
         mcp_isolation: tools={}  isolated={}  h1a_rejected={}  trial_schema={}  trial_out={:?}\n\
         exports: lerobot_v3={} ({} frames)  openpi_6d={} ({} B)  mcap_v0={} ({} B, {} msgs)  foxglove_names={}  estop_off={}\n\
         status={} ({})\n",
        r.mode,
        r.profile,
        r.robot_type,
        r.baud,
        r.scanned_ids,
        r.all_sts3215,
        r.id_setup_verified,
        r.gripper_max_torque_limit,
        r.gripper_protection_current,
        r.gripper_torque_limit,
        r.gripper_protection_verified,
        r.calibrated_joints,
        r.dof,
        r.eeprom_drift_detected,
        r.lease_split_brain_denied,
        r.ramp_damped_to_active_jump_deg,
        r.slew_cap_deg_s,
        r.max_joint_moved_deg,
        r.all_joints_within_limits,
        r.mcp_so101_tool_count,
        r.mcp_so101_isolated_ok,
        r.mcp_h1a_tools_rejected,
        trial_schema,
        r.trial_out_path,
        r.lerobot_v3_ok,
        r.lerobot_frames,
        r.openpi_roundtrip_ok,
        r.openpi_obs_bytes,
        r.mcap_valid,
        r.mcap_bytes,
        r.mcap_messages,
        r.foxglove_joint_names_matched,
        r.estop_all_torque_disabled,
        if r.success { "PASS" } else { "FAIL" },
        r.detail,
    )
}

fn parse_so101_deg6_arg(raw: &str) -> Result<[f32; 6], String> {
    let parts: Vec<&str> = raw.split(',').map(str::trim).collect();
    if parts.len() != 6 {
        return Err(format!(
            "--so101-move-deg expects 6 comma-separated degrees, got {}",
            parts.len()
        ));
    }
    let mut out = [0.0f32; 6];
    for (i, tok) in parts.iter().enumerate() {
        let v = tok
            .parse::<f32>()
            .map_err(|e| format!("invalid angle '{tok}' at index {i}: {e}"))?;
        if !v.is_finite() {
            return Err(format!("non-finite angle at index {i}"));
        }
        out[i] = v;
    }
    Ok(out)
}

fn format_lerobot_report(r: &LeRobotExportReport) -> String {
    use std::fmt::Write;
    let mut out = String::new();
    let _ = writeln!(out, "rwc-pilot --export-lerobot — {}", r.mode);
    let _ = writeln!(
        out,
        "out_dir={}  version={}  robot={}  fps={}  sim_hz={}  with_frames={}",
        r.out_dir, r.codebase_version, r.robot_type, r.fps, r.sim_hz, r.with_frames
    );
    let _ = writeln!(
        out,
        "episodes={}  frames={}  tasks={}  jpeg_frames={} ({:.1} KiB)  status={}",
        r.total_episodes,
        r.total_frames,
        r.total_tasks,
        r.total_jpeg_frames,
        r.total_jpeg_bytes as f64 / 1024.0,
        if r.all_episodes_succeeded {
            "PASS"
        } else {
            "FAIL"
        }
    );
    let _ = writeln!(
        out,
        "\n| ep | block | offset (mm) | frames | peak_force (N) | in_bin | ok |"
    );
    let _ = writeln!(out, "|---:|---|---|---:|---:|---:|---|");
    for ep in &r.episodes {
        let _ = writeln!(
            out,
            "| {} | {} | ({:+.1}, {:+.1}) | {} | {:.2}/{:.1} | {} | {} |",
            ep.episode_index,
            ep.block_id,
            ep.cube_offset_mm[0],
            ep.cube_offset_mm[1],
            ep.length,
            ep.peak_force_n,
            ep.force_cap_n,
            ep.blocks_in_bin,
            if ep.success { "yes" } else { "no" }
        );
    }
    out
}

fn main() -> ExitCode {
    let cli = Cli::parse();
    let perm_mode = effective_permission_mode(&cli);
    if let Some(Commands::Swarm(swarm_cli)) = cli.command {
        return swarm::run_swarm_cli(swarm_cli, perm_mode, cli.json, cli.audit_log.as_ref());
    }
    let robot_profile: RobotProfile = cli.profile.into();

    if cli.doctor {
        let report = doctor::run_doctor(
            robot_profile,
            perm_mode,
            cli.allow_paid_api,
            cli.audit_log.as_deref(),
        );
        if cli.json {
            println!(
                "{}",
                serde_json::to_string_pretty(&report).expect("serialize doctor report")
            );
        } else {
            print!("{}", doctor::format_doctor_report(&report));
        }
        return if report.ok {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        };
    }

    if cli.find_port {
        let ports = list_serial_ports();
        if cli.json {
            match serde_json::to_string_pretty(&json!({
                "os": std::env::consts::OS,
                "ports": ports,
                "hint": "Run --find-port before and after plugging/unplugging your USB-TTL adapter to isolate its device path."
            })) {
                Ok(s) => println!("{s}"),
                Err(e) => {
                    eprintln!("rwc-pilot: failed to serialize port list: {e}");
                    return ExitCode::FAILURE;
                }
            }
        } else {
            println!("rwc-pilot --find-port ({} detected):", ports.len());
            for p in &ports {
                println!("  {p}");
            }
            if ports.is_empty() {
                println!("  (no USB-TTL / USB-CDC devices found)");
            }
        }
        return ExitCode::SUCCESS;
    }

    if let Some(module_key) = &cli.gen_id_blob {
        match generate_id_blob(module_key, cli.id_serial, None) {
            Ok(blob) => {
                if cli.json {
                    match serde_json::to_string_pretty(&blob) {
                        Ok(s) => println!("{s}"),
                        Err(e) => {
                            eprintln!("rwc-pilot: failed to serialize ID blob: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    println!(
                        "DS28E07 EEPROM blob ({} B) for {} ({}, PID {}, serial {}, CRC-16 {}, verified={}):\n{}",
                        blob.image_len,
                        blob.module_key,
                        blob.model,
                        blob.product_id_hex,
                        blob.serial,
                        blob.identity_crc16_hex,
                        blob.roundtrip_verified,
                        blob.image_hex
                    );
                }
                return ExitCode::SUCCESS;
            }
            Err(e) => {
                eprintln!("rwc-pilot: --gen-id-blob failed: {e}");
                return ExitCode::FAILURE;
            }
        }
    }

    if cli.sim_calibrate_bench {
        match run_sim_calibrate_bench() {
            Ok(report) => {
                if cli.json {
                    match serde_json::to_string_pretty(&report) {
                        Ok(s) => println!("{s}"),
                        Err(e) => {
                            eprintln!("rwc-pilot: failed to serialize calibrate bench report: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    print!("{}", format_calib_bench_report(&report));
                }
                return if report.success {
                    ExitCode::SUCCESS
                } else {
                    ExitCode::FAILURE
                };
            }
            Err(e) => {
                eprintln!("rwc-pilot: --sim-calibrate-bench failed: {e}");
                return ExitCode::FAILURE;
            }
        }
    }

    if let Some(pair) = &cli.setup_motors {
        if let Err(msg) = perm_mode.check_hardware_port("--setup-motors") {
            let safe = redact_secrets(&msg);
            log_cli_audit(
                cli.audit_log.as_ref(),
                perm_mode,
                "setup_motors",
                false,
                &safe,
            );
            eprintln!("rwc-pilot: {safe}");
            return ExitCode::FAILURE;
        }
        let Some((from_s, to_s)) = pair.split_once(':') else {
            eprintln!("rwc-pilot: --setup-motors expects FROM:TO (e.g. 1:2)");
            return ExitCode::FAILURE;
        };
        let (Ok(from_id), Ok(to_id)) = (from_s.parse::<u8>(), to_s.parse::<u8>()) else {
            eprintln!("rwc-pilot: --setup-motors IDs must be integers in 1..=253");
            return ExitCode::FAILURE;
        };
        let Some(dev) = &cli.feetech_port else {
            eprintln!("rwc-pilot: --setup-motors requires --feetech-port <DEV>");
            return ExitCode::FAILURE;
        };
        #[cfg(feature = "serial")]
        {
            let bus = match rwc_core::SerialFeetechBus::open(dev, cli.feetech_baud) {
                Ok(b) => b,
                Err(e) => {
                    let safe = redact_secrets(&e.to_string());
                    log_cli_audit(
                        cli.audit_log.as_ref(),
                        perm_mode,
                        "setup_motors",
                        false,
                        &safe,
                    );
                    eprintln!("rwc-pilot: failed to open Feetech port {dev}: {safe}");
                    return ExitCode::FAILURE;
                }
            };
            if robot_profile == RobotProfile::So101 && cli.so101_move_deg.is_some() {
                let target_deg = match cli.so101_move_deg.as_deref().map(parse_so101_deg6_arg) {
                    Some(Ok(q)) => q,
                    Some(Err(msg)) => {
                        eprintln!("rwc-pilot: {msg}");
                        return ExitCode::FAILURE;
                    }
                    None => [0.0; 6],
                };
                let mut live = match rwc_core::FeetechLiveController::new(
                    bus,
                    perm_mode == PermissionMode::HardwareArmed,
                    rwc_core::FeetechLiveConfig::default(),
                ) {
                    Ok(c) => c,
                    Err(e) => {
                        let safe = redact_secrets(&e.to_string());
                        log_cli_audit(
                            cli.audit_log.as_ref(),
                            perm_mode,
                            "so101_live_move",
                            false,
                            &safe,
                        );
                        eprintln!("rwc-pilot: {safe}");
                        return ExitCode::FAILURE;
                    }
                };
                let arm_receipt = match live.arm(rwc_core::ControlSource::HumanUi) {
                    Ok(r) => r,
                    Err(e) => {
                        let safe = redact_secrets(&e.to_string());
                        log_cli_audit(
                            cli.audit_log.as_ref(),
                            perm_mode,
                            "so101_live_arm",
                            false,
                            &safe,
                        );
                        eprintln!("rwc-pilot: SO-101 arm failed: {safe}");
                        return ExitCode::FAILURE;
                    }
                };
                let move_rep =
                    match live.move_joints_deg(rwc_core::ControlSource::HumanUi, target_deg) {
                        Ok(m) => m,
                        Err(e) => {
                            let _ = live.emergency_stop("so101_move_error");
                            let safe = redact_secrets(&e.to_string());
                            log_cli_audit(
                                cli.audit_log.as_ref(),
                                perm_mode,
                                "so101_live_move",
                                false,
                                &safe,
                            );
                            eprintln!("rwc-pilot: SO-101 move failed (E-STOP sent): {safe}");
                            return ExitCode::FAILURE;
                        }
                    };
                let trial = if let Some(out_p) = &cli.so101_trial_out {
                    match live.write_organ_trial_json(
                        out_p,
                        1,
                        rwc_core::OrganTrialOutcome::Pass,
                        Vec::new(),
                    ) {
                        Ok(t) => t,
                        Err(e) => {
                            let _ = live.emergency_stop("so101_trial_write_error");
                            eprintln!("rwc-pilot: failed to write trial JSON: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    live.build_organ_trial(1, rwc_core::OrganTrialOutcome::Pass, Vec::new())
                };
                let lerobot_summary = if let Some(lr_dir) = &cli.so101_lerobot_out {
                    let (states, actions) = live.recorded_trajectory();
                    match rwc_brain::export_so101_lerobot_v3(
                        lr_dir,
                        states,
                        actions,
                        live.config().control_hz,
                    ) {
                        Ok(s) => Some(s),
                        Err(e) => {
                            let _ = live.emergency_stop("so101_lerobot_export_error");
                            eprintln!("rwc-pilot: failed to export SO-101 LeRobot v3.0: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    None
                };
                let estop_ok = live
                    .emergency_stop("so101_live_trial_complete")
                    .unwrap_or(false);
                log_cli_audit(
                    cli.audit_log.as_ref(),
                    perm_mode,
                    "so101_live_move",
                    true,
                    &format!(
                        "port={dev} steps={} estop_disarmed={estop_ok}",
                        move_rep.steps_executed
                    ),
                );
                if let Ok(s) = serde_json::to_string_pretty(&json!({
                    "profile": robot_profile.as_str(),
                    "robot": robot_profile.display_name(),
                    "port": dev,
                    "baud": cli.feetech_baud,
                    "mode": perm_mode.as_str(),
                    "arm": arm_receipt,
                    "move": move_rep,
                    "trial": trial,
                    "lerobot_v3": lerobot_summary,
                    "estop_disarmed": estop_ok
                })) {
                    println!("{s}");
                }
                return ExitCode::SUCCESS;
            }
            let mut drv = rwc_core::FeetechDriver::new(bus);
            match rwc_core::setup_motor_ids(&mut drv, &[(from_id, to_id)], 0) {
                Ok(rep) => {
                    log_cli_audit(
                        cli.audit_log.as_ref(),
                        perm_mode,
                        "setup_motors",
                        rep.all_verified,
                        &format!("port={dev} {from_id}->{to_id}"),
                    );
                    if let Ok(s) = serde_json::to_string_pretty(&rep) {
                        println!("{s}");
                    }
                    return if rep.all_verified {
                        ExitCode::SUCCESS
                    } else {
                        ExitCode::FAILURE
                    };
                }
                Err(e) => {
                    let safe = redact_secrets(&e.to_string());
                    log_cli_audit(
                        cli.audit_log.as_ref(),
                        perm_mode,
                        "setup_motors",
                        false,
                        &safe,
                    );
                    eprintln!("rwc-pilot: --setup-motors failed: {safe}");
                    return ExitCode::FAILURE;
                }
            }
        }
        #[cfg(not(feature = "serial"))]
        {
            let _ = (from_id, to_id, dev);
            eprintln!("rwc-pilot: --setup-motors requires rebuilding with `--features serial`");
            return ExitCode::FAILURE;
        }
    }

    if cli.sim_feetech_bench {
        let report = run_sim_feetech_bench();
        if cli.json {
            println!(
                "{}",
                serde_json::to_string_pretty(&report).expect("serialize feetech bench report")
            );
        } else {
            print!("{}", format_feetech_bench_report(&report));
        }
        return if report.success {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        };
    }

    if let Some(dev) = &cli.feetech_port {
        if let Err(msg) = perm_mode.check_hardware_port("--feetech-port") {
            let safe = redact_secrets(&msg);
            log_cli_audit(
                cli.audit_log.as_ref(),
                perm_mode,
                "feetech_port",
                false,
                &safe,
            );
            eprintln!("rwc-pilot: {safe}");
            return ExitCode::FAILURE;
        }
        let parsed_so101_move = if robot_profile == RobotProfile::So101 {
            match cli.so101_move_deg.as_deref().map(parse_so101_deg6_arg) {
                Some(Ok(q)) => Some(q),
                Some(Err(msg)) => {
                    eprintln!("rwc-pilot: {msg}");
                    return ExitCode::FAILURE;
                }
                None => None,
            }
        } else {
            None
        };
        #[cfg(feature = "serial")]
        {
            let bus = match rwc_core::SerialFeetechBus::open(dev, cli.feetech_baud) {
                Ok(b) => b,
                Err(e) => {
                    let safe = redact_secrets(&e.to_string());
                    log_cli_audit(
                        cli.audit_log.as_ref(),
                        perm_mode,
                        "feetech_port",
                        false,
                        &safe,
                    );
                    eprintln!("rwc-pilot: failed to open Feetech port {dev}: {safe}");
                    return ExitCode::FAILURE;
                }
            };
            if let Some(target_deg) = parsed_so101_move {
                let mut live = match rwc_core::FeetechLiveController::new(
                    bus,
                    perm_mode == PermissionMode::HardwareArmed,
                    rwc_core::FeetechLiveConfig::default(),
                ) {
                    Ok(c) => c,
                    Err(e) => {
                        let safe = redact_secrets(&e.to_string());
                        log_cli_audit(
                            cli.audit_log.as_ref(),
                            perm_mode,
                            "so101_live_move",
                            false,
                            &safe,
                        );
                        eprintln!("rwc-pilot: {safe}");
                        return ExitCode::FAILURE;
                    }
                };
                let arm_receipt = match live.arm(rwc_core::ControlSource::HumanUi) {
                    Ok(r) => r,
                    Err(e) => {
                        let safe = redact_secrets(&e.to_string());
                        log_cli_audit(
                            cli.audit_log.as_ref(),
                            perm_mode,
                            "so101_live_arm",
                            false,
                            &safe,
                        );
                        eprintln!("rwc-pilot: SO-101 arm failed: {safe}");
                        return ExitCode::FAILURE;
                    }
                };
                let move_rep =
                    match live.move_joints_deg(rwc_core::ControlSource::HumanUi, target_deg) {
                        Ok(m) => m,
                        Err(e) => {
                            let _ = live.emergency_stop("so101_move_error");
                            let safe = redact_secrets(&e.to_string());
                            log_cli_audit(
                                cli.audit_log.as_ref(),
                                perm_mode,
                                "so101_live_move",
                                false,
                                &safe,
                            );
                            eprintln!("rwc-pilot: SO-101 move failed (E-STOP sent): {safe}");
                            return ExitCode::FAILURE;
                        }
                    };
                let trial = if let Some(out_p) = &cli.so101_trial_out {
                    match live.write_organ_trial_json(
                        out_p,
                        1,
                        rwc_core::OrganTrialOutcome::Pass,
                        Vec::new(),
                    ) {
                        Ok(t) => t,
                        Err(e) => {
                            let _ = live.emergency_stop("so101_trial_write_error");
                            eprintln!("rwc-pilot: failed to write trial JSON: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    live.build_organ_trial(1, rwc_core::OrganTrialOutcome::Pass, Vec::new())
                };
                let lerobot_summary = if let Some(lr_dir) = &cli.so101_lerobot_out {
                    let (states, actions) = live.recorded_trajectory();
                    match rwc_brain::export_so101_lerobot_v3(
                        lr_dir,
                        states,
                        actions,
                        live.config().control_hz,
                    ) {
                        Ok(s) => Some(s),
                        Err(e) => {
                            let _ = live.emergency_stop("so101_lerobot_export_error");
                            eprintln!("rwc-pilot: failed to export SO-101 LeRobot v3.0: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    None
                };
                let estop_ok = live
                    .emergency_stop("so101_live_trial_complete")
                    .unwrap_or(false);
                log_cli_audit(
                    cli.audit_log.as_ref(),
                    perm_mode,
                    "so101_live_move",
                    true,
                    &format!(
                        "port={dev} steps={} estop_disarmed={estop_ok}",
                        move_rep.steps_executed
                    ),
                );
                if let Ok(s) = serde_json::to_string_pretty(&json!({
                    "profile": robot_profile.as_str(),
                    "robot": robot_profile.display_name(),
                    "port": dev,
                    "baud": cli.feetech_baud,
                    "mode": perm_mode.as_str(),
                    "arm": arm_receipt,
                    "move": move_rep,
                    "trial": trial,
                    "lerobot_v3": lerobot_summary,
                    "estop_disarmed": estop_ok
                })) {
                    println!("{s}");
                }
                return ExitCode::SUCCESS;
            }
            let mut drv = rwc_core::FeetechDriver::new(bus);
            let ids: Vec<u8> = (1..=16).collect();
            match drv.scan(&ids) {
                Ok(found) => {
                    let mut telemetry = Vec::new();
                    for &id in &found {
                        if let Ok(t) = drv.read_telemetry(id) {
                            telemetry.push(t);
                        }
                    }
                    log_cli_audit(
                        cli.audit_log.as_ref(),
                        perm_mode,
                        "feetech_scan",
                        true,
                        &format!("port={dev} found={found:?}"),
                    );
                    println!(
                        "{}",
                        serde_json::to_string_pretty(&json!({
                            "port": dev,
                            "baud": cli.feetech_baud,
                            "mode": perm_mode.as_str(),
                            "scanned_ids": found,
                            "telemetry": telemetry,
                            "note": "read-only bus discovery; torque was not energized"
                        }))
                        .expect("serialize feetech scan")
                    );
                    return ExitCode::SUCCESS;
                }
                Err(e) => {
                    let safe = redact_secrets(&e.to_string());
                    log_cli_audit(
                        cli.audit_log.as_ref(),
                        perm_mode,
                        "feetech_scan",
                        false,
                        &safe,
                    );
                    eprintln!("rwc-pilot: Feetech scan failed: {safe}");
                    return ExitCode::FAILURE;
                }
            }
        }
        #[cfg(not(feature = "serial"))]
        {
            let _ = parsed_so101_move;
            let msg = format!(
                "Feetech serial backend for '{dev}' is disabled; rebuild with `--features serial`"
            );
            log_cli_audit(
                cli.audit_log.as_ref(),
                perm_mode,
                "feetech_port",
                false,
                &msg,
            );
            eprintln!("rwc-pilot: {msg}");
            return ExitCode::FAILURE;
        }
    }

    if cli.check_brain_gate {
        print_brain_gate(&cli);
        return ExitCode::SUCCESS;
    }

    if let Some(out_dir) = &cli.export_lerobot {
        let cfg = LeRobotExportConfig {
            out_dir: out_dir.clone(),
            episodes: cli.episodes,
            fps: cli.fps,
            sim_hz: cli.hz,
            with_frames: cli.with_frames,
            version: cli.lerobot_version.into(),
        };
        match export_lerobot_dataset(&cfg) {
            Ok(report) => {
                if cli.json {
                    println!(
                        "{}",
                        serde_json::to_string_pretty(&report).expect("serialize lerobot report")
                    );
                } else {
                    print!("{}", format_lerobot_report(&report));
                }
                return if report.all_episodes_succeeded {
                    ExitCode::SUCCESS
                } else {
                    ExitCode::FAILURE
                };
            }
            Err(e) => {
                eprintln!("rwc-pilot: LeRobot export failed: {e}");
                return ExitCode::FAILURE;
            }
        }
    }

    if cli.sim_openpi_loopback {
        let _proto: PolicyProtocol = cli.policy_protocol.into();
        let report = run_openpi_loopback_smoke();
        if cli.json {
            match serde_json::to_string_pretty(&report) {
                Ok(s) => println!("{s}"),
                Err(e) => {
                    eprintln!("rwc-pilot: failed to serialize OpenPI loopback report: {e}");
                    return ExitCode::FAILURE;
                }
            }
        } else {
            print!("{}", format_openpi_loopback_report(&report));
        }
        return if report.success {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        };
    }

    if cli.sim_policy_loopback {
        let _ = (&cli.policy_url, cli.policy_timeout_ms, cli.policy_protocol);
        let report = run_policy_loopback_smoke();
        if cli.json {
            match serde_json::to_string_pretty(&report) {
                Ok(s) => println!("{s}"),
                Err(e) => {
                    eprintln!("rwc-pilot: failed to serialize policy loopback report: {e}");
                    return ExitCode::FAILURE;
                }
            }
        } else {
            print!("{}", format_policy_loopback_report(&report));
        }
        return if report.success {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        };
    }

    if cli.sim_bridge_loopback {
        match run_bridge_loopback_smoke(cli.bridge_timeout_ms) {
            Ok(report) => {
                if cli.json {
                    match serde_json::to_string_pretty(&report) {
                        Ok(s) => println!("{s}"),
                        Err(e) => {
                            eprintln!("rwc-pilot: failed to serialize bridge loopback report: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    print!("{}", format_bridge_loopback_report(&report));
                }
                return if report.success {
                    ExitCode::SUCCESS
                } else {
                    ExitCode::FAILURE
                };
            }
            Err(e) => {
                eprintln!("rwc-pilot: sim bridge loopback failed: {e}");
                return ExitCode::FAILURE;
            }
        }
    }

    if let Some(rec_path) = &cli.inspect_rwcrec {
        let replayer = match BinaryReplayer::open(rec_path) {
            Ok(r) => r,
            Err(e) => {
                eprintln!(
                    "rwc-pilot: failed to verify .rwcrec {}: {e}",
                    rec_path.display()
                );
                return ExitCode::FAILURE;
            }
        };
        let mut summary = replayer.inspect(Some(rec_path));
        if let Some(out_jsonl) = &cli.export_jsonl {
            match replayer.export_ndjson(out_jsonl) {
                Ok(lines) => {
                    summary.exported_jsonl_path = Some(out_jsonl.display().to_string());
                    summary.exported_jsonl_lines = Some(lines);
                }
                Err(e) => {
                    eprintln!(
                        "rwc-pilot: failed to export NDJSON {}: {e}",
                        out_jsonl.display()
                    );
                    return ExitCode::FAILURE;
                }
            }
        }
        if cli.json {
            match serde_json::to_string_pretty(&summary) {
                Ok(s) => println!("{s}"),
                Err(e) => {
                    eprintln!("rwc-pilot: failed to serialize rwcrec summary: {e}");
                    return ExitCode::FAILURE;
                }
            }
        } else {
            print!("{}", format_rwcrec_inspect_summary(&summary));
        }
        return ExitCode::SUCCESS;
    }

    if cli.sim_mcap_check {
        match run_sim_mcap_check(cli.hz) {
            Ok(report) => {
                if cli.json {
                    match serde_json::to_string_pretty(&report) {
                        Ok(s) => println!("{s}"),
                        Err(e) => {
                            eprintln!("rwc-pilot: failed to serialize sim-mcap-check report: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    print!("{}", format_sim_mcap_check_report(&report));
                }
                return if report.success {
                    ExitCode::SUCCESS
                } else {
                    ExitCode::FAILURE
                };
            }
            Err(e) => {
                eprintln!("rwc-pilot: sim mcap check failed: {e}");
                return ExitCode::FAILURE;
            }
        }
    }

    if let Some(out_mcap) = &cli.export_mcap {
        let mut cam = SimCameraSource::new();
        let mut sim_ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            cli.hz,
        );
        let sample_jpeg = sim_ctrl
            .connect()
            .ok()
            .and_then(|()| cam.capture(&sim_ctrl.snapshot()).ok())
            .map(|f| f.jpeg);
        match export_sim_mcap(out_mcap, cli.hz, sample_jpeg.as_deref()) {
            Ok(report) => {
                if cli.json {
                    match serde_json::to_string_pretty(&report) {
                        Ok(s) => println!("{s}"),
                        Err(e) => {
                            eprintln!("rwc-pilot: failed to serialize mcap export report: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    print!("{}", format_mcap_export_report(&report));
                }
                return ExitCode::SUCCESS;
            }
            Err(e) => {
                eprintln!("rwc-pilot: --export-mcap failed: {e}");
                return ExitCode::FAILURE;
            }
        }
    }

    if let Some(in_rec) = &cli.rwcrec_to_mcap {
        let Some(out_mcap) = &cli.out else {
            eprintln!("rwc-pilot: --rwcrec-to-mcap requires --out <OUT.mcap>");
            return ExitCode::FAILURE;
        };
        match rwcrec_to_mcap(in_rec, out_mcap) {
            Ok(report) => {
                if cli.json {
                    match serde_json::to_string_pretty(&report) {
                        Ok(s) => println!("{s}"),
                        Err(e) => {
                            eprintln!("rwc-pilot: failed to serialize rwcrec-to-mcap report: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    print!("{}", format_mcap_export_report(&report));
                }
                return ExitCode::SUCCESS;
            }
            Err(e) => {
                eprintln!("rwc-pilot: --rwcrec-to-mcap failed: {e}");
                return ExitCode::FAILURE;
            }
        }
    }

    if cli.sim_so101_bench {
        let report = run_sim_so101_bench_with_trial(cli.hz, cli.so101_trial_out.as_deref());
        if cli.json {
            match serde_json::to_string_pretty(&report) {
                Ok(s) => println!("{s}"),
                Err(e) => {
                    eprintln!("rwc-pilot: failed to serialize SO-101 bench report: {e}");
                    return ExitCode::FAILURE;
                }
            }
        } else {
            print!("{}", format_so101_bench_report(&report));
        }
        return if report.success {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        };
    }

    if cli.sim_safety_bench {
        let report = run_sim_safety_bench();
        if cli.json {
            match serde_json::to_string_pretty(&report) {
                Ok(s) => println!("{s}"),
                Err(e) => {
                    eprintln!("rwc-pilot: failed to serialize safety bench report: {e}");
                    return ExitCode::FAILURE;
                }
            }
        } else {
            print!("{}", format_safety_bench_report(&report));
        }
        return if report.success {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        };
    }

    if cli.sim_replay_check {
        match run_sim_replay_check_with_output(cli.hz, cli.write_rwcrec.as_deref()) {
            Ok(report) => {
                if cli.json {
                    match serde_json::to_string_pretty(&report) {
                        Ok(s) => println!("{s}"),
                        Err(e) => {
                            eprintln!("rwc-pilot: failed to serialize replay report: {e}");
                            return ExitCode::FAILURE;
                        }
                    }
                } else {
                    print!("{}", format_replay_check_report(&report));
                }
                return if report.success {
                    ExitCode::SUCCESS
                } else {
                    ExitCode::FAILURE
                };
            }
            Err(e) => {
                eprintln!("rwc-pilot: sim replay check failed: {e}");
                return ExitCode::FAILURE;
            }
        }
    }

    if cli.sim_brain_loopback {
        let report = run_brain_loopback_smoke();
        if cli.json {
            println!(
                "{}",
                serde_json::to_string_pretty(&report).expect("serialize brain loopback report")
            );
        } else {
            print!("{}", format_brain_loopback_report(&report));
        }
        return if report.success {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        };
    }

    if cli.sim_demo_pick {
        let report = run_sim_demo_pick(cli.hz);
        if cli.json {
            println!(
                "{}",
                serde_json::to_string_pretty(&report).expect("serialize demo pick report")
            );
        } else {
            print!("{}", format_demo_pick_report(&report));
        }
        return if report.success {
            ExitCode::SUCCESS
        } else {
            ExitCode::FAILURE
        };
    }

    if cli.bench {
        let report = run_benchmark(cli.ticks, cli.paced_ticks, cli.wire_ops, cli.hz);
        if cli.json {
            println!(
                "{}",
                serde_json::to_string_pretty(&report).expect("serialize benchmark")
            );
        } else {
            print!("{}", format_report(&report));
        }
        return ExitCode::SUCCESS;
    }

    let _external_camera = if let Some(spec) = &cli.camera {
        match FfmpegCameraSource::spawn(spec) {
            Ok(cam) => Some(cam),
            Err(e) => {
                eprintln!("rwc-pilot: camera '{spec}' unavailable: {e}");
                return ExitCode::FAILURE;
            }
        }
    } else {
        None
    };

    let transport = match build_transport(&cli, perm_mode) {
        Ok(t) => t,
        Err(msg) => {
            let safe = redact_secrets(&msg);
            log_cli_audit(
                cli.audit_log.as_ref(),
                perm_mode,
                "open_transport",
                false,
                &safe,
            );
            eprintln!("rwc-pilot: {safe}");
            return ExitCode::FAILURE;
        }
    };

    let controller = Controller::new(transport, SafetyLimits::default(), cli.hz);
    let runtime = match PilotRuntime::spawn(controller) {
        Ok(rt) => rt,
        Err(e) => {
            eprintln!("rwc-pilot: startup failed: {e}");
            return ExitCode::FAILURE;
        }
    };
    let handle = runtime.handle();
    let initial_brain: BrainKind = if cli.mcp {
        BrainKind::Mcp
    } else {
        cli.brain.into()
    };
    handle.call(ControlCommand::SetBrain {
        kind: initial_brain,
    });
    if let Some(path) = &cli.record {
        let out = handle.call(ControlCommand::StartRecording { path: path.clone() });
        if !out.ok {
            eprintln!("rwc-pilot: recording warning: {}", out.message);
        }
    }
    if cli.arm {
        if let Err(msg) = perm_mode.check_mutation("arm", handle.snapshot().simulation) {
            let safe = redact_secrets(&msg);
            log_cli_audit(cli.audit_log.as_ref(), perm_mode, "arm", false, &safe);
            eprintln!("rwc-pilot: arm blocked: {safe}");
        } else {
            let out = handle.call(ControlCommand::Arm);
            if !out.ok {
                eprintln!("rwc-pilot: arm rejected: {}", redact_secrets(&out.message));
            }
        }
    }

    if cli.mcp {
        let mut server = match McpServer::try_new(
            handle.clone(),
            McpConfig {
                read_only: perm_mode == PermissionMode::ReadOnly,
                mode: perm_mode,
                profile: robot_profile,
                audit_log: cli.audit_log.clone(),
                ..McpConfig::default()
            },
        ) {
            Ok(s) => s,
            Err(e) => {
                eprintln!(
                    "rwc-pilot: failed to open audit log: {}",
                    redact_secrets(&e.to_string())
                );
                return ExitCode::FAILURE;
            }
        };
        let stdin = io::stdin();
        let stdout = io::stdout();
        if let Err(e) = server.serve(stdin.lock(), stdout.lock()) {
            eprintln!(
                "rwc-pilot: MCP server error: {}",
                redact_secrets(&e.to_string())
            );
            return ExitCode::FAILURE;
        }
        return ExitCode::SUCCESS;
    }

    if let Some(bind_addr) = &cli.bridge_udp {
        let telemetry_peer = match &cli.bridge_peer {
            Some(raw) => match raw.parse::<SocketAddr>() {
                Ok(addr) => Some(addr),
                Err(e) => {
                    eprintln!("rwc-pilot: invalid --bridge-peer '{raw}': {e}");
                    return ExitCode::FAILURE;
                }
            },
            None => None,
        };
        let hz = cli.bridge_hz.clamp(1, 200);
        let cfg = UdpBridgeConfig {
            bind_addr: bind_addr.clone(),
            telemetry_peer,
            mode: perm_mode,
            bridge_timeout_ms: cli.bridge_timeout_ms,
            telemetry_hz: hz,
            audit_log: cli.audit_log.clone(),
        };
        let mut bridge = match UdpBridgeServer::bind(cfg) {
            Ok(b) => b,
            Err(e) => {
                eprintln!(
                    "rwc-pilot: failed to start UDP bridge on '{bind_addr}': {}",
                    redact_secrets(&e.to_string())
                );
                return ExitCode::FAILURE;
            }
        };
        let mut exec = handle.clone();
        let start = Instant::now();
        let limit = cli.smoke_ms.map(Duration::from_millis);
        let telem_period = Duration::from_micros(1_000_000 / u64::from(hz));
        let mut next_telem = Instant::now();
        eprintln!(
            "rwc-pilot UDP bridge listening on {} (mode={}, timeout={}ms, telemetry={}Hz, simulation={}; Ctrl-C to exit)",
            bridge.local_addr(),
            perm_mode.as_str(),
            cli.bridge_timeout_ms,
            hz,
            exec.snapshot().simulation
        );
        loop {
            let now = Instant::now();
            if let Err(e) = bridge.poll_incoming(&mut exec, now) {
                eprintln!("rwc-pilot: UDP bridge receive error: {e}");
                return ExitCode::FAILURE;
            }
            bridge.poll_deadman(&mut exec, now);
            if now >= next_telem {
                if let Err(e) = bridge.send_telemetry(&exec) {
                    eprintln!("rwc-pilot: UDP bridge telemetry error: {e}");
                }
                next_telem = now + telem_period;
            }
            if let Some(why) = exec.snapshot().link_error {
                eprintln!("rwc-pilot: {why}");
                return ExitCode::FAILURE;
            }
            if let Some(lim) = limit {
                if start.elapsed() >= lim {
                    break;
                }
            }
            std::thread::sleep(Duration::from_millis(5));
        }
        return ExitCode::SUCCESS;
    }

    if let Some(bind_addr) = &cli.foxglove_ws {
        let snap0 = handle.snapshot();
        let mut fg = match FoxgloveWsServer::bind(bind_addr, snap0.simulation) {
            Ok(s) => s,
            Err(e) => {
                eprintln!("rwc-pilot: failed to start foxglove.sdk.v1 WS on '{bind_addr}': {e}");
                return ExitCode::FAILURE;
            }
        };
        let mut cam = SimCameraSource::new();
        let start = Instant::now();
        let limit = cli.smoke_ms.map(Duration::from_millis);
        let period = Duration::from_micros(1_000_000 / u64::from(DEFAULT_FOXGLOVE_HZ));
        let mut next_pub = Instant::now();
        eprintln!(
            "rwc-pilot foxglove.sdk.v1 WS listening on ws://{} (strictly read-only, {} Hz, simulation={}; Ctrl-C to exit)",
            fg.local_addr(),
            DEFAULT_FOXGLOVE_HZ,
            snap0.simulation
        );
        loop {
            fg.poll();
            let now = Instant::now();
            if now >= next_pub {
                let snap = handle.snapshot();
                let jpeg = cam.capture(&snap).ok().map(|f| f.jpeg);
                let _ = fg.broadcast_snapshot(&snap, jpeg.as_deref(), None);
                if let Some(why) = snap.link_error {
                    eprintln!("rwc-pilot: {why}");
                    return ExitCode::FAILURE;
                }
                next_pub = now + period;
            }
            if let Some(lim) = limit {
                if start.elapsed() >= lim {
                    break;
                }
            }
            std::thread::sleep(Duration::from_millis(5));
        }
        return ExitCode::SUCCESS;
    }

    #[cfg(feature = "gui")]
    if !cli.headless {
        let opts = gui::GuiConfig {
            profile: robot_profile,
            allow_paid_api: cli.allow_paid_api,
            smoke_ms: cli.smoke_ms,
        };
        return match gui::run_gui(handle, opts) {
            Ok(()) => ExitCode::SUCCESS,
            Err(e) => {
                eprintln!("rwc-pilot: GUI error: {e}");
                ExitCode::FAILURE
            }
        };
    }

    // Headless telemetry loop.
    let start = Instant::now();
    let limit = cli.smoke_ms.map(Duration::from_millis);
    eprintln!(
        "rwc-pilot headless running ({} Hz, profile={} [{}], mode={}, simulation={}; Ctrl-C to exit)",
        cli.hz.clamp(50, 1000),
        robot_profile.as_str(),
        robot_profile.display_name(),
        initial_brain.label(),
        handle.snapshot().simulation
    );
    loop {
        std::thread::sleep(Duration::from_millis(250));
        let snap = handle.snapshot();
        println!(
            "{}",
            rwc_brain::format_status_ribbon_for_profile(
                robot_profile,
                &snap,
                rwc_core::Side::Right,
                20.0
            )
        );
        if let Some(why) = &snap.link_error {
            eprintln!("rwc-pilot: {why}");
            return ExitCode::FAILURE;
        }
        if let Some(lim) = limit {
            if start.elapsed() >= lim {
                break;
            }
        }
    }
    ExitCode::SUCCESS
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cli_parses_headless_mcp_and_bench_flags() {
        let cli = Cli::try_parse_from([
            "rwc-pilot",
            "--headless",
            "--sim",
            "--mcp",
            "--read-only",
            "--hz",
            "250",
        ])
        .unwrap();
        assert!(cli.headless && cli.sim && cli.mcp && cli.read_only);
        assert_eq!(cli.hz, 250);
        assert!(!cli.allow_paid_api);

        let bench =
            Cli::try_parse_from(["rwc-pilot", "--bench", "--ticks", "100", "--json"]).unwrap();
        assert!(bench.bench && bench.json);
        assert_eq!(bench.ticks, 100);

        let demo = Cli::try_parse_from(["rwc-pilot", "--sim-demo-pick", "--json"]).unwrap();
        assert!(demo.sim_demo_pick && demo.json);
        assert_eq!(demo.hz, DEFAULT_HZ);

        let lb = Cli::try_parse_from([
            "rwc-pilot",
            "--sim-brain-loopback",
            "--camera",
            "avfoundation:0",
        ])
        .unwrap();
        assert!(lb.sim_brain_loopback);
        assert_eq!(lb.camera.as_deref(), Some("avfoundation:0"));

        let lr = Cli::try_parse_from([
            "rwc-pilot",
            "--export-lerobot",
            "out_ds",
            "--episodes",
            "4",
            "--fps",
            "25",
            "--with-frames",
            "--json",
        ])
        .unwrap();
        assert_eq!(lr.export_lerobot, Some(PathBuf::from("out_ds")));
        assert_eq!(lr.episodes, 4);
        assert_eq!(lr.fps, 25);
        assert!(lr.with_frames && lr.json);
        assert_eq!(lr.lerobot_version, LeRobotVersionArg::V3);

        let lr2 = Cli::try_parse_from([
            "rwc-pilot",
            "--export-lerobot",
            "out_v2",
            "--lerobot-version",
            "v2",
        ])
        .unwrap();
        assert_eq!(lr2.lerobot_version, LeRobotVersionArg::V2);

        let pol = Cli::try_parse_from([
            "rwc-pilot",
            "--sim-policy-loopback",
            "--sim-openpi-loopback",
            "--policy-protocol",
            "openpi-ws",
            "--json",
            "--policy-url",
            "http://127.0.0.1:9000/predict",
            "--policy-timeout-ms",
            "300",
        ])
        .unwrap();
        assert!(pol.sim_policy_loopback && pol.sim_openpi_loopback && pol.json);
        assert_eq!(
            PolicyProtocol::from(pol.policy_protocol),
            PolicyProtocol::OpenPiWs
        );
        assert_eq!(pol.policy_url, "http://127.0.0.1:9000/predict");
        assert_eq!(pol.policy_timeout_ms, 300);

        let doc = Cli::try_parse_from([
            "rwc-pilot",
            "--doctor",
            "--json",
            "--mode",
            "read-only",
            "--audit-log",
            "audit.jsonl",
        ])
        .unwrap();
        assert!(doc.doctor && doc.json);
        assert_eq!(effective_permission_mode(&doc), PermissionMode::ReadOnly);
        assert_eq!(doc.audit_log, Some(PathBuf::from("audit.jsonl")));

        let fb = Cli::try_parse_from([
            "rwc-pilot",
            "--sim-feetech-bench",
            "--json",
            "--feetech-baud",
            "1000000",
        ])
        .unwrap();
        assert!(fb.sim_feetech_bench && fb.json);
        assert_eq!(fb.feetech_baud, 1_000_000);

        let hw = Cli::try_parse_from([
            "rwc-pilot",
            "--mode",
            "hardware-armed",
            "--feetech-port",
            "/dev/ttyUSB0",
        ])
        .unwrap();
        assert_eq!(
            effective_permission_mode(&hw),
            PermissionMode::HardwareArmed
        );
        assert_eq!(hw.feetech_port.as_deref(), Some("/dev/ttyUSB0"));

        let cal = Cli::try_parse_from([
            "rwc-pilot",
            "--sim-calibrate-bench",
            "--json",
            "--gen-id-blob",
            "hand-p1",
            "--id-serial",
            "77",
            "--find-port",
        ])
        .unwrap();
        assert!(cal.sim_calibrate_bench && cal.json && cal.find_port);
        assert_eq!(cal.gen_id_blob.as_deref(), Some("hand-p1"));
        assert_eq!(cal.id_serial, 77);

        let rep = Cli::try_parse_from([
            "rwc-pilot",
            "--sim-replay-check",
            "--write-rwcrec",
            "out.rwcrec",
            "--json",
        ])
        .unwrap();
        assert!(rep.sim_replay_check && rep.json);
        assert_eq!(rep.write_rwcrec, Some(PathBuf::from("out.rwcrec")));

        let insp = Cli::try_parse_from([
            "rwc-pilot",
            "--inspect-rwcrec",
            "out.rwcrec",
            "--export-jsonl",
            "out.jsonl",
            "--json",
        ])
        .unwrap();
        assert_eq!(insp.inspect_rwcrec, Some(PathBuf::from("out.rwcrec")));
        assert_eq!(insp.export_jsonl, Some(PathBuf::from("out.jsonl")));
        assert!(insp.json);

        let br = Cli::try_parse_from([
            "rwc-pilot",
            "--headless",
            "--sim",
            "--bridge-udp",
            "127.0.0.1:9450",
            "--bridge-peer",
            "127.0.0.1:9451",
            "--bridge-timeout-ms",
            "180",
            "--bridge-hz",
            "40",
            "--sim-bridge-loopback",
        ])
        .unwrap();
        assert_eq!(br.bridge_udp.as_deref(), Some("127.0.0.1:9450"));
        assert_eq!(br.bridge_peer.as_deref(), Some("127.0.0.1:9451"));
        assert_eq!(br.bridge_timeout_ms, 180);
        assert_eq!(br.bridge_hz, 40);
        assert!(br.sim_bridge_loopback);

        let mcap = Cli::try_parse_from([
            "rwc-pilot",
            "--sim-mcap-check",
            "--export-mcap",
            "out.mcap",
            "--rwcrec-to-mcap",
            "in.rwcrec",
            "--out",
            "conv.mcap",
            "--foxglove-ws",
            "127.0.0.1:8765",
        ])
        .unwrap();
        assert!(mcap.sim_mcap_check);
        assert_eq!(mcap.export_mcap, Some(PathBuf::from("out.mcap")));
        assert_eq!(mcap.rwcrec_to_mcap, Some(PathBuf::from("in.rwcrec")));
        assert_eq!(mcap.out, Some(PathBuf::from("conv.mcap")));
        assert_eq!(mcap.foxglove_ws.as_deref(), Some("127.0.0.1:8765"));

        let fg_default = Cli::try_parse_from(["rwc-pilot", "--foxglove-ws"]).unwrap();
        assert_eq!(
            fg_default.foxglove_ws.as_deref(),
            Some(DEFAULT_FOXGLOVE_WS_BIND)
        );

        let sb = Cli::try_parse_from(["rwc-pilot", "--sim-safety-bench", "--json"]).unwrap();
        assert!(sb.sim_safety_bench && sb.json);
        assert_eq!(RobotProfile::from(sb.profile), RobotProfile::H1a);

        let so = Cli::try_parse_from([
            "rwc-pilot",
            "--profile",
            "so101",
            "--sim-so101-bench",
            "--so101-trial-out",
            "trial.json",
            "--so101-move-deg",
            "10,-12,14,-6,4,25",
            "--so101-lerobot-out",
            "so101_ds",
            "--json",
        ])
        .unwrap();
        assert_eq!(RobotProfile::from(so.profile), RobotProfile::So101);
        assert!(so.sim_so101_bench && so.json);
        assert_eq!(so.so101_trial_out, Some(PathBuf::from("trial.json")));
        assert_eq!(so.so101_move_deg.as_deref(), Some("10,-12,14,-6,4,25"));
        assert_eq!(so.so101_lerobot_out, Some(PathBuf::from("so101_ds")));
        assert_eq!(
            parse_so101_deg6_arg("10,-12,14,-6,4,25").unwrap(),
            [10.0, -12.0, 14.0, -6.0, 4.0, 25.0]
        );
        assert!(parse_so101_deg6_arg("1,2,3").is_err());

        let sw_bench = Cli::try_parse_from([
            "rwc-pilot",
            "swarm",
            "bench",
            "--all",
            "--mcap",
            "smoke.mcap",
            "--json",
        ])
        .unwrap();
        assert!(matches!(sw_bench.command, Some(Commands::Swarm(_))));

        let sw_mcp = Cli::try_parse_from([
            "rwc-pilot",
            "swarm",
            "mcp",
            "--permission",
            "read-only",
            "--audit-log",
            "swarm_audit.jsonl",
        ])
        .unwrap();
        let sw_mcp_global = effective_permission_mode(&sw_mcp);
        match sw_mcp.command {
            Some(Commands::Swarm(sc)) => match sc.action {
                swarm::SwarmSubcommand::Mcp(m) => {
                    assert_eq!(
                        swarm::resolve_swarm_mcp_permission(sw_mcp_global, m.permission).unwrap(),
                        PermissionMode::ReadOnly
                    );
                }
                swarm::SwarmSubcommand::Bench(_) => panic!("expected swarm mcp"),
            },
            None => panic!("expected swarm subcommand"),
        }

        // B01 regressions: top-level `--read-only` / `--mode read-only` must apply to `swarm mcp`,
        // and conflicting `--read-only swarm mcp --permission sim-only` must fail closed.
        for argv in [
            vec!["rwc-pilot", "--read-only", "swarm", "mcp"],
            vec!["rwc-pilot", "--mode", "read-only", "swarm", "mcp"],
        ] {
            let parsed = Cli::try_parse_from(&argv).unwrap();
            let g = effective_permission_mode(&parsed);
            assert_eq!(g, PermissionMode::ReadOnly);
            match parsed.command {
                Some(Commands::Swarm(sc)) => match sc.action {
                    swarm::SwarmSubcommand::Mcp(m) => {
                        assert_eq!(
                            swarm::resolve_swarm_mcp_permission(g, m.permission).unwrap(),
                            PermissionMode::ReadOnly,
                            "argv {argv:?} must resolve to ReadOnly"
                        );
                    }
                    swarm::SwarmSubcommand::Bench(_) => panic!("expected swarm mcp"),
                },
                None => panic!("expected swarm subcommand"),
            }
        }

        let conflict = Cli::try_parse_from([
            "rwc-pilot",
            "--read-only",
            "swarm",
            "mcp",
            "--permission",
            "sim-only",
        ])
        .unwrap();
        let conflict_g = effective_permission_mode(&conflict);
        match conflict.command {
            Some(Commands::Swarm(sc)) => match sc.action {
                swarm::SwarmSubcommand::Mcp(m) => {
                    assert!(
                        swarm::resolve_swarm_mcp_permission(conflict_g, m.permission).is_err(),
                        "expected conflict error for --read-only + --permission sim-only"
                    );
                }
                swarm::SwarmSubcommand::Bench(_) => panic!("expected swarm mcp"),
            },
            None => panic!("expected swarm subcommand"),
        }
    }
}
