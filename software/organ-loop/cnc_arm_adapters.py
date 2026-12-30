#!/usr/bin/env python3
"""Universal Open CNC (grblHAL / GRBL) & Open Robotic Arm (SO-101 / LeRobot) Protocol Adapters.

Pure Python 3.12 standard library, fail-closed hardware protocol bridges extending
RealWorldClaw beyond 3D printers to:
  - GrblHalAdapter          : Desktop CNC mills (`RWC Mill-0` / grblHAL / GRBL v1.1)
                              over HTTP/WebUI bridge or serial-stream transport.
  - OpenArmKinematicsAdapter: 6-DOF bus-servo robotic arms (`SO-101` / Feetech STS3215 /
                              LeRobot joint schema) over HTTP bridge or serial bus transport.

All telemetry normalizes into strict RWUP v1 Unified Namespace (UNS) envelopes
(`rwc/{site}/{cell}/{device}/{channel}`) conforming to `schemas/rwc-edge-uns.v1.schema.json`.

Safety invariants (enforced fail-closed):
  - CNC G-code dry-run validator (`validate_cnc_gcode`): enforces configurable work-envelope
    bounds (`180x150x65 mm` default), max spindle RPM (`<= 12000`), max feed rate
    (`<= 1500 mm/min`), rejects unguarded tool changes (`M6`/`T`) and unknown/unsafe M-codes
    or `$` controller commands, and estimates total path length & machining duration.
  - CNC real-time safety: lock-free `feed_hold` (`!`) and `estop_reset` (`\\x18`) are ALWAYS
    allowed without actuation gate; `start_spindle` and `run_job` require explicit
    `actuate=True`, exact confirmation token, E-STOP unlatched, verified non-stale telemetry,
    idle state, and enclosure door closed.
  - SO-101 trajectory validator (`validate_arm_trajectory`): enforces canonical 6-joint
    mechanical angle limits, max angular velocity (`deg/s`), analytical forward-kinematics
    table-plane collision check (`Z >= table_plane_z_mm`), max servo temperature (`<= 65 C`),
    max torque (`<= 80%`), and bus voltage (`<= 14.8 V` nominal, strictly `<= 48.0 V` DC).
  - SO-101 real-time safety: lock-free instant `disable_all_torque` E-STOP is ALWAYS allowed
    without actuation gate; trajectory execution requires explicit confirmation, verified
    non-stale telemetry, and passing `validate_arm_trajectory`.
  - Strict SSRF guard matching `open_printer_adapters.py`: blocks metadata/link-local/CGNAT
    IPs, `file://`, obfuscated numeric IPs, embedded URL credentials, HTTP 3xx redirects,
    plaintext public HTTP, and un-opted-in LAN / remote HTTPS endpoints.
"""

from __future__ import annotations

import abc
import argparse
import datetime as dt
import hashlib
import hmac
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
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from open_printer_adapters import (  # noqa: E402
    DEFAULT_TIMEOUT_S,
    HARD_MAX_VOLTAGE_V,
    MAX_HTTP_BYTES,
    ActuationGateError,
    UnsafeUrlError,
    assert_resolved_host_safe,
    redact_secrets,
    validate_printer_url,
)

# ---------------------------------------------------------------------------
# Protocol Constants & Hard Physical Safety Ceilings
# ---------------------------------------------------------------------------

RWUP_UNS_SCHEMA = "rwc.uns.v1"
RWUP_ACTUATION_SCHEMA = "rwup.actuation_envelope.v1"
VALID_PROVENANCES: frozenset[str] = frozenset(
    {"LIVE_LAN_TELEMETRY", "OFFLINE_DRY_RUN_BUILDER", "OFFLINE_SIMULATION_ONLY"}
)
VALID_ACTUATION_POLICIES: frozenset[str] = frozenset({"read_only", "human_gated", "authorized_actuate"})
SAFE_UNS_SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

# CNC (RWC Mill-0 / grblHAL) ceilings
DEFAULT_CNC_ENVELOPE_MM: tuple[float, float, float] = (180.0, 150.0, 65.0)
DEFAULT_CNC_MIN_XYZ_MM: tuple[float, float, float] = (0.0, 0.0, 0.0)
MAX_CNC_AXIS_MM = 2000.0
HARD_MAX_SPINDLE_RPM = 12000.0
HARD_MAX_FEED_MM_MIN = 1500.0
DEFAULT_RAPID_RATE_MM_MIN = 1500.0
DEFAULT_TOOL_CHANGE_SAFE_Z_MM = 20.0
DEFAULT_ACTUATION_TELEMETRY_TTL_S = 30.0
DEFAULT_UNS_TELEMETRY_TTL_S = 300.0

GRBL_FEED_HOLD_BYTE = b"!"
GRBL_ESTOP_RESET_BYTE = b"\x18"
GRBL_STATUS_QUERY_BYTE = b"?"

CONFIRM_CNC_SPINDLE = "CONFIRM_CNC_SPINDLE"
CONFIRM_CNC_RUN_JOB = "CONFIRM_CNC_RUN_JOB"
CONFIRM_ARM_TRAJECTORY = "CONFIRM_ARM_TRAJECTORY"

CNC_ACTION_CONFIRM_TOKENS: dict[str, str] = {
    "start_spindle": CONFIRM_CNC_SPINDLE,
    "run_job": CONFIRM_CNC_RUN_JOB,
}

SAFE_CNC_MCODES: frozenset[str] = frozenset(
    {"M0", "M1", "M2", "M3", "M4", "M5", "M7", "M8", "M9", "M30"}
)
SAFE_CNC_GCODES: frozenset[str] = frozenset(
    {
        "G0",
        "G1",
        "G2",
        "G3",
        "G4",
        "G17",
        "G18",
        "G19",
        "G20",
        "G21",
        "G28",
        "G40",
        "G49",
        "G53",
        "G54",
        "G55",
        "G56",
        "G57",
        "G58",
        "G59",
        "G80",
        "G90",
        "G91",
        "G92",
        "G93",
        "G94",
    }
)
GRBL_KNOWN_STATES: frozenset[str] = frozenset(
    {"idle", "run", "hold", "jog", "alarm", "door", "check", "home", "sleep"}
)

# Robotic Arm (SO-101 / Feetech STS3215 / LeRobot) canonical schema & ceilings
SO101_JOINT_NAMES: tuple[str, ...] = (
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
)
SO101_SERVO_IDS: dict[str, int] = {name: idx for idx, name in enumerate(SO101_JOINT_NAMES, start=1)}
SO101_LEROBOT_FEATURES: tuple[str, ...] = tuple(f"{name}.pos" for name in SO101_JOINT_NAMES)

# Matches software/rust-pilot/crates/rwc-core/src/so101.rs SO101_JOINT_LIMITS_DEG
SO101_DEFAULT_JOINT_LIMITS_DEG: dict[str, tuple[float, float]] = {
    "shoulder_pan": (-110.0, 110.0),
    "shoulder_lift": (-100.0, 100.0),
    "elbow_flex": (-100.0, 100.0),
    "wrist_flex": (-95.0, 95.0),
    "wrist_roll": (-160.0, 160.0),
    "gripper": (-10.0, 100.0),
}

# Nominal SO-101 desktop arm link dimensions (mm, base sitting on table plane Z=0)
SO101_LINK_BASE_Z_MM = 115.0
SO101_LINK_UPPER_ARM_MM = 115.0
SO101_LINK_FOREARM_MM = 135.0
SO101_LINK_WRIST_TIP_MM = 100.0

HARD_MAX_SERVO_TEMP_C = 65.0
HARD_MAX_TORQUE_PCT = 80.0
DEFAULT_ARM_BUS_VOLTAGE_V = 14.8
MIN_ARM_BUS_VOLTAGE_V = 5.0
DEFAULT_ARM_MAX_VELOCITY_DEG_S = 60.0
HARD_MAX_ARM_VELOCITY_DEG_S = 180.0
DEFAULT_TABLE_PLANE_Z_MM = 0.0

EXTRA_SECRET_ENV_VARS: tuple[str, ...] = (
    "RWC_GRBL_API_KEY",
    "RWC_ARM_API_KEY",
)

_GCODE_WORD_RE = re.compile(r"([A-Za-z])([-+]?(?:\d+(?:\.\d*)?|\.\d+))")
_PAREN_COMMENT_RE = re.compile(r"\([^)]*\)")
_GRBL_STATUS_RE = re.compile(r"^<([^<>]+)>$")


class HardwareAdapterError(RuntimeError):
    """Raised when a CNC or robotic arm transport/protocol operation fails."""


class CncProtocolError(ValueError):
    """Raised fail-closed when a GRBL/grblHAL status line or payload is malformed."""


class CncSafetyError(ValueError):
    """Raised fail-closed when CNC G-code or spindle actuation violates safety limits."""


class ArmSafetyError(ValueError):
    """Raised fail-closed when SO-101 trajectory or servo telemetry violates safety limits."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block all HTTP 3xx redirects to prevent SSRF and credential exfiltration."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        return None


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


# ---------------------------------------------------------------------------
# Shared Helpers (Validation, Timestamps, Redaction, RWUP v1 UNS Formatting)
# ---------------------------------------------------------------------------


def _utc_iso(ts: float | None = None) -> str:
    val = dt.datetime.fromtimestamp(ts if ts is not None else time.time(), tz=dt.timezone.utc)
    return val.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _finite_float(val: Any, *, field_name: str, min_val: float, max_val: float) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{field_name} must be a finite number (got {val!r})")
    num = float(val)
    if not math.isfinite(num) or num < min_val or num > max_val:
        raise ValueError(f"{field_name} must be within [{min_val}, {max_val}] (got {val!r})")
    return num


def _redact_all_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    env_secrets = tuple(
        os.environ.get(var, "").strip() for var in EXTRA_SECRET_ENV_VARS if os.environ.get(var, "").strip()
    )
    return redact_secrets(text, extra_secrets=extra_secrets + env_secrets)


def validate_uns_segment(raw: str, *, field_name: str) -> str:
    """Validate a lowercase ISA-95/UNS path segment per RWUP v1 schema."""
    if not isinstance(raw, str):
        raise ValueError(f"{field_name} must be a string")
    val = raw.strip().lower()
    if not SAFE_UNS_SEGMENT_RE.match(val):
        raise ValueError(f"{field_name} must match ^[a-z0-9][a-z0-9_-]{{0,31}}$, got {raw!r}")
    return val


def _validate_provenance(provenance: str) -> str:
    if provenance not in VALID_PROVENANCES:
        raise ValueError(f"provenance must be one of {sorted(VALID_PROVENANCES)}, got {provenance!r}")
    return provenance


def _validate_actuation_policy(policy: str) -> str:
    if policy not in VALID_ACTUATION_POLICIES:
        raise ValueError(f"actuation_policy must be one of {sorted(VALID_ACTUATION_POLICIES)}, got {policy!r}")
    return policy


def _build_uns_topic_records(
    *,
    site: str,
    cell: str,
    device: str,
    telemetry_payload: dict[str, Any],
    status_payload: dict[str, Any],
    estop_payload: dict[str, Any],
    captured_epoch: float,
    captured_at: str,
    provenance: str,
    telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
    now_ts: float | None = None,
) -> dict[str, dict[str, Any]]:
    """Build canonical 5-level RWUP v1 topic map: `rwc/{site}/{cell}/{device}/{channel}`."""
    s = validate_uns_segment(site, field_name="site")
    c = validate_uns_segment(cell, field_name="cell")
    d = validate_uns_segment(device, field_name="device")
    prov = _validate_provenance(provenance)
    ttl = _finite_float(telemetry_ttl_s, field_name="telemetry_ttl_s", min_val=5.0, max_val=86400.0)
    ts_now = float(now_ts) if now_ts is not None else time.time()
    age_s = round(max(0.0, ts_now - float(captured_epoch)), 3)
    stale = age_s > ttl

    prefix = f"rwc/{s}/{c}/{d}"
    return {
        f"{prefix}/telemetry": {
            "payload": telemetry_payload,
            "updated_at": captured_at,
            "age_s": age_s,
            "stale": stale,
            "provenance": prov,
        },
        f"{prefix}/status": {
            "payload": status_payload,
            "updated_at": captured_at,
            "age_s": age_s,
            "stale": stale,
            "provenance": prov,
        },
        f"{prefix}/estop": {
            "payload": estop_payload,
            "updated_at": captured_at,
            "age_s": age_s,
            "stale": stale,
            "provenance": prov,
        },
    }


def _wrap_rwup_edge_snapshot(
    *,
    site: str,
    cell: str,
    device: str,
    topics: dict[str, dict[str, Any]],
    telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """Wrap RWUP v1 topic records into a strict `rwc.uns.v1` EdgeSnapshot envelope."""
    s = validate_uns_segment(site, field_name="site")
    c = validate_uns_segment(cell, field_name="cell")
    d = validate_uns_segment(device, field_name="device")
    ttl = _finite_float(telemetry_ttl_s, field_name="telemetry_ttl_s", min_val=5.0, max_val=86400.0)
    ts_now = float(now_ts) if now_ts is not None else time.time()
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
        "generated_at": _utc_iso(ts_now),
        "topics": topics,
    }


def _http_request(
    base_url: str,
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    allow_lan: bool = False,
    allow_remote_https: bool = False,
    extra_secrets: tuple[str, ...] = (),
    expect_json: bool = True,
) -> tuple[int, Any]:
    """Fail-closed SSRF-guarded, no-redirect, bounded-read HTTP client."""
    url = f"{base_url}{path}"
    validate_printer_url(url, allow_lan=allow_lan, allow_remote_https=allow_remote_https)
    assert_resolved_host_safe(url, allow_lan=allow_lan, allow_remote_https=allow_remote_https)

    req_headers: dict[str, str] = {
        "Accept": "application/json, text/plain;q=0.9",
        "User-Agent": "RealWorldClaw-CncArmAdapter/1.0",
    }
    if headers:
        req_headers.update(headers)

    payload: bytes | None = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        req_headers["Content-Type"] = "application/json"

    eff_timeout = _finite_float(timeout_s, field_name="timeout_s", min_val=0.5, max_val=30.0)
    req = urllib.request.Request(url, data=payload, headers=req_headers, method=method)
    try:
        with _NO_REDIRECT_OPENER.open(req, timeout=eff_timeout) as resp:
            status = int(getattr(resp, "status", 200))
            raw = resp.read(MAX_HTTP_BYTES + 1)
            if len(raw) > MAX_HTTP_BYTES:
                raise HardwareAdapterError(f"HTTP response from {path} exceeded {MAX_HTTP_BYTES} byte cap")
            if status == 204 or not raw.strip():
                return status, ({} if expect_json else "")
            text = raw.decode("utf-8", errors="replace").strip()
            if not expect_json:
                return status, text
            try:
                parsed = json.loads(text)
                return status, parsed if isinstance(parsed, dict) else {"data": parsed}
            except json.JSONDecodeError as exc:
                raise HardwareAdapterError(
                    _redact_all_secrets(f"Non-JSON response on {method} {path}: {exc}", extra_secrets)
                ) from exc
    except urllib.error.HTTPError as exc:
        err_code = int(exc.code)
        err_reason = exc.reason
        exc.close()
        if 300 <= err_code < 400:
            raise UnsafeUrlError(f"HTTP redirect ({err_code}) blocked for SSRF safety on {path}") from exc
        raise HardwareAdapterError(
            _redact_all_secrets(f"HTTP {err_code} on {method} {path}: {err_reason}", extra_secrets)
        ) from exc
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise HardwareAdapterError(
            _redact_all_secrets(f"HTTP request failed on {method} {path}: {exc}", extra_secrets)
        ) from exc


# ===========================================================================
# PART 1: Open CNC (`RWC Mill-0` / grblHAL / GRBL) Protocol Adapter & Validator
# ===========================================================================


@dataclass(frozen=True)
class CncSafetyLimits:
    """Fail-closed safety limits for desktop CNC mills (`RWC Mill-0` / grblHAL)."""

    work_envelope_mm: tuple[float, float, float] = DEFAULT_CNC_ENVELOPE_MM
    min_xyz_mm: tuple[float, float, float] = DEFAULT_CNC_MIN_XYZ_MM
    max_spindle_rpm: float = HARD_MAX_SPINDLE_RPM
    max_feed_mm_min: float = HARD_MAX_FEED_MM_MIN
    rapid_rate_mm_min: float = DEFAULT_RAPID_RATE_MM_MIN
    max_voltage_v: float = HARD_MAX_VOLTAGE_V
    allow_tool_change: bool = False
    tool_change_safe_z_mm: float = DEFAULT_TOOL_CHANGE_SAFE_Z_MM

    def __post_init__(self) -> None:
        _finite_float(self.max_spindle_rpm, field_name="max_spindle_rpm", min_val=0.0, max_val=HARD_MAX_SPINDLE_RPM)
        _finite_float(self.max_feed_mm_min, field_name="max_feed_mm_min", min_val=1.0, max_val=HARD_MAX_FEED_MM_MIN)
        _finite_float(
            self.rapid_rate_mm_min, field_name="rapid_rate_mm_min", min_val=1.0, max_val=HARD_MAX_FEED_MM_MIN * 2.0
        )
        _finite_float(self.max_voltage_v, field_name="max_voltage_v", min_val=1.0, max_val=HARD_MAX_VOLTAGE_V)
        if not isinstance(self.work_envelope_mm, (tuple, list)) or len(self.work_envelope_mm) != 3:
            raise ValueError("work_envelope_mm must be a 3-tuple of (x_mm, y_mm, z_mm)")
        if not isinstance(self.min_xyz_mm, (tuple, list)) or len(self.min_xyz_mm) != 3:
            raise ValueError("min_xyz_mm must be a 3-tuple of (x_mm, y_mm, z_mm)")
        for idx, axis in enumerate(("x", "y", "z")):
            hi = _finite_float(
                self.work_envelope_mm[idx],
                field_name=f"work_envelope_mm.{axis}",
                min_val=1.0,
                max_val=MAX_CNC_AXIS_MM,
            )
            lo = _finite_float(
                self.min_xyz_mm[idx],
                field_name=f"min_xyz_mm.{axis}",
                min_val=-MAX_CNC_AXIS_MM,
                max_val=MAX_CNC_AXIS_MM,
            )
            if lo >= hi:
                raise ValueError(f"min_xyz_mm.{axis} ({lo}) must be strictly less than work_envelope_mm.{axis} ({hi})")
        _finite_float(
            self.tool_change_safe_z_mm,
            field_name="tool_change_safe_z_mm",
            min_val=float(self.min_xyz_mm[2]),
            max_val=float(self.work_envelope_mm[2]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "work_envelope_mm": [float(v) for v in self.work_envelope_mm],
            "min_xyz_mm": [float(v) for v in self.min_xyz_mm],
            "max_spindle_rpm": float(self.max_spindle_rpm),
            "max_feed_mm_min": float(self.max_feed_mm_min),
            "rapid_rate_mm_min": float(self.rapid_rate_mm_min),
            "max_voltage_v": float(self.max_voltage_v),
            "allow_tool_change": bool(self.allow_tool_change),
            "tool_change_safe_z_mm": float(self.tool_change_safe_z_mm),
        }


@dataclass
class CncTelemetry:
    """Normalized grblHAL / GRBL CNC telemetry with RWUP v1 UNS topic export."""

    protocol: str
    model: str
    endpoint: str
    state: str
    raw_state: str
    substate: int | None
    mpos_mm: tuple[float, float, float]
    wpos_mm: tuple[float, float, float] | None
    wco_mm: tuple[float, float, float] | None
    feed_rate_mm_min: float
    spindle_rpm: float
    active_pins: tuple[str, ...]
    door_closed: bool
    alarm_active: bool
    accessories: tuple[str, ...] = ()
    overrides_pct: tuple[int, int, int] | None = None
    buffer_state: tuple[int, int] | None = None
    captured_epoch: float = field(default_factory=time.time)
    captured_at: str = field(default_factory=_utc_iso)
    provenance: str = "OFFLINE_SIMULATION_ONLY"
    physical_device_connected: bool = False
    safety_alerts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["mpos_mm"] = list(self.mpos_mm)
        out["wpos_mm"] = list(self.wpos_mm) if self.wpos_mm is not None else None
        out["wco_mm"] = list(self.wco_mm) if self.wco_mm is not None else None
        out["active_pins"] = list(self.active_pins)
        out["accessories"] = list(self.accessories)
        out["overrides_pct"] = list(self.overrides_pct) if self.overrides_pct is not None else None
        out["buffer_state"] = list(self.buffer_state) if self.buffer_state is not None else None
        return out

    def to_rwup_uns_topics(
        self,
        site: str,
        cell: str,
        device: str,
        *,
        telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
        actuation_policy: str = "human_gated",
        estop_latched: bool = False,
        estop_reason: str | None = None,
        now_ts: float | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Emit canonical RWUP v1 UNS topic records (`rwc/{site}/{cell}/{device}/{channel}`)."""
        policy = _validate_actuation_policy(actuation_policy)
        telemetry_payload: dict[str, Any] = {
            "model": self.model,
            "device_class": "cnc_mill",
            "protocol": self.protocol,
            "state": self.state,
            "raw_state": self.raw_state,
            "substate": self.substate,
            "mpos_mm": list(self.mpos_mm),
            "wpos_mm": list(self.wpos_mm) if self.wpos_mm is not None else None,
            "feed_rate_mm_min": self.feed_rate_mm_min,
            "spindle_rpm": self.spindle_rpm,
            "active_pins": list(self.active_pins),
            "door_closed": self.door_closed,
            "alarm_active": self.alarm_active,
            "safety_alerts": list(self.safety_alerts),
            "physical_device_connected": self.physical_device_connected,
            "physical_printer_connected": False,
        }
        status_payload: dict[str, Any] = {
            "online": True,
            "collector": "GrblHalAdapter",
            "provenance": self.provenance,
            "actuation_policy": policy,
            "door_closed": self.door_closed,
            "alarm_active": self.alarm_active,
            "estop_latched": bool(estop_latched),
        }
        estop_payload: dict[str, Any] = {
            "state": "confirmed" if estop_latched else "standby",
            "latched": bool(estop_latched),
            "reason": str(estop_reason)[:160] if estop_reason is not None else None,
        }
        return _build_uns_topic_records(
            site=site,
            cell=cell,
            device=device,
            telemetry_payload=telemetry_payload,
            status_payload=status_payload,
            estop_payload=estop_payload,
            captured_epoch=self.captured_epoch,
            captured_at=self.captured_at,
            provenance=self.provenance,
            telemetry_ttl_s=telemetry_ttl_s,
            now_ts=now_ts,
        )

    def to_rwup_edge_snapshot(
        self,
        site: str,
        cell: str,
        device: str,
        *,
        telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
        actuation_policy: str = "human_gated",
        estop_latched: bool = False,
        estop_reason: str | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Emit a complete `rwc.uns.v1` EdgeSnapshot validating against `rwc-edge-uns.v1.schema.json`."""
        topics = self.to_rwup_uns_topics(
            site,
            cell,
            device,
            telemetry_ttl_s=telemetry_ttl_s,
            actuation_policy=actuation_policy,
            estop_latched=estop_latched,
            estop_reason=estop_reason,
            now_ts=now_ts,
        )
        return _wrap_rwup_edge_snapshot(
            site=site,
            cell=cell,
            device=device,
            topics=topics,
            telemetry_ttl_s=telemetry_ttl_s,
            now_ts=now_ts,
        )


@dataclass
class CncGcodeValidationResult:
    """Dry-run CNC G-code safety validation verdict, bounds, and machining estimate."""

    ok: bool
    violations: list[dict[str, Any]]
    max_spindle_rpm: float
    max_feed_mm_min: float
    bounds_mm: dict[str, float | None]
    rapid_length_mm: float
    cutting_length_mm: float
    total_path_length_mm: float
    estimated_duration_s: float
    line_count: int
    executable_lines: int
    limits: dict[str, Any]

    @property
    def safe(self) -> bool:
        return self.ok

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "safe": self.ok,
            "violations": list(self.violations),
            "max_spindle_rpm": self.max_spindle_rpm,
            "max_feed_mm_min": self.max_feed_mm_min,
            "bounds_mm": dict(self.bounds_mm),
            "rapid_length_mm": self.rapid_length_mm,
            "cutting_length_mm": self.cutting_length_mm,
            "total_path_length_mm": self.total_path_length_mm,
            "estimated_duration_s": self.estimated_duration_s,
            "line_count": self.line_count,
            "executable_lines": self.executable_lines,
            "limits": dict(self.limits),
        }


def _parse_xyz_triplet(raw: str, *, field_name: str) -> tuple[float, float, float]:
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) < 3:
        raise CncProtocolError(f"GRBL {field_name} expected at least 3 coordinates, got {raw!r}")
    coords: list[float] = []
    for axis_idx in range(3):
        try:
            val = float(parts[axis_idx])
        except ValueError as exc:
            raise CncProtocolError(f"Non-numeric GRBL {field_name} coordinate {parts[axis_idx]!r}") from exc
        if not math.isfinite(val):
            raise CncProtocolError(f"Non-finite GRBL {field_name} coordinate {parts[axis_idx]!r}")
        coords.append(round(val, 4))
    return (coords[0], coords[1], coords[2])


def parse_grbl_status(
    status_line: str,
    *,
    endpoint: str = "serial://grblhal",
    model: str = "RWC Mill-0 (grblHAL)",
    limits: CncSafetyLimits | None = None,
    provenance: str = "OFFLINE_SIMULATION_ONLY",
    physical_device_connected: bool = False,
    captured_epoch: float | None = None,
) -> CncTelemetry:
    """Parse a GRBL v1.1 / grblHAL real-time status report (`<State|MPos:...|FS:...|Pn:...>`)."""
    if not isinstance(status_line, str):
        raise CncProtocolError("GRBL status report must be a string")
    stripped = status_line.strip()
    match = _GRBL_STATUS_RE.match(stripped)
    if not match:
        raise CncProtocolError(f"Malformed GRBL status report (expected '<...>'): {status_line!r}")

    fields = [part.strip() for part in match.group(1).split("|") if part.strip()]
    if not fields:
        raise CncProtocolError("Empty GRBL status report")

    raw_state = fields[0]
    substate: int | None = None
    if ":" in raw_state:
        base_str, sub_str = raw_state.split(":", 1)
        try:
            substate = int(sub_str)
        except ValueError as exc:
            raise CncProtocolError(f"Invalid GRBL substate in {raw_state!r}") from exc
    else:
        base_str = raw_state

    state_norm = base_str.strip().lower()
    if state_norm not in GRBL_KNOWN_STATES:
        raise CncProtocolError(f"Unknown GRBL state {raw_state!r}")

    mpos: tuple[float, float, float] | None = None
    wpos: tuple[float, float, float] | None = None
    wco: tuple[float, float, float] | None = None
    feed_rate = 0.0
    spindle_rpm = 0.0
    active_pins: tuple[str, ...] = ()
    accessories: tuple[str, ...] = ()
    overrides: tuple[int, int, int] | None = None
    buf_state: tuple[int, int] | None = None

    for item in fields[1:]:
        if ":" not in item:
            continue
        key, val = item.split(":", 1)
        k = key.strip()
        v = val.strip()
        if k == "MPos":
            mpos = _parse_xyz_triplet(v, field_name="MPos")
        elif k == "WPos":
            wpos = _parse_xyz_triplet(v, field_name="WPos")
        elif k == "WCO":
            wco = _parse_xyz_triplet(v, field_name="WCO")
        elif k == "FS":
            fs_parts = [p.strip() for p in v.split(",")]
            if len(fs_parts) != 2:
                raise CncProtocolError(f"GRBL FS field expects feed,spindle; got {v!r}")
            try:
                feed_rate = float(fs_parts[0])
                spindle_rpm = float(fs_parts[1])
            except ValueError as exc:
                raise CncProtocolError(f"Non-numeric GRBL FS values: {v!r}") from exc
            if not (math.isfinite(feed_rate) and math.isfinite(spindle_rpm)) or feed_rate < 0 or spindle_rpm < 0:
                raise CncProtocolError(f"Invalid GRBL FS values: {v!r}")
        elif k == "F":
            try:
                feed_rate = float(v)
            except ValueError as exc:
                raise CncProtocolError(f"Non-numeric GRBL F value: {v!r}") from exc
            if not math.isfinite(feed_rate) or feed_rate < 0:
                raise CncProtocolError(f"Invalid GRBL F value: {v!r}")
        elif k == "Pn":
            active_pins = tuple(ch for ch in v.upper() if ch.isalpha())
        elif k == "A":
            accessories = tuple(ch for ch in v.upper() if ch.isalpha())
        elif k == "Ov":
            ov_parts = [p.strip() for p in v.split(",")]
            if len(ov_parts) == 3:
                try:
                    overrides = (int(ov_parts[0]), int(ov_parts[1]), int(ov_parts[2]))
                except ValueError as exc:
                    raise CncProtocolError(f"Invalid GRBL Ov values: {v!r}") from exc
        elif k == "Bf":
            bf_parts = [p.strip() for p in v.split(",")]
            if len(bf_parts) == 2:
                try:
                    buf_state = (int(bf_parts[0]), int(bf_parts[1]))
                except ValueError as exc:
                    raise CncProtocolError(f"Invalid GRBL Bf values: {v!r}") from exc

    if mpos is None and wpos is None:
        raise CncProtocolError("GRBL status report missing both MPos and WPos coordinates")
    if mpos is None and wpos is not None:
        if wco is not None:
            mpos = tuple(round(wpos[i] + wco[i], 4) for i in range(3))  # type: ignore[assignment]
        else:
            mpos = wpos
    if wpos is None and mpos is not None and wco is not None:
        wpos = tuple(round(mpos[i] - wco[i], 4) for i in range(3))  # type: ignore[assignment]

    if mpos is None:
        raise CncProtocolError("GRBL status report could not resolve MPos coordinates")

    # Fail-closed enclosure door interlock detection:
    # `Pn:D` or any active `Door` interlock state (`Door`, `Door:1`, `Door:2`, `Door:3`) marks door open/unsafe.
    door_pin_open = "D" in active_pins
    door_state_open = state_norm == "door" and substate != 0
    door_closed = not (door_pin_open or door_state_open)
    alarm_active = state_norm == "alarm"

    lim = limits or CncSafetyLimits()
    alerts: list[str] = []
    if not door_closed:
        alerts.append(f"Enclosure safety door interlock OPEN (raw_state={raw_state}, pins={''.join(active_pins)})")
    elif state_norm == "door":
        alerts.append(f"Enclosure door interlock active ({raw_state}); explicit resume/reset required")
    if alarm_active:
        alerts.append(f"Controller ALARM state active ({raw_state})")
    if spindle_rpm > lim.max_spindle_rpm:
        alerts.append(f"Spindle RPM {spindle_rpm:.1f} exceeds safety ceiling {lim.max_spindle_rpm:.1f}")
    if feed_rate > lim.max_feed_mm_min:
        alerts.append(f"Feed rate {feed_rate:.1f} mm/min exceeds safety ceiling {lim.max_feed_mm_min:.1f} mm/min")
    for idx, axis in enumerate(("X", "Y", "Z")):
        if mpos[idx] < lim.min_xyz_mm[idx] or mpos[idx] > lim.work_envelope_mm[idx]:
            alerts.append(
                f"MPos {axis}={mpos[idx]:.3f} mm outside work envelope "
                f"[{lim.min_xyz_mm[idx]:.1f}, {lim.work_envelope_mm[idx]:.1f}] mm"
            )

    ts = time.time() if captured_epoch is None else float(captured_epoch)
    prov = _validate_provenance(provenance)
    return CncTelemetry(
        protocol="grblhal",
        model=model,
        endpoint=endpoint,
        state=state_norm,
        raw_state=raw_state,
        substate=substate,
        mpos_mm=mpos,
        wpos_mm=wpos,
        wco_mm=wco,
        feed_rate_mm_min=round(feed_rate, 2),
        spindle_rpm=round(spindle_rpm, 2),
        active_pins=active_pins,
        door_closed=door_closed,
        alarm_active=alarm_active,
        accessories=accessories,
        overrides_pct=overrides,
        buffer_state=buf_state,
        captured_epoch=ts,
        captured_at=_utc_iso(ts),
        provenance=prov,
        physical_device_connected=bool(physical_device_connected),
        safety_alerts=alerts,
    )


def _strip_cnc_gcode_line(raw_line: str) -> str:
    cleaned = raw_line.split(";", 1)[0]
    cleaned = _PAREN_COMMENT_RE.sub("", cleaned)
    cleaned = cleaned.split("*", 1)[0]
    return cleaned.strip()


def _normalize_gm_code(letter: str, value: float) -> str:
    if abs(value - round(value)) < 1e-6:
        return f"{letter}{int(round(value))}"
    return f"{letter}{value:g}"


def _arc_sweep_length_and_extrema(
    x0: float,
    y0: float,
    z0: float,
    x1: float,
    y1: float,
    z1: float,
    i_off: float,
    j_off: float,
    *,
    clockwise: bool,
) -> tuple[float, float, float, float, float]:
    """Compute helical G2/G3 arc length and exact XY bounding-box extrema."""
    cx = x0 + i_off
    cy = y0 + j_off
    radius = math.hypot(i_off, j_off)
    if radius < 1e-9:
        dist = math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2)
        return dist, min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)

    a0 = math.atan2(y0 - cy, x0 - cx)
    a1 = math.atan2(y1 - cy, x1 - cx)
    if clockwise:
        sweep = (a0 - a1) % (2.0 * math.pi)
    else:
        sweep = (a1 - a0) % (2.0 * math.pi)
    if sweep < 1e-9 and math.hypot(x1 - x0, y1 - y0) < 1e-6:
        sweep = 2.0 * math.pi

    arc_xy = radius * sweep
    helical_len = math.hypot(arc_xy, z1 - z0)

    xs = [x0, x1]
    ys = [y0, y1]
    # Check cardinal angles (0, pi/2, pi, 3pi/2) lying along the swept arc
    for cardinal in (0.0, 0.5 * math.pi, math.pi, 1.5 * math.pi):
        delta = (a0 - cardinal) % (2.0 * math.pi) if clockwise else (cardinal - a0) % (2.0 * math.pi)
        if 1e-9 < delta < sweep - 1e-9:
            xs.append(cx + radius * math.cos(cardinal))
            ys.append(cy + radius * math.sin(cardinal))
    return helical_len, min(xs), max(xs), min(ys), max(ys)


def validate_cnc_gcode(gcode_text: str, limits: CncSafetyLimits | None = None) -> CncGcodeValidationResult:
    """Pure dry-run CNC G-code safety validator with path length & machining duration estimation.

    Fail-closed checks:
      - Work-envelope bounds (`180x150x65 mm` default, configurable) across G0/G1/G2/G3 (G90 & G91)
      - Max spindle RPM (`<= 12000` default)
      - Max feed rate (`<= 1500 mm/min` default)
      - Unguarded tool changes (`M6`/`M06`/`T<n>`) rejected unless explicitly opted-in with spindle off & safe Z
      - Unknown / unsafe M-codes, unsupported G-codes, and `$` GRBL system commands rejected
      - Empty programs rejected
    """
    if not isinstance(gcode_text, str):
        raise ValueError("gcode_text must be a string")
    lim = limits or CncSafetyLimits()
    violations: list[dict[str, Any]] = []

    relative_xyz = False
    unit_scale_mm = 1.0
    modal_motion: str | None = None
    active_feed_mm_min: float | None = None
    active_spindle_rpm = 0.0
    spindle_on = False

    cur_x = 0.0
    cur_y = 0.0
    cur_z = 0.0

    max_rpm_seen = 0.0
    max_feed_seen = 0.0
    min_x_seen: float | None = None
    max_x_seen: float | None = None
    min_y_seen: float | None = None
    max_y_seen: float | None = None
    min_z_seen: float | None = None
    max_z_seen: float | None = None

    rapid_length_mm = 0.0
    cutting_length_mm = 0.0
    estimated_duration_s = 0.0

    lines = gcode_text.splitlines()
    executable_lines = 0

    def _record_bounds(x_lo: float, x_hi: float, y_lo: float, y_hi: float, z_lo: float, z_hi: float) -> None:
        nonlocal min_x_seen, max_x_seen, min_y_seen, max_y_seen, min_z_seen, max_z_seen
        min_x_seen = x_lo if min_x_seen is None else min(min_x_seen, x_lo)
        max_x_seen = x_hi if max_x_seen is None else max(max_x_seen, x_hi)
        min_y_seen = y_lo if min_y_seen is None else min(min_y_seen, y_lo)
        max_y_seen = y_hi if max_y_seen is None else max(max_y_seen, y_hi)
        min_z_seen = z_lo if min_z_seen is None else min(min_z_seen, z_lo)
        max_z_seen = z_hi if max_z_seen is None else max(max_z_seen, z_hi)

    def _check_axis_bounds(line_no: int, cmd: str, axis: str, lo_val: float, hi_val: float, idx: int) -> None:
        min_lim = lim.min_xyz_mm[idx]
        max_lim = lim.work_envelope_mm[idx]
        if lo_val < min_lim - 1e-6 or hi_val > max_lim + 1e-6:
            bad = lo_val if lo_val < min_lim else hi_val
            violations.append(
                {
                    "line": line_no,
                    "code": "OUT_OF_BOUNDS_XYZ",
                    "command": cmd,
                    "message": (
                        f"{axis}={bad:.3f} mm outside CNC work envelope [{min_lim:.1f}, {max_lim:.1f}] mm"
                    ),
                }
            )

    for line_no, raw_line in enumerate(lines, start=1):
        stripped = _strip_cnc_gcode_line(raw_line)
        if not stripped or stripped == "%":
            continue

        executable_lines += 1

        # Reject GRBL controller/EEPROM system commands embedded inside job G-code
        if stripped.startswith("$") or stripped.startswith("!") or stripped.startswith("~") or "\x18" in stripped:
            violations.append(
                {
                    "line": line_no,
                    "code": "UNSAFE_CONTROLLER_COMMAND",
                    "command": stripped[:32],
                    "message": "Embedded GRBL system/realtime command is forbidden inside G-code job stream",
                }
            )
            continue

        # Strip optional leading line number N<digits>
        stripped = re.sub(r"^[Nn]\d+\s*", "", stripped).strip()
        if not stripped:
            continue

        # Verify line consists exclusively of valid G-code words
        leftover = _GCODE_WORD_RE.sub("", stripped).strip()
        if leftover:
            violations.append(
                {
                    "line": line_no,
                    "code": "UNSUPPORTED_TOKEN",
                    "command": stripped[:32],
                    "message": f"Unrecognized non-standard G-code syntax: {leftover!r}",
                }
            )
            continue

        words: list[tuple[str, float]] = []
        parse_failed = False
        for letter, num_s in _GCODE_WORD_RE.findall(stripped):
            try:
                val = float(num_s)
            except ValueError:
                parse_failed = True
                break
            if not math.isfinite(val):
                parse_failed = True
                break
            words.append((letter.upper(), val))
        if parse_failed or not words:
            violations.append(
                {
                    "line": line_no,
                    "code": "MALFORMED_GCODE",
                    "command": stripped[:32],
                    "message": "Malformed or non-finite numeric parameter in G-code line",
                }
            )
            continue

        g_codes: list[str] = []
        m_codes: list[str] = []
        params: dict[str, float] = {}
        has_tool_select = False

        for letter, val in words:
            if letter == "G":
                g_codes.append(_normalize_gm_code("G", val))
            elif letter == "M":
                m_codes.append(_normalize_gm_code("M", val))
            elif letter == "T":
                has_tool_select = True
                params["T"] = val
            else:
                params[letter] = val

        # 1. Validate M-codes & tool-change safety guard
        for mcode in m_codes:
            if mcode == "M6":
                if not lim.allow_tool_change:
                    violations.append(
                        {
                            "line": line_no,
                            "code": "UNGUARDED_TOOL_CHANGE",
                            "command": "M6",
                            "message": "Tool change (M6) rejected fail-closed without allow_tool_change=True",
                        }
                    )
                elif spindle_on or cur_z < lim.tool_change_safe_z_mm - 1e-6:
                    violations.append(
                        {
                            "line": line_no,
                            "code": "UNGUARDED_TOOL_CHANGE",
                            "command": "M6",
                            "message": (
                                f"Guarded tool change requires spindle OFF (spindle_on={spindle_on}) "
                                f"and Z >= {lim.tool_change_safe_z_mm:.1f} mm (cur_z={cur_z:.2f} mm)"
                            ),
                        }
                    )
            elif mcode not in SAFE_CNC_MCODES:
                violations.append(
                    {
                        "line": line_no,
                        "code": "UNSAFE_OR_UNKNOWN_MCODE",
                        "command": mcode,
                        "message": f"Unknown or unsafe M-code {mcode} is blocked by CNC allowlist",
                    }
                )
            elif mcode in ("M3", "M4"):
                spindle_on = True
            elif mcode in ("M5", "M2", "M30"):
                spindle_on = False
                active_spindle_rpm = 0.0

        if has_tool_select and "M6" not in m_codes:
            if not lim.allow_tool_change or spindle_on:
                violations.append(
                    {
                        "line": line_no,
                        "code": "UNGUARDED_TOOL_CHANGE",
                        "command": f"T{int(params['T'])}",
                        "message": "Unguarded tool selection (T) rejected while tool changes disallowed or spindle ON",
                    }
                )

        # 2. Validate S (spindle RPM) & F (feed rate)
        if "S" in params:
            rpm = params["S"]
            if rpm < 0.0:
                violations.append(
                    {
                        "line": line_no,
                        "code": "INVALID_SPINDLE_RPM",
                        "command": "S",
                        "message": f"Negative spindle RPM {rpm} is invalid",
                    }
                )
            else:
                active_spindle_rpm = rpm
                max_rpm_seen = max(max_rpm_seen, rpm)
                if rpm > lim.max_spindle_rpm:
                    violations.append(
                        {
                            "line": line_no,
                            "code": "SPINDLE_OVER_RPM",
                            "command": f"S{rpm:g}",
                            "message": (
                                f"Spindle RPM {rpm:.1f} exceeds safety ceiling {lim.max_spindle_rpm:.1f} RPM"
                            ),
                        }
                    )

        # Apply unit mode G20/G21 before evaluating F & XYZ on this line
        for gcode in g_codes:
            if gcode not in SAFE_CNC_GCODES:
                violations.append(
                    {
                        "line": line_no,
                        "code": "UNSUPPORTED_GCODE",
                        "command": gcode,
                        "message": f"Unsupported or unsafe G-code {gcode} rejected fail-closed",
                    }
                )
            elif gcode == "G20":
                unit_scale_mm = 25.4
            elif gcode == "G21":
                unit_scale_mm = 1.0
            elif gcode == "G90":
                relative_xyz = False
            elif gcode == "G91":
                relative_xyz = True

        if "F" in params:
            feed_mm_min = params["F"] * unit_scale_mm
            if feed_mm_min <= 0.0:
                violations.append(
                    {
                        "line": line_no,
                        "code": "INVALID_FEED_RATE",
                        "command": f"F{params['F']:g}",
                        "message": f"Feed rate {feed_mm_min:.2f} mm/min must be strictly positive",
                    }
                )
            else:
                active_feed_mm_min = feed_mm_min
                max_feed_seen = max(max_feed_seen, feed_mm_min)
                if feed_mm_min > lim.max_feed_mm_min:
                    violations.append(
                        {
                            "line": line_no,
                            "code": "FEED_OVER_LIMIT",
                            "command": f"F{params['F']:g}",
                            "message": (
                                f"Feed rate {feed_mm_min:.1f} mm/min exceeds safety ceiling "
                                f"{lim.max_feed_mm_min:.1f} mm/min"
                            ),
                        }
                    )

        # 3. Non-motion special G-codes (dwell, home, work offset)
        if "G4" in g_codes:
            dwell_s = params.get("P", params.get("S", 0.0))
            if dwell_s < 0.0:
                violations.append(
                    {
                        "line": line_no,
                        "code": "INVALID_DWELL",
                        "command": "G4",
                        "message": f"Negative G4 dwell {dwell_s} is invalid",
                    }
                )
            else:
                estimated_duration_s += dwell_s
            continue

        if "G28" in g_codes:
            if not any(ax in params for ax in ("X", "Y", "Z")):
                cur_x, cur_y, cur_z = 0.0, 0.0, 0.0
            else:
                if "X" in params:
                    cur_x = 0.0
                if "Y" in params:
                    cur_y = 0.0
                if "Z" in params:
                    cur_z = 0.0
            continue

        if "G92" in g_codes:
            if "X" in params:
                cur_x = params["X"] * unit_scale_mm
            if "Y" in params:
                cur_y = params["Y"] * unit_scale_mm
            if "Z" in params:
                cur_z = params["Z"] * unit_scale_mm
            continue

        # 4. Motion commands (explicit or modal continuation of G0/G1/G2/G3)
        line_motion = next((g for g in g_codes if g in ("G0", "G1", "G2", "G3")), None)
        if line_motion is not None:
            modal_motion = line_motion

        has_axis_word = any(ax in params for ax in ("X", "Y", "Z", "I", "J", "K"))
        active_cmd = line_motion or (modal_motion if has_axis_word else None)

        if active_cmd in ("G0", "G1", "G2", "G3") and has_axis_word:
            x0, y0, z0 = cur_x, cur_y, cur_z
            if relative_xyz:
                x1 = cur_x + params.get("X", 0.0) * unit_scale_mm
                y1 = cur_y + params.get("Y", 0.0) * unit_scale_mm
                z1 = cur_z + params.get("Z", 0.0) * unit_scale_mm
            else:
                x1 = params["X"] * unit_scale_mm if "X" in params else cur_x
                y1 = params["Y"] * unit_scale_mm if "Y" in params else cur_y
                z1 = params["Z"] * unit_scale_mm if "Z" in params else cur_z

            if active_cmd in ("G2", "G3") and ("I" in params or "J" in params):
                i_mm = params.get("I", 0.0) * unit_scale_mm
                j_mm = params.get("J", 0.0) * unit_scale_mm
                seg_len, x_lo, x_hi, y_lo, y_hi = _arc_sweep_length_and_extrema(
                    x0, y0, z0, x1, y1, z1, i_mm, j_mm, clockwise=(active_cmd == "G2")
                )
                z_lo, z_hi = min(z0, z1), max(z0, z1)
            elif active_cmd in ("G2", "G3") and "R" in params and abs(params["R"]) > 1e-9:
                r_mm = abs(params["R"]) * unit_scale_mm
                chord_xy = math.hypot(x1 - x0, y1 - y0)
                ratio = min(1.0, chord_xy / (2.0 * r_mm))
                arc_xy = r_mm * 2.0 * math.asin(ratio)
                seg_len = math.hypot(arc_xy, z1 - z0)
                x_lo, x_hi = min(x0, x1), max(x0, x1)
                y_lo, y_hi = min(y0, y1), max(y0, y1)
                z_lo, z_hi = min(z0, z1), max(z0, z1)
            else:
                seg_len = math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2)
                x_lo, x_hi = x1, x1
                y_lo, y_hi = y1, y1
                z_lo, z_hi = z1, z1

            cur_x, cur_y, cur_z = x1, y1, z1

            # Check envelope bounds for moved axes (and arc sweep extrema)
            if "X" in params or active_cmd in ("G2", "G3"):
                _check_axis_bounds(line_no, active_cmd, "X", x_lo, x_hi, 0)
            if "Y" in params or active_cmd in ("G2", "G3"):
                _check_axis_bounds(line_no, active_cmd, "Y", y_lo, y_hi, 1)
            if "Z" in params:
                _check_axis_bounds(line_no, active_cmd, "Z", z_lo, z_hi, 2)

            _record_bounds(
                min(x_lo, x1) if ("X" in params or active_cmd in ("G2", "G3")) else cur_x,
                max(x_hi, x1) if ("X" in params or active_cmd in ("G2", "G3")) else cur_x,
                min(y_lo, y1) if ("Y" in params or active_cmd in ("G2", "G3")) else cur_y,
                max(y_hi, y1) if ("Y" in params or active_cmd in ("G2", "G3")) else cur_y,
                min(z_lo, z1) if "Z" in params else cur_z,
                max(z_hi, z1) if "Z" in params else cur_z,
            )

            if active_cmd == "G0":
                rapid_length_mm += seg_len
                estimated_duration_s += (seg_len / lim.rapid_rate_mm_min) * 60.0
            else:
                cutting_length_mm += seg_len
                eff_feed = active_feed_mm_min if active_feed_mm_min is not None else min(lim.max_feed_mm_min, 300.0)
                estimated_duration_s += (seg_len / eff_feed) * 60.0

        # Ensure spindle state with active_spindle_rpm checked even if S appeared before M3
        if spindle_on and active_spindle_rpm > lim.max_spindle_rpm:
            if not any(v["line"] == line_no and v["code"] == "SPINDLE_OVER_RPM" for v in violations):
                violations.append(
                    {
                        "line": line_no,
                        "code": "SPINDLE_OVER_RPM",
                        "command": "M3/M4",
                        "message": (
                            f"Active spindle RPM {active_spindle_rpm:.1f} exceeds ceiling {lim.max_spindle_rpm:.1f}"
                        ),
                    }
                )

    if executable_lines == 0:
        violations.append(
            {
                "line": 0,
                "code": "EMPTY_GCODE",
                "command": "",
                "message": "CNC G-code contains zero executable commands",
            }
        )

    total_len = rapid_length_mm + cutting_length_mm
    return CncGcodeValidationResult(
        ok=len(violations) == 0,
        violations=violations,
        max_spindle_rpm=round(max_rpm_seen, 2),
        max_feed_mm_min=round(max_feed_seen, 2),
        bounds_mm={
            "min_x": round(min_x_seen, 3) if min_x_seen is not None else None,
            "max_x": round(max_x_seen, 3) if max_x_seen is not None else None,
            "min_y": round(min_y_seen, 3) if min_y_seen is not None else None,
            "max_y": round(max_y_seen, 3) if max_y_seen is not None else None,
            "min_z": round(min_z_seen, 3) if min_z_seen is not None else None,
            "max_z": round(max_z_seen, 3) if max_z_seen is not None else None,
        },
        rapid_length_mm=round(rapid_length_mm, 3),
        cutting_length_mm=round(cutting_length_mm, 3),
        total_path_length_mm=round(total_len, 3),
        estimated_duration_s=round(estimated_duration_s, 3),
        line_count=len(lines),
        executable_lines=executable_lines,
        limits=lim.to_dict(),
    )


class GrblSerialTransport(abc.ABC):
    """Minimal abstract interface for line/byte-oriented GRBL/grblHAL serial transports."""

    endpoint_label: str = "serial://grblhal"

    @abc.abstractmethod
    def query_status(self) -> str:
        """Send `?` real-time query and return raw `<...>` status line."""

    @abc.abstractmethod
    def send_realtime(self, byte_cmd: bytes) -> None:
        """Inject a single real-time byte (`b'!'` or `b'\\x18'`) immediately without locking."""

    @abc.abstractmethod
    def send_gcode_lines(self, lines: list[str]) -> list[str]:
        """Stream validated G-code lines and return controller acknowledgements."""


class MockGrblSerialTransport(GrblSerialTransport):
    """In-memory deterministic GRBL/grblHAL serial-stream mock transport for CI & dry-runs."""

    def __init__(
        self,
        initial_status: str = "<Idle|MPos:0.000,0.000,25.000|FS:0,0>",
        *,
        endpoint_label: str = "serial://mock-grblhal",
    ) -> None:
        self.endpoint_label = endpoint_label
        self._status_line = initial_status
        self.sent_realtime: list[bytes] = []
        self.sent_lines: list[str] = []

    def set_status_line(self, status_line: str) -> None:
        self._status_line = status_line

    def query_status(self) -> str:
        return self._status_line

    def send_realtime(self, byte_cmd: bytes) -> None:
        self.sent_realtime.append(byte_cmd)
        if byte_cmd == GRBL_FEED_HOLD_BYTE:
            self._status_line = "<Hold:0|MPos:0.000,0.000,25.000|FS:0,0|Pn:H>"
        elif byte_cmd == GRBL_ESTOP_RESET_BYTE:
            self._status_line = "<Alarm:1|MPos:0.000,0.000,25.000|FS:0,0>"

    def send_gcode_lines(self, lines: list[str]) -> list[str]:
        acks: list[str] = []
        for line in lines:
            self.sent_lines.append(line)
            acks.append("ok")
        return acks


class GrblHalAdapter:
    """Universal grblHAL / GRBL desktop CNC adapter (`RWC Mill-0`).

    Supports:
      - HTTP/WebUI bridge (`base_url`, fail-closed SSRF guard matching `open_printer_adapters.py`)
      - Serial-stream transport (`serial_transport`, e.g. `MockGrblSerialTransport`)
    """

    protocol = "grblhal"
    STATUS_PATH = "/command?commandText=%3F"
    REALTIME_PATH = "/api/v1/realtime"
    COMMAND_PATH = "/api/v1/command"

    def __init__(
        self,
        base_url: str | None = None,
        *,
        serial_transport: GrblSerialTransport | None = None,
        api_key: str | None = None,
        model: str = "RWC Mill-0 (grblHAL)",
        limits: CncSafetyLimits | None = None,
        telemetry_ttl_s: float = DEFAULT_ACTUATION_TELEMETRY_TTL_S,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        allow_lan: bool = False,
        allow_remote_https: bool = False,
    ) -> None:
        if base_url is None and serial_transport is None:
            raise ValueError("GrblHalAdapter requires either base_url (HTTP bridge) or serial_transport")
        if base_url is not None and serial_transport is not None:
            raise ValueError("Specify either base_url or serial_transport, not both")

        self.allow_lan = bool(allow_lan)
        self.allow_remote_https = bool(allow_remote_https)
        self.base_url: str | None = None
        if base_url is not None:
            validated = validate_printer_url(
                base_url,
                allow_lan=self.allow_lan,
                allow_remote_https=self.allow_remote_https,
            )
            self.base_url = validated.rstrip("/")

        self.serial_transport = serial_transport
        self.model = model
        self.limits = limits or CncSafetyLimits()
        self.telemetry_ttl_s = _finite_float(telemetry_ttl_s, field_name="telemetry_ttl_s", min_val=1.0, max_val=3600.0)
        self.timeout_s = _finite_float(timeout_s, field_name="timeout_s", min_val=0.5, max_val=30.0)
        self._api_key = (api_key or "").strip()
        self._io_lock = threading.Lock()
        self._last_telemetry: CncTelemetry | None = None
        self._estop_latched = False
        self._estop_reason: str | None = None

    def __repr__(self) -> str:
        endpoint = self.base_url or (self.serial_transport.endpoint_label if self.serial_transport else "none")
        return (
            f"GrblHalAdapter(endpoint={endpoint!r}, model={self.model!r}, "
            f"auth_configured={bool(self._effective_secret())}, estop_latched={self._estop_latched})"
        )

    def _effective_secret(self) -> str:
        return self._api_key or os.environ.get("RWC_GRBL_API_KEY", "").strip()

    def _auth_headers(self) -> dict[str, str]:
        sec = self._effective_secret()
        return {"X-Api-Key": sec} if sec else {}

    def _http_call(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        timeout_s: float | None = None,
        lock_free: bool = False,
        expect_json: bool = True,
    ) -> tuple[int, Any]:
        if not self.base_url:
            raise HardwareAdapterError("HTTP call attempted without configured base_url")
        sec = self._effective_secret()
        extra_secrets = (sec,) if sec else ()
        eff_timeout = self.timeout_s if timeout_s is None else timeout_s

        def _do() -> tuple[int, Any]:
            return _http_request(
                self.base_url or "",
                method,
                path,
                body=body,
                headers=self._auth_headers(),
                timeout_s=eff_timeout,
                allow_lan=self.allow_lan,
                allow_remote_https=self.allow_remote_https,
                extra_secrets=extra_secrets,
                expect_json=expect_json,
            )

        if lock_free:
            return _do()
        with self._io_lock:
            return _do()

    def get_telemetry(self, *, now_ts: float | None = None) -> CncTelemetry:
        """Poll real-time GRBL status report and normalize into `CncTelemetry`."""
        ts = time.time() if now_ts is None else float(now_ts)
        if self.serial_transport is not None:
            with self._io_lock:
                raw_line = self.serial_transport.query_status()
            telem = parse_grbl_status(
                raw_line,
                endpoint=self.serial_transport.endpoint_label,
                model=self.model,
                limits=self.limits,
                provenance="OFFLINE_SIMULATION_ONLY",
                physical_device_connected=False,
                captured_epoch=ts,
            )
            self._last_telemetry = telem
            return telem

        _status, raw_text = self._http_call("GET", self.STATUS_PATH, expect_json=False)
        status_str = ""
        if isinstance(raw_text, str):
            text = raw_text.strip()
            if text.startswith("{"):
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise CncProtocolError(f"Malformed JSON status payload from grblHAL HTTP bridge: {exc}") from exc
                if isinstance(parsed, dict):
                    status_str = str(parsed.get("status") or parsed.get("raw") or parsed.get("line") or "").strip()
            else:
                for candidate in text.splitlines():
                    cand = candidate.strip()
                    if cand.startswith("<") and cand.endswith(">"):
                        status_str = cand
                        break
                if not status_str:
                    status_str = text

        telem = parse_grbl_status(
            status_str,
            endpoint=self.base_url or "http://unknown",
            model=self.model,
            limits=self.limits,
            provenance="LIVE_LAN_TELEMETRY",
            physical_device_connected=True,
            captured_epoch=ts,
        )
        self._last_telemetry = telem
        return telem

    def to_rwup_uns_topics(
        self,
        site: str,
        cell: str,
        device: str,
        *,
        telemetry: CncTelemetry | None = None,
        telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
        actuation_policy: str = "human_gated",
        now_ts: float | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Emit canonical RWUP v1 UNS topics for the latest (or freshly polled) CNC telemetry."""
        telem = telemetry if telemetry is not None else (self._last_telemetry or self.get_telemetry(now_ts=now_ts))
        return telem.to_rwup_uns_topics(
            site,
            cell,
            device,
            telemetry_ttl_s=telemetry_ttl_s,
            actuation_policy=actuation_policy,
            estop_latched=self._estop_latched,
            estop_reason=self._estop_reason,
            now_ts=now_ts,
        )

    def validate_gcode(self, gcode_text: str) -> CncGcodeValidationResult:
        """Run dry-run CNC G-code safety validation against this adapter's `CncSafetyLimits`."""
        return validate_cnc_gcode(gcode_text, self.limits)

    # -- Lock-Free Real-Time Safety Commands (Always Allowed Without Actuation Gate) --

    def feed_hold(self, *, reason: str = "operator_feed_hold") -> dict[str, Any]:
        """Lock-free real-time GRBL feed hold (`!`). Always allowed safely without actuation gate."""
        if self.serial_transport is not None:
            self.serial_transport.send_realtime(GRBL_FEED_HOLD_BYTE)
            return {
                "ok": True,
                "protocol": self.protocol,
                "action": "feed_hold",
                "realtime_byte": "!",
                "byte_hex": "21",
                "lock_free": True,
                "gated": False,
                "reason": str(reason)[:160],
                "endpoint": self.serial_transport.endpoint_label,
            }

        status, resp = self._http_call(
            "POST",
            self.REALTIME_PATH,
            body={"command": "!", "byte_hex": "21", "reason": str(reason)[:160]},
            timeout_s=min(self.timeout_s, 3.0),
            lock_free=True,
        )
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "feed_hold",
            "realtime_byte": "!",
            "byte_hex": "21",
            "lock_free": True,
            "gated": False,
            "http_status": status,
            "reason": str(reason)[:160],
            "endpoint": self.base_url,
            "response": resp,
        }

    def estop_reset(self, *, reason: str = "operator_estop_reset") -> dict[str, Any]:
        """Lock-free real-time GRBL soft-reset E-STOP (`\\x18`). Always allowed without actuation gate."""
        clean_reason = str(reason or "operator_estop_reset")[:160]
        self._estop_latched = True
        self._estop_reason = clean_reason

        if self.serial_transport is not None:
            self.serial_transport.send_realtime(GRBL_ESTOP_RESET_BYTE)
            return {
                "ok": True,
                "protocol": self.protocol,
                "action": "estop_reset",
                "realtime_byte": "\\x18",
                "byte_hex": "18",
                "lock_free": True,
                "gated": False,
                "estop_latched": True,
                "reason": clean_reason,
                "endpoint": self.serial_transport.endpoint_label,
            }

        status, resp = self._http_call(
            "POST",
            self.REALTIME_PATH,
            body={"command": "\x18", "byte_hex": "18", "reason": clean_reason},
            timeout_s=min(self.timeout_s, 3.0),
            lock_free=True,
        )
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "estop_reset",
            "realtime_byte": "\\x18",
            "byte_hex": "18",
            "lock_free": True,
            "gated": False,
            "estop_latched": True,
            "http_status": status,
            "reason": clean_reason,
            "endpoint": self.base_url,
            "response": resp,
        }

    def clear_estop_latch(self, *, operator_verified: bool = False) -> dict[str, Any]:
        """Clear software E-STOP latch only after explicit operator inspection."""
        if operator_verified is not True:
            raise ActuationGateError("Refusing to clear CNC E-STOP latch without operator_verified=True")
        self._estop_latched = False
        self._estop_reason = None
        return {"ok": True, "estop_latched": False}

    # -- Strictly Gated Physical Actuation (Spindle Start & Job Run) --

    def _require_cnc_actuation_gate(
        self,
        action: str,
        *,
        actuate: bool,
        confirmation_token: str | None,
        max_telemetry_age_s: float | None = None,
        now_ts: float | None = None,
    ) -> CncTelemetry:
        expected = CNC_ACTION_CONFIRM_TOKENS.get(action)
        if expected is None:
            raise ActuationGateError(f"Unsupported CNC actuation action: {action!r}")
        if actuate is not True:
            raise ActuationGateError(f"Refusing CNC {action}: explicit actuate=True is required (fail-closed)")
        if not isinstance(confirmation_token, str) or not hmac.compare_digest(confirmation_token.strip(), expected):
            raise ActuationGateError(
                f"Refusing CNC {action}: explicit confirmation_token={expected!r} is required (fail-closed)"
            )
        if self._estop_latched:
            raise ActuationGateError(
                f"Refusing CNC {action}: E-STOP is latched ({self._estop_reason or 'latched'}); inspect & reset first"
            )
        telem = self._last_telemetry
        if telem is None:
            raise ActuationGateError(
                f"Refusing CNC {action}: no verified telemetry snapshot; poll get_telemetry() first"
            )
        ttl = self.telemetry_ttl_s if max_telemetry_age_s is None else _finite_float(
            max_telemetry_age_s, field_name="max_telemetry_age_s", min_val=0.5, max_val=3600.0
        )
        ts_now = time.time() if now_ts is None else float(now_ts)
        age_s = ts_now - telem.captured_epoch
        if age_s < -5.0 or age_s > ttl:
            raise ActuationGateError(
                f"Refusing CNC {action}: telemetry is stale (age={age_s:.2f}s > ttl={ttl:.1f}s)"
            )
        if not telem.door_closed:
            raise ActuationGateError(
                f"Refusing CNC {action}: enclosure safety door is OPEN (raw_state={telem.raw_state})"
            )
        if telem.alarm_active or telem.state != "idle":
            raise ActuationGateError(
                f"Refusing CNC {action}: machine must be in 'idle' state with no alarm (got state={telem.state!r})"
            )
        return telem

    def start_spindle(
        self,
        rpm: float,
        *,
        clockwise: bool = True,
        actuate: bool = False,
        confirmation_token: str | None = None,
        max_telemetry_age_s: float | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Start spindle ONLY with explicit gate, valid RPM <= 12000, fresh telemetry, and door closed."""
        self._require_cnc_actuation_gate(
            "start_spindle",
            actuate=actuate,
            confirmation_token=confirmation_token,
            max_telemetry_age_s=max_telemetry_age_s,
            now_ts=now_ts,
        )
        if isinstance(rpm, bool) or not isinstance(rpm, (int, float)) or not math.isfinite(float(rpm)):
            raise CncSafetyError(f"Spindle RPM must be a finite number (got {rpm!r})")
        rpm_val = float(rpm)
        if rpm_val <= 0.0 or rpm_val > self.limits.max_spindle_rpm:
            raise CncSafetyError(
                f"Spindle RPM {rpm_val:.1f} outside safe range (0, {self.limits.max_spindle_rpm:.1f}] RPM"
            )
        gcode_cmd = f"{'M3' if clockwise else 'M4'} S{int(round(rpm_val))}"

        if self.serial_transport is not None:
            with self._io_lock:
                acks = self.serial_transport.send_gcode_lines([gcode_cmd])
            return {
                "ok": True,
                "protocol": self.protocol,
                "action": "start_spindle",
                "command": gcode_cmd,
                "rpm": round(rpm_val, 2),
                "endpoint": self.serial_transport.endpoint_label,
                "acks": acks,
            }

        status, resp = self._http_call("POST", self.COMMAND_PATH, body={"command": gcode_cmd})
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "start_spindle",
            "command": gcode_cmd,
            "rpm": round(rpm_val, 2),
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }

    def run_job(
        self,
        gcode_text: str,
        *,
        actuate: bool = False,
        confirmation_token: str | None = None,
        max_telemetry_age_s: float | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Validate G-code dry-run AND enforce full physical interlock gate before executing a CNC job."""
        self._require_cnc_actuation_gate(
            "run_job",
            actuate=actuate,
            confirmation_token=confirmation_token,
            max_telemetry_age_s=max_telemetry_age_s,
            now_ts=now_ts,
        )
        validation = self.validate_gcode(gcode_text)
        if not validation.ok:
            summary = "; ".join(f"L{v['line']}:{v['code']}" for v in validation.violations[:5])
            raise CncSafetyError(f"Refusing CNC job execution: G-code failed safety validation ({summary})")

        clean_lines = [
            line for line in (_strip_cnc_gcode_line(raw) for raw in gcode_text.splitlines()) if line and line != "%"
        ]
        if self.serial_transport is not None:
            with self._io_lock:
                acks = self.serial_transport.send_gcode_lines(clean_lines)
            return {
                "ok": True,
                "protocol": self.protocol,
                "action": "run_job",
                "lines_sent": len(clean_lines),
                "validation": validation.to_dict(),
                "endpoint": self.serial_transport.endpoint_label,
                "acks": acks,
            }

        status, resp = self._http_call(
            "POST",
            self.COMMAND_PATH,
            body={"gcode": "\n".join(clean_lines), "line_count": len(clean_lines)},
        )
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "run_job",
            "lines_sent": len(clean_lines),
            "validation": validation.to_dict(),
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }

    def build_actuation_envelope(
        self,
        site: str,
        cell: str,
        device: str,
        *,
        command: str,
        confirmation_token: str | None = None,
        actuation_policy: str = "human_gated",
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Build an RWUP v1 `ActuationEnvelope` conforming to `rwc-edge-uns.v1.schema.json`."""
        s = validate_uns_segment(site, field_name="site")
        c = validate_uns_segment(cell, field_name="cell")
        d = validate_uns_segment(device, field_name="device")
        policy = _validate_actuation_policy(actuation_policy)
        ts_now = time.time() if now_ts is None else float(now_ts)
        telem = self._last_telemetry
        age_s = round(max(0.0, ts_now - telem.captured_epoch), 3) if telem is not None else 999999.0
        verified = telem is not None and age_s <= self.telemetry_ttl_s and telem.door_closed and not telem.alarm_active
        token_sha = (
            hashlib.sha256(confirmation_token.strip().encode("utf-8")).hexdigest()
            if isinstance(confirmation_token, str) and confirmation_token.strip()
            else None
        )
        return {
            "schema": RWUP_ACTUATION_SCHEMA,
            "topic": f"rwc/{s}/{c}/{d}/actuation",
            "actuation_policy": policy,
            "command": command,
            "require_human_approval": policy == "human_gated" and command not in ("inspect_only", "emergency_stop"),
            "human_approval_token_sha256": token_sha,
            "telemetry_verified": verified,
            "telemetry_age_s": age_s,
            "telemetry_ttl_s": max(5.0, float(self.telemetry_ttl_s)),
            "estop_active": self._estop_latched,
            "requested_at": _utc_iso(ts_now),
        }


# ===========================================================================
# PART 2: Open Robotic Arm (`SO-101` / Feetech STS3215 / LeRobot) Adapter
# ===========================================================================


@dataclass(frozen=True)
class ArmSafetyLimits:
    """Fail-closed kinematic, thermal, torque, and electrical limits for 6-DOF SO-101 arm."""

    joint_limits_deg: dict[str, tuple[float, float]] = field(
        default_factory=lambda: dict(SO101_DEFAULT_JOINT_LIMITS_DEG)
    )
    max_angular_velocity_deg_s: float = DEFAULT_ARM_MAX_VELOCITY_DEG_S
    max_servo_temp_c: float = HARD_MAX_SERVO_TEMP_C
    max_torque_pct: float = HARD_MAX_TORQUE_PCT
    max_bus_voltage_v: float = DEFAULT_ARM_BUS_VOLTAGE_V
    min_bus_voltage_v: float = MIN_ARM_BUS_VOLTAGE_V
    table_plane_z_mm: float = DEFAULT_TABLE_PLANE_Z_MM

    def __post_init__(self) -> None:
        _finite_float(
            self.max_angular_velocity_deg_s,
            field_name="max_angular_velocity_deg_s",
            min_val=1.0,
            max_val=HARD_MAX_ARM_VELOCITY_DEG_S,
        )
        _finite_float(self.max_servo_temp_c, field_name="max_servo_temp_c", min_val=20.0, max_val=HARD_MAX_SERVO_TEMP_C)
        _finite_float(self.max_torque_pct, field_name="max_torque_pct", min_val=1.0, max_val=HARD_MAX_TORQUE_PCT)
        # Nominal SO-101 bus is <=14.8V; RWC hard ceiling strictly <=48.0V DC
        _finite_float(self.max_bus_voltage_v, field_name="max_bus_voltage_v", min_val=5.0, max_val=HARD_MAX_VOLTAGE_V)
        _finite_float(
            self.min_bus_voltage_v,
            field_name="min_bus_voltage_v",
            min_val=0.0,
            max_val=float(self.max_bus_voltage_v),
        )
        _finite_float(self.table_plane_z_mm, field_name="table_plane_z_mm", min_val=-50.0, max_val=300.0)

        if not isinstance(self.joint_limits_deg, dict):
            raise ValueError("joint_limits_deg must be a dict mapping SO-101 joint names to (min_deg, max_deg)")
        for jname in SO101_JOINT_NAMES:
            if jname not in self.joint_limits_deg:
                raise ValueError(f"joint_limits_deg missing canonical SO-101 joint {jname!r}")
            bounds = self.joint_limits_deg[jname]
            if not isinstance(bounds, (tuple, list)) or len(bounds) != 2:
                raise ValueError(f"joint_limits_deg[{jname!r}] must be a (min_deg, max_deg) pair")
            lo = _finite_float(bounds[0], field_name=f"{jname}.min_deg", min_val=-360.0, max_val=360.0)
            hi = _finite_float(bounds[1], field_name=f"{jname}.max_deg", min_val=-360.0, max_val=360.0)
            if lo >= hi:
                raise ValueError(f"joint_limits_deg[{jname!r}] min ({lo}) must be < max ({hi})")

    def to_dict(self) -> dict[str, Any]:
        return {
            "joint_limits_deg": {k: [float(v[0]), float(v[1])] for k, v in self.joint_limits_deg.items()},
            "max_angular_velocity_deg_s": float(self.max_angular_velocity_deg_s),
            "max_servo_temp_c": float(self.max_servo_temp_c),
            "max_torque_pct": float(self.max_torque_pct),
            "max_bus_voltage_v": float(self.max_bus_voltage_v),
            "min_bus_voltage_v": float(self.min_bus_voltage_v),
            "hard_max_voltage_v": HARD_MAX_VOLTAGE_V,
            "table_plane_z_mm": float(self.table_plane_z_mm),
        }


@dataclass(frozen=True)
class JointTelemetry:
    """Normalized per-servo telemetry for one Feetech STS3215 joint on SO-101."""

    name: str
    servo_id: int
    angle_deg: float
    torque_pct: float
    temp_c: float
    voltage_v: float
    torque_enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_so101_forward_kinematics(
    angles_deg: dict[str, float],
    *,
    table_plane_z_mm: float = DEFAULT_TABLE_PLANE_Z_MM,
) -> dict[str, Any]:
    """Read-only analytical forward kinematics for the 6-DOF SO-101 desktop arm.

    Convention:
      - Base sits on table plane `Z = 0.0 mm`; shoulder pitch axis at `(0, 0, 115.0) mm`.
      - `shoulder_lift = 0 deg`, `elbow_flex = 0 deg`, `wrist_flex = 0 deg` stands upright (+Z).
      - Positive pitch angles bend forward/downward along radial direction `R` rotated by `shoulder_pan`.
      - Checks elbow, wrist, and end-effector tip Z against `table_plane_z_mm` for collision detection.
    """
    for req in ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex"):
        if req not in angles_deg:
            raise ArmSafetyError(f"Forward kinematics missing required joint angle {req!r}")

    pan = math.radians(_finite_float(angles_deg["shoulder_pan"], field_name="shoulder_pan", min_val=-360.0, max_val=360.0))
    t1 = math.radians(_finite_float(angles_deg["shoulder_lift"], field_name="shoulder_lift", min_val=-360.0, max_val=360.0))
    t2 = t1 + math.radians(_finite_float(angles_deg["elbow_flex"], field_name="elbow_flex", min_val=-360.0, max_val=360.0))
    t3 = t2 + math.radians(_finite_float(angles_deg["wrist_flex"], field_name="wrist_flex", min_val=-360.0, max_val=360.0))

    r_elbow = SO101_LINK_UPPER_ARM_MM * math.sin(t1)
    z_elbow = SO101_LINK_BASE_Z_MM + SO101_LINK_UPPER_ARM_MM * math.cos(t1)

    r_wrist = r_elbow + SO101_LINK_FOREARM_MM * math.sin(t2)
    z_wrist = z_elbow + SO101_LINK_FOREARM_MM * math.cos(t2)

    r_tip = r_wrist + SO101_LINK_WRIST_TIP_MM * math.sin(t3)
    z_tip = z_wrist + SO101_LINK_WRIST_TIP_MM * math.cos(t3)

    cos_p = math.cos(pan)
    sin_p = math.sin(pan)

    elbow_xyz = (round(r_elbow * cos_p, 3), round(r_elbow * sin_p, 3), round(z_elbow, 3))
    wrist_xyz = (round(r_wrist * cos_p, 3), round(r_wrist * sin_p, 3), round(z_wrist, 3))
    tip_xyz = (round(r_tip * cos_p, 3), round(r_tip * sin_p, 3), round(z_tip, 3))
    min_z = round(min(z_elbow, z_wrist, z_tip), 3)

    return {
        "elbow_xyz_mm": list(elbow_xyz),
        "wrist_xyz_mm": list(wrist_xyz),
        "end_effector_xyz_mm": list(tip_xyz),
        "min_z_mm": min_z,
        "table_plane_z_mm": float(table_plane_z_mm),
        "above_table_plane": min_z >= float(table_plane_z_mm) - 1e-6,
    }


@dataclass
class ArmTelemetry:
    """Normalized 6-DOF SO-101 arm telemetry with LeRobot vector and RWUP v1 UNS export."""

    protocol: str
    model: str
    endpoint: str
    state: str
    joints: dict[str, JointTelemetry]
    end_effector_xyz_mm: tuple[float, float, float]
    min_link_z_mm: float
    max_temp_c: float
    max_torque_pct: float
    bus_voltage_v: float
    torque_enabled: bool
    captured_epoch: float = field(default_factory=time.time)
    captured_at: str = field(default_factory=_utc_iso)
    provenance: str = "OFFLINE_SIMULATION_ONLY"
    physical_device_connected: bool = False
    safety_alerts: list[str] = field(default_factory=list)

    @property
    def observation_state(self) -> list[float]:
        """LeRobot 6-D `observation.state` joint angle vector in canonical IDs 1..6 order."""
        return [round(self.joints[name].angle_deg, 3) for name in SO101_JOINT_NAMES]

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "model": self.model,
            "endpoint": self.endpoint,
            "state": self.state,
            "joints": {name: self.joints[name].to_dict() for name in SO101_JOINT_NAMES},
            "lerobot_features": list(SO101_LEROBOT_FEATURES),
            "observation_state": self.observation_state,
            "end_effector_xyz_mm": list(self.end_effector_xyz_mm),
            "min_link_z_mm": self.min_link_z_mm,
            "max_temp_c": self.max_temp_c,
            "max_torque_pct": self.max_torque_pct,
            "bus_voltage_v": self.bus_voltage_v,
            "torque_enabled": self.torque_enabled,
            "captured_epoch": self.captured_epoch,
            "captured_at": self.captured_at,
            "provenance": self.provenance,
            "physical_device_connected": self.physical_device_connected,
            "safety_alerts": list(self.safety_alerts),
        }

    def to_rwup_uns_topics(
        self,
        site: str,
        cell: str,
        device: str,
        *,
        telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
        actuation_policy: str = "human_gated",
        estop_latched: bool = False,
        estop_reason: str | None = None,
        now_ts: float | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Emit canonical RWUP v1 UNS topic records (`rwc/{site}/{cell}/{device}/{channel}`)."""
        policy = _validate_actuation_policy(actuation_policy)
        telemetry_payload: dict[str, Any] = {
            "model": self.model,
            "device_class": "robotic_arm",
            "protocol": self.protocol,
            "state": self.state,
            "joints": {name: self.joints[name].to_dict() for name in SO101_JOINT_NAMES},
            "lerobot_features": list(SO101_LEROBOT_FEATURES),
            "observation_state": self.observation_state,
            "end_effector_xyz_mm": list(self.end_effector_xyz_mm),
            "min_link_z_mm": self.min_link_z_mm,
            "max_temp_c": self.max_temp_c,
            "max_torque_pct": self.max_torque_pct,
            "bus_voltage_v": self.bus_voltage_v,
            "torque_enabled": self.torque_enabled,
            "safety_alerts": list(self.safety_alerts),
            "physical_device_connected": self.physical_device_connected,
            "physical_printer_connected": False,
        }
        status_payload: dict[str, Any] = {
            "online": True,
            "collector": "OpenArmKinematicsAdapter",
            "provenance": self.provenance,
            "actuation_policy": policy,
            "torque_enabled": self.torque_enabled,
            "estop_latched": bool(estop_latched),
        }
        estop_payload: dict[str, Any] = {
            "state": "confirmed" if estop_latched else "standby",
            "latched": bool(estop_latched),
            "reason": str(estop_reason)[:160] if estop_reason is not None else None,
        }
        return _build_uns_topic_records(
            site=site,
            cell=cell,
            device=device,
            telemetry_payload=telemetry_payload,
            status_payload=status_payload,
            estop_payload=estop_payload,
            captured_epoch=self.captured_epoch,
            captured_at=self.captured_at,
            provenance=self.provenance,
            telemetry_ttl_s=telemetry_ttl_s,
            now_ts=now_ts,
        )

    def to_rwup_edge_snapshot(
        self,
        site: str,
        cell: str,
        device: str,
        *,
        telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
        actuation_policy: str = "human_gated",
        estop_latched: bool = False,
        estop_reason: str | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Emit a complete `rwc.uns.v1` EdgeSnapshot validating against `rwc-edge-uns.v1.schema.json`."""
        topics = self.to_rwup_uns_topics(
            site,
            cell,
            device,
            telemetry_ttl_s=telemetry_ttl_s,
            actuation_policy=actuation_policy,
            estop_latched=estop_latched,
            estop_reason=estop_reason,
            now_ts=now_ts,
        )
        return _wrap_rwup_edge_snapshot(
            site=site,
            cell=cell,
            device=device,
            topics=topics,
            telemetry_ttl_s=telemetry_ttl_s,
            now_ts=now_ts,
        )


@dataclass
class ArmTrajectoryValidationResult:
    """Fail-closed validation verdict for a 6-DOF SO-101 joint-space trajectory."""

    ok: bool
    violations: list[dict[str, Any]]
    waypoint_count: int
    duration_s: float
    max_velocity_deg_s: float
    min_z_mm: float | None
    max_temp_c: float | None
    max_torque_pct: float | None
    max_voltage_v: float | None
    limits: dict[str, Any]

    @property
    def safe(self) -> bool:
        return self.ok

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "safe": self.ok,
            "violations": list(self.violations),
            "waypoint_count": self.waypoint_count,
            "duration_s": self.duration_s,
            "max_velocity_deg_s": self.max_velocity_deg_s,
            "min_z_mm": self.min_z_mm,
            "max_temp_c": self.max_temp_c,
            "max_torque_pct": self.max_torque_pct,
            "max_voltage_v": self.max_voltage_v,
            "limits": dict(self.limits),
        }


def _check_servo_electrical_and_thermal(
    *,
    source: str,
    joint_name: str,
    temp_c: float | None,
    torque_pct: float | None,
    voltage_v: float | None,
    limits: ArmSafetyLimits,
    violations: list[dict[str, Any]],
) -> None:
    if temp_c is not None:
        if isinstance(temp_c, bool) or not isinstance(temp_c, (int, float)) or not math.isfinite(float(temp_c)):
            violations.append(
                {
                    "source": source,
                    "joint": joint_name,
                    "code": "INVALID_TEMPERATURE",
                    "message": f"{joint_name} temperature {temp_c!r} is invalid",
                }
            )
        else:
            t = float(temp_c)
            if t < -20.0 or t > limits.max_servo_temp_c:
                violations.append(
                    {
                        "source": source,
                        "joint": joint_name,
                        "code": "SERVO_OVER_TEMP",
                        "message": f"{joint_name} temp {t:.1f} C exceeds ceiling {limits.max_servo_temp_c:.1f} C",
                    }
                )

    if torque_pct is not None:
        if isinstance(torque_pct, bool) or not isinstance(torque_pct, (int, float)) or not math.isfinite(float(torque_pct)):
            violations.append(
                {
                    "source": source,
                    "joint": joint_name,
                    "code": "INVALID_TORQUE",
                    "message": f"{joint_name} torque {torque_pct!r} is invalid",
                }
            )
        else:
            tq = float(torque_pct)
            if tq < 0.0 or tq > limits.max_torque_pct:
                violations.append(
                    {
                        "source": source,
                        "joint": joint_name,
                        "code": "SERVO_OVER_TORQUE",
                        "message": f"{joint_name} torque {tq:.1f}% exceeds ceiling {limits.max_torque_pct:.1f}%",
                    }
                )

    if voltage_v is not None:
        if isinstance(voltage_v, bool) or not isinstance(voltage_v, (int, float)) or not math.isfinite(float(voltage_v)):
            violations.append(
                {
                    "source": source,
                    "joint": joint_name,
                    "code": "INVALID_VOLTAGE",
                    "message": f"{joint_name} voltage {voltage_v!r} is invalid",
                }
            )
        else:
            v = float(voltage_v)
            if v > HARD_MAX_VOLTAGE_V:
                violations.append(
                    {
                        "source": source,
                        "joint": joint_name,
                        "code": "OVER_VOLTAGE_HARD_CEILING",
                        "message": (
                            f"{joint_name} voltage {v:.2f} V exceeds RWC hard 48.0 V DC safety ceiling"
                        ),
                    }
                )
            elif v > limits.max_bus_voltage_v:
                violations.append(
                    {
                        "source": source,
                        "joint": joint_name,
                        "code": "BUS_OVER_VOLTAGE",
                        "message": (
                            f"{joint_name} bus voltage {v:.2f} V exceeds limit {limits.max_bus_voltage_v:.2f} V"
                        ),
                    }
                )
            elif v < limits.min_bus_voltage_v:
                violations.append(
                    {
                        "source": source,
                        "joint": joint_name,
                        "code": "BUS_UNDER_VOLTAGE",
                        "message": (
                            f"{joint_name} bus voltage {v:.2f} V below minimum {limits.min_bus_voltage_v:.2f} V"
                        ),
                    }
                )


def _extract_waypoint_angles(
    wp: dict[str, Any],
    *,
    wp_index: int,
    limits: ArmSafetyLimits,
    violations: list[dict[str, Any]],
) -> tuple[dict[str, float] | None, float | None, float | None, float | None]:
    """Extract canonical 6-joint angles and optional electrical/thermal readings from a waypoint."""
    joints_obj = wp.get("joints") if isinstance(wp.get("joints"), dict) else wp
    angles: dict[str, float] = {}
    max_temp: float | None = None
    max_torque: float | None = None
    max_volt: float | None = None

    # Optional waypoint-level electrical/thermal overrides
    wp_temp = wp.get("temp_c")
    wp_torque = wp.get("torque_pct")
    wp_volt = wp.get("voltage_v", wp.get("bus_voltage_v"))
    if wp_temp is not None or wp_torque is not None or wp_volt is not None:
        _check_servo_electrical_and_thermal(
            source=f"waypoint[{wp_index}]",
            joint_name="bus",
            temp_c=wp_temp,
            torque_pct=wp_torque,
            voltage_v=wp_volt,
            limits=limits,
            violations=violations,
        )
        if isinstance(wp_temp, (int, float)) and not isinstance(wp_temp, bool) and math.isfinite(float(wp_temp)):
            max_temp = float(wp_temp)
        if isinstance(wp_torque, (int, float)) and not isinstance(wp_torque, bool) and math.isfinite(float(wp_torque)):
            max_torque = float(wp_torque)
        if isinstance(wp_volt, (int, float)) and not isinstance(wp_volt, bool) and math.isfinite(float(wp_volt)):
            max_volt = float(wp_volt)

    all_angles_valid = True
    for jname in SO101_JOINT_NAMES:
        if jname not in joints_obj:
            violations.append(
                {
                    "source": f"waypoint[{wp_index}]",
                    "joint": jname,
                    "code": "MISSING_JOINT",
                    "message": f"Waypoint {wp_index} missing required SO-101 joint {jname!r}",
                }
            )
            all_angles_valid = False
            continue

        raw_val = joints_obj[jname]
        if isinstance(raw_val, dict):
            ang = raw_val.get("angle_deg")
            jt = raw_val.get("temp_c")
            jtq = raw_val.get("torque_pct")
            jv = raw_val.get("voltage_v")
            _check_servo_electrical_and_thermal(
                source=f"waypoint[{wp_index}]",
                joint_name=jname,
                temp_c=jt,
                torque_pct=jtq,
                voltage_v=jv,
                limits=limits,
                violations=violations,
            )
            if isinstance(jt, (int, float)) and not isinstance(jt, bool) and math.isfinite(float(jt)):
                max_temp = float(jt) if max_temp is None else max(max_temp, float(jt))
            if isinstance(jtq, (int, float)) and not isinstance(jtq, bool) and math.isfinite(float(jtq)):
                max_torque = float(jtq) if max_torque is None else max(max_torque, float(jtq))
            if isinstance(jv, (int, float)) and not isinstance(jv, bool) and math.isfinite(float(jv)):
                max_volt = float(jv) if max_volt is None else max(max_volt, float(jv))
        else:
            ang = raw_val

        if isinstance(ang, bool) or not isinstance(ang, (int, float)) or not math.isfinite(float(ang)):
            violations.append(
                {
                    "source": f"waypoint[{wp_index}]",
                    "joint": jname,
                    "code": "INVALID_ANGLE",
                    "message": f"Waypoint {wp_index} joint {jname!r} angle {ang!r} is not finite",
                }
            )
            all_angles_valid = False
            continue

        ang_f = float(ang)
        lo, hi = limits.joint_limits_deg[jname]
        if ang_f < lo or ang_f > hi:
            violations.append(
                {
                    "source": f"waypoint[{wp_index}]",
                    "joint": jname,
                    "code": "JOINT_LIMIT_EXCEEDED",
                    "message": f"Waypoint {wp_index} {jname}={ang_f:.2f} deg outside mechanical limits [{lo:.1f}, {hi:.1f}]",
                }
            )
        angles[jname] = ang_f

    return (angles if all_angles_valid else None), max_temp, max_torque, max_volt


def validate_arm_trajectory(
    waypoints: list[dict[str, Any]],
    *,
    telemetry: ArmTelemetry | dict[str, Any] | None = None,
    limits: ArmSafetyLimits | None = None,
) -> ArmTrajectoryValidationResult:
    """Fail-closed safety validator for 6-DOF SO-101 arm trajectories.

    Enforces:
      - Per-joint mechanical angle limits (`SO101_DEFAULT_JOINT_LIMITS_DEG`)
      - Max angular velocity (`deg/s`) between consecutive waypoints (and from current pose when `telemetry` given)
      - Forward-kinematics table-plane collision check (`Z >= table_plane_z_mm`) at waypoints & mid-segment samples
      - Servo temperature (`<= 65 C`), torque (`<= 80%`), and bus voltage (`<= 14.8 V` / strictly `<= 48 V` DC)
    """
    lim = limits or ArmSafetyLimits()
    violations: list[dict[str, Any]] = []
    max_vel_seen = 0.0
    min_z_seen: float | None = None
    max_temp_seen: float | None = None
    max_torque_seen: float | None = None
    max_voltage_seen: float | None = None

    # 1. Validate live / provided telemetry electrical & thermal state first (fail-closed)
    initial_angles: dict[str, float] | None = None
    if telemetry is not None:
        if isinstance(telemetry, ArmTelemetry):
            initial_angles = {n: telemetry.joints[n].angle_deg for n in SO101_JOINT_NAMES}
            for jname in SO101_JOINT_NAMES:
                jt = telemetry.joints[jname]
                _check_servo_electrical_and_thermal(
                    source="telemetry",
                    joint_name=jname,
                    temp_c=jt.temp_c,
                    torque_pct=jt.torque_pct,
                    voltage_v=jt.voltage_v,
                    limits=lim,
                    violations=violations,
                )
                max_temp_seen = jt.temp_c if max_temp_seen is None else max(max_temp_seen, jt.temp_c)
                max_torque_seen = jt.torque_pct if max_torque_seen is None else max(max_torque_seen, jt.torque_pct)
                max_voltage_seen = jt.voltage_v if max_voltage_seen is None else max(max_voltage_seen, jt.voltage_v)
        elif isinstance(telemetry, dict):
            joints_map = telemetry.get("joints") if isinstance(telemetry.get("joints"), dict) else {}
            extracted_init: dict[str, float] = {}
            for jname in SO101_JOINT_NAMES:
                jobj = joints_map.get(jname)
                if isinstance(jobj, dict):
                    ang = jobj.get("angle_deg")
                    if isinstance(ang, (int, float)) and not isinstance(ang, bool) and math.isfinite(float(ang)):
                        extracted_init[jname] = float(ang)
                    tc = jobj.get("temp_c")
                    tq = jobj.get("torque_pct")
                    vv = jobj.get("voltage_v")
                    _check_servo_electrical_and_thermal(
                        source="telemetry",
                        joint_name=jname,
                        temp_c=tc,
                        torque_pct=tq,
                        voltage_v=vv,
                        limits=lim,
                        violations=violations,
                    )
                    if isinstance(tc, (int, float)) and not isinstance(tc, bool) and math.isfinite(float(tc)):
                        max_temp_seen = float(tc) if max_temp_seen is None else max(max_temp_seen, float(tc))
                    if isinstance(tq, (int, float)) and not isinstance(tq, bool) and math.isfinite(float(tq)):
                        max_torque_seen = float(tq) if max_torque_seen is None else max(max_torque_seen, float(tq))
                    if isinstance(vv, (int, float)) and not isinstance(vv, bool) and math.isfinite(float(vv)):
                        max_voltage_seen = float(vv) if max_voltage_seen is None else max(max_voltage_seen, float(vv))
            if len(extracted_init) == len(SO101_JOINT_NAMES):
                initial_angles = extracted_init
            # Also check top-level telemetry overrides if provided
            top_v = telemetry.get("bus_voltage_v", telemetry.get("voltage_v"))
            top_t = telemetry.get("max_temp_c", telemetry.get("temp_c"))
            top_q = telemetry.get("max_torque_pct", telemetry.get("torque_pct"))
            if top_v is not None or top_t is not None or top_q is not None:
                _check_servo_electrical_and_thermal(
                    source="telemetry",
                    joint_name="bus",
                    temp_c=top_t,
                    torque_pct=top_q,
                    voltage_v=top_v,
                    limits=lim,
                    violations=violations,
                )
                if isinstance(top_t, (int, float)) and not isinstance(top_t, bool) and math.isfinite(float(top_t)):
                    max_temp_seen = float(top_t) if max_temp_seen is None else max(max_temp_seen, float(top_t))
                if isinstance(top_q, (int, float)) and not isinstance(top_q, bool) and math.isfinite(float(top_q)):
                    max_torque_seen = float(top_q) if max_torque_seen is None else max(max_torque_seen, float(top_q))
                if isinstance(top_v, (int, float)) and not isinstance(top_v, bool) and math.isfinite(float(top_v)):
                    max_voltage_seen = float(top_v) if max_voltage_seen is None else max(max_voltage_seen, float(top_v))

    if not isinstance(waypoints, list) or not waypoints:
        violations.append(
            {
                "source": "trajectory",
                "joint": "*",
                "code": "EMPTY_TRAJECTORY",
                "message": "Arm trajectory must contain at least one waypoint",
            }
        )
        return ArmTrajectoryValidationResult(
            ok=False,
            violations=violations,
            waypoint_count=0,
            duration_s=0.0,
            max_velocity_deg_s=0.0,
            min_z_mm=None,
            max_temp_c=round(max_temp_seen, 2) if max_temp_seen is not None else None,
            max_torque_pct=round(max_torque_seen, 2) if max_torque_seen is not None else None,
            max_voltage_v=round(max_voltage_seen, 2) if max_voltage_seen is not None else None,
            limits=lim.to_dict(),
        )

    prev_t: float | None = None
    prev_angles: dict[str, float] | None = None
    first_t: float | None = None
    last_t: float = 0.0

    for idx, wp in enumerate(waypoints):
        if not isinstance(wp, dict):
            violations.append(
                {
                    "source": f"waypoint[{idx}]",
                    "joint": "*",
                    "code": "INVALID_WAYPOINT",
                    "message": f"Waypoint {idx} must be a dict",
                }
            )
            continue

        # Timestamp handling (`t_s` or cumulative `dt_s`)
        t_raw = wp.get("t_s")
        dt_raw = wp.get("dt_s")
        cur_t: float | None = None
        if t_raw is not None:
            if isinstance(t_raw, bool) or not isinstance(t_raw, (int, float)) or not math.isfinite(float(t_raw)):
                violations.append(
                    {
                        "source": f"waypoint[{idx}]",
                        "joint": "*",
                        "code": "INVALID_TIME",
                        "message": f"Waypoint {idx} t_s={t_raw!r} must be a finite non-negative number",
                    }
                )
            else:
                cur_t = float(t_raw)
                if cur_t < 0.0:
                    violations.append(
                        {
                            "source": f"waypoint[{idx}]",
                            "joint": "*",
                            "code": "INVALID_TIME",
                            "message": f"Waypoint {idx} t_s={cur_t} must be >= 0",
                        }
                    )
        elif dt_raw is not None:
            if isinstance(dt_raw, bool) or not isinstance(dt_raw, (int, float)) or not math.isfinite(float(dt_raw)):
                violations.append(
                    {
                        "source": f"waypoint[{idx}]",
                        "joint": "*",
                        "code": "INVALID_TIME",
                        "message": f"Waypoint {idx} dt_s={dt_raw!r} must be finite",
                    }
                )
            else:
                dt_f = float(dt_raw)
                if dt_f <= 0.0:
                    violations.append(
                        {
                            "source": f"waypoint[{idx}]",
                            "joint": "*",
                            "code": "NON_MONOTONIC_TIME",
                            "message": f"Waypoint {idx} dt_s={dt_f} must be strictly > 0",
                        }
                    )
                else:
                    cur_t = (prev_t or 0.0) + dt_f
        elif len(waypoints) == 1:
            cur_t = 0.0
        else:
            violations.append(
                {
                    "source": f"waypoint[{idx}]",
                    "joint": "*",
                    "code": "MISSING_TIME",
                    "message": f"Waypoint {idx} must specify t_s or dt_s for multi-waypoint trajectories",
                }
            )

        angles, wp_max_t, wp_max_q, wp_max_v = _extract_waypoint_angles(
            wp, wp_index=idx, limits=lim, violations=violations
        )
        if wp_max_t is not None:
            max_temp_seen = wp_max_t if max_temp_seen is None else max(max_temp_seen, wp_max_t)
        if wp_max_q is not None:
            max_torque_seen = wp_max_q if max_torque_seen is None else max(max_torque_seen, wp_max_q)
        if wp_max_v is not None:
            max_voltage_seen = wp_max_v if max_voltage_seen is None else max(max_voltage_seen, wp_max_v)

        if angles is not None:
            # Forward-kinematics table-plane collision check at waypoint
            fk = compute_so101_forward_kinematics(angles, table_plane_z_mm=lim.table_plane_z_mm)
            min_z_seen = fk["min_z_mm"] if min_z_seen is None else min(min_z_seen, fk["min_z_mm"])
            if not fk["above_table_plane"]:
                violations.append(
                    {
                        "source": f"waypoint[{idx}]",
                        "joint": "end_effector",
                        "code": "TABLE_PLANE_COLLISION",
                        "message": (
                            f"Waypoint {idx} FK min Z={fk['min_z_mm']:.2f} mm collides below table plane "
                            f"Z={lim.table_plane_z_mm:.2f} mm (tip={fk['end_effector_xyz_mm']})"
                        ),
                    }
                )

            # Velocity check from initial telemetry pose -> waypoint[0] when cur_t > 0
            if idx == 0 and initial_angles is not None and cur_t is not None and cur_t > 0.0:
                for jname in SO101_JOINT_NAMES:
                    vel = abs(angles[jname] - initial_angles[jname]) / cur_t
                    max_vel_seen = max(max_vel_seen, vel)
                    if vel > lim.max_angular_velocity_deg_s + 1e-6:
                        violations.append(
                            {
                                "source": "telemetry->waypoint[0]",
                                "joint": jname,
                                "code": "ANGULAR_VELOCITY_EXCEEDED",
                                "message": (
                                    f"Joint {jname} initial transition speed {vel:.2f} deg/s exceeds "
                                    f"limit {lim.max_angular_velocity_deg_s:.1f} deg/s"
                                ),
                            }
                        )

            # Consecutive waypoint velocity & mid-segment FK collision check
            if prev_t is not None and cur_t is not None:
                dt_seg = cur_t - prev_t
                if dt_seg <= 0.0:
                    violations.append(
                        {
                            "source": f"waypoint[{idx}]",
                            "joint": "*",
                            "code": "NON_MONOTONIC_TIME",
                            "message": f"Waypoint {idx} t_s={cur_t} must be strictly greater than prev t_s={prev_t}",
                        }
                    )
                elif prev_angles is not None:
                    for jname in SO101_JOINT_NAMES:
                        vel = abs(angles[jname] - prev_angles[jname]) / dt_seg
                        max_vel_seen = max(max_vel_seen, vel)
                        if vel > lim.max_angular_velocity_deg_s + 1e-6:
                            violations.append(
                                {
                                    "source": f"waypoint[{idx - 1}->{idx}]",
                                    "joint": jname,
                                    "code": "ANGULAR_VELOCITY_EXCEEDED",
                                    "message": (
                                        f"Joint {jname} angular velocity {vel:.2f} deg/s exceeds "
                                        f"limit {lim.max_angular_velocity_deg_s:.1f} deg/s"
                                    ),
                                }
                            )
                    # Check 4 intermediate interpolated samples for mid-segment table collision
                    for step in (0.2, 0.4, 0.6, 0.8):
                        interp = {
                            jn: prev_angles[jn] + (angles[jn] - prev_angles[jn]) * step for jn in SO101_JOINT_NAMES
                        }
                        mid_fk = compute_so101_forward_kinematics(interp, table_plane_z_mm=lim.table_plane_z_mm)
                        min_z_seen = min(min_z_seen, mid_fk["min_z_mm"])
                        if not mid_fk["above_table_plane"]:
                            violations.append(
                                {
                                    "source": f"segment[{idx - 1}->{idx}@{step:.1f}]",
                                    "joint": "end_effector",
                                    "code": "TABLE_PLANE_COLLISION",
                                    "message": (
                                        f"Mid-segment FK min Z={mid_fk['min_z_mm']:.2f} mm dips below table plane "
                                        f"Z={lim.table_plane_z_mm:.2f} mm"
                                    ),
                                }
                            )
                            break

            prev_angles = angles

        if cur_t is not None:
            if first_t is None:
                first_t = cur_t
            last_t = cur_t
            prev_t = cur_t

    duration_s = round(max(0.0, last_t - (first_t or 0.0)), 3)
    return ArmTrajectoryValidationResult(
        ok=len(violations) == 0,
        violations=violations,
        waypoint_count=len(waypoints),
        duration_s=duration_s,
        max_velocity_deg_s=round(max_vel_seen, 3),
        min_z_mm=round(min_z_seen, 3) if min_z_seen is not None else None,
        max_temp_c=round(max_temp_seen, 2) if max_temp_seen is not None else None,
        max_torque_pct=round(max_torque_seen, 2) if max_torque_seen is not None else None,
        max_voltage_v=round(max_voltage_seen, 2) if max_voltage_seen is not None else None,
        limits=lim.to_dict(),
    )


class ArmBusTransport(abc.ABC):
    """Abstract bus-servo transport for 6-DOF SO-101 (`Feetech STS3215`)."""

    endpoint_label: str = "serial://so101-sts3215"

    @abc.abstractmethod
    def read_joints(self) -> dict[str, dict[str, Any]]:
        """Read normalized raw servo telemetry dicts for all 6 canonical SO-101 joints."""

    @abc.abstractmethod
    def disable_all_torque(self) -> dict[str, Any]:
        """Broadcast immediate torque-off (`torque_enable=0`) to all 6 servos lock-free."""

    @abc.abstractmethod
    def send_trajectory(self, waypoints: list[dict[str, Any]]) -> dict[str, Any]:
        """Stream pre-validated trajectory waypoints to bus servos."""


class MockFeetechArmTransport(ArmBusTransport):
    """Deterministic offline mock transport for SO-101 6-DOF Feetech STS3215 bus."""

    def __init__(
        self,
        initial_joints: dict[str, dict[str, Any]] | None = None,
        *,
        endpoint_label: str = "serial://mock-so101-sts3215",
    ) -> None:
        self.endpoint_label = endpoint_label
        defaults: dict[str, dict[str, Any]] = {
            "shoulder_pan": {"angle_deg": 0.0, "torque_pct": 12.0, "temp_c": 34.0, "voltage_v": 12.1},
            "shoulder_lift": {"angle_deg": 20.0, "torque_pct": 24.0, "temp_c": 36.5, "voltage_v": 12.1},
            "elbow_flex": {"angle_deg": 35.0, "torque_pct": 18.0, "temp_c": 35.2, "voltage_v": 12.1},
            "wrist_flex": {"angle_deg": 15.0, "torque_pct": 10.0, "temp_c": 33.0, "voltage_v": 12.1},
            "wrist_roll": {"angle_deg": 0.0, "torque_pct": 6.0, "temp_c": 32.0, "voltage_v": 12.1},
            "gripper": {"angle_deg": 10.0, "torque_pct": 15.0, "temp_c": 33.5, "voltage_v": 12.1},
        }
        if initial_joints:
            for k, v in initial_joints.items():
                if k in defaults:
                    defaults[k] = {**defaults[k], **v}
        self._joints = defaults
        self.torque_enabled = True
        self.estop_count = 0
        self.executed_trajectories: list[list[dict[str, Any]]] = []

    def set_joint_state(self, joint_name: str, **updates: Any) -> None:
        if joint_name not in self._joints:
            raise ValueError(f"Unknown SO-101 joint {joint_name!r}")
        self._joints[joint_name].update(updates)

    def read_joints(self) -> dict[str, dict[str, Any]]:
        return {
            name: {**vals, "torque_enabled": self.torque_enabled}
            for name, vals in self._joints.items()
        }

    def disable_all_torque(self) -> dict[str, Any]:
        self.torque_enabled = False
        self.estop_count += 1
        for vals in self._joints.values():
            vals["torque_pct"] = 0.0
        return {
            "broadcast_id": "0xFE",
            "servo_ids": list(SO101_SERVO_IDS.values()),
            "torque_enabled": False,
        }

    def send_trajectory(self, waypoints: list[dict[str, Any]]) -> dict[str, Any]:
        self.executed_trajectories.append(waypoints)
        last = waypoints[-1]
        jmap = last.get("joints") if isinstance(last.get("joints"), dict) else last
        for name in SO101_JOINT_NAMES:
            raw = jmap[name]
            self._joints[name]["angle_deg"] = float(raw["angle_deg"] if isinstance(raw, dict) else raw)
        return {"accepted_waypoints": len(waypoints)}


class OpenArmKinematicsAdapter:
    """Universal 6-DOF SO-101 (`Feetech STS3215` / `LeRobot`) robotic arm adapter.

    Supports:
      - HTTP telemetry/control bridge (`base_url`, fail-closed SSRF guard matching `open_printer_adapters.py`)
      - Bus-servo serial transport (`bus_transport`, e.g. `MockFeetechArmTransport`)
    """

    protocol = "so101_feetech_sts3215"
    TELEMETRY_PATH = "/api/v1/arm/telemetry"
    ESTOP_TORQUE_PATH = "/api/v1/arm/estop/torque-disable"
    TRAJECTORY_PATH = "/api/v1/arm/trajectory"

    def __init__(
        self,
        base_url: str | None = None,
        *,
        bus_transport: ArmBusTransport | None = None,
        api_key: str | None = None,
        model: str = "SO-101 (6-DOF Feetech STS3215 / LeRobot)",
        limits: ArmSafetyLimits | None = None,
        telemetry_ttl_s: float = DEFAULT_ACTUATION_TELEMETRY_TTL_S,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        allow_lan: bool = False,
        allow_remote_https: bool = False,
    ) -> None:
        if base_url is None and bus_transport is None:
            raise ValueError("OpenArmKinematicsAdapter requires either base_url or bus_transport")
        if base_url is not None and bus_transport is not None:
            raise ValueError("Specify either base_url or bus_transport, not both")

        self.allow_lan = bool(allow_lan)
        self.allow_remote_https = bool(allow_remote_https)
        self.base_url: str | None = None
        if base_url is not None:
            validated = validate_printer_url(
                base_url,
                allow_lan=self.allow_lan,
                allow_remote_https=self.allow_remote_https,
            )
            self.base_url = validated.rstrip("/")

        self.bus_transport = bus_transport
        self.model = model
        self.limits = limits or ArmSafetyLimits()
        self.telemetry_ttl_s = _finite_float(telemetry_ttl_s, field_name="telemetry_ttl_s", min_val=1.0, max_val=3600.0)
        self.timeout_s = _finite_float(timeout_s, field_name="timeout_s", min_val=0.5, max_val=30.0)
        self._api_key = (api_key or "").strip()
        self._io_lock = threading.Lock()
        self._last_telemetry: ArmTelemetry | None = None
        self._estop_latched = False
        self._estop_reason: str | None = None

    def __repr__(self) -> str:
        endpoint = self.base_url or (self.bus_transport.endpoint_label if self.bus_transport else "none")
        return (
            f"OpenArmKinematicsAdapter(endpoint={endpoint!r}, model={self.model!r}, "
            f"auth_configured={bool(self._effective_secret())}, estop_latched={self._estop_latched})"
        )

    def _effective_secret(self) -> str:
        return self._api_key or os.environ.get("RWC_ARM_API_KEY", "").strip()

    def _auth_headers(self) -> dict[str, str]:
        sec = self._effective_secret()
        return {"X-Api-Key": sec} if sec else {}

    def _http_call(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        timeout_s: float | None = None,
        lock_free: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        if not self.base_url:
            raise HardwareAdapterError("HTTP call attempted without configured base_url")
        sec = self._effective_secret()
        extra_secrets = (sec,) if sec else ()
        eff_timeout = self.timeout_s if timeout_s is None else timeout_s

        def _do() -> tuple[int, dict[str, Any]]:
            return _http_request(
                self.base_url or "",
                method,
                path,
                body=body,
                headers=self._auth_headers(),
                timeout_s=eff_timeout,
                allow_lan=self.allow_lan,
                allow_remote_https=self.allow_remote_https,
                extra_secrets=extra_secrets,
                expect_json=True,
            )

        if lock_free:
            return _do()
        with self._io_lock:
            return _do()

    def _normalize_joints_payload(
        self,
        raw_joints: dict[str, Any],
        *,
        endpoint: str,
        provenance: str,
        physical_device_connected: bool,
        now_ts: float,
    ) -> ArmTelemetry:
        if not isinstance(raw_joints, dict):
            raise ArmSafetyError("Arm telemetry payload missing 'joints' dict")

        joints: dict[str, JointTelemetry] = {}
        angles_map: dict[str, float] = {}
        alerts: list[str] = []
        any_torque_enabled = False
        max_temp = -999.0
        max_torque = 0.0
        max_volt = 0.0

        for name in SO101_JOINT_NAMES:
            raw = raw_joints.get(name)
            if not isinstance(raw, dict):
                raise ArmSafetyError(f"Arm telemetry missing canonical SO-101 joint {name!r}")
            angle = _finite_float(raw.get("angle_deg"), field_name=f"{name}.angle_deg", min_val=-360.0, max_val=360.0)
            torque = _finite_float(raw.get("torque_pct"), field_name=f"{name}.torque_pct", min_val=0.0, max_val=200.0)
            temp = _finite_float(raw.get("temp_c"), field_name=f"{name}.temp_c", min_val=-40.0, max_val=200.0)
            volt = _finite_float(raw.get("voltage_v"), field_name=f"{name}.voltage_v", min_val=0.0, max_val=500.0)
            tq_en = bool(raw.get("torque_enabled", not self._estop_latched))
            any_torque_enabled = any_torque_enabled or tq_en

            joints[name] = JointTelemetry(
                name=name,
                servo_id=SO101_SERVO_IDS[name],
                angle_deg=round(angle, 3),
                torque_pct=round(torque, 2),
                temp_c=round(temp, 2),
                voltage_v=round(volt, 2),
                torque_enabled=tq_en,
            )
            angles_map[name] = angle
            max_temp = max(max_temp, temp)
            max_torque = max(max_torque, torque)
            max_volt = max(max_volt, volt)

            lo, hi = self.limits.joint_limits_deg[name]
            if angle < lo or angle > hi:
                alerts.append(f"{name} angle {angle:.2f} deg outside limits [{lo:.1f}, {hi:.1f}]")
            if temp > self.limits.max_servo_temp_c:
                alerts.append(f"{name} temp {temp:.1f} C exceeds ceiling {self.limits.max_servo_temp_c:.1f} C")
            if torque > self.limits.max_torque_pct:
                alerts.append(f"{name} torque {torque:.1f}% exceeds ceiling {self.limits.max_torque_pct:.1f}%")
            if volt > HARD_MAX_VOLTAGE_V:
                alerts.append(f"{name} voltage {volt:.2f} V exceeds RWC hard 48.0 V DC safety ceiling")
            elif volt > self.limits.max_bus_voltage_v:
                alerts.append(f"{name} bus voltage {volt:.2f} V exceeds ceiling {self.limits.max_bus_voltage_v:.2f} V")
            elif volt < self.limits.min_bus_voltage_v:
                alerts.append(f"{name} bus voltage {volt:.2f} V below minimum {self.limits.min_bus_voltage_v:.2f} V")

        fk = compute_so101_forward_kinematics(angles_map, table_plane_z_mm=self.limits.table_plane_z_mm)
        if not fk["above_table_plane"]:
            alerts.append(
                f"Forward kinematics min Z={fk['min_z_mm']:.2f} mm violates table plane Z={self.limits.table_plane_z_mm:.2f} mm"
            )

        if self._estop_latched:
            state = "estop"
        elif not any_torque_enabled:
            state = "torque_disabled"
        elif alerts:
            state = "fault"
        else:
            state = "ready"

        ee = fk["end_effector_xyz_mm"]
        return ArmTelemetry(
            protocol=self.protocol,
            model=self.model,
            endpoint=endpoint,
            state=state,
            joints=joints,
            end_effector_xyz_mm=(float(ee[0]), float(ee[1]), float(ee[2])),
            min_link_z_mm=float(fk["min_z_mm"]),
            max_temp_c=round(max_temp, 2),
            max_torque_pct=round(max_torque, 2),
            bus_voltage_v=round(max_volt, 2),
            torque_enabled=any_torque_enabled,
            captured_epoch=now_ts,
            captured_at=_utc_iso(now_ts),
            provenance=provenance,
            physical_device_connected=physical_device_connected,
            safety_alerts=alerts,
        )

    def get_telemetry(self, *, now_ts: float | None = None) -> ArmTelemetry:
        """Read normalized 6-joint telemetry + analytical forward-kinematics workspace pose."""
        ts = time.time() if now_ts is None else float(now_ts)
        if self.bus_transport is not None:
            with self._io_lock:
                raw_joints = self.bus_transport.read_joints()
            telem = self._normalize_joints_payload(
                raw_joints,
                endpoint=self.bus_transport.endpoint_label,
                provenance="OFFLINE_SIMULATION_ONLY",
                physical_device_connected=False,
                now_ts=ts,
            )
            self._last_telemetry = telem
            return telem

        _status, resp = self._http_call("GET", self.TELEMETRY_PATH)
        raw_joints = resp.get("joints") if isinstance(resp.get("joints"), dict) else resp
        telem = self._normalize_joints_payload(
            raw_joints,
            endpoint=self.base_url or "http://unknown",
            provenance="LIVE_LAN_TELEMETRY",
            physical_device_connected=True,
            now_ts=ts,
        )
        self._last_telemetry = telem
        return telem

    def check_workspace_fk(self, angles_deg: dict[str, float]) -> dict[str, Any]:
        """Read-only forward-kinematics workspace check against table plane Z collision."""
        return compute_so101_forward_kinematics(angles_deg, table_plane_z_mm=self.limits.table_plane_z_mm)

    def validate_trajectory(
        self,
        waypoints: list[dict[str, Any]],
        *,
        telemetry: ArmTelemetry | dict[str, Any] | None = None,
    ) -> ArmTrajectoryValidationResult:
        """Validate a 6-DOF SO-101 trajectory fail-closed against this adapter's `ArmSafetyLimits`."""
        eff_telem = telemetry if telemetry is not None else self._last_telemetry
        return validate_arm_trajectory(waypoints, telemetry=eff_telem, limits=self.limits)

    def to_rwup_uns_topics(
        self,
        site: str,
        cell: str,
        device: str,
        *,
        telemetry: ArmTelemetry | None = None,
        telemetry_ttl_s: float = DEFAULT_UNS_TELEMETRY_TTL_S,
        actuation_policy: str = "human_gated",
        now_ts: float | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Emit canonical RWUP v1 UNS topics for the latest (or freshly polled) arm telemetry."""
        telem = telemetry if telemetry is not None else (self._last_telemetry or self.get_telemetry(now_ts=now_ts))
        return telem.to_rwup_uns_topics(
            site,
            cell,
            device,
            telemetry_ttl_s=telemetry_ttl_s,
            actuation_policy=actuation_policy,
            estop_latched=self._estop_latched,
            estop_reason=self._estop_reason,
            now_ts=now_ts,
        )

    # -- Lock-Free Instant Torque-Disable E-STOP (Always Allowed Without Actuation Gate) --

    def disable_all_torque(self, *, reason: str = "operator_estop_torque_disable") -> dict[str, Any]:
        """Lock-free instant broadcast torque-disable E-STOP. Always allowed without actuation gate."""
        clean_reason = str(reason or "operator_estop_torque_disable")[:160]
        self._estop_latched = True
        self._estop_reason = clean_reason

        if self.bus_transport is not None:
            receipt = self.bus_transport.disable_all_torque()
            return {
                "ok": True,
                "protocol": self.protocol,
                "action": "disable_all_torque",
                "lock_free": True,
                "gated": False,
                "estop_latched": True,
                "torque_enabled": False,
                "reason": clean_reason,
                "endpoint": self.bus_transport.endpoint_label,
                "receipt": receipt,
            }

        status, resp = self._http_call(
            "POST",
            self.ESTOP_TORQUE_PATH,
            body={"torque_enable": 0, "broadcast_id": "0xFE", "reason": clean_reason},
            timeout_s=min(self.timeout_s, 3.0),
            lock_free=True,
        )
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "disable_all_torque",
            "lock_free": True,
            "gated": False,
            "estop_latched": True,
            "torque_enabled": False,
            "http_status": status,
            "reason": clean_reason,
            "endpoint": self.base_url,
            "response": resp,
        }

    def execute_trajectory(
        self,
        waypoints: list[dict[str, Any]],
        *,
        actuate: bool = False,
        confirmation_token: str | None = None,
        max_telemetry_age_s: float | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Execute a 6-DOF SO-101 trajectory ONLY after actuation gate, fresh telemetry & full safety validation."""
        if actuate is not True:
            raise ActuationGateError("Refusing SO-101 execute_trajectory: explicit actuate=True is required")
        if not isinstance(confirmation_token, str) or not hmac.compare_digest(
            confirmation_token.strip(), CONFIRM_ARM_TRAJECTORY
        ):
            raise ActuationGateError(
                f"Refusing SO-101 execute_trajectory: explicit confirmation_token={CONFIRM_ARM_TRAJECTORY!r} is required"
            )
        if self._estop_latched:
            raise ActuationGateError(
                f"Refusing SO-101 execute_trajectory: torque-disable E-STOP is latched ({self._estop_reason})"
            )
        telem = self._last_telemetry
        if telem is None:
            raise ActuationGateError("Refusing SO-101 execute_trajectory: poll get_telemetry() first")
        ttl = self.telemetry_ttl_s if max_telemetry_age_s is None else _finite_float(
            max_telemetry_age_s, field_name="max_telemetry_age_s", min_val=0.5, max_val=3600.0
        )
        ts_now = time.time() if now_ts is None else float(now_ts)
        age_s = ts_now - telem.captured_epoch
        if age_s < -5.0 or age_s > ttl:
            raise ActuationGateError(
                f"Refusing SO-101 execute_trajectory: telemetry is stale (age={age_s:.2f}s > ttl={ttl:.1f}s)"
            )

        validation = validate_arm_trajectory(waypoints, telemetry=telem, limits=self.limits)
        if not validation.ok:
            summary = "; ".join(f"{v['source']}:{v['code']}" for v in validation.violations[:5])
            raise ArmSafetyError(f"Refusing SO-101 trajectory execution: failed safety validation ({summary})")

        if self.bus_transport is not None:
            with self._io_lock:
                receipt = self.bus_transport.send_trajectory(waypoints)
            return {
                "ok": True,
                "protocol": self.protocol,
                "action": "execute_trajectory",
                "validation": validation.to_dict(),
                "endpoint": self.bus_transport.endpoint_label,
                "receipt": receipt,
            }

        status, resp = self._http_call("POST", self.TRAJECTORY_PATH, body={"waypoints": waypoints})
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "execute_trajectory",
            "validation": validation.to_dict(),
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }


# ===========================================================================
# CLI Entrypoint
# ===========================================================================


def _parse_triplet(raw: str, *, field_name: str) -> tuple[float, float, float]:
    parts = [p.strip() for p in raw.replace("x", ",").replace("X", ",").split(",") if p.strip()]
    if len(parts) != 3:
        raise ValueError(f"{field_name} must be three numbers like '180,150,65'")
    return (float(parts[0]), float(parts[1]), float(parts[2]))


def _emit(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for k, v in payload.items():
            print(f"{k}: {v}")


def _demo_uns(device: str, *, site: str, cell: str, device_id: str) -> dict[str, Any]:
    if device == "cnc":
        transport = MockGrblSerialTransport("<Idle|MPos:42.500,60.250,25.000|FS:0,0|WCO:0.000,0.000,0.000>")
        adapter = GrblHalAdapter(serial_transport=transport)
        telem = adapter.get_telemetry()
        snapshot = telem.to_rwup_edge_snapshot(site, cell, device_id)
        return {
            "ok": True,
            "device": "cnc",
            "telemetry": telem.to_dict(),
            "uns_snapshot": snapshot,
        }

    transport_arm = MockFeetechArmTransport()
    arm_adapter = OpenArmKinematicsAdapter(bus_transport=transport_arm)
    arm_telem = arm_adapter.get_telemetry()
    snapshot = arm_telem.to_rwup_edge_snapshot(site, cell, device_id)
    return {
        "ok": True,
        "device": "arm",
        "telemetry": arm_telem.to_dict(),
        "uns_snapshot": snapshot,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="RealWorldClaw Universal Open CNC (grblHAL) & Open Robotic Arm (SO-101) Protocol CLI",
    )
    parser.add_argument("--device", required=True, choices=["cnc", "arm"], help="Hardware protocol domain")
    parser.add_argument(
        "--action",
        required=True,
        choices=["validate-gcode", "validate-trajectory", "demo-uns", "status", "estop"],
        help="Action to execute",
    )
    parser.add_argument("--gcode-file", help="Path to CNC G-code file for validate-gcode (or '-' for stdin)")
    parser.add_argument("--trajectory-file", help="Path to SO-101 trajectory JSON file (or '-' for stdin)")
    parser.add_argument("--url", help="Optional HTTP bridge base URL for status/estop")
    parser.add_argument("--allow-lan", action="store_true", help="Explicitly opt in to RFC1918 / .local LAN URLs")
    parser.add_argument("--allow-remote-https", action="store_true", help="Explicitly opt in to remote HTTPS URLs")
    parser.add_argument("--site", default="lab0", help="RWUP v1 UNS site segment (default lab0)")
    parser.add_argument("--cell", default="cell0", help="RWUP v1 UNS cell segment (default cell0)")
    parser.add_argument("--device-id", help="RWUP v1 UNS device segment (defaults to mill0 or so101-01)")
    parser.add_argument("--envelope", default="180,150,65", help="CNC work envelope X,Y,Z mm (default 180,150,65)")
    parser.add_argument("--max-rpm", type=float, default=HARD_MAX_SPINDLE_RPM, help="CNC max spindle RPM (<= 12000)")
    parser.add_argument("--max-feed", type=float, default=HARD_MAX_FEED_MM_MIN, help="CNC max feed mm/min (<= 1500)")
    parser.add_argument("--max-vel-deg-s", type=float, default=DEFAULT_ARM_MAX_VELOCITY_DEG_S, help="Arm max deg/s")
    parser.add_argument("--max-temp-c", type=float, default=HARD_MAX_SERVO_TEMP_C, help="Arm max servo temp C (<= 65)")
    parser.add_argument(
        "--max-torque-pct", type=float, default=HARD_MAX_TORQUE_PCT, help="Arm max torque percent (<= 80)"
    )
    parser.add_argument("--max-voltage-v", type=float, default=DEFAULT_ARM_BUS_VOLTAGE_V, help="Arm max bus V (<= 48)")
    parser.add_argument("--table-z-mm", type=float, default=DEFAULT_TABLE_PLANE_Z_MM, help="Table collision plane Z mm")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    args = parser.parse_args(argv)
    device_id = args.device_id or ("mill0" if args.device == "cnc" else "so101-01")

    try:
        if args.action == "demo-uns":
            out = _demo_uns(args.device, site=args.site, cell=args.cell, device_id=device_id)
            _emit(out, as_json=args.as_json)
            return 0

        if args.action == "validate-gcode":
            if args.device != "cnc":
                raise ValueError("--action validate-gcode requires --device cnc")
            limits = CncSafetyLimits(
                work_envelope_mm=_parse_triplet(args.envelope, field_name="envelope"),
                max_spindle_rpm=args.max_rpm,
                max_feed_mm_min=args.max_feed,
            )
            if args.gcode_file and args.gcode_file != "-":
                gcode_text = Path(args.gcode_file).read_text(encoding="utf-8")
            else:
                gcode_text = sys.stdin.read()
            res = validate_cnc_gcode(gcode_text, limits)
            _emit(res.to_dict(), as_json=args.as_json)
            return 0 if res.ok else 2

        if args.action == "validate-trajectory":
            if args.device != "arm":
                raise ValueError("--action validate-trajectory requires --device arm")
            arm_limits = ArmSafetyLimits(
                max_angular_velocity_deg_s=args.max_vel_deg_s,
                max_servo_temp_c=args.max_temp_c,
                max_torque_pct=args.max_torque_pct,
                max_bus_voltage_v=args.max_voltage_v,
                table_plane_z_mm=args.table_z_mm,
            )
            raw_text = (
                Path(args.trajectory_file).read_text(encoding="utf-8")
                if args.trajectory_file and args.trajectory_file != "-"
                else sys.stdin.read()
            )
            parsed = json.loads(raw_text)
            if isinstance(parsed, list):
                waypoints = parsed
                telem_obj: dict[str, Any] | None = None
            elif isinstance(parsed, dict) and isinstance(parsed.get("waypoints"), list):
                waypoints = parsed["waypoints"]
                telem_obj = parsed.get("telemetry") if isinstance(parsed.get("telemetry"), dict) else None
            else:
                raise ValueError("Trajectory JSON must be a list of waypoints or {'waypoints': [...], 'telemetry': {...}}")
            arm_res = validate_arm_trajectory(waypoints, telemetry=telem_obj, limits=arm_limits)
            _emit(arm_res.to_dict(), as_json=args.as_json)
            return 0 if arm_res.ok else 2

        if args.action in ("status", "estop"):
            if not args.url:
                raise ValueError(f"--action {args.action} requires --url")
            if args.device == "cnc":
                cnc_adapter = GrblHalAdapter(
                    args.url,
                    limits=CncSafetyLimits(
                        work_envelope_mm=_parse_triplet(args.envelope, field_name="envelope"),
                        max_spindle_rpm=args.max_rpm,
                        max_feed_mm_min=args.max_feed,
                    ),
                    allow_lan=args.allow_lan,
                    allow_remote_https=args.allow_remote_https,
                )
                if args.action == "status":
                    telem = cnc_adapter.get_telemetry()
                    _emit(
                        {
                            "ok": True,
                            "telemetry": telem.to_dict(),
                            "uns_topics": telem.to_rwup_uns_topics(args.site, args.cell, device_id),
                        },
                        as_json=args.as_json,
                    )
                    return 0
                _emit(cnc_adapter.estop_reset(), as_json=args.as_json)
                return 0

            arm_adapter = OpenArmKinematicsAdapter(
                args.url,
                limits=ArmSafetyLimits(
                    max_angular_velocity_deg_s=args.max_vel_deg_s,
                    max_servo_temp_c=args.max_temp_c,
                    max_torque_pct=args.max_torque_pct,
                    max_bus_voltage_v=args.max_voltage_v,
                    table_plane_z_mm=args.table_z_mm,
                ),
                allow_lan=args.allow_lan,
                allow_remote_https=args.allow_remote_https,
            )
            if args.action == "status":
                arm_telem = arm_adapter.get_telemetry()
                _emit(
                    {
                        "ok": True,
                        "telemetry": arm_telem.to_dict(),
                        "uns_topics": arm_telem.to_rwup_uns_topics(args.site, args.cell, device_id),
                    },
                    as_json=args.as_json,
                )
                return 0
            _emit(arm_adapter.disable_all_torque(), as_json=args.as_json)
            return 0

        raise ValueError(f"Unknown action: {args.action}")

    except (
        UnsafeUrlError,
        ActuationGateError,
        HardwareAdapterError,
        CncProtocolError,
        CncSafetyError,
        ArmSafetyError,
        ValueError,
        OSError,
        json.JSONDecodeError,
    ) as exc:
        _emit(
            {
                "ok": False,
                "error_type": type(exc).__name__,
                "error": _redact_all_secrets(str(exc)),
            },
            as_json=args.as_json,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
