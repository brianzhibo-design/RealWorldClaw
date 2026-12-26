//! Line scheduling primitive: one-way corridors, universal single-file narrow gates,
//! 50 Hz continuous arc-length following 1D-CBF (with leader-stop backpressure),
//! vertical elevator shaft one-way locks, and shared trajectory sanitizer.

use alloc::string::String;
use alloc::vec::Vec;

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

use crate::math::{abs_f32, clamp_f32, closest_point_on_segment, min_seg_dist2, sqrt_f32, Vec3};
use crate::safety::{margin_corridor, v_cap_corridor};
use crate::types::{CorridorId, NodeId, SafetyParams, StationId, SwarmError};

/// Classification of a line-scheduling corridor.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum CorridorKind {
    /// One-way transit corridor along a polyline.
    Transit1D,
    /// Single-file narrow gate (`width_m < 2.2 * d_eff` enforces single-file queuing for ALL nodes).
    NarrowGate,
    /// Vertical 3D elevator shaft connecting two traffic layers with strict one-way admission lock.
    VerticalShaft,
    /// Shared parameterized trajectory flow (sanitized centerline sampled by phase/arc-length).
    SharedFlow,
}

/// Flow direction policy of a corridor.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum CorridorDirection {
    /// Strictly start -> end.
    Forward,
    /// Strictly end -> start.
    Reverse,
    /// Alternates one-way direction cleanly between batches ONLY when corridor is completely empty.
    AlternatingOneWay,
}

/// Active traversal direction currently owning a corridor / shaft lock.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum ActiveFlowDir {
    Idle,
    Forward,
    Reverse,
}

/// Precomputed sanitized centerline polyline for `Transit1D`, `NarrowGate`, and `SharedFlow`.
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SanitizedPolyline {
    pub points: Vec<Vec3>,
    /// Cumulative arc-length at each point (`cum_s[0] == 0.0`, `cum_s.last() == total_length_m`).
    pub cum_s: Vec<f32>,
    /// Safe curvature-limited speed ceiling per segment (`len == points.len().saturating_sub(1)`).
    pub segment_speed_caps: Vec<f32>,
    pub total_length_m: f32,
}

impl SanitizedPolyline {
    /// Checks structural & geometric consistency (`points.len() >= 2`, `points.len() == cum_s.len()`,
    /// `segment_speed_caps.len() == points.len() - 1`, finite non-negative caps, `total_length_m > 0`,
    /// `cum_s[0] == 0`, monotonic `cum_s`, per-segment geometric arc-length agreement `<= 1e-3`,
    /// and `|cum_s.last() - total_length_m| <= 1e-4`).
    pub fn is_valid(&self) -> bool {
        if self.points.len() < 2 || self.points.len() != self.cum_s.len() {
            return false;
        }
        if !self.total_length_m.is_finite() || self.total_length_m <= 0.0 {
            return false;
        }
        if self.segment_speed_caps.len() != self.points.len() - 1 {
            return false;
        }
        for &cap in &self.segment_speed_caps {
            if !cap.is_finite() || cap < 0.0 {
                return false;
            }
        }
        if let Some(&first_s) = self.cum_s.first() {
            if !first_s.is_finite() || abs_f32(first_s) > 1e-5 {
                return false;
            }
        } else {
            return false;
        }
        let mut prev_s = -1e-6_f32;
        for (p, &s) in self.points.iter().zip(self.cum_s.iter()) {
            if !p.is_finite() || !s.is_finite() || s + 1e-6 < prev_s {
                return false;
            }
            prev_s = s;
        }
        // R2-M04: Every segment's `cum_s` increment must match Euclidean distance `|p[i+1] - p[i]|`.
        for i in 0..(self.points.len() - 1) {
            let seg_dist = self.points[i].dist(self.points[i + 1]);
            let ds = self.cum_s[i + 1] - self.cum_s[i];
            if abs_f32(ds - seg_dist) > 1e-3 {
                return false;
            }
        }
        if let Some(&last_s) = self.cum_s.last() {
            if abs_f32(last_s - self.total_length_m) > 1e-4 {
                return false;
            }
        }
        true
    }

    /// Evaluates `(position, unit_tangent, segment_speed_cap)` at arc-length `s` along the polyline.
    /// If `reverse` is true, measures `s` from the end back to the start and negates the tangent.
    /// Panic-free even if `points` and `cum_s` lengths are inconsistent after deserialization.
    pub fn sample_at(&self, s: f32, reverse: bool) -> (Vec3, Vec3, f32) {
        let n = self.points.len().min(self.cum_s.len());
        if n == 0 {
            return (Vec3::ZERO, Vec3::new(1.0, 0.0, 0.0), 0.0);
        }
        if n == 1 {
            return (self.points[0], Vec3::new(1.0, 0.0, 0.0), 0.0);
        }
        let total = self.total_length_m.max(0.0);
        let s_fwd = if reverse {
            clamp_f32(total - s, 0.0, total)
        } else {
            clamp_f32(s, 0.0, total)
        };

        let last_seg = n - 2;
        let mut seg_idx = last_seg;
        for i in 0..=last_seg {
            if let Some(&s_next) = self.cum_s.get(i + 1) {
                if s_fwd <= s_next + 1e-6 {
                    seg_idx = i;
                    break;
                }
            }
        }
        let s0 = self.cum_s.get(seg_idx).copied().unwrap_or(0.0);
        let s1 = self.cum_s.get(seg_idx + 1).copied().unwrap_or(s0);
        let seg_len = (s1 - s0).max(1e-6);
        let t = clamp_f32((s_fwd - s0) / seg_len, 0.0, 1.0);
        let p0 = self.points.get(seg_idx).copied().unwrap_or(Vec3::ZERO);
        let p1 = self.points.get(seg_idx + 1).copied().unwrap_or(p0);
        let pos = p0.lerp(p1, t);
        let mut tang = (p1 - p0).normalized_or_zero();
        if reverse {
            tang = -tang;
        }
        let v_seg = self.segment_speed_caps.get(seg_idx).copied().unwrap_or(0.5);
        (pos, tang, v_seg)
    }

    /// Projects an arbitrary 3D position onto the polyline, returning `(arc_length_s, lateral_dist_m)`.
    /// When `reverse` is true, returns arc-length measured from the end of the polyline.
    pub fn project_arc_length(&self, p: Vec3, reverse: bool) -> (f32, f32) {
        let n = self.points.len().min(self.cum_s.len());
        if n < 2 {
            return (0.0, 0.0);
        }
        let mut best_d2 = f32::INFINITY;
        let mut best_s = 0.0_f32;
        for i in 0..(n - 1) {
            let a = self.points[i];
            let b = self.points[i + 1];
            let (t, q) = closest_point_on_segment(p, a, b);
            let d2 = p.dist_sq(q);
            if d2 < best_d2 {
                best_d2 = d2;
                let s0 = self.cum_s[i];
                let s1 = self.cum_s[i + 1];
                let seg_len = (s1 - s0).max(0.0);
                best_s = s0 + t * seg_len;
            }
        }
        let total = self.total_length_m.max(0.0);
        let s_out = if reverse {
            clamp_f32(total - best_s, 0.0, total)
        } else {
            best_s
        };
        (s_out, sqrt_f32(best_d2))
    }
}

/// Sanitizes a raw waypoint polyline for `SharedFlow` / corridor execution:
/// 1. Strips degenerate near-zero segments (`< 1e-3 m`);
/// 2. Rejects non-adjacent 3D self-intersections closer than `min_clearance_m`;
/// 3. Inserts corner fillets at sharp bends (`cos(theta) < 0.7`) and computes curvature-limited speeds.
pub fn sanitize_shared_trajectory(
    corridor_id: CorridorId,
    waypoints: &[Vec3],
    min_clearance_m: f32,
    fillet_radius_m: f32,
    max_speed_m_s: f32,
    max_lat_accel_m_s2: f32,
) -> Result<SanitizedPolyline, SwarmError> {
    if waypoints.len() < 2 {
        return Err(SwarmError::InvalidCorridor {
            corridor_id,
            reason: String::from("corridor requires at least 2 waypoints"),
        });
    }
    for wp in waypoints {
        if !wp.is_finite() {
            return Err(SwarmError::InvalidCorridor {
                corridor_id,
                reason: String::from("waypoint contains non-finite coordinate"),
            });
        }
    }

    // Step 1: Collapse consecutive duplicates.
    let mut dedup: Vec<Vec3> = Vec::with_capacity(waypoints.len());
    for &wp in waypoints {
        if let Some(&prev) = dedup.last() {
            if prev.dist(wp) < 1e-3 {
                continue;
            }
        }
        dedup.push(wp);
    }
    if dedup.len() < 2 {
        return Err(SwarmError::InvalidCorridor {
            corridor_id,
            reason: String::from("corridor has zero total length after deduplication"),
        });
    }

    // Step 1b (R2-M04): Reject adjacent 180-degree foldback self-overlap (`u_in . u_out < -0.95`).
    for i in 1..(dedup.len() - 1) {
        let u_in = (dedup[i] - dedup[i - 1]).normalized_or_zero();
        let u_out = (dedup[i + 1] - dedup[i]).normalized_or_zero();
        if u_in.dot(u_out) < -0.95 {
            return Err(SwarmError::InvalidCorridor {
                corridor_id,
                reason: String::from("adjacent 180-degree foldback self-overlap detected"),
            });
        }
    }

    // Step 2: Check non-adjacent segments for 3D self-intersection / insufficient separation.
    let clear2 = min_clearance_m.max(0.0) * min_clearance_m.max(0.0);
    let n_seg = dedup.len() - 1;
    for i in 0..n_seg {
        for j in (i + 2)..n_seg {
            let d2 = min_seg_dist2(dedup[i], dedup[i + 1], dedup[j], dedup[j + 1]);
            if d2 < clear2 {
                return Err(SwarmError::InvalidCorridor {
                    corridor_id,
                    reason: String::from("self-intersecting or clearance-violating trajectory"),
                });
            }
        }
    }

    // Step 3: Insert smooth corner bevels/fillets at sharp bends to eliminate lateral overshoot.
    let mut points: Vec<Vec3> = Vec::with_capacity(dedup.len() * 2);
    points.push(dedup[0]);
    let fillet = fillet_radius_m.max(0.0);
    for i in 1..(dedup.len() - 1) {
        let p_prev = dedup[i - 1];
        let p_curr = dedup[i];
        let p_next = dedup[i + 1];
        let v_in = p_curr - p_prev;
        let v_out = p_next - p_curr;
        let l_in = v_in.norm();
        let l_out = v_out.norm();
        if fillet > 1e-4 && l_in > 1e-3 && l_out > 1e-3 {
            let u_in = v_in.scale(1.0 / l_in);
            let u_out = v_out.scale(1.0 / l_out);
            let cos_turn = clamp_f32(u_in.dot(u_out), -1.0, 1.0);
            if cos_turn < 0.85 {
                let cut = fillet.min(l_in * 0.35).min(l_out * 0.35);
                let p_before = p_curr - u_in.scale(cut);
                let p_after = p_curr + u_out.scale(cut);
                let p_mid = p_before
                    .lerp(p_curr, 0.5)
                    .lerp(p_curr.lerp(p_after, 0.5), 0.5);
                points.push(p_before);
                points.push(p_mid);
                points.push(p_after);
                continue;
            }
        }
        points.push(p_curr);
    }
    if let Some(&last) = dedup.last() {
        points.push(last);
    }

    // Step 4: Precompute cumulative arc-lengths and per-segment curvature-limited speeds.
    let mut cum_s = Vec::with_capacity(points.len());
    cum_s.push(0.0_f32);
    let mut total = 0.0_f32;
    for i in 0..(points.len() - 1) {
        total += points[i].dist(points[i + 1]);
        cum_s.push(total);
    }

    let vmax = max_speed_m_s.max(0.0);
    let alat = max_lat_accel_m_s2.max(0.05);
    let seg_count = points.len() - 1;
    let mut segment_speed_caps = Vec::with_capacity(seg_count);
    for i in 0..seg_count {
        let mut v_seg = vmax;
        if i + 1 < seg_count {
            let u0 = (points[i + 1] - points[i]).normalized_or_zero();
            let u1 = (points[i + 2] - points[i + 1]).normalized_or_zero();
            let cos_t = clamp_f32(u0.dot(u1), -1.0, 1.0);
            let sin_half = sqrt_f32(((1.0 - cos_t) * 0.5).max(0.0));
            if sin_half > 0.05 {
                let seg_len = (cum_s[i + 1] - cum_s[i]).max(0.02);
                let eff_radius = seg_len / (2.0 * sin_half);
                let v_curve = sqrt_f32(alat * eff_radius);
                if v_curve < v_seg {
                    v_seg = v_curve;
                }
            }
        }
        segment_speed_caps.push(v_seg);
    }

    Ok(SanitizedPolyline {
        points,
        cum_s,
        segment_speed_caps,
        total_length_m: total,
    })
}

/// Declarative corridor specification (matches MCP `swarm_define_corridor`).
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct CorridorSpec {
    pub corridor_id: CorridorId,
    pub kind: CorridorKind,
    pub waypoints: Vec<Vec3>,
    pub width_m: f32,
    pub direction: CorridorDirection,
    pub max_speed_m_s: f32,
    pub handoff_station_id: Option<StationId>,
    /// Maximum nodes admitted in one batch before alternating direction (when opposing queue waits).
    pub alternating_batch_limit: u16,
}

/// Active occupant tracked inside a corridor along continuous arc length `s_m`.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct CorridorOccupant {
    pub node_id: NodeId,
    pub s_m: f32,
    pub speed_m_s: f32,
    pub tau_fb_s: f32,
}

/// Output of one 50 Hz continuous arc-length 1D-CBF step for a single corridor occupant.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct CorridorFollowCommand {
    pub node_id: NodeId,
    /// Barrier value `h_line(s_i, v_i) = (s_lead - s_i) - (d_phys + M_corridor(v_i, tau_fb))`.
    /// `f32::INFINITY` for the lead vehicle with no predecessor.
    pub barrier_h_m: f32,
    /// Unrelaxed instantaneous 1D-CBF longitudinal speed cap (m/s) BEFORE braking-ramp smoothing
    /// (`0.0` whenever `barrier_h_m <= 0.0`, otherwise `v_cbf_cap.min(cruise_cap)`) (R3-B05).
    pub raw_cbf_cap_m_s: f32,
    /// Braking-ramp-limited longitudinal speed command along centerline (m/s).
    pub safe_speed_m_s: f32,
    /// Target 3D velocity vector (tangential + lateral centering).
    pub velocity_cmd: Vec3,
    /// True if follower is actively braking due to leader slowing/stopping.
    pub braking_for_leader: bool,
}

/// Runtime state of a single corridor (queue, active occupants, 1D-CBF backpressure, obstacle lock).
#[derive(Debug, Clone)]
pub struct CorridorRuntime {
    pub spec: CorridorSpec,
    pub polyline: SanitizedPolyline,
    /// Automatically enforced whenever `kind == NarrowGate` OR `width_m < 2.2 * d_phys`.
    pub single_file_enforced: bool,
    pub active_dir: ActiveFlowDir,
    pub occupants: Vec<CorridorOccupant>,
    pub queue_forward: Vec<NodeId>,
    pub queue_reverse: Vec<NodeId>,
    pub batch_admitted_count: u16,
    /// True when a leader inside the corridor is braking/stopped or tail clearance is insufficient.
    pub backpressure_active: bool,
    /// True when a `StaticObstacleLock` froze inside this corridor (closes entrance until cleared).
    pub closed_by_obstacle: bool,
}

impl CorridorRuntime {
    pub fn from_spec(spec: CorridorSpec, params: &SafetyParams) -> Result<Self, SwarmError> {
        let min_clear = if spec.kind == CorridorKind::SharedFlow {
            params.d_phys_m
        } else {
            params.d_phys_m * 0.5
        };
        let polyline = sanitize_shared_trajectory(
            spec.corridor_id,
            &spec.waypoints,
            min_clear,
            params.r_xy_m * 0.75,
            spec.max_speed_m_s,
            params.effective_a_cap(),
        )?;
        let d_eff = params.d_phys_m + 2.0 * params.eps_p_m;
        let single_file_enforced = matches!(
            spec.kind,
            CorridorKind::NarrowGate | CorridorKind::VerticalShaft
        ) || spec.width_m < 2.2 * d_eff;
        let initial_dir = match spec.direction {
            CorridorDirection::Forward => ActiveFlowDir::Forward,
            CorridorDirection::Reverse => ActiveFlowDir::Reverse,
            CorridorDirection::AlternatingOneWay => ActiveFlowDir::Idle,
        };
        Ok(Self {
            spec,
            polyline,
            single_file_enforced,
            active_dir: initial_dir,
            occupants: Vec::new(),
            queue_forward: Vec::new(),
            queue_reverse: Vec::new(),
            batch_admitted_count: 0,
            backpressure_active: false,
            closed_by_obstacle: false,
        })
    }

    /// Returns the corridor entrance position for travel direction `forward`.
    pub fn entry_point(&self, forward: bool) -> Vec3 {
        if forward {
            self.polyline.points.first().copied().unwrap_or(Vec3::ZERO)
        } else {
            self.polyline.points.last().copied().unwrap_or(Vec3::ZERO)
        }
    }

    /// Returns the corridor exit position for travel direction `forward`.
    pub fn exit_point(&self, forward: bool) -> Vec3 {
        self.entry_point(!forward)
    }

    /// Infers allowed traversal direction (`true` = forward, `false` = reverse) from `node_pos`
    /// and `target_pos` respecting `spec.direction`.
    pub fn resolve_direction(&self, node_pos: Vec3, target_pos: Vec3) -> Result<bool, SwarmError> {
        let start = self.entry_point(true);
        let end = self.entry_point(false);
        let wants_forward = node_pos.dist_sq(start) + target_pos.dist_sq(end)
            <= node_pos.dist_sq(end) + target_pos.dist_sq(start);
        match self.spec.direction {
            CorridorDirection::Forward => {
                // Only permit forward flow; reject if node is clearly trying to enter backwards.
                let forward_aligned = (end - start).dot(target_pos - node_pos) >= -1e-4;
                if !forward_aligned && !wants_forward {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from(
                            "requested migration opposes Forward-only corridor direction",
                        ),
                    });
                }
                Ok(true)
            }
            CorridorDirection::Reverse => {
                let reverse_aligned = (start - end).dot(target_pos - node_pos) >= -1e-4;
                if !reverse_aligned && wants_forward {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from(
                            "requested migration opposes Reverse-only corridor direction",
                        ),
                    });
                }
                Ok(false)
            }
            CorridorDirection::AlternatingOneWay => Ok(wants_forward),
        }
    }

    /// Returns `Some(true)` if `node_id` is waiting in `queue_forward`, `Some(false)` if in
    /// `queue_reverse`, or `None` if not queued.
    pub fn queued_direction(&self, node_id: NodeId) -> Option<bool> {
        if self.queue_forward.contains(&node_id) {
            Some(true)
        } else if self.queue_reverse.contains(&node_id) {
            Some(false)
        } else {
            None
        }
    }

    /// True if any occupant is actively inside or any node is queued at either entrance.
    #[inline]
    pub fn has_active_or_queued(&self) -> bool {
        !self.occupants.is_empty()
            || !self.queue_forward.is_empty()
            || !self.queue_reverse.is_empty()
    }

    /// Returns the active unit tangent at arc-length `s_m` along the active traversal direction.
    pub fn active_tangent(&self, s_m: f32) -> Vec3 {
        let reverse = self.active_dir == ActiveFlowDir::Reverse;
        self.polyline.sample_at(s_m, reverse).1
    }

    /// Enqueues a node wishing to enter this corridor in `forward` (`true` = start->end, `false` = end->start).
    /// Always clears any stale opposite-direction queue entry for `node_id` (R2-B03).
    pub fn enqueue(&mut self, node_id: NodeId, forward: bool) -> bool {
        if self.occupants.iter().any(|o| o.node_id == node_id) {
            return true;
        }
        match self.spec.direction {
            CorridorDirection::Forward if !forward => return false,
            CorridorDirection::Reverse if forward => return false,
            _ => {}
        }
        // Never allow the same node in both queue_forward and queue_reverse simultaneously.
        if forward {
            self.queue_reverse.retain(|&id| id != node_id);
        } else {
            self.queue_forward.retain(|&id| id != node_id);
        }
        let q = if forward {
            &mut self.queue_forward
        } else {
            &mut self.queue_reverse
        };
        if !q.contains(&node_id) {
            q.push(node_id);
        }
        true
    }

    /// Removes a node from occupants and waiting queues (e.g. on exit or isolation).
    pub fn remove_node(&mut self, node_id: NodeId) {
        self.occupants.retain(|o| o.node_id != node_id);
        self.queue_forward.retain(|&id| id != node_id);
        self.queue_reverse.retain(|&id| id != node_id);
        if self.occupants.is_empty() {
            self.backpressure_active = false;
            if self.spec.direction == CorridorDirection::AlternatingOneWay
                && self.queue_forward.is_empty()
                && self.queue_reverse.is_empty()
            {
                self.active_dir = ActiveFlowDir::Idle;
                self.batch_admitted_count = 0;
            }
        }
    }

    /// Attempts to admit the next queued node respecting:
    /// - Obstacle closure lock (`!closed_by_obstacle`),
    /// - 1D-CBF backpressure (`!backpressure_active`),
    /// - Strict one-way direction ownership (flips ONLY when `occupants.is_empty()`),
    /// - Required headway from tail occupant (`s_tail >= d_phys + M_corridor(v_entry, tau_fb)`).
    pub fn try_admit_next(
        &mut self,
        tau_fb_s: f32,
        params: &SafetyParams,
    ) -> Option<(NodeId, bool)> {
        if self.closed_by_obstacle || self.backpressure_active {
            return None;
        }

        // Determine / flip direction cleanly when corridor is empty.
        if self.spec.direction == CorridorDirection::AlternatingOneWay && self.occupants.is_empty()
        {
            let batch_cap = self.spec.alternating_batch_limit.max(1);
            match self.active_dir {
                ActiveFlowDir::Idle => {
                    if !self.queue_forward.is_empty() {
                        self.active_dir = ActiveFlowDir::Forward;
                        self.batch_admitted_count = 0;
                    } else if !self.queue_reverse.is_empty() {
                        self.active_dir = ActiveFlowDir::Reverse;
                        self.batch_admitted_count = 0;
                    }
                }
                ActiveFlowDir::Forward => {
                    if self.queue_forward.is_empty()
                        || (self.batch_admitted_count >= batch_cap
                            && !self.queue_reverse.is_empty())
                    {
                        self.active_dir = if !self.queue_reverse.is_empty() {
                            ActiveFlowDir::Reverse
                        } else {
                            ActiveFlowDir::Idle
                        };
                        self.batch_admitted_count = 0;
                    }
                }
                ActiveFlowDir::Reverse => {
                    if self.queue_reverse.is_empty()
                        || (self.batch_admitted_count >= batch_cap
                            && !self.queue_forward.is_empty())
                    {
                        self.active_dir = if !self.queue_forward.is_empty() {
                            ActiveFlowDir::Forward
                        } else {
                            ActiveFlowDir::Idle
                        };
                        self.batch_admitted_count = 0;
                    }
                }
            }
        }

        // If opposing queue is waiting and batch quota already hit, drain active occupants before flipping.
        if self.spec.direction == CorridorDirection::AlternatingOneWay {
            let batch_cap = self.spec.alternating_batch_limit.max(1);
            let opposing_waiting = match self.active_dir {
                ActiveFlowDir::Forward => !self.queue_reverse.is_empty(),
                ActiveFlowDir::Reverse => !self.queue_forward.is_empty(),
                ActiveFlowDir::Idle => false,
            };
            if opposing_waiting && self.batch_admitted_count >= batch_cap {
                return None;
            }
        }

        let is_forward = match self.active_dir {
            ActiveFlowDir::Forward => true,
            ActiveFlowDir::Reverse => false,
            ActiveFlowDir::Idle => return None,
        };

        // Check required safe entrance headway behind the trailing occupant.
        let v_entry =
            v_cap_corridor(params.delta_d_m(), tau_fb_s, params).min(self.spec.max_speed_m_s);
        if v_entry <= 1e-4 {
            return None;
        }
        let min_tail_s = if self.spec.kind == CorridorKind::VerticalShaft {
            params.r_z_cal_m + margin_corridor(v_entry, tau_fb_s, params)
        } else {
            params.d_phys_m + margin_corridor(v_entry, tau_fb_s, params)
        };

        if let Some(tail) = self.occupants.iter().min_by(|a, b| a.s_m.total_cmp(&b.s_m)) {
            if tail.s_m < min_tail_s {
                return None;
            }
        }

        let q = if is_forward {
            &mut self.queue_forward
        } else {
            &mut self.queue_reverse
        };
        if q.is_empty() {
            return None;
        }
        let node_id = q.remove(0);
        self.occupants.push(CorridorOccupant {
            node_id,
            s_m: 0.0,
            speed_m_s: 0.0,
            tau_fb_s,
        });
        self.batch_admitted_count = self.batch_admitted_count.saturating_add(1);
        Some((node_id, is_forward))
    }

    /// Runs one 50 Hz continuous arc-length following 1D-CBF step for all active occupants.
    ///
    /// Evaluates:
    /// `h_line(s_i, v_i) = (s_lead - s_i) - (d_sep + M_corridor(v_i, tau_fb)) >= 0`,
    /// guaranteeing followers smoothly brake to a halt if any leader stops suddenly mid-corridor,
    /// and propagates `backpressure_active` back to the corridor entrance.
    pub fn step_following_cbf(
        &mut self,
        node_positions: &[(NodeId, Vec3, Vec3, f32)],
        dt_s: f32,
        params: &SafetyParams,
    ) -> Vec<CorridorFollowCommand> {
        let reverse = self.active_dir == ActiveFlowDir::Reverse;
        let d_sep = if self.spec.kind == CorridorKind::VerticalShaft {
            params.r_z_cal_m
        } else {
            params.d_phys_m
        };

        // Refresh arc-length s_m and longitudinal speed for each occupant from latest telemetry.
        // Exit requires BOTH reaching the corridor end AND being laterally within the corridor width!
        let max_exit_lat = self.spec.width_m.max(params.d_phys_m * 1.5);
        let mut exited = Vec::new();
        for occ in &mut self.occupants {
            if let Some(&(_, pos, vel, tau_fb)) = node_positions
                .iter()
                .find(|(id, _, _, _)| *id == occ.node_id)
            {
                let (s_m, lat) = self.polyline.project_arc_length(pos, reverse);
                let (_, tang, _) = self.polyline.sample_at(s_m, reverse);
                occ.s_m = s_m;
                occ.speed_m_s = vel.dot(tang).max(0.0);
                occ.tau_fb_s = tau_fb;
                if s_m >= self.polyline.total_length_m - 0.03 && lat <= max_exit_lat {
                    exited.push(occ.node_id);
                }
            }
        }
        for id in exited {
            self.occupants.retain(|o| o.node_id != id);
        }
        if self.occupants.is_empty() {
            self.backpressure_active = false;
            if self.spec.direction == CorridorDirection::AlternatingOneWay
                && self.queue_forward.is_empty()
                && self.queue_reverse.is_empty()
            {
                self.active_dir = ActiveFlowDir::Idle;
                self.batch_admitted_count = 0;
            }
            return Vec::new();
        }

        // Sort occupants monotonically from leader (largest s_m) down to tail (smallest s_m).
        self.occupants.sort_by(|a, b| b.s_m.total_cmp(&a.s_m));

        let mut cmds = Vec::with_capacity(self.occupants.len());
        let mut any_braking_backpressure = false;
        let a_cap = params.effective_a_cap();
        let a_brake = params.a_brake_min_m_s2.max(0.1);

        for idx in 0..self.occupants.len() {
            let occ = self.occupants[idx];
            let (center_pt, tang, seg_v_cap) = self.polyline.sample_at(occ.s_m, reverse);

            // Base latency-capped corridor cruise speed.
            let lat_v_cap = v_cap_corridor(params.delta_d_m(), occ.tau_fb_s, params);
            let cruise_cap = self.spec.max_speed_m_s.min(seg_v_cap).min(lat_v_cap);
            let mut target_v = cruise_cap;
            let mut barrier_h = f32::INFINITY;
            let mut braking_for_leader = false;

            if idx > 0 {
                let lead = self.occupants[idx - 1];
                let gap = (lead.s_m - occ.s_m) - d_sep;
                let margin_now = margin_corridor(occ.speed_m_s, occ.tau_fb_s, params);
                barrier_h = gap - margin_now;

                // Exact continuous 1D-CBF upper bound covering instantaneous leader hard-stop:
                // M_corridor(v_safe, tau_fb) <= gap  <==>  v_safe = v_cap_corridor(gap, tau_fb)
                let v_cbf_cap = v_cap_corridor(gap, occ.tau_fb_s, params);
                if v_cbf_cap < target_v {
                    target_v = v_cbf_cap;
                    braking_for_leader = true;
                }
                // Extra conservative safety: if leader is stalled (< 0.03 m/s) or barrier <= 0, propagate backpressure.
                if barrier_h <= 0.02 || (lead.speed_m_s < 0.03 && gap < params.delta_d_m() * 1.5) {
                    any_braking_backpressure = true;
                    braking_for_leader = true;
                }
                if barrier_h <= 0.0 {
                    target_v = 0.0;
                }
            } else if occ.speed_m_s < 0.03
                && occ.s_m > 0.05
                && occ.s_m < self.polyline.total_length_m - 0.10
            {
                // Lead occupant stalled mid-corridor -> signal backpressure immediately.
                any_braking_backpressure = true;
            }

            // Unrelaxed raw 1D-CBF cap BEFORE braking-ramp smoothing (exposed to L3 LocalReflexGate).
            let raw_cbf_cap_m_s = target_v.max(0.0);

            // Respect acceleration / guaranteed braking bounds over dt_s.
            let safe_v = if dt_s > 0.0 {
                if target_v > occ.speed_m_s {
                    let max_up = occ.speed_m_s + a_cap * dt_s;
                    if target_v < max_up {
                        target_v
                    } else {
                        max_up
                    }
                } else {
                    let min_dn = (occ.speed_m_s - a_brake * dt_s).max(0.0);
                    if target_v > min_dn {
                        target_v
                    } else {
                        min_dn
                    }
                }
            } else {
                target_v
            };

            // Add gentle lateral centering pull towards centerline (never exceeding safe_v budget).
            let mut vel_cmd = tang.scale(safe_v);
            if let Some(&(_, pos, _, _)) = node_positions
                .iter()
                .find(|(id, _, _, _)| *id == occ.node_id)
            {
                let err = center_pt - pos;
                let lat_err = err - tang.scale(err.dot(tang));
                let lat_pull = lat_err.scale(2.0).clamp_norm(safe_v.min(0.15));
                vel_cmd = (vel_cmd + lat_pull).clamp_norm(safe_v.max(0.0));
            }

            cmds.push(CorridorFollowCommand {
                node_id: occ.node_id,
                barrier_h_m: barrier_h,
                raw_cbf_cap_m_s,
                safe_speed_m_s: safe_v,
                velocity_cmd: vel_cmd,
                braking_for_leader,
            });
        }

        // Check tail clearance for entrance backpressure.
        if let Some(tail) = self.occupants.last() {
            let min_clear = d_sep + margin_corridor(tail.speed_m_s.max(0.1), tail.tau_fb_s, params);
            if tail.s_m < min_clear {
                any_braking_backpressure = true;
            }
        }
        self.backpressure_active = any_braking_backpressure;

        cmds
    }
}

/// Strict one-way vertical elevator shaft lock for 3D layer transitions (`z_low <-> z_high`).
///
/// Guarantees ascending and descending aerial nodes NEVER pass through each other's downwash.
#[derive(Debug, Clone)]
pub struct VerticalShaftLock {
    pub shaft_id: CorridorId,
    pub center_xy: crate::math::Vec2,
    pub z_min: f32,
    pub z_max: f32,
    pub active_dir: ActiveFlowDir, // Forward = Ascending, Reverse = Descending
    pub occupants: Vec<(NodeId, f32, f32)>, // (node_id, z_m, vz_m_s)
    pub up_queue: Vec<NodeId>,
    pub down_queue: Vec<NodeId>,
    pub closed_by_obstacle: bool,
}

impl VerticalShaftLock {
    pub fn new(shaft_id: CorridorId, center_xy: crate::math::Vec2, z_min: f32, z_max: f32) -> Self {
        Self {
            shaft_id,
            center_xy,
            z_min,
            z_max,
            active_dir: ActiveFlowDir::Idle,
            occupants: Vec::new(),
            up_queue: Vec::new(),
            down_queue: Vec::new(),
            closed_by_obstacle: false,
        }
    }

    pub fn request_transit(&mut self, node_id: NodeId, ascending: bool) {
        if self.occupants.iter().any(|&(id, _, _)| id == node_id) {
            return;
        }
        let q = if ascending {
            &mut self.up_queue
        } else {
            &mut self.down_queue
        };
        if !q.contains(&node_id) {
            q.push(node_id);
        }
    }

    /// Admits next node in the currently active direction (switches direction ONLY when empty).
    pub fn try_admit(&mut self, tau_fb_s: f32, params: &SafetyParams) -> Option<(NodeId, bool)> {
        if self.closed_by_obstacle {
            return None;
        }
        if self.occupants.is_empty() {
            match self.active_dir {
                ActiveFlowDir::Idle => {
                    if !self.up_queue.is_empty() {
                        self.active_dir = ActiveFlowDir::Forward;
                    } else if !self.down_queue.is_empty() {
                        self.active_dir = ActiveFlowDir::Reverse;
                    } else {
                        return None;
                    }
                }
                ActiveFlowDir::Forward => {
                    if !self.down_queue.is_empty() {
                        self.active_dir = ActiveFlowDir::Reverse;
                    } else if self.up_queue.is_empty() {
                        self.active_dir = ActiveFlowDir::Idle;
                        return None;
                    }
                }
                ActiveFlowDir::Reverse => {
                    if !self.up_queue.is_empty() {
                        self.active_dir = ActiveFlowDir::Forward;
                    } else if self.down_queue.is_empty() {
                        self.active_dir = ActiveFlowDir::Idle;
                        return None;
                    }
                }
            }
        }
        let ascending = match self.active_dir {
            ActiveFlowDir::Forward => true,
            ActiveFlowDir::Reverse => false,
            ActiveFlowDir::Idle => return None,
        };
        let v_z = v_cap_corridor(params.delta_d_m(), tau_fb_s, params).min(0.4);
        let min_z_sep = params.r_z_cal_m + margin_corridor(v_z, tau_fb_s, params);
        let entry_z = if ascending { self.z_min } else { self.z_max };
        for &(_, occ_z, _) in &self.occupants {
            if abs_f32(occ_z - entry_z) < min_z_sep {
                return None;
            }
        }
        let q = if ascending {
            &mut self.up_queue
        } else {
            &mut self.down_queue
        };
        if q.is_empty() {
            return None;
        }
        let nid = q.remove(0);
        self.occupants.push((nid, entry_z, 0.0));
        Some((nid, ascending))
    }

    pub fn update_occupant(&mut self, node_id: NodeId, z_m: f32, vz_m_s: f32) {
        for occ in &mut self.occupants {
            if occ.0 == node_id {
                occ.1 = z_m;
                occ.2 = vz_m_s;
                break;
            }
        }
        let done = match self.active_dir {
            ActiveFlowDir::Forward => z_m >= self.z_max - 0.03,
            ActiveFlowDir::Reverse => z_m <= self.z_min + 0.03,
            ActiveFlowDir::Idle => true,
        };
        if done {
            self.release_occupant(node_id);
        }
    }

    pub fn release_occupant(&mut self, node_id: NodeId) {
        self.occupants.retain(|&(id, _, _)| id != node_id);
        self.up_queue.retain(|&id| id != node_id);
        self.down_queue.retain(|&id| id != node_id);
        if self.occupants.is_empty() && self.up_queue.is_empty() && self.down_queue.is_empty() {
            self.active_dir = ActiveFlowDir::Idle;
        }
    }
}

/// Manages all corridors and vertical shafts in the L1 scheduler.
#[derive(Debug, Clone, Default)]
pub struct LineManager {
    corridors: Vec<CorridorRuntime>,
    shafts: Vec<VerticalShaftLock>,
}

impl LineManager {
    pub fn new() -> Self {
        Self {
            corridors: Vec::new(),
            shafts: Vec::new(),
        }
    }

    /// Defines or replaces an idle corridor after trajectory sanitization.
    ///
    /// Refuses silent overwrite if an existing corridor (or shaft) with the same `corridor_id`
    /// still has active occupants or queued waiters.
    pub fn define_corridor(
        &mut self,
        spec: CorridorSpec,
        params: &SafetyParams,
    ) -> Result<(), SwarmError> {
        let cid = spec.corridor_id;
        if let Some(existing) = self.corridors.iter().find(|c| c.spec.corridor_id == cid) {
            if existing.has_active_or_queued() {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from(
                        "cannot redefine corridor while occupants or queued nodes remain",
                    ),
                });
            }
        }
        if let Some(existing_shaft) = self.shafts.iter().find(|s| s.shaft_id == cid) {
            if !existing_shaft.occupants.is_empty()
                || !existing_shaft.up_queue.is_empty()
                || !existing_shaft.down_queue.is_empty()
            {
                return Err(SwarmError::OperationBlocked {
                    reason: String::from(
                        "cannot redefine vertical shaft while occupants or queued nodes remain",
                    ),
                });
            }
        }
        let runtime = CorridorRuntime::from_spec(spec, params)?;
        if runtime.spec.kind == CorridorKind::VerticalShaft {
            let p0 = runtime
                .polyline
                .points
                .first()
                .copied()
                .unwrap_or(Vec3::ZERO);
            let p1 = runtime
                .polyline
                .points
                .last()
                .copied()
                .unwrap_or(Vec3::ZERO);
            let (z_min, z_max) = if p0.z <= p1.z {
                (p0.z, p1.z)
            } else {
                (p1.z, p0.z)
            };
            let shaft = VerticalShaftLock::new(cid, p0.xy(), z_min, z_max);
            if let Some(existing) = self.shafts.iter_mut().find(|s| s.shaft_id == cid) {
                *existing = shaft;
            } else {
                self.shafts.push(shaft);
            }
        }
        if let Some(existing) = self
            .corridors
            .iter_mut()
            .find(|c| c.spec.corridor_id == cid)
        {
            *existing = runtime;
        } else {
            self.corridors.push(runtime);
        }
        Ok(())
    }

    pub fn corridors(&self) -> &[CorridorRuntime] {
        &self.corridors
    }

    pub fn corridors_mut(&mut self) -> &mut [CorridorRuntime] {
        &mut self.corridors
    }

    pub fn corridor(&self, id: CorridorId) -> Option<&CorridorRuntime> {
        self.corridors.iter().find(|c| c.spec.corridor_id == id)
    }

    pub fn corridor_mut(&mut self, id: CorridorId) -> Option<&mut CorridorRuntime> {
        self.corridors.iter_mut().find(|c| c.spec.corridor_id == id)
    }

    pub fn shafts(&self) -> &[VerticalShaftLock] {
        &self.shafts
    }

    pub fn shaft_mut(&mut self, id: CorridorId) -> Option<&mut VerticalShaftLock> {
        self.shafts.iter_mut().find(|s| s.shaft_id == id)
    }

    /// Enqueues `node_id` into `corridor_id` exclusively, clearing `node_id` from EVERY other
    /// corridor's waiting queues first (R3-B03). Returns `false` without mutating other corridors
    /// if `corridor_id` does not exist or rejects the direction.
    pub fn enqueue_exclusive(
        &mut self,
        corridor_id: CorridorId,
        node_id: NodeId,
        forward: bool,
    ) -> bool {
        let can_accept = self
            .corridors
            .iter()
            .find(|c| c.spec.corridor_id == corridor_id)
            .map(|c| match c.spec.direction {
                CorridorDirection::Forward => forward,
                CorridorDirection::Reverse => !forward,
                CorridorDirection::AlternatingOneWay => true,
            })
            .unwrap_or(false);
        if !can_accept {
            return false;
        }
        for c in &mut self.corridors {
            if c.spec.corridor_id != corridor_id {
                c.queue_forward.retain(|&id| id != node_id);
                c.queue_reverse.retain(|&id| id != node_id);
            }
        }
        if let Some(c) = self
            .corridors
            .iter_mut()
            .find(|c| c.spec.corridor_id == corridor_id)
        {
            c.enqueue(node_id, forward)
        } else {
            false
        }
    }

    /// Removes `node_id` from EVERY corridor's queues & occupants and EVERY vertical shaft (R2-B03).
    pub fn remove_node_from_all_corridors(&mut self, node_id: NodeId) {
        for c in &mut self.corridors {
            c.remove_node(node_id);
        }
        for s in &mut self.shafts {
            s.release_occupant(node_id);
        }
    }

    /// Synchronizes obstacle-lock closure state onto every corridor and shaft.
    pub fn sync_obstacle_closures<F>(&mut self, is_blocked: F)
    where
        F: Fn(CorridorId) -> bool,
    {
        for c in &mut self.corridors {
            c.closed_by_obstacle = is_blocked(c.spec.corridor_id);
        }
        for s in &mut self.shafts {
            s.closed_by_obstacle = is_blocked(s.shaft_id);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn narrow_gate_enforces_single_file_and_alternates_only_when_empty() {
        let params = SafetyParams::default();
        let spec = CorridorSpec {
            corridor_id: 1,
            kind: CorridorKind::Transit1D, // narrow width still triggers single_file_enforced!
            waypoints: alloc::vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(2.0, 0.0, 0.0)],
            width_m: 0.20, // < 2.2 * (0.12 + 0.03) = 0.33
            direction: CorridorDirection::AlternatingOneWay,
            max_speed_m_s: 0.5,
            handoff_station_id: None,
            alternating_batch_limit: 2,
        };
        let rt_res = CorridorRuntime::from_spec(spec, &params);
        assert!(rt_res.is_ok());
        let mut rt = match rt_res {
            Ok(v) => v,
            Err(_) => return,
        };
        assert!(rt.single_file_enforced);

        rt.enqueue(1, true);
        rt.enqueue(2, true);
        rt.enqueue(3, false);

        // Admit node 1 forward
        assert_eq!(rt.try_admit_next(0.03, &params), Some((1, true)));
        assert_eq!(rt.active_dir, ActiveFlowDir::Forward);
        // Node 2 cannot enter yet while node 1 is at s=0 (headway check)
        assert_eq!(rt.try_admit_next(0.03, &params), None);
        // Move node 1 past s=1.0 -> node 2 admitted forward
        rt.occupants[0].s_m = 1.0;
        assert_eq!(rt.try_admit_next(0.03, &params), Some((2, true)));
        // Opposing node 3 CANNOT enter while forward occupants remain!
        assert_eq!(rt.try_admit_next(0.03, &params), None);

        // Clear both forward occupants -> gate flips cleanly to Reverse for node 3
        rt.remove_node(1);
        rt.remove_node(2);
        assert_eq!(rt.try_admit_next(0.03, &params), Some((3, false)));
        assert_eq!(rt.active_dir, ActiveFlowDir::Reverse);
    }

    #[test]
    fn corridor_1d_cbf_halts_follower_on_sudden_leader_stop_and_propagates_backpressure() {
        let params = SafetyParams::default();
        let spec = CorridorSpec {
            corridor_id: 2,
            kind: CorridorKind::NarrowGate,
            waypoints: alloc::vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(4.0, 0.0, 0.0)],
            width_m: 0.22,
            direction: CorridorDirection::Forward,
            max_speed_m_s: 0.5,
            handoff_station_id: None,
            alternating_batch_limit: 4,
        };
        let mut rt = match CorridorRuntime::from_spec(spec, &params) {
            Ok(v) => v,
            Err(_) => return,
        };
        rt.occupants.push(CorridorOccupant {
            node_id: 1,
            s_m: 1.50,
            speed_m_s: 0.0, // Leader suddenly stopped!
            tau_fb_s: 0.10,
        });
        rt.occupants.push(CorridorOccupant {
            node_id: 2,
            s_m: 1.32, // gap = 0.18 - 0.12 = 0.06 m (tight!)
            speed_m_s: 0.35,
            tau_fb_s: 0.10,
        });
        let positions = [
            (1, Vec3::new(1.50, 0.0, 0.0), Vec3::ZERO, 0.10),
            (
                2,
                Vec3::new(1.32, 0.0, 0.0),
                Vec3::new(0.35, 0.0, 0.0),
                0.10,
            ),
        ];
        let cmds = rt.step_following_cbf(&positions, 0.02, &params);
        let c2 = cmds.iter().find(|c| c.node_id == 2);
        assert!(c2.is_some());
        if let Some(c2) = c2 {
            assert!(c2.braking_for_leader);
            assert!(c2.safe_speed_m_s < 0.35);
        }
        // Backpressure stops new admissions!
        assert!(rt.backpressure_active);
        rt.enqueue(3, true);
        assert_eq!(rt.try_admit_next(0.10, &params), None);
    }

    #[test]
    fn corridor_1d_cbf_multi_step_leader_stop_prevents_rear_end_collision() {
        let params = SafetyParams::default();
        let spec = CorridorSpec {
            corridor_id: 3,
            kind: CorridorKind::NarrowGate,
            waypoints: alloc::vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(5.0, 0.0, 0.0)],
            width_m: 0.22,
            direction: CorridorDirection::Forward,
            max_speed_m_s: 0.5,
            handoff_station_id: None,
            alternating_batch_limit: 4,
        };
        let mut rt = match CorridorRuntime::from_spec(spec, &params) {
            Ok(v) => v,
            Err(_) => return,
        };
        // Leader stops instantaneously at s = 2.0 m; follower starts at safe corridor spacing
        let tau = 0.10_f32;
        let v0 = v_cap_corridor(params.delta_d_m(), tau, &params); // ~0.388 m/s
        let mut x_f = 2.0 - (params.d_phys_m + margin_corridor(v0, tau, &params) + 0.02);
        let mut v_f = v0;
        rt.occupants.push(CorridorOccupant {
            node_id: 1,
            s_m: 2.0,
            speed_m_s: 0.0,
            tau_fb_s: tau,
        });
        rt.occupants.push(CorridorOccupant {
            node_id: 2,
            s_m: x_f,
            speed_m_s: v_f,
            tau_fb_s: tau,
        });

        let dt = 0.02_f32; // 50 Hz
        let mut min_sep = f32::INFINITY;
        for _ in 0..80 {
            let obs = [
                (1, Vec3::new(2.0, 0.0, 0.0), Vec3::ZERO, tau),
                (2, Vec3::new(x_f, 0.0, 0.0), Vec3::new(v_f, 0.0, 0.0), tau),
            ];
            let cmds = rt.step_following_cbf(&obs, dt, &params);
            if let Some(c2) = cmds.iter().find(|c| c.node_id == 2) {
                v_f = c2.safe_speed_m_s;
            }
            x_f += v_f * dt;
            let sep = 2.0 - x_f;
            if sep < min_sep {
                min_sep = sep;
            }
        }
        assert!(v_f < 1e-3, "follower should halt completely, v_f={v_f}");
        assert!(
            min_sep >= params.d_phys_m + 2.0 * params.eps_p_m - 1e-3,
            "rear-end margin violated: min_sep={min_sep}"
        );
    }

    #[test]
    fn shared_trajectory_sanitizer_rejects_self_intersection_and_fillets_sharp_turns() {
        // Figure-8 self-intersecting trajectory must be rejected
        let crossing = [
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(1.0, 1.0, 0.0),
            Vec3::new(1.0, 0.0, 0.0),
            Vec3::new(0.0, 1.0, 0.0),
        ];
        let err = sanitize_shared_trajectory(10, &crossing, 0.12, 0.05, 0.5, 1.5);
        assert!(matches!(err, Err(SwarmError::InvalidCorridor { .. })));

        // Clean L-turn gets filleted and speed-capped around corner
        let l_turn = [
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(1.0, 0.0, 0.0),
            Vec3::new(1.0, 1.0, 0.0),
        ];
        let ok = sanitize_shared_trajectory(11, &l_turn, 0.12, 0.10, 0.8, 1.0);
        assert!(ok.is_ok());
        if let Ok(poly) = ok {
            assert!(poly.points.len() > 3); // corner filleted
            assert!(poly.total_length_m > 1.8 && poly.total_length_m < 2.0);
        }
    }

    #[test]
    fn vertical_shaft_enforces_strict_one_way_lock() {
        let params = SafetyParams::default();
        let mut shaft = VerticalShaftLock::new(5, crate::math::Vec2::ZERO, 0.5, 1.5);
        shaft.request_transit(1, true);
        shaft.request_transit(2, false);

        assert_eq!(shaft.try_admit(0.03, &params), Some((1, true)));
        assert_eq!(shaft.active_dir, ActiveFlowDir::Forward);
        // Descending node 2 cannot enter while ascending node 1 is inside
        assert_eq!(shaft.try_admit(0.03, &params), None);
        // Node 1 exits at top -> shaft flips cleanly to Descending for node 2
        shaft.update_occupant(1, 1.5, 0.0);
        assert_eq!(shaft.try_admit(0.03, &params), Some((2, false)));
        assert_eq!(shaft.active_dir, ActiveFlowDir::Reverse);
    }

    #[test]
    fn alternating_narrow_gate_never_starves_reverse_when_forward_queue_stays_non_empty() {
        let params = SafetyParams::default();
        let spec = CorridorSpec {
            corridor_id: 9,
            kind: CorridorKind::NarrowGate,
            waypoints: alloc::vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(2.0, 0.0, 0.0)],
            width_m: 0.22,
            direction: CorridorDirection::AlternatingOneWay,
            max_speed_m_s: 0.5,
            handoff_station_id: None,
            alternating_batch_limit: 2,
        };
        let mut rt = match CorridorRuntime::from_spec(spec, &params) {
            Ok(v) => v,
            Err(_) => return,
        };
        // 6 forward + 6 reverse waiting simultaneously
        for id in 1..=6_u16 {
            rt.enqueue(id, true);
            rt.enqueue(100 + id, false);
        }

        // Batch 1 (Forward): admit 1, 2; drain via step_following_cbf while 3..6 still wait!
        assert_eq!(rt.try_admit_next(0.03, &params), Some((1, true)));
        rt.occupants[0].s_m = 1.0;
        assert_eq!(rt.try_admit_next(0.03, &params), Some((2, true)));
        // Batch cap reached with reverse waiting -> blocks 3rd forward admission
        rt.occupants[1].s_m = 1.0;
        assert_eq!(rt.try_admit_next(0.03, &params), None);

        // Both forward occupants exit at x = 2.0 via step_following_cbf
        let exit_fwd = [
            (1, Vec3::new(2.0, 0.0, 0.0), Vec3::new(0.3, 0.0, 0.0), 0.03),
            (2, Vec3::new(2.0, 0.0, 0.0), Vec3::new(0.3, 0.0, 0.0), 0.03),
        ];
        let _ = rt.step_following_cbf(&exit_fwd, 0.02, &params);
        assert!(rt.occupants.is_empty());

        // MUST flip to Reverse (101, 102) instead of starving reverse behind remaining forward queue!
        assert_eq!(rt.try_admit_next(0.03, &params), Some((101, false)));
        assert_eq!(rt.active_dir, ActiveFlowDir::Reverse);
        rt.occupants[0].s_m = 1.0;
        assert_eq!(rt.try_admit_next(0.03, &params), Some((102, false)));

        // Drain both reverse occupants at x = 0.0 -> MUST flip back to Forward (3)!
        let exit_rev = [
            (
                101,
                Vec3::new(0.0, 0.0, 0.0),
                Vec3::new(-0.3, 0.0, 0.0),
                0.03,
            ),
            (
                102,
                Vec3::new(0.0, 0.0, 0.0),
                Vec3::new(-0.3, 0.0, 0.0),
                0.03,
            ),
        ];
        let _ = rt.step_following_cbf(&exit_rev, 0.02, &params);
        assert_eq!(rt.try_admit_next(0.03, &params), Some((3, true)));
        assert_eq!(rt.active_dir, ActiveFlowDir::Forward);
    }

    #[test]
    fn corridor_exit_requires_lateral_proximity_and_redefine_blocked_while_busy() {
        let params = SafetyParams::default();
        let spec = CorridorSpec {
            corridor_id: 22,
            kind: CorridorKind::NarrowGate,
            waypoints: alloc::vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(2.0, 0.0, 0.0)],
            width_m: 0.22,
            direction: CorridorDirection::Forward,
            max_speed_m_s: 0.4,
            handoff_station_id: None,
            alternating_batch_limit: 4,
        };
        let mut lm = LineManager::new();
        assert!(lm.define_corridor(spec.clone(), &params).is_ok());

        // Admit node 1 and place it far laterally (y = 3.0 m) at x = 2.0 -> MUST NOT count as exited!
        if let Some(c) = lm.corridor_mut(22) {
            assert!(c.enqueue(1, true));
            assert_eq!(c.try_admit_next(0.03, &params), Some((1, true)));
            let _ = c.step_following_cbf(
                &[(1, Vec3::new(2.0, 3.0, 0.0), Vec3::new(0.2, 0.0, 0.0), 0.03)],
                0.02,
                &params,
            );
            assert_eq!(
                c.occupants.len(),
                1,
                "far-lateral node falsely exited corridor"
            );
        }

        // Redefining corridor 22 while occupant remains MUST be rejected!
        assert!(matches!(
            lm.define_corridor(spec, &params),
            Err(SwarmError::OperationBlocked { .. })
        ));

        // Malformed deserialized SanitizedPolyline never panics on sample_at/project_arc_length
        let bad_poly = SanitizedPolyline {
            points: alloc::vec![Vec3::ZERO, Vec3::new(1.0, 0.0, 0.0)],
            cum_s: alloc::vec![0.0], // mismatched length!
            segment_speed_caps: Vec::new(),
            total_length_m: 1.0,
        };
        assert!(!bad_poly.is_valid());
        let _ = bad_poly.sample_at(0.5, false);
        let _ = bad_poly.project_arc_length(Vec3::new(0.5, 0.0, 0.0), false);
    }

    #[test]
    fn r2_m04_rejects_180_degree_foldback_and_invalid_polyline_invariants() {
        // Adjacent 180-degree foldback [0,0,0] -> [1,0,0] -> [0,0,0] MUST be rejected!
        let foldback = [
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(1.0, 0.0, 0.0),
            Vec3::new(0.0, 0.0, 0.0),
        ];
        assert!(matches!(
            sanitize_shared_trajectory(44, &foldback, 0.12, 0.05, 0.5, 1.5),
            Err(SwarmError::InvalidCorridor { .. })
        ));

        // Single-point polyline invalid
        let single_pt = SanitizedPolyline {
            points: alloc::vec![Vec3::ZERO],
            cum_s: alloc::vec![0.0],
            segment_speed_caps: Vec::new(),
            total_length_m: 0.0,
        };
        assert!(!single_pt.is_valid());

        // Negative speed cap invalid
        let neg_cap = SanitizedPolyline {
            points: alloc::vec![Vec3::ZERO, Vec3::new(1.0, 0.0, 0.0)],
            cum_s: alloc::vec![0.0, 1.0],
            segment_speed_caps: alloc::vec![-0.1],
            total_length_m: 1.0,
        };
        assert!(!neg_cap.is_valid());

        // Non-zero cum_s[0] invalid
        let nonzero_start = SanitizedPolyline {
            points: alloc::vec![Vec3::ZERO, Vec3::new(1.0, 0.0, 0.0)],
            cum_s: alloc::vec![0.1, 1.1],
            segment_speed_caps: alloc::vec![0.5],
            total_length_m: 1.1,
        };
        assert!(!nonzero_start.is_valid());

        // Mismatched total_length_m vs cum_s.last() invalid
        let bad_total = SanitizedPolyline {
            points: alloc::vec![Vec3::ZERO, Vec3::new(1.0, 0.0, 0.0)],
            cum_s: alloc::vec![0.0, 1.0],
            segment_speed_caps: alloc::vec![0.5],
            total_length_m: 2.0,
        };
        assert!(!bad_total.is_valid());

        // Zero cum_s on a non-zero 1.0 m segment MUST be rejected (R2-M04 geometric consistency!)
        let fake_zero_len = SanitizedPolyline {
            points: alloc::vec![Vec3::ZERO, Vec3::new(1.0, 0.0, 0.0)],
            cum_s: alloc::vec![0.0, 0.0],
            segment_speed_caps: alloc::vec![0.5],
            total_length_m: 0.0,
        };
        assert!(!fake_zero_len.is_valid());

        // R3-B05: Unrelaxed raw_cbf_cap_m_s MUST be 0.0 when barrier_h <= 0 (gap=0.02, v=0.20)
        let params = SafetyParams::default();
        let spec = CorridorSpec {
            corridor_id: 55,
            kind: CorridorKind::NarrowGate,
            waypoints: alloc::vec![Vec3::new(0.0, 0.0, 0.0), Vec3::new(3.0, 0.0, 0.0)],
            width_m: 0.22,
            direction: CorridorDirection::Forward,
            max_speed_m_s: 0.5,
            handoff_station_id: None,
            alternating_batch_limit: 4,
        };
        if let Ok(mut rt) = CorridorRuntime::from_spec(spec, &params) {
            rt.occupants.push(CorridorOccupant {
                node_id: 1,
                s_m: 1.50,
                speed_m_s: 0.0,
                tau_fb_s: 0.10,
            });
            rt.occupants.push(CorridorOccupant {
                node_id: 2,
                s_m: 1.36, // gap = 1.50 - 1.36 - 0.12 = 0.02 m -> barrier_h < 0!
                speed_m_s: 0.20,
                tau_fb_s: 0.10,
            });
            let obs = [
                (1, Vec3::new(1.50, 0.0, 0.0), Vec3::ZERO, 0.10),
                (
                    2,
                    Vec3::new(1.36, 0.0, 0.0),
                    Vec3::new(0.20, 0.0, 0.0),
                    0.10,
                ),
            ];
            let cmds = rt.step_following_cbf(&obs, 0.02, &params);
            let c2 = cmds.iter().find(|c| c.node_id == 2);
            assert!(c2.is_some());
            if let Some(c2) = c2 {
                assert!(c2.barrier_h_m <= 0.0);
                assert_eq!(c2.raw_cbf_cap_m_s, 0.0);
            }
        }
    }
}
