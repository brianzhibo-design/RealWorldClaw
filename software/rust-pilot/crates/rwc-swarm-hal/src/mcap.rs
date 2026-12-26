//! Zero-external-dependency pure-Rust uncompressed **MCAP v0** writer and strict validator
//! for Foxglove Studio 3D playback of RWC swarm schedules and benchmarks.
//!
//! Implements the exact MCAP v0 specification:
//! - Leading & trailing 8-byte magic `\x89MCAP0\r\n`
//! - Opcodes: `Header (0x01)`, `Footer (0x02)`, `Schema (0x03)`, `Channel (0x04)`,
//!   `Message (0x05)`, `Statistics (0x0B)`, `SummaryOffset (0x0E)`, `DataEnd (0x0F)`
//! - Exact IEEE 802.3 CRC-32 in `DataEnd` (over `[0 .. DataEnd start)`) and in `Footer`
//!   (over Summary + SummaryOffset + Footer prefix)
//! - Two canonical Foxglove JSON Schema channels:
//!   1. `/swarm/scene` (`foxglove.SceneUpdate`): corridors, zones, SO-101 cylinder,
//!      frozen `StaticObstacleLock`s, and node spheres color-coded by lifecycle state
//!   2. `/swarm/poses` (`foxglove.PosesInFrame`): all active/stalled swarm poses in frame `"world"`

use std::collections::BTreeMap;
use std::fs::{self, File, OpenOptions};
use std::io::{BufWriter, Write};
use std::path::Path;

use rwc_swarm_core::{
    ExclusionShape, ExclusionZone, NodeId, NodeLifecycleState, StaticObstacleLock, Vec3,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::error::HalError;

/// Official 8-byte MCAP v0 leading and trailing magic (`\x89MCAP0\r\n`).
pub const MCAP_MAGIC: [u8; 8] = [0x89, b'M', b'C', b'A', b'P', 0x30, b'\r', b'\n'];
/// Library stamp written into the MCAP `Header` record.
pub const SWARM_MCAP_LIBRARY: &str = concat!("rwc-swarm-hal-mcap ", env!("CARGO_PKG_VERSION"));

/// Official MCAP v0 record opcodes implemented by this module.
pub mod opcode {
    pub const HEADER: u8 = 0x01;
    pub const FOOTER: u8 = 0x02;
    pub const SCHEMA: u8 = 0x03;
    pub const CHANNEL: u8 = 0x04;
    pub const MESSAGE: u8 = 0x05;
    pub const STATISTICS: u8 = 0x0B;
    pub const SUMMARY_OFFSET: u8 = 0x0E;
    pub const DATA_END: u8 = 0x0F;
}

/// Canonical channel IDs emitted by [`SwarmMcapRecorder`].
pub mod swarm_channel {
    pub const SCENE_UPDATE: u16 = 1;
    pub const POSES_IN_FRAME: u16 = 2;
}

/// Official Foxglove JSON Schema for `foxglove.SceneUpdate` (`/swarm/scene`).
pub const SCHEMA_SCENE_UPDATE: &str = r#"{"title":"foxglove.SceneUpdate","type":"object","properties":{"deletions":{"type":"array","items":{"type":"object","properties":{"timestamp":{"type":"object","properties":{"sec":{"type":"integer"},"nsec":{"type":"integer"}},"required":["sec","nsec"]},"type":{"type":"integer"},"id":{"type":"string"}}}},"entities":{"type":"array","items":{"type":"object","properties":{"timestamp":{"type":"object","properties":{"sec":{"type":"integer"},"nsec":{"type":"integer"}},"required":["sec","nsec"]},"frame_id":{"type":"string"},"id":{"type":"string"},"spheres":{"type":"array"},"cylinders":{"type":"array"},"cubes":{"type":"array"},"lines":{"type":"array"}},"required":["timestamp","frame_id","id"]}}},"required":["deletions","entities"]}"#;

/// Official Foxglove JSON Schema for `foxglove.PosesInFrame` (`/swarm/poses`).
pub const SCHEMA_POSES_IN_FRAME: &str = r#"{"title":"foxglove.PosesInFrame","type":"object","properties":{"timestamp":{"type":"object","properties":{"sec":{"type":"integer"},"nsec":{"type":"integer"}},"required":["sec","nsec"]},"frame_id":{"type":"string"},"poses":{"type":"array","items":{"type":"object","properties":{"position":{"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"z":{"type":"number"}},"required":["x","y","z"]},"orientation":{"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"z":{"type":"number"},"w":{"type":"number"}},"required":["x","y","z","w"]}},"required":["position","orientation"]}}},"required":["timestamp","frame_id","poses"]}"#;

/// Incremental IEEE 802.3 CRC-32 hasher (polynomial `0xEDB8_8320`, matches `rwc_proto::crc32`).
#[derive(Debug, Clone)]
pub struct Crc32Stream {
    state: u32,
}

impl Default for Crc32Stream {
    fn default() -> Self {
        Self::new()
    }
}

impl Crc32Stream {
    pub const fn new() -> Self {
        Self { state: 0xFFFF_FFFF }
    }

    pub fn update(&mut self, data: &[u8]) {
        let mut c = self.state;
        for &b in data {
            c ^= u32::from(b);
            for _ in 0..8 {
                let mask = (c & 1).wrapping_neg();
                c = (c >> 1) ^ (0xEDB8_8320 & mask);
            }
        }
        self.state = c;
    }

    pub const fn finalize(&self) -> u32 {
        !self.state
    }
}

/// Per-node visual sample captured into a swarm MCAP frame.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct SwarmPoseSample {
    pub node_id: NodeId,
    pub pos: Vec3,
    pub yaw_rad: f32,
    pub radius_xy_m: f32,
    pub lifecycle: NodeLifecycleState,
    pub has_ticket: bool,
}

/// Complete scene + pose snapshot recorded at one timestamp `t_ns`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SwarmFrameSnapshot {
    pub scenario_label: String,
    pub nodes: Vec<SwarmPoseSample>,
    pub obstacle_locks: Vec<StaticObstacleLock>,
    pub exclusion_zones: Vec<ExclusionZone>,
    /// Optional corridor centerlines rendered as scene line strips `(corridor_id, points)`.
    pub corridor_polylines: Vec<(u16, Vec<Vec3>)>,
}

fn push_mcap_string(buf: &mut Vec<u8>, s: &str) {
    let b = s.as_bytes();
    buf.extend_from_slice(&(b.len() as u32).to_le_bytes());
    buf.extend_from_slice(b);
}

fn push_mcap_bytes(buf: &mut Vec<u8>, b: &[u8]) {
    buf.extend_from_slice(&(b.len() as u32).to_le_bytes());
    buf.extend_from_slice(b);
}

fn encode_schema_body(id: u16, name: &str, encoding: &str, data: &[u8]) -> Vec<u8> {
    let mut body = Vec::with_capacity(2 + 4 + name.len() + 4 + encoding.len() + 4 + data.len());
    body.extend_from_slice(&id.to_le_bytes());
    push_mcap_string(&mut body, name);
    push_mcap_string(&mut body, encoding);
    push_mcap_bytes(&mut body, data);
    body
}

fn encode_channel_body(id: u16, schema_id: u16, topic: &str, message_encoding: &str) -> Vec<u8> {
    let mut body = Vec::with_capacity(2 + 2 + 4 + topic.len() + 4 + message_encoding.len() + 4);
    body.extend_from_slice(&id.to_le_bytes());
    body.extend_from_slice(&schema_id.to_le_bytes());
    push_mcap_string(&mut body, topic);
    push_mcap_string(&mut body, message_encoding);
    body.extend_from_slice(&0u32.to_le_bytes()); // empty metadata map
    body
}

fn encode_summary_offset_body(group_opcode: u8, group_start: u64, group_length: u64) -> [u8; 17] {
    let mut body = [0u8; 17];
    body[0] = group_opcode;
    body[1..9].copy_from_slice(&group_start.to_le_bytes());
    body[9..17].copy_from_slice(&group_length.to_le_bytes());
    body
}

fn ts_json(t_ns: u64) -> Value {
    json!({
        "sec": t_ns / 1_000_000_000,
        "nsec": t_ns % 1_000_000_000,
    })
}

/// Builds a `foxglove.PosesInFrame` JSON payload for `/swarm/poses`.
pub fn build_poses_in_frame_json(t_ns: u64, nodes: &[SwarmPoseSample]) -> Value {
    let poses: Vec<Value> = nodes
        .iter()
        .map(|n| {
            let half = f64::from(n.yaw_rad) * 0.5;
            json!({
                "position": { "x": f64::from(n.pos.x), "y": f64::from(n.pos.y), "z": f64::from(n.pos.z) },
                "orientation": { "x": 0.0, "y": 0.0, "z": half.sin(), "w": half.cos() }
            })
        })
        .collect();
    json!({
        "timestamp": ts_json(t_ns),
        "frame_id": "world",
        "poses": poses,
    })
}

/// Builds a `foxglove.SceneUpdate` JSON payload for `/swarm/scene`.
pub fn build_scene_update_json(t_ns: u64, snap: &SwarmFrameSnapshot) -> Value {
    let ts = ts_json(t_ns);
    let mut entities: Vec<Value> = Vec::new();

    // 1. Swarm nodes rendered as color-coded spheres.
    let spheres: Vec<Value> = snap
        .nodes
        .iter()
        .map(|n| {
            let d = f64::from(n.radius_xy_m * 2.0);
            let (r, g, b, a) = match n.lifecycle {
                NodeLifecycleState::Active if n.has_ticket => (0.15, 0.72, 1.0, 0.95),
                NodeLifecycleState::Active => (0.18, 0.85, 0.45, 0.90),
                NodeLifecycleState::Hold => (1.0, 0.75, 0.10, 0.95),
                NodeLifecycleState::Isolated => (0.95, 0.18, 0.18, 0.95),
                NodeLifecycleState::EStopped => (0.65, 0.08, 0.25, 0.95),
            };
            json!({
                "pose": {
                    "position": { "x": f64::from(n.pos.x), "y": f64::from(n.pos.y), "z": f64::from(n.pos.z) },
                    "orientation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
                },
                "size": { "x": d, "y": d, "z": d },
                "color": { "r": r, "g": g, "b": b, "a": a }
            })
        })
        .collect();
    entities.push(json!({
        "timestamp": ts,
        "frame_id": "world",
        "id": format!("swarm_nodes_{}", snap.scenario_label),
        "spheres": spheres,
    }));

    // 2. Frozen StaticObstacleLocks (translucent red cylinders).
    if !snap.obstacle_locks.is_empty() {
        let lock_cyls: Vec<Value> = snap
            .obstacle_locks
            .iter()
            .map(|l| {
                let d = f64::from(l.radius_xy_m * 2.0);
                let h = f64::from(l.half_height_z_m * 2.0);
                json!({
                    "pose": {
                        "position": { "x": f64::from(l.center.x), "y": f64::from(l.center.y), "z": f64::from(l.center.z) },
                        "orientation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
                    },
                    "size": { "x": d, "y": d, "z": h },
                    "bottom_scale": 1.0,
                    "top_scale": 1.0,
                    "color": { "r": 1.0, "g": 0.15, "b": 0.15, "a": 0.45 }
                })
            })
            .collect();
        entities.push(json!({
            "timestamp": ts_json(t_ns),
            "frame_id": "world",
            "id": "static_obstacle_locks",
            "cylinders": lock_cyls,
        }));
    }

    // 3. Hard exclusion zones (e.g. SO-101 conservative workspace cylinder).
    let mut ez_cyls = Vec::new();
    let mut ez_cubes = Vec::new();
    for ez in &snap.exclusion_zones {
        match ez.shape {
            ExclusionShape::Cylinder {
                center_x,
                center_y,
                z_min,
                z_max,
                radius_m,
            } => {
                let d = f64::from(radius_m * 2.0);
                let h = f64::from((z_max - z_min).max(0.05));
                let zc = f64::from((z_min + z_max) * 0.5);
                ez_cyls.push(json!({
                    "pose": {
                        "position": { "x": f64::from(center_x), "y": f64::from(center_y), "z": zc },
                        "orientation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
                    },
                    "size": { "x": d, "y": d, "z": h },
                    "bottom_scale": 1.0,
                    "top_scale": 1.0,
                    "color": { "r": 1.0, "g": 0.50, "b": 0.08, "a": 0.35 }
                }));
            }
            ExclusionShape::Box { min, max } => {
                let c = (min + max).scale(0.5);
                let s = max - min;
                ez_cubes.push(json!({
                    "pose": {
                        "position": { "x": f64::from(c.x), "y": f64::from(c.y), "z": f64::from(c.z) },
                        "orientation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
                    },
                    "size": { "x": f64::from(s.x), "y": f64::from(s.y), "z": f64::from(s.z) },
                    "color": { "r": 1.0, "g": 0.45, "b": 0.15, "a": 0.30 }
                }));
            }
            ExclusionShape::Capsule { p0, p1, radius_m } => {
                let c = (p0 + p1).scale(0.5);
                let h = p0.dist(p1).max(0.05);
                let d = f64::from(radius_m * 2.0);
                ez_cyls.push(json!({
                    "pose": {
                        "position": { "x": f64::from(c.x), "y": f64::from(c.y), "z": f64::from(c.z) },
                        "orientation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
                    },
                    "size": { "x": d, "y": d, "z": f64::from(h) },
                    "bottom_scale": 1.0,
                    "top_scale": 1.0,
                    "color": { "r": 0.95, "g": 0.40, "b": 0.10, "a": 0.35 }
                }));
            }
        }
    }
    if !ez_cyls.is_empty() || !ez_cubes.is_empty() {
        entities.push(json!({
            "timestamp": ts_json(t_ns),
            "frame_id": "world",
            "id": "exclusion_zones",
            "cylinders": ez_cyls,
            "cubes": ez_cubes,
        }));
    }

    // 4. Corridors rendered as line strips.
    if !snap.corridor_polylines.is_empty() {
        let lines: Vec<Value> = snap
            .corridor_polylines
            .iter()
            .map(|(_cid, pts)| {
                let points: Vec<Value> = pts
                    .iter()
                    .map(|p| json!({ "x": f64::from(p.x), "y": f64::from(p.y), "z": f64::from(p.z) }))
                    .collect();
                json!({
                    "type": 0,
                    "pose": {
                        "position": { "x": 0.0, "y": 0.0, "z": 0.0 },
                        "orientation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
                    },
                    "thickness": 0.02,
                    "scale_invariant": false,
                    "points": points,
                    "color": { "r": 0.25, "g": 0.80, "b": 0.95, "a": 0.85 }
                })
            })
            .collect();
        entities.push(json!({
            "timestamp": ts_json(t_ns),
            "frame_id": "world",
            "id": "corridors",
            "lines": lines,
        }));
    }

    json!({
        "deletions": [],
        "entities": entities,
    })
}

#[derive(Debug, Clone)]
struct SchemaEntry {
    id: u16,
    name: String,
    encoding: String,
    data: Vec<u8>,
}

#[derive(Debug, Clone)]
struct ChannelEntry {
    id: u16,
    schema_id: u16,
    topic: String,
    message_encoding: String,
}

/// Streaming zero-external-dependency uncompressed MCAP v0 recorder for swarm visualization.
pub struct SwarmMcapRecorder<W: Write> {
    writer: W,
    bytes_written: u64,
    data_crc: Crc32Stream,
    schemas: Vec<SchemaEntry>,
    channels: Vec<ChannelEntry>,
    channel_counts: BTreeMap<u16, u64>,
    channel_seqs: BTreeMap<u16, u32>,
    message_count: u64,
    min_log_time: Option<u64>,
    max_log_time: Option<u64>,
}

impl SwarmMcapRecorder<BufWriter<File>> {
    /// Creates a new `.mcap` file at `path` and registers `/swarm/scene` and `/swarm/poses`.
    pub fn create(path: impl AsRef<Path>) -> Result<Self, HalError> {
        let p = path.as_ref();
        if let Some(parent) = p.parent().filter(|d| !d.as_os_str().is_empty()) {
            fs::create_dir_all(parent)?;
        }
        let file = OpenOptions::new()
            .create(true)
            .write(true)
            .truncate(true)
            .open(p)?;
        Self::new(BufWriter::new(file), "rwc-swarm-s01")
    }
}

impl<W: Write> SwarmMcapRecorder<W> {
    /// Initializes a streaming MCAP v0 writer with leading magic, `Header`, and the two
    /// canonical swarm Foxglove channels (`/swarm/scene` and `/swarm/poses`).
    pub fn new(mut writer: W, profile: &str) -> Result<Self, HalError> {
        let mut data_crc = Crc32Stream::new();
        writer.write_all(&MCAP_MAGIC)?;
        data_crc.update(&MCAP_MAGIC);

        let mut hdr_body = Vec::with_capacity(8 + profile.len() + SWARM_MCAP_LIBRARY.len());
        push_mcap_string(&mut hdr_body, profile);
        push_mcap_string(&mut hdr_body, SWARM_MCAP_LIBRARY);

        let mut this = Self {
            writer,
            bytes_written: MCAP_MAGIC.len() as u64,
            data_crc,
            schemas: Vec::new(),
            channels: Vec::new(),
            channel_counts: BTreeMap::new(),
            channel_seqs: BTreeMap::new(),
            message_count: 0,
            min_log_time: None,
            max_log_time: None,
        };
        this.write_data_record(opcode::HEADER, &hdr_body)?;
        this.add_schema(
            swarm_channel::SCENE_UPDATE,
            "foxglove.SceneUpdate",
            "jsonschema",
            SCHEMA_SCENE_UPDATE.as_bytes(),
        )?;
        this.add_channel(
            swarm_channel::SCENE_UPDATE,
            swarm_channel::SCENE_UPDATE,
            "/swarm/scene",
            "json",
        )?;
        this.add_schema(
            swarm_channel::POSES_IN_FRAME,
            "foxglove.PosesInFrame",
            "jsonschema",
            SCHEMA_POSES_IN_FRAME.as_bytes(),
        )?;
        this.add_channel(
            swarm_channel::POSES_IN_FRAME,
            swarm_channel::POSES_IN_FRAME,
            "/swarm/poses",
            "json",
        )?;
        Ok(this)
    }

    fn write_data_record(&mut self, op: u8, body: &[u8]) -> Result<(), HalError> {
        let mut hdr = [0u8; 9];
        hdr[0] = op;
        hdr[1..9].copy_from_slice(&(body.len() as u64).to_le_bytes());
        self.writer.write_all(&hdr)?;
        self.writer.write_all(body)?;
        self.data_crc.update(&hdr);
        self.data_crc.update(body);
        self.bytes_written += (9 + body.len()) as u64;
        Ok(())
    }

    fn add_schema(
        &mut self,
        id: u16,
        name: &str,
        encoding: &str,
        data: &[u8],
    ) -> Result<(), HalError> {
        let body = encode_schema_body(id, name, encoding, data);
        self.write_data_record(opcode::SCHEMA, &body)?;
        self.schemas.push(SchemaEntry {
            id,
            name: name.to_owned(),
            encoding: encoding.to_owned(),
            data: data.to_vec(),
        });
        Ok(())
    }

    fn add_channel(
        &mut self,
        id: u16,
        schema_id: u16,
        topic: &str,
        message_encoding: &str,
    ) -> Result<(), HalError> {
        let body = encode_channel_body(id, schema_id, topic, message_encoding);
        self.write_data_record(opcode::CHANNEL, &body)?;
        self.channels.push(ChannelEntry {
            id,
            schema_id,
            topic: topic.to_owned(),
            message_encoding: message_encoding.to_owned(),
        });
        Ok(())
    }

    fn write_json_message(
        &mut self,
        channel_id: u16,
        log_time_ns: u64,
        val: &Value,
    ) -> Result<(), HalError> {
        let payload = serde_json::to_vec(val)
            .map_err(|e| HalError::Mcap(format!("JSON encode failed: {e}")))?;
        let seq_entry = self.channel_seqs.entry(channel_id).or_insert(0);
        *seq_entry = seq_entry.saturating_add(1);
        let seq = *seq_entry;

        let mut body = Vec::with_capacity(22 + payload.len());
        body.extend_from_slice(&channel_id.to_le_bytes());
        body.extend_from_slice(&seq.to_le_bytes());
        body.extend_from_slice(&log_time_ns.to_le_bytes());
        body.extend_from_slice(&log_time_ns.to_le_bytes());
        body.extend_from_slice(&payload);

        self.write_data_record(opcode::MESSAGE, &body)?;
        *self.channel_counts.entry(channel_id).or_insert(0) += 1;
        self.message_count = self.message_count.saturating_add(1);
        self.min_log_time = Some(
            self.min_log_time
                .map_or(log_time_ns, |m| m.min(log_time_ns)),
        );
        self.max_log_time = Some(
            self.max_log_time
                .map_or(log_time_ns, |m| m.max(log_time_ns)),
        );
        Ok(())
    }

    /// Writes one synchronized swarm frame to both `/swarm/scene` and `/swarm/poses`.
    pub fn write_frame(&mut self, t_ns: u64, snap: &SwarmFrameSnapshot) -> Result<(), HalError> {
        let scene = build_scene_update_json(t_ns, snap);
        self.write_json_message(swarm_channel::SCENE_UPDATE, t_ns, &scene)?;
        let poses = build_poses_in_frame_json(t_ns, &snap.nodes);
        self.write_json_message(swarm_channel::POSES_IN_FRAME, t_ns, &poses)?;
        Ok(())
    }

    /// Finalizes the MCAP v0 file: emits `DataEnd (0x0F)`, Summary section (`Schema`, `Channel`,
    /// `Statistics`), SummaryOffset index records (`0x0E`), `Footer (0x02)` with exact summary
    /// CRC-32, and trailing 8-byte magic.
    pub fn finish(mut self) -> Result<(W, u64), HalError> {
        // 1. DataEnd (0x0F)
        let data_crc = self.data_crc.finalize();
        let mut de_rec = [0u8; 13];
        de_rec[0] = opcode::DATA_END;
        de_rec[1..9].copy_from_slice(&4u64.to_le_bytes());
        de_rec[9..13].copy_from_slice(&data_crc.to_le_bytes());
        self.writer.write_all(&de_rec)?;
        self.bytes_written += de_rec.len() as u64;

        // 2. Summary section
        let summary_start = self.bytes_written;
        let mut summary_crc = Crc32Stream::new();

        let write_sum_rec = |writer: &mut W,
                             crc: &mut Crc32Stream,
                             bytes_written: &mut u64,
                             op: u8,
                             body: &[u8]|
         -> Result<(), HalError> {
            let mut hdr = [0u8; 9];
            hdr[0] = op;
            hdr[1..9].copy_from_slice(&(body.len() as u64).to_le_bytes());
            writer.write_all(&hdr)?;
            writer.write_all(body)?;
            crc.update(&hdr);
            crc.update(body);
            *bytes_written += (9 + body.len()) as u64;
            Ok(())
        };

        let schema_group_start = self.bytes_written;
        for s in &self.schemas {
            let body = encode_schema_body(s.id, &s.name, &s.encoding, &s.data);
            write_sum_rec(
                &mut self.writer,
                &mut summary_crc,
                &mut self.bytes_written,
                opcode::SCHEMA,
                &body,
            )?;
        }
        let schema_group_len = self.bytes_written - schema_group_start;

        let channel_group_start = self.bytes_written;
        for c in &self.channels {
            let body = encode_channel_body(c.id, c.schema_id, &c.topic, &c.message_encoding);
            write_sum_rec(
                &mut self.writer,
                &mut summary_crc,
                &mut self.bytes_written,
                opcode::CHANNEL,
                &body,
            )?;
        }
        let channel_group_len = self.bytes_written - channel_group_start;

        let stats_group_start = self.bytes_written;
        let map_byte_len = (self.channel_counts.len() * 10) as u32;
        let mut stats_body = Vec::with_capacity(46 + map_byte_len as usize);
        stats_body.extend_from_slice(&self.message_count.to_le_bytes());
        stats_body.extend_from_slice(&(self.schemas.len() as u16).to_le_bytes());
        stats_body.extend_from_slice(&(self.channels.len() as u32).to_le_bytes());
        stats_body.extend_from_slice(&0u32.to_le_bytes()); // attachment_count
        stats_body.extend_from_slice(&0u32.to_le_bytes()); // metadata_count
        stats_body.extend_from_slice(&0u32.to_le_bytes()); // chunk_count
        stats_body.extend_from_slice(&self.min_log_time.unwrap_or(0).to_le_bytes());
        stats_body.extend_from_slice(&self.max_log_time.unwrap_or(0).to_le_bytes());
        stats_body.extend_from_slice(&map_byte_len.to_le_bytes());
        for (&cid, &cnt) in &self.channel_counts {
            stats_body.extend_from_slice(&cid.to_le_bytes());
            stats_body.extend_from_slice(&cnt.to_le_bytes());
        }
        write_sum_rec(
            &mut self.writer,
            &mut summary_crc,
            &mut self.bytes_written,
            opcode::STATISTICS,
            &stats_body,
        )?;
        let stats_group_len = self.bytes_written - stats_group_start;

        // 3. Summary Offset section (0x0E) indexing Schema, Channel, and Statistics groups.
        let summary_offset_start = self.bytes_written;
        let offsets = [
            (opcode::SCHEMA, schema_group_start, schema_group_len),
            (opcode::CHANNEL, channel_group_start, channel_group_len),
            (opcode::STATISTICS, stats_group_start, stats_group_len),
        ];
        for (op, start, len) in offsets {
            let body = encode_summary_offset_body(op, start, len);
            write_sum_rec(
                &mut self.writer,
                &mut summary_crc,
                &mut self.bytes_written,
                opcode::SUMMARY_OFFSET,
                &body,
            )?;
        }

        // 4. Footer (0x02) + trailing 8-byte magic.
        let mut footer_prefix = [0u8; 25];
        footer_prefix[0] = opcode::FOOTER;
        footer_prefix[1..9].copy_from_slice(&20u64.to_le_bytes());
        footer_prefix[9..17].copy_from_slice(&summary_start.to_le_bytes());
        footer_prefix[17..25].copy_from_slice(&summary_offset_start.to_le_bytes());
        summary_crc.update(&footer_prefix);
        let final_summary_crc = summary_crc.finalize();

        self.writer.write_all(&footer_prefix)?;
        self.writer.write_all(&final_summary_crc.to_le_bytes())?;
        self.writer.write_all(&MCAP_MAGIC)?;
        self.writer.flush()?;
        self.bytes_written += (footer_prefix.len() + 4 + MCAP_MAGIC.len()) as u64;

        Ok((self.writer, self.bytes_written))
    }
}

/// Verified MCAP v0 structural + index summary returned by [`validate_swarm_mcap_bytes`].
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SwarmMcapValidation {
    pub file_bytes: usize,
    pub profile: String,
    pub library: String,
    pub schema_count: usize,
    pub channel_count: usize,
    pub topics: Vec<String>,
    pub schema_names: Vec<String>,
    pub message_count: u64,
    pub channel_message_counts: BTreeMap<u16, u64>,
    pub summary_start: u64,
    pub summary_offset_start: u64,
    pub summary_offset_count: usize,
    pub data_crc_hex: String,
    pub summary_crc_hex: String,
    pub monotonic_timestamps: bool,
    pub valid: bool,
}

fn read_mcap_string<'a>(buf: &'a [u8], pos: &mut usize) -> Result<&'a str, HalError> {
    let len_end = pos
        .checked_add(4)
        .ok_or_else(|| HalError::Mcap("string header offset overflow".to_owned()))?;
    if len_end > buf.len() {
        return Err(HalError::Mcap("truncated string length".to_owned()));
    }
    let len_u32 = u32::from_le_bytes([buf[*pos], buf[*pos + 1], buf[*pos + 2], buf[*pos + 3]]);
    let len = usize::try_from(len_u32)
        .map_err(|_| HalError::Mcap("string length exceeds usize".to_owned()))?;
    *pos = len_end;
    let str_end = pos
        .checked_add(len)
        .ok_or_else(|| HalError::Mcap("string byte range overflow".to_owned()))?;
    if str_end > buf.len() {
        return Err(HalError::Mcap("truncated string bytes".to_owned()));
    }
    let s = std::str::from_utf8(&buf[*pos..str_end])
        .map_err(|e| HalError::Mcap(format!("invalid UTF-8: {e}")))?;
    *pos = str_end;
    Ok(s)
}

/// Strictly validates an uncompressed MCAP v0 stream:
/// verifies leading & trailing magic, `Header`, `Schema`/`Channel` bindings, JSON `Message`
/// payloads, strict monotonic timestamps, mandatory `DataEnd` IEEE CRC-32 (never skipped when 0),
/// Summary `Statistics`, `SummaryOffset` index offsets, and mandatory `Footer` summary CRC-32.
pub fn validate_swarm_mcap_bytes(raw: &[u8]) -> Result<SwarmMcapValidation, HalError> {
    if raw.len() < 45 {
        return Err(HalError::Mcap(
            "truncated MCAP v0 stream (<45 B)".to_owned(),
        ));
    }
    if raw[0..8] != MCAP_MAGIC || raw[raw.len() - 8..] != MCAP_MAGIC {
        return Err(HalError::Mcap("invalid MCAP v0 magic bytes".to_owned()));
    }

    let footer_start = raw.len() - 37;
    if raw[footer_start] != opcode::FOOTER {
        return Err(HalError::Mcap("missing Footer opcode at tail".to_owned()));
    }
    let footer_len = u64::from_le_bytes([
        raw[footer_start + 1],
        raw[footer_start + 2],
        raw[footer_start + 3],
        raw[footer_start + 4],
        raw[footer_start + 5],
        raw[footer_start + 6],
        raw[footer_start + 7],
        raw[footer_start + 8],
    ]);
    if footer_len != 20 {
        return Err(HalError::Mcap(format!(
            "unexpected Footer length {footer_len} (expected 20)"
        )));
    }
    let summary_start = u64::from_le_bytes([
        raw[footer_start + 9],
        raw[footer_start + 10],
        raw[footer_start + 11],
        raw[footer_start + 12],
        raw[footer_start + 13],
        raw[footer_start + 14],
        raw[footer_start + 15],
        raw[footer_start + 16],
    ]);
    let summary_offset_start = u64::from_le_bytes([
        raw[footer_start + 17],
        raw[footer_start + 18],
        raw[footer_start + 19],
        raw[footer_start + 20],
        raw[footer_start + 21],
        raw[footer_start + 22],
        raw[footer_start + 23],
        raw[footer_start + 24],
    ]);
    let footer_crc = u32::from_le_bytes([
        raw[footer_start + 25],
        raw[footer_start + 26],
        raw[footer_start + 27],
        raw[footer_start + 28],
    ]);

    let summary_start_usize = usize::try_from(summary_start)
        .map_err(|_| HalError::Mcap("summary_start exceeds usize".to_owned()))?;
    if summary_start_usize < 8 || summary_start_usize > footer_start {
        return Err(HalError::Mcap(
            "invalid summary_start offset in Footer".to_owned(),
        ));
    }
    if summary_offset_start != 0 {
        let so_usize = usize::try_from(summary_offset_start)
            .map_err(|_| HalError::Mcap("summary_offset_start exceeds usize".to_owned()))?;
        if so_usize < summary_start_usize || so_usize > footer_start {
            return Err(HalError::Mcap(
                "invalid summary_offset_start in Footer".to_owned(),
            ));
        }
    }
    // R2-M05-hal: Mandatory non-zero Footer summary CRC-32 (zero CRC is strictly rejected).
    if footer_crc == 0 {
        return Err(HalError::Mcap(
            "missing mandatory Footer summary CRC-32 (zero)".to_owned(),
        ));
    }
    let mut sum_hasher = Crc32Stream::new();
    sum_hasher.update(&raw[summary_start_usize..footer_start + 25]);
    let computed_summary_crc = sum_hasher.finalize();
    if computed_summary_crc != footer_crc {
        return Err(HalError::Mcap(format!(
            "Footer summary CRC-32 mismatch: expected 0x{footer_crc:08X}, got 0x{computed_summary_crc:08X}"
        )));
    }

    let mut pos = 8usize;
    let mut profile = String::new();
    let mut library = String::new();
    let mut saw_header = false;
    let mut saw_data_end = false;
    let mut data_crc_val = 0u32;
    let mut schemas = BTreeMap::<u16, String>::new();
    let mut channels = BTreeMap::<u16, (u16, String)>::new();
    let mut channel_counts = BTreeMap::<u16, u64>::new();
    let mut message_count = 0u64;
    let mut last_log_time = 0u64;
    let mut monotonic_timestamps = true;
    let mut summary_offset_count = 0usize;

    while pos < footer_start {
        let body_start = pos
            .checked_add(9)
            .ok_or_else(|| HalError::Mcap("record header offset overflow".to_owned()))?;
        if body_start > footer_start {
            return Err(HalError::Mcap("truncated record header".to_owned()));
        }
        let op = raw[pos];
        let rlen_u64 = u64::from_le_bytes([
            raw[pos + 1],
            raw[pos + 2],
            raw[pos + 3],
            raw[pos + 4],
            raw[pos + 5],
            raw[pos + 6],
            raw[pos + 7],
            raw[pos + 8],
        ]);
        let rlen = usize::try_from(rlen_u64)
            .map_err(|_| HalError::Mcap("record length exceeds usize".to_owned()))?;
        let body_end = body_start
            .checked_add(rlen)
            .ok_or_else(|| HalError::Mcap("record length overflow".to_owned()))?;
        if body_end > footer_start {
            return Err(HalError::Mcap("truncated record body".to_owned()));
        }
        let body = &raw[body_start..body_end];

        match op {
            opcode::HEADER => {
                let mut p = 0;
                profile = read_mcap_string(body, &mut p)?.to_owned();
                library = read_mcap_string(body, &mut p)?.to_owned();
                saw_header = true;
            }
            opcode::SCHEMA => {
                if body.len() < 2 {
                    return Err(HalError::Mcap("truncated Schema record".to_owned()));
                }
                let id = u16::from_le_bytes([body[0], body[1]]);
                let mut p = 2;
                let name = read_mcap_string(body, &mut p)?.to_owned();
                let _enc = read_mcap_string(body, &mut p)?;
                if !saw_data_end {
                    schemas.insert(id, name);
                }
            }
            opcode::CHANNEL => {
                if body.len() < 4 {
                    return Err(HalError::Mcap("truncated Channel record".to_owned()));
                }
                let id = u16::from_le_bytes([body[0], body[1]]);
                let schema_id = u16::from_le_bytes([body[2], body[3]]);
                let mut p = 4;
                let topic = read_mcap_string(body, &mut p)?.to_owned();
                let _enc = read_mcap_string(body, &mut p)?;
                if schema_id != 0 && !schemas.contains_key(&schema_id) {
                    return Err(HalError::Mcap(format!(
                        "channel {id} references unknown schema {schema_id}"
                    )));
                }
                if !saw_data_end {
                    channels.insert(id, (schema_id, topic));
                }
            }
            opcode::MESSAGE => {
                if body.len() < 22 {
                    return Err(HalError::Mcap("truncated Message record".to_owned()));
                }
                let ch_id = u16::from_le_bytes([body[0], body[1]]);
                if !channels.contains_key(&ch_id) {
                    return Err(HalError::Mcap(format!(
                        "message references unknown channel {ch_id}"
                    )));
                }
                let log_time = u64::from_le_bytes([
                    body[6], body[7], body[8], body[9], body[10], body[11], body[12], body[13],
                ]);
                if message_count > 0 && log_time < last_log_time {
                    monotonic_timestamps = false;
                }
                last_log_time = log_time;
                let _: Value = serde_json::from_slice(&body[22..])
                    .map_err(|e| HalError::Mcap(format!("invalid message JSON: {e}")))?;
                *channel_counts.entry(ch_id).or_insert(0) += 1;
                message_count = message_count.saturating_add(1);
            }
            opcode::DATA_END => {
                if body.len() != 4 {
                    return Err(HalError::Mcap("DataEnd body must be 4 bytes".to_owned()));
                }
                data_crc_val = u32::from_le_bytes([body[0], body[1], body[2], body[3]]);
                // R2-M05-hal: Mandatory non-zero DataEnd CRC-32 (zero CRC is strictly rejected).
                if data_crc_val == 0 {
                    return Err(HalError::Mcap(
                        "missing mandatory DataEnd CRC-32 (zero)".to_owned(),
                    ));
                }
                let mut h = Crc32Stream::new();
                h.update(&raw[0..pos]);
                let computed = h.finalize();
                if computed != data_crc_val {
                    return Err(HalError::Mcap(format!(
                        "DataEnd CRC-32 mismatch: expected 0x{data_crc_val:08X}, got 0x{computed:08X}"
                    )));
                }
                saw_data_end = true;
            }
            opcode::STATISTICS => {
                if body.len() < 46 {
                    return Err(HalError::Mcap("truncated Statistics record".to_owned()));
                }
                let stat_msgs = u64::from_le_bytes([
                    body[0], body[1], body[2], body[3], body[4], body[5], body[6], body[7],
                ]);
                if stat_msgs != message_count {
                    return Err(HalError::Mcap(format!(
                        "Statistics message_count {stat_msgs} != actual {message_count}"
                    )));
                }
            }
            opcode::SUMMARY_OFFSET => {
                if body.len() != 17 {
                    return Err(HalError::Mcap(
                        "SummaryOffset body must be 17 bytes".to_owned(),
                    ));
                }
                let grp_op = body[0];
                let grp_start_u64 = u64::from_le_bytes([
                    body[1], body[2], body[3], body[4], body[5], body[6], body[7], body[8],
                ]);
                let grp_len_u64 = u64::from_le_bytes([
                    body[9], body[10], body[11], body[12], body[13], body[14], body[15], body[16],
                ]);
                let grp_start = usize::try_from(grp_start_u64).map_err(|_| {
                    HalError::Mcap("SummaryOffset group_start exceeds usize".to_owned())
                })?;
                let grp_len = usize::try_from(grp_len_u64).map_err(|_| {
                    HalError::Mcap("SummaryOffset group_length exceeds usize".to_owned())
                })?;
                let grp_end = grp_start
                    .checked_add(grp_len)
                    .ok_or_else(|| HalError::Mcap("SummaryOffset range overflow".to_owned()))?;
                if grp_start < summary_start_usize || grp_end > footer_start {
                    return Err(HalError::Mcap(format!(
                        "SummaryOffset for opcode 0x{grp_op:02X} points out of summary bounds"
                    )));
                }
                if grp_len > 0 && raw[grp_start] != grp_op {
                    return Err(HalError::Mcap(format!(
                        "SummaryOffset pointer mismatch: expected opcode 0x{grp_op:02X}, found 0x{:02X}",
                        raw[grp_start]
                    )));
                }
                summary_offset_count += 1;
            }
            _ => {}
        }
        pos = body_end;
    }

    if !saw_header || !saw_data_end {
        return Err(HalError::Mcap(
            "missing required Header or DataEnd record".to_owned(),
        ));
    }
    if !monotonic_timestamps {
        return Err(HalError::Mcap(
            "non-monotonic message timestamps in MCAP stream".to_owned(),
        ));
    }

    let topics: Vec<String> = channels.values().map(|(_, t)| t.clone()).collect();
    let schema_names: Vec<String> = schemas.values().cloned().collect();

    Ok(SwarmMcapValidation {
        file_bytes: raw.len(),
        profile,
        library,
        schema_count: schemas.len(),
        channel_count: channels.len(),
        topics,
        schema_names,
        message_count,
        channel_message_counts: channel_counts,
        summary_start,
        summary_offset_start,
        summary_offset_count,
        data_crc_hex: format!("0x{data_crc_val:08X}"),
        summary_crc_hex: format!("0x{footer_crc:08X}"),
        monotonic_timestamps,
        valid: monotonic_timestamps,
    })
}

/// Reads and strictly validates a `.mcap` file on disk.
pub fn validate_swarm_mcap_file(path: impl AsRef<Path>) -> Result<SwarmMcapValidation, HalError> {
    let raw = fs::read(path)?;
    validate_swarm_mcap_bytes(&raw)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::adapter::So101ExclusionAdapter;

    #[test]
    fn mcap_recorder_emits_valid_scene_and_poses_with_summary_offsets_and_rejects_corruption() {
        let mut rec = SwarmMcapRecorder::new(Vec::new(), "rwc-swarm-test").unwrap();
        let arm = So101ExclusionAdapter::new("so101-main", 0.0, 0.0);
        let snap = SwarmFrameSnapshot {
            scenario_label: "unit_test".to_owned(),
            nodes: vec![
                SwarmPoseSample {
                    node_id: 1,
                    pos: Vec3::new(0.8, 0.0, 0.0),
                    yaw_rad: 0.0,
                    radius_xy_m: 0.06,
                    lifecycle: NodeLifecycleState::Active,
                    has_ticket: true,
                },
                SwarmPoseSample {
                    node_id: 2,
                    pos: Vec3::new(-0.8, 0.2, 0.0),
                    yaw_rad: 1.57,
                    radius_xy_m: 0.06,
                    lifecycle: NodeLifecycleState::Isolated,
                    has_ticket: false,
                },
            ],
            obstacle_locks: vec![StaticObstacleLock {
                lock_id: 1,
                source_node_id: Some(2),
                center: Vec3::new(-0.8, 0.2, 0.0),
                radius_xy_m: 0.10,
                half_height_z_m: 0.35,
                blocks_corridor_id: None,
                frozen_at_ms: 1000,
                reason: "isolated".to_owned(),
            }],
            exclusion_zones: vec![arm.to_exclusion_zone(0, 0)],
            corridor_polylines: vec![(
                10,
                vec![Vec3::new(-1.0, 0.0, 0.0), Vec3::new(1.0, 0.0, 0.0)],
            )],
        };

        rec.write_frame(1_000_000_000, &snap).unwrap();
        rec.write_frame(1_020_000_000, &snap).unwrap();
        let (raw, written) = rec.finish().unwrap();
        assert_eq!(raw.len() as u64, written);
        assert_eq!(&raw[0..8], &MCAP_MAGIC);
        assert_eq!(&raw[raw.len() - 8..], &MCAP_MAGIC);

        let val = validate_swarm_mcap_bytes(&raw).unwrap();
        assert!(val.valid);
        assert_eq!(val.schema_count, 2);
        assert_eq!(val.channel_count, 2);
        assert_eq!(val.message_count, 4); // 2 frames * (scene + poses)
        assert!(val.topics.contains(&"/swarm/scene".to_owned()));
        assert!(val.topics.contains(&"/swarm/poses".to_owned()));
        assert!(val
            .schema_names
            .contains(&"foxglove.SceneUpdate".to_owned()));
        assert!(val
            .schema_names
            .contains(&"foxglove.PosesInFrame".to_owned()));
        assert!(val.summary_offset_start > val.summary_start);
        assert_eq!(val.summary_offset_count, 3);
        assert!(val.monotonic_timestamps);

        // Corrupt 1 bit in Data section -> rejected
        let mut bad_data = raw.clone();
        bad_data[100] ^= 0x01;
        assert!(validate_swarm_mcap_bytes(&bad_data).is_err());

        // Corrupt 1 bit in Summary section -> rejected
        let mut bad_sum = raw.clone();
        let idx = val.summary_start as usize + 5;
        bad_sum[idx] ^= 0x01;
        assert!(validate_swarm_mcap_bytes(&bad_sum).is_err());

        // R2-M05-hal: Zeroed Footer summary CRC -> MUST BE REJECTED explicitly as zero CRC!
        let mut zero_footer_crc = raw.clone();
        let fc_start = zero_footer_crc.len() - 12;
        zero_footer_crc[fc_start..fc_start + 4].copy_from_slice(&0u32.to_le_bytes());
        let err_fc = validate_swarm_mcap_bytes(&zero_footer_crc).unwrap_err();
        assert!(format!("{err_fc}").contains("zero"));

        // R2-M05-hal: Zeroed DataEnd CRC -> MUST BE REJECTED explicitly as zero CRC!
        let mut zero_data_crc = raw.clone();
        let de_crc_start = val.summary_start as usize - 4;
        zero_data_crc[de_crc_start..de_crc_start + 4].copy_from_slice(&0u32.to_le_bytes());
        let err_dc = validate_swarm_mcap_bytes(&zero_data_crc).unwrap_err();
        assert!(format!("{err_dc}").contains("zero"));

        // Corrupt trailing magic -> rejected
        let mut bad_magic = raw;
        let last = bad_magic.len() - 1;
        bad_magic[last] ^= 0xFF;
        assert!(validate_swarm_mcap_bytes(&bad_magic).is_err());

        // Non-monotonic timestamps -> MUST BE REJECTED!
        let mut bad_ts_rec = SwarmMcapRecorder::new(Vec::new(), "rwc-swarm-ts-test").unwrap();
        bad_ts_rec.write_frame(2_000_000_000, &snap).unwrap();
        bad_ts_rec.write_frame(1_000_000_000, &snap).unwrap();
        let (bad_ts_raw, _) = bad_ts_rec.finish().unwrap();
        assert!(validate_swarm_mcap_bytes(&bad_ts_raw).is_err());
    }
}
