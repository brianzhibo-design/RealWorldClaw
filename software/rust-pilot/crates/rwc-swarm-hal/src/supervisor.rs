//! L3 deterministic safety reflex supervisor (`SwarmSupervisor`), lock-free gateway E-STOP latch
//! (`GatewayEstopHandle`), onboard watchdog state machine (`OnboardWatchdog`), and per-tick
//! `LocalReflexGate`.
//!
//! Safety invariants enforced unconditionally:
//! - Lock-free `AtomicBool` gateway E-STOP latch; **AI agents can never reset E-STOP**.
//! - Node telemetry timeout `> 300 ms` -> `HOLD`; `> 1000 ms` -> `Isolated`, revoking ONLY its
//!   logical ticket while freezing physical occupancy into a persistent `StaticObstacleLock`
//!   (closing any narrow corridor it stalled in). **AI agents can never clear `StaticObstacleLock`**.
//! - Strict safety severity merge across `NodeLifecycleState` and `WatchdogState`:
//!   `EStopLocked / EStopped > Isolated > LocalizationLostStop / StopOrLand > Hold > Active`.
//! - All reflex branches enforce planar `z = 0`, `v_cap_m_s` speed clamping, and final
//!   `nh_orca_map` differential-drive wheel recalculation so `velocity` and `diff_drive`
//!   wheel speeds can NEVER contradict each other (B08).
//! - Localization freshness uses the node's actual measurement timestamp `t_meas_ms` (B09).
//! - Low-battery RTB uses trusted `inject_l3_rtb_ticket` and automatically re-injects whenever
//!   battery remains below `batt_floor_s` without an active `RtbCharge` ticket (B03).

use std::collections::BTreeMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use rwc_swarm_core::{
    brake_towards_zero, nh_orca_map, v_cap_corridor, v_cap_head_on, DiffDriveCommand,
    DiffDriveParams, GeofenceBounds, LockId, NodeCommand, NodeId, NodeLifecycleState,
    NodeMotionKind, NodeTelemetry, SafetyParams, SolverStatus, StaticObstacleLock, SwarmScheduler,
    TicketRole, TicketTarget, Vec3,
};
use serde::{Deserialize, Serialize};

use crate::adapter::{CapabilityEnvelope, So101ExclusionAdapter, SwarmRunMode};
use crate::error::HalError;
use crate::wire::{
    downlink_sched_flags, BroadcastSchedMode, DownlinkBroadcastFrame, MIN_BATT_FLOOR_S,
};

/// Hard-coded node communication timeout entering `HOLD` (ms).
pub const NODE_TIMEOUT_HOLD_MS: u32 = 300;
/// Hard-coded node communication timeout entering `Isolated` + `StaticObstacleLock` (ms).
pub const NODE_TIMEOUT_ISOLATE_MS: u32 = 1_000;
/// Hard-coded localization loss cutoff (ms).
pub const NODE_LOC_LOSS_STOP_MS: u32 = 200;
/// Controlled emergency descent speed cap for 3D hover nodes under onboard watchdog `StopOrLand` (m/s).
pub const WATCHDOG_LAND_SPEED_M_S: f32 = 0.35;

/// Principal identity attempting a privileged safety reset or physical clearance action.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub enum ResetAuthorization {
    /// Automated AI / MCP caller — strictly forbidden from clearing E-STOP or `StaticObstacleLock`.
    AiAgent,
    /// Explicit human operator action with a non-empty audit confirmation token.
    HumanOperator { confirmation_token: String },
}

/// Lock-free, thread-safe gateway E-STOP handle shared between MCP `stop_all`, UI, and L3 supervisor.
///
/// Triggering E-STOP performs an atomic `SeqCst` store without acquiring any scheduler lock.
#[derive(Debug, Clone)]
pub struct GatewayEstopHandle {
    latched: Arc<AtomicBool>,
    reason: Arc<Mutex<String>>,
}

impl Default for GatewayEstopHandle {
    fn default() -> Self {
        Self::new()
    }
}

impl GatewayEstopHandle {
    pub fn new() -> Self {
        Self {
            latched: Arc::new(AtomicBool::new(false)),
            reason: Arc::new(Mutex::new(String::new())),
        }
    }

    /// Lock-free E-STOP latch: immediately sets `AtomicBool` with `SeqCst` ordering.
    /// Safe to invoke from `stop_all` even if `PermissionMode::ReadOnly` or rate-limited.
    pub fn trigger_lockfree(&self, reason: &str) {
        self.latched.store(true, Ordering::SeqCst);
        if let Ok(mut guard) = self.reason.try_lock() {
            guard.clear();
            guard.push_str(reason);
        }
    }

    /// Lock-free read of the current gateway E-STOP latch state.
    #[inline]
    pub fn is_latched(&self) -> bool {
        self.latched.load(Ordering::SeqCst)
    }

    /// Returns the latched E-STOP reason string (non-blocking fallback if contended).
    pub fn reason(&self) -> String {
        match self.reason.try_lock() {
            Ok(g) => g.clone(),
            Err(_) => "estop_latched".to_owned(),
        }
    }

    /// Resets the gateway E-STOP latch ONLY for an authorized human operator.
    /// Strictly refuses `ResetAuthorization::AiAgent`.
    pub fn reset(&self, auth: &ResetAuthorization) -> Result<(), HalError> {
        match auth {
            ResetAuthorization::AiAgent => Err(HalError::AiCannotResetEstop),
            ResetAuthorization::HumanOperator { confirmation_token } => {
                if confirmation_token.trim().is_empty() {
                    return Err(HalError::InvalidHumanAuthorization {
                        reason: "human E-STOP reset requires a non-empty confirmation_token"
                            .to_owned(),
                    });
                }
                if let Ok(mut guard) = self.reason.lock() {
                    guard.clear();
                }
                self.latched.store(false, Ordering::SeqCst);
                Ok(())
            }
        }
    }
}

/// Onboard firmware-level watchdog state machine (independent of host radio link).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum WatchdogState {
    #[default]
    Nominal,
    /// `> 300 ms` without valid CRC downlink heartbeat -> brake to zero and hold.
    Hold,
    /// `> 1000 ms` without heartbeat -> stop motors (2D) or controlled land `<= 0.35 m/s` (3D).
    StopOrLand,
    /// `> 200 ms` without fresh localization fix -> immediate stop/land.
    LocalizationLostStop,
    /// Latched hardware/radio `ESTOP` frame received -> motor PWM cut until physical/human reset.
    EStopLocked,
}

/// Deterministic model of one node's onboard watchdog timer (lives on node firmware, cannot be
/// disabled or extended past hard safety ceilings by AI).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct OnboardWatchdog {
    pub node_id: NodeId,
    pub last_heartbeat_ms: u32,
    pub last_loc_fix_ms: u32,
    pub state: WatchdogState,
    pub hold_timeout_ms: u32,
    pub stop_timeout_ms: u32,
    pub loc_loss_timeout_ms: u32,
    /// Optional known radio uplink latency allowance (capped so `loc_loss_timeout_ms + allowance <= 300 ms`).
    pub uplink_delay_allowance_ms: u32,
}

impl OnboardWatchdog {
    pub fn new(node_id: NodeId, now_ms: u32) -> Self {
        Self {
            node_id,
            last_heartbeat_ms: now_ms,
            last_loc_fix_ms: now_ms,
            state: WatchdogState::Nominal,
            hold_timeout_ms: NODE_TIMEOUT_HOLD_MS,
            stop_timeout_ms: NODE_TIMEOUT_ISOLATE_MS,
            loc_loss_timeout_ms: NODE_LOC_LOSS_STOP_MS,
            uplink_delay_allowance_ms: 0,
        }
    }

    /// Processes a CRC-verified downlink broadcast heartbeat on the node.
    pub fn on_valid_broadcast(&mut self, now_ms: u32, frame: &DownlinkBroadcastFrame) {
        self.last_heartbeat_ms = now_ms;
        if frame.is_estop() {
            self.state = WatchdogState::EStopLocked;
        }
    }

    /// Records a localization fix using the **actual measurement timestamp `t_meas_ms`** (B09),
    /// rejecting regressive / older-than-already-recorded timestamps.
    pub fn on_localization_fix(&mut self, t_meas_ms: u32) {
        // Wrap-safe forward check: only advance `last_loc_fix_ms` if `t_meas_ms >= last_loc_fix_ms`.
        let forward_delta = t_meas_ms.wrapping_sub(self.last_loc_fix_ms);
        if forward_delta < (u32::MAX / 2) {
            self.last_loc_fix_ms = t_meas_ms;
        }
    }

    /// Controlled human-operator E-STOP reset for the onboard watchdog (M03).
    /// Must ONLY be invoked alongside an authorized `HumanOperator` gateway E-STOP reset.
    pub fn clear_estop(&mut self, now_ms: u32) {
        if self.state == WatchdogState::EStopLocked {
            self.state = WatchdogState::Nominal;
            self.last_heartbeat_ms = now_ms;
            self.last_loc_fix_ms = now_ms;
        }
    }

    /// Effective localization timeout strictly bounded by `NODE_TIMEOUT_HOLD_MS` (`300 ms`).
    #[inline]
    pub fn effective_loc_timeout_ms(&self) -> u32 {
        self.loc_loss_timeout_ms
            .saturating_add(self.uplink_delay_allowance_ms)
            .min(NODE_TIMEOUT_HOLD_MS)
    }

    /// Evaluates onboard watchdog timeout transitions at `now_ms`.
    pub fn evaluate(&mut self, now_ms: u32) -> WatchdogState {
        if self.state == WatchdogState::EStopLocked {
            return WatchdogState::EStopLocked;
        }
        let loc_age = now_ms.wrapping_sub(self.last_loc_fix_ms);
        if loc_age > self.effective_loc_timeout_ms() {
            self.state = WatchdogState::LocalizationLostStop;
            return self.state;
        }
        let hb_age = now_ms.wrapping_sub(self.last_heartbeat_ms);
        if hb_age > self.stop_timeout_ms {
            self.state = WatchdogState::StopOrLand;
        } else if hb_age > self.hold_timeout_ms {
            self.state = WatchdogState::Hold;
        } else {
            self.state = WatchdogState::Nominal;
        }
        self.state
    }

    /// Applies the onboard watchdog safety override to a proposed velocity command.
    pub fn filter_velocity(
        &self,
        kind: NodeMotionKind,
        v_cmd: Vec3,
        v_curr: Vec3,
        a_brake: f32,
        dt_s: f32,
    ) -> Vec3 {
        match self.state {
            WatchdogState::Nominal => v_cmd,
            WatchdogState::Hold => {
                let mut v = brake_towards_zero(v_curr, a_brake, dt_s);
                if kind != NodeMotionKind::Hover3D {
                    v.z = 0.0;
                }
                v
            }
            WatchdogState::StopOrLand | WatchdogState::LocalizationLostStop => match kind {
                NodeMotionKind::Hover3D => {
                    let v_xy =
                        brake_towards_zero(Vec3::new(v_curr.x, v_curr.y, 0.0), a_brake, dt_s);
                    Vec3::new(v_xy.x, v_xy.y, -WATCHDOG_LAND_SPEED_M_S)
                }
                NodeMotionKind::PlanarHolonomic | NodeMotionKind::PlanarDiffDrive => Vec3::ZERO,
            },
            WatchdogState::EStopLocked => Vec3::ZERO,
        }
    }
}

/// Per-node L3 reflex gate enforcing strict severity merging, hard E-STOP, watchdog overrides,
/// geofence containment, 2D-safe `SO-101` cylinder deflection, `StaticObstacleLock` boundaries,
/// unified `v_cap_m_s` clamping, and consistent differential-drive wheel recalculation (B08/B09).
#[derive(Debug, Clone)]
pub struct LocalReflexGate {
    pub geofence: Option<GeofenceBounds>,
    pub so101_adapter: Option<So101ExclusionAdapter>,
}

impl Default for LocalReflexGate {
    fn default() -> Self {
        Self {
            geofence: Some(GeofenceBounds::default()),
            so101_adapter: None,
        }
    }
}

impl LocalReflexGate {
    /// Filters one node's velocity command through deterministic L3 safety reflexes.
    ///
    /// Guarantees:
    /// 1. Strict safety severity precedence:
    ///    `EStop > Isolated > Watchdog(LocalizationLostStop | StopOrLand) > Hold > Active`.
    /// 2. Planar nodes (`PlanarHolonomic`, `PlanarDiffDrive`) ALWAYS output `velocity.z == 0.0`
    ///    and use `signed_distance_and_normal_2d` against `SO-101` (zero `-z` escape).
    /// 3. Active/Hold velocity outputs NEVER exceed `v_cap_m_s`, AND any active corridor 1D-CBF
    ///    longitudinal cap (`cmd.corridor_cbf_cap_m_s` along `cmd.corridor_tangent`) is strictly
    ///    re-enforced AFTER all spatial reflexes (R2-B06: SO-101/obstacle reflexes can never push
    ///    forward past a `cbf_cap == 0.0` leader-stop boundary; unresolvable conflicts halt to `0`).
    /// 4. Decoupled emergency landing envelope for `Hover3D` in `WatchdogState::StopOrLand |
    ///    LocalizationLostStop`: horizontal `v_xy` is monotonically braked via `brake_towards_zero`
    ///    (never accelerated), while vertical `vz` is independently capped to `-WATCHDOG_LAND_SPEED_M_S`
    ///    (`-0.35 m/s`) regardless of horizontal cruise `v_cap_m_s`.
    /// 5. `PlanarDiffDrive` ALWAYS receives final `nh_orca_map` wheel speeds matching the
    ///    final `out.velocity` (and exact zero wheel speeds whenever stopped).
    ///
    /// Returns `(filtered_command, intervened)`.
    #[allow(clippy::too_many_arguments)]
    pub fn apply(
        &self,
        cmd: NodeCommand,
        node_pos: Vec3,
        node_vel: Vec3,
        yaw_rad: f32,
        node_kind: NodeMotionKind,
        node_lifecycle: NodeLifecycleState,
        watchdog: Option<&OnboardWatchdog>,
        gateway_estop: bool,
        obstacle_locks: &[StaticObstacleLock],
        params: &SafetyParams,
        v_cap_m_s: f32,
        diff_drive_params: Option<&DiffDriveParams>,
        dt_s: f32,
    ) -> (NodeCommand, bool) {
        let mut out = cmd;
        let mut intervened = false;
        let is_3d = node_kind == NodeMotionKind::Hover3D;
        let wd_state = watchdog.map(|w| w.state).unwrap_or(WatchdogState::Nominal);
        let effective_v_cap = if v_cap_m_s.is_finite() && v_cap_m_s > 0.0 {
            v_cap_m_s
        } else {
            0.0
        };

        // Severity-ordered safety state merge (B09):
        // Tier 4: E-STOP (gateway OR lifecycle OR onboard watchdog EStopLocked)
        let mut is_watchdog_3d_landing = false;
        let mut so101_outward_if_near: Option<Vec3> = None;
        if gateway_estop
            || node_lifecycle == NodeLifecycleState::EStopped
            || wd_state == WatchdogState::EStopLocked
        {
            out.velocity = Vec3::ZERO;
            out.status = SolverStatus::EStoppedOrIsolated;
            intervened = true;
        // Tier 3: Isolated node (physical chassis frozen)
        } else if node_lifecycle == NodeLifecycleState::Isolated {
            out.velocity = Vec3::ZERO;
            out.status = SolverStatus::EStoppedOrIsolated;
            intervened = true;
        // Tier 2: Watchdog LocalizationLostStop or StopOrLand (STRICTLY overrides Lifecycle::Hold!)
        // Hover3D uses an explicit decoupled emergency landing envelope: horizontal `v_xy` is
        // monotonically braked via `brake_towards_zero`, while vertical `vz` is independently
        // capped to `-WATCHDOG_LAND_SPEED_M_S` (-0.35 m/s) independent of cruise `v_cap_m_s`.
        } else if matches!(
            wd_state,
            WatchdogState::LocalizationLostStop | WatchdogState::StopOrLand
        ) {
            if let Some(wd) = watchdog {
                out.velocity = wd.filter_velocity(
                    node_kind,
                    out.velocity,
                    node_vel,
                    params.a_brake_min_m_s2,
                    dt_s,
                );
            } else {
                out.velocity = Vec3::ZERO;
            }
            if is_3d {
                is_watchdog_3d_landing = true;
                out.velocity.z = out.velocity.z.clamp(-WATCHDOG_LAND_SPEED_M_S, 0.0);
            }
            out.status = SolverStatus::LatencyHold;
            intervened = true;
        // Tier 1: Hold (either Watchdog::Hold or Lifecycle::Hold)
        } else if wd_state == WatchdogState::Hold || node_lifecycle == NodeLifecycleState::Hold {
            out.velocity = brake_towards_zero(node_vel, params.a_brake_min_m_s2, dt_s);
            out.status = SolverStatus::LatencyHold;
            intervened = true;
        // Tier 0: Active & Nominal -> geometric safety boundary reflexes
        } else {
            // 0a. SO-101 cylinder boundary (uses 2D horizontal distance/normal for planar nodes!).
            if let Some(arm) = &self.so101_adapter {
                let ez = arm.to_exclusion_zone(0, 0);
                let (_, raw_n, signed_dist) = if is_3d {
                    ez.shape.signed_distance_and_normal(node_pos)
                } else {
                    ez.shape.signed_distance_and_normal_2d(node_pos)
                };
                let outward_n = if is_3d {
                    raw_n
                } else {
                    Vec3::new(raw_n.x, raw_n.y, 0.0).normalized_or_zero()
                };
                let clearance = signed_dist - params.r_xy_m;
                if clearance < 0.04 && outward_n.norm_sq() > 1e-6 {
                    so101_outward_if_near = Some(outward_n);
                    let vn = out.velocity.dot(outward_n);
                    if vn < 0.0 {
                        out.velocity = out.velocity - outward_n.scale(vn);
                        intervened = true;
                    }
                    if clearance < 0.0 {
                        let escape_v = effective_v_cap.min(0.15);
                        if out.velocity.dot(outward_n) < escape_v {
                            let boost = escape_v - out.velocity.dot(outward_n);
                            out.velocity = out.velocity + outward_n.scale(boost);
                            intervened = true;
                        }
                    }
                }
            }

            // 0b. Persistent StaticObstacleLock boundaries (frozen stalled vehicles):
            // Suppress any inward velocity toward the frozen lock without injecting a blind
            // neighbor-ignoring shove (L1 ORCA jointly resolves lock + neighbor half-planes).
            for lock in obstacle_locks {
                let dz = (node_pos.z - lock.center.z).abs();
                if dz < lock.half_height_z_m {
                    let d_xy = node_pos.xy() - lock.center.xy();
                    let dist = d_xy.norm();
                    let min_r = lock.radius_xy_m + params.r_xy_m;
                    if dist < min_r + 0.03 {
                        let n_xy = if dist > 1e-5 {
                            Vec3::new(d_xy.x / dist, d_xy.y / dist, 0.0)
                        } else {
                            Vec3::new(1.0, 0.0, 0.0)
                        };
                        let vn = out.velocity.dot(n_xy);
                        if vn < 0.0 {
                            out.velocity = out.velocity - n_xy.scale(vn);
                            intervened = true;
                        }
                    }
                }
            }

            // 0c. Hard workspace geofence box containment.
            if let Some(gf) = self.geofence {
                let r = params.r_xy_m;
                if node_pos.x <= gf.min.x + r && out.velocity.x < 0.0 {
                    out.velocity.x = 0.0;
                    intervened = true;
                }
                if node_pos.x >= gf.max.x - r && out.velocity.x > 0.0 {
                    out.velocity.x = 0.0;
                    intervened = true;
                }
                if node_pos.y <= gf.min.y + r && out.velocity.y < 0.0 {
                    out.velocity.y = 0.0;
                    intervened = true;
                }
                if node_pos.y >= gf.max.y - r && out.velocity.y > 0.0 {
                    out.velocity.y = 0.0;
                    intervened = true;
                }
                if is_3d {
                    if node_pos.z <= gf.min.z + 0.02 && out.velocity.z < 0.0 {
                        out.velocity.z = 0.0;
                        intervened = true;
                    }
                    if node_pos.z >= gf.max.z - 0.02 && out.velocity.z > 0.0 {
                        out.velocity.z = 0.0;
                        intervened = true;
                    }
                }
            }
        }

        // Unified post-reflex enforcement (B08 + R2-B06):
        // 1. Planar nodes strictly enforce z = 0.0; non-finite collapses to zero.
        if !out.velocity.is_finite() {
            out.velocity = Vec3::ZERO;
            intervened = true;
        }
        if !is_3d {
            out.velocity.z = 0.0;
        }
        // 2. R2-B06: Re-enforce active corridor 1D-CBF longitudinal speed cap AFTER all spatial
        //    reflexes so SO-101 / obstacle reflexes can NEVER inject forward velocity past `cbf_cap`
        //    (e.g. `cbf_cap == 0.0` behind a stopped leader). If clipping conflicts with the SO-101
        //    inward-exclusion constraint, deterministically fall back to a full halt `Vec3::ZERO`.
        if !is_watchdog_3d_landing {
            if let (Some(cbf_cap_raw), Some(raw_tang)) =
                (cmd.corridor_cbf_cap_m_s, cmd.corridor_tangent)
            {
                let mut tang = raw_tang;
                if !is_3d {
                    tang.z = 0.0;
                }
                let tang_u = tang.normalized_or_zero();
                if tang_u.norm_sq() > 1e-6 {
                    let cbf_cap = if cbf_cap_raw.is_finite() && cbf_cap_raw > 0.0 {
                        cbf_cap_raw
                    } else {
                        0.0
                    };
                    let v_tan = out.velocity.dot(tang_u);
                    if v_tan > cbf_cap + 1e-6 {
                        out.velocity = out.velocity - tang_u.scale(v_tan - cbf_cap);
                        intervened = true;
                        // If clipping made velocity violate an active spatial hard boundary
                        // (SO-101, StaticObstacleLock, or Geofence), deterministically halt to zero.
                        let mut conflict = false;
                        if let Some(arm_n) = so101_outward_if_near {
                            if out.velocity.dot(arm_n) < -1e-6 {
                                conflict = true;
                            }
                        }
                        if !conflict {
                            for lock in obstacle_locks {
                                let dz = (node_pos.z - lock.center.z).abs();
                                if dz < lock.half_height_z_m {
                                    let d_xy = node_pos.xy() - lock.center.xy();
                                    let dist = d_xy.norm();
                                    let min_r = lock.radius_xy_m + params.r_xy_m;
                                    if dist < min_r + 0.03 {
                                        let n_xy = if dist > 1e-5 {
                                            Vec3::new(d_xy.x / dist, d_xy.y / dist, 0.0)
                                        } else {
                                            Vec3::new(1.0, 0.0, 0.0)
                                        };
                                        if out.velocity.dot(n_xy) < -1e-6 {
                                            conflict = true;
                                            break;
                                        }
                                    }
                                }
                            }
                        }
                        if !conflict {
                            if let Some(gf) = self.geofence {
                                let r = params.r_xy_m;
                                if (node_pos.x <= gf.min.x + r && out.velocity.x < -1e-6)
                                    || (node_pos.x >= gf.max.x - r && out.velocity.x > 1e-6)
                                    || (node_pos.y <= gf.min.y + r && out.velocity.y < -1e-6)
                                    || (node_pos.y >= gf.max.y - r && out.velocity.y > 1e-6)
                                    || (is_3d
                                        && ((node_pos.z <= gf.min.z + 0.02
                                            && out.velocity.z < -1e-6)
                                            || (node_pos.z >= gf.max.z - 0.02
                                                && out.velocity.z > 1e-6)))
                                {
                                    conflict = true;
                                }
                            }
                        }
                        if conflict {
                            out.velocity = Vec3::ZERO;
                        }
                    }
                }
            }
        }
        // 3. Enforce speed cap uniformly (for Hover3D watchdog landing, keep horizontal braking
        //    and independent `-WATCHDOG_LAND_SPEED_M_S` descent envelope documented above).
        if !is_watchdog_3d_landing {
            let spd = out.velocity.norm();
            if spd > effective_v_cap + 1e-6 {
                out.velocity = out.velocity.clamp_norm(effective_v_cap);
                intervened = true;
            }
        }
        // 4. Recompute differential-drive wheel speeds unconditionally from FINAL velocity so
        //    `velocity` and `diff_drive.{v_left_m_s, v_right_m_s}` can NEVER disagree!
        if node_kind == NodeMotionKind::PlanarDiffDrive {
            if out.velocity.xy().norm_sq() < 1e-10 {
                out.diff_drive = Some(DiffDriveCommand::default());
            } else if let Some(dd) = diff_drive_params {
                out.diff_drive = Some(nh_orca_map(out.velocity, yaw_rad, dd));
            } else {
                out.diff_drive = Some(nh_orca_map(
                    out.velocity,
                    yaw_rad,
                    &DiffDriveParams::default(),
                ));
            }
        } else if out.velocity.norm_sq() < 1e-10 {
            out.diff_drive = out.diff_drive.map(|_| DiffDriveCommand::default());
        }

        (out, intervened)
    }
}

/// Cumulative counters exposed by [`SwarmSupervisor`] for observability & benchmark assertions.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub struct SupervisorMetrics {
    pub estop_triggers: u64,
    pub hold_timeouts: u64,
    pub isolated_events: u64,
    pub frozen_locks_created: u64,
    pub physical_clearances: u64,
    pub deadman_trips: u64,
    pub rtb_injections: u64,
    pub reflex_interventions: u64,
}

#[derive(Debug, Clone, Copy)]
struct NodeLinkTracker {
    last_rx_ms: u32,
    in_hold_timeout: bool,
    isolated_by_timeout: bool,
}

/// Top-level L3 safety supervisor governing communication timeouts, `StaticObstacleLock` freezing,
/// lock-free gateway E-STOP, `CalibrationRigMode` deadman checks, RTB battery protection,
/// and `SO-101` workspace avoidance.
#[derive(Debug, Clone)]
pub struct SwarmSupervisor {
    run_mode: SwarmRunMode,
    estop: GatewayEstopHandle,
    reflex: LocalReflexGate,
    diff_drive_params: DiffDriveParams,
    trackers: BTreeMap<NodeId, NodeLinkTracker>,
    watchdogs: BTreeMap<NodeId, OnboardWatchdog>,
    rtb_station_pos: Vec3,
    batt_floor_s: u8,
    deadman_held: bool,
    last_deadman_ms: u32,
    last_now_ms: u32,
    uplink_delay_allowance_ms: u32,
    broadcast_seq: u16,
    metrics: SupervisorMetrics,
}

impl SwarmSupervisor {
    pub fn new(run_mode: SwarmRunMode, estop: GatewayEstopHandle) -> Self {
        Self {
            run_mode,
            estop,
            reflex: LocalReflexGate::default(),
            diff_drive_params: DiffDriveParams::default(),
            trackers: BTreeMap::new(),
            watchdogs: BTreeMap::new(),
            rtb_station_pos: Vec3::new(-2.0, -2.0, 0.0),
            batt_floor_s: MIN_BATT_FLOOR_S,
            deadman_held: false,
            last_deadman_ms: 0,
            last_now_ms: 0,
            uplink_delay_allowance_ms: 0,
            broadcast_seq: 0,
            metrics: SupervisorMetrics::default(),
        }
    }

    pub fn estop_handle(&self) -> GatewayEstopHandle {
        self.estop.clone()
    }

    pub fn run_mode(&self) -> SwarmRunMode {
        self.run_mode
    }

    pub fn metrics(&self) -> SupervisorMetrics {
        self.metrics
    }

    pub fn reflex_gate(&self) -> &LocalReflexGate {
        &self.reflex
    }

    pub fn set_geofence(&mut self, geofence: Option<GeofenceBounds>) {
        self.reflex.geofence = geofence;
    }

    pub fn set_diff_drive_params(&mut self, dd: DiffDriveParams) {
        self.diff_drive_params = dd;
    }

    pub fn set_rtb_station_pos(&mut self, pos: Vec3) {
        self.rtb_station_pos = pos;
    }

    pub fn set_batt_floor_s(&mut self, floor_s: u8) {
        self.batt_floor_s = floor_s.max(MIN_BATT_FLOOR_S);
    }

    /// Sets an optional known radio uplink latency allowance for localization timestamp freshness
    /// (hard-capped so `loc_loss_timeout_ms + allowance <= NODE_TIMEOUT_HOLD_MS = 300 ms`).
    pub fn set_uplink_delay_allowance_ms(&mut self, allowance_ms: u32) {
        let capped = allowance_ms.min(NODE_TIMEOUT_HOLD_MS.saturating_sub(NODE_LOC_LOSS_STOP_MS));
        self.uplink_delay_allowance_ms = capped;
        for wd in self.watchdogs.values_mut() {
            wd.uplink_delay_allowance_ms = capped;
        }
    }

    /// Attaches a protected `SO-101` static workspace cylinder (`r=0.42m, z∈[0,0.50m]`)
    /// to both L1 `SwarmScheduler` (via trusted `set_protected_exclusion_zone`) and L3 `LocalReflexGate`.
    /// Hard-refused while gateway E-STOP is latched (B02).
    pub fn attach_so101_adapter(
        &mut self,
        adapter: So101ExclusionAdapter,
        scheduler: &mut SwarmScheduler,
        now_ms: u32,
    ) -> Result<(), HalError> {
        self.last_now_ms = now_ms;
        if self.sync_external_estop(scheduler) {
            return Err(HalError::GatewayEstopLatched {
                reason: self.estop.reason(),
            });
        }
        let zone = adapter.to_exclusion_zone(now_ms, 0);
        scheduler.set_protected_exclusion_zone(zone)?;
        self.reflex.so101_adapter = Some(adapter);
        Ok(())
    }

    /// Registers a node in L3 communication timeout tracking and onboard watchdog state.
    pub fn register_node(&mut self, node_id: NodeId, now_ms: u32) {
        self.last_now_ms = now_ms;
        self.trackers.insert(
            node_id,
            NodeLinkTracker {
                last_rx_ms: now_ms,
                in_hold_timeout: false,
                isolated_by_timeout: false,
            },
        );
        let mut wd = OnboardWatchdog::new(node_id, now_ms);
        wd.uplink_delay_allowance_ms = self.uplink_delay_allowance_ms;
        self.watchdogs.insert(node_id, wd);
    }

    /// Records a human deadman switch keepalive pulse (required for `CalibrationRigMode`).
    pub fn update_deadman(&mut self, held: bool, now_ms: u32) {
        self.last_now_ms = now_ms;
        self.deadman_held = held;
        if held {
            self.last_deadman_ms = now_ms;
        }
    }

    /// Validates embodiment calibration and run-mode gates (including `CalibrationRigMode` deadman).
    /// On deadman timeout, immediately latches the lock-free gateway E-STOP.
    pub fn check_run_mode_gate(
        &mut self,
        caps: &CapabilityEnvelope,
        node_count: usize,
        now_ms: u32,
        scheduler: &mut SwarmScheduler,
    ) -> Result<(), HalError> {
        self.last_now_ms = now_ms;
        let deadman_age = now_ms.wrapping_sub(self.last_deadman_ms);
        match caps.validate_run_mode(self.run_mode, node_count, self.deadman_held, deadman_age) {
            Ok(()) => Ok(()),
            Err(err @ HalError::DeadmanTimeout { .. }) => {
                self.metrics.deadman_trips = self.metrics.deadman_trips.saturating_add(1);
                self.trigger_estop("calibration_rig_deadman_timeout", scheduler);
                Err(err)
            }
            Err(other) => Err(other),
        }
    }

    /// Lock-free gateway E-STOP trigger; propagates immediately into `SwarmScheduler`.
    pub fn trigger_estop(&mut self, reason: &str, scheduler: &mut SwarmScheduler) {
        if !self.estop.is_latched() {
            self.metrics.estop_triggers = self.metrics.estop_triggers.saturating_add(1);
        }
        self.estop.trigger_lockfree(reason);
        scheduler.emergency_stop(reason);
    }

    /// Synchronizes external lock-free E-STOP triggers (e.g. from MCP `stop_all`) into `SwarmScheduler`.
    pub fn sync_external_estop(&mut self, scheduler: &mut SwarmScheduler) -> bool {
        if self.estop.is_latched() {
            if !scheduler.is_estop_latched() {
                self.metrics.estop_triggers = self.metrics.estop_triggers.saturating_add(1);
                let reason = self.estop.reason();
                scheduler.emergency_stop(if reason.is_empty() {
                    "gateway_estop"
                } else {
                    &reason
                });
            }
            return true;
        }
        false
    }

    /// Clears gateway E-STOP latch, scheduler E-STOP, and onboard watchdog `EStopLocked` states
    /// ONLY for an explicit human operator (`AiAgent` is hard-refused, M03).
    pub fn reset_estop(
        &mut self,
        auth: &ResetAuthorization,
        scheduler: &mut SwarmScheduler,
    ) -> Result<(), HalError> {
        self.estop.reset(auth)?;
        scheduler.clear_emergency_stop();
        let now_ms = self.last_now_ms;
        for wd in self.watchdogs.values_mut() {
            wd.clear_estop(now_ms);
        }
        Ok(())
    }

    /// Confirms physical clearance of a frozen `StaticObstacleLock` ONLY for a human/external operator.
    /// Strictly refuses `ResetAuthorization::AiAgent` so AI cannot unlock stalled-vehicle obstacles.
    pub fn confirm_physical_clearance(
        &mut self,
        lock_id: LockId,
        auth: &ResetAuthorization,
        scheduler: &mut SwarmScheduler,
    ) -> Result<Option<StaticObstacleLock>, HalError> {
        match auth {
            ResetAuthorization::AiAgent => Err(HalError::AiCannotClearObstacleLock),
            ResetAuthorization::HumanOperator { confirmation_token } => {
                if confirmation_token.trim().is_empty() {
                    return Err(HalError::InvalidHumanAuthorization {
                        reason: "physical obstacle clearance requires non-empty confirmation_token"
                            .to_owned(),
                    });
                }
                let removed = scheduler.confirm_physical_clearance(lock_id);
                if removed.is_some() {
                    self.metrics.physical_clearances =
                        self.metrics.physical_clearances.saturating_add(1);
                }
                Ok(removed)
            }
        }
    }

    /// Ingests received telemetry packets at `now_ms`:
    /// 1. Refreshes link-rx timestamps & onboard localization fix using **actual `t.t_meas_ms`** (B09);
    /// 2. Feeds `SwarmScheduler::update_telemetry`;
    /// 3. Injects (or re-injects) trusted priority-3 `RtbCharge` via `inject_l3_rtb_ticket`
    ///    whenever `batt_rem_s < batt_floor_s` and no active `RtbCharge` ticket exists (B03);
    /// 4. Evaluates communication timeouts across ALL registered nodes (`>0.3s HOLD` / `>1.0s Isolated`
    ///    freezing persistent `StaticObstacleLock` and closing occupied narrow corridors).
    pub fn ingest_telemetry_and_supervise(
        &mut self,
        telemetry: &[NodeTelemetry],
        now_ms: u32,
        scheduler: &mut SwarmScheduler,
    ) -> Vec<StaticObstacleLock> {
        self.last_now_ms = now_ms;
        self.sync_external_estop(scheduler);

        for t in telemetry {
            let entry = self.trackers.entry(t.node_id).or_insert(NodeLinkTracker {
                last_rx_ms: now_ms,
                in_hold_timeout: false,
                isolated_by_timeout: false,
            });
            entry.last_rx_ms = now_ms;
            entry.in_hold_timeout = false;

            // B09: Use actual sensor measurement timestamp `t.t_meas_ms`, NEVER gateway `now_ms`!
            if let Some(wd) = self.watchdogs.get_mut(&t.node_id) {
                wd.on_localization_fix(t.t_meas_ms);
            }

            scheduler.update_telemetry(*t, now_ms);

            // B03: Mandatory low-battery reserve protection via trusted L3 entry point.
            // Re-injects automatically if battery remains low and no active `RtbCharge` ticket is held.
            if !self.estop.is_latched()
                && t.batt_rem_s > 0
                && t.batt_rem_s < u16::from(self.batt_floor_s)
                && !entry.isolated_by_timeout
            {
                let has_active_rtb = scheduler
                    .points()
                    .active_ticket_for_node(t.node_id, now_ms)
                    .map(|tk| tk.role == TicketRole::RtbCharge)
                    .unwrap_or(false);
                if !has_active_rtb {
                    let res = scheduler.inject_l3_rtb_ticket(
                        t.node_id,
                        TicketTarget::Position(self.rtb_station_pos),
                        now_ms,
                        0,
                    );
                    if res.is_ok() {
                        self.metrics.rtb_injections = self.metrics.rtb_injections.saturating_add(1);
                    }
                }
            }
        }

        // Check communication timeout state machine for every tracked node.
        let mut newly_frozen = Vec::new();
        for (&node_id, tracker) in &mut self.trackers {
            let silent_ms = now_ms.wrapping_sub(tracker.last_rx_ms);
            if silent_ms > NODE_TIMEOUT_ISOLATE_MS {
                if !tracker.isolated_by_timeout {
                    tracker.isolated_by_timeout = true;
                    self.metrics.isolated_events = self.metrics.isolated_events.saturating_add(1);
                    if let Some(lock) = scheduler.isolate_node(node_id, now_ms) {
                        self.metrics.frozen_locks_created =
                            self.metrics.frozen_locks_created.saturating_add(1);
                        newly_frozen.push(lock);
                    }
                }
            } else if silent_ms > NODE_TIMEOUT_HOLD_MS && !tracker.isolated_by_timeout {
                if !tracker.in_hold_timeout {
                    tracker.in_hold_timeout = true;
                    self.metrics.hold_timeouts = self.metrics.hold_timeouts.saturating_add(1);
                }
                if let Some(node) = scheduler
                    .nodes_mut()
                    .iter_mut()
                    .find(|n| n.node_id == node_id)
                {
                    if node.lifecycle == NodeLifecycleState::Active {
                        node.lifecycle = NodeLifecycleState::Hold;
                    }
                }
            }
        }

        newly_frozen
    }

    /// Evaluates onboard watchdogs and passes all L1 commands through [`LocalReflexGate`].
    pub fn filter_commands(
        &mut self,
        raw_cmds: &[NodeCommand],
        scheduler: &SwarmScheduler,
        now_ms: u32,
        dt_s: f32,
    ) -> Vec<NodeCommand> {
        self.last_now_ms = now_ms;
        let estop_now = self.estop.is_latched() || scheduler.is_estop_latched();
        let locks = scheduler.points().obstacle_locks();
        let params = scheduler.params();
        let delta_d = params.delta_d_m();
        let mut filtered = Vec::with_capacity(raw_cmds.len());

        for &cmd in raw_cmds {
            if let Some(wd) = self.watchdogs.get_mut(&cmd.node_id) {
                wd.evaluate(now_ms);
            }
            let node_opt = scheduler.nodes().iter().find(|n| n.node_id == cmd.node_id);
            let (pos, vel, yaw_rad, kind, lifecycle, node_v_cap) = match node_opt {
                Some(n) => {
                    let v_cap = if n.current_corridor.is_some() {
                        v_cap_corridor(delta_d, n.last_tau_fb_s, params)
                    } else {
                        v_cap_head_on(delta_d, n.last_tau_fb_s, params)
                    };
                    (n.pos, n.vel, n.yaw_rad, n.kind, n.lifecycle, v_cap)
                }
                None => (
                    Vec3::ZERO,
                    Vec3::ZERO,
                    0.0,
                    NodeMotionKind::PlanarDiffDrive,
                    NodeLifecycleState::Isolated,
                    0.0,
                ),
            };
            let wd_ref = self.watchdogs.get(&cmd.node_id);
            let (safe_cmd, intervened) = self.reflex.apply(
                cmd,
                pos,
                vel,
                yaw_rad,
                kind,
                lifecycle,
                wd_ref,
                estop_now,
                locks,
                params,
                node_v_cap,
                Some(&self.diff_drive_params),
                dt_s,
            );
            if intervened {
                self.metrics.reflex_interventions =
                    self.metrics.reflex_interventions.saturating_add(1);
            }
            filtered.push(safe_cmd);
        }
        filtered
    }

    /// Builds the 32-byte global downlink broadcast frame for this control tick and updates
    /// onboard watchdogs for all currently connected (non-isolated) nodes.
    pub fn build_broadcast_frame(
        &mut self,
        now_ms: u32,
        scheduler: &SwarmScheduler,
        v_cap_m_s: f32,
        active_layer_mask: u16,
    ) -> DownlinkBroadcastFrame {
        self.last_now_ms = now_ms;
        self.broadcast_seq = self.broadcast_seq.wrapping_add(1);
        let diag = scheduler.diagnostics(now_ms);
        let estop_now = self.estop.is_latched() || diag.estop_latched;

        let mut flags = 0u8;
        if diag.corridors_backpressure > 0 {
            flags |= downlink_sched_flags::CORRIDOR_BACKPRESSURE;
        }
        if diag.frozen_obstacle_locks > 0 {
            flags |= downlink_sched_flags::OBSTACLE_LOCK_ACTIVE;
        }
        if diag.tau_max_s >= 0.080 {
            flags |= downlink_sched_flags::LATENCY_SLOWDOWN_ACTIVE;
        }
        if self.deadman_held {
            flags |= downlink_sched_flags::DEADMAN_HEALTHY;
        }

        let mut token = [0u8; 5];
        if estop_now {
            token.copy_from_slice(b"ESTOP");
        } else {
            token[0..4].copy_from_slice(&now_ms.to_le_bytes());
            token[4] = (diag.active_tickets.min(255)) as u8;
        }

        let frame = DownlinkBroadcastFrame::build(
            if estop_now {
                BroadcastSchedMode::Estop
            } else {
                BroadcastSchedMode::HybridActive
            },
            self.broadcast_seq,
            now_ms,
            None,
            None,
            v_cap_m_s,
            active_layer_mask,
            estop_now,
            token,
            self.batt_floor_s,
            flags,
        );

        // Deliver heartbeat only to nodes whose radio link is not timed out!
        for (&nid, wd) in &mut self.watchdogs {
            let link_alive = self
                .trackers
                .get(&nid)
                .map(|tr| {
                    !tr.isolated_by_timeout
                        && now_ms.wrapping_sub(tr.last_rx_ms) <= NODE_TIMEOUT_HOLD_MS
                })
                .unwrap_or(false);
            if link_alive {
                wd.on_valid_broadcast(now_ms, &frame);
            }
        }

        frame
    }

    /// Reads the onboard watchdog state for a specific node.
    pub fn watchdog_state(&self, node_id: NodeId) -> Option<WatchdogState> {
        self.watchdogs.get(&node_id).map(|w| w.state)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rwc_swarm_core::{
        AvoidanceConfig, CorridorDirection, CorridorKind, CorridorSpec, SwapConfig,
    };

    fn make_sched() -> SwarmScheduler {
        SwarmScheduler::new(
            SafetyParams::default(),
            AvoidanceConfig::default(),
            SwapConfig::default(),
        )
    }

    fn moving_diff_cmd(node_id: NodeId, v: Vec3) -> NodeCommand {
        NodeCommand {
            node_id,
            velocity: v,
            diff_drive: Some(DiffDriveCommand {
                v_lin_m_s: 0.30,
                omega_rad_s: 0.0,
                v_left_m_s: 0.30,
                v_right_m_s: 0.30,
            }),
            status: SolverStatus::Feasible,
            active_constraints: 0,
            min_ttc_s: f32::INFINITY,
            chiral_applied: false,
            corridor_cbf_cap_m_s: None,
            corridor_tangent: None,
        }
    }

    #[test]
    fn lockfree_estop_latch_cannot_be_reset_by_ai_only_by_human() {
        let mut sched = make_sched();
        sched.register_node(1, NodeMotionKind::PlanarDiffDrive, Vec3::ZERO);

        let estop = GatewayEstopHandle::new();
        let mut sup = SwarmSupervisor::new(SwarmRunMode::SimOnly, estop.clone());
        sup.register_node(1, 0);

        estop.trigger_lockfree("operator_panic_button");
        assert!(estop.is_latched());
        assert!(sup.sync_external_estop(&mut sched));
        assert!(sched.is_estop_latched());

        // Deliver E-STOP broadcast so onboard watchdog also locks
        let _ = sup.build_broadcast_frame(20, &sched, 0.0, 1);
        assert_eq!(sup.watchdog_state(1), Some(WatchdogState::EStopLocked));

        // AI reset attempt MUST fail
        assert_eq!(
            sup.reset_estop(&ResetAuthorization::AiAgent, &mut sched),
            Err(HalError::AiCannotResetEstop)
        );
        assert!(estop.is_latched());
        assert_eq!(sup.watchdog_state(1), Some(WatchdogState::EStopLocked));

        // Empty human token MUST fail
        assert!(matches!(
            sup.reset_estop(
                &ResetAuthorization::HumanOperator {
                    confirmation_token: "   ".to_owned(),
                },
                &mut sched
            ),
            Err(HalError::InvalidHumanAuthorization { .. })
        ));

        // Valid human token clears gateway, scheduler, AND onboard watchdog EStopLocked (M03)
        assert!(sup
            .reset_estop(
                &ResetAuthorization::HumanOperator {
                    confirmation_token: "human-reset-01".to_owned(),
                },
                &mut sched
            )
            .is_ok());
        assert!(!estop.is_latched());
        assert!(!sched.is_estop_latched());
        assert_eq!(sup.watchdog_state(1), Some(WatchdogState::Nominal));
    }

    #[test]
    fn node_timeout_hold_300ms_and_isolate_1000ms_freezes_obstacle_lock_and_closes_corridor() {
        let mut sched = make_sched();
        sched.register_node(1, NodeMotionKind::PlanarDiffDrive, Vec3::new(0.5, 0.0, 0.0));
        sched
            .define_corridor(CorridorSpec {
                corridor_id: 10,
                kind: CorridorKind::NarrowGate,
                waypoints: vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(2.0, 0.0, 0.0)],
                width_m: 0.20,
                direction: CorridorDirection::AlternatingOneWay,
                max_speed_m_s: 0.4,
                handoff_station_id: None,
                alternating_batch_limit: 4,
            })
            .unwrap();
        sched.lines_mut().corridor_mut(10).unwrap().enqueue(1, true);
        let _ = sched.step(0, 0.02);
        assert_eq!(sched.nodes()[0].current_corridor, Some(10));

        let mut sup = SwarmSupervisor::new(SwarmRunMode::SimOnly, GatewayEstopHandle::new());
        sup.register_node(1, 0);

        // At 350 ms without telemetry -> HOLD (not yet Isolated)
        let frozen_350 = sup.ingest_telemetry_and_supervise(&[], 350, &mut sched);
        assert!(frozen_350.is_empty());
        assert_eq!(sched.nodes()[0].lifecycle, NodeLifecycleState::Hold);
        assert_eq!(sup.metrics().hold_timeouts, 1);

        // At 1050 ms without telemetry -> Isolated + StaticObstacleLock + narrow gate closed!
        let frozen_1050 = sup.ingest_telemetry_and_supervise(&[], 1050, &mut sched);
        assert_eq!(frozen_1050.len(), 1);
        let lock_id = frozen_1050[0].lock_id;
        assert_eq!(frozen_1050[0].blocks_corridor_id, Some(10));
        assert_eq!(sched.nodes()[0].lifecycle, NodeLifecycleState::Isolated);
        assert!(sched.corridor(10).unwrap().closed_by_obstacle);

        // AI cannot clear physical StaticObstacleLock!
        assert_eq!(
            sup.confirm_physical_clearance(lock_id, &ResetAuthorization::AiAgent, &mut sched),
            Err(HalError::AiCannotClearObstacleLock)
        );
        assert!(sched.corridor(10).unwrap().closed_by_obstacle);

        // Explicit human physical clearance reopens corridor!
        let cleared = sup
            .confirm_physical_clearance(
                lock_id,
                &ResetAuthorization::HumanOperator {
                    confirmation_token: "deck-cleared".to_owned(),
                },
                &mut sched,
            )
            .unwrap();
        assert!(cleared.is_some());
        assert!(!sched.corridor(10).unwrap().closed_by_obstacle);
    }

    #[test]
    fn onboard_watchdog_transitions_independently_and_rejects_stale_t_meas_spoofing() {
        let mut wd = OnboardWatchdog::new(7, 100);
        assert_eq!(wd.evaluate(350), WatchdogState::LocalizationLostStop);

        let mut wd2 = OnboardWatchdog::new(8, 100);
        wd2.on_localization_fix(450);
        assert_eq!(wd2.evaluate(450), WatchdogState::Hold);
        wd2.on_localization_fix(1150);
        assert_eq!(wd2.evaluate(1150), WatchdogState::StopOrLand);

        let v_land = wd2.filter_velocity(
            NodeMotionKind::Hover3D,
            Vec3::new(0.5, 0.5, 0.2),
            Vec3::new(0.2, 0.0, 0.0),
            1.5,
            0.02,
        );
        assert!((v_land.z + WATCHDOG_LAND_SPEED_M_S).abs() < 1e-5);

        // B09 regression: receiving a packet at now_ms=400 whose t_meas_ms=100 (300ms stale)
        // MUST NOT fool localization freshness -> must trip LocalizationLostStop!
        let mut sched = make_sched();
        sched.register_node(9, NodeMotionKind::Hover3D, Vec3::new(0.0, 0.0, 1.0));
        let mut sup = SwarmSupervisor::new(SwarmRunMode::SimOnly, GatewayEstopHandle::new());
        sup.register_node(9, 100);
        let stale_telem = NodeTelemetry {
            node_id: 9,
            t_meas_ms: 100, // stale by 300 ms at now_ms = 400!
            pos: Vec3::new(0.0, 0.0, 1.0),
            vel: Vec3::ZERO,
            yaw_rad: 0.0,
            batt_mv: 4000,
            batt_rem_s: 200,
        };
        let _ = sup.ingest_telemetry_and_supervise(&[stale_telem], 400, &mut sched);
        let cmds = sup.filter_commands(
            &[moving_diff_cmd(9, Vec3::new(0.3, 0.0, 0.0))],
            &sched,
            400,
            0.02,
        );
        assert_eq!(
            sup.watchdog_state(9),
            Some(WatchdogState::LocalizationLostStop)
        );
        // Even though scheduler also marked Lifecycle::Hold (>300ms), LocalizationLostStop MUST win
        // and command controlled 3D descent (-0.35 m/s), NOT Hold (vz = 0)!
        assert!((cmds[0].velocity.z + WATCHDOG_LAND_SPEED_M_S).abs() < 1e-5);
    }

    #[test]
    fn b08_local_reflex_gate_wheel_speeds_z_zero_and_v_cap_invariant_across_all_branches() {
        let params = SafetyParams::default();
        let dd = DiffDriveParams::default();
        let arm = So101ExclusionAdapter::new("so101-main", 0.0, 0.0);
        let gate = LocalReflexGate {
            geofence: Some(GeofenceBounds {
                min: Vec3::new(-1.0, -1.0, 0.0),
                max: Vec3::new(1.0, 1.0, 2.0),
            }),
            so101_adapter: Some(arm),
        };
        let v_cap = 0.25_f32;

        // 1. Lifecycle::Hold with zero current vel -> wheel speeds MUST be 0.0 (not stale 0.30!)
        let (out_hold, _) = gate.apply(
            moving_diff_cmd(1, Vec3::new(0.30, 0.0, 0.0)),
            Vec3::new(0.6, 0.0, 0.0),
            Vec3::ZERO,
            0.0,
            NodeMotionKind::PlanarDiffDrive,
            NodeLifecycleState::Hold,
            None,
            false,
            &[],
            &params,
            v_cap,
            Some(&dd),
            0.02,
        );
        assert_eq!(out_hold.velocity, Vec3::ZERO);
        let dd_hold = out_hold.diff_drive.unwrap();
        assert_eq!(dd_hold.v_left_m_s, 0.0);
        assert_eq!(dd_hold.v_right_m_s, 0.0);

        // 2. Watchdog::LocalizationLostStop -> velocity=0 AND wheel speeds=0!
        let mut wd_loc = OnboardWatchdog::new(1, 0);
        wd_loc.state = WatchdogState::LocalizationLostStop;
        let (out_loc, _) = gate.apply(
            moving_diff_cmd(1, Vec3::new(0.30, 0.0, 0.0)),
            Vec3::new(0.6, 0.0, 0.0),
            Vec3::new(0.30, 0.0, 0.0),
            0.0,
            NodeMotionKind::PlanarDiffDrive,
            NodeLifecycleState::Active,
            Some(&wd_loc),
            false,
            &[],
            &params,
            v_cap,
            Some(&dd),
            0.02,
        );
        assert_eq!(out_loc.velocity, Vec3::ZERO);
        let dd_loc = out_loc.diff_drive.unwrap();
        assert_eq!(dd_loc.v_left_m_s, 0.0);
        assert_eq!(dd_loc.v_right_m_s, 0.0);

        // 3. Watchdog::EStopLocked -> velocity=0 AND wheel speeds=0!
        let mut wd_estop = OnboardWatchdog::new(1, 0);
        wd_estop.state = WatchdogState::EStopLocked;
        let (out_es, _) = gate.apply(
            moving_diff_cmd(1, Vec3::new(0.30, 0.0, 0.0)),
            Vec3::new(0.6, 0.0, 0.0),
            Vec3::new(0.30, 0.0, 0.0),
            0.0,
            NodeMotionKind::PlanarDiffDrive,
            NodeLifecycleState::Active,
            Some(&wd_estop),
            false,
            &[],
            &params,
            v_cap,
            Some(&dd),
            0.02,
        );
        assert_eq!(out_es.velocity, Vec3::ZERO);
        assert_eq!(out_es.diff_drive.unwrap().v_left_m_s, 0.0);
        assert_eq!(out_es.diff_drive.unwrap().v_right_m_s, 0.0);

        // 4. SO-101 cylinder at z = z_min = 0.0 inside cylinder -> planar z MUST remain 0.0,
        //    norm <= v_cap, AND diff_drive matches final velocity!
        let (out_arm, intervened_arm) = gate.apply(
            moving_diff_cmd(1, Vec3::new(-0.30, 0.0, 0.0)),
            Vec3::new(0.20, 0.0, 0.0), // inside r=0.42 at z=z_min=0.0!
            Vec3::new(-0.10, 0.0, 0.0),
            0.0,
            NodeMotionKind::PlanarDiffDrive,
            NodeLifecycleState::Active,
            None,
            false,
            &[],
            &params,
            v_cap,
            Some(&dd),
            0.02,
        );
        assert!(intervened_arm);
        assert_eq!(
            out_arm.velocity.z, 0.0,
            "planar node must NEVER escape in -z"
        );
        assert!(out_arm.velocity.x > 0.0, "must push radially outward (+x)");
        assert!(out_arm.velocity.norm() <= v_cap + 1e-5);
        let expected_dd = nh_orca_map(out_arm.velocity, 0.0, &dd);
        assert_eq!(out_arm.diff_drive.unwrap(), expected_dd);

        // 5. StaticObstacleLock penetration + outward velocity already at v_cap -> MUST NOT exceed v_cap!
        let lock = StaticObstacleLock {
            lock_id: 1,
            source_node_id: Some(9),
            center: Vec3::new(0.0, 0.8, 0.0),
            radius_xy_m: 0.20,
            half_height_z_m: 0.35,
            blocks_corridor_id: None,
            frozen_at_ms: 0,
            reason: "stalled".to_owned(),
        };
        let (out_lock, _) = gate.apply(
            moving_diff_cmd(1, Vec3::new(0.25, 0.0, 0.0)),
            Vec3::new(0.15, 0.8, 0.0),
            Vec3::new(0.25, 0.0, 0.0),
            0.0,
            NodeMotionKind::PlanarDiffDrive,
            NodeLifecycleState::Active,
            None,
            false,
            &[lock],
            &params,
            v_cap,
            Some(&dd),
            0.02,
        );
        assert!(out_lock.velocity.norm() <= v_cap + 1e-5);
        assert_eq!(
            out_lock.diff_drive.unwrap(),
            nh_orca_map(out_lock.velocity, 0.0, &dd)
        );

        // 6. Geofence boundary stop -> velocity.x = 0 AND wheel speeds = 0!
        let (out_gf, intervened_gf) = gate.apply(
            moving_diff_cmd(1, Vec3::new(0.25, 0.0, 0.0)),
            Vec3::new(0.98, 0.0, 0.0), // at +X geofence wall
            Vec3::new(0.20, 0.0, 0.0),
            0.0,
            NodeMotionKind::PlanarDiffDrive,
            NodeLifecycleState::Active,
            None,
            false,
            &[],
            &params,
            v_cap,
            Some(&dd),
            0.02,
        );
        assert!(intervened_gf);
        assert_eq!(out_gf.velocity, Vec3::ZERO);
        assert_eq!(out_gf.diff_drive.unwrap().v_left_m_s, 0.0);
        assert_eq!(out_gf.diff_drive.unwrap().v_right_m_s, 0.0);
    }

    #[test]
    fn b03_l3_rtb_injection_reinjects_when_low_battery_ticket_missing() {
        let mut sched = make_sched();
        sched.register_node(1, NodeMotionKind::PlanarDiffDrive, Vec3::ZERO);
        let mut sup = SwarmSupervisor::new(SwarmRunMode::SimOnly, GatewayEstopHandle::new());
        sup.register_node(1, 0);

        let low_batt = NodeTelemetry {
            node_id: 1,
            t_meas_ms: 100,
            pos: Vec3::ZERO,
            vel: Vec3::ZERO,
            yaw_rad: 0.0,
            batt_mv: 3450,
            batt_rem_s: 10, // < 15s floor
        };
        let _ = sup.ingest_telemetry_and_supervise(&[low_batt], 100, &mut sched);
        assert_eq!(sup.metrics().rtb_injections, 1);
        let tk1 = sched.points().active_ticket_for_node(1, 100).unwrap();
        assert_eq!(tk1.role, TicketRole::RtbCharge);

        // Simulate ticket completing while battery is STILL low -> supervisor MUST re-inject!
        assert!(sched.complete_ticket(tk1.ticket_id));
        let low_batt_2 = NodeTelemetry {
            t_meas_ms: 120,
            ..low_batt
        };
        let _ = sup.ingest_telemetry_and_supervise(&[low_batt_2], 120, &mut sched);
        assert_eq!(sup.metrics().rtb_injections, 2);
        let tk2 = sched.points().active_ticket_for_node(1, 120).unwrap();
        assert_eq!(tk2.role, TicketRole::RtbCharge);
    }

    #[test]
    fn r2_b06_corridor_cbf_cap_overrides_so101_forward_shove_and_syncs_wheels() {
        let params = SafetyParams::default();
        let dd = DiffDriveParams::default();
        let arm = So101ExclusionAdapter::new("so101-main", 0.0, 0.0);
        let gate = LocalReflexGate {
            geofence: Some(GeofenceBounds {
                min: Vec3::new(-2.0, -2.0, 0.0),
                max: Vec3::new(2.0, 2.0, 2.0),
            }),
            so101_adapter: Some(arm),
        };

        // Corridor tangent is +x with leader-stop 1D-CBF cap = 0.0 m/s, while the node sits
        // inside the +x edge of the SO-101 cylinder where SO-101 reflex attempts to inject +0.15 m/s!
        let mut cmd = moving_diff_cmd(1, Vec3::ZERO);
        cmd.corridor_cbf_cap_m_s = Some(0.0);
        cmd.corridor_tangent = Some(Vec3::new(1.0, 0.0, 0.0));

        let (out, intervened) = gate.apply(
            cmd,
            Vec3::new(0.40, 0.0, 0.0), // inside r=0.42+0.06, outward normal = (+1, 0, 0)
            Vec3::ZERO,
            0.0,
            NodeMotionKind::PlanarDiffDrive,
            NodeLifecycleState::Active,
            None,
            false,
            &[],
            &params,
            0.30,
            Some(&dd),
            0.02,
        );
        assert!(intervened);
        assert!(
            out.velocity.x <= 1e-6,
            "corridor CBF cap=0.0 must never be exceeded by SO-101 forward shove, got vx={}",
            out.velocity.x
        );
        assert_eq!(out.velocity.z, 0.0);
        let wheels = out.diff_drive.unwrap();
        assert_eq!(wheels, nh_orca_map(out.velocity, 0.0, &dd));
        assert_eq!(wheels.v_left_m_s, 0.0);
        assert_eq!(wheels.v_right_m_s, 0.0);
    }

    #[test]
    fn r2_b06_hover3d_watchdog_landing_decouples_horizontal_braking_from_vertical_descent() {
        let params = SafetyParams::default();
        let gate = LocalReflexGate::default();
        let mut wd = OnboardWatchdog::new(1, 0);
        wd.state = WatchdogState::StopOrLand;

        // Even when horizontal cruise v_cap == 0.0 (stale link), 3D watchdog landing brakes
        // horizontal speed monotonically while holding independent -0.35 m/s descent rate.
        let (out, intervened) = gate.apply(
            moving_diff_cmd(1, Vec3::new(0.40, 0.0, 0.20)),
            Vec3::new(0.0, 0.0, 1.20),
            Vec3::new(0.20, 0.0, 0.0),
            0.0,
            NodeMotionKind::Hover3D,
            NodeLifecycleState::Hold,
            Some(&wd),
            false,
            &[],
            &params,
            0.0,
            None,
            0.02,
        );
        assert!(intervened);
        assert!(out.velocity.x < 0.20 && out.velocity.x >= 0.0);
        assert!((out.velocity.z + WATCHDOG_LAND_SPEED_M_S).abs() < 1e-6);
    }

    #[test]
    fn r3_b05_raw_cbf_cap_from_corridor_blocks_so101_shove_end_to_end() {
        use rwc_swarm_core::{
            ActiveFlowDir, CorridorDirection, CorridorKind, CorridorOccupant, CorridorRuntime,
            CorridorSpec,
        };

        let params = SafetyParams::default();
        let dd = DiffDriveParams::default();
        let mut cor = CorridorRuntime::from_spec(
            CorridorSpec {
                corridor_id: 77,
                kind: CorridorKind::NarrowGate,
                waypoints: vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(2.0, 0.0, 0.0)],
                width_m: 0.20,
                direction: CorridorDirection::Forward,
                max_speed_m_s: 0.50,
                handoff_station_id: None,
                alternating_batch_limit: 1,
            },
            &params,
        )
        .unwrap();
        cor.active_dir = ActiveFlowDir::Forward;
        let follow_pos = Vec3::new(0.40, 0.0, 0.0);
        let lead_pos = Vec3::new(0.40 + params.d_phys_m + 0.02, 0.0, 0.0); // exact gap = 0.02 m
        cor.occupants.push(CorridorOccupant {
            node_id: 2,
            s_m: lead_pos.x,
            speed_m_s: 0.0,
            tau_fb_s: 0.030,
        });
        cor.occupants.push(CorridorOccupant {
            node_id: 1,
            s_m: follow_pos.x,
            speed_m_s: 0.20,
            tau_fb_s: 0.030,
        });

        let positions = [
            (2, lead_pos, Vec3::ZERO, 0.030_f32),
            (1, follow_pos, Vec3::new(0.20, 0.0, 0.0), 0.030_f32),
        ];
        let cmds = cor.step_following_cbf(&positions, 0.02, &params);
        let follow_cbf = cmds.iter().find(|c| c.node_id == 1).unwrap();
        assert_eq!(
            follow_cbf.raw_cbf_cap_m_s, 0.0,
            "gap=0.02m at v=0.20m/s, tau=30ms must produce raw_cbf_cap_m_s == 0.0"
        );
        assert!(
            follow_cbf.safe_speed_m_s > 0.10,
            "decel-slope-relaxed safe_speed_m_s stays >0.10 m/s, demonstrating why raw_cbf_cap_m_s is required"
        );

        let arm = So101ExclusionAdapter::new("so101-main", 0.0, 0.0);
        let gate = LocalReflexGate {
            geofence: Some(GeofenceBounds {
                min: Vec3::new(-2.0, -2.0, 0.0),
                max: Vec3::new(2.0, 2.0, 2.0),
            }),
            so101_adapter: Some(arm),
        };
        let mut cmd = moving_diff_cmd(1, follow_cbf.velocity_cmd);
        cmd.corridor_cbf_cap_m_s = Some(follow_cbf.raw_cbf_cap_m_s);
        cmd.corridor_tangent = Some(cor.active_tangent(follow_pos.x));

        let (out, intervened) = gate.apply(
            cmd,
            follow_pos, // inside SO-101 r=0.42+0.06 -> outward normal (+1, 0, 0)
            Vec3::new(0.20, 0.0, 0.0),
            0.0,
            NodeMotionKind::PlanarDiffDrive,
            NodeLifecycleState::Active,
            None,
            false,
            &[],
            &params,
            0.30,
            Some(&dd),
            0.02,
        );
        assert!(intervened);
        assert!(
            out.velocity.x <= 1e-6,
            "raw_cbf_cap_m_s=0.0 must clamp +x SO-101 shove and slope-relaxed vx, got {}",
            out.velocity.x
        );
        assert_eq!(out.velocity.z, 0.0);
        let wheels = out.diff_drive.unwrap();
        assert_eq!(wheels, nh_orca_map(out.velocity, 0.0, &dd));
        assert_eq!(wheels.v_left_m_s, 0.0);
        assert_eq!(wheels.v_right_m_s, 0.0);
    }

    #[test]
    fn calibration_rig_deadman_timeout_latches_estop() {
        let mut sched = make_sched();
        sched.register_node(1, NodeMotionKind::Hover3D, Vec3::new(0.0, 0.0, 0.5));
        sched.register_node(2, NodeMotionKind::Hover3D, Vec3::new(0.0, 0.0, 1.0));
        let cf = CapabilityEnvelope::crazyflie_3d_uncalibrated();
        let mode = SwarmRunMode::CalibrationRigMode {
            max_nodes: 2,
            deadman_timeout_ms: 200,
        };
        let mut sup = SwarmSupervisor::new(mode, GatewayEstopHandle::new());
        sup.update_deadman(true, 100);
        assert!(sup.check_run_mode_gate(&cf, 2, 250, &mut sched).is_ok());

        let err = sup.check_run_mode_gate(&cf, 2, 350, &mut sched);
        assert!(matches!(err, Err(HalError::DeadmanTimeout { .. })));
        assert!(sup.estop_handle().is_latched());
        assert!(sched.is_estop_latched());
        assert_eq!(sup.metrics().deadman_trips, 1);
    }
}
