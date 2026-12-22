//! Built-in headless kinematic simulator implementing [`Transport`] over real `rwc-proto` framing.
//!
//! Every incoming frame is encoded to COBS wire bytes and deframed back through [`Deframer`]
//! so protocol serialization and CRC-32 checks run on every control command.

use std::collections::VecDeque;

use rwc_proto::{
    build_calib, build_eeprom_image, build_record, encode_ports_payload, find_by_key, flags,
    frame_parse, CalibRecord, CoreStatus, Deframer, ErrCode, Frame, ModuleSpec, MpVal, MsgType,
    PortIdentityBrief, PortSummary, NPORT, PORT_KINDS, PORT_PARENTS,
};

use crate::kin::{self, Side, BASE_R, POSE_REST};
use crate::state::FingertipKit;
use crate::traj::min_jerk;
use crate::transport::{Transport, TransportError};

const FINRAY_FORCE_MAX: f64 = 8.0;
const HARD_FORCE_MAX: f64 = 20.0;
const OPEN_MM: f64 = 56.0;

#[derive(Debug, Clone)]
struct SimObject {
    width_mm: f64,
    stiffness_n_per_mm: f64,
}

/// The action a port is running. As on `h-core`, it ends with exactly one `ACTION_DONE`.
#[derive(Debug, Clone)]
struct SimRun {
    seq: u16,
    call_id: String,
}

/// How a running action ended: status, code and reason of its `ACTION_DONE`.
type Ending = (&'static str, ErrCode, &'static str);
const DONE: Ending = ("done", ErrCode::Ok, "");
const OVER_FORCE: Ending = ("aborted", ErrCode::Limit, "grip_force over limit");

#[derive(Debug, Clone)]
struct SimPort {
    id: u8,
    spec: Option<&'static ModuleSpec>,
    state: &'static str,
    latched: bool,
    output: bool,
    torque: bool,
    serial: u32,
    detail: String,
    run: Option<SimRun>,
    // Joints (arm=5, head=2): one minimum-jerk curve q0 -> q1 per command
    q: [f64; 5],
    dq: [f64; 5],
    q0: [f64; 5],
    q1: [f64; 5],
    t: f64,
    t_len: f64,
    // Gripper (hand-p1)
    width: f64,
    w_target: f64,
    force: f64,
    f_target: f64,
    g_speed: f64,
    g_mode: u8, // 0 idle, 1 width, 2 force
    holding: bool,
    kit: FingertipKit,
    object: Option<SimObject>,
    // Base (base-h1a)
    v: [f64; 3],
    cmd: [f64; 3],
    accel: f64,
    ttl_s: f64,
    odom: [f64; 3],
}

impl SimPort {
    fn empty(id: u8) -> Self {
        Self {
            id,
            spec: None,
            state: "empty",
            latched: false,
            output: false,
            torque: false,
            serial: 1000 + u32::from(id),
            detail: String::new(),
            run: None,
            q: [0.0; 5],
            dq: [0.0; 5],
            q0: [0.0; 5],
            q1: [0.0; 5],
            t: 0.0,
            t_len: 0.0,
            width: OPEN_MM,
            w_target: OPEN_MM,
            force: 0.0,
            f_target: 0.0,
            g_speed: 20.0,
            g_mode: 0,
            holding: false,
            kit: FingertipKit::Hard,
            object: Some(SimObject {
                width_mm: 32.0,
                stiffness_n_per_mm: 2.5,
            }),
            v: [0.0; 3],
            cmd: [0.0; 3],
            accel: 400.0,
            ttl_s: 0.0,
            odom: [0.0; 3],
        }
    }

    /// Stop where the port is now.
    fn halt(&mut self) {
        self.t_len = 0.0;
        self.dq = [0.0; 5];
        self.g_mode = 0;
        self.w_target = self.width;
        self.cmd = [0.0; 3];
        self.v = [0.0; 3];
        self.ttl_s = 0.0;
    }

    /// Plan a new curve from standstill, like `h-core` does for every `move_joints` and `look`.
    fn plan(&mut self, q1: [f64; 5], speed: f64, t_min_s: f64) {
        let dmax = (0..5).fold(0.0_f64, |m, k| m.max((q1[k] - self.q[k]).abs()));
        self.q0 = self.q;
        self.q1 = q1;
        self.t = 0.0;
        self.t_len = (1.875 * dmax / speed).max(t_min_s);
        self.torque = true;
    }

    fn step_joints(&mut self, dt_s: f64) -> Option<Ending> {
        if self.t >= self.t_len {
            return None;
        }
        self.t += dt_s;
        let s = min_jerk(self.t / self.t_len);
        for k in 0..5 {
            let q = self.q0[k] + (self.q1[k] - self.q0[k]) * s;
            self.dq[k] = (q - self.q[k]) / dt_s;
            self.q[k] = q;
        }
        if self.t < self.t_len {
            return None;
        }
        self.dq = [0.0; 5];
        Some(DONE)
    }
}

/// Host-side RWC-H1A simulator speaking `h-core` protocol v2.1 frames.
pub struct SimTransport {
    ports: [SimPort; NPORT],
    deframer: Deframer,
    tx_queue: VecDeque<Frame>,
    seq: u16,
    hello: bool,
    sys_arm: bool,
    estop: bool,
    safe_bits: u8, // bit0 host, bit1 estop, bit2 batt
    vbat: f64,
    tilt_deg: f64,
    t_us: u64,
    /// Ordered log of the most recent `safe_stop_all` sequence (for verification).
    pub last_stop_log: Vec<&'static str>,
}

impl Default for SimTransport {
    fn default() -> Self {
        Self::new_full_h1a()
    }
}

impl SimTransport {
    /// Create a full simulated RWC-H1A with head, dual arms, omni base, and dual P1 grippers.
    pub fn new_full_h1a() -> Self {
        let mut sim = Self {
            ports: std::array::from_fn(|i| SimPort::empty(i as u8)),
            deframer: Deframer::default(),
            tx_queue: VecDeque::new(),
            seq: 0,
            hello: false,
            sys_arm: true,
            estop: false,
            safe_bits: 0,
            vbat: 12.2,
            tilt_deg: 0.0,
            t_us: 0,
            last_stop_log: Vec::new(),
        };
        let defaults = [
            (0, "head-h1a"),
            (1, "arm-h1a"),
            (2, "arm-h1a"),
            (3, "base-h1a"),
            (4, "hand-p1"),
            (5, "hand-p1"),
        ];
        for (port, key) in defaults {
            let _ = sim.attach_internal(port, key, false);
        }
        sim
    }

    pub fn base_velocity(&self) -> [f64; 3] {
        self.ports[3].v
    }

    pub fn base_odom(&self) -> [f64; 3] {
        self.ports[3].odom
    }

    pub fn gripper_force(&self, side: Side) -> f64 {
        self.ports[side.wrist_port() as usize].force
    }

    pub fn gripper_width(&self, side: Side) -> f64 {
        self.ports[side.wrist_port() as usize].width
    }

    pub fn port_module_key(&self, port: u8) -> Option<&'static str> {
        self.ports
            .get(port as usize)
            .and_then(|p| p.spec)
            .map(|s| s.key)
    }

    pub fn port_torque(&self, port: u8) -> bool {
        self.ports.get(port as usize).is_some_and(|p| p.torque)
    }

    fn next_seq(&mut self) -> u16 {
        self.seq = self.seq.wrapping_add(1);
        self.seq
    }

    fn push_reply(&mut self, msg_type: MsgType, rref: u16, fl: u8, payload: MpVal) {
        let seq = self.next_seq();
        self.tx_queue
            .push_back(Frame::new(msg_type, seq, rref, fl, payload));
    }

    fn push_err(&mut self, rref: u16, code: ErrCode, detail: &str) {
        self.push_reply(
            MsgType::Error,
            rref,
            0,
            MpVal::map([
                ("code", MpVal::from(code as u8)),
                ("name", MpVal::from(code.name())),
                ("ref", MpVal::from(rref)),
                ("detail", MpVal::from(detail)),
            ]),
        );
    }

    /// End the action running on `port`, if any.
    fn finish(&mut self, port: usize, (status, code, reason): Ending) {
        let Some(run) = self.ports[port].run.take() else {
            return;
        };
        self.push_reply(
            MsgType::ActionDone,
            run.seq,
            flags::FINAL,
            MpVal::map([
                ("call_id", MpVal::from(run.call_id)),
                ("port", MpVal::from(port)),
                ("status", MpVal::from(status)),
                ("code", MpVal::from(code as u8)),
                ("result", MpVal::map([("reason", MpVal::from(reason))])),
            ]),
        );
    }

    fn safe_stop_names(&self) -> Vec<String> {
        let mut out = Vec::new();
        if (self.safe_bits & 0x04) != 0 {
            out.push("battery".to_owned());
        }
        if (self.safe_bits & 0x02) != 0 {
            out.push("estop".to_owned());
        }
        if (self.safe_bits & 0x01) != 0 {
            out.push("host_timeout".to_owned());
        }
        out
    }

    fn emit_event(&mut self, port: i32, event: &str, data: MpVal, severity: &str) {
        if !self.hello {
            return;
        }
        self.push_reply(
            MsgType::Event,
            0,
            0,
            MpVal::map([
                ("port", MpVal::from(port)),
                ("event", MpVal::from(event)),
                ("source", MpVal::from("core")),
                ("t_us", MpVal::from(self.t_us)),
                ("data", data),
                ("severity", MpVal::from(severity)),
            ]),
        );
    }

    /// Mirrors `Core::safe_stop_all`: zeroes wheel velocities before relaxing outputs.
    fn safe_stop_all(&mut self, bit: u8, relax_all: bool) {
        self.safe_bits |= bit;
        self.last_stop_log.clear();
        for port in 0..NPORT {
            self.finish(port, ("aborted", ErrCode::SafeStop, "safe_stop"));
            self.ports[port].halt();
        }
        self.last_stop_log.push("zero_wheel_velocities");
        self.last_stop_log.push("halt_trajectories");
        if relax_all {
            for p in &mut self.ports {
                p.output = false;
                p.torque = false;
                if p.spec.is_some_and(|s| s.key == "hand-p1") {
                    p.force = 0.0;
                    p.holding = false;
                }
            }
            self.last_stop_log.push("relax_outputs");
            if (bit & 0x02) != 0 {
                self.sys_arm = false;
                for p in &mut self.ports {
                    p.latched = false;
                }
                self.last_stop_log.push("disarm_det_latch");
            }
        } else {
            for p in &mut self.ports {
                p.output = false;
            }
            self.last_stop_log.push("disable_output_hold_torque");
        }
    }

    fn attach_internal(
        &mut self,
        port: u8,
        key: &str,
        emit_ev: bool,
    ) -> Result<(), TransportError> {
        let idx = usize::from(port);
        if idx >= NPORT {
            return Err(TransportError::Protocol(format!("invalid port {port}")));
        }
        let spec = find_by_key(key)
            .ok_or_else(|| TransportError::Protocol(format!("unknown module {key}")))?;
        if spec.port_kind != PORT_KINDS[idx] {
            self.ports[idx].state = "fault";
            self.ports[idx].spec = None;
            self.ports[idx].detail = "port kind mismatch".to_owned();
            return Err(TransportError::Protocol(format!(
                "{key} does not fit port {port} ({})",
                PORT_KINDS[idx].as_str()
            )));
        }
        if let Some(par) = PORT_PARENTS[idx] {
            if self.ports[usize::from(par)].state != "ready" {
                return Err(TransportError::Protocol(format!(
                    "parent port {par} is not ready"
                )));
            }
        }
        let p = &mut self.ports[idx];
        p.spec = Some(spec);
        p.state = "ready";
        p.latched = self.sys_arm && !self.estop;
        p.output = self.safe_bits == 0;
        p.torque = p.output;
        p.kit = FingertipKit::Hard;
        p.detail.clear();
        p.force = 0.0;
        p.holding = false;
        p.width = OPEN_MM;
        if key == "arm-h1a" {
            p.q = POSE_REST;
        }
        p.halt();
        if emit_ev {
            self.emit_event(
                i32::from(port),
                "port_attached",
                MpVal::map([
                    ("state", MpVal::from("ready")),
                    ("model", MpVal::from(spec.model)),
                ]),
                "info",
            );
        }
        Ok(())
    }

    fn detach_internal(&mut self, port: u8, emit_ev: bool) -> Result<(), TransportError> {
        let idx = usize::from(port);
        if idx >= NPORT {
            return Err(TransportError::Protocol(format!("invalid port {port}")));
        }
        for (child, parent) in PORT_PARENTS.iter().enumerate() {
            if *parent == Some(port) && self.ports[child].state != "empty" {
                self.detach_internal(child as u8, emit_ev)?;
            }
        }
        self.finish(idx, ("aborted", ErrCode::NoModule, "detached"));
        let p = &mut self.ports[idx];
        p.spec = None;
        p.state = "empty";
        p.latched = false;
        p.output = false;
        p.torque = false;
        p.detail.clear();
        p.halt();
        p.force = 0.0;
        p.holding = false;
        if emit_ev {
            self.emit_event(i32::from(port), "port_detached", MpVal::empty_map(), "info");
        }
        Ok(())
    }

    fn handle_frame(&mut self, fr: Frame) {
        if fr.ver != rwc_proto::PROTO_VER {
            self.push_err(fr.seq, ErrCode::Version, "unsupported version");
            return;
        }
        let Some(kind) = fr.kind() else {
            self.push_err(fr.seq, ErrCode::Unsupported, "unknown message type");
            return;
        };
        match kind {
            MsgType::Hello => {
                let mut chosen = None;
                if let Some(arr) = fr.payload.get("versions").and_then(MpVal::as_arr) {
                    for v in arr {
                        if v.as_str() == Some("2.1") {
                            chosen = Some("2.1");
                        } else if v.as_str() == Some("2.0") && chosen.is_none() {
                            chosen = Some("2.0");
                        }
                    }
                }
                let Some(ver) = chosen else {
                    self.push_err(fr.seq, ErrCode::Version, "supported: 2.1, 2.0");
                    return;
                };
                self.hello = true;
                self.safe_bits &= !0x01;
                if self.safe_bits == 0 && !self.estop {
                    self.sys_arm = true;
                    for p in &mut self.ports {
                        if p.state == "ready" {
                            p.output = true;
                            p.torque = true;
                            p.latched = true;
                        }
                    }
                }
                let safe = self.safe_stop_names().into_iter().map(MpVal::Str).collect();
                self.push_reply(
                    MsgType::HelloAck,
                    fr.seq,
                    0,
                    MpVal::map([
                        ("version", MpVal::from(ver)),
                        ("fw", MpVal::from("h-core-sim-0.1.0")),
                        ("board", MpVal::from("RWC-H-CORE-SIM")),
                        ("ports", MpVal::from(NPORT)),
                        (
                            "caps",
                            MpVal::Arr(vec![
                                MpVal::from("h_bus"),
                                MpVal::from("smart_i2c"),
                                MpVal::from("subports"),
                                MpVal::from("stop_all"),
                            ]),
                        ),
                        ("max_frame", MpVal::from(rwc_proto::MAX_FRAME)),
                        ("safe_stop", MpVal::Arr(safe)),
                        ("t_us", MpVal::from(self.t_us)),
                    ]),
                );
            }
            MsgType::Ping => {
                if !self.hello {
                    self.push_err(fr.seq, ErrCode::Version, "send HELLO first");
                    return;
                }
                let th = fr.payload.get("t_host_us").cloned().unwrap_or(MpVal::Nil);
                self.push_reply(
                    MsgType::Pong,
                    fr.seq,
                    0,
                    MpVal::map([("t_core_us", MpVal::from(self.t_us)), ("t_host_us", th)]),
                );
            }
            _ if !self.hello => {
                self.push_err(fr.seq, ErrCode::Version, "send HELLO first");
            }
            MsgType::ListPorts => {
                let summaries: Vec<PortSummary> = self
                    .ports
                    .iter()
                    .map(|p| PortSummary {
                        port: p.id,
                        kind: PORT_KINDS[usize::from(p.id)],
                        state: p.state.to_owned(),
                        detail: p.detail.clone(),
                        parent: PORT_PARENTS[usize::from(p.id)],
                        identity: p.spec.map(|s| PortIdentityBrief {
                            model: s.model.to_owned(),
                            vid: s.vendor_id,
                            pid: s.product_id,
                            serial: p.serial,
                            digest: s.digest,
                        }),
                    })
                    .collect();
                let core = CoreStatus {
                    vbat: self.vbat,
                    estop: self.estop,
                    safe_stop: self.safe_stop_names(),
                    frame_errors: self.deframer.errors,
                };
                if let Ok(bytes) = encode_ports_payload(&summaries, &core) {
                    if let Ok(val) = rwc_proto::unpack(&bytes) {
                        self.push_reply(MsgType::Ports, fr.seq, 0, val);
                    }
                }
            }
            MsgType::GetIdentity => {
                let Some(port) = fr
                    .payload
                    .get("port")
                    .and_then(MpVal::as_i64)
                    .and_then(|v| usize::try_from(v).ok())
                    .filter(|&i| i < NPORT)
                else {
                    self.push_err(fr.seq, ErrCode::NoPort, "");
                    return;
                };
                let Some(spec) = self.ports[port].spec else {
                    self.push_err(fr.seq, ErrCode::NoModule, "");
                    return;
                };
                let rec = build_record(spec, self.ports[port].serial, (1, 0), (26, 50));
                self.push_reply(
                    MsgType::Identity,
                    fr.seq,
                    0,
                    MpVal::map([
                        ("port", MpVal::from(port)),
                        ("raw", MpVal::Bin(rec.to_vec())),
                        ("calib_valid", MpVal::Bool(spec.key == "hand-p1")),
                        ("state", MpVal::from(self.ports[port].state)),
                    ]),
                );
            }
            MsgType::StopAll => {
                let mut stopped = Vec::new();
                for port in 0..NPORT {
                    if self.ports[port].state == "ready" {
                        self.finish(port, ("aborted", ErrCode::Ok, "stop_all"));
                        self.ports[port].halt();
                        stopped.push(MpVal::from(port));
                    }
                }
                self.last_stop_log = vec!["zero_wheel_velocities", "halt_trajectories"];
                self.push_reply(
                    MsgType::StopAll,
                    fr.seq,
                    0,
                    MpVal::map([
                        ("stopped", MpVal::Arr(stopped)),
                        ("code", MpVal::from(ErrCode::Ok as u8)),
                    ]),
                );
            }
            MsgType::PortCtrl => {
                let caller = fr.payload.get("caller").and_then(MpVal::as_str);
                if caller != Some("human") {
                    self.push_err(fr.seq, ErrCode::Permission, "human caller required");
                    return;
                }
                let op = fr.payload.get("op").and_then(MpVal::as_str).unwrap_or("");
                if op == "resume" {
                    if self.estop {
                        self.push_err(fr.seq, ErrCode::SafeStop, "estop still pressed");
                        return;
                    }
                    self.safe_bits = 0;
                    self.sys_arm = true;
                    for p in &mut self.ports {
                        if p.state == "ready" {
                            p.latched = true;
                            p.output = true;
                            p.torque = true;
                            p.halt();
                        }
                    }
                    self.push_reply(
                        MsgType::PortCtrl,
                        fr.seq,
                        0,
                        MpVal::map([
                            ("op", MpVal::from("resume")),
                            ("code", MpVal::from(ErrCode::Ok as u8)),
                        ]),
                    );
                } else {
                    self.push_err(fr.seq, ErrCode::Unsupported, op);
                }
            }
            MsgType::Invoke => self.handle_invoke(&fr),
            MsgType::Read => self.handle_read(&fr),
            _ => self.push_err(fr.seq, ErrCode::Unsupported, "unhandled opcode"),
        }
    }

    fn handle_read(&mut self, fr: &Frame) {
        let Some(port) = fr
            .payload
            .get("port")
            .and_then(MpVal::as_i64)
            .and_then(|v| usize::try_from(v).ok())
            .filter(|&i| i < NPORT)
        else {
            self.push_err(fr.seq, ErrCode::NoPort, "");
            return;
        };
        let p = &self.ports[port];
        if p.state != "ready" {
            self.push_err(fr.seq, ErrCode::NoModule, p.state);
            return;
        }
        let key = p.spec.map_or("", |s| s.key);
        let vals = match key {
            "head-h1a" => {
                MpVal::map([("yaw", MpVal::from(p.q[0])), ("pitch", MpVal::from(p.q[1]))])
            }
            "arm-h1a" => MpVal::map([
                ("q_s1", MpVal::from(p.q[0])),
                ("q_s2", MpVal::from(p.q[1])),
                ("q_s3", MpVal::from(p.q[2])),
                ("q_s4", MpVal::from(p.q[3])),
                ("q_s5", MpVal::from(p.q[4])),
                ("dq_s1", MpVal::from(p.dq[0])),
                ("dq_s2", MpVal::from(p.dq[1])),
                ("dq_s3", MpVal::from(p.dq[2])),
                ("dq_s4", MpVal::from(p.dq[3])),
                ("dq_s5", MpVal::from(p.dq[4])),
            ]),
            "base-h1a" => MpVal::map([
                ("odom_x", MpVal::from(p.odom[0])),
                ("odom_y", MpVal::from(p.odom[1])),
                ("odom_yaw", MpVal::from(p.odom[2])),
                ("vx", MpVal::from(p.v[0])),
                ("vy", MpVal::from(p.v[1])),
                ("wz", MpVal::from(p.v[2])),
                ("tilt", MpVal::from(self.tilt_deg)),
            ]),
            "hand-p1" => MpVal::map([
                ("opening", MpVal::from(p.width)),
                ("grip_force", MpVal::from(p.force)),
                ("holding", MpVal::from(p.holding)),
                ("fingertip_kit", MpVal::from(p.kit.as_str())),
            ]),
            _ => MpVal::empty_map(),
        };
        self.push_reply(
            MsgType::ReadResult,
            fr.seq,
            0,
            MpVal::map([
                ("port", MpVal::from(port)),
                ("values", vals),
                ("t_us", MpVal::from(self.t_us)),
            ]),
        );
    }

    fn handle_invoke(&mut self, fr: &Frame) {
        let Some(port) = fr
            .payload
            .get("port")
            .and_then(MpVal::as_i64)
            .and_then(|v| usize::try_from(v).ok())
            .filter(|&i| i < NPORT)
        else {
            self.push_err(fr.seq, ErrCode::NoPort, "");
            return;
        };
        let call_id = fr
            .payload
            .get("call_id")
            .and_then(MpVal::as_str)
            .unwrap_or("")
            .to_owned();
        let action = fr
            .payload
            .get("action")
            .and_then(MpVal::as_str)
            .unwrap_or("")
            .to_owned();
        let caller = fr
            .payload
            .get("caller")
            .and_then(MpVal::as_str)
            .unwrap_or("");
        if self.ports[port].state != "ready" {
            self.push_err(fr.seq, ErrCode::NoModule, "port not ready");
            return;
        }
        let key = self.ports[port].spec.map_or("", |s| s.key);
        let args = fr.payload.get("args");
        let reject = |this: &mut Self, code: ErrCode, detail: &str| {
            this.push_reply(
                MsgType::InvokeAck,
                fr.seq,
                0,
                MpVal::map([
                    ("call_id", MpVal::from(call_id.as_str())),
                    ("status", MpVal::from("rejected")),
                    ("applied", MpVal::empty_map()),
                    ("code", MpVal::from(code as u8)),
                    ("detail", MpVal::from(detail)),
                ]),
            );
        };
        // These two need no motor output, so a safe stop does not block them.
        if self.safe_bits != 0 && action != "stop" && action != "set_fingertip_kit" {
            reject(self, ErrCode::SafeStop, "safe_stop active");
            return;
        }
        let get_f = |k: &str| args.and_then(|a| a.get(k)).and_then(MpVal::as_f64);
        let mut applied = args.cloned().unwrap_or_else(MpVal::empty_map);
        let mut done_now = false;
        match (key, action.as_str()) {
            (_, "stop") => {
                self.ports[port].halt();
                done_now = true;
            }
            ("arm-h1a", "move_joints") => {
                let raw = [
                    get_f("s1").unwrap_or(0.0),
                    get_f("s2").unwrap_or(0.0),
                    get_f("s3").unwrap_or(0.0),
                    get_f("s4").unwrap_or(0.0),
                    get_f("s5").unwrap_or(0.0),
                ];
                let q = kin::clamp_q(raw);
                let spd = get_f("speed").unwrap_or(45.0).clamp(5.0, 90.0);
                let t_min = (get_f("duration_ms").unwrap_or(0.0) / 1000.0).max(0.2);
                self.ports[port].plan(q, spd, t_min);
                applied = MpVal::map([
                    ("s1", MpVal::from(q[0])),
                    ("s2", MpVal::from(q[1])),
                    ("s3", MpVal::from(q[2])),
                    ("s4", MpVal::from(q[3])),
                    ("s5", MpVal::from(q[4])),
                    ("speed", MpVal::from(spd)),
                ]);
            }
            ("head-h1a", "look") => {
                let (y, pt) =
                    kin::clamp_neck(get_f("yaw").unwrap_or(0.0), get_f("pitch").unwrap_or(0.0));
                let spd = get_f("speed").unwrap_or(60.0).clamp(5.0, 120.0);
                self.ports[port].plan([y, pt, 0.0, 0.0, 0.0], spd, 0.15);
                applied = MpVal::map([
                    ("yaw", MpVal::from(y)),
                    ("pitch", MpVal::from(pt)),
                    ("speed", MpVal::from(spd)),
                ]);
            }
            ("base-h1a", "set_velocity") => {
                if self.tilt_deg > 8.0 {
                    reject(self, ErrCode::Limit, "tilt exceeds 8.0 deg");
                    return;
                }
                let vx = get_f("vx").unwrap_or(0.0).clamp(-170.0, 170.0);
                let vy = get_f("vy").unwrap_or(0.0).clamp(-170.0, 170.0);
                let wz = get_f("wz").unwrap_or(0.0).clamp(-60.0, 60.0);
                let accel = get_f("accel").unwrap_or(400.0).clamp(50.0, 800.0);
                let ttl = get_f("ttl_ms").unwrap_or(200.0).clamp(50.0, 500.0) / 1000.0;
                let p = &mut self.ports[port];
                p.cmd = [vx, vy, wz];
                p.accel = accel;
                p.ttl_s = ttl;
                p.torque = true;
            }
            ("hand-p1", "open") => {
                let w = get_f("width").unwrap_or(OPEN_MM).clamp(0.0, OPEN_MM);
                let spd = get_f("speed").unwrap_or(20.0).clamp(2.0, 40.0);
                let p = &mut self.ports[port];
                p.w_target = w;
                p.g_speed = spd;
                p.g_mode = 1;
            }
            ("hand-p1", "close_to_force") => {
                let force = get_f("force").unwrap_or(5.0);
                let cap = match self.ports[port].kit {
                    FingertipKit::Hard => HARD_FORCE_MAX,
                    FingertipKit::FinRay => FINRAY_FORCE_MAX,
                };
                if force > cap {
                    reject(self, ErrCode::Limit, "force exceeds cap");
                    return;
                }
                let spd = get_f("speed").unwrap_or(20.0).clamp(2.0, 40.0);
                let p = &mut self.ports[port];
                p.f_target = force.clamp(0.5, cap);
                p.g_speed = spd;
                p.g_mode = 2;
            }
            ("hand-p1", "set_fingertip_kit") => {
                if caller != "human" {
                    reject(self, ErrCode::Permission, "human caller required");
                    return;
                }
                let kit_s = args
                    .and_then(|a| a.get("kit"))
                    .and_then(MpVal::as_str)
                    .unwrap_or("hard");
                self.ports[port].kit = if kit_s == "finray" {
                    FingertipKit::FinRay
                } else {
                    FingertipKit::Hard
                };
                done_now = true;
            }
            _ => {
                reject(self, ErrCode::UnknownItem, "unknown action");
                return;
            }
        }
        self.finish(port, ("aborted", ErrCode::Ok, "superseded"));
        self.push_reply(
            MsgType::InvokeAck,
            fr.seq,
            0,
            MpVal::map([
                ("call_id", MpVal::from(call_id.as_str())),
                ("status", MpVal::from("accepted")),
                ("applied", applied),
                ("code", MpVal::from(ErrCode::Ok as u8)),
                ("detail", MpVal::from("")),
            ]),
        );
        self.ports[port].run = Some(SimRun {
            seq: fr.seq,
            call_id,
        });
        if done_now {
            self.finish(port, DONE);
        }
    }

    /// Build a sample 128-byte EEPROM image (useful for `SubprocessTransport` `attach` commands).
    pub fn eeprom_hex(key: &str, serial: u32) -> Option<String> {
        let spec = find_by_key(key)?;
        let cal = (key == "hand-p1").then_some(CalibRecord {
            load_scale: 2.28e-5,
            load_offset: -1200,
            zeros: [2048; 5],
            grip_torque_cap: 150,
        });
        let _ = cal.as_ref().map(build_calib);
        let img = build_eeprom_image(spec, serial, cal.as_ref());
        let mut s = String::with_capacity(256);
        for b in img {
            use std::fmt::Write;
            let _ = write!(&mut s, "{b:02x}");
        }
        Some(s)
    }
}

impl Transport for SimTransport {
    fn name(&self) -> &str {
        "sim"
    }

    fn is_simulation(&self) -> bool {
        true
    }

    fn send_frame(&mut self, frame: &Frame) -> Result<(), TransportError> {
        let wire = frame.to_wire()?;
        let mut decoded = Vec::new();
        self.deframer.feed(&wire, |raw| {
            if let Ok(fr) = frame_parse(raw) {
                decoded.push(fr);
            }
        });
        for fr in decoded {
            self.handle_frame(fr);
        }
        Ok(())
    }

    fn poll_frames(&mut self) -> Result<Vec<Frame>, TransportError> {
        Ok(self.tx_queue.drain(..).collect())
    }

    fn step(&mut self, dt_s: f64) {
        if dt_s <= 0.0 || !dt_s.is_finite() {
            return;
        }
        self.t_us = self.t_us.saturating_add((dt_s * 1_000_000.0) as u64);
        if self.safe_bits != 0 {
            return;
        }
        let mut ended: [Option<Ending>; NPORT] = [None; NPORT];
        for (p, ended) in self.ports.iter_mut().zip(&mut ended) {
            if p.state != "ready" || !p.output {
                continue;
            }
            let key = p.spec.map_or("", |s| s.key);
            match key {
                "arm-h1a" | "head-h1a" => *ended = p.step_joints(dt_s),
                "base-h1a" => {
                    if self.tilt_deg > 8.0 {
                        p.cmd = [0.0; 3];
                        p.v = [0.0; 3];
                        continue;
                    }
                    if p.ttl_s > 0.0 {
                        p.ttl_s -= dt_s;
                        if p.ttl_s <= 0.0 {
                            p.cmd = [0.0; 3];
                        }
                    }
                    let al = p.accel * dt_s;
                    let aa = (p.accel / BASE_R).to_degrees() * dt_s;
                    for k in 0..3 {
                        let st = if k < 2 { al } else { aa };
                        p.v[k] += (p.cmd[k] - p.v[k]).clamp(-st, st);
                    }
                    let yaw = p.odom[2].to_radians();
                    let (sy, cy) = yaw.sin_cos();
                    p.odom[0] += (p.v[0] * cy - p.v[1] * sy) * dt_s;
                    p.odom[1] += (p.v[0] * sy + p.v[1] * cy) * dt_s;
                    p.odom[2] += p.v[2] * dt_s;
                    if p.ttl_s <= 0.0 && p.v.iter().all(|v| v.abs() < 1e-3) {
                        *ended = Some(DONE);
                    }
                }
                "hand-p1" => {
                    let cap = match p.kit {
                        FingertipKit::Hard => HARD_FORCE_MAX,
                        FingertipKit::FinRay => FINRAY_FORCE_MAX,
                    };
                    if p.g_mode == 1 {
                        if p.w_target < p.width && p.kit == FingertipKit::FinRay && p.force >= cap {
                            p.g_mode = 0;
                            p.w_target = p.width;
                            *ended = Some(("aborted", ErrCode::Limit, "soft tip force cap"));
                        } else {
                            let d = p.w_target - p.width;
                            let st = p.g_speed * dt_s;
                            p.width = (p.width + d.clamp(-st, st)).clamp(0.0, OPEN_MM);
                            if (p.w_target - p.width).abs() < 1e-4 {
                                p.g_mode = 0;
                                *ended = Some(DONE);
                            }
                        }
                    } else if p.g_mode == 2 {
                        if p.force >= p.f_target || p.width <= 0.0 {
                            p.g_mode = 0;
                            *ended = Some(DONE);
                        } else {
                            let mut st = p.g_speed * dt_s;
                            if p.force > 0.3 {
                                st = st.min(3.0 * dt_s);
                            }
                            p.width = (p.width - st).max(0.0);
                        }
                    }
                    p.force = match &p.object {
                        Some(obj) if p.width < obj.width_mm => {
                            (obj.width_mm - p.width) * obj.stiffness_n_per_mm
                        }
                        _ => 0.0,
                    };
                    if p.force > cap {
                        *ended = Some(OVER_FORCE);
                        p.width = (p.width + 2.0).min(OPEN_MM);
                        p.w_target = p.width;
                        p.g_mode = 0;
                        p.force = match &p.object {
                            Some(obj) if p.width < obj.width_mm => {
                                (obj.width_mm - p.width) * obj.stiffness_n_per_mm
                            }
                            _ => 0.0,
                        };
                    }
                    p.holding = p.force > 0.5 && p.width > 0.0;
                }
                _ => {}
            }
        }
        for (port, ending) in ended.into_iter().enumerate() {
            let Some(e) = ending else { continue };
            self.finish(port, e);
            if e == OVER_FORCE {
                let data = MpVal::map([("property", MpVal::from("grip_force"))]);
                self.emit_event(port as i32, "over_force", data, "critical");
            }
        }
    }

    fn frame_errors(&self) -> u32 {
        self.deframer.errors
    }

    fn hotplug(&mut self, port: u8, module_key: Option<&str>) -> Result<(), TransportError> {
        match module_key {
            Some(k) => self.attach_internal(port, k, true),
            None => self.detach_internal(port, true),
        }
    }

    fn set_sim_tilt(&mut self, tilt_deg: f64) -> Result<(), TransportError> {
        let tipped = tilt_deg > 8.0 && self.tilt_deg <= 8.0;
        self.tilt_deg = tilt_deg;
        if tipped {
            self.finish(3, ("aborted", ErrCode::Limit, "tilt over limit"));
            self.ports[3].halt();
            let data = MpVal::map([
                ("value", MpVal::from(tilt_deg)),
                ("limit", MpVal::from(8.0)),
            ]);
            self.emit_event(3, "tilt_stop", data, "critical");
        }
        Ok(())
    }

    fn set_sim_object(
        &mut self,
        side: Side,
        width_mm: Option<f64>,
        stiffness_n_per_mm: f64,
    ) -> Result<(), TransportError> {
        let p = &mut self.ports[usize::from(side.wrist_port())];
        p.object = width_mm.map(|w| SimObject {
            width_mm: w,
            stiffness_n_per_mm: stiffness_n_per_mm.max(0.1),
        });
        Ok(())
    }

    fn set_sim_estop(&mut self, pressed: bool) -> Result<(), TransportError> {
        self.estop = pressed;
        if pressed {
            self.safe_stop_all(0x02, true);
            self.emit_event(-1, "estop_pressed", MpVal::empty_map(), "critical");
        } else {
            self.emit_event(-1, "estop_released", MpVal::empty_map(), "info");
        }
        Ok(())
    }

    fn press_sim_confirm(&mut self) -> Result<(), TransportError> {
        Ok(())
    }

    fn sys_arm_latch(&self) -> bool {
        self.sys_arm
    }

    fn port_latched(&self, port: u8) -> bool {
        self.ports.get(usize::from(port)).is_some_and(|p| p.latched)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rwc_proto::msg;

    #[test]
    fn sim_handshake_hotplug_soft_tip_and_estop_order() {
        let mut sim = SimTransport::new_full_h1a();
        sim.send_frame(&msg::hello(1, "rwc-test", "0.1.0")).unwrap();
        let replies = sim.poll_frames().unwrap();
        assert_eq!(replies[0].kind(), Some(MsgType::HelloAck));
        assert_eq!(
            replies[0].payload.get("version").unwrap().as_str(),
            Some("2.1")
        );

        // Drive base and verify integration.
        sim.send_frame(&msg::invoke(
            2,
            3,
            "set_velocity",
            MpVal::map([
                ("vx", MpVal::from(100.0)),
                ("vy", MpVal::from(0.0)),
                ("wz", MpVal::from(0.0)),
                ("accel", MpVal::from(400.0)),
                ("ttl_ms", MpVal::from(500.0)),
            ]),
            "agent",
            "call-1",
            None,
        ))
        .unwrap();
        for _ in 0..50 {
            sim.step(0.005);
        }
        assert!(sim.base_velocity()[0] > 50.0);
        assert!(sim.base_odom()[0] > 0.0);

        // E-STOP zeroes wheels before relaxing outputs and drops DET latch.
        sim.set_sim_estop(true).unwrap();
        assert_eq!(sim.base_velocity(), [0.0; 3]);
        assert!(!sim.port_torque(3));
        assert!(!sim.sys_arm_latch());
        assert_eq!(
            sim.last_stop_log,
            vec![
                "zero_wheel_velocities",
                "halt_trajectories",
                "relax_outputs",
                "disarm_det_latch"
            ]
        );

        // Release and resume.
        sim.set_sim_estop(false).unwrap();
        sim.send_frame(&msg::port_ctrl_resume(3)).unwrap();
        let _ = sim.poll_frames().unwrap();
        assert!(sim.sys_arm_latch());

        // Hot-plug wrist from P1 -> G1 (0x1104) -> P1 with finray 8 N cap.
        sim.hotplug(4, Some("tool-g1")).unwrap();
        assert_eq!(sim.port_module_key(4), Some("tool-g1"));
        sim.hotplug(4, Some("hand-p1")).unwrap();
        sim.send_frame(&msg::invoke(
            4,
            4,
            "set_fingertip_kit",
            MpVal::map([("kit", MpVal::from("finray"))]),
            "human",
            "call-2",
            None,
        ))
        .unwrap();
        sim.send_frame(&msg::invoke(
            5,
            4,
            "close_to_force",
            MpVal::map([("force", MpVal::from(6.0)), ("speed", MpVal::from(30.0))]),
            "agent",
            "call-3",
            None,
        ))
        .unwrap();
        for _ in 0..400 {
            sim.step(0.005);
        }
        assert!(sim.gripper_force(Side::Right) >= 5.5);
        assert!(sim.gripper_force(Side::Right) <= FINRAY_FORCE_MAX);

        // Detaching shoulder cascades to wrist.
        sim.hotplug(1, None).unwrap();
        assert_eq!(sim.port_module_key(4), None);
    }
}
