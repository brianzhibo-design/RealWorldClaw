//! MessagePack subset codec matching `h-core/src/mpack.cpp` and `rwc_h1a/proto/mpack.py`.
//!
//! Supported types: nil, bool, signed/unsigned integers, float64 (reads float32 too),
//! strict UTF-8 str, bin, array, and ordered map (preserving key insertion order).

use std::fmt;

/// Maximum nesting depth permitted by both `mpack.cpp` and `mpack.py`.
pub const MAX_DEPTH: usize = 32;

/// MessagePack value preserving map insertion order for deterministic encoding.
#[derive(Debug, Clone, PartialEq)]
pub enum MpVal {
    Nil,
    Bool(bool),
    Int(i64),
    Uint(u64),
    Float(f64),
    Str(String),
    Bin(Vec<u8>),
    Arr(Vec<MpVal>),
    Map(Vec<(MpVal, MpVal)>),
}

impl MpVal {
    pub fn map<I, K>(entries: I) -> Self
    where
        I: IntoIterator<Item = (K, MpVal)>,
        K: Into<String>,
    {
        Self::Map(
            entries
                .into_iter()
                .map(|(k, v)| (Self::Str(k.into()), v))
                .collect(),
        )
    }

    pub fn empty_map() -> Self {
        Self::Map(Vec::new())
    }

    pub fn as_bool(&self) -> Option<bool> {
        match self {
            Self::Bool(b) => Some(*b),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Option<i64> {
        match self {
            Self::Int(i) => Some(*i),
            Self::Uint(u) => i64::try_from(*u).ok(),
            _ => None,
        }
    }

    pub fn as_u64(&self) -> Option<u64> {
        match self {
            Self::Uint(u) => Some(*u),
            Self::Int(i) => u64::try_from(*i).ok(),
            _ => None,
        }
    }

    pub fn as_f64(&self) -> Option<f64> {
        match self {
            Self::Float(f) => Some(*f),
            Self::Int(i) => Some(*i as f64),
            Self::Uint(u) => Some(*u as f64),
            _ => None,
        }
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            Self::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }

    pub fn as_bin(&self) -> Option<&[u8]> {
        match self {
            Self::Bin(b) => Some(b.as_slice()),
            _ => None,
        }
    }

    pub fn as_arr(&self) -> Option<&[MpVal]> {
        match self {
            Self::Arr(a) => Some(a.as_slice()),
            _ => None,
        }
    }

    pub fn as_map(&self) -> Option<&[(MpVal, MpVal)]> {
        match self {
            Self::Map(m) => Some(m.as_slice()),
            _ => None,
        }
    }

    pub fn get(&self, key: &str) -> Option<&MpVal> {
        let map = self.as_map()?;
        for (k, v) in map {
            if k.as_str() == Some(key) {
                return Some(v);
            }
        }
        None
    }

    /// Look up a value in an ordered map using a raw binary key (e.g. `b"__ndarray__"`).
    pub fn get_bin(&self, key: &[u8]) -> Option<&MpVal> {
        let map = self.as_map()?;
        for (k, v) in map {
            if k.as_bin() == Some(key) {
                return Some(v);
            }
        }
        None
    }

    /// Look up a value matching either a UTF-8 string key or its identical binary byte key.
    pub fn get_str_or_bin(&self, key: &str) -> Option<&MpVal> {
        let map = self.as_map()?;
        let kb = key.as_bytes();
        for (k, v) in map {
            if k.as_str() == Some(key) || k.as_bin() == Some(kb) {
                return Some(v);
            }
        }
        None
    }

    pub fn is_map(&self) -> bool {
        matches!(self, Self::Map(_))
    }
}

impl From<bool> for MpVal {
    fn from(v: bool) -> Self {
        Self::Bool(v)
    }
}
impl From<i64> for MpVal {
    fn from(v: i64) -> Self {
        Self::Int(v)
    }
}
impl From<i32> for MpVal {
    fn from(v: i32) -> Self {
        Self::Int(i64::from(v))
    }
}
impl From<u64> for MpVal {
    fn from(v: u64) -> Self {
        match i64::try_from(v) {
            Ok(i) => Self::Int(i),
            Err(_) => Self::Uint(v),
        }
    }
}
impl From<u32> for MpVal {
    fn from(v: u32) -> Self {
        Self::Int(i64::from(v))
    }
}
impl From<u16> for MpVal {
    fn from(v: u16) -> Self {
        Self::Int(i64::from(v))
    }
}
impl From<u8> for MpVal {
    fn from(v: u8) -> Self {
        Self::Int(i64::from(v))
    }
}
impl From<usize> for MpVal {
    fn from(v: usize) -> Self {
        Self::from(v as u64)
    }
}
impl From<f64> for MpVal {
    fn from(v: f64) -> Self {
        Self::Float(v)
    }
}
impl From<&str> for MpVal {
    fn from(v: &str) -> Self {
        Self::Str(v.to_owned())
    }
}
impl From<String> for MpVal {
    fn from(v: String) -> Self {
        Self::Str(v)
    }
}
impl From<&[u8]> for MpVal {
    fn from(v: &[u8]) -> Self {
        Self::Bin(v.to_vec())
    }
}

/// MessagePack encode/decode error.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PackError {
    DepthExceeded,
    Truncated,
    TrailingBytes,
    InvalidUtf8,
    UnsupportedType(u8),
    LengthOverflow,
    InvalidMapKey,
}

impl fmt::Display for PackError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::DepthExceeded => f.write_str("MessagePack nesting depth exceeded"),
            Self::Truncated => f.write_str("MessagePack input truncated"),
            Self::TrailingBytes => f.write_str("trailing bytes after MessagePack value"),
            Self::InvalidUtf8 => f.write_str("invalid UTF-8 in MessagePack string"),
            Self::UnsupportedType(t) => write!(f, "unsupported MessagePack tag 0x{t:02x}"),
            Self::LengthOverflow => f.write_str("MessagePack length exceeds bounds"),
            Self::InvalidMapKey => f.write_str("MessagePack map key must be string or integer"),
        }
    }
}

impl std::error::Error for PackError {}

/// Encode `val` into MessagePack bytes matching `mpack.py` / `mpack.cpp`.
pub fn pack(val: &MpVal) -> Result<Vec<u8>, PackError> {
    let mut out = Vec::new();
    pack_into(val, &mut out)?;
    Ok(out)
}

/// Append encoded `val` to `out`.
pub fn pack_into(val: &MpVal, out: &mut Vec<u8>) -> Result<(), PackError> {
    pack_depth(val, out, 0)
}

fn pack_u64(u: u64, out: &mut Vec<u8>) {
    if u <= 0x7F {
        out.push(u as u8);
    } else if u <= 0xFF {
        out.push(0xCC);
        out.push(u as u8);
    } else if u <= 0xFFFF {
        out.push(0xCD);
        out.extend_from_slice(&(u as u16).to_be_bytes());
    } else if u <= 0xFFFF_FFFF {
        out.push(0xCE);
        out.extend_from_slice(&(u as u32).to_be_bytes());
    } else {
        out.push(0xCF);
        out.extend_from_slice(&u.to_be_bytes());
    }
}

fn pack_i64(v: i64, out: &mut Vec<u8>) {
    if v >= 0 {
        pack_u64(v as u64, out);
    } else if v >= -32 {
        out.push(v as i8 as u8);
    } else if v >= -0x80 {
        out.push(0xD0);
        out.push(v as i8 as u8);
    } else if v >= -0x8000 {
        out.push(0xD1);
        out.extend_from_slice(&(v as i16).to_be_bytes());
    } else if v >= -0x8000_0000 {
        out.push(0xD2);
        out.extend_from_slice(&(v as i32).to_be_bytes());
    } else {
        out.push(0xD3);
        out.extend_from_slice(&v.to_be_bytes());
    }
}

fn pack_depth(val: &MpVal, out: &mut Vec<u8>, depth: usize) -> Result<(), PackError> {
    if depth > MAX_DEPTH {
        return Err(PackError::DepthExceeded);
    }
    match val {
        MpVal::Nil => out.push(0xC0),
        MpVal::Bool(false) => out.push(0xC2),
        MpVal::Bool(true) => out.push(0xC3),
        MpVal::Int(v) => pack_i64(*v, out),
        MpVal::Uint(u) => pack_u64(*u, out),
        MpVal::Float(f) => {
            out.push(0xCB);
            out.extend_from_slice(&f.to_bits().to_be_bytes());
        }
        MpVal::Str(s) => {
            let b = s.as_bytes();
            let n = b.len();
            if n <= 31 {
                out.push(0xA0 | (n as u8));
            } else if n <= 0xFF {
                out.push(0xD9);
                out.push(n as u8);
            } else if n <= 0xFFFF {
                out.push(0xDA);
                out.extend_from_slice(&(n as u16).to_be_bytes());
            } else {
                let n32 = u32::try_from(n).map_err(|_| PackError::LengthOverflow)?;
                out.push(0xDB);
                out.extend_from_slice(&n32.to_be_bytes());
            }
            out.extend_from_slice(b);
        }
        MpVal::Bin(b) => {
            let n = b.len();
            if n <= 0xFF {
                out.push(0xC4);
                out.push(n as u8);
            } else if n <= 0xFFFF {
                out.push(0xC5);
                out.extend_from_slice(&(n as u16).to_be_bytes());
            } else {
                let n32 = u32::try_from(n).map_err(|_| PackError::LengthOverflow)?;
                out.push(0xC6);
                out.extend_from_slice(&n32.to_be_bytes());
            }
            out.extend_from_slice(b);
        }
        MpVal::Arr(items) => {
            let n = items.len();
            if n <= 15 {
                out.push(0x90 | (n as u8));
            } else if n <= 0xFFFF {
                out.push(0xDC);
                out.extend_from_slice(&(n as u16).to_be_bytes());
            } else {
                let n32 = u32::try_from(n).map_err(|_| PackError::LengthOverflow)?;
                out.push(0xDD);
                out.extend_from_slice(&n32.to_be_bytes());
            }
            for item in items {
                pack_depth(item, out, depth + 1)?;
            }
        }
        MpVal::Map(entries) => {
            let n = entries.len();
            if n <= 15 {
                out.push(0x80 | (n as u8));
            } else if n <= 0xFFFF {
                out.push(0xDE);
                out.extend_from_slice(&(n as u16).to_be_bytes());
            } else {
                let n32 = u32::try_from(n).map_err(|_| PackError::LengthOverflow)?;
                out.push(0xDF);
                out.extend_from_slice(&n32.to_be_bytes());
            }
            for (k, v) in entries {
                pack_depth(k, out, depth + 1)?;
                pack_depth(v, out, depth + 1)?;
            }
        }
    }
    Ok(())
}

/// Decode a single MessagePack value from `data`, rejecting trailing bytes.
///
/// Matches `h-core/src/mpack.cpp` strictly (only string and integer map keys permitted).
pub fn unpack(data: &[u8]) -> Result<MpVal, PackError> {
    unpack_inner(data, false)
}

/// Decode a single MessagePack value from `data`, also permitting binary (`Bin`) map keys
/// as emitted by Python `msgpack_numpy` / `openpi_client`.
pub fn unpack_with_bin_keys(data: &[u8]) -> Result<MpVal, PackError> {
    unpack_inner(data, true)
}

fn unpack_inner(data: &[u8], allow_bin_keys: bool) -> Result<MpVal, PackError> {
    let mut pos = 0usize;
    let val = unpack_depth(data, &mut pos, 0, allow_bin_keys)?;
    if pos != data.len() {
        return Err(PackError::TrailingBytes);
    }
    Ok(val)
}

fn take<'a>(data: &'a [u8], pos: &mut usize, n: usize) -> Result<&'a [u8], PackError> {
    let end = pos.checked_add(n).ok_or(PackError::Truncated)?;
    if end > data.len() {
        return Err(PackError::Truncated);
    }
    let slice = &data[*pos..end];
    *pos = end;
    Ok(slice)
}

fn read_u8(data: &[u8], pos: &mut usize) -> Result<u8, PackError> {
    Ok(take(data, pos, 1)?[0])
}

fn read_u16(data: &[u8], pos: &mut usize) -> Result<u16, PackError> {
    let b = take(data, pos, 2)?;
    Ok(u16::from_be_bytes([b[0], b[1]]))
}

fn read_u32(data: &[u8], pos: &mut usize) -> Result<u32, PackError> {
    let b = take(data, pos, 4)?;
    Ok(u32::from_be_bytes([b[0], b[1], b[2], b[3]]))
}

fn read_u64(data: &[u8], pos: &mut usize) -> Result<u64, PackError> {
    let b = take(data, pos, 8)?;
    Ok(u64::from_be_bytes([
        b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7],
    ]))
}

fn unpack_depth(
    data: &[u8],
    pos: &mut usize,
    depth: usize,
    allow_bin_keys: bool,
) -> Result<MpVal, PackError> {
    if depth > MAX_DEPTH {
        return Err(PackError::DepthExceeded);
    }
    let tag = read_u8(data, pos)?;
    if tag <= 0x7F {
        return Ok(MpVal::Int(i64::from(tag)));
    }
    if tag >= 0xE0 {
        return Ok(MpVal::Int(i64::from(tag as i8)));
    }
    if (0x80..=0x8F).contains(&tag) {
        return unpack_map(data, pos, usize::from(tag & 0x0F), depth, allow_bin_keys);
    }
    if (0x90..=0x9F).contains(&tag) {
        return unpack_arr(data, pos, usize::from(tag & 0x0F), depth, allow_bin_keys);
    }
    if (0xA0..=0xBF).contains(&tag) {
        let n = usize::from(tag & 0x1F);
        return unpack_str(data, pos, n);
    }
    match tag {
        0xC0 => Ok(MpVal::Nil),
        0xC2 => Ok(MpVal::Bool(false)),
        0xC3 => Ok(MpVal::Bool(true)),
        0xC4 => {
            let n = usize::from(read_u8(data, pos)?);
            Ok(MpVal::Bin(take(data, pos, n)?.to_vec()))
        }
        0xC5 => {
            let n = usize::from(read_u16(data, pos)?);
            Ok(MpVal::Bin(take(data, pos, n)?.to_vec()))
        }
        0xC6 => {
            let n = read_u32(data, pos)? as usize;
            Ok(MpVal::Bin(take(data, pos, n)?.to_vec()))
        }
        0xCA => {
            let bits = read_u32(data, pos)?;
            Ok(MpVal::Float(f64::from(f32::from_bits(bits))))
        }
        0xCB => {
            let bits = read_u64(data, pos)?;
            Ok(MpVal::Float(f64::from_bits(bits)))
        }
        0xCC => Ok(MpVal::Int(i64::from(read_u8(data, pos)?))),
        0xCD => Ok(MpVal::Int(i64::from(read_u16(data, pos)?))),
        0xCE => Ok(MpVal::Int(i64::from(read_u32(data, pos)?))),
        0xCF => {
            let u = read_u64(data, pos)?;
            Ok(MpVal::from(u))
        }
        0xD0 => Ok(MpVal::Int(i64::from(read_u8(data, pos)? as i8))),
        0xD1 => Ok(MpVal::Int(i64::from(read_u16(data, pos)? as i16))),
        0xD2 => Ok(MpVal::Int(i64::from(read_u32(data, pos)? as i32))),
        0xD3 => Ok(MpVal::Int(read_u64(data, pos)? as i64)),
        0xD9 => {
            let n = usize::from(read_u8(data, pos)?);
            unpack_str(data, pos, n)
        }
        0xDA => {
            let n = usize::from(read_u16(data, pos)?);
            unpack_str(data, pos, n)
        }
        0xDB => {
            let n = read_u32(data, pos)? as usize;
            unpack_str(data, pos, n)
        }
        0xDC => {
            let n = usize::from(read_u16(data, pos)?);
            unpack_arr(data, pos, n, depth, allow_bin_keys)
        }
        0xDD => {
            let n = read_u32(data, pos)? as usize;
            unpack_arr(data, pos, n, depth, allow_bin_keys)
        }
        0xDE => {
            let n = usize::from(read_u16(data, pos)?);
            unpack_map(data, pos, n, depth, allow_bin_keys)
        }
        0xDF => {
            let n = read_u32(data, pos)? as usize;
            unpack_map(data, pos, n, depth, allow_bin_keys)
        }
        other => Err(PackError::UnsupportedType(other)),
    }
}

fn unpack_str(data: &[u8], pos: &mut usize, n: usize) -> Result<MpVal, PackError> {
    let raw = take(data, pos, n)?;
    let s = std::str::from_utf8(raw).map_err(|_| PackError::InvalidUtf8)?;
    Ok(MpVal::Str(s.to_owned()))
}

fn unpack_arr(
    data: &[u8],
    pos: &mut usize,
    n: usize,
    depth: usize,
    allow_bin_keys: bool,
) -> Result<MpVal, PackError> {
    if n > data.len() - *pos {
        return Err(PackError::Truncated);
    }
    let mut out = Vec::with_capacity(n);
    for _ in 0..n {
        out.push(unpack_depth(data, pos, depth + 1, allow_bin_keys)?);
    }
    Ok(MpVal::Arr(out))
}

fn unpack_map(
    data: &[u8],
    pos: &mut usize,
    n: usize,
    depth: usize,
    allow_bin_keys: bool,
) -> Result<MpVal, PackError> {
    if n.saturating_mul(2) > data.len() - *pos {
        return Err(PackError::Truncated);
    }
    let mut out = Vec::with_capacity(n);
    for _ in 0..n {
        let k = unpack_depth(data, pos, depth + 1, allow_bin_keys)?;
        let valid_key = matches!(k, MpVal::Str(_) | MpVal::Int(_) | MpVal::Uint(_))
            || (allow_bin_keys && matches!(k, MpVal::Bin(_)));
        if !valid_key {
            return Err(PackError::InvalidMapKey);
        }
        let v = unpack_depth(data, pos, depth + 1, allow_bin_keys)?;
        out.push((k, v));
    }
    Ok(MpVal::Map(out))
}

// ---------------------------------------------------------------------------
// `msgpack_numpy` Binary Ndarray Codec (compatible with `openpi_client`)
// ---------------------------------------------------------------------------

/// Maximum tensor rank accepted by the `msgpack_numpy` decoder.
pub const MAX_NDARRAY_DIMS: usize = 8;

/// Maximum raw tensor byte payload accepted by the `msgpack_numpy` codec (16 MiB).
pub const MAX_NDARRAY_BYTES: usize = 16 * 1024 * 1024;

/// Error returned by the `msgpack_numpy` binary ndarray encoder/decoder.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum NdArrayError {
    NotAnNdArray,
    MissingField(&'static str),
    InvalidField(&'static str),
    PickleRejected(String),
    UnsupportedDtype(String),
    ShapeOverflow,
    OversizedPayload { bytes: usize, max: usize },
    ByteLengthMismatch { expected: usize, got: usize },
    Pack(PackError),
}

impl fmt::Display for NdArrayError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NotAnNdArray => f.write_str("MessagePack value is not a msgpack_numpy ndarray"),
            Self::MissingField(k) => write!(f, "msgpack_numpy ndarray missing required key '{k}'"),
            Self::InvalidField(k) => write!(f, "msgpack_numpy ndarray has invalid field '{k}'"),
            Self::PickleRejected(dt) => {
                write!(
                    f,
                    "msgpack_numpy object/void/pickle dtype '{dt}' rejected (E_INVALID)"
                )
            }
            Self::UnsupportedDtype(dt) => {
                write!(f, "unsupported msgpack_numpy dtype '{dt}' (E_INVALID)")
            }
            Self::ShapeOverflow => {
                f.write_str("msgpack_numpy shape dimension overflow (E_INVALID)")
            }
            Self::OversizedPayload { bytes, max } => {
                write!(
                    f,
                    "msgpack_numpy payload {bytes} B exceeds maximum {max} B (E_INVALID)"
                )
            }
            Self::ByteLengthMismatch { expected, got } => {
                write!(
                    f,
                    "msgpack_numpy data length mismatch: expected {expected} B, got {got} B (E_INVALID)"
                )
            }
            Self::Pack(e) => write!(f, "msgpack_numpy pack error: {e}"),
        }
    }
}

impl std::error::Error for NdArrayError {}

impl From<PackError> for NdArrayError {
    fn from(value: PackError) -> Self {
        Self::Pack(value)
    }
}

/// Decoded C-order `float32` ndarray (`dtype = "<f4"`).
#[derive(Debug, Clone, PartialEq)]
pub struct NdArrayF32 {
    pub shape: Vec<usize>,
    pub data: Vec<f32>,
}

/// Decoded C-order `uint8` ndarray (`dtype = "|u1"`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NdArrayU8 {
    pub shape: Vec<usize>,
    pub data: Vec<u8>,
}

fn checked_shape_elements(shape: &[usize]) -> Result<usize, NdArrayError> {
    if shape.is_empty() || shape.len() > MAX_NDARRAY_DIMS {
        return Err(NdArrayError::ShapeOverflow);
    }
    let mut total = 1usize;
    for &d in shape {
        total = total.checked_mul(d).ok_or(NdArrayError::ShapeOverflow)?;
    }
    Ok(total)
}

fn is_pickle_or_object_dtype(dt: &str) -> bool {
    dt.bytes().any(|b| matches!(b, b'O' | b'V'))
        || dt.eq_ignore_ascii_case("object")
        || dt.eq_ignore_ascii_case("void")
}

/// Encode a C-order `f32` tensor into `openpi_client`-compatible `msgpack_numpy` binary-keyed map:
/// `{ b"__ndarray__": true, b"data": <LE f32 bytes>, b"dtype": "<f4", b"shape": [...] }`.
pub fn encode_ndarray_f32(data: &[f32], shape: &[usize]) -> Result<MpVal, NdArrayError> {
    let elems = checked_shape_elements(shape)?;
    if elems != data.len() {
        return Err(NdArrayError::ByteLengthMismatch {
            expected: elems.saturating_mul(4),
            got: data.len().saturating_mul(4),
        });
    }
    let byte_len = elems.checked_mul(4).ok_or(NdArrayError::ShapeOverflow)?;
    if byte_len > MAX_NDARRAY_BYTES {
        return Err(NdArrayError::OversizedPayload {
            bytes: byte_len,
            max: MAX_NDARRAY_BYTES,
        });
    }
    let mut raw = Vec::with_capacity(byte_len);
    for &v in data {
        raw.extend_from_slice(&v.to_le_bytes());
    }
    let shape_arr: Vec<MpVal> = shape.iter().map(|&d| MpVal::from(d as u64)).collect();
    Ok(MpVal::Map(vec![
        (MpVal::Bin(b"__ndarray__".to_vec()), MpVal::Bool(true)),
        (MpVal::Bin(b"data".to_vec()), MpVal::Bin(raw)),
        (MpVal::Bin(b"dtype".to_vec()), MpVal::Str("<f4".to_owned())),
        (MpVal::Bin(b"shape".to_vec()), MpVal::Arr(shape_arr)),
    ]))
}

/// Encode a C-order `u8` tensor into `openpi_client`-compatible `msgpack_numpy` binary-keyed map:
/// `{ b"__ndarray__": true, b"data": <raw u8 bytes>, b"dtype": "|u1", b"shape": [...] }`.
pub fn encode_ndarray_u8(data: &[u8], shape: &[usize]) -> Result<MpVal, NdArrayError> {
    let elems = checked_shape_elements(shape)?;
    if elems != data.len() {
        return Err(NdArrayError::ByteLengthMismatch {
            expected: elems,
            got: data.len(),
        });
    }
    if elems > MAX_NDARRAY_BYTES {
        return Err(NdArrayError::OversizedPayload {
            bytes: elems,
            max: MAX_NDARRAY_BYTES,
        });
    }
    let shape_arr: Vec<MpVal> = shape.iter().map(|&d| MpVal::from(d as u64)).collect();
    Ok(MpVal::Map(vec![
        (MpVal::Bin(b"__ndarray__".to_vec()), MpVal::Bool(true)),
        (MpVal::Bin(b"data".to_vec()), MpVal::Bin(data.to_vec())),
        (MpVal::Bin(b"dtype".to_vec()), MpVal::Str("|u1".to_owned())),
        (MpVal::Bin(b"shape".to_vec()), MpVal::Arr(shape_arr)),
    ]))
}

fn extract_ndarray_parts(val: &MpVal) -> Result<(&[u8], String, Vec<usize>), NdArrayError> {
    if !val.is_map() {
        return Err(NdArrayError::NotAnNdArray);
    }
    // Reject msgpack_numpy pickle/object markers immediately.
    if val.get_str_or_bin("__pickle__").is_some() {
        return Err(NdArrayError::PickleRejected("__pickle__".to_owned()));
    }
    let marker = val
        .get_str_or_bin("__ndarray__")
        .ok_or(NdArrayError::NotAnNdArray)?;
    if marker.as_bool() != Some(true) {
        return Err(NdArrayError::InvalidField("__ndarray__"));
    }

    let dtype_val = val
        .get_str_or_bin("dtype")
        .ok_or(NdArrayError::MissingField("dtype"))?;
    let dtype = if let Some(s) = dtype_val.as_str() {
        s.to_owned()
    } else if let Some(b) = dtype_val.as_bin() {
        std::str::from_utf8(b)
            .map_err(|_| NdArrayError::InvalidField("dtype"))?
            .to_owned()
    } else {
        return Err(NdArrayError::InvalidField("dtype"));
    };
    if is_pickle_or_object_dtype(&dtype) {
        return Err(NdArrayError::PickleRejected(dtype));
    }

    let shape_arr = val
        .get_str_or_bin("shape")
        .ok_or(NdArrayError::MissingField("shape"))?
        .as_arr()
        .ok_or(NdArrayError::InvalidField("shape"))?;
    if shape_arr.is_empty() || shape_arr.len() > MAX_NDARRAY_DIMS {
        return Err(NdArrayError::ShapeOverflow);
    }
    let mut shape = Vec::with_capacity(shape_arr.len());
    for item in shape_arr {
        let u = item.as_u64().ok_or(NdArrayError::InvalidField("shape"))?;
        let d = usize::try_from(u).map_err(|_| NdArrayError::ShapeOverflow)?;
        shape.push(d);
    }
    let _ = checked_shape_elements(&shape)?;

    let raw = val
        .get_str_or_bin("data")
        .ok_or(NdArrayError::MissingField("data"))?
        .as_bin()
        .ok_or(NdArrayError::InvalidField("data"))?;
    if raw.len() > MAX_NDARRAY_BYTES {
        return Err(NdArrayError::OversizedPayload {
            bytes: raw.len(),
            max: MAX_NDARRAY_BYTES,
        });
    }
    Ok((raw, dtype, shape))
}

/// Decode a `msgpack_numpy` `float32` ndarray (`"<f4"`, `"=f4"`, `"f4"`, or `">f4"`),
/// strictly rejecting pickle/object/void dtypes, shape overflow, and byte-length mismatches.
pub fn decode_ndarray_f32(val: &MpVal) -> Result<NdArrayF32, NdArrayError> {
    let (raw, dtype, shape) = extract_ndarray_parts(val)?;
    let big_endian = match dtype.as_str() {
        "<f4" | "=f4" | "f4" | "float32" => false,
        ">f4" => true,
        _ => return Err(NdArrayError::UnsupportedDtype(dtype)),
    };
    let elems = checked_shape_elements(&shape)?;
    let expected_bytes = elems.checked_mul(4).ok_or(NdArrayError::ShapeOverflow)?;
    if expected_bytes > MAX_NDARRAY_BYTES {
        return Err(NdArrayError::OversizedPayload {
            bytes: expected_bytes,
            max: MAX_NDARRAY_BYTES,
        });
    }
    if raw.len() != expected_bytes {
        return Err(NdArrayError::ByteLengthMismatch {
            expected: expected_bytes,
            got: raw.len(),
        });
    }
    let mut data = Vec::with_capacity(elems);
    for chunk in raw.chunks_exact(4) {
        let b = [chunk[0], chunk[1], chunk[2], chunk[3]];
        let v = if big_endian {
            f32::from_be_bytes(b)
        } else {
            f32::from_le_bytes(b)
        };
        data.push(v);
    }
    Ok(NdArrayF32 { shape, data })
}

/// Decode a `msgpack_numpy` floating-point ndarray (`float32` OR `float64`) into `(shape, Vec<f64>)`.
pub fn decode_ndarray_floats_f64(val: &MpVal) -> Result<(Vec<usize>, Vec<f64>), NdArrayError> {
    let (raw, dtype, shape) = extract_ndarray_parts(val)?;
    let (elem_bytes, big_endian) = match dtype.as_str() {
        "<f4" | "=f4" | "f4" | "float32" => (4usize, false),
        ">f4" => (4usize, true),
        "<f8" | "=f8" | "f8" | "float64" => (8usize, false),
        ">f8" => (8usize, true),
        _ => return Err(NdArrayError::UnsupportedDtype(dtype)),
    };
    let elems = checked_shape_elements(&shape)?;
    let expected_bytes = elems
        .checked_mul(elem_bytes)
        .ok_or(NdArrayError::ShapeOverflow)?;
    if expected_bytes > MAX_NDARRAY_BYTES {
        return Err(NdArrayError::OversizedPayload {
            bytes: expected_bytes,
            max: MAX_NDARRAY_BYTES,
        });
    }
    if raw.len() != expected_bytes {
        return Err(NdArrayError::ByteLengthMismatch {
            expected: expected_bytes,
            got: raw.len(),
        });
    }
    let mut out = Vec::with_capacity(elems);
    if elem_bytes == 4 {
        for chunk in raw.chunks_exact(4) {
            let b = [chunk[0], chunk[1], chunk[2], chunk[3]];
            let v = if big_endian {
                f32::from_be_bytes(b)
            } else {
                f32::from_le_bytes(b)
            };
            out.push(f64::from(v));
        }
    } else {
        for chunk in raw.chunks_exact(8) {
            let b = [
                chunk[0], chunk[1], chunk[2], chunk[3], chunk[4], chunk[5], chunk[6], chunk[7],
            ];
            let v = if big_endian {
                f64::from_be_bytes(b)
            } else {
                f64::from_le_bytes(b)
            };
            out.push(v);
        }
    }
    Ok((shape, out))
}

/// Decode a `msgpack_numpy` `uint8` ndarray (`"|u1"`, `"u1"`, or `"uint8"`),
/// strictly rejecting pickle/object/void dtypes, shape overflow, and byte-length mismatches.
pub fn decode_ndarray_u8(val: &MpVal) -> Result<NdArrayU8, NdArrayError> {
    let (raw, dtype, shape) = extract_ndarray_parts(val)?;
    if !matches!(dtype.as_str(), "|u1" | "u1" | "uint8") {
        return Err(NdArrayError::UnsupportedDtype(dtype));
    }
    let elems = checked_shape_elements(&shape)?;
    if elems > MAX_NDARRAY_BYTES {
        return Err(NdArrayError::OversizedPayload {
            bytes: elems,
            max: MAX_NDARRAY_BYTES,
        });
    }
    if raw.len() != elems {
        return Err(NdArrayError::ByteLengthMismatch {
            expected: elems,
            got: raw.len(),
        });
    }
    Ok(NdArrayU8 {
        shape,
        data: raw.to_vec(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn msgpack_numpy_1d_state_2d_actions_3d_rgb_roundtrip_and_wire_layout() {
        // 1D state vector [25] (<f4)
        let state: Vec<f32> = (0..25).map(|i| i as f32 * 0.5 - 3.0).collect();
        let mp_state = encode_ndarray_f32(&state, &[25]).unwrap();
        let bytes = pack(&mp_state).unwrap();

        // Exact wire prefix matching Python `msgpack_numpy.packb(np.ndarray, dtype='<f4')`:
        // 0x84 = fixmap(4), 0xc4 0x0b = bin8(11) b"__ndarray__", 0xc3 = true
        assert_eq!(bytes[0], 0x84);
        assert_eq!(&bytes[1..14], b"\xc4\x0b__ndarray__");
        assert_eq!(bytes[14], 0xC3);

        // Existing h-core `unpack()` stays strict (rejects binary map keys),
        // while `unpack_with_bin_keys()` decodes cleanly.
        assert_eq!(unpack(&bytes), Err(PackError::InvalidMapKey));
        let unpacked = unpack_with_bin_keys(&bytes).unwrap();
        let dec_state = decode_ndarray_f32(&unpacked).unwrap();
        assert_eq!(dec_state.shape, vec![25]);
        assert_eq!(dec_state.data, state);

        // 2D action chunk [8, 17] (<f4)
        let actions: Vec<f32> = (0..(8 * 17)).map(|i| (i as f32) * 0.1).collect();
        let mp_act = encode_ndarray_f32(&actions, &[8, 17]).unwrap();
        let dec_act =
            decode_ndarray_f32(&unpack_with_bin_keys(&pack(&mp_act).unwrap()).unwrap()).unwrap();
        assert_eq!(dec_act.shape, vec![8, 17]);
        assert_eq!(dec_act.data, actions);

        // 3D RGB image [240, 320, 3] (|u1)
        let rgb: Vec<u8> = (0..(240 * 320 * 3)).map(|i| (i % 251) as u8).collect();
        let mp_img = encode_ndarray_u8(&rgb, &[240, 320, 3]).unwrap();
        let img_bytes = pack(&mp_img).unwrap();
        let dec_img = decode_ndarray_u8(&unpack_with_bin_keys(&img_bytes).unwrap()).unwrap();
        assert_eq!(dec_img.shape, vec![240, 320, 3]);
        assert_eq!(dec_img.data.len(), 240 * 320 * 3);
        assert_eq!(dec_img.data[0], rgb[0]);
        assert_eq!(dec_img.data[230_399], rgb[230_399]);
    }

    #[test]
    fn msgpack_numpy_rejects_pickle_bad_dtype_overflow_and_mismatched_lengths() {
        // 1. Pickle/object dtype rejected explicitly.
        let pickle_map = MpVal::Map(vec![
            (MpVal::Bin(b"__ndarray__".to_vec()), MpVal::Bool(true)),
            (MpVal::Bin(b"data".to_vec()), MpVal::Bin(vec![0x80, 0x04])),
            (MpVal::Bin(b"dtype".to_vec()), MpVal::Str("|O".to_owned())),
            (
                MpVal::Bin(b"shape".to_vec()),
                MpVal::Arr(vec![MpVal::Int(1)]),
            ),
        ]);
        assert!(matches!(
            decode_ndarray_f32(&pickle_map),
            Err(NdArrayError::PickleRejected(_))
        ));
        assert!(matches!(
            decode_ndarray_u8(&pickle_map),
            Err(NdArrayError::PickleRejected(_))
        ));

        // 2. Void structured dtype rejected.
        let void_map = MpVal::Map(vec![
            (MpVal::Bin(b"__ndarray__".to_vec()), MpVal::Bool(true)),
            (MpVal::Bin(b"data".to_vec()), MpVal::Bin(vec![0u8; 8])),
            (MpVal::Bin(b"dtype".to_vec()), MpVal::Str("|V8".to_owned())),
            (
                MpVal::Bin(b"shape".to_vec()),
                MpVal::Arr(vec![MpVal::Int(1)]),
            ),
        ]);
        assert!(matches!(
            decode_ndarray_f32(&void_map),
            Err(NdArrayError::PickleRejected(_))
        ));

        // 3. Mismatched numeric dtype rejected (u8 fed to f32 decoder, f32 fed to u8 decoder).
        let u8_mp = encode_ndarray_u8(&[1, 2, 3, 4], &[4]).unwrap();
        assert!(matches!(
            decode_ndarray_f32(&u8_mp),
            Err(NdArrayError::UnsupportedDtype(_))
        ));
        let f32_mp = encode_ndarray_f32(&[1.0, 2.0], &[2]).unwrap();
        assert!(matches!(
            decode_ndarray_u8(&f32_mp),
            Err(NdArrayError::UnsupportedDtype(_))
        ));

        // 4. Dimension overflow & rank > MAX_NDARRAY_DIMS rejected.
        let overflow_map = MpVal::Map(vec![
            (MpVal::Bin(b"__ndarray__".to_vec()), MpVal::Bool(true)),
            (MpVal::Bin(b"data".to_vec()), MpVal::Bin(vec![0u8; 4])),
            (MpVal::Bin(b"dtype".to_vec()), MpVal::Str("<f4".to_owned())),
            (
                MpVal::Bin(b"shape".to_vec()),
                MpVal::Arr(vec![MpVal::Uint(u64::MAX), MpVal::Int(2)]),
            ),
        ]);
        assert_eq!(
            decode_ndarray_f32(&overflow_map),
            Err(NdArrayError::ShapeOverflow)
        );
        assert_eq!(
            encode_ndarray_f32(&[1.0], &[1, 1, 1, 1, 1, 1, 1, 1, 1]),
            Err(NdArrayError::ShapeOverflow)
        );

        // 5. Byte-length mismatch rejected.
        let short_map = MpVal::Map(vec![
            (MpVal::Bin(b"__ndarray__".to_vec()), MpVal::Bool(true)),
            (MpVal::Bin(b"data".to_vec()), MpVal::Bin(vec![0u8; 4])),
            (MpVal::Bin(b"dtype".to_vec()), MpVal::Str("<f4".to_owned())),
            (
                MpVal::Bin(b"shape".to_vec()),
                MpVal::Arr(vec![MpVal::Int(4)]),
            ),
        ]);
        assert_eq!(
            decode_ndarray_f32(&short_map),
            Err(NdArrayError::ByteLengthMismatch {
                expected: 16,
                got: 4
            })
        );

        // 6. Oversized shape rejected before allocation.
        let huge_map = MpVal::Map(vec![
            (MpVal::Bin(b"__ndarray__".to_vec()), MpVal::Bool(true)),
            (MpVal::Bin(b"data".to_vec()), MpVal::Bin(vec![0u8; 4])),
            (MpVal::Bin(b"dtype".to_vec()), MpVal::Str("<f4".to_owned())),
            (
                MpVal::Bin(b"shape".to_vec()),
                MpVal::Arr(vec![MpVal::Int(10_000_000)]),
            ),
        ]);
        assert!(matches!(
            decode_ndarray_f32(&huge_map),
            Err(NdArrayError::OversizedPayload { .. })
        ));
    }
}
