//! Deterministic real-time control loop (50–1000 Hz, 200 Hz default), jitter histogram,
//! and lock-free E-STOP handle ([`PilotHandle`]).

use std::hash::{BuildHasher, Hasher, RandomState};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc, RwLock};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use rwc_proto::{
    find_by_key, find_by_vid_pid, msg, ErrCode, Frame, MpVal, MsgType, NPORT, PORT_KINDS,
    PORT_NAMES,
};
use serde::{Deserialize, Serialize};

use crate::kin::{self, Side, BASE_R, POSE_READY, POSE_REST};
use crate::recorder::EpisodeRecorder;
use crate::safety::{
    safe_bits, GuardContext, MotionRequest, SafetyLimits, SafetyMachine, SafetyRejection,
};
use crate::scene::{DemoPhase, GripFeedback, TabletopScene, HOVER_Z_MM, NUM_BLOCKS};
use crate::servo::{VisualServo, VisualServoConfig};
use crate::state::{
    ArmState, BaseState, BrainKind, CommandOutcome, ControlCommand, FaceExpr, Feedback,
    FingertipKit, GripperState, HeadState, LoopMetrics, PortInfo, RobotSnapshot, SafetyStateName,
};
use crate::track::{Call, Freshness, JointTrack, ResumeWait, Sent, SentLog};
use crate::traj::VelocityRamp;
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
    /// Measured; `None` without a fresh reading.
    pub tcp_mm: Option<[f64; 3]>,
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

/// `CommandOutcome::code` of a resume request that is still waiting for the confirm button.
pub const E_PENDING: &str = "E_PENDING";

/// How long `connect` waits for the core's first answer.
const CONNECT_MAX: Duration = Duration::from_secs(3);
/// The core acknowledges an action at once; a missing answer means that the request got lost.
const ACK_MAX_S: f64 = 1.0;
/// Longest action in the manifests is 22 s (`move_joints`), and the core ends it by itself.
const RESULT_MAX_S: f64 = 25.0;
/// The core waits 10 s for the confirm button. Then it powers up one port after the other, which
/// takes a good second for each one with a servo that does not answer.
const RESUME_MAX_S: f64 = 17.0;
/// The visual servo turns its rate into separate looks of this length (`h-core` needs >= 0.15 s).
const SERVO_STEP_S: f64 = 0.2;
const SERVO_MIN_STEP_DEG: f64 = 0.1;

const NECK_PORT: u8 = 0;
const BASE_PORT: u8 = 3;

const HEAD_PROPS: [&str; 2] = ["yaw", "pitch"];
const Q_PROPS: [&str; 5] = ["q_s1", "q_s2", "q_s3", "q_s4", "q_s5"];
const DQ_PROPS: [&str; 5] = ["dq_s1", "dq_s2", "dq_s3", "dq_s4", "dq_s5"];
const ARM_PROPS: [&str; 10] = [
    "q_s1", "q_s2", "q_s3", "q_s4", "q_s5", "dq_s1", "dq_s2", "dq_s3", "dq_s4", "dq_s5",
];
const BASE_PROPS: [&str; 7] = ["odom_x", "odom_y", "odom_yaw", "vx", "vy", "wz", "tilt"];
const GRIP_PROPS: [&str; 4] = ["opening", "grip_force", "holding", "fingertip_kit"];

/// Core synchronous controller owning safety supervisor, readings, running actions, and transport.
///
/// The core plans every joint move itself. The pilot sends a target, follows the reported result,
/// and only ever reports positions that it has read back.
pub struct Controller {
    transport: Box<dyn Transport>,
    safety: SafetyMachine,
    target_hz: u32,
    arms: [JointTrack<5>; 2], // on ports 1 (right) and 2 (left)
    neck: JointTrack<2>,
    left_grip: GripperState,
    right_grip: GripperState,
    odom: [f64; 3],
    base_v: [f64; 3],
    tilt_deg: f64,
    vbat_v: f64,
    ibat_ma: Option<i32>,
    fresh: [Freshness; NPORT],
    calls: [Option<Call>; NPORT],
    sent: SentLog,
    base_ramp: VelocityRamp<3>,
    base_ttl_s: f64,
    base_dirty: bool,
    face: FaceExpr,
    servo: VisualServo,
    servo_active: bool,
    locked_block: Option<String>,
    scene: TabletopScene,
    scene_tcp: [[f64; 3]; 2],
    demo: DemoPickState,
    manual_sim_object: bool,
    last_contact_width: [Option<f64>; 2],
    active_brain: BrainKind,
    ports: Vec<PortInfo>,
    core_estop: bool,
    core_safe: Vec<String>,
    /// The E-STOP has cut the power to the servos, see [`Self::power_cut`].
    no_power: bool,
    /// The port list requested together with `HELLO`: events before its reply are from before the
    /// session.
    settling: Option<u16>,
    hello_refused: Option<String>,
    link_error: Option<String>,
    resume: Option<ResumeWait>,
    resume_outcome: Option<CommandOutcome>,
    seq: u16,
    call_tag: u32,
    call_seq: u64,
    tick_count: u64,
    sim_time_us: u64,
    last_rx_age_s: f64,
    ping_accum_s: f64,
    list_accum_s: f64,
    tx_accum_s: f64,
    poll_accum_s: f64,
    ports_dirty: bool,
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
            feedback: Feedback::Unknown,
            width_mm: 56.0,
            force_n: 0.0,
            force_cap_n: FingertipKit::Hard.force_cap_n(),
            holding: false,
            kit: FingertipKit::Hard,
        };
        let right_grip = left_grip;
        // Random request numbers and call ids: answers to an earlier pilot may still be in the line,
        // and its last actions may still run.
        let random = RandomState::new().build_hasher().finish();
        Self {
            transport,
            safety: SafetyMachine::new(limits),
            target_hz,
            arms: Default::default(),
            neck: JointTrack::default(),
            left_grip,
            right_grip,
            odom: [0.0; 3],
            base_v: [0.0; 3],
            tilt_deg: 0.0,
            vbat_v: 0.0,
            ibat_ma: None,
            fresh: Default::default(),
            calls: Default::default(),
            sent: SentLog::default(),
            base_ramp: VelocityRamp::new([
                limits.base_accel_max_mm_s2,
                limits.base_accel_max_mm_s2,
                base_ang_acc,
            ]),
            base_ttl_s: 0.0,
            base_dirty: false,
            face: FaceExpr::Neutral,
            // The neck moves in separate steps, so there is no rate to damp.
            servo: VisualServo::new(VisualServoConfig {
                kd_ratio: 0.0,
                ..VisualServoConfig::default()
            }),
            servo_active: false,
            locked_block: None,
            scene: TabletopScene::new(),
            scene_tcp: [[0.0, -1.0e4, 0.0]; 2], // out of reach until there is a reading
            demo: DemoPickState::default(),
            manual_sim_object: false,
            last_contact_width: [Some(-1.0), Some(-1.0)],
            active_brain: BrainKind::Human,
            ports,
            core_estop: false,
            core_safe: Vec::new(),
            no_power: false,
            settling: None,
            hello_refused: None,
            link_error: None,
            resume: None,
            resume_outcome: None,
            seq: random as u16,
            call_tag: (random >> 32) as u32,
            call_seq: 0,
            tick_count: 0,
            sim_time_us: 0,
            last_rx_age_s: 0.0,
            ping_accum_s: 0.0,
            list_accum_s: 0.0,
            tx_accum_s: 0.0,
            poll_accum_s: 0.0,
            ports_dirty: true,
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

    /// Why the link to the core is considered gone, if it is. There is no automatic reconnect.
    pub fn link_error(&self) -> Option<&str> {
        self.link_error.as_deref()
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

    // ---- Talking to the core

    /// Open the session (`HELLO` + `LIST_PORTS`) and take one reading of every module, so that the
    /// first snapshot already shows measured positions. Fails if the core does not answer.
    pub fn connect(&mut self) -> Result<(), TransportError> {
        let t0 = Instant::now();
        let mut hello_at: Option<Instant> = None;
        loop {
            if hello_at.map_or(true, |t| t.elapsed() >= Duration::from_millis(500)) {
                hello_at = Some(Instant::now());
                self.send_hello()?;
            }
            self.drain_rx()?;
            if let Some(why) = self.hello_refused.take() {
                return Err(TransportError::Protocol(why));
            }
            if self.settling.is_none() {
                break;
            }
            if t0.elapsed() > CONNECT_MAX {
                return Err(TransportError::Protocol(
                    "the core does not answer HELLO".to_owned(),
                ));
            }
            thread::sleep(Duration::from_millis(2));
        }
        // What was read so far answers an earlier session.
        self.fresh.iter_mut().for_each(Freshness::expire);
        for port in 0..NPORT as u8 {
            self.request_read(port);
        }
        let t1 = Instant::now();
        loop {
            self.drain_rx()?;
            let missing = (0..NPORT as u8)
                .any(|p| !self.props_of(p).is_empty() && !self.feedback(p).is_fresh());
            if !missing || t1.elapsed() > Duration::from_millis(300) {
                return Ok(());
            }
            thread::sleep(Duration::from_millis(2));
        }
    }

    /// Every frame goes through here: the first failing write ends the session for good.
    fn send(&mut self, fr: &Frame) -> Result<(), TransportError> {
        if self.link_error.is_some() {
            return Err(TransportError::Disconnected);
        }
        match self.transport.send_frame(fr) {
            Ok(()) => Ok(()),
            Err(e) => {
                self.lose_link(&e);
                Err(e)
            }
        }
    }

    /// Open the session. An action from before may still be running, and nobody here follows it any
    /// more, so everything is stopped first.
    fn send_hello(&mut self) -> Result<(), TransportError> {
        let seq = self.next_seq();
        self.sent.note(seq, Sent::Hello);
        self.send(&msg::hello(seq, "rwc-pilot", env!("CARGO_PKG_VERSION")))?;
        self.send_stop_all();
        self.settling = Some(self.send_list_ports()?);
        Ok(())
    }

    fn send_list_ports(&mut self) -> Result<u16, TransportError> {
        self.ports_dirty = false;
        self.list_accum_s = 0.0;
        let seq = self.next_seq();
        self.sent.note(seq, Sent::Other);
        self.send(&msg::list_ports(seq))?;
        Ok(seq)
    }

    /// The stop frame is tried even on a link that counts as lost.
    fn send_stop_all(&mut self) {
        let seq = self.next_seq();
        self.sent.note(seq, Sent::Other);
        if let Err(e) = self.transport.send_frame(&msg::stop_all(seq, "human")) {
            self.lose_link(&e);
        }
    }

    /// Start `action` on `port` and follow it until the core reports how it ended.
    fn invoke(
        &mut self,
        port: u8,
        action: &'static str,
        args: MpVal,
        caller: &str,
    ) -> Result<(), CommandOutcome> {
        let seq = self.next_seq();
        self.sent.note(seq, Sent::Invoke(port));
        self.call_seq += 1;
        let id = format!("{:x}-{}", self.call_tag, self.call_seq);
        if let Err(e) = self.send(&msg::invoke(seq, port, action, args, caller, &id, None)) {
            return Err(self.link_refusal(&e));
        }
        self.calls[usize::from(port)] = Some(Call {
            id,
            action,
            age_s: 0.0,
            acked: false,
        });
        Ok(())
    }

    fn props_of(&self, port: u8) -> &'static [&'static str] {
        let p = &self.ports[usize::from(port)];
        if p.state != "ready" {
            return &[];
        }
        match p.module_key.as_deref() {
            Some("head-h1a") => &HEAD_PROPS,
            Some("arm-h1a") => &ARM_PROPS,
            Some("base-h1a") => &BASE_PROPS,
            Some("hand-p1") => &GRIP_PROPS,
            _ => &[],
        }
    }

    fn request_read(&mut self, port: u8) {
        let props = self.props_of(port);
        if props.is_empty() {
            return;
        }
        let seq = self.next_seq();
        self.sent.note(seq, Sent::Read);
        // A failed write has already ended the session inside `send`.
        let _ = self.send(&msg::read_props(seq, port, props, "human"));
    }

    fn drain_rx(&mut self) -> Result<(), TransportError> {
        if self.link_error.is_some() {
            return Err(TransportError::Disconnected);
        }
        let frames = match self.transport.poll_frames() {
            Ok(f) => f,
            Err(e) => {
                self.lose_link(&e);
                return Err(e);
            }
        };
        if !frames.is_empty() {
            self.last_rx_age_s = 0.0;
        }
        for fr in &frames {
            self.ingest_frame(fr);
        }
        Ok(())
    }

    // ---- Stops and faults

    /// Drop all motion on this side: nothing further is sent, and no target counts as current.
    fn halt_local(&mut self) {
        self.locked_block = None;
        self.servo.clear();
        self.servo_active = false;
        self.base_ramp.zero_now();
        self.base_ttl_s = 0.0;
        self.base_dirty = false;
        self.calls = Default::default();
        for arm in &mut self.arms {
            arm.clear_target();
        }
        self.neck.clear_target();
    }

    /// Stop everything here and in the core. The safety state stays as it is.
    fn stop_motion(&mut self) {
        self.halt_local();
        self.send_stop_all();
    }

    /// The core refused or aborted something, or reported a fault: stop everything and leave the
    /// armed state. Only a confirmed resume leads back.
    fn fail_motion(&mut self, bit: u8, why: &str) {
        let running = self.safety.is_armed() || self.calls.iter().any(Option::is_some);
        self.demo.abort(why);
        self.halt_local();
        self.note_fault(bit, why);
        if running {
            self.send_stop_all();
        }
    }

    /// Enter `Fault`, keeping the first cause in front of any that follow from it.
    fn note_fault(&mut self, bit: u8, why: &str) {
        let reason = match (self.safety.state_name(), self.safety.reason()) {
            (SafetyStateName::Fault, old) if old.contains(why) || old.len() > 240 => old.to_owned(),
            (SafetyStateName::Fault, old) if !old.is_empty() => format!("{old}; {why}"),
            _ => why.to_owned(),
        };
        self.safety.enter_fault(bit, reason);
        if self.resume.is_some() {
            self.finish_resume(CommandOutcome::err("E_SAFE_STOP", why));
        }
    }

    /// The line is closed or a write failed. Readings run out by themselves, commands are refused.
    fn lose_link(&mut self, e: &TransportError) {
        if self.link_error.is_some() {
            return;
        }
        let why = format!("link to the core lost: {e}");
        self.link_error = Some(why.clone());
        if self.resume.is_some() {
            self.finish_resume(CommandOutcome::err("E_LINK", why.as_str()));
        }
        self.demo.abort(why.as_str());
        self.halt_local();
        self.note_fault(safe_bits::LINK_LOST, &why);
    }

    /// The E-STOP is pressed, or the core still holds the safe stop that it caused.
    fn core_in_estop(&self) -> bool {
        self.core_estop || self.core_safe.iter().any(|s| s == "estop")
    }

    /// The E-STOP cuts the power to the servos. The core cannot read them any more, but it still
    /// answers `READ` with the angles from before, while the arms may have sunk by now.
    fn power_cut(&mut self) {
        self.no_power = true;
        self.fresh.iter_mut().for_each(Freshness::expire);
    }

    /// The servos have their power back, and the core has read every one of them for that.
    fn power_back(&mut self) {
        if std::mem::take(&mut self.no_power) {
            self.fresh.iter_mut().for_each(Freshness::all_back);
        }
    }

    /// The core is in its E-STOP safe stop (button on the robot, or the simulated one).
    fn estop_from_core(&mut self) {
        if self.safety.state_name() != SafetyStateName::EStopped {
            let _receipt = self.safety.trigger_estop("E-STOP reported by the core");
        }
        self.after_estop();
    }

    fn after_estop(&mut self) {
        self.demo.abort("estop");
        self.halt_local();
        self.scene.release_all_on_estop();
        self.face = FaceExpr::Alert;
        if self.resume.is_some() {
            self.finish_resume(CommandOutcome::err("E_SAFE_STOP", "E-STOP pressed again"));
        }
    }

    /// Execute an immediate E-STOP in O(1): drop all motion here, then tell the core.
    pub fn execute_estop(&mut self, reason: &str) {
        let _receipt = self.safety.trigger_estop(reason);
        self.after_estop();
        self.send_stop_all();
        if self.transport.is_simulation() {
            let _ = self.transport.set_sim_estop(true);
        }
    }

    fn core_silent(&self) -> bool {
        self.last_rx_age_s * 1000.0 > f64::from(self.safety.limits().host_timeout_ms)
    }

    /// Nothing may stay unanswered: the link itself, running actions, a pending resume.
    fn check_deadlines(&mut self, dt_s: f64) {
        if self.watchdog_enabled && self.safety.is_armed() && self.core_silent() {
            let why = format!("no answer from the core for {:.1} s", self.last_rx_age_s);
            self.fail_motion(safe_bits::HOST_TIMEOUT, &why);
        }
        let mut late = None;
        for (port, call) in self.calls.iter_mut().enumerate() {
            let Some(c) = call else { continue };
            c.age_s += dt_s;
            let what = if !c.acked && c.age_s > ACK_MAX_S {
                "did not acknowledge"
            } else if c.age_s > RESULT_MAX_S {
                "never reported the end of"
            } else {
                continue;
            };
            late = Some(format!(
                "the core {what} {} on {}",
                c.action, PORT_NAMES[port]
            ));
        }
        if let Some(why) = late {
            self.fail_motion(safe_bits::CORE_FAULT, &why);
        }
        if let Some(r) = &mut self.resume {
            r.age_s += dt_s;
            let silent_ms = r.age_s.min(self.last_rx_age_s) * 1000.0;
            if r.age_s > RESUME_MAX_S || silent_ms > f64::from(self.safety.limits().host_timeout_ms)
            {
                self.finish_resume(CommandOutcome::err(
                    "E_TIMEOUT",
                    "the core did not answer the resume request",
                ));
            }
        }
    }

    // ---- Resume

    /// Ask the core to leave its safe stop. Its answer comes later, because someone has to press
    /// the confirm button on the robot first; until then nothing is armed.
    fn cmd_resume(&mut self, confirmed: bool) -> CommandOutcome {
        if !confirmed {
            return CommandOutcome::err("E_CONFIRM", "explicit confirmation required");
        }
        if self.safety.is_armed() {
            return CommandOutcome::ok("already armed", false);
        }
        if self.resume.is_some() {
            return CommandOutcome::err("E_BUSY", "already waiting for the confirm button");
        }
        if self.transport.is_simulation() {
            let _ = self.transport.set_sim_estop(false);
        }
        // After a silent line the core has closed the session, so it is opened again first.
        let seq = match self.send_hello().map(|()| self.next_seq()) {
            Ok(seq) => seq,
            Err(e) => return self.link_refusal(&e),
        };
        self.sent.note(seq, Sent::Other);
        if let Err(e) = self.send(&msg::port_ctrl_resume(seq)) {
            return self.link_refusal(&e);
        }
        self.resume_outcome = None;
        self.resume = Some(ResumeWait {
            seq,
            age_s: 0.0,
            carried_out: false,
        });
        if self.transport.is_simulation() {
            let _ = self.transport.press_sim_confirm();
        }
        // The built-in simulator answers at once.
        for _ in 0..3 {
            let _ = self.drain_rx();
            if let Some(out) = self.resume_outcome.take() {
                return out;
            }
        }
        CommandOutcome::err(
            E_PENDING,
            "press the confirm button on the robot within 10 s",
        )
    }

    /// The result of the last resume request, once, as soon as the core has answered.
    pub fn take_resume_outcome(&mut self) -> Option<CommandOutcome> {
        self.resume_outcome.take()
    }

    fn finish_resume(&mut self, out: CommandOutcome) {
        self.resume = None;
        self.resume_outcome = Some(out);
    }

    /// The core has carried the resume out and reports no safe stop any more: only now arm.
    fn arm_after_resume(&mut self) {
        let ctx = GuardContext {
            tilt_deg: self.tilt_deg,
            vbat_v: self.vbat_v,
            estop_hardware_pressed: false,
        };
        let out = match self.safety.resume_and_arm(ctx, true) {
            Ok(()) => {
                self.face = FaceExpr::Neutral;
                CommandOutcome::ok("resumed and armed", false)
            }
            Err(e) => CommandOutcome::err("E_SAFE_STOP", e.to_string()),
        };
        self.finish_resume(out);
    }

    // ---- Commands

    fn guard_ctx(&self) -> GuardContext {
        GuardContext {
            tilt_deg: self.tilt_deg,
            vbat_v: self.vbat_v,
            estop_hardware_pressed: self.core_estop,
        }
    }

    fn feedback(&self, port: u8) -> Feedback {
        self.fresh[usize::from(port)].feedback()
    }

    /// Joint angles of one arm as read back a moment ago.
    fn arm_q(&self, side: Side) -> Option<[f64; 5]> {
        let fresh = self.feedback(side.shoulder_port()).is_fresh();
        fresh.then_some(self.arms[arm_index(side)].q)
    }

    /// Measured `[yaw, pitch]` of the neck.
    fn neck_deg(&self) -> Option<[f64; 2]> {
        self.feedback(NECK_PORT).is_fresh().then_some(self.neck.q)
    }

    fn tool_offset(&self, side: Side) -> f64 {
        let port = usize::from(side.wrist_port());
        match self.ports[port].module_key.as_deref() {
            Some("hand-p1") => self.grip(side).kit.tcp_offset_mm(),
            Some(key) => find_by_key(key).map_or(0.0, |m| m.tcp_offset_z_mm),
            None => 0.0,
        }
    }

    const fn grip(&self, side: Side) -> &GripperState {
        match side {
            Side::Left => &self.left_grip,
            Side::Right => &self.right_grip,
        }
    }

    /// An arm that reaches far out or holds something slows the base down. So does an arm whose
    /// position is not known.
    fn is_loaded(&self) -> bool {
        let lim = self.safety.limits().reach_radius_mm;
        [Side::Left, Side::Right].into_iter().any(|side| {
            let attached = self.ports[usize::from(side.shoulder_port())]
                .module_key
                .is_some();
            let far = self.arm_q(side).map_or(attached, |q| {
                kin::tcp_radius(q, side, self.tool_offset(side)) > lim
            });
            far || self.grip(side).holding
        })
    }

    fn link_refusal(&self, e: &TransportError) -> CommandOutcome {
        let why = self.link_error.clone().unwrap_or_else(|| e.to_string());
        CommandOutcome::err("E_LINK", why)
    }

    /// The answer to a command that the safety supervisor did not let through.
    fn refusal(&self, e: &SafetyRejection) -> CommandOutcome {
        if let Some(why) = &self.link_error {
            return CommandOutcome::err("E_LINK", why.clone());
        }
        match (e, self.safety.reason()) {
            (SafetyRejection::NotArmed(_), "") => CommandOutcome::err("E_SAFE_STOP", e.to_string()),
            (SafetyRejection::NotArmed(_), why) => {
                CommandOutcome::err("E_SAFE_STOP", format!("{e}: {why}"))
            }
            _ => CommandOutcome::err("E_LIMIT", e.to_string()),
        }
    }

    /// Nothing is sent to a port that does not have the right module ready.
    fn check_module(&self, port: u8, key: &str) -> Result<(), CommandOutcome> {
        let p = &self.ports[usize::from(port)];
        if p.module_key.as_deref() != Some(key) {
            let why = format!("no {key} on {}", p.name);
            return Err(CommandOutcome::err("E_NO_MODULE", why));
        }
        if p.state != "ready" {
            let why = format!("{} is not ready: {} {}", p.name, p.state, p.detail);
            return Err(CommandOutcome::err("E_NOT_READY", why.trim_end()));
        }
        Ok(())
    }

    /// May the module `key` on `port` be moved now? The first reason why not is the one that the
    /// others follow from: after a fault or a lost link there are no current positions either.
    fn check_motion(&self, port: u8, key: &str) -> Result<(), CommandOutcome> {
        let state = self.safety.state_name();
        if self.link_error.is_some() || state != SafetyStateName::Armed {
            return Err(self.refusal(&SafetyRejection::NotArmed(state)));
        }
        self.check_module(port, key)
    }

    /// The measured pose of an arm that is about to move.
    fn arm_ready(&self, side: Side) -> Result<[f64; 5], CommandOutcome> {
        self.check_motion(side.shoulder_port(), "arm-h1a")?;
        self.arm_q(side).ok_or_else(|| {
            CommandOutcome::err("E_NOT_READY", self.no_position(side.shoulder_port()))
        })
    }

    /// Why nothing moves by the position of this port, with what the core says about the port.
    fn no_position(&self, port: u8) -> String {
        let p = &self.ports[usize::from(port)];
        let sep = if p.detail.is_empty() { "" } else { ": " };
        format!("{} reports no current position{sep}{}", p.name, p.detail)
    }

    /// Handle one high-level [`ControlCommand`].
    pub fn handle_command(&mut self, cmd: ControlCommand) -> CommandOutcome {
        self.last_recorded_cmd = Some(cmd.clone());
        if self.demo.phase.is_running()
            && matches!(
                cmd,
                ControlCommand::MoveArmJoints { .. }
                    | ControlCommand::MoveArmPose { .. }
                    | ControlCommand::NudgeTcp { .. }
                    | ControlCommand::DriveBase { .. }
                    | ControlCommand::SetGripper { .. }
                    | ControlCommand::GripUntilForce { .. }
                    | ControlCommand::LookAt { .. }
                    | ControlCommand::LookAtPoint { .. }
                    | ControlCommand::TrackTarget { .. }
                    | ControlCommand::ResetScene
            )
        {
            self.demo.abort("manual_override");
            self.stop_motion();
        }
        match cmd {
            ControlCommand::Keepalive => CommandOutcome::ok("keepalive", false),
            ControlCommand::Arm => {
                if self.link_error.is_none() && self.core_silent() {
                    return CommandOutcome::err("E_TIMEOUT", "the core does not answer");
                }
                match self.safety.arm(self.guard_ctx()) {
                    Ok(()) => CommandOutcome::ok("armed", false),
                    Err(e) => self.refusal(&e),
                }
            }
            ControlCommand::Disarm => {
                self.demo.abort("disarm");
                if self.resume.is_some() {
                    self.finish_resume(CommandOutcome::err("E_SAFE_STOP", "disarmed instead"));
                }
                self.stop_motion();
                self.safety.disarm();
                CommandOutcome::ok("disarmed", false)
            }
            ControlCommand::StopAll { reason } => {
                self.execute_estop(&reason);
                if self.link_error.is_some() || self.core_silent() {
                    return CommandOutcome::err(
                        "E_LINK",
                        "stopped on this side, but the core cannot be reached: \
                         use the E-STOP button on the robot",
                    );
                }
                CommandOutcome::ok("emergency stop engaged", false)
            }
            ControlCommand::Resume { confirmed } => self.cmd_resume(confirmed),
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
            } => self.cmd_nudge_tcp(side, [dx_mm, dy_mm, dz_mm], speed_deg_s),
            ControlCommand::DriveBase {
                vx_mm_s,
                vy_mm_s,
                wz_deg_s,
                ttl_ms,
            } => {
                if let Err(out) = self.check_motion(BASE_PORT, "base-h1a") {
                    return out;
                }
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
                    Err(e) => self.refusal(&e),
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
                if let Err(e) = self.transport.set_sim_tilt(tilt_deg) {
                    return CommandOutcome::err("E_UNSUPPORTED", e.to_string());
                }
                self.tilt_deg = tilt_deg;
                if tilt_deg > self.safety.limits().tilt_no_drive_deg && self.safety.is_armed() {
                    self.fail_motion(safe_bits::TILT, "tilt_no_drive");
                }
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
                    self.stop_motion();
                    CommandOutcome::ok("demo pick cancelled", false)
                } else {
                    CommandOutcome::ok("demo pick idle", false)
                }
            }
            ControlCommand::LockSceneBlock { block_id } => match block_id {
                Some(id) => {
                    let Some([yaw, pitch]) = self.neck_deg() else {
                        return CommandOutcome::err("E_NOT_READY", self.no_position(NECK_PORT));
                    };
                    let Some(tb) = self.scene.detect_target_box(&id, yaw, pitch) else {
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
        let port = side.wrist_port();
        if let Err(out) = self.check_motion(port, "hand-p1") {
            return out;
        }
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
                    let args = MpVal::map([
                        ("width", MpVal::from(width_mm)),
                        ("speed", MpVal::from(speed_mm_s)),
                    ]);
                    if let Err(out) = self.invoke(port, "open", args, "agent") {
                        return out;
                    }
                }
                CommandOutcome::ok("gripper width sent", auth.was_clamped())
            }
            Err(e) => self.refusal(&e),
        }
    }

    fn cmd_grip_until_force(
        &mut self,
        side: Side,
        force_n: f64,
        speed_mm_s: f64,
    ) -> CommandOutcome {
        let port = side.wrist_port();
        if let Err(out) = self.check_motion(port, "hand-p1") {
            return out;
        }
        let req = MotionRequest::GripperForce {
            side,
            force_n,
            speed_mm_s,
            kit: self.grip(side).kit,
        };
        match self.safety.authorize(req, self.guard_ctx()) {
            Ok(auth) => {
                if let MotionRequest::GripperForce {
                    force_n,
                    speed_mm_s,
                    ..
                } = auth.command()
                {
                    let args = MpVal::map([
                        ("force", MpVal::from(force_n)),
                        ("speed", MpVal::from(speed_mm_s)),
                    ]);
                    if let Err(out) = self.invoke(port, "close_to_force", args, "agent") {
                        return out;
                    }
                }
                CommandOutcome::ok("gripper force grip sent", auth.was_clamped())
            }
            Err(e) => self.refusal(&e),
        }
    }

    /// The kit in use is the one that the hand reports back, so nothing is changed on this side.
    fn cmd_set_fingertip_kit(&mut self, side: Side, kit: FingertipKit) -> CommandOutcome {
        let port = side.wrist_port();
        if let Err(out) = self.check_module(port, "hand-p1") {
            return out;
        }
        let args = MpVal::map([("kit", MpVal::from(kit.as_str()))]);
        if let Err(out) = self.invoke(port, "set_fingertip_kit", args, "human") {
            return out;
        }
        self.request_read(port);
        let _ = self.drain_rx();
        CommandOutcome::ok(format!("fingertip kit {} sent", kit.as_str()), false)
    }

    fn cmd_nudge_tcp(&mut self, side: Side, d_mm: [f64; 3], speed_deg_s: f64) -> CommandOutcome {
        if !d_mm.iter().all(|v| v.is_finite()) {
            return CommandOutcome::err("E_PAYLOAD", "non-finite nudge offset");
        }
        let q = match self.arm_ready(side) {
            Ok(q) => q,
            Err(out) => return out,
        };
        let arm = &self.arms[arm_index(side)];
        // Every new command restarts the core's curve, so fast nudges would hold the arm in place.
        if arm.in_motion() {
            let why = format!("the {} arm is still moving", side.as_str());
            return CommandOutcome::err("E_BUSY", why);
        }
        // Stepping from the target it holds, not from the reading, keeps droop from adding up.
        let from = arm.target.filter(|_| arm.reached()).unwrap_or(q);
        let toff = self.tool_offset(side);
        let tcp = kin::arm_chain(from, side, toff).tcp;
        let goal = [tcp[0] + d_mm[0], tcp[1] + d_mm[1], tcp[2] + d_mm[2]];
        let ik = kin::arm_ik(goal, side, None, Some(from), toff, Some(from[4]), 100);
        if ik.pos_err_mm > 15.0 {
            return CommandOutcome::err(
                "E_LIMIT",
                format!("TCP target unreachable (err {:.1} mm)", ik.pos_err_mm),
            );
        }
        self.cmd_arm_joints(side, ik.q, speed_deg_s)
    }

    /// One `move_joints` per target, sent once. The core plans a minimum-jerk curve from standstill
    /// for every command, so repeating it would only start the move again and again.
    fn cmd_arm_joints(&mut self, side: Side, q_deg: [f64; 5], speed_deg_s: f64) -> CommandOutcome {
        if let Err(out) = self.arm_ready(side) {
            return out;
        }
        let other_side = match side {
            Side::Left => Side::Right,
            Side::Right => Side::Left,
        };
        let other_port = usize::from(other_side.shoulder_port());
        let other = &self.arms[arm_index(other_side)];
        let other_q = match self.arm_q(other_side) {
            Some(q) => q,
            None if self.ports[other_port].module_key.is_none() => POSE_REST,
            None => {
                let why = self.no_position(other_side.shoulder_port());
                let why = format!("cannot check the clearance: {why}");
                return CommandOutcome::err("E_NOT_READY", why);
            }
        };
        let authorize = |other_q| {
            let req = MotionRequest::ArmJoints {
                side,
                q: q_deg,
                speed_deg_s,
                tool_offset_mm: self.tool_offset(side),
                other_q,
                other_tool_mm: self.tool_offset(other_side),
            };
            self.safety.authorize(req, self.guard_ctx())
        };
        // Keep clear of where the other arm is, and of where it is going.
        let other_goal = other.target.unwrap_or(other_q);
        let auth = match authorize(other_q).and_then(|_| authorize(other_goal)) {
            Ok(auth) => auth,
            Err(e) => return self.refusal(&e),
        };
        let clamped = auth.was_clamped();
        let MotionRequest::ArmJoints { q, speed_deg_s, .. } = auth.command() else {
            return CommandOutcome::err("E_INTERNAL", "unexpected authorization");
        };
        let arm = &self.arms[arm_index(side)];
        if arm.in_motion() && arm.is_same_target(q, speed_deg_s) {
            return CommandOutcome::ok("already moving there", clamped);
        }
        let args = MpVal::map([
            ("s1", MpVal::from(q[0])),
            ("s2", MpVal::from(q[1])),
            ("s3", MpVal::from(q[2])),
            ("s4", MpVal::from(q[3])),
            ("s5", MpVal::from(q[4])),
            ("speed", MpVal::from(speed_deg_s)),
            ("duration_ms", MpVal::from(200.0)),
        ]);
        if let Err(out) = self.invoke(side.shoulder_port(), "move_joints", args, "agent") {
            return out;
        }
        self.arms[arm_index(side)].start(q, speed_deg_s);
        CommandOutcome::ok("arm target sent", clamped)
    }

    /// One `look` per target, for the same reason as in [`Self::cmd_arm_joints`].
    fn cmd_look(&mut self, yaw_deg: f64, pitch_deg: f64, speed_deg_s: f64) -> CommandOutcome {
        if let Err(out) = self.check_motion(NECK_PORT, "head-h1a") {
            return out;
        }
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
                    let goal = [yaw_deg, pitch_deg];
                    if self.neck.in_motion() && self.neck.is_same_target(goal, speed_deg_s) {
                        return CommandOutcome::ok("already moving there", auth.was_clamped());
                    }
                    let args = MpVal::map([
                        ("yaw", MpVal::from(yaw_deg)),
                        ("pitch", MpVal::from(pitch_deg)),
                        ("speed", MpVal::from(speed_deg_s)),
                    ]);
                    if let Err(out) = self.invoke(NECK_PORT, "look", args, "agent") {
                        return out;
                    }
                    self.neck.start(goal, speed_deg_s);
                }
                CommandOutcome::ok("neck target sent", auth.was_clamped())
            }
            Err(e) => self.refusal(&e),
        }
    }

    // ---- Control tick

    /// Advance one deterministic control tick of `dt_s` seconds.
    ///
    /// Returns an error on every tick after the link to the core is lost. The tick itself is still
    /// completed, so that snapshots and recordings show what happened.
    pub fn step_once(&mut self, dt_s: f64) -> Result<(), TransportError> {
        let dt = dt_s.clamp(1e-4, 0.05);
        self.tick_count += 1;
        self.sim_time_us = self.sim_time_us.saturating_add((dt * 1_000_000.0) as u64);
        self.tx_accum_s += dt;

        // 1. Exchange frames with the core. Ages use the real time, also when a tick was late.
        let elapsed = dt_s.max(dt);
        self.last_rx_age_s += elapsed;
        for f in &mut self.fresh {
            f.tick(elapsed);
        }
        if self.link_error.is_none() {
            let _ = self.send_periodic(dt);
            self.transport.step(dt);
            let _ = self.drain_rx();
            self.check_deadlines(elapsed);
        }

        // 2. Visual servo and base velocity (only when Armed).
        if self.safety.is_armed() {
            self.step_servo(dt);
            if self.base_ttl_s > 0.0 {
                self.base_ttl_s -= dt;
                if self.base_ttl_s <= 0.0 {
                    self.base_ramp.set_target([0.0; 3]);
                    self.base_dirty = true;
                }
            }
            self.base_ramp.step(dt);
            // The base takes a stream: every `set_velocity` only holds for its short `ttl_ms`.
            if self.tx_accum_s >= 0.02 {
                self.tx_accum_s = 0.0;
                self.send_base_velocity();
            }
        } else {
            self.servo_active = false;
            self.base_ramp.zero_now();
        }

        // 3. Advance zero-allocation tabletop physics sandbox & couple contact feedback to sim.
        self.step_scene(dt);

        // 4. Advance local 200 Hz autonomous demo pick state machine (zero cloud API).
        if self.safety.is_armed() && self.demo.phase.is_running() {
            self.step_demo_pick(dt);
        }

        // 5. Record episode line if active.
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

        match self.link_error {
            None => Ok(()),
            Some(_) => Err(TransportError::Disconnected),
        }
    }

    /// Keepalive, port list and readings.
    fn send_periodic(&mut self, dt: f64) -> Result<(), TransportError> {
        self.ping_accum_s += dt;
        self.list_accum_s += dt;
        self.poll_accum_s += dt;
        // PING every 250 ms (matching `core_client.py`).
        if self.ping_accum_s >= 0.25 {
            self.ping_accum_s = 0.0;
            let seq = self.next_seq();
            self.sent.note(seq, Sent::Other);
            self.send(&msg::ping(seq, self.sim_time_us))?;
        }
        // The port list carries the battery voltage and the safe-stop state: once a second, and
        // at once when something changed.
        if self.ports_dirty || self.list_accum_s >= 1.0 {
            self.send_list_ports()?;
        }
        // Readings (50 Hz in host sim, 20 Hz on hardware).
        let period = if self.transport.is_simulation() {
            0.02
        } else {
            0.05
        };
        if self.poll_accum_s >= period {
            self.poll_accum_s = 0.0;
            for port in 0..NPORT as u8 {
                self.request_read(port);
            }
        }
        Ok(())
    }

    /// Centre the target box with separate looks. The next one starts from a reading taken after
    /// the last one has ended.
    fn step_servo(&mut self, dt: f64) {
        let neck = self.neck_deg();
        if let (Some(id), Some([yaw, pitch])) = (self.locked_block.as_deref(), neck) {
            if let Some(tb) = self.scene.detect_target_box(id, yaw, pitch) {
                self.servo.set_target(tb);
            }
        }
        let so = self.servo.step(dt);
        self.servo_active = so.active;
        let Some([yaw, pitch]) = neck.filter(|_| so.active && !self.neck.in_motion()) else {
            return;
        };
        let dyaw = so.neck_yaw_deg_s * SERVO_STEP_S;
        let dpitch = so.neck_pitch_deg_s * SERVO_STEP_S;
        if dyaw.abs().max(dpitch.abs()) >= SERVO_MIN_STEP_DEG {
            let speed = self.safety.limits().head_speed_max_deg_s;
            let _ = self.cmd_look(yaw + dyaw, pitch + dpitch, speed);
        }
    }

    fn send_base_velocity(&mut self) {
        let [vx, vy, wz] = self.base_ramp.current;
        let turning = vx.abs() + vy.abs() + wz.abs() > 0.1;
        if !self.base_dirty && !turning {
            return;
        }
        self.base_dirty = turning;
        let accel = self.safety.limits().base_accel_max_mm_s2;
        let args = MpVal::map([
            ("vx", MpVal::from(vx)),
            ("vy", MpVal::from(vy)),
            ("wz", MpVal::from(wz)),
            ("accel", MpVal::from(accel)),
            ("ttl_ms", MpVal::from(200.0)),
        ]);
        // A failed write has already ended the session.
        let _ = self.invoke(BASE_PORT, "set_velocity", args, "agent");
    }

    /// The sandbox works with the last measured hand positions.
    fn step_scene(&mut self, dt: f64) {
        for side in [Side::Left, Side::Right] {
            if let Some(q) = self.arm_q(side) {
                let tcp = kin::arm_chain(q, side, self.tool_offset(side)).tcp;
                self.scene_tcp[arm_index(side)] = tcp;
            }
        }
        let grip = |g: &GripperState| GripFeedback {
            width_mm: g.width_mm,
            force_n: g.force_n,
            holding: g.holding,
        };
        let estop_active = self.safety.state_name() == SafetyStateName::EStopped;
        let fb = self.scene.step(
            dt,
            self.scene_tcp[arm_index(Side::Left)],
            grip(&self.left_grip),
            self.scene_tcp[arm_index(Side::Right)],
            grip(&self.right_grip),
            estop_active,
        );
        if !self.transport.is_simulation() || self.manual_sim_object {
            return;
        }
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

    /// Send the right arm to `goal` for the demo, or abort the demo with the reason why not.
    fn demo_move(&mut self, goal: [f64; 3], speed_deg_s: f64, what: &str) {
        let toff = self.tool_offset(Side::Right);
        let seed = self.arm_q(Side::Right);
        let ik = kin::arm_ik(goal, Side::Right, None, seed, toff, Some(0.0), 120);
        if ik.pos_err_mm > 5.0 {
            self.demo
                .abort(format!("{what} IK unreachable ({:.1} mm)", ik.pos_err_mm));
            return;
        }
        let out = self.cmd_arm_joints(Side::Right, ik.q, speed_deg_s);
        self.demo_accept(&out);
    }

    fn demo_accept(&mut self, out: &CommandOutcome) -> bool {
        if !out.ok {
            self.demo.abort(out.message.as_str());
        }
        out.ok
    }

    fn step_demo_pick(&mut self, dt: f64) {
        self.demo.phase_elapsed_s += dt;
        if self.right_grip.force_n > self.demo.peak_force_n {
            self.demo.peak_force_n = self.right_grip.force_n;
        }
        let block_id = self.demo.block_id.clone();
        let Some(blk_copy) = self.scene.block(&block_id).copied() else {
            self.demo.abort("target block disappeared");
            return;
        };
        // A phase that moves the arm ends when the core has reported the move as done and a later
        // reading puts the hand at the goal.
        let arm = arm_index(Side::Right);
        let right_tcp = self.scene_tcp[arm];
        let arrived = self.arm_q(Side::Right).is_some() && self.arms[arm].reached();
        let near = |goal: [f64; 3]| arrived && kin::norm3(kin::sub3(right_tcp, goal)) < 4.0;
        let first = !self.demo.phase_sent;
        self.demo.phase_sent = true;

        match self.demo.phase {
            DemoPhase::OpenPre => {
                if first {
                    if self.demo.finray_soft_tip && self.right_grip.kit != FingertipKit::FinRay {
                        let out = self.cmd_set_fingertip_kit(Side::Right, FingertipKit::FinRay);
                        if !self.demo_accept(&out) {
                            return;
                        }
                    }
                    let out = self.cmd_set_gripper(Side::Right, 56.0, 40.0);
                    if !self.demo_accept(&out) {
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
                let [x, y, _] = self.demo.target_pos_mm;
                let hover = [x, y, HOVER_Z_MM];
                if first {
                    self.demo_move(hover, 55.0, "hover");
                } else if near(hover) {
                    self.demo.enter(DemoPhase::Descend);
                } else if self.demo.phase_elapsed_s > 6.0 {
                    self.demo.abort("timeout approaching hover");
                }
            }
            DemoPhase::Descend => {
                if first {
                    self.demo.target_pos_mm = blk_copy.pos_mm;
                    self.demo_move(blk_copy.pos_mm, 45.0, "pick");
                } else if near(self.demo.target_pos_mm) {
                    self.demo.enter(DemoPhase::Grasp);
                } else if self.demo.phase_elapsed_s > 5.0 {
                    self.demo.abort("timeout descending to block");
                }
            }
            DemoPhase::Grasp => {
                if first {
                    let target_force = 6.0_f64.min(self.right_grip.force_cap_n);
                    let out = self.cmd_grip_until_force(Side::Right, target_force, 35.0);
                    if !self.demo_accept(&out) {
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
                let [x, y, _] = self.demo.target_pos_mm;
                if blk_copy.held_by != Some(Side::Right) {
                    self.demo.abort("block slipped during lift");
                } else if first {
                    self.demo_move([x, y, HOVER_Z_MM], 50.0, "lift");
                } else if arrived && right_tcp[2] >= HOVER_Z_MM - 5.0 {
                    self.demo.enter(DemoPhase::TransitBin);
                } else if self.demo.phase_elapsed_s > 5.0 {
                    self.demo.abort("timeout lifting block");
                }
            }
            DemoPhase::TransitBin => {
                let drop_pt = self.demo.bin_slot_mm;
                if blk_copy.held_by != Some(Side::Right) {
                    self.demo.abort("block slipped during transit");
                } else if first {
                    let (yaw, pitch) = kin::head_look_at(drop_pt);
                    let _ = self.cmd_look(yaw, pitch, 75.0);
                    self.demo_move(drop_pt, 50.0, "bin slot");
                } else if near(drop_pt) {
                    self.demo.enter(DemoPhase::Release);
                } else if self.demo.phase_elapsed_s > 6.0 {
                    self.demo.abort("timeout transiting to bin_a");
                }
            }
            DemoPhase::Release => {
                if first {
                    let out = self.cmd_set_gripper(Side::Right, 56.0, 40.0);
                    if !self.demo_accept(&out) {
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
                if first {
                    self.locked_block = None;
                    self.servo.clear();
                    let out = self.cmd_arm_joints(Side::Right, POSE_READY, 55.0);
                    self.demo_accept(&out);
                } else if arrived {
                    self.demo.enter(DemoPhase::Complete);
                } else if self.demo.phase_elapsed_s > 6.0 {
                    self.demo.abort("timeout retreating from bin_a");
                }
            }
            DemoPhase::Idle | DemoPhase::Complete | DemoPhase::Aborted => {}
        }
    }

    // ---- Frames from the core

    fn ingest_frame(&mut self, fr: &Frame) {
        match fr.kind() {
            Some(MsgType::Ports) => self.on_ports(fr),
            Some(MsgType::ReadResult) => self.on_reading(&fr.payload),
            Some(MsgType::InvokeAck) => self.on_invoke_ack(fr),
            Some(MsgType::ActionDone) => self.on_action_done(fr),
            Some(MsgType::Event) => self.on_event(&fr.payload),
            Some(MsgType::PortCtrl) => self.on_port_ctrl(fr),
            Some(MsgType::Error) => self.on_error(fr),
            _ => {}
        }
    }

    fn on_ports(&mut self, fr: &Frame) {
        for item in fr
            .payload
            .get("ports")
            .and_then(MpVal::as_arr)
            .unwrap_or_default()
        {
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
            if state != "ready" || module_key != self.ports[idx].module_key {
                self.forget_reading(idx as u8);
            }
            // The core keeps only 16 events for a pilot that is not there, so the port list has the
            // last word on silent servos: without a text, all of them answer. An unchanged text
            // tells nothing, because it can outlast the repair of the servo during an E-STOP.
            if state == "ready" && detail.is_empty() {
                self.fresh[idx].all_back();
            } else if state == "ready" && detail != self.ports[idx].detail {
                if let Some(id) = silent_servo(&detail) {
                    self.fresh[idx].set_lost(id, true);
                }
            }
            let slot = &mut self.ports[idx];
            slot.state = state;
            slot.model = model;
            slot.module_key = module_key;
            slot.digest_hex = digest_hex;
            slot.detail = detail;
            slot.latched = self.transport.port_latched(idx as u8);
        }
        if self.settling == Some(fr.rref) {
            self.settling = None;
        }
        let Some(core) = fr.payload.get("core") else {
            return;
        };
        if let Some(vb) = core.get("vbat").and_then(MpVal::as_f64) {
            self.vbat_v = vb;
        }
        self.ibat_ma = core
            .get("ibat_ma")
            .and_then(MpVal::as_i64)
            .and_then(|v| i32::try_from(v).ok());
        self.core_estop = core.get("estop").and_then(MpVal::as_bool) == Some(true);
        self.core_safe = core
            .get("safe_stop")
            .and_then(MpVal::as_arr)
            .unwrap_or_default()
            .iter()
            .filter_map(MpVal::as_str)
            .map(str::to_owned)
            .collect();
        if self.core_in_estop() {
            self.power_cut();
        } else if self.resume.is_none() {
            self.power_back();
        }
        let stop = match (self.core_estop, self.core_safe.join(", ")) {
            (true, _) => Some("the E-STOP is still pressed".to_owned()),
            (false, names) if names.is_empty() => None,
            (false, names) => Some(format!("the core is in safe stop ({names})")),
        };
        if let Some(r) = self.resume {
            // The check after a carried-out resume decides whether to arm.
            if r.carried_out && r.seq == fr.rref {
                match stop {
                    None => self.arm_after_resume(),
                    Some(why) => self.finish_resume(CommandOutcome::err("E_SAFE_STOP", why)),
                }
            }
            return;
        }
        let Some(why) = stop else { return };
        if self.safety.state_name() == SafetyStateName::EStopped {
            return;
        }
        if self.core_in_estop() {
            self.estop_from_core();
            return;
        }
        let bit = match self.core_safe[0].as_str() {
            "battery" => safe_bits::BATTERY,
            "host_timeout" => safe_bits::HOST_TIMEOUT,
            _ => safe_bits::CORE_FAULT,
        };
        self.fail_motion(bit, &why);
    }

    /// Forget what was read from a port whose module is gone, replaced or not ready.
    fn forget_reading(&mut self, port: u8) {
        self.fresh[usize::from(port)].forget();
        match port {
            NECK_PORT => self.neck = JointTrack::default(),
            1 | 2 => self.arms[usize::from(port) - 1] = JointTrack::default(),
            _ => {}
        }
    }

    /// Only a complete set of numbers counts as a reading.
    fn on_reading(&mut self, payload: &MpVal) {
        if self.no_power {
            return;
        }
        let (Some(port), Some(vals)) = (
            payload.get("port").and_then(MpVal::as_i64),
            payload.get("values"),
        ) else {
            return;
        };
        let complete = match port {
            0 => numbers(vals, &HEAD_PROPS).map(|q| self.neck.on_reading(q, None)),
            1 | 2 => numbers(vals, &Q_PROPS).map(|q| {
                let dq = numbers(vals, &DQ_PROPS);
                self.arms[port as usize - 1].on_reading(q, dq);
            }),
            3 => numbers(vals, &BASE_PROPS).map(|[x, y, yaw, vx, vy, wz, tilt]| {
                self.odom = [x, y, yaw];
                self.base_v = [vx, vy, wz];
                self.tilt_deg = tilt;
            }),
            4 | 5 => numbers(vals, &["opening", "grip_force"]).map(|[width, force]| {
                let g = if port == 4 {
                    &mut self.right_grip
                } else {
                    &mut self.left_grip
                };
                g.width_mm = width;
                g.force_n = force;
                g.holding = vals.get("holding").and_then(MpVal::as_bool) == Some(true);
                g.kit = match vals.get("fingertip_kit").and_then(MpVal::as_str) {
                    Some("finray") => FingertipKit::FinRay,
                    _ => FingertipKit::Hard,
                };
                g.force_cap_n = g.kit.force_cap_n();
            }),
            _ => None,
        };
        if complete.is_some() {
            self.fresh[port as usize].read_now();
        }
    }

    fn on_invoke_ack(&mut self, fr: &Frame) {
        let Sent::Invoke(port) = self.sent.what(fr.rref) else {
            return;
        };
        let text = |k: &str| fr.payload.get(k).and_then(MpVal::as_str).unwrap_or("");
        let call = self.calls[usize::from(port)]
            .as_mut()
            .filter(|c| c.id == text("call_id"));
        if !matches!(text("status"), "accepted" | "clamped") {
            let what = call.map_or("a command", |c| c.action);
            let why = format!(
                "the core refused {what} on {}: {}",
                PORT_NAMES[usize::from(port)],
                code_text(&fr.payload, "detail")
            );
            self.fail_motion(safe_bits::CORE_FAULT, &why);
            return;
        }
        let Some(call) = call else { return };
        call.acked = true;
        // What the core applies is what counts as the target.
        let Some(applied) = fr.payload.get("applied") else {
            return;
        };
        if port == NECK_PORT {
            if let Some(q) = numbers(applied, &HEAD_PROPS) {
                self.neck.target = Some(q);
            }
        } else if port < BASE_PORT {
            if let Some(q) = numbers(applied, &["s1", "s2", "s3", "s4", "s5"]) {
                self.arms[usize::from(port) - 1].target = Some(q);
            }
        }
    }

    /// Every end other than "done" is a fault, whatever its name.
    fn on_action_done(&mut self, fr: &Frame) {
        let text = |k: &str| fr.payload.get(k).and_then(MpVal::as_str).unwrap_or("");
        let port = fr.payload.get("port").and_then(MpVal::as_i64).unwrap_or(-1);
        let slot = usize::try_from(port).ok().filter(|&p| p < NPORT);
        let current = slot.and_then(|p| self.calls[p].take_if(|c| c.id == text("call_id")));
        if text("status") == "done" {
            if current.is_some() {
                match port {
                    0 => self.neck.reported_done(),
                    1 | 2 => self.arms[port as usize - 1].reported_done(),
                    _ => {}
                }
                self.request_read(port as u8); // confirms the arrival
            }
            return;
        }
        // An action that was replaced or stopped from here ends as "aborted" without a code.
        let code = fr.payload.get("code").and_then(MpVal::as_i64);
        if current.is_none() && text("status") == "aborted" && code == Some(0) {
            return;
        }
        let why = format!(
            "{} on {} {}: {}",
            current.as_ref().map_or("an action", |c| c.action),
            slot.map_or("the core", |p| PORT_NAMES[p]),
            text("status"),
            code_text(&fr.payload, "result"),
        );
        self.fail_motion(safe_bits::CORE_FAULT, &why);
    }

    /// Every critical event is a fault, whatever its name.
    fn on_event(&mut self, payload: &MpVal) {
        let text = |k: &str| payload.get(k).and_then(MpVal::as_str).unwrap_or("");
        let port = payload.get("port").and_then(MpVal::as_i64).unwrap_or(-1);
        let slot = usize::try_from(port).ok().filter(|&p| p < NPORT);
        let ev = text("event");
        if let Some(p) = slot {
            match ev {
                "port_attached" | "port_detached" => {
                    self.forget_reading(p as u8);
                    self.fresh[p].all_back();
                    self.ports_dirty = true;
                }
                // Its last angle would still be read back, but it is no longer a measurement.
                "servo_lost" | "servo_back" => {
                    let id = payload.get("data").and_then(|d| d.get("servo"));
                    if let Some(id) = id.and_then(MpVal::as_u64) {
                        self.fresh[p].set_lost(id as u32, ev == "servo_lost");
                    }
                    self.ports_dirty = true; // names the next silent servo, if there is one
                }
                _ => {}
            }
        }
        // Events from before this session are replayed after `HELLO`; the port list that follows
        // tells what still holds.
        if self.settling.is_some() || text("severity") != "critical" {
            return;
        }
        self.ports_dirty = true;
        if ev == "estop_pressed" {
            self.power_cut();
            self.estop_from_core();
            return;
        }
        let bit = match ev {
            "host_timeout" => safe_bits::HOST_TIMEOUT,
            _ => safe_bits::CORE_FAULT,
        };
        let why = format!(
            "{ev} on {} ({})",
            slot.map_or("the core", |p| PORT_NAMES[p]),
            payload.get("data").map(plain_text).unwrap_or_default()
        );
        self.fail_motion(bit, &why);
    }

    fn on_port_ctrl(&mut self, fr: &Frame) {
        let Some(r) = self.resume.filter(|r| !r.carried_out && r.seq == fr.rref) else {
            return;
        };
        // The button was pressed. Read where everything is now, and ask once more whether the safe
        // stop is really gone.
        self.power_back();
        for port in 0..NPORT as u8 {
            self.request_read(port);
        }
        if let Ok(seq) = self.send_list_ports() {
            self.resume = Some(ResumeWait {
                seq,
                carried_out: true,
                ..r
            });
        }
    }

    fn on_error(&mut self, fr: &Frame) {
        let code = error_name(&fr.payload);
        let why = code_text(&fr.payload, "detail");
        // This answer may take 10 s, much longer than the log of requests goes back.
        if self.resume.is_some_and(|r| r.seq == fr.rref) {
            let hint = match code {
                "E_CONFIRM" => "the confirm button was not pressed",
                _ => "the core refused to resume",
            };
            self.finish_resume(CommandOutcome::err(code, format!("{hint} ({why})")));
            return;
        }
        match self.sent.what(fr.rref) {
            Sent::Hello => {
                self.hello_refused = Some(format!("the core refused HELLO: {why}"));
            }
            Sent::Invoke(port) => {
                let what = self.calls[usize::from(port)]
                    .as_ref()
                    .map_or("a command", |c| c.action);
                let why = format!(
                    "the core refused {what} on {}: {why}",
                    PORT_NAMES[usize::from(port)]
                );
                self.fail_motion(safe_bits::CORE_FAULT, &why);
            }
            _ if code == "E_VERSION" => {
                // The core has closed the session, because it did not hear from here in time.
                let open = self.settling.is_none()
                    && matches!(
                        self.safety.state_name(),
                        SafetyStateName::Armed | SafetyStateName::Disarmed
                    );
                if open {
                    self.fail_motion(safe_bits::HOST_TIMEOUT, "the core closed the session");
                }
            }
            Sent::Read => self.ports_dirty = true,
            _ => {}
        }
    }

    // ---- Snapshot

    fn arm_state(&self, side: Side) -> ArmState {
        let arm = &self.arms[arm_index(side)];
        let toff = self.tool_offset(side);
        let q_deg = self.arm_q(side);
        let chain = q_deg.map(|q| kin::arm_chain(q, side, toff));
        ArmState {
            feedback: self.feedback(side.shoulder_port()),
            q_deg,
            dq_deg_s: arm.dq.filter(|_| q_deg.is_some()),
            tcp_mm: chain.map(|c| c.tcp),
            elbow_mm: chain.map(|c| c.elbow),
            wrist_mm: chain.map(|c| c.wrist),
            tool_offset_mm: toff,
            target_deg: arm.target,
            moving: arm.in_motion(),
            target_reached: q_deg.is_some() && arm.reached(),
        }
    }

    /// Build a complete immutable [`RobotSnapshot`]. Positions are readings, see [`Feedback`].
    pub fn snapshot(&self) -> RobotSnapshot {
        let [vx, vy, wz] = self.base_v;
        let neck = self.neck_deg();
        let q = self.jitter.quantiles();
        RobotSnapshot {
            seq: self.tick_count,
            t_us: self.sim_time_us,
            simulation: self.transport.is_simulation(),
            transport_name: self.transport.name().to_owned(),
            safety_state: self.safety.state_name(),
            safety_flags: self.safety.active_flags(),
            safety_reason: self.safety.reason().to_owned(),
            link_error: self.link_error.clone(),
            resume_pending: self.resume.is_some(),
            sys_arm_latch: self.transport.sys_arm_latch() && !self.core_in_estop(),
            vbat_v: self.vbat_v,
            ibat_ma: self.ibat_ma,
            active_brain: self.active_brain,
            recording: self.recorder.is_some(),
            recorded_frames: self.recorder.as_ref().map_or(0, EpisodeRecorder::frames),
            left_arm: self.arm_state(Side::Left),
            right_arm: self.arm_state(Side::Right),
            left_gripper: GripperState {
                feedback: self.feedback(Side::Left.wrist_port()),
                ..self.left_grip
            },
            right_gripper: GripperState {
                feedback: self.feedback(Side::Right.wrist_port()),
                ..self.right_grip
            },
            base: BaseState {
                feedback: self.feedback(BASE_PORT),
                odom_x_mm: self.odom[0],
                odom_y_mm: self.odom[1],
                odom_yaw_deg: self.odom[2],
                vx_mm_s: vx,
                vy_mm_s: vy,
                wz_deg_s: wz,
                tilt_deg: self.tilt_deg,
                wheel_rim_mm_s: kin::wheel_speeds(vx, vy, wz),
                cmd: self.base_ramp.current,
            },
            head: HeadState {
                feedback: self.feedback(NECK_PORT),
                yaw_deg: neck.map(|q| q[0]),
                pitch_deg: neck.map(|q| q[1]),
                target_deg: self.neck.target,
                moving: self.neck.in_motion(),
                target_reached: neck.is_some() && self.neck.reached(),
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
                neck,
                self.locked_block.as_deref(),
                self.demo.phase,
                self.demo.peak_force_n,
            ),
        }
    }
}

const fn arm_index(side: Side) -> usize {
    side.shoulder_port() as usize - 1
}

/// All of `keys` as finite numbers, or nothing.
fn numbers<const N: usize>(vals: &MpVal, keys: &[&str; N]) -> Option<[f64; N]> {
    let mut out = [0.0; N];
    for (x, key) in out.iter_mut().zip(keys) {
        *x = vals
            .get(key)
            .and_then(MpVal::as_f64)
            .filter(|v| v.is_finite())?;
    }
    Some(out)
}

/// `E_...` name of the code in a reply.
fn error_name(payload: &MpVal) -> &'static str {
    payload
        .get("code")
        .and_then(MpVal::as_u64)
        .and_then(|c| u8::try_from(c).ok())
        .and_then(ErrCode::from_u8)
        .map_or("unknown code", ErrCode::name)
}

/// Code and explanation of a reply, for people to read.
fn code_text(payload: &MpVal, detail_key: &str) -> String {
    let detail = payload.get(detail_key).map(plain_text).unwrap_or_default();
    format!("{} {detail}", error_name(payload))
        .trim_end()
        .to_owned()
}

/// The servo that the text of a ready port calls silent or restarted: 3 in "舵机 3（s3）没有应答".
/// Its other notes, such as a missing load cell, do not touch the readings.
fn silent_servo(detail: &str) -> Option<u32> {
    let (id, _) = detail.strip_prefix("舵机 ")?.split_once('（')?;
    id.parse().ok()
}

fn plain_text(v: &MpVal) -> String {
    match v {
        MpVal::Str(s) => s.clone(),
        MpVal::Int(i) => i.to_string(),
        MpVal::Uint(u) => u.to_string(),
        MpVal::Float(f) => format!("{f:.1}"),
        MpVal::Bool(b) => b.to_string(),
        MpVal::Map(items) => {
            let parts: Vec<String> = items
                .iter()
                .map(|(k, v)| format!("{}={}", plain_text(k), plain_text(v)))
                .collect();
            parts.join(", ")
        }
        MpVal::Nil | MpVal::Bin(_) | MpVal::Arr(_) => String::new(),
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

type Reply = mpsc::SyncSender<CommandOutcome>;

struct Envelope {
    cmd: ControlCommand,
    reply: Option<Reply>,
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

    /// Send a command and wait for its outcome: up to 2 s, and up to 20 s for a resume, which
    /// needs someone to press the confirm button on the robot.
    pub fn call(&self, cmd: ControlCommand) -> CommandOutcome {
        let wait = match cmd {
            ControlCommand::Resume { .. } => Duration::from_secs(20),
            _ => Duration::from_secs(2),
        };
        match self.submit(cmd).recv_timeout(wait) {
            Ok(out) => out,
            Err(mpsc::RecvTimeoutError::Timeout) => {
                CommandOutcome::err("E_TIMEOUT", "control loop reply timed out")
            }
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                CommandOutcome::err("E_INTERNAL", "control loop exited")
            }
        }
    }

    /// Send a command without waiting; its outcome arrives on the returned channel.
    pub fn submit(&self, cmd: ControlCommand) -> mpsc::Receiver<CommandOutcome> {
        if matches!(cmd, ControlCommand::StopAll { .. }) {
            self.urgent_estop.store(true, Ordering::SeqCst);
        }
        let (rtx, rrx) = mpsc::sync_channel(1);
        // If the loop has ended, the sender is dropped here and the receiver reports it.
        let _ = self.tx.send(Envelope {
            cmd,
            reply: Some(rtx),
        });
        rrx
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
                let mut resume_reply: Option<Reply> = None;

                while !stop_bg.load(Ordering::Relaxed) {
                    if estop_bg.swap(false, Ordering::SeqCst) {
                        controller.execute_estop("urgent_estop");
                        if let Ok(mut guard) = snap_bg.write() {
                            *guard = controller.snapshot();
                        }
                    }
                    let mut pending_replies = Vec::new();
                    loop {
                        // A resume is answered when the core has answered it, often much later.
                        if let Some(out) = controller.take_resume_outcome() {
                            pending_replies.extend(resume_reply.take().map(|r| (r, out)));
                        }
                        let Ok(env) = rx.try_recv() else { break };
                        let out = controller.handle_command(env.cmd);
                        if out.code == E_PENDING {
                            resume_reply = env.reply;
                        } else if let Some(r) = env.reply {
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

                    // A lost link shows in the snapshot, and every further command reports it.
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

    #[test]
    fn controller_parses_optional_core_ibat_ma_and_fallback() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        ctrl.connect().unwrap();
        assert_eq!(ctrl.snapshot().ibat_ma, None);

        // Simulate LIST_PORTS carrying optional INA219 (0x45) `core.ibat_ma`.
        let with_ina = Frame::new(
            MsgType::Ports,
            10,
            0,
            0,
            MpVal::map([
                ("ports", MpVal::Arr(Vec::new())),
                (
                    "core",
                    MpVal::map([
                        ("vbat", MpVal::from(11.88)),
                        ("ibat_ma", MpVal::from(2450)),
                        ("estop", MpVal::Bool(false)),
                    ]),
                ),
            ]),
        );
        ctrl.ingest_frame(&with_ina);
        let snap = ctrl.snapshot();
        assert!((snap.vbat_v - 11.88).abs() < 1e-6);
        assert_eq!(snap.ibat_ma, Some(2450));

        // Simulate INA219 NACK fallback (field omitted -> None).
        let without_ina = Frame::new(
            MsgType::Ports,
            11,
            0,
            0,
            MpVal::map([
                ("ports", MpVal::Arr(Vec::new())),
                (
                    "core",
                    MpVal::map([("vbat", MpVal::from(12.2)), ("estop", MpVal::Bool(false))]),
                ),
            ]),
        );
        ctrl.ingest_frame(&without_ina);
        let snap2 = ctrl.snapshot();
        assert!((snap2.vbat_v - 12.2).abs() < 1e-6);
        assert_eq!(snap2.ibat_ma, None);
    }
}
