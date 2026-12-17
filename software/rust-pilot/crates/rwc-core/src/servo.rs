//! High-rate (60–200 Hz) damped proportional visual-servo target-box centering controller.
//!
//! A slow planner/VLM (1–5 Hz) supplies a normalized bounding box `(u, v, w, h)` in `[0, 1]`.
//! This controller smoothly centers `(u, v)` on `(0.5, 0.5)` with deadband, derivative damping,
//! velocity clamps, and stale-target timeout.

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct TargetBox {
    /// Horizontal center in `[0.0, 1.0]` (`0.0` left, `1.0` right).
    pub u: f64,
    /// Vertical center in `[0.0, 1.0]` (`0.0` top, `1.0` bottom).
    pub v: f64,
    /// Normalized box width in `[0.0, 1.0]`.
    pub w: f64,
    /// Normalized box height in `[0.0, 1.0]`.
    pub h: f64,
}

impl TargetBox {
    pub fn clamped(self) -> Self {
        Self {
            u: self.u.clamp(0.0, 1.0),
            v: self.v.clamp(0.0, 1.0),
            w: self.w.clamp(0.0, 1.0),
            h: self.h.clamp(0.0, 1.0),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct VisualServoConfig {
    pub deadband: f64,
    pub kp_yaw_deg_s: f64,
    pub kp_pitch_deg_s: f64,
    pub kp_tcp_mm_s: f64,
    pub kp_depth_mm_s: f64,
    pub kd_ratio: f64,
    pub max_yaw_deg_s: f64,
    pub max_pitch_deg_s: f64,
    pub max_tcp_mm_s: f64,
    pub target_box_h: Option<f64>,
    pub stale_timeout_ms: u64,
}

impl Default for VisualServoConfig {
    fn default() -> Self {
        Self {
            deadband: 0.025,
            kp_yaw_deg_s: 90.0,
            kp_pitch_deg_s: 60.0,
            kp_tcp_mm_s: 120.0,
            kp_depth_mm_s: 80.0,
            kd_ratio: 0.12,
            max_yaw_deg_s: 45.0,
            max_pitch_deg_s: 30.0,
            max_tcp_mm_s: 60.0,
            target_box_h: None,
            stale_timeout_ms: 800,
        }
    }
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Serialize, Deserialize)]
pub struct ServoOutput {
    pub neck_yaw_deg_s: f64,
    pub neck_pitch_deg_s: f64,
    pub tcp_dx_mm_s: f64,
    pub tcp_dy_mm_s: f64,
    pub tcp_dz_mm_s: f64,
    pub active: bool,
    pub stale: bool,
}

#[derive(Debug, Clone)]
pub struct VisualServo {
    pub cfg: VisualServoConfig,
    target: Option<TargetBox>,
    age_ms: f64,
    prev_eu: f64,
    prev_ev: f64,
    has_prev: bool,
}

impl VisualServo {
    pub fn new(cfg: VisualServoConfig) -> Self {
        Self {
            cfg,
            target: None,
            age_ms: 0.0,
            prev_eu: 0.0,
            prev_ev: 0.0,
            has_prev: false,
        }
    }

    pub fn set_target(&mut self, box_norm: TargetBox) {
        self.target = Some(box_norm.clamped());
        self.age_ms = 0.0;
    }

    pub fn clear(&mut self) {
        self.target = None;
        self.age_ms = 0.0;
        self.has_prev = false;
    }

    pub const fn target(&self) -> Option<TargetBox> {
        self.target
    }

    pub fn step(&mut self, dt_s: f64) -> ServoOutput {
        let Some(t) = self.target else {
            return ServoOutput::default();
        };
        if dt_s <= 0.0 || !dt_s.is_finite() {
            return ServoOutput::default();
        }
        self.age_ms += dt_s * 1000.0;
        if self.age_ms > self.cfg.stale_timeout_ms as f64 {
            self.has_prev = false;
            return ServoOutput {
                stale: true,
                ..ServoOutput::default()
            };
        }
        // Positive u is to the right; positive yaw rotates left (around +z).
        let raw_eu = t.u - 0.5;
        // Positive v is downward; positive pitch tilts up.
        let raw_ev = 0.5 - t.v;
        let eu = apply_deadband(raw_eu, self.cfg.deadband);
        let ev = apply_deadband(raw_ev, self.cfg.deadband);

        let (deu, dev) = if self.has_prev {
            ((eu - self.prev_eu) / dt_s, (ev - self.prev_ev) / dt_s)
        } else {
            (0.0, 0.0)
        };
        self.prev_eu = eu;
        self.prev_ev = ev;
        self.has_prev = true;

        let u_cmd = eu + self.cfg.kd_ratio * deu;
        let v_cmd = ev + self.cfg.kd_ratio * dev;

        let dy_cmd = match self.cfg.target_box_h {
            Some(goal_h) => {
                let eh = apply_deadband(goal_h - t.h, self.cfg.deadband);
                (eh * self.cfg.kp_depth_mm_s).clamp(-self.cfg.max_tcp_mm_s, self.cfg.max_tcp_mm_s)
            }
            None => 0.0,
        };

        ServoOutput {
            neck_yaw_deg_s: (-u_cmd * self.cfg.kp_yaw_deg_s)
                .clamp(-self.cfg.max_yaw_deg_s, self.cfg.max_yaw_deg_s),
            neck_pitch_deg_s: (v_cmd * self.cfg.kp_pitch_deg_s)
                .clamp(-self.cfg.max_pitch_deg_s, self.cfg.max_pitch_deg_s),
            tcp_dx_mm_s: (u_cmd * self.cfg.kp_tcp_mm_s)
                .clamp(-self.cfg.max_tcp_mm_s, self.cfg.max_tcp_mm_s),
            tcp_dy_mm_s: dy_cmd,
            tcp_dz_mm_s: (v_cmd * self.cfg.kp_tcp_mm_s)
                .clamp(-self.cfg.max_tcp_mm_s, self.cfg.max_tcp_mm_s),
            active: true,
            stale: false,
        }
    }
}

fn apply_deadband(val: f64, db: f64) -> f64 {
    if val.abs() <= db {
        0.0
    } else {
        val - val.signum() * db
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn centers_deadbands_clamps_and_times_out() {
        let mut vs = VisualServo::new(VisualServoConfig::default());
        vs.set_target(TargetBox {
            u: 0.51,
            v: 0.49,
            w: 0.1,
            h: 0.1,
        });
        let out = vs.step(0.005);
        assert!(out.active);
        assert_eq!(out.neck_yaw_deg_s, 0.0);
        assert_eq!(out.tcp_dx_mm_s, 0.0);

        // Target far right -> yaw negative (turn right), TCP +x, clamped.
        vs.set_target(TargetBox {
            u: 1.0,
            v: 0.0,
            w: 0.2,
            h: 0.2,
        });
        let out = vs.step(0.005);
        assert!(out.neck_yaw_deg_s < 0.0 && out.neck_yaw_deg_s >= -45.0);
        assert!(out.neck_pitch_deg_s > 0.0 && out.neck_pitch_deg_s <= 30.0);
        assert!(out.tcp_dx_mm_s > 0.0 && out.tcp_dx_mm_s <= 60.0);

        // Advance past stale timeout without updates.
        let mut last = out;
        for _ in 0..200 {
            last = vs.step(0.005);
        }
        assert!(last.stale);
        assert!(!last.active);
        assert_eq!(last.neck_yaw_deg_s, 0.0);
    }
}
