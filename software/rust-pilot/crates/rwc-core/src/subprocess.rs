//! Transport driving a compiled `h-core` `host_main` (`core_host`) subprocess.
//!
//! `firmware/h-core/test/host_main.cpp` prints `RWC-FW-HOST <fport> <cport>` on stdout and
//! listens on two loopback TCP sockets: `<fport>` for raw COBS+`0x00` frames and `<cport>`
//! for line-oriented hardware-simulation commands (`attach`, `detach`, `estop`, `confirm`, `quit`).

use std::io::{self, BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::time::Duration;

use rwc_proto::{frame_parse, Deframer, Frame};

use crate::kin::Side;
use crate::sim::SimTransport;
use crate::transport::{Transport, TransportError};

pub struct SubprocessTransport {
    child: Child,
    frame_stream: TcpStream,
    ctrl_stream: TcpStream,
    ctrl_reader: BufReader<TcpStream>,
    deframer: Deframer,
    label: String,
    sys_arm: bool,
}

impl SubprocessTransport {
    /// Spawn `hcore_bin` (compiled `firmware/h-core/test/host_main.cpp`) and connect its sockets.
    pub fn spawn(hcore_bin: &Path) -> Result<Self, TransportError> {
        let mut child = Command::new(hcore_bin)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()?;

        let stdout = child
            .stdout
            .take()
            .ok_or_else(|| TransportError::Protocol("missing child stdout".to_owned()))?;
        let mut reader = BufReader::new(stdout);
        let mut line = String::new();
        let n = reader.read_line(&mut line)?;
        if n == 0 {
            let _ = child.kill();
            let _ = child.wait();
            return Err(TransportError::Protocol(
                "h-core host binary exited before announcing ports".to_owned(),
            ));
        }
        let parts: Vec<&str> = line.split_whitespace().collect();
        if parts.len() != 3 || parts[0] != "RWC-FW-HOST" {
            let _ = child.kill();
            let _ = child.wait();
            return Err(TransportError::Protocol(format!(
                "unexpected h-core banner: {}",
                line.trim()
            )));
        }
        let fport: u16 = parts[1]
            .parse()
            .map_err(|_| TransportError::Protocol("invalid frame port".to_owned()))?;
        let cport: u16 = parts[2]
            .parse()
            .map_err(|_| TransportError::Protocol("invalid control port".to_owned()))?;

        let faddr: SocketAddr = ([127, 0, 0, 1], fport).into();
        let caddr: SocketAddr = ([127, 0, 0, 1], cport).into();
        let frame_stream = TcpStream::connect_timeout(&faddr, Duration::from_secs(2))?;
        frame_stream.set_nodelay(true)?;
        frame_stream.set_nonblocking(true)?;

        let ctrl_stream = TcpStream::connect_timeout(&caddr, Duration::from_secs(2))?;
        ctrl_stream.set_read_timeout(Some(Duration::from_secs(2)))?;
        ctrl_stream.set_write_timeout(Some(Duration::from_secs(2)))?;
        let ctrl_reader = BufReader::new(ctrl_stream.try_clone()?);

        Ok(Self {
            child,
            frame_stream,
            ctrl_stream,
            ctrl_reader,
            deframer: Deframer::default(),
            label: format!("h-core-host({fport})"),
            sys_arm: true,
        })
    }

    /// Send one newline-delimited command on `core_host`'s control socket and return its reply.
    pub fn control_cmd(&mut self, cmd: &str) -> Result<String, TransportError> {
        writeln!(self.ctrl_stream, "{cmd}")?;
        self.ctrl_stream.flush()?;
        let mut reply = String::new();
        let n = self.ctrl_reader.read_line(&mut reply)?;
        if n == 0 {
            return Err(TransportError::Disconnected);
        }
        Ok(reply.trim().to_owned())
    }
}

impl Drop for SubprocessTransport {
    fn drop(&mut self) {
        let _ = writeln!(self.ctrl_stream, "quit");
        let _ = self.ctrl_stream.flush();
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

impl Transport for SubprocessTransport {
    fn name(&self) -> &str {
        &self.label
    }

    fn is_simulation(&self) -> bool {
        true
    }

    fn send_frame(&mut self, frame: &Frame) -> Result<(), TransportError> {
        let wire = frame.to_wire()?;
        let mut offset = 0usize;
        while offset < wire.len() {
            match self.frame_stream.write(&wire[offset..]) {
                Ok(0) => return Err(TransportError::Disconnected),
                Ok(k) => offset += k,
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => {
                    std::thread::yield_now();
                }
                Err(e) => return Err(TransportError::Io(e)),
            }
        }
        Ok(())
    }

    fn poll_frames(&mut self) -> Result<Vec<Frame>, TransportError> {
        let mut buf = [0u8; 4096];
        let mut out = Vec::new();
        loop {
            match self.frame_stream.read(&mut buf) {
                Ok(0) => return Err(TransportError::Disconnected),
                Ok(n) => {
                    self.deframer.feed(&buf[..n], |raw| {
                        if let Ok(fr) = frame_parse(raw) {
                            out.push(fr);
                        }
                    });
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) => return Err(TransportError::Io(e)),
            }
        }
        Ok(out)
    }

    fn frame_errors(&self) -> u32 {
        self.deframer.errors
    }

    fn hotplug(&mut self, port: u8, module_key: Option<&str>) -> Result<(), TransportError> {
        let reply = match module_key {
            Some(key) => {
                let hex = SimTransport::eeprom_hex(key, 1000 + u32::from(port))
                    .ok_or_else(|| TransportError::Protocol(format!("unknown module {key}")))?;
                self.control_cmd(&format!("attach {port} {key} {hex}"))?
            }
            None => self.control_cmd(&format!("detach {port}"))?,
        };
        if reply == "ok" {
            Ok(())
        } else {
            Err(TransportError::Protocol(format!(
                "core_host reply: {reply}"
            )))
        }
    }

    fn set_sim_tilt(&mut self, tilt_deg: f64) -> Result<(), TransportError> {
        let _ = self.control_cmd(&format!("tilt {tilt_deg:.3} 0.0"))?;
        Ok(())
    }

    fn set_sim_object(
        &mut self,
        side: Side,
        width_mm: Option<f64>,
        stiffness_n_per_mm: f64,
    ) -> Result<(), TransportError> {
        let port = side.wrist_port();
        let cmd = match width_mm {
            Some(w) => format!("object {port} {w:.3} {stiffness_n_per_mm:.3}"),
            None => format!("object {port} none"),
        };
        let _ = self.control_cmd(&cmd)?;
        Ok(())
    }

    fn set_sim_estop(&mut self, pressed: bool) -> Result<(), TransportError> {
        self.sys_arm = !pressed;
        let _ = self.control_cmd(&format!("estop {}", u8::from(pressed)))?;
        Ok(())
    }

    fn press_sim_confirm(&mut self) -> Result<(), TransportError> {
        let _ = self.control_cmd("confirm")?;
        Ok(())
    }

    fn sys_arm_latch(&self) -> bool {
        self.sys_arm
    }
}
