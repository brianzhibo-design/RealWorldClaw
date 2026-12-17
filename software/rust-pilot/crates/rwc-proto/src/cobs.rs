//! COBS (Consistent Overhead Byte Stuffing) codec and streaming deframer.
//!
//! Matches `rwc::cobs_encode`, `rwc::cobs_decode`, and `rwc::Deframer` in `h-core/src/proto.cpp`.

use std::fmt;

use crate::frame::MAX_FRAME;

/// Maximum COBS-encoded length (excluding trailing `0x00`) for an input of `n` bytes.
#[inline]
pub const fn max_encoded_len(n: usize) -> usize {
    n + n / 254 + 2
}

/// COBS decoding error.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CobsError {
    ZeroByteInFrame,
    UnexpectedEnd,
    OutputTooSmall,
}

impl fmt::Display for CobsError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::ZeroByteInFrame => f.write_str("unexpected 0x00 inside COBS frame"),
            Self::UnexpectedEnd => f.write_str("COBS code extends past end of input"),
            Self::OutputTooSmall => f.write_str("COBS output buffer too small"),
        }
    }
}

impl std::error::Error for CobsError {}

/// Encode `input` with COBS (without trailing `0x00`).
pub fn encode(input: &[u8]) -> Vec<u8> {
    let mut out = vec![0u8; max_encoded_len(input.len())];
    let n = encode_into(input, &mut out).expect("pre-sized COBS buffer");
    out.truncate(n);
    out
}

/// Encode `input` into `out` (without trailing `0x00`), returning written byte count.
pub fn encode_into(input: &[u8], out: &mut [u8]) -> Result<usize, CobsError> {
    if out.len() < max_encoded_len(input.len()) {
        return Err(CobsError::OutputTooSmall);
    }
    let mut o = 1usize;
    let mut code_idx = 0usize;
    let mut code = 1u8;
    out[0] = 0;
    for &b in input {
        if b == 0 {
            out[code_idx] = code;
            code_idx = o;
            out[o] = 0;
            o += 1;
            code = 1;
        } else {
            out[o] = b;
            o += 1;
            code += 1;
            if code == 0xFF {
                out[code_idx] = code;
                code_idx = o;
                out[o] = 0;
                o += 1;
                code = 1;
            }
        }
    }
    out[code_idx] = code;
    Ok(o)
}

/// Decode COBS bytes (excluding trailing `0x00`).
pub fn decode(input: &[u8]) -> Result<Vec<u8>, CobsError> {
    let mut out = vec![0u8; input.len()];
    let n = decode_into(input, &mut out)?;
    out.truncate(n);
    Ok(out)
}

/// Decode COBS bytes (excluding trailing `0x00`) into `out`.
pub fn decode_into(input: &[u8], out: &mut [u8]) -> Result<usize, CobsError> {
    let mut i = 0usize;
    let mut o = 0usize;
    let n = input.len();
    while i < n {
        let code = input[i];
        i += 1;
        if code == 0 {
            return Err(CobsError::ZeroByteInFrame);
        }
        for _ in 1..code {
            if i >= n {
                return Err(CobsError::UnexpectedEnd);
            }
            if o >= out.len() {
                return Err(CobsError::OutputTooSmall);
            }
            let b = input[i];
            if b == 0 {
                return Err(CobsError::ZeroByteInFrame);
            }
            out[o] = b;
            o += 1;
            i += 1;
        }
        if code < 0xFF && i < n {
            if o >= out.len() {
                return Err(CobsError::OutputTooSmall);
            }
            out[o] = 0;
            o += 1;
        }
    }
    Ok(o)
}

/// Streaming `0x00`-delimited COBS deframer with bounded buffer and overflow discard.
pub struct Deframer {
    buf: Vec<u8>,
    max_raw: usize,
    max_encoded: usize,
    overflow: bool,
    pub errors: u32,
}

impl Default for Deframer {
    fn default() -> Self {
        Self::new(MAX_FRAME)
    }
}

impl Deframer {
    pub fn new(max_raw: usize) -> Self {
        let max_encoded = max_raw + max_raw / 254 + 4;
        Self {
            buf: Vec::with_capacity(max_encoded),
            max_raw,
            max_encoded,
            overflow: false,
            errors: 0,
        }
    }

    /// Feed wire bytes; invokes `cb` with each COBS-decoded raw frame payload.
    pub fn feed<F: FnMut(&[u8])>(&mut self, data: &[u8], mut cb: F) {
        let mut scratch = vec![0u8; self.max_raw + 8];
        for &b in data {
            if b == 0 {
                if !self.buf.is_empty() && !self.overflow {
                    match decode_into(&self.buf, &mut scratch) {
                        Ok(m) => cb(&scratch[..m]),
                        Err(_) => self.errors = self.errors.saturating_add(1),
                    }
                } else if self.overflow {
                    self.errors = self.errors.saturating_add(1);
                }
                self.buf.clear();
                self.overflow = false;
            } else if self.buf.len() < self.max_encoded {
                self.buf.push(b);
            } else {
                self.overflow = true;
            }
        }
    }

    /// Reset buffered partial frame without resetting `errors`.
    pub fn clear(&mut self) {
        self.buf.clear();
        self.overflow = false;
    }
}
