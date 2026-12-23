//! Pure-Rust hardware calibration & DS28E07 module ID-blob toolkit for RealWorldClaw RWC-H1A.
//!
//! Directly addresses first-hour hardware bring-up without Python or heavy dependencies:
//! 1. **USB-TTL Port Discovery (`diff_serial_ports`)**: plug/unplug set-diff helper.
//! 2. **Feetech Motor Setup & Calibration (`setup_motor_ids`, `CalibProfile`, `check_eeprom_drift`)**:
//!    EEPROM unlock -> write ID/baud/offset -> lock sequence, gripper torque protection, JSON save/load,
//!    and startup EEPROM homing-offset drift detection over [`FeetechDriver`].
//! 3. **`NAU7802` 2-Point Loadcell Calibration (`solve_nau7802_two_point`)**:
//!    exact tare + reference-mass solver producing `load_offset` (`i32`) and `load_scale` (`f32`,
//!    `N / count`) matching `h-core/src/core.cpp:2093` (`fz = (raw - load_offset) * load_scale`),
//!    with saturation, inverted-polarity, and noise rejection.
//! 4. **`DS28E07` 1-Wire Module ID-Blob Generator & Verifier (`generate_id_blob`, `verify_id_blob`)**:
//!    exact 128-byte EEPROM image (`96 B` H-class identity `0x00..0x5F` + `32 B` calibration
//!    `0x60..0x7F`, both CRC-16/CCITT-FALSE protected) matching `rwc-proto::ident` and `h-core`.
//!
//! Strictly `#![forbid(unsafe_code)]`, zero `.unwrap()` / `panic!()` in production code.
//! **Host/virtual-bus tested only**: physical Feetech servos, NAU7802 loadcells, and DS28E07 chips
//! remain untested until bench hardware is connected.

use std::collections::BTreeSet;
use std::fmt;
use std::fs::{self, File};
use std::io::{self, Write};
use std::path::Path;

use rwc_proto::feetech::{
    decode_signed_mag, encode_signed_mag, reg, CENTER_STEPS, MAX_SERVO_ID, STEPS_PER_REV,
};
use rwc_proto::{
    build_eeprom_image, crc16_ccitt_false, find_by_identity, find_by_key, parse_calib,
    parse_record, CalibRecord, IdentityError, CALIB_LEN, EEPROM_IMAGE_LEN, RECORD_LEN,
};
use serde::{Deserialize, Serialize};

use crate::feetech_bus::{
    FeetechBus, FeetechBusError, FeetechDriver, ServoProfile, VirtualFeetechBus,
};

/// Standard gravity acceleration (`m/s^2`) used to convert calibration mass (g) into Newtons.
pub const STD_GRAVITY_M_S2: f64 = 9.80665;
/// Signed 24-bit NAU7802 saturation guard threshold (99% of `2^23 = 8_388_608`).
pub const NAU7802_SATURATION_LIMIT: i32 = 8_300_000;
/// Minimum required raw ADC span between zero load and reference mass to avoid noise-dominated gains.
pub const NAU7802_MIN_SPAN_COUNTS: f64 = 100.0;
/// Maximum allowed relative noise (`max(tare_std, ref_std) / span`) before rejecting calibration.
pub const NAU7802_MAX_REL_NOISE: f64 = 0.05;
/// Default safe P1 gripper runtime torque cap (`500` = 50.0% of stall torque, 0.1% units).
pub const DEFAULT_GRIPPER_TORQUE_PERMILLE: u16 = 500;
/// Default allowed EEPROM homing drift before requiring operator recalibration (steps).
pub const DEFAULT_MAX_DRIFT_STEPS: i32 = 16;

#[derive(Debug)]
pub enum CalibError {
    Bus(FeetechBusError),
    Io(io::Error),
    Codec(String),
    InvalidServoId(u8),
    ServoNotFound(u8),
    TargetIdCollision(u8),
    EmptySamples,
    InvalidMass(f64),
    SaturatedAdc(i32),
    InvertedLoadcell { delta_counts: f64 },
    InsufficientSpan { delta_counts: f64 },
    ExcessiveNoise { rel_noise: f64 },
    UnknownModule(String),
    InvalidBlobLength(usize),
    Identity(IdentityError),
    CalibCrcMismatch,
    UnknownManifestIdentity { vendor_id: u16, product_id: u16 },
}

impl fmt::Display for CalibError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Bus(e) => write!(f, "Feetech bus error: {e}"),
            Self::Io(e) => write!(f, "calibration I/O error: {e}"),
            Self::Codec(s) => write!(f, "calibration JSON error: {s}"),
            Self::InvalidServoId(id) => write!(f, "invalid servo ID {id} (expected 1..=253)"),
            Self::ServoNotFound(id) => write!(f, "servo ID {id} did not respond to PING"),
            Self::TargetIdCollision(id) => write!(
                f,
                "target servo ID {id} already responds on the bus; connect one servo at a time"
            ),
            Self::EmptySamples => write!(f, "NAU7802 sample slice must be non-empty"),
            Self::InvalidMass(g) => write!(f, "reference calibration mass must be > 0 g (got {g})"),
            Self::SaturatedAdc(v) => write!(
                f,
                "NAU7802 reading {v} is saturated (|raw| >= {NAU7802_SATURATION_LIMIT})"
            ),
            Self::InvertedLoadcell { delta_counts } => write!(
                f,
                "NAU7802 loadcell polarity is inverted (delta_counts={delta_counts:.1} <= 0); check S+/S- wiring"
            ),
            Self::InsufficientSpan { delta_counts } => write!(
                f,
                "NAU7802 ADC span too small ({delta_counts:.1} < {NAU7802_MIN_SPAN_COUNTS} counts)"
            ),
            Self::ExcessiveNoise { rel_noise } => write!(
                f,
                "NAU7802 readings too noisy (rel_noise={rel_noise:.4} > {NAU7802_MAX_REL_NOISE})"
            ),
            Self::UnknownModule(k) => write!(
                f,
                "unknown module '{k}' (expected one of: base-h1a, arm-h1a, head-h1a, hand-p1, hand-v1, tool-t1, tool-g1)"
            ),
            Self::InvalidBlobLength(n) => write!(
                f,
                "DS28E07 blob must be {RECORD_LEN} or {EEPROM_IMAGE_LEN} bytes (got {n})"
            ),
            Self::Identity(e) => write!(f, "DS28E07 identity error: {e}"),
            Self::CalibCrcMismatch => write!(f, "DS28E07 calibration block (0x60..0x7F) CRC-16 mismatch"),
            Self::UnknownManifestIdentity {
                vendor_id,
                product_id,
            } => write!(
                f,
                "DS28E07 identity VID=0x{vendor_id:04X} PID=0x{product_id:04X} digest not in verified manifest catalog"
            ),
        }
    }
}

impl std::error::Error for CalibError {}

impl From<FeetechBusError> for CalibError {
    fn from(e: FeetechBusError) -> Self {
        Self::Bus(e)
    }
}

impl From<io::Error> for CalibError {
    fn from(e: io::Error) -> Self {
        Self::Io(e)
    }
}

impl From<IdentityError> for CalibError {
    fn from(e: IdentityError) -> Self {
        Self::Identity(e)
    }
}

// ---------------------------------------------------------------------------
// 1. USB-TTL Serial Port Discovery (Plug / Unplug Set Diff)
// ---------------------------------------------------------------------------

/// Result of comparing serial device snapshots before and after plugging/unplugging a USB adapter.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PortDiff {
    pub added: Vec<String>,
    pub removed: Vec<String>,
}

impl PortDiff {
    /// Returns the uniquely added port if exactly one new serial device appeared.
    pub fn unique_added(&self) -> Option<&str> {
        if self.added.len() == 1 {
            self.added.first().map(String::as_str)
        } else {
            None
        }
    }

    /// Returns the uniquely removed port if exactly one serial device disappeared.
    pub fn unique_removed(&self) -> Option<&str> {
        if self.removed.len() == 1 {
            self.removed.first().map(String::as_str)
        } else {
            None
        }
    }
}

/// Pure-Rust set difference between two port lists (`before` vs `after`) for `--find-port`.
pub fn diff_serial_ports(before: &[String], after: &[String]) -> PortDiff {
    let bset: BTreeSet<&str> = before.iter().map(String::as_str).collect();
    let aset: BTreeSet<&str> = after.iter().map(String::as_str).collect();
    let added = aset
        .difference(&bset)
        .map(|s| (*s).to_owned())
        .collect::<Vec<_>>();
    let removed = bset
        .difference(&aset)
        .map(|s| (*s).to_owned())
        .collect::<Vec<_>>();
    PortDiff { added, removed }
}

// ---------------------------------------------------------------------------
// 2. Feetech Motor ID Setup, Joint Calibration Profile & EEPROM Drift Check
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct MotorAssignmentOutcome {
    pub from_id: u8,
    pub to_id: u8,
    pub baud_code: u8,
    pub verified: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct MotorSetupReport {
    pub assignments: Vec<MotorAssignmentOutcome>,
    pub all_verified: bool,
}

/// Assign sequential servo IDs and baud-rate divider code over [`FeetechDriver`] using the proper
/// EEPROM unlock (`LOCK=0`) -> write `ID` & `BAUD_RATE` -> lock (`LOCK=1`) -> `PING` verify sequence.
pub fn setup_motor_ids<B: FeetechBus>(
    drv: &mut FeetechDriver<B>,
    assignments: &[(u8, u8)],
    baud_code: u8,
) -> Result<MotorSetupReport, CalibError> {
    let mut outcomes = Vec::with_capacity(assignments.len());
    for &(from_id, to_id) in assignments {
        if from_id == 0 || from_id > MAX_SERVO_ID {
            return Err(CalibError::InvalidServoId(from_id));
        }
        if to_id == 0 || to_id > MAX_SERVO_ID {
            return Err(CalibError::InvalidServoId(to_id));
        }
        if !drv.ping(from_id)? {
            return Err(CalibError::ServoNotFound(from_id));
        }
        if to_id != from_id && drv.ping(to_id)? {
            return Err(CalibError::TargetIdCollision(to_id));
        }
        // Disable torque and unlock EEPROM before mutating persistent registers.
        drv.set_torque(from_id, false)?;
        drv.write_regs(from_id, reg::LOCK, &[0])?;
        drv.write_regs(from_id, reg::BAUD_RATE, &[baud_code])?;
        if to_id != from_id {
            drv.write_regs(from_id, reg::ID, &[to_id])?;
        }
        drv.write_regs(to_id, reg::LOCK, &[1])?;
        let verified = drv.ping(to_id)?;
        outcomes.push(MotorAssignmentOutcome {
            from_id,
            to_id,
            baud_code,
            verified,
        });
    }
    let all_verified = outcomes.iter().all(|o| o.verified);
    Ok(MotorSetupReport {
        assignments: outcomes,
        all_verified,
    })
}

/// Apply conservative stall-burnout torque limit (`0x10` EEPROM `MAX_TORQUE` and `0x30` SRAM
/// `TORQUE_LIMIT`, in `0.1%` units e.g. `500` = 50%) to a gripper servo.
pub fn apply_gripper_torque_protection<B: FeetechBus>(
    drv: &mut FeetechDriver<B>,
    gripper_id: u8,
    max_torque_permille: u16,
) -> Result<(), CalibError> {
    let clamped = max_torque_permille.clamp(50, 1000);
    drv.write_regs(gripper_id, reg::LOCK, &[0])?;
    drv.write_regs(gripper_id, reg::MAX_TORQUE, &clamped.to_le_bytes())?;
    drv.write_regs(gripper_id, reg::LOCK, &[1])?;
    drv.write_regs(gripper_id, reg::TORQUE_LIMIT, &clamped.to_le_bytes())?;
    Ok(())
}

/// Calibration parameters for one Feetech STS joint.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct JointCalib {
    pub id: u8,
    pub name: String,
    pub zero_tick: i32,
    pub min_tick: i32,
    pub max_tick: i32,
    pub sign: i8,
    /// Raw Feetech sign-magnitude bit-11 value written to EEPROM `reg::OFFSET` (`0x1F`).
    pub homing_offset_raw: u16,
    /// Decoded signed homing offset in encoder steps.
    pub homing_offset_steps: i32,
}

/// Versioned JSON calibration profile covering joint homing/range limits and optional NAU7802 loadcell.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CalibProfile {
    pub schema_version: u32,
    pub profile_name: String,
    pub simulation: bool,
    pub joints: Vec<JointCalib>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub loadcell: Option<Nau7802Calibration>,
}

impl CalibProfile {
    /// Atomically write this profile as pretty JSON (`tmp -> sync_all -> rename`).
    pub fn save_json(&self, path: impl AsRef<Path>) -> Result<(), CalibError> {
        let dest = path.as_ref();
        if let Some(parent) = dest.parent().filter(|p| !p.as_os_str().is_empty()) {
            fs::create_dir_all(parent)?;
        }
        let tmp_name = format!(
            ".{}.tmp.{}",
            dest.file_name().and_then(|n| n.to_str()).unwrap_or("calib"),
            std::process::id()
        );
        let tmp_path = dest.with_file_name(tmp_name);
        let mut bytes =
            serde_json::to_vec_pretty(self).map_err(|e| CalibError::Codec(e.to_string()))?;
        bytes.push(b'\n');
        {
            let mut f = File::create(&tmp_path)?;
            f.write_all(&bytes)?;
            f.sync_all()?;
        }
        fs::rename(&tmp_path, dest)?;
        Ok(())
    }

    pub fn load_json(path: impl AsRef<Path>) -> Result<Self, CalibError> {
        let raw = fs::read_to_string(path)?;
        serde_json::from_str(&raw).map_err(|e| CalibError::Codec(e.to_string()))
    }
}

/// Compute Feetech bit-11 sign-magnitude homing offset (`0x1F`) shifting `measured_zero_tick`
/// toward `CENTER_STEPS (2048)`.
pub fn compute_homing_offset(measured_zero_tick: i32) -> (i32, u16) {
    let delta =
        (measured_zero_tick - CENTER_STEPS).clamp(-(STEPS_PER_REV / 2 - 1), STEPS_PER_REV / 2 - 1);
    (delta, encode_signed_mag(delta, 11))
}

/// Calibrate joints on `drv` given `(id, name, sign, min_tick, max_tick)` sweeps, writing EEPROM
/// `reg::OFFSET` (`0x1F`) and returning a verified [`CalibProfile`].
pub fn calibrate_joints_on_bus<B: FeetechBus>(
    drv: &mut FeetechDriver<B>,
    profile_name: &str,
    joint_sweeps: &[(u8, &str, i8, i32, i32)],
) -> Result<CalibProfile, CalibError> {
    let mut joints = Vec::with_capacity(joint_sweeps.len());
    for &(id, name, sign, min_tick, max_tick) in joint_sweeps {
        if !drv.ping(id)? {
            return Err(CalibError::ServoNotFound(id));
        }
        drv.set_torque(id, false)?;
        let (lo, hi) = if min_tick <= max_tick {
            (min_tick.clamp(0, 4095), max_tick.clamp(0, 4095))
        } else {
            (max_tick.clamp(0, 4095), min_tick.clamp(0, 4095))
        };
        let zero_tick = (lo + hi) / 2;
        let (offset_steps, offset_raw) = compute_homing_offset(zero_tick);

        drv.write_regs(id, reg::LOCK, &[0])?;
        drv.write_regs(id, reg::MIN_ANGLE, &(lo as u16).to_le_bytes())?;
        drv.write_regs(id, reg::MAX_ANGLE, &(hi as u16).to_le_bytes())?;
        drv.write_regs(id, reg::OFFSET, &offset_raw.to_le_bytes())?;
        drv.write_regs(id, reg::LOCK, &[1])?;

        joints.push(JointCalib {
            id,
            name: name.to_owned(),
            zero_tick,
            min_tick: lo,
            max_tick: hi,
            sign: if sign < 0 { -1 } else { 1 },
            homing_offset_raw: offset_raw,
            homing_offset_steps: offset_steps,
        });
    }
    Ok(CalibProfile {
        schema_version: 1,
        profile_name: profile_name.to_owned(),
        simulation: drv.bus().is_simulation(),
        joints,
        loadcell: None,
    })
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct JointDriftEntry {
    pub id: u8,
    pub name: String,
    pub expected_offset_steps: i32,
    pub actual_offset_steps: i32,
    pub drift_steps: i32,
    pub drifted: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DriftCheckReport {
    pub max_allowed_drift_steps: i32,
    pub any_drifted: bool,
    pub joints: Vec<JointDriftEntry>,
}

/// Compare each servo's live EEPROM `reg::OFFSET` (`0x1F`) against `profile`, flagging any drift
/// exceeding `max_drift_steps`.
pub fn check_eeprom_drift<B: FeetechBus>(
    drv: &mut FeetechDriver<B>,
    profile: &CalibProfile,
    max_drift_steps: i32,
) -> Result<DriftCheckReport, CalibError> {
    let mut entries = Vec::with_capacity(profile.joints.len());
    let mut any_drifted = false;
    for j in &profile.joints {
        let bytes = drv.read_regs(j.id, reg::OFFSET, 2)?;
        let raw = u16::from_le_bytes([bytes[0], bytes[1]]);
        let actual_steps = decode_signed_mag(raw, 11);
        let drift_steps = (actual_steps - j.homing_offset_steps).abs();
        let drifted = drift_steps > max_drift_steps.max(0);
        if drifted {
            any_drifted = true;
        }
        entries.push(JointDriftEntry {
            id: j.id,
            name: j.name.clone(),
            expected_offset_steps: j.homing_offset_steps,
            actual_offset_steps: actual_steps,
            drift_steps,
            drifted,
        });
    }
    Ok(DriftCheckReport {
        max_allowed_drift_steps: max_drift_steps.max(0),
        any_drifted,
        joints: entries,
    })
}

// ---------------------------------------------------------------------------
// 3. NAU7802 2-Point Loadcell Calibration Solver (1:1 h-core core.cpp:2093)
// ---------------------------------------------------------------------------

/// Solved NAU7802 24-bit ADC loadcell parameters matching `h-core/src/core.hpp:Calib`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Nau7802Calibration {
    pub zero_offset: i32,
    pub counts_per_newton: f64,
    /// Exact `N / count` factor written to `DS28E07` offset `0x60` (`CalibRecord.load_scale`).
    pub load_scale_n_per_count: f32,
    pub ref_mass_g: f64,
    pub ref_force_n: f64,
    pub tare_std_counts: f64,
    pub ref_std_counts: f64,
    pub residual_error_n: f64,
}

impl Nau7802Calibration {
    /// Evaluate force in Newtons using the exact `h-core/src/core.cpp:2093` formula.
    pub fn force_newtons(&self, raw_adc: i32) -> f32 {
        let fz = (raw_adc.saturating_sub(self.zero_offset)) as f32 * self.load_scale_n_per_count;
        if fz > 0.0 {
            fz
        } else {
            0.0
        }
    }

    /// Build a byte-exact `rwc_proto::CalibRecord` ready for `DS28E07` EEPROM encoding (`0x60..0x7F`).
    pub fn to_calib_record(&self, zeros: [i16; 5], grip_torque_cap: u16) -> CalibRecord {
        CalibRecord {
            load_scale: self.load_scale_n_per_count,
            load_offset: self.zero_offset,
            zeros,
            grip_torque_cap,
        }
    }
}

fn mean_and_std_i32(samples: &[i32]) -> Result<(f64, f64), CalibError> {
    if samples.is_empty() {
        return Err(CalibError::EmptySamples);
    }
    for &s in samples {
        if s.abs() >= NAU7802_SATURATION_LIMIT {
            return Err(CalibError::SaturatedAdc(s));
        }
    }
    let n = samples.len() as f64;
    let mean = samples.iter().map(|&v| f64::from(v)).sum::<f64>() / n;
    let var = samples
        .iter()
        .map(|&v| (f64::from(v) - mean).powi(2))
        .sum::<f64>()
        / n;
    Ok((mean, var.max(0.0).sqrt()))
}

/// Solve exact 2-point linear calibration (`tare` at `0 g` + `ref_mass_g` known mass) for `NAU7802`.
/// Rejects saturated 24-bit readings, inverted bridge polarity, tiny spans, and excessive noise.
pub fn solve_nau7802_two_point(
    tare_samples: &[i32],
    ref_samples: &[i32],
    ref_mass_g: f64,
    verify_point: Option<(&[i32], f64)>,
) -> Result<Nau7802Calibration, CalibError> {
    if !ref_mass_g.is_finite() || ref_mass_g <= 0.0 {
        return Err(CalibError::InvalidMass(ref_mass_g));
    }
    let (tare_mean, tare_std) = mean_and_std_i32(tare_samples)?;
    let (ref_mean, ref_std) = mean_and_std_i32(ref_samples)?;

    let delta = ref_mean - tare_mean;
    if delta <= 0.0 {
        return Err(CalibError::InvertedLoadcell {
            delta_counts: delta,
        });
    }
    if delta < NAU7802_MIN_SPAN_COUNTS {
        return Err(CalibError::InsufficientSpan {
            delta_counts: delta,
        });
    }
    let rel_noise = tare_std.max(ref_std) / delta;
    if rel_noise > NAU7802_MAX_REL_NOISE {
        return Err(CalibError::ExcessiveNoise { rel_noise });
    }

    let ref_force_n = (ref_mass_g / 1000.0) * STD_GRAVITY_M_S2;
    let counts_per_newton = delta / ref_force_n;
    let load_scale = (ref_force_n / delta) as f32;
    let zero_offset = tare_mean.round() as i32;

    let residual_error_n = if let Some((v_samples, v_mass_g)) = verify_point {
        let (v_mean, _) = mean_and_std_i32(v_samples)?;
        let expected_n = (v_mass_g / 1000.0) * STD_GRAVITY_M_S2;
        let predicted_n = (v_mean - f64::from(zero_offset)) * f64::from(load_scale);
        (predicted_n - expected_n).abs()
    } else {
        let max_tare_err = tare_samples
            .iter()
            .map(|&s| ((f64::from(s) - f64::from(zero_offset)) * f64::from(load_scale)).abs())
            .fold(0.0_f64, f64::max);
        let max_ref_err = ref_samples
            .iter()
            .map(|&s| {
                (((f64::from(s) - f64::from(zero_offset)) * f64::from(load_scale)) - ref_force_n)
                    .abs()
            })
            .fold(0.0_f64, f64::max);
        max_tare_err.max(max_ref_err)
    };

    Ok(Nau7802Calibration {
        zero_offset,
        counts_per_newton,
        load_scale_n_per_count: load_scale,
        ref_mass_g,
        ref_force_n,
        tare_std_counts: tare_std,
        ref_std_counts: ref_std,
        residual_error_n,
    })
}

// ---------------------------------------------------------------------------
// 4. DS28E07 1-Wire 128-Byte Module ID-Blob Generator & Round-Trip Verifier
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct VerifiedIdBlob {
    pub module_key: String,
    pub model: String,
    pub vendor_id: u16,
    pub product_id_hex: String,
    pub serial: u32,
    pub manifest_digest_hex: String,
    pub identity_crc16_hex: String,
    pub calib_present: bool,
    pub calib_crc16_hex: Option<String>,
    pub load_offset: Option<i32>,
    pub grip_torque_cap: Option<u16>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct GeneratedIdBlob {
    pub module_key: String,
    pub model: String,
    pub vendor_id: u16,
    pub product_id_hex: String,
    pub serial: u32,
    pub manifest_digest_hex: String,
    pub image_len: usize,
    pub identity_len: usize,
    pub calib_len: usize,
    pub identity_crc16_hex: String,
    pub calib_crc16_hex: Option<String>,
    pub calib_valid: bool,
    pub image_hex: String,
    pub roundtrip_verified: bool,
}

fn encode_hex_lower(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0x0F) as usize] as char);
    }
    out
}

/// Generate a byte-exact 128-byte DS28E07 EEPROM image (`96 B` identity + `32 B` calibration)
/// for any verified RWC-H1A module key and immediately round-trip verify it against `rwc-proto`.
pub fn generate_id_blob(
    module_key: &str,
    serial: u32,
    calib: Option<&CalibRecord>,
) -> Result<GeneratedIdBlob, CalibError> {
    let spec =
        find_by_key(module_key).ok_or_else(|| CalibError::UnknownModule(module_key.to_owned()))?;
    let image = build_eeprom_image(spec, serial, calib);
    let verified = verify_id_blob(&image)?;
    if verified.module_key != spec.key {
        return Err(CalibError::UnknownModule(verified.module_key));
    }
    let calib_valid = calib.is_some() && verified.calib_present;
    Ok(GeneratedIdBlob {
        module_key: spec.key.to_owned(),
        model: spec.model.to_owned(),
        vendor_id: spec.vendor_id,
        product_id_hex: format!("0x{:04X}", spec.product_id),
        serial,
        manifest_digest_hex: encode_hex_lower(&spec.digest),
        image_len: EEPROM_IMAGE_LEN,
        identity_len: RECORD_LEN,
        calib_len: CALIB_LEN,
        identity_crc16_hex: verified.identity_crc16_hex,
        calib_crc16_hex: verified.calib_crc16_hex,
        calib_valid,
        image_hex: encode_hex_lower(&image),
        roundtrip_verified: true,
    })
}

/// Parse and verify a 96-byte or 128-byte DS28E07 EEPROM blob matching `h-core/src/core.cpp`.
pub fn verify_id_blob(bytes: &[u8]) -> Result<VerifiedIdBlob, CalibError> {
    if bytes.len() != RECORD_LEN && bytes.len() != EEPROM_IMAGE_LEN {
        return Err(CalibError::InvalidBlobLength(bytes.len()));
    }
    let id_rec = parse_record(&bytes[..RECORD_LEN])?;
    let spec = find_by_identity(id_rec.vendor_id, id_rec.product_id, &id_rec.manifest_digest)
        .ok_or(CalibError::UnknownManifestIdentity {
            vendor_id: id_rec.vendor_id,
            product_id: id_rec.product_id,
        })?;
    let id_crc = crc16_ccitt_false(&bytes[..0x5E]);

    let (calib_present, calib_crc16_hex, load_offset, grip_torque_cap) =
        if bytes.len() == EEPROM_IMAGE_LEN {
            let cal_slice = &bytes[RECORD_LEN..EEPROM_IMAGE_LEN];
            let all_zero = cal_slice.iter().all(|&b| b == 0);
            if all_zero {
                (false, None, None, None)
            } else if let Some(cal) = parse_calib(cal_slice) {
                let ccrc = crc16_ccitt_false(&cal_slice[..0x1E]);
                (
                    true,
                    Some(format!("0x{ccrc:04X}")),
                    Some(cal.load_offset),
                    Some(cal.grip_torque_cap),
                )
            } else {
                return Err(CalibError::CalibCrcMismatch);
            }
        } else {
            (false, None, None, None)
        };

    Ok(VerifiedIdBlob {
        module_key: spec.key.to_owned(),
        model: id_rec.model,
        vendor_id: id_rec.vendor_id,
        product_id_hex: format!("0x{:04X}", id_rec.product_id),
        serial: id_rec.serial,
        manifest_digest_hex: encode_hex_lower(&id_rec.manifest_digest),
        identity_crc16_hex: format!("0x{id_crc:04X}"),
        calib_present,
        calib_crc16_hex,
        load_offset,
        grip_torque_cap,
    })
}

// ---------------------------------------------------------------------------
// 5. Deterministic Zero-Hardware Calibration Bench (`--sim-calibrate-bench`)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CalibBenchReport {
    pub mode: String,
    pub success: bool,
    pub port_diff_detected: Option<String>,
    pub motor_id_reassign_ok: bool,
    pub scanned_6dof_ids: Vec<u8>,
    pub calibrated_joints: usize,
    pub drift_clean_before_fault: bool,
    pub drift_detected_after_shift: bool,
    pub nau7802: Nau7802Calibration,
    pub nau7802_force_check_n: f32,
    pub nau7802_sanity_rejects_bad_inputs: bool,
    pub hand_p1_blob: GeneratedIdBlob,
    pub tool_g1_blob: GeneratedIdBlob,
}

/// Run the full zero-hardware calibration toolkit bench smoke:
/// port diff -> single-servo ID setup -> 6-DOF joint calibration + drift detection ->
/// NAU7802 2-point `0 g / 200 g` solver -> DS28E07 128 B ID-blob generate + roundtrip verify.
pub fn run_sim_calibrate_bench() -> Result<CalibBenchReport, CalibError> {
    // 1. Port discovery diff check.
    let before = vec!["/dev/cu.debug-console".to_owned()];
    let after = vec![
        "/dev/cu.debug-console".to_owned(),
        "/dev/cu.usbserial-ft232-01".to_owned(),
    ];
    let diff = diff_serial_ports(&before, &after);
    let port_diff_detected = diff.unique_added().map(str::to_owned);

    // 2. Single-servo factory ID reassignment (ID 1 -> ID 7) with EEPROM lock/unlock + PING verify.
    let mut single_drv =
        FeetechDriver::new(VirtualFeetechBus::new(ServoProfile::SingleBenchSts3250));
    let setup = setup_motor_ids(&mut single_drv, &[(1, 7)], 0)?;
    let motor_id_reassign_ok = setup.all_verified && single_drv.ping(7)? && !single_drv.ping(1)?;

    // 3. 6-DOF virtual arm scan, gripper torque protection, joint zero/range calibration, and drift check.
    let mut arm_drv = FeetechDriver::new(VirtualFeetechBus::new(ServoProfile::SixDofArm));
    let scanned_6dof_ids = arm_drv.scan(&[1, 2, 3, 4, 5, 6, 7, 8])?;
    apply_gripper_torque_protection(&mut arm_drv, 6, DEFAULT_GRIPPER_TORQUE_PERMILLE)?;
    let sweeps: [(u8, &str, i8, i32, i32); 6] = [
        (1, "shoulder_pitch", 1, 1400, 2700),
        (2, "shoulder_roll", 1, 1500, 2600),
        (3, "elbow_pitch", 1, 1450, 2650),
        (4, "wrist_pitch", 1, 1600, 2500),
        (5, "wrist_roll", 1, 1024, 3072),
        (6, "gripper_p1", 1, 1750, 2350),
    ];
    let profile = calibrate_joints_on_bus(&mut arm_drv, "h1a_right_arm_sim", &sweeps)?;
    let clean_drift = check_eeprom_drift(&mut arm_drv, &profile, DEFAULT_MAX_DRIFT_STEPS)?;
    let drift_clean_before_fault = !clean_drift.any_drifted;

    // Inject a 64-step EEPROM offset shift on joint 2 to prove drift detection catches it.
    let shifted_raw = encode_signed_mag(profile.joints[1].homing_offset_steps + 64, 11);
    arm_drv.write_regs(2, reg::LOCK, &[0])?;
    arm_drv.write_regs(2, reg::OFFSET, &shifted_raw.to_le_bytes())?;
    arm_drv.write_regs(2, reg::LOCK, &[1])?;
    let fault_drift = check_eeprom_drift(&mut arm_drv, &profile, DEFAULT_MAX_DRIFT_STEPS)?;
    let drift_detected_after_shift = fault_drift.any_drifted
        && fault_drift
            .joints
            .iter()
            .any(|j| j.id == 2 && j.drifted && j.drift_steps == 64);

    // 4. NAU7802 2-point loadcell calibration (0 g tare + 200 g = 1.96133 N, verified at 500 g).
    let tare = [12_400, 12_412, 12_395, 12_405, 12_408];
    // Synthetic ~40_000 counts/N -> 1.96133 N => +78_453 counts => ~90_857.
    let ref200 = [90_850, 90_862, 90_855, 90_860, 90_858];
    let ver500 = [208_532, 208_540, 208_535];
    let nau7802 = solve_nau7802_two_point(&tare, &ref200, 200.0, Some((&ver500, 500.0)))?;
    let nau7802_force_check_n = nau7802.force_newtons(90_857);
    let force_parity_ok = (f64::from(nau7802_force_check_n) - nau7802.ref_force_n).abs() < 1e-3;

    // Verify sanity guards reject saturated, inverted, and overly noisy inputs.
    let bad_sat = matches!(
        solve_nau7802_two_point(&[8_350_000], &[8_360_000], 200.0, None),
        Err(CalibError::SaturatedAdc(_))
    );
    let bad_inv = matches!(
        solve_nau7802_two_point(&[50_000], &[10_000], 200.0, None),
        Err(CalibError::InvertedLoadcell { .. })
    );
    let bad_noise = matches!(
        solve_nau7802_two_point(
            &[0, 5000, -5000, 5000],
            &[20_000, 25_000, 15_000],
            200.0,
            None
        ),
        Err(CalibError::ExcessiveNoise { .. })
    );
    let nau7802_sanity_rejects_bad_inputs = bad_sat && bad_inv && bad_noise;

    // 5. DS28E07 128-byte ID-blob generation + round-trip CRC verification for hand-p1 (with NAU7802 calib) & tool-g1.
    let p1_calib = nau7802.to_calib_record([2048; 5], 150);
    let hand_p1_blob = generate_id_blob("hand-p1", 1001, Some(&p1_calib))?;
    let tool_g1_blob = generate_id_blob("tool-g1", 2001, None)?;

    let success = port_diff_detected.as_deref() == Some("/dev/cu.usbserial-ft232-01")
        && motor_id_reassign_ok
        && scanned_6dof_ids == vec![1, 2, 3, 4, 5, 6]
        && profile.joints.len() == 6
        && drift_clean_before_fault
        && drift_detected_after_shift
        && force_parity_ok
        && nau7802_sanity_rejects_bad_inputs
        && hand_p1_blob.roundtrip_verified
        && hand_p1_blob.calib_valid
        && tool_g1_blob.roundtrip_verified;

    Ok(CalibBenchReport {
        mode: "virtual-feetech-bus + offline NAU7802/DS28E07 calibration bench (zero physical hardware)".to_owned(),
        success,
        port_diff_detected,
        motor_id_reassign_ok,
        scanned_6dof_ids,
        calibrated_joints: profile.joints.len(),
        drift_clean_before_fault,
        drift_detected_after_shift,
        nau7802,
        nau7802_force_check_n,
        nau7802_sanity_rejects_bad_inputs,
        hand_p1_blob,
        tool_g1_blob,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use rwc_proto::MODULES;

    #[test]
    fn port_diff_detects_added_and_removed_usb_adapters() {
        let a = vec!["/dev/cu.a".to_owned(), "/dev/cu.b".to_owned()];
        let b = vec![
            "/dev/cu.a".to_owned(),
            "/dev/cu.b".to_owned(),
            "/dev/cu.usbmodem1101".to_owned(),
        ];
        let plug = diff_serial_ports(&a, &b);
        assert_eq!(plug.unique_added(), Some("/dev/cu.usbmodem1101"));
        assert_eq!(plug.unique_removed(), None);

        let unplug = diff_serial_ports(&b, &a);
        assert_eq!(unplug.unique_removed(), Some("/dev/cu.usbmodem1101"));
        assert_eq!(unplug.unique_added(), None);
    }

    #[test]
    fn ds28e07_blobs_generate_and_roundtrip_verify_all_7_manifests() {
        let sample_cal = CalibRecord {
            load_scale: 2.5e-5,
            load_offset: 12_345,
            zeros: [2048, 2052, 2044, 2048, 2048],
            grip_torque_cap: 150,
        };
        for spec in MODULES {
            let cal_opt = if spec.key == "hand-p1" {
                Some(&sample_cal)
            } else {
                None
            };
            let gen = generate_id_blob(spec.key, 42, cal_opt).unwrap();
            assert_eq!(gen.module_key, spec.key);
            assert_eq!(gen.image_len, 128);
            assert_eq!(gen.image_hex.len(), 256);
            assert!(gen.roundtrip_verified);
            assert_eq!(gen.calib_valid, cal_opt.is_some());

            // Corrupt 1 byte of the raw 128-byte image -> must reject CRC.
            let mut raw = build_eeprom_image(spec, 42, cal_opt);
            raw[10] ^= 0x01;
            assert!(matches!(
                verify_id_blob(&raw),
                Err(CalibError::Identity(IdentityError::BadCrc))
            ));
        }
    }

    #[test]
    fn calib_profile_atomic_save_and_load_roundtrip() {
        let rep = run_sim_calibrate_bench().unwrap();
        assert!(rep.success, "calibrate bench failed: {rep:?}");
        assert!(rep.motor_id_reassign_ok);
        assert!(rep.drift_clean_before_fault);
        assert!(rep.drift_detected_after_shift);
        assert!(rep.nau7802_sanity_rejects_bad_inputs);
        assert!(rep.nau7802.residual_error_n < 0.01);

        let profile = CalibProfile {
            schema_version: 1,
            profile_name: "unit_test".to_owned(),
            simulation: true,
            joints: vec![JointCalib {
                id: 1,
                name: "s1".to_owned(),
                zero_tick: 2048,
                min_tick: 1400,
                max_tick: 2700,
                sign: 1,
                homing_offset_raw: 0,
                homing_offset_steps: 0,
            }],
            loadcell: Some(rep.nau7802),
        };
        let path = std::env::temp_dir().join(format!("rwc-calib-test-{}.json", std::process::id()));
        let _ = fs::remove_file(&path);
        profile.save_json(&path).unwrap();
        let loaded = CalibProfile::load_json(&path).unwrap();
        assert_eq!(loaded.profile_name, "unit_test");
        assert_eq!(loaded.joints.len(), 1);
        assert!(loaded.loadcell.is_some());
        let _ = fs::remove_file(&path);
    }
}
