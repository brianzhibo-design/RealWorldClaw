"""Native RealWorldClaw RWUP v1 Edge Telemetry Publisher & Command Gate.

Wire-compatible with:
  - ``schemas/rwc-edge-uns.v1.schema.json`` (``rwc.uns.v1`` EdgeSnapshot,
    ``rwup.actuation_envelope.v1`` ActuationEnvelope, and EstopReceipt)
  - ``software/edge-daemon/rwc_edge.py`` HMAC-SHA256 signing headers
    (``X-RWC-Timestamp``, ``X-RWC-Signature: sha256=<64-hex>``, 300s replay window)

Safety invariants (fail-closed):
  1. Default actuation policy is strictly ``read_only``.
  2. ``emergency_stop`` immediately forces all PhotoMOS DO channels OFF and latches E-STOP
     (and optionally broadcasts a CAN-FD E-STOP frame), regardless of policy or telemetry age.
  3. Non-stop actuation commands are REJECTED whenever policy is ``read_only``, E-STOP is
     active/latched, telemetry is stale/unverified, or human approval token is missing/invalid.
  4. Offline resilience ring buffer stores unsent snapshots in bounded memory and drains in
     FIFO order upon link recovery.
"""

import json

from ._hal import (
    const_time_eq,
    format_utc_iso,
    hmac_sha256_hex,
    sha256_hex,
    unix_time_s,
)

RWUP_UNS_SCHEMA = "rwc.uns.v1"
RWUP_ACTUATION_SCHEMA = "rwup.actuation_envelope.v1"
RWUP_TTL_POLICY_SCHEMA = "rwup.ttl_policy.v1"

PROVENANCE_LIVE = "LIVE_LAN_TELEMETRY"
PROVENANCE_DRY_RUN = "OFFLINE_DRY_RUN_BUILDER"
PROVENANCE_SIM = "OFFLINE_SIMULATION_ONLY"
VALID_PROVENANCES = (PROVENANCE_LIVE, PROVENANCE_DRY_RUN, PROVENANCE_SIM)

POLICY_READ_ONLY = "read_only"
POLICY_HUMAN_GATED = "human_gated"
POLICY_AUTHORIZED_ACTUATE = "authorized_actuate"
VALID_POLICIES = (POLICY_READ_ONLY, POLICY_HUMAN_GATED, POLICY_AUTHORIZED_ACTUATE)

VALID_ACTUATION_COMMANDS = (
    "inspect_only",
    "emergency_stop",
    "pause",
    "resume",
    "start_job",
    "set_temperature",
    "home_axes",
)

HMAC_SIGNATURE_PREFIX = "sha256="
HMAC_REPLAY_WINDOW_S = 300
DEFAULT_TELEMETRY_TTL_S = 300.0

_HEX_CHARS = "0123456789abcdef"
_SEG_HEAD_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"
_SEG_BODY_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789_-"


def validate_uns_segment(raw, field_name="segment"):
    """Validate lowercase ISA-95/UNS segment matching ``^[a-z0-9][a-z0-9_-]{0,31}$``."""
    if not isinstance(raw, str):
        raise ValueError("%s must be a string" % field_name)
    val = raw.strip().lower()
    if len(val) < 1 or len(val) > 32:
        raise ValueError("%s length must be 1..32, got %r" % (field_name, raw))
    if val[0] not in _SEG_HEAD_CHARS:
        raise ValueError("%s must start with [a-z0-9], got %r" % (field_name, raw))
    for ch in val[1:]:
        if ch not in _SEG_BODY_CHARS:
            raise ValueError("%s contains invalid character %r" % (field_name, ch))
    return val


def is_sha256_hex(raw):
    """Return True iff ``raw`` is a lowercase 64-character hex string."""
    if not isinstance(raw, str) or len(raw) != 64:
        return False
    for ch in raw:
        if ch not in _HEX_CHARS:
            return False
    return True


def sign_rwup_request(secret, method, path, body=b"", timestamp=None):
    """Build RWUP v1 ``X-RWC-Timestamp`` and ``X-RWC-Signature`` HMAC-SHA256 headers."""
    if not secret:
        raise ValueError("HMAC secret must be non-empty")
    body_bytes = body.encode("utf-8") if isinstance(body, str) else bytes(body)
    ts_str = str(unix_time_s() if timestamp is None else int(timestamp))
    canonical = "%s\n%s\n%s\n%s" % (
        str(method).upper(),
        str(path),
        ts_str,
        sha256_hex(body_bytes),
    )
    digest = hmac_sha256_hex(secret, canonical)
    return {
        "X-RWC-Timestamp": ts_str,
        "X-RWC-Signature": HMAC_SIGNATURE_PREFIX + digest,
    }


def verify_rwup_request(
    secret,
    method,
    path,
    headers,
    body=b"",
    now_epoch_s=None,
    replay_window_s=HMAC_REPLAY_WINDOW_S,
):
    """Constant-time verification of RWUP v1 HMAC-SHA256 headers with replay window."""
    if not headers or not isinstance(headers, dict):
        return False, "HMAC_AUTH_INCOMPLETE", "Missing RWUP HMAC headers"
    ts_raw = str(headers.get("X-RWC-Timestamp", "") or "").strip()
    sig_raw = str(headers.get("X-RWC-Signature", "") or "").strip()
    if not ts_raw or not sig_raw:
        return False, "HMAC_AUTH_INCOMPLETE", "Both X-RWC-Timestamp and X-RWC-Signature required"
    try:
        req_ts = float(ts_raw)
    except ValueError:
        return False, "HMAC_INVALID_TIMESTAMP", "Invalid X-RWC-Timestamp"
    now_ts = float(unix_time_s() if now_epoch_s is None else now_epoch_s)
    if abs(now_ts - req_ts) > float(replay_window_s):
        return False, "HMAC_TIMESTAMP_EXPIRED", "Timestamp outside replay window"
    if not sig_raw.startswith(HMAC_SIGNATURE_PREFIX):
        return False, "HMAC_INVALID_SIGNATURE", "Signature must start with sha256="
    provided_hex = sig_raw[len(HMAC_SIGNATURE_PREFIX) :].lower()
    if not is_sha256_hex(provided_hex):
        return False, "HMAC_INVALID_SIGNATURE", "Signature digest must be 64 lowercase hex chars"
    body_bytes = body.encode("utf-8") if isinstance(body, str) else bytes(body)
    canonical = "%s\n%s\n%s\n%s" % (
        str(method).upper(),
        str(path),
        ts_raw,
        sha256_hex(body_bytes),
    )
    expected_hex = hmac_sha256_hex(secret, canonical)
    if not const_time_eq(expected_hex, provided_hex):
        return False, "HMAC_INVALID_SIGNATURE", "HMAC verification failed"
    return True, "OK", "HMAC verified"


class TelemetryRingBuffer:
    """Bounded FIFO ring buffer for offline telemetry resilience."""

    def __init__(self, capacity=64):
        cap = int(capacity)
        if cap < 1:
            raise ValueError("Ring buffer capacity must be >= 1")
        self.capacity = cap
        self._items = []
        self.dropped_count = 0
        self.enqueued_total = 0

    def push(self, item):
        """Append item, dropping oldest if full."""
        if len(self._items) >= self.capacity:
            self._items.pop(0)
            self.dropped_count += 1
        self._items.append(item)
        self.enqueued_total += 1

    def __len__(self):
        return len(self._items)

    def peek_all(self):
        return list(self._items)

    def flush(self, transport_fn):
        """Drain buffered items in FIFO order; stops without data loss on first send failure."""
        sent = 0
        while self._items:
            head = self._items[0]
            try:
                ok = bool(transport_fn(head))
            except Exception:
                ok = False
            if not ok:
                break
            self._items.pop(0)
            sent += 1
        return sent


class RWUPCommandResult:
    """Structured result returned by ``RWUPBridge.evaluate_command``."""

    def __init__(self, ok, code, reason, receipt=None):
        self.ok = bool(ok)
        self.code = str(code)
        self.reason = str(reason)
        self.receipt = receipt

    def to_dict(self):
        out = {
            "ok": self.ok,
            "code": self.code,
            "reason": self.reason,
        }
        if self.receipt is not None:
            out["receipt"] = self.receipt
        return out


class RWUPBridge:
    """Native RWC RWUP v1 edge telemetry publisher and fail-closed command gate."""

    def __init__(
        self,
        site="factory-a",
        cell="cell-01",
        device_id="node1",
        io=None,
        can_bus=None,
        net_manager=None,
        rtc_wdt=None,
        provenance=PROVENANCE_SIM,
        actuation_policy=POLICY_READ_ONLY,
        telemetry_ttl_s=DEFAULT_TELEMETRY_TTL_S,
        hmac_secret=None,
        approved_token_sha256_set=None,
        ring_capacity=64,
        command_handler=None,
    ):
        self.site = validate_uns_segment(site, "site")
        self.cell = validate_uns_segment(cell, "cell")
        self.device_id = validate_uns_segment(device_id, "device_id")
        if provenance not in VALID_PROVENANCES:
            raise ValueError("Invalid provenance: %r" % (provenance,))
        if actuation_policy not in VALID_POLICIES:
            raise ValueError("Invalid actuation_policy: %r" % (actuation_policy,))
        ttl = float(telemetry_ttl_s)
        if ttl < 5.0 or ttl > 86400.0:
            raise ValueError("telemetry_ttl_s must be in [5.0, 86400.0]")

        self.io = io
        self.can_bus = can_bus
        self.net_manager = net_manager
        self.rtc_wdt = rtc_wdt
        self.provenance = provenance
        self.actuation_policy = actuation_policy
        self.telemetry_ttl_s = ttl
        self.hmac_secret = hmac_secret
        self.approved_token_sha256_set = set(approved_token_sha256_set or ())
        self.ring_buffer = TelemetryRingBuffer(capacity=ring_capacity)
        self.command_handler = command_handler

        self._estop_state = "standby"
        self._estop_latched = False
        self._estop_reason = None
        self._last_telemetry_epoch_s = None

    @property
    def prefix(self):
        return "rwc/%s/%s" % (self.site, self.cell)

    def topic(self, channel):
        return "rwc/%s/%s/%s/%s" % (self.site, self.cell, self.device_id, channel)

    def ttl_policy(self):
        """Return schema-compliant ``rwup.ttl_policy.v1`` freshness contract."""
        return {
            "schema": RWUP_TTL_POLICY_SCHEMA,
            "telemetry_ttl_s": self.telemetry_ttl_s,
            "max_clock_skew_s": 10.0,
            "fail_closed_on_stale": True,
            "stale_camera_http_status": 410,
        }

    def _is_estop_latched(self):
        io_latched = False
        if self.io is not None:
            self.io.do.check_hardware_estop()
            io_latched = bool(self.io.do.estop_latched)
            if io_latched and not self._estop_latched:
                self._estop_latched = True
                self._estop_state = "confirmed"
                self._estop_reason = self.io.do.estop_reason
        return bool(self._estop_latched or io_latched)

    def trigger_estop(self, reason="RWUP_REMOTE_ESTOP", now_epoch_s=None):
        """Immediately shut down all DO channels, latch E-STOP, and emit EstopReceipt."""
        clean_reason = str(reason or "ESTOP").strip()[:160] or "ESTOP"
        now_s = unix_time_s() if now_epoch_s is None else int(now_epoch_s)
        ts_iso = format_utc_iso(now_s)

        io_ok = True
        can_broadcast = False
        err_msg = None

        if self.io is not None:
            try:
                self.io.trigger_estop(clean_reason)
            except Exception as exc:
                io_ok = False
                err_msg = str(exc)

        if self.can_bus is not None:
            try:
                self.can_bus.send_estop_broadcast()
                can_broadcast = True
            except Exception:
                # Local DO cutoff is the primary safety boundary; CAN failure is logged in backend_receipt
                can_broadcast = False

        if io_ok:
            self._estop_latched = True
            self._estop_state = "confirmed"
            self._estop_reason = clean_reason
            dev_receipt = {
                "ok": True,
                "device_id": self.device_id,
                "state": "confirmed",
                "latched": True,
                "backend_receipt": {
                    "do_forced_off": True,
                    "can_estop_broadcast": can_broadcast,
                },
            }
            return {
                "ok": True,
                "estop_latched": True,
                "partial_failure": False,
                "reason": clean_reason,
                "timestamp": ts_iso,
                "receipts": [dev_receipt],
            }

        self._estop_latched = False
        self._estop_state = "failed"
        self._estop_reason = clean_reason
        return {
            "ok": False,
            "estop_latched": False,
            "partial_failure": True,
            "reason": clean_reason,
            "timestamp": ts_iso,
            "receipts": [
                {
                    "ok": False,
                    "device_id": self.device_id,
                    "state": "failed",
                    "latched": False,
                    "error": err_msg or "IO E-STOP failed",
                }
            ],
        }

    def reset_estop(self, confirm=False):
        """Reset E-STOP latch fail-closed (requires explicit ``confirm=True``)."""
        if confirm is not True:
            return False
        if self.io is not None:
            if not self.io.reset_estop(confirm=True):
                return False
        self._estop_latched = False
        self._estop_state = "standby"
        self._estop_reason = None
        return True

    def build_edge_snapshot(
        self,
        now_epoch_s=None,
        modbus_data=None,
        can_data=None,
        extra_telemetry=None,
    ):
        """Build an ``rwc.uns.v1`` EdgeSnapshot matching ``schemas/rwc-edge-uns.v1.schema.json``."""
        now_s = unix_time_s() if now_epoch_s is None else int(now_epoch_s)
        ts_iso = format_utc_iso(now_s)
        estop_latched = self._is_estop_latched()

        io_snap = self.io.snapshot() if self.io is not None else None
        net_snap = self.net_manager.status() if self.net_manager is not None else None
        rtc_wdt_snap = self.rtc_wdt.status() if self.rtc_wdt is not None else None
        can_snap = (
            can_data
            if can_data is not None
            else (self.can_bus.status() if self.can_bus is not None else None)
        )

        # Determine node operational state
        has_ai_fault = False
        if io_snap is not None:
            for ai_ch in io_snap.get("ai", ()):
                if ai_ch.get("fault"):
                    has_ai_fault = True
        if estop_latched:
            node_state = "estop"
        elif has_ai_fault:
            node_state = "fault"
        else:
            node_state = "online"

        telemetry_payload = {
            "model": "rwc-industrial-node-1",
            "state": node_state,
            "physical_printer_connected": False,
            "estop_latched": estop_latched,
        }
        if io_snap is not None:
            telemetry_payload["industrial_io"] = io_snap
        if modbus_data is not None:
            telemetry_payload["modbus"] = modbus_data
        if can_snap is not None:
            telemetry_payload["can"] = can_snap
        if net_snap is not None:
            telemetry_payload["network"] = net_snap
        if rtc_wdt_snap is not None:
            telemetry_payload["rtc_wdt"] = rtc_wdt_snap
        if extra_telemetry:
            for k, v in extra_telemetry.items():
                telemetry_payload[k] = v

        net_online = True if net_snap is None else bool(net_snap.get("online", False))
        status_payload = {
            "online": net_online,
            "collector": "rwc-node1-micropython",
            "provenance": self.provenance,
            "actuation_policy": self.actuation_policy,
            "hmac_configured": bool(self.hmac_secret),
            "ring_buffer_depth": len(self.ring_buffer),
            "ring_buffer_dropped": self.ring_buffer.dropped_count,
        }
        if net_snap is not None:
            status_payload["active_link"] = net_snap.get("active_link")

        estop_payload = {
            "state": self._estop_state,
            "latched": estop_latched,
            "reason": self._estop_reason,
        }

        topics = {
            self.topic("telemetry"): {
                "payload": telemetry_payload,
                "updated_at": ts_iso,
                "age_s": 0.0,
                "stale": False,
                "provenance": self.provenance,
            },
            self.topic("status"): {
                "payload": status_payload,
                "updated_at": ts_iso,
                "age_s": 0.0,
                "stale": False,
                "provenance": self.provenance,
            },
            self.topic("estop"): {
                "payload": estop_payload,
                "updated_at": ts_iso,
                "age_s": 0.0,
                "stale": False,
                "provenance": self.provenance,
            },
        }

        self._last_telemetry_epoch_s = now_s
        return {
            "ok": True,
            "schema": RWUP_UNS_SCHEMA,
            "site": self.site,
            "cell": self.cell,
            "prefix": self.prefix,
            "telemetry_ttl_s": self.telemetry_ttl_s,
            "any_stale": False,
            "devices": [self.device_id],
            "topic_count": len(topics),
            "generated_at": ts_iso,
            "topics": topics,
        }

    def publish_snapshot(
        self,
        transport_fn=None,
        path="/v1/ingest",
        now_epoch_s=None,
        modbus_data=None,
        can_data=None,
        extra_telemetry=None,
    ):
        """Build, sign, and transmit snapshot; buffers offline in ring buffer on failure."""
        now_s = unix_time_s() if now_epoch_s is None else int(now_epoch_s)
        snapshot = self.build_edge_snapshot(
            now_epoch_s=now_s,
            modbus_data=modbus_data,
            can_data=can_data,
            extra_telemetry=extra_telemetry,
        )
        body_bytes = json.dumps(snapshot).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.hmac_secret:
            sig_hdrs = sign_rwup_request(
                self.hmac_secret,
                method="POST",
                path=path,
                body=body_bytes,
                timestamp=now_s,
            )
            headers.update(sig_hdrs)

        packet = {
            "path": path,
            "headers": headers,
            "body": body_bytes,
            "snapshot": snapshot,
        }

        if transport_fn is None:
            self.ring_buffer.push(packet)
            return {"delivered": False, "buffered": True, "flushed_prior": 0, "packet": packet}

        # Flush older buffered packets first to preserve FIFO ordering
        flushed = self.ring_buffer.flush(transport_fn)
        if len(self.ring_buffer) > 0:
            # Earlier buffered items still could not send -> queue this one too
            self.ring_buffer.push(packet)
            return {
                "delivered": False,
                "buffered": True,
                "flushed_prior": flushed,
                "packet": packet,
            }

        try:
            sent_ok = bool(transport_fn(packet))
        except Exception:
            sent_ok = False

        if not sent_ok:
            self.ring_buffer.push(packet)
            return {
                "delivered": False,
                "buffered": True,
                "flushed_prior": flushed,
                "packet": packet,
            }

        return {
            "delivered": True,
            "buffered": False,
            "flushed_prior": flushed,
            "packet": packet,
        }

    def evaluate_command(
        self,
        envelope,
        headers=None,
        raw_body=None,
        path="/v1/actuation",
        now_epoch_s=None,
    ):
        """Enforce RWUP v1 ActuationEnvelope fail-closed safety & auth gate."""
        if not isinstance(envelope, dict):
            return RWUPCommandResult(False, "INVALID_ENVELOPE", "Envelope must be a JSON object")

        if envelope.get("schema") != RWUP_ACTUATION_SCHEMA:
            return RWUPCommandResult(
                False,
                "INVALID_SCHEMA",
                "Expected schema %s" % RWUP_ACTUATION_SCHEMA,
            )

        expected_topic = self.topic("actuation")
        if envelope.get("topic") != expected_topic:
            return RWUPCommandResult(
                False,
                "TOPIC_MISMATCH",
                "Envelope topic does not match %s" % expected_topic,
            )

        cmd = envelope.get("command")
        if cmd not in VALID_ACTUATION_COMMANDS:
            return RWUPCommandResult(False, "UNKNOWN_COMMAND", "Unsupported command %r" % (cmd,))

        # Verify HMAC signature whenever bridge has a secret configured
        if self.hmac_secret:
            body_for_hmac = (
                raw_body
                if raw_body is not None
                else json.dumps(envelope).encode("utf-8")
            )
            ok_sig, sig_code, sig_msg = verify_rwup_request(
                self.hmac_secret,
                method="POST",
                path=path,
                headers=headers,
                body=body_for_hmac,
                now_epoch_s=now_epoch_s,
            )
            if not ok_sig:
                return RWUPCommandResult(False, sig_code, sig_msg)

        # 1. E-STOP is ALWAYS accepted and executed immediately
        if cmd == "emergency_stop":
            receipt = self.trigger_estop("RWUP_ACTUATION_ESTOP", now_epoch_s=now_epoch_s)
            return RWUPCommandResult(
                receipt["ok"],
                "ESTOP_CONFIRMED" if receipt["ok"] else "ESTOP_FAILED",
                "Emergency stop processed",
                receipt=receipt,
            )

        # 2. Read-only inspection is ALWAYS allowed without actuation
        if cmd == "inspect_only":
            snap = self.build_edge_snapshot(now_epoch_s=now_epoch_s)
            return RWUPCommandResult(True, "INSPECT_OK", "Read-only inspection", receipt=snap)

        # 3. Physical actuation: fail closed on policy, E-STOP, stale telemetry, or missing approval
        if self.actuation_policy == POLICY_READ_ONLY:
            return RWUPCommandResult(
                False,
                "POLICY_READ_ONLY",
                "Bridge is locked in read_only actuation policy",
            )

        env_policy = envelope.get("actuation_policy")
        if env_policy not in (POLICY_HUMAN_GATED, POLICY_AUTHORIZED_ACTUATE):
            return RWUPCommandResult(
                False,
                "ENVELOPE_POLICY_DENIED",
                "Envelope actuation_policy forbids physical actuation",
            )

        if self._is_estop_latched() or bool(envelope.get("estop_active", True)):
            return RWUPCommandResult(
                False,
                "ESTOP_ACTIVE",
                "Physical actuation blocked while E-STOP is latched or active",
            )

        if envelope.get("telemetry_verified") is not True:
            return RWUPCommandResult(
                False,
                "TELEMETRY_UNVERIFIED",
                "Actuation blocked: telemetry_verified must be True",
            )

        age_s = envelope.get("telemetry_age_s")
        ttl_s = envelope.get("telemetry_ttl_s", self.telemetry_ttl_s)
        if (
            isinstance(age_s, bool)
            or not isinstance(age_s, (int, float))
            or age_s < 0
            or age_s > float(ttl_s)
            or age_s > self.telemetry_ttl_s
        ):
            return RWUPCommandResult(
                False,
                "TELEMETRY_STALE",
                "Actuation blocked: telemetry_age_s exceeds freshness TTL",
            )

        effective_human_gated = (
            self.actuation_policy == POLICY_HUMAN_GATED or env_policy == POLICY_HUMAN_GATED
        )
        if effective_human_gated:
            if envelope.get("require_human_approval") is not True:
                return RWUPCommandResult(
                    False,
                    "HUMAN_APPROVAL_FLAG_REQUIRED",
                    "human_gated policy requires require_human_approval=True",
                )
            token_hash = envelope.get("human_approval_token_sha256")
            if not is_sha256_hex(token_hash):
                return RWUPCommandResult(
                    False,
                    "HUMAN_APPROVAL_TOKEN_INVALID",
                    "Valid 64-hex human_approval_token_sha256 required",
                )
            if self.approved_token_sha256_set:
                matched = False
                for allowed in self.approved_token_sha256_set:
                    if const_time_eq(allowed, token_hash):
                        matched = True
                        break
                if not matched:
                    return RWUPCommandResult(
                        False,
                        "HUMAN_APPROVAL_TOKEN_UNRECOGNIZED",
                        "Approval token hash is not in authorized set",
                    )

        # Dispatch authorized command
        if self.command_handler is not None:
            handler_res = self.command_handler(envelope)
            return RWUPCommandResult(True, "AUTHORIZED_EXECUTED", "Command executed", receipt=handler_res)
        return RWUPCommandResult(True, "AUTHORIZED", "Command passed RWUP v1 safety gate")
