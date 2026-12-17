//! 96-byte 1-Wire identity record (`layout_ver = 0x21`) and 32-byte calibration record.
//!
//! Matches `rwc_h1a/ident.py` and `Core::identify` in `h-core/src/core.cpp`.

use std::fmt;

use crate::crc::crc16_ccitt_false;
use crate::manifest::{ModuleClass, ModuleSpec, PortKind};

pub const LAYOUT_V2: u8 = 0x20;
pub const LAYOUT_H: u8 = 0x21;
pub const RECORD_LEN: usize = 96;
pub const CALIB_LEN: usize = 32;
pub const EEPROM_IMAGE_LEN: usize = RECORD_LEN + CALIB_LEN;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct IdentityRecord {
    pub layout: u8,
    pub class: ModuleClass,
    pub flags: u8,
    pub vendor_id: u16,
    pub product_id: u16,
    pub hw_version: (u8, u8),
    pub serial: u32,
    pub v5_max_ma: u16,
    pub v5_peak_ma: u16,
    pub input_cap_uf: u8,
    pub i2c_addr: u8,
    pub i2c_fast: bool,
    pub model: String,
    pub manifest_digest: [u8; 8],
    pub manifest_version: (u8, u8, u16),
    pub mfg_week: u8,
    pub mfg_year: u8,
    pub port_kind: Option<PortKind>,
    pub h_flags: u8,
    pub v12_max_ma: u16,
    pub v12_peak_ma: u16,
    pub servo_mask: u32,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CalibRecord {
    pub load_scale: f32,
    pub load_offset: i32,
    pub zeros: [i16; 5],
    pub grip_torque_cap: u16,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum IdentityError {
    BadLength,
    BadMagic,
    BadLayout,
    BadCrc,
    BadClass,
    BadVendor,
    BadCurrent,
}

impl fmt::Display for IdentityError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::BadLength => f.write_str("identity record must be 96 bytes"),
            Self::BadMagic => f.write_str("identity record missing 'RW' magic"),
            Self::BadLayout => f.write_str("unsupported layout version or length byte"),
            Self::BadCrc => f.write_str("identity record CRC-16 mismatch"),
            Self::BadClass => f.write_str("invalid module class"),
            Self::BadVendor => f.write_str("vendor_id 0 is invalid"),
            Self::BadCurrent => f.write_str("5V current exceeds layout limit"),
        }
    }
}

impl std::error::Error for IdentityError {}

/// Build a 96-byte H-class identity record matching `ident.py:build_record`.
pub fn build_record(
    spec: &ModuleSpec,
    serial: u32,
    hw: (u8, u8),
    mfg_year_week: (u8, u8),
) -> [u8; RECORD_LEN] {
    let mut rec = [0u8; RECORD_LEN];
    rec[0] = b'R';
    rec[1] = b'W';
    rec[2] = LAYOUT_H;
    rec[3] = RECORD_LEN as u8;
    rec[4] = spec.class as u8;
    rec[5] = spec.flags;
    rec[6..8].copy_from_slice(&spec.vendor_id.to_le_bytes());
    rec[8..10].copy_from_slice(&spec.product_id.to_le_bytes());
    rec[10] = hw.0;
    rec[11] = hw.1;
    rec[12..16].copy_from_slice(&serial.to_le_bytes());

    rec[0x10..0x12].copy_from_slice(&spec.v5_max_ma.to_le_bytes());
    rec[0x12..0x14].copy_from_slice(&spec.v5_peak_ma.to_le_bytes());
    rec[0x14] = spec.input_cap_uf;
    rec[0x15] = 0;
    rec[0x16] = spec.i2c_addr;
    rec[0x17] = u8::from(spec.i2c_fast);

    let mb = spec.model.as_bytes();
    let mlen = mb.len().min(16);
    rec[0x20..0x20 + mlen].copy_from_slice(&mb[..mlen]);
    rec[0x30..0x38].copy_from_slice(&spec.digest);

    rec[0x38] = spec.manifest_version.0;
    rec[0x39] = spec.manifest_version.1;
    rec[0x3A..0x3C].copy_from_slice(&spec.manifest_version.2.to_le_bytes());
    rec[0x3C] = mfg_year_week.1;
    rec[0x3D] = mfg_year_week.0;

    rec[0x42] = spec.port_kind as u8;
    rec[0x43] = spec.h_flags;
    rec[0x44..0x46].copy_from_slice(&(spec.v12_max_ma / 10).to_le_bytes());
    rec[0x46..0x48].copy_from_slice(&(spec.v12_peak_ma / 10).to_le_bytes());
    rec[0x48..0x4C].copy_from_slice(&spec.servo_mask.to_le_bytes());

    let crc = crc16_ccitt_false(&rec[..0x5E]);
    rec[0x5E..0x60].copy_from_slice(&crc.to_le_bytes());
    rec
}

/// Parse and validate a 96-byte identity record in the same order as `Core::identify`.
pub fn parse_record(rec: &[u8]) -> Result<IdentityRecord, IdentityError> {
    if rec.len() != RECORD_LEN {
        return Err(IdentityError::BadLength);
    }
    if &rec[0..2] != b"RW" {
        return Err(IdentityError::BadMagic);
    }
    let layout = rec[2];
    if (layout != LAYOUT_V2 && layout != LAYOUT_H) || rec[3] != RECORD_LEN as u8 {
        return Err(IdentityError::BadLayout);
    }
    let crc = u16::from_le_bytes([rec[0x5E], rec[0x5F]]);
    if crc != crc16_ccitt_false(&rec[..0x5E]) {
        return Err(IdentityError::BadCrc);
    }
    let class = ModuleClass::from_u8(rec[4]).ok_or(IdentityError::BadClass)?;
    let vendor_id = u16::from_le_bytes([rec[6], rec[7]]);
    if vendor_id == 0 {
        return Err(IdentityError::BadVendor);
    }
    let v5_max_ma = u16::from_le_bytes([rec[0x10], rec[0x11]]);
    let v5_peak_ma = u16::from_le_bytes([rec[0x12], rec[0x13]]);
    let (lim_max, lim_peak) = if layout == LAYOUT_H {
        (1200, 1500)
    } else {
        (700, 750)
    };
    if v5_max_ma > lim_max || v5_peak_ma > lim_peak {
        return Err(IdentityError::BadCurrent);
    }
    let model_raw = &rec[0x20..0x30];
    let model_end = model_raw
        .iter()
        .rposition(|&b| b != 0)
        .map_or(0, |idx| idx + 1);
    let model = String::from_utf8_lossy(&model_raw[..model_end]).into_owned();
    let mut manifest_digest = [0u8; 8];
    manifest_digest.copy_from_slice(&rec[0x30..0x38]);

    let (port_kind, h_flags, v12_max_ma, v12_peak_ma, servo_mask) = if layout == LAYOUT_H {
        (
            PortKind::from_u8(rec[0x42]),
            rec[0x43],
            u16::from_le_bytes([rec[0x44], rec[0x45]]).saturating_mul(10),
            u16::from_le_bytes([rec[0x46], rec[0x47]]).saturating_mul(10),
            u32::from_le_bytes([rec[0x48], rec[0x49], rec[0x4A], rec[0x4B]]),
        )
    } else {
        (None, 0, 0, 0, 0)
    };

    Ok(IdentityRecord {
        layout,
        class,
        flags: rec[5],
        vendor_id,
        product_id: u16::from_le_bytes([rec[8], rec[9]]),
        hw_version: (rec[10], rec[11]),
        serial: u32::from_le_bytes([rec[12], rec[13], rec[14], rec[15]]),
        v5_max_ma,
        v5_peak_ma,
        input_cap_uf: rec[0x14],
        i2c_addr: rec[0x16],
        i2c_fast: rec[0x17] != 0,
        model,
        manifest_digest,
        manifest_version: (
            rec[0x38],
            rec[0x39],
            u16::from_le_bytes([rec[0x3A], rec[0x3B]]),
        ),
        mfg_week: rec[0x3C],
        mfg_year: rec[0x3D],
        port_kind,
        h_flags,
        v12_max_ma,
        v12_peak_ma,
        servo_mask,
    })
}

/// Build a 32-byte H-class calibration record (EEPROM offset `0x60..0x7F`).
pub fn build_calib(cal: &CalibRecord) -> [u8; CALIB_LEN] {
    let mut b = [0u8; CALIB_LEN];
    b[0..4].copy_from_slice(&cal.load_scale.to_le_bytes());
    b[4..8].copy_from_slice(&cal.load_offset.to_le_bytes());
    for (i, &z) in cal.zeros.iter().enumerate() {
        b[8 + 2 * i..10 + 2 * i].copy_from_slice(&z.to_le_bytes());
    }
    b[18..20].copy_from_slice(&cal.grip_torque_cap.to_le_bytes());
    let crc = crc16_ccitt_false(&b[..0x1E]);
    b[0x1E..0x20].copy_from_slice(&crc.to_le_bytes());
    b
}

/// Parse a 32-byte calibration record; returns `None` when length or CRC-16 is invalid.
pub fn parse_calib(b: &[u8]) -> Option<CalibRecord> {
    if b.len() != CALIB_LEN {
        return None;
    }
    let crc = u16::from_le_bytes([b[0x1E], b[0x1F]]);
    if crc != crc16_ccitt_false(&b[..0x1E]) {
        return None;
    }
    let mut zeros = [0i16; 5];
    for (i, z) in zeros.iter_mut().enumerate() {
        *z = i16::from_le_bytes([b[8 + 2 * i], b[9 + 2 * i]]);
    }
    Some(CalibRecord {
        load_scale: f32::from_le_bytes([b[0], b[1], b[2], b[3]]),
        load_offset: i32::from_le_bytes([b[4], b[5], b[6], b[7]]),
        zeros,
        grip_torque_cap: u16::from_le_bytes([b[18], b[19]]),
    })
}

/// Build a full 128-byte DS28E07 EEPROM image (96 B identity + 32 B calibration or zeros).
pub fn build_eeprom_image(
    spec: &ModuleSpec,
    serial: u32,
    calib: Option<&CalibRecord>,
) -> [u8; EEPROM_IMAGE_LEN] {
    let mut img = [0u8; EEPROM_IMAGE_LEN];
    img[..RECORD_LEN].copy_from_slice(&build_record(spec, serial, (1, 0), (26, 50)));
    if let Some(c) = calib {
        img[RECORD_LEN..].copy_from_slice(&build_calib(c));
    }
    img
}
