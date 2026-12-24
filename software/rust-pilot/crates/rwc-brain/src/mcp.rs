//! Native stdio JSON-RPC 2.0 MCP server for RWC-H1A.
//!
//! Features:
//! - Dynamic tool list synced with currently seated modules (`notifications/tools/list_changed`).
//! - Token-bucket rate limiter (bypassed unconditionally by `stop_all`).
//! - Strict 64 KiB (`65_536` B) bounded request line reader (no unbounded allocation).
//! - `--read-only` mode allowing inspection and `stop_all` while blocking motion/resume.

use std::io::{self, BufRead, Write};
use std::path::PathBuf;
use std::time::Instant;

use rwc_core::{
    ControlCommand, FaceExpr, FingertipKit, PilotHandle, RobotProfile, RobotSnapshot, Side,
    TargetBox, ARM_SPEED_DEFAULT_DEG_S, SO101_JOINT_NAMES,
};
use serde_json::{json, Value};

use crate::backend::ToolSpec;
use crate::governance::{redact_secrets, AuditLogger, PermissionMode};

pub const SUPPORTED_MCP_VERSIONS: &[&str] = &["2025-06-18", "2025-03-26", "2024-11-05"];
pub const MAX_REQUEST_BYTES: usize = 65_536;

/// Simple token-bucket rate limiter for non-urgent MCP tool calls.
#[derive(Debug, Clone)]
pub struct TokenBucket {
    capacity: f64,
    tokens: f64,
    refill_per_sec: f64,
    last: Instant,
}

impl TokenBucket {
    pub fn new(capacity: f64, refill_per_sec: f64) -> Self {
        Self {
            capacity: capacity.max(1.0),
            tokens: capacity.max(1.0),
            refill_per_sec: refill_per_sec.max(0.0),
            last: Instant::now(),
        }
    }

    pub fn try_take(&mut self, cost: f64) -> bool {
        let now = Instant::now();
        let elapsed = now.saturating_duration_since(self.last).as_secs_f64();
        self.last = now;
        self.tokens = (self.tokens + elapsed * self.refill_per_sec).min(self.capacity);
        if self.tokens >= cost {
            self.tokens -= cost;
            true
        } else {
            false
        }
    }
}

/// Build the dynamic tool catalog matching currently seated modules.
pub fn dynamic_tool_schemas(snap: &RobotSnapshot, read_only: bool) -> Vec<ToolSpec> {
    let mut tools = vec![
        ToolSpec {
            name: "get_state".to_owned(),
            description: "Return full RWC-H1A state snapshot (safety, arms, TCP, grippers, base, head, loop jitter). Arm, head and gripper positions are measured: they are null (arms, head) or outdated (grippers) unless 'feedback' is 'fresh'. Base odometry and speeds are worked out from the commands, not measured. 'target_reached' is set only after the core reported the move as done and a reading confirms it. 'safety_reason' and 'link_error' say why the robot stopped.".to_owned(),
            input_schema: json!({"type": "object", "properties": {}, "additionalProperties": false}),
            read_only: true,
            urgent: false,
        },
        ToolSpec {
            name: "list_ports".to_owned(),
            description: "List all 6 logical H-class ports, seated module manifests, digests, and latch status.".to_owned(),
            input_schema: json!({"type": "object", "properties": {}, "additionalProperties": false}),
            read_only: true,
            urgent: false,
        },
        ToolSpec {
            name: "get_scene_objects".to_owned(),
            description: "Return tabletop sandbox state: table and bin_a bounds, all 3 blocks' (x,y,z) mm positions, held state, in_bin status, normalized camera (u,v,w,h) boxes, and goal progress.".to_owned(),
            input_schema: json!({"type": "object", "properties": {}, "additionalProperties": false}),
            read_only: true,
            urgent: false,
        },
        ToolSpec {
            name: "stop_all".to_owned(),
            description: "Immediate emergency stop: zeroes wheel velocities, halts trajectories, relaxes outputs. Bypasses rate limit and queue. An error means that the core may not have received it: use the E-STOP button on the robot.".to_owned(),
            input_schema: json!({
                "type": "object",
                "properties": {"reason": {"type": "string", "description": "Optional stop reason"}},
                "additionalProperties": false
            }),
            read_only: true,
            urgent: true,
        },
    ];

    if read_only {
        return tools;
    }

    let has_arm = snap.has_module("arm-h1a");
    let has_base = snap.has_module("base-h1a");
    let has_head = snap.has_module("head-h1a");
    let has_p1 = snap.has_module("hand-p1");

    if has_arm {
        tools.push(ToolSpec {
            name: "move_arm".to_owned(),
            description: "Move left or right 5-DOF arm to a named pose or joint angles (deg). Returns when the target is sent, not when it is reached: poll get_state. A new target replaces the running one.".to_owned(),
            input_schema: json!({
                "type": "object",
                "required": ["side"],
                "properties": {
                    "side": {"type": "string", "enum": ["left", "right"]},
                    "pose": {"type": "string", "enum": ["rest","down","ready","reach","table","handover","hold","wave"]},
                    "q_deg": {"type": "array", "items": {"type": "number"}, "minItems": 5, "maxItems": 5},
                    "speed_deg_s": {"type": "number", "minimum": 5, "maximum": 60, "default": ARM_SPEED_DEFAULT_DEG_S}
                }
            }),
            read_only: false,
            urgent: false,
        });
        tools.push(ToolSpec {
            name: "nudge_tcp".to_owned(),
            description: "Nudge end-effector TCP by (dx, dy, dz) mm in the robot frame via damped-least-squares IK. Refused with E_BUSY while the arm is still moving.".to_owned(),
            input_schema: json!({
                "type": "object",
                "required": ["side", "dx_mm", "dy_mm", "dz_mm"],
                "properties": {
                    "side": {"type": "string", "enum": ["left", "right"]},
                    "dx_mm": {"type": "number"},
                    "dy_mm": {"type": "number"},
                    "dz_mm": {"type": "number"},
                    "speed_deg_s": {"type": "number", "minimum": 5, "maximum": 60, "default": ARM_SPEED_DEFAULT_DEG_S}
                }
            }),
            read_only: false,
            urgent: false,
        });
    }

    if has_base {
        tools.push(ToolSpec {
            name: "drive_base".to_owned(),
            description: "Command 4-wheel omni-base velocity (mm/s, deg/s) with automatic TTL decay and tilt guard.".to_owned(),
            input_schema: json!({
                "type": "object",
                "required": ["vx_mm_s", "vy_mm_s", "wz_deg_s"],
                "properties": {
                    "vx_mm_s": {"type": "number", "minimum": -150, "maximum": 150},
                    "vy_mm_s": {"type": "number", "minimum": -150, "maximum": 150},
                    "wz_deg_s": {"type": "number", "minimum": -45, "maximum": 45},
                    "ttl_ms": {"type": "integer", "minimum": 50, "maximum": 500, "default": 250}
                }
            }),
            read_only: false,
            urgent: false,
        });
    }

    if has_p1 {
        tools.push(ToolSpec {
            name: "set_gripper".to_owned(),
            description: "Open or close the P1 parallel gripper to target width (0..56 mm)."
                .to_owned(),
            input_schema: json!({
                "type": "object",
                "required": ["side", "width_mm"],
                "properties": {
                    "side": {"type": "string", "enum": ["left", "right"]},
                    "width_mm": {"type": "number", "minimum": 0, "maximum": 56},
                    "speed_mm_s": {"type": "number", "minimum": 2, "maximum": 40, "default": 20}
                }
            }),
            read_only: false,
            urgent: false,
        });
        tools.push(ToolSpec {
            name: "grip_until_force".to_owned(),
            description: "Close P1 gripper until reaching force (N). Enforces 8.0 N soft-tip (finray) cap and 15.0 N hard-tip agent cap.".to_owned(),
            input_schema: json!({
                "type": "object",
                "required": ["side", "force_n"],
                "properties": {
                    "side": {"type": "string", "enum": ["left", "right"]},
                    "force_n": {"type": "number", "minimum": 0.5, "maximum": 15},
                    "speed_mm_s": {"type": "number", "minimum": 2, "maximum": 40, "default": 20}
                }
            }),
            read_only: false,
            urgent: false,
        });
    }

    if has_head {
        tools.push(ToolSpec {
            name: "look_at".to_owned(),
            description: "Aim the 2-DOF neck by (yaw_deg, pitch_deg) or 3D robot-frame point (x_mm, y_mm, z_mm).".to_owned(),
            input_schema: json!({
                "type": "object",
                "properties": {
                    "yaw_deg": {"type": "number", "minimum": -90, "maximum": 90},
                    "pitch_deg": {"type": "number", "minimum": -35, "maximum": 35},
                    "x_mm": {"type": "number"},
                    "y_mm": {"type": "number"},
                    "z_mm": {"type": "number"},
                    "speed_deg_s": {"type": "number", "minimum": 5, "maximum": 90, "default": 60}
                }
            }),
            read_only: false,
            urgent: false,
        });
        tools.push(ToolSpec {
            name: "set_face".to_owned(),
            description: "Set head display expression (neutral, happy, speaking, thinking, alert, surprised, sad, listening, sleep, error).".to_owned(),
            input_schema: json!({
                "type": "object",
                "required": ["expression"],
                "properties": {
                    "expression": {"type": "string"}
                }
            }),
            read_only: false,
            urgent: false,
        });
    }

    if has_head || has_arm {
        tools.push(ToolSpec {
            name: "track_target".to_owned(),
            description: "Set normalized bounding box (u, v, w, h) in [0,1] for the 200 Hz visual servo, or clear=true to stop tracking.".to_owned(),
            input_schema: json!({
                "type": "object",
                "properties": {
                    "u": {"type": "number", "minimum": 0, "maximum": 1},
                    "v": {"type": "number", "minimum": 0, "maximum": 1},
                    "w": {"type": "number", "minimum": 0, "maximum": 1},
                    "h": {"type": "number", "minimum": 0, "maximum": 1},
                    "clear": {"type": "boolean"}
                }
            }),
            read_only: false,
            urgent: false,
        });
    }

    tools.push(ToolSpec {
        name: "reset_scene".to_owned(),
        description: "Reset the tabletop pick-and-place physics sandbox, restoring all 3 colored blocks to their initial positions and clearing progress.".to_owned(),
        input_schema: json!({"type": "object", "properties": {}, "additionalProperties": false}),
        read_only: false,
        urgent: false,
    });

    tools.push(ToolSpec {
        name: "resume".to_owned(),
        description: "Arm from Disarmed or clear E-STOP/Fault and re-arm (requires confirmed=true). On real hardware someone must also press the confirm button on the robot within 10 s; this call waits for it and succeeds only after the core has confirmed.".to_owned(),
        input_schema: json!({
            "type": "object",
            "required": ["confirmed"],
            "properties": {
                "confirmed": {"type": "boolean"}
            }
        }),
        read_only: false,
        urgent: false,
    });

    tools
}

pub struct McpConfig {
    pub read_only: bool,
    pub mode: PermissionMode,
    pub profile: RobotProfile,
    pub audit_log: Option<PathBuf>,
    pub max_request_bytes: usize,
    pub burst_capacity: f64,
    pub refill_per_sec: f64,
}

impl McpConfig {
    pub fn effective_mode(&self) -> PermissionMode {
        if self.read_only {
            PermissionMode::ReadOnly
        } else {
            self.mode
        }
    }
}

impl Default for McpConfig {
    fn default() -> Self {
        Self {
            read_only: false,
            mode: PermissionMode::SimOnly,
            profile: RobotProfile::H1a,
            audit_log: None,
            max_request_bytes: MAX_REQUEST_BYTES,
            burst_capacity: 12.0,
            refill_per_sec: 5.0,
        }
    }
}

pub struct McpServer {
    handle: PilotHandle,
    cfg: McpConfig,
    bucket: TokenBucket,
    initialized: bool,
    last_port_sig: String,
    audit: Option<AuditLogger>,
}

impl McpServer {
    pub fn new(handle: PilotHandle, cfg: McpConfig) -> Self {
        let audit = cfg
            .audit_log
            .as_ref()
            .and_then(|p| match AuditLogger::open(p) {
                Ok(l) => Some(l),
                Err(e) => {
                    eprintln!(
                        "rwc-pilot: audit log open warning ({}): {}",
                        p.display(),
                        redact_secrets(&e.to_string())
                    );
                    None
                }
            });
        let sig = port_signature(&handle.snapshot());
        let bucket = TokenBucket::new(cfg.burst_capacity, cfg.refill_per_sec);
        Self {
            handle,
            cfg,
            bucket,
            initialized: false,
            last_port_sig: sig,
            audit,
        }
    }

    /// Construct an `McpServer` failing fast if `cfg.audit_log` cannot be opened.
    pub fn try_new(handle: PilotHandle, cfg: McpConfig) -> io::Result<Self> {
        let audit = match &cfg.audit_log {
            Some(p) => Some(AuditLogger::open(p)?),
            None => None,
        };
        let sig = port_signature(&handle.snapshot());
        let bucket = TokenBucket::new(cfg.burst_capacity, cfg.refill_per_sec);
        Ok(Self {
            handle,
            cfg,
            bucket,
            initialized: false,
            last_port_sig: sig,
            audit,
        })
    }

    /// Attach a custom [`AuditLogger`] (useful for in-memory testing).
    pub fn with_audit_logger(mut self, logger: AuditLogger) -> Self {
        self.audit = Some(logger);
        self
    }

    #[allow(clippy::too_many_arguments)]
    fn log_audit(
        &mut self,
        tool: &str,
        allowed: bool,
        reason: &str,
        clamped_speed: Option<f64>,
        clamped_force_n: Option<f64>,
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
                clamped_force_n,
                estop,
                summary,
            );
        }
    }

    /// Run blocking JSON-RPC 2.0 loop over `reader` / `writer` until EOF.
    pub fn serve<R: BufRead, W: Write>(&mut self, mut reader: R, mut writer: W) -> io::Result<()> {
        loop {
            match read_bounded_line(&mut reader, self.cfg.max_request_bytes)? {
                LineRead::Eof => return Ok(()),
                LineRead::TooLong => {
                    let err = json!({
                        "jsonrpc": "2.0",
                        "id": Value::Null,
                        "error": {"code": -32600, "message": format!("request exceeds {} bytes", self.cfg.max_request_bytes)}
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
                        writeln!(writer, "{resp}")?;
                    }
                    if let Some(notif) = self.poll_tools_changed() {
                        writeln!(writer, "{notif}")?;
                    }
                    writer.flush()?;
                }
            }
        }
    }

    pub fn poll_tools_changed(&mut self) -> Option<Value> {
        if !self.initialized {
            return None;
        }
        let sig = port_signature(&self.handle.snapshot());
        if sig != self.last_port_sig {
            self.last_port_sig = sig;
            Some(json!({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}))
        } else {
            None
        }
    }

    /// Parse and process one JSON-RPC line (object or batch array).
    pub fn handle_raw_line(&mut self, line: &str) -> Vec<Value> {
        if line.len() > self.cfg.max_request_bytes {
            return vec![json!({
                "jsonrpc": "2.0",
                "id": Value::Null,
                "error": {"code": -32600, "message": format!("request exceeds {} bytes", self.cfg.max_request_bytes)}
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

    pub fn handle_message(&mut self, msg: &Value) -> Option<Value> {
        let id = msg.get("id").cloned();
        let method = msg.get("method").and_then(Value::as_str).unwrap_or("");
        let params = msg.get("params").cloned().unwrap_or_else(|| json!({}));

        match method {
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
                let snap = self.handle.snapshot();
                let eff_mode = self.cfg.effective_mode();
                Some(reply_ok(
                    id.unwrap_or(Value::Null),
                    json!({
                        "protocolVersion": chosen,
                        "capabilities": {"tools": {"listChanged": true}, "logging": {}},
                        "serverInfo": {
                            "name": "rwc-pilot",
                            "title": format!("RealWorldClaw Pilot ({})", self.cfg.profile.display_name()),
                            "profile": self.cfg.profile.as_str(),
                            "version": env!("CARGO_PKG_VERSION")
                        },
                        "instructions": format!(
                            "{} control stack (profile={}, simulation={}, mode={}, read_only={}). Call get_state first. {} Call stop_all immediately on any unexpected event.",
                            self.cfg.profile.display_name(),
                            self.cfg.profile.as_str(),
                            snap.simulation,
                            eff_mode.as_str(),
                            eff_mode == PermissionMode::ReadOnly,
                            match self.cfg.profile {
                                RobotProfile::H1a => "Coordinates are mm (x right, y forward, z up). Moves return at once: poll get_state until target_reached. A refused or failed move stops the robot with safety_state 'fault'.".to_owned(),
                                RobotProfile::So101 => format!("6-DOF Feetech STS3215 desk-arm profile (joints: {:?}, 1 Mbps, gripper protection Max_Torque=500 / Protection_Current=250; virtual/host sim unless --mode hardware-armed).", SO101_JOINT_NAMES),
                            }
                        )
                    }),
                ))
            }
            "notifications/initialized" => {
                self.initialized = true;
                self.last_port_sig = port_signature(&self.handle.snapshot());
                None
            }
            "ping" | "logging/setLevel" => id.map(|mid| reply_ok(mid, json!({}))),
            "tools/list" => {
                let snap = self.handle.snapshot();
                self.last_port_sig = port_signature(&snap);
                let ro = self.cfg.effective_mode() == PermissionMode::ReadOnly;
                let tools: Vec<Value> = dynamic_tool_schemas(&snap, ro)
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
                    reply_ok(
                        mid,
                        json!({
                            "content": [{"type": "text", "text": body.to_string()}],
                            "isError": is_err
                        }),
                    )
                })
            }
            _ => id.map(|mid| {
                json!({
                    "jsonrpc": "2.0",
                    "id": mid,
                    "error": {"code": -32601, "message": format!("method not found: {method}")}
                })
            }),
        }
    }

    fn dispatch_tool(&mut self, name: &str, args: &Value) -> (Value, bool) {
        // Urgent safety path: unconditionally bypasses rate limit, permission mode, and queue.
        if name == "stop_all" {
            let reason = redact_secrets(
                args.get("reason")
                    .and_then(Value::as_str)
                    .unwrap_or("mcp_stop_all"),
            );
            // The stop itself does not wait for the queue; only the report on it does.
            let out = self.handle.call(ControlCommand::StopAll {
                reason: reason.clone(),
            });
            let safe_msg = redact_secrets(&out.message);
            self.log_audit(
                name,
                out.ok,
                if out.ok { &reason } else { &safe_msg },
                None,
                None,
                true,
                &format!("code={}", out.code),
            );
            return (
                json!({"ok": out.ok, "code": out.code, "message": safe_msg, "reason": reason}),
                !out.ok,
            );
        }

        if !self.bucket.try_take(1.0) {
            let msg = "rate limit exceeded; stop_all always bypasses";
            self.log_audit(name, false, msg, None, None, false, "code=E_RATE");
            return (json!({"ok": false, "code": "E_RATE", "message": msg}), true);
        }

        match name {
            "get_state" => {
                let snap = self.handle.snapshot();
                self.log_audit(name, true, "ok", None, None, false, "read_only_query");
                return (serde_json::to_value(snap).unwrap_or(Value::Null), false);
            }
            "list_ports" => {
                let snap = self.handle.snapshot();
                self.log_audit(name, true, "ok", None, None, false, "read_only_query");
                return (json!({"ok": true, "ports": snap.ports}), false);
            }
            "get_scene_objects" => {
                let snap = self.handle.snapshot();
                self.log_audit(name, true, "ok", None, None, false, "read_only_query");
                return (
                    serde_json::to_value(snap.scene).unwrap_or(Value::Null),
                    false,
                );
            }
            _ => {}
        }

        let snap = self.handle.snapshot();
        if let Err(deny_msg) = self
            .cfg
            .effective_mode()
            .check_mutation(name, snap.simulation)
        {
            let safe_msg = redact_secrets(&deny_msg);
            self.log_audit(
                name,
                false,
                &safe_msg,
                None,
                None,
                false,
                "code=E_PERMISSION",
            );
            return (
                json!({"ok": false, "code": "E_PERMISSION", "message": safe_msg}),
                true,
            );
        }

        let cmd = match parse_tool_command(name, args) {
            Ok(c) => c,
            Err(msg) => {
                let safe_msg = redact_secrets(&msg);
                self.log_audit(name, false, &safe_msg, None, None, false, "code=E_PAYLOAD");
                return (
                    json!({"ok": false, "code": "E_PAYLOAD", "message": safe_msg}),
                    true,
                );
            }
        };
        let (clamped_speed, clamped_force_n) = extract_clamped_limits(&cmd, &snap);
        let is_estop = matches!(cmd, ControlCommand::StopAll { .. });
        let mut outcome = self.handle.call(cmd);
        outcome.message = redact_secrets(&outcome.message);
        let is_err = !outcome.ok;
        self.log_audit(
            name,
            outcome.ok,
            if outcome.ok { "ok" } else { &outcome.message },
            clamped_speed,
            clamped_force_n,
            is_estop,
            &format!("code={}", outcome.code),
        );
        (serde_json::to_value(outcome).unwrap_or(Value::Null), is_err)
    }
}

fn parse_side(args: &Value) -> Result<Side, String> {
    match args.get("side").and_then(Value::as_str) {
        Some("left") => Ok(Side::Left),
        Some("right") => Ok(Side::Right),
        _ => Err("missing or invalid 'side' (expected 'left' or 'right')".to_owned()),
    }
}

pub fn parse_tool_command(name: &str, args: &Value) -> Result<ControlCommand, String> {
    match name {
        "stop_all" => Ok(ControlCommand::StopAll {
            reason: args
                .get("reason")
                .and_then(Value::as_str)
                .unwrap_or("stop_all")
                .to_owned(),
        }),
        "resume" => Ok(ControlCommand::Resume {
            confirmed: args
                .get("confirmed")
                .and_then(Value::as_bool)
                .unwrap_or(false),
        }),
        "reset_scene" => Ok(ControlCommand::ResetScene),
        "move_arm" => {
            let side = parse_side(args)?;
            let speed = args
                .get("speed_deg_s")
                .and_then(Value::as_f64)
                .unwrap_or(ARM_SPEED_DEFAULT_DEG_S);
            if let Some(pose) = args.get("pose").and_then(Value::as_str) {
                Ok(ControlCommand::MoveArmPose {
                    side,
                    pose: pose.to_owned(),
                    speed_deg_s: speed,
                })
            } else if let Some(arr) = args.get("q_deg").and_then(Value::as_array) {
                if arr.len() != 5 {
                    return Err("q_deg must have 5 numbers".to_owned());
                }
                let mut q = [0.0; 5];
                for (i, v) in arr.iter().enumerate() {
                    q[i] = v.as_f64().ok_or("q_deg entries must be numbers")?;
                }
                Ok(ControlCommand::MoveArmJoints {
                    side,
                    q_deg: q,
                    speed_deg_s: speed,
                })
            } else {
                Err("move_arm requires 'pose' or 'q_deg'".to_owned())
            }
        }
        "nudge_tcp" => Ok(ControlCommand::NudgeTcp {
            side: parse_side(args)?,
            dx_mm: args
                .get("dx_mm")
                .and_then(Value::as_f64)
                .ok_or("missing dx_mm")?,
            dy_mm: args
                .get("dy_mm")
                .and_then(Value::as_f64)
                .ok_or("missing dy_mm")?,
            dz_mm: args
                .get("dz_mm")
                .and_then(Value::as_f64)
                .ok_or("missing dz_mm")?,
            speed_deg_s: args
                .get("speed_deg_s")
                .and_then(Value::as_f64)
                .unwrap_or(ARM_SPEED_DEFAULT_DEG_S),
        }),
        "drive_base" => Ok(ControlCommand::DriveBase {
            vx_mm_s: args
                .get("vx_mm_s")
                .and_then(Value::as_f64)
                .ok_or("missing vx_mm_s")?,
            vy_mm_s: args
                .get("vy_mm_s")
                .and_then(Value::as_f64)
                .ok_or("missing vy_mm_s")?,
            wz_deg_s: args
                .get("wz_deg_s")
                .and_then(Value::as_f64)
                .ok_or("missing wz_deg_s")?,
            ttl_ms: args.get("ttl_ms").and_then(Value::as_u64).unwrap_or(250) as u32,
        }),
        "set_gripper" => Ok(ControlCommand::SetGripper {
            side: parse_side(args)?,
            width_mm: args
                .get("width_mm")
                .and_then(Value::as_f64)
                .ok_or("missing width_mm")?,
            speed_mm_s: args
                .get("speed_mm_s")
                .and_then(Value::as_f64)
                .unwrap_or(20.0),
        }),
        "grip_until_force" => Ok(ControlCommand::GripUntilForce {
            side: parse_side(args)?,
            force_n: args
                .get("force_n")
                .and_then(Value::as_f64)
                .ok_or("missing force_n")?,
            speed_mm_s: args
                .get("speed_mm_s")
                .and_then(Value::as_f64)
                .unwrap_or(20.0),
        }),
        "look_at" => {
            let speed = args
                .get("speed_deg_s")
                .and_then(Value::as_f64)
                .unwrap_or(60.0);
            if let (Some(x), Some(y), Some(z)) = (
                args.get("x_mm").and_then(Value::as_f64),
                args.get("y_mm").and_then(Value::as_f64),
                args.get("z_mm").and_then(Value::as_f64),
            ) {
                Ok(ControlCommand::LookAtPoint {
                    x_mm: x,
                    y_mm: y,
                    z_mm: z,
                    speed_deg_s: speed,
                })
            } else {
                let yaw = args
                    .get("yaw_deg")
                    .and_then(Value::as_f64)
                    .ok_or("look_at requires yaw_deg/pitch_deg or x_mm/y_mm/z_mm")?;
                let pitch = args
                    .get("pitch_deg")
                    .and_then(Value::as_f64)
                    .ok_or("look_at requires pitch_deg")?;
                Ok(ControlCommand::LookAt {
                    yaw_deg: yaw,
                    pitch_deg: pitch,
                    speed_deg_s: speed,
                })
            }
        }
        "set_face" => {
            let raw = args
                .get("expression")
                .and_then(Value::as_str)
                .ok_or("missing expression")?;
            let expr = FaceExpr::parse(raw).ok_or_else(|| format!("unknown expression '{raw}'"))?;
            Ok(ControlCommand::SetFace { expr })
        }
        "track_target" => {
            if args.get("clear").and_then(Value::as_bool) == Some(true) {
                Ok(ControlCommand::TrackTarget { target: None })
            } else {
                let u = args.get("u").and_then(Value::as_f64).ok_or("missing u")?;
                let v = args.get("v").and_then(Value::as_f64).ok_or("missing v")?;
                let w = args.get("w").and_then(Value::as_f64).unwrap_or(0.1);
                let h = args.get("h").and_then(Value::as_f64).unwrap_or(0.1);
                Ok(ControlCommand::TrackTarget {
                    target: Some(TargetBox { u, v, w, h }),
                })
            }
        }
        other => Err(format!("unknown tool '{other}'")),
    }
}

fn reply_ok(id: Value, result: Value) -> Value {
    json!({"jsonrpc": "2.0", "id": id, "result": result})
}

fn extract_clamped_limits(
    cmd: &ControlCommand,
    snap: &RobotSnapshot,
) -> (Option<f64>, Option<f64>) {
    match cmd {
        ControlCommand::MoveArmPose { speed_deg_s, .. }
        | ControlCommand::MoveArmJoints { speed_deg_s, .. }
        | ControlCommand::NudgeTcp { speed_deg_s, .. } => {
            (Some(speed_deg_s.clamp(5.0, 60.0)), None)
        }
        ControlCommand::LookAt { speed_deg_s, .. }
        | ControlCommand::LookAtPoint { speed_deg_s, .. } => {
            (Some(speed_deg_s.clamp(5.0, 90.0)), None)
        }
        ControlCommand::DriveBase {
            vx_mm_s, vy_mm_s, ..
        } => {
            let norm = (vx_mm_s * vx_mm_s + vy_mm_s * vy_mm_s).sqrt().min(150.0);
            (Some((norm * 100.0).round() / 100.0), None)
        }
        ControlCommand::SetGripper { speed_mm_s, .. } => (Some(speed_mm_s.clamp(2.0, 40.0)), None),
        ControlCommand::GripUntilForce {
            side,
            force_n,
            speed_mm_s,
        } => {
            let g = match side {
                Side::Left => &snap.left_gripper,
                Side::Right => &snap.right_gripper,
            };
            let cap = match g.kit {
                FingertipKit::FinRay => 8.0,
                FingertipKit::Hard => 15.0,
            };
            (
                Some(speed_mm_s.clamp(2.0, 40.0)),
                Some(force_n.clamp(0.5, cap)),
            )
        }
        _ => (None, None),
    }
}

fn port_signature(snap: &RobotSnapshot) -> String {
    snap.ports
        .iter()
        .map(|p| {
            format!(
                "{}:{}:{}",
                p.port,
                p.state,
                p.module_key.as_deref().unwrap_or("-")
            )
        })
        .collect::<Vec<_>>()
        .join("|")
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
    use rwc_core::{
        Controller, PilotRuntime, SafetyLimits, SafetyStateName, SimTransport, Transport,
        TransportError,
    };
    use rwc_proto::Frame;
    use std::io::Cursor;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;

    fn make_runtime() -> PilotRuntime {
        let ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        PilotRuntime::spawn(ctrl).unwrap()
    }

    #[test]
    fn mcp_lists_all_14_tools_and_enforces_read_only_and_rate_limit() {
        let rt = make_runtime();
        let h = rt.handle();
        h.call(ControlCommand::Arm);

        let mut srv = McpServer::new(
            h.clone(),
            McpConfig {
                read_only: false,
                max_request_bytes: MAX_REQUEST_BYTES,
                burst_capacity: 4.0,
                refill_per_sec: 0.0,
                ..McpConfig::default()
            },
        );
        let init = srv.handle_raw_line(r#"{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}"#);
        assert_eq!(init[0]["result"]["protocolVersion"], "2025-06-18");
        assert!(srv
            .handle_raw_line(r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#)
            .is_empty());

        let list = srv.handle_raw_line(r#"{"jsonrpc":"2.0","id":2,"method":"tools/list"}"#);
        let names: Vec<&str> = list[0]["result"]["tools"]
            .as_array()
            .unwrap()
            .iter()
            .map(|t| t["name"].as_str().unwrap())
            .collect();
        assert_eq!(names.len(), 14, "expected 14 MCP tools, got {names:?}");
        for expected in [
            "get_state",
            "list_ports",
            "get_scene_objects",
            "move_arm",
            "nudge_tcp",
            "drive_base",
            "set_gripper",
            "grip_until_force",
            "look_at",
            "set_face",
            "track_target",
            "reset_scene",
            "stop_all",
            "resume",
        ] {
            assert!(names.contains(&expected), "missing tool {expected}");
        }

        // Exhaust 4-token bucket with get_state, list_ports, get_scene_objects, reset_scene.
        let r1 = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_state"}}"#,
        );
        assert_eq!(r1[0]["result"]["isError"], false);
        let r2 = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"list_ports"}}"#,
        );
        assert_eq!(r2[0]["result"]["isError"], false);
        let r_scene = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":41,"method":"tools/call","params":{"name":"get_scene_objects"}}"#,
        );
        assert_eq!(r_scene[0]["result"]["isError"], false);
        let scene_json: Value =
            serde_json::from_str(r_scene[0]["result"]["content"][0]["text"].as_str().unwrap())
                .unwrap();
        assert_eq!(scene_json["bin"]["id"], "bin_a");
        assert_eq!(scene_json["total_blocks"], 3);
        let blocks = scene_json["blocks"].as_array().unwrap();
        assert_eq!(blocks.len(), 3);
        for blk in blocks {
            let cb = &blk["camera_box"];
            let u = cb["u"].as_f64().unwrap();
            let v = cb["v"].as_f64().unwrap();
            let w = cb["w"].as_f64().unwrap();
            let bh = cb["h"].as_f64().unwrap();
            assert!((0.0..=1.0).contains(&u) && (0.0..=1.0).contains(&v));
            assert!(w > 0.0 && w <= 1.0 && bh > 0.0 && bh <= 1.0);
        }
        let r_reset = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":42,"method":"tools/call","params":{"name":"reset_scene"}}"#,
        );
        assert_eq!(r_reset[0]["result"]["isError"], false);

        // 5th call hits rate limit.
        let r3 = srv.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"get_state"}}"#,
        );
        assert_eq!(r3[0]["result"]["isError"], true);

        // stop_all MUST bypass exhausted rate limit!
        let stop = srv.handle_raw_line(r#"{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"stop_all","params":{}}}"#);
        assert_eq!(stop[0]["result"]["isError"], false);
        std::thread::sleep(std::time::Duration::from_millis(20));
        assert_eq!(h.snapshot().safety_state, SafetyStateName::EStopped);

        // Read-only server exposes only 4 safe tools, allows get_scene_objects & stop_all,
        // and blocks mutating tools including drive_base and reset_scene.
        let mut ro = McpServer::new(
            h.clone(),
            McpConfig {
                read_only: true,
                ..McpConfig::default()
            },
        );
        let ro_list = ro.handle_raw_line(r#"{"jsonrpc":"2.0","id":61,"method":"tools/list"}"#);
        let ro_names: Vec<&str> = ro_list[0]["result"]["tools"]
            .as_array()
            .unwrap()
            .iter()
            .map(|t| t["name"].as_str().unwrap())
            .collect();
        assert_eq!(
            ro_names,
            vec!["get_state", "list_ports", "get_scene_objects", "stop_all"]
        );
        let ro_scene = ro.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":62,"method":"tools/call","params":{"name":"get_scene_objects"}}"#,
        );
        assert_eq!(ro_scene[0]["result"]["isError"], false);
        let ro_reset = ro.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":63,"method":"tools/call","params":{"name":"reset_scene"}}"#,
        );
        assert_eq!(ro_reset[0]["result"]["isError"], true);
        let blocked = ro.handle_raw_line(r#"{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"drive_base","arguments":{"vx_mm_s":10,"vy_mm_s":0,"wz_deg_s":0}}}"#);
        assert_eq!(blocked[0]["result"]["isError"], true);
        let stop_ro = ro.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":8,"method":"tools/call","params":{"name":"stop_all"}}"#,
        );
        assert_eq!(stop_ro[0]["result"]["isError"], false);

        // Bounded line reader rejects oversized > 64 KiB requests cleanly.
        let mut big = " ".repeat(MAX_REQUEST_BYTES + 128);
        big.push('\n');
        big.push_str(r#"{"jsonrpc":"2.0","id":9,"method":"ping"}"#);
        big.push('\n');
        let mut out = Vec::new();
        ro.serve(Cursor::new(big.as_bytes()), &mut out).unwrap();
        let text = String::from_utf8(out).unwrap();
        let lines: Vec<Value> = text
            .lines()
            .map(|l| serde_json::from_str(l).unwrap())
            .collect();
        assert_eq!(lines.len(), 2);
        assert_eq!(lines[0]["error"]["code"], -32600);
        assert_eq!(lines[1]["id"], 9);
    }

    /// The simulator behind a line that the test can cut.
    struct CutLine {
        sim: SimTransport,
        cut: Arc<AtomicBool>,
    }

    impl CutLine {
        fn check(&self) -> Result<(), TransportError> {
            if self.cut.load(Ordering::SeqCst) {
                return Err(TransportError::Disconnected);
            }
            Ok(())
        }
    }

    impl Transport for CutLine {
        fn name(&self) -> &str {
            "cut-line"
        }

        fn is_simulation(&self) -> bool {
            false
        }

        fn send_frame(&mut self, frame: &Frame) -> Result<(), TransportError> {
            self.check()?;
            self.sim.send_frame(frame)
        }

        fn poll_frames(&mut self) -> Result<Vec<Frame>, TransportError> {
            self.check()?;
            self.sim.poll_frames()
        }

        fn step(&mut self, dt_s: f64) {
            self.sim.step(dt_s);
        }
    }

    #[test]
    fn a_lost_link_makes_every_moving_tool_and_stop_all_an_error() {
        let cut = Arc::new(AtomicBool::new(false));
        let line = CutLine {
            sim: SimTransport::new_full_h1a(),
            cut: Arc::clone(&cut),
        };
        let ctrl = Controller::new(Box::new(line), SafetyLimits::default(), 200);
        let rt = PilotRuntime::spawn(ctrl).unwrap();
        let h = rt.handle();
        assert!(h.call(ControlCommand::Arm).ok);
        let mut srv = McpServer::new(
            h.clone(),
            McpConfig {
                mode: PermissionMode::HardwareArmed,
                ..McpConfig::default()
            },
        );
        let mut call = |name: &str, args: Value| {
            let req = json!({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": name, "arguments": args}});
            let reply = srv.handle_raw_line(&req.to_string());
            let text = reply[0]["result"]["content"][0]["text"].as_str().unwrap();
            let body: Value = serde_json::from_str(text).unwrap();
            (reply[0]["result"]["isError"] == true, body)
        };
        let (failed, state) = call("get_state", json!({}));
        assert!(!failed && state["link_error"].is_null());
        let pose = json!({"side": "right", "pose": "ready"});
        assert!(!call("move_arm", pose.clone()).0);

        cut.store(true, Ordering::SeqCst);
        std::thread::sleep(std::time::Duration::from_millis(400));
        let (failed, state) = call("get_state", json!({}));
        assert!(!failed);
        assert_eq!(state["safety_state"], "fault");
        assert!(state["link_error"].is_string());
        assert_eq!(state["right_arm"]["feedback"], "stale");
        assert!(state["right_arm"]["tcp_mm"].is_null());
        for (name, args) in [
            ("move_arm", pose),
            ("resume", json!({"confirmed": true})),
            ("stop_all", json!({})),
        ] {
            let (failed, body) = call(name, args);
            assert!(failed && body["ok"] == false, "{name}: {body}");
            assert_eq!(body["code"], "E_LINK", "{name}: {body}");
        }
    }

    #[test]
    fn mcp_syncs_dynamic_tools_on_hotplug() {
        let rt = make_runtime();
        let h = rt.handle();
        let mut srv = McpServer::new(
            h.clone(),
            McpConfig {
                mode: PermissionMode::HardwareArmed,
                ..McpConfig::default()
            },
        );
        srv.handle_raw_line(r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#);
        // Swap both wrists to passive tool-g1 -> gripper tools disappear.
        h.call(ControlCommand::SimHotplug {
            port: 4,
            module_key: Some("tool-g1".to_owned()),
        });
        h.call(ControlCommand::SimHotplug {
            port: 5,
            module_key: Some("tool-g1".to_owned()),
        });
        std::thread::sleep(std::time::Duration::from_millis(30));
        assert!(srv.poll_tools_changed().is_some());
        let list = srv.handle_raw_line(r#"{"jsonrpc":"2.0","id":1,"method":"tools/list"}"#);
        let names: Vec<&str> = list[0]["result"]["tools"]
            .as_array()
            .unwrap()
            .iter()
            .map(|t| t["name"].as_str().unwrap())
            .collect();
        assert!(!names.contains(&"set_gripper"));
        assert!(!names.contains(&"grip_until_force"));
    }

    #[test]
    fn mcp_governance_enforces_modes_audit_log_and_secret_redaction() {
        use crate::governance::AuditEntry;
        use std::sync::Mutex;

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

        // 1. SimOnly on non-simulation transport blocks mutating tools; HardwareArmed allows them.
        let cut = Arc::new(AtomicBool::new(false));
        let line = CutLine {
            sim: SimTransport::new_full_h1a(),
            cut: Arc::clone(&cut),
        };
        let rt_hw = PilotRuntime::spawn(Controller::new(
            Box::new(line),
            SafetyLimits::default(),
            200,
        ))
        .unwrap();
        let h_hw = rt_hw.handle();
        assert!(h_hw.call(ControlCommand::Arm).ok);

        let sim_only_buf = Arc::new(Mutex::new(Vec::new()));
        let mut srv_sim_only = McpServer::new(h_hw.clone(), McpConfig::default())
            .with_audit_logger(AuditLogger::from_writer(Box::new(SharedBuf(Arc::clone(
                &sim_only_buf,
            )))));
        let denied = srv_sim_only.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"move_arm","arguments":{"side":"right","pose":"ready"}}}"#,
        );
        assert_eq!(denied[0]["result"]["isError"], true);
        let denied_body: Value =
            serde_json::from_str(denied[0]["result"]["content"][0]["text"].as_str().unwrap())
                .unwrap();
        assert_eq!(denied_body["code"], "E_PERMISSION");

        let mut srv_hw_armed = McpServer::new(
            h_hw.clone(),
            McpConfig {
                mode: PermissionMode::HardwareArmed,
                ..McpConfig::default()
            },
        );
        let allowed = srv_hw_armed.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"move_arm","arguments":{"side":"right","pose":"ready"}}}"#,
        );
        assert_eq!(allowed[0]["result"]["isError"], false);

        // 2. Audit log captures clamped FinRay force cap (8.0 N), stop_all estop flag, and scrubs secrets.
        let rt_sim = make_runtime();
        let h_sim = rt_sim.handle();
        assert!(h_sim.call(ControlCommand::Arm).ok);
        assert!(
            h_sim
                .call(ControlCommand::SetFingertipKit {
                    side: Side::Right,
                    kit: FingertipKit::FinRay,
                })
                .ok
        );
        std::thread::sleep(std::time::Duration::from_millis(30));
        let buf = Arc::new(Mutex::new(Vec::new()));
        let mut srv_sim = McpServer::new(
            h_sim.clone(),
            McpConfig {
                mode: PermissionMode::SimOnly,
                ..McpConfig::default()
            },
        )
        .with_audit_logger(AuditLogger::from_writer(Box::new(SharedBuf(Arc::clone(
            &buf,
        )))));
        let fake_sk = ["sk-", "auditTestSecret9876543210abcd"].concat();

        let grip_ok = srv_sim.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"grip_until_force","arguments":{"side":"right","force_n":6.0,"speed_mm_s":25.0}}}"#,
        );
        assert_eq!(grip_ok[0]["result"]["isError"], false);

        // Exceeding the 8.0 N FinRay cap is refused by SafetySupervisor while the audit entry logs the 8.0 N cap.
        let grip_over = srv_sim.handle_raw_line(
            r#"{"jsonrpc":"2.0","id":31,"method":"tools/call","params":{"name":"grip_until_force","arguments":{"side":"right","force_n":14.0,"speed_mm_s":25.0}}}"#,
        );
        assert_eq!(grip_over[0]["result"]["isError"], true);

        let stop_req = json!({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "stop_all", "arguments": {"reason": format!("operator Bearer {fake_sk}")}}
        });
        let stop_resp = srv_sim.handle_raw_line(&stop_req.to_string());
        let resp_text = stop_resp[0].to_string();
        assert!(!resp_text.contains(&fake_sk), "MCP reply leaked secret");

        let audit_text = String::from_utf8(buf.lock().unwrap().clone()).unwrap();
        assert!(!audit_text.contains(&fake_sk), "audit log leaked secret");
        let entries: Vec<AuditEntry> = audit_text
            .lines()
            .map(|l| serde_json::from_str(l).unwrap())
            .collect();
        assert_eq!(entries.len(), 3);
        assert_eq!(entries[0].tool, "grip_until_force");
        assert!(entries[0].allowed);
        assert_eq!(entries[0].clamped_force_n, Some(6.0));
        assert_eq!(entries[0].clamped_speed, Some(25.0));
        assert_eq!(entries[1].tool, "grip_until_force");
        assert!(!entries[1].allowed);
        assert_eq!(entries[1].clamped_force_n, Some(8.0));
        assert_eq!(entries[2].tool, "stop_all");
        assert!(entries[2].estop);
    }
}
