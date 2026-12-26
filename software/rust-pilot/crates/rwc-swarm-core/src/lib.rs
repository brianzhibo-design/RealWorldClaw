//! RealWorldClaw L1 deterministic swarm scheduling kernel (`rwc-swarm-core`).
//!
//! Strictly `#![no_std]` (using `alloc`), `#![forbid(unsafe_code)]`, and zero panics/unwraps
//! in production code. Implements point / line / surface scheduling primitives, cross-resource
//! deadlock detection, guaranteed-braking latency-aware velocity caps, timestamped Smith
//! prediction, anisotropic ellipsoidal ORCA/PGS avoidance with deterministic full-brake `HOLD`
//! fallback, NH-ORCA differential-drive mapping, and 3-gate anti-livelock online target swaps.

#![no_std]
#![forbid(unsafe_code)]

extern crate alloc;

pub mod avoidance;
pub mod line;
pub mod math;
pub mod point;
pub mod safety;
pub mod scheduler;
pub mod surface;
pub mod swap;
pub mod transaction;
pub mod types;

pub use avoidance::{
    diff_drive_achievable_velocity, nh_orca_map, AvoidanceConfig, AvoidanceOutput,
    AvoidanceWorkspace, DiffDriveCommand, DiffDriveParams, SolverStatus, MAX_NEIGHBORS, MAX_PLANES,
};
pub use line::{
    sanitize_shared_trajectory, ActiveFlowDir, CorridorDirection, CorridorFollowCommand,
    CorridorKind, CorridorOccupant, CorridorRuntime, CorridorSpec, LineManager, SanitizedPolyline,
    VerticalShaftLock,
};
pub use math::{
    abs_f32, abs_f64, atan2_f32, ceil_f32, clamp_f32, closest_point_on_segment, cos_f32, floor_f32,
    max_f32, min_f32, min_seg_dist2, min_sync_dist2, point_in_polygon_2d, point_segment_dist_sq,
    point_segment_dist_sq_2d, sin_f32, sqrt_f32, sqrt_f64, Vec2, Vec3,
};
pub use point::{
    orca_responsibility, resolve_single_width_conflict, OrderKey, PointManager,
    SingleWidthDecision, StaticObstacleLock, Ticket, TicketRole, TicketState, TicketTarget,
};
pub use safety::{
    brake_towards_zero, clamp_accel_cmd, effective_tau_fb_s, hand_blind_zone_margin,
    margin_corridor, margin_head_on, prediction_residual_bound, v_cap_corridor, v_cap_head_on,
    CommandRecord, SmithPrediction, SmithPredictor, SMITH_HISTORY_CAPACITY,
};
pub use scheduler::{
    GrantTicketResult, NodeCommand, NodeSelector, SwarmDiagnostics, SwarmScheduler, SwarmStepOutput,
};
pub use surface::{
    generate_feasible_slots, is_slot_unobstructed, validate_layers, validate_zone, OverflowPolicy,
    SlotAssignment, SurfaceAllocation, SurfaceManager, SurfaceZone, TrafficLayer, ZoneQuotaStatus,
    MAX_SURFACE_COORD_M,
};
pub use swap::{evaluate_and_apply_online_swaps, required_cooldown_ms, SwapConfig, SwapRecord};
pub use transaction::{
    CorridorResourceState, ExternalStagingBay, MigrationRequest, ReservationReceipt, ResourceId,
    StationResourceState, SwapPhaseStep, TransactionOutcome, TransactionPlanner, ZoneResourceState,
    ERR_INFEASIBLE_DEADLOCK,
};
pub use types::{
    CorridorId, ExclusionBinding, ExclusionShape, ExclusionZone, GeofenceBounds, HumanHandState,
    LayerId, LockId, NodeId, NodeLifecycleState, NodeMotionKind, NodeState, NodeTelemetry,
    SafetyParams, StagingBayId, StationId, SwarmError, TicketId, ZoneId,
};
