#!/usr/bin/env python3
"""Declarative Third-Party Hardware Provider Plugin Registry (RWRP v1).

Allows external factories, local printer bridges, or community hardware providers to
register via declarative JSON manifests (`schema: "rwrp.provider.v1"`) stored in
`~/.rwc-router-plugins/*.json` or loaded programmatically.

Safety & honesty invariants enforced fail-closed:
  - Strict manifest schema validation (`id`, `domain`, `region`, `supported_processes`,
    `max_voltage_v <= 48`, and `pricing_model` or `http_quote_endpoint`).
  - Strict SSRF & URL scheme protection: HTTPS-only for remote endpoints, blocking
    private RFC1918, loopback, link-local/cloud-metadata, CGNAT, IPv4-mapped IPv6,
    obfuscated numeric IPs, and internal suffixes unless explicitly declared as a
    `local_edge` loopback bridge (`127.0.0.1` / `localhost` / `::1`).
  - Honest `quote_source` tagging (`local_edge` | `live_api` | `formula_estimate_pre_api`):
    a static formula manifest can never claim `live_api`.
"""
from __future__ import annotations

import ipaddress
import json
import math
import os
import pathlib
import re
import socket
import threading
import urllib.parse
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Callable, Iterable

PLUGIN_MANIFEST_SCHEMA = "rwrp.provider.v1"
MAX_SAFE_VOLTAGE_V = 48.0
MAX_MANIFEST_BYTES = 64 * 1024
MONEY_Q = Decimal("0.01")

VALID_DOMAINS: tuple[str, ...] = ("pcb_pcba", "mech_3dp_cnc", "parts_bom", "logistics_human")
VALID_PROCESSES: tuple[str, ...] = (
    "pcb_bare",
    "pcb_smt",
    "3dp_fdm",
    "3dp_sla",
    "3dp_sls_mjf",
    "cnc_alu",
    "sheet_metal",
    "parts_bom",
    "consolidation",
    "human_assembly",
)
VALID_MODES: tuple[str, ...] = ("LOCAL_EDGE", "DIRECT_API", "ORDER_PACK", "HUMAN_WO", "CONSOLIDATION_HUB")
VALID_QUOTE_SOURCES: tuple[str, ...] = ("local_edge", "live_api", "formula_estimate_pre_api")

BUILTIN_PROVIDER_IDS: frozenset[str] = frozenset(
    {
        "jlcpcb",
        "pcbway",
        "macrofab",
        "oshpark",
        "bambu_local",
        "jlc3dp_cnc",
        "craftcloud",
        "xometry",
        "sendcutsend",
        "mouser",
        "digikey",
        "nexar_octopart",
        "lcsc",
        "cn_consolidation_hub",
        "human_dispatch",
    }
)

PROVIDER_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,47}$")
REGION_ISO2_RE = re.compile(r"^[A-Z]{2}$")
ENV_VAR_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata",
        "metadata.google.internal",
        "metadata.goog",
        "instance-data",
        "169.254.169.254",
    }
)
BLOCKED_HOST_SUFFIXES: tuple[str, ...] = (
    ".local",
    ".localhost",
    ".internal",
    ".home.arpa",
    ".lan",
    ".localdomain",
)
CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")

_REGISTRY_LOCK = threading.RLock()
_REGISTERED_PLUGINS: dict[str, dict[str, Any]] = {}


class PluginValidationError(ValueError):
    """Raised when a declarative provider plugin manifest violates safety or schema invariants."""


def _dec_money(val: Any, *, field: str) -> Decimal:
    if isinstance(val, bool):
        raise PluginValidationError(f"{field} must be a non-negative number")
    try:
        dec = Decimal(str(val))
    except (InvalidOperation, ValueError) as exc:
        raise PluginValidationError(f"{field} is not a valid decimal: {val!r}") from exc
    if not dec.is_finite() or dec < Decimal("0") or dec > Decimal("1000000.00"):
        raise PluginValidationError(f"{field} out of allowed bounds [0, 1000000]")
    return dec.quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def _fmt(val: Decimal) -> str:
    return f"{val.quantize(MONEY_Q, rounding=ROUND_HALF_UP):.2f}"


def _finite_number(val: Any, *, field: str, min_val: float, max_val: float) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise PluginValidationError(f"{field} must be a finite number")
    num = float(val)
    if not math.isfinite(num) or num < min_val or num > max_val:
        raise PluginValidationError(f"{field} must be within [{min_val}, {max_val}]")
    return num


def _strict_int(val: Any, *, field: str, min_val: int, max_val: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise PluginValidationError(f"{field} must be an integer")
    if val < min_val or val > max_val:
        raise PluginValidationError(f"{field} must be within [{min_val}, {max_val}]")
    return val


def _is_obfuscated_ip_host(host: str) -> bool:
    """Detect decimal, hex, octal, or short-form numeric IPv4 bypasses (e.g. 2130706433, 0x7f000001, 0177.0.0.1)."""
    parts = host.split(".")
    if not parts or any(not p for p in parts):
        return False
    for p in parts:
        pl = p.lower()
        if pl.startswith("0x"):
            if not re.fullmatch(r"0x[0-9a-f]+", pl):
                return False
        elif not p.isdigit():
            return False
    return True


def _check_ip_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_local_edge: bool, raw_host: str) -> None:
    effective: ipaddress.IPv4Address | ipaddress.IPv6Address = ip
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        effective = ip.ipv4_mapped
        # IPv4-mapped IPv6 literals are never accepted even for local_edge to prevent ambiguity.
        raise PluginValidationError(f"IPv4-mapped IPv6 address rejected (SSRF protection): {raw_host}")
    if allow_local_edge and effective.is_loopback and raw_host in ("127.0.0.1", "::1"):
        return
    if (
        effective.is_private
        or effective.is_loopback
        or effective.is_link_local
        or effective.is_multicast
        or effective.is_reserved
        or effective.is_unspecified
    ):
        raise PluginValidationError(f"Private, loopback, link-local, or reserved IP rejected (SSRF protection): {raw_host}")
    if isinstance(effective, ipaddress.IPv4Address) and effective in CGNAT_NET:
        raise PluginValidationError(f"CGNAT IP rejected (SSRF protection): {raw_host}")


def validate_endpoint_url(url: str, *, allow_local_edge: bool = False) -> str:
    """Validate provider HTTP/HTTPS endpoint with fail-closed SSRF & scheme protections.

    - Remote providers MUST use `https://` and a public non-private host.
    - `http://` is permitted ONLY when `allow_local_edge=True` AND host is strictly loopback
      (`127.0.0.1`, `localhost`, or `::1`).
    """
    if not isinstance(url, str):
        raise PluginValidationError("Endpoint URL must be a string")
    raw = url.strip()
    if not raw or len(raw) > 2048 or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise PluginValidationError("Endpoint URL is empty, too long, or contains control/whitespace characters")

    parsed = urllib.parse.urlsplit(raw)
    if parsed.username is not None or parsed.password is not None:
        raise PluginValidationError("Endpoint URL must not embed username or password credentials")

    scheme = parsed.scheme.lower()
    if scheme not in ("https", "http"):
        raise PluginValidationError(f"Unsafe URL scheme {scheme!r}; only https:// is allowed (or http:// loopback for local_edge)")

    if not parsed.netloc or not parsed.hostname:
        raise PluginValidationError("Endpoint URL must include a valid host")

    try:
        port = parsed.port
    except ValueError as exc:
        raise PluginValidationError(f"Invalid port in endpoint URL: {exc}") from exc
    if port is not None and not (1 <= port <= 65535):
        raise PluginValidationError("Endpoint URL port out of range")

    host = parsed.hostname.lower().rstrip(".")
    if not host:
        raise PluginValidationError("Endpoint URL host is empty")

    if scheme == "http":
        if not allow_local_edge or host not in LOOPBACK_HOSTS:
            raise PluginValidationError(
                "Plaintext http:// endpoints are forbidden unless local_edge=true and host is loopback (127.0.0.1/localhost/::1)"
            )
        return raw

    # HTTPS scheme: still enforce strict SSRF host & IP checks
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        _check_ip_address(ip, allow_local_edge=allow_local_edge, raw_host=host)
        return raw

    if _is_obfuscated_ip_host(host):
        raise PluginValidationError(f"Obfuscated numeric IP host rejected (SSRF protection): {host}")

    if host == "localhost" and allow_local_edge:
        return raw

    if host in BLOCKED_HOSTNAMES or any(host.endswith(suffix) for suffix in BLOCKED_HOST_SUFFIXES):
        raise PluginValidationError(f"Internal or local hostname rejected (SSRF protection): {host}")

    if "." not in host:
        raise PluginValidationError(f"Single-label internal hostname rejected (SSRF protection): {host}")

    return raw


def assert_resolved_host_safe(url: str, *, allow_local_edge: bool = False) -> None:
    """Resolve DNS at actual network request time to block DNS-rebinding to private/link-local IPs."""
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if allow_local_edge and host in LOOPBACK_HOSTS:
        return
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        return
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        addr_str = str(sockaddr[0]).split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(addr_str)
        except ValueError:
            continue
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
            or (isinstance(ip, ipaddress.IPv4Address) and ip in CGNAT_NET)
        ):
            raise PluginValidationError(f"DNS resolved {host!r} to blocked private/internal IP {ip}")


def _validate_envelope_mm(val: Any, *, field: str = "envelope_mm") -> list[float]:
    if not isinstance(val, list) or len(val) != 3:
        raise PluginValidationError(f"{field} must be [x_mm, y_mm, z_mm]")
    return [_finite_number(v, field=f"{field}[{idx}]", min_val=1.0, max_val=5000.0) for idx, v in enumerate(val)]


def _validate_pricing_model(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise PluginValidationError("pricing_model must be a JSON object")
    currency = str(raw.get("currency") or "USD").strip().upper()
    if currency != "USD":
        raise PluginValidationError("pricing_model.currency must be 'USD'")
    raw_setup = raw.get("setup_fee_usd") if raw.get("setup_fee_usd") is not None else raw.get("setup_usd", 0.0)
    setup_dec = _dec_money(raw_setup, field="pricing_model.setup_fee_usd")
    unit_dec = _dec_money(raw.get("unit_base_usd", 0.0), field="pricing_model.unit_base_usd")
    out: dict[str, Any] = {
        "currency": "USD",
        "setup_fee_usd": _fmt(setup_dec),
        "setup_usd": float(setup_dec),
        "unit_base_usd": _fmt(unit_dec),
        "per_cm3_usd": _finite_number(raw.get("per_cm3_usd", 0.0), field="pricing_model.per_cm3_usd", min_val=0.0, max_val=10000.0),
        "per_cm2_usd": _finite_number(raw.get("per_cm2_usd", 0.0), field="pricing_model.per_cm2_usd", min_val=0.0, max_val=10000.0),
        "per_part_usd": _finite_number(raw.get("per_part_usd", 0.0), field="pricing_model.per_part_usd", min_val=0.0, max_val=10000.0),
        "min_order_usd": float(_dec_money(raw.get("min_order_usd", 0.0), field="pricing_model.min_order_usd")),
        "build_days": _strict_int(raw.get("build_days", 2), field="pricing_model.build_days", min_val=0, max_val=180),
    }
    if raw.get("shipping_usd") is not None:
        out["shipping_usd"] = float(_dec_money(raw["shipping_usd"], field="pricing_model.shipping_usd"))
    if raw.get("shipping_days") is not None:
        out["shipping_days"] = _strict_int(raw["shipping_days"], field="pricing_model.shipping_days", min_val=0, max_val=90)
    if raw.get("domestic_shipping_usd") is not None:
        out["domestic_shipping_usd"] = _fmt(_dec_money(raw["domestic_shipping_usd"], field="pricing_model.domestic_shipping_usd"))
    if raw.get("intl_shipping_usd") is not None:
        out["intl_shipping_usd"] = _fmt(_dec_money(raw["intl_shipping_usd"], field="pricing_model.intl_shipping_usd"))
    if raw.get("domestic_shipping_days") is not None:
        out["domestic_shipping_days"] = _strict_int(raw["domestic_shipping_days"], field="pricing_model.domestic_shipping_days", min_val=0, max_val=60)
    if raw.get("intl_shipping_days") is not None:
        out["intl_shipping_days"] = _strict_int(raw["intl_shipping_days"], field="pricing_model.intl_shipping_days", min_val=0, max_val=90)
    if raw.get("max_layers") is not None:
        out["max_layers"] = _strict_int(raw["max_layers"], field="pricing_model.max_layers", min_val=1, max_val=32)
    if raw.get("min_quantity") is not None:
        out["min_quantity"] = _strict_int(raw["min_quantity"], field="pricing_model.min_quantity", min_val=1, max_val=100000)
    if raw.get("max_quantity") is not None:
        out["max_quantity"] = _strict_int(raw["max_quantity"], field="pricing_model.max_quantity", min_val=1, max_val=1000000)
    if raw.get("envelope_mm") is not None:
        out["envelope_mm"] = _validate_envelope_mm(raw["envelope_mm"], field="pricing_model.envelope_mm")
    return out


def validate_provider_manifest(
    manifest: dict[str, Any],
    *,
    builtin_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Validate and normalize a declarative `rwrp.provider.v1` provider manifest."""
    if not isinstance(manifest, dict):
        raise PluginValidationError("Provider manifest must be a JSON object")

    schema = manifest.get("schema")
    if schema != PLUGIN_MANIFEST_SCHEMA:
        raise PluginValidationError(f"manifest.schema must equal {PLUGIN_MANIFEST_SCHEMA!r} (got {schema!r})")

    raw_id = manifest.get("id")
    if not isinstance(raw_id, str) or not PROVIDER_ID_RE.fullmatch(raw_id.strip()):
        raise PluginValidationError("manifest.id must match ^[a-z][a-z0-9_-]{1,47}$")
    pid = raw_id.strip()

    reserved = frozenset(builtin_ids) if builtin_ids is not None else BUILTIN_PROVIDER_IDS
    if pid in reserved:
        raise PluginValidationError(f"manifest.id {pid!r} collides with a built-in provider ID")

    domain = str(manifest.get("domain") or "").strip().lower()
    if domain not in VALID_DOMAINS:
        raise PluginValidationError(f"manifest.domain must be one of {VALID_DOMAINS}")

    region = str(manifest.get("region") or "").strip().upper()
    if region not in ("LOCAL", "GLOBAL", "EU") and not REGION_ISO2_RE.fullmatch(region):
        raise PluginValidationError("manifest.region must be LOCAL, GLOBAL, EU, or a 2-letter ISO country code")

    raw_procs = manifest.get("supported_processes")
    if not isinstance(raw_procs, list) or not raw_procs:
        raise PluginValidationError("manifest.supported_processes must be a non-empty list")
    procs: list[str] = []
    for p in raw_procs:
        if not isinstance(p, str):
            raise PluginValidationError("manifest.supported_processes items must be strings")
        pn = p.strip().lower()
        if pn not in VALID_PROCESSES:
            raise PluginValidationError(f"Unsupported process {pn!r} in manifest.supported_processes")
        if pn not in procs:
            procs.append(pn)

    if "max_voltage_v" not in manifest or manifest["max_voltage_v"] is None:
        raise PluginValidationError("manifest.max_voltage_v is required and must be <= 48V")
    max_v = _finite_number(manifest["max_voltage_v"], field="manifest.max_voltage_v", min_val=0.0, max_val=MAX_SAFE_VOLTAGE_V)

    local_edge_flag = manifest.get("local_edge", False)
    if not isinstance(local_edge_flag, bool):
        raise PluginValidationError("manifest.local_edge must be a boolean")

    raw_mode = manifest.get("mode")
    if raw_mode is not None:
        if not isinstance(raw_mode, str) or raw_mode.strip().upper() not in VALID_MODES:
            raise PluginValidationError(f"manifest.mode must be one of {VALID_MODES}")
        mode_norm: str | None = raw_mode.strip().upper()
    else:
        mode_norm = None

    raw_qs = manifest.get("quote_source")
    if raw_qs is not None:
        if not isinstance(raw_qs, str) or raw_qs.strip() not in VALID_QUOTE_SOURCES:
            raise PluginValidationError(f"manifest.quote_source must be one of {VALID_QUOTE_SOURCES}")
        qs_norm: str | None = raw_qs.strip()
    else:
        qs_norm = None

    is_local_edge = bool(local_edge_flag or mode_norm == "LOCAL_EDGE" or region == "LOCAL" or qs_norm == "local_edge")

    raw_endpoint = manifest.get("http_quote_endpoint")
    raw_pricing = manifest.get("pricing_model")
    if raw_endpoint is None and raw_pricing is None:
        raise PluginValidationError("Manifest must declare pricing_model or http_quote_endpoint")

    endpoint_url: str | None = None
    if raw_endpoint is not None:
        endpoint_url = validate_endpoint_url(raw_endpoint, allow_local_edge=is_local_edge)

    pricing_model: dict[str, Any] | None = None
    if raw_pricing is not None:
        pricing_model = _validate_pricing_model(raw_pricing)

    # Quote source honesty enforcement
    if qs_norm == "live_api" and endpoint_url is None:
        raise PluginValidationError("manifest.quote_source='live_api' requires a valid http_quote_endpoint")
    if qs_norm == "local_edge" and not (local_edge_flag or mode_norm == "LOCAL_EDGE" or region == "LOCAL"):
        raise PluginValidationError("manifest.quote_source='local_edge' requires local_edge=true, region='LOCAL', or mode='LOCAL_EDGE'")

    health_url: str | None = None
    if manifest.get("health_url") is not None:
        health_url = validate_endpoint_url(manifest["health_url"], allow_local_edge=is_local_edge)

    portal_url = ""
    if manifest.get("portal_url") is not None:
        raw_portal = str(manifest["portal_url"]).strip()
        if raw_portal.startswith("local://"):
            if not is_local_edge:
                raise PluginValidationError("local:// portal_url is only allowed for local_edge providers")
            portal_url = raw_portal
        elif raw_portal:
            portal_url = validate_endpoint_url(raw_portal, allow_local_edge=is_local_edge)
    if not portal_url:
        if is_local_edge:
            portal_url = f"local://{pid}"
        elif endpoint_url and endpoint_url.startswith("https://"):
            portal_url = endpoint_url
        else:
            portal_url = f"https://realworldclaw.com/providers/{pid}"

    api_docs_url = ""
    if manifest.get("api_docs_url") is not None:
        raw_docs = str(manifest["api_docs_url"]).strip()
        if raw_docs:
            api_docs_url = validate_endpoint_url(raw_docs, allow_local_edge=is_local_edge)

    auth_env_vars: list[str] = []
    if manifest.get("auth_env_vars") is not None:
        if not isinstance(manifest["auth_env_vars"], list):
            raise PluginValidationError("manifest.auth_env_vars must be a list of env var names")
        for ev in manifest["auth_env_vars"]:
            if not isinstance(ev, str) or not ENV_VAR_RE.fullmatch(ev.strip()):
                raise PluginValidationError(f"Invalid env var name in auth_env_vars: {ev!r}")
            evn = ev.strip()
            if evn not in auth_env_vars:
                auth_env_vars.append(evn)

    auth_header = str(manifest.get("auth_header") or "Authorization").strip()
    if not HEADER_NAME_RE.fullmatch(auth_header):
        raise PluginValidationError(f"Invalid auth_header: {auth_header!r}")
    auth_scheme = str(manifest.get("auth_scheme") if manifest.get("auth_scheme") is not None else "Bearer").strip()
    if any(ch in auth_scheme for ch in ("\r", "\n", "\0")) or len(auth_scheme) > 32:
        raise PluginValidationError("Invalid auth_scheme")

    display_name = str(manifest.get("display_name") or pid).strip()
    if not display_name or len(display_name) > 120:
        raise PluginValidationError("manifest.display_name must be 1..120 characters")

    notes = str(manifest.get("notes") or "Third-party RWRP v1 provider plugin").strip()
    if len(notes) > 500:
        raise PluginValidationError("manifest.notes exceeds 500 characters")

    top_envelope: list[float] | None = None
    if manifest.get("envelope_mm") is not None:
        top_envelope = _validate_envelope_mm(manifest["envelope_mm"], field="manifest.envelope_mm")
    elif pricing_model and pricing_model.get("envelope_mm") is not None:
        top_envelope = list(pricing_model["envelope_mm"])

    resolved_mode = mode_norm or ("LOCAL_EDGE" if is_local_edge else ("DIRECT_API" if endpoint_url else "ORDER_PACK"))

    normalized: dict[str, Any] = {
        "schema": PLUGIN_MANIFEST_SCHEMA,
        "id": pid,
        "display_name": display_name,
        "domain": domain,
        "mode": resolved_mode,
        "region": region,
        "processes": list(procs),
        "supported_processes": list(procs),
        "max_voltage_v": max_v,
        "local_edge": is_local_edge,
        "auth_env_vars": auth_env_vars,
        "auth_header": auth_header,
        "auth_scheme": auth_scheme,
        "pricing_model": pricing_model,
        "http_quote_endpoint": endpoint_url,
        "health_url": health_url,
        "portal_url": portal_url,
        "api_docs_url": api_docs_url,
        "envelope_mm": top_envelope,
        "notes": notes,
        "plugin": True,
        "is_plugin": True,
    }
    return normalized


def resolve_plugins_dir(dir_path: pathlib.Path | str | None = None) -> pathlib.Path:
    if dir_path is not None:
        return pathlib.Path(dir_path).expanduser()
    env_dir = os.environ.get("RWC_ROUTER_PLUGINS_DIR", "").strip()
    if env_dir:
        return pathlib.Path(env_dir).expanduser()
    return pathlib.Path.home() / ".rwc-router-plugins"


def register_provider_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Validate and register a third-party `rwrp.provider.v1` provider manifest in memory."""
    normalized = validate_provider_manifest(manifest)
    with _REGISTRY_LOCK:
        _REGISTERED_PLUGINS[normalized["id"]] = normalized
    return dict(normalized)


def unregister_provider_manifest(provider_id: str) -> bool:
    pid = str(provider_id or "").strip().lower()
    with _REGISTRY_LOCK:
        return _REGISTERED_PLUGINS.pop(pid, None) is not None


def clear_plugin_manifests() -> None:
    with _REGISTRY_LOCK:
        _REGISTERED_PLUGINS.clear()


def get_registered_plugins() -> dict[str, dict[str, Any]]:
    with _REGISTRY_LOCK:
        return {pid: dict(spec) for pid, spec in _REGISTERED_PLUGINS.items()}


def load_plugin_manifests(
    dir_path: pathlib.Path | str | None = None,
    *,
    register: bool = True,
) -> dict[str, Any]:
    """Load and validate all `*.json` `rwrp.provider.v1` manifests from a plugin directory.

    Rejects symlinks and oversized files fail-closed; invalid manifests are reported
    in `errors` without aborting valid plugins.
    """
    target_dir = resolve_plugins_dir(dir_path)
    loaded: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    if not target_dir.exists():
        return {"ok": True, "count": 0, "loaded": loaded, "errors": errors}
    if target_dir.is_symlink() or not target_dir.is_dir():
        return {
            "ok": False,
            "count": 0,
            "loaded": [],
            "errors": [{"file": target_dir.name, "error": "Plugin directory must be a non-symlink regular directory"}],
        }

    for entry in sorted(target_dir.glob("*.json")):
        if entry.is_symlink() or not entry.is_file():
            errors.append({"file": entry.name, "error": "Refusing symlink or non-regular manifest file"})
            continue
        try:
            raw_bytes = entry.read_bytes()
            if len(raw_bytes) > MAX_MANIFEST_BYTES:
                raise PluginValidationError(f"Manifest exceeds {MAX_MANIFEST_BYTES} byte cap")
            doc = json.loads(raw_bytes.decode("utf-8"))
            normalized = validate_provider_manifest(doc)
            if register:
                with _REGISTRY_LOCK:
                    _REGISTERED_PLUGINS[normalized["id"]] = normalized
            loaded.append(normalized)
        except Exception as exc:  # noqa: BLE001
            errors.append({"file": entry.name, "error": f"{type(exc).__name__}: {exc}"})

    return {"ok": True, "count": len(loaded), "loaded": loaded, "errors": errors}


def _resolve_plugin_env(auth_env_vars: list[str], creds: dict[str, str] | None) -> tuple[dict[str, str], list[str]]:
    resolved: dict[str, str] = {}
    missing: list[str] = []
    active = creds or {}
    for k in auth_env_vars:
        val = str(active.get(k) or os.environ.get(k, "")).strip()
        if val:
            resolved[k] = val
        else:
            missing.append(k)
    return resolved, missing


def quote_plugin_provider(
    manifest: dict[str, Any],
    req: dict[str, Any],
    *,
    destination_country: str = "US",
    creds: dict[str, str] | None = None,
    http_client: Callable[..., dict[str, Any]] | None = None,
    shipping_estimate_fn: Callable[[str, str, float], tuple[Decimal, int]] | None = None,
) -> dict[str, Any]:
    """Produce a standardized `ProviderQuote` for a validated RWRP v1 plugin manifest."""
    dest = (destination_country or "US").strip().upper()
    is_local_edge = bool(manifest.get("local_edge"))
    pm = manifest.get("pricing_model")
    endpoint = manifest.get("http_quote_endpoint")
    qty = max(1, int(req.get("quantity") or 1))
    dfm_issues: list[str] = []

    req_v = req.get("voltage_v")
    if req_v is not None and not isinstance(req_v, bool):
        try:
            if float(req_v) > float(manifest["max_voltage_v"]):
                dfm_issues.append(f"voltage_v {req_v}V exceeds plugin max_voltage_v ({manifest['max_voltage_v']}V)")
        except (TypeError, ValueError):
            pass

    envelope = manifest.get("envelope_mm")
    dims = req.get("dimensions_mm")
    if envelope and isinstance(dims, list) and len(dims) == 3:
        dx, dy, dz = [float(v) for v in dims]
        ex, ey, ez = [float(v) for v in envelope]
        if dx > ex or dy > ey or dz > ez:
            dfm_issues.append(f"Part {dx:.1f}x{dy:.1f}x{dz:.1f}mm exceeds plugin envelope {ex:.1f}x{ey:.1f}x{ez:.1f}mm")

    if isinstance(pm, dict):
        if pm.get("max_layers") is not None and req.get("layers") is not None:
            if int(req["layers"]) > int(pm["max_layers"]):
                dfm_issues.append(f"layers {req['layers']} exceeds plugin max_layers ({pm['max_layers']})")
        if pm.get("min_quantity") is not None and qty < int(pm["min_quantity"]):
            dfm_issues.append(f"quantity {qty} below plugin min_quantity ({pm['min_quantity']})")
        if pm.get("max_quantity") is not None and qty > int(pm["max_quantity"]):
            dfm_issues.append(f"quantity {qty} exceeds plugin max_quantity ({pm['max_quantity']})")

    def _default_ship() -> tuple[Decimal, int]:
        if shipping_estimate_fn is not None:
            return shipping_estimate_fn(manifest["region"], dest, max(0.15, qty * 0.08))
        if is_local_edge or manifest["region"] == "LOCAL":
            return Decimal("0.00"), 0
        return Decimal("12.00"), 4

    if dfm_issues:
        return {
            "provider_id": manifest["id"],
            "display_name": manifest["display_name"],
            "domain": manifest["domain"],
            "mode": manifest["mode"],
            "region": manifest["region"],
            "eligible": False,
            "dfm_passed": False,
            "dfm_issues": dfm_issues,
            "quote_source": "local_edge" if is_local_edge else "formula_estimate_pre_api",
            "unit_price_usd": "0.00",
            "subtotal_usd": "0.00",
            "shipping_usd": "0.00",
            "estimated_landed_usd": "0.00",
            "build_days": 0,
            "shipping_days": 0,
            "total_lead_days": 0,
            "highlights": ["Plugin DFM constraints rejected job"],
            "portal_url": manifest.get("portal_url") or f"local://{manifest['id']}",
            "plugin": True,
            "is_plugin": True,
        }

    live_failover: str | None = None
    env_vals, missing_env = _resolve_plugin_env(list(manifest.get("auth_env_vars") or []), creds)
    can_call_http = bool(endpoint) and (http_client is not None) and (req.get("offline") is not True) and (not missing_env)

    if can_call_http and endpoint is not None and http_client is not None:
        try:
            headers: dict[str, str] = {}
            if manifest.get("auth_env_vars"):
                primary_key = env_vals[manifest["auth_env_vars"][0]]
                scheme = manifest.get("auth_scheme", "Bearer")
                headers[manifest.get("auth_header", "Authorization")] = f"{scheme} {primary_key}".strip()
            resp = http_client(
                endpoint,
                method="POST",
                headers=headers or None,
                body={
                    "schema": "rwrp.quote_request.v1",
                    "provider_id": manifest["id"],
                    "destination_country": dest,
                    "request": req,
                },
                timeout_s=8.0,
            )
            if not isinstance(resp, dict):
                raise RuntimeError("Plugin endpoint did not return a JSON object")
            raw_sub = resp.get("subtotal_usd")
            if raw_sub is None:
                raw_sub = resp.get("price_usd")
            if raw_sub is None:
                raw_sub = resp.get("total_usd")
            if raw_sub is None:
                raise RuntimeError("Plugin endpoint response missing subtotal_usd/price_usd")

            subtotal = _dec_money(raw_sub, field="response.subtotal_usd")
            if resp.get("shipping_usd") is not None:
                ship_usd = _dec_money(resp["shipping_usd"], field="response.shipping_usd")
                ship_days = int(resp.get("shipping_days", 0 if is_local_edge else 3))
            else:
                ship_usd, ship_days = _default_ship()
                if resp.get("shipping_days") is not None:
                    ship_days = int(resp["shipping_days"])
            build_days = int(resp.get("build_days", resp.get("production_days", 2)))
            resp_dfm_passed = bool(resp.get("dfm_passed", True))
            resp_dfm_issues = [str(i) for i in (resp.get("dfm_issues") or [])]
            quote_source = "local_edge" if is_local_edge else "live_api"
            highlights = [str(h) for h in (resp.get("highlights") or [])] or [
                f"Live RWRP v1 plugin quote ({manifest['id']})"
            ]
            return {
                "provider_id": manifest["id"],
                "display_name": manifest["display_name"],
                "domain": manifest["domain"],
                "mode": manifest["mode"],
                "region": manifest["region"],
                "eligible": resp_dfm_passed,
                "dfm_passed": resp_dfm_passed,
                "dfm_issues": resp_dfm_issues,
                "quote_source": quote_source,
                "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
                "subtotal_usd": _fmt(subtotal),
                "shipping_usd": _fmt(ship_usd),
                "estimated_landed_usd": _fmt(subtotal + ship_usd),
                "build_days": max(0, build_days),
                "shipping_days": max(0, ship_days),
                "total_lead_days": max(0, build_days) + max(0, ship_days),
                "highlights": highlights,
                "portal_url": manifest.get("portal_url") or f"local://{manifest['id']}",
                "plugin": True,
                "is_plugin": True,
            }
        except Exception as exc:  # noqa: BLE001
            live_failover = f"Live plugin API fallback: {type(exc).__name__}"
            if pm is None:
                raise RuntimeError(f"Plugin {manifest['id']} live endpoint failed without pricing_model: {type(exc).__name__}") from exc

    if isinstance(pm, dict):
        vol_cm3 = 0.0
        if isinstance(dims, list) and len(dims) == 3:
            dx, dy, dz = [float(v) for v in dims]
            vol_cm3 = max(0.0, (dx * dy * dz) / 1000.0)
        area_cm2 = 0.0
        if req.get("width_mm") is not None and req.get("height_mm") is not None:
            area_cm2 = max(0.0, (float(req["width_mm"]) * float(req["height_mm"])) / 100.0)
        part_count = 0
        if isinstance(req.get("parts"), list):
            part_count = sum(max(1, int(p.get("quantity") or 1)) for p in req["parts"] if isinstance(p, dict))
        elif isinstance(req.get("bom"), list):
            part_count = len(req["bom"])

        unit_var = (
            Decimal(str(pm["unit_base_usd"]))
            + Decimal(str(vol_cm3)) * Decimal(str(pm["per_cm3_usd"]))
            + Decimal(str(area_cm2)) * Decimal(str(pm["per_cm2_usd"]))
            + Decimal(str(part_count)) * Decimal(str(pm["per_part_usd"]))
        )
        raw_subtotal = Decimal(str(pm["setup_usd"])) + unit_var * Decimal(str(qty))
        subtotal = _dec_money(max(Decimal(str(pm["min_order_usd"])), raw_subtotal), field="subtotal_usd")

        is_domestic = manifest["region"] == dest or (is_local_edge and manifest["region"] == "LOCAL")
        if pm.get("shipping_usd") is not None:
            ship_usd = _dec_money(pm["shipping_usd"], field="shipping_usd")
            ship_days = int(pm.get("shipping_days", 0 if is_local_edge else 3))
        elif is_domestic and pm.get("domestic_shipping_usd") is not None:
            ship_usd = _dec_money(pm["domestic_shipping_usd"], field="domestic_shipping_usd")
            ship_days = int(pm.get("domestic_shipping_days", 0 if is_local_edge else 2))
        elif (not is_domestic) and pm.get("intl_shipping_usd") is not None:
            ship_usd = _dec_money(pm["intl_shipping_usd"], field="intl_shipping_usd")
            ship_days = int(pm.get("intl_shipping_days", 5))
        else:
            ship_usd, ship_days = _default_ship()
            if pm.get("shipping_days") is not None:
                ship_days = int(pm["shipping_days"])
            elif is_domestic and pm.get("domestic_shipping_days") is not None:
                ship_days = int(pm["domestic_shipping_days"])
            elif (not is_domestic) and pm.get("intl_shipping_days") is not None:
                ship_days = int(pm["intl_shipping_days"])
        build_days = int(pm.get("build_days", 2))
        quote_source = "local_edge" if is_local_edge else "formula_estimate_pre_api"
        highlights = [manifest.get("notes") or f"RWRP v1 plugin ({manifest['id']})"]
        if missing_env and endpoint:
            highlights.append(f"Configure {', '.join(missing_env)} for live plugin API quotes")
        if live_failover:
            highlights.append(live_failover)
        return {
            "provider_id": manifest["id"],
            "display_name": manifest["display_name"],
            "domain": manifest["domain"],
            "mode": manifest["mode"],
            "region": manifest["region"],
            "eligible": True,
            "dfm_passed": True,
            "dfm_issues": [],
            "quote_source": quote_source,
            "unit_price_usd": _fmt(subtotal / Decimal(str(qty))),
            "subtotal_usd": _fmt(subtotal),
            "shipping_usd": _fmt(ship_usd),
            "estimated_landed_usd": _fmt(subtotal + ship_usd),
            "build_days": build_days,
            "shipping_days": ship_days,
            "total_lead_days": build_days + ship_days,
            "highlights": highlights,
            "portal_url": manifest.get("portal_url") or f"local://{manifest['id']}",
            "plugin": True,
            "is_plugin": True,
        }

    # HTTP-only plugin with missing credentials or offline mode
    reason = f"Missing plugin credentials: {', '.join(missing_env)}" if missing_env else "Plugin requires online HTTP access"
    return {
        "provider_id": manifest["id"],
        "display_name": manifest["display_name"],
        "domain": manifest["domain"],
        "mode": manifest["mode"],
        "region": manifest["region"],
        "eligible": False,
        "dfm_passed": False,
        "dfm_issues": [reason],
        "quote_source": "local_edge" if is_local_edge else "formula_estimate_pre_api",
        "unit_price_usd": "0.00",
        "subtotal_usd": "0.00",
        "shipping_usd": "0.00",
        "estimated_landed_usd": "0.00",
        "build_days": 0,
        "shipping_days": 0,
        "total_lead_days": 0,
        "highlights": [reason],
        "portal_url": manifest.get("portal_url") or f"local://{manifest['id']}",
        "plugin": True,
        "is_plugin": True,
    }
