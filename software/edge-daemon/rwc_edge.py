#!/usr/bin/env python3
"""RealWorldClaw Unified Namespace (UNS) Edge Telemetry & Remote-LAN Relay Daemon.

Solves cross-LAN hardware visibility (e.g., Bambu Lab P2S on a separate LAN from
the AI developer workstation or cloud Harness) without cloud lock-in:

  Topic tree: `rwc/<site>/<cell>/<device>/<channel>`
    - telemetry : nozzle/bed/chamber temps, print stage, progress %, HMS count
    - status    : online, collector mode, provenance, stale flag vs telemetry_ttl_s
    - camera    : latest frame metadata (sha256, bytes, content_type, captured_at)
    - estop     : requested/confirmed latch status, reason, timestamp

Security & Safety Invariants:
  - Read-only telemetry relay + fail-safe `POST /uns/estop` / `POST /v1/estop` ONLY (never starts prints
    or heats nozzles).
  - Constant-time Bearer token auth (`RWC_EDGE_TOKEN` / `--token`, non-empty) OR constant-time
    RWUP v1 HMAC-SHA256 request signing (`X-RWC-Timestamp` + `X-RWC-Signature: sha256=<hex>`,
    300s replay window) on all `/uns/*` and `/v1/*` endpoints; refuses non-loopback bind without
    a strong explicit token.
  - Bounded in-memory telemetry ring buffer (`max_events=512`, `GET /v1/history`) and live
    Server-Sent Events (`GET /v1/stream`) with finite `max_events` & `timeout_s` controls.
  - No-redirect HTTP client with bounded reads & camera SHA-256 verification.
  - Pure Python stdlib (zero third-party runtime dependencies).
"""
from __future__ import annotations

import argparse
from collections import deque
import copy
import datetime as dt
import hashlib
import hmac
import http.server
import json
import math
import os
import pathlib
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

sys.dont_write_bytecode = True

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ORGAN_LOOP_DIR = REPO_ROOT / "software" / "organ-loop"
if str(ORGAN_LOOP_DIR) not in sys.path:
    sys.path.insert(0, str(ORGAN_LOOP_DIR))

import printer_bridge as pbridge  # noqa: E402

SAFE_SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MAX_CAMERA_BYTES = 8 * 1024 * 1024
MAX_POST_BYTES = 16 * 1024
MAX_CLIENT_RESPONSE_BYTES = 8 * 1024 * 1024
MIN_REMOTE_TOKEN_LEN = 24
DEFAULT_HISTORY_MAX_EVENTS = 512
DEFAULT_SSE_TIMEOUT_S = 30.0
MAX_SSE_TIMEOUT_S = 3600.0
MAX_SSE_EVENTS = 10000
HMAC_REPLAY_WINDOW_S = 300.0
HMAC_SIGNATURE_PREFIX = "sha256="
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_EPOCH_TS_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")

# Minimal valid 1x1 JPEG bytes for offline simulation camera tests
SIM_JPEG_BYTES = bytes(
    [
        0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00, 0x01,
        0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00, 0xFF, 0xDB, 0x00, 0x43,
        0x00, 0x08, 0x06, 0x06, 0x07, 0x06, 0x05, 0x08, 0x07, 0x07, 0x07, 0x09,
        0x09, 0x08, 0x0A, 0x0C, 0x14, 0x0D, 0x0C, 0x0B, 0x0B, 0x0C, 0x19, 0x12,
        0x13, 0x0F, 0x14, 0x1D, 0x1A, 0x1F, 0x1E, 0x1D, 0x1A, 0x1C, 0x1C, 0x20,
        0x24, 0x2E, 0x27, 0x20, 0x22, 0x2C, 0x23, 0x1C, 0x1C, 0x28, 0x37, 0x29,
        0x2C, 0x30, 0x31, 0x34, 0x34, 0x34, 0x1F, 0x27, 0x39, 0x3D, 0x38, 0x32,
        0x3C, 0x2E, 0x33, 0x34, 0x32, 0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01,
        0x00, 0x01, 0x01, 0x01, 0x11, 0x00, 0xFF, 0xC4, 0x00, 0x14, 0x00, 0x01,
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x09, 0xFF, 0xC4, 0x00, 0x14, 0x10, 0x01, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x00, 0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00,
        0x3F, 0x00, 0xD2, 0xCF, 0x20, 0xFF, 0xD9,
    ]
)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block 3xx redirects so Bearer auth headers never leak cross-origin."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        raise urllib.error.HTTPError(req.full_url, code, f"Redirect blocked ({code})", headers, fp)


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


def utc_iso(ts: float | None = None) -> str:
    val = dt.datetime.fromtimestamp(ts if ts is not None else time.time(), tz=dt.timezone.utc)
    return val.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_segment(raw: str, *, field: str) -> str:
    val = str(raw or "").strip().lower()
    if not SAFE_SEGMENT_RE.match(val):
        raise ValueError(f"{field} must match [a-z0-9][a-z0-9_-]{{0,31}}, got {raw!r}")
    return val


def compute_hmac_signature(
    secret: str | bytes,
    *,
    method: str,
    path: str,
    timestamp: str | int | float,
    body: bytes = b"",
) -> str:
    """Compute canonical RWUP v1 HMAC-SHA256 signature (`sha256=<hex>`)."""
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
    """Build `X-RWC-Timestamp` and `X-RWC-Signature` headers for an RWUP v1 request."""
    ts_str = str(int(time.time()) if timestamp is None else int(timestamp))
    sig = compute_hmac_signature(secret, method=method, path=path, timestamp=ts_str, body=body)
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
        return False, "HMAC_AUTH_INCOMPLETE", "Both X-RWC-Timestamp and X-RWC-Signature headers are required"
    if not _EPOCH_TS_RE.match(ts_raw):
        return False, "HMAC_INVALID_TIMESTAMP", "X-RWC-Timestamp must be a finite Unix epoch number"
    try:
        req_ts = float(ts_raw)
    except ValueError:
        return False, "HMAC_INVALID_TIMESTAMP", "X-RWC-Timestamp must be a finite Unix epoch number"
    if math.isnan(req_ts) or math.isinf(req_ts):
        return False, "HMAC_INVALID_TIMESTAMP", "X-RWC-Timestamp must be a finite Unix epoch number"
    cur_ts = time.time() if now_ts is None else float(now_ts)
    if abs(cur_ts - req_ts) > float(replay_window_s):
        return False, "HMAC_TIMESTAMP_EXPIRED", f"X-RWC-Timestamp outside {int(replay_window_s)}s replay window"
    if not sig_raw.startswith(HMAC_SIGNATURE_PREFIX):
        return False, "HMAC_INVALID_SIGNATURE", "X-RWC-Signature must use sha256=<hex> format"
    provided_hex = sig_raw[len(HMAC_SIGNATURE_PREFIX) :].lower()
    if not _HEX64_RE.match(provided_hex):
        return False, "HMAC_INVALID_SIGNATURE", "X-RWC-Signature digest must be 64 hex characters"
    expected_sig = compute_hmac_signature(secret, method=method, path=path, timestamp=ts_raw, body=body)
    expected_hex = expected_sig[len(HMAC_SIGNATURE_PREFIX) :]
    if not hmac.compare_digest(expected_hex.encode("ascii"), provided_hex.encode("ascii")):
        return False, "HMAC_INVALID_SIGNATURE", "HMAC signature verification failed"
    return True, "OK", "HMAC signature verified"


def detect_frame_content_type(buf: bytes) -> str | None:
    if len(buf) < 12:
        return None
    if buf[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if buf[:4] == b"\x89PNG":
        return "image/png"
    if buf[:4] == b"RIFF" and buf[8:12] == b"WEBP":
        return "image/webp"
    return None


def _read_bounded_regular_file(path: pathlib.Path, max_bytes: int) -> bytes | None:
    """Symlink-safe, bounded fd read preventing TOCTOU symlink swaps and OOM."""
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(str(path), flags)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not os.path.isfile(path) or st.st_size <= 0 or st.st_size > max_bytes:
            return None
        with os.fdopen(fd, "rb") as fh:
            fd = -1
            buf = fh.read(max_bytes + 1)
            if len(buf) == 0 or len(buf) > max_bytes:
                return None
            return buf
    except OSError:
        return None
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass


class EdgeCollector:
    """Base interface for device telemetry collectors."""

    device_id: str
    provenance: str

    def poll(self) -> dict[str, Any]:
        raise NotImplementedError

    def read_camera_frame(self) -> tuple[bytes, str] | None:
        return None

    def emergency_stop(self, reason: str) -> dict[str, Any]:
        raise NotImplementedError


class MockEdgeCollector(EdgeCollector):
    """Deterministic offline simulated Bambu P2S collector for CI & local dry-runs."""

    def __init__(self, device_id: str = "p2s-sim") -> None:
        self.device_id = validate_segment(device_id, field="device_id")
        self.provenance = "OFFLINE_SIMULATION_ONLY"
        self._backend = pbridge.MockPrinterBackend()
        self._lock = threading.Lock()
        self._estop_state = "standby"
        self._estop_latched = False
        self._estop_reason: str | None = None

    def poll(self) -> dict[str, Any]:
        raw = self._backend.status()
        with self._lock:
            latched = self._estop_latched
            estop_state = self._estop_state
            reason = self._estop_reason
        return {
            "telemetry": {
                "model": "Bambu Lab P2S (sim)",
                "state": "emergency_stopped" if latched else raw["state"],
                "nozzle_temp_c": 26.0,
                "nozzle_target_c": 0.0,
                "bed_temp_c": 23.0,
                "bed_target_c": 0.0,
                "chamber_temp_c": 26.0,
                "progress_pct": raw.get("progress_pct", 0.0),
                "layer_num": 0,
                "total_layer_num": 0,
                "physical_printer_connected": False,
            },
            "status": {
                "online": True,
                "collector": "mock_sim",
                "provenance": self.provenance,
                "actuation_policy": "read_only",
            },
            "estop": {
                "state": estop_state,
                "latched": latched,
                "reason": reason,
            },
        }

    def read_camera_frame(self) -> tuple[bytes, str] | None:
        return SIM_JPEG_BYTES, "image/jpeg"

    def emergency_stop(self, reason: str) -> dict[str, Any]:
        res = self._backend.emergency_stop()
        confirmed = bool(isinstance(res, dict) and res.get("ok") is True)
        with self._lock:
            self._estop_reason = reason
            self._estop_latched = confirmed
            self._estop_state = "confirmed" if confirmed else "failed"
        return {
            "ok": confirmed,
            "device_id": self.device_id,
            "state": "confirmed" if confirmed else "failed",
            "latched": confirmed,
            "backend_receipt": res,
        }


class BambuLanEdgeCollector(EdgeCollector):
    """Read-only Bambu Lab LAN telemetry collector backed by printer_bridge.BambuLanBackend."""

    def __init__(
        self,
        device_id: str,
        *,
        host: str,
        serial: str,
        live: bool = False,
        camera_file: pathlib.Path | None = None,
    ) -> None:
        self.device_id = validate_segment(device_id, field="device_id")
        self.provenance = "LIVE_LAN_TELEMETRY" if live else "OFFLINE_DRY_RUN_BUILDER"
        self.live = live
        self.camera_file = camera_file
        self._backend = pbridge.BambuLanBackend(host=host, serial=serial, live=live)
        self._lock = threading.Lock()
        self._estop_state = "standby"
        self._estop_latched = False
        self._estop_reason: str | None = None

    def poll(self) -> dict[str, Any]:
        raw = self._backend.status()
        # Support BambuLanBackend's canonical flat keys AND nested `report.print` fallback
        nested = (raw.get("report") or {}).get("print") if isinstance(raw.get("report"), dict) else {}
        if not isinstance(nested, dict):
            nested = {}

        nozzle_temp = raw.get("nozzle_temp_c") if raw.get("nozzle_temp_c") is not None else nested.get("nozzle_temper")
        bed_temp = raw.get("bed_temp_c") if raw.get("bed_temp_c") is not None else nested.get("bed_temper")
        chamber_temp = raw.get("chamber_temp_c") if raw.get("chamber_temp_c") is not None else nested.get("chamber_temper")
        mc_pct = raw.get("mc_percent") if raw.get("mc_percent") is not None else nested.get("mc_percent")
        gcode_state = raw.get("gcode_state") or nested.get("gcode_state") or raw.get("live_transport_status") or "idle"
        connected = bool(self.live and (raw.get("live_transport_status") == "live_connected" or nozzle_temp is not None))

        with self._lock:
            latched = self._estop_latched
            estop_state = self._estop_state
            reason = self._estop_reason

        return {
            "telemetry": {
                "model": "Bambu Lab P2S",
                "state": "emergency_stopped" if latched else str(gcode_state),
                "nozzle_temp_c": nozzle_temp,
                "nozzle_target_c": nested.get("nozzle_target_temper"),
                "bed_temp_c": bed_temp,
                "bed_target_c": nested.get("bed_target_temper"),
                "chamber_temp_c": chamber_temp,
                "progress_pct": mc_pct,
                "layer_num": nested.get("layer_num"),
                "total_layer_num": nested.get("total_layer_num"),
                "hms_count": raw.get("hms_count", 0),
                "physical_printer_connected": connected,
            },
            "status": {
                "online": connected if self.live else True,
                "collector": "bambu_lan",
                "provenance": self.provenance,
                "actuation_policy": "read_only",
                "access_code_configured": bool(raw.get("access_code_configured")),
            },
            "estop": {
                "state": estop_state,
                "latched": latched,
                "reason": reason,
            },
        }

    def read_camera_frame(self) -> tuple[bytes, str] | None:
        if self.camera_file is None:
            return None
        buf = _read_bounded_regular_file(self.camera_file, MAX_CAMERA_BYTES)
        if buf is None:
            return None
        ctype = detect_frame_content_type(buf)
        if not ctype:
            return None
        return buf, ctype

    def emergency_stop(self, reason: str) -> dict[str, Any]:
        with self._lock:
            self._estop_state = "requested"
            self._estop_reason = reason
        try:
            res = self._backend.emergency_stop()
            confirmed = bool(isinstance(res, dict) and res.get("ok") is True)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._estop_latched = False
                self._estop_state = "dispatch_failed"
            return {
                "ok": False,
                "device_id": self.device_id,
                "state": "dispatch_failed",
                "latched": False,
                "error": type(exc).__name__,
            }
        with self._lock:
            self._estop_latched = confirmed
            self._estop_state = "confirmed" if confirmed else "unconfirmed"
        return {
            "ok": confirmed,
            "device_id": self.device_id,
            "state": "confirmed" if confirmed else "unconfirmed",
            "latched": confirmed,
            "backend_receipt": res,
        }


class UnsStateStore:
    """Thread-safe Unified Namespace store holding canonical `rwc/<site>/<cell>/<device>/<channel>` topics."""

    def __init__(
        self,
        *,
        site: str = "lab0",
        cell: str = "fab1",
        telemetry_ttl_s: float = 300.0,
        max_events: int = DEFAULT_HISTORY_MAX_EVENTS,
    ) -> None:
        self.site = validate_segment(site, field="site")
        self.cell = validate_segment(cell, field="cell")
        self.telemetry_ttl_s = max(5.0, float(telemetry_ttl_s))
        if isinstance(max_events, bool) or not isinstance(max_events, int) or max_events < 1:
            raise ValueError(f"max_events must be an integer >= 1, got {max_events!r}")
        self.max_events = max_events
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._collectors: dict[str, EdgeCollector] = {}
        self._topics: dict[str, dict[str, Any]] = {}
        self._frames: dict[str, tuple[bytes, str, str, float]] = {}
        self._history: deque[dict[str, Any]] = deque(maxlen=self.max_events)
        self._seq: int = 0

    def topic_prefix(self) -> str:
        return f"rwc/{self.site}/{self.cell}"

    def latest_seq(self) -> int:
        with self._lock:
            return self._seq

    def register_collector(self, collector: EdgeCollector) -> None:
        with self._lock:
            self._collectors[collector.device_id] = collector

    def poll_all(self, *, now_ts: float | None = None) -> dict[str, Any]:
        ts = now_ts if now_ts is not None else time.time()
        polled = 0
        with self._lock:
            collectors = list(self._collectors.values())
        for collector in collectors:
            try:
                data = collector.poll()
                frame = collector.read_camera_frame()
            except Exception as exc:  # noqa: BLE001
                data = {
                    "status": {
                        "online": False,
                        "collector": type(collector).__name__,
                        "provenance": collector.provenance,
                        "error": f"poll_error:{type(exc).__name__}",
                    }
                }
                frame = None

            base = f"{self.topic_prefix()}/{collector.device_id}"
            updated_iso = utc_iso(ts)
            with self._cond:
                channels_snapshot: dict[str, Any] = {}
                for channel, payload in data.items():
                    self._topics[f"{base}/{channel}"] = {
                        "payload": payload,
                        "updated_at": updated_iso,
                        "updated_epoch": ts,
                        "provenance": collector.provenance,
                    }
                    channels_snapshot[channel] = payload
                if frame is not None:
                    buf, ctype = frame
                    digest = hashlib.sha256(buf).hexdigest()
                    self._frames[collector.device_id] = (buf, ctype, digest, ts)
                    cam_payload: dict[str, Any] = {
                        "available": True,
                        "content_type": ctype,
                        "bytes": len(buf),
                        "sha256": digest,
                    }
                else:
                    # Drop stale frame when camera stops producing frames
                    self._frames.pop(collector.device_id, None)
                    cam_payload = {"available": False}
                self._topics[f"{base}/camera"] = {
                    "payload": cam_payload,
                    "updated_at": updated_iso,
                    "updated_epoch": ts,
                    "provenance": collector.provenance,
                }
                channels_snapshot["camera"] = cam_payload

                self._seq += 1
                event_rec: dict[str, Any] = {
                    "seq": self._seq,
                    "event": "uns_update",
                    "schema": "rwc.uns.v1",
                    "site": self.site,
                    "cell": self.cell,
                    "device": collector.device_id,
                    "topic": f"{base}/telemetry",
                    "updated_at": updated_iso,
                    "updated_epoch": ts,
                    "provenance": collector.provenance,
                    "channels": copy.deepcopy(channels_snapshot),
                }
                self._history.append(event_rec)
                self._cond.notify_all()
                polled += 1
        return {"ok": True, "polled_devices": polled, "updated_at": utc_iso(ts)}

    def history(
        self,
        *,
        device: str | None = None,
        cell: str | None = None,
        limit: int | None = None,
        since_seq: int | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        dev_filter = validate_segment(device, field="device") if device else None
        cell_filter = validate_segment(cell, field="cell") if cell else None
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                raise ValueError(f"limit must be an integer >= 1, got {limit!r}")
        if since_seq is not None:
            if isinstance(since_seq, bool) or not isinstance(since_seq, int) or since_seq < 0:
                raise ValueError(f"since_seq must be an integer >= 0, got {since_seq!r}")
        ts = now_ts if now_ts is not None else time.time()
        with self._lock:
            total_buffered = len(self._history)
            latest = self._seq
            matched = [
                ev
                for ev in self._history
                if (dev_filter is None or ev["device"] == dev_filter)
                and (cell_filter is None or ev["cell"] == cell_filter)
                and (since_seq is None or ev["seq"] > since_seq)
            ]
        if limit is not None and len(matched) > limit:
            matched = matched[-limit:]
        return {
            "ok": True,
            "schema": "rwc.uns.v1",
            "site": self.site,
            "cell": self.cell,
            "device": dev_filter,
            "cell_filter": cell_filter,
            "max_events": self.max_events,
            "total_buffered": total_buffered,
            "count": len(matched),
            "latest_seq": latest,
            "generated_at": utc_iso(ts),
            "events": copy.deepcopy(matched),
        }

    def wait_for_events(
        self,
        after_seq: int,
        *,
        device: str | None = None,
        cell: str | None = None,
        timeout_s: float = 5.0,
    ) -> list[dict[str, Any]]:
        """Block until one or more matching UNS events with `seq > after_seq` arrive or timeout expires."""
        dev_filter = validate_segment(device, field="device") if device else None
        cell_filter = validate_segment(cell, field="cell") if cell else None
        deadline = time.monotonic() + max(0.0, float(timeout_s))
        with self._cond:
            while True:
                matched = [
                    ev
                    for ev in self._history
                    if ev["seq"] > after_seq
                    and (dev_filter is None or ev["device"] == dev_filter)
                    and (cell_filter is None or ev["cell"] == cell_filter)
                ]
                if matched:
                    return copy.deepcopy(matched)
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    return []
                self._cond.wait(timeout=min(remaining, 0.25))

    def snapshot(
        self,
        *,
        prefix: str | None = None,
        device: str | None = None,
        cell: str | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        dev_filter = validate_segment(device, field="device") if device else None
        cell_filter = validate_segment(cell, field="cell") if cell else None
        ts = now_ts if now_ts is not None else time.time()
        topics_out: dict[str, Any] = {}
        any_stale = False
        cell_matches = cell_filter is None or cell_filter == self.cell
        dev_prefix = f"{self.topic_prefix()}/{dev_filter}/" if dev_filter else None
        with self._lock:
            if cell_matches:
                for topic, rec in sorted(self._topics.items()):
                    if prefix and not topic.startswith(prefix):
                        continue
                    if dev_prefix and not topic.startswith(dev_prefix):
                        continue
                    age_s = round(max(0.0, ts - float(rec["updated_epoch"])), 3)
                    stale = age_s > self.telemetry_ttl_s
                    if stale:
                        any_stale = True
                    topics_out[topic] = {
                        "payload": rec["payload"],
                        "updated_at": rec["updated_at"],
                        "age_s": age_s,
                        "stale": stale,
                        "provenance": rec["provenance"],
                    }
                devices = sorted(self._collectors.keys())
                if dev_filter is not None:
                    devices = [d for d in devices if d == dev_filter]
            else:
                devices = []
        effective_prefix = prefix
        if not effective_prefix:
            base_cell = cell_filter or self.cell
            effective_prefix = f"rwc/{self.site}/{base_cell}/{dev_filter}" if dev_filter else f"rwc/{self.site}/{base_cell}"
        return {
            "ok": True,
            "schema": "rwc.uns.v1",
            "site": self.site,
            "cell": self.cell,
            "prefix": effective_prefix,
            "telemetry_ttl_s": self.telemetry_ttl_s,
            "any_stale": any_stale,
            "devices": devices,
            "topic_count": len(topics_out),
            "generated_at": utc_iso(ts),
            "topics": topics_out,
        }

    def get_camera_frame(self, device_id: str, *, now_ts: float | None = None) -> tuple[bytes, str, str, float, bool] | None:
        dev = validate_segment(device_id, field="device_id")
        ts = now_ts if now_ts is not None else time.time()
        with self._lock:
            entry = self._frames.get(dev)
        if entry is None:
            return None
        buf, ctype, digest, captured = entry
        stale = (ts - captured) > self.telemetry_ttl_s
        return buf, ctype, digest, captured, stale

    def trigger_estop_all(self, reason: str = "edge_api_estop") -> dict[str, Any]:
        clean_reason = re.sub(r"[\x00-\x1f\x7f]+", " ", str(reason or "edge_api_estop")).strip()[:160] or "edge_api_estop"
        receipts: list[dict[str, Any]] = []
        with self._lock:
            collectors = list(self._collectors.values())
        for collector in collectors:
            try:
                receipts.append(collector.emergency_stop(clean_reason))
            except Exception as exc:  # noqa: BLE001
                receipts.append(
                    {
                        "ok": False,
                        "device_id": collector.device_id,
                        "state": "dispatch_failed",
                        "latched": False,
                        "error": type(exc).__name__,
                    }
                )
        self.poll_all()
        all_ok = len(receipts) > 0 and all(bool(r.get("ok")) for r in receipts)
        return {
            "ok": all_ok,
            "estop_latched": all_ok,
            "partial_failure": not all_ok,
            "reason": clean_reason,
            "timestamp": utc_iso(),
            "receipts": receipts,
        }


def make_edge_handler(
    store: UnsStateStore,
    expected_token: str,
    *,
    hmac_secret: str | None = None,
    replay_window_s: float = HMAC_REPLAY_WINDOW_S,
) -> type[http.server.BaseHTTPRequestHandler]:
    cleaned_tok = str(expected_token or "").strip()
    if not cleaned_tok:
        raise ValueError("expected_token must be non-empty")
    token_bytes = cleaned_tok.encode("utf-8")
    if hmac_secret is None:
        hmac_key_bytes = token_bytes
    else:
        cleaned_hmac = str(hmac_secret).strip()
        if not cleaned_hmac:
            raise ValueError("hmac_secret must be non-empty when specified")
        hmac_key_bytes = cleaned_hmac.encode("utf-8")
    window_s = max(1.0, float(replay_window_s))

    class _EdgeHandler(http.server.BaseHTTPRequestHandler):
        timeout = 10.0

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _has_hmac_headers(self) -> bool:
            return bool(self.headers.get("X-RWC-Timestamp") or self.headers.get("X-RWC-Signature"))

        def _check_bearer_only(self) -> bool:
            auth_hdr = str(self.headers.get("Authorization") or "").strip()
            if not auth_hdr.startswith("Bearer "):
                self._send_json(401, {"ok": False, "code": "UNAUTHORIZED", "message": "Bearer token or HMAC auth required"})
                return False
            provided = auth_hdr[7:].strip().encode("utf-8")
            if not provided or not hmac.compare_digest(token_bytes, provided):
                self._send_json(401, {"ok": False, "code": "UNAUTHORIZED", "message": "Invalid bearer token"})
                return False
            return True

        def _check_auth(self, *, method: str, body: bytes = b"") -> bool:
            auth_hdr = str(self.headers.get("Authorization") or "").strip()
            has_hmac = self._has_hmac_headers()
            if not auth_hdr and not has_hmac:
                self._send_json(401, {"ok": False, "code": "UNAUTHORIZED", "message": "Bearer token or HMAC auth required"})
                return False
            if auth_hdr:
                if not auth_hdr.startswith("Bearer "):
                    self._send_json(401, {"ok": False, "code": "UNAUTHORIZED", "message": "Invalid Authorization scheme"})
                    return False
                provided = auth_hdr[7:].strip().encode("utf-8")
                if not provided or not hmac.compare_digest(token_bytes, provided):
                    self._send_json(401, {"ok": False, "code": "UNAUTHORIZED", "message": "Invalid bearer token"})
                    return False
            if has_hmac:
                ok, code, msg = verify_hmac_signature(
                    hmac_key_bytes,
                    method=method,
                    path=self.path,
                    timestamp_hdr=self.headers.get("X-RWC-Timestamp"),
                    signature_hdr=self.headers.get("X-RWC-Signature"),
                    body=body,
                    replay_window_s=window_s,
                )
                if not ok:
                    self._send_json(401, {"ok": False, "code": code, "message": msg})
                    return False
            return True

        def _parse_optional_int(self, qs: dict[str, list[str]], name: str, *, min_val: int, max_val: int) -> tuple[bool, int | None]:
            raw = (qs.get(name) or [""])[0].strip()
            if not raw:
                return True, None
            try:
                val = int(raw)
            except ValueError:
                self._send_json(400, {"ok": False, "code": "INVALID_QUERY_PARAM", "message": f"{name} must be an integer"})
                return False, None
            if val < min_val or val > max_val:
                self._send_json(
                    400,
                    {"ok": False, "code": "INVALID_QUERY_PARAM", "message": f"{name} must be in [{min_val}, {max_val}]"},
                )
                return False, None
            return True, val

        def _parse_optional_float(
            self, qs: dict[str, list[str]], name: str, *, min_val: float, max_val: float, default: float
        ) -> tuple[bool, float]:
            raw = (qs.get(name) or [""])[0].strip()
            if not raw:
                return True, default
            try:
                val = float(raw)
            except ValueError:
                self._send_json(400, {"ok": False, "code": "INVALID_QUERY_PARAM", "message": f"{name} must be a number"})
                return False, default
            if math.isnan(val) or math.isinf(val) or val < min_val or val > max_val:
                self._send_json(
                    400,
                    {"ok": False, "code": "INVALID_QUERY_PARAM", "message": f"{name} must be in [{min_val}, {max_val}]"},
                )
                return False, default
            return True, val

        def _handle_sse_stream(self, qs: dict[str, list[str]]) -> None:
            ok_max, max_events = self._parse_optional_int(qs, "max_events", min_val=1, max_val=MAX_SSE_EVENTS)
            if not ok_max:
                return
            ok_to, timeout_s = self._parse_optional_float(
                qs, "timeout_s", min_val=0.05, max_val=MAX_SSE_TIMEOUT_S, default=DEFAULT_SSE_TIMEOUT_S
            )
            if not ok_to:
                return
            ok_since, since_seq = self._parse_optional_int(qs, "since_seq", min_val=0, max_val=10**12)
            if not ok_since:
                return
            if since_seq is None:
                last_evt_raw = str(self.headers.get("Last-Event-ID") or "").strip()
                if last_evt_raw:
                    try:
                        parsed_last = int(last_evt_raw)
                    except ValueError:
                        self._send_json(400, {"ok": False, "code": "INVALID_HEADER", "message": "Last-Event-ID must be an integer"})
                        return
                    if parsed_last < 0:
                        self._send_json(400, {"ok": False, "code": "INVALID_HEADER", "message": "Last-Event-ID must be >= 0"})
                        return
                    since_seq = parsed_last

            dev_raw = (qs.get("device") or [""])[0].strip() or None
            cell_raw = (qs.get("cell") or [""])[0].strip() or None
            try:
                dev_filter = validate_segment(dev_raw, field="device") if dev_raw else None
                cell_filter = validate_segment(cell_raw, field="cell") if cell_raw else None
            except ValueError as exc:
                self._send_json(400, {"ok": False, "code": "INVALID_QUERY_PARAM", "message": str(exc)})
                return

            cursor = since_seq if since_seq is not None else store.latest_seq()
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.flush()
            except OSError:
                return

            emitted = 0
            deadline = time.monotonic() + timeout_s
            while True:
                if max_events is not None and emitted >= max_events:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    break
                events = store.wait_for_events(
                    cursor,
                    device=dev_filter,
                    cell=cell_filter,
                    timeout_s=remaining,
                )
                if not events:
                    break
                for ev in events:
                    cursor = ev["seq"]
                    payload_json = json.dumps(ev, ensure_ascii=False, separators=(",", ":"))
                    frame = f"event: uns_update\ndata: {payload_json}\n\n".encode("utf-8")
                    try:
                        self.wfile.write(frame)
                        self.wfile.flush()
                    except OSError:
                        return
                    emitted += 1
                    if max_events is not None and emitted >= max_events:
                        break

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlsplit(self.path)
            route = parsed.path

            if route in ("/healthz", "/v1/healthz"):
                self._send_json(
                    200,
                    {"ok": True, "service": "rwc-edge", "protocol": "rwup.v1", "site": store.site, "cell": store.cell},
                )
                return

            if not self._check_auth(method="GET", body=b""):
                return

            qs = urllib.parse.parse_qs(parsed.query)

            if route in ("/uns/snapshot", "/v1/snapshot"):
                prefix = (qs.get("prefix") or [""])[0].strip() or None
                device = (qs.get("device") or [""])[0].strip() or None
                cell = (qs.get("cell") or [""])[0].strip() or None
                try:
                    snap = store.snapshot(prefix=prefix, device=device, cell=cell)
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "code": "INVALID_QUERY_PARAM", "message": str(exc)})
                    return
                self._send_json(200, snap)
                return

            if route in ("/uns/topics", "/v1/topics"):
                prefix = (qs.get("prefix") or [""])[0].strip() or None
                device = (qs.get("device") or [""])[0].strip() or None
                cell = (qs.get("cell") or [""])[0].strip() or None
                try:
                    snap = store.snapshot(prefix=prefix, device=device, cell=cell)
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "code": "INVALID_QUERY_PARAM", "message": str(exc)})
                    return
                self._send_json(200, snap)
                return

            if route in ("/v1/history", "/uns/history"):
                device = (qs.get("device") or [""])[0].strip() or None
                cell = (qs.get("cell") or [""])[0].strip() or None
                ok_lim, limit = self._parse_optional_int(qs, "limit", min_val=1, max_val=100000)
                if not ok_lim:
                    return
                ok_since, since_seq = self._parse_optional_int(qs, "since_seq", min_val=0, max_val=10**12)
                if not ok_since:
                    return
                try:
                    hist = store.history(device=device, cell=cell, limit=limit, since_seq=since_seq)
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "code": "INVALID_QUERY_PARAM", "message": str(exc)})
                    return
                self._send_json(200, hist)
                return

            if route in ("/v1/stream", "/uns/stream"):
                self._handle_sse_stream(qs)
                return

            cam_prefix = "/uns/camera/" if route.startswith("/uns/camera/") else ("/v1/camera/" if route.startswith("/v1/camera/") else None)
            if cam_prefix is not None:
                dev_raw = route[len(cam_prefix) :].strip("/")
                try:
                    frame = store.get_camera_frame(dev_raw)
                except ValueError:
                    self._send_json(400, {"ok": False, "code": "INVALID_DEVICE_ID"})
                    return
                if frame is None:
                    self._send_json(404, {"ok": False, "code": "FRAME_UNAVAILABLE"})
                    return
                buf, ctype, digest, captured, stale = frame
                if stale:
                    self._send_json(410, {"ok": False, "code": "FRAME_STALE", "captured_at": utc_iso(captured)})
                    return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-RWC-Frame-SHA256", digest)
                self.send_header("X-RWC-Captured-At", utc_iso(captured))
                self.send_header("Content-Length", str(len(buf)))
                self.end_headers()
                self.wfile.write(buf)
                return

            self._send_json(404, {"ok": False, "code": "NOT_FOUND"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path not in ("/uns/estop", "/v1/estop"):
                self._send_json(404, {"ok": False, "code": "NOT_FOUND"})
                return
            has_hmac = self._has_hmac_headers()
            if not has_hmac:
                if not self._check_bearer_only():
                    return
            else:
                # Fail-fast timestamp & signature format checks before reading body
                ts_raw = str(self.headers.get("X-RWC-Timestamp") or "").strip()
                sig_raw = str(self.headers.get("X-RWC-Signature") or "").strip()
                if not ts_raw or not sig_raw:
                    self._send_json(
                        401,
                        {"ok": False, "code": "HMAC_AUTH_INCOMPLETE", "message": "Both X-RWC-Timestamp and X-RWC-Signature headers are required"},
                    )
                    return
                if not _EPOCH_TS_RE.match(ts_raw):
                    self._send_json(401, {"ok": False, "code": "HMAC_INVALID_TIMESTAMP", "message": "X-RWC-Timestamp must be a finite Unix epoch number"})
                    return
                try:
                    req_ts = float(ts_raw)
                except ValueError:
                    self._send_json(401, {"ok": False, "code": "HMAC_INVALID_TIMESTAMP", "message": "X-RWC-Timestamp must be a finite Unix epoch number"})
                    return
                if math.isnan(req_ts) or math.isinf(req_ts):
                    self._send_json(401, {"ok": False, "code": "HMAC_INVALID_TIMESTAMP", "message": "X-RWC-Timestamp must be a finite Unix epoch number"})
                    return
                if abs(time.time() - req_ts) > window_s:
                    self._send_json(401, {"ok": False, "code": "HMAC_TIMESTAMP_EXPIRED", "message": f"X-RWC-Timestamp outside {int(window_s)}s replay window"})
                    return

            raw_len = self.headers.get("Content-Length")
            if raw_len is None:
                length = 0
            else:
                try:
                    length = int(raw_len.strip())
                except ValueError:
                    self._send_json(400, {"ok": False, "code": "INVALID_CONTENT_LENGTH"})
                    return
            if length < 0:
                self._send_json(400, {"ok": False, "code": "INVALID_CONTENT_LENGTH"})
                return
            if length > MAX_POST_BYTES:
                self._send_json(413, {"ok": False, "code": "PAYLOAD_TOO_LARGE"})
                return
            raw = self.rfile.read(length) if length > 0 else b""
            if has_hmac and not self._check_auth(method="POST", body=raw):
                return
            try:
                body = json.loads((raw or b"{}").decode("utf-8") or "{}")
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, {"ok": False, "code": "INVALID_JSON"})
                return
            reason = str(body.get("reason") or "edge_api_estop") if isinstance(body, dict) else "edge_api_estop"
            res = store.trigger_estop_all(reason=reason)
            self._send_json(200 if res.get("ok") else 502, res)

    return _EdgeHandler


class EdgeRelayClient:
    """Pure-stdlib client for reading cross-LAN UNS telemetry from `rwc-edge` (no redirects, bounded reads)."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout_s: float = 5.0,
        auth_mode: str = "bearer",
        hmac_secret: str | None = None,
    ) -> None:
        parsed = urllib.parse.urlsplit(str(base_url or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("base_url must use http:// or https://")
        if auth_mode not in ("bearer", "hmac"):
            raise ValueError(f"auth_mode must be 'bearer' or 'hmac', got {auth_mode!r}")
        self.base_url = str(base_url).strip().rstrip("/")
        self.token = str(token or "").strip()
        self.hmac_secret = str(hmac_secret).strip() if hmac_secret is not None else self.token
        self.auth_mode = auth_mode
        self.timeout_s = float(timeout_s)

    def _request_target(self, path: str) -> str:
        parsed = urllib.parse.urlsplit(f"{self.base_url}{path}")
        return f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path

    def _headers(
        self,
        *,
        with_auth: bool = True,
        method: str = "GET",
        path: str = "/",
        body: bytes = b"",
        accept: str = "application/json",
    ) -> dict[str, str]:
        hdrs = {"Accept": accept, "User-Agent": "RealWorldClaw-EdgeClient/0.2"}
        if with_auth:
            if self.auth_mode == "hmac" and self.hmac_secret:
                hdrs.update(
                    build_hmac_headers(
                        self.hmac_secret,
                        method=method,
                        path=self._request_target(path),
                        body=body,
                    )
                )
            elif self.token:
                hdrs["Authorization"] = f"Bearer {self.token}"
        return hdrs

    def _read_bounded(self, resp: Any) -> bytes:
        buf = resp.read(MAX_CLIENT_RESPONSE_BYTES + 1)
        if len(buf) > MAX_CLIENT_RESPONSE_BYTES:
            raise ValueError("Edge response exceeded byte limit")
        return buf

    def fetch_health(self) -> dict[str, Any]:
        req = urllib.request.Request(f"{self.base_url}/healthz", headers=self._headers(with_auth=False), method="GET")
        with _NO_REDIRECT_OPENER.open(req, timeout=self.timeout_s) as resp:
            return json.loads(self._read_bounded(resp).decode("utf-8"))

    def fetch_snapshot(
        self,
        *,
        prefix: str | None = None,
        device: str | None = None,
        cell: str | None = None,
    ) -> dict[str, Any]:
        if device or cell:
            params: dict[str, str] = {}
            if device:
                params["device"] = validate_segment(device, field="device")
            if cell:
                params["cell"] = validate_segment(cell, field="cell")
            if prefix:
                params["prefix"] = prefix
            path = f"/v1/snapshot?{urllib.parse.urlencode(params)}"
        elif prefix:
            path = f"/uns/topics?prefix={urllib.parse.quote(prefix)}"
        else:
            path = "/uns/snapshot"
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            headers=self._headers(method="GET", path=path),
            method="GET",
        )
        with _NO_REDIRECT_OPENER.open(req, timeout=self.timeout_s) as resp:
            return json.loads(self._read_bounded(resp).decode("utf-8"))

    def fetch_history(
        self,
        *,
        device: str | None = None,
        cell: str | None = None,
        limit: int | None = None,
        since_seq: int | None = None,
    ) -> dict[str, Any]:
        params: dict[str, str] = {}
        if device:
            params["device"] = validate_segment(device, field="device")
        if cell:
            params["cell"] = validate_segment(cell, field="cell")
        if limit is not None:
            params["limit"] = str(int(limit))
        if since_seq is not None:
            params["since_seq"] = str(int(since_seq))
        path = f"/v1/history?{urllib.parse.urlencode(params)}" if params else "/v1/history"
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            headers=self._headers(method="GET", path=path),
            method="GET",
        )
        with _NO_REDIRECT_OPENER.open(req, timeout=self.timeout_s) as resp:
            return json.loads(self._read_bounded(resp).decode("utf-8"))

    def stream_events(
        self,
        *,
        max_events: int | None = None,
        timeout_s: float | None = None,
        device: str | None = None,
        cell: str | None = None,
        since_seq: int | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {}
        if max_events is not None:
            params["max_events"] = str(int(max_events))
        if timeout_s is not None:
            params["timeout_s"] = str(float(timeout_s))
        if device:
            params["device"] = validate_segment(device, field="device")
        if cell:
            params["cell"] = validate_segment(cell, field="cell")
        if since_seq is not None:
            params["since_seq"] = str(int(since_seq))
        path = f"/v1/stream?{urllib.parse.urlencode(params)}" if params else "/v1/stream"
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            headers=self._headers(method="GET", path=path, accept="text/event-stream"),
            method="GET",
        )
        sock_timeout = max(self.timeout_s, (float(timeout_s) + 2.0) if timeout_s is not None else self.timeout_s)
        events: list[dict[str, Any]] = []
        with _NO_REDIRECT_OPENER.open(req, timeout=sock_timeout) as resp:
            raw = self._read_bounded(resp).decode("utf-8")
        for block in raw.split("\n\n"):
            if not block.strip():
                continue
            ev_name = None
            data_lines: list[str] = []
            for ln in block.splitlines():
                if ln.startswith("event:"):
                    ev_name = ln[6:].strip()
                elif ln.startswith("data:"):
                    data_lines.append(ln[5:].lstrip())
            if data_lines:
                parsed = json.loads("\n".join(data_lines))
                if ev_name and isinstance(parsed, dict) and "event" not in parsed:
                    parsed["event"] = ev_name
                events.append(parsed)
        return events

    def fetch_camera(self, device_id: str) -> tuple[bytes, str, str]:
        dev = validate_segment(device_id, field="device_id")
        path = f"/uns/camera/{dev}"
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            headers=self._headers(method="GET", path=path),
            method="GET",
        )
        with _NO_REDIRECT_OPENER.open(req, timeout=self.timeout_s) as resp:
            data = self._read_bounded(resp)
            ctype = str(resp.headers.get("Content-Type") or "application/octet-stream")
            sha_hdr = str(resp.headers.get("X-RWC-Frame-SHA256") or "").strip().lower()
            actual_sha = hashlib.sha256(data).hexdigest()
            if sha_hdr and not hmac.compare_digest(sha_hdr, actual_sha):
                raise ValueError("Camera frame SHA-256 mismatch")
            return data, ctype, actual_sha

    def trigger_estop(self, reason: str = "remote_client_estop") -> dict[str, Any]:
        body = json.dumps({"reason": reason}).encode("utf-8")
        path = "/uns/estop"
        hdrs = self._headers(method="POST", path=path, body=body)
        hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base_url}{path}", data=body, headers=hdrs, method="POST")
        with _NO_REDIRECT_OPENER.open(req, timeout=self.timeout_s) as resp:
            return json.loads(self._read_bounded(resp).decode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RealWorldClaw UNS Edge Telemetry & Remote-LAN Relay Daemon")
    parser.add_argument("--site", default="lab0", help="UNS site segment (default: lab0)")
    parser.add_argument("--cell", default="fab1", help="UNS cell segment (default: fab1)")
    parser.add_argument("--device", default="p2s", help="UNS device segment (default: p2s)")
    parser.add_argument("--collector", choices=["mock_sim", "bambu_lan"], default="mock_sim")
    parser.add_argument("--bambu-host", default="", help="Bambu LAN IP/hostname (when --collector bambu_lan)")
    parser.add_argument("--bambu-serial", default="", help="Bambu serial number (when --collector bambu_lan)")
    parser.add_argument("--bambu-live", action="store_true", help="Enable live TLS MQTT read-only polling")
    parser.add_argument("--camera-file", type=pathlib.Path, default=None, help="Optional latest camera frame file")
    parser.add_argument("--poll-interval-s", type=float, default=10.0)
    parser.add_argument("--telemetry-ttl-s", type=float, default=300.0)
    parser.add_argument("--max-events", type=int, default=DEFAULT_HISTORY_MAX_EVENTS, help="Ring-buffer history cap (default: 512)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8780, help="Bind port (default: 8780)")
    parser.add_argument("--token", default="", help="Bearer auth token (prefer RWC_EDGE_TOKEN env var)")
    parser.add_argument("--hmac-secret", default="", help="Optional separate HMAC-SHA256 secret (prefer RWC_EDGE_HMAC_SECRET env var)")
    parser.add_argument("--once", action="store_true", help="Poll once, print UNS snapshot JSON, and exit")
    args = parser.parse_args(argv)

    store = UnsStateStore(
        site=args.site,
        cell=args.cell,
        telemetry_ttl_s=args.telemetry_ttl_s,
        max_events=args.max_events,
    )
    if args.collector == "bambu_lan":
        if not args.bambu_host or not args.bambu_serial:
            raise SystemExit("Error: --bambu-host and --bambu-serial are required for --collector bambu_lan")
        collector: EdgeCollector = BambuLanEdgeCollector(
            args.device,
            host=args.bambu_host,
            serial=args.bambu_serial,
            live=args.bambu_live,
            camera_file=args.camera_file,
        )
    else:
        collector = MockEdgeCollector(args.device)

    store.register_collector(collector)
    store.poll_all()

    if args.once:
        print(json.dumps(store.snapshot(), indent=2, ensure_ascii=False))
        return 0

    token = (os.environ.get("RWC_EDGE_TOKEN") or args.token or "").strip()
    hmac_secret = (os.environ.get("RWC_EDGE_HMAC_SECRET") or args.hmac_secret or "").strip() or None
    is_loopback = args.host in ("127.0.0.1", "::1", "localhost")
    if not token:
        if not is_loopback:
            raise SystemExit("Error: RWC_EDGE_TOKEN (>=24 chars) is required when binding outside loopback.")
        token = secrets.token_urlsafe(24)
        print(f"rwc-edge ephemeral loopback token generated (length={len(token)})", file=sys.stderr)
    elif not is_loopback and len(token) < MIN_REMOTE_TOKEN_LEN:
        raise SystemExit(f"Error: RWC_EDGE_TOKEN must be >= {MIN_REMOTE_TOKEN_LEN} characters for non-loopback bind.")

    stop_evt = threading.Event()

    def _poll_loop() -> None:
        interval = max(1.0, float(args.poll_interval_s))
        while not stop_evt.wait(interval):
            store.poll_all()

    poller = threading.Thread(target=_poll_loop, daemon=True)
    poller.start()

    server = http.server.ThreadingHTTPServer(
        (args.host, args.port),
        make_edge_handler(store, token, hmac_secret=hmac_secret),
    )
    print(f"rwc-edge listening on http://{args.host}:{args.port} (prefix={store.topic_prefix()})", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_evt.set()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
