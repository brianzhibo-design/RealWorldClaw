//! MCP permission tiers, crash-safe JSONL audit trail, and exhaustive secret redaction.
//!
//! Strictly `#![forbid(unsafe_code)]`, zero regex or external time/logging dependencies.

use std::fs::OpenOptions;
use std::io::{self, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};

/// Governance permission tier controlling which operations MCP and CLI entrypoints allow.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum PermissionMode {
    /// Inspection (`get_state`, `list_ports`, `get_scene_objects`) and urgent `stop_all` only.
    /// Blocks all motion, gripper, scene-reset, resume, and hardware actuation calls.
    ReadOnly,
    /// Safe default for `--sim`: allows full host simulation control, blocks real hardware ports
    /// and non-simulation actuation (`--serial`, `--feetech-port`, live hardware transports).
    #[default]
    SimOnly,
    /// Explicit operator opt-in required to open or actuate physical hardware ports/transports.
    HardwareArmed,
}

impl PermissionMode {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::ReadOnly => "read-only",
            Self::SimOnly => "sim-only",
            Self::HardwareArmed => "hardware-armed",
        }
    }

    pub fn parse_str(raw: &str) -> Option<Self> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "read-only" | "readonly" | "read_only" => Some(Self::ReadOnly),
            "sim-only" | "simonly" | "sim_only" | "sim" => Some(Self::SimOnly),
            "hardware-armed" | "hardwarearmed" | "hardware_armed" => Some(Self::HardwareArmed),
            _ => None,
        }
    }

    /// Check whether mutating commands are allowed for a transport whose simulation flag is `is_simulation`.
    /// Note: `stop_all` ALWAYS bypasses this gate unconditionally.
    pub fn check_mutation(self, tool: &str, is_simulation: bool) -> Result<(), String> {
        match self {
            Self::ReadOnly => Err(format!("tool '{tool}' blocked in read-only mode")),
            Self::SimOnly if !is_simulation => Err(format!(
                "tool '{tool}' blocked on non-simulation hardware in sim-only mode; pass --mode hardware-armed to opt in"
            )),
            Self::SimOnly | Self::HardwareArmed => Ok(()),
        }
    }

    /// Check whether opening a physical serial or Feetech USB-TTL device is permitted.
    pub fn check_hardware_port(self, flag: &str) -> Result<(), String> {
        match self {
            Self::HardwareArmed => Ok(()),
            other => Err(format!(
                "{flag} requires --mode hardware-armed (current mode: {}); physical hardware actuation is disabled by default",
                other.as_str()
            )),
        }
    }
}

/// One structured JSONL governance audit record.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AuditEntry {
    pub ts_utc: String,
    pub mode: String,
    pub tool: String,
    pub allowed: bool,
    pub reason: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub clamped_speed: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub clamped_force_n: Option<f64>,
    pub estop: bool,
    #[serde(skip_serializing_if = "String::is_empty", default)]
    pub summary: String,
}

impl AuditEntry {
    /// Construct a redacted audit entry stamped with the current UTC timestamp.
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        mode: PermissionMode,
        tool: &str,
        allowed: bool,
        reason: &str,
        clamped_speed: Option<f64>,
        clamped_force_n: Option<f64>,
        estop: bool,
        summary: &str,
    ) -> Self {
        Self {
            ts_utc: utc_now_iso8601(),
            mode: mode.as_str().to_owned(),
            tool: redact_secrets(tool),
            allowed,
            reason: redact_secrets(reason),
            clamped_speed,
            clamped_force_n,
            estop,
            summary: redact_secrets(summary),
        }
    }
}

/// Append-only, flush-per-record JSONL audit logger with automatic secret redaction.
pub struct AuditLogger {
    writer: Box<dyn Write + Send>,
    path: Option<PathBuf>,
    records_written: u64,
}

impl AuditLogger {
    /// Open or create an append-only JSONL audit file (creating parent directories if needed).
    pub fn open(path: impl AsRef<Path>) -> io::Result<Self> {
        let p = path.as_ref().to_path_buf();
        if let Some(parent) = p.parent() {
            if !parent.as_os_str().is_empty() {
                std::fs::create_dir_all(parent)?;
            }
        }
        let file = OpenOptions::new().create(true).append(true).open(&p)?;
        Ok(Self {
            writer: Box::new(BufWriter::new(file)),
            path: Some(p),
            records_written: 0,
        })
    }

    /// Create an audit logger backed by any custom [`Write`] sink (e.g. `Vec<u8>` in tests).
    pub fn from_writer(writer: Box<dyn Write + Send>) -> Self {
        Self {
            writer,
            path: None,
            records_written: 0,
        }
    }

    pub fn path(&self) -> Option<&Path> {
        self.path.as_deref()
    }

    pub fn records_written(&self) -> u64 {
        self.records_written
    }

    /// Scrub all fields with [`redact_secrets`], serialize as one JSONL line, and flush immediately.
    pub fn log(&mut self, entry: &AuditEntry) -> io::Result<()> {
        let safe = AuditEntry {
            ts_utc: entry.ts_utc.clone(),
            mode: entry.mode.clone(),
            tool: redact_secrets(&entry.tool),
            allowed: entry.allowed,
            reason: redact_secrets(&entry.reason),
            clamped_speed: entry.clamped_speed,
            clamped_force_n: entry.clamped_force_n,
            estop: entry.estop,
            summary: redact_secrets(&entry.summary),
        };
        let line = serde_json::to_string(&safe).map_err(io::Error::other)?;
        // Final belt-and-suspenders pass over the encoded JSON string.
        let scrubbed_line = redact_secrets(&line);
        writeln!(self.writer, "{scrubbed_line}")?;
        self.writer.flush()?;
        self.records_written += 1;
        Ok(())
    }

    /// Convenience helper building and writing an [`AuditEntry`] in one call.
    #[allow(clippy::too_many_arguments)]
    pub fn record(
        &mut self,
        mode: PermissionMode,
        tool: &str,
        allowed: bool,
        reason: &str,
        clamped_speed: Option<f64>,
        clamped_force_n: Option<f64>,
        estop: bool,
        summary: &str,
    ) -> io::Result<()> {
        let entry = AuditEntry::new(
            mode,
            tool,
            allowed,
            reason,
            clamped_speed,
            clamped_force_n,
            estop,
            summary,
        );
        self.log(&entry)
    }
}

/// Format current wall-clock UTC time as ISO-8601 (`YYYY-MM-DDTHH:MM:SS.mmmZ`) with zero external crates.
pub fn utc_now_iso8601() -> String {
    let dur = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    format_unix_ms_iso8601(dur.as_secs(), dur.subsec_millis())
}

fn format_unix_ms_iso8601(secs: u64, millis: u32) -> String {
    let days = (secs / 86_400) as i64;
    let rem = secs % 86_400;
    let hour = rem / 3600;
    let min = (rem % 3600) / 60;
    let sec = rem % 60;
    let (year, month, day) = civil_from_days(days);
    format!("{year:04}-{month:02}-{day:02}T{hour:02}:{min:02}:{sec:02}.{millis:03}Z")
}

/// Howard Hinnant's exact civil-from-days conversion (days since 1970-01-01).
fn civil_from_days(z: i64) -> (i64, u32, u32) {
    let z = z + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if m <= 2 { y + 1 } else { y };
    (year, m as u32, d as u32)
}

/// Exhaustively scrub common API keys, bearer tokens, env assignments, and JSON secret fields.
///
/// Redacts:
/// - `sk-...` (OpenAI / Anthropic / project keys)
/// - `AIza...` (Google / Gemini API keys)
/// - `ghp_...`, `gho_...`, `ghu_...`, `ghs_...`, `ghr_...`, `github_pat_...` (GitHub tokens)
/// - `Bearer <token>` (case-insensitive HTTP authorization headers)
/// - `OPENAI_API_KEY=...`, `GEMINI_API_KEY=...`, `ANTHROPIC_API_KEY=...`, `HF_TOKEN=...`,
///   `API_KEY=...`, `ACCESS_TOKEN=...`, `AUTHORIZATION=...`
/// - JSON string values for `"api_key"`, `"apiKey"`, `"authorization"`, `"x-api-key"`,
///   `"access_token"`, `"secret"`, `"token"` (case-insensitive key match)
pub fn redact_secrets(input: &str) -> String {
    let step1 = redact_json_secret_fields(input);
    let step2 = redact_env_assignments(&step1);
    let step3 = redact_bearer_tokens(&step2);
    redact_prefixed_tokens(&step3)
}

fn is_token_char(b: u8) -> bool {
    b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.')
}

fn is_ident_boundary_before(bytes: &[u8], idx: usize) -> bool {
    idx == 0 || !bytes[idx - 1].is_ascii_alphanumeric() && bytes[idx - 1] != b'_'
}

fn is_json_secret_key(key: &str) -> bool {
    matches!(
        key.to_ascii_lowercase().as_str(),
        "api_key"
            | "apikey"
            | "authorization"
            | "x-api-key"
            | "x_api_key"
            | "access_token"
            | "refresh_token"
            | "client_secret"
            | "secret"
            | "token"
            | "openai_api_key"
            | "gemini_api_key"
    )
}

/// Redact JSON `"<secret_key>": "<value>"` fields while keeping the key intact.
fn redact_json_secret_fields(s: &str) -> String {
    let bytes = s.as_bytes();
    let mut out = String::with_capacity(s.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if bytes[i] == b'"' {
            if let Some(key_end) = find_json_string_end(bytes, i + 1) {
                let key = &s[i + 1..key_end];
                if is_json_secret_key(key) {
                    let mut j = key_end + 1;
                    while j < bytes.len() && bytes[j].is_ascii_whitespace() {
                        j += 1;
                    }
                    if j < bytes.len() && bytes[j] == b':' {
                        j += 1;
                        while j < bytes.len() && bytes[j].is_ascii_whitespace() {
                            j += 1;
                        }
                        if j < bytes.len() && bytes[j] == b'"' {
                            if let Some(val_end) = find_json_string_end(bytes, j + 1) {
                                // Emit `"key": "[REDACTED]"` preserving whitespace around `:`.
                                out.push_str(&s[i..=j]);
                                out.push_str("[REDACTED]\"");
                                i = val_end + 1;
                                continue;
                            }
                        }
                    }
                }
            }
        }
        let ch = s[i..].chars().next().expect("valid utf8 boundary");
        out.push(ch);
        i += ch.len_utf8();
    }
    out
}

fn find_json_string_end(bytes: &[u8], start: usize) -> Option<usize> {
    let mut i = start;
    while i < bytes.len() {
        match bytes[i] {
            b'\\' => i += 2,
            b'"' => return Some(i),
            _ => i += 1,
        }
    }
    None
}

/// Redact `KEY=value` environment assignments for known secret variable names.
fn redact_env_assignments(s: &str) -> String {
    const NAMES: &[&str] = &[
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "ANTHROPIC_API_KEY",
        "HF_TOKEN",
        "API_KEY",
        "ACCESS_TOKEN",
        "AUTHORIZATION",
    ];
    let bytes = s.as_bytes();
    let mut out = String::with_capacity(s.len());
    let mut i = 0usize;
    while i < bytes.len() {
        let mut matched = false;
        if is_ident_boundary_before(bytes, i) {
            for &name in NAMES {
                let nlen = name.len();
                if i + nlen < bytes.len()
                    && bytes[i..i + nlen].eq_ignore_ascii_case(name.as_bytes())
                    && bytes[i + nlen] == b'='
                {
                    let val_start = i + nlen + 1;
                    // Optional opening quote around value.
                    let (quoted, mut k) =
                        if val_start < bytes.len() && matches!(bytes[val_start], b'"' | b'\'') {
                            (Some(bytes[val_start]), val_start + 1)
                        } else {
                            (None, val_start)
                        };
                    while k < bytes.len() {
                        let b = bytes[k];
                        if let Some(q) = quoted {
                            if b == q {
                                k += 1;
                                break;
                            }
                        } else if b.is_ascii_whitespace()
                            || matches!(b, b'"' | b'\'' | b',' | b';' | b')' | b'}' | b']')
                        {
                            break;
                        }
                        k += 1;
                    }
                    out.push_str(&s[i..val_start]);
                    if let Some(q) = quoted {
                        out.push(q as char);
                        out.push_str("[REDACTED]");
                        out.push(q as char);
                    } else {
                        out.push_str("[REDACTED]");
                    }
                    i = k;
                    matched = true;
                    break;
                }
            }
        }
        if !matched {
            let ch = s[i..].chars().next().expect("valid utf8 boundary");
            out.push(ch);
            i += ch.len_utf8();
        }
    }
    out
}

/// Redact `Bearer <token>` (case-insensitive).
fn redact_bearer_tokens(s: &str) -> String {
    let bytes = s.as_bytes();
    let mut out = String::with_capacity(s.len());
    let mut i = 0usize;
    while i < bytes.len() {
        if i + 7 < bytes.len()
            && is_ident_boundary_before(bytes, i)
            && bytes[i..i + 6].eq_ignore_ascii_case(b"bearer")
            && bytes[i + 6].is_ascii_whitespace()
        {
            let mut j = i + 6;
            while j < bytes.len() && bytes[j].is_ascii_whitespace() {
                j += 1;
            }
            let tok_start = j;
            while j < bytes.len()
                && !bytes[j].is_ascii_whitespace()
                && !matches!(bytes[j], b'"' | b'\'' | b',' | b';' | b')' | b'}' | b']')
            {
                j += 1;
            }
            if j > tok_start {
                out.push_str(&s[i..tok_start]);
                out.push_str("[REDACTED]");
                i = j;
                continue;
            }
        }
        let ch = s[i..].chars().next().expect("valid utf8 boundary");
        out.push(ch);
        i += ch.len_utf8();
    }
    out
}

/// Redact provider-prefixed standalone tokens (`sk-...`, `AIza...`, `ghp_...`, `github_pat_...`).
fn redact_prefixed_tokens(s: &str) -> String {
    const PREFIXES: &[(&str, usize, &str)] = &[
        ("sk-", 12, "[REDACTED:API_KEY]"),
        ("AIza", 16, "[REDACTED:GOOGLE_KEY]"),
        ("github_pat_", 12, "[REDACTED:GH_TOKEN]"),
        ("ghp_", 12, "[REDACTED:GH_TOKEN]"),
        ("gho_", 12, "[REDACTED:GH_TOKEN]"),
        ("ghu_", 12, "[REDACTED:GH_TOKEN]"),
        ("ghs_", 12, "[REDACTED:GH_TOKEN]"),
        ("ghr_", 12, "[REDACTED:GH_TOKEN]"),
    ];
    let bytes = s.as_bytes();
    let mut out = String::with_capacity(s.len());
    let mut i = 0usize;
    while i < bytes.len() {
        let mut matched = false;
        if is_ident_boundary_before(bytes, i) {
            for &(prefix, min_tail, replacement) in PREFIXES {
                let plen = prefix.len();
                if i + plen <= bytes.len() && &bytes[i..i + plen] == prefix.as_bytes() {
                    let mut j = i + plen;
                    while j < bytes.len() && is_token_char(bytes[j]) {
                        j += 1;
                    }
                    if j - (i + plen) >= min_tail {
                        out.push_str(replacement);
                        i = j;
                        matched = true;
                        break;
                    }
                }
            }
        }
        if !matched {
            let ch = s[i..].chars().next().expect("valid utf8 boundary");
            out.push(ch);
            i += ch.len_utf8();
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::{Arc, Mutex};

    struct SharedBuf(Arc<Mutex<Vec<u8>>>);
    impl Write for SharedBuf {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            self.0.lock().unwrap().extend_from_slice(buf);
            Ok(buf.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn redacts_all_secret_classes_without_leaking_substrings() {
        // Synthesize realistic-length test tokens via concatenation (never real credentials).
        let sk_tok = ["sk-", "proj-TestSecretToken0123456789abcdef"].concat();
        let g_tok = ["AIza", "SyTestFakeGoogleKey0123456789abcdef"].concat();
        let gh_tok = ["ghp_", "TestFakeGitHubToken0123456789abcdef"].concat();
        let bearer_tok = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.fake";
        let env_secret = "unit_test_secret_value_998877";
        let json_secret = "unit_test_json_key_665544";

        let raw = format!(
            "err {sk_tok} and {g_tok} and {gh_tok} header Bearer {bearer_tok} \
             OPENAI_API_KEY={env_secret} GEMINI_API_KEY=\"{env_secret}\" \
             payload {{\"api_key\": \"{json_secret}\", \"authorization\": \"Bearer {bearer_tok}\", \"safe\": \"ok\"}}"
        );
        let scrubbed = redact_secrets(&raw);

        for forbidden in [
            sk_tok.as_str(),
            g_tok.as_str(),
            gh_tok.as_str(),
            bearer_tok,
            env_secret,
            json_secret,
        ] {
            assert!(
                !scrubbed.contains(forbidden),
                "leaked secret fragment '{forbidden}' in: {scrubbed}"
            );
        }
        assert!(scrubbed.contains("[REDACTED:API_KEY]"));
        assert!(scrubbed.contains("[REDACTED:GOOGLE_KEY]"));
        assert!(scrubbed.contains("[REDACTED:GH_TOKEN]"));
        assert!(scrubbed.contains("OPENAI_API_KEY=[REDACTED]"));
        assert!(scrubbed.contains("GEMINI_API_KEY=\"[REDACTED]\""));
        assert!(scrubbed.contains("\"api_key\": \"[REDACTED]\""));
        assert!(scrubbed.contains("\"authorization\": \"[REDACTED]\""));
        assert!(scrubbed.contains("\"safe\": \"ok\""));
    }

    #[test]
    fn permission_mode_matrix_enforces_read_only_sim_only_and_hardware_armed() {
        assert!(PermissionMode::ReadOnly
            .check_mutation("move_arm", true)
            .is_err());
        assert!(PermissionMode::ReadOnly
            .check_mutation("move_arm", false)
            .is_err());
        assert!(PermissionMode::SimOnly
            .check_mutation("move_arm", true)
            .is_ok());
        assert!(PermissionMode::SimOnly
            .check_mutation("move_arm", false)
            .is_err());
        assert!(PermissionMode::HardwareArmed
            .check_mutation("move_arm", false)
            .is_ok());

        assert!(PermissionMode::ReadOnly
            .check_hardware_port("--feetech-port")
            .is_err());
        assert!(PermissionMode::SimOnly
            .check_hardware_port("--feetech-port")
            .is_err());
        assert!(PermissionMode::HardwareArmed
            .check_hardware_port("--feetech-port")
            .is_ok());
    }

    #[test]
    fn audit_logger_writes_valid_redacted_jsonl_with_utc_timestamp() {
        let buf = Arc::new(Mutex::new(Vec::new()));
        let mut logger = AuditLogger::from_writer(Box::new(SharedBuf(Arc::clone(&buf))));
        let fake_sk = ["sk-", "liveTestKey9876543210abcdef"].concat();

        logger
            .record(
                PermissionMode::SimOnly,
                "grip_until_force",
                true,
                "ok",
                Some(20.0),
                Some(8.0),
                false,
                &format!("note={fake_sk}"),
            )
            .unwrap();
        logger
            .record(
                PermissionMode::ReadOnly,
                "stop_all",
                true,
                &format!("Bearer {fake_sk}"),
                None,
                None,
                true,
                "emergency stop",
            )
            .unwrap();

        assert_eq!(logger.records_written(), 2);
        let text = String::from_utf8(buf.lock().unwrap().clone()).unwrap();
        assert!(
            !text.contains(&fake_sk),
            "audit JSONL leaked secret: {text}"
        );

        let lines: Vec<AuditEntry> = text
            .lines()
            .map(|l| serde_json::from_str(l).unwrap())
            .collect();
        assert_eq!(lines.len(), 2);
        assert!(lines[0].ts_utc.ends_with('Z') && lines[0].ts_utc.len() == 24);
        assert_eq!(lines[0].mode, "sim-only");
        assert_eq!(lines[0].clamped_force_n, Some(8.0));
        assert!(!lines[0].estop);
        assert!(lines[1].estop);
        assert_eq!(lines[1].mode, "read-only");
    }

    #[test]
    fn unix_epoch_and_known_date_format_cleanly() {
        assert_eq!(format_unix_ms_iso8601(0, 0), "1970-01-01T00:00:00.000Z");
        // 2026-01-01T00:00:00.500Z = 1767225600 s
        assert_eq!(
            format_unix_ms_iso8601(1_767_225_600, 500),
            "2026-01-01T00:00:00.500Z"
        );
    }
}
