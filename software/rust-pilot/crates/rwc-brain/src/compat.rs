//! `OpenAiCompatBackend`: 100% local/offline OpenAI-compatible VLM client
//! (Ollama `http://127.0.0.1:11434/v1`, vLLM, llama.cpp).
//!
//! Uses a lean zero-dependency HTTP/1.1 client over `std::net::TcpStream` restricted to
//! loopback addresses (`127.0.0.1`, `localhost`, `[::1]`) unless `allow_remote = true`.

use std::io::{Read, Write};
use std::net::TcpStream;
use std::time::Duration;

use rwc_core::BrainKind;
use serde_json::{json, Value};

use crate::b64;
use crate::backend::{
    compact_state_summary, BrainAction, BrainBackend, BrainError, BrainObservation, ToolSpec,
};
use crate::gate::{FrameDiffConfig, FrameDiffGate};
use crate::terra::{openai_tool_list, parse_openai_response};

pub const DEFAULT_LOCAL_BASE_URL: &str = "http://127.0.0.1:11434/v1";
pub const DEFAULT_LOCAL_MODEL: &str = "qwen2.5vl:7b";

pub struct OpenAiCompatBackend {
    pub base_url: String,
    pub model: String,
    pub allow_remote: bool,
    pub timeout: Duration,
    pub frame_gate: FrameDiffGate,
}

impl OpenAiCompatBackend {
    pub fn new(base_url: impl Into<String>, model: impl Into<String>, allow_remote: bool) -> Self {
        Self {
            base_url: base_url.into().trim_end_matches('/').to_owned(),
            model: model.into(),
            allow_remote,
            timeout: Duration::from_secs(10),
            frame_gate: FrameDiffGate::new(FrameDiffConfig::default()),
        }
    }

    pub fn chat_url(&self) -> String {
        format!("{}/chat/completions", self.base_url)
    }

    /// Execute one planning call against a local OpenAI-compatible `http://` server.
    pub fn plan_local(
        &mut self,
        obs: &BrainObservation,
        tools: &[ToolSpec],
    ) -> Result<BrainAction, BrainError> {
        let Some(body) = self.build_request_json(obs, tools)? else {
            return Ok(BrainAction {
                skipped_by_gate: true,
                ..BrainAction::default()
            });
        };
        let url = self.chat_url();
        let resp = post_local_http_json(&url, &body, self.allow_remote, self.timeout)?;
        self.parse_response_json(&resp)
    }
}

impl BrainBackend for OpenAiCompatBackend {
    fn name(&self) -> &str {
        "openai-compat-local"
    }

    fn kind(&self) -> BrainKind {
        BrainKind::LocalVlm
    }

    fn is_paid(&self) -> bool {
        false
    }

    fn build_request_json(
        &mut self,
        obs: &BrainObservation,
        tools: &[ToolSpec],
    ) -> Result<Option<Value>, BrainError> {
        let mut parts = vec![json!({
            "type": "text",
            "text": format!("STATE: {}\nTASK: {}", compact_state_summary(&obs.snapshot), obs.instruction)
        })];
        if let Some(frame) = &obs.frame {
            if !frame.raw_pixels.is_empty()
                && !self
                    .frame_gate
                    .evaluate(
                        &frame.raw_pixels,
                        frame.width,
                        frame.height,
                        frame.channels,
                        obs.t_ms,
                        false,
                    )
                    .should_send()
            {
                return Ok(None);
            }
            if !frame.encoded_bytes.is_empty() {
                parts.push(json!({
                    "type": "image_url",
                    "image_url": {"url": format!("data:{};base64,{}", frame.mime_type, b64::encode(&frame.encoded_bytes))}
                }));
            }
        }
        Ok(Some(json!({
            "model": self.model,
            "stream": false,
            "messages": [{"role": "user", "content": parts}],
            "tools": openai_tool_list(tools)
        })))
    }

    fn parse_response_json(&self, response: &Value) -> Result<BrainAction, BrainError> {
        parse_openai_response(response)
    }
}

fn parse_http_url(url: &str) -> Result<(&str, u16, &str), BrainError> {
    let rest = url.strip_prefix("http://").ok_or_else(|| {
        BrainError::Http("only plain http:// is supported by local compat client".to_owned())
    })?;
    let (authority, path) = match rest.find('/') {
        Some(idx) => (&rest[..idx], &rest[idx..]),
        None => (rest, "/"),
    };
    if let Some(inner) = authority.strip_prefix('[') {
        let end = inner
            .find(']')
            .ok_or_else(|| BrainError::Http("malformed IPv6 host".to_owned()))?;
        let host = &inner[..end];
        let port = match inner[end + 1..].strip_prefix(':') {
            Some(p) => p
                .parse::<u16>()
                .map_err(|_| BrainError::Http("invalid port".to_owned()))?,
            None => 80,
        };
        Ok((host, port, path))
    } else {
        match authority.rsplit_once(':') {
            Some((h, p)) => Ok((
                h,
                p.parse::<u16>()
                    .map_err(|_| BrainError::Http("invalid port".to_owned()))?,
                path,
            )),
            None => Ok((authority, 80, path)),
        }
    }
}

fn is_loopback_host(host: &str) -> bool {
    matches!(host, "127.0.0.1" | "localhost" | "::1")
}

/// Minimal HTTP/1.1 `POST` JSON helper over `TcpStream` (supports `Connection: close` and chunked).
pub fn post_local_http_json(
    url: &str,
    body: &Value,
    allow_remote: bool,
    timeout: Duration,
) -> Result<Value, BrainError> {
    let (host, port, path) = parse_http_url(url)?;
    if !allow_remote && !is_loopback_host(host) {
        return Err(BrainError::RemoteHostBlocked(host.to_owned()));
    }
    let payload = serde_json::to_vec(body).map_err(|e| BrainError::Codec(e.to_string()))?;
    let connect_addr = if host == "::1" {
        format!("[::1]:{port}")
    } else {
        format!("{host}:{port}")
    };
    let mut stream =
        TcpStream::connect(&connect_addr).map_err(|e| BrainError::Http(e.to_string()))?;
    let _ = stream.set_read_timeout(Some(timeout));
    let _ = stream.set_write_timeout(Some(timeout));

    let header = format!(
        "POST {path} HTTP/1.1\r\nHost: {host}:{port}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
        payload.len()
    );
    let mut full_req = Vec::with_capacity(header.len() + payload.len());
    full_req.extend_from_slice(header.as_bytes());
    full_req.extend_from_slice(&payload);
    stream
        .write_all(&full_req)
        .and_then(|()| stream.flush())
        .map_err(|e| BrainError::Http(e.to_string()))?;

    let mut raw = Vec::new();
    let mut buf = [0u8; 4096];
    let max_resp = 1024 * 1024;
    loop {
        match stream.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => {
                if raw.len() + n > max_resp {
                    return Err(BrainError::Http("response exceeds 1 MiB limit".to_owned()));
                }
                raw.extend_from_slice(&buf[..n]);
            }
            Err(e) => return Err(BrainError::Http(e.to_string())),
        }
    }
    let sep = raw
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .ok_or_else(|| BrainError::Http("missing HTTP header terminator".to_owned()))?;
    let headers = String::from_utf8_lossy(&raw[..sep]);
    let status_line = headers.lines().next().unwrap_or("");
    let status_code: u16 = status_line
        .split_whitespace()
        .nth(1)
        .and_then(|s| s.parse().ok())
        .unwrap_or(0);
    if !(200..300).contains(&status_code) {
        return Err(BrainError::Http(format!("HTTP status {status_code}")));
    }
    let body_bytes = &raw[sep + 4..];
    let decoded = if headers
        .to_ascii_lowercase()
        .contains("transfer-encoding: chunked")
    {
        decode_chunked(body_bytes)?
    } else {
        body_bytes.to_vec()
    };
    serde_json::from_slice(&decoded).map_err(|e| BrainError::Codec(e.to_string()))
}

fn decode_chunked(mut data: &[u8]) -> Result<Vec<u8>, BrainError> {
    let mut out = Vec::new();
    loop {
        let pos = data
            .windows(2)
            .position(|w| w == b"\r\n")
            .ok_or_else(|| BrainError::Http("malformed chunked response".to_owned()))?;
        let size_str = std::str::from_utf8(&data[..pos])
            .map_err(|_| BrainError::Http("non-UTF8 chunk size".to_owned()))?
            .split(';')
            .next()
            .unwrap_or("")
            .trim();
        let size = usize::from_str_radix(size_str, 16)
            .map_err(|_| BrainError::Http("invalid hex chunk size".to_owned()))?;
        data = &data[pos + 2..];
        if size == 0 {
            break;
        }
        if data.len() < size + 2 {
            return Err(BrainError::Http("truncated chunk".to_owned()));
        }
        out.extend_from_slice(&data[..size]);
        data = &data[size + 2..];
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mcp::dynamic_tool_schemas;
    use rwc_core::{Controller, SafetyLimits, SimTransport};
    use std::net::TcpListener;

    #[test]
    fn compat_blocks_remote_and_roundtrips_loopback() {
        let mut c = Controller::new(
            Box::new(SimTransport::new_full_h1a()),
            SafetyLimits::default(),
            200,
        );
        c.connect().unwrap();
        let obs = BrainObservation {
            snapshot: c.snapshot(),
            instruction: "wave".to_owned(),
            frame: None,
            t_ms: 0,
        };
        let tools = dynamic_tool_schemas(&obs.snapshot, false);

        let mut remote = OpenAiCompatBackend::new("http://example.invalid:11434/v1", "m", false);
        assert_eq!(
            remote.plan_local(&obs, &tools).unwrap_err(),
            BrainError::RemoteHostBlocked("example.invalid".to_owned())
        );

        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let server = std::thread::spawn(move || {
            let (mut sock, _) = listener.accept().unwrap();
            let mut req_buf = Vec::new();
            let mut tmp = [0u8; 4096];
            loop {
                let n = sock.read(&mut tmp).unwrap();
                if n == 0 {
                    break;
                }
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
                        break;
                    }
                }
            }
            let body = r#"{"choices":[{"message":{"content":"waving","tool_calls":[{"id":"l1","type":"function","function":{"name":"move_arm","arguments":"{\"side\":\"right\",\"pose\":\"wave\"}"}}]}}]}"#;
            let resp = format!(
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                body.len(),
                body
            );
            sock.write_all(resp.as_bytes()).unwrap();
            let _ = sock.flush();
            let _ = sock.shutdown(std::net::Shutdown::Write);
        });

        let mut local =
            OpenAiCompatBackend::new(format!("http://{addr}/v1"), DEFAULT_LOCAL_MODEL, false);
        let act = local.plan_local(&obs, &tools).unwrap();
        server.join().unwrap();
        assert_eq!(act.tool_calls[0].name, "move_arm");
        assert_eq!(act.tool_calls[0].arguments["pose"], "wave");
    }
}
