#!/usr/bin/env python3
"""Interactive official Bambu Lab Cloud login helper for RealWorldClaw (native MQTT).

Authenticates via Bambu Lab's official REST login API (`api.bambulab.cn` or
`api.bambulab.com`), handles email/2FA verification codes, lists bound printers,
and stores credentials strictly inside an owner-only (`chmod 600`) env file
(`~/.rwc-bambu-cloud.env`). Passwords and access tokens are NEVER echoed or
printed to stdout/stderr and never enter Git.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import printer_bridge as pbridge  # noqa: E402

DEFAULT_CLOUD_ENV = Path.home() / ".rwc-bambu-cloud.env"
USER_AGENT = "bambu_network_agent/01.09.05.01"


def _api_request(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    token: str | None = None,
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}{path}"
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "X-BBL-Client-Name": "OrcaSlicer",
        "X-BBL-Client-Type": "slicer",
        "X-BBL-Client-Version": "01.09.05.51",
    }
    data: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s, context=ctx) as resp:
            raw = resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        err_raw = exc.read(65536).decode("utf-8", errors="replace")
        try:
            err_doc = json.loads(err_raw)
        except json.JSONDecodeError:
            err_doc = {"message": err_raw[:200]}
        raise RuntimeError(f"Bambu Cloud HTTP {exc.code} on {path}: {err_doc.get('message') or err_doc.get('error') or exc.reason}") from exc


def _extract_uid_from_jwt(token: str) -> str:
    parts = token.split(".")
    if len(parts) < 2:
        return ""
    seg = parts[1]
    pad = "=" * ((4 - len(seg) % 4) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode((seg + pad).encode("ascii")).decode("utf-8"))
    except Exception:
        return ""
    if not isinstance(payload, dict):
        return ""
    for key in ("uid", "username", "user_id", "sub"):
        val = str(payload.get(key) or "").strip()
        if val.startswith("u_") and val[2:].isdigit():
            return val[2:]
        if val.isdigit():
            return val
    return ""


def _resolve_uid(api_base: str, access_token: str) -> str:
    for endpoint in (
        "/v1/design-user-service/my/preference",
        "/v1/user-service/my/profile",
    ):
        try:
            doc = _api_request(api_base, endpoint, token=access_token)
        except RuntimeError:
            continue
        if isinstance(doc, dict):
            for key in ("uid", "uidStr", "id"):
                val = str(doc.get(key) or "").strip()
                if val:
                    return val
    return _extract_uid_from_jwt(access_token)


def write_secure_env(env_path: Path, values: dict[str, str]) -> None:
    if env_path.is_symlink():
        raise RuntimeError(f"Refusing to overwrite symlink: {env_path}")
    lines = [
        "# RealWorldClaw Bambu Lab Cloud native MQTT credentials (chmod 600, never commit)",
    ]
    for k, v in values.items():
        clean_v = str(v).replace("\n", "").replace("\r", "")
        lines.append(f"{k}={clean_v}")
    content = ("\n".join(lines) + "\n").encode("utf-8")
    tmp = env_path.with_name(f".{env_path.name}.tmp.{os.getpid()}")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, content)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(str(tmp), 0o600)
    os.replace(str(tmp), str(env_path))
    os.chmod(str(env_path), 0o600)


def interactive_login(region: str, env_path: Path) -> int:
    reg = region.strip().lower()
    if reg not in pbridge.BAMBU_CLOUD_REGIONS:
        print(f"Unsupported region {region!r}; use 'cn' or 'us'.", file=sys.stderr)
        return 2
    mqtt_host, api_base = pbridge.BAMBU_CLOUD_REGIONS[reg]

    print("=== RealWorldClaw Native Bambu Lab Cloud Login ===")
    print(f"Region : {reg.upper()}  ({api_base} -> mqtts://{mqtt_host}:8883)")
    print(f"Output : {env_path} (chmod 600, credentials never printed)")
    print("")

    account = input("Bambu Lab Account (email or phone): ").strip()
    if not account:
        print("Cancelled: empty account.", file=sys.stderr)
        return 1
    password = getpass.getpass("Password (hidden): ")
    if not password:
        print("Cancelled: empty password.", file=sys.stderr)
        return 1

    resp = _api_request(
        api_base,
        "/v1/user-service/user/login",
        method="POST",
        body={"account": account, "password": password, "apiError": ""},
    )

    access_token = str(resp.get("accessToken") or "").strip()
    login_type = str(resp.get("loginType") or "").strip()

    if not access_token:
        if login_type == "verifyCode":
            print("Email/SMS verification required. Requesting verification code...")
            try:
                _api_request(
                    api_base,
                    "/v1/user-service/user/sendemail/code",
                    method="POST",
                    body={"email": account, "type": "codeLogin"},
                )
            except RuntimeError:
                # Some accounts trigger code automatically on initial /login
                pass
            code = input("Enter 6-digit verification code: ").strip()
            resp2 = _api_request(
                api_base,
                "/v1/user-service/user/login",
                method="POST",
                body={"account": account, "code": code},
            )
            access_token = str(resp2.get("accessToken") or "").strip()
        elif login_type == "tfa" and resp.get("tfaKey"):
            tfa_code = input("Enter 2FA authenticator code: ").strip()
            resp2 = _api_request(
                api_base,
                "/v1/user-service/user/login",
                method="POST",
                body={"tfaKey": resp["tfaKey"], "tfaCode": tfa_code},
            )
            access_token = str(resp2.get("accessToken") or "").strip()

    if not access_token:
        print("Login did not return an accessToken. Check credentials or 2FA code.", file=sys.stderr)
        return 1

    uid = _resolve_uid(api_base, access_token)
    if not uid:
        uid = input("Authenticated! Enter your numeric Bambu UID (e.g. from user_<UID>): ").strip()
    if not uid:
        print("Authenticated, but unable to determine numeric Bambu UID.", file=sys.stderr)
        return 1

    bind = _api_request(api_base, "/v1/iot-service/api/user/bind", token=access_token)
    devices = bind.get("devices") if isinstance(bind, dict) and isinstance(bind.get("devices"), list) else (bind if isinstance(bind, list) else [])
    if not devices:
        print("Authenticated, but no bound printers returned by /v1/iot-service/api/user/bind.", file=sys.stderr)
        return 1

    print("\nBound printers:")
    for idx, dev in enumerate(devices):
        name = str(dev.get("name") or "Unnamed")
        model = str(dev.get("dev_model_name") or dev.get("dev_product_name") or "Bambu")
        online = dev.get("online")
        print(f"  [{idx}] {name} ({model}) online={online}")

    chosen = devices[0]
    if len(devices) > 1:
        sel = input(f"Select printer index [0..{len(devices) - 1}] (default 0): ").strip()
        if sel.isdigit() and 0 <= int(sel) < len(devices):
            chosen = devices[int(sel)]

    serial = str(chosen.get("dev_id") or "").strip()
    printer_name = str(chosen.get("name") or "Bambu Printer").strip()
    if not serial:
        print("Selected printer missing dev_id.", file=sys.stderr)
        return 1

    write_secure_env(
        env_path,
        {
            "RWC_BAMBU_REGION": reg,
            "RWC_BAMBU_CLOUD_UID": uid,
            "RWC_BAMBU_CLOUD_TOKEN": access_token,
            "RWC_BAMBU_SERIAL": serial,
            "RWC_BAMBU_PRINTER_NAME": printer_name,
        },
    )
    print(f"\nSaved secure credentials to {env_path} (mode 0600).")
    print("Running live CA-verified TLS MQTT read-only telemetry check...")

    backend = pbridge.BambuCloudBackend(
        region=reg,
        uid=uid,
        serial=serial,
        live=True,
        env_file=env_path,
    )
    st = backend.status()
    safe_summary = {
        "ok": st.get("live_transport_status") == "live_connected",
        "backend": st.get("backend"),
        "region": st.get("region"),
        "printer_name": printer_name,
        "gcode_state": st.get("gcode_state"),
        "nozzle_temp_c": st.get("nozzle_temp_c"),
        "bed_temp_c": st.get("bed_temp_c"),
        "chamber_temp_c": st.get("chamber_temp_c"),
        "chamber_light_mode": st.get("chamber_light_mode"),
        "mc_percent": st.get("mc_percent"),
        "hms_count": st.get("hms_count"),
        "ams_slots_count": len(st.get("ams_slots") or []),
    }
    print(json.dumps(safe_summary, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Official Bambu Lab Cloud native MQTT login helper (chmod 600).")
    ap.add_argument("--region", choices=("cn", "us", "global"), default="cn", help="Bambu Cloud region (cn or us).")
    ap.add_argument("--env-file", type=Path, default=DEFAULT_CLOUD_ENV, help="Output chmod 600 env file path.")
    args = ap.parse_args(argv)
    try:
        return interactive_login(args.region, args.env_file.expanduser())
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
