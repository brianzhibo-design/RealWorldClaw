#!/usr/bin/env python3
"""Pure-stdlib unittest suite for RWC Filament-0 Native USB-Serial Bridge & RWUP v1 UNS Publisher.

Verifies:
  1. 2 Hz NDJSON telemetry frame parsing (canonical keys + RP2040/ESP32-S3 firmware wire aliases),
     injectable `io.BytesIO` / `StreamSerialTransport` / `MockSerialTransport`, malformed line
     resilience (corrupt JSON, NaN/Infinity, wrong types, oversized lines, command ACKs),
     and lazy `pyserial` import behavior without requiring third-party packages.
  2. Host-side independent `Filament0SafetySupervisor`:
     - Lock-free `ESTOP\\n` serial injection on over-temperature (`> 265.0 C`), dual-thermistor
       delta (`> 12.0 C`), open thermistor (`< 5.0 C`), and over-voltage (`> 48.0 V`).
     - Sustained diameter out-of-spec (`abs(diameter_mm - 1.75) > 0.12` for `>= 10` consecutive
       frames) triggers warning/pause alert + `PAUSE\\n`, while shorter excursions reset cleanly.
     - Lock-free E-STOP completes immediately even while bridge/session locks are held.
  3. Fail-closed `reset_estop`:
     - Refuses when unconfirmed (`confirm=False` or non-bool), hot (`>= 50.0 C`), thermistors
       disagree (`> 12.0 C`), thermistor open (`< 5.0 C`), bus over-voltage (`> 48.0 V`), or
       no telemetry has been received — writing ZERO bytes to serial.
     - Succeeds and writes `RESET_ESTOP CONFIRM\\n` ONLY when `confirm is True`, both thermistors
       are valid and cooled `< 50.0 C`, delta `<= 12.0 C`, and `bus_voltage_v <= 48.0 V`.
  4. Strict `RWUP v1` UNS topic emission (`rwc/{site}/{cell}/filament0/{thermal|diameter|drive|safety}`),
     full `EdgeSnapshot`, and `EstopReceipt` validated directly against
     `schemas/rwc-edge-uns.v1.schema.json`.
  5. Rolling `1.75 +/- 0.05 mm` quality logger (`diameter_mean_mm`, `diameter_std_mm`,
     `in_spec_pct`, `estimated_produced_meters`, `pet_bottles_processed`).
  6. Live loopback HTTP push (`POST /v1/ingest`) with real `ThreadingHTTPServer`, verifying
     constant-time HMAC-SHA256 signing/verification, tamper & replay rejection, SSRF &
     redirect blocking, secret redaction, and `--demo-sim --json` CLI execution.
"""

from __future__ import annotations

import io
import json
import math
import pathlib
import subprocess
import sys
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from unittest import mock

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
TESTS_DIR = REPO_ROOT / "tests"
RWUP_SCHEMA_PATH = REPO_ROOT / "schemas" / "rwc-edge-uns.v1.schema.json"

for _path in (HERE, TESTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import filament0_serial_bridge as f0  # noqa: E402
from open_printer_adapters import UnsafeUrlError  # noqa: E402
from test_protocol_schemas import validate_against_def  # noqa: E402


def _make_frame_dict(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "temp_primary_c": 245.0,
        "temp_secondary_c": 244.6,
        "target_temp_c": 245.0,
        "heater_pwm": 0.44,
        "fan_pwm": 0.85,
        "diameter_mm": 1.75,
        "pull_rpm": 7.0,
        "mode": "pet_bottle_pulltruder",
        "estop_latched": False,
        "estop_reason": None,
        "bus_voltage_v": 24.0,
    }
    base.update(overrides)
    return base


class _LoopbackIngestServer:
    """Real loopback HTTP server implementing authenticated `POST /v1/ingest`."""

    def __init__(self, hmac_secret: str, *, redirect_to: str | None = None) -> None:
        self.hmac_secret = hmac_secret
        self.redirect_to = redirect_to
        self.received: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        harness = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def do_POST(self) -> None:  # noqa: N802
                if harness.redirect_to:
                    self.send_response(302)
                    self.send_header("Location", harness.redirect_to)
                    self.end_headers()
                    return

                content_len = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(content_len) if content_len > 0 else b""
                ok, code, msg = f0.verify_hmac_signature(
                    harness.hmac_secret,
                    method="POST",
                    path=self.path,
                    timestamp_hdr=self.headers.get("X-RWC-Timestamp"),
                    signature_hdr=self.headers.get("X-RWC-Signature"),
                    body=raw_body,
                )
                if not ok:
                    resp = json.dumps({"ok": False, "code": code, "message": msg}).encode("utf-8")
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(resp)))
                    self.end_headers()
                    self.wfile.write(resp)
                    return

                payload = json.loads(raw_body.decode("utf-8"))
                with harness._lock:
                    harness.received.append(
                        {
                            "path": self.path,
                            "timestamp": self.headers.get("X-RWC-Timestamp"),
                            "signature": self.headers.get("X-RWC-Signature"),
                            "payload": payload,
                        }
                    )
                resp = json.dumps(
                    {
                        "ok": True,
                        "ingested_topics": len(payload.get("topics") or {}),
                        "schema": payload.get("schema"),
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _LoopbackIngestServer:
        self._thread.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2.0)


class TestFilament0SerialBridge(unittest.TestCase):
    rwup_schema: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.rwup_schema = json.loads(RWUP_SCHEMA_PATH.read_text(encoding="utf-8"))

    # --- 1. Telemetry Frame Parsing, Aliases, Malformed Line Resilience & Transports ---

    def test_parse_canonical_and_firmware_alias_frames(self) -> None:
        raw = json.dumps(_make_frame_dict(temp_primary_c=245.4, temp_secondary_c=244.9, diameter_mm=1.74))
        frame = f0.parse_telemetry_line(raw, received_epoch=1_700_000_000.0)
        self.assertAlmostEqual(frame.temp_primary_c, 245.4)
        self.assertAlmostEqual(frame.temp_secondary_c, 244.9)
        self.assertAlmostEqual(frame.target_temp_c, 245.0)
        self.assertAlmostEqual(frame.heater_pwm, 0.44)
        self.assertAlmostEqual(frame.fan_pwm, 0.85)
        self.assertAlmostEqual(frame.diameter_mm, 1.74)
        self.assertAlmostEqual(frame.pull_rpm, 7.0)
        self.assertEqual(frame.mode, "pet_bottle_pulltruder")
        self.assertFalse(frame.estop_latched)
        self.assertIsNone(frame.estop_reason)
        self.assertAlmostEqual(frame.bus_voltage_v, 24.0)
        self.assertTrue(frame.diameter_in_spec)

        # Verify wire compatibility with hardware/filament-0/firmware/filament0_controller.ino aliases
        ino_frame = {
            "schema": "rwc.uns.v1",
            "uptime_ms": 2500,
            "mode": "PET",
            "temp_primary_c": 244.8,
            "temp_redundant_c": 244.5,
            "nozzle_target_c": 245.0,
            "heater_pwm": 0.41,
            "cooling_fan_pwm": 0.85,
            "diameter_mm": 1.76,
            "pull_speed_mm_s": 4.765,
            "estop_latched": False,
            "estop_reason": None,
            "supply_voltage_v": 24.0,
        }
        parsed_ino = f0.parse_telemetry_line(json.dumps(ino_frame))
        self.assertAlmostEqual(parsed_ino.temp_secondary_c, 244.5)
        self.assertAlmostEqual(parsed_ino.target_temp_c, 245.0)
        self.assertAlmostEqual(parsed_ino.fan_pwm, 0.85)
        self.assertAlmostEqual(parsed_ino.bus_voltage_v, 24.0)
        self.assertAlmostEqual(parsed_ino.pull_rpm, 7.0, places=2)
        self.assertEqual(parsed_ino.uptime_ms, 2500)

    def test_malformed_line_resilience_and_stream_transport(self) -> None:
        good_1 = json.dumps(_make_frame_dict(diameter_mm=1.74))
        good_2 = json.dumps(_make_frame_dict(diameter_mm=1.76))
        ack_line = json.dumps({"ok": True, "cmd": "STATUS", "mode": "PET"})
        malformed_lines = [
            "NOT JSON GARBAGE @@@\n",
            '{"temp_primary_c": 245.0}\n',  # missing required fields
            '{"temp_primary_c": NaN, "temp_secondary_c": 245.0, "target_temp_c": 245.0, "heater_pwm": 0.5, "fan_pwm": 0.8, "diameter_mm": 1.75, "pull_rpm": 7.0, "mode": "PET", "estop_latched": false, "estop_reason": null, "bus_voltage_v": 24.0}\n',
            '{"temp_primary_c": true, "temp_secondary_c": 245.0, "target_temp_c": 245.0, "heater_pwm": 0.5, "fan_pwm": 0.8, "diameter_mm": 1.75, "pull_rpm": 7.0, "mode": "PET", "estop_latched": false, "estop_reason": null, "bus_voltage_v": 24.0}\n',
            "[1, 2, 3]\n",
            "{" + ("x" * (f0.MAX_SERIAL_LINE_BYTES + 128)) + "}\n",
        ]
        stream_payload = (
            f"{good_1}\n"
            + "".join(malformed_lines)
            + f"{ack_line}\n"
            + f"{good_2}\n"
        ).encode("utf-8")

        rx = io.BytesIO(stream_payload)
        tx = io.BytesIO()
        transport = f0.StreamSerialTransport(rx, tx, port_name="stream://unit-test")
        bridge = f0.Filament0SerialBridge(transport)
        report = bridge.run()

        self.assertTrue(report["ok"])
        self.assertEqual(report["frames_processed"], 2)
        self.assertEqual(report["malformed_lines"], len(malformed_lines))
        self.assertEqual(len(bridge.command_acks), 1)
        self.assertEqual(tx.getvalue(), b"")

    def test_lazy_pyserial_import_behavior(self) -> None:
        # Missing pyserial raises clean SerialTransportError
        with mock.patch.dict(sys.modules, {"serial": None}):
            with self.assertRaises(f0.SerialTransportError) as ctx:
                f0.PySerialTransport("/dev/tty.usbmodem-test", baudrate=115200)
            self.assertIn("pyserial", str(ctx.exception).lower())

        # Injected mock pyserial module works end-to-end
        fake_writes: list[bytes] = []

        class _FakeSerial:
            def __init__(self, port: str, baudrate: int, timeout: float, write_timeout: float) -> None:
                self.port = port
                self.baudrate = baudrate
                self.is_open = True
                self._lines = [(json.dumps(_make_frame_dict()) + "\n").encode("utf-8")]

            def read_until(self, terminator: bytes = b"\n", size: int | None = None) -> bytes:
                return self._lines.pop(0) if self._lines else b""

            def write(self, data: bytes) -> int:
                fake_writes.append(data)
                return len(data)

            def flush(self) -> None:
                return

            def close(self) -> None:
                self.is_open = False

        fake_mod = types.ModuleType("serial")
        fake_mod.Serial = _FakeSerial  # type: ignore[attr-defined]
        with mock.patch.dict(sys.modules, {"serial": fake_mod}):
            with f0.PySerialTransport("/dev/tty.usbmodem101", baudrate=115200) as tr:
                self.assertTrue(tr.is_open)
                line = tr.readline()
                frame = f0.parse_telemetry_line(line)
                self.assertAlmostEqual(frame.bus_voltage_v, 24.0)
                tr.write(f0.CMD_ESTOP)
                tr.flush()
            self.assertFalse(tr.is_open)
        self.assertEqual(fake_writes, [b"ESTOP\n"])

    # --- 2. Host-Side Independent Safety Supervisor & Lock-Free ESTOP ---

    def test_host_supervisor_injects_estop_on_overtemp(self) -> None:
        transport = f0.MockSerialTransport()
        bridge = f0.Filament0SerialBridge(transport)
        transport.push_frame(_make_frame_dict(temp_primary_c=265.1, temp_secondary_c=264.8))
        res = bridge.poll_once()
        self.assertIsNotNone(res)
        assert res is not None
        self.assertTrue(res["decision"]["estop_triggered"])
        self.assertTrue(res["decision"]["estop_latched"])
        self.assertEqual(res["decision"]["estop_reason"], f0.ESTOP_OVERTEMP)
        self.assertEqual(transport.tx_commands, ["ESTOP\n"])

    def test_host_supervisor_injects_estop_on_dual_thermistor_delta(self) -> None:
        transport = f0.MockSerialTransport()
        bridge = f0.Filament0SerialBridge(transport)
        transport.push_frame(_make_frame_dict(temp_primary_c=245.0, temp_secondary_c=232.5))  # 12.5 C > 12 C
        res = bridge.poll_once()
        assert res is not None
        self.assertTrue(res["decision"]["estop_triggered"])
        self.assertEqual(res["decision"]["estop_reason"], f0.ESTOP_SENSOR_DISAGREE)
        self.assertEqual(transport.tx_commands, ["ESTOP\n"])

    def test_host_supervisor_injects_estop_on_open_thermistor(self) -> None:
        transport = f0.MockSerialTransport()
        bridge = f0.Filament0SerialBridge(transport)
        transport.push_frame(_make_frame_dict(temp_primary_c=4.9, temp_secondary_c=245.0))
        res = bridge.poll_once()
        assert res is not None
        self.assertTrue(res["decision"]["estop_triggered"])
        self.assertIn(f0.ESTOP_OPEN_THERMISTOR, res["decision"]["faults"])
        self.assertEqual(transport.tx_commands, ["ESTOP\n"])

    def test_host_supervisor_injects_estop_on_overvoltage(self) -> None:
        transport = f0.MockSerialTransport()
        bridge = f0.Filament0SerialBridge(transport)
        transport.push_frame(_make_frame_dict(bus_voltage_v=48.1))
        res = bridge.poll_once()
        assert res is not None
        self.assertTrue(res["decision"]["estop_triggered"])
        self.assertEqual(res["decision"]["estop_reason"], f0.ESTOP_OVERVOLTAGE)
        self.assertEqual(transport.tx_commands, ["ESTOP\n"])

    def test_sustained_diameter_out_of_spec_triggers_warning_pause_alert(self) -> None:
        transport = f0.MockSerialTransport()
        bridge = f0.Filament0SerialBridge(transport)

        # 9 consecutive out-of-spec frames followed by 1 in-spec frame MUST NOT alert
        for _ in range(9):
            transport.push_frame(_make_frame_dict(diameter_mm=1.90))
            res = bridge.poll_once()
            assert res is not None
            self.assertFalse(res["decision"]["diameter_alert_active"])
        transport.push_frame(_make_frame_dict(diameter_mm=1.75))
        res_reset = bridge.poll_once()
        assert res_reset is not None
        self.assertEqual(res_reset["decision"]["diameter_out_of_spec_streak"], 0)
        self.assertEqual(transport.tx_commands, [])

        # 10 consecutive frames with |d - 1.75| > 0.12 triggers warning/pause alert + PAUSE\n
        last_res: dict[str, Any] = {}
        for idx in range(10):
            transport.push_frame(_make_frame_dict(diameter_mm=1.58))  # |1.58 - 1.75| = 0.17 > 0.12
            last_res = bridge.poll_once() or {}
            if idx < 9:
                self.assertFalse(last_res["decision"]["diameter_alert_active"])
        self.assertTrue(last_res["decision"]["diameter_alert_active"])
        self.assertIn(f0.ALERT_DIAMETER_OUT_OF_SPEC, last_res["decision"]["alerts"])
        self.assertEqual(last_res["decision"]["diameter_out_of_spec_streak"], 10)
        self.assertFalse(last_res["decision"]["estop_latched"])
        self.assertEqual(transport.tx_commands, ["PAUSE\n"])

    def test_lock_free_estop_executes_while_bridge_locks_held(self) -> None:
        transport = f0.MockSerialTransport()
        bridge = f0.Filament0SerialBridge(transport)
        completed = threading.Event()
        receipt_holder: dict[str, Any] = {}

        with bridge._lock, bridge.supervisor._state_lock:
            def _fire() -> None:
                receipt_holder.update(bridge.trigger_estop("operator_lock_free_test"))
                completed.set()

            t = threading.Thread(target=_fire)
            t.start()
            self.assertTrue(completed.wait(timeout=1.0), "Lock-free ESTOP blocked on held locks!")
            t.join(timeout=1.0)

        self.assertTrue(receipt_holder.get("ok"))
        self.assertEqual(receipt_holder.get("command_sent"), "ESTOP\n")
        self.assertEqual(transport.tx_commands, ["ESTOP\n"])
        self.assertTrue(bridge.supervisor.estop_latched)

    # --- 3. Fail-Closed `reset_estop` Interlock Gate ---

    def test_reset_estop_fail_closed_when_hot_unconfirmed_or_disagreeing_and_succeeds_when_cooled(self) -> None:
        transport = f0.MockSerialTransport()
        bridge = f0.Filament0SerialBridge(transport)

        # No telemetry yet -> refuse reset fail-closed
        no_tel = bridge.reset_estop(confirm=True)
        self.assertFalse(no_tel["ok"])
        self.assertEqual(transport.tx_commands, [])

        # Trigger over-temp E-STOP
        transport.push_frame(_make_frame_dict(temp_primary_c=270.0, temp_secondary_c=269.0))
        bridge.poll_once()
        self.assertEqual(transport.tx_commands, ["ESTOP\n"])

        # Hot at 50.0 C (boundary >= 50 C) -> MUST refuse
        transport.push_frame(_make_frame_dict(temp_primary_c=50.0, temp_secondary_c=49.5, heater_pwm=0.0, estop_latched=True))
        bridge.poll_once()
        hot_boundary = bridge.reset_estop(confirm=True)
        self.assertFalse(hot_boundary["ok"])
        self.assertEqual(hot_boundary["code"], "RESET_INTERLOCK_BLOCKED")
        self.assertEqual(transport.tx_commands, ["ESTOP\n"])

        # Cooled < 50 C, but thermistors disagree by 13 C (> 12 C) -> MUST refuse
        transport.push_frame(_make_frame_dict(temp_primary_c=45.0, temp_secondary_c=32.0, heater_pwm=0.0, estop_latched=True))
        bridge.poll_once()
        bad_delta = bridge.reset_estop(confirm=True)
        self.assertFalse(bad_delta["ok"])
        self.assertEqual(bad_delta["code"], "RESET_INTERLOCK_BLOCKED")
        self.assertEqual(transport.tx_commands, ["ESTOP\n"])

        # Cooled < 50 C, but open thermistor (< 5 C) -> MUST refuse
        transport.push_frame(_make_frame_dict(temp_primary_c=3.0, temp_secondary_c=4.0, heater_pwm=0.0, estop_latched=True))
        bridge.poll_once()
        open_th = bridge.reset_estop(confirm=True)
        self.assertFalse(open_th["ok"])
        self.assertEqual(open_th["code"], "RESET_INTERLOCK_BLOCKED")

        # Cooled < 50 C, valid & agreeing, but unconfirmed (confirm=False or non-bool) -> MUST refuse
        transport.push_frame(_make_frame_dict(temp_primary_c=42.0, temp_secondary_c=41.0, heater_pwm=0.0, estop_latched=True))
        bridge.poll_once()
        unconfirmed_false = bridge.reset_estop(confirm=False)
        self.assertFalse(unconfirmed_false["ok"])
        self.assertEqual(unconfirmed_false["code"], "RESET_UNCONFIRMED")
        unconfirmed_str = bridge.reset_estop(confirm="yes")  # type: ignore[arg-type]
        self.assertFalse(unconfirmed_str["ok"])
        self.assertEqual(unconfirmed_str["code"], "RESET_UNCONFIRMED")
        self.assertEqual(transport.tx_commands, ["ESTOP\n"])

        # Cooled < 50 C, valid, agreeing <= 12 C, bus <= 48 V, AND confirm=True -> SUCCEEDS!
        ok_reset = bridge.reset_estop(confirm=True)
        self.assertTrue(ok_reset["ok"])
        self.assertEqual(ok_reset["command_sent"], "RESET_ESTOP CONFIRM\n")
        self.assertFalse(ok_reset["estop_latched"])
        self.assertFalse(bridge.supervisor.estop_latched)
        self.assertEqual(transport.tx_commands, ["ESTOP\n", "RESET_ESTOP CONFIRM\n"])

    # --- 4. Strict RWUP v1 UNS Schema Conformance ---

    def test_rwup_uns_topics_snapshot_and_estop_receipt_validate_against_schema(self) -> None:
        transport = f0.MockSerialTransport()
        bridge = f0.Filament0SerialBridge(
            transport,
            site="lab0",
            cell="extruder1",
            device="filament0",
            provenance="OFFLINE_SIMULATION_ONLY",
        )
        now = 1_700_000_100.0
        transport.push_frame(_make_frame_dict(diameter_mm=1.74))
        res = bridge.poll_once(now_ts=now, dt_s=0.5)
        assert res is not None

        topics = res["topics"]
        expected_keys = {
            "rwc/lab0/extruder1/filament0/thermal",
            "rwc/lab0/extruder1/filament0/diameter",
            "rwc/lab0/extruder1/filament0/drive",
            "rwc/lab0/extruder1/filament0/safety",
        }
        self.assertEqual(set(topics.keys()), expected_keys)

        # Validate every topic name against UnsTopic and every record against TopicRecord
        for topic_name, record in topics.items():
            self.assertEqual(
                validate_against_def(topic_name, self.rwup_schema, "UnsTopic"),
                [],
                f"UnsTopic validation failed for {topic_name}",
            )
            self.assertEqual(
                validate_against_def(record, self.rwup_schema, "TopicRecord"),
                [],
                f"TopicRecord validation failed for {topic_name}",
            )

        # Validate full EdgeSnapshot against both EdgeSnapshot and root RWUP v1 oneOf schema
        snapshot = res["rwup_snapshot"]
        self.assertEqual(validate_against_def(snapshot, self.rwup_schema, "EdgeSnapshot"), [])
        self.assertEqual(validate_against_def(snapshot, self.rwup_schema), [])

        # Also validate with include_core_channels=True
        frame = f0.parse_telemetry_line(json.dumps(_make_frame_dict()), received_epoch=now)
        full_snap = f0.to_rwup_edge_snapshot(
            frame,
            site="lab0",
            cell="extruder1",
            device="filament0",
            supervisor=bridge.supervisor,
            quality_metrics=bridge.quality.summary(),
            now_ts=now,
            include_core_channels=True,
        )
        self.assertEqual(validate_against_def(full_snap, self.rwup_schema, "EdgeSnapshot"), [])
        self.assertEqual(validate_against_def(full_snap, self.rwup_schema), [])

        # Validate EstopReceipt against RWUP v1 schema
        bridge.trigger_estop("schema_test_estop")
        receipt = bridge.supervisor.build_estop_receipt(device_id="filament0", timestamp=now)
        self.assertEqual(validate_against_def(receipt, self.rwup_schema, "EstopReceipt"), [])
        self.assertEqual(validate_against_def(receipt, self.rwup_schema), [])

        # Negative check: unknown channel MUST still fail schema validation
        bad_snap = json.loads(json.dumps(snapshot))
        bad_snap["topics"]["rwc/lab0/extruder1/filament0/unknown_channel"] = next(iter(topics.values()))
        self.assertNotEqual(validate_against_def(bad_snap, self.rwup_schema, "EdgeSnapshot"), [])

    # --- 5. Rolling 1.75 +/- 0.05 mm Quality Metrics & Yield ---

    def test_rolling_quality_metrics_and_pet_bottle_yield(self) -> None:
        logger = f0.Filament0QualityLogger(window_size=5, nominal_dt_s=0.5)
        diameters = [1.72, 1.75, 1.78, 1.80, 1.85]  # 4 of 5 in [1.70, 1.80] -> 80.0%
        t0 = 1_700_000_000.0
        for idx, d_mm in enumerate(diameters):
            frame = f0.parse_telemetry_line(
                json.dumps(_make_frame_dict(diameter_mm=d_mm, pull_rpm=7.0)),
                received_epoch=t0 + idx * 0.5,
            )
            metrics = logger.record(frame, dt_s=0.5)

        expected_mean = sum(diameters) / len(diameters)
        expected_std = math.sqrt(sum((x - expected_mean) ** 2 for x in diameters) / len(diameters))
        self.assertAlmostEqual(metrics["diameter_mean_mm"], expected_mean, places=4)
        self.assertAlmostEqual(metrics["diameter_std_mm"], expected_std, places=4)
        self.assertAlmostEqual(metrics["in_spec_pct"], 80.0, places=2)

        # 5 frames * 0.5s = 2.5s @ 7.0 RPM (~4.76475 mm/s) -> ~0.01191 m
        expected_meters = (f0.pull_rpm_to_speed_mm_s(7.0) * 2.5) / 1000.0
        self.assertAlmostEqual(metrics["estimated_produced_meters"], expected_meters, places=4)
        self.assertAlmostEqual(
            metrics["pet_bottles_processed"],
            expected_meters / f0.METERS_PER_PET_BOTTLE,
            places=4,
        )

        # Rolling window evicts oldest sample (1.72) when 6th sample (1.70, in-spec) arrives
        frame6 = f0.parse_telemetry_line(
            json.dumps(_make_frame_dict(diameter_mm=1.70, pull_rpm=7.0)),
            received_epoch=t0 + 2.5,
        )
        m6 = logger.record(frame6, dt_s=0.5)
        self.assertEqual(m6["window_samples"], 5)
        self.assertEqual(m6["total_samples"], 6)
        self.assertAlmostEqual(m6["in_spec_pct"], 80.0, places=2)

    # --- 6. Live Loopback HTTP Push with HMAC-SHA256 & SSRF Guards ---

    def test_live_loopback_http_push_hmac_and_ssrf_guards(self) -> None:
        secret = "rwc-filament0-unit-test-hmac-secret-32b"
        with _LoopbackIngestServer(secret) as srv:
            pub = f0.EdgeIngestPublisher(srv.base_url, hmac_secret=secret)
            self.assertNotIn(secret, repr(pub))

            transport = f0.MockSerialTransport()
            bridge = f0.Filament0SerialBridge(transport, edge_publisher=pub)
            transport.push_frame(_make_frame_dict(diameter_mm=1.75))
            res = bridge.poll_once(now_ts=time.time(), dt_s=0.5, push_uns=True)
            assert res is not None
            self.assertTrue(res["ingest_push"]["ok"])
            self.assertEqual(res["ingest_push"]["status_code"], 200)
            self.assertEqual(bridge.ingest_pushes_ok, 1)
            self.assertEqual(len(srv.received), 1)
            self.assertEqual(srv.received[0]["path"], "/v1/ingest")
            self.assertTrue(str(srv.received[0]["signature"]).startswith("sha256="))
            self.assertEqual(
                validate_against_def(srv.received[0]["payload"], self.rwup_schema), []
            )

            # Wrong HMAC secret MUST be rejected with 401 and secret redacted from error
            wrong_secret = "wrong-secret-must-never-leak-in-errors"
            bad_pub = f0.EdgeIngestPublisher(srv.base_url, hmac_secret=wrong_secret)
            with self.assertRaises(f0.EdgeIngestError) as err_ctx:
                bad_pub.push_snapshot(res["rwup_snapshot"])
            self.assertIn("401", str(err_ctx.exception))
            self.assertNotIn(wrong_secret, str(err_ctx.exception))

            # Expired HMAC timestamp MUST fail verification
            ok_exp, code_exp, _ = f0.verify_hmac_signature(
                secret,
                method="POST",
                path="/v1/ingest",
                timestamp_hdr=str(int(time.time()) - 900),
                signature_hdr=srv.received[0]["signature"],
                body=b"{}",
            )
            self.assertFalse(ok_exp)
            self.assertEqual(code_exp, "HMAC_TIMESTAMP_EXPIRED")

        # HTTP 3xx redirect MUST be blocked fail-closed
        with _LoopbackIngestServer(secret, redirect_to="http://169.254.169.254/latest/meta-data") as redir_srv:
            redir_pub = f0.EdgeIngestPublisher(redir_srv.base_url, hmac_secret=secret)
            snap = f0.to_rwup_edge_snapshot(f0.parse_telemetry_line(json.dumps(_make_frame_dict())))
            with self.assertRaises(f0.EdgeIngestError) as redir_ctx:
                redir_pub.push_snapshot(snap)
            self.assertIn("302", str(redir_ctx.exception))

        # SSRF guard blocks metadata IP, file://, plaintext public HTTP, un-opted-in LAN, credentials
        for unsafe_url in (
            "file:///etc/passwd",
            "http://169.254.169.254/latest/meta-data",
            "http://100.64.0.1:8780",
            "http://[fe80::1]:8780",
            "http://example.com:8780",
            "http://192.168.1.50:8780",
            "https://api.example.com",  # requires explicit allow_remote_https=True
            "http://user:pass@127.0.0.1:8780",
            "http://2130706433:8780",
        ):
            with self.assertRaises(UnsafeUrlError, msg=f"Expected UnsafeUrlError for {unsafe_url}"):
                f0.EdgeIngestPublisher(unsafe_url, hmac_secret=secret)

        # Remote HTTPS is accepted ONLY with explicit allow_remote_https=True
        remote_pub = f0.EdgeIngestPublisher(
            "https://edge.realworldclaw.example",
            hmac_secret=secret,
            allow_remote_https=True,
        )
        self.assertEqual(remote_pub.full_url, "https://edge.realworldclaw.example/v1/ingest")

    # --- 7. CLI `--demo-sim --json` Smoke Verification ---

    def test_cli_demo_sim_json_produces_valid_rwup_snapshot_and_metrics(self) -> None:
        cmd = [
            sys.executable,
            "-B",
            str(HERE / "filament0_serial_bridge.py"),
            "--demo-sim",
            "--json",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=15)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertTrue(data["demo_sim"])
        self.assertEqual(data["provenance"], "OFFLINE_SIMULATION_ONLY")
        self.assertEqual(data["frames_processed"], 40)
        self.assertEqual(data["malformed_lines"], 0)
        self.assertFalse(data["safety"]["estop_latched"])
        qm = data["quality_metrics"]
        self.assertGreaterEqual(qm["diameter_mean_mm"], 1.70)
        self.assertLessEqual(qm["diameter_mean_mm"], 1.80)
        self.assertGreaterEqual(qm["in_spec_pct"], 95.0)
        self.assertGreater(qm["estimated_produced_meters"], 0.05)
        self.assertGreater(qm["pet_bottles_processed"], 0.0)
        self.assertEqual(validate_against_def(data["rwup_snapshot"], self.rwup_schema), [])


if __name__ == "__main__":
    unittest.main()
