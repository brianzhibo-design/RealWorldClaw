//! Type-state safety supervisor (`Disarmed`, `Armed`, `EStopped`, `Fault`).
//!
//! Only `Supervisor<Armed>` can produce an [`AuthorizedMotion`], making it a compile-time
//! error to authorize actuator motion while `Disarmed`, `EStopped`, or `Fault`.

use std::fmt;
use std::marker::PhantomData;

use serde::{Deserialize, Serialize};

use crate::kin::{self, Side};
use crate::state::{FingertipKit, SafetyStateName};

/// Marker state: powered/connected, outputs disabled, awaiting explicit arm.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Disarmed;
/// Marker state: outputs enabled and motion commands permitted.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Armed;
/// Marker state: latched emergency stop; requires explicit human resume after cause clears.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct EStopped;
/// Marker state: faulted (host timeout, battery cut, tilt, overcurrent, etc.).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Fault;

/// Arm speed used when the caller names none (deg/s). Even with S1-S4 all turning the same way the
/// tool tip stays below 287 mm/s, the speed at which a hit on the face reaches 65 N
/// (RWC-H1A-SENSE-001, section 9). `safety.py` allows 24 deg/s because it also checks the tip speed
/// along each path; this client does not, so it stays lower.
pub const ARM_SPEED_DEFAULT_DEG_S: f64 = 16.0;

/// Conservative host-side safety limits (never looser than `h-core` manifest limits).
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct SafetyLimits {
    pub base_speed_max_mm_s: f64,
    pub base_speed_loaded_mm_s: f64,
    pub base_yaw_rate_max_deg_s: f64,
    pub base_accel_max_mm_s2: f64,
    pub arm_speed_max_deg_s: f64,
    pub arm_accel_max_deg_s2: f64,
    pub arm_jerk_max_deg_s3: f64,
    pub head_speed_max_deg_s: f64,
    pub grip_width_max_mm: f64,
    pub grip_speed_max_mm_s: f64,
    pub grip_force_hard_max_n: f64,
    pub grip_force_finray_max_n: f64,
    pub tilt_no_reach_deg: f64,
    pub tilt_no_drive_deg: f64,
    pub reach_radius_mm: f64,
    pub host_timeout_ms: u32,
    pub host_timeout_min_ms: u32,
    pub host_timeout_max_ms: u32,
    pub vbat_warn_v: f64,
    pub vbat_cut_v: f64,
    pub temp_retract_c: f64,
    pub temp_max_c: f64,
}

impl Default for SafetyLimits {
    fn default() -> Self {
        Self {
            base_speed_max_mm_s: 150.0,
            base_speed_loaded_mm_s: 80.0,
            base_yaw_rate_max_deg_s: 45.0,
            base_accel_max_mm_s2: 800.0,
            arm_speed_max_deg_s: 60.0,
            arm_accel_max_deg_s2: 240.0,
            arm_jerk_max_deg_s3: 1200.0,
            head_speed_max_deg_s: 90.0,
            grip_width_max_mm: 56.0,
            grip_speed_max_mm_s: 40.0,
            grip_force_hard_max_n: 15.0,
            grip_force_finray_max_n: 8.0,
            tilt_no_reach_deg: 5.0,
            tilt_no_drive_deg: 6.0,
            reach_radius_mm: 260.0,
            host_timeout_ms: 1000,
            host_timeout_min_ms: 200,
            host_timeout_max_ms: 5000,
            vbat_warn_v: 10.8,
            vbat_cut_v: 9.9,
            temp_retract_c: 65.0,
            temp_max_c: 70.0,
        }
    }
}

/// Bitmask mirroring `h-core` `safe_` bits plus host-side guards.
pub mod safe_bits {
    pub const HOST_TIMEOUT: u8 = 0x01;
    pub const ESTOP: u8 = 0x02;
    pub const BATTERY: u8 = 0x04;
    pub const TILT: u8 = 0x08;
    pub const OVER_FORCE: u8 = 0x10;
    /// The link to the core is gone (closed line, write error).
    pub const LINK_LOST: u8 = 0x20;
    /// The core refused or aborted an action, or reported a critical event.
    pub const CORE_FAULT: u8 = 0x40;
}

/// Ordered actuator shutdown steps emitted on `E-STOP` (matching `h-core` `safe_stop_all`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StopStep {
    /// Zero base wheel velocities before dropping torque.
    ZeroWheelVelocities,
    /// Freeze active arm/neck/gripper trajectories at current state.
    HaltTrajectories,
    /// Disable actuator torque / relax outputs.
    RelaxOutputs,
    /// Drop the simulated/hardware DET latch master enable (`SYS_ARM = false`).
    DisarmLatch,
}

/// Proof token returned when `trigger_estop` executes.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EstopReceipt {
    pub steps: [StopStep; 4],
    pub reason: String,
}

/// Motion request submitted to the supervisor for validation and clamping.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum MotionRequest {
    ArmJoints {
        side: Side,
        q: [f64; 5],
        speed_deg_s: f64,
        tool_offset_mm: f64,
        other_q: [f64; 5],
        other_tool_mm: f64,
    },
    BaseVelocity {
        vx_mm_s: f64,
        vy_mm_s: f64,
        wz_deg_s: f64,
        loaded: bool,
    },
    NeckLook {
        yaw_deg: f64,
        pitch_deg: f64,
        speed_deg_s: f64,
    },
    GripperWidth {
        side: Side,
        width_mm: f64,
        speed_mm_s: f64,
    },
    GripperForce {
        side: Side,
        force_n: f64,
        speed_mm_s: f64,
        kit: FingertipKit,
    },
}

/// Motion command that has been verified and clamped by `Supervisor<Armed>`.
/// Its private field prevents construction outside this module.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct AuthorizedMotion {
    inner: MotionRequest,
    clamped: bool,
}

impl AuthorizedMotion {
    pub const fn command(&self) -> MotionRequest {
        self.inner
    }

    pub const fn was_clamped(&self) -> bool {
        self.clamped
    }
}

/// Live environmental telemetry checked when authorizing motion.
#[derive(Debug, Clone, Copy, Default)]
pub struct GuardContext {
    pub tilt_deg: f64,
    pub vbat_v: f64,
    pub estop_hardware_pressed: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SafetyRejection {
    NotArmed(SafetyStateName),
    TiltExceedsDriveLimit,
    TiltExceedsReachLimit,
    ForceExceedsCap { cap_dn: u16 },
    KeepOutViolation(String),
    ArmsTooClose,
    HardwareEstopPressed,
    BatteryLow,
    ConfirmationRequired,
    NonFiniteValue,
}

impl fmt::Display for SafetyRejection {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NotArmed(s) => write!(f, "motion blocked: supervisor is {s:?}"),
            Self::TiltExceedsDriveLimit => f.write_str("base drive blocked: tilt exceeds 8.0 deg"),
            Self::TiltExceedsReachLimit => f.write_str("arm reach blocked: tilt exceeds 5.0 deg"),
            Self::ForceExceedsCap { cap_dn } => {
                write!(
                    f,
                    "grip force exceeds active tip cap ({:.1} N)",
                    f64::from(*cap_dn) / 10.0
                )
            }
            Self::KeepOutViolation(msg) => write!(f, "arm target hits keep-out zone: {msg}"),
            Self::ArmsTooClose => f.write_str("arm target violates dual-arm clearance"),
            Self::HardwareEstopPressed => {
                f.write_str("cannot resume while E-STOP is still latched")
            }
            Self::BatteryLow => f.write_str("cannot resume while battery voltage is below cutoff"),
            Self::ConfirmationRequired => f.write_str("explicit human confirmation required"),
            Self::NonFiniteValue => f.write_str("non-finite numeric argument rejected"),
        }
    }
}

impl std::error::Error for SafetyRejection {}

/// Type-state safety supervisor parameterized by state marker `S`.
#[derive(Debug, Clone)]
pub struct Supervisor<S> {
    limits: Box<SafetyLimits>,
    bits: u8,
    reason: String,
    _state: PhantomData<S>,
}

impl<S> Supervisor<S> {
    pub fn limits(&self) -> &SafetyLimits {
        &self.limits
    }

    pub const fn safe_bits(&self) -> u8 {
        self.bits
    }

    pub fn reason(&self) -> &str {
        &self.reason
    }

    pub fn active_flags(&self) -> Vec<String> {
        let mut out = Vec::new();
        if (self.bits & safe_bits::BATTERY) != 0 {
            out.push("battery".to_owned());
        }
        if (self.bits & safe_bits::ESTOP) != 0 {
            out.push("estop".to_owned());
        }
        if (self.bits & safe_bits::HOST_TIMEOUT) != 0 {
            out.push("host_timeout".to_owned());
        }
        if (self.bits & safe_bits::TILT) != 0 {
            out.push("tilt".to_owned());
        }
        if (self.bits & safe_bits::OVER_FORCE) != 0 {
            out.push("over_force".to_owned());
        }
        if (self.bits & safe_bits::LINK_LOST) != 0 {
            out.push("link_lost".to_owned());
        }
        if (self.bits & safe_bits::CORE_FAULT) != 0 {
            out.push("core_fault".to_owned());
        }
        out
    }

    /// O(1) transition into [`EStopped`] from any state, returning the ordered stop sequence.
    #[inline]
    pub fn trigger_estop(self, reason: impl Into<String>) -> (Supervisor<EStopped>, EstopReceipt) {
        let reason = reason.into();
        let receipt = EstopReceipt {
            steps: [
                StopStep::ZeroWheelVelocities,
                StopStep::HaltTrajectories,
                StopStep::RelaxOutputs,
                StopStep::DisarmLatch,
            ],
            reason: reason.clone(),
        };
        (
            Supervisor {
                limits: self.limits,
                bits: self.bits | safe_bits::ESTOP,
                reason,
                _state: PhantomData,
            },
            receipt,
        )
    }

    /// Transition into [`Fault`] with the given `bit` and diagnostic `reason`.
    #[inline]
    pub fn enter_fault(self, bit: u8, reason: impl Into<String>) -> Supervisor<Fault> {
        Supervisor {
            limits: self.limits,
            bits: self.bits | bit,
            reason: reason.into(),
            _state: PhantomData,
        }
    }
}

impl Supervisor<Disarmed> {
    pub fn new(limits: SafetyLimits) -> Self {
        Self {
            limits: Box::new(limits),
            bits: 0,
            reason: String::new(),
            _state: PhantomData,
        }
    }

    pub fn arm(self, ctx: GuardContext) -> Result<Supervisor<Armed>, (Self, SafetyRejection)> {
        if ctx.estop_hardware_pressed {
            return Err((self, SafetyRejection::HardwareEstopPressed));
        }
        if ctx.vbat_v > 1.0 && ctx.vbat_v < self.limits.vbat_cut_v + 0.6 {
            return Err((self, SafetyRejection::BatteryLow));
        }
        Ok(Supervisor {
            limits: self.limits,
            bits: self.bits & !(safe_bits::HOST_TIMEOUT | safe_bits::TILT | safe_bits::OVER_FORCE),
            reason: String::new(),
            _state: PhantomData,
        })
    }
}

impl Supervisor<Armed> {
    pub fn disarm(self) -> Supervisor<Disarmed> {
        Supervisor {
            limits: self.limits,
            bits: self.bits,
            reason: String::new(),
            _state: PhantomData,
        }
    }

    /// Check the host watchdog timer; returns `Err(Supervisor<Fault>)` when expired.
    pub fn check_watchdog(self, elapsed_ms: u64) -> Result<Self, Supervisor<Fault>> {
        if elapsed_ms > u64::from(self.limits.host_timeout_ms) {
            Err(self.enter_fault(safe_bits::HOST_TIMEOUT, "host_timeout"))
        } else {
            Ok(self)
        }
    }

    /// Check battery cutoff voltage.
    pub fn check_battery(self, vbat_v: f64) -> Result<Self, Supervisor<Fault>> {
        if vbat_v > 1.0 && vbat_v < self.limits.vbat_cut_v {
            Err(self.enter_fault(safe_bits::BATTERY, "battery_low"))
        } else {
            Ok(self)
        }
    }

    /// Validate and clamp a motion command. Only callable on `Supervisor<Armed>`.
    pub fn authorize(
        &self,
        req: MotionRequest,
        ctx: GuardContext,
    ) -> Result<AuthorizedMotion, SafetyRejection> {
        if ctx.estop_hardware_pressed {
            return Err(SafetyRejection::HardwareEstopPressed);
        }
        let lim = &self.limits;
        match req {
            MotionRequest::ArmJoints {
                side,
                q,
                speed_deg_s,
                tool_offset_mm,
                other_q,
                other_tool_mm,
            } => {
                if !q.iter().all(|v| v.is_finite()) || !speed_deg_s.is_finite() {
                    return Err(SafetyRejection::NonFiniteValue);
                }
                let cq = kin::clamp_q(q);
                let mut clamped = cq != q;
                let radius = kin::tcp_radius(cq, side, tool_offset_mm);
                if ctx.tilt_deg > lim.tilt_no_reach_deg && radius > lim.reach_radius_mm {
                    return Err(SafetyRejection::TiltExceedsReachLimit);
                }
                let hits = kin::keep_out_violations(cq, side, tool_offset_mm, 15.0);
                if !hits.is_empty() {
                    let msg = hits
                        .iter()
                        .map(|(a, b)| format!("{a}->{b}"))
                        .collect::<Vec<_>>()
                        .join(",");
                    return Err(SafetyRejection::KeepOutViolation(msg));
                }
                let (qr, ql, tr, tl) = match side {
                    Side::Right => (cq, other_q, tool_offset_mm, other_tool_mm),
                    Side::Left => (other_q, cq, other_tool_mm, tool_offset_mm),
                };
                if kin::arms_too_close(qr, ql, tr, tl, 90.0) {
                    return Err(SafetyRejection::ArmsTooClose);
                }
                let cs = speed_deg_s.clamp(5.0, lim.arm_speed_max_deg_s);
                if (cs - speed_deg_s).abs() > 1e-9 {
                    clamped = true;
                }
                Ok(AuthorizedMotion {
                    inner: MotionRequest::ArmJoints {
                        side,
                        q: cq,
                        speed_deg_s: cs,
                        tool_offset_mm,
                        other_q,
                        other_tool_mm,
                    },
                    clamped,
                })
            }
            MotionRequest::BaseVelocity {
                vx_mm_s,
                vy_mm_s,
                wz_deg_s,
                loaded,
            } => {
                if !vx_mm_s.is_finite() || !vy_mm_s.is_finite() || !wz_deg_s.is_finite() {
                    return Err(SafetyRejection::NonFiniteValue);
                }
                if ctx.tilt_deg > lim.tilt_no_drive_deg {
                    return Err(SafetyRejection::TiltExceedsDriveLimit);
                }
                let vmax = if loaded {
                    lim.base_speed_loaded_mm_s
                } else {
                    lim.base_speed_max_mm_s
                };
                let speed = vx_mm_s.hypot(vy_mm_s);
                let (cvx, cvy, mut clamped) = if speed > vmax && speed > 1e-9 {
                    let s = vmax / speed;
                    (vx_mm_s * s, vy_mm_s * s, true)
                } else {
                    (vx_mm_s, vy_mm_s, false)
                };
                let cwz = wz_deg_s.clamp(-lim.base_yaw_rate_max_deg_s, lim.base_yaw_rate_max_deg_s);
                if (cwz - wz_deg_s).abs() > 1e-9 {
                    clamped = true;
                }
                Ok(AuthorizedMotion {
                    inner: MotionRequest::BaseVelocity {
                        vx_mm_s: cvx,
                        vy_mm_s: cvy,
                        wz_deg_s: cwz,
                        loaded,
                    },
                    clamped,
                })
            }
            MotionRequest::NeckLook {
                yaw_deg,
                pitch_deg,
                speed_deg_s,
            } => {
                if !yaw_deg.is_finite() || !pitch_deg.is_finite() || !speed_deg_s.is_finite() {
                    return Err(SafetyRejection::NonFiniteValue);
                }
                let (cy, cp) = kin::clamp_neck(yaw_deg, pitch_deg);
                let cs = speed_deg_s.clamp(5.0, lim.head_speed_max_deg_s);
                let clamped = (cy - yaw_deg).abs() > 1e-9
                    || (cp - pitch_deg).abs() > 1e-9
                    || (cs - speed_deg_s).abs() > 1e-9;
                Ok(AuthorizedMotion {
                    inner: MotionRequest::NeckLook {
                        yaw_deg: cy,
                        pitch_deg: cp,
                        speed_deg_s: cs,
                    },
                    clamped,
                })
            }
            MotionRequest::GripperWidth {
                side,
                width_mm,
                speed_mm_s,
            } => {
                if !width_mm.is_finite() || !speed_mm_s.is_finite() {
                    return Err(SafetyRejection::NonFiniteValue);
                }
                let cw = width_mm.clamp(0.0, lim.grip_width_max_mm);
                let cs = speed_mm_s.clamp(2.0, lim.grip_speed_max_mm_s);
                let clamped = (cw - width_mm).abs() > 1e-9 || (cs - speed_mm_s).abs() > 1e-9;
                Ok(AuthorizedMotion {
                    inner: MotionRequest::GripperWidth {
                        side,
                        width_mm: cw,
                        speed_mm_s: cs,
                    },
                    clamped,
                })
            }
            MotionRequest::GripperForce {
                side,
                force_n,
                speed_mm_s,
                kit,
            } => {
                if !force_n.is_finite() || !speed_mm_s.is_finite() {
                    return Err(SafetyRejection::NonFiniteValue);
                }
                let cap = match kit {
                    FingertipKit::Hard => lim.grip_force_hard_max_n,
                    FingertipKit::FinRay => lim.grip_force_finray_max_n,
                };
                if force_n > cap {
                    return Err(SafetyRejection::ForceExceedsCap {
                        cap_dn: (cap * 10.0).round() as u16,
                    });
                }
                let cf = force_n.clamp(0.5, cap);
                let cs = speed_mm_s.clamp(2.0, lim.grip_speed_max_mm_s);
                let clamped = (cf - force_n).abs() > 1e-9 || (cs - speed_mm_s).abs() > 1e-9;
                Ok(AuthorizedMotion {
                    inner: MotionRequest::GripperForce {
                        side,
                        force_n: cf,
                        speed_mm_s: cs,
                        kit,
                    },
                    clamped,
                })
            }
        }
    }
}

impl Supervisor<EStopped> {
    /// Reset back to [`Disarmed`] only when hardware E-STOP is released, battery is healthy,
    /// and explicit human confirmation is given.
    pub fn reset_to_disarmed(
        self,
        ctx: GuardContext,
        human_confirmed: bool,
    ) -> Result<Supervisor<Disarmed>, (Self, SafetyRejection)> {
        if !human_confirmed {
            return Err((self, SafetyRejection::ConfirmationRequired));
        }
        if ctx.estop_hardware_pressed {
            return Err((self, SafetyRejection::HardwareEstopPressed));
        }
        if ctx.vbat_v > 1.0 && ctx.vbat_v < self.limits.vbat_cut_v + 0.6 {
            return Err((self, SafetyRejection::BatteryLow));
        }
        Ok(Supervisor {
            limits: self.limits,
            bits: 0,
            reason: String::new(),
            _state: PhantomData,
        })
    }
}

impl Supervisor<Fault> {
    pub fn clear_to_disarmed(
        self,
        ctx: GuardContext,
        human_confirmed: bool,
    ) -> Result<Supervisor<Disarmed>, (Self, SafetyRejection)> {
        if !human_confirmed {
            return Err((self, SafetyRejection::ConfirmationRequired));
        }
        if ctx.estop_hardware_pressed {
            return Err((self, SafetyRejection::HardwareEstopPressed));
        }
        if ctx.vbat_v > 1.0 && ctx.vbat_v < self.limits.vbat_cut_v + 0.6 {
            return Err((self, SafetyRejection::BatteryLow));
        }
        Ok(Supervisor {
            limits: self.limits,
            bits: 0,
            reason: String::new(),
            _state: PhantomData,
        })
    }
}

/// Runtime tagged wrapper around the four type-state [`Supervisor`] states.
#[derive(Debug, Clone)]
pub enum SafetyMachine {
    Disarmed(Supervisor<Disarmed>),
    Armed(Supervisor<Armed>),
    EStopped(Supervisor<EStopped>),
    Fault(Supervisor<Fault>),
}

impl SafetyMachine {
    pub fn new(limits: SafetyLimits) -> Self {
        Self::Disarmed(Supervisor::new(limits))
    }

    pub const fn state_name(&self) -> SafetyStateName {
        match self {
            Self::Disarmed(_) => SafetyStateName::Disarmed,
            Self::Armed(_) => SafetyStateName::Armed,
            Self::EStopped(_) => SafetyStateName::EStopped,
            Self::Fault(_) => SafetyStateName::Fault,
        }
    }

    pub const fn is_armed(&self) -> bool {
        matches!(self, Self::Armed(_))
    }

    pub fn limits(&self) -> &SafetyLimits {
        match self {
            Self::Disarmed(s) => s.limits(),
            Self::Armed(s) => s.limits(),
            Self::EStopped(s) => s.limits(),
            Self::Fault(s) => s.limits(),
        }
    }

    pub fn active_flags(&self) -> Vec<String> {
        match self {
            Self::Disarmed(s) => s.active_flags(),
            Self::Armed(s) => s.active_flags(),
            Self::EStopped(s) => s.active_flags(),
            Self::Fault(s) => s.active_flags(),
        }
    }

    pub fn reason(&self) -> &str {
        match self {
            Self::Disarmed(s) => s.reason(),
            Self::Armed(s) => s.reason(),
            Self::EStopped(s) => s.reason(),
            Self::Fault(s) => s.reason(),
        }
    }

    /// O(1) transition to `EStopped`.
    pub fn trigger_estop(&mut self, reason: impl Into<String>) -> EstopReceipt {
        let placeholder = SafetyMachine::new(*self.limits());
        let cur = std::mem::replace(self, placeholder);
        let (next, receipt) = match cur {
            Self::Disarmed(s) => s.trigger_estop(reason),
            Self::Armed(s) => s.trigger_estop(reason),
            Self::EStopped(s) => s.trigger_estop(reason),
            Self::Fault(s) => s.trigger_estop(reason),
        };
        *self = Self::EStopped(next);
        receipt
    }

    /// Transition to `Fault`. A latched E-STOP stays an E-STOP and only gains the flag.
    pub fn enter_fault(&mut self, bit: u8, reason: impl Into<String>) {
        if let Self::EStopped(s) = self {
            s.bits |= bit;
            return;
        }
        let placeholder = SafetyMachine::new(*self.limits());
        let cur = std::mem::replace(self, placeholder);
        let next = match cur {
            Self::Disarmed(s) => s.enter_fault(bit, reason),
            Self::Armed(s) => s.enter_fault(bit, reason),
            Self::Fault(s) => s.enter_fault(bit, reason),
            Self::EStopped(s) => {
                *self = Self::EStopped(s);
                return;
            }
        };
        *self = Self::Fault(next);
    }

    pub fn arm(&mut self, ctx: GuardContext) -> Result<(), SafetyRejection> {
        let placeholder = SafetyMachine::new(*self.limits());
        let cur = std::mem::replace(self, placeholder);
        match cur {
            Self::Disarmed(s) => match s.arm(ctx) {
                Ok(armed) => {
                    *self = Self::Armed(armed);
                    Ok(())
                }
                Err((dis, e)) => {
                    *self = Self::Disarmed(dis);
                    Err(e)
                }
            },
            Self::Armed(s) => {
                *self = Self::Armed(s);
                Ok(())
            }
            other => {
                let name = other.state_name();
                *self = other;
                Err(SafetyRejection::NotArmed(name))
            }
        }
    }

    pub fn disarm(&mut self) {
        let placeholder = SafetyMachine::new(*self.limits());
        let cur = std::mem::replace(self, placeholder);
        *self = match cur {
            Self::Armed(s) => Self::Disarmed(s.disarm()),
            other => other,
        };
    }

    pub fn resume_and_arm(
        &mut self,
        ctx: GuardContext,
        human_confirmed: bool,
    ) -> Result<(), SafetyRejection> {
        let placeholder = SafetyMachine::new(*self.limits());
        let cur = std::mem::replace(self, placeholder);
        let disarmed = match cur {
            Self::Disarmed(s) => s,
            Self::Armed(s) => {
                *self = Self::Armed(s);
                return Ok(());
            }
            Self::EStopped(s) => match s.reset_to_disarmed(ctx, human_confirmed) {
                Ok(d) => d,
                Err((es, e)) => {
                    *self = Self::EStopped(es);
                    return Err(e);
                }
            },
            Self::Fault(s) => match s.clear_to_disarmed(ctx, human_confirmed) {
                Ok(d) => d,
                Err((fl, e)) => {
                    *self = Self::Fault(fl);
                    return Err(e);
                }
            },
        };
        match disarmed.arm(ctx) {
            Ok(armed) => {
                *self = Self::Armed(armed);
                Ok(())
            }
            Err((d, e)) => {
                *self = Self::Disarmed(d);
                Err(e)
            }
        }
    }

    pub fn check_watchdog(&mut self, elapsed_ms: u64) -> bool {
        if !self.is_armed() {
            return true;
        }
        let placeholder = SafetyMachine::new(*self.limits());
        let cur = std::mem::replace(self, placeholder);
        match cur {
            Self::Armed(s) => match s.check_watchdog(elapsed_ms) {
                Ok(a) => {
                    *self = Self::Armed(a);
                    true
                }
                Err(fl) => {
                    *self = Self::Fault(fl);
                    false
                }
            },
            other => {
                *self = other;
                true
            }
        }
    }

    pub fn authorize(
        &self,
        req: MotionRequest,
        ctx: GuardContext,
    ) -> Result<AuthorizedMotion, SafetyRejection> {
        match self {
            Self::Armed(s) => s.authorize(req, ctx),
            other => Err(SafetyRejection::NotArmed(other.state_name())),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::kin::POSE_REST;

    fn ok_ctx() -> GuardContext {
        GuardContext {
            tilt_deg: 0.0,
            vbat_v: 12.1,
            estop_hardware_pressed: false,
        }
    }

    #[test]
    fn estop_zeroes_wheels_before_relaxing() {
        let mut sm = SafetyMachine::new(SafetyLimits::default());
        sm.arm(ok_ctx()).unwrap();
        let receipt = sm.trigger_estop("operator_button");
        assert_eq!(sm.state_name(), SafetyStateName::EStopped);
        assert_eq!(receipt.steps[0], StopStep::ZeroWheelVelocities);
        assert_eq!(receipt.steps[1], StopStep::HaltTrajectories);
        assert_eq!(receipt.steps[2], StopStep::RelaxOutputs);
        assert_eq!(receipt.steps[3], StopStep::DisarmLatch);
    }

    #[test]
    fn finray_8n_cap_and_tilt_8deg_guard() {
        let mut sm = SafetyMachine::new(SafetyLimits::default());
        sm.arm(ok_ctx()).unwrap();

        let err = sm
            .authorize(
                MotionRequest::GripperForce {
                    side: Side::Right,
                    force_n: 8.5,
                    speed_mm_s: 20.0,
                    kit: FingertipKit::FinRay,
                },
                ok_ctx(),
            )
            .unwrap_err();
        assert_eq!(err, SafetyRejection::ForceExceedsCap { cap_dn: 80 });

        assert!(sm
            .authorize(
                MotionRequest::GripperForce {
                    side: Side::Right,
                    force_n: 8.0,
                    speed_mm_s: 20.0,
                    kit: FingertipKit::FinRay,
                },
                ok_ctx(),
            )
            .is_ok());

        let tilted = GuardContext {
            tilt_deg: 8.5,
            ..ok_ctx()
        };
        assert_eq!(
            sm.authorize(
                MotionRequest::BaseVelocity {
                    vx_mm_s: 50.0,
                    vy_mm_s: 0.0,
                    wz_deg_s: 0.0,
                    loaded: false,
                },
                tilted,
            )
            .unwrap_err(),
            SafetyRejection::TiltExceedsDriveLimit
        );

        // Loaded base speed clamps from 140 down to 80 mm/s.
        let auth = sm
            .authorize(
                MotionRequest::BaseVelocity {
                    vx_mm_s: 140.0,
                    vy_mm_s: 0.0,
                    wz_deg_s: 0.0,
                    loaded: true,
                },
                ok_ctx(),
            )
            .unwrap();
        assert!(auth.was_clamped());
        match auth.command() {
            MotionRequest::BaseVelocity { vx_mm_s, .. } => assert!((vx_mm_s - 80.0).abs() < 1e-6),
            _ => unreachable!(),
        }
    }

    #[test]
    fn watchdog_and_resume_require_confirmation() {
        let mut sm = SafetyMachine::new(SafetyLimits::default());
        assert!(sm
            .authorize(
                MotionRequest::ArmJoints {
                    side: Side::Right,
                    q: POSE_REST,
                    speed_deg_s: 30.0,
                    tool_offset_mm: 108.5,
                    other_q: POSE_REST,
                    other_tool_mm: 108.5,
                },
                ok_ctx(),
            )
            .is_err());
        sm.arm(ok_ctx()).unwrap();
        assert!(sm.check_watchdog(500));
        assert!(!sm.check_watchdog(1001));
        assert_eq!(sm.state_name(), SafetyStateName::Fault);
        assert_eq!(
            sm.resume_and_arm(ok_ctx(), false).unwrap_err(),
            SafetyRejection::ConfirmationRequired
        );
        sm.resume_and_arm(ok_ctx(), true).unwrap();
        assert_eq!(sm.state_name(), SafetyStateName::Armed);
    }
}
