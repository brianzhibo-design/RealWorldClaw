//! Shared identifiers, kinematic state structs, exclusion shapes, and error types for `rwc-swarm-core`.

use alloc::string::String;

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

use crate::math::{clamp_f32, closest_point_on_segment, sqrt_f32, Vec3};

/// Unique node identifier (`0..=65535`).
pub type NodeId = u16;
/// Traffic layer identifier.
pub type LayerId = u16;
/// Surface scheduling zone identifier.
pub type ZoneId = u16;
/// Line scheduling corridor identifier.
pub type CorridorId = u16;
/// Point scheduling logical ticket identifier.
pub type TicketId = u32;
/// Physical static obstacle lock identifier.
pub type LockId = u32;
/// Terminal handoff / charging station identifier.
pub type StationId = u16;
/// Staging bay identifier.
pub type StagingBayId = u16;

/// Motion envelope dimensionality of a node.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum NodeMotionKind {
    /// Planar holonomic vehicle (2D XY).
    PlanarHolonomic,
    /// Planar differential-drive vehicle (2D XY + yaw, mapped via NH-ORCA).
    #[default]
    PlanarDiffDrive,
    /// 3D hovering aerial vehicle with anisotropic downwash ellipsoid `(r_xy, r_z)`.
    Hover3D,
}

/// Runtime lifecycle / safety state of a swarm node.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum NodeLifecycleState {
    /// Normal active scheduled operation.
    #[default]
    Active,
    /// Temporary full-brake hold (e.g., latency > 300 ms, PGS infeasible, or yield).
    Hold,
    /// Timed out / lost link (`> 1.0 s`): logical tickets revoked, physical occupancy frozen as `StaticObstacleLock`.
    Isolated,
    /// Emergency stop latched; zero motion commanded.
    EStopped,
}

/// Core physical and latency safety parameters used across L1 scheduling & avoidance.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SafetyParams {
    /// Physical vehicle separation diameter `d_phys` (center-to-center minimum contact distance, m).
    pub d_phys_m: f32,
    /// Horizontal per-node radius `r_xy` (m). Pair clearance uses `r_xy_i + r_xy_j`.
    pub r_xy_m: f32,
    /// Vertical calibrated downwash separation radius `r_z_cal` (m).
    /// Also enforces minimum layer spacing `Delta z >= r_z_cal`.
    pub r_z_cal_m: f32,
    /// Nominal slot spacing `d_slot` (m), giving clearance margin `Delta d = d_slot - d_phys`.
    pub d_slot_m: f32,
    /// Single-node position estimation error bound `eps_p` (m).
    pub eps_p_m: f32,
    /// Single-node velocity estimation error bound `eps_v` (m/s).
    pub eps_v_m_s: f32,
    /// Guaranteed minimum braking deceleration lower bound `a_brake_min` (m/s^2, strictly > 0).
    /// Never substituted by peak nominal acceleration.
    pub a_brake_min_m_s2: f32,
    /// Commanded acceleration cap `a_cap` (m/s^2); always clamped to `<= a_brake_min`.
    pub a_cap_m_s2: f32,
    /// Bounded worst-case unmodeled acceleration disturbance `a_dist` (m/s^2).
    pub a_dist_m_s2: f32,
    /// Maximum closed-loop latency allowed before hard `HOLD` cutoff (`0.300 s`).
    pub tau_hold_s: f32,
    /// Gateway clock offset uncertainty bound `delta_clk` (s).
    pub clk_offset_bound_s: f32,
    /// First-order actuator lag `tau_act` (s).
    pub tau_act_s: f32,
    /// Hard physical speed ceiling independent of latency (m/s).
    pub v_max_hardware_m_s: f32,
}

impl Default for SafetyParams {
    fn default() -> Self {
        Self {
            d_phys_m: 0.12,
            r_xy_m: 0.06,
            r_z_cal_m: 0.35,
            d_slot_m: 0.24,
            eps_p_m: 0.015,
            eps_v_m_s: 0.02,
            a_brake_min_m_s2: 1.5,
            a_cap_m_s2: 1.5,
            a_dist_m_s2: 0.2,
            tau_hold_s: 0.300,
            clk_offset_bound_s: 0.005,
            tau_act_s: 0.020,
            v_max_hardware_m_s: 1.0,
        }
    }
}

impl SafetyParams {
    /// Clearance margin `Delta d = max(0, d_slot - d_phys)`.
    #[inline]
    pub fn delta_d_m(&self) -> f32 {
        let d = self.d_slot_m - self.d_phys_m;
        if d > 0.0 {
            d
        } else {
            0.0
        }
    }

    /// Effective commanded acceleration cap strictly bounded by `a_brake_min`.
    #[inline]
    pub fn effective_a_cap(&self) -> f32 {
        let a_b = if self.a_brake_min_m_s2 > 0.0 {
            self.a_brake_min_m_s2
        } else {
            0.0
        };
        let a_c = if self.a_cap_m_s2 > 0.0 {
            self.a_cap_m_s2
        } else {
            0.0
        };
        if a_c < a_b {
            a_c
        } else {
            a_b
        }
    }
}

/// Telemetry observation reported by a node (with monotonic measurement timestamp).
#[derive(Debug, Clone, Copy, PartialEq, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct NodeTelemetry {
    pub node_id: NodeId,
    /// Monotonic measurement timestamp `t_meas_ms` (wraps cleanly at 49.7 days).
    pub t_meas_ms: u32,
    pub pos: Vec3,
    pub vel: Vec3,
    /// Current heading yaw in radians (used for differential-drive NH-ORCA).
    pub yaw_rad: f32,
    /// Battery voltage in millivolts.
    pub batt_mv: u16,
    /// Estimated remaining flight/drive endurance in seconds.
    pub batt_rem_s: u16,
}

/// Kinematic & scheduling snapshot of one node inside the L1 kernel.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct NodeState {
    pub node_id: NodeId,
    pub kind: NodeMotionKind,
    pub lifecycle: NodeLifecycleState,
    pub pos: Vec3,
    pub vel: Vec3,
    pub yaw_rad: f32,
    pub t_meas_ms: u32,
    /// Effective horizontal radius of this node (m).
    pub radius_xy: f32,
    /// Effective vertical downwash half-height of this node (m).
    pub radius_z: f32,
    /// Current assigned target position (either from ticket, corridor, or surface slot).
    pub goal: Vec3,
    /// Current physical zone occupancy (if inside a tracked surface zone).
    pub current_zone: Option<ZoneId>,
    /// Logical assigned destination zone (maintained independently from physical `current_zone`).
    pub target_zone: Option<ZoneId>,
    /// Current active corridor (if traversing a line corridor).
    pub current_corridor: Option<CorridorId>,
    /// Active logical ticket ID (protects node from anonymous pool swaps).
    pub active_ticket_id: Option<TicketId>,
    /// Active ticket priority (`0..=3`, 0 when unticketed).
    pub ticket_priority: u8,
    /// Ticket issue timestamp (for strict total ordering).
    pub ticket_issued_at_ms: u32,
    /// Timestamp of last anonymous pairwise swap (`ms`) for cooldown gating.
    pub last_swap_ms: u32,
    /// Last prediction residual bound `delta_pred` (m).
    pub pred_residual_m: f32,
    /// Last computed closed-loop feedback latency `tau_fb` (s).
    pub last_tau_fb_s: f32,
    /// True once at least one timestamped telemetry observation has been ingested.
    pub has_telemetry: bool,
}

impl NodeState {
    pub fn new(node_id: NodeId, kind: NodeMotionKind, pos: Vec3, params: &SafetyParams) -> Self {
        Self {
            node_id,
            kind,
            lifecycle: NodeLifecycleState::Active,
            pos,
            vel: Vec3::ZERO,
            yaw_rad: 0.0,
            t_meas_ms: 0,
            radius_xy: params.r_xy_m,
            // Per-node vertical radius is `0.5 * r_z_cal_m` so a pair sums to `r_z_cal_m`,
            // consistent with layer separation `Delta z >= r_z_cal_m`.
            radius_z: if matches!(kind, NodeMotionKind::Hover3D) {
                (params.r_z_cal_m * 0.5).max(0.05)
            } else {
                0.05
            },
            goal: pos,
            current_zone: None,
            target_zone: None,
            current_corridor: None,
            active_ticket_id: None,
            ticket_priority: 0,
            ticket_issued_at_ms: 0,
            last_swap_ms: 0,
            pred_residual_m: params.eps_p_m,
            last_tau_fb_s: 0.0,
            has_telemetry: false,
        }
    }

    #[inline]
    pub fn is_anonymous_pool_eligible(&self) -> bool {
        self.lifecycle == NodeLifecycleState::Active
            && self.active_ticket_id.is_none()
            && self.current_corridor.is_none()
    }
}

/// Axis-aligned workspace geofence box.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct GeofenceBounds {
    pub min: Vec3,
    pub max: Vec3,
}

impl Default for GeofenceBounds {
    fn default() -> Self {
        Self {
            min: Vec3::new(-5.0, -5.0, 0.0),
            max: Vec3::new(5.0, 5.0, 3.0),
        }
    }
}

/// Binding provenance of an exclusion zone (e.g. static obstacle or SO-101 arm envelope).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum ExclusionBinding {
    #[default]
    Static,
    /// Phase S0.1 conservative static cylinder enclosing the SO-101 workspace (`r=0.42m, z in [0,0.50m]`).
    So101WorkspaceCylinder,
    /// Reserved for Phase S0.2 swept 6-DOF forward-kinematics capsules.
    So101SweptFk,
}

/// Geometric shape of a hard exclusion zone.
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum ExclusionShape {
    /// Axis-aligned bounding box `[min, max]`.
    Box { min: Vec3, max: Vec3 },
    /// Vertical cylinder centered at `(center_xy, [z_min, z_max])` with radius `radius_m`.
    Cylinder {
        center_x: f32,
        center_y: f32,
        z_min: f32,
        z_max: f32,
        radius_m: f32,
    },
    /// 3D swept capsule around segment `[p0, p1]` with radius `radius_m`.
    Capsule { p0: Vec3, p1: Vec3, radius_m: f32 },
}

impl ExclusionShape {
    /// Computes `(closest_surface_point, outward_unit_normal, signed_distance)` from `p` to this shape.
    ///
    /// Positive `signed_distance` means `p` is strictly outside the shape; `<= 0` means inside.
    pub fn signed_distance_and_normal(&self, p: Vec3) -> (Vec3, Vec3, f32) {
        match *self {
            ExclusionShape::Box { min, max } => {
                let cx = clamp_f32(p.x, min.x, max.x);
                let cy = clamp_f32(p.y, min.y, max.y);
                let cz = clamp_f32(p.z, min.z, max.z);
                let closest = Vec3::new(cx, cy, cz);
                let diff = p - closest;
                let dist = diff.norm();
                if dist > 1e-6 {
                    (closest, diff.scale(1.0 / dist), dist)
                } else {
                    // Inside box: push along nearest face.
                    let dx_min = p.x - min.x;
                    let dx_max = max.x - p.x;
                    let dy_min = p.y - min.y;
                    let dy_max = max.y - p.y;
                    let dz_min = p.z - min.z;
                    let dz_max = max.z - p.z;
                    let mut best = dx_min;
                    let mut normal = Vec3::new(-1.0, 0.0, 0.0);
                    let mut surf = Vec3::new(min.x, p.y, p.z);
                    if dx_max < best {
                        best = dx_max;
                        normal = Vec3::new(1.0, 0.0, 0.0);
                        surf = Vec3::new(max.x, p.y, p.z);
                    }
                    if dy_min < best {
                        best = dy_min;
                        normal = Vec3::new(0.0, -1.0, 0.0);
                        surf = Vec3::new(p.x, min.y, p.z);
                    }
                    if dy_max < best {
                        best = dy_max;
                        normal = Vec3::new(0.0, 1.0, 0.0);
                        surf = Vec3::new(p.x, max.y, p.z);
                    }
                    if dz_min < best {
                        best = dz_min;
                        normal = Vec3::new(0.0, 0.0, -1.0);
                        surf = Vec3::new(p.x, p.y, min.z);
                    }
                    if dz_max < best {
                        best = dz_max;
                        normal = Vec3::new(0.0, 0.0, 1.0);
                        surf = Vec3::new(p.x, p.y, max.z);
                    }
                    (surf, normal, -best)
                }
            }
            ExclusionShape::Cylinder {
                center_x,
                center_y,
                z_min,
                z_max,
                radius_m,
            } => {
                let dx = p.x - center_x;
                let dy = p.y - center_y;
                let r_xy = sqrt_f32(dx * dx + dy * dy);
                let cz = clamp_f32(p.z, z_min, z_max);
                let dz = p.z - cz;
                let radial_out = r_xy - radius_m;
                let (ux, uy) = if r_xy > 1e-6 {
                    (dx / r_xy, dy / r_xy)
                } else {
                    (1.0, 0.0)
                };

                if radial_out > 0.0 && dz != 0.0 {
                    // Outside both radial wall and top/bottom cap
                    let surf = Vec3::new(center_x + ux * radius_m, center_y + uy * radius_m, cz);
                    let diff = p - surf;
                    let dist = diff.norm();
                    let n = if dist > 1e-6 {
                        diff.scale(1.0 / dist)
                    } else {
                        Vec3::new(ux, uy, 0.0)
                    };
                    (surf, n, dist)
                } else if radial_out > 0.0 {
                    // Outside lateral cylinder wall
                    let surf = Vec3::new(center_x + ux * radius_m, center_y + uy * radius_m, p.z);
                    (surf, Vec3::new(ux, uy, 0.0), radial_out)
                } else if dz != 0.0 {
                    // Above or below cylinder caps
                    let sign_z = if dz > 0.0 { 1.0 } else { -1.0 };
                    let surf = Vec3::new(p.x, p.y, cz);
                    (surf, Vec3::new(0.0, 0.0, sign_z), dz * sign_z)
                } else {
                    // Inside cylinder: pick shortest escape to lateral wall or cap
                    let pen_rad = radius_m - r_xy;
                    let pen_bot = p.z - z_min;
                    let pen_top = z_max - p.z;
                    if pen_rad <= pen_bot && pen_rad <= pen_top {
                        let surf =
                            Vec3::new(center_x + ux * radius_m, center_y + uy * radius_m, p.z);
                        (surf, Vec3::new(ux, uy, 0.0), -pen_rad)
                    } else if pen_top <= pen_bot {
                        let surf = Vec3::new(p.x, p.y, z_max);
                        (surf, Vec3::new(0.0, 0.0, 1.0), -pen_top)
                    } else {
                        let surf = Vec3::new(p.x, p.y, z_min);
                        (surf, Vec3::new(0.0, 0.0, -1.0), -pen_bot)
                    }
                }
            }
            ExclusionShape::Capsule { p0, p1, radius_m } => {
                let (_, axis_pt) = closest_point_on_segment(p, p0, p1);
                let diff = p - axis_pt;
                let dist = diff.norm();
                let normal = if dist > 1e-6 {
                    diff.scale(1.0 / dist)
                } else {
                    Vec3::new(1.0, 0.0, 0.0)
                };
                let surf = axis_pt + normal.scale(radius_m);
                (surf, normal, dist - radius_m)
            }
        }
    }

    /// Computes planar XY `(closest_surface_point, horizontal_outward_normal, signed_distance)`
    /// for 2D ground robots at altitude `p.z`, guaranteeing the escape normal NEVER pushes into `-z`.
    ///
    /// If `p.z` is strictly outside the shape's vertical extent (`z < z_min` or `z > z_max`),
    /// returns positive clearance so ground vehicles below an elevated obstacle are unaffected.
    pub fn signed_distance_and_normal_2d(&self, p: Vec3) -> (Vec3, Vec3, f32) {
        match *self {
            ExclusionShape::Cylinder {
                center_x,
                center_y,
                z_min,
                z_max,
                radius_m,
            } => {
                if p.z < z_min {
                    return (
                        Vec3::new(p.x, p.y, z_min),
                        Vec3::new(0.0, 0.0, 0.0),
                        z_min - p.z,
                    );
                }
                if p.z > z_max {
                    return (
                        Vec3::new(p.x, p.y, z_max),
                        Vec3::new(0.0, 0.0, 0.0),
                        p.z - z_max,
                    );
                }
                let dx = p.x - center_x;
                let dy = p.y - center_y;
                let r_xy = sqrt_f32(dx * dx + dy * dy);
                let (ux, uy) = if r_xy > 1e-6 {
                    (dx / r_xy, dy / r_xy)
                } else {
                    (1.0, 0.0)
                };
                let surf = Vec3::new(center_x + ux * radius_m, center_y + uy * radius_m, p.z);
                (surf, Vec3::new(ux, uy, 0.0), r_xy - radius_m)
            }
            ExclusionShape::Box { min, max } => {
                if p.z < min.z {
                    return (Vec3::new(p.x, p.y, min.z), Vec3::ZERO, min.z - p.z);
                }
                if p.z > max.z {
                    return (Vec3::new(p.x, p.y, max.z), Vec3::ZERO, p.z - max.z);
                }
                let cx = clamp_f32(p.x, min.x, max.x);
                let cy = clamp_f32(p.y, min.y, max.y);
                let closest = Vec3::new(cx, cy, p.z);
                let diff = Vec3::new(p.x - cx, p.y - cy, 0.0);
                let dist = diff.norm();
                if dist > 1e-6 {
                    (closest, diff.scale(1.0 / dist), dist)
                } else {
                    let dx_min = p.x - min.x;
                    let dx_max = max.x - p.x;
                    let dy_min = p.y - min.y;
                    let dy_max = max.y - p.y;
                    let mut best = dx_min;
                    let mut n = Vec3::new(-1.0, 0.0, 0.0);
                    let mut surf = Vec3::new(min.x, p.y, p.z);
                    if dx_max < best {
                        best = dx_max;
                        n = Vec3::new(1.0, 0.0, 0.0);
                        surf = Vec3::new(max.x, p.y, p.z);
                    }
                    if dy_min < best {
                        best = dy_min;
                        n = Vec3::new(0.0, -1.0, 0.0);
                        surf = Vec3::new(p.x, min.y, p.z);
                    }
                    if dy_max < best {
                        best = dy_max;
                        n = Vec3::new(0.0, 1.0, 0.0);
                        surf = Vec3::new(p.x, max.y, p.z);
                    }
                    (surf, n, -best)
                }
            }
            ExclusionShape::Capsule { p0, p1, radius_m } => {
                let (_, axis_pt) = closest_point_on_segment(p, p0, p1);
                let dz = crate::math::abs_f32(p.z - axis_pt.z);
                if dz > radius_m {
                    return (axis_pt, Vec3::ZERO, dz - radius_m);
                }
                let eff_r = sqrt_f32((radius_m * radius_m - dz * dz).max(0.0));
                let diff_xy = Vec3::new(p.x - axis_pt.x, p.y - axis_pt.y, 0.0);
                let dist_xy = diff_xy.norm();
                let n = if dist_xy > 1e-6 {
                    diff_xy.scale(1.0 / dist_xy)
                } else {
                    Vec3::new(1.0, 0.0, 0.0)
                };
                let surf = Vec3::new(axis_pt.x, axis_pt.y, p.z) + n.scale(eff_r);
                (surf, n, dist_xy - eff_r)
            }
        }
    }

    /// Validates that all geometric coordinates are finite, bounded within `[-10_000, 10_000]`,
    /// and dimensions are strictly valid (`radius > 0`, `min <= max`).
    pub fn validate(&self) -> Result<(), SwarmError> {
        const MAX_COORD: f32 = 10_000.0;
        let check_coord = |v: f32| v.is_finite() && crate::math::abs_f32(v) <= MAX_COORD;
        match *self {
            ExclusionShape::Box { min, max } => {
                if !check_coord(min.x)
                    || !check_coord(min.y)
                    || !check_coord(min.z)
                    || !check_coord(max.x)
                    || !check_coord(max.y)
                    || !check_coord(max.z)
                    || min.x > max.x
                    || min.y > max.y
                    || min.z > max.z
                {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("invalid exclusion box bounds"),
                    });
                }
            }
            ExclusionShape::Cylinder {
                center_x,
                center_y,
                z_min,
                z_max,
                radius_m,
            } => {
                if !check_coord(center_x)
                    || !check_coord(center_y)
                    || !check_coord(z_min)
                    || !check_coord(z_max)
                    || !radius_m.is_finite()
                    || radius_m <= 0.0
                    || radius_m > MAX_COORD
                    || z_min > z_max
                {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("invalid exclusion cylinder geometry"),
                    });
                }
            }
            ExclusionShape::Capsule { p0, p1, radius_m } => {
                if !check_coord(p0.x)
                    || !check_coord(p0.y)
                    || !check_coord(p0.z)
                    || !check_coord(p1.x)
                    || !check_coord(p1.y)
                    || !check_coord(p1.z)
                    || !radius_m.is_finite()
                    || radius_m <= 0.0
                    || radius_m > MAX_COORD
                {
                    return Err(SwarmError::OperationBlocked {
                        reason: String::from("invalid exclusion capsule geometry"),
                    });
                }
            }
        }
        Ok(())
    }
}

/// Hard exclusion zone (static structure or heterogeneous robotic arm envelope).
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct ExclusionZone {
    pub zone_id: String,
    pub shape: ExclusionShape,
    pub binding: ExclusionBinding,
    pub created_at_ms: u32,
    /// `0` means permanent (never expires); otherwise expires after `ttl_ms`.
    pub ttl_ms: u32,
    /// Protected safety envelope (e.g. human/L3-mounted SO-101 arm); non-trusted AI callers
    /// cannot shrink, move, downgrade, shorten TTL, or overwrite this zone.
    #[cfg_attr(feature = "serde", serde(default))]
    pub protected: bool,
}

impl ExclusionZone {
    /// Conservative S0.1 SO-101 static workspace cylinder (`r = 0.42 m, z in [0, 0.50 m]`).
    pub fn so101_default_cylinder(
        zone_id: String,
        base_x: f32,
        base_y: f32,
        now_ms: u32,
        ttl_ms: u32,
    ) -> Self {
        Self {
            zone_id,
            shape: ExclusionShape::Cylinder {
                center_x: base_x,
                center_y: base_y,
                z_min: 0.0,
                z_max: 0.50,
                radius_m: 0.42,
            },
            binding: ExclusionBinding::So101WorkspaceCylinder,
            created_at_ms: now_ms,
            ttl_ms,
            protected: true,
        }
    }

    #[inline]
    pub fn is_protected(&self) -> bool {
        self.protected
            || matches!(
                self.binding,
                ExclusionBinding::So101WorkspaceCylinder | ExclusionBinding::So101SweptFk
            )
    }

    #[inline]
    pub fn is_active(&self, now_ms: u32) -> bool {
        if self.ttl_ms == 0 {
            return true;
        }
        now_ms.wrapping_sub(self.created_at_ms) < self.ttl_ms
    }
}

/// External unpredicted human hand obstacle (blind-zone inflated by `v_hand_max * tau_fb`).
#[derive(Debug, Clone, Copy, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct HumanHandState {
    pub pos: Vec3,
    pub vel: Vec3,
    pub radius_m: f32,
    /// Worst-case unpredicted human hand speed bound `v_hand_max` (m/s).
    pub v_hand_max_m_s: f32,
    pub active: bool,
}

impl Default for HumanHandState {
    fn default() -> Self {
        Self {
            pos: Vec3::ZERO,
            vel: Vec3::ZERO,
            radius_m: 0.08,
            v_hand_max_m_s: 1.5,
            active: false,
        }
    }
}

/// Unified L1 scheduler error type.
#[derive(Debug, Clone, PartialEq)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub enum SwarmError {
    /// Layer vertical spacing violated `Delta z >= r_z_cal`.
    LayerSeparationViolation {
        layer_a: LayerId,
        layer_b: LayerId,
        delta_z: f32,
        required_rz_cal: f32,
    },
    /// Invalid zone parameters (polygon < 3 vertices, staging > max_capacity, unknown layer).
    InvalidSurfaceZone { zone_id: ZoneId, reason: String },
    /// Invalid or self-intersecting corridor geometry.
    InvalidCorridor {
        corridor_id: CorridorId,
        reason: String,
    },
    /// Cross-resource transaction detected wait-for cycle with no staging or parallel bypass.
    InfeasibleDeadlock {
        code: String,
        cycle_nodes: alloc::vec::Vec<NodeId>,
        bottleneck_zones: alloc::vec::Vec<ZoneId>,
        bottleneck_corridors: alloc::vec::Vec<CorridorId>,
        suggestion: String,
    },
    /// Requested resource or node does not exist.
    NotFound { entity: String },
    /// Operation refused because node is isolated or system is E-stopped.
    OperationBlocked { reason: String },
}
