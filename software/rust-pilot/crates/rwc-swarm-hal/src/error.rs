//! Unified error types for `rwc-swarm-hal`.

use std::fmt;
use std::io;

use rwc_swarm_core::SwarmError;
use serde::{Deserialize, Serialize};

/// Unified error returned by L2 HAL adapters, wire codecs, L3 supervisor, simulator, and MCAP writer.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub enum HalError {
    /// Wire protocol decoding or framing failure.
    Wire(String),
    /// Calibration or run-mode safety gate rejected the operation.
    CalibrationGateBlocked { reason: String },
    /// Calibration rig mode constraint violated (e.g., > 2 nodes or invalid deadman window).
    CalibrationRigViolation { reason: String },
    /// Deadman switch released or timed out in `CalibrationRigMode`, triggering E-STOP.
    DeadmanTimeout { elapsed_ms: u32, timeout_ms: u16 },
    /// AI attempted to reset a latched gateway E-STOP (strictly forbidden).
    AiCannotResetEstop,
    /// AI attempted to clear a frozen physical `StaticObstacleLock` (strictly forbidden).
    AiCannotClearObstacleLock,
    /// Human reset token was missing or empty.
    InvalidHumanAuthorization { reason: String },
    /// Operation rejected because gateway E-STOP is currently latched.
    GatewayEstopLatched { reason: String },
    /// Underlying L1 scheduler error.
    Scheduler(SwarmError),
    /// MCAP serialization or validation error.
    Mcap(String),
    /// Filesystem / stream I/O error.
    Io(String),
    /// Invalid configuration or benchmark parameter.
    InvalidConfig(String),
}

impl fmt::Display for HalError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Wire(msg) => write!(f, "swarm wire error: {msg}"),
            Self::CalibrationGateBlocked { reason } => {
                write!(f, "calibration gate blocked: {reason}")
            }
            Self::CalibrationRigViolation { reason } => {
                write!(f, "calibration rig violation: {reason}")
            }
            Self::DeadmanTimeout {
                elapsed_ms,
                timeout_ms,
            } => write!(
                f,
                "calibration rig deadman switch timed out ({elapsed_ms} ms > {timeout_ms} ms): E-STOP latched"
            ),
            Self::AiCannotResetEstop => {
                f.write_str("AI agents are strictly forbidden from resetting gateway E-STOP")
            }
            Self::AiCannotClearObstacleLock => f.write_str(
                "AI agents are strictly forbidden from clearing physical StaticObstacleLock",
            ),
            Self::InvalidHumanAuthorization { reason } => {
                write!(f, "invalid human authorization: {reason}")
            }
            Self::GatewayEstopLatched { reason } => {
                write!(f, "gateway E-STOP latched: {reason}")
            }
            Self::Scheduler(e) => write!(f, "L1 scheduler error: {e:?}"),
            Self::Mcap(msg) => write!(f, "MCAP error: {msg}"),
            Self::Io(msg) => write!(f, "I/O error: {msg}"),
            Self::InvalidConfig(msg) => write!(f, "invalid config: {msg}"),
        }
    }
}

impl std::error::Error for HalError {}

impl From<SwarmError> for HalError {
    fn from(value: SwarmError) -> Self {
        Self::Scheduler(value)
    }
}

impl From<io::Error> for HalError {
    fn from(value: io::Error) -> Self {
        Self::Io(value.to_string())
    }
}
