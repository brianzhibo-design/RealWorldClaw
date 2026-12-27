//! Anti-cheating 3D physics simulator (`SimPhysicsAdapter`) faithfully porting the physical
//! perturbation model from archive `sim_core.c`:
//! - Deterministic `SplitMix64 + Xoshiro256**` PRNG & Box-Muller Gaussian noise
//! - Continuous segment-to-segment physical collision detection (`min_seg_dist2`) across every
//!   200 Hz physics substep (`DT = 0.005 s`)
//! - 3D Ornstein-Uhlenbeck (OU) slow localization drift (60%) + white measurement jitter (40%)
//! - True ring-buffer sensor/radio latency (`MAX_DELAY_STEPS = 160`, up to `0.80 s`)
//! - First-order actuator lag (`tau_act`), acceleration saturation, linear + quadratic aerodynamic drag,
//!   and OU indoor air-draft turbulence
//! - 3D Gaussian aerodynamic downwash disturbance (downward gust + radial wake push)
//! - Momentum-theory `T^(3/2)` battery drain model
//! - Deterministic fault injectors: sudden mid-corridor hard stop & node radio link kill.

use rwc_swarm_core::{min_sync_dist2, NodeCommand, NodeId, NodeMotionKind, NodeTelemetry, Vec3};
use serde::{Deserialize, Serialize};

use crate::adapter::{CapabilityEnvelope, EmbodimentAdapter};
use crate::error::HalError;
use crate::wire::DownlinkBroadcastFrame;

/// Physics integration step (200 Hz, matching `sim_core.c`).
pub const SIM_PHYSICS_DT_S: f64 = 0.005;
/// Ring buffer capacity (`160 * 5 ms = 800 ms` maximum feedback delay).
pub const MAX_DELAY_STEPS: usize = 160;
const GRAVITY: f64 = 9.81;

/// Deterministic `SplitMix64` + `Xoshiro256**` PRNG matching `sim_core.c`.
#[derive(Debug, Clone)]
pub struct SimRng {
    s: [u64; 4],
}

impl SimRng {
    pub fn from_seed(seed: u64) -> Self {
        let mut x = seed;
        let mut s = [0u64; 4];
        for slot in &mut s {
            x = x.wrapping_add(0x9E37_79B9_7F4A_7C15);
            let mut z = x;
            z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
            z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
            *slot = z ^ (z >> 31);
        }
        Self { s }
    }

    #[inline]
    pub fn next_u64(&mut self) -> u64 {
        let res = self.s[1].wrapping_mul(5).rotate_left(7).wrapping_mul(9);
        let t = self.s[1] << 17;
        self.s[2] ^= self.s[0];
        self.s[3] ^= self.s[1];
        self.s[1] ^= self.s[2];
        self.s[0] ^= self.s[3];
        self.s[2] ^= t;
        self.s[3] = self.s[3].rotate_left(45);
        res
    }

    #[inline]
    pub fn next_uniform(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) * (1.0 / 9_007_199_254_740_992.0)
    }

    #[inline]
    pub fn next_gauss(&mut self) -> f64 {
        let u1 = self.next_uniform().max(1e-12);
        let u2 = self.next_uniform();
        (-2.0 * u1.ln()).sqrt() * (std::f64::consts::TAU * u2).cos()
    }
}

/// Physical perturbation parameters for [`SimPhysicsAdapter`].
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct SimPhysicsConfig {
    /// Deterministic PRNG seed.
    pub seed: u64,
    /// True sensor/radio ring-buffer delay (ms, clamped to `0..=795`).
    pub ring_latency_ms: u32,
    /// 3D RMS localization error (m: 60% OU slow drift + 40% white jitter).
    pub pos_err_rms_m: f32,
    /// First-order actuator acceleration lag `tau_act` (s).
    pub tau_act_s: f32,
    /// Linear drag coefficient (1/s).
    pub drag_lin: f32,
    /// Quadratic drag coefficient (1/m).
    pub drag_quad: f32,
    /// Indoor OU air-draft / surface-disturbance acceleration sigma (m/s^2).
    pub wind_sigma_m_s2: f32,
    /// Velocity tracking proportional gain converting `v_cmd` to `a_cmd` (1/s).
    pub vel_track_kp: f32,
    /// Enables 3D Gaussian aerodynamic downwash disturbance (`Hover3D`).
    pub enable_downwash: bool,
    /// Peak downwash gust acceleration (m/s^2).
    pub dw_peak_g_m_s2: f32,
    /// Horizontal downwash Gaussian radius (m).
    pub dw_r_xy_m: f32,
    /// Vertical downwash reach (m).
    pub dw_h_z_m: f32,
    /// Initial hover/drive equivalent battery endurance (s).
    pub initial_battery_s: f32,
}

impl Default for SimPhysicsConfig {
    fn default() -> Self {
        Self {
            seed: 2026_1227,
            ring_latency_ms: 5,
            pos_err_rms_m: 0.015,
            tau_act_s: 0.020,
            drag_lin: 0.25,
            drag_quad: 0.15,
            wind_sigma_m_s2: 0.04,
            vel_track_kp: 12.0,
            enable_downwash: false,
            dw_peak_g_m_s2: 2.2,
            dw_r_xy_m: 0.06,
            dw_h_z_m: 0.30,
            initial_battery_s: 300.0,
        }
    }
}

#[derive(Debug, Clone, Copy)]
struct DelayedSample {
    t_meas_ms: u32,
    pos_est: Vec3,
    vel_est: Vec3,
    yaw_rad: f32,
}

#[derive(Debug, Clone)]
struct SimNodeBody {
    node_id: NodeId,
    pos: Vec3,
    pos_prev: Vec3,
    vel: Vec3,
    yaw_rad: f32,
    a_act: Vec3,
    v_cmd: Vec3,
    bias_ou: Vec3,
    wind_ou: Vec3,
    battery_s: f64,
    sudden_stopped: bool,
    comms_killed: bool,
    comms_killed_at_ms: Option<u32>,
    ring: [DelayedSample; MAX_DELAY_STEPS],
}

/// Cumulative ground-truth physical safety telemetry collected across all 200 Hz substeps.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct SimGroundTruthStats {
    pub substeps_executed: u64,
    /// Minimum continuous segment-to-segment center distance observed between ANY pair of nodes (m).
    pub min_seg_dist_m: f32,
    /// Number of 200 Hz substep pair-events where `min_seg_dist2 < d_phys^2`.
    pub unit_collision_events: u64,
    /// Number of 200 Hz substep events where an active node collided with a comms-killed stalled node.
    pub stalled_collision_events: u64,
    /// Minimum continuous center distance between any active node and any comms-killed stalled node (m).
    pub min_dist_to_stalled_m: f32,
    /// Number of 200 Hz substep 3D downwash impingement events.
    pub downwash_events: u64,
    /// Peak physical speed reached by any node (m/s).
    pub max_speed_m_s: f32,
    /// Minimum remaining battery endurance across all nodes (s).
    pub min_battery_s: f32,
}

impl Default for SimGroundTruthStats {
    fn default() -> Self {
        Self {
            substeps_executed: 0,
            min_seg_dist_m: f32::INFINITY,
            unit_collision_events: 0,
            stalled_collision_events: 0,
            min_dist_to_stalled_m: f32::INFINITY,
            downwash_events: 0,
            max_speed_m_s: 0.0,
            min_battery_s: f32::INFINITY,
        }
    }
}

/// Physics-backed L2 [`EmbodimentAdapter`] porting `sim_core.c` into pure Rust.
#[derive(Debug, Clone)]
pub struct SimPhysicsAdapter {
    caps: CapabilityEnvelope,
    cfg: SimPhysicsConfig,
    rng: SimRng,
    nodes: Vec<SimNodeBody>,
    ring_head: usize,
    sim_time_s: f64,
    estop_latched: bool,
    last_broadcast: Option<DownlinkBroadcastFrame>,
    stats: SimGroundTruthStats,
}

impl SimPhysicsAdapter {
    pub fn new(caps: CapabilityEnvelope, cfg: SimPhysicsConfig) -> Self {
        Self {
            caps,
            cfg,
            rng: SimRng::from_seed(cfg.seed),
            nodes: Vec::new(),
            ring_head: 0,
            sim_time_s: 0.0,
            estop_latched: false,
            last_broadcast: None,
            stats: SimGroundTruthStats::default(),
        }
    }

    pub fn config(&self) -> SimPhysicsConfig {
        self.cfg
    }

    pub fn set_ring_latency_ms(&mut self, latency_ms: u32) {
        self.cfg.ring_latency_ms = latency_ms.min(((MAX_DELAY_STEPS - 1) * 5) as u32);
    }

    pub fn stats(&self) -> SimGroundTruthStats {
        self.stats
    }

    pub fn reset_stats(&mut self) {
        self.stats = SimGroundTruthStats::default();
    }

    pub fn sim_time_ms(&self) -> u32 {
        (self.sim_time_s * 1000.0).round() as u32
    }

    /// Spawns a physical node at exact ground-truth position `initial_pos` with initial OU drift
    /// and pre-populated ring-buffer history.
    pub fn spawn_node(&mut self, node_id: NodeId, initial_pos: Vec3, yaw_rad: f32) {
        let axis_sigma = f64::from(self.cfg.pos_err_rms_m) / 3.0_f64.sqrt();
        let bias_sigma = axis_sigma * 0.60_f64.sqrt();
        let bias_ou = Vec3::new(
            (self.rng.next_gauss() * bias_sigma) as f32,
            (self.rng.next_gauss() * bias_sigma) as f32,
            if self.caps.motion_kind == NodeMotionKind::Hover3D {
                (self.rng.next_gauss() * bias_sigma) as f32
            } else {
                0.0
            },
        );
        let init_sample = DelayedSample {
            t_meas_ms: self.sim_time_ms(),
            pos_est: initial_pos + bias_ou,
            vel_est: Vec3::ZERO,
            yaw_rad,
        };
        let body = SimNodeBody {
            node_id,
            pos: initial_pos,
            pos_prev: initial_pos,
            vel: Vec3::ZERO,
            yaw_rad,
            a_act: Vec3::ZERO,
            v_cmd: Vec3::ZERO,
            bias_ou,
            wind_ou: Vec3::ZERO,
            battery_s: f64::from(self.cfg.initial_battery_s),
            sudden_stopped: false,
            comms_killed: false,
            comms_killed_at_ms: None,
            ring: [init_sample; MAX_DELAY_STEPS],
        };
        if let Some(existing) = self.nodes.iter_mut().find(|n| n.node_id == node_id) {
            *existing = body;
        } else {
            self.nodes.push(body);
        }
    }

    /// Returns exact ground-truth `(pos, vel, yaw_rad)` of a node (for benchmark measurement & MCAP).
    pub fn true_state(&self, node_id: NodeId) -> Option<(Vec3, Vec3, f32)> {
        self.nodes
            .iter()
            .find(|n| n.node_id == node_id)
            .map(|n| (n.pos, n.vel, n.yaw_rad))
    }

    /// Returns all ground-truth `(node_id, pos, vel, yaw_rad, comms_killed)` tuples.
    pub fn all_true_states(&self) -> Vec<(NodeId, Vec3, Vec3, f32, bool)> {
        self.nodes
            .iter()
            .map(|n| (n.node_id, n.pos, n.vel, n.yaw_rad, n.comms_killed))
            .collect()
    }

    /// Fault injection (Bench 1): simulates sudden mechanical/ESC hard-stop mid-corridor (`v = 0`).
    pub fn inject_sudden_stop(&mut self, node_id: NodeId) -> bool {
        if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == node_id) {
            n.sudden_stopped = true;
            n.vel = Vec3::ZERO;
            n.a_act = Vec3::ZERO;
            n.v_cmd = Vec3::ZERO;
            true
        } else {
            false
        }
    }

    /// Releases a previously injected sudden stop (e.g. obstacle removed).
    pub fn clear_sudden_stop(&mut self, node_id: NodeId) -> bool {
        if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == node_id) {
            n.sudden_stopped = false;
            true
        } else {
            false
        }
    }

    /// Fault injection (Bench 3 / B09 / R2-M02): idempotently kills node radio link WITHOUT
    /// zeroing `v_cmd` at t = 0 ms! Repeated calls never reset `comms_killed_at_ms`.
    /// The disconnected node continues executing its last received velocity command until its
    /// onboard watchdog hold timeout (`onboard_watchdog_hold_ms`, default `300 ms`) expires,
    /// then brakes to a halt at guaranteed `a_brake_min` while remaining a real obstacle.
    pub fn kill_node_comms(&mut self, node_id: NodeId) -> bool {
        let now_ms = self.sim_time_ms();
        if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == node_id) {
            if n.comms_killed {
                return true;
            }
            n.comms_killed = true;
            n.comms_killed_at_ms = Some(now_ms);
            true
        } else {
            false
        }
    }

    /// Returns `true` if `node_id` currently has its radio link killed (cannot receive commands
    /// or host E-STOP broadcasts; relies solely on onboard watchdog).
    pub fn is_comms_killed(&self, node_id: NodeId) -> bool {
        self.nodes
            .iter()
            .find(|n| n.node_id == node_id)
            .map(|n| n.comms_killed)
            .unwrap_or(false)
    }

    /// Clears the simulator's E-STOP latch (M03: invoked ONLY via authorized human E-STOP reset).
    pub fn clear_estop(&mut self) {
        self.estop_latched = false;
    }

    /// Returns whether the simulator currently has E-STOP latched.
    pub fn is_estop_latched(&self) -> bool {
        self.estop_latched
    }

    /// Forces battery endurance for a specific node (for testing L3 low-battery RTB injection).
    pub fn set_node_battery_s(&mut self, node_id: NodeId, battery_s: f32) -> bool {
        if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == node_id) {
            n.battery_s = f64::from(battery_s.max(0.0));
            true
        } else {
            false
        }
    }

    pub fn last_broadcast(&self) -> Option<&DownlinkBroadcastFrame> {
        self.last_broadcast.as_ref()
    }

    fn step_substep(&mut self, dt: f64) {
        let is_3d = self.caps.motion_kind == NodeMotionKind::Hover3D;
        let n_len = self.nodes.len();

        // 1. Compute 3D Gaussian aerodynamic downwash (exact sim_core.c model).
        let mut dw_acc = vec![Vec3::ZERO; n_len];
        if is_3d && self.cfg.enable_downwash {
            let d_body = f64::from(self.caps.d_phys_m);
            let dw_r = f64::from(self.cfg.dw_r_xy_m.max(1e-3));
            let dw_h = f64::from(self.cfg.dw_h_z_m.max(1e-3));
            let dw_g = f64::from(self.cfg.dw_peak_g_m_s2);
            let r2_lim = (dw_r * 2.0) * (dw_r * 2.0);
            let inv_2sig2 = 1.0 / (2.0 * dw_r * dw_r);

            for i in 0..n_len {
                if self.nodes[i].comms_killed || self.nodes[i].sudden_stopped {
                    continue;
                }
                for j in 0..n_len {
                    if i == j || self.nodes[j].comms_killed {
                        continue;
                    }
                    let dz = f64::from(self.nodes[j].pos.z - self.nodes[i].pos.z);
                    if dz > d_body && dz < dw_h {
                        let dx = f64::from(self.nodes[i].pos.x - self.nodes[j].pos.x);
                        let dy = f64::from(self.nodes[i].pos.y - self.nodes[j].pos.y);
                        let r2 = dx * dx + dy * dy;
                        if r2 < r2_lim {
                            let atten = (-r2 * inv_2sig2).exp() * (1.0 - dz / dw_h);
                            dw_acc[i].z -= (dw_g * atten) as f32;
                            let r_xy = r2.sqrt() + 0.01;
                            dw_acc[i].x += (0.22 * dw_g * atten * (dx / r_xy)) as f32;
                            dw_acc[i].y += (0.22 * dw_g * atten * (dy / r_xy)) as f32;
                            if r2 < dw_r * dw_r && dz < 0.75 * dw_h && self.sim_time_s > 0.2 {
                                self.stats.downwash_events =
                                    self.stats.downwash_events.saturating_add(1);
                            }
                        }
                    }
                }
            }
        }

        // 2. Integrate OU drift, wind, first-order actuator lag, drag, battery, and kinematics.
        let axis_sigma = f64::from(self.cfg.pos_err_rms_m) / 3.0_f64.sqrt();
        let bias_sigma = axis_sigma * 0.60_f64.sqrt();
        let white_sigma = axis_sigma * 0.40_f64.sqrt();
        let tau_bias = 4.0_f64;
        let tau_wind = 0.6_f64;
        let b_decay = (-dt / tau_bias).exp();
        let b_noise = bias_sigma * (1.0 - b_decay * b_decay).max(0.0).sqrt();
        let w_decay = (-dt / tau_wind).exp();
        let w_noise =
            f64::from(self.cfg.wind_sigma_m_s2) * (1.0 - w_decay * w_decay).max(0.0).sqrt();

        let tau_act = f64::from(self.cfg.tau_act_s.max(0.0));
        let alpha_act = if tau_act > 1e-6 {
            (dt / (tau_act + dt)) as f32
        } else {
            1.0
        };
        let a_lim = self
            .caps
            .a_brake_min_m_s2
            .max(self.caps.a_max_m_s2)
            .max(0.1);
        let a_brake = self.caps.a_brake_min_m_s2.max(0.1);
        let next_head = (self.ring_head + 1) % MAX_DELAY_STEPS;
        self.sim_time_s += dt;
        let now_ms = self.sim_time_ms();

        for i in 0..n_len {
            let n = &mut self.nodes[i];
            n.pos_prev = n.pos;

            // Update OU drift and wind
            n.bias_ou.x =
                (f64::from(n.bias_ou.x) * b_decay + self.rng.next_gauss() * b_noise) as f32;
            n.bias_ou.y =
                (f64::from(n.bias_ou.y) * b_decay + self.rng.next_gauss() * b_noise) as f32;
            n.bias_ou.z = if is_3d {
                (f64::from(n.bias_ou.z) * b_decay + self.rng.next_gauss() * b_noise) as f32
            } else {
                0.0
            };

            n.wind_ou.x =
                (f64::from(n.wind_ou.x) * w_decay + self.rng.next_gauss() * w_noise) as f32;
            n.wind_ou.y =
                (f64::from(n.wind_ou.y) * w_decay + self.rng.next_gauss() * w_noise) as f32;
            n.wind_ou.z = if is_3d {
                (f64::from(n.wind_ou.z) * w_decay + self.rng.next_gauss() * w_noise) as f32
            } else {
                0.0
            };

            if n.sudden_stopped {
                n.vel = Vec3::ZERO;
                n.a_act = Vec3::ZERO;
            } else {
                // B09 + R2-M02: Disconnected nodes (`comms_killed`) CANNOT hear host global E-STOP!
                // They strictly coast until their own onboard watchdog (`comms_killed_at_ms +
                // onboard_watchdog_hold_ms`) trips, independent of `self.estop_latched`.
                let forced_brake = if n.comms_killed {
                    n.comms_killed_at_ms
                        .map(|t_kill| {
                            now_ms.wrapping_sub(t_kill) > self.caps.onboard_watchdog_hold_ms
                        })
                        .unwrap_or(true)
                } else {
                    self.estop_latched
                };
                let target_v = if forced_brake || n.battery_s <= 0.0 {
                    Vec3::ZERO
                } else if is_3d {
                    n.v_cmd
                } else {
                    Vec3::new(n.v_cmd.x, n.v_cmd.y, 0.0)
                };

                let dv = target_v - n.vel;
                let max_a = if forced_brake { a_brake } else { a_lim };
                let a_cmd = dv.scale(self.cfg.vel_track_kp).clamp_norm(max_a);
                n.a_act = n.a_act + (a_cmd - n.a_act).scale(alpha_act);

                let spd = n.vel.norm();
                let drag = n.vel.scale(-(self.cfg.drag_lin + self.cfg.drag_quad * spd));
                let mut a_tot = n.a_act + drag + n.wind_ou + dw_acc[i];
                if !is_3d {
                    a_tot.z = 0.0;
                }
                n.vel = n.vel + a_tot.scale(dt as f32);
                if !is_3d {
                    n.vel.z = 0.0;
                }
                if forced_brake && n.vel.norm() < 0.015 {
                    n.vel = Vec3::ZERO;
                }
                n.pos = n.pos + n.vel.scale(dt as f32);

                let horiz_spd = n.vel.xy().norm();
                if horiz_spd > 0.02 {
                    n.yaw_rad = n.vel.y.atan2(n.vel.x);
                }

                // Momentum-theory T^(3/2) battery drain
                let drain_rate = if is_3d {
                    let tx = f64::from(n.a_act.x);
                    let ty = f64::from(n.a_act.y);
                    let tz = (f64::from(n.a_act.z) + GRAVITY).max(0.0);
                    let t_ratio = (tx * tx + ty * ty + tz * tz).sqrt() / GRAVITY;
                    0.15 + 0.85 * t_ratio.powf(1.5)
                } else {
                    let v_ratio = f64::from(n.vel.norm() / self.caps.v_max_m_s.max(0.1)).min(2.0);
                    0.15 + 0.85 * (0.35 + 0.65 * v_ratio.powf(1.5))
                };
                n.battery_s = (n.battery_s - drain_rate * dt).max(0.0);
            }

            let cur_spd = n.vel.norm();
            if cur_spd > self.stats.max_speed_m_s {
                self.stats.max_speed_m_s = cur_spd;
            }
            if (n.battery_s as f32) < self.stats.min_battery_s {
                self.stats.min_battery_s = n.battery_s as f32;
            }

            // Record noisy delayed measurement into ring buffer
            let white = Vec3::new(
                (self.rng.next_gauss() * white_sigma) as f32,
                (self.rng.next_gauss() * white_sigma) as f32,
                if is_3d {
                    (self.rng.next_gauss() * white_sigma) as f32
                } else {
                    0.0
                },
            );
            let pos_est = n.pos + n.bias_ou + white;
            let v_sig = 0.015 + 1.4 * f64::from(self.cfg.pos_err_rms_m);
            let v_noise = Vec3::new(
                (self.rng.next_gauss() * v_sig * 0.577) as f32,
                (self.rng.next_gauss() * v_sig * 0.577) as f32,
                if is_3d {
                    (self.rng.next_gauss() * v_sig * 0.577) as f32
                } else {
                    0.0
                },
            );
            n.ring[next_head] = DelayedSample {
                t_meas_ms: now_ms,
                pos_est,
                vel_est: n.vel + v_noise,
                yaw_rad: n.yaw_rad,
            };
        }

        self.ring_head = next_head;

        // 3. Exact synchronous-time continuous physical collision detection (`min_sync_dist2`, B10.1).
        let d_phys2 = self.caps.d_phys_m * self.caps.d_phys_m;
        for i in 0..n_len {
            for j in (i + 1)..n_len {
                let d2 = min_sync_dist2(
                    self.nodes[i].pos_prev,
                    self.nodes[i].pos,
                    self.nodes[j].pos_prev,
                    self.nodes[j].pos,
                );
                let d = d2.sqrt();
                if d < self.stats.min_seg_dist_m {
                    self.stats.min_seg_dist_m = d;
                }
                let hit = d2 < d_phys2;
                if hit {
                    self.stats.unit_collision_events =
                        self.stats.unit_collision_events.saturating_add(1);
                }
                let one_stalled = self.nodes[i].comms_killed ^ self.nodes[j].comms_killed;
                if one_stalled {
                    if d < self.stats.min_dist_to_stalled_m {
                        self.stats.min_dist_to_stalled_m = d;
                    }
                    if hit {
                        self.stats.stalled_collision_events =
                            self.stats.stalled_collision_events.saturating_add(1);
                    }
                }
            }
        }

        self.stats.substeps_executed = self.stats.substeps_executed.saturating_add(1);
    }
}

impl EmbodimentAdapter for SimPhysicsAdapter {
    fn name(&self) -> &str {
        &self.caps.embodiment_name
    }

    fn capabilities(&self) -> &CapabilityEnvelope {
        &self.caps
    }

    fn node_ids(&self) -> Vec<NodeId> {
        self.nodes.iter().map(|n| n.node_id).collect()
    }

    fn poll_telemetry(&mut self, now_ms: u32) -> Result<Vec<NodeTelemetry>, HalError> {
        let delay_steps =
            ((self.cfg.ring_latency_ms as f64) / (SIM_PHYSICS_DT_S * 1000.0)).round() as usize;
        let clamped_delay = delay_steps.min(MAX_DELAY_STEPS - 1);
        let idx = (self.ring_head + MAX_DELAY_STEPS - clamped_delay) % MAX_DELAY_STEPS;
        let expected_t_meas = now_ms.wrapping_sub(self.cfg.ring_latency_ms);

        let mut out = Vec::with_capacity(self.nodes.len());
        for n in &self.nodes {
            if n.comms_killed {
                continue; // Lost radio link: no telemetry arrives at gateway!
            }
            let sample = n.ring[idx];
            let t_meas_ms = if self.sim_time_ms() >= self.cfg.ring_latency_ms {
                sample.t_meas_ms
            } else {
                expected_t_meas
            };
            let batt_frac =
                (n.battery_s / f64::from(self.cfg.initial_battery_s.max(1.0))).clamp(0.0, 1.0);
            let batt_mv = (3400.0 + 800.0 * batt_frac).round() as u16;
            out.push(NodeTelemetry {
                node_id: n.node_id,
                t_meas_ms,
                pos: sample.pos_est,
                vel: sample.vel_est,
                yaw_rad: sample.yaw_rad,
                batt_mv,
                batt_rem_s: n.battery_s.round().clamp(0.0, f64::from(u16::MAX)) as u16,
            });
        }
        Ok(out)
    }

    fn send_commands(&mut self, cmds: &[NodeCommand], _now_ms: u32) -> Result<(), HalError> {
        if self.estop_latched {
            for n in &mut self.nodes {
                if !n.comms_killed {
                    n.v_cmd = Vec3::ZERO;
                }
            }
            return Ok(());
        }
        for cmd in cmds {
            if let Some(n) = self.nodes.iter_mut().find(|n| n.node_id == cmd.node_id) {
                if !n.comms_killed && !n.sudden_stopped {
                    n.v_cmd = cmd.velocity;
                }
            }
        }
        Ok(())
    }

    fn send_broadcast(&mut self, frame: &DownlinkBroadcastFrame) -> Result<(), HalError> {
        if frame.is_estop() {
            self.estop_latched = true;
            // R2-M02: Only connected nodes hear the radio ESTOP broadcast; disconnected nodes
            // rely strictly on their onboard watchdog timer.
            for n in &mut self.nodes {
                if !n.comms_killed {
                    n.v_cmd = Vec3::ZERO;
                }
            }
        }
        self.last_broadcast = Some(*frame);
        Ok(())
    }

    fn emergency_stop(&mut self, _reason: &str, _now_ms: u32) -> Result<(), HalError> {
        self.estop_latched = true;
        for n in &mut self.nodes {
            if !n.comms_killed {
                n.v_cmd = Vec3::ZERO;
            }
        }
        Ok(())
    }

    fn step_world(&mut self, dt_s: f32) -> Result<(), HalError> {
        if !dt_s.is_finite() || dt_s <= 0.0 {
            return Ok(());
        }
        let substeps = ((f64::from(dt_s) / SIM_PHYSICS_DT_S).round() as usize).max(1);
        let sub_dt = f64::from(dt_s) / (substeps as f64);
        for _ in 0..substeps {
            self.step_substep(sub_dt);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rwc_swarm_core::SolverStatus;

    #[test]
    fn continuous_segment_collision_detects_fast_tunneling_pass() {
        let mut sim = SimPhysicsAdapter::new(
            CapabilityEnvelope::sim_2d_diff_drive(4),
            SimPhysicsConfig {
                pos_err_rms_m: 0.0,
                wind_sigma_m_s2: 0.0,
                tau_act_s: 0.0,
                ..SimPhysicsConfig::default()
            },
        );
        sim.spawn_node(1, Vec3::new(-0.08, 0.0, 0.0), 0.0);
        sim.spawn_node(2, Vec3::new(0.08, 0.0, 0.0), std::f32::consts::PI);

        // Drive straight into each other
        let cmds = vec![
            NodeCommand {
                node_id: 1,
                velocity: Vec3::new(1.0, 0.0, 0.0),
                diff_drive: None,
                status: SolverStatus::Feasible,
                active_constraints: 0,
                min_ttc_s: 1.0,
                chiral_applied: false,
                corridor_cbf_cap_m_s: None,
                corridor_tangent: None,
            },
            NodeCommand {
                node_id: 2,
                velocity: Vec3::new(-1.0, 0.0, 0.0),
                diff_drive: None,
                status: SolverStatus::Feasible,
                active_constraints: 0,
                min_ttc_s: 1.0,
                chiral_applied: false,
                corridor_cbf_cap_m_s: None,
                corridor_tangent: None,
            },
        ];
        sim.send_commands(&cmds, 0).unwrap();
        for _ in 0..30 {
            sim.step_world(0.02).unwrap();
        }
        assert!(sim.stats().unit_collision_events > 0);
        assert!(sim.stats().min_seg_dist_m < sim.capabilities().d_phys_m);
    }

    #[test]
    fn ring_buffer_latency_and_ou_drift_are_deterministic_for_fixed_seed() {
        let cfg = SimPhysicsConfig {
            seed: 42,
            ring_latency_ms: 100,
            pos_err_rms_m: 0.015,
            ..SimPhysicsConfig::default()
        };
        let mut s1 = SimPhysicsAdapter::new(CapabilityEnvelope::sim_2d_diff_drive(2), cfg);
        let mut s2 = SimPhysicsAdapter::new(CapabilityEnvelope::sim_2d_diff_drive(2), cfg);
        s1.spawn_node(1, Vec3::ZERO, 0.0);
        s2.spawn_node(1, Vec3::ZERO, 0.0);
        let cmd = [NodeCommand {
            node_id: 1,
            velocity: Vec3::new(0.3, 0.0, 0.0),
            diff_drive: None,
            status: SolverStatus::Feasible,
            active_constraints: 0,
            min_ttc_s: f32::INFINITY,
            chiral_applied: false,
            corridor_cbf_cap_m_s: None,
            corridor_tangent: None,
        }];
        for k in 0..20u32 {
            s1.send_commands(&cmd, k * 20).unwrap();
            s2.send_commands(&cmd, k * 20).unwrap();
            s1.step_world(0.02).unwrap();
            s2.step_world(0.02).unwrap();
        }
        let t1 = s1.poll_telemetry(400).unwrap();
        let t2 = s2.poll_telemetry(400).unwrap();
        assert_eq!(t1, t2);
        // Delayed timestamp reflects 100 ms ring buffer lag
        assert_eq!(400 - t1[0].t_meas_ms, 100);
        // Delayed position must trail true position
        let (true_pos, _, _) = s1.true_state(1).unwrap();
        assert!(t1[0].pos.x < true_pos.x);
    }

    #[test]
    fn b10_1_short_5ms_substep_perpendicular_crossing_never_misses_collision() {
        // Exact Codex counterexample: 5 ms substep, 0.5 mm travel each (v = 0.10 m/s):
        // A: (0, 0.1202) -> (0, 0.1197), B: (-0.00025, 0) -> (0.00025, 0)
        // True synchronous endpoint distance = 0.11970026 m < d_phys = 0.12 m.
        let mut sim = SimPhysicsAdapter::new(
            CapabilityEnvelope::sim_2d_diff_drive(2),
            SimPhysicsConfig {
                pos_err_rms_m: 0.0,
                wind_sigma_m_s2: 0.0,
                tau_act_s: 0.0,
                drag_lin: 0.0,
                drag_quad: 0.0,
                ..SimPhysicsConfig::default()
            },
        );
        sim.spawn_node(1, Vec3::new(0.0, 0.1202, 0.0), -std::f32::consts::FRAC_PI_2);
        sim.spawn_node(2, Vec3::new(-0.00025, 0.0, 0.0), 0.0);
        sim.nodes[0].vel = Vec3::new(0.0, -0.10, 0.0);
        sim.nodes[0].v_cmd = Vec3::new(0.0, -0.10, 0.0);
        sim.nodes[1].vel = Vec3::new(0.10, 0.0, 0.0);
        sim.nodes[1].v_cmd = Vec3::new(0.10, 0.0, 0.0);

        sim.step_world(0.005).unwrap();
        assert!(
            sim.stats().min_seg_dist_m < 0.12,
            "must detect 0.11970 m collision on 5ms/0.5mm short segment, got {}",
            sim.stats().min_seg_dist_m
        );
        assert!(sim.stats().unit_collision_events >= 1);
    }

    #[test]
    fn b09_kill_node_comms_coasts_during_watchdog_window_then_brakes_to_stop() {
        let mut sim = SimPhysicsAdapter::new(
            CapabilityEnvelope::sim_2d_diff_drive(1),
            SimPhysicsConfig {
                pos_err_rms_m: 0.0,
                wind_sigma_m_s2: 0.0,
                tau_act_s: 0.01,
                drag_lin: 0.0,
                drag_quad: 0.0,
                ..SimPhysicsConfig::default()
            },
        );
        sim.spawn_node(1, Vec3::ZERO, 0.0);
        let cmd = [NodeCommand {
            node_id: 1,
            velocity: Vec3::new(0.30, 0.0, 0.0),
            diff_drive: None,
            status: SolverStatus::Feasible,
            active_constraints: 0,
            min_ttc_s: f32::INFINITY,
            chiral_applied: false,
            corridor_cbf_cap_m_s: None,
            corridor_tangent: None,
        }];
        sim.send_commands(&cmd, 0).unwrap();
        for _ in 0..25 {
            sim.step_world(0.02).unwrap();
        }
        let (pos_at_kill, vel_at_kill, _) = sim.true_state(1).unwrap();
        assert!(vel_at_kill.x > 0.25);

        sim.kill_node_comms(1);
        // 140 ms after kill (< 300 ms onboard watchdog) -> node MUST STILL BE COASTING!
        for _ in 0..7 {
            sim.step_world(0.02).unwrap();
        }
        let (pos_mid, vel_mid, _) = sim.true_state(1).unwrap();
        assert!(
            vel_mid.x > 0.20 && pos_mid.x > pos_at_kill.x + 0.03,
            "killed node must realistically coast during watchdog window: v={:?}, dx={}",
            vel_mid,
            pos_mid.x - pos_at_kill.x
        );

        // 840 ms after kill (> 300 ms watchdog + braking) -> node MUST have braked cleanly to 0!
        for _ in 0..35 {
            sim.step_world(0.02).unwrap();
        }
        let (pos_end, vel_end, _) = sim.true_state(1).unwrap();
        assert!(
            vel_end.norm() < 0.02,
            "expected full halt after watchdog braking, got {:?}",
            vel_end
        );
        assert!(pos_end.x > pos_at_kill.x + 0.08);
    }

    #[test]
    fn r2_m02_repeated_kill_node_comms_is_idempotent_and_ignores_host_estop() {
        let mut sim = SimPhysicsAdapter::new(
            CapabilityEnvelope::sim_2d_diff_drive(2),
            SimPhysicsConfig {
                pos_err_rms_m: 0.0,
                wind_sigma_m_s2: 0.0,
                tau_act_s: 0.01,
                drag_lin: 0.0,
                drag_quad: 0.0,
                ..SimPhysicsConfig::default()
            },
        );
        sim.spawn_node(1, Vec3::ZERO, 0.0);
        sim.spawn_node(2, Vec3::new(0.0, 1.0, 0.0), 0.0);
        let cmds = [
            NodeCommand {
                node_id: 1,
                velocity: Vec3::new(0.30, 0.0, 0.0),
                diff_drive: None,
                status: SolverStatus::Feasible,
                active_constraints: 0,
                min_ttc_s: f32::INFINITY,
                chiral_applied: false,
                corridor_cbf_cap_m_s: None,
                corridor_tangent: None,
            },
            NodeCommand {
                node_id: 2,
                velocity: Vec3::new(0.30, 0.0, 0.0),
                diff_drive: None,
                status: SolverStatus::Feasible,
                active_constraints: 0,
                min_ttc_s: f32::INFINITY,
                chiral_applied: false,
                corridor_cbf_cap_m_s: None,
                corridor_tangent: None,
            },
        ];
        sim.send_commands(&cmds, 0).unwrap();
        for _ in 0..25 {
            sim.step_world(0.02).unwrap();
        }

        // Kill comms on node 1, then immediately fire host E-STOP!
        assert!(sim.kill_node_comms(1));
        assert!(sim.is_comms_killed(1));
        sim.emergency_stop("host_estop", sim.sim_time_ms()).unwrap();

        // At +140 ms (< 300 ms onboard watchdog):
        // - Connected node 2 heard host E-STOP and is braking rapidly;
        // - Disconnected node 1 CANNOT hear host E-STOP and is STILL coasting at ~0.30 m/s!
        for _ in 0..7 {
            sim.step_world(0.02).unwrap();
        }
        let (_, v1_140, _) = sim.true_state(1).unwrap();
        let (_, v2_140, _) = sim.true_state(2).unwrap();
        assert!(
            v1_140.x > 0.25,
            "disconnected node 1 must NOT telepathically obey host E-STOP: v1={:?}",
            v1_140
        );
        assert!(
            v2_140.x < 0.12,
            "connected node 2 must brake immediately on host E-STOP: v2={:?}",
            v2_140
        );

        // Repeatedly call kill_node_comms(1) every 200 ms -> MUST be idempotent (never reset timer),
        // so node 1 still halts via its onboard watchdog well before 1.0 s!
        for cycle in 0..4 {
            assert!(sim.kill_node_comms(1));
            for _ in 0..10 {
                sim.step_world(0.02).unwrap();
            }
            if cycle == 3 {
                let (_, v1_end, _) = sim.true_state(1).unwrap();
                assert!(
                    v1_end.norm() < 0.01,
                    "repeated kill_node_comms must not prevent onboard watchdog stop, v1={:?}",
                    v1_end
                );
            }
        }
    }

    #[test]
    fn downwash_perturbs_lower_3d_hover_node() {
        let mut sim = SimPhysicsAdapter::new(
            CapabilityEnvelope::sim_3d_hover(4),
            SimPhysicsConfig {
                enable_downwash: true,
                pos_err_rms_m: 0.0,
                wind_sigma_m_s2: 0.0,
                ..SimPhysicsConfig::default()
            },
        );
        sim.spawn_node(1, Vec3::new(0.0, 0.0, 0.50), 0.0);
        sim.spawn_node(2, Vec3::new(0.0, 0.0, 0.70), 0.0); // 20 cm directly above node 1 (< 30 cm dw_h_z)
        for _ in 0..25 {
            sim.step_world(0.02).unwrap();
        }
        assert!(sim.stats().downwash_events > 0);
        let (p1, _, _) = sim.true_state(1).unwrap();
        assert!(
            p1.z < 0.495,
            "lower node should experience downward gust, got z={}",
            p1.z
        );
    }
}
