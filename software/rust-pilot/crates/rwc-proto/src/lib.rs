//! Wire protocol crate for RealWorldClaw RWC-H1A `h-core`.
//!
//! Zero external dependencies and `#![forbid(unsafe_code)]`.

#![forbid(unsafe_code)]

pub mod cobs;
pub mod crc;
pub mod feetech;
pub mod frame;
pub mod ident;
pub mod manifest;
pub mod mpack;
pub mod msg;

pub use cobs::{CobsError, Deframer};
pub use crc::{crc16_ccitt_false, crc32};
pub use frame::{
    encode_ports_payload, flags, frame_build, frame_build_into, frame_build_with_ver, frame_parse,
    frame_parse_raw, CoreStatus, ErrCode, Frame, FrameError, FrameHdr, MsgType, PortIdentityBrief,
    PortSummary, CRC_LEN, HDR_LEN, MAX_FRAME, MAX_PAYLOAD, MAX_WIRE, PROTO_VER, SUPPORTED_VERSIONS,
};
pub use ident::{
    build_calib, build_eeprom_image, build_record, parse_calib, parse_record, CalibRecord,
    IdentityError, IdentityRecord, CALIB_LEN, EEPROM_IMAGE_LEN, LAYOUT_H, LAYOUT_V2, RECORD_LEN,
};
pub use manifest::{
    find_by_identity, find_by_key, find_by_vid_pid, ModuleClass, ModuleSpec, PortKind, MODULES,
    MOD_ARM_H1A, MOD_BASE_H1A, MOD_HAND_P1, MOD_HAND_V1, MOD_HEAD_H1A, MOD_TOOL_G1, MOD_TOOL_T1,
    NPORT, PORT_KINDS, PORT_LEFT_SHOULDER, PORT_LEFT_WRIST, PORT_NAMES, PORT_NECK, PORT_PARENTS,
    PORT_RIGHT_SHOULDER, PORT_RIGHT_WRIST, PORT_WAIST,
};
pub use mpack::{
    decode_ndarray_f32, decode_ndarray_floats_f64, decode_ndarray_u8, encode_ndarray_f32,
    encode_ndarray_u8, pack, pack_into, unpack, unpack_with_bin_keys, MpVal, NdArrayError,
    NdArrayF32, NdArrayU8, PackError, MAX_DEPTH, MAX_NDARRAY_BYTES, MAX_NDARRAY_DIMS,
};

/// Truncate a UTF-8 string to at most `max_bytes` without splitting a multi-byte scalar value.
/// Matches `mp::Doc::copy_str` and `utf8_trim` in `h-core`.
pub fn truncate_utf8(s: &str, max_bytes: usize) -> &str {
    if s.len() <= max_bytes {
        return s;
    }
    let mut n = max_bytes;
    while n > 0 && !s.is_char_boundary(n) {
        n -= 1;
    }
    &s[..n]
}

/// Trim any incomplete trailing UTF-8 byte sequence from a raw byte slice, matching `core.cpp:utf8_trim`.
pub fn trim_utf8_tail(bytes: &[u8]) -> &[u8] {
    let mut i = bytes.len();
    let mut cont = 0usize;
    while i > 0 && cont < 4 && (bytes[i - 1] & 0xC0) == 0x80 {
        i -= 1;
        cont += 1;
    }
    if i == 0 {
        return if cont > 0 { &[] } else { bytes };
    }
    let lead = bytes[i - 1];
    if lead < 0x80 {
        return if cont > 0 { &bytes[..i] } else { bytes };
    }
    let need = if (lead & 0xE0) == 0xC0 {
        1
    } else if (lead & 0xF0) == 0xE0 {
        2
    } else if (lead & 0xF8) == 0xF0 {
        3
    } else {
        99
    };
    if need != cont {
        &bytes[..i - 1]
    } else {
        bytes
    }
}
