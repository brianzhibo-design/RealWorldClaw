//! Independent `rwc-pilot swarm <bench|mcp>` subcommand tree (Phase S0.1).
//!
//! Strictly isolated from `rwc-core::RobotProfile`, H1A, and Track 1 `SO-101` code paths.
//! Zero `.unwrap()` / `.expect()` / `panic!()` / `todo!()` / `unimplemented!()` in production code.

use std::fmt::Write as _;
use std::io;
use std::path::PathBuf;
use std::process::ExitCode;

use clap::{Args, Subcommand, ValueEnum};
use rwc_brain::{redact_secrets, PermissionMode};
use rwc_swarm_hal::{run_bench_suite, BenchSelector, SwarmBenchSuiteReport, SwarmWorld};
use rwc_swarm_mcp::{SwarmMcpConfig, SwarmMcpServer};

/// Permission modes accepted by `rwc-pilot swarm mcp` in Phase S0.1 (no physical swarm hardware yet).
#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum SwarmPermissionArg {
    #[value(name = "read-only")]
    ReadOnly,
    #[value(name = "sim-only")]
    SimOnly,
}

impl From<SwarmPermissionArg> for PermissionMode {
    fn from(arg: SwarmPermissionArg) -> Self {
        match arg {
            SwarmPermissionArg::ReadOnly => Self::ReadOnly,
            SwarmPermissionArg::SimOnly => Self::SimOnly,
        }
    }
}

/// Top-level `rwc-pilot swarm` arguments.
#[derive(Debug, Args)]
pub struct SwarmCli {
    #[command(subcommand)]
    pub action: SwarmSubcommand,
}

/// Independent swarm subcommands (`bench` and `mcp`).
#[derive(Debug, Subcommand)]
pub enum SwarmSubcommand {
    /// Run reproducible Phase S0.1 offline simulation scheduling benchmarks (Bench 1/2/3) and optional MCAP v0 export.
    Bench(SwarmBenchArgs),
    /// Serve the L0 declarative point/line/surface swarm scheduling stdio JSON-RPC 2.0 MCP server.
    Mcp(SwarmMcpArgs),
}

/// Arguments for `rwc-pilot swarm bench`.
#[derive(Debug, Args)]
pub struct SwarmBenchArgs {
    /// Run all 3 benchmarks (Bench 1, Bench 2, Bench 3). Default when `--bench` is omitted.
    #[arg(long, conflicts_with = "bench")]
    pub all: bool,

    /// Run a single benchmark (`1` = Line latency sweep, `2` = 3D Surface/Shaft + Codex deadlock, `3` = Point/ObstacleLock + SO-101).
    #[arg(long, value_name = "1|2|3", value_parser = clap::value_parser!(u8).range(1..=3))]
    pub bench: Option<u8>,

    /// Optional output path to write a Foxglove-compatible MCAP v0 recording (`/swarm/scene` + `/swarm/poses`).
    #[arg(long, value_name = "PATH")]
    pub mcap: Option<PathBuf>,

    /// Emit machine-readable JSON report instead of Markdown summary.
    #[arg(long)]
    pub json: bool,
}

impl SwarmBenchArgs {
    pub fn selector(&self) -> BenchSelector {
        match self.bench {
            Some(1) => BenchSelector::Bench1,
            Some(2) => BenchSelector::Bench2,
            Some(3) => BenchSelector::Bench3,
            _ => BenchSelector::All,
        }
    }
}

/// Arguments for `rwc-pilot swarm mcp`.
#[derive(Debug, Args)]
pub struct SwarmMcpArgs {
    /// MCP permission tier: `read-only` (get_swarm_state + stop_all only) or `sim-only` (default when omitted; conflicts with top-level `--read-only`/`--mode read-only` are rejected).
    #[arg(long, value_enum)]
    pub permission: Option<SwarmPermissionArg>,

    /// Append structured JSONL governance audit records (with automatic secret redaction) to PATH.
    #[arg(long, value_name = "PATH")]
    pub audit_log: Option<PathBuf>,

    /// Initial simulated node count for the headless swarm world (1..=100, default 16).
    #[arg(long, default_value_t = 16, value_parser = clap::value_parser!(u16).range(1..=100))]
    pub nodes: u16,
}

/// Resolves effective MCP permission from top-level CLI flags (`--read-only`/`--mode`) and
/// subcommand `--permission` (B01).
///
/// - Top-level `ReadOnly` + explicit `--permission sim-only` is rejected as an illegal downgrade conflict.
/// - Otherwise, the stricter tier wins (`ReadOnly` overrides default `SimOnly`; default is `SimOnly`).
pub fn resolve_swarm_mcp_permission(
    global_mode: PermissionMode,
    sub_permission: Option<SwarmPermissionArg>,
) -> Result<PermissionMode, String> {
    match (global_mode, sub_permission) {
        (PermissionMode::ReadOnly, Some(SwarmPermissionArg::SimOnly)) => Err(
            "conflicting permissions: top-level --read-only / --mode read-only cannot be weakened by --permission sim-only"
                .to_owned(),
        ),
        (PermissionMode::ReadOnly, None | Some(SwarmPermissionArg::ReadOnly)) => {
            Ok(PermissionMode::ReadOnly)
        }
        (_, Some(SwarmPermissionArg::ReadOnly)) => Ok(PermissionMode::ReadOnly),
        (_, None | Some(SwarmPermissionArg::SimOnly)) => Ok(PermissionMode::SimOnly),
    }
}

/// Execute `rwc-pilot swarm <bench|mcp>`.
pub fn run_swarm_cli(
    cli: SwarmCli,
    global_perm_mode: PermissionMode,
    global_json: bool,
    global_audit_log: Option<&PathBuf>,
) -> ExitCode {
    match cli.action {
        SwarmSubcommand::Bench(args) => run_swarm_bench(args, global_json),
        SwarmSubcommand::Mcp(args) => run_swarm_mcp(args, global_perm_mode, global_audit_log),
    }
}

fn run_swarm_bench(args: SwarmBenchArgs, global_json: bool) -> ExitCode {
    let selector = args.selector();
    let emit_json = args.json || global_json;

    match run_bench_suite(selector, args.mcap.as_deref()) {
        Ok(report) => {
            if emit_json {
                match serde_json::to_string_pretty(&report) {
                    Ok(s) => println!("{s}"),
                    Err(e) => {
                        eprintln!("rwc-pilot swarm bench: failed to serialize JSON report: {e}");
                        return ExitCode::FAILURE;
                    }
                }
            } else {
                print!("{}", format_swarm_bench_report(&report));
            }
            if report.all_passed {
                ExitCode::SUCCESS
            } else {
                ExitCode::FAILURE
            }
        }
        Err(e) => {
            eprintln!(
                "rwc-pilot swarm bench failed: {}",
                redact_secrets(&e.to_string())
            );
            ExitCode::FAILURE
        }
    }
}

fn run_swarm_mcp(
    args: SwarmMcpArgs,
    global_perm_mode: PermissionMode,
    global_audit_log: Option<&PathBuf>,
) -> ExitCode {
    let mode = match resolve_swarm_mcp_permission(global_perm_mode, args.permission) {
        Ok(m) => m,
        Err(msg) => {
            eprintln!("rwc-pilot swarm mcp: {msg}");
            return ExitCode::FAILURE;
        }
    };
    let audit_log = args.audit_log.or_else(|| global_audit_log.cloned());
    let world = SwarmWorld::default_mcp_world(args.nodes);
    let cfg = SwarmMcpConfig {
        read_only: mode == PermissionMode::ReadOnly,
        mode,
        audit_log,
        ..SwarmMcpConfig::default()
    };

    let mut server = match SwarmMcpServer::try_new(world, cfg) {
        Ok(s) => s,
        Err(e) => {
            eprintln!(
                "rwc-pilot swarm mcp: failed to initialize server / audit log: {}",
                redact_secrets(&e.to_string())
            );
            return ExitCode::FAILURE;
        }
    };

    let stdin = io::stdin();
    let stdout = io::stdout();
    if let Err(e) = server.serve(stdin.lock(), stdout.lock()) {
        eprintln!(
            "rwc-pilot swarm mcp: I/O error: {}",
            redact_secrets(&e.to_string())
        );
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}

/// Format an honest human-readable Markdown summary for [`SwarmBenchSuiteReport`].
pub fn format_swarm_bench_report(r: &SwarmBenchSuiteReport) -> String {
    let mut out = String::new();
    let _ = writeln!(out, "rwc-pilot swarm bench — {}", r.provenance);
    let _ = writeln!(out, "Disclaimer: {}", r.disclaimer);
    let _ = writeln!(
        out,
        "Overall Status: {}\n",
        if r.all_passed { "PASS" } else { "FAIL" }
    );

    if let Some(b1) = &r.bench1 {
        let _ = writeln!(
            out,
            "## Bench 1: {} [{}]",
            b1.name,
            if b1.passed { "PASS" } else { "FAIL" }
        );
        let _ = writeln!(
            out,
            "provenance={}  monotonic_v_cap={}  zero_collisions={}  zero_opposing_intrusions={}  backpressure_verified={}",
            b1.provenance,
            b1.speed_cap_strictly_monotonic,
            b1.all_zero_collisions,
            b1.all_zero_opposing_intrusions,
            b1.all_backpressure_verified
        );
        let _ = writeln!(
            out,
            "| target_tau (ms) | obs_tau_max (ms) | v_cap_cor (m/s) | v_cap_ho (m/s) | crossed (fwd/rev) | throughput (/s) | min_seg (m) | coll | opp_intr | bp_stop | flip | mean_us | p99_us | ok |"
        );
        let _ = writeln!(
            out,
            "|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|---:|---:|---|"
        );
        for p in &b1.sweep_points {
            let _ = writeln!(
                out,
                "| {} | {:.1} | {:.3} | {:.3} | {}/{} ({}/{}) | {:.3} | {:.3} | {} | {} | {} | {} | {:.1} | {:.1} | {} |",
                p.target_tau_fb_ms,
                p.observed_tau_max_ms,
                p.v_cap_corridor_m_s,
                p.v_cap_head_on_m_s,
                p.nodes_crossed,
                p.total_nodes,
                p.forward_crossed,
                p.reverse_crossed,
                p.throughput_nodes_per_s,
                p.min_seg_dist_m,
                p.unit_collision_events,
                p.opposing_intrusion_events,
                p.backpressure_during_sudden_stop,
                p.direction_flipped_cleanly,
                p.mean_step_us,
                p.p99_step_us,
                if p.passed { "PASS" } else { "FAIL" }
            );
        }
        let _ = writeln!(out);
    }

    if let Some(b2) = &r.bench2 {
        let _ = writeln!(
            out,
            "## Bench 2: {} [{}]",
            b2.name,
            if b2.passed { "PASS" } else { "FAIL" }
        );
        let _ = writeln!(
            out,
            "provenance={}  nodes={}  layers={} (sep={:.2}m >= rz_cal={:.2}m, bad_rejected={})  park_overflow={}  rebalanced={} (zone3: {}->{})",
            b2.provenance,
            b2.total_nodes,
            b2.layer_count,
            b2.min_layer_sep_m,
            b2.required_rz_cal_m,
            b2.invalid_layer_spacing_rejected,
            b2.initial_park_overflow_count,
            b2.dynamic_quota_rebalanced,
            b2.initial_zone3_assigned,
            b2.rebalanced_zone3_assigned
        );
        let _ = writeln!(
            out,
            "shaft_transfers={} (strict_one_way={})  min_seg={:.3}m (d_phys={:.3}m)  collisions={}  downwash_events={}",
            b2.shaft_transfers_completed,
            b2.shaft_strict_one_way_verified,
            b2.min_seg_dist_m,
            b2.d_phys_m,
            b2.unit_collision_events,
            b2.downwash_events
        );
        let _ = writeln!(
            out,
            "codex_deadlock: returned={} (code={})  zero_partial_locks={}  staged_reserve_1_ok={} (phases={}, corridor_transits={} [verified={}], reached={}, swapped={}, zero_residual={}, coll={})  step={:.1}/{:.1} us (mean/p99)\n",
            b2.codex_unbuffered_returned_deadlock_code,
            b2.codex_deadlock_code,
            b2.codex_zero_partial_locks_on_rollback,
            b2.codex_staged_reserve_1_succeeded,
            b2.codex_staged_swap_phases,
            b2.codex_corridor_transits_completed,
            b2.codex_corridor_transits_verified,
            b2.codex_all_phases_physically_reached,
            b2.codex_final_zones_swapped,
            b2.codex_zero_residual_locks_after_swap,
            b2.codex_staged_swap_collisions,
            b2.mean_step_us,
            b2.p99_step_us
        );
    }

    if let Some(b3) = &r.bench3 {
        let _ = writeln!(
            out,
            "## Bench 3: {} [{}]",
            b3.name,
            if b3.passed { "PASS" } else { "FAIL" }
        );
        let _ = writeln!(
            out,
            "provenance={}  nodes={}  killed={:?} (isolated={}, frozen_locks={}, locks_enclose_true={})  replacements={}  ai_clear_rejected={}  human_clear_ok={}  selective_clear_ok={}",
            b3.provenance,
            b3.total_nodes,
            b3.killed_node_ids,
            b3.killed_nodes_isolated,
            b3.frozen_obstacle_locks_created,
            b3.all_locks_enclose_true_stalled_bodies,
            b3.replacements_dispatched,
            b3.ai_clear_lock_rejected,
            b3.human_clear_lock_verified,
            b3.selective_single_lock_clear_verified
        );
        let _ = writeln!(
            out,
            "stalled: min_dist={:.3}m coll={}  so101(r={:.2}m, z<={:.2}m): min_clear={:.3}m intrusions={}",
            b3.min_dist_to_stalled_m,
            b3.stalled_collision_events,
            b3.so101_radius_m,
            b3.so101_z_max_m,
            b3.min_so101_clearance_m,
            b3.so101_intrusion_events
        );
        let _ = writeln!(
            out,
            "equal_priority: alpha=({:.1},{:.1}) single_width_resolved={} crossed={}  min_seg={:.3}m coll={}  step={:.1}/{:.1} us (mean/p99)\n",
            b3.equal_priority_alpha_pair.0,
            b3.equal_priority_alpha_pair.1,
            b3.equal_priority_single_width_resolved,
            b3.equal_priority_pair_crossed,
            b3.min_seg_dist_m,
            b3.unit_collision_events,
            b3.mean_step_us,
            b3.p99_step_us
        );
    }

    if let (Some(path), Some(val)) = (&r.mcap_path, &r.mcap_validation) {
        let _ = writeln!(
            out,
            "MCAP v0: path={}  bytes={}  schemas={}  channels={}  messages={}  monotonic={}  topics={:?}  crc={}/{}  valid={}",
            path,
            val.file_bytes,
            val.schema_count,
            val.channel_count,
            val.message_count,
            val.monotonic_timestamps,
            val.topics,
            val.data_crc_hex,
            val.summary_crc_hex,
            val.valid
        );
    }

    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use clap::Parser;

    #[derive(Debug, Parser)]
    struct TestHarness {
        #[command(subcommand)]
        cmd: TestCmd,
    }

    #[derive(Debug, Subcommand)]
    enum TestCmd {
        Swarm(SwarmCli),
    }

    #[test]
    fn parses_swarm_bench_and_mcp_subcommands() {
        let all = TestHarness::try_parse_from([
            "rwc-pilot",
            "swarm",
            "bench",
            "--all",
            "--mcap",
            "out.mcap",
            "--json",
        ])
        .unwrap();
        let TestCmd::Swarm(sc) = all.cmd;
        match sc.action {
            SwarmSubcommand::Bench(b) => {
                assert!(b.all);
                assert_eq!(b.selector(), BenchSelector::All);
                assert_eq!(b.mcap, Some(PathBuf::from("out.mcap")));
                assert!(b.json);
            }
            SwarmSubcommand::Mcp(_) => panic!("expected bench subcommand"),
        }

        for (n, expected) in [
            ("1", BenchSelector::Bench1),
            ("2", BenchSelector::Bench2),
            ("3", BenchSelector::Bench3),
        ] {
            let one =
                TestHarness::try_parse_from(["rwc-pilot", "swarm", "bench", "--bench", n]).unwrap();
            let TestCmd::Swarm(sc) = one.cmd;
            match sc.action {
                SwarmSubcommand::Bench(b) => assert_eq!(b.selector(), expected),
                SwarmSubcommand::Mcp(_) => panic!("expected bench subcommand"),
            }
        }

        // Reject invalid bench number and conflicting --all + --bench.
        assert!(
            TestHarness::try_parse_from(["rwc-pilot", "swarm", "bench", "--bench", "4"]).is_err()
        );
        assert!(TestHarness::try_parse_from([
            "rwc-pilot",
            "swarm",
            "bench",
            "--all",
            "--bench",
            "1"
        ])
        .is_err());

        let mcp = TestHarness::try_parse_from([
            "rwc-pilot",
            "swarm",
            "mcp",
            "--permission",
            "read-only",
            "--audit-log",
            "swarm_audit.jsonl",
            "--nodes",
            "24",
        ])
        .unwrap();
        let TestCmd::Swarm(sc) = mcp.cmd;
        match sc.action {
            SwarmSubcommand::Mcp(m) => {
                assert_eq!(m.permission, Some(SwarmPermissionArg::ReadOnly));
                assert_eq!(
                    resolve_swarm_mcp_permission(PermissionMode::SimOnly, m.permission).unwrap(),
                    PermissionMode::ReadOnly
                );
                assert_eq!(m.audit_log, Some(PathBuf::from("swarm_audit.jsonl")));
                assert_eq!(m.nodes, 24);
            }
            SwarmSubcommand::Bench(_) => panic!("expected mcp subcommand"),
        }

        // B01: Verify all permission resolution permutations.
        assert_eq!(
            resolve_swarm_mcp_permission(PermissionMode::ReadOnly, None).unwrap(),
            PermissionMode::ReadOnly
        );
        assert_eq!(
            resolve_swarm_mcp_permission(
                PermissionMode::ReadOnly,
                Some(SwarmPermissionArg::ReadOnly)
            )
            .unwrap(),
            PermissionMode::ReadOnly
        );
        assert_eq!(
            resolve_swarm_mcp_permission(
                PermissionMode::SimOnly,
                Some(SwarmPermissionArg::ReadOnly)
            )
            .unwrap(),
            PermissionMode::ReadOnly
        );
        assert_eq!(
            resolve_swarm_mcp_permission(PermissionMode::SimOnly, None).unwrap(),
            PermissionMode::SimOnly
        );
        assert!(
            resolve_swarm_mcp_permission(
                PermissionMode::ReadOnly,
                Some(SwarmPermissionArg::SimOnly)
            )
            .is_err(),
            "top-level ReadOnly must reject explicit --permission sim-only downgrade"
        );
    }
}
