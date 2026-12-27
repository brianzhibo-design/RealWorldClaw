//! Self-consistent latency-aware safety envelope and timestamped Smith predictor.
//!
//! All speed caps are solved analytically from the guaranteed minimum braking deceleration
//! lower bound `a_brake_min` (never substituted by peak acceleration), with explicit
//! disturbance acceleration `a_dist`, position uncertainty `eps_p`, and hard `tau_hold` cutoff.

#[cfg(feature = "serde")]
use serde::{Deserialize, Serialize};

use crate::math::{sqrt_f64, Vec3};
use crate::types::SafetyParams;

/// Fixed capacity of the zero-allocation Smith predictor command history ring buffer.
/// At 50 Hz, 64 entries cover 1.28 s of in-flight commands.
pub const SMITH_HISTORY_CAPACITY: usize = 64;

/// Computes effective closed-loop feedback latency upper bound `tau_fb` (seconds):
/// `tau_fb = clamp_nonneg_age(now_ms, t_meas_ms) / 1000 + clk_offset_bound_s + tau_act_s`.
///
/// Uses signed wrap-safe difference so slightly future/out-of-order `t_meas_ms` clamps age to `0`
/// instead of wrapping to 49.7 days.
#[inline]
pub fn effective_tau_fb_s(
    now_ms: u32,
    t_meas_ms: u32,
    clk_offset_bound_s: f32,
    tau_act_s: f32,
) -> f32 {
    let signed_age_ms = now_ms.wrapping_sub(t_meas_ms) as i32;
    let age_ms = if signed_age_ms > 0 {
        signed_age_ms as u32
    } else {
        0
    };
    let age_s = (age_ms as f64) * 1e-3;
    let clk = if clk_offset_bound_s > 0.0 {
        clk_offset_bound_s as f64
    } else {
        0.0
    };
    let act = if tau_act_s > 0.0 {
        tau_act_s as f64
    } else {
        0.0
    };
    (age_s + clk + act) as f32
}

/// Computes worst-case Smith prediction position residual bound:
/// `delta_pred(tau_fb) = eps_p + eps_v * tau_fb + 0.5 * a_dist * tau_fb^2`.
#[inline]
pub fn prediction_residual_bound(tau_fb_s: f32, params: &SafetyParams) -> f32 {
    let tau = if tau_fb_s > 0.0 && tau_fb_s.is_finite() {
        tau_fb_s as f64
    } else {
        0.0
    };
    let ep = params.eps_p_m.max(0.0) as f64;
    let ev = params.eps_v_m_s.max(0.0) as f64;
    let ad = params.a_dist_m_s2.max(0.0) as f64;
    (ep + ev * tau + 0.5 * ad * tau * tau) as f32
}

/// Computes unpredicted external hand blind-zone inflation `v_hand_max * tau_fb`.
#[inline]
pub fn hand_blind_zone_margin(tau_fb_s: f32, v_hand_max_m_s: f32) -> f32 {
    let tau = if tau_fb_s > 0.0 && tau_fb_s.is_finite() {
        tau_fb_s
    } else {
        0.0
    };
    let vh = if v_hand_max_m_s > 0.0 && v_hand_max_m_s.is_finite() {
        v_hand_max_m_s
    } else {
        0.0
    };
    vh * tau
}

/// Worst-case stopping margin for unstructured two-agent head-on encounter:
/// `M_head_on(v, tau_fb) = 2 * eps_p + a_dist * tau_fb^2 + 2 * v * tau_fb + v^2 / a_brake_min`.
#[inline]
pub fn margin_head_on(v_m_s: f32, tau_fb_s: f32, params: &SafetyParams) -> f32 {
    let v = v_m_s.max(0.0) as f64;
    let tau = tau_fb_s.max(0.0) as f64;
    let ep = params.eps_p_m.max(0.0) as f64;
    let ad = params.a_dist_m_s2.max(0.0) as f64;
    let ab = params.a_brake_min_m_s2 as f64;
    if ab <= 1e-9 || !ab.is_finite() {
        return f32::INFINITY;
    }
    (2.0 * ep + ad * tau * tau + 2.0 * v * tau + (v * v) / ab) as f32
}

/// Worst-case conservative following margin in a one-way line corridor
/// (covering instantaneous hard-fault stop of the leader):
/// `M_corridor(v, tau_fb) = 2 * eps_p + 0.5 * a_dist * tau_fb^2 + v * tau_fb + v^2 / (2 * a_brake_min)`.
#[inline]
pub fn margin_corridor(v_m_s: f32, tau_fb_s: f32, params: &SafetyParams) -> f32 {
    let v = v_m_s.max(0.0) as f64;
    let tau = tau_fb_s.max(0.0) as f64;
    let ep = params.eps_p_m.max(0.0) as f64;
    let ad = params.a_dist_m_s2.max(0.0) as f64;
    let ab = params.a_brake_min_m_s2 as f64;
    if ab <= 1e-9 || !ab.is_finite() {
        return f32::INFINITY;
    }
    (2.0 * ep + 0.5 * ad * tau * tau + v * tau + (v * v) / (2.0 * ab)) as f32
}

/// Analytically inverts `M_head_on(v_cap, tau_fb) <= delta_d` for the safe head-on speed cap.
///
/// Returns `0.0` (hard `HOLD`) whenever `tau_fb > params.tau_hold_s`, `a_brake_min <= 0`,
/// or clearance is exhausted (`delta_d <= 2 * eps_p + a_dist * tau_fb^2`).
pub fn v_cap_head_on(delta_d_m: f32, tau_fb_s: f32, params: &SafetyParams) -> f32 {
    if !delta_d_m.is_finite() || !tau_fb_s.is_finite() || tau_fb_s < 0.0 {
        return 0.0;
    }
    // Strict > tau_hold_s triggers L3 HOLD; equality at 0.300 s remains in the 300 ms slowed tier.
    if tau_fb_s > params.tau_hold_s + 1e-6 {
        return 0.0;
    }
    let ab = params.a_brake_min_m_s2 as f64;
    if ab <= 1e-9 || !ab.is_finite() {
        return 0.0;
    }
    let tau = tau_fb_s as f64;
    let ep = params.eps_p_m.max(0.0) as f64;
    let ad = params.a_dist_m_s2.max(0.0) as f64;
    let rem = (delta_d_m as f64) - 2.0 * ep - ad * tau * tau;
    if rem <= 0.0 {
        return 0.0;
    }
    // Rationalized quadratic root avoids cancellation: v = rem / (tau + sqrt(tau^2 + rem / ab))
    let disc = sqrt_f64(tau * tau + rem / ab);
    let denom = tau + disc;
    if denom <= 1e-12 {
        return 0.0;
    }
    let v = (rem / denom) as f32;
    let cap = params.v_max_hardware_m_s.max(0.0);
    if v < cap {
        v
    } else {
        cap
    }
}

/// Analytically inverts `M_corridor(v_cap, tau_fb) <= delta_d` for the one-way line corridor speed cap.
///
/// Returns `0.0` (hard `HOLD`) whenever `tau_fb > params.tau_hold_s`, `a_brake_min <= 0`,
/// or clearance is exhausted (`delta_d <= 2 * eps_p + 0.5 * a_dist * tau_fb^2`).
pub fn v_cap_corridor(delta_d_m: f32, tau_fb_s: f32, params: &SafetyParams) -> f32 {
    if !delta_d_m.is_finite() || !tau_fb_s.is_finite() || tau_fb_s < 0.0 {
        return 0.0;
    }
    if tau_fb_s > params.tau_hold_s + 1e-6 {
        return 0.0;
    }
    let ab = params.a_brake_min_m_s2 as f64;
    if ab <= 1e-9 || !ab.is_finite() {
        return 0.0;
    }
    let tau = tau_fb_s as f64;
    let ep = params.eps_p_m.max(0.0) as f64;
    let ad = params.a_dist_m_s2.max(0.0) as f64;
    let rem = (delta_d_m as f64) - 2.0 * ep - 0.5 * ad * tau * tau;
    if rem <= 0.0 {
        return 0.0;
    }
    // Rationalized quadratic root: v = 2 * rem / (tau + sqrt(tau^2 + 2 * rem / ab))
    let disc = sqrt_f64(tau * tau + (2.0 * rem) / ab);
    let denom = tau + disc;
    if denom <= 1e-12 {
        return 0.0;
    }
    let v = ((2.0 * rem) / denom) as f32;
    let cap = params.v_max_hardware_m_s.max(0.0);
    if v < cap {
        v
    } else {
        cap
    }
}

/// Deterministic full-brake velocity step towards zero using guaranteed `a_brake_min`.
#[inline]
pub fn brake_towards_zero(v_curr: Vec3, a_brake_min: f32, dt_s: f32) -> Vec3 {
    if !v_curr.is_finite() || dt_s <= 0.0 || a_brake_min <= 0.0 {
        return Vec3::ZERO;
    }
    let speed = v_curr.norm();
    let max_dv = a_brake_min * dt_s;
    if speed <= max_dv || speed <= 1e-9 {
        Vec3::ZERO
    } else {
        v_curr.scale((speed - max_dv) / speed)
    }
}

/// Clamps velocity transition `v_desired - v_curr` to `effective_a_cap * dt_s`.
#[inline]
pub fn clamp_accel_cmd(v_desired: Vec3, v_curr: Vec3, a_cap: f32, dt_s: f32) -> Vec3 {
    if !v_desired.is_finite() || !v_curr.is_finite() {
        return Vec3::ZERO;
    }
    if dt_s <= 0.0 || a_cap <= 0.0 {
        return v_curr;
    }
    let dv = (v_desired - v_curr).clamp_norm(a_cap * dt_s);
    v_curr + dv
}

/// Single in-flight command record stored by `SmithPredictor`.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct CommandRecord {
    pub issued_ms: u32,
    pub dt_s: f32,
    pub v_cmd: Vec3,
    pub valid: bool,
}

/// Output of timestamped Smith forward prediction.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
#[cfg_attr(feature = "serde", derive(Serialize, Deserialize))]
pub struct SmithPrediction {
    /// Forward-predicted position `p_hat(t_now)`.
    pub predicted_pos: Vec3,
    /// Forward-predicted velocity `v_hat(t_now)`.
    pub predicted_vel: Vec3,
    /// Effective closed-loop latency upper bound `tau_fb` (s).
    pub tau_fb_s: f32,
    /// Explicit prediction residual upper bound `delta_pred(tau_fb)` (m).
    pub residual_bound_m: f32,
    /// True if measurement age / closed-loop latency exceeded `tau_hold_s`, forcing `HOLD`.
    pub stale_hold: bool,
    /// Number of in-flight commands integrated across `(t_meas_ms, now_ms]`.
    pub integrated_steps: u16,
}

/// Zero-allocation per-node timestamped Smith predictor with fixed ring buffer.
#[derive(Debug, Clone)]
pub struct SmithPredictor {
    ring: [CommandRecord; SMITH_HISTORY_CAPACITY],
    head: usize,
    count: usize,
    total_recorded: usize,
}

impl Default for SmithPredictor {
    fn default() -> Self {
        Self::new()
    }
}

impl SmithPredictor {
    pub const fn new() -> Self {
        Self {
            ring: [CommandRecord {
                issued_ms: 0,
                dt_s: 0.0,
                v_cmd: Vec3::ZERO,
                valid: false,
            }; SMITH_HISTORY_CAPACITY],
            head: 0,
            count: 0,
            total_recorded: 0,
        }
    }

    /// Returns total number of distinct command slots recorded since creation or last `clear()` (R2-M03).
    #[inline]
    pub const fn recorded_count(&self) -> usize {
        self.total_recorded
    }

    /// Clears recorded command history (e.g., on reset or E-stop recovery).
    pub fn clear(&mut self) {
        self.head = 0;
        self.count = 0;
        self.total_recorded = 0;
        for entry in &mut self.ring {
            entry.valid = false;
        }
    }

    /// Records a newly dispatched velocity command at monotonic timestamp `issued_ms`.
    pub fn record_command(&mut self, issued_ms: u32, dt_s: f32, v_cmd: Vec3) {
        self.ring[self.head] = CommandRecord {
            issued_ms,
            dt_s: if dt_s > 0.0 && dt_s.is_finite() {
                dt_s
            } else {
                0.0
            },
            v_cmd: if v_cmd.is_finite() { v_cmd } else { Vec3::ZERO },
            valid: true,
        };
        self.head = (self.head + 1) % SMITH_HISTORY_CAPACITY;
        if self.count < SMITH_HISTORY_CAPACITY {
            self.count += 1;
        }
        self.total_recorded = self.total_recorded.saturating_add(1);
    }

    /// Replaces the most recent command if it matches `issued_ms` (e.g. post-L3 reflex writeback),
    /// otherwise appends a new command record.
    pub fn replace_or_record_command(&mut self, issued_ms: u32, dt_s: f32, v_cmd: Vec3) {
        if self.count > 0 {
            let last_idx = if self.head == 0 {
                SMITH_HISTORY_CAPACITY - 1
            } else {
                self.head - 1
            };
            if self.ring[last_idx].valid && self.ring[last_idx].issued_ms == issued_ms {
                self.ring[last_idx].v_cmd = if v_cmd.is_finite() { v_cmd } else { Vec3::ZERO };
                if dt_s > 0.0 && dt_s.is_finite() {
                    self.ring[last_idx].dt_s = dt_s;
                }
                return;
            }
        }
        self.record_command(issued_ms, dt_s, v_cmd);
    }

    /// Forward-predicts current state at `now_ms` from telemetry measured at `t_meas_ms`.
    ///
    /// Integrates each recorded command strictly over its true interval overlap with
    /// `[t_meas_ms, t_meas_ms + min(age_s, tau_hold_s)]`, so:
    /// - commands active at `t_meas_ms` contribute their exact overlap;
    /// - total integrated duration NEVER exceeds `min(age_s, params.tau_hold_s)`;
    /// - out-of-order / slightly future `t_meas_ms` yields zero bogus wraparound.
    pub fn predict(
        &self,
        p_meas: Vec3,
        v_meas: Vec3,
        t_meas_ms: u32,
        now_ms: u32,
        params: &SafetyParams,
    ) -> SmithPrediction {
        let signed_age_ms = now_ms.wrapping_sub(t_meas_ms) as i32;
        let age_ms = if signed_age_ms > 0 {
            signed_age_ms as u32
        } else {
            0
        };
        let age_s = (age_ms as f64) * 1e-3;
        let tau_fb_s = effective_tau_fb_s(
            now_ms,
            t_meas_ms,
            params.clk_offset_bound_s,
            params.tau_act_s,
        );
        let stale_hold = tau_fb_s > params.tau_hold_s + 1e-6;
        let residual_bound_m = prediction_residual_bound(tau_fb_s, params);

        let mut p_hat = p_meas;
        let mut v_hat = v_meas;
        let mut integrated_time_s = 0.0_f64;
        let mut integrated_steps = 0_u16;
        let max_horizon_s = age_s.min(params.tau_hold_s.max(0.0) as f64);

        if self.count > 0 && max_horizon_s > 1e-9 {
            let start = if self.count == SMITH_HISTORY_CAPACITY {
                self.head
            } else {
                0
            };
            for offset in 0..self.count {
                let idx = (start + offset) % SMITH_HISTORY_CAPACITY;
                let rec = self.ring[idx];
                if !rec.valid || rec.dt_s <= 0.0 {
                    continue;
                }
                // Wrap-safe signed offset of command interval [cmd_start, cmd_end] relative to t_meas_ms.
                let cmd_start_s = (rec.issued_ms.wrapping_sub(t_meas_ms) as i32) as f64 * 1e-3;
                let mut cmd_end_s = cmd_start_s + (rec.dt_s as f64);

                // R2-M03: Truncate older command's effective window when a newer command supersedes it!
                for next_off in (offset + 1)..self.count {
                    let next_idx = (start + next_off) % SMITH_HISTORY_CAPACITY;
                    let next_rec = self.ring[next_idx];
                    if !next_rec.valid || next_rec.dt_s <= 0.0 {
                        continue;
                    }
                    let next_start_s =
                        (next_rec.issued_ms.wrapping_sub(t_meas_ms) as i32) as f64 * 1e-3;
                    if next_start_s >= cmd_start_s && next_start_s < cmd_end_s {
                        cmd_end_s = next_start_s;
                    }
                    if next_start_s > cmd_start_s {
                        break;
                    }
                }

                let ov_start = if cmd_start_s > 0.0 { cmd_start_s } else { 0.0 };
                let ov_end = if cmd_end_s < max_horizon_s {
                    cmd_end_s
                } else {
                    max_horizon_s
                };
                if ov_end <= ov_start + 1e-9 {
                    continue;
                }
                let remaining_s = max_horizon_s - integrated_time_s;
                if remaining_s <= 1e-9 {
                    break;
                }
                let overlap_s = ov_end - ov_start;
                let step_dt = (if overlap_s < remaining_s {
                    overlap_s
                } else {
                    remaining_s
                }) as f32;

                // First-order actuator lag integration (reduces to exact v_cmd when tau_act == 0).
                let alpha = if params.tau_act_s > 1e-6 {
                    step_dt / (params.tau_act_s + step_dt)
                } else {
                    1.0
                };
                v_hat = v_hat + (rec.v_cmd - v_hat).scale(alpha);
                p_hat = p_hat + v_hat.scale(step_dt);
                integrated_time_s += step_dt as f64;
                integrated_steps = integrated_steps.saturating_add(1);
            }
        }

        SmithPrediction {
            predicted_pos: p_hat,
            predicted_vel: v_hat,
            tau_fb_s,
            residual_bound_m,
            stale_hold,
            integrated_steps,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::math::abs_f32;

    fn plan_reference_params() -> SafetyParams {
        SafetyParams {
            d_phys_m: 0.12,
            r_xy_m: 0.06,
            r_z_cal_m: 0.35,
            d_slot_m: 0.24, // delta_d = 0.12
            eps_p_m: 0.015,
            eps_v_m_s: 0.02,
            a_brake_min_m_s2: 1.5,
            a_cap_m_s2: 1.5,
            a_dist_m_s2: 0.2,
            tau_hold_s: 0.300,
            clk_offset_bound_s: 0.0,
            tau_act_s: 0.0,
            v_max_hardware_m_s: 2.0,
        }
    }

    #[test]
    fn plan_numerical_table_head_on_and_corridor_exact_match() {
        let p = plan_reference_params();

        // Mandatory verification case from brief & plan:
        // delta_d = 0.12 m, eps_p = 0.015 m, tau_fb = 300 ms, a_brake_min = 1.5, a_dist = 0.2
        // Expected: v_cap_head_on = 0.107 m/s, v_cap_corridor = 0.217 m/s
        let v_ho_300 = v_cap_head_on(0.12, 0.300, &p);
        let v_cor_300 = v_cap_corridor(0.12, 0.300, &p);
        assert!(
            abs_f32(v_ho_300 - 0.107_225) < 5e-4,
            "v_cap_head_on(300ms) = {v_ho_300}"
        );
        assert!(
            abs_f32(v_cor_300 - 0.217_458) < 5e-4,
            "v_cap_corridor(300ms) = {v_cor_300}"
        );
        // Round to 3 decimals matches 0.107 and 0.217 exactly
        assert_eq!((v_ho_300 * 1000.0 + 0.5) as i32, 107);
        assert_eq!((v_cor_300 * 1000.0 + 0.5) as i32, 217);

        // Verify self-consistency: plugging v_cap back into margin recovers delta_d!
        assert!(abs_f32(margin_head_on(v_ho_300, 0.300, &p) - 0.12) < 1e-5);
        assert!(abs_f32(margin_corridor(v_cor_300, 0.300, &p) - 0.12) < 1e-5);

        // Remaining rows of the plan's verified table:
        // 30 ms, delta_d = 0.12 -> 0.325 / 0.476
        assert_eq!((v_cap_head_on(0.12, 0.030, &p) * 1000.0 + 0.5) as i32, 325);
        assert_eq!((v_cap_corridor(0.12, 0.030, &p) * 1000.0 + 0.5) as i32, 476);

        // 100 ms, delta_d = 0.12 -> 0.243 / 0.388
        assert_eq!((v_cap_head_on(0.12, 0.100, &p) * 1000.0 + 0.5) as i32, 243);
        assert_eq!((v_cap_corridor(0.12, 0.100, &p) * 1000.0 + 0.5) as i32, 388);

        // 300 ms, delta_d = 0.20 -> 0.206 / 0.378
        assert_eq!((v_cap_head_on(0.20, 0.300, &p) * 1000.0 + 0.5) as i32, 206);
        assert_eq!((v_cap_corridor(0.20, 0.300, &p) * 1000.0 + 0.5) as i32, 378);

        // Zero disturbance (a_dist = 0) at 300 ms, delta_d = 0.12 -> 0.131 / 0.237
        let mut p_zero_dist = p;
        p_zero_dist.a_dist_m_s2 = 0.0;
        assert_eq!(
            (v_cap_head_on(0.12, 0.300, &p_zero_dist) * 1000.0 + 0.5) as i32,
            131
        );
        assert_eq!(
            (v_cap_corridor(0.12, 0.300, &p_zero_dist) * 1000.0 + 0.5) as i32,
            237
        );

        // > 300 ms triggers L3 HOLD (0.0 m/s)
        assert_eq!(v_cap_head_on(0.12, 0.301, &p), 0.0);
        assert_eq!(v_cap_corridor(0.12, 0.301, &p), 0.0);
        assert_eq!(v_cap_head_on(0.50, 0.500, &p), 0.0);
    }

    #[test]
    fn smith_predictor_integrates_inflight_commands_and_wraps_u32_clock() {
        let p = plan_reference_params();
        let mut pred = SmithPredictor::new();
        // Wrap around u32::MAX cleanly
        let t0 = u32::MAX - 30;
        pred.record_command(t0, 0.02, Vec3::new(1.0, 0.0, 0.0)); // at t_meas -> excluded
        pred.record_command(t0.wrapping_add(20), 0.02, Vec3::new(1.0, 0.0, 0.0));
        pred.record_command(t0.wrapping_add(40), 0.02, Vec3::new(1.0, 0.0, 0.0));
        let now = t0.wrapping_add(40);
        let out = pred.predict(Vec3::ZERO, Vec3::ZERO, t0, now, &p);
        assert!(!out.stale_hold);
        assert_eq!(out.integrated_steps, 2);
        assert!(abs_f32(out.predicted_pos.x - 0.04) < 1e-5);
        assert!(abs_f32(out.tau_fb_s - 0.04) < 1e-5);
        // Check residual bound: eps_p + eps_v * 0.04 + 0.5 * 0.2 * 0.0016
        let expected_res = 0.015 + 0.02 * 0.04 + 0.5 * 0.2 * 0.0016;
        assert!(abs_f32(out.residual_bound_m - expected_res) < 1e-6);

        // Stale measurement > 300 ms triggers stale_hold
        let stale = pred.predict(Vec3::ZERO, Vec3::ZERO, t0, t0.wrapping_add(350), &p);
        assert!(stale.stale_hold);
    }

    #[test]
    fn effective_a_cap_never_exceeds_guaranteed_a_brake_min() {
        let p = SafetyParams {
            a_brake_min_m_s2: 1.2,
            a_cap_m_s2: 4.0, // user asked for higher accel than braking lower bound
            ..SafetyParams::default()
        };
        assert!(abs_f32(p.effective_a_cap() - 1.2) < 1e-6);

        let v0 = Vec3::new(0.2, 0.0, 0.0);
        let braked = brake_towards_zero(v0, p.a_brake_min_m_s2, 0.05);
        assert!(abs_f32(braked.x - 0.14) < 1e-5);
        assert_eq!(brake_towards_zero(v0, p.a_brake_min_m_s2, 0.5), Vec3::ZERO);
    }

    #[test]
    fn smith_predictor_ring_overflow_and_first_order_lag() {
        let mut p = plan_reference_params();
        p.tau_act_s = 0.02;
        let mut pred = SmithPredictor::new();
        // Push more than SMITH_HISTORY_CAPACITY (64) entries
        for step in 0..80_u32 {
            pred.record_command(step * 20, 0.02, Vec3::new(0.5, 0.0, 0.0));
        }
        let t_meas = 75 * 20;
        let now = 79 * 20; // 80 ms later -> 4 in-flight steps [75..79]
        let out = pred.predict(Vec3::ZERO, Vec3::ZERO, t_meas, now, &p);
        assert_eq!(out.integrated_steps, 4);
        assert!(!out.stale_hold);
        assert!(out.predicted_pos.x > 0.02 && out.predicted_pos.x < 0.045);
        assert!(out.predicted_vel.x > 0.4 && out.predicted_vel.x <= 0.5);
    }

    #[test]
    fn smith_predictor_clips_overlap_to_exact_age_and_handles_replace_and_future_stamp() {
        let p = plan_reference_params();
        let mut pred = SmithPredictor::new();
        // Codex M06 counterexample: 20 ms command issued at t_meas, age = 5 ms -> MUST integrate 5 ms, not 20 ms!
        pred.record_command(1_000, 0.020, Vec3::new(1.0, 0.0, 0.0));
        let out_5ms = pred.predict(Vec3::ZERO, Vec3::ZERO, 1_000, 1_005, &p);
        assert_eq!(out_5ms.integrated_steps, 1);
        assert!(
            abs_f32(out_5ms.predicted_pos.x - 0.005) < 1e-5,
            "expected 5mm over 5ms, got {}",
            out_5ms.predicted_pos.x
        );

        // Post-L3 reflex writeback overwrites same timestamp instead of duplicating
        pred.replace_or_record_command(1_000, 0.020, Vec3::ZERO);
        let out_reflex = pred.predict(Vec3::ZERO, Vec3::ZERO, 1_000, 1_005, &p);
        assert!(abs_f32(out_reflex.predicted_pos.x) < 1e-6);

        // Out-of-order future timestamp clamps age to 0 instead of wrapping to 49.7 days
        let out_future = pred.predict(Vec3::ZERO, Vec3::ZERO, 1_050, 1_000, &p);
        assert!(!out_future.stale_hold);
        assert_eq!(out_future.integrated_steps, 0);
    }

    #[test]
    fn r2_m03_smith_overlapping_commands_truncate_older_window_at_newer_issued_ms() {
        let p = plan_reference_params(); // tau_act = 0
        let mut pred = SmithPredictor::new();
        // 0..20ms: +1 m/s, superseded at 10ms by 10..30ms: -1 m/s
        // Expected: +1 * 0.010 + (-1) * 0.020 = -0.010 m
        pred.record_command(0, 0.020, Vec3::new(1.0, 0.0, 0.0));
        pred.record_command(10, 0.020, Vec3::new(-1.0, 0.0, 0.0));
        let out = pred.predict(Vec3::ZERO, Vec3::ZERO, 0, 30, &p);
        assert_eq!(out.integrated_steps, 2);
        assert!(
            abs_f32(out.predicted_pos.x - (-0.010)) < 1e-5,
            "expected net -0.010 m from superseded overlap, got {}",
            out.predicted_pos.x
        );
    }
}
