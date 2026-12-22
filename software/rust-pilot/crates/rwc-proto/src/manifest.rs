//! Static module catalog and port topology matching `manifests/*.json` and `manifest_tables.hpp`.

/// Total logical ports on RWC-H1A: 0 neck, 1 right shoulder, 2 left shoulder, 3 waist,
/// 4 right wrist (child of 1), 5 left wrist (child of 2).
pub const NPORT: usize = 6;

pub const PORT_NECK: u8 = 0;
pub const PORT_RIGHT_SHOULDER: u8 = 1;
pub const PORT_LEFT_SHOULDER: u8 = 2;
pub const PORT_WAIST: u8 = 3;
pub const PORT_RIGHT_WRIST: u8 = 4;
pub const PORT_LEFT_WRIST: u8 = 5;

pub const PORT_NAMES: [&str; NPORT] = [
    "head",
    "right_arm",
    "left_arm",
    "base",
    "right_hand",
    "left_hand",
];

pub const PORT_PARENTS: [Option<u8>; NPORT] = [None, None, None, None, Some(1), Some(2)];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum PortKind {
    Neck = 1,
    Shoulder = 2,
    Waist = 3,
    Wrist = 4,
}

impl PortKind {
    pub fn from_u8(v: u8) -> Option<Self> {
        Some(match v {
            1 => Self::Neck,
            2 => Self::Shoulder,
            3 => Self::Waist,
            4 => Self::Wrist,
            _ => return None,
        })
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Neck => "neck",
            Self::Shoulder => "shoulder",
            Self::Waist => "waist",
            Self::Wrist => "wrist",
        }
    }
}

pub const PORT_KINDS: [PortKind; NPORT] = [
    PortKind::Neck,
    PortKind::Shoulder,
    PortKind::Shoulder,
    PortKind::Waist,
    PortKind::Wrist,
    PortKind::Wrist,
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
pub enum ModuleClass {
    Sense = 1,
    Function = 2,
    Bridge = 3,
    Cable = 4,
    Relay = 5,
    PassiveTool = 6,
}

impl ModuleClass {
    pub fn from_u8(v: u8) -> Option<Self> {
        Some(match v {
            1 => Self::Sense,
            2 => Self::Function,
            3 => Self::Bridge,
            4 => Self::Cable,
            5 => Self::Relay,
            6 => Self::PassiveTool,
            _ => return None,
        })
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Sense => "sense",
            Self::Function => "function",
            Self::Bridge => "bridge",
            Self::Cable => "cable",
            Self::Relay => "relay",
            Self::PassiveTool => "passive_tool",
        }
    }
}

/// Verified offline manifest summary for one RWC-H1A module.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ModuleSpec {
    pub key: &'static str,
    pub model: &'static str,
    pub vendor_id: u16,
    pub product_id: u16,
    pub manifest_version: (u8, u8, u16),
    pub digest: [u8; 8],
    pub class: ModuleClass,
    pub port_kind: PortKind,
    pub smart: bool,
    pub flags: u8,
    pub h_flags: u8,
    pub v5_max_ma: u16,
    pub v5_peak_ma: u16,
    pub v12_max_ma: u16,
    pub v12_peak_ma: u16,
    pub input_cap_uf: u8,
    pub i2c_addr: u8,
    pub i2c_fast: bool,
    pub servo_mask: u32,
    /// Tool center point z-offset from wrist docking face in mm (`0.0` for non-tool modules).
    pub tcp_offset_z_mm: f64,
}

pub const MOD_HEAD_H1A: ModuleSpec = ModuleSpec {
    key: "head-h1a",
    model: "RWC-H1A-HEAD",
    vendor_id: 1,
    product_id: 0x1001,
    manifest_version: (1, 0, 0),
    digest: [0x67, 0x10, 0x28, 0xAE, 0xCB, 0x18, 0x8F, 0xAC],
    class: ModuleClass::Function,
    port_kind: PortKind::Neck,
    smart: false,
    flags: 0x02,
    h_flags: 0x06,
    v5_max_ma: 900,
    v5_peak_ma: 1100,
    v12_max_ma: 1500,
    v12_peak_ma: 3000,
    input_cap_uf: 100,
    i2c_addr: 0,
    i2c_fast: true,
    servo_mask: 0x0000_0180,
    tcp_offset_z_mm: 0.0,
};

pub const MOD_ARM_H1A: ModuleSpec = ModuleSpec {
    key: "arm-h1a",
    model: "RWC-H1A-ARM",
    vendor_id: 1,
    product_id: 0x1002,
    manifest_version: (1, 0, 0),
    digest: [0x55, 0xCD, 0xC8, 0xBE, 0xF1, 0x74, 0x6D, 0x0E],
    class: ModuleClass::Function,
    port_kind: PortKind::Shoulder,
    smart: false,
    flags: 0x02,
    h_flags: 0x0F,
    v5_max_ma: 600,
    v5_peak_ma: 900,
    v12_max_ma: 4000,
    v12_peak_ma: 8000,
    input_cap_uf: 220,
    i2c_addr: 0,
    i2c_fast: true,
    servo_mask: 0x0000_003E,
    tcp_offset_z_mm: 0.0,
};

pub const MOD_BASE_H1A: ModuleSpec = ModuleSpec {
    key: "base-h1a",
    model: "RWC-H1A-BASE",
    vendor_id: 1,
    product_id: 0x1003,
    manifest_version: (1, 1, 0),
    digest: [0xAE, 0x78, 0x31, 0xD5, 0x8A, 0x35, 0x2E, 0x2A],
    class: ModuleClass::Function,
    port_kind: PortKind::Waist,
    smart: false,
    flags: 0x02,
    h_flags: 0x1C,
    v5_max_ma: 800,
    v5_peak_ma: 1100,
    v12_max_ma: 3000,
    v12_peak_ma: 8000,
    input_cap_uf: 220,
    i2c_addr: 0,
    i2c_fast: true,
    servo_mask: 0x0000_7800,
    tcp_offset_z_mm: 0.0,
};

pub const MOD_HAND_P1: ModuleSpec = ModuleSpec {
    key: "hand-p1",
    model: "RWC-HAND-P1",
    vendor_id: 1,
    product_id: 0x1101,
    manifest_version: (1, 0, 0),
    digest: [0xA3, 0xD3, 0x21, 0xC4, 0x92, 0xE3, 0x40, 0x66],
    class: ModuleClass::Function,
    port_kind: PortKind::Wrist,
    smart: false,
    flags: 0x02,
    h_flags: 0x0C,
    v5_max_ma: 50,
    v5_peak_ma: 80,
    v12_max_ma: 800,
    v12_peak_ma: 2500,
    input_cap_uf: 47,
    i2c_addr: 0,
    i2c_fast: true,
    servo_mask: 0x0000_0040,
    tcp_offset_z_mm: 108.5,
};

pub const MOD_HAND_V1: ModuleSpec = ModuleSpec {
    key: "hand-v1",
    model: "RWC-HAND-V1",
    vendor_id: 1,
    product_id: 0x1102,
    manifest_version: (1, 0, 0),
    digest: [0x22, 0x8E, 0x08, 0xCB, 0x65, 0x8B, 0xBC, 0x21],
    class: ModuleClass::Function,
    port_kind: PortKind::Wrist,
    smart: true,
    flags: 0x0E,
    h_flags: 0x08,
    v5_max_ma: 60,
    v5_peak_ma: 100,
    v12_max_ma: 500,
    v12_peak_ma: 900,
    input_cap_uf: 47,
    i2c_addr: 0x40,
    i2c_fast: true,
    servo_mask: 0x0000_0000,
    tcp_offset_z_mm: 96.0,
};

pub const MOD_TOOL_T1: ModuleSpec = ModuleSpec {
    key: "tool-t1",
    model: "RWC-TOOL-T1",
    vendor_id: 1,
    product_id: 0x1103,
    manifest_version: (1, 0, 0),
    digest: [0x43, 0x37, 0x74, 0xFF, 0x41, 0x3C, 0x7E, 0x14],
    class: ModuleClass::PassiveTool,
    port_kind: PortKind::Wrist,
    smart: false,
    flags: 0x02,
    h_flags: 0x00,
    v5_max_ma: 0,
    v5_peak_ma: 0,
    v12_max_ma: 0,
    v12_peak_ma: 0,
    input_cap_uf: 0,
    i2c_addr: 0,
    i2c_fast: false,
    servo_mask: 0x0000_0000,
    tcp_offset_z_mm: 124.0,
};

pub const MOD_TOOL_G1: ModuleSpec = ModuleSpec {
    key: "tool-g1",
    model: "RWC-TOOL-G1",
    vendor_id: 1,
    product_id: 0x1104,
    manifest_version: (1, 0, 0),
    digest: [0x41, 0x9E, 0x2D, 0xAA, 0xFE, 0x61, 0xB6, 0x44],
    class: ModuleClass::PassiveTool,
    port_kind: PortKind::Wrist,
    smart: false,
    flags: 0x02,
    h_flags: 0x00,
    v5_max_ma: 0,
    v5_peak_ma: 0,
    v12_max_ma: 0,
    v12_peak_ma: 0,
    input_cap_uf: 0,
    i2c_addr: 0,
    i2c_fast: false,
    servo_mask: 0x0000_0000,
    tcp_offset_z_mm: 50.0,
};

pub const MODULES: &[&ModuleSpec] = &[
    &MOD_HEAD_H1A,
    &MOD_ARM_H1A,
    &MOD_BASE_H1A,
    &MOD_HAND_P1,
    &MOD_HAND_V1,
    &MOD_TOOL_T1,
    &MOD_TOOL_G1,
];

pub fn find_by_key(key: &str) -> Option<&'static ModuleSpec> {
    MODULES.iter().copied().find(|m| m.key == key)
}

pub fn find_by_vid_pid(vendor_id: u16, product_id: u16) -> Option<&'static ModuleSpec> {
    MODULES
        .iter()
        .copied()
        .find(|m| m.vendor_id == vendor_id && m.product_id == product_id)
}

pub fn find_by_identity(
    vendor_id: u16,
    product_id: u16,
    digest: &[u8; 8],
) -> Option<&'static ModuleSpec> {
    MODULES
        .iter()
        .copied()
        .find(|m| m.vendor_id == vendor_id && m.product_id == product_id && &m.digest == digest)
}
