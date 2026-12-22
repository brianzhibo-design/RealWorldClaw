//! Brain-agnostic adapter trait and strict paid-API gate.
//!
//! No cloud adapter may send a request unless BOTH `--allow-paid-api` (`allow_paid_api = true`)
//! AND the provider's environment variable are explicitly present. Keys are never logged.

use std::fmt;

use rwc_core::{ArmState, BrainKind, GripperState, RobotSnapshot};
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

/// Compact deterministic state summary embedded in VLM prompts. Every measured value reads
/// `UNKNOWN` or `STALE` while there is no current reading of it.
pub fn compact_state_summary(s: &RobotSnapshot) -> String {
    let tcp = |a: &ArmState| {
        a.feedback
            .show(a.tcp_mm, |[x, y, z]| format!("({x:.0},{y:.0},{z:.0})mm"))
    };
    let grip = |g: &GripperState| {
        g.feedback.show(Some(g), |g| {
            format!(
                "{:.0}mm/{:.1}N({}/{:.0}N)",
                g.width_mm,
                g.force_n,
                g.kit.as_str(),
                g.force_cap_n
            )
        })
    };
    let base = s.base.feedback;
    let mut out = format!(
        "state={} flags={:?} sim={} hz={:.0} vbat={:.1}V tilt={} L_tcp={} R_tcp={} \
         L_grip={} R_grip={} neck={} base_v={} odom={}",
        s.safety_state.banner(),
        s.safety_flags,
        s.simulation,
        s.metrics.actual_hz,
        s.vbat_v,
        base.show(Some(s.base.tilt_deg), |t| format!("{t:.1}deg")),
        tcp(&s.left_arm),
        tcp(&s.right_arm),
        grip(&s.left_gripper),
        grip(&s.right_gripper),
        s.head
            .feedback
            .show(s.head.measured_deg(), |[yaw, pitch]| format!(
                "({yaw:.1},{pitch:.1})deg"
            )),
        base.show(Some(&s.base), |b| format!(
            "({:.0},{:.0},{:.0})",
            b.vx_mm_s, b.vy_mm_s, b.wz_deg_s
        )),
        base.show(Some(&s.base), |b| format!(
            "({:.0},{:.0},{:.0})",
            b.odom_x_mm, b.odom_y_mm, b.odom_yaw_deg
        )),
    );
    if !s.safety_reason.is_empty() {
        out.push_str(" reason=");
        out.push_str(&s.safety_reason);
    }
    out
}
