//! Offline end-to-end loopback verification of the full dual-rate brain pipeline:
//! `SimCameraSource` (320×240 JPEG) -> `FrameDiffGate` -> `OpenAiTerraBackend` (ureq HTTP)
//! & `GeminiLiveBackend` (tungstenite WebSocket) on `127.0.0.1` -> `rwc-core` Controller.
//!
//! Zero external network calls and zero paid API spend.

use std::io::{Read, Write};
use std::net::TcpListener;
use std::thread;

use rwc_core::{ControlCommand, Controller, FaceExpr, RobotSnapshot, SafetyLimits, SimTransport};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tungstenite::Message;

use crate::b64;
use crate::backend::BrainObservation;
use crate::camera::{is_valid_jpeg, FrameSource, SimCameraSource};
use crate::gemini::{GeminiLiveBackend, GeminiServerEvent};
use crate::mcp::{dynamic_tool_schemas, parse_tool_command};
use crate::terra::OpenAiTerraBackend;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BrainLoopbackReport {
    pub mode: String,
    pub success: bool,
    pub jpeg_bytes: usize,
    pub jpeg_valid: bool,
    pub frame_gate_dropped_static: bool,
    pub terra_loopback_ok: bool,
    pub terra_tool_executed: String,
    pub gemini_loopback_ok: bool,
    pub gemini_tool_executed: String,
    pub right_tcp_moved_mm: f64,
    pub final_face: String,
    pub detail: String,
}

/// Run an offline end-to-end loopback check of `SimCameraSource`, `FrameDiffGate`,
/// `OpenAiTerraBackend` (`ureq`), `GeminiLiveBackend` (`tungstenite`), and `rwc-core`.
pub fn run_brain_loopback_smoke() -> BrainLoopbackReport {
    match run_inner() {
        Ok(rep) => rep,
        Err(detail) => BrainLoopbackReport {
            mode: "host-simulation / 127.0.0.1 loopback (zero outbound paid API calls)".to_owned(),
            success: false,
            jpeg_bytes: 0,
            jpeg_valid: false,
            frame_gate_dropped_static: false,
            terra_loopback_ok: false,
            terra_tool_executed: String::new(),
            gemini_loopback_ok: false,
            gemini_tool_executed: String::new(),
            right_tcp_moved_mm: 0.0,
            final_face: String::new(),
            detail,
        },
    }
}

fn right_tcp(snap: &RobotSnapshot) -> Result<[f64; 3], String> {
    snap.right_arm
        .tcp_mm
        .ok_or_else(|| "the right arm reports no current position".to_owned())
}

fn run_inner() -> Result<BrainLoopbackReport, String> {
    let mut ctrl = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        200,
    );
    ctrl.connect().map_err(|e| format!("sim connect: {e}"))?;
    let arm_out = ctrl.handle_command(ControlCommand::Arm);
    if !arm_out.ok {
        return Err(format!("arm failed: {}", arm_out.message));
    }

    let mut cam = SimCameraSource::new();
    let snap0 = ctrl.snapshot();
    let tcp_before = right_tcp(&snap0)?;
    let frame = cam
        .capture(&snap0)
        .map_err(|e| format!("camera capture: {e}"))?;
    let jpeg_valid = is_valid_jpeg(&frame.jpeg);
    if !jpeg_valid {
        return Err("SimCameraSource produced invalid JPEG markers".to_owned());
    }
    let tools = dynamic_tool_schemas(&snap0, false);

    // 1. Loopback HTTP server for OpenAiTerraBackend (`ureq`).
    let http_listener = TcpListener::bind("127.0.0.1:0").map_err(|e| format!("http bind: {e}"))?;
    let http_addr = http_listener
        .local_addr()
        .map_err(|e| format!("http addr: {e}"))?;
    let http_srv = thread::spawn(move || -> Result<(), String> {
        let (mut sock, _) = http_listener
            .accept()
            .map_err(|e| format!("http accept: {e}"))?;
        let mut req_buf = Vec::new();
        let mut tmp = [0u8; 4096];
        let (hdr_end, body_len) = loop {
            let n = sock.read(&mut tmp).map_err(|e| format!("http read: {e}"))?;
            if n == 0 {
                return Err("http client closed early".to_owned());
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
                    break (sep, cl);
                }
            }
        };
        let body: Value = serde_json::from_slice(&req_buf[hdr_end + 4..hdr_end + 4 + body_len])
            .map_err(|e| format!("http json: {e}"))?;
        let data_url = body["messages"][1]["content"][1]["image_url"]["url"]
            .as_str()
            .ok_or_else(|| "missing image_url in Terra request".to_owned())?;
        let b64_part = data_url
            .strip_prefix("data:image/jpeg;base64,")
            .ok_or_else(|| "unexpected image_url prefix".to_owned())?;
        let decoded = b64::decode(b64_part).map_err(|e| format!("terra b64: {e}"))?;
        if !is_valid_jpeg(&decoded) {
            return Err("terra received invalid JPEG payload".to_owned());
        }
        let reply = json!({
            "choices": [{
                "message": {
                    "content": "nudging right arm toward tabletop",
                    "tool_calls": [{
                        "id": "lb_terra_1",
                        "type": "function",
                        "function": {
                            "name": "nudge_tcp",
                            "arguments": "{\"side\":\"right\",\"dx_mm\":0,\"dy_mm\":30,\"dz_mm\":40}"
                        }
                    }]
                }
            }]
        })
        .to_string();
        let resp = format!(
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
            reply.len(),
            reply
        );
        sock.write_all(resp.as_bytes())
            .map_err(|e| format!("http write: {e}"))?;
        let _ = sock.flush();
        Ok(())
    });

    let mut terra = OpenAiTerraBackend::new(true).with_base_url(format!("http://{http_addr}/v1"));
    let obs_terra = BrainObservation {
        snapshot: snap0.clone(),
        instruction: "reach toward red_cube".to_owned(),
        frame: Some(frame.to_frame_input()),
        t_ms: 0,
    };
    let terra_act = terra
        .plan_loopback_with_token(&obs_terra, &tools, Some("loopback-token"))
        .map_err(|e| format!("terra loopback: {e}"))?;
    http_srv
        .join()
        .map_err(|_| "http server thread panicked".to_owned())??;
    let terra_tc = terra_act
        .tool_calls
        .first()
        .ok_or_else(|| "terra returned no tool calls".to_owned())?;
    let terra_cmd = parse_tool_command(&terra_tc.name, &terra_tc.arguments)?;
    let terra_out = ctrl.handle_command(terra_cmd);
    if !terra_out.ok {
        return Err(format!("terra tool exec failed: {}", terra_out.message));
    }
    // 2 s: long enough for the nudge to finish at the default arm speed.
    for _ in 0..400 {
        ctrl.step_once(0.005)
            .map_err(|e| format!("sim step: {e}"))?;
    }
    let tcp_after = right_tcp(&ctrl.snapshot())?;
    let moved_mm = rwc_core::kin::norm3(rwc_core::kin::sub3(tcp_after, tcp_before));

    // Verify FrameDiffGate drops static duplicate frame without network I/O.
    let obs_static = BrainObservation {
        t_ms: 400,
        ..obs_terra
    };
    let skipped = terra
        .plan_loopback_with_token(&obs_static, &tools, Some("loopback-token"))
        .map_err(|e| format!("terra static gate: {e}"))?;

    // 2. Loopback WebSocket server for GeminiLiveBackend (`tungstenite`).
    let ws_listener = TcpListener::bind("127.0.0.1:0").map_err(|e| format!("ws bind: {e}"))?;
    let ws_addr = ws_listener
        .local_addr()
        .map_err(|e| format!("ws addr: {e}"))?;
    let ws_srv = thread::spawn(move || -> Result<(), String> {
        let (stream, _) = ws_listener
            .accept()
            .map_err(|e| format!("ws accept: {e}"))?;
        let mut ws = tungstenite::accept(stream).map_err(|e| format!("ws handshake: {e}"))?;
        let setup_raw = ws.read().map_err(|e| format!("ws read setup: {e}"))?;
        let setup_val: Value =
            serde_json::from_str(setup_raw.to_text().map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
        if setup_val.get("setup").is_none() {
            return Err("missing setup frame".to_owned());
        }
        ws.send(Message::Text(r#"{"setupComplete":{}}"#.into()))
            .map_err(|e| format!("ws send setupComplete: {e}"))?;

        let rt_raw = ws
            .read()
            .map_err(|e| format!("ws read realtimeInput: {e}"))?;
        let rt_val: Value = serde_json::from_str(rt_raw.to_text().map_err(|e| e.to_string())?)
            .map_err(|e| e.to_string())?;
        let b64_jpeg = rt_val["realtimeInput"]["mediaChunks"][0]["data"]
            .as_str()
            .ok_or_else(|| "missing realtimeInput JPEG".to_owned())?;
        let decoded = b64::decode(b64_jpeg).map_err(|e| format!("gemini b64: {e}"))?;
        if !is_valid_jpeg(&decoded) {
            return Err("gemini received invalid JPEG".to_owned());
        }
        let _cc = ws
            .read()
            .map_err(|e| format!("ws read clientContent: {e}"))?;

        let tc_json = json!({
            "toolCall": {
                "functionCalls": [{
                    "id": "lb_gem_1",
                    "name": "set_face",
                    "args": {"expression": "happy"}
                }]
            }
        })
        .to_string();
        ws.send(Message::Text(tc_json.into()))
            .map_err(|e| format!("ws send toolCall: {e}"))?;

        let tr_raw = ws
            .read()
            .map_err(|e| format!("ws read toolResponse: {e}"))?;
        let tr_val: Value = serde_json::from_str(tr_raw.to_text().map_err(|e| e.to_string())?)
            .map_err(|e| e.to_string())?;
        if tr_val["toolResponse"]["functionResponses"][0]["id"] != "lb_gem_1" {
            return Err("unexpected toolResponse call id".to_owned());
        }
        ws.send(Message::Text(
            r#"{"serverContent":{"turnComplete":true}}"#.into(),
        ))
        .map_err(|e| format!("ws send turnComplete: {e}"))?;
        let _ = ws.close(None);
        Ok(())
    });

    let snap1 = ctrl.snapshot();
    let frame1 = cam
        .capture(&snap1)
        .map_err(|e| format!("camera capture 2: {e}"))?;
    let mut gemini = GeminiLiveBackend::new(true).with_ws_url(format!("ws://{ws_addr}/bidi"));
    let mut session = gemini
        .connect_loopback_with_token(Some("loopback-token"))
        .map_err(|e| format!("gemini connect: {e}"))?;
    if session
        .send_setup(&gemini, &tools)
        .map_err(|e| format!("gemini setup: {e}"))?
        != GeminiServerEvent::SetupComplete
    {
        return Err("expected Gemini setupComplete".to_owned());
    }
    let obs_gem = BrainObservation {
        snapshot: snap1,
        instruction: "confirm tabletop state".to_owned(),
        frame: Some(frame1.to_frame_input()),
        t_ms: 1000,
    };
    if !session
        .send_observation(&mut gemini, &obs_gem, &tools)
        .map_err(|e| format!("gemini send_observation: {e}"))?
    {
        return Err("expected first Gemini frame to pass FrameDiffGate".to_owned());
    }
    let gem_calls = match session
        .recv_event()
        .map_err(|e| format!("gemini recv toolCall: {e}"))?
    {
        GeminiServerEvent::ToolCalls(calls) => calls,
        other => return Err(format!("expected Gemini ToolCalls, got {other:?}")),
    };
    let gem_tc = gem_calls
        .first()
        .ok_or_else(|| "empty Gemini ToolCalls".to_owned())?;
    let gem_cmd = parse_tool_command(&gem_tc.name, &gem_tc.arguments)?;
    let gem_out = ctrl.handle_command(gem_cmd);
    if !gem_out.ok {
        return Err(format!("gemini tool exec failed: {}", gem_out.message));
    }
    session
        .send_tool_response(
            &gem_tc.id,
            &gem_tc.name,
            serde_json::to_value(&gem_out).unwrap_or(Value::Null),
        )
        .map_err(|e| format!("gemini send toolResponse: {e}"))?;
    let done_ev = session
        .recv_event()
        .map_err(|e| format!("gemini recv turnComplete: {e}"))?;
    session.close();
    ws_srv
        .join()
        .map_err(|_| "ws server thread panicked".to_owned())??;

    let final_face = ctrl.snapshot().head.face;
    let gemini_ok = done_ev == GeminiServerEvent::TurnComplete && final_face == FaceExpr::Happy;
    let terra_ok = moved_mm > 10.0;
    let success = jpeg_valid && skipped.skipped_by_gate && terra_ok && gemini_ok;

    Ok(BrainLoopbackReport {
        mode: "host-simulation / 127.0.0.1 loopback (zero outbound paid API calls)".to_owned(),
        success,
        jpeg_bytes: frame.jpeg.len(),
        jpeg_valid,
        frame_gate_dropped_static: skipped.skipped_by_gate,
        terra_loopback_ok: terra_ok,
        terra_tool_executed: terra_tc.name.clone(),
        gemini_loopback_ok: gemini_ok,
        gemini_tool_executed: gem_tc.name.clone(),
        right_tcp_moved_mm: moved_mm,
        final_face: final_face.as_str().to_owned(),
        detail: if success {
            "all loopback checks passed".to_owned()
        } else {
            "one or more loopback assertions failed".to_owned()
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn brain_loopback_smoke_verifies_jpeg_gate_terra_and_gemini() {
        let rep = run_brain_loopback_smoke();
        assert!(rep.success, "loopback failed: {rep:?}");
        assert!(rep.jpeg_valid && rep.jpeg_bytes > 500);
        assert!(rep.frame_gate_dropped_static);
        assert!(rep.terra_loopback_ok && rep.right_tcp_moved_mm > 10.0);
        assert!(rep.gemini_loopback_ok && rep.final_face == "happy");
    }
}
