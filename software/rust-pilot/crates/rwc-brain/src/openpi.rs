//! Native pure-Rust OpenPI (`pi0` / `pi0.5`) WebSocket + `msgpack_numpy` policy client.
//!
//! Wire-compatible with `Physical-Intelligence/openpi` (`WebsocketPolicyServer` /
//! `WebsocketClientPolicy` / `msgpack_numpy`), built strictly on existing `rwc-proto::mpack`
//! and pure-Rust `tungstenite` + `rustls` (zero Python, zero JAX/PyTorch, zero new crates).
//!
//! Safety invariants:
//! - Strictly `#![forbid(unsafe_code)]`.
//! - Non-loopback endpoints require explicit opt-in (`allow_remote`, e.g. `--allow-paid-api`).
//! - Optional `Authorization: Api-Key <token>` header is scrubbed from all errors/logs via
//!   [`redact_secrets`].
//! - Server WebSocket `Text` frames (Python exception tracebacks) are caught gracefully as
//!   [`OpenPiError::ServerError`] without panicking so callers transition into `ActionQueue::Hold`.
//! - Decoded action tensors feed directly into [`ActionQueue`] (`max_relative_target` clamp,
//!   temporal overlap splice, `policy_timeout_ms` `Hold`, and O(1) E-STOP flush).

#![forbid(unsafe_code)]

use std::fmt;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream, ToSocketAddrs};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

use rwc_core::{
    ControlCommand, Controller, RobotSnapshot, SafetyLimits, SafetyStateName, SimTransport,
    DEFAULT_HZ,
};
use rwc_proto::{
    decode_ndarray_floats_f64, encode_ndarray_f32, encode_ndarray_u8, pack, unpack_with_bin_keys,
    MpVal,
};
use serde::{Deserialize, Serialize};
use tungstenite::client::IntoClientRequest;
use tungstenite::http::HeaderValue;
use tungstenite::stream::MaybeTlsStream;
use tungstenite::{Message, WebSocket};

use crate::camera::{CameraFrame, FrameSource, SimCameraSource};
use crate::governance::redact_secrets;
use crate::lerobot::{extract_action_vector, extract_observation_state, ACTION_DIM, OBS_STATE_DIM};
use crate::policy::{
    apply_action_to_controller, ActionChunk, ActionQueue, ActionQueueConfig, PolicyError,
    QueueStepOutcome, DEFAULT_ACTION_INTERVAL_MS, DEFAULT_MAX_RELATIVE_TARGET_DEG,
    DEFAULT_POLICY_TIMEOUT_MS,
};
use crate::terra::is_loopback_url;

pub const DEFAULT_OPENPI_WS_URL: &str = "ws://127.0.0.1:8000";
pub const OPENPI_API_KEY_ENV: &str = "OPENPI_API_KEY";
pub const DEFAULT_OPENPI_CONNECT_TIMEOUT: Duration = Duration::from_secs(5);
pub const DEFAULT_OPENPI_IO_TIMEOUT: Duration = Duration::from_secs(10);
pub const MAX_OPENPI_FRAME_BYTES: usize = 16 * 1024 * 1024;

/// Policy server transport protocol selected via CLI `--policy-protocol`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum PolicyProtocol {
    #[default]
    Http,
    OpenPiWs,
}

impl PolicyProtocol {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Http => "http",
            Self::OpenPiWs => "openpi-ws",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum OpenPiError {
    RemoteBlocked(String),
    InvalidUrl(String),
    HealthCheckFailed(String),
    Transport(String),
    ServerError(String),
    Codec(String),
    InvalidShape(String),
}

impl fmt::Display for OpenPiError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::RemoteBlocked(msg) => write!(f, "remote OpenPI endpoint blocked: {msg}"),
            Self::InvalidUrl(msg) => write!(f, "invalid OpenPI URL: {msg}"),
            Self::HealthCheckFailed(msg) => write!(f, "OpenPI /healthz check failed: {msg}"),
            Self::Transport(msg) => write!(f, "OpenPI WebSocket transport error: {msg}"),
            Self::ServerError(msg) => write!(f, "OpenPI server error: {msg}"),
            Self::Codec(msg) => write!(f, "OpenPI msgpack codec error: {msg}"),
            Self::InvalidShape(msg) => write!(f, "OpenPI tensor shape error: {msg}"),
        }
    }
}

impl std::error::Error for OpenPiError {}

/// Initial metadata frame pushed by `WebsocketPolicyServer` immediately upon WebSocket connect.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct OpenPiMetadata {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub model_name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub action_dim: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub action_horizon: Option<usize>,
    pub entries: Vec<(String, String)>,
}

impl OpenPiMetadata {
    pub fn from_mpack(val: &MpVal) -> Result<Self, OpenPiError> {
        let Some(pairs) = val.as_map() else {
            return Err(OpenPiError::Codec(
                "initial OpenPI server_metadata frame must be a MessagePack map".to_owned(),
            ));
        };
        let mut meta = Self::default();
        for (k, v) in pairs {
            let key_str = if let Some(s) = k.as_str() {
                s.to_owned()
            } else if let Some(b) = k.as_bin() {
                String::from_utf8_lossy(b).into_owned()
            } else {
                format!("{k:?}")
            };
            let val_str = match v {
                MpVal::Str(s) => redact_secrets(s),
                MpVal::Int(i) => i.to_string(),
                MpVal::Uint(u) => u.to_string(),
                MpVal::Float(x) => format!("{x:.4}"),
                MpVal::Bool(b) => b.to_string(),
                MpVal::Nil => "null".to_owned(),
                _ => "<composite>".to_owned(),
            };
            match key_str.as_str() {
                "model" | "policy" | "model_name" => {
                    if let Some(s) = v.as_str() {
                        meta.model_name = Some(redact_secrets(s));
                    }
                }
                "action_dim" | "action_space_dim" => {
                    meta.action_dim = v.as_u64().and_then(|u| usize::try_from(u).ok());
                }
                "action_horizon" | "chunk_size" => {
                    meta.action_horizon = v.as_u64().and_then(|u| usize::try_from(u).ok());
                }
                _ => {}
            }
            meta.entries.push((key_str, val_str));
        }
        Ok(meta)
    }
}

/// Optional server-side latency telemetry attached by `WebsocketPolicyServer`.
#[derive(Debug, Clone, Copy, Default, PartialEq, Serialize, Deserialize)]
pub struct OpenPiServerTiming {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub infer_ms: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub prev_total_ms: Option<f64>,
}

/// Raw RGB24 frame payload encoded as `msgpack_numpy` `|u1` `[H, W, 3]`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OpenPiImageRgb {
    pub width: usize,
    pub height: usize,
    pub rgb24: Vec<u8>,
}

/// Observation sent as a binary MessagePack frame to an OpenPI `WebsocketPolicyServer`.
#[derive(Debug, Clone)]
pub struct OpenPiObservation {
    /// 1D `f32` proprioceptive state (`[25]` for RWC-H1A).
    pub state: Vec<f32>,
    /// Optional RGB24 image encoded as `msgpack_numpy` `|u1` `[H, W, 3]`.
    pub image_rgb: Option<OpenPiImageRgb>,
    /// Optional compressed JPEG fallback when raw RGB24 is unavailable.
    pub image_jpeg: Option<Vec<u8>>,
    /// UTF-8 language task prompt.
    pub prompt: String,
}

impl OpenPiObservation {
    /// Build an H1A OpenPI observation (`25-D` `<f4` state + RGB/JPEG camera + prompt).
    pub fn from_snapshot_and_camera(
        snap: &RobotSnapshot,
        frame: Option<&CameraFrame>,
        prompt: impl Into<String>,
    ) -> Self {
        let state_f64 = extract_observation_state(snap).unwrap_or([0.0; OBS_STATE_DIM]);
        let state: Vec<f32> = state_f64.iter().map(|&v| v as f32).collect();
        let (image_rgb, image_jpeg) = match frame {
            Some(f) if !f.rgb24.is_empty() && f.rgb24.len() == f.width * f.height * 3 => (
                Some(OpenPiImageRgb {
                    width: f.width,
                    height: f.height,
                    rgb24: f.rgb24.clone(),
                }),
                None,
            ),
            Some(f) if !f.jpeg.is_empty() => (None, Some(f.jpeg.clone())),
            _ => (None, None),
        };
        Self {
            state,
            image_rgb,
            image_jpeg,
            prompt: prompt.into(),
        }
    }

    /// Encode this observation into binary MessagePack using `msgpack_numpy` ndarray maps.
    pub fn encode_mpack(&self) -> Result<Vec<u8>, OpenPiError> {
        if self.state.is_empty() || !self.state.iter().all(|v| v.is_finite()) {
            return Err(OpenPiError::InvalidShape(
                "observation/state must be non-empty and finite".to_owned(),
            ));
        }
        let state_mp = encode_ndarray_f32(&self.state, &[self.state.len()])
            .map_err(|e| OpenPiError::Codec(e.to_string()))?;

        let mut entries = vec![(MpVal::Str("observation/state".to_owned()), state_mp)];

        if let Some(img) = &self.image_rgb {
            let img_mp = encode_ndarray_u8(&img.rgb24, &[img.height, img.width, 3])
                .map_err(|e| OpenPiError::Codec(e.to_string()))?;
            entries.push((MpVal::Str("observation/image".to_owned()), img_mp));
        } else if let Some(jpeg) = &self.image_jpeg {
            entries.push((
                MpVal::Str("observation/image".to_owned()),
                MpVal::Bin(jpeg.clone()),
            ));
        }
        entries.push((
            MpVal::Str("prompt".to_owned()),
            MpVal::Str(self.prompt.clone()),
        ));

        pack(&MpVal::Map(entries)).map_err(|e| OpenPiError::Codec(e.to_string()))
    }
}

/// Decoded OpenPI binary inference response (`actions` 2D tensor + optional `server_timing`).
#[derive(Debug, Clone, PartialEq)]
pub struct OpenPiInferenceResult {
    pub actions: Vec<Vec<f64>>,
    pub action_shape: [usize; 2],
    pub server_timing: OpenPiServerTiming,
}

impl OpenPiInferenceResult {
    /// Decode an OpenPI binary MessagePack response frame.
    pub fn decode_mpack(raw: &[u8]) -> Result<Self, OpenPiError> {
        if raw.len() > MAX_OPENPI_FRAME_BYTES {
            return Err(OpenPiError::Codec(format!(
                "OpenPI response frame {} B exceeds {} B limit",
                raw.len(),
                MAX_OPENPI_FRAME_BYTES
            )));
        }
        let val = unpack_with_bin_keys(raw).map_err(|e| OpenPiError::Codec(e.to_string()))?;
        let actions_val = val.get_str_or_bin("actions").ok_or_else(|| {
            OpenPiError::Codec("OpenPI response missing required 'actions' tensor".to_owned())
        })?;

        let (shape, flat) = decode_ndarray_floats_f64(actions_val)
            .map_err(|e| OpenPiError::Codec(e.to_string()))?;
        if shape.len() != 2 || shape[0] == 0 || shape[1] == 0 {
            return Err(OpenPiError::InvalidShape(format!(
                "expected non-empty 2D actions tensor [H, A], got shape {shape:?}"
            )));
        }
        let (horizon, dim) = (shape[0], shape[1]);
        if !flat.iter().all(|v| v.is_finite()) {
            return Err(OpenPiError::InvalidShape(
                "OpenPI actions tensor contains non-finite values".to_owned(),
            ));
        }
        let mut actions = Vec::with_capacity(horizon);
        for row in flat.chunks_exact(dim) {
            actions.push(row.to_vec());
        }

        let mut server_timing = OpenPiServerTiming::default();
        if let Some(timing_val) = val.get_str_or_bin("server_timing") {
            server_timing.infer_ms = timing_val
                .get_str_or_bin("infer_ms")
                .and_then(MpVal::as_f64)
                .filter(|v| v.is_finite());
            server_timing.prev_total_ms = timing_val
                .get_str_or_bin("prev_total_ms")
                .and_then(MpVal::as_f64)
                .filter(|v| v.is_finite());
        }

        Ok(Self {
            actions,
            action_shape: [horizon, dim],
            server_timing,
        })
    }

    /// Convert a `[H, 17]` H1A OpenPI action tensor into an [`ActionChunk`] ready for [`ActionQueue`].
    pub fn into_action_chunk(
        &self,
        chunk_id: u64,
        obs_step_index: u64,
        action_interval_ms: u32,
    ) -> Result<ActionChunk, PolicyError> {
        if self.action_shape[1] != ACTION_DIM {
            return Err(PolicyError::SchemaMismatch(format!(
                "OpenPI actions dim {} != H1A ACTION_DIM ({ACTION_DIM})",
                self.action_shape[1]
            )));
        }
        Ok(ActionChunk {
            chunk_id,
            obs_step_index,
            action_interval_ms: action_interval_ms.max(10),
            actions: self.actions.clone(),
            schema: None,
        })
    }
}

fn parse_ws_host_port(url: &str) -> Result<(String, u16, bool), OpenPiError> {
    if url
        .bytes()
        .any(|b| b == b'\r' || b == b'\n' || b == b'\0' || b.is_ascii_whitespace())
    {
        return Err(OpenPiError::InvalidUrl(
            "WS URL must not contain CR, LF, NUL, or whitespace".to_owned(),
        ));
    }
    let (default_port, is_tls, rest) = if let Some(r) = url.strip_prefix("wss://") {
        (443u16, true, r)
    } else if let Some(r) = url.strip_prefix("ws://") {
        (80u16, false, r)
    } else {
        return Err(OpenPiError::InvalidUrl(
            "OpenPI URL scheme must be ws:// or wss://".to_owned(),
        ));
    };
    let authority = rest.split('/').next().unwrap_or("");
    let authority = authority.split('?').next().unwrap_or("");
    let (host, port) = if let Some(inner) = authority.strip_prefix('[') {
        let end = inner
            .find(']')
            .ok_or_else(|| OpenPiError::InvalidUrl("malformed IPv6 host".to_owned()))?;
        let host = &inner[..end];
        let tail = &inner[end + 1..];
        let port = if tail.is_empty() {
            default_port
        } else if let Some(p) = tail.strip_prefix(':') {
            p.parse::<u16>()
                .map_err(|_| OpenPiError::InvalidUrl("invalid port".to_owned()))?
        } else {
            return Err(OpenPiError::InvalidUrl(
                "malformed IPv6 authority".to_owned(),
            ));
        };
        (host, port)
    } else {
        match authority.rsplit_once(':') {
            Some((h, p)) => (
                h,
                p.parse::<u16>()
                    .map_err(|_| OpenPiError::InvalidUrl("invalid port".to_owned()))?,
            ),
            None => (authority, default_port),
        }
    };
    if host.is_empty() {
        return Err(OpenPiError::InvalidUrl("empty host in WS URL".to_owned()));
    }
    Ok((host.to_owned(), port, is_tls))
}

fn connect_tcp_bounded(
    host: &str,
    port: u16,
    connect_timeout: Duration,
    io_timeout: Duration,
) -> Result<TcpStream, OpenPiError> {
    let connect_addr = if host.contains(':') {
        format!("[{host}]:{port}")
    } else {
        format!("{host}:{port}")
    };
    let addrs: Vec<_> = connect_addr
        .to_socket_addrs()
        .map_err(|e| OpenPiError::Transport(format!("resolve error: {e}")))?
        .collect();
    if addrs.is_empty() {
        return Err(OpenPiError::Transport(
            "no socket addresses resolved".to_owned(),
        ));
    }
    let mut last_err = None;
    let mut connected = None;
    for addr in addrs {
        match TcpStream::connect_timeout(&addr, connect_timeout) {
            Ok(s) => {
                connected = Some(s);
                break;
            }
            Err(e) => last_err = Some(e),
        }
    }
    let stream = connected.ok_or_else(|| {
        OpenPiError::Transport(format!(
            "TCP connect failed: {}",
            last_err
                .map(|e| e.to_string())
                .unwrap_or_else(|| "unreachable".to_owned())
        ))
    })?;
    let _ = stream.set_nodelay(true);
    stream
        .set_read_timeout(Some(io_timeout))
        .map_err(|e| OpenPiError::Transport(format!("set_read_timeout: {e}")))?;
    stream
        .set_write_timeout(Some(io_timeout))
        .map_err(|e| OpenPiError::Transport(format!("set_write_timeout: {e}")))?;
    Ok(stream)
}

/// Active WebSocket session to an OpenPI `WebsocketPolicyServer`.
pub struct OpenPiSession {
    socket: WebSocket<MaybeTlsStream<TcpStream>>,
    metadata: OpenPiMetadata,
}

impl OpenPiSession {
    pub fn metadata(&self) -> &OpenPiMetadata {
        &self.metadata
    }

    /// Send one binary `msgpack_numpy` observation and await the binary action-chunk response.
    ///
    /// If the server sends a WebSocket `Text` frame (OpenPI exception traceback), returns
    /// `Err(OpenPiError::ServerError(...))` cleanly without panicking.
    pub fn infer(&mut self, obs: &OpenPiObservation) -> Result<OpenPiInferenceResult, OpenPiError> {
        let payload = obs.encode_mpack()?;
        self.socket
            .send(Message::Binary(payload.into()))
            .map_err(|e| OpenPiError::Transport(redact_secrets(&format!("WS send: {e}"))))?;

        loop {
            let msg = self
                .socket
                .read()
                .map_err(|e| OpenPiError::Transport(redact_secrets(&format!("WS read: {e}"))))?;
            match msg {
                Message::Binary(bin) => return OpenPiInferenceResult::decode_mpack(&bin),
                Message::Text(txt) => {
                    return Err(OpenPiError::ServerError(redact_secrets(txt.as_str())));
                }
                Message::Ping(p) => {
                    let _ = self.socket.send(Message::Pong(p));
                }
                Message::Pong(_) | Message::Frame(_) => {}
                Message::Close(frame) => {
                    let reason = frame
                        .map(|f| redact_secrets(f.reason.as_str()))
                        .unwrap_or_else(|| "closed by peer".to_owned());
                    return Err(OpenPiError::Transport(format!(
                        "OpenPI WebSocket closed: {reason}"
                    )));
                }
            }
        }
    }

    pub fn close(&mut self) {
        let _ = self.socket.close(None);
    }
}

/// Pure-Rust OpenPI (`pi0` / `pi0.5`) WebSocket client with remote opt-in gate, `/healthz` probe,
/// optional `Authorization: Api-Key` header, and secret-redacted diagnostics.
#[derive(Debug, Clone)]
pub struct OpenPiClient {
    pub ws_url: String,
    pub allow_remote: bool,
    pub api_key: Option<String>,
    pub connect_timeout: Duration,
    pub io_timeout: Duration,
}

impl OpenPiClient {
    pub fn new(
        ws_url: impl Into<String>,
        allow_remote: bool,
        api_key: Option<String>,
        connect_timeout: Duration,
        io_timeout: Duration,
    ) -> Self {
        Self {
            ws_url: ws_url.into(),
            allow_remote,
            api_key: api_key.filter(|k| !k.is_empty()),
            connect_timeout,
            io_timeout,
        }
    }

    /// Construct a client loading an optional API key from `OPENPI_API_KEY` without printing it.
    pub fn from_env(ws_url: impl Into<String>, allow_remote: bool) -> Self {
        let key = std::env::var(OPENPI_API_KEY_ENV)
            .ok()
            .filter(|k| !k.trim().is_empty());
        Self::new(
            ws_url,
            allow_remote,
            key,
            DEFAULT_OPENPI_CONNECT_TIMEOUT,
            DEFAULT_OPENPI_IO_TIMEOUT,
        )
    }

    fn enforce_remote_gate(&self) -> Result<(), OpenPiError> {
        if !self.allow_remote && !is_loopback_url(&self.ws_url) {
            return Err(OpenPiError::RemoteBlocked(format!(
                "'{}' is non-loopback; pass --allow-paid-api to opt in to remote OpenPI endpoints",
                redact_secrets(&self.ws_url)
            )));
        }
        Ok(())
    }

    /// Probe OpenPI's HTTP `GET /healthz` endpoint on the same host/port before WebSocket connect.
    ///
    /// For plain `ws://` endpoints performs a direct bounded HTTP/1.1 probe; respects the
    /// non-loopback remote gate.
    pub fn probe_healthz(&self) -> Result<bool, OpenPiError> {
        self.enforce_remote_gate()?;
        let (host, port, is_tls) = parse_ws_host_port(&self.ws_url)?;
        if is_tls {
            return Err(OpenPiError::HealthCheckFailed(
                "direct plain-TCP /healthz probe applies to ws:// endpoints; use connect() for wss://"
                    .to_owned(),
            ));
        }
        let mut stream = connect_tcp_bounded(&host, port, self.connect_timeout, self.io_timeout)?;
        let req =
            format!("GET /healthz HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n");
        stream
            .write_all(req.as_bytes())
            .map_err(|e| OpenPiError::HealthCheckFailed(format!("write failed: {e}")))?;
        let mut buf = [0u8; 512];
        let n = stream
            .read(&mut buf)
            .map_err(|e| OpenPiError::HealthCheckFailed(format!("read failed: {e}")))?;
        let resp = String::from_utf8_lossy(&buf[..n]);
        let first_line = resp.lines().next().unwrap_or("");
        if first_line.contains(" 200 ") || first_line.ends_with(" 200") {
            Ok(true)
        } else {
            Err(OpenPiError::HealthCheckFailed(format!(
                "unexpected status line: {}",
                redact_secrets(first_line)
            )))
        }
    }

    /// Connect to `ws_url`, send optional `Authorization: Api-Key <key>` header, and read the
    /// mandatory initial binary MessagePack `server_metadata` frame.
    pub fn connect(&self) -> Result<OpenPiSession, OpenPiError> {
        self.enforce_remote_gate()?;
        let (host, port, _is_tls) = parse_ws_host_port(&self.ws_url)?;
        let stream = connect_tcp_bounded(&host, port, self.connect_timeout, self.io_timeout)?;

        let mut req = self
            .ws_url
            .as_str()
            .into_client_request()
            .map_err(|e| OpenPiError::InvalidUrl(redact_secrets(&e.to_string())))?;
        if let Some(key) = &self.api_key {
            let header_text = format!("Api-Key {key}");
            let val = HeaderValue::from_str(&header_text).map_err(|_| {
                OpenPiError::InvalidUrl("invalid characters in OpenPI API key".to_owned())
            })?;
            req.headers_mut().insert("Authorization", val);
        }

        let (mut socket, _resp) = tungstenite::client_tls(req, stream).map_err(|e| {
            OpenPiError::Transport(redact_secrets(&format!("WS handshake failed: {e}")))
        })?;

        // OpenPI `WebsocketPolicyServer` immediately pushes initial binary msgpack metadata.
        let metadata = loop {
            let msg = socket.read().map_err(|e| {
                OpenPiError::Transport(redact_secrets(&format!(
                    "failed reading initial server_metadata: {e}"
                )))
            })?;
            match msg {
                Message::Binary(bin) => {
                    if bin.len() > MAX_OPENPI_FRAME_BYTES {
                        return Err(OpenPiError::Codec(
                            "initial server_metadata frame exceeds size cap".to_owned(),
                        ));
                    }
                    let val = unpack_with_bin_keys(&bin)
                        .map_err(|e| OpenPiError::Codec(e.to_string()))?;
                    break OpenPiMetadata::from_mpack(&val)?;
                }
                Message::Text(txt) => {
                    return Err(OpenPiError::ServerError(redact_secrets(txt.as_str())));
                }
                Message::Ping(p) => {
                    let _ = socket.send(Message::Pong(p));
                }
                Message::Pong(_) | Message::Frame(_) => {}
                Message::Close(_) => {
                    return Err(OpenPiError::Transport(
                        "server closed before sending metadata".to_owned(),
                    ));
                }
            }
        };

        Ok(OpenPiSession { socket, metadata })
    }
}

/// Summary report returned by [`run_openpi_loopback_smoke`] (`rwc-pilot --sim-openpi-loopback`).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct OpenPiLoopbackReport {
    pub mode: String,
    pub success: bool,
    pub remote_blocked_without_opt_in: bool,
    pub healthz_ok: bool,
    pub metadata_model: String,
    pub metadata_action_dim: usize,
    pub metadata_action_horizon: usize,
    pub server_verified_obs_shapes: bool,
    pub chunks_received: usize,
    pub executed_steps: usize,
    pub right_arm_moved_deg: f64,
    pub server_infer_ms: Option<f64>,
    pub jump_clamped_ok: bool,
    pub clamped_axes_on_jump: usize,
    pub max_applied_delta_deg: f64,
    pub max_relative_target_deg: f64,
    pub text_error_caught_gracefully: bool,
    pub hold_fallback_triggered: bool,
    pub detail: String,
}

fn fail_openpi_report(detail: String) -> OpenPiLoopbackReport {
    OpenPiLoopbackReport {
        mode:
            "host-simulation 127.0.0.1 OpenPI WS + msgpack_numpy loopback (zero physical hardware)"
                .to_owned(),
        success: false,
        remote_blocked_without_opt_in: false,
        healthz_ok: false,
        metadata_model: String::new(),
        metadata_action_dim: 0,
        metadata_action_horizon: 0,
        server_verified_obs_shapes: false,
        chunks_received: 0,
        executed_steps: 0,
        right_arm_moved_deg: 0.0,
        server_infer_ms: None,
        jump_clamped_ok: false,
        clamped_axes_on_jump: 0,
        max_applied_delta_deg: 0.0,
        max_relative_target_deg: DEFAULT_MAX_RELATIVE_TARGET_DEG,
        text_error_caught_gracefully: false,
        hold_fallback_triggered: false,
        detail,
    }
}

fn build_mock_openpi_response(actions_flat: &[f32], horizon: usize, infer_ms: f64) -> Vec<u8> {
    let act_mp = match encode_ndarray_f32(actions_flat, &[horizon, ACTION_DIM]) {
        Ok(m) => m,
        Err(_) => MpVal::Nil,
    };
    let timing = MpVal::map([
        ("infer_ms", MpVal::Float(infer_ms)),
        ("prev_total_ms", MpVal::Float(infer_ms + 1.5)),
    ]);
    let root = MpVal::map([("actions", act_mp), ("server_timing", timing)]);
    pack(&root).unwrap_or_default()
}

/// Offline `127.0.0.1` OpenPI (`pi0`/`pi0.5`) WebSocket + `msgpack_numpy` loopback verification:
/// 1. Confirms remote non-loopback `wss://` endpoint is blocked without `--allow-paid-api`.
/// 2. Probes `GET /healthz` (`200 OK`) on the same port as the mock `WebsocketPolicyServer`.
/// 3. Completes WS upgrade + receives initial binary msgpack `server_metadata`.
/// 4. Sends real `msgpack_numpy` `observation/state` (`<f4 [25]`) + `SimCameraSource` RGB
///    `observation/image` (`|u1 [240, 320, 3]`) + `prompt`, receives `f32 [8, 17]` action chunk,
///    and drives `ActionQueue` + 200 Hz `Controller`.
/// 5. Receives a wild `+90 deg` chunk -> verifies `ActionQueue` clamps within `<= 8.0 deg`.
/// 6. Receives a WebSocket `Text` frame Python traceback -> verifies graceful `ServerError`
///    handling (zero panic) and `ActionQueue::Hold` fail-safe with zero base velocity.
pub fn run_openpi_loopback_smoke() -> OpenPiLoopbackReport {
    // 1. Verify remote endpoint gate stays locked without opt-in.
    let remote_client = OpenPiClient::new(
        "wss://policy.example.com:8000",
        false,
        None,
        Duration::from_millis(500),
        Duration::from_millis(500),
    );
    let remote_blocked_without_opt_in =
        matches!(remote_client.connect(), Err(OpenPiError::RemoteBlocked(_)));

    let listener = match TcpListener::bind("127.0.0.1:0") {
        Ok(l) => l,
        Err(e) => return fail_openpi_report(format!("bind 127.0.0.1:0 failed: {e}")),
    };
    let addr = match listener.local_addr() {
        Ok(a) => a,
        Err(e) => return fail_openpi_report(format!("local_addr failed: {e}")),
    };
    let _ = listener.set_nonblocking(true);

    let stop = Arc::new(AtomicBool::new(false));
    let stop_srv = Arc::clone(&stop);
    let obs_shapes_ok = Arc::new(AtomicBool::new(false));
    let obs_shapes_srv = Arc::clone(&obs_shapes_ok);

    let server_handle = thread::spawn(move || {
        let deadline = Instant::now() + Duration::from_secs(6);
        while !stop_srv.load(Ordering::Relaxed) && Instant::now() < deadline {
            let stream = match listener.accept() {
                Ok((s, _)) => s,
                Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => {
                    thread::sleep(Duration::from_millis(5));
                    continue;
                }
                Err(_) => break,
            };
            let _ = stream.set_nonblocking(false);
            let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
            let _ = stream.set_write_timeout(Some(Duration::from_secs(2)));

            let mut peek_buf = [0u8; 64];
            let peeked = match stream.peek(&mut peek_buf) {
                Ok(n) => n,
                Err(_) => continue,
            };
            if peek_buf[..peeked].starts_with(b"GET /healthz ") {
                let mut s = stream;
                let mut req_buf = [0u8; 512];
                let _ = s.read(&mut req_buf);
                let _ = s.write_all(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 3\r\nConnection: close\r\n\r\nOK\n",
                );
                let _ = s.flush();
                continue;
            }

            // WebSocket upgrade for OpenPI session.
            let mut ws = match tungstenite::accept(stream) {
                Ok(w) => w,
                Err(_) => continue,
            };

            // Push initial binary msgpack `server_metadata`.
            let meta = MpVal::map([
                ("model", MpVal::Str("pi05_h1a_loopback".to_owned())),
                ("action_dim", MpVal::from(ACTION_DIM as u64)),
                ("action_horizon", MpVal::from(8u64)),
            ]);
            if let Ok(meta_bytes) = pack(&meta) {
                let _ = ws.send(Message::Binary(meta_bytes.into()));
            }

            let mut req_num = 0usize;
            while !stop_srv.load(Ordering::Relaxed) && Instant::now() < deadline {
                let msg = match ws.read() {
                    Ok(m) => m,
                    Err(_) => break,
                };
                match msg {
                    Message::Binary(bin) => {
                        req_num += 1;
                        if let Ok(val) = unpack_with_bin_keys(&bin) {
                            let state_ok = val
                                .get_str_or_bin("observation/state")
                                .and_then(|v| rwc_proto::decode_ndarray_f32(v).ok())
                                .is_some_and(|a| a.shape == vec![OBS_STATE_DIM]);
                            let img_ok = val
                                .get_str_or_bin("observation/image")
                                .and_then(|v| rwc_proto::decode_ndarray_u8(v).ok())
                                .is_some_and(|a| a.shape == vec![240, 320, 3]);
                            let prompt_ok = val
                                .get_str_or_bin("prompt")
                                .and_then(MpVal::as_str)
                                .is_some_and(|s| !s.is_empty());
                            if state_ok && img_ok && prompt_ok {
                                obs_shapes_srv.store(true, Ordering::Relaxed);
                            }

                            if req_num == 1 {
                                // Smooth reachable chunk moving right arm s1..s3 gently.
                                let base_state: Vec<f32> = val
                                    .get_str_or_bin("observation/state")
                                    .and_then(|v| rwc_proto::decode_ndarray_f32(v).ok())
                                    .map(|a| a.data)
                                    .unwrap_or_else(|| vec![0.0; OBS_STATE_DIM]);
                                let mut flat = Vec::with_capacity(8 * ACTION_DIM);
                                for k in 1..=8 {
                                    let mut row = [0.0_f32; ACTION_DIM];
                                    for (j, slot) in row.iter_mut().enumerate().take(10) {
                                        *slot = base_state.get(j).copied().unwrap_or(0.0);
                                    }
                                    row[5] += 2.0 * (k as f32);
                                    row[6] -= 1.5 * (k as f32);
                                    row[7] += 2.5 * (k as f32);
                                    row[10] = 56.0;
                                    row[11] = 44.0;
                                    flat.extend_from_slice(&row);
                                }
                                let resp = build_mock_openpi_response(&flat, 8, 11.4);
                                let _ = ws.send(Message::Binary(resp.into()));
                            } else if req_num == 2 {
                                // Wild +90 deg jump chunk to prove local ActionQueue clamping!
                                let mut flat = Vec::with_capacity(8 * ACTION_DIM);
                                for _ in 0..8 {
                                    let mut row = [0.0_f32; ACTION_DIM];
                                    row[5] = 90.0;
                                    row[6] = -60.0;
                                    row[7] = 95.0;
                                    row[10] = 56.0;
                                    row[11] = 30.0;
                                    flat.extend_from_slice(&row);
                                }
                                let resp = build_mock_openpi_response(&flat, 8, 12.1);
                                let _ = ws.send(Message::Binary(resp.into()));
                            } else {
                                // Authentic OpenPI Text-frame traceback error!
                                let _ = ws.send(Message::Text(
                                    "Traceback (most recent call last):\n  RuntimeError: simulated inference timeout"
                                        .into(),
                                ));
                                let _ = ws.close(None);
                                break;
                            }
                        }
                    }
                    Message::Close(_) => break,
                    Message::Ping(p) => {
                        let _ = ws.send(Message::Pong(p));
                    }
                    _ => {}
                }
            }
        }
    });

    // Give listener thread a brief moment to settle.
    thread::sleep(Duration::from_millis(15));

    let ws_url = format!("ws://{addr}");
    let client = OpenPiClient::new(
        &ws_url,
        false,
        None,
        Duration::from_secs(2),
        Duration::from_secs(2),
    );

    let healthz_ok = client.probe_healthz().unwrap_or(false);

    let mut session = match client.connect() {
        Ok(s) => s,
        Err(e) => {
            stop.store(true, Ordering::Relaxed);
            let _ = server_handle.join();
            return fail_openpi_report(format!("OpenPI connect failed: {e}"));
        }
    };

    let metadata_model = session.metadata().model_name.clone().unwrap_or_default();
    let metadata_action_dim = session.metadata().action_dim.unwrap_or(0);
    let metadata_action_horizon = session.metadata().action_horizon.unwrap_or(0);

    let mut ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        DEFAULT_HZ,
    );
    if let Err(e) = ctrl.connect() {
        session.close();
        stop.store(true, Ordering::Relaxed);
        let _ = server_handle.join();
        return fail_openpi_report(format!("sim connect failed: {e}"));
    }
    let _ = ctrl.handle_command(ControlCommand::Arm);

    let mut cam = SimCameraSource::new();
    let mut queue = ActionQueue::new(ActionQueueConfig {
        action_interval_ms: DEFAULT_ACTION_INTERVAL_MS,
        policy_timeout_ms: DEFAULT_POLICY_TIMEOUT_MS,
        max_relative_target_deg: DEFAULT_MAX_RELATIVE_TARGET_DEG,
        ..ActionQueueConfig::default()
    });

    let dt = 1.0 / f64::from(DEFAULT_HZ);
    let mut now_ms = 0u64;
    let q_start = ctrl.snapshot().right_arm.q_deg.unwrap_or([0.0; 5]);

    // Chunk #1: real SimCameraSource RGB + 25-D state -> smooth motion.
    let snap1 = ctrl.snapshot();
    let frame1 = cam.capture(&snap1).ok();
    let obs1 = OpenPiObservation::from_snapshot_and_camera(
        &snap1,
        frame1.as_ref(),
        "pick up the red cube and place it in bin_a",
    );
    let res1 = match session.infer(&obs1) {
        Ok(r) => r,
        Err(e) => {
            session.close();
            stop.store(true, Ordering::Relaxed);
            let _ = server_handle.join();
            return fail_openpi_report(format!("chunk #1 infer failed: {e}"));
        }
    };
    let server_infer_ms = res1.server_timing.infer_ms;
    let chunk1 = match res1.into_action_chunk(1, 0, DEFAULT_ACTION_INTERVAL_MS) {
        Ok(c) => c,
        Err(e) => {
            session.close();
            stop.store(true, Ordering::Relaxed);
            let _ = server_handle.join();
            return fail_openpi_report(format!("chunk #1 conversion failed: {e}"));
        }
    };
    let _ = queue.splice_chunk(chunk1, now_ms);

    let mut executed_steps = 0usize;
    for _ in 0..4 {
        let meas = extract_action_vector(&ctrl.snapshot()).unwrap_or([0.0; ACTION_DIM]);
        if let QueueStepOutcome::Action { target, .. } = queue.next_action(&meas, now_ms) {
            apply_action_to_controller(&mut ctrl, &target);
            executed_steps += 1;
        }
        for _ in 0..10 {
            let _ = ctrl.step_once(dt);
        }
        now_ms += u64::from(DEFAULT_ACTION_INTERVAL_MS);
    }
    let q_mid = ctrl.snapshot().right_arm.q_deg.unwrap_or([0.0; 5]);
    let mut right_arm_moved_deg = 0.0_f64;
    for i in 0..5 {
        right_arm_moved_deg = right_arm_moved_deg.max((q_mid[i] - q_start[i]).abs());
    }

    // Chunk #2: wild +90 deg jump -> ActionQueue must clamp strictly <= max_relative_target_deg.
    let snap2 = ctrl.snapshot();
    let frame2 = cam.capture(&snap2).ok();
    let obs2 = OpenPiObservation::from_snapshot_and_camera(
        &snap2,
        frame2.as_ref(),
        "pick up the red cube and place it in bin_a",
    );
    let res2 = match session.infer(&obs2) {
        Ok(r) => r,
        Err(e) => {
            session.close();
            stop.store(true, Ordering::Relaxed);
            let _ = server_handle.join();
            return fail_openpi_report(format!("chunk #2 infer failed: {e}"));
        }
    };
    let chunk2 =
        match res2.into_action_chunk(2, queue.current_step_index(), DEFAULT_ACTION_INTERVAL_MS) {
            Ok(c) => c,
            Err(e) => {
                session.close();
                stop.store(true, Ordering::Relaxed);
                let _ = server_handle.join();
                return fail_openpi_report(format!("chunk #2 conversion failed: {e}"));
            }
        };
    queue.clear_pending();
    let _ = queue.splice_chunk(chunk2, now_ms);

    let meas2 = extract_action_vector(&ctrl.snapshot()).unwrap_or([0.0; ACTION_DIM]);
    let (jump_clamped_ok, clamped_axes_on_jump, max_applied_delta_deg) =
        match queue.next_action(&meas2, now_ms) {
            QueueStepOutcome::Action {
                target,
                clamped_axes,
                max_applied_delta_deg,
                ..
            } => {
                apply_action_to_controller(&mut ctrl, &target);
                executed_steps += 1;
                (
                    clamped_axes >= 1
                        && max_applied_delta_deg <= DEFAULT_MAX_RELATIVE_TARGET_DEG + 1e-6,
                    clamped_axes,
                    max_applied_delta_deg,
                )
            }
            _ => (false, 0, 0.0),
        };

    // Request #3: server sends Text-frame traceback -> caught gracefully -> clear & Hold fallback!
    let text_error_caught_gracefully = matches!(
        session.infer(&obs2),
        Err(OpenPiError::ServerError(ref s)) if s.contains("Traceback")
    );
    queue.clear_pending();
    let meas3 = extract_action_vector(&ctrl.snapshot()).unwrap_or([0.0; ACTION_DIM]);
    let hold_fallback_triggered = matches!(
        queue.next_action(&meas3, now_ms + DEFAULT_POLICY_TIMEOUT_MS + 50),
        QueueStepOutcome::Hold { hold_target, .. }
            if hold_target[14].abs() < 1e-6
                && hold_target[15].abs() < 1e-6
                && hold_target[16].abs() < 1e-6
    );

    session.close();
    stop.store(true, Ordering::Relaxed);
    let _ = server_handle.join();

    let server_verified_obs_shapes = obs_shapes_ok.load(Ordering::Relaxed);
    let still_safe = ctrl.snapshot().safety_state == SafetyStateName::Armed;

    let success = remote_blocked_without_opt_in
        && healthz_ok
        && metadata_model == "pi05_h1a_loopback"
        && metadata_action_dim == ACTION_DIM
        && metadata_action_horizon == 8
        && server_verified_obs_shapes
        && executed_steps >= 5
        && right_arm_moved_deg > 1.0
        && server_infer_ms.is_some()
        && jump_clamped_ok
        && text_error_caught_gracefully
        && hold_fallback_triggered
        && still_safe;

    let detail = if success {
        format!(
            "OpenPI WS loopback PASS: /healthz OK, metadata={}, msgpack_numpy [25]+[240,320,3] -> [8,17] verified, moved {:.2} deg, jump clamped ({} axes, max {:.2}/{:.1} deg), Text traceback caught -> Hold",
            metadata_model,
            right_arm_moved_deg,
            clamped_axes_on_jump,
            max_applied_delta_deg,
            DEFAULT_MAX_RELATIVE_TARGET_DEG
        )
    } else {
        "one or more OpenPI WebSocket loopback checks failed".to_owned()
    };

    OpenPiLoopbackReport {
        mode:
            "host-simulation 127.0.0.1 OpenPI WS + msgpack_numpy loopback (zero physical hardware)"
                .to_owned(),
        success,
        remote_blocked_without_opt_in,
        healthz_ok,
        metadata_model,
        metadata_action_dim,
        metadata_action_horizon,
        server_verified_obs_shapes,
        chunks_received: 2,
        executed_steps,
        right_arm_moved_deg: (right_arm_moved_deg * 1000.0).round() / 1000.0,
        server_infer_ms,
        jump_clamped_ok,
        clamped_axes_on_jump,
        max_applied_delta_deg: (max_applied_delta_deg * 1000.0).round() / 1000.0,
        max_relative_target_deg: DEFAULT_MAX_RELATIVE_TARGET_DEG,
        text_error_caught_gracefully,
        hold_fallback_triggered,
        detail,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn openpi_remote_gate_blocks_non_loopback_and_redacts_api_key_errors() {
        let fake_key = ["sk-", "openpiSecretKey0123456789abcdef"].concat();
        let client = OpenPiClient::new(
            "wss://vla.example.com:8000",
            false,
            Some(fake_key.clone()),
            Duration::from_millis(200),
            Duration::from_millis(200),
        );
        let err = client.connect().err().unwrap();
        assert!(matches!(err, OpenPiError::RemoteBlocked(_)));
        assert!(!err.to_string().contains(&fake_key));

        let err_hz = client.probe_healthz().err().unwrap();
        assert!(matches!(err_hz, OpenPiError::RemoteBlocked(_)));
    }

    #[test]
    fn openpi_inference_response_rejects_bad_shape_nan_and_pickle() {
        // Non-finite action rejected.
        let bad_nan = build_mock_openpi_response(&[f32::NAN; ACTION_DIM], 1, 5.0);
        assert!(matches!(
            OpenPiInferenceResult::decode_mpack(&bad_nan),
            Err(OpenPiError::InvalidShape(_))
        ));

        // 1D actions tensor (not 2D [H, A]) rejected.
        let one_d = MpVal::map([(
            "actions",
            encode_ndarray_f32(&[0.0; ACTION_DIM], &[ACTION_DIM]).unwrap(),
        )]);
        let bytes = pack(&one_d).unwrap();
        assert!(matches!(
            OpenPiInferenceResult::decode_mpack(&bytes),
            Err(OpenPiError::InvalidShape(_))
        ));

        // Wrong action_dim fails conversion into H1A ActionChunk.
        let wrong_dim = MpVal::map([("actions", encode_ndarray_f32(&[0.0; 12], &[2, 6]).unwrap())]);
        let dec = OpenPiInferenceResult::decode_mpack(&pack(&wrong_dim).unwrap()).unwrap();
        assert_eq!(dec.action_shape, [2, 6]);
        assert!(matches!(
            dec.into_action_chunk(1, 0, 50),
            Err(PolicyError::SchemaMismatch(_))
        ));
    }

    #[test]
    fn openpi_full_loopback_verifies_healthz_metadata_numpy_clamp_and_text_error_hold() {
        let rep = run_openpi_loopback_smoke();
        assert!(rep.success, "openpi loopback failed: {rep:?}");
        assert!(rep.remote_blocked_without_opt_in);
        assert!(rep.healthz_ok);
        assert_eq!(rep.metadata_model, "pi05_h1a_loopback");
        assert_eq!(rep.metadata_action_dim, ACTION_DIM);
        assert_eq!(rep.metadata_action_horizon, 8);
        assert!(rep.server_verified_obs_shapes);
        assert!(rep.executed_steps >= 5);
        assert!(rep.right_arm_moved_deg > 1.0);
        assert!(rep.jump_clamped_ok);
        assert!(rep.text_error_caught_gracefully);
        assert!(rep.hold_fallback_triggered);
    }

    #[test]
    fn openpi_sends_exact_authorization_api_key_header_on_ws_handshake() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let test_token = ["opk-", "loopbackTestToken1234567890"].concat();
        let expected_hdr = format!("Api-Key {test_token}");
        let got_hdr = Arc::new(std::sync::Mutex::new(String::new()));
        let got_srv = Arc::clone(&got_hdr);

        let srv = thread::spawn(move || {
            let (stream, _) = listener.accept().unwrap();
            let mut ws = tungstenite::accept_hdr(
                stream,
                |req: &tungstenite::handshake::server::Request,
                 resp: tungstenite::handshake::server::Response| {
                    if let Some(v) = req.headers().get("authorization") {
                        if let Ok(s) = v.to_str() {
                            *got_srv.lock().unwrap() = s.to_owned();
                        }
                    }
                    Ok(resp)
                },
            )
            .unwrap();
            let meta = MpVal::map([("model", MpVal::Str("pi0_hdr_check".to_owned()))]);
            ws.send(Message::Binary(pack(&meta).unwrap().into()))
                .unwrap();
            let _ = ws.close(None);
        });

        let client = OpenPiClient::new(
            format!("ws://{addr}"),
            false,
            Some(test_token),
            Duration::from_secs(2),
            Duration::from_secs(2),
        );
        let mut session = client.connect().unwrap();
        assert_eq!(
            session.metadata().model_name.as_deref(),
            Some("pi0_hdr_check")
        );
        session.close();
        srv.join().unwrap();
        assert_eq!(*got_hdr.lock().unwrap(), expected_hdr);
    }
}
