//! Crash-safe JSONL episode recorder and framed binary `.rwcrec` deterministic flight recorder/replayer.
//!
//! Strictly `#![forbid(unsafe_code)]`.

use std::fmt;
use std::fs::{self, File, OpenOptions};
use std::io::{self, BufWriter, Write};
use std::path::{Path, PathBuf};

use rwc_proto::crc32;
use serde::{Deserialize, Serialize};

use crate::disarm::{run_smooth_disarm_on_controller, DisarmSmoothlyConfig, SmoothDisarmReport};
use crate::kin::Side;
use crate::loop_ctrl::{Controller, DEFAULT_HZ};
use crate::safety::SafetyLimits;
use crate::scene::DemoPhase;
use crate::sim::SimTransport;
use crate::state::{ArmState, ControlCommand, Feedback, RobotSnapshot, SafetyStateName};
use crate::vetbook::{IncidentKind, IncidentSeverity, SubsystemId, Vetbook, VetbookSnapshot};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ModuleManifestRef {
    pub port: u8,
    pub key: String,
    pub model: String,
    pub digest_hex: String,
}

/// LeRobot-friendly episode metadata header written as line 1 (`type = "meta"`) and optionally
/// exported to `<episode>.meta.json`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EpisodeMetadata {
    pub format: String,
    pub robot: String,
    pub simulation: bool,
    pub fps: u32,
    pub modules: Vec<ModuleManifestRef>,
    pub state_dim_names: Vec<String>,
    pub action_dim_names: Vec<String>,
}

impl EpisodeMetadata {
    pub fn from_snapshot(snap: &RobotSnapshot) -> Self {
        let modules = snap
            .ports
            .iter()
            .filter_map(|p| {
                Some(ModuleManifestRef {
                    port: p.port,
                    key: p.module_key.clone()?,
                    model: p.model.clone()?,
                    digest_hex: p.digest_hex.clone().unwrap_or_default(),
                })
            })
            .collect();
        Self {
            format: "rwc_h1a_lerobot_v1".to_owned(),
            robot: "RWC-H1A".to_owned(),
            simulation: snap.simulation,
            fps: snap.metrics.target_hz,
            modules,
            state_dim_names: vec![
                "left_s1_deg",
                "left_s2_deg",
                "left_s3_deg",
                "left_s4_deg",
                "left_s5_deg",
                "right_s1_deg",
                "right_s2_deg",
                "right_s3_deg",
                "right_s4_deg",
                "right_s5_deg",
                "neck_yaw_deg",
                "neck_pitch_deg",
                "left_grip_mm",
                "right_grip_mm",
                "left_force_n",
                "right_force_n",
                "base_vx_mm_s",
                "base_vy_mm_s",
                "base_wz_deg_s",
                "base_tilt_deg",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
            action_dim_names: vec![
                "left_target_s1_deg",
                "left_target_s2_deg",
                "left_target_s3_deg",
                "left_target_s4_deg",
                "left_target_s5_deg",
                "right_target_s1_deg",
                "right_target_s2_deg",
                "right_target_s3_deg",
                "right_target_s4_deg",
                "right_target_s5_deg",
                "neck_yaw_deg",
                "neck_pitch_deg",
                "base_vx_mm_s",
                "base_vy_mm_s",
                "base_wz_deg_s",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
        }
    }
}

#[derive(Debug, Serialize)]
#[serde(tag = "record_type", rename_all = "snake_case")]
enum RecordLine<'a> {
    Meta {
        meta: &'a EpisodeMetadata,
    },
    Step {
        frame_index: u64,
        t_us: u64,
        safety_state: SafetyStateName,
        safety_flags: &'a [String],
        /// Measured values, `null` where there was no fresh reading.
        observation_state: &'a [Option<f64>],
        action_vector: &'a [Option<f64>],
        command: Option<&'a ControlCommand>,
    },
}

fn columns<const N: usize>(v: Option<[f64; N]>) -> [Option<f64>; N] {
    v.map_or([None; N], |v| v.map(Some))
}

pub struct EpisodeRecorder {
    path: PathBuf,
    writer: BufWriter<File>,
    frames: u64,
    sync_every_n: u64,
}

impl EpisodeRecorder {
    pub fn create(path: impl AsRef<Path>, initial: &RobotSnapshot) -> io::Result<Self> {
        let path = path.as_ref().to_path_buf();
        if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
            fs::create_dir_all(parent)?;
        }
        let file = OpenOptions::new()
            .create(true)
            .write(true)
            .truncate(true)
            .open(&path)?;
        let mut writer = BufWriter::new(file);
        let meta = EpisodeMetadata::from_snapshot(initial);
        serde_json::to_writer(&mut writer, &RecordLine::Meta { meta: &meta })
            .map_err(io::Error::other)?;
        writer.write_all(b"\n")?;
        writer.flush()?;
        writer.get_ref().sync_data()?;
        Ok(Self {
            path,
            writer,
            frames: 0,
            sync_every_n: 50,
        })
    }

    pub fn write_step(
        &mut self,
        snap: &RobotSnapshot,
        command: Option<&ControlCommand>,
    ) -> io::Result<()> {
        let known = |f: Feedback, v: f64| f.is_fresh().then_some(v);
        let (lg, rg) = (&snap.left_gripper, &snap.right_gripper);
        let (head, base) = (&snap.head, &snap.base);
        let mut obs = Vec::with_capacity(20);
        obs.extend(columns(snap.left_arm.q_deg));
        obs.extend(columns(snap.right_arm.q_deg));
        obs.extend([
            head.yaw_deg,
            head.pitch_deg,
            known(lg.feedback, lg.width_mm),
            known(rg.feedback, rg.width_mm),
            known(lg.feedback, lg.force_n),
            known(rg.feedback, rg.force_n),
            known(base.feedback, base.vx_mm_s),
            known(base.feedback, base.vy_mm_s),
            known(base.feedback, base.wz_deg_s),
            known(base.feedback, base.tilt_deg),
        ]);
        // Without a target, the action is to hold the measured position.
        let hold = |arm: &ArmState| columns(arm.target_deg.or(arm.q_deg));
        let mut act = Vec::with_capacity(15);
        act.extend(hold(&snap.left_arm));
        act.extend(hold(&snap.right_arm));
        act.extend(columns(head.target_deg.or(head.measured_deg())));
        act.extend(base.cmd.map(Some));
        let line = RecordLine::Step {
            frame_index: self.frames,
            t_us: snap.t_us,
            safety_state: snap.safety_state,
            safety_flags: &snap.safety_flags,
            observation_state: &obs,
            action_vector: &act,
            command,
        };
        serde_json::to_writer(&mut self.writer, &line).map_err(io::Error::other)?;
        self.writer.write_all(b"\n")?;
        self.writer.flush()?;
        self.frames += 1;
        if self.frames % self.sync_every_n == 0 {
            let _ = self.writer.get_ref().sync_data();
        }
        Ok(())
    }

    pub const fn frames(&self) -> u64 {
        self.frames
    }

    pub fn path(&self) -> &Path {
        &self.path
    }
}

impl Drop for EpisodeRecorder {
    fn drop(&mut self) {
        let _ = self.writer.flush();
        let _ = self.writer.get_ref().sync_data();
    }
}

// ---------------------------------------------------------------------------
// Binary `.rwcrec` Deterministic Flight Recorder & Replayer (CRC-32 framed)
// ---------------------------------------------------------------------------

pub const RWCREC_MAGIC: [u8; 4] = *b"RWCR";
pub const RWCREC_FRAME_MAGIC: [u8; 2] = *b"RF";
pub const RWCREC_FOOTER_MAGIC: [u8; 4] = *b"REND";
pub const RWCREC_VERSION: u16 = 1;
pub const MAX_RWCREC_FRAME_BYTES: usize = 1_048_576;
pub const RWCREC_NDJSON_SCHEMA: &str = "rwc.rwcrec.ndjson.v1";

/// Exact URDF arm revolute joint names matching `hardware/humanoid-a/description/rwc_h1a.urdf`.
pub const RWCREC_ARM_JOINT_NAMES: [&str; 10] = [
    "j_r_s1", "j_r_s2", "j_r_s3", "j_r_s4", "j_r_s5", "j_l_s1", "j_l_s2", "j_l_s3", "j_l_s4",
    "j_l_s5",
];

/// Decode a `.rwcrec` `fault_bits` bitmask into stable human-readable labels.
pub fn decode_fault_bits(bits: u32) -> Vec<String> {
    let mut out = Vec::new();
    if bits & fault_bits::ESTOP != 0 {
        out.push("estop".to_owned());
    }
    if bits & fault_bits::FAULT_STATE != 0 {
        out.push("fault_state".to_owned());
    }
    if bits & fault_bits::LINK_ERROR != 0 {
        out.push("link_error".to_owned());
    }
    if bits & fault_bits::STALE_FEEDBACK != 0 {
        out.push("stale_feedback".to_owned());
    }
    if bits & fault_bits::SAFETY_FLAG_ACTIVE != 0 {
        out.push("safety_flag_active".to_owned());
    }
    out
}

/// Fault bitmask flags recorded in every binary `.rwcrec` tick frame.
pub mod fault_bits {
    pub const ESTOP: u32 = 1 << 0;
    pub const FAULT_STATE: u32 = 1 << 1;
    pub const LINK_ERROR: u32 = 1 << 2;
    pub const STALE_FEEDBACK: u32 = 1 << 3;
    pub const SAFETY_FLAG_ACTIVE: u32 = 1 << 4;
}

/// Guard bitmask flags recorded in every binary `.rwcrec` tick frame.
pub mod guard_bits {
    pub const ARMED: u32 = 1 << 0;
    pub const TILT_GUARD: u32 = 1 << 1;
    pub const FORCE_CAP_NEAR: u32 = 1 << 2;
    pub const DEMO_ACTIVE: u32 = 1 << 3;
}

#[derive(Debug)]
pub enum RwcRecError {
    Io(io::Error),
    Codec(String),
    BadMagic([u8; 4]),
    UnsupportedVersion(u16),
    Truncated,
    OversizedFrame(usize),
    CorruptHeader {
        expected_crc: u32,
        got_crc: u32,
    },
    CorruptFrame {
        index: u64,
        expected_crc: u32,
        got_crc: u32,
    },
    CorruptFooter {
        expected_crc: u32,
        got_crc: u32,
    },
    RecordCountMismatch {
        expected: u64,
        got: u64,
    },
    ReplayDivergence(String),
}

impl fmt::Display for RwcRecError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(e) => write!(f, "rwcrec I/O error: {e}"),
            Self::Codec(s) => write!(f, "rwcrec codec error: {s}"),
            Self::BadMagic(m) => write!(f, "invalid rwcrec magic bytes: {m:?}"),
            Self::UnsupportedVersion(v) => write!(f, "unsupported rwcrec format version {v}"),
            Self::Truncated => write!(f, "truncated rwcrec stream"),
            Self::OversizedFrame(n) => {
                write!(f, "rwcrec frame exceeds limit ({n} > {MAX_RWCREC_FRAME_BYTES})")
            }
            Self::CorruptHeader {
                expected_crc,
                got_crc,
            } => write!(
                f,
                "corrupt rwcrec header CRC-32: expected 0x{expected_crc:08X}, got 0x{got_crc:08X}"
            ),
            Self::CorruptFrame {
                index,
                expected_crc,
                got_crc,
            } => write!(
                f,
                "corrupt rwcrec frame #{index} CRC-32: expected 0x{expected_crc:08X}, got 0x{got_crc:08X}"
            ),
            Self::CorruptFooter {
                expected_crc,
                got_crc,
            } => write!(
                f,
                "corrupt rwcrec footer CRC-32: expected 0x{expected_crc:08X}, got 0x{got_crc:08X}"
            ),
            Self::RecordCountMismatch { expected, got } => {
                write!(f, "rwcrec footer count {expected} != decoded {got}")
            }
            Self::ReplayDivergence(msg) => write!(f, "rwcrec replay divergence: {msg}"),
        }
    }
}

impl std::error::Error for RwcRecError {}

impl From<io::Error> for RwcRecError {
    fn from(value: io::Error) -> Self {
        Self::Io(value)
    }
}

/// Header metadata written at the start of every `.rwcrec` binary stream.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RwcRecHeader {
    pub robot: String,
    pub simulation: bool,
    pub target_hz: u32,
    pub modules: Vec<ModuleManifestRef>,
    pub notes: String,
}

impl RwcRecHeader {
    pub fn from_snapshot(snap: &RobotSnapshot, notes: impl Into<String>) -> Self {
        let meta = EpisodeMetadata::from_snapshot(snap);
        Self {
            robot: meta.robot,
            simulation: snap.simulation,
            target_hz: snap.metrics.target_hz,
            modules: meta.modules,
            notes: notes.into(),
        }
    }
}

/// One deterministic control-tick record stored inside a CRC-32 framed `.rwcrec` entry.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RwcRecRecord {
    pub tick: u64,
    pub t_us: u64,
    pub safety_state: SafetyStateName,
    pub fault_bits: u32,
    pub guard_bits: u32,
    pub left_q_deg: Option<[f64; 5]>,
    pub right_q_deg: Option<[f64; 5]>,
    pub right_tcp_mm: Option<[f64; 3]>,
    pub right_grip_width_mm: f64,
    pub right_grip_force_n: f64,
    pub base_vel: [f64; 3],
    #[serde(skip_serializing_if = "Option::is_none")]
    pub command: Option<ControlCommand>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub event_marker: Option<String>,
}

impl RwcRecRecord {
    pub fn from_snapshot(
        tick: u64,
        snap: &RobotSnapshot,
        command: Option<ControlCommand>,
        event_marker: Option<String>,
    ) -> Self {
        let mut fb = 0u32;
        if snap.safety_state == SafetyStateName::EStopped {
            fb |= fault_bits::ESTOP;
        }
        if snap.safety_state == SafetyStateName::Fault {
            fb |= fault_bits::FAULT_STATE;
        }
        if snap.link_error.is_some() {
            fb |= fault_bits::LINK_ERROR;
        }
        if !snap.right_arm.feedback.is_fresh() || !snap.left_arm.feedback.is_fresh() {
            fb |= fault_bits::STALE_FEEDBACK;
        }
        if !snap.safety_flags.is_empty() {
            fb |= fault_bits::SAFETY_FLAG_ACTIVE;
        }

        let mut gb = 0u32;
        if snap.safety_state == SafetyStateName::Armed {
            gb |= guard_bits::ARMED;
        }
        if snap.base.tilt_deg.abs() >= 6.0 {
            gb |= guard_bits::TILT_GUARD;
        }
        if snap.right_gripper.force_n >= 7.5 {
            gb |= guard_bits::FORCE_CAP_NEAR;
        }
        if !matches!(
            snap.scene.demo_phase,
            DemoPhase::Idle | DemoPhase::Complete | DemoPhase::Aborted
        ) {
            gb |= guard_bits::DEMO_ACTIVE;
        }

        Self {
            tick,
            t_us: snap.t_us,
            safety_state: snap.safety_state,
            fault_bits: fb,
            guard_bits: gb,
            left_q_deg: snap.left_arm.q_deg,
            right_q_deg: snap.right_arm.q_deg,
            right_tcp_mm: snap.right_arm.tcp_mm,
            right_grip_width_mm: snap.right_gripper.width_mm,
            right_grip_force_n: snap.right_gripper.force_n,
            base_vel: [snap.base.vx_mm_s, snap.base.vy_mm_s, snap.base.wz_deg_s],
            command,
            event_marker,
        }
    }
}

/// Framed binary `.rwcrec` writer supporting files or in-memory `Vec<u8>`.
pub struct BinaryRecorder<W: Write> {
    writer: W,
    records: u64,
    finished: bool,
}

impl BinaryRecorder<BufWriter<File>> {
    pub fn create(path: impl AsRef<Path>, header: &RwcRecHeader) -> Result<Self, RwcRecError> {
        let p = path.as_ref();
        if let Some(parent) = p.parent().filter(|d| !d.as_os_str().is_empty()) {
            fs::create_dir_all(parent)?;
        }
        let file = OpenOptions::new()
            .create(true)
            .write(true)
            .truncate(true)
            .open(p)?;
        Self::new(BufWriter::new(file), header)
    }
}

impl<W: Write> BinaryRecorder<W> {
    pub fn new(mut writer: W, header: &RwcRecHeader) -> Result<Self, RwcRecError> {
        let payload = serde_json::to_vec(header).map_err(|e| RwcRecError::Codec(e.to_string()))?;
        if payload.len() > MAX_RWCREC_FRAME_BYTES {
            return Err(RwcRecError::OversizedFrame(payload.len()));
        }
        let mut frame = Vec::with_capacity(4 + 2 + 4 + payload.len() + 4);
        frame.extend_from_slice(&RWCREC_MAGIC);
        frame.extend_from_slice(&RWCREC_VERSION.to_le_bytes());
        frame.extend_from_slice(&(payload.len() as u32).to_le_bytes());
        frame.extend_from_slice(&payload);
        let crc = crc32(&frame);
        frame.extend_from_slice(&crc.to_le_bytes());
        writer.write_all(&frame)?;
        Ok(Self {
            writer,
            records: 0,
            finished: false,
        })
    }

    /// Encode one [`RwcRecRecord`] with length prefix and IEEE CRC-32 checksum.
    pub fn write_record(&mut self, rec: &RwcRecRecord) -> Result<(), RwcRecError> {
        let payload = serde_json::to_vec(rec).map_err(|e| RwcRecError::Codec(e.to_string()))?;
        if payload.len() > MAX_RWCREC_FRAME_BYTES {
            return Err(RwcRecError::OversizedFrame(payload.len()));
        }
        let mut frame = Vec::with_capacity(2 + 4 + payload.len() + 4);
        frame.extend_from_slice(&RWCREC_FRAME_MAGIC);
        frame.extend_from_slice(&(payload.len() as u32).to_le_bytes());
        frame.extend_from_slice(&payload);
        let crc = crc32(&frame);
        frame.extend_from_slice(&crc.to_le_bytes());
        self.writer.write_all(&frame)?;
        self.records = self.records.saturating_add(1);
        Ok(())
    }

    pub fn write_snapshot(
        &mut self,
        tick: u64,
        snap: &RobotSnapshot,
        command: Option<ControlCommand>,
        event_marker: Option<String>,
    ) -> Result<(), RwcRecError> {
        let rec = RwcRecRecord::from_snapshot(tick, snap, command, event_marker);
        self.write_record(&rec)
    }

    pub const fn records(&self) -> u64 {
        self.records
    }

    /// Write the CRC-protected `REND` footer and return `(writer, total_records)`.
    pub fn finish(mut self) -> Result<(W, u64), RwcRecError> {
        let mut foot = [0u8; 16];
        foot[0..4].copy_from_slice(&RWCREC_FOOTER_MAGIC);
        foot[4..12].copy_from_slice(&self.records.to_le_bytes());
        let crc = crc32(&foot[0..12]);
        foot[12..16].copy_from_slice(&crc.to_le_bytes());
        self.writer.write_all(&foot)?;
        self.writer.flush()?;
        self.finished = true;
        Ok((self.writer, self.records))
    }
}

/// Verification metrics returned by [`BinaryReplayer::replay_verify`].
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ReplayVerifySummary {
    pub records_verified: usize,
    pub max_joint_diff_deg: f64,
    pub max_force_diff_n: f64,
    pub final_safety_state: SafetyStateName,
    pub bit_identical_trajectory: bool,
    pub estop_verified: bool,
}

/// Summary statistics produced by [`BinaryReplayer::inspect`] (`rwc-pilot --inspect-rwcrec`).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RwcRecInspectSummary {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub path: Option<String>,
    pub format_version: u16,
    pub robot: String,
    pub simulation: bool,
    pub target_hz: u32,
    pub notes: String,
    pub modules: Vec<ModuleManifestRef>,
    pub total_records: usize,
    pub duration_s: f64,
    pub first_t_us: u64,
    pub last_t_us: u64,
    pub peak_right_force_n: f64,
    pub min_right_grip_mm: f64,
    pub max_right_grip_mm: f64,
    pub estop_ticks: usize,
    pub fault_ticks: usize,
    pub armed_ticks: usize,
    pub tilt_guard_ticks: usize,
    pub force_cap_near_ticks: usize,
    pub command_count: usize,
    pub event_markers: Vec<String>,
    pub fault_summary: Vec<String>,
    pub final_safety_state: SafetyStateName,
    pub crc32_verified: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub exported_jsonl_path: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub exported_jsonl_lines: Option<u64>,
}

#[derive(Debug, Serialize)]
struct RwcRecNdjsonHeader<'a> {
    schema: &'static str,
    record_type: &'static str,
    format_version: u16,
    header: &'a RwcRecHeader,
    joint_names: &'static [&'static str; 10],
}

#[derive(Debug, Serialize)]
struct RwcRecNdjsonTick<'a> {
    schema: &'static str,
    record_type: &'static str,
    tick: u64,
    t_us: u64,
    t_sec: f64,
    safety_state: SafetyStateName,
    estop: bool,
    fault_bits: u32,
    guard_bits: u32,
    faults: Vec<String>,
    joint_names: &'static [&'static str; 10],
    joint_positions_deg: &'a [Option<f64>; 10],
    right_tcp_mm: Option<[f64; 3]>,
    right_grip_width_mm: f64,
    right_grip_force_n: f64,
    base_vel: [f64; 3],
    #[serde(skip_serializing_if = "Option::is_none")]
    command: Option<&'a ControlCommand>,
    #[serde(skip_serializing_if = "Option::is_none")]
    event_marker: Option<&'a str>,
}

/// Validated in-memory reader and deterministic replayer for `.rwcrec` v1 binary streams.
#[derive(Debug, Clone)]
pub struct BinaryReplayer {
    header: RwcRecHeader,
    records: Vec<RwcRecRecord>,
}

impl BinaryReplayer {
    pub fn open(path: impl AsRef<Path>) -> Result<Self, RwcRecError> {
        let raw = fs::read(path)?;
        Self::from_bytes(&raw)
    }

    /// Decode and CRC-verify an entire `.rwcrec` byte stream.
    pub fn from_bytes(raw: &[u8]) -> Result<Self, RwcRecError> {
        if raw.len() < 14 {
            return Err(RwcRecError::Truncated);
        }
        let magic = [raw[0], raw[1], raw[2], raw[3]];
        if magic != RWCREC_MAGIC {
            return Err(RwcRecError::BadMagic(magic));
        }
        let ver = u16::from_le_bytes([raw[4], raw[5]]);
        if ver != RWCREC_VERSION {
            return Err(RwcRecError::UnsupportedVersion(ver));
        }
        let hlen = u32::from_le_bytes([raw[6], raw[7], raw[8], raw[9]]) as usize;
        if hlen > MAX_RWCREC_FRAME_BYTES {
            return Err(RwcRecError::OversizedFrame(hlen));
        }
        let hend = 10usize
            .checked_add(hlen)
            .and_then(|v| v.checked_add(4))
            .ok_or(RwcRecError::Truncated)?;
        if raw.len() < hend {
            return Err(RwcRecError::Truncated);
        }
        let expected_hcrc = crc32(&raw[0..10 + hlen]);
        let got_hcrc = u32::from_le_bytes([
            raw[10 + hlen],
            raw[11 + hlen],
            raw[12 + hlen],
            raw[13 + hlen],
        ]);
        if expected_hcrc != got_hcrc {
            return Err(RwcRecError::CorruptHeader {
                expected_crc: expected_hcrc,
                got_crc: got_hcrc,
            });
        }
        let header: RwcRecHeader = serde_json::from_slice(&raw[10..10 + hlen])
            .map_err(|e| RwcRecError::Codec(e.to_string()))?;

        let mut pos = hend;
        let mut records = Vec::new();
        while pos < raw.len() {
            if pos + 4 <= raw.len() && raw[pos..pos + 4] == RWCREC_FOOTER_MAGIC {
                if pos + 16 > raw.len() {
                    return Err(RwcRecError::Truncated);
                }
                let count = u64::from_le_bytes([
                    raw[pos + 4],
                    raw[pos + 5],
                    raw[pos + 6],
                    raw[pos + 7],
                    raw[pos + 8],
                    raw[pos + 9],
                    raw[pos + 10],
                    raw[pos + 11],
                ]);
                let expected_fcrc = crc32(&raw[pos..pos + 12]);
                let got_fcrc = u32::from_le_bytes([
                    raw[pos + 12],
                    raw[pos + 13],
                    raw[pos + 14],
                    raw[pos + 15],
                ]);
                if expected_fcrc != got_fcrc {
                    return Err(RwcRecError::CorruptFooter {
                        expected_crc: expected_fcrc,
                        got_crc: got_fcrc,
                    });
                }
                if count != records.len() as u64 {
                    return Err(RwcRecError::RecordCountMismatch {
                        expected: count,
                        got: records.len() as u64,
                    });
                }
                return Ok(Self { header, records });
            }

            if pos + 10 > raw.len() {
                return Err(RwcRecError::Truncated);
            }
            if raw[pos..pos + 2] != RWCREC_FRAME_MAGIC {
                return Err(RwcRecError::BadMagic([
                    raw[pos],
                    raw[pos + 1],
                    raw[pos + 2],
                    raw[pos + 3],
                ]));
            }
            let plen = u32::from_le_bytes([raw[pos + 2], raw[pos + 3], raw[pos + 4], raw[pos + 5]])
                as usize;
            if plen > MAX_RWCREC_FRAME_BYTES {
                return Err(RwcRecError::OversizedFrame(plen));
            }
            let fend = pos
                .checked_add(6)
                .and_then(|v| v.checked_add(plen))
                .and_then(|v| v.checked_add(4))
                .ok_or(RwcRecError::Truncated)?;
            if raw.len() < fend {
                return Err(RwcRecError::Truncated);
            }
            let idx = records.len() as u64;
            let expected_crc = crc32(&raw[pos..pos + 6 + plen]);
            let got_crc = u32::from_le_bytes([
                raw[pos + 6 + plen],
                raw[pos + 7 + plen],
                raw[pos + 8 + plen],
                raw[pos + 9 + plen],
            ]);
            if expected_crc != got_crc {
                return Err(RwcRecError::CorruptFrame {
                    index: idx,
                    expected_crc,
                    got_crc,
                });
            }
            let rec: RwcRecRecord = serde_json::from_slice(&raw[pos + 6..pos + 6 + plen])
                .map_err(|e| RwcRecError::Codec(e.to_string()))?;
            records.push(rec);
            pos = fend;
        }
        Err(RwcRecError::Truncated)
    }

    pub fn header(&self) -> &RwcRecHeader {
        &self.header
    }

    pub fn records(&self) -> &[RwcRecRecord] {
        &self.records
    }

    /// Compute inspection statistics over this CRC-32 verified `.rwcrec` stream.
    pub fn inspect(&self, path: Option<&Path>) -> RwcRecInspectSummary {
        let first_t_us = self.records.first().map_or(0, |r| r.t_us);
        let last_t_us = self.records.last().map_or(first_t_us, |r| r.t_us);
        let duration_s = last_t_us.saturating_sub(first_t_us) as f64 / 1_000_000.0;

        let mut peak_right_force_n = 0.0_f64;
        let mut min_right_grip_mm = f64::INFINITY;
        let mut max_right_grip_mm = 0.0_f64;
        let mut estop_ticks = 0usize;
        let mut fault_ticks = 0usize;
        let mut armed_ticks = 0usize;
        let mut tilt_guard_ticks = 0usize;
        let mut force_cap_near_ticks = 0usize;
        let mut command_count = 0usize;
        let mut union_fault_bits = 0u32;
        let mut event_markers = Vec::new();

        for r in &self.records {
            if r.right_grip_force_n.is_finite() {
                peak_right_force_n = peak_right_force_n.max(r.right_grip_force_n);
            }
            if r.right_grip_width_mm.is_finite() {
                min_right_grip_mm = min_right_grip_mm.min(r.right_grip_width_mm);
                max_right_grip_mm = max_right_grip_mm.max(r.right_grip_width_mm);
            }
            if r.safety_state == SafetyStateName::EStopped
                || (r.fault_bits & fault_bits::ESTOP) != 0
            {
                estop_ticks += 1;
            }
            if r.fault_bits != 0 {
                fault_ticks += 1;
                union_fault_bits |= r.fault_bits;
            }
            if (r.guard_bits & guard_bits::ARMED) != 0 {
                armed_ticks += 1;
            }
            if (r.guard_bits & guard_bits::TILT_GUARD) != 0 {
                tilt_guard_ticks += 1;
            }
            if (r.guard_bits & guard_bits::FORCE_CAP_NEAR) != 0 {
                force_cap_near_ticks += 1;
            }
            if r.command.is_some() {
                command_count += 1;
            }
            if let Some(m) = &r.event_marker {
                if !m.is_empty() {
                    event_markers.push(format!("tick {}: {}", r.tick, m));
                }
            }
        }
        if !min_right_grip_mm.is_finite() {
            min_right_grip_mm = 0.0;
        }
        let final_safety_state = self
            .records
            .last()
            .map_or(SafetyStateName::Disarmed, |r| r.safety_state);

        RwcRecInspectSummary {
            path: path.map(|p| p.display().to_string()),
            format_version: RWCREC_VERSION,
            robot: self.header.robot.clone(),
            simulation: self.header.simulation,
            target_hz: self.header.target_hz,
            notes: self.header.notes.clone(),
            modules: self.header.modules.clone(),
            total_records: self.records.len(),
            duration_s,
            first_t_us,
            last_t_us,
            peak_right_force_n,
            min_right_grip_mm,
            max_right_grip_mm,
            estop_ticks,
            fault_ticks,
            armed_ticks,
            tilt_guard_ticks,
            force_cap_near_ticks,
            command_count,
            event_markers,
            fault_summary: decode_fault_bits(union_fault_bits),
            final_safety_state,
            crc32_verified: true,
            exported_jsonl_path: None,
            exported_jsonl_lines: None,
        }
    }

    /// Export this verified `.rwcrec` stream as Foxglove / ROS 2 / Python-consumable NDJSON.
    ///
    /// Returns the exact number of JSON lines written (`1` header line + `records.len()` tick lines).
    pub fn export_ndjson_writer<W: Write>(&self, mut writer: W) -> Result<u64, RwcRecError> {
        let mut lines = 0u64;
        let hdr_line = RwcRecNdjsonHeader {
            schema: RWCREC_NDJSON_SCHEMA,
            record_type: "header",
            format_version: RWCREC_VERSION,
            header: &self.header,
            joint_names: &RWCREC_ARM_JOINT_NAMES,
        };
        serde_json::to_writer(&mut writer, &hdr_line)
            .map_err(|e| RwcRecError::Codec(e.to_string()))?;
        writer.write_all(b"\n")?;
        lines += 1;

        for r in &self.records {
            let mut joints = [None; 10];
            if let Some(rq) = r.right_q_deg {
                for (i, v) in rq.iter().enumerate() {
                    joints[i] = Some(*v);
                }
            }
            if let Some(lq) = r.left_q_deg {
                for (i, v) in lq.iter().enumerate() {
                    joints[5 + i] = Some(*v);
                }
            }
            let tick_line = RwcRecNdjsonTick {
                schema: RWCREC_NDJSON_SCHEMA,
                record_type: "tick",
                tick: r.tick,
                t_us: r.t_us,
                t_sec: r.t_us as f64 / 1_000_000.0,
                safety_state: r.safety_state,
                estop: r.safety_state == SafetyStateName::EStopped
                    || (r.fault_bits & fault_bits::ESTOP) != 0,
                fault_bits: r.fault_bits,
                guard_bits: r.guard_bits,
                faults: decode_fault_bits(r.fault_bits),
                joint_names: &RWCREC_ARM_JOINT_NAMES,
                joint_positions_deg: &joints,
                right_tcp_mm: r.right_tcp_mm,
                right_grip_width_mm: r.right_grip_width_mm,
                right_grip_force_n: r.right_grip_force_n,
                base_vel: r.base_vel,
                command: r.command.as_ref(),
                event_marker: r.event_marker.as_deref(),
            };
            serde_json::to_writer(&mut writer, &tick_line)
                .map_err(|e| RwcRecError::Codec(e.to_string()))?;
            writer.write_all(b"\n")?;
            lines += 1;
        }
        writer.flush()?;
        Ok(lines)
    }

    /// Export this verified `.rwcrec` stream to a `.jsonl` file on disk.
    pub fn export_ndjson(&self, path: impl AsRef<Path>) -> Result<u64, RwcRecError> {
        let p = path.as_ref();
        if let Some(parent) = p.parent().filter(|d| !d.as_os_str().is_empty()) {
            fs::create_dir_all(parent)?;
        }
        let file = OpenOptions::new()
            .create(true)
            .write(true)
            .truncate(true)
            .open(p)?;
        let mut writer = BufWriter::new(file);
        let lines = self.export_ndjson_writer(&mut writer)?;
        let _ = writer.get_ref().sync_data();
        Ok(lines)
    }

    /// Deterministically re-execute all recorded commands on a fresh `SimTransport` `Controller`
    /// and verify exact tick-by-tick trajectory, force, and safety-state parity.
    pub fn replay_verify(&self) -> Result<ReplayVerifySummary, RwcRecError> {
        let hz = self.header.target_hz.clamp(50, 1000);
        let dt = 1.0 / f64::from(hz);
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            hz,
        );
        ctrl.connect()
            .map_err(|e| RwcRecError::ReplayDivergence(format!("sim connect: {e}")))?;

        let mut max_joint_diff = 0.0_f64;
        let mut max_force_diff = 0.0_f64;
        let mut saw_estop = false;

        for (i, expected) in self.records.iter().enumerate() {
            if i > 0 {
                ctrl.step_once(dt).map_err(|e| {
                    RwcRecError::ReplayDivergence(format!("step failed at tick {i}: {e}"))
                })?;
            }
            if let Some(cmd) = &expected.command {
                let _ = ctrl.handle_command(cmd.clone());
            }
            let actual = RwcRecRecord::from_snapshot(
                expected.tick,
                &ctrl.snapshot(),
                expected.command.clone(),
                expected.event_marker.clone(),
            );
            if actual.safety_state != expected.safety_state {
                return Err(RwcRecError::ReplayDivergence(format!(
                    "tick {}: safety_state {:?} != {:?}",
                    expected.tick, actual.safety_state, expected.safety_state
                )));
            }
            if actual.safety_state == SafetyStateName::EStopped {
                saw_estop = true;
            }
            if actual.fault_bits != expected.fault_bits || actual.guard_bits != expected.guard_bits
            {
                return Err(RwcRecError::ReplayDivergence(format!(
                    "tick {}: bits ({:#x},{:#x}) != ({:#x},{:#x})",
                    expected.tick,
                    actual.fault_bits,
                    actual.guard_bits,
                    expected.fault_bits,
                    expected.guard_bits
                )));
            }
            match (actual.right_q_deg, expected.right_q_deg) {
                (Some(a), Some(e)) => {
                    for d in 0..5 {
                        max_joint_diff = max_joint_diff.max((a[d] - e[d]).abs());
                    }
                }
                (None, None) => {}
                _ => {
                    return Err(RwcRecError::ReplayDivergence(format!(
                        "tick {}: right_q_deg presence mismatch",
                        expected.tick
                    )));
                }
            }
            max_force_diff =
                max_force_diff.max((actual.right_grip_force_n - expected.right_grip_force_n).abs());
        }

        let bit_identical = max_joint_diff <= 1e-9 && max_force_diff <= 1e-9;
        let final_state = self
            .records
            .last()
            .map_or(SafetyStateName::Disarmed, |r| r.safety_state);

        Ok(ReplayVerifySummary {
            records_verified: self.records.len(),
            max_joint_diff_deg: max_joint_diff,
            max_force_diff_n: max_force_diff,
            final_safety_state: final_state,
            bit_identical_trajectory: bit_identical,
            estop_verified: saw_estop,
        })
    }
}

/// Combined offline resilience verification report (`rwc-pilot --sim-replay-check [--json]`).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SimReplayCheckReport {
    pub mode: String,
    pub success: bool,
    pub recorded_bytes: usize,
    pub replay: ReplayVerifySummary,
    pub corruption_rejected: bool,
    pub disarm_smoothly: SmoothDisarmReport,
    pub vetbook: VetbookSnapshot,
}

/// Record a full deterministic host-simulated pick + E-STOP episode into an in-memory `.rwcrec`
/// stream, replay-verify exact state parity, verify single-bit CRC-32 corruption rejection,
/// run a `DisarmSmoothly` controlled shutdown check, and emit a populated `Vetbook` snapshot.
pub fn run_sim_replay_check(hz: u32) -> Result<SimReplayCheckReport, RwcRecError> {
    run_sim_replay_check_with_output(hz, None)
}

/// Same as [`run_sim_replay_check`], optionally persisting the verified `.rwcrec` binary stream to
/// `write_path` (e.g. for inspection via `rwc-pilot --inspect-rwcrec`).
pub fn run_sim_replay_check_with_output(
    hz: u32,
    write_path: Option<&Path>,
) -> Result<SimReplayCheckReport, RwcRecError> {
    let hz = hz.clamp(50, 1000);
    let dt = 1.0 / f64::from(hz);
    let mut ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        hz,
    );
    ctrl.connect()
        .map_err(|e| RwcRecError::ReplayDivergence(format!("sim connect: {e}")))?;

    let mut vetbook = Vetbook::new();
    vetbook.mark_healthy(SubsystemId::HostLink, 0);
    vetbook.mark_healthy(SubsystemId::RightArm, 0);

    let header = RwcRecHeader::from_snapshot(
        &ctrl.snapshot(),
        "host-simulation deterministic pick + E-STOP replay check",
    );
    let mut rec = BinaryRecorder::new(Vec::<u8>::new(), &header)?;

    // Tick 0: arm
    let cmd_arm = ControlCommand::Arm;
    let _ = ctrl.handle_command(cmd_arm.clone());
    rec.write_snapshot(0, &ctrl.snapshot(), Some(cmd_arm), Some("arm".to_owned()))?;

    // Tick 1: start FinRay tabletop pick
    ctrl.step_once(dt)
        .map_err(|e| RwcRecError::ReplayDivergence(e.to_string()))?;
    let cmd_pick = ControlCommand::StartDemoPick {
        block_id: Some("red_cube".to_owned()),
        finray_soft_tip: true,
    };
    let _ = ctrl.handle_command(cmd_pick.clone());
    rec.write_snapshot(
        1,
        &ctrl.snapshot(),
        Some(cmd_pick),
        Some("demo_pick_start".to_owned()),
    )?;

    // Step 2..120 ticks of active motion, logging realistic synthetic health incidents into Vetbook.
    for tick in 2..=120u64 {
        ctrl.step_once(dt)
            .map_err(|e| RwcRecError::ReplayDivergence(e.to_string()))?;
        let snap = ctrl.snapshot();
        if tick == 40 {
            vetbook.record_incident(
                SubsystemId::RightArm,
                IncidentKind::ThermalWarning,
                IncidentSeverity::Warn,
                58.5,
                snap.t_us,
            );
        } else if tick == 80 {
            vetbook.record_incident(
                SubsystemId::PowerRail,
                IncidentKind::VoltageSag,
                IncidentSeverity::Warn,
                10.6,
                snap.t_us,
            );
        }
        rec.write_snapshot(tick, &snap, None, None)?;
    }

    // Tick 121: inject mid-motion E-STOP and verify immediate transition.
    ctrl.step_once(dt)
        .map_err(|e| RwcRecError::ReplayDivergence(e.to_string()))?;
    let cmd_estop = ControlCommand::StopAll {
        reason: "sim_replay_check_estop".to_owned(),
    };
    let _ = ctrl.handle_command(cmd_estop.clone());
    let snap_estop = ctrl.snapshot();
    vetbook.record_incident(
        SubsystemId::SafetyGuard,
        IncidentKind::Estop,
        IncidentSeverity::Critical,
        0.0,
        snap_estop.t_us,
    );
    rec.write_snapshot(121, &snap_estop, Some(cmd_estop), Some("estop".to_owned()))?;

    // Tick 122..125: settle after E-STOP.
    for tick in 122..=125u64 {
        ctrl.step_once(dt)
            .map_err(|e| RwcRecError::ReplayDivergence(e.to_string()))?;
        rec.write_snapshot(tick, &ctrl.snapshot(), None, None)?;
    }

    let (bytes, _count) = rec.finish()?;
    let recorded_bytes = bytes.len();
    if let Some(out_path) = write_path {
        if let Some(parent) = out_path.parent().filter(|d| !d.as_os_str().is_empty()) {
            fs::create_dir_all(parent)?;
        }
        fs::write(out_path, &bytes)?;
    }

    // 1. Decode & deterministic replay verification.
    let replayer = BinaryReplayer::from_bytes(&bytes)?;
    let replay = replayer.replay_verify()?;

    // 2. Flip 1 byte in the middle of the stream -> must fail with CorruptFrame (or CorruptHeader).
    let mut tampered = bytes;
    if tampered.len() > 64 {
        let mid = tampered.len() / 2;
        tampered[mid] ^= 0xFF;
    }
    let corruption_rejected = matches!(
        BinaryReplayer::from_bytes(&tampered),
        Err(RwcRecError::CorruptFrame { .. }
            | RwcRecError::CorruptHeader { .. }
            | RwcRecError::CorruptFooter { .. }
            | RwcRecError::BadMagic(_))
    );

    // 3. Controlled `DisarmSmoothly` check from raised `ready` pose on a fresh controller.
    let mut disarm_ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        DEFAULT_HZ,
    );
    disarm_ctrl
        .connect()
        .map_err(|e| RwcRecError::ReplayDivergence(format!("disarm sim connect: {e}")))?;
    let _ = disarm_ctrl.handle_command(ControlCommand::Arm);
    let _ = disarm_ctrl.handle_command(ControlCommand::MoveArmPose {
        side: Side::Right,
        pose: "ready".to_owned(),
        speed_deg_s: 45.0,
    });
    for _ in 0..400 {
        let _ = disarm_ctrl.step_once(1.0 / f64::from(DEFAULT_HZ));
    }
    let disarm_smoothly = run_smooth_disarm_on_controller(
        &mut disarm_ctrl,
        DEFAULT_HZ,
        DisarmSmoothlyConfig::default(),
    );
    if disarm_smoothly.success {
        vetbook.record_recovery(SubsystemId::SafetyGuard, snap_estop.t_us + 50_000);
    }

    let vetbook_snap = vetbook.vetbook_snapshot();
    let success = replay.bit_identical_trajectory
        && replay.estop_verified
        && corruption_rejected
        && disarm_smoothly.success
        && vetbook_snap.total_events_recorded >= 4;

    Ok(SimReplayCheckReport {
        mode: "host-simulation .rwcrec deterministic replay + Vetbook + DisarmSmoothly (zero physical hardware)".to_owned(),
        success,
        recorded_bytes,
        replay,
        corruption_rejected,
        disarm_smoothly,
        vetbook: vetbook_snap,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rwcrec_deterministic_replay_and_crc_corruption_detection() {
        let rep = run_sim_replay_check(DEFAULT_HZ).unwrap();
        assert!(rep.success, "sim replay check failed: {rep:?}");
        assert!(rep.recorded_bytes > 1000);
        assert_eq!(rep.replay.records_verified, 126);
        assert!(rep.replay.bit_identical_trajectory);
        assert!(rep.replay.estop_verified);
        assert_eq!(rep.replay.final_safety_state, SafetyStateName::EStopped);
        assert!(rep.corruption_rejected);
        assert!(rep.disarm_smoothly.success);
        assert!(rep.vetbook.total_events_recorded >= 4);
    }

    #[test]
    fn rwcrec_file_roundtrip_and_truncated_stream_rejection() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        ctrl.connect().unwrap();
        let hdr = RwcRecHeader::from_snapshot(&ctrl.snapshot(), "file roundtrip");
        let path = std::env::temp_dir().join(format!("rwc-rec-test-{}.rwcrec", std::process::id()));
        let _ = fs::remove_file(&path);

        let mut writer = BinaryRecorder::create(&path, &hdr).unwrap();
        writer
            .write_snapshot(0, &ctrl.snapshot(), None, None)
            .unwrap();
        let (_w, count) = writer.finish().unwrap();
        assert_eq!(count, 1);

        let replayer = BinaryReplayer::open(&path).unwrap();
        assert_eq!(replayer.records().len(), 1);
        assert_eq!(replayer.header().target_hz, 200);

        let raw = fs::read(&path).unwrap();
        assert!(matches!(
            BinaryReplayer::from_bytes(&raw[..raw.len() - 5]),
            Err(RwcRecError::Truncated)
        ));
        let _ = fs::remove_file(&path);
    }

    #[test]
    fn rwcrec_inspect_and_ndjson_export_verify_stats_and_reject_corrupt_stream() {
        let base = std::env::temp_dir().join(format!("rwc-inspect-test-{}", std::process::id()));
        let rec_path = base.join("sample.rwcrec");
        let jsonl_path = base.join("sample.jsonl");
        let _ = fs::remove_dir_all(&base);

        let report = run_sim_replay_check_with_output(DEFAULT_HZ, Some(&rec_path)).unwrap();
        assert!(report.success);

        let replayer = BinaryReplayer::open(&rec_path).unwrap();
        let summary = replayer.inspect(Some(&rec_path));
        assert!(summary.crc32_verified);
        assert_eq!(summary.format_version, RWCREC_VERSION);
        assert_eq!(summary.robot, "RWC-H1A");
        assert!(summary.simulation);
        assert_eq!(summary.target_hz, DEFAULT_HZ);
        assert_eq!(summary.total_records, 126);
        assert!(summary.duration_s > 0.0);
        assert_eq!(summary.estop_ticks, 5);
        assert!(summary.armed_ticks >= 100);
        assert_eq!(summary.command_count, 3);
        assert_eq!(summary.final_safety_state, SafetyStateName::EStopped);
        assert!(summary.fault_summary.iter().any(|f| f == "estop"));
        assert!(summary.event_markers.iter().any(|m| m.contains("estop")));

        let lines_written = replayer.export_ndjson(&jsonl_path).unwrap();
        assert_eq!(lines_written, 127);
        let raw_jsonl = fs::read_to_string(&jsonl_path).unwrap();
        let parsed: Vec<serde_json::Value> = raw_jsonl
            .lines()
            .map(|l| serde_json::from_str(l).unwrap())
            .collect();
        assert_eq!(parsed.len(), 127);
        assert_eq!(parsed[0]["schema"], RWCREC_NDJSON_SCHEMA);
        assert_eq!(parsed[0]["record_type"], "header");
        assert_eq!(parsed[0]["joint_names"][0], "j_r_s1");
        assert_eq!(parsed[0]["joint_names"][5], "j_l_s1");
        assert_eq!(parsed[1]["record_type"], "tick");
        assert_eq!(parsed[126]["estop"], true);

        // Corrupt 1 byte on disk -> open() fails with CRC error before inspect/export can run.
        let mut raw_bin = fs::read(&rec_path).unwrap();
        let mid = raw_bin.len() / 2;
        raw_bin[mid] ^= 0x5A;
        fs::write(&rec_path, &raw_bin).unwrap();
        assert!(matches!(
            BinaryReplayer::open(&rec_path),
            Err(RwcRecError::CorruptFrame { .. }
                | RwcRecError::CorruptHeader { .. }
                | RwcRecError::CorruptFooter { .. }
                | RwcRecError::BadMagic(_))
        ));

        let _ = fs::remove_dir_all(&base);
    }
}
