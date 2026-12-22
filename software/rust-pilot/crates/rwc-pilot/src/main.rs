//! Unified `rwc-pilot` binary for RealWorldClaw RWC-H1A.
//!
//! Default build is headless (zero GUI/X11 dependencies) for Raspberry Pi 5 and Linux CI.
//! Enable the `gui` feature (`cargo build --release --features gui`) for the native desktop UI.

#![forbid(unsafe_code)]

#[cfg(feature = "gui")]
mod gui;

use std::io;
use std::path::PathBuf;
use std::process::ExitCode;
use std::time::{Duration, Instant};

use clap::{Parser, ValueEnum};
use rwc_brain::{
    export_lerobot_dataset, run_brain_loopback_smoke, BrainLoopbackReport, FfmpegCameraSource,
    GeminiLiveBackend, LeRobotExportConfig, LeRobotExportReport, McpConfig, McpServer,
    OpenAiCompatBackend, OpenAiTerraBackend, DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL,
};
use rwc_core::{
    format_report, run_benchmark, run_sim_demo_pick, BrainKind, ControlCommand, Controller,
    DemoPickReport, PilotRuntime, SafetyLimits, SimTransport, SubprocessTransport, Transport,
    DEFAULT_HZ,
};
use serde_json::json;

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

#[derive(Debug, Parser)]
#[command(
    name = "rwc-pilot",
    version,
    about = "Brain-agnostic real-time Rust control stack for RealWorldClaw RWC-H1A (host sim / protocol loopback; no physical hardware tested)."
)]
struct Cli {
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

    /// Block mutating MCP tools (still allows `get_state`, `list_ports`, and `stop_all`).
    #[arg(long)]
    read_only: bool,

    /// Run host-simulation & protocol-loopback latency benchmark and exit.
    #[arg(long)]
    bench: bool,

    /// Run a deterministic 200 Hz headless FinRay (<= 8.0 N) tabletop pick-and-place cycle in host simulation and exit 0 only if the cube settles in bin_a.
    #[arg(long)]
    sim_demo_pick: bool,

    /// Run offline 127.0.0.1 loopback proof: SimCameraSource JPEG -> FrameDiffGate -> Terra HTTP + Gemini WS -> rwc-core (zero outbound paid API calls).
    #[arg(long)]
    sim_brain_loopback: bool,

    /// Export a reproducible Hugging Face LeRobot v2 dataset of host-simulated tabletop pick-and-place rollouts into DIR and exit.
    #[arg(long, value_name = "DIR")]
    export_lerobot: Option<PathBuf>,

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

fn build_transport(cli: &Cli) -> Result<Box<dyn Transport>, String> {
    if let Some(bin) = &cli.hcore_bin {
        let t = SubprocessTransport::spawn(bin)
            .map_err(|e| format!("failed to start h-core binary {}: {e}", bin.display()))?;
        return Ok(Box::new(t));
    }
    if let Some(dev) = &cli.serial {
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

    let transport = match build_transport(&cli) {
        Ok(t) => t,
        Err(msg) => {
            eprintln!("rwc-pilot: {msg}");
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
        let out = handle.call(ControlCommand::Arm);
        if !out.ok {
            eprintln!("rwc-pilot: arm rejected: {}", out.message);
        }
    }

    if cli.mcp {
        let mut server = McpServer::new(
            handle.clone(),
            McpConfig {
                read_only: cli.read_only,
                ..McpConfig::default()
            },
        );
        let stdin = io::stdin();
        let stdout = io::stdout();
        if let Err(e) = server.serve(stdin.lock(), stdout.lock()) {
            eprintln!("rwc-pilot: MCP server error: {e}");
            return ExitCode::FAILURE;
        }
        return ExitCode::SUCCESS;
    }

    #[cfg(feature = "gui")]
    if !cli.headless {
        let opts = gui::GuiConfig {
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
        "rwc-pilot headless running ({} Hz, mode={}, simulation={}; Ctrl-C to exit)",
        cli.hz.clamp(50, 1000),
        initial_brain.label(),
        handle.snapshot().simulation
    );
    loop {
        std::thread::sleep(Duration::from_millis(250));
        let snap = handle.snapshot();
        println!(
            "{}",
            rwc_brain::format_status_ribbon(&snap, rwc_core::Side::Right, 20.0)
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
    }
}
