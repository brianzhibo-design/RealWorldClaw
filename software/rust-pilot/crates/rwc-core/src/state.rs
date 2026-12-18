//! Shared robot telemetry snapshot, command, and expression types.

use serde::{Deserialize, Serialize};

use crate::kin::Side;
use crate::scene::SceneSnapshot;
use crate::servo::TargetBox;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SafetyStateName {
    Disarmed,
    Armed,
    EStopped,
    Fault,
}

impl SafetyStateName {
    pub const fn banner(self) -> &'static str {
        match self {
            Self::Disarmed => "DISARMED",
            Self::Armed => "ARMED",
            Self::EStopped => "E-STOP",
            Self::Fault => "FAULT",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "lowercase")]
pub enum FingertipKit {
    #[default]
    Hard,
    FinRay,
}

impl FingertipKit {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Hard => "hard",
            Self::FinRay => "finray",
        }
    }

    pub const fn force_cap_n(self) -> f64 {
        match self {
            Self::Hard => 15.0,
            Self::FinRay => 8.0,
        }
    }

    pub const fn tcp_offset_mm(self) -> f64 {
        match self {
            Self::Hard => 108.5,
            Self::FinRay => 120.0,
        }
    }
}

/// Face expressions for the 320x240 head display (JSON-line protocol in `rwc_h1a/face.py`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "lowercase")]
pub enum FaceExpr {
    #[default]
    Neutral,
    Happy,
    Speaking,
    Thinking,
    /// Operator-facing alias mapped to `"error"` on the `rwc-face` wire protocol.
    Alert,
    Surprised,
    Sad,
    Listening,
    Sleep,
    Error,
}

impl FaceExpr {
    pub fn parse(s: &str) -> Option<Self> {
        Some(match s.to_ascii_lowercase().as_str() {
            "neutral" => Self::Neutral,
            "happy" => Self::Happy,
            "speaking" => Self::Speaking,
            "thinking" => Self::Thinking,
            "alert" => Self::Alert,
            "surprised" => Self::Surprised,
            "sad" => Self::Sad,
            "listening" => Self::Listening,
            "sleep" => Self::Sleep,
            "error" => Self::Error,
            _ => return None,
        })
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Neutral => "neutral",
            Self::Happy => "happy",
            Self::Speaking => "speaking",
            Self::Thinking => "thinking",
            Self::Alert => "alert",
            Self::Surprised => "surprised",
            Self::Sad => "sad",
            Self::Listening => "listening",
            Self::Sleep => "sleep",
            Self::Error => "error",
        }
    }

    /// Exact expression identifier expected by `firmware/head-display` / `rwc_h1a/face.py`.
    pub const fn wire_name(self) -> &'static str {
        match self {
            Self::Alert | Self::Error => "error",
            other => other.as_str(),
        }
    }

    /// Format the single-line JSON command for `/dev/rwc-face`.
    pub fn to_wire_json_line(self) -> String {
        format!("{{\"cmd\":\"expr\",\"name\":\"{}\"}}\n", self.wire_name())
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PortInfo {
    pub port: u8,
    pub name: String,
    pub kind: String,
    pub state: String,
    pub module_key: Option<String>,
    pub model: Option<String>,
    pub digest_hex: Option<String>,
    pub latched: bool,
    pub detail: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct ArmState {
    pub q_deg: [f64; 5],
    pub dq_deg_s: [f64; 5],
    pub target_deg: [f64; 5],
    pub tcp_mm: [f64; 3],
    pub elbow_mm: [f64; 3],
    pub wrist_mm: [f64; 3],
    pub tool_offset_mm: f64,
    pub moving: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct GripperState {
    pub width_mm: f64,
    pub force_n: f64,
    pub force_cap_n: f64,
    pub holding: bool,
    pub kit: FingertipKit,
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize, Default)]
pub struct BaseState {
    pub odom_x_mm: f64,
    pub odom_y_mm: f64,
    pub odom_yaw_deg: f64,
    pub vx_mm_s: f64,
    pub vy_mm_s: f64,
    pub wz_deg_s: f64,
    pub tilt_deg: f64,
    pub wheel_rim_mm_s: [f64; 4],
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize, Default)]
pub struct HeadState {
    pub yaw_deg: f64,
    pub pitch_deg: f64,
    pub face: FaceExpr,
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize, Default)]
pub struct LoopMetrics {
    pub target_hz: u32,
    pub actual_hz: f64,
    pub tick_count: u64,
    pub jitter_p50_us: f64,
    pub jitter_p95_us: f64,
    pub jitter_p99_us: f64,
    pub jitter_max_us: f64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum BrainKind {
    #[default]
    Human,
    SkydiveUi,
    Mcp,
    LocalVlm,
    OpenAiTerra,
    GeminiLive,
}

impl BrainKind {
    pub const fn label(self) -> &'static str {
        match self {
            Self::Human => "Human",
            Self::SkydiveUi => "Skydive-UI",
            Self::Mcp => "MCP",
            Self::LocalVlm => "Local VLM",
            Self::OpenAiTerra => "GPT-6.1 Terra",
            Self::GeminiLive => "Gemini Live",
        }
    }

    pub const fn is_paid_cloud(self) -> bool {
        matches!(self, Self::OpenAiTerra | Self::GeminiLive)
    }
}

/// Complete immutable snapshot published by the real-time control loop.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RobotSnapshot {
    pub seq: u64,
    pub t_us: u64,
    pub simulation: bool,
    pub transport_name: String,
    pub safety_state: SafetyStateName,
    pub safety_flags: Vec<String>,
    pub safety_reason: String,
    pub sys_arm_latch: bool,
    pub vbat_v: f64,
    pub active_brain: BrainKind,
    pub recording: bool,
    pub recorded_frames: u64,
    pub left_arm: ArmState,
    pub right_arm: ArmState,
    pub left_gripper: GripperState,
    pub right_gripper: GripperState,
    pub base: BaseState,
    pub head: HeadState,
    pub servo_target: Option<TargetBox>,
    pub servo_active: bool,
    pub ports: Vec<PortInfo>,
    pub metrics: LoopMetrics,
    pub scene: SceneSnapshot,
}

impl RobotSnapshot {
    pub fn has_module(&self, key: &str) -> bool {
        self.ports
            .iter()
            .any(|p| p.state == "ready" && p.module_key.as_deref() == Some(key))
    }

    pub fn wrist_module(&self, side: Side) -> Option<&str> {
        let port = side.wrist_port();
        self.ports
            .iter()
            .find(|p| p.port == port && p.state == "ready")
            .and_then(|p| p.module_key.as_deref())
    }
}

/// High-level commands sent into the real-time control loop.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum ControlCommand {
    Arm,
    Disarm,
    StopAll {
        reason: String,
    },
    Resume {
        confirmed: bool,
    },
    MoveArmJoints {
        side: Side,
        q_deg: [f64; 5],
        speed_deg_s: f64,
    },
    MoveArmPose {
        side: Side,
        pose: String,
        speed_deg_s: f64,
    },
    NudgeTcp {
        side: Side,
        dx_mm: f64,
        dy_mm: f64,
        dz_mm: f64,
        speed_deg_s: f64,
    },
    DriveBase {
        vx_mm_s: f64,
        vy_mm_s: f64,
        wz_deg_s: f64,
        ttl_ms: u32,
    },
    SetGripper {
        side: Side,
        width_mm: f64,
        speed_mm_s: f64,
    },
    GripUntilForce {
        side: Side,
        force_n: f64,
        speed_mm_s: f64,
    },
    SetFingertipKit {
        side: Side,
        kit: FingertipKit,
    },
    LookAt {
        yaw_deg: f64,
        pitch_deg: f64,
        speed_deg_s: f64,
    },
    LookAtPoint {
        x_mm: f64,
        y_mm: f64,
        z_mm: f64,
        speed_deg_s: f64,
    },
    SetFace {
        expr: FaceExpr,
    },
    TrackTarget {
        target: Option<TargetBox>,
    },
    SetBrain {
        kind: BrainKind,
    },
    SimHotplug {
        port: u8,
        module_key: Option<String>,
    },
    SimSetTilt {
        tilt_deg: f64,
    },
    SimSetObject {
        side: Side,
        width_mm: Option<f64>,
        stiffness_n_per_mm: f64,
    },
    StartRecording {
        path: String,
    },
    StopRecording,
    ResetScene,
    StartDemoPick {
        block_id: Option<String>,
        finray_soft_tip: bool,
    },
    CancelDemo,
    LockSceneBlock {
        block_id: Option<String>,
    },
    Keepalive,
}

/// Outcome returned when executing a [`ControlCommand`].
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CommandOutcome {
    pub ok: bool,
    pub clamped: bool,
    pub code: String,
    pub message: String,
}

impl CommandOutcome {
    pub fn ok(msg: impl Into<String>, clamped: bool) -> Self {
        Self {
            ok: true,
            clamped,
            code: if clamped { "W_CLAMPED" } else { "OK" }.to_owned(),
            message: msg.into(),
        }
    }

    pub fn err(code: impl Into<String>, msg: impl Into<String>) -> Self {
        Self {
            ok: false,
            clamped: false,
            code: code.into(),
            message: msg.into(),
        }
    }
}
