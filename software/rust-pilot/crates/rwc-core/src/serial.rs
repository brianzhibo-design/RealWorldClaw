//! Optional USB-CDC serial transport behind the `serial` Cargo feature.

use std::time::Duration;

use rwc_proto::{Deframer, Frame};

use crate::transport::{read_frames, write_frame, Transport, TransportError};

pub struct SerialTransport {
    port: Box<dyn serialport::SerialPort>,
    deframer: Deframer,
    label: String,
}

impl SerialTransport {
    pub fn open(path: &str, baud_rate: u32) -> Result<Self, TransportError> {
        let port = serialport::new(path, baud_rate)
            .timeout(Duration::from_millis(1))
            .open()
            .map_err(|e| TransportError::Protocol(format!("serial open {path}: {e}")))?;
        Ok(Self::from_port(port, format!("serial({path})")))
    }

    pub fn from_port(port: Box<dyn serialport::SerialPort>, label: String) -> Self {
        Self {
            port,
            deframer: Deframer::default(),
            label,
        }
    }
}

impl Transport for SerialTransport {
    fn name(&self) -> &str {
        &self.label
    }

    fn is_simulation(&self) -> bool {
        false
    }

    fn send_frame(&mut self, frame: &Frame) -> Result<(), TransportError> {
        write_frame(&mut self.port, frame)
    }

    fn poll_frames(&mut self) -> Result<Vec<Frame>, TransportError> {
        read_frames(&mut self.port, &mut self.deframer)
    }

    fn frame_errors(&self) -> u32 {
        self.deframer.errors
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use rwc_proto::msg;
    use serialport::{SerialPort, TTYPort};
    use std::io::{Read, Write};
    use std::thread;

    /// A pair of pseudo terminals in place of the USB cable.
    #[test]
    fn frames_go_both_ways_and_a_pulled_cable_is_an_error() {
        let (mut core_end, mut pilot_end) = TTYPort::pair().unwrap();
        let path = pilot_end.name().unwrap();
        // On Linux, re-opening the PTY slave by path exercises full SerialTransport::open().
        // On macOS, serialport's IOSSIOSPEED ioctl returns ENOTTY on /dev/ttys* PTYs (it works
        // on real /dev/cu.* USB-CDC devices), so attach the open PTY end directly there.
        let mut t = if cfg!(target_os = "macos") {
            pilot_end.set_timeout(Duration::from_millis(1)).unwrap();
            SerialTransport::from_port(Box::new(pilot_end), format!("serial({path})"))
        } else {
            drop(pilot_end);
            SerialTransport::open(&path, 115_200).unwrap()
        };

        let ping = msg::ping(7, 1);
        t.send_frame(&ping).unwrap();
        let mut got = vec![0u8; ping.to_wire().unwrap().len()];
        core_end.set_timeout(Duration::from_secs(2)).unwrap();
        core_end.read_exact(&mut got).unwrap();
        assert_eq!(got, ping.to_wire().unwrap());

        assert!(t.poll_frames().unwrap().is_empty(), "a quiet line is fine");
        core_end
            .write_all(&msg::list_ports(9).to_wire().unwrap())
            .unwrap();
        let mut frames = Vec::new();
        for _ in 0..200 {
            frames.extend(t.poll_frames().unwrap());
            if !frames.is_empty() {
                break;
            }
            thread::sleep(Duration::from_millis(5));
        }
        assert_eq!(frames.len(), 1);
        assert_eq!(frames[0].seq, 9);

        drop(core_end);
        assert!(t.poll_frames().is_err(), "reading notices it");
        assert!(t.send_frame(&ping).is_err(), "so does writing");
    }
}
