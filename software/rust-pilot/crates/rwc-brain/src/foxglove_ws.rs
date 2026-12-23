//! Minimal read-only `foxglove.sdk.v1` live WebSocket telemetry broadcaster over existing
//! pure-Rust `tungstenite` (zero `tokio`, zero `prost`, zero `aws-lc-rs`, zero new crates).
//!
//! Safety invariants:
//! - Strictly `#![forbid(unsafe_code)]`.
//! - Default bind is loopback `127.0.0.1:8765`.
//! - Strictly **read-only observer**: advertises `capabilities: []` and rejects any client
//!   publish/service/parameter attempt with a `status` warning; never mutates robot state.

#![forbid(unsafe_code)]

use std::collections::BTreeMap;
use std::fmt;
use std::fs;
use std::io;
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

use rwc_core::{
    build_compressed_image_json, build_frame_transforms_json, build_guard_scan_json,
    build_joint_states_json, build_vetbook_log_json, export_sim_mcap, foxglove_channel,
    rwcrec_to_mcap, sim_guard_free16_mm, validate_mcap_bytes, BinaryRecorder, ControlCommand,
    Controller, McapError, McapValidationSummary, RobotSnapshot, RwcRecHeader, SafetyLimits,
    SafetyStateName, Side, SimTransport, FOXGLOVE_CHANNEL_SPECS, MCAP_URDF_JOINT_NAMES,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tungstenite::client::IntoClientRequest;
use tungstenite::http::HeaderValue;
use tungstenite::{Message, WebSocket};

use crate::camera::{FrameSource, SimCameraSource};

pub const FOXGLOVE_SUBPROTOCOL: &str = "foxglove.sdk.v1";
pub const DEFAULT_FOXGLOVE_WS_BIND: &str = "127.0.0.1:8765";
pub const DEFAULT_FOXGLOVE_HZ: u32 = 20;
pub const FOXGLOVE_OP_MESSAGE_DATA: u8 = 0x01;
pub const MAX_FOXGLOVE_CLIENTS: usize = 8;

#[derive(Debug)]
pub enum FoxgloveWsError {
    Io(io::Error),
    Codec(String),
    Protocol(String),
    Mcap(McapError),
}

impl fmt::Display for FoxgloveWsError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(e) => write!(f, "foxglove WS I/O error: {e}"),
            Self::Codec(s) => write!(f, "foxglove WS codec error: {s}"),
            Self::Protocol(s) => write!(f, "foxglove WS protocol error: {s}"),
            Self::Mcap(e) => write!(f, "MCAP error: {e}"),
        }
    }
}

impl std::error::Error for FoxgloveWsError {}

impl From<io::Error> for FoxgloveWsError {
    fn from(value: io::Error) -> Self {
        Self::Io(value)
    }
}

impl From<McapError> for FoxgloveWsError {
    fn from(value: McapError) -> Self {
        Self::Mcap(value)
    }
}

/// Encode a `foxglove.sdk.v1` binary `MessageData` (`0x01`) frame:
/// `[0x01 (u8)][subscription_id (u32 LE)][timestamp_ns (u64 LE)][payload bytes]`.
pub fn encode_foxglove_message_data(sub_id: u32, timestamp_ns: u64, payload: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(13 + payload.len());
    out.push(FOXGLOVE_OP_MESSAGE_DATA);
    out.extend_from_slice(&sub_id.to_le_bytes());
    out.extend_from_slice(&timestamp_ns.to_le_bytes());
    out.extend_from_slice(payload);
    out
}

/// Decode a `foxglove.sdk.v1` binary `MessageData` (`0x01`) frame into `(sub_id, ts_ns, payload)`.
pub fn decode_foxglove_message_data(raw: &[u8]) -> Result<(u32, u64, &[u8]), FoxgloveWsError> {
    if raw.len() < 13 {
        return Err(FoxgloveWsError::Protocol(
            "MessageData frame shorter than 13-byte header".to_owned(),
        ));
    }
    if raw[0] != FOXGLOVE_OP_MESSAGE_DATA {
        return Err(FoxgloveWsError::Protocol(format!(
            "unexpected binary opcode 0x{:02X} (expected 0x01)",
            raw[0]
        )));
    }
    let sub_id = u32::from_le_bytes([raw[1], raw[2], raw[3], raw[4]]);
    let ts_ns = u64::from_le_bytes([
        raw[5], raw[6], raw[7], raw[8], raw[9], raw[10], raw[11], raw[12],
    ]);
    Ok((sub_id, ts_ns, &raw[13..]))
}

/// Build the `foxglove.sdk.v1` `serverInfo` JSON handshake frame (explicitly read-only).
pub fn build_server_info_json(simulation: bool) -> Value {
    json!({
        "op": "serverInfo",
        "name": "rwc-pilot (RWC-H1A, read-only)",
        "capabilities": [],
        "supportedEncodings": ["json"],
        "metadata": {
            "robot": "RWC-H1A",
            "read_only": "true",
            "simulation": if simulation { "true" } else { "false" }
        }
    })
}

/// Build the `foxglove.sdk.v1` `advertise` JSON frame listing all 5 standard H1A channels.
pub fn build_advertise_json() -> Value {
    let channels: Vec<Value> = FOXGLOVE_CHANNEL_SPECS
        .iter()
        .map(|spec| {
            json!({
                "id": spec.id,
                "topic": spec.topic,
                "encoding": "json",
                "schemaName": spec.schema_name,
                "schema": spec.schema_json,
                "schemaEncoding": "jsonschema"
            })
        })
        .collect();
    json!({
        "op": "advertise",
        "channels": channels
    })
}

struct FoxgloveClientConn {
    ws: WebSocket<TcpStream>,
    /// Map of client `subscription_id -> channel_id` (`1..=5`).
    subs: BTreeMap<u32, u16>,
}

/// Non-blocking, strictly read-only `foxglove.sdk.v1` WebSocket telemetry broadcaster.
pub struct FoxgloveWsServer {
    listener: TcpListener,
    local_addr: SocketAddr,
    simulation: bool,
    clients: Vec<FoxgloveClientConn>,
    readonly_rejections: u64,
}

impl FoxgloveWsServer {
    pub fn bind(bind_addr: &str, simulation: bool) -> Result<Self, FoxgloveWsError> {
        let listener = TcpListener::bind(bind_addr)?;
        listener.set_nonblocking(true)?;
        let local_addr = listener.local_addr()?;
        Ok(Self {
            listener,
            local_addr,
            simulation,
            clients: Vec::new(),
            readonly_rejections: 0,
        })
    }

    pub const fn local_addr(&self) -> SocketAddr {
        self.local_addr
    }

    pub fn client_count(&self) -> usize {
        self.clients.len()
    }

    pub const fn readonly_rejections(&self) -> u64 {
        self.readonly_rejections
    }

    /// Accept waiting WebSocket clients (`Sec-WebSocket-Protocol: foxglove.sdk.v1`) and process
    /// incoming `subscribe`/`unsubscribe` messages without blocking the caller.
    pub fn poll(&mut self) {
        // 1. Accept new connections up to MAX_FOXGLOVE_CLIENTS.
        while self.clients.len() < MAX_FOXGLOVE_CLIENTS {
            let stream = match self.listener.accept() {
                Ok((s, _)) => s,
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(_) => break,
            };
            let _ = stream.set_nonblocking(false);
            let _ = stream.set_read_timeout(Some(Duration::from_secs(1)));
            let _ = stream.set_write_timeout(Some(Duration::from_secs(1)));
            let _ = stream.set_nodelay(true);

            let ws_res = tungstenite::accept_hdr(
                stream,
                |req: &tungstenite::handshake::server::Request,
                 mut resp: tungstenite::handshake::server::Response| {
                    let wants_foxglove = req
                        .headers()
                        .get("sec-websocket-protocol")
                        .and_then(|v| v.to_str().ok())
                        .map_or(true, |s| {
                            s.split(',').any(|p| p.trim() == FOXGLOVE_SUBPROTOCOL)
                        });
                    if wants_foxglove {
                        if let Ok(hv) = HeaderValue::from_str(FOXGLOVE_SUBPROTOCOL) {
                            resp.headers_mut().insert("sec-websocket-protocol", hv);
                        }
                    }
                    Ok(resp)
                },
            );

            let mut ws = match ws_res {
                Ok(w) => w,
                Err(_) => continue,
            };

            let info_ok = serde_json::to_string(&build_server_info_json(self.simulation))
                .ok()
                .is_some_and(|s| ws.send(Message::Text(s.into())).is_ok());
            let adv_ok = serde_json::to_string(&build_advertise_json())
                .ok()
                .is_some_and(|s| ws.send(Message::Text(s.into())).is_ok());
            if !info_ok || !adv_ok {
                continue;
            }
            let _ = ws.get_ref().set_nonblocking(true);
            self.clients.push(FoxgloveClientConn {
                ws,
                subs: BTreeMap::new(),
            });
        }

        // 2. Drain inbound client control messages (subscribe / unsubscribe / reject writes).
        let mut keep = Vec::with_capacity(self.clients.len());
        let mut rejected_delta = 0u64;
        for mut client in self.clients.drain(..) {
            let mut alive = true;
            for _ in 0..32 {
                match client.ws.read() {
                    Ok(Message::Text(txt)) => {
                        if let Ok(val) = serde_json::from_str::<Value>(txt.as_str()) {
                            match val.get("op").and_then(Value::as_str) {
                                Some("subscribe") => {
                                    if let Some(arr) =
                                        val.get("subscriptions").and_then(Value::as_array)
                                    {
                                        for item in arr {
                                            let sub_id = item
                                                .get("id")
                                                .and_then(Value::as_u64)
                                                .and_then(|u| u32::try_from(u).ok());
                                            let ch_id = item
                                                .get("channelId")
                                                .and_then(Value::as_u64)
                                                .and_then(|u| u16::try_from(u).ok());
                                            if let (Some(sid), Some(cid)) = (sub_id, ch_id) {
                                                if FOXGLOVE_CHANNEL_SPECS
                                                    .iter()
                                                    .any(|s| s.id == cid)
                                                {
                                                    client.subs.insert(sid, cid);
                                                }
                                            }
                                        }
                                    }
                                }
                                Some("unsubscribe") => {
                                    if let Some(arr) =
                                        val.get("subscriptionIds").and_then(Value::as_array)
                                    {
                                        for item in arr {
                                            if let Some(sid) = item
                                                .get("id")
                                                .or(Some(item))
                                                .and_then(Value::as_u64)
                                                .and_then(|u| u32::try_from(u).ok())
                                            {
                                                client.subs.remove(&sid);
                                            }
                                        }
                                    }
                                }
                                Some(other) => {
                                    // Strictly read-only: reject any publish/service/param request.
                                    rejected_delta += 1;
                                    let warn = json!({
                                        "op": "status",
                                        "level": 1,
                                        "message": format!(
                                            "rwc-pilot foxglove.sdk.v1 bridge is strictly read-only; ignored op '{other}'"
                                        )
                                    });
                                    if let Ok(s) = serde_json::to_string(&warn) {
                                        let _ = client.ws.send(Message::Text(s.into()));
                                    }
                                }
                                None => {}
                            }
                        }
                    }
                    Ok(Message::Binary(_)) => {
                        rejected_delta += 1;
                        let warn = json!({
                            "op": "status",
                            "level": 1,
                            "message": "rwc-pilot foxglove.sdk.v1 bridge is strictly read-only; binary client publish ignored"
                        });
                        if let Ok(s) = serde_json::to_string(&warn) {
                            let _ = client.ws.send(Message::Text(s.into()));
                        }
                    }
                    Ok(Message::Ping(p)) => {
                        let _ = client.ws.send(Message::Pong(p));
                    }
                    Ok(Message::Pong(_) | Message::Frame(_)) => {}
                    Ok(Message::Close(_)) => {
                        alive = false;
                        break;
                    }
                    Err(tungstenite::Error::Io(ref e)) if e.kind() == io::ErrorKind::WouldBlock => {
                        break;
                    }
                    Err(_) => {
                        alive = false;
                        break;
                    }
                }
            }
            if alive {
                keep.push(client);
            }
        }
        self.readonly_rejections = self.readonly_rejections.saturating_add(rejected_delta);
        self.clients = keep;
    }

    /// Broadcast subscribed telemetry channels for `snap` as `foxglove.sdk.v1` binary `0x01` frames.
    pub fn broadcast_snapshot(
        &mut self,
        snap: &RobotSnapshot,
        jpeg: Option<&[u8]>,
        log_event: Option<(u8, &str)>,
    ) -> usize {
        if self.clients.is_empty() {
            return 0;
        }
        let t_ns = snap.t_us.saturating_mul(1_000);
        let mut cache: BTreeMap<u16, Vec<u8>> = BTreeMap::new();
        let mut sent = 0usize;

        let mut keep = Vec::with_capacity(self.clients.len());
        for mut client in self.clients.drain(..) {
            let mut alive = true;
            for (&sub_id, &ch_id) in &client.subs {
                let payload = match cache.get(&ch_id) {
                    Some(bytes) => Some(bytes.as_slice()),
                    None => {
                        let maybe_val = match ch_id {
                            foxglove_channel::JOINT_STATES => {
                                Some(build_joint_states_json(snap, t_ns))
                            }
                            foxglove_channel::FRAME_TRANSFORMS => {
                                Some(build_frame_transforms_json(snap, t_ns))
                            }
                            foxglove_channel::COMPRESSED_IMAGE => {
                                jpeg.map(|j| build_compressed_image_json(j, t_ns))
                            }
                            foxglove_channel::GUARD_SCAN => {
                                let free16 = sim_guard_free16_mm(snap);
                                Some(build_guard_scan_json(&free16, t_ns))
                            }
                            foxglove_channel::VETBOOK_LOG => {
                                let (lvl, msg) = log_event.unwrap_or_else(|| {
                                    if snap.safety_state == SafetyStateName::EStopped {
                                        (5, "E-STOP active")
                                    } else {
                                        (2, "RWC-H1A heartbeat")
                                    }
                                });
                                Some(build_vetbook_log_json(lvl, "rwc.vetbook", msg, t_ns))
                            }
                            _ => None,
                        };
                        if let Some(v) = maybe_val {
                            if let Ok(encoded) = serde_json::to_vec(&v) {
                                cache.insert(ch_id, encoded);
                                cache.get(&ch_id).map(Vec::as_slice)
                            } else {
                                None
                            }
                        } else {
                            None
                        }
                    }
                };
                if let Some(bytes) = payload {
                    let frame = encode_foxglove_message_data(sub_id, t_ns, bytes);
                    match client.ws.send(Message::Binary(frame.into())) {
                        Ok(()) => sent += 1,
                        Err(tungstenite::Error::Io(ref e))
                            if e.kind() == io::ErrorKind::WouldBlock => {}
                        Err(_) => {
                            alive = false;
                            break;
                        }
                    }
                }
            }
            if alive {
                keep.push(client);
            }
        }
        self.clients = keep;
        sent
    }
}

/// Offline verification report returned by [`run_sim_mcap_check`] (`rwc-pilot --sim-mcap-check`).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SimMcapCheckReport {
    pub mode: String,
    pub success: bool,
    pub rwcrec_to_mcap: McapValidationSummary,
    pub full_5ch_mcap: McapValidationSummary,
    pub corruption_rejected: bool,
    pub foxglove_ws_subprotocol: String,
    pub foxglove_ws_readonly_caps_empty: bool,
    pub foxglove_ws_advertised_channels: usize,
    pub foxglove_ws_readonly_publish_rejected: bool,
    pub foxglove_ws_joint_states_received: usize,
    pub foxglove_ws_guard_scan_received: usize,
    pub foxglove_ws_urdf_joints_matched: bool,
    pub detail: String,
}

/// Run the full offline MCAP v0 + read-only `foxglove.sdk.v1` loopback self-check:
/// 1. Record deterministic pick+E-STOP `.rwcrec` -> convert via `rwcrec_to_mcap` -> validate CRCs.
/// 2. Export full 5-channel `.mcap` (with real `SimCameraSource` JPEG) -> validate all 5 channels
///    and prove 1-byte corruption is rejected.
/// 3. Spin up real `127.0.0.1:0` `FoxgloveWsServer`, connect with `foxglove.sdk.v1`, verify
///    `serverInfo` (`capabilities: []`) + `advertise` (`5` channels), verify read-only rejection
///    of client publish, subscribe to `/joint_states` + `/guard/scan`, and decode live binary
///    `0x01` frames matching exact URDF joint names and 16-bin ToF scan.
pub fn run_sim_mcap_check(hz: u32) -> Result<SimMcapCheckReport, FoxgloveWsError> {
    let hz = hz.clamp(50, 1000);
    let dt = 1.0 / f64::from(hz);
    let work_dir = std::env::temp_dir().join(format!(
        "rwc-sim-mcap-check-{}-{}",
        std::process::id(),
        Instant::now().elapsed().as_nanos()
    ));
    let _ = fs::remove_dir_all(&work_dir);
    fs::create_dir_all(&work_dir)?;

    let res = run_sim_mcap_check_inner(&work_dir, hz, dt);
    let _ = fs::remove_dir_all(&work_dir);
    res
}

fn run_sim_mcap_check_inner(
    work_dir: &std::path::Path,
    hz: u32,
    dt: f64,
) -> Result<SimMcapCheckReport, FoxgloveWsError> {
    // 1. Record .rwcrec -> convert to .mcap via rwcrec_to_mcap().
    let rec_path = work_dir.join("sim_pick.rwcrec");
    let rec_mcap_path = work_dir.join("sim_pick.mcap");
    let full_mcap_path = work_dir.join("sim_5ch.mcap");

    let mut ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        hz,
    );
    ctrl.connect()
        .map_err(|e| FoxgloveWsError::Codec(format!("sim connect: {e}")))?;
    let hdr = RwcRecHeader::from_snapshot(&ctrl.snapshot(), "sim_mcap_check");
    let mut rec = BinaryRecorder::create(&rec_path, &hdr).map_err(McapError::from)?;
    let _ = ctrl.handle_command(ControlCommand::Arm);
    rec.write_snapshot(
        0,
        &ctrl.snapshot(),
        Some(ControlCommand::Arm),
        Some("arm".to_owned()),
    )
    .map_err(McapError::from)?;
    let _ = ctrl.handle_command(ControlCommand::MoveArmPose {
        side: Side::Right,
        pose: "ready".to_owned(),
        speed_deg_s: 45.0,
    });
    for tick in 1..=35u64 {
        let _ = ctrl.step_once(dt);
        if tick == 30 {
            let stop_cmd = ControlCommand::StopAll {
                reason: "sim_mcap_check_estop".to_owned(),
            };
            let _ = ctrl.handle_command(stop_cmd.clone());
            rec.write_snapshot(
                tick,
                &ctrl.snapshot(),
                Some(stop_cmd),
                Some("estop".to_owned()),
            )
            .map_err(McapError::from)?;
        } else {
            rec.write_snapshot(tick, &ctrl.snapshot(), None, None)
                .map_err(McapError::from)?;
        }
    }
    let (_w, _cnt) = rec.finish().map_err(McapError::from)?;
    let rwcrec_exp = rwcrec_to_mcap(&rec_path, &rec_mcap_path)?;

    // 2. Full 5-channel .mcap export with real SimCameraSource JPEG + 1-byte corruption rejection.
    let mut cam = SimCameraSource::new();
    let sample_frame = cam
        .capture(&ctrl.snapshot())
        .map_err(|e| FoxgloveWsError::Codec(format!("sim camera: {e}")))?;
    let full_exp = export_sim_mcap(&full_mcap_path, hz, Some(&sample_frame.jpeg))?;

    let mut tampered = fs::read(&full_mcap_path)?;
    if tampered.len() > 160 {
        tampered[150] ^= 0xFF;
    }
    let corruption_rejected = validate_mcap_bytes(&tampered).is_err();

    // 3. Live 127.0.0.1:0 `foxglove.sdk.v1` WebSocket loopback verification.
    let mut server = FoxgloveWsServer::bind("127.0.0.1:0", true)?;
    let addr = server.local_addr();
    let stop = Arc::new(AtomicBool::new(false));
    let stop_srv = Arc::clone(&stop);
    let snap_for_srv = ctrl.snapshot();
    let jpeg_for_srv = sample_frame.jpeg;

    let srv_handle = thread::spawn(move || {
        let deadline = Instant::now() + Duration::from_secs(5);
        let mut tick_n = 0u64;
        while !stop_srv.load(Ordering::Relaxed) && Instant::now() < deadline {
            server.poll();
            let mut s = snap_for_srv.clone();
            s.t_us = tick_n * 50_000;
            tick_n += 1;
            let _ = server.broadcast_snapshot(&s, Some(&jpeg_for_srv), None);
            thread::sleep(Duration::from_millis(15));
        }
    });

    thread::sleep(Duration::from_millis(15));

    let ws_url = format!("ws://{addr}");
    let mut req = ws_url
        .as_str()
        .into_client_request()
        .map_err(|e| FoxgloveWsError::Protocol(e.to_string()))?;
    let subproto_hdr = HeaderValue::from_str(FOXGLOVE_SUBPROTOCOL)
        .map_err(|e| FoxgloveWsError::Protocol(e.to_string()))?;
    req.headers_mut()
        .insert("Sec-WebSocket-Protocol", subproto_hdr);

    let tcp = TcpStream::connect_timeout(&addr, Duration::from_secs(2))?;
    tcp.set_read_timeout(Some(Duration::from_secs(2)))?;
    tcp.set_write_timeout(Some(Duration::from_secs(2)))?;
    let (mut client_ws, resp) = tungstenite::client(req, tcp)
        .map_err(|e| FoxgloveWsError::Protocol(format!("WS handshake failed: {e}")))?;

    let foxglove_ws_subprotocol = resp
        .headers()
        .get("sec-websocket-protocol")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("")
        .to_owned();

    // Read serverInfo + advertise.
    let mut foxglove_ws_readonly_caps_empty = false;
    let mut foxglove_ws_advertised_channels = 0usize;
    for _ in 0..2 {
        let msg = client_ws
            .read()
            .map_err(|e| FoxgloveWsError::Protocol(format!("read handshake msg: {e}")))?;
        if let Message::Text(txt) = msg {
            if let Ok(val) = serde_json::from_str::<Value>(txt.as_str()) {
                match val.get("op").and_then(Value::as_str) {
                    Some("serverInfo") => {
                        foxglove_ws_readonly_caps_empty = val
                            .get("capabilities")
                            .and_then(Value::as_array)
                            .is_some_and(Vec::is_empty);
                    }
                    Some("advertise") => {
                        foxglove_ws_advertised_channels = val
                            .get("channels")
                            .and_then(Value::as_array)
                            .map_or(0, Vec::len);
                    }
                    _ => {}
                }
            }
        }
    }

    // Attempt prohibited client publish -> must receive read-only status warning!
    let bad_pub = json!({"op": "advertise", "channels": []});
    let bad_pub_txt =
        serde_json::to_string(&bad_pub).map_err(|e| FoxgloveWsError::Codec(e.to_string()))?;
    client_ws
        .send(Message::Text(bad_pub_txt.into()))
        .map_err(|e| FoxgloveWsError::Protocol(e.to_string()))?;

    // Subscribe to /joint_states (id=10 -> ch=1) and /guard/scan (id=11 -> ch=4).
    let sub_msg = json!({
        "op": "subscribe",
        "subscriptions": [
            { "id": 10, "channelId": foxglove_channel::JOINT_STATES },
            { "id": 11, "channelId": foxglove_channel::GUARD_SCAN }
        ]
    });
    let sub_txt =
        serde_json::to_string(&sub_msg).map_err(|e| FoxgloveWsError::Codec(e.to_string()))?;
    client_ws
        .send(Message::Text(sub_txt.into()))
        .map_err(|e| FoxgloveWsError::Protocol(e.to_string()))?;

    let mut foxglove_ws_readonly_publish_rejected = false;
    let mut foxglove_ws_joint_states_received = 0usize;
    let mut foxglove_ws_guard_scan_received = 0usize;
    let mut foxglove_ws_urdf_joints_matched = false;

    let read_deadline = Instant::now() + Duration::from_secs(3);
    while Instant::now() < read_deadline
        && (!foxglove_ws_readonly_publish_rejected
            || foxglove_ws_joint_states_received < 2
            || foxglove_ws_guard_scan_received < 2)
    {
        let msg = match client_ws.read() {
            Ok(m) => m,
            Err(_) => break,
        };
        match msg {
            Message::Text(txt) => {
                if let Ok(val) = serde_json::from_str::<Value>(txt.as_str()) {
                    if val.get("op").and_then(Value::as_str) == Some("status")
                        && val
                            .get("message")
                            .and_then(Value::as_str)
                            .is_some_and(|m| m.contains("read-only"))
                    {
                        foxglove_ws_readonly_publish_rejected = true;
                    }
                }
            }
            Message::Binary(bin) => {
                if let Ok((sub_id, _ts_ns, payload)) = decode_foxglove_message_data(&bin) {
                    if let Ok(val) = serde_json::from_slice::<Value>(payload) {
                        if sub_id == 10 {
                            foxglove_ws_joint_states_received += 1;
                            if let Some(names) = val.get("name").and_then(Value::as_array) {
                                let matched = names.len() == MCAP_URDF_JOINT_NAMES.len()
                                    && names
                                        .iter()
                                        .zip(MCAP_URDF_JOINT_NAMES)
                                        .all(|(v, exp)| v.as_str() == Some(exp));
                                if matched {
                                    foxglove_ws_urdf_joints_matched = true;
                                }
                            }
                        } else if sub_id == 11
                            && val
                                .get("ranges")
                                .and_then(Value::as_array)
                                .is_some_and(|r| r.len() == 16)
                        {
                            foxglove_ws_guard_scan_received += 1;
                        }
                    }
                }
            }
            _ => {}
        }
    }

    let _ = client_ws.close(None);
    stop.store(true, Ordering::Relaxed);
    let _ = srv_handle.join();

    let success = rwcrec_exp.validation.valid
        && full_exp.validation.valid
        && full_exp.validation.channel_message_counts.len() == 5
        && full_exp.validation.monotonic_timestamps
        && corruption_rejected
        && foxglove_ws_subprotocol == FOXGLOVE_SUBPROTOCOL
        && foxglove_ws_readonly_caps_empty
        && foxglove_ws_advertised_channels == 5
        && foxglove_ws_readonly_publish_rejected
        && foxglove_ws_joint_states_received >= 2
        && foxglove_ws_guard_scan_received >= 2
        && foxglove_ws_urdf_joints_matched;

    let detail = if success {
        format!(
            "MCAP v0 + Foxglove WS PASS: rwcrec->mcap ({} B, {} msgs) + 5ch MCAP ({} B, 5/5 channels, CRC verified & corruption rejected) + foxglove.sdk.v1 read-only WS (5 channels advertised, 12 URDF joints & 16-bin scan streamed)",
            rwcrec_exp.validation.file_bytes,
            rwcrec_exp.validation.message_count,
            full_exp.validation.file_bytes,
        )
    } else {
        "one or more MCAP / Foxglove WS loopback checks failed".to_owned()
    };

    Ok(SimMcapCheckReport {
        mode: "host-simulation MCAP v0 export + read-only foxglove.sdk.v1 WS loopback (zero physical hardware)".to_owned(),
        success,
        rwcrec_to_mcap: rwcrec_exp.validation,
        full_5ch_mcap: full_exp.validation,
        corruption_rejected,
        foxglove_ws_subprotocol,
        foxglove_ws_readonly_caps_empty,
        foxglove_ws_advertised_channels,
        foxglove_ws_readonly_publish_rejected,
        foxglove_ws_joint_states_received,
        foxglove_ws_guard_scan_received,
        foxglove_ws_urdf_joints_matched,
        detail,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use rwc_core::DEFAULT_HZ;

    #[test]
    fn foxglove_message_data_frame_roundtrips_and_rejects_bad_opcode() {
        let payload = br#"{"hello":"rwc"}"#;
        let frame = encode_foxglove_message_data(42, 1_234_567_890, payload);
        assert_eq!(frame.len(), 13 + payload.len());
        let (sid, ts, body) = decode_foxglove_message_data(&frame).unwrap();
        assert_eq!(sid, 42);
        assert_eq!(ts, 1_234_567_890);
        assert_eq!(body, payload);

        let mut bad = frame;
        bad[0] = 0x02;
        assert!(decode_foxglove_message_data(&bad).is_err());
        assert!(decode_foxglove_message_data(&[0x01, 0, 0]).is_err());
    }

    #[test]
    fn sim_mcap_check_verifies_rwcrec_to_mcap_5ch_crc_and_readonly_foxglove_ws() {
        let rep = run_sim_mcap_check(DEFAULT_HZ).unwrap();
        assert!(rep.success, "sim mcap check failed: {rep:?}");
        assert!(rep.rwcrec_to_mcap.valid);
        assert_eq!(rep.full_5ch_mcap.channel_message_counts.len(), 5);
        assert!(rep.corruption_rejected);
        assert_eq!(rep.foxglove_ws_subprotocol, FOXGLOVE_SUBPROTOCOL);
        assert!(rep.foxglove_ws_readonly_caps_empty);
        assert_eq!(rep.foxglove_ws_advertised_channels, 5);
        assert!(rep.foxglove_ws_readonly_publish_rejected);
        assert!(rep.foxglove_ws_joint_states_received >= 2);
        assert!(rep.foxglove_ws_guard_scan_received >= 2);
        assert!(rep.foxglove_ws_urdf_joints_matched);
    }
}
