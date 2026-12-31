#!/usr/bin/env python3
"""RWC Filament-0 Native USB-Serial Telemetry Bridge & RWUP v1 UNS Publisher.

Pure Python 3.12 standard library implementation (optional lazy `pyserial` import
ONLY when opening a physical `/dev/tty.*` / `COM*` serial port) connecting the
open-source 24V DC `RWC Filament-0` RP2040/ESP32-S3 pulltruder/extruder firmware
into RealWorldClaw's `RWUP v1` Edge Unified Namespace (`schemas/rwc-edge-uns.v1.schema.json`).

Key capabilities & fail-closed safety invariants:
  1. 2 Hz newline-delimited JSON telemetry parser (`parse_telemetry_line`):
     - Parses canonical fields (`temp_primary_c`, `temp_secondary_c`, `target_temp_c`,
       `heater_pwm`, `fan_pwm`, `diameter_mm`, `pull_rpm`, `mode`, `estop_latched`,
       `estop_reason`, `bus_voltage_v`) plus wire aliases emitted by
       `hardware/filament-0/firmware/filament0_controller.ino` (`temp_redundant_c`,
       `nozzle_target_c`, `cooling_fan_pwm`, `pull_speed_mm_s`, `supply_voltage_v`).
     - Rejects malformed JSON, non-finite numbers (`NaN`/`Infinity`), booleans masquerading
       as numbers, oversized serial lines, and missing required fields without crashing.
  2. Host-side Independent Safety Supervisor (`Filament0SafetySupervisor`):
     - Independently monitors every incoming frame and immediately issues a lock-free
       `ESTOP\\n` over serial on:
         * `bus_voltage_v > 48.0` (strict <=48V DC electrical safety envelope)
         * `max(temp_primary_c, temp_secondary_c) > 265.0` (hard thermal cutoff)
         * `abs(temp_primary_c - temp_secondary_c) > 12.0` (dual-thermistor drift)
         * `min(temp_primary_c, temp_secondary_c) < 5.0` (open/shorted thermistor)
     - Monitors sustained diameter out-of-spec (`abs(diameter_mm - 1.75) > 0.12` for
       `>= 10` consecutive frames) and triggers a structured warning/pause alert
       (and optional `PAUSE\\n` serial command).
     - Strictly fail-closed `reset_estop(confirm=True)`: refuses to send
       `RESET_ESTOP CONFIRM\\n` unless `confirm is True`, recent telemetry exists,
       both thermistors are valid and cooled `< 50.0 C` (`>= 5.0 C`), within
       `<= 12.0 C` of each other, and `bus_voltage_v <= 48.0 V`.
  3. Strict `RWUP v1` UNS Topic Publisher (`to_rwup_uns_topics` & `to_rwup_edge_snapshot`):
     - Emits `rwc/{site}/{cell}/filament0/{thermal|diameter|drive|safety}` topic records
       and full `rwc.uns.v1` `EdgeSnapshot` envelopes conforming to
       `schemas/rwc-edge-uns.v1.schema.json`.
     - Optional HTTP push (`EdgeIngestPublisher` -> `POST /v1/ingest`) signed with
       constant-time RWUP v1 HMAC-SHA256 headers (`X-RWC-Timestamp`, `X-RWC-Signature`)
       and protected by a strict loopback/HTTPS no-redirect SSRF guard.
  4. Rolling Session Quality Logger (`Filament0QualityLogger`):
     - Tracks rolling `diameter_mean_mm`, `diameter_std_mm`, `in_spec_pct` (`1.70..1.80 mm`),
       `estimated_produced_meters`, and `pet_bottles_processed`.
"""

from __future__ import annotations

import abc
import argparse
import datetime as dt
import hashlib
import hmac
import io
import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from open_printer_adapters import (  # noqa: E402
    DEFAULT_TIMEOUT_S,
    MAX_HTTP_BYTES,
    UnsafeUrlError,
    assert_resolved_host_safe,
    redact_secrets,
    validate_printer_url,
)

# ---------------------------------------------------------------------------
# Protocol, Physical & Fail-Closed Safety Constants
# ---------------------------------------------------------------------------

RWUP_UNS_SCHEMA = "rwc.uns.v1"
RWUP_ACTUATION_SCHEMA = "rwup.actuation_envelope.v1"
SAFE_UNS_SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
VALID_PROVENANCES: frozenset[str] = frozenset(
    {"LIVE_LAN_TELEMETRY", "OFFLINE_DRY_RUN_BUILDER", "OFFLINE_SIMULATION_ONLY"}
)

DEFAULT_BAUDRATE = 115200
DEFAULT_TELEMETRY_HZ = 2.0
DEFAULT_FRAME_DT_S = 1.0 / DEFAULT_TELEMETRY_HZ
DEFAULT_UNS_TELEMETRY_TTL_S = 300.0
MAX_SERIAL_LINE_BYTES = 4096

# Hard physical safety limits (aligned with hardware/filament-0/filament0_spec.json)
HARD_MAX_BUS_VOLTAGE_V = 48.0
HARD_MAX_TEMP_C = 265.0
HARD_MAX_THERMISTOR_DELTA_C = 12.0
HARD_MIN_VALID_TEMP_C = 5.0
HARD_RESET_MAX_TEMP_C = 50.0

# 1.75 mm PET/PLA filament specification & pulltrusion geometry
TARGET_DIAMETER_MM = 1.75
SPEC_DIAMETER_TOLERANCE_MM = 0.05
SPEC_DIAMETER_MIN_MM = 1.70
SPEC_DIAMETER_MAX_MM = 1.80
DIAMETER_ALERT_THRESHOLD_MM = 0.12
DIAMETER_ALERT_CONSECUTIVE_FRAMES = 10

SPOOL_CORE_DIAMETER_MM = 52.0
TRACTION_GEAR_REDUCTION = 4.0
NOMINAL_PULL_RPM = 7.0
NOMINAL_PULL_SPEED_MM_S = (NOMINAL_PULL_RPM / TRACTION_GEAR_REDUCTION / 60.0) * (
    math.pi * SPOOL_CORE_DIAMETER_MM
)
# 45 min @ ~4.765 mm/s -> ~12.87 m of 1.75 mm PET filament per 1.5L beverage bottle
METERS_PER_PET_BOTTLE = 12.87

# Serial wire commands
CMD_ESTOP = b"ESTOP\n"
CMD_PAUSE = b"PAUSE\n"
CMD_RESET_ESTOP_CONFIRM = b"RESET_ESTOP CONFIRM\n"
CMD_STATUS = b"STATUS\n"
CMD_SET_MODE_PET = b"SET_MODE PET\n"
CMD_SET_MODE_PLA = b"SET_MODE PLA\n"

# Host supervisor fault & alert identifiers
ESTOP_OVERVOLTAGE = "HOST_ESTOP_OVERVOLTAGE"
ESTOP_OVERTEMP = "HOST_ESTOP_OVERTEMP"
ESTOP_SENSOR_DISAGREE = "HOST_ESTOP_SENSOR_DISAGREE"
ESTOP_OPEN_THERMISTOR = "HOST_ESTOP_OPEN_THERMISTOR"
ESTOP_MANUAL = "HOST_ESTOP_MANUAL"
ALERT_DIAMETER_OUT_OF_SPEC = "DIAMETER_OUT_OF_SPEC_SUSTAINED"

# RWUP v1 HMAC-SHA256 signing constants (wire-compatible with software/edge-daemon/rwc_edge.py)
HMAC_SIGNATURE_PREFIX = "sha256="
HMAC_REPLAY_WINDOW_S = 300.0
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_EPOCH_TS_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")


class Filament0BridgeError(RuntimeError):
    """Base error for RWC Filament-0 serial bridge failures."""


class SerialTransportError(Filament0BridgeError):
    """Raised when opening or communicating over a serial transport fails."""


class TelemetryParseError(ValueError):
    """Raised fail-closed when an incoming telemetry line is malformed or invalid."""


class EdgeIngestError(Filament0BridgeError):
    """Raised when pushing RWUP v1 telemetry to RWC Edge Daemon fails."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block HTTP 3xx redirects to prevent SSRF or HMAC header leakage across hosts."""

    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Any:
        raise urllib.error.HTTPError(
            req.full_url, code, f"Redirect blocked ({code})", headers, fp
        )


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


# ---------------------------------------------------------------------------
# Shared Helpers (Timestamps, Validation, Pulltrusion Kinematics, HMAC, SSRF)
# ---------------------------------------------------------------------------


def utc_iso(ts: float | None = None) -> str:
    """Format a UTC Unix epoch timestamp as RWUP v1 `YYYY-MM-DDTHH:MM:SSZ`."""
    val = dt.datetime.fromtimestamp(
        ts if ts is not None else time.time(), tz=dt.timezone.utc
    )
    return val.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_uns_segment(raw: str, *, field_name: str) -> str:
    """Validate a lowercase 5-level ISA-95/UNS path segment."""
    if not isinstance(raw, str):
        raise ValueError(f"{field_name} must be a string")
    val = raw.strip().lower()
    if not SAFE_UNS_SEGMENT_RE.match(val):
        raise ValueError(
            f"{field_name} must match ^[a-z0-9][a-z0-9_-]{{0,31}}$, got {raw!r}"
        )
    return val


def _validate_provenance(provenance: str) -> str:
    if provenance not in VALID_PROVENANCES:
        raise ValueError(
            f"provenance must be one of {sorted(VALID_PROVENANCES)}, got {provenance!r}"
        )
    return provenance


def _finite_number(
    val: Any,
    *,
    field_name: str,
    min_val: float | None = None,
    max_val: float | None = None,
) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TelemetryParseError(f"{field_name} must be a finite number, got {val!r}")
    num = float(val)
    if not math.isfinite(num):
        raise TelemetryParseError(f"{field_name} must be finite, got {val!r}")
    if min_val is not None and num < min_val:
        raise TelemetryParseError(f"{field_name} ({num}) < minimum {min_val}")
    if max_val is not None and num > max_val:
        raise TelemetryParseError(f"{field_name} ({num}) > maximum {max_val}")
    return num


def _sanitize_text(raw: str, *, max_len: int = 160) -> str:
    return _CTRL_CHARS_RE.sub(" ", raw).strip()[:max_len]


def pull_rpm_to_speed_mm_s(
    pull_rpm: float,
    *,
    spool_core_diameter_mm: float = SPOOL_CORE_DIAMETER_MM,
    gear_reduction: float = TRACTION_GEAR_REDUCTION,
) -> float:
    """Convert NEMA-17 traction motor RPM to linear filament pull speed (mm/s)."""
    if pull_rpm <= 0.0:
        return 0.0
    spool_rpm = pull_rpm / gear_reduction
    return (spool_rpm / 60.0) * (math.pi * spool_core_diameter_mm)


def pull_speed_mm_s_to_rpm(
    pull_speed_mm_s: float,
    *,
    spool_core_diameter_mm: float = SPOOL_CORE_DIAMETER_MM,
    gear_reduction: float = TRACTION_GEAR_REDUCTION,
) -> float:
    """Convert linear filament pull speed (mm/s) to NEMA-17 traction motor RPM."""
    if pull_speed_mm_s <= 0.0:
        return 0.0
    spool_circumference_mm = math.pi * spool_core_diameter_mm
    spool_rpm = (pull_speed_mm_s * 60.0) / spool_circumference_mm
    return spool_rpm * gear_reduction


def validate_ingest_url(
    url: str,
    *,
    allow_lan: bool = False,
    allow_remote_https: bool = False,
) -> str:
    """Validate Edge Daemon ingest URL fail-closed against SSRF and cleartext schemes."""
    return validate_printer_url(
        url,
        allow_lan=allow_lan,
        allow_remote_https=allow_remote_https,
    )


def compute_hmac_signature(
    secret: str | bytes,
    *,
    method: str,
    path: str,
    timestamp: str | int | float,
    body: bytes = b"",
) -> str:
    """Compute canonical RWUP v1 HMAC-SHA256 signature (`sha256=<64-hex>`)."""
    key_bytes = secret.encode("utf-8") if isinstance(secret, str) else bytes(secret)
    if not key_bytes:
        raise ValueError("HMAC secret must be non-empty")
    ts_str = str(timestamp).strip()
    if not ts_str:
        raise ValueError("HMAC timestamp must be non-empty")
    body_sha256 = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}\n{path}\n{ts_str}\n{body_sha256}".encode("utf-8")
    digest = hmac.new(key_bytes, canonical, hashlib.sha256).hexdigest()
    return f"{HMAC_SIGNATURE_PREFIX}{digest}"


def build_hmac_headers(
    secret: str | bytes,
    *,
    method: str,
    path: str,
    body: bytes = b"",
    timestamp: int | None = None,
) -> dict[str, str]:
    """Build `X-RWC-Timestamp` and `X-RWC-Signature` headers for RWUP v1 HTTP requests."""
    ts_str = str(int(time.time()) if timestamp is None else int(timestamp))
    sig = compute_hmac_signature(
        secret, method=method, path=path, timestamp=ts_str, body=body
    )
    return {
        "X-RWC-Timestamp": ts_str,
        "X-RWC-Signature": sig,
    }


def verify_hmac_signature(
    secret: str | bytes,
    *,
    method: str,
    path: str,
    timestamp_hdr: str | None,
    signature_hdr: str | None,
    body: bytes = b"",
    now_ts: float | None = None,
    replay_window_s: float = HMAC_REPLAY_WINDOW_S,
) -> tuple[bool, str, str]:
    """Constant-time verification of RWUP v1 HMAC-SHA256 headers with replay-window enforcement."""
    ts_raw = str(timestamp_hdr or "").strip()
    sig_raw = str(signature_hdr or "").strip()
    if not ts_raw or not sig_raw:
        return (
            False,
            "HMAC_AUTH_INCOMPLETE",
            "Both X-RWC-Timestamp and X-RWC-Signature headers are required",
        )
    if not _EPOCH_TS_RE.match(ts_raw):
        return (
            False,
            "HMAC_INVALID_TIMESTAMP",
            "X-RWC-Timestamp must be a finite Unix epoch number",
        )
    try:
        req_ts = float(ts_raw)
    except ValueError:
        return (
            False,
            "HMAC_INVALID_TIMESTAMP",
            "X-RWC-Timestamp must be a finite Unix epoch number",
        )
    if not math.isfinite(req_ts):
        return (
            False,
            "HMAC_INVALID_TIMESTAMP",
            "X-RWC-Timestamp must be a finite Unix epoch number",
        )
    cur_ts = time.time() if now_ts is None else float(now_ts)
    if abs(cur_ts - req_ts) > float(replay_window_s):
        return (
            False,
            "HMAC_TIMESTAMP_EXPIRED",
            f"X-RWC-Timestamp outside {int(replay_window_s)}s replay window",
        )
    if not sig_raw.startswith(HMAC_SIGNATURE_PREFIX):
        return (
            False,
            "HMAC_INVALID_SIGNATURE",
            "X-RWC-Signature must use sha256=<hex> format",
        )
    provided_hex = sig_raw[len(HMAC_SIGNATURE_PREFIX) :].lower()
    if not _HEX64_RE.match(provided_hex):
        return (
            False,
            "HMAC_INVALID_SIGNATURE",
            "X-RWC-Signature digest must be 64 hex characters",
        )
    expected_sig = compute_hmac_signature(
        secret, method=method, path=path, timestamp=ts_raw, body=body
    )
    expected_hex = expected_sig[len(HMAC_SIGNATURE_PREFIX) :]
    if not hmac.compare_digest(
        expected_hex.encode("ascii"), provided_hex.encode("ascii")
    ):
        return False, "HMAC_INVALID_SIGNATURE", "HMAC signature verification failed"
    return True, "OK", "HMAC signature verified"


# ---------------------------------------------------------------------------
# Injectable Serial Transports (Stream, Mock, Lazy PySerial)
# ---------------------------------------------------------------------------


class SerialTransport(abc.ABC):
    """Abstract line-oriented USB-serial transport for RWC Filament-0."""

    @property
    @abc.abstractmethod
    def is_open(self) -> bool:
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def port_name(self) -> str:
        raise NotImplementedError

    @abc.abstractmethod
    def readline(self, max_bytes: int = MAX_SERIAL_LINE_BYTES) -> bytes:
        """Read one newline-terminated frame up to `max_bytes` (returns b'' on EOF/timeout)."""
        raise NotImplementedError

    @abc.abstractmethod
    def write(self, data: bytes) -> int:
        """Write raw command bytes to the serial stream (must be safe for lock-free ESTOP)."""
        raise NotImplementedError

    @abc.abstractmethod
    def flush(self) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def close(self) -> None:
        raise NotImplementedError

    def __enter__(self) -> SerialTransport:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


class StreamSerialTransport(SerialTransport):
    """Pure-stdlib transport wrapping injected file-like RX/TX streams (e.g. `io.BytesIO`)."""

    def __init__(
        self,
        rx_stream: Any,
        tx_stream: Any | None = None,
        *,
        port_name: str = "stream://injected",
    ) -> None:
        self._rx = rx_stream
        self._tx = tx_stream if tx_stream is not None else io.BytesIO()
        self._port_name = str(port_name)
        self._open = True
        self.tx_history: list[bytes] = []

    @property
    def is_open(self) -> bool:
        return self._open

    @property
    def port_name(self) -> str:
        return self._port_name

    def readline(self, max_bytes: int = MAX_SERIAL_LINE_BYTES) -> bytes:
        if not self._open:
            raise SerialTransportError("StreamSerialTransport is closed")
        limit = max(1, int(max_bytes))
        raw = self._rx.readline(limit + 1)
        if isinstance(raw, str):
            data = raw.encode("utf-8", errors="replace")
        elif isinstance(raw, (bytes, bytearray)):
            data = bytes(raw)
        else:
            raise SerialTransportError(
                f"Injected rx_stream.readline() returned unsupported type {type(raw).__name__}"
            )
        # If an oversized line was truncated mid-frame, drain the rest up to '\n'
        # in bounded chunks so the next readline() starts cleanly at the next frame.
        if len(data) > limit and not data.endswith(b"\n"):
            while True:
                extra = self._rx.readline(limit)
                if not extra:
                    break
                extra_b = (
                    extra.encode("utf-8", errors="replace")
                    if isinstance(extra, str)
                    else bytes(extra)
                )
                if extra_b.endswith(b"\n"):
                    break
        return data

    def write(self, data: bytes) -> int:
        if not self._open:
            raise SerialTransportError("StreamSerialTransport is closed")
        payload = bytes(data)
        self.tx_history.append(payload)
        if isinstance(self._tx, io.TextIOBase):
            written = self._tx.write(payload.decode("utf-8", errors="replace"))
        else:
            written = self._tx.write(payload)
        return int(written) if isinstance(written, int) else len(payload)

    def flush(self) -> None:
        if self._open and hasattr(self._tx, "flush"):
            self._tx.flush()

    def close(self) -> None:
        self._open = False


class MockSerialTransport(SerialTransport):
    """Deterministic in-memory mock transport for unit tests and `--demo-sim`."""

    def __init__(
        self,
        initial_lines: list[str | bytes | dict[str, Any]] | None = None,
        *,
        port_name: str = "mock://filament0",
        on_write: Any | None = None,
    ) -> None:
        self._port_name = str(port_name)
        self._open = True
        self._rx_queue: deque[bytes] = deque()
        self._tx_log: list[bytes] = []
        self._on_write = on_write
        for item in initial_lines or ():
            if isinstance(item, dict):
                self.push_frame(item)
            else:
                self.push_raw_line(item)

    @property
    def is_open(self) -> bool:
        return self._open

    @property
    def port_name(self) -> str:
        return self._port_name

    @property
    def tx_log(self) -> list[bytes]:
        return list(self._tx_log)

    @property
    def tx_commands(self) -> list[str]:
        return [chunk.decode("utf-8", errors="replace") for chunk in self._tx_log]

    def push_frame(self, payload: dict[str, Any]) -> None:
        encoded = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        self._rx_queue.append(encoded)

    def push_raw_line(self, line: str | bytes) -> None:
        raw = line.encode("utf-8") if isinstance(line, str) else bytes(line)
        if not raw.endswith(b"\n"):
            raw += b"\n"
        self._rx_queue.append(raw)

    def readline(self, max_bytes: int = MAX_SERIAL_LINE_BYTES) -> bytes:
        if not self._open:
            raise SerialTransportError("MockSerialTransport is closed")
        if not self._rx_queue:
            return b""
        return self._rx_queue.popleft()

    def write(self, data: bytes) -> int:
        if not self._open:
            raise SerialTransportError("MockSerialTransport is closed")
        payload = bytes(data)
        # Lock-free atomic append on CPython list for immediate ESTOP visibility
        self._tx_log.append(payload)
        if self._on_write is not None:
            self._on_write(payload)
        return len(payload)

    def flush(self) -> None:
        return

    def close(self) -> None:
        self._open = False


class PySerialTransport(SerialTransport):
    """Hardware USB-serial transport with lazy `pyserial` import for `/dev/tty.*` ports."""

    def __init__(
        self,
        port: str,
        *,
        baudrate: int = DEFAULT_BAUDRATE,
        timeout_s: float = 1.0,
    ) -> None:
        clean_port = str(port or "").strip()
        if (
            not clean_port
            or len(clean_port) > 256
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in clean_port)
        ):
            raise SerialTransportError(f"Invalid serial port path: {port!r}")
        if (
            isinstance(baudrate, bool)
            or not isinstance(baudrate, int)
            or not (1200 <= baudrate <= 4_000_000)
        ):
            raise SerialTransportError(
                f"Invalid baudrate {baudrate!r}; expected integer in [1200, 4000000]"
            )
        if (
            isinstance(timeout_s, bool)
            or not isinstance(timeout_s, (int, float))
            or not math.isfinite(float(timeout_s))
            or float(timeout_s) <= 0.0
        ):
            raise SerialTransportError(f"Invalid timeout_s: {timeout_s!r}")

        try:
            import serial  # type: ignore[import-not-found]
        except ImportError as exc:
            raise SerialTransportError(
                "pyserial is required for hardware serial ports (/dev/tty.*). "
                "Install with 'pip install pyserial' or inject MockSerialTransport/StreamSerialTransport."
            ) from exc

        self._port_name = clean_port
        try:
            self._ser = serial.Serial(
                port=clean_port,
                baudrate=baudrate,
                timeout=float(timeout_s),
                write_timeout=float(timeout_s),
            )
        except Exception as exc:  # noqa: BLE001
            raise SerialTransportError(
                f"Failed to open serial port {clean_port!r}: {type(exc).__name__}: {exc}"
            ) from exc

    @property
    def is_open(self) -> bool:
        return bool(getattr(self._ser, "is_open", False))

    @property
    def port_name(self) -> str:
        return self._port_name

    def readline(self, max_bytes: int = MAX_SERIAL_LINE_BYTES) -> bytes:
        if not self.is_open:
            raise SerialTransportError(f"Serial port {self._port_name!r} is closed")
        limit = max(1, int(max_bytes))
        data = bytes(self._ser.read_until(b"\n", size=limit + 1))
        if len(data) > limit and not data.endswith(b"\n"):
            while True:
                extra = bytes(self._ser.read_until(b"\n", size=limit))
                if not extra or extra.endswith(b"\n"):
                    break
        return data

    def write(self, data: bytes) -> int:
        if not self.is_open:
            raise SerialTransportError(f"Serial port {self._port_name!r} is closed")
        written = self._ser.write(bytes(data))
        return int(written) if isinstance(written, int) else len(data)

    def flush(self) -> None:
        if self.is_open:
            self._ser.flush()

    def close(self) -> None:
        if self.is_open:
            self._ser.close()


# ---------------------------------------------------------------------------
# Telemetry Frame Model & Parser (2 Hz NDJSON)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Filament0TelemetryFrame:
    """Validated 2 Hz telemetry frame emitted by RWC Filament-0 firmware."""

    temp_primary_c: float
    temp_secondary_c: float
    target_temp_c: float
    heater_pwm: float
    fan_pwm: float
    diameter_mm: float
    pull_rpm: float
    mode: str
    estop_latched: bool
    estop_reason: str | None
    bus_voltage_v: float
    received_epoch: float = field(default_factory=time.time)
    pull_speed_mm_s: float | None = None
    uptime_ms: int | None = None

    def __post_init__(self) -> None:
        if self.pull_speed_mm_s is None:
            object.__setattr__(
                self, "pull_speed_mm_s", round(pull_rpm_to_speed_mm_s(self.pull_rpm), 4)
            )

    @property
    def avg_temp_c(self) -> float:
        return 0.5 * (self.temp_primary_c + self.temp_secondary_c)

    @property
    def temp_delta_c(self) -> float:
        return abs(self.temp_primary_c - self.temp_secondary_c)

    @property
    def diameter_deviation_mm(self) -> float:
        return self.diameter_mm - TARGET_DIAMETER_MM

    @property
    def diameter_in_spec(self) -> bool:
        return SPEC_DIAMETER_MIN_MM <= self.diameter_mm <= SPEC_DIAMETER_MAX_MM

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _reject_json_constant(token: str) -> Any:
    raise TelemetryParseError(f"Non-finite JSON constant not allowed: {token!r}")


def _pick_field(obj: dict[str, Any], primary: str, *aliases: str) -> tuple[bool, Any]:
    if primary in obj:
        return True, obj[primary]
    for alias in aliases:
        if alias in obj:
            return True, obj[alias]
    return False, None


def is_command_ack_payload(obj: Any) -> bool:
    """Return True if parsed JSON is a firmware command ACK line rather than telemetry."""
    return (
        isinstance(obj, dict)
        and "ok" in obj
        and "cmd" in obj
        and "temp_primary_c" not in obj
    )


def parse_telemetry_line(
    raw_line: str | bytes,
    *,
    received_epoch: float | None = None,
) -> Filament0TelemetryFrame:
    """Parse and strictly validate one newline-delimited JSON frame from Filament-0 firmware."""
    if isinstance(raw_line, (bytes, bytearray)):
        if len(raw_line) > MAX_SERIAL_LINE_BYTES:
            raise TelemetryParseError(
                f"Serial telemetry line exceeds {MAX_SERIAL_LINE_BYTES} bytes"
            )
        try:
            text = bytes(raw_line).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise TelemetryParseError(f"Invalid UTF-8 serial frame: {exc}") from exc
    elif isinstance(raw_line, str):
        if len(raw_line.encode("utf-8")) > MAX_SERIAL_LINE_BYTES:
            raise TelemetryParseError(
                f"Serial telemetry line exceeds {MAX_SERIAL_LINE_BYTES} bytes"
            )
        text = raw_line
    else:
        raise TelemetryParseError(
            f"Telemetry line must be str or bytes, got {type(raw_line).__name__}"
        )

    stripped = text.strip()
    if not stripped:
        raise TelemetryParseError("Empty telemetry line")

    try:
        obj = json.loads(stripped, parse_constant=_reject_json_constant)
    except json.JSONDecodeError as exc:
        raise TelemetryParseError(f"Malformed JSON telemetry line: {exc}") from exc

    if not isinstance(obj, dict):
        raise TelemetryParseError(
            f"Telemetry JSON must be an object, got {type(obj).__name__}"
        )

    has_t1, raw_t1 = _pick_field(obj, "temp_primary_c")
    has_t2, raw_t2 = _pick_field(obj, "temp_secondary_c", "temp_redundant_c")
    has_target, raw_target = _pick_field(obj, "target_temp_c", "nozzle_target_c")
    has_heater, raw_heater = _pick_field(obj, "heater_pwm")
    has_fan, raw_fan = _pick_field(obj, "fan_pwm", "cooling_fan_pwm")
    has_diam, raw_diam = _pick_field(obj, "diameter_mm")
    has_rpm, raw_rpm = _pick_field(obj, "pull_rpm")
    has_speed, raw_speed = _pick_field(obj, "pull_speed_mm_s")
    has_mode, raw_mode = _pick_field(obj, "mode")
    has_estop, raw_estop = _pick_field(obj, "estop_latched")
    has_reason, raw_reason = _pick_field(obj, "estop_reason")
    has_vbus, raw_vbus = _pick_field(obj, "bus_voltage_v", "supply_voltage_v")

    missing: list[str] = []
    if not has_t1:
        missing.append("temp_primary_c")
    if not has_t2:
        missing.append("temp_secondary_c")
    if not has_target:
        missing.append("target_temp_c")
    if not has_heater:
        missing.append("heater_pwm")
    if not has_fan:
        missing.append("fan_pwm")
    if not has_diam:
        missing.append("diameter_mm")
    if not has_rpm and not has_speed:
        missing.append("pull_rpm")
    if not has_mode:
        missing.append("mode")
    if not has_estop:
        missing.append("estop_latched")
    if not has_reason and raw_estop is True:
        missing.append("estop_reason")
    if not has_vbus:
        missing.append("bus_voltage_v")
    if missing:
        raise TelemetryParseError(
            f"Missing required telemetry fields: {', '.join(missing)}"
        )

    temp_primary_c = _finite_number(
        raw_t1, field_name="temp_primary_c", min_val=-50.0, max_val=500.0
    )
    temp_secondary_c = _finite_number(
        raw_t2, field_name="temp_secondary_c", min_val=-50.0, max_val=500.0
    )
    target_temp_c = _finite_number(
        raw_target, field_name="target_temp_c", min_val=0.0, max_val=300.0
    )
    heater_pwm = _finite_number(
        raw_heater, field_name="heater_pwm", min_val=0.0, max_val=1.0
    )
    fan_pwm = _finite_number(raw_fan, field_name="fan_pwm", min_val=0.0, max_val=1.0)
    diameter_mm = _finite_number(
        raw_diam, field_name="diameter_mm", min_val=0.0, max_val=5.0
    )
    bus_voltage_v = _finite_number(
        raw_vbus, field_name="bus_voltage_v", min_val=0.0, max_val=500.0
    )

    if has_rpm:
        pull_rpm = _finite_number(
            raw_rpm, field_name="pull_rpm", min_val=0.0, max_val=500.0
        )
        pull_speed_mm_s = (
            _finite_number(
                raw_speed, field_name="pull_speed_mm_s", min_val=0.0, max_val=500.0
            )
            if has_speed
            else round(pull_rpm_to_speed_mm_s(pull_rpm), 4)
        )
    else:
        pull_speed_mm_s = _finite_number(
            raw_speed, field_name="pull_speed_mm_s", min_val=0.0, max_val=500.0
        )
        pull_rpm = round(pull_speed_mm_s_to_rpm(pull_speed_mm_s), 4)

    if not isinstance(raw_mode, str) or not _sanitize_text(raw_mode, max_len=64):
        raise TelemetryParseError(f"mode must be a non-empty string, got {raw_mode!r}")
    mode = _sanitize_text(raw_mode, max_len=64)

    if not isinstance(raw_estop, bool):
        raise TelemetryParseError(
            f"estop_latched must be a boolean, got {raw_estop!r}"
        )

    if raw_reason is None:
        estop_reason: str | None = None
    elif isinstance(raw_reason, str):
        cleaned_reason = _sanitize_text(raw_reason, max_len=160)
        estop_reason = cleaned_reason or None
    else:
        raise TelemetryParseError(
            f"estop_reason must be string or null, got {raw_reason!r}"
        )

    uptime_ms: int | None = None
    if "uptime_ms" in obj and obj["uptime_ms"] is not None:
        raw_up = obj["uptime_ms"]
        if isinstance(raw_up, bool) or not isinstance(raw_up, int) or raw_up < 0:
            raise TelemetryParseError(
                f"uptime_ms must be a non-negative integer, got {raw_up!r}"
            )
        uptime_ms = raw_up

    ts = float(received_epoch) if received_epoch is not None else time.time()
    return Filament0TelemetryFrame(
        temp_primary_c=temp_primary_c,
        temp_secondary_c=temp_secondary_c,
        target_temp_c=target_temp_c,
        heater_pwm=heater_pwm,
        fan_pwm=fan_pwm,
        diameter_mm=diameter_mm,
        pull_rpm=pull_rpm,
        mode=mode,
        estop_latched=raw_estop,
        estop_reason=estop_reason,
        bus_voltage_v=bus_voltage_v,
        received_epoch=ts,
        pull_speed_mm_s=pull_speed_mm_s,
        uptime_ms=uptime_ms,
    )


# ---------------------------------------------------------------------------
# Host-Side Independent Safety Supervisor (Fail-Closed)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SafetyThresholds:
    """Fail-closed electrical, thermal, and diameter thresholds for host supervision."""

    max_bus_voltage_v: float = HARD_MAX_BUS_VOLTAGE_V
    max_temp_c: float = HARD_MAX_TEMP_C
    max_thermistor_delta_c: float = HARD_MAX_THERMISTOR_DELTA_C
    min_valid_temp_c: float = HARD_MIN_VALID_TEMP_C
    reset_max_temp_c: float = HARD_RESET_MAX_TEMP_C
    target_diameter_mm: float = TARGET_DIAMETER_MM
    diameter_alert_threshold_mm: float = DIAMETER_ALERT_THRESHOLD_MM
    diameter_alert_consecutive_frames: int = DIAMETER_ALERT_CONSECUTIVE_FRAMES

    def __post_init__(self) -> None:
        if not (1.0 <= self.max_bus_voltage_v <= HARD_MAX_BUS_VOLTAGE_V):
            raise ValueError(
                f"max_bus_voltage_v must be in [1.0, {HARD_MAX_BUS_VOLTAGE_V}], got {self.max_bus_voltage_v}"
            )
        if not (50.0 <= self.max_temp_c <= HARD_MAX_TEMP_C):
            raise ValueError(
                f"max_temp_c must be in [50.0, {HARD_MAX_TEMP_C}], got {self.max_temp_c}"
            )
        if not (1.0 <= self.max_thermistor_delta_c <= HARD_MAX_THERMISTOR_DELTA_C):
            raise ValueError(
                f"max_thermistor_delta_c must be in [1.0, {HARD_MAX_THERMISTOR_DELTA_C}]"
            )
        if not (HARD_MIN_VALID_TEMP_C <= self.min_valid_temp_c < self.reset_max_temp_c):
            raise ValueError(
                f"min_valid_temp_c must be in [{HARD_MIN_VALID_TEMP_C}, {self.reset_max_temp_c})"
            )
        if not (self.min_valid_temp_c < self.reset_max_temp_c <= HARD_RESET_MAX_TEMP_C):
            raise ValueError(
                f"reset_max_temp_c must be <= {HARD_RESET_MAX_TEMP_C}, got {self.reset_max_temp_c}"
            )
        if self.diameter_alert_threshold_mm <= 0.0:
            raise ValueError("diameter_alert_threshold_mm must be positive")
        if (
            isinstance(self.diameter_alert_consecutive_frames, bool)
            or self.diameter_alert_consecutive_frames < 1
        ):
            raise ValueError("diameter_alert_consecutive_frames must be >= 1")


@dataclass
class SupervisionDecision:
    """Per-frame outcome of independent host-side safety supervision."""

    ok: bool
    estop_triggered: bool
    estop_latched: bool
    host_estop_latched: bool
    firmware_estop_latched: bool
    estop_reason: str | None
    faults: list[str]
    alerts: list[str]
    diameter_alert_active: bool
    diameter_out_of_spec_streak: int
    commands_sent: list[str]
    reset_allowed: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Filament0SafetySupervisor:
    """Host-side independent fail-closed safety supervisor for RWC Filament-0.

    Monitors every telemetry frame independently of firmware state and issues a
    lock-free `ESTOP\\n` command immediately upon over-voltage (`> 48.0V`),
    over-temperature (`> 265.0C`), dual-thermistor delta (`> 12.0C`), or open
    thermistor (`< 5.0C`). Sustained diameter excursions (`|d - 1.75| > 0.12 mm`
    for `>= 10` consecutive frames) raise a warning/pause alert.
    """

    def __init__(
        self,
        transport: SerialTransport | None = None,
        *,
        thresholds: SafetyThresholds | None = None,
        send_pause_on_diameter_alert: bool = True,
    ) -> None:
        self._transport = transport
        self.thresholds = thresholds or SafetyThresholds()
        self.send_pause_on_diameter_alert = bool(send_pause_on_diameter_alert)
        self._state_lock = threading.Lock()
        self._host_estop_latched: bool = False
        self._firmware_estop_latched: bool = False
        self._estop_reason: str | None = None
        self._diameter_out_of_spec_streak: int = 0
        self._diameter_alert_active: bool = False
        self._last_frame: Filament0TelemetryFrame | None = None
        self._estop_commands_sent: int = 0
        self._pause_commands_sent: int = 0
        self._event_history: deque[dict[str, Any]] = deque(maxlen=64)

    @property
    def event_history(self) -> list[dict[str, Any]]:
        with self._state_lock:
            return list(self._event_history)

    @property
    def host_estop_latched(self) -> bool:
        return self._host_estop_latched

    @property
    def firmware_estop_latched(self) -> bool:
        return self._firmware_estop_latched

    @property
    def estop_latched(self) -> bool:
        return self._host_estop_latched or self._firmware_estop_latched

    @property
    def estop_reason(self) -> str | None:
        return self._estop_reason

    @property
    def diameter_alert_active(self) -> bool:
        return self._diameter_alert_active

    @property
    def diameter_out_of_spec_streak(self) -> int:
        return self._diameter_out_of_spec_streak

    @property
    def last_frame(self) -> Filament0TelemetryFrame | None:
        return self._last_frame

    @property
    def estop_commands_sent(self) -> int:
        return self._estop_commands_sent

    @property
    def pause_commands_sent(self) -> int:
        return self._pause_commands_sent

    @property
    def active_alerts(self) -> list[str]:
        alerts: list[str] = []
        if self._estop_reason:
            alerts.append(self._estop_reason)
        if self._diameter_alert_active:
            alerts.append(ALERT_DIAMETER_OUT_OF_SPEC)
        return alerts

    def _write_command_lock_free(self, payload: bytes) -> bool:
        """Issue serial command without acquiring telemetry or session locks."""
        transport = self._transport
        if transport is None or not transport.is_open:
            return False
        transport.write(payload)
        transport.flush()
        return True

    def send_estop_lock_free(self, reason: str = ESTOP_MANUAL) -> dict[str, Any]:
        """Immediately dispatch lock-free `ESTOP\\n` over serial and latch host E-STOP."""
        clean_reason = _sanitize_text(str(reason or ESTOP_MANUAL), max_len=160) or ESTOP_MANUAL
        self._host_estop_latched = True
        if self._estop_reason is None:
            self._estop_reason = clean_reason
        dispatched = False
        error: str | None = None
        try:
            dispatched = self._write_command_lock_free(CMD_ESTOP)
            if dispatched:
                self._estop_commands_sent += 1
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
        if dispatched:
            self._event_history.append(
                {
                    "event": "estop_dispatched",
                    "reason": self._estop_reason,
                    "timestamp": utc_iso(),
                }
            )
        return {
            "ok": dispatched or self._transport is None,
            "dispatched": dispatched,
            "command_sent": "ESTOP\n" if dispatched else None,
            "estop_latched": True,
            "reason": self._estop_reason,
            "timestamp": utc_iso(),
            "error": error,
        }

    def can_reset_estop(
        self, frame: Filament0TelemetryFrame | None = None
    ) -> tuple[bool, list[str]]:
        """Evaluate fail-closed safety preconditions for clearing E-STOP."""
        target = frame if frame is not None else self._last_frame
        if target is None:
            return False, ["no_telemetry_frame_received"]

        reasons: list[str] = []
        t1 = target.temp_primary_c
        t2 = target.temp_secondary_c
        if not (math.isfinite(t1) and math.isfinite(t2)):
            reasons.append("non_finite_thermistor_reading")
        else:
            if (
                t1 < self.thresholds.min_valid_temp_c
                or t2 < self.thresholds.min_valid_temp_c
            ):
                reasons.append("open_thermistor_below_min_valid_temp")
            if (
                t1 >= self.thresholds.reset_max_temp_c
                or t2 >= self.thresholds.reset_max_temp_c
            ):
                reasons.append(
                    f"thermistors_not_cooled_below_{self.thresholds.reset_max_temp_c:.1f}c"
                )
            if abs(t1 - t2) > self.thresholds.max_thermistor_delta_c:
                reasons.append(
                    f"thermistor_delta_exceeds_{self.thresholds.max_thermistor_delta_c:.1f}c"
                )
        if not math.isfinite(target.bus_voltage_v) or (
            target.bus_voltage_v > self.thresholds.max_bus_voltage_v
        ):
            reasons.append(
                f"bus_voltage_exceeds_{self.thresholds.max_bus_voltage_v:.1f}v"
            )
        return len(reasons) == 0, reasons

    def evaluate(self, frame: Filament0TelemetryFrame) -> SupervisionDecision:
        """Independently supervise one telemetry frame and dispatch safety commands."""
        th = self.thresholds
        faults: list[str] = []
        alerts: list[str] = []
        commands_sent: list[str] = []

        # 1) Electrical <= 48.0V DC envelope
        if frame.bus_voltage_v > th.max_bus_voltage_v:
            faults.append(ESTOP_OVERVOLTAGE)

        # 2) Open/shorted thermistor (< 5.0 C)
        if min(frame.temp_primary_c, frame.temp_secondary_c) < th.min_valid_temp_c:
            faults.append(ESTOP_OPEN_THERMISTOR)

        # 3) Hard over-temperature (> 265.0 C)
        if max(frame.temp_primary_c, frame.temp_secondary_c) > th.max_temp_c:
            faults.append(ESTOP_OVERTEMP)

        # 4) Dual-thermistor disagreement (> 12.0 C)
        if abs(frame.temp_primary_c - frame.temp_secondary_c) > th.max_thermistor_delta_c:
            faults.append(ESTOP_SENSOR_DISAGREE)

        estop_triggered = False
        if faults:
            already_latched_and_safe = (
                self._host_estop_latched
                and frame.estop_latched
                and frame.heater_pwm <= 0.0
            )
            self._host_estop_latched = True
            if self._estop_reason is None:
                self._estop_reason = faults[0]
            if not already_latched_and_safe:
                receipt = self.send_estop_lock_free(faults[0])
                estop_triggered = True
                if receipt.get("command_sent"):
                    commands_sent.append(str(receipt["command_sent"]))

        with self._state_lock:
            self._last_frame = frame
            if frame.estop_latched:
                self._firmware_estop_latched = True
                if self._estop_reason is None and frame.estop_reason:
                    self._estop_reason = frame.estop_reason

            # 5) Sustained diameter out-of-spec check (|d - 1.75| > 0.12 for >= 10 frames)
            idle_unloaded = (
                frame.diameter_mm == 0.0
                and frame.pull_rpm == 0.0
                and frame.mode.lower() in ("idle", "standby", "cooldown")
            )
            should_send_pause = False
            if idle_unloaded:
                self._diameter_out_of_spec_streak = 0
                self._diameter_alert_active = False
            elif (
                abs(frame.diameter_mm - th.target_diameter_mm)
                > th.diameter_alert_threshold_mm
            ):
                self._diameter_out_of_spec_streak += 1
                if (
                    self._diameter_out_of_spec_streak
                    >= th.diameter_alert_consecutive_frames
                ):
                    was_active = self._diameter_alert_active
                    self._diameter_alert_active = True
                    alerts.append(ALERT_DIAMETER_OUT_OF_SPEC)
                    if (
                        not was_active
                        and not self.estop_latched
                        and self.send_pause_on_diameter_alert
                    ):
                        should_send_pause = True
            else:
                self._diameter_out_of_spec_streak = 0
                self._diameter_alert_active = False

            streak_snap = self._diameter_out_of_spec_streak
            diam_alert_snap = self._diameter_alert_active
            estop_reason_snap = self._estop_reason

        if should_send_pause:
            if self._write_command_lock_free(CMD_PAUSE):
                self._pause_commands_sent += 1
                commands_sent.append("PAUSE\n")

        if faults:
            alerts = list(dict.fromkeys([*faults, *alerts]))

        reset_allowed, _ = self.can_reset_estop(frame)
        return SupervisionDecision(
            ok=not self.estop_latched and not diam_alert_snap,
            estop_triggered=estop_triggered,
            estop_latched=self.estop_latched,
            host_estop_latched=self._host_estop_latched,
            firmware_estop_latched=self._firmware_estop_latched,
            estop_reason=estop_reason_snap,
            faults=faults,
            alerts=alerts,
            diameter_alert_active=diam_alert_snap,
            diameter_out_of_spec_streak=streak_snap,
            commands_sent=commands_sent,
            reset_allowed=reset_allowed,
        )

    def reset_estop(
        self,
        *,
        confirm: bool = False,
        frame: Filament0TelemetryFrame | None = None,
    ) -> dict[str, Any]:
        """Fail-closed E-STOP reset gate.

        Refuses to send `RESET_ESTOP CONFIRM\\n` unless `confirm is True`, both
        thermistors are valid and cooled `< 50.0 C` (`>= 5.0 C`), within
        `<= 12.0 C` of each other, and `bus_voltage_v <= 48.0 V`.
        """
        if confirm is not True:
            return {
                "ok": False,
                "code": "RESET_UNCONFIRMED",
                "command_sent": None,
                "estop_latched": self.estop_latched,
                "reasons": ["confirm_must_be_true"],
            }

        allowed, reasons = self.can_reset_estop(frame)
        if not allowed:
            return {
                "ok": False,
                "code": "RESET_INTERLOCK_BLOCKED",
                "command_sent": None,
                "estop_latched": self.estop_latched,
                "reasons": reasons,
            }

        dispatched = False
        if self._transport is not None:
            dispatched = self._write_command_lock_free(CMD_RESET_ESTOP_CONFIRM)
            if not dispatched:
                return {
                    "ok": False,
                    "code": "RESET_TRANSPORT_CLOSED",
                    "command_sent": None,
                    "estop_latched": self.estop_latched,
                    "reasons": ["serial_transport_closed"],
                }

        with self._state_lock:
            self._host_estop_latched = False
            self._firmware_estop_latched = False
            self._estop_reason = None
            self._diameter_alert_active = False
            self._diameter_out_of_spec_streak = 0

        return {
            "ok": True,
            "code": "RESET_SENT",
            "command_sent": "RESET_ESTOP CONFIRM\n" if dispatched else None,
            "estop_latched": False,
            "reasons": [],
        }

    def build_estop_receipt(
        self,
        *,
        device_id: str = "filament0",
        timestamp: float | None = None,
    ) -> dict[str, Any]:
        """Build an RWUP v1 `EstopReceipt` matching `schemas/rwc-edge-uns.v1.schema.json`."""
        dev = validate_uns_segment(device_id, field_name="device_id")
        latched = self.estop_latched
        reason = self._estop_reason or "standby"
        state = "confirmed" if latched else "standby"
        return {
            "ok": True,
            "estop_latched": latched,
            "partial_failure": False,
            "reason": reason[:160],
            "timestamp": utc_iso(timestamp),
            "receipts": [
                {
                    "ok": True,
                    "device_id": dev,
                    "state": state,
                    "latched": latched,
                    "backend_receipt": {
                        "host_estop_latched": self._host_estop_latched,
                        "firmware_estop_latched": self._firmware_estop_latched,
                        "estop_commands_sent": self._estop_commands_sent,
                    },
                }
            ],
        }


# ---------------------------------------------------------------------------
# Rolling Session Quality Logger (1.75 +/- 0.05 mm Metrology & Yield)
# ---------------------------------------------------------------------------


class Filament0QualityLogger:
    """Computes rolling filament diameter quality metrics and yield estimates."""

    def __init__(
        self,
        *,
        window_size: int = 120,
        nominal_dt_s: float = DEFAULT_FRAME_DT_S,
        spec_min_mm: float = SPEC_DIAMETER_MIN_MM,
        spec_max_mm: float = SPEC_DIAMETER_MAX_MM,
        meters_per_pet_bottle: float = METERS_PER_PET_BOTTLE,
    ) -> None:
        if isinstance(window_size, bool) or window_size < 1:
            raise ValueError(f"window_size must be integer >= 1, got {window_size!r}")
        if nominal_dt_s <= 0.0 or not math.isfinite(nominal_dt_s):
            raise ValueError(f"nominal_dt_s must be positive finite, got {nominal_dt_s!r}")
        if spec_min_mm >= spec_max_mm:
            raise ValueError("spec_min_mm must be < spec_max_mm")
        if meters_per_pet_bottle <= 0.0 or not math.isfinite(meters_per_pet_bottle):
            raise ValueError("meters_per_pet_bottle must be positive finite")

        self.window_size = window_size
        self.nominal_dt_s = float(nominal_dt_s)
        self.spec_min_mm = float(spec_min_mm)
        self.spec_max_mm = float(spec_max_mm)
        self.meters_per_pet_bottle = float(meters_per_pet_bottle)

        self._lock = threading.Lock()
        self._window: deque[float] = deque(maxlen=window_size)
        self._total_samples: int = 0
        self._total_in_spec: int = 0
        self._produced_meters: float = 0.0
        self._pet_produced_meters: float = 0.0
        self._last_epoch: float | None = None
        self._last_uptime_ms: int | None = None

    def _compute_step_dt_s(
        self, frame: Filament0TelemetryFrame, explicit_dt_s: float | None
    ) -> float:
        if explicit_dt_s is not None:
            return max(0.0, float(explicit_dt_s))
        if (
            frame.uptime_ms is not None
            and self._last_uptime_ms is not None
            and 0 < (frame.uptime_ms - self._last_uptime_ms) <= 10_000
        ):
            return (frame.uptime_ms - self._last_uptime_ms) / 1000.0
        if self._last_epoch is not None:
            delta = frame.received_epoch - self._last_epoch
            if 0.05 <= delta <= 10.0:
                return delta
        return self.nominal_dt_s

    def record(
        self, frame: Filament0TelemetryFrame, *, dt_s: float | None = None
    ) -> dict[str, Any]:
        """Record one validated telemetry frame and return updated quality summary."""
        with self._lock:
            step_dt = self._compute_step_dt_s(frame, dt_s)
            self._last_epoch = frame.received_epoch
            self._last_uptime_ms = frame.uptime_ms

            if frame.diameter_mm > 0.0:
                self._window.append(frame.diameter_mm)
                self._total_samples += 1
                if self.spec_min_mm <= frame.diameter_mm <= self.spec_max_mm:
                    self._total_in_spec += 1

            if not frame.estop_latched and frame.pull_rpm > 0.0:
                speed_mm_s = (
                    frame.pull_speed_mm_s
                    if frame.pull_speed_mm_s is not None
                    else pull_rpm_to_speed_mm_s(frame.pull_rpm)
                )
                delta_m = (speed_mm_s * step_dt) / 1000.0
                self._produced_meters += delta_m
                if "pla" not in frame.mode.lower():
                    self._pet_produced_meters += delta_m

            return self._snapshot_unlocked()

    def _snapshot_unlocked(self) -> dict[str, Any]:
        n = len(self._window)
        if n == 0:
            mean_mm: float | None = None
            std_mm: float | None = None
            in_spec_pct: float | None = None
            min_mm: float | None = None
            max_mm: float | None = None
        else:
            mean_val = sum(self._window) / n
            variance = sum((d - mean_val) ** 2 for d in self._window) / n
            std_val = math.sqrt(variance)
            in_spec_count = sum(
                1 for d in self._window if self.spec_min_mm <= d <= self.spec_max_mm
            )
            mean_mm = round(mean_val, 4)
            std_mm = round(std_val, 4)
            in_spec_pct = round((100.0 * in_spec_count) / n, 2)
            min_mm = round(min(self._window), 4)
            max_mm = round(max(self._window), 4)

        total_in_spec_pct = (
            round((100.0 * self._total_in_spec) / self._total_samples, 2)
            if self._total_samples > 0
            else None
        )
        return {
            "window_size": self.window_size,
            "window_samples": n,
            "total_samples": self._total_samples,
            "spec_range_mm": [self.spec_min_mm, self.spec_max_mm],
            "diameter_mean_mm": mean_mm,
            "diameter_std_mm": std_mm,
            "diameter_min_mm": min_mm,
            "diameter_max_mm": max_mm,
            "in_spec_pct": in_spec_pct,
            "total_in_spec_pct": total_in_spec_pct,
            "estimated_produced_meters": round(self._produced_meters, 4),
            "pet_bottles_processed": round(
                self._pet_produced_meters / self.meters_per_pet_bottle, 4
            ),
        }

    def summary(self) -> dict[str, Any]:
        """Return current rolling diameter statistics and yield metrics."""
        with self._lock:
            return self._snapshot_unlocked()


# ---------------------------------------------------------------------------
# Strict RWUP v1 UNS Topic Publisher (`schemas/rwc-edge-uns.v1.schema.json`)
# ---------------------------------------------------------------------------


def to_rwup_uns_topics(
    frame: Filament0TelemetryFrame,
    *,
    site: str = "lab0",
    cell: str = "fab1",
    device: str = "filament0",
    provenance: str = "OFFLINE_SIMULATION_ONLY",
    supervisor: Filament0SafetySupervisor | None = None,
    decision: SupervisionDecision | None = None,
    quality_metrics: dict[str, Any] | None = None,
    telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
    now_ts: float | None = None,
    include_core_channels: bool = False,
) -> dict[str, dict[str, Any]]:
    """Map a Filament-0 frame directly to `rwc/{site}/{cell}/filament0/{thermal|diameter|drive|safety}`.

    Every topic key and record conforms strictly to `schemas/rwc-edge-uns.v1.schema.json`.
    """
    s = validate_uns_segment(site, field_name="site")
    c = validate_uns_segment(cell, field_name="cell")
    d = validate_uns_segment(device, field_name="device")
    prov = _validate_provenance(provenance)
    ttl = _finite_number(
        telemetry_ttl_s, field_name="telemetry_ttl_s", min_val=5.0, max_val=86400.0
    )

    ts_now = float(now_ts) if now_ts is not None else time.time()
    age_s = round(max(0.0, ts_now - frame.received_epoch), 3)
    stale = age_s > ttl
    updated_at = utc_iso(frame.received_epoch)

    if decision is not None:
        estop_latched = decision.estop_latched
        host_estop_latched = decision.host_estop_latched
        firmware_estop_latched = decision.firmware_estop_latched
        estop_reason = decision.estop_reason
        diameter_alert_active = decision.diameter_alert_active
        streak = decision.diameter_out_of_spec_streak
        alerts = list(decision.alerts)
        reset_allowed = decision.reset_allowed
    elif supervisor is not None:
        estop_latched = supervisor.estop_latched or frame.estop_latched
        host_estop_latched = supervisor.host_estop_latched
        firmware_estop_latched = supervisor.firmware_estop_latched or frame.estop_latched
        estop_reason = supervisor.estop_reason or frame.estop_reason
        diameter_alert_active = supervisor.diameter_alert_active
        streak = supervisor.diameter_out_of_spec_streak
        alerts = supervisor.active_alerts
        reset_allowed, _ = supervisor.can_reset_estop(frame)
    else:
        estop_latched = frame.estop_latched
        host_estop_latched = False
        firmware_estop_latched = frame.estop_latched
        estop_reason = frame.estop_reason
        diameter_alert_active = False
        streak = 0
        alerts = [frame.estop_reason] if frame.estop_reason else []
        reset_allowed = (
            HARD_MIN_VALID_TEMP_C <= frame.temp_primary_c < HARD_RESET_MAX_TEMP_C
            and HARD_MIN_VALID_TEMP_C <= frame.temp_secondary_c < HARD_RESET_MAX_TEMP_C
            and frame.temp_delta_c <= HARD_MAX_THERMISTOR_DELTA_C
            and frame.bus_voltage_v <= HARD_MAX_BUS_VOLTAGE_V
        )

    qm = quality_metrics or {}
    speed_mm_s = (
        frame.pull_speed_mm_s
        if frame.pull_speed_mm_s is not None
        else pull_rpm_to_speed_mm_s(frame.pull_rpm)
    )

    def _record(payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "payload": payload,
            "updated_at": updated_at,
            "age_s": age_s,
            "stale": stale,
            "provenance": prov,
        }

    prefix = f"rwc/{s}/{c}/{d}"
    topics: dict[str, dict[str, Any]] = {
        f"{prefix}/thermal": _record(
            {
                "temp_primary_c": round(frame.temp_primary_c, 3),
                "temp_secondary_c": round(frame.temp_secondary_c, 3),
                "avg_temp_c": round(frame.avg_temp_c, 3),
                "target_temp_c": round(frame.target_temp_c, 3),
                "temp_delta_c": round(frame.temp_delta_c, 3),
                "heater_pwm": round(frame.heater_pwm, 4),
                "fan_pwm": round(frame.fan_pwm, 4),
                "hard_cutoff_temp_c": HARD_MAX_TEMP_C,
                "dual_thermistor_max_delta_c": HARD_MAX_THERMISTOR_DELTA_C,
            }
        ),
        f"{prefix}/diameter": _record(
            {
                "diameter_mm": round(frame.diameter_mm, 4),
                "target_diameter_mm": TARGET_DIAMETER_MM,
                "tolerance_mm": SPEC_DIAMETER_TOLERANCE_MM,
                "deviation_mm": round(frame.diameter_deviation_mm, 4),
                "in_spec": frame.diameter_in_spec,
                "out_of_spec_streak": streak,
                "diameter_mean_mm": qm.get("diameter_mean_mm"),
                "diameter_std_mm": qm.get("diameter_std_mm"),
                "in_spec_pct": qm.get("in_spec_pct"),
            }
        ),
        f"{prefix}/drive": _record(
            {
                "pull_rpm": round(frame.pull_rpm, 4),
                "pull_speed_mm_s": round(speed_mm_s, 4),
                "mode": frame.mode,
                "estimated_produced_meters": qm.get("estimated_produced_meters", 0.0),
                "pet_bottles_processed": qm.get("pet_bottles_processed", 0.0),
            }
        ),
        f"{prefix}/safety": _record(
            {
                "bus_voltage_v": round(frame.bus_voltage_v, 3),
                "max_allowed_voltage_v": HARD_MAX_BUS_VOLTAGE_V,
                "estop_latched": estop_latched,
                "estop_reason": estop_reason,
                "host_estop_latched": host_estop_latched,
                "firmware_estop_latched": firmware_estop_latched,
                "diameter_alert_active": diameter_alert_active,
                "alerts": alerts,
                "reset_allowed": reset_allowed,
            }
        ),
    }

    if include_core_channels:
        nozzle_temp_clamped = max(0.0, min(500.0, round(frame.avg_temp_c, 3)))
        state_str = (
            "emergency_stopped"
            if estop_latched
            else ("extruding" if frame.pull_rpm > 0.0 else "heating" if frame.heater_pwm > 0.0 else "idle")
        )
        topics[f"{prefix}/telemetry"] = _record(
            {
                "model": "RWC Filament-0",
                "state": state_str,
                "nozzle_temp_c": nozzle_temp_clamped,
                "nozzle_target_c": round(frame.target_temp_c, 3),
                "physical_printer_connected": prov == "LIVE_LAN_TELEMETRY",
                "diameter_mm": round(frame.diameter_mm, 4),
                "pull_rpm": round(frame.pull_rpm, 4),
                "bus_voltage_v": round(frame.bus_voltage_v, 3),
            }
        )
        topics[f"{prefix}/status"] = _record(
            {
                "online": True,
                "collector": "filament0_serial_bridge",
                "provenance": prov,
                "actuation_policy": "human_gated",
            }
        )
        topics[f"{prefix}/estop"] = _record(
            {
                "state": "confirmed" if estop_latched else "standby",
                "latched": estop_latched,
                "reason": estop_reason,
            }
        )

    return topics


def to_rwup_edge_snapshot(
    frame: Filament0TelemetryFrame,
    *,
    site: str = "lab0",
    cell: str = "fab1",
    device: str = "filament0",
    provenance: str = "OFFLINE_SIMULATION_ONLY",
    supervisor: Filament0SafetySupervisor | None = None,
    decision: SupervisionDecision | None = None,
    quality_metrics: dict[str, Any] | None = None,
    telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
    now_ts: float | None = None,
    include_core_channels: bool = False,
) -> dict[str, Any]:
    """Wrap Filament-0 UNS topics in a canonical `rwc.uns.v1` `EdgeSnapshot`."""
    s = validate_uns_segment(site, field_name="site")
    c = validate_uns_segment(cell, field_name="cell")
    d = validate_uns_segment(device, field_name="device")
    ttl = _finite_number(
        telemetry_ttl_s, field_name="telemetry_ttl_s", min_val=5.0, max_val=86400.0
    )
    ts_now = float(now_ts) if now_ts is not None else time.time()
    topics = to_rwup_uns_topics(
        frame,
        site=s,
        cell=c,
        device=d,
        provenance=provenance,
        supervisor=supervisor,
        decision=decision,
        quality_metrics=quality_metrics,
        telemetry_ttl_s=ttl,
        now_ts=ts_now,
        include_core_channels=include_core_channels,
    )
    any_stale = any(bool(rec.get("stale")) for rec in topics.values())
    return {
        "ok": True,
        "schema": RWUP_UNS_SCHEMA,
        "site": s,
        "cell": c,
        "prefix": f"rwc/{s}/{c}/{d}",
        "telemetry_ttl_s": ttl,
        "any_stale": any_stale,
        "devices": [d],
        "topic_count": len(topics),
        "generated_at": utc_iso(ts_now),
        "topics": topics,
    }


# ---------------------------------------------------------------------------
# Authenticated HTTP Push to RWC Edge Daemon (`POST /v1/ingest`, HMAC + SSRF)
# ---------------------------------------------------------------------------


class EdgeIngestPublisher:
    """Fail-closed HTTPS/loopback client pushing `RWUP v1` snapshots to `POST /v1/ingest`."""

    def __init__(
        self,
        base_url: str,
        *,
        hmac_secret: str,
        ingest_path: str = "/v1/ingest",
        timeout_s: float = DEFAULT_TIMEOUT_S,
        allow_lan: bool = False,
        allow_remote_https: bool = False,
    ) -> None:
        cleaned_secret = str(hmac_secret or "").strip()
        if not cleaned_secret:
            raise ValueError("hmac_secret must be non-empty for authenticated /v1/ingest push")
        cleaned_base = str(base_url or "").strip().rstrip("/")
        clean_path = str(ingest_path or "/v1/ingest").strip()
        if not clean_path.startswith("/"):
            clean_path = "/" + clean_path

        self.full_url = validate_ingest_url(
            f"{cleaned_base}{clean_path}",
            allow_lan=allow_lan,
            allow_remote_https=allow_remote_https,
        )
        parsed = urllib.parse.urlsplit(self.full_url)
        self._request_target = (
            f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path
        )
        self._hmac_secret = cleaned_secret
        self.timeout_s = float(timeout_s)
        self.allow_lan = bool(allow_lan)
        self.allow_remote_https = bool(allow_remote_https)

    def __repr__(self) -> str:
        return f"EdgeIngestPublisher(url={self.full_url!r}, hmac_configured=True)"

    def push_snapshot(
        self,
        snapshot: dict[str, Any],
        *,
        timestamp: int | None = None,
    ) -> dict[str, Any]:
        """Sign and POST an RWUP v1 `EdgeSnapshot` to `POST /v1/ingest`."""
        assert_resolved_host_safe(
            self.full_url,
            allow_lan=self.allow_lan,
            allow_remote_https=self.allow_remote_https,
        )
        body = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": "RealWorldClaw-Filament0Bridge/1.0",
            **build_hmac_headers(
                self._hmac_secret,
                method="POST",
                path=self._request_target,
                body=body,
                timestamp=timestamp,
            ),
        }
        req = urllib.request.Request(
            self.full_url, data=body, headers=headers, method="POST"
        )
        try:
            with _NO_REDIRECT_OPENER.open(req, timeout=self.timeout_s) as resp:
                raw = resp.read(MAX_HTTP_BYTES + 1)
                if len(raw) > MAX_HTTP_BYTES:
                    raise EdgeIngestError("Edge ingest response exceeded byte limit")
                status_code = int(getattr(resp, "status", 200))
                parsed_resp: Any = (
                    json.loads(raw.decode("utf-8")) if raw.strip() else {"ok": True}
                )
                return {
                    "ok": 200 <= status_code < 300,
                    "status_code": status_code,
                    "response": parsed_resp,
                }
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read(4096).decode("utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                err_body = ""
            finally:
                try:
                    exc.close()
                except Exception:  # noqa: BLE001
                    pass
            safe_msg = redact_secrets(
                f"HTTP {exc.code} pushing to {self.full_url}: {err_body or exc.reason}",
                extra_secrets=(self._hmac_secret,),
            )
            raise EdgeIngestError(safe_msg) from exc
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            safe_msg = redact_secrets(
                f"Edge ingest push failed ({type(exc).__name__}): {exc}",
                extra_secrets=(self._hmac_secret,),
            )
            raise EdgeIngestError(safe_msg) from exc


# ---------------------------------------------------------------------------
# End-to-End Serial Bridge Orchestrator
# ---------------------------------------------------------------------------


class Filament0SerialBridge:
    """Connects a Filament-0 serial transport to host safety supervision, quality logging & UNS."""

    def __init__(
        self,
        transport: SerialTransport,
        *,
        site: str = "lab0",
        cell: str = "fab1",
        device: str = "filament0",
        provenance: str = "OFFLINE_SIMULATION_ONLY",
        thresholds: SafetyThresholds | None = None,
        quality_window_size: int = 120,
        telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
        edge_publisher: EdgeIngestPublisher | None = None,
        include_core_channels: bool = False,
        send_pause_on_diameter_alert: bool = True,
    ) -> None:
        self.transport = transport
        self.site = validate_uns_segment(site, field_name="site")
        self.cell = validate_uns_segment(cell, field_name="cell")
        self.device = validate_uns_segment(device, field_name="device")
        self.provenance = _validate_provenance(provenance)
        self.telemetry_ttl_s = _finite_number(
            telemetry_ttl_s, field_name="telemetry_ttl_s", min_val=5.0, max_val=86400.0
        )
        self.include_core_channels = bool(include_core_channels)
        self.edge_publisher = edge_publisher

        self.supervisor = Filament0SafetySupervisor(
            transport=transport,
            thresholds=thresholds,
            send_pause_on_diameter_alert=send_pause_on_diameter_alert,
        )
        self.quality = Filament0QualityLogger(window_size=quality_window_size)

        self._lock = threading.Lock()
        self.frames_processed: int = 0
        self.malformed_lines: int = 0
        self.parse_errors: deque[str] = deque(maxlen=32)
        self.command_acks: deque[dict[str, Any]] = deque(maxlen=32)
        self.ingest_pushes_ok: int = 0
        self.ingest_push_errors: deque[str] = deque(maxlen=16)
        self._last_frame: Filament0TelemetryFrame | None = None
        self._last_decision: SupervisionDecision | None = None
        self._last_snapshot: dict[str, Any] | None = None

    def trigger_estop(self, reason: str = ESTOP_MANUAL) -> dict[str, Any]:
        """Lock-free emergency stop bypassing bridge/session locks."""
        return self.supervisor.send_estop_lock_free(reason)

    def reset_estop(
        self,
        *,
        confirm: bool = False,
        frame: Filament0TelemetryFrame | None = None,
    ) -> dict[str, Any]:
        """Fail-closed E-STOP reset gate requiring confirmation + cooled valid thermistors."""
        return self.supervisor.reset_estop(confirm=confirm, frame=frame)

    def set_mode(self, mode: str) -> dict[str, Any]:
        """Send `SET_MODE PET` or `SET_MODE PLA` (blocked fail-closed when E-STOP latched)."""
        norm = str(mode or "").strip().upper()
        if norm not in ("PET", "PLA"):
            raise ValueError(f"mode must be 'PET' or 'PLA', got {mode!r}")
        if self.supervisor.estop_latched:
            return {
                "ok": False,
                "code": "ESTOP_LATCHED",
                "command_sent": None,
                "message": "Cannot change extrusion mode while E-STOP is latched",
            }
        cmd = CMD_SET_MODE_PET if norm == "PET" else CMD_SET_MODE_PLA
        self.transport.write(cmd)
        self.transport.flush()
        return {"ok": True, "code": "MODE_SENT", "command_sent": cmd.decode("ascii")}

    def request_status(self) -> None:
        self.transport.write(CMD_STATUS)
        self.transport.flush()

    def process_line(
        self,
        raw_line: str | bytes,
        *,
        now_ts: float | None = None,
        dt_s: float | None = None,
        push_uns: bool = True,
    ) -> dict[str, Any]:
        """Parse, supervise, log quality, emit RWUP v1 UNS topics, and optionally push."""
        # Fast-path check for firmware command ACK messages
        try:
            text_probe = (
                bytes(raw_line).decode("utf-8")
                if isinstance(raw_line, (bytes, bytearray))
                else str(raw_line)
            ).strip()
            if text_probe.startswith("{") and '"cmd"' in text_probe:
                maybe_ack = json.loads(text_probe, parse_constant=_reject_json_constant)
                if is_command_ack_payload(maybe_ack):
                    with self._lock:
                        self.command_acks.append(maybe_ack)
                    return {"ok": True, "kind": "command_ack", "ack": maybe_ack}
        except (UnicodeDecodeError, json.JSONDecodeError, TelemetryParseError):
            pass

        try:
            frame = parse_telemetry_line(raw_line, received_epoch=now_ts)
        except TelemetryParseError as exc:
            with self._lock:
                self.malformed_lines += 1
                self.parse_errors.append(str(exc))
            return {"ok": False, "kind": "malformed", "error": str(exc)}

        decision = self.supervisor.evaluate(frame)
        q_metrics = self.quality.record(frame, dt_s=dt_s)
        snapshot = to_rwup_edge_snapshot(
            frame,
            site=self.site,
            cell=self.cell,
            device=self.device,
            provenance=self.provenance,
            supervisor=self.supervisor,
            decision=decision,
            quality_metrics=q_metrics,
            telemetry_ttl_s=self.telemetry_ttl_s,
            now_ts=now_ts,
            include_core_channels=self.include_core_channels,
        )

        with self._lock:
            self.frames_processed += 1
            self._last_frame = frame
            self._last_decision = decision
            self._last_snapshot = snapshot

        push_result: dict[str, Any] | None = None
        if push_uns and self.edge_publisher is not None:
            try:
                push_result = self.edge_publisher.push_snapshot(snapshot)
                if push_result.get("ok"):
                    with self._lock:
                        self.ingest_pushes_ok += 1
            except (EdgeIngestError, UnsafeUrlError) as exc:
                with self._lock:
                    self.ingest_push_errors.append(str(exc))
                push_result = {"ok": False, "error": str(exc)}

        return {
            "ok": True,
            "kind": "telemetry",
            "frame": frame.to_dict(),
            "decision": decision.to_dict(),
            "quality_metrics": q_metrics,
            "topics": snapshot["topics"],
            "rwup_snapshot": snapshot,
            "ingest_push": push_result,
        }

    def poll_once(
        self,
        *,
        now_ts: float | None = None,
        dt_s: float | None = None,
        push_uns: bool = True,
    ) -> dict[str, Any] | None:
        """Read one line from the serial transport and process it; return None on EOF/empty."""
        raw = self.transport.readline(MAX_SERIAL_LINE_BYTES)
        if not raw:
            return None
        return self.process_line(raw, now_ts=now_ts, dt_s=dt_s, push_uns=push_uns)

    def run(
        self,
        *,
        max_frames: int | None = None,
        push_uns: bool = True,
    ) -> dict[str, Any]:
        """Drain lines from transport until EOF or `max_frames` processed."""
        processed_this_run = 0
        while max_frames is None or processed_this_run < max_frames:
            res = self.poll_once(push_uns=push_uns)
            if res is None:
                break
            if res.get("kind") == "telemetry":
                processed_this_run += 1

        with self._lock:
            snap = self._last_snapshot
            last_dec = self._last_decision.to_dict() if self._last_decision else None
            errs = list(self.parse_errors)
            push_errs = list(self.ingest_push_errors)

        return {
            "ok": self.frames_processed > 0 and not self.supervisor.estop_latched,
            "device": self.device,
            "site": self.site,
            "cell": self.cell,
            "provenance": self.provenance,
            "frames_processed": self.frames_processed,
            "malformed_lines": self.malformed_lines,
            "parse_errors": errs,
            "ingest_pushes_ok": self.ingest_pushes_ok,
            "ingest_push_errors": push_errs,
            "safety": {
                "estop_latched": self.supervisor.estop_latched,
                "host_estop_latched": self.supervisor.host_estop_latched,
                "firmware_estop_latched": self.supervisor.firmware_estop_latched,
                "estop_reason": self.supervisor.estop_reason,
                "diameter_alert_active": self.supervisor.diameter_alert_active,
                "diameter_out_of_spec_streak": self.supervisor.diameter_out_of_spec_streak,
                "estop_commands_sent": self.supervisor.estop_commands_sent,
                "pause_commands_sent": self.supervisor.pause_commands_sent,
                "last_decision": last_dec,
            },
            "quality_metrics": self.quality.summary(),
            "rwup_snapshot": snap,
        }


# ---------------------------------------------------------------------------
# Deterministic Offline Demo Simulation & CLI
# ---------------------------------------------------------------------------


def build_demo_sim_frames(
    num_frames: int = 40,
    *,
    mode: str = "pet_bottle_pulltruder",
    start_epoch: float | None = None,
) -> list[dict[str, Any]]:
    """Build a deterministic 2 Hz PET pulltrusion telemetry sequence for `--demo-sim`."""
    if num_frames < 1:
        raise ValueError("num_frames must be >= 1")
    t0 = float(start_epoch) if start_epoch is not None else time.time() - (num_frames * DEFAULT_FRAME_DT_S)
    frames: list[dict[str, Any]] = []
    for idx in range(num_frames):
        phase = idx * 0.35
        # Smooth realistic closed-loop diameter oscillation inside 1.75 +/- 0.03 mm
        diam = round(1.75 + 0.022 * math.sin(phase) + 0.008 * math.cos(phase * 1.7), 4)
        t_primary = round(245.0 + 0.45 * math.sin(phase * 0.5), 2)
        t_secondary = round(t_primary - 0.35 + 0.15 * math.cos(phase * 0.4), 2)
        pull_rpm = round(NOMINAL_PULL_RPM + 0.18 * math.sin(phase), 3)
        frames.append(
            {
                "temp_primary_c": t_primary,
                "temp_secondary_c": t_secondary,
                "target_temp_c": 245.0,
                "heater_pwm": round(0.42 + 0.04 * math.cos(phase * 0.5), 3),
                "fan_pwm": 0.85,
                "diameter_mm": diam,
                "pull_rpm": pull_rpm,
                "mode": mode,
                "estop_latched": False,
                "estop_reason": None,
                "bus_voltage_v": 24.0,
                "uptime_ms": int((idx + 1) * 500),
                "_sim_epoch": t0 + idx * DEFAULT_FRAME_DT_S,
            }
        )
    return frames


def run_demo_simulation(
    *,
    num_frames: int = 40,
    site: str = "lab0",
    cell: str = "fab1",
    device: str = "filament0",
    edge_publisher: EdgeIngestPublisher | None = None,
) -> dict[str, Any]:
    """Run an offline deterministic 2 Hz Filament-0 simulation through the full bridge."""
    raw_frames = build_demo_sim_frames(num_frames=num_frames)
    transport = MockSerialTransport(port_name="sim://filament0-demo")
    bridge = Filament0SerialBridge(
        transport,
        site=site,
        cell=cell,
        device=device,
        provenance="OFFLINE_SIMULATION_ONLY",
        edge_publisher=edge_publisher,
    )
    for item in raw_frames:
        sim_epoch = float(item.pop("_sim_epoch"))
        transport.push_frame(item)
        bridge.poll_once(now_ts=sim_epoch, dt_s=DEFAULT_FRAME_DT_S, push_uns=edge_publisher is not None)

    summary = bridge.run(max_frames=0, push_uns=False)
    summary["demo_sim"] = True
    summary["transport_port"] = transport.port_name
    summary["commands_sent_on_wire"] = transport.tx_commands
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="RWC Filament-0 Native USB-Serial Telemetry Bridge & RWUP v1 UNS Publisher."
    )
    parser.add_argument(
        "--demo-sim",
        action="store_true",
        help="Run deterministic offline 2 Hz PET pulltrusion simulation (zero hardware required).",
    )
    parser.add_argument(
        "--demo-frames",
        type=int,
        default=40,
        help="Number of 2 Hz frames to simulate under --demo-sim (default: 40).",
    )
    parser.add_argument(
        "--port",
        default="",
        help="Hardware USB-serial port (e.g. /dev/tty.usbmodem* or /dev/ttyACM0; lazy-imports pyserial).",
    )
    parser.add_argument("--baudrate", type=int, default=DEFAULT_BAUDRATE)
    parser.add_argument("--site", default="lab0", help="RWUP v1 UNS site segment (default: lab0).")
    parser.add_argument("--cell", default="fab1", help="RWUP v1 UNS cell segment (default: fab1).")
    parser.add_argument("--device", default="filament0", help="RWUP v1 UNS device segment (default: filament0).")
    parser.add_argument(
        "--max-frames",
        type=int,
        default=None,
        help="Optional cap on telemetry frames to read from --port before exiting.",
    )
    parser.add_argument(
        "--edge-url",
        default="",
        help="Optional RWC Edge Daemon base URL for signed POST /v1/ingest push (loopback or opt-in HTTPS).",
    )
    parser.add_argument(
        "--hmac-secret-env",
        default="RWC_EDGE_HMAC_SECRET",
        help="Environment variable storing HMAC-SHA256 secret for --edge-url (default: RWC_EDGE_HMAC_SECRET).",
    )
    parser.add_argument("--allow-lan", action="store_true", help="Explicitly allow RFC1918 LAN edge URLs.")
    parser.add_argument(
        "--allow-remote-https",
        action="store_true",
        help="Explicitly allow remote HTTPS edge URLs.",
    )
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    args = parser.parse_args(argv)

    edge_pub: EdgeIngestPublisher | None = None
    if args.edge_url:
        secret = os.environ.get(args.hmac_secret_env, "").strip()
        if not secret:
            raise SystemExit(
                f"Error: environment variable {args.hmac_secret_env!r} must be set when using --edge-url"
            )
        edge_pub = EdgeIngestPublisher(
            args.edge_url,
            hmac_secret=secret,
            allow_lan=args.allow_lan,
            allow_remote_https=args.allow_remote_https,
        )

    if args.demo_sim:
        report = run_demo_simulation(
            num_frames=args.demo_frames,
            site=args.site,
            cell=args.cell,
            device=args.device,
            edge_publisher=edge_pub,
        )
    elif args.port:
        with PySerialTransport(args.port, baudrate=args.baudrate) as transport:
            bridge = Filament0SerialBridge(
                transport,
                site=args.site,
                cell=args.cell,
                device=args.device,
                provenance="LIVE_LAN_TELEMETRY",
                edge_publisher=edge_pub,
            )
            report = bridge.run(max_frames=args.max_frames, push_uns=edge_pub is not None)
    else:
        parser.error("Provide either --demo-sim or --port <serial-device>")

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        qm = report["quality_metrics"]
        sf = report["safety"]
        print(
            f"RWC Filament-0 Bridge ({report['provenance']}): "
            f"frames={report['frames_processed']} malformed={report['malformed_lines']} "
            f"diam_mean={qm['diameter_mean_mm']}mm std={qm['diameter_std_mm']}mm "
            f"in_spec={qm['in_spec_pct']}% meters={qm['estimated_produced_meters']}m "
            f"pet_bottles={qm['pet_bottles_processed']} estop={sf['estop_latched']}"
        )
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
