//! `OpenAiTerraBackend`: `gpt-6.1-terra` pure-Rust TLS (`ureq` + `rustls` + `webpki-roots`)
//! HTTPS client, JSON request builder, and response parser.
//!
//! Strictly gated behind `--allow-paid-api` AND `OPENAI_API_KEY`. Zero OpenSSL or native-tls
//! dependencies; zero network calls are executed in tests or default launch.

use std::io::Read;
use std::time::Duration;

use rwc_core::BrainKind;
use serde_json::{json, Value};

use crate::b64;
use crate::backend::{
    compact_state_summary, BrainAction, BrainBackend, BrainError, BrainObservation, JsonPoster,
    PaidApiGate, ToolCall, ToolSpec,
};
use crate::gate::{FrameDiffConfig, FrameDiffGate};

pub const DEFAULT_TERRA_MODEL: &str = "gpt-6.1-terra";
pub const DEFAULT_TERRA_BASE_URL: &str = "https://api.openai.com/v1";
pub const DEFAULT_TERRA_ENDPOINT: &str = "https://api.openai.com/v1/chat/completions";
pub const OPENAI_API_KEY_ENV: &str = "OPENAI_API_KEY";
pub const DEFAULT_TERRA_CONNECT_TIMEOUT: Duration = Duration::from_secs(5);
pub const DEFAULT_TERRA_READ_TIMEOUT: Duration = Duration::from_secs(30);
const MAX_HTTP_RESPONSE_BYTES: usize = 2 * 1024 * 1024;

/// Pure-Rust HTTPS/HTTP JSON poster backed by `ureq` + `rustls` + `webpki-roots` (zero OpenSSL).
#[derive(Debug, Clone)]
pub struct UreqTlsPoster {
    pub connect_timeout: Duration,
    pub read_timeout: Duration,
}

impl Default for UreqTlsPoster {
    fn default() -> Self {
        Self {
            connect_timeout: DEFAULT_TERRA_CONNECT_TIMEOUT,
            read_timeout: DEFAULT_TERRA_READ_TIMEOUT,
        }
    }
}

impl UreqTlsPoster {
    pub fn new(connect_timeout: Duration, read_timeout: Duration) -> Self {
        Self {
            connect_timeout,
            read_timeout,
        }
    }

    /// Execute a JSON HTTP(S) `POST` with an optional bearer token. Never logs the token.
    pub fn post_json_with_token(
        &self,
        url: &str,
        bearer_token: Option<&str>,
        body: &Value,
    ) -> Result<Value, BrainError> {
        validate_http_url(url)?;
        let payload = serde_json::to_vec(body).map_err(|e| BrainError::Codec(e.to_string()))?;
        let agent = ureq::AgentBuilder::new()
            .timeout_connect(self.connect_timeout)
            .timeout_read(self.read_timeout)
            .timeout_write(self.read_timeout)
            .build();
        let mut req = agent
            .post(url)
            .set("Content-Type", "application/json")
            .set("Accept", "application/json");
        if let Some(tok) = bearer_token.filter(|t| !t.is_empty()) {
            req = req.set("Authorization", &format!("Bearer {tok}"));
        }
        let resp = match req.send_bytes(&payload) {
            Ok(r) => r,
            Err(ureq::Error::Status(code, _)) => {
                return Err(BrainError::Http(format!("HTTP status {code}")));
            }
            Err(ureq::Error::Transport(t)) => {
                return Err(BrainError::Http(format!(
                    "HTTP transport error ({:?}): {}",
                    t.kind(),
                    t.message().unwrap_or("request failed")
                )));
            }
        };
        let mut raw = Vec::new();
        resp.into_reader()
            .take((MAX_HTTP_RESPONSE_BYTES + 1) as u64)
            .read_to_end(&mut raw)
            .map_err(|e| BrainError::Http(format!("response read error: {e}")))?;
        if raw.len() > MAX_HTTP_RESPONSE_BYTES {
            return Err(BrainError::Http(format!(
                "response exceeds {MAX_HTTP_RESPONSE_BYTES} byte limit"
            )));
        }
        serde_json::from_slice(&raw).map_err(|e| BrainError::Codec(e.to_string()))
    }
}

impl JsonPoster for UreqTlsPoster {
    fn post_json(
        &mut self,
        url: &str,
        bearer_env: Option<&str>,
        body: &Value,
    ) -> Result<Value, BrainError> {
        let token = bearer_env.and_then(|k| std::env::var(k).ok());
        self.post_json_with_token(url, token.as_deref(), body)
    }
}

fn validate_http_url(url: &str) -> Result<(), BrainError> {
    if url
        .bytes()
        .any(|b| b == b'\r' || b == b'\n' || b == b'\0' || b.is_ascii_whitespace())
    {
        return Err(BrainError::Http(
            "URL must not contain CR, LF, NUL, or ASCII whitespace".to_owned(),
        ));
    }
    if !(url.starts_with("https://") || url.starts_with("http://")) {
        return Err(BrainError::Http(
            "URL scheme must be https:// or http://".to_owned(),
        ));
    }
    Ok(())
}

pub(crate) fn is_loopback_url(url: &str) -> bool {
    let rest = url
        .strip_prefix("https://")
        .or_else(|| url.strip_prefix("http://"))
        .or_else(|| url.strip_prefix("wss://"))
        .or_else(|| url.strip_prefix("ws://"))
        .unwrap_or("");
    let authority = rest.split('/').next().unwrap_or("");
    let host = if let Some(inner) = authority.strip_prefix('[') {
        inner.split(']').next().unwrap_or("")
    } else {
        authority.split(':').next().unwrap_or("")
    };
    matches!(host, "127.0.0.1" | "localhost" | "::1")
}

pub struct OpenAiTerraBackend {
    pub model: String,
    pub base_url: String,
    pub endpoint: String,
    pub connect_timeout: Duration,
    pub read_timeout: Duration,
    pub gate: PaidApiGate,
    pub frame_gate: FrameDiffGate,
    pub system_prompt: String,
}

impl OpenAiTerraBackend {
    pub fn new(allow_paid_api: bool) -> Self {
        Self {
            model: DEFAULT_TERRA_MODEL.to_owned(),
            base_url: DEFAULT_TERRA_BASE_URL.to_owned(),
            endpoint: DEFAULT_TERRA_ENDPOINT.to_owned(),
            connect_timeout: DEFAULT_TERRA_CONNECT_TIMEOUT,
            read_timeout: DEFAULT_TERRA_READ_TIMEOUT,
            gate: PaidApiGate::new(allow_paid_api, OPENAI_API_KEY_ENV),
            frame_gate: FrameDiffGate::new(FrameDiffConfig::default()),
            system_prompt: "You are a high-level planner for RealWorldClaw RWC-H1A (mm frame: +x right, +y forward, +z up). Output tool calls; call stop_all immediately if anything is unsafe. Local 200 Hz Rust loops enforce limits and smooth motion.".to_owned(),
        }
    }

    /// Override the API base URL (e.g. `http://127.0.0.1:PORT/v1` for offline loopback testing).
    pub fn with_base_url(mut self, base_url: impl Into<String>) -> Self {
        let base = base_url.into().trim_end_matches('/').to_owned();
        self.endpoint = format!("{base}/chat/completions");
        self.base_url = base;
        self
    }

    pub fn chat_url(&self) -> &str {
        &self.endpoint
    }

    /// Build request, enforce the paid-API gate, and submit through an injected [`JsonPoster`].
    pub fn plan_with_poster(
        &mut self,
        obs: &BrainObservation,
        tools: &[ToolSpec],
        env_present: bool,
        poster: &mut dyn JsonPoster,
    ) -> Result<BrainAction, BrainError> {
        self.gate.check_with_presence(env_present)?;
        let Some(req) = self.build_request_json(obs, tools)? else {
            return Ok(BrainAction {
                skipped_by_gate: true,
                ..BrainAction::default()
            });
        };
        let resp = poster.post_json(&self.endpoint, Some(OPENAI_API_KEY_ENV), &req)?;
        self.parse_response_json(&resp)
    }

    /// Execute a real pure-Rust HTTPS POST via `ureq` (`rustls` + `webpki-roots`).
    /// Strictly refuses any request unless BOTH `--allow-paid-api` and `OPENAI_API_KEY` are set.
    pub fn plan_live(
        &mut self,
        obs: &BrainObservation,
        tools: &[ToolSpec],
    ) -> Result<BrainAction, BrainError> {
        self.gate.check_env()?;
        let Some(req) = self.build_request_json(obs, tools)? else {
            return Ok(BrainAction {
                skipped_by_gate: true,
                ..BrainAction::default()
            });
        };
        let mut poster = UreqTlsPoster::new(self.connect_timeout, self.read_timeout);
        let resp = poster.post_json(&self.endpoint, Some(OPENAI_API_KEY_ENV), &req)?;
        self.parse_response_json(&resp)
    }

    /// Execute `UreqTlsPoster` against a loopback URL using an explicit test token (never mutates
    /// process env; rejects non-loopback endpoints to prevent accidental live cloud traffic).
    pub fn plan_loopback_with_token(
        &mut self,
        obs: &BrainObservation,
        tools: &[ToolSpec],
        token: Option<&str>,
    ) -> Result<BrainAction, BrainError> {
        self.gate
            .check_with_presence(token.is_some_and(|t| !t.is_empty()))?;
        if !is_loopback_url(&self.endpoint) {
            return Err(BrainError::RemoteHostBlocked(self.endpoint.clone()));
        }
        let Some(req) = self.build_request_json(obs, tools)? else {
            return Ok(BrainAction {
                skipped_by_gate: true,
                ..BrainAction::default()
            });
        };
        let poster = UreqTlsPoster::new(self.connect_timeout, self.read_timeout);
        let resp = poster.post_json_with_token(&self.endpoint, token, &req)?;
        self.parse_response_json(&resp)
    }

    /// Verify `--allow-paid-api` + `OPENAI_API_KEY` gate readiness for live pure-Rust TLS calls.
    pub fn verify_live_ready(&self) -> Result<(), BrainError> {
        self.gate.check_env()?;
        Ok(())
    }
}

pub fn openai_tool_list(tools: &[ToolSpec]) -> Vec<Value> {
    tools
        .iter()
        .map(|t| {
            json!({
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.input_schema
                }
            })
        })
        .collect()
}

pub fn parse_openai_response(response: &Value) -> Result<BrainAction, BrainError> {
    let mut action = BrainAction::default();
    if let Some(msg) = response
        .get("choices")
        .and_then(Value::as_array)
        .and_then(|c| c.first())
        .and_then(|c| c.get("message"))
    {
        if let Some(text) = msg.get("content").and_then(Value::as_str) {
            action.thought = text.to_owned();
        }
        if let Some(calls) = msg.get("tool_calls").and_then(Value::as_array) {
            for (idx, tc) in calls.iter().enumerate() {
                let id = tc
                    .get("id")
                    .and_then(Value::as_str)
                    .map_or_else(|| format!("tc-{idx}"), str::to_owned);
                let func = tc
                    .get("function")
                    .ok_or_else(|| BrainError::Codec("tool_call missing function".to_owned()))?;
                let name = func
                    .get("name")
                    .and_then(Value::as_str)
                    .ok_or_else(|| BrainError::Codec("tool_call missing function.name".to_owned()))?
                    .to_owned();
                let arguments = match func.get("arguments") {
                    Some(Value::String(s)) if !s.trim().is_empty() => serde_json::from_str(s)
                        .map_err(|e| {
                            BrainError::Codec(format!("invalid tool arguments JSON: {e}"))
                        })?,
                    Some(Value::Object(o)) => Value::Object(o.clone()),
                    _ => json!({}),
                };
                action.tool_calls.push(ToolCall {
                    id,
                    name,
                    arguments,
                });
            }
        }
        return Ok(action);
    }

    // Also accept Responses-API-style `output` array items.
    if let Some(output) = response.get("output").and_then(Value::as_array) {
        for (idx, item) in output.iter().enumerate() {
            match item.get("type").and_then(Value::as_str) {
                Some("message") => {
                    if let Some(parts) = item.get("content").and_then(Value::as_array) {
                        for p in parts {
                            if let Some(t) = p.get("text").and_then(Value::as_str) {
                                if !action.thought.is_empty() {
                                    action.thought.push('\n');
                                }
                                action.thought.push_str(t);
                            }
                        }
                    }
                }
                Some("function_call") => {
                    let id = item
                        .get("call_id")
                        .and_then(Value::as_str)
                        .map_or_else(|| format!("fc-{idx}"), str::to_owned);
                    let name = item
                        .get("name")
                        .and_then(Value::as_str)
                        .ok_or_else(|| BrainError::Codec("function_call missing name".to_owned()))?
                        .to_owned();
                    let arguments = match item.get("arguments") {
                        Some(Value::String(s)) if !s.trim().is_empty() => serde_json::from_str(s)
                            .map_err(|e| {
                            BrainError::Codec(format!("invalid arguments JSON: {e}"))
                        })?,
                        Some(Value::Object(o)) => Value::Object(o.clone()),
                        _ => json!({}),
                    };
                    action.tool_calls.push(ToolCall {
                        id,
                        name,
                        arguments,
                    });
                }
                _ => {}
            }
        }
        return Ok(action);
    }

    Err(BrainError::Codec(
        "response contains neither 'choices' nor 'output'".to_owned(),
    ))
}

impl BrainBackend for OpenAiTerraBackend {
    fn name(&self) -> &str {
        "openai-terra"
    }

    fn kind(&self) -> BrainKind {
        BrainKind::OpenAiTerra
    }

    fn is_paid(&self) -> bool {
        true
    }

    fn build_request_json(
        &mut self,
        obs: &BrainObservation,
        tools: &[ToolSpec],
    ) -> Result<Option<Value>, BrainError> {
        let mut user_parts = vec![json!({
            "type": "text",
            "text": format!("STATE: {}\nTASK: {}", compact_state_summary(&obs.snapshot), obs.instruction)
        })];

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
                let data_url = format!(
                    "data:{};base64,{}",
                    frame.mime_type,
                    b64::encode(&frame.encoded_bytes)
                );
                user_parts.push(json!({
                    "type": "image_url",
                    "image_url": {"url": data_url, "detail": "low"}
                }));
            }
        }

        Ok(Some(json!({
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_parts}
            ],
            "tools": openai_tool_list(tools),
            "tool_choice": "auto",
            "temperature": 0.0
        })))
    }

    fn parse_response_json(&self, response: &Value) -> Result<BrainAction, BrainError> {
        parse_openai_response(response)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::backend::FrameInput;
    use crate::camera::{is_valid_jpeg, FrameSource, SimCameraSource};
    use crate::mcp::{dynamic_tool_schemas, parse_tool_command};
    use rwc_core::{ControlCommand, Controller, SafetyLimits, SafetyStateName, SimTransport};
    use std::io::Write;
    use std::net::TcpListener;

    struct StubPoster {
        reply: Value,
        calls: usize,
    }
    impl JsonPoster for StubPoster {
        fn post_json(
            &mut self,
            _url: &str,
            _env: Option<&str>,
            _body: &Value,
        ) -> Result<Value, BrainError> {
            self.calls += 1;
            Ok(self.reply.clone())
        }
    }

    fn sample_obs(val: u8, t_ms: u64) -> BrainObservation {
        let mut c = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        c.connect().unwrap();
        BrainObservation {
            snapshot: c.snapshot(),
            instruction: "center the cup".to_owned(),
            frame: Some(FrameInput {
                width: 8,
                height: 8,
                channels: 1,
                mime_type: "image/jpeg".to_owned(),
                raw_pixels: vec![val; 64],
                encoded_bytes: vec![0xFF, 0xD8, 0xFF],
            }),
            t_ms,
        }
    }

    #[test]
    fn terra_gate_and_offline_codec() {
        let obs = sample_obs(40, 0);
        let tools = dynamic_tool_schemas(&obs.snapshot, false);
        let mut stub = StubPoster {
            reply: json!({
                "choices": [{
                    "message": {
                        "content": "tracking cup",
                        "tool_calls": [{
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": "track_target",
                                "arguments": "{\"u\":0.6,\"v\":0.4,\"w\":0.15,\"h\":0.2}"
                            }
                        }]
                    }
                }]
            }),
            calls: 0,
        };

        let mut locked = OpenAiTerraBackend::new(false);
        assert_eq!(
            locked
                .plan_with_poster(&obs, &tools, true, &mut stub)
                .unwrap_err(),
            BrainError::PaidApiDisabled(OPENAI_API_KEY_ENV)
        );
        assert_eq!(stub.calls, 0);

        let mut unlocked = OpenAiTerraBackend::new(true);
        assert_eq!(
            unlocked
                .plan_with_poster(&obs, &tools, false, &mut stub)
                .unwrap_err(),
            BrainError::MissingApiKey(OPENAI_API_KEY_ENV)
        );

        let act = unlocked
            .plan_with_poster(&obs, &tools, true, &mut stub)
            .unwrap();
        assert_eq!(stub.calls, 1);
        assert_eq!(act.tool_calls[0].name, "track_target");
        assert_eq!(act.tool_calls[0].arguments["u"], 0.6);

        // Static frame at t=500ms is dropped by FrameDiffGate without calling poster.
        let obs2 = sample_obs(40, 500);
        let act2 = unlocked
            .plan_with_poster(&obs2, &tools, true, &mut stub)
            .unwrap();
        assert!(act2.skipped_by_gate);
        assert_eq!(stub.calls, 1);

        // Responses-API output format also parses cleanly.
        let resp_api = json!({
            "output": [
                {"type": "function_call", "call_id": "fc_9", "name": "stop_all", "arguments": "{\"reason\":\"obstacle\"}"}
            ]
        });
        let act3 = unlocked.parse_response_json(&resp_api).unwrap();
        assert_eq!(act3.tool_calls[0].name, "stop_all");
    }

    #[test]
    fn terra_ureq_loopback_end_to_end_with_sim_camera_and_controller() {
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

        let obs = BrainObservation {
            snapshot: snap,
            instruction: "nudge right arm toward red_cube, grip, then stop".to_owned(),
            frame: Some(frame.to_frame_input()),
            t_ms: 0,
        };

        // Start a 100% local loopback HTTP/1.1 test server.
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let srv = std::thread::spawn(move || {
            let (mut sock, _) = listener.accept().unwrap();
            let mut req_buf = Vec::new();
            let mut tmp = [0u8; 4096];
            let (hdr_end, body_len) = loop {
                let n = sock.read(&mut tmp).unwrap();
                assert!(n > 0);
                req_buf.extend_from_slice(&tmp[..n]);
                if let Some(sep) = req_buf.windows(4).position(|w| w == b"\r\n\r\n") {
                    let hdr = String::from_utf8_lossy(&req_buf[..sep]);
                    let cl = hdr
                        .lines()
                        .find_map(|l| {
                            l.to_ascii_lowercase()
                                .strip_prefix("content-length:")
                                .and_then(|v| v.trim().parse::<usize>().ok())
                        })
                        .unwrap_or(0);
                    if req_buf.len() >= sep + 4 + cl {
                        break (sep, cl);
                    }
                }
            };
            let hdr_str = String::from_utf8_lossy(&req_buf[..hdr_end]);
            assert!(
                hdr_str.contains("POST /v1/chat/completions HTTP/1.1"),
                "unexpected request line: {hdr_str}"
            );
            assert!(
                hdr_str
                    .to_ascii_lowercase()
                    .contains("authorization: bearer loopback-test-token"),
                "missing bearer auth header"
            );
            let body_json: Value =
                serde_json::from_slice(&req_buf[hdr_end + 4..hdr_end + 4 + body_len]).unwrap();
            assert_eq!(body_json["model"], DEFAULT_TERRA_MODEL);
            assert_eq!(body_json["tools"].as_array().unwrap().len(), 14);
            let data_url = body_json["messages"][1]["content"][1]["image_url"]["url"]
                .as_str()
                .expect("JPEG image_url part");
            let b64_part = data_url
                .strip_prefix("data:image/jpeg;base64,")
                .expect("data URL prefix");
            let decoded_jpeg = b64::decode(b64_part).unwrap();
            assert!(is_valid_jpeg(&decoded_jpeg));

            let reply = json!({
                "choices": [{
                    "message": {
                        "content": "nudging, gripping, and stopping",
                        "tool_calls": [
                            {
                                "id": "tc_nudge",
                                "type": "function",
                                "function": {
                                    "name": "nudge_tcp",
                                    "arguments": "{\"side\":\"right\",\"dx_mm\":10,\"dy_mm\":20,\"dz_mm\":15}"
                                }
                            },
                            {
                                "id": "tc_grip",
                                "type": "function",
                                "function": {
                                    "name": "grip_until_force",
                                    "arguments": "{\"side\":\"right\",\"force_n\":6.0}"
                                }
                            },
                            {
                                "id": "tc_stop",
                                "type": "function",
                                "function": {
                                    "name": "stop_all",
                                    "arguments": "{\"reason\":\"loopback_verified\"}"
                                }
                            }
                        ]
                    }
                }]
            })
            .to_string();
            let resp = format!(
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                reply.len(),
                reply
            );
            sock.write_all(resp.as_bytes()).unwrap();
            let _ = sock.flush();
        });

        let base = format!("http://{addr}/v1");
        // Gate OFF refuses request without hitting loopback server.
        let mut gated = OpenAiTerraBackend::new(false).with_base_url(&base);
        assert_eq!(
            gated
                .plan_loopback_with_token(&obs, &tools, Some("loopback-test-token"))
                .unwrap_err(),
            BrainError::PaidApiDisabled(OPENAI_API_KEY_ENV)
        );
        // Remote endpoint refused by loopback helper.
        let mut remote = OpenAiTerraBackend::new(true);
        assert!(matches!(
            remote.plan_loopback_with_token(&obs, &tools, Some("loopback-test-token")),
            Err(BrainError::RemoteHostBlocked(_))
        ));

        // Gate ON + loopback token executes real ureq HTTP round-trip!
        let mut live = OpenAiTerraBackend::new(true).with_base_url(&base);
        let action = live
            .plan_loopback_with_token(&obs, &tools, Some("loopback-test-token"))
            .unwrap();
        srv.join().unwrap();
        assert_eq!(action.tool_calls.len(), 3);
        assert_eq!(action.tool_calls[0].name, "nudge_tcp");
        assert_eq!(action.tool_calls[1].name, "grip_until_force");
        assert_eq!(action.tool_calls[2].name, "stop_all");

        // Dispatch parsed tool calls into live rwc-core Controller!
        for tc in &action.tool_calls {
            let cmd = parse_tool_command(&tc.name, &tc.arguments).unwrap();
            let out = ctrl.handle_command(cmd);
            assert!(out.ok, "tool {} failed: {out:?}", tc.name);
        }
        assert_eq!(ctrl.snapshot().safety_state, SafetyStateName::EStopped);

        // Static frame at t=500ms is dropped by FrameDiffGate with zero HTTP request.
        let obs_static = BrainObservation { t_ms: 500, ..obs };
        let skipped = live
            .plan_loopback_with_token(&obs_static, &tools, Some("loopback-test-token"))
            .unwrap();
        assert!(skipped.skipped_by_gate);
    }
}
