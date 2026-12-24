//! Pure, zero-allocation composable safety termination predicates and `manifest_digest`
//! hardware topology lock (inspired by `unitree_rl_gym/terminations` and `mode_machine`).
//!
//! All predicates are deterministic, side-effect-free pure functions matching canonical H1A limits:
//! - `bad_orientation`: `|tilt_deg| >= 6.0 deg` (`SENSE-001` / `SafetyLimits::tilt_no_drive_deg`)
//! - `lost_connection`: `stale_ms >= 200 ms` (`PR-001 §9.7` `host_timeout_min_ms`)
//! - `joint_over_limit`: canonical `kin::ARM_LIMITS` & `NECK_YAW_LIMIT`/`NECK_PITCH_LIMIT`
//! - `battery_critical` (`< 9.0 V` hard stop) vs `battery_soft_retract` (`< 9.9 V` soft hold)
//! - `topology_mismatch`: per-port `manifest_digest` lock across all `NPORT = 6` H1A ports
//!
//! Strictly `#![forbid(unsafe_code)]`.

#![forbid(unsafe_code)]

use rwc_proto::NPORT;
use serde::{Deserialize, Serialize};

use crate::kin::{ARM_LIMITS, NECK_PITCH_LIMIT, NECK_YAW_LIMIT};
use crate::state::RobotSnapshot;

/// Bitmask flags reported inside [`TerminationReport`].
pub mod termination_bits {
    pub const NONE: u32 = 0;
    pub const BAD_ORIENTATION: u32 = 1 << 0;
    pub const LOST_CONNECTION: u32 = 1 << 1;
    pub const JOINT_OVER_LIMIT: u32 = 1 << 2;
    pub const BATTERY_SOFT_RETRACT: u32 = 1 << 3;
    pub const BATTERY_CRITICAL: u32 = 1 << 4;
    pub const TOPOLOGY_MISMATCH: u32 = 1 << 5;
    /// Sustained battery bus current >= 15.0 A (`RWC-H1A-POWER-001` thermal steady limit).
    pub const BUS_CURRENT_THERMAL_WARN: u32 = 1 << 6;
    /// Peak battery bus current >= 25.0 A (or invalid negative/NaN reading; `RWC-H1A-POWER-001` Pi 5 UVLO cap).
    pub const BUS_CURRENT_PEAK_CAP: u32 = 1 << 7;
}

/// Ordered action severity returned by [`evaluate_terminations`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TerminationSeverity {
    Ok = 0,
    SoftHold = 1,
    HardStop = 2,
}

/// Canonical H1A threshold configuration for termination predicates.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct TerminationLimits {
    /// Hard tilt cutoff matching `SENSE-001` (`6.0 deg`).
    pub max_tilt_deg: f64,
    /// Soft link staleness cutoff matching `PR-001 §9.7` (`200 ms`).
    pub link_stale_soft_ms: u64,
    /// Hard link timeout cutoff matching `PR-001` default (`1000 ms`).
    pub link_stale_hard_ms: u64,
    /// Soft-retract battery voltage threshold (`9.9 V`).
    pub vbat_soft_retract_v: f64,
    /// Critical battery hard-stop threshold (`9.0 V`).
    pub vbat_critical_v: f64,
    /// Small measurement tolerance around canonical `ARM_LIMITS` / neck limits (`deg`).
    pub joint_limit_tol_deg: f64,
    /// `RWC-H1A-POWER-001` sustained thermal steady bus current limit (`15.0 A` / `15_000 mA`).
    pub ibat_thermal_warn_a: f64,
    /// Minimum duration (`ms`) at/above `ibat_thermal_warn_a` before raising thermal warning (`SoftHold`).
    pub ibat_thermal_sustained_ms: u64,
    /// `RWC-H1A-POWER-001` immediate peak bus current cutoff (`25.0 A` / `25_000 mA`, prevents `9.9 V -> 8.10 V` Pi 5 UVLO).
    pub ibat_peak_cap_a: f64,
}

impl Default for TerminationLimits {
    fn default() -> Self {
        Self {
            max_tilt_deg: 6.0,
            link_stale_soft_ms: 200,
            link_stale_hard_ms: 1_000,
            vbat_soft_retract_v: 9.9,
            vbat_critical_v: 9.0,
            joint_limit_tol_deg: 0.5,
            ibat_thermal_warn_a: 15.0,
            ibat_thermal_sustained_ms: 1_000,
            ibat_peak_cap_a: 25.0,
        }
    }
}

/// Zero-allocation inline hardware topology fingerprint (`manifest_digest` per occupied port).
///
/// Mirrors Unitree's `mode_machine` hardware-topology echo lock for H1A's hot-swappable magnetic
/// ports: swapping e.g. `hand-p1` to `tool-g1` mid-session changes port 5's digest and immediately
/// locks out motion until the operator explicitly re-acknowledges the new topology.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub struct TopologyLock {
    /// Parsed 64-bit `manifest_digest` per port (`0..NPORT`), `None` if vacant/not ready.
    pub port_digests: [Option<u64>; NPORT],
}

impl TopologyLock {
    /// Capture the current occupied-port `manifest_digest` fingerprint from a [`RobotSnapshot`].
    pub fn capture_from_snapshot(snap: &RobotSnapshot) -> Self {
        let mut port_digests = [None; NPORT];
        for p in &snap.ports {
            let idx = usize::from(p.port);
            if idx < NPORT && p.state == "ready" {
                let parsed = p
                    .digest_hex
                    .as_deref()
                    .and_then(|hex| u64::from_str_radix(hex.trim_start_matches("0x"), 16).ok());
                // Fallback deterministic non-zero hash from module key if digest_hex omitted.
                port_digests[idx] = parsed.or_else(|| {
                    p.module_key.as_deref().map(|k| {
                        let mut h = 0xcbf2_9ce4_8422_2325u64;
                        for b in k.bytes() {
                            h ^= u64::from(b);
                            h = h.wrapping_mul(0x0100_0000_01b3);
                        }
                        h
                    })
                });
            }
        }
        Self { port_digests }
    }

    /// Return the first port index whose occupied module digest differs from `observed`.
    pub fn first_mismatch_port(&self, observed: &Self) -> Option<u8> {
        for i in 0..NPORT {
            if self.port_digests[i] != observed.port_digests[i] {
                return Some(i as u8);
            }
        }
        None
    }

    /// Explicitly acknowledge a new hardware topology after an intentional hot-swap.
    pub fn acknowledge(&mut self, observed: Self) {
        self.port_digests = observed.port_digests;
    }
}

/// Zero-allocation input bundle evaluated by [`evaluate_terminations`].
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct TerminationInput {
    pub tilt_deg: f64,
    pub stale_ms: u64,
    pub left_q_deg: Option<[f64; 5]>,
    pub right_q_deg: Option<[f64; 5]>,
    pub neck_deg: Option<[f64; 2]>,
    pub vbat_v: f64,
    /// Measured battery bus current in Amperes (`0.0` when unmeasured; negative/NaN fails safe).
    #[serde(default)]
    pub ibat_a: f64,
    /// Continuous elapsed duration (`ms`) at or above `ibat_thermal_warn_a`.
    #[serde(default)]
    pub ibat_over_thermal_ms: u64,
    pub expected_topology: TopologyLock,
    pub observed_topology: TopologyLock,
}

impl TerminationInput {
    /// Construct a zero-allocation [`TerminationInput`] from a live [`RobotSnapshot`].
    pub fn from_snapshot(
        snap: &RobotSnapshot,
        stale_ms: u64,
        expected_topology: TopologyLock,
    ) -> Self {
        Self {
            tilt_deg: snap.base.tilt_deg,
            stale_ms,
            left_q_deg: snap.left_arm.q_deg,
            right_q_deg: snap.right_arm.q_deg,
            neck_deg: snap.head.measured_deg(),
            vbat_v: snap.vbat_v,
            ibat_a: snap.ibat_ma.map_or(0.0, |ma| f64::from(ma) / 1000.0),
            ibat_over_thermal_ms: 0,
            expected_topology,
            observed_topology: TopologyLock::capture_from_snapshot(snap),
        }
    }
}

/// Zero-allocation structured outcome of [`evaluate_terminations`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct TerminationReport {
    pub severity: TerminationSeverity,
    pub reasons_mask: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub mismatched_port: Option<u8>,
}

impl TerminationReport {
    pub const fn is_ok(self) -> bool {
        matches!(self.severity, TerminationSeverity::Ok) && self.reasons_mask == 0
    }

    pub const fn has_reason(self, bit: u32) -> bool {
        (self.reasons_mask & bit) != 0
    }

    /// Decode `reasons_mask` into stable human-readable labels for logs/JSON reports.
    pub fn reason_labels(self) -> Vec<&'static str> {
        let mut out = Vec::new();
        if self.has_reason(termination_bits::BAD_ORIENTATION) {
            out.push("bad_orientation");
        }
        if self.has_reason(termination_bits::LOST_CONNECTION) {
            out.push("lost_connection");
        }
        if self.has_reason(termination_bits::JOINT_OVER_LIMIT) {
            out.push("joint_over_limit");
        }
        if self.has_reason(termination_bits::BATTERY_SOFT_RETRACT) {
            out.push("battery_soft_retract");
        }
        if self.has_reason(termination_bits::BATTERY_CRITICAL) {
            out.push("battery_critical");
        }
        if self.has_reason(termination_bits::TOPOLOGY_MISMATCH) {
            out.push("topology_mismatch");
        }
        if self.has_reason(termination_bits::BUS_CURRENT_THERMAL_WARN) {
            out.push("bus_current_thermal_warn");
        }
        if self.has_reason(termination_bits::BUS_CURRENT_PEAK_CAP) {
            out.push("bus_current_peak_cap");
        }
        out
    }
}

/// Pure predicate: `true` if base tilt reaches/exceeds `max_tilt_deg` (`6.0 deg` default) or NaN.
pub fn bad_orientation(tilt_deg: f64, limits: &TerminationLimits) -> bool {
    !tilt_deg.is_finite() || tilt_deg.abs() >= limits.max_tilt_deg
}

/// Pure predicate: `true` if host/core feedback age reaches/exceeds `link_stale_soft_ms` (`200 ms`).
pub const fn lost_connection(stale_ms: u64, limits: &TerminationLimits) -> bool {
    stale_ms >= limits.link_stale_soft_ms
}

/// Pure predicate: `true` if any measured arm or neck joint exceeds canonical H1A limits + tol.
pub fn joint_over_limit(
    left_q_deg: Option<[f64; 5]>,
    right_q_deg: Option<[f64; 5]>,
    neck_deg: Option<[f64; 2]>,
    limits: &TerminationLimits,
) -> bool {
    let tol = limits.joint_limit_tol_deg.max(0.0);
    for arm in [left_q_deg, right_q_deg].into_iter().flatten() {
        for (q, &(lo, hi)) in arm.iter().zip(ARM_LIMITS.iter()) {
            if !q.is_finite() || *q < lo - tol || *q > hi + tol {
                return true;
            }
        }
    }
    if let Some([yaw, pitch]) = neck_deg {
        if !yaw.is_finite()
            || !pitch.is_finite()
            || yaw < NECK_YAW_LIMIT.0 - tol
            || yaw > NECK_YAW_LIMIT.1 + tol
            || pitch < NECK_PITCH_LIMIT.0 - tol
            || pitch > NECK_PITCH_LIMIT.1 + tol
        {
            return true;
        }
    }
    false
}

/// Pure predicate: returns `(soft_retract, critical_hard_stop)` for battery voltage.
pub fn battery_status(vbat_v: f64, limits: &TerminationLimits) -> (bool, bool) {
    if !vbat_v.is_finite() {
        return (false, true);
    }
    // Ignore [0.0, 0.5] V unmeasured sentinel when no power rail reading is populated;
    // negative voltages indicate a sensor fault and fail-safe to HardStop.
    if (0.0..=0.5).contains(&vbat_v) {
        return (false, false);
    }
    if vbat_v < limits.vbat_critical_v {
        (false, true)
    } else if vbat_v < limits.vbat_soft_retract_v {
        (true, false)
    } else {
        (false, false)
    }
}

/// Pure predicate: returns `Some(port_idx)` when any occupied port's `manifest_digest` changed.
pub fn topology_mismatch(expected: &TopologyLock, observed: &TopologyLock) -> Option<u8> {
    expected.first_mismatch_port(observed)
}

/// Pure predicate grounded in `RWC-H1A-POWER-001`: returns `(thermal_soft_hold, peak_hard_stop)`
/// for battery bus current `ibat_a` (Amperes).
///
/// - Non-finite (`NaN`/`Inf`) or negative current (`< 0.0 A`) indicates a shunt/ADC fault and
///   fails safe to `peak_hard_stop`.
/// - `>= 25.0 A` (`ibat_peak_cap_a`) trips `peak_hard_stop` immediately to prevent `3S2P 21700`
///   `9.9 V -> 8.10 V < 8.51 V` Raspberry Pi 5 UVLO brownout.
/// - `>= 15.0 A` (`ibat_thermal_warn_a`) sustained for `>= 1000 ms` trips `thermal_soft_hold`;
///   brief transients `< 1000 ms` below `25.0 A` do not false-trip.
pub fn bus_current_over_limit(
    ibat_a: f64,
    sustained_ms: u64,
    limits: &TerminationLimits,
) -> (bool, bool) {
    if !ibat_a.is_finite() || ibat_a < 0.0 {
        return (false, true);
    }
    if ibat_a >= limits.ibat_peak_cap_a {
        (false, true)
    } else if ibat_a >= limits.ibat_thermal_warn_a
        && sustained_ms >= limits.ibat_thermal_sustained_ms
    {
        (true, false)
    } else {
        (false, false)
    }
}

/// Evaluate all 6 composable safety predicates with zero heap allocation.
pub fn evaluate_terminations(
    input: &TerminationInput,
    limits: &TerminationLimits,
) -> TerminationReport {
    let mut severity = TerminationSeverity::Ok;
    let mut reasons_mask = termination_bits::NONE;

    let mut raise = |sev: TerminationSeverity, bit: u32| {
        reasons_mask |= bit;
        if sev > severity {
            severity = sev;
        }
    };

    if bad_orientation(input.tilt_deg, limits) {
        raise(
            TerminationSeverity::HardStop,
            termination_bits::BAD_ORIENTATION,
        );
    }

    if lost_connection(input.stale_ms, limits) {
        let sev = if input.stale_ms >= limits.link_stale_hard_ms {
            TerminationSeverity::HardStop
        } else {
            TerminationSeverity::SoftHold
        };
        raise(sev, termination_bits::LOST_CONNECTION);
    }

    if joint_over_limit(input.left_q_deg, input.right_q_deg, input.neck_deg, limits) {
        raise(
            TerminationSeverity::HardStop,
            termination_bits::JOINT_OVER_LIMIT,
        );
    }

    let (bat_soft, bat_crit) = battery_status(input.vbat_v, limits);
    if bat_crit {
        raise(
            TerminationSeverity::HardStop,
            termination_bits::BATTERY_CRITICAL,
        );
    } else if bat_soft {
        raise(
            TerminationSeverity::SoftHold,
            termination_bits::BATTERY_SOFT_RETRACT,
        );
    }

    let mismatched_port = topology_mismatch(&input.expected_topology, &input.observed_topology);
    if mismatched_port.is_some() {
        raise(
            TerminationSeverity::HardStop,
            termination_bits::TOPOLOGY_MISMATCH,
        );
    }

    let (curr_soft, curr_peak) =
        bus_current_over_limit(input.ibat_a, input.ibat_over_thermal_ms, limits);
    if curr_peak {
        raise(
            TerminationSeverity::HardStop,
            termination_bits::BUS_CURRENT_PEAK_CAP,
        );
    } else if curr_soft {
        raise(
            TerminationSeverity::SoftHold,
            termination_bits::BUS_CURRENT_THERMAL_WARN,
        );
    }

    TerminationReport {
        severity,
        reasons_mask,
        mismatched_port,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::loop_ctrl::{Controller, DEFAULT_HZ};
    use crate::safety::SafetyLimits;
    use crate::sim::SimTransport;
    use crate::state::ControlCommand;

    #[test]
    fn pure_termination_predicates_match_canonical_h1a_thresholds() {
        let lim = TerminationLimits::default();
        let topo = TopologyLock::default();
        let nominal = TerminationInput {
            tilt_deg: 1.5,
            stale_ms: 20,
            left_q_deg: Some([0.0, -6.0, 20.0, 0.0, 0.0]),
            right_q_deg: Some([0.0, -6.0, 20.0, 0.0, 0.0]),
            neck_deg: Some([0.0, 0.0]),
            vbat_v: 12.1,
            ibat_a: 3.5,
            ibat_over_thermal_ms: 0,
            expected_topology: topo,
            observed_topology: topo,
        };
        assert!(evaluate_terminations(&nominal, &lim).is_ok());

        // 1. bad_orientation at exact 6.0 deg -> HardStop
        let mut tilted = nominal;
        tilted.tilt_deg = 6.0;
        let rep = evaluate_terminations(&tilted, &lim);
        assert_eq!(rep.severity, TerminationSeverity::HardStop);
        assert!(rep.has_reason(termination_bits::BAD_ORIENTATION));

        // 2. lost_connection at 200 ms -> SoftHold, at 1000 ms -> HardStop
        let mut stale = nominal;
        stale.stale_ms = 200;
        let rep_s = evaluate_terminations(&stale, &lim);
        assert_eq!(rep_s.severity, TerminationSeverity::SoftHold);
        assert!(rep_s.has_reason(termination_bits::LOST_CONNECTION));
        stale.stale_ms = 1_000;
        assert_eq!(
            evaluate_terminations(&stale, &lim).severity,
            TerminationSeverity::HardStop
        );

        // 3. joint_over_limit (> 120 deg on s1) -> HardStop
        let mut over = nominal;
        over.right_q_deg = Some([125.0, -6.0, 20.0, 0.0, 0.0]);
        let rep_j = evaluate_terminations(&over, &lim);
        assert_eq!(rep_j.severity, TerminationSeverity::HardStop);
        assert!(rep_j.has_reason(termination_bits::JOINT_OVER_LIMIT));

        // 4. battery soft retract (< 9.9 V) vs critical (< 9.0 V)
        let mut bat = nominal;
        bat.vbat_v = 9.5;
        let rep_bs = evaluate_terminations(&bat, &lim);
        assert_eq!(rep_bs.severity, TerminationSeverity::SoftHold);
        assert!(rep_bs.has_reason(termination_bits::BATTERY_SOFT_RETRACT));
        bat.vbat_v = 8.8;
        let rep_bc = evaluate_terminations(&bat, &lim);
        assert_eq!(rep_bc.severity, TerminationSeverity::HardStop);
        assert!(rep_bc.has_reason(termination_bits::BATTERY_CRITICAL));
    }

    #[test]
    fn topology_lock_detects_hotswap_manifest_digest_mismatch_until_acknowledged() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            DEFAULT_HZ,
        );
        ctrl.connect().unwrap();
        let snap0 = ctrl.snapshot();
        let mut lock = TopologyLock::capture_from_snapshot(&snap0);
        assert!(lock.port_digests[5].is_some());

        let lim = TerminationLimits::default();
        assert!(
            evaluate_terminations(&TerminationInput::from_snapshot(&snap0, 10, lock), &lim).is_ok()
        );

        // Hot-swap right wrist (port 5) from hand-p1 to tool-g1!
        let _ = ctrl.handle_command(ControlCommand::SimHotplug {
            port: 5,
            module_key: Some("tool-g1".to_owned()),
        });
        let _ = ctrl.step_once(1.0 / f64::from(DEFAULT_HZ));
        let snap1 = ctrl.snapshot();
        let rep = evaluate_terminations(&TerminationInput::from_snapshot(&snap1, 10, lock), &lim);
        assert_eq!(rep.severity, TerminationSeverity::HardStop);
        assert!(rep.has_reason(termination_bits::TOPOLOGY_MISMATCH));
        assert_eq!(rep.mismatched_port, Some(5));

        // Operator acknowledges new tool-g1 topology -> lockout clears cleanly.
        lock.acknowledge(TopologyLock::capture_from_snapshot(&snap1));
        assert!(
            evaluate_terminations(&TerminationInput::from_snapshot(&snap1, 10, lock), &lim).is_ok()
        );
    }

    #[test]
    fn negative_and_non_finite_battery_voltage_fail_safe_to_hard_stop() {
        let lim = TerminationLimits::default();
        let topo = TopologyLock::default();
        let base = TerminationInput {
            tilt_deg: 0.0,
            stale_ms: 10,
            left_q_deg: None,
            right_q_deg: None,
            neck_deg: None,
            vbat_v: 0.0,
            ibat_a: 0.0,
            ibat_over_thermal_ms: 0,
            expected_topology: topo,
            observed_topology: topo,
        };
        // 0.0 V remains the unmeasured sentinel.
        assert_eq!(battery_status(0.0, &lim), (false, false));
        assert!(evaluate_terminations(&base, &lim).is_ok());

        for bad_v in [
            -0.01,
            -1.0,
            -12.0,
            f64::NAN,
            f64::NEG_INFINITY,
            f64::INFINITY,
        ] {
            assert_eq!(battery_status(bad_v, &lim), (false, true));
            let mut input = base;
            input.vbat_v = bad_v;
            let rep = evaluate_terminations(&input, &lim);
            assert_eq!(rep.severity, TerminationSeverity::HardStop);
            assert!(rep.has_reason(termination_bits::BATTERY_CRITICAL));
        }
    }

    #[test]
    fn bus_current_guard_enforces_power001_15a_thermal_and_25a_peak_cap() {
        let lim = TerminationLimits::default();
        let topo = TopologyLock::default();
        let base = TerminationInput {
            tilt_deg: 0.0,
            stale_ms: 10,
            left_q_deg: None,
            right_q_deg: None,
            neck_deg: None,
            vbat_v: 11.4,
            ibat_a: 12.0,
            ibat_over_thermal_ms: 0,
            expected_topology: topo,
            observed_topology: topo,
        };
        assert!(evaluate_terminations(&base, &lim).is_ok());

        // Brief transient above 15 A (< 1000 ms) below 25 A does not false-trip.
        let mut transient = base;
        transient.ibat_a = 18.0;
        transient.ibat_over_thermal_ms = 500;
        assert!(evaluate_terminations(&transient, &lim).is_ok());

        // Sustained >= 15.0 A (>= 1000 ms) raises SoftHold thermal warning.
        let mut thermal = base;
        thermal.ibat_a = 15.0;
        thermal.ibat_over_thermal_ms = 1_000;
        let rep_t = evaluate_terminations(&thermal, &lim);
        assert_eq!(rep_t.severity, TerminationSeverity::SoftHold);
        assert!(rep_t.has_reason(termination_bits::BUS_CURRENT_THERMAL_WARN));
        assert!(rep_t.reason_labels().contains(&"bus_current_thermal_warn"));

        // Peak >= 25.0 A triggers immediate HardStop even at 0 ms duration.
        let mut peak = base;
        peak.ibat_a = 25.0;
        peak.ibat_over_thermal_ms = 0;
        let rep_p = evaluate_terminations(&peak, &lim);
        assert_eq!(rep_p.severity, TerminationSeverity::HardStop);
        assert!(rep_p.has_reason(termination_bits::BUS_CURRENT_PEAK_CAP));
        assert!(rep_p.reason_labels().contains(&"bus_current_peak_cap"));

        // Negative or non-finite current readings fail safe to HardStop.
        for bad_i in [-0.01, -5.0, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            assert_eq!(bus_current_over_limit(bad_i, 0, &lim), (false, true));
            let mut bad = base;
            bad.ibat_a = bad_i;
            let rep = evaluate_terminations(&bad, &lim);
            assert_eq!(rep.severity, TerminationSeverity::HardStop);
            assert!(rep.has_reason(termination_bits::BUS_CURRENT_PEAK_CAP));
        }
    }
}
