//! Brain-agnostic MCP server, frame-difference gate, and swappable planner/VLM adapters.
//!
//! Strictly `#![forbid(unsafe_code)]`. Zero hard lock-in to any vendor.

#![forbid(unsafe_code)]

pub mod b64;
pub mod backend;
pub mod camera;
pub mod compat;
pub mod gate;
pub mod gemini;
pub mod governance;
pub mod lerobot;
pub mod loopback;
pub mod mcp;
pub mod skydive;
pub mod terra;

pub use backend::{
    compact_state_summary, BrainAction, BrainBackend, BrainError, BrainObservation, FrameInput,
    JsonPoster, PaidApiGate, ToolCall, ToolSpec,
};
pub use camera::{
    encode_rgb24_jpeg, is_valid_jpeg, CameraError, CameraFrame, CameraSpec, FfmpegCameraSource,
    FrameSource, MjpegFrameParser, SimCameraSource, DEFAULT_JPEG_QUALITY, MAX_MJPEG_FRAME_BYTES,
    SIM_CAM_HEIGHT, SIM_CAM_WIDTH,
};
pub use compat::{OpenAiCompatBackend, DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL};
pub use gate::{DropReason, FrameDiffConfig, FrameDiffGate, GateDecision, GateReason};
pub use gemini::{
    GeminiLiveBackend, GeminiLiveSession, GeminiServerEvent, DEFAULT_GEMINI_CONNECT_TIMEOUT,
    DEFAULT_GEMINI_IO_TIMEOUT, DEFAULT_GEMINI_MODEL, DEFAULT_GEMINI_WS_URL, GEMINI_API_KEY_ENV,
};
pub use governance::{redact_secrets, utc_now_iso8601, AuditEntry, AuditLogger, PermissionMode};
pub use lerobot::{
    export_lerobot_dataset, extract_action_vector, extract_observation_state, EpisodeExportSummary,
    FeatureStats, LeRobotError, LeRobotExportConfig, LeRobotExportReport, LeRobotFrameRecord,
    TaskEntry, VectorStatsAcc, ACTION_DIM, ACTION_NAMES, LEROBOT_CHUNKS_SIZE,
    LEROBOT_CODEBASE_VERSION, LEROBOT_IMAGE_KEY, LEROBOT_ROBOT_TYPE, OBS_STATE_DIM,
    OBS_STATE_NAMES,
};
pub use loopback::{run_brain_loopback_smoke, BrainLoopbackReport};
pub use mcp::{
    dynamic_tool_schemas, parse_tool_command, McpConfig, McpServer, TokenBucket, MAX_REQUEST_BYTES,
    SUPPORTED_MCP_VERSIONS,
};
pub use skydive::{
    format_status_ribbon, key_to_command, KeyBinding, OverlayPalette, OverlaySpec, SkydiveBridge,
    KEYMAP, STUDIO_PALETTE,
};
pub use terra::{
    OpenAiTerraBackend, UreqTlsPoster, DEFAULT_TERRA_BASE_URL, DEFAULT_TERRA_CONNECT_TIMEOUT,
    DEFAULT_TERRA_ENDPOINT, DEFAULT_TERRA_MODEL, DEFAULT_TERRA_READ_TIMEOUT, OPENAI_API_KEY_ENV,
};
