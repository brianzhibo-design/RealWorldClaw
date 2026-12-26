//! Pure stdlib stdio JSON-RPC 2.0 MCP server for RWC Phase S0.1 swarm scheduling (`rwc-swarm-mcp`).
//!
//! Governance & safety invariants:
//! - Inherits `PermissionMode::{ReadOnly, SimOnly, HardwareArmed}`, `TokenBucket`, `AuditLogger`,
//!   `redact_secrets`, and inbound `MAX_REQUEST_BYTES = 65_536` from `rwc-brain`.
//! - Enforces its own strict outbound response ceiling `MAX_SWARM_RESPONSE_BYTES = 32_768` via
//!   cursor-paginated summaries and a final serialization size guard.
//! - `stop_all` triggers the lock-free `GatewayEstopHandle` (`Arc<AtomicBool>`) unconditionally,
//!   bypassing both `PermissionMode::ReadOnly` and `TokenBucket` rate limiting.
//! - `PermissionMode::ReadOnly` blocks all mutating tools while allowing `get_swarm_state` and `stop_all`.
//! - AI agents are never offered E-STOP reset or `StaticObstacleLock` clearance tools.

use std::io::{self, BufRead, Write};
use std::path::PathBuf;

use rwc_brain::{
    redact_secrets, AuditLogger, PermissionMode, TokenBucket, MAX_REQUEST_BYTES,
    SUPPORTED_MCP_VERSIONS,
};
use rwc_swarm_core::SwarmError;
use rwc_swarm_hal::{
    EmbodimentAdapter, GatewayEstopHandle, HalError, SwarmWorld, BENCH_PROVENANCE,
};
use serde_json::{json, Value};

use crate::tools::{
    parse_corridor_args, parse_exclusion_zone_args, parse_grant_ticket_args,
    parse_state_query_args, parse_surface_quota_args, swarm_tool_schemas, ParsedExclusionZone,
    StateQuery, SwarmStateView, SWARM_MCP_TOOL_NAMES,
};

/// Inbound request line limit inherited from `rwc-brain` (`65_536` bytes).
pub const MAX_SWARM_REQUEST_BYTES: usize = MAX_REQUEST_BYTES;

/// Strict outbound JSON-RPC response size cap for `rwc-swarm-mcp` (`32_768` bytes).
pub const MAX_SWARM_RESPONSE_BYTES: usize = 32_768;

/// Maximum serialized byte length for a JSON-RPC `id` echoed verbatim in responses (M05).
pub const MAX_JSONRPC_ID_BYTES: usize = 256;

/// Safety margin reserved for JSON-RPC envelope + bounded client `id` when paginating responses.
const RESPONSE_ENVELOPE_RESERVE_BYTES: usize = 512;

/// Configuration for [`SwarmMcpServer`].
#[derive(Debug, Clone)]
pub struct SwarmMcpConfig {
    pub read_only: bool,
    pub mode: PermissionMode,
    pub audit_log: Option<PathBuf>,
    pub max_request_bytes: usize,
    pub max_response_bytes: usize,
    pub burst_capacity: f64,
    pub refill_per_sec: f64,
}

impl SwarmMcpConfig {
    pub fn effective_mode(&self) -> PermissionMode {
        if self.read_only {
            PermissionMode::ReadOnly
        } else {
            self.mode
        }
    }
}

impl Default for SwarmMcpConfig {
    fn default() -> Self {
        Self {
            read_only: false,
            mode: PermissionMode::SimOnly,
            audit_log: None,
            max_request_bytes: MAX_SWARM_REQUEST_BYTES,
            max_response_bytes: MAX_SWARM_RESPONSE_BYTES,
            burst_capacity: 12.0,
            refill_per_sec: 5.0,
        }
    }
}

/// Pure stdlib stdio JSON-RPC 2.0 MCP server for RWC declarative point/line/surface swarm scheduling.
pub struct SwarmMcpServer {
    world: SwarmWorld,
    estop: GatewayEstopHandle,
    cfg: SwarmMcpConfig,
    bucket: TokenBucket,
    audit: Option<AuditLogger>,
    initialized: bool,
}

impl SwarmMcpServer {
    /// Construct a new [`SwarmMcpServer`] (degrading gracefully if optional audit log open fails).
    pub fn new(world: SwarmWorld, cfg: SwarmMcpConfig) -> Self {
        let audit = cfg
            .audit_log
            .as_ref()
            .and_then(|p| match AuditLogger::open(p) {
                Ok(l) => Some(l),
                Err(e) => {
                    eprintln!(
                        "rwc-swarm-mcp: audit log open warning ({}): {}",
                        p.display(),
                        redact_secrets(&e.to_string())
                    );
                    None
                }
            });
        let estop = world.estop_handle();
        let bucket = TokenBucket::new(cfg.burst_capacity, cfg.refill_per_sec);
        Self {
            world,
            estop,
            cfg,
            bucket,
            audit,
            initialized: false,
        }
    }

    /// Construct a new [`SwarmMcpServer`], failing fast if `cfg.audit_log` cannot be opened.
    pub fn try_new(world: SwarmWorld, cfg: SwarmMcpConfig) -> io::Result<Self> {
        let audit = match &cfg.audit_log {
            Some(p) => Some(AuditLogger::open(p)?),
            None => None,
        };
        let estop = world.estop_handle();
        let bucket = TokenBucket::new(cfg.burst_capacity, cfg.refill_per_sec);
        Ok(Self {
            world,
            estop,
            cfg,
            bucket,
            audit,
            initialized: false,
        })
    }

    /// Attach an in-memory or custom [`AuditLogger`] (especially handy in unit tests).
    pub fn with_audit_logger(mut self, logger: AuditLogger) -> Self {
        self.audit = Some(logger);
        self
    }

    pub fn world(&self) -> &SwarmWorld {
        &self.world
    }

    pub fn world_mut(&mut self) -> &mut SwarmWorld {
        &mut self.world
    }

    /// Returns a lock-free [`GatewayEstopHandle`] sharing the underlying `Arc<AtomicBool>`.
    pub fn estop_handle(&self) -> GatewayEstopHandle {
        self.estop.clone()
    }

    pub fn config(&self) -> &SwarmMcpConfig {
        &self.cfg
    }

    fn log_audit(
        &mut self,
        tool: &str,
        allowed: bool,
        reason: &str,
        clamped_speed: Option<f64>,
        estop: bool,
        summary: &str,
    ) {
        let mode = self.cfg.effective_mode();
        if let Some(logger) = &mut self.audit {
            let _ = logger.record(
                mode,
                tool,
                allowed,
                reason,
                clamped_speed,
                None,
                estop,
                summary,
            );
        }
    }

    /// Run blocking line-delimited JSON-RPC 2.0 loop over `reader` / `writer` until EOF.
    pub fn serve<R: BufRead, W: Write>(&mut self, mut reader: R, mut writer: W) -> io::Result<()> {
        loop {
            match read_bounded_line(&mut reader, self.cfg.max_request_bytes)? {
                LineRead::Eof => return Ok(()),
                LineRead::TooLong => {
                    let err = json!({
                        "jsonrpc": "2.0",
                        "id": Value::Null,
                        "error": {
                            "code": -32600,
                            "message": format!("request exceeds {} bytes", self.cfg.max_request_bytes)
                        }
                    });
                    writeln!(writer, "{err}")?;
                    writer.flush()?;
                }
                LineRead::Line(raw) => {
                    let trimmed = raw.trim();
                    if trimmed.is_empty() {
                        continue;
                    }
                    let responses = self.handle_raw_line(trimmed);
                    for resp in responses {
                        let line = serialize_bounded_response(&resp, self.cfg.max_response_bytes);
                        writeln!(writer, "{line}")?;
                    }
                    writer.flush()?;
                }
            }
        }
    }

    /// Parse and process one JSON-RPC line (object or batch array).
    pub fn handle_raw_line(&mut self, line: &str) -> Vec<Value> {
        if line.len() > self.cfg.max_request_bytes {
            return vec![json!({
                "jsonrpc": "2.0",
                "id": Value::Null,
                "error": {
                    "code": -32600,
                    "message": format!("request exceeds {} bytes", self.cfg.max_request_bytes)
                }
            })];
        }
        let parsed: Value = match serde_json::from_str(line) {
            Ok(v) => v,
            Err(_) => {
                return vec![json!({
                    "jsonrpc": "2.0",
                    "id": Value::Null,
                    "error": {"code": -32700, "message": "parse error"}
                })];
            }
        };
        match parsed {
            Value::Array(items) => {
                if items.is_empty() {
                    return vec![json!({
                        "jsonrpc": "2.0",
                        "id": Value::Null,
                        "error": {"code": -32600, "message": "empty batch"}
                    })];
                }
                items
                    .iter()
                    .filter_map(|m| self.handle_message(m))
                    .collect()
            }
            Value::Object(_) => self.handle_message(&parsed).into_iter().collect(),
            _ => vec![json!({
                "jsonrpc": "2.0",
                "id": Value::Null,
                "error": {"code": -32600, "message": "request must be a JSON object"}
            })],
        }
    }

    /// Dispatch a single decoded JSON-RPC message.
    /// Every returned response is strictly bounded to `<= self.cfg.max_response_bytes` (M05).
    pub fn handle_message(&mut self, msg: &Value) -> Option<Value> {
        let id = msg.get("id").cloned();
        let method = msg.get("method").and_then(Value::as_str).unwrap_or("");
        let params = msg.get("params").cloned().unwrap_or_else(|| json!({}));

        let raw_resp = match method {
            "initialize" => {
                let req_ver = params
                    .get("protocolVersion")
                    .and_then(Value::as_str)
                    .unwrap_or("");
                let chosen = if SUPPORTED_MCP_VERSIONS.contains(&req_ver) {
                    req_ver
                } else {
                    SUPPORTED_MCP_VERSIONS[0]
                };
                let eff_mode = self.cfg.effective_mode();
                let is_sim = self.world.sim().capabilities().is_simulation;
                let provenance = if is_sim {
                    BENCH_PROVENANCE
                } else {
                    "HARDWARE_ADAPTER"
                };
                Some(reply_ok(
                    id.unwrap_or(Value::Null),
                    json!({
                        "protocolVersion": chosen,
                        "capabilities": {"tools": {"listChanged": false}, "logging": {}},
                        "serverInfo": {
                            "name": "rwc-swarm-mcp",
                            "title": "RealWorldClaw Swarm Scheduler MCP (Phase S0.1)",
                            "version": env!("CARGO_PKG_VERSION")
                        },
                        "instructions": format!(
                            "RWC Point/Line/Surface declarative swarm scheduler (mode={}, read_only={}, simulation={}, provenance={}, max_response_bytes={}). \
                             Phase S0.1 MCP is a deterministic offline declarative planning server: simulation clock now_ms advances only on explicit simulation stepping (no background wall-clock thread). \
                             Use swarm_set_surface_quota (Surface), swarm_define_corridor (Line), swarm_grant_ticket (Point), swarm_set_exclusion_zone (Exclusion), get_swarm_state (paginated read), and stop_all (lock-free E-STOP). \
                             AI cannot forge rtb_charge, modify protected safety exclusion zones, reset ESTOP, or clear StaticObstacleLock.",
                            eff_mode.as_str(),
                            eff_mode == PermissionMode::ReadOnly,
                            is_sim,
                            provenance,
                            self.cfg.max_response_bytes
                        )
                    }),
                ))
            }
            "notifications/initialized" => {
                self.initialized = true;
                None
            }
            "ping" | "logging/setLevel" => id.map(|mid| reply_ok(mid, json!({}))),
            "tools/list" => {
                let ro = self.cfg.effective_mode() == PermissionMode::ReadOnly;
                let tools: Vec<Value> = swarm_tool_schemas(ro)
                    .into_iter()
                    .map(|t| {
                        json!({
                            "name": t.name,
                            "description": t.description,
                            "inputSchema": t.input_schema
                        })
                    })
                    .collect();
                id.map(|mid| reply_ok(mid, json!({"tools": tools})))
            }
            "tools/call" => {
                let name = params.get("name").and_then(Value::as_str).unwrap_or("");
                let args = params
                    .get("arguments")
                    .cloned()
                    .unwrap_or_else(|| json!({}));
                let (body, is_err) = self.dispatch_tool(name, &args);
                id.map(|mid| {
                    enforce_tool_response_budget(mid, body, is_err, self.cfg.max_response_bytes)
                })
            }
            _ => id.map(|mid| {
                json!({
                    "jsonrpc": "2.0",
                    "id": mid,
                    "error": {"code": -32601, "message": format!("method not found: {method}")}
                })
            }),
        };

        raw_resp.map(|resp| bound_response_value(resp, self.cfg.max_response_bytes))
    }

    fn dispatch_tool(&mut self, name: &str, args: &Value) -> (Value, bool) {
        // Urgent lock-free safety path: unconditionally bypasses ReadOnly and TokenBucket.
        if name == "stop_all" {
            let reason = redact_secrets(
                args.get("reason")
                    .and_then(Value::as_str)
                    .unwrap_or("mcp_swarm_stop_all"),
            );
            // 1. Lock-free AtomicBool latch FIRST (independent of scheduler locks).
            self.estop.trigger_lockfree(&reason);
            // 2. Propagate into local L1/L2/L3 runtime state.
            self.world.stop_all(&reason);
            self.log_audit(
                name,
                true,
                &reason,
                None,
                true,
                "code=OK;estop_latched=true",
            );
            return (
                json!({
                    "ok": true,
                    "code": "OK",
                    "estop_latched": self.estop.is_latched(),
                    "reason": reason,
                    "ai_can_reset": false,
                    "note": "Lock-free gateway ESTOP latched; disconnected nodes rely on onboard firmware watchdogs (>0.3s HOLD / >1.0s STOP/LAND). Human operator reset required."
                }),
                false,
            );
        }

        if !self.bucket.try_take(1.0) {
            let msg = "rate limit exceeded; stop_all always bypasses";
            self.log_audit(name, false, msg, None, false, "code=E_RATE");
            return (json!({"ok": false, "code": "E_RATE", "message": msg}), true);
        }

        if !SWARM_MCP_TOOL_NAMES.contains(&name) {
            let msg = format!("unknown swarm tool '{name}'");
            self.log_audit(name, false, &msg, None, false, "code=E_UNKNOWN");
            return (
                json!({"ok": false, "code": "E_UNKNOWN", "message": msg}),
                true,
            );
        }

        // Read-only state observation is always allowed in ReadOnly, SimOnly, and HardwareArmed.
        if name == "get_swarm_state" {
            return self.handle_get_swarm_state(args);
        }

        // Mutating tools are strictly gated by PermissionMode (ReadOnly blocks all 4 writes).
        let is_sim = self.world.sim().capabilities().is_simulation;
        if let Err(deny_msg) = self.cfg.effective_mode().check_mutation(name, is_sim) {
            let safe_msg = redact_secrets(&deny_msg);
            self.log_audit(name, false, &safe_msg, None, false, "code=E_PERMISSION");
            return (
                json!({"ok": false, "code": "E_PERMISSION", "message": safe_msg}),
                true,
            );
        }

        match name {
            "swarm_set_surface_quota" => self.handle_set_surface_quota(args),
            "swarm_define_corridor" => self.handle_define_corridor(args),
            "swarm_grant_ticket" => self.handle_grant_ticket(args),
            "swarm_set_exclusion_zone" => self.handle_set_exclusion_zone(args),
            _ => (
                json!({"ok": false, "code": "E_UNKNOWN", "message": format!("unknown swarm tool '{name}'")}),
                true,
            ),
        }
    }

    fn handle_set_surface_quota(&mut self, args: &Value) -> (Value, bool) {
        let (layers, zones) = match parse_surface_quota_args(args) {
            Ok(parsed) => parsed,
            Err(msg) => {
                let safe = redact_secrets(&msg);
                self.log_audit(
                    "swarm_set_surface_quota",
                    false,
                    &safe,
                    None,
                    false,
                    "code=E_PAYLOAD",
                );
                return (
                    json!({"ok": false, "code": "E_PAYLOAD", "message": safe}),
                    true,
                );
            }
        };

        let layer_count = layers.len();
        let zone_count = zones.len();
        match self.world.set_surface_quota(layers, zones) {
            Ok(alloc) => {
                let park_overflow_count = alloc
                    .assignments
                    .iter()
                    .filter(|a| a.is_park_overflow)
                    .count();
                self.log_audit(
                    "swarm_set_surface_quota",
                    true,
                    "ok",
                    None,
                    false,
                    &format!(
                        "layers={layer_count};zones={zone_count};assigned={}",
                        alloc.assignments.len()
                    ),
                );
                (
                    json!({
                        "ok": true,
                        "code": "OK",
                        "layers_configured": layer_count,
                        "zones_configured": zone_count,
                        "assigned_total": alloc.assignments.len(),
                        "park_overflow_count": park_overflow_count,
                        "unplaced_overflow_count": alloc.unplaced_overflow_nodes.len(),
                        "zone_statuses": alloc.zone_statuses,
                        "warnings": alloc.warnings
                    }),
                    false,
                )
            }
            Err(err) => self.map_hal_error("swarm_set_surface_quota", err),
        }
    }

    fn handle_define_corridor(&mut self, args: &Value) -> (Value, bool) {
        let spec = match parse_corridor_args(args) {
            Ok(s) => s,
            Err(msg) => {
                let safe = redact_secrets(&msg);
                self.log_audit(
                    "swarm_define_corridor",
                    false,
                    &safe,
                    None,
                    false,
                    "code=E_PAYLOAD",
                );
                return (
                    json!({"ok": false, "code": "E_PAYLOAD", "message": safe}),
                    true,
                );
            }
        };

        let cid = spec.corridor_id;
        let max_speed = f64::from(spec.max_speed_m_s);
        let kind = spec.kind;
        match self.world.define_corridor(spec) {
            Ok(()) => {
                let (single_file, sanitized_points, total_length_m, closed_by_obstacle) =
                    match self.world.scheduler().corridor(cid) {
                        Some(c) => (
                            c.single_file_enforced,
                            c.polyline.points.len(),
                            c.polyline.total_length_m,
                            c.closed_by_obstacle,
                        ),
                        None => (false, 0, 0.0, false),
                    };
                self.log_audit(
                    "swarm_define_corridor",
                    true,
                    "ok",
                    Some(max_speed),
                    false,
                    &format!("corridor_id={cid};single_file={single_file}"),
                );
                (
                    json!({
                        "ok": true,
                        "code": "OK",
                        "corridor_id": cid,
                        "kind": kind,
                        "single_file_enforced": single_file,
                        "sanitized_points": sanitized_points,
                        "total_length_m": round3_f32(total_length_m),
                        "closed_by_obstacle": closed_by_obstacle
                    }),
                    false,
                )
            }
            Err(err) => self.map_hal_error("swarm_define_corridor", err),
        }
    }

    fn handle_grant_ticket(&mut self, args: &Value) -> (Value, bool) {
        // B03: Explicitly refuse AI forging L3 low-battery `rtb_charge` tickets with E_PERMISSION.
        if args
            .get("role")
            .and_then(Value::as_str)
            .is_some_and(|r| r == "rtb_charge")
        {
            let msg = "role 'rtb_charge' is reserved exclusively for L3 supervisor low-battery protection and cannot be forged via MCP";
            self.log_audit(
                "swarm_grant_ticket",
                false,
                msg,
                None,
                false,
                "code=E_PERMISSION",
            );
            return (
                json!({"ok": false, "code": "E_PERMISSION", "message": msg}),
                true,
            );
        }

        let parsed = match parse_grant_ticket_args(args) {
            Ok(p) => p,
            Err(msg) => {
                let safe = redact_secrets(&msg);
                self.log_audit(
                    "swarm_grant_ticket",
                    false,
                    &safe,
                    None,
                    false,
                    "code=E_PAYLOAD",
                );
                return (
                    json!({"ok": false, "code": "E_PAYLOAD", "message": safe}),
                    true,
                );
            }
        };

        match self.world.grant_ticket(
            parsed.selector,
            parsed.priority,
            parsed.role,
            parsed.target,
            parsed.ttl_ms,
        ) {
            Ok(res) => {
                self.log_audit(
                    "swarm_grant_ticket",
                    true,
                    "ok",
                    None,
                    false,
                    &format!(
                        "ticket_id={};node_id={};priority={}",
                        res.ticket.ticket_id, res.ticket.node_id, res.ticket.priority
                    ),
                );
                (
                    json!({
                        "ok": true,
                        "code": "OK",
                        "client_ticket_ref": parsed.client_ticket_ref,
                        "ticket": res.ticket,
                        "transaction": res.transaction
                    }),
                    false,
                )
            }
            Err(err) => self.map_hal_error("swarm_grant_ticket", err),
        }
    }

    fn handle_set_exclusion_zone(&mut self, args: &Value) -> (Value, bool) {
        let now_ms = self.world.now_ms();
        let parsed = match parse_exclusion_zone_args(args, now_ms) {
            Ok(p) => p,
            Err(msg) => {
                let safe = redact_secrets(&msg);
                self.log_audit(
                    "swarm_set_exclusion_zone",
                    false,
                    &safe,
                    None,
                    false,
                    "code=E_PAYLOAD",
                );
                return (
                    json!({"ok": false, "code": "E_PAYLOAD", "message": safe}),
                    true,
                );
            }
        };

        match parsed {
            ParsedExclusionZone::So101Cylinder { adapter } => {
                let zone_id = adapter.zone_id.clone();
                let radius_m = adapter.radius_m;
                let z_min_m = adapter.z_min_m;
                let z_max_m = adapter.z_max_m;
                let handoff_station_id = adapter.handoff_station_id;
                let handoff_pos = adapter.handoff_station_pos;
                let zone = adapter.to_exclusion_zone(now_ms, 0);

                // B02: Always validate through untrusted `set_exclusion_zone` FIRST so E-STOP and
                // existing protected-zone overwrite guards cannot be bypassed via `attach_so101`.
                if let Err(err) = self.world.set_exclusion_zone(zone) {
                    return self.map_hal_error("swarm_set_exclusion_zone", err);
                }
                // Synchronize L3 LocalReflexGate ONLY if no SO-101 reflex adapter is mounted yet
                // (never allow MCP to displace an already-mounted L3 arm guard).
                if self
                    .world
                    .supervisor()
                    .reflex_gate()
                    .so101_adapter
                    .is_none()
                {
                    if let Err(err) = self.world.attach_so101(adapter) {
                        return self.map_hal_error("swarm_set_exclusion_zone", err);
                    }
                }
                self.log_audit(
                    "swarm_set_exclusion_zone",
                    true,
                    "ok",
                    None,
                    false,
                    &format!("zone_id={zone_id};binding=so101_workspace_cyl"),
                );
                (
                    json!({
                        "ok": true,
                        "code": "OK",
                        "zone_id": zone_id,
                        "binding": "so101_workspace_cyl",
                        "protected": true,
                        "radius_m": radius_m,
                        "z_min_m": z_min_m,
                        "z_max_m": z_max_m,
                        "handoff_station_id": handoff_station_id,
                        "handoff_station_xyz": [handoff_pos.x, handoff_pos.y, handoff_pos.z],
                        "ttl_ms": 0,
                        "estop_latched": self.estop.is_latched()
                    }),
                    false,
                )
            }
            ParsedExclusionZone::Generic(zone) => {
                let zone_id = zone.zone_id.clone();
                let binding = zone.binding;
                let ttl_ms = zone.ttl_ms;
                if let Err(err) = self.world.set_exclusion_zone(zone) {
                    return self.map_hal_error("swarm_set_exclusion_zone", err);
                }
                self.log_audit(
                    "swarm_set_exclusion_zone",
                    true,
                    "ok",
                    None,
                    false,
                    &format!("zone_id={zone_id}"),
                );
                (
                    json!({
                        "ok": true,
                        "code": "OK",
                        "zone_id": zone_id,
                        "binding": binding,
                        "protected": false,
                        "ttl_ms": ttl_ms,
                        "estop_latched": self.estop.is_latched()
                    }),
                    false,
                )
            }
        }
    }

    fn handle_get_swarm_state(&mut self, args: &Value) -> (Value, bool) {
        let query = match parse_state_query_args(args) {
            Ok(q) => q,
            Err(msg) => {
                let safe = redact_secrets(&msg);
                self.log_audit(
                    "get_swarm_state",
                    false,
                    &safe,
                    None,
                    false,
                    "code=E_PAYLOAD",
                );
                return (
                    json!({"ok": false, "code": "E_PAYLOAD", "message": safe}),
                    true,
                );
            }
        };

        let body = match query.view {
            SwarmStateView::Summary => self.build_summary_view(),
            SwarmStateView::Surfaces => self.build_surfaces_view(query),
            SwarmStateView::Corridors => self.build_corridors_view(query),
            SwarmStateView::Tickets => self.build_tickets_view(query),
            SwarmStateView::Obstacles => self.build_obstacles_view(query),
            SwarmStateView::Nodes => self.build_nodes_view(query),
        };

        self.log_audit(
            "get_swarm_state",
            true,
            "ok",
            None,
            false,
            &format!("view={};offset={}", query.view.as_str(), query.offset),
        );
        (body, false)
    }

    fn build_summary_view(&self) -> Value {
        let diag = self.world.diagnostics();
        let metrics = self.world.supervisor_metrics();
        let caps = self.world.sim().capabilities();
        let provenance = if caps.is_simulation {
            BENCH_PROVENANCE
        } else {
            "HARDWARE_ADAPTER"
        };
        let (min_pair_dist_m, nearest_safety_dist_ratio) = self.compute_nearest_safety_ratio();
        let layers_count = self.world.scheduler().surface().layers().len();
        let zones_count = self.world.scheduler().surface().zones().len();

        json!({
            "ok": true,
            "view": "summary",
            "provenance": provenance,
            "simulation": caps.is_simulation,
            "mode": self.cfg.effective_mode().as_str(),
            "now_ms": self.world.now_ms(),
            "estop_latched": self.estop.is_latched() || diag.estop_latched,
            "estop_reason": if self.estop.is_latched() {
                redact_secrets(&self.estop.reason())
            } else {
                redact_secrets(&diag.estop_reason)
            },
            "nodes": {
                "total": diag.total_nodes,
                "active": diag.active_nodes,
                "hold": diag.hold_nodes,
                "isolated": diag.isolated_nodes
            },
            "surfaces": {
                "layers_configured": layers_count,
                "zones_configured": zones_count
            },
            "corridors": {
                "total": diag.corridors_total,
                "backpressure_active": diag.corridors_backpressure,
                "closed_by_obstacle": diag.corridors_closed_by_obstacle
            },
            "points": {
                "active_tickets": diag.active_tickets,
                "frozen_obstacle_locks": diag.frozen_obstacle_locks,
                "active_exclusion_zones": diag.active_exclusion_zones
            },
            "safety": {
                "tau_max_s": round3_f32(diag.tau_max_s),
                "v_cap_head_on_m_s": round3_f32(diag.v_cap_head_on_m_s),
                "v_cap_corridor_m_s": round3_f32(diag.v_cap_corridor_m_s),
                "d_phys_m": round3_f32(caps.d_phys_m),
                "min_pair_dist_m": min_pair_dist_m.map(round3_f32),
                "nearest_safety_dist_ratio": nearest_safety_dist_ratio.map(round3_f32),
                "infeasible_hold_events_total": diag.infeasible_hold_events_total
            },
            "supervisor_metrics": metrics,
            "max_response_bytes": self.cfg.max_response_bytes
        })
    }

    fn build_surfaces_view(&self, query: StateQuery) -> Value {
        let surface = self.world.scheduler().surface();
        let layers: Vec<Value> = surface
            .layers()
            .iter()
            .map(|l| {
                json!({
                    "layer_id": l.layer_id,
                    "z_m": round3_f32(l.z_m),
                    "heading_rad": round3_f32(l.heading_rad)
                })
            })
            .collect();
        let items: Vec<Value> = surface
            .zones()
            .iter()
            .map(|z| {
                let current_occupants = self
                    .world
                    .scheduler()
                    .nodes()
                    .iter()
                    .filter(|n| n.current_zone == Some(z.zone_id))
                    .count();
                json!({
                    "zone_id": z.zone_id,
                    "layer_id": z.layer_id,
                    "target_quota": z.target_quota,
                    "max_capacity": z.max_capacity,
                    "working_capacity": z.working_capacity(),
                    "staging_reserve": z.staging_reserve,
                    "priority": z.priority,
                    "is_park_zone": z.is_park_zone,
                    "current_occupants": current_occupants,
                    "polygon_vertices": z.polygon_2d.len()
                })
            })
            .collect();
        self.paginate_items("surfaces", &items, query, Some(json!({"layers": layers})))
    }

    fn build_corridors_view(&self, query: StateQuery) -> Value {
        let items: Vec<Value> = self
            .world
            .scheduler()
            .lines()
            .corridors()
            .iter()
            .map(|c| {
                json!({
                    "corridor_id": c.spec.corridor_id,
                    "kind": c.spec.kind,
                    "direction": c.spec.direction,
                    "active_dir": c.active_dir,
                    "width_m": round3_f32(c.spec.width_m),
                    "max_speed_m_s": round3_f32(c.spec.max_speed_m_s),
                    "total_length_m": round3_f32(c.polyline.total_length_m),
                    "single_file_enforced": c.single_file_enforced,
                    "occupant_count": c.occupants.len(),
                    "queue_forward_len": c.queue_forward.len(),
                    "queue_reverse_len": c.queue_reverse.len(),
                    "backpressure_active": c.backpressure_active,
                    "closed_by_obstacle": c.closed_by_obstacle
                })
            })
            .collect();
        self.paginate_items("corridors", &items, query, None)
    }

    fn build_tickets_view(&self, query: StateQuery) -> Value {
        let now_ms = self.world.now_ms();
        let items: Vec<Value> = self
            .world
            .scheduler()
            .points()
            .active_tickets(now_ms)
            .into_iter()
            .map(|t| {
                let p = t.target.position();
                json!({
                    "ticket_id": t.ticket_id,
                    "node_id": t.node_id,
                    "priority": t.priority,
                    "role": t.role,
                    "target_xyz": [round3_f32(p.x), round3_f32(p.y), round3_f32(p.z)],
                    "issued_at_ms": t.issued_at_ms,
                    "ttl_ms": t.ttl_ms,
                    "state": t.state
                })
            })
            .collect();
        self.paginate_items("tickets", &items, query, None)
    }

    fn build_obstacles_view(&self, query: StateQuery) -> Value {
        let now_ms = self.world.now_ms();
        let mut items: Vec<Value> = Vec::new();
        for lock in self.world.scheduler().points().obstacle_locks() {
            items.push(json!({
                "kind": "static_obstacle_lock",
                "lock_id": lock.lock_id,
                "source_node_id": lock.source_node_id,
                "center_xyz": [round3_f32(lock.center.x), round3_f32(lock.center.y), round3_f32(lock.center.z)],
                "radius_xy_m": round3_f32(lock.radius_xy_m),
                "half_height_z_m": round3_f32(lock.half_height_z_m),
                "blocks_corridor_id": lock.blocks_corridor_id,
                "frozen_at_ms": lock.frozen_at_ms,
                "reason": redact_secrets(&lock.reason),
                "ai_can_clear": false
            }));
        }
        for ez in self.world.scheduler().points().exclusion_zones() {
            if !ez.is_active(now_ms) {
                continue;
            }
            items.push(json!({
                "kind": "exclusion_zone",
                "zone_id": ez.zone_id,
                "binding": ez.binding,
                "shape": ez.shape,
                "created_at_ms": ez.created_at_ms,
                "ttl_ms": ez.ttl_ms
            }));
        }
        self.paginate_items("obstacles", &items, query, None)
    }

    fn build_nodes_view(&self, query: StateQuery) -> Value {
        let items: Vec<Value> = self
            .world
            .scheduler()
            .nodes()
            .iter()
            .map(|n| {
                json!({
                    "node_id": n.node_id,
                    "kind": n.kind,
                    "lifecycle": n.lifecycle,
                    "pos_xyz": [round3_f32(n.pos.x), round3_f32(n.pos.y), round3_f32(n.pos.z)],
                    "vel_xyz": [round3_f32(n.vel.x), round3_f32(n.vel.y), round3_f32(n.vel.z)],
                    "goal_xyz": [round3_f32(n.goal.x), round3_f32(n.goal.y), round3_f32(n.goal.z)],
                    "current_zone": n.current_zone,
                    "current_corridor": n.current_corridor,
                    "active_ticket_id": n.active_ticket_id,
                    "ticket_priority": n.ticket_priority,
                    "tau_fb_s": round3_f32(n.last_tau_fb_s)
                })
            })
            .collect();
        self.paginate_items("nodes", &items, query, None)
    }

    /// Dynamically packs a page of items starting at `query.offset` so the full serialized
    /// JSON-RPC response stays strictly within `self.cfg.max_response_bytes`.
    fn paginate_items(
        &self,
        view_name: &str,
        all_items: &[Value],
        query: StateQuery,
        extra: Option<Value>,
    ) -> Value {
        let total = all_items.len();
        let offset = query.offset.min(total);
        let remaining = &all_items[offset..];
        let max_take = query.limit.min(remaining.len());

        let budget = self
            .cfg
            .max_response_bytes
            .saturating_sub(RESPONSE_ENVELOPE_RESERVE_BYTES);

        let mut take = max_take;
        loop {
            let page_slice = &remaining[..take];
            let next_offset = offset + take;
            let next_cursor = if next_offset < total {
                Some(next_offset.to_string())
            } else {
                None
            };
            let candidate = build_page_payload(
                view_name,
                self.world.now_ms(),
                self.estop.is_latched(),
                total,
                offset,
                page_slice,
                next_cursor.as_deref(),
                extra.as_ref(),
            );
            let encoded_len = measure_tool_reply_bytes(&candidate);
            if encoded_len <= budget || take <= 1 {
                return candidate;
            }
            take = (take / 2).max(1);
        }
    }

    fn compute_nearest_safety_ratio(&self) -> (Option<f32>, Option<f32>) {
        let nodes = self.world.scheduler().nodes();
        if nodes.len() < 2 {
            return (None, None);
        }
        let d_phys = self.world.sim().capabilities().d_phys_m;
        let mut min_d = f32::INFINITY;
        for i in 0..nodes.len() {
            for j in (i + 1)..nodes.len() {
                let d = nodes[i].pos.dist(nodes[j].pos);
                if d < min_d {
                    min_d = d;
                }
            }
        }
        if !min_d.is_finite() {
            return (None, None);
        }
        let ratio = if d_phys > 1e-6 {
            Some(min_d / d_phys)
        } else {
            None
        };
        (Some(min_d), ratio)
    }

    fn map_hal_error(&mut self, tool: &str, err: HalError) -> (Value, bool) {
        let (code, payload) = match err {
            HalError::GatewayEstopLatched { reason } => {
                let safe = redact_secrets(&reason);
                (
                    "E_ESTOP",
                    json!({
                        "ok": false,
                        "code": "E_ESTOP",
                        "message": format!("gateway E-STOP latched: {safe}"),
                        "estop_latched": true
                    }),
                )
            }
            HalError::Scheduler(SwarmError::InfeasibleDeadlock {
                code,
                cycle_nodes,
                bottleneck_zones,
                bottleneck_corridors,
                suggestion,
            }) => {
                let safe_sugg = redact_secrets(&suggestion);
                let safe_code = if code.is_empty() {
                    "E_INFEASIBLE_DEADLOCK".to_owned()
                } else {
                    code
                };
                self.log_audit(
                    tool,
                    false,
                    &safe_sugg,
                    None,
                    false,
                    &format!("code={safe_code}"),
                );
                return (
                    json!({
                        "ok": false,
                        "code": safe_code,
                        "message": safe_sugg,
                        "cycle_nodes": cycle_nodes,
                        "bottleneck_zones": bottleneck_zones,
                        "bottleneck_corridors": bottleneck_corridors,
                        "suggestion": safe_sugg
                    }),
                    true,
                );
            }
            HalError::Scheduler(SwarmError::LayerSeparationViolation {
                layer_a,
                layer_b,
                delta_z,
                required_rz_cal,
            }) => (
                "E_LAYER_SEPARATION",
                json!({
                    "ok": false,
                    "code": "E_LAYER_SEPARATION",
                    "message": format!(
                        "layers {layer_a} and {layer_b} separated by {delta_z:.3} m < required r_z_cal {required_rz_cal:.3} m"
                    ),
                    "layer_a": layer_a,
                    "layer_b": layer_b,
                    "delta_z_m": round3_f32(delta_z),
                    "required_rz_cal_m": round3_f32(required_rz_cal)
                }),
            ),
            HalError::Scheduler(SwarmError::InvalidSurfaceZone { zone_id, reason }) => {
                let safe = redact_secrets(&reason);
                (
                    "E_INVALID_ZONE",
                    json!({
                        "ok": false,
                        "code": "E_INVALID_ZONE",
                        "zone_id": zone_id,
                        "message": safe
                    }),
                )
            }
            HalError::Scheduler(SwarmError::InvalidCorridor {
                corridor_id,
                reason,
            }) => {
                let safe = redact_secrets(&reason);
                (
                    "E_INVALID_CORRIDOR",
                    json!({
                        "ok": false,
                        "code": "E_INVALID_CORRIDOR",
                        "corridor_id": corridor_id,
                        "message": safe
                    }),
                )
            }
            HalError::Scheduler(SwarmError::NotFound { entity }) => {
                let safe = redact_secrets(&entity);
                (
                    "E_NOT_FOUND",
                    json!({
                        "ok": false,
                        "code": "E_NOT_FOUND",
                        "message": format!("{safe} not found")
                    }),
                )
            }
            HalError::Scheduler(SwarmError::OperationBlocked { reason }) => {
                let safe = redact_secrets(&reason);
                (
                    "E_BLOCKED",
                    json!({
                        "ok": false,
                        "code": "E_BLOCKED",
                        "message": safe
                    }),
                )
            }
            other => {
                let safe = redact_secrets(&other.to_string());
                (
                    "E_HAL",
                    json!({
                        "ok": false,
                        "code": "E_HAL",
                        "message": safe
                    }),
                )
            }
        };

        let msg = payload
            .get("message")
            .and_then(Value::as_str)
            .unwrap_or("error")
            .to_owned();
        self.log_audit(tool, false, &msg, None, false, &format!("code={code}"));
        (payload, true)
    }
}

#[allow(clippy::too_many_arguments)]
fn build_page_payload(
    view_name: &str,
    now_ms: u32,
    estop_latched: bool,
    total_items: usize,
    offset: usize,
    items: &[Value],
    next_cursor: Option<&str>,
    extra: Option<&Value>,
) -> Value {
    let mut obj = json!({
        "ok": true,
        "view": view_name,
        "now_ms": now_ms,
        "estop_latched": estop_latched,
        "total_items": total_items,
        "offset": offset,
        "returned": items.len(),
        "has_more": next_cursor.is_some(),
        "next_cursor": next_cursor,
        "items": items
    });
    if let (Some(Value::Object(extra_map)), Some(out_map)) = (extra, obj.as_object_mut()) {
        for (k, v) in extra_map {
            out_map.insert(k.clone(), v.clone());
        }
    }
    obj
}

fn measure_tool_reply_bytes(body: &Value) -> usize {
    let envelope = reply_ok(
        Value::from(0u64),
        json!({
            "content": [{"type": "text", "text": body.to_string()}],
            "isError": false
        }),
    );
    serde_json::to_string(&envelope).map_or(usize::MAX, |s| s.len())
}

fn safe_response_id(id: &Value) -> Value {
    if serde_json::to_string(id).is_ok_and(|s| s.len() <= MAX_JSONRPC_ID_BYTES) {
        id.clone()
    } else {
        Value::Null
    }
}

fn bound_response_value(resp: Value, max_bytes: usize) -> Value {
    // Reserve 1 byte for the NDJSON trailing `\n` delimiter so the entire wire line stays <= max_bytes (M05).
    let json_budget = max_bytes.saturating_sub(1);
    if serde_json::to_string(&resp).is_ok_and(|s| s.len() <= json_budget) {
        return resp;
    }
    let raw_id = resp.get("id").cloned().unwrap_or(Value::Null);
    let bounded_id = safe_response_id(&raw_id);
    // First attempt: if only `id` was oversized and `resp` was an object, retry with bounded `id`.
    if bounded_id == Value::Null && raw_id != Value::Null {
        let mut with_null_id = resp;
        if let Some(map) = with_null_id.as_object_mut() {
            map.insert("id".to_owned(), Value::Null);
        }
        if serde_json::to_string(&with_null_id).is_ok_and(|s| s.len() <= json_budget) {
            return with_null_id;
        }
    }
    // Second attempt: bounded JSON-RPC error with safe `id`.
    let with_safe_id = json!({
        "jsonrpc": "2.0",
        "id": bounded_id,
        "error": {
            "code": -32000,
            "message": format!("response exceeded max_response_bytes ({max_bytes})")
        }
    });
    if serde_json::to_string(&with_safe_id).is_ok_and(|s| s.len() <= json_budget) {
        return with_safe_id;
    }
    // Final guarantee: null id + compact message.
    json!({
        "jsonrpc": "2.0",
        "id": Value::Null,
        "error": {
            "code": -32000,
            "message": "response too large"
        }
    })
}

fn enforce_tool_response_budget(id: Value, body: Value, is_err: bool, max_bytes: usize) -> Value {
    // Reserve 1 byte for the trailing `\n` written by `serve()` (M05).
    let json_budget = max_bytes.saturating_sub(1);
    let candidate = reply_ok(
        id.clone(),
        json!({
            "content": [{"type": "text", "text": body.to_string()}],
            "isError": is_err
        }),
    );
    if serde_json::to_string(&candidate).is_ok_and(|s| s.len() <= json_budget) {
        return candidate;
    }

    // If `id` alone blew the budget (M05), drop `id` to null while preserving compact body if it fits.
    let bounded_id = safe_response_id(&id);
    if bounded_id == Value::Null && id != Value::Null {
        let with_null_id = reply_ok(
            Value::Null,
            json!({
                "content": [{"type": "text", "text": body.to_string()}],
                "isError": is_err
            }),
        );
        if serde_json::to_string(&with_null_id).is_ok_and(|s| s.len() <= json_budget) {
            return with_null_id;
        }
    }

    // Hard fallback truncation guarantee so NO response can ever exceed `max_bytes` (including `\n`).
    let fallback = json!({
        "ok": !is_err,
        "truncated": true,
        "max_response_bytes": max_bytes,
        "message": "response compacted to enforce MAX_SWARM_RESPONSE_BYTES; narrow query or paginate with cursor"
    });
    let compact = reply_ok(
        bounded_id,
        json!({
            "content": [{"type": "text", "text": fallback.to_string()}],
            "isError": is_err
        }),
    );
    if serde_json::to_string(&compact).is_ok_and(|s| s.len() <= json_budget) {
        return compact;
    }
    let minimal = reply_ok(
        Value::Null,
        json!({
            "content": [{"type": "text", "text": "{\"truncated\":true}"}],
            "isError": is_err
        }),
    );
    bound_response_value(minimal, max_bytes)
}

fn serialize_bounded_response(resp: &Value, max_bytes: usize) -> String {
    // Reserve 1 byte for the trailing `\n` written by `writeln!(writer, "{line}")` (M05).
    let json_budget = max_bytes.saturating_sub(1);
    if let Ok(s) = serde_json::to_string(resp) {
        if s.len() <= json_budget {
            return s;
        }
    }
    let bounded = bound_response_value(resp.clone(), max_bytes);
    if let Ok(s) = serde_json::to_string(&bounded) {
        if s.len() <= json_budget {
            return s;
        }
    }
    "{\"jsonrpc\":\"2.0\",\"id\":null,\"error\":{\"code\":-32000,\"message\":\"response too large\"}}"
        .to_owned()
}

fn reply_ok(id: Value, result: Value) -> Value {
    json!({"jsonrpc": "2.0", "id": id, "result": result})
}

fn round3_f32(v: f32) -> f32 {
    if v.is_finite() {
        (v * 1000.0).round() / 1000.0
    } else {
        0.0
    }
}

enum LineRead {
    Eof,
    TooLong,
    Line(String),
}

fn read_bounded_line<R: BufRead>(reader: &mut R, limit: usize) -> io::Result<LineRead> {
    let mut buf = Vec::new();
    let mut too_long = false;
    loop {
        let avail = reader.fill_buf()?;
        if avail.is_empty() {
            return if too_long {
                Ok(LineRead::TooLong)
            } else if buf.is_empty() {
                Ok(LineRead::Eof)
            } else {
                Ok(LineRead::Line(String::from_utf8_lossy(&buf).into_owned()))
            };
        }
        if let Some(pos) = avail.iter().position(|&b| b == b'\n') {
            if !too_long {
                if buf.len() + pos <= limit {
                    buf.extend_from_slice(&avail[..pos]);
                } else {
                    too_long = true;
                }
            }
            reader.consume(pos + 1);
            return if too_long {
                Ok(LineRead::TooLong)
            } else {
                Ok(LineRead::Line(String::from_utf8_lossy(&buf).into_owned()))
            };
        }
        let len = avail.len();
        if !too_long {
            if buf.len() + len <= limit {
                buf.extend_from_slice(avail);
            } else {
                too_long = true;
                buf.clear();
            }
        }
        reader.consume(len);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rwc_swarm_hal::ResetAuthorization;
    use std::io::Cursor;
    use std::sync::{Arc, Mutex};

    struct SharedBuf(Arc<Mutex<Vec<u8>>>);
    impl Write for SharedBuf {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            self.0.lock().unwrap().extend_from_slice(buf);
            Ok(buf.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    fn parse_tool_body(resp: &Value) -> (Value, bool) {
        let res = &resp["result"];
        let is_err = res["isError"].as_bool().unwrap();
        let text = res["content"][0]["text"].as_str().unwrap();
        let body: Value = serde_json::from_str(text).unwrap();
        (body, is_err)
    }

    #[test]
    fn lists_all_6_tools_in_sim_only_and_only_2_in_read_only() {
        let mut sim_srv =
            SwarmMcpServer::new(SwarmWorld::default_mcp_world(8), SwarmMcpConfig::default());
        let init = sim_srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}"#,
        );
        assert_eq!(init[0]["result"]["protocolVersion"], "2025-06-18");
        assert_eq!(init[0]["result"]["serverInfo"]["name"], "rwc-swarm-mcp");
        assert!(sim_srv
            .handle_raw_line(r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#)
            .is_empty());

        let list = sim_srv.handle_raw_line(r#"{"jsonrpc":"2.0","id":2,"method":"tools/list"}"#);
        let names: Vec<&str> = list[0]["result"]["tools"]
            .as_array()
            .unwrap()
            .iter()
            .map(|t| t["name"].as_str().unwrap())
            .collect();
        assert_eq!(names.len(), 6);
        for expected in SWARM_MCP_TOOL_NAMES {
            assert!(names.contains(expected), "missing tool {expected}");
        }

        let mut ro_srv = SwarmMcpServer::new(
            SwarmWorld::default_mcp_world(8),
            SwarmMcpConfig {
                mode: PermissionMode::ReadOnly,
                ..SwarmMcpConfig::default()
            },
        );
        let ro_list = ro_srv.handle_raw_line(r#"{"jsonrpc":"2.0","id":3,"method":"tools/list"}"#);
        let ro_names: Vec<&str> = ro_list[0]["result"]["tools"]
            .as_array()
            .unwrap()
            .iter()
            .map(|t| t["name"].as_str().unwrap())
            .collect();
        assert_eq!(ro_names, vec!["get_swarm_state", "stop_all"]);
    }

    #[test]
    fn read_only_blocks_all_4_writes_but_allows_get_swarm_state_and_stop_all() {
        let audit_buf = Arc::new(Mutex::new(Vec::new()));
        let mut srv = SwarmMcpServer::new(
            SwarmWorld::default_mcp_world(6),
            SwarmMcpConfig {
                mode: PermissionMode::ReadOnly,
                burst_capacity: 20.0,
                refill_per_sec: 0.0,
                ..SwarmMcpConfig::default()
            },
        )
        .with_audit_logger(AuditLogger::from_writer(Box::new(SharedBuf(Arc::clone(
            &audit_buf,
        )))));
        let estop_handle = srv.estop_handle();
        assert!(!estop_handle.is_latched());

        // Read-only state query succeeds.
        let r_state = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_swarm_state","arguments":{"view":"summary"}}}"#,
        );
        let (body, is_err) = parse_tool_body(&r_state[0]);
        assert!(!is_err);
        assert_eq!(body["ok"], true);
        assert_eq!(body["mode"], "read-only");
        assert_eq!(body["provenance"], BENCH_PROVENANCE);

        // Every write tool is blocked with E_PERMISSION.
        for tool in [
            "swarm_set_surface_quota",
            "swarm_define_corridor",
            "swarm_grant_ticket",
            "swarm_set_exclusion_zone",
        ] {
            let req = json!({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": tool, "arguments": {}}
            })
            .to_string();
            let resp = srv.handle_raw_line(&req);
            let (b, err) = parse_tool_body(&resp[0]);
            assert!(err, "expected {tool} to be blocked in read-only");
            assert_eq!(b["code"], "E_PERMISSION");
        }

        // stop_all bypasses ReadOnly and immediately latches lock-free ESTOP.
        let r_stop = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"stop_all","arguments":{"reason":"operator_abort"}}}"#,
        );
        let (stop_body, stop_err) = parse_tool_body(&r_stop[0]);
        assert!(!stop_err);
        assert_eq!(stop_body["estop_latched"], true);
        assert_eq!(stop_body["ai_can_reset"], false);
        assert!(estop_handle.is_latched());
        assert!(srv.world().scheduler().is_estop_latched());

        // Verify JSONL audit records logged every decision including estop=true.
        let audit_text = String::from_utf8(audit_buf.lock().unwrap().clone()).unwrap();
        let entries: Vec<Value> = audit_text
            .lines()
            .map(|l| serde_json::from_str(l).unwrap())
            .collect();
        assert_eq!(entries.len(), 6);
        assert_eq!(entries[5]["tool"], "stop_all");
        assert_eq!(entries[5]["estop"], true);
        assert_eq!(entries[5]["allowed"], true);
    }

    #[test]
    fn stop_all_bypasses_exhausted_rate_limit_and_ai_cannot_reset() {
        let mut srv = SwarmMcpServer::new(
            SwarmWorld::default_mcp_world(4),
            SwarmMcpConfig {
                mode: PermissionMode::SimOnly,
                burst_capacity: 1.0,
                refill_per_sec: 0.0,
                ..SwarmMcpConfig::default()
            },
        );
        let estop = srv.estop_handle();

        // First call consumes the sole token.
        let r1 = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_swarm_state","arguments":{}}}"#,
        );
        assert!(!parse_tool_body(&r1[0]).1);

        // Second non-urgent call hits E_RATE.
        let r2 = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"get_swarm_state","arguments":{}}}"#,
        );
        let (b2, err2) = parse_tool_body(&r2[0]);
        assert!(err2);
        assert_eq!(b2["code"], "E_RATE");

        // stop_all STILL succeeds unconditionally and latches lock-free AtomicBool!
        let r3 = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"stop_all","arguments":{"reason":"urgent_estop"}}}"#,
        );
        let (b3, err3) = parse_tool_body(&r3[0]);
        assert!(!err3);
        assert_eq!(b3["estop_latched"], true);
        assert!(estop.is_latched());

        // AI reset is strictly rejected by L3 supervisor.
        assert!(srv
            .world_mut()
            .reset_estop(&ResetAuthorization::AiAgent)
            .is_err());
    }

    #[test]
    fn end_to_end_point_line_surface_exclusion_and_codex_deadlock_via_mcp() {
        use rwc_swarm_core::{AvoidanceConfig, SwapConfig, Vec3};
        use rwc_swarm_hal::{CapabilityEnvelope, SimPhysicsConfig, SwarmRunMode};

        // Spawn node 1 physically inside Zone 1 [-2.0,-0.5]x[-1,1] and node 2 physically inside
        // Zone 2 [0.5,2.0]x[-1,1] so physical `current_zone` reflects real geometric containment (R2-B02).
        let mut world = SwarmWorld::new_sim(
            CapabilityEnvelope::sim_2d_diff_drive(16),
            SimPhysicsConfig::default(),
            AvoidanceConfig::default(),
            SwapConfig::default(),
            SwarmRunMode::SimOnly,
        );
        world.spawn_node(1, Vec3::new(-1.2, 0.0, 0.0), 0.0);
        world.spawn_node(2, Vec3::new(1.2, 0.0, 0.0), std::f32::consts::PI);

        let mut srv = SwarmMcpServer::new(
            world,
            SwarmMcpConfig {
                mode: PermissionMode::SimOnly,
                burst_capacity: 50.0,
                refill_per_sec: 0.0,
                ..SwarmMcpConfig::default()
            },
        );

        // 1. Surface quota: two saturated zones (max_capacity=1, staging_reserve=0) on layer 1.
        let req_surface = json!({
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_surface_quota",
                "arguments": {
                    "layers": [
                        {"layer_id": 1, "z_m": 0.0, "heading_rad": 0.0}
                    ],
                    "zones": [
                        {
                            "zone_id": 1, "layer_id": 1,
                            "polygon_2d": [[-2.0, -1.0], [-0.5, -1.0], [-0.5, 1.0], [-2.0, 1.0]],
                            "target_quota": 1, "max_capacity": 1, "staging_reserve": 0,
                            "priority": 2, "overflow": "park", "allow_bidirectional_exchange": true
                        },
                        {
                            "zone_id": 2, "layer_id": 1,
                            "polygon_2d": [[0.5, -1.0], [2.0, -1.0], [2.0, 1.0], [0.5, 1.0]],
                            "target_quota": 1, "max_capacity": 1, "staging_reserve": 0,
                            "priority": 2, "overflow": "park", "allow_bidirectional_exchange": true
                        }
                    ]
                }
            }
        });
        let resp_s = srv.handle_raw_line(&req_surface.to_string());
        let (bs, errs) = parse_tool_body(&resp_s[0]);
        assert!(!errs, "surface error: {bs}");
        assert_eq!(bs["assigned_total"], 2);
        assert!(!bs["warnings"].as_array().unwrap().is_empty());

        // 2. Define narrow gate corridor between zone 1 and zone 2.
        let req_cor = json!({
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "swarm_define_corridor",
                "arguments": {
                    "corridor_id": 7,
                    "kind": "narrow_gate",
                    "waypoints_xyz": [[-0.5, 0.0, 0.0], [0.5, 0.0, 0.0]],
                    "width_m": 0.20,
                    "direction": "alternating_one_way",
                    "max_speed_m_s": 0.45
                }
            }
        });
        let resp_c = srv.handle_raw_line(&req_cor.to_string());
        let (bc, errc) = parse_tool_body(&resp_c[0]);
        assert!(!errc, "corridor error: {bc}");
        assert_eq!(bc["single_file_enforced"], true);

        // 3. Register conservative SO-101 exclusion cylinder.
        let req_ez = json!({
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_exclusion_zone",
                "arguments": {
                    "zone_id": "so101-desk-arm",
                    "binding": "so101_workspace_cyl",
                    "base_x": 0.0,
                    "base_y": 1.2
                }
            }
        });
        let resp_ez = srv.handle_raw_line(&req_ez.to_string());
        let (bez, errez) = parse_tool_body(&resp_ez[0]);
        assert!(!errez, "exclusion error: {bez}");
        assert_eq!(bez["binding"], "so101_workspace_cyl");

        // 4. Trigger Codex bidirectional saturated swap deadlock through swarm_grant_ticket!
        let n1 = srv.world().scheduler().nodes()[0];
        let n2 = srv.world().scheduler().nodes()[1];
        let z1 = n1.current_zone.unwrap();
        let z2 = n2.current_zone.unwrap();
        assert_ne!(z1, z2);

        let req_t1 = json!({
            "jsonrpc": "2.0",
            "id": 13,
            "method": "tools/call",
            "params": {
                "name": "swarm_grant_ticket",
                "arguments": {
                    "priority": 2,
                    "role": "payload",
                    "node_selector": n1.node_id,
                    "target_xyz_or_station": {
                        "from_zone": z1,
                        "to_zone": z2,
                        "via_corridor": 7,
                        "target_xyz": [1.0, 0.0, 0.0]
                    }
                }
            }
        });
        let resp_t1 = srv.handle_raw_line(&req_t1.to_string());
        let (bt1, err1) = parse_tool_body(&resp_t1[0]);
        assert!(err1);
        assert_eq!(bt1["code"], "E_BLOCKED");

        let req_t2 = json!({
            "jsonrpc": "2.0",
            "id": 14,
            "method": "tools/call",
            "params": {
                "name": "swarm_grant_ticket",
                "arguments": {
                    "priority": 2,
                    "role": "payload",
                    "node_selector": n2.node_id,
                    "target_xyz_or_station": {
                        "from_zone": z2,
                        "to_zone": z1,
                        "via_corridor": 7,
                        "target_xyz": [-1.0, 0.0, 0.0]
                    }
                }
            }
        });
        let resp_t2 = srv.handle_raw_line(&req_t2.to_string());
        let (bt2, err2) = parse_tool_body(&resp_t2[0]);
        assert!(err2);
        assert_eq!(bt2["code"], "E_INFEASIBLE_DEADLOCK");
        assert!(!bt2["cycle_nodes"].as_array().unwrap().is_empty());

        // 5. Grant a valid point ticket and read back via get_swarm_state views.
        let req_t3 = json!({
            "jsonrpc": "2.0",
            "id": 15,
            "method": "tools/call",
            "params": {
                "name": "swarm_grant_ticket",
                "arguments": {
                    "ticket_id": "mission-alpha",
                    "priority": 3,
                    "role": "arm_handoff",
                    "node_selector": "auto_nearest",
                    "target_xyz_or_station": {"station_id": 901, "xyz": [0.58, 1.2, 0.0]},
                    "ttl_ms": 5000
                }
            }
        });
        let resp_t3 = srv.handle_raw_line(&req_t3.to_string());
        let (bt3, err3) = parse_tool_body(&resp_t3[0]);
        assert!(!err3, "ticket error: {bt3}");
        assert_eq!(bt3["client_ticket_ref"], "mission-alpha");

        for view in [
            "summary",
            "surfaces",
            "corridors",
            "tickets",
            "obstacles",
            "nodes",
        ] {
            let q = json!({
                "jsonrpc": "2.0",
                "id": 20,
                "method": "tools/call",
                "params": {"name": "get_swarm_state", "arguments": {"view": view}}
            })
            .to_string();
            let r = srv.handle_raw_line(&q);
            let encoded = serde_json::to_string(&r[0]).unwrap();
            assert!(
                encoded.len() <= MAX_SWARM_RESPONSE_BYTES,
                "view '{view}' exceeded 32 KiB: {} B",
                encoded.len()
            );
            let (b, e) = parse_tool_body(&r[0]);
            assert!(!e, "view '{view}' failed: {b}");
            assert_eq!(b["view"], view);
        }
    }

    #[test]
    fn enforces_64kib_inbound_limit_and_32kib_paginated_outbound_limit() {
        // 150 nodes will force pagination well below the 32 KiB outbound ceiling.
        let mut srv = SwarmMcpServer::new(
            SwarmWorld::default_mcp_world(150),
            SwarmMcpConfig {
                burst_capacity: 100.0,
                refill_per_sec: 0.0,
                max_response_bytes: 4_096, // Tight ceiling to stress pagination loop
                ..SwarmMcpConfig::default()
            },
        );

        let mut cursor: Option<String> = None;
        let mut seen_nodes = 0usize;
        let mut pages = 0usize;
        loop {
            let args = match &cursor {
                Some(c) => json!({"view": "nodes", "cursor": c, "limit": 64}),
                None => json!({"view": "nodes", "limit": 64}),
            };
            let req = json!({
                "jsonrpc": "2.0",
                "id": pages + 1,
                "method": "tools/call",
                "params": {"name": "get_swarm_state", "arguments": args}
            })
            .to_string();
            let resp = srv.handle_raw_line(&req);
            let serialized = serde_json::to_string(&resp[0]).unwrap();
            assert!(
                serialized.len() <= 4_096,
                "page {pages} exceeded 4096 B: {}",
                serialized.len()
            );
            let (body, is_err) = parse_tool_body(&resp[0]);
            assert!(!is_err);
            let returned = body["returned"].as_u64().unwrap() as usize;
            assert!(returned >= 1);
            seen_nodes += returned;
            pages += 1;
            cursor = body["next_cursor"].as_str().map(str::to_owned);
            if cursor.is_none() {
                break;
            }
            assert!(pages < 200, "pagination did not converge");
        }
        assert_eq!(seen_nodes, 150);
        assert!(pages >= 4);

        // Verify inbound > 65_536 B line returns JSON-RPC -32600 over serve() without panic.
        let oversized = format!("{}\n", "x".repeat(MAX_SWARM_REQUEST_BYTES + 128));
        let mut out = Vec::new();
        srv.serve(Cursor::new(oversized.as_bytes()), &mut out)
            .unwrap();
        let line = String::from_utf8(out).unwrap();
        let err_resp: Value = serde_json::from_str(line.trim()).unwrap();
        assert_eq!(err_resp["error"]["code"], -32600);
    }

    #[test]
    fn redacts_secrets_in_audit_and_rejects_invalid_layer_separation() {
        let audit_buf = Arc::new(Mutex::new(Vec::new()));
        let mut srv =
            SwarmMcpServer::new(SwarmWorld::default_mcp_world(4), SwarmMcpConfig::default())
                .with_audit_logger(AuditLogger::from_writer(Box::new(SharedBuf(Arc::clone(
                    &audit_buf,
                )))));

        // Layer spacing 0.10 m < r_z_cal (0.35 m) must fail with E_LAYER_SEPARATION.
        let bad_layers = json!({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_surface_quota",
                "arguments": {
                    "layers": [
                        {"layer_id": 1, "z_m": 0.50},
                        {"layer_id": 2, "z_m": 0.60}
                    ],
                    "zones": [
                        {
                            "zone_id": 1, "layer_id": 1,
                            "polygon_2d": [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]],
                            "target_quota": 2, "max_capacity": 4
                        }
                    ]
                }
            }
        });
        let r = srv.handle_raw_line(&bad_layers.to_string());
        let (b, is_err) = parse_tool_body(&r[0]);
        assert!(is_err);
        assert_eq!(b["code"], "E_LAYER_SEPARATION");

        // Secret passed in stop_all reason must be redacted from both reply and audit log.
        let fake_sk = ["sk-", "proj-SwarmSecretTest998877665544"].concat();
        let stop_req = json!({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "stop_all", "arguments": {"reason": format!("abort {fake_sk}")}}
        });
        let rs = srv.handle_raw_line(&stop_req.to_string());
        assert!(!rs[0].to_string().contains(&fake_sk));
        let audit_text = String::from_utf8(audit_buf.lock().unwrap().clone()).unwrap();
        assert!(!audit_text.contains(&fake_sk));
    }

    #[test]
    fn post_estop_blocks_scheduling_writes_and_tools_list_fits_32kib() {
        let mut srv = SwarmMcpServer::new(
            SwarmWorld::default_mcp_world(4),
            SwarmMcpConfig {
                burst_capacity: 20.0,
                refill_per_sec: 0.0,
                ..SwarmMcpConfig::default()
            },
        );
        let list_resp = srv.handle_raw_line(r#"{"jsonrpc":"2.0","id":1,"method":"tools/list"}"#);
        let list_bytes = serde_json::to_string(&list_resp[0]).unwrap().len();
        assert!(
            list_bytes <= MAX_SWARM_RESPONSE_BYTES,
            "tools/list response too large: {list_bytes} B"
        );

        let r_stop = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"stop_all","arguments":{"reason":"test_latch"}}}"#,
        );
        assert!(!parse_tool_body(&r_stop[0]).1);

        let r_cor = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"swarm_define_corridor","arguments":{"corridor_id":1,"kind":"transit_1d","waypoints_xyz":[[0,0,0],[1,0,0]],"width_m":0.3,"max_speed_m_s":0.4}}}"#,
        );
        let (bc, errc) = parse_tool_body(&r_cor[0]);
        assert!(errc);
        assert_eq!(bc["code"], "E_ESTOP");

        let r_tkt = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"swarm_grant_ticket","arguments":{"priority":1,"role":"payload","node_selector":"auto_nearest","target_xyz_or_station":[1,1,0]}}}"#,
        );
        let (bt, errt) = parse_tool_body(&r_tkt[0]);
        assert!(errt);
        assert_eq!(bt["code"], "E_ESTOP");
    }

    #[test]
    fn sim_only_blocks_non_sim_hardware_while_hardware_armed_allows_it() {
        use rwc_swarm_core::{AvoidanceConfig, SwapConfig};
        use rwc_swarm_hal::{CapabilityEnvelope, SimPhysicsConfig, SwarmRunMode};

        let hw_caps = CapabilityEnvelope::crazyflie_3d_uncalibrated();
        assert!(!hw_caps.is_simulation);

        let hw_world = SwarmWorld::new_sim(
            hw_caps.clone(),
            SimPhysicsConfig::default(),
            AvoidanceConfig::default(),
            SwapConfig::default(),
            SwarmRunMode::HardwareArmed,
        );
        let mut sim_only_srv = SwarmMcpServer::new(
            hw_world.clone(),
            SwarmMcpConfig {
                mode: PermissionMode::SimOnly,
                ..SwarmMcpConfig::default()
            },
        );
        let req = r#"{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"swarm_define_corridor","arguments":{"corridor_id":1,"kind":"transit_1d","waypoints_xyz":[[0,0,0],[1,0,0]],"width_m":0.3,"max_speed_m_s":0.4}}}"#;
        let r_blocked = sim_only_srv.handle_raw_line(req);
        let (bb, errb) = parse_tool_body(&r_blocked[0]);
        assert!(errb);
        assert_eq!(bb["code"], "E_PERMISSION");

        let mut armed_srv = SwarmMcpServer::new(
            hw_world,
            SwarmMcpConfig {
                mode: PermissionMode::HardwareArmed,
                ..SwarmMcpConfig::default()
            },
        );
        let r_ok = armed_srv.handle_raw_line(req);
        let (bo, erro) = parse_tool_body(&r_ok[0]);
        assert!(!erro, "expected HardwareArmed write to succeed: {bo}");
        assert_eq!(bo["ok"], true);
    }

    #[test]
    fn b02_estop_blocks_exclusion_zone_writes_and_protects_so101_and_rejects_swept_fk() {
        use rwc_swarm_core::ExclusionShape;
        use rwc_swarm_hal::So101ExclusionAdapter;

        let mut world = SwarmWorld::default_mcp_world(4);
        world
            .attach_so101(So101ExclusionAdapter::new("so101-primary", 0.0, 1.0))
            .unwrap();
        let mut srv = SwarmMcpServer::new(
            world,
            SwarmMcpConfig {
                burst_capacity: 50.0,
                refill_per_sec: 0.0,
                ..SwarmMcpConfig::default()
            },
        );

        // 1. Unconditional rejection of `so101_swept_fk` EVEN WITH explicit p0_xyz/p1_xyz!
        let swept_req = json!({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_exclusion_zone",
                "arguments": {
                    "zone_id": "fake-fk",
                    "binding": "so101_swept_fk",
                    "shape": "capsule",
                    "p0_xyz": [0.0, 0.0, 0.0],
                    "p1_xyz": [0.1, 0.0, 0.0],
                    "radius_m": 0.001
                }
            }
        });
        let r_swept = srv.handle_raw_line(&swept_req.to_string());
        let (bsw, err_sw) = parse_tool_body(&r_swept[0]);
        assert!(err_sw);
        assert_eq!(bsw["code"], "E_PAYLOAD");

        // 2. Non-zero TTL on `so101_workspace_cyl` is rejected.
        let ttl_so101_req = json!({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_exclusion_zone",
                "arguments": {
                    "zone_id": "so101-ephemeral",
                    "binding": "so101_workspace_cyl",
                    "base_x": 1.0,
                    "base_y": 1.0,
                    "ttl_ms": 100
                }
            }
        });
        let r_ttl = srv.handle_raw_line(&ttl_so101_req.to_string());
        assert!(parse_tool_body(&r_ttl[0]).1);

        // 3. Attempting to shrink/expire/move protected `so101-primary` via static or so101 binding is blocked.
        let shrink_req = json!({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_exclusion_zone",
                "arguments": {
                    "zone_id": "so101-primary",
                    "binding": "static",
                    "shape": "cylinder",
                    "center_x": 0.0,
                    "center_y": 1.0,
                    "radius_m": 0.01,
                    "ttl_ms": 1
                }
            }
        });
        let r_shrink = srv.handle_raw_line(&shrink_req.to_string());
        let (bsh, err_sh) = parse_tool_body(&r_shrink[0]);
        assert!(err_sh);
        assert_eq!(bsh["code"], "E_BLOCKED");

        let move_so101_req = json!({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_exclusion_zone",
                "arguments": {
                    "zone_id": "so101-primary",
                    "binding": "so101_workspace_cyl",
                    "base_x": 9.0,
                    "base_y": 9.0
                }
            }
        });
        let r_move = srv.handle_raw_line(&move_so101_req.to_string());
        let (bmv, err_mv) = parse_tool_body(&r_move[0]);
        assert!(err_mv);
        assert_eq!(bmv["code"], "E_BLOCKED");

        // Verify a second `so101_workspace_cyl` with a different name never displaces primary L3 reflex adapter.
        let second_so101 = json!({
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_exclusion_zone",
                "arguments": {
                    "zone_id": "so101-secondary",
                    "binding": "so101_workspace_cyl",
                    "base_x": 3.0,
                    "base_y": 3.0
                }
            }
        });
        let r_sec = srv.handle_raw_line(&second_so101.to_string());
        assert!(!parse_tool_body(&r_sec[0]).1);
        assert_eq!(
            srv.world()
                .supervisor()
                .reflex_gate()
                .so101_adapter
                .as_ref()
                .unwrap()
                .zone_id,
            "so101-primary"
        );

        // 4. Create a normal unprotected static zone, latch E-STOP, then verify overwriting it returns E_ESTOP
        // and leaves radius unchanged!
        let static_req = json!({
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_exclusion_zone",
                "arguments": {
                    "zone_id": "temp-pillar",
                    "binding": "static",
                    "shape": "cylinder",
                    "center_x": 2.0,
                    "center_y": 0.0,
                    "radius_m": 1.0,
                    "ttl_ms": 0
                }
            }
        });
        assert!(!parse_tool_body(&srv.handle_raw_line(&static_req.to_string())[0]).1);

        let r_stop = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"stop_all","arguments":{"reason":"b02_estop"}}}"#,
        );
        assert!(!parse_tool_body(&r_stop[0]).1);

        let post_estop_overwrite = json!({
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_exclusion_zone",
                "arguments": {
                    "zone_id": "temp-pillar",
                    "binding": "static",
                    "shape": "cylinder",
                    "center_x": 2.0,
                    "center_y": 0.0,
                    "radius_m": 0.01,
                    "ttl_ms": 1
                }
            }
        });
        let r_post = srv.handle_raw_line(&post_estop_overwrite.to_string());
        let (bpost, err_post) = parse_tool_body(&r_post[0]);
        assert!(err_post);
        assert_eq!(bpost["code"], "E_ESTOP");

        // Confirm `temp-pillar` radius stayed 1.0 m and ttl_ms stayed 0.
        let pillar = srv
            .world()
            .scheduler()
            .points()
            .exclusion_zones()
            .iter()
            .find(|z| z.zone_id == "temp-pillar")
            .unwrap();
        assert_eq!(pillar.ttl_ms, 0);
        match pillar.shape {
            ExclusionShape::Cylinder { radius_m, .. } => assert!((radius_m - 1.0).abs() < 1e-6),
            other => panic!("unexpected shape: {other:?}"),
        }
    }

    #[test]
    fn b03_forbids_forging_rtb_charge_and_protects_l3_rtb_ticket() {
        use rwc_swarm_core::{TicketRole, TicketTarget, Vec3};

        let mut world = SwarmWorld::default_mcp_world(4);
        // Inject a genuine L3 low-battery RTB ticket on node 1.
        let rtb = world
            .scheduler_mut()
            .inject_l3_rtb_ticket(1, TicketTarget::Position(Vec3::new(-2.0, -2.0, 0.0)), 0, 0)
            .unwrap();
        assert_eq!(rtb.ticket.role, TicketRole::RtbCharge);

        let mut srv = SwarmMcpServer::new(world, SwarmMcpConfig::default());

        // tools/list must NOT advertise rtb_charge in swarm_grant_ticket enum.
        let list = srv.handle_raw_line(r#"{"jsonrpc":"2.0","id":1,"method":"tools/list"}"#);
        let grant_schema = list[0]["result"]["tools"]
            .as_array()
            .unwrap()
            .iter()
            .find(|t| t["name"] == "swarm_grant_ticket")
            .unwrap();
        let roles: Vec<&str> = grant_schema["inputSchema"]["properties"]["role"]["enum"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap())
            .collect();
        assert!(!roles.contains(&"rtb_charge"));

        // Forging rtb_charge via MCP must be hard-rejected with E_PERMISSION.
        let forge_req = json!({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "swarm_grant_ticket",
                "arguments": {
                    "priority": 3,
                    "role": "rtb_charge",
                    "node_selector": 1,
                    "target_xyz_or_station": [5.0, 5.0, 0.0],
                    "ttl_ms": 1
                }
            }
        });
        let r_forge = srv.handle_raw_line(&forge_req.to_string());
        let (bf, errf) = parse_tool_body(&r_forge[0]);
        assert!(errf);
        assert_eq!(bf["code"], "E_PERMISSION");

        // Original L3 RTB ticket remains intact on node 1.
        let active = srv
            .world()
            .scheduler()
            .points()
            .active_ticket_for_node(1, 0)
            .unwrap();
        assert_eq!(active.ticket_id, rtb.ticket.ticket_id);
        assert_eq!(active.role, TicketRole::RtbCharge);
        assert_eq!(active.ttl_ms, 0);
    }

    #[test]
    fn m05_long_40k_jsonrpc_id_never_exceeds_32kib_outbound_limit_and_stop_all_still_latches() {
        let mut srv = SwarmMcpServer::new(
            SwarmWorld::default_mcp_world(4),
            SwarmMcpConfig {
                burst_capacity: 50.0,
                refill_per_sec: 0.0,
                ..SwarmMcpConfig::default()
            },
        );
        let huge_id = "A".repeat(40_000);

        // 1. Codex black-box counterexample: 40,000-char id on `ping` via serve().
        let ping_req = format!(
            "{}\n",
            json!({"jsonrpc": "2.0", "id": huge_id, "method": "ping"})
        );
        assert!(ping_req.len() < MAX_SWARM_REQUEST_BYTES);
        let mut out = Vec::new();
        srv.serve(Cursor::new(ping_req.as_bytes()), &mut out)
            .unwrap();
        let line = String::from_utf8(out).unwrap();
        let trimmed = line.trim();
        assert!(
            trimmed.len() <= MAX_SWARM_RESPONSE_BYTES,
            "ping with 40k id exceeded 32 KiB: {} B",
            trimmed.len()
        );
        let parsed: Value = serde_json::from_str(trimmed).unwrap();
        assert_eq!(parsed["id"], Value::Null);

        // 2. Same 40k id on `tools/list` and `initialize` via handle_raw_line().
        for method in ["initialize", "tools/list", "unknown/method"] {
            let req = json!({"jsonrpc": "2.0", "id": huge_id, "method": method}).to_string();
            let resps = srv.handle_raw_line(&req);
            let serialized = serde_json::to_string(&resps[0]).unwrap();
            assert!(
                serialized.len() <= MAX_SWARM_RESPONSE_BYTES,
                "method '{method}' with 40k id exceeded 32 KiB: {} B",
                serialized.len()
            );
        }

        // 3. Even with a 40k id, `stop_all` MUST still latch lock-free E-STOP AND stay <= 32 KiB!
        let stop_req = json!({
            "jsonrpc": "2.0",
            "id": huge_id,
            "method": "tools/call",
            "params": {"name": "stop_all", "arguments": {"reason": "huge_id_estop"}}
        })
        .to_string();
        let resps = srv.handle_raw_line(&stop_req);
        let serialized = serde_json::to_string(&resps[0]).unwrap();
        assert!(
            serialized.len() <= MAX_SWARM_RESPONSE_BYTES,
            "stop_all with 40k id exceeded 32 KiB: {} B",
            serialized.len()
        );
        assert!(srv.estop_handle().is_latched());
        let (body, is_err) = parse_tool_body(&resps[0]);
        assert!(!is_err);
        assert_eq!(body["estop_latched"], true);

        // 4. Verify M04 honest clock semantics in initialize instructions + M09 coordinate guard.
        let mut srv2 =
            SwarmMcpServer::new(SwarmWorld::default_mcp_world(4), SwarmMcpConfig::default());
        let init = srv2.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}"#,
        );
        let instr = init[0]["result"]["instructions"].as_str().unwrap();
        assert!(instr.contains("no background wall-clock thread"));

        let huge_poly = json!({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_surface_quota",
                "arguments": {
                    "layers": [{"layer_id": 1, "z_m": 0.0}],
                    "zones": [{
                        "zone_id": 1, "layer_id": 1,
                        "polygon_2d": [[0.0, 0.0], [1e9, 0.0], [1e9, 1e9]],
                        "target_quota": 1, "max_capacity": 1
                    }]
                }
            }
        });
        let r_poly = srv2.handle_raw_line(&huge_poly.to_string());
        let (bp, errp) = parse_tool_body(&r_poly[0]);
        assert!(errp);
        assert_eq!(bp["code"], "E_PAYLOAD");
    }

    #[test]
    fn r2_m05_boundary_32731_char_id_with_newline_and_derived_so101_handoff_bounds() {
        let mut srv =
            SwarmMcpServer::new(SwarmWorld::default_mcp_world(4), SwarmMcpConfig::default());

        // 1. Exact boundary counterexample: 32,731-char id on `ping` would produce 32,768 B JSON + 1 B '\n' = 32,769 B!
        // With 1-byte newline reserve, the COMPLETE wire output INCLUDING '\n' MUST stay <= 32,768 B.
        let boundary_id = "B".repeat(32_731);
        let req_line = format!(
            "{}\n",
            json!({"jsonrpc": "2.0", "id": boundary_id, "method": "ping"})
        );
        let mut out = Vec::new();
        srv.serve(Cursor::new(req_line.as_bytes()), &mut out)
            .unwrap();
        assert!(
            out.len() <= MAX_SWARM_RESPONSE_BYTES,
            "wire line INCLUDING newline exceeded 32,768 B: {} B",
            out.len()
        );
        assert!(out.ends_with(b"\n"));
        let parsed: Value = serde_json::from_slice(&out).unwrap();
        assert_eq!(parsed["id"], Value::Null);

        // 2. R2-M05-mcp: `base_x = 10_000.0` produces derived `handoff_station_pos.x = 10_000.58 > MAX_MCP_COORD_M` -> MUST reject!
        let edge_so101 = json!({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "swarm_set_exclusion_zone",
                "arguments": {
                    "zone_id": "so101-edge",
                    "binding": "so101_workspace_cyl",
                    "base_x": 10_000.0,
                    "base_y": 0.0
                }
            }
        });
        let resp = srv.handle_raw_line(&edge_so101.to_string());
        let (body, is_err) = parse_tool_body(&resp[0]);
        assert!(
            is_err,
            "expected out-of-bounds derived handoff_station_pos to be rejected"
        );
        assert_eq!(body["code"], "E_PAYLOAD");
    }
}
