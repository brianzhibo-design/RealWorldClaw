#!/usr/bin/env python3
"""Open-Source Local 3D Printer Fleet Registration for RealWorld Router (RWRP v1).

Converts open Klipper/Moonraker, OctoPrint, and PrusaLink printers into validated
`rwrp.provider.v1` `LOCAL_EDGE` provider manifests (`quote_source: "local_edge"`,
zero cloud markup) and registers them into `RealWorld Router` (`plugin_registry.py`)
so `route_job` and `plan_assembly` can route FDM parts onto ANY open-source printer.
"""

from __future__ import annotations

import math
import pathlib
import re
import sys
import urllib.parse
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Sequence

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
ORGAN_LOOP_DIR = HERE.parent / "organ-loop"
for _p in (HERE, ORGAN_LOOP_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from open_printer_adapters import (  # noqa: E402
    HARD_MAX_VOLTAGE_V,
    normalize_protocol,
    validate_printer_url,
)
from plugin_registry import (  # noqa: E402
    BUILTIN_PROVIDER_IDS,
    PLUGIN_MANIFEST_SCHEMA,
    PluginValidationError,
    register_provider_manifest,
    unregister_provider_manifest,
    validate_endpoint_url,
    validate_provider_manifest,
)

MONEY_Q = Decimal("0.01")

PROTOCOL_DISPLAY_LABELS: dict[str, str] = {
    "moonraker": "Klipper/Moonraker",
    "octoprint": "OctoPrint",
    "prusalink": "PrusaLink",
}

PROTOCOL_HEALTH_PATHS: dict[str, str] = {
    "moonraker": "/printer/info",
    "octoprint": "/api/version",
    "prusalink": "/api/v1/status",
}

DEFAULT_LOCAL_FILAMENT_USD_PER_CM3 = 0.0045
DEFAULT_PRINTER_VOLTAGE_V = 24.0


def _slugify_provider_id(name: str, protocol: str) -> str:
    raw = re.sub(r"[^a-z0-9_-]+", "_", name.strip().lower()).strip("_-")
    if not raw or not raw[0].isalpha():
        raw = f"{protocol}_{raw}" if raw else f"{protocol}_local_printer"
    if len(raw) < 2:
        raw = f"{protocol}_{raw}"
    slug = raw[:48].rstrip("_-")
    if slug in BUILTIN_PROVIDER_IDS:
        slug = f"open_{slug}"[:48]
    return slug


def _validate_materials(materials: Sequence[str]) -> list[str]:
    if isinstance(materials, (str, bytes)) or not isinstance(materials, Sequence) or not materials:
        raise PluginValidationError("materials must be a non-empty sequence of filament material names")
    out: list[str] = []
    for item in materials:
        if not isinstance(item, str) or not item.strip():
            raise PluginValidationError("materials entries must be non-empty strings")
        norm = item.strip().upper()
        if len(norm) > 24:
            raise PluginValidationError(f"Material name too long: {norm!r}")
        if norm not in out:
            out.append(norm)
    return out


def _validate_build_volume(build_volume_mm: Sequence[float]) -> list[float]:
    if isinstance(build_volume_mm, (str, bytes)) or not isinstance(build_volume_mm, Sequence) or len(build_volume_mm) != 3:
        raise PluginValidationError("build_volume_mm must be [x_mm, y_mm, z_mm]")
    dims: list[float] = []
    for idx, val in enumerate(build_volume_mm):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise PluginValidationError(f"build_volume_mm[{idx}] must be a finite positive number")
        fval = float(val)
        if not math.isfinite(fval) or fval < 1.0 or fval > 5000.0:
            raise PluginValidationError(f"build_volume_mm[{idx}] must be within [1.0, 5000.0] mm")
        dims.append(round(fval, 2))
    return dims


def _sanitize_endpoint_label(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def build_local_printer_manifest(
    name: str,
    protocol: str,
    build_volume_mm: Sequence[float],
    materials: Sequence[str],
    url: str,
    estimated_kwh_usd: float = 0.04,
    *,
    provider_id: str | None = None,
    allow_lan: bool = True,
    allow_remote_https: bool = False,
    filament_usd_per_cm3: float = DEFAULT_LOCAL_FILAMENT_USD_PER_CM3,
    build_days: int = 1,
    max_voltage_v: float = DEFAULT_PRINTER_VOLTAGE_V,
    auth_env_vars: Sequence[str] | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Build and validate an `rwrp.provider.v1` `LOCAL_EDGE` ProviderManifest for an open 3D printer.

    Enforces fail-closed URL/SSRF safety (`file://`, cloud metadata IPs, credentials-in-URL,
    and plaintext public HTTP are always rejected), 48V safety ceiling, and zero cloud markup.
    """
    if not isinstance(name, str) or not name.strip():
        raise PluginValidationError("Printer name must be a non-empty string")
    clean_name = name.strip()

    try:
        canon_protocol = normalize_protocol(protocol)
    except ValueError as exc:
        raise PluginValidationError(str(exc)) from exc

    try:
        safe_url = validate_printer_url(
            url,
            allow_lan=allow_lan,
            allow_remote_https=allow_remote_https,
        ).rstrip("/")
    except ValueError as exc:
        raise PluginValidationError(str(exc)) from exc

    dims = _validate_build_volume(build_volume_mm)
    mat_list = _validate_materials(materials)

    if isinstance(estimated_kwh_usd, bool) or not isinstance(estimated_kwh_usd, (int, float)):
        raise PluginValidationError("estimated_kwh_usd must be a non-negative finite number")
    kwh_f = float(estimated_kwh_usd)
    if not math.isfinite(kwh_f) or kwh_f < 0.0 or kwh_f > 50.0:
        raise PluginValidationError("estimated_kwh_usd must be within [0.0, 50.0]")
    kwh_dec = Decimal(str(kwh_f)).quantize(MONEY_Q, rounding=ROUND_HALF_UP)

    if isinstance(filament_usd_per_cm3, bool) or not isinstance(filament_usd_per_cm3, (int, float)):
        raise PluginValidationError("filament_usd_per_cm3 must be a non-negative finite number")
    fil_f = float(filament_usd_per_cm3)
    if not math.isfinite(fil_f) or fil_f < 0.0 or fil_f > 5.0:
        raise PluginValidationError("filament_usd_per_cm3 must be within [0.0, 5.0]")

    if isinstance(max_voltage_v, bool) or not isinstance(max_voltage_v, (int, float)):
        raise PluginValidationError("max_voltage_v must be a finite number <= 48V")
    mv_f = float(max_voltage_v)
    if not math.isfinite(mv_f) or mv_f <= 0.0 or mv_f > HARD_MAX_VOLTAGE_V:
        raise PluginValidationError(f"max_voltage_v must be within (0, {HARD_MAX_VOLTAGE_V}] V")

    pid = provider_id.strip().lower() if isinstance(provider_id, str) and provider_id.strip() else _slugify_provider_id(clean_name, canon_protocol)
    proto_label = PROTOCOL_DISPLAY_LABELS[canon_protocol]
    display_name = f"{clean_name} ({proto_label})"[:120]

    # Attach read-only health_url when endpoint also satisfies plugin_registry's loopback/HTTPS rule
    health_url: str | None = None
    candidate_health = f"{safe_url}{PROTOCOL_HEALTH_PATHS[canon_protocol]}"
    try:
        health_url = validate_endpoint_url(candidate_health, allow_local_edge=True)
    except PluginValidationError:
        health_url = None

    default_notes = (
        f"Local open-source {proto_label} FDM printer ({dims[0]:.0f}x{dims[1]:.0f}x{dims[2]:.0f}mm, "
        f"materials: {', '.join(mat_list)}, zero cloud markup, ~${kwh_dec:.2f}/print electricity, "
        f"endpoint: {_sanitize_endpoint_label(safe_url)})"
    )
    final_notes = (notes.strip() if isinstance(notes, str) and notes.strip() else default_notes)[:500]

    manifest: dict[str, Any] = {
        "schema": PLUGIN_MANIFEST_SCHEMA,
        "id": pid,
        "display_name": display_name,
        "domain": "mech_3dp_cnc",
        "mode": "LOCAL_EDGE",
        "region": "LOCAL",
        "local_edge": True,
        "quote_source": "local_edge",
        "supported_processes": ["3dp_fdm"],
        "max_voltage_v": mv_f,
        "envelope_mm": dims,
        "pricing_model": {
            "currency": "USD",
            "setup_fee_usd": "0.00",
            "unit_base_usd": f"{kwh_dec:.2f}",
            "per_cm3_usd": fil_f,
            "min_order_usd": "0.00",
            "build_days": build_days,
            "shipping_usd": "0.00",
            "shipping_days": 0,
            "envelope_mm": dims,
        },
        "portal_url": f"local://{pid}",
        "auth_env_vars": list(auth_env_vars) if auth_env_vars else [],
        "notes": final_notes,
    }
    if health_url is not None:
        manifest["health_url"] = health_url

    normalized = validate_provider_manifest(manifest)
    # Preserve explicit local_edge quote_source tag and open-printer metadata on the returned manifest
    normalized["quote_source"] = "local_edge"
    normalized["open_printer"] = {
        "protocol": canon_protocol,
        "url": safe_url,
        "materials": mat_list,
        "build_volume_mm": dims,
        "estimated_kwh_usd": float(kwh_dec),
        "zero_cloud_markup": True,
    }
    return normalized


def register_open_printer_fleet(
    printers: Iterable[dict[str, Any]],
    *,
    router: Any | None = None,
) -> dict[str, Any]:
    """Build and register a fleet of open-source 3D printers into RealWorld Router (`plugin_registry.py`).

    Each entry in `printers` may be either:
      - A printer spec dict with keys: `name`, `protocol`, `build_volume_mm`, `materials`, `url`,
        and optional `estimated_kwh_usd`, `provider_id`, `allow_lan`, `allow_remote_https`,
        `filament_usd_per_cm3`, `build_days`, `max_voltage_v`, `auth_env_vars`, `notes`.
      - An already constructed `rwrp.provider.v1` manifest dict.
    """
    registered: list[dict[str, Any]] = []
    for idx, entry in enumerate(printers):
        if not isinstance(entry, dict):
            raise PluginValidationError(f"printers[{idx}] must be a dict")
        if entry.get("schema") == PLUGIN_MANIFEST_SCHEMA:
            manifest = dict(entry)
            validate_provider_manifest(manifest)
            manifest.setdefault("quote_source", "local_edge")
        else:
            missing = [k for k in ("name", "protocol", "build_volume_mm", "materials", "url") if k not in entry]
            if missing:
                raise PluginValidationError(f"printers[{idx}] missing required fields: {', '.join(missing)}")
            manifest = build_local_printer_manifest(
                name=entry["name"],
                protocol=entry["protocol"],
                build_volume_mm=entry["build_volume_mm"],
                materials=entry["materials"],
                url=entry["url"],
                estimated_kwh_usd=entry.get("estimated_kwh_usd", 0.04),
                provider_id=entry.get("provider_id"),
                allow_lan=entry.get("allow_lan", True),
                allow_remote_https=entry.get("allow_remote_https", False),
                filament_usd_per_cm3=entry.get("filament_usd_per_cm3", DEFAULT_LOCAL_FILAMENT_USD_PER_CM3),
                build_days=entry.get("build_days", 1),
                max_voltage_v=entry.get("max_voltage_v", DEFAULT_PRINTER_VOLTAGE_V),
                auth_env_vars=entry.get("auth_env_vars"),
                notes=entry.get("notes"),
            )

        register_provider_manifest(manifest)
        if router is not None and hasattr(router, "register_plugin"):
            router.register_plugin(manifest)
        registered.append(manifest)

    return {
        "ok": True,
        "count": len(registered),
        "provider_ids": [m["id"] for m in registered],
        "manifests": registered,
    }


def unregister_open_printer_fleet(provider_ids: Iterable[str]) -> int:
    """Remove previously registered open printer manifests from the global plugin registry."""
    removed = 0
    for pid in provider_ids:
        if unregister_provider_manifest(pid):
            removed += 1
    return removed
