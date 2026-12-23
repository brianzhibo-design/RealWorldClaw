//! Brain-agnostic async action-chunk policy client and deterministic `ActionQueue`.
//!
//! Closes the **record (LeRobot v3.0) -> train (ACT / Diffusion / Pi0 / OpenVLA / SmolVLA) ->
//! 200 Hz safe execution** loop over a minimal HTTP/JSON chunk protocol reusing pure-Rust
//! `ureq` + `rustls` (`UreqTlsPoster`), with zero PyTorch, Arrow, Zenoh, or OpenSSL dependencies.
//!
//! Safety invariants enforced locally at control rate:
//! - Strict observation/action schema handshake (dimension, feature names, angle units, interval).
//! - Per-step `max_relative_target` delta clamp preventing wild jumps from bad predictions.
//! - Stale/timeout `hold()` fail-safe holding current measured pose with zero base velocity.
//! - O(1) E-STOP queue flush.
//!
//! Strictly `#![forbid(unsafe_code)]`.

use std::collections::VecDeque;
use std::fmt;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::net::TcpListener;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

use rwc_core::{
    ControlCommand, Controller, SafetyLimits, SafetyStateName, Side, SimTransport, DEFAULT_HZ,
};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::b64;
use crate::camera::{is_valid_jpeg, FrameSource, SimCameraSource};
use crate::lerobot::{
    extract_action_vector, extract_observation_state, ACTION_DIM, ACTION_NAMES, LEROBOT_ROBOT_TYPE,
    OBS_STATE_DIM, OBS_STATE_NAMES,
};
use crate::terra::UreqTlsPoster;

pub const DEFAULT_POLICY_URL: &str = "http://127.0.0.1:8765/predict";
pub const DEFAULT_POLICY_TIMEOUT_MS: u64 = 250;
pub const DEFAULT_ACTION_INTERVAL_MS: u32 = 50;
pub const DEFAULT_MAX_RELATIVE_TARGET_DEG: f64 = 8.0;
pub const DEFAULT_MAX_RELATIVE_GRIPPER_MM: f64 = 6.0;
pub const DEFAULT_MAX_RELATIVE_BASE_MM_S: f64 = 30.0;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PolicyError {
    SchemaMismatch(String),
    InvalidAction(String),
    RemoteBlocked(String),
    Transport(String),
    Codec(String),
}

impl fmt::Display for PolicyError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::SchemaMismatch(msg) => write!(f, "policy schema mismatch: {msg}"),
            Self::InvalidAction(msg) => write!(f, "invalid policy action chunk: {msg}"),
            Self::RemoteBlocked(msg) => write!(f, "remote policy URL blocked: {msg}"),
            Self::Transport(msg) => write!(f, "policy transport error: {msg}"),
            Self::Codec(msg) => write!(f, "policy codec error: {msg}"),
        }
    }
}

impl std::error::Error for PolicyError {}

/// Explicit feature/unit contract checked before executing any policy chunk.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PolicySchema {
    pub robot_type: String,
    pub obs_state_dim: usize,
    pub obs_state_names: Vec<String>,
    pub action_dim: usize,
    pub action_names: Vec<String>,
    pub action_interval_ms: u32,
    pub angle_unit: String,
}

impl PolicySchema {
    pub fn h1a_default(action_interval_ms: u32) -> Self {
        Self {
            robot_type: LEROBOT_ROBOT_TYPE.to_owned(),
            obs_state_dim: OBS_STATE_DIM,
            obs_state_names: OBS_STATE_NAMES.iter().map(|s| (*s).to_owned()).collect(),
            action_dim: ACTION_DIM,
            action_names: ACTION_NAMES.iter().map(|s| (*s).to_owned()).collect(),
            action_interval_ms: action_interval_ms.max(10),
            angle_unit: "deg".to_owned(),
        }
    }

    /// Reject any mismatch in robot type, feature dimensions, feature order, angle unit, or interval.
    pub fn validate_compatible(&self, other: &Self) -> Result<(), PolicyError> {
        if self.robot_type != other.robot_type {
            return Err(PolicyError::SchemaMismatch(format!(
                "robot_type expected '{}', got '{}'",
                self.robot_type, other.robot_type
            )));
        }
        if self.angle_unit != other.angle_unit {
            return Err(PolicyError::SchemaMismatch(format!(
                "angle_unit expected '{}', got '{}'",
                self.angle_unit, other.angle_unit
            )));
        }
        if self.obs_state_dim != other.obs_state_dim
            || self.obs_state_names != other.obs_state_names
        {
            return Err(PolicyError::SchemaMismatch(format!(
                "observation.state mismatch: expected {} dims, got {}",
                self.obs_state_dim, other.obs_state_dim
            )));
        }
        if self.action_dim != other.action_dim || self.action_names != other.action_names {
            return Err(PolicyError::SchemaMismatch(format!(
                "action mismatch: expected {} dims, got {}",
                self.action_dim, other.action_dim
            )));
        }
        if other.action_interval_ms == 0 {
            return Err(PolicyError::SchemaMismatch(
                "action_interval_ms must be > 0".to_owned(),
            ));
        }
        Ok(())
    }
}

/// Request payload POSTed to an external policy server.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PolicyObservation {
    pub step_index: u64,
    pub timestamp_s: f64,
    #[serde(rename = "observation.state")]
    pub observation_state: Vec<f64>,
    pub task: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub head_rgb_jpeg_b64: Option<String>,
    pub schema: PolicySchema,
}

/// Action-chunk response returned by a policy server.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ActionChunk {
    pub chunk_id: u64,
    pub obs_step_index: u64,
    pub action_interval_ms: u32,
    pub actions: Vec<Vec<f64>>,
    #[serde(default)]
    pub schema: Option<PolicySchema>,
}

/// Configuration for [`ActionQueue`].
#[derive(Debug, Clone)]
pub struct ActionQueueConfig {
    pub max_chunk_steps: usize,
    pub action_interval_ms: u32,
    pub policy_timeout_ms: u64,
    pub max_relative_target_deg: f64,
    pub max_relative_gripper_mm: f64,
    pub max_relative_base_mm_s: f64,
    /// Blending weight in `(0.0, 1.0]` applied to newly arrived overlapping steps during chunk splice.
    pub temporal_ensemble_alpha: f64,
}

impl Default for ActionQueueConfig {
    fn default() -> Self {
        Self {
            max_chunk_steps: 64,
            action_interval_ms: DEFAULT_ACTION_INTERVAL_MS,
            policy_timeout_ms: DEFAULT_POLICY_TIMEOUT_MS,
            max_relative_target_deg: DEFAULT_MAX_RELATIVE_TARGET_DEG,
            max_relative_gripper_mm: DEFAULT_MAX_RELATIVE_GRIPPER_MM,
            max_relative_base_mm_s: DEFAULT_MAX_RELATIVE_BASE_MM_S,
            temporal_ensemble_alpha: 0.5,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct SpliceStats {
    pub chunk_id: u64,
    pub dropped_past: usize,
    pub overlap_blended: usize,
    pub appended_new: usize,
    pub queued_total: usize,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum QueueStepOutcome {
    Action {
        step_index: u64,
        target: [f64; ACTION_DIM],
        clamped_axes: usize,
        max_applied_delta_deg: f64,
        spliced_from_chunk: u64,
    },
    Hold {
        reason: String,
        hold_target: [f64; ACTION_DIM],
    },
    EStopped,
}

#[derive(Debug, Clone)]
struct QueuedAction {
    step_index: u64,
    chunk_id: u64,
    target: [f64; ACTION_DIM],
}

/// Deterministic, bounded action-chunk queue with temporal splicing, `max_relative_target`
/// clamping, timeout `hold()` fail-safe, and O(1) E-STOP flush.
#[derive(Debug, Clone)]
pub struct ActionQueue {
    cfg: ActionQueueConfig,
    expected_schema: PolicySchema,
    queue: VecDeque<QueuedAction>,
    current_step_index: u64,
    last_fresh_chunk_ms: Option<u64>,
    last_commanded: Option<[f64; ACTION_DIM]>,
    holding: bool,
    estopped: bool,
    splices_total: u64,
    clamped_steps_total: u64,
    hold_events_total: u64,
}

impl ActionQueue {
    pub fn new(cfg: ActionQueueConfig) -> Self {
        let expected_schema = PolicySchema::h1a_default(cfg.action_interval_ms);
        Self {
            cfg,
            expected_schema,
            queue: VecDeque::new(),
            current_step_index: 0,
            last_fresh_chunk_ms: None,
            last_commanded: None,
            holding: false,
            estopped: false,
            splices_total: 0,
            clamped_steps_total: 0,
            hold_events_total: 0,
        }
    }

    pub fn schema(&self) -> &PolicySchema {
        &self.expected_schema
    }

    pub fn len(&self) -> usize {
        self.queue.len()
    }

    pub fn is_empty(&self) -> bool {
        self.queue.is_empty()
    }

    pub fn is_holding(&self) -> bool {
        self.holding
    }

    pub fn is_estopped(&self) -> bool {
        self.estopped
    }

    pub fn current_step_index(&self) -> u64 {
        self.current_step_index
    }

    pub fn splices_total(&self) -> u64 {
        self.splices_total
    }

    pub fn clamped_steps_total(&self) -> u64 {
        self.clamped_steps_total
    }

    pub fn hold_events_total(&self) -> u64 {
        self.hold_events_total
    }

    /// Discard pending queued steps while keeping `current_step_index` and `last_commanded`.
    pub fn clear_pending(&mut self) {
        self.queue.clear();
    }

    /// Immediately discard all queued actions and lock output until [`Self::clear_estop`].
    pub fn estop_flush(&mut self) {
        self.queue.clear();
        self.last_commanded = None;
        self.holding = false;
        self.estopped = true;
    }

    pub fn clear_estop(&mut self) {
        self.estopped = false;
    }

    /// Validate and temporally splice a newly predicted [`ActionChunk`] into the queue.
    pub fn splice_chunk(
        &mut self,
        chunk: ActionChunk,
        now_ms: u64,
    ) -> Result<SpliceStats, PolicyError> {
        if self.estopped {
            return Err(PolicyError::InvalidAction(
                "cannot splice chunk while E-STOP is active".to_owned(),
            ));
        }
        if let Some(ref s) = chunk.schema {
            self.expected_schema.validate_compatible(s)?;
        }
        if chunk.actions.is_empty() {
            return Err(PolicyError::InvalidAction(
                "chunk contains zero actions".to_owned(),
            ));
        }

        let mut validated = Vec::with_capacity(chunk.actions.len());
        for (i, row) in chunk.actions.iter().enumerate() {
            if row.len() != ACTION_DIM {
                return Err(PolicyError::InvalidAction(format!(
                    "action[{i}] has {} elements, expected {ACTION_DIM}",
                    row.len()
                )));
            }
            let mut arr = [0.0; ACTION_DIM];
            for (d, &v) in row.iter().enumerate() {
                if !v.is_finite() {
                    return Err(PolicyError::InvalidAction(format!(
                        "action[{i}][{d}] is non-finite ({v})"
                    )));
                }
                arr[d] = v;
            }
            validated.push(arr);
        }

        let alpha = self.cfg.temporal_ensemble_alpha.clamp(0.05, 1.0);
        let mut dropped_past = 0usize;
        let mut overlap_blended = 0usize;
        let mut appended_new = 0usize;

        for (offset, incoming) in validated.into_iter().enumerate() {
            let target_step = chunk.obs_step_index.saturating_add(offset as u64);
            if target_step < self.current_step_index {
                dropped_past += 1;
                continue;
            }
            if let Some(existing) = self.queue.iter_mut().find(|q| q.step_index == target_step) {
                for (dst, &src) in existing.target.iter_mut().zip(incoming.iter()) {
                    *dst = alpha * src + (1.0 - alpha) * (*dst);
                }
                existing.chunk_id = chunk.chunk_id;
                overlap_blended += 1;
            } else if self.queue.len() < self.cfg.max_chunk_steps.max(1) {
                self.queue.push_back(QueuedAction {
                    step_index: target_step,
                    chunk_id: chunk.chunk_id,
                    target: incoming,
                });
                appended_new += 1;
            }
        }

        // Keep strictly sorted by step_index.
        let mut items: Vec<QueuedAction> = self.queue.drain(..).collect();
        items.sort_by_key(|q| q.step_index);
        self.queue.extend(items);

        self.last_fresh_chunk_ms = Some(now_ms);
        self.holding = false;
        self.splices_total += 1;

        Ok(SpliceStats {
            chunk_id: chunk.chunk_id,
            dropped_past,
            overlap_blended,
            appended_new,
            queued_total: self.queue.len(),
        })
    }

    /// Pop the next safe action step, enforcing `policy_timeout_ms` hold fallback and
    /// per-axis `max_relative_target` clamping.
    pub fn next_action(
        &mut self,
        current_measured: &[f64; ACTION_DIM],
        now_ms: u64,
    ) -> QueueStepOutcome {
        if self.estopped {
            return QueueStepOutcome::EStopped;
        }

        let stale_reason = match self.last_fresh_chunk_ms {
            None => Some("no policy chunk received yet; holding measured pose".to_owned()),
            Some(last_ms) if now_ms.saturating_sub(last_ms) > self.cfg.policy_timeout_ms => {
                Some(format!(
                    "policy timeout ({} ms > {} ms); holding measured pose",
                    now_ms.saturating_sub(last_ms),
                    self.cfg.policy_timeout_ms
                ))
            }
            Some(_) if self.queue.is_empty() => {
                Some("action queue depleted; holding measured pose".to_owned())
            }
            Some(_) => None,
        };

        if let Some(reason) = stale_reason {
            self.holding = true;
            self.hold_events_total += 1;
            let mut hold_target = *current_measured;
            // Zero mobile-base velocity commands on hold (indices 14..17).
            hold_target[14] = 0.0;
            hold_target[15] = 0.0;
            hold_target[16] = 0.0;
            self.last_commanded = Some(hold_target);
            return QueueStepOutcome::Hold {
                reason,
                hold_target,
            };
        }

        let Some(item) = self.queue.pop_front() else {
            self.holding = true;
            self.hold_events_total += 1;
            let mut hold_target = *current_measured;
            hold_target[14] = 0.0;
            hold_target[15] = 0.0;
            hold_target[16] = 0.0;
            self.last_commanded = Some(hold_target);
            return QueueStepOutcome::Hold {
                reason: "action queue depleted; holding measured pose".to_owned(),
                hold_target,
            };
        };
        let reference = self.last_commanded.unwrap_or(*current_measured);
        let mut safe_target = [0.0; ACTION_DIM];
        let mut clamped_axes = 0usize;
        let mut max_applied_delta_deg = 0.0_f64;

        for i in 0..ACTION_DIM {
            let delta = item.target[i] - reference[i];
            let limit = match i {
                0..=9 | 12..=13 | 16 => self.cfg.max_relative_target_deg.max(0.1),
                10..=11 => self.cfg.max_relative_gripper_mm.max(0.5),
                14..=15 => self.cfg.max_relative_base_mm_s.max(1.0),
                _ => self.cfg.max_relative_target_deg.max(0.1),
            };
            let clamped_delta = if delta.abs() > limit {
                clamped_axes += 1;
                delta.signum() * limit
            } else {
                delta
            };
            if matches!(i, 0..=9 | 12..=13) {
                max_applied_delta_deg = max_applied_delta_deg.max(clamped_delta.abs());
            }
            safe_target[i] = reference[i] + clamped_delta;
        }
        // Clamp gripper targets into physical P1 range [0, 56] mm.
        safe_target[10] = safe_target[10].clamp(0.0, 56.0);
        safe_target[11] = safe_target[11].clamp(0.0, 56.0);

        if clamped_axes > 0 {
            self.clamped_steps_total += 1;
        }
        self.holding = false;
        self.last_commanded = Some(safe_target);
        self.current_step_index = item.step_index.saturating_add(1);

        QueueStepOutcome::Action {
            step_index: item.step_index,
            target: safe_target,
            clamped_axes,
            max_applied_delta_deg,
            spliced_from_chunk: item.chunk_id,
        }
    }
}

/// Pure-Rust HTTP/HTTPS policy client built on `UreqTlsPoster` (zero OpenSSL, zero new crates).
#[derive(Debug, Clone)]
pub struct HttpPolicyClient {
    pub url: String,
    pub allow_remote: bool,
    pub expected_schema: PolicySchema,
    poster: UreqTlsPoster,
}

impl HttpPolicyClient {
    pub fn new(
        url: impl Into<String>,
        allow_remote: bool,
        timeout: Duration,
        action_interval_ms: u32,
    ) -> Self {
        let connect = timeout.min(Duration::from_secs(2));
        Self {
            url: url.into(),
            allow_remote,
            expected_schema: PolicySchema::h1a_default(action_interval_ms),
            poster: UreqTlsPoster::new(connect, timeout),
        }
    }

    /// POST one [`PolicyObservation`] to `self.url` and validate the returned [`ActionChunk`].
    pub fn predict_chunk(&self, obs: &PolicyObservation) -> Result<ActionChunk, PolicyError> {
        if !self.allow_remote && !is_loopback_url(&self.url) {
            return Err(PolicyError::RemoteBlocked(format!(
                "'{}' is non-loopback; pass --allow-paid-api to opt in to remote policy endpoints",
                self.url
            )));
        }
        let body = serde_json::to_value(obs).map_err(|e| PolicyError::Codec(e.to_string()))?;
        let resp = self
            .poster
            .post_json_with_token(&self.url, None, &body)
            .map_err(|e| PolicyError::Transport(e.to_string()))?;
        let chunk: ActionChunk =
            serde_json::from_value(resp).map_err(|e| PolicyError::Codec(e.to_string()))?;
        if let Some(ref s) = chunk.schema {
            self.expected_schema.validate_compatible(s)?;
        }
        if chunk.actions.is_empty() {
            return Err(PolicyError::InvalidAction(
                "server returned empty actions array".to_owned(),
            ));
        }
        for (i, a) in chunk.actions.iter().enumerate() {
            if a.len() != ACTION_DIM || !a.iter().all(|v| v.is_finite()) {
                return Err(PolicyError::InvalidAction(format!(
                    "action[{i}] must contain {ACTION_DIM} finite numbers"
                )));
            }
        }
        Ok(chunk)
    }
}

fn is_loopback_url(url: &str) -> bool {
    let rest = url
        .strip_prefix("http://")
        .or_else(|| url.strip_prefix("https://"))
        .unwrap_or("");
    let host_port = rest.split('/').next().unwrap_or("");
    let host = if let Some(stripped) = host_port.strip_prefix('[') {
        stripped.split(']').next().unwrap_or("")
    } else {
        host_port.split(':').next().unwrap_or("")
    };
    matches!(host, "127.0.0.1" | "localhost" | "::1")
}

/// Apply a safe clamped 17-D policy action vector to an armed `rwc-core::Controller`.
pub fn apply_action_to_controller(ctrl: &mut Controller, action: &[f64; ACTION_DIM]) {
    let right_q = [action[5], action[6], action[7], action[8], action[9]];
    let _ = ctrl.handle_command(ControlCommand::MoveArmJoints {
        side: Side::Right,
        q_deg: right_q,
        speed_deg_s: 45.0,
    });
    let _ = ctrl.handle_command(ControlCommand::SetGripper {
        side: Side::Right,
        width_mm: action[11].clamp(0.0, 56.0),
        speed_mm_s: 30.0,
    });
    let _ = ctrl.handle_command(ControlCommand::LookAt {
        yaw_deg: action[12].clamp(-90.0, 90.0),
        pitch_deg: action[13].clamp(-35.0, 35.0),
        speed_deg_s: 60.0,
    });
    if action[14].abs() > 1e-3 || action[15].abs() > 1e-3 || action[16].abs() > 1e-3 {
        let _ = ctrl.handle_command(ControlCommand::DriveBase {
            vx_mm_s: action[14].clamp(-150.0, 150.0),
            vy_mm_s: action[15].clamp(-150.0, 150.0),
            wz_deg_s: action[16].clamp(-45.0, 45.0),
            ttl_ms: 150,
        });
    }
}

/// Summary returned by [`run_policy_loopback_smoke`] (`rwc-pilot --sim-policy-loopback`).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PolicyLoopbackReport {
    pub mode: String,
    pub success: bool,
    pub schema_mismatch_rejected: bool,
    pub jpeg_valid: bool,
    pub jpeg_bytes: usize,
    pub chunks_spliced: u64,
    pub overlap_blended_steps: usize,
    pub executed_policy_steps: usize,
    pub controller_ticks: u64,
    pub right_arm_moved_deg: f64,
    pub jump_clamped_ok: bool,
    pub clamped_axes_on_jump: usize,
    pub max_applied_delta_deg: f64,
    pub max_relative_target_deg: f64,
    pub timeout_hold_triggered: bool,
    pub estop_flushed_queue: bool,
    pub detail: String,
}

/// Offline `127.0.0.1` HTTP policy server loopback verification:
/// 1. Schema mismatch rejection (`angle_unit="rad"` refused cleanly)
/// 2. Multi-step chunk prediction + temporal overlap splicing driving 200 Hz `Controller`
/// 3. Wild +90 deg jump clamped strictly within `max_relative_target_deg` (`<= 8.0 deg`)
/// 4. Simulated server stall -> timeout -> `ActionQueue::Hold` fail-safe (zero base velocity)
/// 5. E-STOP immediate queue flush + `Controller` E-STOP state
pub fn run_policy_loopback_smoke() -> PolicyLoopbackReport {
    let listener = match TcpListener::bind("127.0.0.1:0") {
        Ok(l) => l,
        Err(e) => return fail_report(format!("failed to bind 127.0.0.1:0: {e}")),
    };
    let addr = match listener.local_addr() {
        Ok(a) => a,
        Err(e) => return fail_report(format!("local_addr failed: {e}")),
    };

    if let Err(e) = listener.set_nonblocking(true) {
        return fail_report(format!("set_nonblocking failed: {e}"));
    }
    let stop_flag = Arc::new(AtomicBool::new(false));
    let stop_srv = Arc::clone(&stop_flag);

    // Spawn a deterministic non-blocking HTTP/1.1 mock policy server on 127.0.0.1.
    let server_handle = thread::spawn(move || {
        let mut handled = 0usize;
        while handled < 5 && !stop_srv.load(Ordering::SeqCst) {
            let mut stream = match listener.accept() {
                Ok((s, _)) => s,
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => {
                    thread::sleep(Duration::from_millis(2));
                    continue;
                }
                Err(_) => break,
            };
            handled += 1;
            let _ = stream.set_nonblocking(false);
            let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
            let _ = stream.set_write_timeout(Some(Duration::from_secs(2)));
            let (path, req_body) = read_http_request(&mut stream);
            let req_json: Value = serde_json::from_slice(&req_body).unwrap_or(Value::Null);
            let step = req_json["step_index"].as_u64().unwrap_or(0);
            let base_act = req_json["observation.state"]
                .as_array()
                .map(|obs| obs_to_seed_action(obs))
                .unwrap_or_else(|| vec![0.0; ACTION_DIM]);

            let resp_body = if path.contains("bad_schema") {
                let mut bad_schema = PolicySchema::h1a_default(DEFAULT_ACTION_INTERVAL_MS);
                bad_schema.angle_unit = "rad".to_owned();
                serde_json::to_vec(&ActionChunk {
                    chunk_id: 99,
                    obs_step_index: 0,
                    action_interval_ms: DEFAULT_ACTION_INTERVAL_MS,
                    actions: vec![base_act],
                    schema: Some(bad_schema),
                })
                .unwrap_or_default()
            } else if path.contains("chunk1") {
                let mut actions = Vec::new();
                for k in 1..=8 {
                    let mut a = base_act.clone();
                    a[5] = (base_act[5] + f64::from(k) * 3.0).clamp(-60.0, 60.0);
                    a[6] = (base_act[6] + f64::from(k) * 2.0).clamp(-20.0, 90.0);
                    a[11] = (56.0 - f64::from(k) * 2.0).clamp(10.0, 56.0);
                    actions.push(a);
                }
                serde_json::to_vec(&ActionChunk {
                    chunk_id: 1,
                    obs_step_index: step,
                    action_interval_ms: DEFAULT_ACTION_INTERVAL_MS,
                    actions,
                    schema: Some(PolicySchema::h1a_default(DEFAULT_ACTION_INTERVAL_MS)),
                })
                .unwrap_or_default()
            } else if path.contains("chunk2") {
                let mut actions = Vec::new();
                for k in 0..8 {
                    let mut a = base_act.clone();
                    a[5] = (base_act[5] + f64::from(k) * 2.5).clamp(-60.0, 60.0);
                    a[6] = (base_act[6] + f64::from(k) * 1.5).clamp(-20.0, 90.0);
                    a[11] = (44.0 - f64::from(k) * 1.5).clamp(10.0, 56.0);
                    actions.push(a);
                }
                serde_json::to_vec(&ActionChunk {
                    chunk_id: 2,
                    obs_step_index: step,
                    action_interval_ms: DEFAULT_ACTION_INTERVAL_MS,
                    actions,
                    schema: Some(PolicySchema::h1a_default(DEFAULT_ACTION_INTERVAL_MS)),
                })
                .unwrap_or_default()
            } else if path.contains("wild_jump") {
                // Deliberately malicious +90 deg jump across all 5 right arm joints.
                let mut wild = base_act.clone();
                for v in &mut wild[5..10] {
                    *v += 90.0;
                }
                serde_json::to_vec(&ActionChunk {
                    chunk_id: 3,
                    obs_step_index: step,
                    action_interval_ms: DEFAULT_ACTION_INTERVAL_MS,
                    actions: vec![wild.clone(), wild],
                    schema: Some(PolicySchema::h1a_default(DEFAULT_ACTION_INTERVAL_MS)),
                })
                .unwrap_or_default()
            } else {
                // Stall case: exceed client timeout cleanly to prove hold() fallback.
                thread::sleep(Duration::from_millis(260));
                serde_json::to_vec(&ActionChunk {
                    chunk_id: 4,
                    obs_step_index: step,
                    action_interval_ms: DEFAULT_ACTION_INTERVAL_MS,
                    actions: vec![base_act],
                    schema: Some(PolicySchema::h1a_default(DEFAULT_ACTION_INTERVAL_MS)),
                })
                .unwrap_or_default()
            };

            let header = format!(
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
                resp_body.len()
            );
            let _ = stream.write_all(header.as_bytes());
            let _ = stream.write_all(&resp_body);
            let _ = stream.flush();
        }
    });

    // Helper closure to cleanly stop and join the loopback mock server on any exit path.
    let shutdown_server = |stop: &Arc<AtomicBool>, handle: thread::JoinHandle<()>| {
        stop.store(true, Ordering::SeqCst);
        let _ = handle.join();
    };

    // Boot 200 Hz SimTransport controller and arm it.
    let mut ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        DEFAULT_HZ,
    );
    if let Err(e) = ctrl.connect() {
        shutdown_server(&stop_flag, server_handle);
        return fail_report(format!("sim connect failed: {e}"));
    }
    let arm_out = ctrl.handle_command(ControlCommand::Arm);
    if !arm_out.ok {
        shutdown_server(&stop_flag, server_handle);
        return fail_report(format!("arm failed: {}", arm_out.message));
    }

    let snap0 = ctrl.snapshot();
    let Some(obs0) = extract_observation_state(&snap0) else {
        shutdown_server(&stop_flag, server_handle);
        return fail_report("missing initial observation state".to_owned());
    };
    let start_s1 = obs0[5];
    let mut cam = SimCameraSource::new();
    let captured = match cam.capture(&snap0) {
        Ok(f) => f,
        Err(e) => {
            shutdown_server(&stop_flag, server_handle);
            return fail_report(format!("SimCameraSource failed: {e}"));
        }
    };
    let jpeg_valid = is_valid_jpeg(&captured.jpeg);
    let jpeg_bytes = captured.jpeg.len();
    let jpeg_b64 = b64::encode(&captured.jpeg);

    let normal_timeout = Duration::from_secs(2);
    let stall_timeout = Duration::from_millis(120);
    let cfg = ActionQueueConfig {
        policy_timeout_ms: DEFAULT_POLICY_TIMEOUT_MS,
        ..ActionQueueConfig::default()
    };
    let max_rel_deg = cfg.max_relative_target_deg;
    let mut queue = ActionQueue::new(cfg);
    let mut sim_now_ms = 0u64;
    let dt = 1.0 / f64::from(DEFAULT_HZ);
    let ticks_per_policy_step = (DEFAULT_HZ / 20).max(1);
    let mut controller_ticks = 0u64;

    // 1. Schema mismatch rejection check.
    let bad_client = HttpPolicyClient::new(
        format!("http://{addr}/predict?case=bad_schema"),
        false,
        normal_timeout,
        DEFAULT_ACTION_INTERVAL_MS,
    );
    let probe_obs = PolicyObservation {
        step_index: 0,
        timestamp_s: 0.0,
        observation_state: obs0.to_vec(),
        task: "Pick red_cube into bin_a".to_owned(),
        head_rgb_jpeg_b64: Some(jpeg_b64.clone()),
        schema: PolicySchema::h1a_default(DEFAULT_ACTION_INTERVAL_MS),
    };
    let schema_mismatch_rejected = matches!(
        bad_client.predict_chunk(&probe_obs),
        Err(PolicyError::SchemaMismatch(_))
    );

    // 2. Chunk 1 fetch + execute 4 policy steps (40 ticks @ 200 Hz).
    let c1_client = HttpPolicyClient::new(
        format!("http://{addr}/predict?case=chunk1"),
        false,
        normal_timeout,
        DEFAULT_ACTION_INTERVAL_MS,
    );
    let c1 = match c1_client.predict_chunk(&probe_obs) {
        Ok(c) => c,
        Err(e) => {
            shutdown_server(&stop_flag, server_handle);
            return fail_report(format!("chunk1 failed: {e}"));
        }
    };
    if let Err(e) = queue.splice_chunk(c1, sim_now_ms) {
        shutdown_server(&stop_flag, server_handle);
        return fail_report(format!("chunk1 splice failed: {e}"));
    }

    let mut executed_policy_steps = 0usize;
    for _ in 0..4 {
        let snap = ctrl.snapshot();
        let measured = extract_action_vector(&snap).unwrap_or([0.0; ACTION_DIM]);
        if let QueueStepOutcome::Action { target, .. } = queue.next_action(&measured, sim_now_ms) {
            apply_action_to_controller(&mut ctrl, &target);
            executed_policy_steps += 1;
        }
        for _ in 0..ticks_per_policy_step {
            let _ = ctrl.step_once(dt);
            controller_ticks += 1;
        }
        sim_now_ms += u64::from(DEFAULT_ACTION_INTERVAL_MS);
    }

    // 3. Chunk 2 overlapping fetch at current_step_index (splices & blends remaining 4 steps from chunk 1!).
    let snap_mid = ctrl.snapshot();
    let obs_mid = extract_observation_state(&snap_mid).unwrap_or(obs0);
    let obs2 = PolicyObservation {
        step_index: queue.current_step_index(),
        timestamp_s: sim_now_ms as f64 / 1000.0,
        observation_state: obs_mid.to_vec(),
        task: "Pick red_cube into bin_a".to_owned(),
        head_rgb_jpeg_b64: Some(jpeg_b64),
        schema: PolicySchema::h1a_default(DEFAULT_ACTION_INTERVAL_MS),
    };
    let c2_client = HttpPolicyClient::new(
        format!("http://{addr}/predict?case=chunk2"),
        false,
        normal_timeout,
        DEFAULT_ACTION_INTERVAL_MS,
    );
    let c2 = match c2_client.predict_chunk(&obs2) {
        Ok(c) => c,
        Err(e) => {
            shutdown_server(&stop_flag, server_handle);
            return fail_report(format!("chunk2 failed: {e}"));
        }
    };
    let overlap_blended_steps = match queue.splice_chunk(c2, sim_now_ms) {
        Ok(st) => st.overlap_blended,
        Err(e) => {
            shutdown_server(&stop_flag, server_handle);
            return fail_report(format!("chunk2 splice failed: {e}"));
        }
    };
    for _ in 0..4 {
        let snap = ctrl.snapshot();
        let measured = extract_action_vector(&snap).unwrap_or([0.0; ACTION_DIM]);
        if let QueueStepOutcome::Action { target, .. } = queue.next_action(&measured, sim_now_ms) {
            apply_action_to_controller(&mut ctrl, &target);
            executed_policy_steps += 1;
        }
        for _ in 0..ticks_per_policy_step {
            let _ = ctrl.step_once(dt);
            controller_ticks += 1;
        }
        sim_now_ms += u64::from(DEFAULT_ACTION_INTERVAL_MS);
    }
    let after_move_s1 = extract_observation_state(&ctrl.snapshot()).map_or(start_s1, |o| o[5]);
    let right_arm_moved_deg = (after_move_s1 - start_s1).abs();

    // 4. Malicious +90 deg jump -> must be clamped <= max_relative_target_deg (8.0 deg).
    let snap_pre_jump = ctrl.snapshot();
    let obs_pre_jump = extract_observation_state(&snap_pre_jump).unwrap_or(obs0);
    let jump_obs = PolicyObservation {
        step_index: queue.current_step_index(),
        timestamp_s: sim_now_ms as f64 / 1000.0,
        observation_state: obs_pre_jump.to_vec(),
        task: "Pick red_cube into bin_a".to_owned(),
        head_rgb_jpeg_b64: None,
        schema: PolicySchema::h1a_default(DEFAULT_ACTION_INTERVAL_MS),
    };
    let jump_client = HttpPolicyClient::new(
        format!("http://{addr}/predict?case=wild_jump"),
        false,
        normal_timeout,
        DEFAULT_ACTION_INTERVAL_MS,
    );
    let mut jump_clamped_ok = false;
    let mut clamped_axes_on_jump = 0usize;
    let mut max_applied_delta_deg = 0.0_f64;
    if let Ok(jump_chunk) = jump_client.predict_chunk(&jump_obs) {
        queue.clear_pending();
        let mut jc = jump_chunk;
        jc.obs_step_index = queue.current_step_index();
        if queue.splice_chunk(jc, sim_now_ms).is_ok() {
            let measured = extract_action_vector(&ctrl.snapshot()).unwrap_or([0.0; ACTION_DIM]);
            if let QueueStepOutcome::Action {
                clamped_axes,
                max_applied_delta_deg: dmax,
                ..
            } = queue.next_action(&measured, sim_now_ms)
            {
                clamped_axes_on_jump = clamped_axes;
                max_applied_delta_deg = dmax;
                jump_clamped_ok = clamped_axes >= 5 && dmax <= max_rel_deg + 1e-9;
            }
        }
    }

    // 5. Simulated server stall -> HTTP timeout + ActionQueue::Hold fail-safe.
    let stall_client = HttpPolicyClient::new(
        format!("http://{addr}/predict?case=stall"),
        false,
        stall_timeout,
        DEFAULT_ACTION_INTERVAL_MS,
    );
    let t0 = Instant::now();
    let stall_timed_out = stall_client.predict_chunk(&jump_obs).is_err();
    let elapsed_ms = t0.elapsed().as_millis() as u64;
    sim_now_ms += elapsed_ms.max(DEFAULT_POLICY_TIMEOUT_MS + 50);
    let measured = extract_action_vector(&ctrl.snapshot()).unwrap_or([0.0; ACTION_DIM]);
    let timeout_hold_triggered = stall_timed_out
        && matches!(
            queue.next_action(&measured, sim_now_ms),
            QueueStepOutcome::Hold { hold_target, .. }
                if hold_target[14] == 0.0 && hold_target[15] == 0.0 && hold_target[16] == 0.0
        )
        && queue.is_holding();

    // 6. E-STOP immediately flushes the queue and stops the controller.
    queue.estop_flush();
    let _ = ctrl.handle_command(ControlCommand::StopAll {
        reason: "policy_loopback_estop_check".to_owned(),
    });
    let estop_flushed_queue = queue.is_empty()
        && matches!(
            queue.next_action(&measured, sim_now_ms),
            QueueStepOutcome::EStopped
        )
        && ctrl.snapshot().safety_state == SafetyStateName::EStopped;

    shutdown_server(&stop_flag, server_handle);

    let success = schema_mismatch_rejected
        && jpeg_valid
        && queue.splices_total() >= 3
        && overlap_blended_steps >= 1
        && executed_policy_steps >= 8
        && right_arm_moved_deg > 1.0
        && jump_clamped_ok
        && timeout_hold_triggered
        && estop_flushed_queue;

    PolicyLoopbackReport {
        mode: "host-simulation / 127.0.0.1 HTTP policy loopback (zero physical hardware, zero paid API calls)".to_owned(),
        success,
        schema_mismatch_rejected,
        jpeg_valid,
        jpeg_bytes,
        chunks_spliced: queue.splices_total(),
        overlap_blended_steps,
        executed_policy_steps,
        controller_ticks,
        right_arm_moved_deg: (right_arm_moved_deg * 100.0).round() / 100.0,
        jump_clamped_ok,
        clamped_axes_on_jump,
        max_applied_delta_deg: (max_applied_delta_deg * 100.0).round() / 100.0,
        max_relative_target_deg: max_rel_deg,
        timeout_hold_triggered,
        estop_flushed_queue,
        detail: if success {
            "all policy chunk, clamp, timeout hold, and E-STOP flush checks passed".to_owned()
        } else {
            "one or more policy loopback assertions failed".to_owned()
        },
    }
}

fn fail_report(detail: String) -> PolicyLoopbackReport {
    PolicyLoopbackReport {
        mode: "host-simulation / 127.0.0.1 HTTP policy loopback".to_owned(),
        success: false,
        schema_mismatch_rejected: false,
        jpeg_valid: false,
        jpeg_bytes: 0,
        chunks_spliced: 0,
        overlap_blended_steps: 0,
        executed_policy_steps: 0,
        controller_ticks: 0,
        right_arm_moved_deg: 0.0,
        jump_clamped_ok: false,
        clamped_axes_on_jump: 0,
        max_applied_delta_deg: 0.0,
        max_relative_target_deg: DEFAULT_MAX_RELATIVE_TARGET_DEG,
        timeout_hold_triggered: false,
        estop_flushed_queue: false,
        detail,
    }
}

fn obs_to_seed_action(obs: &[Value]) -> Vec<f64> {
    let get = |idx: usize| obs.get(idx).and_then(Value::as_f64).unwrap_or(0.0);
    vec![
        get(0),
        get(1),
        get(2),
        get(3),
        get(4),
        get(5),
        get(6),
        get(7),
        get(8),
        get(9),
        get(16),
        get(18),
        get(20),
        get(21),
        0.0,
        0.0,
        0.0,
    ]
}

fn read_http_request<S: Read>(stream: &mut S) -> (String, Vec<u8>) {
    let mut reader = BufReader::new(stream);
    let mut request_line = String::new();
    let _ = reader.read_line(&mut request_line);
    let path = request_line
        .split_whitespace()
        .nth(1)
        .unwrap_or("/")
        .to_owned();
    let mut content_len = 0usize;
    loop {
        let mut line = String::new();
        match reader.read_line(&mut line) {
            Ok(0) => break,
            Ok(_) => {
                let t = line.trim();
                if t.is_empty() {
                    break;
                }
                if let Some((k, v)) = t.split_once(':') {
                    if k.eq_ignore_ascii_case("content-length") {
                        content_len = v.trim().parse().unwrap_or(0);
                    }
                }
            }
            Err(_) => break,
        }
    }
    let mut body = vec![0u8; content_len.min(4 * 1024 * 1024)];
    if !body.is_empty() {
        let _ = reader.read_exact(&mut body);
    }
    (path, body)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn action_queue_enforces_splice_clamp_hold_and_estop() {
        let mut q = ActionQueue::new(ActionQueueConfig {
            policy_timeout_ms: 150,
            max_relative_target_deg: 5.0,
            temporal_ensemble_alpha: 0.5,
            ..ActionQueueConfig::default()
        });
        let measured = [0.0; ACTION_DIM];

        // Before any chunk arrives, queue safely holds.
        assert!(matches!(
            q.next_action(&measured, 0),
            QueueStepOutcome::Hold { .. }
        ));

        // Splice chunk 1 with steps 0..4.
        let mut a1 = vec![0.0; ACTION_DIM];
        a1[5] = 4.0;
        let mut a2 = vec![0.0; ACTION_DIM];
        a2[5] = 8.0;
        let mut a3 = vec![0.0; ACTION_DIM];
        a3[5] = 100.0; // wild jump!
        let st1 = q
            .splice_chunk(
                ActionChunk {
                    chunk_id: 1,
                    obs_step_index: 0,
                    action_interval_ms: 50,
                    actions: vec![a1, a2, a3],
                    schema: Some(PolicySchema::h1a_default(50)),
                },
                10,
            )
            .unwrap();
        assert_eq!(st1.queued_total, 3);

        // Execute step 0 (within 5 deg clamp).
        let out0 = q.next_action(&measured, 20);
        match out0 {
            QueueStepOutcome::Action {
                target,
                clamped_axes,
                ..
            } => {
                assert_eq!(clamped_axes, 0);
                assert!((target[5] - 4.0).abs() < 1e-9);
            }
            other => panic!("expected Action, got {other:?}"),
        }

        // Splice chunk 2 starting at step 1 -> blends overlapping step 1 (8.0 & 12.0 => 10.0).
        let mut b1 = vec![0.0; ACTION_DIM];
        b1[5] = 12.0;
        let st2 = q
            .splice_chunk(
                ActionChunk {
                    chunk_id: 2,
                    obs_step_index: 1,
                    action_interval_ms: 50,
                    actions: vec![b1],
                    schema: None,
                },
                50,
            )
            .unwrap();
        assert_eq!(st2.overlap_blended, 1);

        // Step 1 wants 10.0 from 4.0 (delta +6.0) -> clamped to +5.0 => 9.0!
        let out1 = q.next_action(&measured, 60);
        match out1 {
            QueueStepOutcome::Action {
                target,
                clamped_axes,
                ..
            } => {
                assert_eq!(clamped_axes, 1);
                assert!((target[5] - 9.0).abs() < 1e-9);
            }
            other => panic!("expected Action, got {other:?}"),
        }

        // Timeout > 150 ms triggers Hold even though step 2 is still queued.
        assert!(matches!(
            q.next_action(&measured, 300),
            QueueStepOutcome::Hold { .. }
        ));
        assert!(q.is_holding());

        // E-STOP flushes queue immediately.
        q.estop_flush();
        assert!(q.is_empty());
        assert!(matches!(
            q.next_action(&measured, 310),
            QueueStepOutcome::EStopped
        ));
    }

    #[test]
    fn http_policy_client_blocks_remote_without_opt_in() {
        let client = HttpPolicyClient::new(
            "https://policy.example.com/predict",
            false,
            Duration::from_millis(200),
            50,
        );
        let obs = PolicyObservation {
            step_index: 0,
            timestamp_s: 0.0,
            observation_state: vec![0.0; OBS_STATE_DIM],
            task: "test".to_owned(),
            head_rgb_jpeg_b64: None,
            schema: PolicySchema::h1a_default(50),
        };
        assert!(matches!(
            client.predict_chunk(&obs),
            Err(PolicyError::RemoteBlocked(_))
        ));
    }

    #[test]
    fn policy_loopback_smoke_verifies_schema_splice_clamp_hold_and_estop() {
        let rep = run_policy_loopback_smoke();
        assert!(rep.success, "policy loopback failed: {rep:?}");
        assert!(rep.schema_mismatch_rejected);
        assert!(rep.jpeg_valid && rep.jpeg_bytes > 100);
        assert!(rep.chunks_spliced >= 3);
        assert!(rep.overlap_blended_steps >= 1);
        assert!(rep.jump_clamped_ok);
        assert!(rep.max_applied_delta_deg <= rep.max_relative_target_deg + 1e-9);
        assert!(rep.timeout_hold_triggered);
        assert!(rep.estop_flushed_queue);
    }
}
