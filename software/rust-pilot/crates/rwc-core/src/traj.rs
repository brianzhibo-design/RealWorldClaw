//! Smooth jerk-limited / trapezoidal trajectory interpolators for 50–1000 Hz reflexes.

/// Quintic minimum-jerk progress curve matching `core.cpp:min_jerk`.
#[inline]
pub fn min_jerk(s: f64) -> f64 {
    let s = s.clamp(0.0, 1.0);
    s * s * s * (10.0 - 15.0 * s + 6.0 * s * s)
}

/// 1/4-accel, 1/2-cruise, 1/4-decel trapezoidal progress curve matching `core.cpp:trap_s`.
#[inline]
pub fn trap_s(u: f64) -> f64 {
    let u = u.clamp(0.0, 1.0);
    let a = 0.25;
    let vm = 1.0 / (1.0 - a);
    if u < a {
        0.5 * vm / a * u * u
    } else if u < 1.0 - a {
        0.5 * vm * a + vm * (u - a)
    } else {
        let r = 1.0 - u;
        1.0 - 0.5 * vm / a * r * r
    }
}

/// Online velocity-, acceleration-, and jerk-limited per-axis position interpolator.
///
/// Converts coarse 1–5 Hz setpoints (GUI clicks, VLMs, MCP) into smooth micro-steps without
/// overshoot when retargeted mid-motion.
#[derive(Debug, Clone)]
pub struct AxisInterpolator<const N: usize> {
    pub pos: [f64; N],
    pub vel: [f64; N],
    pub acc: [f64; N],
    pub target: [f64; N],
    pub v_max: f64,
    pub a_max: f64,
    pub j_max: f64,
}

impl<const N: usize> AxisInterpolator<N> {
    pub fn new(initial: [f64; N], v_max: f64, a_max: f64, j_max: f64) -> Self {
        Self {
            pos: initial,
            vel: [0.0; N],
            acc: [0.0; N],
            target: initial,
            v_max: v_max.max(1e-3),
            a_max: a_max.max(1e-3),
            j_max: j_max.max(1e-3),
        }
    }

    pub fn set_target(&mut self, target: [f64; N], v_max: f64) {
        self.target = target;
        self.v_max = v_max.max(1e-3);
    }

    /// Freeze immediately at the current position (zero velocity and acceleration).
    pub fn halt_here(&mut self) {
        self.target = self.pos;
        self.vel = [0.0; N];
        self.acc = [0.0; N];
    }

    /// Snap state to measured feedback (used when syncing with hardware/sim readback).
    pub fn snap(&mut self, pos: [f64; N]) {
        self.pos = pos;
        self.target = pos;
        self.vel = [0.0; N];
        self.acc = [0.0; N];
    }

    pub fn is_moving(&self, tol: f64) -> bool {
        (0..N).any(|i| (self.target[i] - self.pos[i]).abs() > tol || self.vel[i].abs() > tol)
    }

    /// Advance one control tick of duration `dt` seconds.
    pub fn step(&mut self, dt: f64) {
        if dt <= 0.0 || !dt.is_finite() {
            return;
        }
        let da_max = self.j_max * dt;
        for i in 0..N {
            let err = self.target[i] - self.pos[i];
            if err.abs() < 1e-4 && self.vel[i].abs() < 1e-2 {
                self.pos[i] = self.target[i];
                self.vel[i] = 0.0;
                self.acc[i] = 0.0;
                continue;
            }
            // Braking-distance velocity envelope (trapezoidal) with slight margin for finite jerk.
            let a_brake = 0.85 * self.a_max;
            let v_stop = (2.0 * a_brake * err.abs()).sqrt();
            let v_des = err.signum() * v_stop.min(self.v_max).min(err.abs() / dt);
            let a_des = ((v_des - self.vel[i]) / dt).clamp(-self.a_max, self.a_max);
            let da = (a_des - self.acc[i]).clamp(-da_max, da_max);
            self.acc[i] = (self.acc[i] + da).clamp(-self.a_max, self.a_max);
            let v_next = (self.vel[i] + self.acc[i] * dt).clamp(-self.v_max, self.v_max);
            let p_next = self.pos[i] + 0.5 * (self.vel[i] + v_next) * dt;
            // Prevent tiny overshoot when crossing the target inside a single tick.
            let next_err = self.target[i] - p_next;
            if err.signum() != next_err.signum() && err.abs() <= self.v_max * dt * 2.0 {
                self.pos[i] = self.target[i];
                self.vel[i] = 0.0;
                self.acc[i] = 0.0;
            } else {
                self.pos[i] = p_next;
                self.vel[i] = v_next;
            }
        }
    }
}

/// Acceleration-limited trapezoidal velocity profiler (used for the 4-wheel omni base).
#[derive(Debug, Clone)]
pub struct VelocityRamp<const N: usize> {
    pub current: [f64; N],
    pub target: [f64; N],
    pub accel: [f64; N],
}

impl<const N: usize> VelocityRamp<N> {
    pub const fn new(accel: [f64; N]) -> Self {
        Self {
            current: [0.0; N],
            target: [0.0; N],
            accel,
        }
    }

    pub fn set_target(&mut self, target: [f64; N]) {
        self.target = target;
    }

    /// Immediate zero for E-STOP / halt.
    #[inline]
    pub fn zero_now(&mut self) {
        self.current = [0.0; N];
        self.target = [0.0; N];
    }

    pub fn step(&mut self, dt: f64) {
        if dt <= 0.0 || !dt.is_finite() {
            return;
        }
        for i in 0..N {
            let dv_max = self.accel[i].abs() * dt;
            let dv = (self.target[i] - self.current[i]).clamp(-dv_max, dv_max);
            self.current[i] += dv;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn axis_interpolator_respects_velocity_and_converges() {
        let mut interp = AxisInterpolator::new([0.0; 2], 60.0, 240.0, 1200.0);
        interp.set_target([45.0, -30.0], 60.0);
        let dt = 1.0 / 200.0;
        let mut peak_v = 0.0_f64;
        let mut peak_a = 0.0_f64;
        for _ in 0..600 {
            interp.step(dt);
            peak_v = peak_v.max(interp.vel[0].abs()).max(interp.vel[1].abs());
            peak_a = peak_a.max(interp.acc[0].abs()).max(interp.acc[1].abs());
        }
        assert!(peak_v <= 60.0 + 1e-6, "peak_v={peak_v}");
        assert!(peak_a <= 240.0 + 1e-6, "peak_a={peak_a}");
        assert!(
            (interp.pos[0] - 45.0).abs() < 1e-2,
            "pos0={}",
            interp.pos[0]
        );
        assert!(
            (interp.pos[1] + 30.0).abs() < 1e-2,
            "pos1={}",
            interp.pos[1]
        );
        assert!(!interp.is_moving(0.05));
    }

    #[test]
    fn curves_and_velocity_ramp() {
        assert_eq!(min_jerk(0.0), 0.0);
        assert_eq!(min_jerk(1.0), 1.0);
        assert!((min_jerk(0.5) - 0.5).abs() < 1e-12);
        assert_eq!(trap_s(0.0), 0.0);
        assert_eq!(trap_s(1.0), 1.0);
        assert!((trap_s(0.5) - 0.5).abs() < 1e-12);

        let mut ramp = VelocityRamp::new([400.0, 400.0, 100.0]);
        ramp.set_target([120.0, 0.0, 30.0]);
        ramp.step(0.1);
        assert!((ramp.current[0] - 40.0).abs() < 1e-6);
        assert!((ramp.current[2] - 10.0).abs() < 1e-6);
        ramp.zero_now();
        assert_eq!(ramp.current, [0.0; 3]);
    }
}
