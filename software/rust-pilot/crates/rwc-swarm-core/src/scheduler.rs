//! Unified L1 `SwarmScheduler` combining surface, line, point, cross-resource transaction,
//! Smith prediction, anisotropic ORCA/PGS avoidance, and 3-gate online swap optimization.
//!
//! Enforces strict safety & transaction invariants:
//! - E-STOP write lock across Surface, Line, Ticket, and ExclusionZone APIs;
//! - Protected exclusion zones (e.g. L3-mounted SO-101 cylinder) immutable from AI paths;
//! - `TicketRole::RtbCharge` restricted to trusted `inject_l3_rtb_ticket`;
//! - Full pre-commit eligibility + corridor validation before mutating transaction locks;
//! - `tx_id`-keyed receipt tracking with idempotent cleanup on replacement, expiry, completion, and isolation;
//! - Queued corridor waiters route strictly to corridor entrance (never through walls);
//! - Post-ORCA hard longitudinal 1D-CBF velocity clamp for corridor occupants;
//! - Telemetry staleness aging and post-L3 reflex command writeback into `SmithPredictor`.

use alloc::string::String;
use alloc::vec::Vec;

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

use crate::avoidance::{
    nh_orca_map, AvoidanceConfig, AvoidanceOutput, AvoidanceWorkspace, DiffDriveCommand,
    DiffDriveParams, SolverStatus,
};
use crate::line::{CorridorRuntime, CorridorSpec, LineManager};
use crate::math::Vec3;
use crate::point::{PointManager, StaticObstacleLock, Ticket, TicketRole, TicketTarget};
use crate::safety::{effective_tau_fb_s, v_cap_corridor, v_cap_head_on, SmithPredictor};
use crate::surface::{SurfaceAllocation, SurfaceManager, SurfaceZone, TrafficLayer};
use crate::swap::{evaluate_and_apply_online_swaps, SwapConfig, SwapRecord};
use crate::transaction::{
    CorridorResourceState, MigrationRequest, ReservationReceipt, TransactionOutcome,
    TransactionPlanner, ZoneResourceState,
};
use crate::types::{
    CorridorId, ExclusionZone, HumanHandState, LockId, NodeId, NodeLifecycleState, NodeMotionKind,
    NodeState, NodeTelemetry, SafetyParams, SwarmError, TicketId,
};

/// Selector used by L0 `swarm_grant_ticket` to pick a target node.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum NodeSelector {
    /// Automatically pick the nearest eligible active node to the ticket target.
    AutoNearest,
    /// Target an explicit node by `NodeId`.
    Explicit(NodeId),
}

/// Result returned when granting a logical point ticket (with optional cross-resource receipt).
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct GrantTicketResult {
    pub ticket: Ticket,
    pub transaction: Option<TransactionOutcome>,
}

/// Per-node velocity / diff-drive command produced by `SwarmScheduler::step`.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct NodeCommand {
    pub node_id: NodeId,
    pub velocity: Vec3,
    pub diff_drive: Option<DiffDriveCommand>,
    pub status: SolverStatus,
    pub active_constraints: u8,
    pub min_ttc_s: f32,
    pub chiral_applied: bool,
    /// Active corridor 1D-CBF longitudinal speed cap (m/s) when traversing a corridor (R2-B06).
    pub corridor_cbf_cap_m_s: Option<f32>,
    /// Active corridor unit travel tangent when traversing a corridor (R2-B06).
    pub corridor_tangent: Option<Vec3>,
}

/// Full output of one L1 scheduler tick (`50–200 Hz`).
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SwarmStepOutput {
    pub now_ms: u32,
    pub commands: Vec<NodeCommand>,
    pub committed_swaps: Vec<SwapRecord>,
    pub infeasible_hold_count: u32,
    pub tau_max_s: f32,
    pub v_cap_head_on_m_s: f32,
    pub v_cap_corridor_m_s: f32,
}

/// Compact read-only diagnostic summary for L0 MCP `get_swarm_state` (`summary` view).
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SwarmDiagnostics {
    pub estop_latched: bool,
    pub estop_reason: String,
    pub total_nodes: u16,
    pub active_nodes: u16,
    pub hold_nodes: u16,
    pub isolated_nodes: u16,
    pub active_tickets: u16,
    pub frozen_obstacle_locks: u16,
    pub active_exclusion_zones: u16,
    pub corridors_total: u16,
    pub corridors_backpressure: u16,
    pub corridors_closed_by_obstacle: u16,
    pub tau_max_s: f32,
    pub v_cap_head_on_m_s: f32,
    pub v_cap_corridor_m_s: f32,
    pub infeasible_hold_events_total: u64,
}

/// Top-level `#![no_std]` L1 swarm scheduling kernel.
#[derive(Debug, Clone)]
pub struct SwarmScheduler {
    params: SafetyParams,
    avoid_cfg: AvoidanceConfig,
    swap_cfg: SwapConfig,
    diff_drive_params: Option<DiffDriveParams>,
    nodes: Vec<NodeState>,
    predictors: Vec<SmithPredictor>,
    surface: SurfaceManager,
    lines: LineManager,
    points: PointManager,
    transactions: TransactionPlanner,
    /// Maps active `TicketId -> ReservationReceipt` for exact `tx_id` cleanup.
    active_ticket_receipts: Vec<(TicketId, ReservationReceipt)>,
    workspace: AvoidanceWorkspace,
    hand: Option<HumanHandState>,
    estop_latched: bool,
    estop_reason: String,
    infeasible_hold_events_total: u64,
    last_tau_max_s: f32,
    /// When `true`, `step()` defers Smith predictor command recording to `record_executed_commands`
    /// so disconnected/unreached nodes never accumulate phantom commands (R2-M03).
    defer_command_recording: bool,
}

impl SwarmScheduler {
    pub fn new(params: SafetyParams, avoid_cfg: AvoidanceConfig, swap_cfg: SwapConfig) -> Self {
        Self {
            params,
            avoid_cfg,
            swap_cfg,
            diff_drive_params: Some(DiffDriveParams::default()),
            nodes: Vec::new(),
            predictors: Vec::new(),
            surface: SurfaceManager::new(),
            lines: LineManager::new(),
            points: PointManager::new(),
            transactions: TransactionPlanner::new(),
            active_ticket_receipts: Vec::new(),
            workspace: AvoidanceWorkspace::new(64),
            hand: None,
            estop_latched: false,
            estop_reason: String::new(),
            infeasible_hold_events_total: 0,
            last_tau_max_s: 0.0,
            defer_command_recording: false,
        }
    }

    /// Configures whether `step()` defers `SmithPredictor` command recording until HAL/L3 calls
    /// `record_executed_commands` for actually delivered commands (default `false`) (R2-M03).
    pub fn set_defer_command_recording(&mut self, defer: bool) {
        self.defer_command_recording = defer;
    }

    /// Returns the total count of commands recorded in `node_id`'s `SmithPredictor` (R2-M03).
    pub fn predictor_command_count(&self, node_id: NodeId) -> Option<usize> {
        let idx = self.nodes.iter().position(|n| n.node_id == node_id)?;
        self.predictors.get(idx).map(|p| p.recorded_count())
    }

    pub fn params(&self) -> &SafetyParams {
        &self.params
    }

    pub fn set_params(&mut self, params: SafetyParams) {
        self.params = params;
    }

    pub fn avoidance_config(&self) -> &AvoidanceConfig {
        &self.avoid_cfg
    }

    pub fn set_avoidance_config(&mut self, cfg: AvoidanceConfig) {
        self.avoid_cfg = cfg;
    }

    pub fn set_diff_drive_params(&mut self, dd: Option<DiffDriveParams>) {
        self.diff_drive_params = dd;
    }

    pub fn set_human_hand(&mut self, hand: Option<HumanHandState>) {
        self.hand = hand;
    }

    pub fn nodes(&self) -> &[NodeState] {
        &self.nodes
    }

    pub fn nodes_mut(&mut self) -> &mut [NodeState] {
        &mut self.nodes
    }

    pub fn surface(&self) -> &SurfaceManager {
        &self.surface
    }

    pub fn lines(&self) -> &LineManager {
        &self.lines
    }

    pub fn lines_mut(&mut self) -> &mut LineManager {
        &mut self.lines
    }

    pub fn points(&self) -> &PointManager {
        &self.points
    }

    pub fn transactions(&self) -> &TransactionPlanner {
        &self.transactions
    }

    pub fn transactions_mut(&mut self) -> &mut TransactionPlanner {
        &mut self.transactions
    }

    pub fn is_estop_latched(&self) -> bool {
        self.estop_latched
    }

    /// Registers a new node (or updates its initial pose if `node_id` already exists).
    pub fn register_node(&mut self, node_id: NodeId, kind: NodeMotionKind, initial_pos: Vec3) {
        if let Some(existing) = self.nodes.iter_mut().find(|n| n.node_id == node_id) {
            existing.kind = kind;
            existing.pos = initial_pos;
            existing.goal = initial_pos;
            return;
        }
        self.nodes
            .push(NodeState::new(node_id, kind, initial_pos, &self.params));
        self.predictors.push(SmithPredictor::new());
    }

    /// Ingests timestamped node telemetry, updating forward Smith prediction, latency, and residual bound.
    pub fn update_telemetry(&mut self, telem: NodeTelemetry, now_ms: u32) -> bool {
        let Some(idx) = self.nodes.iter().position(|n| n.node_id == telem.node_id) else {
            return false;
        };
        let pred = self.predictors[idx].predict(
            telem.pos,
            telem.vel,
            telem.t_meas_ms,
            now_ms,
            &self.params,
        );
        let node = &mut self.nodes[idx];
        node.t_meas_ms = telem.t_meas_ms;
        node.has_telemetry = true;
        node.pos = pred.predicted_pos;
        node.vel = pred.predicted_vel;
        node.yaw_rad = telem.yaw_rad;
        node.last_tau_fb_s = pred.tau_fb_s;
        node.pred_residual_m = pred.residual_bound_m;

        if node.lifecycle != NodeLifecycleState::Isolated
            && node.lifecycle != NodeLifecycleState::EStopped
        {
            node.lifecycle = if self.estop_latched {
                NodeLifecycleState::EStopped
            } else if pred.stale_hold {
                NodeLifecycleState::Hold
            } else {
                NodeLifecycleState::Active
            };
        }
        true
    }

    /// Records actual post-L3 reflex executed velocities into each node's `SmithPredictor` (M06).
    ///
    /// Replaces any raw pre-reflex prediction entry recorded at `now_ms` so Smith forward
    /// prediction integrates the true executed velocity rather than pre-reflex desired commands.
    pub fn record_executed_commands(&mut self, cmds: &[(NodeId, Vec3)], now_ms: u32, dt_s: f32) {
        for &(nid, v_exec) in cmds {
            if let Some(idx) = self.nodes.iter().position(|n| n.node_id == nid) {
                if let Some(pred) = self.predictors.get_mut(idx) {
                    pred.replace_or_record_command(now_ms, dt_s, v_exec);
                }
            }
        }
    }

    /// Latches emergency stop across all nodes (human reset required to clear).
    pub fn emergency_stop(&mut self, reason: &str) {
        self.estop_latched = true;
        self.estop_reason = String::from(reason);
        for n in &mut self.nodes {
            if n.lifecycle != NodeLifecycleState::Isolated {
                n.lifecycle = NodeLifecycleState::EStopped;
            }
        }
    }

    /// Clears emergency stop latch (caller in L3/MCP must enforce human-only authorization).
    pub fn clear_emergency_stop(&mut self) {
        self.estop_latched = false;
        self.estop_reason.clear();
        for (i, n) in self.nodes.iter_mut().enumerate() {
            if n.lifecycle == NodeLifecycleState::EStopped {
                n.lifecycle = NodeLifecycleState::Active;
                if let Some(p) = self.predictors.get_mut(i) {
                    p.clear();
                }
            }
        }
    }

    /// Transitions a timed-out / faulted node to `Isolated`:
    /// 1. Revokes its logical ticket(s) and rolls back any in-flight future reservations by `tx_id`;
    /// 2. Removes it from active corridor transit & waiting queues;
    /// 3. Freezes its physical occupancy into a persistent `StaticObstacleLock` (closing any corridor it stalled in).
    pub fn isolate_node(&mut self, node_id: NodeId, now_ms: u32) -> Option<StaticObstacleLock> {
        let idx = self.nodes.iter().position(|n| n.node_id == node_id)?;
        let last_pos = self.nodes[idx].pos;
        let last_vel = self.nodes[idx].vel;
        let last_tau = self.nodes[idx].last_tau_fb_s;
        let corridor_opt = self.nodes[idx].current_corridor;

        self.nodes[idx].lifecycle = NodeLifecycleState::Isolated;
        self.nodes[idx].active_ticket_id = None;
        self.nodes[idx].ticket_priority = 0;
        self.nodes[idx].current_corridor = None;

        // Roll back any active ticket receipts held by this isolated node (idempotent by tx_id).
        self.rollback_node_receipts(node_id);

        // Remove from all corridors/queues & vertical shafts.
        self.lines.remove_node_from_all_corridors(node_id);
        self.transactions.clear_waiter(node_id);

        let lock = self.points.isolate_node(
            node_id,
            last_pos,
            last_vel,
            last_tau,
            corridor_opt,
            now_ms,
            &self.params,
        );
        self.sync_corridor_closures();
        Some(lock)
    }

    /// Explicitly confirms physical clearance of a `StaticObstacleLock`, reopening any blocked corridor.
    pub fn confirm_physical_clearance(&mut self, lock_id: LockId) -> Option<StaticObstacleLock> {
        let removed = self.points.confirm_physical_clearance(lock_id);
        if removed.is_some() {
            self.sync_corridor_closures();
        }
        removed
    }

    /// L0 Surface Primitive: validates layers (`Delta z >= r_z_cal`) & zones, reconciles active
    /// in-flight transaction reservations FIRST (deducting reserved working slots & avoiding
    /// reserved target coordinates during allocation), sets physical `current_zone` strictly from
    /// real geometric containment, and clears deleted-zone targets to safe in-place hover (R2-B01/B02).
    pub fn set_surface_quota(
        &mut self,
        layers: Vec<TrafficLayer>,
        zones: Vec<SurfaceZone>,
        now_ms: u32,
    ) -> Result<SurfaceAllocation, SwarmError> {
        if self.estop_latched {
            return Err(SwarmError::OperationBlocked {
                reason: String::from("scheduler is E-stopped"),
            });
        }
        // Step 1: Validate candidate surface on a temporary SurfaceManager before mutating state!
        let mut candidate_surface = SurfaceManager::new();
        candidate_surface.configure(layers, zones, &self.params)?;

        // Step 2 (R2-B02): Compute TRUE physical occupancy strictly via geometric containment
        // (`|z - layer_z| <= max(0.25 * r_z_cal, 0.05)` and `point_in_polygon_2d`).
        let z_tol = (self.params.r_z_cal_m * 0.25).max(0.05);
        let mut candidate_tx_zones: Vec<ZoneResourceState> =
            Vec::with_capacity(candidate_surface.zones().len());
        for z in candidate_surface.zones() {
            let mut occupants: Vec<NodeId> = Vec::new();
            for n in &self.nodes {
                if n.lifecycle == NodeLifecycleState::Isolated {
                    continue;
                }
                if candidate_surface.find_zone_containing(n.pos, z_tol) == Some(z.zone_id) {
                    occupants.push(n.node_id);
                }
            }
            candidate_tx_zones.push(ZoneResourceState {
                zone_id: z.zone_id,
                max_capacity: z.max_capacity,
                staging_reserve: z.staging_reserve,
                occupants,
                reserved_incoming: Vec::new(),
                staging_occupants: Vec::new(),
            });
        }

        // Step 3 (R2-B01): Reconcile transaction planner FIRST so preserved `reserved_incoming`
        // counts and active ticket target coordinates are known BEFORE slot allocation!
        self.transactions.reconcile_zones(candidate_tx_zones)?;

        let reserved_counts: Vec<(crate::types::ZoneId, usize)> = self
            .transactions
            .zones()
            .iter()
            .map(|z| (z.zone_id, z.reserved_incoming.len()))
            .collect();
        let mut reserved_targets: Vec<(crate::types::LayerId, Vec3)> = Vec::new();
        for t in self.points.active_tickets(now_ms) {
            // R3-B01: Preserve exact real 3D target coordinates `Vec3` (never rewritten to a moved zone's layer!).
            let pos = t.target.position();
            reserved_targets.push((0, pos));
        }

        // Step 4: Allocate anonymous slots deducting in-flight reservations & avoiding reserved targets.
        let alloc = candidate_surface.allocate_with_reservations(
            &self.nodes,
            &self.params,
            self.points.obstacle_locks(),
            self.points.exclusion_zones(),
            &reserved_counts,
            &reserved_targets,
            now_ms,
        );

        // Step 5: Commit surface & strictly update physical `current_zone` vs logical `target_zone`.
        self.surface = candidate_surface;
        for n in &mut self.nodes {
            if n.lifecycle == NodeLifecycleState::Isolated {
                continue;
            }
            n.current_zone = self.surface.find_zone_containing(n.pos, z_tol);
            if n.is_anonymous_pool_eligible() {
                if let Some(tz) = n.target_zone {
                    if self.surface.zone(tz).is_none() {
                        n.target_zone = None;
                        n.goal = n.pos;
                    }
                }
            }
        }
        for a in &alloc.assignments {
            if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == a.node_id) {
                if n.is_anonymous_pool_eligible() {
                    n.goal = a.slot_pos;
                    n.target_zone = Some(a.zone_id);
                }
            }
        }
        // R2-B01: Unplaced overflow nodes hover safely in-place (`goal = pos`, `target_zone = None`).
        for &uid in &alloc.unplaced_overflow_nodes {
            if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == uid) {
                if n.is_anonymous_pool_eligible() {
                    n.current_zone = self.surface.find_zone_containing(n.pos, z_tol);
                    n.target_zone = None;
                    n.goal = n.pos;
                }
            }
        }

        Ok(alloc)
    }

    /// L0 Line Primitive: sanitizes and registers an idle corridor / narrow gate / vertical shaft / shared flow.
    /// Hard-rejects redefining a corridor while reserved by any active transaction (R3-B04).
    pub fn define_corridor(&mut self, spec: CorridorSpec) -> Result<(), SwarmError> {
        if self.estop_latched {
            return Err(SwarmError::OperationBlocked {
                reason: String::from("scheduler is E-stopped"),
            });
        }
        let cid = spec.corridor_id;
        if self.transactions.is_corridor_reserved(cid) {
            return Err(SwarmError::OperationBlocked {
                reason: String::from(
                    "cannot redefine corridor while reserved by active transaction",
                ),
            });
        }
        self.lines.define_corridor(spec, &self.params)?;
        if let Some(rt) = self.lines.corridor(cid) {
            let is_one_way = matches!(
                rt.spec.direction,
                crate::line::CorridorDirection::Forward | crate::line::CorridorDirection::Reverse
            );
            self.transactions.upsert_corridor(CorridorResourceState {
                corridor_id: cid,
                is_single_file: rt.single_file_enforced,
                is_one_way_only: is_one_way,
                closed_by_obstacle: self.points.is_corridor_blocked_by_obstacle(cid),
            });
        }
        self.sync_corridor_closures();
        Ok(())
    }

    /// L0 Point Primitive (untrusted / AI path): grants an exclusive logical ticket after full
    /// pre-commit validation (rejects `TicketRole::RtbCharge`, checks RTB protection, corridor
    /// existence/direction, and cross-resource/station exclusivity BEFORE locking any resource).
    pub fn grant_ticket(
        &mut self,
        selector: NodeSelector,
        priority: u8,
        role: TicketRole,
        target: TicketTarget,
        now_ms: u32,
        ttl_ms: u32,
    ) -> Result<GrantTicketResult, SwarmError> {
        self.grant_ticket_internal(selector, priority, role, target, now_ms, ttl_ms, false)
    }

    /// Trusted L3 low-battery supervisor entry point for injecting an un-overridable `RtbCharge` ticket.
    pub fn inject_l3_rtb_ticket(
        &mut self,
        node_id: NodeId,
        target: TicketTarget,
        now_ms: u32,
        ttl_ms: u32,
    ) -> Result<GrantTicketResult, SwarmError> {
        self.grant_ticket_internal(
            NodeSelector::Explicit(node_id),
            3,
            TicketRole::RtbCharge,
            target,
            now_ms,
            ttl_ms,
            true,
        )
    }

    #[allow(clippy::too_many_arguments)]
    fn grant_ticket_internal(
        &mut self,
        selector: NodeSelector,
        priority: u8,
        role: TicketRole,
        target: TicketTarget,
        now_ms: u32,
        ttl_ms: u32,
        trusted_l3: bool,
    ) -> Result<GrantTicketResult, SwarmError> {
        if self.estop_latched {
            return Err(SwarmError::OperationBlocked {
                reason: String::from("scheduler is E-stopped"),
            });
        }

        let target_pos = target.position();
        let node_id = match selector {
            NodeSelector::Explicit(id) => {
                let Some(n) = self.nodes.iter().find(|n| n.node_id == id) else {
                    return Err(SwarmError::NotFound {
                        entity: String::from("node"),
                    });
                };
                if n.lifecycle == NodeLifecycleState::Isolated {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("cannot grant ticket to Isolated node"),
                    });
                }
                id
            }
            NodeSelector::AutoNearest => {
                let mut best: Option<(NodeId, f32)> = None;
                for n in &self.nodes {
                    if n.lifecycle != NodeLifecycleState::Active {
                        continue;
                    }
                    if n.active_ticket_id.is_some() && n.ticket_priority >= priority {
                        continue;
                    }
                    // Also skip nodes holding an active L3 RTB ticket when untrusted!
                    if !trusted_l3
                        && self
                            .points
                            .can_grant_ticket(n.node_id, role, now_ms, false)
                            .is_err()
                    {
                        continue;
                    }
                    let d2 = n.pos.dist_sq(target_pos);
                    if best.map(|(_, bd)| d2 < bd).unwrap_or(true) {
                        best = Some((n.node_id, d2));
                    }
                }
                match best {
                    Some((id, _)) => id,
                    None => {
                        return Err(SwarmError::OperationBlocked {
                            reason: String::from("no eligible active node available for ticket"),
                        });
                    }
                }
            }
        };

        // Pre-commit Step 1 (B03/B04): Verify ticket eligibility BEFORE acquiring ANY transaction locks!
        self.points
            .can_grant_ticket(node_id, role, now_ms, trusted_l3)?;

        // Pre-commit Step 1b (R3-B02): For `ZoneTransfer`, verify `to_zone` exists in `self.surface`
        // and `target_pos` genuinely lies inside `to_zone`'s 2D polygon and layer altitude!
        if let TicketTarget::ZoneTransfer { to_zone, .. } = target {
            let Some(z) = self.surface.zone(to_zone) else {
                return Err(SwarmError::NotFound {
                    entity: String::from("to_zone"),
                });
            };
            let z_tol = (self.params.r_z_cal_m * 0.25).max(0.05);
            let layer_z = self.surface.layer_z(z.layer_id).unwrap_or(0.0);
            if !crate::math::point_in_polygon_2d(target_pos.xy(), &z.polygon_2d)
                || crate::math::abs_f32(target_pos.z - layer_z) > z_tol
            {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from(
                        "ZoneTransfer target_pos lies outside declared to_zone polygon or layer",
                    ),
                });
            }
        }

        // Pre-commit Step 2 (B07): Verify referenced corridor exists, is open, and direction is legal!
        let node_pos = self
            .nodes
            .iter()
            .find(|n| n.node_id == node_id)
            .map(|n| n.pos)
            .unwrap_or(Vec3::ZERO);
        let corridor_plan: Option<(CorridorId, bool)> = match target {
            TicketTarget::ZoneTransfer {
                via_corridor: Some(cid),
                ..
            } => {
                let Some(cor) = self.lines.corridor(cid) else {
                    return Err(SwarmError::NotFound {
                        entity: String::from("corridor"),
                    });
                };
                if cor.closed_by_obstacle {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("corridor closed by StaticObstacleLock"),
                    });
                }
                let fwd = cor.resolve_direction(node_pos, target_pos)?;
                Some((cid, fwd))
            }
            _ => None,
        };

        // Pre-commit Step 3 (B04/M02): Acquire cross-resource / station transaction locks atomically!
        let (tx_outcome, new_receipt): (Option<TransactionOutcome>, Option<ReservationReceipt>) =
            match target {
                TicketTarget::ZoneTransfer {
                    from_zone,
                    to_zone,
                    via_corridor,
                    station_id,
                    ..
                } => {
                    let req = MigrationRequest {
                        node_id,
                        from_zone,
                        to_zone,
                        via_corridor,
                        station_id,
                    };
                    let outcome = self.transactions.prepare_and_commit_single(req)?;
                    let rec = match &outcome {
                        TransactionOutcome::DirectCommit { receipts } => receipts.first().cloned(),
                        TransactionOutcome::StagedSwap { receipts, .. }
                        | TransactionOutcome::ParallelRingCommit { receipts, .. } => {
                            receipts.iter().find(|r| r.node_id == node_id).cloned()
                        }
                    };
                    (Some(outcome), rec)
                }
                TicketTarget::Station { station_id, .. } => {
                    // M02: Standalone Station tickets MUST acquire exclusive StationLock!
                    let rec = self.transactions.reserve_station(node_id, station_id)?;
                    let outcome = TransactionOutcome::DirectCommit {
                        receipts: alloc::vec![rec.clone()],
                    };
                    (Some(outcome), Some(rec))
                }
                TicketTarget::Position(_) => (None, None),
            };

        // Commit Step 4: Issue ticket in PointManager (if this somehow failed, roll back `new_receipt`!).
        let ticket_res = if trusted_l3 {
            self.points
                .grant_ticket_trusted(node_id, priority, role, target, now_ms, ttl_ms)
        } else {
            self.points
                .grant_ticket(node_id, priority, role, target, now_ms, ttl_ms)
        };
        let ticket = match ticket_res {
            Ok(t) => t,
            Err(e) => {
                if let Some(rec) = &new_receipt {
                    self.transactions.rollback_receipt(rec);
                }
                return Err(e);
            }
        };

        // Commit Step 5 (R2-B03/B07): ALWAYS detach node from ALL stale corridor queues/occupancy
        // BEFORE enqueueing into any new corridor (ensures RTB & replacement tickets are never hijacked!).
        self.lines.remove_node_from_all_corridors(node_id);
        if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == node_id) {
            n.current_corridor = None;
        }
        if let Some((cid, fwd)) = corridor_plan {
            let enqueued = self.lines.enqueue_exclusive(cid, node_id, fwd);
            if !enqueued {
                let _ = self.points.revoke_ticket(ticket.ticket_id, true);
                if let Some(rec) = &new_receipt {
                    self.transactions.rollback_receipt(rec);
                }
                return Err(SwarmError::OperationBlocked {
                    reason: String::from("corridor rejected enqueue for requested direction"),
                });
            }
        }

        // Release any PREVIOUS replaced ticket's receipt on `node_id` and clear stale waiter (M01/B04)!
        self.rollback_node_receipts(node_id);
        self.transactions.clear_waiter(node_id);
        if let Some(rec) = new_receipt {
            self.active_ticket_receipts.push((ticket.ticket_id, rec));
        }

        // R3-B01: Evict any unticketed anonymous node whose current goal collides in 3D with
        // this newly granted ticket's `target_pos` (preserves other ticketed nodes untouched).
        let z_sep = self.params.r_z_cal_m.max(0.05);
        let xy_sep = self.params.d_phys_m + 1e-4;
        for other in &mut self.nodes {
            if other.node_id == node_id
                || other.active_ticket_id.is_some()
                || other.lifecycle == NodeLifecycleState::Isolated
            {
                continue;
            }
            if crate::math::abs_f32(other.goal.z - target_pos.z) < z_sep
                && other.goal.xy().dist(target_pos.xy()) < xy_sep
            {
                other.goal = other.pos;
                other.target_zone = None;
            }
        }

        if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == node_id) {
            n.active_ticket_id = Some(ticket.ticket_id);
            n.ticket_priority = ticket.clamped_priority();
            n.ticket_issued_at_ms = ticket.issued_at_ms;
            n.goal = target_pos;
            if let TicketTarget::ZoneTransfer { to_zone, .. } = target {
                n.target_zone = Some(to_zone);
            }
        }

        Ok(GrantTicketResult {
            ticket,
            transaction: tx_outcome,
        })
    }

    /// Completes an active ticket and its associated transaction receipt by `tx_id`,
    /// clearing residual corridor queues and updating physical `current_zone` strictly by geometry (R3-B02).
    pub fn complete_ticket(&mut self, ticket_id: TicketId) -> bool {
        let completed = self.points.complete_ticket(ticket_id);
        let z_tol = (self.params.r_z_cal_m * 0.25).max(0.05);
        if let Some(pos) = self
            .active_ticket_receipts
            .iter()
            .position(|(tid, _)| *tid == ticket_id)
        {
            let (_, receipt) = self.active_ticket_receipts.remove(pos);
            let nid = receipt.node_id;
            self.transactions.complete_migration(&receipt);
            self.lines.remove_node_from_all_corridors(nid);
            if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == nid) {
                if n.active_ticket_id == Some(ticket_id) {
                    n.active_ticket_id = None;
                    n.ticket_priority = 0;
                }
                n.current_corridor = None;
                if !self.surface.zones().is_empty() {
                    n.current_zone = self.surface.find_zone_containing(n.pos, z_tol);
                }
            }
        } else if let Some(n) = self
            .nodes
            .iter_mut()
            .find(|n| n.active_ticket_id == Some(ticket_id))
        {
            let nid = n.node_id;
            n.active_ticket_id = None;
            n.ticket_priority = 0;
            n.current_corridor = None;
            if !self.surface.zones().is_empty() {
                n.current_zone = self.surface.find_zone_containing(n.pos, z_tol);
            }
            self.lines.remove_node_from_all_corridors(nid);
        }
        completed
    }

    /// Advances Phase 1 of a `StagedSwap` atomically (vacates `from_zone`, keeps node in staging).
    pub fn advance_staged_swap_phase1(&mut self, first_tx_id: u64) -> Result<(), SwarmError> {
        self.transactions.advance_staged_swap_phase1(first_tx_id)
    }

    /// Completes a batch migration receipt by `tx_id` (e.g. after executing a `StagedSwap` phase).
    pub fn complete_migration_receipt(&mut self, tx_id: u64) -> bool {
        let matched = self
            .active_ticket_receipts
            .iter()
            .position(|(_, r)| r.tx_id == tx_id)
            .map(|idx| self.active_ticket_receipts.remove(idx));
        let ok = self.transactions.complete_by_tx_id(tx_id);
        if ok {
            if let Some((tid, rec)) = matched {
                let _ = self.points.complete_ticket(tid);
                self.lines.remove_node_from_all_corridors(rec.node_id);
                if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == rec.node_id) {
                    if n.active_ticket_id == Some(tid) {
                        n.active_ticket_id = None;
                        n.ticket_priority = 0;
                    }
                    n.current_corridor = None;
                }
            }
        } else if let Some(entry) = matched {
            self.active_ticket_receipts.push(entry);
        }
        ok
    }

    /// Rolls back a migration receipt by `tx_id` (idempotent), revokes any bound logical ticket,
    /// clears residual corridor queues, AND resets node motion goal to safe in-place hover (R3-B04).
    pub fn rollback_migration_receipt(&mut self, tx_id: u64) -> bool {
        let mut revoked_nodes: Vec<(TicketId, NodeId)> = Vec::new();
        let mut i = 0;
        while i < self.active_ticket_receipts.len() {
            if self.active_ticket_receipts[i].1.tx_id == tx_id {
                let (tid, rec) = self.active_ticket_receipts.remove(i);
                revoked_nodes.push((tid, rec.node_id));
            } else {
                i += 1;
            }
        }
        let rolled_node = self.transactions.rollback_by_tx_id(tx_id);
        for (tid, nid) in &revoked_nodes {
            let _ = self.points.revoke_ticket(*tid, true);
            self.lines.remove_node_from_all_corridors(*nid);
            if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == *nid) {
                if n.active_ticket_id == Some(*tid) {
                    n.active_ticket_id = None;
                    n.ticket_priority = 0;
                }
                n.current_corridor = None;
                n.target_zone = None;
                n.goal = n.pos;
            }
        }
        if let Some(nid) = rolled_node {
            self.lines.remove_node_from_all_corridors(nid);
            if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == nid) {
                n.current_corridor = None;
                n.target_zone = None;
                n.goal = n.pos;
            }
            true
        } else {
            !revoked_nodes.is_empty()
        }
    }

    /// Atomically evaluates a batch of simultaneous cross-zone migrations (e.g. bidirectional swap).
    /// Hard-rejects any node that is `Isolated`/`EStopped` or holds an active L3 `RtbCharge` ticket (R3-B03).
    /// Returns `Err(SwarmError::InfeasibleDeadlock)` with `"E_INFEASIBLE_DEADLOCK"` if cyclic and unbuffered.
    pub fn plan_cross_zone_batch(
        &mut self,
        requests: &[MigrationRequest],
    ) -> Result<TransactionOutcome, SwarmError> {
        if self.estop_latched {
            return Err(SwarmError::OperationBlocked {
                reason: String::from("scheduler is E-stopped"),
            });
        }
        for req in requests {
            if let Some(n) = self.nodes.iter().find(|n| n.node_id == req.node_id) {
                if matches!(
                    n.lifecycle,
                    NodeLifecycleState::Isolated | NodeLifecycleState::EStopped
                ) {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from(
                            "cannot include Isolated or EStopped node in cross-zone batch",
                        ),
                    });
                }
                if let Some(tid) = n.active_ticket_id {
                    let has_rtb = self
                        .points
                        .active_ticket_for_node(req.node_id, n.ticket_issued_at_ms)
                        .map(|t| t.ticket_id == tid && t.role == TicketRole::RtbCharge)
                        .unwrap_or(false);
                    if has_rtb {
                        return Err(SwarmError::OperationBlocked {
                            reason: String::from(
                                "cannot include node holding active L3 RtbCharge ticket in cross-zone batch",
                            ),
                        });
                    }
                }
            }
        }
        self.transactions.prepare_and_commit(requests)
    }

    /// L0 Exclusion Zone Primitive (untrusted / AI path):
    /// - Hard-rejected while `estop_latched == true` (B02);
    /// - Rejects unimplemented `So101SweptFk` unconditionally;
    /// - Refuses modifying/shrinking/moving/expiring any existing protected zone.
    pub fn set_exclusion_zone(&mut self, zone: ExclusionZone) -> Result<(), SwarmError> {
        if self.estop_latched {
            return Err(SwarmError::OperationBlocked {
                reason: String::from("scheduler is E-stopped"),
            });
        }
        self.points.upsert_exclusion_zone_checked(zone, false)
    }

    /// Trusted L3 / human entry point for mounting or updating a protected safety exclusion zone
    /// (such as `So101ExclusionAdapter`). Still rejected while `estop_latched == true`.
    pub fn set_protected_exclusion_zone(&mut self, zone: ExclusionZone) -> Result<(), SwarmError> {
        if self.estop_latched {
            return Err(SwarmError::OperationBlocked {
                reason: String::from("scheduler is E-stopped"),
            });
        }
        self.points.upsert_exclusion_zone_checked(zone, true)
    }

    /// Executes one deterministic `50–200 Hz` scheduling + safety filtering tick.
    pub fn step(&mut self, now_ms: u32, dt_s: f32) -> SwarmStepOutput {
        // Expire TTL tickets and immediately release their transaction locks + corridor queues (B04/R2-B03)!
        let expired = self.points.expire_tickets(now_ms);
        for t in expired {
            if let Some(pos) = self
                .active_ticket_receipts
                .iter()
                .position(|(tid, _)| *tid == t.ticket_id)
            {
                let (_, rec) = self.active_ticket_receipts.remove(pos);
                self.transactions.rollback_receipt(&rec);
            }
            self.lines.remove_node_from_all_corridors(t.node_id);
            if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == t.node_id) {
                n.current_corridor = None;
            }
        }
        self.points.prune_expired_exclusion_zones(now_ms);
        self.sync_corridor_closures();

        // Sync expired tickets, real physical `current_zone` (R2-B02), & telemetry staleness age (M06).
        let has_surface_zones = !self.surface.zones().is_empty();
        let z_tol = (self.params.r_z_cal_m * 0.25).max(0.05);
        for n in &mut self.nodes {
            if let Some(tid) = n.active_ticket_id {
                let still_active = self
                    .points
                    .active_ticket_for_node(n.node_id, now_ms)
                    .map(|t| t.ticket_id == tid)
                    .unwrap_or(false);
                if !still_active {
                    n.active_ticket_id = None;
                    n.ticket_priority = 0;
                }
            }
            if has_surface_zones && n.lifecycle != NodeLifecycleState::Isolated {
                n.current_zone = self.surface.find_zone_containing(n.pos, z_tol);
            }
            if n.has_telemetry
                && matches!(
                    n.lifecycle,
                    NodeLifecycleState::Active | NodeLifecycleState::Hold
                )
            {
                let tau_now = effective_tau_fb_s(
                    now_ms,
                    n.t_meas_ms,
                    self.params.clk_offset_bound_s,
                    self.params.tau_act_s,
                );
                n.last_tau_fb_s = tau_now;
                if tau_now > self.params.tau_hold_s + 1e-6 {
                    n.lifecycle = NodeLifecycleState::Hold;
                }
            }
        }

        let mut tau_max_s = 0.0_f32;
        for n in &self.nodes {
            if n.lifecycle == NodeLifecycleState::Active && n.last_tau_fb_s > tau_max_s {
                tau_max_s = n.last_tau_fb_s;
            }
        }
        self.last_tau_max_s = tau_max_s;

        let delta_d = self.params.delta_d_m();
        let v_cap_ho = v_cap_head_on(delta_d, tau_max_s, &self.params);
        let v_cap_cor = v_cap_corridor(delta_d, tau_max_s, &self.params);

        if self.estop_latched {
            let commands = self
                .nodes
                .iter()
                .map(|n| NodeCommand {
                    node_id: n.node_id,
                    velocity: Vec3::ZERO,
                    diff_drive: self.diff_drive_params.map(|_| DiffDriveCommand::default()),
                    status: SolverStatus::EStoppedOrIsolated,
                    active_constraints: 0,
                    min_ttc_s: f32::INFINITY,
                    chiral_applied: false,
                    corridor_cbf_cap_m_s: None,
                    corridor_tangent: None,
                })
                .collect();
            return SwarmStepOutput {
                now_ms,
                commands,
                committed_swaps: Vec::new(),
                infeasible_hold_count: 0,
                tau_max_s,
                v_cap_head_on_m_s: 0.0,
                v_cap_corridor_m_s: 0.0,
            };
        }

        // R3-B03: Any node holding an active L3 RtbCharge ticket has absolute motion precedence:
        // purge any residual corridor queues/occupancy BEFORE corridor step so no corridor can hijack RTB!
        let mut rtb_nodes: Vec<NodeId> = Vec::new();
        for n in &mut self.nodes {
            let is_rtb = self
                .points
                .active_ticket_for_node(n.node_id, now_ms)
                .map(|t| t.role == TicketRole::RtbCharge)
                .unwrap_or(false);
            if is_rtb {
                rtb_nodes.push(n.node_id);
                n.current_corridor = None;
            }
        }
        for nid in &rtb_nodes {
            self.lines.remove_node_from_all_corridors(*nid);
        }

        // Step 1: Admit queued corridor occupants & evaluate 50 Hz 1D-CBF per corridor.
        let pos_snapshot: Vec<(NodeId, Vec3, Vec3, f32)> = self
            .nodes
            .iter()
            .map(|n| (n.node_id, n.pos, n.vel, n.last_tau_fb_s))
            .collect();

        // Tuple: (node_id, corridor_id, vel_cmd, safe_speed_m_s, raw_cbf_cap_m_s, unit_tangent)
        let mut corridor_cmds: Vec<(NodeId, CorridorId, Vec3, f32, f32, Vec3)> = Vec::new();
        // Queued nodes not yet admitted MUST stage at corridor entrance point (B07)!
        let mut queued_staging_points: Vec<(NodeId, Vec3)> = Vec::new();

        for cor in self.lines.corridors_mut() {
            let cid = cor.spec.corridor_id;
            if let Some((admitted_id, _fwd)) = cor.try_admit_next(tau_max_s, &self.params) {
                if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == admitted_id) {
                    n.current_corridor = Some(cid);
                }
            }
            let cbf_cmds = cor.step_following_cbf(&pos_snapshot, dt_s, &self.params);
            for c in cbf_cmds {
                let s_m = cor
                    .occupants
                    .iter()
                    .find(|o| o.node_id == c.node_id)
                    .map(|o| o.s_m)
                    .unwrap_or(0.0);
                let tang = cor.active_tangent(s_m);
                corridor_cmds.push((
                    c.node_id,
                    cid,
                    c.velocity_cmd,
                    c.safe_speed_m_s,
                    c.raw_cbf_cap_m_s,
                    tang,
                ));
            }
            let fwd_entry = cor.entry_point(true);
            for &qid in &cor.queue_forward {
                queued_staging_points.push((qid, fwd_entry));
            }
            let rev_entry = cor.entry_point(false);
            for &qid in &cor.queue_reverse {
                queued_staging_points.push((qid, rev_entry));
            }
        }
        // Clear `current_corridor` for any node that has exited its corridor.
        for n in &mut self.nodes {
            if let Some(cid) = n.current_corridor {
                let still_in = self
                    .lines
                    .corridor(cid)
                    .map(|c| c.occupants.iter().any(|o| o.node_id == n.node_id))
                    .unwrap_or(false);
                if !still_in {
                    n.current_corridor = None;
                }
            }
        }

        // Step 2 (R2-M01): Rebuild zero-alloc spatial hash grid using the fleet's FASTEST single-node
        // `v_cap` upper bound (`tau = 0`), NEVER `tau_max_s` (so 300ms stragglers cannot shrink
        // cell_size and blind 30ms fast-moving pairs!).
        let v_cap_fast = v_cap_corridor(delta_d, 0.0, &self.params).max(v_cap_head_on(
            delta_d,
            0.0,
            &self.params,
        ));
        let search_r = (v_cap_fast * self.avoid_cfg.orca_time_horizon_s * 2.5
            + 4.0 * self.params.r_xy_m)
            .max(0.6);
        self.workspace
            .rebuild_grid(&self.nodes, search_r, self.avoid_cfg.is_3d);

        // Step 3: Three-gate online pairwise swaps on anonymous-pool nodes.
        let committed_swaps = evaluate_and_apply_online_swaps(
            &mut self.nodes,
            now_ms,
            v_cap_ho,
            dt_s,
            &self.params,
            &self.swap_cfg,
            &self.avoid_cfg,
            self.diff_drive_params.as_ref(),
            &self.workspace,
            self.points.obstacle_locks(),
            self.points.exclusion_zones(),
            self.hand.as_ref(),
        );

        // Step 4: Solve anisotropic ORCA/PGS for every node + hard 1D-CBF clamp (M08).
        let mut commands = Vec::with_capacity(self.nodes.len());
        let mut infeasible_hold_count = 0_u32;

        for idx in 0..self.nodes.len() {
            let node = self.nodes[idx];
            let is_rtb = rtb_nodes.contains(&node.node_id);
            let cbf_info = if is_rtb {
                None
            } else {
                corridor_cmds
                    .iter()
                    .find(|&&(id, _, _, _, _, _)| id == node.node_id)
                    .copied()
            };

            let (v_pref, node_v_cap) = if let Some((_, _, cor_v, cbf_safe_v, _, _)) = cbf_info {
                let v_c = v_cap_corridor(delta_d, node.last_tau_fb_s, &self.params).min(cbf_safe_v);
                (cor_v, v_c)
            } else if !is_rtb
                && queued_staging_points
                    .iter()
                    .any(|&(id, _)| id == node.node_id)
            {
                let entry_pt = queued_staging_points
                    .iter()
                    .find(|&&(id, _)| id == node.node_id)
                    .map(|&(_, pt)| pt)
                    .unwrap_or(node.pos);
                // B07: Unadmitted corridor waiters route ONLY to entrance staging point!
                let v_h = v_cap_head_on(delta_d, node.last_tau_fb_s, &self.params);
                let diff = entry_pt - node.pos;
                let dist = diff.norm();
                let pref = if dist < 0.05 {
                    Vec3::ZERO
                } else {
                    diff.scale((dist * 2.0).min(v_h) / dist)
                };
                (pref, v_h)
            } else {
                let v_h = v_cap_head_on(delta_d, node.last_tau_fb_s, &self.params);
                let diff = node.goal - node.pos;
                let dist = diff.norm();
                let pref = if dist < 1e-3 {
                    Vec3::ZERO
                } else {
                    diff.scale((dist * 2.0).min(v_h) / dist)
                };
                (pref, v_h)
            };

            let mut out: AvoidanceOutput = self.workspace.solve_node(
                &self.nodes,
                idx,
                v_pref,
                node_v_cap,
                dt_s,
                now_ms,
                &self.params,
                &self.avoid_cfg,
                self.diff_drive_params.as_ref(),
                self.points.obstacle_locks(),
                self.points.exclusion_zones(),
                self.hand.as_ref(),
            );

            // M08: Hard post-ORCA longitudinal 1D-CBF verification for corridor occupants!
            if let Some((_, _, _, cbf_safe_v, _, tang)) = cbf_info {
                let v_long = out.velocity.dot(tang);
                if v_long > cbf_safe_v + 1e-5 {
                    let excess = v_long - cbf_safe_v;
                    out.velocity = out.velocity - tang.scale(excess);
                    if let (NodeMotionKind::PlanarDiffDrive, Some(dd)) =
                        (node.kind, self.diff_drive_params.as_ref())
                    {
                        out.diff_drive = Some(nh_orca_map(out.velocity, node.yaw_rad, dd));
                    }
                }
            }

            if matches!(out.status, SolverStatus::InfeasibleHoldFallback { .. }) {
                infeasible_hold_count = infeasible_hold_count.saturating_add(1);
                self.infeasible_hold_events_total =
                    self.infeasible_hold_events_total.saturating_add(1);
            }

            // R2-M03: Only record pre-delivery command here when deferred recording is off.
            if !self.defer_command_recording {
                if let Some(pred) = self.predictors.get_mut(idx) {
                    pred.record_command(now_ms, dt_s, out.velocity);
                }
            }

            commands.push(NodeCommand {
                node_id: node.node_id,
                velocity: out.velocity,
                diff_drive: out.diff_drive,
                status: out.status,
                active_constraints: out.active_constraints,
                min_ttc_s: out.min_ttc_s,
                chiral_applied: out.chiral_applied,
                // R3-B05: Expose UNRELAXED raw 1D-CBF speed cap to L3 LocalReflexGate!
                corridor_cbf_cap_m_s: cbf_info.map(|(_, _, _, _, raw_cap, _)| raw_cap),
                corridor_tangent: cbf_info.map(|(_, _, _, _, _, tang)| tang),
            });
        }

        SwarmStepOutput {
            now_ms,
            commands,
            committed_swaps,
            infeasible_hold_count,
            tau_max_s,
            v_cap_head_on_m_s: v_cap_ho,
            v_cap_corridor_m_s: v_cap_cor,
        }
    }

    /// Produces a bounded diagnostic summary snapshot suitable for MCP `get_swarm_state` (saturating counters).
    pub fn diagnostics(&self, now_ms: u32) -> SwarmDiagnostics {
        let mut active_nodes = 0_u16;
        let mut hold_nodes = 0_u16;
        let mut isolated_nodes = 0_u16;
        for n in &self.nodes {
            match n.lifecycle {
                NodeLifecycleState::Active => active_nodes = active_nodes.saturating_add(1),
                NodeLifecycleState::Hold => hold_nodes = hold_nodes.saturating_add(1),
                NodeLifecycleState::Isolated => isolated_nodes = isolated_nodes.saturating_add(1),
                NodeLifecycleState::EStopped => {}
            }
        }
        let mut backpressure = 0_u16;
        let mut closed = 0_u16;
        for c in self.lines.corridors() {
            if c.backpressure_active {
                backpressure = backpressure.saturating_add(1);
            }
            if c.closed_by_obstacle {
                closed = closed.saturating_add(1);
            }
        }
        let delta_d = self.params.delta_d_m();
        let sat_u16 = |n: usize| n.min(u16::MAX as usize) as u16;
        let active_exclusions = self
            .points
            .exclusion_zones()
            .iter()
            .filter(|z| z.is_active(now_ms))
            .count();

        SwarmDiagnostics {
            estop_latched: self.estop_latched,
            estop_reason: self.estop_reason.clone(),
            total_nodes: sat_u16(self.nodes.len()),
            active_nodes,
            hold_nodes,
            isolated_nodes,
            active_tickets: sat_u16(self.points.active_tickets(now_ms).len()),
            frozen_obstacle_locks: sat_u16(self.points.obstacle_locks().len()),
            active_exclusion_zones: sat_u16(active_exclusions),
            corridors_total: sat_u16(self.lines.corridors().len()),
            corridors_backpressure: backpressure,
            corridors_closed_by_obstacle: closed,
            tau_max_s: self.last_tau_max_s,
            v_cap_head_on_m_s: if self.estop_latched {
                0.0
            } else {
                v_cap_head_on(delta_d, self.last_tau_max_s, &self.params)
            },
            v_cap_corridor_m_s: if self.estop_latched {
                0.0
            } else {
                v_cap_corridor(delta_d, self.last_tau_max_s, &self.params)
            },
            infeasible_hold_events_total: self.infeasible_hold_events_total,
        }
    }

    fn rollback_node_receipts(&mut self, node_id: NodeId) {
        let mut i = 0;
        while i < self.active_ticket_receipts.len() {
            if self.active_ticket_receipts[i].1.node_id == node_id {
                let (_, rec) = self.active_ticket_receipts.remove(i);
                self.transactions.rollback_receipt(&rec);
            } else {
                i += 1;
            }
        }
    }

    fn sync_corridor_closures(&mut self) {
        let pm = &self.points;
        self.lines
            .sync_obstacle_closures(|cid| pm.is_corridor_blocked_by_obstacle(cid));
        for c in self.lines.corridors() {
            let cid = c.spec.corridor_id;
            let is_one_way = matches!(
                c.spec.direction,
                crate::line::CorridorDirection::Forward | crate::line::CorridorDirection::Reverse
            );
            self.transactions.upsert_corridor(CorridorResourceState {
                corridor_id: cid,
                is_single_file: c.single_file_enforced,
                is_one_way_only: is_one_way,
                closed_by_obstacle: c.closed_by_obstacle,
            });
        }
    }

    /// Helper exposing read access to a corridor runtime by ID.
    pub fn corridor(&self, id: CorridorId) -> Option<&CorridorRuntime> {
        self.lines.corridor(id)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::line::{CorridorDirection, CorridorKind};
    use crate::math::Vec2;
    use crate::surface::OverflowPolicy;
    use crate::types::{ExclusionBinding, ExclusionShape};

    fn rect_poly(x0: f32, y0: f32, x1: f32, y1: f32) -> Vec<Vec2> {
        alloc::vec![
            Vec2::new(x0, y0),
            Vec2::new(x1, y0),
            Vec2::new(x1, y1),
            Vec2::new(x0, y1),
        ]
    }

    #[test]
    fn end_to_end_scheduler_handles_so101_exclusion_isolation_and_estop() {
        let params = SafetyParams::default();
        let mut sched =
            SwarmScheduler::new(params, AvoidanceConfig::default(), SwapConfig::default());

        for id in 0..4 {
            sched.register_node(
                id,
                NodeMotionKind::PlanarDiffDrive,
                Vec3::new(-1.0, (id as f32) * 0.35 - 0.5, 0.0),
            );
        }

        // Mount protected SO-101 cylinder at origin
        assert!(sched
            .set_protected_exclusion_zone(ExclusionZone::so101_default_cylinder(
                String::from("so101_arm"),
                0.0,
                0.0,
                0,
                0,
            ))
            .is_ok());

        // B02: Untrusted caller cannot shrink or expire protected SO-101 cylinder
        let shrink = ExclusionZone {
            zone_id: String::from("so101_arm"),
            shape: ExclusionShape::Cylinder {
                center_x: 0.0,
                center_y: 0.0,
                z_min: 0.0,
                z_max: 0.5,
                radius_m: 0.01,
            },
            binding: ExclusionBinding::Static,
            created_at_ms: 10,
            ttl_ms: 1,
            protected: false,
        };
        assert!(matches!(
            sched.set_exclusion_zone(shrink),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // Define a narrow gate corridor
        assert!(sched
            .define_corridor(CorridorSpec {
                corridor_id: 1,
                kind: CorridorKind::NarrowGate,
                waypoints: alloc::vec![Vec3::new(-1.0, 1.0, 0.0), Vec3::new(1.0, 1.0, 0.0)],
                width_m: 0.22,
                direction: CorridorDirection::AlternatingOneWay,
                max_speed_m_s: 0.4,
                handoff_station_id: None,
                alternating_batch_limit: 4,
            })
            .is_ok());

        let layers = alloc::vec![TrafficLayer {
            layer_id: 0,
            z_m: 0.0,
            heading_rad: 0.0,
        }];
        let zones = alloc::vec![
            SurfaceZone {
                zone_id: 1,
                layer_id: 0,
                polygon_2d: rect_poly(0.6, -1.0, 2.0, 1.0),
                target_quota: 2,
                max_capacity: 3,
                staging_reserve: 1,
                priority: 2,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: true,
            },
            SurfaceZone {
                zone_id: 2,
                layer_id: 0,
                polygon_2d: rect_poly(-2.5, -1.0, -1.5, 1.0),
                target_quota: 0,
                max_capacity: 4,
                staging_reserve: 0,
                priority: 0,
                overflow: OverflowPolicy::Park,
                is_park_zone: true,
                allow_bidirectional_exchange: false,
            },
        ];
        assert!(sched.set_surface_quota(layers, zones, 100).is_ok());

        let out = sched.step(120, 0.02);
        assert_eq!(out.commands.len(), 4);

        let lock = sched.isolate_node(0, 140);
        assert!(lock.is_some());
        let diag = sched.diagnostics(140);
        assert_eq!(diag.isolated_nodes, 1);
        assert_eq!(diag.frozen_obstacle_locks, 1);

        // E-stop zeroes all commands AND blocks set_exclusion_zone (B02)!
        sched.emergency_stop("operator_test");
        let estop_out = sched.step(160, 0.02);
        assert!(estop_out.commands.iter().all(|c| c.velocity == Vec3::ZERO));
        assert!(sched.diagnostics(160).estop_latched);
        assert!(matches!(
            sched.set_exclusion_zone(ExclusionZone {
                zone_id: String::from("new_zone"),
                shape: ExclusionShape::Cylinder {
                    center_x: 1.0,
                    center_y: 1.0,
                    z_min: 0.0,
                    z_max: 0.5,
                    radius_m: 0.2,
                },
                binding: ExclusionBinding::Static,
                created_at_ms: 160,
                ttl_ms: 0,
                protected: false,
            }),
            Err(SwarmError::OperationBlocked { .. })
        ));

        sched.clear_emergency_stop();
        assert!(!sched.is_estop_latched());
    }

    #[test]
    fn b03_b04_b07_m02_no_lock_leak_on_rejected_ticket_and_station_exclusive() {
        let params = SafetyParams::default();
        let mut sched =
            SwarmScheduler::new(params, AvoidanceConfig::default(), SwapConfig::default());
        sched.register_node(
            1,
            NodeMotionKind::PlanarDiffDrive,
            Vec3::new(-1.0, 0.0, 0.0),
        );
        sched.register_node(
            2,
            NodeMotionKind::PlanarDiffDrive,
            Vec3::new(-1.0, 0.4, 0.0),
        );

        let layers = alloc::vec![TrafficLayer {
            layer_id: 0,
            z_m: 0.0,
            heading_rad: 0.0,
        }];
        let zones = alloc::vec![
            SurfaceZone {
                zone_id: 1,
                layer_id: 0,
                polygon_2d: rect_poly(-2.0, -1.0, -0.2, 1.0),
                target_quota: 2,
                max_capacity: 2,
                staging_reserve: 0,
                priority: 1,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: false,
            },
            SurfaceZone {
                zone_id: 2,
                layer_id: 0,
                polygon_2d: rect_poly(0.2, -1.0, 2.0, 1.0),
                target_quota: 0,
                max_capacity: 1,
                staging_reserve: 0,
                priority: 1,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: false,
            },
        ];
        assert!(sched.set_surface_quota(layers, zones, 0).is_ok());

        // B03: AI grant_ticket cannot inject RtbCharge; trusted L3 inject_l3_rtb_ticket CAN!
        assert!(matches!(
            sched.grant_ticket(
                NodeSelector::Explicit(1),
                3,
                TicketRole::RtbCharge,
                TicketTarget::Position(Vec3::new(-1.5, 0.0, 0.0)),
                10,
                1,
            ),
            Err(SwarmError::OperationBlocked { .. })
        ));
        assert!(sched
            .inject_l3_rtb_ticket(1, TicketTarget::Position(Vec3::new(-1.5, 0.0, 0.0)), 10, 0)
            .is_ok());

        // B04 exact Codex counterexample: Node 1 tries Zone 2 + Station 9 -> rejected by RTB protection
        // AND must leak ZERO locks so Node 2 can cleanly acquire Zone 2 + Station 9!
        assert!(matches!(
            sched.grant_ticket(
                NodeSelector::Explicit(1),
                2,
                TicketRole::Payload,
                TicketTarget::ZoneTransfer {
                    from_zone: 1,
                    to_zone: 2,
                    via_corridor: None,
                    station_id: Some(9),
                    target_pos: Vec3::new(1.0, 0.0, 0.0),
                },
                20,
                5_000,
            ),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // Node 2 MUST succeed on Zone 2 + Station 9 (proves ZERO lock leak!)
        let t2 = sched.grant_ticket(
            NodeSelector::Explicit(2),
            2,
            TicketRole::Payload,
            TicketTarget::ZoneTransfer {
                from_zone: 1,
                to_zone: 2,
                via_corridor: None,
                station_id: Some(9),
                target_pos: Vec3::new(1.0, 0.0, 0.0),
            },
            30,
            100, // short TTL to test expiration cleanup
        );
        assert!(t2.is_ok());

        // M02: Standalone TicketTarget::Station on Station 9 MUST be blocked while Node 2 holds it!
        sched.register_node(3, NodeMotionKind::PlanarDiffDrive, Vec3::new(0.0, 2.0, 0.0));
        assert!(matches!(
            sched.grant_ticket(
                NodeSelector::Explicit(3),
                2,
                TicketRole::ArmHandoff,
                TicketTarget::Station {
                    station_id: 9,
                    pos: Vec3::new(1.0, 0.0, 0.0),
                },
                40,
                1_000,
            ),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // Advance past TTL (30 + 100 = 130 ms) -> expiration MUST release Station 9!
        let _ = sched.step(200, 0.02);
        assert!(sched
            .grant_ticket(
                NodeSelector::Explicit(3),
                2,
                TicketRole::ArmHandoff,
                TicketTarget::Station {
                    station_id: 9,
                    pos: Vec3::new(1.0, 0.0, 0.0),
                },
                200,
                1_000,
            )
            .is_ok());

        // B07: Non-existent corridor ID 999 MUST fail instead of silently committing!
        assert!(matches!(
            sched.grant_ticket(
                NodeSelector::Explicit(2),
                2,
                TicketRole::Payload,
                TicketTarget::ZoneTransfer {
                    from_zone: 1,
                    to_zone: 2,
                    via_corridor: Some(999),
                    station_id: None,
                    target_pos: Vec3::new(1.0, 0.0, 0.0),
                },
                220,
                1_000,
            ),
            Err(SwarmError::NotFound { .. })
        ));
    }

    #[test]
    fn b07_reverse_corridor_rejects_forward_and_queued_waiters_stage_at_entrance() {
        let params = SafetyParams::default();
        let mut sched =
            SwarmScheduler::new(params, AvoidanceConfig::default(), SwapConfig::default());
        sched.register_node(
            1,
            NodeMotionKind::PlanarDiffDrive,
            Vec3::new(-1.0, 0.0, 0.0),
        );
        sched.register_node(2, NodeMotionKind::PlanarDiffDrive, Vec3::new(1.5, 0.5, 0.0));

        // Reverse-only corridor from (1.0, 0) -> (-1.0, 0) (waypoints start at (-1,0) -> (1,0))
        assert!(sched
            .define_corridor(CorridorSpec {
                corridor_id: 6,
                kind: CorridorKind::NarrowGate,
                waypoints: alloc::vec![Vec3::new(-1.0, 0.0, 0.0), Vec3::new(1.0, 0.0, 0.0)],
                width_m: 0.22,
                direction: CorridorDirection::Reverse,
                max_speed_m_s: 0.4,
                handoff_station_id: None,
                alternating_batch_limit: 4,
            })
            .is_ok());

        let layers = alloc::vec![TrafficLayer {
            layer_id: 0,
            z_m: 0.0,
            heading_rad: 0.0,
        }];
        let zones = alloc::vec![
            SurfaceZone {
                zone_id: 1,
                layer_id: 0,
                polygon_2d: rect_poly(-2.0, -1.0, -0.5, 1.0),
                target_quota: 1,
                max_capacity: 2,
                staging_reserve: 0,
                priority: 1,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: false,
            },
            SurfaceZone {
                zone_id: 2,
                layer_id: 0,
                polygon_2d: rect_poly(0.5, -1.0, 2.0, 1.0),
                target_quota: 1,
                max_capacity: 2,
                staging_reserve: 0,
                priority: 1,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: false,
            },
        ];
        assert!(sched.set_surface_quota(layers, zones, 0).is_ok());

        // Node 1 attempting Forward (-1 -> +1) on Reverse-only corridor 6 MUST fail!
        assert!(matches!(
            sched.grant_ticket(
                NodeSelector::Explicit(1),
                2,
                TicketRole::Payload,
                TicketTarget::ZoneTransfer {
                    from_zone: 1,
                    to_zone: 2,
                    via_corridor: Some(6),
                    station_id: None,
                    target_pos: Vec3::new(1.2, 0.0, 0.0),
                },
                10,
                5_000,
            ),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // Node 2 moving Reverse (+1.5 -> -1.2) on Reverse-only corridor 6 MUST succeed AND actually enqueue!
        assert!(sched
            .grant_ticket(
                NodeSelector::Explicit(2),
                2,
                TicketRole::Payload,
                TicketTarget::ZoneTransfer {
                    from_zone: 2,
                    to_zone: 1,
                    via_corridor: Some(6),
                    station_id: None,
                    target_pos: Vec3::new(-1.2, 0.0, 0.0),
                },
                20,
                5_000,
            )
            .is_ok());
        let cor6 = sched.corridor(6);
        assert!(cor6.is_some());
        if let Some(c) = cor6 {
            assert_eq!(c.queue_reverse.len(), 1);
            assert_eq!(c.queue_forward.len(), 0);
        }
    }

    #[test]
    fn m06_silent_telemetry_ages_tau_fb_to_hold_and_exec_writeback_works() {
        let params = SafetyParams::default();
        let mut sched =
            SwarmScheduler::new(params, AvoidanceConfig::default(), SwapConfig::default());
        sched.register_node(0, NodeMotionKind::PlanarHolonomic, Vec3::ZERO);
        assert!(sched.update_telemetry(
            NodeTelemetry {
                node_id: 0,
                t_meas_ms: 100,
                pos: Vec3::ZERO,
                vel: Vec3::new(0.2, 0.0, 0.0),
                yaw_rad: 0.0,
                batt_mv: 4100,
                batt_rem_s: 600,
            },
            100,
        ));
        sched.record_executed_commands(&[(0, Vec3::ZERO)], 100, 0.02);

        // Step at 500 ms with NO new telemetry -> age 400 ms > 300 ms -> MUST transition to Hold!
        let out = sched.step(500, 0.02);
        assert_eq!(out.commands[0].status, SolverStatus::LatencyHold);
        assert_eq!(sched.nodes()[0].lifecycle, NodeLifecycleState::Hold);
    }

    #[test]
    fn hundred_node_step_runs_cleanly_without_panics() {
        let params = SafetyParams::default();
        let mut sched =
            SwarmScheduler::new(params, AvoidanceConfig::default(), SwapConfig::default());
        for i in 0..100_u16 {
            let row = (i / 10) as f32;
            let col = (i % 10) as f32;
            let pos = Vec3::new(-2.0 + col * 0.4, -2.0 + row * 0.4, 0.0);
            sched.register_node(i, NodeMotionKind::PlanarDiffDrive, pos);
            if let Some(n) = sched.nodes_mut().last_mut() {
                n.goal = Vec3::new(2.0 - col * 0.4, 2.0 - row * 0.4, 0.0);
            }
        }
        let out = sched.step(20, 0.02);
        assert_eq!(out.commands.len(), 100);
        for cmd in &out.commands {
            assert!(cmd.velocity.is_finite());
            assert!(cmd.diff_drive.is_some());
        }
    }

    #[test]
    fn r2_b01_b02_b03_b04_reconfig_deducts_reserved_rtb_detaches_corridor_and_rollback_revokes_ticket(
    ) {
        let params = SafetyParams::default();
        let mut sched =
            SwarmScheduler::new(params, AvoidanceConfig::default(), SwapConfig::default());
        sched.register_node(
            1,
            NodeMotionKind::PlanarDiffDrive,
            Vec3::new(-1.0, 0.0, 0.0),
        );
        sched.register_node(
            2,
            NodeMotionKind::PlanarDiffDrive,
            Vec3::new(-1.0, 0.3, 0.0),
        );
        sched.register_node(
            3,
            NodeMotionKind::PlanarDiffDrive,
            Vec3::new(-0.175, 0.0, 0.0),
        );

        assert!(sched
            .define_corridor(CorridorSpec {
                corridor_id: 10,
                kind: CorridorKind::NarrowGate,
                waypoints: alloc::vec![Vec3::new(-0.4, 0.0, 0.0), Vec3::new(0.4, 0.0, 0.0)],
                width_m: 0.22,
                direction: CorridorDirection::Forward,
                max_speed_m_s: 0.4,
                handoff_station_id: None,
                alternating_batch_limit: 4,
            })
            .is_ok());

        let layers = alloc::vec![TrafficLayer {
            layer_id: 0,
            z_m: 0.0,
            heading_rad: 0.0,
        }];
        let zones = alloc::vec![
            SurfaceZone {
                zone_id: 1,
                layer_id: 0,
                polygon_2d: rect_poly(-2.0, -1.0, -0.5, 1.0),
                target_quota: 2,
                max_capacity: 2,
                staging_reserve: 0,
                priority: 1,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: false,
            },
            SurfaceZone {
                zone_id: 2,
                layer_id: 0,
                polygon_2d: rect_poly(0.5, -1.0, 2.0, 1.0),
                target_quota: 1,
                max_capacity: 1,
                staging_reserve: 0,
                priority: 1,
                overflow: OverflowPolicy::Park,
                is_park_zone: false,
                allow_bidirectional_exchange: false,
            },
        ];
        assert!(sched
            .set_surface_quota(layers.clone(), zones.clone(), 0)
            .is_ok());

        // R2-B02: Node 3 at x=-0.175 is NOT physically in Zone 1 or Zone 2 (`current_zone == None`)!
        let n3 = sched.nodes().iter().find(|n| n.node_id == 3);
        assert!(n3.is_some());
        if let Some(n3) = n3 {
            assert_eq!(n3.current_zone, None);
        }

        // Node 1 reserves Zone 2 via Corridor 10 (fills Zone 2's working_capacity=1)
        let g1 = sched.grant_ticket(
            NodeSelector::Explicit(1),
            2,
            TicketRole::Payload,
            TicketTarget::ZoneTransfer {
                from_zone: 1,
                to_zone: 2,
                via_corridor: Some(10),
                station_id: None,
                target_pos: Vec3::new(1.2, 0.0, 0.0),
            },
            10,
            5_000,
        );
        assert!(g1.is_ok());
        assert_eq!(sched.corridor(10).map(|c| c.queue_forward.len()), Some(1));

        // R2-B01: Re-calling set_surface_quota MUST deduct Node 1's in-flight reservation from Zone 2!
        let alloc2 = sched.set_surface_quota(layers, zones, 20);
        assert!(alloc2.is_ok());
        if let Ok(a2) = alloc2 {
            let anon_in_z2 = a2.assignments.iter().filter(|a| a.zone_id == 2).count();
            assert_eq!(
                anon_in_z2, 0,
                "anonymous node double-allocated into reserved Zone 2!"
            );
            if let Some(n3_after) = sched.nodes().iter().find(|n| n.node_id == 3) {
                if a2.unplaced_overflow_nodes.contains(&3) {
                    assert_eq!(n3_after.target_zone, None);
                    assert_eq!(n3_after.goal, n3_after.pos);
                }
            }
        }

        // R2-B03: Injecting L3 RTB on Node 1 MUST immediately clear Corridor 10 queue & roll back Zone 2 reservation!
        assert!(sched
            .inject_l3_rtb_ticket(1, TicketTarget::Position(Vec3::new(-1.8, 0.0, 0.0)), 30, 0)
            .is_ok());
        assert_eq!(sched.corridor(10).map(|c| c.queue_forward.len()), Some(0));
        assert_eq!(sched.transactions().active_tx_count(), 0);

        // R2-B04: Now Node 2 reserves Zone 2; rolling back its tx_id MUST also revoke its Active ticket!
        let g2 = sched.grant_ticket(
            NodeSelector::Explicit(2),
            2,
            TicketRole::Payload,
            TicketTarget::ZoneTransfer {
                from_zone: 1,
                to_zone: 2,
                via_corridor: Some(10),
                station_id: None,
                target_pos: Vec3::new(1.2, 0.0, 0.0),
            },
            40,
            5_000,
        );
        let tx_id = match g2 {
            Ok(GrantTicketResult {
                transaction: Some(TransactionOutcome::DirectCommit { receipts }),
                ..
            }) => receipts[0].tx_id,
            other => panic!("expected DirectCommit, got {:?}", other),
        };
        assert!(sched.rollback_migration_receipt(tx_id));
        assert!(sched.points().active_ticket_for_node(2, 40).is_none());
        assert_eq!(sched.corridor(10).map(|c| c.queue_forward.len()), Some(0));
    }

    #[test]
    fn r2_m01_mixed_latency_29_nodes_spatial_hash_never_blinds_fast_pair() {
        let params = SafetyParams {
            clk_offset_bound_s: 0.0,
            tau_act_s: 0.0,
            ..SafetyParams::default()
        };
        let mut sched =
            SwarmScheduler::new(params, AvoidanceConfig::default(), SwapConfig::default());

        // Codex discriminating coordinates: x=1.10 and x=2.24 (1.14 m apart: old 300ms grid blinds,
        // new tau=0 grid detects cleanly!).
        sched.register_node(
            0,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(1.10, 0.0, 0.0),
        );
        sched.register_node(
            1,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(2.24, 0.0, 0.0),
        );
        for id in 2..29_u16 {
            sched.register_node(
                id,
                NodeMotionKind::PlanarHolonomic,
                Vec3::new(-4.0 + (id as f32) * 0.25, 3.5, 0.0),
            );
        }

        assert!(sched.update_telemetry(
            NodeTelemetry {
                node_id: 0,
                t_meas_ms: 970,
                pos: Vec3::new(1.10, 0.0, 0.0),
                vel: Vec3::new(0.32, 0.0, 0.0),
                yaw_rad: 0.0,
                batt_mv: 4100,
                batt_rem_s: 600,
            },
            1_000,
        ));
        assert!(sched.update_telemetry(
            NodeTelemetry {
                node_id: 1,
                t_meas_ms: 970,
                pos: Vec3::new(2.24, 0.0, 0.0),
                vel: Vec3::new(-0.32, 0.0, 0.0),
                yaw_rad: 0.0,
                batt_mv: 4100,
                batt_rem_s: 600,
            },
            1_000,
        ));
        for id in 2..29_u16 {
            let p = sched.nodes()[id as usize].pos;
            assert!(sched.update_telemetry(
                NodeTelemetry {
                    node_id: id,
                    t_meas_ms: 700,
                    pos: p,
                    vel: Vec3::ZERO,
                    yaw_rad: 0.0,
                    batt_mv: 4100,
                    batt_rem_s: 600,
                },
                1_000,
            ));
        }
        sched.nodes_mut()[0].goal = Vec3::new(3.5, 0.0, 0.0);
        sched.nodes_mut()[1].goal = Vec3::new(0.0, 0.0, 0.0);

        let out = sched.step(1_000, 0.02);
        assert!(
            out.commands[0].min_ttc_s < 2.5,
            "mixed-latency spatial hash missed fast oncoming peer at 1.10 vs 2.24: min_ttc={}",
            out.commands[0].min_ttc_s
        );
    }

    #[test]
    fn r3_b01_b02_b03_b04_m03_cross_layer_protection_polygon_check_rtb_batch_and_deferred_smith() {
        let params = SafetyParams::default();
        let mut sched =
            SwarmScheduler::new(params, AvoidanceConfig::default(), SwapConfig::default());
        sched.set_defer_command_recording(true);
        sched.register_node(
            1,
            NodeMotionKind::PlanarDiffDrive,
            Vec3::new(-1.0, 0.0, 0.0),
        );
        sched.register_node(
            2,
            NodeMotionKind::PlanarDiffDrive,
            Vec3::new(0.8, -1.9, 0.0),
        );

        assert!(sched
            .define_corridor(CorridorSpec {
                corridor_id: 20,
                kind: CorridorKind::NarrowGate,
                waypoints: alloc::vec![Vec3::new(-0.4, 0.0, 0.0), Vec3::new(0.4, 0.0, 0.0)],
                width_m: 0.22,
                direction: CorridorDirection::AlternatingOneWay,
                max_speed_m_s: 0.4,
                handoff_station_id: None,
                alternating_batch_limit: 4,
            })
            .is_ok());

        let layers_z0 = alloc::vec![TrafficLayer {
            layer_id: 0,
            z_m: 0.0,
            heading_rad: 0.0,
        }];
        let z1 = SurfaceZone {
            zone_id: 1,
            layer_id: 0,
            polygon_2d: rect_poly(-2.0, -1.0, -0.5, 1.0),
            target_quota: 1,
            max_capacity: 2,
            staging_reserve: 0,
            priority: 2,
            overflow: OverflowPolicy::Park,
            is_park_zone: false,
            allow_bidirectional_exchange: false,
        };
        let z2 = SurfaceZone {
            zone_id: 2,
            layer_id: 0,
            polygon_2d: rect_poly(0.5, -2.2, 1.5, -1.6),
            target_quota: 1,
            max_capacity: 2,
            staging_reserve: 0,
            priority: 1,
            overflow: OverflowPolicy::Park,
            is_park_zone: false,
            allow_bidirectional_exchange: false,
        };
        assert!(sched
            .set_surface_quota(layers_z0, alloc::vec![z1.clone(), z2.clone()], 0)
            .is_ok());

        // R3-B02: ZoneTransfer with target_pos OUTSIDE declared `to_zone` (Zone 1) MUST be rejected!
        assert!(matches!(
            sched.grant_ticket(
                NodeSelector::Explicit(1),
                2,
                TicketRole::Payload,
                TicketTarget::ZoneTransfer {
                    from_zone: 1,
                    to_zone: 1,
                    via_corridor: None,
                    station_id: None,
                    target_pos: Vec3::new(0.8, -1.9, 0.0),
                },
                10,
                5_000,
            ),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // Grant Node 1 a valid ZoneTransfer into Zone 2 at [0.8, -1.9, 0.0] via Corridor 20
        let g1 = sched.grant_ticket(
            NodeSelector::Explicit(1),
            2,
            TicketRole::Payload,
            TicketTarget::ZoneTransfer {
                from_zone: 1,
                to_zone: 2,
                via_corridor: Some(20),
                station_id: None,
                target_pos: Vec3::new(0.8, -1.9, 0.0),
            },
            20,
            5_000,
        );
        assert!(g1.is_ok());
        // R3-B01: Anonymous Node 2's goal MUST NOT collide with Node 1's ticket target [0.8, -1.9, 0.0]!
        let n2_goal_after_ticket = sched.nodes()[1].goal;
        assert!(
            n2_goal_after_ticket.dist(Vec3::new(0.8, -1.9, 0.0)) >= params.d_phys_m
                || n2_goal_after_ticket == sched.nodes()[1].pos
        );

        // R3-B04: Corridor 20 is reserved by active tx -> redefining Corridor 20 MUST be rejected!
        assert!(matches!(
            sched.define_corridor(CorridorSpec {
                corridor_id: 20,
                kind: CorridorKind::NarrowGate,
                waypoints: alloc::vec![Vec3::new(-0.4, 0.0, 0.0), Vec3::new(0.4, 0.0, 0.0)],
                width_m: 0.22,
                direction: CorridorDirection::Forward,
                max_speed_m_s: 0.4,
                handoff_station_id: None,
                alternating_batch_limit: 4,
            }),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // R3-B01 cross-layer reconfig: move Zone 2 up to z=1.0 AND create Zone 3 at z=0.0 covering [0.8,-1.9,0]!
        // Node 2 MUST NOT receive a slot overlapping Node 1's real 3D target [0.8, -1.9, 0.0]!
        let layers_2 = alloc::vec![
            TrafficLayer {
                layer_id: 0,
                z_m: 0.0,
                heading_rad: 0.0,
            },
            TrafficLayer {
                layer_id: 1,
                z_m: 1.0,
                heading_rad: 0.0,
            },
        ];
        let mut z2_moved = z2;
        z2_moved.layer_id = 1;
        let z3_at_z0 = SurfaceZone {
            zone_id: 3,
            layer_id: 0,
            polygon_2d: rect_poly(0.5, -2.2, 1.5, -1.6),
            target_quota: 1,
            max_capacity: 2,
            staging_reserve: 0,
            priority: 3,
            overflow: OverflowPolicy::Park,
            is_park_zone: false,
            allow_bidirectional_exchange: false,
        };
        let reconf = sched.set_surface_quota(layers_2, alloc::vec![z1, z2_moved, z3_at_z0], 30);
        assert!(reconf.is_ok());
        if let Ok(alloc) = reconf {
            for a in &alloc.assignments {
                if a.node_id == 2 {
                    assert!(
                        a.slot_pos.dist(Vec3::new(0.8, -1.9, 0.0)) >= params.d_phys_m,
                        "cross-layer reconfig assigned slot colliding with reserved 3D target: {:?}",
                        a.slot_pos
                    );
                }
            }
        }

        // R3-B04: Rollback tx MUST reset Node 1's motion goal back to pos!
        let tx_id = match g1 {
            Ok(GrantTicketResult {
                transaction: Some(TransactionOutcome::DirectCommit { receipts }),
                ..
            }) => receipts[0].tx_id,
            _ => 0,
        };
        assert!(sched.rollback_migration_receipt(tx_id));
        assert_eq!(sched.nodes()[0].goal, sched.nodes()[0].pos);

        // R3-B03: Inject L3 RTB on Node 1 -> plan_cross_zone_batch MUST reject Node 1!
        assert!(sched
            .inject_l3_rtb_ticket(1, TicketTarget::Position(Vec3::new(-1.8, 0.0, 0.0)), 40, 0)
            .is_ok());
        assert!(matches!(
            sched.plan_cross_zone_batch(&[MigrationRequest {
                node_id: 1,
                from_zone: 1,
                to_zone: 3,
                via_corridor: None,
                station_id: None,
            }]),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // R2-M03: Deferred command recording leaves predictor_command_count == 0 during step()!
        let _ = sched.step(60, 0.02);
        assert_eq!(sched.predictor_command_count(1), Some(0));
        sched.record_executed_commands(&[(1, Vec3::new(-0.1, 0.0, 0.0))], 60, 0.02);
        assert_eq!(sched.predictor_command_count(1), Some(1));
        assert_eq!(sched.predictor_command_count(2), Some(0));
    }
}
