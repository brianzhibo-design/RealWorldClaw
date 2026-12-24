//! End-to-end `SO-101` 6-DOF Feetech `STS3215` desk-arm LeRobot v3.0 exporter, OpenPI `6-D`
//! `msgpack_numpy` encoder, and offline `--sim-so101-bench` verifier.
//!
//! Strictly `#![forbid(unsafe_code)]`, zero `.unwrap()` / `panic!()` in production code.
//! **Host / virtual-bus verified only**: physical SO-101 desk-arm hardware has not been field-tested yet.

#![forbid(unsafe_code)]

use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};

use rwc_core::{
    apply_so101_gripper_protection, build_so101_joint_states_json, calibrate_joints_on_bus,
    check_eeprom_drift, clamp_so101_q, setup_motor_ids, so101_within_limits,
    write_so101_mcap_sample, ControlLease, ControlSource, FeetechBus, FeetechDriver, LeaseError,
    RobotProfile, SafetyRamp, SafetyRampState, ServoProfile, VirtualFeetechBus,
    DEFAULT_MAX_DRIFT_STEPS, SO101_BAUD, SO101_DEFAULT_SWEEPS, SO101_DOF, SO101_FEATURE_NAMES,
    SO101_GRIPPER_ID, SO101_JOINT_NAMES, SO101_SERVO_IDS,
};
use rwc_proto::feetech::{deg_to_steps, BROADCAST_ID, CENTER_STEPS, MODEL_STS3215};
use rwc_proto::mpack::{self, decode_ndarray_f32, encode_ndarray_f32, MpVal};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::lerobot::{
    LeRobotError, VectorStatsAcc, LEROBOT_CHUNKS_SIZE, LEROBOT_DATA_FILES_SIZE_MB,
    LEROBOT_V3_VERSION, LEROBOT_VIDEO_FILES_SIZE_MB,
};

static SO101_TMP_COUNTER: AtomicU64 = AtomicU64::new(0);

/// Summary returned by [`export_so101_lerobot_v3`].
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct So101LeRobotExportSummary {
    pub codebase_version: String,
    pub robot_type: String,
    pub obs_dim: usize,
    pub action_dim: usize,
    pub total_frames: usize,
    pub fps: u32,
    pub data_file_bytes: u64,
    pub info_json_valid: bool,
    pub stats_json_valid: bool,
}

/// Export a 6-DOF SO-101 trajectory into consolidated LeRobot `v3.0` layout (`robot_type: "so101_follower"`).
pub fn export_so101_lerobot_v3(
    out_dir: &Path,
    states_deg: &[[f64; SO101_DOF]],
    actions_deg: &[[f64; SO101_DOF]],
    fps: u32,
) -> Result<So101LeRobotExportSummary, LeRobotError> {
    if states_deg.is_empty() || states_deg.len() != actions_deg.len() {
        return Err(LeRobotError::Rollout(
            "SO-101 LeRobot export requires equal non-empty state and action slices".to_owned(),
        ));
    }
    let fps_eff = fps.clamp(1, 200);
    let data_dir = out_dir.join("data").join("chunk-000");
    let ep_dir = out_dir.join("meta").join("episodes").join("chunk-000");
    let meta_dir = out_dir.join("meta");
    fs::create_dir_all(&data_dir)?;
    fs::create_dir_all(&ep_dir)?;

    let mut obs_stats = VectorStatsAcc::new(SO101_DOF);
    let mut act_stats = VectorStatsAcc::new(SO101_DOF);
    let data_path = data_dir.join("file-000.jsonl");
    {
        let mut w = BufWriter::new(File::create(&data_path)?);
        let n = states_deg.len();
        for (idx, (obs, act)) in states_deg.iter().zip(actions_deg.iter()).enumerate() {
            obs_stats.push(obs);
            act_stats.push(act);
            let row = json!({
                "observation.state": obs,
                "action": act,
                "timestamp": (idx as f64) / f64::from(fps_eff),
                "frame_index": idx as u64,
                "episode_index": 0u64,
                "index": idx as u64,
                "task_index": 0u64,
                "next.done": idx + 1 == n,
            });
            serde_json::to_writer(&mut w, &row).map_err(|e| LeRobotError::Codec(e.to_string()))?;
            w.write_all(b"\n")?;
        }
        w.flush()?;
    }

    let tasks_line = json!({
        "task_index": 0u64,
        "task": "so101_virtual_bench_reach_and_grip"
    });
    fs::write(meta_dir.join("tasks.jsonl"), format!("{tasks_line}\n"))?;

    let ep_line = json!({
        "episode_index": 0u64,
        "tasks": ["so101_virtual_bench_reach_and_grip"],
        "length": states_deg.len() as u64,
        "data/chunk_index": 0u64,
        "data/file_index": 0u64,
        "dataset_from_index": 0u64,
        "dataset_to_index": states_deg.len() as u64,
    });
    fs::write(ep_dir.join("file-000.jsonl"), format!("{ep_line}\n"))?;

    let stats_val = json!({
        "observation.state": obs_stats.finish(),
        "action": act_stats.finish(),
    });
    let stats_raw =
        serde_json::to_string_pretty(&stats_val).map_err(|e| LeRobotError::Codec(e.to_string()))?;
    fs::write(meta_dir.join("stats.json"), format!("{stats_raw}\n"))?;

    let info_val = json!({
        "codebase_version": LEROBOT_V3_VERSION,
        "robot_type": RobotProfile::So101.lerobot_robot_type(),
        "total_episodes": 1u64,
        "total_frames": states_deg.len() as u64,
        "total_tasks": 1u64,
        "chunks_size": LEROBOT_CHUNKS_SIZE,
        "data_files_size_in_mb": LEROBOT_DATA_FILES_SIZE_MB,
        "video_files_size_in_mb": LEROBOT_VIDEO_FILES_SIZE_MB,
        "fps": fps_eff,
        "splits": { "train": "0:1" },
        "data_path": "data/chunk-{chunk_index:03d}/file-{file_index:03d}.jsonl",
        "features": {
            "observation.state": {
                "dtype": "float64",
                "shape": [SO101_DOF],
                "names": SO101_FEATURE_NAMES,
            },
            "action": {
                "dtype": "float64",
                "shape": [SO101_DOF],
                "names": SO101_FEATURE_NAMES,
            }
        }
    });
    let info_raw =
        serde_json::to_string_pretty(&info_val).map_err(|e| LeRobotError::Codec(e.to_string()))?;
    fs::write(meta_dir.join("info.json"), format!("{info_raw}\n"))?;

    let data_file_bytes = fs::metadata(&data_path)?.len();
    let info_parsed: Value = serde_json::from_str(&fs::read_to_string(meta_dir.join("info.json"))?)
        .map_err(|e| LeRobotError::Codec(e.to_string()))?;
    let stats_parsed: Value =
        serde_json::from_str(&fs::read_to_string(meta_dir.join("stats.json"))?)
            .map_err(|e| LeRobotError::Codec(e.to_string()))?;

    let info_json_valid = info_parsed["codebase_version"] == LEROBOT_V3_VERSION
        && info_parsed["robot_type"] == "so101_follower"
        && info_parsed["features"]["observation.state"]["shape"] == json!([SO101_DOF])
        && info_parsed["features"]["action"]["shape"] == json!([SO101_DOF]);
    let stats_json_valid = stats_parsed["observation.state"]["count"]
        == json!([states_deg.len() as u64])
        && stats_parsed["action"]["count"] == json!([states_deg.len() as u64]);

    Ok(So101LeRobotExportSummary {
        codebase_version: LEROBOT_V3_VERSION.to_owned(),
        robot_type: RobotProfile::So101.lerobot_robot_type().to_owned(),
        obs_dim: SO101_DOF,
        action_dim: SO101_DOF,
        total_frames: states_deg.len(),
        fps: fps_eff,
        data_file_bytes,
        info_json_valid,
        stats_json_valid,
    })
}

/// Encode a `6-D` SO-101 observation (`state` `[6]` `<f4` + `prompt`) in exact OpenPI
/// `msgpack_numpy` wire format and round-trip verify decoding.
pub fn encode_and_verify_so101_openpi_obs(
    state_deg: [f64; SO101_DOF],
    prompt: &str,
) -> Result<(usize, f64), String> {
    let f32_vals: Vec<f32> = state_deg.iter().map(|&v| v as f32).collect();
    let state_mp = encode_ndarray_f32(&f32_vals, &[SO101_DOF]).map_err(|e| e.to_string())?;
    let payload = MpVal::Map(vec![
        (MpVal::from("state"), state_mp),
        (MpVal::from("prompt"), MpVal::from(prompt)),
    ]);
    let bytes = mpack::pack(&payload).map_err(|e| e.to_string())?;
    let decoded = mpack::unpack_with_bin_keys(&bytes).map_err(|e| e.to_string())?;
    let state_val = decoded
        .get_str_or_bin("state")
        .ok_or_else(|| "missing 'state' in decoded OpenPI msgpack_numpy map".to_owned())?;
    let arr = decode_ndarray_f32(state_val).map_err(|e| e.to_string())?;
    if arr.shape != [SO101_DOF] || arr.data.len() != SO101_DOF {
        return Err(format!(
            "unexpected decoded OpenPI SO-101 shape {:?}",
            arr.shape
        ));
    }
    let max_err = state_deg
        .iter()
        .zip(arr.data.iter())
        .map(|(&a, &b)| (a - f64::from(b)).abs())
        .fold(0.0_f64, f64::max);
    Ok((bytes.len(), max_err))
}

/// Structured report returned by [`run_sim_so101_bench`] (`rwc-pilot --sim-so101-bench [--json]`).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct So101BenchReport {
    pub mode: String,
    pub profile: String,
    pub robot_type: String,
    pub baud: u32,
    pub dof: usize,
    pub joint_names: Vec<String>,
    pub success: bool,
    pub scanned_ids: Vec<u8>,
    pub all_sts3215: bool,
    pub id_setup_verified: bool,
    pub gripper_max_torque_limit: u16,
    pub gripper_protection_current: u16,
    pub gripper_torque_limit: u16,
    pub gripper_protection_verified: bool,
    pub calibrated_joints: usize,
    pub eeprom_drift_detected: bool,
    pub lease_split_brain_denied: bool,
    pub ramp_damped_to_active_jump_deg: f64,
    pub max_joint_moved_deg: f64,
    pub all_joints_within_limits: bool,
    pub lerobot_v3_ok: bool,
    pub lerobot_frames: usize,
    pub openpi_obs_bytes: usize,
    pub openpi_roundtrip_ok: bool,
    pub mcap_valid: bool,
    pub mcap_bytes: u64,
    pub mcap_messages: u64,
    pub foxglove_joint_names_matched: bool,
    pub estop_all_torque_disabled: bool,
    pub detail: String,
}

fn pad_6_to_10(q6: [f64; SO101_DOF]) -> [f64; 10] {
    [q6[0], q6[1], q6[2], q6[3], q6[4], q6[5], 0.0, 0.0, 0.0, 0.0]
}

/// Run the deterministic offline SO-101 6-DOF Feetech STS3215 bench verification:
/// virtual 6-servo bus -> ID setup -> gripper burnout protection (`500` / `250`) -> calibration &
/// drift check -> `ControlLease` + `SafetyRamp` zero-jump arm -> `SYNC_WRITE` trajectory ->
/// `6-D` LeRobot v3.0 export -> `6-D` OpenPI `msgpack_numpy` round-trip -> MCAP v0 CRC verify ->
/// broadcast `E-STOP` torque disable.
pub fn run_sim_so101_bench(hz: u32) -> So101BenchReport {
    let fail = |detail: String| {
        So101BenchReport {
        mode: "virtual-feetech SO-101 6-DOF STS3215 bench (host simulation; zero physical SO-101 hardware tested)".to_owned(),
        profile: RobotProfile::So101.as_str().to_owned(),
        robot_type: RobotProfile::So101.lerobot_robot_type().to_owned(),
        baud: SO101_BAUD,
        dof: SO101_DOF,
        joint_names: SO101_JOINT_NAMES.iter().map(|s| (*s).to_owned()).collect(),
        success: false,
        scanned_ids: Vec::new(),
        all_sts3215: false,
        id_setup_verified: false,
        gripper_max_torque_limit: 0,
        gripper_protection_current: 0,
        gripper_torque_limit: 0,
        gripper_protection_verified: false,
        calibrated_joints: 0,
        eeprom_drift_detected: true,
        lease_split_brain_denied: false,
        ramp_damped_to_active_jump_deg: 999.0,
        max_joint_moved_deg: 0.0,
        all_joints_within_limits: false,
        lerobot_v3_ok: false,
        lerobot_frames: 0,
        openpi_obs_bytes: 0,
        openpi_roundtrip_ok: false,
        mcap_valid: false,
        mcap_bytes: 0,
        mcap_messages: 0,
        foxglove_joint_names_matched: false,
        estop_all_torque_disabled: false,
        detail,
    }
    };

    // 1. Verify single-servo sequential ID assignment (factory ID 1 -> SO-101 gripper ID 6 @ 1 Mbps).
    let mut id_drv = FeetechDriver::new(VirtualFeetechBus::new(ServoProfile::SingleBenchSts3250));
    let id_setup_verified = match setup_motor_ids(&mut id_drv, &[(1, SO101_GRIPPER_ID)], 0) {
        Ok(rep) => rep.all_verified,
        Err(e) => return fail(format!("ID setup failed: {e}")),
    };

    // 2. Boot 6-servo virtual SO-101 STS3215 bus and scan IDs 1..=6.
    let mut drv = FeetechDriver::new(VirtualFeetechBus::new(ServoProfile::So101Follower));
    let scanned_ids = match drv.scan(&SO101_SERVO_IDS) {
        Ok(ids) => ids,
        Err(e) => return fail(format!("bus scan failed: {e}")),
    };
    let mut all_sts3215 = scanned_ids == SO101_SERVO_IDS;
    for &id in &SO101_SERVO_IDS {
        match drv.read_model(id) {
            Ok(model) if model == MODEL_STS3215 => {}
            Ok(_) => all_sts3215 = false,
            Err(e) => return fail(format!("read_model({id}) failed: {e}")),
        }
    }

    // 3. Apply and read back SO-101 gripper hardware protection (Max_Torque=500, Protection_Current=250).
    let grip_prot = match apply_so101_gripper_protection(&mut drv) {
        Ok(r) => r,
        Err(e) => return fail(format!("gripper protection failed: {e}")),
    };

    // 4. Calibrate all 6 joints and confirm 0 EEPROM drift.
    let calib = match calibrate_joints_on_bus(&mut drv, "so101_follower", &SO101_DEFAULT_SWEEPS) {
        Ok(c) => c,
        Err(e) => return fail(format!("calibration failed: {e}")),
    };
    let drift = match check_eeprom_drift(&mut drv, &calib, DEFAULT_MAX_DRIFT_STEPS) {
        Ok(d) => d,
        Err(e) => return fail(format!("EEPROM drift check failed: {e}")),
    };

    // 5. Read initial 6-DOF pose, enforce ControlLease exclusivity & SafetyRamp zero-jump arming.
    let mut q_init = [0.0; SO101_DOF];
    for (idx, &id) in SO101_SERVO_IDS.iter().enumerate() {
        match drv.read_telemetry(id) {
            Ok(t) => q_init[idx] = t.position_deg,
            Err(e) => return fail(format!("initial read_telemetry({id}) failed: {e}")),
        }
    }

    let mut lease = ControlLease::new();
    let lease_ok = lease.acquire(ControlSource::Policy, 100, 500).is_ok();
    let lease_split_brain_denied = lease_ok
        && matches!(
            lease.acquire(ControlSource::Mcp, 150, 500),
            Err(LeaseError::LeaseDenied {
                current_owner: ControlSource::Policy,
                ..
            })
        );

    let mut ramp = SafetyRamp::new();
    let padded_init = pad_6_to_10(q_init);
    let ramp_damped_to_active_jump_deg = if ramp
        .enter_damped_hold(Some(padded_init), 160, "so101_startup_damping")
        .is_ok()
    {
        match ramp.activate(Some(padded_init), 200) {
            Ok(synced) => synced
                .iter()
                .zip(padded_init.iter())
                .map(|(a, b)| (a - b).abs())
                .fold(0.0_f64, f64::max),
            Err(_) => 999.0,
        }
    } else {
        999.0
    };

    // 6. Enable torque on all 6 servos and execute a clamped SYNC_WRITE trajectory.
    for &id in &SO101_SERVO_IDS {
        if let Err(e) = drv.set_torque(id, true) {
            return fail(format!("set_torque({id}, true) failed: {e}"));
        }
    }
    let target_deg = clamp_so101_q([15.0, -20.0, 25.0, -10.0, 12.0, 40.0]);
    let mut sync_targets: Vec<(u8, u16, u16)> = Vec::with_capacity(SO101_DOF);
    for (idx, &id) in SO101_SERVO_IDS.iter().enumerate() {
        let steps = deg_to_steps(target_deg[idx], 1, CENTER_STEPS).clamp(0, 4095) as u16;
        sync_targets.push((id, steps, 900));
    }
    if let Err(e) = drv.sync_write_goals(&sync_targets) {
        return fail(format!("sync_write_goals failed: {e}"));
    }

    let fps = 20u32;
    let dt_s = 1.0 / f64::from(fps);
    let mut states_deg = Vec::with_capacity(20);
    let mut actions_deg = Vec::with_capacity(20);
    let mut all_joints_within_limits = true;
    for _ in 0..20 {
        drv.bus_mut().advance_sim(dt_s);
        let mut q = [0.0; SO101_DOF];
        for (idx, &id) in SO101_SERVO_IDS.iter().enumerate() {
            match drv.read_telemetry(id) {
                Ok(t) => q[idx] = t.position_deg,
                Err(e) => return fail(format!("step read_telemetry({id}) failed: {e}")),
            }
        }
        if !so101_within_limits(q, 0.5) {
            all_joints_within_limits = false;
        }
        states_deg.push(q);
        actions_deg.push(target_deg);
    }
    let final_q = states_deg.last().copied().unwrap_or(q_init);
    let max_joint_moved_deg = final_q
        .iter()
        .zip(q_init.iter())
        .map(|(a, b)| (a - b).abs())
        .fold(0.0_f64, f64::max);

    // 7. Export 6-D LeRobot v3.0 dataset and validate metadata, then delete temp directory.
    let uniq = SO101_TMP_COUNTER.fetch_add(1, Ordering::Relaxed);
    let tmp_root =
        std::env::temp_dir().join(format!("rwc_so101_bench_{}_{}", std::process::id(), uniq));
    let lr_dir = tmp_root.join("lerobot_v3");
    let lr_res = export_so101_lerobot_v3(&lr_dir, &states_deg, &actions_deg, fps);
    let (lerobot_v3_ok, lerobot_frames) = match lr_res {
        Ok(s) => (
            s.info_json_valid
                && s.stats_json_valid
                && s.obs_dim == SO101_DOF
                && s.data_file_bytes > 0,
            s.total_frames,
        ),
        Err(e) => {
            let _ = fs::remove_dir_all(&tmp_root);
            return fail(format!("SO-101 LeRobot v3.0 export failed: {e}"));
        }
    };

    // 8. Verify 6-D OpenPI msgpack_numpy observation encoding & round-trip.
    let (openpi_obs_bytes, openpi_roundtrip_ok) =
        match encode_and_verify_so101_openpi_obs(final_q, "pick object with so101") {
            Ok((n, max_err)) => (n, n > 0 && max_err < 1e-4),
            Err(e) => {
                let _ = fs::remove_dir_all(&tmp_root);
                return fail(format!("SO-101 OpenPI msgpack_numpy failed: {e}"));
            }
        };

    // 9. Write & CRC-32 verify SO-101 Foxglove MCAP v0 file + Foxglove JSON joint names.
    let mcap_path = tmp_root.join("so101_sample.mcap");
    let mcap_res = write_so101_mcap_sample(&mcap_path, &states_deg, hz.clamp(20, 200));
    let _ = fs::remove_dir_all(&tmp_root);
    let (mcap_valid, mcap_bytes, mcap_messages) = match mcap_res {
        Ok(rep) => (
            rep.validation.valid && rep.validation.monotonic_timestamps,
            rep.validation.file_bytes as u64,
            rep.validation.message_count,
        ),
        Err(e) => return fail(format!("SO-101 MCAP export failed: {e}")),
    };
    let fg_bytes = build_so101_joint_states_json(1_000_000, &final_q);
    let foxglove_joint_names_matched = serde_json::from_slice::<Value>(&fg_bytes)
        .ok()
        .and_then(|v| v.get("name").cloned())
        == Some(json!(SO101_JOINT_NAMES));

    // 10. E-STOP flush: revoke lease, ramp EmergencyStop, broadcast torque-off, confirm all 6 off.
    lease.estop_bypass_and_revoke();
    ramp.on_estop(1_000, "so101_bench_estop");
    if let Err(e) = drv.set_torque(BROADCAST_ID, false) {
        return fail(format!("broadcast E-STOP torque-off failed: {e}"));
    }
    let mut estop_all_torque_disabled =
        lease.owner() == ControlSource::None && ramp.state() == SafetyRampState::EmergencyStop;
    for &id in &SO101_SERVO_IDS {
        match drv.read_telemetry(id) {
            Ok(t) => {
                if t.torque_enabled {
                    estop_all_torque_disabled = false;
                }
            }
            Err(e) => return fail(format!("post-estop read_telemetry({id}) failed: {e}")),
        }
    }

    let success = all_sts3215
        && id_setup_verified
        && grip_prot.verified
        && calib.joints.len() == SO101_DOF
        && !drift.any_drifted
        && lease_split_brain_denied
        && ramp_damped_to_active_jump_deg <= 1e-12
        && max_joint_moved_deg >= 5.0
        && all_joints_within_limits
        && lerobot_v3_ok
        && openpi_roundtrip_ok
        && mcap_valid
        && foxglove_joint_names_matched
        && estop_all_torque_disabled;

    let detail = if success {
        "SO-101 6-DOF virtual STS3215 bench PASS: 6/6 IDs scanned, gripper Max_Torque=500 & Protection_Current=250 verified, 0-drift calibration, ControlLease + 0.000 deg DampedHold->Active sync, 6-D LeRobot v3.0 + OpenPI msgpack_numpy + MCAP v0 CRC + broadcast E-STOP OK".to_owned()
    } else {
        "one or more SO-101 virtual bench invariants failed".to_owned()
    };

    So101BenchReport {
        mode: "virtual-feetech SO-101 6-DOF STS3215 bench (host simulation; zero physical SO-101 hardware tested)".to_owned(),
        profile: RobotProfile::So101.as_str().to_owned(),
        robot_type: RobotProfile::So101.lerobot_robot_type().to_owned(),
        baud: SO101_BAUD,
        dof: SO101_DOF,
        joint_names: SO101_JOINT_NAMES.iter().map(|s| (*s).to_owned()).collect(),
        success,
        scanned_ids,
        all_sts3215,
        id_setup_verified,
        gripper_max_torque_limit: grip_prot.max_torque_limit,
        gripper_protection_current: grip_prot.protection_current,
        gripper_torque_limit: grip_prot.torque_limit,
        gripper_protection_verified: grip_prot.verified,
        calibrated_joints: calib.joints.len(),
        eeprom_drift_detected: drift.any_drifted,
        lease_split_brain_denied,
        ramp_damped_to_active_jump_deg,
        max_joint_moved_deg: (max_joint_moved_deg * 1000.0).round() / 1000.0,
        all_joints_within_limits,
        lerobot_v3_ok,
        lerobot_frames,
        openpi_obs_bytes,
        openpi_roundtrip_ok,
        mcap_valid,
        mcap_bytes,
        mcap_messages,
        foxglove_joint_names_matched,
        estop_all_torque_disabled,
        detail,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sim_so101_bench_passes_all_invariants() {
        let rep = run_sim_so101_bench(50);
        assert!(rep.success, "SO-101 bench failed: {rep:?}");
        assert_eq!(rep.profile, "so101");
        assert_eq!(rep.robot_type, "so101_follower");
        assert_eq!(rep.scanned_ids, vec![1, 2, 3, 4, 5, 6]);
        assert!(rep.all_sts3215);
        assert!(rep.id_setup_verified);
        assert_eq!(rep.gripper_max_torque_limit, 500);
        assert_eq!(rep.gripper_protection_current, 250);
        assert_eq!(rep.gripper_torque_limit, 500);
        assert!(rep.gripper_protection_verified);
        assert_eq!(rep.calibrated_joints, 6);
        assert!(!rep.eeprom_drift_detected);
        assert!(rep.lease_split_brain_denied);
        assert_eq!(rep.ramp_damped_to_active_jump_deg, 0.0);
        assert!(rep.max_joint_moved_deg >= 5.0);
        assert!(rep.all_joints_within_limits);
        assert!(rep.lerobot_v3_ok);
        assert_eq!(rep.lerobot_frames, 20);
        assert!(rep.openpi_roundtrip_ok);
        assert!(rep.mcap_valid);
        assert!(rep.foxglove_joint_names_matched);
        assert!(rep.estop_all_torque_disabled);
    }
}
