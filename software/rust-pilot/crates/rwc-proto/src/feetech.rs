//! Pure-Rust Feetech STS/SCS half-duplex binary bus protocol codec (ST3215 / STS3250).
//!
//! Wire format (1 Mbps half-duplex UART, little-endian multi-byte registers):
//! `0xFF 0xFF ID LEN INSTR PARAM_0 ... PARAM_{n-1} CHKSUM`
//! where `LEN = n + 2` and `CHKSUM = !(ID + LEN + INSTR + sum(PARAMS)) & 0xFF`.
//!
//! Register addresses and sign-magnitude conventions match `h-core/src/sts.{hpp,cpp}`
//! and the Feetech STS3215 / STS3250 control table.
//!
//! Zero external dependencies and `#![forbid(unsafe_code)]`.

use std::fmt;

/// Sync header bytes starting every Feetech instruction and status packet.
pub const HEADER: [u8; 2] = [0xFF, 0xFF];
/// Broadcast ID (no status reply expected from servos).
pub const BROADCAST_ID: u8 = 0xFE;
/// Highest valid individual servo ID (`0..=253`).
pub const MAX_SERVO_ID: u8 = 0xFD;
/// Default STS3215 / STS3250 half-duplex UART baud rate (1 Mbps).
pub const DEFAULT_BAUD: u32 = 1_000_000;
/// Encoder resolution for STS3215 / STS3250 magnetic encoders (12-bit).
pub const STEPS_PER_REV: i32 = 4096;
/// Neutral midpoint step (`180 deg` / `0 deg` offset center).
pub const CENTER_STEPS: i32 = 2048;
/// Present current scale (`6.5 mA` per LSB on STS3215 / STS3250).
pub const CURRENT_MA_PER_STEP: f64 = 6.5;
/// Present voltage scale (`0.1 V` per LSB).
pub const VOLT_V_PER_STEP: f64 = 0.1;
/// Contiguous telemetry block start register (`PRESENT_POS` ..= `PRESENT_CURRENT + 1`).
pub const TELEMETRY_START_REG: u8 = reg::PRESENT_POS;
/// Contiguous telemetry block byte length (`0x38..=0x46` inclusive = 15 bytes).
pub const TELEMETRY_BLOCK_LEN: usize = 15;
/// Maximum parameter payload bytes in a single packet (`LEN <= 255`, `LEN = np + 2`).
pub const MAX_PARAMS: usize = 250;

/// Feetech STS/SCS instruction opcodes.
pub mod instr {
    pub const PING: u8 = 0x01;
    pub const READ: u8 = 0x02;
    pub const WRITE: u8 = 0x03;
    pub const REG_WRITE: u8 = 0x04;
    pub const ACTION: u8 = 0x05;
    pub const SYNC_READ: u8 = 0x82;
    pub const SYNC_WRITE: u8 = 0x83;
}

/// Verified Feetech STS3215 / STS3250 control-table register addresses.
pub mod reg {
    /// Model number (2 B LE, EEPROM).
    pub const MODEL_NUMBER: u8 = 0x03;
    /// Servo bus ID (1 B, EEPROM, 0..=253).
    pub const ID: u8 = 0x05;
    /// Baud-rate divider code (1 B, EEPROM, 0 = 1 Mbps).
    pub const BAUD_RATE: u8 = 0x06;
    /// Minimum angle limit (2 B LE, EEPROM).
    pub const MIN_ANGLE: u8 = 0x09;
    /// Maximum angle limit (2 B LE, EEPROM).
    pub const MAX_ANGLE: u8 = 0x0B;
    /// Maximum torque limit (2 B LE, EEPROM, 0..=1000).
    pub const MAX_TORQUE: u8 = 0x10;
    /// Protection current threshold (2 B LE, EEPROM, 0..=511, 6.5 mA/unit).
    pub const PROTECTION_CURRENT: u8 = 0x1C;
    /// Zero-position offset (2 B LE, EEPROM, sign bit 11).
    pub const OFFSET: u8 = 0x1F;
    /// Operating mode (1 B, EEPROM: 0=position servo, 1=wheel/speed).
    pub const MODE: u8 = 0x21;
    /// Torque enable (1 B, SRAM: 0=off/freewheel, 1=on, 128=calibrate center).
    pub const TORQUE_ENABLE: u8 = 0x28;
    /// Acceleration register (1 B, SRAM, 0..=254, unit 100 steps/s^2).
    pub const ACC: u8 = 0x29;
    /// Goal position (2 B LE, SRAM, 0..=4095).
    pub const GOAL_POS: u8 = 0x2A;
    /// Goal time (2 B LE, SRAM, ms).
    pub const GOAL_TIME: u8 = 0x2C;
    /// Goal speed (2 B LE, SRAM, steps/s, sign bit 15 in wheel mode).
    pub const GOAL_SPEED: u8 = 0x2E;
    /// Runtime torque limit (2 B LE, SRAM, 0..=1000).
    pub const TORQUE_LIMIT: u8 = 0x30;
    /// EEPROM write lock (1 B, SRAM: 1=locked, 0=unlocked).
    pub const LOCK: u8 = 0x37;
    /// Present position (2 B LE, read-only, 0..=4095).
    pub const PRESENT_POS: u8 = 0x38;
    /// Present speed (2 B LE, read-only, sign bit 15, steps/s).
    pub const PRESENT_SPEED: u8 = 0x3A;
    /// Present load (2 B LE, read-only, sign bit 10, 0.1%/unit).
    pub const PRESENT_LOAD: u8 = 0x3C;
    /// Present bus voltage (1 B, read-only, 0.1 V/unit).
    pub const PRESENT_VOLT: u8 = 0x3E;
    /// Present internal temperature (1 B, read-only, deg C).
    pub const PRESENT_TEMP: u8 = 0x3F;
    /// Moving flag (1 B, read-only: 0=stopped, 1=moving).
    pub const MOVING: u8 = 0x42;
    /// Present motor current (2 B LE, read-only, 6.5 mA/unit).
    pub const PRESENT_CURRENT: u8 = 0x45;
}

/// Hardware error bitflags returned in a Feetech status packet `error` byte.
pub mod err_bits {
    pub const VOLTAGE: u8 = 1 << 0;
    pub const ANGLE_LIMIT: u8 = 1 << 1;
    pub const OVERHEAT: u8 = 1 << 2;
    pub const OVERCURRENT: u8 = 1 << 3;
    pub const OVERLOAD: u8 = 1 << 5;
}

/// Known Feetech STS model numbers (register `0x03`, 2 B LE).
pub const MODEL_STS3215: u16 = 0x0309;
pub const MODEL_STS3250: u16 = 0x030A;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FeetechError {
    Truncated,
    NoHeader,
    BadLength(u8),
    BadChecksum { expected: u8, got: u8 },
    PayloadTooLarge(usize),
    InvalidServoId(u8),
    InvalidSyncWrite(&'static str),
}

impl fmt::Display for FeetechError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Truncated => write!(f, "truncated Feetech packet"),
            Self::NoHeader => write!(f, "missing 0xFF 0xFF Feetech header"),
            Self::BadLength(n) => write!(f, "invalid Feetech packet length byte {n}"),
            Self::BadChecksum { expected, got } => write!(
                f,
                "Feetech checksum mismatch: expected 0x{expected:02X}, got 0x{got:02X}"
            ),
            Self::PayloadTooLarge(n) => {
                write!(
                    f,
                    "Feetech parameter payload too large ({n} > {MAX_PARAMS})"
                )
            }
            Self::InvalidServoId(id) => write!(f, "invalid Feetech servo id 0x{id:02X}"),
            Self::InvalidSyncWrite(msg) => write!(f, "invalid SYNC_WRITE: {msg}"),
        }
    }
}

impl std::error::Error for FeetechError {}

/// Decoded generic Feetech wire packet (instruction or status).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FeetechPacket {
    pub id: u8,
    /// Instruction opcode (host -> servo) or hardware error bitmask (servo -> host).
    pub instr_or_err: u8,
    pub params: Vec<u8>,
}

/// Decoded servo status reply packet.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StatusPacket {
    pub id: u8,
    pub error: u8,
    pub params: Vec<u8>,
}

/// Parsed contiguous STS3215 / STS3250 telemetry slice (`0x38..=0x46`, 15 bytes).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct TelemetryBlock {
    pub position_steps: u16,
    pub speed_steps_s: i32,
    pub load_permille: i32,
    pub voltage_v: f64,
    pub temp_c: u8,
    pub moving: bool,
    pub current_ma: f64,
}

impl TelemetryBlock {
    /// Decode 15 raw bytes starting at register `0x38` (`PRESENT_POS`).
    pub fn from_bytes(raw: &[u8]) -> Result<Self, FeetechError> {
        if raw.len() < TELEMETRY_BLOCK_LEN {
            return Err(FeetechError::Truncated);
        }
        let position_steps = u16::from_le_bytes([raw[0], raw[1]]);
        let speed_raw = u16::from_le_bytes([raw[2], raw[3]]);
        let load_raw = u16::from_le_bytes([raw[4], raw[5]]);
        let volt_raw = raw[6];
        let temp_c = raw[7];
        // raw[8] = 0x40 (REG_WRITE flag), raw[9] = 0x41 (reserved), raw[10] = 0x42 (MOVING)
        let moving = raw[10] != 0;
        // raw[11..13] = 0x43..0x44 (reserved), raw[13..15] = 0x45..0x46 (PRESENT_CURRENT)
        let curr_raw = u16::from_le_bytes([raw[13], raw[14]]);
        Ok(Self {
            position_steps,
            speed_steps_s: decode_signed_mag(speed_raw, 15),
            load_permille: decode_signed_mag(load_raw, 10),
            voltage_v: f64::from(volt_raw) * VOLT_V_PER_STEP,
            temp_c,
            moving,
            current_ma: f64::from(curr_raw) * CURRENT_MA_PER_STEP,
        })
    }

    /// Encode this telemetry block back into the 15-byte register window `0x38..=0x46`.
    pub fn to_bytes(&self) -> [u8; TELEMETRY_BLOCK_LEN] {
        let mut out = [0u8; TELEMETRY_BLOCK_LEN];
        let pos = self.position_steps.to_le_bytes();
        let spd = encode_signed_mag(self.speed_steps_s, 15).to_le_bytes();
        let load = encode_signed_mag(self.load_permille, 10).to_le_bytes();
        let volt = (self.voltage_v / VOLT_V_PER_STEP).round().clamp(0.0, 255.0) as u8;
        let curr = ((self.current_ma / CURRENT_MA_PER_STEP)
            .round()
            .clamp(0.0, 65535.0) as u16)
            .to_le_bytes();
        out[0..2].copy_from_slice(&pos);
        out[2..4].copy_from_slice(&spd);
        out[4..6].copy_from_slice(&load);
        out[6] = volt;
        out[7] = self.temp_c;
        out[10] = u8::from(self.moving);
        out[13..15].copy_from_slice(&curr);
        out
    }
}

/// Compute Feetech 8-bit inverted-sum checksum over `[ID, LEN, INSTR_OR_ERR, PARAMS...]`.
pub fn checksum(from_id: &[u8]) -> u8 {
    let sum: u32 = from_id.iter().map(|&b| u32::from(b)).sum();
    (!sum & 0xFF) as u8
}

/// Build any Feetech wire packet (`0xFF 0xFF ID LEN INSTR PARAMS CHKSUM`).
pub fn build_packet(id: u8, instr: u8, params: &[u8]) -> Result<Vec<u8>, FeetechError> {
    if id == 0xFF {
        return Err(FeetechError::InvalidServoId(id));
    }
    if params.len() > MAX_PARAMS {
        return Err(FeetechError::PayloadTooLarge(params.len()));
    }
    let len = (params.len() + 2) as u8;
    let mut out = Vec::with_capacity(params.len() + 6);
    out.push(HEADER[0]);
    out.push(HEADER[1]);
    out.push(id);
    out.push(len);
    out.push(instr);
    out.extend_from_slice(params);
    let chk = checksum(&out[2..]);
    out.push(chk);
    Ok(out)
}

/// Build a `PING (0x01)` instruction packet for `id`.
pub fn build_ping(id: u8) -> Vec<u8> {
    build_packet(id, instr::PING, &[]).expect("PING has 0 params")
}

/// Build a `READ (0x02)` instruction packet reading `len` bytes starting at `reg`.
pub fn build_read(id: u8, reg: u8, len: u8) -> Vec<u8> {
    build_packet(id, instr::READ, &[reg, len]).expect("READ has 2 params")
}

/// Build a `WRITE (0x03)` instruction packet writing `data` starting at `reg`.
pub fn build_write(id: u8, reg: u8, data: &[u8]) -> Result<Vec<u8>, FeetechError> {
    if data.len() + 1 > MAX_PARAMS {
        return Err(FeetechError::PayloadTooLarge(data.len() + 1));
    }
    let mut params = Vec::with_capacity(data.len() + 1);
    params.push(reg);
    params.extend_from_slice(data);
    build_packet(id, instr::WRITE, &params)
}

/// Convenience `WRITE` for a single 1-byte register.
pub fn build_write_u8(id: u8, reg: u8, val: u8) -> Vec<u8> {
    build_write(id, reg, &[val]).expect("1-byte write fits in packet")
}

/// Convenience `WRITE` for a 2-byte little-endian register.
pub fn build_write_u16(id: u8, reg: u8, val: u16) -> Vec<u8> {
    build_write(id, reg, &val.to_le_bytes()).expect("2-byte write fits in packet")
}

/// Build a broadcast `SYNC_WRITE (0x83)` packet writing `per_servo_len` bytes per servo at `reg`.
pub fn build_sync_write(
    reg: u8,
    per_servo_len: u8,
    entries: &[(u8, &[u8])],
) -> Result<Vec<u8>, FeetechError> {
    if per_servo_len == 0 {
        return Err(FeetechError::InvalidSyncWrite("per_servo_len must be >= 1"));
    }
    if entries.is_empty() {
        return Err(FeetechError::InvalidSyncWrite("entries must be non-empty"));
    }
    let total = 2 + entries.len() * (1 + usize::from(per_servo_len));
    if total > MAX_PARAMS {
        return Err(FeetechError::PayloadTooLarge(total));
    }
    let mut params = Vec::with_capacity(total);
    params.push(reg);
    params.push(per_servo_len);
    for &(id, data) in entries {
        if id > MAX_SERVO_ID {
            return Err(FeetechError::InvalidServoId(id));
        }
        if data.len() != usize::from(per_servo_len) {
            return Err(FeetechError::InvalidSyncWrite(
                "entry data length does not match per_servo_len",
            ));
        }
        params.push(id);
        params.extend_from_slice(data);
    }
    build_packet(BROADCAST_ID, instr::SYNC_WRITE, &params)
}

/// Build a servo status reply packet (`0xFF 0xFF ID LEN ERR PARAMS CHKSUM`).
pub fn build_status_packet(id: u8, error: u8, params: &[u8]) -> Result<Vec<u8>, FeetechError> {
    if id > MAX_SERVO_ID {
        return Err(FeetechError::InvalidServoId(id));
    }
    build_packet(id, error, params)
}

/// Parse the first valid Feetech packet from `buf`, skipping any leading garbage bytes before `0xFF 0xFF`.
/// Returns `(packet, bytes_consumed)`.
pub fn parse_packet(buf: &[u8]) -> Result<(FeetechPacket, usize), FeetechError> {
    let mut i = 0usize;
    let mut found_header = false;
    while i + 1 < buf.len() {
        if buf[i] == 0xFF && buf[i + 1] == 0xFF {
            // Skip runs of >2 leading 0xFF bytes so we align on the last pair before ID.
            while i + 2 < buf.len() && buf[i + 2] == 0xFF {
                i += 1;
            }
            found_header = true;
            break;
        }
        i += 1;
    }
    if !found_header {
        return Err(FeetechError::NoHeader);
    }
    let rem = &buf[i..];
    if rem.len() < 6 {
        return Err(FeetechError::Truncated);
    }
    let id = rem[2];
    let len = rem[3];
    if len < 2 {
        return Err(FeetechError::BadLength(len));
    }
    let frame_len = usize::from(len) + 4;
    if rem.len() < frame_len {
        return Err(FeetechError::Truncated);
    }
    let expected = checksum(&rem[2..frame_len - 1]);
    let got = rem[frame_len - 1];
    if expected != got {
        return Err(FeetechError::BadChecksum { expected, got });
    }
    let instr_or_err = rem[4];
    let params = rem[5..frame_len - 1].to_vec();
    Ok((
        FeetechPacket {
            id,
            instr_or_err,
            params,
        },
        i + frame_len,
    ))
}

/// Parse a servo status reply packet from `buf`.
pub fn parse_status(buf: &[u8]) -> Result<StatusPacket, FeetechError> {
    let (pkt, _) = parse_packet(buf)?;
    Ok(StatusPacket {
        id: pkt.id,
        error: pkt.instr_or_err,
        params: pkt.params,
    })
}

/// Sign-magnitude encoder matching `h-core/src/sts.hpp:enc_signed`.
///
/// Typical `sign_bit` values:
/// - `15` for `GOAL_SPEED` (`0x2E`) and `PRESENT_SPEED` (`0x3A`)
/// - `10` for `PRESENT_LOAD` (`0x3C`)
/// - `11` for `OFFSET` (`0x1F`)
pub fn encode_signed_mag(val: i32, sign_bit: u8) -> u16 {
    debug_assert!((1..=15).contains(&sign_bit));
    let mask = (1u32 << sign_bit) - 1;
    let mag = val.unsigned_abs().min(mask) as u16;
    if val < 0 {
        mag | (1u16 << sign_bit)
    } else {
        mag
    }
}

/// Sign-magnitude decoder matching `h-core/src/sts.hpp:dec_signed`.
pub fn decode_signed_mag(raw: u16, sign_bit: u8) -> i32 {
    debug_assert!((1..=15).contains(&sign_bit));
    let sign_mask = 1u16 << sign_bit;
    let mag_mask = sign_mask - 1;
    let mag = i32::from(raw & mag_mask);
    if (raw & sign_mask) != 0 {
        -mag
    } else {
        mag
    }
}

/// Convert degrees to encoder steps matching `h-core/src/sts.cpp:deg_to_steps`.
pub fn deg_to_steps(deg: f64, sign: i32, zero: i32) -> i32 {
    zero + ((f64::from(sign) * deg * f64::from(STEPS_PER_REV)) / 360.0).round() as i32
}

/// Convert encoder steps to degrees matching `h-core/src/sts.cpp:steps_to_deg`.
pub fn steps_to_deg(steps: i32, sign: i32, zero: i32) -> f64 {
    f64::from(sign) * f64::from(steps - zero) * 360.0 / f64::from(STEPS_PER_REV)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ping_read_write_and_sync_write_match_hcore_sts_wire_format() {
        // PING ID=1: FF FF 01 02 01 FB  (~(1+2+1) & 0xFF = ~4 = 0xFB)
        let ping = build_ping(1);
        assert_eq!(ping, vec![0xFF, 0xFF, 0x01, 0x02, 0x01, 0xFB]);
        let (pkt, used) = parse_packet(&ping).unwrap();
        assert_eq!(used, 6);
        assert_eq!(pkt.id, 1);
        assert_eq!(pkt.instr_or_err, instr::PING);
        assert!(pkt.params.is_empty());

        // READ ID=1, PRESENT_POS (0x38), 15 bytes:
        // ID=1, LEN=4, INSTR=2, PARAMS=[0x38, 0x0F] -> sum=1+4+2+56+15=78=0x4E -> ~0x4E = 0xB1
        let rd = build_read(1, reg::PRESENT_POS, 15);
        assert_eq!(rd, vec![0xFF, 0xFF, 0x01, 0x04, 0x02, 0x38, 0x0F, 0xB1]);

        // WRITE ID=3, TORQUE_ENABLE (0x28), [1]:
        // ID=3, LEN=4, INSTR=3, PARAMS=[0x28, 0x01] -> sum=3+4+3+40+1=51=0x33 -> ~0x33 = 0xCC
        let wr = build_write_u8(3, reg::TORQUE_ENABLE, 1);
        assert_eq!(wr, vec![0xFF, 0xFF, 0x03, 0x04, 0x03, 0x28, 0x01, 0xCC]);

        // SYNC_WRITE GOAL_POS (0x2A), 2 bytes each for ID=1 (2048=0x0800) & ID=2 (3072=0x0C00):
        let p1 = 2048u16.to_le_bytes();
        let p2 = 3072u16.to_le_bytes();
        let sw = build_sync_write(reg::GOAL_POS, 2, &[(1, &p1), (2, &p2)]).unwrap();
        assert_eq!(sw[0..2], HEADER);
        assert_eq!(sw[2], BROADCAST_ID);
        assert_eq!(sw[4], instr::SYNC_WRITE);
        assert_eq!(sw[5], reg::GOAL_POS);
        assert_eq!(sw[6], 2);
        let (sw_pkt, sw_used) = parse_packet(&sw).unwrap();
        assert_eq!(sw_used, sw.len());
        assert_eq!(sw_pkt.id, BROADCAST_ID);
        assert_eq!(sw_pkt.instr_or_err, instr::SYNC_WRITE);
        assert_eq!(
            sw_pkt.params,
            vec![0x2A, 0x02, 1, 0x00, 0x08, 2, 0x00, 0x0C]
        );
    }

    #[test]
    fn parser_rejects_bad_checksum_truncated_and_resyncs_leading_junk() {
        let reply = build_status_packet(2, 0, &[0x00, 0x08]).unwrap();
        let st = parse_status(&reply).unwrap();
        assert_eq!(st.id, 2);
        assert_eq!(st.error, 0);
        assert_eq!(st.params, vec![0x00, 0x08]);

        // Leading noise bytes + extra 0xFF prefix still resyncs cleanly.
        let mut noisy = vec![0x00, 0x12, 0xFF, 0xFF, 0xFF];
        noisy.extend_from_slice(&reply[2..]);
        let (pkt, used) = parse_packet(&noisy).unwrap();
        assert_eq!(pkt.id, 2);
        assert_eq!(used, noisy.len());

        // Corrupted checksum fails cleanly.
        let mut bad = reply.clone();
        let last = bad.len() - 1;
        bad[last] ^= 0x01;
        assert!(matches!(
            parse_status(&bad),
            Err(FeetechError::BadChecksum { .. })
        ));

        // Truncated packet fails cleanly.
        assert_eq!(
            parse_status(&reply[..reply.len() - 1]),
            Err(FeetechError::Truncated)
        );
        assert_eq!(
            parse_status(&[0x01, 0x02, 0x03]),
            Err(FeetechError::NoHeader)
        );
    }

    #[test]
    fn sign_magnitude_angles_and_telemetry_block_roundtrip() {
        for &(val, bit) in &[
            (0, 15),
            (1200, 15),
            (-1200, 15),
            (500, 10),
            (-500, 10),
            (1024, 11),
            (-1024, 11),
        ] {
            let raw = encode_signed_mag(val, bit);
            assert_eq!(decode_signed_mag(raw, bit), val);
        }
        assert_eq!(encode_signed_mag(-250, 15), 250 | 0x8000);
        assert_eq!(decode_signed_mag(250 | 0x0400, 10), -250);

        assert_eq!(deg_to_steps(0.0, 1, CENTER_STEPS), 2048);
        assert_eq!(deg_to_steps(90.0, 1, CENTER_STEPS), 3072);
        assert_eq!(deg_to_steps(-90.0, 1, CENTER_STEPS), 1024);
        assert!((steps_to_deg(3072, 1, CENTER_STEPS) - 90.0).abs() < 1e-6);

        let tb = TelemetryBlock {
            position_steps: 2560,
            speed_steps_s: -420,
            load_permille: -315,
            voltage_v: 12.1,
            temp_c: 31,
            moving: true,
            current_ma: 260.0,
        };
        let bytes = tb.to_bytes();
        let decoded = TelemetryBlock::from_bytes(&bytes).unwrap();
        assert_eq!(decoded.position_steps, 2560);
        assert_eq!(decoded.speed_steps_s, -420);
        assert_eq!(decoded.load_permille, -315);
        assert!((decoded.voltage_v - 12.1).abs() < 1e-6);
        assert_eq!(decoded.temp_c, 31);
        assert!(decoded.moving);
        assert!((decoded.current_ma - 260.0).abs() < 1e-6);
    }
}
