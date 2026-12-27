//! Reproducible Phase S0.1 headless swarm scheduling benchmark suites (OFFLINE SIMULATION ONLY).
//!
//! **Empirical Honesty Notice**: All metrics emitted by this module are produced by
//! `SimPhysicsAdapter` (pure software numerical simulation porting `sim_core.c` continuous
//! synchronous-time collision detection `min_sync_dist2`, OU drift, ring-buffer latency,
//! actuator lag, onboard watchdog coasting, and 3D downwash). Physical multi-robot swarm
//! hardware has not been field-tested yet (`<= Level 2`).
//!
//! Timing note: `mean_step_us` / `p99_step_us` measure the **full closed-loop world tick**
//! (L1 `SwarmScheduler::step` + L3 `SwarmSupervisor` / `LocalReflexGate` + L2 200 Hz
//! `SimPhysicsAdapter::step_world` 4-substep integration).
//!
//! Three canonical benchmarks:
//! - **Bench 1 (Line Scheduling)**: 48 nodes bidirectional narrow-gate crossing + mid-corridor
//!   sudden leader hard-stop + closed-loop latency sweep `tau_fb in {30, 100, 200, 300 ms}`
//!   (verifying physical gate traversal, sudden-stop window 1D-CBF backpressure, zero opposing
//!   gate intrusions, automatic speed down-scaling, and `min_sync_dist2`).
//! - **Bench 2 (Surface Scheduling + 3D Vertical Elevator Shaft + Codex Deadlock Counterexample)**:
//!   48 3D hover nodes across 3 altitude layers (`Delta z >= r_z_cal`) with dynamic quota rebalance,
//!   overflow `park` routing, strict one-way `VerticalShaftLock` transit, and `downwash_events == 0`,
//!   PLUS in-world execution of the Codex saturated unbuffered deadlock counterexample
//!   (`E_INFEASIBLE_DEADLOCK`) and full 3-phase physical `StagedSwap` consumption + receipt
//!   completion after adding `staging_reserve = 1` (B10.2).
//! - **Bench 3 (Point Scheduling + Link-Loss `StaticObstacleLock` + `SO-101` Cylinder)**:
//!   20 mobile nodes around the protected `SO-101` workspace cylinder (`r = 0.42 m, z in [0, 0.50 m]`),
//!   realistic coasting link-kill of 2 active nodes (verifying `>0.3 s HOLD` / `>1.0 s Isolated` ->
//!   persistent `StaticObstacleLock` geometrically enclosing the true coasted+braked chassis,
//!   replacement dispatch, AI unlock refusal, and selective single-lock human clearance),
//!   plus an equal high-priority (`priority = 3`) head-on pair encounter (`alpha = 0.5 / 0.5`).

use std::path::Path;
use std::time::Instant;

use rwc_swarm_core::{
    orca_responsibility, point_in_polygon_2d, resolve_single_width_conflict, validate_layers,
    ActiveFlowDir, AvoidanceConfig, CorridorDirection, CorridorKind, CorridorSpec, GeofenceBounds,
    MigrationRequest, NodeId, NodeLifecycleState, NodeSelector, OrderKey, OverflowPolicy,
    ResourceId, SingleWidthDecision, SurfaceZone, SwapConfig, SwarmError, TicketRole, TicketTarget,
    TrafficLayer, TransactionOutcome, Vec2, Vec3, ERR_INFEASIBLE_DEADLOCK,
};
use serde::{Deserialize, Serialize};

use crate::adapter::{CapabilityEnvelope, So101ExclusionAdapter, SwarmRunMode};
use crate::error::HalError;
use crate::mcap::{validate_swarm_mcap_file, SwarmMcapRecorder, SwarmMcapValidation};
use crate::sim::{SimPhysicsConfig, SimRng};
use crate::supervisor::ResetAuthorization;
use crate::world::SwarmWorld;

/// Explicit provenance banner stamped on every S0.1 benchmark report.
pub const BENCH_PROVENANCE: &str = "OFFLINE_SIMULATION_ONLY";
/// Default control tick period (50 Hz).
const CTRL_DT_S: f32 = 0.02;

/// Selector passed by CLI (`rwc-pilot swarm bench [--all | --bench 1|2|3]`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum BenchSelector {
    #[default]
    All,
    Bench1,
    Bench2,
    Bench3,
}

/// One latency-sweep operating point of Bench 1.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Bench1LatencyPoint {
    pub target_tau_fb_ms: u32,
    pub observed_tau_max_ms: f32,
    pub v_cap_corridor_m_s: f32,
    pub v_cap_head_on_m_s: f32,
    pub total_nodes: u16,
    /// Nodes verified to have physically traversed past the far gate boundary (`x > +0.8` or `x < -0.8`).
    pub nodes_crossed: u16,
    pub forward_crossed: u16,
    pub reverse_crossed: u16,
    pub sim_duration_s: f32,
    pub throughput_nodes_per_s: f32,
    pub min_seg_dist_m: f32,
    pub d_phys_m: f32,
    pub unit_collision_events: u64,
    pub sudden_stop_injected: bool,
    /// Verified backpressure triggered specifically DURING the injected sudden-stop window.
    pub backpressure_during_sudden_stop: bool,
    pub opposing_intrusion_events: u64,
    pub direction_flipped_cleanly: bool,
    pub infeasible_hold_events: u64,
    /// Mean wall-clock time per full closed-loop world tick (L1+L3+L2 200Hz sim), µs.
    pub mean_step_us: f64,
    /// P99 wall-clock time per full closed-loop world tick (L1+L3+L2 200Hz sim), µs.
    pub p99_step_us: f64,
    pub passed: bool,
}

/// Complete report for Bench 1 (Line Scheduling: 48-Node Narrow Gate + Sudden Stop + Latency Sweep).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Bench1Report {
    pub name: String,
    pub provenance: String,
    pub sweep_points: Vec<Bench1LatencyPoint>,
    pub speed_cap_strictly_monotonic: bool,
    pub all_zero_collisions: bool,
    pub all_zero_opposing_intrusions: bool,
    pub all_backpressure_verified: bool,
    pub passed: bool,
}

/// Complete report for Bench 2 (Surface + 3D Vertical Elevator Shaft + Codex Deadlock Counterexample).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Bench2Report {
    pub name: String,
    pub provenance: String,
    pub total_nodes: u16,
    pub layer_count: u16,
    /// Computed dynamically across all registered `TrafficLayer` pairs.
    pub min_layer_sep_m: f32,
    pub required_rz_cal_m: f32,
    pub invalid_layer_spacing_rejected: bool,
    pub initial_park_overflow_count: u16,
    pub initial_zone3_assigned: u16,
    pub rebalanced_zone3_assigned: u16,
    pub dynamic_quota_rebalanced: bool,
    pub shaft_transfers_completed: u16,
    pub shaft_strict_one_way_verified: bool,
    pub min_seg_dist_m: f32,
    pub d_phys_m: f32,
    pub unit_collision_events: u64,
    pub downwash_events: u64,
    pub codex_unbuffered_returned_deadlock_code: bool,
    pub codex_deadlock_code: String,
    pub codex_zero_partial_locks_on_rollback: bool,
    pub codex_staged_reserve_1_succeeded: bool,
    pub codex_staged_swap_phases: usize,
    pub codex_corridor_transits_verified: bool,
    pub codex_corridor_transits_completed: u16,
    pub codex_all_phases_physically_reached: bool,
    pub codex_final_zones_swapped: bool,
    pub codex_zero_residual_locks_after_swap: bool,
    pub codex_staged_swap_collisions: u64,
    pub mean_step_us: f64,
    pub p99_step_us: f64,
    pub passed: bool,
}

/// Complete report for Bench 3 (Point Scheduling + Link-Loss `StaticObstacleLock` + `SO-101` Cylinder).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Bench3Report {
    pub name: String,
    pub provenance: String,
    pub total_nodes: u16,
    pub killed_node_ids: Vec<NodeId>,
    pub killed_nodes_isolated: u16,
    pub frozen_obstacle_locks_created: u64,
    /// Verified every frozen `StaticObstacleLock` disk encloses the killed node's true final chassis.
    pub all_locks_enclose_true_stalled_bodies: bool,
    pub replacements_dispatched: u16,
    pub ai_clear_lock_rejected: bool,
    pub human_clear_lock_verified: bool,
    /// Verified clearing lock #1 removed ONLY lock #1 while lock #2 remained intact.
    pub selective_single_lock_clear_verified: bool,
    pub min_dist_to_stalled_m: f32,
    pub stalled_collision_events: u64,
    pub so101_radius_m: f32,
    pub so101_z_max_m: f32,
    pub min_so101_clearance_m: f32,
    pub so101_intrusion_events: u64,
    pub equal_priority_alpha_pair: (f32, f32),
    pub equal_priority_single_width_resolved: bool,
    pub equal_priority_pair_crossed: bool,
    pub min_seg_dist_m: f32,
    pub d_phys_m: f32,
    pub unit_collision_events: u64,
    pub mean_step_us: f64,
    pub p99_step_us: f64,
    pub passed: bool,
}

/// Aggregated report returned by [`run_bench_suite`].
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SwarmBenchSuiteReport {
    pub provenance: String,
    pub disclaimer: String,
    pub bench1: Option<Bench1Report>,
    pub bench2: Option<Bench2Report>,
    pub bench3: Option<Bench3Report>,
    pub mcap_path: Option<String>,
    pub mcap_validation: Option<SwarmMcapValidation>,
    pub all_passed: bool,
}

fn summarize_step_us(samples: &mut [f64]) -> (f64, f64) {
    if samples.is_empty() {
        return (0.0, 0.0);
    }
    let sum: f64 = samples.iter().copied().sum();
    let mean = sum / (samples.len() as f64);
    samples.sort_by(|a, b| a.total_cmp(b));
    let p99_idx = ((samples.len() * 99) / 100).min(samples.len() - 1);
    (mean, samples[p99_idx])
}

fn round3_f32(v: f32) -> f32 {
    if v.is_finite() {
        (v * 1000.0).round() / 1000.0
    } else {
        v
    }
}

fn compute_min_layer_sep(layers: &[TrafficLayer]) -> f32 {
    let mut min_dz = f32::INFINITY;
    for i in 0..layers.len() {
        for j in (i + 1)..layers.len() {
            let dz = (layers[i].z_m - layers[j].z_m).abs();
            if dz < min_dz {
                min_dz = dz;
            }
        }
    }
    if min_dz.is_finite() {
        min_dz
    } else {
        0.0
    }
}

/// Runs Bench 1 (48-node narrow-gate bidirectional crossing + sudden leader stop +
/// `{30, 100, 200, 300 ms}` closed-loop latency sweep).
pub fn run_bench1_line_latency_sweep(
    mut mcap: Option<&mut SwarmMcapRecorder<std::io::BufWriter<std::fs::File>>>,
    mcap_t_ns: &mut u64,
) -> Result<Bench1Report, HalError> {
    let sweep_targets_ms: [u32; 4] = [30, 100, 200, 300];
    let mut points = Vec::with_capacity(sweep_targets_ms.len());

    for (sweep_idx, &target_tau_ms) in sweep_targets_ms.iter().enumerate() {
        let pt = run_bench1_single_point(
            target_tau_ms,
            2026_0100 + sweep_idx as u64,
            if sweep_idx == 0 {
                mcap.as_deref_mut()
            } else {
                None
            },
            mcap_t_ns,
        )?;
        points.push(pt);
    }

    let speed_cap_strictly_monotonic = points
        .windows(2)
        .all(|w| w[0].v_cap_corridor_m_s > w[1].v_cap_corridor_m_s + 1e-3);
    let all_zero_collisions = points.iter().all(|p| p.unit_collision_events == 0);
    let all_zero_opposing_intrusions = points.iter().all(|p| p.opposing_intrusion_events == 0);
    let all_backpressure_verified = points.iter().all(|p| p.backpressure_during_sudden_stop);
    let passed = speed_cap_strictly_monotonic
        && all_zero_collisions
        && all_zero_opposing_intrusions
        && all_backpressure_verified
        && points.iter().all(|p| p.passed);

    Ok(Bench1Report {
        name: "bench1_line_narrow_gate_latency_sweep".to_owned(),
        provenance: BENCH_PROVENANCE.to_owned(),
        sweep_points: points,
        speed_cap_strictly_monotonic,
        all_zero_collisions,
        all_zero_opposing_intrusions,
        all_backpressure_verified,
        passed,
    })
}

fn run_bench1_single_point(
    target_tau_fb_ms: u32,
    seed: u64,
    mut mcap: Option<&mut SwarmMcapRecorder<std::io::BufWriter<std::fs::File>>>,
    mcap_t_ns: &mut u64,
) -> Result<Bench1LatencyPoint, HalError> {
    let mut caps = CapabilityEnvelope::sim_2d_diff_drive(48);
    caps.d_phys_m = 0.12;
    caps.r_xy_m = 0.06;
    caps.d_slot_m = 0.24; // delta_d = 0.12 m (matches plan verification table!)
    caps.eps_p_m = 0.015;
    caps.a_brake_min_m_s2 = 1.5;
    caps.a_max_m_s2 = 1.8;
    caps.a_dist_m_s2 = 0.2;
    caps.tau_act_s = 0.020;
    caps.clk_offset_bound_s = 0.005;

    // Total closed-loop tau_fb = ring_latency + clk_offset_bound(5ms) + tau_act(20ms).
    let overhead_ms = ((caps.clk_offset_bound_s + caps.tau_act_s) * 1000.0).round() as u32;
    let ring_latency_ms = target_tau_fb_ms.saturating_sub(overhead_ms);

    let sim_cfg = SimPhysicsConfig {
        seed,
        ring_latency_ms,
        pos_err_rms_m: 0.015,
        tau_act_s: caps.tau_act_s,
        wind_sigma_m_s2: 0.02,
        vel_track_kp: 14.0,
        enable_downwash: false,
        ..SimPhysicsConfig::default()
    };
    let avoid_cfg = AvoidanceConfig {
        is_3d: false,
        geofence: Some(GeofenceBounds {
            min: Vec3::new(-12.0, -4.0, -0.5),
            max: Vec3::new(12.0, 4.0, 1.5),
        }),
        ..AvoidanceConfig::default()
    };

    let mut world = SwarmWorld::new_sim(
        caps.clone(),
        sim_cfg,
        avoid_cfg,
        SwapConfig::default(),
        SwarmRunMode::SimOnly,
    );
    world.set_scenario_label(format!("bench1_{target_tau_fb_ms}ms"));
    // Allow known radio uplink latency for 300ms sweep point (hard-capped at <= 300ms total).
    if ring_latency_ms > 180 {
        world
            .supervisor_mut()
            .set_uplink_delay_allowance_ms(ring_latency_ms.saturating_sub(175));
    }

    // Narrow gate centerline: x in [-0.80, +0.80] (length 1.60 m, width 0.20 m < 2.2 * d_eff).
    let gate_half_len = 0.80_f32;
    let corridor_id = 1_u16;
    let batch_limit = 3_u16;
    world.define_corridor(CorridorSpec {
        corridor_id,
        kind: CorridorKind::NarrowGate,
        waypoints: vec![
            Vec3::new(-gate_half_len, 0.0, 0.0),
            Vec3::new(gate_half_len, 0.0, 0.0),
        ],
        width_m: 0.20,
        direction: CorridorDirection::AlternatingOneWay,
        max_speed_m_s: 0.60,
        handoff_station_id: None,
        alternating_batch_limit: batch_limit,
    })?;

    // Spawn 48 nodes in clean off-axis staging lanes well clear of both gate exits:
    // - 1..=24 (West -> East): staged at x <= -1.15, y = -0.48 (head at (-0.98, 0.0)),
    //   cross West -> East past x > +0.80 into South-East receiving bay (x >= +1.35, y <= -0.58).
    // - 25..=48 (East -> West): staged at x >= +1.15, y = +0.48,
    //   cross East -> West past x < -0.80 into North-West receiving bay (x <= -1.35, y >= +0.58).
    let mut exit_slots: Vec<(NodeId, Vec3, bool)> = Vec::with_capacity(48);
    for k in 0..24u16 {
        let wid = k + 1;
        let wx = -gate_half_len - 0.25 - f32::from(k) * 0.36;
        let wy = if k == 0 { 0.0 } else { -0.50 };
        world.spawn_node(wid, Vec3::new(wx, wy, 0.0), 0.0);
        let row = k / 6;
        let col = k % 6;
        let east_recv = Vec3::new(
            gate_half_len + 0.65 + f32::from(col) * 0.36,
            -0.60 - f32::from(row) * 0.36,
            0.0,
        );
        exit_slots.push((wid, east_recv, true));
    }
    for k in 0..24u16 {
        let eid = 25 + k;
        let ex = gate_half_len + 0.25 + f32::from(k) * 0.36;
        world.spawn_node(eid, Vec3::new(ex, 0.50, 0.0), std::f32::consts::PI);
        let row = k / 6;
        let col = k % 6;
        let west_recv = Vec3::new(
            -gate_half_len - 0.65 - f32::from(col) * 0.36,
            0.60 + f32::from(row) * 0.36,
            0.0,
        );
        exit_slots.push((eid, west_recv, false));
    }

    // Feed one directional batch at a time into `CorridorRuntime` so opposing waiters remain
    // neatly parked on their off-axis staging apron until the active batch clears the gate exit,
    // then flip cleanly via `AlternatingOneWay` with zero exit-mouth congestion or opposing intrusion!
    let mut next_west_to_enqueue: NodeId = 1;
    let mut next_east_to_enqueue: NodeId = 25;
    let mut next_batch_is_forward = false; // Batch 1 is Forward; Batch 2 flips to Reverse
    if let Some(cor) = world.scheduler_mut().lines_mut().corridor_mut(corridor_id) {
        for _ in 0..batch_limit {
            cor.enqueue(next_west_to_enqueue, true);
            next_west_to_enqueue += 1;
        }
    }

    let mut ever_admitted = [false; 49];
    let mut physically_crossed = [false; 49];
    let mut forward_crossed: u16 = 0;
    let mut reverse_crossed: u16 = 0;

    let mut sudden_stop_target: Option<NodeId> = None;
    let mut sudden_stop_start_tick: usize = 0;
    let mut sudden_stop_cleared = false;
    let mut backpressure_during_sudden_stop = false;
    let mut opposing_intrusion_events: u64 = 0;
    let mut saw_forward = false;
    let mut saw_reverse = false;
    let mut observed_tau_max_s = 0.0_f32;
    let mut last_v_cap_cor = 0.0_f32;
    let mut last_v_cap_ho = 0.0_f32;

    let total_ticks: usize = 1_650; // 33.0 seconds @ 50 Hz
    let mut step_us_samples = Vec::with_capacity(total_ticks);

    for tick in 0..total_ticks {
        let (fwd_q_len, rev_q_len, occ_ids, active_dir, bp_now) =
            match world.scheduler().corridor(corridor_id) {
                Some(c) => (
                    c.queue_forward.len(),
                    c.queue_reverse.len(),
                    c.occupants
                        .iter()
                        .map(|o| (o.node_id, o.s_m))
                        .collect::<Vec<_>>(),
                    c.active_dir,
                    c.backpressure_active,
                ),
                None => (0, 0, Vec::new(), ActiveFlowDir::Idle, false),
            };

        if active_dir == ActiveFlowDir::Forward {
            saw_forward = true;
        } else if active_dir == ActiveFlowDir::Reverse {
            saw_reverse = true;
        }

        // When the active batch has completely emptied the gate and both queues are empty,
        // dispatch the next opposing batch into `CorridorRuntime` for clean alternating flow!
        if occ_ids.is_empty() && fwd_q_len == 0 && rev_q_len == 0 {
            if let Some(cor) = world.scheduler_mut().lines_mut().corridor_mut(corridor_id) {
                if next_batch_is_forward && next_west_to_enqueue <= 24 {
                    for _ in 0..batch_limit {
                        if next_west_to_enqueue <= 24 {
                            cor.enqueue(next_west_to_enqueue, true);
                            next_west_to_enqueue += 1;
                        }
                    }
                    next_batch_is_forward = false;
                } else if !next_batch_is_forward && next_east_to_enqueue <= 48 {
                    for _ in 0..batch_limit {
                        if next_east_to_enqueue <= 48 {
                            cor.enqueue(next_east_to_enqueue, false);
                            next_east_to_enqueue += 1;
                        }
                    }
                    next_batch_is_forward = true;
                }
            }
        }

        for &(oid, _) in &occ_ids {
            if usize::from(oid) < ever_admitted.len() {
                ever_admitted[usize::from(oid)] = true;
            }
        }

        // Inject sudden leader stop once the first batch has >= 2 occupants inside the gate
        // and the leader has advanced past s_m >= 0.70 m.
        if sudden_stop_target.is_none() && occ_ids.len() >= 2 {
            if let Some(&(lead_id, lead_s)) = occ_ids.first() {
                if lead_s >= 0.70 && world.sim_mut().inject_sudden_stop(lead_id) {
                    sudden_stop_target = Some(lead_id);
                    sudden_stop_start_tick = tick;
                }
            }
        }
        if let Some(stopped_id) = sudden_stop_target {
            if !sudden_stop_cleared {
                // Verify backpressure specifically DURING the injected sudden-stop window!
                if tick > sudden_stop_start_tick + 2 && bp_now {
                    backpressure_during_sudden_stop = true;
                }
                if tick >= sudden_stop_start_tick + 55 {
                    world.sim_mut().clear_sudden_stop(stopped_id);
                    sudden_stop_cleared = true;
                }
            }
        }

        // Verify physical gate crossings & zero opposing intrusions from ground-truth positions!
        for &(nid, recv_pos, is_west) in &exit_slots {
            let idx = usize::from(nid);
            let in_occ = occ_ids.iter().any(|&(id, _)| id == nid);
            if let Some((true_pos, _, _)) = world.sim().true_state(nid) {
                // Check opposing intrusion inside narrow gate body while opposite direction owns gate
                let inside_gate_body =
                    true_pos.x.abs() < (gate_half_len - 0.08) && true_pos.y.abs() < 0.14;
                if inside_gate_body
                    && ((active_dir == ActiveFlowDir::Forward && !is_west)
                        || (active_dir == ActiveFlowDir::Reverse && is_west))
                {
                    opposing_intrusion_events = opposing_intrusion_events.saturating_add(1);
                }
                // Honest physical crossing check: MUST have physically exited past far boundary!
                if ever_admitted[idx] && !in_occ && !physically_crossed[idx] {
                    let crossed_far_boundary = if is_west {
                        true_pos.x >= gate_half_len - 0.04
                    } else {
                        true_pos.x <= -gate_half_len + 0.04
                    };
                    if crossed_far_boundary {
                        physically_crossed[idx] = true;
                        if is_west {
                            forward_crossed = forward_crossed.saturating_add(1);
                        } else {
                            reverse_crossed = reverse_crossed.saturating_add(1);
                        }
                    }
                }
            }
            if physically_crossed[idx] {
                if let Some(node) = world
                    .scheduler_mut()
                    .nodes_mut()
                    .iter_mut()
                    .find(|n| n.node_id == nid)
                {
                    node.goal = recv_pos;
                }
            }
        }

        let t0 = Instant::now();
        let (step_out, _) = world.tick(CTRL_DT_S)?;
        step_us_samples.push(t0.elapsed().as_secs_f64() * 1e6);

        if tick > 15 {
            if step_out.tau_max_s > observed_tau_max_s {
                observed_tau_max_s = step_out.tau_max_s;
            }
            last_v_cap_cor = step_out.v_cap_corridor_m_s;
            last_v_cap_ho = step_out.v_cap_head_on_m_s;
        }

        if let Some(rec) = mcap.as_deref_mut() {
            if tick % 10 == 0 {
                let snap = world.snapshot_for_mcap();
                rec.write_frame(*mcap_t_ns, &snap)?;
                *mcap_t_ns = mcap_t_ns.saturating_add(200_000_000);
            }
        }
    }

    let nodes_crossed = forward_crossed.saturating_add(reverse_crossed);
    let sim_stats = world.sim().stats();
    let diag = world.diagnostics();
    let sim_duration_s = (total_ticks as f32) * CTRL_DT_S;
    let throughput = f32::from(nodes_crossed) / sim_duration_s;
    let (mean_step_us, p99_step_us) = summarize_step_us(&mut step_us_samples);
    let direction_flipped_cleanly = saw_forward && saw_reverse;

    let passed = sim_stats.unit_collision_events == 0
        && sim_stats.min_seg_dist_m >= caps.d_phys_m
        && opposing_intrusion_events == 0
        && sudden_stop_target.is_some()
        && backpressure_during_sudden_stop
        && forward_crossed >= 2
        && reverse_crossed >= 1
        && nodes_crossed >= 4
        && direction_flipped_cleanly;

    Ok(Bench1LatencyPoint {
        target_tau_fb_ms,
        observed_tau_max_ms: round3_f32(observed_tau_max_s * 1000.0),
        v_cap_corridor_m_s: round3_f32(last_v_cap_cor),
        v_cap_head_on_m_s: round3_f32(last_v_cap_ho),
        total_nodes: 48,
        nodes_crossed,
        forward_crossed,
        reverse_crossed,
        sim_duration_s,
        throughput_nodes_per_s: round3_f32(throughput),
        min_seg_dist_m: round3_f32(sim_stats.min_seg_dist_m),
        d_phys_m: caps.d_phys_m,
        unit_collision_events: sim_stats.unit_collision_events,
        sudden_stop_injected: sudden_stop_target.is_some(),
        backpressure_during_sudden_stop,
        opposing_intrusion_events,
        direction_flipped_cleanly,
        infeasible_hold_events: diag.infeasible_hold_events_total,
        mean_step_us,
        p99_step_us,
        passed,
    })
}

/// Runs Bench 2 (48-node 3-layer 3D surface quota rebalance + vertical elevator shaft transit +
/// REAL in-world Codex saturated unbuffered deadlock counterexample & 3-phase `StagedSwap` execution).
pub fn run_bench2_surface_shaft_and_codex_deadlock(
    mut mcap: Option<&mut SwarmMcapRecorder<std::io::BufWriter<std::fs::File>>>,
    mcap_t_ns: &mut u64,
) -> Result<Bench2Report, HalError> {
    let caps = CapabilityEnvelope::sim_3d_hover(48);
    let params = caps.to_safety_params();

    // 1. Verify layer altitude gate rejects Delta_z < r_z_cal (0.20 m < 0.35 m).
    let bad_layers = vec![
        TrafficLayer {
            layer_id: 1,
            z_m: 0.50,
            heading_rad: 0.0,
        },
        TrafficLayer {
            layer_id: 2,
            z_m: 0.70,
            heading_rad: 1.57,
        },
    ];
    let invalid_layer_spacing_rejected = matches!(
        validate_layers(&bad_layers, params.r_z_cal_m),
        Err(SwarmError::LayerSeparationViolation { .. })
    );

    // 2. Part A: 48 3D hover nodes across 3 layers (z = 0.50, 1.00, 1.50 m).
    let layers = vec![
        TrafficLayer {
            layer_id: 1,
            z_m: 0.50,
            heading_rad: 0.0,
        },
        TrafficLayer {
            layer_id: 2,
            z_m: 1.00,
            heading_rad: std::f32::consts::FRAC_PI_2,
        },
        TrafficLayer {
            layer_id: 3,
            z_m: 1.50,
            heading_rad: std::f32::consts::PI,
        },
    ];
    let min_layer_sep_m = round3_f32(compute_min_layer_sep(&layers));

    let make_zones = |q1: u16, q2: u16, q3: u16| -> Vec<SurfaceZone> {
        vec![
            SurfaceZone {
                zone_id: 1,
                layer_id: 1,
                polygon_2d: vec![
                    Vec2::new(-2.4, -1.5),
                    Vec2::new(-0.4, -1.5),
                    Vec2::new(-0.4, 1.5),
                    Vec2::new(-2.4, 1.5),
                ],
                target_quota: q1,
                max_capacity: 22,
                staging_reserve: 2,
                priority: 3,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: true,
            },
            SurfaceZone {
                zone_id: 2,
                layer_id: 2,
                polygon_2d: vec![
                    Vec2::new(0.4, -1.5),
                    Vec2::new(2.4, -1.5),
                    Vec2::new(2.4, 1.5),
                    Vec2::new(0.4, 1.5),
                ],
                target_quota: q2,
                max_capacity: 22,
                staging_reserve: 2,
                priority: 2,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: true,
            },
            SurfaceZone {
                zone_id: 3,
                layer_id: 3,
                polygon_2d: vec![
                    Vec2::new(-2.4, -1.5),
                    Vec2::new(-0.4, -1.5),
                    Vec2::new(-0.4, 1.5),
                    Vec2::new(-2.4, 1.5),
                ],
                target_quota: q3,
                max_capacity: 22,
                staging_reserve: 2,
                priority: 2,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: true,
            },
            SurfaceZone {
                zone_id: 4,
                layer_id: 2,
                polygon_2d: vec![
                    Vec2::new(2.8, -1.5),
                    Vec2::new(4.4, -1.5),
                    Vec2::new(4.4, 1.5),
                    Vec2::new(2.8, 1.5),
                ],
                target_quota: 0,
                max_capacity: 18,
                staging_reserve: 0,
                priority: 0,
                overflow: OverflowPolicy::Park,
                is_park_zone: true,
                allow_bidirectional_exchange: false,
            },
        ]
    };

    let sim_cfg = SimPhysicsConfig {
        seed: 2026_0201,
        ring_latency_ms: 5,
        pos_err_rms_m: 0.015,
        tau_act_s: caps.tau_act_s,
        wind_sigma_m_s2: 0.02,
        enable_downwash: true,
        ..SimPhysicsConfig::default()
    };
    let avoid_cfg = AvoidanceConfig {
        is_3d: true,
        geofence: Some(GeofenceBounds {
            min: Vec3::new(-3.5, -2.5, 0.10),
            max: Vec3::new(5.0, 2.5, 2.50),
        }),
        ..AvoidanceConfig::default()
    };

    let mut world = SwarmWorld::new_sim(
        caps.clone(),
        sim_cfg,
        avoid_cfg,
        SwapConfig::default(),
        SwarmRunMode::SimOnly,
    );
    world.set_scenario_label("bench2_surface_3d_shaft");

    for i in 0..48u16 {
        let nid = i + 1;
        let layer_idx = i / 16;
        let local = i % 16;
        let row = local / 4;
        let col = local % 4;
        let z = match layer_idx {
            0 => 0.50,
            1 => 1.00,
            _ => 1.50,
        };
        let x_base = if layer_idx == 1 { 0.65 } else { -2.15 };
        let x = x_base + f32::from(col) * 0.45;
        let y = -1.10 + f32::from(row) * 0.72;
        world.spawn_node(nid, Vec3::new(x, y, z), 0.0);
    }

    // Initial quota: 16 + 16 + 12 = 44 working slots -> 4 excess nodes routed to Park (Zone 4).
    let alloc1 = world.set_surface_quota(layers.clone(), make_zones(16, 16, 12))?;
    let initial_park_overflow_count = alloc1
        .assignments
        .iter()
        .filter(|a| a.is_park_overflow)
        .count() as u16;
    let initial_zone3_assigned = alloc1
        .zone_statuses
        .iter()
        .find(|z| z.zone_id == 3)
        .map(|z| z.assigned_count)
        .unwrap_or(0);

    // Register strict one-way vertical elevator shaft at (0.0, 0.0) between Layer 1 and Layer 3.
    let shaft_id = 20_u16;
    world.define_corridor(CorridorSpec {
        corridor_id: shaft_id,
        kind: CorridorKind::VerticalShaft,
        waypoints: vec![Vec3::new(0.0, 0.0, 0.50), Vec3::new(0.0, 0.0, 1.50)],
        width_m: 0.22,
        direction: CorridorDirection::AlternatingOneWay,
        max_speed_m_s: 0.45,
        handoff_station_id: None,
        alternating_batch_limit: 3,
    })?;

    let asc_nodes: [NodeId; 3] = [4, 8, 12];
    let desc_nodes: [NodeId; 2] = [36, 40];
    let mut shaft_stage = [0u8; 49];
    let mut shaft_transfers_completed: u16 = 0;
    let mut shaft_strict_one_way_verified = true;
    let mut rebalanced_zone3_assigned: u16 = 0;
    let mut dynamic_quota_rebalanced = false;

    let total_ticks: usize = 650; // 13.0 s @ 50 Hz
    let mut step_us_samples = Vec::with_capacity(total_ticks);

    for tick in 0..total_ticks {
        if tick == 100 {
            let alloc2 = world.set_surface_quota(layers.clone(), make_zones(13, 16, 15))?;
            rebalanced_zone3_assigned = alloc2
                .zone_statuses
                .iter()
                .find(|z| z.zone_id == 3)
                .map(|z| z.assigned_count)
                .unwrap_or(0);
            let z1_after = alloc2
                .zone_statuses
                .iter()
                .find(|z| z.zone_id == 1)
                .map(|z| z.assigned_count)
                .unwrap_or(16);
            // Honest rebalance check: actual assigned node counts moved from Zone 1 into Zone 3!
            dynamic_quota_rebalanced =
                rebalanced_zone3_assigned > initial_zone3_assigned && z1_after <= 13;

            for &nid in &asc_nodes {
                let _ = world.grant_ticket(
                    NodeSelector::Explicit(nid),
                    2,
                    TicketRole::Payload,
                    TicketTarget::Position(Vec3::new(0.0, 0.0, 0.50)),
                    0,
                );
                shaft_stage[usize::from(nid)] = 1;
            }
            for &nid in &desc_nodes {
                let _ = world.grant_ticket(
                    NodeSelector::Explicit(nid),
                    2,
                    TicketRole::Payload,
                    TicketTarget::Position(Vec3::new(0.0, 0.0, 1.50)),
                    0,
                );
                shaft_stage[usize::from(nid)] = 1;
            }
        }

        if tick >= 100 {
            // Use scheduler's estimated/predicted positions (NOT oracle sim.true_state) for admission!
            let node_estimates: Vec<(NodeId, Vec3, Vec3, f32)> = world
                .scheduler()
                .nodes()
                .iter()
                .map(|n| (n.node_id, n.pos, n.vel, n.last_tau_fb_s))
                .collect();

            for &nid in &asc_nodes {
                if shaft_stage[usize::from(nid)] == 1 {
                    if let Some(&(_, pos, _, _)) =
                        node_estimates.iter().find(|&&(id, _, _, _)| id == nid)
                    {
                        if pos.xy().norm() < 0.25 && (pos.z - 0.50).abs() < 0.15 {
                            if let Some(sh) = world.scheduler_mut().lines_mut().shaft_mut(shaft_id)
                            {
                                sh.request_transit(nid, true);
                            }
                        }
                    }
                }
            }
            for &nid in &desc_nodes {
                if shaft_stage[usize::from(nid)] == 1 {
                    if let Some(&(_, pos, _, _)) =
                        node_estimates.iter().find(|&&(id, _, _, _)| id == nid)
                    {
                        if pos.xy().norm() < 0.25 && (pos.z - 1.50).abs() < 0.15 {
                            if let Some(sh) = world.scheduler_mut().lines_mut().shaft_mut(shaft_id)
                            {
                                sh.request_transit(nid, false);
                            }
                        }
                    }
                }
            }

            let tau_now = world.diagnostics().tau_max_s.max(0.030);
            let admitted = world
                .scheduler_mut()
                .lines_mut()
                .shaft_mut(shaft_id)
                .and_then(|sh| sh.try_admit(tau_now, &params));
            if let Some((nid, ascending)) = admitted {
                shaft_stage[usize::from(nid)] = 2;
                let dest_z = if ascending { 1.50 } else { 0.50 };
                if let Some(node) = world
                    .scheduler_mut()
                    .nodes_mut()
                    .iter_mut()
                    .find(|n| n.node_id == nid)
                {
                    node.goal = Vec3::new(0.0, 0.0, dest_z);
                }
            }

            let (shaft_dir, occ_copy) = match world
                .scheduler()
                .lines()
                .shafts()
                .iter()
                .find(|s| s.shaft_id == shaft_id)
            {
                Some(sh) => (sh.active_dir, sh.occupants.clone()),
                None => (ActiveFlowDir::Idle, Vec::new()),
            };
            for &(oid, _, _) in &occ_copy {
                let is_asc = asc_nodes.contains(&oid);
                let is_desc = desc_nodes.contains(&oid);
                if (shaft_dir == ActiveFlowDir::Forward && is_desc)
                    || (shaft_dir == ActiveFlowDir::Reverse && is_asc)
                {
                    shaft_strict_one_way_verified = false;
                }
                if let Some(&(_, pos, vel, _)) =
                    node_estimates.iter().find(|&&(id, _, _, _)| id == oid)
                {
                    if let Some(sh) = world.scheduler_mut().lines_mut().shaft_mut(shaft_id) {
                        sh.update_occupant(oid, pos.z, vel.z);
                    }
                    let still_in = world
                        .scheduler()
                        .lines()
                        .shafts()
                        .iter()
                        .find(|s| s.shaft_id == shaft_id)
                        .map(|sh| sh.occupants.iter().any(|&(id, _, _)| id == oid))
                        .unwrap_or(false);
                    if !still_in && shaft_stage[usize::from(oid)] == 2 {
                        shaft_stage[usize::from(oid)] = 3;
                        shaft_transfers_completed = shaft_transfers_completed.saturating_add(1);
                        let dest_z = if is_asc { 1.50 } else { 0.50 };
                        let park_x = if is_asc { -0.55 } else { 0.55 };
                        let park_y = if is_asc {
                            -0.90 + f32::from(shaft_transfers_completed) * 0.45
                        } else {
                            0.50 + f32::from(shaft_transfers_completed) * 0.35
                        };
                        if let Some(node) = world
                            .scheduler_mut()
                            .nodes_mut()
                            .iter_mut()
                            .find(|n| n.node_id == oid)
                        {
                            node.goal = Vec3::new(park_x, park_y, dest_z);
                        }
                    }
                }
            }
        }

        let t0 = Instant::now();
        let _ = world.tick(CTRL_DT_S)?;
        step_us_samples.push(t0.elapsed().as_secs_f64() * 1e6);

        if let Some(rec) = mcap.as_deref_mut() {
            if tick % 12 == 0 {
                let snap = world.snapshot_for_mcap();
                rec.write_frame(*mcap_t_ns, &snap)?;
                *mcap_t_ns = mcap_t_ns.saturating_add(240_000_000);
            }
        }
    }

    let sim_stats = world.sim().stats();
    let (mean_step_us, p99_step_us) = summarize_step_us(&mut step_us_samples);

    // 3. Part B (B10.2): In-world Codex Saturated Unbuffered Deadlock Counterexample +
    //    REAL consumption of StagedSwap { staging_bay_id, steps, receipts } + receipt completion!
    let codex = run_codex_deadlock_counterexample(mcap, mcap_t_ns)?;

    let passed = invalid_layer_spacing_rejected
        && min_layer_sep_m >= params.r_z_cal_m
        && initial_park_overflow_count >= 4
        && dynamic_quota_rebalanced
        && shaft_transfers_completed >= 2
        && shaft_strict_one_way_verified
        && sim_stats.unit_collision_events == 0
        && sim_stats.downwash_events == 0
        && sim_stats.min_seg_dist_m >= caps.d_phys_m
        && codex.unbuffered_returned_deadlock_code
        && codex.zero_partial_locks_on_rollback
        && codex.staged_reserve_1_succeeded
        && codex.staged_swap_phases == 3
        && codex.corridor_transits_verified
        && codex.all_phases_physically_reached
        && codex.final_zones_swapped
        && codex.zero_residual_locks_after_swap
        && codex.staged_swap_collisions == 0;

    Ok(Bench2Report {
        name: "bench2_surface_3d_shaft_and_codex_deadlock".to_owned(),
        provenance: BENCH_PROVENANCE.to_owned(),
        total_nodes: 48,
        layer_count: layers.len() as u16,
        min_layer_sep_m,
        required_rz_cal_m: params.r_z_cal_m,
        invalid_layer_spacing_rejected,
        initial_park_overflow_count,
        initial_zone3_assigned,
        rebalanced_zone3_assigned,
        dynamic_quota_rebalanced,
        shaft_transfers_completed,
        shaft_strict_one_way_verified,
        min_seg_dist_m: round3_f32(sim_stats.min_seg_dist_m),
        d_phys_m: caps.d_phys_m,
        unit_collision_events: sim_stats.unit_collision_events,
        downwash_events: sim_stats.downwash_events,
        codex_unbuffered_returned_deadlock_code: codex.unbuffered_returned_deadlock_code,
        codex_deadlock_code: codex.deadlock_code,
        codex_zero_partial_locks_on_rollback: codex.zero_partial_locks_on_rollback,
        codex_staged_reserve_1_succeeded: codex.staged_reserve_1_succeeded,
        codex_staged_swap_phases: codex.staged_swap_phases,
        codex_corridor_transits_verified: codex.corridor_transits_verified,
        codex_corridor_transits_completed: codex.corridor_transits_completed,
        codex_all_phases_physically_reached: codex.all_phases_physically_reached,
        codex_final_zones_swapped: codex.final_zones_swapped,
        codex_zero_residual_locks_after_swap: codex.zero_residual_locks_after_swap,
        codex_staged_swap_collisions: codex.staged_swap_collisions,
        mean_step_us,
        p99_step_us,
        passed,
    })
}

struct CodexCounterexampleOutcome {
    unbuffered_returned_deadlock_code: bool,
    deadlock_code: String,
    zero_partial_locks_on_rollback: bool,
    staged_reserve_1_succeeded: bool,
    staged_swap_phases: usize,
    corridor_transits_verified: bool,
    corridor_transits_completed: u16,
    all_phases_physically_reached: bool,
    final_zones_swapped: bool,
    zero_residual_locks_after_swap: bool,
    staged_swap_collisions: u64,
}

/// B10.2 + R2-B05: Executes the Codex saturated unbuffered deadlock counterexample AND the 3-phase
/// `StagedSwap` recovery inside the **exact same `SwarmWorld`** (with registered Zone 101,
/// Zone 102, NarrowGate Corridor 100, and staging bays):
/// - Consumes the planner's exact `steps` and `receipts`;
/// - For EVERY phase where `step.via_corridor == Some(cid)`, actually enqueues `step.node_id`
///   into Corridor `cid`, verifies physical admission into `corridor.occupants` and full traversal
///   across Corridor `cid` to exit before continuing to `target` (never bypassing the corridor!);
/// - NEVER mutates `n.current_zone` manually — relies strictly on `SwarmScheduler::step` geometric
///   containment updates and the canonical transaction transitions:
///   `advance_staged_swap_phase1(first_tx_id)` -> `complete_migration_receipt(second_tx_id)` ->
///   `complete_migration_receipt(first_tx_id)`!
fn run_codex_deadlock_counterexample(
    mut mcap: Option<&mut SwarmMcapRecorder<std::io::BufWriter<std::fs::File>>>,
    mcap_t_ns: &mut u64,
) -> Result<CodexCounterexampleOutcome, HalError> {
    let caps = CapabilityEnvelope::sim_2d_diff_drive(2);
    let mut world = SwarmWorld::new_sim(
        caps,
        SimPhysicsConfig {
            seed: 2026_0299,
            ring_latency_ms: 5,
            pos_err_rms_m: 0.015,
            wind_sigma_m_s2: 0.02,
            ..SimPhysicsConfig::default()
        },
        AvoidanceConfig::default(),
        // Transactional StagedSwap nodes carry pinned per-node resource assignments; disable
        // anonymous-pool online goal swapping so Node 1 & Node 2 cannot trade StagingBay/ZoneQuota goals.
        SwapConfig {
            max_swaps_per_tick: 0,
            ..SwapConfig::default()
        },
        SwarmRunMode::SimOnly,
    );
    world.set_scenario_label("bench2_codex_staged_swap");
    world.spawn_node(1, Vec3::new(-1.0, 0.0, 0.0), 0.0);
    world.spawn_node(2, Vec3::new(1.0, 0.0, 0.0), std::f32::consts::PI);

    let zone101_poly = vec![
        Vec2::new(-1.5, -0.5),
        Vec2::new(-0.5, -0.5),
        Vec2::new(-0.5, 0.5),
        Vec2::new(-1.5, 0.5),
    ];
    let zone102_poly = vec![
        Vec2::new(0.5, -0.5),
        Vec2::new(1.5, -0.5),
        Vec2::new(1.5, 0.5),
        Vec2::new(0.5, 0.5),
    ];

    let layer = vec![TrafficLayer {
        layer_id: 1,
        z_m: 0.0,
        heading_rad: 0.0,
    }];
    let make_ab_zones = |staging_reserve: u16| {
        vec![
            SurfaceZone {
                zone_id: 101,
                layer_id: 1,
                polygon_2d: zone101_poly.clone(),
                target_quota: 1,
                max_capacity: 1 + staging_reserve,
                staging_reserve,
                priority: 2,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: true,
            },
            SurfaceZone {
                zone_id: 102,
                layer_id: 1,
                polygon_2d: zone102_poly.clone(),
                target_quota: 1,
                max_capacity: 1 + staging_reserve,
                staging_reserve,
                priority: 2,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: true,
            },
        ]
    };

    // Case 1: staging_reserve = 0 (both zones saturated at 1/1, narrow gate 100)
    let _ = world.set_surface_quota(layer.clone(), make_ab_zones(0))?;
    world.define_corridor(CorridorSpec {
        corridor_id: 100,
        kind: CorridorKind::NarrowGate,
        waypoints: vec![Vec3::new(-0.5, 0.0, 0.0), Vec3::new(0.5, 0.0, 0.0)],
        width_m: 0.20,
        direction: CorridorDirection::AlternatingOneWay,
        max_speed_m_s: 0.40,
        handoff_station_id: None,
        alternating_batch_limit: 1,
    })?;

    let swap_reqs = [
        MigrationRequest {
            node_id: 1,
            from_zone: 101,
            to_zone: 102,
            via_corridor: Some(100),
            station_id: None,
        },
        MigrationRequest {
            node_id: 2,
            from_zone: 102,
            to_zone: 101,
            via_corridor: Some(100),
            station_id: None,
        },
    ];
    let deadlock_res = world.scheduler_mut().plan_cross_zone_batch(&swap_reqs);
    let (unbuffered_returned_deadlock_code, deadlock_code) = match deadlock_res {
        Err(SwarmError::InfeasibleDeadlock { code, .. }) => (code == ERR_INFEASIBLE_DEADLOCK, code),
        _ => (false, "UNEXPECTED_OK_OR_OTHER_ERR".to_owned()),
    };
    let zero_partial_locks_on_rollback = world
        .scheduler()
        .transactions()
        .zones()
        .iter()
        .all(|z| z.reserved_incoming.is_empty() && z.staging_occupants.is_empty());

    // Case 2: Add staging_reserve = 1 in the SAME world and execute the planner's exact StagedSwap!
    let _ = world.set_surface_quota(layer, make_ab_zones(1))?;
    let staged_outcome = world.scheduler_mut().plan_cross_zone_batch(&swap_reqs)?;
    let (staged_reserve_1_succeeded, mut steps, receipts) = match staged_outcome {
        TransactionOutcome::StagedSwap {
            steps, receipts, ..
        } => (true, steps, receipts),
        _ => (false, Vec::new(), Vec::new()),
    };
    let staged_swap_phases = steps.len();
    steps.sort_by_key(|s| s.phase);

    // Map planner `ResourceId`s to exact physical coordinates inside Zone 101 / Zone 102 / StagingBay.
    let resource_pos = |res: ResourceId| -> Vec3 {
        match res {
            ResourceId::ZoneQuota(101) => Vec3::new(-1.0, 0.0, 0.0),
            ResourceId::ZoneQuota(102) => Vec3::new(1.0, 0.0, 0.0),
            ResourceId::ZoneQuota(_) => Vec3::ZERO,
            ResourceId::StagingBay(101) => Vec3::new(-0.95, 0.38, 0.0),
            ResourceId::StagingBay(_) => Vec3::new(0.95, 0.38, 0.0),
            ResourceId::CorridorEntry(_) | ResourceId::StationLock(_) => Vec3::ZERO,
        }
    };

    // Hold each node at its current slot until its planned phase executes.
    for n in world.scheduler_mut().nodes_mut() {
        n.goal = n.pos;
    }

    let mut all_phases_physically_reached = staged_reserve_1_succeeded && !steps.is_empty();
    let mut corridor_transits_completed: u16 = 0;
    let mut completed_tx_ids: Vec<u64> = Vec::new();
    let mut phase1_advanced = false;

    for step in &steps {
        let target = resource_pos(step.to_resource);
        if let Some(n) = world
            .scheduler_mut()
            .nodes_mut()
            .iter_mut()
            .find(|n| n.node_id == step.node_id)
        {
            n.goal = target;
        }

        // R2-B05: Whenever `step.via_corridor == Some(cid)`, MUST actually enqueue into Corridor
        // `cid` and verify real physical admission into `corridor.occupants` and full traversal!
        let needs_corridor = step.via_corridor;
        if let Some(cid) = needs_corridor {
            let curr_pos = world
                .scheduler()
                .nodes()
                .iter()
                .find(|n| n.node_id == step.node_id)
                .map(|n| n.pos)
                .unwrap_or(Vec3::ZERO);
            let fwd = world
                .scheduler()
                .corridor(cid)
                .ok_or_else(|| HalError::InvalidConfig(format!("missing corridor {cid}")))?
                .resolve_direction(curr_pos, target)?;
            let enq_ok =
                world
                    .scheduler_mut()
                    .lines_mut()
                    .enqueue_exclusive(cid, step.node_id, fwd);
            if !enq_ok {
                all_phases_physically_reached = false;
            }
        }

        let mut entered_corridor = needs_corridor.is_none();
        let mut exited_corridor = needs_corridor.is_none();
        let mut arrived = false;
        for phase_tick in 0..900usize {
            let _ = world.tick(CTRL_DT_S)?;
            if let Some(rec) = mcap.as_deref_mut() {
                if phase_tick % 20 == 0 {
                    let snap = world.snapshot_for_mcap();
                    rec.write_frame(*mcap_t_ns, &snap)?;
                    *mcap_t_ns = mcap_t_ns.saturating_add(400_000_000);
                }
            }
            if let Some(cid) = needs_corridor {
                let in_occ = world
                    .scheduler()
                    .corridor(cid)
                    .map(|c| c.occupants.iter().any(|o| o.node_id == step.node_id))
                    .unwrap_or(false);
                if in_occ {
                    entered_corridor = true;
                } else if entered_corridor {
                    exited_corridor = true;
                }
            }
            if exited_corridor {
                if let Some((true_pos, vel, _)) = world.sim().true_state(step.node_id) {
                    if true_pos.dist(target) < 0.08 && vel.norm() < 0.12 {
                        arrived = true;
                        break;
                    }
                }
            }
        }
        if needs_corridor.is_some() && entered_corridor && exited_corridor {
            corridor_transits_completed = corridor_transits_completed.saturating_add(1);
        }
        if !arrived || !entered_corridor || !exited_corridor {
            all_phases_physically_reached = false;
        }

        // Advance transaction state machine in strict 3-phase order (NEVER manually mutate `current_zone`!):
        // Phase 1 (arrival at StagingBay): `advance_staged_swap_phase1(first_tx_id)`
        // Phase 2 & 3 (arrival at ZoneQuota): `complete_migration_receipt(tx_id)`
        match step.to_resource {
            ResourceId::StagingBay(_) => {
                if let Some(first_rec) = receipts.iter().find(|r| r.node_id == step.node_id) {
                    world
                        .scheduler_mut()
                        .advance_staged_swap_phase1(first_rec.tx_id)?;
                    phase1_advanced = true;
                }
            }
            ResourceId::ZoneQuota(dest_zone) => {
                for r in &receipts {
                    if r.node_id == step.node_id
                        && r.to_zone == dest_zone
                        && !completed_tx_ids.contains(&r.tx_id)
                        && world.scheduler_mut().complete_migration_receipt(r.tx_id)
                    {
                        completed_tx_ids.push(r.tx_id);
                    }
                }
            }
            _ => {}
        }
    }

    // Verify physical final positions sit strictly inside the swapped target zone polygons AND
    // that `SwarmScheduler::step`'s automatic geometric `current_zone` matches without manual writes!
    let p1 = world.sim().true_state(1).map(|(p, _, _)| p.xy());
    let p2 = world.sim().true_state(2).map(|(p, _, _)| p.xy());
    let geom_z1 = world
        .scheduler()
        .nodes()
        .iter()
        .find(|n| n.node_id == 1)
        .and_then(|n| n.current_zone);
    let geom_z2 = world
        .scheduler()
        .nodes()
        .iter()
        .find(|n| n.node_id == 2)
        .and_then(|n| n.current_zone);
    let final_zones_swapped = p1
        .map(|xy| point_in_polygon_2d(xy, &zone102_poly))
        .unwrap_or(false)
        && p2
            .map(|xy| point_in_polygon_2d(xy, &zone101_poly))
            .unwrap_or(false)
        && geom_z1 == Some(102)
        && geom_z2 == Some(101);

    // Verify all transaction receipts completed and zero residual locks remain!
    let zones = world.scheduler().transactions().zones();
    let z101_ok = zones
        .iter()
        .find(|z| z.zone_id == 101)
        .map(|z| {
            z.occupants == vec![2]
                && z.reserved_incoming.is_empty()
                && z.staging_occupants.is_empty()
        })
        .unwrap_or(false);
    let z102_ok = zones
        .iter()
        .find(|z| z.zone_id == 102)
        .map(|z| {
            z.occupants == vec![1]
                && z.reserved_incoming.is_empty()
                && z.staging_occupants.is_empty()
        })
        .unwrap_or(false);
    let zero_residual_locks_after_swap = phase1_advanced
        && completed_tx_ids.len() == receipts.len()
        && !receipts.is_empty()
        && z101_ok
        && z102_ok;
    let corridor_transits_verified = corridor_transits_completed >= 2;

    Ok(CodexCounterexampleOutcome {
        unbuffered_returned_deadlock_code,
        deadlock_code,
        zero_partial_locks_on_rollback,
        staged_reserve_1_succeeded,
        staged_swap_phases,
        corridor_transits_verified,
        corridor_transits_completed,
        all_phases_physically_reached,
        final_zones_swapped,
        zero_residual_locks_after_swap,
        staged_swap_collisions: world.sim().stats().unit_collision_events,
    })
}

/// Runs Bench 3 (20 mobile nodes + protected `SO-101` cylinder `r=0.42 m, z in [0, 0.50 m]` +
/// realistic coasting link-kill of 2 nodes validating `StaticObstacleLock` chassis enclosure +
/// replacement dispatch + equal high-priority head-on pair encounter).
pub fn run_bench3_point_obstacle_lock_and_so101(
    mut mcap: Option<&mut SwarmMcapRecorder<std::io::BufWriter<std::fs::File>>>,
    mcap_t_ns: &mut u64,
) -> Result<Bench3Report, HalError> {
    let caps = CapabilityEnvelope::sim_2d_diff_drive(20);
    let sim_cfg = SimPhysicsConfig {
        seed: 2026_0303,
        ring_latency_ms: 10,
        pos_err_rms_m: 0.015,
        tau_act_s: caps.tau_act_s,
        wind_sigma_m_s2: 0.02,
        enable_downwash: false,
        ..SimPhysicsConfig::default()
    };
    let avoid_cfg = AvoidanceConfig {
        is_3d: false,
        chiral_bias_ratio: 0.16,
        geofence: Some(GeofenceBounds {
            min: Vec3::new(-3.0, -3.0, -0.5),
            max: Vec3::new(3.0, 3.0, 1.5),
        }),
        ..AvoidanceConfig::default()
    };

    let mut world = SwarmWorld::new_sim(
        caps.clone(),
        sim_cfg,
        avoid_cfg,
        SwapConfig::default(),
        SwarmRunMode::SimOnly,
    );
    world.set_scenario_label("bench3_point_so101_obstacle_lock");

    // Attach protected SO-101 workspace cylinder at origin (r = 0.42 m, z in [0.0, 0.50 m]).
    let so101 = So101ExclusionAdapter::new("so101-desk-arm", 0.0, 0.0);
    world.attach_so101(so101.clone())?;

    // Equal high-priority pair (Nodes 1 & 2, both priority = 3 Payload, issued simultaneously at t = 0).
    let key1 = OrderKey::mobile(1, 3, 0);
    let key2 = OrderKey::mobile(2, 3, 0);
    let equal_priority_alpha_pair = orca_responsibility(&key1, &key2);
    let equal_priority_single_width_resolved = matches!(
        resolve_single_width_conflict(&key1, &key2),
        SingleWidthDecision::AProceedsBYields
    );

    world.spawn_node(1, Vec3::new(-1.10, 0.90, 0.0), 0.0);
    world.spawn_node(2, Vec3::new(1.10, 0.90, 0.0), std::f32::consts::PI);

    // Remaining 18 nodes (3..=20) placed cleanly on two non-overlapping concentric arcs
    // strictly outside the SO-101 cylinder (r >= 0.90 m) and below the y=0.90 priority lane.
    let mut ring_goals: Vec<(NodeId, Vec3)> = Vec::with_capacity(18);
    for idx in 0..18u16 {
        let nid = idx + 3;
        let (ring_r, local_idx, local_n) = if idx < 8 {
            (0.95_f32, idx, 8_u16)
        } else {
            (1.50_f32, idx - 8, 10_u16)
        };
        let frac = (f32::from(local_idx) + 0.5) / f32::from(local_n);
        let angle = -std::f32::consts::PI * (0.92 - 0.84 * frac);
        let safe_start = Vec3::new(ring_r * angle.cos(), ring_r * angle.sin(), 0.0);
        world.spawn_node(nid, safe_start, 0.0);
        let goal = Vec3::new(-safe_start.x, (safe_start.y + 0.25).min(-0.15), 0.0);
        ring_goals.push((nid, goal));
    }

    world.grant_ticket(
        NodeSelector::Explicit(1),
        3,
        TicketRole::Payload,
        TicketTarget::Position(Vec3::new(1.10, 0.90, 0.0)),
        0,
    )?;
    world.grant_ticket(
        NodeSelector::Explicit(2),
        3,
        TicketRole::Payload,
        TicketTarget::Position(Vec3::new(-1.10, 0.90, 0.0)),
        0,
    )?;

    let mut rng = SimRng::from_seed(2026_0303);
    let pick_a = 3 + (rng.next_u64() % 8) as NodeId;
    let pick_b = 11 + (rng.next_u64() % 8) as NodeId;
    let killed_node_ids = vec![pick_a, pick_b];

    for &(nid, goal) in &ring_goals {
        if killed_node_ids.contains(&nid) {
            let _ = world.grant_ticket(
                NodeSelector::Explicit(nid),
                2,
                TicketRole::PrecisionSensor,
                TicketTarget::Position(goal),
                0,
            );
        } else if let Some(n) = world
            .scheduler_mut()
            .nodes_mut()
            .iter_mut()
            .find(|n| n.node_id == nid)
        {
            n.goal = goal;
        }
    }

    let mut min_so101_clearance_m = f32::INFINITY;
    let mut so101_intrusion_events: u64 = 0;
    let mut ai_clear_lock_rejected = false;
    let mut frozen_lock_ids: Vec<u32> = Vec::new();
    let mut replacements_dispatched: u16 = 0;
    let mut dispatch_attempted = false;

    let total_ticks: usize = 550; // 11.0 seconds @ 50 Hz
    let mut step_us_samples = Vec::with_capacity(total_ticks);

    for tick in 0..total_ticks {
        if tick == 50 {
            for &kid in &killed_node_ids {
                world.sim_mut().kill_node_comms(kid);
            }
        }

        let t0 = Instant::now();
        let (_step_out, newly_frozen) = world.tick(CTRL_DT_S)?;
        step_us_samples.push(t0.elapsed().as_secs_f64() * 1e6);

        for lock in newly_frozen {
            frozen_lock_ids.push(lock.lock_id);
        }

        if !dispatch_attempted && frozen_lock_ids.len() >= 2 {
            let ai_res =
                world.confirm_physical_clearance(frozen_lock_ids[0], &ResetAuthorization::AiAgent);
            ai_clear_lock_rejected = matches!(ai_res, Err(HalError::AiCannotClearObstacleLock));

            let lock_infos: Vec<(Vec3, f32)> = world
                .scheduler()
                .points()
                .obstacle_locks()
                .iter()
                .map(|l| (l.center, l.radius_xy_m))
                .collect();
            for (k, &(center, lock_r)) in lock_infos.iter().take(2).enumerate() {
                if let Some(repl) = world.scheduler_mut().nodes_mut().iter_mut().find(|n| {
                    n.node_id > 2
                        && n.lifecycle == NodeLifecycleState::Active
                        && !killed_node_ids.contains(&n.node_id)
                        && (n.node_id as usize) % 2 == k
                }) {
                    let offset = lock_r + caps.r_xy_m + 0.14;
                    let candidates = [
                        Vec3::new(center.x + offset, center.y - offset * 0.5, 0.0),
                        Vec3::new(center.x - offset, center.y - offset * 0.5, 0.0),
                        Vec3::new(center.x, center.y - offset, 0.0),
                    ];
                    if let Some(&chosen) = candidates
                        .iter()
                        .find(|&&c| so101.clearance_m(c, caps.r_xy_m) > 0.15)
                    {
                        repl.goal = chosen;
                        replacements_dispatched = replacements_dispatched.saturating_add(1);
                    }
                }
            }
            dispatch_attempted = true;
        }

        for (_, pos, _, _, _) in world.sim().all_true_states() {
            let clr = so101.clearance_m(pos, caps.r_xy_m);
            if clr < min_so101_clearance_m {
                min_so101_clearance_m = clr;
            }
            if clr < 0.0 {
                so101_intrusion_events = so101_intrusion_events.saturating_add(1);
            }
        }

        if let Some(rec) = mcap.as_deref_mut() {
            if tick % 10 == 0 {
                let snap = world.snapshot_for_mcap();
                rec.write_frame(*mcap_t_ns, &snap)?;
                *mcap_t_ns = mcap_t_ns.saturating_add(200_000_000);
            }
        }
    }

    // B09/Bench 3 honesty check: verify EVERY frozen StaticObstacleLock encloses the killed node's
    // true final stopped physical chassis AFTER realistic 300ms watchdog coasting + braking!
    let mut all_locks_enclose_true_stalled_bodies = !frozen_lock_ids.is_empty();
    for lock in world.scheduler().points().obstacle_locks() {
        if let Some(src_nid) = lock.source_node_id {
            if let Some((true_final_pos, _, _)) = world.sim().true_state(src_nid) {
                let edge_dist = true_final_pos.xy().dist(lock.center.xy()) + caps.r_xy_m;
                if edge_dist > lock.radius_xy_m + 1e-4 {
                    all_locks_enclose_true_stalled_bodies = false;
                }
            }
        }
    }

    // Selective single-lock clearance check: clearing lock #1 MUST remove ONLY lock #1 and retain lock #2!
    let mut human_clear_lock_verified = false;
    let mut selective_single_lock_clear_verified = false;
    if frozen_lock_ids.len() >= 2 {
        let lock_1 = frozen_lock_ids[0];
        let lock_2 = frozen_lock_ids[1];
        let cleared = world.confirm_physical_clearance(
            lock_1,
            &ResetAuthorization::HumanOperator {
                confirmation_token: "bench3-operator-cleared".to_owned(),
            },
        )?;
        human_clear_lock_verified = cleared.is_some();
        let remaining = world.scheduler().points().obstacle_locks();
        let lock_1_gone = !remaining.iter().any(|l| l.lock_id == lock_1);
        let lock_2_kept = remaining.iter().any(|l| l.lock_id == lock_2);
        selective_single_lock_clear_verified = lock_1_gone && lock_2_kept;
    }

    let p1 = world
        .sim()
        .true_state(1)
        .map(|(p, _, _)| p.x)
        .unwrap_or(-1.0);
    let p2 = world
        .sim()
        .true_state(2)
        .map(|(p, _, _)| p.x)
        .unwrap_or(1.0);
    let equal_priority_pair_crossed = p1 > 0.25 && p2 < -0.25;

    let killed_nodes_isolated = killed_node_ids
        .iter()
        .filter(|&&kid| {
            world
                .scheduler()
                .nodes()
                .iter()
                .find(|n| n.node_id == kid)
                .map(|n| {
                    n.lifecycle == NodeLifecycleState::Isolated && n.active_ticket_id.is_none()
                })
                .unwrap_or(false)
        })
        .count() as u16;

    let sim_stats = world.sim().stats();
    let sup_metrics = world.supervisor_metrics();
    let (mean_step_us, p99_step_us) = summarize_step_us(&mut step_us_samples);

    let passed = killed_nodes_isolated == 2
        && sup_metrics.frozen_locks_created >= 2
        && all_locks_enclose_true_stalled_bodies
        && replacements_dispatched >= 1
        && ai_clear_lock_rejected
        && human_clear_lock_verified
        && selective_single_lock_clear_verified
        && sim_stats.stalled_collision_events == 0
        && sim_stats.unit_collision_events == 0
        && sim_stats.min_seg_dist_m >= caps.d_phys_m
        && so101_intrusion_events == 0
        && min_so101_clearance_m >= 0.0
        && (equal_priority_alpha_pair.0 - 0.5).abs() < 1e-6
        && (equal_priority_alpha_pair.1 - 0.5).abs() < 1e-6
        && equal_priority_single_width_resolved
        && equal_priority_pair_crossed;

    Ok(Bench3Report {
        name: "bench3_point_obstacle_lock_and_so101".to_owned(),
        provenance: BENCH_PROVENANCE.to_owned(),
        total_nodes: 20,
        killed_node_ids,
        killed_nodes_isolated,
        frozen_obstacle_locks_created: sup_metrics.frozen_locks_created,
        all_locks_enclose_true_stalled_bodies,
        replacements_dispatched,
        ai_clear_lock_rejected,
        human_clear_lock_verified,
        selective_single_lock_clear_verified,
        min_dist_to_stalled_m: round3_f32(sim_stats.min_dist_to_stalled_m),
        stalled_collision_events: sim_stats.stalled_collision_events,
        so101_radius_m: so101.radius_m,
        so101_z_max_m: so101.z_max_m,
        min_so101_clearance_m: round3_f32(min_so101_clearance_m),
        so101_intrusion_events,
        equal_priority_alpha_pair,
        equal_priority_single_width_resolved,
        equal_priority_pair_crossed,
        min_seg_dist_m: round3_f32(sim_stats.min_seg_dist_m),
        d_phys_m: caps.d_phys_m,
        unit_collision_events: sim_stats.unit_collision_events,
        mean_step_us,
        p99_step_us,
        passed,
    })
}

/// Executes the selected Phase S0.1 benchmark suite(s) and optionally exports & self-validates
/// a standard Foxglove Studio `.mcap` recording containing `/swarm/scene` and `/swarm/poses`.
pub fn run_bench_suite(
    selector: BenchSelector,
    mcap_out: Option<&Path>,
) -> Result<SwarmBenchSuiteReport, HalError> {
    let mut mcap_recorder = match mcap_out {
        Some(p) => Some(SwarmMcapRecorder::create(p)?),
        None => None,
    };
    let mut mcap_t_ns: u64 = 1_000_000_000;

    let bench1 = if matches!(selector, BenchSelector::All | BenchSelector::Bench1) {
        Some(run_bench1_line_latency_sweep(
            mcap_recorder.as_mut(),
            &mut mcap_t_ns,
        )?)
    } else {
        None
    };

    let bench2 = if matches!(selector, BenchSelector::All | BenchSelector::Bench2) {
        Some(run_bench2_surface_shaft_and_codex_deadlock(
            mcap_recorder.as_mut(),
            &mut mcap_t_ns,
        )?)
    } else {
        None
    };

    let bench3 = if matches!(selector, BenchSelector::All | BenchSelector::Bench3) {
        Some(run_bench3_point_obstacle_lock_and_so101(
            mcap_recorder.as_mut(),
            &mut mcap_t_ns,
        )?)
    } else {
        None
    };

    let (mcap_path, mcap_validation) = if let Some(rec) = mcap_recorder {
        let _ = rec.finish()?;
        if let Some(p) = mcap_out {
            let val = validate_swarm_mcap_file(p)?;
            (Some(p.display().to_string()), Some(val))
        } else {
            (None, None)
        }
    } else {
        (None, None)
    };

    let all_passed = bench1.as_ref().map(|b| b.passed).unwrap_or(true)
        && bench2.as_ref().map(|b| b.passed).unwrap_or(true)
        && bench3.as_ref().map(|b| b.passed).unwrap_or(true)
        && mcap_validation.as_ref().map(|v| v.valid).unwrap_or(true);

    Ok(SwarmBenchSuiteReport {
        provenance: BENCH_PROVENANCE.to_owned(),
        disclaimer: "OFFLINE_SIMULATION_ONLY: All metrics are numerical simulation benchmarks using SimPhysicsAdapter (ported from sim_core.c with min_sync_dist2); zero physical multi-robot swarm hardware tests have been run yet.".to_owned(),
        bench1,
        bench2,
        bench3,
        mcap_path,
        mcap_validation,
        all_passed,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bench1_48_node_narrow_gate_latency_sweep_passes() {
        let mut t_ns = 1_000_000_000;
        let rep = run_bench1_line_latency_sweep(None, &mut t_ns).unwrap();
        assert_eq!(rep.provenance, BENCH_PROVENANCE);
        assert_eq!(rep.sweep_points.len(), 4);
        assert!(
            rep.speed_cap_strictly_monotonic,
            "v_cap should decrease monotonically with latency: {:?}",
            rep.sweep_points
        );
        assert!(
            rep.all_zero_collisions,
            "expected zero collisions across latency sweep: {:?}",
            rep.sweep_points
        );
        assert!(
            rep.all_zero_opposing_intrusions,
            "expected zero opposing intrusions: {:?}",
            rep.sweep_points
        );
        assert!(
            rep.all_backpressure_verified,
            "expected 1D-CBF backpressure during sudden stop: {:?}",
            rep.sweep_points
        );
        assert!(rep.passed, "bench1 failed: {rep:#?}");
    }

    #[test]
    fn bench2_48_node_3d_surface_shaft_and_codex_deadlock_passes() {
        let mut t_ns = 1_000_000_000;
        let rep = run_bench2_surface_shaft_and_codex_deadlock(None, &mut t_ns).unwrap();
        assert!(rep.invalid_layer_spacing_rejected);
        assert!(rep.min_layer_sep_m >= rep.required_rz_cal_m);
        assert!(rep.dynamic_quota_rebalanced);
        assert_eq!(rep.downwash_events, 0);
        assert!(rep.codex_unbuffered_returned_deadlock_code);
        assert_eq!(rep.codex_deadlock_code, ERR_INFEASIBLE_DEADLOCK);
        assert!(rep.codex_zero_partial_locks_on_rollback);
        assert!(rep.codex_staged_reserve_1_succeeded);
        assert_eq!(rep.codex_staged_swap_phases, 3);
        assert!(rep.codex_corridor_transits_verified);
        assert!(rep.codex_corridor_transits_completed >= 2);
        assert!(rep.codex_all_phases_physically_reached);
        assert!(rep.codex_final_zones_swapped);
        assert!(rep.codex_zero_residual_locks_after_swap);
        assert_eq!(rep.codex_staged_swap_collisions, 0);
        assert_eq!(rep.unit_collision_events, 0);
        assert!(rep.passed, "bench2 failed: {rep:#?}");
    }

    #[test]
    fn bench3_20_node_point_obstacle_lock_and_so101_passes() {
        let mut t_ns = 1_000_000_000;
        let rep = run_bench3_point_obstacle_lock_and_so101(None, &mut t_ns).unwrap();
        assert_eq!(rep.killed_nodes_isolated, 2);
        assert!(rep.frozen_obstacle_locks_created >= 2);
        assert!(rep.all_locks_enclose_true_stalled_bodies);
        assert!(rep.replacements_dispatched >= 1);
        assert!(rep.ai_clear_lock_rejected);
        assert!(rep.human_clear_lock_verified);
        assert!(rep.selective_single_lock_clear_verified);
        assert_eq!(rep.stalled_collision_events, 0);
        assert_eq!(rep.so101_intrusion_events, 0);
        assert_eq!(rep.unit_collision_events, 0);
        assert!(rep.equal_priority_pair_crossed);
        assert!(rep.passed, "bench3 failed: {rep:#?}");
    }

    #[test]
    fn full_bench_suite_exports_and_validates_mcap_v0() {
        let out =
            std::env::temp_dir().join(format!("rwc-swarm-hal-suite-{}.mcap", std::process::id()));
        let _ = std::fs::remove_file(&out);
        let rep = run_bench_suite(BenchSelector::All, Some(&out)).unwrap();
        assert!(rep.all_passed, "suite failed: {rep:#?}");
        let val = rep.mcap_validation.as_ref().unwrap();
        assert!(val.valid);
        assert_eq!(val.channel_count, 2);
        assert!(val.topics.contains(&"/swarm/scene".to_owned()));
        assert!(val.topics.contains(&"/swarm/poses".to_owned()));
        assert!(val.message_count >= 40);
        if let Ok(json_str) = serde_json::to_string_pretty(&rep) {
            println!("=== S0.1 BENCH SUITE REPORT (POST-CODEX HARDENING) ===\n{json_str}");
        }
        let _ = std::fs::remove_file(&out);
    }
}
