#!/usr/bin/env python3
"""Universal Open-Source 3D Printer Protocol Adapters (Klipper/Moonraker, OctoPrint, PrusaLink).

Pure Python 3.12 standard library, fail-closed implementation freeing RealWorldClaw
from closed-source firmware and cloud lock-in.

Supported protocols:
  - MoonrakerAdapter  : Klipper / Moonraker LAN & loopback HTTP API
  - OctoPrintAdapter  : OctoPrint REST API (`X-Api-Key` header, never logged/echoed)
  - PrusaLinkAdapter  : PrusaLink v1 REST API (`X-Api-Key` or `Bearer` auth, never echoed)

Safety invariants (enforced fail-closed):
  - Thermal & voltage ceilings: nozzle <= 260.0 C, bed <= 100.0 C, voltage <= 48.0 V.
  - Pure dry-run G-code preflight validation (M104/M109, M140/M190, SET_HEATER_TEMPERATURE,
    and G0/G1/G2/G3 XYZ build-volume bounds in both G90 absolute and G91 relative modes).
  - Explicit actuation gate: E-STOP, cancel, and pause refuse unless `actuate=True` AND
    the exact confirmation token (`CONFIRM_ESTOP` / `CONFIRM_CANCEL` / `CONFIRM_PAUSE`)
    are provided. E-STOP executes lock-free without waiting on telemetry locks.
  - Strict URL / SSRF guard: loopback allowed by default; LAN and remote HTTPS require
    explicit opt-in (`allow_lan=True` / `allow_remote_https=True`); `file://`, metadata
    IPs (`169.254.169.254`, `100.64.0.0/10`, `fe80::/10`, `fd00:ec2::254`), obfuscated
    numeric IPs, IPv4-mapped IPv6, HTTP redirects, plaintext public HTTP, and embedded
    URL credentials are ALWAYS rejected fail-closed.
"""

from __future__ import annotations

import abc
import argparse
import hmac
import ipaddress
import json
import math
import os
import re
import socket
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

HARD_MAX_NOZZLE_TEMP_C = 260.0
HARD_MAX_BED_TEMP_C = 100.0
HARD_MAX_VOLTAGE_V = 48.0
MAX_BUILD_AXIS_MM = 5000.0
MAX_HTTP_BYTES = 1024 * 1024
DEFAULT_TIMEOUT_S = 5.0

SUPPORTED_PROTOCOLS: tuple[str, ...] = ("moonraker", "octoprint", "prusalink")
PROTOCOL_ALIASES: dict[str, str] = {
    "klipper": "moonraker",
    "moonraker": "moonraker",
    "octoprint": "octoprint",
    "prusalink": "prusalink",
    "prusa": "prusalink",
}

CONFIRM_ESTOP = "CONFIRM_ESTOP"
CONFIRM_CANCEL = "CONFIRM_CANCEL"
CONFIRM_PAUSE = "CONFIRM_PAUSE"
ACTION_CONFIRM_TOKENS: dict[str, str] = {
    "emergency_stop": CONFIRM_ESTOP,
    "cancel": CONFIRM_CANCEL,
    "pause": CONFIRM_PAUSE,
}

LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "metadata",
        "metadata.google.internal",
        "metadata.goog",
        "instance-data",
        "169.254.169.254",
    }
)
BLOCKED_HOST_SUFFIXES: tuple[str, ...] = (".internal",)
LAN_HOST_SUFFIXES: tuple[str, ...] = (".local", ".lan", ".home.arpa")

CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
LINK_LOCAL_V4 = ipaddress.ip_network("169.254.0.0/16")
LINK_LOCAL_V6 = ipaddress.ip_network("fe80::/10")
RFC1918_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)
IPV6_ULA_NET = ipaddress.ip_network("fc00::/7")
AWS_IPV6_IMDS = ipaddress.ip_address("fd00:ec2::254")

SECRET_ENV_VARS: tuple[str, ...] = (
    "RWC_MOONRAKER_API_KEY",
    "RWC_OCTOPRINT_API_KEY",
    "RWC_PRUSALINK_API_KEY",
    "RWC_PRUSALINK_TOKEN",
)

_GCODE_WORD_RE = re.compile(r"([A-Za-z])([-+]?(?:\d+(?:\.\d*)?|\.\d+))")
_PAREN_COMMENT_RE = re.compile(r"\([^)]*\)")
_KV_PARAM_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^\s]+)")


class PrinterAdapterError(RuntimeError):
    """Raised when an open-source printer HTTP/protocol operation fails."""


class UnsafeUrlError(ValueError):
    """Raised fail-closed when a printer or webcam endpoint URL violates SSRF/scheme guards."""


class ActuationGateError(PermissionError):
    """Raised fail-closed when physical actuation is attempted without explicit confirmation."""


class GcodeSafetyError(ValueError):
    """Raised when strict G-code validation fails thermal or build-volume safety limits."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block all HTTP 3xx redirects to prevent SSRF or API key exfiltration across hosts."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        return None


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler())


def redact_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    """Scrub API keys and bearer tokens from error strings before returning or raising."""
    out = str(text)
    candidates: list[str] = [s for s in extra_secrets if s and len(s) >= 4]
    for env_name in SECRET_ENV_VARS:
        val = os.environ.get(env_name, "").strip()
        if val and len(val) >= 4:
            candidates.append(val)
    for secret in sorted(set(candidates), key=len, reverse=True):
        out = out.replace(secret, "[REDACTED]")
    out = re.sub(r"(?i)(X-Api-Key\s*[:=]\s*)([^\s,;'\"]+)", r"\1[REDACTED]", out)
    out = re.sub(r"(?i)(Bearer\s+)([^\s,;'\"]+)", r"\1[REDACTED]", out)
    return out


def _finite_float(val: Any, *, field_name: str, min_val: float, max_val: float) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{field_name} must be a finite number")
    num = float(val)
    if not math.isfinite(num) or num < min_val or num > max_val:
        raise ValueError(f"{field_name} must be within [{min_val}, {max_val}] (got {val!r})")
    return num


def _opt_float(val: Any, *, ndigits: int | None = 2) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return round(num, ndigits) if ndigits is not None else num


@dataclass(frozen=True)
class SafetyLimits:
    """Fail-closed thermal, electrical, and build-volume safety ceilings."""

    max_nozzle_temp_c: float = HARD_MAX_NOZZLE_TEMP_C
    max_bed_temp_c: float = HARD_MAX_BED_TEMP_C
    max_voltage_v: float = HARD_MAX_VOLTAGE_V
    build_volume_mm: tuple[float, float, float] = (220.0, 220.0, 220.0)
    min_xyz_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        _finite_float(self.max_nozzle_temp_c, field_name="max_nozzle_temp_c", min_val=20.0, max_val=HARD_MAX_NOZZLE_TEMP_C)
        _finite_float(self.max_bed_temp_c, field_name="max_bed_temp_c", min_val=0.0, max_val=HARD_MAX_BED_TEMP_C)
        _finite_float(self.max_voltage_v, field_name="max_voltage_v", min_val=1.0, max_val=HARD_MAX_VOLTAGE_V)
        if not isinstance(self.build_volume_mm, (tuple, list)) or len(self.build_volume_mm) != 3:
            raise ValueError("build_volume_mm must be a 3-tuple of (x_mm, y_mm, z_mm)")
        if not isinstance(self.min_xyz_mm, (tuple, list)) or len(self.min_xyz_mm) != 3:
            raise ValueError("min_xyz_mm must be a 3-tuple of (x_mm, y_mm, z_mm)")
        for idx, axis in enumerate(("x", "y", "z")):
            hi = _finite_float(
                self.build_volume_mm[idx],
                field_name=f"build_volume_mm.{axis}",
                min_val=1.0,
                max_val=MAX_BUILD_AXIS_MM,
            )
            lo = _finite_float(
                self.min_xyz_mm[idx],
                field_name=f"min_xyz_mm.{axis}",
                min_val=-MAX_BUILD_AXIS_MM,
                max_val=MAX_BUILD_AXIS_MM,
            )
            if lo >= hi:
                raise ValueError(f"min_xyz_mm.{axis} ({lo}) must be strictly less than build_volume_mm.{axis} ({hi})")

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_nozzle_temp_c": float(self.max_nozzle_temp_c),
            "max_bed_temp_c": float(self.max_bed_temp_c),
            "max_voltage_v": float(self.max_voltage_v),
            "build_volume_mm": [float(v) for v in self.build_volume_mm],
            "min_xyz_mm": [float(v) for v in self.min_xyz_mm],
        }


@dataclass
class PrinterTelemetry:
    """Canonical normalized telemetry across Moonraker, OctoPrint, and PrusaLink."""

    protocol: str
    endpoint: str
    state: str
    raw_state: str
    nozzle_temp_c: float | None = None
    nozzle_target_c: float | None = None
    bed_temp_c: float | None = None
    bed_target_c: float | None = None
    progress_pct: float | None = None
    job_name: str | None = None
    webcam_url: str | None = None
    safety_alerts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GcodeValidationResult:
    """Result of pure dry-run G-code thermal and XYZ build-volume preflight check."""

    ok: bool
    violations: list[dict[str, Any]]
    max_nozzle_temp_c: float
    max_bed_temp_c: float
    bounds_mm: dict[str, float | None]
    line_count: int
    limits: dict[str, Any]

    @property
    def safe(self) -> bool:
        return self.ok

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "safe": self.ok,
            "violations": list(self.violations),
            "max_nozzle_temp_c": self.max_nozzle_temp_c,
            "max_bed_temp_c": self.max_bed_temp_c,
            "bounds_mm": dict(self.bounds_mm),
            "line_count": self.line_count,
            "limits": dict(self.limits),
        }


# ---------------------------------------------------------------------------
# Strict URL & SSRF Safety Guard
# ---------------------------------------------------------------------------


def _is_obfuscated_ip_host(host: str) -> bool:
    """Detect decimal, hex, octal, or short-form numeric IPv4 SSRF bypasses."""
    parts = host.split(".")
    if not parts or any(not p for p in parts):
        return False
    for part in parts:
        pl = part.lower()
        if pl.startswith("0x"):
            if not re.fullmatch(r"0x[0-9a-f]+", pl):
                return False
        elif not part.isdigit():
            return False
    return True


def _is_always_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if IP is metadata/link-local, CGNAT, unspecified, multicast, reserved, or IPv4-mapped IPv6."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return True
        if ip == AWS_IPV6_IMDS or ip in LINK_LOCAL_V6:
            return True
    else:
        if ip in LINK_LOCAL_V4 or ip in CGNAT_NET:
            return True
    return bool(ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def _is_lan_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if IP is RFC1918 IPv4 or non-IMDS IPv6 ULA."""
    if _is_always_blocked_ip(ip) or ip.is_loopback:
        return False
    if isinstance(ip, ipaddress.IPv4Address):
        return any(ip in net for net in RFC1918_NETS)
    return ip in IPV6_ULA_NET and ip != AWS_IPV6_IMDS


def validate_printer_url(
    url: str,
    *,
    allow_lan: bool = False,
    allow_remote_https: bool = False,
) -> str:
    """Validate printer or webcam endpoint URL fail-closed.

    Rules:
      - Always block: non-http(s) schemes (`file://`, `ftp://`, ...), embedded credentials,
        metadata/link-local IPs (`169.254.169.254`, `169.254.0.0/16`, `fe80::/10`,
        `fd00:ec2::254`, `100.64.0.0/10`), unspecified/multicast/reserved IPs,
        IPv4-mapped IPv6, obfuscated numeric IPs, `.internal` metadata hostnames,
        and plaintext `http://` to public internet hosts.
      - Loopback (`127.0.0.1`, `localhost`, `::1`): allowed over `http://` or `https://`.
      - LAN (RFC1918 / IPv6 ULA / `.local` / `.lan` / `.home.arpa`): allowed ONLY when
        `allow_lan=True`.
      - Public remote endpoints: MUST use `https://` AND `allow_remote_https=True`.
    """
    if not isinstance(url, str):
        raise UnsafeUrlError("Endpoint URL must be a string")
    raw = url.strip()
    if not raw or len(raw) > 2048 or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise UnsafeUrlError("Endpoint URL is empty, too long, or contains whitespace/control characters")

    parsed = urllib.parse.urlsplit(raw)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise UnsafeUrlError(f"Blocked unsafe URL scheme {scheme!r}; only http:// (loopback/LAN) and https:// allowed")

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise UnsafeUrlError("Endpoint URL must not embed username/password credentials")

    if not parsed.netloc or not parsed.hostname:
        raise UnsafeUrlError("Endpoint URL must include a valid host")

    try:
        port = parsed.port
    except ValueError as exc:
        raise UnsafeUrlError(f"Invalid port in endpoint URL: {exc}") from exc
    if port is not None and not (1 <= port <= 65535):
        raise UnsafeUrlError("Endpoint URL port out of range [1, 65535]")

    host = parsed.hostname.lower().rstrip(".")
    if not host:
        raise UnsafeUrlError("Endpoint URL host is empty")

    if host in BLOCKED_HOSTNAMES or any(host.endswith(sfx) for sfx in BLOCKED_HOST_SUFFIXES):
        raise UnsafeUrlError(f"Blocked metadata or internal hostname (SSRF protection): {host}")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        if _is_always_blocked_ip(ip):
            raise UnsafeUrlError(f"Blocked metadata, link-local, CGNAT, or reserved IP (SSRF protection): {host}")
        if ip.is_loopback and host in ("127.0.0.1", "::1"):
            return raw
        if ip.is_loopback:
            raise UnsafeUrlError(f"Non-canonical loopback IP rejected: {host}")
        if _is_lan_ip(ip):
            if allow_lan:
                return raw
            raise UnsafeUrlError(f"LAN IP endpoint {host} rejected without explicit allow_lan=True")
        if scheme != "https":
            raise UnsafeUrlError(f"Plaintext http:// to public IP {host} is forbidden; use https://")
        if not allow_remote_https:
            raise UnsafeUrlError(f"Remote HTTPS IP endpoint {host} rejected without explicit allow_remote_https=True")
        return raw

    if _is_obfuscated_ip_host(host):
        raise UnsafeUrlError(f"Obfuscated numeric IP host rejected (SSRF protection): {host}")

    if host == "localhost":
        return raw

    if any(host.endswith(sfx) for sfx in LAN_HOST_SUFFIXES):
        if allow_lan:
            return raw
        raise UnsafeUrlError(f"LAN hostname {host} rejected without explicit allow_lan=True")

    if "." not in host:
        raise UnsafeUrlError(f"Single-label internal hostname rejected (SSRF protection): {host}")

    if scheme != "https":
        raise UnsafeUrlError(f"Plaintext http:// to public host {host} is forbidden; use https://")
    if not allow_remote_https:
        raise UnsafeUrlError(f"Remote HTTPS endpoint {host} rejected without explicit allow_remote_https=True")
    return raw


def assert_resolved_host_safe(
    url: str,
    *,
    allow_lan: bool = False,
    allow_remote_https: bool = False,
) -> None:
    """Resolve DNS right before opening a socket to prevent DNS rebinding to metadata/blocked IPs."""
    parsed = urllib.parse.urlsplit(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    port = parsed.port or (443 if scheme == "https" else 80)

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return

    is_declared_loopback = host in LOOPBACK_HOSTS
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        addr_str = str(sockaddr[0]).split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(addr_str)
        except ValueError:
            continue
        if _is_always_blocked_ip(ip):
            raise UnsafeUrlError(f"DNS resolved {host!r} to blocked IP {ip}")
        if is_declared_loopback:
            if not ip.is_loopback:
                raise UnsafeUrlError(f"Loopback host {host!r} resolved to non-loopback IP {ip}")
            continue
        if ip.is_loopback:
            raise UnsafeUrlError(f"Non-loopback host {host!r} resolved to loopback IP {ip} (DNS rebinding blocked)")
        if _is_lan_ip(ip):
            if not allow_lan:
                raise UnsafeUrlError(f"Host {host!r} resolved to LAN IP {ip} without allow_lan=True")
            continue
        if scheme != "https" or not allow_remote_https:
            raise UnsafeUrlError(f"Host {host!r} resolved to public IP {ip} without remote HTTPS opt-in")


# ---------------------------------------------------------------------------
# Pure Dry-Run G-code Thermal & XYZ Bounds Preflight Validator
# ---------------------------------------------------------------------------


def _strip_gcode_comments(line: str) -> str:
    cleaned = line.split(";", 1)[0]
    cleaned = _PAREN_COMMENT_RE.sub("", cleaned)
    cleaned = cleaned.split("*", 1)[0]
    return cleaned.strip()


def validate_gcode_safety(gcode_text: str, limits: SafetyLimits | None = None) -> GcodeValidationResult:
    """Validate G-code thermal targets and XYZ motion coordinates without touching hardware.

    Rejects:
      - M104 / M109 nozzle temperatures > limits.max_nozzle_temp_c (default 260.0 C) or < 0 C
      - M140 / M190 bed temperatures > limits.max_bed_temp_c (default 100.0 C) or < 0 C
      - Klipper SET_HEATER_TEMPERATURE commands exceeding nozzle or bed ceilings
      - G0 / G1 / G2 / G3 moves outside [min_xyz_mm, build_volume_mm] in G90 or G91 mode
      - Empty G-code streams with zero executable commands
    """
    if not isinstance(gcode_text, str):
        raise ValueError("gcode_text must be a string")
    lim = limits or SafetyLimits()
    violations: list[dict[str, Any]] = []

    relative_xyz = False
    unit_scale_mm = 1.0  # G21 mm default; G20 inches -> 25.4
    cur_x = 0.0
    cur_y = 0.0
    cur_z = 0.0

    max_nozzle_seen = 0.0
    max_bed_seen = 0.0
    min_x_seen: float | None = None
    max_x_seen: float | None = None
    min_y_seen: float | None = None
    max_y_seen: float | None = None
    min_z_seen: float | None = None
    max_z_seen: float | None = None

    lines = gcode_text.splitlines()
    executable_commands = 0

    def _check_temp(line_no: int, cmd: str, heater: str, temp_val: float, limit_c: float, code: str) -> None:
        if not math.isfinite(temp_val) or temp_val < 0.0:
            violations.append(
                {
                    "line": line_no,
                    "code": "INVALID_TEMPERATURE",
                    "command": cmd,
                    "message": f"{heater} temperature {temp_val} C is invalid",
                }
            )
            return
        if temp_val > limit_c:
            violations.append(
                {
                    "line": line_no,
                    "code": code,
                    "command": cmd,
                    "message": f"{heater} target {temp_val:.1f} C exceeds safety ceiling {limit_c:.1f} C",
                }
            )

    for line_no, raw_line in enumerate(lines, start=1):
        stripped = _strip_gcode_comments(raw_line)
        if not stripped:
            continue

        tokens = stripped.split()
        if tokens and re.fullmatch(r"[Nn]\d+", tokens[0]):
            stripped = stripped[len(tokens[0]) :].lstrip()
            tokens = stripped.split()
        if not tokens:
            continue

        executable_commands += 1
        gm_match = re.match(r"^([GgMm]\d+)(.*)$", stripped)
        if gm_match:
            head = gm_match.group(1).upper()
            rest = gm_match.group(2)
        else:
            head = tokens[0].upper()
            rest = stripped[len(tokens[0]) :]

        # Klipper extended macro: SET_HEATER_TEMPERATURE HEATER=extruder TARGET=290
        if head == "SET_HEATER_TEMPERATURE":
            kv = {k.upper(): v for k, v in _KV_PARAM_RE.findall(rest)}
            heater_name = kv.get("HEATER", "").strip().lower()
            target_raw = kv.get("TARGET")
            if target_raw is not None:
                try:
                    t_val = float(target_raw)
                except ValueError:
                    violations.append(
                        {
                            "line": line_no,
                            "code": "INVALID_TEMPERATURE",
                            "command": head,
                            "message": f"Non-numeric TARGET={target_raw!r} in SET_HEATER_TEMPERATURE",
                        }
                    )
                    continue
                if "bed" in heater_name:
                    max_bed_seen = max(max_bed_seen, t_val)
                    _check_temp(line_no, head, "Bed", t_val, lim.max_bed_temp_c, "BED_OVER_TEMP")
                elif "extruder" in heater_name or "hotend" in heater_name or "nozzle" in heater_name:
                    max_nozzle_seen = max(max_nozzle_seen, t_val)
                    _check_temp(line_no, head, "Nozzle", t_val, lim.max_nozzle_temp_c, "NOZZLE_OVER_TEMP")
            continue

        # Parse standard G/M word parameters on the line (excluding the leading command word)
        words: list[tuple[str, float]] = []
        for letter, num_s in _GCODE_WORD_RE.findall(rest):
            try:
                words.append((letter.upper(), float(num_s)))
            except ValueError:
                continue

        if head == "G90":
            relative_xyz = False
        elif head == "G91":
            relative_xyz = True
        elif head == "G21":
            unit_scale_mm = 1.0
        elif head == "G20":
            unit_scale_mm = 25.4
        elif head == "G28":
            axis_tokens = {tok[0].upper() for tok in tokens[1:] if tok and tok[0].upper() in ("X", "Y", "Z")}
            if not axis_tokens or "X" in axis_tokens:
                cur_x = 0.0
            if not axis_tokens or "Y" in axis_tokens:
                cur_y = 0.0
            if not axis_tokens or "Z" in axis_tokens:
                cur_z = 0.0
        elif head == "G92":
            for letter, val in words:
                scaled = val * unit_scale_mm
                if letter == "X":
                    cur_x = scaled
                elif letter == "Y":
                    cur_y = scaled
                elif letter == "Z":
                    cur_z = scaled
        elif head in ("M104", "M109"):
            for letter, val in words:
                if letter in ("S", "R"):
                    max_nozzle_seen = max(max_nozzle_seen, val)
                    _check_temp(line_no, head, "Nozzle", val, lim.max_nozzle_temp_c, "NOZZLE_OVER_TEMP")
        elif head in ("M140", "M190"):
            for letter, val in words:
                if letter in ("S", "R"):
                    max_bed_seen = max(max_bed_seen, val)
                    _check_temp(line_no, head, "Bed", val, lim.max_bed_temp_c, "BED_OVER_TEMP")
        elif head in ("G0", "G00", "G1", "G01", "G2", "G02", "G3", "G03"):
            moved_axes: dict[str, float] = {}
            for letter, val in words:
                if letter in ("X", "Y", "Z"):
                    scaled = val * unit_scale_mm
                    if relative_xyz:
                        if letter == "X":
                            cur_x += scaled
                            moved_axes["X"] = cur_x
                        elif letter == "Y":
                            cur_y += scaled
                            moved_axes["Y"] = cur_y
                        elif letter == "Z":
                            cur_z += scaled
                            moved_axes["Z"] = cur_z
                    else:
                        if letter == "X":
                            cur_x = scaled
                            moved_axes["X"] = cur_x
                        elif letter == "Y":
                            cur_y = scaled
                            moved_axes["Y"] = cur_y
                        elif letter == "Z":
                            cur_z = scaled
                            moved_axes["Z"] = cur_z

            if "X" in moved_axes:
                x_val = moved_axes["X"]
                min_x_seen = x_val if min_x_seen is None else min(min_x_seen, x_val)
                max_x_seen = x_val if max_x_seen is None else max(max_x_seen, x_val)
                if x_val < lim.min_xyz_mm[0] or x_val > lim.build_volume_mm[0]:
                    violations.append(
                        {
                            "line": line_no,
                            "code": "OUT_OF_BOUNDS_XYZ",
                            "command": head,
                            "message": (
                                f"X={x_val:.2f} mm outside safe build range "
                                f"[{lim.min_xyz_mm[0]:.1f}, {lim.build_volume_mm[0]:.1f}] mm"
                            ),
                        }
                    )
            if "Y" in moved_axes:
                y_val = moved_axes["Y"]
                min_y_seen = y_val if min_y_seen is None else min(min_y_seen, y_val)
                max_y_seen = y_val if max_y_seen is None else max(max_y_seen, y_val)
                if y_val < lim.min_xyz_mm[1] or y_val > lim.build_volume_mm[1]:
                    violations.append(
                        {
                            "line": line_no,
                            "code": "OUT_OF_BOUNDS_XYZ",
                            "command": head,
                            "message": (
                                f"Y={y_val:.2f} mm outside safe build range "
                                f"[{lim.min_xyz_mm[1]:.1f}, {lim.build_volume_mm[1]:.1f}] mm"
                            ),
                        }
                    )
            if "Z" in moved_axes:
                z_val = moved_axes["Z"]
                min_z_seen = z_val if min_z_seen is None else min(min_z_seen, z_val)
                max_z_seen = z_val if max_z_seen is None else max(max_z_seen, z_val)
                if z_val < lim.min_xyz_mm[2] or z_val > lim.build_volume_mm[2]:
                    violations.append(
                        {
                            "line": line_no,
                            "code": "OUT_OF_BOUNDS_XYZ",
                            "command": head,
                            "message": (
                                f"Z={z_val:.2f} mm outside safe build range "
                                f"[{lim.min_xyz_mm[2]:.1f}, {lim.build_volume_mm[2]:.1f}] mm"
                            ),
                        }
                    )

    if executable_commands == 0:
        violations.append(
            {
                "line": 0,
                "code": "EMPTY_GCODE",
                "command": "",
                "message": "G-code contains zero executable commands",
            }
        )

    return GcodeValidationResult(
        ok=len(violations) == 0,
        violations=violations,
        max_nozzle_temp_c=round(max_nozzle_seen, 2),
        max_bed_temp_c=round(max_bed_seen, 2),
        bounds_mm={
            "min_x": round(min_x_seen, 2) if min_x_seen is not None else None,
            "max_x": round(max_x_seen, 2) if max_x_seen is not None else None,
            "min_y": round(min_y_seen, 2) if min_y_seen is not None else None,
            "max_y": round(max_y_seen, 2) if max_y_seen is not None else None,
            "min_z": round(min_z_seen, 2) if min_z_seen is not None else None,
            "max_z": round(max_z_seen, 2) if max_z_seen is not None else None,
        },
        line_count=len(lines),
        limits=lim.to_dict(),
    )


# ---------------------------------------------------------------------------
# Unified OpenPrinterAdapter Base Class + 3 Protocol Implementations
# ---------------------------------------------------------------------------


def _normalize_state(raw: str) -> str:
    s = (raw or "").strip().lower()
    if not s:
        return "unknown"
    mapping = {
        "standby": "idle",
        "idle": "idle",
        "operational": "idle",
        "ready": "ready",
        "printing": "printing",
        "busy": "printing",
        "paused": "paused",
        "pausing": "paused",
        "complete": "complete",
        "finished": "complete",
        "cancelled": "cancelled",
        "canceled": "cancelled",
        "stopped": "cancelled",
        "cancelling": "cancelling",
        "error": "error",
        "attention": "error",
        "shutdown": "shutdown",
        "offline": "offline",
        "closed": "offline",
    }
    if s in mapping:
        return mapping[s]
    for key, canon in mapping.items():
        if key in s:
            return canon
    return s


class OpenPrinterAdapter(abc.ABC):
    """Unified fail-closed base interface for open-source 3D printer protocols."""

    protocol: str = ""

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str | None = None,
        limits: SafetyLimits | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        allow_lan: bool = False,
        allow_remote_https: bool = False,
    ) -> None:
        self.allow_lan = bool(allow_lan)
        self.allow_remote_https = bool(allow_remote_https)
        validated = validate_printer_url(
            base_url,
            allow_lan=self.allow_lan,
            allow_remote_https=self.allow_remote_https,
        )
        self.base_url = validated.rstrip("/")
        self.limits = limits or SafetyLimits()
        self.timeout_s = _finite_float(timeout_s, field_name="timeout_s", min_val=0.5, max_val=30.0)
        self._api_key = (api_key or "").strip()
        self._io_lock = threading.Lock()

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(protocol={self.protocol!r}, "
            f"base_url={self.base_url!r}, auth_configured={bool(self._effective_secret())})"
        )

    def _effective_secret(self) -> str:
        return self._api_key

    def _auth_headers(self) -> dict[str, str]:
        return {}

    def _require_actuation_gate(
        self,
        action: str,
        *,
        actuate: bool,
        confirmation_token: str | None,
    ) -> None:
        expected = ACTION_CONFIRM_TOKENS.get(action)
        if expected is None:
            raise ActuationGateError(f"Unsupported actuation action: {action!r}")
        if actuate is not True:
            raise ActuationGateError(
                f"Refusing {self.protocol} {action}: explicit actuate=True is required (fail-closed)."
            )
        if not isinstance(confirmation_token, str) or not hmac.compare_digest(confirmation_token.strip(), expected):
            raise ActuationGateError(
                f"Refusing {self.protocol} {action}: explicit confirmation_token={expected!r} is required."
            )

    def _http_json(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        timeout_s: float | None = None,
        lock_free: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        url = f"{self.base_url}{path}"
        validate_printer_url(url, allow_lan=self.allow_lan, allow_remote_https=self.allow_remote_https)
        assert_resolved_host_safe(url, allow_lan=self.allow_lan, allow_remote_https=self.allow_remote_https)

        headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "RealWorldClaw-OpenPrinterAdapter/1.0",
        }
        headers.update(self._auth_headers())
        if extra_headers:
            headers.update(extra_headers)

        payload: bytes | None = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        secret = self._effective_secret()
        extra_secrets = (secret,) if secret else ()
        eff_timeout = self.timeout_s if timeout_s is None else _finite_float(timeout_s, field_name="timeout_s", min_val=0.5, max_val=30.0)

        def _do_request() -> tuple[int, dict[str, Any]]:
            req = urllib.request.Request(url, data=payload, headers=headers, method=method)
            try:
                with _NO_REDIRECT_OPENER.open(req, timeout=eff_timeout) as resp:
                    status = int(getattr(resp, "status", 200))
                    raw = resp.read(MAX_HTTP_BYTES + 1)
                    if len(raw) > MAX_HTTP_BYTES:
                        raise PrinterAdapterError(
                            f"{self.protocol} response from {path} exceeded {MAX_HTTP_BYTES} byte cap"
                        )
                    if status == 204 or not raw.strip():
                        return status, {}
                    text = raw.decode("utf-8", errors="replace").strip()
                    try:
                        parsed = json.loads(text)
                    except json.JSONDecodeError as exc:
                        raise PrinterAdapterError(
                            redact_secrets(f"{self.protocol} returned non-JSON response on {method} {path}: {exc}", extra_secrets)
                        ) from exc
                    if not isinstance(parsed, dict):
                        return status, {"data": parsed}
                    return status, parsed
            except urllib.error.HTTPError as exc:
                err_code = int(exc.code)
                err_reason = exc.reason
                exc.close()
                if 300 <= err_code < 400:
                    raise UnsafeUrlError(f"{self.protocol} HTTP redirect ({err_code}) blocked for SSRF safety on {path}") from exc
                raise PrinterAdapterError(
                    redact_secrets(f"{self.protocol} HTTP {err_code} on {method} {path}: {err_reason}", extra_secrets)
                ) from exc
            except (urllib.error.URLError, OSError, TimeoutError) as exc:
                raise PrinterAdapterError(
                    redact_secrets(f"{self.protocol} request failed on {method} {path}: {exc}", extra_secrets)
                ) from exc

        if lock_free:
            return _do_request()
        with self._io_lock:
            return _do_request()

    def _sanitize_webcam_url(self, raw_url: Any) -> tuple[str | None, str | None]:
        if not isinstance(raw_url, str) or not raw_url.strip():
            return None, None
        cand = raw_url.strip()
        if cand.startswith("/"):
            cand = urllib.parse.urljoin(f"{self.base_url}/", cand)
        try:
            safe = validate_printer_url(
                cand,
                allow_lan=self.allow_lan,
                allow_remote_https=self.allow_remote_https,
            )
            return safe, None
        except UnsafeUrlError:
            return None, "Rejected unsafe upstream webcam URL"

    def _evaluate_telemetry_alerts(self, telemetry: PrinterTelemetry) -> list[str]:
        alerts = list(telemetry.safety_alerts)
        if telemetry.nozzle_temp_c is not None and telemetry.nozzle_temp_c > self.limits.max_nozzle_temp_c:
            alerts.append(
                f"Nozzle temperature {telemetry.nozzle_temp_c:.1f} C exceeds ceiling {self.limits.max_nozzle_temp_c:.1f} C"
            )
        if telemetry.nozzle_target_c is not None and telemetry.nozzle_target_c > self.limits.max_nozzle_temp_c:
            alerts.append(
                f"Nozzle target {telemetry.nozzle_target_c:.1f} C exceeds ceiling {self.limits.max_nozzle_temp_c:.1f} C"
            )
        if telemetry.bed_temp_c is not None and telemetry.bed_temp_c > self.limits.max_bed_temp_c:
            alerts.append(
                f"Bed temperature {telemetry.bed_temp_c:.1f} C exceeds ceiling {self.limits.max_bed_temp_c:.1f} C"
            )
        if telemetry.bed_target_c is not None and telemetry.bed_target_c > self.limits.max_bed_temp_c:
            alerts.append(
                f"Bed target {telemetry.bed_target_c:.1f} C exceeds ceiling {self.limits.max_bed_temp_c:.1f} C"
            )
        return alerts

    def validate_gcode(self, gcode_text: str) -> GcodeValidationResult:
        """Run dry-run thermal and XYZ build-volume preflight check against this adapter's SafetyLimits."""
        return validate_gcode_safety(gcode_text, self.limits)

    @abc.abstractmethod
    def get_telemetry(self) -> PrinterTelemetry:
        """Read normalized telemetry and webcam URL from the printer."""

    @abc.abstractmethod
    def emergency_stop(self, *, actuate: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        """Trigger lock-free emergency stop when explicitly confirmed."""

    @abc.abstractmethod
    def cancel_print(self, *, actuate: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        """Cancel active print job when explicitly confirmed."""

    @abc.abstractmethod
    def pause_print(self, *, actuate: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        """Pause active print job when explicitly confirmed."""


class MoonrakerAdapter(OpenPrinterAdapter):
    """Klipper / Moonraker adapter with normalized object telemetry, webcam discovery, and lock-free E-STOP."""

    protocol = "moonraker"
    OBJECTS_QUERY_PATH = "/printer/objects/query?extruder&heater_bed&print_stats&virtual_sdcard&display_status"

    def _effective_secret(self) -> str:
        return self._api_key or os.environ.get("RWC_MOONRAKER_API_KEY", "").strip()

    def _auth_headers(self) -> dict[str, str]:
        secret = self._effective_secret()
        return {"X-Api-Key": secret} if secret else {}

    def _discover_webcam_url(self) -> tuple[str | None, str | None]:
        try:
            _status, resp = self._http_json("GET", "/server/webcams/list")
        except (PrinterAdapterError, UnsafeUrlError):
            return None, None
        result = resp.get("result") if isinstance(resp.get("result"), dict) else resp
        webcams = result.get("webcams") if isinstance(result, dict) else None
        if not isinstance(webcams, list) or not webcams:
            return None, None
        chosen: dict[str, Any] | None = None
        for cam in webcams:
            if isinstance(cam, dict) and cam.get("enabled", True):
                chosen = cam
                break
        if chosen is None and isinstance(webcams[0], dict):
            chosen = webcams[0]
        if not chosen:
            return None, None
        raw_cam_url = chosen.get("snapshot_url") or chosen.get("stream_url")
        return self._sanitize_webcam_url(raw_cam_url)

    def get_telemetry(self) -> PrinterTelemetry:
        _status, resp = self._http_json("GET", self.OBJECTS_QUERY_PATH)
        result = resp.get("result") if isinstance(resp.get("result"), dict) else resp
        status_obj = result.get("status") if isinstance(result.get("status"), dict) else {}

        extruder = status_obj.get("extruder") if isinstance(status_obj.get("extruder"), dict) else {}
        heater_bed = status_obj.get("heater_bed") if isinstance(status_obj.get("heater_bed"), dict) else {}
        print_stats = status_obj.get("print_stats") if isinstance(status_obj.get("print_stats"), dict) else {}
        virtual_sdcard = status_obj.get("virtual_sdcard") if isinstance(status_obj.get("virtual_sdcard"), dict) else {}
        display_status = status_obj.get("display_status") if isinstance(status_obj.get("display_status"), dict) else {}

        raw_state = str(print_stats.get("state") or "unknown")
        raw_progress = virtual_sdcard.get("progress")
        if raw_progress is None:
            raw_progress = display_status.get("progress")
        progress_f = _opt_float(raw_progress, ndigits=None)
        progress_pct: float | None = None
        if progress_f is not None:
            progress_pct = round(max(0.0, min(100.0, progress_f * 100.0 if progress_f <= 1.0 else progress_f)), 2)

        job_name_raw = print_stats.get("filename")
        job_name = str(job_name_raw).strip() if isinstance(job_name_raw, str) and job_name_raw.strip() else None

        webcam_url, cam_alert = self._discover_webcam_url()
        alerts = [cam_alert] if cam_alert else []

        telemetry = PrinterTelemetry(
            protocol=self.protocol,
            endpoint=self.base_url,
            state=_normalize_state(raw_state),
            raw_state=raw_state,
            nozzle_temp_c=_opt_float(extruder.get("temperature")),
            nozzle_target_c=_opt_float(extruder.get("target")),
            bed_temp_c=_opt_float(heater_bed.get("temperature")),
            bed_target_c=_opt_float(heater_bed.get("target")),
            progress_pct=progress_pct,
            job_name=job_name,
            webcam_url=webcam_url,
            safety_alerts=alerts,
        )
        telemetry.safety_alerts = self._evaluate_telemetry_alerts(telemetry)
        return telemetry

    def emergency_stop(self, *, actuate: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        """Lock-free E-STOP directly hitting `/printer/emergency_stop` without acquiring `_io_lock`."""
        self._require_actuation_gate("emergency_stop", actuate=actuate, confirmation_token=confirmation_token)
        status, resp = self._http_json(
            "POST",
            "/printer/emergency_stop",
            timeout_s=min(self.timeout_s, 3.0),
            lock_free=True,
        )
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "emergency_stop",
            "lock_free": True,
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }

    def cancel_print(self, *, actuate: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        self._require_actuation_gate("cancel", actuate=actuate, confirmation_token=confirmation_token)
        status, resp = self._http_json("POST", "/printer/print/cancel")
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "cancel",
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }

    def pause_print(self, *, actuate: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        self._require_actuation_gate("pause", actuate=actuate, confirmation_token=confirmation_token)
        status, resp = self._http_json("POST", "/printer/print/pause")
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "pause",
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }


class OctoPrintAdapter(OpenPrinterAdapter):
    """OctoPrint REST adapter (`X-Api-Key` header, never logged/echoed)."""

    protocol = "octoprint"

    def _effective_secret(self) -> str:
        return self._api_key or os.environ.get("RWC_OCTOPRINT_API_KEY", "").strip()

    def _auth_headers(self) -> dict[str, str]:
        secret = self._effective_secret()
        if not secret:
            raise PrinterAdapterError(
                "OctoPrint API key missing: provide api_key or set RWC_OCTOPRINT_API_KEY in environment"
            )
        return {"X-Api-Key": secret}

    def _discover_webcam_url(self) -> tuple[str | None, str | None]:
        try:
            _status, settings = self._http_json("GET", "/api/settings")
        except (PrinterAdapterError, UnsafeUrlError):
            return None, None
        raw_cam_url: Any = None
        webcam_cfg = settings.get("webcam")
        if isinstance(webcam_cfg, dict) and webcam_cfg.get("webcamEnabled", True):
            raw_cam_url = webcam_cfg.get("snapshotUrl") or webcam_cfg.get("streamUrl")
        if not raw_cam_url:
            plugins = settings.get("plugins")
            if isinstance(plugins, dict):
                classic = plugins.get("classicwebcam")
                if isinstance(classic, dict):
                    raw_cam_url = classic.get("snapshot") or classic.get("stream")
        return self._sanitize_webcam_url(raw_cam_url)

    def get_telemetry(self) -> PrinterTelemetry:
        _p_status, printer_resp = self._http_json("GET", "/api/printer")
        _j_status, job_resp = self._http_json("GET", "/api/job")

        temps = printer_resp.get("temperature") if isinstance(printer_resp.get("temperature"), dict) else {}
        tool0 = temps.get("tool0") if isinstance(temps.get("tool0"), dict) else {}
        bed = temps.get("bed") if isinstance(temps.get("bed"), dict) else {}

        state_obj = printer_resp.get("state") if isinstance(printer_resp.get("state"), dict) else {}
        raw_state = str(state_obj.get("text") or job_resp.get("state") or "unknown")

        progress_obj = job_resp.get("progress") if isinstance(job_resp.get("progress"), dict) else {}
        comp = _opt_float(progress_obj.get("completion"))
        progress_pct = round(max(0.0, min(100.0, comp)), 2) if comp is not None else None

        job_obj = job_resp.get("job") if isinstance(job_resp.get("job"), dict) else {}
        file_obj = job_obj.get("file") if isinstance(job_obj.get("file"), dict) else {}
        raw_name = file_obj.get("display") or file_obj.get("name")
        job_name = str(raw_name).strip() if isinstance(raw_name, str) and raw_name.strip() else None

        webcam_url, cam_alert = self._discover_webcam_url()
        alerts = [cam_alert] if cam_alert else []

        telemetry = PrinterTelemetry(
            protocol=self.protocol,
            endpoint=self.base_url,
            state=_normalize_state(raw_state),
            raw_state=raw_state,
            nozzle_temp_c=_opt_float(tool0.get("actual")),
            nozzle_target_c=_opt_float(tool0.get("target")),
            bed_temp_c=_opt_float(bed.get("actual")),
            bed_target_c=_opt_float(bed.get("target")),
            progress_pct=progress_pct,
            job_name=job_name,
            webcam_url=webcam_url,
            safety_alerts=alerts,
        )
        telemetry.safety_alerts = self._evaluate_telemetry_alerts(telemetry)
        return telemetry

    def emergency_stop(self, *, actuate: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        """Lock-free M112 emergency stop via `/api/printer/command`."""
        self._require_actuation_gate("emergency_stop", actuate=actuate, confirmation_token=confirmation_token)
        status, resp = self._http_json(
            "POST",
            "/api/printer/command",
            body={"command": "M112"},
            timeout_s=min(self.timeout_s, 3.0),
            lock_free=True,
        )
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "emergency_stop",
            "command": "M112",
            "lock_free": True,
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }

    def cancel_print(self, *, actuate: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        self._require_actuation_gate("cancel", actuate=actuate, confirmation_token=confirmation_token)
        status, resp = self._http_json("POST", "/api/job", body={"command": "cancel"})
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "cancel",
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }

    def pause_print(self, *, actuate: bool = False, confirmation_token: str | None = None) -> dict[str, Any]:
        self._require_actuation_gate("pause", actuate=actuate, confirmation_token=confirmation_token)
        status, resp = self._http_json("POST", "/api/job", body={"command": "pause", "action": "pause"})
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "pause",
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }


class PrusaLinkAdapter(OpenPrinterAdapter):
    """PrusaLink v1 REST adapter (`X-Api-Key` or `Bearer` auth, never echoed)."""

    protocol = "prusalink"

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str | None = None,
        auth_scheme: str | None = None,
        limits: SafetyLimits | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        allow_lan: bool = False,
        allow_remote_https: bool = False,
    ) -> None:
        super().__init__(
            base_url,
            api_key=api_key,
            limits=limits,
            timeout_s=timeout_s,
            allow_lan=allow_lan,
            allow_remote_https=allow_remote_https,
        )
        if auth_scheme is not None:
            norm = auth_scheme.strip()
            if norm.lower() == "bearer":
                self._auth_scheme: str | None = "Bearer"
            elif norm.lower() == "x-api-key":
                self._auth_scheme = "X-Api-Key"
            else:
                raise ValueError("PrusaLink auth_scheme must be 'X-Api-Key' or 'Bearer'")
        else:
            self._auth_scheme = None

    def _resolve_scheme_and_secret(self) -> tuple[str, str]:
        if self._api_key:
            return (self._auth_scheme or "X-Api-Key"), self._api_key
        env_key = os.environ.get("RWC_PRUSALINK_API_KEY", "").strip()
        env_tok = os.environ.get("RWC_PRUSALINK_TOKEN", "").strip()
        if self._auth_scheme == "Bearer":
            return "Bearer", (env_tok or env_key)
        if self._auth_scheme == "X-Api-Key":
            return "X-Api-Key", (env_key or env_tok)
        if env_key:
            return "X-Api-Key", env_key
        if env_tok:
            return "Bearer", env_tok
        return "X-Api-Key", ""

    def _effective_secret(self) -> str:
        _, secret = self._resolve_scheme_and_secret()
        return secret

    def _auth_headers(self) -> dict[str, str]:
        scheme, secret = self._resolve_scheme_and_secret()
        if not secret:
            raise PrinterAdapterError(
                "PrusaLink credential missing: provide api_key or set RWC_PRUSALINK_API_KEY / RWC_PRUSALINK_TOKEN"
            )
        if scheme == "Bearer":
            return {"Authorization": f"Bearer {secret}"}
        return {"X-Api-Key": secret}

    def _discover_webcam_url(self) -> tuple[str | None, str | None]:
        try:
            _status, resp = self._http_json("GET", "/api/v1/cameras")
        except (PrinterAdapterError, UnsafeUrlError):
            return None, None
        cams = resp.get("camera_list") if isinstance(resp.get("camera_list"), list) else None
        if not cams:
            return None, None
        first = cams[0] if isinstance(cams[0], dict) else {}
        cfg = first.get("config") if isinstance(first.get("config"), dict) else {}
        raw_url = cfg.get("snapshot_url") or first.get("snapshot_url")
        if not raw_url and cfg.get("camera_id"):
            raw_url = f"/api/v1/cameras/{urllib.parse.quote(str(cfg['camera_id']), safe='')}/snap"
        return self._sanitize_webcam_url(raw_url)

    def _resolve_active_job_id(self, explicit_job_id: int | None) -> int | None:
        if explicit_job_id is not None:
            if isinstance(explicit_job_id, bool) or not isinstance(explicit_job_id, int) or explicit_job_id < 0:
                raise ValueError("job_id must be a non-negative integer")
            return explicit_job_id
        try:
            status, job_resp = self._http_json("GET", "/api/v1/job")
        except PrinterAdapterError:
            return None
        if status == 204 or not job_resp:
            return None
        jid = job_resp.get("id")
        return jid if isinstance(jid, int) and not isinstance(jid, bool) and jid >= 0 else None

    def get_telemetry(self) -> PrinterTelemetry:
        _st_code, status_resp = self._http_json("GET", "/api/v1/status")
        job_resp: dict[str, Any] = {}
        try:
            job_code, parsed_job = self._http_json("GET", "/api/v1/job")
            if job_code != 204:
                job_resp = parsed_job
        except PrinterAdapterError:
            job_resp = {}

        printer_obj = status_resp.get("printer") if isinstance(status_resp.get("printer"), dict) else {}
        status_job = status_resp.get("job") if isinstance(status_resp.get("job"), dict) else {}

        raw_state = str(printer_obj.get("state") or job_resp.get("state") or "unknown")
        raw_progress = job_resp.get("progress")
        if raw_progress is None:
            raw_progress = status_job.get("progress")
        prog_f = _opt_float(raw_progress)
        progress_pct = round(max(0.0, min(100.0, prog_f)), 2) if prog_f is not None else None

        file_obj = job_resp.get("file") if isinstance(job_resp.get("file"), dict) else {}
        raw_name = file_obj.get("display_name") or file_obj.get("name")
        job_name = str(raw_name).strip() if isinstance(raw_name, str) and raw_name.strip() else None

        webcam_url, cam_alert = self._discover_webcam_url()
        alerts = [cam_alert] if cam_alert else []

        telemetry = PrinterTelemetry(
            protocol=self.protocol,
            endpoint=self.base_url,
            state=_normalize_state(raw_state),
            raw_state=raw_state,
            nozzle_temp_c=_opt_float(printer_obj.get("temp_nozzle")),
            nozzle_target_c=_opt_float(printer_obj.get("target_nozzle")),
            bed_temp_c=_opt_float(printer_obj.get("temp_bed")),
            bed_target_c=_opt_float(printer_obj.get("target_bed")),
            progress_pct=progress_pct,
            job_name=job_name,
            webcam_url=webcam_url,
            safety_alerts=alerts,
        )
        telemetry.safety_alerts = self._evaluate_telemetry_alerts(telemetry)
        return telemetry

    def emergency_stop(
        self,
        *,
        actuate: bool = False,
        confirmation_token: str | None = None,
        job_id: int | None = None,
    ) -> dict[str, Any]:
        """Lock-free immediate job abort via PrusaLink v1 DELETE `/api/v1/job`."""
        self._require_actuation_gate("emergency_stop", actuate=actuate, confirmation_token=confirmation_token)
        if job_id is not None and (isinstance(job_id, bool) or not isinstance(job_id, int) or job_id < 0):
            raise ValueError("job_id must be a non-negative integer")
        path = f"/api/v1/job/{job_id}" if job_id is not None else "/api/v1/job"
        status, resp = self._http_json(
            "DELETE",
            path,
            timeout_s=min(self.timeout_s, 3.0),
            lock_free=True,
        )
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "emergency_stop",
            "method": "prusalink_job_abort",
            "lock_free": True,
            "http_status": status,
            "endpoint": self.base_url,
            "note": "PrusaLink v1 HTTP API aborts active job immediately; hardware reset/power required for M112.",
            "response": resp,
        }

    def cancel_print(
        self,
        *,
        actuate: bool = False,
        confirmation_token: str | None = None,
        job_id: int | None = None,
    ) -> dict[str, Any]:
        self._require_actuation_gate("cancel", actuate=actuate, confirmation_token=confirmation_token)
        resolved_id = self._resolve_active_job_id(job_id)
        path = f"/api/v1/job/{resolved_id}" if resolved_id is not None else "/api/v1/job"
        status, resp = self._http_json("DELETE", path)
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "cancel",
            "job_id": resolved_id,
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }

    def pause_print(
        self,
        *,
        actuate: bool = False,
        confirmation_token: str | None = None,
        job_id: int | None = None,
    ) -> dict[str, Any]:
        self._require_actuation_gate("pause", actuate=actuate, confirmation_token=confirmation_token)
        resolved_id = self._resolve_active_job_id(job_id)
        path = f"/api/v1/job/{resolved_id}/pause" if resolved_id is not None else "/api/v1/job/pause"
        status, resp = self._http_json("PUT", path)
        return {
            "ok": True,
            "protocol": self.protocol,
            "action": "pause",
            "job_id": resolved_id,
            "http_status": status,
            "endpoint": self.base_url,
            "response": resp,
        }


def normalize_protocol(protocol: str) -> str:
    if not isinstance(protocol, str) or not protocol.strip():
        raise ValueError(f"protocol must be one of {SUPPORTED_PROTOCOLS}")
    canon = PROTOCOL_ALIASES.get(protocol.strip().lower())
    if canon is None:
        raise ValueError(f"Unsupported printer protocol {protocol!r}; expected one of {SUPPORTED_PROTOCOLS}")
    return canon


def create_printer_adapter(
    protocol: str,
    url: str,
    *,
    api_key: str | None = None,
    auth_scheme: str | None = None,
    limits: SafetyLimits | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    allow_lan: bool = False,
    allow_remote_https: bool = False,
) -> OpenPrinterAdapter:
    """Instantiate the protocol-specific OpenPrinterAdapter."""
    canon = normalize_protocol(protocol)
    if canon == "moonraker":
        return MoonrakerAdapter(
            url,
            api_key=api_key,
            limits=limits,
            timeout_s=timeout_s,
            allow_lan=allow_lan,
            allow_remote_https=allow_remote_https,
        )
    if canon == "octoprint":
        return OctoPrintAdapter(
            url,
            api_key=api_key,
            limits=limits,
            timeout_s=timeout_s,
            allow_lan=allow_lan,
            allow_remote_https=allow_remote_https,
        )
    return PrusaLinkAdapter(
        url,
        api_key=api_key,
        auth_scheme=auth_scheme,
        limits=limits,
        timeout_s=timeout_s,
        allow_lan=allow_lan,
        allow_remote_https=allow_remote_https,
    )


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def _parse_build_volume(raw: str) -> tuple[float, float, float]:
    parts = [p.strip() for p in raw.replace("x", ",").replace("X", ",").split(",") if p.strip()]
    if len(parts) != 3:
        raise ValueError("build-volume must be three numbers like '220,220,220'")
    return (float(parts[0]), float(parts[1]), float(parts[2]))


def _emit(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for k, v in payload.items():
            print(f"{k}: {v}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="RealWorldClaw Universal Open-Source 3D Printer Protocol Adapter CLI",
    )
    parser.add_argument(
        "--protocol",
        required=True,
        choices=["moonraker", "klipper", "octoprint", "prusalink"],
        help="Open-source printer protocol",
    )
    parser.add_argument("--url", required=True, help="Explicit printer base URL (loopback, LAN, or HTTPS)")
    parser.add_argument(
        "--action",
        required=True,
        choices=["status", "validate-gcode", "cancel", "pause", "estop"],
        help="Action to perform",
    )
    parser.add_argument("--gcode-file", help="Path to G-code file for --action validate-gcode (or '-' for stdin)")
    parser.add_argument("--allow-lan", action="store_true", help="Explicitly opt in to RFC1918 / .local LAN endpoints")
    parser.add_argument(
        "--allow-remote-https",
        action="store_true",
        help="Explicitly opt in to public HTTPS printer endpoints",
    )
    parser.add_argument("--auth-scheme", choices=["X-Api-Key", "Bearer"], help="Auth header scheme for PrusaLink")
    parser.add_argument("--max-nozzle-c", type=float, default=HARD_MAX_NOZZLE_TEMP_C, help="Max nozzle temp (<= 260 C)")
    parser.add_argument("--max-bed-c", type=float, default=HARD_MAX_BED_TEMP_C, help="Max bed temp (<= 100 C)")
    parser.add_argument("--build-volume", default="220,220,220", help="Build volume X,Y,Z mm (default 220,220,220)")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="HTTP timeout in seconds")
    parser.add_argument("--actuate", action="store_true", help="Explicitly arm physical actuation for cancel/pause/estop")
    parser.add_argument("--confirm", dest="confirm_token", help="Explicit confirmation token (CONFIRM_ESTOP/CONFIRM_CANCEL/CONFIRM_PAUSE)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    args = parser.parse_args(argv)

    try:
        limits = SafetyLimits(
            max_nozzle_temp_c=args.max_nozzle_c,
            max_bed_temp_c=args.max_bed_c,
            build_volume_mm=_parse_build_volume(args.build_volume),
        )
        adapter = create_printer_adapter(
            args.protocol,
            args.url,
            auth_scheme=args.auth_scheme,
            limits=limits,
            timeout_s=args.timeout,
            allow_lan=args.allow_lan,
            allow_remote_https=args.allow_remote_https,
        )

        if args.action == "status":
            telem = adapter.get_telemetry()
            _emit({"ok": True, "telemetry": telem.to_dict()}, as_json=args.as_json)
            return 0

        if args.action == "validate-gcode":
            if args.gcode_file and args.gcode_file != "-":
                gcode_text = Path(args.gcode_file).read_text(encoding="utf-8")
            else:
                gcode_text = sys.stdin.read()
            res = adapter.validate_gcode(gcode_text)
            _emit(res.to_dict(), as_json=args.as_json)
            return 0 if res.ok else 2

        if args.action == "estop":
            out = adapter.emergency_stop(actuate=args.actuate, confirmation_token=args.confirm_token)
            _emit(out, as_json=args.as_json)
            return 0

        if args.action == "cancel":
            out = adapter.cancel_print(actuate=args.actuate, confirmation_token=args.confirm_token)
            _emit(out, as_json=args.as_json)
            return 0

        if args.action == "pause":
            out = adapter.pause_print(actuate=args.actuate, confirmation_token=args.confirm_token)
            _emit(out, as_json=args.as_json)
            return 0

        raise ValueError(f"Unknown action: {args.action}")

    except (UnsafeUrlError, ActuationGateError, PrinterAdapterError, ValueError, OSError) as exc:
        _emit(
            {
                "ok": False,
                "error_type": type(exc).__name__,
                "error": redact_secrets(str(exc)),
            },
            as_json=args.as_json,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
