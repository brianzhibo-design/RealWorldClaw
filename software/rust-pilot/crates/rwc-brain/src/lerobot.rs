//! Pure-Rust Hugging Face **LeRobot v3.0 / v2.0** dataset exporter for RealWorldClaw RWC-H1A.
//!
//! Generates deterministic multi-episode host-simulated tabletop pick-and-place datasets:
//! - **v3.0 (default)**: consolidated `data/chunk-000/file-000.jsonl`, `meta/episodes/chunk-000/file-000.jsonl`
//!   (with `dataset_from_index`/`dataset_to_index`/`data/chunk_index`/`data/file_index`),
//!   `meta/tasks.jsonl`, `meta/stats.json`, `meta/info.json` (`codebase_version: "v3.0"`), and optional
//!   `SimCameraSource` JPEG frames under `frames/chunk-000/observation.images.head_rgb/episode_XXXXXX/`.
//! - **v2.0 (legacy compat)**: per-episode `data/chunk-000/episode_XXXXXX.jsonl` and `meta/episodes.jsonl`.
//!
//! Strictly `#![forbid(unsafe_code)]` with zero Arrow/C++ dependencies.
//! **Host simulation only**: zero physical RWC-H1A hardware has been built or tested.

use std::collections::BTreeMap;
use std::fmt;
use std::fs::{self, File};
use std::io::{self, BufWriter, Write};
use std::path::{Path, PathBuf};

use rwc_core::{
    ControlCommand, Controller, DemoPhase, FingertipKit, RobotSnapshot, SafetyLimits, SimTransport,
    DEFAULT_HZ, EPISODE_OFFSETS_MM, MAX_HZ, MIN_HZ,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::camera::{is_valid_jpeg, FrameSource, SimCameraSource, SIM_CAM_HEIGHT, SIM_CAM_WIDTH};

pub const LEROBOT_V2_VERSION: &str = "v2.0";
pub const LEROBOT_V3_VERSION: &str = "v3.0";
pub const LEROBOT_CODEBASE_VERSION: &str = LEROBOT_V3_VERSION;
pub const LEROBOT_ROBOT_TYPE: &str = "rwc_h1a";
pub const LEROBOT_CHUNKS_SIZE: usize = 1000;
pub const LEROBOT_DATA_FILES_SIZE_MB: u32 = 100;
pub const LEROBOT_VIDEO_FILES_SIZE_MB: u32 = 200;
pub const LEROBOT_IMAGE_KEY: &str = "observation.images.head_rgb";
pub const OBS_STATE_DIM: usize = 25;
pub const ACTION_DIM: usize = 17;

/// Target Hugging Face LeRobot dataset format version.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum LeRobotVersion {
    /// Legacy v2.0 layout (one file per episode + `meta/episodes.jsonl`).
    V2,
    /// Current v3.0 layout (consolidated chunked data + `meta/episodes/chunk-XXX/file-YYY.jsonl`).
    #[default]
    V3,
}

impl LeRobotVersion {
    pub const fn codebase_version(self) -> &'static str {
        match self {
            Self::V2 => LEROBOT_V2_VERSION,
            Self::V3 => LEROBOT_V3_VERSION,
        }
    }
}

pub const OBS_STATE_NAMES: [&str; OBS_STATE_DIM] = [
    "left_arm_s1_deg",
    "left_arm_s2_deg",
    "left_arm_s3_deg",
    "left_arm_s4_deg",
    "left_arm_s5_deg",
    "right_arm_s1_deg",
    "right_arm_s2_deg",
    "right_arm_s3_deg",
    "right_arm_s4_deg",
    "right_arm_s5_deg",
    "left_tcp_x_mm",
    "left_tcp_y_mm",
    "left_tcp_z_mm",
    "right_tcp_x_mm",
    "right_tcp_y_mm",
    "right_tcp_z_mm",
    "left_grip_width_mm",
    "left_grip_force_n",
    "right_grip_width_mm",
    "right_grip_force_n",
    "neck_yaw_deg",
    "neck_pitch_deg",
    "base_vx_mm_s",
    "base_vy_mm_s",
    "base_wz_deg_s",
];

pub const ACTION_NAMES: [&str; ACTION_DIM] = [
    "left_arm_target_s1_deg",
    "left_arm_target_s2_deg",
    "left_arm_target_s3_deg",
    "left_arm_target_s4_deg",
    "left_arm_target_s5_deg",
    "right_arm_target_s1_deg",
    "right_arm_target_s2_deg",
    "right_arm_target_s3_deg",
    "right_arm_target_s4_deg",
    "right_arm_target_s5_deg",
    "left_grip_cmd_width_mm",
    "right_grip_cmd_width_mm",
    "neck_target_yaw_deg",
    "neck_target_pitch_deg",
    "base_cmd_vx_mm_s",
    "base_cmd_vy_mm_s",
    "base_cmd_wz_deg_s",
];

#[derive(Debug, Clone)]
pub struct LeRobotExportConfig {
    pub out_dir: PathBuf,
    pub episodes: usize,
    pub fps: u32,
    pub sim_hz: u32,
    pub with_frames: bool,
    pub version: LeRobotVersion,
}

impl LeRobotExportConfig {
    pub fn new(out_dir: impl Into<PathBuf>) -> Self {
        Self {
            out_dir: out_dir.into(),
            episodes: 2,
            fps: 20,
            sim_hz: DEFAULT_HZ,
            with_frames: false,
            version: LeRobotVersion::V3,
        }
    }
}

#[derive(Debug)]
pub enum LeRobotError {
    Io(io::Error),
    Codec(String),
    Rollout(String),
}

impl fmt::Display for LeRobotError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(e) => write!(f, "LeRobot export I/O error: {e}"),
            Self::Codec(s) => write!(f, "LeRobot export serialization error: {s}"),
            Self::Rollout(s) => write!(f, "LeRobot rollout error: {s}"),
        }
    }
}

impl std::error::Error for LeRobotError {}

impl From<io::Error> for LeRobotError {
    fn from(value: io::Error) -> Self {
        Self::Io(value)
    }
}

/// Per-feature LeRobot v2 summary statistics (`min`, `max`, `mean`, `std`, `count`).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FeatureStats {
    pub min: Vec<f64>,
    pub max: Vec<f64>,
    pub mean: Vec<f64>,
    pub std: Vec<f64>,
    pub count: [u64; 1],
}

/// Numerically stable Welford online vector statistics accumulator (zero NaNs/Infs).
#[derive(Debug, Clone)]
pub struct VectorStatsAcc {
    dim: usize,
    count: u64,
    min: Vec<f64>,
    max: Vec<f64>,
    mean: Vec<f64>,
    m2: Vec<f64>,
}

impl VectorStatsAcc {
    pub fn new(dim: usize) -> Self {
        Self {
            dim,
            count: 0,
            min: vec![f64::INFINITY; dim],
            max: vec![f64::NEG_INFINITY; dim],
            mean: vec![0.0; dim],
            m2: vec![0.0; dim],
        }
    }

    pub fn push(&mut self, values: &[f64]) {
        debug_assert_eq!(values.len(), self.dim);
        self.count += 1;
        let n = self.count as f64;
        for (i, &raw) in values.iter().enumerate().take(self.dim) {
            let x = if raw.is_finite() { raw } else { 0.0 };
            if x < self.min[i] {
                self.min[i] = x;
            }
            if x > self.max[i] {
                self.max[i] = x;
            }
            let delta = x - self.mean[i];
            self.mean[i] += delta / n;
            let delta2 = x - self.mean[i];
            self.m2[i] += delta * delta2;
        }
    }

    pub fn finish(&self) -> FeatureStats {
        if self.count == 0 {
            return FeatureStats {
                min: vec![0.0; self.dim],
                max: vec![0.0; self.dim],
                mean: vec![0.0; self.dim],
                std: vec![0.0; self.dim],
                count: [0],
            };
        }
        let n = self.count as f64;
        let std = self
            .m2
            .iter()
            .map(|&s| (s / n).max(0.0).sqrt())
            .collect::<Vec<_>>();
        FeatureStats {
            min: self.min.clone(),
            max: self.max.clone(),
            mean: self.mean.clone(),
            std,
            count: [self.count],
        }
    }
}

/// One row written to `data/chunk-XXX/episode_YYYYYY.jsonl`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LeRobotFrameRecord {
    #[serde(rename = "observation.state")]
    pub observation_state: Vec<f64>,
    pub action: Vec<f64>,
    pub timestamp: f64,
    pub frame_index: u64,
    pub episode_index: u64,
    pub index: u64,
    pub task_index: u64,
    #[serde(rename = "next.done")]
    pub next_done: bool,
    #[serde(
        rename = "observation.images.head_rgb",
        skip_serializing_if = "Option::is_none"
    )]
    pub head_rgb_path: Option<String>,
}

/// One row written to `meta/tasks.jsonl`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TaskEntry {
    pub task_index: u64,
    pub task: String,
}

/// One row written to `meta/episodes.jsonl` (v2.0) or `meta/episodes/chunk-000/file-000.jsonl` (v3.0).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EpisodeExportSummary {
    pub episode_index: u64,
    pub tasks: Vec<String>,
    pub length: u64,
    pub dataset_from_index: u64,
    pub dataset_to_index: u64,
    #[serde(rename = "data/chunk_index")]
    pub data_chunk_index: u64,
    #[serde(rename = "data/file_index")]
    pub data_file_index: u64,
    pub block_id: String,
    pub cube_offset_mm: [f64; 2],
    pub success: bool,
    pub peak_force_n: f64,
    pub force_cap_n: f64,
    pub blocks_in_bin: usize,
    pub simulation: bool,
}

/// Summary returned by [`export_lerobot_dataset`].
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LeRobotExportReport {
    pub mode: String,
    pub out_dir: String,
    pub codebase_version: String,
    pub robot_type: String,
    pub fps: u32,
    pub sim_hz: u32,
    pub with_frames: bool,
    pub total_episodes: usize,
    pub total_frames: u64,
    pub total_tasks: usize,
    pub total_jpeg_frames: u64,
    pub total_jpeg_bytes: u64,
    pub all_episodes_succeeded: bool,
    pub episodes: Vec<EpisodeExportSummary>,
}

/// Both grippers and the base were read back a moment ago.
fn rest_is_fresh(snap: &RobotSnapshot) -> bool {
    [
        snap.left_gripper.feedback,
        snap.right_gripper.feedback,
        snap.base.feedback,
    ]
    .iter()
    .all(|f| f.is_fresh())
}

/// Extract the 25-D `observation.state` vector from a [`RobotSnapshot`]. Everything but the base
/// speeds is measured, see [`rwc_core::BaseState`]; `None` while anything has no current reading.
pub fn extract_observation_state(snap: &RobotSnapshot) -> Option<[f64; OBS_STATE_DIM]> {
    let (left, right) = (&snap.left_arm, &snap.right_arm);
    let (lq, rq) = (left.q_deg?, right.q_deg?);
    let (lt, rt) = (left.tcp_mm?, right.tcp_mm?);
    let [yaw, pitch] = snap.head.measured_deg()?;
    rest_is_fresh(snap).then_some([
        lq[0],
        lq[1],
        lq[2],
        lq[3],
        lq[4],
        rq[0],
        rq[1],
        rq[2],
        rq[3],
        rq[4],
        lt[0],
        lt[1],
        lt[2],
        rt[0],
        rt[1],
        rt[2],
        snap.left_gripper.width_mm,
        snap.left_gripper.force_n,
        snap.right_gripper.width_mm,
        snap.right_gripper.force_n,
        yaw,
        pitch,
        snap.base.vx_mm_s,
        snap.base.vy_mm_s,
        snap.base.wz_deg_s,
    ])
}

/// Extract the 17-D `action` vector from a [`RobotSnapshot`]. An axis without a target holds its
/// measured position; `None` while that is not known.
pub fn extract_action_vector(snap: &RobotSnapshot) -> Option<[f64; ACTION_DIM]> {
    let (left, right) = (&snap.left_arm, &snap.right_arm);
    let l = left.target_deg.or(left.q_deg)?;
    let r = right.target_deg.or(right.q_deg)?;
    let [yaw, pitch] = snap.head.target_deg.or(snap.head.measured_deg())?;
    let [vx, vy, wz] = snap.base.cmd;
    rest_is_fresh(snap).then_some([
        l[0],
        l[1],
        l[2],
        l[3],
        l[4],
        r[0],
        r[1],
        r[2],
        r[3],
        r[4],
        snap.left_gripper.width_mm,
        snap.right_gripper.width_mm,
        yaw,
        pitch,
        vx,
        vy,
        wz,
    ])
}

fn task_prompt_for_block(block_id: &str) -> String {
    format!(
        "Pick {block_id} from tabletop and place into bin_a within 8.0 N FinRay soft-tip cap (host simulation)"
    )
}

/// Run `cfg.episodes` deterministic host-simulated tabletop pick-and-place episodes and write
/// a Hugging Face LeRobot dataset directory (`v3.0` default or `v2.0` compat) under `cfg.out_dir`.
pub fn export_lerobot_dataset(
    cfg: &LeRobotExportConfig,
) -> Result<LeRobotExportReport, LeRobotError> {
    let episodes_n = cfg.episodes.clamp(1, 100);
    let sim_hz = cfg.sim_hz.clamp(MIN_HZ, MAX_HZ);
    let fps = cfg.fps.clamp(1, sim_hz);
    let sample_stride = u64::from((sim_hz / fps).max(1));
    let dt = 1.0 / f64::from(sim_hz);
    let max_ticks = u64::from(sim_hz) * 20;

    let meta_dir = cfg.out_dir.join("meta");
    fs::create_dir_all(&meta_dir)?;

    let mut obs_acc = VectorStatsAcc::new(OBS_STATE_DIM);
    let mut act_acc = VectorStatsAcc::new(ACTION_DIM);
    let mut ts_acc = VectorStatsAcc::new(1);
    let mut fidx_acc = VectorStatsAcc::new(1);
    let mut eidx_acc = VectorStatsAcc::new(1);
    let mut gidx_acc = VectorStatsAcc::new(1);
    let mut tidx_acc = VectorStatsAcc::new(1);

    let mut tasks_ordered: Vec<String> = Vec::new();
    let mut task_to_idx: BTreeMap<String, u64> = BTreeMap::new();
    let mut episode_summaries = Vec::with_capacity(episodes_n);

    // For v3.0, consolidate episodes within each chunk into `data/chunk-{chunk:03}/file-000.jsonl`.
    let mut v3_chunk_writers: BTreeMap<usize, BufWriter<File>> = BTreeMap::new();

    let block_cycle = ["red_cube", "teal_cube", "amber_cube"];
    let mut global_index = 0u64;
    let mut total_jpeg_frames = 0u64;
    let mut total_jpeg_bytes = 0u64;
    let mut all_ok = true;

    for ep in 0..episodes_n {
        let ep_u64 = ep as u64;
        let chunk = ep / LEROBOT_CHUNKS_SIZE;
        let ep_from_index = global_index;
        let block_id = block_cycle[ep % block_cycle.len()];
        let (dx_mm, dy_mm) = EPISODE_OFFSETS_MM[ep % EPISODE_OFFSETS_MM.len()];
        let task_str = task_prompt_for_block(block_id);
        let task_idx = if let Some(&idx) = task_to_idx.get(&task_str) {
            idx
        } else {
            let idx = tasks_ordered.len() as u64;
            tasks_ordered.push(task_str.clone());
            task_to_idx.insert(task_str.clone(), idx);
            idx
        };

        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            sim_hz,
        );
        ctrl.connect()
            .map_err(|e| LeRobotError::Rollout(format!("sim connect: {e}")))?;
        ctrl.reset_scene_with_offset(dx_mm, dy_mm);
        let arm_out = ctrl.handle_command(ControlCommand::Arm);
        if !arm_out.ok {
            return Err(LeRobotError::Rollout(format!(
                "arm rejected on episode {ep}: {}",
                arm_out.message
            )));
        }
        let start_out = ctrl.handle_command(ControlCommand::StartDemoPick {
            block_id: Some(block_id.to_owned()),
            finray_soft_tip: true,
        });
        if !start_out.ok {
            return Err(LeRobotError::Rollout(format!(
                "start demo pick failed on episode {ep}: {}",
                start_out.message
            )));
        }

        let mut cam = SimCameraSource::new();
        let mut frame_dir: Option<PathBuf> = None;
        if cfg.with_frames {
            let dir = cfg
                .out_dir
                .join("frames")
                .join(format!("chunk-{chunk:03}"))
                .join(LEROBOT_IMAGE_KEY)
                .join(format!("episode_{ep:06}"));
            fs::create_dir_all(&dir)?;
            frame_dir = Some(dir);
        }

        let mut records: Vec<LeRobotFrameRecord> = Vec::new();
        let mut tick = 0u64;
        let mut last_sampled_tick: Option<u64> = None;

        while tick <= max_ticks {
            let phase = ctrl.demo_phase();
            let done_now =
                matches!(phase, DemoPhase::Complete | DemoPhase::Aborted) || tick == max_ticks;
            let should_sample =
                tick % sample_stride == 0 || (done_now && last_sampled_tick != Some(tick));

            if should_sample {
                last_sampled_tick = Some(tick);
                let snap = ctrl.snapshot();
                let (Some(obs), Some(act)) = (
                    extract_observation_state(&snap),
                    extract_action_vector(&snap),
                ) else {
                    return Err(LeRobotError::Rollout(format!(
                        "no current reading of every module at tick {tick} of episode {ep}"
                    )));
                };
                let frame_idx = records.len() as u64;
                let timestamp = ((tick as f64 * dt) * 1_000_000.0).round() / 1_000_000.0;

                let head_rgb_path = if let Some(ref fdir) = frame_dir {
                    let captured = cam
                        .capture(&snap)
                        .map_err(|e| LeRobotError::Rollout(format!("camera capture: {e}")))?;
                    if !is_valid_jpeg(&captured.jpeg) {
                        return Err(LeRobotError::Rollout(
                            "SimCameraSource produced invalid JPEG".to_owned(),
                        ));
                    }
                    let fname = format!("frame_{frame_idx:06}.jpg");
                    fs::write(fdir.join(&fname), &captured.jpeg)?;
                    total_jpeg_frames += 1;
                    total_jpeg_bytes += captured.jpeg.len() as u64;
                    Some(format!(
                        "frames/chunk-{chunk:03}/{LEROBOT_IMAGE_KEY}/episode_{ep:06}/{fname}"
                    ))
                } else {
                    None
                };

                records.push(LeRobotFrameRecord {
                    observation_state: obs.to_vec(),
                    action: act.to_vec(),
                    timestamp,
                    frame_index: frame_idx,
                    episode_index: ep_u64,
                    index: global_index,
                    task_index: task_idx,
                    next_done: false,
                    head_rgb_path,
                });
                global_index += 1;
            }

            if done_now {
                break;
            }
            ctrl.step_once(dt)
                .map_err(|e| LeRobotError::Rollout(format!("sim tick failed: {e}")))?;
            tick += 1;
        }

        if let Some(last) = records.last_mut() {
            last.next_done = true;
        }

        // Write episode rows (consolidated chunk file for v3.0, per-episode file for v2.0) and update stats.
        let chunk_dir = cfg.out_dir.join("data").join(format!("chunk-{chunk:03}"));
        fs::create_dir_all(&chunk_dir)?;
        match cfg.version {
            LeRobotVersion::V3 => {
                let writer = match v3_chunk_writers.entry(chunk) {
                    std::collections::btree_map::Entry::Occupied(o) => o.into_mut(),
                    std::collections::btree_map::Entry::Vacant(v) => {
                        let f = File::create(chunk_dir.join("file-000.jsonl"))?;
                        v.insert(BufWriter::new(f))
                    }
                };
                for rec in &records {
                    obs_acc.push(&rec.observation_state);
                    act_acc.push(&rec.action);
                    ts_acc.push(&[rec.timestamp]);
                    fidx_acc.push(&[rec.frame_index as f64]);
                    eidx_acc.push(&[rec.episode_index as f64]);
                    gidx_acc.push(&[rec.index as f64]);
                    tidx_acc.push(&[rec.task_index as f64]);
                    serde_json::to_writer(&mut *writer, rec)
                        .map_err(|e| LeRobotError::Codec(e.to_string()))?;
                    writer.write_all(b"\n")?;
                }
            }
            LeRobotVersion::V2 => {
                let ep_file = File::create(chunk_dir.join(format!("episode_{ep:06}.jsonl")))?;
                let mut writer = BufWriter::new(ep_file);
                for rec in &records {
                    obs_acc.push(&rec.observation_state);
                    act_acc.push(&rec.action);
                    ts_acc.push(&[rec.timestamp]);
                    fidx_acc.push(&[rec.frame_index as f64]);
                    eidx_acc.push(&[rec.episode_index as f64]);
                    gidx_acc.push(&[rec.index as f64]);
                    tidx_acc.push(&[rec.task_index as f64]);
                    serde_json::to_writer(&mut writer, rec)
                        .map_err(|e| LeRobotError::Codec(e.to_string()))?;
                    writer.write_all(b"\n")?;
                }
                writer.flush()?;
            }
        }

        let final_snap = ctrl.snapshot();
        let blk = final_snap.scene.blocks.iter().find(|b| b.id == block_id);
        let settled = blk.is_some_and(|b| b.in_bin && b.held_by.is_none());
        let peak_force = ctrl.demo_peak_force_n();
        let force_cap = FingertipKit::FinRay.force_cap_n();
        let ep_success = ctrl.demo_phase() == DemoPhase::Complete
            && settled
            && final_snap.scene.blocks_in_bin >= 1
            && peak_force <= force_cap + 1e-9;
        if !ep_success {
            all_ok = false;
        }

        episode_summaries.push(EpisodeExportSummary {
            episode_index: ep_u64,
            tasks: vec![task_str],
            length: records.len() as u64,
            dataset_from_index: ep_from_index,
            dataset_to_index: global_index,
            data_chunk_index: chunk as u64,
            data_file_index: 0,
            block_id: block_id.to_owned(),
            cube_offset_mm: [dx_mm, dy_mm],
            success: ep_success,
            peak_force_n: (peak_force * 1000.0).round() / 1000.0,
            force_cap_n: force_cap,
            blocks_in_bin: final_snap.scene.blocks_in_bin,
            simulation: true,
        });
    }

    for mut w in v3_chunk_writers.into_values() {
        w.flush()?;
    }

    // Write meta/tasks.jsonl
    {
        let mut w = BufWriter::new(File::create(meta_dir.join("tasks.jsonl"))?);
        for (idx, task) in tasks_ordered.iter().enumerate() {
            let entry = TaskEntry {
                task_index: idx as u64,
                task: task.clone(),
            };
            serde_json::to_writer(&mut w, &entry)
                .map_err(|e| LeRobotError::Codec(e.to_string()))?;
            w.write_all(b"\n")?;
        }
        w.flush()?;
    }

    // Write episode metadata: v3.0 -> meta/episodes/chunk-000/file-000.jsonl, v2.0 -> meta/episodes.jsonl
    match cfg.version {
        LeRobotVersion::V3 => {
            let ep_chunk_dir = meta_dir.join("episodes").join("chunk-000");
            fs::create_dir_all(&ep_chunk_dir)?;
            let mut w = BufWriter::new(File::create(ep_chunk_dir.join("file-000.jsonl"))?);
            for ep in &episode_summaries {
                serde_json::to_writer(&mut w, ep)
                    .map_err(|e| LeRobotError::Codec(e.to_string()))?;
                w.write_all(b"\n")?;
            }
            w.flush()?;
        }
        LeRobotVersion::V2 => {
            let mut w = BufWriter::new(File::create(meta_dir.join("episodes.jsonl"))?);
            for ep in &episode_summaries {
                serde_json::to_writer(&mut w, ep)
                    .map_err(|e| LeRobotError::Codec(e.to_string()))?;
                w.write_all(b"\n")?;
            }
            w.flush()?;
        }
    }

    // Write meta/stats.json (deterministic BTreeMap key order).
    let mut stats_map: BTreeMap<&'static str, FeatureStats> = BTreeMap::new();
    stats_map.insert("action", act_acc.finish());
    stats_map.insert("episode_index", eidx_acc.finish());
    stats_map.insert("frame_index", fidx_acc.finish());
    stats_map.insert("index", gidx_acc.finish());
    stats_map.insert("observation.state", obs_acc.finish());
    stats_map.insert("task_index", tidx_acc.finish());
    stats_map.insert("timestamp", ts_acc.finish());
    write_pretty_json(&meta_dir.join("stats.json"), &stats_map)?;

    // Write meta/info.json (deterministic BTreeMap features order).
    let total_chunks = episodes_n.div_ceil(LEROBOT_CHUNKS_SIZE);
    let mut features: BTreeMap<&'static str, Value> = BTreeMap::new();
    features.insert(
        "observation.state",
        json!({
            "dtype": "float64",
            "shape": [OBS_STATE_DIM],
            "names": OBS_STATE_NAMES,
        }),
    );
    features.insert(
        "action",
        json!({
            "dtype": "float64",
            "shape": [ACTION_DIM],
            "names": ACTION_NAMES,
        }),
    );
    features.insert(
        "timestamp",
        json!({"dtype": "float64", "shape": [1], "names": Value::Null}),
    );
    features.insert(
        "frame_index",
        json!({"dtype": "int64", "shape": [1], "names": Value::Null}),
    );
    features.insert(
        "episode_index",
        json!({"dtype": "int64", "shape": [1], "names": Value::Null}),
    );
    features.insert(
        "index",
        json!({"dtype": "int64", "shape": [1], "names": Value::Null}),
    );
    features.insert(
        "task_index",
        json!({"dtype": "int64", "shape": [1], "names": Value::Null}),
    );
    features.insert(
        "next.done",
        json!({"dtype": "bool", "shape": [1], "names": Value::Null}),
    );
    if cfg.with_frames {
        features.insert(
            LEROBOT_IMAGE_KEY,
            json!({
                "dtype": "image",
                "shape": [SIM_CAM_HEIGHT, SIM_CAM_WIDTH, 3],
                "names": ["height", "width", "channel"],
            }),
        );
    }

    let codebase_version = cfg.version.codebase_version();
    let info = match cfg.version {
        LeRobotVersion::V3 => {
            let frames_path = if cfg.with_frames {
                Value::String(
                    "frames/chunk-{chunk_index:03d}/{image_key}/episode_{episode_index:06d}/frame_{frame_index:06d}.jpg"
                        .to_owned(),
                )
            } else {
                Value::Null
            };
            let video_path = if cfg.with_frames {
                Value::String(
                    "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4"
                        .to_owned(),
                )
            } else {
                Value::Null
            };
            json!({
                "codebase_version": codebase_version,
                "robot_type": LEROBOT_ROBOT_TYPE,
                "simulation": true,
                "simulation_notice": "Host-simulated tabletop rollouts (--sim); zero physical RWC-H1A hardware built or tested.",
                "fps": fps,
                "sim_physics_hz": sim_hz,
                "total_episodes": episodes_n,
                "total_frames": global_index,
                "total_tasks": tasks_ordered.len(),
                "total_chunks": total_chunks,
                "chunks_size": LEROBOT_CHUNKS_SIZE,
                "data_files_size_in_mb": LEROBOT_DATA_FILES_SIZE_MB,
                "video_files_size_in_mb": LEROBOT_VIDEO_FILES_SIZE_MB,
                "splits": {"train": format!("0:{episodes_n}")},
                "data_path": "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet",
                "raw_data_path": "data/chunk-{chunk_index:03d}/file-{file_index:03d}.jsonl",
                "episodes_path": "meta/episodes/chunk-{chunk_index:03d}/file-{file_index:03d}.jsonl",
                "frames_path": frames_path,
                "video_path": video_path,
                "features": features,
            })
        }
        LeRobotVersion::V2 => {
            let frames_path = if cfg.with_frames {
                Value::String(
                    "frames/chunk-{episode_chunk:03d}/{image_key}/episode_{episode_index:06d}/frame_{frame_index:06d}.jpg"
                        .to_owned(),
                )
            } else {
                Value::Null
            };
            json!({
                "codebase_version": codebase_version,
                "robot_type": LEROBOT_ROBOT_TYPE,
                "simulation": true,
                "simulation_notice": "Host-simulated tabletop rollouts (--sim); zero physical RWC-H1A hardware built or tested.",
                "fps": fps,
                "sim_physics_hz": sim_hz,
                "total_episodes": episodes_n,
                "total_frames": global_index,
                "total_tasks": tasks_ordered.len(),
                "total_chunks": total_chunks,
                "chunks_size": LEROBOT_CHUNKS_SIZE,
                "splits": {"train": format!("0:{episodes_n}")},
                "data_path": "data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.jsonl",
                "frames_path": frames_path,
                "video_path": Value::Null,
                "features": features,
            })
        }
    };
    write_pretty_json(&meta_dir.join("info.json"), &info)?;

    Ok(LeRobotExportReport {
        mode: "host-simulation (--sim; zero physical RWC-H1A hardware)".to_owned(),
        out_dir: cfg.out_dir.to_string_lossy().into_owned(),
        codebase_version: codebase_version.to_owned(),
        robot_type: LEROBOT_ROBOT_TYPE.to_owned(),
        fps,
        sim_hz,
        with_frames: cfg.with_frames,
        total_episodes: episodes_n,
        total_frames: global_index,
        total_tasks: tasks_ordered.len(),
        total_jpeg_frames,
        total_jpeg_bytes,
        all_episodes_succeeded: all_ok,
        episodes: episode_summaries,
    })
}

fn write_pretty_json<T: Serialize>(path: &Path, val: &T) -> Result<(), LeRobotError> {
    let mut s =
        serde_json::to_string_pretty(val).map_err(|e| LeRobotError::Codec(e.to_string()))?;
    s.push('\n');
    fs::write(path, s.as_bytes())?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    #[test]
    fn vector_stats_acc_matches_exact_two_pass_math_and_never_nans() {
        let samples = [
            [-2.0_f64, 10.0, 5.0],
            [0.0, 20.0, 5.0],
            [4.0, 30.0, 5.0],
            [6.0, 40.0, 5.0],
        ];
        let mut acc = VectorStatsAcc::new(3);
        for s in &samples {
            acc.push(s);
        }
        let st = acc.finish();
        assert_eq!(st.count, [4]);
        // dim 0: [-2, 0, 4, 6] -> mean=2, var=(16+4+4+16)/4=10, std=sqrt(10)
        assert!((st.min[0] - (-2.0)).abs() < 1e-12);
        assert!((st.max[0] - 6.0).abs() < 1e-12);
        assert!((st.mean[0] - 2.0).abs() < 1e-12);
        assert!((st.std[0] - 10.0_f64.sqrt()).abs() < 1e-12);
        // dim 1: [10, 20, 30, 40] -> mean=25, var=(225+25+25+225)/4=125
        assert!((st.mean[1] - 25.0).abs() < 1e-12);
        assert!((st.std[1] - 125.0_f64.sqrt()).abs() < 1e-12);
        // dim 2: constant 5 -> std = 0
        assert_eq!(st.std[2], 0.0);

        // Single-element + non-finite sanitized cleanly without NaN/Inf.
        let mut single = VectorStatsAcc::new(2);
        single.push(&[f64::NAN, 7.5]);
        let s1 = single.finish();
        assert!(s1.min.iter().all(|v| v.is_finite()));
        assert!(s1.max.iter().all(|v| v.is_finite()));
        assert!(s1.mean.iter().all(|v| v.is_finite()));
        assert!(s1.std.iter().all(|v| v.is_finite()));
        assert_eq!(s1.std, vec![0.0, 0.0]);
    }

    #[test]
    fn no_observation_or_action_without_current_readings() {
        let mut c = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        let snap = c.snapshot();
        assert_eq!(extract_observation_state(&snap), None);
        assert_eq!(extract_action_vector(&snap), None);
        c.connect().unwrap();
        let snap = c.snapshot();
        assert!(extract_observation_state(&snap).is_some());
        assert!(extract_action_vector(&snap).is_some());
    }

    #[test]
    fn lerobot_export_multi_episode_with_frames_schema_stats_and_determinism() {
        let base = std::env::temp_dir().join(format!("rwc-lerobot-test-{}", std::process::id()));
        let dir_a = base.join("run_a");
        let dir_b = base.join("run_b");
        let _ = fs::remove_dir_all(&base);

        let cfg_a = LeRobotExportConfig {
            out_dir: dir_a.clone(),
            episodes: 3,
            fps: 20,
            sim_hz: 200,
            with_frames: true,
            version: LeRobotVersion::V2,
        };
        let cfg_b = LeRobotExportConfig {
            out_dir: dir_b.clone(),
            ..cfg_a.clone()
        };

        let rep_a = export_lerobot_dataset(&cfg_a).unwrap();
        let rep_b = export_lerobot_dataset(&cfg_b).unwrap();

        assert!(rep_a.all_episodes_succeeded, "{rep_a:?}");
        assert_eq!(rep_a.total_episodes, 3);
        assert_eq!(rep_a.total_tasks, 3);
        assert!(rep_a.total_frames >= 100);
        assert_eq!(rep_a.total_jpeg_frames, rep_a.total_frames);
        assert_eq!(rep_a.total_frames, rep_b.total_frames);
        assert_eq!(rep_a.total_jpeg_bytes, rep_b.total_jpeg_bytes);

        for ep in &rep_a.episodes {
            assert!(ep.success);
            assert!(ep.peak_force_n >= 4.5 && ep.peak_force_n <= 8.0 + 1e-9);
            assert_eq!(ep.blocks_in_bin, 1);
        }

        // Verify meta/info.json schema.
        let info_a: Value =
            serde_json::from_str(&fs::read_to_string(dir_a.join("meta/info.json")).unwrap())
                .unwrap();
        assert_eq!(info_a["codebase_version"], "v2.0");
        assert_eq!(info_a["robot_type"], "rwc_h1a");
        assert_eq!(info_a["fps"], 20);
        assert_eq!(info_a["chunks_size"], 1000);
        assert_eq!(info_a["total_episodes"], 3);
        assert_eq!(info_a["total_frames"], rep_a.total_frames);
        assert_eq!(info_a["total_tasks"], 3);
        assert_eq!(
            info_a["features"]["observation.state"]["names"]
                .as_array()
                .unwrap()
                .len(),
            OBS_STATE_DIM
        );
        assert_eq!(
            info_a["features"]["action"]["names"]
                .as_array()
                .unwrap()
                .len(),
            ACTION_DIM
        );
        assert_eq!(
            info_a["features"][LEROBOT_IMAGE_KEY]["shape"],
            json!([SIM_CAM_HEIGHT, SIM_CAM_WIDTH, 3])
        );

        // Independently recompute observation.state stats from episode JSONL rows and verify exact match.
        let mut all_obs: Vec<Vec<f64>> = Vec::new();
        let mut checked_jpegs = 0usize;
        for ep in 0..3 {
            let text =
                fs::read_to_string(dir_a.join(format!("data/chunk-000/episode_{ep:06}.jsonl")))
                    .unwrap();
            let lines: Vec<&str> = text.lines().collect();
            assert!(!lines.is_empty());
            for (li, line) in lines.iter().enumerate() {
                let rec: LeRobotFrameRecord = serde_json::from_str(line).unwrap();
                assert_eq!(rec.episode_index, ep as u64);
                assert_eq!(rec.frame_index, li as u64);
                assert_eq!(rec.next_done, li + 1 == lines.len());
                assert_eq!(rec.observation_state.len(), OBS_STATE_DIM);
                assert_eq!(rec.action.len(), ACTION_DIM);
                let rel_jpg = rec.head_rgb_path.as_ref().expect("head_rgb_path present");
                if li == 0 || li + 1 == lines.len() {
                    let jpg_bytes = fs::read(dir_a.join(rel_jpg)).unwrap();
                    assert!(is_valid_jpeg(&jpg_bytes), "invalid JPEG at {rel_jpg}");
                    checked_jpegs += 1;
                }
                all_obs.push(rec.observation_state);
            }
        }
        assert_eq!(checked_jpegs, 6);
        assert_eq!(all_obs.len() as u64, rep_a.total_frames);

        let stats_map: HashMap<String, FeatureStats> =
            serde_json::from_str(&fs::read_to_string(dir_a.join("meta/stats.json")).unwrap())
                .unwrap();
        let obs_stats = &stats_map["observation.state"];
        assert_eq!(obs_stats.count, [rep_a.total_frames]);
        for d in 0..OBS_STATE_DIM {
            let n = all_obs.len() as f64;
            let min = all_obs.iter().map(|v| v[d]).fold(f64::INFINITY, f64::min);
            let max = all_obs
                .iter()
                .map(|v| v[d])
                .fold(f64::NEG_INFINITY, f64::max);
            let mean = all_obs.iter().map(|v| v[d]).sum::<f64>() / n;
            let var = all_obs.iter().map(|v| (v[d] - mean).powi(2)).sum::<f64>() / n;
            let std = var.max(0.0).sqrt();
            assert!((obs_stats.min[d] - min).abs() < 1e-9);
            assert!((obs_stats.max[d] - max).abs() < 1e-9);
            assert!((obs_stats.mean[d] - mean).abs() < 1e-9);
            assert!((obs_stats.std[d] - std).abs() < 1e-9);
        }
        // Right arm joint s1 (idx 5), right TCP x/y/z (13..16), and gripper force (19) MUST have std > 0!
        for active_dim in [5usize, 13, 14, 15, 18, 19] {
            assert!(
                obs_stats.std[active_dim] > 0.1,
                "expected non-trivial std > 0 on dim {active_dim} ({}), got {}",
                OBS_STATE_NAMES[active_dim],
                obs_stats.std[active_dim]
            );
        }
        // All stats finite.
        for st in stats_map.values() {
            assert!(st.min.iter().all(|v| v.is_finite()));
            assert!(st.max.iter().all(|v| v.is_finite()));
            assert!(st.mean.iter().all(|v| v.is_finite()));
            assert!(st.std.iter().all(|v| v.is_finite()));
        }

        // Byte-for-byte determinism across independent runs.
        for rel in [
            "meta/info.json",
            "meta/tasks.jsonl",
            "meta/episodes.jsonl",
            "meta/stats.json",
            "data/chunk-000/episode_000000.jsonl",
            "data/chunk-000/episode_000001.jsonl",
            "data/chunk-000/episode_000002.jsonl",
            "frames/chunk-000/observation.images.head_rgb/episode_000000/frame_000000.jpg",
            "frames/chunk-000/observation.images.head_rgb/episode_000002/frame_000000.jpg",
        ] {
            assert_eq!(
                fs::read(dir_a.join(rel)).unwrap(),
                fs::read(dir_b.join(rel)).unwrap(),
                "determinism mismatch on {rel}"
            );
        }

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn lerobot_v3_export_consolidated_chunks_episodes_and_determinism() {
        let base = std::env::temp_dir().join(format!("rwc-lerobot-v3-test-{}", std::process::id()));
        let dir_a = base.join("v3_a");
        let dir_b = base.join("v3_b");
        let _ = fs::remove_dir_all(&base);

        let cfg_a = LeRobotExportConfig {
            out_dir: dir_a.clone(),
            episodes: 2,
            fps: 20,
            sim_hz: 200,
            with_frames: true,
            version: LeRobotVersion::V3,
        };
        let cfg_b = LeRobotExportConfig {
            out_dir: dir_b.clone(),
            ..cfg_a.clone()
        };

        let rep_a = export_lerobot_dataset(&cfg_a).unwrap();
        let rep_b = export_lerobot_dataset(&cfg_b).unwrap();
        assert!(rep_a.all_episodes_succeeded);
        assert_eq!(rep_a.codebase_version, "v3.0");
        assert_eq!(rep_a.total_episodes, 2);
        assert_eq!(rep_a.total_frames, rep_b.total_frames);

        let info: Value =
            serde_json::from_str(&fs::read_to_string(dir_a.join("meta/info.json")).unwrap())
                .unwrap();
        assert_eq!(info["codebase_version"], "v3.0");
        assert_eq!(info["data_files_size_in_mb"], 100);
        assert_eq!(info["video_files_size_in_mb"], 200);
        assert_eq!(info["chunks_size"], 1000);
        assert_eq!(
            info["data_path"],
            "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet"
        );
        assert_eq!(
            info["video_path"],
            "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4"
        );

        let ep_lines: Vec<Value> =
            fs::read_to_string(dir_a.join("meta/episodes/chunk-000/file-000.jsonl"))
                .unwrap()
                .lines()
                .map(|l| serde_json::from_str(l).unwrap())
                .collect();
        assert_eq!(ep_lines.len(), 2);
        assert_eq!(ep_lines[0]["dataset_from_index"], 0);
        let ep0_len = ep_lines[0]["length"].as_u64().unwrap();
        assert_eq!(ep_lines[0]["dataset_to_index"], ep0_len);
        assert_eq!(ep_lines[0]["data/chunk_index"], 0);
        assert_eq!(ep_lines[0]["data/file_index"], 0);
        assert_eq!(ep_lines[1]["dataset_from_index"], ep0_len);
        assert_eq!(ep_lines[1]["dataset_to_index"], rep_a.total_frames);

        let data_rows: Vec<LeRobotFrameRecord> =
            fs::read_to_string(dir_a.join("data/chunk-000/file-000.jsonl"))
                .unwrap()
                .lines()
                .map(|l| serde_json::from_str(l).unwrap())
                .collect();
        assert_eq!(data_rows.len() as u64, rep_a.total_frames);
        for (i, row) in data_rows.iter().enumerate() {
            assert_eq!(row.index, i as u64);
        }
        assert!(data_rows[(ep0_len - 1) as usize].next_done);
        assert!(data_rows.last().unwrap().next_done);

        for rel in [
            "meta/info.json",
            "meta/tasks.jsonl",
            "meta/episodes/chunk-000/file-000.jsonl",
            "meta/stats.json",
            "data/chunk-000/file-000.jsonl",
        ] {
            assert_eq!(
                fs::read(dir_a.join(rel)).unwrap(),
                fs::read(dir_b.join(rel)).unwrap(),
                "v3 determinism mismatch on {rel}"
            );
        }

        let _ = fs::remove_dir_all(&base);
    }
}
