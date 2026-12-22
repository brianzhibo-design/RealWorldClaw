//! Crash-safe JSONL episode recorder with LeRobot-friendly metadata export.

use std::fs::{self, File, OpenOptions};
use std::io::{self, BufWriter, Write};
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

use crate::state::{ArmState, ControlCommand, Feedback, RobotSnapshot, SafetyStateName};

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
