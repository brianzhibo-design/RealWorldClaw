//! L0 declarative point/line/surface swarm scheduling MCP server for RealWorldClaw (`rwc-swarm-mcp`).
//!
//! Strictly `#![forbid(unsafe_code)]`, pure stdlib stdio JSON-RPC 2.0, zero `.unwrap()` / `.expect()` /
//! `panic!()` / `todo!()` / `unimplemented!()` in non-test production code.

#![forbid(unsafe_code)]

pub mod server;
pub mod tools;

pub use rwc_brain::{
    redact_secrets, AuditLogger, PermissionMode, TokenBucket, MAX_REQUEST_BYTES,
    SUPPORTED_MCP_VERSIONS,
};
pub use rwc_swarm_core;
pub use rwc_swarm_hal;

pub use server::{
    SwarmMcpConfig, SwarmMcpServer, MAX_JSONRPC_ID_BYTES, MAX_SWARM_REQUEST_BYTES,
    MAX_SWARM_RESPONSE_BYTES,
};
pub use tools::{
    parse_corridor_args, parse_exclusion_zone_args, parse_grant_ticket_args,
    parse_state_query_args, parse_surface_quota_args, swarm_tool_schemas, ParsedExclusionZone,
    ParsedGrantTicket, StateQuery, SwarmStateView, MAX_MCP_COORD_M, SWARM_MCP_TOOL_NAMES,
};
