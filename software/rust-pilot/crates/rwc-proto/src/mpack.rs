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
pub fn unpack(data: &[u8]) -> Result<MpVal, PackError> {
    let mut pos = 0usize;
    let val = unpack_depth(data, &mut pos, 0)?;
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

fn unpack_depth(data: &[u8], pos: &mut usize, depth: usize) -> Result<MpVal, PackError> {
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
        return unpack_map(data, pos, usize::from(tag & 0x0F), depth);
    }
    if (0x90..=0x9F).contains(&tag) {
        return unpack_arr(data, pos, usize::from(tag & 0x0F), depth);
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
            unpack_arr(data, pos, n, depth)
        }
        0xDD => {
            let n = read_u32(data, pos)? as usize;
            unpack_arr(data, pos, n, depth)
        }
        0xDE => {
            let n = usize::from(read_u16(data, pos)?);
            unpack_map(data, pos, n, depth)
        }
        0xDF => {
            let n = read_u32(data, pos)? as usize;
            unpack_map(data, pos, n, depth)
        }
        other => Err(PackError::UnsupportedType(other)),
    }
}

fn unpack_str(data: &[u8], pos: &mut usize, n: usize) -> Result<MpVal, PackError> {
    let raw = take(data, pos, n)?;
    let s = std::str::from_utf8(raw).map_err(|_| PackError::InvalidUtf8)?;
    Ok(MpVal::Str(s.to_owned()))
}

fn unpack_arr(data: &[u8], pos: &mut usize, n: usize, depth: usize) -> Result<MpVal, PackError> {
    if n > data.len() - *pos {
        return Err(PackError::Truncated);
    }
    let mut out = Vec::with_capacity(n);
    for _ in 0..n {
        out.push(unpack_depth(data, pos, depth + 1)?);
    }
    Ok(MpVal::Arr(out))
}

fn unpack_map(data: &[u8], pos: &mut usize, n: usize, depth: usize) -> Result<MpVal, PackError> {
    if n.saturating_mul(2) > data.len() - *pos {
        return Err(PackError::Truncated);
    }
    let mut out = Vec::with_capacity(n);
    for _ in 0..n {
        let k = unpack_depth(data, pos, depth + 1)?;
        if !matches!(k, MpVal::Str(_) | MpVal::Int(_) | MpVal::Uint(_)) {
            return Err(PackError::InvalidMapKey);
        }
        let v = unpack_depth(data, pos, depth + 1)?;
        out.push((k, v));
    }
    Ok(MpVal::Map(out))
}
