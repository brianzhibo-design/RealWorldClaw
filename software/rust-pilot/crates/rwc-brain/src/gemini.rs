//! `GeminiLiveBackend`: bidirectional Gemini Live API WebSocket JSON message codec.
//!
//! Strictly gated behind `--allow-paid-api` AND `GEMINI_API_KEY`. Zero network calls are
//! executed in tests or default launch.

use rwc_core::BrainKind;
use serde_json::{json, Value};

use crate::b64;
use crate::backend::{
    compact_state_summary, BrainAction, BrainBackend, BrainError, BrainObservation, PaidApiGate,
    ToolCall, ToolSpec,
};
use crate::gate::{FrameDiffConfig, FrameDiffGate};

pub const DEFAULT_GEMINI_MODEL: &str = "models/gemini-2.5-flash-live";
pub const GEMINI_API_KEY_ENV: &str = "GEMINI_API_KEY";

#[derive(Debug, Clone, PartialEq)]
pub enum GeminiServerEvent {
    SetupComplete,
    ToolCalls(Vec<ToolCall>),
    ToolCallCancellation(Vec<String>),
    ModelText(String),
    TurnComplete,
    Unknown,
}

pub struct GeminiLiveBackend {
    pub model: String,
    pub gate: PaidApiGate,
    pub frame_gate: FrameDiffGate,
    pub system_instruction: String,
}

impl GeminiLiveBackend {
    pub fn new(allow_paid_api: bool) -> Self {
        Self {
            model: DEFAULT_GEMINI_MODEL.to_owned(),
            gate: PaidApiGate::new(allow_paid_api, GEMINI_API_KEY_ENV),
            frame_gate: FrameDiffGate::new(FrameDiffConfig::default()),
            system_instruction: "You are a real-time robot planner for RealWorldClaw RWC-H1A (mm frame). Issue tool calls; call stop_all immediately on any hazard.".to_owned(),
        }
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

    /// Enforce `--allow-paid-api` + `GEMINI_API_KEY` before opening a live session.
    pub fn verify_live_ready(&self) -> Result<(), BrainError> {
        self.gate.check_env()?;
        Err(BrainError::TransportNotConfigured("GeminiLiveBackend"))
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
    use crate::mcp::dynamic_tool_schemas;
    use rwc_core::{Controller, SafetyLimits, SimTransport};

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
}
