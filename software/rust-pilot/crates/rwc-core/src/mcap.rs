//! Zero-dependency pure-Rust uncompressed **MCAP v0** writer, validator, and `.rwcrec` -> `.mcap`
//! converter for Foxglove Studio 3D visualization with `hardware/humanoid-a/description/rwc_h1a.urdf`.
//!
//! Strictly `#![forbid(unsafe_code)]` and zero external crates (reuses `serde_json` only).
//! Implements the exact MCAP v0 specification:
//! - Leading & trailing 8-byte magic `\x89MCAP0\r\n`
//! - 7 core opcodes: `Header (0x01)`, `Footer (0x02)`, `Schema (0x03)`, `Channel (0x04)`,
//!   `Message (0x05)`, `Statistics (0x0B)`, `DataEnd (0x0F)`
//! - Exact IEEE CRC-32 over the data section (starting at byte 0 including leading magic) in
//!   `DataEnd`, and exact summary CRC-32 in `Footer`
//! - 5 official Foxglove JSON Schemas (`jsonschema` + `json` encoding):
//!   `/joint_states`, `/tf`, `/head/image/compressed`, `/guard/scan`, `/vetbook/log`.

#![forbid(unsafe_code)]

use std::collections::BTreeMap;
use std::fmt;
use std::fs::{self, File, OpenOptions};
use std::io::{self, BufWriter, Write};
use std::path::Path;

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::kin::Side;
use crate::loop_ctrl::Controller;
use crate::recorder::{fault_bits, BinaryReplayer, RwcRecError, RwcRecRecord};
use crate::safety::SafetyLimits;
use crate::sim::SimTransport;
use crate::state::{ControlCommand, RobotSnapshot, SafetyStateName};
use crate::vetbook::{IncidentKind, IncidentSeverity, SubsystemId, Vetbook};

/// Official 8-byte MCAP v0 leading and trailing magic (`\x89MCAP0\r\n`).
pub const MCAP_MAGIC: [u8; 8] = [0x89, b'M', b'C', b'A', b'P', 0x30, b'\r', b'\n'];
pub const MCAP_LIBRARY: &str = concat!("rwc-pilot-mcap ", env!("CARGO_PKG_VERSION"));

/// Official MCAP v0 record opcodes implemented by this writer/validator.
pub mod mcap_opcode {
    pub const HEADER: u8 = 0x01;
    pub const FOOTER: u8 = 0x02;
    pub const SCHEMA: u8 = 0x03;
    pub const CHANNEL: u8 = 0x04;
    pub const MESSAGE: u8 = 0x05;
    pub const STATISTICS: u8 = 0x0B;
    pub const DATA_END: u8 = 0x0F;
}

/// Exact 12 revolute URDF joint names matching `hardware/humanoid-a/description/rwc_h1a.urdf`.
pub const MCAP_URDF_JOINT_NAMES: [&str; 12] = [
    "j_neck_yaw",
    "j_neck_pitch",
    "j_r_s1",
    "j_r_s2",
    "j_r_s3",
    "j_r_s4",
    "j_r_s5",
    "j_l_s1",
    "j_l_s2",
    "j_l_s3",
    "j_l_s4",
    "j_l_s5",
];

/// Fixed channel IDs (`1..=5`) shared across `.mcap` files and `foxglove.sdk.v1` live streams.
pub mod foxglove_channel {
    pub const JOINT_STATES: u16 = 1;
    pub const FRAME_TRANSFORMS: u16 = 2;
    pub const COMPRESSED_IMAGE: u16 = 3;
    pub const GUARD_SCAN: u16 = 4;
    pub const VETBOOK_LOG: u16 = 5;
}

/// Metadata for one of the 5 standard Foxglove channels emitted by `rwc-pilot`.
#[derive(Debug, Clone, Copy)]
pub struct FoxgloveChannelSpec {
    pub id: u16,
    pub topic: &'static str,
    pub schema_name: &'static str,
    pub schema_json: &'static str,
}

pub const SCHEMA_JOINT_STATES: &str = r#"{"title":"foxglove.JointStates","type":"object","properties":{"timestamp":{"type":"object","properties":{"sec":{"type":"integer"},"nsec":{"type":"integer"}},"required":["sec","nsec"]},"name":{"type":"array","items":{"type":"string"}},"position":{"type":"array","items":{"type":"number"}},"velocity":{"type":"array","items":{"type":"number"}},"effort":{"type":"array","items":{"type":"number"}}},"required":["timestamp","name","position"]}"#;

pub const SCHEMA_FRAME_TRANSFORMS: &str = r#"{"title":"foxglove.FrameTransforms","type":"object","properties":{"transforms":{"type":"array","items":{"type":"object","properties":{"timestamp":{"type":"object","properties":{"sec":{"type":"integer"},"nsec":{"type":"integer"}},"required":["sec","nsec"]},"parent_frame_id":{"type":"string"},"child_frame_id":{"type":"string"},"translation":{"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"z":{"type":"number"}},"required":["x","y","z"]},"rotation":{"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"z":{"type":"number"},"w":{"type":"number"}},"required":["x","y","z","w"]}},"required":["timestamp","parent_frame_id","child_frame_id","translation","rotation"]}}},"required":["transforms"]}"#;

pub const SCHEMA_COMPRESSED_IMAGE: &str = r#"{"title":"foxglove.CompressedImage","type":"object","properties":{"timestamp":{"type":"object","properties":{"sec":{"type":"integer"},"nsec":{"type":"integer"}},"required":["sec","nsec"]},"frame_id":{"type":"string"},"data":{"type":"string","contentEncoding":"base64"},"format":{"type":"string"}},"required":["timestamp","frame_id","data","format"]}"#;

pub const SCHEMA_LASER_SCAN: &str = r#"{"title":"foxglove.LaserScan","type":"object","properties":{"timestamp":{"type":"object","properties":{"sec":{"type":"integer"},"nsec":{"type":"integer"}},"required":["sec","nsec"]},"frame_id":{"type":"string"},"pose":{"type":"object","properties":{"position":{"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"z":{"type":"number"}},"required":["x","y","z"]},"orientation":{"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"z":{"type":"number"},"w":{"type":"number"}},"required":["x","y","z","w"]}},"required":["position","orientation"]},"start_angle":{"type":"number"},"end_angle":{"type":"number"},"ranges":{"type":"array","items":{"type":"number"}},"intensities":{"type":"array","items":{"type":"number"}}},"required":["timestamp","frame_id","pose","start_angle","end_angle","ranges"]}"#;

pub const SCHEMA_LOG: &str = r#"{"title":"foxglove.Log","type":"object","properties":{"timestamp":{"type":"object","properties":{"sec":{"type":"integer"},"nsec":{"type":"integer"}},"required":["sec","nsec"]},"level":{"type":"integer"},"message":{"type":"string"},"name":{"type":"string"},"file":{"type":"string"},"line":{"type":"integer"}},"required":["timestamp","level","message"]}"#;

/// All 5 canonical Foxglove Studio channels published by `rwc-pilot`.
pub const FOXGLOVE_CHANNEL_SPECS: [FoxgloveChannelSpec; 5] = [
    FoxgloveChannelSpec {
        id: foxglove_channel::JOINT_STATES,
        topic: "/joint_states",
        schema_name: "foxglove.JointStates",
        schema_json: SCHEMA_JOINT_STATES,
    },
    FoxgloveChannelSpec {
        id: foxglove_channel::FRAME_TRANSFORMS,
        topic: "/tf",
        schema_name: "foxglove.FrameTransforms",
        schema_json: SCHEMA_FRAME_TRANSFORMS,
    },
    FoxgloveChannelSpec {
        id: foxglove_channel::COMPRESSED_IMAGE,
        topic: "/head/image/compressed",
        schema_name: "foxglove.CompressedImage",
        schema_json: SCHEMA_COMPRESSED_IMAGE,
    },
    FoxgloveChannelSpec {
        id: foxglove_channel::GUARD_SCAN,
        topic: "/guard/scan",
        schema_name: "foxglove.LaserScan",
        schema_json: SCHEMA_LASER_SCAN,
    },
    FoxgloveChannelSpec {
        id: foxglove_channel::VETBOOK_LOG,
        topic: "/vetbook/log",
        schema_name: "foxglove.Log",
        schema_json: SCHEMA_LOG,
    },
];

/// Incremental IEEE 802.3 CRC-32 hasher matching `rwc_proto::crc32` (polynomial `0xEDB8_8320`).
#[derive(Debug, Clone)]
pub struct Crc32Hasher {
    state: u32,
}

impl Default for Crc32Hasher {
    fn default() -> Self {
        Self::new()
    }
}

impl Crc32Hasher {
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

/// Minimal zero-dependency RFC 4648 base64 encoder for `foxglove.CompressedImage.data`.
pub fn encode_base64_std(input: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(input.len().div_ceil(3) * 4);
    for chunk in input.chunks(3) {
        let b0 = u32::from(chunk[0]);
        let b1 = if chunk.len() > 1 {
            u32::from(chunk[1])
        } else {
            0
        };
        let b2 = if chunk.len() > 2 {
            u32::from(chunk[2])
        } else {
            0
        };
        let triple = (b0 << 16) | (b1 << 8) | b2;
        out.push(TABLE[((triple >> 18) & 0x3F) as usize] as char);
        out.push(TABLE[((triple >> 12) & 0x3F) as usize] as char);
        if chunk.len() > 1 {
            out.push(TABLE[((triple >> 6) & 0x3F) as usize] as char);
        } else {
            out.push('=');
        }
        if chunk.len() > 2 {
            out.push(TABLE[(triple & 0x3F) as usize] as char);
        } else {
            out.push('=');
        }
    }
    out
}

#[derive(Debug)]
pub enum McapError {
    Io(io::Error),
    Codec(String),
    RwcRec(RwcRecError),
    BadMagic,
    Truncated,
    UnknownChannel(u16),
    UnknownSchema(u16),
    DataCrcMismatch { expected: u32, got: u32 },
    SummaryCrcMismatch { expected: u32, got: u32 },
    InvalidRecord(String),
}

impl fmt::Display for McapError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(e) => write!(f, "MCAP I/O error: {e}"),
            Self::Codec(s) => write!(f, "MCAP codec error: {s}"),
            Self::RwcRec(e) => write!(f, "MCAP source .rwcrec error: {e}"),
            Self::BadMagic => f.write_str("invalid MCAP v0 magic bytes"),
            Self::Truncated => f.write_str("truncated MCAP v0 file"),
            Self::UnknownChannel(id) => write!(f, "MCAP message references unknown channel {id}"),
            Self::UnknownSchema(id) => write!(f, "MCAP channel references unknown schema {id}"),
            Self::DataCrcMismatch { expected, got } => write!(
                f,
                "MCAP DataEnd CRC-32 mismatch: expected 0x{expected:08X}, got 0x{got:08X}"
            ),
            Self::SummaryCrcMismatch { expected, got } => write!(
                f,
                "MCAP Footer summary CRC-32 mismatch: expected 0x{expected:08X}, got 0x{got:08X}"
            ),
            Self::InvalidRecord(s) => write!(f, "invalid MCAP record: {s}"),
        }
    }
}

impl std::error::Error for McapError {}

impl From<io::Error> for McapError {
    fn from(value: io::Error) -> Self {
        Self::Io(value)
    }
}

impl From<RwcRecError> for McapError {
    fn from(value: RwcRecError) -> Self {
        Self::RwcRec(value)
    }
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
    // Empty metadata map (`Map<String, String>` byte length = 0).
    body.extend_from_slice(&0u32.to_le_bytes());
    body
}

#[derive(Debug, Clone)]
struct RegisteredSchema {
    id: u16,
    name: String,
    encoding: String,
    data: Vec<u8>,
}

#[derive(Debug, Clone)]
struct RegisteredChannel {
    id: u16,
    schema_id: u16,
    topic: String,
    message_encoding: String,
}

/// Pure-Rust streaming uncompressed **MCAP v0** writer with exact `DataEnd` & `Footer` CRC-32.
pub struct McapWriter<W: Write> {
    writer: W,
    bytes_written: u64,
    data_crc: Crc32Hasher,
    schemas: Vec<RegisteredSchema>,
    channels: Vec<RegisteredChannel>,
    channel_counts: BTreeMap<u16, u64>,
    channel_seqs: BTreeMap<u16, u32>,
    message_count: u64,
    min_log_time: Option<u64>,
    max_log_time: Option<u64>,
}

impl McapWriter<BufWriter<File>> {
    pub fn create(path: impl AsRef<Path>, profile: &str) -> Result<Self, McapError> {
        let p = path.as_ref();
        if let Some(parent) = p.parent().filter(|d| !d.as_os_str().is_empty()) {
            fs::create_dir_all(parent)?;
        }
        let file = OpenOptions::new()
            .create(true)
            .write(true)
            .truncate(true)
            .open(p)?;
        Self::new(BufWriter::new(file), profile)
    }
}

impl<W: Write> McapWriter<W> {
    /// Initialize an uncompressed MCAP v0 stream with leading magic and `Header (0x01)`.
    pub fn new(mut writer: W, profile: &str) -> Result<Self, McapError> {
        let mut data_crc = Crc32Hasher::new();
        writer.write_all(&MCAP_MAGIC)?;
        data_crc.update(&MCAP_MAGIC);

        let mut hdr_body = Vec::with_capacity(8 + profile.len() + MCAP_LIBRARY.len());
        push_mcap_string(&mut hdr_body, profile);
        push_mcap_string(&mut hdr_body, MCAP_LIBRARY);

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
        this.write_data_record(mcap_opcode::HEADER, &hdr_body)?;
        Ok(this)
    }

    fn write_data_record(&mut self, opcode: u8, body: &[u8]) -> Result<(), McapError> {
        let mut hdr = [0u8; 9];
        hdr[0] = opcode;
        hdr[1..9].copy_from_slice(&(body.len() as u64).to_le_bytes());
        self.writer.write_all(&hdr)?;
        self.writer.write_all(body)?;
        self.data_crc.update(&hdr);
        self.data_crc.update(body);
        self.bytes_written += (9 + body.len()) as u64;
        Ok(())
    }

    /// Register a `Schema (0x03)` record in the Data section (and remember it for Summary).
    pub fn add_schema(
        &mut self,
        id: u16,
        name: &str,
        encoding: &str,
        data: &[u8],
    ) -> Result<(), McapError> {
        if id == 0 {
            return Err(McapError::InvalidRecord(
                "MCAP schema_id must be non-zero".to_owned(),
            ));
        }
        let body = encode_schema_body(id, name, encoding, data);
        self.write_data_record(mcap_opcode::SCHEMA, &body)?;
        self.schemas.push(RegisteredSchema {
            id,
            name: name.to_owned(),
            encoding: encoding.to_owned(),
            data: data.to_vec(),
        });
        Ok(())
    }

    /// Register a `Channel (0x04)` record in the Data section (and remember it for Summary).
    pub fn add_channel(
        &mut self,
        id: u16,
        schema_id: u16,
        topic: &str,
        message_encoding: &str,
    ) -> Result<(), McapError> {
        if schema_id != 0 && !self.schemas.iter().any(|s| s.id == schema_id) {
            return Err(McapError::UnknownSchema(schema_id));
        }
        let body = encode_channel_body(id, schema_id, topic, message_encoding);
        self.write_data_record(mcap_opcode::CHANNEL, &body)?;
        self.channels.push(RegisteredChannel {
            id,
            schema_id,
            topic: topic.to_owned(),
            message_encoding: message_encoding.to_owned(),
        });
        Ok(())
    }

    /// Register all 5 canonical Foxglove Studio channels (`FOXGLOVE_CHANNEL_SPECS`).
    pub fn register_default_foxglove_channels(&mut self) -> Result<(), McapError> {
        for spec in FOXGLOVE_CHANNEL_SPECS {
            self.add_schema(
                spec.id,
                spec.schema_name,
                "jsonschema",
                spec.schema_json.as_bytes(),
            )?;
            self.add_channel(spec.id, spec.id, spec.topic, "json")?;
        }
        Ok(())
    }

    /// Append one `Message (0x05)` record with raw payload bytes.
    pub fn write_message(
        &mut self,
        channel_id: u16,
        log_time_ns: u64,
        publish_time_ns: u64,
        payload: &[u8],
    ) -> Result<(), McapError> {
        if !self.channels.iter().any(|c| c.id == channel_id) {
            return Err(McapError::UnknownChannel(channel_id));
        }
        let seq_entry = self.channel_seqs.entry(channel_id).or_insert(0);
        *seq_entry = seq_entry.saturating_add(1);
        let seq = *seq_entry;

        let mut body = Vec::with_capacity(22 + payload.len());
        body.extend_from_slice(&channel_id.to_le_bytes());
        body.extend_from_slice(&seq.to_le_bytes());
        body.extend_from_slice(&log_time_ns.to_le_bytes());
        body.extend_from_slice(&publish_time_ns.to_le_bytes());
        body.extend_from_slice(payload);

        self.write_data_record(mcap_opcode::MESSAGE, &body)?;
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

    /// Serialize `val` as compact UTF-8 JSON and append as a `Message (0x05)` record.
    pub fn write_json_message(
        &mut self,
        channel_id: u16,
        log_time_ns: u64,
        val: &Value,
    ) -> Result<(), McapError> {
        let bytes = serde_json::to_vec(val).map_err(|e| McapError::Codec(e.to_string()))?;
        self.write_message(channel_id, log_time_ns, log_time_ns, &bytes)
    }

    /// Finalize the MCAP v0 file: write `DataEnd (0x0F)`, Summary section (`Schema`, `Channel`,
    /// `Statistics (0x0B)`), `Footer (0x02)` with exact summary CRC-32, and trailing magic.
    pub fn finish(mut self) -> Result<(W, u64), McapError> {
        // 1. DataEnd (0x0F) containing CRC-32 of [0 .. DataEnd start].
        let data_crc = self.data_crc.finalize();
        let mut de_rec = [0u8; 13];
        de_rec[0] = mcap_opcode::DATA_END;
        de_rec[1..9].copy_from_slice(&4u64.to_le_bytes());
        de_rec[9..13].copy_from_slice(&data_crc.to_le_bytes());
        self.writer.write_all(&de_rec)?;
        self.bytes_written += de_rec.len() as u64;

        // 2. Summary section starts immediately after DataEnd.
        let summary_start = self.bytes_written;
        let mut summary_crc = Crc32Hasher::new();

        let write_summary_rec = |writer: &mut W,
                                 crc: &mut Crc32Hasher,
                                 bytes_written: &mut u64,
                                 opcode: u8,
                                 body: &[u8]|
         -> Result<(), McapError> {
            let mut hdr = [0u8; 9];
            hdr[0] = opcode;
            hdr[1..9].copy_from_slice(&(body.len() as u64).to_le_bytes());
            writer.write_all(&hdr)?;
            writer.write_all(body)?;
            crc.update(&hdr);
            crc.update(body);
            *bytes_written += (9 + body.len()) as u64;
            Ok(())
        };

        for s in &self.schemas {
            let body = encode_schema_body(s.id, &s.name, &s.encoding, &s.data);
            write_summary_rec(
                &mut self.writer,
                &mut summary_crc,
                &mut self.bytes_written,
                mcap_opcode::SCHEMA,
                &body,
            )?;
        }
        for c in &self.channels {
            let body = encode_channel_body(c.id, c.schema_id, &c.topic, &c.message_encoding);
            write_summary_rec(
                &mut self.writer,
                &mut summary_crc,
                &mut self.bytes_written,
                mcap_opcode::CHANNEL,
                &body,
            )?;
        }

        // Statistics (0x0B)
        let map_byte_len = (self.channel_counts.len() * 10) as u32;
        let mut stats_body = Vec::with_capacity(46 + map_byte_len as usize);
        stats_body.extend_from_slice(&self.message_count.to_le_bytes());
        stats_body.extend_from_slice(&(self.schemas.len() as u16).to_le_bytes());
        stats_body.extend_from_slice(&(self.channels.len() as u32).to_le_bytes());
        stats_body.extend_from_slice(&0u32.to_le_bytes()); // attachment_count
        stats_body.extend_from_slice(&0u32.to_le_bytes()); // metadata_count
        stats_body.extend_from_slice(&0u32.to_le_bytes()); // chunk_count (uncompressed)
        stats_body.extend_from_slice(&self.min_log_time.unwrap_or(0).to_le_bytes());
        stats_body.extend_from_slice(&self.max_log_time.unwrap_or(0).to_le_bytes());
        stats_body.extend_from_slice(&map_byte_len.to_le_bytes());
        for (&cid, &cnt) in &self.channel_counts {
            stats_body.extend_from_slice(&cid.to_le_bytes());
            stats_body.extend_from_slice(&cnt.to_le_bytes());
        }
        write_summary_rec(
            &mut self.writer,
            &mut summary_crc,
            &mut self.bytes_written,
            mcap_opcode::STATISTICS,
            &stats_body,
        )?;

        // 3. Footer (0x02): summary_crc covers summary section + footer header + first 16 body bytes.
        let mut footer_prefix = [0u8; 25];
        footer_prefix[0] = mcap_opcode::FOOTER;
        footer_prefix[1..9].copy_from_slice(&20u64.to_le_bytes());
        footer_prefix[9..17].copy_from_slice(&summary_start.to_le_bytes());
        footer_prefix[17..25].copy_from_slice(&0u64.to_le_bytes()); // summary_offset_start = 0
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

/// Verified structural summary produced by [`validate_mcap_bytes`].
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct McapValidationSummary {
    pub file_bytes: usize,
    pub profile: String,
    pub library: String,
    pub schema_count: usize,
    pub channel_count: usize,
    pub topics: Vec<String>,
    pub message_count: u64,
    pub channel_message_counts: BTreeMap<u16, u64>,
    pub data_crc_hex: String,
    pub summary_crc_hex: String,
    pub monotonic_timestamps: bool,
    pub valid: bool,
}

fn read_mcap_string<'a>(buf: &'a [u8], pos: &mut usize) -> Result<&'a str, McapError> {
    if *pos + 4 > buf.len() {
        return Err(McapError::Truncated);
    }
    let len = u32::from_le_bytes([buf[*pos], buf[*pos + 1], buf[*pos + 2], buf[*pos + 3]]) as usize;
    *pos += 4;
    if *pos + len > buf.len() {
        return Err(McapError::Truncated);
    }
    let s = std::str::from_utf8(&buf[*pos..*pos + len])
        .map_err(|e| McapError::Codec(format!("invalid UTF-8 string: {e}")))?;
    *pos += len;
    Ok(s)
}

/// Strictly validate an uncompressed MCAP v0 byte stream:
/// verifies leading/trailing magic, `Header`, `Schema`/`Channel` references, `Message` payloads,
/// `DataEnd` IEEE CRC-32, Summary `Statistics`, and `Footer` summary CRC-32.
pub fn validate_mcap_bytes(raw: &[u8]) -> Result<McapValidationSummary, McapError> {
    // Minimum valid file: 8 (magic) + 29 (footer) + 8 (magic) = 45 B.
    if raw.len() < 45 {
        return Err(McapError::Truncated);
    }
    if raw[0..8] != MCAP_MAGIC || raw[raw.len() - 8..] != MCAP_MAGIC {
        return Err(McapError::BadMagic);
    }

    // Parse Footer from fixed tail [len - 37 .. len - 8].
    let footer_start = raw.len() - 37;
    if raw[footer_start] != mcap_opcode::FOOTER {
        return Err(McapError::InvalidRecord(
            "missing Footer opcode at tail".to_owned(),
        ));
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
        return Err(McapError::InvalidRecord(format!(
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
    ]) as usize;
    let footer_crc = u32::from_le_bytes([
        raw[footer_start + 25],
        raw[footer_start + 26],
        raw[footer_start + 27],
        raw[footer_start + 28],
    ]);
    if summary_start < 8 || summary_start > footer_start {
        return Err(McapError::InvalidRecord(
            "invalid summary_start offset in Footer".to_owned(),
        ));
    }
    if footer_crc != 0 {
        let mut h = Crc32Hasher::new();
        h.update(&raw[summary_start..footer_start + 25]);
        let computed = h.finalize();
        if computed != footer_crc {
            return Err(McapError::SummaryCrcMismatch {
                expected: footer_crc,
                got: computed,
            });
        }
    }

    // Walk Data section from offset 8 up to DataEnd.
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

    while pos < footer_start {
        if pos + 9 > footer_start {
            return Err(McapError::Truncated);
        }
        let op = raw[pos];
        let rlen = u64::from_le_bytes([
            raw[pos + 1],
            raw[pos + 2],
            raw[pos + 3],
            raw[pos + 4],
            raw[pos + 5],
            raw[pos + 6],
            raw[pos + 7],
            raw[pos + 8],
        ]) as usize;
        let body_start = pos + 9;
        let body_end = body_start.checked_add(rlen).ok_or(McapError::Truncated)?;
        if body_end > footer_start {
            return Err(McapError::Truncated);
        }
        let body = &raw[body_start..body_end];

        match op {
            mcap_opcode::HEADER => {
                let mut p = 0;
                profile = read_mcap_string(body, &mut p)?.to_owned();
                library = read_mcap_string(body, &mut p)?.to_owned();
                saw_header = true;
            }
            mcap_opcode::SCHEMA => {
                if body.len() < 2 {
                    return Err(McapError::Truncated);
                }
                let id = u16::from_le_bytes([body[0], body[1]]);
                let mut p = 2;
                let name = read_mcap_string(body, &mut p)?.to_owned();
                let _enc = read_mcap_string(body, &mut p)?;
                if !saw_data_end {
                    schemas.insert(id, name);
                }
            }
            mcap_opcode::CHANNEL => {
                if body.len() < 4 {
                    return Err(McapError::Truncated);
                }
                let id = u16::from_le_bytes([body[0], body[1]]);
                let schema_id = u16::from_le_bytes([body[2], body[3]]);
                let mut p = 4;
                let topic = read_mcap_string(body, &mut p)?.to_owned();
                let _enc = read_mcap_string(body, &mut p)?;
                if schema_id != 0 && !schemas.contains_key(&schema_id) {
                    return Err(McapError::UnknownSchema(schema_id));
                }
                if !saw_data_end {
                    channels.insert(id, (schema_id, topic));
                }
            }
            mcap_opcode::MESSAGE => {
                if body.len() < 22 {
                    return Err(McapError::Truncated);
                }
                let ch_id = u16::from_le_bytes([body[0], body[1]]);
                if !channels.contains_key(&ch_id) {
                    return Err(McapError::UnknownChannel(ch_id));
                }
                let log_time = u64::from_le_bytes([
                    body[6], body[7], body[8], body[9], body[10], body[11], body[12], body[13],
                ]);
                if message_count > 0 && log_time < last_log_time {
                    monotonic_timestamps = false;
                }
                last_log_time = log_time;
                // Verify JSON payload decodes cleanly for json channels.
                let _: Value = serde_json::from_slice(&body[22..])
                    .map_err(|e| McapError::Codec(format!("invalid message JSON: {e}")))?;
                *channel_counts.entry(ch_id).or_insert(0) += 1;
                message_count = message_count.saturating_add(1);
            }
            mcap_opcode::DATA_END => {
                if body.len() != 4 {
                    return Err(McapError::InvalidRecord(
                        "DataEnd record must be 4 bytes".to_owned(),
                    ));
                }
                data_crc_val = u32::from_le_bytes([body[0], body[1], body[2], body[3]]);
                if data_crc_val != 0 {
                    let mut h = Crc32Hasher::new();
                    h.update(&raw[0..pos]);
                    let computed = h.finalize();
                    if computed != data_crc_val {
                        return Err(McapError::DataCrcMismatch {
                            expected: data_crc_val,
                            got: computed,
                        });
                    }
                }
                saw_data_end = true;
            }
            mcap_opcode::STATISTICS => {
                if body.len() < 46 {
                    return Err(McapError::Truncated);
                }
                let stat_msgs = u64::from_le_bytes([
                    body[0], body[1], body[2], body[3], body[4], body[5], body[6], body[7],
                ]);
                if stat_msgs != message_count {
                    return Err(McapError::InvalidRecord(format!(
                        "Statistics message_count {stat_msgs} != actual {message_count}"
                    )));
                }
            }
            _ => {}
        }
        pos = body_end;
    }

    if !saw_header || !saw_data_end {
        return Err(McapError::InvalidRecord(
            "missing required Header or DataEnd record".to_owned(),
        ));
    }

    let topics: Vec<String> = channels.values().map(|(_, t)| t.clone()).collect();

    Ok(McapValidationSummary {
        file_bytes: raw.len(),
        profile,
        library,
        schema_count: schemas.len(),
        channel_count: channels.len(),
        topics,
        message_count,
        channel_message_counts: channel_counts,
        data_crc_hex: format!("0x{data_crc_val:08X}"),
        summary_crc_hex: format!("0x{footer_crc:08X}"),
        monotonic_timestamps,
        valid: true,
    })
}

pub fn validate_mcap_file(path: impl AsRef<Path>) -> Result<McapValidationSummary, McapError> {
    let raw = fs::read(path)?;
    validate_mcap_bytes(&raw)
}

// ---------------------------------------------------------------------------
// Foxglove JSON Message Builders (shared by `.mcap` export & `foxglove.sdk.v1` WS)
// ---------------------------------------------------------------------------

fn ts_obj(t_ns: u64) -> Value {
    json!({
        "sec": t_ns / 1_000_000_000,
        "nsec": t_ns % 1_000_000_000,
    })
}

fn yaw_deg_to_quat_z(yaw_deg: f64) -> (f64, f64) {
    let half = yaw_deg.to_radians() * 0.5;
    (half.sin(), half.cos())
}

/// Build a `foxglove.JointStates` JSON object for all 12 revolute URDF joints (positions in rad).
pub fn build_joint_states_json(snap: &RobotSnapshot, t_ns: u64) -> Value {
    let neck_yaw = snap.head.yaw_deg.unwrap_or(0.0);
    let neck_pitch = snap.head.pitch_deg.unwrap_or(0.0);
    let rq = snap.right_arm.q_deg.unwrap_or([0.0; 5]);
    let lq = snap.left_arm.q_deg.unwrap_or([0.0; 5]);
    let rdq = snap.right_arm.dq_deg_s.unwrap_or([0.0; 5]);
    let ldq = snap.left_arm.dq_deg_s.unwrap_or([0.0; 5]);

    let pos_deg = [
        neck_yaw, neck_pitch, rq[0], rq[1], rq[2], rq[3], rq[4], lq[0], lq[1], lq[2], lq[3], lq[4],
    ];
    let vel_deg = [
        0.0, 0.0, rdq[0], rdq[1], rdq[2], rdq[3], rdq[4], ldq[0], ldq[1], ldq[2], ldq[3], ldq[4],
    ];

    let position: Vec<f64> = pos_deg.iter().map(|d| d.to_radians()).collect();
    let velocity: Vec<f64> = vel_deg.iter().map(|d| d.to_radians()).collect();
    let effort = vec![0.0_f64; 12];

    json!({
        "timestamp": ts_obj(t_ns),
        "name": MCAP_URDF_JOINT_NAMES,
        "position": position,
        "velocity": velocity,
        "effort": effort,
    })
}

/// Build a `foxglove.FrameTransforms` JSON object (`odom->base_link`, `head_camera_optical_frame`,
/// `r_tcp`, `l_tcp`) in meters matching `rwc_h1a.urdf`.
pub fn build_frame_transforms_json(snap: &RobotSnapshot, t_ns: u64) -> Value {
    let ts = ts_obj(t_ns);
    let (qz, qw) = yaw_deg_to_quat_z(snap.base.odom_yaw_deg);
    let r_tcp = snap.right_arm.tcp_mm.unwrap_or([88.6, 158.1, 425.2]);
    let l_tcp = snap.left_arm.tcp_mm.unwrap_or([-88.6, 158.1, 425.2]);

    json!({
        "transforms": [
            {
                "timestamp": ts,
                "parent_frame_id": "odom",
                "child_frame_id": "base_link",
                "translation": {
                    "x": snap.base.odom_x_mm / 1000.0,
                    "y": snap.base.odom_y_mm / 1000.0,
                    "z": 0.0
                },
                "rotation": { "x": 0.0, "y": 0.0, "z": qz, "w": qw }
            },
            {
                "timestamp": ts,
                "parent_frame_id": "base_link",
                "child_frame_id": "head_camera_optical_frame",
                "translation": { "x": 0.047, "y": 0.046, "z": 0.779 },
                "rotation": { "x": -0.5, "y": 0.5, "z": -0.5, "w": 0.5 }
            },
            {
                "timestamp": ts,
                "parent_frame_id": "base_link",
                "child_frame_id": "r_tcp",
                "translation": {
                    "x": r_tcp[0] / 1000.0,
                    "y": r_tcp[1] / 1000.0,
                    "z": r_tcp[2] / 1000.0
                },
                "rotation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
            },
            {
                "timestamp": ts,
                "parent_frame_id": "base_link",
                "child_frame_id": "l_tcp",
                "translation": {
                    "x": l_tcp[0] / 1000.0,
                    "y": l_tcp[1] / 1000.0,
                    "z": l_tcp[2] / 1000.0
                },
                "rotation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
            }
        ]
    })
}

/// Build a `foxglove.CompressedImage` JSON object from raw JPEG bytes.
pub fn build_compressed_image_json(jpeg_bytes: &[u8], t_ns: u64) -> Value {
    json!({
        "timestamp": ts_obj(t_ns),
        "frame_id": "head_camera_optical_frame",
        "data": encode_base64_std(jpeg_bytes),
        "format": "jpeg",
    })
}

/// Build a `foxglove.LaserScan` JSON object mapping `guard-board`'s `FREE[16]` 22.5-deg bins.
pub fn build_guard_scan_json(free_16_mm: &[u16; 16], t_ns: u64) -> Value {
    let ranges: Vec<f64> = free_16_mm
        .iter()
        .map(|&mm| f64::from(mm) / 1000.0)
        .collect();
    let intensities = vec![1.0_f64; 16];
    let end_angle = 15.0 * std::f64::consts::FRAC_PI_8;
    json!({
        "timestamp": ts_obj(t_ns),
        "frame_id": "base_link",
        "pose": {
            "position": { "x": 0.0, "y": 0.0, "z": 0.14 },
            "orientation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
        },
        "start_angle": 0.0,
        "end_angle": end_angle,
        "ranges": ranges,
        "intensities": intensities,
    })
}

/// Synthesize nominal `FREE[16]` clearance bins (mm) for host simulation snapshots.
pub fn sim_guard_free16_mm(snap: &RobotSnapshot) -> [u16; 16] {
    let mut bins = [1020u16; 16];
    // Front sector (+Y = 90 deg = bin 4) reflects tabletop distance (~420 mm).
    bins[3] = 520;
    bins[4] = 420;
    bins[5] = 520;
    if snap.safety_state == SafetyStateName::EStopped {
        bins[4] = 200;
    }
    bins
}

/// Build a `foxglove.Log` JSON object (`level`: 1=DEBUG, 2=INFO, 3=WARNING, 4=ERROR, 5=FATAL).
pub fn build_vetbook_log_json(level: u8, name: &str, message: &str, t_ns: u64) -> Value {
    json!({
        "timestamp": ts_obj(t_ns),
        "level": level,
        "message": message,
        "name": name,
        "file": "vetbook",
        "line": 0,
    })
}

fn build_joint_states_from_rwcrec(rec: &RwcRecRecord, t_ns: u64) -> Value {
    let rq = rec.right_q_deg.unwrap_or([0.0; 5]);
    let lq = rec.left_q_deg.unwrap_or([0.0; 5]);
    let pos_deg = [
        0.0, 0.0, rq[0], rq[1], rq[2], rq[3], rq[4], lq[0], lq[1], lq[2], lq[3], lq[4],
    ];
    let position: Vec<f64> = pos_deg.iter().map(|d| d.to_radians()).collect();
    json!({
        "timestamp": ts_obj(t_ns),
        "name": MCAP_URDF_JOINT_NAMES,
        "position": position,
        "velocity": vec![0.0_f64; 12],
        "effort": vec![0.0_f64; 12],
    })
}

fn build_tf_from_rwcrec(rec: &RwcRecRecord, t_ns: u64) -> Value {
    let ts = ts_obj(t_ns);
    let r_tcp = rec.right_tcp_mm.unwrap_or([88.6, 158.1, 425.2]);
    json!({
        "transforms": [
            {
                "timestamp": ts,
                "parent_frame_id": "odom",
                "child_frame_id": "base_link",
                "translation": { "x": 0.0, "y": 0.0, "z": 0.0 },
                "rotation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
            },
            {
                "timestamp": ts,
                "parent_frame_id": "base_link",
                "child_frame_id": "head_camera_optical_frame",
                "translation": { "x": 0.047, "y": 0.046, "z": 0.779 },
                "rotation": { "x": -0.5, "y": 0.5, "z": -0.5, "w": 0.5 }
            },
            {
                "timestamp": ts,
                "parent_frame_id": "base_link",
                "child_frame_id": "r_tcp",
                "translation": {
                    "x": r_tcp[0] / 1000.0,
                    "y": r_tcp[1] / 1000.0,
                    "z": r_tcp[2] / 1000.0
                },
                "rotation": { "x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0 }
            }
        ]
    })
}

/// Summary returned by [`rwcrec_to_mcap`] and [`export_sim_mcap`].
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct McapExportReport {
    pub out_path: String,
    pub source_records: usize,
    pub validation: McapValidationSummary,
}

/// Convert a CRC-32 verified binary `.rwcrec` flight recording into a standard uncompressed
/// Foxglove Studio `.mcap` file (registering all 5 official channels and self-validating output).
pub fn rwcrec_to_mcap(
    in_rwcrec: impl AsRef<Path>,
    out_mcap: impl AsRef<Path>,
) -> Result<McapExportReport, McapError> {
    let replayer = BinaryReplayer::open(in_rwcrec)?;
    let out_ref = out_mcap.as_ref();
    let mut writer = McapWriter::create(out_ref, "")?;
    writer.register_default_foxglove_channels()?;

    let mut last_state = None;
    for rec in replayer.records() {
        let t_ns = rec.t_us.saturating_mul(1_000);
        let js = build_joint_states_from_rwcrec(rec, t_ns);
        writer.write_json_message(foxglove_channel::JOINT_STATES, t_ns, &js)?;

        let tf = build_tf_from_rwcrec(rec, t_ns);
        writer.write_json_message(foxglove_channel::FRAME_TRANSFORMS, t_ns, &tf)?;

        let mut free16 = [1020u16; 16];
        free16[3] = 520;
        free16[4] = if (rec.fault_bits & fault_bits::ESTOP) != 0 {
            200
        } else {
            420
        };
        free16[5] = 520;
        let scan = build_guard_scan_json(&free16, t_ns);
        writer.write_json_message(foxglove_channel::GUARD_SCAN, t_ns, &scan)?;

        let state_changed = last_state != Some(rec.safety_state);
        last_state = Some(rec.safety_state);
        if state_changed || rec.event_marker.is_some() || rec.fault_bits != 0 {
            let level = if rec.safety_state == SafetyStateName::EStopped
                || (rec.fault_bits & fault_bits::ESTOP) != 0
            {
                5
            } else if rec.fault_bits != 0 {
                3
            } else {
                2
            };
            let mut faults = Vec::new();
            if rec.fault_bits & fault_bits::ESTOP != 0 {
                faults.push("estop");
            }
            if rec.fault_bits & fault_bits::FAULT_STATE != 0 {
                faults.push("fault_state");
            }
            if rec.fault_bits & fault_bits::LINK_ERROR != 0 {
                faults.push("link_error");
            }
            if rec.fault_bits & fault_bits::STALE_FEEDBACK != 0 {
                faults.push("stale_feedback");
            }
            if rec.fault_bits & fault_bits::SAFETY_FLAG_ACTIVE != 0 {
                faults.push("safety_flag_active");
            }
            let msg = format!(
                "tick={} state={:?} marker={:?} faults={:?}",
                rec.tick, rec.safety_state, rec.event_marker, faults
            );
            let log_val = build_vetbook_log_json(level, "rwc.rwcrec", &msg, t_ns);
            writer.write_json_message(foxglove_channel::VETBOOK_LOG, t_ns, &log_val)?;
        }
    }

    let (_w, _bytes) = writer.finish()?;
    let validation = validate_mcap_file(out_ref)?;
    Ok(McapExportReport {
        out_path: out_ref.display().to_string(),
        source_records: replayer.records().len(),
        validation,
    })
}

/// Generate a deterministic host-simulated `.mcap` recording covering all 5 Foxglove channels
/// (`/joint_states`, `/tf`, `/head/image/compressed` when `sample_jpeg` is provided,
/// `/guard/scan`, and `/vetbook/log`).
pub fn export_sim_mcap(
    out_mcap: impl AsRef<Path>,
    hz: u32,
    sample_jpeg: Option<&[u8]>,
) -> Result<McapExportReport, McapError> {
    let hz = hz.clamp(50, 1000);
    let dt = 1.0 / f64::from(hz);
    let mut ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        hz,
    );
    ctrl.connect()
        .map_err(|e| McapError::Codec(format!("sim connect: {e}")))?;
    let _ = ctrl.handle_command(ControlCommand::Arm);
    let _ = ctrl.handle_command(ControlCommand::MoveArmPose {
        side: Side::Right,
        pose: "ready".to_owned(),
        speed_deg_s: 45.0,
    });

    let out_ref = out_mcap.as_ref();
    let mut writer = McapWriter::create(out_ref, "")?;
    writer.register_default_foxglove_channels()?;

    let mut vetbook = Vetbook::new();
    vetbook.mark_healthy(SubsystemId::RightArm, 0);

    let total_ticks = 40usize;
    for tick in 0..total_ticks {
        if tick > 0 {
            let _ = ctrl.step_once(dt);
        }
        if tick == 30 {
            let _ = ctrl.handle_command(ControlCommand::StopAll {
                reason: "sim_mcap_estop".to_owned(),
            });
            vetbook.record_incident(
                SubsystemId::SafetyGuard,
                IncidentKind::Estop,
                IncidentSeverity::Critical,
                0.0,
                ctrl.snapshot().t_us,
            );
        }
        let snap = ctrl.snapshot();
        let t_ns = snap.t_us.saturating_mul(1_000);

        writer.write_json_message(
            foxglove_channel::JOINT_STATES,
            t_ns,
            &build_joint_states_json(&snap, t_ns),
        )?;
        writer.write_json_message(
            foxglove_channel::FRAME_TRANSFORMS,
            t_ns,
            &build_frame_transforms_json(&snap, t_ns),
        )?;
        let free16 = sim_guard_free16_mm(&snap);
        writer.write_json_message(
            foxglove_channel::GUARD_SCAN,
            t_ns,
            &build_guard_scan_json(&free16, t_ns),
        )?;
        if let Some(jpeg) = sample_jpeg {
            if tick % 10 == 0 {
                writer.write_json_message(
                    foxglove_channel::COMPRESSED_IMAGE,
                    t_ns,
                    &build_compressed_image_json(jpeg, t_ns),
                )?;
            }
        }
        if tick == 0 || tick == 30 {
            let (lvl, msg) = if tick == 30 {
                (5u8, "E-STOP engaged (sim_mcap_estop)")
            } else {
                (2u8, "RWC-H1A host-simulation MCAP recording started")
            };
            writer.write_json_message(
                foxglove_channel::VETBOOK_LOG,
                t_ns,
                &build_vetbook_log_json(lvl, "rwc.vetbook", msg, t_ns),
            )?;
        }
    }

    let (_w, _bytes) = writer.finish()?;
    let validation = validate_mcap_file(out_ref)?;
    Ok(McapExportReport {
        out_path: out_ref.display().to_string(),
        source_records: total_ticks,
        validation,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::loop_ctrl::DEFAULT_HZ;
    use crate::recorder::{BinaryRecorder, RwcRecHeader};
    use std::path::PathBuf;

    #[test]
    fn incremental_crc32_matches_rwc_proto_crc32_exactly() {
        let data = b"RealWorldClaw MCAP v0 deterministic checksum test payload 0123456789";
        let mut h = Crc32Hasher::new();
        h.update(&data[..11]);
        h.update(&data[11..37]);
        h.update(&data[37..]);
        assert_eq!(h.finalize(), rwc_proto::crc32(data));
        assert_eq!(Crc32Hasher::new().finalize(), rwc_proto::crc32(b""));
    }

    #[test]
    fn mcap_writer_produces_valid_v0_stream_matches_urdf_and_rejects_corruption() {
        // Cross-check exact 12 revolute URDF names when running inside the repository.
        let urdf_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../../../hardware/humanoid-a/description/rwc_h1a.urdf");
        if let Ok(xml) = fs::read_to_string(&urdf_path) {
            for jname in MCAP_URDF_JOINT_NAMES {
                let needle = format!("name=\"{jname}\" type=\"revolute\"");
                assert!(xml.contains(&needle), "URDF missing {needle}");
            }
        }

        let base = std::env::temp_dir().join(format!("rwc-mcap-unit-{}", std::process::id()));
        let mcap_path = base.join("sim.mcap");
        let _ = fs::remove_dir_all(&base);

        // Minimal valid JPEG SOI..EOI bytes for `/head/image/compressed` test.
        let mini_jpeg = [0xFFu8, 0xD8, 0xFF, 0xE0, 0x00, 0x02, 0xFF, 0xD9];
        let rep = export_sim_mcap(&mcap_path, DEFAULT_HZ, Some(&mini_jpeg)).unwrap();
        assert!(rep.validation.valid);
        assert_eq!(rep.validation.schema_count, 5);
        assert_eq!(rep.validation.channel_count, 5);
        assert!(rep.validation.monotonic_timestamps);
        assert_eq!(rep.validation.channel_message_counts.len(), 5);
        assert!(rep.validation.topics.iter().any(|t| t == "/joint_states"));
        assert!(rep.validation.topics.iter().any(|t| t == "/tf"));
        assert!(rep
            .validation
            .topics
            .iter()
            .any(|t| t == "/head/image/compressed"));
        assert!(rep.validation.topics.iter().any(|t| t == "/guard/scan"));
        assert!(rep.validation.topics.iter().any(|t| t == "/vetbook/log"));

        let raw = fs::read(&mcap_path).unwrap();
        assert_eq!(&raw[0..8], &MCAP_MAGIC);
        assert_eq!(&raw[raw.len() - 8..], &MCAP_MAGIC);

        // Flip 1 byte in the Data section -> must fail DataCrcMismatch!
        let mut bad_data = raw.clone();
        bad_data[120] ^= 0x01;
        assert!(matches!(
            validate_mcap_bytes(&bad_data),
            Err(McapError::DataCrcMismatch { .. }
                | McapError::Codec(_)
                | McapError::InvalidRecord(_)
                | McapError::Truncated)
        ));

        // Flip 1 byte in the Summary section -> must fail SummaryCrcMismatch!
        let mut bad_summary = raw.clone();
        let idx = bad_summary.len() - 42;
        bad_summary[idx] ^= 0x80;
        assert!(matches!(
            validate_mcap_bytes(&bad_summary),
            Err(McapError::SummaryCrcMismatch { .. })
        ));

        // Corrupt trailing magic -> must fail BadMagic!
        let mut bad_magic = raw;
        let last = bad_magic.len() - 1;
        bad_magic[last] ^= 0xFF;
        assert!(matches!(
            validate_mcap_bytes(&bad_magic),
            Err(McapError::BadMagic)
        ));

        let _ = fs::remove_dir_all(&base);
    }

    #[test]
    fn rwcrec_to_mcap_converts_verified_flight_recording_end_to_end() {
        let base = std::env::temp_dir().join(format!("rwc-rec2mcap-{}", std::process::id()));
        let rec_path = base.join("flight.rwcrec");
        let mcap_path = base.join("flight.mcap");
        let _ = fs::remove_dir_all(&base);

        let dt = 1.0 / f64::from(DEFAULT_HZ);
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            DEFAULT_HZ,
        );
        ctrl.connect().unwrap();
        let hdr = RwcRecHeader::from_snapshot(&ctrl.snapshot(), "mcap conversion test");
        let mut rec = BinaryRecorder::create(&rec_path, &hdr).unwrap();
        let _ = ctrl.handle_command(ControlCommand::Arm);
        rec.write_snapshot(
            0,
            &ctrl.snapshot(),
            Some(ControlCommand::Arm),
            Some("arm".to_owned()),
        )
        .unwrap();
        for tick in 1..=25u64 {
            ctrl.step_once(dt).unwrap();
            if tick == 20 {
                let stop_cmd = ControlCommand::StopAll {
                    reason: "mcap_test_estop".to_owned(),
                };
                let _ = ctrl.handle_command(stop_cmd.clone());
                rec.write_snapshot(
                    tick,
                    &ctrl.snapshot(),
                    Some(stop_cmd),
                    Some("estop".to_owned()),
                )
                .unwrap();
            } else {
                rec.write_snapshot(tick, &ctrl.snapshot(), None, None)
                    .unwrap();
            }
        }
        let (_w, count) = rec.finish().unwrap();
        assert_eq!(count, 26);

        let exp = rwcrec_to_mcap(&rec_path, &mcap_path).unwrap();
        assert_eq!(exp.source_records, 26);
        assert!(exp.validation.valid);
        assert_eq!(exp.validation.schema_count, 5);
        assert_eq!(exp.validation.channel_count, 5);
        assert!(exp.validation.monotonic_timestamps);
        // 26 joint_states + 26 tf + 26 guard_scan + >= 2 log entries
        assert!(exp.validation.message_count >= 26 * 3 + 2);

        let _ = fs::remove_dir_all(&base);
    }
}
