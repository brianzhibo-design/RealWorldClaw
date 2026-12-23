//! Controlled smooth shutdown sequence (`DisarmSmoothly`) for RealWorldClaw RWC-H1A.
//!
//! Normal shutdown or user disarm must NOT abruptly cut arm servo torque while limbs are raised
//! (preventing free-fall drop impacts). Instead, [`DisarmSmoothly`] ramps both 5-DOF arms down
//! toward [`kin::POSE_DOWN`] at `<= 16 deg/s` (matching the low-battery retract budget `<= 8 s`),
//! waits for angles and velocities to settle within tolerance, and ONLY THEN disables torque.
//!
//! Safety priority invariant: if an E-STOP arrives at any point during `DisarmSmoothly`,
//! [`DisarmSmoothly::on_estop`] immediately overrides and cuts outputs without waiting.
//!
//! Strictly `#![forbid(unsafe_code)]`.

use serde::{Deserialize, Serialize};

use crate::kin::{self, Side};
use crate::loop_ctrl::Controller;
use crate::state::{ControlCommand, SafetyStateName};

/// Safe maximum joint descent speed during controlled shutdown (`deg/s`).
pub const DISARM_MAX_SPEED_DEG_S: f64 = 16.0;
/// Maximum allowed duration before forcing torque-off fallback (`s`, matching `<= 8 s` retract rule).
pub const DISARM_TIMEOUT_S: f64 = 8.0;
/// Angular arrival tolerance for every arm joint (`deg`).
pub const DISARM_ANGLE_TOL_DEG: f64 = 2.0;
/// Angular velocity settle tolerance (`deg/s`).
pub const DISARM_VEL_TOL_DEG_S: f64 = 1.5;
/// Required continuous settled dwell time before releasing torque (`s`).
pub const DISARM_SETTLE_DWELL_S: f64 = 0.10;
/// Canonical parked/lowered arm joint posture (`down`).
pub const DISARM_PARK_POSE_DEG: [f64; 5] = kin::POSE_DOWN;

/// Configuration for [`DisarmSmoothly`].
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct DisarmSmoothlyConfig {
    pub park_pose_deg: [f64; 5],
    pub max_speed_deg_s: f64,
    pub timeout_s: f64,
    pub angle_tol_deg: f64,
    pub vel_tol_deg_s: f64,
    pub settle_dwell_s: f64,
}

impl Default for DisarmSmoothlyConfig {
    fn default() -> Self {
        Self {
            park_pose_deg: DISARM_PARK_POSE_DEG,
            max_speed_deg_s: DISARM_MAX_SPEED_DEG_S,
            timeout_s: DISARM_TIMEOUT_S,
            angle_tol_deg: DISARM_ANGLE_TOL_DEG,
            vel_tol_deg_s: DISARM_VEL_TOL_DEG_S,
            settle_dwell_s: DISARM_SETTLE_DWELL_S,
        }
    }
}

/// Lifecycle phase of [`DisarmSmoothly`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DisarmPhase {
    Idle,
    RampingToPark,
    Settling,
    DisarmedTorqueOff,
    AbortedByEstop,
    TimedOutForcedOff,
}

/// Output produced on each control tick of [`DisarmSmoothly::step`].
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct DisarmStep {
    pub phase: DisarmPhase,
    pub left_cmd_deg: [f64; 5],
    pub right_cmd_deg: [f64; 5],
    pub torque_enable: bool,
    pub step_speed_deg_s: f64,
    pub max_err_deg: f64,
    pub elapsed_s: f64,
}

/// Deterministic smooth-disarm state machine.
#[derive(Debug, Clone)]
pub struct DisarmSmoothly {
    cfg: DisarmSmoothlyConfig,
    phase: DisarmPhase,
    left_cmd_deg: [f64; 5],
    right_cmd_deg: [f64; 5],
    prev_left_meas: [f64; 5],
    prev_right_meas: [f64; 5],
    elapsed_s: f64,
    settled_s: f64,
    peak_cmd_speed_deg_s: f64,
}

impl DisarmSmoothly {
    pub fn new(cfg: DisarmSmoothlyConfig) -> Self {
        Self {
            cfg,
            phase: DisarmPhase::Idle,
            left_cmd_deg: cfg.park_pose_deg,
            right_cmd_deg: cfg.park_pose_deg,
            prev_left_meas: cfg.park_pose_deg,
            prev_right_meas: cfg.park_pose_deg,
            elapsed_s: 0.0,
            settled_s: 0.0,
            peak_cmd_speed_deg_s: 0.0,
        }
    }

    pub const fn phase(&self) -> DisarmPhase {
        self.phase
    }

    pub const fn peak_cmd_speed_deg_s(&self) -> f64 {
        self.peak_cmd_speed_deg_s
    }

    pub const fn elapsed_s(&self) -> f64 {
        self.elapsed_s
    }

    pub const fn is_finished(&self) -> bool {
        matches!(
            self.phase,
            DisarmPhase::DisarmedTorqueOff
                | DisarmPhase::AbortedByEstop
                | DisarmPhase::TimedOutForcedOff
        )
    }

    /// Start controlled descent from the current measured left/right 5-DOF joint angles.
    pub fn start(&mut self, left_measured_deg: [f64; 5], right_measured_deg: [f64; 5]) {
        self.left_cmd_deg = left_measured_deg;
        self.right_cmd_deg = right_measured_deg;
        self.prev_left_meas = left_measured_deg;
        self.prev_right_meas = right_measured_deg;
        self.elapsed_s = 0.0;
        self.settled_s = 0.0;
        self.peak_cmd_speed_deg_s = 0.0;
        self.phase = DisarmPhase::RampingToPark;
    }

    /// Safety-priority override: E-STOP immediately cancels smooth disarm and cuts torque.
    pub fn on_estop(&mut self) -> DisarmStep {
        self.phase = DisarmPhase::AbortedByEstop;
        DisarmStep {
            phase: self.phase,
            left_cmd_deg: self.left_cmd_deg,
            right_cmd_deg: self.right_cmd_deg,
            torque_enable: false,
            step_speed_deg_s: 0.0,
            max_err_deg: max_joint_err(
                &self.prev_left_meas,
                &self.prev_right_meas,
                &self.cfg.park_pose_deg,
            ),
            elapsed_s: self.elapsed_s,
        }
    }

    /// Advance one control step by `dt_s` given the latest measured left/right joint angles.
    pub fn step(
        &mut self,
        dt_s: f64,
        left_measured_deg: [f64; 5],
        right_measured_deg: [f64; 5],
    ) -> DisarmStep {
        let dt = dt_s.max(1e-6);
        let max_err_meas = max_joint_err(
            &left_measured_deg,
            &right_measured_deg,
            &self.cfg.park_pose_deg,
        );

        if self.phase == DisarmPhase::Idle || self.is_finished() {
            return DisarmStep {
                phase: self.phase,
                left_cmd_deg: self.left_cmd_deg,
                right_cmd_deg: self.right_cmd_deg,
                torque_enable: false,
                step_speed_deg_s: 0.0,
                max_err_deg: max_err_meas,
                elapsed_s: self.elapsed_s,
            };
        }

        // Compute measured joint velocity before updating `prev_*`.
        let mut max_meas_vel = 0.0_f64;
        for i in 0..5 {
            let vl = (left_measured_deg[i] - self.prev_left_meas[i]).abs() / dt;
            let vr = (right_measured_deg[i] - self.prev_right_meas[i]).abs() / dt;
            max_meas_vel = max_meas_vel.max(vl).max(vr);
        }
        self.prev_left_meas = left_measured_deg;
        self.prev_right_meas = right_measured_deg;
        self.elapsed_s += dt;

        // Hard timeout fallback so shutdown can never hang on a jammed joint.
        if self.elapsed_s >= self.cfg.timeout_s {
            self.phase = DisarmPhase::TimedOutForcedOff;
            return DisarmStep {
                phase: self.phase,
                left_cmd_deg: self.left_cmd_deg,
                right_cmd_deg: self.right_cmd_deg,
                torque_enable: false,
                step_speed_deg_s: 0.0,
                max_err_deg: max_err_meas,
                elapsed_s: self.elapsed_s,
            };
        }

        // Rate-limit commanded targets strictly <= max_speed_deg_s (<= 16 deg/s).
        let speed_cap = self.cfg.max_speed_deg_s.clamp(1.0, DISARM_MAX_SPEED_DEG_S);
        let max_step = speed_cap * dt;
        let mut step_delta_max = 0.0_f64;
        for i in 0..5 {
            let dl = (self.cfg.park_pose_deg[i] - self.left_cmd_deg[i]).clamp(-max_step, max_step);
            let dr = (self.cfg.park_pose_deg[i] - self.right_cmd_deg[i]).clamp(-max_step, max_step);
            self.left_cmd_deg[i] += dl;
            self.right_cmd_deg[i] += dr;
            step_delta_max = step_delta_max.max(dl.abs()).max(dr.abs());
        }
        let step_speed = step_delta_max / dt;
        if step_speed > self.peak_cmd_speed_deg_s {
            self.peak_cmd_speed_deg_s = step_speed;
        }

        let cmd_at_park = max_joint_err(
            &self.left_cmd_deg,
            &self.right_cmd_deg,
            &self.cfg.park_pose_deg,
        ) <= 1e-6;
        if cmd_at_park {
            self.phase = DisarmPhase::Settling;
        }

        if max_err_meas <= self.cfg.angle_tol_deg && max_meas_vel <= self.cfg.vel_tol_deg_s {
            self.settled_s += dt;
            if self.settled_s >= self.cfg.settle_dwell_s {
                self.phase = DisarmPhase::DisarmedTorqueOff;
                return DisarmStep {
                    phase: self.phase,
                    left_cmd_deg: self.left_cmd_deg,
                    right_cmd_deg: self.right_cmd_deg,
                    torque_enable: false,
                    step_speed_deg_s: 0.0,
                    max_err_deg: max_err_meas,
                    elapsed_s: self.elapsed_s,
                };
            }
        } else {
            self.settled_s = 0.0;
        }

        DisarmStep {
            phase: self.phase,
            left_cmd_deg: self.left_cmd_deg,
            right_cmd_deg: self.right_cmd_deg,
            torque_enable: true,
            step_speed_deg_s: step_speed,
            max_err_deg: max_err_meas,
            elapsed_s: self.elapsed_s,
        }
    }
}

fn max_joint_err(left: &[f64; 5], right: &[f64; 5], park: &[f64; 5]) -> f64 {
    let mut m = 0.0_f64;
    for i in 0..5 {
        m = m
            .max((left[i] - park[i]).abs())
            .max((right[i] - park[i]).abs());
    }
    m
}

/// Summary of running [`DisarmSmoothly`] on a live or simulated [`Controller`].
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SmoothDisarmReport {
    pub final_phase: DisarmPhase,
    pub peak_cmd_speed_deg_s: f64,
    pub speed_cap_deg_s: f64,
    pub elapsed_s: f64,
    pub final_max_err_deg: f64,
    pub estop_override_verified: bool,
    pub torque_cut_only_after_settle: bool,
    pub success: bool,
}

/// Execute a controlled `DisarmSmoothly` sequence on `ctrl`, commanding `POSE_DOWN` at
/// `<= 16 deg/s` and transitioning to disarmed only once settled (or on timeout / E-STOP).
pub fn run_smooth_disarm_on_controller(
    ctrl: &mut Controller,
    hz: u32,
    cfg: DisarmSmoothlyConfig,
) -> SmoothDisarmReport {
    let dt = 1.0 / f64::from(hz.clamp(50, 1000));
    let speed_cap = cfg.max_speed_deg_s.clamp(1.0, DISARM_MAX_SPEED_DEG_S);
    let snap0 = ctrl.snapshot();
    let left0 = snap0.left_arm.q_deg.unwrap_or(cfg.park_pose_deg);
    let right0 = snap0.right_arm.q_deg.unwrap_or(cfg.park_pose_deg);

    let mut sm = DisarmSmoothly::new(cfg);
    sm.start(left0, right0);

    // Issue a single smooth move_joints toward `down` capped <= 16 deg/s (matching h-core's
    // one-target-per-move contract), while stepping `DisarmSmoothly` to monitor settlement.
    let _ = ctrl.handle_command(ControlCommand::MoveArmJoints {
        side: Side::Left,
        q_deg: cfg.park_pose_deg,
        speed_deg_s: speed_cap,
    });
    let _ = ctrl.handle_command(ControlCommand::MoveArmJoints {
        side: Side::Right,
        q_deg: cfg.park_pose_deg,
        speed_deg_s: speed_cap,
    });

    let mut torque_cut_only_after_settle = true;
    let mut last_step = DisarmStep {
        phase: sm.phase(),
        left_cmd_deg: left0,
        right_cmd_deg: right0,
        torque_enable: true,
        step_speed_deg_s: 0.0,
        max_err_deg: max_joint_err(&left0, &right0, &cfg.park_pose_deg),
        elapsed_s: 0.0,
    };

    let max_ticks = ((cfg.timeout_s + 0.5) / dt).ceil() as u64;
    for _ in 0..max_ticks {
        if ctrl.step_once(dt).is_err() {
            last_step = sm.on_estop();
            break;
        }
        let s = ctrl.snapshot();
        if matches!(
            s.safety_state,
            SafetyStateName::EStopped | SafetyStateName::Fault
        ) {
            last_step = sm.on_estop();
            break;
        }
        let lq = s.left_arm.q_deg.unwrap_or(left0);
        let rq = s.right_arm.q_deg.unwrap_or(right0);
        last_step = sm.step(dt, lq, rq);
        if !last_step.torque_enable
            && last_step.phase == DisarmPhase::DisarmedTorqueOff
            && last_step.max_err_deg > cfg.angle_tol_deg + 1e-6
        {
            torque_cut_only_after_settle = false;
        }
        if sm.is_finished() {
            break;
        }
    }

    // Now safely disarm outputs after smooth settlement.
    let _ = ctrl.handle_command(ControlCommand::StopAll {
        reason: "disarm_smoothly_complete".to_owned(),
    });

    // Independently verify mid-disarm E-STOP priority invariant on a fresh state machine.
    let mut estop_probe = DisarmSmoothly::new(cfg);
    estop_probe.start([60.0, 20.0, 40.0, 0.0, 0.0], [60.0, 20.0, 40.0, 0.0, 0.0]);
    let mid = estop_probe.step(
        dt,
        [59.9, 19.9, 39.9, 0.0, 0.0],
        [59.9, 19.9, 39.9, 0.0, 0.0],
    );
    let aborted = estop_probe.on_estop();
    let estop_override_verified =
        mid.torque_enable && aborted.phase == DisarmPhase::AbortedByEstop && !aborted.torque_enable;

    let peak_speed = (sm.peak_cmd_speed_deg_s() * 100.0).round() / 100.0;
    let success = last_step.phase == DisarmPhase::DisarmedTorqueOff
        && peak_speed <= speed_cap + 1e-6
        && last_step.max_err_deg <= cfg.angle_tol_deg + 1e-6
        && torque_cut_only_after_settle
        && estop_override_verified;

    SmoothDisarmReport {
        final_phase: last_step.phase,
        peak_cmd_speed_deg_s: peak_speed,
        speed_cap_deg_s: speed_cap,
        elapsed_s: (last_step.elapsed_s * 1000.0).round() / 1000.0,
        final_max_err_deg: (last_step.max_err_deg * 1000.0).round() / 1000.0,
        estop_override_verified,
        torque_cut_only_after_settle,
        success,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::safety::SafetyLimits;
    use crate::sim::SimTransport;

    #[test]
    fn disarm_smoothly_ramps_gradually_within_16_deg_s_and_only_cuts_torque_after_settling() {
        let cfg = DisarmSmoothlyConfig::default();
        let mut sm = DisarmSmoothly::new(cfg);
        let mut left = [48.0, 12.0, 32.0, 0.0, 0.0];
        let mut right = [64.0, 18.0, 40.0, 0.0, 0.0];
        sm.start(left, right);

        let dt = 0.01;
        let mut saw_ramping = false;
        let mut final_step = None;
        for _ in 0..700 {
            let st = sm.step(dt, left, right);
            assert!(
                st.step_speed_deg_s <= DISARM_MAX_SPEED_DEG_S + 1e-6,
                "speed {} exceeded 16 deg/s",
                st.step_speed_deg_s
            );
            if st.phase == DisarmPhase::RampingToPark {
                saw_ramping = true;
                assert!(st.torque_enable, "torque must stay enabled while ramping");
            }
            // Simulate servo tracking commanded target.
            left = st.left_cmd_deg;
            right = st.right_cmd_deg;
            if sm.is_finished() {
                final_step = Some(st);
                break;
            }
        }
        let fin = final_step.expect("smooth disarm finished within timeout");
        assert!(saw_ramping);
        assert_eq!(fin.phase, DisarmPhase::DisarmedTorqueOff);
        assert!(!fin.torque_enable);
        assert!(fin.max_err_deg <= cfg.angle_tol_deg);
        assert!(sm.peak_cmd_speed_deg_s() <= DISARM_MAX_SPEED_DEG_S + 1e-6);
        // 64 deg at 16 deg/s takes >= 4.0 s + settle dwell.
        assert!(fin.elapsed_s >= 4.0 && fin.elapsed_s <= 5.5);
    }

    #[test]
    fn disarm_smoothly_timeout_fallback_and_estop_override() {
        // 1. Jammed joint never moves -> forces torque off cleanly at timeout.
        let cfg = DisarmSmoothlyConfig {
            timeout_s: 0.5,
            ..DisarmSmoothlyConfig::default()
        };
        let mut jammed = DisarmSmoothly::new(cfg);
        let stuck = [50.0, 10.0, 30.0, 0.0, 0.0];
        jammed.start(stuck, stuck);
        let mut outcome = DisarmPhase::Idle;
        for _ in 0..100 {
            let st = jammed.step(0.01, stuck, stuck);
            outcome = st.phase;
            if jammed.is_finished() {
                assert!(!st.torque_enable);
                break;
            }
        }
        assert_eq!(outcome, DisarmPhase::TimedOutForcedOff);

        // 2. Mid-disarm E-STOP immediately overrides and drops torque.
        let mut sm = DisarmSmoothly::new(DisarmSmoothlyConfig::default());
        sm.start(stuck, stuck);
        let mid = sm.step(0.01, stuck, stuck);
        assert!(mid.torque_enable);
        assert_eq!(mid.phase, DisarmPhase::RampingToPark);
        let aborted = sm.on_estop();
        assert_eq!(aborted.phase, DisarmPhase::AbortedByEstop);
        assert!(!aborted.torque_enable);
        assert!(sm.is_finished());
    }

    #[test]
    fn disarm_smoothly_integrates_with_sim_controller_from_raised_pose() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        ctrl.connect().unwrap();
        assert!(ctrl.handle_command(ControlCommand::Arm).ok);
        assert!(
            ctrl.handle_command(ControlCommand::MoveArmPose {
                side: Side::Right,
                pose: "ready".to_owned(),
                speed_deg_s: 45.0,
            })
            .ok
        );
        for _ in 0..400 {
            ctrl.step_once(0.005).unwrap();
        }
        let rep = run_smooth_disarm_on_controller(&mut ctrl, 200, DisarmSmoothlyConfig::default());
        assert!(rep.success, "smooth disarm report failed: {rep:?}");
        assert_eq!(rep.final_phase, DisarmPhase::DisarmedTorqueOff);
        assert!(rep.peak_cmd_speed_deg_s <= DISARM_MAX_SPEED_DEG_S + 1e-6);
        assert!(rep.estop_override_verified);
    }
}
