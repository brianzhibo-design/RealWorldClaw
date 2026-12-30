#!/usr/bin/env python3
"""Secure BYOK credential store for RealWorld Router (`chmod 0600 ~/.rwc-router.env`, never echoes secrets)."""
from __future__ import annotations

import os
import pathlib
import secrets
from typing import Any

ROUTER_CREDENTIAL_SPECS: dict[str, dict[str, Any]] = {
    "mouser": {
        "env_vars": ["MOUSER_API_KEY"],
        "auth_type": "api_key_query",
        "free_self_serve": True,
        "signup_url": "https://www.mouser.com/api-hub/",
    },
    "digikey": {
        "env_vars": ["DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET"],
        "auth_type": "oauth2_client_credentials",
        "free_self_serve": True,
        "signup_url": "https://developer.digikey.com/",
    },
    "nexar_octopart": {
        "env_vars": ["NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET"],
        "auth_type": "oauth2_graphql",
        "free_self_serve": True,
        "signup_url": "https://nexar.com/api",
    },
    "lcsc": {
        "env_vars": ["LCSC_APP_KEY", "LCSC_APP_SECRET"],
        "auth_type": "hmac_signed_rest",
        "free_self_serve": False,
        "signup_url": "https://www.lcsc.com/",
    },
    "pcbway": {
        "env_vars": ["PCBWAY_API_KEY"],
        "auth_type": "partner_api_key",
        "free_self_serve": False,
        "signup_url": "https://www.pcbway.com/api.html",
    },
    "macrofab": {
        "env_vars": ["MACROFAB_API_KEY"],
        "auth_type": "bearer_api_key",
        "free_self_serve": True,
        "signup_url": "https://platform.macrofab.com/",
    },
    "craftcloud": {
        "env_vars": ["CRAFTCLOUD_API_KEY"],
        "auth_type": "bearer_api_key",
        "free_self_serve": False,
        "signup_url": "https://craftcloud3d.com/",
    },
    "xometry": {
        "env_vars": ["XOMETRY_API_KEY"],
        "auth_type": "partner_bearer_token",
        "free_self_serve": False,
        "signup_url": "https://api.developer.xometry.com/",
    },
}

ALLOWED_ENV_KEYS: frozenset[str] = frozenset(
    k for spec in ROUTER_CREDENTIAL_SPECS.values() for k in spec["env_vars"]
)


def resolve_router_env_path(override: pathlib.Path | str | None = None) -> pathlib.Path:
    if override:
        return pathlib.Path(override).expanduser()
    env_override = os.environ.get("RWC_ROUTER_ENV_PATH", "").strip()
    if env_override:
        return pathlib.Path(env_override).expanduser()
    return pathlib.Path.home() / ".rwc-router.env"


def _read_single_env_file(path: pathlib.Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        if not path.exists() or path.is_symlink() or not path.is_file():
            return out
        for line in path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k in ALLOWED_ENV_KEYS and v:
                out[k] = v
    except OSError:
        return {}
    return out


def load_router_credentials(
    *,
    router_env_path: pathlib.Path | str | None = None,
    fab_env_path: pathlib.Path | str | None = None,
) -> dict[str, str]:
    """Load credentials with precedence: process env > ~/.rwc-router.env > ~/.rwc-fab.env."""
    merged: dict[str, str] = {}
    legacy_path = (
        pathlib.Path(fab_env_path).expanduser()
        if fab_env_path
        else pathlib.Path(os.environ.get("RWC_FAB_ENV_PATH", "") or (pathlib.Path.home() / ".rwc-fab.env")).expanduser()
    )
    merged.update(_read_single_env_file(legacy_path))
    merged.update(_read_single_env_file(resolve_router_env_path(router_env_path)))
    for k in ALLOWED_ENV_KEYS:
        val = os.environ.get(k, "").strip()
        if val:
            merged[k] = val
    return merged


def save_router_credentials(
    updates: dict[str, str | None],
    *,
    router_env_path: pathlib.Path | str | None = None,
) -> dict[str, Any]:
    """Atomically write allowlisted keys to chmod 0600 ~/.rwc-router.env (never echoes secrets)."""
    target = resolve_router_env_path(router_env_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.is_symlink():
        raise ValueError("Refusing to write credentials through a symlink")

    current = _read_single_env_file(target)
    for k, v in updates.items():
        key = str(k).strip().upper()
        if key not in ALLOWED_ENV_KEYS:
            raise ValueError(f"Unsupported credential key: {key!r}")
        if v is None or str(v).strip() == "":
            current.pop(key, None)
        else:
            val = str(v).strip()
            if any(ch in val for ch in ("\r", "\n", "\0")) or len(val) > 512:
                raise ValueError(f"Invalid value for {key}")
            current[key] = val

    lines = ["# RealWorld Router BYOK credentials (mode 0600 — never commit)"]
    for k in sorted(current.keys()):
        lines.append(f"{k}={current[k]}")
    raw = ("\n".join(lines) + "\n").encode("utf-8")

    tmp = target.parent / f".{target.name}.{secrets.token_hex(4)}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, raw)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, target)
    os.chmod(target, 0o600)
    return get_credentials_status(router_env_path=target)


def clear_router_credentials(*, router_env_path: pathlib.Path | str | None = None) -> dict[str, Any]:
    return save_router_credentials({k: None for k in ALLOWED_ENV_KEYS}, router_env_path=router_env_path)


def get_credentials_status(
    *,
    router_env_path: pathlib.Path | str | None = None,
    fab_env_path: pathlib.Path | str | None = None,
) -> dict[str, Any]:
    """Return boolean readiness per provider (zero secret exposure)."""
    creds = load_router_credentials(router_env_path=router_env_path, fab_env_path=fab_env_path)
    providers: dict[str, dict[str, Any]] = {}
    live_count = 0
    for pid, spec in ROUTER_CREDENTIAL_SPECS.items():
        ready = all(bool(creds.get(k)) for k in spec["env_vars"])
        if ready:
            live_count += 1
        providers[pid] = {
            "configured": ready,
            "env_vars": list(spec["env_vars"]),
            "auth_type": spec["auth_type"],
            "free_self_serve": spec["free_self_serve"],
            "signup_url": spec["signup_url"],
        }
    return {
        "ok": True,
        "live_providers_configured": live_count,
        "total_api_providers": len(ROUTER_CREDENTIAL_SPECS),
        "providers": providers,
    }
