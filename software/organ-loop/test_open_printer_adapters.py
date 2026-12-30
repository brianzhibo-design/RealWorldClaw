#!/usr/bin/env python3
"""Pure-stdlib unittest suite for Open-Source 3D Printer Protocol Adapters & RealWorld Router Fleet Integration.

Starts real local loopback `http.server` mock servers simulating:
  - Klipper / Moonraker
  - OctoPrint
  - PrusaLink v1

Verifies:
  1. Normalized telemetry (`nozzle_temp_c`, `bed_temp_c`, `state`, `progress_pct`, `webcam_url`) across all 3 protocols.
  2. G-code thermal & XYZ build-volume safety validator (rejects M109 S290 / M190 S120 / out-of-bounds XYZ; accepts PLA/PETG).
  3. Explicit actuation gate for E-STOP / cancel / pause (refuses without confirmation, succeeds with confirmation, lock-free E-STOP).
  4. Strict URL / SSRF guard (blocks metadata `169.254.169.254`, `file://`, creds-in-URL, redirects, non-opted-in LAN/HTTPS).
  5. Secret redaction (API keys / Bearer tokens never echoed in telemetry, repr, or errors).
  6. `open_printer_fleet.py` integration into `RealWorld Router` (`local_first` 3DP route wins with `quote_source == "local_edge"`).
  7. CLI execution for `status` and `validate-gcode`.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
ROUTER_DIR = HERE.parent / "realworld-router"
for _p in (HERE, ROUTER_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from open_printer_adapters import (  # noqa: E402
    CONFIRM_CANCEL,
    CONFIRM_ESTOP,
    CONFIRM_PAUSE,
    ActuationGateError,
    MoonrakerAdapter,
    OctoPrintAdapter,
    PrinterAdapterError,
    PrusaLinkAdapter,
    SafetyLimits,
    UnsafeUrlError,
    validate_gcode_safety,
    validate_printer_url,
)
from open_printer_fleet import (  # noqa: E402
    build_local_printer_manifest,
    register_open_printer_fleet,
)
from plugin_registry import PluginValidationError, clear_plugin_manifests  # noqa: E402
from router import NODE0_FULL_ASSEMBLY_PRESET, RealWorldRouter  # noqa: E402


class _MockServerHarness:
    """Reusable local loopback ThreadingHTTPServer with request capture and custom route handler."""

    def __init__(self, route_fn: Any) -> None:
        self.route_fn = route_fn
        self.requests: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        harness = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def _handle(self, method: str) -> None:
                content_len = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(content_len) if content_len > 0 else b""
                parsed_body: Any = None
                if raw_body:
                    try:
                        parsed_body = json.loads(raw_body.decode("utf-8"))
                    except json.JSONDecodeError:
                        parsed_body = raw_body.decode("utf-8", errors="replace")

                record = {
                    "method": method,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": parsed_body,
                }
                with harness._lock:
                    harness.requests.append(record)

                status, payload, extra_headers = harness.route_fn(record)
                self.send_response(status)
                for hk, hv in (extra_headers or {}).items():
                    self.send_header(hk, hv)
                if status == 204 or payload is None:
                    self.end_headers()
                    return
                data = json.dumps(payload).encode("utf-8") if isinstance(payload, (dict, list)) else str(payload).encode("utf-8")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                self._handle("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._handle("POST")

            def do_PUT(self) -> None:  # noqa: N802
                self._handle("PUT")

            def do_DELETE(self) -> None:  # noqa: N802
                self._handle("DELETE")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _MockServerHarness:
        self.thread.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3.0)


class TestOpenPrinterAdapters(unittest.TestCase):
    def setUp(self) -> None:
        clear_plugin_manifests()

    def tearDown(self) -> None:
        clear_plugin_manifests()

    # ------------------------------------------------------------------
    # 1. Normalized Telemetry Across Moonraker, OctoPrint, and PrusaLink
    # ------------------------------------------------------------------

    def test_moonraker_normalized_telemetry_and_webcam_discovery(self) -> None:
        def routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            if req["path"].startswith("/printer/objects/query"):
                return (
                    200,
                    {
                        "result": {
                            "status": {
                                "extruder": {"temperature": 212.4, "target": 215.0},
                                "heater_bed": {"temperature": 60.2, "target": 60.0},
                                "print_stats": {"state": "printing", "filename": "node0_shell.gcode"},
                                "virtual_sdcard": {"progress": 0.425, "is_active": True},
                                "display_status": {"progress": 0.425, "message": "Printing"},
                            }
                        }
                    },
                    {},
                )
            if req["path"] == "/server/webcams/list":
                return (
                    200,
                    {
                        "result": {
                            "webcams": [
                                {"name": "Disabled Cam", "enabled": False, "snapshot_url": "/off/?snap"},
                                {"name": "Fab-0 Front", "enabled": True, "snapshot_url": "/webcam/?action=snapshot"},
                            ]
                        }
                    },
                    {},
                )
            return 404, {"error": "not found"}, {}

        with _MockServerHarness(routes) as srv:
            adapter = MoonrakerAdapter(srv.base_url)
            telem = adapter.get_telemetry()
            self.assertEqual(telem.protocol, "moonraker")
            self.assertEqual(telem.state, "printing")
            self.assertEqual(telem.nozzle_temp_c, 212.4)
            self.assertEqual(telem.nozzle_target_c, 215.0)
            self.assertEqual(telem.bed_temp_c, 60.2)
            self.assertEqual(telem.bed_target_c, 60.0)
            self.assertEqual(telem.progress_pct, 42.5)
            self.assertEqual(telem.job_name, "node0_shell.gcode")
            self.assertEqual(telem.webcam_url, f"{srv.base_url}/webcam/?action=snapshot")
            self.assertEqual(telem.safety_alerts, [])
            self.assertTrue(any("extruder&heater_bed&print_stats&virtual_sdcard&display_status" in r["path"] for r in srv.requests))

    def test_octoprint_normalized_telemetry_auth_and_no_secret_leak(self) -> None:
        secret_key = "octo-super-secret-key-98765"

        def routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            if req["headers"].get("x-api-key") != secret_key:
                return 403, {"error": "Invalid API key"}, {}
            if req["path"] == "/api/printer":
                return (
                    200,
                    {
                        "temperature": {
                            "tool0": {"actual": 205.5, "target": 210.0},
                            "bed": {"actual": 58.9, "target": 60.0},
                        },
                        "state": {"text": "Printing", "flags": {"printing": True}},
                    },
                    {},
                )
            if req["path"] == "/api/job":
                return (
                    200,
                    {
                        "job": {"file": {"name": "servo_horn.gcode"}},
                        "progress": {"completion": 63.4},
                        "state": "Printing",
                    },
                    {},
                )
            if req["path"] == "/api/settings":
                return (
                    200,
                    {
                        "webcam": {
                            "webcamEnabled": True,
                            "snapshotUrl": "/webcam/?action=snapshot",
                        }
                    },
                    {},
                )
            return 404, {"error": "not found"}, {}

        with _MockServerHarness(routes) as srv:
            adapter = OctoPrintAdapter(srv.base_url, api_key=secret_key)
            telem = adapter.get_telemetry()
            self.assertEqual(telem.protocol, "octoprint")
            self.assertEqual(telem.state, "printing")
            self.assertEqual(telem.nozzle_temp_c, 205.5)
            self.assertEqual(telem.bed_temp_c, 58.9)
            self.assertEqual(telem.progress_pct, 63.4)
            self.assertEqual(telem.job_name, "servo_horn.gcode")
            self.assertEqual(telem.webcam_url, f"{srv.base_url}/webcam/?action=snapshot")

            # Secret must never be echoed in telemetry, repr, or raised errors
            self.assertNotIn(secret_key, json.dumps(telem.to_dict()))
            self.assertNotIn(secret_key, repr(adapter))

            bad_adapter = OctoPrintAdapter(srv.base_url, api_key="wrong-secret-token-xyz")
            with self.assertRaises(PrinterAdapterError) as ctx:
                bad_adapter.get_telemetry()
            self.assertNotIn("wrong-secret-token-xyz", str(ctx.exception))

    def test_prusalink_normalized_telemetry_apikey_and_bearer_auth(self) -> None:
        bearer_tok = "prusa-bearer-secret-4242"

        def routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            auth_ok = (
                req["headers"].get("authorization") == f"Bearer {bearer_tok}"
                or req["headers"].get("x-api-key") == "prusa-apikey-1111"
            )
            if not auth_ok:
                return 401, {"error": "Unauthorized"}, {}
            if req["path"] == "/api/v1/status":
                return (
                    200,
                    {
                        "job": {"id": 42, "progress": 51.0},
                        "printer": {
                            "state": "PRINTING",
                            "temp_nozzle": 215.0,
                            "target_nozzle": 215.0,
                            "temp_bed": 60.4,
                            "target_bed": 60.0,
                        },
                    },
                    {},
                )
            if req["path"] == "/api/v1/job":
                return (
                    200,
                    {
                        "id": 42,
                        "state": "PRINTING",
                        "progress": 51.5,
                        "file": {"display_name": "node0_case.bgcode"},
                    },
                    {},
                )
            if req["path"] == "/api/v1/cameras":
                return (
                    200,
                    {
                        "camera_list": [
                            {"config": {"camera_id": "cam0", "snapshot_url": "/api/v1/cameras/cam0/snap"}}
                        ]
                    },
                    {},
                )
            return 404, {"error": "not found"}, {}

        with _MockServerHarness(routes) as srv:
            # Bearer auth path
            adapter_b = PrusaLinkAdapter(srv.base_url, api_key=bearer_tok, auth_scheme="Bearer")
            telem_b = adapter_b.get_telemetry()
            self.assertEqual(telem_b.protocol, "prusalink")
            self.assertEqual(telem_b.state, "printing")
            self.assertEqual(telem_b.nozzle_temp_c, 215.0)
            self.assertEqual(telem_b.bed_temp_c, 60.4)
            self.assertEqual(telem_b.progress_pct, 51.5)
            self.assertEqual(telem_b.job_name, "node0_case.bgcode")
            self.assertEqual(telem_b.webcam_url, f"{srv.base_url}/api/v1/cameras/cam0/snap")
            self.assertNotIn(bearer_tok, json.dumps(telem_b.to_dict()))
            self.assertNotIn(bearer_tok, repr(adapter_b))

            # X-Api-Key auth path
            adapter_k = PrusaLinkAdapter(srv.base_url, api_key="prusa-apikey-1111", auth_scheme="X-Api-Key")
            telem_k = adapter_k.get_telemetry()
            self.assertEqual(telem_k.state, "printing")
            self.assertEqual(telem_k.nozzle_temp_c, 215.0)

    def test_prusalink_idle_204_job_response_handled_gracefully(self) -> None:
        def routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            if req["path"] == "/api/v1/status":
                return 200, {"printer": {"state": "IDLE", "temp_nozzle": 24.5, "temp_bed": 23.0}}, {}
            if req["path"] == "/api/v1/job":
                return 204, None, {}
            return 404, {"error": "not found"}, {}

        with _MockServerHarness(routes) as srv:
            adapter = PrusaLinkAdapter(srv.base_url, api_key="prusa-key-idle")
            telem = adapter.get_telemetry()
            self.assertEqual(telem.state, "idle")
            self.assertEqual(telem.nozzle_temp_c, 24.5)
            self.assertEqual(telem.bed_temp_c, 23.0)
            self.assertIsNone(telem.progress_pct)
            self.assertIsNone(telem.webcam_url)

    # ------------------------------------------------------------------
    # 2. G-code Thermal & Build-Volume Safety Preflight Validation
    # ------------------------------------------------------------------

    def test_gcode_validator_rejects_overtemp_and_out_of_bounds_accepts_safe_pla_petg(self) -> None:
        safe_pla = "\n".join(
            [
                "; Safe PLA print with decoy comment ; M109 S999",
                "G21 ; mm",
                "G90 ; absolute positioning",
                "G28 ; home",
                "M140 S60",
                "M190 S60",
                "M104 S210",
                "M109 S210",
                "G1 X10 Y10 Z0.2 F1200",
                "G1 X180 Y180 Z45.0 E12.5",
                "M104 S0",
                "M140 S0",
            ]
        )
        res_pla = validate_gcode_safety(safe_pla)
        self.assertTrue(res_pla.ok)
        self.assertTrue(res_pla.safe)
        self.assertEqual(res_pla.violations, [])
        self.assertEqual(res_pla.max_nozzle_temp_c, 210.0)
        self.assertEqual(res_pla.max_bed_temp_c, 60.0)

        safe_petg = "\n".join(
            [
                "G21",
                "G90",
                "G28",
                "M190 S85",
                "M109 S245",
                "G1 X20 Y20 Z0.25",
                "G1 X210 Y210 Z120.0",
            ]
        )
        res_petg = validate_gcode_safety(safe_petg)
        self.assertTrue(res_petg.ok)
        self.assertEqual(res_petg.max_nozzle_temp_c, 245.0)
        self.assertEqual(res_petg.max_bed_temp_c, 85.0)

        # Reject M109 S290 and M190 S120
        unsafe_hot = "\n".join(
            [
                "G90",
                "M190 S120",
                "M109 S290",
                "G1 X50 Y50 Z1.0",
            ]
        )
        res_hot = validate_gcode_safety(unsafe_hot)
        self.assertFalse(res_hot.ok)
        codes = {v["code"] for v in res_hot.violations}
        self.assertIn("NOZZLE_OVER_TEMP", codes)
        self.assertIn("BED_OVER_TEMP", codes)

        # Reject Klipper SET_HEATER_TEMPERATURE over-temp and compact M104S275
        unsafe_klipper = "\n".join(
            [
                "SET_HEATER_TEMPERATURE HEATER=extruder TARGET=285",
                "SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=115",
                "M104S275",
            ]
        )
        res_k = validate_gcode_safety(unsafe_klipper)
        self.assertFalse(res_k.ok)
        self.assertEqual(len(res_k.violations), 3)

        # Reject out-of-bounds XYZ in both G90 absolute and G91 relative modes
        unsafe_xyz = "\n".join(
            [
                "G90",
                "G1 X250 Y10 Z5",
                "G91",
                "G1 X-300",
            ]
        )
        res_xyz = validate_gcode_safety(unsafe_xyz, SafetyLimits(build_volume_mm=(220.0, 220.0, 220.0)))
        self.assertFalse(res_xyz.ok)
        self.assertGreaterEqual(sum(1 for v in res_xyz.violations if v["code"] == "OUT_OF_BOUNDS_XYZ"), 2)

        # SafetyLimits enforces hard ceilings fail-closed
        with self.assertRaises(ValueError):
            SafetyLimits(max_nozzle_temp_c=300.0)
        with self.assertRaises(ValueError):
            SafetyLimits(max_bed_temp_c=130.0)
        with self.assertRaises(ValueError):
            SafetyLimits(max_voltage_v=120.0)

    # ------------------------------------------------------------------
    # 3. E-STOP / Cancel / Pause Explicit Confirmation Gate & Lock-Free E-STOP
    # ------------------------------------------------------------------

    def test_estop_and_cancel_refuse_without_confirm_and_succeed_with_confirm(self) -> None:
        def routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            if req["path"] == "/api/v1/job" and req["method"] == "GET":
                return 200, {"id": 77, "state": "PRINTING"}, {}
            return 200, {"result": "ok", "path": req["path"], "method": req["method"]}, {}

        with _MockServerHarness(routes) as srv:
            moon = MoonrakerAdapter(srv.base_url)
            octo = OctoPrintAdapter(srv.base_url, api_key="octo-key-confirm")
            prusa = PrusaLinkAdapter(srv.base_url, api_key="prusa-key-confirm")

            # Must refuse without actuate=True or without exact confirmation token, making ZERO HTTP calls
            for adapter in (moon, octo, prusa):
                with self.assertRaises(ActuationGateError):
                    adapter.emergency_stop()
                with self.assertRaises(ActuationGateError):
                    adapter.emergency_stop(actuate=False, confirmation_token=CONFIRM_ESTOP)
                with self.assertRaises(ActuationGateError):
                    adapter.emergency_stop(actuate=True, confirmation_token="WRONG_TOKEN")
                with self.assertRaises(ActuationGateError):
                    adapter.cancel_print(actuate=True, confirmation_token=None)
                with self.assertRaises(ActuationGateError):
                    adapter.pause_print(actuate=True, confirmation_token="CONFIRM_CANCEL")
            self.assertEqual(len(srv.requests), 0)

            # Moonraker lock-free E-STOP succeeds EVEN WHILE _io_lock is held!
            with moon._io_lock:
                m_estop = moon.emergency_stop(actuate=True, confirmation_token=CONFIRM_ESTOP)
            self.assertTrue(m_estop["ok"])
            self.assertTrue(m_estop["lock_free"])

            m_cancel = moon.cancel_print(actuate=True, confirmation_token=CONFIRM_CANCEL)
            self.assertTrue(m_cancel["ok"])

            # OctoPrint cancel + M112 E-STOP
            o_cancel = octo.cancel_print(actuate=True, confirmation_token=CONFIRM_CANCEL)
            self.assertTrue(o_cancel["ok"])
            o_estop = octo.emergency_stop(actuate=True, confirmation_token=CONFIRM_ESTOP)
            self.assertTrue(o_estop["ok"])
            self.assertEqual(o_estop["command"], "M112")

            # PrusaLink pause + cancel
            p_pause = prusa.pause_print(actuate=True, confirmation_token=CONFIRM_PAUSE)
            self.assertTrue(p_pause["ok"])
            self.assertEqual(p_pause["job_id"], 77)
            p_cancel = prusa.cancel_print(actuate=True, confirmation_token=CONFIRM_CANCEL)
            self.assertTrue(p_cancel["ok"])
            self.assertEqual(p_cancel["job_id"], 77)

            # Verify exact protocol endpoints & payloads hit on the mock server
            calls = [(r["method"], r["path"], r["body"]) for r in srv.requests]
            self.assertIn(("POST", "/printer/emergency_stop", None), calls)
            self.assertIn(("POST", "/printer/print/cancel", None), calls)
            self.assertIn(("POST", "/api/job", {"command": "cancel"}), calls)
            self.assertIn(("POST", "/api/printer/command", {"command": "M112"}), calls)
            self.assertIn(("PUT", "/api/v1/job/77/pause", None), calls)
            self.assertIn(("DELETE", "/api/v1/job/77", None), calls)

    # ------------------------------------------------------------------
    # 4. Strict URL / SSRF Guard & Redirect Blocking
    # ------------------------------------------------------------------

    def test_url_guard_blocks_ssrf_metadata_file_creds_and_unopted_lan_https(self) -> None:
        always_blocked = [
            "http://169.254.169.254/latest/meta-data/",
            "https://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/computeMetadata/v1",
            "http://100.100.100.200/latest/meta-data/",
            "http://[::ffff:169.254.169.254]/latest/meta-data/",
            "http://[fd00:ec2::254]/latest/meta-data/",
            "http://[fe80::1]/status",
            "http://2852039166/latest/meta-data/",
            "http://0x7f000001:7125",
            "http://0.0.0.0:7125",
            "file:///etc/passwd",
            "ftp://127.0.0.1/file.gcode",
            "gopher://127.0.0.1:70/",
            "http://user:password@127.0.0.1:7125",
            "https://secret-token@printer.example.com",
            "http://printer.example.com:7125",
        ]
        for bad in always_blocked:
            with self.assertRaises(UnsafeUrlError, msg=f"Should reject {bad} even with allow_lan/allow_remote_https"):
                validate_printer_url(bad, allow_lan=True, allow_remote_https=True)

        # Loopback works by default
        self.assertEqual(validate_printer_url("http://127.0.0.1:7125"), "http://127.0.0.1:7125")
        self.assertEqual(validate_printer_url("http://localhost:5000"), "http://localhost:5000")

        # LAN and remote HTTPS require explicit opt-in
        with self.assertRaises(UnsafeUrlError):
            validate_printer_url("http://192.168.1.50:7125")
        self.assertEqual(validate_printer_url("http://192.168.1.50:7125", allow_lan=True), "http://192.168.1.50:7125")
        self.assertEqual(validate_printer_url("http://fab0.local:7125", allow_lan=True), "http://fab0.local:7125")

        with self.assertRaises(UnsafeUrlError):
            validate_printer_url("https://printer.fab-lab.example")
        self.assertEqual(
            validate_printer_url("https://printer.fab-lab.example", allow_remote_https=True),
            "https://printer.fab-lab.example",
        )

        # Unsafe upstream webcam URL and HTTP 302 redirect to metadata IP are both blocked fail-closed
        def hostile_routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            if req["path"].startswith("/printer/objects/query"):
                return 200, {"result": {"status": {"print_stats": {"state": "standby"}}}}, {}
            if req["path"] == "/server/webcams/list":
                return (
                    200,
                    {"result": {"webcams": [{"enabled": True, "snapshot_url": "http://169.254.169.254/latest/meta-data/"}]}},
                    {},
                )
            if req["path"] == "/printer/print/cancel":
                return 302, None, {"Location": "http://169.254.169.254/latest/meta-data/"}
            return 404, {}, {}

        with _MockServerHarness(hostile_routes) as srv:
            adapter = MoonrakerAdapter(srv.base_url)
            telem = adapter.get_telemetry()
            self.assertIsNone(telem.webcam_url)
            self.assertTrue(any("unsafe upstream webcam" in a.lower() for a in telem.safety_alerts))
            with self.assertRaises(UnsafeUrlError):
                adapter.cancel_print(actuate=True, confirmation_token=CONFIRM_CANCEL)

    # ------------------------------------------------------------------
    # 5. RealWorld Router Open Printer Fleet Integration
    # ------------------------------------------------------------------

    def test_open_printer_fleet_registers_klipper_fab0_and_wins_local_first_route(self) -> None:
        manifest = build_local_printer_manifest(
            name="Fab-0 Klipper Voron",
            protocol="klipper",
            build_volume_mm=[220.0, 220.0, 220.0],
            materials=["PLA", "PETG"],
            url="http://127.0.0.1:7125",
            estimated_kwh_usd=0.04,
            provider_id="klipper_fab0",
        )
        self.assertEqual(manifest["schema"], "rwrp.provider.v1")
        self.assertEqual(manifest["mode"], "LOCAL_EDGE")
        self.assertEqual(manifest["quote_source"], "local_edge")
        self.assertEqual(manifest["region"], "LOCAL")
        self.assertEqual(manifest["envelope_mm"], [220.0, 220.0, 220.0])
        self.assertLessEqual(manifest["max_voltage_v"], 48.0)

        # Fail-closed checks on fleet builder
        with self.assertRaises(PluginValidationError):
            build_local_printer_manifest("Bad Meta", "moonraker", [220, 220, 220], ["PLA"], "http://169.254.169.254/api")
        with self.assertRaises(PluginValidationError):
            build_local_printer_manifest("Bad File", "octoprint", [220, 220, 220], ["PLA"], "file:///etc/passwd")
        with self.assertRaises(PluginValidationError):
            build_local_printer_manifest("High V", "prusalink", [220, 220, 220], ["PLA"], "http://127.0.0.1:8080", max_voltage_v=120.0)

        reg = register_open_printer_fleet(
            [
                manifest,
                {
                    "name": "Lab Prusa MK4",
                    "protocol": "prusalink",
                    "build_volume_mm": [250.0, 210.0, 220.0],
                    "materials": ["PLA", "PETG"],
                    "url": "http://192.168.1.77",
                    "estimated_kwh_usd": 0.05,
                    "provider_id": "prusa_mk4_lab",
                },
            ]
        )
        self.assertTrue(reg["ok"])
        self.assertEqual(reg["count"], 2)

        with tempfile.TemporaryDirectory() as td:
            router = RealWorldRouter(
                router_env_path=pathlib.Path(td) / "router.env",
                fab_env_path=pathlib.Path(td) / "fab.env",
                plugins_dir=pathlib.Path(td) / "plugins",
            )

            # Local Klipper/Fab-0 (220x220x220mm) wins local_first 3DP route with quote_source == "local_edge"
            route = router.route_job(
                {
                    "process": "3dp_fdm",
                    "dimensions_mm": [64.0, 46.0, 28.0],
                    "material": "PLA",
                    "quantity": 1,
                    "destination_country": "US",
                },
                strategy="local_first",
            )
            self.assertTrue(route["ok"])
            self.assertEqual(route["selected"]["provider_id"], "klipper_fab0")
            self.assertEqual(route["selected"]["mode"], "LOCAL_EDGE")
            self.assertEqual(route["selected"]["quote_source"], "local_edge")
            self.assertEqual(route["selected"]["shipping_usd"], "0.00")

            # Also wins Node-0 assembly enclosure part under local_first
            asm = router.plan_assembly(NODE0_FULL_ASSEMBLY_PRESET, strategy="local_first")
            self.assertTrue(asm["ok"])
            enclosure = next(p for p in asm["parts"] if p["part_id"] == "node0_enclosure_shell")
            self.assertEqual(enclosure["selected"]["provider_id"], "klipper_fab0")
            self.assertEqual(enclosure["selected"]["quote_source"], "local_edge")

            # Oversized 240x240x100mm part exceeds 220x220x220mm envelope and is properly skipped
            oversized = router.route_job(
                {"process": "3dp_fdm", "dimensions_mm": [240.0, 240.0, 100.0], "material": "PLA", "quantity": 1},
                strategy="local_first",
            )
            self.assertTrue(oversized["ok"])
            self.assertTrue(any(s["provider_id"] == "klipper_fab0" for s in oversized["skipped_candidates"]))

    # ------------------------------------------------------------------
    # 6. CLI Smoke Tests (`status` and `validate-gcode`)
    # ------------------------------------------------------------------

    def test_cli_status_and_validate_gcode_json(self) -> None:
        def routes(req: dict[str, Any]) -> tuple[int, Any, dict[str, str]]:
            if req["path"].startswith("/printer/objects/query"):
                return (
                    200,
                    {
                        "result": {
                            "status": {
                                "extruder": {"temperature": 200.0, "target": 200.0},
                                "heater_bed": {"temperature": 55.0, "target": 55.0},
                                "print_stats": {"state": "standby", "filename": ""},
                                "virtual_sdcard": {"progress": 0.0},
                            }
                        }
                    },
                    {},
                )
            return 404, {}, {}

        cli_path = str(HERE / "open_printer_adapters.py")
        with _MockServerHarness(routes) as srv:
            proc_status = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    cli_path,
                    "--protocol",
                    "moonraker",
                    "--url",
                    srv.base_url,
                    "--action",
                    "status",
                    "--json",
                ],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            st = json.loads(proc_status.stdout)
            self.assertTrue(st["ok"])
            self.assertEqual(st["telemetry"]["state"], "idle")
            self.assertEqual(st["telemetry"]["nozzle_temp_c"], 200.0)

            with tempfile.TemporaryDirectory() as td:
                bad_gcode = pathlib.Path(td) / "unsafe.gcode"
                bad_gcode.write_text("G90\nM109 S290\nG1 X10 Y10 Z1\n", encoding="utf-8")
                proc_bad = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        cli_path,
                        "--protocol",
                        "moonraker",
                        "--url",
                        srv.base_url,
                        "--action",
                        "validate-gcode",
                        "--gcode-file",
                        str(bad_gcode),
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                    env={**os.environ},
                )
                self.assertEqual(proc_bad.returncode, 2)
                bad_out = json.loads(proc_bad.stdout)
                self.assertFalse(bad_out["ok"])
                self.assertEqual(bad_out["violations"][0]["code"], "NOZZLE_OVER_TEMP")


if __name__ == "__main__":
    unittest.main()
