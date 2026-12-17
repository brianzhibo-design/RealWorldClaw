//! Optional USB-CDC serial transport behind the `serial` Cargo feature.

use std::io::{self, Read, Write};
use std::time::Duration;

use rwc_proto::{frame_parse, Deframer, Frame};

use crate::transport::{Transport, TransportError};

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
        Ok(Self {
            port,
            deframer: Deframer::default(),
            label: format!("serial({path})"),
        })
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
        let wire = frame.to_wire()?;
        self.port.write_all(&wire)?;
        Ok(())
    }

    fn poll_frames(&mut self) -> Result<Vec<Frame>, TransportError> {
        let mut buf = [0u8; 2048];
        let mut out = Vec::new();
        loop {
            match self.port.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => {
                    self.deframer.feed(&buf[..n], |raw| {
                        if let Ok(fr) = frame_parse(raw) {
                            out.push(fr);
                        }
                    });
                }
                Err(e) if e.kind() == io::ErrorKind::TimedOut => break,
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) => return Err(TransportError::Io(e)),
            }
        }
        Ok(out)
    }

    fn frame_errors(&self) -> u32 {
        self.deframer.errors
    }
}
