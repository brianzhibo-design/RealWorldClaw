//! Crash-safe JSONL episode recorder with LeRobot-friendly metadata export.

use std::fs::{self, File, OpenOptions};
use std::io::{self, BufWriter, Write};
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

use crate::state::{ControlCommand, RobotSnapshot, SafetyStateName};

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
        observation_state: &'a [f64; 20],
        action_vector: &'a [f64; 15],
        command: Option<&'a ControlCommand>,
    },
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
        let obs = [
            snap.left_arm.q_deg[0],
            snap.left_arm.q_deg[1],
            snap.left_arm.q_deg[2],
            snap.left_arm.q_deg[3],
            snap.left_arm.q_deg[4],
            snap.right_arm.q_deg[0],
            snap.right_arm.q_deg[1],
            snap.right_arm.q_deg[2],
            snap.right_arm.q_deg[3],
            snap.right_arm.q_deg[4],
            snap.head.yaw_deg,
            snap.head.pitch_deg,
            snap.left_gripper.width_mm,
            snap.right_gripper.width_mm,
            snap.left_gripper.force_n,
            snap.right_gripper.force_n,
            snap.base.vx_mm_s,
            snap.base.vy_mm_s,
            snap.base.wz_deg_s,
            snap.base.tilt_deg,
        ];
        let act = [
            snap.left_arm.target_deg[0],
            snap.left_arm.target_deg[1],
            snap.left_arm.target_deg[2],
            snap.left_arm.target_deg[3],
            snap.left_arm.target_deg[4],
            snap.right_arm.target_deg[0],
            snap.right_arm.target_deg[1],
            snap.right_arm.target_deg[2],
            snap.right_arm.target_deg[3],
            snap.right_arm.target_deg[4],
            snap.head.yaw_deg,
            snap.head.pitch_deg,
            snap.base.vx_mm_s,
            snap.base.vy_mm_s,
            snap.base.wz_deg_s,
        ];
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
