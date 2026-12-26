//! L0 declarative point/line/surface MCP tool schemas and strict zero-panic JSON argument parsers.

use rwc_brain::ToolSpec;
use rwc_swarm_core::{
    CorridorDirection, CorridorKind, CorridorSpec, ExclusionBinding, ExclusionShape, ExclusionZone,
    NodeSelector, OverflowPolicy, SurfaceZone, TicketRole, TicketTarget, TrafficLayer, Vec2, Vec3,
};
use rwc_swarm_hal::{
    So101ExclusionAdapter, SO101_WORKSPACE_RADIUS_M, SO101_WORKSPACE_Z_MAX_M,
    SO101_WORKSPACE_Z_MIN_M,
};
use serde_json::{json, Value};

/// Maximum absolute coordinate (meters) accepted in L0 MCP payloads (aligns with L1 `MAX_SURFACE_COORD_M`).
pub const MAX_MCP_COORD_M: f32 = 10_000.0;

/// Canonical 6 declarative L0 swarm scheduling MCP tool names.
pub const SWARM_MCP_TOOL_NAMES: &[&str] = &[
    "swarm_set_surface_quota",
    "swarm_define_corridor",
    "swarm_grant_ticket",
    "swarm_set_exclusion_zone",
    "get_swarm_state",
    "stop_all",
];

/// Build the L0 swarm MCP tool catalog.
///
/// Under `read_only = true`, only inspection (`get_swarm_state`) and lock-free E-STOP
/// (`stop_all`) are advertised.
pub fn swarm_tool_schemas(read_only: bool) -> Vec<ToolSpec> {
    let mut tools = vec![
        ToolSpec {
            name: "get_swarm_state".to_owned(),
            description: "Read-only paginated view of swarm scheduling state (summary, surfaces, corridors, tickets, obstacles, nodes). Strictly bounded to <= 32 KiB per response; pass cursor from next_cursor to paginate.".to_owned(),
            input_schema: json!({
                "type": "object",
                "properties": {
                    "view": {
                        "type": "string",
                        "enum": ["summary", "surfaces", "corridors", "tickets", "obstacles", "nodes"],
                        "default": "summary"
                    },
                    "cursor": {
                        "description": "Opaque pagination cursor returned by a previous get_swarm_state call (string or non-negative integer)."
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 64,
                        "default": 32
                    }
                },
                "additionalProperties": false
            }),
            read_only: true,
            urgent: false,
        },
        ToolSpec {
            name: "stop_all".to_owned(),
            description: "Lock-free immediate gateway emergency stop: latches AtomicBool ESTOP, halts scheduling, and broadcasts ESTOP. Unconditionally bypasses PermissionMode::ReadOnly and rate limit. AI cannot reset ESTOP; disconnected nodes rely on onboard watchdogs.".to_owned(),
            input_schema: json!({
                "type": "object",
                "properties": {
                    "reason": { "type": "string", "description": "Optional E-STOP reason" }
                },
                "additionalProperties": false
            }),
            read_only: true,
            urgent: true,
        },
    ];

    if read_only {
        return tools;
    }

    tools.push(ToolSpec {
        name: "swarm_set_surface_quota".to_owned(),
        description: "Surface scheduling primitive: define altitude-separated traffic layers (Delta z >= r_z_cal) and zone quotas with staging_reserve buffer and deterministic park/redistribute overflow.".to_owned(),
        input_schema: json!({
            "type": "object",
            "required": ["layers", "zones"],
            "properties": {
                "layers": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "required": ["layer_id", "z_m"],
                        "properties": {
                            "layer_id": { "type": "integer", "minimum": 0, "maximum": 65535 },
                            "z_m": { "type": "number" },
                            "heading_rad": { "type": "number", "default": 0.0 }
                        }
                    }
                },
                "zones": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "required": ["zone_id", "layer_id", "polygon_2d", "target_quota", "max_capacity"],
                        "properties": {
                            "zone_id": { "type": "integer", "minimum": 0, "maximum": 65535 },
                            "layer_id": { "type": "integer", "minimum": 0, "maximum": 65535 },
                            "polygon_2d": {
                                "type": "array",
                                "minItems": 3,
                                "items": {
                                    "description": "[x, y] or {x, y} vertex in meters"
                                }
                            },
                            "target_quota": { "type": "integer", "minimum": 0, "maximum": 65535 },
                            "max_capacity": { "type": "integer", "minimum": 0, "maximum": 65535 },
                            "staging_reserve": { "type": "integer", "minimum": 0, "maximum": 65535 },
                            "priority": { "type": "integer", "minimum": 0, "maximum": 255, "default": 1 },
                            "overflow": { "type": "string", "enum": ["park", "redistribute"], "default": "park" },
                            "is_park_zone": { "type": "boolean", "default": false },
                            "allow_bidirectional_exchange": { "type": "boolean", "default": true }
                        }
                    }
                }
            },
            "additionalProperties": false
        }),
        read_only: false,
        urgent: false,
    });

    tools.push(ToolSpec {
        name: "swarm_define_corridor".to_owned(),
        description: "Line scheduling primitive: define a one-way transit corridor, single-file narrow gate (50 Hz 1D-CBF following), strict one-way vertical elevator shaft, or sanitized shared flow.".to_owned(),
        input_schema: json!({
            "type": "object",
            "required": ["corridor_id", "kind", "waypoints_xyz", "width_m", "max_speed_m_s"],
            "properties": {
                "corridor_id": { "type": "integer", "minimum": 0, "maximum": 65535 },
                "kind": {
                    "type": "string",
                    "enum": ["transit_1d", "narrow_gate", "vertical_shaft", "shared_flow"]
                },
                "waypoints_xyz": {
                    "type": "array",
                    "minItems": 2,
                    "items": { "description": "[x, y, z] or {x, y, z} waypoint in meters" }
                },
                "width_m": { "type": "number", "exclusiveMinimum": 0 },
                "direction": {
                    "type": "string",
                    "enum": ["forward", "reverse", "alternating_one_way"],
                    "default": "forward"
                },
                "max_speed_m_s": { "type": "number", "exclusiveMinimum": 0 },
                "handoff_station_id": { "type": "integer", "minimum": 0, "maximum": 65535 },
                "alternating_batch_limit": { "type": "integer", "minimum": 1, "maximum": 65535, "default": 3 }
            },
            "additionalProperties": false
        }),
        read_only: false,
        urgent: false,
    });

    tools.push(ToolSpec {
        name: "swarm_grant_ticket".to_owned(),
        description: "Point scheduling primitive: grant an exclusive logical mission ticket (decoupled from physical StaticObstacleLock) with cross-resource deadlock detection (returns E_INFEASIBLE_DEADLOCK on unbuffered saturation cycles).".to_owned(),
        input_schema: json!({
            "type": "object",
            "required": ["priority", "role", "node_selector", "target_xyz_or_station"],
            "properties": {
                "ticket_id": { "description": "Optional client correlation ticket tag (string or integer)" },
                "priority": { "type": "integer", "minimum": 0, "maximum": 3 },
                "role": {
                    "type": "string",
                    "enum": ["payload", "precision_sensor", "arm_handoff"],
                    "description": "Mission role ('rtb_charge' is reserved exclusively for L3 low-battery protection and forbidden via MCP)"
                },
                "node_selector": {
                    "description": "\"auto_nearest\", integer node_id, or {\"node_id\": u16}"
                },
                "target_xyz_or_station": {
                    "description": "[x,y,z] position, {station_id, xyz}, or {from_zone, to_zone, via_corridor?, station_id?, target_xyz?}"
                },
                "ttl_ms": { "type": "integer", "minimum": 0, "default": 0 }
            },
            "additionalProperties": false
        }),
        read_only: false,
        urgent: false,
    });

    tools.push(ToolSpec {
        name: "swarm_set_exclusion_zone".to_owned(),
        description: "Register or update a hard spatial exclusion zone (static box/cylinder/capsule or Phase S0.1 conservative SO-101 workspace cylinder r=0.42m, z in [0, 0.50m]).".to_owned(),
        input_schema: json!({
            "type": "object",
            "required": ["zone_id"],
            "properties": {
                "zone_id": { "type": "string", "minLength": 1 },
                "shape": { "type": "string", "enum": ["box", "capsule", "cylinder"] },
                "binding": {
                    "type": "string",
                    "enum": ["static", "so101_workspace_cyl"],
                    "default": "static",
                    "description": "'so101_swept_fk' is reserved for Phase S0.2 and unconditionally rejected in S0.1"
                },
                "min_xyz": { "description": "Box minimum corner [x, y, z] (m)" },
                "max_xyz": { "description": "Box maximum corner [x, y, z] (m)" },
                "center_x": { "type": "number" },
                "center_y": { "type": "number" },
                "base_x": { "type": "number" },
                "base_y": { "type": "number" },
                "z_min": { "type": "number" },
                "z_max": { "type": "number" },
                "p0_xyz": { "description": "Capsule start [x, y, z] (m)" },
                "p1_xyz": { "description": "Capsule end [x, y, z] (m)" },
                "radius_m": { "type": "number", "exclusiveMinimum": 0 },
                "ttl_ms": { "type": "integer", "minimum": 0, "default": 0 }
            },
            "additionalProperties": false
        }),
        read_only: false,
        urgent: false,
    });

    tools
}

/// Supported paginated read-only views for `get_swarm_state`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SwarmStateView {
    Summary,
    Surfaces,
    Corridors,
    Tickets,
    Obstacles,
    Nodes,
}

impl SwarmStateView {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Summary => "summary",
            Self::Surfaces => "surfaces",
            Self::Corridors => "corridors",
            Self::Tickets => "tickets",
            Self::Obstacles => "obstacles",
            Self::Nodes => "nodes",
        }
    }

    pub fn parse(raw: &str) -> Option<Self> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "summary" => Some(Self::Summary),
            "surfaces" => Some(Self::Surfaces),
            "corridors" => Some(Self::Corridors),
            "tickets" => Some(Self::Tickets),
            "obstacles" => Some(Self::Obstacles),
            "nodes" => Some(Self::Nodes),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StateQuery {
    pub view: SwarmStateView,
    pub offset: usize,
    pub limit: usize,
}

#[derive(Debug, Clone, PartialEq)]
pub struct ParsedGrantTicket {
    pub client_ticket_ref: Option<String>,
    pub selector: NodeSelector,
    pub priority: u8,
    pub role: TicketRole,
    pub target: TicketTarget,
    pub ttl_ms: u32,
}

#[derive(Debug, Clone, PartialEq)]
pub enum ParsedExclusionZone {
    So101Cylinder { adapter: So101ExclusionAdapter },
    Generic(ExclusionZone),
}

fn require_finite_f32(val: &Value, field: &str) -> Result<f32, String> {
    let n = val
        .as_f64()
        .ok_or_else(|| format!("'{field}' must be a finite number"))?;
    if !n.is_finite() {
        return Err(format!("'{field}' must be finite"));
    }
    let f = n as f32;
    if !f.is_finite() {
        return Err(format!("'{field}' overflows f32 range"));
    }
    Ok(f)
}

fn require_bounded_coord_f32(val: &Value, field: &str) -> Result<f32, String> {
    let f = require_finite_f32(val, field)?;
    if f.abs() > MAX_MCP_COORD_M {
        return Err(format!(
            "'{field}' magnitude {f} exceeds allowed bound +/-{MAX_MCP_COORD_M} m"
        ));
    }
    Ok(f)
}

fn optional_bounded_coord_f32(obj: &Value, field: &str, default: f32) -> Result<f32, String> {
    match obj.get(field) {
        None | Some(Value::Null) => Ok(default),
        Some(v) => require_bounded_coord_f32(v, field),
    }
}

fn optional_finite_f32(obj: &Value, field: &str, default: f32) -> Result<f32, String> {
    match obj.get(field) {
        None | Some(Value::Null) => Ok(default),
        Some(v) => require_finite_f32(v, field),
    }
}

fn require_u16(obj: &Value, field: &str) -> Result<u16, String> {
    let raw = obj
        .get(field)
        .and_then(Value::as_u64)
        .ok_or_else(|| format!("missing or invalid integer '{field}'"))?;
    u16::try_from(raw).map_err(|_| format!("'{field}' must be in 0..=65535"))
}

fn optional_u16(obj: &Value, field: &str) -> Result<Option<u16>, String> {
    match obj.get(field) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => {
            let raw = v
                .as_u64()
                .ok_or_else(|| format!("'{field}' must be a non-negative integer"))?;
            u16::try_from(raw)
                .map(Some)
                .map_err(|_| format!("'{field}' must be in 0..=65535"))
        }
    }
}

fn optional_u32(obj: &Value, field: &str, default: u32) -> Result<u32, String> {
    match obj.get(field) {
        None | Some(Value::Null) => Ok(default),
        Some(v) => {
            let raw = v
                .as_u64()
                .ok_or_else(|| format!("'{field}' must be a non-negative integer"))?;
            u32::try_from(raw).map_err(|_| format!("'{field}' exceeds u32 range"))
        }
    }
}

fn parse_vec2(val: &Value, field: &str) -> Result<Vec2, String> {
    if let Some(arr) = val.as_array() {
        if arr.len() != 2 {
            return Err(format!("'{field}' must be [x, y]"));
        }
        let x = require_bounded_coord_f32(&arr[0], field)?;
        let y = require_bounded_coord_f32(&arr[1], field)?;
        return Ok(Vec2::new(x, y));
    }
    if val.is_object() {
        let x_val = val
            .get("x")
            .ok_or_else(|| format!("'{field}' object missing 'x'"))?;
        let y_val = val
            .get("y")
            .ok_or_else(|| format!("'{field}' object missing 'y'"))?;
        let x = require_bounded_coord_f32(x_val, field)?;
        let y = require_bounded_coord_f32(y_val, field)?;
        return Ok(Vec2::new(x, y));
    }
    Err(format!("'{field}' must be [x, y] or {{x, y}}"))
}

fn parse_vec3(val: &Value, field: &str) -> Result<Vec3, String> {
    if let Some(arr) = val.as_array() {
        if arr.len() != 3 {
            return Err(format!("'{field}' must be [x, y, z]"));
        }
        let x = require_bounded_coord_f32(&arr[0], field)?;
        let y = require_bounded_coord_f32(&arr[1], field)?;
        let z = require_bounded_coord_f32(&arr[2], field)?;
        return Ok(Vec3::new(x, y, z));
    }
    if val.is_object() {
        let x_val = val
            .get("x")
            .ok_or_else(|| format!("'{field}' object missing 'x'"))?;
        let y_val = val
            .get("y")
            .ok_or_else(|| format!("'{field}' object missing 'y'"))?;
        let z_val = val
            .get("z")
            .ok_or_else(|| format!("'{field}' object missing 'z'"))?;
        let x = require_bounded_coord_f32(x_val, field)?;
        let y = require_bounded_coord_f32(y_val, field)?;
        let z = require_bounded_coord_f32(z_val, field)?;
        return Ok(Vec3::new(x, y, z));
    }
    Err(format!("'{field}' must be [x, y, z] or {{x, y, z}}"))
}

pub fn parse_state_query_args(args: &Value) -> Result<StateQuery, String> {
    let view = match args.get("view") {
        None | Some(Value::Null) => SwarmStateView::Summary,
        Some(v) => {
            let raw = v.as_str().ok_or("'view' must be a string")?;
            SwarmStateView::parse(raw).ok_or_else(|| {
                format!(
                    "unknown view '{raw}'; expected summary|surfaces|corridors|tickets|obstacles|nodes"
                )
            })?
        }
    };

    let offset = match args.get("cursor") {
        None | Some(Value::Null) => 0usize,
        Some(Value::String(s)) => {
            if s.trim().is_empty() {
                0usize
            } else {
                s.trim()
                    .parse::<usize>()
                    .map_err(|_| format!("invalid cursor '{s}'; expected non-negative integer"))?
            }
        }
        Some(v) => {
            let n = v
                .as_u64()
                .ok_or("'cursor' must be a non-negative integer or numeric string")?;
            usize::try_from(n).map_err(|_| "'cursor' exceeds usize range")?
        }
    };

    let limit = match args.get("limit") {
        None | Some(Value::Null) => 32usize,
        Some(v) => {
            let n = v
                .as_u64()
                .ok_or("'limit' must be a positive integer in 1..=64")?;
            if !(1..=64).contains(&n) {
                return Err("'limit' must be in 1..=64".to_owned());
            }
            n as usize
        }
    };

    Ok(StateQuery {
        view,
        offset,
        limit,
    })
}

pub fn parse_surface_quota_args(
    args: &Value,
) -> Result<(Vec<TrafficLayer>, Vec<SurfaceZone>), String> {
    let layers_arr = args
        .get("layers")
        .and_then(Value::as_array)
        .ok_or("missing 'layers' array")?;
    if layers_arr.is_empty() {
        return Err("'layers' must contain at least one traffic layer".to_owned());
    }

    let mut layers = Vec::with_capacity(layers_arr.len());
    for (i, item) in layers_arr.iter().enumerate() {
        let layer_id = require_u16(item, "layer_id").map_err(|e| format!("layers[{i}]: {e}"))?;
        let z_val = item
            .get("z_m")
            .ok_or_else(|| format!("layers[{i}]: missing 'z_m'"))?;
        let z_m =
            require_bounded_coord_f32(z_val, "z_m").map_err(|e| format!("layers[{i}]: {e}"))?;
        let heading_rad = optional_finite_f32(item, "heading_rad", 0.0)
            .map_err(|e| format!("layers[{i}]: {e}"))?;
        layers.push(TrafficLayer {
            layer_id,
            z_m,
            heading_rad,
        });
    }

    let zones_arr = args
        .get("zones")
        .and_then(Value::as_array)
        .ok_or("missing 'zones' array")?;
    if zones_arr.is_empty() {
        return Err("'zones' must contain at least one surface zone".to_owned());
    }

    let mut zones = Vec::with_capacity(zones_arr.len());
    for (i, item) in zones_arr.iter().enumerate() {
        let zone_id = require_u16(item, "zone_id").map_err(|e| format!("zones[{i}]: {e}"))?;
        let layer_id = require_u16(item, "layer_id").map_err(|e| format!("zones[{i}]: {e}"))?;
        let poly_arr = item
            .get("polygon_2d")
            .and_then(Value::as_array)
            .ok_or_else(|| format!("zones[{i}]: missing 'polygon_2d' array"))?;
        if poly_arr.len() < 3 {
            return Err(format!(
                "zones[{i}]: 'polygon_2d' requires at least 3 vertices"
            ));
        }
        let mut polygon_2d = Vec::with_capacity(poly_arr.len());
        for (vi, v) in poly_arr.iter().enumerate() {
            let pt = parse_vec2(v, "polygon_2d")
                .map_err(|e| format!("zones[{i}].polygon_2d[{vi}]: {e}"))?;
            polygon_2d.push(pt);
        }

        let target_quota =
            require_u16(item, "target_quota").map_err(|e| format!("zones[{i}]: {e}"))?;
        let max_capacity =
            require_u16(item, "max_capacity").map_err(|e| format!("zones[{i}]: {e}"))?;
        let is_park_zone = item
            .get("is_park_zone")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let allow_bidirectional_exchange = item
            .get("allow_bidirectional_exchange")
            .and_then(Value::as_bool)
            .unwrap_or(!is_park_zone);
        // Per v2 plan: bidirectional working zones default to staging_reserve >= 1 when omitted.
        let staging_reserve =
            match optional_u16(item, "staging_reserve").map_err(|e| format!("zones[{i}]: {e}"))? {
                Some(explicit) => explicit,
                None => {
                    if !is_park_zone && allow_bidirectional_exchange && max_capacity > 1 {
                        1
                    } else {
                        0
                    }
                }
            };
        let priority = match item.get("priority") {
            None | Some(Value::Null) => 1u8,
            Some(v) => {
                let raw = v
                    .as_u64()
                    .ok_or_else(|| format!("zones[{i}]: 'priority' must be integer 0..=255"))?;
                u8::try_from(raw)
                    .map_err(|_| format!("zones[{i}]: 'priority' must be in 0..=255"))?
            }
        };
        let overflow = match item.get("overflow") {
            None | Some(Value::Null) => OverflowPolicy::Park,
            Some(v) => match v.as_str() {
                Some("park") => OverflowPolicy::Park,
                Some("redistribute") => OverflowPolicy::Redistribute,
                _ => {
                    return Err(format!(
                        "zones[{i}]: 'overflow' must be 'park' or 'redistribute'"
                    ));
                }
            },
        };

        zones.push(SurfaceZone {
            zone_id,
            layer_id,
            polygon_2d,
            target_quota,
            max_capacity,
            staging_reserve,
            priority,
            overflow,
            is_park_zone,
            allow_bidirectional_exchange,
        });
    }

    Ok((layers, zones))
}

pub fn parse_corridor_args(args: &Value) -> Result<CorridorSpec, String> {
    let corridor_id = require_u16(args, "corridor_id")?;
    let kind_str = args
        .get("kind")
        .and_then(Value::as_str)
        .ok_or("missing 'kind' string")?;
    let kind = match kind_str {
        "transit_1d" => CorridorKind::Transit1D,
        "narrow_gate" => CorridorKind::NarrowGate,
        "vertical_shaft" => CorridorKind::VerticalShaft,
        "shared_flow" => CorridorKind::SharedFlow,
        other => {
            return Err(format!(
                "unknown corridor kind '{other}'; expected transit_1d|narrow_gate|vertical_shaft|shared_flow"
            ));
        }
    };

    let wp_arr = args
        .get("waypoints_xyz")
        .and_then(Value::as_array)
        .ok_or("missing 'waypoints_xyz' array")?;
    if wp_arr.len() < 2 {
        return Err("'waypoints_xyz' requires at least 2 waypoints".to_owned());
    }
    let mut waypoints = Vec::with_capacity(wp_arr.len());
    for (i, w) in wp_arr.iter().enumerate() {
        let pt = parse_vec3(w, "waypoints_xyz").map_err(|e| format!("waypoints_xyz[{i}]: {e}"))?;
        waypoints.push(pt);
    }

    let width_val = args.get("width_m").ok_or("missing 'width_m'")?;
    let width_m = require_finite_f32(width_val, "width_m")?;
    if width_m <= 0.0 {
        return Err("'width_m' must be strictly positive".to_owned());
    }

    let max_speed_val = args.get("max_speed_m_s").ok_or("missing 'max_speed_m_s'")?;
    let max_speed_m_s = require_finite_f32(max_speed_val, "max_speed_m_s")?;
    if max_speed_m_s <= 0.0 {
        return Err("'max_speed_m_s' must be strictly positive".to_owned());
    }

    let direction = match args.get("direction") {
        None | Some(Value::Null) => CorridorDirection::Forward,
        Some(v) => match v.as_str() {
            Some("forward") => CorridorDirection::Forward,
            Some("reverse") => CorridorDirection::Reverse,
            Some("alternating_one_way") | Some("alternating") => {
                CorridorDirection::AlternatingOneWay
            }
            _ => {
                return Err(
                    "'direction' must be 'forward', 'reverse', or 'alternating_one_way'".to_owned(),
                );
            }
        },
    };

    let handoff_station_id = optional_u16(args, "handoff_station_id")?;
    let alternating_batch_limit = match optional_u16(args, "alternating_batch_limit")? {
        None => 3,
        Some(0) => return Err("'alternating_batch_limit' must be >= 1".to_owned()),
        Some(n) => n,
    };

    Ok(CorridorSpec {
        corridor_id,
        kind,
        waypoints,
        width_m,
        direction,
        max_speed_m_s,
        handoff_station_id,
        alternating_batch_limit,
    })
}

pub fn parse_grant_ticket_args(args: &Value) -> Result<ParsedGrantTicket, String> {
    let client_ticket_ref = match args.get("ticket_id") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) => Some(s.clone()),
        Some(Value::Number(n)) => Some(n.to_string()),
        _ => return Err("'ticket_id' must be a string or integer if provided".to_owned()),
    };

    let raw_prio = args
        .get("priority")
        .and_then(Value::as_u64)
        .ok_or("missing integer 'priority' (0..=3)")?;
    if raw_prio > 3 {
        return Err("'priority' must be in 0..=3".to_owned());
    }
    let priority = raw_prio as u8;

    let role_str = args
        .get("role")
        .and_then(Value::as_str)
        .ok_or("missing 'role' string")?;
    let role = match role_str {
        "payload" => TicketRole::Payload,
        "precision_sensor" => TicketRole::PrecisionSensor,
        "arm_handoff" => TicketRole::ArmHandoff,
        "rtb_charge" => {
            return Err(
                "role 'rtb_charge' is reserved exclusively for L3 supervisor low-battery protection and cannot be forged via MCP"
                    .to_owned(),
            );
        }
        other => {
            return Err(format!(
                "unknown ticket role '{other}'; expected payload|precision_sensor|arm_handoff"
            ));
        }
    };

    let sel_val = args.get("node_selector").ok_or("missing 'node_selector'")?;
    let selector = if let Some(s) = sel_val.as_str() {
        if s == "auto_nearest" {
            NodeSelector::AutoNearest
        } else {
            let parsed_id = s.parse::<u16>().map_err(|_| {
                format!("invalid node_selector '{s}'; expected 'auto_nearest' or node_id u16")
            })?;
            NodeSelector::Explicit(parsed_id)
        }
    } else if let Some(n) = sel_val.as_u64() {
        let nid = u16::try_from(n).map_err(|_| "node_selector integer exceeds u16 range")?;
        NodeSelector::Explicit(nid)
    } else if sel_val.is_object() {
        let nid = require_u16(sel_val, "node_id")?;
        NodeSelector::Explicit(nid)
    } else {
        return Err(
            "'node_selector' must be 'auto_nearest', integer node_id, or {node_id}".to_owned(),
        );
    };

    let tgt_val = args
        .get("target_xyz_or_station")
        .ok_or("missing 'target_xyz_or_station'")?;
    let target = parse_ticket_target(tgt_val)?;
    let ttl_ms = optional_u32(args, "ttl_ms", 0)?;

    Ok(ParsedGrantTicket {
        client_ticket_ref,
        selector,
        priority,
        role,
        target,
        ttl_ms,
    })
}

fn parse_ticket_target(val: &Value) -> Result<TicketTarget, String> {
    if val.is_array() {
        let pos = parse_vec3(val, "target_xyz_or_station")?;
        return Ok(TicketTarget::Position(pos));
    }
    if !val.is_object() {
        return Err(
            "'target_xyz_or_station' must be [x,y,z] or an object specifying position, station, or zone transfer"
                .to_owned(),
        );
    }

    // ZoneTransfer variant
    if val.get("from_zone").is_some() || val.get("to_zone").is_some() {
        let from_zone = require_u16(val, "from_zone")?;
        let to_zone = require_u16(val, "to_zone")?;
        let via_corridor = optional_u16(val, "via_corridor")?;
        let station_id = optional_u16(val, "station_id")?;
        let target_pos = if let Some(p) = val.get("target_xyz").or_else(|| val.get("xyz")) {
            parse_vec3(p, "target_xyz")?
        } else if val.get("x").is_some() {
            parse_vec3(val, "target_xyz_or_station")?
        } else {
            Vec3::ZERO
        };
        return Ok(TicketTarget::ZoneTransfer {
            from_zone,
            to_zone,
            via_corridor,
            station_id,
            target_pos,
        });
    }

    // Station variant
    if val.get("station_id").is_some() {
        let station_id = require_u16(val, "station_id")?;
        let pos = if let Some(p) = val
            .get("xyz")
            .or_else(|| val.get("position"))
            .or_else(|| val.get("pos"))
        {
            parse_vec3(p, "xyz")?
        } else if val.get("x").is_some() {
            parse_vec3(val, "target_xyz_or_station")?
        } else {
            return Err(
                "station target requires 'xyz' ([x, y, z]) or x/y/z coordinates".to_owned(),
            );
        };
        return Ok(TicketTarget::Station { station_id, pos });
    }

    // Position object `{x, y, z}` or `{xyz: [x, y, z]}`
    if let Some(p) = val.get("xyz") {
        return Ok(TicketTarget::Position(parse_vec3(p, "xyz")?));
    }
    Ok(TicketTarget::Position(parse_vec3(
        val,
        "target_xyz_or_station",
    )?))
}

pub fn parse_exclusion_zone_args(args: &Value, now_ms: u32) -> Result<ParsedExclusionZone, String> {
    let zone_id = args
        .get("zone_id")
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .ok_or("missing non-empty 'zone_id' string")?
        .to_owned();

    let binding_str = args
        .get("binding")
        .and_then(Value::as_str)
        .unwrap_or("static");
    let binding = match binding_str {
        "static" => ExclusionBinding::Static,
        "so101_workspace_cyl" => ExclusionBinding::So101WorkspaceCylinder,
        "so101_swept_fk" => ExclusionBinding::So101SweptFk,
        other => {
            return Err(format!(
                "unknown binding '{other}'; expected static|so101_workspace_cyl|so101_swept_fk"
            ));
        }
    };

    let ttl_ms = optional_u32(args, "ttl_ms", 0)?;

    // B02: Unconditionally reject unimplemented Phase S0.2 swept 6-DOF FK binding in Phase S0.1.
    if binding == ExclusionBinding::So101SweptFk {
        return Err(
            "binding 'so101_swept_fk' is not implemented in Phase S0.1 (SO-101 6-DOF FK swept capsules are reserved for Phase S0.2); use 'so101_workspace_cyl' conservative cylinder (r=0.42m, z in [0, 0.50m])"
                .to_owned(),
        );
    }

    if binding == ExclusionBinding::So101WorkspaceCylinder {
        if ttl_ms != 0 {
            return Err(
                "binding 'so101_workspace_cyl' is a permanent safety envelope and forbids non-zero 'ttl_ms'"
                    .to_owned(),
            );
        }
        if let Some(shape_v) = args.get("shape").and_then(Value::as_str) {
            if shape_v != "cylinder" {
                return Err(
                    "binding 'so101_workspace_cyl' requires shape 'cylinder' (or omit 'shape')"
                        .to_owned(),
                );
            }
        }
        let bx = if args.get("base_x").is_some() {
            optional_bounded_coord_f32(args, "base_x", 0.0)?
        } else {
            optional_bounded_coord_f32(args, "center_x", 0.0)?
        };
        let by = if args.get("base_y").is_some() {
            optional_bounded_coord_f32(args, "base_y", 0.0)?
        } else {
            optional_bounded_coord_f32(args, "center_y", 0.0)?
        };
        let mut adapter = So101ExclusionAdapter::new(zone_id, bx, by);
        let radius_m = optional_bounded_coord_f32(args, "radius_m", SO101_WORKSPACE_RADIUS_M)?;
        let z_min = optional_bounded_coord_f32(args, "z_min", SO101_WORKSPACE_Z_MIN_M)?;
        let z_max = optional_bounded_coord_f32(args, "z_max", SO101_WORKSPACE_Z_MAX_M)?;
        if radius_m <= 0.0 {
            return Err("'radius_m' must be strictly positive".to_owned());
        }
        if z_min > z_max {
            return Err("'z_min' must be <= 'z_max'".to_owned());
        }
        // Never shrink below conservative S0.1 SO-101 envelope if caller omits or specifies defaults;
        // enforce explicit safety floor for so101_workspace_cyl binding.
        adapter.radius_m = radius_m.max(SO101_WORKSPACE_RADIUS_M);
        adapter.z_min_m = z_min.min(SO101_WORKSPACE_Z_MIN_M);
        adapter.z_max_m = z_max.max(SO101_WORKSPACE_Z_MAX_M);
        let handoff = Vec3::new(bx + adapter.radius_m + 0.16, by, 0.0);
        if !handoff.is_finite()
            || handoff.x.abs() > MAX_MCP_COORD_M
            || handoff.y.abs() > MAX_MCP_COORD_M
            || handoff.z.abs() > MAX_MCP_COORD_M
        {
            return Err(format!(
                "derived SO-101 handoff_station_pos [{:.3}, {:.3}, {:.3}] exceeds allowed bound +/-{MAX_MCP_COORD_M} m",
                handoff.x, handoff.y, handoff.z
            ));
        }
        adapter.handoff_station_pos = handoff;
        return Ok(ParsedExclusionZone::So101Cylinder { adapter });
    }

    let shape_str = args
        .get("shape")
        .and_then(Value::as_str)
        .ok_or("missing 'shape' (expected box|capsule|cylinder)")?;
    let shape = match shape_str {
        "box" => {
            let min_v = args.get("min_xyz").ok_or("box shape requires 'min_xyz'")?;
            let max_v = args.get("max_xyz").ok_or("box shape requires 'max_xyz'")?;
            let min = parse_vec3(min_v, "min_xyz")?;
            let max = parse_vec3(max_v, "max_xyz")?;
            if min.x > max.x || min.y > max.y || min.z > max.z {
                return Err("box 'min_xyz' must be componentwise <= 'max_xyz'".to_owned());
            }
            ExclusionShape::Box { min, max }
        }
        "cylinder" => {
            let center_x = optional_bounded_coord_f32(args, "center_x", 0.0)?;
            let center_y = optional_bounded_coord_f32(args, "center_y", 0.0)?;
            let z_min = optional_bounded_coord_f32(args, "z_min", 0.0)?;
            let z_max = optional_bounded_coord_f32(args, "z_max", 0.50)?;
            let r_val = args
                .get("radius_m")
                .ok_or("cylinder shape requires 'radius_m'")?;
            let radius_m = require_bounded_coord_f32(r_val, "radius_m")?;
            if radius_m <= 0.0 {
                return Err("'radius_m' must be strictly positive".to_owned());
            }
            if z_min > z_max {
                return Err("'z_min' must be <= 'z_max'".to_owned());
            }
            ExclusionShape::Cylinder {
                center_x,
                center_y,
                z_min,
                z_max,
                radius_m,
            }
        }
        "capsule" => {
            let p0_v = args
                .get("p0_xyz")
                .ok_or("capsule shape requires 'p0_xyz'")?;
            let p1_v = args
                .get("p1_xyz")
                .ok_or("capsule shape requires 'p1_xyz'")?;
            let r_val = args
                .get("radius_m")
                .ok_or("capsule shape requires 'radius_m'")?;
            let p0 = parse_vec3(p0_v, "p0_xyz")?;
            let p1 = parse_vec3(p1_v, "p1_xyz")?;
            let radius_m = require_bounded_coord_f32(r_val, "radius_m")?;
            if radius_m <= 0.0 {
                return Err("'radius_m' must be strictly positive".to_owned());
            }
            ExclusionShape::Capsule { p0, p1, radius_m }
        }
        other => {
            return Err(format!(
                "unknown shape '{other}'; expected box|capsule|cylinder"
            ));
        }
    };

    Ok(ParsedExclusionZone::Generic(ExclusionZone {
        zone_id,
        shape,
        binding,
        created_at_ms: now_ms,
        ttl_ms,
        protected: false,
    }))
}
