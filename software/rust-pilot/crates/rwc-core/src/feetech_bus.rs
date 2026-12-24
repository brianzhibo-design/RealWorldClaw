//! Pure-Rust Feetech STS3215 / STS3250 half-duplex USB-TTL bus driver and virtual bench simulator.
//!
//! Speaks exact Feetech binary packets (`rwc_proto::feetech`) over any [`FeetechBus`] implementation:
//! - [`VirtualFeetechBus`]: deterministic in-memory servo bus simulator (single STS3250 bench profile
//!   with torque-cut gravity drop + back-EMF voltage rise, or 6-DOF SO-101 / H1A arm profile) for
//!   zero-hardware CI and onboarding verification.
//! - [`SerialFeetechBus`] (behind optional `serial` Cargo feature): real USB-TTL half-duplex UART
//!   backend gated behind explicit `--mode hardware-armed` + `--feetech-port <dev>` in `rwc-pilot`.
//!
//! Strictly `#![forbid(unsafe_code)]` and compile-safe across macOS, Linux, and Windows.

use std::collections::BTreeMap;
use std::fmt;

use rwc_proto::feetech::{
    self, build_packet, build_ping, build_read, build_status_packet, build_sync_write, build_write,
    build_write_u8, encode_signed_mag, instr, parse_packet, parse_status, reg, steps_to_deg,
    FeetechError, TelemetryBlock, BROADCAST_ID, CENTER_STEPS, MAX_SERVO_ID, MODEL_STS3215,
    MODEL_STS3250, TELEMETRY_BLOCK_LEN, TELEMETRY_START_REG,
};
use serde::{Deserialize, Serialize};

/// Errors produced by a [`FeetechBus`] or [`FeetechDriver`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FeetechBusError {
    Protocol(FeetechError),
    NoReply(u8),
    ServoHardwareError { id: u8, error_bits: u8 },
    UnexpectedReplyId { expected: u8, got: u8 },
    Io(String),
}

impl fmt::Display for FeetechBusError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Protocol(e) => write!(f, "Feetech protocol error: {e}"),
            Self::NoReply(id) => write!(f, "no status reply from servo ID {id}"),
            Self::ServoHardwareError { id, error_bits } => write!(
                f,
                "servo ID {id} reported hardware error bits 0x{error_bits:02X}"
            ),
            Self::UnexpectedReplyId { expected, got } => {
                write!(
                    f,
                    "unexpected reply servo ID: expected {expected}, got {got}"
                )
            }
            Self::Io(msg) => write!(f, "Feetech bus I/O error: {msg}"),
        }
    }
}

impl std::error::Error for FeetechBusError {}

impl From<FeetechError> for FeetechBusError {
    fn from(e: FeetechError) -> Self {
        Self::Protocol(e)
    }
}

/// Built-in virtual servo bench profiles.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ServoProfile {
    /// Single STS3250 bench unit (ID 1) for torque-cut drop & back-EMF voltage verification.
    SingleBenchSts3250,
    /// 6-DOF SO-101 / RWC-H1A arm bus (IDs 1..=6: shoulder/elbow STS3250 + wrist/grip STS3215).
    SixDofArm,
    /// 6-DOF LeRobot SO-100/SO-101 follower desk arm (IDs 1..=6: all STS3215 @ 1 Mbps).
    So101Follower,
}

impl ServoProfile {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::SingleBenchSts3250 => "single_bench_sts3250",
            Self::SixDofArm => "six_dof_arm",
            Self::So101Follower => "so101_follower",
        }
    }
}

/// Decoded live telemetry from one Feetech STS3215 / STS3250 servo.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ServoTelemetry {
    pub id: u8,
    pub model: u16,
    pub torque_enabled: bool,
    pub position_steps: u16,
    pub position_deg: f64,
    pub speed_steps_s: i32,
    pub load_pct: f64,
    pub voltage_v: f64,
    pub temp_c: u8,
    pub moving: bool,
    pub current_ma: f64,
}

/// Pluggable half-duplex byte transport for Feetech STS/SCS servos.
pub trait FeetechBus: Send {
    fn name(&self) -> &str;
    fn is_simulation(&self) -> bool;
    /// Send a raw Feetech packet and optionally receive the servo's raw status reply packet.
    fn exchange(
        &mut self,
        tx: &[u8],
        expect_reply: bool,
    ) -> Result<Option<Vec<u8>>, FeetechBusError>;
    /// Advance virtual physics by `dt_s` seconds (no-op on physical serial buses).
    fn advance_sim(&mut self, _dt_s: f64) {}
    /// Total valid wire packets exchanged so far.
    fn packets_exchanged(&self) -> u64 {
        0
    }
}

/// High-level Feetech bus driver operating strictly over wire packets via [`FeetechBus`].
pub struct FeetechDriver<B: FeetechBus> {
    bus: B,
}

impl<B: FeetechBus> FeetechDriver<B> {
    pub fn new(bus: B) -> Self {
        Self { bus }
    }

    pub fn bus(&self) -> &B {
        &self.bus
    }

    pub fn bus_mut(&mut self) -> &mut B {
        &mut self.bus
    }

    /// Ping one servo ID; returns `Ok(true)` if it replies cleanly, `Ok(false)` on timeout/no reply.
    pub fn ping(&mut self, id: u8) -> Result<bool, FeetechBusError> {
        let pkt = build_ping(id);
        match self.bus.exchange(&pkt, true) {
            Ok(Some(raw)) => {
                let st = parse_status(&raw)?;
                if st.id != id {
                    return Err(FeetechBusError::UnexpectedReplyId {
                        expected: id,
                        got: st.id,
                    });
                }
                if st.error != 0 {
                    return Err(FeetechBusError::ServoHardwareError {
                        id,
                        error_bits: st.error,
                    });
                }
                Ok(true)
            }
            Ok(None) | Err(FeetechBusError::NoReply(_)) => Ok(false),
            Err(e) => Err(e),
        }
    }

    /// Scan a list of servo IDs and return all responding IDs in order.
    pub fn scan(&mut self, ids: &[u8]) -> Result<Vec<u8>, FeetechBusError> {
        let mut found = Vec::new();
        for &id in ids {
            if self.ping(id)? {
                found.push(id);
            }
        }
        Ok(found)
    }

    /// Enable or disable holding torque (`0x28`).
    pub fn set_torque(&mut self, id: u8, enabled: bool) -> Result<(), FeetechBusError> {
        let pkt = build_write_u8(id, reg::TORQUE_ENABLE, u8::from(enabled));
        let expect = id != BROADCAST_ID;
        let reply = self.bus.exchange(&pkt, expect)?;
        if expect {
            let raw = reply.ok_or(FeetechBusError::NoReply(id))?;
            let st = parse_status(&raw)?;
            if st.error != 0 {
                return Err(FeetechBusError::ServoHardwareError {
                    id,
                    error_bits: st.error,
                });
            }
        }
        Ok(())
    }

    /// Write `GOAL_POS` (`0x2A`), `GOAL_TIME=0` (`0x2C`), and `GOAL_SPEED` (`0x2E`) in one 6-byte `WRITE`.
    pub fn write_goal_pos(
        &mut self,
        id: u8,
        pos_steps: u16,
        speed_steps_s: u16,
    ) -> Result<(), FeetechBusError> {
        let pos = pos_steps.clamp(0, 4095).to_le_bytes();
        let time = 0u16.to_le_bytes();
        let spd = speed_steps_s.to_le_bytes();
        let data = [pos[0], pos[1], time[0], time[1], spd[0], spd[1]];
        let pkt = build_write(id, reg::GOAL_POS, &data)?;
        let reply = self.bus.exchange(&pkt, true)?;
        let raw = reply.ok_or(FeetechBusError::NoReply(id))?;
        let st = parse_status(&raw)?;
        if st.error != 0 {
            return Err(FeetechBusError::ServoHardwareError {
                id,
                error_bits: st.error,
            });
        }
        Ok(())
    }

    /// Broadcast synchronized goal position + speed (`0x2A..=0x2F`, 6 bytes/servo) via `SYNC_WRITE (0x83)`.
    pub fn sync_write_goals(&mut self, targets: &[(u8, u16, u16)]) -> Result<(), FeetechBusError> {
        let mut payloads: Vec<(u8, [u8; 6])> = Vec::with_capacity(targets.len());
        for &(id, pos_steps, speed_steps_s) in targets {
            let pos = pos_steps.clamp(0, 4095).to_le_bytes();
            let spd = speed_steps_s.to_le_bytes();
            payloads.push((id, [pos[0], pos[1], 0, 0, spd[0], spd[1]]));
        }
        let slices: Vec<(u8, &[u8])> = payloads.iter().map(|(id, d)| (*id, d.as_slice())).collect();
        let pkt = build_sync_write(reg::GOAL_POS, 6, &slices)?;
        // SYNC_WRITE uses broadcast ID 0xFE so servos send no reply.
        let _ = self.bus.exchange(&pkt, false)?;
        Ok(())
    }

    /// Read `len` consecutive register bytes starting at `addr` from servo `id`.
    pub fn read_regs(&mut self, id: u8, addr: u8, len: u8) -> Result<Vec<u8>, FeetechBusError> {
        let pkt = build_read(id, addr, len);
        let raw = self
            .bus
            .exchange(&pkt, true)?
            .ok_or(FeetechBusError::NoReply(id))?;
        let st = parse_status(&raw)?;
        if st.id != id {
            return Err(FeetechBusError::UnexpectedReplyId {
                expected: id,
                got: st.id,
            });
        }
        if st.error != 0 {
            return Err(FeetechBusError::ServoHardwareError {
                id,
                error_bits: st.error,
            });
        }
        if st.params.len() < usize::from(len) {
            return Err(FeetechBusError::Protocol(FeetechError::Truncated));
        }
        Ok(st.params)
    }

    /// Write raw register bytes `data` starting at `addr` on servo `id`.
    pub fn write_regs(&mut self, id: u8, addr: u8, data: &[u8]) -> Result<(), FeetechBusError> {
        let pkt = build_write(id, addr, data)?;
        let expect = id != BROADCAST_ID;
        let reply = self.bus.exchange(&pkt, expect)?;
        if expect {
            let raw = reply.ok_or(FeetechBusError::NoReply(id))?;
            let st = parse_status(&raw)?;
            if st.error != 0 {
                return Err(FeetechBusError::ServoHardwareError {
                    id,
                    error_bits: st.error,
                });
            }
        }
        Ok(())
    }

    /// Read the 2-byte EEPROM model number (`0x03`).
    pub fn read_model(&mut self, id: u8) -> Result<u16, FeetechBusError> {
        let pkt = build_read(id, reg::MODEL_NUMBER, 2);
        let raw = self
            .bus
            .exchange(&pkt, true)?
            .ok_or(FeetechBusError::NoReply(id))?;
        let st = parse_status(&raw)?;
        if st.params.len() < 2 {
            return Err(FeetechBusError::Protocol(FeetechError::Truncated));
        }
        Ok(u16::from_le_bytes([st.params[0], st.params[1]]))
    }

    /// Read a servo's contiguous telemetry block (`0x38..=0x46`) plus torque state and model.
    pub fn read_telemetry(&mut self, id: u8) -> Result<ServoTelemetry, FeetechBusError> {
        let model = self.read_model(id)?;
        let torq_pkt = build_read(id, reg::TORQUE_ENABLE, 1);
        let torq_raw = self
            .bus
            .exchange(&torq_pkt, true)?
            .ok_or(FeetechBusError::NoReply(id))?;
        let torq_st = parse_status(&torq_raw)?;
        let torque_enabled = torq_st.params.first().copied().unwrap_or(0) != 0;

        let pkt = build_read(id, TELEMETRY_START_REG, TELEMETRY_BLOCK_LEN as u8);
        let raw = self
            .bus
            .exchange(&pkt, true)?
            .ok_or(FeetechBusError::NoReply(id))?;
        let st = parse_status(&raw)?;
        if st.id != id {
            return Err(FeetechBusError::UnexpectedReplyId {
                expected: id,
                got: st.id,
            });
        }
        if st.error != 0 {
            return Err(FeetechBusError::ServoHardwareError {
                id,
                error_bits: st.error,
            });
        }
        let tb = TelemetryBlock::from_bytes(&st.params)?;
        Ok(ServoTelemetry {
            id,
            model,
            torque_enabled,
            position_steps: tb.position_steps,
            position_deg: steps_to_deg(i32::from(tb.position_steps), 1, CENTER_STEPS),
            speed_steps_s: tb.speed_steps_s,
            load_pct: f64::from(tb.load_permille) * 0.1,
            voltage_v: tb.voltage_v,
            temp_c: tb.temp_c,
            moving: tb.moving,
            current_ma: tb.current_ma,
        })
    }
}

/// Internal register & physics model for one simulated Feetech STS servo.
#[derive(Debug, Clone)]
struct VirtualServo {
    regs: [u8; 128],
    pos_f: f64,
    vel_steps_s: f64,
    rest_stop_steps: f64,
    bus_base_v: f64,
    back_emf_gain_v_per_kstep: f64,
    temp_f: f64,
}

impl VirtualServo {
    fn new(id: u8, model: u16, start_steps: u16, rest_stop_steps: u16) -> Self {
        let mut regs = [0u8; 128];
        regs[usize::from(reg::MODEL_NUMBER)..usize::from(reg::MODEL_NUMBER) + 2]
            .copy_from_slice(&model.to_le_bytes());
        regs[usize::from(reg::ID)] = id;
        regs[usize::from(reg::BAUD_RATE)] = 0; // 1 Mbps
        regs[usize::from(reg::MAX_ANGLE)..usize::from(reg::MAX_ANGLE) + 2]
            .copy_from_slice(&4095u16.to_le_bytes());
        regs[usize::from(reg::MAX_TORQUE)..usize::from(reg::MAX_TORQUE) + 2]
            .copy_from_slice(&1000u16.to_le_bytes());
        regs[usize::from(reg::PROTECTION_CURRENT)..usize::from(reg::PROTECTION_CURRENT) + 2]
            .copy_from_slice(&500u16.to_le_bytes());
        regs[usize::from(reg::TORQUE_LIMIT)..usize::from(reg::TORQUE_LIMIT) + 2]
            .copy_from_slice(&1000u16.to_le_bytes());
        regs[usize::from(reg::LOCK)] = 1; // EEPROM locked by default like real STS servos
        regs[usize::from(reg::GOAL_POS)..usize::from(reg::GOAL_POS) + 2]
            .copy_from_slice(&start_steps.to_le_bytes());
        regs[usize::from(reg::GOAL_SPEED)..usize::from(reg::GOAL_SPEED) + 2]
            .copy_from_slice(&800u16.to_le_bytes());
        let mut s = Self {
            regs,
            pos_f: f64::from(start_steps),
            vel_steps_s: 0.0,
            rest_stop_steps: f64::from(rest_stop_steps),
            bus_base_v: 12.0,
            back_emf_gain_v_per_kstep: if model == MODEL_STS3250 { 0.85 } else { 0.55 },
            temp_f: 28.0,
        };
        s.sync_telemetry_regs(0.0, 0, 12.0);
        s
    }

    fn u16_reg(&self, addr: u8) -> u16 {
        let i = usize::from(addr);
        u16::from_le_bytes([self.regs[i], self.regs[i + 1]])
    }

    fn torque_enabled(&self) -> bool {
        self.regs[usize::from(reg::TORQUE_ENABLE)] != 0
    }

    fn write_regs(&mut self, addr: u8, data: &[u8]) {
        let start = usize::from(addr);
        let eeprom_locked = self.regs[usize::from(reg::LOCK)] != 0;
        for (off, &b) in data.iter().enumerate() {
            let idx = start + off;
            if idx < self.regs.len() {
                // Honor Feetech EEPROM write lock for addresses < 0x28 (TORQUE_ENABLE).
                if idx < usize::from(reg::TORQUE_ENABLE) && eeprom_locked {
                    continue;
                }
                self.regs[idx] = b;
            }
        }
    }

    fn step(&mut self, dt_s: f64) {
        if dt_s <= 0.0 {
            return;
        }
        let torque = self.torque_enabled();
        let (current_ma, load_permille, volt_v) = if torque {
            let goal = f64::from(self.u16_reg(reg::GOAL_POS).min(4095));
            let speed_raw = self.u16_reg(reg::GOAL_SPEED);
            let max_speed = if speed_raw == 0 {
                1200.0
            } else {
                f64::from(speed_raw & 0x7FFF).clamp(80.0, 3400.0)
            };
            let err = goal - self.pos_f;
            let step_lim = max_speed * dt_s;
            if err.abs() <= step_lim.max(0.5) {
                self.pos_f = goal;
                self.vel_steps_s = 0.0;
                self.temp_f = (self.temp_f - 0.1 * dt_s).max(28.0);
                // Light holding current (~120 mA) and gravity load proportional to elevation above rest.
                let hold_load = ((self.pos_f - self.rest_stop_steps) * 0.18).clamp(-400.0, 400.0);
                (
                    120.0 + hold_load.abs() * 0.35,
                    hold_load.round() as i32,
                    self.bus_base_v,
                )
            } else {
                let dir = err.signum();
                self.vel_steps_s = dir * max_speed;
                self.pos_f = (self.pos_f + self.vel_steps_s * dt_s).clamp(0.0, 4095.0);
                self.temp_f = (self.temp_f + 0.6 * dt_s).min(55.0);
                let load = (dir * 320.0) as i32;
                let curr = 240.0 + (max_speed / 1000.0) * 280.0;
                (curr, load, (self.bus_base_v - 0.15).max(11.2))
            }
        } else {
            // Torque cut: gravity pulls an elevated limb toward its mechanical rest stop,
            // inducing realistic generator back-EMF voltage rise on the 12 V rail.
            let delta = self.rest_stop_steps - self.pos_f;
            if delta.abs() <= 1.0 && self.vel_steps_s.abs() < 15.0 {
                self.pos_f = self.rest_stop_steps;
                self.vel_steps_s = 0.0;
                self.temp_f = (self.temp_f - 0.2 * dt_s).max(27.0);
                (13.0, 0, self.bus_base_v)
            } else {
                let g_accel = delta.signum() * 3600.0; // steps/s^2 gravity pull
                let damping = -1.4 * self.vel_steps_s;
                self.vel_steps_s =
                    (self.vel_steps_s + (g_accel + damping) * dt_s).clamp(-2600.0, 2600.0);
                let next_pos = self.pos_f + self.vel_steps_s * dt_s;
                // Stop cleanly against mechanical rest limit.
                if (delta < 0.0 && next_pos <= self.rest_stop_steps)
                    || (delta > 0.0 && next_pos >= self.rest_stop_steps)
                {
                    self.pos_f = self.rest_stop_steps;
                    self.vel_steps_s = 0.0;
                } else {
                    self.pos_f = next_pos.clamp(0.0, 4095.0);
                }
                let bemf_rise = (self.vel_steps_s.abs() / 1000.0) * self.back_emf_gain_v_per_kstep;
                (13.0, 0, self.bus_base_v + bemf_rise)
            }
        };
        self.sync_telemetry_regs(current_ma, load_permille, volt_v);
    }

    fn sync_telemetry_regs(&mut self, current_ma: f64, load_permille: i32, volt_v: f64) {
        let tb = TelemetryBlock {
            position_steps: self.pos_f.round().clamp(0.0, 4095.0) as u16,
            speed_steps_s: self.vel_steps_s.round() as i32,
            load_permille,
            voltage_v: volt_v,
            temp_c: self.temp_f.round().clamp(0.0, 120.0) as u8,
            moving: self.vel_steps_s.abs() >= 5.0,
            current_ma,
        };
        let bytes = tb.to_bytes();
        let start = usize::from(TELEMETRY_START_REG);
        self.regs[start..start + TELEMETRY_BLOCK_LEN].copy_from_slice(&bytes);
        // Also keep sign-magnitude speed consistent with register 0x3A.
        let spd = encode_signed_mag(tb.speed_steps_s, 15).to_le_bytes();
        self.regs[usize::from(reg::PRESENT_SPEED)..usize::from(reg::PRESENT_SPEED) + 2]
            .copy_from_slice(&spd);
    }
}

/// Deterministic in-memory Feetech STS3215 / STS3250 bus simulator speaking real wire packets.
pub struct VirtualFeetechBus {
    profile: ServoProfile,
    servos: BTreeMap<u8, VirtualServo>,
    packets: u64,
    label: String,
}

impl VirtualFeetechBus {
    pub fn new(profile: ServoProfile) -> Self {
        let mut servos = BTreeMap::new();
        match profile {
            ServoProfile::SingleBenchSts3250 => {
                servos.insert(
                    1,
                    VirtualServo::new(1, MODEL_STS3250, CENTER_STEPS as u16, 1200),
                );
            }
            ServoProfile::SixDofArm => {
                // IDs 1..=3 shoulder/elbow (STS3250), IDs 4..=6 wrist/gripper (STS3215).
                for id in 1u8..=6 {
                    let model = if id <= 3 {
                        MODEL_STS3250
                    } else {
                        MODEL_STS3215
                    };
                    let rest = if id <= 3 { 1280 } else { 1800 };
                    servos.insert(id, VirtualServo::new(id, model, CENTER_STEPS as u16, rest));
                }
            }
            ServoProfile::So101Follower => {
                // Canonical SO-101 follower arm: 6x STS3215 IDs 1..=6 @ 1 Mbps.
                for id in 1u8..=6 {
                    let rest = if id <= 3 { 1500 } else { 1900 };
                    servos.insert(
                        id,
                        VirtualServo::new(id, MODEL_STS3215, CENTER_STEPS as u16, rest),
                    );
                }
            }
        }
        Self {
            profile,
            servos,
            packets: 0,
            label: format!("virtual-feetech({})", profile.as_str()),
        }
    }

    pub fn profile(&self) -> ServoProfile {
        self.profile
    }

    fn handle_wire_packet(&mut self, tx: &[u8]) -> Result<Option<Vec<u8>>, FeetechBusError> {
        let (pkt, _) = parse_packet(tx)?;
        self.packets += 1;

        match pkt.instr_or_err {
            instr::PING => {
                if self.servos.contains_key(&pkt.id) {
                    Ok(Some(build_status_packet(pkt.id, 0, &[])?))
                } else {
                    Ok(None)
                }
            }
            instr::READ => {
                if pkt.params.len() < 2 {
                    return Err(FeetechBusError::Protocol(FeetechError::Truncated));
                }
                let addr = usize::from(pkt.params[0]);
                let len = usize::from(pkt.params[1]);
                let Some(servo) = self.servos.get(&pkt.id) else {
                    return Ok(None);
                };
                if addr + len > servo.regs.len() {
                    return Err(FeetechBusError::Protocol(FeetechError::PayloadTooLarge(
                        addr + len,
                    )));
                }
                let slice = &servo.regs[addr..addr + len];
                Ok(Some(build_status_packet(pkt.id, 0, slice)?))
            }
            instr::WRITE => {
                if pkt.params.is_empty() {
                    return Err(FeetechBusError::Protocol(FeetechError::Truncated));
                }
                let addr = pkt.params[0];
                let data = &pkt.params[1..];
                if pkt.id == BROADCAST_ID {
                    for s in self.servos.values_mut() {
                        s.write_regs(addr, data);
                    }
                    Ok(None)
                } else if let Some(servo) = self.servos.get_mut(&pkt.id) {
                    let prev_id = servo.regs[usize::from(reg::ID)];
                    servo.write_regs(addr, data);
                    let next_id = servo.regs[usize::from(reg::ID)];
                    if next_id != prev_id && next_id <= MAX_SERVO_ID {
                        if let Some(moved) = self.servos.remove(&pkt.id) {
                            self.servos.insert(next_id, moved);
                        }
                    }
                    Ok(Some(build_status_packet(pkt.id, 0, &[])?))
                } else {
                    Ok(None)
                }
            }
            instr::SYNC_WRITE => {
                if pkt.params.len() < 2 {
                    return Err(FeetechBusError::Protocol(FeetechError::Truncated));
                }
                let addr = pkt.params[0];
                let per = usize::from(pkt.params[1]);
                if per == 0 {
                    return Err(FeetechBusError::Protocol(FeetechError::InvalidSyncWrite(
                        "per_servo_len == 0",
                    )));
                }
                let mut i = 2usize;
                while i + 1 + per <= pkt.params.len() {
                    let id = pkt.params[i];
                    let data = &pkt.params[i + 1..i + 1 + per];
                    if let Some(servo) = self.servos.get_mut(&id) {
                        servo.write_regs(addr, data);
                    }
                    i += 1 + per;
                }
                Ok(None)
            }
            _ => {
                // Unknown/unsupported instruction: reply with error bit if targeted to a live servo.
                if self.servos.contains_key(&pkt.id) {
                    Ok(Some(build_packet(pkt.id, 0x40, &[])?))
                } else {
                    Ok(None)
                }
            }
        }
    }
}

impl FeetechBus for VirtualFeetechBus {
    fn name(&self) -> &str {
        &self.label
    }

    fn is_simulation(&self) -> bool {
        true
    }

    fn exchange(
        &mut self,
        tx: &[u8],
        expect_reply: bool,
    ) -> Result<Option<Vec<u8>>, FeetechBusError> {
        let reply = self.handle_wire_packet(tx)?;
        if !expect_reply {
            return Ok(None);
        }
        Ok(reply)
    }

    fn advance_sim(&mut self, dt_s: f64) {
        for servo in self.servos.values_mut() {
            servo.step(dt_s);
        }
    }

    fn packets_exchanged(&self) -> u64 {
        self.packets
    }
}

/// Optional real USB-TTL half-duplex Feetech bus backend behind the `serial` Cargo feature.
#[cfg(feature = "serial")]
pub struct SerialFeetechBus {
    port: Box<dyn serialport::SerialPort>,
    label: String,
    packets: u64,
}

#[cfg(feature = "serial")]
impl SerialFeetechBus {
    pub fn open(path: &str, baud_rate: u32) -> Result<Self, FeetechBusError> {
        let port = serialport::new(path, baud_rate)
            .timeout(std::time::Duration::from_millis(15))
            .open()
            .map_err(|e| FeetechBusError::Io(format!("open {path} @ {baud_rate} baud: {e}")))?;
        Ok(Self::from_port(
            port,
            format!("serial-feetech({path}@{baud_rate})"),
        ))
    }

    pub fn from_port(port: Box<dyn serialport::SerialPort>, label: String) -> Self {
        Self {
            port,
            label,
            packets: 0,
        }
    }
}

#[cfg(feature = "serial")]
impl FeetechBus for SerialFeetechBus {
    fn name(&self) -> &str {
        &self.label
    }

    fn is_simulation(&self) -> bool {
        false
    }

    fn exchange(
        &mut self,
        tx: &[u8],
        expect_reply: bool,
    ) -> Result<Option<Vec<u8>>, FeetechBusError> {
        use std::io::{Read, Write};
        let _ = self.port.clear(serialport::ClearBuffer::Input);
        self.port
            .write_all(tx)
            .map_err(|e| FeetechBusError::Io(format!("write: {e}")))?;
        self.port
            .flush()
            .map_err(|e| FeetechBusError::Io(format!("flush: {e}")))?;
        self.packets += 1;
        if !expect_reply {
            return Ok(None);
        }
        let mut rx = Vec::with_capacity(64);
        let mut tmp = [0u8; 64];
        let deadline = std::time::Instant::now() + std::time::Duration::from_millis(40);
        while std::time::Instant::now() < deadline {
            match self.port.read(&mut tmp) {
                Ok(0) => {}
                Ok(n) => {
                    rx.extend_from_slice(&tmp[..n]);
                    // Half-duplex adapters may echo TX bytes verbatim before the servo reply.
                    let candidate = if rx.starts_with(tx) {
                        &rx[tx.len()..]
                    } else {
                        rx.as_slice()
                    };
                    if let Ok((_, used)) = parse_packet(candidate) {
                        return Ok(Some(candidate[..used].to_vec()));
                    }
                }
                Err(e) if e.kind() == std::io::ErrorKind::TimedOut => {}
                Err(e) => return Err(FeetechBusError::Io(format!("read: {e}"))),
            }
        }
        Ok(None)
    }

    fn packets_exchanged(&self) -> u64 {
        self.packets
    }
}

/// Returns `true` iff `rwc-core` was compiled with `--features serial`.
pub const fn serial_feature_compiled() -> bool {
    cfg!(feature = "serial")
}

/// Enumerate candidate USB-TTL / USB-CDC serial ports across macOS, Linux, and Windows.
/// Uses `serialport::available_ports()` when compiled with `--features serial`, or safe `/dev`
/// directory inspection otherwise (zero `unsafe`).
pub fn list_serial_ports() -> Vec<String> {
    let mut found = Vec::new();
    #[cfg(feature = "serial")]
    {
        if let Ok(ports) = serialport::available_ports() {
            for p in ports {
                found.push(p.port_name);
            }
            found.sort();
            found.dedup();
            return found;
        }
    }
    #[cfg(target_os = "macos")]
    {
        if let Ok(entries) = std::fs::read_dir("/dev") {
            for e in entries.flatten() {
                let name = e.file_name().to_string_lossy().into_owned();
                if name.starts_with("cu.") && !name.contains("Bluetooth") {
                    found.push(format!("/dev/{name}"));
                }
            }
        }
    }
    #[cfg(target_os = "linux")]
    {
        if let Ok(entries) = std::fs::read_dir("/dev") {
            for e in entries.flatten() {
                let name = e.file_name().to_string_lossy().into_owned();
                if name.starts_with("ttyUSB")
                    || name.starts_with("ttyACM")
                    || name.starts_with("rwc-")
                {
                    found.push(format!("/dev/{name}"));
                }
            }
        }
    }
    found.sort();
    found.dedup();
    found
}

/// Deterministic report produced by [`run_sim_feetech_bench`] (`rwc-pilot --sim-feetech-bench`).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FeetechBenchReport {
    pub mode: String,
    pub profile: String,
    pub baud_rate: u32,
    pub scanned_ids: Vec<u8>,
    pub single_move_ok: bool,
    pub sync_write_ok: bool,
    pub telemetry_samples: Vec<ServoTelemetry>,
    pub torque_off_drop_steps: i32,
    pub peak_drop_speed_steps_s: i32,
    pub peak_back_emf_v: f64,
    pub packets_exchanged: u64,
    pub all_packets_valid: bool,
    pub success: bool,
}

/// Run a deterministic virtual Feetech STS3215 / STS3250 bus bench sequence:
/// `PING` scan -> torque-on single move -> `SYNC_WRITE` multi-joint move -> telemetry read ->
/// torque-off gravity drop & back-EMF peak voltage logging.
///
/// Runs 100% in host simulation over real Feetech binary packets (zero physical servos).
pub fn run_sim_feetech_bench() -> FeetechBenchReport {
    let mut drv = FeetechDriver::new(VirtualFeetechBus::new(ServoProfile::SixDofArm));
    let scan_range: Vec<u8> = (1..=8).collect();
    let scanned_ids = drv.scan(&scan_range).unwrap_or_default();

    // 1. Enable torque on all discovered servos and move ID 1 to an elevated position (2848 steps).
    let mut all_ok = scanned_ids == vec![1, 2, 3, 4, 5, 6];
    for &id in &scanned_ids {
        if drv.set_torque(id, true).is_err() {
            all_ok = false;
        }
    }
    let single_target: u16 = 2848;
    let single_write_ok = drv.write_goal_pos(1, single_target, 1200).is_ok();
    for _ in 0..80 {
        drv.bus_mut().advance_sim(0.01);
    }
    let t1 = drv.read_telemetry(1).ok();
    let single_move_ok = single_write_ok
        && t1
            .as_ref()
            .is_some_and(|t| (i32::from(t.position_steps) - i32::from(single_target)).abs() <= 2);

    // 2. Broadcast SYNC_WRITE across all 6 joints simultaneously.
    let sync_targets: [(u8, u16, u16); 6] = [
        (1, 3000, 1200),
        (2, 2600, 1100),
        (3, 2500, 1100),
        (4, 2200, 1000),
        (5, 2150, 1000),
        (6, 2300, 900),
    ];
    let sw_sent = drv.sync_write_goals(&sync_targets).is_ok();
    for _ in 0..100 {
        drv.bus_mut().advance_sim(0.01);
    }
    let mut telemetry_samples = Vec::with_capacity(6);
    let mut sync_reached = sw_sent;
    for &(id, goal, _) in &sync_targets {
        match drv.read_telemetry(id) {
            Ok(t) => {
                if (i32::from(t.position_steps) - i32::from(goal)).abs() > 2 {
                    sync_reached = false;
                }
                telemetry_samples.push(t);
            }
            Err(_) => {
                sync_reached = false;
                all_ok = false;
            }
        }
    }

    // 3. Torque-off drop & back-EMF voltage rise measurement on shoulder servo ID 1.
    let before_drop_pos = telemetry_samples
        .first()
        .map_or(3000i32, |t| i32::from(t.position_steps));
    if drv.set_torque(1, false).is_err() {
        all_ok = false;
    }
    let mut peak_back_emf_v = 12.0f64;
    let mut peak_drop_speed_steps_s = 0i32;
    let mut after_drop_pos = before_drop_pos;
    for _ in 0..120 {
        drv.bus_mut().advance_sim(0.01);
        if let Ok(t) = drv.read_telemetry(1) {
            if t.voltage_v > peak_back_emf_v {
                peak_back_emf_v = t.voltage_v;
            }
            if t.speed_steps_s.abs() > peak_drop_speed_steps_s.abs() {
                peak_drop_speed_steps_s = t.speed_steps_s;
            }
            after_drop_pos = i32::from(t.position_steps);
        } else {
            all_ok = false;
        }
    }
    let torque_off_drop_steps = (before_drop_pos - after_drop_pos).abs();
    let drop_observed = torque_off_drop_steps > 500 && peak_back_emf_v > 12.2;
    let success = all_ok && single_move_ok && sync_reached && drop_observed;

    FeetechBenchReport {
        mode: "virtual-feetech-bus (host simulation; zero physical servos)".to_owned(),
        profile: ServoProfile::SixDofArm.as_str().to_owned(),
        baud_rate: feetech::DEFAULT_BAUD,
        scanned_ids,
        single_move_ok,
        sync_write_ok: sync_reached,
        telemetry_samples,
        torque_off_drop_steps,
        peak_drop_speed_steps_s,
        peak_back_emf_v: (peak_back_emf_v * 100.0).round() / 100.0,
        packets_exchanged: drv.bus().packets_exchanged(),
        all_packets_valid: all_ok,
        success,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn virtual_single_sts3250_bench_torque_cut_drop_and_back_emf() {
        let mut drv = FeetechDriver::new(VirtualFeetechBus::new(ServoProfile::SingleBenchSts3250));
        assert_eq!(drv.scan(&[1, 2, 3]).unwrap(), vec![1]);
        assert_eq!(drv.read_model(1).unwrap(), MODEL_STS3250);

        drv.set_torque(1, true).unwrap();
        drv.write_goal_pos(1, 3000, 1400).unwrap();
        for _ in 0..90 {
            drv.bus_mut().advance_sim(0.01);
        }
        let held = drv.read_telemetry(1).unwrap();
        assert!(held.torque_enabled);
        assert_eq!(held.position_steps, 3000);
        assert!(held.current_ma > 100.0);

        // Cut torque -> gravity drop + back-EMF rise > 12.3 V.
        drv.set_torque(1, false).unwrap();
        let mut max_v = 0.0f64;
        for _ in 0..180 {
            drv.bus_mut().advance_sim(0.01);
            let t = drv.read_telemetry(1).unwrap();
            max_v = max_v.max(t.voltage_v);
        }
        let landed = drv.read_telemetry(1).unwrap();
        assert!(!landed.torque_enabled);
        assert!(
            landed.position_steps <= 1205,
            "dropped to rest stop, got {}",
            landed.position_steps
        );
        assert!(max_v > 12.3, "expected back-EMF rise > 12.3 V, got {max_v}");
    }

    #[test]
    fn sim_feetech_bench_6dof_arm_full_sequence_passes() {
        let rep = run_sim_feetech_bench();
        assert!(rep.success, "bench failed: {rep:?}");
        assert_eq!(rep.scanned_ids, vec![1, 2, 3, 4, 5, 6]);
        assert!(rep.single_move_ok);
        assert!(rep.sync_write_ok);
        assert_eq!(rep.telemetry_samples.len(), 6);
        assert!(rep.torque_off_drop_steps > 1000);
        assert!(rep.peak_back_emf_v > 12.3);
        assert!(rep.packets_exchanged > 50);
    }

    #[cfg(all(feature = "serial", unix))]
    #[test]
    fn serial_feetech_bus_exchanges_wire_packets_over_pty_with_half_duplex_echo_strip() {
        use serialport::{SerialPort, TTYPort};
        use std::io::{Read, Write};
        use std::thread;
        use std::time::Duration;

        let (mut servo_end, mut host_end) = TTYPort::pair().unwrap();
        host_end.set_timeout(Duration::from_millis(15)).unwrap();
        servo_end.set_timeout(Duration::from_secs(2)).unwrap();
        let (done_tx, done_rx) = std::sync::mpsc::channel::<()>();

        let peer = thread::spawn(move || {
            let mut rx = [0u8; 6];
            servo_end.read_exact(&mut rx).unwrap();
            assert_eq!(rx, build_ping(1).as_slice());
            // Echo TX verbatim (like a real half-duplex USB-TTL adapter), then send status reply.
            servo_end.write_all(&rx).unwrap();
            let reply = build_status_packet(1, 0, &[]).unwrap();
            servo_end.write_all(&reply).unwrap();
            servo_end.flush().unwrap();
            // Hold PTY master open until host finishes reading.
            let _ = done_rx.recv_timeout(Duration::from_secs(2));
        });

        let bus = SerialFeetechBus::from_port(Box::new(host_end), "pty-feetech".to_owned());
        assert!(!bus.is_simulation());
        let mut drv = FeetechDriver::new(bus);
        assert!(drv.ping(1).unwrap());
        assert_eq!(drv.bus().packets_exchanged(), 1);
        let _ = done_tx.send(());
        peer.join().unwrap();
    }
}
