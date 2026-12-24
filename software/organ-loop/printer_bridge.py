#!/usr/bin/env python3
"""Safe Printer-MCP bridge (`rwc-print`) for RealWorldClaw physical-organ printing.

Pure Python stdlib core (zero mandatory third-party packages).
Supports:
  - MockPrinterBackend   : full offline state machine (preflight -> upload -> start -> progress -> complete)
  - MoonrakerBackend     : stdlib urllib HTTP client for Klipper/Moonraker LAN printers
  - OctoPrintBackend     : stdlib urllib REST client (X-Api-Key read strictly from RWC_OCTOPRINT_API_KEY env var)
  - BambuLanBackend      : local LAN FTPS/MQTT dry-run request builder (live TLS/MQTT requires optional paho-mqtt)
  - PrusaSlicerRunner    : local PrusaSlicer CLI slicing into auto-cleaned temp dir + 0-support verification
  - OrganPrinterMcpServer: stdio JSON-RPC 2.0 MCP server (`--mcp`)

UNBYPASSABLE SAFETY GATE:
  No backend may upload or start a print unless ALL of:
    1. explicit `--mode printer-armed`
    2. explicit `bed_cleared_confirmed is True` (never defaulted to True)
    3. filament mass <= 35.0 g, print time <= 60.0 min, bbox <= 220 x 220 x 200 mm
    4. temps within material ceiling (PLA <= 230/70 C, PETG <= 260/90 C)
    5. STL passes watertightness & 0.00 g / 0-block support check.

OFFLINE_SIMULATION_ONLY: Verified via MockPrinter, synthetic trial bundles
(SYNTHETIC_TRIAL_NOT_REAL_HARDWARE), and local PrusaSlicer CLI only —
zero physical prints or physical arm grasps have been run yet.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol, TextIO

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from schemas import (  # noqa: E402
    ALLOWED_MATERIALS,
    ALLOWED_PRINTER_MODES,
    HONESTY_NOTICE_OFFLINE,
    MATERIAL_PROFILES,
    SCHEMA_PRINT_JOB,
    PrinterSafetyGateError,
    SafetyGateVerdict,
    evaluate_print_safety_gate,
    inspect_stl_stdlib,
    redact_secrets,
    validate_print_job,
)

MAX_MCP_LINE_BYTES = 65536
PRUSASLICER_MAC_PATH = Path("/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer")


# ---------------------------------------------------------------------------
# PrusaSlicer CLI Runner (auto-cleaned temp directory)
# ---------------------------------------------------------------------------


def find_prusaslicer(explicit_bin: str | None = None) -> Path | None:
    """Auto-detect local PrusaSlicer CLI binary."""
    if explicit_bin:
        p = Path(explicit_bin)
        return p if p.is_file() else None
    for cand in ("prusa-slicer", "PrusaSlicer"):
        found = shutil.which(cand)
        if found:
            return Path(found)
    if PRUSASLICER_MAC_PATH.is_file():
        return PRUSASLICER_MAC_PATH
    return None


def parse_printing_time_min(raw: str) -> float:
    """Parse PrusaSlicer duration strings such as '1h 2m 3s' or '45m 42s' into minutes."""
    total_sec = 0.0
    matched = False
    for val_s, unit in re.findall(r"(\d+(?:\.\d+)?)\s*([dhms])", raw.strip().lower()):
        matched = True
        v = float(val_s)
        if unit == "d":
            total_sec += v * 86400.0
        elif unit == "h":
            total_sec += v * 3600.0
        elif unit == "m":
            total_sec += v * 60.0
        elif unit == "s":
            total_sec += v
    if not matched:
        raise ValueError(f"Unable to parse PrusaSlicer printing time: {raw!r}")
    return round(total_sec / 60.0, 2)


def parse_gcode_metrics(gcode_text: str) -> dict[str, Any]:
    """Parse filament mass (g), print time (min), and support blocks from PrusaSlicer G-code."""
    mass_g: float | None = None
    time_min: float | None = None
    support_blocks = 0
    in_support = False
    support_extrusion_mm = 0.0
    last_e: float | None = None
    relative_e = False

    mass_re = re.compile(r"^;\s*(?:total\s+)?filament used \[g\]\s*=\s*([0-9.]+)")
    time_re = re.compile(r"^;\s*estimated printing time \(normal mode\)\s*=\s*(.+)$")
    e_re = re.compile(r"\bE([-+]?[0-9.]+)")

    for line in gcode_text.splitlines():
        if line.startswith("M83"):
            relative_e = True
        elif line.startswith("M82"):
            relative_e = False
        elif line.startswith(";TYPE:"):
            in_support = line.startswith(";TYPE:Support")
            if in_support:
                support_blocks += 1
        elif in_support and line.startswith(("G1 ", "G0 ")):
            m_e = e_re.search(line)
            if m_e:
                e_val = float(m_e.group(1))
                if relative_e:
                    if e_val > 0.0:
                        support_extrusion_mm += e_val
                else:
                    if last_e is not None and e_val > last_e:
                        support_extrusion_mm += e_val - last_e
                    last_e = e_val
        elif line.startswith(("G1 ", "G0 ")) and not relative_e:
            m_e = e_re.search(line)
            if m_e:
                last_e = float(m_e.group(1))
        elif line.startswith("G92 "):
            m_e = e_re.search(line)
            if m_e:
                last_e = float(m_e.group(1))

        if line.startswith(";"):
            m_mass = mass_re.match(line)
            if m_mass:
                mass_g = round(float(m_mass.group(1)), 2)
            m_time = time_re.match(line)
            if m_time:
                time_min = parse_printing_time_min(m_time.group(1))

    if mass_g is None:
        raise ValueError("PrusaSlicer G-code missing '; filament used [g] =' summary")
    if time_min is None:
        raise ValueError("PrusaSlicer G-code missing '; estimated printing time (normal mode) =' summary")

    # 1.75 mm filament cross-section ~2.405 mm^2 * 1.27 g/cm^3 ~= 0.00305 g/mm
    support_mass_g = 0.0 if support_blocks == 0 else round(max(0.01, support_extrusion_mm * 0.00305), 2)
    return {
        "filament_mass_g": mass_g,
        "print_time_min": time_min,
        "support_blocks": support_blocks,
        "support_mass_g": support_mass_g,
    }


class PrusaSlicerRunner:
    """Slices an STL in an auto-cleaned temporary directory and verifies 0-support metrics."""

    def __init__(self, binary_path: str | None = None) -> None:
        self.binary = find_prusaslicer(binary_path)

    @property
    def available(self) -> bool:
        return self.binary is not None and self.binary.is_file()

    def slice_and_check(
        self,
        stl_path: str | Path,
        *,
        material: str = "PETG",
        nozzle_temp_c: float | None = None,
        bed_temp_c: float | None = None,
        layer_height_mm: float = 0.2,
        perimeters: int = 3,
        fill_density: str = "20%",
        timeout_s: int = 60,
    ) -> dict[str, Any]:
        if material not in MATERIAL_PROFILES:
            raise ValueError(f"Unsupported material {material!r} (expected one of {ALLOWED_MATERIALS})")
        if not self.available or self.binary is None:
            raise FileNotFoundError(
                "PrusaSlicer CLI not found in PATH or /Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer"
            )

        stl_p = Path(stl_path).resolve()
        stl_info = inspect_stl_stdlib(stl_p)
        prof = MATERIAL_PROFILES[material]
        noz_val = prof["nozzle_default_c"] if nozzle_temp_c is None else nozzle_temp_c
        bed_val = prof["bed_default_c"] if bed_temp_c is None else bed_temp_c
        if isinstance(noz_val, bool) or not isinstance(noz_val, (int, float)) or not math.isfinite(float(noz_val)):
            raise ValueError(f"nozzle_temp_c must be a finite number, got {noz_val!r}")
        if isinstance(bed_val, bool) or not isinstance(bed_val, (int, float)) or not math.isfinite(float(bed_val)):
            raise ValueError(f"bed_temp_c must be a finite number, got {bed_val!r}")
        noz = float(noz_val)
        bed = float(bed_val)

        with tempfile.TemporaryDirectory(prefix="rwc-print-slice-") as tmpdir:
            out_gcode = Path(tmpdir) / "sliced.gcode"
            cmd = [
                str(self.binary),
                "--export-gcode",
                "--layer-height",
                f"{layer_height_mm:.2f}",
                "--perimeters",
                str(perimeters),
                "--fill-density",
                fill_density,
                "--fill-pattern",
                "gyroid",
                "--filament-density",
                f"{prof['density_g_cm3']:.2f}",
                "--temperature",
                str(int(round(noz))),
                "--first-layer-temperature",
                str(int(round(noz))),
                "--bed-temperature",
                str(int(round(bed))),
                "--first-layer-bed-temperature",
                str(int(round(bed))),
                "--support-material",
                "--support-material-threshold",
                "45",
                "--output",
                str(out_gcode),
                str(stl_p),
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
            if proc.returncode != 0 or not out_gcode.is_file():
                err_tail = redact_secrets((proc.stderr or proc.stdout or "").strip()[-400:])
                raise RuntimeError(f"PrusaSlicer failed (rc={proc.returncode}): {err_tail}")
            metrics = parse_gcode_metrics(out_gcode.read_text(encoding="utf-8", errors="replace"))

        return {
            "stl": stl_info.to_dict(),
            "slicer": self.binary.name,
            "material": material,
            "nozzle_temp_c": noz,
            "bed_temp_c": bed,
            "filament_mass_g": metrics["filament_mass_g"],
            "print_time_min": metrics["print_time_min"],
            "support_blocks": metrics["support_blocks"],
            "support_mass_g": metrics["support_mass_g"],
            "zero_support_ok": metrics["support_blocks"] == 0 and metrics["support_mass_g"] == 0.0,
            "temp_gcode_cleaned": True,
            "honesty_notice": HONESTY_NOTICE_OFFLINE,
        }


# ---------------------------------------------------------------------------
# Print Job Builder & Unbypassable Safety Gate Helper
# ---------------------------------------------------------------------------


def _round_if_number(val: Any, digits: int) -> Any:
    """Round strictly finite int/float values; preserve non-numbers (incl. bools/strings) raw for gate rejection."""
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)):
        return round(float(val), digits)
    return val


def build_print_job(
    *,
    stl_path: str,
    stl_sha256: str,
    stl_watertight: Any,
    bbox_mm: Any,
    material: str,
    filament_mass_g: Any,
    print_time_min: Any,
    support_blocks: Any,
    support_mass_g: Any,
    bed_cleared_confirmed: Any = False,
    nozzle_temp_c: Any = None,
    bed_temp_c: Any = None,
    mode: str = "dry-run",
) -> dict[str, Any]:
    """Build a canonical rwc.print_job.v1 payload with live safety gate verdict (zero type coercion)."""
    prof = MATERIAL_PROFILES.get(material, MATERIAL_PROFILES["PETG"])
    noz_raw = prof["nozzle_default_c"] if nozzle_temp_c is None else nozzle_temp_c
    bed_raw = prof["bed_default_c"] if bed_temp_c is None else bed_temp_c
    bbox_out = [_round_if_number(x, 3) for x in bbox_mm] if isinstance(bbox_mm, list) else bbox_mm
    job: dict[str, Any] = {
        "schema": SCHEMA_PRINT_JOB,
        "stl_path": Path(stl_path).name if isinstance(stl_path, str) else stl_path,
        "stl_sha256": stl_sha256,
        "material": material,
        "bbox_mm": bbox_out,
        "filament_mass_g": _round_if_number(filament_mass_g, 2),
        "print_time_min": _round_if_number(print_time_min, 2),
        "nozzle_temp_c": _round_if_number(noz_raw, 1),
        "bed_temp_c": _round_if_number(bed_raw, 1),
        "stl_watertight": stl_watertight,
        "support_blocks": support_blocks,
        "support_mass_g": _round_if_number(support_mass_g, 2),
        "bed_cleared_confirmed": bed_cleared_confirmed,
        "honesty_notice": HONESTY_NOTICE_OFFLINE,
    }
    verdict = evaluate_print_safety_gate(job, mode=mode)
    job["safety_verdict"] = verdict.to_dict()
    return job


def enforce_print_safety_gate(job: dict[str, Any], *, mode: str) -> SafetyGateVerdict:
    """Enforce ALL unbypassable safety gates; raises PrinterSafetyGateError on any failure."""
    errs = validate_print_job(job)
    verdict = evaluate_print_safety_gate(job, mode=mode)
    if errs or not verdict.allowed:
        failed = list(verdict.failed_gates)
        if errs:
            failed.append("schema_invalid")
        final = SafetyGateVerdict(
            allowed=False,
            mode=mode,
            failed_gates=failed,
            checks={**verdict.checks, "schema_errors": errs},
            honesty_notice=HONESTY_NOTICE_OFFLINE,
        )
        raise PrinterSafetyGateError(final)
    return verdict


def _encode_multipart_file(field_name: str, filename: str, payload: bytes, extra_fields: dict[str, str] | None = None) -> tuple[bytes, str]:
    """Pure-stdlib multipart/form-data encoder for Moonraker / OctoPrint file upload."""
    boundary = "----RwcOrganLoopBoundary7e2a9c41"
    chunks: list[bytes] = []
    for k, v in (extra_fields or {}).items():
        chunks.append(f"--{boundary}\r\n".encode("ascii"))
        chunks.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
    chunks.append(f"--{boundary}\r\n".encode("ascii"))
    chunks.append(
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n".encode("utf-8")
    )
    chunks.append(payload)
    chunks.append(f"\r\n--{boundary}--\r\n".encode("ascii"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


# ---------------------------------------------------------------------------
# Unified PrinterBackend Protocol + 4 Backends
# ---------------------------------------------------------------------------


class PrinterBackend(Protocol):
    name: str

    def status(self) -> dict[str, Any]: ...

    def upload_and_start(self, job: dict[str, Any], gcode_bytes: bytes, *, mode: str) -> dict[str, Any]: ...

    def emergency_stop(self) -> dict[str, Any]: ...


class MockPrinterBackend:
    """Full offline printer state machine: idle -> preflight -> uploaded -> printing -> complete."""

    name = "mock"

    def __init__(self) -> None:
        self.state = "idle"
        self.progress_pct = 0.0
        self.uploaded_files: list[str] = []
        self.active_job: dict[str, Any] | None = None
        self.history: list[str] = ["idle"]

    def status(self) -> dict[str, Any]:
        return {
            "backend": self.name,
            "state": self.state,
            "progress_pct": self.progress_pct,
            "uploaded_files": list(self.uploaded_files),
            "active_stl": self.active_job["stl_path"] if self.active_job else None,
            "history": list(self.history),
            "physical_printer_connected": False,
            "honesty_notice": HONESTY_NOTICE_OFFLINE,
        }

    def upload_and_start(self, job: dict[str, Any], gcode_bytes: bytes, *, mode: str) -> dict[str, Any]:
        verdict = enforce_print_safety_gate(job, mode=mode)
        self.state = "preflight_ok"
        self.history.append("preflight_ok")
        fname = f"{Path(job['stl_path']).stem}.gcode"
        self.uploaded_files.append(fname)
        self.state = "uploaded"
        self.history.append("uploaded")
        self.active_job = dict(job)
        self.state = "printing"
        self.progress_pct = 10.0
        self.history.append("printing")
        return {
            "ok": True,
            "backend": self.name,
            "state": self.state,
            "uploaded_filename": fname,
            "uploaded_bytes": len(gcode_bytes),
            "progress_pct": self.progress_pct,
            "safety_verdict": verdict.to_dict(),
            "physical_printer_connected": False,
            "honesty_notice": HONESTY_NOTICE_OFFLINE,
        }

    def advance_to_complete(self) -> dict[str, Any]:
        if self.state != "printing":
            raise RuntimeError(f"Cannot advance MockPrinter from state {self.state!r}")
        self.progress_pct = 100.0
        self.state = "completed"
        self.history.append("completed")
        return self.status()

    def emergency_stop(self) -> dict[str, Any]:
        self.state = "emergency_stopped"
        self.history.append("emergency_stopped")
        return {
            "ok": True,
            "backend": self.name,
            "state": self.state,
            "honesty_notice": HONESTY_NOTICE_OFFLINE,
        }


class MoonrakerBackend:
    """Stdlib urllib client for Klipper/Voron/Creality K1 Moonraker LAN API."""

    name = "moonraker"

    def __init__(self, base_url: str, *, timeout_s: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    def _headers(self) -> dict[str, str]:
        hdrs: dict[str, str] = {}
        api_key = os.environ.get("RWC_MOONRAKER_API_KEY", "").strip()
        if api_key:
            hdrs["X-Api-Key"] = api_key
        return hdrs

    def _request_json(self, method: str, path: str, body: bytes | None = None, content_type: str | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        hdrs = self._headers()
        if content_type:
            hdrs["Content-Type"] = content_type
        req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {"status": resp.status}
        except (urllib.error.URLError, OSError) as exc:
            raise RuntimeError(redact_secrets(f"Moonraker request failed ({method} {path}): {exc}")) from exc

    def status(self) -> dict[str, Any]:
        info = self._request_json("GET", "/printer/info")
        return {
            "backend": self.name,
            "endpoint": f"{self.base_url}/printer/info",
            "info": info,
            "honesty_notice": HONESTY_NOTICE_OFFLINE,
        }

    def upload_and_start(self, job: dict[str, Any], gcode_bytes: bytes, *, mode: str) -> dict[str, Any]:
        verdict = enforce_print_safety_gate(job, mode=mode)
        filename = f"{Path(job['stl_path']).stem}.gcode"
        body, ctype = _encode_multipart_file("file", filename, gcode_bytes, {"root": "gcodes"})
        upload_resp = self._request_json("POST", "/server/files/upload", body=body, content_type=ctype)
        start_body = json.dumps({"filename": filename}).encode("utf-8")
        start_resp = self._request_json(
            "POST",
            "/printer/print/start",
            body=start_body,
            content_type="application/json",
        )
        return {
            "ok": True,
            "backend": self.name,
            "uploaded_filename": filename,
            "upload": upload_resp,
            "start": start_resp,
            "safety_verdict": verdict.to_dict(),
        }

    def emergency_stop(self) -> dict[str, Any]:
        resp = self._request_json("POST", "/printer/emergency_stop", body=b"")
        return {"ok": True, "backend": self.name, "response": resp}


class OctoPrintBackend:
    """Stdlib urllib REST client for OctoPrint (X-Api-Key read strictly from env var)."""

    name = "octoprint"

    def __init__(self, base_url: str, *, timeout_s: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    def _require_api_key(self) -> str:
        key = os.environ.get("RWC_OCTOPRINT_API_KEY", "").strip()
        if not key:
            raise RuntimeError(
                "OctoPrint API key missing: set RWC_OCTOPRINT_API_KEY in environment "
                "(never pass keys via CLI flags or commit them)."
            )
        return key

    def _request_json(self, method: str, path: str, body: bytes | None = None, content_type: str | None = None) -> dict[str, Any]:
        key = self._require_api_key()
        url = f"{self.base_url}{path}"
        hdrs = {"X-Api-Key": key}
        if content_type:
            hdrs["Content-Type"] = content_type
        req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {"status": resp.status}
        except (urllib.error.URLError, OSError) as exc:
            raise RuntimeError(redact_secrets(f"OctoPrint request failed ({method} {path}): {exc}", (key,))) from exc

    def status(self) -> dict[str, Any]:
        ver = self._request_json("GET", "/api/version")
        return {
            "backend": self.name,
            "endpoint": f"{self.base_url}/api/version",
            "api_key_configured": True,
            "version": ver,
            "honesty_notice": HONESTY_NOTICE_OFFLINE,
        }

    def upload_and_start(self, job: dict[str, Any], gcode_bytes: bytes, *, mode: str) -> dict[str, Any]:
        verdict = enforce_print_safety_gate(job, mode=mode)
        filename = f"{Path(job['stl_path']).stem}.gcode"
        body, ctype = _encode_multipart_file(
            "file",
            filename,
            gcode_bytes,
            {"select": "true", "print": "true"},
        )
        resp = self._request_json("POST", "/api/files/local", body=body, content_type=ctype)
        return {
            "ok": True,
            "backend": self.name,
            "uploaded_filename": filename,
            "response": resp,
            "safety_verdict": verdict.to_dict(),
        }

    def emergency_stop(self) -> dict[str, Any]:
        body = json.dumps({"command": "M112"}).encode("utf-8")
        resp = self._request_json("POST", "/api/printer/command", body=body, content_type="application/json")
        return {"ok": True, "backend": self.name, "response": resp}


class BambuLanBackend:
    """Bambu Lab LAN-mode FTPS/MQTT dry-run request builder (live TLS/MQTT needs optional paho-mqtt)."""

    name = "bambu-lan"

    def __init__(self, host: str, serial: str) -> None:
        self.host = host.strip()
        self.serial = serial.strip()

    def status(self) -> dict[str, Any]:
        has_code = bool(os.environ.get("RWC_BAMBU_ACCESS_CODE", "").strip())
        return {
            "backend": self.name,
            "host": self.host,
            "serial": self.serial,
            "ftps_endpoint": f"ftps://{self.host}:990",
            "mqtt_endpoint": f"mqtts://{self.host}:8883",
            "mqtt_request_topic": f"device/{self.serial}/request",
            "mqtt_report_topic": f"device/{self.serial}/report",
            "access_code_configured": has_code,
            "live_transport_status": "dry_run_builder_only",
            "live_transport_note": (
                "Pure-stdlib Bambu LAN adapter builds verified FTPS/MQTT payloads only; "
                "live TLS/MQTT transmission requires optional 'paho-mqtt' and physical printer verification."
            ),
            "honesty_notice": HONESTY_NOTICE_OFFLINE,
        }

    def build_lan_plan(self, job: dict[str, Any], filename: str) -> dict[str, Any]:
        return {
            "ftps_upload": {
                "url": f"ftps://{self.host}:990/{filename}",
                "username": "bblp",
                "password_env_var": "RWC_BAMBU_ACCESS_CODE",
            },
            "mqtt_command": {
                "broker": f"mqtts://{self.host}:8883",
                "topic": f"device/{self.serial}/request",
                "payload": {
                    "print": {
                        "sequence_id": "1",
                        "command": "project_file",
                        "param": "Metadata/plate_1.gcode",
                        "url": f"file:///mnt/sdcard/{filename}",
                        "bed_leveling": True,
                        "flow_cali": False,
                        "vibration_cali": False,
                        "use_ams": False,
                    }
                },
            },
            "note": (
                "Dry-run payload only — live TLS/MQTT execution requires optional 'paho-mqtt' "
                "and physical Bambu LAN verification."
            ),
        }

    def upload_and_start(self, job: dict[str, Any], gcode_bytes: bytes, *, mode: str) -> dict[str, Any]:
        verdict = enforce_print_safety_gate(job, mode=mode)
        filename = f"{Path(job['stl_path']).stem}.gcode"
        plan = self.build_lan_plan(job, filename)
        return {
            "ok": True,
            "executed_live": False,
            "backend": self.name,
            "uploaded_filename": filename,
            "payload_bytes": len(gcode_bytes),
            "lan_request_plan": plan,
            "safety_verdict": verdict.to_dict(),
            "honesty_notice": HONESTY_NOTICE_OFFLINE,
        }

    def emergency_stop(self) -> dict[str, Any]:
        return {
            "ok": True,
            "executed_live": False,
            "backend": self.name,
            "mqtt_command": {
                "topic": f"device/{self.serial}/request",
                "payload": {"print": {"sequence_id": "0", "command": "stop"}},
            },
            "note": "Dry-run stop payload only; live MQTT send requires optional paho-mqtt.",
        }


# ---------------------------------------------------------------------------
# High-Level PrinterBridge + Stdio JSON-RPC 2.0 MCP Server
# ---------------------------------------------------------------------------


class PrinterBridge:
    """Coordinated slicing, planning, and safety-gated print dispatch."""

    def __init__(
        self,
        backend: PrinterBackend | None = None,
        *,
        mode: str = "dry-run",
        slicer: PrusaSlicerRunner | None = None,
    ) -> None:
        if mode not in ALLOWED_PRINTER_MODES:
            raise ValueError(f"Invalid mode {mode!r} (expected one of {ALLOWED_PRINTER_MODES})")
        self.backend: PrinterBackend = backend if backend is not None else MockPrinterBackend()
        self.mode = mode
        self.slicer = slicer if slicer is not None else PrusaSlicerRunner()

    def printer_status(self) -> dict[str, Any]:
        st = self.backend.status()
        st["mode"] = self.mode
        st["prusaslicer_available"] = self.slicer.available
        return st

    def slice_and_check_stl(self, stl_path: str | Path, *, material: str = "PETG") -> dict[str, Any]:
        return self.slicer.slice_and_check(stl_path, material=material)

    def plan_print_job(
        self,
        *,
        stl_path: str,
        material: str = "PETG",
        bed_cleared_confirmed: bool = False,
        nozzle_temp_c: float | None = None,
        bed_temp_c: float | None = None,
        stl_sha256: str | None = None,
        stl_watertight: bool | None = None,
        bbox_mm: list[float] | None = None,
        filament_mass_g: float | None = None,
        print_time_min: float | None = None,
        support_blocks: int | None = None,
        support_mass_g: float | None = None,
    ) -> dict[str, Any]:
        """Plan rwc.print_job.v1 and evaluate all safety gates without sending to any printer."""
        if filament_mass_g is None or print_time_min is None or support_blocks is None or support_mass_g is None:
            sliced = self.slicer.slice_and_check(
                stl_path,
                material=material,
                nozzle_temp_c=nozzle_temp_c,
                bed_temp_c=bed_temp_c,
            )
            stl_meta = sliced["stl"]
            stl_sha256 = stl_meta["sha256"]
            stl_watertight = stl_meta["is_watertight"]
            bbox_mm = stl_meta["bbox_mm"]
            filament_mass_g = sliced["filament_mass_g"]
            print_time_min = sliced["print_time_min"]
            support_blocks = sliced["support_blocks"]
            support_mass_g = sliced["support_mass_g"]
            nozzle_temp_c = sliced["nozzle_temp_c"]
            bed_temp_c = sliced["bed_temp_c"]
        elif stl_sha256 is None or stl_watertight is None or bbox_mm is None:
            info = inspect_stl_stdlib(stl_path)
            stl_sha256 = info.sha256
            stl_watertight = info.is_watertight
            bbox_mm = info.bbox_mm

        return build_print_job(
            stl_path=stl_path,
            stl_sha256=stl_sha256,
            stl_watertight=stl_watertight,
            bbox_mm=bbox_mm,
            material=material,
            filament_mass_g=filament_mass_g,
            print_time_min=print_time_min,
            support_blocks=support_blocks,
            support_mass_g=support_mass_g,
            bed_cleared_confirmed=bed_cleared_confirmed,
            nozzle_temp_c=nozzle_temp_c,
            bed_temp_c=bed_temp_c,
            mode=self.mode,
        )

    def start_print_job(self, job: dict[str, Any], gcode_bytes: bytes = b"; rwc-print placeholder\n") -> dict[str, Any]:
        """Upload & start a print job ONLY if EVERY unbypassable safety gate passes."""
        enforce_print_safety_gate(job, mode=self.mode)
        return self.backend.upload_and_start(job, gcode_bytes, mode=self.mode)


MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "printer_status",
        "description": "Read printer backend status, current safety mode (dry-run vs printer-armed), and PrusaSlicer availability.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "slice_and_check_stl",
        "description": "Inspect STL watertightness and slice locally with PrusaSlicer CLI in an auto-cleaned temp dir to check mass, time, and 0-support compliance.",
        "inputSchema": {
            "type": "object",
            "required": ["stl_path"],
            "properties": {
                "stl_path": {"type": "string"},
                "material": {"type": "string", "enum": list(ALLOWED_MATERIALS), "default": "PETG"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "plan_print_job",
        "description": "Build a rwc.print_job.v1 plan and evaluate all unbypassable safety gates without uploading or starting any print.",
        "inputSchema": {
            "type": "object",
            "required": ["stl_path"],
            "properties": {
                "stl_path": {"type": "string"},
                "material": {"type": "string", "enum": list(ALLOWED_MATERIALS), "default": "PETG"},
                "bed_cleared_confirmed": {"type": "boolean", "default": False},
                "nozzle_temp_c": {"type": "number"},
                "bed_temp_c": {"type": "number"},
                "stl_sha256": {"type": "string"},
                "stl_watertight": {"type": "boolean"},
                "bbox_mm": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                "filament_mass_g": {"type": "number"},
                "print_time_min": {"type": "number"},
                "support_blocks": {"type": "integer"},
                "support_mass_g": {"type": "number"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "start_print_job",
        "description": "Start a safety-gated print job. Hard-rejected unless server runs with --mode printer-armed AND bed_cleared_confirmed is explicitly true AND mass/time/bbox/temp/watertight/0-support gates all pass.",
        "inputSchema": {
            "type": "object",
            "required": ["job"],
            "properties": {
                "job": {"type": "object"},
                "bed_cleared_confirmed": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
    },
]


class OrganPrinterMcpServer:
    """Minimal pure-stdlib JSON-RPC 2.0 stdio MCP server for rwc-print."""

    def __init__(self, bridge: PrinterBridge) -> None:
        self.bridge = bridge

    def handle_message(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}

        if method == "notifications/initialized":
            return None
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "rwc-print", "version": "0.1.0"},
                    "capabilities": {"tools": {}},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
        if method == "tools/call":
            return self._handle_tool_call(req_id, params)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def _handle_tool_call(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            if name == "printer_status":
                out = self.bridge.printer_status()
            elif name == "slice_and_check_stl":
                out = self.bridge.slice_and_check_stl(
                    args["stl_path"],
                    material=args.get("material", "PETG"),
                )
            elif name == "plan_print_job":
                out = self.bridge.plan_print_job(**args)
            elif name == "start_print_job":
                job = dict(args.get("job") or {})
                if "bed_cleared_confirmed" in args:
                    job["bed_cleared_confirmed"] = args["bed_cleared_confirmed"]
                out = self.bridge.start_print_job(job)
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": f"Unknown tool: {name}"},
                }
            text = redact_secrets(json.dumps(out, ensure_ascii=False))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": text}], "isError": False},
            }
        except PrinterSafetyGateError as exc:
            payload = {
                "ok": False,
                "blocked": True,
                "error": str(exc),
                "safety_verdict": exc.verdict.to_dict(),
            }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": redact_secrets(json.dumps(payload, ensure_ascii=False))}],
                    "isError": True,
                },
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": redact_secrets(str(exc))},
            }

    def serve_stdio(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
        for raw_line in stdin:
            if len(raw_line.encode("utf-8")) > MAX_MCP_LINE_BYTES:
                err = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Request exceeds 64 KiB cap"},
                }
                stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
                stdout.flush()
                continue
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
                stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
                stdout.flush()
                continue
            resp = self.handle_message(msg)
            if resp is not None:
                stdout.write(redact_secrets(json.dumps(resp, ensure_ascii=False)) + "\n")
                stdout.flush()


def _make_backend(args: argparse.Namespace) -> PrinterBackend:
    if args.backend == "mock":
        return MockPrinterBackend()
    if args.backend == "moonraker":
        return MoonrakerBackend(args.url)
    if args.backend == "octoprint":
        return OctoPrintBackend(args.url)
    if args.backend == "bambu-lan":
        return BambuLanBackend(args.bambu_host, args.bambu_serial)
    raise ValueError(f"Unsupported backend: {args.backend}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="rwc-print: Safe Printer-MCP bridge for RealWorldClaw.")
    ap.add_argument("--backend", choices=("mock", "moonraker", "octoprint", "bambu-lan"), default="mock")
    ap.add_argument("--mode", choices=ALLOWED_PRINTER_MODES, default="dry-run")
    ap.add_argument("--url", default="http://127.0.0.1:7125", help="Base URL for moonraker or octoprint backend.")
    ap.add_argument("--bambu-host", default="192.168.1.50", help="LAN IP for bambu-lan backend.")
    ap.add_argument("--bambu-serial", default="00M00A000000000", help="Serial number for bambu-lan backend.")
    ap.add_argument("--material", choices=ALLOWED_MATERIALS, default="PETG")
    ap.add_argument("--status", action="store_true", help="Print backend status.")
    ap.add_argument("--slice", type=Path, help="Slice and check an STL with PrusaSlicer CLI.")
    ap.add_argument("--plan", type=Path, help="Build a safety-evaluated rwc.print_job.v1 plan without starting.")
    ap.add_argument("--start", type=Path, help="Start a safety-gated print job (requires --mode printer-armed and --bed-cleared-confirmed).")
    ap.add_argument("--bed-cleared-confirmed", action="store_true", default=False, help="Explicit human confirmation that the print bed is physically clear.")
    ap.add_argument("--mcp", action="store_true", help="Run stdio JSON-RPC 2.0 MCP server.")
    ap.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = ap.parse_args(argv)

    bridge = PrinterBridge(_make_backend(args), mode=args.mode)

    if args.mcp:
        OrganPrinterMcpServer(bridge).serve_stdio()
        return 0

    if args.status:
        out = bridge.printer_status()
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    if args.slice:
        out = bridge.slice_and_check_stl(args.slice, material=args.material)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    if args.plan:
        out = bridge.plan_print_job(
            stl_path=str(args.plan),
            material=args.material,
            bed_cleared_confirmed=args.bed_cleared_confirmed,
        )
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    if args.start:
        job = bridge.plan_print_job(
            stl_path=str(args.start),
            material=args.material,
            bed_cleared_confirmed=args.bed_cleared_confirmed,
        )
        try:
            out = bridge.start_print_job(job)
        except PrinterSafetyGateError as exc:
            err_payload = {
                "ok": False,
                "blocked": True,
                "error": str(exc),
                "safety_verdict": exc.verdict.to_dict(),
            }
            print(json.dumps(err_payload, indent=2, ensure_ascii=False))
            return 1
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
