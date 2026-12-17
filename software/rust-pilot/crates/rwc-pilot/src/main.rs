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
    GeminiLiveBackend, McpConfig, McpServer, OpenAiCompatBackend, OpenAiTerraBackend,
    DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL,
};
use rwc_core::{
    format_report, run_benchmark, BrainKind, ControlCommand, Controller, PilotRuntime,
    SafetyLimits, SimTransport, SubprocessTransport, Transport, DEFAULT_HZ,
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

fn main() -> ExitCode {
    let cli = Cli::parse();

    if cli.check_brain_gate {
        print_brain_gate(&cli);
        return ExitCode::SUCCESS;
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
    }
}
