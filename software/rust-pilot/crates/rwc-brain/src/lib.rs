//! Brain-agnostic MCP server, frame-difference gate, and swappable planner/VLM adapters.
//!
//! Strictly `#![forbid(unsafe_code)]`. Zero hard lock-in to any vendor.

#![forbid(unsafe_code)]

pub mod b64;
pub mod backend;
pub mod bridge;
pub mod camera;
pub mod compat;
pub mod foxglove_ws;
pub mod gate;
pub mod gemini;
pub mod governance;
pub mod lerobot;
pub mod loopback;
pub mod mcp;
pub mod openpi;
pub mod policy;
pub mod skydive;
pub mod so101;
pub mod terra;

pub use backend::{
    compact_state_summary, BrainAction, BrainBackend, BrainError, BrainObservation, FrameInput,
    JsonPoster, PaidApiGate, ToolCall, ToolSpec,
};
pub use bridge::{
    run_bridge_loopback_smoke, BridgeCommandPayload, BridgeError, BridgeExecutor,
    BridgeLoopbackReport, DualSide, RwcBridgeAck, RwcBridgeCommand, RwcBridgeTelemetry,
    UdpBridgeConfig, UdpBridgeServer, BRIDGE_ACK_SCHEMA, BRIDGE_TELEMETRY_SCHEMA,
    DEFAULT_BRIDGE_BIND, DEFAULT_BRIDGE_TELEMETRY_HZ, DEFAULT_BRIDGE_TIMEOUT_MS,
    MAX_BRIDGE_DATAGRAM_BYTES, URDF_REVOLUTE_JOINT_NAMES,
};
pub use camera::{
    encode_rgb24_jpeg, is_valid_jpeg, CameraError, CameraFrame, CameraSpec, FfmpegCameraSource,
    FrameSource, MjpegFrameParser, SimCameraSource, DEFAULT_JPEG_QUALITY, MAX_MJPEG_FRAME_BYTES,
    SIM_CAM_HEIGHT, SIM_CAM_WIDTH,
};
pub use compat::{OpenAiCompatBackend, DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL};
pub use foxglove_ws::{
    build_advertise_json, build_server_info_json, decode_foxglove_message_data,
    encode_foxglove_message_data, run_sim_mcap_check, FoxgloveWsError, FoxgloveWsServer,
    SimMcapCheckReport, DEFAULT_FOXGLOVE_HZ, DEFAULT_FOXGLOVE_WS_BIND, FOXGLOVE_OP_MESSAGE_DATA,
    FOXGLOVE_SUBPROTOCOL, MAX_FOXGLOVE_CLIENTS,
};
pub use gate::{DropReason, FrameDiffConfig, FrameDiffGate, GateDecision, GateReason};
pub use gemini::{
    GeminiLiveBackend, GeminiLiveSession, GeminiServerEvent, DEFAULT_GEMINI_CONNECT_TIMEOUT,
    DEFAULT_GEMINI_IO_TIMEOUT, DEFAULT_GEMINI_MODEL, DEFAULT_GEMINI_WS_URL, GEMINI_API_KEY_ENV,
};
pub use governance::{redact_secrets, utc_now_iso8601, AuditEntry, AuditLogger, PermissionMode};
pub use lerobot::{
    export_lerobot_dataset, extract_action_vector, extract_observation_state, EpisodeExportSummary,
    FeatureStats, LeRobotError, LeRobotExportConfig, LeRobotExportReport, LeRobotFrameRecord,
    LeRobotVersion, TaskEntry, VectorStatsAcc, ACTION_DIM, ACTION_NAMES, LEROBOT_CHUNKS_SIZE,
    LEROBOT_CODEBASE_VERSION, LEROBOT_DATA_FILES_SIZE_MB, LEROBOT_IMAGE_KEY, LEROBOT_ROBOT_TYPE,
    LEROBOT_V2_VERSION, LEROBOT_V3_VERSION, LEROBOT_VIDEO_FILES_SIZE_MB, OBS_STATE_DIM,
    OBS_STATE_NAMES,
};
pub use loopback::{run_brain_loopback_smoke, BrainLoopbackReport};
pub use mcp::{
    dynamic_tool_schemas, parse_tool_command, profile_tool_schemas, McpConfig, McpServer,
    TokenBucket, MAX_REQUEST_BYTES, SO101_MCP_TOOL_NAMES, SUPPORTED_MCP_VERSIONS,
};
pub use openpi::{
    run_openpi_loopback_smoke, OpenPiClient, OpenPiError, OpenPiImageRgb, OpenPiInferenceResult,
    OpenPiLoopbackReport, OpenPiMetadata, OpenPiObservation, OpenPiServerTiming, OpenPiSession,
    PolicyProtocol, DEFAULT_OPENPI_CONNECT_TIMEOUT, DEFAULT_OPENPI_IO_TIMEOUT,
    DEFAULT_OPENPI_WS_URL, MAX_OPENPI_FRAME_BYTES, OPENPI_API_KEY_ENV,
};
pub use policy::{
    apply_action_to_controller, run_policy_loopback_smoke, ActionChunk, ActionQueue,
    ActionQueueConfig, HttpPolicyClient, PolicyError, PolicyLoopbackReport, PolicyObservation,
    PolicySchema, QueueStepOutcome, SpliceStats, DEFAULT_ACTION_INTERVAL_MS,
    DEFAULT_MAX_RELATIVE_BASE_MM_S, DEFAULT_MAX_RELATIVE_GRIPPER_MM,
    DEFAULT_MAX_RELATIVE_TARGET_DEG, DEFAULT_POLICY_TIMEOUT_MS, DEFAULT_POLICY_URL,
};
pub use skydive::{
    format_status_ribbon, format_status_ribbon_for_profile, key_to_command, KeyBinding,
    OverlayPalette, OverlaySpec, SkydiveBridge, KEYMAP, STUDIO_PALETTE,
};
pub use so101::{
    encode_and_verify_so101_openpi_obs, export_so101_lerobot_v3, run_sim_so101_bench,
    run_sim_so101_bench_with_trial, So101BenchReport, So101LeRobotExportSummary,
};
pub use terra::{
    OpenAiTerraBackend, UreqTlsPoster, DEFAULT_TERRA_BASE_URL, DEFAULT_TERRA_CONNECT_TIMEOUT,
    DEFAULT_TERRA_ENDPOINT, DEFAULT_TERRA_MODEL, DEFAULT_TERRA_READ_TIMEOUT, OPENAI_API_KEY_ENV,
};
