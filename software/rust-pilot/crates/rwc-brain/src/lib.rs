//! Brain-agnostic MCP server, frame-difference gate, and swappable planner/VLM adapters.
//!
//! Strictly `#![forbid(unsafe_code)]`. Zero hard lock-in to any vendor.

#![forbid(unsafe_code)]

pub mod b64;
pub mod backend;
pub mod compat;
pub mod gate;
pub mod gemini;
pub mod mcp;
pub mod skydive;
pub mod terra;

pub use backend::{
    compact_state_summary, BrainAction, BrainBackend, BrainError, BrainObservation, FrameInput,
    JsonPoster, PaidApiGate, ToolCall, ToolSpec,
};
pub use compat::{OpenAiCompatBackend, DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL};
pub use gate::{DropReason, FrameDiffConfig, FrameDiffGate, GateDecision, GateReason};
pub use gemini::{GeminiLiveBackend, GeminiServerEvent, DEFAULT_GEMINI_MODEL, GEMINI_API_KEY_ENV};
pub use mcp::{
    dynamic_tool_schemas, parse_tool_command, McpConfig, McpServer, TokenBucket, MAX_REQUEST_BYTES,
    SUPPORTED_MCP_VERSIONS,
};
pub use skydive::{
    format_status_ribbon, key_to_command, KeyBinding, OverlayPalette, OverlaySpec, SkydiveBridge,
    KEYMAP, STUDIO_PALETTE,
};
pub use terra::{
    OpenAiTerraBackend, DEFAULT_TERRA_ENDPOINT, DEFAULT_TERRA_MODEL, OPENAI_API_KEY_ENV,
};
