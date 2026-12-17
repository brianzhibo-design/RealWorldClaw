//! CRC-32 (IEEE / zlib) and CRC-16/CCITT-FALSE matching `h-core` and `rwc_h1a`.

const fn make_crc32_table() -> [u32; 256] {
    let mut table = [0u32; 256];
    let mut i = 0u32;
    while i < 256 {
        let mut c = i;
        let mut b = 0;
        while b < 8 {
            c = if (c & 1) != 0 {
                (c >> 1) ^ 0xEDB8_8320
            } else {
                c >> 1
            };
            b += 1;
        }
        table[i as usize] = c;
        i += 1;
    }
    table
}

const CRC32_TABLE: [u32; 256] = make_crc32_table();

/// Standard IEEE CRC-32 matching `zlib.crc32` and `rwc::crc32`.
#[inline]
pub fn crc32(data: &[u8]) -> u32 {
    let mut c = 0xFFFF_FFFFu32;
    for &b in data {
        c = CRC32_TABLE[((c ^ u32::from(b)) & 0xFF) as usize] ^ (c >> 8);
    }
    c ^ 0xFFFF_FFFF
}

const fn make_crc16_table() -> [u16; 256] {
    let mut table = [0u16; 256];
    let mut i = 0u16;
    while i < 256 {
        let mut c = i << 8;
        let mut b = 0;
        while b < 8 {
            c = if (c & 0x8000) != 0 {
                (c << 1) ^ 0x1021
            } else {
                c << 1
            };
            b += 1;
        }
        table[i as usize] = c;
        i += 1;
    }
    table
}

const CRC16_TABLE: [u16; 256] = make_crc16_table();

/// CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) for 1-Wire identity and calibration records.
#[inline]
pub fn crc16_ccitt_false(data: &[u8]) -> u16 {
    let mut c = 0xFFFFu16;
    for &b in data {
        c = CRC16_TABLE[((c >> 8) ^ u16::from(b)) as usize] ^ (c << 8);
    }
    c
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn standard_check_values() {
        assert_eq!(crc32(b"123456789"), 0xCBF4_3926);
        assert_eq!(crc16_ccitt_false(b"123456789"), 0x29B1);
        assert_eq!(crc32(b""), 0x0000_0000);
        assert_eq!(crc16_ccitt_false(b""), 0xFFFF);
    }
}
