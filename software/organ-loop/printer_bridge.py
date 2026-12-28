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
import ftplib
import hashlib
import importlib.util
import json
import math
import os
import re
import select
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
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
BAMBU_STUDIO_MAC_PATH = Path("/Applications/BambuStudio.app/Contents/MacOS/BambuStudio")
ALLOWED_PRINTER_COMMANDS: tuple[str, ...] = (
    "chamber_light_on",
    "chamber_light_off",
    "chamber_light_toggle",
    "pause",
    "resume",
    "stop",
)
BAMBU_CLOUD_REGIONS: dict[str, tuple[str, str]] = {
    "cn": ("cn.mqtt.bambulab.com", "https://api.bambulab.cn"),
    "us": ("us.mqtt.bambulab.com", "https://api.bambulab.com"),
    "global": ("us.mqtt.bambulab.com", "https://api.bambulab.com"),
}


def load_secure_env_file(env_path: Path) -> dict[str, str]:
    """Read key=value pairs from an owner-only (chmod 600), non-symlink local env file."""
    cfg: dict[str, str] = {}
    if not env_path.exists() and not env_path.is_symlink():
        return cfg
    if env_path.is_symlink() or not env_path.is_file():
        raise RuntimeError(f"Credential file must be a regular non-symlink file: {env_path.name}")
    mode = env_path.stat().st_mode & 0o777
    if mode & 0o077:
        raise RuntimeError(
            f"Credential file {env_path.name} permissions too open ({oct(mode)}); run: chmod 600 ~/{env_path.name}"
        )
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k:
            cfg[k] = v
    return cfg


def find_bambu_cli(explicit_bin: str | None = None) -> Path | None:
    """Auto-detect official headless Bambu Studio CLI binary (no GUI launched)."""
    cand = (explicit_bin or os.environ.get("RWC_BAMBU_STUDIO_BIN", "")).strip()
    if cand:
        p = Path(cand)
        return p if p.is_file() else None
    found = shutil.which("bambu-studio")
    if found:
        return Path(found)
    if BAMBU_STUDIO_MAC_PATH.is_file():
        return BAMBU_STUDIO_MAC_PATH
    return None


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


class BambuCliSlicerRunner:
    """Headless official Bambu Studio CLI slicer (zero GUI, isolated temp --datadir)."""

    def __init__(self, binary: str | Path | None = None) -> None:
        self.binary: Path | None = (
            Path(binary) if binary is not None else find_bambu_cli()
        )

    @property
    def available(self) -> bool:
        return self.binary is not None and self.binary.is_file()

    def _profiles_root(self) -> Path:
        assert self.binary is not None
        return self.binary.parent.parent / "Resources" / "profiles" / "BBL"

    @staticmethod
    def resolve_profile(profiles_root: Path, subdir: str, filename: str) -> dict[str, Any]:
        chain: list[dict[str, Any]] = []
        cur: str | None = filename
        seen: set[str] = set()
        while cur:
            key = cur if cur.endswith(".json") else f"{cur}.json"
            if key in seen:
                break
            seen.add(key)
            p = profiles_root / subdir / key
            if not p.is_file():
                raise FileNotFoundError(f"Missing Bambu CLI profile: {subdir}/{key}")
            data = json.loads(p.read_text(encoding="utf-8"))
            chain.append(data)
            cur = data.get("inherits")
        merged: dict[str, Any] = {}
        for layer in reversed(chain):
            merged.update(layer)
        merged.pop("inherits", None)
        return merged

    @staticmethod
    def parse_bambu_gcode_summary(gcode_text: str) -> dict[str, Any]:
        def _find(pattern: str) -> str | None:
            m = re.search(pattern, gcode_text, re.MULTILINE)
            return m.group(1).strip() if m else None

        def _first_float(raw: str | None) -> float | None:
            if not raw:
                return None
            m = re.search(r"(\d+(?:\.\d+)?)", raw)
            return float(m.group(1)) if m else None

        est_time = _find(r"^;[^\n]*\btotal estimated time:\s*([^;\n]+)")
        est_weight = _find(r"^;[^\n]*\btotal filament weight \[g\]\s*:\s*([^;\n]+)")
        layers = _find(r"^;\s*total layer number:\s*(\d+)")
        support_flag = _find(r"^;\s*enable_support\s*=\s*(.+)$")
        nozzle_temp = _first_float(_find(r"^;\s*nozzle_temperature\s*=\s*(.+)$"))
        bed_temp = _first_float(_find(r"^;\s*textured_plate_temp\s*=\s*(.+)$"))
        if est_time is None or est_weight is None:
            raise ValueError("Bambu CLI G-code missing estimated time or filament weight summary")
        mass_g = _first_float(est_weight)
        if mass_g is None:
            raise ValueError(f"Unable to parse filament weight: {est_weight!r}")
        time_min = parse_printing_time_min(est_time)
        sup_on = support_flag == "1"
        return {
            "printer_model": _find(r"^;\s*printer_model\s*=\s*(.+)$") or "Bambu Lab P2S",
            "filament_type": _find(r"^;\s*filament_type\s*=\s*(.+)$"),
            "nozzle_temp_c": nozzle_temp,
            "bed_temp_c": bed_temp,
            "total_layers": int(layers) if layers else None,
            "estimated_time_str": est_time,
            "print_time_min": time_min,
            "filament_mass_g": round(mass_g, 2),
            "support_blocks": 1 if sup_on else 0,
            "support_mass_g": 0.0,
        }

    def slice_and_check(
        self,
        stl_path: str | Path,
        *,
        material: str = "PLA",
        nozzle_temp_c: float | None = None,
        bed_temp_c: float | None = None,
        timeout_s: float = 120.0,
        out_3mf: str | Path | None = None,
    ) -> dict[str, Any]:
        if not self.available or self.binary is None:
            raise RuntimeError("Bambu Studio CLI binary is not installed on this host")
        if material not in MATERIAL_PROFILES:
            raise ValueError(f"Unsupported material {material!r}")
        stl_p = Path(stl_path).resolve()
        stl_info = inspect_stl_stdlib(stl_p)
        prof = MATERIAL_PROFILES[material]
        profiles_root = self._profiles_root()

        machine = self.resolve_profile(profiles_root, "machine", "Bambu Lab P2S 0.4 nozzle.json")
        process = self.resolve_profile(profiles_root, "process", "0.20mm Standard @BBL P2S.json")
        fil_candidates = (
            ("Bambu PLA Basic @BBL P2S.json", "Generic PLA @BBL P2S.json")
            if material == "PLA"
            else ("Bambu PETG HF @BBL P2S.json", "Bambu PETG Basic @BBL P2S.json", "Generic PETG @BBL P2S.json")
        )
        filament: dict[str, Any] | None = None
        for cand in fil_candidates:
            if (profiles_root / "filament" / cand).is_file():
                filament = self.resolve_profile(profiles_root, "filament", cand)
                break
        if filament is None:
            raise FileNotFoundError(f"No {material} filament profile found for P2S under BBL profiles")

        process["curr_bed_type"] = "Textured PEI Plate"
        process["wall_loops"] = "3"
        process["sparse_infill_density"] = "20%"
        process["sparse_infill_pattern"] = "gyroid"
        process["enable_support"] = "0"

        with tempfile.TemporaryDirectory(prefix="rwc-bambu-cli-") as td:
            td_path = Path(td)
            datadir = td_path / "datadir"
            datadir.mkdir()
            m_json = td_path / "machine.json"
            p_json = td_path / "process.json"
            f_json = td_path / "filament.json"
            m_json.write_text(json.dumps(machine), encoding="utf-8")
            p_json.write_text(json.dumps(process), encoding="utf-8")
            f_json.write_text(json.dumps(filament), encoding="utf-8")

            export_dir = Path(out_3mf).resolve().parent if out_3mf is not None else td_path
            export_dir.mkdir(parents=True, exist_ok=True)
            export_name = Path(out_3mf).name if out_3mf is not None else f"{stl_p.stem}.gcode.3mf"
            export_path = export_dir / export_name

            cmd = [
                str(self.binary),
                "--datadir",
                str(datadir),
                "--arrange",
                "1",
                "--orient",
                "0",
                "--ensure-on-bed",
                "--load-settings",
                f"{m_json};{p_json}",
                "--load-filaments",
                str(f_json),
                "--slice",
                "0",
                "--export-3mf",
                export_name,
                "--outputdir",
                str(export_dir),
                str(stl_p),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
            if proc.returncode != 0 or not export_path.is_file():
                err_tail = redact_secrets((proc.stderr or proc.stdout or "").strip()[-400:])
                raise RuntimeError(f"Bambu CLI slice failed (rc={proc.returncode}): {err_tail}")

            with zipfile.ZipFile(export_path, "r") as zf:
                if "Metadata/plate_1.gcode" not in zf.namelist():
                    raise RuntimeError("Bambu CLI 3MF output missing Metadata/plate_1.gcode")
                gcode_text = zf.read("Metadata/plate_1.gcode").decode("utf-8", errors="replace")
            metrics = self.parse_bambu_gcode_summary(gcode_text)
            threemf_bytes = export_path.read_bytes()

        noz = float(nozzle_temp_c) if nozzle_temp_c is not None else (metrics["nozzle_temp_c"] or prof["nozzle_default_c"])
        bed = float(bed_temp_c) if bed_temp_c is not None else (metrics["bed_temp_c"] or prof["bed_default_c"])
        return {
            "ok": True,
            "stl": stl_info.to_dict(),
            "slicer": "BambuStudio-CLI",
            "printer_model": metrics["printer_model"],
            "material": material,
            "nozzle_temp_c": noz,
            "bed_temp_c": bed,
            "total_layers": metrics["total_layers"],
            "estimated_time_str": metrics["estimated_time_str"],
            "filament_mass_g": metrics["filament_mass_g"],
            "print_time_min": metrics["print_time_min"],
            "support_blocks": metrics["support_blocks"],
            "support_mass_g": metrics["support_mass_g"],
            "zero_support_ok": metrics["support_blocks"] == 0 and metrics["support_mass_g"] == 0.0,
            "threemf_bytes": len(threemf_bytes),
            "threemf_sha256": hashlib.sha256(threemf_bytes).hexdigest(),
            "temp_gcode_cleaned": out_3mf is None,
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
        self.chamber_light = "off"
        self.uploaded_files: list[str] = []
        self.active_job: dict[str, Any] | None = None
        self.history: list[str] = ["idle"]

    def status(self) -> dict[str, Any]:
        return {
            "backend": self.name,
            "state": self.state,
            "gcode_state": self.state.upper(),
            "chamber_light_mode": self.chamber_light,
            "progress_pct": self.progress_pct,
            "uploaded_files": list(self.uploaded_files),
            "active_stl": self.active_job["stl_path"] if self.active_job else None,
            "history": list(self.history),
            "physical_printer_connected": False,
            "honesty_notice": HONESTY_NOTICE_OFFLINE,
        }

    def send_command(self, action: str) -> dict[str, Any]:
        if action not in ALLOWED_PRINTER_COMMANDS:
            raise ValueError(f"Unsupported printer command {action!r}")
        before_light = self.chamber_light
        if action == "chamber_light_on":
            self.chamber_light = "on"
        elif action == "chamber_light_off":
            self.chamber_light = "off"
        elif action == "chamber_light_toggle":
            self.chamber_light = "off" if self.chamber_light == "on" else "on"
        elif action == "pause":
            self.state = "paused"
            self.history.append("paused")
        elif action == "resume":
            self.state = "printing"
            self.history.append("printing")
        elif action == "stop":
            return self.emergency_stop()
        return {
            "ok": True,
            "executed_live": False,
            "backend": self.name,
            "action": action,
            "state": self.state,
            "chamber_light_before": before_light,
            "chamber_light_after": self.chamber_light,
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


class PrusaLinkBackend:
    """Pure-stdlib urllib REST client for PrusaLink LAN printers (X-Api-Key from RWC_PRUSALINK_API_KEY)."""

    name = "prusalink"

    def __init__(self, base_url: str, *, timeout_s: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        api_key = os.environ.get("RWC_PRUSALINK_API_KEY", "").strip()
        if api_key:
            headers["X-Api-Key"] = api_key
        if extra:
            headers.update(extra)
        return headers

    def _req(self, method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(url, data=body, method=method, headers=self._headers(headers))
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip().startswith("{") else {"raw": raw, "http_status": resp.status}
        except urllib.error.URLError as exc:
            raise RuntimeError(redact_secrets(f"PrusaLink request {method} {path} failed: {exc}")) from exc

    def status(self) -> dict[str, Any]:
        info = self._req("GET", "/api/v1/status")
        return {
            "backend": self.name,
            "base_url": self.base_url,
            "api_key_configured": bool(os.environ.get("RWC_PRUSALINK_API_KEY", "").strip()),
            "status": info,
        }

    def upload_and_start(self, job: dict[str, Any], gcode_bytes: bytes, *, mode: str) -> dict[str, Any]:
        verdict = enforce_print_safety_gate(job, mode=mode)
        filename = f"{Path(job['stl_path']).stem}.gcode"
        encoded = urllib.parse.quote(filename, safe="")
        res = self._req(
            "PUT",
            f"/api/v1/files/local/{encoded}",
            body=gcode_bytes,
            headers={
                "Content-Type": "text/x.gcode",
                "Print-After-Upload": "?1",
                "Overwrite": "?1",
            },
        )
        return {
            "ok": True,
            "executed_live": True,
            "backend": self.name,
            "uploaded_filename": filename,
            "upload_and_print_response": res,
            "safety_verdict": verdict.to_dict(),
        }

    def emergency_stop(self) -> dict[str, Any]:
        res = self._req("DELETE", "/api/v1/job")
        return {"ok": True, "executed_live": True, "backend": self.name, "response": res}


def _mqtt_encode_len(length: int) -> bytes:
    out = bytearray()
    while True:
        b = length % 128
        length //= 128
        if length > 0:
            b |= 0x80
        out.append(b)
        if length == 0:
            break
    return bytes(out)


def _mqtt_encode_str(text: str) -> bytes:
    raw = text.encode("utf-8")
    return struct.pack("!H", len(raw)) + raw


def _tls_recv_exact(sock: ssl.SSLSocket, n: int, deadline: float) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        rem = deadline - time.monotonic()
        if rem <= 0:
            raise TimeoutError("Timed out reading Bambu LAN MQTT TLS stream")
        sock.settimeout(rem)
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("Bambu LAN MQTT broker closed connection")
        buf.extend(chunk)
    return bytes(buf)


def _mqtt_read_packet(sock: ssl.SSLSocket, deadline: float) -> tuple[int, bytes]:
    hdr = _tls_recv_exact(sock, 1, deadline)[0]
    mult = 1
    length = 0
    for _ in range(4):
        b = _tls_recv_exact(sock, 1, deadline)[0]
        length += (b & 0x7F) * mult
        if (b & 0x80) == 0:
            break
        mult *= 128
    payload = _tls_recv_exact(sock, length, deadline) if length > 0 else b""
    return hdr, payload


def build_bambu_command_payload(action: str, *, sequence_id: str = "1") -> dict[str, Any]:
    """Build canonical Bambu Lab MQTT JSON request payload for safe native commands."""
    if action == "chamber_light_on":
        return {
            "system": {
                "sequence_id": sequence_id,
                "command": "ledctrl",
                "led_node": "chamber_light",
                "led_mode": "on",
                "led_on_time": 500,
                "led_off_time": 500,
                "loop_times": 1,
                "interval_time": 1000,
            }
        }
    if action == "chamber_light_off":
        return {
            "system": {
                "sequence_id": sequence_id,
                "command": "ledctrl",
                "led_node": "chamber_light",
                "led_mode": "off",
                "led_on_time": 500,
                "led_off_time": 500,
                "loop_times": 1,
                "interval_time": 1000,
            }
        }
    if action in ("pause", "resume", "stop"):
        return {"print": {"sequence_id": sequence_id, "command": action}}
    raise ValueError(f"Unsupported Bambu MQTT action {action!r}")


def parse_bambu_report(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize raw Bambu Lab MQTT `print` telemetry dict into canonical RWC fields."""
    hms = raw.get("hms") if isinstance(raw.get("hms"), list) else []
    lights = raw.get("lights_report") if isinstance(raw.get("lights_report"), list) else []
    chamber_light_mode = "unknown"
    for item in lights:
        if isinstance(item, dict) and str(item.get("node") or "") == "chamber_light":
            mode = str(item.get("mode") or "").strip().lower()
            if mode in ("on", "off", "flashing"):
                chamber_light_mode = mode
            break

    ams_slots: list[dict[str, Any]] = []
    ams_humidity_raw: Any = None
    ams_obj = raw.get("ams")
    if isinstance(ams_obj, dict):
        units = ams_obj.get("ams") if isinstance(ams_obj.get("ams"), list) else []
        for unit in units:
            if not isinstance(unit, dict):
                continue
            if ams_humidity_raw is None and unit.get("humidity_raw") is not None:
                ams_humidity_raw = unit.get("humidity_raw")
            elif ams_humidity_raw is None and unit.get("humidity") is not None:
                ams_humidity_raw = unit.get("humidity")
            trays = unit.get("tray") if isinstance(unit.get("tray"), list) else []
            for tray in trays:
                if not isinstance(tray, dict):
                    continue
                ttype = str(tray.get("tray_type") or "").strip()
                if not ttype:
                    continue
                ams_slots.append(
                    {
                        "id": str(tray.get("id") or ""),
                        "material": ttype,
                        "color": str(tray.get("tray_color") or ""),
                        "remain_pct": tray.get("remain"),
                    }
                )

    return {
        "gcode_state": raw.get("gcode_state"),
        "nozzle_temp_c": raw.get("nozzle_temper"),
        "nozzle_target_c": raw.get("nozzle_target_temper"),
        "bed_temp_c": raw.get("bed_temper"),
        "bed_target_c": raw.get("bed_target_temper"),
        "chamber_temp_c": raw.get("chamber_temper"),
        "mc_percent": raw.get("mc_percent"),
        "layer_num": raw.get("layer_num"),
        "total_layer_num": raw.get("total_layer_num"),
        "subtask_name": raw.get("subtask_name"),
        "wifi_signal": raw.get("wifi_signal"),
        "chamber_light_mode": chamber_light_mode,
        "ams_humidity_raw": ams_humidity_raw,
        "ams_slots": ams_slots,
        "hms_count": len(hms),
        "hms": hms,
    }


class _MinimalBambuMqttTls:
    """Pure-stdlib MQTT 3.1.1 over TLS client for Bambu Lab LAN & Cloud brokers."""

    def __init__(
        self,
        host: str,
        password: str,
        *,
        username: str = "bblp",
        port: int = 8883,
        timeout_s: float = 10.0,
        verify_tls: bool = False,
        cafile: str | None = None,
    ) -> None:
        self.host = host
        self.username = username
        self.password = password
        self.port = port
        self.timeout_s = timeout_s
        self.verify_tls = verify_tls
        self.cafile = cafile
        self.sock: ssl.SSLSocket | None = None
        self._pid = 1

    def connect(self) -> None:
        raw = socket.create_connection((self.host, self.port), timeout=self.timeout_s)
        if self.verify_tls:
            ctx = ssl.create_default_context(cafile=self.cafile)
            ctx.check_hostname = True
            ctx.verify_mode = ssl.CERT_REQUIRED
        else:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        self.sock = ctx.wrap_socket(raw, server_hostname=self.host)
        expected_fp = os.environ.get("RWC_BAMBU_CERT_SHA256", "").strip().lower().replace(":", "")
        if expected_fp and not self.verify_tls:
            der = self.sock.getpeercert(binary_form=True)
            if not der:
                self.close()
                raise RuntimeError("Bambu LAN peer presented no TLS certificate for SHA-256 pinning")
            actual_fp = hashlib.sha256(der).hexdigest().lower()
            if actual_fp != expected_fp:
                self.close()
                raise RuntimeError(
                    f"Bambu LAN TLS certificate fingerprint mismatch (expected {expected_fp[:12]}..., got {actual_fp[:12]}...)"
                )
        cid = f"rwc-print-{int(time.time()) % 100000}"
        vh = _mqtt_encode_str("MQTT") + bytes([0x04, 0xC2]) + struct.pack("!H", 30)
        pl = _mqtt_encode_str(cid) + _mqtt_encode_str(self.username) + _mqtt_encode_str(self.password)
        self.sock.sendall(bytes([0x10]) + _mqtt_encode_len(len(vh) + len(pl)) + vh + pl)
        hdr, body = _mqtt_read_packet(self.sock, time.monotonic() + self.timeout_s)
        if (hdr >> 4) != 2 or len(body) < 2 or body[1] != 0:
            rc = body[1] if len(body) >= 2 else -1
            raise RuntimeError(f"Bambu MQTT CONNACK rejected (rc={rc})")

    def subscribe(self, topic: str) -> None:
        assert self.sock is not None
        pid = self._pid
        self._pid += 1
        body = struct.pack("!H", pid) + _mqtt_encode_str(topic) + bytes([0x00])
        self.sock.sendall(bytes([0x82]) + _mqtt_encode_len(len(body)) + body)
        dl = time.monotonic() + self.timeout_s
        while True:
            hdr, _ = _mqtt_read_packet(self.sock, dl)
            if (hdr >> 4) == 9:
                return

    def publish(self, topic: str, payload: dict[str, Any]) -> None:
        assert self.sock is not None
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        body = _mqtt_encode_str(topic) + raw
        self.sock.sendall(bytes([0x30]) + _mqtt_encode_len(len(body)) + body)

    def _read_publish_json(self, deadline: float) -> dict[str, Any] | None:
        assert self.sock is not None
        rem = deadline - time.monotonic()
        if rem <= 0:
            return None
        r, _, _ = select.select([self.sock], [], [], min(rem, 0.5))
        if not r:
            return None
        hdr, payload = _mqtt_read_packet(self.sock, deadline)
        if (hdr >> 4) != 3 or len(payload) < 2:
            return None
        tlen = struct.unpack("!H", payload[:2])[0]
        idx = 2 + tlen + (2 if ((hdr >> 1) & 0x03) > 0 else 0)
        try:
            parsed = json.loads(payload[idx:].decode("utf-8", errors="ignore"))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None

    def fetch_report(self, serial: str, *, wait_s: float = 5.0) -> dict[str, Any]:
        assert self.sock is not None
        self.subscribe(f"device/{serial}/report")
        self.publish(f"device/{serial}/request", {"pushing": {"sequence_id": "1", "command": "pushall"}})
        merged: dict[str, Any] = {}
        dl = time.monotonic() + wait_s
        while time.monotonic() < dl:
            msg = self._read_publish_json(dl)
            if msg is None:
                if merged.get("nozzle_temper") is not None:
                    break
                continue
            if isinstance(msg.get("print"), dict):
                merged.update(msg["print"])
                if (
                    merged.get("nozzle_temper") is not None
                    and merged.get("bed_temper") is not None
                    and "hms" in merged
                ):
                    break
        return merged

    def send_command_and_wait(
        self,
        serial: str,
        payload: dict[str, Any],
        *,
        expected_key: str,
        wait_s: float = 4.0,
    ) -> dict[str, Any]:
        """Publish a native command and capture any immediate ACK, err_code, and telemetry delta."""
        assert self.sock is not None
        self.subscribe(f"device/{serial}/report")
        self.publish(f"device/{serial}/request", payload)
        ack: dict[str, Any] | None = None
        merged_print: dict[str, Any] = {}
        dl = time.monotonic() + wait_s
        while time.monotonic() < dl:
            msg = self._read_publish_json(dl)
            if msg is None:
                if ack is not None:
                    break
                continue
            if isinstance(msg.get("print"), dict):
                merged_print.update(msg["print"])
            section = msg.get(expected_key)
            if isinstance(section, dict) and (
                "result" in section or "err_code" in section or "reason" in section
            ):
                ack = section
                if expected_key == "print" or merged_print.get("lights_report") is not None:
                    break
        return {"ack": ack, "print_delta": merged_print}

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.sendall(bytes([0xE0, 0x00]))
            except Exception:
                pass
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None


class _ImplicitFtpTlsReuse(ftplib.FTP_TLS):
    """Implicit FTPS (:990) with TLS session reuse required by Bambu Lab LAN printers."""

    def connect(self, host: str = "", port: int = 990, timeout: float = 15.0, source_address: Any = None) -> str:
        if host:
            self.host = host
        if port:
            self.port = port
        self.timeout = timeout
        sock = socket.create_connection((self.host, self.port), self.timeout, source_address)
        self.af = sock.family
        self.sock = self.context.wrap_socket(sock, server_hostname=self.host)
        self.file = self.sock.makefile("r", encoding=self.encoding)
        self.welcome = self.getresp()
        return self.welcome

    def ntransfercmd(self, cmd: str, rest: Any = None) -> tuple[Any, Any]:
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            session = getattr(self.sock, "session", None)
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=session)
        return conn, size


class BambuLanBackend:
    """Pure-stdlib Bambu Lab LAN-mode FTPS/MQTT backend (dry-run by default; live=True uses stdlib TLS MQTT/FTPS)."""

    name = "bambu-lan"

    def __init__(
        self,
        host: str = "",
        serial: str = "",
        *,
        live: bool = False,
        mqtt_port: int = 8883,
        ftps_port: int = 990,
        url_scheme: str = "ftp",
        ams_slot: int = -1,
        env_file: Path | None = None,
    ) -> None:
        self.env_file = env_file if env_file is not None else Path.home() / ".rwc-printer.env"
        file_cfg = load_secure_env_file(self.env_file) if self.env_file.exists() else {}
        self.host = (host or os.environ.get("RWC_BAMBU_HOST") or file_cfg.get("RWC_BAMBU_HOST") or "192.168.1.50").strip()
        self.serial = (serial or os.environ.get("RWC_BAMBU_SERIAL") or file_cfg.get("RWC_BAMBU_SERIAL") or "00M00A000000000").strip()
        self.live = live
        self.mqtt_port = mqtt_port
        self.ftps_port = ftps_port
        self.url_scheme = url_scheme
        self.ams_slot = ams_slot

    def _access_code(self) -> str:
        code = os.environ.get("RWC_BAMBU_ACCESS_CODE", "").strip()
        if not code and self.env_file.exists():
            code = load_secure_env_file(self.env_file).get("RWC_BAMBU_ACCESS_CODE", "").strip()
        if not code:
            raise RuntimeError("RWC_BAMBU_ACCESS_CODE env var (or chmod 600 ~/.rwc-printer.env) is required for live Bambu LAN transport")
        return code

    def status(self) -> dict[str, Any]:
        has_code = bool(os.environ.get("RWC_BAMBU_ACCESS_CODE", "").strip())
        base = {
            "backend": self.name,
            "host": self.host,
            "serial": self.serial,
            "ftps_endpoint": f"ftps://{self.host}:{self.ftps_port}",
            "mqtt_endpoint": f"mqtts://{self.host}:{self.mqtt_port}",
            "mqtt_request_topic": f"device/{self.serial}/request",
            "mqtt_report_topic": f"device/{self.serial}/report",
            "access_code_configured": has_code,
        }
        if not self.live:
            base.update({
                "live_transport_status": "dry_run_builder_only",
                "live_transport_note": (
                    "Dry-run payload builder mode; pass --bambu-live (live=True) with RWC_BAMBU_ACCESS_CODE "
                    "to connect directly over pure-stdlib TLS MQTT (:8883) and Implicit FTPS (:990)."
                ),
                "honesty_notice": HONESTY_NOTICE_OFFLINE,
            })
            return base
        client = _MinimalBambuMqttTls(self.host, self._access_code(), port=self.mqtt_port)
        client.connect()
        try:
            raw = client.fetch_report(self.serial)
        finally:
            client.close()
        parsed = parse_bambu_report(raw)
        base.update({
            "live_transport_status": "live_connected",
            "physical_printer_connected": True,
            **parsed,
        })
        return base

    def build_lan_plan(self, job: dict[str, Any], filename: str) -> dict[str, Any]:
        url_map = {
            "ftp": f"ftp://{filename}",
            "sdcard": f"file:///sdcard/{filename}",
            "mnt-sdcard": f"file:///mnt/sdcard/{filename}",
        }
        print_url = url_map.get(self.url_scheme, f"ftp://{filename}")
        return {
            "ftps_upload": {
                "url": f"ftps://{self.host}:{self.ftps_port}/{filename}",
                "username": "bblp",
                "password_env_var": "RWC_BAMBU_ACCESS_CODE",
            },
            "mqtt_command": {
                "broker": f"mqtts://{self.host}:{self.mqtt_port}",
                "topic": f"device/{self.serial}/request",
                "payload": {
                    "print": {
                        "sequence_id": "1",
                        "command": "project_file",
                        "param": "Metadata/plate_1.gcode",
                        "file": filename,
                        "subtask_id": "0",
                        "url": print_url,
                        "timelapse": False,
                        "bed_leveling": True,
                        "flow_cali": False,
                        "vibration_cali": False,
                        "use_ams": self.ams_slot >= 0,
                        "ams_mapping": [self.ams_slot] if self.ams_slot >= 0 else [],
                    }
                },
            },
            "note": (
                "Pure-stdlib Bambu LAN FTPS+MQTT payload; executed live only when live=True (--bambu-live)."
            ),
        }

    def upload_and_start(self, job: dict[str, Any], gcode_bytes: bytes, *, mode: str) -> dict[str, Any]:
        verdict = enforce_print_safety_gate(job, mode=mode)
        ext = ".gcode.3mf" if gcode_bytes.startswith(b"PK") else ".gcode"
        filename = f"{Path(job['stl_path']).stem}{ext}"
        plan = self.build_lan_plan(job, filename)
        if not self.live:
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
        code = self._access_code()
        # 1. Verify printer idle over live TLS MQTT before uploading or starting
        client = _MinimalBambuMqttTls(self.host, code, port=self.mqtt_port)
        client.connect()
        try:
            raw = client.fetch_report(self.serial)
            state = str(raw.get("gcode_state") or "").upper()
            if state not in ("IDLE", "FINISH", "FAILED", ""):
                raise RuntimeError(f"Bambu LAN safety block: printer state is {state!r}, not IDLE/FINISH")
            # 2. Upload payload over Implicit FTPS (:990) with TLS session reuse
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            ftp = _ImplicitFtpTlsReuse(context=ctx)
            ftp.connect(self.host, self.ftps_port, timeout=20.0)
            ftp.login("bblp", code)
            ftp.prot_p()
            import io as _io
            ftp.storbinary(f"STOR {filename}", _io.BytesIO(gcode_bytes))
            ftp.quit()
            # 3. Publish project_file start command over TLS MQTT
            client.publish(f"device/{self.serial}/request", plan["mqtt_command"]["payload"])
        finally:
            client.close()
        return {
            "ok": True,
            "executed_live": True,
            "backend": self.name,
            "uploaded_filename": filename,
            "payload_bytes": len(gcode_bytes),
            "lan_request_plan": plan,
            "safety_verdict": verdict.to_dict(),
        }

    def send_command(self, action: str) -> dict[str, Any]:
        if action not in ALLOWED_PRINTER_COMMANDS:
            raise ValueError(f"Unsupported printer command {action!r}")
        if action == "stop":
            return self.emergency_stop()
        resolved_action = action
        before_light = "unknown"
        if not self.live:
            dry_act = "chamber_light_on" if action == "chamber_light_toggle" else action
            payload = build_bambu_command_payload(dry_act)
            return {
                "ok": True,
                "executed_live": False,
                "backend": self.name,
                "action": action,
                "mqtt_command": {"topic": f"device/{self.serial}/request", "payload": payload},
                "honesty_notice": HONESTY_NOTICE_OFFLINE,
            }
        client = _MinimalBambuMqttTls(self.host, self._access_code(), port=self.mqtt_port)
        client.connect()
        try:
            if action == "chamber_light_toggle":
                before_raw = client.fetch_report(self.serial, wait_s=3.0)
                before_light = parse_bambu_report(before_raw)["chamber_light_mode"]
                resolved_action = "chamber_light_off" if before_light == "on" else "chamber_light_on"
            payload = build_bambu_command_payload(resolved_action)
            expected_key = "system" if resolved_action.startswith("chamber_light_") else "print"
            reply = client.send_command_and_wait(self.serial, payload, expected_key=expected_key, wait_s=4.0)
            after_light = parse_bambu_report(reply["print_delta"])["chamber_light_mode"] if reply["print_delta"] else "unknown"
            if resolved_action.startswith("chamber_light_"):
                expected_light = "on" if resolved_action == "chamber_light_on" else "off"
                if after_light != expected_light:
                    time.sleep(0.5)
                    follow_raw = client.fetch_report(self.serial, wait_s=3.0)
                    settled_light = parse_bambu_report(follow_raw)["chamber_light_mode"]
                    if settled_light != "unknown":
                        after_light = settled_light
        finally:
            client.close()
        ack = reply.get("ack")
        err_code = ack.get("err_code") if isinstance(ack, dict) else None
        rejected = bool(
            isinstance(ack, dict)
            and (
                str(ack.get("result") or "").upper() in ("FAILED", "FAIL", "ERROR")
                or (err_code not in (None, 0, "0"))
            )
        )
        return {
            "ok": not rejected,
            "executed_live": True,
            "backend": self.name,
            "action": action,
            "resolved_action": resolved_action,
            "chamber_light_before": before_light,
            "chamber_light_after": after_light,
            "mqtt_ack": ack,
            "firmware_rejected": rejected,
            "err_code": err_code,
        }

    def emergency_stop(self) -> dict[str, Any]:
        payload = {"print": {"sequence_id": "0", "command": "stop"}}
        if not self.live:
            return {
                "ok": True,
                "executed_live": False,
                "backend": self.name,
                "mqtt_command": {"topic": f"device/{self.serial}/request", "payload": payload},
                "note": "Dry-run stop payload only; pass --bambu-live to publish over TLS MQTT.",
            }
        client = _MinimalBambuMqttTls(self.host, self._access_code(), port=self.mqtt_port)
        client.connect()
        try:
            client.publish(f"device/{self.serial}/request", payload)
        finally:
            client.close()
        return {
            "ok": True,
            "executed_live": True,
            "backend": self.name,
            "mqtt_command": {"topic": f"device/{self.serial}/request", "payload": payload},
        }


class BambuCloudBackend:
    """Pure-stdlib CA-verified Bambu Lab Cloud MQTT backend (cross-LAN, zero GUI).

    Reads credentials from environment variables (`RWC_BAMBU_CLOUD_UID`,
    `RWC_BAMBU_CLOUD_TOKEN`, `RWC_BAMBU_SERIAL`, `RWC_BAMBU_REGION`) or an
    owner-only (`chmod 600`) env file (`~/.rwc-bambu-cloud.env`).
    """

    name = "bambu-cloud"

    def __init__(
        self,
        *,
        region: str | None = None,
        uid: str | None = None,
        serial: str | None = None,
        live: bool = False,
        mqtt_host: str | None = None,
        mqtt_port: int = 8883,
        verify_tls: bool = True,
        cafile: str | None = None,
        env_file: Path | None = None,
    ) -> None:
        self.env_file = env_file if env_file is not None else Path.home() / ".rwc-bambu-cloud.env"
        file_cfg = load_secure_env_file(self.env_file) if self.env_file.exists() else {}
        reg = (region or os.environ.get("RWC_BAMBU_REGION") or file_cfg.get("RWC_BAMBU_REGION") or "cn").strip().lower()
        if reg not in BAMBU_CLOUD_REGIONS:
            raise ValueError(f"Unsupported Bambu Cloud region {reg!r}; expected one of {tuple(BAMBU_CLOUD_REGIONS)}")
        self.region = reg
        default_host, self.api_base = BAMBU_CLOUD_REGIONS[reg]
        self.mqtt_host = (mqtt_host or os.environ.get("RWC_BAMBU_MQTT_HOST") or default_host).strip()
        self.mqtt_port = int(mqtt_port)
        self.uid = (uid or os.environ.get("RWC_BAMBU_CLOUD_UID") or file_cfg.get("RWC_BAMBU_CLOUD_UID") or "").strip()
        self.serial = (serial or os.environ.get("RWC_BAMBU_SERIAL") or file_cfg.get("RWC_BAMBU_SERIAL") or "").strip()
        self.printer_name = (
            os.environ.get("RWC_BAMBU_PRINTER_NAME") or file_cfg.get("RWC_BAMBU_PRINTER_NAME") or "Bambu Cloud Printer"
        ).strip()
        self.live = bool(live)
        self.verify_tls = bool(verify_tls)
        self.cafile = cafile

    def _token(self) -> str:
        tok = os.environ.get("RWC_BAMBU_CLOUD_TOKEN", "").strip()
        if not tok and self.env_file.exists():
            tok = load_secure_env_file(self.env_file).get("RWC_BAMBU_CLOUD_TOKEN", "").strip()
        if not tok:
            raise RuntimeError(
                "RWC_BAMBU_CLOUD_TOKEN is required for live Bambu Cloud MQTT. "
                "Run: python3 software/organ-loop/bambu_cloud_login.py --region cn"
            )
        return tok

    def _require_ids(self) -> tuple[str, str]:
        if not self.uid or not self.serial:
            raise RuntimeError(
                "RWC_BAMBU_CLOUD_UID and RWC_BAMBU_SERIAL are required for live Bambu Cloud MQTT. "
                "Run: python3 software/organ-loop/bambu_cloud_login.py --region cn"
            )
        return self.uid, self.serial

    def _connect_client(self) -> _MinimalBambuMqttTls:
        uid, _ = self._require_ids()
        username = uid if uid.startswith("u_") else f"u_{uid}"
        client = _MinimalBambuMqttTls(
            self.mqtt_host,
            self._token(),
            username=username,
            port=self.mqtt_port,
            verify_tls=self.verify_tls,
            cafile=self.cafile,
        )
        client.connect()
        return client

    def status(self) -> dict[str, Any]:
        has_token = False
        try:
            has_token = bool(self._token())
        except RuntimeError:
            has_token = False
        serial_redacted = f"...{self.serial[-4:]}" if len(self.serial) >= 4 else "(unset)"
        base: dict[str, Any] = {
            "backend": self.name,
            "region": self.region,
            "printer_name": self.printer_name,
            "mqtt_endpoint": f"mqtts://{self.mqtt_host}:{self.mqtt_port}",
            "tls_verified": self.verify_tls,
            "serial_suffix": serial_redacted,
            "credentials_configured": bool(has_token and self.uid and self.serial),
        }
        if not self.live:
            base.update(
                {
                    "live_transport_status": "dry_run_builder_only",
                    "physical_printer_connected": False,
                    "live_transport_note": (
                        "Dry-run Bambu Cloud MQTT builder; pass --bambu-live (live=True) with "
                        "~/.rwc-bambu-cloud.env (chmod 600) for real CA-verified TLS MQTT."
                    ),
                    "honesty_notice": HONESTY_NOTICE_OFFLINE,
                }
            )
            return base
        _, serial = self._require_ids()
        client = self._connect_client()
        try:
            raw = client.fetch_report(serial, wait_s=6.0)
        finally:
            client.close()
        parsed = parse_bambu_report(raw)
        base.update(
            {
                "live_transport_status": "live_connected",
                "physical_printer_connected": True,
                "provenance": "LIVE_BAMBU_CLOUD_MQTT",
                **parsed,
            }
        )
        return base

    def send_command(self, action: str) -> dict[str, Any]:
        if action not in ALLOWED_PRINTER_COMMANDS:
            raise ValueError(f"Unsupported printer command {action!r}")
        if action == "stop":
            return self.emergency_stop()
        if not self.live:
            dry_act = "chamber_light_on" if action == "chamber_light_toggle" else action
            payload = build_bambu_command_payload(dry_act)
            return {
                "ok": True,
                "executed_live": False,
                "backend": self.name,
                "region": self.region,
                "action": action,
                "mqtt_command": {"broker": f"mqtts://{self.mqtt_host}:{self.mqtt_port}", "payload": payload},
                "honesty_notice": HONESTY_NOTICE_OFFLINE,
            }
        _, serial = self._require_ids()
        resolved_action = action
        before_light = "unknown"
        client = self._connect_client()
        try:
            if action == "chamber_light_toggle":
                before_raw = client.fetch_report(serial, wait_s=4.0)
                before_light = parse_bambu_report(before_raw)["chamber_light_mode"]
                resolved_action = "chamber_light_off" if before_light == "on" else "chamber_light_on"
            payload = build_bambu_command_payload(resolved_action)
            expected_key = "system" if resolved_action.startswith("chamber_light_") else "print"
            reply = client.send_command_and_wait(serial, payload, expected_key=expected_key, wait_s=4.5)
            after_light = parse_bambu_report(reply["print_delta"])["chamber_light_mode"] if reply["print_delta"] else "unknown"
            if resolved_action.startswith("chamber_light_"):
                expected_light = "on" if resolved_action == "chamber_light_on" else "off"
                if after_light != expected_light:
                    time.sleep(0.5)
                    follow_raw = client.fetch_report(serial, wait_s=3.0)
                    settled_light = parse_bambu_report(follow_raw)["chamber_light_mode"]
                    if settled_light != "unknown":
                        after_light = settled_light
        finally:
            client.close()

        ack = reply.get("ack")
        err_code = ack.get("err_code") if isinstance(ack, dict) else None
        rejected = bool(
            isinstance(ack, dict)
            and (
                str(ack.get("result") or "").upper() in ("FAILED", "FAIL", "ERROR")
                or (err_code not in (None, 0, "0"))
            )
        )
        return {
            "ok": not rejected,
            "executed_live": True,
            "backend": self.name,
            "region": self.region,
            "printer_name": self.printer_name,
            "action": action,
            "resolved_action": resolved_action,
            "chamber_light_before": before_light,
            "chamber_light_after": after_light,
            "mqtt_ack": ack,
            "firmware_rejected": rejected,
            "err_code": err_code,
        }

    def upload_and_start(self, job: dict[str, Any], gcode_bytes: bytes, *, mode: str) -> dict[str, Any]:
        verdict = enforce_print_safety_gate(job, mode=mode)
        raise RuntimeError(
            "Unattended cloud .gcode.3mf upload & print-start is intentionally blocked on bambu-cloud; "
            "use bambu-lan (LAN Only + Developer Mode / rwc-edge + Tailscale) for full unattended print dispatch. "
            f"(safety_verdict_allowed={verdict.allowed})"
        )

    def emergency_stop(self) -> dict[str, Any]:
        payload = {"print": {"sequence_id": "0", "command": "stop"}}
        if not self.live:
            return {
                "ok": True,
                "executed_live": False,
                "backend": self.name,
                "region": self.region,
                "mqtt_command": {"broker": f"mqtts://{self.mqtt_host}:{self.mqtt_port}", "payload": payload},
                "note": "Dry-run stop payload only; pass --bambu-live to publish over CA-verified Cloud TLS MQTT.",
            }
        _, serial = self._require_ids()
        client = self._connect_client()
        try:
            reply = client.send_command_and_wait(serial, payload, expected_key="print", wait_s=3.5)
        finally:
            client.close()
        return {
            "ok": True,
            "executed_live": True,
            "backend": self.name,
            "region": self.region,
            "mqtt_ack": reply.get("ack"),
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
        bambu_slicer: BambuCliSlicerRunner | None = None,
        soul_root: Path | None = None,
    ) -> None:
        if mode not in ALLOWED_PRINTER_MODES:
            raise ValueError(f"Invalid mode {mode!r} (expected one of {ALLOWED_PRINTER_MODES})")
        self.backend: PrinterBackend = backend if backend is not None else MockPrinterBackend()
        self.mode = mode
        self.slicer = slicer if slicer is not None else PrusaSlicerRunner()
        self.bambu_slicer = bambu_slicer if bambu_slicer is not None else BambuCliSlicerRunner()
        self.soul_root = soul_root

    @staticmethod
    def _load_soul_module(module_name: str) -> Any:
        mod_path = HERE.parent / "soul-runtime" / f"{module_name}.py"
        if not mod_path.is_file():
            raise RuntimeError(f"soul-runtime module not found: {mod_path}")
        spec = importlib.util.spec_from_file_location(f"_rwc_{module_name}", mod_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def printer_status(self) -> dict[str, Any]:
        st = self.backend.status()
        st["mode"] = self.mode
        st["prusaslicer_available"] = self.slicer.available
        st["bambu_cli_slicer_available"] = self.bambu_slicer.available
        st["soul_guard_attached"] = self.soul_root is not None
        return st

    def send_command(self, action: str) -> dict[str, Any]:
        """Dispatch a safe non-heating native command (Soul E-STOP checked for all non-stop actions)."""
        act = str(action or "").strip().lower()
        if act not in ALLOWED_PRINTER_COMMANDS:
            raise ValueError(f"Unsupported printer command {act!r}; allowed: {ALLOWED_PRINTER_COMMANDS}")
        if act == "stop":
            return self.emergency_stop()
        if self.soul_root is not None:
            soul_mod = self._load_soul_module("rwc_soul")
            guard = soul_mod.check_guard(self.soul_root, action="work_order_human")
            if not guard.get("allowed"):
                blocked_v = SafetyGateVerdict(
                    allowed=False,
                    mode=self.mode,
                    failed_gates=[f"SOUL_GUARD_DENIED:{guard.get('code')}: {guard.get('reason')}"],
                    checks={"soul_guard": guard},
                )
                raise PrinterSafetyGateError(blocked_v)
        fn = getattr(self.backend, "send_command", None)
        if not callable(fn):
            raise RuntimeError(f"Backend {self.backend.name!r} does not implement native printer_command")
        return fn(act)

    def emergency_stop(self) -> dict[str, Any]:
        """Unconditionally trigger backend emergency stop + zero-IO soul safety_halt."""
        soul_halt = None
        if self.soul_root is not None:
            soul_mod = self._load_soul_module("rwc_soul")
            soul_halt = soul_mod.check_guard(self.soul_root, action="safety_halt")
        res = self.backend.emergency_stop()
        if soul_halt is not None:
            res["soul_safety_halt"] = soul_halt
        return res

    def get_cad_compensation(
        self,
        *,
        printer_model: str,
        material: str,
        axis: str,
        nominal_mm: float,
        nozzle_mm: float = 0.4,
    ) -> dict[str, Any]:
        if self.soul_root is None:
            return {
                "calibrated": False,
                "reason": "no --soul-root configured",
                "axis": axis,
                "nominal_mm": float(nominal_mm),
                "cad_offset_mm": 0.0,
                "compensated_cad_mm": float(nominal_mm),
            }
        met_mod = self._load_soul_module("rwc_metrology")
        return met_mod.compute_compensated_dimension(
            self.soul_root,
            printer_model=printer_model,
            material=material,
            nozzle_mm=nozzle_mm,
            axis=axis,
            nominal_mm=nominal_mm,
        )

    def slice_and_check_stl(self, stl_path: str | Path, *, material: str = "PETG") -> dict[str, Any]:
        if self.backend.name in ("bambu-lan", "bambu-cloud") and self.bambu_slicer.available:
            try:
                return self.bambu_slicer.slice_and_check(stl_path, material=material, timeout_s=25.0)
            except (RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
                if self.slicer.available:
                    res = self.slicer.slice_and_check(stl_path, material=material)
                    res["fallback_from"] = "BambuStudio-CLI"
                    res["fallback_reason"] = redact_secrets(str(exc))[:200]
                    return res
                raise
        if self.slicer.available:
            return self.slicer.slice_and_check(stl_path, material=material)
        if self.bambu_slicer.available:
            return self.bambu_slicer.slice_and_check(stl_path, material=material, timeout_s=25.0)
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
        """Upload & start a print job ONLY if EVERY unbypassable print + soul safety gate passes."""
        verdict = enforce_print_safety_gate(job, mode=self.mode)
        if self.soul_root is not None:
            soul_mod = self._load_soul_module("rwc_soul")
            guard = soul_mod.check_guard(
                self.soul_root,
                action="work_order_device",
                nozzle_temp_c=job.get("nozzle_temp_c"),
                bed_temp_c=job.get("bed_temp_c"),
            )
            if not guard.get("allowed"):
                blocked_v = SafetyGateVerdict(
                    allowed=False,
                    mode=self.mode,
                    failed_gates=[f"SOUL_GUARD_DENIED:{guard.get('code')}: {guard.get('reason')}"],
                    checks=dict(verdict.checks, soul_guard=guard),
                )
                raise PrinterSafetyGateError(blocked_v)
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
    {
        "name": "emergency_stop",
        "description": "Unconditionally trigger printer emergency stop (and zero-IO soul safety_halt when --soul-root is set).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "printer_command",
        "description": "Send a native zero-heat protocol command (chamber_light_on/off/toggle, pause, resume, stop) over Bambu Cloud/LAN MQTT or mock backend (Soul E-STOP guarded).",
        "inputSchema": {
            "type": "object",
            "required": ["action"],
            "properties": {
                "action": {"type": "string", "enum": list(ALLOWED_PRINTER_COMMANDS)},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_cad_compensation",
        "description": "Query calibrated printer/material shrinkage offset from PRINTER_CALIBRATION.json via rwc_metrology.",
        "inputSchema": {
            "type": "object",
            "required": ["printer_model", "material", "axis", "nominal_mm"],
            "properties": {
                "printer_model": {"type": "string"},
                "material": {"type": "string"},
                "nozzle_mm": {"type": "number", "default": 0.4},
                "axis": {"type": "string", "enum": ["outer_xy_mm", "inner_hole_mm", "z_mm"]},
                "nominal_mm": {"type": "number"},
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
            elif name == "emergency_stop":
                out = self.bridge.emergency_stop()
            elif name == "printer_command":
                out = self.bridge.send_command(str(args["action"]))
            elif name == "get_cad_compensation":
                out = self.bridge.get_cad_compensation(
                    printer_model=str(args["printer_model"]),
                    material=str(args["material"]),
                    axis=str(args["axis"]),
                    nominal_mm=float(args["nominal_mm"]),
                    nozzle_mm=float(args.get("nozzle_mm", 0.4)),
                )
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
    if args.backend == "prusalink":
        return PrusaLinkBackend(args.url)
    if args.backend == "bambu-lan":
        return BambuLanBackend(
            args.bambu_host,
            args.bambu_serial,
            live=bool(getattr(args, "bambu_live", False)),
            url_scheme=str(getattr(args, "bambu_url_scheme", "ftp")),
            ams_slot=int(getattr(args, "bambu_ams_slot", -1)),
        )
    if args.backend == "bambu-cloud":
        return BambuCloudBackend(
            region=getattr(args, "bambu_region", None),
            uid=getattr(args, "bambu_uid", None),
            serial=args.bambu_serial if getattr(args, "bambu_serial_explicit", False) else None,
            live=bool(getattr(args, "bambu_live", False)),
        )
    raise ValueError(f"Unsupported backend: {args.backend}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="rwc-print: Safe Printer-MCP bridge for RealWorldClaw.")
    ap.add_argument("--backend", choices=("mock", "moonraker", "octoprint", "prusalink", "bambu-lan", "bambu-cloud"), default="mock")
    ap.add_argument("--mode", choices=ALLOWED_PRINTER_MODES, default="dry-run")
    ap.add_argument("--url", default="http://127.0.0.1:7125", help="Base URL for moonraker, octoprint, or prusalink backend.")
    ap.add_argument("--bambu-host", default=os.environ.get("RWC_BAMBU_HOST", "192.168.1.50"), help="LAN IP for bambu-lan backend.")
    ap.add_argument("--bambu-serial", default=None, help="Serial number for bambu-lan or bambu-cloud backend.")
    ap.add_argument("--bambu-region", choices=("cn", "us", "global"), default=None, help="Bambu Cloud region (cn or us).")
    ap.add_argument("--bambu-uid", default=None, help="Numeric Bambu Cloud user ID for bambu-cloud backend.")
    ap.add_argument("--bambu-live", action="store_true", default=False, help="Enable live pure-stdlib TLS MQTT on bambu-lan or bambu-cloud.")
    ap.add_argument("--bambu-url-scheme", choices=("ftp", "sdcard", "mnt-sdcard"), default="ftp")
    ap.add_argument("--bambu-ams-slot", type=int, default=-1, help="AMS slot index (0=A1, -1=external).")
    ap.add_argument("--soul-root", type=Path, default=None, help="Optional RWC soul runtime dir for check-guard & metrology calibration.")
    ap.add_argument("--material", choices=ALLOWED_MATERIALS, default="PETG")
    ap.add_argument("--status", action="store_true", help="Print backend status.")
    ap.add_argument("--command", choices=ALLOWED_PRINTER_COMMANDS, default=None, help="Execute a safe zero-heat native printer command.")
    ap.add_argument("--slice", type=Path, help="Slice and check an STL with PrusaSlicer or Bambu Studio CLI.")
    ap.add_argument("--plan", type=Path, help="Build a safety-evaluated rwc.print_job.v1 plan without starting.")
    ap.add_argument("--start", type=Path, help="Start a safety-gated print job (requires --mode printer-armed and --bed-cleared-confirmed).")
    ap.add_argument("--bed-cleared-confirmed", action="store_true", default=False, help="Explicit human confirmation that the print bed is physically clear.")
    ap.add_argument("--mcp", action="store_true", help="Run stdio JSON-RPC 2.0 MCP server.")
    ap.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = ap.parse_args(argv)
    args.bambu_serial_explicit = args.bambu_serial is not None
    if args.bambu_serial is None:
        args.bambu_serial = os.environ.get("RWC_BAMBU_SERIAL", "00M00A000000000")

    bridge = PrinterBridge(_make_backend(args), mode=args.mode, soul_root=args.soul_root)

    if args.mcp:
        OrganPrinterMcpServer(bridge).serve_stdio()
        return 0

    if args.status:
        out = bridge.printer_status()
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    if args.command:
        out = bridge.send_command(args.command)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0 if out.get("ok") else 1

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
