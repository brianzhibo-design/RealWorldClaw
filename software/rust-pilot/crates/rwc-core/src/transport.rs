//! Pluggable wire-frame transport trait (`SimTransport`, `SubprocessTransport`, optional `SerialTransport`).

use std::fmt;
use std::io;

use rwc_proto::{Frame, FrameError};

use crate::kin::Side;

#[derive(Debug)]
pub enum TransportError {
    Io(io::Error),
    Frame(FrameError),
    Protocol(String),
    Disconnected,
    Unsupported(String),
}

impl fmt::Display for TransportError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(e) => write!(f, "transport I/O error: {e}"),
            Self::Frame(e) => write!(f, "transport frame error: {e}"),
            Self::Protocol(s) => write!(f, "transport protocol error: {s}"),
            Self::Disconnected => f.write_str("transport disconnected"),
            Self::Unsupported(s) => write!(f, "transport operation unsupported: {s}"),
        }
    }
}

impl std::error::Error for TransportError {}

impl From<io::Error> for TransportError {
    fn from(value: io::Error) -> Self {
        Self::Io(value)
    }
}

impl From<FrameError> for TransportError {
    fn from(value: FrameError) -> Self {
        Self::Frame(value)
    }
}

/// Optional simulation-side injection hooks (ignored on real hardware transports).
pub trait Transport: Send {
    fn name(&self) -> &str;
    fn is_simulation(&self) -> bool;

    /// Transmit one framed protocol message (encoded as COBS + `0x00` on the wire).
    fn send_frame(&mut self, frame: &Frame) -> Result<(), TransportError>;

    /// Non-blocking drain of all complete frames received from the peer.
    fn poll_frames(&mut self) -> Result<Vec<Frame>, TransportError>;

    /// Advance in-process simulation by `dt_s` seconds (no-op for external peers).
    fn step(&mut self, _dt_s: f64) {}

    /// Current wire framing/CRC error count observed by this transport.
    fn frame_errors(&self) -> u32 {
        0
    }

    fn hotplug(&mut self, _port: u8, _module_key: Option<&str>) -> Result<(), TransportError> {
        Err(TransportError::Unsupported("hotplug".to_owned()))
    }

    fn set_sim_tilt(&mut self, _tilt_deg: f64) -> Result<(), TransportError> {
        Err(TransportError::Unsupported("set_sim_tilt".to_owned()))
    }

    fn set_sim_object(
        &mut self,
        _side: Side,
        _width_mm: Option<f64>,
        _stiffness_n_per_mm: f64,
    ) -> Result<(), TransportError> {
        Err(TransportError::Unsupported("set_sim_object".to_owned()))
    }

    fn set_sim_estop(&mut self, _pressed: bool) -> Result<(), TransportError> {
        Err(TransportError::Unsupported("set_sim_estop".to_owned()))
    }

    fn press_sim_confirm(&mut self) -> Result<(), TransportError> {
        Err(TransportError::Unsupported("press_sim_confirm".to_owned()))
    }

    /// Snapshot hint for the simulated `SYS_ARM` DET latch (`true` = armed).
    fn sys_arm_latch(&self) -> bool {
        true
    }

    /// Direct query of simulated per-port latch & module state (if supported).
    fn port_latched(&self, _port: u8) -> bool {
        true
    }
}
