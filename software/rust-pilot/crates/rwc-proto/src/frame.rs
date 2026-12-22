//! Wire framing, message types, flags, error codes, and `LIST_PORTS` UTF-8 budget encoder.
//!
//! Decoded frame layout (all multi-byte fields little-endian):
//! `ver(1) type(1) flags(1) seq(2) ref(2) len(2) payload(len) crc32(4)`
//! Wire layout: `COBS(decoded) || 0x00`.

use std::fmt;

use crate::cobs;
use crate::crc::crc32;
use crate::manifest::PortKind;
use crate::mpack::{self, MpVal, PackError};
use crate::truncate_utf8;

pub const PROTO_VER: u8 = 0x02;
pub const SUPPORTED_VERSIONS: &[&str] = &["2.1", "2.0"];
pub const MAX_FRAME: usize = 1024;
pub const HDR_LEN: usize = 9;
pub const CRC_LEN: usize = 4;
pub const MAX_PAYLOAD: usize = MAX_FRAME - HDR_LEN - CRC_LEN;
pub const MAX_WIRE: usize = cobs::max_encoded_len(MAX_FRAME) + 1;

/// Frame flag bits (RWC module standard v2 section 8.2).
pub mod flags {
    pub const ACK_REQ: u8 = 0x01;
    pub const MORE: u8 = 0x02;
    pub const FINAL: u8 = 0x04;
}

/// Wire message type opcodes matching `h-core/src/proto.hpp` and `rwc_h1a/proto/frame.py`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum MsgType {
    Hello = 0x01,
    HelloAck = 0x02,
    Ping = 0x03,
    Pong = 0x04,
    ListPorts = 0x10,
    Ports = 0x11,
    GetIdentity = 0x12,
    Identity = 0x13,
    PutManifest = 0x14,
    ManifestAck = 0x15,
    Read = 0x20,
    ReadResult = 0x21,
    Invoke = 0x22,
    InvokeAck = 0x23,
    ActionDone = 0x24,
    Subscribe = 0x25,
    SubAck = 0x26,
    Unsubscribe = 0x27,
    StopAll = 0x28,
    Telemetry = 0x30,
    Event = 0x31,
    PortCtrl = 0x40,
    LimitsGet = 0x50,
    Limits = 0x51,
    LimitsLower = 0x52,
    FwBegin = 0x60,
    FwData = 0x61,
    FwEnd = 0x62,
    Error = 0x7E,
}

impl MsgType {
    pub fn from_u8(v: u8) -> Option<Self> {
        Some(match v {
            0x01 => Self::Hello,
            0x02 => Self::HelloAck,
            0x03 => Self::Ping,
            0x04 => Self::Pong,
            0x10 => Self::ListPorts,
            0x11 => Self::Ports,
            0x12 => Self::GetIdentity,
            0x13 => Self::Identity,
            0x14 => Self::PutManifest,
            0x15 => Self::ManifestAck,
            0x20 => Self::Read,
            0x21 => Self::ReadResult,
            0x22 => Self::Invoke,
            0x23 => Self::InvokeAck,
            0x24 => Self::ActionDone,
            0x25 => Self::Subscribe,
            0x26 => Self::SubAck,
            0x27 => Self::Unsubscribe,
            0x28 => Self::StopAll,
            0x30 => Self::Telemetry,
            0x31 => Self::Event,
            0x40 => Self::PortCtrl,
            0x50 => Self::LimitsGet,
            0x51 => Self::Limits,
            0x52 => Self::LimitsLower,
            0x60 => Self::FwBegin,
            0x61 => Self::FwData,
            0x62 => Self::FwEnd,
            0x7E => Self::Error,
            _ => return None,
        })
    }

    pub const fn as_u8(self) -> u8 {
        self as u8
    }
}

/// Protocol error codes matching `rwc::Err`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum ErrCode {
    Ok = 0,
    Frame = 1,
    Version = 2,
    Unsupported = 3,
    Payload = 4,
    NoPort = 5,
    NoModule = 6,
    NotReady = 7,
    UnknownItem = 8,
    Permission = 9,
    Clamped = 10,
    Limit = 11,
    Busy = 12,
    Timeout = 13,
    Bus = 14,
    Budget = 15,
    Overcurrent = 16,
    IdInvalid = 17,
    ManifestMissing = 18,
    ManifestMismatch = 19,
    SafeStop = 20,
    Confirm = 21,
    Resource = 22,
    Internal = 23,
    Blocked = 24,
}

impl ErrCode {
    pub fn from_u8(c: u8) -> Option<Self> {
        Some(match c {
            0 => Self::Ok,
            1 => Self::Frame,
            2 => Self::Version,
            3 => Self::Unsupported,
            4 => Self::Payload,
            5 => Self::NoPort,
            6 => Self::NoModule,
            7 => Self::NotReady,
            8 => Self::UnknownItem,
            9 => Self::Permission,
            10 => Self::Clamped,
            11 => Self::Limit,
            12 => Self::Busy,
            13 => Self::Timeout,
            14 => Self::Bus,
            15 => Self::Budget,
            16 => Self::Overcurrent,
            17 => Self::IdInvalid,
            18 => Self::ManifestMissing,
            19 => Self::ManifestMismatch,
            20 => Self::SafeStop,
            21 => Self::Confirm,
            22 => Self::Resource,
            23 => Self::Internal,
            24 => Self::Blocked,
            _ => return None,
        })
    }

    pub const fn name(self) -> &'static str {
        match self {
            Self::Ok => "OK",
            Self::Frame => "E_FRAME",
            Self::Version => "E_VERSION",
            Self::Unsupported => "E_UNSUPPORTED",
            Self::Payload => "E_PAYLOAD",
            Self::NoPort => "E_NO_PORT",
            Self::NoModule => "E_NO_MODULE",
            Self::NotReady => "E_NOT_READY",
            Self::UnknownItem => "E_UNKNOWN_ITEM",
            Self::Permission => "E_PERMISSION",
            Self::Clamped => "W_CLAMPED",
            Self::Limit => "E_LIMIT",
            Self::Busy => "E_BUSY",
            Self::Timeout => "E_TIMEOUT",
            Self::Bus => "E_BUS",
            Self::Budget => "E_BUDGET",
            Self::Overcurrent => "E_OVERCURRENT",
            Self::IdInvalid => "E_ID_INVALID",
            Self::ManifestMissing => "E_MANIFEST_MISSING",
            Self::ManifestMismatch => "E_MANIFEST_MISMATCH",
            Self::SafeStop => "E_SAFE_STOP",
            Self::Confirm => "E_CONFIRM",
            Self::Resource => "E_RESOURCE",
            Self::Internal => "E_INTERNAL",
            Self::Blocked => "E_BLOCKED",
        }
    }
}

/// Decoded 9-byte frame header.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct FrameHdr {
    pub ver: u8,
    pub msg_type: u8,
    pub flags: u8,
    pub seq: u16,
    pub rref: u16,
    pub len: u16,
}

/// Frame with decoded MessagePack map payload.
#[derive(Debug, Clone, PartialEq)]
pub struct Frame {
    pub ver: u8,
    pub msg_type: u8,
    pub flags: u8,
    pub seq: u16,
    pub rref: u16,
    pub payload: MpVal,
}

impl Frame {
    pub fn new(msg_type: MsgType, seq: u16, rref: u16, flags: u8, payload: MpVal) -> Self {
        Self {
            ver: PROTO_VER,
            msg_type: msg_type.as_u8(),
            flags,
            seq,
            rref,
            payload,
        }
    }

    pub fn kind(&self) -> Option<MsgType> {
        MsgType::from_u8(self.msg_type)
    }

    pub fn to_wire(&self) -> Result<Vec<u8>, FrameError> {
        let body = mpack::pack(&self.payload).map_err(FrameError::Pack)?;
        frame_build_with_ver(
            self.ver,
            self.msg_type,
            self.flags,
            self.seq,
            self.rref,
            &body,
        )
    }
}

/// Frame encoding/decoding error.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FrameError {
    TooShort,
    TooLarge(usize),
    LengthMismatch { declared: usize, actual: usize },
    BadCrc { expected: u32, actual: u32 },
    Pack(PackError),
    PayloadNotMap,
    Cobs(cobs::CobsError),
    BufferTooSmall,
}

impl fmt::Display for FrameError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::TooShort => f.write_str("frame shorter than minimum 13 bytes"),
            Self::TooLarge(n) => write!(f, "frame length {n} exceeds MAX_FRAME ({MAX_FRAME})"),
            Self::LengthMismatch { declared, actual } => {
                write!(
                    f,
                    "frame header len {declared} does not match payload {actual}"
                )
            }
            Self::BadCrc { expected, actual } => {
                write!(
                    f,
                    "frame CRC32 mismatch: expected 0x{expected:08x}, got 0x{actual:08x}"
                )
            }
            Self::Pack(e) => write!(f, "payload MessagePack error: {e}"),
            Self::PayloadNotMap => f.write_str("frame payload must be a MessagePack map"),
            Self::Cobs(e) => write!(f, "COBS error: {e}"),
            Self::BufferTooSmall => f.write_str("output wire buffer too small"),
        }
    }
}

impl std::error::Error for FrameError {}

/// Build a COBS-framed wire packet (including trailing `0x00`) with `PROTO_VER`.
pub fn frame_build(
    msg_type: u8,
    flags: u8,
    seq: u16,
    rref: u16,
    payload: &[u8],
) -> Result<Vec<u8>, FrameError> {
    frame_build_with_ver(PROTO_VER, msg_type, flags, seq, rref, payload)
}

/// Build a COBS-framed wire packet with an explicit protocol version byte.
pub fn frame_build_with_ver(
    ver: u8,
    msg_type: u8,
    flags: u8,
    seq: u16,
    rref: u16,
    payload: &[u8],
) -> Result<Vec<u8>, FrameError> {
    let mut wire = vec![0u8; MAX_WIRE];
    let n = frame_build_into(ver, msg_type, flags, seq, rref, payload, &mut wire)?;
    wire.truncate(n);
    Ok(wire)
}

/// Zero-allocation wire frame builder (including trailing `0x00`).
pub fn frame_build_into(
    ver: u8,
    msg_type: u8,
    flags: u8,
    seq: u16,
    rref: u16,
    payload: &[u8],
    wire: &mut [u8],
) -> Result<usize, FrameError> {
    let n = HDR_LEN + payload.len() + CRC_LEN;
    if n > MAX_FRAME {
        return Err(FrameError::TooLarge(n));
    }
    if wire.len() < n + n / 254 + 3 {
        return Err(FrameError::BufferTooSmall);
    }
    let mut raw = [0u8; MAX_FRAME];
    raw[0] = ver;
    raw[1] = msg_type;
    raw[2] = flags;
    raw[3..5].copy_from_slice(&seq.to_le_bytes());
    raw[5..7].copy_from_slice(&rref.to_le_bytes());
    raw[7..9].copy_from_slice(&(payload.len() as u16).to_le_bytes());
    if !payload.is_empty() {
        raw[HDR_LEN..HDR_LEN + payload.len()].copy_from_slice(payload);
    }
    let c = crc32(&raw[..HDR_LEN + payload.len()]);
    raw[HDR_LEN + payload.len()..n].copy_from_slice(&c.to_le_bytes());
    let m = cobs::encode_into(&raw[..n], wire).map_err(FrameError::Cobs)?;
    wire[m] = 0x00;
    Ok(m + 1)
}

/// Parse a COBS-decoded raw frame into its header and raw payload slice, verifying CRC-32.
pub fn frame_parse_raw(raw: &[u8]) -> Result<(FrameHdr, &[u8]), FrameError> {
    if raw.len() < HDR_LEN + CRC_LEN {
        return Err(FrameError::TooShort);
    }
    if raw.len() > MAX_FRAME {
        return Err(FrameError::TooLarge(raw.len()));
    }
    let hdr = FrameHdr {
        ver: raw[0],
        msg_type: raw[1],
        flags: raw[2],
        seq: u16::from_le_bytes([raw[3], raw[4]]),
        rref: u16::from_le_bytes([raw[5], raw[6]]),
        len: u16::from_le_bytes([raw[7], raw[8]]),
    };
    let declared = usize::from(hdr.len);
    let actual = raw.len() - HDR_LEN - CRC_LEN;
    if declared != actual {
        return Err(FrameError::LengthMismatch { declared, actual });
    }
    let expected = u32::from_le_bytes([
        raw[raw.len() - 4],
        raw[raw.len() - 3],
        raw[raw.len() - 2],
        raw[raw.len() - 1],
    ]);
    let computed = crc32(&raw[..raw.len() - CRC_LEN]);
    if computed != expected {
        return Err(FrameError::BadCrc {
            expected,
            actual: computed,
        });
    }
    Ok((hdr, &raw[HDR_LEN..HDR_LEN + declared]))
}

/// Parse a COBS-decoded raw frame and unpack its MessagePack map payload.
pub fn frame_parse(raw: &[u8]) -> Result<Frame, FrameError> {
    let (hdr, pl) = frame_parse_raw(raw)?;
    let payload = if pl.is_empty() {
        MpVal::empty_map()
    } else {
        mpack::unpack(pl).map_err(FrameError::Pack)?
    };
    if !payload.is_map() {
        return Err(FrameError::PayloadNotMap);
    }
    Ok(Frame {
        ver: hdr.ver,
        msg_type: hdr.msg_type,
        flags: hdr.flags,
        seq: hdr.seq,
        rref: hdr.rref,
        payload,
    })
}

/// Port descriptor used by `encode_ports_payload`.
#[derive(Debug, Clone)]
pub struct PortSummary {
    pub port: u8,
    pub kind: PortKind,
    pub state: String,
    pub detail: String,
    pub parent: Option<u8>,
    pub identity: Option<PortIdentityBrief>,
}

#[derive(Debug, Clone)]
pub struct PortIdentityBrief {
    pub model: String,
    pub vid: u16,
    pub pid: u16,
    pub serial: u32,
    pub digest: [u8; 8],
}

/// Core status block included inside `PORTS` response.
#[derive(Debug, Clone)]
pub struct CoreStatus {
    pub vbat: f64,
    pub estop: bool,
    pub safe_stop: Vec<String>,
    pub frame_errors: u32,
}

/// Encode a `PORTS` MessagePack payload guaranteed to fit inside `MAX_PAYLOAD` (1011 B),
/// matching `Core::h_list_ports` in `h-core/src/core.cpp` (two-pass UTF-8 boundary trimming).
pub fn encode_ports_payload(
    ports: &[PortSummary],
    core: &CoreStatus,
) -> Result<Vec<u8>, FrameError> {
    const MAX_DETAIL_FIELD: usize = 95;
    let build = |include_detail: bool, max_detail: usize| -> Result<Vec<u8>, FrameError> {
        let mut p_arr = Vec::with_capacity(ports.len());
        for p in ports {
            let mut entries = Vec::with_capacity(10);
            entries.push((MpVal::from("port"), MpVal::from(p.port)));
            entries.push((MpVal::from("kind"), MpVal::from(p.kind.as_str())));
            entries.push((MpVal::from("state"), MpVal::from(p.state.as_str())));
            if include_detail && !p.detail.is_empty() && max_detail > 0 {
                let cap = max_detail.min(MAX_DETAIL_FIELD);
                let trimmed = truncate_utf8(&p.detail, cap);
                if !trimmed.is_empty() {
                    entries.push((MpVal::from("detail"), MpVal::from(trimmed)));
                }
            }
            if let Some(par) = p.parent {
                entries.push((MpVal::from("parent"), MpVal::from(par)));
            }
            if let Some(id) = &p.identity {
                entries.push((MpVal::from("model"), MpVal::from(id.model.as_str())));
                entries.push((MpVal::from("vid"), MpVal::from(id.vid)));
                entries.push((MpVal::from("pid"), MpVal::from(id.pid)));
                entries.push((MpVal::from("serial"), MpVal::from(id.serial)));
                entries.push((MpVal::from("digest"), MpVal::Bin(id.digest.to_vec())));
            }
            p_arr.push(MpVal::Map(entries));
        }
        let mut safe_sorted = core.safe_stop.clone();
        safe_sorted.sort();
        let root = MpVal::Map(vec![
            (MpVal::from("ports"), MpVal::Arr(p_arr)),
            (
                MpVal::from("core"),
                MpVal::Map(vec![
                    (MpVal::from("vbat"), MpVal::from(core.vbat)),
                    (MpVal::from("estop"), MpVal::from(core.estop)),
                    (
                        MpVal::from("safe_stop"),
                        MpVal::Arr(safe_sorted.into_iter().map(MpVal::Str).collect()),
                    ),
                    (MpVal::from("frame_errors"), MpVal::from(core.frame_errors)),
                ]),
            ),
        ]);
        mpack::pack(&root).map_err(FrameError::Pack)
    };

    let full = build(true, MAX_DETAIL_FIELD)?;
    if full.len() <= MAX_PAYLOAD {
        return Ok(full);
    }
    let ndet = ports.iter().filter(|p| !p.detail.is_empty()).count();
    let base = build(false, 0)?.len();
    let per = if ndet > 0 && base < MAX_PAYLOAD {
        (MAX_PAYLOAD - base) / ndet
    } else {
        0
    };
    let cap = per.saturating_sub(9); // "detail" key (7 B) + str8 header (2 B)
    let trimmed = build(cap > 0, cap)?;
    if trimmed.len() > MAX_PAYLOAD {
        return Err(FrameError::TooLarge(HDR_LEN + trimmed.len() + CRC_LEN));
    }
    Ok(trimmed)
}
