//! Pluggable wire-frame transport trait (`SimTransport`, `SubprocessTransport`, optional `SerialTransport`).

use std::fmt;
use std::io::{self, Read, Write};
use std::thread;
use std::time::{Duration, Instant};

use rwc_proto::{frame_parse, Deframer, Frame, FrameError};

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

/// Longest time a line may refuse to take a frame before it counts as dead.
const WRITE_MAX: Duration = Duration::from_millis(250);

fn is_busy(e: &io::Error) -> bool {
    use io::ErrorKind::{Interrupted, TimedOut, WouldBlock};
    matches!(e.kind(), Interrupted | TimedOut | WouldBlock)
}

/// Write one whole frame to a non-blocking (or short-timeout) stream.
pub(crate) fn write_frame(line: &mut impl Write, frame: &Frame) -> Result<(), TransportError> {
    let wire = frame.to_wire()?;
    let t0 = Instant::now();
    let mut sent = 0;
    while sent < wire.len() {
        match line.write(&wire[sent..]) {
            Ok(0) => return Err(TransportError::Disconnected),
            Ok(n) => sent += n,
            Err(e) if !is_busy(&e) => return Err(TransportError::Io(e)),
            Err(_) if t0.elapsed() < WRITE_MAX => thread::yield_now(),
            Err(_) => {
                let e = io::Error::new(io::ErrorKind::TimedOut, "the line takes no more data");
                return Err(TransportError::Io(e));
            }
        }
    }
    Ok(())
}

/// Read all complete frames that have arrived on a non-blocking (or short-timeout) stream.
/// Frames from before the line closed still count; the next call then reports the end.
pub(crate) fn read_frames(
    line: &mut impl Read,
    deframer: &mut Deframer,
) -> Result<Vec<Frame>, TransportError> {
    let mut buf = [0u8; 4096];
    let mut out = Vec::new();
    let end = loop {
        match line.read(&mut buf) {
            Ok(0) => break Some(TransportError::Disconnected),
            Ok(n) => deframer.feed(&buf[..n], |raw| {
                if let Ok(fr) = frame_parse(raw) {
                    out.push(fr);
                }
            }),
            Err(e) if is_busy(&e) => break None,
            Err(e) => break Some(TransportError::Io(e)),
        }
    };
    match end {
        Some(e) if out.is_empty() => Err(e),
        _ => Ok(out),
    }
}

/// Optional simulation-side injection hooks (ignored on real hardware transports).
pub trait Transport: Send {
    fn name(&self) -> &str;
    fn is_simulation(&self) -> bool;

    /// Transmit one framed protocol message (encoded as COBS + `0x00` on the wire).
    /// An error means that the link is gone.
    fn send_frame(&mut self, frame: &Frame) -> Result<(), TransportError>;

    /// Non-blocking drain of all complete frames received from the peer.
    /// An error means that the link is gone.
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

#[cfg(test)]
mod tests {
    use super::*;
    use rwc_proto::msg;

    /// A line that yields the given reads one after the other, and then `end`.
    struct Line {
        reads: Vec<Vec<u8>>,
        end: Option<io::ErrorKind>, // None: closed (end of file)
    }

    impl Read for Line {
        fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            if self.reads.is_empty() {
                return self.end.map_or(Ok(0), |kind| Err(kind.into()));
            }
            let chunk = self.reads.remove(0);
            buf[..chunk.len()].copy_from_slice(&chunk);
            Ok(chunk.len())
        }
    }

    #[test]
    fn closed_line_first_yields_its_frames_and_then_an_error() {
        let wire = msg::ping(1, 0).to_wire().unwrap();
        let (a, b) = wire.split_at(5);
        for end in [None, Some(io::ErrorKind::BrokenPipe)] {
            let mut deframer = Deframer::default();
            let mut line = Line {
                reads: vec![a.to_vec(), b.to_vec()],
                end,
            };
            assert_eq!(read_frames(&mut line, &mut deframer).unwrap().len(), 1);
            assert!(read_frames(&mut line, &mut deframer).is_err());
        }
        let mut quiet = Line {
            reads: vec![a.to_vec()],
            end: Some(io::ErrorKind::TimedOut),
        };
        let frames = read_frames(&mut quiet, &mut Deframer::default()).unwrap();
        assert!(frames.is_empty(), "no data is not an error");
    }

    /// Takes a few bytes per write, after refusing the first `busy` ones.
    struct Slow {
        busy: usize,
        taken: Vec<u8>,
    }

    impl Write for Slow {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            if self.busy > 0 {
                self.busy -= 1;
                return Err(io::ErrorKind::WouldBlock.into());
            }
            let n = buf.len().min(3);
            self.taken.extend_from_slice(&buf[..n]);
            Ok(n)
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn busy_line_gets_the_whole_frame_and_a_stuck_one_is_an_error() {
        let ping = msg::ping(1, 0);
        let mut slow = Slow {
            busy: 4,
            taken: Vec::new(),
        };
        write_frame(&mut slow, &ping).unwrap();
        assert_eq!(slow.taken, ping.to_wire().unwrap());

        let mut stuck = Slow {
            busy: usize::MAX,
            taken: Vec::new(),
        };
        let t0 = Instant::now();
        assert!(write_frame(&mut stuck, &ping).is_err());
        assert!(t0.elapsed() < WRITE_MAX * 4);
    }
}
