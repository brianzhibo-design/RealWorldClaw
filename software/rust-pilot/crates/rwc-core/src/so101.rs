//! Native `SO-100` / `SO-101` 6-DOF Feetech `STS3215` desk-arm robot profile (`--profile so101`).
//!
//! Matches canonical Hugging Face LeRobot `so_follower.py` motor IDs (`1..=6`), joint names,
//! `1 Mbps` half-duplex Feetech bus, and hardware-level gripper burnout protection
//! (`Max_Torque_Limit = 500`, `Protection_Current = 250`, `Torque_Limit = 500`).
//!
//! Strictly `#![forbid(unsafe_code)]`, zero `.unwrap()` / `panic!()` in production code.
//! **Host / virtual-bus verified only**: physical SO-101 desk-arm hardware has not been field-tested yet.

#![forbid(unsafe_code)]

use std::fmt;
use std::fs;
use std::path::Path;
use std::time::Duration;

use rwc_proto::feetech::{deg_to_steps, reg, BROADCAST_ID, CENTER_STEPS};
use serde::{Deserialize, Serialize};
use serde_json::json;

use crate::calibrate::CalibError;
use crate::feetech_bus::{FeetechBus, FeetechBusError, FeetechDriver, ServoTelemetry};
use crate::lease::{ControlLease, ControlSource, LeaseError};
use crate::mcap::{
    validate_mcap_file, McapError, McapExportReport, McapWriter, FOXGLOVE_CHANNEL_SPECS,
};
use crate::safety_ramp::{RampError, SafetyRamp, SafetyRampState};

/// Selectable robot hardware/simulation profile for `rwc-pilot --profile`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum RobotProfile {
    /// RealWorldClaw RWC-H1A full humanoid (`default`, 100% backward compatible).
    #[default]
    H1a,
    /// 6-DOF LeRobot SO-100 / SO-101 Feetech `STS3215` desk arm (`IDs 1..=6` @ `1 Mbps`).
    So101,
}

impl RobotProfile {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::H1a => "h1a",
            Self::So101 => "so101",
        }
    }

    pub const fn display_name(self) -> &'static str {
        match self {
            Self::H1a => "RealWorldClaw RWC-H1A",
            Self::So101 => "RWC-SO101 (6-DOF)",
        }
    }

    pub const fn short_label(self) -> &'static str {
        match self {
            Self::H1a => "RWC-H1A",
            Self::So101 => "RWC-SO101 (6-DOF)",
        }
    }

    pub const fn lerobot_robot_type(self) -> &'static str {
        match self {
            Self::H1a => "rwc_h1a",
            Self::So101 => "so101_follower",
        }
    }

    pub const fn dof(self) -> usize {
        match self {
            Self::H1a => 12,
            Self::So101 => SO101_DOF,
        }
    }
}

/// Number of actuated joints on the canonical SO-100 / SO-101 follower arm.
pub const SO101_DOF: usize = 6;
/// Canonical SO-101 Feetech STS3215 servo bus IDs (`1..=6`).
pub const SO101_SERVO_IDS: [u8; SO101_DOF] = [1, 2, 3, 4, 5, 6];
/// Gripper servo ID on the SO-101 bus.
pub const SO101_GRIPPER_ID: u8 = 6;
/// Canonical SO-101 half-duplex UART baud rate (1 Mbps).
pub const SO101_BAUD: u32 = 1_000_000;
/// Gripper EEPROM `Max_Torque_Limit` (`0x10`) & SRAM `Torque_Limit` (`0x30`) matching LeRobot `so_follower.py`.
pub const SO101_GRIPPER_MAX_TORQUE_LIMIT: u16 = 500;
/// Gripper EEPROM `Protection_Current` (`0x1C`, `250 * 6.5 mA = 1625 mA`) matching LeRobot `so_follower.py`.
pub const SO101_GRIPPER_PROTECTION_CURRENT: u16 = 250;
/// Hard safety ceiling on live SO-101 joint slew rate (deg/s).
pub const SO101_MAX_SLEW_DEG_S: f64 = 16.0;
/// Canonical schema identifier for `rwc-pilot` -> `software/organ-loop/` trial telemetry handoff.
pub const ORGAN_TRIAL_SCHEMA: &str = "rwc.organ_trial.v1";
/// Explicit marker stamped on non-physical synthetic trials matching `software/organ-loop/schemas.py`.
pub const SYNTHETIC_TRIAL_MARKER: &str = "SYNTHETIC_TRIAL_NOT_REAL_HARDWARE";

/// Canonical 6 joint names matching LeRobot `so_follower.py` (`IDs 1..=6` in order).
pub const SO101_JOINT_NAMES: [&str; SO101_DOF] = [
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
];

/// LeRobot `observation.state` / `action` feature names for SO-101 (`6-D`).
pub const SO101_FEATURE_NAMES: [&str; SO101_DOF] = [
    "shoulder_pan.pos",
    "shoulder_lift.pos",
    "elbow_flex.pos",
    "wrist_flex.pos",
    "wrist_roll.pos",
    "gripper.pos",
];

/// Conservative degree limits for SO-101 joints (`shoulder_pan..gripper`).
pub const SO101_JOINT_LIMITS_DEG: [(f64, f64); SO101_DOF] = [
    (-110.0, 110.0),
    (-100.0, 100.0),
    (-100.0, 100.0),
    (-95.0, 95.0),
    (-160.0, 160.0),
    (-10.0, 100.0),
];

/// Canonical calibration sweep definitions `(id, name, sign, min_tick, max_tick)` for virtual/bench SO-101 setup.
pub const SO101_DEFAULT_SWEEPS: [(u8, &str, i8, i32, i32); SO101_DOF] = [
    (1, "shoulder_pan", 1, 796, 3300),
    (2, "shoulder_lift", 1, 910, 3186),
    (3, "elbow_flex", 1, 910, 3186),
    (4, "wrist_flex", 1, 967, 3129),
    (5, "wrist_roll", 1, 228, 3868),
    (6, "gripper", 1, 1934, 3186),
];

/// Clamp a 6-DOF SO-101 target vector into canonical degree limits (non-finite maps to `0.0`).
pub fn clamp_so101_q(q_deg: [f64; SO101_DOF]) -> [f64; SO101_DOF] {
    let mut out = [0.0; SO101_DOF];
    for (i, (&q, &(lo, hi))) in q_deg.iter().zip(SO101_JOINT_LIMITS_DEG.iter()).enumerate() {
        out[i] = if q.is_finite() { q.clamp(lo, hi) } else { 0.0 };
    }
    out
}

/// Returns `true` iff all 6 SO-101 joints are finite and within canonical degree limits ± `tol_deg`.
pub fn so101_within_limits(q_deg: [f64; SO101_DOF], tol_deg: f64) -> bool {
    let tol = tol_deg.max(0.0);
    q_deg
        .iter()
        .zip(SO101_JOINT_LIMITS_DEG.iter())
        .all(|(&q, &(lo, hi))| q.is_finite() && q >= lo - tol && q <= hi + tol)
}

/// Verified hardware register readback after applying SO-101 gripper burnout protection.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct So101GripperProtectionReceipt {
    pub gripper_id: u8,
    pub max_torque_limit: u16,
    pub protection_current: u16,
    pub torque_limit: u16,
    pub eeprom_relocked: bool,
    pub verified: bool,
}

/// Apply canonical LeRobot `so_follower.py` gripper hardware burnout protection to servo ID 6:
/// unlocks EEPROM (`LOCK=0`), writes `Max_Torque_Limit = 500` (`0x10`) and
/// `Protection_Current = 250` (`0x1C`), relocks EEPROM (`LOCK=1`), writes SRAM
/// `Torque_Limit = 500` (`0x30`), and reads back all registers to confirm retention.
pub fn apply_so101_gripper_protection<B: FeetechBus>(
    drv: &mut FeetechDriver<B>,
) -> Result<So101GripperProtectionReceipt, CalibError> {
    let id = SO101_GRIPPER_ID;
    if !drv.ping(id)? {
        return Err(CalibError::ServoNotFound(id));
    }
    drv.write_regs(id, reg::LOCK, &[0])?;
    drv.write_regs(
        id,
        reg::MAX_TORQUE,
        &SO101_GRIPPER_MAX_TORQUE_LIMIT.to_le_bytes(),
    )?;
    drv.write_regs(
        id,
        reg::PROTECTION_CURRENT,
        &SO101_GRIPPER_PROTECTION_CURRENT.to_le_bytes(),
    )?;
    drv.write_regs(id, reg::LOCK, &[1])?;
    drv.write_regs(
        id,
        reg::TORQUE_LIMIT,
        &SO101_GRIPPER_MAX_TORQUE_LIMIT.to_le_bytes(),
    )?;

    let max_t_raw = drv.read_regs(id, reg::MAX_TORQUE, 2)?;
    let prot_c_raw = drv.read_regs(id, reg::PROTECTION_CURRENT, 2)?;
    let torque_l_raw = drv.read_regs(id, reg::TORQUE_LIMIT, 2)?;
    let lock_raw = drv.read_regs(id, reg::LOCK, 1)?;

    let max_torque_limit = u16::from_le_bytes([max_t_raw[0], max_t_raw[1]]);
    let protection_current = u16::from_le_bytes([prot_c_raw[0], prot_c_raw[1]]);
    let torque_limit = u16::from_le_bytes([torque_l_raw[0], torque_l_raw[1]]);
    let eeprom_relocked = lock_raw.first().copied() == Some(1);
    let verified = max_torque_limit == SO101_GRIPPER_MAX_TORQUE_LIMIT
        && protection_current == SO101_GRIPPER_PROTECTION_CURRENT
        && torque_limit == SO101_GRIPPER_MAX_TORQUE_LIMIT
        && eeprom_relocked;

    Ok(So101GripperProtectionReceipt {
        gripper_id: id,
        max_torque_limit,
        protection_current,
        torque_limit,
        eeprom_relocked,
        verified,
    })
}

/// Build a Foxglove Studio / ROS 2 JSON `JointState` payload for the 6 SO-101 joints (radians).
pub fn build_so101_joint_states_json(t_ns: u64, q_deg: &[f64; SO101_DOF]) -> Vec<u8> {
    let sec = t_ns / 1_000_000_000;
    let nsec = (t_ns % 1_000_000_000) as u32;
    let pos_rad: Vec<f64> = q_deg.iter().map(|d| d.to_radians()).collect();
    let val = json!({
        "header": {
            "stamp": { "sec": sec, "nsec": nsec },
            "frame_id": "so101_base_link"
        },
        "name": SO101_JOINT_NAMES,
        "position": pos_rad,
        "velocity": [],
        "effort": []
    });
    serde_json::to_vec(&val).unwrap_or_else(|_| b"{}".to_vec())
}

/// Write a CRC-32 verified Foxglove Studio MCAP v0 file for an SO-101 6-DOF trajectory on
/// `/so101/joint_states`, then round-trip validate every record and CRC.
pub fn write_so101_mcap_sample(
    out_path: &Path,
    states_deg: &[[f64; SO101_DOF]],
    hz: u32,
) -> Result<McapExportReport, McapError> {
    let mut writer = McapWriter::create(out_path, "so101_follower")?;
    let js_spec = &FOXGLOVE_CHANNEL_SPECS[0];
    writer.add_schema(
        1,
        js_spec.schema_name,
        "jsonschema",
        js_spec.schema_json.as_bytes(),
    )?;
    writer.add_channel(1, 1, "/so101/joint_states", "json")?;

    let dt_ns = 1_000_000_000u64 / u64::from(hz.clamp(1, 1000));
    for (idx, q_deg) in states_deg.iter().enumerate() {
        let t_ns = (idx as u64 + 1) * dt_ns;
        let payload = build_so101_joint_states_json(t_ns, q_deg);
        writer.write_message(1, t_ns, t_ns, &payload)?;
    }
    writer.finish()?;
    let validation = validate_mcap_file(out_path)?;
    Ok(McapExportReport {
        out_path: out_path.display().to_string(),
        source_records: states_deg.len(),
        validation,
    })
}

/// Physical/simulated organ-trial outcome enum aligned with `software/organ-loop/schemas.py`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OrganTrialOutcome {
    #[default]
    Pass,
    Slip,
    TooWide,
    TooNarrow,
    FlexDeflection,
    LayerSnap,
    Collision,
}

/// Honesty provenance tag for `rwc.organ_trial.v1` records.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum OrganTrialStatus {
    UnmeasuredTemplate,
    SyntheticDemo,
    PhysicalMeasured,
}

/// One sampled tick captured by [`FeetechLiveController`] during a 6-DOF SO-101 motion trial.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OrganTrialSample {
    pub t_ms: u64,
    pub q_deg: [f64; SO101_DOF],
    pub target_deg: [f64; SO101_DOF],
    pub load_pct: [f64; SO101_DOF],
    pub current_ma: [f64; SO101_DOF],
    pub max_pos_error_deg: f64,
}

/// Structured `rwc.organ_trial.v1` telemetry record directly validated by `software/organ-loop/schemas.py`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OrganTrialTelemetry {
    pub schema: String,
    pub organ_id: String,
    pub generation: u32,
    pub profile: String,
    pub transport: String,
    pub simulation: bool,
    pub key_frame_paths: Vec<String>,
    pub peak_load_pct: f64,
    pub peak_current_ma: f64,
    pub max_pos_error_deg: f64,
    pub stalled_ms: u64,
    pub outcome: OrganTrialOutcome,
    pub status: OrganTrialStatus,
    pub synthetic_marker: Option<String>,
    pub gripper_protection_verified: bool,
    pub max_slew_deg_s: f64,
    pub samples_recorded: usize,
    pub note: String,
}

/// Configuration for [`FeetechLiveController`].
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct FeetechLiveConfig {
    /// Maximum joint slew rate in deg/s (hard-clamped to `1.0..=SO101_MAX_SLEW_DEG_S` = `16.0 deg/s`).
    pub max_slew_deg_s: f64,
    /// Control lease TTL in milliseconds.
    pub lease_ttl_ms: u64,
    /// Step loop frequency in Hz (clamped to `10..=200`).
    pub control_hz: u32,
    /// Position tracking error threshold (deg) used together with `stall_load_pct` for stall detection.
    pub stall_err_deg: f64,
    /// Servo load magnitude threshold (%) for stall detection.
    pub stall_load_pct: f64,
    /// Maximum control ticks allowed in a single `move_joints_deg` call (bounded termination guard).
    pub max_move_steps: usize,
}

impl Default for FeetechLiveConfig {
    fn default() -> Self {
        Self {
            max_slew_deg_s: SO101_MAX_SLEW_DEG_S,
            lease_ttl_ms: 2_000,
            control_hz: 50,
            stall_err_deg: 4.0,
            stall_load_pct: 65.0,
            max_move_steps: 400,
        }
    }
}

/// Receipt returned when [`FeetechLiveController::arm`] succeeds.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct So101ArmReceipt {
    pub profile: String,
    pub transport: String,
    pub simulation: bool,
    pub scanned_ids: Vec<u8>,
    pub gripper_protection: So101GripperProtectionReceipt,
    pub ramp_damped_to_active_jump_deg: f64,
    pub initial_q_deg: [f64; SO101_DOF],
    pub lease_owner: ControlSource,
    pub max_slew_deg_s: f64,
}

/// Outcome returned by [`FeetechLiveController::move_joints_deg`].
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FeetechMoveReport {
    pub target_deg: [f64; SO101_DOF],
    pub final_deg: [f64; SO101_DOF],
    pub max_pos_error_deg: f64,
    pub peak_load_pct: f64,
    pub peak_current_ma: f64,
    pub stalled_ms: u64,
    pub steps_executed: usize,
    pub slew_capped_deg_s: f64,
    pub reached: bool,
}

/// Error returned by [`FeetechLiveController`] operations.
#[derive(Debug)]
pub enum So101LiveError {
    HardwareNotArmed(String),
    Bus(FeetechBusError),
    Calib(CalibError),
    Lease(LeaseError),
    Ramp(RampError),
    EStopped,
    NotArmed,
    ServoMissing(Vec<u8>),
    GripperProtectionFailed,
    Io(String),
}

impl fmt::Display for So101LiveError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::HardwareNotArmed(msg) => write!(f, "hardware arming gate blocked: {msg}"),
            Self::Bus(e) => write!(f, "Feetech bus error: {e}"),
            Self::Calib(e) => write!(f, "SO-101 gripper/calibration error: {e}"),
            Self::Lease(e) => write!(f, "control lease error: {e}"),
            Self::Ramp(e) => write!(f, "safety ramp error: {e}"),
            Self::EStopped => write!(
                f,
                "SO-101 controller is in E-STOP; confirmed resume required"
            ),
            Self::NotArmed => write!(f, "SO-101 controller is not armed (call arm() first)"),
            Self::ServoMissing(ids) => write!(f, "missing SO-101 servo IDs on bus: {ids:?}"),
            Self::GripperProtectionFailed => {
                write!(
                    f,
                    "SO-101 gripper ID 6 burnout protection readback verification failed"
                )
            }
            Self::Io(msg) => write!(f, "I/O error: {msg}"),
        }
    }
}

impl std::error::Error for So101LiveError {}

impl From<FeetechBusError> for So101LiveError {
    fn from(e: FeetechBusError) -> Self {
        Self::Bus(e)
    }
}

impl From<CalibError> for So101LiveError {
    fn from(e: CalibError) -> Self {
        Self::Calib(e)
    }
}

impl From<LeaseError> for So101LiveError {
    fn from(e: LeaseError) -> Self {
        Self::Lease(e)
    }
}

impl From<RampError> for So101LiveError {
    fn from(e: RampError) -> Self {
        Self::Ramp(e)
    }
}

fn pad_so101_to_10(q6: [f64; SO101_DOF]) -> [f64; 10] {
    [q6[0], q6[1], q6[2], q6[3], q6[4], q6[5], 0.0, 0.0, 0.0, 0.0]
}

fn round3(v: f64) -> f64 {
    (v * 1000.0).round() / 1000.0
}

/// Safe, rate-limited 6-DOF SO-101 controller over any [`FeetechBus`] (`VirtualFeetechBus` or
/// `SerialFeetechBus` when compiled with `--features serial`).
///
/// Enforces:
/// 1. Explicit `hardware_armed_opt_in` (`--mode hardware-armed`) before touching non-sim serial buses.
/// 2. Exclusive [`ControlLease`] ownership (blocks split-brain writers; `HumanUi` may preempt).
/// 3. [`SafetyRamp`] `ZeroTorque -> DampedHold -> Active` with `0.000 deg` target sync.
/// 4. Automatic LeRobot gripper burnout protection (`Max_Torque_Limit = 500`, `Protection_Current = 250`).
/// 5. Hard `<= 16 deg/s` joint slew cap on `SYNC_WRITE` moves + live telemetry readback.
/// 6. O(1) broadcast E-STOP (`TORQUE_ENABLE = 0` to `0xFE`) + `rwc.organ_trial.v1` telemetry capture.
pub struct FeetechLiveController<B: FeetechBus> {
    drv: FeetechDriver<B>,
    cfg: FeetechLiveConfig,
    lease: ControlLease,
    ramp: SafetyRamp,
    hardware_armed_opt_in: bool,
    gripper_protection: Option<So101GripperProtectionReceipt>,
    last_q_deg: [f64; SO101_DOF],
    last_telemetry: Vec<ServoTelemetry>,
    clock_ms: u64,
    samples: Vec<OrganTrialSample>,
    trial_states_deg: Vec<[f64; SO101_DOF]>,
    trial_actions_deg: Vec<[f64; SO101_DOF]>,
    peak_load_pct: f64,
    peak_current_ma: f64,
    max_pos_error_deg: f64,
    stalled_ms: u64,
    estop_triggered: bool,
}

impl<B: FeetechBus> FeetechLiveController<B> {
    /// Construct a guarded 6-DOF SO-101 controller. Non-simulation buses strictly require
    /// `hardware_armed_opt_in == true` (`--mode hardware-armed`).
    pub fn new(
        bus: B,
        hardware_armed_opt_in: bool,
        mut cfg: FeetechLiveConfig,
    ) -> Result<Self, So101LiveError> {
        if !bus.is_simulation() && !hardware_armed_opt_in {
            return Err(So101LiveError::HardwareNotArmed(
                "physical Feetech serial motion requires explicit --mode hardware-armed".to_owned(),
            ));
        }
        cfg.max_slew_deg_s = if cfg.max_slew_deg_s.is_finite() {
            cfg.max_slew_deg_s.clamp(1.0, SO101_MAX_SLEW_DEG_S)
        } else {
            SO101_MAX_SLEW_DEG_S
        };
        cfg.control_hz = cfg.control_hz.clamp(10, 200);
        cfg.max_move_steps = cfg.max_move_steps.clamp(1, 5_000);
        Ok(Self {
            drv: FeetechDriver::new(bus),
            cfg,
            lease: ControlLease::new(),
            ramp: SafetyRamp::new(),
            hardware_armed_opt_in,
            gripper_protection: None,
            last_q_deg: [0.0; SO101_DOF],
            last_telemetry: Vec::new(),
            clock_ms: 100,
            samples: Vec::new(),
            trial_states_deg: Vec::new(),
            trial_actions_deg: Vec::new(),
            peak_load_pct: 0.0,
            peak_current_ma: 0.0,
            max_pos_error_deg: 0.0,
            stalled_ms: 0,
            estop_triggered: false,
        })
    }

    pub fn driver(&self) -> &FeetechDriver<B> {
        &self.drv
    }

    pub fn driver_mut(&mut self) -> &mut FeetechDriver<B> {
        &mut self.drv
    }

    pub fn config(&self) -> FeetechLiveConfig {
        self.cfg
    }

    pub fn is_simulation(&self) -> bool {
        self.drv.bus().is_simulation()
    }

    pub fn is_armed(&self) -> bool {
        !self.estop_triggered && self.ramp.state() == SafetyRampState::Active
    }

    pub fn is_estopped(&self) -> bool {
        self.estop_triggered || self.ramp.state() == SafetyRampState::EmergencyStop
    }

    pub fn ramp_state(&self) -> SafetyRampState {
        self.ramp.state()
    }

    pub fn lease_owner(&self) -> ControlSource {
        self.lease.owner()
    }

    pub fn lease_mut(&mut self) -> &mut ControlLease {
        &mut self.lease
    }

    pub fn clock_ms(&self) -> u64 {
        self.clock_ms
    }

    pub fn last_q_deg(&self) -> [f64; SO101_DOF] {
        self.last_q_deg
    }

    pub fn last_telemetry(&self) -> &[ServoTelemetry] {
        &self.last_telemetry
    }

    pub fn gripper_protection(&self) -> Option<&So101GripperProtectionReceipt> {
        self.gripper_protection.as_ref()
    }

    pub fn samples(&self) -> &[OrganTrialSample] {
        &self.samples
    }

    pub fn recorded_trajectory(&self) -> (&[[f64; SO101_DOF]], &[[f64; SO101_DOF]]) {
        (&self.trial_states_deg, &self.trial_actions_deg)
    }

    /// Clear cumulative trial telemetry counters before starting a fresh physical/sim organ trial.
    pub fn reset_trial_telemetry(&mut self) {
        self.samples.clear();
        self.trial_states_deg.clear();
        self.trial_actions_deg.clear();
        self.peak_load_pct = 0.0;
        self.peak_current_ma = 0.0;
        self.max_pos_error_deg = 0.0;
        self.stalled_ms = 0;
    }

    /// Poll live telemetry across all 6 SO-101 servos (`IDs 1..=6`).
    pub fn poll_telemetry(&mut self) -> Result<[f64; SO101_DOF], So101LiveError> {
        let mut q = [0.0; SO101_DOF];
        let mut samples = Vec::with_capacity(SO101_DOF);
        for (idx, &id) in SO101_SERVO_IDS.iter().enumerate() {
            let t = self.drv.read_telemetry(id)?;
            q[idx] = t.position_deg;
            samples.push(t);
        }
        self.last_q_deg = q;
        self.last_telemetry = samples;
        Ok(q)
    }

    /// Arm the 6-DOF SO-101 controller:
    /// scan `IDs 1..=6` -> apply & read back gripper burnout protection (`500` / `250`) ->
    /// acquire [`ControlLease`] -> `SafetyRamp` (`ZeroTorque -> DampedHold -> Active`, `0.000 deg` jump) ->
    /// preload current goals -> enable holding torque.
    pub fn arm(&mut self, source: ControlSource) -> Result<So101ArmReceipt, So101LiveError> {
        if !self.drv.bus().is_simulation() && !self.hardware_armed_opt_in {
            return Err(So101LiveError::HardwareNotArmed(
                "physical Feetech serial arming requires --mode hardware-armed".to_owned(),
            ));
        }
        if self.estop_triggered || self.ramp.state() == SafetyRampState::EmergencyStop {
            return Err(So101LiveError::EStopped);
        }
        let scanned_ids = self.drv.scan(&SO101_SERVO_IDS)?;
        let missing: Vec<u8> = SO101_SERVO_IDS
            .iter()
            .copied()
            .filter(|id| !scanned_ids.contains(id))
            .collect();
        if !missing.is_empty() {
            return Err(So101LiveError::ServoMissing(missing));
        }

        let grip_prot = apply_so101_gripper_protection(&mut self.drv)?;
        if !grip_prot.verified {
            return Err(So101LiveError::GripperProtectionFailed);
        }
        self.gripper_protection = Some(grip_prot.clone());

        let q_init = self.poll_telemetry()?;
        self.clock_ms = self.clock_ms.saturating_add(10);
        let _token = self
            .lease
            .acquire(source, self.clock_ms, self.cfg.lease_ttl_ms)?;

        let padded = pad_so101_to_10(q_init);
        let ramp_jump_deg = if self.ramp.state() == SafetyRampState::Active {
            0.0
        } else {
            if self.ramp.state() == SafetyRampState::ZeroTorque {
                self.ramp.enter_damped_hold(
                    Some(padded),
                    self.clock_ms,
                    "so101_live_damped_hold",
                )?;
                self.clock_ms = self.clock_ms.saturating_add(20);
            }
            let synced = self.ramp.activate(Some(padded), self.clock_ms)?;
            synced
                .iter()
                .zip(padded.iter())
                .map(|(a, b)| (a - b).abs())
                .fold(0.0_f64, f64::max)
        };

        // Preload current measured angles as goals before enabling torque so servos never jump.
        let mut hold_targets: Vec<(u8, u16, u16)> = Vec::with_capacity(SO101_DOF);
        for (idx, &id) in SO101_SERVO_IDS.iter().enumerate() {
            let steps = deg_to_steps(q_init[idx], 1, CENTER_STEPS).clamp(0, 4095) as u16;
            hold_targets.push((id, steps, 120));
        }
        self.drv.sync_write_goals(&hold_targets)?;
        for &id in &SO101_SERVO_IDS {
            self.drv.set_torque(id, true)?;
        }

        Ok(So101ArmReceipt {
            profile: RobotProfile::So101.as_str().to_owned(),
            transport: self.drv.bus().name().to_owned(),
            simulation: self.drv.bus().is_simulation(),
            scanned_ids,
            gripper_protection: grip_prot,
            ramp_damped_to_active_jump_deg: round3(ramp_jump_deg),
            initial_q_deg: q_init,
            lease_owner: self.lease.owner(),
            max_slew_deg_s: self.cfg.max_slew_deg_s,
        })
    }

    /// Clear E-STOP strictly with explicit operator confirmation (`EmergencyStop -> ZeroTorque`),
    /// then execute the full [`Self::arm`] ramp (`ZeroTorque -> DampedHold -> Active`).
    pub fn resume_from_estop(
        &mut self,
        source: ControlSource,
        operator_confirmed: bool,
    ) -> Result<So101ArmReceipt, So101LiveError> {
        self.clock_ms = self.clock_ms.saturating_add(20);
        if self.ramp.state() == SafetyRampState::EmergencyStop {
            self.ramp.clear_estop(operator_confirmed, self.clock_ms)?;
        }
        self.estop_triggered = false;
        self.arm(source)
    }

    /// Execute a rate-limited (`<= 16 deg/s`) 6-DOF move via real Feetech `SYNC_WRITE`, reading back
    /// live `Present_Position`, `Present_Load`, and `Present_Current` every tick and recording both
    /// `rwc.organ_trial.v1` samples and `6-D` `LeRobot v3.0` state/action pairs.
    pub fn move_joints_deg(
        &mut self,
        source: ControlSource,
        target_deg: [f32; SO101_DOF],
    ) -> Result<FeetechMoveReport, So101LiveError> {
        if self.is_estopped() {
            return Err(So101LiveError::EStopped);
        }
        if !self.is_armed() {
            return Err(So101LiveError::NotArmed);
        }
        self.lease.authorize_motion(source, self.clock_ms)?;
        let _ = self
            .lease
            .renew(source, self.clock_ms, self.cfg.lease_ttl_ms)?;

        let raw_target = [
            f64::from(target_deg[0]),
            f64::from(target_deg[1]),
            f64::from(target_deg[2]),
            f64::from(target_deg[3]),
            f64::from(target_deg[4]),
            f64::from(target_deg[5]),
        ];
        let clamped_target = clamp_so101_q(raw_target);
        let max_slew = self.cfg.max_slew_deg_s.clamp(1.0, SO101_MAX_SLEW_DEG_S);
        let hz = self.cfg.control_hz.clamp(10, 200);
        let dt_s = 1.0 / f64::from(hz);
        let dt_ms = (1000 / u64::from(hz)).max(1);
        let max_step_deg = max_slew * dt_s;
        // Convert deg/s -> Feetech steps/s (4096 steps / 360 deg = 11.378 steps/deg; 16 deg/s -> 182 steps/s).
        let speed_steps_s = ((max_slew * 4096.0 / 360.0).round() as u16).clamp(20, 182);

        let mut cmd_q = self.poll_telemetry()?;
        let mut move_max_err = 0.0_f64;
        let mut move_peak_load = 0.0_f64;
        let mut move_peak_current = 0.0_f64;
        let mut move_stalled_ms = 0u64;
        let mut steps_executed = 0usize;
        let mut reached = false;

        for _ in 0..self.cfg.max_move_steps {
            let mut all_cmd_at_target = true;
            for i in 0..SO101_DOF {
                let delta = clamped_target[i] - cmd_q[i];
                if delta.abs() <= max_step_deg {
                    cmd_q[i] = clamped_target[i];
                } else {
                    cmd_q[i] += delta.signum() * max_step_deg;
                    all_cmd_at_target = false;
                }
            }

            let mut sync_targets: Vec<(u8, u16, u16)> = Vec::with_capacity(SO101_DOF);
            for (idx, &id) in SO101_SERVO_IDS.iter().enumerate() {
                let steps = deg_to_steps(cmd_q[idx], 1, CENTER_STEPS).clamp(0, 4095) as u16;
                sync_targets.push((id, steps, speed_steps_s));
            }
            self.drv.sync_write_goals(&sync_targets)?;

            if self.drv.bus().is_simulation() {
                self.drv.bus_mut().advance_sim(dt_s);
            } else {
                std::thread::sleep(Duration::from_secs_f64(dt_s));
            }
            self.clock_ms = self.clock_ms.saturating_add(dt_ms);
            let _ = self
                .lease
                .renew(source, self.clock_ms, self.cfg.lease_ttl_ms);

            let meas_q = self.poll_telemetry()?;
            let mut loads = [0.0; SO101_DOF];
            let mut currents = [0.0; SO101_DOF];
            let mut tick_err = 0.0_f64;
            let mut tick_load = 0.0_f64;
            let mut tick_current = 0.0_f64;

            for i in 0..SO101_DOF {
                let err = (cmd_q[i] - meas_q[i]).abs();
                tick_err = tick_err.max(err);
                if let Some(t) = self.last_telemetry.get(i) {
                    loads[i] = t.load_pct;
                    currents[i] = t.current_ma;
                    tick_load = tick_load.max(t.load_pct.abs());
                    tick_current = tick_current.max(t.current_ma);
                }
            }

            if tick_err >= self.cfg.stall_err_deg && tick_load >= self.cfg.stall_load_pct {
                move_stalled_ms = move_stalled_ms.saturating_add(dt_ms);
                self.stalled_ms = self.stalled_ms.saturating_add(dt_ms);
            }

            move_max_err = move_max_err.max(tick_err);
            move_peak_load = move_peak_load.max(tick_load);
            move_peak_current = move_peak_current.max(tick_current);
            self.max_pos_error_deg = self.max_pos_error_deg.max(tick_err);
            self.peak_load_pct = self.peak_load_pct.max(tick_load);
            self.peak_current_ma = self.peak_current_ma.max(tick_current);

            self.samples.push(OrganTrialSample {
                t_ms: self.clock_ms,
                q_deg: meas_q,
                target_deg: cmd_q,
                load_pct: loads,
                current_ma: currents,
                max_pos_error_deg: round3(tick_err),
            });
            self.trial_states_deg.push(meas_q);
            self.trial_actions_deg.push(cmd_q);
            steps_executed += 1;

            let target_err = meas_q
                .iter()
                .zip(clamped_target.iter())
                .map(|(a, b)| (a - b).abs())
                .fold(0.0_f64, f64::max);
            if all_cmd_at_target && target_err <= 1.0 {
                reached = true;
                break;
            }
        }

        Ok(FeetechMoveReport {
            target_deg: clamped_target,
            final_deg: self.last_q_deg,
            max_pos_error_deg: round3(move_max_err),
            peak_load_pct: round3(move_peak_load),
            peak_current_ma: round3(move_peak_current),
            stalled_ms: move_stalled_ms,
            steps_executed,
            slew_capped_deg_s: max_slew,
            reached,
        })
    }

    /// O(1) broadcast emergency stop: sends `TORQUE_ENABLE = 0` to `BROADCAST_ID (0xFE)` across
    /// all 6 servos, revokes [`ControlLease`], transitions [`SafetyRamp`] to `EmergencyStop`, and
    /// verifies every servo reports `torque_enabled == false`.
    pub fn emergency_stop(&mut self, reason: &str) -> Result<bool, So101LiveError> {
        self.lease.estop_bypass_and_revoke();
        self.clock_ms = self.clock_ms.saturating_add(1);
        self.ramp.on_estop(self.clock_ms, reason);
        self.estop_triggered = true;
        self.drv.set_torque(BROADCAST_ID, false)?;
        let mut all_disabled = true;
        for &id in &SO101_SERVO_IDS {
            let t = self.drv.read_telemetry(id)?;
            if t.torque_enabled {
                all_disabled = false;
            }
        }
        Ok(all_disabled)
    }

    /// Build a structured `rwc.organ_trial.v1` trial telemetry summary ready for
    /// `software/organ-loop/evolution_loop.py`.
    pub fn build_organ_trial(
        &self,
        generation: u32,
        outcome: OrganTrialOutcome,
        key_frame_paths: Vec<String>,
    ) -> OrganTrialTelemetry {
        let is_sim = self.drv.bus().is_simulation();
        let gen_eff = generation.max(1);
        OrganTrialTelemetry {
            schema: ORGAN_TRIAL_SCHEMA.to_owned(),
            organ_id: format!("so101_organ_gen{gen_eff}"),
            generation: gen_eff,
            profile: RobotProfile::So101.as_str().to_owned(),
            transport: if is_sim {
                "virtual_feetech".to_owned()
            } else {
                "serial_feetech".to_owned()
            },
            simulation: is_sim,
            key_frame_paths,
            peak_load_pct: round3(self.peak_load_pct),
            peak_current_ma: round3(self.peak_current_ma),
            max_pos_error_deg: round3(self.max_pos_error_deg),
            stalled_ms: self.stalled_ms,
            outcome,
            status: if is_sim {
                OrganTrialStatus::SyntheticDemo
            } else {
                OrganTrialStatus::PhysicalMeasured
            },
            synthetic_marker: if is_sim {
                Some(SYNTHETIC_TRIAL_MARKER.to_owned())
            } else {
                None
            },
            gripper_protection_verified: self
                .gripper_protection
                .as_ref()
                .is_some_and(|r| r.verified),
            max_slew_deg_s: self.cfg.max_slew_deg_s,
            samples_recorded: self.samples.len(),
            note: if is_sim {
                "SYNTHETIC_TRIAL_NOT_REAL_HARDWARE: captured on VirtualFeetechBus in host simulation (compiled with --features serial; physical desk servo field test still pending).".to_owned()
            } else {
                "Captured over SerialFeetechBus with explicit --mode hardware-armed (<= 16 deg/s slew cap, gripper 500/250 protection).".to_owned()
            },
        }
    }

    /// Serialize and write a `rwc.organ_trial.v1` JSON file to `path`.
    pub fn write_organ_trial_json(
        &self,
        path: &Path,
        generation: u32,
        outcome: OrganTrialOutcome,
        key_frames: Vec<String>,
    ) -> Result<OrganTrialTelemetry, So101LiveError> {
        let trial = self.build_organ_trial(generation, outcome, key_frames);
        if let Some(parent) = path.parent() {
            if !parent.as_os_str().is_empty() {
                fs::create_dir_all(parent).map_err(|e| So101LiveError::Io(e.to_string()))?;
            }
        }
        let raw =
            serde_json::to_string_pretty(&trial).map_err(|e| So101LiveError::Io(e.to_string()))?;
        fs::write(path, format!("{raw}\n")).map_err(|e| So101LiveError::Io(e.to_string()))?;
        Ok(trial)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::feetech_bus::{ServoProfile, VirtualFeetechBus};

    #[test]
    fn so101_limits_clamp_and_validate() {
        assert!(so101_within_limits([0.0; 6], 0.5));
        assert!(!so101_within_limits([150.0, 0.0, 0.0, 0.0, 0.0, 0.0], 0.5));
        assert!(!so101_within_limits(
            [f64::NAN, 0.0, 0.0, 0.0, 0.0, 0.0],
            0.5
        ));
        let clamped = clamp_so101_q([200.0, -200.0, 50.0, f64::NAN, 200.0, 150.0]);
        assert_eq!(clamped, [110.0, -100.0, 50.0, 0.0, 160.0, 100.0]);
    }

    #[test]
    fn so101_gripper_protection_writes_and_reads_back_exact_lerobot_registers() {
        let mut drv = FeetechDriver::new(VirtualFeetechBus::new(ServoProfile::So101Follower));
        let receipt = apply_so101_gripper_protection(&mut drv).unwrap();
        assert!(receipt.verified);
        assert_eq!(receipt.gripper_id, 6);
        assert_eq!(receipt.max_torque_limit, 500);
        assert_eq!(receipt.protection_current, 250);
        assert_eq!(receipt.torque_limit, 500);
        assert!(receipt.eeprom_relocked);

        // Verify EEPROM lock truly blocks subsequent overwrite of PROTECTION_CURRENT while locked.
        drv.write_regs(6, reg::PROTECTION_CURRENT, &999u16.to_le_bytes())
            .unwrap();
        let after = drv.read_regs(6, reg::PROTECTION_CURRENT, 2).unwrap();
        assert_eq!(u16::from_le_bytes([after[0], after[1]]), 250);
    }

    #[test]
    fn so101_mcap_sample_roundtrips_with_valid_crcs() {
        let tmp =
            std::env::temp_dir().join(format!("rwc_so101_mcap_unit_{}.mcap", std::process::id()));
        let traj = [
            [0.0, -10.0, 15.0, -5.0, 0.0, 20.0],
            [5.0, -8.0, 12.0, -4.0, 2.0, 25.0],
        ];
        let rep = write_so101_mcap_sample(&tmp, &traj, 50).unwrap();
        let _ = std::fs::remove_file(&tmp);
        assert!(rep.validation.valid);
        assert_eq!(rep.validation.message_count, 2);
        assert_eq!(rep.validation.topics, vec!["/so101/joint_states"]);
    }

    struct NonSimDummyBus;
    impl FeetechBus for NonSimDummyBus {
        fn name(&self) -> &str {
            "non-sim-dummy"
        }
        fn is_simulation(&self) -> bool {
            false
        }
        fn exchange(
            &mut self,
            _tx: &[u8],
            _expect_reply: bool,
        ) -> Result<Option<Vec<u8>>, FeetechBusError> {
            Ok(None)
        }
    }

    #[test]
    fn live_controller_blocks_non_sim_bus_without_hardware_armed_opt_in() {
        let res = FeetechLiveController::new(NonSimDummyBus, false, FeetechLiveConfig::default());
        assert!(matches!(res, Err(So101LiveError::HardwareNotArmed(_))));
    }

    #[test]
    fn live_controller_enforces_slew_cap_lease_gripper_protection_trial_json_and_estop() {
        let cfg = FeetechLiveConfig {
            max_slew_deg_s: 99.0, // must hard-clamp to <= 16.0 deg/s!
            ..FeetechLiveConfig::default()
        };
        let mut ctrl = FeetechLiveController::new(
            VirtualFeetechBus::new(ServoProfile::So101Follower),
            false,
            cfg,
        )
        .unwrap();
        assert_eq!(ctrl.config().max_slew_deg_s, SO101_MAX_SLEW_DEG_S);

        // Moving before arm() must fail.
        assert!(matches!(
            ctrl.move_joints_deg(ControlSource::Mcp, [5.0, 0.0, 0.0, 0.0, 0.0, 10.0]),
            Err(So101LiveError::NotArmed)
        ));

        let arm = ctrl.arm(ControlSource::Mcp).unwrap();
        assert_eq!(arm.scanned_ids, vec![1, 2, 3, 4, 5, 6]);
        assert!(arm.gripper_protection.verified);
        assert_eq!(arm.ramp_damped_to_active_jump_deg, 0.0);

        // Split-brain writer denied by ControlLease.
        assert!(matches!(
            ctrl.move_joints_deg(ControlSource::Policy, [5.0, 0.0, 0.0, 0.0, 0.0, 10.0]),
            Err(So101LiveError::Lease(LeaseError::LeaseDenied { .. }))
        ));

        // Execute rate-limited SYNC_WRITE move (<= 16 deg/s).
        let mv = ctrl
            .move_joints_deg(ControlSource::Mcp, [12.0, -10.0, 14.0, -6.0, 8.0, 20.0])
            .unwrap();
        assert!(mv.reached, "move did not settle: {mv:?}");
        assert_eq!(mv.slew_capped_deg_s, SO101_MAX_SLEW_DEG_S);
        assert!(
            mv.steps_executed >= 40,
            "expected slew-paced steps, got {}",
            mv.steps_executed
        );
        assert!(mv.peak_current_ma > 0.0);

        // Verify rwc.organ_trial.v1 JSON round-trip.
        let tmp =
            std::env::temp_dir().join(format!("rwc_organ_trial_unit_{}.json", std::process::id()));
        let trial = ctrl
            .write_organ_trial_json(&tmp, 1, OrganTrialOutcome::Pass, vec![])
            .unwrap();
        let parsed: OrganTrialTelemetry =
            serde_json::from_str(&fs::read_to_string(&tmp).unwrap()).unwrap();
        let _ = fs::remove_file(&tmp);
        assert_eq!(parsed.schema, ORGAN_TRIAL_SCHEMA);
        assert_eq!(parsed.generation, 1);
        assert_eq!(parsed.status, OrganTrialStatus::SyntheticDemo);
        assert!(parsed.gripper_protection_verified);
        assert_eq!(parsed.samples_recorded, trial.samples_recorded);
        assert!(parsed.samples_recorded >= 40);

        // Broadcast E-STOP cuts torque on all 6 servos and blocks subsequent motion until confirmed resume.
        assert!(ctrl.emergency_stop("unit_test_estop").unwrap());
        assert!(ctrl.is_estopped());
        assert!(matches!(
            ctrl.move_joints_deg(ControlSource::Mcp, [0.0; 6]),
            Err(So101LiveError::EStopped)
        ));
        assert!(ctrl.resume_from_estop(ControlSource::Mcp, false).is_err());
        let rearmed = ctrl.resume_from_estop(ControlSource::Mcp, true).unwrap();
        assert_eq!(rearmed.ramp_damped_to_active_jump_deg, 0.0);
        assert!(ctrl.is_armed());
    }
}
