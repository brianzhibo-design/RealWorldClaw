//! Unitree-inspired [`SafetyRamp`] (`ZeroTorque -> DampedHold -> Active -> DampedHold ->
//! SmoothDisarm -> ZeroTorque`, with O(1) `EmergencyStop` from any state) plus the unified
//! `--sim-safety-bench` offline verifier.
//!
//! Guarantees zero snapback jump on `DampedHold -> Active` by synchronizing `synced_target_deg`
//! to the current fresh measured joint angles before re-enabling active motion.
//!
//! Strictly `#![forbid(unsafe_code)]`.

#![forbid(unsafe_code)]

use std::fmt;

use serde::{Deserialize, Serialize};

use crate::lease::{ControlLease, ControlSource, LeaseError};
use crate::loop_ctrl::{Controller, DEFAULT_HZ};
use crate::safety::SafetyLimits;
use crate::sim::SimTransport;
use crate::state::ControlCommand;
use crate::terminations::{
    evaluate_terminations, termination_bits, TerminationInput, TerminationLimits,
    TerminationSeverity, TopologyLock,
};

pub const DAMPED_HOLD_MAX_SPEED_DEG_S: f64 = 12.0;
pub const DAMPED_HOLD_TORQUE_SCALE: f64 = 0.5;
pub const ACTIVE_MAX_SPEED_DEG_S: f64 = 90.0;

/// Formal low-level actuator ramp state.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SafetyRampState {
    #[default]
    ZeroTorque,
    DampedHold,
    Active,
    SmoothDisarm,
    EmergencyStop,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RampError {
    IllegalTransition {
        from: SafetyRampState,
        to: SafetyRampState,
    },
    MissingFreshMeasurements,
    NonFiniteMeasurements,
    OperatorConfirmRequired,
}

impl fmt::Display for RampError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::IllegalTransition { from, to } => {
                write!(f, "illegal safety ramp transition {from:?} -> {to:?}")
            }
            Self::MissingFreshMeasurements => {
                f.write_str("cannot enter DampedHold/Active without fresh measured joint positions")
            }
            Self::NonFiniteMeasurements => {
                f.write_str("cannot synchronize target to non-finite joint measurements")
            }
            Self::OperatorConfirmRequired => {
                f.write_str("clearing EmergencyStop requires explicit operator confirmation")
            }
        }
    }
}

impl std::error::Error for RampError {}

/// Formal low-level safety ramp machine enforcing `ZeroTorque -> DampedHold -> Active` target sync
/// and soft-fault damped fallback before disarming.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SafetyRamp {
    state: SafetyRampState,
    /// Synchronized 10-DOF dual-arm target `[left s1..s5, right s1..s5]` latched from measured joints.
    synced_target_deg: Option<[f64; 10]>,
    torque_scale: f64,
    speed_cap_deg_s: f64,
    last_transition_ms: u64,
    last_reason: String,
    soft_fault_entries: u64,
    estop_count: u64,
}

impl Default for SafetyRamp {
    fn default() -> Self {
        Self::new()
    }
}

impl SafetyRamp {
    pub fn new() -> Self {
        Self {
            state: SafetyRampState::ZeroTorque,
            synced_target_deg: None,
            torque_scale: 0.0,
            speed_cap_deg_s: 0.0,
            last_transition_ms: 0,
            last_reason: "init".to_owned(),
            soft_fault_entries: 0,
            estop_count: 0,
        }
    }

    pub const fn state(&self) -> SafetyRampState {
        self.state
    }

    pub const fn synced_target_deg(&self) -> Option<[f64; 10]> {
        self.synced_target_deg
    }

    pub const fn torque_scale(&self) -> f64 {
        self.torque_scale
    }

    pub const fn speed_cap_deg_s(&self) -> f64 {
        self.speed_cap_deg_s
    }

    pub fn last_reason(&self) -> &str {
        &self.last_reason
    }

    pub const fn soft_fault_entries(&self) -> u64 {
        self.soft_fault_entries
    }

    pub const fn estop_count(&self) -> u64 {
        self.estop_count
    }

    fn validate_measured(measured: Option<[f64; 10]>) -> Result<[f64; 10], RampError> {
        let Some(q) = measured else {
            return Err(RampError::MissingFreshMeasurements);
        };
        if !q.iter().all(|v| v.is_finite()) {
            return Err(RampError::NonFiniteMeasurements);
        }
        Ok(q)
    }

    /// `ZeroTorque -> DampedHold`: latch measured pose with soft torque & low speed cap.
    pub fn enter_damped_hold(
        &mut self,
        measured_q_deg: Option<[f64; 10]>,
        now_ms: u64,
        reason: &str,
    ) -> Result<(), RampError> {
        if !matches!(
            self.state,
            SafetyRampState::ZeroTorque | SafetyRampState::Active | SafetyRampState::DampedHold
        ) {
            return Err(RampError::IllegalTransition {
                from: self.state,
                to: SafetyRampState::DampedHold,
            });
        }
        let q = Self::validate_measured(measured_q_deg)?;
        if self.state == SafetyRampState::Active {
            self.soft_fault_entries = self.soft_fault_entries.saturating_add(1);
        }
        self.state = SafetyRampState::DampedHold;
        self.synced_target_deg = Some(q);
        self.torque_scale = DAMPED_HOLD_TORQUE_SCALE;
        self.speed_cap_deg_s = DAMPED_HOLD_MAX_SPEED_DEG_S;
        self.last_transition_ms = now_ms;
        self.last_reason = reason.to_owned();
        Ok(())
    }

    /// `DampedHold -> Active`: MUST come from `DampedHold` and explicitly re-syncs command target
    /// to current fresh measured joints so stale targets can never snapback.
    pub fn activate(
        &mut self,
        measured_q_deg: Option<[f64; 10]>,
        now_ms: u64,
    ) -> Result<[f64; 10], RampError> {
        if self.state != SafetyRampState::DampedHold {
            return Err(RampError::IllegalTransition {
                from: self.state,
                to: SafetyRampState::Active,
            });
        }
        let q = Self::validate_measured(measured_q_deg)?;
        self.state = SafetyRampState::Active;
        self.synced_target_deg = Some(q);
        self.torque_scale = 1.0;
        self.speed_cap_deg_s = ACTIVE_MAX_SPEED_DEG_S;
        self.last_transition_ms = now_ms;
        self.last_reason = "active_target_synced".to_owned();
        Ok(q)
    }

    /// `Active -> DampedHold` on soft fault or lease expiry: freezes current pose safely.
    pub fn on_soft_fault(
        &mut self,
        measured_q_deg: Option<[f64; 10]>,
        now_ms: u64,
        reason: &str,
    ) -> Result<(), RampError> {
        if self.state != SafetyRampState::Active {
            return Err(RampError::IllegalTransition {
                from: self.state,
                to: SafetyRampState::DampedHold,
            });
        }
        self.enter_damped_hold(measured_q_deg, now_ms, reason)
    }

    /// `DampedHold -> SmoothDisarm`: hand off to controlled slow park (`DisarmSmoothly`).
    pub fn begin_smooth_disarm(&mut self, now_ms: u64) -> Result<(), RampError> {
        if self.state != SafetyRampState::DampedHold {
            return Err(RampError::IllegalTransition {
                from: self.state,
                to: SafetyRampState::SmoothDisarm,
            });
        }
        self.state = SafetyRampState::SmoothDisarm;
        self.torque_scale = DAMPED_HOLD_TORQUE_SCALE;
        self.speed_cap_deg_s = DAMPED_HOLD_MAX_SPEED_DEG_S;
        self.last_transition_ms = now_ms;
        self.last_reason = "smooth_disarm".to_owned();
        Ok(())
    }

    /// `SmoothDisarm -> ZeroTorque`: complete safe shutdown and release torque.
    pub fn complete_disarm(&mut self, now_ms: u64) -> Result<(), RampError> {
        if self.state != SafetyRampState::SmoothDisarm {
            return Err(RampError::IllegalTransition {
                from: self.state,
                to: SafetyRampState::ZeroTorque,
            });
        }
        self.state = SafetyRampState::ZeroTorque;
        self.synced_target_deg = None;
        self.torque_scale = 0.0;
        self.speed_cap_deg_s = 0.0;
        self.last_transition_ms = now_ms;
        self.last_reason = "disarmed_zero_torque".to_owned();
        Ok(())
    }

    /// O(1) immediate `EmergencyStop` transition valid from ANY state (clears target, cuts torque).
    pub fn on_estop(&mut self, now_ms: u64, reason: &str) {
        self.state = SafetyRampState::EmergencyStop;
        self.synced_target_deg = None;
        self.torque_scale = 0.0;
        self.speed_cap_deg_s = 0.0;
        self.last_transition_ms = now_ms;
        self.last_reason = reason.to_owned();
        self.estop_count = self.estop_count.saturating_add(1);
    }

    /// `EmergencyStop -> ZeroTorque`: requires explicit operator confirmation and ALWAYS lands in
    /// `ZeroTorque` (never skips `DampedHold`).
    pub fn clear_estop(&mut self, operator_confirmed: bool, now_ms: u64) -> Result<(), RampError> {
        if self.state != SafetyRampState::EmergencyStop {
            return Err(RampError::IllegalTransition {
                from: self.state,
                to: SafetyRampState::ZeroTorque,
            });
        }
        if !operator_confirmed {
            return Err(RampError::OperatorConfirmRequired);
        }
        self.state = SafetyRampState::ZeroTorque;
        self.synced_target_deg = None;
        self.torque_scale = 0.0;
        self.speed_cap_deg_s = 0.0;
        self.last_transition_ms = now_ms;
        self.last_reason = "estop_cleared_to_zero_torque".to_owned();
        Ok(())
    }
}

/// Offline verification summary returned by [`run_sim_safety_bench`] (`--sim-safety-bench`).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SimSafetyBenchReport {
    pub mode: String,
    pub success: bool,
    pub lease_split_brain_denied: bool,
    pub lease_human_preempt_ok: bool,
    pub lease_estop_revoked_ok: bool,
    pub lease_ttl_expiry_ok: bool,
    pub term_nominal_ok: bool,
    pub term_bad_orientation_6deg_hard_stop: bool,
    pub term_lost_connection_200ms_soft_hold: bool,
    pub term_joint_over_limit_hard_stop: bool,
    pub term_battery_soft_and_critical_ok: bool,
    pub term_bus_current_15a_25a_ok: bool,
    pub term_topology_hotswap_lockout_port: Option<u8>,
    pub term_topology_ack_clears_lockout: bool,
    pub ramp_direct_zero_to_active_blocked: bool,
    pub ramp_damped_to_active_zero_jump_deg: f64,
    pub ramp_soft_fault_and_smooth_disarm_ok: bool,
    pub ramp_estop_immediate_and_confirm_gated: bool,
    pub detail: String,
}

/// Deterministically exercise all 4 Wave 3 safety hardening pillars offline in host simulation:
/// 1. Single-writer `ControlLease` (split-brain denial, `HumanUi` preempt, E-STOP revoke, TTL).
/// 2. Pure zero-alloc `terminations` (`6.0°` tilt, `200 ms` link timeout, joint limits, `9.9 V` /
///    `9.0 V` battery, and live `SimTransport` `manifest_digest` hot-swap mismatch lockout).
/// 3. `SafetyRamp` (`ZeroTorque -> DampedHold -> Active` zero-jump target sync, soft-fault
///    damped hold -> `SmoothDisarm -> ZeroTorque`, and O(1) `EmergencyStop` + confirm gate).
pub fn run_sim_safety_bench() -> SimSafetyBenchReport {
    // --- 1. Single-writer ControlLease ---
    let mut lease = ControlLease::new();
    let mcp_ok = lease.acquire(ControlSource::Mcp, 100, 500).is_ok();
    let lease_split_brain_denied = mcp_ok
        && matches!(
            lease.acquire(ControlSource::Policy, 200, 500),
            Err(LeaseError::LeaseDenied {
                current_owner: ControlSource::Mcp,
                ..
            })
        )
        && matches!(
            lease.authorize_motion(ControlSource::Policy, 250),
            Err(LeaseError::LeaseDenied {
                current_owner: ControlSource::Mcp,
                ..
            })
        );
    let lease_human_preempt_ok = lease.preempt(ControlSource::HumanUi, 300, 500).is_ok()
        && lease.owner() == ControlSource::HumanUi
        && lease.authorize_motion(ControlSource::Mcp, 320).is_err();
    lease.estop_bypass_and_revoke();
    let lease_estop_revoked_ok = lease.owner() == ControlSource::None
        && lease.estop_revocations() == 1
        && lease.authorize_motion(ControlSource::HumanUi, 330).is_err();
    let policy_reacq = lease.acquire(ControlSource::Policy, 400, 200).is_ok();
    let lease_ttl_expiry_ok = policy_reacq
        && lease.poll_expiry(600)
        && lease.owner() == ControlSource::None
        && lease.acquire(ControlSource::Bridge, 600, 200).is_ok();

    // --- 2. Pure Terminations + Live TopologyLock Hot-Swap ---
    let limits = TerminationLimits::default();
    let mut ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        DEFAULT_HZ,
    );
    let _ = ctrl.connect();
    let snap0 = ctrl.snapshot();
    let mut topo_lock = TopologyLock::capture_from_snapshot(&snap0);
    let base_in = TerminationInput::from_snapshot(&snap0, 15, topo_lock);
    let term_nominal_ok = evaluate_terminations(&base_in, &limits).is_ok();

    let mut tilt_in = base_in;
    tilt_in.tilt_deg = 6.0;
    let tilt_rep = evaluate_terminations(&tilt_in, &limits);
    let term_bad_orientation_6deg_hard_stop = tilt_rep.severity == TerminationSeverity::HardStop
        && tilt_rep.has_reason(termination_bits::BAD_ORIENTATION);

    let mut stale_in = base_in;
    stale_in.stale_ms = 200;
    let stale_rep = evaluate_terminations(&stale_in, &limits);
    let term_lost_connection_200ms_soft_hold = stale_rep.severity == TerminationSeverity::SoftHold
        && stale_rep.has_reason(termination_bits::LOST_CONNECTION);

    let mut joint_in = base_in;
    joint_in.right_q_deg = Some([125.0, -6.0, 20.0, 0.0, 0.0]);
    let joint_rep = evaluate_terminations(&joint_in, &limits);
    let term_joint_over_limit_hard_stop = joint_rep.severity == TerminationSeverity::HardStop
        && joint_rep.has_reason(termination_bits::JOINT_OVER_LIMIT);

    let mut bat_soft_in = base_in;
    bat_soft_in.vbat_v = 9.5;
    let bat_soft_rep = evaluate_terminations(&bat_soft_in, &limits);
    let mut bat_crit_in = base_in;
    bat_crit_in.vbat_v = 8.8;
    let bat_crit_rep = evaluate_terminations(&bat_crit_in, &limits);
    let term_battery_soft_and_critical_ok = bat_soft_rep.severity == TerminationSeverity::SoftHold
        && bat_soft_rep.has_reason(termination_bits::BATTERY_SOFT_RETRACT)
        && bat_crit_rep.severity == TerminationSeverity::HardStop
        && bat_crit_rep.has_reason(termination_bits::BATTERY_CRITICAL);

    // POWER-001 bus current guard: brief 18 A transient OK, sustained 15 A SoftHold, 25 A & negative HardStop.
    let mut ibat_transient_in = base_in;
    ibat_transient_in.ibat_a = 18.0;
    ibat_transient_in.ibat_over_thermal_ms = 400;
    let mut ibat_thermal_in = base_in;
    ibat_thermal_in.ibat_a = 15.0;
    ibat_thermal_in.ibat_over_thermal_ms = 1_000;
    let mut ibat_peak_in = base_in;
    ibat_peak_in.ibat_a = 25.0;
    let mut ibat_neg_in = base_in;
    ibat_neg_in.ibat_a = -1.0;
    let ibat_thermal_rep = evaluate_terminations(&ibat_thermal_in, &limits);
    let ibat_peak_rep = evaluate_terminations(&ibat_peak_in, &limits);
    let ibat_neg_rep = evaluate_terminations(&ibat_neg_in, &limits);
    let term_bus_current_15a_25a_ok = evaluate_terminations(&ibat_transient_in, &limits).is_ok()
        && ibat_thermal_rep.severity == TerminationSeverity::SoftHold
        && ibat_thermal_rep.has_reason(termination_bits::BUS_CURRENT_THERMAL_WARN)
        && ibat_peak_rep.severity == TerminationSeverity::HardStop
        && ibat_peak_rep.has_reason(termination_bits::BUS_CURRENT_PEAK_CAP)
        && ibat_neg_rep.severity == TerminationSeverity::HardStop
        && ibat_neg_rep.has_reason(termination_bits::BUS_CURRENT_PEAK_CAP);

    // Hot-swap right wrist (port 5) from hand-p1 to tool-g1 in SimTransport!
    let _ = ctrl.handle_command(ControlCommand::SimHotplug {
        port: 5,
        module_key: Some("tool-g1".to_owned()),
    });
    let _ = ctrl.step_once(1.0 / f64::from(DEFAULT_HZ));
    let snap_swap = ctrl.snapshot();
    let swap_rep = evaluate_terminations(
        &TerminationInput::from_snapshot(&snap_swap, 15, topo_lock),
        &limits,
    );
    let term_topology_hotswap_lockout_port = if swap_rep.severity == TerminationSeverity::HardStop
        && swap_rep.has_reason(termination_bits::TOPOLOGY_MISMATCH)
    {
        swap_rep.mismatched_port
    } else {
        None
    };
    topo_lock.acknowledge(TopologyLock::capture_from_snapshot(&snap_swap));
    let term_topology_ack_clears_lockout = evaluate_terminations(
        &TerminationInput::from_snapshot(&snap_swap, 15, topo_lock),
        &limits,
    )
    .is_ok();

    // --- 3. SafetyRamp (`ZeroTorque -> DampedHold -> Active` + zero-jump sync) ---
    let mut ramp = SafetyRamp::new();
    let measured = [0.0, -6.0, 20.0, -10.0, 0.0, 12.0, -14.0, 35.0, -5.0, 0.0];
    let ramp_direct_zero_to_active_blocked = ramp.activate(Some(measured), 100).is_err();

    let enter_ok = ramp
        .enter_damped_hold(Some(measured), 110, "startup_damping")
        .is_ok();
    // Simulate joints drifting slightly while damped before entering Active -> activate() MUST sync
    // to the LATEST measured pose so jump == 0.0 deg!
    let measured_before_active = [0.5, -6.2, 20.4, -10.0, 0.0, 13.0, -14.5, 34.5, -5.0, 0.0];
    let synced_active = ramp.activate(Some(measured_before_active), 200);
    let ramp_damped_to_active_zero_jump_deg = match synced_active {
        Ok(synced) if enter_ok => synced
            .iter()
            .zip(measured_before_active.iter())
            .map(|(a, b)| (a - b).abs())
            .fold(0.0_f64, f64::max),
        _ => 999.0,
    };

    let soft_ok = ramp
        .on_soft_fault(Some(measured_before_active), 300, "lease_expired")
        .is_ok()
        && ramp.state() == SafetyRampState::DampedHold
        && ramp.begin_smooth_disarm(350).is_ok()
        && ramp.state() == SafetyRampState::SmoothDisarm
        && ramp.complete_disarm(800).is_ok()
        && ramp.state() == SafetyRampState::ZeroTorque;

    // Re-enter Active and verify O(1) EmergencyStop + operator confirmation gate.
    let re_active = ramp.enter_damped_hold(Some(measured), 900, "rearm").is_ok()
        && ramp.activate(Some(measured), 950).is_ok();
    ramp.on_estop(960, "bench_estop");
    let ramp_estop_immediate_and_confirm_gated = re_active
        && ramp.state() == SafetyRampState::EmergencyStop
        && ramp.torque_scale() == 0.0
        && ramp.synced_target_deg().is_none()
        && matches!(
            ramp.clear_estop(false, 970),
            Err(RampError::OperatorConfirmRequired)
        )
        && ramp.clear_estop(true, 980).is_ok()
        && ramp.state() == SafetyRampState::ZeroTorque;

    let success = lease_split_brain_denied
        && lease_human_preempt_ok
        && lease_estop_revoked_ok
        && lease_ttl_expiry_ok
        && term_nominal_ok
        && term_bad_orientation_6deg_hard_stop
        && term_lost_connection_200ms_soft_hold
        && term_joint_over_limit_hard_stop
        && term_battery_soft_and_critical_ok
        && term_bus_current_15a_25a_ok
        && term_topology_hotswap_lockout_port == Some(5)
        && term_topology_ack_clears_lockout
        && ramp_direct_zero_to_active_blocked
        && ramp_damped_to_active_zero_jump_deg <= 1e-12
        && soft_ok
        && ramp_estop_immediate_and_confirm_gated;

    let detail = if success {
        "Safety hardening PASS: ControlLease split-brain/preempt/E-STOP OK, 6/6 pure terminations (incl. POWER-001 15A/25A current guard) + port-5 manifest_digest hot-swap lockout OK, ZeroTorque->DampedHold->Active 0.000 deg jump sync + SmoothDisarm + E-STOP confirm gate OK".to_owned()
    } else {
        "one or more safety hardening bench checks failed".to_owned()
    };

    SimSafetyBenchReport {
        mode: "host-simulation ControlLease + pure terminations + DampedHold safety bench (zero physical hardware)".to_owned(),
        success,
        lease_split_brain_denied,
        lease_human_preempt_ok,
        lease_estop_revoked_ok,
        lease_ttl_expiry_ok,
        term_nominal_ok,
        term_bad_orientation_6deg_hard_stop,
        term_lost_connection_200ms_soft_hold,
        term_joint_over_limit_hard_stop,
        term_battery_soft_and_critical_ok,
        term_bus_current_15a_25a_ok,
        term_topology_hotswap_lockout_port,
        term_topology_ack_clears_lockout,
        ramp_direct_zero_to_active_blocked,
        ramp_damped_to_active_zero_jump_deg,
        ramp_soft_fault_and_smooth_disarm_ok: soft_ok,
        ramp_estop_immediate_and_confirm_gated,
        detail,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn safety_ramp_requires_damped_hold_and_fresh_measurements() {
        let mut ramp = SafetyRamp::new();
        assert_eq!(ramp.state(), SafetyRampState::ZeroTorque);
        assert!(matches!(
            ramp.enter_damped_hold(None, 10, "no_meas"),
            Err(RampError::MissingFreshMeasurements)
        ));
        assert!(matches!(
            ramp.enter_damped_hold(Some([f64::NAN; 10]), 10, "nan"),
            Err(RampError::NonFiniteMeasurements)
        ));
        assert!(matches!(
            ramp.activate(Some([0.0; 10]), 10),
            Err(RampError::IllegalTransition {
                from: SafetyRampState::ZeroTorque,
                to: SafetyRampState::Active
            })
        ));
    }

    #[test]
    fn sim_safety_bench_passes_all_invariants() {
        let rep = run_sim_safety_bench();
        assert!(rep.success, "sim safety bench failed: {rep:?}");
        assert!(rep.lease_split_brain_denied);
        assert!(rep.lease_human_preempt_ok);
        assert!(rep.lease_estop_revoked_ok);
        assert!(rep.lease_ttl_expiry_ok);
        assert!(rep.term_nominal_ok);
        assert!(rep.term_bad_orientation_6deg_hard_stop);
        assert!(rep.term_lost_connection_200ms_soft_hold);
        assert!(rep.term_joint_over_limit_hard_stop);
        assert!(rep.term_battery_soft_and_critical_ok);
        assert!(rep.term_bus_current_15a_25a_ok);
        assert_eq!(rep.term_topology_hotswap_lockout_port, Some(5));
        assert!(rep.term_topology_ack_clears_lockout);
        assert!(rep.ramp_direct_zero_to_active_blocked);
        assert_eq!(rep.ramp_damped_to_active_zero_jump_deg, 0.0);
        assert!(rep.ramp_soft_fault_and_smooth_disarm_ok);
        assert!(rep.ramp_estop_immediate_and_confirm_gated);
    }
}
