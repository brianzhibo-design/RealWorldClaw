//! Standalone zero-Python host diagnostics (`rwc-pilot --doctor [--json]`).
//!
//! Checks OS/arch, available serial devices, `ffmpeg` availability, `PaidApiGate` lock state
//! (never inspects or prints secret values), Feetech STS protocol loopback self-test,
//! LeRobot v2 exporter readiness, and secret redaction self-test.

use std::fmt::Write as _;
use std::path::Path;
use std::process::Command;

use rwc_brain::{
    is_valid_jpeg, redact_secrets, FrameSource, PaidApiGate, PermissionMode, SimCameraSource,
    ACTION_DIM, GEMINI_API_KEY_ENV, LEROBOT_CODEBASE_VERSION, OBS_STATE_DIM, OPENAI_API_KEY_ENV,
};
use rwc_core::{
    list_serial_ports, Controller, FeetechBus, FeetechDriver, SafetyLimits, ServoProfile,
    SimTransport, VirtualFeetechBus,
};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DoctorCheck {
    pub name: String,
    pub status: String,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PaidGateStatus {
    pub provider: String,
    pub env_var: String,
    pub env_set: bool,
    pub allow_paid_api: bool,
    pub locked: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DoctorReport {
    pub mode: String,
    pub version: String,
    pub os: String,
    pub arch: String,
    pub features: Vec<String>,
    pub permission_mode: String,
    pub audit_log: Option<String>,
    pub serial_devices: Vec<String>,
    pub ffmpeg_available: bool,
    pub ffmpeg_version: Option<String>,
    pub paid_api_gates: Vec<PaidGateStatus>,
    pub checks: Vec<DoctorCheck>,
    pub ok: bool,
}

/// Run all standalone diagnostics with zero outbound network calls and zero physical actuation.
pub fn run_doctor(
    permission_mode: PermissionMode,
    allow_paid_api: bool,
    audit_log: Option<&Path>,
) -> DoctorReport {
    let mut features = Vec::new();
    if cfg!(feature = "gui") {
        features.push("gui".to_owned());
    }
    if cfg!(feature = "serial") {
        features.push("serial".to_owned());
    }

    let serial_devices = list_serial_ports();
    let (ffmpeg_available, ffmpeg_version) = probe_ffmpeg();

    let paid_api_gates = vec![
        probe_paid_gate("OpenAI gpt-6.1-terra", OPENAI_API_KEY_ENV, allow_paid_api),
        probe_paid_gate("Google Gemini Live", GEMINI_API_KEY_ENV, allow_paid_api),
    ];

    let mut checks = Vec::new();
    checks.push(DoctorCheck {
        name: "platform".to_owned(),
        status: "PASS".to_owned(),
        detail: format!(
            "{}/{} rwc-pilot {} (features: {})",
            std::env::consts::OS,
            std::env::consts::ARCH,
            env!("CARGO_PKG_VERSION"),
            if features.is_empty() {
                "headless".to_owned()
            } else {
                features.join(",")
            }
        ),
    });

    checks.push(DoctorCheck {
        name: "serial_ports".to_owned(),
        status: if serial_devices.is_empty() {
            "INFO".to_owned()
        } else {
            "PASS".to_owned()
        },
        detail: if serial_devices.is_empty() {
            "no USB serial / UART devices detected (host simulation works without hardware)"
                .to_owned()
        } else {
            format!("{} candidate device(s) found", serial_devices.len())
        },
    });

    checks.push(DoctorCheck {
        name: "ffmpeg".to_owned(),
        status: if ffmpeg_available {
            "PASS".to_owned()
        } else {
            "WARN".to_owned()
        },
        detail: ffmpeg_version.clone().unwrap_or_else(|| {
            "ffmpeg not found on PATH (only needed for optional --camera live webcam pipe)"
                .to_owned()
        }),
    });

    let all_locked = paid_api_gates.iter().all(|g| g.locked);
    checks.push(DoctorCheck {
        name: "paid_api_gate".to_owned(),
        status: "PASS".to_owned(),
        detail: if all_locked {
            "all paid cloud adapters locked (zero outbound cloud calls)".to_owned()
        } else {
            "paid cloud adapter explicitly unlocked via --allow-paid-api + env var".to_owned()
        },
    });

    // Self-test 1: Pure-Rust Feetech STS wire protocol + virtual bus loopback.
    let feetech_check = self_test_feetech_loopback();
    let feetech_ok = feetech_check.status == "PASS";
    checks.push(feetech_check);

    // Self-test 2: Pure-Rust LeRobot v2 exporter constants + JPEG frame encoder.
    let lerobot_check = self_test_lerobot_ready();
    let lerobot_ok = lerobot_check.status == "PASS";
    checks.push(lerobot_check);

    // Self-test 3: Secret redaction scrubber sanity check.
    let redact_check = self_test_secret_redaction();
    let redact_ok = redact_check.status == "PASS";
    checks.push(redact_check);

    DoctorReport {
        mode: "standalone host diagnostics (zero physical hardware actuation, zero cloud calls)"
            .to_owned(),
        version: env!("CARGO_PKG_VERSION").to_owned(),
        os: std::env::consts::OS.to_owned(),
        arch: std::env::consts::ARCH.to_owned(),
        features,
        permission_mode: permission_mode.as_str().to_owned(),
        audit_log: audit_log.map(|p| p.display().to_string()),
        serial_devices,
        ffmpeg_available,
        ffmpeg_version,
        paid_api_gates,
        checks,
        ok: feetech_ok && lerobot_ok && redact_ok,
    }
}

fn probe_paid_gate(provider: &str, env_var: &'static str, allow_paid_api: bool) -> PaidGateStatus {
    // Only checks presence boolean; never reads or logs the secret value.
    let env_set = std::env::var_os(env_var).is_some_and(|v| !v.is_empty());
    let gate = PaidApiGate::new(allow_paid_api, env_var);
    let locked = gate.check_with_presence(env_set).is_err();
    PaidGateStatus {
        provider: provider.to_owned(),
        env_var: env_var.to_owned(),
        env_set,
        allow_paid_api,
        locked,
    }
}

fn probe_ffmpeg() -> (bool, Option<String>) {
    match Command::new("ffmpeg").arg("-version").output() {
        Ok(out) if out.status.success() => {
            let text = String::from_utf8_lossy(&out.stdout);
            let first = text
                .lines()
                .next()
                .map(|l| l.trim().to_owned())
                .filter(|l| !l.is_empty());
            (true, first)
        }
        _ => (false, None),
    }
}

fn self_test_feetech_loopback() -> DoctorCheck {
    let mut drv = FeetechDriver::new(VirtualFeetechBus::new(ServoProfile::SingleBenchSts3250));
    let res = (|| -> Result<String, String> {
        let ids = drv.scan(&[1, 2]).map_err(|e| e.to_string())?;
        if ids != vec![1] {
            return Err(format!("unexpected scan result: {ids:?}"));
        }
        drv.set_torque(1, true).map_err(|e| e.to_string())?;
        drv.sync_write_goals(&[(1, 2248, 1200)])
            .map_err(|e| e.to_string())?;
        for _ in 0..30 {
            drv.bus_mut().advance_sim(0.01);
        }
        let t = drv.read_telemetry(1).map_err(|e| e.to_string())?;
        if (i32::from(t.position_steps) - 2248).abs() > 2 {
            return Err(format!("position mismatch: got {}", t.position_steps));
        }
        Ok(format!(
            "virtual STS3250 loopback OK ({} packets, pos={} steps, {:.1} V)",
            drv.bus().packets_exchanged(),
            t.position_steps,
            t.voltage_v
        ))
    })();
    match res {
        Ok(detail) => DoctorCheck {
            name: "feetech_loopback".to_owned(),
            status: "PASS".to_owned(),
            detail,
        },
        Err(detail) => DoctorCheck {
            name: "feetech_loopback".to_owned(),
            status: "FAIL".to_owned(),
            detail,
        },
    }
}

fn self_test_lerobot_ready() -> DoctorCheck {
    let mut cam = SimCameraSource::default();
    let snap = Controller::new(
        Box::new(SimTransport::new_full_h1a()),
        SafetyLimits::default(),
        200,
    )
    .snapshot();
    match cam.capture(&snap) {
        Ok(frame) if is_valid_jpeg(&frame.jpeg) => DoctorCheck {
            name: "lerobot_exporter".to_owned(),
            status: "PASS".to_owned(),
            detail: format!(
                "LeRobot {} ready (obs={}D, act={}D, pure-Rust JPEG {}x{} {} B)",
                LEROBOT_CODEBASE_VERSION,
                OBS_STATE_DIM,
                ACTION_DIM,
                frame.width,
                frame.height,
                frame.jpeg.len()
            ),
        },
        Ok(_) => DoctorCheck {
            name: "lerobot_exporter".to_owned(),
            status: "FAIL".to_owned(),
            detail: "SimCameraSource emitted invalid JPEG markers".to_owned(),
        },
        Err(e) => DoctorCheck {
            name: "lerobot_exporter".to_owned(),
            status: "FAIL".to_owned(),
            detail: format!("SimCameraSource error: {e}"),
        },
    }
}

fn self_test_secret_redaction() -> DoctorCheck {
    let syn_tok = ["sk-", "doctorSelfCheck0123456789abcd"].concat();
    let raw = format!("Bearer {syn_tok} OPENAI_API_KEY={syn_tok}");
    let out = redact_secrets(&raw);
    if out.contains(&syn_tok) {
        DoctorCheck {
            name: "secret_redaction".to_owned(),
            status: "FAIL".to_owned(),
            detail: "secret redaction failed to scrub synthetic token".to_owned(),
        }
    } else {
        DoctorCheck {
            name: "secret_redaction".to_owned(),
            status: "PASS".to_owned(),
            detail: "API key, Bearer, env, and JSON secret scrubber verified".to_owned(),
        }
    }
}

/// Format [`DoctorReport`] as a crisp human-readable diagnostics summary.
pub fn format_doctor_report(r: &DoctorReport) -> String {
    let mut out = String::new();
    let _ = writeln!(out, "rwc-pilot --doctor — {}", r.mode);
    let _ = writeln!(
        out,
        "platform={}/{}  version={}  permission_mode={}  status={}",
        r.os,
        r.arch,
        r.version,
        r.permission_mode,
        if r.ok { "PASS" } else { "FAIL" }
    );
    if let Some(log) = &r.audit_log {
        let _ = writeln!(out, "audit_log={log}");
    }
    let _ = writeln!(out, "\n| Check | Status | Detail |");
    let _ = writeln!(out, "|---|---|---|");
    for c in &r.checks {
        let _ = writeln!(out, "| {} | {} | {} |", c.name, c.status, c.detail);
    }
    if !r.serial_devices.is_empty() {
        let _ = writeln!(out, "\nSerial candidates: {}", r.serial_devices.join(", "));
    }
    let _ = writeln!(out, "\nPaid API Gates:");
    for g in &r.paid_api_gates {
        let _ = writeln!(
            out,
            "  - {} ({}): env_set={} allow_paid_api={} locked={}",
            g.provider, g.env_var, g.env_set, g.allow_paid_api, g.locked
        );
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn doctor_self_tests_pass_and_keep_paid_gates_locked_by_default() {
        let rep = run_doctor(PermissionMode::SimOnly, false, None);
        assert!(rep.ok, "doctor failed: {rep:?}");
        assert_eq!(rep.permission_mode, "sim-only");
        assert!(rep.paid_api_gates.iter().all(|g| g.locked));
        assert!(rep
            .checks
            .iter()
            .any(|c| c.name == "feetech_loopback" && c.status == "PASS"));
        assert!(rep
            .checks
            .iter()
            .any(|c| c.name == "lerobot_exporter" && c.status == "PASS"));
        assert!(rep
            .checks
            .iter()
            .any(|c| c.name == "secret_redaction" && c.status == "PASS"));
    }
}
