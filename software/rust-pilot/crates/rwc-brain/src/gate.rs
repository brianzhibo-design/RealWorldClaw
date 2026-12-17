//! Downsampled L1/MAD frame-difference gate to drop static frames and cut VLM token spend.

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct FrameDiffConfig {
    /// Grid size for downsampled luma thumbnail (`grid_w * grid_h`).
    pub grid_w: usize,
    pub grid_h: usize,
    /// Minimum mean absolute difference (0..=255) to emit a frame.
    pub mad_threshold: f64,
    /// Minimum elapsed milliseconds between consecutive emitted frames.
    pub min_interval_ms: u64,
    /// Maximum elapsed milliseconds before forcing a heartbeat frame even when static.
    pub max_heartbeat_ms: u64,
}

impl Default for FrameDiffConfig {
    fn default() -> Self {
        Self {
            grid_w: 32,
            grid_h: 24,
            mad_threshold: 6.0,
            min_interval_ms: 200,
            max_heartbeat_ms: 5000,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum GateDecision {
    Send { reason: GateReason, mad: f64 },
    Drop { reason: DropReason, mad: f64 },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum GateReason {
    FirstFrame,
    MotionDetected,
    Heartbeat,
    Forced,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DropReason {
    Throttled,
    BelowThreshold,
    InvalidFrame,
}

impl GateDecision {
    pub const fn should_send(self) -> bool {
        matches!(self, Self::Send { .. })
    }
}

/// Stateful frame-difference gate supporting 1-channel gray or 3/4-channel RGB(A) inputs.
#[derive(Debug, Clone)]
pub struct FrameDiffGate {
    cfg: FrameDiffConfig,
    prev_thumb: Option<Vec<u8>>,
    last_sent_ms: Option<u64>,
    pub total_seen: u64,
    pub total_sent: u64,
}

impl FrameDiffGate {
    pub fn new(cfg: FrameDiffConfig) -> Self {
        Self {
            cfg: FrameDiffConfig {
                grid_w: cfg.grid_w.max(1),
                grid_h: cfg.grid_h.max(1),
                ..cfg
            },
            prev_thumb: None,
            last_sent_ms: None,
            total_seen: 0,
            total_sent: 0,
        }
    }

    pub fn reset(&mut self) {
        self.prev_thumb = None;
        self.last_sent_ms = None;
    }

    pub fn drop_ratio(&self) -> f64 {
        if self.total_seen == 0 {
            0.0
        } else {
            (self.total_seen - self.total_sent) as f64 / self.total_seen as f64
        }
    }

    /// Evaluate a raw RGB/RGBA/gray image at timestamp `t_ms`.
    pub fn evaluate(
        &mut self,
        pixels: &[u8],
        width: usize,
        height: usize,
        channels: usize,
        t_ms: u64,
        force: bool,
    ) -> GateDecision {
        self.total_seen += 1;
        if width == 0
            || height == 0
            || !matches!(channels, 1 | 3 | 4)
            || pixels.len() < width.saturating_mul(height).saturating_mul(channels)
        {
            return GateDecision::Drop {
                reason: DropReason::InvalidFrame,
                mad: 0.0,
            };
        }
        let thumb = self.downsample_luma(pixels, width, height, channels);
        let Some(prev) = &self.prev_thumb else {
            self.prev_thumb = Some(thumb);
            self.last_sent_ms = Some(t_ms);
            self.total_sent += 1;
            return GateDecision::Send {
                reason: GateReason::FirstFrame,
                mad: 255.0,
            };
        };

        let mut sum = 0u64;
        for (&a, &b) in thumb.iter().zip(prev.iter()) {
            sum += u64::from(a.abs_diff(b));
        }
        let mad = sum as f64 / thumb.len().max(1) as f64;
        let elapsed = self
            .last_sent_ms
            .map_or(u64::MAX, |ls| t_ms.saturating_sub(ls));

        if force {
            self.prev_thumb = Some(thumb);
            self.last_sent_ms = Some(t_ms);
            self.total_sent += 1;
            return GateDecision::Send {
                reason: GateReason::Forced,
                mad,
            };
        }
        if elapsed < self.cfg.min_interval_ms {
            return GateDecision::Drop {
                reason: DropReason::Throttled,
                mad,
            };
        }
        if elapsed >= self.cfg.max_heartbeat_ms {
            self.prev_thumb = Some(thumb);
            self.last_sent_ms = Some(t_ms);
            self.total_sent += 1;
            return GateDecision::Send {
                reason: GateReason::Heartbeat,
                mad,
            };
        }
        if mad >= self.cfg.mad_threshold {
            self.prev_thumb = Some(thumb);
            self.last_sent_ms = Some(t_ms);
            self.total_sent += 1;
            return GateDecision::Send {
                reason: GateReason::MotionDetected,
                mad,
            };
        }
        GateDecision::Drop {
            reason: DropReason::BelowThreshold,
            mad,
        }
    }

    fn downsample_luma(
        &self,
        pixels: &[u8],
        width: usize,
        height: usize,
        channels: usize,
    ) -> Vec<u8> {
        let gw = self.cfg.grid_w;
        let gh = self.cfg.grid_h;
        let mut out = vec![0u8; gw * gh];
        let stride = width * channels;
        for gy in 0..gh {
            let sy = (gy * height) / gh;
            let row_off = sy * stride;
            for gx in 0..gw {
                let sx = (gx * width) / gw;
                let off = row_off + sx * channels;
                let luma = if channels == 1 {
                    pixels[off]
                } else {
                    // Integer BT.601 approximation.
                    let r = u32::from(pixels[off]);
                    let g = u32::from(pixels[off + 1]);
                    let b = u32::from(pixels[off + 2]);
                    ((77 * r + 150 * g + 29 * b) >> 8) as u8
                };
                out[gy * gw + gx] = luma;
            }
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn drops_static_throttles_bursts_and_emits_heartbeat() {
        let mut gate = FrameDiffGate::new(FrameDiffConfig {
            grid_w: 8,
            grid_h: 8,
            mad_threshold: 5.0,
            min_interval_ms: 200,
            max_heartbeat_ms: 1000,
        });
        let f_dark = vec![20u8; 64 * 48 * 3];
        let mut f_tiny = f_dark.clone();
        f_tiny[0] = 22;
        let f_bright = vec![180u8; 64 * 48 * 3];

        assert!(matches!(
            gate.evaluate(&f_dark, 64, 48, 3, 0, false),
            GateDecision::Send {
                reason: GateReason::FirstFrame,
                ..
            }
        ));
        assert!(matches!(
            gate.evaluate(&f_bright, 64, 48, 3, 50, false),
            GateDecision::Drop {
                reason: DropReason::Throttled,
                ..
            }
        ));
        assert!(matches!(
            gate.evaluate(&f_tiny, 64, 48, 3, 300, false),
            GateDecision::Drop {
                reason: DropReason::BelowThreshold,
                ..
            }
        ));
        assert!(matches!(
            gate.evaluate(&f_dark, 64, 48, 3, 1000, false),
            GateDecision::Send {
                reason: GateReason::Heartbeat,
                ..
            }
        ));
        assert!(matches!(
            gate.evaluate(&f_bright, 64, 48, 3, 1250, false),
            GateDecision::Send {
                reason: GateReason::MotionDetected,
                ..
            }
        ));
        assert!(gate.drop_ratio() > 0.3);
    }
}
