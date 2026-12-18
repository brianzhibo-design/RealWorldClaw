//! Deterministic real-time control loop (50–1000 Hz, 200 Hz default), jitter histogram,
//! and lock-free E-STOP handle ([`PilotHandle`]).

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc, RwLock};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use rwc_proto::{
    find_by_key, find_by_vid_pid, msg, Frame, MpVal, MsgType, NPORT, PORT_KINDS, PORT_NAMES,
};
use serde::{Deserialize, Serialize};

use crate::kin::{self, Side, BASE_R, POSE_READY, POSE_REST};
use crate::recorder::EpisodeRecorder;
use crate::safety::{safe_bits, GuardContext, MotionRequest, SafetyLimits, SafetyMachine};
use crate::scene::{DemoPhase, GripFeedback, TabletopScene, HOVER_Z_MM, NUM_BLOCKS};
use crate::servo::{VisualServo, VisualServoConfig};
use crate::state::{
    ArmState, BaseState, BrainKind, CommandOutcome, ControlCommand, FaceExpr, FingertipKit,
    GripperState, HeadState, LoopMetrics, PortInfo, RobotSnapshot, SafetyStateName,
};
use crate::traj::{AxisInterpolator, VelocityRamp};
use crate::transport::{Transport, TransportError};

pub const DEFAULT_HZ: u32 = 200;
pub const MIN_HZ: u32 = 50;
pub const MAX_HZ: u32 = 1000;

/// Fixed-capacity ring-buffer latency/jitter tracker computing exact quantiles.
#[derive(Debug, Clone)]
pub struct JitterHistogram {
    samples: Vec<f64>,
    cap: usize,
    cursor: usize,
    filled: bool,
    pub max_us: f64,
    pub count: u64,
}

#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct Quantiles {
    pub p50: f64,
    pub p95: f64,
    pub p99: f64,
    pub max: f64,
    pub count: u64,
}

impl JitterHistogram {
    pub fn new(capacity: usize) -> Self {
        let cap = capacity.max(16);
        Self {
            samples: Vec::with_capacity(cap),
            cap,
            cursor: 0,
            filled: false,
            max_us: 0.0,
            count: 0,
        }
    }

    pub fn record_us(&mut self, value_us: f64) {
        let v = value_us.max(0.0);
        if self.samples.len() < self.cap {
            self.samples.push(v);
        } else {
            self.samples[self.cursor] = v;
            self.filled = true;
        }
        self.cursor = (self.cursor + 1) % self.cap;
        if v > self.max_us {
            self.max_us = v;
        }
        self.count += 1;
    }

    pub fn quantiles(&self) -> Quantiles {
        if self.samples.is_empty() {
            return Quantiles::default();
        }
        let mut sorted = self.samples.clone();
        sorted.sort_by(|a, b| a.total_cmp(b));
        let pick = |q: f64| -> f64 {
            let idx = ((sorted.len() - 1) as f64 * q).round() as usize;
            sorted[idx.min(sorted.len() - 1)]
        };
        Quantiles {
            p50: pick(0.50),
            p95: pick(0.95),
            p99: pick(0.99),
            max: self.max_us,
            count: self.count,
        }
    }

    pub fn is_saturated(&self) -> bool {
        self.filled
    }
}

#[derive(Debug, Clone)]
struct DemoPickState {
    phase: DemoPhase,
    block_id: String,
    target_pos_mm: [f64; 3],
    bin_slot_mm: [f64; 3],
    finray_soft_tip: bool,
    phase_sent: bool,
    phase_elapsed_s: f64,
    peak_force_n: f64,
    abort_reason: String,
}

impl Default for DemoPickState {
    fn default() -> Self {
        Self {
            phase: DemoPhase::Idle,
            block_id: String::new(),
            target_pos_mm: [0.0; 3],
            bin_slot_mm: [0.0; 3],
            finray_soft_tip: true,
            phase_sent: false,
            phase_elapsed_s: 0.0,
            peak_force_n: 0.0,
            abort_reason: String::new(),
        }
    }
}

impl DemoPickState {
    fn start(
        &mut self,
        block_id: String,
        target_pos_mm: [f64; 3],
        bin_slot_mm: [f64; 3],
        finray_soft_tip: bool,
    ) {
        self.phase = DemoPhase::OpenPre;
        self.block_id = block_id;
        self.target_pos_mm = target_pos_mm;
        self.bin_slot_mm = bin_slot_mm;
        self.finray_soft_tip = finray_soft_tip;
        self.phase_sent = false;
        self.phase_elapsed_s = 0.0;
        self.peak_force_n = 0.0;
        self.abort_reason.clear();
    }

    fn enter(&mut self, next: DemoPhase) {
        self.phase = next;
        self.phase_sent = false;
        self.phase_elapsed_s = 0.0;
    }

    fn abort(&mut self, reason: impl Into<String>) {
        if self.phase.is_running() {
            self.phase = DemoPhase::Aborted;
            self.phase_sent = false;
            self.abort_reason = reason.into();
        }
    }

    fn reset(&mut self) {
        *self = Self::default();
    }
}

/// Phase-transition telemetry sample captured by [`run_sim_demo_pick`].
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DemoPickStepLog {
    pub phase: DemoPhase,
    pub t_s: f64,
    pub tcp_mm: [f64; 3],
    pub grip_width_mm: f64,
    pub grip_force_n: f64,
    pub block_pos_mm: [f64; 3],
    pub held: bool,
    pub in_bin: bool,
}

/// Deterministic summary returned by [`run_sim_demo_pick`] (host simulation only).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DemoPickReport {
    pub success: bool,
    pub block_id: String,
    pub hz: u32,
    pub ticks: u64,
    pub elapsed_s: f64,
    pub peak_force_n: f64,
    pub force_cap_n: f64,
    pub blocks_in_bin: usize,
    pub total_blocks: usize,
    pub final_phase: DemoPhase,
    pub abort_reason: String,
    pub steps: Vec<DemoPickStepLog>,
}

/// Core synchronous controller owning safety supervisor, kinematics, interpolators, and transport.
pub struct Controller {
    transport: Box<dyn Transport>,
    safety: SafetyMachine,
    target_hz: u32,
    left_interp: AxisInterpolator<5>,
    right_interp: AxisInterpolator<5>,
    neck_interp: AxisInterpolator<2>,
    base_ramp: VelocityRamp<3>,
    base_ttl_s: f64,
    odom: [f64; 3],
    tilt_deg: f64,
    vbat_v: f64,
    left_grip: GripperState,
    right_grip: GripperState,
    face: FaceExpr,
    servo: VisualServo,
    servo_active: bool,
    locked_block: Option<String>,
    scene: TabletopScene,
    demo: DemoPickState,
    manual_sim_object: bool,
    last_contact_width: [Option<f64>; 2],
    active_brain: BrainKind,
    ports: Vec<PortInfo>,
    seq: u16,
    call_seq: u64,
    tick_count: u64,
    sim_time_us: u64,
    last_rx_age_s: f64,
    ping_accum_s: f64,
    tx_accum_s: f64,
    poll_accum_s: f64,
    ports_dirty: bool,
    arms_dirty: [bool; 2],
    neck_dirty: bool,
    base_dirty: bool,
    jitter: JitterHistogram,
    actual_hz: f64,
    recorder: Option<EpisodeRecorder>,
    last_recorded_cmd: Option<ControlCommand>,
    watchdog_enabled: bool,
}

impl Controller {
    pub fn new(transport: Box<dyn Transport>, limits: SafetyLimits, hz: u32) -> Self {
        let target_hz = hz.clamp(MIN_HZ, MAX_HZ);
        let base_ang_acc = (limits.base_accel_max_mm_s2 / BASE_R).to_degrees();
        let ports = (0..NPORT)
            .map(|i| PortInfo {
                port: i as u8,
                name: PORT_NAMES[i].to_owned(),
                kind: PORT_KINDS[i].as_str().to_owned(),
                state: "empty".to_owned(),
                module_key: None,
                model: None,
                digest_hex: None,
                latched: false,
                detail: String::new(),
            })
            .collect();
        let left_grip = GripperState {
            width_mm: 56.0,
            force_n: 0.0,
            force_cap_n: FingertipKit::Hard.force_cap_n(),
            holding: false,
            kit: FingertipKit::Hard,
        };
        let right_grip = left_grip;
        Self {
            transport,
            safety: SafetyMachine::new(limits),
            target_hz,
            left_interp: AxisInterpolator::new(
                POSE_REST,
                limits.arm_speed_max_deg_s,
                limits.arm_accel_max_deg_s2,
                limits.arm_jerk_max_deg_s3,
            ),
            right_interp: AxisInterpolator::new(
                POSE_REST,
                limits.arm_speed_max_deg_s,
                limits.arm_accel_max_deg_s2,
                limits.arm_jerk_max_deg_s3,
            ),
            neck_interp: AxisInterpolator::new(
                [0.0, 0.0],
                limits.head_speed_max_deg_s,
                360.0,
                1800.0,
            ),
            base_ramp: VelocityRamp::new([
                limits.base_accel_max_mm_s2,
                limits.base_accel_max_mm_s2,
                base_ang_acc,
            ]),
            base_ttl_s: 0.0,
            odom: [0.0; 3],
            tilt_deg: 0.0,
            vbat_v: 12.2,
            left_grip,
            right_grip,
            face: FaceExpr::Neutral,
            servo: VisualServo::new(VisualServoConfig::default()),
            servo_active: false,
            locked_block: None,
            scene: TabletopScene::new(),
            demo: DemoPickState::default(),
            manual_sim_object: false,
            last_contact_width: [Some(-1.0), Some(-1.0)],
            active_brain: BrainKind::Human,
            ports,
            seq: 0,
            call_seq: 0,
            tick_count: 0,
            sim_time_us: 0,
            last_rx_age_s: 0.0,
            ping_accum_s: 0.0,
            tx_accum_s: 0.0,
            poll_accum_s: 0.0,
            ports_dirty: true,
            arms_dirty: [false, false],
            neck_dirty: false,
            base_dirty: false,
            jitter: JitterHistogram::new(4096),
            actual_hz: f64::from(target_hz),
            recorder: None,
            last_recorded_cmd: None,
            watchdog_enabled: true,
        }
    }

    pub fn set_watchdog_enabled(&mut self, enabled: bool) {
        self.watchdog_enabled = enabled;
    }

    pub const fn target_hz(&self) -> u32 {
        self.target_hz
    }

    pub fn safety(&self) -> &SafetyMachine {
        &self.safety
    }

    pub fn scene(&self) -> &TabletopScene {
        &self.scene
    }

    pub const fn demo_phase(&self) -> DemoPhase {
        self.demo.phase
    }

    pub fn demo_abort_reason(&self) -> &str {
        &self.demo.abort_reason
    }

    pub const fn demo_peak_force_n(&self) -> f64 {
        self.demo.peak_force_n
    }

    /// Reset tabletop sandbox with a deterministic XY offset (mm) for multi-episode dataset rollouts.
    pub fn reset_scene_with_offset(&mut self, dx_mm: f64, dy_mm: f64) {
        self.demo.reset();
        self.locked_block = None;
        self.servo.clear();
        self.manual_sim_object = false;
        self.last_contact_width = [Some(-1.0), Some(-1.0)];
        self.scene.reset_with_xy_offset(dx_mm, dy_mm);
    }

    pub fn record_jitter_us(&mut self, jitter_us: f64, actual_hz: f64) {
        self.jitter.record_us(jitter_us);
        self.actual_hz = actual_hz;
    }

    fn next_seq(&mut self) -> u16 {
        self.seq = self.seq.wrapping_add(1);
        if self.seq == 0 {
            self.seq = 1;
        }
        self.seq
    }

    fn next_call_id(&mut self) -> String {
        self.call_seq += 1;
        format!("call-{}", self.call_seq)
    }

    /// Perform initial `HELLO` + `LIST_PORTS` handshake and drain immediate replies.
    pub fn connect(&mut self) -> Result<(), TransportError> {
        let s1 = self.next_seq();
        self.transport
            .send_frame(&msg::hello(s1, "rwc-pilot", env!("CARGO_PKG_VERSION")))?;
        let s2 = self.next_seq();
        self.transport.send_frame(&msg::list_ports(s2))?;
        self.ports_dirty = false;
        self.drain_rx()?;
        Ok(())
    }

    fn guard_ctx(&self) -> GuardContext {
        GuardContext {
            tilt_deg: self.tilt_deg,
            vbat_v: self.vbat_v,
            estop_hardware_pressed: !self.transport.sys_arm_latch()
                && self.safety.state_name() == crate::state::SafetyStateName::EStopped,
        }
    }

    fn tool_offset(&self, side: Side) -> f64 {
        let port = usize::from(side.wrist_port());
        match self.ports[port].module_key.as_deref() {
            Some("hand-p1") => match side {
                Side::Left => self.left_grip.kit.tcp_offset_mm(),
                Side::Right => self.right_grip.kit.tcp_offset_mm(),
            },
            Some(key) => find_by_key(key).map_or(0.0, |m| m.tcp_offset_z_mm),
            None => 0.0,
        }
    }

    fn is_loaded(&self) -> bool {
        let r_reach = kin::tcp_radius(
            self.right_interp.pos,
            Side::Right,
            self.tool_offset(Side::Right),
        );
        let l_reach = kin::tcp_radius(
            self.left_interp.pos,
            Side::Left,
            self.tool_offset(Side::Left),
        );
        let lim = self.safety.limits().reach_radius_mm;
        r_reach > lim || l_reach > lim || self.left_grip.holding || self.right_grip.holding
    }

    /// Execute an immediate E-STOP in O(1), zeroing wheels before relaxing outputs.
    pub fn execute_estop(&mut self, reason: &str) {
        let _receipt = self.safety.trigger_estop(reason);
        self.demo.abort("estop");
        self.locked_block = None;
        // Step 1: Zero wheel velocities first.
        self.base_ramp.zero_now();
        self.base_ttl_s = 0.0;
        self.base_dirty = false;
        // Step 2: Halt all trajectories and visual servo.
        self.left_interp.halt_here();
        self.right_interp.halt_here();
        self.neck_interp.halt_here();
        self.servo.clear();
        self.servo_active = false;
        self.arms_dirty = [false, false];
        self.neck_dirty = false;
        // Step 3: Relax simulated gripper grasp so any held cube drops under gravity.
        self.left_grip.force_n = 0.0;
        self.left_grip.holding = false;
        self.right_grip.force_n = 0.0;
        self.right_grip.holding = false;
        self.scene.release_all_on_estop();
        // Step 4: Notify peer to stop & relax outputs (and drop DET latch in simulation).
        let seq = self.next_seq();
        let _ = self.transport.send_frame(&msg::stop_all(seq, "human"));
        if self.transport.is_simulation() {
            let _ = self.transport.set_sim_estop(true);
        }
        self.face = FaceExpr::Alert;
    }

    /// Handle one high-level [`ControlCommand`].
    pub fn handle_command(&mut self, cmd: ControlCommand) -> CommandOutcome {
        self.last_recorded_cmd = Some(cmd.clone());
        if self.demo.phase.is_running()
            && matches!(
                cmd,
                ControlCommand::Disarm
                    | ControlCommand::StopAll { .. }
                    | ControlCommand::MoveArmJoints { .. }
                    | ControlCommand::MoveArmPose { .. }
                    | ControlCommand::NudgeTcp { .. }
                    | ControlCommand::DriveBase { .. }
                    | ControlCommand::SetGripper { .. }
                    | ControlCommand::GripUntilForce { .. }
                    | ControlCommand::LookAt { .. }
                    | ControlCommand::LookAtPoint { .. }
                    | ControlCommand::TrackTarget { .. }
                    | ControlCommand::ResetScene
                    | ControlCommand::CancelDemo
            )
        {
            self.demo.abort("manual_override");
        }
        match cmd {
            ControlCommand::Keepalive => CommandOutcome::ok("keepalive", false),
            ControlCommand::Arm => match self.safety.arm(self.guard_ctx()) {
                Ok(()) => {
                    self.last_rx_age_s = 0.0;
                    CommandOutcome::ok("armed", false)
                }
                Err(e) => CommandOutcome::err("E_SAFE_STOP", e.to_string()),
            },
            ControlCommand::Disarm => {
                self.demo.abort("disarm");
                self.locked_block = None;
                self.base_ramp.zero_now();
                self.left_interp.halt_here();
                self.right_interp.halt_here();
                self.neck_interp.halt_here();
                self.servo.clear();
                self.safety.disarm();
                let seq = self.next_seq();
                let _ = self.transport.send_frame(&msg::stop_all(seq, "human"));
                CommandOutcome::ok("disarmed", false)
            }
            ControlCommand::StopAll { reason } => {
                self.execute_estop(&reason);
                CommandOutcome::ok("emergency stop engaged", false)
            }
            ControlCommand::Resume { confirmed } => {
                if !confirmed {
                    return CommandOutcome::err("E_CONFIRM", "explicit confirmation required");
                }
                if self.transport.is_simulation() {
                    let _ = self.transport.set_sim_estop(false);
                }
                let seq = self.next_seq();
                let _ = self.transport.send_frame(&msg::port_ctrl_resume(seq));
                if self.transport.is_simulation() {
                    let _ = self.transport.press_sim_confirm();
                }
                let _ = self.drain_rx();
                let ctx = GuardContext {
                    tilt_deg: self.tilt_deg,
                    vbat_v: self.vbat_v,
                    estop_hardware_pressed: false,
                };
                match self.safety.resume_and_arm(ctx, true) {
                    Ok(()) => {
                        self.last_rx_age_s = 0.0;
                        self.face = FaceExpr::Neutral;
                        self.ports_dirty = true;
                        CommandOutcome::ok("resumed and armed", false)
                    }
                    Err(e) => CommandOutcome::err("E_SAFE_STOP", e.to_string()),
                }
            }
            ControlCommand::MoveArmJoints {
                side,
                q_deg,
                speed_deg_s,
            } => self.cmd_arm_joints(side, q_deg, speed_deg_s),
            ControlCommand::MoveArmPose {
                side,
                pose,
                speed_deg_s,
            } => match kin::named_pose(&pose) {
                Some(q) => self.cmd_arm_joints(side, q, speed_deg_s),
                None => CommandOutcome::err("E_PAYLOAD", format!("unknown pose '{pose}'")),
            },
            ControlCommand::NudgeTcp {
                side,
                dx_mm,
                dy_mm,
                dz_mm,
                speed_deg_s,
            } => {
                if !dx_mm.is_finite() || !dy_mm.is_finite() || !dz_mm.is_finite() {
                    return CommandOutcome::err("E_PAYLOAD", "non-finite nudge offset");
                }
                let q_cur = match side {
                    Side::Left => self.left_interp.target,
                    Side::Right => self.right_interp.target,
                };
                let toff = self.tool_offset(side);
                let cur = kin::arm_chain(q_cur, side, toff);
                let goal = [cur.tcp[0] + dx_mm, cur.tcp[1] + dy_mm, cur.tcp[2] + dz_mm];
                let ik = kin::arm_ik(goal, side, None, Some(q_cur), toff, Some(q_cur[4]), 100);
                if ik.pos_err_mm > 15.0 {
                    return CommandOutcome::err(
                        "E_LIMIT",
                        format!("TCP target unreachable (err {:.1} mm)", ik.pos_err_mm),
                    );
                }
                self.cmd_arm_joints(side, ik.q, speed_deg_s)
            }
            ControlCommand::DriveBase {
                vx_mm_s,
                vy_mm_s,
                wz_deg_s,
                ttl_ms,
            } => {
                let req = MotionRequest::BaseVelocity {
                    vx_mm_s,
                    vy_mm_s,
                    wz_deg_s,
                    loaded: self.is_loaded(),
                };
                match self.safety.authorize(req, self.guard_ctx()) {
                    Ok(auth) => {
                        if let MotionRequest::BaseVelocity {
                            vx_mm_s,
                            vy_mm_s,
                            wz_deg_s,
                            ..
                        } = auth.command()
                        {
                            self.base_ramp.set_target([vx_mm_s, vy_mm_s, wz_deg_s]);
                            self.base_ttl_s = f64::from(ttl_ms.clamp(50, 500)) / 1000.0;
                            self.base_dirty = true;
                        }
                        CommandOutcome::ok("base velocity updated", auth.was_clamped())
                    }
                    Err(e) => CommandOutcome::err("E_LIMIT", e.to_string()),
                }
            }
            ControlCommand::SetGripper {
                side,
                width_mm,
                speed_mm_s,
            } => self.cmd_set_gripper(side, width_mm, speed_mm_s),
            ControlCommand::GripUntilForce {
                side,
                force_n,
                speed_mm_s,
            } => self.cmd_grip_until_force(side, force_n, speed_mm_s),
            ControlCommand::SetFingertipKit { side, kit } => self.cmd_set_fingertip_kit(side, kit),
            ControlCommand::LookAt {
                yaw_deg,
                pitch_deg,
                speed_deg_s,
            } => self.cmd_look(yaw_deg, pitch_deg, speed_deg_s),
            ControlCommand::LookAtPoint {
                x_mm,
                y_mm,
                z_mm,
                speed_deg_s,
            } => {
                let (yaw, pitch) = kin::head_look_at([x_mm, y_mm, z_mm]);
                self.cmd_look(yaw, pitch, speed_deg_s)
            }
            ControlCommand::SetFace { expr } => {
                self.face = expr;
                CommandOutcome::ok(format!("face={}", expr.as_str()), false)
            }
            ControlCommand::TrackTarget { target } => {
                self.locked_block = None;
                match target {
                    Some(t) => self.servo.set_target(t),
                    None => self.servo.clear(),
                }
                CommandOutcome::ok("visual servo target updated", false)
            }
            ControlCommand::SetBrain { kind } => {
                self.active_brain = kind;
                CommandOutcome::ok(format!("brain={}", kind.label()), false)
            }
            ControlCommand::SimHotplug { port, module_key } => {
                match self.transport.hotplug(port, module_key.as_deref()) {
                    Ok(()) => {
                        self.ports_dirty = true;
                        CommandOutcome::ok(format!("port {port} updated"), false)
                    }
                    Err(e) => CommandOutcome::err("E_UNSUPPORTED", e.to_string()),
                }
            }
            ControlCommand::SimSetTilt { tilt_deg } => {
                self.tilt_deg = tilt_deg;
                if tilt_deg > self.safety.limits().tilt_no_drive_deg {
                    self.base_ramp.zero_now();
                    self.base_dirty = true;
                    if self.safety.is_armed() {
                        self.safety.enter_fault(safe_bits::TILT, "tilt_no_drive");
                    }
                }
                let _ = self.transport.set_sim_tilt(tilt_deg);
                CommandOutcome::ok(format!("tilt={tilt_deg:.1} deg"), false)
            }
            ControlCommand::SimSetObject {
                side,
                width_mm,
                stiffness_n_per_mm,
            } => {
                self.manual_sim_object = true;
                match self
                    .transport
                    .set_sim_object(side, width_mm, stiffness_n_per_mm)
                {
                    Ok(()) => CommandOutcome::ok("sim object updated", false),
                    Err(e) => CommandOutcome::err("E_UNSUPPORTED", e.to_string()),
                }
            }
            ControlCommand::StartRecording { path } => {
                let snap = self.snapshot();
                match EpisodeRecorder::create(&path, &snap) {
                    Ok(rec) => {
                        self.recorder = Some(rec);
                        CommandOutcome::ok(format!("recording to {path}"), false)
                    }
                    Err(e) => CommandOutcome::err("E_INTERNAL", format!("recorder error: {e}")),
                }
            }
            ControlCommand::StopRecording => {
                let frames = self.recorder.as_ref().map_or(0, EpisodeRecorder::frames);
                self.recorder = None;
                CommandOutcome::ok(format!("stopped recording ({frames} frames)"), false)
            }
            ControlCommand::ResetScene => {
                self.demo.reset();
                self.locked_block = None;
                self.servo.clear();
                self.manual_sim_object = false;
                self.last_contact_width = [Some(-1.0), Some(-1.0)];
                self.scene.reset();
                CommandOutcome::ok("tabletop scene reset (3 blocks restored)", false)
            }
            ControlCommand::StartDemoPick {
                block_id,
                finray_soft_tip,
            } => {
                if !self.safety.is_armed() {
                    return CommandOutcome::err(
                        "E_SAFE_STOP",
                        "arm robot first before running demo pick",
                    );
                }
                if !self.transport.is_simulation() {
                    return CommandOutcome::err(
                        "E_UNSUPPORTED",
                        "demo pick sandbox runs only in host simulation",
                    );
                }
                let target_block = match block_id.as_deref() {
                    Some(id) => self.scene.block(id),
                    None => self.scene.next_unplaced_block(),
                };
                let Some(blk) = target_block else {
                    return CommandOutcome::err(
                        "E_DONE",
                        "no unplaced block available; reset scene first",
                    );
                };
                if blk.in_bin {
                    return CommandOutcome::err(
                        "E_DONE",
                        format!("block '{}' is already inside bin_a", blk.id),
                    );
                }
                let bid = blk.id.to_owned();
                let bpos = blk.pos_mm;
                let slot = self.scene.bin().drop_slot(self.scene.blocks_in_bin());
                self.demo.start(bid.clone(), bpos, slot, finray_soft_tip);
                self.locked_block = Some(bid.clone());
                CommandOutcome::ok(format!("demo pick started for {bid}"), false)
            }
            ControlCommand::CancelDemo => {
                if self.demo.phase.is_running() {
                    self.demo.abort("cancelled");
                    self.right_interp.halt_here();
                    CommandOutcome::ok("demo pick cancelled", false)
                } else {
                    CommandOutcome::ok("demo pick idle", false)
                }
            }
            ControlCommand::LockSceneBlock { block_id } => match block_id {
                Some(id) => {
                    let Some(tb) = self.scene.detect_target_box(
                        &id,
                        self.neck_interp.pos[0],
                        self.neck_interp.pos[1],
                    ) else {
                        return CommandOutcome::err(
                            "E_PAYLOAD",
                            format!("unknown or out-of-view block '{id}'"),
                        );
                    };
                    self.locked_block = Some(id.clone());
                    self.servo.set_target(tb);
                    CommandOutcome::ok(format!("visual servo locked on {id}"), false)
                }
                None => {
                    self.locked_block = None;
                    self.servo.clear();
                    CommandOutcome::ok("visual servo target cleared", false)
                }
            },
        }
    }

    fn cmd_set_gripper(&mut self, side: Side, width_mm: f64, speed_mm_s: f64) -> CommandOutcome {
        let req = MotionRequest::GripperWidth {
            side,
            width_mm,
            speed_mm_s,
        };
        match self.safety.authorize(req, self.guard_ctx()) {
            Ok(auth) => {
                if let MotionRequest::GripperWidth {
                    width_mm,
                    speed_mm_s,
                    ..
                } = auth.command()
                {
                    let seq = self.next_seq();
                    let cid = self.next_call_id();
                    let _ = self.transport.send_frame(&msg::invoke(
                        seq,
                        side.wrist_port(),
                        "open",
                        MpVal::map([
                            ("width", MpVal::from(width_mm)),
                            ("speed", MpVal::from(speed_mm_s)),
                        ]),
                        "agent",
                        &cid,
                        None,
                    ));
                }
                CommandOutcome::ok("gripper width queued", auth.was_clamped())
            }
            Err(e) => CommandOutcome::err("E_LIMIT", e.to_string()),
        }
    }

    fn cmd_grip_until_force(
        &mut self,
        side: Side,
        force_n: f64,
        speed_mm_s: f64,
    ) -> CommandOutcome {
        let kit = match side {
            Side::Left => self.left_grip.kit,
            Side::Right => self.right_grip.kit,
        };
        let req = MotionRequest::GripperForce {
            side,
            force_n,
            speed_mm_s,
            kit,
        };
        match self.safety.authorize(req, self.guard_ctx()) {
            Ok(auth) => {
                if let MotionRequest::GripperForce {
                    force_n,
                    speed_mm_s,
                    ..
                } = auth.command()
                {
                    let seq = self.next_seq();
                    let cid = self.next_call_id();
                    let _ = self.transport.send_frame(&msg::invoke(
                        seq,
                        side.wrist_port(),
                        "close_to_force",
                        MpVal::map([
                            ("force", MpVal::from(force_n)),
                            ("speed", MpVal::from(speed_mm_s)),
                        ]),
                        "agent",
                        &cid,
                        None,
                    ));
                }
                CommandOutcome::ok("gripper force grip queued", auth.was_clamped())
            }
            Err(e) => CommandOutcome::err("E_LIMIT", e.to_string()),
        }
    }

    fn cmd_set_fingertip_kit(&mut self, side: Side, kit: FingertipKit) -> CommandOutcome {
        let seq = self.next_seq();
        let cid = self.next_call_id();
        let _ = self.transport.send_frame(&msg::invoke(
            seq,
            side.wrist_port(),
            "set_fingertip_kit",
            MpVal::map([("kit", MpVal::from(kit.as_str()))]),
            "human",
            &cid,
            None,
        ));
        let g = match side {
            Side::Left => &mut self.left_grip,
            Side::Right => &mut self.right_grip,
        };
        g.kit = kit;
        g.force_cap_n = kit.force_cap_n();
        CommandOutcome::ok(format!("fingertip kit set to {}", kit.as_str()), false)
    }

    fn cmd_arm_joints(&mut self, side: Side, q_deg: [f64; 5], speed_deg_s: f64) -> CommandOutcome {
        let (other_side, other_q) = match side {
            Side::Left => (Side::Right, self.right_interp.target),
            Side::Right => (Side::Left, self.left_interp.target),
        };
        let req = MotionRequest::ArmJoints {
            side,
            q: q_deg,
            speed_deg_s,
            tool_offset_mm: self.tool_offset(side),
            other_q,
            other_tool_mm: self.tool_offset(other_side),
        };
        match self.safety.authorize(req, self.guard_ctx()) {
            Ok(auth) => {
                if let MotionRequest::ArmJoints { q, speed_deg_s, .. } = auth.command() {
                    match side {
                        Side::Left => {
                            self.left_interp.set_target(q, speed_deg_s);
                            self.arms_dirty[0] = true;
                        }
                        Side::Right => {
                            self.right_interp.set_target(q, speed_deg_s);
                            self.arms_dirty[1] = true;
                        }
                    }
                }
                CommandOutcome::ok("arm target updated", auth.was_clamped())
            }
            Err(e) => CommandOutcome::err("E_LIMIT", e.to_string()),
        }
    }

    fn cmd_look(&mut self, yaw_deg: f64, pitch_deg: f64, speed_deg_s: f64) -> CommandOutcome {
        let req = MotionRequest::NeckLook {
            yaw_deg,
            pitch_deg,
            speed_deg_s,
        };
        match self.safety.authorize(req, self.guard_ctx()) {
            Ok(auth) => {
                if let MotionRequest::NeckLook {
                    yaw_deg,
                    pitch_deg,
                    speed_deg_s,
                } = auth.command()
                {
                    self.neck_interp
                        .set_target([yaw_deg, pitch_deg], speed_deg_s);
                    self.neck_dirty = true;
                }
                CommandOutcome::ok("neck target updated", auth.was_clamped())
            }
            Err(e) => CommandOutcome::err("E_LIMIT", e.to_string()),
        }
    }

    /// Advance one deterministic control tick of `dt_s` seconds.
    pub fn step_once(&mut self, dt_s: f64) -> Result<(), TransportError> {
        let dt = dt_s.clamp(1e-4, 0.05);
        self.tick_count += 1;
        self.sim_time_us = self.sim_time_us.saturating_add((dt * 1_000_000.0) as u64);
        self.last_rx_age_s += dt;
        self.ping_accum_s += dt;
        self.tx_accum_s += dt;
        self.poll_accum_s += dt;

        // 1. Keepalive PING every 250 ms (matching `core_client.py`).
        if self.ping_accum_s >= 0.25 {
            self.ping_accum_s = 0.0;
            let seq = self.next_seq();
            self.transport
                .send_frame(&msg::ping(seq, self.sim_time_us))?;
        }

        // 2. Refresh port list on demand.
        if self.ports_dirty {
            self.ports_dirty = false;
            let seq = self.next_seq();
            self.transport.send_frame(&msg::list_ports(seq))?;
        }

        // 3. Advance in-process sim and poll incoming frames.
        self.transport.step(dt);
        self.drain_rx()?;

        // 4. Watchdog check.
        if self.watchdog_enabled
            && !self
                .safety
                .check_watchdog((self.last_rx_age_s * 1000.0) as u64)
        {
            self.demo.abort("watchdog");
            self.base_ramp.zero_now();
            self.left_interp.halt_here();
            self.right_interp.halt_here();
            self.neck_interp.halt_here();
            let seq = self.next_seq();
            let _ = self.transport.send_frame(&msg::stop_all(seq, "human"));
        }

        // 5. Visual servoing & smooth interpolators (only move when Armed).
        if self.safety.is_armed() {
            if let Some(id) = self.locked_block.as_deref() {
                if let Some(tb) = self.scene.detect_target_box(
                    id,
                    self.neck_interp.pos[0],
                    self.neck_interp.pos[1],
                ) {
                    self.servo.set_target(tb);
                }
            }
            let so = self.servo.step(dt);
            self.servo_active = so.active;
            if so.active && (so.neck_yaw_deg_s.abs() > 1e-4 || so.neck_pitch_deg_s.abs() > 1e-4) {
                let (ny, np) = kin::clamp_neck(
                    self.neck_interp.target[0] + so.neck_yaw_deg_s * dt,
                    self.neck_interp.target[1] + so.neck_pitch_deg_s * dt,
                );
                self.neck_interp
                    .set_target([ny, np], self.safety.limits().head_speed_max_deg_s);
                self.neck_dirty = true;
            }
            self.left_interp.step(dt);
            self.right_interp.step(dt);
            self.neck_interp.step(dt);

            if self.base_ttl_s > 0.0 {
                self.base_ttl_s -= dt;
                if self.base_ttl_s <= 0.0 {
                    self.base_ramp.set_target([0.0; 3]);
                    self.base_dirty = true;
                }
            }
            self.base_ramp.step(dt);
            let yaw = self.odom[2].to_radians();
            let (sy, cy) = yaw.sin_cos();
            let [vx, vy, wz] = self.base_ramp.current;
            self.odom[0] += (vx * cy - vy * sy) * dt;
            self.odom[1] += (vx * sy + vy * cy) * dt;
            self.odom[2] += wz * dt;

            // Emit wire commands at up to 50 Hz when setpoints are changing.
            if self.tx_accum_s >= 0.02 {
                self.tx_accum_s = 0.0;
                self.flush_wire_commands()?;
            }
        } else {
            self.servo_active = false;
            self.base_ramp.zero_now();
        }

        // 6. Advance zero-allocation tabletop physics sandbox & couple contact feedback to sim.
        let left_tcp = kin::arm_chain(
            self.left_interp.pos,
            Side::Left,
            self.tool_offset(Side::Left),
        )
        .tcp;
        let right_tcp = kin::arm_chain(
            self.right_interp.pos,
            Side::Right,
            self.tool_offset(Side::Right),
        )
        .tcp;
        let estop_active = self.safety.state_name() == SafetyStateName::EStopped;
        let fb = self.scene.step(
            dt,
            left_tcp,
            GripFeedback {
                width_mm: self.left_grip.width_mm,
                force_n: self.left_grip.force_n,
                holding: self.left_grip.holding,
            },
            right_tcp,
            GripFeedback {
                width_mm: self.right_grip.width_mm,
                force_n: self.right_grip.force_n,
                holding: self.right_grip.holding,
            },
            estop_active,
        );
        if self.transport.is_simulation() && !self.manual_sim_object {
            if self.last_contact_width[0] != fb.left_contact_width_mm {
                self.last_contact_width[0] = fb.left_contact_width_mm;
                let _ = self.transport.set_sim_object(
                    Side::Left,
                    fb.left_contact_width_mm,
                    fb.left_stiffness_n_per_mm,
                );
            }
            if self.last_contact_width[1] != fb.right_contact_width_mm {
                self.last_contact_width[1] = fb.right_contact_width_mm;
                let _ = self.transport.set_sim_object(
                    Side::Right,
                    fb.right_contact_width_mm,
                    fb.right_stiffness_n_per_mm,
                );
            }
        }

        // 7. Advance local 200 Hz autonomous demo pick state machine (zero cloud API).
        if self.safety.is_armed() && self.demo.phase.is_running() {
            self.step_demo_pick(dt, right_tcp);
        }

        // 8. Poll gripper & base feedback (50 Hz in host sim, 20 Hz on hardware).
        let poll_period = if self.transport.is_simulation() {
            0.02
        } else {
            0.05
        };
        if self.poll_accum_s >= poll_period {
            self.poll_accum_s = 0.0;
            for port in [3u8, 4u8, 5u8] {
                if self.ports[usize::from(port)].state == "ready" {
                    let seq = self.next_seq();
                    let _ = self
                        .transport
                        .send_frame(&msg::read_props(seq, port, &[], "human"));
                }
            }
        }

        // 9. Record episode line if active.
        if self.recorder.is_some() {
            let snap = self.snapshot();
            let cmd = self.last_recorded_cmd.take();
            if let Some(rec) = self.recorder.as_mut() {
                if rec.write_step(&snap, cmd.as_ref()).is_err() {
                    self.recorder = None;
                }
            }
        } else {
            self.last_recorded_cmd = None;
        }

        Ok(())
    }

    fn step_demo_pick(&mut self, dt: f64, right_tcp: [f64; 3]) {
        self.demo.phase_elapsed_s += dt;
        if self.right_grip.force_n > self.demo.peak_force_n {
            self.demo.peak_force_n = self.right_grip.force_n;
        }
        let block_id = self.demo.block_id.clone();
        let Some(blk_copy) = self.scene.block(&block_id).copied() else {
            self.demo.abort("target block disappeared");
            return;
        };
        let toff = self.tool_offset(Side::Right);

        match self.demo.phase {
            DemoPhase::OpenPre => {
                if !self.demo.phase_sent {
                    self.demo.phase_sent = true;
                    if self.demo.finray_soft_tip && self.right_grip.kit != FingertipKit::FinRay {
                        self.cmd_set_fingertip_kit(Side::Right, FingertipKit::FinRay);
                    }
                    let out = self.cmd_set_gripper(Side::Right, 56.0, 40.0);
                    if !out.ok {
                        self.demo.abort(out.message);
                        return;
                    }
                    let (yaw, pitch) = kin::head_look_at(blk_copy.pos_mm);
                    let _ = self.cmd_look(yaw, pitch, 75.0);
                }
                if self.right_grip.width_mm >= 50.0 && self.demo.phase_elapsed_s >= 0.04 {
                    self.demo.target_pos_mm = blk_copy.pos_mm;
                    self.demo.enter(DemoPhase::ApproachAbove);
                } else if self.demo.phase_elapsed_s > 2.5 {
                    self.demo.abort("timeout opening gripper");
                }
            }
            DemoPhase::ApproachAbove => {
                let hover = [
                    self.demo.target_pos_mm[0],
                    self.demo.target_pos_mm[1],
                    HOVER_Z_MM,
                ];
                if !self.demo.phase_sent {
                    self.demo.phase_sent = true;
                    let ik = kin::arm_ik(
                        hover,
                        Side::Right,
                        None,
                        Some(self.right_interp.pos),
                        toff,
                        Some(0.0),
                        120,
                    );
                    if ik.pos_err_mm > 5.0 {
                        self.demo
                            .abort(format!("hover IK unreachable ({:.1} mm)", ik.pos_err_mm));
                        return;
                    }
                    let out = self.cmd_arm_joints(Side::Right, ik.q, 55.0);
                    if !out.ok {
                        self.demo.abort(out.message);
                        return;
                    }
                }
                let err = kin::norm3(kin::sub3(right_tcp, hover));
                if !self.right_interp.is_moving(0.25) && err < 4.0 {
                    self.demo.enter(DemoPhase::Descend);
                } else if self.demo.phase_elapsed_s > 6.0 {
                    self.demo.abort("timeout approaching hover");
                }
            }
            DemoPhase::Descend => {
                let pick = blk_copy.pos_mm;
                if !self.demo.phase_sent {
                    self.demo.phase_sent = true;
                    self.demo.target_pos_mm = pick;
                    let ik = kin::arm_ik(
                        pick,
                        Side::Right,
                        None,
                        Some(self.right_interp.pos),
                        toff,
                        Some(0.0),
                        120,
                    );
                    if ik.pos_err_mm > 5.0 {
                        self.demo
                            .abort(format!("pick IK unreachable ({:.1} mm)", ik.pos_err_mm));
                        return;
                    }
                    let out = self.cmd_arm_joints(Side::Right, ik.q, 45.0);
                    if !out.ok {
                        self.demo.abort(out.message);
                        return;
                    }
                }
                let err = kin::norm3(kin::sub3(right_tcp, self.demo.target_pos_mm));
                if !self.right_interp.is_moving(0.25) && err < 4.0 {
                    self.demo.enter(DemoPhase::Grasp);
                } else if self.demo.phase_elapsed_s > 5.0 {
                    self.demo.abort("timeout descending to block");
                }
            }
            DemoPhase::Grasp => {
                if !self.demo.phase_sent {
                    self.demo.phase_sent = true;
                    let target_force = 6.0_f64.min(self.right_grip.force_cap_n);
                    let out = self.cmd_grip_until_force(Side::Right, target_force, 35.0);
                    if !out.ok {
                        self.demo.abort(out.message);
                        return;
                    }
                }
                if blk_copy.held_by == Some(Side::Right) && self.right_grip.force_n >= 4.5 {
                    self.demo.enter(DemoPhase::Lift);
                } else if self.demo.phase_elapsed_s > 4.0 {
                    self.demo.abort("timeout establishing force-limited grasp");
                }
            }
            DemoPhase::Lift => {
                let lift = [
                    self.demo.target_pos_mm[0],
                    self.demo.target_pos_mm[1],
                    HOVER_Z_MM,
                ];
                if !self.demo.phase_sent {
                    self.demo.phase_sent = true;
                    let ik = kin::arm_ik(
                        lift,
                        Side::Right,
                        None,
                        Some(self.right_interp.pos),
                        toff,
                        Some(0.0),
                        120,
                    );
                    if ik.pos_err_mm > 5.0 {
                        self.demo.abort("lift IK unreachable");
                        return;
                    }
                    let out = self.cmd_arm_joints(Side::Right, ik.q, 50.0);
                    if !out.ok {
                        self.demo.abort(out.message);
                        return;
                    }
                }
                if blk_copy.held_by != Some(Side::Right) {
                    self.demo.abort("block slipped during lift");
                    return;
                }
                if !self.right_interp.is_moving(0.25) && right_tcp[2] >= HOVER_Z_MM - 5.0 {
                    self.demo.enter(DemoPhase::TransitBin);
                } else if self.demo.phase_elapsed_s > 5.0 {
                    self.demo.abort("timeout lifting block");
                }
            }
            DemoPhase::TransitBin => {
                let drop_pt = self.demo.bin_slot_mm;
                if !self.demo.phase_sent {
                    self.demo.phase_sent = true;
                    let (yaw, pitch) = kin::head_look_at(drop_pt);
                    let _ = self.cmd_look(yaw, pitch, 75.0);
                    let ik = kin::arm_ik(
                        drop_pt,
                        Side::Right,
                        None,
                        Some(self.right_interp.pos),
                        toff,
                        Some(0.0),
                        120,
                    );
                    if ik.pos_err_mm > 5.0 {
                        self.demo.abort("bin slot IK unreachable");
                        return;
                    }
                    let out = self.cmd_arm_joints(Side::Right, ik.q, 50.0);
                    if !out.ok {
                        self.demo.abort(out.message);
                        return;
                    }
                }
                if blk_copy.held_by != Some(Side::Right) {
                    self.demo.abort("block slipped during transit");
                    return;
                }
                let err = kin::norm3(kin::sub3(right_tcp, drop_pt));
                if !self.right_interp.is_moving(0.25) && err < 4.0 {
                    self.demo.enter(DemoPhase::Release);
                } else if self.demo.phase_elapsed_s > 6.0 {
                    self.demo.abort("timeout transiting to bin_a");
                }
            }
            DemoPhase::Release => {
                if !self.demo.phase_sent {
                    self.demo.phase_sent = true;
                    let out = self.cmd_set_gripper(Side::Right, 56.0, 40.0);
                    if !out.ok {
                        self.demo.abort(out.message);
                        return;
                    }
                }
                if blk_copy.held_by.is_none() && blk_copy.in_bin {
                    self.demo.enter(DemoPhase::Retreat);
                } else if self.demo.phase_elapsed_s > 2.5 {
                    self.demo
                        .abort("timeout waiting for block to settle in bin_a");
                }
            }
            DemoPhase::Retreat => {
                if !self.demo.phase_sent {
                    self.demo.phase_sent = true;
                    self.locked_block = None;
                    self.servo.clear();
                    let _ = self.cmd_arm_joints(Side::Right, POSE_READY, 55.0);
                }
                if !self.right_interp.is_moving(0.5) || self.demo.phase_elapsed_s > 4.0 {
                    self.demo.phase = DemoPhase::Complete;
                    self.demo.phase_sent = false;
                }
            }
            DemoPhase::Idle | DemoPhase::Complete | DemoPhase::Aborted => {}
        }
    }

    fn flush_wire_commands(&mut self) -> Result<(), TransportError> {
        if self.arms_dirty[0] || self.left_interp.is_moving(0.05) {
            self.arms_dirty[0] = self.left_interp.is_moving(0.05);
            let q = self.left_interp.target;
            let spd = self.left_interp.v_max;
            self.send_arm_frame(Side::Left, q, spd)?;
        }
        if self.arms_dirty[1] || self.right_interp.is_moving(0.05) {
            self.arms_dirty[1] = self.right_interp.is_moving(0.05);
            let q = self.right_interp.target;
            let spd = self.right_interp.v_max;
            self.send_arm_frame(Side::Right, q, spd)?;
        }
        if self.neck_dirty || self.neck_interp.is_moving(0.05) {
            self.neck_dirty = self.neck_interp.is_moving(0.05);
            let seq = self.next_seq();
            let cid = self.next_call_id();
            self.transport.send_frame(&msg::invoke(
                seq,
                0,
                "look",
                MpVal::map([
                    ("yaw", MpVal::from(self.neck_interp.target[0])),
                    ("pitch", MpVal::from(self.neck_interp.target[1])),
                    ("speed", MpVal::from(self.neck_interp.v_max)),
                ]),
                "agent",
                &cid,
                None,
            ))?;
        }
        let v_mag = self.base_ramp.current[0].abs()
            + self.base_ramp.current[1].abs()
            + self.base_ramp.current[2].abs();
        if self.base_dirty || v_mag > 0.1 {
            self.base_dirty = v_mag > 0.1;
            let [vx, vy, wz] = self.base_ramp.current;
            let seq = self.next_seq();
            let cid = self.next_call_id();
            self.transport.send_frame(&msg::invoke(
                seq,
                3,
                "set_velocity",
                MpVal::map([
                    ("vx", MpVal::from(vx)),
                    ("vy", MpVal::from(vy)),
                    ("wz", MpVal::from(wz)),
                    (
                        "accel",
                        MpVal::from(self.safety.limits().base_accel_max_mm_s2),
                    ),
                    ("ttl_ms", MpVal::from(200.0)),
                ]),
                "agent",
                &cid,
                None,
            ))?;
        }
        Ok(())
    }

    fn send_arm_frame(
        &mut self,
        side: Side,
        q: [f64; 5],
        speed: f64,
    ) -> Result<(), TransportError> {
        let seq = self.next_seq();
        let cid = self.next_call_id();
        self.transport.send_frame(&msg::invoke(
            seq,
            side.shoulder_port(),
            "move_joints",
            MpVal::map([
                ("s1", MpVal::from(q[0])),
                ("s2", MpVal::from(q[1])),
                ("s3", MpVal::from(q[2])),
                ("s4", MpVal::from(q[3])),
                ("s5", MpVal::from(q[4])),
                ("speed", MpVal::from(speed)),
                ("duration_ms", MpVal::from(200.0)),
            ]),
            "agent",
            &cid,
            None,
        ))
    }

    fn drain_rx(&mut self) -> Result<(), TransportError> {
        let frames = self.transport.poll_frames()?;
        if !frames.is_empty() {
            self.last_rx_age_s = 0.0;
        }
        for fr in frames {
            self.ingest_frame(fr);
        }
        Ok(())
    }

    fn ingest_frame(&mut self, fr: Frame) {
        let Some(kind) = fr.kind() else { return };
        match kind {
            MsgType::Ports => {
                if let Some(arr) = fr.payload.get("ports").and_then(MpVal::as_arr) {
                    for item in arr {
                        let Some(idx) = item
                            .get("port")
                            .and_then(MpVal::as_i64)
                            .and_then(|v| usize::try_from(v).ok())
                            .filter(|&i| i < NPORT)
                        else {
                            continue;
                        };
                        let state = item
                            .get("state")
                            .and_then(MpVal::as_str)
                            .unwrap_or("empty")
                            .to_owned();
                        let model = item.get("model").and_then(MpVal::as_str).map(str::to_owned);
                        let vid = item.get("vid").and_then(MpVal::as_u64).map(|v| v as u16);
                        let pid = item.get("pid").and_then(MpVal::as_u64).map(|v| v as u16);
                        let module_key = match (vid, pid) {
                            (Some(v), Some(p)) => find_by_vid_pid(v, p).map(|m| m.key.to_owned()),
                            _ => None,
                        };
                        let digest_hex = item.get("digest").and_then(MpVal::as_bin).map(to_hex);
                        let detail = item
                            .get("detail")
                            .and_then(MpVal::as_str)
                            .unwrap_or("")
                            .to_owned();
                        let slot = &mut self.ports[idx];
                        slot.state = state;
                        slot.model = model;
                        slot.module_key = module_key;
                        slot.digest_hex = digest_hex;
                        slot.detail = detail;
                        slot.latched = self.transport.port_latched(idx as u8);
                    }
                }
                if let Some(core) = fr.payload.get("core") {
                    if let Some(vb) = core.get("vbat").and_then(MpVal::as_f64) {
                        self.vbat_v = vb;
                    }
                    if core.get("estop").and_then(MpVal::as_bool) == Some(true) {
                        let _ = self.safety.trigger_estop("core_estop");
                    }
                }
            }
            MsgType::ReadResult => {
                let Some(port) = fr.payload.get("port").and_then(MpVal::as_i64) else {
                    return;
                };
                let Some(vals) = fr.payload.get("values") else {
                    return;
                };
                match port {
                    3 => {
                        if let Some(t) = vals.get("tilt").and_then(MpVal::as_f64) {
                            self.tilt_deg = t;
                        }
                    }
                    4 | 5 => {
                        let g = if port == 4 {
                            &mut self.right_grip
                        } else {
                            &mut self.left_grip
                        };
                        if let Some(w) = vals.get("opening").and_then(MpVal::as_f64) {
                            g.width_mm = w;
                        }
                        if let Some(f) = vals.get("grip_force").and_then(MpVal::as_f64) {
                            g.force_n = f;
                        }
                        if let Some(h) = vals.get("holding").and_then(MpVal::as_bool) {
                            g.holding = h;
                        }
                        if let Some(k) = vals.get("fingertip_kit").and_then(MpVal::as_str) {
                            g.kit = if k == "finray" {
                                FingertipKit::FinRay
                            } else {
                                FingertipKit::Hard
                            };
                            g.force_cap_n = g.kit.force_cap_n();
                        }
                    }
                    _ => {}
                }
            }
            MsgType::Event => {
                if let Some(ev) = fr.payload.get("event").and_then(MpVal::as_str) {
                    match ev {
                        "port_attached" | "port_detached" => self.ports_dirty = true,
                        "estop_pressed" => {
                            let _ = self.safety.trigger_estop("core_estop_event");
                        }
                        "host_timeout" => {
                            self.safety
                                .enter_fault(safe_bits::HOST_TIMEOUT, "core_host_timeout");
                        }
                        _ => {}
                    }
                }
            }
            _ => {}
        }
    }

    /// Build a complete immutable [`RobotSnapshot`].
    pub fn snapshot(&self) -> RobotSnapshot {
        let lt = self.tool_offset(Side::Left);
        let rt = self.tool_offset(Side::Right);
        let lc = kin::arm_chain(self.left_interp.pos, Side::Left, lt);
        let rc = kin::arm_chain(self.right_interp.pos, Side::Right, rt);
        let [vx, vy, wz] = self.base_ramp.current;
        let q = self.jitter.quantiles();
        RobotSnapshot {
            seq: self.tick_count,
            t_us: self.sim_time_us,
            simulation: self.transport.is_simulation(),
            transport_name: self.transport.name().to_owned(),
            safety_state: self.safety.state_name(),
            safety_flags: self.safety.active_flags(),
            safety_reason: self.safety.reason().to_owned(),
            sys_arm_latch: self.transport.sys_arm_latch(),
            vbat_v: self.vbat_v,
            active_brain: self.active_brain,
            recording: self.recorder.is_some(),
            recorded_frames: self.recorder.as_ref().map_or(0, EpisodeRecorder::frames),
            left_arm: ArmState {
                q_deg: self.left_interp.pos,
                dq_deg_s: self.left_interp.vel,
                target_deg: self.left_interp.target,
                tcp_mm: lc.tcp,
                elbow_mm: lc.elbow,
                wrist_mm: lc.wrist,
                tool_offset_mm: lt,
                moving: self.left_interp.is_moving(0.05),
            },
            right_arm: ArmState {
                q_deg: self.right_interp.pos,
                dq_deg_s: self.right_interp.vel,
                target_deg: self.right_interp.target,
                tcp_mm: rc.tcp,
                elbow_mm: rc.elbow,
                wrist_mm: rc.wrist,
                tool_offset_mm: rt,
                moving: self.right_interp.is_moving(0.05),
            },
            left_gripper: self.left_grip,
            right_gripper: self.right_grip,
            base: BaseState {
                odom_x_mm: self.odom[0],
                odom_y_mm: self.odom[1],
                odom_yaw_deg: self.odom[2],
                vx_mm_s: vx,
                vy_mm_s: vy,
                wz_deg_s: wz,
                tilt_deg: self.tilt_deg,
                wheel_rim_mm_s: kin::wheel_speeds(vx, vy, wz),
            },
            head: HeadState {
                yaw_deg: self.neck_interp.pos[0],
                pitch_deg: self.neck_interp.pos[1],
                face: self.face,
            },
            servo_target: self.servo.target(),
            servo_active: self.servo_active,
            ports: self.ports.clone(),
            metrics: LoopMetrics {
                target_hz: self.target_hz,
                actual_hz: self.actual_hz,
                tick_count: self.tick_count,
                jitter_p50_us: q.p50,
                jitter_p95_us: q.p95,
                jitter_p99_us: q.p99,
                jitter_max_us: q.max,
            },
            scene: self.scene.snapshot(
                self.neck_interp.pos[0],
                self.neck_interp.pos[1],
                self.locked_block.as_deref(),
                self.demo.phase,
                self.demo.peak_force_n,
            ),
        }
    }
}

/// Run a deterministic headless 200 Hz FinRay soft-tip (`<= 8.0 N`) pick-and-place cycle
/// in host simulation (`SimTransport`) and return phase/force telemetry.
pub fn run_sim_demo_pick(hz: u32) -> DemoPickReport {
    let hz = hz.clamp(MIN_HZ, MAX_HZ);
    let dt = 1.0 / f64::from(hz);
    let mut ctrl = Controller::new(
        Box::new(crate::sim::SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        hz,
    );
    let _ = ctrl.connect();
    let _ = ctrl.handle_command(ControlCommand::Arm);
    let block_id = "red_cube".to_owned();
    let start_out = ctrl.handle_command(ControlCommand::StartDemoPick {
        block_id: Some(block_id.clone()),
        finray_soft_tip: true,
    });

    let mut steps = Vec::new();
    let mut last_phase = DemoPhase::Idle;
    let max_ticks = u64::from(hz) * 20;
    let mut ticks = 0u64;

    if start_out.ok {
        while ticks < max_ticks {
            let phase = ctrl.demo_phase();
            if phase != last_phase {
                let snap = ctrl.snapshot();
                let b = snap.scene.blocks.iter().find(|b| b.id == block_id);
                steps.push(DemoPickStepLog {
                    phase,
                    t_s: ticks as f64 * dt,
                    tcp_mm: snap.right_arm.tcp_mm,
                    grip_width_mm: snap.right_gripper.width_mm,
                    grip_force_n: snap.right_gripper.force_n,
                    block_pos_mm: b.map_or([0.0; 3], |x| x.pos_mm),
                    held: b.is_some_and(|x| x.held_by.is_some()),
                    in_bin: b.is_some_and(|x| x.in_bin),
                });
                last_phase = phase;
            }
            if matches!(phase, DemoPhase::Complete | DemoPhase::Aborted) {
                break;
            }
            if ctrl.step_once(dt).is_err() {
                break;
            }
            ticks += 1;
        }
    }

    let snap = ctrl.snapshot();
    let blk = snap.scene.blocks.iter().find(|b| b.id == block_id);
    let settled = blk.is_some_and(|b| b.in_bin && b.held_by.is_none());
    let peak = ctrl.demo_peak_force_n();
    let cap = FingertipKit::FinRay.force_cap_n();
    let final_phase = ctrl.demo_phase();
    let success = start_out.ok
        && final_phase == DemoPhase::Complete
        && settled
        && snap.scene.blocks_in_bin >= 1
        && peak <= cap + 1e-9;

    DemoPickReport {
        success,
        block_id,
        hz,
        ticks,
        elapsed_s: ticks as f64 * dt,
        peak_force_n: peak,
        force_cap_n: cap,
        blocks_in_bin: snap.scene.blocks_in_bin,
        total_blocks: NUM_BLOCKS,
        final_phase,
        abort_reason: if start_out.ok {
            ctrl.demo_abort_reason().to_owned()
        } else {
            start_out.message
        },
        steps,
    }
}

fn to_hex(bytes: &[u8]) -> String {
    use std::fmt::Write;
    let mut s = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        let _ = write!(&mut s, "{b:02x}");
    }
    s
}

/// Hybrid monotonic sleep + spin-yield pacing until `deadline`.
pub fn sleep_until_precise(deadline: Instant) {
    let spin_guard = Duration::from_micros(300);
    loop {
        let now = Instant::now();
        if now >= deadline {
            break;
        }
        let rem = deadline - now;
        if rem > spin_guard {
            thread::sleep(rem - spin_guard);
        } else {
            thread::yield_now();
        }
    }
}

struct Envelope {
    cmd: ControlCommand,
    reply: Option<mpsc::SyncSender<CommandOutcome>>,
}

/// Cloneable thread-safe handle to a running [`PilotRuntime`].
#[derive(Clone)]
pub struct PilotHandle {
    tx: mpsc::Sender<Envelope>,
    snapshot: Arc<RwLock<RobotSnapshot>>,
    urgent_estop: Arc<AtomicBool>,
    shutdown: Arc<AtomicBool>,
}

impl PilotHandle {
    pub fn snapshot(&self) -> RobotSnapshot {
        self.snapshot
            .read()
            .expect("snapshot lock not poisoned")
            .clone()
    }

    /// O(1) lock-free E-STOP trigger that bypasses the command queue.
    pub fn estop_now(&self, reason: impl Into<String>) {
        self.urgent_estop.store(true, Ordering::SeqCst);
        let _ = self.tx.send(Envelope {
            cmd: ControlCommand::StopAll {
                reason: reason.into(),
            },
            reply: None,
        });
    }

    /// Send a command and wait briefly for its outcome.
    pub fn call(&self, cmd: ControlCommand) -> CommandOutcome {
        if let ControlCommand::StopAll { ref reason } = cmd {
            self.urgent_estop.store(true, Ordering::SeqCst);
            let _ = reason;
        }
        let (rtx, rrx) = mpsc::sync_channel(1);
        if self
            .tx
            .send(Envelope {
                cmd,
                reply: Some(rtx),
            })
            .is_err()
        {
            return CommandOutcome::err("E_INTERNAL", "control loop exited");
        }
        rrx.recv_timeout(Duration::from_secs(2))
            .unwrap_or_else(|_| CommandOutcome::err("E_TIMEOUT", "control loop reply timed out"))
    }

    pub fn send_fire_and_forget(&self, cmd: ControlCommand) {
        if matches!(cmd, ControlCommand::StopAll { .. }) {
            self.urgent_estop.store(true, Ordering::SeqCst);
        }
        let _ = self.tx.send(Envelope { cmd, reply: None });
    }

    pub fn stop(&self) {
        self.shutdown.store(true, Ordering::SeqCst);
    }
}

/// Owns the background deterministic control thread.
pub struct PilotRuntime {
    handle: PilotHandle,
    join: Option<JoinHandle<()>>,
}

impl PilotRuntime {
    pub fn spawn(mut controller: Controller) -> Result<Self, TransportError> {
        controller.connect()?;
        let initial = controller.snapshot();
        let snapshot = Arc::new(RwLock::new(initial));
        let urgent_estop = Arc::new(AtomicBool::new(false));
        let shutdown = Arc::new(AtomicBool::new(false));
        let (tx, rx) = mpsc::channel::<Envelope>();

        let snap_bg = Arc::clone(&snapshot);
        let estop_bg = Arc::clone(&urgent_estop);
        let stop_bg = Arc::clone(&shutdown);
        let hz = controller.target_hz();

        let join = thread::Builder::new()
            .name("rwc-rt-loop".to_owned())
            .spawn(move || {
                let period = Duration::from_secs_f64(1.0 / f64::from(hz));
                let mut next_deadline = Instant::now() + period;
                let mut last_tick = Instant::now();
                let mut win_start = Instant::now();
                let mut win_ticks = 0u64;
                let mut measured_hz = f64::from(hz);

                while !stop_bg.load(Ordering::Relaxed) {
                    if estop_bg.swap(false, Ordering::SeqCst) {
                        controller.execute_estop("urgent_estop");
                        if let Ok(mut guard) = snap_bg.write() {
                            *guard = controller.snapshot();
                        }
                    }
                    let mut pending_replies = Vec::new();
                    while let Ok(env) = rx.try_recv() {
                        let out = controller.handle_command(env.cmd);
                        if let Some(r) = env.reply {
                            pending_replies.push((r, out));
                        }
                    }
                    if !pending_replies.is_empty() {
                        if let Ok(mut guard) = snap_bg.write() {
                            *guard = controller.snapshot();
                        }
                        for (r, out) in pending_replies {
                            let _ = r.send(out);
                        }
                    }
                    let now = Instant::now();
                    let dt = now.saturating_duration_since(last_tick).as_secs_f64();
                    last_tick = now;

                    let _ = controller.step_once(dt);

                    win_ticks += 1;
                    let win_elapsed = now.saturating_duration_since(win_start).as_secs_f64();
                    if win_elapsed >= 0.5 {
                        measured_hz = win_ticks as f64 / win_elapsed;
                        win_start = now;
                        win_ticks = 0;
                    }

                    if let Ok(mut guard) = snap_bg.write() {
                        *guard = controller.snapshot();
                    }

                    sleep_until_precise(next_deadline);
                    let woke = Instant::now();
                    let jitter_us =
                        woke.saturating_duration_since(next_deadline).as_secs_f64() * 1_000_000.0;
                    controller.record_jitter_us(jitter_us, measured_hz);
                    next_deadline += period;
                    if woke > next_deadline + period * 4 {
                        next_deadline = woke + period;
                    }
                }
            })
            .expect("spawn rwc-rt-loop thread");

        Ok(Self {
            handle: PilotHandle {
                tx,
                snapshot,
                urgent_estop,
                shutdown,
            },
            join: Some(join),
        })
    }

    pub fn handle(&self) -> PilotHandle {
        self.handle.clone()
    }
}

impl Drop for PilotRuntime {
    fn drop(&mut self) {
        self.handle.stop();
        if let Some(j) = self.join.take() {
            let _ = j.join();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sim::SimTransport;
    use crate::state::SafetyStateName;

    #[test]
    fn runtime_arm_move_estop_and_resume() {
        let ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        let rt = PilotRuntime::spawn(ctrl).unwrap();
        let h = rt.handle();
        assert_eq!(h.snapshot().safety_state, SafetyStateName::Disarmed);
        assert!(h.call(ControlCommand::Arm).ok);
        assert_eq!(h.snapshot().safety_state, SafetyStateName::Armed);

        let mv = h.call(ControlCommand::MoveArmPose {
            side: Side::Right,
            pose: "ready".to_owned(),
            speed_deg_s: 50.0,
        });
        assert!(mv.ok, "{mv:?}");
        thread::sleep(Duration::from_millis(40));

        h.estop_now("test_estop");
        thread::sleep(Duration::from_millis(20));
        let snap = h.snapshot();
        assert_eq!(snap.safety_state, SafetyStateName::EStopped);
        assert_eq!(snap.base.vx_mm_s, 0.0);

        assert!(!h.call(ControlCommand::Resume { confirmed: false }).ok);
        assert!(h.call(ControlCommand::Resume { confirmed: true }).ok);
        assert_eq!(h.snapshot().safety_state, SafetyStateName::Armed);
    }

    #[test]
    fn controller_records_jsonl_episode() {
        let tmp = std::env::temp_dir().join(format!("rwc-rust-rec-{}.jsonl", std::process::id()));
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        ctrl.connect().unwrap();
        ctrl.handle_command(ControlCommand::Arm);
        assert!(
            ctrl.handle_command(ControlCommand::StartRecording {
                path: tmp.to_string_lossy().into_owned(),
            })
            .ok
        );
        for _ in 0..5 {
            ctrl.step_once(0.005).unwrap();
        }
        assert!(ctrl.handle_command(ControlCommand::StopRecording).ok);
        let text = std::fs::read_to_string(&tmp).unwrap();
        let _ = std::fs::remove_file(&tmp);
        let lines: Vec<&str> = text.lines().collect();
        assert_eq!(lines.len(), 6); // 1 meta + 5 step lines
        assert!(lines[0].contains("rwc_h1a_lerobot_v1"));
        assert!(lines[1].contains("observation_state"));
    }

    #[test]
    fn sim_demo_pick_places_block_in_bin_within_finray_8n_cap() {
        let rep = run_sim_demo_pick(200);
        assert!(
            rep.success,
            "demo pick failed: phase={:?} reason='{}' peak={:.2} N in_bin={}",
            rep.final_phase, rep.abort_reason, rep.peak_force_n, rep.blocks_in_bin
        );
        assert_eq!(rep.blocks_in_bin, 1);
        assert!(rep.peak_force_n >= 4.5 && rep.peak_force_n <= 8.0 + 1e-9);
        assert!(!rep.steps.is_empty());
    }

    #[test]
    fn mid_lift_estop_drops_held_block_under_gravity_and_reset_restores_scene() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        ctrl.connect().unwrap();
        assert!(ctrl.handle_command(ControlCommand::Arm).ok);
        assert!(
            ctrl.handle_command(ControlCommand::StartDemoPick {
                block_id: Some("red_cube".to_owned()),
                finray_soft_tip: true,
            })
            .ok
        );

        // Advance until cube is lifted well above the tabletop.
        let mut reached_mid_lift = false;
        for _ in 0..3000 {
            ctrl.step_once(0.005).unwrap();
            let b = ctrl.scene().block("red_cube").unwrap();
            if b.held_by == Some(Side::Right) && b.pos_mm[2] >= 565.0 {
                reached_mid_lift = true;
                break;
            }
        }
        assert!(reached_mid_lift, "never reached mid-lift");
        let drop_height = ctrl.scene().block("red_cube").unwrap().pos_mm[2];
        assert!(drop_height >= 565.0);

        // Trigger E-STOP mid-lift -> demo aborts, cube drops immediately under gravity.
        ctrl.execute_estop("mid_lift_test");
        assert_eq!(ctrl.demo_phase(), DemoPhase::Aborted);
        assert_eq!(ctrl.scene().block("red_cube").unwrap().held_by, None);
        assert_eq!(ctrl.scene().drops_on_estop(), 1);

        for _ in 0..160 {
            ctrl.step_once(0.005).unwrap();
        }
        let landed = ctrl.scene().block("red_cube").unwrap();
        let table_rest_z = ctrl.scene().table().z_mm + crate::scene::CUBE_SIZE_MM * 0.5;
        assert!(
            (landed.pos_mm[2] - table_rest_z).abs() < 1e-3,
            "dropped cube did not land on table: z={}",
            landed.pos_mm[2]
        );
        assert_eq!(ctrl.scene().blocks_in_bin(), 0);

        // Reset restores all 3 cubes cleanly.
        assert!(ctrl.handle_command(ControlCommand::ResetScene).ok);
        assert_eq!(ctrl.scene().drops_on_estop(), 0);
        assert_eq!(ctrl.scene().blocks_in_bin(), 0);
        assert_eq!(ctrl.demo_phase(), DemoPhase::Idle);
    }

    #[test]
    fn sequential_three_block_demo_pick_completes_task_and_manual_input_cancels() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        ctrl.connect().unwrap();
        assert!(ctrl.handle_command(ControlCommand::Arm).ok);

        // Verify manual input cancels an active demo immediately.
        assert!(
            ctrl.handle_command(ControlCommand::StartDemoPick {
                block_id: None,
                finray_soft_tip: true,
            })
            .ok
        );
        assert!(ctrl.demo_phase().is_running());
        let _ = ctrl.handle_command(ControlCommand::NudgeTcp {
            side: Side::Right,
            dx_mm: 5.0,
            dy_mm: 0.0,
            dz_mm: 0.0,
            speed_deg_s: 45.0,
        });
        assert_eq!(ctrl.demo_phase(), DemoPhase::Aborted);

        // Now complete all 3 blocks sequentially into bin_a without overlap.
        assert!(ctrl.handle_command(ControlCommand::ResetScene).ok);
        for expected in 1..=NUM_BLOCKS {
            let out = ctrl.handle_command(ControlCommand::StartDemoPick {
                block_id: None,
                finray_soft_tip: true,
            });
            assert!(out.ok, "start #{expected} failed: {out:?}");
            for _ in 0..4000 {
                ctrl.step_once(0.005).unwrap();
                if matches!(ctrl.demo_phase(), DemoPhase::Complete | DemoPhase::Aborted) {
                    break;
                }
            }
            assert_eq!(
                ctrl.demo_phase(),
                DemoPhase::Complete,
                "pick #{expected} aborted: {}",
                ctrl.demo_abort_reason()
            );
            assert!(ctrl.demo_peak_force_n() <= 8.0 + 1e-9);
            assert_eq!(ctrl.scene().blocks_in_bin(), expected);
        }
        assert!(ctrl.scene().task_complete());
        // Verify pairwise non-overlap of all 3 cubes resting inside bin_a.
        let blocks = ctrl.scene().blocks();
        for i in 0..NUM_BLOCKS {
            for j in (i + 1)..NUM_BLOCKS {
                let dx = (blocks[i].pos_mm[0] - blocks[j].pos_mm[0]).abs();
                let dy = (blocks[i].pos_mm[1] - blocks[j].pos_mm[1]).abs();
                assert!(
                    dx.max(dy) >= crate::scene::CUBE_SIZE_MM - 0.5,
                    "blocks {} and {} overlap inside bin_a: {:?} vs {:?}",
                    blocks[i].id,
                    blocks[j].id,
                    blocks[i].pos_mm,
                    blocks[j].pos_mm
                );
            }
        }
    }
}
