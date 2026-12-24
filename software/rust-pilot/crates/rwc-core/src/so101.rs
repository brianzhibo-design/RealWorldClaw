//! Native `SO-100` / `SO-101` 6-DOF Feetech `STS3215` desk-arm robot profile (`--profile so101`).
//!
//! Matches canonical Hugging Face LeRobot `so_follower.py` motor IDs (`1..=6`), joint names,
//! `1 Mbps` half-duplex Feetech bus, and hardware-level gripper burnout protection
//! (`Max_Torque_Limit = 500`, `Protection_Current = 250`, `Torque_Limit = 500`).
//!
//! Strictly `#![forbid(unsafe_code)]`, zero `.unwrap()` / `panic!()` in production code.
//! **Host / virtual-bus verified only**: physical SO-101 desk-arm hardware has not been field-tested yet.

#![forbid(unsafe_code)]

use std::path::Path;

use rwc_proto::feetech::reg;
use serde::{Deserialize, Serialize};
use serde_json::json;

use crate::calibrate::CalibError;
use crate::feetech_bus::{FeetechBus, FeetechDriver};
use crate::mcap::{
    validate_mcap_file, McapError, McapExportReport, McapWriter, FOXGLOVE_CHANNEL_SPECS,
};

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
            Self::So101 => "SO-101 6-DOF Feetech STS3215 Desk Arm",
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
}
