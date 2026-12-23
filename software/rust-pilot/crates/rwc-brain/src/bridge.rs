//! Zero-dependency UDP/JSON telemetry & control bridge for ROS 2, `dora-rs`, and Foxglove Studio.
//!
//! Strictly `#![forbid(unsafe_code)]`, zero CycloneDDS / ROS 2 / C++ dependencies.
//! All physical actuation stays behind [`PermissionMode`] and [`AuditLogger`]; emergency stop
//! (`cmd: "estop"`) unconditionally bypasses permission mode and sequence monotonicity.

#![forbid(unsafe_code)]

use std::fmt;
use std::io;
use std::net::{SocketAddr, UdpSocket};
use std::path::PathBuf;
use std::time::{Duration, Instant};

use rwc_core::{
    CommandOutcome, ControlCommand, Controller, IncidentKind, IncidentSeverity, PilotHandle,
    RobotSnapshot, SafetyLimits, SafetyStateName, Side, SimTransport, SubsystemId, Vetbook,
    DEFAULT_HZ,
};
use serde::{Deserialize, Serialize};

use crate::governance::{redact_secrets, AuditLogger, PermissionMode};

pub const BRIDGE_TELEMETRY_SCHEMA: &str = "rwc.bridge.telemetry.v1";
pub const BRIDGE_ACK_SCHEMA: &str = "rwc.bridge.ack.v1";
pub const DEFAULT_BRIDGE_BIND: &str = "127.0.0.1:9450";
pub const DEFAULT_BRIDGE_TIMEOUT_MS: u64 = 250;
pub const DEFAULT_BRIDGE_TELEMETRY_HZ: u32 = 50;
pub const MAX_BRIDGE_DATAGRAM_BYTES: usize = 2048;

/// Exact 12 revolute URDF joint names matching `hardware/humanoid-a/description/rwc_h1a.urdf`.
///
/// Gripper widths (`gripper_width_mm.{left,right}`) map directly to the 4 URDF prismatic finger
/// joints (`j_l_finger_a`, `j_l_finger_b`, `j_r_finger_a`, `j_r_finger_b`) via
/// `half_width_m = width_mm * 0.0005`.
pub const URDF_REVOLUTE_JOINT_NAMES: [&str; 12] = [
    "j_neck_yaw",
    "j_neck_pitch",
    "j_r_s1",
    "j_r_s2",
    "j_r_s3",
    "j_r_s4",
    "j_r_s5",
    "j_l_s1",
    "j_l_s2",
    "j_l_s3",
    "j_l_s4",
    "j_l_s5",
];

fn default_arm_speed_deg_s() -> f64 {
    40.0
}

fn default_drive_ttl_ms() -> u32 {
    250
}

fn default_gripper_speed_mm_s() -> f64 {
    35.0
}

fn default_neck_speed_deg_s() -> f64 {
    60.0
}

fn round3(v: f64) -> f64 {
    if v.is_finite() {
        (v * 1000.0).round() / 1000.0
    } else {
        0.0
    }
}

fn round3_arr3(v: [f64; 3]) -> [f64; 3] {
    [round3(v[0]), round3(v[1]), round3(v[2])]
}

#[derive(Debug)]
pub enum BridgeError {
    Io(io::Error),
    Codec(String),
    OversizeDatagram { len: usize, max: usize },
    InvalidConfig(String),
}

impl fmt::Display for BridgeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(e) => write!(f, "bridge I/O error: {e}"),
            Self::Codec(s) => write!(f, "bridge codec error: {s}"),
            Self::OversizeDatagram { len, max } => {
                write!(f, "bridge datagram {len} B exceeds limit {max} B")
            }
            Self::InvalidConfig(s) => write!(f, "invalid bridge config: {s}"),
        }
    }
}

impl std::error::Error for BridgeError {}

impl From<io::Error> for BridgeError {
    fn from(value: io::Error) -> Self {
        Self::Io(value)
    }
}

/// Paired left/right end-effector scalar or vector value.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct DualSide<T> {
    pub left: T,
    pub right: T,
}

/// MTU-safe (`< 2 KiB`) outbound UDP telemetry JSON datagram.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RwcBridgeTelemetry {
    pub schema: String,
    pub seq: u64,
    pub t_us: u64,
    pub mode: String,
    pub safety_state: SafetyStateName,
    pub simulation: bool,
    pub joint_names: Vec<String>,
    pub joint_positions_deg: Vec<f64>,
    pub joints_fresh: bool,
    pub tcp_mm: DualSide<Option<[f64; 3]>>,
    pub gripper_width_mm: DualSide<f64>,
    pub gripper_force_n: DualSide<f64>,
    pub base_vel: [f64; 3],
    pub ibat_ma: Option<i32>,
    pub estop: bool,
    pub faults: Vec<String>,
    pub vetbook_incident_count: u64,
}

impl RwcBridgeTelemetry {
    /// Build a compact telemetry datagram from a [`RobotSnapshot`].
    pub fn from_snapshot(
        seq: u64,
        snap: &RobotSnapshot,
        mode: PermissionMode,
        vetbook_incident_count: u64,
    ) -> Self {
        let neck_yaw = snap.head.yaw_deg.unwrap_or(0.0);
        let neck_pitch = snap.head.pitch_deg.unwrap_or(0.0);
        let right_q = snap.right_arm.q_deg.unwrap_or([0.0; 5]);
        let left_q = snap.left_arm.q_deg.unwrap_or([0.0; 5]);
        let joints_fresh = snap.head.feedback.is_fresh()
            && snap.right_arm.feedback.is_fresh()
            && snap.left_arm.feedback.is_fresh();

        let joint_positions_deg = vec![
            round3(neck_yaw),
            round3(neck_pitch),
            round3(right_q[0]),
            round3(right_q[1]),
            round3(right_q[2]),
            round3(right_q[3]),
            round3(right_q[4]),
            round3(left_q[0]),
            round3(left_q[1]),
            round3(left_q[2]),
            round3(left_q[3]),
            round3(left_q[4]),
        ];

        let mut faults = snap.safety_flags.clone();
        if let Some(err) = &snap.link_error {
            faults.push(format!("link_error:{}", redact_secrets(err)));
        }
        if snap.safety_state == SafetyStateName::Fault && faults.is_empty() {
            faults.push("fault_state".to_owned());
        }

        Self {
            schema: BRIDGE_TELEMETRY_SCHEMA.to_owned(),
            seq,
            t_us: snap.t_us,
            mode: mode.as_str().to_owned(),
            safety_state: snap.safety_state,
            simulation: snap.simulation,
            joint_names: URDF_REVOLUTE_JOINT_NAMES
                .iter()
                .map(|s| (*s).to_owned())
                .collect(),
            joint_positions_deg,
            joints_fresh,
            tcp_mm: DualSide {
                left: snap.left_arm.tcp_mm.map(round3_arr3),
                right: snap.right_arm.tcp_mm.map(round3_arr3),
            },
            gripper_width_mm: DualSide {
                left: round3(snap.left_gripper.width_mm),
                right: round3(snap.right_gripper.width_mm),
            },
            gripper_force_n: DualSide {
                left: round3(snap.left_gripper.force_n),
                right: round3(snap.right_gripper.force_n),
            },
            base_vel: round3_arr3([snap.base.vx_mm_s, snap.base.vy_mm_s, snap.base.wz_deg_s]),
            ibat_ma: snap.ibat_ma,
            estop: snap.safety_state == SafetyStateName::EStopped,
            faults,
            vetbook_incident_count,
        }
    }

    /// Encode this telemetry frame as compact JSON, verifying `< 2 KiB` MTU safety.
    pub fn encode_datagram(&self) -> Result<Vec<u8>, BridgeError> {
        let bytes = serde_json::to_vec(self).map_err(|e| BridgeError::Codec(e.to_string()))?;
        if bytes.len() > MAX_BRIDGE_DATAGRAM_BYTES {
            return Err(BridgeError::OversizeDatagram {
                len: bytes.len(),
                max: MAX_BRIDGE_DATAGRAM_BYTES,
            });
        }
        Ok(bytes)
    }
}

/// Inbound command payload accepted over UDP JSON.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "cmd", rename_all = "snake_case")]
pub enum BridgeCommandPayload {
    /// Non-mutating keepalive / telemetry peer registration (allowed in `read-only` mode).
    Ping,
    /// Unconditional emergency stop (ALWAYS bypasses permission mode and sequence monotonicity).
    Estop {
        #[serde(default)]
        reason: String,
    },
    Arm,
    Disarm,
    Resume {
        confirmed: bool,
    },
    MoveArm {
        side: Side,
        q_deg: [f64; 5],
        #[serde(default = "default_arm_speed_deg_s")]
        speed_deg_s: f64,
    },
    NudgeTcp {
        side: Side,
        dx_mm: f64,
        dy_mm: f64,
        dz_mm: f64,
        #[serde(default = "default_arm_speed_deg_s")]
        speed_deg_s: f64,
    },
    DriveBase {
        vx_mm_s: f64,
        vy_mm_s: f64,
        wz_deg_s: f64,
        #[serde(default = "default_drive_ttl_ms")]
        ttl_ms: u32,
    },
    SetGripper {
        side: Side,
        width_mm: f64,
        #[serde(default = "default_gripper_speed_mm_s")]
        speed_mm_s: f64,
    },
    GripUntilForce {
        side: Side,
        force_n: f64,
        #[serde(default = "default_gripper_speed_mm_s")]
        speed_mm_s: f64,
    },
    LookAt {
        yaw_deg: f64,
        pitch_deg: f64,
        #[serde(default = "default_neck_speed_deg_s")]
        speed_deg_s: f64,
    },
}

impl BridgeCommandPayload {
    pub const fn name(&self) -> &'static str {
        match self {
            Self::Ping => "ping",
            Self::Estop { .. } => "estop",
            Self::Arm => "arm",
            Self::Disarm => "disarm",
            Self::Resume { .. } => "resume",
            Self::MoveArm { .. } => "move_arm",
            Self::NudgeTcp { .. } => "nudge_tcp",
            Self::DriveBase { .. } => "drive_base",
            Self::SetGripper { .. } => "set_gripper",
            Self::GripUntilForce { .. } => "grip_until_force",
            Self::LookAt { .. } => "look_at",
        }
    }

    pub const fn is_mutating(&self) -> bool {
        !matches!(self, Self::Ping | Self::Estop { .. })
    }

    pub fn validate_finite(&self) -> Result<(), String> {
        let all_finite = match self {
            Self::Ping | Self::Estop { .. } | Self::Arm | Self::Disarm | Self::Resume { .. } => {
                true
            }
            Self::MoveArm {
                q_deg, speed_deg_s, ..
            } => q_deg.iter().all(|v| v.is_finite()) && speed_deg_s.is_finite(),
            Self::NudgeTcp {
                dx_mm,
                dy_mm,
                dz_mm,
                speed_deg_s,
                ..
            } => {
                dx_mm.is_finite()
                    && dy_mm.is_finite()
                    && dz_mm.is_finite()
                    && speed_deg_s.is_finite()
            }
            Self::DriveBase {
                vx_mm_s,
                vy_mm_s,
                wz_deg_s,
                ..
            } => vx_mm_s.is_finite() && vy_mm_s.is_finite() && wz_deg_s.is_finite(),
            Self::SetGripper {
                width_mm,
                speed_mm_s,
                ..
            } => width_mm.is_finite() && speed_mm_s.is_finite(),
            Self::GripUntilForce {
                force_n,
                speed_mm_s,
                ..
            } => force_n.is_finite() && speed_mm_s.is_finite(),
            Self::LookAt {
                yaw_deg,
                pitch_deg,
                speed_deg_s,
            } => yaw_deg.is_finite() && pitch_deg.is_finite() && speed_deg_s.is_finite(),
        };
        if all_finite {
            Ok(())
        } else {
            Err("non-finite numeric argument".to_owned())
        }
    }

    pub fn to_control_command(&self) -> Option<ControlCommand> {
        match self {
            Self::Ping => None,
            Self::Estop { reason } => Some(ControlCommand::StopAll {
                reason: if reason.trim().is_empty() {
                    "udp_bridge_estop".to_owned()
                } else {
                    redact_secrets(reason)
                },
            }),
            Self::Arm => Some(ControlCommand::Arm),
            Self::Disarm => Some(ControlCommand::Disarm),
            Self::Resume { confirmed } => Some(ControlCommand::Resume {
                confirmed: *confirmed,
            }),
            Self::MoveArm {
                side,
                q_deg,
                speed_deg_s,
            } => Some(ControlCommand::MoveArmJoints {
                side: *side,
                q_deg: *q_deg,
                speed_deg_s: *speed_deg_s,
            }),
            Self::NudgeTcp {
                side,
                dx_mm,
                dy_mm,
                dz_mm,
                speed_deg_s,
            } => Some(ControlCommand::NudgeTcp {
                side: *side,
                dx_mm: *dx_mm,
                dy_mm: *dy_mm,
                dz_mm: *dz_mm,
                speed_deg_s: *speed_deg_s,
            }),
            Self::DriveBase {
                vx_mm_s,
                vy_mm_s,
                wz_deg_s,
                ttl_ms,
            } => Some(ControlCommand::DriveBase {
                vx_mm_s: *vx_mm_s,
                vy_mm_s: *vy_mm_s,
                wz_deg_s: *wz_deg_s,
                ttl_ms: *ttl_ms,
            }),
            Self::SetGripper {
                side,
                width_mm,
                speed_mm_s,
            } => Some(ControlCommand::SetGripper {
                side: *side,
                width_mm: *width_mm,
                speed_mm_s: *speed_mm_s,
            }),
            Self::GripUntilForce {
                side,
                force_n,
                speed_mm_s,
            } => Some(ControlCommand::GripUntilForce {
                side: *side,
                force_n: *force_n,
                speed_mm_s: *speed_mm_s,
            }),
            Self::LookAt {
                yaw_deg,
                pitch_deg,
                speed_deg_s,
            } => Some(ControlCommand::LookAt {
                yaw_deg: *yaw_deg,
                pitch_deg: *pitch_deg,
                speed_deg_s: *speed_deg_s,
            }),
        }
    }
}

/// Top-level inbound UDP command datagram carrying a monotonic sequence number.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RwcBridgeCommand {
    pub seq: u64,
    #[serde(flatten)]
    pub payload: BridgeCommandPayload,
}

/// Reply datagram sent back to the sender of every inbound [`RwcBridgeCommand`].
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RwcBridgeAck {
    pub schema: String,
    pub seq: u64,
    pub ok: bool,
    pub code: String,
    pub message: String,
    pub estop: bool,
}

impl RwcBridgeAck {
    fn new(seq: u64, ok: bool, code: &str, message: impl Into<String>, estop: bool) -> Self {
        Self {
            schema: BRIDGE_ACK_SCHEMA.to_owned(),
            seq,
            ok,
            code: code.to_owned(),
            message: redact_secrets(&message.into()),
            estop,
        }
    }
}

/// Abstract command target so [`UdpBridgeServer`] works identically on both single-threaded
/// [`Controller`] (deterministic loopback / tests) and multi-threaded [`PilotHandle`] (live CLI).
pub trait BridgeExecutor {
    fn snapshot(&self) -> RobotSnapshot;
    fn execute(&mut self, cmd: ControlCommand) -> CommandOutcome;
    fn estop_now(&mut self, reason: &str);
}

impl BridgeExecutor for Controller {
    fn snapshot(&self) -> RobotSnapshot {
        Controller::snapshot(self)
    }

    fn execute(&mut self, cmd: ControlCommand) -> CommandOutcome {
        Controller::handle_command(self, cmd)
    }

    fn estop_now(&mut self, reason: &str) {
        Controller::execute_estop(self, reason);
    }
}

impl BridgeExecutor for PilotHandle {
    fn snapshot(&self) -> RobotSnapshot {
        PilotHandle::snapshot(self)
    }

    fn execute(&mut self, cmd: ControlCommand) -> CommandOutcome {
        PilotHandle::call(self, cmd)
    }

    fn estop_now(&mut self, reason: &str) {
        PilotHandle::estop_now(self, reason);
    }
}

/// Runtime configuration for [`UdpBridgeServer`].
#[derive(Debug, Clone)]
pub struct UdpBridgeConfig {
    pub bind_addr: String,
    pub telemetry_peer: Option<SocketAddr>,
    pub mode: PermissionMode,
    pub bridge_timeout_ms: u64,
    pub telemetry_hz: u32,
    pub audit_log: Option<PathBuf>,
}

impl Default for UdpBridgeConfig {
    fn default() -> Self {
        Self {
            bind_addr: DEFAULT_BRIDGE_BIND.to_owned(),
            telemetry_peer: None,
            mode: PermissionMode::SimOnly,
            bridge_timeout_ms: DEFAULT_BRIDGE_TIMEOUT_MS,
            telemetry_hz: DEFAULT_BRIDGE_TELEMETRY_HZ,
            audit_log: None,
        }
    }
}

/// Non-blocking UDP telemetry/command bridge with permission gating, sequence monotonicity,
/// dead-man timeout, audit logging, and Vetbook incident tracking.
pub struct UdpBridgeServer {
    socket: UdpSocket,
    local_addr: SocketAddr,
    config: UdpBridgeConfig,
    active_peer: Option<SocketAddr>,
    audit: Option<AuditLogger>,
    vetbook: Vetbook,
    telemetry_seq: u64,
    last_cmd_seq: u64,
    last_motion_rx: Option<Instant>,
    motion_active: bool,
    deadman_stops: u64,
    rx_buf: [u8; MAX_BRIDGE_DATAGRAM_BYTES + 256],
}

impl UdpBridgeServer {
    pub fn bind(config: UdpBridgeConfig) -> Result<Self, BridgeError> {
        let audit = match &config.audit_log {
            Some(path) => Some(AuditLogger::open(path)?),
            None => None,
        };
        Self::bind_with_audit(config, audit)
    }

    pub fn bind_with_audit(
        config: UdpBridgeConfig,
        audit: Option<AuditLogger>,
    ) -> Result<Self, BridgeError> {
        if config.bridge_timeout_ms < 20 {
            return Err(BridgeError::InvalidConfig(
                "bridge_timeout_ms must be >= 20 ms".to_owned(),
            ));
        }
        let socket = UdpSocket::bind(&config.bind_addr)?;
        socket.set_nonblocking(true)?;
        let local_addr = socket.local_addr()?;
        let active_peer = config.telemetry_peer;
        let mut vetbook = Vetbook::new();
        vetbook.mark_healthy(SubsystemId::HostLink, 0);
        Ok(Self {
            socket,
            local_addr,
            config,
            active_peer,
            audit,
            vetbook,
            telemetry_seq: 0,
            last_cmd_seq: 0,
            last_motion_rx: None,
            motion_active: false,
            deadman_stops: 0,
            rx_buf: [0u8; MAX_BRIDGE_DATAGRAM_BYTES + 256],
        })
    }

    pub const fn local_addr(&self) -> SocketAddr {
        self.local_addr
    }

    pub const fn mode(&self) -> PermissionMode {
        self.config.mode
    }

    pub fn set_mode(&mut self, mode: PermissionMode) {
        self.config.mode = mode;
    }

    pub fn active_peer(&self) -> Option<SocketAddr> {
        self.active_peer
    }

    pub fn audit_records_written(&self) -> u64 {
        self.audit.as_ref().map_or(0, AuditLogger::records_written)
    }

    pub const fn deadman_stops(&self) -> u64 {
        self.deadman_stops
    }

    pub fn vetbook_incident_count(&self) -> u64 {
        self.vetbook.total_events()
    }

    pub const fn telemetry_seq(&self) -> u64 {
        self.telemetry_seq
    }

    /// Drain all currently queued non-blocking UDP command packets and reply to each sender.
    pub fn poll_incoming<E: BridgeExecutor>(
        &mut self,
        exec: &mut E,
        now: Instant,
    ) -> Result<usize, BridgeError> {
        let mut processed = 0usize;
        // Bound per-poll batch so a UDP flood cannot starve telemetry or dead-man checks.
        for _ in 0..64 {
            match self.socket.recv_from(&mut self.rx_buf) {
                Ok((n, src)) => {
                    if self.config.telemetry_peer.is_none() {
                        self.active_peer = Some(src);
                    }
                    let payload = self.rx_buf[..n].to_vec();
                    let ack = self.handle_raw_datagram(&payload, exec, now);
                    if let Ok(reply) = serde_json::to_vec(&ack) {
                        let _ = self.socket.send_to(&reply, src);
                    }
                    processed += 1;
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) => return Err(BridgeError::Io(e)),
            }
        }
        Ok(processed)
    }

    /// Process one raw JSON command datagram against governance, sequence monotonicity, and executor.
    pub fn handle_raw_datagram<E: BridgeExecutor>(
        &mut self,
        raw: &[u8],
        exec: &mut E,
        now: Instant,
    ) -> RwcBridgeAck {
        let snap = exec.snapshot();
        if raw.len() > MAX_BRIDGE_DATAGRAM_BYTES {
            let msg = format!(
                "datagram {} B exceeds {} B limit",
                raw.len(),
                MAX_BRIDGE_DATAGRAM_BYTES
            );
            self.log_audit("bridge_rx", false, "E_OVERSIZE", false, &msg);
            return RwcBridgeAck::new(
                0,
                false,
                "E_OVERSIZE",
                msg,
                snap.safety_state == SafetyStateName::EStopped,
            );
        }

        let cmd: RwcBridgeCommand = match serde_json::from_slice(raw) {
            Ok(c) => c,
            Err(e) => {
                let msg = format!("malformed bridge JSON: {e}");
                self.log_audit("bridge_rx", false, "E_INVALID", false, &msg);
                return RwcBridgeAck::new(
                    0,
                    false,
                    "E_INVALID",
                    msg,
                    snap.safety_state == SafetyStateName::EStopped,
                );
            }
        };

        self.handle_command(cmd, exec, now)
    }

    /// Process a parsed [`RwcBridgeCommand`].
    pub fn handle_command<E: BridgeExecutor>(
        &mut self,
        cmd: RwcBridgeCommand,
        exec: &mut E,
        now: Instant,
    ) -> RwcBridgeAck {
        let tool = cmd.payload.name();

        // 1. E-STOP ALWAYS bypasses permission mode AND sequence monotonicity!
        if let BridgeCommandPayload::Estop { ref reason } = cmd.payload {
            let safe_reason = if reason.trim().is_empty() {
                "udp_bridge_estop".to_owned()
            } else {
                redact_secrets(reason)
            };
            exec.estop_now(&safe_reason);
            self.motion_active = false;
            self.last_motion_rx = None;
            let after = exec.snapshot();
            self.vetbook.record_incident(
                SubsystemId::SafetyGuard,
                IncidentKind::Estop,
                IncidentSeverity::Critical,
                0.0,
                after.t_us,
            );
            self.log_audit(tool, true, "OK", true, &safe_reason);
            return RwcBridgeAck::new(
                cmd.seq,
                true,
                "OK",
                format!("E-STOP engaged ({safe_reason})"),
                true,
            );
        }

        let snap = exec.snapshot();
        let is_estop = snap.safety_state == SafetyStateName::EStopped;

        // 2. Enforce strictly increasing sequence numbers for non-E-STOP commands.
        if cmd.seq == 0 || cmd.seq <= self.last_cmd_seq {
            let msg = format!(
                "stale or non-monotonic seq {} (last accepted {})",
                cmd.seq, self.last_cmd_seq
            );
            self.log_audit(tool, false, "E_STALE_SEQ", is_estop, &msg);
            return RwcBridgeAck::new(cmd.seq, false, "E_STALE_SEQ", msg, is_estop);
        }

        // 3. Validate finite numeric values before advancing sequence state.
        if let Err(why) = cmd.payload.validate_finite() {
            self.log_audit(tool, false, "E_INVALID", is_estop, &why);
            return RwcBridgeAck::new(cmd.seq, false, "E_INVALID", why, is_estop);
        }

        // 4. Advance monotonic watermark and handle non-mutating Ping.
        self.last_cmd_seq = cmd.seq;
        if matches!(cmd.payload, BridgeCommandPayload::Ping) {
            self.log_audit(tool, true, "OK", is_estop, "bridge_ping");
            return RwcBridgeAck::new(cmd.seq, true, "OK", "pong", is_estop);
        }

        // 5. Enforce PermissionMode on all mutating commands.
        if cmd.payload.is_mutating() {
            if let Err(denied_msg) = self.config.mode.check_mutation(tool, snap.simulation) {
                self.log_audit(tool, false, "E_PERMISSION", is_estop, &denied_msg);
                return RwcBridgeAck::new(cmd.seq, false, "E_PERMISSION", denied_msg, is_estop);
            }
        }

        // 6. Execute through safety-supervised controller / handle.
        let Some(ctrl_cmd) = cmd.payload.to_control_command() else {
            return RwcBridgeAck::new(cmd.seq, true, "OK", "no-op", is_estop);
        };

        let is_motion = matches!(
            cmd.payload,
            BridgeCommandPayload::DriveBase { .. }
                | BridgeCommandPayload::MoveArm { .. }
                | BridgeCommandPayload::NudgeTcp { .. }
                | BridgeCommandPayload::SetGripper { .. }
                | BridgeCommandPayload::GripUntilForce { .. }
                | BridgeCommandPayload::LookAt { .. }
        );

        let outcome = exec.execute(ctrl_cmd);
        let after = exec.snapshot();
        let after_estop = after.safety_state == SafetyStateName::EStopped;

        if outcome.ok && is_motion {
            self.last_motion_rx = Some(now);
            self.motion_active = true;
        } else if matches!(cmd.payload, BridgeCommandPayload::Disarm) && outcome.ok {
            self.motion_active = false;
            self.last_motion_rx = None;
        }

        self.log_audit(
            tool,
            outcome.ok,
            &outcome.code,
            after_estop,
            &outcome.message,
        );
        RwcBridgeAck::new(
            cmd.seq,
            outcome.ok,
            &outcome.code,
            outcome.message,
            after_estop,
        )
    }

    /// Enforce `bridge_timeout_ms` dead-man stop: if active bridge motion goes stale, zero base
    /// velocity safely and log a Vetbook + audit event.
    pub fn poll_deadman<E: BridgeExecutor>(&mut self, exec: &mut E, now: Instant) -> bool {
        if !self.motion_active {
            return false;
        }
        let Some(last) = self.last_motion_rx else {
            self.motion_active = false;
            return false;
        };
        let timeout = Duration::from_millis(self.config.bridge_timeout_ms);
        if now.saturating_duration_since(last) < timeout {
            return false;
        }

        self.motion_active = false;
        self.last_motion_rx = None;
        self.deadman_stops = self.deadman_stops.saturating_add(1);

        let snap = exec.snapshot();
        if snap.safety_state == SafetyStateName::Armed {
            let _ = exec.execute(ControlCommand::DriveBase {
                vx_mm_s: 0.0,
                vy_mm_s: 0.0,
                wz_deg_s: 0.0,
                ttl_ms: 100,
            });
        }
        let after = exec.snapshot();
        self.vetbook.record_incident(
            SubsystemId::HostLink,
            IncidentKind::BusTimeout,
            IncidentSeverity::Warn,
            self.config.bridge_timeout_ms as f32,
            after.t_us,
        );
        self.log_audit(
            "bridge_deadman",
            true,
            "W_DEADMAN_STOP",
            after.safety_state == SafetyStateName::EStopped,
            &format!(
                "bridge_timeout_ms={} exceeded; zeroed base velocity",
                self.config.bridge_timeout_ms
            ),
        );
        true
    }

    /// Build and transmit one MTU-safe [`RwcBridgeTelemetry`] datagram to the active peer (if any).
    pub fn send_telemetry<E: BridgeExecutor>(
        &mut self,
        exec: &E,
    ) -> Result<Option<(usize, RwcBridgeTelemetry)>, BridgeError> {
        let Some(peer) = self.active_peer else {
            return Ok(None);
        };
        let snap = exec.snapshot();
        self.telemetry_seq = self.telemetry_seq.saturating_add(1);
        let frame = RwcBridgeTelemetry::from_snapshot(
            self.telemetry_seq,
            &snap,
            self.config.mode,
            self.vetbook.total_events(),
        );
        let bytes = frame.encode_datagram()?;
        self.socket.send_to(&bytes, peer)?;
        Ok(Some((bytes.len(), frame)))
    }

    fn log_audit(&mut self, tool: &str, allowed: bool, code: &str, estop: bool, summary: &str) {
        if let Some(logger) = &mut self.audit {
            let _ = logger.record(
                self.config.mode,
                tool,
                allowed,
                code,
                None,
                None,
                estop,
                summary,
            );
        }
    }
}

/// Offline `127.0.0.1` loopback verification report (`rwc-pilot --sim-bridge-loopback [--json]`).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BridgeLoopbackReport {
    pub mode: String,
    pub success: bool,
    pub bind_addr: String,
    pub bridge_timeout_ms: u64,
    pub telemetry_packets_received: usize,
    pub max_telemetry_bytes: usize,
    pub urdf_joints_matched: bool,
    pub joint_names: Vec<String>,
    pub read_only_denied: bool,
    pub audit_entries_recorded: u64,
    pub stale_seq_rejected: bool,
    pub sim_only_cmd_ok: bool,
    pub right_arm_moved_deg: f64,
    pub deadman_stop_triggered: bool,
    pub base_vx_after_deadman_mm_s: f64,
    pub estop_immediate_ok: bool,
    pub vetbook_incident_count: u64,
    pub detail: String,
}

fn recv_json_with_timeout<T: for<'de> Deserialize<'de>>(
    sock: &UdpSocket,
    buf: &mut [u8],
) -> Result<(usize, T), BridgeError> {
    let (n, _) = sock.recv_from(buf)?;
    let val = serde_json::from_slice(&buf[..n]).map_err(|e| BridgeError::Codec(e.to_string()))?;
    Ok((n, val))
}

/// Run an offline `127.0.0.1:0` loopback end-to-end verification of [`UdpBridgeServer`]:
/// 1. Telemetry streaming (`>= 5` packets matching exact `rwc_h1a.urdf` joint names, `< 2 KiB` MTU).
/// 2. `read-only` motion denial (`E_PERMISSION`) + redacted [`AuditLogger`] capture.
/// 3. `sim-only` arm + base command execution & stale-sequence rejection (`E_STALE_SEQ`).
/// 4. Dead-man timeout (`bridge_timeout_ms`) zeroing base velocity safely + Vetbook incident.
/// 5. Unconditional `estop` bypass (even in `read-only` mode with `seq = 0`) + telemetry flag.
pub fn run_bridge_loopback_smoke(
    bridge_timeout_ms: u64,
) -> Result<BridgeLoopbackReport, BridgeError> {
    let timeout_ms = bridge_timeout_ms.clamp(40, 500);
    let mut ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        DEFAULT_HZ,
    );
    ctrl.connect()
        .map_err(|e| BridgeError::InvalidConfig(format!("sim connect: {e}")))?;

    let audit_sink: Vec<u8> = Vec::new();
    let audit_logger = AuditLogger::from_writer(Box::new(audit_sink));

    let cfg = UdpBridgeConfig {
        bind_addr: "127.0.0.1:0".to_owned(),
        telemetry_peer: None,
        mode: PermissionMode::ReadOnly,
        bridge_timeout_ms: timeout_ms,
        telemetry_hz: DEFAULT_BRIDGE_TELEMETRY_HZ,
        audit_log: None,
    };
    let mut server = UdpBridgeServer::bind_with_audit(cfg, Some(audit_logger))?;
    let server_addr = server.local_addr();

    let client = UdpSocket::bind("127.0.0.1:0")?;
    client.set_read_timeout(Some(Duration::from_millis(1000)))?;
    let mut rx_buf = [0u8; MAX_BRIDGE_DATAGRAM_BYTES + 256];

    let send_and_ack = |server: &mut UdpBridgeServer,
                        ctrl: &mut Controller,
                        cmd: &RwcBridgeCommand,
                        now: Instant,
                        buf: &mut [u8]|
     -> Result<RwcBridgeAck, BridgeError> {
        let bytes = serde_json::to_vec(cmd).map_err(|e| BridgeError::Codec(e.to_string()))?;
        client.send_to(&bytes, server_addr)?;
        // Brief yield loop until OS delivers the localhost UDP packet.
        let deadline = Instant::now() + Duration::from_millis(250);
        while Instant::now() < deadline {
            if server.poll_incoming(ctrl, now)? > 0 {
                break;
            }
            std::thread::sleep(Duration::from_millis(1));
        }
        let (_n, ack): (usize, RwcBridgeAck) = recv_json_with_timeout(&client, buf)?;
        Ok(ack)
    };

    let t0 = Instant::now();

    // 1. Ping in ReadOnly mode -> registers client as telemetry peer and replies OK.
    let ping_ack = send_and_ack(
        &mut server,
        &mut ctrl,
        &RwcBridgeCommand {
            seq: 1,
            payload: BridgeCommandPayload::Ping,
        },
        t0,
        &mut rx_buf,
    )?;

    // 2. Stream 6 telemetry packets and verify URDF joint names + < 2 KiB MTU size.
    let dt = 1.0 / f64::from(DEFAULT_HZ);
    let mut telemetry_packets_received = 0usize;
    let mut max_telemetry_bytes = 0usize;
    let mut urdf_joints_matched = true;
    let mut last_joint_names = Vec::new();
    let expected_joints: Vec<String> = URDF_REVOLUTE_JOINT_NAMES
        .iter()
        .map(|s| (*s).to_owned())
        .collect();

    for _ in 0..6 {
        let _ = ctrl.step_once(dt);
        let _ = server.send_telemetry(&ctrl)?;
        let (n, frame): (usize, RwcBridgeTelemetry) = recv_json_with_timeout(&client, &mut rx_buf)?;
        telemetry_packets_received += 1;
        max_telemetry_bytes = max_telemetry_bytes.max(n);
        if frame.joint_names != expected_joints
            || frame.joint_positions_deg.len() != expected_joints.len()
            || n > MAX_BRIDGE_DATAGRAM_BYTES
        {
            urdf_joints_matched = false;
        }
        last_joint_names = frame.joint_names;
    }

    // 3. ReadOnly mode MUST deny MoveArm with E_PERMISSION and write an audit record.
    let audit_before = server.audit_records_written();
    let ro_ack = send_and_ack(
        &mut server,
        &mut ctrl,
        &RwcBridgeCommand {
            seq: 2,
            payload: BridgeCommandPayload::MoveArm {
                side: Side::Right,
                q_deg: [15.0, -20.0, 35.0, 0.0, 0.0],
                speed_deg_s: 45.0,
            },
        },
        Instant::now(),
        &mut rx_buf,
    )?;
    let read_only_denied = !ro_ack.ok
        && ro_ack.code == "E_PERMISSION"
        && server.audit_records_written() > audit_before;

    // 4. Switch to SimOnly: Arm, verify stale seq rejection, execute MoveArm + DriveBase.
    server.set_mode(PermissionMode::SimOnly);
    let arm_ack = send_and_ack(
        &mut server,
        &mut ctrl,
        &RwcBridgeCommand {
            seq: 3,
            payload: BridgeCommandPayload::Arm,
        },
        Instant::now(),
        &mut rx_buf,
    )?;

    let stale_ack = send_and_ack(
        &mut server,
        &mut ctrl,
        &RwcBridgeCommand {
            seq: 3,
            payload: BridgeCommandPayload::MoveArm {
                side: Side::Right,
                q_deg: [10.0, -10.0, 20.0, 0.0, 0.0],
                speed_deg_s: 45.0,
            },
        },
        Instant::now(),
        &mut rx_buf,
    )?;
    let stale_seq_rejected = !stale_ack.ok && stale_ack.code == "E_STALE_SEQ";

    let q_before = ctrl.snapshot().right_arm.q_deg.unwrap_or([0.0; 5]);
    let move_ack = send_and_ack(
        &mut server,
        &mut ctrl,
        &RwcBridgeCommand {
            seq: 4,
            payload: BridgeCommandPayload::MoveArm {
                side: Side::Right,
                q_deg: [20.0, -25.0, 40.0, 0.0, 0.0],
                speed_deg_s: 50.0,
            },
        },
        Instant::now(),
        &mut rx_buf,
    )?;
    let t_drive = Instant::now();
    let drive_ack = send_and_ack(
        &mut server,
        &mut ctrl,
        &RwcBridgeCommand {
            seq: 5,
            payload: BridgeCommandPayload::DriveBase {
                vx_mm_s: 120.0,
                vy_mm_s: 0.0,
                wz_deg_s: 0.0,
                ttl_ms: 2000,
            },
        },
        t_drive,
        &mut rx_buf,
    )?;

    for _ in 0..80 {
        let _ = ctrl.step_once(dt);
    }
    let snap_moving = ctrl.snapshot();
    let q_after = snap_moving.right_arm.q_deg.unwrap_or([0.0; 5]);
    let mut right_arm_moved_deg = 0.0_f64;
    for i in 0..5 {
        right_arm_moved_deg = right_arm_moved_deg.max((q_after[i] - q_before[i]).abs());
    }
    let sim_only_cmd_ok = ping_ack.ok
        && arm_ack.ok
        && move_ack.ok
        && drive_ack.ok
        && right_arm_moved_deg > 1.0
        && snap_moving.base.vx_mm_s.abs() > 10.0;

    // 5. Advance past `bridge_timeout_ms` -> dead-man watchdog MUST zero base velocity.
    let t_stale = t_drive + Duration::from_millis(timeout_ms + 25);
    let deadman_fired = server.poll_deadman(&mut ctrl, t_stale);
    for _ in 0..100 {
        let _ = ctrl.step_once(dt);
    }
    let base_vx_after_deadman_mm_s = ctrl.snapshot().base.vx_mm_s;
    let deadman_stop_triggered =
        deadman_fired && server.deadman_stops() >= 1 && base_vx_after_deadman_mm_s.abs() < 1.0;

    // 6. Switch back to ReadOnly and send E-STOP with seq=0 -> MUST bypass BOTH gates immediately!
    server.set_mode(PermissionMode::ReadOnly);
    let estop_ack = send_and_ack(
        &mut server,
        &mut ctrl,
        &RwcBridgeCommand {
            seq: 0,
            payload: BridgeCommandPayload::Estop {
                reason: "bridge_loopback_estop".to_owned(),
            },
        },
        Instant::now(),
        &mut rx_buf,
    )?;
    let _ = server.send_telemetry(&ctrl)?;
    let (_n, estop_telem): (usize, RwcBridgeTelemetry) =
        recv_json_with_timeout(&client, &mut rx_buf)?;
    let estop_immediate_ok = estop_ack.ok
        && estop_ack.estop
        && ctrl.snapshot().safety_state == SafetyStateName::EStopped
        && estop_telem.estop;

    let audit_entries_recorded = server.audit_records_written();
    let vetbook_incident_count = server.vetbook_incident_count();

    let success = telemetry_packets_received >= 5
        && max_telemetry_bytes <= MAX_BRIDGE_DATAGRAM_BYTES
        && urdf_joints_matched
        && read_only_denied
        && audit_entries_recorded >= 6
        && stale_seq_rejected
        && sim_only_cmd_ok
        && deadman_stop_triggered
        && estop_immediate_ok
        && vetbook_incident_count >= 2;

    let detail = if success {
        format!(
            "UDP loopback PASS: {} telemetry pkts (max {} B <= {} B MTU), 12/12 URDF joints matched, read-only denied + audited, sim-only moved {:.1} deg, dead-man zeroed base, E-STOP bypassed read-only & seq=0",
            telemetry_packets_received,
            max_telemetry_bytes,
            MAX_BRIDGE_DATAGRAM_BYTES,
            right_arm_moved_deg
        )
    } else {
        "one or more UDP bridge loopback checks failed".to_owned()
    };

    Ok(BridgeLoopbackReport {
        mode: "host-simulation 127.0.0.1 UDP bridge loopback (zero physical hardware)".to_owned(),
        success,
        bind_addr: server_addr.to_string(),
        bridge_timeout_ms: timeout_ms,
        telemetry_packets_received,
        max_telemetry_bytes,
        urdf_joints_matched,
        joint_names: last_joint_names,
        read_only_denied,
        audit_entries_recorded,
        stale_seq_rejected,
        sim_only_cmd_ok,
        right_arm_moved_deg: round3(right_arm_moved_deg),
        deadman_stop_triggered,
        base_vx_after_deadman_mm_s: round3(base_vx_after_deadman_mm_s),
        estop_immediate_ok,
        vetbook_incident_count,
        detail,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::sync::{Arc, Mutex};

    struct SharedBuf(Arc<Mutex<Vec<u8>>>);
    impl Write for SharedBuf {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            self.0.lock().unwrap().extend_from_slice(buf);
            Ok(buf.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    struct StubHardwareExec {
        snap: RobotSnapshot,
        executed: usize,
        estopped: bool,
    }

    impl BridgeExecutor for StubHardwareExec {
        fn snapshot(&self) -> RobotSnapshot {
            self.snap.clone()
        }
        fn execute(&mut self, _cmd: ControlCommand) -> CommandOutcome {
            self.executed += 1;
            CommandOutcome::ok("executed", false)
        }
        fn estop_now(&mut self, _reason: &str) {
            self.estopped = true;
            self.snap.safety_state = SafetyStateName::EStopped;
        }
    }

    #[test]
    fn telemetry_matches_exact_urdf_joint_names_and_fits_mtu() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            DEFAULT_HZ,
        );
        ctrl.connect().unwrap();
        let snap = ctrl.snapshot();
        let frame = RwcBridgeTelemetry::from_snapshot(1, &snap, PermissionMode::SimOnly, 0);
        assert_eq!(frame.joint_names.len(), 12);
        assert_eq!(frame.joint_positions_deg.len(), 12);
        for (got, expected) in frame.joint_names.iter().zip(URDF_REVOLUTE_JOINT_NAMES) {
            assert_eq!(got, expected);
        }
        let encoded = frame.encode_datagram().unwrap();
        assert!(
            encoded.len() < 1400,
            "telemetry datagram {} B should fit inside Ethernet MTU",
            encoded.len()
        );
        let decoded: RwcBridgeTelemetry = serde_json::from_slice(&encoded).unwrap();
        assert_eq!(decoded, frame);

        // When running inside the repository, cross-check every revolute name against rwc_h1a.urdf.
        let urdf_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../../../hardware/humanoid-a/description/rwc_h1a.urdf");
        if let Ok(urdf_xml) = std::fs::read_to_string(&urdf_path) {
            for jname in URDF_REVOLUTE_JOINT_NAMES {
                let needle = format!("name=\"{jname}\" type=\"revolute\"");
                assert!(
                    urdf_xml.contains(&needle),
                    "URDF {} missing expected revolute joint {needle}",
                    urdf_path.display()
                );
            }
        }
    }

    #[test]
    fn udp_bridge_full_loopback_smoke_verifies_all_safety_gates() {
        let rep = run_bridge_loopback_smoke(80).unwrap();
        assert!(rep.success, "bridge loopback failed: {rep:?}");
        assert!(rep.telemetry_packets_received >= 6);
        assert!(rep.max_telemetry_bytes <= MAX_BRIDGE_DATAGRAM_BYTES);
        assert!(rep.urdf_joints_matched);
        assert!(rep.read_only_denied);
        assert!(rep.audit_entries_recorded >= 6);
        assert!(rep.stale_seq_rejected);
        assert!(rep.sim_only_cmd_ok);
        assert!(rep.right_arm_moved_deg > 1.0);
        assert!(rep.deadman_stop_triggered);
        assert!(rep.base_vx_after_deadman_mm_s.abs() < 1.0);
        assert!(rep.estop_immediate_ok);
        assert!(rep.vetbook_incident_count >= 2);
    }

    #[test]
    fn bridge_rejects_oversize_malformed_and_redacts_secrets_in_audit() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            DEFAULT_HZ,
        );
        ctrl.connect().unwrap();
        let buf = Arc::new(Mutex::new(Vec::new()));
        let logger = AuditLogger::from_writer(Box::new(SharedBuf(Arc::clone(&buf))));
        let mut server = UdpBridgeServer::bind_with_audit(
            UdpBridgeConfig {
                bind_addr: "127.0.0.1:0".to_owned(),
                mode: PermissionMode::SimOnly,
                ..UdpBridgeConfig::default()
            },
            Some(logger),
        )
        .unwrap();

        let huge = vec![b'x'; MAX_BRIDGE_DATAGRAM_BYTES + 10];
        let ack_big = server.handle_raw_datagram(&huge, &mut ctrl, Instant::now());
        assert!(!ack_big.ok && ack_big.code == "E_OVERSIZE");

        let ack_bad = server.handle_raw_datagram(b"{not-json", &mut ctrl, Instant::now());
        assert!(!ack_bad.ok && ack_bad.code == "E_INVALID");

        let fake_secret = ["sk-", "bridgeTestLeak0123456789abcdef"].concat();
        let ack_estop = server.handle_command(
            RwcBridgeCommand {
                seq: 0,
                payload: BridgeCommandPayload::Estop {
                    reason: format!("panic key={fake_secret}"),
                },
            },
            &mut ctrl,
            Instant::now(),
        );
        assert!(ack_estop.ok && ack_estop.estop);
        assert!(!ack_estop.message.contains(&fake_secret));

        let audit_text = String::from_utf8(buf.lock().unwrap().clone()).unwrap();
        assert!(
            !audit_text.contains(&fake_secret),
            "bridge audit log leaked secret: {audit_text}"
        );
    }

    #[test]
    fn bridge_sim_only_blocks_non_simulation_hardware_motion() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            DEFAULT_HZ,
        );
        ctrl.connect().unwrap();
        let mut hw_snap = ctrl.snapshot();
        hw_snap.simulation = false;
        let mut exec = StubHardwareExec {
            snap: hw_snap,
            executed: 0,
            estopped: false,
        };

        let mut server = UdpBridgeServer::bind(UdpBridgeConfig {
            bind_addr: "127.0.0.1:0".to_owned(),
            mode: PermissionMode::SimOnly,
            ..UdpBridgeConfig::default()
        })
        .unwrap();

        let denied = server.handle_command(
            RwcBridgeCommand {
                seq: 1,
                payload: BridgeCommandPayload::Arm,
            },
            &mut exec,
            Instant::now(),
        );
        assert!(!denied.ok && denied.code == "E_PERMISSION");
        assert_eq!(exec.executed, 0);

        server.set_mode(PermissionMode::HardwareArmed);
        let allowed = server.handle_command(
            RwcBridgeCommand {
                seq: 2,
                payload: BridgeCommandPayload::Arm,
            },
            &mut exec,
            Instant::now(),
        );
        assert!(allowed.ok && exec.executed == 1);

        server.set_mode(PermissionMode::ReadOnly);
        let estop = server.handle_command(
            RwcBridgeCommand {
                seq: 0,
                payload: BridgeCommandPayload::Estop {
                    reason: "hw_estop".to_owned(),
                },
            },
            &mut exec,
            Instant::now(),
        );
        assert!(estop.ok && estop.estop && exec.estopped);
    }
}
