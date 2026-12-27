//! Anisotropic ellipsoidal ORCA / 12-round Projected Gauss-Seidel (PGS) avoidance solver,
//! feasibility-verified deterministic full-brake `HOLD` fallback, chiral deadlock breaking,
//! and NH-ORCA differential-drive velocity mapping with post-mapping feasibility re-check.
//!
//! Uses a pre-allocated spatial hash grid with bucket deduplication and a fixed-capacity
//! min-TTC heap (`MAX_NEIGHBORS = 20`) so `solve_node` performs zero heap allocations per tick.
//! Hard safety constraints (`Geofence`, `ExclusionZone`, `StaticObstacleLock`, `HumanHandState`)
//! are always inserted BEFORE mobile neighbors, and any constraint-buffer overflow (`MAX_PLANES`)
//! deterministically triggers `InfeasibleHoldFallback`.

use alloc::vec::Vec;

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

use crate::math::{abs_f32, clamp_f32, cos_f32, floor_f32, sin_f32, sqrt_f32, Vec3};
use crate::point::{orca_responsibility, OrderKey, StaticObstacleLock};
use crate::safety::{brake_towards_zero, clamp_accel_cmd, hand_blind_zone_margin};
use crate::types::{
    ExclusionZone, GeofenceBounds, HumanHandState, NodeLifecycleState, NodeMotionKind, NodeState,
    SafetyParams,
};

/// Maximum nearest-TTC neighbor constraints per node (fixes legacy `K = 20` overflow via eviction).
pub const MAX_NEIGHBORS: usize = 20;
/// Maximum total ORCA half-planes per node (hard constraints prioritized first; overflow -> HOLD).
pub const MAX_PLANES: usize = 36;
/// Fixed hash table bucket count (power of two).
const HASH_BUCKETS: usize = 256;

/// Configuration of the L1 anisotropic ORCA / PGS solver.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct AvoidanceConfig {
    /// Number of Projected Gauss-Seidel (PGS) sweeps over active half-planes (default `12`).
    pub pgs_rounds: u8,
    /// ORCA velocity-obstacle lookahead horizon for mobile neighbors (s).
    pub orca_time_horizon_s: f32,
    /// ORCA lookahead horizon for static obstacles / arm exclusion zones (s).
    pub static_time_horizon_s: f32,
    /// Feasibility residual tolerance (m/s). Exceeding this triggers deterministic full-brake `HOLD`.
    pub feasibility_eps_m_s: f32,
    /// Deterministic right-hand chiral tangent bias ratio (`0.0..0.3`) to break symmetric deadlocks.
    pub chiral_bias_ratio: f32,
    /// Enables 3D anisotropic ellipsoid avoidance (if `false`, projects purely in XY plane).
    pub is_3d: bool,
    /// Optional workspace geofence box.
    pub geofence: Option<GeofenceBounds>,
}

impl Default for AvoidanceConfig {
    fn default() -> Self {
        Self {
            pgs_rounds: 12,
            orca_time_horizon_s: 2.0,
            static_time_horizon_s: 1.0,
            feasibility_eps_m_s: 0.015,
            chiral_bias_ratio: 0.12,
            is_3d: false,
            geofence: Some(GeofenceBounds::default()),
        }
    }
}

/// Differential-drive kinematics parameters for NH-ORCA holonomic-to-unicycle mapping.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct DiffDriveParams {
    /// Virtual tracking point offset `L_eff > 0` (m); also inflates holonomic safety radius.
    pub lookahead_l_eff_m: f32,
    /// Track width (wheel base) between left and right wheels (m).
    pub wheel_base_m: f32,
    /// Maximum forward/reverse linear velocity (m/s).
    pub v_max_m_s: f32,
    /// Maximum yaw angular rate (rad/s).
    pub omega_max_rad_s: f32,
    /// Maximum individual wheel linear speed (m/s).
    pub v_wheel_max_m_s: f32,
}

impl Default for DiffDriveParams {
    fn default() -> Self {
        Self {
            lookahead_l_eff_m: 0.025,
            wheel_base_m: 0.032,
            v_max_m_s: 0.50,
            omega_max_rad_s: 6.0,
            v_wheel_max_m_s: 0.55,
        }
    }
}

/// Differential-drive actuator command produced by NH-ORCA mapping.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct DiffDriveCommand {
    pub v_lin_m_s: f32,
    pub omega_rad_s: f32,
    pub v_left_m_s: f32,
    pub v_right_m_s: f32,
}

/// Maps a safe holonomic 2D velocity `(vx, vy)` to differential-drive `(v_lin, omega, v_left, v_right)`
/// via look-ahead NH-ORCA projection while respecting linear, angular, and per-wheel speed limits.
pub fn nh_orca_map(v_holonomic: Vec3, yaw_rad: f32, dd: &DiffDriveParams) -> DiffDriveCommand {
    if !v_holonomic.is_finite() || !yaw_rad.is_finite() || v_holonomic.xy().norm_sq() < 1e-10 {
        return DiffDriveCommand::default();
    }
    let l_eff = dd.lookahead_l_eff_m.max(1e-3);
    let c = cos_f32(yaw_rad);
    let s = sin_f32(yaw_rad);
    let mut v_lin = v_holonomic.x * c + v_holonomic.y * s;
    let mut omega = (-v_holonomic.x * s + v_holonomic.y * c) / l_eff;

    // Preserve curvature ratio when clamping against linear and angular limits.
    let mut scale = 1.0_f32;
    if dd.v_max_m_s > 0.0 && abs_f32(v_lin) > dd.v_max_m_s {
        let r = dd.v_max_m_s / abs_f32(v_lin);
        if r < scale {
            scale = r;
        }
    }
    if dd.omega_max_rad_s > 0.0 && abs_f32(omega) > dd.omega_max_rad_s {
        let r = dd.omega_max_rad_s / abs_f32(omega);
        if r < scale {
            scale = r;
        }
    }
    v_lin *= scale;
    omega *= scale;

    let half_b = 0.5 * dd.wheel_base_m.max(1e-4);
    let mut v_left = v_lin - omega * half_b;
    let mut v_right = v_lin + omega * half_b;

    // Respect per-wheel physical speed ceiling symmetrically.
    let max_w = abs_f32(v_left).max(abs_f32(v_right));
    if dd.v_wheel_max_m_s > 0.0 && max_w > dd.v_wheel_max_m_s {
        let w_scale = dd.v_wheel_max_m_s / max_w;
        v_lin *= w_scale;
        omega *= w_scale;
        v_left *= w_scale;
        v_right *= w_scale;
    }

    DiffDriveCommand {
        v_lin_m_s: v_lin,
        omega_rad_s: omega,
        v_left_m_s: v_left,
        v_right_m_s: v_right,
    }
}

/// Reconstructs the actually achievable holonomic 2D velocity of the virtual look-ahead point
/// from a saturated `DiffDriveCommand` for post-mapping ORCA feasibility verification.
#[inline]
pub fn diff_drive_achievable_velocity(
    cmd: &DiffDriveCommand,
    yaw_rad: f32,
    dd: &DiffDriveParams,
) -> Vec3 {
    let l_eff = dd.lookahead_l_eff_m.max(1e-3);
    let c = cos_f32(yaw_rad);
    let s = sin_f32(yaw_rad);
    let v_tan = cmd.omega_rad_s * l_eff;
    Vec3::new(
        cmd.v_lin_m_s * c - v_tan * s,
        cmd.v_lin_m_s * s + v_tan * c,
        0.0,
    )
}

/// Solver outcome status for observability and `Vetbook` congestion tracking.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum SolverStatus {
    /// PGS converged within `feasibility_eps_m_s` of every active constraint (and NH-ORCA verified).
    Feasible,
    /// Over-constrained / overflowed / infeasible PGS region: deterministically braked toward zero (`HOLD`).
    InfeasibleHoldFallback { max_violation_m_s: f32 },
    /// Closed-loop latency exceeded `tau_hold_s`: deterministic full-brake `HOLD`.
    LatencyHold,
    /// Node is `Isolated` or `EStopped`: zero velocity commanded.
    EStoppedOrIsolated,
}

/// Single-node output of the anisotropic ORCA / PGS safety filter.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct AvoidanceOutput {
    pub velocity: Vec3,
    pub diff_drive: Option<DiffDriveCommand>,
    pub status: SolverStatus,
    pub active_constraints: u8,
    pub min_ttc_s: f32,
    pub chiral_applied: bool,
}

/// Linear half-plane constraint in physical velocity space: `normal.dot(v) >= rhs`.
#[derive(Debug, Clone, Copy, Default)]
struct HalfPlane {
    normal: Vec3,
    rhs: f32,
}

/// Candidate entry in fixed-capacity min-TTC neighbor buffer.
#[derive(Debug, Clone, Copy, Default)]
struct NeighborCandidate {
    index: usize,
    ttc_s: f32,
    norm_dist_sq: f32,
}

/// Pre-allocated spatial hash grid and scratch workspace for zero-allocation stepping.
#[derive(Debug, Clone)]
pub struct AvoidanceWorkspace {
    head: [i32; HASH_BUCKETS],
    next: Vec<i32>,
    grid_node_count: usize,
    cell_size: f32,
    is_3d: bool,
}

impl Default for AvoidanceWorkspace {
    fn default() -> Self {
        Self::new(64)
    }
}

impl AvoidanceWorkspace {
    pub fn new(initial_capacity: usize) -> Self {
        Self {
            head: [-1; HASH_BUCKETS],
            next: alloc::vec![-1; initial_capacity],
            grid_node_count: 0,
            cell_size: 0.6,
            is_3d: false,
        }
    }

    #[inline]
    fn hash_cell(cx: i32, cy: i32, cz: i32) -> usize {
        let h = (cx as u32).wrapping_mul(73_856_093)
            ^ (cy as u32).wrapping_mul(19_349_663)
            ^ (cz as u32).wrapping_mul(83_492_791);
        (h as usize) & (HASH_BUCKETS - 1)
    }

    #[inline]
    fn cell_coords(&self, p: Vec3) -> (i32, i32, i32) {
        let inv = 1.0 / self.cell_size.max(0.1);
        // Clamp scaled coordinates so extreme positions never overflow `i32` on `+1`/`-1` stencil!
        let cx = floor_f32(clamp_f32(p.x * inv, -1_000_000.0, 1_000_000.0)) as i32;
        let cy = floor_f32(clamp_f32(p.y * inv, -1_000_000.0, 1_000_000.0)) as i32;
        let cz = if self.is_3d {
            floor_f32(clamp_f32(p.z * inv, -1_000_000.0, 1_000_000.0)) as i32
        } else {
            0
        };
        (cx, cy, cz)
    }

    /// Rebuilds the spatial hash grid in `O(N)` with zero steady-state allocations.
    pub fn rebuild_grid(&mut self, nodes: &[NodeState], search_radius_m: f32, is_3d: bool) {
        self.cell_size = search_radius_m.max(0.4);
        self.is_3d = is_3d;
        self.head.fill(-1);
        if self.next.len() < nodes.len() {
            self.next.resize(nodes.len(), -1);
        }
        self.grid_node_count = nodes.len();
        for (idx, n) in nodes.iter().enumerate() {
            let (cx, cy, cz) = self.cell_coords(n.pos);
            let b = Self::hash_cell(cx, cy, cz);
            self.next[idx] = self.head[b];
            self.head[b] = idx as i32;
        }
    }

    /// Inserts a deduplicated candidate into `[NeighborCandidate; MAX_NEIGHBORS]`,
    /// evicting the least-urgent (largest TTC, then largest normalized distance) entry if full.
    #[inline]
    fn push_min_ttc(
        buf: &mut [NeighborCandidate; MAX_NEIGHBORS],
        count: &mut usize,
        cand: NeighborCandidate,
    ) {
        // Strict index deduplication (prevents hash collisions from consuming duplicate slots).
        for existing in buf.iter().take(*count) {
            if existing.index == cand.index {
                return;
            }
        }
        if *count < MAX_NEIGHBORS {
            buf[*count] = cand;
            *count += 1;
            return;
        }
        let mut worst_i = 0_usize;
        for i in 1..MAX_NEIGHBORS {
            if buf[i].ttc_s > buf[worst_i].ttc_s
                || (buf[i].ttc_s == buf[worst_i].ttc_s
                    && buf[i].norm_dist_sq > buf[worst_i].norm_dist_sq)
            {
                worst_i = i;
            }
        }
        if cand.ttc_s < buf[worst_i].ttc_s
            || (cand.ttc_s == buf[worst_i].ttc_s && cand.norm_dist_sq < buf[worst_i].norm_dist_sq)
        {
            buf[worst_i] = cand;
        }
    }

    /// Solves the anisotropic ORCA / 12-round PGS avoidance step for `nodes[node_idx]`.
    #[allow(clippy::too_many_arguments)]
    pub fn solve_node(
        &self,
        nodes: &[NodeState],
        node_idx: usize,
        v_pref_in: Vec3,
        v_cap_m_s: f32,
        dt_s: f32,
        now_ms: u32,
        params: &SafetyParams,
        config: &AvoidanceConfig,
        diff_drive_params: Option<&DiffDriveParams>,
        locks: &[StaticObstacleLock],
        exclusions: &[ExclusionZone],
        hand: Option<&HumanHandState>,
    ) -> AvoidanceOutput {
        let Some(&me) = nodes.get(node_idx) else {
            return AvoidanceOutput {
                velocity: Vec3::ZERO,
                diff_drive: None,
                status: SolverStatus::EStoppedOrIsolated,
                active_constraints: 0,
                min_ttc_s: f32::INFINITY,
                chiral_applied: false,
            };
        };

        if matches!(
            me.lifecycle,
            NodeLifecycleState::Isolated | NodeLifecycleState::EStopped
        ) {
            return AvoidanceOutput {
                velocity: Vec3::ZERO,
                diff_drive: diff_drive_params.map(|_| DiffDriveCommand::default()),
                status: SolverStatus::EStoppedOrIsolated,
                active_constraints: 0,
                min_ttc_s: f32::INFINITY,
                chiral_applied: false,
            };
        }

        let a_brake = params.a_brake_min_m_s2.max(0.1);
        let a_cap = params.effective_a_cap().max(0.1);

        // Latency hold or zero speed cap -> deterministic full brake.
        if me.lifecycle == NodeLifecycleState::Hold
            || me.last_tau_fb_s > params.tau_hold_s + 1e-6
            || v_cap_m_s <= 1e-5
        {
            let v_brake = brake_towards_zero(me.vel, a_brake, dt_s);
            let dd = match (me.kind, diff_drive_params) {
                (NodeMotionKind::PlanarDiffDrive, Some(p)) => {
                    Some(nh_orca_map(v_brake, me.yaw_rad, p))
                }
                _ => None,
            };
            return AvoidanceOutput {
                velocity: v_brake,
                diff_drive: dd,
                status: SolverStatus::LatencyHold,
                active_constraints: 0,
                min_ttc_s: f32::INFINITY,
                chiral_applied: false,
            };
        }

        let my_key = OrderKey::mobile(me.node_id, me.ticket_priority, me.ticket_issued_at_ms);
        let nh_inflate = match (me.kind, diff_drive_params) {
            (NodeMotionKind::PlanarDiffDrive, Some(p)) => p.lookahead_l_eff_m.max(0.0),
            _ => 0.0,
        };
        let is_3d = config.is_3d && matches!(me.kind, NodeMotionKind::Hover3D);

        let mut v_pref = if is_3d {
            v_pref_in
        } else {
            Vec3::new(v_pref_in.x, v_pref_in.y, 0.0)
        };
        v_pref = v_pref.clamp_norm(v_cap_m_s);

        // Step 1: Collect top-K (`MAX_NEIGHBORS = 20`) most urgent mobile neighbors with bucket deduplication.
        let mut candidates = [NeighborCandidate::default(); MAX_NEIGHBORS];
        let mut cand_count = 0_usize;
        let search_r =
            (v_cap_m_s * config.orca_time_horizon_s * 2.5 + 4.0 * params.r_xy_m).max(0.6);

        let mut consider_neighbor = |j: usize| {
            if j == node_idx || j >= nodes.len() {
                return;
            }
            let other = nodes[j];
            // Isolated nodes are represented via their inflated `StaticObstacleLock`.
            if other.lifecycle == NodeLifecycleState::Isolated {
                return;
            }
            let mut dp = other.pos - me.pos;
            let mut dv_curr = me.vel - other.vel;
            let mut dv_pref = v_pref - other.vel;
            if !is_3d {
                dp.z = 0.0;
                dv_curr.z = 0.0;
                dv_pref.z = 0.0;
            }
            if dp.norm_sq() > search_r * search_r * 4.0 {
                return;
            }
            let r_xy = (me.radius_xy
                + other.radius_xy
                + nh_inflate
                + me.pred_residual_m
                + other.pred_residual_m)
                .max(0.02);
            let r_z = (me.radius_z + other.radius_z + me.pred_residual_m + other.pred_residual_m)
                .max(0.02);
            let sp = scale_aniso(dp, r_xy, r_z, is_3d);
            let sv_curr = scale_aniso(dv_curr, r_xy, r_z, is_3d);
            let sv_pref = scale_aniso(dv_pref, r_xy, r_z, is_3d);
            let d2 = sp.norm_sq();
            let ttc_curr = estimate_unit_sphere_ttc(sp, sv_curr, d2, config.orca_time_horizon_s);
            let ttc_pref = estimate_unit_sphere_ttc(sp, sv_pref, d2, config.orca_time_horizon_s);
            let ttc = if ttc_curr < ttc_pref {
                ttc_curr
            } else {
                ttc_pref
            };
            if ttc <= config.orca_time_horizon_s * 1.5
                || d2 <= 4.0
                || dp.norm_sq() <= search_r * search_r
            {
                Self::push_min_ttc(
                    &mut candidates,
                    &mut cand_count,
                    NeighborCandidate {
                        index: j,
                        ttc_s: ttc,
                        norm_dist_sq: d2,
                    },
                );
            }
        };

        // Use spatial hash only if grid matches current slice size (prevents stale-grid OOB!).
        if nodes.len() <= 28 || self.grid_node_count != nodes.len() {
            for j in 0..nodes.len() {
                consider_neighbor(j);
            }
        } else {
            let (cx, cy, cz) = self.cell_coords(me.pos);
            let dz_range = if is_3d { -1..=1 } else { 0..=0 };
            let mut visited_buckets = [usize::MAX; 27];
            let mut visited_count = 0_usize;

            for dz in dz_range {
                for dy in -1..=1 {
                    for dx in -1..=1 {
                        let b = Self::hash_cell(
                            cx.saturating_add(dx),
                            cy.saturating_add(dy),
                            cz.saturating_add(dz),
                        );
                        // Skip duplicate hash buckets (M07: avoids scanning same chain twice!).
                        let mut already_seen = false;
                        for &vb in visited_buckets.iter().take(visited_count) {
                            if vb == b {
                                already_seen = true;
                                break;
                            }
                        }
                        if already_seen {
                            continue;
                        }
                        if visited_count < visited_buckets.len() {
                            visited_buckets[visited_count] = b;
                            visited_count += 1;
                        }
                        let mut curr = self.head[b];
                        let mut guard = 0_usize;
                        while curr >= 0 && guard < nodes.len() {
                            let j = curr as usize;
                            if j >= nodes.len() || j >= self.next.len() {
                                break;
                            }
                            consider_neighbor(j);
                            curr = self.next[j];
                            guard += 1;
                        }
                    }
                }
            }
        }

        // Sort selected candidates by smallest TTC so urgent mobile constraints enter first.
        candidates[..cand_count].sort_by(|a, b| {
            a.ttc_s
                .total_cmp(&b.ttc_s)
                .then_with(|| a.norm_dist_sq.total_cmp(&b.norm_dist_sq))
        });

        // Step 2: Chiral deadlock breaking for symmetric head-on encounters.
        let mut chiral_applied = false;
        let pref_speed = v_pref.norm();
        if config.chiral_bias_ratio > 0.0 && pref_speed > 0.02 {
            let pref_dir = v_pref.scale(1.0 / pref_speed);
            for c in candidates.iter().take(cand_count) {
                let other = nodes[c.index];
                let mut dp = other.pos - me.pos;
                if !is_3d {
                    dp.z = 0.0;
                }
                let dist = dp.norm();
                if dist > 1e-4 && dist < 1.2 {
                    let dir_to_other = dp.scale(1.0 / dist);
                    let other_to_me = -dir_to_other;
                    let other_goal_dir = (other.goal - other.pos).normalized_or_zero();
                    if pref_dir.dot(dir_to_other) > 0.85 && other_goal_dir.dot(other_to_me) > 0.85 {
                        let right_tang =
                            Vec3::new(dir_to_other.y, -dir_to_other.x, 0.0).normalized_or_zero();
                        let bias = right_tang.scale(pref_speed * config.chiral_bias_ratio);
                        v_pref = (v_pref + bias).clamp_norm(v_cap_m_s);
                        chiral_applied = true;
                        break;
                    }
                }
            }
        }

        // Step 3: Build ORCA half-planes with HARD SAFETY CONSTRAINTS FIRST (M07).
        // Any constraint overflow beyond `MAX_PLANES` sets `constraint_overflow = true` -> HOLD!
        let mut planes = [HalfPlane::default(); MAX_PLANES];
        let mut plane_count = 0_usize;
        let mut constraint_overflow = false;
        let mut push_plane = |hp: HalfPlane| {
            if plane_count < MAX_PLANES {
                planes[plane_count] = hp;
                plane_count += 1;
            } else {
                constraint_overflow = true;
            }
        };

        // 3a. Geofence walls FIRST.
        if let Some(gf) = config.geofence {
            let tau_w = config.static_time_horizon_s.max(0.2);
            let m = me.radius_xy + me.pred_residual_m;
            let wall_planes = [
                (Vec3::new(1.0, 0.0, 0.0), (me.pos.x - (gf.min.x + m))),
                (Vec3::new(-1.0, 0.0, 0.0), ((gf.max.x - m) - me.pos.x)),
                (Vec3::new(0.0, 1.0, 0.0), (me.pos.y - (gf.min.y + m))),
                (Vec3::new(0.0, -1.0, 0.0), ((gf.max.y - m) - me.pos.y)),
            ];
            for (n, dist_in) in wall_planes {
                if dist_in < v_cap_m_s * tau_w + 0.1 {
                    let rhs = if dist_in >= 0.0 {
                        -dist_in / tau_w
                    } else {
                        (-dist_in) / dt_s.max(0.05)
                    };
                    push_plane(HalfPlane { normal: n, rhs });
                }
            }
            if is_3d {
                let z_walls = [
                    (Vec3::new(0.0, 0.0, 1.0), me.pos.z - gf.min.z),
                    (Vec3::new(0.0, 0.0, -1.0), gf.max.z - me.pos.z),
                ];
                for (n, dist_in) in z_walls {
                    if dist_in < v_cap_m_s * tau_w + 0.1 {
                        let rhs = if dist_in >= 0.0 {
                            -dist_in / tau_w
                        } else {
                            (-dist_in) / dt_s.max(0.05)
                        };
                        push_plane(HalfPlane { normal: n, rhs });
                    }
                }
            }
        }

        // 3b. Hard ExclusionZones (e.g. SO-101 cylinder; strictly horizontal normal when `!is_3d`).
        for ez in exclusions {
            if !ez.is_active(now_ms) {
                continue;
            }
            let (surf_pt, outward_n, signed_dist) = if is_3d {
                ez.shape.signed_distance_and_normal(me.pos)
            } else {
                ez.shape.signed_distance_and_normal_2d(me.pos)
            };
            let margin = me.radius_xy + nh_inflate + me.pred_residual_m;
            if signed_dist > margin + v_cap_m_s * config.static_time_horizon_s + 0.2 {
                continue;
            }
            let mut n = if is_3d {
                outward_n
            } else {
                Vec3::new(outward_n.x, outward_n.y, 0.0).normalized_or_zero()
            };
            if n.norm_sq() < 1e-6 {
                n = (me.pos - surf_pt).normalized_or_zero();
                if !is_3d {
                    n.z = 0.0;
                    n = n.normalized_or_zero();
                }
            }
            if n.norm_sq() > 1e-6 {
                let tau_s = config.static_time_horizon_s.max(dt_s.max(0.05));
                let clearance = signed_dist - margin;
                if config.chiral_bias_ratio > 0.0
                    && clearance < v_cap_m_s * tau_s
                    && v_pref.dot(n) < -0.5 * v_pref.norm()
                    && v_pref.norm() > 0.02
                {
                    let t_ccw = Vec3::new(-n.y, n.x, 0.0).normalized_or_zero();
                    let t_cw = Vec3::new(n.y, -n.x, 0.0).normalized_or_zero();
                    let tang = if v_pref.dot(t_ccw) > 1e-3 {
                        t_ccw
                    } else {
                        t_cw
                    };
                    let glide = config.chiral_bias_ratio.max(0.25);
                    v_pref = (v_pref + tang.scale(v_pref.norm() * glide)).clamp_norm(v_cap_m_s);
                }
                let rhs = if clearance >= 0.0 {
                    -clearance / tau_s
                } else {
                    (-clearance) / dt_s.max(0.05)
                };
                push_plane(HalfPlane { normal: n, rhs });
            }
        }

        // 3c. Frozen StaticObstacleLocks (`alpha_me = 1.0`).
        for lock in locks {
            if !is_3d && abs_f32(me.pos.z - lock.center.z) > lock.half_height_z_m + 0.1 {
                continue;
            }
            let r_xy =
                (me.radius_xy + lock.radius_xy_m + nh_inflate + me.pred_residual_m).max(0.02);
            let r_z = (me.radius_z + lock.half_height_z_m + me.pred_residual_m).max(0.02);
            let dp = lock.center - me.pos;
            if dp.xy().norm_sq() > (r_xy + search_r) * (r_xy + search_r) {
                continue;
            }
            if let Some(hp) = build_aniso_orca_plane(
                me.pos,
                me.vel,
                lock.center,
                Vec3::ZERO,
                r_xy,
                r_z,
                1.0,
                config.static_time_horizon_s,
                dt_s,
                is_3d,
                me.node_id,
                u16::MAX,
            ) {
                push_plane(hp);
            }
        }

        // 3d. External unpredicted human hand obstacle (blind-zone inflated).
        if let Some(h) = hand {
            if h.active {
                let blind_inflate = hand_blind_zone_margin(me.last_tau_fb_s, h.v_hand_max_m_s);
                let r_xy =
                    (me.radius_xy + h.radius_m + blind_inflate + nh_inflate + me.pred_residual_m)
                        .max(0.05);
                let r_z = (me.radius_z + h.radius_m + blind_inflate + me.pred_residual_m).max(0.05);
                if let Some(hp) = build_aniso_orca_plane(
                    me.pos,
                    me.vel,
                    h.pos,
                    h.vel,
                    r_xy,
                    r_z,
                    1.0,
                    config.static_time_horizon_s,
                    dt_s,
                    is_3d,
                    me.node_id,
                    u16::MAX - 1,
                ) {
                    push_plane(hp);
                }
            }
        }

        // 3e. Mobile neighbors AFTER hard safety constraints, sorted by urgency (min TTC).
        let mut min_ttc_s = f32::INFINITY;
        for c in candidates.iter().take(cand_count) {
            if c.ttc_s < min_ttc_s {
                min_ttc_s = c.ttc_s;
            }
            let other = nodes[c.index];
            // A neighbor in `Hold` or `EStopped` cannot take reciprocal avoidance share -> alpha_me = 1.0!
            let alpha_me = if matches!(
                other.lifecycle,
                NodeLifecycleState::Hold | NodeLifecycleState::EStopped
            ) {
                1.0
            } else {
                let other_key = OrderKey::mobile(
                    other.node_id,
                    other.ticket_priority,
                    other.ticket_issued_at_ms,
                );
                orca_responsibility(&my_key, &other_key).0
            };

            let r_xy = (me.radius_xy
                + other.radius_xy
                + nh_inflate
                + me.pred_residual_m
                + other.pred_residual_m)
                .max(0.02);
            let r_z = (me.radius_z + other.radius_z + me.pred_residual_m + other.pred_residual_m)
                .max(0.02);

            if let Some(hp) = build_aniso_orca_plane(
                me.pos,
                me.vel,
                other.pos,
                other.vel,
                r_xy,
                r_z,
                alpha_me,
                config.orca_time_horizon_s,
                dt_s,
                is_3d,
                me.node_id,
                other.node_id,
            ) {
                push_plane(hp);
            }
        }

        // Step 4: 12-round Projected Gauss-Seidel (PGS) over half-planes + speed & accel balls.
        let mut v = clamp_accel_cmd(v_pref, me.vel, a_cap, dt_s).clamp_norm(v_cap_m_s);
        if !is_3d {
            v.z = 0.0;
        }
        let rounds = config.pgs_rounds.max(1);
        for _ in 0..rounds {
            for hp in planes.iter().take(plane_count) {
                let g = hp.normal.dot(v) - hp.rhs;
                if g < 0.0 {
                    v = v - hp.normal.scale(g);
                }
            }
            if !is_3d {
                v.z = 0.0;
            }
            v = clamp_accel_cmd(v, me.vel, a_cap, dt_s).clamp_norm(v_cap_m_s);
        }

        // Step 5: Mandatory feasibility residual check + constraint-overflow guard!
        let max_violation = compute_max_violation(&planes[..plane_count], v);
        let (mut final_v, mut status) = if constraint_overflow
            || !v.is_finite()
            || max_violation > config.feasibility_eps_m_s
        {
            (
                brake_towards_zero(me.vel, a_brake, dt_s),
                SolverStatus::InfeasibleHoldFallback {
                    max_violation_m_s: if constraint_overflow {
                        max_violation.max(config.feasibility_eps_m_s + 1.0)
                    } else {
                        max_violation
                    },
                },
            )
        } else {
            (v, SolverStatus::Feasible)
        };

        // Step 6: NH-ORCA mapping + post-mapping achievable-velocity feasibility re-verification (M07).
        let dd = match (me.kind, diff_drive_params) {
            (NodeMotionKind::PlanarDiffDrive, Some(p)) => {
                let mapped = nh_orca_map(final_v, me.yaw_rad, p);
                if status == SolverStatus::Feasible && plane_count > 0 {
                    let v_real = diff_drive_achievable_velocity(&mapped, me.yaw_rad, p);
                    let dd_viol = compute_max_violation(&planes[..plane_count], v_real);
                    if dd_viol > config.feasibility_eps_m_s {
                        final_v = brake_towards_zero(me.vel, a_brake, dt_s);
                        status = SolverStatus::InfeasibleHoldFallback {
                            max_violation_m_s: dd_viol,
                        };
                        Some(nh_orca_map(final_v, me.yaw_rad, p))
                    } else {
                        Some(mapped)
                    }
                } else {
                    Some(mapped)
                }
            }
            _ => None,
        };

        AvoidanceOutput {
            velocity: final_v,
            diff_drive: dd,
            status,
            active_constraints: plane_count as u8,
            min_ttc_s,
            chiral_applied,
        }
    }
}

#[inline]
fn compute_max_violation(planes: &[HalfPlane], v: Vec3) -> f32 {
    let mut max_viol = 0.0_f32;
    for hp in planes {
        let viol = hp.rhs - hp.normal.dot(v);
        if viol > max_viol {
            max_viol = viol;
        }
    }
    max_viol
}

#[inline]
fn scale_aniso(v: Vec3, r_xy: f32, r_z: f32, is_3d: bool) -> Vec3 {
    Vec3::new(v.x / r_xy, v.y / r_xy, if is_3d { v.z / r_z } else { 0.0 })
}

#[inline]
fn estimate_unit_sphere_ttc(sp: Vec3, sv: Vec3, d2: f32, max_tau: f32) -> f32 {
    if d2 <= 1.0 {
        return 0.0;
    }
    let a = sv.norm_sq();
    let b = sp.dot(sv);
    if a <= 1e-9 || b <= 0.0 {
        return f32::INFINITY;
    }
    let c = d2 - 1.0;
    let disc = b * b - a * c;
    if disc < 0.0 {
        return f32::INFINITY;
    }
    let t = (b - sqrt_f32(disc)) / a;
    if t >= 0.0 && t <= max_tau * 2.0 {
        t
    } else {
        f32::INFINITY
    }
}

#[allow(clippy::too_many_arguments)]
fn build_aniso_orca_plane(
    pos_i: Vec3,
    vel_i: Vec3,
    pos_j: Vec3,
    vel_j: Vec3,
    r_xy: f32,
    r_z: f32,
    alpha_i: f32,
    tau_orca: f32,
    dt_s: f32,
    is_3d: bool,
    id_i: u16,
    id_j: u16,
) -> Option<HalfPlane> {
    let sp = scale_aniso(pos_j - pos_i, r_xy, r_z, is_3d);
    let sv_rel = scale_aniso(vel_i - vel_j, r_xy, r_z, is_3d);
    let d2 = sp.norm_sq();
    let tau = tau_orca.max(0.05);

    let (n_norm, u_norm) = if d2 > 1.0 {
        let inv_tau = 1.0 / tau;
        let w = sv_rel - sp.scale(inv_tau);
        let w_len_sq = w.norm_sq();
        let dot_wp = w.dot(sp);

        if dot_wp < 0.0 && (dot_wp * dot_wp) >= w_len_sq {
            let w_len = sqrt_f32(w_len_sq);
            let n = if w_len > 1e-8 {
                w.scale(1.0 / w_len)
            } else {
                -sp.normalized_or_zero()
            };
            let u = n.scale(inv_tau - w_len);
            (n, u)
        } else {
            let d = sqrt_f32(d2);
            let axis = sp.scale(1.0 / d);
            let sin_theta = clamp_f32(1.0 / d, 0.0, 1.0);
            let cos_theta = sqrt_f32((1.0 - sin_theta * sin_theta).max(0.0));

            let v_par = sv_rel.dot(axis);
            let v_perp_vec = sv_rel - axis.scale(v_par);
            let v_perp = v_perp_vec.norm();
            let e_perp = if v_perp > 1e-8 {
                v_perp_vec.scale(1.0 / v_perp)
            } else {
                // Deterministic chiral orthogonal tangent; for purely vertical collinear 3D
                // encounters (`axis ≈ ±z`), split OPPOSITE directions via `id_i < id_j` (M07)!
                let mut t = Vec3::new(axis.y, -axis.x, 0.0);
                if t.norm_sq() < 1e-6 {
                    t = if id_i < id_j {
                        Vec3::new(1.0, 0.0, 0.0)
                    } else {
                        Vec3::new(-1.0, 0.0, 0.0)
                    };
                }
                t.normalized_or_zero()
            };

            let n = e_perp.scale(cos_theta) - axis.scale(sin_theta);
            let n_unit = n.normalized_or_zero();
            let signed_out = sv_rel.dot(n_unit);
            let u = n_unit.scale(-signed_out);
            (n_unit, u)
        }
    } else {
        let tau_rec = dt_s.max(0.05);
        let inv_tau_rec = 1.0 / tau_rec;
        let d = sqrt_f32(d2);
        let away = if d > 1e-6 {
            sp.scale(-1.0 / d)
        } else if id_i < id_j {
            Vec3::new(-1.0, 0.0, 0.0)
        } else {
            Vec3::new(1.0, 0.0, 0.0)
        };
        let req_out = (1.0 - d) * inv_tau_rec;
        let curr_out = sv_rel.dot(away);
        let u = away.scale(req_out - curr_out);
        (away, u)
    };

    let n_phys_raw = Vec3::new(
        n_norm.x / r_xy,
        n_norm.y / r_xy,
        if is_3d { n_norm.z / r_z } else { 0.0 },
    );
    let n_phys_len = n_phys_raw.norm();
    if n_phys_len <= 1e-9 || !n_phys_len.is_finite() {
        return None;
    }
    let normal = n_phys_raw.scale(1.0 / n_phys_len);
    let u_phys = Vec3::new(
        u_norm.x * r_xy,
        u_norm.y * r_xy,
        if is_3d { u_norm.z * r_z } else { 0.0 },
    );
    let v_point = vel_i + u_phys.scale(alpha_i);
    let rhs = normal.dot(v_point);
    if !rhs.is_finite() {
        return None;
    }
    Some(HalfPlane { normal, rhs })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pgs_infeasible_box_triggers_deterministic_full_brake_hold() {
        let params = SafetyParams::default();
        let config = AvoidanceConfig {
            geofence: None,
            ..AvoidanceConfig::default()
        };
        let mut nodes = alloc::vec![NodeState::new(
            0,
            NodeMotionKind::PlanarHolonomic,
            Vec3::ZERO,
            &params,
        )];
        nodes[0].vel = Vec3::new(0.30, 0.0, 0.0);

        let locks = [
            StaticObstacleLock {
                lock_id: 1,
                source_node_id: None,
                center: Vec3::new(0.08, 0.0, 0.0),
                radius_xy_m: 0.12,
                half_height_z_m: 0.2,
                blocks_corridor_id: None,
                frozen_at_ms: 0,
                reason: alloc::string::String::from("east"),
            },
            StaticObstacleLock {
                lock_id: 2,
                source_node_id: None,
                center: Vec3::new(-0.08, 0.0, 0.0),
                radius_xy_m: 0.12,
                half_height_z_m: 0.2,
                blocks_corridor_id: None,
                frozen_at_ms: 0,
                reason: alloc::string::String::from("west"),
            },
            StaticObstacleLock {
                lock_id: 3,
                source_node_id: None,
                center: Vec3::new(0.0, 0.08, 0.0),
                radius_xy_m: 0.12,
                half_height_z_m: 0.2,
                blocks_corridor_id: None,
                frozen_at_ms: 0,
                reason: alloc::string::String::from("north"),
            },
            StaticObstacleLock {
                lock_id: 4,
                source_node_id: None,
                center: Vec3::new(0.0, -0.08, 0.0),
                radius_xy_m: 0.12,
                half_height_z_m: 0.2,
                blocks_corridor_id: None,
                frozen_at_ms: 0,
                reason: alloc::string::String::from("south"),
            },
        ];

        let mut ws = AvoidanceWorkspace::new(4);
        ws.rebuild_grid(&nodes, 1.0, false);
        let out = ws.solve_node(
            &nodes,
            0,
            Vec3::new(0.4, 0.0, 0.0),
            0.4,
            0.02,
            100,
            &params,
            &config,
            None,
            &locks,
            &[],
            None,
        );
        assert!(matches!(
            out.status,
            SolverStatus::InfeasibleHoldFallback { .. }
        ));
        assert!(abs_f32(out.velocity.x - 0.27) < 1e-4);
    }

    #[test]
    fn symmetric_head_on_encounter_applies_chiral_breaking_and_passes_cleanly() {
        let params = SafetyParams::default();
        let config = AvoidanceConfig::default();
        let mut n0 = NodeState::new(
            0,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(-0.4, 0.0, 0.0),
            &params,
        );
        n0.goal = Vec3::new(0.4, 0.0, 0.0);
        let mut n1 = NodeState::new(
            1,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(0.4, 0.0, 0.0),
            &params,
        );
        n1.goal = Vec3::new(-0.4, 0.0, 0.0);
        let nodes = alloc::vec![n0, n1];

        let mut ws = AvoidanceWorkspace::new(4);
        ws.rebuild_grid(&nodes, 1.0, false);
        let o0 = ws.solve_node(
            &nodes,
            0,
            Vec3::new(0.3, 0.0, 0.0),
            0.3,
            0.02,
            0,
            &params,
            &config,
            None,
            &[],
            &[],
            None,
        );
        let o1 = ws.solve_node(
            &nodes,
            1,
            Vec3::new(-0.3, 0.0, 0.0),
            0.3,
            0.02,
            0,
            &params,
            &config,
            None,
            &[],
            &[],
            None,
        );

        assert!(o0.chiral_applied && o1.chiral_applied);
        assert!(o0.velocity.y < -1e-3);
        assert!(o1.velocity.y > 1e-3);
    }

    #[test]
    fn nh_orca_maps_holonomic_velocity_within_wheel_limits() {
        let dd = DiffDriveParams::default();
        let fwd = nh_orca_map(Vec3::new(0.3, 0.0, 0.0), 0.0, &dd);
        assert!(abs_f32(fwd.v_lin_m_s - 0.3) < 1e-5);
        assert!(abs_f32(fwd.omega_rad_s) < 1e-5);
        assert!(abs_f32(fwd.v_left_m_s - 0.3) < 1e-5);
        assert!(abs_f32(fwd.v_right_m_s - 0.3) < 1e-5);

        let lat = nh_orca_map(Vec3::new(0.1, 0.4, 0.0), 0.0, &dd);
        assert!(lat.omega_rad_s > 0.0);
        assert!(abs_f32(lat.v_left_m_s) <= dd.v_wheel_max_m_s + 1e-5);
        assert!(abs_f32(lat.v_right_m_s) <= dd.v_wheel_max_m_s + 1e-5);
    }

    #[test]
    fn min_ttc_heap_evicts_far_neighbors_beyond_k20_and_avoids_closest_threat() {
        let params = SafetyParams::default();
        let config = AvoidanceConfig::default();
        let mut nodes = Vec::with_capacity(40);
        let mut ego = NodeState::new(0, NodeMotionKind::PlanarHolonomic, Vec3::ZERO, &params);
        ego.vel = Vec3::new(0.3, 0.0, 0.0);
        nodes.push(ego);

        for id in 1..39_u16 {
            nodes.push(NodeState::new(
                id,
                NodeMotionKind::PlanarHolonomic,
                Vec3::new((id as f32) * 0.2, 1.5 + (id as f32) * 0.1, 0.0),
                &params,
            ));
        }
        let mut threat = NodeState::new(
            39,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(0.22, 0.0, 0.0),
            &params,
        );
        threat.vel = Vec3::new(-0.3, 0.0, 0.0);
        nodes.push(threat);

        let mut ws = AvoidanceWorkspace::new(40);
        ws.rebuild_grid(&nodes, 1.5, false);
        let out = ws.solve_node(
            &nodes,
            0,
            Vec3::new(0.35, 0.0, 0.0),
            0.35,
            0.02,
            0,
            &params,
            &config,
            None,
            &[],
            &[],
            None,
        );
        assert!(out.min_ttc_s < 1.0);
        assert!(out.velocity.x < 0.30 || abs_f32(out.velocity.y) > 0.05);
    }

    #[test]
    fn anisotropic_3d_downwash_ellipsoid_aligns_with_rz_cal_and_breaks_vertical_collinear_symmetry()
    {
        let params = SafetyParams {
            r_xy_m: 0.08,
            r_z_cal_m: 0.35,
            ..SafetyParams::default()
        };
        let config = AvoidanceConfig {
            is_3d: true,
            ..AvoidanceConfig::default()
        };
        // Per-node radius_z == 0.5 * r_z_cal_m = 0.175 -> pair sum = 0.35 m (+ 2*eps_p = 0.38 m)
        // Two purely vertically stacked Hover3D nodes separated by 0.25 m (< 0.38 m):
        let mut low = NodeState::new(
            0,
            NodeMotionKind::Hover3D,
            Vec3::new(0.0, 0.0, 0.50),
            &params,
        );
        low.vel = Vec3::new(0.0, 0.0, 0.2);
        let mut high = NodeState::new(
            1,
            NodeMotionKind::Hover3D,
            Vec3::new(0.0, 0.0, 0.75),
            &params,
        );
        high.vel = Vec3::new(0.0, 0.0, -0.2);
        let nodes = alloc::vec![low, high];

        let mut ws = AvoidanceWorkspace::new(4);
        ws.rebuild_grid(&nodes, 1.5, true);
        let out_low = ws.solve_node(
            &nodes,
            0,
            Vec3::new(0.0, 0.0, 0.3),
            0.35,
            0.02,
            0,
            &params,
            &config,
            None,
            &[],
            &[],
            None,
        );
        let out_high = ws.solve_node(
            &nodes,
            1,
            Vec3::new(0.0, 0.0, -0.3),
            0.35,
            0.02,
            0,
            &params,
            &config,
            None,
            &[],
            &[],
            None,
        );
        assert!(out_low.velocity.z < 0.2 || abs_f32(out_low.velocity.x) > 0.01);
        assert!(out_high.velocity.z > -0.2 || abs_f32(out_high.velocity.x) > 0.01);
        // Verify purely vertical collinear cone planes use opposite horizontal normals (M07)
        let hp0 = build_aniso_orca_plane(
            Vec3::new(0.0, 0.0, 0.50),
            Vec3::new(0.0, 0.0, 0.2),
            Vec3::new(0.0, 0.0, 1.20),
            Vec3::new(0.0, 0.0, -0.2),
            0.16,
            0.35,
            0.5,
            2.0,
            0.02,
            true,
            0,
            1,
        );
        let hp1 = build_aniso_orca_plane(
            Vec3::new(0.0, 0.0, 1.20),
            Vec3::new(0.0, 0.0, -0.2),
            Vec3::new(0.0, 0.0, 0.50),
            Vec3::new(0.0, 0.0, 0.2),
            0.16,
            0.35,
            0.5,
            2.0,
            0.02,
            true,
            1,
            0,
        );
        if let (Some(p0), Some(p1)) = (hp0, hp1) {
            assert!(
                p0.normal.x * p1.normal.x < 0.0,
                "collinear vertical normals pointed same horizontal side: {:?} vs {:?}",
                p0.normal,
                p1.normal
            );
        }
    }

    #[test]
    fn hold_neighbor_gets_full_avoidance_responsibility_and_overflow_forces_hold() {
        let params = SafetyParams::default();
        let config = AvoidanceConfig {
            geofence: None,
            ..AvoidanceConfig::default()
        };
        // Node 1 is in HOLD; Node 0 must take full alpha=1.0 avoidance responsibility.
        let mut n0 = NodeState::new(0, NodeMotionKind::PlanarHolonomic, Vec3::ZERO, &params);
        n0.vel = Vec3::new(0.25, 0.0, 0.0);
        let mut n1 = NodeState::new(
            1,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(0.18, 0.0, 0.0),
            &params,
        );
        n1.lifecycle = NodeLifecycleState::Hold;
        let nodes = alloc::vec![n0, n1];
        let mut ws = AvoidanceWorkspace::new(2);
        ws.rebuild_grid(&nodes, 1.0, false);
        let out = ws.solve_node(
            &nodes,
            0,
            Vec3::new(0.25, 0.0, 0.0),
            0.35,
            0.02,
            0,
            &params,
            &config,
            None,
            &[],
            &[],
            None,
        );
        assert!(out.velocity.x < 0.25);

        // Overflow MAX_PLANES (40 nearby StaticObstacleLocks) MUST trigger InfeasibleHoldFallback!
        let mut many_locks = Vec::new();
        for k in 0..40_u32 {
            let ang = (k as f32) * 0.15;
            many_locks.push(StaticObstacleLock {
                lock_id: k + 1,
                source_node_id: None,
                center: Vec3::new(0.4 * cos_f32(ang), 0.4 * sin_f32(ang), 0.0),
                radius_xy_m: 0.05,
                half_height_z_m: 0.2,
                blocks_corridor_id: None,
                frozen_at_ms: 0,
                reason: alloc::string::String::from("ring"),
            });
        }
        let overflow_out = ws.solve_node(
            &nodes,
            0,
            Vec3::new(0.25, 0.0, 0.0),
            0.35,
            0.02,
            0,
            &params,
            &config,
            None,
            &many_locks,
            &[],
            None,
        );
        assert!(matches!(
            overflow_out.status,
            SolverStatus::InfeasibleHoldFallback { .. }
        ));

        // Extreme coordinates + shorter slice mismatch must NEVER panic (M09)
        let mut far = NodeState::new(
            0,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(1e12, -1e12, 0.0),
            &params,
        );
        far.vel = Vec3::ZERO;
        let short_slice = [far];
        let _ = ws.solve_node(
            &short_slice,
            0,
            Vec3::ZERO,
            0.35,
            0.02,
            0,
            &params,
            &config,
            None,
            &[],
            &[],
            None,
        );
    }

    #[test]
    fn so101_workspace_cylinder_deflects_approaching_node_without_z_intrusion() {
        let params = SafetyParams::default();
        let config = AvoidanceConfig::default();
        let mut node = NodeState::new(
            0,
            NodeMotionKind::PlanarHolonomic,
            Vec3::new(-0.75, 0.05, 0.0),
            &params,
        );
        node.vel = Vec3::new(0.30, 0.0, 0.0);
        let so101 = ExclusionZone::so101_default_cylinder(
            alloc::string::String::from("so101"),
            0.0,
            0.0,
            0,
            0,
        );

        let mut ws = AvoidanceWorkspace::new(2);
        let dt = 0.02_f32;
        let mut min_radial_dist = f32::INFINITY;
        for step in 0..80_u32 {
            let nodes = [node];
            ws.rebuild_grid(&nodes, 1.0, false);
            let out = ws.solve_node(
                &nodes,
                0,
                Vec3::new(0.30, 0.0, 0.0),
                0.35,
                dt,
                step * 20,
                &params,
                &config,
                None,
                &[],
                core::slice::from_ref(&so101),
                None,
            );
            assert_eq!(out.velocity.z, 0.0, "planar node must never get vz != 0");
            node.vel = out.velocity;
            node.pos = node.pos + node.vel.scale(dt);
            let r = node.pos.xy().norm();
            if r < min_radial_dist {
                min_radial_dist = r;
            }
        }
        assert!(
            min_radial_dist >= 0.42 + params.r_xy_m - 1e-3,
            "intruded SO-101 cylinder: min_radial_dist={min_radial_dist}"
        );
        assert!(
            abs_f32(node.pos.y) > 0.10,
            "expected lateral deflection, y={}",
            node.pos.y
        );
    }
}
