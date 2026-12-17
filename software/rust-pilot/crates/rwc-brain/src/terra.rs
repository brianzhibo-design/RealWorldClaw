//! `OpenAiTerraBackend`: `gpt-6.1-terra` JSON request builder & response parser.
//!
//! Strictly gated behind `--allow-paid-api` AND `OPENAI_API_KEY`. Zero network calls are
//! executed in tests or default launch.

use rwc_core::BrainKind;
use serde_json::{json, Value};

use crate::b64;
use crate::backend::{
    compact_state_summary, BrainAction, BrainBackend, BrainError, BrainObservation, JsonPoster,
    PaidApiGate, ToolCall, ToolSpec,
};
use crate::gate::{FrameDiffConfig, FrameDiffGate};

pub const DEFAULT_TERRA_MODEL: &str = "gpt-6.1-terra";
pub const DEFAULT_TERRA_ENDPOINT: &str = "https://api.openai.com/v1/chat/completions";
pub const OPENAI_API_KEY_ENV: &str = "OPENAI_API_KEY";

pub struct OpenAiTerraBackend {
    pub model: String,
    pub endpoint: String,
    pub gate: PaidApiGate,
    pub frame_gate: FrameDiffGate,
    pub system_prompt: String,
}

impl OpenAiTerraBackend {
    pub fn new(allow_paid_api: bool) -> Self {
        Self {
            model: DEFAULT_TERRA_MODEL.to_owned(),
            endpoint: DEFAULT_TERRA_ENDPOINT.to_owned(),
            gate: PaidApiGate::new(allow_paid_api, OPENAI_API_KEY_ENV),
            frame_gate: FrameDiffGate::new(FrameDiffConfig::default()),
            system_prompt: "You are a high-level planner for RealWorldClaw RWC-H1A (mm frame: +x right, +y forward, +z up). Output tool calls; call stop_all immediately if anything is unsafe. Local 200 Hz Rust loops enforce limits and smooth motion.".to_owned(),
        }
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

    /// Live invocation entry point (always checks `--allow-paid-api` + `OPENAI_API_KEY` first).
    pub fn verify_live_ready(&self) -> Result<(), BrainError> {
        self.gate.check_env()?;
        Err(BrainError::TransportNotConfigured("OpenAiTerraBackend"))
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
    use crate::mcp::dynamic_tool_schemas;
    use rwc_core::{Controller, SafetyLimits, SimTransport};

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
}
