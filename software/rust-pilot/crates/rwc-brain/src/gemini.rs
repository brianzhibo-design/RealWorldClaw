//! `GeminiLiveBackend`: bidirectional Gemini Live API WebSocket client & JSON codec
//! backed by pure-Rust `tungstenite` + `rustls` + `webpki-roots` (zero OpenSSL).
//!
//! Strictly gated behind `--allow-paid-api` AND `GEMINI_API_KEY`. Zero network calls are
//! executed in tests or default launch.

use std::net::{TcpStream, ToSocketAddrs};
use std::time::Duration;

use rwc_core::BrainKind;
use serde_json::{json, Value};
use tungstenite::client::IntoClientRequest;
use tungstenite::http::HeaderValue;
use tungstenite::stream::MaybeTlsStream;
use tungstenite::{Message, WebSocket};

use crate::b64;
use crate::backend::{
    compact_state_summary, BrainAction, BrainBackend, BrainError, BrainObservation, PaidApiGate,
    ToolCall, ToolSpec,
};
use crate::gate::{FrameDiffConfig, FrameDiffGate};
use crate::terra::is_loopback_url;

pub const DEFAULT_GEMINI_MODEL: &str = "models/gemini-2.5-flash-live";
pub const DEFAULT_GEMINI_WS_URL: &str = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent";
pub const GEMINI_API_KEY_ENV: &str = "GEMINI_API_KEY";
pub const DEFAULT_GEMINI_CONNECT_TIMEOUT: Duration = Duration::from_secs(5);
pub const DEFAULT_GEMINI_IO_TIMEOUT: Duration = Duration::from_secs(30);

#[derive(Debug, Clone, PartialEq)]
pub enum GeminiServerEvent {
    SetupComplete,
    ToolCalls(Vec<ToolCall>),
    ToolCallCancellation(Vec<String>),
    ModelText(String),
    TurnComplete,
    Unknown,
}

/// Active bidirectional WebSocket session to Gemini Live (or a local loopback server).
pub struct GeminiLiveSession {
    socket: WebSocket<MaybeTlsStream<TcpStream>>,
}

impl GeminiLiveSession {
    fn connect(
        ws_url: &str,
        api_key: Option<&str>,
        connect_timeout: Duration,
        io_timeout: Duration,
    ) -> Result<Self, BrainError> {
        let (host, port) = parse_ws_host_port(ws_url)?;
        let connect_addr = if host.contains(':') {
            format!("[{host}]:{port}")
        } else {
            format!("{host}:{port}")
        };
        let addrs: Vec<_> = connect_addr
            .to_socket_addrs()
            .map_err(|e| BrainError::Http(format!("WS resolve error: {e}")))?
            .collect();
        if addrs.is_empty() {
            return Err(BrainError::Http(
                "no socket addresses resolved for WS URL".to_owned(),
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
            BrainError::Http(format!(
                "WS TCP connect failed: {}",
                last_err
                    .map(|e| e.to_string())
                    .unwrap_or_else(|| "unreachable".to_owned())
            ))
        })?;
        stream
            .set_read_timeout(Some(io_timeout))
            .map_err(|e| BrainError::Http(format!("WS read timeout: {e}")))?;
        stream
            .set_write_timeout(Some(io_timeout))
            .map_err(|e| BrainError::Http(format!("WS write timeout: {e}")))?;

        let mut req = ws_url
            .into_client_request()
            .map_err(|e| BrainError::Http(format!("invalid WS request: {e}")))?;
        if let Some(key) = api_key.filter(|k| !k.is_empty()) {
            let val = HeaderValue::from_str(key)
                .map_err(|_| BrainError::Http("invalid API key header characters".to_owned()))?;
            req.headers_mut().insert("x-goog-api-key", val);
        }
        let (socket, _resp) = tungstenite::client_tls(req, stream)
            .map_err(|e| BrainError::Http(format!("WS TLS handshake failed: {e}")))?;
        Ok(Self { socket })
    }

    pub fn send_json(&mut self, msg: &Value) -> Result<(), BrainError> {
        let text = serde_json::to_string(msg).map_err(|e| BrainError::Codec(e.to_string()))?;
        self.socket
            .send(Message::Text(text.into()))
            .map_err(|e| BrainError::Http(format!("WS send error: {e}")))
    }

    /// Receive the next JSON message from the server and decode it into [`GeminiServerEvent`].
    pub fn recv_event(&mut self) -> Result<GeminiServerEvent, BrainError> {
        loop {
            let msg = self
                .socket
                .read()
                .map_err(|e| BrainError::Http(format!("WS read error: {e}")))?;
            match msg {
                Message::Text(txt) => {
                    let val: Value = serde_json::from_str(txt.as_str())
                        .map_err(|e| BrainError::Codec(format!("invalid WS JSON: {e}")))?;
                    return GeminiLiveBackend::parse_server_event(&val);
                }
                Message::Binary(bin) => {
                    let val: Value = serde_json::from_slice(&bin)
                        .map_err(|e| BrainError::Codec(format!("invalid WS binary JSON: {e}")))?;
                    return GeminiLiveBackend::parse_server_event(&val);
                }
                Message::Ping(payload) => {
                    let _ = self.socket.send(Message::Pong(payload));
                }
                Message::Pong(_) | Message::Frame(_) => {}
                Message::Close(_) => {
                    return Err(BrainError::Http("WS closed by peer".to_owned()));
                }
            }
        }
    }

    /// Send initial `setup` frame (model + system instruction + tool declarations) and await reply.
    pub fn send_setup(
        &mut self,
        backend: &GeminiLiveBackend,
        tools: &[ToolSpec],
    ) -> Result<GeminiServerEvent, BrainError> {
        let setup = backend.build_setup_message(tools);
        self.send_json(&setup)?;
        self.recv_event()
    }

    /// Evaluate `FrameDiffGate`; if open, send `realtimeInput` (base64 JPEG) + `clientContent`.
    /// Returns `Ok(true)` if sent, or `Ok(false)` if dropped as static by `FrameDiffGate`.
    pub fn send_observation(
        &mut self,
        backend: &mut GeminiLiveBackend,
        obs: &BrainObservation,
        tools: &[ToolSpec],
    ) -> Result<bool, BrainError> {
        let Some(bundle) = backend.build_request_json(obs, tools)? else {
            return Ok(false);
        };
        if let Some(arr) = bundle.get("ws_messages").and_then(Value::as_array) {
            for msg in arr {
                self.send_json(msg)?;
            }
        }
        Ok(true)
    }

    /// Send a `toolResponse` message back to Gemini Live after executing a tool call locally.
    pub fn send_tool_response(
        &mut self,
        call_id: &str,
        name: &str,
        response: Value,
    ) -> Result<(), BrainError> {
        let msg = GeminiLiveBackend::build_tool_response(call_id, name, response);
        self.send_json(&msg)
    }

    pub fn close(&mut self) {
        let _ = self.socket.close(None);
    }
}

fn parse_ws_host_port(url: &str) -> Result<(&str, u16), BrainError> {
    if url
        .bytes()
        .any(|b| b == b'\r' || b == b'\n' || b == b'\0' || b.is_ascii_whitespace())
    {
        return Err(BrainError::Http(
            "WS URL must not contain CR, LF, NUL, or ASCII whitespace".to_owned(),
        ));
    }
    let (default_port, rest) = if let Some(r) = url.strip_prefix("wss://") {
        (443u16, r)
    } else if let Some(r) = url.strip_prefix("ws://") {
        (80u16, r)
    } else {
        return Err(BrainError::Http(
            "WS URL scheme must be wss:// or ws://".to_owned(),
        ));
    };
    let authority = rest.split('/').next().unwrap_or("");
    let authority = authority.split('?').next().unwrap_or("");
    let (host, port) = if let Some(inner) = authority.strip_prefix('[') {
        let end = inner
            .find(']')
            .ok_or_else(|| BrainError::Http("malformed IPv6 host in WS URL".to_owned()))?;
        let host = &inner[..end];
        let tail = &inner[end + 1..];
        let port = if tail.is_empty() {
            default_port
        } else if let Some(p) = tail.strip_prefix(':') {
            p.parse::<u16>()
                .map_err(|_| BrainError::Http("invalid WS port".to_owned()))?
        } else {
            return Err(BrainError::Http("malformed IPv6 authority".to_owned()));
        };
        (host, port)
    } else {
        match authority.rsplit_once(':') {
            Some((h, p)) => (
                h,
                p.parse::<u16>()
                    .map_err(|_| BrainError::Http("invalid WS port".to_owned()))?,
            ),
            None => (authority, default_port),
        }
    };
    if host.is_empty() {
        return Err(BrainError::Http("empty host in WS URL".to_owned()));
    }
    Ok((host, port))
}

pub struct GeminiLiveBackend {
    pub model: String,
    pub ws_url: String,
    pub connect_timeout: Duration,
    pub io_timeout: Duration,
    pub gate: PaidApiGate,
    pub frame_gate: FrameDiffGate,
    pub system_instruction: String,
}

impl GeminiLiveBackend {
    pub fn new(allow_paid_api: bool) -> Self {
        Self {
            model: DEFAULT_GEMINI_MODEL.to_owned(),
            ws_url: DEFAULT_GEMINI_WS_URL.to_owned(),
            connect_timeout: DEFAULT_GEMINI_CONNECT_TIMEOUT,
            io_timeout: DEFAULT_GEMINI_IO_TIMEOUT,
            gate: PaidApiGate::new(allow_paid_api, GEMINI_API_KEY_ENV),
            frame_gate: FrameDiffGate::new(FrameDiffConfig::default()),
            system_instruction: "You are a real-time robot planner for RealWorldClaw RWC-H1A (mm frame). Issue tool calls; call stop_all immediately on any hazard.".to_owned(),
        }
    }

    /// Override the WebSocket endpoint (e.g. `ws://127.0.0.1:PORT` for offline loopback testing).
    pub fn with_ws_url(mut self, ws_url: impl Into<String>) -> Self {
        self.ws_url = ws_url.into();
        self
    }

    /// Open a live pure-Rust TLS WebSocket session (`rustls` + `webpki-roots`).
    /// Strictly refuses connection unless BOTH `--allow-paid-api` and `GEMINI_API_KEY` are set.
    pub fn connect_live(&self) -> Result<GeminiLiveSession, BrainError> {
        self.gate.check_env()?;
        let key = std::env::var(GEMINI_API_KEY_ENV)
            .map_err(|_| BrainError::MissingApiKey(GEMINI_API_KEY_ENV))?;
        GeminiLiveSession::connect(
            &self.ws_url,
            Some(&key),
            self.connect_timeout,
            self.io_timeout,
        )
    }

    /// Open a loopback WebSocket session with an explicit test token (never mutates process env;
    /// rejects non-loopback URLs to prevent accidental live cloud connections).
    pub fn connect_loopback_with_token(
        &self,
        token: Option<&str>,
    ) -> Result<GeminiLiveSession, BrainError> {
        self.gate
            .check_with_presence(token.is_some_and(|t| !t.is_empty()))?;
        if !is_loopback_url(&self.ws_url) {
            return Err(BrainError::RemoteHostBlocked(self.ws_url.clone()));
        }
        GeminiLiveSession::connect(&self.ws_url, token, self.connect_timeout, self.io_timeout)
    }

    /// Encode the initial bidirectional WebSocket `setup` frame JSON.
    pub fn build_setup_message(&self, tools: &[ToolSpec]) -> Value {
        let decls: Vec<Value> = tools
            .iter()
            .map(|t| {
                json!({
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.input_schema
                })
            })
            .collect();
        json!({
            "setup": {
                "model": self.model,
                "generationConfig": {"responseModalities": ["TEXT"]},
                "systemInstruction": {
                    "parts": [{"text": self.system_instruction}]
                },
                "tools": [{"functionDeclarations": decls}]
            }
        })
    }

    /// Encode a `realtimeInput` frame carrying an optional encoded video chunk.
    pub fn build_realtime_input(mime_type: &str, encoded_bytes: &[u8]) -> Value {
        json!({
            "realtimeInput": {
                "mediaChunks": [{
                    "mimeType": mime_type,
                    "data": b64::encode(encoded_bytes)
                }]
            }
        })
    }

    /// Encode a `clientContent` turn carrying state text and optional media.
    pub fn build_client_content(text: &str, end_of_turn: bool) -> Value {
        json!({
            "clientContent": {
                "turns": [{
                    "role": "user",
                    "parts": [{"text": text}]
                }],
                "turnComplete": end_of_turn
            }
        })
    }

    /// Encode a `toolResponse` frame returning function execution results to Gemini Live.
    pub fn build_tool_response(call_id: &str, name: &str, response: Value) -> Value {
        json!({
            "toolResponse": {
                "functionResponses": [{
                    "id": call_id,
                    "name": name,
                    "response": response
                }]
            }
        })
    }

    /// Parse an inbound Gemini Live WebSocket JSON message into [`GeminiServerEvent`].
    pub fn parse_server_event(msg: &Value) -> Result<GeminiServerEvent, BrainError> {
        if msg.get("setupComplete").is_some() {
            return Ok(GeminiServerEvent::SetupComplete);
        }
        if let Some(cancel) = msg
            .get("toolCallCancellation")
            .and_then(|v| v.get("ids"))
            .and_then(Value::as_array)
        {
            let ids = cancel
                .iter()
                .filter_map(Value::as_str)
                .map(str::to_owned)
                .collect();
            return Ok(GeminiServerEvent::ToolCallCancellation(ids));
        }
        if let Some(calls) = msg
            .get("toolCall")
            .and_then(|v| v.get("functionCalls"))
            .and_then(Value::as_array)
        {
            let mut out = Vec::with_capacity(calls.len());
            for (idx, fc) in calls.iter().enumerate() {
                let id = fc
                    .get("id")
                    .and_then(Value::as_str)
                    .map_or_else(|| format!("gfc-{idx}"), str::to_owned);
                let name = fc
                    .get("name")
                    .and_then(Value::as_str)
                    .ok_or_else(|| BrainError::Codec("functionCall missing name".to_owned()))?
                    .to_owned();
                let arguments = fc.get("args").cloned().unwrap_or_else(|| json!({}));
                out.push(ToolCall {
                    id,
                    name,
                    arguments,
                });
            }
            return Ok(GeminiServerEvent::ToolCalls(out));
        }
        if let Some(sc) = msg.get("serverContent") {
            if let Some(parts) = sc
                .get("modelTurn")
                .and_then(|m| m.get("parts"))
                .and_then(Value::as_array)
            {
                let mut text = String::new();
                for p in parts {
                    if let Some(t) = p.get("text").and_then(Value::as_str) {
                        text.push_str(t);
                    }
                }
                if !text.is_empty() {
                    return Ok(GeminiServerEvent::ModelText(text));
                }
            }
            if sc.get("turnComplete").and_then(Value::as_bool) == Some(true) {
                return Ok(GeminiServerEvent::TurnComplete);
            }
        }
        Ok(GeminiServerEvent::Unknown)
    }

    /// Enforce `--allow-paid-api` + `GEMINI_API_KEY` before opening a live pure-Rust TLS session.
    pub fn verify_live_ready(&self) -> Result<(), BrainError> {
        self.gate.check_env()?;
        Ok(())
    }
}

impl BrainBackend for GeminiLiveBackend {
    fn name(&self) -> &str {
        "gemini-live"
    }

    fn kind(&self) -> BrainKind {
        BrainKind::GeminiLive
    }

    fn is_paid(&self) -> bool {
        true
    }

    fn build_request_json(
        &mut self,
        obs: &BrainObservation,
        _tools: &[ToolSpec],
    ) -> Result<Option<Value>, BrainError> {
        let mut messages = Vec::new();
        if let Some(frame) = &obs.frame {
            if !frame.raw_pixels.is_empty() {
                let dec = self.frame_gate.evaluate(
                    &frame.raw_pixels,
                    frame.width,
                    frame.height,
                    frame.channels,
                    obs.t_ms,
                    false,
                );
                if !dec.should_send() {
                    return Ok(None);
                }
            }
            if !frame.encoded_bytes.is_empty() {
                messages.push(Self::build_realtime_input(
                    &frame.mime_type,
                    &frame.encoded_bytes,
                ));
            }
        }
        let text = format!(
            "STATE: {}\nTASK: {}",
            compact_state_summary(&obs.snapshot),
            obs.instruction
        );
        messages.push(Self::build_client_content(&text, true));
        Ok(Some(json!({"ws_messages": messages})))
    }

    fn parse_response_json(&self, response: &Value) -> Result<BrainAction, BrainError> {
        match Self::parse_server_event(response)? {
            GeminiServerEvent::ToolCalls(tool_calls) => Ok(BrainAction {
                tool_calls,
                ..BrainAction::default()
            }),
            GeminiServerEvent::ModelText(thought) => Ok(BrainAction {
                thought,
                ..BrainAction::default()
            }),
            _ => Ok(BrainAction::default()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::camera::{is_valid_jpeg, FrameSource, SimCameraSource};
    use crate::mcp::{dynamic_tool_schemas, parse_tool_command};
    use rwc_core::{ControlCommand, Controller, FaceExpr, SafetyLimits, SimTransport};
    use std::net::TcpListener;

    #[test]
    fn gemini_live_codec_and_gate() {
        let mut c = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        c.connect().unwrap();
        let tools = dynamic_tool_schemas(&c.snapshot(), false);

        let locked = GeminiLiveBackend::new(false);
        assert_eq!(
            locked.gate.check_with_presence(true).unwrap_err(),
            BrainError::PaidApiDisabled(GEMINI_API_KEY_ENV)
        );
        let unlocked = GeminiLiveBackend::new(true);
        assert_eq!(
            unlocked.gate.check_with_presence(false).unwrap_err(),
            BrainError::MissingApiKey(GEMINI_API_KEY_ENV)
        );
        assert!(unlocked.gate.check_with_presence(true).is_ok());

        let setup = unlocked.build_setup_message(&tools);
        assert_eq!(setup["setup"]["model"], DEFAULT_GEMINI_MODEL);
        assert!(!setup["setup"]["tools"][0]["functionDeclarations"]
            .as_array()
            .unwrap()
            .is_empty());

        let rt = GeminiLiveBackend::build_realtime_input("image/jpeg", b"abc");
        assert_eq!(rt["realtimeInput"]["mediaChunks"][0]["data"], "YWJj");

        let tr = GeminiLiveBackend::build_tool_response("g-1", "look_at", json!({"ok": true}));
        assert_eq!(tr["toolResponse"]["functionResponses"][0]["id"], "g-1");

        assert_eq!(
            GeminiLiveBackend::parse_server_event(&json!({"setupComplete": {}})).unwrap(),
            GeminiServerEvent::SetupComplete
        );
        let ev = GeminiLiveBackend::parse_server_event(&json!({
            "toolCall": {"functionCalls": [{"id": "g-2", "name": "set_face", "args": {"expression": "happy"}}]}
        }))
        .unwrap();
        assert!(matches!(ev, GeminiServerEvent::ToolCalls(ref v) if v[0].name == "set_face"));
        let cancel = GeminiLiveBackend::parse_server_event(&json!({
            "toolCallCancellation": {"ids": ["g-2"]}
        }))
        .unwrap();
        assert_eq!(
            cancel,
            GeminiServerEvent::ToolCallCancellation(vec!["g-2".to_owned()])
        );
    }

    #[test]
    fn gemini_tungstenite_loopback_full_session_roundtrip() {
        let mut ctrl = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        ctrl.connect().unwrap();
        assert!(ctrl.handle_command(ControlCommand::Arm).ok);
        let mut cam = SimCameraSource::new();
        let snap = ctrl.snapshot();
        let frame = cam.capture(&snap).unwrap();
        assert!(is_valid_jpeg(&frame.jpeg));
        let tools = dynamic_tool_schemas(&snap, false);

        // Local 127.0.0.1 tungstenite WebSocket server (100% offline).
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let srv = std::thread::spawn(move || {
            let (stream, _) = listener.accept().unwrap();
            let mut ws = tungstenite::accept(stream).unwrap();

            // 1. Expect setup message.
            let setup_msg: Value =
                serde_json::from_str(ws.read().unwrap().to_text().unwrap()).unwrap();
            assert_eq!(setup_msg["setup"]["model"], DEFAULT_GEMINI_MODEL);
            assert_eq!(
                setup_msg["setup"]["tools"][0]["functionDeclarations"]
                    .as_array()
                    .unwrap()
                    .len(),
                14
            );
            ws.send(Message::Text(r#"{"setupComplete":{}}"#.into()))
                .unwrap();

            // 2. Expect realtimeInput (JPEG) then clientContent.
            let rt_msg: Value =
                serde_json::from_str(ws.read().unwrap().to_text().unwrap()).unwrap();
            let b64_jpeg = rt_msg["realtimeInput"]["mediaChunks"][0]["data"]
                .as_str()
                .unwrap();
            let raw_jpeg = b64::decode(b64_jpeg).unwrap();
            assert!(is_valid_jpeg(&raw_jpeg));

            let cc_msg: Value =
                serde_json::from_str(ws.read().unwrap().to_text().unwrap()).unwrap();
            assert!(cc_msg["clientContent"]["turnComplete"].as_bool() == Some(true));

            // 3. Emit toolCall back to robot.
            let tool_call = json!({
                "toolCall": {
                    "functionCalls": [{
                        "id": "g_fc_1",
                        "name": "set_face",
                        "args": {"expression": "happy"}
                    }]
                }
            })
            .to_string();
            ws.send(Message::Text(tool_call.into())).unwrap();

            // 4. Expect toolResponse, then send turnComplete.
            let tr_msg: Value =
                serde_json::from_str(ws.read().unwrap().to_text().unwrap()).unwrap();
            assert_eq!(
                tr_msg["toolResponse"]["functionResponses"][0]["id"],
                "g_fc_1"
            );
            assert_eq!(
                tr_msg["toolResponse"]["functionResponses"][0]["response"]["ok"],
                true
            );
            ws.send(Message::Text(
                r#"{"serverContent":{"turnComplete":true}}"#.into(),
            ))
            .unwrap();
            let _ = ws.close(None);
        });

        let ws_url = format!("ws://{addr}/bidi");
        // Gate OFF refuses without connecting.
        let gated = GeminiLiveBackend::new(false).with_ws_url(&ws_url);
        assert!(matches!(
            gated.connect_loopback_with_token(Some("test-key")),
            Err(BrainError::PaidApiDisabled(GEMINI_API_KEY_ENV))
        ));
        // Remote URL refused by loopback helper.
        let remote = GeminiLiveBackend::new(true);
        assert!(matches!(
            remote.connect_loopback_with_token(Some("test-key")),
            Err(BrainError::RemoteHostBlocked(_))
        ));

        // Gate ON + loopback token runs full bidirectional session!
        let mut backend = GeminiLiveBackend::new(true).with_ws_url(&ws_url);
        let mut session = backend
            .connect_loopback_with_token(Some("test-key"))
            .unwrap();
        assert_eq!(
            session.send_setup(&backend, &tools).unwrap(),
            GeminiServerEvent::SetupComplete
        );
        let obs = BrainObservation {
            snapshot: snap,
            instruction: "smile at tabletop".to_owned(),
            frame: Some(frame.to_frame_input()),
            t_ms: 0,
        };
        assert!(session
            .send_observation(&mut backend, &obs, &tools)
            .unwrap());

        let ev = session.recv_event().unwrap();
        let GeminiServerEvent::ToolCalls(calls) = ev else {
            panic!("expected ToolCalls, got {ev:?}");
        };
        assert_eq!(calls.len(), 1);
        let cmd = parse_tool_command(&calls[0].name, &calls[0].arguments).unwrap();
        let outcome = ctrl.handle_command(cmd);
        assert!(outcome.ok);
        assert_eq!(ctrl.snapshot().head.face, FaceExpr::Happy);

        session
            .send_tool_response(
                &calls[0].id,
                &calls[0].name,
                serde_json::to_value(&outcome).unwrap(),
            )
            .unwrap();
        assert_eq!(
            session.recv_event().unwrap(),
            GeminiServerEvent::TurnComplete
        );
        session.close();
        srv.join().unwrap();
    }

    #[test]
    fn wss_tls_handshake_initializes_rustls_without_panic() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let srv = std::thread::spawn(move || {
            let (_stream, _) = listener.accept().unwrap();
            // Drop immediately so client TLS handshake fails cleanly without panic.
        });
        let backend = GeminiLiveBackend::new(true).with_ws_url(format!("wss://{addr}/bidi"));
        let err = backend
            .connect_loopback_with_token(Some("test-key"))
            .err()
            .expect("dropping server should fail TLS handshake cleanly");
        srv.join().unwrap();
        assert!(
            matches!(err, BrainError::Http(_)),
            "unexpected error: {err:?}"
        );
    }
}
