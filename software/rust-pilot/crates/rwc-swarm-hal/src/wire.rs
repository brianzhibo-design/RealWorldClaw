//! Compact pure-Rust swarm wire protocol (zero external dependencies beyond `rwc-proto` CRC-16).
//!
//! Strictly distinguishes:
//! - **Downlink global broadcast** (`32 B`, `O(1)` regardless of fleet size `N`, `1.6 KB/s` @ 50 Hz),
//!   plus Crazyflie **CRTP payload adaptation** (`28 B <= 30 B`, stripping transport-redundant
//!   `magic(2)` + `crc16(2)` when carried over nRF ESB hardware CRC-16 + 1 B CRTP header);
//! - **Uplink node telemetry** (`26 B`, `O(N)` with `u32 t_meas_ms`, `pos_xyz`, `vel_xyz`,
//!   `fault_ticket_bits`, `batt_mv`, and `crc16`).

use rwc_proto::crc16_ccitt_false;
use rwc_swarm_core::{NodeId, NodeTelemetry, Vec3};
use serde::{Deserialize, Serialize};

use crate::error::HalError;

/// Exact byte length of the downlink global broadcast wire frame.
pub const DOWNLINK_FRAME_LEN: usize = 32;
/// Exact byte length of the CRTP-adapted downlink payload (`<= 30 B` Crazyflie CRTP limit).
pub const CRTP_DOWNLINK_PAYLOAD_LEN: usize = 28;
/// Crazyflie CRTP maximum payload bytes per packet (used in compile/unit assertions).
pub const CRTP_MAX_PAYLOAD_LEN: usize = 30;
/// Exact byte length of the uplink per-node telemetry wire frame.
pub const UPLINK_FRAME_LEN: usize = 26;

/// Leading 2-byte sync magic for the 32 B downlink broadcast frame.
pub const DOWNLINK_MAGIC: [u8; 2] = [0xA5, 0x5A];
/// Current wire protocol version encoded in the upper nibble of `ver_flags`.
pub const WIRE_PROTO_VERSION: u8 = 1;
/// Hard safety floor for mandatory low-battery return-to-base reserve (seconds).
pub const MIN_BATT_FLOOR_S: u8 = 15;

/// Bit flags inside the low 4 bits of `ver_flags` in [`DownlinkBroadcastFrame`].
pub mod downlink_ver_flags {
    pub const ESTOP_LATCHED: u8 = 0x01;
    pub const HAND_PRESENT: u8 = 0x02;
    pub const FORCE_LAND_IGNORE_AI: u8 = 0x04;
    pub const CALIBRATION_RIG_MODE: u8 = 0x08;
}

/// Extra scheduling status flags inside byte 29 (`flags`) of [`DownlinkBroadcastFrame`].
pub mod downlink_sched_flags {
    pub const CORRIDOR_BACKPRESSURE: u8 = 0x01;
    pub const OBSTACLE_LOCK_ACTIVE: u8 = 0x02;
    pub const LATENCY_SLOWDOWN_ACTIVE: u8 = 0x04;
    pub const DEADMAN_HEALTHY: u8 = 0x08;
}

/// Bit flags inside `fault_ticket_bits` (`u16`) of [`UplinkTelemetryFrame`].
pub mod uplink_fault_bits {
    pub const ESTOP_LATCHED: u16 = 1 << 0;
    pub const WATCHDOG_HOLD: u16 = 1 << 1;
    pub const WATCHDOG_STOP_LAND: u16 = 1 << 2;
    pub const LOCALIZATION_LOST: u16 = 1 << 3;
    pub const LOW_BATTERY_RTB: u16 = 1 << 4;
    pub const PGS_INFEASIBLE_HOLD: u16 = 1 << 5;
    pub const TICKET_ACTIVE: u16 = 1 << 6;
    pub const TICKET_PRIORITY_SHIFT: u16 = 7;
    pub const TICKET_PRIORITY_MASK: u16 = 0b11 << 7;
}

/// High-level broadcast scheduling mode encoded in byte 3 (`sched_mode`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default, Serialize, Deserialize)]
#[repr(u8)]
pub enum BroadcastSchedMode {
    Estop = 0,
    Land = 1,
    #[default]
    Hold = 2,
    SurfaceQuota = 3,
    LineCorridor = 4,
    PointTicket = 5,
    HybridActive = 6,
}

impl BroadcastSchedMode {
    pub const fn from_u8(raw: u8) -> Result<Self, u8> {
        match raw {
            0 => Ok(Self::Estop),
            1 => Ok(Self::Land),
            2 => Ok(Self::Hold),
            3 => Ok(Self::SurfaceQuota),
            4 => Ok(Self::LineCorridor),
            5 => Ok(Self::PointTicket),
            6 => Ok(Self::HybridActive),
            other => Err(other),
        }
    }
}

/// Quantize meters to clamped millimeters (`i16`, ±32.767 m). Non-finite maps to `0`.
#[inline]
pub fn meters_to_i16_mm(meters: f32) -> i16 {
    if !meters.is_finite() {
        return 0;
    }
    let mm = (meters * 1000.0).round();
    if mm >= f32::from(i16::MAX) {
        i16::MAX
    } else if mm <= f32::from(i16::MIN) {
        i16::MIN
    } else {
        mm as i16
    }
}

/// Quantize velocity (m/s) to clamped `2 cm/s` steps (`i8`, ±2.54 m/s). Non-finite maps to `0`.
#[inline]
pub fn vel_to_i8_2cm_s(vel_m_s: f32) -> i8 {
    if !vel_m_s.is_finite() {
        return 0;
    }
    let units = (vel_m_s * 50.0).round();
    if units >= f32::from(i8::MAX) {
        i8::MAX
    } else if units <= f32::from(i8::MIN) {
        i8::MIN
    } else {
        units as i8
    }
}

/// Quantize non-negative speed cap (m/s) to clamped `mm/s` (`u16`, up to 65.535 m/s).
#[inline]
pub fn speed_to_u16_mm_s(speed_m_s: f32) -> u16 {
    if !speed_m_s.is_finite() || speed_m_s <= 0.0 {
        return 0;
    }
    let mm_s = (speed_m_s * 1000.0).round();
    if mm_s >= f32::from(u16::MAX) {
        u16::MAX
    } else {
        mm_s as u16
    }
}

/// Fixed 32-byte downlink global broadcast frame (`O(1)` bandwidth for any fleet size `N`).
///
/// Exact byte layout:
/// - `[0..2]`   `magic` (`0xA5, 0x5A`)
/// - `[2]`      `ver_flags` (hi 4 bits = protocol version `1`; lo 4 bits = [`downlink_ver_flags`])
/// - `[3]`      `sched_mode` ([`BroadcastSchedMode`])
/// - `[4..6]`   `seq` (`u16` LE)
/// - `[6..10]`  `epoch_ms` (`u32` LE — 49.7 day monotonic period)
/// - `[10..16]` `hand_xyz_mm` (`[i16; 3]` LE, mm)
/// - `[16..19]` `hand_vxyz_2cm_s` (`[i8; 3]`, 2 cm/s units)
/// - `[19..21]` `global_v_cap_mm_s` (`u16` LE, mm/s)
/// - `[21..23]` `active_layer_mask` (`u16` LE)
/// - `[23..28]` `estop_or_token` (`[u8; 5]`)
/// - `[28]`     `batt_floor_s` (`u8`, hard floor `>= 15 s`)
/// - `[29]`     `flags` (`u8`, [`downlink_sched_flags`])
/// - `[30..32]` `crc16` (`u16` LE, CRC-16/CCITT-FALSE over `[0..30]`)
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct DownlinkBroadcastFrame {
    pub version: u8,
    pub ver_flags_low: u8,
    pub sched_mode: BroadcastSchedMode,
    pub seq: u16,
    pub epoch_ms: u32,
    pub hand_xyz_mm: [i16; 3],
    pub hand_vxyz_2cm_s: [i8; 3],
    pub global_v_cap_mm_s: u16,
    pub active_layer_mask: u16,
    pub estop_or_token: [u8; 5],
    pub batt_floor_s: u8,
    pub flags: u8,
}

impl Default for DownlinkBroadcastFrame {
    fn default() -> Self {
        Self {
            version: WIRE_PROTO_VERSION,
            ver_flags_low: 0,
            sched_mode: BroadcastSchedMode::Hold,
            seq: 0,
            epoch_ms: 0,
            hand_xyz_mm: [0; 3],
            hand_vxyz_2cm_s: [0; 3],
            global_v_cap_mm_s: 0,
            active_layer_mask: 0,
            estop_or_token: [0; 5],
            batt_floor_s: MIN_BATT_FLOOR_S,
            flags: 0,
        }
    }
}

impl DownlinkBroadcastFrame {
    /// Constructs a sanitized downlink broadcast frame (clamping `batt_floor_s >= MIN_BATT_FLOOR_S`
    /// and forcing `global_v_cap_mm_s = 0` whenever ESTOP is latched).
    #[allow(clippy::too_many_arguments)]
    pub fn build(
        sched_mode: BroadcastSchedMode,
        seq: u16,
        epoch_ms: u32,
        hand_pos_m: Option<Vec3>,
        hand_vel_m_s: Option<Vec3>,
        global_v_cap_m_s: f32,
        active_layer_mask: u16,
        estop_latched: bool,
        estop_or_token: [u8; 5],
        batt_floor_s: u8,
        flags: u8,
    ) -> Self {
        let mut ver_flags_low = 0u8;
        let effective_mode = if estop_latched {
            ver_flags_low |= downlink_ver_flags::ESTOP_LATCHED;
            BroadcastSchedMode::Estop
        } else {
            sched_mode
        };
        let hand_xyz_mm = if let Some(p) = hand_pos_m {
            ver_flags_low |= downlink_ver_flags::HAND_PRESENT;
            [
                meters_to_i16_mm(p.x),
                meters_to_i16_mm(p.y),
                meters_to_i16_mm(p.z),
            ]
        } else {
            [0; 3]
        };
        let hand_vxyz_2cm_s = if let Some(v) = hand_vel_m_s {
            [
                vel_to_i8_2cm_s(v.x),
                vel_to_i8_2cm_s(v.y),
                vel_to_i8_2cm_s(v.z),
            ]
        } else {
            [0; 3]
        };
        let v_cap_mm_s = if estop_latched {
            0
        } else {
            speed_to_u16_mm_s(global_v_cap_m_s)
        };
        Self {
            version: WIRE_PROTO_VERSION,
            ver_flags_low,
            sched_mode: effective_mode,
            seq,
            epoch_ms,
            hand_xyz_mm,
            hand_vxyz_2cm_s,
            global_v_cap_mm_s: v_cap_mm_s,
            active_layer_mask,
            estop_or_token,
            batt_floor_s: batt_floor_s.max(MIN_BATT_FLOOR_S),
            flags,
        }
    }

    #[inline]
    pub const fn is_estop(&self) -> bool {
        (self.ver_flags_low & downlink_ver_flags::ESTOP_LATCHED) != 0
            || matches!(self.sched_mode, BroadcastSchedMode::Estop)
    }

    #[inline]
    pub fn global_v_cap_m_s(&self) -> f32 {
        f32::from(self.global_v_cap_mm_s) * 1e-3
    }

    #[inline]
    pub fn hand_pos_m(&self) -> Option<Vec3> {
        if (self.ver_flags_low & downlink_ver_flags::HAND_PRESENT) == 0 {
            return None;
        }
        Some(Vec3::new(
            f32::from(self.hand_xyz_mm[0]) * 1e-3,
            f32::from(self.hand_xyz_mm[1]) * 1e-3,
            f32::from(self.hand_xyz_mm[2]) * 1e-3,
        ))
    }

    #[inline]
    pub fn hand_vel_m_s(&self) -> Vec3 {
        Vec3::new(
            f32::from(self.hand_vxyz_2cm_s[0]) * 0.02,
            f32::from(self.hand_vxyz_2cm_s[1]) * 0.02,
            f32::from(self.hand_vxyz_2cm_s[2]) * 0.02,
        )
    }

    /// Encodes the full 32-byte downlink broadcast frame with leading magic and trailing CRC-16.
    pub fn encode(&self) -> [u8; DOWNLINK_FRAME_LEN] {
        let mut buf = [0u8; DOWNLINK_FRAME_LEN];
        buf[0..2].copy_from_slice(&DOWNLINK_MAGIC);
        let payload = self.encode_crtp_payload();
        buf[2..30].copy_from_slice(&payload);
        let crc = crc16_ccitt_false(&buf[0..30]);
        buf[30..32].copy_from_slice(&crc.to_le_bytes());
        buf
    }

    /// Decodes and validates a 32-byte downlink broadcast frame (magic, version, mode, CRC-16).
    pub fn decode(raw: &[u8]) -> Result<Self, HalError> {
        if raw.len() != DOWNLINK_FRAME_LEN {
            return Err(HalError::Wire(format!(
                "downlink frame length mismatch: expected {DOWNLINK_FRAME_LEN}, got {}",
                raw.len()
            )));
        }
        if raw[0..2] != DOWNLINK_MAGIC {
            return Err(HalError::Wire("downlink frame bad magic bytes".to_owned()));
        }
        let expected_crc = u16::from_le_bytes([raw[30], raw[31]]);
        let computed_crc = crc16_ccitt_false(&raw[0..30]);
        if expected_crc != computed_crc {
            return Err(HalError::Wire(format!(
                "downlink CRC-16 mismatch: expected 0x{expected_crc:04X}, got 0x{computed_crc:04X}"
            )));
        }
        Self::decode_crtp_payload(&raw[2..30])
    }

    /// Encodes the header-and-CRC-stripped 28-byte payload (`<= 30 B` CRTP limit) for
    /// Crazyflie / ESP-Drone CRTP links where nRF ESB hardware provides framing and CRC-16.
    pub fn encode_crtp_payload(&self) -> [u8; CRTP_DOWNLINK_PAYLOAD_LEN] {
        let mut p = [0u8; CRTP_DOWNLINK_PAYLOAD_LEN];
        let clamped_batt = self.batt_floor_s.max(MIN_BATT_FLOOR_S);
        let ver_byte = ((self.version & 0x0F) << 4) | (self.ver_flags_low & 0x0F);
        p[0] = ver_byte;
        p[1] = self.sched_mode as u8;
        p[2..4].copy_from_slice(&self.seq.to_le_bytes());
        p[4..8].copy_from_slice(&self.epoch_ms.to_le_bytes());
        p[8..10].copy_from_slice(&self.hand_xyz_mm[0].to_le_bytes());
        p[10..12].copy_from_slice(&self.hand_xyz_mm[1].to_le_bytes());
        p[12..14].copy_from_slice(&self.hand_xyz_mm[2].to_le_bytes());
        p[14] = self.hand_vxyz_2cm_s[0] as u8;
        p[15] = self.hand_vxyz_2cm_s[1] as u8;
        p[16] = self.hand_vxyz_2cm_s[2] as u8;
        p[17..19].copy_from_slice(&self.global_v_cap_mm_s.to_le_bytes());
        p[19..21].copy_from_slice(&self.active_layer_mask.to_le_bytes());
        p[21..26].copy_from_slice(&self.estop_or_token);
        p[26] = clamped_batt;
        p[27] = self.flags;
        p
    }

    /// Decodes a 28-byte CRTP-stripped downlink payload back into [`DownlinkBroadcastFrame`].
    pub fn decode_crtp_payload(p: &[u8]) -> Result<Self, HalError> {
        if p.len() != CRTP_DOWNLINK_PAYLOAD_LEN {
            return Err(HalError::Wire(format!(
                "CRTP downlink payload length mismatch: expected {CRTP_DOWNLINK_PAYLOAD_LEN}, got {}",
                p.len()
            )));
        }
        let version = (p[0] >> 4) & 0x0F;
        if version != WIRE_PROTO_VERSION {
            return Err(HalError::Wire(format!(
                "unsupported downlink wire version {version} (expected {WIRE_PROTO_VERSION})"
            )));
        }
        let ver_flags_low = p[0] & 0x0F;
        let sched_mode = BroadcastSchedMode::from_u8(p[1])
            .map_err(|b| HalError::Wire(format!("unknown broadcast sched_mode 0x{b:02X}")))?;
        let seq = u16::from_le_bytes([p[2], p[3]]);
        let epoch_ms = u32::from_le_bytes([p[4], p[5], p[6], p[7]]);
        let hand_xyz_mm = [
            i16::from_le_bytes([p[8], p[9]]),
            i16::from_le_bytes([p[10], p[11]]),
            i16::from_le_bytes([p[12], p[13]]),
        ];
        let hand_vxyz_2cm_s = [p[14] as i8, p[15] as i8, p[16] as i8];
        let global_v_cap_mm_s = u16::from_le_bytes([p[17], p[18]]);
        let active_layer_mask = u16::from_le_bytes([p[19], p[20]]);
        let mut estop_or_token = [0u8; 5];
        estop_or_token.copy_from_slice(&p[21..26]);
        let batt_floor_s = p[26].max(MIN_BATT_FLOOR_S);
        let flags = p[27];

        Ok(Self {
            version,
            ver_flags_low,
            sched_mode,
            seq,
            epoch_ms,
            hand_xyz_mm,
            hand_vxyz_2cm_s,
            global_v_cap_mm_s,
            active_layer_mask,
            estop_or_token,
            batt_floor_s,
            flags,
        })
    }
}

/// Fixed 26-byte uplink per-node telemetry frame (`O(N)` uplink: 65 KB/s @ 25 Hz for 100 nodes,
/// or 23.1 KB/s under active/parked rate tiering).
///
/// Exact byte layout:
/// - `[0..2]`   `node_id` (`u16` LE)
/// - `[2..4]`   `seq` (`u16` LE)
/// - `[4..8]`   `t_meas_ms` (`u32` LE — monotonic sensor timestamp)
/// - `[8..14]`  `pos_xyz_mm` (`[i16; 3]` LE, mm)
/// - `[14..20]` `vel_xyz_mm_s` (`[i16; 3]` LE, mm/s)
/// - `[20..22]` `fault_ticket_bits` (`u16` LE, [`uplink_fault_bits`])
/// - `[22..24]` `batt_mv` (`u16` LE, millivolts)
/// - `[24..26]` `crc16` (`u16` LE, CRC-16/CCITT-FALSE over `[0..24]`)
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub struct UplinkTelemetryFrame {
    pub node_id: NodeId,
    pub seq: u16,
    pub t_meas_ms: u32,
    pub pos_xyz_mm: [i16; 3],
    pub vel_xyz_mm_s: [i16; 3],
    pub fault_ticket_bits: u16,
    pub batt_mv: u16,
}

impl UplinkTelemetryFrame {
    /// Packs L1 [`NodeTelemetry`] into a compact 26-byte uplink wire frame.
    pub fn from_node_telemetry(telem: &NodeTelemetry, seq: u16, fault_ticket_bits: u16) -> Self {
        Self {
            node_id: telem.node_id,
            seq,
            t_meas_ms: telem.t_meas_ms,
            pos_xyz_mm: [
                meters_to_i16_mm(telem.pos.x),
                meters_to_i16_mm(telem.pos.y),
                meters_to_i16_mm(telem.pos.z),
            ],
            vel_xyz_mm_s: [
                meters_to_i16_mm(telem.vel.x),
                meters_to_i16_mm(telem.vel.y),
                meters_to_i16_mm(telem.vel.z),
            ],
            fault_ticket_bits,
            batt_mv: telem.batt_mv,
        }
    }

    /// Converts back to L1 [`NodeTelemetry`] in SI meters and m/s.
    pub fn to_node_telemetry(&self, yaw_rad: f32, batt_rem_s: u16) -> NodeTelemetry {
        NodeTelemetry {
            node_id: self.node_id,
            t_meas_ms: self.t_meas_ms,
            pos: Vec3::new(
                f32::from(self.pos_xyz_mm[0]) * 1e-3,
                f32::from(self.pos_xyz_mm[1]) * 1e-3,
                f32::from(self.pos_xyz_mm[2]) * 1e-3,
            ),
            vel: Vec3::new(
                f32::from(self.vel_xyz_mm_s[0]) * 1e-3,
                f32::from(self.vel_xyz_mm_s[1]) * 1e-3,
                f32::from(self.vel_xyz_mm_s[2]) * 1e-3,
            ),
            yaw_rad,
            batt_mv: self.batt_mv,
            batt_rem_s,
        }
    }

    /// Encodes the exact 26-byte uplink telemetry frame with trailing CRC-16/CCITT-FALSE.
    pub fn encode(&self) -> [u8; UPLINK_FRAME_LEN] {
        let mut buf = [0u8; UPLINK_FRAME_LEN];
        buf[0..2].copy_from_slice(&self.node_id.to_le_bytes());
        buf[2..4].copy_from_slice(&self.seq.to_le_bytes());
        buf[4..8].copy_from_slice(&self.t_meas_ms.to_le_bytes());
        buf[8..10].copy_from_slice(&self.pos_xyz_mm[0].to_le_bytes());
        buf[10..12].copy_from_slice(&self.pos_xyz_mm[1].to_le_bytes());
        buf[12..14].copy_from_slice(&self.pos_xyz_mm[2].to_le_bytes());
        buf[14..16].copy_from_slice(&self.vel_xyz_mm_s[0].to_le_bytes());
        buf[16..18].copy_from_slice(&self.vel_xyz_mm_s[1].to_le_bytes());
        buf[18..20].copy_from_slice(&self.vel_xyz_mm_s[2].to_le_bytes());
        buf[20..22].copy_from_slice(&self.fault_ticket_bits.to_le_bytes());
        buf[22..24].copy_from_slice(&self.batt_mv.to_le_bytes());
        let crc = crc16_ccitt_false(&buf[0..24]);
        buf[24..26].copy_from_slice(&crc.to_le_bytes());
        buf
    }

    /// Decodes and validates a 26-byte uplink telemetry frame (length + CRC-16).
    pub fn decode(raw: &[u8]) -> Result<Self, HalError> {
        if raw.len() != UPLINK_FRAME_LEN {
            return Err(HalError::Wire(format!(
                "uplink frame length mismatch: expected {UPLINK_FRAME_LEN}, got {}",
                raw.len()
            )));
        }
        let expected_crc = u16::from_le_bytes([raw[24], raw[25]]);
        let computed_crc = crc16_ccitt_false(&raw[0..24]);
        if expected_crc != computed_crc {
            return Err(HalError::Wire(format!(
                "uplink CRC-16 mismatch: expected 0x{expected_crc:04X}, got 0x{computed_crc:04X}"
            )));
        }
        Ok(Self {
            node_id: u16::from_le_bytes([raw[0], raw[1]]),
            seq: u16::from_le_bytes([raw[2], raw[3]]),
            t_meas_ms: u32::from_le_bytes([raw[4], raw[5], raw[6], raw[7]]),
            pos_xyz_mm: [
                i16::from_le_bytes([raw[8], raw[9]]),
                i16::from_le_bytes([raw[10], raw[11]]),
                i16::from_le_bytes([raw[12], raw[13]]),
            ],
            vel_xyz_mm_s: [
                i16::from_le_bytes([raw[14], raw[15]]),
                i16::from_le_bytes([raw[16], raw[17]]),
                i16::from_le_bytes([raw[18], raw[19]]),
            ],
            fault_ticket_bits: u16::from_le_bytes([raw[20], raw[21]]),
            batt_mv: u16::from_le_bytes([raw[22], raw[23]]),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn downlink_32b_and_crtp_28b_roundtrip_and_boundaries() {
        const _: () = assert!(CRTP_DOWNLINK_PAYLOAD_LEN == 28);
        const _: () = assert!(CRTP_DOWNLINK_PAYLOAD_LEN <= CRTP_MAX_PAYLOAD_LEN);
        const _: () = assert!(DOWNLINK_FRAME_LEN == 32);

        let frame = DownlinkBroadcastFrame::build(
            BroadcastSchedMode::HybridActive,
            42_001,
            u32::MAX - 5, // verify u32 49.7-day wrap boundary
            Some(Vec3::new(1.234, -2.500, 0.850)),
            Some(Vec3::new(0.50, -1.20, 0.10)),
            0.217,
            0b0000_0111,
            false,
            [1, 2, 3, 4, 5],
            5, // below MIN_BATT_FLOOR_S=15 -> must clamp up to 15!
            downlink_sched_flags::CORRIDOR_BACKPRESSURE
                | downlink_sched_flags::LATENCY_SLOWDOWN_ACTIVE,
        );
        assert_eq!(frame.batt_floor_s, MIN_BATT_FLOOR_S);

        let wire = frame.encode();
        assert_eq!(wire.len(), 32);
        assert_eq!(&wire[0..2], &DOWNLINK_MAGIC);

        let decoded = DownlinkBroadcastFrame::decode(&wire).unwrap();
        assert_eq!(decoded, frame);
        assert_eq!(decoded.epoch_ms, u32::MAX - 5);
        assert!((decoded.global_v_cap_m_s() - 0.217).abs() < 1e-3);
        let hand = decoded.hand_pos_m().unwrap();
        assert!((hand.x - 1.234).abs() < 1e-3);
        assert!((hand.y + 2.500).abs() < 1e-3);
        assert!((hand.z - 0.850).abs() < 1e-3);

        // CRTP adaptation strips magic(2) and crc16(2) -> exact 28 B <= 30 B
        let crtp = frame.encode_crtp_payload();
        assert_eq!(crtp.len(), 28);
        assert!(crtp.len() <= 30);
        assert_eq!(&crtp[..], &wire[2..30]);
        let from_crtp = DownlinkBroadcastFrame::decode_crtp_payload(&crtp).unwrap();
        assert_eq!(from_crtp, frame);
    }

    #[test]
    fn downlink_rejects_bad_crc_magic_version_and_length() {
        let frame = DownlinkBroadcastFrame::build(
            BroadcastSchedMode::LineCorridor,
            7,
            123_456,
            None,
            None,
            0.388,
            1,
            false,
            [0; 5],
            20,
            0,
        );
        let wire = frame.encode();

        let mut bad_crc = wire;
        bad_crc[15] ^= 0x01;
        assert!(matches!(
            DownlinkBroadcastFrame::decode(&bad_crc),
            Err(HalError::Wire(_))
        ));

        let mut bad_magic = wire;
        bad_magic[0] = 0x00;
        assert!(matches!(
            DownlinkBroadcastFrame::decode(&bad_magic),
            Err(HalError::Wire(_))
        ));

        let mut bad_ver_crtp = frame.encode_crtp_payload();
        bad_ver_crtp[0] = (2 << 4) | (bad_ver_crtp[0] & 0x0F);
        assert!(matches!(
            DownlinkBroadcastFrame::decode_crtp_payload(&bad_ver_crtp),
            Err(HalError::Wire(_))
        ));

        assert!(matches!(
            DownlinkBroadcastFrame::decode(&wire[..31]),
            Err(HalError::Wire(_))
        ));
        assert!(matches!(
            DownlinkBroadcastFrame::decode_crtp_payload(&[0u8; 29]),
            Err(HalError::Wire(_))
        ));
    }

    #[test]
    fn downlink_estop_forces_zero_speed_and_estop_mode() {
        let frame = DownlinkBroadcastFrame::build(
            BroadcastSchedMode::HybridActive,
            1,
            500,
            None,
            None,
            0.50,
            0xFFFF,
            true,
            *b"ESTOP",
            30,
            0,
        );
        assert!(frame.is_estop());
        assert_eq!(frame.sched_mode, BroadcastSchedMode::Estop);
        assert_eq!(frame.global_v_cap_mm_s, 0);
    }

    #[test]
    fn uplink_26b_roundtrip_saturation_and_crc_check() {
        const _: () = assert!(UPLINK_FRAME_LEN == 26);

        let telem = NodeTelemetry {
            node_id: 47,
            t_meas_ms: 0xFFFF_FFF0,
            pos: Vec3::new(-1.250, 3.400, 1.500),
            vel: Vec3::new(0.217, -0.107, 0.050),
            yaw_rad: 0.75,
            batt_mv: 3820,
            batt_rem_s: 145,
        };
        let bits =
            uplink_fault_bits::TICKET_ACTIVE | (3 << uplink_fault_bits::TICKET_PRIORITY_SHIFT);
        let frame = UplinkTelemetryFrame::from_node_telemetry(&telem, 999, bits);
        let wire = frame.encode();
        assert_eq!(wire.len(), 26);

        let decoded = UplinkTelemetryFrame::decode(&wire).unwrap();
        assert_eq!(decoded, frame);
        let restored = decoded.to_node_telemetry(0.75, 145);
        assert_eq!(restored.node_id, 47);
        assert_eq!(restored.t_meas_ms, 0xFFFF_FFF0);
        assert!((restored.pos.x + 1.250).abs() < 1e-3);
        assert!((restored.vel.x - 0.217).abs() < 1e-3);
        assert_eq!(restored.batt_mv, 3820);

        // Extreme non-finite and out-of-range values saturate cleanly without panic
        assert_eq!(meters_to_i16_mm(f32::NAN), 0);
        assert_eq!(meters_to_i16_mm(f32::INFINITY), 0);
        assert_eq!(meters_to_i16_mm(100.0), i16::MAX);
        assert_eq!(meters_to_i16_mm(-100.0), i16::MIN);
        assert_eq!(vel_to_i8_2cm_s(10.0), i8::MAX);
        assert_eq!(vel_to_i8_2cm_s(-10.0), i8::MIN);
        assert_eq!(speed_to_u16_mm_s(-5.0), 0);
        assert_eq!(speed_to_u16_mm_s(100.0), u16::MAX);

        // Corrupt 1 bit -> rejected
        let mut bad = wire;
        bad[10] ^= 0x80;
        assert!(matches!(
            UplinkTelemetryFrame::decode(&bad),
            Err(HalError::Wire(_))
        ));
    }
}
