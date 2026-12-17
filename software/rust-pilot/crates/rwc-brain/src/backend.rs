//! Brain-agnostic adapter trait and strict paid-API gate.
//!
//! No cloud adapter may send a request unless BOTH `--allow-paid-api` (`allow_paid_api = true`)
//! AND the provider's environment variable are explicitly present. Keys are never logged.

use std::fmt;

use rwc_core::{BrainKind, RobotSnapshot};
use serde::{Deserialize, Serialize};
use serde_json::Value;

/// Tool schema description shared across MCP, `OpenAiTerraBackend`, `GeminiLiveBackend`,
/// and `OpenAiCompatBackend`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ToolSpec {
    pub name: String,
    pub description: String,
    pub input_schema: Value,
    pub read_only: bool,
    pub urgent: bool,
}

/// Optional camera frame passed into a brain backend.
#[derive(Debug, Clone)]
pub struct FrameInput {
    pub width: usize,
    pub height: usize,
    pub channels: usize,
    pub mime_type: String,
    /// Raw pixel bytes (`1`=gray, `3`=RGB, `4`=RGBA) used by `FrameDiffGate`.
    pub raw_pixels: Vec<u8>,
    /// Pre-encoded bytes (e.g. JPEG/PNG) sent to a multimodal backend if the gate opens.
    pub encoded_bytes: Vec<u8>,
}

/// Observation handed to a `BrainBackend`.
#[derive(Debug, Clone)]
pub struct BrainObservation {
    pub snapshot: RobotSnapshot,
    pub instruction: String,
    pub frame: Option<FrameInput>,
    pub t_ms: u64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ToolCall {
    pub id: String,
    pub name: String,
    pub arguments: Value,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct BrainAction {
    pub thought: String,
    pub tool_calls: Vec<ToolCall>,
    pub skipped_by_gate: bool,
}

/// Guard controlling paid cloud API usage. Never holds or prints secret values.
#[derive(Clone, Copy, PartialEq, Eq)]
pub struct PaidApiGate {
    pub allow_paid_api: bool,
    pub env_var: &'static str,
}

impl fmt::Debug for PaidApiGate {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("PaidApiGate")
            .field("allow_paid_api", &self.allow_paid_api)
            .field("env_var", &self.env_var)
            .finish()
    }
}

impl PaidApiGate {
    pub const fn new(allow_paid_api: bool, env_var: &'static str) -> Self {
        Self {
            allow_paid_api,
            env_var,
        }
    }

    pub fn check_env(&self) -> Result<(), BrainError> {
        let present = std::env::var_os(self.env_var).is_some_and(|v| !v.is_empty());
        self.check_with_presence(present)
    }

    pub fn check_with_presence(&self, env_present: bool) -> Result<(), BrainError> {
        if !self.allow_paid_api {
            return Err(BrainError::PaidApiDisabled(self.env_var));
        }
        if !env_present {
            return Err(BrainError::MissingApiKey(self.env_var));
        }
        Ok(())
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BrainError {
    PaidApiDisabled(&'static str),
    MissingApiKey(&'static str),
    RemoteHostBlocked(String),
    Codec(String),
    Http(String),
    TransportNotConfigured(&'static str),
}

impl fmt::Display for BrainError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::PaidApiDisabled(var) => write!(
                f,
                "paid cloud API blocked: pass --allow-paid-api and set {var} to enable"
            ),
            Self::MissingApiKey(var) => write!(f, "required environment variable {var} is not set"),
            Self::RemoteHostBlocked(host) => write!(
                f,
                "non-loopback endpoint '{host}' blocked without --allow-paid-api"
            ),
            Self::Codec(s) => write!(f, "brain codec error: {s}"),
            Self::Http(s) => write!(f, "brain HTTP error: {s}"),
            Self::TransportNotConfigured(name) => write!(
                f,
                "{name} ships an offline wire-JSON codec; attach a TLS transport implementation for live cloud calls"
            ),
        }
    }
}

impl std::error::Error for BrainError {}

/// Pluggable JSON transport for offline stubbing or custom TLS/HTTP wiring.
pub trait JsonPoster: Send {
    fn post_json(
        &mut self,
        url: &str,
        bearer_env: Option<&str>,
        body: &Value,
    ) -> Result<Value, BrainError>;
}

/// Unified interface implemented by every brain backend (`Skydive`, `GPT-6.1 Terra`,
/// `Gemini Live`, and local OpenAI-compatible VLMs).
pub trait BrainBackend: Send {
    fn name(&self) -> &str;
    fn kind(&self) -> BrainKind;
    fn is_paid(&self) -> bool;

    /// Build the vendor-specific JSON payload (without performing any network I/O).
    fn build_request_json(
        &mut self,
        obs: &BrainObservation,
        tools: &[ToolSpec],
    ) -> Result<Option<Value>, BrainError>;

    /// Parse a vendor-specific JSON response into normalized [`BrainAction`].
    fn parse_response_json(&self, response: &Value) -> Result<BrainAction, BrainError>;
}

/// Compact deterministic state summary embedded in VLM prompts.
pub fn compact_state_summary(s: &RobotSnapshot) -> String {
    format!(
        "state={} flags={:?} sim={} hz={:.0} vbat={:.1}V tilt={:.1}deg \
         L_tcp=({:.0},{:.0},{:.0})mm R_tcp=({:.0},{:.0},{:.0})mm \
         L_grip={:.0}mm/{:.1}N({}/{:.0}N) R_grip={:.0}mm/{:.1}N({}/{:.0}N) \
         neck=({:.1},{:.1})deg base_v=({:.0},{:.0},{:.0}) odom=({:.0},{:.0},{:.0})",
        s.safety_state.banner(),
        s.safety_flags,
        s.simulation,
        s.metrics.actual_hz,
        s.vbat_v,
        s.base.tilt_deg,
        s.left_arm.tcp_mm[0],
        s.left_arm.tcp_mm[1],
        s.left_arm.tcp_mm[2],
        s.right_arm.tcp_mm[0],
        s.right_arm.tcp_mm[1],
        s.right_arm.tcp_mm[2],
        s.left_gripper.width_mm,
        s.left_gripper.force_n,
        s.left_gripper.kit.as_str(),
        s.left_gripper.force_cap_n,
        s.right_gripper.width_mm,
        s.right_gripper.force_n,
        s.right_gripper.kit.as_str(),
        s.right_gripper.force_cap_n,
        s.head.yaw_deg,
        s.head.pitch_deg,
        s.base.vx_mm_s,
        s.base.vy_mm_s,
        s.base.wz_deg_s,
        s.base.odom_x_mm,
        s.base.odom_y_mm,
        s.base.odom_yaw_deg,
    )
}
