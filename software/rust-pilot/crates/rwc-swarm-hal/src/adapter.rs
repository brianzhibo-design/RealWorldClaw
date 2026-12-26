//! L2 embodiment-agnostic Hardware Abstraction Layer (`EmbodimentAdapter`), capability contracts,
//! calibration status gates (`CalibrationStatus`, `SwarmRunMode`), and conservative `SO-101`
//! workspace cylinder avoidance adapter.

use rwc_swarm_core::{
    ExclusionBinding, ExclusionShape, ExclusionZone, NodeCommand, NodeId, NodeMotionKind,
    NodeTelemetry, SafetyParams, StationId, Vec3,
};
use serde::{Deserialize, Serialize};

use crate::error::HalError;
use crate::wire::DownlinkBroadcastFrame;

/// Maximum fleet size permitted in `CalibrationRigMode` (strictly `<= 2` nodes).
pub const CALIBRATION_RIG_MAX_NODES: u8 = 2;
/// Hard ceiling on `CalibrationRigMode` deadman timeout (ms).
pub const CALIBRATION_RIG_MAX_DEADMAN_MS: u16 = 500;
/// Conservative Phase S0.1 SO-101 static workspace exclusion cylinder radius (m).
pub const SO101_WORKSPACE_RADIUS_M: f32 = 0.42;
/// Conservative Phase S0.1 SO-101 static workspace exclusion cylinder bottom Z (m).
pub const SO101_WORKSPACE_Z_MIN_M: f32 = 0.0;
/// Conservative Phase S0.1 SO-101 static workspace exclusion cylinder top Z (m).
pub const SO101_WORKSPACE_Z_MAX_M: f32 = 0.50;

/// Empirical provenance of aerodynamic / downwash & dynamics parameters for a physical embodiment.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum CalibrationStatus {
    /// Simulation-only / uncalibrated parameters; blocked from 3D multi-node `HardwareArmed`.
    SimOnlyUnverified,
    /// Literature baseline values; still blocked from 3D multi-node `HardwareArmed` until bench-measured.
    LiteratureBaseline { citation: String },
    /// Empirically measured on a controlled 2-node calibration rig with signed parameters.
    BenchMeasured { date: String, max_v_rel_m_s: f32 },
}

impl CalibrationStatus {
    pub fn literature(citation: impl Into<String>) -> Self {
        Self::LiteratureBaseline {
            citation: citation.into(),
        }
    }

    pub fn bench_measured(date: impl Into<String>, max_v_rel_m_s: f32) -> Self {
        Self::BenchMeasured {
            date: date.into(),
            max_v_rel_m_s,
        }
    }

    #[inline]
    pub const fn is_bench_measured(&self) -> bool {
        matches!(self, Self::BenchMeasured { .. })
    }
}

/// Execution / safety arming mode governing fleet size, calibration requirements, and deadman switches.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum SwarmRunMode {
    /// Offline software simulation only; never actuates physical hardware.
    #[default]
    SimOnly,
    /// Dedicated controlled mode for 2-node vertical downwash calibration:
    /// hard-capped to `<= 2` nodes and continuous human deadman switch keepalive.
    /// Resolves the S2 calibration self-lock paradox without lowering `HardwareArmed` gates.
    CalibrationRigMode {
        max_nodes: u8,
        deadman_timeout_ms: u16,
    },
    /// Physical multi-node hardware operation; strictly requires `BenchMeasured` for 3D multi-node fleets.
    HardwareArmed,
}

/// Complete physical & link capability envelope declared by an [`EmbodimentAdapter`].
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CapabilityEnvelope {
    pub embodiment_name: String,
    pub motion_kind: NodeMotionKind,
    pub is_simulation: bool,
    pub max_fleet_size: u16,
    pub d_phys_m: f32,
    pub r_xy_m: f32,
    pub r_z_cal_m: f32,
    pub d_slot_m: f32,
    pub eps_p_m: f32,
    pub eps_v_m_s: f32,
    pub a_brake_min_m_s2: f32,
    pub a_max_m_s2: f32,
    pub a_dist_m_s2: f32,
    pub v_max_m_s: f32,
    pub tau_act_s: f32,
    pub clk_offset_bound_s: f32,
    pub downwash_cal: CalibrationStatus,
    pub supports_broadcast_32b: bool,
    pub supports_crtp_28b: bool,
    pub onboard_watchdog_hold_ms: u32,
    pub onboard_watchdog_stop_ms: u32,
}

impl CapabilityEnvelope {
    /// Default 2D planar differential-drive simulation envelope (e.g., S0.1 Bench 1 / Bench 3).
    pub fn sim_2d_diff_drive(max_fleet_size: u16) -> Self {
        Self {
            embodiment_name: "sim-2d-diff-drive".to_owned(),
            motion_kind: NodeMotionKind::PlanarDiffDrive,
            is_simulation: true,
            max_fleet_size,
            d_phys_m: 0.12,
            r_xy_m: 0.06,
            r_z_cal_m: 0.35,
            d_slot_m: 0.24,
            eps_p_m: 0.015,
            eps_v_m_s: 0.02,
            a_brake_min_m_s2: 1.5,
            a_max_m_s2: 2.0,
            a_dist_m_s2: 0.2,
            v_max_m_s: 0.80,
            tau_act_s: 0.020,
            clk_offset_bound_s: 0.005,
            downwash_cal: CalibrationStatus::SimOnlyUnverified,
            supports_broadcast_32b: true,
            supports_crtp_28b: true,
            onboard_watchdog_hold_ms: 300,
            onboard_watchdog_stop_ms: 1000,
        }
    }

    /// Default 3D hover simulation envelope (e.g., S0.1 Bench 2 multi-layer & vertical shaft).
    pub fn sim_3d_hover(max_fleet_size: u16) -> Self {
        Self {
            embodiment_name: "sim-3d-hover".to_owned(),
            motion_kind: NodeMotionKind::Hover3D,
            is_simulation: true,
            max_fleet_size,
            d_phys_m: 0.12,
            r_xy_m: 0.06,
            r_z_cal_m: 0.35,
            d_slot_m: 0.28,
            eps_p_m: 0.015,
            eps_v_m_s: 0.02,
            a_brake_min_m_s2: 1.5,
            a_max_m_s2: 3.0,
            a_dist_m_s2: 0.2,
            v_max_m_s: 0.80,
            tau_act_s: 0.025,
            clk_offset_bound_s: 0.005,
            downwash_cal: CalibrationStatus::SimOnlyUnverified,
            supports_broadcast_32b: true,
            supports_crtp_28b: true,
            onboard_watchdog_hold_ms: 300,
            onboard_watchdog_stop_ms: 1000,
        }
    }

    /// Physical 3D Crazyflie-class envelope prior to bench downwash calibration (blocked from `HardwareArmed` >= 2 nodes).
    pub fn crazyflie_3d_uncalibrated() -> Self {
        Self {
            embodiment_name: "crazyflie-2.1-crtp".to_owned(),
            motion_kind: NodeMotionKind::Hover3D,
            is_simulation: false,
            max_fleet_size: 16,
            d_phys_m: 0.10,
            r_xy_m: 0.06,
            r_z_cal_m: 0.35,
            d_slot_m: 0.26,
            eps_p_m: 0.015,
            eps_v_m_s: 0.02,
            a_brake_min_m_s2: 1.5,
            a_max_m_s2: 3.5,
            a_dist_m_s2: 0.2,
            v_max_m_s: 0.60,
            tau_act_s: 0.028,
            clk_offset_bound_s: 0.005,
            downwash_cal: CalibrationStatus::literature("Crazyswarm2/Preiss-2017"),
            supports_broadcast_32b: false,
            supports_crtp_28b: true,
            onboard_watchdog_hold_ms: 300,
            onboard_watchdog_stop_ms: 1000,
        }
    }

    /// Converts this hardware capability envelope into L1 [`SafetyParams`].
    pub fn to_safety_params(&self) -> SafetyParams {
        SafetyParams {
            d_phys_m: self.d_phys_m,
            r_xy_m: self.r_xy_m,
            r_z_cal_m: self.r_z_cal_m,
            d_slot_m: self.d_slot_m,
            eps_p_m: self.eps_p_m,
            eps_v_m_s: self.eps_v_m_s,
            a_brake_min_m_s2: self.a_brake_min_m_s2,
            a_cap_m_s2: self.a_brake_min_m_s2.min(self.a_max_m_s2),
            a_dist_m_s2: self.a_dist_m_s2,
            tau_hold_s: (self.onboard_watchdog_hold_ms as f32) * 1e-3,
            clk_offset_bound_s: self.clk_offset_bound_s,
            tau_act_s: self.tau_act_s,
            v_max_hardware_m_s: self.v_max_m_s,
        }
    }

    /// Validates whether `mode` is legally authorized to operate `node_count` nodes on this embodiment.
    ///
    /// Hard safety gates enforced:
    /// 1. `SimOnly` rejects physical hardware actuation (`!is_simulation`).
    /// 2. `HardwareArmed` for 3D multi-node fleets (`Hover3D` with `node_count >= 2`) HARD-REJECTS
    ///    unless `downwash_cal` is `CalibrationStatus::BenchMeasured`.
    /// 3. `CalibrationRigMode` HARD-CAPS `max_nodes <= 2`, `node_count <= 2`,
    ///    `1 <= deadman_timeout_ms <= 500`, and requires an active, non-expired deadman switch!
    pub fn validate_run_mode(
        &self,
        mode: SwarmRunMode,
        node_count: usize,
        deadman_held: bool,
        deadman_age_ms: u32,
    ) -> Result<(), HalError> {
        if node_count > usize::from(self.max_fleet_size) {
            return Err(HalError::CalibrationGateBlocked {
                reason: format!(
                    "node_count {node_count} exceeds embodiment max_fleet_size {}",
                    self.max_fleet_size
                ),
            });
        }

        match mode {
            SwarmRunMode::SimOnly => {
                if !self.is_simulation {
                    return Err(HalError::CalibrationGateBlocked {
                        reason: format!(
                            "physical embodiment '{}' cannot actuate in SimOnly mode",
                            self.embodiment_name
                        ),
                    });
                }
                Ok(())
            }
            SwarmRunMode::CalibrationRigMode {
                max_nodes,
                deadman_timeout_ms,
            } => {
                if max_nodes == 0 || max_nodes > CALIBRATION_RIG_MAX_NODES {
                    return Err(HalError::CalibrationRigViolation {
                        reason: format!(
                            "CalibrationRigMode max_nodes={max_nodes} violates hard cap 1..={CALIBRATION_RIG_MAX_NODES}"
                        ),
                    });
                }
                if node_count > usize::from(max_nodes)
                    || node_count > usize::from(CALIBRATION_RIG_MAX_NODES)
                {
                    return Err(HalError::CalibrationRigViolation {
                        reason: format!(
                            "CalibrationRigMode active node_count={node_count} exceeds allowed limit {max_nodes} (hard max {CALIBRATION_RIG_MAX_NODES})"
                        ),
                    });
                }
                if deadman_timeout_ms == 0 || deadman_timeout_ms > CALIBRATION_RIG_MAX_DEADMAN_MS {
                    return Err(HalError::CalibrationRigViolation {
                        reason: format!(
                            "CalibrationRigMode deadman_timeout_ms={deadman_timeout_ms} must be in 1..={CALIBRATION_RIG_MAX_DEADMAN_MS}"
                        ),
                    });
                }
                if !deadman_held || deadman_age_ms > u32::from(deadman_timeout_ms) {
                    return Err(HalError::DeadmanTimeout {
                        elapsed_ms: deadman_age_ms,
                        timeout_ms: deadman_timeout_ms,
                    });
                }
                Ok(())
            }
            SwarmRunMode::HardwareArmed => {
                if self.motion_kind == NodeMotionKind::Hover3D
                    && node_count >= 2
                    && !self.downwash_cal.is_bench_measured()
                {
                    return Err(HalError::CalibrationGateBlocked {
                        reason: format!(
                            "3D multi-node HardwareArmed ({node_count} nodes on '{}') strictly requires CalibrationStatus::BenchMeasured (got {:?}); use CalibrationRigMode (<=2 nodes + deadman) to run bench calibration first",
                            self.embodiment_name, self.downwash_cal
                        ),
                    });
                }
                Ok(())
            }
        }
    }
}

/// Hardware-agnostic L2 swarm embodiment adapter trait.
///
/// Implemented by `SimPhysicsAdapter` (Phase S0.1), and future `ToioBleAdapter`,
/// `EspNow2dAdapter`, `Crtp3dAdapter`, and `Px4MavlinkAdapter` (Phase S1–S2).
pub trait EmbodimentAdapter {
    /// Human-readable adapter identifier.
    fn name(&self) -> &str;
    /// Physical and communication capability envelope.
    fn capabilities(&self) -> &CapabilityEnvelope;
    /// Registered node IDs managed by this adapter.
    fn node_ids(&self) -> Vec<NodeId>;
    /// Polls latest available timestamped telemetry from the embodiment (including realistic delay).
    fn poll_telemetry(&mut self, now_ms: u32) -> Result<Vec<NodeTelemetry>, HalError>;
    /// Dispatches per-node safe velocity / diff-drive commands from L1+L3.
    fn send_commands(&mut self, cmds: &[NodeCommand], now_ms: u32) -> Result<(), HalError>;
    /// Dispatches the 32 B global downlink broadcast frame (or 28 B CRTP payload).
    fn send_broadcast(&mut self, frame: &DownlinkBroadcastFrame) -> Result<(), HalError>;
    /// Immediately cuts actuation and broadcasts emergency stop to the embodiment.
    fn emergency_stop(&mut self, reason: &str, now_ms: u32) -> Result<(), HalError>;
    /// Advances simulated world physics by `dt_s` (no-op for real physical hardware).
    fn step_world(&mut self, dt_s: f32) -> Result<(), HalError>;
}

/// Conservative Phase S0.1 heterogeneous robotic-arm exclusion adapter for `SO-101`.
///
/// Encloses the entire 6-DOF SO-101 workspace inside a hard static cylinder
/// (`r = 0.42 m`, `z ∈ [0.0, 0.50 m]`), paired with an external edge handoff station so mobile
/// swarm units never enter the unmodeled arm reach prior to Phase S0.2 swept FK capsules.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct So101ExclusionAdapter {
    pub zone_id: String,
    pub base_x_m: f32,
    pub base_y_m: f32,
    pub radius_m: f32,
    pub z_min_m: f32,
    pub z_max_m: f32,
    pub handoff_station_id: StationId,
    pub handoff_station_pos: Vec3,
}

impl So101ExclusionAdapter {
    /// Creates a conservative SO-101 cylinder at `(base_x_m, base_y_m)` with default
    /// `r = 0.42 m, z ∈ [0.0, 0.50 m]` and a safe perimeter handoff station `0.16 m` outside the wall.
    pub fn new(zone_id: impl Into<String>, base_x_m: f32, base_y_m: f32) -> Self {
        let radius_m = SO101_WORKSPACE_RADIUS_M;
        Self {
            zone_id: zone_id.into(),
            base_x_m,
            base_y_m,
            radius_m,
            z_min_m: SO101_WORKSPACE_Z_MIN_M,
            z_max_m: SO101_WORKSPACE_Z_MAX_M,
            handoff_station_id: 901,
            handoff_station_pos: Vec3::new(base_x_m + radius_m + 0.16, base_y_m, 0.0),
        }
    }

    /// Emits the corresponding protected L1 [`ExclusionZone`] (`ExclusionBinding::So101WorkspaceCylinder`,
    /// `protected: true`).
    pub fn to_exclusion_zone(&self, now_ms: u32, ttl_ms: u32) -> ExclusionZone {
        ExclusionZone {
            zone_id: self.zone_id.clone(),
            shape: ExclusionShape::Cylinder {
                center_x: self.base_x_m,
                center_y: self.base_y_m,
                z_min: self.z_min_m,
                z_max: self.z_max_m,
                radius_m: self.radius_m,
            },
            binding: ExclusionBinding::So101WorkspaceCylinder,
            created_at_ms: now_ms,
            ttl_ms,
            protected: true,
        }
    }

    /// Computes signed clearance (meters) from a node sphere of radius `node_r_xy` to the SO-101 cylinder.
    /// Uses pure 2D horizontal cylinder distance when `z_min <= pos.z <= z_max` so planar nodes
    /// resting at `z = z_min = 0.0` never see a downward cap normal.
    pub fn clearance_m(&self, pos: Vec3, node_r_xy: f32) -> f32 {
        let shape = ExclusionShape::Cylinder {
            center_x: self.base_x_m,
            center_y: self.base_y_m,
            z_min: self.z_min_m,
            z_max: self.z_max_m,
            radius_m: self.radius_m,
        };
        let (_, _, signed_dist) = if pos.z >= self.z_min_m && pos.z <= self.z_max_m {
            shape.signed_distance_and_normal_2d(pos)
        } else {
            shape.signed_distance_and_normal(pos)
        };
        signed_dist - node_r_xy
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hardware_armed_3d_multi_node_rejects_uncalibrated_and_literature_baseline() {
        let mut cf = CapabilityEnvelope::crazyflie_3d_uncalibrated();
        // LiteratureBaseline with 2+ nodes -> HARD REJECT
        assert!(matches!(
            cf.validate_run_mode(SwarmRunMode::HardwareArmed, 2, false, 0),
            Err(HalError::CalibrationGateBlocked { .. })
        ));
        // SimOnlyUnverified with 3 nodes -> HARD REJECT
        cf.downwash_cal = CalibrationStatus::SimOnlyUnverified;
        assert!(matches!(
            cf.validate_run_mode(SwarmRunMode::HardwareArmed, 3, false, 0),
            Err(HalError::CalibrationGateBlocked { .. })
        ));
        // Single node HardwareArmed does not have inter-vehicle downwash -> allowed
        assert!(cf
            .validate_run_mode(SwarmRunMode::HardwareArmed, 1, false, 0)
            .is_ok());
        // Once BenchMeasured -> 3D multi-node HardwareArmed is unlocked!
        cf.downwash_cal = CalibrationStatus::bench_measured("2026-12-27", 0.45);
        assert!(cf
            .validate_run_mode(SwarmRunMode::HardwareArmed, 8, false, 0)
            .is_ok());
    }

    #[test]
    fn calibration_rig_mode_enforces_2_node_cap_and_deadman_timeout() {
        let cf = CapabilityEnvelope::crazyflie_3d_uncalibrated();
        let valid_rig = SwarmRunMode::CalibrationRigMode {
            max_nodes: 2,
            deadman_timeout_ms: 250,
        };
        // 2 nodes with fresh held deadman -> ALLOWED even without BenchMeasured (solves S2 paradox)
        assert!(cf.validate_run_mode(valid_rig, 2, true, 120).is_ok());

        // > 2 nodes -> HARD REJECT
        assert!(matches!(
            cf.validate_run_mode(valid_rig, 3, true, 50),
            Err(HalError::CalibrationRigViolation { .. })
        ));
        // max_nodes > 2 -> HARD REJECT
        assert!(matches!(
            cf.validate_run_mode(
                SwarmRunMode::CalibrationRigMode {
                    max_nodes: 3,
                    deadman_timeout_ms: 250,
                },
                2,
                true,
                50
            ),
            Err(HalError::CalibrationRigViolation { .. })
        ));
        // Deadman released -> DeadmanTimeout!
        assert!(matches!(
            cf.validate_run_mode(valid_rig, 2, false, 10),
            Err(HalError::DeadmanTimeout { .. })
        ));
        // Deadman expired -> DeadmanTimeout!
        assert!(matches!(
            cf.validate_run_mode(valid_rig, 2, true, 251),
            Err(HalError::DeadmanTimeout {
                elapsed_ms: 251,
                timeout_ms: 250
            })
        ));
    }

    #[test]
    fn so101_exclusion_adapter_enforces_exact_cylinder_envelope() {
        let arm = So101ExclusionAdapter::new("so101-main", 0.0, 0.0);
        assert!((arm.radius_m - 0.42).abs() < 1e-6);
        assert!((arm.z_min_m - 0.0).abs() < 1e-6);
        assert!((arm.z_max_m - 0.50).abs() < 1e-6);
        assert!(arm.to_exclusion_zone(0, 0).protected);
        // Inside cylinder (including z = z_min = 0.0) -> negative clearance
        assert!(arm.clearance_m(Vec3::new(0.20, 0.0, 0.25), 0.06) < 0.0);
        assert!(arm.clearance_m(Vec3::new(0.20, 0.0, 0.0), 0.06) < 0.0);
        // Outside cylinder -> positive clearance
        assert!(arm.clearance_m(Vec3::new(0.55, 0.0, 0.25), 0.06) > 0.0);
        // Handoff station must be strictly outside cylinder + node radius
        assert!(arm.clearance_m(arm.handoff_station_pos, 0.06) > 0.05);
    }
}
